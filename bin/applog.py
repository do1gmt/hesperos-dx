#!/usr/bin/env python3
"""
Mehrstufiges Protokoll: eine JSON-Zeile pro Ereignis in log/app.jsonl.
Stufen: DEBUG, INFO, WARN, ERROR. Komponenten: scanner, cycle, scheduler, webapp, live, decode, notify.

Python:   from applog import log; log("INFO", "scanner", "run_start", bands=["40m"])
Shell:    applog.py INFO cycle phase_start phase=analyze
"""
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LOGFILE = BASE / "log" / "app.jsonl"
MAX_BYTES = 8 * 1024 * 1024
LEVELS = ["DEBUG", "INFO", "WARN", "ERROR"]
# Routine (1.8.281): Erfolgsmeldungen, die alle paar Minuten kommen, waren gut 40 % des Protokolls. Geschrieben wird die erste
# nach dem Start und nach einem Fehler, danach eine Zusammenfassung je Stunde (times = wie oft, minutes = in welcher Zeit).
# Ereignis: (zugehöriger Fehler, Felder zum Zusammenzählen – von den anderen gilt der letzte Wert)
ROUTINE = {"wp_mesh_sent": ("wp_mesh_failed", ("packets", "saved")), "wp_map_sent": ("wp_map_failed", ()),
           "afutools_spots": ("afutools_failed", ())}
ROUTINE_S = 3600
_routine, _routine_lock = {}, threading.Lock()


def _routine_take(level, component, event, data):
    """Routine-Ereignis einsammeln. → True: gesammelt, nicht schreiben. False: das erste (oder das erste nach einer Stunde
    Ruhe), normal schreiben."""
    now = time.time()
    with _routine_lock:
        w = _routine.get(event)
        if w is None or (not w["n"] and not 0 <= now - w["t0"] < ROUTINE_S):
            _routine[event] = {"t0": now, "n": 0, "level": level, "component": component, "data": {}}
            return False
        w["n"] += 1
        for k, v in data.items():
            if k in ROUTINE[event][1] and isinstance(v, (int, float)):
                v += w["data"].get(k, 0)
            w["data"][k] = v
    return True


def flush_routine(force=False):
    """Fällige Zusammenfassungen schreiben – bei jedem Protokolleintrag geprüft; force: alle (Beenden, Diagnosepaket)."""
    now, out = time.time(), []
    with _routine_lock:
        for ev, w in _routine.items():
            if w["n"] and (force or not 0 <= now - w["t0"] < ROUTINE_S):
                out.append((w["level"], w["component"], ev, dict(w["data"], times=w["n"], minutes=max(1, round(abs(now - w["t0"]) / 60)))))
                w.update(t0=now, n=0, data={})
    for lv, comp, ev, data in out:
        _write({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "level": lv, "component": comp, "event": ev, "data": data})


def log(level, component, event, **data):
    level = str(level).upper()
    if level not in LEVELS:
        level = "INFO"
    rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "level": level,
           "component": component, "event": event}
    if data:
        rec["data"] = {k: v for k, v in data.items() if v is not None}
    if event in ROUTINE and _routine_take(level, component, event, rec.get("data", {})):
        flush_routine()
        return rec
    failed = [ev for ev, (bad, _) in ROUTINE.items() if bad == event and ev in _routine]
    if failed:                                             # Fehler: erst das Gesammelte, danach zählt der nächste Erfolg einzeln
        flush_routine(force=True)
        with _routine_lock:
            for ev in failed:
                _routine.pop(ev, None)
    else:
        flush_routine()
    _write(rec)
    if level == "ERROR" and component != "notice":         # Hinweise melden sich selbst (notices.py)
        try:
            from notify import notify_error
            notify_error(component, event, rec.get("data", {}))
        except Exception:
            pass
    return rec


def _write(rec):
    try:
        LOGFILE.parent.mkdir(parents=True, exist_ok=True)
        if LOGFILE.exists() and LOGFILE.stat().st_size > MAX_BYTES:
            LOGFILE.replace(LOGFILE.with_suffix(".1.jsonl"))
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _rev_lines(fp, block=256 * 1024):
    """Zeilen einer Datei von hinten nach vorn, blockweise gelesen (1.8.205: vorher die ganze Datei auf einmal – bis
    zu 2 × 8 MB Text und als Zeilenliste ein Vielfaches davon im Webserver, bei jedem Öffnen von System → Protokoll)."""
    try:
        f = open(fp, "rb")
    except OSError:
        return
    with f:
        f.seek(0, 2)
        pos, rest = f.tell(), b""
        while pos > 0:
            n = min(block, pos)
            pos -= n
            f.seek(pos)
            parts = (f.read(n) + rest).split(b"\n")
            rest = parts[0]                                   # Anfang der Zeile steht ggf. im Block davor
            for ln in reversed(parts[1:]):
                if ln:
                    yield ln.decode("utf-8", errors="replace")
        if rest:
            yield rest.decode("utf-8", errors="replace")


def _iter(level=None, component=None, since=None, q=None):
    """Passende Einträge, neueste zuerst (aktuelle Datei, dann die alte Fassung)."""
    min_idx = LEVELS.index(level) if level in LEVELS else 0
    ql = q.lower() if q else None
    for fp in (LOGFILE, LOGFILE.with_suffix(".1.jsonl")):
        for line in _rev_lines(fp):
            if since and line.startswith('{"ts": "') and line[8:33] < since:   # Zeit ohne JSON-Auswertung prüfen
                continue
            if ql and ql not in line.lower():
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if LEVELS.index(r.get("level", "INFO")) < min_idx:
                continue
            if component and r.get("component") != component:
                continue
            if since and r.get("ts", "") < since:
                continue
            yield r


def read(limit=500, level=None, component=None, since=None, q=None, offset=0):
    """Neueste Einträge zuerst; offset überspringt so viele passende Einträge (Blättern)."""
    out = []
    skip = int(offset or 0)
    for r in _iter(level, component, since, q):
        if skip:
            skip -= 1
            continue
        out.append(r)
        if len(out) >= limit:
            break
    return out


def summary(hours=24, limit=20000):
    """Zählung der letzten Stunden – im Durchlauf gezählt, ohne alle Einträge im Speicher zu halten (1.8.205)."""
    since = datetime.fromtimestamp(time.time() - hours * 3600, timezone.utc).isoformat(timespec="seconds")
    by_level = {l: 0 for l in LEVELS}
    by_component = {}
    errors = []
    total = 0
    for r in _iter(since=since):
        total += 1
        lv = r.get("level", "INFO") if r.get("level") in LEVELS else "INFO"
        by_level[lv] += 1
        c = by_component.setdefault(r.get("component"), {l: 0 for l in LEVELS})
        c[lv] += 1
        if lv in ("ERROR", "WARN") and len(errors) < 20:
            errors.append(r)
        if total >= limit:
            break
    return {"hours": hours, "since": since, "total": total, "by_level": by_level,
            "by_component": by_component, "recent_problems": errors}


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("applog.py LEVEL COMPONENT EVENT [key=value ...]")
        sys.exit(1)
    kv = {}
    for a in sys.argv[4:]:
        if "=" in a:
            k, v = a.split("=", 1)
            kv[k] = v
    log(sys.argv[1], sys.argv[2], sys.argv[3], **kv)
