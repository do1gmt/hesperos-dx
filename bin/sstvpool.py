#!/usr/bin/env python3
"""Frequenzpool für SSTV (1.8.228): eine Liste von Frequenzen wird reihum kurz abgehört; wo SSTV läuft, legt sich
Live auf die Lauer, bis eine Weile kein Bild mehr kam, dann geht die Suche weiter.

Hier steht nur, was ohne laufenden Empfang geht – Einstellung prüfen, welche Frequenzen gerade dran sind
(Zeitfenster in UTC, laufende SSTV-Termine mit Frequenzen), welche als Nächste kommt und was über die Tageszeiten
gelernt wurde. Das Abstimmen und Lauern macht der Webserver (webapp.pool_tick).

Reihenfolge: die Frequenz, die am längsten nicht dran war – gewichtet: wo zu dieser Stunde schon Bilder kamen, öfter;
Frequenzen eines laufenden SSTV-Termins dreimal so oft. Gelernt wird je Frequenz und Stunde (UTC) die Zahl der
Bilder; geschrieben wird nur, wenn ein Bild kam (Speicherkarte schonen)."""
import json
import os
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
STATS = BASE / "data" / "sstv_pool_stats.json"
MAX_ENTRIES = 40
PARK_CHOICES = (2, 3, 5, 10, 15, 30)
DWELL_CHOICES = (6, 8, 10, 15)
MODES = ("usb", "lsb", "nfm", "am")
HM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
F_MIN, F_MAX = 1_000_000, 470_000_000
# übliche SSTV-Frequenzen (Anruf/Treffpunkt); 80 m nur abends und nachts
DEFAULT_ENTRIES = [
    {"f": 14_230_000, "mode": "usb", "on": True, "from": "", "to": ""},
    {"f": 14_233_000, "mode": "usb", "on": True, "from": "", "to": ""},
    {"f": 21_340_000, "mode": "usb", "on": True, "from": "", "to": ""},
    {"f": 28_680_000, "mode": "usb", "on": True, "from": "", "to": ""},
    {"f": 7_165_000, "mode": "lsb", "on": True, "from": "", "to": ""},
    {"f": 3_730_000, "mode": "lsb", "on": True, "from": "16:00", "to": "08:00"},
]


def mode_for(f):
    """Seitenband wie üblich: unter 10 MHz LSB, bis 6 m USB, darüber FM."""
    return "lsb" if f < 10_000_000 else ("usb" if f < 60_000_000 else "nfm")


def cfg(settings):
    p = (settings or {}).get("sstv_pool") or {}
    ents = p.get("entries")
    ents = ents if isinstance(ents, list) else DEFAULT_ENTRIES
    return {"entries": sorted((dict(e) for e in ents if isinstance(e, dict) and e.get("f")), key=lambda e: int(e["f"])),   # nach Frequenz (1.8.230)
            "park_min": p.get("park_min") if p.get("park_min") in PARK_CHOICES else 5,
            "dwell_s": p.get("dwell_s") if p.get("dwell_s") in DWELL_CHOICES else 8,
            "events": p.get("events", True) is not False,
            "push": p.get("push", True) is not False,
            "bg": p.get("bg", True) is not False}              # Hintergrund-Suche mit PMSDR/Stick (1.8.229)


def _freq(v):
    """14230 (kHz), „14,230“/„14.230“ (MHz) oder Hz → Hz."""
    try:
        f = float(str(v).strip().replace(",", ".").replace(" ", ""))
    except ValueError:
        raise ValueError(f"Frequenz unklar: {v}")
    if f < 1000:                      # MHz
        f *= 1e6
    elif f < 1_000_000:               # kHz
        f *= 1e3
    f = int(round(f))
    if not F_MIN <= f <= F_MAX:
        raise ValueError(f"Frequenz außerhalb 1–470 MHz: {v}")
    return f


def validate(data, old):
    c = cfg({"sstv_pool": old or {}})
    if "entries" in data:
        raw = data["entries"]
        if not isinstance(raw, list):
            raise ValueError("Frequenzen: falsches Format")
        if len(raw) > MAX_ENTRIES:
            raise ValueError(f"Höchstens {MAX_ENTRIES} Frequenzen")
        out, seen = [], set()
        for e in raw:
            if not isinstance(e, dict):
                raise ValueError("Frequenzen: falsches Format")
            f = _freq(e.get("f"))
            if f in seen:
                continue
            seen.add(f)
            m = str(e.get("mode") or mode_for(f))
            if m not in MODES:
                raise ValueError("Betriebsart: USB, LSB, FM oder AM")
            a, b = str(e.get("from") or "").strip(), str(e.get("to") or "").strip()
            if (a or b) and not (HM_RE.match(a) and HM_RE.match(b)):
                raise ValueError("Zeitfenster: beide Zeiten als HH:MM (UTC) oder beide leer")
            if a and a == b:
                raise ValueError("Zeitfenster: Beginn und Ende gleich")
            out.append({"f": f, "mode": m, "on": e.get("on", True) is not False, "from": a, "to": b})
        c["entries"] = sorted(out, key=lambda e: e["f"])
    if "park_min" in data:
        if data["park_min"] not in PARK_CHOICES:
            raise ValueError("Lauerzeit: " + ", ".join(map(str, PARK_CHOICES)) + " min")
        c["park_min"] = data["park_min"]
    if "dwell_s" in data:
        if data["dwell_s"] not in DWELL_CHOICES:
            raise ValueError("Hörzeit je Frequenz: " + ", ".join(map(str, DWELL_CHOICES)) + " s")
        c["dwell_s"] = data["dwell_s"]
    for k in ("events", "push", "bg"):
        if k in data:
            c[k] = bool(data[k])
    return c


def in_window(e, now):
    a, b = e.get("from") or "", e.get("to") or ""
    if not a:
        return True
    g = time.gmtime(now)
    m = g.tm_hour * 60 + g.tm_min
    ma, mb = int(a[:2]) * 60 + int(a[3:]), int(b[:2]) * 60 + int(b[3:])
    return ma <= m < mb if ma < mb else (m >= ma or m < mb)          # über Mitternacht


def event_entries(now, settings=None, evs=None):
    """Frequenzen laufender SSTV-Termine (Bodenstationen mit Frequenzen) – Satelliten kommen über die Überflüge."""
    if evs is None:
        try:
            import sstv_events as SE
            evs = SE.events(now, settings)
        except Exception:
            evs = []
    out = []
    for e in evs:
        if e.get("state") != "running" or e.get("kind") != "ground":
            continue
        for fs in e.get("freqs") or []:
            try:
                f = _freq(fs)
            except ValueError:
                continue
            out.append({"f": f, "mode": mode_for(f), "event": e.get("title") or "SSTV-Termin"})
    return out


def candidates(c, now, settings=None, evs=None):
    """Was gerade dran ist: Termin-Frequenzen (falls an) und die eingeschalteten Einträge im Zeitfenster."""
    out, seen = [], set()
    if c.get("events"):
        for e in event_entries(now, settings, evs):
            if e["f"] not in seen:
                seen.add(e["f"])
                out.append(e)
    for e in c["entries"]:
        if e.get("on") and e["f"] not in seen and in_window(e, now):
            seen.add(e["f"])
            out.append({"f": e["f"], "mode": e["mode"], "event": None})
    return out


def pick(cands, visited, now, stats=None, skip=None):
    """Nächste Frequenz: am längsten nicht dran, gewichtet mit den Bildern zu dieser Stunde und Terminen."""
    if not cands:
        return None
    h = time.gmtime(now).tm_hour
    stats = stats if stats is not None else stats_load()
    best, bw = None, -1.0
    for i, e in enumerate(cands):
        if skip is not None and e["f"] == skip and len(cands) > 1:
            continue
        age = now - visited.get(e["f"], 0.0)
        hits = (stats.get(str(e["f"])) or [0] * 24)[h]
        w = age * (1 + min(hits, 10)) * (3 if e.get("event") else 1) - i * 1e-3     # gleich: Reihenfolge der Liste
        if w > bw:
            best, bw = e, w
    return best


def stats_load():
    try:
        d = json.loads(STATS.read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 24}
    except (OSError, ValueError, AttributeError):
        return {}


def stats_add(f, now=None):
    d = stats_load()
    h = time.gmtime(now or time.time()).tm_hour
    row = d.get(str(int(f))) or [0] * 24
    row[h] += 1
    d[str(int(f))] = row
    STATS.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATS.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, STATS)
    return row
