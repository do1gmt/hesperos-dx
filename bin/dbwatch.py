#!/usr/bin/env python3
"""Wer schreibt wie oft in die Datenbanken? (1.8.168, nur zur Diagnose)

Jede SQLite-Verbindung eines Prozesses bekommt einen Beobachter (set_trace_callback). Gezählt werden nur
schreibende Befehle (INSERT, UPDATE, DELETE, REPLACE) und Abschlüsse (COMMIT) – je Datenbankdatei, Tabelle und
der Stelle im Programm, die sie ausgelöst hat (Datei:Funktion). Jeder COMMIT ist ein Schreibvorgang im WAL auf der
Speicherkarte; daraus wird sichtbar, was sich zu bündeln lohnt. Nur Zähler im Arbeitsspeicher, keine Inhalte.

Der Zeitplaner (eigener Prozess) legt seine Zähler alle 10 min als kleine Datei in den RAM-Ordner (rundir), die
Diagnose liest beide.
"""
import json
import os
import re
import sqlite3
import sys
import threading
import time
from collections import Counter

_orig = sqlite3.connect
_lock = threading.Lock()
_cnt = Counter()
_st = {"started": 0.0, "proc": ""}
_WR = re.compile(r"^\s*(INSERT(?:\s+OR\s+\w+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)\s+[\"`\[]?(\w+)", re.I)
_HERE = os.path.dirname(os.path.abspath(__file__))


def _caller():
    f = sys._getframe(3)
    while f is not None:
        fn = f.f_code.co_filename
        if fn.startswith(_HERE) and not fn.endswith("dbwatch.py"):
            return f"{os.path.basename(fn)}:{f.f_code.co_name}"
        f = f.f_back
    return "?"


def _wrap(db_name):
    def cb(sql):
        s = sql.lstrip()[:60]
        u = s[:6].upper()
        if u == "COMMIT":
            key = (db_name, "COMMIT", _caller())
        elif u in ("INSERT", "UPDATE", "DELETE", "REPLAC"):
            m = _WR.match(s)
            key = (db_name, m.group(2) if m else "?", _caller())
        else:
            return
        with _lock:
            _cnt[key] += 1
    return cb


def _connect(database, *a, **k):
    con = _orig(database, *a, **k)
    try:
        con.set_trace_callback(_wrap(os.path.basename(str(database))))
    except Exception:
        pass
    return con


def install(proc="webapp"):
    """Ab jetzt jede neue Verbindung dieses Prozesses beobachten."""
    if sqlite3.connect is _connect:
        return
    _st.update(started=time.time(), proc=proc)
    sqlite3.connect = _connect


def snapshot():
    with _lock:
        return {"started": _st["started"], "proc": _st["proc"], "t": time.time(),
                "counts": [[d, t, c, n] for (d, t, c), n in _cnt.items()]}


def save_ram(proc="scheduler"):
    """Zähler des Zeitplaners in den RAM-Ordner (alle 10 min aufgerufen)."""
    try:
        import rundir
        p = rundir.path(f"dbwatch_{proc}.json")
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(snapshot()))
        os.replace(tmp, p)
    except Exception:
        pass


def _table(snap):
    hours = max(1 / 60, (snap["t"] - snap["started"]) / 3600) if snap.get("started") else 1
    rows = sorted(snap.get("counts") or [], key=lambda r: -r[3])
    out = [f"{snap.get('proc') or '?'}: seit {time.strftime('%Y-%m-%d %H:%M', time.localtime(snap['started'])) if snap.get('started') else '?'}"
           f" ({hours:.1f} h) – je Stunde, Datenbank · Tabelle (COMMIT = Abschluss) · Stelle im Programm"]
    commits = sum(r[3] for r in rows if r[1] == "COMMIT")
    out.append(f"  COMMITs gesamt: {commits / hours:.0f}/h")
    for d, t, c, n in rows[:40]:
        out.append(f"{n / hours:9.1f}  {d:<14} {t:<22} {c}")
    return "\n".join(out) + "\n"


def report():
    """Text für die Diagnose: dieser Prozess und – falls vorhanden – der Zeitplaner."""
    parts = []
    if _st["started"]:
        parts.append(_table(snapshot()))
    else:
        parts.append("Zählung läuft in diesem Prozess nicht\n")
    try:
        import rundir
        p = rundir.path("dbwatch_scheduler.json")
        if p.exists():
            parts.append(_table(json.loads(p.read_text())))
    except Exception as e:
        parts.append(f"Zeitplaner: {type(e).__name__}: {e}\n")
    return "\n".join(parts)
