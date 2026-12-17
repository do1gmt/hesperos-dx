#!/usr/bin/env python3
"""Läuft hier gerade SSTV? (1.8.228, Frequenzpool) – in wenigen Sekunden Ton, auch mitten im Bild.

Der Dekoder braucht den Bildanfang (VIS); zum Absuchen reicht das nicht, man kommt meist mitten in ein Bild. Hier
zählt das, was jede SSTV-Zeile hat: einen kurzen Synchronimpuls bei 1200 Hz (Martin 4,9 ms, Scottie/Robot 9 ms,
PD 20 ms) im festen Zeilentakt (Robot 36: 150 ms … Scottie DX: 1,05 s), dazwischen Bildinhalt bei 1500–2300 Hz.

  1. Momentanfrequenz (wie der Dekoder), auf 1 ms gemittelt.
  2. Impulse: 3–35 ms lang bei 1030–1380 Hz (verträgt gut ±100 Hz Verstimmung). Rauschen trifft das selten so lange
     am Stück, Sprache, CW, FT8 und RTTY liegen länger oder gar nicht dort.
  3. Wiederholen sich die Impulse im Takt einer SSTV-Zeile (Autokorrelation 140–1100 ms) und liegt der übrige Ton
     überwiegend im Bildbereich, ist es SSTV. Trifft der Takt den eines gängigen Modus, reicht eine schwächere
     Wiederholung (verrauschter Empfang).

Rechenzeit auf dem Pi: wenige zehn Millisekunden für 8 s Ton."""
import numpy as np

SYNC_HZ = (1030.0, 1380.0)
IMG_HZ = (1450.0, 2400.0)
PULSE_MS = (3, 35)
LAG_MS = (140, 1100)
MIN_S = 3.0
# Zeilentakt der gängigen Modi (ms) – trifft der Takt einen davon, reicht eine schwächere Wiederholung (verrauscht)
LINES_MS = {"Robot 36": 150.0, "Robot 72": 300.0, "Martin 1": 446.4, "Martin 2": 226.8, "Scottie 1": 428.2,
            "Scottie 2": 277.7, "Scottie DX": 1050.3, "PD 50": 388.2, "PD 90": 703.0, "PD 120": 508.5, "PD 160": 804.4,
            "PD 180": 754.2, "PD 240": 1000.0, "PD 290": 937.3, "Pasokon P3": 409.4, "Pasokon P5": 614.0,
            "Pasokon P7": 818.9, "Wraase SC2-180": 711.0, "Wraase SC2-120": 475.5}


def _known(lag):
    for name, ms in LINES_MS.items():
        if abs(lag - ms) <= max(4.0, 0.015 * ms):
            return name
    return None


def analyze(x, rate):
    """dict mit sstv (bool), score (0–1), line_ms, like (passender Modus), duty, img, pulses – oder None (zu kurz)."""
    import sstv_decode as SD
    x = np.asarray(x, dtype=np.float32)
    if len(x) < MIN_S * rate or not np.any(x):
        return None
    f = SD.tone_frequency(x, rate, band=(900, 2600))
    k = max(1, int(rate / 1000))
    g = f[: len(f) // k * k].reshape(-1, k).mean(axis=1)            # 1 ms je Wert
    g = g[50:-50] if len(g) > 400 else g                             # Filterränder weg
    sync = (g > SYNC_HZ[0]) & (g < SYNC_HZ[1])
    img = float(((g > IMG_HZ[0]) & (g < IMG_HZ[1])).mean())
    # Impulse: zusammenhängende Stücke passender Länge
    d = np.diff(np.concatenate(([0], sync.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    lens = ends - starts
    keep = (lens >= PULSE_MS[0]) & (lens <= PULSE_MS[1])
    p = np.zeros(len(g), dtype=np.float64)
    for s, e in zip(starts[keep], ends[keep]):
        p[s:e] = 1.0
    n = int(keep.sum())
    duty = float(p.mean())
    out = {"sstv": False, "score": 0.0, "line_ms": None, "duty": round(duty, 4), "img": round(img, 3), "pulses": n}
    if n < 5 or duty <= 0 or duty > 0.15:
        return out
    q = p - duty
    m = 1 << int(np.ceil(np.log2(2 * len(q))))
    F = np.fft.rfft(q, m)
    ac = np.fft.irfft(F * np.conj(F), m)[: len(q)]
    if ac[0] <= 0:
        return out
    ac = ac / ac[0]
    lo, hi = LAG_MS[0], min(LAG_MS[1], len(ac) // 3)
    if hi <= lo:
        return out
    lag = lo + int(np.argmax(ac[lo:hi]))
    score = float(ac[lag])
    known = _known(lag)
    out.update(score=round(score, 3), line_ms=lag, like=known)
    out["sstv"] = bool((score >= 0.3 or (known and score >= 0.18)) and img >= 0.4 and n >= max(5, 0.5 * len(g) / lag))
    return out
