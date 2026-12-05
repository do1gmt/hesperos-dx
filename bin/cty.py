#!/usr/bin/env python3
"""Rufzeichen → DXCC-Gebiet über die Länderdatei CTY.DAT (Jim Reisert AD1C, country-files.com), 1.8.86.

Gebraucht, um gehörte und gearbeitete Stationen demselben Gebiet zuzuordnen (Wavelog-Logbuch, „gehört, aber noch
nicht gearbeitet“). Die Datei wird einmal im Monat geholt (data/cty.dat, rund 100 kB), nach einem Fehler frühestens
nach einem Tag wieder; ohne Netz gilt die zuletzt geholte weiter.

Format: je Gebiet eine Kopfzeile „Name: CQ: ITU: Kontinent: Breite: Länge: UTC: Hauptpräfix:“, danach Präfixe und
Rufzeichen mit Komma bis „;“. „=“ vor einem Eintrag = genau dieses Rufzeichen; dahinter optional (CQ) [ITU] <Br/Lä>
{Kontinent} ~UTC~. Hauptpräfixe mit „*“ sind nur WAE-/CQ-Gebiete (z. B. Sizilien, Shetland) – für DXCC zählen sie zum
übergeordneten Land und werden hier dorthin gelegt.

Schlüssel eines Gebiets ist sein Hauptpräfix (z. B. „DL“, „K“, „EA8“) – stabil über Dateiversionen hinweg.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(os.environ.get("HSP_BASE", Path(__file__).resolve().parent.parent))
FILE = BASE / "data" / "cty.dat"
STATE = BASE / "data" / "cty_state.json"
URLS = tuple(u for u in os.environ.get("HSP_CTY_URLS", "").split() if u) or (
    "https://www.country-files.com/bigcty/cty.dat", "https://www.country-files.com/cty/cty.dat")
UA = "HesperosDX (https://github.com/do1gmt/hesperos-dx)"
MAX_AGE_S = 30 * 86400
RETRY_S = 86400
MIN_ENTITIES = 300                   # weniger: keine richtige Länderdatei (Fehlerseite o. ä.)
_LOCK = threading.Lock()
_MEM = {"mtime": None, "db": None}
_OVR = re.compile(r"\((\d+)\)|\[(\d+)\]|<[^>]*>|\{([A-Z]{2})\}|~[^~]*~")
_NOT_PREFIX = {"P", "M", "QRP", "A", "B", "LH", "J", "R", "T", "X"}      # Zusätze ohne Gebietsbedeutung
_NO_ENTITY = {"MM", "AM", "SAT"}                                            # Seefahrt, Luftfahrt, Satellit: kein Gebiet


def _alias(tok):
    """Ein Eintrag: (Text ohne Zusätze, genau?, Überschreibungen {cq, itu, cont})."""
    tok = tok.strip()
    exact = tok.startswith("=")
    if exact:
        tok = tok[1:]
    ov = {}
    for m in _OVR.finditer(tok):
        if m.group(1):
            ov["cq"] = int(m.group(1))
        elif m.group(2):
            ov["itu"] = int(m.group(2))
        elif m.group(3):
            ov["cont"] = m.group(3)
    return _OVR.sub("", tok).strip().upper(), exact, ov


def parse(text):
    """{"entities": {prefix: {...}}, "prefix": {präfix: (key, ov)}, "exact": {call: (key, ov)}, "version": str}."""
    ents, recs = {}, []
    for rec in text.replace("\r", "").split(";"):
        parts = rec.split(":")
        if len(parts) < 9:
            continue
        name, cq, itu, cont, lat, lon, utc, pref = (p.strip() for p in parts[:8])
        try:
            e = {"name": name, "cq": int(cq), "itu": int(itu), "cont": cont.upper(), "lat": float(lat),
                 "lon": -float(lon), "utc": float(utc), "prefix": pref.lstrip("*")}     # Länge: Datei zählt West positiv
        except ValueError:
            continue
        recs.append((pref, e, ":".join(parts[8:])))
    out = {"entities": {}, "prefix": {}, "exact": {}, "version": ""}
    star = []
    for pref, e, aliases in recs:
        if pref.startswith("*"):
            star.append((pref, e, aliases))
            continue
        out["entities"][e["prefix"]] = e
        _add(out, e["prefix"], e["prefix"], {})
        for tok in aliases.split(","):
            a, exact, ov = _alias(tok)
            if not a:
                continue
            if a.startswith("VER") and exact and a[3:].isdigit():
                out["version"] = a
            _add(out, a, e["prefix"], ov, exact)
    for pref, e, aliases in star:            # WAE-/CQ-Gebiete: Einträge gehören zum übergeordneten DXCC-Gebiet
        parent = lookup(pref.lstrip("*").split("/")[0], out)
        if not parent:
            continue
        for tok in aliases.split(","):
            a, exact, ov = _alias(tok)
            if a.startswith("VER") and exact and a[3:].isdigit():
                out["version"] = a
            elif a:
                _add(out, a, parent["prefix"], dict({"cq": e["cq"], "itu": e["itu"]}, **ov), exact)
    return out


def _add(db, a, key, ov, exact=False):
    (db["exact"] if exact else db["prefix"])[a] = (key, ov)


def _strip(call):
    """Rufzeichen säubern und den für das Gebiet maßgeblichen Teil wählen. None = kein Gebiet (/MM, /AM)."""
    c = re.sub(r"[^A-Z0-9/]", "", str(call or "").upper()).strip("/")
    if not c:
        return None
    parts = [p for p in c.split("/") if p]
    if any(p in _NO_ENTITY for p in parts[1:]):
        return None
    parts = [p for i, p in enumerate(parts) if i == 0 or (p not in _NOT_PREFIX and not (len(p) == 1 and p.isdigit()))]
    if len(parts) == 1:
        return parts[0]
    # Präfix/Rufzeichen oder Rufzeichen/Präfix: der kürzere Teil ist das Gebiet (EA8/DL1ABC, DL1ABC/EA8)
    a, b = parts[0], parts[1]
    return a if len(a) < len(b) else b


def lookup(call, db=None):
    """Gebiet zu einem Rufzeichen: {"prefix", "name", "cq", "itu", "cont", "lat", "lon"} oder None."""
    db = db if db is not None else load()
    if not db:
        return None
    full = re.sub(r"[^A-Z0-9/]", "", str(call or "").upper()).strip("/")
    hit = db["exact"].get(full)
    if not hit:
        c = _strip(full)
        if c is None:
            return None
        hit = db["exact"].get(c)
        if not hit:
            for i in range(len(c), 0, -1):
                hit = db["prefix"].get(c[:i])
                if hit:
                    break
    if not hit:
        return None
    key, ov = hit
    e = db["entities"].get(key)
    if not e:
        return None
    r = {k: e[k] for k in ("prefix", "name", "cq", "itu", "cont", "lat", "lon")}
    r.update(ov)
    return r


def load():
    """Geparste Datei (zwischengespeichert, neu bei geänderter Datei); None ohne Datei."""
    try:
        mt = FILE.stat().st_mtime
    except OSError:
        return None
    with _LOCK:
        if _MEM["mtime"] != mt:
            try:
                _MEM["db"] = parse(FILE.read_text(encoding="latin-1"))
            except OSError:
                _MEM["db"] = None
            _MEM["mtime"] = mt
        return _MEM["db"]


def state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    os.replace(tmp, STATE)


def refresh(force=False, log=None):
    """Länderdatei holen, wenn älter als 30 Tage (nach einem Fehler frühestens nach einem Tag). True = neu geholt."""
    st, now = state(), time.time()
    have = FILE.exists()
    if not force and have and now - st.get("fetched", 0) < MAX_AGE_S:
        return False
    if not force and now - st.get("tried", 0) < RETRY_S and (have or st.get("error")):
        return False
    st["tried"] = now
    errors = []
    for url in URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read(4_000_000)
            text = data.decode("latin-1")
            db = parse(text)
            if len(db["entities"]) < MIN_ENTITIES:
                raise ValueError(f"nur {len(db['entities'])} Gebiete – keine Länderdatei")
            FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = FILE.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, FILE)
            st.update(fetched=now, error=None, version=db["version"], entities=len(db["entities"]),
                      source="country-files.com" + ("/bigcty" if "bigcty" in url else ""))
            _save_state(st)
            if log:
                log("INFO", "cty", "cty_updated", version=db["version"] or None, entities=len(db["entities"]))
            return True
        except (urllib.error.URLError, OSError, ValueError) as e:
            errors.append(f"{type(e).__name__}: {getattr(e, 'reason', e)}")
    st["error"] = "; ".join(errors)[:300]
    _save_state(st)
    if log:
        log("WARN", "cty", "cty_failed", error=st["error"])
    return False


def info():
    st = state()
    db = load()
    return {"have": bool(db), "fetched": st.get("fetched"), "version": (db or {}).get("version") or st.get("version"),
            "entities": len((db or {}).get("entities") or {}), "error": st.get("error"), "source": st.get("source")}
