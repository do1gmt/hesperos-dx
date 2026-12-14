#!/usr/bin/env python3
"""Breite PD-Modi (PD 90 … PD 290) als Ton erzeugen – schnell mit numpy, für den Selbsttest des Live-SSTV (1.8.199).

    python3 devtools/pd_sstv.py "PD 160" ausgabe.wav

Kopf: VIS (Vorton 1900 Hz, Startbit 1200 Hz, 7 Datenbits + Parität zu 30 ms, 1 = 1100 Hz, 0 = 1300 Hz, Stoppbit),
danach Zeilenpaare: Synchron 1200 Hz 20 ms, Lücke 1500 Hz, Y0, R-Y, B-Y, Y1 (1500 Hz schwarz … 2300 Hz weiß).
Testbild wie bei narrow_sstv: senkrechte Farbbalken, darunter ein Grauverlauf. Davor und dahinter nur Rauschen."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import narrow_sstv as N  # noqa: E402
import sstv_decode as SD  # noqa: E402

RATE = 24000


def encode(name, noise=0.05, lead_s=20.0, tail_s=20.0, offset=0.0, seed=1):
    """Rückgabe (Ton float32, Original-Bild H×W×3)."""
    mode = next(m for m in SD.MODES.values() if m["name"] == name)
    W, H = mode["width"], mode["height"]
    img = N.test_image(W, H)
    y, cb, cr = N._rgb2ycc(img)
    fr = []

    def tone(f, ms):
        fr.append(np.full(int(round(ms * RATE / 1000)), float(f)))

    def pix(v, ms):
        n = int(round(ms * RATE / 1000))
        idx = np.minimum((np.arange(n) * len(v) / n).astype(int), len(v) - 1)
        fr.append(1500 + np.clip(v, 0, 255)[idx] / 255 * 800)

    tone(1900, 300); tone(1200, 10); tone(1900, 300); tone(1200, 30)
    bits = [(mode["vis"] >> b) & 1 for b in range(7)]
    bits.append(sum(bits) % 2)
    for b in bits:
        tone(1100 if b else 1300, 30)
    tone(1200, 30)
    for L in range(0, H, 2):
        for nm, d in mode["segs"]:
            if nm == "sync":
                tone(1200, d)
            elif nm == "gap":
                tone(1500, d)
            elif nm == "Y0":
                pix(y[L], d)
            elif nm == "Y1":
                pix(y[L + 1], d)
            elif nm == "Cr":
                pix((cr[L] + cr[L + 1]) / 2, d)
            elif nm == "Cb":
                pix((cb[L] + cb[L + 1]) / 2, d)
    f = np.concatenate(fr) + offset
    rng = np.random.default_rng(seed)
    sig = 0.5 * np.sin(2 * np.pi * np.cumsum(f) / RATE) + rng.normal(0, noise, len(f))
    a = np.concatenate([rng.normal(0, noise, int(lead_s * RATE)), sig, rng.normal(0, noise, int(tail_s * RATE))])
    return a.astype(np.float32), img


if __name__ == "__main__":
    import wave
    a, _ = encode(sys.argv[1])
    with wave.open(sys.argv[2], "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())
