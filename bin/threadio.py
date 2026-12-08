#!/usr/bin/env python3
"""Welcher Faden im Webserver schreibt wie viel auf die Speicherkarte? (1.8.183, nur zur Diagnose)

Linux zählt die geschriebenen Bytes nicht nur je Prozess, sondern auch je Faden (/proc/self/task/<tid>/io,
write_bytes – was der Faden ans Laufwerk geschickt hat; Arbeitsspeicher-Ordner wie /tmp und /dev/shm zählen nicht).
Ein kleiner Faden schaut alle 30 s nach und ordnet die Zähler dem Namen des Python-Fadens zu (z. B.
„housekeeping_loop“, „meshbot“, „process_request_thread“ für Anfragen aus dem Browser). Endet ein Faden, bleibt sein
letzter Stand unter seinem Namen stehen – so zählen auch die vielen kurzen Anfrage-Fäden mit. Nur Zähler im
Arbeitsspeicher, kostet praktisch nichts.
"""
import re
import threading
import time
from collections import Counter

_lock = threading.Lock()
_live = {}                    # tid → (Name, write_bytes, read_bytes zuletzt gesehen)
_ended = Counter()            # Name → Bytes geschrieben (beendete Fäden)
_ended_n = Counter()          # Name → Zahl beendeter Fäden
_st = {"started": 0.0, "base": 0}
INTERVAL_S = 30


def _name(t):
    """„Thread-12 (process_request_thread)“ → „process_request_thread“; benannte Fäden behalten ihren Namen."""
    n = t.name or "?"
    m = re.match(r"^Thread-\d+ \((.+)\)$", n)
    if m:
        return m.group(1)
    return re.sub(r"-\d+$", "", n)


def _io(tid):
    try:
        with open(f"/proc/self/task/{tid}/io", encoding="ascii") as f:
            d = dict(line.split(": ") for line in f.read().splitlines() if ": " in line)
        return int(d.get("write_bytes", 0))
    except (OSError, ValueError):
        return None


def _proc_io():
    try:
        with open("/proc/self/io", encoding="ascii") as f:
            d = dict(line.split(": ") for line in f.read().splitlines() if ": " in line)
        return int(d.get("write_bytes", 0))
    except (OSError, ValueError):
        return 0


def sample():
    seen = {}
    for t in threading.enumerate():
        tid = getattr(t, "native_id", None)
        if tid is None:
            continue
        w = _io(tid)
        if w is not None:
            seen[tid] = (_name(t), w)
    with _lock:
        for tid, (n, w) in list(_live.items()):
            if tid not in seen:                       # beendet: letzten Stand behalten (ohne den Stand beim Start)
                _ended[n] += max(0, w - (_st.get("at_start") or {}).pop(tid, 0))
                _ended_n[n] += 1
                del _live[tid]
        _live.update(seen)


def _loop():
    while True:
        time.sleep(INTERVAL_S)
        try:
            sample()
        except Exception:
            pass


def install():
    if _st["started"]:
        return
    _st["started"] = time.time()
    _st["base"] = _proc_io()                          # was vor dem Start geschrieben wurde, zählt nicht
    sample()
    with _lock:                                       # Stand beim Start abziehen: gezählt wird ab jetzt
        _st["at_start"] = {tid: w for tid, (n, w) in _live.items()}
    threading.Thread(target=_loop, daemon=True, name="threadio").start()


def report():
    if not _st["started"]:
        return "nicht aktiv\n"
    sample()
    h = max((time.time() - _st["started"]) / 3600, 1e-6)
    a0 = _st.get("at_start") or {}
    with _lock:
        per = Counter(_ended)
        cnt = Counter(_ended_n)
        for tid, (n, w) in _live.items():
            per[n] += max(0, w - a0.get(tid, 0))
            cnt[n] += 1
    total = max(0, _proc_io() - _st["base"])
    known = sum(per.values())
    t0 = time.strftime("%Y-%m-%d %H:%M", time.localtime(_st["started"]))
    out = [f"Webserver je Faden: seit {t0} ({h:.1f} h) geschrieben – MB gesamt · MB/h · ≈ GB/Tag · Fäden · Name",
           f"  Prozess gesamt: {total / 1e6:.1f} MB ({total / 1e6 / h:.1f} MB/h ≈ {total / 1e9 / h * 24:.2f} GB/Tag)", ""]
    for n, b in per.most_common(40):
        if b <= 0:
            continue
        out.append(f"  {b / 1e6:9.1f} {b / 1e6 / h:9.2f} {b / 1e9 / h * 24:8.2f} {cnt[n]:6d}  {n}")
    rest = total - known
    if rest > 1e6:
        out.append(f"  {rest / 1e6:9.1f} {rest / 1e6 / h:9.2f} {rest / 1e9 / h * 24:8.2f}      –  (kurze Fäden, die zwischen zwei Blicken "
                   f"begannen und endeten)")
    return "\n".join(out) + "\n"
