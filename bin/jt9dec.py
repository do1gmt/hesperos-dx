#!/usr/bin/env python3
"""Zweiter Dekoder für FT8/FT4: jt9 aus dem Paket wsjtx (1.8.294) – nur für die FT8-Ansicht.

ft8_lib ist in Hundertstelsekunden fertig, findet aber deutlich weniger: an 38 echten 20-m-Aufnahmen 694 Meldungen,
jt9 mit „-d 1“ 887, mit „-d 2“ 1008 („-d 3“ nur noch 2 % mehr bei der anderthalbfachen Rechenzeit – nicht benutzt).
Darum läuft in der FT8-Ansicht erst ft8_lib, dann jt9 hinterher, und nur das Neue kommt dazu.

Stufe nach Rechenzeit: Gemessen wird jeder Lauf. Er soll in BUDGET_S fertig sein; dauert er länger, geht es eine Stufe
herunter, ist mehrmals hintereinander reichlich Luft, eine hinauf. Reicht es auch auf Stufe 1 nicht (Pi stark
belastet), setzt jt9 PAUSE_S aus. Nie laufen zwei gleichzeitig. Dateien liegen im RAM-Ordner, jt9 läuft mit nice 10.
Fehlt das Paket, bleibt alles beim Dekoder ft8_lib."""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
BUDGET_S = {"ft8": 7.0, "ft4": 3.5}          # nach Taktende: danach interessiert schon der nächste Takt
UP_FACTOR, UP_AFTER = 4.0, 4                 # Stufe 2 braucht rund das Dreifache von Stufe 1
PAUSE_S = 300
LEVELS = (1, 2)
LINE = re.compile(r"^\s*(\d{4,6})\s+(-?\d+)\s+(-?\d+\.\d+)\s+(\d+)\s+[~+]\s\s?(.*)$")
_state = {"level": 1, "calm": 0, "over": 0, "pause": 0.0, "last_s": None, "skipped": 0}
_busy = threading.Lock()


def available():
    return shutil.which("jt9")


def wanted(settings):
    """Lohnt sich das Paket auf diesem Pi? Nicht, wenn er nur Satelliten aufnimmt (setup_system.sh fragt das)."""
    s = settings or {}
    if (s.get("trx") or {}).get("enabled"):
        return True
    bands = [b for b in (s.get("selected_bands") or []) if b != "Satelliten"]
    return bool(bands) or not s.get("selected_bands")


def parse(text):
    """Zeilen von jt9 → [{snr, dt, audio_hz, text}]. Unsichere („?“) fallen weg."""
    out = []
    for line in (text or "").splitlines():
        m = LINE.match(line)
        if not m:
            continue
        msg, tail = m.group(5)[:37].strip(), m.group(5)[37:]
        if "?" in tail or len(msg) < 3:
            continue
        out.append({"snr": float(m.group(2)), "dt": float(m.group(3)), "audio_hz": int(m.group(4)), "text": msg})
    return out


def _key(t):
    return re.sub(r"<[^>]*>", "<>", str(t).upper())


def extra(have, more):
    """Was jt9 zusätzlich hat: gleicher Text (abgekürzte Rufzeichen <…> zählen als gleich) nur einmal."""
    seen = {_key(m["text"]) for m in have}
    out = []
    for m in more:
        k = _key(m["text"])
        if k not in seen:
            seen.add(k)
            out.append(m)
    return out


def adapt(took, proto, st=_state, now=None):
    """Stufe für den nächsten Lauf aus der Dauer des letzten."""
    now = time.time() if now is None else now
    lim = BUDGET_S[proto]
    st["last_s"] = round(took, 1)
    if took > lim:
        st["calm"] = 0
        if st["level"] > LEVELS[0]:
            st["level"], st["over"] = st["level"] - 1, 0
        else:
            st["over"] += 1
            if st["over"] >= 2:
                st["pause"], st["over"] = now + PAUSE_S, 0
        return
    st["over"] = 0
    st["calm"] = st["calm"] + 1 if took * UP_FACTOR < lim else 0
    if st["calm"] >= UP_AFTER and st["level"] < LEVELS[-1]:
        st["level"], st["calm"] = st["level"] + 1, 0


def state():
    now = time.time()
    return {"available": bool(available()), "level": _state["level"], "last_s": _state["last_s"], "skipped": _state["skipped"],
            "pause_s": max(0, round(_state["pause"] - now)) or None}


def decode(audio, proto):
    """Einen Takt (12 kHz, float) mit jt9 dekodieren. None, wenn es nicht lief (fehlt, pausiert, noch beschäftigt)."""
    exe = available()
    if not exe or proto not in BUDGET_S or time.time() < _state["pause"]:
        return None
    if not _busy.acquire(blocking=False):
        _state["skipped"] += 1
        return None
    try:
        import numpy as np
        import ft8_watch as FW
        import rundir
        d = rundir.ensure() / "jt9"
        d.mkdir(mode=0o700, exist_ok=True)
        wav = d / "takt.wav"
        a = np.zeros(int(FW.SLOT_S[proto] * 12000))
        n = min(len(a), len(audio))
        a[:n] = audio[:n]
        FW.write_wav12k(wav, a)
        args = ["nice", "-n", "10", exe] + (["-8", "-p", "15"] if proto == "ft8" else ["-5"]) + \
               ["-d", str(_state["level"]), "-a", str(d), "-t", str(d), str(wav)]
        t0 = time.monotonic()
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=BUDGET_S[proto] * 1.8, cwd=str(d))
            out = r.stdout
        except subprocess.TimeoutExpired:
            out = ""
        adapt(time.monotonic() - t0, proto)
        return parse(out)
    except (OSError, ValueError):
        return None
    finally:
        _busy.release()


if __name__ == "__main__":
    if sys.argv[1:] == ["wanted"]:
        try:
            s = json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
        except Exception:
            s = {}
        print("ja" if wanted(s) else "nein")
