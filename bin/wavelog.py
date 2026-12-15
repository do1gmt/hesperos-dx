#!/usr/bin/env python3
"""Wavelog-Logbuch lesen (selbst betriebenes Wavelog, https://www.wavelog.org), 1.8.86 – Teil D, Schritt 1.

Hesperos holt die QSOs der gewählten Stationsstandorte über die Lese-API von Wavelog (api/get_contacts_adif) und legt
sie in die Tabelle wl_qso der Datenbank. Gebraucht wird ein Schlüssel „nur lesen“ (Wavelog → API); Hesperos schreibt
nie etwas ins Logbuch.

API v2 (1.8.97, ab Wavelog 3.1): Beginnt der Schlüssel mit „wl2_“, spricht Hesperos die v2-API an (Authorization: Bearer,
/api/v2/token, /api/v2/station, /api/v2/qso?format=adif mit since_id) – sonst wie bisher v1. Ein v2-Schlüssel braucht
die Rechte qso:read und station:read; läuft er ab, kommt zwei Wochen vorher ein Hinweis.

* Abruf je nach Einstellung alle 15 min, stündlich, alle 3 h oder einmal am Tag – jeweils nur die QSOs seit dem
  letzten Abruf (lastfetchedid je Standort).
* Einmal in der Nacht (2–5 Uhr Ortszeit des Pi) alles neu: so kommen Bestätigungen (LoTW, Karte, eQSL), Korrekturen
  und gelöschte QSOs an, die ein Abruf „nur neue“ nicht sieht.
* Jedem QSO wird sein DXCC-Gebiet über die Länderdatei zugeordnet (bin/cty.py) – dieselbe Zuordnung wie bei gehörten
  Stationen, damit „gehört, aber noch nicht gearbeitet“ später stimmt.

Der Schlüssel liegt in config/web_settings.json unter wavelog.api_key: nie ans Dashboard, nie ins Protokoll, nicht ins
einfache Backup (nur verschlüsselt) – wie der von afu.tools. Die Adresse des Wavelog steht nicht im Protokoll.
"""
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(os.environ.get("HSP_BASE", Path(__file__).resolve().parent.parent))
SETTINGS = BASE / "config" / "web_settings.json"
STATE = BASE / "data" / "wavelog_state.json"
DB = BASE / "data" / "scanner.db"
UA = "HesperosDX (Wavelog API; https://github.com/do1gmt/hesperos-dx)"
INTERVALS = (0, 15, 60, 180, 1440)             # Minuten; 0 = aus
FULL_HOURS = range(2, 6)                        # nachts alles neu (Ortszeit des Pi)
FULL_MIN_S = 20 * 3600
RETRY_S = 900                                   # nach einem Fehler frühestens wieder (Schleife läuft alle 15 min)
NOTICE_AFTER_S = 24 * 3600                      # so lange nicht erreichbar → Hinweis
_LOCK = threading.Lock()
FIELDS = {"call": "call", "band": "band", "mode": "mode", "submode": "submode", "freq": "freq", "gridsquare": "grid",
          "dxcc": "dxcc", "country": "country", "cqz": "cqz", "ituz": "ituz", "cont": "cont", "state": "state",
          "cnty": "cnty", "iota": "iota", "pota_ref": "pota", "sota_ref": "sota", "wwff_ref": "wwff", "sig": "sig",
          "sig_info": "sig_info", "sat_name": "sat_name", "prop_mode": "prop_mode", "lotw_qsl_rcvd": "lotw",
          "qsl_rcvd": "qsl", "eqsl_qsl_rcvd": "eqsl", "contest_id": "contest_id", "station_callsign": "station_call",
          "my_gridsquare": "my_grid", "rst_sent": "rst_sent", "rst_rcvd": "rst_rcvd"}
COLS = ("station_id", "time") + tuple(FIELDS.values()) + ("entity",)


# ---------------------------------------------------------------- Einstellungen
def config(settings=None):
    if settings is None:
        try:
            settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except Exception:
            settings = {}
    c = settings.get("wavelog") if isinstance(settings.get("wavelog"), dict) else {}
    iv = c.get("interval", 60)
    return {"url": str(c.get("url") or ""), "api_key": str(c.get("api_key") or ""),
            "stations": [int(x) for x in (c.get("stations") or []) if str(x).isdigit()],
            "interval": iv if iv in INTERVALS else 60}


def clean_url(u):
    """Adresse prüfen und vereinheitlichen: http(s)://rechner[:port][/pfad], ohne /index.php und ohne Zugangsdaten."""
    u = str(u or "").strip()
    if not u:
        return ""
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    p = urllib.parse.urlsplit(u)
    if p.username or p.password:
        raise ValueError("Adresse ohne Benutzer und Passwort eintragen – Wavelog braucht nur den API-Schlüssel")
    if not p.hostname or p.query or p.fragment or len(u) > 300:
        raise ValueError("Adresse so eintragen wie im Browser, z. B. https://log.example.org oder http://192.168.1.20/wavelog")
    path = re.sub(r"/(index\.php)?/?$", "", p.path or "", flags=re.I).rstrip("/")
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc, path, "", ""))


def check_key(k):
    k = str(k or "").strip()
    if not k or len(k) > 200 or not k.isprintable() or " " in k:
        raise ValueError("Schlüssel sieht nicht richtig aus (eine Zeile ohne Leerzeichen)")
    return k


def api_version(key):
    """„v2“ für einen Schlüssel der API v2 (wl2_…), sonst „v1“ – Wavelog nimmt keinen der beiden für die andere API."""
    return "v2" if str(key or "").startswith("wl2_") else "v1"


V2_SCOPES = ("qso:read", "station:read")
EXPIRY_WARN_S = 14 * 86400


def public_config(settings=None):
    """Fürs Dashboard: ohne Schlüssel, nur ob einer gesetzt ist; dazu der Stand des Abrufs."""
    c = config(settings)
    st = state()
    return {"url": c["url"], "has_key": bool(c["api_key"]), "stations": c["stations"], "interval": c["interval"],
            "intervals": list(INTERVALS), "station_list": st.get("station_list") or [], "version": st.get("version"),
            "api": api_version(c["api_key"]) if c["api_key"] else None, "expires": st.get("expires") if c["api_key"] else None,
            "last": st.get("last"), "last_full": st.get("last_full"), "error": st.get("error"),
            "error_since": st.get("error_since"), "fetching": _LOCK.locked(), "summary": st.get("summary"),
            "cty": __import__("cty").info()}


_SAVE_LOCK = threading.Lock()


def save(data, settings_path=None):
    """Wie _save, aber nacheinander: Adresse und Schlüssel kommen oft gleichzeitig (Feld verlassen + Knopf) – ohne Sperre
    überschrieb die eine Anfrage die andere (1.8.97)."""
    with _SAVE_LOCK:
        return _save(data, settings_path)


def _save(data, settings_path=None):
    """Einstellungen → Logbuch (Wavelog). Schlüssel nur bei echter Eingabe (leer bleibt der alte), clear_key entfernt
    ihn samt abgeholten QSOs; andere Adresse = anderes Logbuch (QSOs verworfen); Standorte ab-/zugewählt: deren QSOs
    weg bzw. beim nächsten Abruf alle. Rückgabe (Einstellungen, Liste der Änderungen fürs Protokoll – ohne Werte)."""
    import settings_io as SIO
    path = settings_path or SETTINGS
    st = SIO.read(path, {})
    c = dict(st.get("wavelog") or {})
    changed, drop_all = [], False
    if "url" in data:
        u = clean_url(data.get("url"))
        if u != c.get("url", ""):
            c["url"] = u
            changed.append("Adresse")
            drop_all = bool(config({"wavelog": dict(st.get("wavelog") or {})})["url"])
    if data.get("clear_key"):
        if c.pop("api_key", None):
            changed.append("Schlüssel entfernt")
        drop_all = True
    elif str(data.get("api_key") or "").strip():
        c["api_key"] = check_key(data["api_key"])
        changed.append("Schlüssel gesetzt")
        ws = state()
        if ws.pop("expires", None) is not None or ws.pop("expires_checked", None) is not None:
            ws.pop("expires_checked", None)
            _save_state(ws)                              # neuer Schlüssel: Ablauf beim nächsten Abruf neu lesen
        if api_version(c["api_key"]) == "v1":
            _expiry_notice(None)
    if "interval" in data:
        iv = int(data.get("interval") or 0)
        if iv not in INTERVALS:
            raise ValueError("Abruf: aus, 15 min, 1 h, 3 h oder 1 Tag")
        if iv != c.get("interval", 60):
            c["interval"] = iv
            changed.append("Abruf")
    if "stations" in data:
        new = sorted({int(x) for x in (data.get("stations") or []) if str(x).isdigit()})
        old = config({"wavelog": c})["stations"]
        if new != sorted(old):
            c["stations"] = new
            changed.append("Standorte")
            if not drop_all:
                gone = [x for x in old if x not in new]
                ws = state()
                marks = ws.get("marks") or {}
                for x in gone:
                    marks.pop(str(x), None)
                ws["marks"] = marks
                _save_state(ws)
                if gone:
                    db = _db()
                    try:
                        db.executemany("DELETE FROM wl_qso WHERE station_id = ?", [(x,) for x in gone])
                        db.commit()
                    finally:
                        db.close()
    st["wavelog"] = c
    SIO.write(path, st)
    if drop_all and changed:
        forget()
    return st, changed


def remember_test(res):
    """Ergebnis von „Verbindung prüfen“ (Version, Standorte) für die Auswahl im Dashboard merken."""
    ws = state()
    ws.update(version=res.get("version"), station_list=res.get("stations") or [], tested=time.time(), expires=res.get("expires"))
    _save_state(ws)


# ---------------------------------------------------------------- API
def _api(url, name, payload=None, timeout=60):
    """Anfrage an Wavelog (POST mit JSON, sonst GET). Fehlermeldungen ohne Schlüssel und ohne Adresse."""
    full = f"{url}/index.php/api/{name}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(full, data=data, method="POST" if data else "GET",
                                 headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(200_000_000)
    except urllib.error.HTTPError as e:
        why = {401: "Schlüssel ungültig (Wavelog: 401)", 403: "Schlüssel ohne Rechte oder ungültig (Wavelog: 403)",
               404: "keine Wavelog-API unter dieser Adresse (404)"}.get(e.code)
        raise RuntimeError(why or f"Wavelog antwortet mit {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Wavelog nicht erreichbar ({e.reason})") from None
    except (TimeoutError, OSError) as e:
        raise RuntimeError(f"Wavelog nicht erreichbar ({type(e).__name__})") from None
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        raise RuntimeError("keine Antwort von Wavelog (Adresse prüfen – kommt eine Anmeldeseite?)") from None


_V2_ERR = {"invalid_token": "Schlüssel ungültig (Wavelog API v2)", "unauthorized": "Schlüssel ungültig (Wavelog API v2)",
           "token_expired": "Schlüssel abgelaufen – in Wavelog (Benutzermenü → API) einen neuen anlegen",
           "insufficient_scope": "Schlüssel ohne die nötigen Rechte – in Wavelog „qso:read“ und „station:read“ ankreuzen",
           "forbidden": "Schlüssel darf diesen Stationsstandort nicht lesen", "not_found": "keine Wavelog-API v2 unter dieser Adresse (Wavelog ab 3.1 nötig)"}


def _api2(url, path, key, params=None, timeout=60):
    """Anfrage an die Wavelog-API v2 (GET, Schlüssel im Kopf). Rückgabe (data, meta). Fehler ohne Schlüssel und Adresse."""
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    req = urllib.request.Request(f"{url}/index.php/api/v2/{path}{q}", method="GET",
                                 headers={"User-Agent": UA, "Accept": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(200_000_000)
    except urllib.error.HTTPError as e:
        try:
            err = (json.loads(e.read(100_000).decode("utf-8", "replace")) or {}).get("error") or {}
        except Exception:
            err = {}
        code = str(err.get("code") or "")
        if code == "rate_limited":
            ra = (err.get("details") or {}).get("retry_after")
            raise RuntimeError(f"Wavelog bremst die Abfragen (wieder in {ra} s)" if ra else "Wavelog bremst die Abfragen") from None
        why = _V2_ERR.get(code) or {401: _V2_ERR["invalid_token"], 404: _V2_ERR["not_found"]}.get(e.code)
        raise RuntimeError(why or f"Wavelog antwortet mit {e.code}" + (f" ({code})" if code else "")) from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Wavelog nicht erreichbar ({e.reason})") from None
    except (TimeoutError, OSError) as e:
        raise RuntimeError(f"Wavelog nicht erreichbar ({type(e).__name__})") from None
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        raise RuntimeError("keine Antwort von Wavelog (Adresse prüfen – kommt eine Anmeldeseite?)") from None
    if not isinstance(d, dict) or "data" not in d:
        raise RuntimeError("unerwartete Antwort von Wavelog API v2")
    return d["data"], d.get("meta") or {}


def _token2(url, key):
    """Rechte und Ablauf des v2-Schlüssels (whoami). Fehlt ein Recht: verständlicher Fehler."""
    t, _m = _api2(url, "token", key, timeout=20)
    t = t if isinstance(t, dict) else {}
    missing = [x for x in V2_SCOPES if x not in (t.get("scopes") or [])]
    if missing:
        raise RuntimeError("Schlüssel ohne die nötigen Rechte – in Wavelog noch " + " und ".join(f"„{x}“" for x in missing) + " ankreuzen")
    exp = None
    if t.get("expires_at"):
        try:
            from datetime import datetime, timezone
            exp = datetime.strptime(str(t["expires_at"])[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            exp = None
    return exp


def test(url, key):
    """Verbindung prüfen: Version und Stationsstandorte. Rückgabe {version, stations: [{id, name, call, grid, active}]}."""
    if api_version(key) == "v2":
        exp = _token2(url, key)
        sl, _m = _api2(url, "station", key, timeout=20)
        if not isinstance(sl, list):
            raise RuntimeError("Wavelog liefert keine Stationsstandorte")
        out = [{"id": int(s.get("id")), "name": str(s.get("name") or "")[:60], "call": str(s.get("callsign") or "")[:20],
                "grid": str(s.get("gridsquare") or "")[:10], "active": s.get("active") in (True, 1, "1", "true")}
               for s in sl if str(s.get("id") or "").isdigit()]
        return {"version": "API v2", "stations": out, "expires": exp}
    v = _api(url, "version", {"key": key}, timeout=20)
    if not isinstance(v, dict) or v.get("status") != "ok":
        raise RuntimeError("Schlüssel abgelehnt" + (f" ({v.get('reason') or v.get('message')})" if isinstance(v, dict) and (v.get("reason") or v.get("message")) else ""))
    sl = _api(url, "station_info/" + urllib.parse.quote(key, safe=""), timeout=20)
    if not isinstance(sl, list):
        raise RuntimeError("Wavelog liefert keine Stationsstandorte (Schlüssel „nur lesen“ genügt)")
    out = [{"id": int(s.get("station_id")), "name": str(s.get("station_profile_name") or "")[:60],
            "call": str(s.get("station_callsign") or "")[:20], "grid": str(s.get("station_gridsquare") or "")[:10],
            "active": str(s.get("station_active") or "") in ("1", "true", "True")}
           for s in sl if str(s.get("station_id") or "").isdigit()]
    return {"version": str(v.get("version") or ""), "stations": out}


# ---------------------------------------------------------------- ADIF
_TAG = re.compile(rb"<([A-Za-z0-9_]+)(?::(\d+)(?::[A-Za-z])?)?>")


def parse_adif(text):
    """ADIF (.adi) in eine Liste von Feld-Dicts (Feldnamen klein). Längen zählen in Bytes (wie Wavelog/PHP)."""
    b = text.encode("utf-8") if isinstance(text, str) else text
    eoh = re.search(rb"<eoh>", b, re.I)
    i = eoh.end() if eoh else 0
    out, cur = [], {}
    while True:
        m = _TAG.search(b, i)
        if not m:
            break
        name = m.group(1).decode("ascii").lower()
        if name == "eor":
            if cur:
                out.append(cur)
            cur, i = {}, m.end()
            continue
        if m.group(2) is None:
            i = m.end()
            continue
        n = int(m.group(2))
        cur[name] = b[m.end():m.end() + n].decode("utf-8", "replace").strip()
        i = m.end() + n
    return out


def _row(station_id, r, cty_db):
    import cty as CTY
    call = r.get("call", "").upper()
    d, t = r.get("qso_date", ""), (r.get("time_on", "") + "000000")[:6]
    if not call or not re.fullmatch(r"\d{8}", d):
        return None
    iso = f"{d[:4]}-{d[4:6]}-{d[6:8]}T{t[:2]}:{t[2:4]}:{t[4:6]}+00:00"
    v = {"station_id": station_id, "time": iso}
    for k, col in FIELDS.items():
        x = r.get(k, "")
        if col in ("dxcc", "cqz", "ituz"):
            v[col] = int(x) if x.isdigit() else None
        elif col == "freq":
            try:
                v[col] = float(x)
            except ValueError:
                v[col] = None
        elif col in ("band", "mode", "submode", "grid", "lotw", "qsl", "eqsl", "cont"):
            v[col] = x.upper() if col not in ("band",) else x.lower()
        else:
            v[col] = x
    v["call"] = call
    e = CTY.lookup(call, cty_db) if cty_db else None
    v["entity"] = e["prefix"] if e else None
    return v


# ---------------------------------------------------------------- Datenbank
def ensure_tables(db):
    db.execute(f"""CREATE TABLE IF NOT EXISTS wl_qso (id INTEGER PRIMARY KEY, station_id INTEGER, time TEXT,
        {", ".join(f"{c} {'INTEGER' if c in ('dxcc', 'cqz', 'ituz') else 'REAL' if c == 'freq' else 'TEXT'}" for c in FIELDS.values())},
        entity TEXT, UNIQUE(station_id, call, time, band, mode))""")
    db.execute("CREATE INDEX IF NOT EXISTS wl_qso_call ON wl_qso(call)")
    db.execute("CREATE INDEX IF NOT EXISTS wl_qso_entity ON wl_qso(entity, band)")


def _db():
    db = sqlite3.connect(DB, timeout=30)
    db.execute("PRAGMA busy_timeout=30000")
    ensure_tables(db)
    return db


def _store(db, station_id, rows, full):
    if full:
        db.execute("DELETE FROM wl_qso WHERE station_id = ?", (station_id,))
    q = f"INSERT OR REPLACE INTO wl_qso ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})"
    db.executemany(q, [tuple(r[c] for c in COLS) for r in rows])


def summary(db=None):
    """Kennzahlen: QSOs, Gebiete gearbeitet/bestätigt, letztes QSO."""
    own = db is None
    db = db or _db()
    try:
        n, last = db.execute("SELECT COUNT(*), MAX(time) FROM wl_qso").fetchone()
        worked = db.execute("SELECT COUNT(DISTINCT entity) FROM wl_qso WHERE entity IS NOT NULL").fetchone()[0]
        conf = db.execute("""SELECT COUNT(DISTINCT entity) FROM wl_qso WHERE entity IS NOT NULL
                             AND (lotw = 'Y' OR qsl = 'Y')""").fetchone()[0]
        calls = db.execute("SELECT COUNT(DISTINCT call) FROM wl_qso").fetchone()[0]
    finally:
        if own:
            db.close()
    return {"qsos": n, "calls": calls, "entities": worked, "confirmed": conf, "last_qso": last}


def reassign_entities(log=None):
    """Nach einer neuen Länderdatei: Gebiete aller QSOs neu zuordnen."""
    import cty as CTY
    cdb = CTY.load()
    if not cdb:
        return 0
    db = _db()
    try:
        rows = db.execute("SELECT id, call FROM wl_qso").fetchall()
        upd = [((CTY.lookup(c, cdb) or {}).get("prefix"), i) for i, c in rows]
        db.executemany("UPDATE wl_qso SET entity = ? WHERE id = ?", upd)
        db.commit()
    finally:
        db.close()
    return len(rows)


# ---------------------------------------------------------------- gehört, aber noch nicht gearbeitet (1.8.88)
FILTERS = ("entity", "new", "call")             # neue Länder · neue Länder oder Bänder · Rufzeichen nie gearbeitet
_BAND = re.compile(r"^\d+(\.\d+)?(m|cm|mm)$")
_IDX = {"key": None, "data": None}


def active(settings=None):
    """Vergleich nur mit verbundenem Logbuch, in dem schon QSOs liegen – sonst wäre alles „neu“."""
    c = config(settings)
    return bool(c["api_key"] and c["stations"] and (state().get("summary") or {}).get("qsos"))


def index():
    """Was gearbeitet ist: Gebiete, Gebiet je Band, Rufzeichen, bestätigte Gebiete (zwischengespeichert, neu bei
    geänderten QSOs oder neuer Länderdatei)."""
    import cty as CTY
    try:
        mt = CTY.FILE.stat().st_mtime
    except OSError:
        mt = None
    db = _db()
    try:
        key = (db.execute("SELECT COUNT(*), MAX(id), SUM(lotw = 'Y' OR qsl = 'Y') FROM wl_qso").fetchone(), mt)
        if _IDX["key"] == key and _IDX["data"]:
            return _IDX["data"]
        ent, eb, calls, conf, confb = set(), set(), set(), set(), set()
        for e, b, c, lw, ql in db.execute("SELECT entity, band, call, lotw, qsl FROM wl_qso"):
            calls.add(c)
            if e:
                ent.add(e)
                eb.add((e, b))
                if lw == "Y" or ql == "Y":
                    conf.add(e)
                    confb.add((e, b))
    finally:
        db.close()
    _IDX.update(key=key, data={"entities": ent, "eb": eb, "calls": calls, "conf": conf, "confb": confb})
    return _IDX["data"]


def _base(call):
    c = str(call or "").upper().split("-")[0]           # APRS-SSID weg
    parts = [x for x in c.split("/") if x]
    return max(parts, key=len) if parts else c


def status(call, bands, idx=None, cty_db=None):
    """Stand eines gehörten Rufzeichens gegen das Logbuch. bands: gehörte Bänder (Liste oder Komma-Text).
    Rückgabe {"new": "entity"|"band"|None, "bands": [neue Bänder], "entity", "name", "worked_call", "confirmed"}
    oder None (kein Gebiet bestimmbar)."""
    import cty as CTY
    e = CTY.lookup(call, cty_db) if cty_db is not None else CTY.lookup(call)
    if not e:
        return None
    idx = idx or index()
    bl = [b.strip().lower() for b in (bands.split(",") if isinstance(bands, str) else bands or []) if b and b.strip()]
    bl = [b for b in bl if _BAND.match(b)]
    k = e["prefix"]
    out = {"entity": k, "name": e["name"], "worked_call": _base(call) in idx["calls"] or str(call).upper() in idx["calls"],
           "confirmed": k in idx["conf"], "new": None, "bands": []}
    if k not in idx["entities"]:
        out["new"], out["bands"] = "entity", bl
    else:
        nb = [b for b in bl if (k, b) not in idx["eb"]]
        if nb:
            out["new"], out["bands"] = "band", nb
    return out


def annotate(rows):
    """Stationsliste: je Zeile „wl“ mit dem Stand gegen das Logbuch (nur mit aktivem Logbuch)."""
    if not rows or not active():
        return rows
    import cty as CTY
    cdb, idx = CTY.load(), index()
    if not cdb:
        return rows
    for d in rows:
        s = status(d.get("call"), d.get("bands") or "", idx, cdb)
        if s:
            d["wl"] = s
    return rows


def filter_rows(rows, kind):
    """Nur Zeilen, die fürs Logbuch neu sind: entity = neues Land, new = neues Land oder Band, call = nie gearbeitet."""
    import cty as CTY
    cdb, idx = CTY.load(), index()
    if not cdb:
        return list(rows)
    out = []
    for r in rows:
        s = status(r["call"], r["bands"] or "", idx, cdb)
        if not s:
            continue
        if (kind == "entity" and s["new"] == "entity") or (kind == "new" and s["new"]) or (kind == "call" and not s["worked_call"]):
            out.append(r)
    return out


def new_heard(db, since_iso, limit=5):
    """Für die Übersicht: seit since_iso gehörte Rufzeichen, die ein neues Land oder Band bringen."""
    if not active():
        return None
    import cty as CTY
    cdb, idx = CTY.load(), index()
    if not cdb:
        return None
    import stations as ST
    rows = db.execute(f"""SELECT call, group_concat(DISTINCT band) bands, MAX(time) last FROM {ST.heard_from(db, since_iso)} WHERE time >= ?
                         GROUP BY call ORDER BY last DESC LIMIT 5000""", (since_iso,)).fetchall()
    ents, bands, items = set(), set(), []
    for call, bl, last in rows:
        s = status(call, bl or "", idx, cdb)
        if not s or not s["new"]:
            continue
        if s["new"] == "entity":
            ents.add(s["entity"])
        else:
            bands.update((s["entity"], b) for b in s["bands"])
        if len(items) < limit:
            items.append({"call": call, "new": s["new"], "name": s["name"], "bands": s["bands"]})
    return {"entities": len(ents), "bands": len(bands), "items": items}


# ---------------------------------------------------------------- Logbuch-Karte: Felder, Bänder, fehlende Angaben (1.8.89)
MISSING = {"grid": "ohne Locator", "unconfirmed": "unbestätigt (weder LoTW noch Karte)", "entity": "Land nicht zuzuordnen"}
_GRID4 = re.compile(r"^[A-R]{2}[0-9]{2}$")
CONF_SQL = "(lotw = 'Y' OR qsl = 'Y')"


def overview(band="", missing="", limit=25, offset=0, heard_days=30):
    """Für die Karte „Logbuch“ unter Gehört: Kennzahlen, je Band Länder und Felder (gearbeitet/bestätigt), Felder für
    die Karte (4-stellig, gearbeitet/bestätigt/nur gehört) und eine Liste der QSOs mit fehlenden Angaben."""
    band = str(band or "").lower()
    if band and not _BAND.match(band):
        raise ValueError("Band unbekannt")
    if missing and missing not in MISSING:
        raise ValueError("Auswahl unbekannt")
    db = _db()
    try:
        bw, ba = (" AND band = ?", [band]) if band else ("", [])
        per_band = [{"band": b, "qsos": n, "entities": e, "confirmed": c, "grids": g}
                    for b, n, e, c, g in db.execute(f"""SELECT band, COUNT(*), COUNT(DISTINCT entity),
                        COUNT(DISTINCT CASE WHEN {CONF_SQL} THEN entity END), COUNT(DISTINCT substr(UPPER(grid), 1, 4))
                        FROM wl_qso WHERE band != '' GROUP BY band""")]
        per_band.sort(key=lambda x: _band_order(x["band"]))
        grids = {}
        for g, conf in db.execute(f"""SELECT substr(UPPER(grid), 1, 4) g, MAX({CONF_SQL}) FROM wl_qso
                                       WHERE grid != ''{bw} GROUP BY g""", ba):
            if g and _GRID4.match(g):
                grids[g] = "conf" if conf else "worked"
        counts = {k: 0 for k in MISSING}
        counts["grid"] = db.execute(f"SELECT COUNT(*) FROM wl_qso WHERE (grid IS NULL OR grid = ''){bw}", ba).fetchone()[0]
        counts["unconfirmed"] = db.execute(f"SELECT COUNT(*) FROM wl_qso WHERE NOT {CONF_SQL}{bw}", ba).fetchone()[0]
        counts["entity"] = db.execute(f"SELECT COUNT(*) FROM wl_qso WHERE entity IS NULL{bw}", ba).fetchone()[0]
        items, total = [], 0
        if missing:
            w = {"grid": "(grid IS NULL OR grid = '')", "unconfirmed": f"NOT {CONF_SQL}", "entity": "entity IS NULL"}[missing]
            total = counts[missing]
            items = [dict(zip(("call", "time", "band", "mode", "grid", "country", "lotw", "qsl"), r)) for r in db.execute(
                f"""SELECT call, time, band, mode, grid, country, lotw, qsl FROM wl_qso WHERE {w}{bw}
                    ORDER BY time DESC LIMIT ? OFFSET ?""", ba + [max(1, min(int(limit), 250)), max(0, int(offset))])]
        summ = summary(db)
        summ["grids"] = db.execute("SELECT COUNT(DISTINCT substr(UPPER(grid), 1, 4)) FROM wl_qso WHERE grid != ''").fetchone()[0]
        summ["grids_confirmed"] = db.execute(f"SELECT COUNT(DISTINCT substr(UPPER(grid), 1, 4)) FROM wl_qso WHERE grid != '' AND {CONF_SQL}").fetchone()[0]
        # Felder, die Hesperos gehört hat, aber im Logbuch fehlen (letzte heard_days Tage)
        heard = {}
        try:
            since = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - heard_days * 86400))
            import stations as ST
            for g, n in db.execute(f"""SELECT substr(UPPER(grid), 1, 4) g, COUNT(DISTINCT call) FROM {ST.heard_from(db, since, bool(ba))}
                                       WHERE time >= ? AND grid IS NOT NULL AND grid != ''{bw} GROUP BY g""", [since] + ba):
                if g and _GRID4.match(g) and g not in grids:
                    heard[g] = n
        except sqlite3.Error:
            pass                                        # noch nie etwas gehört
    finally:
        db.close()
    return {"summary": summ, "per_band": per_band, "grids": grids, "heard_grids": heard, "missing_counts": counts,
            "missing_labels": MISSING, "items": items, "total": total, "band": band, "missing": missing,
            "bands": [x["band"] for x in per_band], "heard_days": heard_days}


CONTINENTS = ("EU", "NA", "SA", "AF", "AS", "OC", "AN")
# ---------------------------------------------------------------- Diplome und Contests (1.8.92, Teil D Schritt 5)
US_STATES = ("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
             "OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY").split()
US_ENTITIES = ("K", "KL", "KH6")                 # Festland, Alaska, Hawaii (Präfixe der Länderdatei)
DXCC_BANDS = ("160m", "80m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m")
_AW = {"key": None, "data": None}


def _award_rows():
    """Je QSO: (call, band, entity, cq, cont, state, conf) – CQ-Zone und Kontinent aus dem QSO, sonst aus der
    Länderdatei (genaues Rufzeichen kann eine eigene Zone haben). Zwischengespeichert wie der Index."""
    import cty as CTY
    cdb = CTY.load()
    db = _db()
    try:
        key = (db.execute("SELECT COUNT(*), MAX(id), SUM(lotw = 'Y' OR qsl = 'Y') FROM wl_qso").fetchone(),
               CTY.FILE.stat().st_mtime if CTY.FILE.exists() else None)
        if _AW["key"] == key:
            return _AW["data"]
        rows = []
        for call, band, ent, cqz, cont, st, lw, ql in db.execute(
                "SELECT call, band, entity, cqz, UPPER(cont), UPPER(state), lotw, qsl FROM wl_qso"):
            e = CTY.lookup(call, cdb) if cdb and (not cqz or not cont) else None
            rows.append((call, band, ent, cqz or (e or {}).get("cq"), cont if cont in CONTINENTS else (e or {}).get("cont"),
                         st or "", lw == "Y" or ql == "Y"))
    finally:
        db.close()
    _AW.update(key=key, data=rows)
    return rows


def _heard_now(hours=24):
    """Was Hesperos in den letzten Stunden gehört hat: Gebiet, Zone, Kontinent je Rufzeichen (für „gerade hörbar“)."""
    import cty as CTY
    cdb = CTY.load()
    if not cdb:
        return []
    since = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - hours * 3600))
    db = _db()
    try:
        try:
            import stations as ST
            calls = db.execute(f"SELECT call, group_concat(DISTINCT band), MAX(time) FROM {ST.heard_from(db, since)} WHERE time >= ? GROUP BY call", (since,)).fetchall()
        except sqlite3.Error:
            calls = []
    finally:
        db.close()
    out = []
    for call, bands, last in calls:
        e = CTY.lookup(call, cdb)
        if e:
            out.append({"call": call, "bands": (bands or "").split(","), "entity": e["prefix"], "name": e["name"],
                        "cq": e["cq"], "cont": e["cont"], "last": last})
    return out


def awards():
    """Diplom-Stand aus dem Logbuch: DXCC (100), DXCC je Band (5BDXCC), WAZ (40 Zonen), WAC (6 Kontinente),
    WAS (50 US-Staaten), Locator-Felder (VUCC 6 m / 2 m: 100 bzw. 100 Felder). Je Diplom: gearbeitet, bestätigt,
    Ziel, was fehlt (kurz) und was davon Hesperos in den letzten 24 h gehört hat. Sortiert: am nächsten dran zuerst."""
    rows = _award_rows()
    heard = _heard_now()
    def tally(keyf, flt=lambda r: True):
        w, c = set(), set()
        for r in rows:
            if not flt(r):
                continue
            k = keyf(r)
            if k in (None, ""):
                continue
            w.add(k)
            if r[6]:
                c.add(k)
        return w, c
    out = []
    # DXCC
    w, c = tally(lambda r: r[2])
    hn = sorted({(h["entity"], h["name"]) for h in heard if h["entity"] not in w})
    out.append({"id": "dxcc", "name": "DXCC", "what": "Länder", "target": 100, "worked": len(w), "confirmed": len(c),
                "missing": None, "heard": [{"key": k, "label": n, "calls": [h["call"] for h in heard if h["entity"] == k][:5]} for k, n in hn][:20],
                "unconfirmed": sorted(w - c)[:40]})
    # DXCC je Band (5BDXCC: 80/40/20/15/10)
    per = []
    for b in DXCC_BANDS:
        wb, cb = tally(lambda r: r[2], lambda r, b=b: r[1] == b)
        if wb:
            per.append({"band": b, "worked": len(wb), "confirmed": len(cb),
                        "heard": sorted({h["entity"] for h in heard if b in h["bands"] and h["entity"] not in wb})[:10]})
    if per:
        five = [x for x in per if x["band"] in ("80m", "40m", "20m", "15m", "10m")]
        out.append({"id": "5bdxcc", "name": "5BDXCC", "what": "Länder je Band (80/40/20/15/10 m)", "target": 500,
                    "worked": sum(min(100, x["worked"]) for x in five), "confirmed": sum(min(100, x["confirmed"]) for x in five),
                    "bands": per, "missing": None, "heard": []})
    # WAZ
    w, c = tally(lambda r: r[3])
    miss = [z for z in range(1, 41) if z not in w]
    out.append({"id": "waz", "name": "WAZ", "what": "CQ-Zonen", "target": 40, "worked": len(w), "confirmed": len(c),
                "missing": [str(z) for z in miss],
                "heard": [{"key": str(z), "label": f"Zone {z}", "calls": [h["call"] for h in heard if h["cq"] == z][:5]}
                          for z in miss if any(h["cq"] == z for h in heard)],
                "unconfirmed": [str(z) for z in sorted(w - c)]})
    # WAC
    six = ("EU", "NA", "SA", "AF", "AS", "OC")
    w, c = tally(lambda r: r[4] if r[4] in six else None)
    miss = [x for x in six if x not in w]
    out.append({"id": "wac", "name": "WAC", "what": "Kontinente", "target": 6, "worked": len(w), "confirmed": len(c),
                "missing": miss, "heard": [{"key": x, "label": x, "calls": [h["call"] for h in heard if h["cont"] == x][:5]}
                                           for x in miss if any(h["cont"] == x for h in heard)],
                "unconfirmed": sorted(w - c)})
    # WAS (nur sinnvoll mit US-QSOs)
    w, c = tally(lambda r: r[5] if r[5] in US_STATES else None, lambda r: r[2] in US_ENTITIES)
    if w:
        out.append({"id": "was", "name": "WAS", "what": "US-Staaten", "target": 50, "worked": len(w), "confirmed": len(c),
                    "missing": [x for x in US_STATES if x not in w], "heard": [], "unconfirmed": sorted(w - c)})
    # Locator-Felder auf 6 m und 2 m (VUCC: 100 Felder)
    db = _db()
    try:
        for b in ("6m", "2m", "70cm"):
            g = db.execute(f"""SELECT COUNT(DISTINCT substr(UPPER(grid), 1, 4)), COUNT(DISTINCT CASE WHEN {CONF_SQL}
                               THEN substr(UPPER(grid), 1, 4) END) FROM wl_qso WHERE band = ? AND grid != ''""", (b,)).fetchone()
            if g[0]:
                out.append({"id": f"vucc_{b}", "name": f"VUCC {b}", "what": "Locator-Felder", "target": 100 if b != "70cm" else 50,
                            "worked": g[0], "confirmed": g[1], "missing": None, "heard": []})
    finally:
        db.close()
    for x in out:
        x["progress"] = round(min(1.0, x["confirmed"] / x["target"]), 3) if x["target"] else 0
        x["done"] = x["confirmed"] >= x["target"]
    # Vorschlag: nicht erreicht, am nächsten dran zuerst (gearbeitet zählt halb mit)
    out.sort(key=lambda x: (x["done"], -((x["confirmed"] + 0.5 * (x["worked"] - x["confirmed"])) / x["target"])))
    return {"awards": out, "heard_calls": len(heard)}


def contests():
    """Laufende und kommende Contests (afu.tools-Kalender, 7 Tage) auf den Bändern, auf denen du laut Logbuch arbeitest."""
    try:
        import afutools as AFT
        cv = AFT.calendar_view()
    except Exception:
        cv = {"on": False}
    if not cv.get("on"):
        return {"on": False}
    db = _db()
    try:
        mine = {r[0] for r in db.execute("SELECT DISTINCT band FROM wl_qso WHERE band != ''")}
    finally:
        db.close()
    out = []
    for x in cv.get("contests") or []:
        bands = [str(b).lower() for b in x.get("bands") or []]
        hit = [b for b in bands if b in mine]
        if hit or not bands:
            out.append({k: x.get(k) for k in ("name", "start", "end", "mode", "url", "running")} | {"bands": hit or bands})
    return {"on": True, "contests": out, "my_bands": sorted(mine, key=_band_order), "attribution": cv.get("attribution")}
_PROP = {"key": None, "data": None, "t": 0.0}


def propagation(band, days=30, local=False):
    """Ausbreitung für ein Band (1.8.90): je Kontinent und Stunde (UTC bzw. Ortszeit des Pi) die QSOs laut Logbuch
    (alle Jahre) und die Rufzeichen, die Hesperos in den letzten „days“ Tagen gehört hat. Dazu, wohin es zur jetzigen
    Stunde laut beiden geht. 10 min zwischengespeichert."""
    import cty as CTY
    band = str(band or "").lower()
    if not _BAND.match(band):
        raise ValueError("Band unbekannt")
    days = days if days in (7, 30, 90) else 30
    key = (band, days, local)
    if _PROP["key"] == key and time.time() - _PROP["t"] < 600:
        return _PROP["data"]
    cdb = CTY.load() or {"entities": {}}
    ents = cdb.get("entities") or {}
    T = "datetime(time, 'localtime')" if local else "time"
    qso = {c: [0] * 24 for c in CONTINENTS}
    heard = {c: [0] * 24 for c in CONTINENTS}
    db = _db()
    try:
        for ent, cont, h, n in db.execute(f"""SELECT entity, UPPER(cont), CAST(substr({T}, 12, 2) AS INTEGER) h, COUNT(*)
                                             FROM wl_qso WHERE band = ? GROUP BY entity, UPPER(cont), h""", (band,)):
            c = cont if cont in qso else (ents.get(ent) or {}).get("cont")
            if c in qso and h is not None and 0 <= h < 24:
                qso[c][h] += n
        since = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - days * 86400))
        seen, memo = set(), {}
        try:
            import stations as ST
            rows = db.execute(f"""SELECT call, CAST(substr({T}, 12, 2) AS INTEGER) h FROM {ST.heard_from(db, since, True)}
                                  WHERE time >= ? AND band = ? GROUP BY call, h""", (since, band)).fetchall()
        except sqlite3.Error:
            rows = []
        for call, h in rows:
            if call not in memo:
                memo[call] = (CTY.lookup(call, cdb) or {}).get("cont") if cdb.get("entities") else None
            c = memo[call]
            if c in heard and h is not None and 0 <= h < 24 and (call, h) not in seen:
                seen.add((call, h))
                heard[c][h] += 1
    finally:
        db.close()
    now_h = time.localtime().tm_hour if local else time.gmtime().tm_hour
    rank = lambda m: [c for c in sorted(CONTINENTS, key=lambda c: -m[c][now_h]) if m[c][now_h]]
    out = {"band": band, "days": days, "local": local, "now_hour": now_h, "qso": qso, "heard": heard,
           "now_qso": rank(qso), "now_heard": rank(heard), "qso_total": sum(map(sum, qso.values())),
           "heard_total": sum(map(sum, heard.values()))}
    _PROP.update(key=key, data=out, t=time.time())
    return out


def _band_order(b):
    m = re.match(r"^(\d+(?:\.\d+)?)(m|cm|mm)$", b or "")
    if not m:
        return 1e9
    v = float(m.group(1))
    return -(v if m.group(2) == "m" else v / 100 if m.group(2) == "cm" else v / 1000)


# ---------------------------------------------------------------- Zustand und Abruf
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


def forget():
    """Schlüssel entfernt oder anderes Wavelog: abgeholte QSOs und Stand verwerfen."""
    with _LOCK:
        db = _db()
        try:
            db.execute("DELETE FROM wl_qso")
            db.commit()
        finally:
            db.close()
        try:
            STATE.unlink()
        except FileNotFoundError:
            pass
    _expiry_notice(None)                                # kein Schlüssel mehr: Ablauf-Hinweis weg


def due(settings=None, now=None):
    """Welcher Abruf fällig ist: None, "delta" oder "full"."""
    c = config(settings)
    if not (c["url"] and c["api_key"] and c["stations"] and c["interval"]):
        return None
    st, now = state(), now or time.time()
    if st.get("error") and now - st.get("tried", 0) < RETRY_S:
        return None
    hour = time.localtime(now).tm_hour
    if not st.get("last_full") or (hour in FULL_HOURS and now - st["last_full"] > FULL_MIN_S):
        return "full"
    if now - st.get("last", 0) >= c["interval"] * 60 - 30:
        return "delta"
    return None


def fetch(settings=None, log=None, full=False):
    """Abruf je gewähltem Standort. full: alles neu (Bestätigungen, Korrekturen, Gelöschtes)."""
    import cty as CTY
    c = config(settings)
    if not (c["url"] and c["api_key"] and c["stations"]):
        return None
    if not _LOCK.acquire(blocking=False):
        return None                                     # läuft schon
    try:
        st, now = state(), time.time()
        st["tried"] = now
        marks = st.get("marks") or {}
        cdb = CTY.load()
        got, db = 0, _db()
        try:
            v2 = api_version(c["api_key"]) == "v2"
            if v2 and (full or not st.get("expires_checked") or now - st["expires_checked"] > 20 * 3600):
                st.update(expires=_token2(c["url"], c["api_key"]), expires_checked=now)    # Rechte noch da? Ablauf?
            for sid in c["stations"]:
                start = 0 if full else int(marks.get(str(sid), 0))
                if v2:
                    rows, last = _fetch2(c["url"], c["api_key"], sid, start, cdb, timeout=300 if full or not start else 60)
                else:
                    r = _api(c["url"], "get_contacts_adif", {"key": c["api_key"], "station_id": str(sid), "fetchfromid": start},
                             timeout=300 if full or not start else 60)
                    if not isinstance(r, dict) or ("adif" not in r and r.get("exported_qsos") not in (0, "0")):
                        raise RuntimeError("Wavelog: " + str((r or {}).get("message") or "unerwartete Antwort")[:120])
                    rows = [x for x in (_row(sid, q, cdb) for q in parse_adif(r.get("adif") or "")) if x]
                    last = int(r["lastfetchedid"]) if str(r.get("lastfetchedid") or "").isdigit() else 0
                _store(db, sid, rows, full)
                got += len(rows)
                if last > 0:
                    marks[str(sid)] = last
            db.commit()
            summ = summary(db)
        finally:
            db.close()
        st.update(marks=marks, last=now, error=None, error_since=None, summary=summ)
        _expiry_notice(st.get("expires") if api_version(c["api_key"]) == "v2" else None)
        if full:
            st["last_full"] = now
        _save_state(st)
        _notice_clear()
        if log:
            log("INFO", "wavelog", "wavelog_full" if full else "wavelog_fetched", qsos=got, total=summ["qsos"],
                entities=summ["entities"], confirmed=summ["confirmed"])
        return {"ok": True, "qsos": got, "summary": summ}
    except Exception as e:
        msg = str(e)[:300]
        st = state()
        st.update(tried=time.time(), error=msg, error_since=st.get("error_since") or time.time())
        _save_state(st)
        if log:
            log("WARN", "wavelog", "wavelog_failed", error=msg)
        if time.time() - st["error_since"] > NOTICE_AFTER_S:
            _notice_raise(msg)
        return {"ok": False, "error": msg}
    finally:
        _LOCK.release()


def _fetch2(url, key, sid, start, cdb, timeout=60):
    """API v2: ADIF ab since_id, seitenweise (höchstens 5000 je Abruf), bis nichts mehr kommt. Rückgabe (Zeilen, letzte ID)."""
    rows, last = [], start
    for _ in range(1000):                               # Notbremse: 5 Mio. QSOs
        d, _m = _api2(url, "qso", key, {"station_id": sid, "since_id": last, "format": "adif", "per_page": 5000}, timeout=timeout)
        d = d if isinstance(d, dict) else {}
        n = int(d.get("exported") or 0)
        rows += [x for x in (_row(sid, q, cdb) for q in parse_adif(d.get("adif") or "")) if x]
        nxt = int(d["lastfetchedid"]) if str(d.get("lastfetchedid") or "").isdigit() else last
        if n == 0 or nxt <= last:                       # bis eine leere Seite kommt – auch falls Wavelog weniger als
            return rows, max(last, nxt)                  # 5000 je Seite liefert (Vorgabe für ADIF: 1000)
        last = nxt
    return rows, last


def _expiry_notice(exp):
    """v2-Schlüssel mit Ablaufdatum: zwei Wochen vorher ein Hinweis, danach von selbst wieder weg (neuer Schlüssel)."""
    try:
        import notices as NT
        if exp and exp - time.time() < EXPIRY_WARN_S:
            day = time.strftime("%d.%m.%Y", time.gmtime(exp))
            NT.raise_("wavelog_token", "warn", "software", f"Wavelog-Schlüssel läuft am {day} ab",
                      detail="Danach holt Hesperos keine QSOs mehr aus dem Logbuch.",
                      fix="In Wavelog (Benutzermenü → API) einen neuen v2-Schlüssel mit „qso:read“ und „station:read“ anlegen und "
                          "unter Einstellungen → Dienste & Teilen → Logbuch (Wavelog) eintragen.")
        elif NT.is_active("wavelog_token"):
            NT.clear("wavelog_token", "Wavelog-Schlüssel erneuert")
    except Exception:
        pass


def tick(settings=None, log=None):
    """Aus der Viertelstunden-Schleife des Webservers: Länderdatei und fälliger Abruf."""
    import cty as CTY
    if config(settings)["api_key"] and CTY.refresh(log=log) and CTY.load():
        n = reassign_entities()
        if log and n:
            log("INFO", "wavelog", "wavelog_entities", qsos=n)
    kind = due(settings)
    if kind:
        return fetch(settings, log, full=kind == "full")
    return None


def _notice_raise(msg):
    try:
        import notices as NT
        NT.raise_("wavelog", "warn", "software", "Wavelog seit über einem Tag nicht erreichbar", detail=msg,
                  fix="Adresse und Schlüssel unter Einstellungen → Dienste & Teilen → Logbuch (Wavelog) prüfen – "
                      "läuft das Wavelog, und erreicht der Pi es im Netz?")
    except Exception:
        pass


def _notice_clear():
    try:
        import notices as NT
        if NT.is_active("wavelog"):
            NT.clear("wavelog", "Wavelog wieder erreichbar")
    except Exception:
        pass

