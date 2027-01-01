#!/usr/bin/env python3
"""
Hesperos DX – Webserver und JSON-API.

Alles, was das Dashboard anzeigt, kommt live aus der Datenbank und den
Dateien in reports/. Es wird kein statischer Report mehr gebaut.
Zeiten: durchgehend UTC (ISO-8601 mit +00:00).
"""
import io
import json
import re
import os
import time
import mimetypes
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")
import sqlite3
import subprocess
import sys
import threading
import wave
from collections import OrderedDict
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote

import numpy as np
from scipy.signal import butter, sosfiltfilt, resample_poly

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live as LIVE
import applog as APPLOG
import devices as DEV
import notify as NOTIFY
import auth as AUTH
import housekeeping as HK
import sysmon as SYSMON
import sticks as STK
import stations as ST
import mesh as MESH
import backup as BK
import settings_io as SIO
import bandplan as BPL

BASE = Path(__file__).resolve().parent.parent
REPORTS = BASE / "reports"
WEB = BASE / "web"
RECORDINGS = BASE / "recordings"
SETTINGS = BASE / "config" / "web_settings.json"
SCANNER_CONFIG = BASE / "config" / "scanner.json"
TRIGGER = BASE / "data" / "scan_now.trigger"
import rundir as RD                              # Laufzeit-Dateien im RAM
STATUSFILE = RD.status_file()
try:                                                       # Version beim Start dieses Prozesses (1.8.146)
    RUN_VERSION = (BASE / "VERSION").read_text().strip()
except OSError:
    RUN_VERSION = ""
LOCKFILE = BASE / "data" / "scan.lock"
DB = BASE / "data" / "scanner.db"

# 0 = automatischer Scan aus
ALLOWED_INTERVALS = [0, 2, 3, 5, 10, 15, 30, 60, 120, 240, 480]
RASTERS = {"normal": "normal", "fein": "fein (¾ Schritt)", "sehr_fein": "sehr fein (½ Schritt)"}

MODE_LABELS = {
    "cw": "CW", "digital": "Digital", "ft8": "FT8", "ft4": "FT4",
    "wspr": "WSPR", "rtty": "RTTY", "voice": "Sprache", "sstv": "SSTV",
    "beacon": "Bake", "fm": "FM", "sat": "Satellit", "data": "Daten",
    "carrier": "Dauerträger", "noise": "Störung/Breitband", "am": "AM", "wfm": "UKW-Rundfunk", "relais": "Relais",
    "aprs": "APRS", "pocsag": "Pager", "dv": "Digitalfunk",
    "unknown": "Unbekannt", "": "Unbekannt",
}


# ------------------------------------------------------------------ Helfer


class _Server(ThreadingHTTPServer):
    """Warteschlange für neue Verbindungen: 128 statt 5 (Standard von socketserver). Mit 5 liefen bei vielen
    gleichzeitigen Abfragen (Live: Wasserfall und Status jede Sekunde, dazu Trefferliste, Hinweise …) neue Verbindungen
    über – der Kernel meldete „Possible SYN flooding on port 8080“, der Browser „NetworkError“ bzw. das Dashboard
    „Server nicht erreichbar“, obwohl der Dienst lief."""
    request_queue_size = 128
    daemon_threads = True

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path, default):
    if Path(path) == SETTINGS:                           # merkt sich den Stand – write_json schreibt nur die Änderungen
        return SIO.read(path, default)
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path, data):
    path = Path(path)
    if path == SETTINGS:                                 # gleichzeitige Änderungen überschreiben sich nicht (1.8.98)
        SIO.write(path, data)
        return
    if not path.parent.is_dir():                         # RAM-Ordner geleert (RemoveIPC): neu anlegen
        RD.ensure() if path.parent == RD.directory() else path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def db_connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    # WAL mit synchronous=NORMAL: nicht bei jedem Schreiben auf die Karte zwingen (fsync), nur beim Checkpoint –
    # die Datenbank bleibt auch bei Stromausfall heil, verloren gehen höchstens die letzten Sekunden (1.8.136)
    db.execute("PRAGMA synchronous=NORMAL")
    return db


def _db_keep(path, held, ino):
    """Ruhende Verbindung zu einer Datenbank: öffnen, sobald es sie gibt; neu, wenn die Datei ersetzt wurde.
    → (Verbindung oder None, Inode)."""
    try:
        cur = os.stat(path).st_ino if Path(path).exists() else None
        if held is not None and cur != ino:
            held.close()
            held = None
        if held is None and cur is not None:
            held = sqlite3.connect(path, timeout=10, check_same_thread=False)
            held.execute("SELECT 1 FROM sqlite_master LIMIT 1").close()
            ino = cur
    except Exception as e:
        APPLOG.log("WARN", "webapp", "db_keeper_failed", error=f"{type(e).__name__}: {e}")
        try:
            if held is not None:
                held.close()
        except Exception:
            pass
        held = None
    return held, ino


def db_keeper_loop(every=60, rounds=None):
    """Eine ruhende Verbindung zu scanner.db offen halten (1.8.28). Schließt die letzte Verbindung, löscht SQLite
    scanner.db-wal und -shm; die nächste legt sie neu an – bei den vielen kurzen Abfragen des Dashboards gut
    2000-mal pro Stunde, jedes Mal Verzeichnis- und Journal-Schreiben auf der Karte. Mit dieser einen offenen
    Verbindung bleiben beide Dateien stehen. Sie hält keine Lesesperre (Abfrage sofort beendet), Checkpoints
    laufen also normal. Wird die Datei ersetzt (Sicherung eingespielt), öffnet sie die neue.
    1.8.283: ebenso beacons.db – die Seite „Baken“ schrieb sonst bei jedem Abruf rund 0,1 MB, während einer Runde alle 5 s."""
    import beacons as BC
    held, bc, n = (None, None), (None, None), 0
    while rounds is None or n < rounds:
        n += 1
        held = _db_keep(DB, *held)
        bc = _db_keep(BC.DB, *bc)
        time.sleep(every)
    return held[0]


def ensure_schema():
    db = sqlite3.connect(DB, timeout=10)
    # frische Installation: Tabellen anlegen wie scanner.py, damit die Spalten unten greifen
    db.execute("""CREATE TABLE IF NOT EXISTS scan (id INTEGER PRIMARY KEY, time TEXT NOT NULL,
        band TEXT NOT NULL, center_hz INTEGER NOT NULL, noise_db REAL NOT NULL,
        rms_i REAL NOT NULL, rms_q REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS peak (id INTEGER PRIMARY KEY, scan_id INTEGER NOT NULL,
        rf_hz REAL NOT NULL, offset_hz REAL NOT NULL, level_db REAL NOT NULL, snr_db REAL NOT NULL,
        recording_path TEXT)""")
    for col, typ in (
        ("recording_path", "TEXT"), ("protected", "INTEGER NOT NULL DEFAULT 0"),
        ("segment_id", "TEXT"), ("mode", "TEXT"), ("sideband", "TEXT"),
        ("carrier_delta_hz", "REAL"), ("note", "TEXT"), ("rec_center_hz", "REAL"),
        ("audio", "TEXT"), ("audio_score", "REAL"),
        ("sstv_call", "TEXT"),                                   # Rufzeichen auf dem SSTV-Bild (1.8.80, SWL-Log)
    ):
        try:
            db.execute(f"ALTER TABLE peak ADD COLUMN {col} {typ}")
        except sqlite3.OperationalError:
            pass
    db.execute("""CREATE TABLE IF NOT EXISTS run (
        id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT,
        duration_s INTEGER, status TEXT, peaks INTEGER DEFAULT 0, rejected INTEGER DEFAULT 0, error TEXT)""")
    try:
        db.execute("ALTER TABLE run ADD COLUMN schedule TEXT")      # Zeitplan, unter dem der Lauf startete (1.8.20)
    except sqlite3.OperationalError:
        pass
    db.execute("""CREATE TABLE IF NOT EXISTS deletion_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, deleted_at TEXT NOT NULL,
        action TEXT NOT NULL, peak_id INTEGER, band TEXT, rf_hz REAL,
        recording_path TEXT, note TEXT)""")
    ST.ensure_tables(db)                       # gehörte Stationen, Beobachtungsliste
    MESH.ensure_tables(db)                     # MeshCore-Node und -Nachrichten
    db.commit()
    db.close()


def scanner_config():
    """Konfiguration mit dem Bandplan des gewählten Landes – nur lesen! Geschrieben wird mit read_json/write_json
    auf die Datei selbst, damit die Länder-Überlagerung nie in config/scanner.json landet."""
    import bandplan as BP
    return BP.apply(read_json(SCANNER_CONFIG, {"ranges": []}))


# Weiter aufnehmen (Einstellungen → „Weiter aufnehmen“): Schlüssel in config/scanner.json, Grenzen
FOLLOW_KEYS = {"qso_hang_seconds": (1, 30), "qso_max_seconds": (0, 600), "data_follow_hang_seconds": (2, 120),
               "data_follow_max_seconds": (0, 600), "hf_follow_hang_seconds": (2, 60), "hf_follow_max_seconds": (0, 600),
               "hf_voice_max_seconds": (10, 600), "ft8_extra_cycles": (0, 4), "ft8_extra_min_msgs": (1, 50)}


def antennas_effective():
    """Antenne des Scans je Empfänger für die Anzeige (Kurzwelle bei 7 MHz, Stick bei 145 MHz) – aus der
    Antennen-Wahl (1.8.33; vorher Eintrag am Haupt-Stick bzw. an der PMSDR)."""
    import antennas as AN
    return {"pmsdr": AN.label("scan", 7e6, "pmsdr") or "", "rtlsdr": AN.label("scan", 145e6, "rtlsdr") or ""}


def receivers_summary(hw=None):
    """Aufteilung nach der gemeinsamen Regel (bin/receivers.py) für Scan-Kasten und System → Geräte (1.8.277)."""
    import receivers as RX
    try:
        return RX.summary(hw)
    except Exception:
        return {"hf": None, "vhf": None, "ant": {}, "hf_ok": None, "vhf_ok": None}


def _device_auto_once():
    """1.8.277: Gerätewahl des Scans einmal auf „automatisch“ stellen – eine Regel für Scan, Live und Baken. Mit nur einem
    Gerät ändert sich nichts; danach lässt sich wieder fest PMSDR oder Stick wählen."""
    mark = BASE / "data" / "device_auto.done"
    if mark.exists():
        return
    try:
        def fn(st):
            old_ = st.get("active_device")
            st["active_device"] = "auto"
            return old_
        old = SIO.update(SETTINGS, fn)                    # unter der Sperre: Zeitplaner und Bot schreiben auch
        if old != "auto":
            APPLOG.log("INFO", "webapp", "device_auto_set", old=old)
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(str(old or ""), encoding="utf-8")
    except Exception as e:
        APPLOG.log("WARN", "webapp", "device_auto_failed", error=f"{type(e).__name__}: {e}"[:160])


def _main_stick():
    try:
        sticks = STK.overview().get("sticks", [])            # der benutzte Stick (auch eine einspringende Reserve)
        return next((r for r in sticks if r.get("in_use")), None) or next((r for r in sticks if r.get("role") == "main"), None)
    except Exception:
        return None


def device_labels():
    """Gerätenamen für die Oberfläche (Bezeichnung und Antenne unter System → Geräte änderbar)."""
    cfg = scanner_config()
    lab = {"pmsdr": "PMSDR", "rtlsdr": "RTL-SDR", **(cfg.get("device_labels") or {})}
    if lab.get("rtlsdr") in ("", "RTL-SDR"):                  # ohne eigene Bezeichnung: Name des Haupt-Sticks
        main = _main_stick()
        if main and main.get("label"):
            lab["rtlsdr"] = main["label"]
    ant = antennas_effective()
    rng = {"pmsdr": "Kurzwelle", "rtlsdr": "VHF/UHF"}
    return {k: f"{lab[k]} ({rng[k]}{', ' + ant[k] if ant.get(k) else ''})" for k in ("pmsdr", "rtlsdr")}


def restricted_allowed():
    return bool(scanner_config().get("allow_restricted_bands"))


def restricted_ranges():
    """Frequenzbereiche gesperrter Bänder (leer, wenn freigeschaltet)."""
    cfg = scanner_config()
    if cfg.get("allow_restricted_bands"):
        return []
    return [(int(b["start_hz"]), int(b["stop_hz"])) for b in cfg.get("ranges", []) if b.get("legal") == "restricted"]


def check_not_restricted(freq_hz):
    for a, b in restricted_ranges():
        if a - 5000 <= int(freq_hz) <= b + 5000:
            raise ValueError(f"{int(freq_hz)/1e6:.4f} MHz liegt in einem Band, dessen Mithören in vielen Ländern "
                             "verboten ist (z. B. Flugfunk) – gesperrt. Freischalten nur, wo es erlaubt ist: "
                             "allow_restricted_bands in config/scanner.json")


def bandplan():
    cfg = scanner_config()
    out = []
    for b in cfg.get("ranges", []):
        if b.get("legal") == "restricted" and not cfg.get("allow_restricted_bands"):
            continue                       # gesperrte Bänder erscheinen gar nicht
        if b.get("satellite"):
            try:
                import satellites as SAT
                b = dict(b, segments=SAT.segments_for_bandplan())
            except Exception:
                pass
        out.append({
            "name": str(b["name"]),
            "device": str(b.get("device", "pmsdr")),
            "legal": str(b.get("legal", "amateur")),
            "start_hz": int(b["start_hz"]),
            "stop_hz": int(b["stop_hz"]),
            "segments": [
                {
                    "id": str(s["id"]),
                    "label": str(s.get("label", s["id"])),
                    "mode": str(s.get("mode", "unknown")),
                    "mode_label": MODE_LABELS.get(str(s.get("mode", "")), str(s.get("mode", ""))),
                    "sideband": s.get("sideband"),
                    "ranges": s.get("ranges", []),
                    "frequencies_hz": s.get("frequencies_hz", []),
                    "offset_hz": s.get("offset_hz"),
                    "note": s.get("note", ""),
                    "legal": str(s.get("legal", b.get("legal", "amateur"))),
                }
                for s in b.get("segments", []) if s.get("id")
            ],
        })
    try:                                   # Kurzwellen-Rundfunk laut EiBi: eigener Chip wie „Satelliten“
        import eibi as EI
        e = EI.pseudo_band()
        out.append({k: e[k] for k in ("name", "device", "legal", "start_hz", "stop_hz", "segments")})
        out[-1]["eibi"] = True
    except Exception:
        pass
    return out


# ------------------------------------------------------------------ Einstellungen

def own_frequencies_out(data, plan):
    """Eigene Frequenzen mit dem Band, in dem sie liegen (oder None – dann erscheinen sie nirgends)."""
    out = []
    for f in data.get("own_frequencies") or []:
        hz = int(f.get("freq_hz", 0))
        band = next((b["name"] for b in plan if b["start_hz"] <= hz <= b["stop_hz"] and not b.get("eibi")
                     and any(sg["id"] == "own_" + str(f.get("id")) for sg in b["segments"])), None)
        out.append(dict(f, band=band))
    return out


def save_own_frequencies(items):
    """Liste prüfen und speichern: Name 1–24 Zeichen, Frequenz in MHz in einem Band des Bandplans (nicht in einem
    gesperrten Bereich), Betriebsart aus der Liste; höchstens 50."""
    import bandplan as BP
    if not isinstance(items, list) or len(items) > 50:
        raise ValueError("Höchstens 50 eigene Frequenzen")
    cfg = BP._apply_country(read_json(SCANNER_CONFIG, {"ranges": []}))
    out, seen = [], set()
    for i, f in enumerate(items):
        name = str(f.get("name", "")).strip()[:24]
        try:
            hz = int(round(float(str(f.get("mhz", f.get("freq_hz", 0) / 1e6 if f.get("freq_hz") else 0)).replace(",", ".")) * 1e6))
        except (TypeError, ValueError):
            raise ValueError("Frequenz in MHz angeben, z. B. 145.5500")
        if not name:
            raise ValueError("Name angeben (z. B. Vereinsfrequenz)")
        band = next((r for r in cfg.get("ranges", []) if not r.get("satellite") and int(r.get("start_hz", 0)) <= hz <= int(r.get("stop_hz", 0))), None)
        if not band:
            raise ValueError(f"{hz / 1e6:.4f} MHz liegt in keinem Band des Bandplans – nur Frequenzen in einem Band lassen sich abscannen")
        check_not_restricted(hz)
        mode = str(f.get("mode") or "fm")
        if mode not in BP.OWN_MODES:
            raise ValueError("Unbekannte Betriebsart")
        fid = str(f.get("id") or "")
        if not fid or fid in seen or not fid.isalnum():
            fid = f"{int(time.time() * 1000) % 10**9}{i}"
        seen.add(fid)
        out.append({"id": fid, "name": name, "freq_hz": hz, "mode": mode})
    st = read_json(SETTINGS, {})
    st["own_frequencies"] = out
    write_json(SETTINGS, st)
    return out


def load_settings():
    plan = bandplan()
    names = [b["name"] for b in plan]
    data = read_json(SETTINGS, {})
    try:
        interval = int(data.get("scan_interval_minutes", 120))
    except Exception:
        interval = 120
    if interval not in ALLOWED_INTERVALS:
        interval = 120
    selected = [str(x) for x in data.get("selected_bands", []) if str(x) in names]
    raw_segments = data.get("selected_segments", {})
    segments = {}
    for b in plan:
        ids = {s["id"] for s in b["segments"]}
        chosen = raw_segments.get(b["name"], ["all"]) if isinstance(raw_segments, dict) else ["all"]
        if not isinstance(chosen, list) or not chosen:
            chosen = ["all"]
        chosen = [str(x) for x in chosen if str(x) == "all" or str(x) in ids]
        segments[b["name"]] = ["all"] if (not chosen or "all" in chosen) else chosen
    choice = DEV.device_choice(data)
    hw = DEV.detect_hardware()
    return {
        "scan_interval_minutes": interval,
        "allowed_intervals": ALLOWED_INTERVALS,
        "selected_bands": selected,
        "selected_segments": segments,
        "record_seconds": float(scanner_config().get("record_seconds", 5.0)),
        "my_locator": str(data.get("my_locator", "") or "").upper(),
        "my_call": str(data.get("my_call", "") or "").upper(),
        "station_name": __import__("station").name(data),
        "station_hostname": __import__("socket").gethostname(),
        "pskreporter": bool(data.get("pskreporter")),
        "watchlist": data.get("watchlist") or [],
        "mesh_bot": __import__("meshbot").cfg(data),
        "mesh_bot_blocks": __import__("meshbot").blocks_list(),             # gesperrte Absender (1.8.152)
        "xota": __import__("xota").config(data),
        "own_frequencies": own_frequencies_out(data, plan),
        "afutools": __import__("afutools").public_config(data),   # ohne Schlüssel
        "wavelog": __import__("wavelog").public_config(data),     # ohne Schlüssel (1.8.86)
        "own_modes": __import__("bandplan").OWN_MODES,
        "schedules": data.get("schedules") or [],
        "watch_events": ST.EVENTS,
        "watch_bands": watch_bands(),                                     # Bänder mit FT8/FT4 (Bandöffnung, 1.8.210)
        "pi_time": time.strftime("%H:%M", time.localtime()), "pi_tz": time.strftime("%Z"),
        "time_mode": __import__("timefmt").mode(data), "pi_tzname": __import__("timefmt").tzname(),
        "schedule_active": _active_schedule_info(data),
        "band_profiles": band_profile_state(data, selected, segments),
        "schedule_status": schedules_info(data),
        "scan_raster": {d: (str((data.get("scan_raster") or {}).get(d, "normal"))
                            if str((data.get("scan_raster") or {}).get(d, "normal")) in RASTERS else "normal")
                        for d in ("pmsdr", "rtlsdr")},
        "rasters": RASTERS,
        "cleanup_auto_days": int(data.get("cleanup_auto_days") or 0),
        "allow_restricted": restricted_allowed(),
        "sat_prio": {k: v for k, v in (data.get("sat_prio") or {}).items() if v == "pin" or str(v).isdigit()},
        "sat_gain": data.get("sat_gain"),
        "sat_beam_prefer": data.get("sat_beam_prefer", True),
        "sat_horizon": _sat_limits(data)[0], "sat_min_el": _sat_limits(data)[1],
        "ui_lang": data.get("ui_lang"),
        "country": BPL.country(data), "country_suggest": BPL.suggest(data.get("my_locator")),
        "countries": [{"code": k, "name": v["name"], "region": v["region"],
                       "note": ((BPL.profile(k) or {}).get("note") or ""),
                       "source": ((BPL.profile(k) or {}).get("source") or "")} for k, v in BPL.COUNTRIES.items()],
        "active_device": DEV.resolve_device(choice, hw),
        "active_device_choice": choice,
        "hardware": hw,
        "receivers": receivers_summary(hw),                # wer hört Kurzwelle, wer den Rest (1.8.277)
        "notify": {k: ("••••" if k in ("smtp_pass", "ntfy_token", "tg_token") and v else v)
                   for k, v in (data.get("notify") or {}).items()},
        "devices": device_labels(),
        "antennas": antennas_effective(),
        "rtl_caps": (_main_stick() or {}).get("caps"),
        "rtl_serial": (_main_stick() or {}).get("serial"),
        "version": RUN_VERSION or "?",                    # Version dieses laufenden Webservers (1.8.146)
        "live_state": live_state(),
        "follow": {k: scanner_config().get(k) for k in FOLLOW_KEYS},
        "hf_device": {"label": (scanner_config().get("device_labels") or {}).get("pmsdr", ""),
                      "antenna": (scanner_config().get("antennas") or {}).get("pmsdr", "")},
    }


def _sat_limits(data):
    import satellites as SAT
    h, m = SAT.sat_limits(data)
    return int(h), int(m)


# ---------- Profile in „Bänder & Betriebsarten“ (1.8.145) ----------
# Eine Auswahl aus Bändern und Betriebsarten unter einem Namen, z. B. „KW Tag“, „SSTV-Marathon“. Ein Profil wird
# nicht als „aktiv“ gespeichert: es gilt das Profil, das genau der aktuellen Auswahl entspricht – ändert man von
# Hand etwas, gilt „eigene Auswahl“. So gibt es keine zweite Stelle, an der Bänder stehen.
BAND_PROFILE_MAX = 20


def _profile_norm(bands, segments):
    bands = sorted(str(b) for b in bands)
    return bands, {b: sorted(str(x) for x in (segments or {}).get(b) or ["all"]) for b in bands}


def band_profiles(data=None):
    data = read_json(SETTINGS, {}) if data is None else data
    out = []
    for p in data.get("band_profiles") or []:
        if isinstance(p, dict) and str(p.get("name") or "").strip():
            out.append({"name": str(p["name"]).strip()[:30], "bands": [str(b) for b in p.get("bands") or []],
                        "segments": p.get("segments") if isinstance(p.get("segments"), dict) else {}})
    return out[:BAND_PROFILE_MAX]


def band_profile_state(data, selected, segments):
    """Namen der Profile und welches gerade gilt (= der aktuellen Auswahl entspricht)."""
    cur = _profile_norm(selected, segments)
    profs = band_profiles(data)
    active = next((p["name"] for p in profs if _profile_norm(p["bands"], p["segments"]) == cur), "")
    return {"profiles": profs, "active": active}


def band_profile_action(action, name):
    """Profil speichern (aus der aktuellen Auswahl), anwenden oder löschen. Rückgabe: neue Einstellungen."""
    name = str(name or "").strip()
    if not name or len(name) > 30 or any(c in name for c in "<>\"\n\r"):
        raise ValueError("Name des Profils: 1–30 Zeichen")
    st = read_json(SETTINGS, {})
    profs = band_profiles(st)
    cur = load_settings()
    if action == "save":
        if not cur["selected_bands"]:
            raise ValueError("Erst Bänder auswählen – ein leeres Profil hätte nichts zu tun")
        p = {"name": name, "bands": list(cur["selected_bands"]),
             "segments": {b: cur["selected_segments"].get(b, ["all"]) for b in cur["selected_bands"]}}
        profs = [x for x in profs if x["name"] != name]
        if len(profs) >= BAND_PROFILE_MAX:
            raise ValueError(f"Höchstens {BAND_PROFILE_MAX} Profile")
        profs.append(p)
        st["band_profiles"] = profs
        for sc in st.get("schedules") or []:                        # Kopie der Bänder in den Zeitplänen nachziehen
            if sc.get("profile") == name:
                sc["bands"] = list(p["bands"])
        write_json(SETTINGS, st)
        APPLOG.log("INFO", "webapp", "band_profile_saved", name=name, bands=len(p["bands"]))
    elif action == "apply":
        p = next((x for x in profs if x["name"] == name), None)
        if p is None:
            raise ValueError("Profil nicht gefunden")
        save_settings({"selected_bands": p["bands"], "selected_segments": {b: p["segments"].get(b, ["all"]) for b in p["bands"]}})
        _ov_cache["slow"] = None
        APPLOG.log("INFO", "webapp", "band_profile_applied", name=name, bands=len(p["bands"]))
    elif action == "delete":
        if not any(x["name"] == name for x in profs):
            raise ValueError("Profil nicht gefunden")
        used = [str(sc.get("name") or "") for sc in st.get("schedules") or [] if sc.get("profile") == name]
        if used:                                                    # Zeitpläne hängen daran (1.8.149)
            raise ValueError("Profil wird von Zeitplan „" + "“, „".join(used) + "“ benutzt – erst dort ein anderes wählen")
        st["band_profiles"] = [x for x in profs if x["name"] != name]
        write_json(SETTINGS, st)
        APPLOG.log("INFO", "webapp", "band_profile_deleted", name=name)
    else:
        raise ValueError("Aktion: save, apply oder delete")
    return load_settings()


def save_settings(data):
    current = load_settings()
    plan = {b["name"]: b for b in bandplan()}
    out = read_json(SETTINGS, {})
    if "scan_interval_minutes" in data:
        iv = int(data["scan_interval_minutes"])
        if iv not in ALLOWED_INTERVALS:
            raise ValueError("Ungültiges Scanintervall")
        out["scan_interval_minutes"] = iv
    if "selected_bands" in data:
        sel = data["selected_bands"]
        if not isinstance(sel, list):
            raise ValueError("selected_bands muss eine Liste sein")
        out["selected_bands"] = [str(x) for x in sel if str(x) in plan]
    # Änderungen als Einzelschritt auf den GESPEICHERTEN Stand anwenden – eine zweite, ältere
    # Browserseite (Handy + PC) schreibt so nicht mehr ihre veraltete Komplettliste zurück
    if "toggle_band" in data:
        name = str(data["toggle_band"].get("name", ""))
        if name not in plan:
            raise ValueError("Unbekanntes Band")
        cur = [b for b in current["selected_bands"] if b in plan]
        if data["toggle_band"].get("on"):
            cur = [n for n in plan if n == name or n in cur]
        else:
            cur = [n for n in cur if n != name]
        out["selected_bands"] = cur
    if "toggle_segment" in data:
        t = data["toggle_segment"]
        band, sid = str(t.get("band", "")), str(t.get("id", ""))
        if band in plan and sid in {x["id"] for x in plan[band]["segments"]}:
            cur = current["selected_segments"].get(band, ["all"])
            lst = [] if "all" in cur else [x for x in cur if x != "all"]
            lst = [x for x in lst if x != sid] if not t.get("on") else lst + ([sid] if sid not in lst else [])
            data = dict(data)
            data["selected_segments"] = {band: lst or ["all"]}
    if "band_segments" in data:
        band = str(data["band_segments"].get("band", ""))
        ids = data["band_segments"].get("ids") or ["all"]
        if band in plan and isinstance(ids, list):
            data = dict(data)
            data["selected_segments"] = {band: ids}
    if "selected_segments" in data:
        seg = data["selected_segments"]
        if not isinstance(seg, dict):
            raise ValueError("selected_segments muss ein Objekt sein")
        cleaned = dict(current["selected_segments"])
        for band, ids in seg.items():
            if band not in plan or not isinstance(ids, list):
                continue
            valid = {s["id"] for s in plan[band]["segments"]}
            ids = [str(x) for x in ids if str(x) == "all" or str(x) in valid]
            cleaned[band] = ["all"] if (not ids or "all" in ids) else ids
        out["selected_segments"] = cleaned
    if "cleanup_auto_days" in data:
        d = int(data["cleanup_auto_days"] or 0)
        if d not in (0, 7, 14, 30, 60, 90, 180):
            raise ValueError("Aufräumen: 0, 7, 14, 30, 60, 90 oder 180 Tage")
        out["cleanup_auto_days"] = d
    if "sat_prio" in data and isinstance(data["sat_prio"], dict):
        import satellites as SAT
        sp = dict(out.get("sat_prio") or {})
        for sid, v in data["sat_prio"].items():
            if sid not in SAT.BY_ID:
                continue
            if v in ("", None, "default"):
                sp.pop(sid, None)
            elif v == "pin" or (str(v).isdigit() and 0 <= int(v) <= 10):
                sp[sid] = v if v == "pin" else int(v)
            else:
                raise ValueError("Priorität: 0–10 oder pin")
        out["sat_prio"] = sp
    if "sat_beam_prefer" in data:
        out["sat_beam_prefer"] = bool(data["sat_beam_prefer"])
    if "sat_horizon" in data or "sat_min_el" in data:
        import satellites as SAT
        if "sat_horizon" in data:
            v = int(data["sat_horizon"])
            if v not in SAT.HORIZON_CHOICES:
                raise ValueError("Horizont: " + ", ".join(f"{x}°" for x in SAT.HORIZON_CHOICES))
            out["sat_horizon"] = v
        if "sat_min_el" in data:
            v = int(data["sat_min_el"])
            if v not in SAT.MIN_EL_CHOICES:
                raise ValueError("Mindesthöhe: " + ", ".join(f"{x}°" for x in SAT.MIN_EL_CHOICES))
            out["sat_min_el"] = v
    if "country" in data:
        if str(data["country"]).upper() not in BPL.COUNTRIES:
            raise ValueError("Land: " + ", ".join(BPL.COUNTRIES))
        out["country"] = str(data["country"]).upper()
    if "ui_lang" in data:
        if data["ui_lang"] not in ("de", "en"):
            raise ValueError("Sprache: de oder en")
        out["ui_lang"] = data["ui_lang"]
    if "sat_gain" in data:
        v = data["sat_gain"]
        if v in ("", None):
            out.pop("sat_gain", None)
        else:
            g = float(str(v).replace(",", "."))
            if not 0 <= g <= 50:
                raise ValueError("Verstärkung für Satelliten: 0–50 dB")
            out["sat_gain"] = round(g, 1)
    if "scan_raster" in data and isinstance(data["scan_raster"], dict):
        r = dict(out.get("scan_raster") or {})
        for d, v in data["scan_raster"].items():
            if d in ("pmsdr", "rtlsdr") and v in RASTERS:
                r[d] = v
        out["scan_raster"] = r
    if "active_device" in data:
        if data["active_device"] not in ("auto", "pmsdr", "rtlsdr"):
            raise ValueError("Unbekanntes Gerät")
        out["active_device"] = data["active_device"]
    if "notify" in data and isinstance(data["notify"], dict):
        n = dict(read_json(SETTINGS, {}).get("notify") or {})
        for k in ("enabled", "on_error", "on_scan_done", "on_live"):
            if k in data["notify"]:
                n[k] = bool(data["notify"][k])
        for k in ("smtp_host", "smtp_user", "mail_from", "mail_to", "tls", "push", "ntfy_url", "tg_chat"):
            if k in data["notify"]:
                n[k] = str(data["notify"][k]).strip()
        for k in ("smtp_port", "min_new_hits", "throttle_min"):
            if k in data["notify"]:
                n[k] = int(data["notify"][k] or 0)
        for k in ("smtp_pass", "ntfy_token", "tg_token"):          # Geheimnisse nur bei echter Eingabe ändern
            if k in data["notify"] and data["notify"][k] != "••••":
                n[k] = str(data["notify"][k])
        if n.get("push") not in ("", "ntfy", "telegram", None):
            raise ValueError("Push: ntfy, telegram oder aus")
        # Hinweise: welche Stufen/Bereiche/Ereignisse gemeldet werden, Sammelmeldung, Protokoll-Versand
        if isinstance(data["notify"].get("notices"), dict):
            src = data["notify"]["notices"]
            import notify as _N
            rn = {"levels": [x for x in (src.get("levels") or []) if x in ("error", "warn", "info")],
                  "areas": [x for x in (src.get("areas") or []) if x in ("hardware", "storage", "system", "software", "satellite", "scan")],
                  "events": {k: bool((src.get("events") or {}).get(k, True)) for k in _N.EVENT_KEYS},
                  "digest_min": max(0, min(1440, int(src.get("digest_min") or 0)))}
            n["notices"] = rn
        if isinstance(data["notify"].get("log_send"), dict):
            src = data["notify"]["log_send"]
            n["log_send"] = {"levels": [x for x in (src.get("levels") or []) if x in ("ERROR", "WARN", "INFO", "DEBUG")] or ["ERROR", "WARN"],
                             "daily": bool(src.get("daily")), "hour": max(0, min(23, int(src.get("hour") or 7)))}
        out["notify"] = n
    if "my_locator" in data:
        loc = str(data["my_locator"] or "").strip().upper()
        import re as _re
        if loc and not _re.fullmatch(r"[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?", loc):
            raise ValueError("Locator ungültig (z. B. JO31 oder JO31AB)")
        out["my_locator"] = loc
    if "time_mode" in data:
        if data["time_mode"] not in ("utc", "local"):
            raise ValueError("Zeitangaben: utc oder local")
        out["time_mode"] = data["time_mode"]
    if "station_name" in data:
        import station as STN
        out["station_name"] = STN.validate(data["station_name"])
    if "my_call" in data:
        c = str(data["my_call"] or "").strip().upper()
        if c and not __import__("re").fullmatch(r"[A-Z0-9/]{3,12}", c):
            raise ValueError("Rufzeichen ungültig")
        out["my_call"] = c
    if "pskreporter" in data:
        out["pskreporter"] = bool(data["pskreporter"])
        if out["pskreporter"] and not (out.get("my_call") and out.get("my_locator")):
            raise ValueError("Für PSK Reporter zuerst Rufzeichen und Locator eintragen")
    if "watchlist" in data:
        out["watchlist"] = clean_watchlist(data["watchlist"])
    if "schedules" in data:
        out["schedules"] = clean_schedules(data["schedules"])
        try:
            import antennas as _AN
            _AN._sched_cache["t"] = 0.0                     # Antenne eines Zeitplans gleich neu bestimmen
        except Exception:
            pass
    write_json(SETTINGS, out)
    return load_settings()


# ------------------------------------------------------------------ Status / Scan

def stop_scan_or_pass():
    """Laufenden Scan bzw. Überflug beenden (Überflug: Aufnahme stoppt, Rest wird ausgewertet)."""
    import signal
    for f in (BASE / "data" / "sat_rec.pid", BASE / "data" / "scan.pid"):
        try:
            os.kill(int(f.read_text().strip()), signal.SIGTERM)
            APPLOG.log("WARN", "webapp", "stopped_for_live", what=f.stem)
            return True
        except (OSError, ValueError):
            continue
    return False


def scan_running():
    """Ist der Stick belegt (Scan-Phase eines Laufs oder ein Überflug)?"""
    r = subprocess.run(["/usr/bin/flock", "-n", str(LOCKFILE), "/usr/bin/true"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode != 0


def cycle_running():
    """Läuft ein Scanlauf (Scannen oder Auswertung, run_cycle.sh hält cycle.lock)?"""
    r = subprocess.run(["/usr/bin/flock", "-n", str(BASE / "data" / "cycle.lock"), "/usr/bin/true"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode != 0


_interrupted_logged = None


def load_status():
    st = read_json(STATUSFILE, {})
    if not st:
        st = {"state": "idle", "phase": "idle", "progress": 0, "message": "Bereit",
              "run_id": None, "started_at": None, "updated_at": None}
    # Hängender Status (Prozess tot, Datei sagt running)?
    if st.get("state") in ("running",) and not scan_running() and not cycle_running():
        st["state"] = "error"
        st["phase"] = "error"
        st["message"] = "Scanlauf wurde unterbrochen"
        # einmal je Lauf ins Protokoll, mit dem Ende der Rohausgabe – sonst steht dort gar nichts
        global _interrupted_logged
        rid = st.get("run_id")
        if rid != _interrupted_logged:
            _interrupted_logged = rid
            try:
                import logcap                    # nur das Ende lesen (1.8.204: die Datei wurde nie gekürzt)
                lines = logcap.tail_lines(BASE / "log" / "scan-cycle.log", 12)
                tail = "|".join(l[:160] for l in lines if l.strip())
            except Exception:
                tail = ""
            APPLOG.log("ERROR", "webapp", "run_interrupted", run_id=rid,
                       hint="Prozess ohne Abschluss verschwunden (Neustart, Dienst gestoppt, Speicher voll?)",
                       output_tail=tail)
    if st.get("state") == "queued" and not scan_running():
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(st.get("updated_at"))).total_seconds()
        except Exception:
            age = 0
        if age > 180:
            hb = __import__("rundir").path("scheduler.heartbeat")
            alive = hb.exists() and (time.time() - hb.stat().st_mtime) < 60
            st["state"] = "error"
            st["phase"] = "error"
            st["message"] = ("Scan angefordert, Scheduler läuft, aber run_cycle.sh ist nicht gestartet – siehe Protokoll (scheduler)"
                             if alive else "Scan angefordert, aber der Scheduler-Dienst läuft nicht (hesperosdx-scheduler.service prüfen)")
    # Pegelanzeige: stärkstes Signal im aktuellen Scanfenster bzw. Kanalpegel des laufenden Überflugs
    # (auch etwas ältere Werte: zwischen zwei Fenstern bzw. Bändern bleibt die Anzeige stehen statt zu verschwinden)
    m = read_json(__import__("rundir").path("meter.json"), {})
    try:                                                 # nur Werte aus dem laufenden Lauf (nicht vom vorigen)
        run_t0 = datetime.fromisoformat(st["started_at"]).timestamp() if st.get("started_at") else 0
    except Exception:
        run_t0 = 0
    if m and st.get("state") == "running" and time.time() - float(m.get("t", 0)) < 180 \
            and (m.get("src") != "scan" or float(m.get("t", 0)) >= run_t0):
        m["age_s"] = round(time.time() - float(m.get("t", 0)), 1)
        st["meter"] = m
    settings = load_settings()
    st["scan_interval_minutes"] = settings["scan_interval_minutes"]
    st["scan_running"] = scan_running() or cycle_running()       # auch während der Auswertung
    st["live_active"] = LIVE.live_active()
    w = _watch_cfg()
    st["live_watch"] = ({"freq_hz": w.get("freq_hz"), "mode": w.get("mode"), "until": w.get("until"),
                         "paused_for": (_watch.get("why") or _watch.get("sat")) if _watch.get("paused_until") else None} if w else None)
    # Live im Browser für einen Überflug / Zeitplan-Scan angehalten – geht danach von selbst weiter
    st["live_paused"] = ({"why": _watch.get("why") or "", "freq_hz": _watch["resume"].get("freq_hz"),
                          "mode": _watch["resume"].get("mode")} if _watch.get("resume") and not w else None)
    try:
        st["hardware"] = DEV.detect_hardware()
    except Exception:
        pass
    hb = __import__("rundir").path("scheduler.heartbeat")
    st["scheduler_alive"] = hb.exists() and (time.time() - hb.stat().st_mtime) < 60
    st["server_time"] = now_iso()
    # nächster automatischer Scan – keiner, wenn nur „Satelliten“ gewählt ist (1.8.285)
    st["next_scan_at"] = None
    st["scan_not_needed"] = scan_not_needed(settings)
    try:
        db = db_connect()
        row = db.execute("SELECT started_at, COALESCE(finished_at, started_at) FROM run WHERE status IN ('success','failed') ORDER BY id DESC LIMIT 1").fetchone()
        db.close()
        if settings["scan_interval_minutes"] > 0 and row and row[0] and not st["scan_not_needed"]:
            # wie im Scheduler: von Start zu Start, aber mindestens 30 s nach dem Ende
            t0 = datetime.fromisoformat(row[0]).astimezone(timezone.utc)
            t1 = datetime.fromisoformat(row[1]).astimezone(timezone.utc)
            nxt = max(t0 + timedelta(minutes=settings["scan_interval_minutes"]), t1 + timedelta(seconds=30))
            st["next_scan_at"] = nxt.isoformat(timespec="seconds")
    except Exception:
        pass
    pp = read_json(BASE / "data" / "scan_postponed.json", None)        # wegen eines Überflugs zurückgestellt
    st["scan_postponed"] = pp if pp and pp.get("until", 0) > time.time() else None
    return st


def save_status(data):
    write_json(STATUSFILE, data)


# ------------------------------------------------------------------ Treffer

def related_files(recording_path):
    if not recording_path:
        return []
    src = Path(recording_path)
    files = [src]
    for f in REPORTS.glob(src.stem + "_*"):
        files.append(f)
    return files


def hit_files(recording_path):
    """Verfügbare Dateien zu einem Treffer (URLs für das Frontend)."""
    out = {}
    if not recording_path:
        return out
    src = Path(recording_path)
    stem = src.stem
    if src.exists():
        out["iq"] = f"/api/download-iq?peak_id="
    for key, suffix in (("spectrum", "_spectrum.png"), ("usb", "_USB.wav"),
                        ("lsb", "_LSB.wav"), ("fm", "_FM.wav"), ("decode", "_decode.json"),
                        ("sstv", "_sstv.png")):
        if (REPORTS / f"{stem}{suffix}").exists():
            out[key] = f"/files/{stem}{suffix}"
    return out


_DS_CACHE = {}


def decode_summary(recording_path):
    """Dekoderergebnisse – zwischengespeichert je Datei und Änderungszeit: die Trefferliste (bis 400 Karten) las
    sonst bei jedem Auffrischen hunderte JSON-Dateien neu und hielt den Webdienst sekundenlang beschäftigt."""
    if not recording_path:
        return []
    p = REPORTS / f"{Path(recording_path).stem}_decode.json"
    try:
        mt = p.stat().st_mtime
    except OSError:
        return []
    c = _DS_CACHE.get(str(p))
    if c and c[0] == mt:
        return c[1]
    v = _decode_summary(recording_path, p)
    if len(_DS_CACHE) > 5000:
        _DS_CACHE.clear()
    _DS_CACHE[str(p)] = (mt, v)
    return v


def _decode_summary(recording_path, p):
    """Dekoderergebnisse lesen und offensichtlichen Müll markieren."""
    data = read_json(p, None)
    if not data:
        return []
    out = []
    for d in data.get("decoders", []):
        text = str(d.get("text", "") or "")
        conf = int(d.get("confidence", 0) or 0)
        plausible = True
        letters = text.replace(" ", "")
        if letters:
            q = letters.count("?") / len(letters)
            uniq = len(set(letters))
            if q > 0.35:
                plausible = False
            if len(letters) >= 12 and uniq <= 2:
                plausible = False          # "EEEEEEEEE"
        if d.get("type") in ("RTTY",) and letters and plausible:
            # RTTY-Rauschtext: kaum Vokale/Leerzeichen
            vowels = sum(c in "AEIOU" for c in letters.upper())
            if len(letters) >= 12 and vowels / len(letters) < 0.12:
                plausible = False
        out.append({"type": d.get("type"), "confidence": conf, "text": text,
                    "detail": d.get("detail", ""), "plausible": plausible,
                    "messages": d.get("messages", []),
                    "ps": ((d.get("rds") or {}).get("ps") or "").strip() if d.get("type") == "RDS" else None,
                    "rds": d.get("rds") if d.get("type") == "RDS" else None})
    return out


def scan_decodes(limit=60, hours=24):
    """Was die Scans zuletzt dekodiert haben (1.8.169) – für den Block „Dekodierungen aus dem Scan“: die neuesten
    Treffer mit Aufnahme der letzten 24 h, je plausibles Dekoderergebnis ein Eintrag, neueste zuerst. Nur lesen
    (die Ergebnisse liegen ohnehin als *_decode.json neben den Treffern) – braucht weder Stick noch Rechenzeit."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    db = db_connect()
    try:
        rows = db.execute("""SELECT p.id, p.rf_hz, p.snr_db, p.recording_path, s.time, s.band FROM peak p JOIN scan s ON s.id = p.scan_id
                             WHERE s.time >= ? AND p.recording_path IS NOT NULL AND p.recording_path != ''
                             ORDER BY p.id DESC LIMIT 400""", (since,)).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        for d in decode_summary(r["recording_path"]):
            if not d.get("plausible") or not (d.get("text") or d.get("ps")):
                continue
            stem = Path(r["recording_path"]).stem
            out.append({"peak_id": r["id"], "time": r["time"], "band": r["band"], "freq_hz": r["rf_hz"], "type": d.get("type"),
                        "text": (d.get("ps") or d.get("text") or "")[:400], "detail": (d.get("detail") or "")[:120],
                        "img": f"/files/{stem}_sstv.png" if d.get("type") == "SSTV" and (REPORTS / f"{stem}_sstv.png").exists() else None})
            if len(out) >= limit:
                return out
    return out


def last_run_window():
    """Zeitfenster des letzten abgeschlossenen Scanlaufs – egal ob er etwas gefunden hat, ob er normal endete, für
    einen Überflug unterbrochen oder abgebrochen wurde (nur ein gerade laufender zählt noch nicht).
    Früher: der letzte *erfolgreiche* Lauf und „alles seit dessen Beginn“ – nach unterbrochenen oder
    fehlgeschlagenen Läufen galten dann die Treffer mehrerer Läufe als „neu“, und ein Lauf ohne Treffer zeigte die
    des vorletzten. Rückgabe: (Beginn, Ende, Lauf) oder (None, None, None)."""
    db = db_connect()
    try:
        r = db.execute("""SELECT * FROM run WHERE started_at IS NOT NULL AND status != 'running'
                          ORDER BY id DESC LIMIT 1""").fetchone()
        if not r:
            return None, None, None
        return r["started_at"], _run_end(db, r), dict(r)
    finally:
        db.close()


def list_hits(params, with_total=False):
    """Treffer nach Filter. limit/offset blättern seitenweise (1.8.31); with_total: (Liste, Anzahl insgesamt)."""
    band = params.get("band", "")
    mode = params.get("mode", "")
    q = params.get("q", "")
    sort = params.get("sort", "time")
    only_protected = params.get("protected", "") == "1"
    limit = max(1, min(int(params.get("limit", 500) or 500), 2000))

    new_from, new_to, _lr = last_run_window()
    seg_index = {}
    for b in bandplan():
        for sg in b["segments"]:
            seg_index[(b["name"], sg["id"])] = (sg, b["device"])

    sql = """SELECT p.id, p.rf_hz, p.snr_db, p.level_db, p.recording_path,
                    COALESCE(p.protected,0) AS protected, p.segment_id, p.mode, p.sideband, p.sstv_call,
                    p.carrier_delta_hz, p.note, s.time, s.band, s.center_hz, s.noise_db, p.rec_center_hz,
                    p.audio, p.audio_score, COALESCE(p.interference, 0) AS interference,
                    (SELECT group_concat(w.label, ' · ') FROM watch_hit w WHERE w.peak_id = p.id) AS watch,
                    {ant} AS antenna
             FROM peak p JOIN scan s ON s.id = p.scan_id WHERE 1=1"""
    args = []
    if str(params.get("id", "")).isdigit():           # ein bestimmter Treffer (aus der Stationsübersicht)
        sql += " AND p.id = ?"
        args.append(int(params["id"]))
        band = mode = q = ""
        only_protected = False
        params = dict(params, audio="", interference="1")
    if params.get("last", "") == "1":                  # nur der letzte abgeschlossene Scanlauf (wie „neu im letzten Lauf“)
        if new_from:
            sql += " AND s.time >= ? AND s.time < ? AND s.band != 'Satelliten'"
            args += [new_from, new_to]
        else:
            sql += " AND 0"
    if band and band != "all":
        sql += " AND s.band = ?"
        args.append(band)
    if mode and mode != "all":
        sql += " AND COALESCE(p.mode,'unknown') = ?"
        args.append(mode)
    if only_protected:
        sql += " AND COALESCE(p.protected,0) = 1"
    hidden = [b["name"] for b in scanner_config().get("ranges", [])
              if b.get("legal") == "restricted" and not restricted_allowed()]
    if hidden:                                     # Treffer aus gesperrten Bändern nicht anzeigen
        sql += f" AND s.band NOT IN ({','.join('?' * len(hidden))})"
        args += hidden
    if params.get("audio", "") == "1":
        sql += " AND p.audio = 'ton'"
    if params.get("interference", "") != "1":           # gelernte Störlinien ausblenden (einblendbar)
        sql += " AND COALESCE(p.interference, 0) = 0"
    if q:
        try:
            mhz = float(q.replace(",", "."))
            sql += " AND ABS(p.rf_hz - ?) <= 5000"
            args.append(mhz * 1e6 if mhz < 1000 else mhz)
        except ValueError:
            sql += " AND (p.note LIKE ? OR s.band LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
    order = {"time": "s.time DESC, p.id DESC", "time_asc": "s.time ASC, p.id ASC",
             "freq": "p.rf_hz ASC", "snr": "p.snr_db DESC",
             "audio": "CASE p.audio WHEN 'ton' THEN 0 WHEN 'traeger' THEN 2 ELSE 1 END, COALESCE(p.audio_score,-99) DESC, s.time DESC"}.get(sort, "s.time DESC, p.id DESC")
    try:
        offset = max(0, int(params.get("offset", 0) or 0))
    except (TypeError, ValueError):
        offset = 0
    where_sql, where_args = sql, list(args)
    sql += f" ORDER BY {order} LIMIT ? OFFSET ?"
    args += [limit, offset]

    db = db_connect()
    # Antenne je Scanfenster gibt es erst ab 1.7.18 (Spalte legt der Scanner an) – ältere Treffer: leer
    has_ant = "antenna" in {c[1] for c in db.execute("PRAGMA table_info(scan)")}
    sql = sql.replace("{ant}", "s.antenna" if has_ant else "NULL")
    _ensure_sstv_call(db)
    rows = db.execute(sql, args).fetchall()
    total = None
    if with_total:
        cnt = "SELECT COUNT(*) FROM peak p JOIN scan s ON s.id = p.scan_id WHERE 1=1" + where_sql.split("WHERE 1=1", 1)[1]
        total = db.execute(cnt, where_args).fetchone()[0]
    rare = {}                                   # gerade selten gespottete Rufzeichen je Treffer (afu.tools, 1.8.70)
    try:
        import afutools as AFT
        if rows and AFT._on("spots") and (AFT.spots_cached().get("spots")):
            ids = [r["id"] for r in rows]
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                for h in db.execute(f"SELECT peak_id, call, band FROM heard WHERE peak_id IN ({','.join('?' * len(part))})", part):
                    if h["peak_id"] not in rare:
                        x = AFT.rare_spot(h["call"], h["band"])
                        if x:
                            rare[h["peak_id"]] = {"call": h["call"], "stufe": x["stufe"], "entitaet": x.get("entitaet"),
                                                  "band": x.get("band"), "modus": x.get("modus")}
    except Exception:
        rare = {}
    xo = {}                                     # gerade aktivierende POTA/SOTA-Stationen je Treffer (1.8.102)
    try:
        import xota as XO
        if rows and XO.config()["enabled"] and XO.cached().get("spots"):
            ids = [r["id"] for r in rows]
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                for h in db.execute(f"SELECT peak_id, call, band FROM heard WHERE peak_id IN ({','.join('?' * len(part))})", part):
                    if h["peak_id"] not in xo:
                        x = XO.active(h["call"], h["band"])
                        if x:
                            xo[h["peak_id"]] = dict(XO.brief(x), call=h["call"])
    except Exception:
        xo = {}
    db.close()
    out = []
    pub = None                                  # Webseite: Zustand je SSTV-Bild (einmal je Abruf gelesen)
    for r in rows:
        files = hit_files(r["recording_path"])
        if "iq" in files:
            files["iq"] += str(r["id"])
        pst = None
        if "sstv" in files:
            try:
                import publish as PUB
                if pub is None:
                    pub = PUB.states()
                pst = pub.get(PUB.key_for(files["sstv"]))
            except Exception:
                pub = pub or {}
        mode_v = r["mode"] or "unknown"
        sg, device = seg_index.get((r["band"], r["segment_id"]), ({}, "pmsdr"))
        out.append({
            "device": device, "interference": bool(r["interference"]),
            "offset_hz": sg.get("offset_hz"),
            "segment_label": sg.get("label", ""),
            "segment_note": sg.get("note", ""),
            "id": r["id"], "time": r["time"], "band": r["band"],
            "rf_hz": r["rf_hz"], "snr_db": r["snr_db"], "level_db": r["level_db"],
            "noise_db": r["noise_db"],
            "segment_id": r["segment_id"], "mode": mode_v,
            "mode_label": MODE_LABELS.get(mode_v, mode_v),
            "sideband": r["sideband"], "carrier_delta_hz": r["carrier_delta_hz"],
            "protected": bool(r["protected"]), "note": r["note"] or "", "sstv_call": r["sstv_call"] or "",
            "is_new": bool(new_from and r["band"] != "Satelliten" and new_from <= r["time"] < new_to),
            "files": files, "decodes": decode_summary(r["recording_path"]),
            "rec": Path(r["recording_path"]).stem if r["recording_path"] else "",
            "audio": r["audio"], "audio_score": r["audio_score"],
            "watch": r["watch"] or "",
            "antenna": r["antenna"] or "",
            "pub": pst,
            "repeater": _rep_brief(r["rf_hz"]) if r["band"] != "Satelliten" else None,
            "rare": rare.get(r["id"]),
            "xota": xo.get(r["id"]),
        })
    return (out, total) if with_total else out


def _rep_brief(rf_hz):
    """Relais auf der Frequenz eines Treffers (afu.tools, zwischengespeichert) – kurz für die Trefferkarte."""
    try:
        import afutools as AFT
        r = AFT.repeater_at(rf_hz)
    except Exception:
        return None
    if not r:
        return None
    out = {k: r.get(k) for k in ("call", "qth", "km", "mode", "tone_hz", "offset_mhz", "url", "locator", "out_hz")}
    out["los"] = AFT.los_for(r)                                  # Sichtlinie (1.8.71)
    return out


def afutools_save(data):
    """Einstellungen → afu.tools: Schlüssel (nur bei echter Eingabe; leer mit clear_key = entfernen) und Umkreis.
    Der Schlüssel wird nie zurückgegeben oder protokolliert."""
    import afutools as AFT
    st = read_json(SETTINGS, {})
    c = dict(st.get("afutools") or {})
    changed = []
    if data.get("clear_key"):
        c.pop("api_key", None)
        AFT.forget()
        db = db_connect()
        try:
            AFT.qth_forget(db)                                 # ohne Schlüssel keine Nutzung der Daten
        finally:
            db.close()
        changed.append("Schlüssel entfernt")
    elif str(data.get("api_key") or "").strip():
        k = str(data["api_key"]).strip()
        if len(k) > 200 or not k.isprintable() or " " in k:
            raise ValueError("Schlüssel sieht nicht richtig aus (eine Zeile ohne Leerzeichen)")
        c["api_key"] = k
        changed.append("Schlüssel gesetzt")
    if data.get("spots_min"):                         # seltene DX-Spots ab dieser Stufe (1.8.70)
        if data["spots_min"] not in AFT.SPOT_LEVELS:
            raise ValueError("Stufe: ungewoehnlich, selten oder sehr_selten")
        if data["spots_min"] != c.get("spots_min"):
            c["spots_min"] = data["spots_min"]
            changed.append(f"DX-Spots ab {data['spots_min']}")
    if "los_locator" in data:                         # genauer Standort für die Sichtlinie (1.8.71) – nie protokolliert
        v = str(data.get("los_locator") or "").strip().upper()
        if v and not AFT.LOC_RE.match(v):
            raise ValueError("Genauer Standort: Locator mit 6, 8 oder 10 Stellen, z. B. JN59AB12")
        if v != c.get("los_locator", ""):
            if v:
                c["los_locator"] = v
                changed.append("genauer Standort für die Sichtlinie gesetzt")
            else:
                c.pop("los_locator", None)
                changed.append("genauer Standort für die Sichtlinie entfernt")
    if data.get("los_height") not in (None, ""):      # eigene Antennenhöhe über Grund
        try:
            h = round(float(str(data["los_height"]).replace(",", ".")), 1)
        except ValueError:
            h = -1
        if not 0 <= h <= 500:
            raise ValueError("Antennenhöhe: 0 bis 500 m über Grund")
        if h != c.get("los_height", 10):
            c["los_height"] = h
            changed.append(f"Antennenhöhe {h:g} m")
    if isinstance(data.get("features"), dict):        # einzelne Teile an/aus (1.8.67)
        f = dict(c.get("features") or {})
        for k, v in data["features"].items():
            if k in AFT.FEATURES and bool(v) != AFT.config({"afutools": c})["features"][k]:
                f[k] = bool(v)
                changed.append(f"{AFT.FEATURES[k][1]}: {'an' if v else 'aus'}")
        c["features"] = f
    if data.get("km") not in (None, "", 0):          # leer = unverändert (1.8.65: leere Auswahl verhinderte das Speichern)
        try:
            km = int(data["km"])
        except (TypeError, ValueError):
            km = -1
        if km not in AFT.RADII:
            raise ValueError("Umkreis: " + ", ".join(map(str, AFT.RADII)) + " km")
        if km != c.get("km"):
            c["km"] = km
            changed.append(f"Umkreis {km} km")
    st["afutools"] = c
    write_json(SETTINGS, st)
    if changed:
        APPLOG.log("INFO", "webapp", "afutools_set", what=", ".join(changed))
    return st


_KIND = {"fm": "FM-Kanal (Sprache, Daten)", "linear": "Linear-Transponder (SSB/CW)", "probe": "Prüfsatellit (nur Pegel)"}


def hit_sat_info(pid):
    """Angaben zum Satelliten eines Treffers für die Trefferkarte: Kanal, Überflug, Lage beim Treffer – berechnet
    beim Aufklappen (nicht für die ganze Liste) aus den gespeicherten Bahndaten."""
    import satellites as SAT
    import publish as PUB
    db = db_connect()
    r = db.execute("""SELECT p.rf_hz, p.segment_id, p.recording_path, s.band, s.time FROM peak p JOIN scan s ON s.id = p.scan_id
                      WHERE p.id = ?""", (int(pid),)).fetchone()
    db.close()
    if not r or r["band"] != "Satelliten":
        return {"sections": []}
    sat = next((x for x in SAT.SATELLITES if x["id"] == r["segment_id"]), None)
    if not sat:
        return {"sections": [{"title": "Satellit", "rows": [["Kanal", r["segment_id"] or "?"],
                                                            ["Hinweis", "nicht mehr in der Satellitenliste"]]}]}
    ch = [["Kanal", sat.get("label")], ["Art", _KIND.get(sat.get("kind"), sat.get("kind"))],
          ["Frequenz (Soll)", f"{sat['center_hz'] / 1e6:.4f} MHz"],
          ["Hinweis", sat.get("note")]]
    try:
        t0 = __import__("calendar").timegm(time.strptime(r["time"][:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        t0 = time.time()
    t = PUB._t_from_stem(Path(r["recording_path"] or "").stem, t0)
    secs = []
    try:
        lat, lon = SAT.locator_to_latlon(load_settings().get("my_locator", ""))
        tles, _ = SAT.load_tles(fetch=False)
        tr = SAT.Tracker(tles[sat["norad"]], lat, lon)
        ep = (tr.sat.jdsatepoch + tr.sat.jdsatepochF - 2440587.5) * 86400.0
        if abs(t - ep) > 30 * 86400:
            raise ValueError("Bahndaten passen nicht zum Tag des Treffers")
        rows, geo = PUB.sat_rows(tr, sat, float(sat["center_hz"]), t, at="Treffer")
        head = [x for x in rows if x[0] in ("Satellit", "NORAD-Nummer")]
        ch = head + ch
        rows = [x for x in rows if x[0] not in ("Satellit", "NORAD-Nummer", "Frequenz (Soll)")]
        if r["rf_hz"] and abs(float(r["rf_hz"]) - sat["center_hz"]) > 1:
            rows.insert(0, ["Treffer bei", f"{float(r['rf_hz']) / 1e6:.4f} MHz"])
        secs.append({"title": "Überflug", "rows": rows})
    except Exception as e:
        ch.append(["Überflug", f"nicht berechenbar ({e})" if isinstance(e, ValueError) else "keine Bahndaten"])
        ch.insert(0, ["Satellit", PUB._sat_name(sat)])
    return {"sections": [{"title": "Satellit", "rows": [x for x in ch if x[1]]}] + secs}


def _run_end(db, r):
    """Ende eines Laufs; abgebrochene Läufe ohne Ende reichen nur bis zum Start des nächsten Laufs
    (sonst bekam ein abgebrochener Lauf alle späteren Treffer zugeschlagen)."""
    if r["finished_at"]:
        return r["finished_at"]
    nxt = db.execute("SELECT started_at FROM run WHERE id > ? AND started_at IS NOT NULL ORDER BY id LIMIT 1",
                     (r["id"],)).fetchone()
    return nxt[0] if nxt else "9999"


def _run_scans(db, r):
    """Abstimmungen eines Laufs (Zeilen der Tabelle scan im Zeitfenster des Laufs)."""
    if not r["started_at"]:
        return []
    return db.execute("""SELECT time, band FROM scan WHERE time >= ? AND time < ? AND band != 'Satelliten'
                         ORDER BY time""", (r["started_at"], _run_end(db, r))).fetchall()


def list_runs(limit=25, offset=0):
    """Scan-Verlauf seitenweise, mit Bändern, Gerät, Treffern je Band und Fehlertext."""
    db = db_connect()
    total = db.execute("SELECT COUNT(*) FROM run").fetchone()[0]
    rows = db.execute("SELECT * FROM run ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    devmap = {b["name"]: b["device"] for b in bandplan()}
    out = []
    for r in rows:
        d = dict(r)
        scans = _run_scans(db, r)
        bands = list(dict.fromkeys(x["band"] for x in scans))
        d["bands"] = bands
        d["tunes"] = len(scans)
        d["device"] = (devmap.get(bands[0]) if bands else None)
        try:                                     # ab 1.7.50: der tatsächlich benutzte Empfänger steht am Scan
            used = [x[0] for x in db.execute("SELECT DISTINCT device FROM scan WHERE time >= ? AND time < ? AND device IS NOT NULL",
                                             (r["started_at"], _run_end(db, r))).fetchall()] if r["started_at"] else []
            if used:
                devs = sorted({"rtlsdr" if u == "rtlhf" else u for u in used})
                d["device"] = devs[0] if len(devs) == 1 else ",".join(devs)
        except sqlite3.OperationalError:
            pass
        if r["started_at"]:
            hb = db.execute("""SELECT s.band, COUNT(*) n FROM peak p JOIN scan s ON s.id = p.scan_id
                               WHERE s.time >= ? AND s.time < ? AND s.band != 'Satelliten' GROUP BY s.band""",
                            (r["started_at"], _run_end(db, r))).fetchall()
            d["hits_per_band"] = {x["band"]: x["n"] for x in hb}
        try:                                             # Contest lief währenddessen (afu.tools-Kalender, 1.8.69)
            import afutools as AFT
            t0 = AFT._ts(r["started_at"]); t1 = AFT._ts(d.get("finished_at") or r["started_at"])
            d["contests"] = AFT.contests_during(t0, t1, d.get("bands"))
        except Exception:
            d["contests"] = []
        out.append(d)
    db.close()
    # "läuft" nur für den Lauf, der wirklich läuft – ältere Leichen werden als abgebrochen gezeigt
    busy = scan_running()
    for k, r in enumerate(out):
        if r.get("status") == "running" and (k + offset > 0 or not busy):
            r["status"] = "aborted"
    # Fehler- und Abbruchgründe aus dem Protokoll
    want = {r["id"] for r in out if r.get("status") in ("failed", "aborted", "cancelled")}
    if want:
        try:
            for e in APPLOG.read(limit=3000, level="WARN"):
                rid = (e.get("data") or {}).get("run_id")
                try:
                    rid = int(rid)
                except Exception:
                    continue
                if rid in want:
                    for r in out:
                        if r["id"] == rid and not r.get("reason"):
                            dd = e.get("data") or {}
                            r["reason"] = {"run_cancelled": "vom Benutzer oder für einen Überflug abgebrochen",
                                           "run_interrupted": dd.get("hint", "unterbrochen")}.get(
                                e["event"], dd.get("error") or e["event"])
        except Exception:
            pass
    return {"runs": out, "total": total, "offset": offset, "limit": limit}


_est_cache = {"t": 0.0, "data": None}
DEFAULT_S_PER_TUNE = {"pmsdr": 6.0, "rtlsdr": 8.0}


def scan_history_model():
    """Sekunden je Abstimmung pro Band und fester Anteil je Lauf, aus den letzten Läufen gemessen."""
    if _est_cache["data"] and time.time() - _est_cache["t"] < 300:
        return _est_cache["data"]
    db = db_connect()
    runs = db.execute("""SELECT * FROM run WHERE status='success' AND duration_s > 0
                         ORDER BY id DESC LIMIT 40""").fetchall()
    per_band, overhead = {}, []
    for r in runs:
        scans = _run_scans(db, r)
        if not scans:
            continue
        t_prev = datetime.fromisoformat(r["started_at"])
        first = True
        used = 0.0
        for x in scans:
            t = datetime.fromisoformat(x["time"])
            dt = (t - t_prev).total_seconds()
            t_prev = t
            if first:                                     # Start bis erste Abstimmung: Vorlauf
                first = False
                continue
            if 0 < dt < 600:
                per_band.setdefault(x["band"], []).append(dt)
                used += dt
        overhead.append(max(0.0, float(r["duration_s"]) - used))
    db.close()
    med = lambda v: sorted(v)[len(v) // 2] if v else None
    mean = lambda v: sum(v) / len(v) if v else None            # Mittel: langsame Abstimmungen zählen mit
    model = {"per_band": {b: mean(v) for b, v in per_band.items()}, "overhead": med(overhead) or 20.0,
             "runs": len(runs)}
    _est_cache.update(t=time.time(), data=model)
    return model


def scan_estimate(settings=None):
    """Geschätzte Dauer eines Scans mit der aktuellen Auswahl (Sekunden) und Herleitung."""
    try:
        import scan_plan as SP
        plan = [p for p in SP.make_plan(scanner_config(), read_json(SETTINGS, {})) if p["name"] != "Satelliten"]
    except Exception:
        return None
    m = scan_history_model()
    total, parts = m["overhead"], []
    for p in plan:
        spt = m["per_band"].get(p["name"]) or DEFAULT_S_PER_TUNE.get(p.get("device", "pmsdr"), 7.0)
        sec = len(p["centers_hz"]) * spt
        total += sec
        parts.append({"band": p["name"], "tunes": len(p["centers_hz"]), "seconds": round(sec),
                      "measured": p["name"] in m["per_band"]})
    try:                                         # für den Scheduler: Überflüge so planen, dass kein Scan abbricht
        _ep = BASE / "data" / "scan_estimate.json"   # nur bei neuer Dauer oder einmal am Tag auf die Karte (gilt 7 Tage)
        _old = read_json(_ep, {})
        if _old.get("seconds") != round(total) or time.time() - float(_old.get("t") or 0) > 86400:
            write_json(_ep, {"t": time.time(), "seconds": round(total)})
    except Exception:
        pass
    return {"seconds": round(total), "parts": parts, "overhead": round(m["overhead"]), "based_on_runs": m["runs"]}


def scan_summary():
    """Kennzahlen der letzten 24 h für die Leiste auf der Scan-Seite."""
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    db = db_connect()
    runs = db.execute("SELECT status, COUNT(*) n FROM run WHERE started_at >= ? GROUP BY status", (since,)).fetchall()
    by = {r["status"]: r["n"] for r in runs}
    hits = db.execute("""SELECT COUNT(*) FROM peak p JOIN scan s ON s.id = p.scan_id
                         WHERE s.time >= ? AND s.band != 'Satelliten'""", (since,)).fetchone()[0]
    sat_hits = db.execute("""SELECT COUNT(*) FROM peak p JOIN scan s ON s.id = p.scan_id
                             WHERE s.time >= ? AND s.band = 'Satelliten'""", (since,)).fetchone()[0]
    sstv = db.execute("""SELECT COUNT(*) FROM peak p JOIN scan s ON s.id = p.scan_id
                         WHERE s.time >= ? AND p.mode = 'sstv'""", (since,)).fetchone()[0]
    busy = db.execute("SELECT COALESCE(SUM(duration_s), 0) FROM run WHERE started_at >= ?", (since,)).fetchone()[0]
    db.close()
    sat_done = 0
    try:
        import satellites as SAT
        t0 = time.time() - 86400
        sat_done = len({r.get("started") for r in SAT.read_results().values()
                        if r.get("state") == "done" and (r.get("started") or 0) > t0})
    except Exception:
        pass
    return {"runs": sum(by.values()), "runs_failed": by.get("failed", 0) + by.get("aborted", 0),
            "hits": hits, "sat_passes": sat_done, "sat_hits": sat_hits, "sstv": sstv,
            "scan_minutes": round((busy or 0) / 60)}


def _active_schedule_info(data):
    try:
        import scan_plan as SP
        d = dict(data)
        d["active_device"] = DEV.resolve_device(DEV.device_choice(data))
        sc = SP.active_schedule(d, scanner_config())
        return {"id": sc.get("id"), "name": sc["name"], "bands": sc["bands"], "to": sc["to"], "profile": sc.get("profile") or "",
                "tz": sc.get("tz", "local")} if sc else None
    except Exception:
        return None


def schedules_info(data):
    """Je Zeitplan: vom gewählten Gerät empfangbar, gerade aktiv, nächster Beginn, letzter Lauf (Zeit, Treffer,
    Ergebnis) – für die Liste unter Scan → Zeitpläne."""
    try:
        import scan_plan as SP
        d = dict(data)
        d["active_device"] = DEV.resolve_device(DEV.device_choice(data))
        out = SP.schedule_status(d, scanner_config())
    except Exception:
        return []
    ids = [x["id"] for x in out if x.get("id")]
    last = {}
    if ids:
        try:
            db = sqlite3.connect(DB, timeout=5)
            q = ",".join("?" * len(ids))
            for sid, t, peaks, status in db.execute(
                    f"SELECT schedule, started_at, peaks, status FROM run r WHERE schedule IN ({q}) AND id = "
                    f"(SELECT MAX(id) FROM run WHERE schedule = r.schedule)", ids):
                last[sid] = {"started_at": t, "peaks": peaks or 0, "status": status}
            db.close()
        except sqlite3.Error:
            pass
    for x in out:
        x["last"] = last.get(x["id"])
    return out


def clean_schedules(items):
    import secrets
    import re as _re
    names = {b["name"] for b in scanner_config().get("ranges", [])}
    out = []
    for it in items if isinstance(items, list) else []:
        f, t = str(it.get("from", "")), str(it.get("to", ""))
        if not (_re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", f) and _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t)) or f == t:
            raise ValueError("Zeitplan: Uhrzeiten als HH:MM, Beginn und Ende verschieden")
        prof = str(it.get("profile") or "").strip()                 # Profil aus „Bänder & Betriebsarten“ (1.8.149)
        if prof:
            p = next((x for x in band_profiles() if x["name"] == prof), None)
            if p is None:
                raise ValueError("Zeitplan: Profil nicht gefunden")
            bands = [b for b in p["bands"] if b in names]
        else:
            bands = [b for b in it.get("bands") or [] if b in names]
        if not bands:
            raise ValueError("Zeitplan: Profil wählen" if not it.get("bands") else "Zeitplan: mindestens ein Band wählen")
        days = sorted({int(d) for d in it.get("days") or [] if 0 <= int(d) <= 6}) or list(range(7))
        sid = str(it.get("id") or "")
        sid = sid if _re.fullmatch(r"[A-Za-z0-9_-]{1,32}", sid) else secrets.token_hex(4)
        dfrom, dto = str(it.get("date_from") or ""), str(it.get("date_to") or "")   # Zeitraum (1.8.150), leer = offen
        for d_ in (dfrom, dto):
            if d_ and not _re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", d_):
                raise ValueError("Zeitplan: Datum als JJJJ-MM-TT")
        if dfrom and dto and dto < dfrom:
            raise ValueError("Zeitplan: „bis“ liegt vor „ab“")
        ant = str(it.get("antenna") or "").strip()                  # "" = wie im Scan-Kasten, "auto", Profil (1.8.35)
        ant = ant if ant == "auto" or _re.fullmatch(r"[A-Za-z0-9_-]{1,40}", ant) else ""
        out.append({"id": sid, "name": str(it.get("name") or "").strip()[:40] or f"{f}–{t}",
                    "days": days, "from": f, "to": t, "bands": bands, "enabled": bool(it.get("enabled", True)),
                    **({"profile": prof} if prof else {}),
                    **({"date_from": dfrom} if dfrom else {}), **({"date_to": dto} if dto else {}),
                    "antenna": ant,
                    # Zeitzone des Eintrags: wie beim Anlegen eingestellt (UTC oder Ortszeit); alte Einträge: Ortszeit
                    "tz": "utc" if it.get("tz") == "utc" else "local"})
    return out


def clean_watchlist(items):
    """Regeln der Beobachtungsliste prüfen (siehe stations.py)."""
    import secrets
    out = []
    for it in items if isinstance(items, list) else []:
        typ = str(it.get("type", ""))
        val = str(it.get("value", "")).strip()
        if typ not in ("freq", "call", "event", "dx", "traffic", "mesh_node", "mesh_text", "band_open") or not val:
            raise ValueError("Beobachtung: Typ und Wert angeben")
        if typ == "freq":
            try:
                f = float(val.replace(",", "."))
            except ValueError:
                raise ValueError(f"Frequenz ungültig: {val} (MHz, z. B. 439.400)")
            if not 0.1 <= f <= 2000:
                raise ValueError(f"Frequenz ungültig: {val} (MHz, z. B. 439.400)")
        if typ == "event" and val not in ST.EVENTS:
            raise ValueError("Ereignis unbekannt")
        if typ == "dx":
            try:
                float(val)
            except ValueError:
                raise ValueError("Entfernung in km angeben")
        if typ == "call" and not __import__("re").fullmatch(r"[A-Za-z0-9/*?-]{2,15}", val):
            raise ValueError(f"Rufzeichen ungültig: {val}")
        if typ == "traffic" and not 1 < len(val) <= 40:
            raise ValueError("Verkehr: Straße (z. B. A9) oder Ort angeben")
        if typ == "mesh_node" and not 0 < len(val) <= 32:
            raise ValueError("Mesh-Node: Name angeben (* als Platzhalter, höchstens 32 Zeichen)")
        if typ == "mesh_text" and not 1 < len(val) <= 60:
            raise ValueError("Mesh-Stichwort: 2 bis 60 Zeichen")
        if typ == "band_open" and not __import__("re").fullmatch(r"all|[0-9]{1,3}c?m", val):
            raise ValueError("Bandöffnung: Band wählen")
        out.append({"id": str(it.get("id") or secrets.token_hex(4)), "type": typ,
                    "value": val.upper() if typ == "call" else val,
                    "label": str(it.get("label") or "").strip()[:60],
                    "enabled": bool(it.get("enabled", True)), "mail": bool(it.get("mail", True)),
                    "tolerance_khz": max(0.5, min(100.0, float(it.get("tolerance_khz") or 5))),
                    "quiet_min": max(0, min(1440, int(30 if it.get("quiet_min") in (None, "") else it.get("quiet_min"))))})   # 0 = jedes Mal
        if typ == "band_open":                       # Bandöffnung (1.8.210): nur Werte aus den festen Listen
            import bandopen as BO
            p = BO.rule_params(it)
            out[-1].update(min_calls=p["min_calls"], quiet_h=p["quiet_h"], dx_km=p["dx_km"], quiet_min=0)
    return out


def stations(days=30, q="", band="", limit=100, offset=0, wl=""):
    """Gehörte Stationen, je Rufzeichen zusammengefasst, mit Entfernung und Richtung.
    Ohne Zeitraum und Band aus der Übersichtstabelle (schnell, auch bei Hunderttausenden Einträgen), mit Filter
    aus der vollständigen Aufzeichnung (heard, Indizes auf Zeit und Band)."""
    db = db_connect()
    ST.ensure_tables(db)
    ST.ensure_summary(db)
    like = (q.upper().replace("*", "%") + ("%" if "*" not in q else "")) if q else None
    import wavelog as WL
    wl = wl if wl in WL.FILTERS and WL.active() else ""
    lim, off = (1_000_000, 0) if wl else (limit, offset)   # Logbuch-Filter (1.8.88): erst alle, dann gefiltert blättern
    if not days and not band:
        w, args = ("call LIKE ?", [like]) if like else ("1=1", [])
        total = db.execute(f"SELECT COUNT(*) FROM station WHERE {w}", args).fetchone()[0]
        rows = db.execute(f"""SELECT call, n, first, last, bands, modes, best_snr, grid, lat, lon FROM station
                              WHERE {w} ORDER BY last DESC LIMIT ? OFFSET ?""", args + [lim, off]).fetchall()
    else:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds") if days else ""
        where, args = ["time >= ?"], [since]
        if like:
            where.append("call LIKE ?"); args.append(like)
        if band:
            where.append("band = ?"); args.append(band)
        w = " AND ".join(where)
        hf = ST.heard_from(db, since, bool(band))                 # Zeitindex (1.8.213)
        total = db.execute(f"SELECT COUNT(DISTINCT call) FROM {hf} WHERE {w}", args).fetchone()[0]
        rows = db.execute(f"""SELECT call, COUNT(*) n, MIN(time) first, MAX(time) last,
                                     group_concat(DISTINCT band) bands, group_concat(DISTINCT mode) modes,
                                     MAX(snr) best_snr, MAX(grid) grid, NULL lat, NULL lon
                              FROM {hf} WHERE {w} GROUP BY call ORDER BY last DESC LIMIT ? OFFSET ?""",
                           args + [lim, off]).fetchall()
    if wl:
        rows = WL.filter_rows(rows, wl)
        total = len(rows)
        rows = rows[offset:offset + limit]
    import afutools as AFT
    ext = AFT.qth_for(db, [r["call"] for r in rows if not r["grid"]])   # Locator laut afu.tools (1.8.64)
    db.close()
    loc = load_settings().get("my_locator", "")
    out = []
    for r in rows:
        d = dict(r)
        g = r["grid"] or (ext.get(r["call"]) or {}).get("loc")
        if not r["grid"] and g:
            d["grid_ext"] = ext[r["call"]]
        d["distance_km"], d["bearing"] = ST.distance_bearing(g, loc) if g and loc else (None, None)
        if g and d.get("lat") is None:
            d["lat"], d["lon"] = ST._latlon(g)
        out.append(d)
    home = None
    try:
        import satellites as SAT
        home = [round(x, 3) for x in SAT.locator_to_latlon(loc)] if loc else None
    except Exception:
        pass
    for d in out:                                            # gerade selten gespottet (1.8.70)
        x = AFT.rare_spot(d["call"])
        if x:
            d["rare"] = {k: x.get(k) for k in ("stufe", "stufe_grund", "entitaet", "band", "modus", "t")}
    try:                                                     # gerade bei POTA/SOTA aktiv (1.8.102)
        import xota as XO
        if XO.config()["enabled"]:
            for d in out:
                x = XO.active(d["call"])
                if x:
                    d["xota"] = XO.brief(x)
    except Exception:
        pass
    WL.annotate(out)                                         # gearbeitet laut Wavelog-Logbuch (1.8.88)
    act = AFT.dx_active([d["call"] for d in out])            # DX-Aktivität laut Kalender (1.8.69)
    for d in out:
        if d["call"] in act:
            x = act[d["call"]]
            d["dx"] = {k: x.get(k) for k in ("entity", "stufe", "stufe_grund", "iota", "art", "cont")}
    return {"stations": out, "total": total, "offset": offset, "limit": limit, "home": home,
            "qth_sources": AFT.qth_attribution() if any(d.get("grid_ext") for d in out) else None}


def station_detail(call, limit=200, offset=0):
    """Alles zu einem Rufzeichen: Übersicht, gesendete Locatoren (wie oft, wann, Beispielnachricht), je Band und
    Betriebsart, und jeder einzelne Empfang (neueste zuerst, seitenweise) mit Nachricht, Antenne und Treffer."""
    call = (call or "").strip().upper()
    if not call:
        raise ValueError("Rufzeichen fehlt")
    db = db_connect()
    ST.ensure_tables(db)
    ST.ensure_summary(db)
    srow = db.execute("SELECT * FROM station WHERE call=?", (call,)).fetchone()
    if not srow:
        like = db.execute("SELECT call FROM station WHERE call LIKE ? ORDER BY last DESC LIMIT 20",
                          (call.replace("*", "%") + ("%" if "*" not in call else ""),)).fetchall()
        db.close()
        return {"call": call, "found": False, "similar": [r[0] for r in like]}
    summary = dict(srow)
    grids = [dict(r) for r in db.execute("""SELECT UPPER(grid) grid, COUNT(*) n, MIN(time) first, MAX(time) last,
                                                   MAX(info) example FROM heard WHERE call=? AND grid IS NOT NULL AND grid != ''
                                            GROUP BY UPPER(grid) ORDER BY n DESC""", (call,))]
    per = [dict(r) for r in db.execute("""SELECT band, mode, COUNT(*) n, MAX(snr) best_snr, MAX(time) last FROM heard
                                          WHERE call=? GROUP BY band, mode ORDER BY last DESC""", (call,))]
    total = db.execute("SELECT COUNT(*) FROM heard WHERE call=?", (call,)).fetchone()[0]
    rows = [dict(r) for r in db.execute("""SELECT time, band, freq_hz, mode, snr, grid, info, antenna, peak_id FROM heard
                                           WHERE call=? ORDER BY time DESC LIMIT ? OFFSET ?""", (call, limit, offset))]
    import afutools as AFT
    ext = None if summary.get("grid") else AFT.qth_for(db, [call]).get(call)   # Standort laut afu.tools (1.8.66)
    db.close()
    loc = load_settings().get("my_locator", "")
    for g in grids:
        g["distance_km"], g["bearing"] = ST.distance_bearing(g["grid"], loc) if loc else (None, None)
        g["lat"], g["lon"] = ST._latlon(g["grid"])
    summary.pop("grids", None)
    summary["distance_km"], summary["bearing"] = ST.distance_bearing(summary["grid"], loc) if summary.get("grid") and loc else (None, None)
    if ext:
        summary["grid_ext"] = ext
        summary["distance_km"], summary["bearing"] = ST.distance_bearing(ext["loc"], loc) if loc else (None, None)
    for r in rows:
        r["source"] = "live" if (r.get("peak_id") or 0) < 0 else "scan"
        if r["source"] == "live":
            r["peak_id"] = None
    return {"call": call, "found": True, "summary": summary, "grids": grids, "per_band": per,
            "receptions": rows, "total": total, "limit": limit, "offset": offset,
            "qth_sources": AFT.qth_attribution() if ext else None}


def _period_days(qs, default_days):
    """Zeitraum der Stationsliste/Karte: „hours“ (0,5 = 30 min … 8760 = 1 Jahr, 0 = alles) oder alt „days“."""
    if "hours" in qs:
        h = float(qs.get("hours") or 0)
        return h / 24.0 if h > 0 else 0
    return float(qs.get("days", default_days) or 0)


_MESH_PORT = {"t": 0, "v": "auto"}


def mesh_port():
    """Einstellung „Mesh-Node“ (auto | off | /dev/…) – höchstens alle 30 s aus der Datei gelesen."""
    if time.time() - _MESH_PORT["t"] > 30:
        _MESH_PORT.update(t=time.time(), v=str(read_json(SETTINGS, {}).get("mesh_port", "auto") or "auto"))
    return _MESH_PORT["v"]


_MESH_HAT = {"t": 0, "v": None}


def mesh_hat():
    """1.8.240 (K3): Adresse des Companions von openHop, wenn der Bot über den HAT laufen soll – sonst None (höchstens
    alle 10 s aus der Datei gelesen; nach einer Änderung im Dashboard sofort)."""
    if time.time() - _MESH_HAT["t"] > 10:
        import hat as HAT
        _MESH_HAT.update(t=time.time(), v=MESH.HAT_ADDR if HAT.lora_cfg(read_json(SETTINGS, {}))["bot"] else None)
    return _MESH_HAT["v"]


_HAT_ROOMS = {"t": 0, "v": []}


def hat_rooms():
    """1.8.241 (K6): Room-Server auf dem HAT für die Anmeldung des Bots – öffentlicher Schlüssel und Name, nur mit Bot
    über den HAT (höchstens alle 10 s aus der Datei gelesen)."""
    if time.time() - _HAT_ROOMS["t"] > 10:
        import hat as HAT
        lc = HAT.lora_cfg(read_json(SETTINGS, {}))
        rm = lc["room"] or {}
        key = str(rm.get("key") or "").lower()
        _HAT_ROOMS.update(t=time.time(), v=[{"key": key, "name": rm.get("name") or ""}] if lc["bot"] and len(key) == 64 else [])
    return _HAT_ROOMS["v"]


def hat_room_card():
    """Room-Server auf dem HAT für die Mesh-Karte (1.8.249): Name, Schlüsselanfang, übernommen am, Anmeldestand des Bots –
    None, solange keiner umgezogen ist. Ohne Passwörter."""
    import hat as HAT
    rm = HAT.lora_cfg(read_json(SETTINGS, {}))["room"] or {}
    key = str(rm.get("key") or "").lower()
    if len(key) != 64:
        return None
    rl = MESH.ROOMS.get(key) or {}
    return {"name": rm.get("name") or "", "key": key[:12], "cloned": rm.get("cloned"),
            "login": {"logged_in": bool(rl.get("logged_in")), "admin": bool(rl.get("admin")), "failed": bool(rl.get("failed")),
                      "pending": bool(rl.get("pending"))}}


def hat_room_board():
    """Brett des Rooms auf dem HAT (1.8.249): was der Room-Server selbst gespeichert hat (openHop), Server-Beiträge
    erkannt am Schlüsselanfang; dazu die älteren Beiträge vom USB-Room aus der Liste des Pi (vor dem Umzug, gleicher
    Name), Einstellungen (ohne Passwörter) und Anmeldestand des Bots."""
    import hat as HAT
    st = read_json(SETTINGS, {})
    rm = HAT.lora_cfg(st)["room"] or {}
    key = str(rm.get("key") or "").lower()
    if len(key) != 64:
        raise ValueError("Auf dem HAT läuft noch kein Room-Server")
    b = HAT.room_api("board")
    posts = [dict(p, server=str(p.get("prefix") or "")[:8] == key[:8]) for p in (b.get("posts") or [])]
    old, cl, names = [], rm.get("cloned") or 0, {rm.get("name"), rm.get("orig")} - {None, ""}
    for m in MESH.messages(200, kind="room")["messages"]:
        try:
            t = datetime.fromisoformat(str(m["time"]).replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        if m.get("channel_name") in names and (not cl or t < cl):
            old.append({"id": m["id"], "t": t, "author": m.get("sender") or "", "text": m.get("text") or ""})
    lo = HAT.lora_status()
    cfg = dict((lo.get("config") or {}).get("room") or {})
    return {"ok": bool(b.get("ok")), "error": b.get("error"), "posts": posts, "stats": b.get("stats") or {}, "old": old,
            "cfg": cfg, "tx": (lo.get("config") or {}).get("mode") == "forward", "active": bool(lo.get("active")),
            **(hat_room_card() or {})}


def _usb_node():
    """Werte des verbundenen Nodes samt Modell – beim Heltec V4 & Co. rechnet der HAT dessen Verstärker mit (1.8.301)."""
    ms = MESH.status() or {}
    return dict(ms["self"], model=(ms.get("device") or {}).get("model")) if ms.get("self") else None


def hat_regions():
    """Regionen, die der Repeater auf dem HAT weiterleitet, dazu die im Mesh gefundenen zur Auswahl (ohne ihn selbst)."""
    import hat as HAT
    lo = HAT.lora_status()
    if not (lo.get("installed") and lo.get("active")):
        raise ValueError("openHop läuft nicht")
    d = HAT.region_api()
    if not d.get("ok"):
        raise ValueError(f"openHop: {d.get('error')}")
    own = (lo.get("config") or {}).get("name")
    found = {r: rp for r, ns in MESH.region_summary()["regions"].items() if MESH.REGION_RE.fullmatch(r)
             for rp in [[n for n in ns if n != own]] if rp}
    own_r = str((_SCOPE_CACHE.get("cur") or {}).get("name") or "")     # Region des eigenen Companions: immer anhakbar (1.8.301)
    if not own_r:
        try:
            own_r = str((mesh_scope_info() or {}).get("current") or "")
        except Exception:
            own_r = ""
    return {"ok": True, "regions": d["regions"], "unscoped": d.get("unscoped"), "found": found, "max": HAT.REGION_MAX,
            "own": own_r if MESH.REGION_RE.fullmatch(own_r) else ""}


def hat_room_members():
    """Mitglieder des Rooms auf dem HAT (1.8.259, nur zum Ansehen): Zugriffsliste und Abgleich des Bretts aus openHop –
    Schlüsselanfang, Name, Rolle, zuletzt angemeldet/aktiv, offene Beiträge; der eigene Bot ist markiert (Schlüsselanfang
    des verbundenen Companions). Verwalten bleibt in der Benutzerverwaltung des Room-Servers."""
    import hat as HAT
    st = read_json(SETTINGS, {})
    rm = HAT.lora_cfg(st)["room"] or {}
    if len(str(rm.get("key") or "")) != 64:
        raise ValueError("Auf dem HAT läuft noch kein Room-Server")
    r = HAT.room_api("members")
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error") or "openHop antwortet nicht", "members": []}
    me = str((MESH.status().get("self") or {}).get("key") or "").lower()[:8]
    out = []
    for m in r.get("members") or []:
        pf = str(m.get("prefix") or "")[:8].lower()
        nm = str(m.get("name") or "")[:32]
        if not nm and len(pf) == 8:                              # openHop kennt nur Namen aus Adverts, den eigenen Bot nie (1.8.301)
            nm = str((MESH.status().get("self") or {}).get("name") or "") if pf == me else str((MESH.node_row(pf) or {}).get("name") or "")
        out.append({"prefix": pf, "name": nm[:32], "type": str(m.get("type") or "")[:16],
                    "role": m.get("role") if m.get("role") in ("guest", "read_only", "read_write", "admin") else "",
                    "stored": bool(m.get("stored")), "login": m.get("login"), "active": m.get("active"), "acl": bool(m.get("acl")),
                    "unsynced": int(m.get("unsynced") or 0), "failures": int(m.get("failures") or 0), "pending": bool(m.get("pending")),
                    "bot": bool(me) and pf == me})
    return {"ok": True, "members": out, "store_error": bool(r.get("errors"))}


def _room_pw(v):
    """Admin-Passwort des Rooms auf dem HAT: 1–15 Zeichen ohne Leer- und Steuerzeichen (nie gespeichert außer in openHop)."""
    v = str(v or "")
    if not 0 < len(v.encode("utf-8")) <= 15 or any(ord(c) <= 32 or ord(c) == 127 for c in v):
        raise ValueError("Admin-Passwort: 1 bis 15 Zeichen, ohne Leerzeichen")
    return v


def hat_save_lora(**kw):
    """hat.lora in den Einstellungen ändern (Bot über den HAT, übernommen am …) – für den Ablauf in hat.clone_run."""
    def f(st):
        c = dict(st["hat"]) if isinstance(st.get("hat"), dict) else {}
        lc = dict(c["lora"]) if isinstance(c.get("lora"), dict) else {}
        lc.update(kw)
        c["lora"] = lc
        st["hat"] = c
    SIO.update(SETTINGS, f)
    _MESH_HAT["t"] = 0
    _HAT_ROOMS["t"] = 0


def mesh_info_for_hat():
    """Für die HAT-Karte (1.8.240): über welchen Weg der Companion verbunden ist, ob ein USB-Companion ruht – ohne
    Namen, Schlüssel oder Pfade."""
    s = MESH.STATUS
    on = s.get("state") == "connected"
    rooms = [{"key": sv.get("key"), "name": sv.get("name") or ""} for sv in list(MESH.SERVERS.values())
             if sv.get("role_id") == "room_server" and sv.get("key")]
    hr = next(iter(hat_rooms()), None)
    rl = MESH.ROOMS.get(hr["key"]) if hr else None
    return {"connected": on, "via": ("hat" if MESH.is_tcp(s.get("port")) else "usb") if on else "",
            "parked": sorted(MESH.port_name(p) for p in list(MESH._PARKED)), "usb_rooms": rooms,       # 1.8.241
            "room_login": {"logged_in": bool(rl.get("logged_in")), "admin": bool(rl.get("admin")), "failed": bool(rl.get("failed")),
                           "pending": bool(rl.get("pending"))} if rl else None}


def mesh_notice(kind, port):
    try:
        import notices as NT
        if kind == "access":
            user = os.environ.get("USER") or os.environ.get("LOGNAME") or "pi"
            NT.raise_("mesh_access", "warn", "hardware", "Kein Zugriff auf den Mesh-Node",
                      f"{MESH.port_name(port)} – Hesperos DX darf die serielle Schnittstelle nicht öffnen.",   # ohne MAC (1.8.207)
                      fix="Benutzer in die Gruppe dialout aufnehmen und den Pi neu starten:",
                      cmd=f"sudo usermod -aG dialout {user}")
        else:
            NT.clear("mesh_access")
    except Exception:
        pass


_mesh_alert_seen = {}


def _bot_status(now=None):
    """Für !status (1.8.202: was der Pi gerade treibt, nicht nur der nächste Scan und Überflug): Tätigkeit mit
    Einzelheiten (Live/Dauerwache mit Frequenz, Betriebsart und Dekoder; Scan mit Band und Fortschritt; Überflug mit
    Satellit und Ende), was heute dabei herauskam, nächster Scan, Temperatur. Jeder Teil einzeln – fehlt einer, bleibt
    er einfach weg."""
    now = now or time.time()
    act = {3: "sat", 2: "live", 1: "scan", 0: "idle"}.get(SYSMON.activity(), "idle")
    out = {"activity": act, "next_scan": None}
    st = {}
    try:
        st = load_status()
        n = st.get("next_scan_at")
        out["next_scan"] = datetime.fromisoformat(n).timestamp() if n else None
    except Exception:
        pass
    try:
        lv = _live
        if lv is not None and getattr(lv, "running", False):
            dec = getattr(getattr(lv, "dec", None), "active", None)
            out["live"] = {"freq_hz": int(getattr(lv, "active_hz", 0) or lv.freq_hz), "mode": lv.mode,
                           "watch": bool(getattr(lv, "keep_alive", False)), "decoder": dec or None}
    except Exception:
        pass
    if act == "scan":
        m = re.match(r"^(.+?) scannt (\d+)/(\d+)$", str(st.get("message") or ""))
        out["scan"] = {"phase": st.get("phase"), **({"band": m.group(1), "done": int(m.group(2)), "total": int(m.group(3))} if m else {})}
    if act == "sat":
        try:                                             # laufender Überflug: Name aus dem Status, Ende und Kanäle aus dem Plan
            import satellites as SAT
            m = re.match(r"^Satellit (.+?):", str(st.get("message") or ""))
            name = m.group(1) if m else None
            ps = [x for x in sat_passes().get("passes", []) if x.get("aos", 0) - 120 <= now < x.get("los", 0) + 60]
            cur = (next((x for x in ps if (x.get("result") or {}).get("state") == "running"), None)
                   or next((x for x in ps if name and x.get("name") and x["name"] in name), None)
                   or next((x for x in ps if x.get("status") not in ("skipped", "joined")), None) or {})
            ch = [SAT.BY_ID[c] for c in cur.get("channels") or [] if c in SAT.BY_ID]
            name = name or cur.get("name")
            out["pass"] = {"name": re.sub(r" \([^)]*\)", "", name) if name else None, "los": cur.get("los"),
                           "decoder": "SSTV" if any(c.get("sstv") for c in ch) else "APRS" if any(c.get("aprs") for c in ch) else None}
        except Exception:
            pass
    try:                                                 # heute (Ortszeit des Pi) – Scan, Überflüge und Live zusammen
        lt = time.localtime(now)
        t0 = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        since = datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds")
        db = db_connect()
        try:
            ST.ensure_tables(db)
            calls = db.execute(f"SELECT COUNT(DISTINCT call) FROM {ST.heard_from(db, since)} WHERE time >= ?", (since,)).fetchone()[0]
            hits, sstv = db.execute("""SELECT SUM(s.band != 'Satelliten'), SUM(p.mode = 'sstv') FROM peak p
                                       JOIN scan s ON s.id = p.scan_id WHERE s.time >= ?""", (since,)).fetchone()
        finally:
            db.close()
        import calendar
        import liveimages as LI                          # Live-SSTV-Bilder (keine Treffer in der Datenbank): Name mit UTC-Zeit
        live_sstv = 0
        for f in LI.REPORTS.glob("live_sstv_*.png"):
            mm = LI.NAME_RE.match(f.name)
            try:
                if mm and calendar.timegm(time.strptime(mm.group(2) + mm.group(3), "%Y%m%d%H%M%S")) >= t0:
                    live_sstv += 1
            except ValueError:
                pass
        out["today"] = {"calls": int(calls or 0), "hits": int(hits or 0), "sstv": int(sstv or 0) + live_sstv}
    except Exception:
        pass
    try:
        out["temp_c"] = SYSMON.cpu_temp()
    except Exception:
        pass
    return out


def _bot_dx(n):
    """Zuletzt gehörte Rufzeichen aus anderen Ländern (24 h); Neues fürs Logbuch zuerst und mit Stern."""
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    db = db_connect()
    try:
        ST.ensure_tables(db)
        rows = db.execute(f"""SELECT call, band, MAX(time) last FROM {ST.heard_from(db, since)} WHERE time >= ? GROUP BY call
                             ORDER BY last DESC LIMIT 300""", (since,)).fetchall()
        new = set()
        try:
            nh = __import__("wavelog").new_heard(db, since, limit=50) or {}
            new = {x["call"] for x in nh.get("items") or []}
        except Exception:
            pass
    finally:
        db.close()
    try:
        import cty as CTY
        cdb = CTY.load()
    except Exception:
        cdb = None
    mine = (CTY.lookup(load_settings().get("my_call", ""), cdb) or {}).get("name") if cdb else None
    out = []
    for call, band, _last in rows:
        e = CTY.lookup(call, cdb) if cdb else None
        if cdb and (not e or e.get("name") == mine):
            continue                                     # eigenes Land (bzw. unbekannt) ist kein DX
        out.append({"call": call, "band": band or "", "new": call in new})
    out.sort(key=lambda x: not x["new"])
    return out[:n]


def _bot_grid(st):
    """Locator laut Einstellungen → Station, höchstens 6 Stellen (der genaue Standort bleibt auf dem Pi)."""
    g = str(st.get("my_locator") or "").strip()
    return g[:4].upper() + g[4:6].lower() if len(g) >= 4 else ""


def _bot_home(st, ms=None):
    """Eigener Standort für die Entfernung im !ping (1.8.151): zuerst die Position, die am Companion-Node eingestellt
    ist, dann die eines Room-Servers am Pi, zuletzt der Locator laut Einstellungen. (Breite, Länge, Quelle) oder None.
    Gesendet wird nur die Entfernung in km – nie die Position selbst."""
    ms = ms if ms is not None else MESH.status()
    def ok(d):
        try:
            la, lo = float((d or {}).get("lat") or 0), float((d or {}).get("lon") or 0)
        except (TypeError, ValueError):
            return None
        return (la, lo) if (la or lo) and -90 <= la <= 90 and -180 <= lo <= 180 else None
    p = ok(ms.get("self"))
    if p:
        return p + ("node",)
    for sv in ms.get("servers") or []:
        p = ok(sv)
        if p:
            return p + ("server",)
    g = str(st.get("my_locator") or "")
    if len(g) >= 4:
        import satellites as SAT
        return tuple(SAT.locator_to_latlon(g[:6])) + ("grid",)
    return None


def _bot_dist(key, st, ms=None, name=None):
    """Entfernung zum Absender (1.8.151): {"km": n} wenn sein Node eine Position angekündigt hat, {"missing": True}
    wenn nicht (die Antwort sagt dann, dass seine Position fehlt), None ohne eigenen Standort. Ohne Schlüssel (Kanal,
    1.8.174) über den Namen – nur wenn genau ein Node so heißt, sonst None (keine Entfernung statt einer falschen)."""
    home = _bot_home(st, ms)
    if not home:
        return None
    if key:
        pos = MESH.node_pos(key)
    else:
        if not name:
            return None
        pos = MESH.node_pos_by_name(name)
        if pos is None:                          # Name unbekannt/unklar: in der Antwort sagen statt still weglassen (1.8.195)
            return {"unknown": True}
        pos = None if pos == "nopos" else pos
    if not pos or not (pos[0] or pos[1]):
        return {"missing": True}
    import math
    la, lo = home[0], home[1]
    r = math.pi / 180
    c = math.sin(la * r) * math.sin(pos[0] * r) + math.cos(la * r) * math.cos(pos[0] * r) * math.cos((pos[1] - lo) * r)
    km = 6371 * math.acos(max(-1.0, min(1.0, c)))
    return {"km": round(km), "km_exact": round(km, 3), "from": home[2]}     # genau auf den Meter fürs Dashboard (1.8.178)


MESH_CONTACTS_MAX = 200


# Suche nach Regionen (1.8.186): die nächsten Repeater nacheinander fragen, welche Regionen sie weiterleiten – je
# Repeater ein eigener Auftrag, damit dazwischen anderes (Nachrichten, Abfragen) drankommt. Nur einer zur Zeit.
REGION_SCAN = {"running": False, "done": 0, "total": 0, "current": "", "answered": 0, "started": None, "ended": None}
_REGION_LOCK = threading.Lock()


_SCOPE_CACHE = {"t": 0.0, "cur": None}


def mesh_scope_info():
    """Region des Companions, gefundene Regionen, Stand der Suche. 1.8.230: während der Suche (und 60 s nach einer
    Abfrage) die zuletzt gelesene Region nehmen – sonst wartete die Abfrage hinter der Frage an einen Repeater (bis
    45 s), und das Dashboard zeigte so lange nichts."""
    cache = _SCOPE_CACHE
    if MESH.status().get("state") != "connected":
        cur = {"ok": False}
    elif cache["cur"] is not None and cache["cur"].get("ok") and (REGION_SCAN["running"] or time.time() - cache["t"] < 60):
        cur = cache["cur"]
    else:
        cur = MESH.command("scope_get", timeout=10)
        if cur.get("ok"):
            cache.update(t=time.time(), cur=cur)
    return {"ok": True, "current": cur.get("name") if cur.get("ok") else None,
            "supported": bool(cur.get("ok")), "error": cur.get("error"),
            "scan": dict(REGION_SCAN), **MESH.region_summary()}


def region_scan_start():
    with _REGION_LOCK:
        if REGION_SCAN["running"]:
            return {"ok": True, "already": True, "scan": dict(REGION_SCAN)}
        if MESH.status().get("state") != "connected":
            return {"ok": False, "error": "Kein Node verbunden"}
        cands = MESH.region_candidates()
        if not cands:
            return {"ok": False, "error": "Keine Repeater mit bekanntem Weg (höchstens 3 Sprünge, letzte 72 h) gehört"}
        REGION_SCAN.update(running=True, done=0, total=len(cands), current="", answered=0, started=time.time(), ended=None)

    def run():
        try:
            for i, (k, nm, hops) in enumerate(cands):
                REGION_SCAN["current"] = nm
                r = MESH.command("regions", timeout=45, key=k)
                if r.get("answered"):
                    REGION_SCAN["answered"] += 1
                REGION_SCAN["done"] = i + 1
                time.sleep(3)                                    # dem Mesh Luft lassen
        finally:
            REGION_SCAN.update(running=False, current="", ended=time.time())
            s = MESH.region_summary()
            APPLOG.log("INFO", "webapp", "mesh_regions_scan", asked=REGION_SCAN["total"], answered=REGION_SCAN["answered"],
                       regions=", ".join(s["regions"]) or "–")
    threading.Thread(target=run, daemon=True, name="regionscan").start()
    return {"ok": True, "scan": dict(REGION_SCAN)}


def mesh_contacts(st=None):
    """Eigene Kontaktliste in Hesperos (1.8.154): [{key (12 Hex), name, note}] – belegt am Node nichts."""
    st = read_json(SETTINGS, {}) if st is None else st
    out = []
    for c in st.get("mesh_contacts") or []:
        k = str((c or {}).get("key") or "").lower()[:12]
        if len(k) == 12 and all(x in "0123456789abcdef" for x in k):
            out.append({"key": k, "name": str(c.get("name") or "")[:32], "note": str(c.get("note") or "")[:120]})
    return out[:MESH_CONTACTS_MAX]


def mesh_node_info(key, st=None):
    """Steckbrief für das Dashboard: alles aus mesh.node_detail, dazu Entfernung (ab Companion-Position, Room-Server
    oder Locator – wie beim !ping), eigene Kontaktliste, Sperre beim Antwortbot, Regel in der Beobachtungsliste."""
    st = read_json(SETTINGS, {}) if st is None else st
    d = MESH.node_detail(key)
    if not d:
        return None
    try:
        dist = _bot_dist(d["key"], st)
    except Exception:
        dist = None
    d["km"] = (dist or {}).get("km_exact")                       # auf den Meter (1.8.178)
    c = next((x for x in mesh_contacts(st) if x["key"] == d["key"]), None)
    d["contact"] = c
    try:
        import meshbot as MB
        b = MB.blocked(d["key"]) or MB.blocked(d["key_full"][:12])
    except Exception:
        b = None
    d["bot_blocked"] = {"level": b.get("level"), "until": b.get("until")} if b else None
    import fnmatch
    d["watched"] = any(r.get("type") == "mesh_node" and fnmatch.fnmatch((d["name"] or "").lower(), str(r.get("value") or "").lower())
                       for r in st.get("watchlist") or [])
    # 1.8.160: „Kommt meist über“ mit Namen statt nur dem Kürzel (mehrdeutig: der Repeater, der dem Pi am nächsten
    # liegt – es ist der letzte Sprung), dazu der ganze Weg des letzten Adverts als eigene Zeile
    try:
        home = _bot_home(st)
    except Exception:
        home = None
    for v in (d.get("adverts") or {}).get("via") or []:
        if v.get("h") and v.get("name") == v["h"]:
            nm, sure = MESH.hop_name(v["h"], home)
            if nm:
                v.update(name=nm, sure=sure)
    try:
        rt = MESH.node_routes(d["key"], home, 1)
    except Exception:
        rt = []
    d["route"] = [{"h": x["h"], "name": x.get("name"), "sure": bool(x.get("sure"))} for x in (rt[0]["path"] if rt else [])]
    try:                                                          # alle Wege der letzten 30 Tage (1.8.164)
        d["paths"] = MESH.node_paths(d["key"], home, 30)
    except Exception:
        d["paths"] = []
    d["pubkey"] = d.pop("key_full", None)                         # ganzer öffentlicher Schlüssel (1.8.164)
    # Koordinaten des Nodes und das GPS aus seiner Telemetrie werden seit 1.8.163 angezeigt – der Node sendet sie selbst
    # aus, und auf der Karte im Steckbrief steht der Punkt ohnehin (vorher nur „vorhanden“ bzw. nur die Entfernung)
    d["has_pos"] = d.get("lat") is not None and bool(d.get("lat") or d.get("lon"))
    return d


def scan_not_needed(settings=None):
    """Gerade (Zeitplan oder Auswahl) nur „Satelliten“ gewählt: Der Scan hätte nichts zu tun (1.8.285). Liest nur, was
    nötig ist; klappt das nicht, gilt „Scan nötig“ – diese Prüfung hält nie einen Scan auf."""
    try:
        st = settings or read_json(SETTINGS, {})
        act = st.get("schedule_active") if settings else _active_schedule_info(st)
        return __import__("scan_plan").only_sats(act.get("bands") if act else st.get("selected_bands"))
    except Exception:
        return False


SCAN_NOTHING = {"ok": False, "nothing": True, "error": "Nur „Satelliten“ gewählt – dafür braucht es keinen Scan, Überflüge nimmt Hesperos von selbst auf"}


def scan_now():
    """„Scan jetzt“ (Dashboard und Antwortbot, als Funktion seit 1.8.226): {"ok", "already_running"?, "fallback"?} oder
    {"ok": False, "live": True, "error"} wenn Live läuft, {"ok": False, "nothing": True, "error"} wenn es nichts zu scannen gibt."""
    if scan_not_needed():
        return dict(SCAN_NOTHING)
    if live_status().get("active") and not (_live and _live.device == "trx"):   # Funkgerät: kein Stick belegt (1.8.229)
        return {"ok": False, "live": True, "error": "Live-Empfang läuft – erst stoppen"}
    bg_yield("Scan")                                         # Hintergrund-Suche des Pools gibt PMSDR und Stick her
    st = load_status()
    stale = False
    if st.get("state") == "queued":
        try:
            stale = (datetime.now(timezone.utc) - datetime.fromisoformat(st.get("updated_at"))).total_seconds() > 120
        except Exception:
            stale = True
    if st.get("scan_running") or (st.get("state") == "queued" and not stale):
        return {"ok": True, "already_running": True}
    save_status({"state": "queued", "phase": "queued", "progress": 0,
                 "message": "Scan wurde angefordert", "run_id": None,
                 "started_at": None, "updated_at": now_iso()})
    hb = __import__("rundir").path("scheduler.heartbeat")
    if hb.exists() and (time.time() - hb.stat().st_mtime) < 60:
        TRIGGER.touch()
        return {"ok": True}
    # Scheduler tot -> Scan direkt starten, damit der Knopf immer funktioniert
    APPLOG.log("WARN", "webapp", "scheduler_dead_fallback", note="run_cycle.sh direkt gestartet")
    __import__("logcap").cap(BASE / "log" / "scan-cycle.log")             # ab 5 MB alte Fassung (1.8.204)
    with open(BASE / "log" / "scan-cycle.log", "a", encoding="utf-8") as out:
        subprocess.Popen([str(BASE / "bin" / "run_cycle.sh")],                 # nimmt seine Sperren selbst
                         stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    return {"ok": True, "fallback": True}


SCAN_PAUSE = BASE / "data" / "scan_pause.json"
BOT_REBOOT = BASE / "data" / "meshbot_reboot.json"


def scan_pause(sec):
    """Scans im Takt aussetzen (!pause, 1.8.226): sec > 0 bis jetzt + sec, 0 = wieder nach Plan. Der Zeitplaner liest
    data/scan_pause.json; Überflüge und Live laufen weiter. Hinweis im Dashboard, solange es gilt."""
    import notices as NT
    import timefmt as TF
    if sec <= 0:
        SCAN_PAUSE.unlink(missing_ok=True)
        NT.clear("scan_pause", "wieder nach Plan")
        APPLOG.log("INFO", "webapp", "scan_pause", until=None, via="mesh")
        return 0
    until = time.time() + sec
    write_json(SCAN_PAUSE, {"until": until, "by": "mesh"})
    NT.raise_("scan_pause", "info", "scan", f"Scans ausgesetzt bis {TF.hm(until)}",
              "Per MeshCore-Befehl !pause. Überflüge, Live und die Dauerwache laufen weiter.",
              fix="Früher weiter: !pause aus – oder diese Datei löschen: data/scan_pause.json", notify=False)
    APPLOG.log("INFO", "webapp", "scan_pause", until=time.strftime("%Y-%m-%d %H:%M", time.gmtime(until)) + " UTC", via="mesh")
    return until


def _bot_scan(confirmed):
    """!scan: läuft Live/Dauerwache, erst fragen; bestätigt hält Live an (wie beim Zeitplan) und läuft nach dem Scan
    auf derselben Frequenz weiter."""
    if scan_not_needed():                                    # Live dafür nicht anhalten (1.8.285)
        return {"ok": False, "error": SCAN_NOTHING["error"]}
    ls = live_status()
    if not ls.get("active") or (_live and _live.device == "trx"):     # Funkgerät: Live läuft einfach weiter (1.8.229)
        r = scan_now()
        return {"ok": r.get("ok"), "already": r.get("already_running"), "error": r.get("error")}
    what = (("Dauerwache " if ls.get("watch") else "Live ") + f"{(ls.get('freq_hz') or 0) / 1e6:.4f} MHz").replace(".", ",")
    if not confirmed:
        return {"live": what}
    write_json(LIVE_YIELD, {"why": "scan", "t": time.time()})

    def go():
        for _ in range(60):                                  # bis die Dauerwache den Stick freigibt (watch_tick)
            if not (_live and _live.running):
                break
            time.sleep(1)
        r = scan_now()
        y = read_json(LIVE_YIELD, {}) or {}
        if y.get("why") == "scan":
            write_json(LIVE_YIELD, dict(y, started=bool(r.get("ok")), started_t=time.time()))
        APPLOG.log("INFO", "webapp", "scan_requested", via="mesh", ok=bool(r.get("ok")))
    threading.Thread(target=go, daemon=True, name="botscan").start()
    return {"ok": True, "yield": True}


def _bot_live(q):
    """!live / !wache: Live als Dauerwache starten (Gerät nach Frequenz, Betriebsart sonst aus dem Bandplan, Ende)."""
    if _pool.get("state"):                                    # Frequenzpool endet (1.8.228)
        pool_stop(stop_live=False, why="Antwortbot")
    auto_stop("Antwortbot (!live)")                           # Automatikbetrieb endet (1.8.231)
    st = read_json(SETTINGS, {})
    name = None
    if q.get("fav"):
        favs = st.get("live_favorites") or []
        f = q["fav"].strip()
        hit = favs[int(f) - 1] if f.isdigit() and 0 < int(f) <= len(favs) else next(
            (x for x in favs if f.lower() in str(x.get("name") or "").lower()), None)
        if not hit:
            return {"ok": False, "error": f"Favorit „{f}“ nicht gefunden ({len(favs)} gespeichert)"}
        freq, mode, name = int(hit["freq_hz"]), hit.get("mode"), hit.get("name")
    else:
        freq, mode = int(q["freq_hz"]), q.get("mode")
    seg = None
    try:
        dev = live_device_for(freq)                           # dieselbe Regel wie im Dashboard (1.8.277)
    except Exception:
        dev = "rtlsdr"
    for b in bandplan():
        if not b["start_hz"] <= freq <= b["stop_hz"]:
            continue
        for sg in b.get("segments") or []:
            if any(lo <= freq <= hi for lo, hi in (sg.get("ranges") or [])):
                seg = sg
                break
    if not mode:                                              # wie „Treffer live hören“ im Dashboard
        sm, side = str((seg or {}).get("mode") or ""), (seg or {}).get("sideband")
        mode = ("am" if sm == "am" else "wfm" if sm == "wfm" else side.lower() if side else
                "nfm" if sm in ("fm", "relais", "dv", "aprs", "pocsag", "data", "sat") or freq >= 30_000_000 else
                "lsb" if freq < 10_000_000 else "usb")
    until = 0.0
    if q.get("until"):
        kind, v = q["until"]
        if kind == "for":
            until = time.time() + v
        else:
            hh, mm = (int(x) for x in v.split(":"))
            lt = time.localtime() if __import__("timefmt").mode() != "utc" else time.gmtime()
            import calendar
            base = (time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1)) if __import__("timefmt").mode() != "utc"
                    else calendar.timegm((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, 0)))
            until = base if base > time.time() + 60 else base + 86400
    try:
        with _scan_guard_bot():
            live_start({"freq_hz": freq, "mode": mode, "device": dev})
        watch_set(True, until)
    except (ValueError, RuntimeError) as e:
        return {"ok": False, "error": str(e)[:100]}
    APPLOG.log("INFO", "webapp", "live_by_bot", freq_hz=freq, mode=mode, device=dev, until=until or None)
    return {"ok": True, "freq_hz": freq, "mode": mode, "until": until or None, "name": name}


class _scan_guard_bot:
    """Läuft gerade ein Scan, startet Live nicht dazwischen (wie im Dashboard)."""
    def __enter__(self):
        if scan_running():
            raise ValueError("Gerade läuft ein Scan – bitte warten (!stop beendet Live, nicht den Scan)")
        return self

    def __exit__(self, *a):
        return False


def _bot_live_state():
    ls = live_status()
    if not ls.get("active"):
        return {"active": False}
    what = ("Dauerwache " if ls.get("watch") else "Live ") + f"{(ls.get('freq_hz') or 0) / 1e6:.4f} MHz".replace(".", ",")
    return {"active": True, "what": what}


def _bot_stop():
    auto_stop("Antwortbot (!stop)")                           # auch Automatikbetrieb und Sendung (1.8.231)
    if _watch_cfg():
        watch_set(False)
    live_stop()
    APPLOG.log("INFO", "webapp", "live_stopped_by_bot")


def _bot_reboot(key12):
    """!reboot: Absender merken (nach dem Start meldet sich der Pi bei ihm), dann neu starten."""
    import services as SV
    write_json(BOT_REBOOT, {"to": key12, "t": time.time()})
    APPLOG.log("WARN", "webapp", "reboot_requested", via="mesh")

    def later():
        time.sleep(8)                                         # erst die Antwort übers Mesh rausgehen lassen
        SV.reboot()
    threading.Thread(target=later, daemon=True, name="botreboot").start()


def bot_reboot_notice():
    """Nach einem Neustart per !reboot: sobald der Companion verbunden ist, „wieder da“ an den Absender (einmal)."""
    if not BOT_REBOOT.exists():
        return

    def run():
        d = read_json(BOT_REBOOT, {}) or {}
        BOT_REBOOT.unlink(missing_ok=True)
        if not d.get("to") or time.time() - float(d.get("t") or 0) > 3600:
            return
        for _ in range(120):                                  # bis zu 10 min auf den Companion warten
            if (MESH.status() or {}).get("state") == "connected":
                break
            time.sleep(5)
        else:
            return
        time.sleep(5)
        mins = max(1, round((time.time() - float(d["t"])) / 60))
        r = MESH.command("send", timeout=20, to=d["to"], text=f"Hesperos wieder da (Neustart vor {mins} min)")
        APPLOG.log("INFO" if (r or {}).get("ok") else "WARN", "mesh", "mesh_bot_back", ok=bool((r or {}).get("ok")))
    threading.Thread(target=run, daemon=True, name="botback").start()


def _bot_net():
    import health as HL
    import netheal as NH
    out = {"internet": HL.internet_ok(2.0), "telegram": None, "link": "none", "dbm": None, "blips": None}
    raw = read_json(SETTINGS, {}).get("notify") or {}
    if raw.get("push") == "telegram":
        import socket
        try:
            with socket.create_connection(("api.telegram.org", 443), timeout=3):
                out["telegram"] = True
        except OSError:
            out["telegram"] = False
    try:
        ns = NH.status()
        if ns.get("cable"):
            out["link"] = "cable"
        elif ns.get("connected"):
            act = next((n for n in NH.networks() if n.get("active")), None)
            out["link"] = "fallback" if act and act.get("fallback") else "wifi"
            out["dbm"] = ns.get("dbm")
        out["blips"] = (ns.get("blips") or {}).get("n")
    except Exception:
        pass
    return out


def _bot_sys():
    import backup as BK
    s = HK.system_status()
    th = s.get("throttled") or {}
    return {"temp_c": s.get("cpu_temp_c"), "load": (s.get("load") or [None])[0], "free_gb": (s.get("disk") or {}).get("free_gb"),
            "undervoltage": th.get("undervoltage") if th else None, "uptime_h": s.get("uptime_h"),
            "backup": {"last": (BK.auto_state() or {}).get("last"), "error": (BK.auto_state() or {}).get("error")}}


def event_names():
    """Klartext der Protokoll-Ereignisse (deutsch, englisch) für !log (1.8.304) – aus denselben Listen wie im Dashboard (web/app.js,
    web/i18n.js), damit es sie nur einmal gibt. Fehlt etwas, bleibt das Kürzel."""
    try:
        s = (BASE / "web" / "app.js").read_text(encoding="utf-8")
        a = s.index("const EVENT_TEXT = {")
        de = {k: v.replace("\\'", "'") for k, v in re.findall(r"""'?\b([a-z][\w.]*)'?:\s*'((?:[^'\\\n]|\\.)*)'""", s[a:s.index("\n  };", a)])}
        i18 = (BASE / "web" / "i18n.js").read_text(encoding="utf-8")
        tr = {}
        for v in set(de.values()):
            q = "(?:'" + re.escape(v.replace("'", "\\'")) + "'|\"" + re.escape(v) + "\")"
            m = re.search(q + r":\s*(?:'((?:[^'\\\n]|\\.)*)'|\"([^\"\n]*)\")", i18)
            if m:
                tr[v] = (m.group(1) or m.group(2) or "").replace("\\'", "'")
        return de, {k: tr.get(v, v) for k, v in de.items()}
    except (OSError, ValueError):
        return {}, {}


def _bot_log():
    from applog import read
    since = datetime.fromtimestamp(time.time() - 86400, timezone.utc).isoformat(timespec="seconds")
    recs = [x for x in read(limit=20000, level="WARN", since=since) if x.get("level") in ("WARN", "ERROR")]

    def t(x):
        try:
            return datetime.fromisoformat(x["ts"]).timestamp()
        except Exception:
            return 0.0
    de, en = event_names()
    def name(x, d):
        ev = str(x.get("event") or "")
        return d.get(f"{x.get('component')}.{ev}") or d.get(ev) or ev
    recent = [{"t": t(x), "level": x["level"], "component": x.get("component"), "event": x.get("event"),
               "text": name(x, de), "text_en": name(x, en)} for x in recs[:10]]
    return {"warn": sum(1 for x in recs if x["level"] == "WARN"), "error": sum(1 for x in recs if x["level"] == "ERROR"),
            "last": recent[0] if recent else None, "recent": recent}


def _bot_notices():
    import notices as NT
    return [{"title": x.get("title"), "detail": x.get("detail")} for x in NT.listing().get("items") or [] if x.get("active")]


def _bot_logtg():
    raw = read_json(SETTINGS, {}).get("notify") or {}
    if not NOTIFY.push_on(raw):
        return {"ok": False, "error": "Telegram nicht eingerichtet"}
    try:
        txt = NOTIFY.log_text(["ERROR", "WARN"], 24)
        NOTIFY.send_document(f"Protokoll {time.strftime('%d.%m.%Y %H:%M')}", f"hesperosdx-log-{time.strftime('%Y%m%d-%H%M')}.txt",
                             txt, dict(raw, enabled=False))       # nur Telegram, keine Mail
        return {"ok": True, "n": max(0, txt.count("\n") - 2)}
    except Exception as e:
        return {"ok": False, "error": ("nicht erreichbar (kein Internet?)" if NOTIFY._network_error(e) else type(e).__name__)}


def _bot_diag():
    raw = read_json(SETTINGS, {}).get("notify") or {}
    if raw.get("push") != "telegram":
        return {"ok": False, "error": "Telegram nicht eingerichtet"}
    try:
        import diag
        pth, name = diag.prepared()
        size = pth.stat().st_size
        if size > 45 * 1024 * 1024:
            return {"ok": False, "error": f"zu groß für Telegram ({round(size / 1048576)} MB)"}
        NOTIFY.send_document("Diagnosepaket", name, pth.read_bytes(), dict(raw, enabled=False))
        APPLOG.log("INFO", "webapp", "diagnose_sent", via="mesh", mb=round(size / 1048576, 1))
        return {"ok": True, "mb": round(size / 1048576, 1)}
    except Exception as e:
        return {"ok": False, "error": ("nicht erreichbar (kein Internet?)" if NOTIFY._network_error(e) else f"{type(e).__name__}")[:60]}


def _trx_local(ip):
    """Aufruf aus dem Heimnetz? (privat, Loopback, Link-Local – nicht 100.64/10: so kommen Tailscale & Co. von außen)"""
    import ipaddress
    try:
        a = ipaddress.ip_address(str(ip or "").split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10"):
        return False
    return a.is_private or a.is_loopback or a.is_link_local


def pmsdr_info():
    """Für System → Geräte (1.8.275): Zustand der PMSDR (Platine, Soundkarte, Steuerung) und ihre Einstellungen."""
    try:
        hw = dict(DEV.detect_hardware().get("pmsdr") or {})
    except Exception:
        hw = {}
    port = str(hw.pop("port", "") or "")                        # keine USB-Pfade ins Dashboard
    cfg = read_json(SCANNER_CONFIG, {})
    card = ("Behringer UCA202/UCA222" if "uca202" in port else "TerraTec Aureon") if hw.get("audio") else None
    return dict(hw, card=card, conj=bool(cfg.get("iq_conjugate", False)),
                ppm=float(cfg.get("frequency_correction_ppm", 0.0) or 0.0), why=_beacon_pmsdr_why())


def trx_info(st=None):
    """Für das Dashboard: Einstellung, Auswahl (Geräte, Anschlüsse, Soundkarten, Bänder, Betriebsarten), Sendezustand."""
    import trx as TRX
    st = read_json(SETTINGS, {}) if st is None else st
    busy = set()
    try:
        busy = {p for p in list(getattr(MESH, "_ACTIVE", {}) or {})}      # MeshCore-Node und Server am USB
    except Exception:
        pass
    c = TRX.cfg(st)
    ports, audio = TRX.ports(busy), TRX.audio_devices()
    sug = None                                       # 1.8.275: Soundkarte im selben USB-Kabel wie der CAT-Anschluss
    if c["port"]:
        pu = next((x.get("usb") for x in ports if x["id"] == c["port"]), None) or TRX.usb_of_tty(c["port"])
        a = TRX.audio_partner(pu, audio)
        if a and a["id"] != c["audio"]:
            sug = {"id": a["id"], "name": a["name"]}
    return {"config": c, "models": TRX.model_list(), "tested": list(TRX.TESTED), "conn": _trx_conn_why(c), "audio_suggest": sug,
            "bauds": list(TRX.BAUDS), "bands": [b for b, _, _ in TRX.BANDS], "ports": ports,
            "audio": audio, "sstv_modes": [{"id": k, "name": v[0], "secs": v[2]} for k, v in TRX.SSTV_MODES.items()],
            "tx": TRX.tx_state(), "image": TRX.CQ_IMG.exists(), "card": TRX.CARD_IMG.exists(),
            "card_bg": {k: v.exists() for k, v in TRX.CARD_BG.items()},
            "call": st.get("my_call") or "", "password": AUTH.enabled(), "rx_max_hz": TRX.RX_MAX_HZ,
            "mixer": TRX.mixer(TRX.cfg(st)["audio"]), "rx_peak_db": _trx_rx_peak(), "tx_db_min": TRX.TX_DB_MIN}


def _trx_rx_peak():
    """Spitzenpegel am Eingang der Soundkarte in den letzten 4 s (dBFS), solange Live über das Funkgerät läuft."""
    live = _live
    if not (live and live.running and live.device == "trx"):
        return None
    now = time.time()
    pk = [p for t, p in list(getattr(live, "trx_peaks", []) or []) if now - t < 4]
    if not pk:
        return None
    import math
    return round(20 * math.log10(max(max(pk), 1) / 32768.0), 1)


def trx_test(ip):
    """Pegeltest (1.8.232): 10 s Ton 1900 Hz im eingestellten Sendepegel, am Ende das Rufzeichen als FSK-ID – geprüft wie
    eine Sendung von Hand (Haken, Passwort, Heimnetz, Band, kein Scan, keine Automatik). Live über das Funkgerät
    dekodiert so lange nicht mit; ein Stick pausiert. Zum Einstellen der ALC, am besten in die Dummy Load."""
    import trx as TRX
    if AUTO.get("state"):
        raise ValueError("Der Automatikbetrieb läuft – erst stoppen")
    st = read_json(SETTINGS, {})
    c = TRX.cfg(st)
    if not c["enabled"]:
        raise ValueError("Funkgerät nicht eingerichtet (System → Geräte → Funkgerät)")
    if not c["tx"]:
        raise ValueError("Senden noch nicht erlaubt – unter Empfang → SSTV → SSTV senden „Senden erlauben“ anhaken")
    if not c.get("audio") and c["model"] != 1:
        raise ValueError("Erst die Soundkarte des Funkgeräts wählen (Einrichten)")
    rs = TRX.status(c)
    why = ("Gerade läuft die Bakenrunde – danach senden" if beacon_busy() else None) or TRX.send_ok(
        c, st, AUTH.enabled(), _trx_local(ip), scan_running(), rs["freq_hz"])
    if why:
        APPLOG.log("WARN", "trx", "trx_tx_refused", why=why, freq_hz=rs["freq_hz"], image="test")
        raise ValueError(why)
    wav = TRX.render_test(st.get("my_call") or "", level_db=c["tx_db"])
    real = TRX.wav_seconds(wav)
    if _live and _live.running and _live.device == "trx":
        _trx_mute(_live)
    elif _live and _live.running:
        write_json(LIVE_YIELD, {"why": "tx", "until": time.time() + real + 15, "sat": "Senden (Funkgerät)"})
    meta = {"freq_hz": rs["freq_hz"], "mode": "test", "name": f"Pegeltest {TRX.TEST_HZ} Hz", "rig_mode": rs.get("mode"),
            "image": "test", "tx_db": c["tx_db"]}
    s = TRX.start_tx(c, wav, meta)
    APPLOG.log("INFO", "trx", "trx_tx_start", freq_hz=rs["freq_hz"], mode="test", secs=round(real, 1), max_w=c["max_w"], ip=ip,
               image="test", tx_db=c["tx_db"])
    return s


def trx_send(data, ip, auto=False):
    """SSTV-Bild senden (von Hand oder aus der Automatik): alle Prüfungen, Ton rechnen, Live pausieren bzw. bei Live über
    das Funkgerät nur den Dekoder stumm schalten, Sendeprozess starten."""
    import trx as TRX
    if AUTO.get("state") and not auto:
        raise ValueError("Der Automatikbetrieb läuft – erst stoppen")
    st = read_json(SETTINGS, {})
    c = TRX.cfg(st)
    img = TRX.CARD_IMG if data.get("image") == "card" else TRX.CQ_IMG       # CQ-Bild oder gebaute Karte (1.8.227)
    if not img.exists():
        raise ValueError("Erst eine Karte bauen" if img == TRX.CARD_IMG else "Erst ein Bild hochladen")
    mode = str(data.get("mode") or c["sstv_mode"])
    if mode not in TRX.SSTV_MODES:
        raise ValueError("SSTV-Betriebsart: unbekannt")
    if not c["enabled"]:
        raise ValueError("Funkgerät nicht eingerichtet (System → Geräte → Funkgerät)")
    if not c["tx"]:
        raise ValueError("Senden noch nicht erlaubt – unter Empfang → SSTV → SSTV senden „Senden erlauben“ anhaken")
    rs = TRX.status(c)                                       # Frequenz vom Funkgerät – gesendet wird, wo es steht
    why = ("Gerade läuft die Bakenrunde – danach senden" if beacon_busy() else None) or TRX.send_ok(
        c, st, AUTH.enabled(), _trx_local(ip), scan_running(), rs["freq_hz"])
    if why:
        APPLOG.log("WARN", "trx", "trx_tx_refused", why=why, freq_hz=rs["freq_hz"])
        raise ValueError(why)
    wav, secs = TRX.render(img, mode, st.get("my_call") or "", level_db=c["tx_db"])
    real = TRX.wav_seconds(wav)
    if _live and _live.running and _live.device == "trx":    # Live über dasselbe Funkgerät: nur nicht mitdekodieren (1.8.231)
        _trx_mute(_live)
    elif _live and _live.running:                            # Stick während des Sendens pausieren, danach weiter
        write_json(LIVE_YIELD, {"why": "tx", "until": time.time() + real + 15, "sat": "Senden (Funkgerät)"})
    meta = {"freq_hz": rs["freq_hz"], "mode": mode, "name": TRX.SSTV_MODES[mode][0], "rig_mode": rs.get("mode"),
            "image": "card" if img == TRX.CARD_IMG else "cq"}
    s = TRX.start_tx(c, wav, meta)
    APPLOG.log("INFO", "trx", "trx_tx_start", freq_hz=rs["freq_hz"], mode=mode, secs=round(real, 1), max_w=c["max_w"], ip=ip,
               image=meta["image"], auto=auto or None)
    return s


def trx_card(data):
    """Antwort- oder 73-Karte bauen (1.8.227): Rufzeichen der Gegenstation muss bestätigt sein (aus der FSK-ID
    vorgeschlagen oder getippt), RSV, dazu Name/QTH/Locator aus der Einrichtung, Datum/Zeit UTC, Frequenz vom Funkgerät
    (sonst die von Live) und klein das empfangene Bild."""
    import trx as TRX
    st = read_json(SETTINGS, {})
    c = TRX.cfg(st)
    kind = str(data.get("kind") or "reply")
    if kind not in TRX.CARD_KINDS:
        raise ValueError("Karte: Antwort oder 73")
    call = str(data.get("call") or "").strip().upper()
    if not TRX.CALL_RE.match(call):
        raise ValueError("Rufzeichen der Gegenstation: so nicht gültig")
    if not data.get("confirmed"):
        raise ValueError("Rufzeichen erst bestätigen (Haken „Rufzeichen stimmt“)")
    rsv = str(data.get("rsv") or "595").strip()
    if not TRX.RSV_RE.match(rsv):
        raise ValueError("RSV: drei Ziffern, z. B. 595")
    their = None
    if data.get("their"):
        import liveimages as LI
        their = LI.checked(data["their"])
    freq = None
    try:
        freq = TRX.status(c)["freq_hz"] if c["enabled"] else None
    except Exception:
        pass
    if not freq and _live and _live.running:
        freq = int(_live.active_hz or _live.freq_hz)
    d = {"call": call, "mycall": (st.get("my_call") or "").upper(), "rsv": rsv, "name": c.get("name"), "qth": c.get("qth"),
         "locator": c.get("loc"), "utc": time.strftime("%d.%m.%Y %H:%M", time.gmtime()),
         "freq_mhz": f"{freq / 1e6:.3f}" if freq else None}
    TRX.render_card(kind, d, their=their)
    APPLOG.log("INFO", "trx", "trx_card", kind=kind, call=call, rsv=rsv if kind == "reply" else None,
               image=their.name if their else None)
    return {"ok": True, "kind": kind, "call": call, "lines": TRX.card_lines(kind, d)}


def trx_start_safe():
    """Beim Start: läuft keine Sendung, aber das Funkgerät ist eingerichtet – Sendetaste sicherheitshalber los."""
    def run():
        try:
            import trx as TRX
            c = TRX.cfg(read_json(SETTINGS, {}))
            if c["enabled"] and not TRX.tx_state().get("active"):
                if not TRX.ptt_off_sure(c, tries=2):
                    APPLOG.log("WARN", "trx", "trx_ptt_check_failed", note="Funkgerät beim Start nicht erreichbar")
        except Exception:
            pass
    threading.Thread(target=run, daemon=True, name="trx-safe").start()


def clock_synced():
    """Uhr des Pi gestellt (NTP)? Wie timedatectl „NTPSynchronized“: der Kernel meldet über adjtimex(), ob ein
    Zeitdienst die Uhr führt – unabhängig davon, welcher (timesyncd, chrony, ntpd). Ohne Internet nach dem Start
    nein; dann prüft der Antwortbot nur, dass jede Sendezeit neuer ist als die letzte (1.8.222)."""
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        buf = ctypes.create_string_buffer(512)                  # struct timex, modes = 0: nur lesen
        return libc.adjtimex(buf) not in (-1, 5)                # 5 = TIME_ERROR: nicht synchron
    except Exception:
        return Path("/run/systemd/timesync/synchronized").exists()


def _bot_push(title, text, rich=None):
    """Antwort des Bots über Telegram/ntfy (1.8.222): {"ok"} oder {"ok": False, "why": off|net|err, "error"}.
    Nicht in den Postausgang – eine Antwort, die Stunden später kommt, hilft nicht; ohne Netz antwortet der Bot übers Mesh.
    rich (1.8.223): dieselbe Antwort als HTML mit gestreifter Tabelle – bei Telegram zuerst so; lehnt Telegram sie ab
    (alte Schnittstelle, Formatfehler), geht der Text raus und das Protokoll sagt warum."""
    raw = read_json(SETTINGS, {}).get("notify") or {}
    if not NOTIFY.push_on(raw):
        return {"ok": False, "why": "off"}
    if rich and raw.get("push") == "telegram":
        try:
            NOTIFY.send_rich(title, rich, raw)
            return {"ok": True, "rich": True}
        except Exception as e:
            if NOTIFY._network_error(e):
                return {"ok": False, "why": "net", "error": f"{type(e).__name__}"[:40]}
            why = f"{type(e).__name__}"
            try:                                        # Telegram sagt in der Antwort, was ihm nicht passt (ohne Token)
                why += ": " + str(json.loads(e.read().decode("utf-8", "replace")).get("description") or "")[:120]
            except Exception:
                pass
            APPLOG.log("WARN", "notify", "tg_rich_failed", error=why)
    try:
        NOTIFY.send_push(title, text, raw)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "why": "net" if NOTIFY._network_error(e) else "err", "error": f"{type(e).__name__}"[:40]}


def _bot_set_test(on):
    """!nolimit: Testbetrieb (1 h ohne Grenzen) an oder aus – wie der Knopf im Dashboard. Rückgabe: bis wann."""
    import meshbot as MB
    st = read_json(SETTINGS, {})
    c = MB.validate({"test": bool(on)}, st.get("mesh_bot"))
    st["mesh_bot"] = c
    write_json(SETTINGS, st)
    APPLOG.log("INFO", "webapp", "mesh_bot_test", on=bool(on), via="mesh",
               until=time.strftime("%H:%M", time.localtime(c["test_until"])) if on else None)
    return c["test_until"]


def hat_room_advert(key, via, ip=None):
    """Flood-Advert des Rooms auf dem HAT, sofort (1.8.302) – für !smar und den Knopf. Die Sperre prüft der Aufrufer."""
    import hat as HAT
    r = HAT.room_api("advert")
    err = None if r.get("ok") else str(r.get("error") or "openHop hat abgelehnt")[:160]
    APPLOG.log("WARN" if err else "INFO", "webapp", "hat_room_advert", via=via, ok=not err, error=err, **({"ip": ip} if ip else {}))
    return {"ok": not err, "error": err}


def _bot_rooms(ms):
    """Room-Server für !smar: der auf dem HAT zuerst, dann die am USB (1.8.302)."""
    hr = hat_room_card()
    return ([dict(hr, hat=True)] if hr else []) + [x for x in (ms.get("servers") or []) if x.get("role_id") == "room_server" and x.get("key")]


def _bot_room_advert(key):
    hr = hat_room_card()
    return hat_room_advert(key, "mesh") if hr and hr["key"] == key else MESH.server_command(key, "advert", timeout=20)


def _bot_owner_providers(st, ms):
    """Was die geheimen Befehle brauchen (1.8.222) – nur gebaut, wenn einer kam."""
    return {"prefix_keys": MESH.prefix_keys, "clock_ok": clock_synced, "push": _bot_push, "set_test": _bot_set_test,
            "heard": lambda h: MESH.heard_recent(h), "hm": lambda t: __import__("timefmt").hm(t, st),
            "advert_node": lambda: MESH.command("advert", timeout=20, flood=True),
            "rooms": lambda: _bot_rooms(ms), "advert_server": _bot_room_advert,
            "net": _bot_net, "sys": _bot_sys, "log": _bot_log, "notices": _bot_notices, "logtg": _bot_logtg, "diag": _bot_diag,
            "scan": _bot_scan, "live": _bot_live, "live_state": _bot_live_state, "stop": _bot_stop, "pause": scan_pause,
            "reboot": _bot_reboot}


def mesh_bot(data):
    """Antwortbot (1.8.100): im eigenen Faden – der Lesefaden des Nodes wartet nie, das Senden wartet auf den Node."""
    import meshbot as MB
    st = read_json(SETTINGS, {})
    c = MB.cfg(st)
    own = c["owner"]["on"] and MB.parse_owner(data.get("text"))      # geheime Befehle (1.8.222): auch bei Bot aus
    if not c["enabled"] or not MB.parse(data.get("text"), c["bare"]):   # 1.8.151: Schalter „ohne !“ auch hier
        if not own:
            return

    def run():
        try:
            import afutools as AFT
            ms = MESH.status()
            MB.handle(data, st, ms.get("channels") or {},
                      dict({"status": _bot_status, "passes": lambda n: next_passes(n), "wx": AFT.wx, "dx": _bot_dx, "span": lambda: heard_span(1.0),
                            "via": MESH.via_names, "grid": _bot_grid(st), "dist": lambda k, name=None: _bot_dist(k, st, ms, name),
                            "local": lambda t: __import__("timefmt").fmt(t, "%H:%M", st, m="local"),
                            "node": lambda: ms.get("self") or {}}, **(_bot_owner_providers(st, ms) if own else {})),
                      lambda kw: MESH.command("send", timeout=20, **kw), log=APPLOG.log,
                      limit_dm=MESH.MAX_DM, limit_chan=MESH.MAX_CHAN, me=(ms.get("self") or {}).get("name") or "")
        except Exception as e:
            APPLOG.log("WARN", "mesh", "mesh_bot_failed", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=run, daemon=True, name="meshbot").start()


def wp_mesh_event(kind, data):
    """MeshCore an die Webseite (1.8.115): nur einsortieren (Arbeitsspeicher), geschickt wird in wp_mesh_loop."""
    if (data or {}).get("private"):                         # privater Kanal: verlässt den Pi nie (1.8.124)
        return
    try:
        import wpmesh as WPM
        st = read_json(SETTINGS, {})
        if not WPM.cfg(st)["enabled"]:
            return
        WPM.on_event(kind, data, st, (MESH.status().get("self") or {}))
    except Exception as e:
        APPLOG.log("WARN", "mesh", "wp_mesh_failed", error=f"{type(e).__name__}: {e}"[:200])


def wp_mesh_tick():
    """Ein Durchlauf: Gesammeltes an die Webseite schicken. Fehler stehen im Kasten (WPM.STATE) und – nur bei einem
    neuen Fehler – einmal im Protokoll (1.8.116: vorher brach jeder Lauf ab, ohne dass es im Kasten stand)."""
    import wpmesh as WPM
    try:
        import station as STN
        st = read_json(SETTINGS, {})
        if WPM.cfg(st)["enabled"] and WPM.pending():
            WPM.flush(st, station=STN.name(st), log=APPLOG.log)
        WPM.flush_map(st, MESH.map_nodes, station=STN.name(st), log=APPLOG.log)     # Karte, alle 15 min (1.8.117)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"[:200]
        if WPM.STATE.get("error") != err:
            APPLOG.log("WARN", "mesh", "wp_mesh_failed", error=err)
        WPM.STATE["error"] = err


def wp_mesh_loop():
    while True:
        time.sleep(60)
        wp_mesh_tick()


def mesh_alert(kind, data):
    """Beobachtungsliste für den Mesh-Node (Rückruf aus bin/mesh.py, 1.8.47): Node gemeldet, Stichwort,
    Direktnachricht. Wie bei Live: je Regel und Node/Absender höchstens einmal in der Ruhezeit im Protokoll; die
    Meldung selbst begrenzt notify. Eigener Faden – der Lesefaden des Nodes wartet nie auf Netz oder Datenbank."""
    wp_mesh_event(kind, data)                               # an die Webseite (1.8.115) – nur einsortieren
    if kind not in ("msg", "node"):                         # advert, sent, Werte: nur für die Webseite
        return
    if kind == "msg" and data.get("backlog"):               # nachgeholt nach dem Verbinden (1.8.166): alt –
        return                                              # kein Antwortbot, keine Meldung (steht trotzdem in der Liste)
    if data.get("private"):                                 # privater Kanal (1.8.124): nur der Antwortbot, keine Meldung
        if kind == "msg":
            mesh_bot(data)
        return
    if kind == "msg":
        mesh_bot(data)
    def run():
        try:
            st = load_settings()
            if kind == "node" and data.get("lat") is not None:
                try:
                    import satellites as SAT
                    loc = st.get("my_locator", "")
                    if loc:
                        la, lo = SAT.locator_to_latlon(loc)
                        import math
                        r = math.pi / 180
                        c = (math.sin(la * r) * math.sin(data["lat"] * r)
                             + math.cos(la * r) * math.cos(data["lat"] * r) * math.cos((data["lon"] - lo) * r))
                        data["km"] = round(6371 * math.acos(max(-1.0, min(1.0, c))))
                except Exception:
                    pass
            hits = ST.mesh_rules(kind, data, st.get("watchlist"))
            if not hits:
                return
            t = time.time()
            ts = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
            db = db_connect()
            try:
                for rule, detail, subject in hits:
                    quiet = int(rule.get("quiet_min", 30))
                    key = (rule["id"], subject)
                    if time.time() - _mesh_alert_seen.get(key, 0) < quiet * 60:
                        continue
                    _mesh_alert_seen[key] = time.time()
                    label = rule.get("label") or f"{rule['type']} {rule['value']}"
                    db.execute("INSERT OR IGNORE INTO watch_hit (peak_id, rule_id, label, time, detail) VALUES (?,?,?,?,?)",
                               (-int(t * 1000), rule["id"], label, ts, detail))
                    db.commit()
                    APPLOG.log("INFO", "watch", "watch_hit", rule=label, detail=detail, source="mesh")
                    if rule.get("mail", True):
                        full = mesh_advert_full(data, st) if kind == "node" else None
                        NOTIFY.notify_watch(rule["id"], label, detail, quiet, source="mesh", **({"full": full} if full else {}))
            finally:
                db.close()
        except Exception as e:
            APPLOG.log("WARN", "watch", "mesh_alert_failed", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=run, daemon=True).start()


def mesh_advert_full(data, st):
    """Ausführlicher Text zum Advert, das die Beobachtungsliste gerade meldet (1.8.300). None, wenn der Node kein rohes
    Advert geliefert hat – dann bleibt es bei der einen Zeile. Position und Schlüssel stehen nur in der Nachricht, nicht im
    Protokoll."""
    try:
        a = MESH.last_advert(data.get("key"))
        if not a:
            return None
        import meshbot as MB
        home = _bot_home(st)
        names = [(_SCOPE_CACHE.get("cur") or {}).get("name")] + [sv.get("scope") for sv in MESH.status().get("servers") or []]
        return MB.advert_text(a, home, MESH.path_names(a["path"], home) if a.get("path") else [], MESH.region_of(a, names), st.get("ui_lang") == "en")
    except Exception as e:
        APPLOG.log("WARN", "watch", "mesh_alert_failed", error=f"{type(e).__name__}: {e}")
        return None


def mesh_overview(limit=100, before=None, nlimit=25, noffset=0, offset=0, chan="", alimit=25, aoffset=0):
    """Mesh-Karte: Nachrichten und gehörte Nodes je seitenweise (limit/offset, nlimit/noffset), Kanalwahl chan
    („dm“ = Direktnachrichten, sonst Kanalname, leer = alle außer dem schwarzen Brett)."""
    nt = []
    ps = mesh_port()                                                       # Pfad mit MAC: nur Kennung und Name (1.8.207)
    dev = ps not in ("auto", "off")
    out = {"status": MESH.status(), "port_setting": MESH.port_id(ps) if dev else ps,
           "port_setting_name": MESH.port_name(ps) if dev else "", "nodes": MESH.nodes(nlimit, noffset, nt),
           "radio_profiles": MESH.RADIO_PROFILES,
           "protected": AUTH.enabled(),                                   # private Kanäle möglich (1.8.124)
           "board": MESH.messages(50, kind="room")["messages"],          # schwarzes Brett (Room-Server)
           "hat_room": hat_room_card()}                                     # Room-Server auf dem HAT (1.8.249)
    ph = read_json(SETTINGS, {}).get("mesh_path_hash")                      # Kennung im Weg, zuletzt hier gesetzt (1.8.165)
    out["path_hash"] = ph if ph in (0, 1, 2) else None
    adv = MESH.adverts(alimit, aoffset)                                    # empfangene Ankündigungen (1.8.58)
    out["adverts"], out["adverts_total"], out["adverts_offset"] = adv["adverts"], adv["total"], aoffset
    if chan == "dm":
        out.update(MESH.messages(limit, before, kind="dm", offset=offset))
    elif chan:
        out.update(MESH.messages(limit, before, offset=offset, channel_name=chan))
    else:
        out.update(MESH.messages(limit, before, not_kind="room", offset=offset))
    out["nodes_total"], out["nodes_offset"] = nt[0], noffset
    # eigener Standort für die Entfernungen in den Listen (1.8.177): derselbe wie im Steckbrief und beim !ping –
    # Position am Companion-Node, sonst Room-Server am Pi, sonst Locator (vorher nur der Locator: andere km)
    try:
        h = _bot_home(read_json(SETTINGS, {}), out["status"])
        out["home"] = [round(h[0], 5), round(h[1], 5)] if h else None
    except Exception:
        out["home"] = None
    return out


def stations_map(days=0, q="", band=""):
    """Alle Stationen mit Locator für die Karte (unabhängig von der Seitenaufteilung der Liste), kompakt:
    [Rufzeichen, Breite, Länge, Locator, bestes SNR, Betriebsarten, Bänder, zuletzt]."""
    db = db_connect()
    ST.ensure_tables(db)
    ST.ensure_summary(db)
    like = (q.upper().replace("*", "%") + ("%" if "*" not in q else "")) if q else None
    if not days and not band:
        w, args = ("lat IS NOT NULL" + (" AND call LIKE ?" if like else ""), [like] if like else [])
        rows = [tuple(r) for r in db.execute(
            f"SELECT call, lat, lon, grid, best_snr, modes, bands, last FROM station WHERE {w}", args).fetchall()]
    else:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds") if days else ""
        where, args = ["time >= ?", "grid IS NOT NULL", "grid != ''"], [since]
        if like:
            where.append("call LIKE ?"); args.append(like)
        if band:
            where.append("band = ?"); args.append(band)
        hf = ST.heard_from(db, since, bool(band))                 # Zeitindex (1.8.213)
        q2 = db.execute(f"""SELECT call, MAX(grid), MAX(snr), group_concat(DISTINCT mode), group_concat(DISTINCT band), MAX(time)
                            FROM {hf} WHERE {' AND '.join(where)} GROUP BY call""", args).fetchall()
        rows = []
        for call, grid, snr, modes, bands, last in q2:
            la, lo = ST._latlon(grid)
            if la is not None:
                rows.append((call, la, lo, grid, snr, modes, bands, last))
    # Stationen ohne eigenen Locator, deren Standort afu.tools kennt (PSK Reporter/RBN) – als 9. Feld die Herkunft
    import afutools as AFT
    if not days and not band:
        w, args = ("(lat IS NULL)" + (" AND call LIKE ?" if like else ""), [like] if like else [])
        miss = db.execute(f"SELECT call, best_snr, modes, bands, last FROM station WHERE {w}", args).fetchall()
    else:
        where2 = [x for x in where if x not in ("grid IS NOT NULL", "grid != ''")]
        miss = db.execute(f"""SELECT call, MAX(snr), group_concat(DISTINCT mode), group_concat(DISTINCT band), MAX(time)
                              FROM {hf} WHERE {' AND '.join(where2)} GROUP BY call
                              HAVING COALESCE(MAX(grid), '') = ''""", args).fetchall()
    ext = AFT.qth_for(db, [m[0] for m in miss])
    n_ext = 0
    for call, snr, modes, bands, last in miss:
        e = ext.get(call)
        la, lo = ST._latlon(e["loc"]) if e else (None, None)
        if la is not None:
            rows.append((call, la, lo, e["loc"], snr, modes, bands, last, f"{e['src']} · {e['age_days']}"))
            n_ext += 1
    total = db.execute("SELECT COUNT(*) FROM station").fetchone()[0]
    db.close()
    loc = load_settings().get("my_locator", "")
    home = None
    try:
        import satellites as SAT
        home = [round(x, 3) for x in SAT.locator_to_latlon(loc)] if loc else None
    except Exception:
        pass
    return {"points": rows, "home": home, "total_stations": total, "ext": n_ext,
            "qth_sources": AFT.qth_attribution() if n_ext else None}


def activity(days=30):
    """Aktivität je Band und Stunde (UTC oder Ortszeit) sowie je Wochentag und Stunde.
    Gezählt werden Treffer je Abstimmung – so verfälscht es nicht, wann und wie oft gescannt wurde."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    hidden = [b["name"] for b in scanner_config().get("ranges", []) if b.get("legal") == "restricted" and not restricted_allowed()]
    excl = f" AND s.band NOT IN ({','.join('?' * len(hidden))})" if hidden else ""
    # Stunden und Wochentage in der eingestellten Zeit (Einstellungen → Station → Zeitangaben)
    T = "s.time" if __import__("timefmt").mode() == "utc" else "datetime(s.time, 'localtime')"
    db = db_connect()
    tunes = db.execute(f"""SELECT s.band, CAST(substr({T}, 12, 2) AS INTEGER) h, COUNT(*) n FROM scan s
                           WHERE s.time >= ? AND s.band != 'Satelliten'{excl} GROUP BY s.band, h""", [since] + hidden).fetchall()
    hits = db.execute(f"""SELECT s.band, CAST(substr({T}, 12, 2) AS INTEGER) h, COUNT(*) n FROM peak p JOIN scan s ON s.id = p.scan_id
                          WHERE s.time >= ? AND s.band != 'Satelliten'{excl} GROUP BY s.band, h""", [since] + hidden).fetchall()
    wk_t = db.execute(f"""SELECT CAST(strftime('%w', {T}) AS INTEGER) d, CAST(substr({T}, 12, 2) AS INTEGER) h, COUNT(*) n
                          FROM scan s WHERE s.time >= ? AND s.band != 'Satelliten'{excl} GROUP BY d, h""", [since] + hidden).fetchall()
    wk_h = db.execute(f"""SELECT CAST(strftime('%w', {T}) AS INTEGER) d, CAST(substr({T}, 12, 2) AS INTEGER) h, COUNT(*) n
                          FROM peak p JOIN scan s ON s.id = p.scan_id WHERE s.time >= ? AND s.band != 'Satelliten'{excl}
                          GROUP BY d, h""", [since] + hidden).fetchall()
    db.close()
    bands = {}
    for r in tunes:
        bands.setdefault(r["band"], {})[r["h"]] = {"tunes": r["n"], "hits": 0}
    for r in hits:
        bands.setdefault(r["band"], {}).setdefault(r["h"], {"tunes": 0, "hits": 0})["hits"] = r["n"]
    week = {}
    for r in wk_t:
        week.setdefault((r["d"] + 6) % 7, {})[r["h"]] = {"tunes": r["n"], "hits": 0}       # Mo = 0
    for r in wk_h:
        week.setdefault((r["d"] + 6) % 7, {}).setdefault(r["h"], {"tunes": 0, "hits": 0})["hits"] = r["n"]
    order = [b["name"] for b in scanner_config().get("ranges", [])]
    return {"days": days,
            "bands": [{"band": b, "hours": {str(h): v for h, v in bands[b].items()}}
                      for b in sorted(bands, key=lambda x: order.index(x) if x in order else 999)],
            "week": {str(d): {str(h): v for h, v in hs.items()} for d, hs in week.items()}}


def interference_list():
    db = db_connect()
    ST.ensure_tables(db)
    rows = [dict(r) for r in db.execute("SELECT * FROM interference ORDER BY ignored, band, rf_hz")]
    hidden = db.execute("SELECT COUNT(*) FROM peak WHERE COALESCE(interference,0)=1").fetchone()[0]
    db.close()
    return {"lines": rows, "hidden_hits": hidden}


def interference_set(data):
    """Störlinie als „keine Störung“ markieren (ignored=1, Treffer wieder zeigen) oder zurücknehmen."""
    iid, ignored = int(data["id"]), 1 if data.get("ignored") else 0
    db = db_connect()
    ST.ensure_tables(db)
    row = db.execute("SELECT band, rf_hz FROM interference WHERE id=?", (iid,)).fetchone()
    if not row:
        db.close()
        raise ValueError("unbekannte Störlinie")
    db.execute("UPDATE interference SET ignored=? WHERE id=?", (ignored, iid))
    db.execute("""UPDATE peak SET interference=? WHERE id IN (SELECT p.id FROM peak p JOIN scan s ON s.id=p.scan_id
                  WHERE s.band=? AND ABS(p.rf_hz-?)<=?)""", (0 if ignored else 1, row[0], row[1], ST.INT_TOL_HZ))
    db.commit()
    db.close()
    APPLOG.log("INFO", "webapp", "interference_changed", band=row[0], rf_mhz=round(row[1] / 1e6, 4), ignored=bool(ignored))
    return {"ok": True}


def fm_stations(days=0):
    db = db_connect()
    ST.ensure_tables(db)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds") if days else ""
    rows = [dict(r) for r in db.execute("SELECT * FROM fm_station WHERE last >= ? ORDER BY freq_khz", (since,))]
    db.close()
    return {"stations": rows}


def stations_adif(days=30, q="", band=""):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds") if days else ""
    db = db_connect()
    ST.ensure_tables(db)
    where, args = ["time >= ?"], [since]
    if q:
        where.append("call LIKE ?"); args.append(q.upper().replace("*", "%") + ("%" if "*" not in q else ""))
    if band:
        where.append("band = ?"); args.append(band)
    rows = [dict(r) for r in db.execute(f"SELECT * FROM heard WHERE {' AND '.join(where)} ORDER BY time", args)]
    db.close()
    st = load_settings()
    return ST.adif(rows, st.get("my_call", ""), st.get("my_locator", ""))


_live_tmc_seen = set()


def watch_bands():
    """Bänder mit FT8/FT4-Frequenzen im Bandplan – Auswahl für die Regel „Band geht auf“."""
    try:
        return [str(b["name"]) for b in scanner_config().get("ranges", [])
                if any(sg.get("mode") in ("ft8", "ft4") and sg.get("frequencies_hz") for sg in b.get("segments", []))
                and not b.get("satellite")]
    except Exception:
        return []


def band_open_check(db, st):
    """Bandöffnung (1.8.210, bin/bandopen.py): neue FT8/FT4-Stationen aus Scan und Live gegen die Regeln „Band geht
    auf“ prüfen – einmal je Öffnung ins Protokoll und, wenn bei der Regel erlaubt, per Mail/Push."""
    try:
        import bandopen as BO
        en = st.get("ui_lang") == "en"
        for rule, band, detail, info in BO.WATCH.check(db, st.get("watchlist"), st.get("my_locator", ""), en):
            label = f"{rule['label']} · {band}" if rule.get("label") else (f"Band opening: {band}" if en else f"Band geht auf: {band}")
            APPLOG.log("INFO", "watch", "watch_hit", rule=label, detail=detail, source="band", band=band,
                       calls=info["calls"], farthest_km=info.get("farthest_km"), mode=info.get("modes"))
            if rule.get("mail", True):
                NOTIFY.notify_watch(f"{rule['id']}_{band}", label, detail, 0, source="band")
    except Exception as e:
        APPLOG.log("WARN", "watch", "band_open_failed", error=f"{type(e).__name__}: {e}")


def live_traffic_check(st):
    """Verkehrsregeln der Beobachtungsliste auch gegen die TMC-Meldungen des Live-Empfangs prüfen."""
    rules = [r for r in st.get("watchlist") or [] if r.get("type") == "traffic" and r.get("enabled", True)]
    if not rules or not (_live and _live.running and _live.rds):
        return
    for m in ((_live.rds or {}).get("tmc") or {}).get("messages", []):
        for rule in rules:
            key = (rule["id"], m.get("location"), m.get("event"), m.get("direction"))
            if key in _live_tmc_seen or not ST.traffic_match(rule["value"], m):
                continue
            _live_tmc_seen.add(key)
            label = rule.get("label") or f"Verkehr {rule['value']}"
            APPLOG.log("INFO", "watch", "watch_hit", rule=label, detail=m.get("text"), source="live")
            if rule.get("mail", True):
                NOTIFY.notify_watch(rule["id"], label, m.get("text") or "", int(rule.get("quiet_min", 30)))


_live_alert_seen = {}                      # (Regel, Rufzeichen) -> Zeit der letzten Meldung aus Live


def live_call_alert(calls, band, t):
    """Rufzeichen-Alarm aus Live (Rückruf von live_decode, 1.8.30): neu gehörte Rufzeichen sofort gegen die
    Beobachtungsliste prüfen und melden – nicht erst nach dem nächsten Scan. Ein Rufzeichen, das jeden Takt ruft,
    steht je Regel höchstens einmal in quiet_min im Protokoll; die Meldung selbst begrenzt notify wie bisher.
    Läuft in eigenem Faden, damit der Dekoder nie auf Netz oder Datenbank wartet."""
    def run():
        try:
            st = load_settings()
            hits = ST.live_call_rules(calls, band, st.get("watchlist"), st.get("my_locator", ""), t)
            if not hits:
                return
            ts = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
            db = db_connect()
            try:
                for rule, detail in hits:
                    quiet = int(rule.get("quiet_min", 30))
                    key = (rule["id"], detail.split(" · ", 1)[0])
                    if time.time() - _live_alert_seen.get(key, 0) < quiet * 60:
                        continue
                    _live_alert_seen[key] = time.time()
                    label = rule.get("label") or f"{rule['type']} {rule['value']}"
                    db.execute("INSERT OR IGNORE INTO watch_hit (peak_id, rule_id, label, time, detail) VALUES (?,?,?,?,?)",
                               (-int(t), rule["id"], label, ts, detail))
                    db.commit()
                    APPLOG.log("INFO", "watch", "watch_hit", rule=label, detail=detail, source="live")
                    if rule.get("mail", True):
                        NOTIFY.notify_watch(rule["id"], label, detail, quiet, source="live")
            finally:
                db.close()
        except Exception as e:
            APPLOG.log("WARN", "watch", "live_alert_failed", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=run, daemon=True).start()


def watch_and_stations_cycle():
    """Neue Treffer: Rufzeichen eintragen, Beobachtungsliste prüfen, melden."""
    if scan_running():                     # erst nach dem Scan: APRS/RDS/FT8 werden am Ende dekodiert
        return
    db = db_connect()
    try:
        st = load_settings()
        while True:
            new = ST.ingest(db)
            if not new:
                break
            skip = ST.watch_skip_until(db)                  # nachträglich ausgewertete alte Treffer: kein Alarm
            new = [p for p in new if p["id"] > skip]
            for rule, p, detail in ST.check_rules(new, st.get("watchlist"), st.get("my_locator", "")):
                label = rule.get("label") or f"{rule['type']} {rule['value']}"
                cur = db.execute("INSERT OR IGNORE INTO watch_hit (peak_id, rule_id, label, time, detail) VALUES (?,?,?,?,?)",
                                 (p["id"], rule["id"], label, p["time"], detail))
                db.commit()
                if cur.rowcount:
                    APPLOG.log("INFO", "watch", "watch_hit", rule=label, detail=detail, peak_id=p["id"])
                    if rule.get("mail", True):
                        NOTIFY.notify_watch(rule["id"], label, detail, int(rule.get("quiet_min", 30)), image=p.get("image"))
        band_open_check(db, st)
        live_traffic_check(st)
        if st.get("pskreporter") and st.get("my_call") and st.get("my_locator"):
            try:
                import pskreporter as PSK
                ant = (scanner_config().get("antennas") or {}).get("pmsdr", "")
                import station as STN
                if STN.custom(st):                        # zwei Stationen mit einem Rufzeichen unterscheidbar
                    ant = f"{STN.name(st)} · {ant}" if ant else STN.name(st)
                PSK.report(db, st["my_call"], st["my_locator"], ant,
                           log=lambda level, event, **d: APPLOG.log(level, "pskreporter", event, **d))
            except Exception as e:
                APPLOG.log("WARN", "pskreporter", "pskreporter_failed", error=f"{type(e).__name__}: {e}")
    finally:
        db.close()


def stats():
    db = db_connect()
    total = db.execute("SELECT COUNT(*) FROM peak").fetchone()[0]
    prot = db.execute("SELECT COUNT(*) FROM peak WHERE COALESCE(protected,0)=1").fetchone()[0]
    last = None
    per_band = db.execute("""SELECT s.band, COUNT(*) AS n FROM peak p JOIN scan s ON s.id=p.scan_id
                             GROUP BY s.band""").fetchall()
    per_mode = db.execute("""SELECT COALESCE(p.mode,'unknown') AS m, COUNT(*) AS n FROM peak p
                             GROUP BY m""").fetchall()
    db.close()
    new_from, new_to, last = last_run_window()
    new_count = 0
    if new_from:
        db = db_connect()
        new_count = db.execute("""SELECT COUNT(*) FROM peak p JOIN scan s ON s.id=p.scan_id
                                  WHERE s.time >= ? AND s.time < ? AND s.band != 'Satelliten'
                                    AND COALESCE(p.interference, 0) = 0""",   # wie die Liste: ohne gelernte Störlinien
                               (new_from, new_to)).fetchone()[0]
        db.close()
    return {
        "hits_total": total, "hits_protected": prot, "hits_new": new_count,
        "last_run": last,
        "per_band": {r["band"]: r["n"] for r in per_band},
        "per_mode": {r["m"]: r["n"] for r in per_mode},
        "disk_free_mb": int(__import__("shutil").disk_usage(str(BASE)).free / 1e6),
    }


def log_delete(db, action, peak_id, band, rf_hz, recording_path, note=""):
    db.execute("""INSERT INTO deletion_log (deleted_at, action, peak_id, band, rf_hz, recording_path, note)
                  VALUES (?,?,?,?,?,?,?)""", (now_iso(), action, peak_id, band, rf_hz, recording_path, note))


def delete_hit(peak_id, action="manual"):
    db = db_connect()
    row = db.execute("""SELECT p.id, p.rf_hz, p.recording_path, COALESCE(p.protected,0) AS protected, s.band
                        FROM peak p JOIN scan s ON s.id=p.scan_id WHERE p.id=?""", (peak_id,)).fetchone()
    if row is None:
        db.close()
        raise ValueError("Treffer nicht gefunden")
    log_delete(db, action, row["id"], row["band"], row["rf_hz"], row["recording_path"],
               "geschützter Treffer manuell gelöscht" if row["protected"] else "")
    db.execute("DELETE FROM peak WHERE id=?", (peak_id,))
    __import__("donemark").clamp(db)                   # Nummern werden neu vergeben: Auswerter-Marken senken (1.8.143)
    db.commit()
    db.close()
    for f in related_files(row["recording_path"]):
        try:
            Path(f).unlink()
        except FileNotFoundError:
            pass


_sstv_col = [False]


def _ensure_sstv_call(db):
    """Spalte sstv_call (1.8.80) auch in Datenbanken, die ohne ensure_schema entstanden sind (Scanner, Tests)."""
    if _sstv_col[0]:
        return
    try:
        db.execute("ALTER TABLE peak ADD COLUMN sstv_call TEXT")
        db.commit()
    except sqlite3.OperationalError:
        pass
    _sstv_col[0] = True


def keep_sstv(settings=None):
    """„SSTV-Bilder beim Aufräumen behalten“ (1.8.80, Vorgabe an): selten, klein, oft für Diplome gebraucht."""
    st = settings if settings is not None else load_settings()
    return st.get("cleanup_keep_sstv", True) is not False


def _kept(row, keep):
    return bool(row["protected"]) or (keep and row["mode"] == "sstv")


def delete_candidates(days):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    keep = keep_sstv()
    db = db_connect()
    rows = db.execute("""SELECT p.id, COALESCE(p.protected,0) AS protected, p.mode, s.time
                         FROM peak p JOIN scan s ON s.id=p.scan_id WHERE s.time < ?""", (cutoff,)).fetchall()
    db.close()
    return [r["id"] for r in rows if not _kept(r, keep)], [r["id"] for r in rows if _kept(r, keep)]


def bulk_delete(days):
    ids, kept = delete_candidates(days)
    for pid in ids:
        delete_hit(pid, action=f"older_than_{days}d")
    return len(ids), len(kept)


CLEANUP = {"running": False, "done": 0, "total": 0, "deleted": None, "kept": 0, "days": None, "error": None,
           "started": None, "finished": None}
_cleanup_lock = threading.Lock()


def cleanup_start(days):
    """Ungeschützte Treffer löschen – im Hintergrund, mit Fortschritt für die Karte (1.8.40; vorher eine lange
    Anfrage, bei tausenden Treffern minutenlang ohne Rückmeldung). days > 0: älter als days Tage, 0: alle."""
    days = int(days)
    if days < 0 or days > 3650:
        raise ValueError("Tage zwischen 0 (alle) und 3650")
    with _cleanup_lock:
        if CLEANUP["running"]:
            raise ValueError("Es wird schon aufgeräumt")
        if days:
            ids, kept = delete_candidates(days)
        else:
            keep = keep_sstv()
            db = db_connect()
            rows = db.execute("SELECT id, COALESCE(protected,0) AS protected, mode FROM peak").fetchall()
            db.close()
            ids = [r["id"] for r in rows if not _kept(r, keep)]
            kept = [r["id"] for r in rows if _kept(r, keep)]
        CLEANUP.update(running=True, done=0, total=len(ids), deleted=None, kept=len(kept), days=days, error=None,
                       started=time.time(), finished=None)
    action = f"older_than_{days}d" if days else "all_unprotected"

    def run():
        n = 0
        try:
            for pid in ids:
                try:
                    delete_hit(pid, action=action)
                    n += 1
                except ValueError:                      # inzwischen weg (z. B. von Hand gelöscht)
                    pass
                CLEANUP["done"] += 1
        except Exception as e:
            CLEANUP["error"] = f"{type(e).__name__}: {e}"
            APPLOG.log("WARN", "webapp", "cleanup_failed", error=CLEANUP["error"], deleted=n)
        finally:
            CLEANUP.update(running=False, deleted=n, finished=time.time())
            APPLOG.log("INFO", "webapp", "cleanup_done", days=days or "alle", deleted=n, protected=len(kept))
    threading.Thread(target=run, daemon=True).start()
    return dict(CLEANUP)


def delete_all_unprotected():
    keep = keep_sstv()
    db = db_connect()
    ids = [r["id"] for r in db.execute("SELECT id, COALESCE(protected,0) AS protected, mode FROM peak").fetchall()
           if not _kept(r, keep)]
    db.close()
    for pid in ids:
        delete_hit(pid, action="all_unprotected")
    return len(ids)


CALL_RX = re.compile(r"^(?=.*\d)(?=.*[A-Z])[A-Z0-9]{1,4}(?:/[A-Z0-9]{1,8}){0,2}$|^(?=.*\d)[A-Z0-9]{3,8}(?:/[A-Z0-9]{1,4})?$")


def set_sstv_call(peak_id, call):
    """Rufzeichen auf dem SSTV-Bild eintragen (leer = entfernen). Mit Rufzeichen ist der Treffer geschützt – was ins
    Hörer-Log soll, darf das Aufräumen nicht wegnehmen."""
    call = str(call or "").strip().upper().replace(" ", "")
    if call and (len(call) > 15 or not CALL_RX.match(call)):
        raise ValueError(f"Rufzeichen unklar: {call}")
    db = db_connect()
    _ensure_sstv_call(db)
    try:
        r = db.execute("SELECT mode, recording_path FROM peak WHERE id=?", (int(peak_id),)).fetchone()
        if not r:
            raise ValueError("Treffer nicht gefunden")
        if r["mode"] != "sstv":
            raise ValueError("Nur bei SSTV-Bildern")
        if call:
            db.execute("UPDATE peak SET sstv_call=?, protected=1 WHERE id=?", (call, int(peak_id)))
        else:
            db.execute("UPDATE peak SET sstv_call=NULL WHERE id=?", (int(peak_id),))
        db.commit()
    finally:
        db.close()
    APPLOG.log("INFO", "webapp", "sstv_call_set", peak_id=int(peak_id), call=call or None)
    if r["recording_path"]:                              # schon auf der Webseite: dort nachtragen (1.8.252)
        _sstv_call_to_site(REPORTS / f"{Path(r['recording_path']).stem}_sstv.png", call)
    return call


def _sstv_call_to_site(png, call):
    try:
        import publish as PUB
        if PUB.call_changed(png, call):
            APPLOG.log("INFO", "publish", "sstv_call_queued", key=PUB.key_for(png), call=call or None)
    except Exception as e:                               # Webseite ist Zugabe – das Rufzeichen steht trotzdem im Hörer-Log
        APPLOG.log("WARN", "publish", "sstv_call_queue_failed", error=f"{type(e).__name__}: {e}")


def sstv_call_suggest(peak_id, at=None, band=None, first=()):
    """Vorschläge fürs Rufzeichen: früher eingetragene SSTV-Rufzeichen und Stationen, die um diese Zeit auf dem
    Band gehört wurden (±3 h) – antippen statt tippen. Ohne Treffer (Live-Bild, 1.8.251): at (Unix-Zeit) und band;
    first: zuerst (z. B. das Rufzeichen aus der FSK-ID)."""
    db = db_connect()
    _ensure_sstv_call(db)
    try:
        if peak_id:
            r = db.execute("SELECT s.time, s.band FROM peak p JOIN scan s ON s.id=p.scan_id WHERE p.id=?", (int(peak_id),)).fetchone()
            if not r:
                return []
        else:
            r = {"time": datetime.fromtimestamp(float(at or time.time()), timezone.utc).isoformat(timespec="seconds"), "band": band or ""}
        import liveimages as LIM
        lc = {}
        for c in LIM.calls().values():
            lc[c] = lc.get(c, 0) + 1
        for c, n in db.execute("""SELECT sstv_call, COUNT(*) n FROM peak WHERE sstv_call IS NOT NULL
                                   GROUP BY sstv_call ORDER BY n DESC LIMIT 50"""):
            lc[c] = lc.get(c, 0) + n                     # Treffer und Live-Bilder zusammen gezählt
        prev = list(first) + sorted(lc, key=lambda c: (-lc[c], c))[:15]
        heard = []
        try:
            t = datetime.fromisoformat(r["time"].replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            a, b = (t - timedelta(hours=3)).isoformat(timespec="seconds"), (t + timedelta(hours=3)).isoformat(timespec="seconds")
            ST.ensure_tables(db)
            heard = [x[0] for x in db.execute("""SELECT call FROM heard WHERE band=? AND time BETWEEN ? AND ?
                                                 GROUP BY call ORDER BY MAX(time) DESC LIMIT 20""", (r["band"], a, b))]
        except Exception:
            pass
        out = []
        for c in prev + heard:
            if c and c not in out:
                out.append(c)
        return out[:25]
    finally:
        db.close()


def sstv_adif(start, end, freqs=None, sat=""):
    """Hörer-Log (ADIF) der SSTV-Bilder mit Rufzeichen in einem Zeitraum – z. B. für die Urkunde eines Marathons.
    freqs (MHz): nur Bilder auf diesen Frequenzen (±5 kHz); sat: nur Satelliten-Bilder."""
    import sstvgallery as SG
    db = db_connect()
    _ensure_sstv_call(db)
    try:                                                  # seit 1.8.251 auch die Live-Bilder mit Rufzeichen
        rows = SG.log_rows(db, float(start), float(end), [float(f) * 1e6 for f in (freqs or []) if str(f).strip()], bool(sat))
    finally:
        db.close()
    out = [{"call": r["call"], "time": datetime.fromtimestamp(r["t"], timezone.utc).isoformat(timespec="seconds").replace("+00:00", ""),
            "freq_hz": r["freq_hz"], "mode": "SSTV", "grid": "", "snr": r["snr"], "comment": r["comment"]} for r in rows]
    st = load_settings()
    return ST.adif(out, st.get("my_call", ""), st.get("my_locator", "")), len(out)


def sstv_gallery(qs):
    """Seite der SSTV-Bilder (Empfang → SSTV) mit dem Zustand auf der Webseite."""
    import sstvgallery as SG
    src = qs.get("src", "all") if qs.get("src", "all") in SG.SOURCES else "all"
    try:
        days = max(0, min(int(qs.get("days", 0) or 0), 3650))
    except ValueError:
        days = 0
    db = db_connect()
    _ensure_sstv_call(db)
    try:
        d = SG.items(db, src, days, qs.get("keep") == "1", int(qs.get("offset", 0) or 0), int(qs.get("limit", 24) or 24))
    finally:
        db.close()
    try:
        import publish as PUB
        pst, d["publish"] = PUB.states(), bool(PUB.cfg().get("url"))
        for e in d["items"]:
            e["pub"] = pst.get(PUB.key_for(REPORTS / e["file"]))
    except Exception:
        d["publish"] = False
    d["trx"] = bool(((read_json(SETTINGS, {}) or {}).get("trx") or {}).get("enabled"))
    return d


def sstv_suggest(key):
    """Rufzeichen-Vorschläge für ein SSTV-Bild (Treffer oder Live)."""
    key = str(key or "")
    if key.startswith("p") and key[1:].isdigit():
        return sstv_call_suggest(int(key[1:]))
    if key.startswith("l"):
        import liveimages as LIM
        import live_decode as LDK
        name = key[1:]
        LIM.checked(name)
        x = next((y for y in LIM.listing(limit=5000) if y["name"] == name), {})
        f = float(x.get("freq_hz") or 0)
        b = LDK.band_of(f) if f else ""
        return sstv_call_suggest(0, at=x.get("t"), band=b if b != "Live" else "", first=[x["fsk_call"]] if x.get("fsk_call") else [])
    raise ValueError("Bild nicht gefunden")


def sstv_image_action(key, act, call=""):
    """Eine Aktion an einem SSTV-Bild aus der Liste unter Empfang → SSTV: keep/unkeep (★), call (Hörer-Log), publish."""
    import liveimages as LIM
    live = key.startswith("l")
    pid = int(key[1:]) if key.startswith("p") and key[1:].isdigit() else None
    if not live and pid is None:
        raise ValueError("Bild nicht gefunden")
    if act in ("keep", "unkeep"):
        if live:
            LIM.set_keep(key[1:], act == "keep")
        else:
            set_protected(pid, act == "keep")
        APPLOG.log("INFO", "webapp", "sstv_image_" + act, image=key[1:] if live else None, peak_id=pid)
        return {"ok": True}
    if act == "call":
        if not live:
            return {"ok": True, "call": set_sstv_call(pid, call)}
        c = str(call or "").strip().upper().replace(" ", "")
        if c and (len(c) > 15 or not CALL_RX.match(c)):
            raise ValueError(f"Rufzeichen unklar: {c}")
        LIM.set_call(key[1:], c)
        APPLOG.log("INFO", "webapp", "sstv_call_set", image=key[1:], call=c or None)
        _sstv_call_to_site(LIM.REPORTS / key[1:], c)
        return {"ok": True, "call": c}
    if act == "publish":
        if live:
            return {"ok": True, "pub": LIM.publish(key[1:])}
        raise ValueError("Treffer: /api/publish/hit")
    raise ValueError("Aktion: keep, unkeep, call oder publish")


def set_protected(peak_id, value):
    db = db_connect()
    db.execute("UPDATE peak SET protected=? WHERE id=?", (1 if value else 0, peak_id))
    db.commit()
    db.close()


def set_note(peak_id, note):
    db = db_connect()
    db.execute("UPDATE peak SET note=? WHERE id=?", (str(note)[:500], peak_id))
    db.commit()
    db.close()


def deletion_log(limit=100):
    db = db_connect()
    rows = db.execute("SELECT * FROM deletion_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    db.close()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ Demodulation auf Anfrage

def _lowpass_decimate(x, rate, cutoff, target):
    from math import gcd
    g = gcd(int(target), int(rate))
    if np.iscomplexobj(x):
        # I/Q in voller Länge: nur das Polyphasenfilter von resample_poly (eigener Tiefpass bei der neuen
        # Nyquistfrequenz). sosfiltfilt vorab rechnete alles in complex128 – bei 3 min Aufnahme einige
        # 100 MB im Webserver; die folgenden Kanalfilter grenzen ohnehin enger ein.
        return resample_poly(x, int(target) // g, int(rate) // g), target
    sos = butter(6, cutoff, btype="low", fs=rate, output="sos")
    x = sosfiltfilt(sos, x)
    return resample_poly(x, int(target) // g, int(rate) // g), target


def _trim_memory():
    """Großen freigegebenen Speicher ans System zurückgeben (glibc behält ihn sonst im Prozess:
    der Webserver stand nach dem Anhören einiger Treffer bei ~300 MB, der Pi lagerte aus)."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def demodulate(bb, rate, mode, side="USB"):
    """Basisband (Signal bei 0 Hz) -> Audio. Modi: ssb, am, nfm, wfm."""
    from scipy.signal import lfilter
    if mode == "am":
        if rate > 24000:
            bb, rate = _lowpass_decimate(bb, rate, 4500, 24000)
        env = np.abs(bb)
        env = env - np.mean(env)
        sos = butter(4, [250, 4500], btype="bandpass", fs=rate, output="sos")
        audio = sosfiltfilt(sos, env)
        return resample_poly(audio, 1, 2), rate // 2
    if mode == "nfm":
        if rate > 48000:
            bb, rate = _lowpass_decimate(bb, rate, 12000, 48000)
        # Kanalfilter ±6,5 kHz vor dem Diskriminator – sonst geht die Stimme im Rauschen
        # der übrigen 48 kHz Bandbreite unter
        ch = butter(6, 6500, btype="low", fs=rate, output="sos")
        bb = sosfiltfilt(ch, bb.real) + 1j * sosfiltfilt(ch, bb.imag)
        d = np.angle(bb[1:] * np.conj(bb[:-1]))
        a = np.exp(-1.0 / (rate * 530e-6))          # Deemphasis (NFM, ~300 Hz Eckfrequenz)
        d = lfilter([1 - a], [1, -a], d)
        sos = butter(4, [250, 3400], btype="bandpass", fs=rate, output="sos")
        audio = sosfiltfilt(sos, d)
        g = __import__("math").gcd(12000, int(rate))
        return resample_poly(audio, 12000 // g, int(rate) // g), 12000
    if mode == "wfm":
        if rate > 240000:
            bb, rate = _lowpass_decimate(bb, rate, 100000, 240000)
        d = np.angle(bb[1:] * np.conj(bb[:-1]))
        a = np.exp(-1.0 / (rate * 50e-6))          # Deemphasis 50 us
        y = lfilter([1 - a], [1, -a], d)
        audio, out = _lowpass_decimate(y, rate, 15000, 48000)
        return audio, out
    # SSB: erst auf 12 kHz herunter (±6 kHz reichen für 200–3000 Hz), dann die FFT – vorher lief sie über
    # die ganze Aufnahme in voller Abtastrate
    if rate > 12000:
        g = __import__("math").gcd(12000, int(rate))
        bb, rate = resample_poly(bb, 12000 // g, int(rate) // g), 12000
    Z = np.fft.fft(bb)
    f = np.fft.fftfreq(len(bb), 1.0 / rate)
    mask = ((f >= 200) & (f <= 3000)) if side == "USB" else ((f <= -200) & (f >= -3000))
    audio = np.real(np.fft.ifft(Z * mask)) * 2.0
    sos = butter(6, [200, 3000], btype="bandpass", fs=rate, output="sos")
    audio = sosfiltfilt(sos, audio)
    g = __import__("math").gcd(12000, int(rate))
    return resample_poly(audio, 12000 // g, int(rate) // g), 12000


_demod_cache = OrderedDict()
_demod_lock = threading.Lock()


def demod_on_demand(peak_id, side, offset_hz, mode="ssb", nr=0):
    """SSB-Demodulation aus der gespeicherten I/Q-Aufnahme mit frei wählbarem
    Trägerversatz – damit lässt sich der Treffer im Browser 'feinabstimmen'."""
    cfg = scanner_config()
    db = db_connect()
    row = db.execute("SELECT p.rf_hz, p.recording_path, COALESCE(p.rec_center_hz, s.center_hz) AS center_hz FROM peak p JOIN scan s ON s.id=p.scan_id WHERE p.id=?",
                     (peak_id,)).fetchone()
    db.close()
    if not row or not row["recording_path"] or not Path(row["recording_path"]).exists():
        raise ValueError("Keine I/Q-Aufnahme vorhanden")
    # Schlüssel über die Aufnahme, nicht die Treffer-ID: IDs werden nach dem Löschen neu vergeben
    key = (row["recording_path"], side, int(offset_hz), mode, int(nr))
    with _demod_lock:
        if key in _demod_cache:
            _demod_cache.move_to_end(key)
            return _demod_cache[key]
    rate, samples = read_iq_wav(row["recording_path"], max_seconds=180)    # höchstens 3 min anhören
    # Aufnahmen vom RTL-SDR sind bereits konjugationsfrei; die Konjugation gilt nur fuer PMSDR-Aufnahmen
    conj = cfg.get("iq_conjugate", False) and float(row["center_hz"]) < 30e6
    ppm = float(cfg.get("frequency_correction_ppm", 0.0)) if float(row["center_hz"]) < 30e6 else 0.0
    cc = float(row["center_hz"]) * (1.0 + ppm * 1e-6)
    offset = float(row["rf_hz"]) + float(offset_hz) - cc
    # Mischen stückweise in complex64 (vorher: Zeitachse int64 + exp() in complex128 über die ganze
    # Aufnahme – bei 3 min mit 96 kHz rund 400 MB Spitze im Webserver)
    mi, mq = float(samples[:, 0].mean()), float(samples[:, 1].mean())
    bb = np.empty(len(samples), dtype=np.complex64)
    w = -2.0 * np.pi * offset / rate
    for s0 in range(0, len(samples), 1 << 19):
        blk = samples[s0:s0 + (1 << 19)]
        z = (blk[:, 0] - mi) + (-1j if conj else 1j) * (blk[:, 1] - mq)
        n = np.arange(s0, s0 + len(blk), dtype=np.float64)
        bb[s0:s0 + len(blk)] = z * np.exp(1j * np.mod(w * n, 2 * np.pi)).astype(np.complex64)
    del samples
    try:
        audio, out_rate = demodulate(bb, rate, mode, side)
    finally:
        del bb
    if nr and mode != "wfm":
        import denoise
        audio = denoise.denoise(audio, out_rate, int(nr))
    # Lautstärke nach dem 99,5-%-Pegel statt nach der lautesten Spitze: ein einzelner
    # Knacks (Filter-Einschwingen, Tastklick) machte bisher die ganze Aufnahme leise
    if len(audio):
        edge = min(len(audio) // 20, int(out_rate * 0.05))
        if edge > 0:
            audio[:edge] *= np.linspace(0, 1, edge); audio[-edge:] *= np.linspace(1, 0, edge)
        ref = float(np.percentile(np.abs(audio), 99.5))
        if ref > 0:
            audio = np.clip(audio / ref * 0.7, -0.98, 0.98)
    pcm = (audio * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(out_rate))
        w.writeframes(pcm)
    data = buf.getvalue()
    del audio, pcm
    with _demod_lock:
        _demod_cache[key] = data
        while len(_demod_cache) > 12 or sum(len(v) for v in _demod_cache.values()) > 40e6:
            _demod_cache.popitem(last=False)
    _trim_memory()
    return data


# ------------------------------------------------------------------ Spektrumbild auf Anfrage

def read_iq_wav(path, max_seconds=None):
    """I/Q-WAV (Stereo, 16 bit) als float32 einlesen, höchstens max_seconds Sekunden. Vorher wurde
    alles in float64 geladen: lange Aufnahmen (QSO bis 120 s, Satelliten) brauchten dann im Webserver
    einige 100 MB – der Pi lagerte aus, und Überflüge kamen nicht mehr zum Zug."""
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        n = w.getnframes() if not max_seconds else min(w.getnframes(), int(max_seconds * rate))
        frames = w.readframes(n)
    sm = np.frombuffer(frames, dtype="<i2")
    sm = sm[: len(sm) // 2 * 2].reshape(-1, 2).astype(np.float32) / np.float32(32768.0)
    return rate, sm


def spectrum_png(peak_id, lang="de"):
    """Spektrum um den Treffer aus der I/Q-Aufnahme, als PNG; wird in reports/ abgelegt."""
    db = db_connect()
    row = db.execute("""SELECT p.rf_hz, p.recording_path, p.carrier_delta_hz, p.mode, p.sideband,
                               COALESCE(p.rec_center_hz, s.center_hz) AS center_hz, s.band
                        FROM peak p JOIN scan s ON s.id=p.scan_id WHERE p.id=?""", (peak_id,)).fetchone()
    db.close()
    if not row or not row["recording_path"] or not Path(row["recording_path"]).exists():
        raise ValueError("Keine I/Q-Aufnahme vorhanden")
    en = lang == "en"
    # Zwischenspeicher im RAM-Ordner (1.8.142): das Bild entsteht nur, wenn man es ansieht, und belastet die Karte nicht
    sd = RD.ensure() / "spec"
    sd.mkdir(mode=0o700, exist_ok=True)
    out = sd / f"{Path(row['recording_path']).stem}_spectrum3{'_en' if en else ''}.png"
    if out.exists() and out.with_suffix(".json").exists():
        return out
    try:                                                 # höchstens 300 Bilder behalten (älteste zuerst weg)
        old = sorted(sd.glob("*.png"), key=lambda f: f.stat().st_mtime)
        for f in old[:max(0, len(old) - 299)]:
            f.unlink(missing_ok=True); f.with_suffix(".json").unlink(missing_ok=True)
    except OSError:
        pass
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.signal import welch
    cfg = scanner_config()
    rate, sm = read_iq_wav(row["recording_path"], max_seconds=20)    # 20 s reichen fürs Spektrum
    i, q = sm[:, 0] - sm[:, 0].mean(), sm[:, 1] - sm[:, 1].mean()
    hf = float(row["center_hz"]) < 30e6
    z = (i - 1j * q) if (cfg.get("iq_conjugate", False) and hf) else (i + 1j * q)
    ppm = float(cfg.get("frequency_correction_ppm", 0.0)) if hf else 0.0
    cc = float(row["center_hz"]) * (1.0 + ppm * 1e-6)
    f, P = welch(z, fs=rate, nperseg=4096, return_onesided=False)
    f = np.fft.fftshift(f); P = np.fft.fftshift(P)
    pdb = 10 * np.log10(P + 1e-20)
    pdb -= np.median(pdb)
    mhz = (cc + f) / 1e6
    rf = float(row["rf_hz"]) / 1e6
    fig, ax = plt.subplots(figsize=(8, 3.4), dpi=130)
    fig.patch.set_facecolor("#182230"); ax.set_facecolor("#0f1620")
    ax.plot(mhz, pdb, color="#38bdf8", linewidth=.6)
    half = 0.006 if rate <= 50000 else rate / 2e6 * 0.9
    lo, hi = rf - half, rf + half
    ax.set_xlim(max(mhz.min(), lo), min(mhz.max(), hi))
    m = (mhz >= lo) & (mhz <= hi)
    ax.set_ylim(min(-10, pdb[m].min() - 3) if m.any() else -10, (pdb[m].max() + 5) if m.any() else 40)
    ax.axvline(rf, color="#f5b942", linestyle="--", linewidth=1, label="hit" if en else "Treffer")
    sb = (row["sideband"] or "").upper()
    if row["mode"] in ("voice", "sstv") and sb in ("USB", "LSB"):
        d = (row["carrier_delta_hz"] or 0.0) / 1e6
        a, b = (rf + d - 0.003, rf + d) if sb == "LSB" else (rf + d, rf + d + 0.003)
        ax.axvspan(a, b, color="#2dd4bf", alpha=.15, label=f"{'voice window' if en else 'Sprachfenster'} {sb}")
    ax.ticklabel_format(useOffset=False, style="plain", axis="x")
    ax.set_xlabel("MHz", color="#9aaabc"); ax.set_ylabel("SNR (dB)", color="#9aaabc")      # 0 dB = Rauschboden (Median)
    ax.tick_params(colors="#9aaabc", labelsize=8)
    for sp in ax.spines.values():
        sp.set_color("#2c3a4d")
    ax.grid(True, color="#2c3a4d", linewidth=.5)
    ml = MODE_LABELS.get(row['mode'] or '', row['mode'] or '?')
    if en:
        ml = {"Sprache": "voice", "Bake": "beacon", "Satellit": "satellite", "Daten": "data", "Dauerträger": "carrier",
              "Störung/Breitband": "noise", "UKW-Rundfunk": "FM broadcast", "Relais": "repeater", "Digitalfunk": "digital voice",
              "Unbekannt": "unknown"}.get(ml, ml)
    ax.set_title(f"{row['band']}  {rf:.6f} MHz  ({ml})", color="#e7edf4", fontsize=10)
    ax.legend(loc="upper right", fontsize=7, facecolor="#1f2b3b", edgecolor="#2c3a4d", labelcolor="#e7edf4")
    fig.tight_layout()
    REPORTS.mkdir(exist_ok=True)
    fig.savefig(out, facecolor=fig.get_facecolor())
    # Lage der Achsen im Bild (Anteile) und Frequenzbereich – damit das Dashboard den Abstimmstrich
    # an die richtige Stelle über das Bild legen kann
    pos = ax.get_position()
    x0, x1 = ax.get_xlim()
    out.with_suffix(".json").write_text(json.dumps({
        "left": pos.x0, "right": pos.x1, "top": 1 - pos.y1, "bottom": 1 - pos.y0,
        "f_lo_hz": x0 * 1e6, "f_hi_hz": x1 * 1e6, "rf_hz": float(row["rf_hz"])}))
    plt.close(fig)
    _trim_memory()
    return out


def spectrum_meta(peak_id, lang="de"):
    out = spectrum_png(peak_id, lang)
    return json.loads(out.with_suffix(".json").read_text())


# ------------------------------------------------------------------ Live-Empfang

_live = None
_live_dec_kind = ["auto"]
_live_lock = threading.Lock()


def live_presets():
    """Kanallisten fuer den Suchlauf aus dem Bandplan (diskrete Frequenzen oder Raster)."""
    out = []
    plan = bandplan()
    def add(name, band, chans, mode="nfm"):
        legal = next((x.get("legal", "amateur") for x in plan if x["name"] == band), "amateur")
        out.append({"id": f"{band}:{name}", "name": name, "band": band, "mode": mode, "legal": legal,
                    "channels_hz": sorted(set(int(c) for c in chans))})
    for b in plan:
        for sg in b["segments"]:
            if b["device"] != "rtlsdr":
                continue
            if sg.get("frequencies_hz") and sg["mode"] in ("fm", "pocsag", "aprs", "am", "sat"):
                add(sg["label"], b["name"], sg["frequencies_hz"], "am" if sg["mode"] == "am" else "nfm")
            elif sg["mode"] in ("relais", "fm") and sg.get("ranges"):
                chans = []
                for a, z in sg["ranges"]:
                    f = a
                    while f <= z:
                        chans.append(f)
                        f += 12500
                add(sg["label"], b["name"], chans, "nfm")
    return out


# ------------------------------------------------------------------ Live-Favoriten (Einstellungen „live_favorites“)
LIVE_FAV_MAX = 100


def clean_live_favorites(items):
    """Favoriten aus dem Dashboard prüfen: [{name, freq_hz, mode, step_hz, dec}] – Reihenfolge wie übergeben."""
    import live_decode as LDK
    if not isinstance(items, list):
        raise ValueError("Favoriten: Liste erwartet")
    if len(items) > LIVE_FAV_MAX:
        raise ValueError(f"Höchstens {LIVE_FAV_MAX} Favoriten")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise ValueError("Favorit: ungültiger Eintrag")
        f = int(round(float(it.get("freq_hz") or 0)))
        if not 100_000 <= f <= 2_000_000_000:
            raise ValueError("Favorit: Frequenz zwischen 0,1 und 2000 MHz")
        mode = str(it.get("mode") or "")
        if mode not in ("nfm", "wfm", "am", "usb", "lsb"):
            raise ValueError("Favorit: unbekannter Demodulator")
        step = int(it.get("step_hz") or 0)
        dec = str(it.get("dec") or "auto")
        fix = LDK.utility_dial(f, mode, dec)                     # RTTY/NAVTEX/Wetterfax auf der Mitte: richtig stellen (1.8.157)
        if fix:
            f = fix[0]
        out.append({"name": str(it.get("name") or "").strip()[:LDK.NAME_MAX] or LDK.freq_text(f), "freq_hz": f, "mode": mode,
                    "step_hz": step if 0 < step <= 200_000 else 0, "dec": dec if dec in LDK.KINDS else "auto"})
    return out


# ------------------------------------------------------------------ Dauerwache (Live ohne Browser)
# Gespeichert in data/live_state.json („watch“): Frequenz, Betriebsart, Dekoder, Endzeit. Ein Wächter-Thread
#  - startet die Dauerwache nach einem Neustart des Webservers wieder,
#  - räumt den Stick für einen Satellitenüberflug (der Scheduler schreibt data/live_yield.json) und macht
#    danach auf derselben Frequenz weiter,
#  - beendet sie zur eingestellten Uhrzeit.
LIVE_YIELD = BASE / "data" / "live_yield.json"
_thumb_err = set()
_watch = {"paused_until": 0.0, "sat": None, "resume": None, "why": None,
          "fails": 0, "retry_at": 0.0, "fail_logged": 0.0}           # Neustart der Dauerwache nach Fehlschlag (1.8.212)
WATCH_RETRY_S = (10, 20, 40, 80, 160, 300)                              # Wartezeit nach dem 1., 2., … Fehlschlag


def _watch_cfg():
    w = live_state().get("watch") or {}
    return w if w.get("on") else None


def watch_set(on, until=0.0):
    """Dauerwache an/aus für den laufenden Live-Empfang."""
    import notices as NT
    with _live_lock:
        if on:
            if not (_live and _live.running):
                raise ValueError("Erst Live starten, dann die Dauerwache einschalten")
            _live.keep_alive, _live.watch_until = True, float(until or 0)
            w = {"on": True, "freq_hz": int(_live.active_hz or _live.freq_hz), "mode": _live.mode, "device": _live.device,
                 "until": float(until or 0), "kind": _live_dec_kind[0], "gain": getattr(_live, "gain", None),
                 "since": time.time()}
        else:
            if _live:
                _live.keep_alive = False
            w = {"on": False}
    live_state()["watch"] = w
    _live_state["dirty"] = True
    _live_state_write()                                      # sofort: überlebt einen Neustart des Webservers
    if on:
        _watch_notice(w)
        APPLOG.log("INFO", "live", "watch_on", freq_hz=w["freq_hz"], mode=w["mode"], until=until or None)
    else:
        NT.clear("live_watch", "beendet")
        APPLOG.log("INFO", "live", "watch_off")
    return w


def _watch_notice(w):
    import notices as NT
    if w.get("pool"):                                        # Frequenzpool: eigener Hinweis (1.8.228)
        return _pool_notice()
    until = float(w.get("until") or 0)
    end = f" bis {__import__('timefmt').hm(until)}" if until else ""
    NT.raise_("live_watch", "info", "scan", f"Dauerwache {w['freq_hz'] / 1e6:.4f} MHz {w['mode'].upper()}{end}",
              ("Live läuft über das Funkgerät ohne Browser weiter (nur die Dekoder). Scans und Satellitenüberflüge "
               "laufen nebenher weiter. Umstimmen nimmt die Dauerwache mit." if w.get("device") == "trx" else
               "Live läuft ohne Browser weiter (nur die Dekoder). Scans ruhen solange; Satellitenüberflüge "
               "unterbrechen die Dauerwache kurz, danach geht es auf derselben Frequenz weiter. Umstimmen nimmt die "
               "Dauerwache mit."),
              fix="Beenden: Live → Stopp oder den Haken „Dauerwache“ entfernen.", notify=False)


WATCH_SETTLE_S = 10.0
_watch_follow = {"timer": None, "noticed": None}


def watch_follow(freq_hz=None, mode=None, kind=None, gain=None, keep_gain=False):
    """Die Dauerwache zieht mit (1.8.219): wer bei eingeschalteter Wache umstimmt, die Betriebsart, den Dekoder oder
    die Verstärkung ändert, nimmt sie mit. Vorher blieb sie bei den Werten vom Einschalten – nach einem Überflug,
    einem Update oder einem Neustart des Sticks sprang sie dorthin zurück, und man schaltete sie aus und wieder ein,
    um sie umzuziehen. Nicht bei Suchlauf und Kanalliste. Gespeichert und gemeldet wird erst, wenn 10 s nichts mehr
    geändert wurde (Durchstimmen schickt viele Schritte). Rückgabe: die neue Wache oder None."""
    w = _watch_cfg()
    if not w or not (_live and _live.running) or getattr(_live, "scan", None):
        return None
    new = dict(w)
    if freq_hz:
        new["freq_hz"] = int(float(freq_hz))
    if mode in ("nfm", "wfm", "am", "usb", "lsb"):
        new["mode"] = mode
    if kind:
        new["kind"] = kind
    if keep_gain:
        new["gain"] = gain
    new["device"] = _live.device
    if new == w:
        return w
    live_state()["watch"] = new
    _live_state["dirty"] = True
    t = _watch_follow.get("timer")
    if t:
        t.cancel()

    def settle():
        _watch_follow["timer"] = None
        cur = _watch_cfg()
        if not cur:
            return
        _live_state_write()
        key = (cur.get("freq_hz"), cur.get("mode"), cur.get("kind"))
        if key != _watch_follow.get("noticed"):
            _watch_follow["noticed"] = key
            try:
                _watch_notice(cur)
            except Exception:
                pass
            APPLOG.log("INFO", "live", "watch_moved", freq_hz=cur.get("freq_hz"), mode=cur.get("mode"), kind=cur.get("kind"))
    t = threading.Timer(WATCH_SETTLE_S, settle)
    t.daemon = True
    _watch_follow["timer"] = t
    t.start()
    return new


def watch_keep(st, data):
    """Live von Hand neu gestartet (Favorit, „Hören“, anderes Gerät), während die Dauerwache an ist (1.8.221): die neue
    Sitzung wird die Dauerwache und nimmt sie mit (Frequenz, Betriebsart, Gerät, Verstärkung). Vorher lief die neue
    Sitzung ohne „weiterlaufen“, ihre Antwort meldete „keine Wache“ – das Dashboard nahm den Haken weg und schickte die
    Wache nicht neu, auf dem Pi blieb sie auf der alten Frequenz und kam dort zurück, sobald der Browser zu war („bei
    Favoriten verschwindet die Dauerwache“). Suchlauf und Kanalliste bleiben außen vor."""
    w = _watch_cfg()
    if not w or not isinstance(st, dict):
        return st
    scan = bool(data.get("seek") or data.get("preset"))
    with _live_lock:
        cur = _live if (_live and _live.running) else None
        if cur and not scan:
            cur.keep_alive = True
            cur.watch_until = float(w.get("until") or 0)
    if cur and not scan:
        new = dict(w, freq_hz=int(cur.active_hz or cur.freq_hz), mode=cur.mode, device=cur.device,
                   kind=_live_dec_kind[0], gain=getattr(cur, "gain", None))
        if new != w:
            live_state()["watch"] = new
            _live_state["dirty"] = True
            _live_state_write()                                  # gleich: von Hand gewählt, nicht beim Durchstimmen
            _watch_follow["noticed"] = (new["freq_hz"], new["mode"], new.get("kind"))
            try:
                _watch_notice(new)
            except Exception:
                pass
            APPLOG.log("INFO", "live", "watch_moved", freq_hz=new["freq_hz"], mode=new["mode"], kind=new.get("kind"))
    w = _watch_cfg() or w
    return dict(st, watch={"on": True, "until": float(w.get("until") or 0)})


def _held():
    """Nach Stromausfall angehalten (bin/powerhold.py)? Entscheidet beim ersten Fragen nach dem Systemstart mit."""
    try:
        import powerhold as PH
        PH.decide_at_boot(APPLOG.log)
        return bool(PH.active())
    except Exception:
        return False


def _watch_start(w, log_fail=True):
    """Live mit den gespeicherten Einstellungen der Dauerwache starten (nach Überflug/Neustart). False, wenn
    inzwischen schon ein Live läuft (von Hand gestartet) – das bleibt dann unverändert (1.8.216)."""
    global _live
    if live_start({"freq_hz": w["freq_hz"], "mode": w["mode"], "device": w.get("device"),
                   "gain": w.get("gain") if w.get("gain") not in (None, "") else ""}, log_fail=log_fail, if_idle=True) is None:
        return False
    with _live_lock:
        if _live:
            _live.keep_alive, _live.watch_until = True, float(w.get("until") or 0)
            if w.get("kind"):
                _live.dec.set_kind(w["kind"])
    return True


# ---------------------------------------------------------------- Frequenzpool SSTV (1.8.228, Hintergrund 1.8.229)
# Eine besondere Dauerwache (watch["pool"]): reihum jede Frequenz des Pools kurz hören (sstvdetect), wo SSTV läuft
# bleiben, bis „Lauerzeit“ Minuten kein Bild mehr kam, dann weitersuchen. Pausen (Überflug, Zeitplan) und der Neustart
# des Webservers laufen über die Dauerwache; der Pool macht danach weiter. Von Hand umgestimmt (Dashboard, Favorit,
# !live) endet der Pool, Live bleibt als normale Dauerwache. Jedes fertige Bild (ab einem Drittel der Zeilen) wird
# gezählt (gelernte Stunden) und, wenn eingestellt, als Push mit Bild verschickt.
#
# Hintergrund-Suche (1.8.229): PMSDR und Stick, die Live gerade nicht benutzt, suchen den Rest des Pools mit ab – je
# Gerät eine eigene Sitzung ohne Browser, nur mit der Erkennung (die PMSDR Kurzwelle, der Stick ab 24 MHz, also auch
# 2 m/70 cm). Findet eine davon SSTV auf einer Frequenz, die Live hören kann, und Live sucht gerade (oder lauert seit
# 90 s ohne SSTV), übernimmt Live sie (das Funkgerät ist der bessere Empfänger); sonst lauert die Hintergrund-Sitzung
# selbst und dekodiert. Scans und Überflüge gehen vor: der Zeitplaner bittet über data/bg_yield.json um die Geräte,
# die Hintergrund-Suche hält an und macht 90 s nach dem Scan bzw. Überflug weiter.
POOL_SETTLE_S = 2.0
POOL_MIN_LINES = 0.3
POOL_TAKEOVER_IDLE_S = 90
BG_DEVICES = ("pmsdr", "rtlsdr")
BG_YIELD = BASE / "data" / "bg_yield.json"
BG_RESUME_S = 90
_pool = {"state": None}
_bg = {}                                                         # Gerät → Platz der Hintergrund-Suche
_bg_state = {"paused": None, "check_t": 0.0, "retry": {}, "hw": None, "hw_t": 0.0}
_pool_cache = {"t": 0.0, "c": None, "st": None, "evs": None, "evs_t": 0.0}


def _pool_cfg(now):
    import sstvpool as SP
    if _pool_cache["c"] is None or now - _pool_cache["t"] > 10:
        st = read_json(SETTINGS, {})
        _pool_cache.update(t=now, c=SP.cfg(st), st=st)
    if _pool_cache["evs"] is None or now - _pool_cache["evs_t"] > 60:
        try:
            import sstv_events as SE
            _pool_cache["evs"] = SE.events(now, _pool_cache["st"])
        except Exception:
            _pool_cache["evs"] = []
        _pool_cache["evs_t"] = now
    return _pool_cache["c"]


def _slot_new(f, mode, now, event=None):
    return {"state": "search", "f": int(f), "mode": mode, "event": event, "t_tuned": now, "last_act": 0.0,
            "img": None, "img_mt": 0.0, "sent": [], "images_here": 0, "note": None}


def _dev_can(dev, f):
    """Kann dieses Gerät die Frequenz hören? Funkgerät (Haken „Live über das Funkgerät“, bis 56 MHz), PMSDR (Kurzwelle),
    Stick (ab 24 MHz – darunter nur, wenn er nach der gemeinsamen Regel das Gerät für Kurzwelle ist, _stick_hf)."""
    if dev == "trx":
        import trx as TRX
        if _beacon_wants("trx"):                                 # Bakenrunde (1.8.242)
            return False
        t = TRX.cfg(_pool_cache["st"] if _pool_cache["st"] is not None else read_json(SETTINGS, {}))
        return bool(t["enabled"] and t.get("rx") and t.get("audio") and 30_000 <= f < TRX.RX_MAX_HZ)
    if dev == "pmsdr":
        return f < 30_000_000 and not (_beacon["running"] and _beacon.get("dev") == "pmsdr")   # Bakenrunde (1.8.274)
    if dev == "rtlsdr":
        return (f >= 24_000_000 or _stick_hf(f)) and not _beacon_wants("rtlsdr")  # Bakenrunde mit dem Stick (1.8.243)
    return False


def _stick_hf(f):
    """Hört im Frequenzpool der Stick Kurzwelle unter 24 MHz? Nur nach der gemeinsamen Regel (bin/receivers.py: er hat die
    Kurzwellenantenne, die PMSDR nicht) und nicht neben einem Funkgerät, das Live gerade benutzt (1.8.279)."""
    if _live and _live.running and _live.device == "trx":
        return False
    try:
        import receivers as RX
        hw = _bg_hw(time.time())
        return bool(_bg_state.get("stick_hf")) and RX.pick(f, hw, True, use="live") == "rtlsdr"
    except Exception:
        return False


def _pool_busy(skip=None):
    """Frequenzen, auf denen gerade ein anderer Platz steht (Live oder Hintergrund)."""
    out = set()
    if _pool.get("state") and _pool is not skip and _pool.get("f"):
        out.add(int(_pool["f"]))
    for s in _bg.values():
        if s is not skip and s.get("f"):
            out.add(int(s["f"]))
    return out


def pool_info():
    import sstvpool as SP
    import notify as NF
    now = time.time()
    st = read_json(SETTINGS, {})
    c = SP.cfg(st)
    _pool_cache["c"] = None
    _pool_cfg(now)
    cands = SP.candidates(c, now, st, _pool_cache["evs"])
    stats, h = SP.stats_load(), time.gmtime(now).tm_hour
    P = _pool
    out = {"config": c, "active": bool(P.get("state")), "cands": cands, "push_on": NF.push_on(NF.cfg()),
           "hour_hits": {str(e["f"]): (stats.get(str(e["f"])) or [0] * 24)[h] for e in c["entries"]},
           "events": SP.event_entries(now, st, _pool_cache["evs"]), "bg": [], "bg_paused": None,
           "tx_ok": _pool_tx_ok(st, [e["f"] for e in c["entries"]])}
    if P.get("state"):
        out.update(state=P["state"], f=P.get("f"), mode=P.get("mode"), event=P.get("event"), since=P.get("since"),
                   images=P.get("images", 0), paused=P.get("paused"), note=P.get("note"),
                   device=_live.device if (_live and _live.running) else None, by=P.get("by"))
        if P["state"] == "park":
            out.update(park_since=P.get("park_since"), park_left_s=max(0, round(P["last_act"] + c["park_min"] * 60 - now)),
                       images_here=P.get("images_here", 0))
        else:
            out["dwell_left_s"] = max(0, round(P.get("t_tuned", now) + POOL_SETTLE_S + c["dwell_s"] - now))
        for dev, s in sorted(_bg.items()):
            b = {"device": dev, "state": s["state"], "f": s["f"], "mode": s["mode"], "images_here": s.get("images_here", 0)}
            if s["state"] == "park":
                b["park_left_s"] = max(0, round(s["last_act"] + c["park_min"] * 60 - now))
            out["bg"].append(b)
        out["bg_paused"] = _bg_state.get("paused")
    return out


def _pool_tx_ok(st, freqs):
    """Je Frequenz: dürfte das Funkgerät dort senden (in einem angekreuzten Sendeband)? Der Pool selbst sendet nie –
    die Anzeige zeigt nur, wo „nur hören“ gilt. None ohne eingerichtetes Funkgerät (1.8.230)."""
    import trx as TRX
    t = TRX.cfg(st)
    if not t["enabled"]:
        return None
    return {str(f): TRX.band_of(f) in t["bands"] for f in freqs}


def pool_set(data):
    import sstvpool as SP
    st = read_json(SETTINGS, {})
    c = SP.validate(data, st.get("sstv_pool"))
    st["sstv_pool"] = c
    write_json(SETTINGS, st)
    _pool_cache["c"] = None
    APPLOG.log("INFO", "live", "pool_set", n=len(c["entries"]), n_on=sum(1 for e in c["entries"] if e["on"]),
               park_min=c["park_min"], dwell_s=c["dwell_s"], events=c["events"], push=c["push"], bg=c["bg"])
    return c


def _pool_notice():
    import notices as NT
    P = _pool
    if P.get("state") == "park":
        t = f"Frequenzpool: lauscht auf {P['f'] / 1e6:.3f} MHz"
    else:
        t = "Frequenzpool: sucht SSTV"
    trx = bool(_live and _live.device == "trx")
    NT.raise_("live_watch", "info", "scan", t,
              ("Live hört die Frequenzen des Pools über das Funkgerät reihum ab und bleibt, wo SSTV läuft. Scans laufen "
               "weiter; die Hintergrund-Suche mit PMSDR und Stick hält dafür kurz an." if trx else
               "Live hört die Frequenzen des Pools reihum ab und bleibt, wo SSTV läuft. Scans ruhen solange; "
               "Satellitenüberflüge unterbrechen kurz, danach geht es weiter."),
              fix="Beenden: Live → Frequenzpool → Stopp (oder Live → Stopp).", notify=False)


def pool_start():
    import sstvpool as SP
    global _live
    now = time.time()
    st = read_json(SETTINGS, {})
    c = SP.cfg(st)
    _pool_cache["c"] = None
    cands = SP.candidates(c, now, st)
    if not cands:
        raise ValueError("Gerade ist keine Frequenz des Pools dran (Haken, Zeitfenster)")
    if AUTO.get("state"):
        raise ValueError("Der Automatikbetrieb läuft – erst stoppen")
    e = SP.pick(cands, {}, now)
    if _pool.get("state"):
        pool_stop(stop_live=False, why="neu gestartet")
    live_start({"freq_hz": e["f"], "mode": e["mode"], "squelch_db": 0})
    with _live_lock:
        _live_dec_kind[0] = "sstv"
        if _live and _live.running:
            _live.dec.set_kind("sstv")
    w = dict(watch_set(True), pool=True, kind="sstv")
    live_state()["watch"] = w
    _live_state["dirty"] = True
    _live_state_write()
    _pool.clear()
    _pool.update(_slot_new(e["f"], e["mode"], now, e.get("event")), since=now, images=0, visited={e["f"]: now})
    _bg_state.update(retry={}, paused=None)
    _pool_notice()
    APPLOG.log("INFO", "live", "pool_on", n=len(cands), freq_hz=e["f"], park_min=c["park_min"])
    return pool_info()


def pool_stop(stop_live=True, why="von Hand"):
    """Pool beenden. stop_live: Live ganz aus (Knopf); sonst bleibt Live als normale Dauerwache."""
    was = bool(_pool.get("state"))
    images = _pool.get("images", 0)
    _bg_stop_all(why)
    _pool.clear()
    _pool["state"] = None
    w = _watch_cfg()
    if stop_live:
        live_stop()
    elif w and w.get("pool"):
        w = {k: v for k, v in w.items() if k != "pool"}
        live_state()["watch"] = w
        _live_state["dirty"] = True
        _live_state_write()
        try:
            _watch_notice(w)
        except Exception:
            pass
    if was:
        APPLOG.log("INFO", "live", "pool_off", why=why, images=images)
    return {"active": False}


def pool_manual(freq_hz=None, mode=None):
    """Von Hand umgestimmt oder neu gestartet (Dashboard, Favorit, Antwortbot): der Pool hört auf, Live bleibt.
    Gleiche Frequenz (Lautstärke, Rauschsperre, Verstärkung) zählt nicht."""
    if not _pool.get("state"):
        return
    if freq_hz is not None and abs(int(float(freq_hz)) - int(_pool.get("f") or 0)) <= 500 and mode in (None, _pool.get("mode")):
        return
    pool_stop(stop_live=False, why="von Hand umgestimmt")


def _pool_tune(e, live, now, keep_device=False):
    """Live auf den nächsten Pool-Eintrag: gleiches Gerät umstimmen, sonst (ohne Hintergrund-Suche) Live mit dem
    passenden Gerät neu starten."""
    global _live
    try:
        check_not_restricted(e["f"])
    except ValueError:
        _pool["visited"][e["f"]] = now + 3600                    # gesperrter Bereich: eine Stunde auslassen
        return False
    if keep_device:
        want = live.device
    else:
        try:
            want = live_device_for(e["f"])
        except ValueError as ex:                                 # kein Empfänger für diese Frequenz angesteckt
            _pool["visited"][e["f"]] = now + 600
            _pool["note"] = str(ex)
            return False
    if want != live.device:
        try:
            live_start({"freq_hz": e["f"], "mode": e["mode"], "squelch_db": 0, "device": want})
        except ValueError as ex:                                 # Stick belegt o. Ä.: 10 min auslassen, die Wache startet neu
            _pool["visited"][e["f"]] = now + 600
            _pool["note"] = str(ex)
            return False
        w = _watch_cfg() or {}
        with _live_lock:
            if _live and _live.running:
                _live.keep_alive, _live.watch_until = True, float(w.get("until") or 0)
                _live.dec.set_kind("sstv")
    else:
        with _live_lock:
            live.tune(e["f"], e["mode"], fast=True)                # Stick: über rtl_tcp ohne Neustart (1.8.264)
    w = _watch_cfg()
    if w is not None:                                            # nur im Speicher – geschrieben wird beim Lauern
        w.update(freq_hz=e["f"], mode=e["mode"], device=want)
    return True


def _pool_cands(c, now, dev=None, skip=None):
    """Was ein Platz als Nächstes hören darf: dran, nicht von einem anderen Platz belegt, für sein Gerät hörbar."""
    import sstvpool as SP
    busy = _pool_busy(skip)
    return [e for e in SP.candidates(c, now, _pool_cache["st"], _pool_cache["evs"])
            if e["f"] not in busy and (dev is None or _dev_can(dev, e["f"]))]


def _pool_next(c, now, live):
    import sstvpool as SP
    P = _pool
    # Mit Hintergrund-Suche bleibt Live auf seinem Gerät (auch während sie für einen Scan pausiert – sonst nähme Live
    # dem Scan den Stick weg); ohne sie wechselt Live das Gerät je nach Frequenz wie in 1.8.228
    hw = _bg_hw(now)
    bg_on = bool(_bg) or bool(c.get("bg") and any(d != live.device and (hw.get(d) or {}).get("present") for d in BG_DEVICES))
    cands = _pool_cands(c, now, live.device if bg_on else None, skip=P)
    if not cands:
        P.update(note="Gerade ist keine Frequenz des Pools dran (Zeitfenster)" if not bg_on else
                 "Alle passenden Frequenzen sind gerade belegt", t_tuned=now)
        return
    P["note"] = None
    e = SP.pick(cands, P["visited"], now, skip=P.get("f"))
    P["visited"][e["f"]] = now
    if (e["f"], e["mode"]) != (P.get("f"), P.get("mode")):
        if not _pool_tune(e, live, now, keep_device=bg_on):
            return
    P.update(f=e["f"], mode=e["mode"], event=e.get("event"), t_tuned=now, state="search", by=None)


def _pool_push(path, text):
    import notify as NF
    c = NF.cfg()
    if not NF.push_on(c):
        return
    subj = "SSTV picture (frequency pool)" if NF._is_en() else "SSTV-Bild (Frequenzpool)"
    try:
        NF.send_push(subj, text, c, image=str(path))
    except Exception as e:
        if NF._network_error(e):
            NF._queue("push", subj, text, str(path), "default")
        APPLOG.log("WARN", "live", "pool_push_failed", error=f"{type(e).__name__}: {e}"[:200])


def _pool_img_done(name, c, now, slot=None):
    import liveimages as LI
    import sstvpool as SP
    S = slot if slot is not None else _pool
    S["sent"] = (S.get("sent") or [])[-49:] + [name]
    md = LI._meta(LI.REPORTS / name)
    comp = float(md.get("complete") or 0)
    if comp < POOL_MIN_LINES:
        return
    _pool["images"] = _pool.get("images", 0) + 1
    S["images_here"] = S.get("images_here", 0) + 1
    f = int(md.get("freq_hz") or S.get("f") or 0)
    try:
        SP.stats_add(f, now)
    except OSError:
        pass
    APPLOG.log("INFO", "live", "pool_image", image=name, freq_hz=f, mode=md.get("image_mode"), complete=round(comp, 2),
               call=md.get("fsk_call"), device=S.get("device"))
    if c.get("push"):
        en = False
        try:
            import notify as NF
            en = NF._is_en()
        except Exception:
            pass
        txt = (f"{md.get('image_mode') or 'SSTV'} · {f / 1e6:.3f} MHz · {round(comp * 100)} % "
               + ("of the lines" if en else "der Zeilen")
               + (f" · FSK-ID {md['fsk_call']}" if md.get("fsk_call") else ""))
        threading.Thread(target=_pool_push, args=(LI.REPORTS / name, txt), daemon=True, name="pool-push").start()


def _pool_images(live, c, now, slot=None):
    """Bilder des Dekoders verfolgen: ein Bild ist fertig, wenn ein neues beginnt, der Dekoder es verwirft oder 40 s
    nichts mehr dazukam."""
    import liveimages as LI
    S = slot if slot is not None else _pool
    cur = getattr(live.dec, "_sstv_img", None)
    name = cur[1] if cur else None
    sent = S.get("sent") or []
    old = S.get("img")
    if old and old != name and old not in sent:
        _pool_img_done(old, c, now, S)
    if not name:
        S["img"] = None
        return
    try:
        mt = (LI.REPORTS / name).stat().st_mtime
    except OSError:
        return
    if name != old:
        S.update(img=name, img_mt=mt, last_act=now)
    elif mt > S.get("img_mt", 0):
        S.update(img_mt=mt, last_act=now)
    elif now - mt > 40 and name not in sent:
        _pool_img_done(name, c, now, S)


def _slot_check(S, live, c, now):
    """Suchen: nach der Hörzeit die Erkennung (Ergebnis oder {"sstv": False}); vorher None. Lauern: alle 6 s schauen,
    ob noch SSTV läuft (merkt sich die letzte Aktivität), Rückgabe None."""
    import sstvdetect as SDT
    if S["state"] == "search":
        if now - S["t_tuned"] < POOL_SETTLE_S + c["dwell_s"]:
            return None
        a = live.audio_since(S["t_tuned"] + POOL_SETTLE_S, S["f"])
        r = SDT.analyze(a, 24000) if len(a) >= 3 * 24000 else None
        return r or {"sstv": False}
    if now - S.get("t_check", 0) >= 6:
        S["t_check"] = now
        a = live.audio_since(now - 7, S["f"])
        r = SDT.analyze(a, 24000) if len(a) >= 3 * 24000 else None
        if r and r["sstv"]:
            S["last_act"] = now
    return None


def _pool_park_main(now, r, by=None):
    P = _pool
    P.update(state="park", park_since=now, last_act=now, images_here=0, t_check=now, by=by)
    w = _watch_cfg()
    if w is not None:
        w["freq_hz"], w["mode"] = P["f"], P["mode"]
        _live_state["dirty"] = True
        _live_state_write()                                      # beim Lauern merken: nach Neustart hierher
    _pool_notice()
    APPLOG.log("INFO", "live", "pool_park", freq_hz=P["f"], line_ms=r.get("line_ms"), score=r.get("score"),
               event_title=P.get("event"), by=by, device=_live.device if _live else None)


def _main_free(now):
    P = _pool
    if P.get("paused") or not P.get("state"):
        return False
    return P["state"] == "search" or now - P.get("last_act", 0) >= POOL_TAKEOVER_IDLE_S


# ---------------- Hintergrund-Suche
def _bg_session(dev, f, mode):
    """Eigene Sitzung für die Hintergrund-Suche: ohne Browser, ohne Dekoder (erst beim Lauern SSTV), eigene Sperre."""
    ls = LIVE.LiveSession(scanner_config(), dev, f, mode, 0.0, None)
    ls.keep_alive = True
    ls.use_tcp = dev == "rtlsdr"                                 # Stick über rtl_tcp: umstimmen ohne Neustart (1.8.264)
    ls.lock_path = BASE / "data" / f"bg_{dev}.lock"
    ls.dec.no_data = True
    ls.dec.set_kind("off")
    ls.start()
    return ls


def _bg_stop(dev, why):
    s = _bg.pop(dev, None)
    if not s:
        return
    try:
        s["live"].stop()
    except Exception:
        pass
    APPLOG.log("INFO", "live", "pool_bg_off", device=dev, why=why, images=s.get("images_here", 0))


def _bg_stop_all(why):
    for dev in list(_bg):
        _bg_stop(dev, why)


def _bg_free(device, why):
    """Live braucht ein Gerät, das die Hintergrund-Suche gerade hat: sofort hergeben (sie sucht mit dem Rest weiter)."""
    if device in _bg:
        _bg_stop(device, why)


def _bg_hw(now):
    if _bg_state["hw"] is None or now - _bg_state["hw_t"] > 60:
        try:
            hw = DEV.detect_hardware()
            if not __import__("receivers").pmsdr_usable(hw):      # „keine Antenne“ zählt wie nicht angesteckt (1.8.279) –
                hw = dict(hw, pmsdr=dict(hw.get("pmsdr") or {}, present=False))   # sonst wartet der Pool vergebens auf sie
            _bg_state.update(hw=hw, stick_hf=bool((hw.get("rtlsdr") or {}).get("present")) and DEV.hf_via_rtl())
        except Exception:
            _bg_state.update(hw={}, stick_hf=False)
        _bg_state["hw_t"] = now
    return _bg_state["hw"]


def _bg_wanted(c, now, main):
    """Geräte, die gerade mitsuchen sollen: angesteckt, nicht von Live benutzt, mit mindestens einer hörbaren Frequenz."""
    if not c.get("bg") or not main:
        return []
    hw = _bg_hw(now)
    out = []
    for dev in BG_DEVICES:
        if dev == main.device or not (hw.get(dev) or {}).get("present"):
            continue
        if dev == "rtlsdr" and _beacon_wants("rtlsdr"):           # Bakenrunde hat den Stick (1.8.243)
            continue
        if dev == "pmsdr" and _beacon["running"] and _beacon.get("dev") == "pmsdr":   # … oder die PMSDR (1.8.274)
            continue
        if dev not in _bg and _bg_state["retry"].get(dev, 0) > now:
            continue
        if dev in _bg or _pool_cands(c, now, dev):
            out.append(dev)
    return out


def _bg_start(dev, c, now):
    import sstvpool as SP
    cands = _pool_cands(c, now, dev)
    if not cands:
        return
    if scan_running():                                           # Scan/Überflug hat die Geräte: später
        _bg_state["retry"][dev] = now + 60
        return
    e = SP.pick(cands, _pool["visited"], now)
    _pool["visited"][e["f"]] = now
    try:
        ls = _bg_session(dev, e["f"], e["mode"])
    except Exception as ex:
        _bg_state["retry"][dev] = now + 120
        APPLOG.log("WARN", "live", "pool_bg_failed", device=dev, error=f"{type(ex).__name__}: {ex}"[:160])
        return
    _bg[dev] = dict(_slot_new(e["f"], e["mode"], now, e.get("event")), live=ls, device=dev)
    APPLOG.log("INFO", "live", "pool_bg_on", device=dev, freq_hz=e["f"])


def _bg_next(dev, S, c, now):
    import sstvpool as SP
    cands = _pool_cands(c, now, dev, skip=S)
    if not cands:
        S.update(t_tuned=now, state="search", note="Alle passenden Frequenzen sind gerade belegt")
        return
    e = SP.pick(cands, _pool["visited"], now, skip=S["f"])
    _pool["visited"][e["f"]] = now
    try:
        check_not_restricted(e["f"])
    except ValueError:
        _pool["visited"][e["f"]] = now + 3600
        return
    if (e["f"], e["mode"]) != (S["f"], S["mode"]):
        S["live"].tune(e["f"], e["mode"], fast=True)
    S.update(f=e["f"], mode=e["mode"], event=e.get("event"), t_tuned=now, state="search", note=None)


def _bg_slot_tick(dev, S, c, now, main):
    ls = S["live"]
    if not ls.running:                                           # Gerät belegt oder abgezogen: in 1 min neu versuchen
        _bg.pop(dev, None)
        _bg_state["retry"][dev] = now + 60
        APPLOG.log("WARN", "live", "pool_bg_failed", device=dev, error=str(getattr(ls, "status_text", ""))[:160])
        return
    _pool_images(ls, c, now, S)
    r = _slot_check(S, ls, c, now)
    if S["state"] == "search":
        if r is None:
            return
        if r.get("sstv"):
            f = S["f"]
            if main and _dev_can(main.device, f) and _main_free(now):
                # Live (meist das Funkgerät) übernimmt den Fund, die Hintergrund-Sitzung sucht weiter
                if _pool_tune({"f": f, "mode": S["mode"]}, main, now, keep_device=True):
                    _pool["visited"][f] = now
                    _pool.update(f=f, mode=S["mode"], event=S.get("event"), t_tuned=now)
                    S["f"] = 0                                    # Frequenz freigeben, bevor die nächste gewählt wird
                    _pool_park_main(now, r, by=dev)
                    _bg_next(dev, S, c, now)
                    return
            S.update(state="park", park_since=now, last_act=now, images_here=0, t_check=now)
            ls.dec.set_kind("sstv")
            APPLOG.log("INFO", "live", "pool_park", freq_hz=f, line_ms=r.get("line_ms"), score=r.get("score"),
                       event_title=S.get("event"), device=dev)
            return
        _bg_next(dev, S, c, now)
        return
    if now - S["last_act"] > c["park_min"] * 60:
        APPLOG.log("INFO", "live", "pool_resume", freq_hz=S["f"], images=S.get("images_here", 0), device=dev,
                   minutes=round((now - S.get("park_since", now)) / 60))
        ls.dec.set_kind("off")
        _bg_next(dev, S, c, now)


def _bg_tick(c, now, main):
    st = _bg_state
    if BG_YIELD.exists():                                        # Zeitplaner braucht die Geräte (Scan, Überflug)
        if _bg:
            y = read_json(BG_YIELD, {}) or {}
            st["paused"] = y.get("why") or "Scan"
            _bg_stop_all(st["paused"])
        if now - st["check_t"] >= 10:                            # wieder frei? (flock-Aufrufe: nur alle 10 s)
            st["check_t"] = now
            y = read_json(BG_YIELD, {}) or {}
            st["paused"] = y.get("why") or "Scan"
            if now - float(y.get("t", now)) > BG_RESUME_S and not scan_running() and not cycle_running():
                BG_YIELD.unlink(missing_ok=True)
                st["paused"] = None
        return
    st["paused"] = None
    wanted = _bg_wanted(c, now, main)
    for dev in list(_bg):
        if dev not in wanted:
            _bg_stop(dev, "nicht mehr gebraucht")
    for dev in wanted:
        if dev not in _bg:
            _bg_start(dev, c, now)
    for dev, S in list(_bg.items()):
        _bg_slot_tick(dev, S, c, now, main)


def bg_yield(why):
    """Gerät für einen Scan von Hand freimachen (Dashboard, Antwortbot): Hintergrund-Suche sofort anhalten."""
    if not _bg and not _pool.get("state"):
        return
    write_json(BG_YIELD, {"why": why, "t": time.time()})
    _bg_state["paused"] = why
    _bg_stop_all(why)


POOL_STALL_WHY = "Empfänger liefert keine Daten"


def pool_tick(now=None):
    now = now or time.time()
    w = _watch_cfg()
    P = _pool
    if not (w and w.get("pool")):
        if P.get("state"):
            images = P.get("images", 0)
            _bg_stop_all("Live beendet")
            P.clear()
            P["state"] = None
            APPLOG.log("INFO", "live", "pool_off", why="Live beendet", images=images)
        elif _bg:
            _bg_stop_all("Live beendet")
        return
    c = _pool_cfg(now)
    if not P.get("state"):                                       # nach Neustart des Webservers: weitermachen
        P.update(_slot_new(int(w["freq_hz"]), w["mode"], now), since=now, images=0, visited={int(w["freq_hz"]): now})
    with _live_lock:
        live = _live if (_live and _live.running) else None
    if not live or _watch.get("paused_until", 0) > now:
        P["paused"] = _watch.get("why") or "Live startet"
        P["t_tuned"] = now
        if _bg and P["paused"] != "Bakenrunde":                  # Bakenrunde braucht nur das Funkgerät (1.8.242)
            _bg_stop_all(P["paused"])
        return
    c_stall = getattr(live, "_stall", None)
    if isinstance(c_stall, dict) and c_stall.get("n"):           # Empfänger liefert nichts (1.8.237): nicht weiterschalten –
        P["paused"] = POOL_STALL_WHY                             # jedes Weiterschalten startete rtl_sdr sofort neu
        P["t_tuned"] = now
        _bg_tick(c, now, live)
        return
    if P.get("paused"):
        P["paused"] = None
        P["t_tuned"] = now
        if P["state"] == "park":
            P["last_act"] = max(P.get("last_act", 0), now - 60)       # nach der Pause nicht sofort weiter
    cur = int(live.active_hz or live.freq_hz)
    if abs(cur - int(P.get("f") or 0)) > 500:                    # Live steht woanders (z. B. nach Neustart)
        P.update(f=cur, mode=live.mode, t_tuned=now)
    _pool_images(live, c, now)
    r = _slot_check(P, live, c, now)
    if P["state"] == "search":
        if r is not None:
            if r.get("sstv"):
                _pool_park_main(now, r)
            else:
                _pool_next(c, now, live)
    elif now - P["last_act"] > c["park_min"] * 60:
        APPLOG.log("INFO", "live", "pool_resume", freq_hz=P["f"], images=P.get("images_here", 0),
                   minutes=round((now - P.get("park_since", now)) / 60), device=live.device)
        P["state"] = "search"
        _pool_notice()
        _pool_next(c, now, live)
    _bg_tick(c, now, live)


_LORA_TICK = {"t": 0.0, "busy": False}


def lora_tick(now):
    """Jede Minute (1.8.239): kurz nach dem Start von openHop mit erlaubtem Senden ein Advert schicken – sonst wäre der
    Repeater 10 h unsichtbar. Ohne HAT oder ohne erlaubtes Senden kostet das nichts (kein Aufruf des Helfers).
    1.8.283: auch sonst nur, solange ein Advert fällig sein kann (HAT.advert_maybe) – vorher 1440 Helfer-Aufrufe am Tag,
    jeder mit drei Zeilen im Systemprotokoll."""
    if now - _LORA_TICK["t"] < 60 or _LORA_TICK["busy"]:
        return
    _LORA_TICK["t"] = now
    st = read_json(SETTINGS, {})
    import hat as HAT
    if not (HAT.cfg(st)["model"] and HAT.lora_cfg(st)["tx"]) or not HAT.advert_maybe(now):
        return
    lo = HAT.lora_status()
    if not HAT.advert_due(st, lo, now):
        return
    def go():
        try:
            r = HAT.lora_advert()
            APPLOG.log("INFO" if r["ok"] else "WARN", "webapp", "lora_advert", why="nach dem Start", ok=r["ok"], error=r["error"])
        finally:
            _LORA_TICK["busy"] = False
    _LORA_TICK["busy"] = True
    threading.Thread(target=go, daemon=True, name="lora-advert").start()


def pool_loop():
    while True:
        time.sleep(1)
        try:
            pool_tick()
        except Exception as e:
            APPLOG.log("WARN", "live", "pool_failed", error=f"{type(e).__name__}: {e}"[:200])
            time.sleep(30)
        try:                                                 # 1.8.231: Dekoder nach der Sendung, Automatikbetrieb
            now = time.time()
            trx_tick(now)
            auto_tick(now)
        except Exception as e:
            APPLOG.log("WARN", "trx", "auto_failed", error=f"{type(e).__name__}: {e}"[:200])
            try:
                auto_stop(f"Fehler: {type(e).__name__}", kill_tx=False)
            except Exception:
                pass
        try:                                                 # 1.8.239: Advert des HAT-Repeaters nach dem Start
            lora_tick(time.time())
        except Exception as e:
            APPLOG.log("WARN", "webapp", "lora_tick_failed", error=f"{type(e).__name__}: {e}"[:200])
            _LORA_TICK["busy"] = False


# ---------------------------------------------------------------- SSTV-Automatikbetrieb (1.8.231)
# Begleitet wie bei WSJT-X: hineinhören, CQ, auf Antwort warten, Rufzeichen bestätigt der Funker im Dashboard, Antwort-
# karte in der Betriebsart der Gegenstation, deren Karte abwarten (Wiederholungen), 73, Logbuch (ADIF). Der Zustand
# liegt nur im Speicher – nach einem Neustart des Webservers ist die Automatik aus (Live läuft als Wache weiter).
# Ohne Klick des Funkers keine neue Sendung nach der Watchdog-Zeit. Jede Sendung läuft durch dieselben Prüfungen und
# denselben Sendeprozess wie von Hand; die eigene Sendung wird nicht dekodiert (Dekoder stumm, danach sofort wieder an).
AUTO = {"state": None}
AUTO_TX_STATES = ("cq", "reply_tx", "tx73")
_TRX_MUTE = {"on": False, "t": 0.0}
_auto_cache = {"t": 0.0, "st": None}


def _auto_st(now=None):
    now = now or time.time()
    if _auto_cache["st"] is None or now - _auto_cache["t"] > 10:
        _auto_cache.update(t=now, st=read_json(SETTINGS, {}))
    return _auto_cache["st"]


def _auto_live():
    live = _live
    return live if (live and live.running and live.device == "trx") else None


def _trx_mute(live):
    """Eigene Sendung über das Funkgerät nicht dekodieren: Dekoder aus, nach der Sendung sofort wieder an (trx_tick)."""
    try:
        live.dec.set_kind("off")
        _TRX_MUTE.update(on=True, t=time.time())
    except Exception:
        pass


def trx_tick(now):
    """Jede Sekunde: nach einer Sendung den Dekoder von Live über das Funkgerät wieder einschalten."""
    if not _TRX_MUTE["on"] or now - _TRX_MUTE["t"] < 2:
        return
    import trx as TRX
    if TRX.tx_state().get("active"):
        return
    _TRX_MUTE["on"] = False
    live = _auto_live()
    if live:
        live.dec.set_kind(_live_dec_kind[0] or "sstv")


def _auto_push(subj_de, subj_en, text, path=None):
    import notify as NF
    c = NF.cfg()
    if not NF.push_on(c):
        return
    subj = subj_en if NF._is_en() else subj_de
    try:
        NF.send_push(subj, text, c, image=str(path) if path else None)
    except Exception as e:
        if NF._network_error(e):
            NF._queue("push", subj, text, str(path) if path else None, "default")
        APPLOG.log("WARN", "trx", "auto_push_failed", error=f"{type(e).__name__}: {e}"[:200])


def _auto_push_bg(*a):
    threading.Thread(target=_auto_push, args=a, daemon=True, name="auto-push").start()


def auto_info():
    import sstvauto as SA
    import trx as TRX
    now = time.time()
    st = read_json(SETTINGS, {})
    c = SA.cfg(st)
    a = AUTO
    out = {"active": bool(a.get("state")), "config": c, "qsos": SA.qso_list(20), "adif": SA.ADI.exists(),
           "cq_mode": TRX.cfg(st)["sstv_mode"], "last": a.get("ended")}
    if a.get("state"):
        out.update(state=a["state"], since=a.get("since"), freq_hz=a.get("freq_hz"), band=a.get("band"),
                   left_s=max(0, round(a["deadline"] - now)) if a.get("deadline") else None,
                   call=a.get("call"), fsk=a.get("fsk"), rsv=a.get("rsv"), their=a.get("their"), their_mode=a.get("their_mode"),
                   tx_mode=a.get("tx_mode"), repeat=a.get("repeat", 0), cqs=a.get("cqs", 0), qsos_session=a.get("qsos", 0),
                   watchdog_left_s=max(0, round(a["touch"] + c["watchdog"] * 60 - now)), note=a.get("note"),
                   tx=TRX.tx_state() if a["state"] in AUTO_TX_STATES else None)
    return out


def auto_set(data):
    import sstvauto as SA
    st = read_json(SETTINGS, {})
    c = SA.validate(data, st.get("sstv_auto"))
    st["sstv_auto"] = c
    write_json(SETTINGS, st)
    _auto_cache["st"] = None
    APPLOG.log("INFO", "trx", "auto_set", **c)
    return c


def _auto_notice():
    import notices as NT
    NT.raise_("trx_auto", "info", "scan", f"SSTV-Automatik läuft auf {AUTO['freq_hz'] / 1e6:.3f} MHz",
              "Begleiteter Automatikbetrieb: Hesperos ruft CQ und antwortet nach deiner Bestätigung. Du musst an der "
              "Station sein; ohne Klick hört der Watchdog auf zu senden.",
              fix="Stoppen: Live → SSTV senden → Automatikbetrieb → Stopp (oder ■ STOPP).", notify=False)


def auto_start(ip):
    import sstvauto as SA
    import trx as TRX
    if AUTO.get("state"):
        return auto_info()
    st = read_json(SETTINGS, {})
    c = TRX.cfg(st)
    if not c["enabled"]:
        raise ValueError("Funkgerät nicht eingerichtet (System → Geräte → Funkgerät)")
    if not c["tx"]:
        raise ValueError("Senden noch nicht erlaubt – unter Empfang → SSTV → SSTV senden „Senden erlauben“ anhaken")
    if not c.get("audio"):
        raise ValueError("Für den Automatikbetrieb braucht es die Soundkarte des Funkgeräts (Einrichten)")
    if not TRX.CQ_IMG.exists():
        raise ValueError("Erst ein CQ-Bild hochladen")
    if TRX.tx_state().get("active"):
        raise ValueError("Es läuft schon eine Sendung")
    rs = TRX.status(c)
    why = ("Gerade läuft die Bakenrunde – danach senden" if beacon_busy() else None) or TRX.send_ok(
        c, st, AUTH.enabled(), _trx_local(ip), False, rs["freq_hz"])
    if why:
        raise ValueError(why)
    f = int(rs["freq_hz"])
    if _pool.get("state"):
        pool_stop(stop_live=False, why="Automatikbetrieb")
    live = _auto_live()
    if not live or abs(int(live.active_hz or live.freq_hz) - f) > 500:
        live_start({"freq_hz": f, "mode": "lsb" if f < 10_000_000 else "usb", "squelch_db": 0, "device": "trx"})
    with _live_lock:
        _live_dec_kind[0] = "sstv"
        if _live and _live.running:
            _live.dec.set_kind("sstv")
    watch_set(True)                                          # Live läuft ohne Browser weiter
    now = time.time()
    AUTO.clear()
    AUTO.update(state="lbt", since=now, deadline=now + SA.LBT_S, freq_hz=f, band=TRX.band_of(f), ip=ip, touch=now,
                cqs=0, qsos=0, levels=[], seen=[], note=None, nolive=None)
    _auto_cache["st"] = None
    _auto_notice()
    APPLOG.log("INFO", "trx", "auto_on", freq_hz=f, mode=c["sstv_mode"], ip=ip)
    return auto_info()


def auto_stop(why, kill_tx=True):
    if not AUTO.get("state"):
        return {"active": False}
    import notices as NT
    import trx as TRX
    if kill_tx and TRX.tx_state().get("active"):
        TRX.stop_tx(TRX.cfg(read_json(SETTINGS, {})))
    cqs, qsos = AUTO.get("cqs", 0), AUTO.get("qsos", 0)
    AUTO.clear()
    AUTO.update(state=None, ended={"why": why, "t": time.time()})
    live = _auto_live()
    if live and live.dec.kind == "off":
        live.dec.set_kind(_live_dec_kind[0] or "sstv")
    _TRX_MUTE["on"] = False
    NT.clear("trx_auto")
    APPLOG.log("INFO" if why in ("von Hand", "STOPP") else "WARN", "trx", "auto_off", why=why, cqs=cqs, qsos=qsos)
    return {"active": False}


def auto_manual(freq_hz=None):
    """Von Hand umgestimmt (Dashboard, Favorit, Antwortbot): die Automatik hört auf."""
    if AUTO.get("state") and (freq_hz is None or abs(int(float(freq_hz)) - int(AUTO.get("freq_hz") or 0)) > 500):
        auto_stop("von Hand umgestimmt")


def auto_here():
    if AUTO.get("state"):
        AUTO["touch"] = time.time()
    return auto_info()


def auto_confirm(data):
    import trx as TRX
    if AUTO.get("state") != "confirm":
        raise ValueError("Gerade ist keine Antwort zu bestätigen")
    now = time.time()
    AUTO["touch"] = now
    if data.get("ignore"):
        APPLOG.log("INFO", "trx", "auto_ignored", fsk=AUTO.get("fsk"), image=AUTO.get("their"))
        AUTO.update(state="lbt", since=now, deadline=now, call=None, note=None)
        return auto_info()
    call = str(data.get("call") or "").strip().upper()
    if not TRX.CALL_RE.match(call):
        raise ValueError("Rufzeichen der Gegenstation: so nicht gültig")
    rsv = str(data.get("rsv") or "595").strip()
    if not TRX.RSV_RE.match(rsv):
        raise ValueError("RSV: drei Ziffern, z. B. 595")
    AUTO.update(call=call, rsv=rsv, repeat=0)
    APPLOG.log("INFO", "trx", "auto_confirmed", call=call, rsv=rsv, fsk=AUTO.get("fsk"))
    if _auto_card_send("reply") is None:
        AUTO.update(state="reply_wait", since=now, deadline=now + 15)
    return auto_info()


def _auto_card_send(kind):
    """Karte bauen und senden (Antwort bzw. 73) – Zustand danach reply_tx bzw. tx73. Rückgabe wie _auto_tx."""
    a = AUTO
    try:
        trx_card({"kind": kind, "call": a["call"], "rsv": a.get("rsv") or "595", "confirmed": True,
                  "their": a.get("their_card") if kind == "73" and a.get("their_card") else a.get("their")})
    except (ValueError, OSError) as e:
        auto_stop(f"Karte: {e}")
        return False
    return _auto_tx("card", a.get("tx_mode"), "reply_tx" if kind == "reply" else "tx73")


def _auto_tx(image, mode, state):
    """Eine Sendung der Automatik: Watchdog, Frequenz unverändert, kein Scan – dann wie von Hand. True gesendet,
    None später erneut (Scan läuft), False Automatik beendet."""
    import sstvauto as SA
    import trx as TRX
    now = time.time()
    st = _auto_st(now)
    c_a = SA.cfg(st)
    if now - AUTO["touch"] > c_a["watchdog"] * 60:
        auto_stop("Watchdog – ohne Klick keine Sendung mehr", kill_tx=False)
        return False
    try:
        rs = TRX.status(TRX.cfg(st))
    except RuntimeError as e:
        auto_stop(f"CAT: {e}")
        return False
    if abs(int(rs["freq_hz"]) - int(AUTO["freq_hz"])) > 500:
        auto_stop("Frequenz am Funkgerät verstellt")
        return False
    if scan_running():
        AUTO["note"] = "Scan läuft – die Sendung wartet"
        return None
    try:
        trx_send({"image": image, "mode": mode or TRX.cfg(st)["sstv_mode"]}, AUTO["ip"], auto=True)
    except (ValueError, RuntimeError, OSError) as e:
        auto_stop(str(e))
        return False
    AUTO.update(state=state, since=now, tx_start=now, deadline=None, note=None)
    return True


def _auto_log_qso(now):
    import sstvauto as SA
    import trx as TRX
    a = AUTO
    st = _auto_st(now)
    mode_name = SA.TX_MODES.get(a.get("tx_mode") or "", a.get("tx_mode") or "")
    q = {"call": a["call"], "t_on": a.get("t_on") or a.get("since") or now, "t_off": now, "band": a.get("band"),
         "freq_hz": a["freq_hz"], "rsv": a.get("rsv"), "mode": mode_name, "fsk": a.get("fsk"),
         "mycall": (st.get("my_call") or "").upper(), "my_loc": TRX.cfg(st).get("loc") or "",
         "comment": f"Hesperos auto, {mode_name}" + (f", FSK-ID {a['fsk']}" if a.get("fsk") else "")}
    try:
        ver = (BASE / "VERSION").read_text().strip()
    except OSError:
        ver = ""
    SA.append_qso(q, ver)
    a["qsos"] = a.get("qsos", 0) + 1
    APPLOG.log("INFO", "trx", "auto_qso", call=q["call"], band=q["band"], freq_hz=q["freq_hz"], rsv=q["rsv"], mode=mode_name)
    import liveimages as LI
    img = LI.REPORTS / a["their_card"] if a.get("their_card") else None
    _auto_push_bg("SSTV-QSO fertig", "SSTV QSO complete",
                  f"{q['call']} · {q['band'] or ''} · {q['freq_hz'] / 1e6:.3f} MHz · {mode_name} · RSV {q['rsv']}", img)


def _auto_image(live, now):
    """Bild des Dekoders verfolgen: (Name, fertig?) oder (None, False). Fertig: fast alle Zeilen, ein neues Bild
    beginnt, der Dekoder verwirft es oder 35 s kam nichts mehr dazu."""
    import liveimages as LI
    a = AUTO
    cur = getattr(live.dec, "_sstv_img", None)
    name = cur[1] if cur else None
    old = a.get("img")
    if old and old != name:
        return old, True
    if not name or name in (a.get("seen") or []):
        return None, False
    try:
        mt = (LI.REPORTS / name).stat().st_mtime
    except OSError:
        return None, False
    if name != old:
        a.update(img=name, img_mt=mt, img_t=now)
        return name, False
    if mt > a.get("img_mt", 0):
        a["img_mt"] = mt
    md = LI._meta(LI.REPORTS / name)
    if float(md.get("complete") or 0) >= 0.98 or now - mt > 35:
        return name, True
    return name, False


def _auto_sstv_active(live, now):
    import sstvdetect as SDT
    a = AUTO
    if now - a.get("det_t", 0) < 5:
        return a.get("det_on", False)
    a["det_t"] = now
    x = live.audio_since(now - 7, a["freq_hz"])
    r = SDT.analyze(x, 24000) if len(x) >= 3 * 24000 else None
    a["det_on"] = bool(r and r["sstv"])
    return a["det_on"]


def auto_tick(now=None):
    import sstvauto as SA
    import trx as TRX
    now = now or time.time()
    a = AUTO
    if not a.get("state"):
        return
    st = _auto_st(now)
    c_a = SA.cfg(st)
    live = _auto_live()
    s = a["state"]
    if s in AUTO_TX_STATES:
        tx = TRX.tx_state()
        if tx.get("active") or now - a.get("tx_start", now) < 2:
            return
        if not tx.get("ok"):
            auto_stop(f"Sendung beendet: {tx.get('why') or 'Fehler'}", kill_tx=False)
            return
        if live and live.dec.kind == "off":
            live.dec.set_kind("sstv")                        # sofort wieder hören – die Antwort kommt gleich
        _TRX_MUTE["on"] = False
        a.update(img=None, img_mt=0.0, det_t=0)
        if s == "cq":
            a["cqs"] = a.get("cqs", 0) + 1
            a.update(state="listen", since=now, deadline=now + c_a["cq_gap"], until_max=now + 240)
        elif s == "reply_tx":
            a.update(state="wait_card", since=now, deadline=now + SA.CARD_WAIT_S, until_max=now + SA.CARD_WAIT_S + 240)
        else:
            _auto_log_qso(now)
            a.update(state="lbt", since=now, deadline=now + SA.LBT_S, call=None, their=None, their_card=None, fsk=None)
        return
    if not live:
        a["note"] = "Live über das Funkgerät läuft nicht – wartet"
        a["nolive"] = a.get("nolive") or now
        if now - a["nolive"] > 90:
            auto_stop("Live über das Funkgerät läuft nicht", kill_tx=False)
        return
    a["nolive"] = None
    if s == "lbt":
        if now < a["deadline"]:
            return
        import sstvdetect as SDT
        x = live.audio_since(now - SA.LBT_S, a["freq_hz"])
        if len(x) < 5 * 24000:
            a["deadline"] = now + 2
            return
        r = SDT.analyze(x, 24000)
        lv = SA.level_db(x)
        lev = a.setdefault("levels", [])
        base = min(lev) if lev else None
        if lv is not None:
            lev.append(lv)
            del lev[:-30]
        if (r and r["sstv"]) or (base is not None and lv is not None and lv > base + SA.BUSY_MARGIN_DB):
            if a.get("note") != "Frequenz belegt – wartet":
                APPLOG.log("INFO", "trx", "auto_busy", sstv=bool(r and r["sstv"]), level_db=lv, base_db=base)
            a.update(note="Frequenz belegt – wartet", deadline=now + 15)
            return
        a["note"] = None
        if _auto_tx("cq", TRX.cfg(st)["sstv_mode"], "cq") is None:
            a["deadline"] = now + 15
        return
    if s == "reply_wait":                                    # Antwortkarte wartete auf das Ende eines Scans
        if now >= a["deadline"] and _auto_card_send("reply") is None:
            a["deadline"] = now + 15
        return
    if s in ("listen", "wait_card", "rx", "rx_card"):
        name, done = _auto_image(live, now)
        if s in ("listen", "wait_card"):
            if name:                                         # ein Bild beginnt
                a.update(state="rx" if s == "listen" else "rx_card", since=now)
                return
            if _auto_sstv_active(live, now):                 # SSTV ohne erkannten Bildanfang: noch warten
                a["deadline"] = min(max(a["deadline"], now + 20), a.get("until_max", now + 20))
            if now < a["deadline"]:
                return
            if s == "listen":
                a.update(state="lbt", since=now, deadline=now)
                return
            if a.get("repeat", 0) < c_a["repeats"]:          # keine Karte: Antwort wiederholen
                a["repeat"] = a.get("repeat", 0) + 1
                APPLOG.log("INFO", "trx", "auto_repeat", call=a.get("call"), repeat=a["repeat"])
                if _auto_tx("card", a.get("tx_mode"), "reply_tx") is None:
                    a["deadline"] = now + 15
                return
            APPLOG.log("INFO", "trx", "auto_qso_failed", call=a.get("call"), repeats=a.get("repeat", 0))
            a.update(state="lbt", since=now, deadline=now, call=None, their=None, fsk=None)
            return
        if not done:
            return
        import liveimages as LI
        a.setdefault("seen", []).append(name)
        del a["seen"][:-50]
        a["img"] = None
        md = LI._meta(LI.REPORTS / name)
        if float(md.get("complete") or 0) < 0.3:             # Bruchstück: weiter warten
            a.update(state="listen" if s == "rx" else "wait_card", deadline=max(a.get("deadline") or now, now + 20))
            return
        if s == "rx":
            mode = SA.mode_id(md.get("image_mode")) or TRX.cfg(st)["sstv_mode"]
            a.update(state="confirm", since=now, deadline=now + c_a["confirm_s"], their=name, their_mode=md.get("image_mode"),
                     fsk=md.get("fsk_call"), call=None, rsv="595", tx_mode=mode, t_on=float(md.get("start") or a.get("img_t") or now))
            APPLOG.log("INFO", "trx", "auto_reply", image=name, mode=md.get("image_mode"), fsk=md.get("fsk_call"))
            _auto_push_bg("SSTV-Antwort – bitte bestätigen", "SSTV reply – please confirm",
                          (f"FSK-ID {md['fsk_call']} · " if md.get("fsk_call") else "")
                          + f"{md.get('image_mode') or 'SSTV'} · {a['freq_hz'] / 1e6:.3f} MHz – im Dashboard bestätigen", LI.REPORTS / name)
            return
        a["their_card"] = name                               # ihre Karte ist da: 73
        _auto_card_send("73")
        return
    if s == "confirm":
        if not a.get("fsk") and a.get("their"):              # FSK-ID kommt erst kurz nach dem Bild
            import liveimages as LI
            a["fsk"] = LI._meta(LI.REPORTS / a["their"]).get("fsk_call")
        if now > a["deadline"]:
            APPLOG.log("INFO", "trx", "auto_confirm_timeout", image=a.get("their"))
            a.update(state="lbt", since=now, deadline=now, their=None, fsk=None)
        return


STALL_FILE = BASE / "log" / "webapp_stall.txt"


def trim_loop():
    """Freigegebenen Speicher ans System zurückgeben: Python/glibc behalten große freigegebene Bereiche (Wasserfall,
    Dekoder-Puffer nach dem Live-Empfang) sonst im Prozess – das Dashboard blieb nach Live bei 250+ MB stehen.
    Alle 5 min gc.collect() + malloc_trim(0)."""
    import ctypes
    import gc
    try:
        libc = ctypes.CDLL("libc.so.6")
    except OSError:
        return
    while True:
        time.sleep(300)
        with _live_lock:
            busy = bool(_live and _live.running)
        if busy:                                     # nie während Live: gc und malloc_trim halten kurz alles an
            continue
        try:
            gc.collect()
            libc.malloc_trim(0)
        except Exception:
            pass


_INFLIGHT = {}                                       # Thread → (Methode, Pfad) der laufenden Anfrage


def _mem_culprits():
    """Wer läuft gerade? Laufende Anfragen (nur Pfad) und je Thread die innerste Stelle in unserem Code."""
    here = str(Path(__file__).resolve().parent)
    names = {t.ident: t.name for t in threading.enumerate()}
    reqs = sorted({f"{m} {pth}" for m, pth in list(_INFLIGHT.values())})
    where = []
    me = threading.get_ident()
    for tid, fr in sys._current_frames().items():
        if tid == me:
            continue
        spot = None
        while fr is not None:
            fn = fr.f_code.co_filename
            if fn.startswith(here):
                spot = f"{os.path.basename(fn)}:{fr.f_lineno} {fr.f_code.co_name}"
                break                                    # innerster Rahmen in bin/
            fr = fr.f_back
        if spot and not spot.endswith((" sleep", " mem_watch_loop", " serve_forever")):
            where.append(f"{names.get(tid, '?')}: {spot}")
    return reqs, sorted(where)[:12]


def mem_watch_loop(every=2.0, jump_mb=80, quiet_s=600, rounds=None, read=None, trim_s=60.0):
    """Speicherspitzen des Webservers aufklären (1.8.110): alle 2 s den Speicher lesen (eine kleine Datei, kostet
    nichts). Liegt er 80 MB über dem Tiefstwert der letzten 30 s, einmal ins Protokoll, welche Anfrage und welche
    Stelle im Programm gerade lief – höchstens alle 10 min ein Eintrag.
    Ab 1.8.198 zählt der ausgelagerte Teil mit (vorher nur der im RAM: der Webserver wuchs so unbemerkt auf 1,1 GB,
    880 MB davon ausgelagert), und einmal pro Minute geht freier Speicher ans System zurück (memtune)."""
    import memtune
    read = read or memtune.usage
    hist, last, n = [], 0.0, 0
    while rounds is None or n < rounds:
        n += 1
        try:
            v = read()
            rss, swap = (v, 0.0) if isinstance(v, (int, float)) else v
            mb = rss + swap
            hist = hist[-14:] + [mb]
            low = min(hist)
            if mb - low >= jump_mb and time.time() - last > quiet_s:
                last = time.time()
                reqs, where = _mem_culprits()
                APPLOG.log("INFO", "webapp", "mem_jump", rss_mb=round(rss), swap_mb=round(swap), from_mb=round(low),
                           requests=", ".join(reqs) or "keine", where=" | ".join(where) or "?")
            if trim_s:
                memtune.trim(min_gap_s=trim_s)
        except Exception:
            pass
        time.sleep(every)


def stall_loop(port, first_wait=60, limit=15, every=10, rounds=None):
    """Aussetzer des Dashboards festhalten: alle 10 s eine Anfrage an sich selbst. Davor wird faulthandler scharf
    gemacht – er läuft ohne Python-Sperre (GIL) in eigenem C-Faden: antwortet der Server 15 s lang nicht (egal ob
    eine Berechnung die GIL hält, Fäden auf Schreiben/Platte warten oder etwas sich gegenseitig blockiert), schreibt
    er, was JEDER Faden gerade tut, nach log/webapp_stall.txt. Die Datei kommt ins Diagnose-Paket.
    Ab 1.8.28 bleibt die Datei offen und wird nur bei einem echten Aussetzer beschrieben (vorher: Markierungszeile
    alle 10 s schreiben und wieder löschen – gut 700 Schreibvorgänge pro Stunde auf der Karte)."""
    import faulthandler
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    time.sleep(first_wait)
    _trim_stall_file()
    STALL_FILE.parent.mkdir(parents=True, exist_ok=True)
    fh = open(STALL_FILE, "a", encoding="utf-8")
    n = 0
    while rounds is None or n < rounds:
        n += 1
        t0 = time.time()
        try:
            faulthandler.dump_traceback_later(limit, repeat=False, file=fh)
            try:
                with opener.open(f"http://127.0.0.1:{port}/api/ping", timeout=40) as r:
                    r.read()
            finally:
                faulthandler.cancel_dump_traceback_later()
            dt = time.time() - t0
            if dt >= limit:                              # Abbild steht schon in der Datei: Zeitpunkt dazu
                fh.write(f"===== {datetime.now(timezone.utc).isoformat(timespec='seconds')} Dashboard antwortete "
                         f"{dt:.0f} s nicht – Abbild aller Fäden steht direkt darüber\n\n")
                fh.flush()
            if dt > min(5, limit):
                APPLOG.log("WARN", "webapp", "webapp_stall", seconds=round(dt, 1),
                           dumped=dt >= limit, file="log/webapp_stall.txt" if dt >= limit else None)
        except Exception as e:
            APPLOG.log("WARN", "webapp", "webapp_stall_probe_failed", error=f"{type(e).__name__}: {e}",
                       seconds=round(time.time() - t0, 1))
        time.sleep(every)
    fh.close()


def _trim_stall_file():
    """Beim Start: alte Markierungszeilen ohne Abbild (bis 1.8.27) entfernen, höchstens 2 MB behalten.
    Schreibt nur, wenn sich etwas ändert."""
    try:
        old = STALL_FILE.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    blocks = old.split("\n===== ")
    keep = [blocks[0]] + [b for b in blocks[1:] if "Wache scharf" not in b.split("\n", 1)[0]
                          or "Thread 0x" in b or "Current thread" in b]
    txt = "\n===== ".join(keep)
    if len(txt) > 2_000_000:
        txt = txt[-1_500_000:]
    if txt != old:
        try:
            STALL_FILE.write_text(txt, encoding="utf-8")
        except OSError:
            pass


def watchdog_loop(port):
    """systemd-Wächter: alle 30 s prüft der Webserver, ob er selbst noch antwortet (Anfrage an sich selbst), und
    meldet nur dann „lebt“. Hängt er (Speicher voll, blockierte Anfragen), bleibt die Meldung aus und systemd
    startet ihn nach WatchdogSec (3 min) neu – das steht dann als Hinweis „Webserver wurde neu gestartet“ da."""
    import urllib.request
    import sdnotify
    if not sdnotify.watchdog_enabled():
        return
    sdnotify.notify("READY=1")
    up, t0 = False, time.monotonic()
    while True:
        try:
            # ohne Proxy (ein eingestellter http_proxy würde die Anfrage an sich selbst umleiten)
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                    f"http://127.0.0.1:{port}/api/ping", timeout=15) as r:
                if r.status == 200:
                    sdnotify.notify("WATCHDOG=1")
                    up = True
        except Exception as e:
            if not up and time.monotonic() - t0 < 60:        # beim Start lauscht der Server noch nicht: kein Fehler (1.8.304)
                time.sleep(2)
                continue
            APPLOG.log("WARN", "webapp", "watchdog_ping_failed", error=f"{type(e).__name__}: {e}")
        time.sleep(30)


# ---------------------------------------------------------------- Baken-Monitor (1.8.242, Pool und Stick seit 1.8.243)
# Alle 1/2/3/4 h zur vollen Stunde eine Runde: erst alles mit dem Stick, dann die PMSDR, dann das Funkgerät – wer welches
# Band hört, sagt beacons.round_items (seit 1.8.277 dieselbe Regel wie für Scan und Live). Den Stick hält die Runde
# über data/beacon_stick.lock: normale Scans warten (Zeitplaner), Überflüge und der Scan zu Beginn eines Zeitplans
# bitten wie bei Live über data/live_yield.json – die Runde gibt den Stick sofort her und macht danach weiter. Live auf
# dem benutzten Empfänger (auch SSTV-Pool und Dauerwache) hält an wie bei einem Überflug (why „beacon“, device) und
# läuft danach weiter; die Hintergrund-Suche gibt den Stick her. Während der Runde auf dem Funkgerät: kein Live, kein
# Senden, kein Pool darüber. Fürs Funkgerät reichen CAT-Anschluss und Soundkarte („Senden erlauben“ braucht es nicht).
_beacon = {"running": False, "stop": False, "t0": None, "end": None, "band": None, "call": None, "done": 0, "total": 0,
           "last": None, "error": None, "next": None, "last_t0": None, "why": None, "dev": None, "paused": None,
           "skipped": [], "done0": 0, "rest": 0, "wait_until": None}
BEACON_NOW_S = 6                                              # von Hand: so viel Vorlauf bis zum nächsten 10-s-Platz
BEACON_LEAD_S = 25                                            # so lange vor dem Beginn anfangen (Live anhalten, Ton öffnen)
BEACON_STICK = BASE / "data" / "beacon_stick.lock"
BEACON_WAIT_MAX_S = 45 * 60                                   # so lange höchstens auf den Stick warten (Scan, Überflug)
_bstick = {"touch": 0.0, "fy_t": 0.0, "fy": None}


def _beacon_wants(dev):
    """Hat die laufende Runde dieses Gerät gerade (oder noch kein bestimmtes)?"""
    return bool(_beacon["running"]) and _beacon.get("dev") in (None, dev)


def beacon_busy():
    """Fürs Senden: hat die Runde gerade das Funkgerät?"""
    return _beacon_wants("trx")


def _live_on(dev):
    with _live_lock:
        return bool(_live and _live.running and _live.device == dev)


def _live_on_trx():
    return _live_on("trx")


def beacon_state():
    keys = ("running", "t0", "end", "band", "call", "done", "total", "last", "error", "next", "why", "dev", "paused", "wait_until")
    return {k: _beacon.get(k) for k in keys}


ASOUND_DIR = Path("/proc/asound")       # je Soundkarte ein Eintrag mit ihrem Namen (CARD=…)


def _beacon_trx_why(st):
    """Kann die Runde das Funkgerät nehmen? Nur hören: CAT-Anschluss und Soundkarte genügen.
    1.8.275: nicht, wenn unter System → Geräte → Funkgerät „Bakenrunde darf das Funkgerät nutzen“ aus ist."""
    import trx as TRX
    c = TRX.cfg(st)
    if not c["enabled"]:                                     # 1.8.276: „eingerichtet“ zählt (seit 1.8.275 eigener Haken)
        return "Funkgerät nicht eingerichtet (System → Geräte → Funkgerät: CAT-Anschluss und Soundkarte)"
    if not c["beacons"]:
        return "Bakenrunde nutzt das Funkgerät nicht (System → Geräte → Funkgerät)"
    if c["model"] == 1:                                      # 1.8.276: der Hamlib-Dummy hört nichts und stimmt nicht ab
        return "Test ohne Funkgerät (Hamlib-Dummy) – für die Bakenrunde nicht nutzbar"
    return _trx_conn_why(c)


def _trx_conn_why(c):
    """Ist das Funkgerät eingerichtet und angeschlossen? None oder der Grund (Bakenrunde, Karte Funkgerät, 1.8.275)."""
    import trx as TRX
    if not c["audio"] or (c["model"] != 1 and not c["port"]):
        return "Funkgerät nicht eingerichtet (System → Geräte → Funkgerät: CAT-Anschluss und Soundkarte)"
    # 1.8.265: eingerichtet, aber nicht angeschlossen – vorher scheiterte dann jede Runde an der Soundkarte
    card = TRX.card_of(c["audio"])
    if (c["model"] != 1 and not Path(c["port"]).exists()) or (card and not (ASOUND_DIR / card).exists()):
        return "Funkgerät nicht angeschlossen (CAT-Anschluss oder Soundkarte fehlt)"
    if TRX.tx_state().get("active"):
        return "Das Funkgerät sendet gerade"
    return None


def _beacon_pmsdr_why():
    """Kann die Runde die PMSDR nehmen? (1.8.274) – None oder der Grund."""
    try:
        hw = DEV.detect_hardware().get("pmsdr") or {}
    except Exception:
        return "PMSDR nicht angesteckt"
    if not hw.get("usb"):
        return "PMSDR nicht angesteckt"
    if not hw.get("audio"):
        return "Soundkarte der PMSDR fehlt (Aureon oder Behringer UCA202)"
    if hw.get("control") not in ("active", "activating"):
        return "PMSDR-Steuerung läuft nicht"
    try:
        import antennas as AN
        if AN.at("pmsdr") == "none":
            return "PMSDR ohne Antenne (System → Geräte → Antennen)"
    except Exception:
        pass
    return None


def _beacon_stick_why():
    try:
        return None if (DEV.detect_hardware().get("rtlsdr") or {}).get("present") else "Stick nicht angesteckt"
    except Exception:
        return "Stick nicht angesteckt"


def _beacon_stick_hf():
    """Kann der Haupt-Stick Kurzwelle (Direktabtastung oder Aufwärtsmischer)? → (von, bis) in Hz oder None (1.8.267, wie
    Live). Von 1.8.270 bis 1.8.276 war die Direktabtastung hier gesperrt, weil die Runde damit Baken „hörte“, die nicht
    senden. Schuld war aber die Messung, die jedes an- und ausgehende Signal zählte – mit dem Funkgerät geschah dasselbe.
    Seit die Runde die Bake am Morsemuster erkennt (1.8.277, bin/ncdxf.py), gibt es keinen Grund mehr dafür."""
    try:
        import sdrcaps as SC
        import sticks as STK
        main = STK.effective_main()
        ok, _ = SC.hf_ok(main)
        if not ok:
            return None
        rng = SC.caps(main).get("hf_range") or (100e3, 28.8e6)
        return (float(rng[0]), float(rng[1]))
    except Exception:
        return None


def _beacon_upconv():
    """Haupt-Stick mit eingebautem Aufwärtsmischer (RTL-SDR Blog V4/V4L)? (1.8.273)"""
    try:
        import sdrcaps as SC
        import sticks as STK
        return SC.caps(STK.effective_main()).get("hf") == "upconverter"
    except Exception:
        return False


def _beacon_round_items(c, now, stick_why, trx_why):
    """round_items mit den Empfängern, die gerade bereit sind; beim Aufwärtsmischer ist der Stick keine Direktabtastung."""
    import beacons as BC
    import receivers as RX
    items, skipped = BC.round_items(c, now, stick_why, trx_why, _beacon_stick_hf(), _beacon_pmsdr_why(), prefer=RX.prefer)
    if _beacon_upconv():
        for i in items:
            i["direct"] = False
    return items, skipped


def beacon_plan(c, st, now):
    """Was eine Runde jetzt hört (beacons.round_items mit dem Zustand von Stick und Funkgerät)."""
    return _beacon_round_items(c, now, _beacon_stick_why(), _beacon_trx_why(st))


def _skip_text(skipped):
    by = {}
    for s in skipped:
        by.setdefault(s["why"], []).append(s["what"])
    return "; ".join(f"{', '.join(w)} – {why}" for why, w in by.items())


def _beacon_turn(items, c):
    """Von den Bändern, die gerade zu hören sind, die dieser Runde (beacons.turn) → (Plan, Bänder danach)."""
    import beacons as BC
    return BC.turn(items, c.get("per_round", BC.PER_ROUND_DEFAULT))


def beacon_tick(now):
    import beacons as BC
    if _beacon["running"]:
        return
    c = BC.cfg(read_json(SETTINGS, {}))
    if not c["enabled"]:
        _beacon["next"] = None
        return
    t0 = BC.next_round(now - 1, c["interval_h"])
    _beacon["next"] = t0
    if t0 - now <= BEACON_LEAD_S and _beacon.get("last_t0") != t0:
        beacon_start(t0, c, "Zeitplan")


def beacon_start(t0, c, why):
    """Runde ab t0 in einem eigenen Faden. Rückgabe None oder der Grund, warum nicht."""
    import beacons as BC
    _beacon["last_t0"] = t0
    st = read_json(SETTINGS, {})
    items, skipped = beacon_plan(c, st, t0)
    _beacon["skipped"] = skipped
    items, later = _beacon_turn(items, c)
    if not items:
        reason = ("Nichts zu hören: " + _skip_text(skipped)) if skipped else "Keine Bake eingeschaltet"
        APPLOG.log("INFO", "beacons", "beacon_round_skipped", reason=reason)
        _beacon["error"] = reason
        return reason
    _beacon.update(running=True, stop=False, t0=t0, end=t0 + BC.round_seconds(items), band=None, call=None, done=0,
                   total=BC.slot_count(items), error=None, why=why, dev=items[0]["dev"], paused=None, done0=0, rest=0,
                   wait_until=None, seen=[], foreign=0, cw=[])
    threading.Thread(target=beacon_run, args=(t0, c, items), daemon=True, name="beacon-round").start()
    nc = [i["band"] for i in items if i["kind"] == "ncdxf"]
    APPLOG.log("INFO", "beacons", "beacon_round_started", bands=",".join(nc) or None,
               beacons=sum(1 for i in items if i["kind"] == "pool") or None, why=why,
               skipped=len(skipped) or None, later=",".join(later) or None)
    return None


def _pi4_status_log(m, it):
    """PI4-Bake meldet einen Zustand statt ihrer Kennung (1.8.257): nur ins Protokoll – keine Benachrichtigung."""
    code = (m or {}).get("pi4_msg")
    if code and code not in ("call", "loc"):
        APPLOG.log("INFO", "beacons", "beacon_pi4_status", call=it.get("call"), band=it.get("band"), code=code)


def beacon_run(t0, c, items=None):
    import beacons as BC
    if items is None:
        items, _ = _beacon_turn(beacon_plan(c, read_json(SETTINGS, {}), t0)[0], c)
    acc, stopped, failed, errors, parts = [], False, False, [], 0
    try:
        devs = ("rtlsdr", "pmsdr", "trx")                       # 1.8.274: PMSDR zwischen Stick und Funkgerät
        for k, dev in enumerate(devs):
            its = [i for i in items if i["dev"] == dev]
            if not its or _beacon["stop"]:
                continue
            parts += 1
            _beacon.update(dev=dev, rest_later=BC.slot_count([i for i in items if i["dev"] in devs[k + 1:]]) if dev != "trx" else 0)
            try:
                if dev == "rtlsdr":
                    _beacon_stick(its, t0, acc)
                elif dev == "pmsdr":
                    _beacon_pmsdr(its, t0, acc)
                else:
                    _beacon_trx(its, t0, acc)
            except BC.Interrupted:
                raise
            except Exception as e:                               # ein Empfänger klappt nicht: der andere hört trotzdem
                errors.append(str(e)[:200])
                APPLOG.log("WARN", "beacons", "beacon_round_failed", error=errors[-1], device=dev)
        stopped = bool(_beacon["stop"])
    except BC.Interrupted:
        stopped = True
    finally:
        if errors:
            _beacon["error"] = "; ".join(errors)[:300]
            failed = len(errors) >= parts
        try:
            BC.save(acc)
        except Exception as e:
            failed = True
            _beacon["error"] = f"Speichern: {e}"[:200]
            APPLOG.log("WARN", "beacons", "beacon_round_failed", error=_beacon["error"])
        try:                                                     # wer war dran? Bei Abbruch nur Bänder, die halb fertig sind
            nc = [i["band"] for i in items if i["kind"] == "ncdxf"]
            half = [b for b in nc if sum(1 for r in acc if r["band"] == b and r["call"] in BC.CALLS) * 2 >= len(BC.CALLS)]
            if half or (nc and not stopped):
                BC.turn_mark(half if stopped else nc, t0)
        except Exception as e:
            APPLOG.log("WARN", "beacons", "beacon_turn_failed", error=str(e)[:160])
        heard = [r for r in acc if r["heard"]]
        if acc or not failed:
            top = sorted(heard, key=lambda r: -r["snr"])[:3]
            _beacon["last"] = {"t0": t0, "slots": len(acc), "heard": len(heard),
                               "bands": sorted({r["band"] for r in acc}, key=BC.band_rank),
                               "top": [{"call": r["call"], "band": r["band"], "snr": r["snr"]} for r in top],
                               "stopped": stopped or None}
        _beacon.update(running=False, band=None, call=None, stop=False, dev=None, paused=None, wait_until=None)
        BEACON_STICK.unlink(missing_ok=True)
        if not failed:
            APPLOG.log("INFO", "beacons", "beacon_round_done", heard=len(heard), slots=len(acc), foreign=_beacon.get("foreign") or None,
                       best=_beacon_best(), cw=", ".join(_beacon.get("cw") or []) or None,
                       bands=",".join(sorted({r["band"] for r in acc}, key=BC.band_rank)) or None, stopped=stopped or None)
        if acc:                                                  # auf die Webseite (1.8.246), im Hintergrund
            threading.Thread(target=_beacon_web_after, daemon=True, name="beacon-web").start()


def _beacon_web_log(lv, ev, **kw):
    APPLOG.log(lv, "beacons", ev, **kw)


def _beacon_web_after():
    """Nach der Runde: Monat(e) an das WordPress-Plugin „Hesperos DX Baken“, wenn eingeschaltet (bin/wpbeacons.py)."""
    try:
        import wpbeacons as WB
        st = read_json(SETTINGS, {})
        if WB.enabled(st):
            WB.after_round(st, log=_beacon_web_log)
    except Exception as e:
        APPLOG.log("WARN", "beacons", "beacon_web_failed", error=str(e)[:200])


# ---- Stick
def _beacon_rtl():
    """Wie rtl_sdr den Haupt-Stick öffnet (Seriennummer, ppm, Verstärkung – wie Scans und Live)."""
    import sticks as STK
    cfg = scanner_config()
    rtl = cfg.get("rtlsdr", {}) if isinstance(cfg.get("rtlsdr"), dict) else {}
    sp = STK.rtl_params(rtl)
    return {"binary": rtl.get("binary", "rtl_sdr"), "d": sp["d"], "ppm": int(sp.get("ppm") or 0), "gain": sp.get("gain") or 0,
            "bias_t": bool(rtl.get("bias_t"))}


def _bstick_touch(force=False):
    now = time.time()
    if force or now - _bstick["touch"] > 5:
        _bstick["touch"] = now
        try:
            BEACON_STICK.write_text(json.dumps({"until": _beacon.get("end"), "t": now}), encoding="utf-8")
        except OSError:
            pass


def _beacon_foreign_yield(cache_s=0.0, dev="rtlsdr"):
    """Bittet jemand anderes um den Stick (Überflug, Zeitplan, !scan)? → Grund oder None.
    1.8.274: für die PMSDR zählen Überflüge und Senden nicht (die laufen über Stick bzw. Funkgerät)."""
    now = time.time()
    if cache_s and now - _bstick["fy_t"] < cache_s and _bstick.get("fy_dev") == dev:
        return _bstick["fy"]
    fy = None
    if LIVE_YIELD.exists():
        y = read_json(LIVE_YIELD, {}) or {}
        if y.get("why") != "beacon" and not (dev == "pmsdr" and y.get("sat")):
            fy = (f"Überflug {y['sat']}" if y.get("sat") else f"Zeitplan „{y.get('name') or ''}“" if y.get("why") == "schedule"
                  else "Scan (MeshCore)" if y.get("why") == "scan" else "Vorrang")
    _bstick.update(fy_t=now, fy=fy, fy_dev=dev)
    return fy


def _stick_stop():
    _bstick_touch()
    return bool(_beacon["stop"]) or _beacon_foreign_yield(1.0) is not None


def _pmsdr_stop():
    _bstick_touch()
    return bool(_beacon["stop"]) or _beacon_foreign_yield(1.0, "pmsdr") is not None


def _beacon_stick_acquire(dev="rtlsdr"):
    """Stick für die Runde holen: Scan oder Überflug abwarten, Live darauf anhalten, Hintergrund-Suche freigeben.
    1.8.274: ebenso die PMSDR (dev="pmsdr")."""
    import beacons as BC
    name = "PMSDR" if dev == "pmsdr" else "Stick"
    t_start, t_live = time.time(), None
    while True:
        now = time.time()
        if _beacon["stop"]:
            raise BC.Interrupted([])
        if now - t_start > BEACON_WAIT_MAX_S:
            raise RuntimeError(f"{name} blieb belegt ({_beacon.get('paused') or 'Scan'})")
        fy = _beacon_foreign_yield(0.0, dev)
        if fy:
            BEACON_STICK.unlink(missing_ok=True)
            _beacon["paused"] = fy
            time.sleep(1.0)
            continue
        y0 = (read_json(LIVE_YIELD, {}) or {}) if LIVE_YIELD.exists() else None
        # Live und Dauerwache darauf anhalten; die Pause eines anderen Geräts der Runde nur übernehmen, wenn dort nichts auf
        # das Weiterlaufen wartet (sonst ginge Live auf dem Stick nach der Runde nicht wieder an)
        if y0 is None or (y0.get("why") == "beacon" and y0.get("device") != dev and not _watch.get("resume")):
            write_json(LIVE_YIELD, {"why": "beacon", "device": dev, "until": (_beacon.get("end") or now) + 1800, "t": now})
        _bstick_touch(force=True)                                # ab jetzt startet der Zeitplaner keinen Scan
        if scan_running():
            _beacon["paused"] = "Scan läuft"
            time.sleep(2.0)
            continue
        if _live_on(dev):
            t_live = t_live or now
            if now - t_live > 30:
                raise RuntimeError(f"Live auf {'der PMSDR' if dev == 'pmsdr' else 'dem Stick'} ließ sich nicht anhalten")
            _beacon["paused"] = "Live hält an"
            time.sleep(0.5)
            continue
        if dev in _bg:
            _bg_free(dev, "Bakenrunde")
            time.sleep(1.0)
            continue
        _beacon["paused"] = None
        return


def _beacon_wait_until(ts, stop):
    import beacons as BC
    _beacon["wait_until"] = ts if ts - time.time() > 3 else None
    while time.time() < ts:
        if stop():
            _beacon["wait_until"] = None
            raise BC.Interrupted([])
        time.sleep(min(0.5, max(0.05, ts - time.time())))
    _beacon["wait_until"] = None


def _beacon_note(rows, dev):
    """Zählt für das Protokoll der Runde, was die Erkennung gesehen hat (1.8.277): die ähnlichsten Plätze und Signale, die
    da waren, aber nicht die erwartete Bake sind. Hört sie eine Bake, die laut NCDXF außer Betrieb ist, steht das eigens
    im Protokoll – die Messung bleibt: am Morsemuster erkannt heißt, sie sendet wieder."""
    import beacons as BC
    for r in rows:
        if r.get("score") is None:
            continue
        _beacon.setdefault("seen", []).append((r["score"], r["call"], r["band"], r.get("dt"), dev))
        _beacon["foreign"] = (_beacon.get("foreign") or 0) + (1 if r.get("foreign") else 0)
        if r.get("heard") and r.get("call") in BC.OFF_AIR:
            APPLOG.log("INFO", "beacons", "beacon_back", call=r["call"], band=r["band"], score=r["score"], snr=r["snr"], device=dev)
    return list(rows)


def _beacon_longer(s):
    """Eine gehörte Pool-Bake wird länger gehört, um ihre CW-Kennung zu finden (1.8.299): Ende der Runde nachstellen."""
    if _beacon.get("end"):
        _beacon["end"] += s


def _beacon_cw_note(m, it):
    """Für das Protokoll der Runde: je gehörter Pool-Bake, wie ähnlich die Kennung war, z. B. „DB0FGB 0.96 ✓ 12 WpM“."""
    if m and m.get("cw") is not None:
        _beacon.setdefault("cw", []).append(f"{it['call']} {m['cw_score']:.2f}" + (f" ✓ {m['cw_wpm']:.0f} WpM" if m["cw"] else ""))


def _beacon_best():
    """Die vier ähnlichsten Plätze der Runde als Text, z. B. „4X6TU 15m 0.83 (+0.41 s)“ – daran sieht man im
    Diagnosepaket, ob die Schwelle passt."""
    top = sorted(_beacon.get("seen") or [], key=lambda x: -x[0])[:4]
    return ", ".join(f"{c} {b} {sc:.2f}" + (f" ({dt:+.2f} s)" if dt is not None else "") for sc, c, b, dt, _ in top) or None


def _beacon_purge_direct():
    """Einmal nach dem Update (1.8.270): Messungen aus der Direktabtastung löschen, danach die Webseite neu schicken."""
    import beacons as BC
    mark = BASE / "data" / "beacons_purge_direct.done"
    if mark.exists():
        return
    try:
        n = BC.purge_direct()
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(str(n), encoding="utf-8")
        if n:
            APPLOG.log("INFO", "beacons", "beacon_purged", n=n)
            _beacon_web_after()
    except Exception as e:
        APPLOG.log("WARN", "beacons", "beacon_purge_failed", error=str(e)[:160])


def _beacon_purge_unproven():
    """Einmal nach dem Update (1.8.278): NCDXF-Messungen von vor 1.8.277 löschen (beacons.purge_unproven), danach die
    betroffenen Monate neu auf die Webseite. 1.8.277 lief zum ersten Mal, als data/device_auto.done entstand."""
    import beacons as BC
    try:
        try:
            before = (BASE / "data" / "device_auto.done").stat().st_mtime
        except OSError:
            before = time.time()
        r = BC.purge_unproven(before)
        if r and r[0]:
            APPLOG.log("INFO", "beacons", "beacon_purged_old", n=r[0], months=",".join(r[1]) or None)
        if r and r[1]:
            import wpbeacons as WB
            WB.resend(r[1])
            _beacon_web_after()
    except Exception as e:
        APPLOG.log("WARN", "beacons", "beacon_purge_failed", error=str(e)[:160])


def _beacon_pmsdr_open():
    """PMSDR für die Runde öffnen (1.8.274): Steuerung (FIFO) und Soundkarte wie bei der Kurzwellensuche.
    → (Gerät, pm für beacons.pmsdr_blocks)."""
    sc = scanner_config()
    d = DEV.PmsdrDevice(sc)
    return d, {"tune": d.tune, "card": d.card, "dev": d.dev, "rate": d.rate, "conj": bool(sc.get("iq_conjugate", False)),
               "ppm": float(sc.get("frequency_correction_ppm", 0.0) or 0.0)}


def _beacon_pmsdr(its, t0, acc):
    """PMSDR-Teil der Runde (1.8.274): Kurzwelle mit echten Bandfiltern statt Direktabtastung – wie der Stick-Teil."""
    _beacon_stick(its, t0, acc, dev="pmsdr")


def _beacon_stick(its, t0, acc, dev="rtlsdr"):
    """Stick-Teil der Runde: NCDXF 12/10 m im 3-min-Takt, dann die Pool-Baken; bei Vorrang anhalten und weitermachen.
    1.8.274: derselbe Ablauf mit der PMSDR (dev="pmsdr", Übersteuerung der Soundkarte wird immer geprüft)."""
    import beacons as BC
    pm_dev, pm = None, None
    stop_f = _pmsdr_stop if dev == "pmsdr" else _stick_stop
    rtl = _beacon_rtl() if dev == "rtlsdr" else None
    ds_flags = None
    if any(it.get("direct") for it in its):                      # Kurzwelle per Direktabtastung (1.8.267)
        import sdrcaps as SC
        ds_flags = list(SC.tool_flags().get("rtl_sdr") or [])

    def _rtl_for(it, clips):
        if not it.get("direct"):
            return rtl, None
        return dict(rtl, direct=ds_flags, gain=0), clips

    def _blocks(it, clips):
        if dev == "pmsdr":
            return BC.pmsdr_blocks(it["f"], pm, stop=stop_f, clip=clips)
        r_it, c_it = _rtl_for(it, clips)
        return BC.stick_blocks(it["f"], r_it, stop=stop_f, clip=c_it)

    def _unclipped(it, rows, clips):
        if not clips:
            return rows
        keep, n, worst = BC.drop_clipped(rows, clips, BC.SLOT_S if it["kind"] == "ncdxf" else None)
        if n:
            APPLOG.log("INFO", "beacons", "beacon_overload", band=it["band"], call=it.get("call"), rejected=n,
                       clip_pct=round(worst * 100, 1))
        return keep
    _beacon_stick_acquire(dev)
    if dev == "pmsdr":
        pm_dev, pm = _beacon_pmsdr_open()
    try:
        i, tries, first = 0, 0, True
        while i < len(its):
            it = its[i]
            if _beacon["stop"]:
                raise BC.Interrupted([])
            _beacon.update(band=it["band"], call=it.get("call"))
            rows, done_before = [], _beacon["done"]
            clips = []
            try:
                if it["kind"] == "ncdxf":
                    # 1.8.268: nächster 10-s-Platz statt nächster 3-min-Takt – vorher kostete jedes weitere Band fast 3 min
                    ts = t0 if (first and t0 % BC.SLOT_S == 0 and t0 >= time.time() + 2.5) else BC.next_slot(time.time() + 3.0)
                    _beacon_wait_until(ts - 2.0, stop_f)
                    _beacon.update(done0=done_before, rest=BC.slot_count(its[i + 1:]) + _beacon.get("rest_later", 0))
                    blocks = _blocks(it, clips)
                    try:
                        rows = BC.run_round([it["band"]], None, blocks, ts, rate=BC.FS, state=_beacon, stop=stop_f, iq=True)
                    finally:
                        blocks.close()
                    _beacon["done"] = done_before + len(BC.CALLS)
                else:
                    if first and t0 > time.time():
                        _beacon_wait_until(t0, stop_f)
                    # PI4-Baken (1.8.254) brauchen die volle Minute – die nächste passende Bake vorziehen
                    j, minute = BC.pool_next(its[i:], time.time())
                    if j:
                        its.insert(i, its.pop(i + j))
                        it = its[i]
                        _beacon.update(band=it["band"], call=it.get("call"))
                    if minute:
                        _beacon_wait_until(minute + BC.PI4_FROM - BC.PI4_LEAD_S, stop_f)
                    clips.clear()
                    blocks = _blocks(it, clips)
                    try:
                        if minute:
                            m = BC.measure_pi4(blocks, BC.FS, minute, it["call"], 0.0, BC.iq_win(it["f"]), stop_f, loc=it.get("loc"))
                            _pi4_status_log(m, it)
                        else:
                            m = BC.measure_entry(blocks, BC.FS, it["dwell"], 0.0, BC.iq_win(it["f"]), stop_f, call=BC.cw_call(it), more=_beacon_longer)
                            _beacon_cw_note(m, it)
                    finally:
                        blocks.close()
                    rows = [dict(m, call=it["call"], band=it["band"], f=it["f"], stages=0)] if m else []
                    _beacon["done"] = done_before + 1
                acc.extend(dict(r, dev=dev) for r in _beacon_note(_unclipped(it, rows, clips), dev))
                i, tries, first = i + 1, 0, False
            except BC.Interrupted as e:
                acc.extend(dict(r, dev=dev) for r in _beacon_note(_unclipped(it, e.rows, clips), dev))
                if _beacon["stop"]:
                    raise
                why = _beacon_foreign_yield(0.0, dev) or "Vorrang"           # Überflug oder Zeitplan: Stick sofort hergeben
                BEACON_STICK.unlink(missing_ok=True)
                _beacon["paused"] = why
                APPLOG.log("INFO", "beacons", "beacon_round_paused", reason=why, band=it["band"], call=it.get("call"))
                _beacon_stick_acquire(dev)
                APPLOG.log("INFO", "beacons", "beacon_round_resumed", reason=why)
                if it["kind"] == "ncdxf":                            # angefangenes Band: Gemessenes bleibt, weiter
                    _beacon["done"] = done_before + len(BC.CALLS)
                    i += 1
                first = False
            except RuntimeError as e:                                # Stick hängt oder ist belegt: einmal neu, dann weiter
                tries += 1
                if tries < 2:
                    time.sleep(2.0)
                    continue
                APPLOG.log("WARN", "beacons", "beacon_item_failed", band=it["band"], call=it.get("call"), error=str(e)[:160])
                _beacon["done"] = done_before + (len(BC.CALLS) if it["kind"] == "ncdxf" else 1)
                i, tries, first = i + 1, 0, False
    finally:
        BEACON_STICK.unlink(missing_ok=True)
        if pm_dev is not None:
            pm_dev.close()


# ---- Funkgerät
def _trx_tune_checked(tc, hz):
    """Funkgerät stimmen und die Frequenz zurücklesen (1.8.272) – RuntimeError, wenn es nicht folgt."""
    import trx as TRX
    TRX.tune(tc, hz, "usb")
    got = TRX.status(tc).get("freq_hz")
    if got is None or abs(int(got) - int(hz)) > 100:
        raise RuntimeError(f"Funkgerät folgt nicht: meldet {got / 1e6:.4f} MHz statt {hz / 1e6:.4f} MHz" if got else
                           "Funkgerät meldet keine Frequenz")


def _beacon_trx(its, t0, acc):
    """Funkgerät-Teil der Runde: NCDXF-Bänder (je 3 min, im Takt) und Pool-Baken unter 24 MHz, alles in USB."""
    import beacons as BC
    import trx as TRX
    st = read_json(SETTINGS, {})
    why = _beacon_trx_why(st)
    if why:
        raise RuntimeError(why)
    tc = TRX.cfg(st)
    before, blocks = None, None
    stop = lambda: _beacon["stop"]
    try:
        if _live_on_trx() and not LIVE_YIELD.exists():          # Live auf dem Funkgerät anhalten, danach geht es weiter
            write_json(LIVE_YIELD, {"why": "beacon", "device": "trx", "until": (_beacon["end"] or time.time()) + 1800, "t": time.time()})
            for _ in range(80):
                if not _live_on_trx():
                    break
                time.sleep(0.25)
        if _live_on_trx():
            raise RuntimeError("Live auf dem Funkgerät ließ sich nicht anhalten")
        if not LIVE_YIELD.exists():
            try:
                before = TRX.status(tc)                         # nachher wieder so einstellen
            except Exception:
                before = None
        try:
            TRX.apply_rx_level(tc)
        except Exception:
            pass
        blocks = BC.arecord_blocks(tc["audio"], stop=stop)
        nc = [i for i in its if i["kind"] == "ncdxf"]
        pe = [i for i in its if i["kind"] == "pool"]
        if nc:
            ts = t0 if (t0 % BC.SLOT_S == 0 and t0 >= time.time() + 1.5) else BC.next_slot(time.time() + 3.0)   # 1.8.268
            _beacon["done0"] = _beacon["done"]
            _beacon["rest"] = len(pe)
            # 1.8.272: Umstimmen prüfen. Vorher lief es in einem Faden der Runde, ein Fehler verschwand dort – die Runde
            # maß dann auf der alten Frequenz weiter. Jetzt: erstes Band vorab stimmen und zurücklesen (klappt das nicht,
            # endet der Funkgerät-Teil mit dem Grund); je Band zurücklesen, ein Band ohne richtige Frequenz wird verworfen.
            _trx_tune_checked(tc, dict(BC.BANDS)[nc[0]["band"]] - BC.TONE_HZ)
            bad_hz = set()

            def _tune(hz):
                try:
                    _trx_tune_checked(tc, hz)
                except Exception as e:
                    bad_hz.add(hz)
                    APPLOG.log("WARN", "beacons", "beacon_tune_failed", freq_hz=int(hz), error=str(e)[:160])

            def _tuned(rows):
                return [r for r in rows if dict(BC.BANDS).get(r.get("band"), 0) - BC.TONE_HZ not in bad_hz]
            try:
                rows = BC.run_round([i["band"] for i in nc], _tune, blocks, ts, state=_beacon, stop=stop)
            except BC.Interrupted as e:
                acc.extend(dict(r, dev="trx") for r in _beacon_note(_tuned(e.rows), "trx"))
                raise
            acc.extend(dict(r, dev="trx") for r in _beacon_note(_tuned(rows), "trx"))
        pe = list(pe)
        while pe:
            if stop():
                raise BC.Interrupted([])
            j, minute = BC.pool_next(pe, time.time(), lead=1.0, overhead=1)   # PI4 (1.8.254): volle Minute
            it = pe.pop(j)
            _beacon.update(band=it["band"], call=it["call"])
            TRX.tune(tc, it["f"] - BC.TONE_HZ, "usb")
            if minute:                                           # der Ton läuft weiter: bis zur Minute lesen und verwerfen
                _beacon["wait_until"] = minute + BC.PI4_FROM if minute + BC.PI4_FROM - time.time() > 3 else None
                try:
                    m = BC.measure_pi4(blocks, 48000, minute, it["call"], BC.TONE_HZ, BC.WIN_HZ, stop, loc=it.get("loc"))
                    _pi4_status_log(m, it)
                finally:
                    _beacon["wait_until"] = None
            else:
                m = BC.measure_entry(blocks, 48000, it["dwell"], BC.TONE_HZ, BC.WIN_HZ, stop, start_at=time.time() + 0.3, call=BC.cw_call(it), more=_beacon_longer)
                _beacon_cw_note(m, it)
            if m:
                acc.append(dict(m, call=it["call"], band=it["band"], f=it["f"], stages=0, dev="trx"))
            _beacon["done"] += 1
    finally:
        if blocks is not None:
            blocks.close()
        if before and not LIVE_YIELD.exists() and not _live_on_trx():
            try:
                TRX.tune(tc, before["freq_hz"], (before.get("mode") or "usb").lower())
            except Exception:
                pass


def _beacon_month(m):
    return m if re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", m or "") else time.strftime("%Y-%m", time.gmtime())


def _beacon_known(call, month=None):
    """Gibt es diese Bake hier (NCDXF, im Pool oder mit Messungen im Monat)?"""
    import beacons as BC
    if not BC.CALL_RE.match(call or ""):
        return False
    if call in BC.CALLS or any(e["call"] == call for e in BC.cfg(read_json(SETTINGS, {}))["entries"]):
        return True
    return call in BC.matrix(_beacon_month(month or ""))


def _beacon_antennas(items):
    """Bänder der Runde, für die die Antenne am benutzten Empfänger laut Profil nicht gedacht ist (1.8.277) – mit einer
    Scannerantenne am Stick hört man auf Kurzwelle wenig. → [{dev, ant, bands}]"""
    import antennas as AN
    import receivers as RX
    out = {}
    for i in items:
        if i["dev"] not in ("rtlsdr", "pmsdr"):
            continue
        try:
            if RX.fits(i["dev"], i["f"]) is False:
                k = (i["dev"], AN.label("scan", i["f"], i["dev"]) or "")
                if i["band"] not in out.setdefault(k, []):
                    out[k].append(i["band"])
        except Exception:
            pass
    return [{"dev": d, "ant": a, "bands": b} for (d, a), b in out.items()]


def beacons_info(month):
    """Für die Seite „Baken“: Einstellung, Zustand, Plan der nächsten Runde, NCDXF-Liste und Pool (mit Entfernung und
    Richtung), Monate, Matrix."""
    import beacons as BC
    st = read_json(SETTINGS, {})
    c = BC.cfg(st)
    m = _beacon_month(month)
    ms = BC.months()
    if not month and ms and m not in ms:
        m = ms[0]
    stick_why, trx_why = _beacon_stick_why(), _beacon_trx_why(st)
    items, skipped = _beacon_round_items(c, time.time(), stick_why, trx_why)
    items, later = _beacon_turn(items, c)
    loc = st.get("my_locator") or ""
    plan = {"n": len(items), "est_s": BC.round_seconds(items) if items else 0, "skipped": skipped,
            "ncdxf": [{"band": i["band"], "dev": i["dev"], "direct": bool(i.get("direct"))} for i in items if i["kind"] == "ncdxf"],
            "pool": sum(1 for i in items if i["kind"] == "pool"),
            "pi4": sum(1 for i in items if i["kind"] == "pool" and i.get("mgm") == "PI4"),
            "later": later, "seen": {b: round(t) for b, t in BC.turn_state().items()}, "devs": sorted({i["dev"] for i in items}), "ant": _beacon_antennas(items)}
    return {"cfg": c, "state": beacon_state(), "trx_why": trx_why, "stick": stick_why is None, "plan": plan,
            "beacons": BC.beacon_list(loc), "pool": BC.pool_list(c["entries"], loc), "has_loc": bool(loc),
            "bands": [{"name": b, "hz": hz} for b, hz in BC.BANDS], "months": ms, "month": m, "matrix": BC.matrix(m),
            "intervals": list(BC.INTERVALS), "per_rounds": list(BC.PER_ROUND), "dwells": list(BC.DWELL_CHOICES), "radii": list(BC.RADII),
            "max_entries": BC.MAX_ENTRIES, "list_n": sum(1 for b in BC.iaru_list() if b["status"] == "O"),
            "web": _beacon_web_info(st), "pi4_ppm": BC.pi4_ppm(), "ppm_set": _beacon_ppm_set()}


def _beacon_ppm_set():
    """ppm-Korrektur des Haupt-Sticks (für den Hinweis aus den PI4-Baken, 1.8.254) – None, wenn nicht lesbar."""
    try:
        return _beacon_rtl().get("ppm")
    except Exception:
        return None


def _beacon_web_info(st):
    import wpbeacons as WB
    import publish as PUB
    return dict(WB.state(), on=WB.enabled(st), want=bool(PUB.cfg(st).get("beacons")), missing=WB.missing(st))


def beacon_loop():
    time.sleep(30)
    _beacon_purge_direct()                                       # 1.8.270, einmal
    _beacon_purge_unproven()                                     # 1.8.278, einmal je Datenbank
    while True:
        try:
            beacon_tick(time.time())
        except Exception as e:
            APPLOG.log("WARN", "beacons", "beacon_loop_failed", error=f"{type(e).__name__}: {e}")
        time.sleep(10)


def watch_loop_live():
    """Wächter der Dauerwache (alle 3 s)."""
    time.sleep(15)
    while True:
        watch_tick()
        time.sleep(3)


def _yield_done(y, now):
    """Ist der Grund für die Pause vorbei? Überflug: nach seinem Ende; Zeitplan: wenn der Scan gelaufen ist
    (oder nach 5 min nicht gestartet wurde)."""
    if y.get("why") == "beacon":                                # Bakenrunde (1.8.242): vorbei oder auf dem anderen Gerät (1.8.243)
        return (not _beacon["running"] or _beacon.get("dev") not in (None, y.get("device") or "trx")
                or now > float(y.get("until", 0)))
    if scan_running() or cycle_running():
        return False
    if y.get("why") == "schedule":
        return bool(y.get("started")) or now - float(y.get("t", now)) > 300
    if y.get("why") == "scan":                                # !scan aus dem Antwortbot (1.8.226): der Scan muss erst anlaufen
        return (bool(y.get("started")) and now - float(y.get("started_t", now)) > 30) or now - float(y.get("t", now)) > 600
    return now > float(y.get("until", 0))


def _watch_dev(w):
    """Empfänger der Dauerwache (gewählt oder nach der Frequenz) – None, wenn keiner passt."""
    try:
        return w.get("device") or live_device_for(int(w["freq_hz"]))
    except Exception:
        return None


def watch_tick():
    """Dauerwache und Live-Pausen. Ein Überflug oder der Scan zum Beginn eines Zeitplans bittet um den Stick
    (data/live_yield.json): Live – im Browser oder als Dauerwache – hält an und läuft danach auf derselben
    Frequenz weiter (Rangfolge: Überflug > Zeitplan > Live > normaler Scan)."""
    try:
        w = _watch_cfg()
        now = time.time()
        running = bool(_live and _live.running)
        if w and w.get("until") and now >= float(w["until"]):        # Ende der Dauerwache erreicht
            watch_set(False)
            live_stop()
            return
        y = (read_json(LIVE_YIELD, {}) or {}) if LIVE_YIELD.exists() else None
        if y is not None and y.get("why") == "beacon" and not _watch["resume"]:
            # Bakenrunde (1.8.242): nur Live auf dem Empfänger der Runde hält an (1.8.243: Funkgerät oder Stick) – die
            # anderen laufen weiter
            bdev = y.get("device") or "trx"
            on_dev = (running and getattr(_live, "device", None) == bdev) or (not running and w and _watch_dev(w) == bdev)
            if not on_dev:
                if _yield_done(y, now):
                    LIVE_YIELD.unlink(missing_ok=True)
                y = None
        if y is not None:
            why = (f"Zeitplan „{y.get('name') or ''}“" if y.get("why") == "schedule" else
                   "Scan (MeshCore)" if y.get("why") == "scan" else "Bakenrunde" if y.get("why") == "beacon" else y.get("sat"))
            done = _yield_done(y, now)
            if running and not done and (y.get("why") != "beacon" or getattr(_live, "device", None) == (y.get("device") or "trx")):
                with _live_lock:
                    if _live:
                        _watch["resume"] = {"freq_hz": int(_live.active_hz or _live.freq_hz), "mode": _live.mode,
                                            "device": _live.device, "gain": getattr(_live, "gain", None),
                                            "kind": _live_dec_kind[0], "watch": bool(w),
                                            "ft8": _ft8_of(_live)}
                        _live.stop()
                        globals()["_live"] = None
                _watch["paused_until"], _watch["sat"], _watch["why"] = float(y.get("until", now + 900)), y.get("sat"), why
                APPLOG.log("INFO", "live", "watch_yield" if w else "live_yield", reason=why)
            elif done:
                tgt = (_watch["resume"] or {}).get("device") or (_watch_dev(w) if w else None)
                if y.get("why") != "beacon" and tgt and _beacon_wants(tgt):
                    # 1.8.243: Überflug/Zeitplan vorbei, die Bakenrunde braucht dieses Gerät aber noch – die Pause geht
                    # als Bakenrunde weiter (sonst liefe Live kurz an und hielte gleich wieder an)
                    write_json(LIVE_YIELD, {"why": "beacon", "device": tgt, "until": (_beacon.get("end") or now) + 1800, "t": now})
                    _watch["why"] = "Bakenrunde"
                    return
                LIVE_YIELD.unlink(missing_ok=True)                    # Überflug/Scan vorbei: weiter
                r, _watch["resume"], _watch["paused_until"], _watch["why"] = _watch["resume"], None, 0.0, None
                if running:                                           # schon wieder von Hand gestartet
                    pass
                elif w:
                    if _watch_start(w):
                        APPLOG.log("INFO", "live", "watch_resumed", reason=why)
                    if r and r.get("ft8"):                        # die FT8-Ansicht geht mit weiter (1.8.294)
                        ft8_attach(*r["ft8"])
                elif r:
                    live_start({"freq_hz": r["freq_hz"], "mode": r["mode"], "device": r.get("device"),
                                "gain": r.get("gain") if r.get("gain") not in (None, "") else ""})
                    if r.get("ft8"):
                        ft8_attach(*r["ft8"])
                    APPLOG.log("INFO", "live", "live_resumed", reason=why, freq_hz=r["freq_hz"])
            return
        if w and running and _live_hung(now):                           # hängt, ohne dass die Wache in Live es merkt
            with _live_lock:
                L = _live
                if L:
                    secs, f = round(now - L.beat_t), int(L.active_hz or L.freq_hz)
                    L.stop()
                    globals()["_live"] = None
            if L:
                APPLOG.log("WARN", "live", "watch_hung", seconds=secs, freq_hz=f, device=L.device)
            return                                                    # nächster Takt startet die Dauerwache neu
        if w and not running and not scan_running() and not _held():  # nach Neustart des Webservers (nicht, wenn
                                                                       # nach Stromausfall angehalten)
            _watch_restart(w, now)
        elif running and _watch["fails"]:
            _watch.update(fails=0, retry_at=0.0)
    except Exception as e:
        APPLOG.log("WARN", "live", "watch_loop_failed", error=f"{type(e).__name__}: {e}")


LIVE_HUNG_S = 60


def _live_hung(now):
    """Zweites Netz (1.8.235): Live läuft, gibt aber seit 60 s keinen Block mehr an Dekoder und Browser weiter – und
    die Wache in Live selbst ist nicht dran (die startet den Empfänger schon nach 5 s neu)."""
    L = _live
    if not (L and L.running) or getattr(L, "_stall", {}).get("n"):
        return False
    return now - float(getattr(L, "t_started", now)) > LIVE_HUNG_S and now - float(getattr(L, "beat_t", now)) > LIVE_HUNG_S


def _watch_stick_missing(w):
    """Fehlt der Empfänger der Dauerwache? (Stick bzw. PMSDR nicht angesteckt) – dann gar nicht erst versuchen."""
    try:
        hw = DEV.detect_hardware()
        dev = w.get("device") or live_device_for(int(w["freq_hz"]))
        if dev == "trx":
            import trx as TRX
            return not TRX.cfg(read_json(SETTINGS, {}))["enabled"]
        return not (hw.get("rtlsdr" if dev == "rtlsdr" else "pmsdr") or {}).get("present", True)
    except Exception:
        return False


def _watch_restart(w, now):
    """Dauerwache wieder anlaufen lassen (1.8.212). Klappt es nicht (Stick gezogen, rtl_sdr bricht ab), wächst die
    Wartezeit 10 s → 5 min; fehlt der Empfänger, wird gar nicht erst versucht, und sobald er wieder steckt, sofort.
    Ins Protokoll: der erste Fehlschlag, danach höchstens alle 10 min, und das Wiederanlaufen mit der Zahl der
    Versuche. Vorher alle 3–4 s ein neuer Versuch mit Fehler und Warnung im Protokoll (70 Paare in 2 min)."""
    missing = _watch_stick_missing(w)
    if missing:
        if not _watch["fails"]:
            _watch_fail(now, "Stick nicht angesteckt" if (w.get("device") or "rtlsdr") == "rtlsdr" else "PMSDR nicht angesteckt")
        _watch["retry_at"] = 0.0                                # wieder angesteckt: sofort versuchen
        return
    if _watch["fails"] and now < _watch["retry_at"]:
        return
    try:
        if not _watch_start(w, log_fail=False):
            return                                              # inzwischen von Hand gestartet: nichts tun
    except Exception as e:
        _watch_fail(now, str(e).split(" (", 1)[0][:200])
        return
    n = _watch["fails"]
    _watch.update(fails=0, retry_at=0.0, fail_logged=0.0)
    APPLOG.log("INFO", "live", "watch_restarted", attempts=n + 1 if n else None)


def _watch_fail(now, why):
    n = _watch["fails"] = _watch["fails"] + 1
    wait = WATCH_RETRY_S[min(n, len(WATCH_RETRY_S)) - 1]
    _watch["retry_at"] = now + wait
    if n == 1 or now - _watch["fail_logged"] >= 600:
        _watch["fail_logged"] = now
        APPLOG.log("WARN", "live", "watch_start_failed", error=why, attempts=n, retry_s=wait)


def _agc_key(freq_hz):
    return str(int(freq_hz) // 10_000_000)


def live_status(since=0, sid=None):
    """Live fürs Dashboard; mit since/sid nur die seitdem neuen Dekodierungen (1.8.214)."""
    with _live_lock:
        if _live and _live.running:
            st = _live.status(since, sid)
            # eingeregelte Verstärkung merken: beim nächsten Start dort beginnen statt neu einzuregeln
            if _live.device == "rtlsdr" and not getattr(_live, "gain", None) and getattr(_live, "_agc_gain", None):
                agc = dict(live_state().get("agc") or {})
                k = _agc_key(_live.active_hz or _live.freq_hz)
                if agc.get(k) != _live._agc_gain:
                    agc[k] = _live._agc_gain
                    live_state_update({"agc": agc})
            w = _watch_cfg()                                 # 1.8.221: ob Dauerwache, sagt ihre Einstellung, nicht die Sitzung
            return dict(st, active=True, watch={"on": True, "until": float(w.get("until") or 0)} if w else None)
    if _watch.get("resume") or (_watch_cfg() and _watch.get("why")):
        # angehalten für einen Überflug oder den Scan zu Beginn eines Zeitplans – geht danach von selbst weiter
        return {"active": False, "running": False, "text": "aus", "level_db": -120, "listeners": 0,
                "paused": {"why": _watch.get("why") or "", "freq_hz": (_watch.get("resume") or {}).get("freq_hz")}}
    return {"active": False, "running": False, "text": "aus", "level_db": -120, "listeners": 0}


_sat_cache = {"t": 0.0, "key": None, "data": None}
_sat_lock = threading.Lock()

SAT_STATE_TEXT = {"running": "nimmt auf", "evaluating": "wird ausgewertet", "cancelled": "abgebrochen", "done": "aufgenommen", "error": "Fehler", "skipped": "übersprungen"}


def sat_passes(others=False):
    """Überflüge der gewählten Satelliten mit Aufnahmeplan und Ergebnis (2 min zwischengespeichert,
    nur ein Thread rechnet). others: auch die übrigen Satelliten zum Anschauen (nur bei offener Überflugliste)."""
    import satellites as SAT
    st = load_settings()
    seg = (st.get("selected_segments") or {}).get("Satelliten") or ["all"]
    ids = [x["id"] for x in SAT.SATELLITES] if "all" in seg else [x for x in seg if x in SAT.BY_ID]
    eff = (st.get("schedule_active") or {}).get("bands") if st.get("schedule_active") else st.get("selected_bands")
    chip = "Satelliten" in (eff or [])
    # Satelliten nur mit dem RTL-SDR (gewähltes Gerät = angeschlossene Antenne; „automatisch“ nimmt ihn dazu)
    on = chip and st.get("active_device") in ("rtlsdr", "auto")
    # Überflüge immer berechnen (Vorschau) – der Chip „Satelliten“ entscheidet nur über die Aufnahme
    prio = st.get("sat_prio") or {}
    key = (tuple(ids), st.get("my_locator", ""), on, json.dumps(prio, sort_keys=True))
    with _sat_lock:
        if _sat_cache["key"] == key and time.time() - _sat_cache["t"] < 120:
            res = _sat_cache["data"]
        else:
            try:
                if ids and st.get("my_locator"):              # wie bisher nur mit Locator holen – jetzt im Hintergrund
                    _tle_refresh_bg()                         # (1.8.216)
                res = (SAT.upcoming(ids, st.get("my_locator", ""), hours=24, past_s=12 * 3600, prio=prio, fetch=False)
                       if ids and st.get("my_locator") else {"passes": [], "recordings": []})
            except Exception as e:
                res = {"passes": [], "problem": f"{type(e).__name__}: {e}"}
            res["enabled"] = on
            res["preview"] = not on                                      # nur anzeigen, nicht aufnehmen
            try:
                res["arm_until"] = float((read_json(BASE / "data" / "sat_arm.json", {}) or {}).get("until", 0)) or None
            except Exception:
                res["arm_until"] = None
            res["chip"] = chip
            res["paused_device"] = chip and not on
            res["satellites"] = [{"id": x["id"], "name": x["name"], "label": x["label"], "center_hz": x["center_hz"],
                                  "prio": x["prio"], "norad": x["norad"], "group": x.get("group", "")}
                                 for x in SAT.SATELLITES]
            # je Satellit: letzte Aufnahme und Treffer der letzten 14 Tage
            stt, now_ = SAT.read_stats(), time.time()
            res["stats"] = {}
            for k, e in stt.items():
                if k == "channels":                          # Aussicht je Kanal, kein Satellit
                    continue
                ps = e.get("passes", [])
                rec = [x for x in ps if x[0] > now_ - 14 * 86400]
                res["stats"][k] = {"last": max((x[0] for x in ps), default=None), "last_hit": e.get("last_hit"),
                                   "passes_14d": len(rec), "hits_14d": sum(x[1] for x in rec)}
            _sat_cache.update(t=time.time(), key=key, data=res)
    # Ergebnisse (laufend/fertig) immer frisch dazu – ohne den Zwischenspeicher zu verändern
    results = SAT.read_results()
    now = time.time()
    passes = []
    for p in res.get("passes", []):
        q = dict(p)
        r = results.get(p["key"]) or _near_result(results, p["key"], p.get("aos"), p.get("los"))
        if r and r.get("state") in ("running", "evaluating") and now > p["los"] + 1800:
            # Aufnahme bzw. Auswertung nie fertig geworden (Prozess beendet, z. B. Speicher voll)
            q["result"] = dict(r, state="error", text=SAT_STATE_TEXT["error"],
                               error="Auswertung nicht beendet" if r.get("state") == "evaluating" else "Aufnahme nicht beendet")
        elif r:
            q["result"] = dict(r, text=SAT_STATE_TEXT.get(r.get("state"), r.get("state")))
        elif p["los"] < now:
            q["result"] = {"state": "missed", "text": "nicht aufgenommen" if p.get("rec_start") else "übersprungen"}
        passes.append(q)
    # alle übrigen Satelliten nur zum Anschauen (1.8.83) – ausgewählte stehen farbig in der Liste
    try:
        if not others:
            raise LookupError
        import satellites as SAT
        sel = {SAT.BY_ID[i]["norad"] for i in ids if i in SAT.BY_ID and SAT.eff_prio(i, prio) > 0}
        others, others_pending = _other_passes(sel, st)
        others = mark_never(others, prio)
    except Exception:
        others, others_pending = [], False
    return dict(res, passes=passes, others=others, others_pending=others_pending,
                nesdr=bool((st.get("hardware") or {}).get("rtlsdr", {}).get("present")),
                tle=SAT.tle_status(), tle_fetching=_tle_fetch["running"] or _tle_bg["running"],
                tle_result=_tle_fetch["result"])


def mark_never(passes, prio):
    """Priorität 0 („nie“) bei allen Kanälen des Satelliten: als inaktiv kennzeichnen (1.8.133)."""
    import satellites as SAT
    return [dict(x, never=bool(x.get("channels")) and all(SAT.eff_prio(c, prio) == 0 for c in x["channels"] if c in SAT.BY_ID))
            for x in passes]


_ov_cache = {"t": 0.0, "data": None, "asked": 0.0, "busy": False}
_ov_lock = threading.Lock()


def next_passes(n=3, sp=None):
    """Die nächsten n Überflüge aller Amateurfunk-Satelliten: gewählte (planned) und übrige gemischt, nach Zeit,
    ohne Wettersatelliten, je Überflug einmal (Übersicht 1.8.95, MeshCore-Bot 1.8.100)."""
    sp = sp if sp is not None else sat_passes(others=True)
    now = time.time()
    # alle Überflüge der gewählten Satelliten – auch übersprungene oder in eine andere Aufnahme eingebundene: am Himmel
    # sind sie trotzdem; „planned“ heißt nur, dass Hesperos ihn aufnimmt (1.8.102: vorher fehlten sie, übrig blieb die ISS)
    own = [dict(x, planned=x.get("status") not in ("skipped", "joined")) for x in sp.get("passes", [])
           if x.get("los", 0) > now and x.get("kind") != "probe"]
    oth = [dict(x, planned=False) for x in sp.get("others", [])
           if x.get("los", 0) > now and x.get("kind") != "probe" and not x.get("never")]   # Priorität 0: nicht zeigen
    nx = []
    for x in sorted(own + oth, key=lambda x: (x["aos"], not x.get("planned"))):
        dup = next((y for y in nx if y["norad"] == x.get("norad") and abs(y["aos"] - x["aos"]) < 600), None)
        if dup:                                          # derselbe Überflug (gewählt und als übriger)
            dup["planned"] = dup["planned"] or bool(x.get("planned"))
            continue
        q = {k2: x.get(k2) for k2 in ("name", "aos", "los", "max_el", "norad", "planned", "aos_az", "los_az", "min_km")}
        try:                                             # Frequenzen wie in der Überflugliste (1.8.131)
            import satellites as SAT
            q["mhz"] = [round(SAT.BY_ID[c]["center_hz"] / 1e6, 3) for c in (x.get("channels") or []) if c in SAT.BY_ID]
        except Exception:
            q["mhz"] = []
        nx.append(q)
        if len(nx) == n:
            break
    return nx


# Kurzwelle und 6 m: Band → MHz (für die gehörte Spanne, 1.8.113)
HF_BAND_MHZ = {"160m": 1.8, "80m": 3.5, "60m": 5.3, "40m": 7.0, "30m": 10.1, "20m": 14.0, "17m": 18.07, "15m": 21.0,
               "12m": 24.9, "11m": 27.0, "10m": 28.0, "6m": 50.0}


def heard_span(hours=1.0, db=None):
    """Niedrigstes und höchstes Kurzwellenband, auf dem in den letzten `hours` Stationen dekodiert wurden – gemessen,
    keine berechnete LUF/MUF. Hängt davon ab, welche Bänder gerade abgehört wurden. None, wenn nichts."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    own = db is None
    db = db or db_connect()
    try:
        ST.ensure_tables(db)
        rows = db.execute(f"SELECT band, COUNT(DISTINCT call) n FROM {ST.heard_from(db, since)} WHERE time >= ? GROUP BY band", (since,)).fetchall()
    finally:
        if own:
            db.close()
    bands = sorted(((HF_BAND_MHZ[r[0]], r[0], r[1]) for r in rows if r[0] in HF_BAND_MHZ))
    if not bands:
        return None
    return {"low": bands[0][1], "high": bands[-1][1], "bands": [b[1] for b in bands], "calls": sum(b[2] for b in bands),
            "hours": hours}


def prop_now():
    """Ausbreitung kurz (1.8.113): MUF und foF2 von afu.tools (falls eingeschaltet) und die gehörte Bandspanne."""
    out = {}
    try:
        import afutools as AFT
        w = AFT.wx()
        h = (w.get("head") or {}) if w.get("on") else {}
        if h.get("muf_dl") is not None:
            out["muf"] = h["muf_dl"]
            out["muf_measured"] = bool(h.get("muf_gemessen"))
        if h.get("fof2_dl") is not None:
            out["fof2"] = h["fof2_dl"]
    except Exception:
        pass
    try:
        hs = heard_span(1.0)
        if hs:
            out["heard"] = hs
    except Exception:
        pass
    return out or None


def overview():
    """Startreiter „Übersicht“ (1.8.82, umgebaut 1.8.95): Jetzt mit neuesten Treffern, die nächsten 3 Überflüge,
    Hinweise, gehörte Stationen und MeshCore-Nodes, Neues fürs Logbuch; der Pi kommt aus /api/system/live. Nur bereits vorhandene, leichte Abfragen;
    15 s zwischengespeichert, das Dashboard fragt nur, solange die Übersicht offen ist."""
    # 1.8.119: sofort aus dem Zwischenspeicher antworten und im Hintergrund erneuern (vorher wartete der erste
    # Aufruf auf alle Abfragen – auf dem Pi bis 10 s, bevor sich auf der Startseite etwas bewegte)
    now = time.time()
    _ov_cache["asked"] = now
    if _ov_cache["data"] is not None:
        if now - _ov_cache["t"] >= 15:
            _overview_refresh_bg()
        return dict(_ov_cache["data"], age=round(now - _ov_cache["t"]))   # Alter: das Dashboard zeigt „Stand vor …“
    with _ov_lock:                                               # allererster Aufruf: einmal rechnen
        if _ov_cache["data"] is None:
            _overview_build()
        return _ov_cache["data"]


OV_STUCK_S = 90


def _overview_refresh_bg():
    """Im Hintergrund neu rechnen. Hängt ein Lauf (z. B. eine Abfrage ohne Antwort), blieb bis 1.8.126 „busy“
    stehen und die Übersicht zeigte stundenlang den alten Stand. Jetzt: nach 90 s gilt der Lauf als hängend,
    wird mit dem hängenden Teil gemeldet (höchstens stündlich) und ein neuer gestartet (1.8.127)."""
    b = _ov_cache.get("busy")
    if b:
        if time.time() - b < OV_STUCK_S:
            return
        if time.time() - _ov_cache.get("stuck_logged", 0) > 3600:
            _ov_cache["stuck_logged"] = time.time()
            APPLOG.log("WARN", "webapp", "overview_stuck", part=_ov_cache.get("part") or "?", seconds=round(time.time() - b))
    gen = _ov_cache["busy"] = time.time()

    def run():
        try:
            _overview_build()
        except Exception as e:
            APPLOG.log("WARN", "webapp", "overview_failed", error=f"{type(e).__name__}: {e}"[:200])
        finally:
            if _ov_cache.get("busy") == gen:                     # ein neuerer Lauf gehört nicht mir
                _ov_cache["busy"] = None
    threading.Thread(target=run, daemon=True, name="overview").start()


def overview_warm_loop():
    """Übersicht warm halten: nach dem Start einmal rechnen, danach nur, solange jemand sie ansieht (2 min)."""
    time.sleep(20)
    while True:
        try:
            if _ov_cache["data"] is None or (time.time() - _ov_cache.get("asked", 0) < 120 and time.time() - _ov_cache["t"] >= 14):
                _overview_refresh_bg()
        except Exception as e:
            APPLOG.log("WARN", "webapp", "overview_failed", error=f"{type(e).__name__}: {e}"[:200])
        time.sleep(15)


OV_HITS_H = 3
OV_SLOW_S = 120


def _ov_live_hits(recent):
    """Live-Dekodierungen der letzten 3 h für „Jetzt“ (1.8.194): je Band und Betriebsart eine Zeile mit Zahl der
    Rufzeichen und letzter Zeit. Live steht in heard mit negativem peak_id (ein Eintrag je Takt/Paket)."""
    db = db_connect()
    try:
        rows = db.execute(f"""SELECT band, mode, MIN(freq_hz) f, MAX(time) t, COUNT(DISTINCT call) n FROM {ST.heard_from(db, recent)}
                             WHERE time >= ? AND peak_id < 0 GROUP BY band, mode ORDER BY t DESC LIMIT 5""", (recent,)).fetchall()
    except sqlite3.OperationalError:                              # Tabelle gibt es noch nicht
        return []
    finally:
        db.close()
    return [{"live": True, "time": r[3], "band": r[0], "rf_hz": r[2], "mode": (r[1] or "").lower(), "calls": r[4]} for r in rows]


def _ov_live_data(recent):
    """Datensignale aus Live der letzten 3 h für „Jetzt“ (1.8.209) – je Signal eine Zeile (Breite, Art, Raster)."""
    try:
        import live_decode as LDK
        lim = _iso_key(recent)
        rows = [r for r in list(LDK.DATA_RECENT) if r.get("t_last", 0) >= lim]
    except Exception:
        return []
    return [{"live": True, "data": True, "time": datetime.fromtimestamp(r["t_last"], timezone.utc).isoformat(timespec="seconds"),
             "band": r.get("band"), "rf_hz": r["rf_mid"], "mode": "", "width_hz": r["width_hz"], "kind": r["kind"],
             "raster_hz": r.get("raster_hz")} for r in rows]


def _ov_merge_live(hits, recent):
    """Scan-Treffer und Live-Zeilen (Dekodierungen, seit 1.8.209 auch Datensignale) nach Zeit gemischt, die neuesten 5."""
    return sorted(list(hits) + _ov_live_hits(recent) + _ov_live_data(recent), key=lambda h: _iso_key(h.get("time")), reverse=True)[:5]


def _iso_key(t):
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def _ov_heard(since, limit=10):
    """Übersicht „Gehört“: Zahl der Rufzeichen seit since und die zuletzt gehörten (1.8.213) – aus der Übersicht je
    Rufzeichen (station.last = letzter Empfang, beim Eintragen mitgeführt). Vorher über alle Einträge der 24 h
    gruppiert: auf dem Pi 1,5–3,7 s alle 2 min, solange die Übersicht offen ist. Die Bänder (24 h) nur für die gezeigten."""
    db = db_connect()
    try:
        ST.ensure_tables(db)
        ST.ensure_summary(db)
        n = db.execute("SELECT COUNT(*) FROM station WHERE last >= ?", (since,)).fetchone()[0]
        last = [dict(r) for r in db.execute("SELECT call, last FROM station WHERE last >= ? ORDER BY last DESC LIMIT ?", (since, limit))]
        for c in last:
            c["bands"] = db.execute("SELECT GROUP_CONCAT(DISTINCT band) FROM heard WHERE call = ? AND time >= ?",
                                    (c["call"], since)).fetchone()[0] or ""
    finally:
        db.close()
    return n, last


def _overview_build():
    """Alle Teile der Übersicht rechnen; dauert es länger als 3 s, einmal je 10 min ins Protokoll, welcher Teil
    wie lange brauchte (zur Fehlersuche)."""
    t0 = time.time()
    tm = {}

    _ov_cache["part"] = "hits"

    def mark(name, _last=[t0]):
        n = time.time()
        tm[name] = round(n - _last[0], 2)
        _last[0] = n
        _ov_cache["part"] = "nach " + name                     # falls der nächste Teil hängt: wo
    if True:
        out = {"t": time.time()}
        try:                                                     # wie die Liste unter Gehört → Treffer
            # „Jetzt“ zeigt nur Treffer der letzten 3 h (1.8.127) – bei Dauerwache standen sonst 13 h alte da
            recent = (datetime.now(timezone.utc) - timedelta(hours=OV_HITS_H)).isoformat(timespec="seconds")
            out["hits"] = [{k: h.get(k) for k in ("id", "time", "band", "rf_hz", "mode", "snr_db", "protected", "watch", "sstv_call")}
                           for h in list_hits({"limit": 5}) if str(h.get("time") or "") >= recent]
        except Exception:
            out["hits"] = []
        try:                                                     # 1.8.194: auch was Live gerade dekodiert
            out["hits"] = _ov_merge_live(out["hits"], recent)
        except Exception:
            pass
        mark("hits")
        # Schwere Teile (Stationen 24 h, Logbuch, Überflüge, Ausbreitung) nur alle 2 min (1.8.128): auf dem Pi
        # brauchten sie 5–7 s – alle 15 s neu gerechnet war das rund ein halber Prozessorkern, die Dauerwache stockte.
        slow_due = not _ov_cache.get("slow") or time.time() - _ov_cache.get("slow_t", 0) >= OV_SLOW_S
        # 24-h-Grenze vor den schweren Teilen: MeshCore braucht sie jedes Mal (1.8.128 lag sie im schweren Block –
        # bei jedem schnellen Durchlauf NameError, die MeshCore-Kachel verschwand, 1.8.129)
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
        if slow_due:
            try:                                                     # nächste 3 Überflüge aller Amateurfunk-Satelliten (1.8.95)
                sp = sat_passes(others=True)
                nx = next_passes(3, sp)
                out["sat"] = {"preview": bool(sp.get("preview")), "next": nx, "pending": bool(sp.get("others_pending"))}
            except Exception:
                out["sat"] = None
            mark("sat")
            since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
            try:
                n, last = _ov_heard(since)
                try:                                             # gerade bei POTA/SOTA aktiv (1.8.102)
                    import xota as XO
                    if XO.config()["enabled"]:
                        for c in last:
                            x = XO.active(c["call"])
                            if x:
                                c["xota"] = {"prog": x["prog"], "ref": x["ref"]}
                except Exception:
                    pass
                out["heard"] = {"calls": n, "last": last}
            except Exception:
                out["heard"] = None
            mark("heard")
            try:                                                 # fürs Logbuch neu (Wavelog, 1.8.88)
                db = db_connect()
                try:
                    out["logbook"] = __import__("wavelog").new_heard(db, since, limit=10)   # so viele wie Stationen (1.8.144)
                finally:
                    db.close()
            except Exception:
                out["logbook"] = None
            mark("logbook")
        else:
            out.update({k: _ov_cache["slow"].get(k) for k in ("sat", "heard", "logbook")})
        try:
            ms = MESH.status()
            on = ms.get("state") == "connected"
            msgs = 0
            if on:
                db = MESH._db()
                MESH.ensure_tables(db)
                msgs = db.execute("SELECT COUNT(*) FROM mesh_msg WHERE time >= ?", (since,)).fetchone()[0]
                db.close()
            out["mesh"] = {"state": ms.get("state"), "messages": msgs, "packets_hour": ms.get("packets_hour", 0),
                           "nodes": ms.get("nodes_known", 0),
                           "last": [{k: n.get(k) for k in ("name", "type", "last_seen")} for n in MESH.nodes(limit=10)]
                           } if ms.get("state") in ("connected", "error") else None   # nur mit Node
        except Exception:
            out["mesh"] = None
        mark("mesh")
        if slow_due:
            try:
                out["prop"] = prop_now()                         # MUF, foF2, gehörte Spanne (1.8.113)
            except Exception:
                out["prop"] = None
            # Überflüge noch in Rechnung: beim nächsten Durchlauf (15 s) nochmal, nicht 2 min den halben Stand zeigen
            _ov_cache.update(slow={k: out.get(k) for k in ("sat", "heard", "logbook", "prop")},
                             slow_t=time.time() - (OV_SLOW_S if (out.get("sat") or {}).get("pending") else 0))
        else:
            out["prop"] = _ov_cache["slow"].get("prop")
        mark("prop")
        try:
            import notices as NT
            nl = NT.listing()
            act = [r for r in nl["items"] if r.get("active")]
            out["notices"] = {"open": nl["open"], "active": len(act), "worst": nl["worst"],
                              "top": [{"level": r.get("level"), "title": r.get("title"), "en": (r.get("en") or {}).get("title")}
                                      for r in act[:5]]}
        except Exception:
            out["notices"] = None
        mark("notices")
        _ov_cache.update(t=time.time(), data=out)
        took = time.time() - t0
        if took > 3 and time.time() - _ov_cache.get("slow_logged", 0) > 600:
            _ov_cache["slow_logged"] = time.time()
            APPLOG.log("INFO", "webapp", "overview_slow", seconds=round(took, 1), parts=tm)
        return out


_bk_now = {"running": False, "started": None, "done": None, "result": None, "error": None}


def backup_now_start(cfg):
    """„Jetzt sichern“ (1.8.95): im Hintergrund, nie zweimal gleichzeitig. Vorher lief es in der Anfrage – das
    Dashboard stand 1–2 min ohne Rückmeldung."""
    _bk_now.update(running=True, started=time.time(), done=None, result=None, error=None)

    def run():
        try:
            r = BK.run_auto(cfg, log=lambda m: APPLOG.log("INFO", "backup", "backup_now", detail=m))
            _bk_now["result"] = {"file": str(r.get("file", "")).split("/")[-1], "size": r.get("size"), "files": r.get("files")}
        except Exception as e:
            _bk_now["error"] = str(e)
            APPLOG.log("WARN", "backup", "backup_now_failed", error=str(e).split(" (", 1)[0][:200])
        finally:
            _bk_now.update(running=False, done=time.time())
    threading.Thread(target=run, daemon=True).start()


_bk_verify = {"running": False}


def backup_verify_state():
    """Probeprüfung der Sicherung (1.8.211) fürs Dashboard: letztes Ergebnis, ob gerade eine läuft (auch im
    Zeitplaner: dann ist die Sperre belegt), Fortschritt und wann die nächste fällig ist."""
    vs = BK.verify_state()
    out = {k: vs.get(k) for k in ("t", "kind", "name", "where", "files", "files_expected", "secrets", "created", "took_s",
                                  "problems", "error", "last_good", "last_checked", "db", "scratch")}
    running = _bk_verify["running"]
    if not running and BK.VERIFY_LOCK.exists():
        try:
            import fcntl as _fc
            with open(BK.VERIFY_LOCK, "a") as lk:
                try:
                    _fc.flock(lk, _fc.LOCK_EX | _fc.LOCK_NB)
                    _fc.flock(lk, _fc.LOCK_UN)
                except OSError:
                    running = True                      # der Zeitplaner prüft gerade
        except OSError:
            pass
    out["running"] = running
    if _bk_verify["running"]:
        out["progress"] = {k: BK.VERIFY_PROGRESS.get(k) for k in ("read", "total", "name")}
    lc = vs.get("last_checked")
    out["next"] = (float(lc) + BK.VERIFY_EVERY_S) if lc else None
    return out


def backup_verify_start():
    """„Jetzt probeweise prüfen“: im Hintergrund, nie zweimal gleichzeitig."""
    if backup_verify_state()["running"]:
        raise ValueError("Die Probeprüfung läuft gerade – bitte warten")
    cfg = BK.auto_cfg(read_json(SETTINGS, {}))
    if not cfg.get("dir"):
        raise ValueError("Erst ein Sicherungsziel wählen (Wohin sichern)")
    _bk_verify["running"] = True

    def run():
        try:
            r = BK.verify(cfg)
            if r.get("kind") != "busy":
                BK.verify_log(r, APPLOG.log)
        except Exception as e:
            APPLOG.log("WARN", "backup", "backup_verify_skipped", detail=f"{type(e).__name__}: {e}"[:300])
        finally:
            _bk_verify["running"] = False
    threading.Thread(target=run, daemon=True, name="backup-verify").start()


def backup_now_state():
    out = dict(_bk_now)
    if out["running"] and out["started"]:
        out["elapsed"] = round(time.time() - out["started"])
        out["progress"] = {k: v for k, v in BK.PROGRESS.items() if k != "t0"}   # packen/hochladen (1.8.118)
    return out


_sat_other = {"t": 0.0, "key": None, "data": [], "running": False}


def _other_passes(skip, st):
    """Überflüge der übrigen Satelliten (1.8.83): im Hintergrund gerechnet, 20 min gültig (Fenster 12 h zurück bis
    36 h voraus, gezeigt werden 24 h). Bis zur ersten Rechnung leer – die Liste kommt bei der nächsten Abfrage."""
    import satellites as SAT
    key = (tuple(sorted(skip)), st.get("my_locator", ""), json.dumps(SAT.sat_limits(st)))
    fresh = _sat_other["key"] == key and time.time() - _sat_other["t"] < 1200
    if not fresh and not _sat_other["running"] and st.get("my_locator"):
        _sat_other["running"] = True

        def run():
            try:
                t0 = time.time() - 12 * 3600
                data = SAT.other_passes(set(skip), st.get("my_locator", ""), t0, 48, settings=st)
                _sat_other.update(t=time.time(), key=key, data=data)
            except Exception as e:
                APPLOG.log("WARN", "webapp", "sat_other_failed", error=f"{type(e).__name__}: {e}")
            finally:
                _sat_other["running"] = False
        threading.Thread(target=run, daemon=True).start()
    now = time.time()
    # 1.8.131: auch nach einer Änderung (Horizont, Auswahl) die bisherige Rechnung zeigen, bis die neue fertig ist –
    # vorher war die Liste solange leer und die Übersicht zeigte mal alle, mal nur die gewählten Satelliten
    data = _sat_other["data"] or []
    if _sat_other["key"] and _sat_other["key"][0] != key[0]:
        data = [p for p in data if p.get("norad") not in skip]       # inzwischen gewählte nicht doppelt
    return [p for p in data if now - 12 * 3600 < p["los"] and p["aos"] < now + 24 * 3600], not fresh


_host_blocked = {}                                       # Name -> letzte Meldung (DNS-Rebinding, 1.8.218)
# Oberfläche gepackt und zwischengespeichert (1.8.219): je Datei einmal gepackt, solange sie sich nicht ändert
_GZ_CACHE = {}                                           # Pfad -> (mtime_ns, Größe, gepackte Bytes)
_GZ_INDEX = {"etag": None, "gz": None}
GZ_TYPES = (".js", ".css", ".html", ".svg", ".json", ".webmanifest", ".txt")
_tle_fetch = {"running": False, "result": None}
_tle_bg = {"running": False}


def _tle_refresh_bg():
    """Fällige Bahndaten (alle 12 h) im Hintergrund holen; die Überflüge rechnen solange mit den bisherigen und danach
    neu (1.8.216). Vorher holte die Abfrage selbst: Übersicht und Überflugliste warteten dann gut 20 s auf CelesTrak,
    und alle anderen Satellitenabfragen mit ihnen. Rückgabe True, wenn ein Abruf angestoßen wurde."""
    import satellites as SAT
    if _tle_bg["running"] or _tle_fetch["running"]:
        return False
    try:
        if not SAT.tles_due():
            return False
    except Exception:
        return False
    _tle_bg["running"] = True

    def run():
        try:
            SAT.load_tles()                                 # holt nur wenn fällig, nie parallel zum Scheduler
        except Exception as e:
            APPLOG.log("WARN", "webapp", "tle_refresh_failed", error=f"{type(e).__name__}: {e}"[:200])
        finally:
            _sat_cache["t"] = 0.0                           # Überflüge mit den neuen Bahndaten neu rechnen
            _tle_bg["running"] = False
    threading.Thread(target=run, daemon=True, name="tle_refresh").start()
    return True


def tle_fetch_now():
    """Knopf „Bahndaten jetzt holen“: im Hintergrund, nie zweimal gleichzeitig; danach Überflüge neu rechnen."""
    if _tle_fetch["running"]:
        return False

    def run():
        import satellites as SAT
        try:
            tles, d = SAT.load_tles(force=True)
            _tle_fetch["result"] = {"t": time.time(), "ok": bool(d.get("fetched") and time.time() - d["fetched"] < 300),
                                    "count": len(tles), "source": d.get("source", ""),
                                    "errors": "; ".join(f"{k}: {v}" for k, v in (d.get("errors") or {}).items())}
            APPLOG.log("INFO" if _tle_fetch["result"]["ok"] else "WARN", "webapp", "tle_fetch_now",
                       ok=_tle_fetch["result"]["ok"], count=len(tles), errors=_tle_fetch["result"]["errors"] or None)
        except Exception as e:
            _tle_fetch["result"] = {"t": time.time(), "ok": False, "count": 0, "errors": f"{type(e).__name__}: {e}"}
            APPLOG.log("WARN", "webapp", "tle_fetch_now", ok=False, errors=_tle_fetch["result"]["errors"])
        finally:
            _sat_cache["t"] = 0.0                          # Überflüge mit den neuen Bahndaten neu rechnen
            _tle_fetch["running"] = False
    _tle_fetch["running"] = True
    threading.Thread(target=run, daemon=True).start()
    return True


def _near_result(results, key, aos=None, los=None, tol_min=3):
    """Ergebnis eines Überflugs auch unter einem anderen Schlüssel finden (NORAD_Minute).
    Der Schlüssel entsteht aus der Aufgangszeit, wie der Scheduler sie gerade kennt: rechnet er den
    Plan während eines laufenden Überflugs neu, beginnt der Überflug für ihn „jetzt“ – das Ergebnis
    steht dann z. B. unter 13:49 statt unter 13:42. Neue Bahndaten verschieben die Zeit ebenfalls.
    Deshalb: gleicher Satellit und Schlüsselzeit innerhalb des Überflugs (oder ±3 min)."""
    try:
        norad, minute = key.rsplit("_", 1)
        minute = int(minute)
    except ValueError:
        return None
    lo, hi = minute - tol_min, minute + tol_min
    if aos and los:
        lo, hi = min(lo, int(aos // 60) - tol_min), max(hi, int(los // 60))
    best = None
    for k, v in results.items():
        try:
            n2, m2 = k.rsplit("_", 1)
            m2 = int(m2)
        except ValueError:
            continue
        if n2 == norad and lo <= m2 <= hi:
            d = abs(m2 - minute)
            # ein fertiges Ergebnis schlägt ein abgebrochenes, sonst das zeitlich nächste
            rank = (0 if v.get("state") == "done" else 1, d)
            if best is None or rank < best[0]:
                best = (rank, v)
    return best[1] if best else None


def _gain_value(v):
    """Verstärkung für rtl_sdr: 0 = automatisch, sonst 0…49,6 dB."""
    g = float(v)
    return 0 if g <= 0 else max(0.9, min(49.6, g))


def live_device_for(freq, settings=None):
    """Gerät nach der Frequenz: erst das Funkgerät (wenn angehakt), sonst nach der gemeinsamen Regel (bin/receivers.py,
    1.8.277) – PMSDR oder Stick, können beide, das mit der passenden Antenne. ValueError, wenn keiner sie empfängt."""
    import receivers as RX
    import trx as TRX
    # 1.8.228: aus der Einstellungsdatei – load_settings() liefert eine Auswahl ohne „trx“, darum griff der Haken
    # „Live über das Funkgerät“ in 1.8.227 beim Start aus dem Dashboard nie
    t = TRX.cfg(settings if (settings and "trx" in settings) else read_json(SETTINGS, {}))
    if t["enabled"] and t.get("rx") and t.get("audio") and 30_000 <= freq < TRX.RX_MAX_HZ:
        return "trx"                                 # Haken „Live über das Funkgerät“ (1.8.227)
    hw = DEV.detect_hardware()
    import sdrcaps as SC
    main = STK.effective_main()
    rtl_hf, rtl_hf_why = SC.hf_ok(main) if hw["rtlsdr"]["present"] else (False, "kein Stick angesteckt")
    dev = RX.pick(freq, hw, rtl_hf, use="live")
    if dev:
        return dev
    if freq < 24_000_000:
        raise ValueError(f"Unter 24 MHz braucht es die PMSDR oder einen Stick mit Kurzwelle – {rtl_hf_why}")
    if freq > 60_000_000 and not hw["rtlsdr"]["present"]:
        raise ValueError("Über 60 MHz braucht es einen RTL-SDR-Stick – keiner angesteckt")
    return "rtlsdr"


LIVE_F_MIN, LIVE_F_MAX = 100_000, 2_000_000_000          # Empfangsbereich Live: Kurzwelle bis 1,8 GHz (Stick)


def live_freq_check(f):
    """Tippfehler abfangen, bevor ein Gerät umgestimmt wird (1.8.197: „7165“ war als 7165 MHz angekommen)."""
    f = int(float(f))
    if not LIVE_F_MIN <= f <= LIVE_F_MAX:
        raise ValueError(f"{f / 1e6:g} MHz liegt außerhalb des Empfangsbereichs (0,1–2000 MHz)")
    return f


def live_start(data, log_fail=True, if_idle=False):
    """if_idle (Dauerwache, 1.8.216): nur starten, wenn kein Live läuft – sonst None und nichts ändern."""
    global _live
    if data.get("freq_hz") is not None:
        live_freq_check(data["freq_hz"])                     # vor allem anderen: ein Tippfehler beendet Live nicht
    with _live_lock:
        if if_idle and _live and _live.running:
            # 1.8.216: die Wache sah Live gerade aus, weil du es in dem Moment selbst neu gestartet hast (dabei ist
            # es etwa 1 s aus) – vorher startete sie danach auf ihrer Frequenz neu und überschrieb deine Wahl
            return None
        settings = load_settings()
        freq = int(float(data.get("freq_hz", 145500000)))
        device = data.get("device") or live_device_for(freq, settings)
        if device == "trx" and _beacon_wants("trx"):  # Bakenrunde (1.8.242)
            raise ValueError("Gerade läuft die Bakenrunde (bis " + time.strftime("%H:%M", time.localtime(_beacon["end"] or time.time()))
                             + ") – danach ist das Funkgerät wieder frei")
        if device == "rtlsdr" and _beacon_wants("rtlsdr"):  # Bakenrunde mit dem Stick (1.8.243)
            raise ValueError("Gerade läuft die Bakenrunde mit dem Stick (bis " + time.strftime("%H:%M", time.localtime(_beacon["end"] or time.time()))
                             + ") – danach ist er wieder frei")
        if device != "trx":                          # 1.8.229: das Funkgerät braucht weder Stick noch PMSDR
            if scan_running() and data.get("stop_scan"):
                stop_scan_or_pass()
                for _ in range(40):                  # bis der Stick frei ist (Scan beendet sich, Überflug gibt frei)
                    if not scan_running():
                        break
                    time.sleep(0.5)
            if scan_running():
                raise ValueError("Gerade läuft ein Scan – bitte warten oder abbrechen lassen")
            _bg_free(device, "Live")                 # Hintergrund-Suche des Pools gibt das Gerät her
        if _live:                                    # auch eine von selbst beendete Sitzung ganz wegräumen (1.8.212)
            _live.stop()
        mode = str(data.get("mode", "nfm"))
        if mode not in ("nfm", "wfm", "am", "usb", "lsb"):
            mode = "nfm"
        retuned = None
        if not data.get("seek"):
            import live_decode as LDK
            fix = LDK.utility_dial(freq, mode, _live_dec_kind[0])       # RTTY/NAVTEX/Wetterfax: 1,5/1,9 kHz tiefer (1.8.157)
            if fix:
                retuned = {"from": freq, "to": fix[0], "kind": fix[1]}
                freq = fix[0]
            check_not_restricted(freq)
        scan = None
        if data.get("seek") in ("up", "down"):
            thr = float(data.get("squelch_db", 0) or 0)
            scan = {"kind": "seek", "name": "Suchlauf " + ("▲" if data["seek"] == "up" else "▼"),
                    "dir": 1 if data["seek"] == "up" else -1,
                    "step": int(float(data.get("step_hz", 12500))),
                    "threshold_db": thr if thr > 0 else 10.0, "hold_s": float(data.get("hold_s", 3)),
                    "blocked": restricted_ranges()}
            if device != "rtlsdr":           # PMSDR: im Band der Startfrequenz bleiben
                for b in bandplan():
                    if b.get("device") == "pmsdr" and b["start_hz"] <= freq <= b["stop_hz"]:
                        scan["band_lo"], scan["band_hi"] = b["start_hz"], b["stop_hz"]
                        break
        elif data.get("preset"):
            for p in live_presets():
                if p["id"] == data["preset"]:
                    scan = {"name": p["name"], "channels_hz": p["channels_hz"],
                            "threshold_db": float(data.get("threshold_db", 12)), "hold_s": float(data.get("hold_s", 3))}
                    mode = p["mode"]
                    freq = p["channels_hz"][0]
        # beim Suchlauf keine rtl_fm-Rauschsperre: der Regler dient dort als Suchlauf-Schwelle
        sq = 0.0 if (scan and scan.get("kind") == "seek") else float(data.get("squelch_db", 0))
        if device == "trx":
            import trx as TRX
            t = TRX.cfg(read_json(SETTINGS, {}))                  # nicht load_settings(): dort fehlt „trx“ (1.8.228)
            if not (t["enabled"] and t.get("audio")):
                raise ValueError("Funkgerät nicht eingerichtet – System → Geräte → Funkgerät")
            if not 30_000 <= freq < TRX.RX_MAX_HZ:
                raise ValueError("Über das Funkgerät nur 30 kHz bis 56 MHz")
            if mode == "wfm":
                mode = "nfm"
            scan = None
        _live = LIVE.LiveSession(scanner_config(), device, freq, mode, sq, scan)
        _live.dec.device = device if device in ("pmsdr", "rtlsdr") else None      # Antenne am benutzten Empfänger (1.8.277)
        if device == "trx":
            _live.trx_cfg = t
        _live.dec.set_kind(_live_dec_kind[0])                 # gewählter Live-Dekoder bleibt über Neustarts
        g0 = (live_state().get("agc") or {}).get(_agc_key(freq))
        if g0:
            _live._agc_gain = float(g0)                      # dort anfangen, wo die Regelung zuletzt stand
        if data.get("gain") not in (None, ""):
            _live.gain = _gain_value(data.get("gain"))
        _live.start()
        APPLOG.log("INFO", "live", "start", device=device, freq_hz=freq, mode=mode, scan=scan["name"] if scan else None)
        if not scan:
            live_state_update({"freq_hz": freq, "mode": mode, "step_hz": data.get("step_hz")}, force=True)
        time.sleep(0.8)
        st = _live.status()
        if not _live.running or st["text"].startswith("Fehler") or "beendet" in st["text"] or "nicht angesteckt" in st["text"]:
            msg = st["text"]
            _live.stop()
            _live = None
            if log_fail:
                APPLOG.log("ERROR", "live", "start_failed", error=msg)
            raise ValueError(msg)
        if retuned:
            st = dict(st, retuned=retuned)
            APPLOG.log("INFO", "live", "live_retuned", kind=retuned["kind"], from_hz=retuned["from"], to_hz=retuned["to"])
        return st


# ---------------------------------------------------------------- FT8-Ansicht (Empfang → FT8, 1.8.294)
def ft8_attach(band, proto):
    """FT8-Ansicht an den laufenden Live-Empfang hängen: Dekoder fest auf FT8/FT4, Meldungen und Wasserfall sammeln."""
    import ft8view as FV
    st = read_json(SETTINGS, {})
    with _live_lock:
        if not (_live and _live.running):
            return None
        _live.dec.set_kind(proto)
        _live.dec.view = FV.View(band, proto, st.get("my_call"), st.get("my_locator"))
        return _live.dec.view


def _ft8_of(L):
    v = getattr(getattr(L, "dec", None), "view", None)
    return [v.band, v.proto] if v is not None else None


def ft8_start(data):
    import ft8view as FV
    band, proto = str(data.get("band") or ""), str(data.get("proto") or "ft8")
    if proto not in FV.PROTOS:
        raise ValueError("Betriebsart: FT8 oder FT4")
    f = FV.dial(band, proto)
    pool_manual(f, "usb")                                        # wie Live von Hand: Frequenzpool und Automatik enden
    auto_manual(f)
    d = {"freq_hz": f, "mode": "usb", "squelch_db": 0, "stop_scan": bool(data.get("stop_scan"))}
    watch_keep(live_start(d), d)
    ft8_attach(band, proto)
    live_state()["ft8"] = {"band": band, "proto": proto}
    _live_state["dirty"] = True
    _live_state_write()
    APPLOG.log("INFO", "live", "ft8_start", band=band, mode=proto, freq_hz=f, device=getattr(_live, "device", None))
    return ft8_status()


_ft8_dev = {"t": 0.0, "v": []}


def _ft8_bands():
    """[Band, Frequenz FT8, Frequenz FT4 oder None, Empfänger oder None] – womit das Band gerade zu hören wäre."""
    import ft8view as FV
    if time.time() - _ft8_dev["t"] > 30:
        v = []
        for b, f8, f4 in FV.BANDS:
            try:
                dev = live_device_for(f8)
            except Exception:
                dev = None
            v.append([b, f8, f4, dev])
        _ft8_dev.update(t=time.time(), v=v)
    return _ft8_dev["v"]


def ft8_status(since=0, wf=0, sid=None):
    """Stand der FT8-Ansicht. Ohne sie: was Live gerade tut, damit die Seite es sagen kann."""
    import ft8view as FV
    import jt9dec as JT
    out = {"on": False, "bands": _ft8_bands(), "last": live_state().get("ft8") or None}
    L = _live
    if L and L.running:
        out["live"] = {"device": L.device, "freq_hz": int(L.active_hz or L.freq_hz), "mode": L.mode, "text": L.status_text,
                       "level_db": round(L.level_db, 1), "clip_pct": getattr(L, "clip_pct", None), "stall": L._stall["n"] or None}
        v = L.dec.view
        if v is not None:
            if abs(L.freq_hz - FV.dial(v.band, v.proto)) > 5 or L.mode != "usb" or L.dec.kind != v.proto:
                L.dec.view = None                                # in Live umgestimmt oder anderer Dekoder: Ansicht endet
                if L.dec.kind == v.proto:
                    L.dec.set_kind(_live_dec_kind[0])
            else:
                return dict(out, on=True, note=L.dec.note, **v.status(since, wf, sid))
    elif _watch.get("resume") and _watch["resume"].get("ft8"):
        out["paused"] = {"why": _watch.get("why") or ""}
    out["jt9"] = JT.state()
    return out


def live_stop(keep_watch=False):
    global _live
    _watch["resume"] = None                                  # während einer Pause gestoppt: nicht wieder anfangen
    if not keep_watch and _watch_cfg():
        try:
            watch_set(False)
        except Exception:
            pass
    with _live_lock:
        if _live:
            live_state_update({"freq_hz": int(_live.active_hz or _live.freq_hz), "mode": _live.mode}, force=True)
            _live.stop()
            _live = None
            APPLOG.log("INFO", "live", "stop")

    def _trim():                                       # Puffer des Live-Empfangs gleich zurückgeben
        time.sleep(5)
        try:
            import ctypes
            import gc
            gc.collect()
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass
    threading.Thread(target=_trim, daemon=True).start()
    return {"active": False}


# Letzte Live-Frequenz, Betriebsart, Raster und „Zuletzt gehört“ auf dem Pi – gilt für jeden Browser.
# Geschrieben höchstens alle 10 s (Abstimmen schickt viele kleine Änderungen; die SD-Karte soll es nicht merken)
LIVE_STATE = BASE / "data" / "live_state.json"
_live_state = {"data": None, "dirty": False, "written": 0.0}


def live_state():
    if _live_state["data"] is None:
        _live_state["data"] = read_json(LIVE_STATE, {}) or {}
    return _live_state["data"]


def live_state_update(upd, force=False):
    d = live_state()
    clean = {}
    if upd.get("freq_hz"):
        clean["freq_hz"] = int(float(upd["freq_hz"]))
    if upd.get("mode") in ("nfm", "wfm", "am", "usb", "lsb"):
        clean["mode"] = upd["mode"]
    if upd.get("step_hz"):
        clean["step_hz"] = int(float(upd["step_hz"]))
    if isinstance(upd.get("agc"), dict):                    # eingeregelte Verstärkung je 10-MHz-Bereich
        clean["agc"] = {str(k)[:6]: float(v) for k, v in upd["agc"].items() if isinstance(v, (int, float))}
    if isinstance(upd.get("history"), list):
        clean["history"] = [{"f": int(x.get("f", 0)), "m": str(x.get("m", ""))[:4], "name": str(x.get("name") or "")[:40],
                             "t": int(x.get("t") or 0)}
                            for x in upd["history"][:30] if isinstance(x, dict) and x.get("f")]
    if not clean:
        return d
    d.update(clean)
    _live_state["dirty"] = True
    if force or time.time() - _live_state["written"] >= 10:
        _live_state_write()
    elif not _live_state.get("timer"):                     # spätestens nach 10 s schreiben
        t = threading.Timer(10.0, _live_state_write)
        t.daemon = True
        _live_state["timer"] = t
        t.start()
    return d


def _live_state_write():
    _live_state["timer"] = None
    if not _live_state["dirty"]:
        return
    try:
        write_json(LIVE_STATE, live_state())
        _live_state.update(dirty=False, written=time.time())
    except Exception:
        pass


# ------------------------------------------------------------------ HTTP

class DeferredOut:
    """Schreibziel, das die Kopfzeilen der Antwort erst schickt, wenn genug Daten da sind (oder am Ende) –
    für Downloads, deren Inhalt erst vorbereitet wird (1.8.123). Bis dahin liegen höchstens LIMIT Bytes im Speicher."""
    LIMIT = 64 * 1024

    def __init__(self, raw, head):
        self.raw, self.head, self.buf, self.started = raw, head, bytearray(), False

    def write(self, b):
        if self.started:
            return self.raw.write(b)
        self.buf += b
        if len(self.buf) >= self.LIMIT:
            self.flush()
        return len(b)

    def flush(self):
        if not self.started:
            self.started = True
            self.head()
            if self.buf:
                self.raw.write(bytes(self.buf))
            self.buf = bytearray()
        try:
            self.raw.flush()
        except (AttributeError, OSError):
            pass


class Handler(BaseHTTPRequestHandler):
    server_version = "PMSDR/2"

    def parse_request(self):                         # laufende Anfrage für mem_watch_loop merken (nur Pfad)
        ok = super().parse_request()
        if ok:
            _INFLIGHT[threading.get_ident()] = (self.command, urlparse(self.path).path)
        return ok

    def handle_one_request(self):
        try:
            super().handle_one_request()
        finally:
            _INFLIGHT.pop(threading.get_ident(), None)

    def log_request(self, code="-", size="-"):
        # Zugriffsprotokoll nur für Fehler (ab 400): jede erfolgreiche Anfrage des Dashboards landete sonst als
        # Zeile im Systemjournal (gut 2.000 Zeilen pro Stunde, Schreiblast auf der Speicherkarte)
        try:
            c = int(getattr(code, "value", code))
        except (TypeError, ValueError):
            c = 0
        if c >= 400:
            self.log_message('"%s" %s %s', self.requestline, str(c), str(size))

    def log_message(self, fmt, *args):  # ruhig bleiben
        if any(x in (args[0] if args else "") for x in ("/api/status", "/api/system/live")):
            return
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def end_headers(self):
        # 1.8.218: fremde Seiten dürfen das Dashboard nicht einbetten (sonst ließe es sich unsichtbar über eine andere
        # Seite legen und man klickte, ohne es zu merken, auf seine Knöpfe); Dateien nur als das, was sie sind
        for k, v in AUTH.SECURITY_HEADERS:
            self.send_header(k, v)
        super().end_headers()

    # ---- Antworten
    # ---------------- Zugangsschutz (bin/auth.py)
    PUBLIC = ("/login", "/api/login", "/favicon.ico")

    def proxied(self):
        return AUTH.proxied(self.client_address[0], self.headers)

    def client_ip(self):
        return AUTH.request_ip(self.client_address[0], self.headers)

    def foreign_origin(self):
        """Kommt die Anfrage von einer fremden Webseite? Ohne diese Prüfung könnte jede Seite, die man im Browser
        öffnet, heimlich Befehle an den Pi schicken (Einstellungen, WLAN, Neustart, Update) – ohne Passwort oder
        aus einem „vertrauenswürdigen“ Netz sogar ohne Anmeldung. Browser schicken bei solchen Anfragen Origin
        (bzw. Sec-Fetch-Site) mit; Skripte und curl schicken nichts und bleiben erlaubt."""
        o = self.headers.get("Origin")
        if o:
            if o == "null":
                return o
            host = (self.headers.get("Host") or "").strip().lower()
            fwd = (self.headers.get("X-Forwarded-Host") or "").split(",")[-1].strip().lower() if self.proxied() else ""
            return None if urlparse(o).netloc.lower() in (host, fwd) or (fwd and urlparse(o).hostname == fwd) else o
        sfs = (self.headers.get("Sec-Fetch-Site") or "").lower()
        return sfs if sfs in ("cross-site", "same-site") else None

    def host_ok(self, path):
        """Schutz gegen DNS-Rebinding (1.8.218, bin/auth.py): nur unter bekannten Namen antworten. Über einen Proxy auf
        dem Pi gilt der Name, den der Proxy bedient – den hat der Betreiber selbst eingerichtet. False = abgewiesen."""
        if self.proxied() or AUTH.host_allowed(self.headers.get("Host")):
            return True
        h = AUTH.host_name(self.headers.get("Host"))[:80]
        now = time.time()
        if now - _host_blocked.get(h, 0) > 3600:                 # je Name höchstens stündlich ins Protokoll
            if len(_host_blocked) > 200:
                _host_blocked.clear()
            _host_blocked[h] = now
            APPLOG.log("WARN", "webapp", "host_blocked", host=h, ip=self.client_ip(), path=path[:80])
        if path.startswith("/api/"):
            self.send_json({"ok": False, "error": AUTH.HOST_BLOCKED_TEXT}, 403)
        else:
            body = ("<!doctype html><meta charset=utf-8><title>Hesperos DX</title><h1>Hesperos DX</h1><p>"
                    + AUTH.HOST_BLOCKED_TEXT + "</p>").encode("utf-8")
            try:
                self.send_response(403)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                self.close_connection = True
        return False

    def gate(self, path):
        """True = weiter. Sonst ist die Antwort schon geschickt (Umleitung bzw. 401)."""
        if path in self.PUBLIC or path.startswith("/static/"):
            return True
        if AUTH.allowed(self.client_ip(), self.headers.get("Cookie")):
            return True
        if path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_json({"ok": False, "error": "Anmeldung nötig", "login": True}, 401)
        return False

    def set_session_cookie(self):
        val, age = AUTH.new_session()
        self._cookie = f"{AUTH.COOKIE}={val}; Max-Age={age}; Path=/; HttpOnly; SameSite=Strict"

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            if getattr(self, "_cookie", None):
                self.send_header("Set-Cookie", self._cookie)
                self._cookie = None
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:                          # Gegenstelle weg (Handy aus dem WLAN, Tab zu): nichts mehr zu sagen –
            self.close_connection = True         # vorher ein langer Fehlerblock im Systemjournal (1.8.212)

    def accepts_gzip(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "").lower()

    def not_modified(self, tag):
        """Kennt der Browser diesen Stand schon (If-None-Match)? Dann 304 ohne Inhalt."""
        inm = [x.strip() for x in (self.headers.get("If-None-Match") or "").split(",")]
        if tag not in inm and "*" not in inm:
            return False
        self.send_response(304)
        self.send_header("ETag", tag)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Vary", "Accept-Encoding")
        self.end_headers()
        return True

    def send_body(self, body, ctype, tag, gz):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # no-cache = behalten, aber vor jeder Benutzung nachfragen: nach einem Update kommt sofort der neue Stand
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", tag)
        self.send_header("Vary", "Accept-Encoding")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, path):
        """Datei der Oberfläche (1.8.219): gepackt, wenn der Browser es kann (app.js 638 → 197 KB), und mit ETag –
        der Browser behält sie und fragt nur nach, ob sie sich geändert hat. Vorher gingen bei jedem Öffnen 1,2 MB
        ungepackt und ohne Zwischenspeicher über die Leitung (unterwegs mit 4 Mbit/s 2,6 s, jedes Mal)."""
        path = Path(path)
        try:
            st = path.stat()
            if not path.is_file():
                raise FileNotFoundError
        except OSError:
            return self.send_json({"ok": False, "error": "Datei nicht gefunden"}, 404)
        if st.st_size > 4 << 20:                         # nie ganz einlesen (1.8.110): stückweise wie bisher
            return self.send_file(path, cache=False)
        gz = self.accepts_gzip() and path.suffix.lower() in GZ_TYPES and st.st_size > 1024
        tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}{"-gz" if gz else ""}"'
        if self.not_modified(tag):
            return
        if gz:
            c = _GZ_CACHE.get(str(path))
            if c and c[0] == st.st_mtime_ns and c[1] == st.st_size:
                body = c[2]
            else:
                import gzip
                body = gzip.compress(path.read_bytes(), compresslevel=6, mtime=0)
                _GZ_CACHE[str(path)] = (st.st_mtime_ns, st.st_size, body)
        else:
            body = path.read_bytes()
        self.send_body(body, mimetypes.guess_type(str(path))[0] or "application/octet-stream", tag, gz)

    def send_file(self, path, download_name=None, cache=True):
        path = Path(path)
        if not path.is_file():
            self.send_json({"ok": False, "error": "Datei nicht gefunden"}, 404)
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        # stückweise senden statt ganz einlesen (1.8.110): große Aufnahmen und Sicherungen lagen sonst
        # vollständig im Speicher des Webservers – Spitzen von einigen 100 MB, der Pi lagerte aus
        try:
            fh = path.open("rb")
            size = os.fstat(fh.fileno()).st_size
        except OSError:
            self.send_json({"ok": False, "error": "Datei nicht lesbar"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        with fh:
            left = size                                  # nie mehr als angekündigt (Datei wächst evtl. noch)
            while left > 0:
                chunk = fh.read(min(256 * 1024, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw or b"{}")
        except Exception:
            return {}

    # ---- GET
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            if not self.host_ok(path):
                return
            if not self.gate(path):
                return
            if path == "/login":
                return self.send_static(WEB / "login.html")
            if path == "/api/auth":
                st = AUTH.status()
                return self.send_json(dict(st, trusted_here=AUTH.trusted(self.client_ip()),
                                           logged_in=AUTH.valid_session(self.headers.get("Cookie")), ip=self.client_ip()))
            if path in ("/", "/index.html"):
                # Sprache der Oberfläche auf dem Pi gespeichert (gilt für jeden Browser, übersteht auch das
                # Löschen der Browserdaten) – i18n.js liest sie aus diesem Meta-Tag, bevor es übersetzt
                html = (WEB / "index.html").read_text(encoding="utf-8")
                ui = load_settings().get("ui_lang")
                if ui in ("de", "en"):
                    html = html.replace("<head>", f'<head>\n  <meta name="hsp-lang" content="{ui}">', 1)
                ver = (BASE / "VERSION").read_text().strip() if (BASE / "VERSION").exists() else ""
                import station as STN
                _st = load_settings()
                if STN.custom(_st):                      # eigener Stationsname im Browser-Tab, sonst Name + Unterzeile
                    _sn = STN.name(_st)
                    html = html.replace("<title>Hesperos DX · Ham Radio Watch</title>",
                                        f"<title>{_sn.replace('<', '').replace('&', '')} · Hesperos DX</title>", 1)
                html = html.replace("<head>", f'<head>\n  <meta name="hsp-version" content="{ver}">', 1)
                try:                                     # Einstellungen der Oberfläche je Profil (web/prefs.js)
                    import uiprefs as UIP
                    html = html.replace('<script src="/static/prefs.js"', UIP.script_tag() + '\n<script src="/static/prefs.js"', 1)
                except Exception as e:
                    APPLOG.log("WARN", "webapp", "ui_prefs_failed", error=f"{type(e).__name__}: {e}")
                data = html.encode("utf-8")
                # 1.8.219: gepackt und mit ETag über den Inhalt (Sprache, Version, Einstellungen der Oberfläche
                # stecken darin – ändert sich etwas, gibt es einen neuen Stand)
                import hashlib
                gz = self.accepts_gzip()
                tag = '"' + hashlib.sha1(data).hexdigest()[:20] + ('-gz"' if gz else '"')
                if self.not_modified(tag):
                    return
                if gz:
                    if _GZ_INDEX["etag"] != tag:
                        import gzip
                        _GZ_INDEX.update(etag=tag, gz=gzip.compress(data, compresslevel=6, mtime=0))
                    data = _GZ_INDEX["gz"]
                self.send_body(data, "text/html; charset=utf-8", tag, gz)
                return
            if path == "/favicon.ico":                   # klassisches Symbol im Browser-Tab (für Browser ohne SVG)
                return self.send_file(WEB / "favicon.ico", cache=False)
            if path.startswith("/static/"):
                name = Path(path[len("/static/"):]).name
                return self.send_static(WEB / name)
            if path.startswith("/files/"):
                name = Path(path[len("/files/"):]).name
                return self.send_file(REPORTS / name, download_name=name if qs.get("dl") else None)
            if path == "/api/status":
                st_ = load_status()
                # Version, mit der dieser Webserver gestartet ist (1.8.146) – nicht die Datei: nach dem Einspielen
                # liegt die neue VERSION schon da, während noch der alte Server läuft; lud die Seite dann neu, kam
                # sie mitten im Neustart ohne Stylesheet und Skript an
                if RUN_VERSION:
                    st_["version"] = RUN_VERSION
                st_["mesh_board"] = MESH.board_latest()      # neuer Beitrag am schwarzen Brett → Hervorhebung/Hinweis
                try:
                    import powerhold as PH
                    st_["hold"] = PH.active()
                    st_["after_power_loss"] = PH.mode()
                except Exception:
                    pass
                return self.send_json(st_)
            if path == "/api/sat/passes":
                return self.send_json(sat_passes(others=qs.get("others") == "1"))
            if path == "/api/sat/track":
                # Bahn eines Überflugs für die Himmelsansicht und die Karte (🛰 in der Überflugliste)
                import satellites as SAT
                norad, aos, los = int(qs.get("norad", 0)), float(qs.get("aos", 0)), float(qs.get("los", 0))
                if not norad or not aos or los <= aos or los - aos > 3 * 3600:
                    raise ValueError("norad, aos und los angeben")
                return self.send_json(SAT.track(norad, aos, los, load_settings().get("my_locator", "")))
            if path == "/api/settings":
                return self.send_json(load_settings())
            if path == "/api/bandplan":
                return self.send_json({"bands": bandplan(), "modes": MODE_LABELS})
            if path == "/api/hit/sat":
                return self.send_json(hit_sat_info(qs.get("peak_id", 0)))
            if path == "/api/scan/decodes":                  # Dekodierungen aus dem Scan (1.8.169)
                return self.send_json({"items": scan_decodes()})
            if path == "/api/mesh/reach":                     # Reichweite des Companions (1.8.193)
                try:
                    days = int(qs.get("days", 7))
                except ValueError:
                    days = 7
                days = days if days in (1, 7, 30) else 7
                r = MESH.reach(days)
                home = _bot_home(read_json(SETTINGS, {}))
                import math
                for x in r["nodes"]:
                    if home and x["lat"] is not None:
                        rr = math.pi / 180
                        c = math.sin(home[0] * rr) * math.sin(x["lat"] * rr) + math.cos(home[0] * rr) * math.cos(x["lat"] * rr) * math.cos((x["lon"] - home[1]) * rr)
                        x["km"] = round(6371 * math.acos(max(-1.0, min(1.0, c))), 3)
                    else:
                        x["km"] = None
                r["home"] = [round(home[0], 5), round(home[1], 5)] if home else None
                r["home_src"] = home[2] if home else None
                return self.send_json(r)
            if path == "/api/mesh/regions":                   # gefundene Regionen (nur Datenbank, für den Room-Server)
                return self.send_json({"ok": True, **MESH.region_summary()})
            if path == "/api/mesh/scope":                     # Region (Scope): aktuell, gefunden, Suche (1.8.186)
                return self.send_json(mesh_scope_info())
            if path == "/api/sat/live":                       # Dekodieren während des Überflugs (1.8.185), RAM
                import pass_live as PL
                st = PL.read() or {}
                if not st.get("active") and (time.time() - float(st.get("ended") or 0)) > 3600:
                    st = {}                                   # eine Stunde nach dem Überflug nicht mehr zeigen
                return self.send_json({"live": st or None})
            if path == "/api/sat/live/img":                   # Vorschaubild aus dem RAM-Ordner (nur pass_sstv_*.png)
                import re as _re
                import pass_live as PL
                nm = str(qs.get("f", ""))
                if not _re.fullmatch(r"pass_sstv_[A-Za-z0-9_]+\.png", nm):
                    return self.send_json({"ok": False, "error": "Nicht gefunden"}, 404)
                p = Path(PL.STATE).parent / nm
                if not p.exists():
                    return self.send_json({"ok": False, "error": "Nicht gefunden"}, 404)
                return self.send_file(p, cache=False)
            if path == "/api/hits":
                lf, lt, lr = last_run_window()
                hits, total = list_hits(qs, with_total=True)
                return self.send_json({"hits": hits, "total": total, "server_time": now_iso(),
                                       "last_run": {"from": lf, "to": lt if lt != "9999" else None,
                                                    "status": (lr or {}).get("status")} if lf else None})
            if path == "/api/xota":                            # Stand der Aktivierungen und Karte „Parks & Gipfel“
                import xota as XO
                import afutools as AFT
                near = AFT.xota_cached() if AFT._on("xota") else {}
                return self.send_json({"status": XO.status(), "spots": XO.map_spots() if XO.config()["enabled"] else [],
                                       "refs": near.get("refs") or [], "near_error": near.get("error"),
                                       "attribution": near.get("attribution")})
            if path == "/api/afutools/calendar":           # Contest- und DX-Kalender (afu.tools, zwischengespeichert)
                return self.send_json(__import__("afutools").calendar_view())
            if path == "/api/tropo":                       # Überreichweiten auf UKW (Open-Meteo, zwischengespeichert, 1.8.291)
                return self.send_json(__import__("tropo").view())
            if path == "/api/afutools/wx":                 # Funkwetter (afu.tools, zwischengespeichert)
                return self.send_json(__import__("afutools").wx())
            if path == "/api/afutools/repeaters":          # Relais in der Nähe (afu.tools, zwischengespeichert)
                import afutools as AFT
                d = AFT.repeaters()
                own = {int(f.get("freq_hz", 0)) for f in read_json(SETTINGS, {}).get("own_frequencies") or []}
                plan = bandplan()
                for r in d["repeaters"]:
                    r["own"] = any(abs(r["out_hz"] - o) <= AFT.MATCH_HZ for o in own)
                    r["in_band"] = next((b["name"] for b in plan if not b.get("eibi") and b["start_hz"] <= r["out_hz"] <= b["stop_hz"]), None)
                    r["los"] = AFT.los_for(r)                       # Sichtlinie (1.8.71), ohne Geländeschnitt
                if AFT._on("los"):
                    d["los"] = dict(AFT.los_progress(), attribution=AFT.los_attribution(), precise=bool(AFT.los_conf()["precise"]),
                                    height=AFT.los_conf()["height"], rep_height=AFT.REP_HEIGHT_M)
                return self.send_json(d)
            if path == "/api/afutools/los":                 # Geländeschnitt zu einem Relais (1.8.71)
                import afutools as AFT
                try:
                    hz = int(qs.get("out_hz", 0))
                except ValueError:
                    hz = 0
                r = next((x for x in AFT.cached().get("repeaters") or [] if x["call"] == qs.get("call") and x["out_hz"] == hz), None)
                return self.send_json({"los": AFT.los_for(r, full=True) if r else None, "call": qs.get("call"),
                                       "attribution": AFT.los_attribution()})
            if path == "/api/runs":
                return self.send_json(list_runs(max(1, min(int(qs.get("limit", 25)), 500)),
                                                max(0, int(qs.get("offset", 0)))))
            if path == "/api/scan-estimate":
                return self.send_json(scan_estimate() or {})
            if path == "/api/station":
                return self.send_json(station_detail(qs.get("call", ""), max(1, min(int(qs.get("limit", 200)), 1000)),
                                                     max(0, int(qs.get("offset", 0)))))
            if path == "/api/mesh/search":                       # Node-Suche (1.8.154): Name oder Schlüsselanfang
                st = read_json(SETTINGS, {})
                mine = {c["key"] for c in mesh_contacts(st)}
                q = parse_qs(urlparse(self.path).query).get("q", [""])[0]
                return self.send_json({"nodes": [dict(n, contact=n["key"] in mine) for n in MESH.node_search(q)],
                                       "contacts": mesh_contacts(st)})
            if path == "/api/mesh/route":                        # Funkwege für die Karte (1.8.155)
                qq = parse_qs(urlparse(self.path).query)
                try:
                    nn = int(qq.get("n", ["1"])[0])
                except ValueError:
                    nn = 1
                home = _bot_home(read_json(SETTINGS, {}))
                nr = MESH.node_row(qq.get("key", [""])[0]) if len(qq.get("key", [""])[0]) >= 8 else None
                node = ({"key": nr["key"][:12], "name": nr["name"], "type": MESH.NODE_TYPES.get(nr["type"], str(nr["type"])),
                         "lat": nr["lat"], "lon": nr["lon"]} if nr and nr.get("lat") is not None else None)   # auch nur aus Adverts bekannt
                # QTH (1.8.160): die Position, die der eigene Companion-Node aussendet (bzw. ein Room-Server am Pi) –
                # die Mitte des Locator-Felds lag bis zu einige km daneben; der Locator nur, wenn keine Position eingestellt ist
                qth = [round(home[0], 5), round(home[1], 5)] if home else None
                return self.send_json({"node": node, "qth": qth, "qth_src": home[2] if home else None,
                                       "routes": MESH.node_routes(qq.get("key", [""])[0], home, nn)})
            if path == "/api/trx":                               # Funkgerät / SSTV senden (1.8.226)
                return self.send_json(trx_info())
            if path in ("/api/trx/image.png", "/api/trx/card.png", "/api/trx/bg.png"):   # CQ-Bild, gebaute Karte, Hintergrund
                import trx as TRX
                f = TRX.CARD_IMG if path.endswith("card.png") else TRX.CQ_IMG
                if path.endswith("bg.png"):                       # Hintergrund der Antwort- bzw. 73-Karte (1.8.230)
                    f = TRX.CARD_BG.get(str(qs.get("kind", "")), TRX.CARD_BG["reply"])
                if not f.exists():
                    return self.send_json({"error": "kein Bild"}, 404)
                body = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/mesh/node.pdf":                     # Steckbrief als PDF (1.8.225) – auf dem Pi gebaut, ohne Zusatzpakete
                import nodepdf as NPDF
                q = parse_qs(urlparse(self.path).query)
                st = read_json(SETTINGS, {})
                d = mesh_node_info(q.get("key", [""])[0], st)
                if not d:
                    return self.send_json({"error": "Node unbekannt"}, 404)
                body = NPDF.build(d, st, "en" if q.get("lang", [""])[0] == "en" else "de")
                name = NPDF.filename(d)
                import unicodedata                           # Rückfall für alte Browser: ü → ue, é → e
                ascii_name = unicodedata.normalize("NFKD", name.translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}))
                                                   ).encode("ascii", "ignore").decode() or "Node.pdf"
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                APPLOG.log("INFO", "webapp", "mesh_node_pdf", name=d.get("name"), kb=round(len(body) / 1024, 1))
                return
            if path == "/api/mesh/node":                         # Steckbrief eines Nodes (1.8.154)
                d = mesh_node_info(parse_qs(urlparse(self.path).query).get("key", [""])[0])
                return self.send_json(d or {"error": "Node unbekannt"}, 200 if d else 404)
            if path == "/api/mesh/bot":                          # Antwortbot: Einstellung, Testbetrieb, Sperren (1.8.152)
                import meshbot as MB
                return self.send_json({"mesh_bot": MB.cfg(read_json(SETTINGS, {})), "blocks": MB.blocks_list(),
                                       "now": time.time()})
            if path == "/api/mesh/wp":                           # MeshCore an die Webseite (1.8.115)
                import wpmesh as WPM
                st = read_json(SETTINGS, {})
                return self.send_json({"config": WPM.cfg(st), "state": WPM.status(), "site": bool(WPM.site(st))})
            if path == "/api/mesh":
                return self.send_json(mesh_overview(max(1, min(int(qs.get("limit", 100)), 500)), qs.get("before"),
                                                    max(1, min(int(qs.get("nlimit", 25)), 1000)), max(0, int(qs.get("noffset", 0))),
                                                    max(0, int(qs.get("offset", 0))), str(qs.get("chan", ""))[:40],
                                                    max(1, min(int(qs.get("alimit", 25)), 250)), max(0, int(qs.get("aoffset", 0)))))
            if path == "/api/stations/map":
                return self.send_json(stations_map(_period_days(qs, 0), qs.get("q", ""), qs.get("band", "")))
            if path == "/api/logbook/awards":                    # Diplome und Contests (Wavelog, 1.8.92)
                import wavelog as WL
                if not WL.active():
                    return self.send_json({"active": False})
                return self.send_json(dict(WL.awards(), contests=WL.contests(), active=True))
            if path == "/api/logbook/propagation":               # Ausbreitung laut Logbuch und Gehörtem (1.8.90)
                import wavelog as WL
                if not WL.active():
                    return self.send_json({"active": False})
                return self.send_json(dict(WL.propagation(qs.get("band", ""), int(qs.get("days", 30) or 30),
                                                          __import__("timefmt").mode() != "utc"), active=True))
            if path == "/api/logbook":                           # Gehört → Logbuch (Wavelog, 1.8.89)
                import wavelog as WL
                if not WL.active():
                    return self.send_json({"active": False})
                return self.send_json(dict(WL.overview(qs.get("band", ""), qs.get("missing", ""), int(qs.get("limit", 25) or 25),
                                                       int(qs.get("offset", 0) or 0)), active=True))
            if path == "/api/stations":
                return self.send_json(stations(_period_days(qs, 30), qs.get("q", ""), qs.get("band", ""),
                                               max(1, min(int(qs.get("limit", 100)), 1000)), max(0, int(qs.get("offset", 0))),
                                               str(qs.get("wl", ""))))
            if path == "/api/interference":
                return self.send_json(interference_list())
            if path == "/api/fmstations":
                return self.send_json(fm_stations(int(qs.get("days", 0) or 0)))
            if path == "/api/activity":
                return self.send_json(activity(max(1, min(int(qs.get("days", 30) or 30), 365))))
            if path == "/api/sstv.adi":
                # Hörer-Log der SSTV-Bilder mit Rufzeichen eines Zeitraums (SSTV-Termine → ↓ ADIF, 1.8.80)
                body_s, n_ = sstv_adif(float(qs.get("start", 0)), float(qs.get("end", time.time())),
                                       [f for f in str(qs.get("freqs", "")).split(",") if f], qs.get("sat", ""))
                body = body_s.encode("utf-8")
                name = re.sub(r"[^A-Za-z0-9_-]+", "_", str(qs.get("name") or "sstv"))[:40].strip("_") or "sstv"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="hesperosdx_{name}_swl.adi"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                APPLOG.log("INFO", "webapp", "sstv_adif_downloaded", count=n_)
                return
            if path == "/api/sstv-call/suggest":
                return self.send_json({"calls": sstv_call_suggest(int(qs.get("peak_id", 0)))})
            if path == "/api/sstv/images":                       # SSTV-Bilder aus Scan, Satellit und Live (1.8.251)
                return self.send_json(sstv_gallery(qs))
            if path == "/api/sstv/suggest":
                return self.send_json({"calls": sstv_suggest(qs.get("key", ""))})
            if path == "/api/sstv/log":                          # Hörer-Log je Rufzeichen eines Zeitraums
                import sstvgallery as SG
                db = db_connect()
                _ensure_sstv_call(db)
                try:
                    return self.send_json(SG.log_summary(db, float(qs.get("start", 0) or 0), float(qs.get("end", 0) or time.time())))
                finally:
                    db.close()
            if path == "/api/stations.adi":
                days = _period_days(qs, 30)
                body = stations_adif(days, qs.get("q", ""), qs.get("band", "")).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition",
                                 f'attachment; filename="hesperosdx_swl_{datetime.now(timezone.utc).strftime("%Y%m%d")}.adi"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/system":
                st = HK.system_status()
                try:
                    st["storage"] = SYSMON.storage_info()
                except Exception:
                    pass
                try:                                     # wirken die Speichergrenzen der Dienste? (1.8.201)
                    import memcg
                    st["memlimit"] = {k: v for k, v in memcg.status().items() if k != "path"}
                except Exception:
                    pass
                return self.send_json(st)
            if path == "/api/system/live":
                lv = SYSMON.live()
                if _bk_now["running"]:                   # laufende Sicherung als Kachel (1.8.118)
                    lv = dict(lv, backup=backup_now_state())
                return self.send_json(lv)
            if path == "/api/sticks":
                return self.send_json(dict(STK.overview(), pmsdr=pmsdr_info()))
            if path == "/api/ping":                       # für den systemd-Wächter (siehe watchdog_loop)
                return self.send_json({"ok": True, "t": time.time()})
            if path == "/api/antennas":
                import antennas as AN
                return self.send_json(dict(AN.load(), current=AN.current(), schedule=AN.schedule_antenna(),   # current = use (scan, live)
                                           receivers=receivers_summary()))
            if path == "/api/services":
                import services as SV
                import mdns_alias as MD
                return self.send_json(dict(SV.status(), mdns=MD.state()))
            if path == "/api/diagnose":
                import diag
                if diag.send(self):
                    APPLOG.log("INFO", "webapp", "diagnose_downloaded", ip=self.client_ip())
                return
            if path == "/api/wsjtx-udp":
                import wsjtx_udp as WX
                return self.send_json({"config": WX.cfg(), "state": WX.state()})
            if path == "/api/update":
                import subprocess as _sp
                # beim Umstieg auf die neuen Dienstnamen (1.8.15) läuft das Update noch im alten Dienst
                running = next((r for r in (_sp.run(["systemctl", "is-active", u], capture_output=True, text=True).stdout.strip()
                                            for u in ("hesperosdx-update", "hamscanpi-update")) if r == "activating" or r == "active"),
                               _sp.run(["systemctl", "is-active", "hesperosdx-update"], capture_output=True, text=True).stdout.strip())
                try:
                    tail = (BASE / "log" / "update.log").read_text(encoding="utf-8", errors="replace")[-6000:]
                    tail = re.sub(r"\x1b\[[0-9;]*m", "", tail)            # Farbcodes der Konsole
                except OSError:
                    tail = ""
                up = HK.update_check(force=qs.get("check") == "1", cached_only=qs.get("check") != "1", by_hand=qs.get("check") == "1")
                cur = (BASE / "VERSION").read_text().strip() if (BASE / "VERSION").exists() else "?"
                import health as _H
                return self.send_json({"version": cur, "latest": up.get("latest"), "checked": up.get("checked"),
                                       "check_error": up.get("error"), "fail_since": up.get("fail_since"), "check_days": _H.update_days(read_json(SETTINGS, {})),
                                       "newer": bool(up.get("latest") and HK._vtuple(up["latest"]) > HK._vtuple(cur)),
                                       "running": running in ("activating", "active"),
                                       "state": running, "log": tail, "git": (BASE / ".git").exists(),
                                       "unit": _sp.run(["systemctl", "cat", "hesperosdx-update"], capture_output=True).returncode == 0})
            if path == "/api/wifi":
                import netheal as NH
                return self.send_json(dict(NH.status(), networks=NH.networks()))
            if path == "/api/wifi/scan":
                import netheal as NH
                vis, err = NH.scan_detail()
                APPLOG.log("WARN" if err else "INFO", "webapp", "wifi_scan", found=len(vis), error=err)
                known = {n.get("ssid") for n in NH.networks()} if not err else set()
                for v in vis:
                    v["known"] = v["ssid"] in known
                return self.send_json({"visible": vis, "error": err})
            if path == "/api/location-check":
                lc = read_json(BASE / "data" / "location_check.json", None)
                return self.send_json({"pending": bool(lc), **(lc or {}), "locator": load_settings().get("my_locator", "")})
            if path == "/api/sstv-events":
                import sstv_events as SE
                st = read_json(SETTINGS, {})
                evs = SE.events(settings=st)
                db = db_connect()
                try:
                    for e in evs:
                        e["received"] = SE.received_in(db, e)
                    rec = SE.received(db)
                finally:
                    db.close()
                return self.send_json({"events": evs, "received": rec, "status": SE.status(), "alert_before": SE.alert_before(st),
                                       "fetch_on": st.get("sstv_events_fetch", True),
                                       "choices": {"sats": SE.sat_choices(), "ground": SE.GROUND_FREQS,
                                                   "ground_mpn": SE.GROUND_FREQS_MPN, "modes": SE.MODES}})
            if path == "/api/eibi/now":
                import eibi as EI
                return self.send_json({"items": EI.on_air(float(qs.get("khz", 0) or 0), float(qs.get("tol", 5) or 5))[:12],
                                       "status": EI.status()})
            if path == "/api/eibi/scan":
                import eibi as EI
                import sqlite3 as _sq
                st = load_settings()
                on = "EiBi" in (st.get("selected_bands") or [])
                wins = EI.scan_targets((st.get("selected_segments") or {}).get("EiBi", ["all"]), st)
                last, hist = [], []
                db = db_connect()
                try:
                    EI.ensure_log(db)
                    t = db.execute("SELECT MAX(time) FROM eibi_log").fetchone()[0]
                    if t:
                        # der letzte Durchgang: alles bis 30 min vor dem jüngsten Eintrag (ISO-Zeiten, in Python gerechnet)
                        t0 = (datetime.fromisoformat(t) - timedelta(minutes=30)).isoformat(timespec="seconds")
                        seen, last = set(), []
                        for r in db.execute("SELECT * FROM eibi_log WHERE time >= ? ORDER BY time DESC", (t0,)):
                            k = (r["khz"], r["station"])        # je Sendung nur die jüngste Messung
                            if k not in seen:
                                seen.add(k)
                                last.append(dict(r))
                        last.sort(key=lambda x: (-(x["heard"] or 0), -(x["snr_db"] or -99)))
                        d24 = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
                        hist = [dict(r) for r in db.execute(
                            "SELECT band, COUNT(*) n, SUM(heard) heard FROM eibi_log WHERE time >= ? GROUP BY band ORDER BY band",
                            (d24,))]
                finally:
                    db.close()
                return self.send_json({"enabled": on, "cfg": EI.scan_cfg(st), "windows": len(wins),
                                       "targets": sum(len(w["items"]) for w in wins), "last_time": last[0]["time"] if last else None,
                                       "last": last[:300], "hist": hist, "status": EI.status()})
            if path == "/api/eibi/list":
                import eibi as EI
                d = EI.now_list(qs.get("band", ""), qs.get("lang", ""), qs.get("country", ""), qs.get("q", ""),
                                qs.get("all", "") == "1")
                d["status"] = EI.status()
                return self.send_json(d)
            if path == "/api/pskreporter":
                import pskreporter as PSK
                st = load_settings()
                return self.send_json(dict(PSK.last_report(), enabled=bool(st.get("pskreporter")),
                                           ready=bool(st.get("my_call") and st.get("my_locator")),
                                           now={"receiver": st.get("my_call", ""), "locator": st.get("my_locator", ""),
                                                "software": PSK.software()}))
            if path == "/api/notices":
                import notices as NT
                return self.send_json(NT.listing())
            if path == "/api/backup/now":
                return self.send_json(backup_now_state())
            if path == "/api/backup/verify":
                return self.send_json(backup_verify_state())
            if path == "/api/backup/info":
                up = None
                if BK.UPLOAD.exists():
                    try:
                        up = BK.info(BK.UPLOAD)
                    except ValueError:
                        up = None
                return self.send_json({"sizes": BK.sizes(), "pending": BK.PENDING.exists(), "upload": up, "key_set": BK.key_set(),
                                       "auto": BK.auto_cfg(read_json(SETTINGS, {})), "auto_state": BK.auto_state(),
                                       "verify": backup_verify_state(), "candidates": BK.candidates(),
                                       "free_gb": round(__import__("shutil").disk_usage(str(BASE)).free / 1e9, 1)})
            if path in ("/api/publish/plugin.zip", "/api/publish/beacons-plugin.zip"):
                # WordPress-Plugin aus share/wordpress als ZIP (in WordPress: Plugins → Installieren → Plugin hochladen);
                # seit 1.8.246 auch das Baken-Plugin
                import io as _io, zipfile as _zf
                pname = "hesperosdx-baken" if path.endswith("beacons-plugin.zip") else "hesperosdx-sstv-galerie"
                src = BASE / "share" / "wordpress" / pname
                buf = _io.BytesIO()
                with _zf.ZipFile(buf, "w", _zf.ZIP_DEFLATED) as z:
                    for f in sorted(src.rglob("*")):
                        if f.is_file():
                            z.write(f, pname + "/" + str(f.relative_to(src)))
                data_ = buf.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{pname}.zip"')
                self.send_header("Content-Length", str(len(data_)))
                self.end_headers()
                self.wfile.write(data_)
                return
            if path == "/api/publish":
                import publish as PUB
                now = time.time()
                q = [{"key": e["key"], "source": ((e.get("meta") or {}).get("summary") or {}).get("source"),
                      "added": e["added"], "tries": e.get("tries", 0), "error": e.get("error"),
                      "waiting_s": max(0, round(max(e.get("ready", 0), e.get("next", 0)) - now))} for e in PUB.queue()]
                return self.send_json({"cfg": PUB.public_cfg(read_json(SETTINGS, {})), "queue": q,
                                       "log": PUB.read_log()[-15:][::-1]})
            if path == "/api/storage":
                import storage as STO
                return self.send_json(STO.status(read_json(SETTINGS, {})))
            if path == "/api/backup/download":
                # Sicherung direkt in die Antwort schreiben (kein Zwischenstand auf der Karte, auch bei GB)
                # Bausteine als Häkchen (parts=data,images,…), früher eine Stufe (scope=settings|data|all)
                parts = BK.parts_of(qs.get("scope", "data"), qs.get("parts") if "parts" in qs else None)
                scope = BK.label(parts)
                secrets = BK.secrets_mode(qs.get("secrets"))          # none | encrypted (nie Klartext)
                if secrets == "encrypted" and not BK.key_set():
                    raise ValueError("Für verschlüsselte Zugangsdaten zuerst ein Passwort festlegen")
                # Kopfzeilen erst mit den ersten 64 KB Daten (1.8.123): Datenbank-Kopie und Dateiliste dauern ein paar
                # Sekunden – so lange dreht im Dashboard das Rad, und erst dann meldet der Browser den Download.
                # Das Cookie hsp_dl=<Kennung> sagt der Seite, dass er angekommen ist (kein Geheimnis, 2 min gültig).
                tok = re.sub(r"[^a-z0-9]", "", str(qs.get("dl", "")).lower())[:16]
                h = self
                def _head():
                    h.send_response(200)
                    h.send_header("Content-Type", "application/gzip")
                    h.send_header("Content-Disposition", f'attachment; filename="{BK.filename(scope)}"')
                    h.send_header("Cache-Control", "no-store")
                    h.send_header("Connection", "close")
                    if tok:
                        h.send_header("Set-Cookie", f"hsp_dl={tok}; Path=/; Max-Age=120; SameSite=Strict")
                    h.end_headers()
                    h.close_connection = True
                out = DeferredOut(self.wfile, _head)
                man = BK.write(out, secrets=secrets, stream=True, parts=parts)
                out.flush()
                APPLOG.log("INFO", "webapp", "backup_downloaded", scope=scope, parts=",".join(parts) or None, secrets=secrets, files=man["files"])
                return
            if path == "/api/system/history":
                return self.send_json(SYSMON.history(int(qs.get("hours", 24) or 24)))
            if path == "/api/overview":
                return self.send_json(overview())
            if path == "/api/scan-summary":
                return self.send_json(scan_summary())
            if path == "/api/stats":
                return self.send_json(stats())
            if path == "/api/deletion-log":
                return self.send_json({"entries": deletion_log()})
            if path == "/api/delete-preview":                 # days=0: alle ungeschützten (1.8.40)
                ids, kept = delete_candidates(int(qs.get("days", 7)) or -36500)
                return self.send_json({"delete": len(ids), "protected": len(kept)})
            if path == "/api/cleanup/status":
                return self.send_json(dict(CLEANUP))
            if path == "/api/download-iq":
                db = db_connect()
                row = db.execute("SELECT recording_path FROM peak WHERE id=?", (int(qs.get("peak_id", 0)),)).fetchone()
                db.close()
                if not row or not row[0]:
                    return self.send_json({"ok": False, "error": "Keine Aufnahme"}, 404)
                return self.send_file(row[0], download_name=Path(row[0]).name)
            if path == "/api/spectrum-meta":
                return self.send_json(spectrum_meta(int(qs["peak_id"]), "en" if qs.get("lang") == "en" else "de"))
            if path == "/api/demod":
                side = "USB" if qs.get("side", "USB").upper() == "USB" else "LSB"
                off = max(-100000.0, min(100000.0, float(qs.get("offset_hz", 0) or 0)))
                dmode = qs.get("mode", "ssb")
                if dmode not in ("ssb", "am", "nfm", "wfm"):
                    dmode = "ssb"
                nr = int(qs.get("nr", 0) or 0)
                data = demod_on_demand(int(qs["peak_id"]), side, off, dmode, nr if nr in (0, 1, 2) else 0)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                if qs.get("download") == "1":
                    db = db_connect()
                    r = db.execute("SELECT p.rf_hz, s.band FROM peak p JOIN scan s ON s.id=p.scan_id WHERE p.id=?",
                                   (int(qs["peak_id"]),)).fetchone()
                    db.close()
                    name = f"{r['band']}_{r['rf_hz']/1e6:.4f}MHz_{dmode.upper() if dmode != 'ssb' else side}_{int(off):+d}Hz.wav" if r else "audio.wav"
                    self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/spectrum":
                return self.send_file(spectrum_png(int(qs["peak_id"]), "en" if qs.get("lang") == "en" else "de"))
            if path == "/api/logs":
                lvl = qs.get("level") or None
                lim, off = max(1, min(int(qs.get("limit", 100)), 2000)), max(0, int(qs.get("offset", 0)))
                rows = APPLOG.read(limit=lim + 1, level=lvl, component=qs.get("component") or None,
                                   since=qs.get("since") or None, q=qs.get("q") or None, offset=off)
                return self.send_json({"entries": rows[:lim], "has_more": len(rows) > lim, "offset": off, "limit": lim})
            if path == "/api/logs/summary":
                return self.send_json(APPLOG.summary(int(qs.get("hours", 24))))
            if path == "/api/live/waterfall":
                w = _live.wf if (_live and _live.running) else {"seq": 0, "row": []}
                return self.send_json(dict(w, active_hz=getattr(_live, "active_hz", 0) if _live else 0))
            if path == "/api/live/status":
                try:
                    since = max(0, int(qs.get("since") or 0))
                except ValueError:
                    since = 0
                return self.send_json(live_status(since, str(qs.get("sid") or "")[:16] or None))
            if path == "/api/ft8/status":                        # FT8-Ansicht (1.8.294)
                def num(k):
                    try:
                        return max(0, int(qs.get(k) or 0))
                    except ValueError:
                        return 0
                return self.send_json(ft8_status(num("since"), num("wf"), str(qs.get("sid") or "")[:16] or None))
            if path.startswith("/api/live/recording/"):
                # Mitschnitt aus Live herunterladen (nur Dateinamen aus recordings/live/)
                import live_decode as LD
                from urllib.parse import unquote
                name = Path(unquote(path.rsplit("/", 1)[1])).name
                f = LD.LIVE_DIR / name
                if not name.endswith(".wav") or not f.is_file():
                    raise FileNotFoundError("Mitschnitt nicht gefunden")
                return self.send_file(f, download_name=name, cache=False)
            if path == "/api/live/favorites":
                return self.send_json({"favorites": read_json(SETTINGS, {}).get("live_favorites") or []})
            if path == "/api/sysupdate":
                import sysupdate as SU
                rs = SU.run_state()
                return self.send_json({"helper": SU.helper_ok(), "state": SU.state(), "run": rs, "requested": SU.requested(),
                                       "reboot_pending": SU.reboot_info(), "cfg": SU.cfg(read_json(SETTINGS, {})),
                                       "log": SU.log_tail() if rs else "", "checking": SU._check_lock.locked()})
            if path == "/api/hat":                               # HAT an der Stiftleiste (1.8.234) – ohne genaue Position
                import hat as HAT
                return self.send_json(HAT.status(read_json(SETTINGS, {})))
            if path == "/api/hat/regions":                       # Regionen des Repeaters auf dem HAT (1.8.293)
                try:
                    return self.send_json(hat_regions())
                except ValueError as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/hat/room/members":                  # Mitglieder des Rooms auf dem HAT (1.8.259, nur ansehen)
                try:
                    return self.send_json(hat_room_members())
                except ValueError as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/hat/room":                          # Brett des Rooms auf dem HAT (1.8.249)
                try:
                    return self.send_json(hat_room_board())
                except ValueError as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/live/pool":                         # Frequenzpool (1.8.228)
                return self.send_json(pool_info())
            if path == "/api/beacons":                           # Baken-Monitor (1.8.242): Monatsmatrix
                return self.send_json(beacons_info(str(qs.get("month") or "")))
            if path == "/api/beacons/known":                     # Bakenliste für die Vorschläge beim Rufzeichen (1.8.245)
                import beacons as BC
                return self.send_json({"beacons": BC.known_list()})
            if path == "/api/beacons/hf":                        # Kurzwellenbaken zum Anhaken (1.8.305)
                import beacons as BC
                return self.send_json({"beacons": BC.hf_list(read_json(SETTINGS, {}).get("my_locator") or "")})
            if path == "/api/beacons/detail":
                import beacons as BC
                call = str(qs.get("call") or "").upper()
                if not BC.CALL_RE.match(call):
                    return self.send_json({"ok": False, "error": "Unbekannte Bake"}, 400)
                return self.send_json(BC.detail(call, _beacon_month(str(qs.get("month") or ""))))
            if path == "/api/beacons.csv":
                import beacons as BC
                m, call = _beacon_month(str(qs.get("month") or "")), str(qs.get("call") or "").upper()
                if call and not _beacon_known(call, m):
                    return self.send_json({"ok": False, "error": "Unbekannte Bake"}, 400)
                days = qs.get("days") == "1" and not call            # Tagestabelle (1.8.298): Baken untereinander, Tage nach rechts
                body = (BC.table_text(m, en=qs.get("en") == "1") if days else BC.csv_text(m, call or None)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="hesperosdx_baken_{"tage_" if days else ""}{m}{"_" + call if call else ""}.csv"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/trx/auto":                          # Automatikbetrieb (1.8.231)
                return self.send_json(auto_info())
            if path == "/api/trx/qso.adi":                       # Logbuch der Automatik als ADIF
                import sstvauto as SA
                if not SA.ADI.exists():
                    return self.send_json({"error": "Noch kein QSO"}, 404)
                body = SA.ADI.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=us-ascii")
                self.send_header("Content-Disposition", 'attachment; filename="hesperos_sstv.adi"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/live/images":
                import liveimages as LIM
                items = LIM.listing()
                lcalls = LIM.calls()                             # Rufzeichen fürs Hörer-Log (1.8.251)
                for x in items:
                    if x["kind"] == "sstv":
                        x["call"] = lcalls.get(x["name"], "")
                try:
                    import publish as PUB
                    pst, pub_on = PUB.states(), bool(PUB.cfg().get("url"))
                    for x in items:
                        if x["kind"] == "sstv":
                            x["pub"] = pst.get(PUB.key_for(LIM.REPORTS / x["name"]))
                except Exception:
                    pub_on = False
                trx_on = bool(((read_json(SETTINGS, {}) or {}).get("trx") or {}).get("enabled"))   # „↩ Antworten“ (1.8.227)
                return self.send_json({"images": items, "publish": pub_on, "keep_days": LIM.KEEP_DAYS, "trx": trx_on})
            if path in ("/api/live/thumb", "/api/sstv/thumb"):
                import liveimages as LIM
                try:
                    if path == "/api/sstv/thumb":                   # auch SSTV-Bilder der Treffer (1.8.251)
                        import sstvgallery as SG
                        th = SG.thumb(qs.get("f", ""))
                    else:
                        th = LIM.thumb(qs.get("name", ""))
                except ValueError:
                    raise
                except Exception as e:                   # einmal je Bild ins Protokoll (warum fehlt die Vorschau?)
                    nm = str(qs.get("name", "") or qs.get("f", ""))[:80]
                    if nm not in _thumb_err:
                        _thumb_err.add(nm)
                        APPLOG.log("WARN", "live", "live_thumb_failed", name=nm, error=f"{type(e).__name__}: {e}")
                    raise ValueError(f"Vorschau fehlt: {type(e).__name__}")
                return self.send_file(th)
            if path == "/api/live/favname":
                import live_decode as LDK
                f = int(round(float(qs.get("freq_hz", 0) or 0)))
                if not 100_000 <= f <= 2_000_000_000:
                    raise ValueError("Frequenz zwischen 0,1 und 2000 MHz")
                return self.send_json({"name": LDK.suggest_name(f, str(qs.get("mode") or ""), str(qs.get("dec") or "auto"),
                                                                 str(qs.get("rds") or "")[:40])})
            if path == "/api/live/presets":
                return self.send_json({"presets": live_presets()})
            if path in ("/api/live/audio", "/api/live/stream.wav"):
                with _live_lock:
                    sess = _live if (_live and _live.running) else None
                if not sess:
                    return self.send_json({"ok": False, "error": "Kein Live-Empfang aktiv"}, 409)
                q = sess.subscribe()
                as_wav = path.endswith(".wav")
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav" if as_wav else "application/octet-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Audio-Rate", str(LIVE.OUT_RATE))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if as_wav:
                        # WAV-Kopf mit "unendlicher" Länge – Browser spielen den Strom fortlaufend
                        import struct
                        r = LIVE.OUT_RATE
                        self.wfile.write(b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVEfmt " +
                                         struct.pack("<IHHIIHH", 16, 1, 1, r, r * 2, 2, 16) +
                                         b"data" + struct.pack("<I", 0xFFFFFFFF))
                    while sess.running:
                        try:
                            chunk = q.get(timeout=2)
                        except Exception:
                            continue
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except OSError:                          # Verbindung weg, auch „No route to host“ (1.8.212)
                    self.close_connection = True
                finally:
                    sess.unsubscribe(q)
                return
            if path == "/api/log":
                # nur das Dateiende (1.8.204): vorher die ganze Datei für 80 Zeilen – je Abruf rund 85 MB im Webserver
                import logcap
                return self.send_json({"lines": logcap.tail_lines(BASE / "log" / "scan-cycle.log", int(qs.get("n", 80)))})
            self.send_json({"ok": False, "error": "Nicht gefunden"}, 404)
        except Exception as e:
            self.send_json({"ok": False, "error": str(e)}, 500)

    # ---- POST
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if not self.host_ok(path):
                return
            fo = self.foreign_origin()
            if fo:
                APPLOG.log("WARN", "webapp", "foreign_request_blocked", path=path, origin=str(fo)[:120], ip=self.client_ip())
                return self.send_json({"ok": False, "error": "Anfrage von einer fremden Webseite abgewiesen"}, 403)
            if not self.gate(path):
                return
            if path == "/api/wifi/adapter":                   # welcher WLAN-Adapter (1.8.101) – setzt die Prüfung jede Minute durch
                import netheal as NH
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}") if n else {}
                mode = data.get("mode")
                if mode not in NH.ADAPTER_MODES:
                    raise ValueError("WLAN-Adapter: beide, Stick bevorzugen oder internes")
                st = read_json(SETTINGS, {})
                st["wifi_adapter"] = mode
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "wifi_adapter_set", mode=mode)
                return self.send_json({"ok": True, "adapter_mode": mode, "adapters": NH.adapters()})
            if path in ("/api/wifi/add", "/api/wifi/remove"):
                import netheal as NH
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}") if n else {}
                if path.endswith("add"):
                    NH.add_fallback(data.get("ssid"), data.get("psk") or "")
                    APPLOG.log("INFO", "webapp", "wifi_fallback_added", ssid=data.get("ssid"))
                else:
                    NH.remove_fallback(data.get("name"))
                    APPLOG.log("INFO", "webapp", "wifi_fallback_removed", name=data.get("name"))
                return self.send_json({"ok": True, "networks": NH.networks()})
            if path == "/api/update/settings":
                import health as _H
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}") if n else {}
                d = int(data.get("check_days", 1))
                if d not in _H.UPDATE_DAYS:
                    raise ValueError("Prüfen: " + ", ".join(str(x) for x in _H.UPDATE_DAYS) + " Tage")
                st = read_json(SETTINGS, {})
                st["update_check_days"] = d
                write_json(SETTINGS, st)
                return self.send_json({"ok": True, "check_days": d})
            if path == "/api/update":
                import subprocess as _sp
                if not (BASE / ".git").exists():
                    raise ValueError("Diese Installation stammt nicht aus git – Update nur mit bin/update.sh nach einer Neuinstallation per git clone")
                sc = _sp.run(["sh", "-c", "command -v systemctl"], capture_output=True, text=True).stdout.strip() or "/usr/bin/systemctl"
                r = _sp.run(["sudo", "-n", sc, "--no-block", "start", "hesperosdx-update"], capture_output=True, text=True, timeout=15)
                if r.returncode != 0:
                    raise ValueError("Update lässt sich nicht starten (sudo-Regel fehlt – einmal per SSH bin/update.sh ausführen): "
                                     + (r.stderr or r.stdout).strip()[:200])
                APPLOG.log("INFO", "webapp", "update_started", ip=self.client_address[0])
                return self.send_json({"ok": True})
            if path == "/api/location-check":
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}") if n else {}
                if data.get("action") == "save":
                    import satellites as SAT
                    loc = str(data.get("locator") or "").strip().upper()
                    SAT.locator_to_latlon(loc)                     # prüft die Schreibweise (wirft ValueError)
                    save_settings({"my_locator": loc})
                    APPLOG.log("INFO", "webapp", "location_confirmed", locator=loc, changed=True)
                else:
                    APPLOG.log("INFO", "webapp", "location_confirmed", locator=load_settings().get("my_locator", ""),
                               changed=False)
                (BASE / "data" / "location_check.json").unlink(missing_ok=True)
                return self.send_json({"ok": True, "locator": load_settings().get("my_locator", "")})
            if path == "/api/eibi/upload":
                import eibi as EI
                qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= 20_000_000:
                    raise ValueError("Datei fehlt oder ist zu groß")
                n = EI.upload(self.rfile.read(length), readme=qs.get("readme", "") == "1")
                APPLOG.log("INFO", "webapp", "eibi_uploaded", entries=n, readme=qs.get("readme", "") == "1")
                return self.send_json({"ok": True, "count": n, "status": EI.status()})
            if path == "/api/eibi/scan":
                import eibi as EI
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(n) or b"{}") if n else {}
                st = read_json(SETTINGS, {})
                c = dict(st.get("eibi_scan") or {})
                if "max_windows" in data:
                    c["max_windows"] = max(1, min(100, int(data["max_windows"])))
                if "europe_only" in data:
                    c["europe_only"] = bool(data["europe_only"])
                if "heard_db" in data:
                    c["heard_db"] = max(3.0, min(40.0, float(data["heard_db"])))
                st["eibi_scan"] = c
                write_json(SETTINGS, st)
                return self.send_json({"ok": True, "cfg": EI.scan_cfg(st)})
            if path == "/api/sstv-events":
                import sstv_events as SE
                data = self.read_body()                  # steht vor dem allgemeinen Einlesen weiter unten
                st = read_json(SETTINGS, {})
                man = list(st.get("sstv_events_manual") or [])
                if data.get("refresh"):
                    SE.refresh(force=True)
                if "fetch_on" in data:
                    st["sstv_events_fetch"] = bool(data["fetch_on"])
                if "alert_before" in data:                  # Vorwarnung in Minuten (1.8.39)
                    v = int(data["alert_before"])
                    if v not in SE.ALERT_BEFORE_CHOICES:
                        raise ValueError("Vorwarnung: 0, 15, 30, 60 oder 120 Minuten")
                    st["sstv_alert_before_min"] = v
                    APPLOG.log("INFO", "webapp", "sstv_alert_setting", before_min=v)
                if isinstance(data.get("add"), dict):
                    if len(man) >= 50:
                        raise ValueError("Höchstens 50 eigene Termine")
                    man.append(SE.clean_manual(data["add"]))
                    APPLOG.log("INFO", "webapp", "sstv_event_added", sat=man[-1]["sat"] or man[-1]["title"],
                               kind=man[-1]["kind"], freqs=len(man[-1]["freqs"]))
                if "delete" in data:
                    i = int(data["delete"])
                    if 0 <= i < len(man):
                        APPLOG.log("INFO", "webapp", "sstv_event_deleted", sat=man[i].get("sat") or man[i].get("title"))
                        man.pop(i)
                if "add" in data or "delete" in data or "fetch_on" in data or "alert_before" in data:
                    st["sstv_events_manual"] = man
                    write_json(SETTINGS, st)
                return self.send_json({"ok": True})
            if path == "/api/eibi/refresh":
                import eibi as EI
                st = EI.refresh(force=True)
                return self.send_json({"ok": not st.get("error"), "status": EI.status()})
            if path == "/api/backup/upload":
                # Sicherungsdatei stückweise auf die Karte (kann groß sein), dann prüfen
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    raise ValueError("leere Datei")
                tmp = BK.UPLOAD.with_suffix(".part")
                BK.PENDING.unlink(missing_ok=True)
                with open(tmp, "wb") as f:
                    left = length
                    while left > 0:
                        chunk = self.rfile.read(min(1 << 20, left))
                        if not chunk:
                            break
                        f.write(chunk)
                        left -= len(chunk)
                if left:
                    tmp.unlink(missing_ok=True)
                    raise ValueError("Übertragung abgebrochen")
                os.replace(tmp, BK.UPLOAD)
                try:
                    man = BK.info(BK.UPLOAD)
                except ValueError:
                    BK.UPLOAD.unlink(missing_ok=True)
                    raise
                APPLOG.log("INFO", "webapp", "backup_uploaded", created=man.get("created"), scope=man.get("scope"),
                           version=man.get("version"), size_mb=round(length / 1e6, 1))
                return self.send_json({"ok": True, "upload": man})
            data = self.read_body()
            ip = self.client_ip()
            if path == "/api/login":
                if AUTH.login_blocked(ip):
                    APPLOG.log("WARN", "webapp", "login_blocked", ip=ip)
                    return self.send_json({"ok": False, "error": "Zu viele Fehlversuche – bitte 5 Minuten warten"}, 429)
                if not AUTH.enabled() or AUTH.login_attempt(ip, str(data.get("password", ""))):
                    self.set_session_cookie()
                    APPLOG.log("INFO", "webapp", "login", ip=ip)
                    return self.send_json({"ok": True})
                APPLOG.log("WARN", "webapp", "login_failed", ip=ip)
                return self.send_json({"ok": False, "error": "Passwort falsch"}, 401)
            if path == "/api/logout":
                self._cookie = f"{AUTH.COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"
                return self.send_json({"ok": True})
            if path == "/api/auth/password":
                if AUTH.enabled() and not AUTH.check_password(str(data.get("current", ""))):
                    return self.send_json({"ok": False, "error": "Aktuelles Passwort falsch"}, 403)
                AUTH.set_password(str(data.get("new", "")))
                self.set_session_cookie()                  # diese Sitzung bleibt angemeldet
                APPLOG.log("INFO", "webapp", "password_set", ip=ip)
                return self.send_json({"ok": True, "auth": AUTH.status()})
            if path == "/api/auth/off":
                if AUTH.enabled() and not AUTH.check_password(str(data.get("current", ""))):
                    return self.send_json({"ok": False, "error": "Aktuelles Passwort falsch"}, 403)
                AUTH.disable()
                APPLOG.log("WARN", "webapp", "auth_disabled", ip=ip)
                return self.send_json({"ok": True, "auth": AUTH.status()})
            if path == "/api/auth/trusted":
                AUTH.set_trusted(AUTH.parse_networks(data.get("networks", "")))
                return self.send_json({"ok": True, "auth": AUTH.status()})
            if path == "/api/auth/hosts":                     # weitere Namen fürs Dashboard (1.8.218, DNS-Rebinding)
                hosts = AUTH.parse_hosts(data.get("hosts", ""))
                AUTH.set_extra_hosts(hosts)
                APPLOG.log("INFO", "webapp", "auth_hosts_set", n=len(hosts), ip=ip)
                return self.send_json({"ok": True, "auth": AUTH.status()})
            if path == "/api/mesh/wp":                          # MeshCore an die Webseite einstellen / prüfen (1.8.115)
                import wpmesh as WPM
                if data.get("test"):
                    # beide Plugins prüfen, soweit gewählt: LoRa Monitor (Pakete) und Mesh Map (Karte)
                    st_ = read_json(SETTINGS, {})
                    w = WPM.cfg(st_)["what"]
                    res = {}
                    for name, route, need in (("lora", WPM.ROUTE, any(x in WPM.LORA for x in w)), ("map", WPM.MAP_ROUTE, "map" in w)):
                        if not need:
                            continue
                        try:
                            res[name] = {"ok": True, "version": WPM.ping(st_, route=route).get("version")}
                        except (ValueError, ConnectionError, RuntimeError) as e:
                            res[name] = {"ok": False, "error": str(e)}
                    if not res:
                        return self.send_json({"ok": False, "error": "Nichts ausgewählt"}, 400)
                    if all(r_["ok"] for r_ in res.values()):
                        APPLOG.log("INFO", "webapp", "wp_mesh_test_ok", **{k: v["version"] for k, v in res.items()})
                        if "map" in res:
                            WPM.flush_map(st_, MESH.map_nodes, station=__import__("station").name(st_), log=APPLOG.log, force=True)
                    return self.send_json({"ok": True, "results": res})    # je Plugin: ok/Version oder Fehler

                def _set(st):
                    st["wp_mesh"] = WPM.validate(data, st.get("wp_mesh"))
                    return st["wp_mesh"]
                c = SIO.update(SETTINGS, _set)
                APPLOG.log("INFO", "webapp", "wp_mesh_set", enabled=c["enabled"], what=",".join(c["what"]) or None)
                return self.send_json({"ok": True, "config": c, "state": WPM.status(), "site": bool(WPM.site(read_json(SETTINGS, {})))})
            if path == "/api/mesh/scope":                     # Region (Scope) des Companions setzen (1.8.186)
                nm = str(data.get("name") or "")[:40]
                r = MESH.command("scope_set", timeout=15, name=nm)
                if r.get("ok"):                               # zwischengespeicherte Region nachziehen (1.8.230)
                    _SCOPE_CACHE.update(t=time.time(), cur={"ok": True, "name": r.get("name", nm)})
                APPLOG.log("INFO" if r.get("ok") else "WARN", "webapp", "mesh_scope_set", region=r.get("name", nm) or "–", error=r.get("error"))
                return self.send_json(r, 200 if r.get("ok") else 400)
            if path == "/api/mesh/regions/scan":              # Repeater nach ihren Regionen fragen (1.8.186)
                return self.send_json(region_scan_start())
            if path == "/api/mesh/trace":                     # „Ping“ eines Repeaters/Room-Servers (1.8.167)
                key = str(data.get("key") or "").lower()[:12]
                r = MESH.command("trace", timeout=80, key=key)
                APPLOG.log("INFO" if r.get("ok") else "WARN", "webapp", "mesh_trace", key=key[:8], reached=r.get("reached"), kind=r.get("kind") or "trace",
                           rtt_s=r.get("rtt_s"), error=r.get("error"))
                return self.send_json(r, 200 if r.get("ok") else 400)
            if path in ("/api/mesh/telemetry", "/api/mesh/status", "/api/mesh/neighbours", "/api/mesh/owner", "/api/mesh/all"):   # Abfragen (1.8.157, 1.8.165, 1.8.172)
                what = path.rsplit("/", 1)[1]
                key = str(data.get("key") or "").lower()[:12]
                pw = str(data.get("password") or "")[:32]     # vorher anmelden (1.8.162) – Kennwort nie gespeichert/protokolliert
                lg = bool(pw)
                r = MESH.command(what, timeout={"neighbours": 250, "all": 400}.get(what, 50) + (150 if lg else 0), key=key, password=pw)
                try:                                          # merken, ob der Node ein Kennwort will (1.8.163)
                    if lg and r.get("login") in ("ok", "refused"):
                        MESH.set_telem_login(key, True)
                    elif not lg and r.get("no_answer"):
                        MESH.set_telem_login(key, True)
                    elif not lg and r.get("ok"):
                        MESH.set_telem_login(key, False)
                except Exception:
                    pass
                APPLOG.log("INFO" if r.get("ok") else "WARN", "webapp", "mesh_" + what, key=key[:8], ok=bool(r.get("ok")),
                           **({"values": len(r.get("values") or [])} if what == "telemetry" else {}),
                           **({"count": len(r.get("neighbours") or [])} if what == "neighbours" else {}),
                           **({"parts": ",".join(q for q, x in (r.get("parts") or {}).items() if x.get("ok"))} if what == "all" else {}),
                           error=r.get("error"), **({"login": r.get("login") or "no", "role": r.get("role"), "seen": r.get("seen")} if lg else {}))
                return self.send_json(r, 200 if r.get("ok") else 400)
            if path == "/api/mesh/contacts":                  # eigene Kontaktliste / Kontakt am Node (1.8.154)
                act, key = str(data.get("action") or ""), str(data.get("key") or "").lower()[:12]
                n = MESH.node_detail(key) if len(key) == 12 else None
                if not n and act in ("remove", "note"):           # 1.8.262: Node nicht mehr bekannt (lange nicht gehört) –
                    own = next((c for c in mesh_contacts() if c["key"] == key), None)   # aus der eigenen Liste geht trotzdem
                    n = {"key": key, "name": own["name"]} if own else None
                if not n:
                    return self.send_json({"ok": False, "error": "Node unbekannt"}, 400)
                if act == "node":                             # am Companion-Node speichern
                    r = MESH.command("contact_add", timeout=25, key=n["key"])
                    if r.get("ok"):
                        APPLOG.log("INFO", "webapp", "mesh_contact_node", name=n["name"], already=bool(r.get("already")))
                    return self.send_json(r, 200 if r.get("ok") else 400)
                if act not in ("add", "remove", "note"):
                    return self.send_json({"ok": False, "error": "Aktion: add, remove, note oder node"}, 400)
                note = str(data.get("note") or "").strip()[:120]

                def _set(st):
                    lst = mesh_contacts(st)
                    lst = [c for c in lst if c["key"] != key]
                    if act in ("add", "note"):
                        if act == "add" and len(lst) >= MESH_CONTACTS_MAX:
                            raise ValueError(f"Höchstens {MESH_CONTACTS_MAX} Kontakte")
                        old = next((c for c in mesh_contacts(st) if c["key"] == key), {})
                        lst.insert(0, {"key": key, "name": n["name"], "note": note if act == "note" else old.get("note", "")})
                    st["mesh_contacts"] = lst
                    return lst
                try:
                    lst = SIO.update(SETTINGS, _set)
                except ValueError as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
                if act != "note":
                    APPLOG.log("INFO", "webapp", "mesh_contact_added" if act == "add" else "mesh_contact_removed", name=n["name"])
                return self.send_json({"ok": True, "contacts": lst})
            if path == "/api/trx":                            # Funkgerät einrichten (1.8.226)
                import trx as TRX
                st = read_json(SETTINGS, {})
                c = TRX.validate(data, st.get("trx"))
                st["trx"] = c
                write_json(SETTINGS, st)
                if "rx_pct" in data or "audio" in data:        # Empfangspegel gleich an der Soundkarte setzen (1.8.230)
                    TRX.apply_rx_level(c)
                APPLOG.log("INFO", "webapp", "trx_set", enabled=c["enabled"], tx=c["tx"], beacon_use=c["beacons"], rx=c["rx"],
                           model=c["model"], baud=c["baud"], bands=" ".join(c["bands"]) or None,
                           max_w=c["max_w"], tx_mode=c["tx_mode"], tx_db=c["tx_db"], rx_pct=c["rx_pct"])
                return self.send_json(dict(trx_info(st), ok=True))
            if path == "/api/trx/check":                      # CAT prüfen: Frequenz, Betriebsart, Leistung
                import trx as TRX
                c = TRX.cfg(read_json(SETTINGS, {}))
                try:
                    rig = TRX.status(c)
                except RuntimeError as e:
                    if not data.get("level"):
                        return self.send_json({"ok": False, "error": str(e)}, 400)
                    rig = {"error": str(e)}
                if not data.get("level"):
                    return self.send_json({"ok": True, "rig": rig})
                # 1.8.275: „Verbindung prüfen“ (System → Geräte → Funkgerät) – dazu 1 s Pegel an der Soundkarte
                lv = None
                if _live_on("trx"):
                    lv = {"error": "Soundkarte gerade belegt (Live über das Funkgerät)"}
                elif TRX.tx_state().get("active"):
                    lv = {"error": "Das Funkgerät sendet gerade"}
                elif c["audio"]:
                    try:
                        lv = TRX.level(c)
                    except RuntimeError as e:
                        lv = {"error": str(e)}
                APPLOG.log("INFO", "webapp", "trx_checked", ok=not rig.get("error"), error=rig.get("error"),
                           peak_db=(lv or {}).get("peak_db"), level_error=(lv or {}).get("error"))
                return self.send_json({"ok": True, "rig": rig, "level": lv})
            if path == "/api/trx/baud":                       # Geschwindigkeit suchen (1.8.275)
                import trx as TRX
                st = read_json(SETTINGS, {})
                c = TRX.cfg(st)
                if c["model"] == 1:
                    raise ValueError("Beim Test ohne Funkgerät gibt es keine Geschwindigkeit")
                b, info = TRX.find_baud(c)
                APPLOG.log("INFO", "webapp", "trx_baud_search", baud=b, error=None if b else info)
                if not b:
                    return self.send_json({"ok": False, "error": f"Bei keiner Geschwindigkeit eine Antwort ({info})"}, 400)
                if b != c["baud"]:
                    st["trx"] = TRX.validate({"baud": b}, st.get("trx"))
                    write_json(SETTINGS, st)
                return self.send_json(dict(trx_info(st), ok=True, found=b, freq_hz=info))
            if path == "/api/trx/image":                      # Bild zum Senden (PNG/JPEG, höchstens 5 MB)
                import base64
                import io
                import trx as TRX
                from PIL import Image
                which = str(data.get("which") or "cq")                # CQ-Bild oder Hintergrund einer Karte (1.8.230)
                if which not in ("cq", "reply", "73"):
                    return self.send_json({"ok": False, "error": "Unbekanntes Bild"}, 400)
                target = TRX.CQ_IMG if which == "cq" else TRX.CARD_BG[which]
                if data.get("remove"):                               # Hintergrund der Karte weg: wieder das CQ-Bild
                    if which != "cq":
                        target.unlink(missing_ok=True)
                        APPLOG.log("INFO", "webapp", "trx_image_set", kind=which, removed=True)
                    return self.send_json({"ok": True, "which": which, "removed": True})
                raw = str(data.get("data") or "")
                if "," in raw:
                    raw = raw.split(",", 1)[1]
                try:
                    b = base64.b64decode(raw, validate=True)
                except Exception:
                    return self.send_json({"ok": False, "error": "Bild nicht lesbar"}, 400)
                if len(b) > 5 * 1024 * 1024:
                    return self.send_json({"ok": False, "error": "Bild zu groß (höchstens 5 MB)"}, 400)
                try:
                    im = Image.open(io.BytesIO(b))
                    im.verify()
                    im = Image.open(io.BytesIO(b)).convert("RGB")
                except Exception:
                    return self.send_json({"ok": False, "error": "Kein Bild (PNG oder JPEG)"}, 400)
                im.thumbnail((640, 496))
                TRX.TXDIR.mkdir(parents=True, exist_ok=True)
                im.save(target, "PNG")
                APPLOG.log("INFO", "webapp", "trx_image_set", w=im.width, h=im.height, kind=which)
                return self.send_json({"ok": True, "w": im.width, "h": im.height, "which": which})
            if path in ("/api/trx/auto", "/api/trx/auto/start", "/api/trx/auto/stop", "/api/trx/auto/here", "/api/trx/auto/confirm"):
                try:                                          # Automatikbetrieb (1.8.231)
                    if path == "/api/trx/auto":
                        auto_set(data)
                        return self.send_json(dict(auto_info(), ok=True))
                    if path == "/api/trx/auto/start":
                        return self.send_json(dict(auto_start(self.client_ip()), ok=True))
                    if path == "/api/trx/auto/stop":
                        auto_stop("von Hand")
                        return self.send_json(dict(auto_info(), ok=True))
                    if path == "/api/trx/auto/here":
                        return self.send_json(dict(auto_here(), ok=True))
                    return self.send_json(dict(auto_confirm(data), ok=True))
                except (ValueError, RuntimeError, OSError) as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/trx/card":                       # Antwort-/73-Karte bauen (1.8.227)
                try:
                    return self.send_json(trx_card(data))
                except (ValueError, RuntimeError, OSError) as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/trx/send":
                try:
                    return self.send_json({"ok": True, "tx": trx_send(data, self.client_ip())})
                except (ValueError, RuntimeError) as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/trx/test":                       # Pegeltest: 10 s Ton (1.8.232)
                try:
                    return self.send_json({"ok": True, "tx": trx_test(self.client_ip())})
                except (ValueError, RuntimeError) as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
            if path == "/api/trx/stop":
                import trx as TRX
                stopped = TRX.stop_tx(TRX.cfg(read_json(SETTINGS, {})))
                auto_stop("STOPP", kill_tx=False)             # STOPP beendet auch den Automatikbetrieb (1.8.231)
                APPLOG.log("WARN", "trx", "trx_tx_stop", by="Dashboard", ip=self.client_ip(), running=stopped)
                return self.send_json({"ok": True, "stopped": stopped})
            if path == "/api/mesh/bot":                       # Antwortbot einstellen (1.8.100) – feste Auswahl
                import meshbot as MB
                if "unblock" in data:                         # gesperrten Absender freischalten (1.8.152)
                    k = str(data.get("unblock") or "")
                    e = next((x for x in MB.blocks_list() if x["key"] == k), None)
                    if not MB.unblock(k):
                        return self.send_json({"ok": False, "error": "Nicht gesperrt"}, 400)
                    APPLOG.log("INFO", "webapp", "mesh_bot_unblocked", sender=(e or {}).get("name"))
                    return self.send_json({"ok": True, "blocks": MB.blocks_list()})
                st = read_json(SETTINGS, {})
                if "owner_add" in data:                       # geheime Befehle (1.8.222): Node aus der Liste wählen
                    k = str(data.get("owner_add") or "").lower()[:12]
                    d = MESH.node_detail(k) if len(k) == 12 else None
                    if not d:
                        return self.send_json({"ok": False, "error": "Node unbekannt"}, 400)
                    data = dict(data, owner_add={"key": d.get("key_full") or d["key"], "name": d.get("name") or ""})
                c = MB.validate(data, st.get("mesh_bot"))
                st["mesh_bot"] = c
                write_json(SETTINGS, st)
                if any(k in data for k in ("owner_on", "owner_add", "owner_remove", "owner_via")):
                    o = c["owner"]
                    APPLOG.log("INFO", "webapp", "mesh_bot_owner_set", on=o["on"], n=len(o["keys"]),
                               names=", ".join(x["name"] or x["key"][:8] for x in o["keys"]) or None,
                               via=" ".join(f"{k}:{'+'.join(v)}" for k, v in o["via"].items() if v != ["mesh"]) or None)
                    return self.send_json({"ok": True, "mesh_bot": c, "blocks": MB.blocks_list()})
                if "test" in data:
                    APPLOG.log("INFO", "webapp", "mesh_bot_test", on=bool(data["test"]),
                               until=time.strftime("%H:%M", time.localtime(c["test_until"])) if data["test"] else None)
                APPLOG.log("INFO", "webapp", "mesh_bot_set", enabled=c["enabled"], where=c["where"], lang=c["lang"], bare=c["bare"], cap=c["cap"],
                           channels=", ".join(c["channels"]) or None, commands=",".join(c["commands"]) or None)
                return self.send_json({"ok": True, "mesh_bot": c, "blocks": MB.blocks_list()})
            if path == "/api/mesh/cmd":
                cmd = str(data.get("cmd", ""))
                if cmd == "name":
                    res = MESH.command("name", name=str(data.get("name", "")))
                elif cmd == "position":
                    where = str(data.get("where", ""))
                    if where == "locator":                       # ungefähr: Mitte des 6-stelligen Locator-Felds
                        loc = (load_settings().get("my_locator") or "").strip()[:6]
                        try:
                            import satellites as SAT
                            la, lo = SAT.locator_to_latlon(loc)
                        except Exception:
                            return self.send_json({"ok": False, "error": "Erst den eigenen Locator eintragen (Einstellungen → Station)"}, 400)
                        res = MESH.command("position", lat=round(la, 5), lon=round(lo, 5))
                    elif where == "none":
                        res = MESH.command("position", lat=None, lon=None)
                    elif where == "map":                         # Klick auf die Karte, Genauigkeit wählbar (1.8.132)
                        try:
                            la, lo = float(data.get("lat")), float(data.get("lon"))
                        except (TypeError, ValueError):
                            return self.send_json({"ok": False, "error": "Position fehlt"}, 400)
                        nd = {"exact": 5, "1km": 2, "10km": 1}.get(str(data.get("precision") or ""))
                        if nd is None or not (-90 <= la <= 90 and -180 <= lo <= 180):
                            return self.send_json({"ok": False, "error": "Position oder Genauigkeit ungültig"}, 400)
                        res = MESH.command("position", lat=round(la, nd), lon=round(lo, nd))
                    else:
                        return self.send_json({"ok": False, "error": "unbekannte Position"}, 400)
                elif cmd == "other":                             # Verhalten des Companion (1.8.132)
                    res = MESH.command("other", setting=str(data.get("setting", "")), value=data.get("value"))
                    data = {"setting": data.get("setting"), "value": data.get("value")}
                elif cmd == "path_hash":                         # Kennung im Weg 1/2/3 Byte (1.8.165)
                    res = MESH.command("path_hash", mode=data.get("mode"))
                    if res.get("ok"):                            # der Companion meldet den Wert nicht zurück: merken
                        def _ph(st):
                            st["mesh_path_hash"] = res["mode"]
                        SIO.update(SETTINGS, _ph)
                    data = {"mode": data.get("mode")}
                elif cmd == "radio_profile":                     # Funk: nur mit Dashboard-Passwort (kritisch)
                    if not AUTH.enabled():
                        return self.send_json({"ok": False, "error": "Funkprofil nur mit Passwort fürs Dashboard (Einstellungen → Zugang & Ansicht)"}, 403)
                    import hat as HAT
                    stx, pid = read_json(SETTINGS, {}), str(data.get("profile", ""))
                    if HAT.lora_cfg(stx)["bot"]:                 # Bot über den HAT: die Funkwerte stellt openHop (1.8.240)
                        if pid not in MESH.RADIO_PROFILES:
                            res = {"ok": False, "error": "unbekanntes Profil"}
                        else:
                            f_, b_, sf_, cr_ = MESH.RADIO_PROFILES[pid]
                            HAT.lora_apply(HAT.lora_spec(stx, radio={"freq_hz": int(round(float(f_) * 1e6)), "bw_hz": int(round(float(b_) * 1000)),
                                                                    "sf": int(sf_), "cr": int(cr_)}))
                            res = {"ok": True, "hat": True}
                    else:
                        res = MESH.command("radio_profile", profile=pid)
                    data = {"profile": data.get("profile")}
                elif cmd == "reboot":
                    res = MESH.command("reboot")
                elif cmd == "channel_add":
                    mode = str(data.get("mode") or "public")
                    if mode not in ("public", "new", "join"):
                        return self.send_json({"ok": False, "error": "unbekannte Art"}, 400)
                    if mode != "public" and not AUTH.enabled():  # private Kanäle nur mit geschütztem Dashboard (1.8.124)
                        return self.send_json({"ok": False, "error": "Private Kanäle nur mit Passwort fürs Dashboard (Einstellungen → Zugang & Ansicht)"}, 403)
                    res = MESH.command("channel_add", name=str(data.get("name", ""))[:64], mode=mode,
                                       secret=str(data.get("secret") or "")[:300])
                    if mode != "public":                         # Name und Schlüssel nie ins Protokoll
                        data = {"index": res.get("index")}
                        APPLOG.log("INFO" if res.get("ok") else "WARN", "mesh", "mesh_private_added" if res.get("ok") else "mesh_set_failed",
                                   what="privater Kanal " + ("angelegt" if mode == "new" else "beigetreten"),
                                   **({"error": res.get("error")} if not res.get("ok") else {}))
                        return self.send_json(dict(res, status=MESH.status()), 200 if res.get("ok") else 400)
                elif cmd == "channel_secret":                    # Schlüssel zum Teilen – nur mit Dashboard-Passwort (1.8.124)
                    ip = self.client_ip()
                    if not AUTH.enabled():
                        return self.send_json({"ok": False, "error": "Nur mit Passwort fürs Dashboard"}, 403)
                    if AUTH.login_blocked(ip) or not AUTH.login_attempt(ip, str(data.get("password", ""))):
                        APPLOG.log("WARN", "mesh", "mesh_secret_denied")
                        return self.send_json({"ok": False, "error": "Passwort falsch (nach mehreren Fehlversuchen kurz gesperrt)"}, 403)
                    res = MESH.command("channel_secret", index=int(data.get("index", -1)))
                    if res.get("ok"):
                        APPLOG.log("INFO", "mesh", "mesh_secret_shown")       # ohne Kanal, ohne Schlüssel
                    return self.send_json(res, 200 if res.get("ok") else 400)
                elif cmd == "channel_delete":
                    res = MESH.command("channel_delete", index=int(data.get("index", -1)))
                elif cmd == "send":                              # Nachricht ins Mesh (Kanal oder direkt, 1.8.60)
                    res = MESH.command("send", text=str(data.get("text", ""))[:400], channel=data.get("channel"),
                                       to=str(data.get("to") or "")[:12] or None)
                elif cmd == "advert":                            # Advert versenden
                    res = MESH.command("advert", flood=bool(data.get("flood")))
                else:
                    return self.send_json({"ok": False, "error": "unbekannter Befehl"}, 400)
                if not (res.get("ok") and cmd in ("send", "advert")):   # Gesendetes protokolliert mesh.py selbst (mesh_sent …)
                    APPLOG.log("INFO" if res.get("ok") else "WARN", "mesh", "mesh_set" if res.get("ok") else "mesh_set_failed",
                               what=cmd, **{k: v for k, v in data.items() if k in ("name", "where", "index", "setting", "value", "profile")},
                               **({"error": res.get("error")} if not res.get("ok") else {}))
                return self.send_json(dict(res, status=MESH.status()), 200 if res.get("ok") else 400)
            if path == "/api/wavelog":                         # Einstellungen → Logbuch (Wavelog), 1.8.86
                import wavelog as WL
                act = str(data.get("action") or "save")
                if act == "test":                                # Verbindung prüfen: Version und Standorte
                    c = WL.config(read_json(SETTINGS, {}))
                    url = WL.clean_url(data["url"]) if data.get("url") else c["url"]
                    key = WL.check_key(data["api_key"]) if str(data.get("api_key") or "").strip() else c["api_key"]
                    if not url or not key:
                        raise ValueError("Erst Adresse und Schlüssel eintragen")
                    try:
                        res = WL.test(url, key)
                    except RuntimeError as e:
                        # ohne „https“ eingetragen und das Wavelog spricht nur http (im Heimnetz üblich): damit versuchen
                        alt = "http://" + url[len("https://"):] if url.startswith("https://") and "SSL" in str(e) else None
                        try:
                            if not alt:
                                raise
                            res = WL.test(alt, key)
                            WL.save({"url": alt}, SETTINGS)
                            url = alt
                        except RuntimeError:
                            APPLOG.log("WARN", "wavelog", "wavelog_test_failed", error=str(e))
                            return self.send_json({"ok": False, "error": str(e)}, 400)
                    if WL.config(read_json(SETTINGS, {}))["url"] != url:
                        WL.save({"url": url}, SETTINGS)
                    WL.remember_test(res)
                    APPLOG.log("INFO", "wavelog", "wavelog_test_ok", version=res["version"] or None, stations=len(res["stations"]))
                    return self.send_json({"ok": True, "test": res, "wavelog": WL.public_config(read_json(SETTINGS, {}))})
                if act == "fetch":                               # jetzt abholen (full: alles neu)
                    threading.Thread(target=WL.fetch, args=(read_json(SETTINGS, {}), APPLOG.log), kwargs={"full": bool(data.get("full"))},
                                     daemon=True).start()
                    return self.send_json({"ok": True, "wavelog": dict(WL.public_config(read_json(SETTINGS, {})), fetching=True)})
                st, changed = WL.save(data, SETTINGS)
                if changed:
                    APPLOG.log("INFO", "wavelog", "wavelog_set", what=", ".join(changed))
                    c = WL.config(st)
                    if c["url"] and c["api_key"] and c["stations"] and any(x in changed for x in ("Standorte", "Schlüssel gesetzt", "Adresse")):
                        threading.Thread(target=WL.tick, args=(st, APPLOG.log), daemon=True).start()
                return self.send_json({"ok": True, "wavelog": WL.public_config(st)})
            if path == "/api/xota":                            # Parks & Gipfel: laufende POTA/SOTA-Aktivierungen (1.8.102)
                import xota as XO
                st = read_json(SETTINGS, {})
                c = XO.validate(data, st.get("xota"))
                st["xota"] = c
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "xota_set", **c)
                if c["enabled"]:
                    threading.Thread(target=XO.refresh, args=(read_json(SETTINGS, {}), APPLOG.log), kwargs={"force": True},
                                     daemon=True).start()
                return self.send_json({"ok": True, "xota": XO.status(read_json(SETTINGS, {}))})
            if path == "/api/tropo":                           # Tropo-Karte: ein-/ausschalten (1.8.291)
                import tropo as TR
                on = bool(data.get("enabled"))
                st = read_json(SETTINGS, {})
                if on and not TR.square(st):
                    return self.send_json({"ok": False, "error": "Erst den eigenen Locator eintragen (Einstellungen → Station)"}, 400)
                st["tropo"] = {"enabled": on}
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "tropo_set", enabled=on)
                if on:                                         # gleich holen; die Karte sieht nach
                    threading.Thread(target=TR.refresh, args=(st, APPLOG.log), kwargs={"force": True}, daemon=True).start()
                else:
                    TR.forget()
                return self.send_json({"ok": True, "tropo": TR.view(st)})
            if path == "/api/afutools":                        # Einstellungen → afu.tools
                import afutools as AFT
                try:
                    st = afutools_save(data)
                except ValueError as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
                threading.Thread(target=AFT.refresh, args=(st, APPLOG.log), kwargs={"force": bool(data.get("refresh"))},
                                 daemon=True).start()
                if (data.get("features") or {}).get("wx"):        # gerade eingeschaltet: gleich holen
                    threading.Thread(target=AFT.wx_refresh, args=(st, APPLOG.log), kwargs={"force": True}, daemon=True).start()
                if (data.get("features") or {}).get("spots"):
                    threading.Thread(target=AFT.spots_refresh, args=(st, APPLOG.log), kwargs={"force": True}, daemon=True).start()
                if (data.get("features") or {}).get("los") or "los_locator" in data or "los_height" in data or data.get("refresh"):
                    def _los(st=st):
                        AFT.refresh(st)                            # Relaisliste zuerst (falls neu), dann die erste Runde
                        AFT.los_refresh(st, APPLOG.log)
                    threading.Thread(target=_los, daemon=True).start()
                if (data.get("features") or {}).get("cal"):
                    threading.Thread(target=AFT.cal_refresh, args=(st, APPLOG.log), kwargs={"force": True}, daemon=True).start()
                if (data.get("features") or {}).get("xota") or data.get("refresh"):
                    threading.Thread(target=AFT.xota_refresh, args=(st, APPLOG.log), kwargs={"force": True}, daemon=True).start()
                return self.send_json({"ok": True, "settings": load_settings()})
            if path == "/api/afutools/refresh":                # jetzt abrufen
                import afutools as AFT
                d = AFT.refresh(read_json(SETTINGS, {}), APPLOG.log, force=True)
                AFT.wx_refresh(read_json(SETTINGS, {}), APPLOG.log, force=True)
                AFT.cal_refresh(read_json(SETTINGS, {}), APPLOG.log, force=True)
                AFT.spots_refresh(read_json(SETTINGS, {}), APPLOG.log, force=True)
                AFT.xota_refresh(read_json(SETTINGS, {}), APPLOG.log, force=True)
                threading.Thread(target=AFT.los_refresh, args=(read_json(SETTINGS, {}), APPLOG.log), daemon=True).start()
                return self.send_json({"ok": not d.get("error"), "error": d.get("error"), "settings": load_settings()})
            if path == "/api/own-frequencies":                 # Einstellungen → Eigene Frequenzen
                try:
                    res = save_own_frequencies(data.get("items"))
                except ValueError as e:
                    return self.send_json({"ok": False, "error": str(e)}, 400)
                APPLOG.log("INFO", "webapp", "own_frequencies_set", count=len(res),
                           items=", ".join(f"{x['name']} {x['freq_hz'] / 1e6:.4f}" for x in res)[:300])
                return self.send_json({"ok": True, "settings": load_settings()})
            if path == "/api/mesh/board/delete":                # Beiträge am schwarzen Brett aus der Liste löschen (1.8.130)
                ids, board = data.get("ids"), data.get("board")
                if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, int) for i in ids)):
                    return self.send_json({"ok": False, "error": "Auswahl ungültig"}, 400)
                if not ids and not (isinstance(board, str) and board):
                    return self.send_json({"ok": False, "error": "Nichts ausgewählt"}, 400)
                n = MESH.delete_board(ids=ids or None, board=None if ids else board)
                APPLOG.log("INFO", "mesh", "mesh_board_deleted", count=n, what="Auswahl" if ids else "alle")
                return self.send_json({"ok": True, "deleted": n})
            if path == "/api/mesh/server":                      # Repeater/Room-Server am USB verwalten
                key, cmd = str(data.get("key", "")), str(data.get("cmd", ""))
                kw = {}
                if cmd == "position":
                    if data.get("where") == "locator":
                        try:
                            import satellites as SAT
                            la, lo = SAT.locator_to_latlon((load_settings().get("my_locator") or "").strip()[:6])
                        except Exception:
                            return self.send_json({"ok": False, "error": "Erst den eigenen Locator eintragen (Einstellungen → Station)"}, 400)
                        kw = {"lat": round(la, 5), "lon": round(lo, 5)}
                    elif data.get("where") == "map":                 # Klick auf die Karte, Genauigkeit wählbar (1.8.129)
                        try:
                            la, lo = float(data.get("lat")), float(data.get("lon"))
                        except (TypeError, ValueError):
                            return self.send_json({"ok": False, "error": "Position fehlt"}, 400)
                        nd = {"exact": 5, "1km": 2, "10km": 1}.get(str(data.get("precision") or ""))
                        if nd is None or not (-90 <= la <= 90 and -180 <= lo <= 180):
                            return self.send_json({"ok": False, "error": "Position oder Genauigkeit ungültig"}, 400)
                        kw = {"lat": round(la, nd), "lon": round(lo, nd)}
                    else:
                        kw = {"lat": None, "lon": None}
                elif cmd in ("name", "owner_info", "post"):
                    kw = {"name": str(data.get("name", ""))} if cmd == "name" else {"text": str(data.get("text", ""))}
                elif cmd == "guest_password":
                    kw = {"password": str(data.get("password", ""))}
                elif cmd == "read_only":
                    kw = {"on": bool(data.get("on"))}
                elif cmd == "set":                               # Verhalten/Erweitert (1.8.129)
                    kw = {"setting": str(data.get("key_name", "")), "value": str(data.get("value", ""))}
                elif cmd == "path_hash":                         # Kennung im Weg 1/2/3 Byte (1.8.165)
                    res = MESH.command("path_hash", mode=data.get("mode"))
                    if res.get("ok"):                            # der Companion meldet den Wert nicht zurück: merken
                        def _ph(st):
                            st["mesh_path_hash"] = res["mode"]
                        SIO.update(SETTINGS, _ph)
                    data = {"mode": data.get("mode")}
                elif cmd == "radio_profile":                     # Funk: nur mit Dashboard-Passwort (kritisch)
                    if not AUTH.enabled():
                        return self.send_json({"ok": False, "error": "Funkprofil nur mit Passwort fürs Dashboard (Einstellungen → Zugang & Ansicht)"}, 403)
                    kw = {"profile": str(data.get("profile", ""))}
                elif cmd == "scope":                             # Standard-Region (1.8.186)
                    kw = {"name": str(data.get("name") or "")[:40]}
                elif cmd not in ("advert", "acl", "reboot", "clear_stats"):
                    return self.send_json({"ok": False, "error": "unbekannter Befehl"}, 400)
                res = MESH.server_command(key, cmd, timeout=40 if cmd == "set" else 15, **kw)
                if cmd != "acl":                                 # Passwörter nie ins Protokoll
                    APPLOG.log("INFO" if res.get("ok") else "WARN", "mesh", "mesh_server_set" if res.get("ok") else "mesh_server_set_failed",
                               what=cmd, **({"setting": kw["setting"], "value": kw["value"]} if cmd == "set" else {}),
                               **({"profile": kw["profile"]} if cmd == "radio_profile" else {}),
                               **({"region": kw["name"] or "–"} if cmd == "scope" else {}),
                               **({"error": res.get("error")} if not res.get("ok") else {}))
                return self.send_json(dict(res, status=MESH.status()), 200 if res.get("ok") else 400)
            if path == "/api/mesh/port":
                port = str(data.get("port", "auto")).strip() or "auto"
                if port.startswith("dev:"):              # Kennung aus der Auswahl (1.8.207: kein Pfad mit MAC im Dashboard)
                    port = MESH.port_from_id(port, also=[mesh_port()]) or ""
                    if not port:
                        return self.send_json({"ok": False, "error": "Gerät nicht gefunden – steckt es noch?"}, 400)
                elif port not in ("auto", "off") and not port.startswith("/dev/"):
                    return self.send_json({"ok": False, "error": "Ungültiger Anschluss"}, 400)
                st = read_json(SETTINGS, {})
                st["mesh_port"] = port
                write_json(SETTINGS, st)
                _MESH_PORT["t"] = 0
                dev = port not in ("auto", "off")
                pub = MESH.port_id(port) if dev else port
                APPLOG.log("INFO", "webapp", "mesh_port_set", port=MESH.port_name(port) if dev else port)
                return self.send_json({"ok": True, "port": pub})
            if path == "/api/band-profiles":                 # Profile in „Bänder & Betriebsarten“ (1.8.145)
                return self.send_json({"ok": True, "settings": band_profile_action(str(data.get("action") or ""), data.get("name"))})
            if path == "/api/settings":
                res = save_settings(data)
                if any(k.startswith("sat_") or k == "selected_segments" for k in data):
                    _ov_cache["slow"] = None                     # Überflüge auf der Übersicht gleich neu (1.8.133)
                if "time_mode" in data:
                    APPLOG.log("INFO", "webapp", "time_mode_set", mode=data["time_mode"])
                if "station_name" in data:                   # Rechnername im Netz mitziehen
                    import station as STN
                    import netheal as NH
                    want = STN.hostname_for(res.get("station_name"))
                    old_host = __import__("socket").gethostname()
                    ok, out_ = NH.helper("hostname", want, timeout=30)
                    new_host = __import__("socket").gethostname()
                    if ok and new_host != old_host:                 # Sicherungsordner auf USB/Freigabe mitnehmen
                        try:
                            import storage as STO
                            STO.follow_rename(old_host, new_host, APPLOG.log)
                        except Exception as e:
                            APPLOG.log("WARN", "storage", "backup_dir_rename_failed", old=old_host, new=new_host,
                                       error=f"{type(e).__name__}: {e}")
                    APPLOG.log("INFO" if ok else "WARN", "webapp", "station_renamed", name=res.get("station_name"),
                               hostname=want, ok=ok, error=None if ok else out_[-200:])
                    res = dict(res, station_hostname=__import__("socket").gethostname(),
                               hostname_error=None if ok else (out_.splitlines() or ["Rechnername nicht geändert"])[-1])
                # Satelliten eingeschaltet oder Auswahl/Prioritäten geändert: 60 s Bedenkzeit, bevor ein Überflug
                # startet und dafür womöglich einen Scan unterbricht
                tb = data.get("toggle_band") if isinstance(data.get("toggle_band"), dict) else {}
                if (tb.get("name") == "Satelliten" and tb.get("on")) or "Satelliten" in (data.get("selected_segments") or {}) \
                        or "sat_prio" in data or "sat_horizon" in data or "sat_min_el" in data \
                        or (data.get("toggle_segment") or {}).get("band") == "Satelliten":
                    write_json(BASE / "data" / "sat_arm.json", {"until": time.time() + 60})
                    APPLOG.log("INFO", "webapp", "satellites_arming", wait_s=60)
                return self.send_json({"ok": True, "settings": res})
            if path == "/api/wsjtx-udp":
                import wsjtx_udp as WX
                st = read_json(SETTINGS, {})
                c = dict(st.get("wsjtx_udp") or {})
                if "enabled" in data:
                    c["enabled"] = bool(data["enabled"])
                if "targets" in data:
                    tl = WX.parse_targets(data["targets"])                 # prüft die Schreibweise
                    c["targets"] = ", ".join(f"{h}:{p}" for h, p in tl)
                if data.get("ident"):
                    c["ident"] = str(data["ident"]).strip()[:32]
                if "per_band" in data:
                    c["per_band"] = bool(data["per_band"])
                if c.get("enabled") and not c.get("targets"):
                    raise ValueError("Mindestens ein Ziel eintragen, z. B. 192.168.178.50:2237")
                st["wsjtx_udp"] = c
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "wsjtx_udp_set", enabled=c.get("enabled"), targets=c.get("targets"),
                           per_band=c.get("per_band", True) is not False)
                def _last_ft8():                         # Band des letzten FT8-Treffers (nach einem Neustart)
                    db = db_connect()
                    try:
                        for r in db.execute("SELECT rf_hz FROM peak WHERE lower(mode)='ft8' ORDER BY id DESC LIMIT 20"):
                            d = WX.dial_of(r["rf_hz"])
                            if d:
                                return d, "FT8"
                    finally:
                        db.close()
                    return None
                res = WX.test(c["targets"], c.get("ident") or "Hesperos DX", fallback=_last_ft8) \
                    if data.get("test") and c.get("targets") else None
                return self.send_json({"ok": True, "config": WX.cfg(), "test": res})
            if path == "/api/hold":
                # nach Stromausfall: „Weiterlaufen lassen“ bzw. Einstellung „anhalten“/„weiterlaufen“
                import powerhold as PH
                if data.get("release"):
                    PH.release("Dashboard", log=APPLOG.log)
                if "mode" in data:
                    if data["mode"] not in ("hold", "run"):
                        raise ValueError("„hold“ oder „run“")
                    st = read_json(SETTINGS, {})
                    st["after_power_loss"] = data["mode"]
                    write_json(SETTINGS, st)
                    APPLOG.log("INFO", "webapp", "after_power_loss_set", mode=data["mode"])
                return self.send_json({"ok": True, "hold": PH.active(), "mode": PH.mode()})
            if path == "/api/sat/prio-reset":
                # Grundeinstellung (1.8.112): eigene Prioritäten und „immer zuerst“ weg, Strahl bevorzugen wieder an,
                # Statistik gelöscht – die Bewertung fängt von vorn an. Auswahl, Horizont und Mindesthöhe bleiben.
                import satellites as SAT

                def _reset(st):
                    n = len(st.get("sat_prio") or {})
                    st["sat_prio"] = {}
                    st["sat_beam_prefer"] = True
                    return n
                n = SIO.update(SETTINGS, _reset)
                SAT.reset_stats()
                APPLOG.log("INFO", "webapp", "sat_prio_reset", own=n)
                return self.send_json({"ok": True, "settings": load_settings()})
            if path == "/api/sat/tle-fetch":
                return self.send_json({"ok": True, "started": tle_fetch_now()})
            if path == "/api/sat/arm":
                # „sofort“: Bedenkzeit beenden
                write_json(BASE / "data" / "sat_arm.json", {"until": 0})
                APPLOG.log("INFO", "webapp", "satellites_armed_now")
                return self.send_json({"ok": True})
            if path == "/api/scan-now":
                r = scan_now()
                if r.get("nothing"):                           # kein Fehler, nur ein Hinweis (1.8.285)
                    return self.send_json({"ok": True, "nothing": True, "note": r["error"]})
                return self.send_json(r, 409 if r.get("live") else 200)
            if path == "/api/scan-stop":
                # angeforderter Scan, der noch wartet (z. B. auf einen Überflug): nur die Anforderung verwerfen –
                # nie den Überflug abbrechen (1.8.34)
                st0 = read_json(STATUSFILE, {})
                if st0.get("state") == "queued" and not scan_running():
                    TRIGGER.unlink(missing_ok=True)
                    (BASE / "data" / "scan_cancel.trigger").write_text(str(time.time()))
                    write_json(STATUSFILE,
                               {"state": "cancelled", "phase": "cancelled", "progress": 0, "message": "Angeforderter Scan verworfen",
                                "run_id": None, "started_at": None, "updated_at": now_iso()})
                    APPLOG.log("INFO", "webapp", "scan_request_cancelled", ip=self.client_ip())
                    return self.send_json({"ok": True, "what": "request"})
                # Satellitenaufnahme? Dann die abbrechen (sie wertet das bisher Aufgenommene noch aus)
                import signal
                rec = BASE / "data" / "sat_rec.pid"
                try:
                    rpid = int(rec.read_text().strip())
                    os.kill(rpid, signal.SIGTERM)
                    APPLOG.log("WARN", "webapp", "satellite_stop_requested", pid=rpid)
                    return self.send_json({"ok": True, "what": "satellite"})
                except (OSError, ValueError):
                    rec.unlink(missing_ok=True)
                st = read_json(STATUSFILE, {})
                if st.get("phase") == "satellite" and st.get("state") == "running":
                    return self.send_json({"ok": False, "error": "Der Überflug wird gerade ausgewertet – der Empfänger ist schon frei."}, 409)
                pidf = BASE / "data" / "scan.pid"
                try:
                    pid = int(pidf.read_text().strip())
                except Exception:
                    return self.send_json({"ok": False, "error": "Kein laufender Scan gefunden"}, 409)
                import signal
                try:
                    __import__("os").kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pidf.unlink(missing_ok=True)
                    return self.send_json({"ok": False, "error": "Scanprozess existiert nicht mehr"}, 409)
                APPLOG.log("WARN", "webapp", "scan_stop_requested", pid=pid)
                return self.send_json({"ok": True})
            if path == "/api/interference":
                return self.send_json(interference_set(data))
            if path == "/api/telegram-chats":
                # Chat-ID ermitteln: Telegram nach den letzten Nachrichten an den Bot fragen
                tok = str(data.get("token") or "").strip()
                if not tok or "•" in tok:
                    tok = str((read_json(SETTINGS, {}).get("notify") or {}).get("tg_token") or "").strip()
                if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{20,}", tok):
                    raise ValueError("Bot-Token fehlt oder hat nicht das Format 123456:ABC…")
                import urllib.request, urllib.error
                try:
                    with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=15) as r:
                        res = json.loads(r.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    raise ValueError("Telegram lehnt den Token ab – bitte prüfen" if e.code in (401, 404)
                                     else f"Telegram: HTTP {e.code}")
                except OSError as e:
                    raise ValueError(f"Telegram nicht erreichbar: {e}")
                chats = {}
                for u in res.get("result", []):
                    m = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
                    c = m.get("chat") or {}
                    if c.get("id") is not None:
                        chats[c["id"]] = {"id": c["id"], "type": c.get("type"),
                                          "name": c.get("title") or " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x)
                                          or c.get("username") or ""}
                return self.send_json({"chats": list(chats.values())})
            if path == "/api/push-test":
                raw = read_json(SETTINGS, {}).get("notify") or {}
                if not NOTIFY.push_on(raw):
                    raise ValueError("Push ist nicht eingerichtet")
                NOTIFY.send_push("Hesperos DX", "Testnachricht – Push funktioniert. 73!", raw)
                APPLOG.log("INFO", "notify", "test_push_sent", via=raw.get("push"))
                return self.send_json({"ok": True})
            if path == "/api/notify-test":
                raw = read_json(SETTINGS, {}).get("notify") or {}
                NOTIFY.send_mail("Testnachricht", "Der Mailversand von Hesperos DX funktioniert.\n", raw)
                APPLOG.log("INFO", "notify", "test_mail_sent", to=raw.get("mail_to"))
                return self.send_json({"ok": True})
            if path == "/api/live/start":
                pool_manual(data.get("freq_hz"), data.get("mode"))    # von Hand: Frequenzpool endet (1.8.228)
                auto_manual(data.get("freq_hz"))                      # … und der Automatikbetrieb (1.8.231)
                return self.send_json({"ok": True, "live": watch_keep(live_start(data), data)})
            if path == "/api/ft8/start":                        # FT8-Ansicht: Band und Betriebsart (1.8.294)
                return self.send_json(dict(ft8_start(data), ok=True))
            if path == "/api/live/pool":                       # Frequenzpool einstellen (1.8.228)
                pool_set(data)
                return self.send_json(dict(pool_info(), ok=True))
            if path == "/api/live/pool/start":
                d = pool_start()
                return self.send_json(dict(d, ok=True, live=_live.status() if (_live and _live.running) else None))
            if path == "/api/live/pool/stop":                    # ganzer Stand wie beim Start (1.8.235: vorher nur
                pool_stop(stop_live=bool(data.get("stop_live", True)))     # „aus“ – das Dashboard meldete „c.entries“)
                return self.send_json(dict(pool_info(), ok=True))
            if path == "/api/antennas":
                import antennas as AN
                d = AN.set_profiles(data.get("profiles"))
                APPLOG.log("INFO", "webapp", "antenna_profiles_saved", n=len(d["profiles"]))
                return self.send_json(dict(d, current=AN.current(), receivers=receivers_summary()))
            if path == "/api/antennas/attach":               # welche Antenne hängt an welchem Empfänger (1.8.277)
                import antennas as AN
                AN.attach(str(data.get("device")), data.get("id"),
                          log=lambda lv, comp, ev, **k: APPLOG.log(lv, comp, ev, ip=self.client_ip(), **k))
                _bg_state["hw_t"] = 0.0                       # Frequenzpool: neue Aufteilung gleich, nicht erst nach 1 min
                return self.send_json(dict(AN.load(), ok=True, current=AN.current(), schedule=AN.schedule_antenna(),
                                           receivers=receivers_summary()))
            if path == "/api/antennas/select":
                import antennas as AN
                prof = AN.select(str(data.get("target")), str(data.get("id")),
                                 log=lambda lv, comp, ev, **k: APPLOG.log(lv, comp, ev, ip=self.client_ip(), **k))
                return self.send_json({"ok": True, "profile": prof, "current": AN.current(), "at": AN.load().get("at") or {}})
            if path == "/api/services/restart":
                import services as SV
                unit = str(data.get("unit", ""))
                if unit == "reboot":
                    APPLOG.log("WARN", "webapp", "reboot_requested", ip=self.client_ip())
                    threading.Thread(target=SV.reboot, daemon=True).start()
                    return self.send_json({"ok": True, "reboot": True})
                if unit == "poweroff":                                  # 1.8.256: Pi herunterfahren (Rückfrage im Dashboard)
                    import trx as TRX
                    if TRX.tx_state().get("active"):                    # aus mitten in der Sendung: PTT bliebe womöglich gedrückt
                        raise ValueError("Das Funkgerät sendet gerade – erst ■ STOPP, dann herunterfahren")
                    if AUTO.get("state"):
                        raise ValueError("Die SSTV-Automatik läuft – erst beenden, dann herunterfahren")
                    if not SV.poweroff_ok():
                        raise ValueError("Herunterfahren ist noch nicht freigegeben – das Update legt die nötige sudo-Regel an")
                    APPLOG.log("WARN", "webapp", "shutdown_requested", ip=self.client_ip())
                    threading.Thread(target=SV.poweroff, daemon=True).start()
                    return self.send_json({"ok": True, "poweroff": True})
                SV.restart(unit, log=lambda lv, comp, ev, **d: APPLOG.log(lv, "webapp", ev, ip=self.client_ip(), **d))
                return self.send_json({"ok": True})
            if path == "/api/live/watch":
                until = 0.0
                u = str(data.get("until") or "").strip()
                if u:                                                   # „07:00“ = nächstes Mal 07:00 Uhr
                    hh, mm = (int(x) for x in u.split(":"))
                    if __import__("timefmt").mode() == "utc":             # Eingabe in der eingestellten Zeit
                        import calendar
                        g = time.gmtime()
                        t = calendar.timegm((g.tm_year, g.tm_mon, g.tm_mday, hh, mm, 0, 0, 0, 0))
                    else:
                        lt = time.localtime()
                        t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
                    until = t if t > time.time() + 60 else t + 86400
                w = watch_set(bool(data.get("on")), until)
                return self.send_json({"ok": True, "watch": w})
            if path == "/api/live/decoder":
                kind = str(data.get("kind", "auto"))
                with _live_lock:
                    import live_decode as LDK                   # alle Dekoder des Live-Empfangs (vorher fehlten CW,
                    _live_dec_kind[0] = kind if kind in LDK.KINDS else "auto"   # RTTY, SSTV, NAVTEX, Wetterfax)
                    if _live and _live.running:
                        _live.dec.set_kind(_live_dec_kind[0])
                watch_follow(kind=_live_dec_kind[0])                  # Dauerwache nimmt den Dekoder mit (1.8.219)
                return self.send_json({"ok": True, "kind": _live_dec_kind[0]})
            if path == "/api/live/record":
                with _live_lock:
                    if not (_live and _live.running):
                        raise ValueError("Kein Live-Empfang aktiv")
                    _live.dec.record(bool(data.get("on")))
                    return self.send_json({"ok": True, "decode": _live.dec.status()})
            if path == "/api/live/stop":
                return self.send_json({"ok": True, "live": live_stop()})
            if path == "/api/live/tune":
                if data.get("freq_hz"):
                    live_freq_check(data["freq_hz"])            # Tippfehler (z. B. kHz ins MHz-Feld) abweisen (1.8.197)
                if data.get("freq_hz") or data.get("mode"):
                    pool_manual(data.get("freq_hz") or _pool.get("f"), data.get("mode"))   # Frequenzpool endet (1.8.228)
                    if data.get("freq_hz"):
                        auto_manual(data.get("freq_hz"))              # … und der Automatikbetrieb (1.8.231)
                # andere Frequenz außerhalb des Geräts (z. B. von Kurzwelle auf 70 cm): Live mit dem passenden Gerät
                # neu starten – vorher bekam die PMSDR 437 MHz geschickt („FreqProgSi570: error in calculation“)
                if data.get("freq_hz") and _live and _live.running:
                    f = int(float(data["freq_hz"]))
                    want = live_device_for(f)
                    if want != _live.device:
                        st = live_start({"freq_hz": f, "mode": data.get("mode") or _live.mode,
                                         "squelch_db": data.get("squelch_db", _live.squelch_db), "device": want})
                        if _watch_cfg():                   # Dauerwache auf das andere Gerät mitnehmen (1.8.219)
                            with _live_lock:
                                if _live:
                                    _live.keep_alive = True
                            watch_follow(f, data.get("mode") or _live.mode)
                        return self.send_json({"ok": True, "live": st, "device_changed": want})
                with _live_lock:
                    if not (_live and _live.running):
                        raise ValueError("Kein Live-Empfang aktiv")
                    retuned = None
                    if data.get("freq_hz") and data.get("direct"):        # nur eingetippt, nicht beim Durchstimmen
                        import live_decode as LDK
                        f0 = int(float(data["freq_hz"]))
                        fix = LDK.utility_dial(f0, data.get("mode") or _live.mode, _live_dec_kind[0])   # 1.8.157
                        if fix:
                            retuned = {"from": f0, "to": fix[0], "kind": fix[1]}
                            data["freq_hz"] = fix[0]
                            APPLOG.log("INFO", "live", "live_retuned", kind=fix[1], from_hz=f0, to_hz=fix[0])
                    if data.get("freq_hz"):
                        check_not_restricted(float(data["freq_hz"]))
                    _live.tune(data.get("freq_hz"), data.get("mode"), data.get("squelch_db"),
                               _gain_value(data["gain"]) if data.get("gain") not in (None, "") else None)
                    live_state_update({"freq_hz": data.get("freq_hz"), "mode": data.get("mode")})
                    watch_follow(data.get("freq_hz"), data.get("mode"), gain=getattr(_live, "gain", None),
                                 keep_gain=data.get("gain") not in (None, ""))      # Dauerwache zieht mit (1.8.219)
                    return self.send_json({"ok": True, "live": _live.status(), **({"retuned": retuned} if retuned else {})})
            if path == "/api/beacons":                           # Baken-Monitor (1.8.242, Pool 1.8.243)
                import beacons as BC
                act = str(data.get("action") or "")
                st_b = read_json(SETTINGS, {})
                old = st_b.get("beacons") if isinstance(st_b.get("beacons"), dict) else {}
                if act == "settings":
                    new = BC.validate(data, old)
                    SIO.update(SETTINGS, lambda st_: st_.__setitem__("beacons", new))
                    APPLOG.log("INFO", "webapp", "beacon_settings", enabled=new["enabled"], interval_h=new["interval_h"],
                               per_round=new["per_round"], bands=",".join(new["bands"]), ncdxf=new["ncdxf"], beacons=len(new["entries"]), ip=self.client_ip())
                    return self.send_json(dict(beacons_info(""), ok=True))
                if act == "hf":                                  # Kurzwellenbake an- oder abgehakt (1.8.305)
                    if not isinstance(data.get("on"), bool):
                        raise ValueError("an oder aus fehlt")
                    call, band = str(data.get("call") or "")[:20], str(data.get("band") or "")[:10]
                    ents, changed = BC.hf_toggle(BC.cfg(st_b)["entries"], call, band, data["on"])
                    if changed:
                        new = BC.validate({"entries": ents}, old)
                        SIO.update(SETTINGS, lambda st_: st_.__setitem__("beacons", new))
                        APPLOG.log("INFO", "webapp", "beacon_hf", call=call, band=band, on=data["on"], beacons=len(ents), ip=self.client_ip())
                    return self.send_json(dict(beacons_info(""), ok=True, changed=changed))
                if act in ("nearby", "paste"):                   # Baken im Umkreis eintragen / Liste einfügen (1.8.243)
                    c = BC.cfg(st_b)
                    if act == "nearby":
                        r = data.get("radius_km", c["radius_km"])
                        if r not in BC.RADII:
                            raise ValueError("Umkreis: " + ", ".join(map(str, BC.RADII)) + " km")
                        found = BC.nearby(st_b.get("my_locator") or "", r)
                        ents, added, dup, full = BC.merge(c["entries"], [BC.from_list(b) for b in found])
                        new = BC.validate({"entries": ents, "radius_km": r}, old)
                        extra = {"found": len(found)}
                    else:
                        text = str(data.get("text") or "")
                        if len(text) > 20000:
                            raise ValueError("Liste zu lang (höchstens 20 000 Zeichen)")
                        got, errors = BC.parse_paste(text)
                        ents, added, dup, full = BC.merge(c["entries"], got)
                        new = BC.validate({"entries": ents}, old)
                        extra = {"errors": [{"line": n, "why": w} for n, w in errors[:10]], "n_errors": len(errors)}
                    SIO.update(SETTINGS, lambda st_: st_.__setitem__("beacons", new))
                    if act == "nearby":
                        APPLOG.log("INFO", "webapp", "beacon_nearby", radius_km=new["radius_km"], found=extra["found"], added=added,
                                   full=full or None, ip=self.client_ip())
                    else:
                        APPLOG.log("INFO", "webapp", "beacon_paste", added=added, dup=dup or None, full=full or None,
                                   errors=extra["n_errors"] or None, ip=self.client_ip())
                    return self.send_json(dict(beacons_info(""), ok=True, added=added, dup=dup, full=full, **extra))
                if act == "run":                                 # jetzt eine Runde (NCDXF: ab dem nächsten 10-s-Platz)
                    if _beacon["running"]:
                        raise ValueError("Die Bakenrunde läuft schon")
                    c = BC.cfg(st_b)
                    items, _ = beacon_plan(c, st_b, time.time())
                    if items and items[0]["kind"] == "ncdxf":    # 1.8.281: vorher bis 3 min Warten auf den 3-min-Takt
                        t0 = BC.next_slot(time.time() + BEACON_NOW_S)
                    else:
                        t0 = int(time.time()) + 3
                    why = beacon_start(t0, c, "von Hand")
                    if why:
                        raise ValueError(why)
                    return self.send_json(dict(beacons_info(""), ok=True))
                if act == "stop":
                    if _beacon["running"]:
                        _beacon["stop"] = True
                        APPLOG.log("INFO", "webapp", "beacon_round_stopped", ip=self.client_ip())
                    return self.send_json(dict(beacons_info(""), ok=True))
                if act == "web":                                 # Monat jetzt auf die Webseite (1.8.246)
                    import wpbeacons as WB
                    if not WB.enabled(st_b):
                        raise ValueError("Erst unter Einstellungen → Webseite (WordPress) „Baken auf die Webseite“ anhaken (mit Adresse, Benutzer und Anwendungspasswort)")
                    m = _beacon_month(str(data.get("month") or ""))
                    try:
                        r = WB.send(m, st_b, log=_beacon_web_log)
                    except (RuntimeError, ConnectionError) as e:
                        raise ValueError(str(e))
                    return self.send_json(dict(beacons_info(m), ok=True, web_result=r))
                if act == "send":                                # ans Postfach: CSV per Mail/Telegram
                    m, call = _beacon_month(str(data.get("month") or "")), str(data.get("call") or "").upper()
                    if call and not _beacon_known(call, m):
                        raise ValueError("Unbekannte Bake")
                    nc = NOTIFY.cfg()
                    if not (nc.get("enabled") or nc.get("push") == "telegram"):
                        raise ValueError("Erst Mail oder Telegram einrichten (Einstellungen → Melden)")
                    NOTIFY.send_document(f"Baken {call or 'alle'} {m}", f"hesperosdx_baken_{m}{'_' + call if call else ''}.csv",
                                         BC.csv_text(m, call or None))
                    APPLOG.log("INFO", "webapp", "beacon_sent", call=call or None, month=m, ip=self.client_ip())
                    return self.send_json({"ok": True})
                raise ValueError("Aktion: settings, hf, nearby, paste, run, stop, web oder send")
            if path == "/api/hat":                               # HAT an der Stiftleiste (1.8.234)
                import hat as HAT
                act = str(data.get("action") or "")
                st = read_json(SETTINGS, {})
                c = dict(st["hat"]) if isinstance(st.get("hat"), dict) else {}
                if act == "settings":
                    changed = []
                    if "model" in data:
                        m = str(data.get("model") or "")
                        if m and m not in HAT.MODELS:
                            raise ValueError("Unbekanntes Modell")
                        if m != c.get("model", ""):
                            c["model"] = m
                            changed.append(f"Modell: {m or 'keins'}")
                    if "pos_src" in data:
                        v = "own" if data.get("pos_src") == "own" else "gps"
                        if v != c.get("pos_src", "gps"):
                            c["pos_src"] = v
                            changed.append("Standort vom GPS" if v == "gps" else "eigene Koordinaten")
                    if "own_pos" in data:                        # genaue Position: nie protokolliert, nie zurückgegeben
                        t = str(data.get("own_pos") or "").strip()
                        if t:
                            c["own_lat"], c["own_lon"] = HAT.parse_pos(t)
                            changed.append("eigene Koordinaten gesetzt")
                        elif "own_lat" in c or "own_lon" in c:
                            c.pop("own_lat", None)
                            c.pop("own_lon", None)
                            changed.append("eigene Koordinaten entfernt")
                    if "advert_pos" in data:
                        v = bool(data.get("advert_pos"))
                        if v != bool(c.get("advert_pos", False)):
                            c["advert_pos"] = v
                            changed.append("Position im Advert " + ("an" if v else "aus"))
                    note = None
                    if changed:
                        st["hat"] = c
                        write_json(SETTINGS, st)
                        APPLOG.log("INFO", "webapp", "hat_set", changes="; ".join(changed))
                        lo = HAT.lora_status()
                        if lo.get("installed") and any(x.startswith(("Position im Advert", "eigene Koordinaten", "Standort vom GPS"))
                                                       for x in changed):
                            try:                                 # Standort fürs Advert an openHop (1.8.236)
                                HAT.lora_apply(HAT.lora_spec(st, _usb_node()))
                            except (ValueError, RuntimeError) as e:
                                note = f"openHop: {e}"
                    return self.send_json({"ok": True, "changed": changed, "note": note, "hat": HAT.status(st, do_probe=False)})
                if act == "setup":
                    model = str(data.get("model") or "")
                    rs = HAT.setup(model)
                    c["model"] = model
                    st["hat"] = c
                    write_json(SETTINGS, st)
                    APPLOG.log("WARN", "webapp", "hat_setup_started", model=model, ip=self.client_ip())
                    return self.send_json({"ok": True, "run": rs})
                if act == "probe":                               # ohne Funk: SPI, Chip-Auswahl, TCXO, GPS, Uhr
                    lo = HAT.lora_status(force=True)
                    d, lora_note = None, None
                    if HAT.boot_state()["spi"] and HAT.helper_ok():
                        was_on = bool(lo.get("active"))
                        if was_on:                               # 1.8.238: openHop kurz anhalten, prüfen, Ergebnis an
                            HAT.lora_run(False)                  # openHop geben, wieder starten
                        try:
                            d = HAT.probe()
                            want = {"cs": d.get("cs"), "tcxo": d.get("tcxo"), "gpio_chip": d.get("gpio_chip")} if d and d.get("ok") else None
                            if want and want["cs"] and c.get("chip") != want:
                                c["chip"] = want                 # für openHop gemerkt (1.8.236)
                                st["hat"] = c
                                write_json(SETTINGS, st)
                            if want and lo.get("installed"):
                                HAT.lora_apply(HAT.lora_spec(st, _usb_node()))
                                lora_note = "applied"
                        finally:
                            if was_on:
                                HAT.lora_run(True)
                                lora_note = lora_note or "restarted"
                    HAT.gps_info(force=True)
                    out = HAT.status(st, do_probe=False)
                    g = out.get("gps") or {}
                    APPLOG.log("INFO", "webapp", "hat_probe", chip=(d or {}).get("chip"), cs=(d or {}).get("cs"),
                               tcxo=(d or {}).get("tcxo"), gpio_chip=(d or {}).get("gpio_chip"),
                               sync_ce0=(d or {}).get("sync_ce0"), sync_gpio21=(d or {}).get("sync_gpio21"),
                               spi_error=(d or {}).get("error"), fix=g.get("fix"), sats=g.get("used"), lora=lora_note)
                    return self.send_json({"ok": True, "lora": lora_note, "hat": out})
                if act == "lora_install":                        # openHop installieren (1.8.236) – ohne Senden
                    if not c.get("model"):
                        raise ValueError("Erst den HAT einrichten")
                    if not HAT.boot_state()["spi"]:
                        raise ValueError("Erst einrichten und neu starten – SPI ist noch aus")
                    HAT.lora_install()
                    APPLOG.log("WARN", "webapp", "lora_install_started", ip=self.client_ip())
                    return self.send_json({"ok": True, "hat": HAT.status(st, do_probe=False)})
                if act == "lora_set":                            # Name, Senden erlauben – geht sofort an openHop
                    lc = dict(c.get("lora") or {}) if isinstance(c.get("lora"), dict) else {}
                    changed = []
                    if "name" in data:
                        v = str(data.get("name") or "").strip()
                        if len(v) > 32 or any(ord(ch) < 32 or ord(ch) == 127 for ch in v):
                            raise ValueError("Name: höchstens 32 Zeichen ohne Steuerzeichen")
                        if v != lc.get("name", ""):
                            lc["name"] = v
                            changed.append("Name")
                    if "tx" in data:
                        v = bool(data.get("tx"))
                        if v and not HAT.chip(st):
                            raise ValueError("Senden erst, wenn die Prüfung den Funkchip gefunden hat")
                        if v != bool(lc.get("tx", False)):
                            lc["tx"] = v
                            changed.append("Senden erlaubt" if v else "Senden aus")
                    if "tx_dbm" in data:                         # Sendeleistung (1.8.301)
                        v = data.get("tx_dbm")
                        if isinstance(v, bool) or v not in HAT.TX_CHOICES:
                            raise ValueError("Sendeleistung: " + ", ".join(str(x) for x in HAT.TX_CHOICES) + " dBm")
                        if v != lc.get("tx_dbm") or v != (HAT.lora_status().get("config") or {}).get("tx_dbm"):
                            lc["tx_dbm"] = v
                            changed.append(f"Sendeleistung {v} dBm")
                    if changed:
                        lo = HAT.lora_status(force=True)
                        if not lo.get("installed"):
                            raise ValueError("openHop ist nicht installiert")
                        c["lora"] = lc
                        st["hat"] = c
                        HAT.lora_apply(HAT.lora_spec(st, _usb_node()))
                        write_json(SETTINGS, st)                 # erst nach dem Übernehmen: sonst stünde „Senden“ falsch da
                        APPLOG.log("WARN" if "Senden erlaubt" in changed else "INFO", "webapp", "lora_set",
                                   changes="; ".join(changed), ip=self.client_ip())
                    return self.send_json({"ok": True, "changed": changed, "hat": HAT.status(st, do_probe=False)})
                if act == "lora_advert":                         # 1.8.239: ein Advert von Hand
                    lc = c.get("lora") if isinstance(c.get("lora"), dict) else {}
                    lo = HAT.lora_status(force=True)
                    if not (lc.get("tx") and lo.get("active") and (lo.get("config") or {}).get("mode") == "forward"):
                        raise ValueError("Advert nur mit laufendem openHop und erlaubtem Senden")
                    last = float(HAT.advert_info().get("t") or 0)
                    if time.time() - last < HAT.ADVERT_MANUAL_GAP_S:
                        raise ValueError(f"Das letzte Advert ist erst {max(1, round((time.time() - last) / 60))} min her – "
                                         f"frühestens nach {HAT.ADVERT_MANUAL_GAP_S // 60} min wieder")
                    r = HAT.lora_advert()
                    APPLOG.log("INFO" if r["ok"] else "WARN", "webapp", "lora_advert", why="Hand", ok=r["ok"], error=r["error"],
                               ip=self.client_ip())
                    if not r["ok"]:
                        raise ValueError(f"Advert nicht gesendet: {r['error']}")
                    return self.send_json({"ok": True, "hat": HAT.status(st, do_probe=False)})
                if act == "lora_regions":                        # 1.8.293: Regionen, die der Repeater weiterleitet
                    names = data.get("regions")
                    if not isinstance(names, list) or not all(isinstance(x, str) and MESH.REGION_RE.fullmatch(x) for x in names):
                        raise ValueError("Region: 1 bis 29 Zeichen, nur Buchstaben, Ziffern, - _ .")
                    names = list(dict.fromkeys(names))
                    if len(names) > HAT.REGION_MAX:
                        raise ValueError(f"Höchstens {HAT.REGION_MAX} Regionen")
                    if not HAT.lora_status(force=True).get("active"):
                        raise ValueError("openHop läuft nicht")
                    r = HAT.region_api(names)
                    APPLOG.log("INFO" if r.get("ok") else "WARN", "webapp", "lora_regions",
                               regions=", ".join(r.get("regions") or names) or "–", error=r.get("error"), ip=self.client_ip())
                    if not r.get("ok"):
                        raise ValueError(f"openHop: {r.get('error')}")
                    return self.send_json(hat_regions())
                if act == "lora_bot":                            # 1.8.240 (K3): Bot über den HAT oder über den USB-Node
                    on = bool(data.get("on"))
                    if HAT.CLONE.get("state") == "running":
                        raise ValueError("Das Übernehmen läuft gerade")
                    if on and not HAT.lora_status(force=True).get("installed"):
                        raise ValueError("openHop ist nicht installiert")
                    if on != HAT.lora_cfg(st)["bot"]:
                        hat_save_lora(bot=on)
                        APPLOG.log("INFO", "webapp", "lora_bot", hat=on, ip=self.client_ip())
                    return self.send_json({"ok": True, "hat": HAT.status(read_json(SETTINGS, {}), do_probe=False)})
                if act == "lora_clone":                          # 1.8.240 (K4): vom USB-Node übernehmen
                    if HAT.CLONE.get("state") == "running":
                        raise ValueError("Das Übernehmen läuft schon")
                    if not HAT.lora_status(force=True).get("installed"):
                        raise ValueError("openHop ist nicht installiert")
                    resume = bool(HAT._clone_data.get("d"))
                    if not resume:
                        if HAT.lora_cfg(st)["cloned"]:
                            raise ValueError("Schon übernommen – der Bot hat seine Identität auf dem HAT")
                        m = mesh_info_for_hat()
                        if not (m["connected"] and m["via"] == "usb"):
                            raise ValueError("Dafür muss der Companion-Node am USB verbunden sein")
                    threading.Thread(target=HAT.clone_run, args=(lambda: read_json(SETTINGS, {}), hat_save_lora, MESH, APPLOG.log),
                                     daemon=True, name="hat-clone").start()
                    APPLOG.log("WARN", "webapp", "hat_clone_started", resume=resume, ip=self.client_ip())
                    time.sleep(0.3)
                    return self.send_json({"ok": True, "hat": HAT.status(read_json(SETTINGS, {}), do_probe=False)})
                if act == "lora_room_clone":                     # 1.8.241 (K6): Room-Server vom USB auf den HAT
                    pw = _room_pw(data.get("password"))
                    if HAT.ROOM_CLONE.get("state") == "running" or HAT.CLONE.get("state") == "running":
                        raise ValueError("Das Übernehmen läuft schon")
                    if not HAT.lora_status(force=True).get("installed"):
                        raise ValueError("openHop ist nicht installiert")
                    if HAT.lora_cfg(st)["room"]:
                        raise ValueError("Der Room-Server läuft schon auf dem HAT")
                    m = mesh_info_for_hat()
                    if not (HAT.lora_cfg(st)["bot"] and m["connected"] and m["via"] == "hat"):
                        raise ValueError("Erst den Bot über den HAT laufen lassen – er meldet sich am Room an")
                    if len(m["usb_rooms"]) != 1:
                        raise ValueError("Dafür muss genau ein Room-Server am USB verbunden sein" if not m["usb_rooms"]
                                         else "Mehr als ein Room-Server am USB – bitte nur den einen stecken lassen")
                    threading.Thread(target=HAT.room_clone_run, args=(lambda: read_json(SETTINGS, {}), hat_save_lora, MESH, APPLOG.log,
                                                                      m["usb_rooms"][0]["key"], pw), daemon=True, name="hat-room").start()
                    pw = None
                    APPLOG.log("WARN", "webapp", "hat_room_clone_started", ip=self.client_ip())
                    time.sleep(0.3)
                    return self.send_json({"ok": True, "hat": HAT.status(read_json(SETTINGS, {}), do_probe=False)})
                if act in ("lora_room_post", "lora_room_advert", "lora_room_delete", "lora_room_clear", "lora_room_set"):   # 1.8.249: Brett und Einstellungen
                    rm = HAT.lora_cfg(st)["room"]
                    if not rm or len(str(rm.get("key") or "")) != 64:
                        raise ValueError("Auf dem HAT läuft noch kein Room-Server")
                    if act == "lora_room_post":                  # als Server: geht an alle Mitglieder
                        text = " ".join(str(data.get("text") or "").split())
                        if not text or len(text.encode("utf-8")) > 151:
                            raise ValueError("Beitrag: 1 bis 151 Zeichen (Bytes)")
                        r = HAT.room_api("post", {"text": text})
                        if not r.get("ok"):
                            raise ValueError(r.get("error") or "openHop hat abgelehnt")
                        APPLOG.log("INFO", "webapp", "hat_room_posted", chars=len(text), ip=self.client_ip())
                        return self.send_json({"ok": True, "board": hat_room_board()})
                    if act == "lora_room_advert":                # 1.8.302: gleiche Sperre wie !smar
                        import meshbot as MB
                        key12, now = str(rm["key"]).lower()[:12], time.time()
                        last = MB.advert_wait("room:" + key12, st.get("mesh_bot"), now)
                        if last:
                            raise ValueError(f"Das letzte Advert ist erst {max(1, round((now - last) / 60))} min her – "
                                             f"frühestens nach {MB.ADVERT_GAP_S // 60} min wieder")
                        r = hat_room_advert(key12, "Hand", ip=self.client_ip())
                        if not r["ok"]:
                            raise ValueError(f"Advert nicht gesendet: {r['error']}")
                        MB.advert_mark("room:" + key12, now)
                        return self.send_json({"ok": True})
                    if act in ("lora_room_delete", "lora_room_clear"):
                        n = 0
                        ids = [int(x) for x in (data.get("ids") or []) if str(x).isdigit()][:200]
                        old = [int(x) for x in (data.get("old_ids") or []) if str(x).isdigit()][:5000]
                        if act == "lora_room_clear":
                            r = HAT.room_api("clear")
                            if not r.get("ok"):
                                raise ValueError(r.get("error") or "openHop hat abgelehnt")
                            n += int(r.get("deleted") or 0)
                            old = [o["id"] for o in hat_room_board()["old"]]
                        elif ids:
                            r = HAT.room_api("delete", {"ids": ids})
                            if not r.get("ok"):
                                raise ValueError(r.get("error") or "openHop hat abgelehnt")
                            n += int(r.get("deleted") or 0)
                        if old:
                            n += MESH.delete_board(ids=old)
                        APPLOG.log("INFO", "webapp", "hat_room_deleted", n=n, all=act == "lora_room_clear" or None, ip=self.client_ip())
                        return self.send_json({"ok": True, "deleted": n, "board": hat_room_board()})
                    # Einstellungen: in die openHop-Konfiguration, openHop startet danach neu. Passwörter nie ins Protokoll.
                    room, changed = {}, []
                    if "name" in data:
                        nm = " ".join(str(data.get("name") or "").split())
                        if not 0 < len(nm.encode("utf-8")) <= 31:
                            raise ValueError("Name: 1 bis 31 Zeichen")
                        room["name"] = nm
                        changed.append("Name")
                    if data.get("guest_remove"):
                        room["guest_password"] = ""
                        changed.append("Gast-Passwort entfernt")
                    elif "guest_password" in data:
                        gp = str(data.get("guest_password") or "")
                        if not 0 < len(gp.encode("utf-8")) <= 15 or any(ord(c) <= 32 or ord(c) == 127 for c in gp):
                            raise ValueError("Gast-Passwort: 1 bis 15 Zeichen, ohne Leerzeichen")
                        room["guest_password"] = gp
                        changed.append("Gast-Passwort gesetzt")
                    if "read_only" in data:
                        room["read_only"] = bool(data.get("read_only"))
                        changed.append("nur lesen " + ("an" if room["read_only"] else "aus"))
                    for k, hi in (("advert_h", 168), ("direct_h", 24)):
                        if k in data:
                            v = int(data.get(k) or 0)
                            if not 0 <= v <= hi:
                                raise ValueError(f"Advert-Abstand: 0 bis {hi} Stunden")
                            room[k] = v
                            changed.append(f"{k}={v}")
                    if not room:
                        raise ValueError("Nichts zu ändern")
                    HAT.lora_apply(dict(HAT.lora_spec(st), room=room))
                    if "name" in room:                         # alter Name bleibt gemerkt: ältere Beiträge in der Liste des Pi tragen ihn
                        hat_save_lora(room=dict(rm, name=room["name"], orig=rm.get("orig") or rm.get("name")))
                    APPLOG.log("INFO", "webapp", "hat_room_set", changed=", ".join(changed), ip=self.client_ip())
                    return self.send_json({"ok": True, "board": hat_room_board(), "hat": HAT.status(read_json(SETTINGS, {}), do_probe=False)})
                if act in ("lora_room_password", "lora_room_login"):   # 1.8.241: Admin-Passwort ändern / Bot neu anmelden
                    pw = _room_pw(data.get("password"))
                    rm = HAT.lora_cfg(st)["room"]
                    if not rm or len(str(rm.get("key") or "")) != 64:
                        raise ValueError("Auf dem HAT läuft noch kein Room-Server")
                    if act == "lora_room_password":
                        HAT.lora_apply(dict(HAT.lora_spec(st), room={"admin_password": pw}))
                        APPLOG.log("INFO", "webapp", "hat_room_password", ip=self.client_ip())
                        return self.send_json({"ok": True, "hat": HAT.status(read_json(SETTINGS, {}), do_probe=False)})
                    r = MESH.command("room_login", timeout=120, key=rm["key"], name=rm.get("name") or "", password=pw)
                    pw = None
                    APPLOG.log("INFO" if r.get("ok") else "WARN", "webapp", "hat_room_login", ok=bool(r.get("ok")),
                               role=r.get("role"), error=r.get("error"), ip=self.client_ip())
                    if not r.get("ok"):
                        raise ValueError(r.get("error") or "Anmeldung fehlgeschlagen")
                    return self.send_json({"ok": True, "hat": HAT.status(read_json(SETTINGS, {}), do_probe=False)})
                if act in ("lora_start", "lora_stop"):
                    on = act == "lora_start"
                    if on:                                       # mit den aktuellen Werten starten
                        HAT.lora_apply(HAT.lora_spec(st, _usb_node()))
                    HAT.lora_run(on)
                    APPLOG.log("INFO", "webapp", "lora_started" if on else "lora_stopped", ip=self.client_ip())
                    return self.send_json({"ok": True, "hat": HAT.status(st, do_probe=False)})
                if act == "reboot":
                    import services as SV
                    APPLOG.log("WARN", "webapp", "reboot_requested", ip=self.client_ip(), via="HAT")
                    threading.Thread(target=SV.reboot, args=(APPLOG.log,), kwargs={"via": "HAT einrichten"}, daemon=True).start()
                    return self.send_json({"ok": True, "reboot": True})
                raise ValueError("Aktion: settings, setup, probe, reboot, lora_install, lora_set, lora_start, lora_stop, lora_advert, lora_bot, lora_clone, lora_room_clone, lora_room_password, lora_room_login, lora_room_post, lora_room_delete, lora_room_clear oder lora_room_set")
            if path == "/api/sysupdate":
                import sysupdate as SU
                act = str(data.get("action") or "")
                if act == "check":
                    if not SU.helper_ok():
                        raise ValueError("Systemupdates brauchen einmal „Jetzt aktualisieren“ (Hesperos-Update) – danach geht es hier")
                    threading.Thread(target=SU.check, kwargs={"log": APPLOG.log}, daemon=True).start()
                elif act == "upgrade":
                    SU.request()
                    APPLOG.log("INFO", "sysupdate", "sysupgrade_requested", ip=self.client_ip())
                elif act == "cancel":
                    SU.cancel_request()
                    APPLOG.log("INFO", "sysupdate", "sysupgrade_cancelled")
                elif act == "reboot_now":
                    import services as SV
                    APPLOG.log("WARN", "sysupdate", "reboot_after_update", how="von Hand")
                    threading.Thread(target=SV.reboot, args=(APPLOG.log,), kwargs={"via": "Systemupdate"}, daemon=True).start()
                elif act == "settings":
                    st = read_json(SETTINGS, {})
                    c = SU.cfg(st)
                    if "reboot_auto" in data:
                        c["reboot_auto"] = bool(data["reboot_auto"])
                    if "reboot_hour" in data:
                        h = int(data["reboot_hour"])
                        if not 0 <= h <= 23:
                            raise ValueError("Stunde 0–23")
                        c["reboot_hour"] = h
                    st["sysupdate"] = c
                    write_json(SETTINGS, st)
                    APPLOG.log("INFO", "sysupdate", "sysupdate_settings", **c)
                else:
                    raise ValueError("Aktion: check, upgrade, cancel, reboot_now oder settings")
                return self.send_json({"ok": True})
            if path == "/api/live/images":
                import liveimages as LIM
                act, name = str(data.get("action") or ""), str(data.get("name") or "")
                if act == "delete_unkept":                       # alle ohne ★ (je nach Filter), 1.8.219
                    kind = str(data.get("kind") or "")
                    n = LIM.delete_unkept(kind if kind in ("sstv", "wefax") else None)
                    APPLOG.log("INFO", "live", "live_image_delete_unkept", kind=kind or "alle", n=n)
                    return self.send_json({"ok": True, "deleted": n})
                if act in ("keep", "unkeep"):
                    LIM.set_keep(name, act == "keep")
                elif act == "delete":
                    LIM.delete(name)
                elif act == "publish":
                    LIM.publish(name)
                else:
                    raise ValueError("Aktion: keep, unkeep, delete, delete_unkept oder publish")
                APPLOG.log("INFO", "live", "live_image_" + act, name=name)
                return self.send_json({"ok": True})
            if path == "/api/ui-prefs":
                import uiprefs as UIP
                prof = str(data.get("profile") or "")
                if data.get("copy_from"):
                    p = UIP.update(prof, copy_from=str(data["copy_from"]))
                    APPLOG.log("INFO", "webapp", "ui_prefs_copied", profile=prof, source=str(data["copy_from"]))
                elif isinstance(data.get("replace"), dict):
                    p = UIP.update(prof, replace=data["replace"])
                    APPLOG.log("INFO", "webapp", "ui_prefs_replaced", profile=prof, keys=len(p))
                else:
                    p = UIP.update(prof, set_=data.get("set") if isinstance(data.get("set"), dict) else {})
                return self.send_json({"ok": True, "profile": p})
            if path == "/api/live/favorites":
                favs = clean_live_favorites(data.get("favorites"))
                st = read_json(SETTINGS, {})
                st["live_favorites"] = favs
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "live_favorites_saved", count=len(favs), what=str(data.get("what") or "")[:20])
                return self.send_json({"ok": True, "favorites": favs})
            if path == "/api/live/state":
                # Frequenz/Betriebsart/Raster und „Zuletzt gehört“ merken (auch ohne laufenden Empfang)
                return self.send_json({"ok": True, "state": live_state_update(data, force=bool(data.get("history")))})
            if path == "/api/sstv-call":
                return self.send_json({"ok": True, "call": set_sstv_call(data.get("peak_id"), data.get("call", ""))})
            if path == "/api/sstv/image":                        # ★, Rufzeichen, Webseite – für Treffer und Live (1.8.251)
                return self.send_json(sstv_image_action(str(data.get("key") or ""), str(data.get("action") or ""), data.get("call", "")))
            if path == "/api/cleanup/keep-sstv":
                st = read_json(SETTINGS, {})
                st["cleanup_keep_sstv"] = bool(data.get("on", True))
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "cleanup_keep_sstv_set", on=st["cleanup_keep_sstv"])
                return self.send_json({"ok": True, "on": st["cleanup_keep_sstv"]})
            if path == "/api/protect-hit":
                set_protected(int(data["peak_id"]), bool(data.get("protected", True)))
                return self.send_json({"ok": True})
            if path == "/api/note":
                set_note(int(data["peak_id"]), data.get("note", ""))
                return self.send_json({"ok": True})
            if path == "/api/delete-hit":
                delete_hit(int(data["peak_id"]))
                return self.send_json({"ok": True})
            if path == "/api/sticks/update":
                f = {k: data[k] for k in ("role", "ppm", "gain", "antenna", "ant_az", "ant_bw", "ant_el", "ant_fmin", "ant_fmax", "ant_range",
                                          "hf_mode")
                     if k in data}
                r = STK.update(str(data.get("key", "")), **f)
                DEV._HW_CACHE["v"] = None                          # Geräteanzeige sofort neu
                APPLOG.log("INFO", "webapp", "stick_updated", stick=r.get("product"), serial=r.get("serial"), **f)
                return self.send_json({"ok": True, **STK.overview()})
            if path == "/api/follow":
                cfg = read_json(SCANNER_CONFIG, {"ranges": []})
                for k, (lo, hi) in FOLLOW_KEYS.items():
                    if k not in data:
                        continue
                    v = data[k]
                    if v in (None, ""):
                        cfg.pop(k, None)                   # Vorgabe im Programm
                        continue
                    v = float(str(v).replace(",", "."))
                    if not lo <= v <= hi:
                        raise ValueError(f"{k}: {lo}–{hi}")
                    cfg[k] = int(v) if v == int(v) else v
                write_json(SCANNER_CONFIG, cfg)
                APPLOG.log("INFO", "webapp", "follow_updated", **{k: cfg.get(k) for k in FOLLOW_KEYS})
                return self.send_json({"ok": True, "follow": {k: cfg.get(k) for k in FOLLOW_KEYS}})
            if path == "/api/pmsdr":                          # PMSDR: I/Q tauschen, Frequenzkorrektur (1.8.275)
                cfg = read_json(SCANNER_CONFIG, {"ranges": []})
                if "conj" in data:
                    cfg["iq_conjugate"] = bool(data["conj"])
                if "ppm" in data:
                    try:
                        v = float(str(data["ppm"]).replace(",", "."))
                    except (TypeError, ValueError):
                        v = 999.0
                    if not -200 <= v <= 200:
                        raise ValueError("Frequenzkorrektur: −200 bis 200 ppm")
                    cfg["frequency_correction_ppm"] = round(v, 2)
                write_json(SCANNER_CONFIG, cfg)
                APPLOG.log("INFO", "webapp", "pmsdr_set", conj=bool(cfg.get("iq_conjugate", False)),
                           ppm=cfg.get("frequency_correction_ppm", 0.0))
                return self.send_json({"ok": True, "pmsdr": pmsdr_info()})
            if path == "/api/hf-device":
                # Kurzwellen-Empfänger: Bezeichnung und Antenne (stehen in config/scanner.json)
                cfg = read_json(SCANNER_CONFIG, {"ranges": []})
                lab = str(data.get("label") or "").strip()[:40]
                ant = str(data.get("antenna") or "").strip()[:60]
                cfg.setdefault("device_labels", {})["pmsdr"] = lab or "PMSDR"
                if "antenna" in data:                            # bis 1.8.32; ab 1.8.33 über die Antennen-Wahl
                    cfg.setdefault("antennas", {})["pmsdr"] = ant
                write_json(SCANNER_CONFIG, cfg)
                DEV._HW_CACHE["v"] = None
                APPLOG.log("INFO", "webapp", "hf_device_updated", label=lab or "PMSDR", antenna=ant)
                return self.send_json({"ok": True, "label": lab or "PMSDR", "antenna": ant})
            if path == "/api/notices/ack":
                import notices as NT
                NT.ack(data.get("id"))
                return self.send_json({"ok": True})
            if path == "/api/notify/send-log":
                import notify as N
                lv = [x for x in (data.get("levels") or []) if x in ("ERROR", "WARN", "INFO", "DEBUG")] or None
                n = N.send_log_now(lv, int(data.get("hours") or 24))
                return self.send_json({"ok": True, "lines": n})
            if path == "/api/backup/verify":           # Probeprüfung jetzt (1.8.211)
                backup_verify_start()
                return self.send_json({"ok": True, "verify": backup_verify_state()})
            if path == "/api/backup/auto":
                # automatische Sicherung einstellen (und auf Wunsch gleich einmal ausführen)
                st = read_json(SETTINGS, {})
                c = BK.auto_cfg(st)
                if "enabled" in data:
                    c["enabled"] = bool(data["enabled"])
                pw = str(data.get("secrets_password") or "")
                if pw and set(pw) != {"•"}:
                    BK.set_key(pw)                       # nur auf dem Pi, nie zurückgegeben, nie in einer Sicherung
                    APPLOG.log("INFO", "webapp", "backup_key_set")
                if data.get("secrets_password_clear"):
                    BK.clear_key()
                    APPLOG.log("INFO", "webapp", "backup_key_cleared")
                if "secrets" in data:
                    c["secrets"] = BK.secrets_mode(data["secrets"])
                if c["secrets"] == "encrypted" and not BK.key_set():
                    c["secrets"] = "none"
                    if "secrets" in data and BK.secrets_mode(data["secrets"]) == "encrypted":
                        raise ValueError("Für verschlüsselte Zugangsdaten zuerst ein Passwort festlegen (mindestens 8 Zeichen)")
                if data.get("interval") in ("daily", "weekly"):
                    c["interval"] = data["interval"]
                if "hour" in data:
                    c["hour"] = max(0, min(23, int(data["hour"] or 0)))
                if "keep" in data:
                    c["keep"] = max(1, min(60, int(data["keep"] or 7)))
                if data.get("scope") in ("settings", "data", "all"):
                    c["scope"] = data["scope"]
                    c["parts"] = list(BK.parts_of(data["scope"]))
                if "parts" in data:                      # Häkchen (1.8.85)
                    c["parts"] = list(BK.parts_of(parts=data["parts"] or []))
                    c["scope"] = BK.label(c["parts"])
                if "dir" in data and str(data["dir"] or "").strip() != c["dir"]:
                    c["dir"] = str(data["dir"] or "").strip()
                    c["target"] = {}                     # eigener Ordner statt USB-Stick/Freigabe
                old = BK.auto_cfg(read_json(SETTINGS, {}))
                if (old.get("enabled"), old.get("dir"), old.get("target")) != (c["enabled"], c["dir"], c.get("target")):
                    BK.reset_error()                     # andere Einstellung: alte Fehlermeldung gilt nicht mehr
                remote = (c.get("target") or {}).get("kind") == "remote"
                if (c["enabled"] or data.get("run_now")) and not remote:   # Server: Verbindung prüft die Sicherung selbst
                    err = BK.check_dir(c["dir"], c.get("target"))
                    if err:
                        raise ValueError(err)
                if data.get("run_now") and _bk_now["running"]:
                    raise ValueError("Eine Sicherung läuft gerade – bitte warten")
                st["auto_backup"] = c
                write_json(SETTINGS, st)
                if data.get("run_now"):
                    backup_now_start(c)                  # im Hintergrund – das Dashboard zeigt den Fortschritt (1.8.95)
                APPLOG.log("INFO", "webapp", "auto_backup_set", **{k: c[k] for k in ("enabled", "interval", "hour", "scope", "keep", "secrets")},
                           dir=None if remote else c["dir"], parts=",".join(c.get("parts") or []) or None)
                return self.send_json({"ok": True, "auto": c, "auto_state": BK.auto_state(), "now": backup_now_state(), "key_set": BK.key_set(),
                                       "verify": backup_verify_state()})
            if path == "/api/publish":
                # Webseite (SSTV-Bilder): Anwendungspasswort nur bei echter Eingabe ändern, nie zurückgeben
                import publish as PUB
                st = read_json(SETTINGS, {})
                c = PUB.cfg(st)
                for k in ("enabled", "url", "user", "status", "min_complete", "beacons", "site", "loc_prec"):
                    if k in data:
                        c[k] = data[k]
                pw = str(data.get("app_password") or "").strip()
                if pw and set(pw) != {"•"}:
                    c["app_password"] = pw.replace(" ", "") if len(pw.replace(" ", "")) == 24 else pw
                if data.get("forget_password"):
                    c["app_password"] = ""
                st["publish"] = PUB.validate(c)
                write_json(SETTINGS, st)
                APPLOG.log("INFO", "webapp", "publish_set", enabled=c["enabled"], url=c["url"], status=c["status"], beacons=c["beacons"],
                           loc_prec=st["publish"]["loc_prec"] or None)
                return self.send_json({"ok": True, "cfg": PUB.public_cfg(st)})
            if path == "/api/publish/hit":
                # SSTV-Bild eines Treffers von Hand auf die Webseite (gleiche Kennung wie automatisch: nie doppelt)
                import publish as PUB
                pid = int(data["peak_id"])
                db = db_connect()
                has_ant = "antenna" in {c[1] for c in db.execute("PRAGMA table_info(scan)")}
                r = db.execute(f"""SELECT p.id, p.rf_hz, p.snr_db, p.note, p.mode, p.sideband, p.segment_id,
                                   p.recording_path, s.band, s.time, {'s.antenna' if has_ant else 'NULL'} AS antenna
                                   FROM peak p JOIN scan s ON s.id = p.scan_id WHERE p.id = ?""", (pid,)).fetchone()
                db.close()
                if not r or r["mode"] != "sstv":
                    raise ValueError("Kein SSTV-Treffer")
                png = REPORTS / f"{Path(r['recording_path'] or '').stem}_sstv.png"
                uid = PUB.manual(dict(r), png)
                APPLOG.log("INFO", "webapp", "sstv_manual_queued", peak_id=pid, band=r["band"], uid=uid)
                return self.send_json({"ok": True, "pub": PUB.states().get(PUB.key_for(png))})
            if path == "/api/publish/test":
                import publish as PUB
                c = PUB.cfg()
                if data.get("what") == "image":
                    png = BASE / "data" / "publish_test.png"
                    PUB.test_image(png)
                    meta = PUB.build("Testbild", time.time(), {"mode": "Test", "complete": 1.0},
                                     [{"title": "Hinweis", "rows": [["Was ist das?", "Testbild aus Hesperos DX – darf gelöscht werden"]]}],
                                     {"kind": "test"})
                    r = PUB.upload(c, png, meta, f"test-{int(time.time())}", "draft")
                    png.unlink(missing_ok=True)
                    return self.send_json({"ok": True, "result": r})
                # Verbindung prüfen (1.8.248): was angehakt ist – SSTV-Galerie, Baken-Plugin oder beides (ohne Haken: beides)
                import wpbeacons as WB
                if not (c["url"] and c["user"] and c["app_password"]):
                    raise ValueError("Adresse, Benutzer und Anwendungspasswort eintragen")
                which = [k for k, on in (("sstv", c["enabled"]), ("beacons", c.get("beacons"))) if on] or ["sstv", "beacons"]
                out = {}
                for k in which:
                    try:
                        out[k] = {"ok": True, **(PUB.ping(c) if k == "sstv" else WB.ping(read_json(SETTINGS, {})))}
                    except (RuntimeError, ConnectionError, ValueError) as e:
                        out[k] = {"ok": False, "error": str(e)}
                return self.send_json({"ok": True, "result": out.get("sstv") or out.get("beacons"), "checks": out})
            def _remember_target(ab_):
                """Bisheriges Ziel je Art merken (1.8.121): wer auf einen Stick umschaltet und zurück, findet Server-
                bzw. Freigabe-Angaben wieder (ohne Passwort – das liegt ohnehin nur auf dem Pi und bleibt dort)."""
                old_ = ab_.get("target") or {}
                if old_.get("kind") in ("usb", "nas", "remote"):
                    ab_["saved"] = dict(ab_.get("saved") or {}, **{old_["kind"]: dict(old_)})
            if path in ("/api/storage/remote", "/api/storage/remote/test", "/api/storage/remote/forget"):
                # Server/Cloud (1.8.94): FTP, FTPS, SFTP, Nextcloud über rclone. Passwort nur in config/.remote_backup.conf
                # (0600, verschleiert), nie in den Einstellungen, nie im Protokoll, nie zurück an das Dashboard.
                import storage as STO
                import remote as RM
                st = read_json(SETTINGS, {})
                ab = dict(st.get("auto_backup") or {})
                if path == "/api/storage/remote/forget":
                    RM.forget()
                    if ab.get("target", {}).get("kind") == "remote":
                        ab["target"], ab["dir"] = {}, ""
                    (ab.get("saved") or {}).pop("remote", None)
                    APPLOG.log("INFO", "webapp", "backup_target_remote_removed")
                elif path == "/api/storage/remote/test":
                    t = ab.get("target") or {}                 # nur das gespeicherte Ziel prüfen
                    if t.get("kind") != "remote" or not RM.CONF.exists():
                        raise ValueError("Noch kein Server eingerichtet")
                    err = RM.test(t)
                    RM.invalidate()
                    APPLOG.log("INFO" if not err else "WARN", "webapp",
                               "backup_target_remote_ok" if not err else "backup_target_remote_failed", rtype=t.get("rtype"),
                               **({"error": RM.short(err)} if err else {}))
                    if err:
                        raise ValueError(err)
                else:
                    if not RM.have():
                        raise ValueError("rclone fehlt – „Jetzt aktualisieren“ (System → Update) installiert es")
                    t = RM.clean(data)
                    old = ab.get("target") or {}
                    prev = old if old.get("kind") == "remote" else (ab.get("saved") or {}).get("remote") or {}
                    # gleicher Server wie zuletzt (auch wenn inzwischen ein Stick gewählt war): Passwort bleibt
                    same = bool(prev) and RM.CONF.exists() and all(prev.get(k) == t.get(k) for k in ("rtype", "host", "port", "user"))
                    pw = data.get("password") or None
                    if not pw and not same and t["rtype"] != "ftp":
                        raise ValueError("Passwort eintragen")
                    keep_conf = RM.CONF.read_bytes() if RM.CONF.exists() else None
                    RM.save(t, pw, keep_old=same)              # anderes Ziel: altes Passwort nie mitnehmen
                    err = RM.test(t)
                    if err:
                        if keep_conf is not None and old.get("kind") == "remote":
                            RM.CONF.write_bytes(keep_conf)               # altes, funktionierendes Ziel nicht verlieren
                        else:
                            RM.forget()
                        APPLOG.log("WARN", "webapp", "backup_target_remote_failed", rtype=t["rtype"], error=RM.short(err))
                        raise ValueError(err)
                    if old.get("kind") == "usb":
                        STO.helper("umount-usb")
                    elif old.get("kind") == "nas":
                        STO.helper("umount-nas")                # nur aushängen – Zugangsdaten bleiben (1.8.121)
                    _remember_target(ab)
                    ab["target"] = t
                    ab["dir"] = f"{t['host']}: {RM.host_dir(t)}"
                    RM.invalidate()
                    APPLOG.log("INFO", "webapp", "backup_target_remote", rtype=t["rtype"])
                if path != "/api/storage/remote/test":
                    st["auto_backup"] = ab
                    write_json(SETTINGS, st)
                    BK.reset_error()
                return self.send_json({"ok": True, **STO.status(read_json(SETTINGS, {})),
                                       "auto": BK.auto_cfg(read_json(SETTINGS, {}))})
            if path in ("/api/storage/usb", "/api/storage/nas", "/api/storage/eject", "/api/storage/nas/forget"):
                # Sicherungsziel wählen: USB-Datenträger (UUID) oder Netzwerkfreigabe; Passwort nur an den Root-Helfer
                import storage as STO
                st = read_json(SETTINGS, {})
                ab = dict(st.get("auto_backup") or {})
                if path == "/api/storage/usb":
                    d = next((x for x in STO.drives() if x["uuid"] == str(data.get("uuid", ""))), None)
                    if not d:
                        raise ValueError("Datenträger nicht gefunden – eingesteckt?")
                    if not d["supported"]:
                        raise ValueError(f"Dateisystem {d['fs']} wird nicht unterstützt (FAT32, exFAT, NTFS oder ext4 nehmen)")
                    if ab.get("target", {}).get("kind") == "nas":
                        STO.helper("umount-nas")                # nur aushängen – Zugangsdaten bleiben (1.8.121)
                    ab["dir"] = STO.use_usb(d["uuid"])
                    _remember_target(ab)
                    ab["target"] = {"kind": "usb", "uuid": d["uuid"], "label": d["label"] or d["model"] or d["fs_name"]}
                    APPLOG.log("INFO", "webapp", "backup_target_usb", uuid=d["uuid"], fs=d["fs"], label=d["label"])
                elif path == "/api/storage/nas":
                    if ab.get("target", {}).get("kind") == "usb":
                        STO.helper("umount-usb")
                    share, ab["dir"] = STO.use_nas(data.get("share"), data.get("user"), data.get("password"), data.get("domain"))
                    _remember_target(ab)
                    ab["target"] = {"kind": "nas", "share": share, "user": str(data.get("user") or "").strip(),
                                    "domain": str(data.get("domain") or "").strip()}
                    APPLOG.log("INFO", "webapp", "backup_target_nas", share=share)
                elif path == "/api/storage/eject":
                    STO.eject_usb()
                    APPLOG.log("INFO", "webapp", "backup_usb_ejected")
                else:
                    STO.forget_nas()
                    if ab.get("target", {}).get("kind") == "nas":
                        ab["target"] = {}
                    (ab.get("saved") or {}).pop("nas", None)
                    APPLOG.log("INFO", "webapp", "backup_target_nas_removed")
                if path != "/api/storage/eject":
                    st["auto_backup"] = ab
                    write_json(SETTINGS, st)
                    BK.reset_error()                     # neues Ziel: alte Fehlermeldung gilt nicht mehr
                return self.send_json({"ok": True, **STO.status(read_json(SETTINGS, {})),
                                       "auto": BK.auto_cfg(read_json(SETTINGS, {}))})
            if path == "/api/storage/delete":
                # einzelne Sicherung löschen (1.8.119): auf Stick/Freigabe oder auf dem Server – nur Sicherungsdateien
                import storage as STO
                p_ = str(data.get("path") or "")
                if p_.startswith("remote:"):
                    import remote as RM
                    t = STO.target(read_json(SETTINGS, {}))
                    if t.get("kind") != "remote":
                        raise ValueError("Sicherung nicht gefunden")
                    try:
                        RM.delete(t, p_, STO.BACKUP_RE)
                    except RuntimeError as e:
                        raise ValueError(str(e))
                    name = p_.rsplit("/", 1)[-1]
                else:
                    f = STO.checked_path(p_)
                    name = f.name
                    f.unlink()
                APPLOG.log("INFO", "webapp", "backup_deleted", file=name)
                return self.send_json({"ok": True, **STO.status(read_json(SETTINGS, {}))})
            if path == "/api/storage/restore":
                # Sicherung vom Stick/von der Freigabe zum Einspielen bereitlegen (wie ein Hochladen)
                import storage as STO
                BK.PENDING.unlink(missing_ok=True)
                tmp = BK.UPLOAD.with_suffix(".part")
                if str(data.get("path") or "").startswith("remote:"):        # vom Server holen (1.8.94)
                    import remote as RM
                    t = STO.target(read_json(SETTINGS, {}))
                    name = str(data["path"]).rsplit("/", 1)[-1]
                    if t.get("kind") != "remote" or not STO.BACKUP_RE.match(name):
                        raise ValueError("Sicherung nicht gefunden")
                    tmp.unlink(missing_ok=True)
                    try:
                        RM.download(t, data["path"], tmp)
                    except RuntimeError as e:
                        tmp.unlink(missing_ok=True)
                        raise ValueError(str(e))
                    src = Path(name)
                else:
                    src = STO.checked_path(data.get("path"))
                    __import__("shutil").copyfile(src, tmp)
                os.replace(tmp, BK.UPLOAD)
                try:
                    man = BK.info(BK.UPLOAD)
                except ValueError:
                    BK.UPLOAD.unlink(missing_ok=True)
                    raise
                APPLOG.log("INFO", "webapp", "backup_from_target", file=src.name)
                return self.send_json({"ok": True, "upload": man})
            if path == "/api/backup/restore":
                if not BK.UPLOAD.exists():
                    raise ValueError("Keine Sicherung hochgeladen")
                if data.get("cancel"):
                    BK.PENDING.unlink(missing_ok=True)
                    BK.UPLOAD.unlink(missing_ok=True)
                    BK.RESTORE_SECRETS.unlink(missing_ok=True)
                    return self.send_json({"ok": True})
                man = BK.info(BK.UPLOAD)
                with_sec = BK.prepare_secrets(str(data.get("password") or "")) if man.get("secrets_enc") else False
                BK.PENDING.write_text(str(time.time()))
                APPLOG.log("WARN", "webapp", "restore_requested", ip=self.client_ip(), secrets=with_sec)
                return self.send_json({"ok": True, "pending": True})
            if path == "/api/sticks/forget":
                STK.forget(str(data.get("key", "")))
                return self.send_json({"ok": True, **STK.overview()})
            if path == "/api/sticks/serial":
                if scan_running() or LIVE.live_active():
                    raise ValueError("Stick belegt (Scan, Überflug oder Live) – später noch einmal")
                sn = STK.write_serial(str(data.get("key", "")), data.get("serial"))
                return self.send_json({"ok": True, "serial": sn, **STK.overview()})
            if path == "/api/delete-old":
                n, kept = bulk_delete(int(data.get("days", 7)))
                return self.send_json({"ok": True, "deleted": n, "protected": kept})
            if path == "/api/delete-all-unprotected":
                return self.send_json({"ok": True, "deleted": delete_all_unprotected()})
            if path == "/api/cleanup/run":
                return self.send_json({"ok": True, **cleanup_start(data.get("days", 7))})
            self.send_json({"ok": False, "error": "Nicht gefunden"}, 404)
        except Exception as e:
            APPLOG.log("WARN", "webapp", "api_error", path=path, error=str(e))
            self.send_json({"ok": False, "error": str(e)}, 400)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    try:                                                         # wer schreibt wie oft in die Datenbank? (1.8.168, Diagnose)
        import dbwatch
        dbwatch.install("webapp")
    except Exception:
        pass
    try:                                                         # wer schreibt wie viel – je Faden? (1.8.183, Diagnose)
        import threadio
        threadio.install()
    except Exception:
        pass
    for d in ("data", "log", "recordings", "reports"):           # frische Installation
        (BASE / d).mkdir(parents=True, exist_ok=True)
    _cfg = BASE / "config" / "scanner.json"                      # lokale Kopie des Bandplans anlegen
    if not _cfg.exists() and (BASE / "config" / "scanner.default.json").exists():
        import shutil
        shutil.copy(BASE / "config" / "scanner.default.json", _cfg)
    ensure_schema()
    RD.drop_old()                                                # Laufzeit-Dateien liegen ab 1.8.135 im RAM
    _device_auto_once()                                          # 1.8.277, einmal

    def cap_logs():                                              # Textprotokolle auch ohne Scan begrenzen (1.8.216)
        try:
            import logcap
            done = logcap.cap_logs(BASE / "log")
            if done:
                APPLOG.log("INFO", "housekeeping", "logs_capped", files=", ".join(done))
        except Exception:
            pass
    cap_logs()

    def housekeeping_loop():
        time.sleep(60)
        while True:
            cap_logs()
            try:
                HK.run(load_settings(), bulk_delete,
                       lambda level, event, **d: APPLOG.log(level, "housekeeping", event, **d))
            except Exception as e:
                APPLOG.log("WARN", "housekeeping", "housekeeping_failed", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: Relais einmal am Tag (nur mit Schlüssel)
                __import__("afutools").refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="Relais", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: Funkwetter (alle 30 min, nur eingeschaltet)
                __import__("afutools").wx_refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="Funkwetter", error=f"{type(e).__name__}: {e}")
            try:                                             # Tropo aus Wetterdaten (alle 3 h, nur eingeschaltet, 1.8.291)
                __import__("tropo").refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "tropo", "tropo_failed", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: seltene DX-Spots (alle 10 min, nur eingeschaltet)
                __import__("afutools").spots_refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="DX-Spots", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: Sichtlinie zu den Relais (je Relais einmal, 15 je Runde)
                __import__("afutools").los_refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="Sichtlinie", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: Parks und Gipfel in der Nähe (einmal am Tag, 1.8.102)
                __import__("afutools").xota_refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="Parks & Gipfel", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: Contest- und DX-Kalender (einmal am Tag)
                __import__("afutools").cal_refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="Kalender", error=f"{type(e).__name__}: {e}")
            try:                                             # Wavelog: Länderdatei und Abruf des Logbuchs (1.8.86)
                __import__("wavelog").tick(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "wavelog", "wavelog_failed", error=f"{type(e).__name__}: {e}")
            try:                                             # afu.tools: Locator zu gehörten Rufzeichen (bis 100 je 15 min)
                __import__("afutools").qth_refresh(db_connect, read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "afutools", "afutools_failed", what="Locator", error=f"{type(e).__name__}: {e}")
            time.sleep(900)
    threading.Thread(target=housekeeping_loop, daemon=True).start()

    def watch_loop():
        time.sleep(20)
        while True:
            try:
                watch_and_stations_cycle()
            except Exception as e:
                APPLOG.log("WARN", "watch", "watch_failed", error=f"{type(e).__name__}: {e}")
            time.sleep(60)
    threading.Thread(target=watch_loop, daemon=True).start()
    threading.Thread(target=watch_loop_live, daemon=True).start()
    threading.Thread(target=pool_loop, daemon=True, name="sstv-pool").start()   # Frequenzpool (1.8.228)
    threading.Thread(target=beacon_loop, daemon=True, name="beacons").start()   # Baken-Monitor (1.8.242)
    threading.Thread(target=watchdog_loop, args=(port,), daemon=True).start()
    threading.Thread(target=stall_loop, args=(port,), daemon=True).start()
    threading.Thread(target=trim_loop, daemon=True).start()
    threading.Thread(target=mem_watch_loop, daemon=True, name="memwatch").start()
    threading.Thread(target=db_keeper_loop, daemon=True).start()
    try:                                                     # Rufzeichen-Alarm auch für Live (sofort)
        import live_decode as _LDC
        _LDC.ON_CALLS[0] = live_call_alert
    except Exception as e:
        APPLOG.log("WARN", "watch", "live_alert_failed", error=f"{type(e).__name__}: {e}")
    import signal as _sig

    def _on_term(signum, frame):
        # beim Stoppen (Neustart, Update): gesammelte Rufzeichen aus Live noch schreiben, dann beenden wie bisher
        try:
            APPLOG.flush_routine(force=True)
            __import__("live_decode").flush_heard()
        finally:
            os._exit(0)
    try:
        _sig.signal(_sig.SIGTERM, _on_term)
    except ValueError:                                 # nicht im Hauptfaden gestartet (Tests)
        pass
    try:                                                     # wer schreibt welche Datei? (Diagnose: io_files.txt)
        import writewatch
        writewatch.start()
    except Exception as e:
        APPLOG.log("WARN", "webapp", "writewatch_failed", error=f"{type(e).__name__}: {e}")

    def eibi_loop():                                   # EiBi-Sendeplan: nach dem Start und täglich prüfen, ob neu zu holen
        time.sleep(90)
        while True:
            try:
                import eibi as EI
                EI.refresh()
            except Exception as e:
                APPLOG.log("WARN", "webapp", "eibi_refresh_failed", error=f"{type(e).__name__}: {e}")
            time.sleep(86400)
    threading.Thread(target=eibi_loop, daemon=True).start()

    def sstv_events_loop():                            # SSTV-Termine: einmal am Tag aus dem Netz (abschaltbar)
        time.sleep(150)
        while True:
            try:
                if read_json(SETTINGS, {}).get("sstv_events_fetch", True):
                    import sstv_events as SE
                    SE.refresh()
            except Exception as e:
                APPLOG.log("WARN", "webapp", "sstv_events_failed", error=f"{type(e).__name__}: {e}")
            time.sleep(3600)                               # stündlich nachsehen, geholt wird höchstens einmal am Tag
    threading.Thread(target=sstv_events_loop, daemon=True).start()

    def xota_loop():                                   # POTA/SOTA-Aktivierungen alle 10 min (nur eingeschaltet, 1.8.102)
        time.sleep(30)
        while True:
            try:
                __import__("xota").refresh(read_json(SETTINGS, {}), APPLOG.log)
            except Exception as e:
                APPLOG.log("WARN", "xota", "xota_failed", error=f"{type(e).__name__}: {e}")
            time.sleep(60)
    threading.Thread(target=xota_loop, daemon=True, name="xota").start()
    threading.Thread(target=wp_mesh_loop, daemon=True, name="wpmesh").start()
    threading.Thread(target=overview_warm_loop, daemon=True, name="overview-warm").start()
    try:                                                     # MeshCore-Node am USB (nur empfangen)
        MESH.SHOW_PRIVATE[0] = AUTH.enabled                    # private Kanäle nur mit Dashboard-Passwort (1.8.124)
        MESH.ON_EVENT[0] = mesh_alert                         # Beobachtungsliste: Node, Stichwort, Direktnachricht
        import hat as _HATM
        _HATM.MESH_INFO[0] = mesh_info_for_hat                 # Bot über den HAT (1.8.240)
        MESH.HAT_ROOMS[0] = hat_rooms                          # Room-Server auf dem HAT (1.8.241)
        MESH.start(mesh_port, APPLOG.log, mesh_notice, get_hat=mesh_hat)
        bot_reboot_notice()                                   # nach !reboot: „wieder da“ an den Absender (1.8.226)
        trx_start_safe()                                      # Funkgerät: Sendetaste los, falls sie hing (1.8.226)
    except Exception as e:
        APPLOG.log("WARN", "mesh", "mesh_start_failed", error=f"{type(e).__name__}: {e}")
    srv = _Server(("0.0.0.0", port), Handler)
    print(f"Hesperos DX Webserver auf Port {port}, Dateien aus {WEB}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
