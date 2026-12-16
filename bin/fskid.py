#!/usr/bin/env python3
"""FSK-ID nach einem SSTV-Bild lesen (1.8.227; MMSSTV/QSSTV/pysstv): 22 ms je Bit, 1900 Hz = 1, 2100 Hz = 0, 6 Bit je Zeichen
(niedrigstes zuerst, Zeichen − 0x20), Rahmen 0x20 0x2A … 0x01."""
import re
import numpy as np

BIT_S = 0.022
F1, F0 = 1900.0, 2100.0
CALL_RE = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?$")
HEAD = [0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 0, 1]          # 0x20, 0x2A, niedrigstes Bit zuerst


def _energy(x, rate, f, n):
    t = np.arange(len(x)) / rate
    y = x * np.exp(-2j * np.pi * f * t)
    c = np.concatenate(([0], np.cumsum(y)))
    return np.abs(c[n:] - c[:-n])                      # Betrag über ein Fenster von n Werten ab jeder Stelle


def decode(x, rate):
    """Rufzeichen aus der FSK-ID oder None."""
    x = np.asarray(x, dtype=np.float64)
    n = int(round(BIT_S * rate))
    if len(x) < n * 30:
        return None
    e1, e0 = _energy(x, rate, F1, n), _energy(x, rate, F0, n)
    pw = np.sqrt(np.convolve(x * x, np.ones(n), "valid") * n) + 1e-9   # zum Vergleich: ganze Energie im Fenster
    d = (e1 - e0) / (e1 + e0 + 1e-9)
    strong = (e1 + e0) / pw > 0.5                       # Ton liegt wirklich bei 1900/2100 Hz
    step = max(1, n // 11)
    best = None
    for off in range(0, n, step):
        idx = np.arange(off, len(d), n)
        bits = (d[idx] > 0).astype(int)
        ok = strong[idx]
        b = bits.tolist()
        for i in range(0, len(b) - 24):
            if b[i:i + 12] != HEAD or not ok[i:i + 12].all():
                continue
            out, j = "", i + 12
            while j + 6 <= len(b) and len(out) <= 12:
                if not ok[j:j + 6].all():
                    break
                v = sum(b[j + k] << k for k in range(6))
                j += 6
                if v == 0x01:
                    if CALL_RE.match(out):
                        return out
                    break
                out += chr(v + 0x20)
            if out and CALL_RE.match(out) and best is None:
                best = out
    return best
