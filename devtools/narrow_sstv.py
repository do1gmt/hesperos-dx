#!/usr/bin/env python3
"""Schmale MMSSTV-Modi (MP73-N, MP110-N, MP140-N, MC110-N …) als Ton erzeugen – für den Selbsttest des Dekoders.

  python3 devtools/narrow_sstv.py MP73-N ausgabe.wav [verstimmung_hz]

Kopf: Vorton 1900/2300 Hz, Startbit 1900 Hz, 24 Bit N-VIS zu 22 ms (1 = 1900 Hz, 0 = 2100 Hz, höchstes Bit zuerst),
danach die Zeilen: Synchron 1900 Hz, Lücke 2044 Hz, Bildsignal 2044 (schwarz) … 2300 Hz (weiß).
Testbild: senkrechte Farbbalken, darunter ein Grauverlauf."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import sstv_decode as SD  # noqa: E402

RATE = 24000
BARS = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0), (255, 0, 255), (255, 0, 0), (0, 0, 255), (0, 0, 0)]


def test_image(w=320, h=256):
    img = np.zeros((h, w, 3), np.float64)
    for x in range(w):
        img[: h // 2, x] = BARS[min(7, x * 8 // w)]
        img[h // 2:, x] = (x * 255 / (w - 1),) * 3
    return img


def _rgb2ycc(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128 + (b - y) / 1.772
    cr = 128 + (r - y) / 1.402
    return y, cb, cr


def encode(name, img=None, offset=0.0, noise=0.0, lead_s=1.0, tail_s=1.0, seed=1):
    mode = next(m for m in SD.NARROW if m["name"] == name)
    img = test_image() if img is None else img
    fb, fw, fs = mode["f_black"], mode["f_white"], mode["f_sync"]
    lvl = lambda v: fb + np.clip(v, 0, 255) / 255.0 * (fw - fb)
    parts = []                                            # (Frequenzen je Abtastwert)

    def tone(freq, ms):
        n = int(round(ms * RATE / 1000.0))
        parts.append(np.full(n, freq, np.float64))

    def pixels(vals, ms):
        n = int(round(ms * RATE / 1000.0))
        idx = np.minimum((np.arange(n) * len(vals) / n).astype(int), len(vals) - 1)
        parts.append(lvl(np.asarray(vals))[idx])

    tone(1500.0, lead_s * 1000)                           # irgendetwas davor (Rauschen kommt dazu)
    for _ in range(2):
        tone(1900.0, 100.0); tone(2300.0, 100.0)
    tone(1900.0, 22.0)                                    # Startbit
    code = mode["nvis"]
    g = [[1, 0, 1, 1, 0, 1], [0, 1, 0, 1, 0, 1], [(code >> (5 - k)) & 1 for k in range(6)]]
    g.append([a ^ b for a, b in zip(g[1], g[2])])
    for grp in g:
        for bit in grp:
            tone(1900.0 if bit else 2100.0, 22.0)
    segs = mode["segs"]
    if mode["color"] == "pd":
        y, cb, cr = _rgb2ycc(img)
        for L in range(0, mode["height"], 2):
            for nm, d in segs:
                if nm == "sync":
                    tone(fs, d)
                elif nm == "gap":
                    tone(fb, d)
                elif nm == "Y0":
                    pixels(y[L], d)
                elif nm == "Y1":
                    pixels(y[L + 1], d)
                elif nm == "Cr":
                    pixels((cr[L] + cr[L + 1]) / 2, d)
                elif nm == "Cb":
                    pixels((cb[L] + cb[L + 1]) / 2, d)
    else:
        for L in range(mode["height"]):
            for nm, d in segs:
                if nm == "sync":
                    tone(fs, d)
                elif nm == "gap":
                    tone(fb, d)
                else:
                    pixels(img[L, :, "RGB".index(nm)], d)
    tone(1500.0, tail_s * 1000)
    fr = np.concatenate(parts) + offset
    ph = 2 * np.pi * np.cumsum(fr) / RATE
    a = 0.5 * np.sin(ph)
    if noise:
        a += np.random.default_rng(seed).normal(0, noise, len(a))
    return a.astype(np.float32), img


if __name__ == "__main__":
    import soundfile as sf
    a, _ = encode(sys.argv[1], offset=float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
    sf.write(sys.argv[2], a, RATE)
    print(f"{sys.argv[2]}: {len(a) / RATE:.1f} s")
