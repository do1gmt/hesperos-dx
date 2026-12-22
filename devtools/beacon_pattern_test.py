#!/usr/bin/env python3
"""Wie sicher erkennt bin/ncdxf.py eine NCDXF-Bake – und was hält es fälschlich dafür? (1.8.277)

Schickt künstliche 10-s-Plätze durch die alte Messung (beacons.measure: „etwas geht an und aus“) und durch die Suche nach
dem Morsemuster. Aus den höchsten Werten der Fremdsignale stammt SCORE_MIN. Keine echten Aufnahmen.

    python3 devtools/beacon_pattern_test.py [Versuche je Signalart, Vorgabe 200]"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
import beacons as B      # noqa: E402
import ncdxf as N        # noqa: E402

FS, DUR = 8000, 10.2
n = int(DUR * FS)
T = np.arange(n) / FS


def amp(db):
    return math.sqrt(10 ** (db / 10) * 24.0 / FS)


def fade(rng, hz):
    m = int(DUR * hz * 4) + 8
    c = np.abs(np.convolve(rng.normal(size=m) + 1j * rng.normal(size=m), np.hanning(5), "same"))
    return np.interp(T, np.linspace(0, DUR, m), c / np.sqrt((c ** 2).mean()))


def tone(e, f, rng):
    return e * np.exp(1j * (2 * np.pi * f * T + rng.uniform(0, 6.28)))


def carrier(rng):
    return tone(fade(rng, rng.uniform(.1, 2)), rng.uniform(-280, 280), rng)


def broadcast(rng):                                     # Seitenband eines Rundfunksenders: Sprache oder Musik im Fenster
    s = np.fft.fft(rng.normal(size=n) + 1j * rng.normal(size=n))
    f = np.fft.fftfreq(n, 1 / FS)
    s[np.abs(f) > 350] = 0
    s = np.fft.ifft(s)
    s /= np.sqrt((np.abs(s) ** 2).mean())
    syl = np.clip(np.sin(2 * np.pi * rng.uniform(1.5, 6) * T + rng.uniform(0, 6)) + rng.uniform(-.5, .6), 0, None)
    p0 = rng.uniform(80, 200) * (1 + .1 * np.sin(2 * np.pi * rng.uniform(.3, 2) * T))
    pit = sum(np.exp(2j * np.pi * np.cumsum(k * p0) / FS + 1j * rng.uniform(0, 6)) for k in (-3, -2, -1, 1, 2, 3))
    return (s * .5 + pit * .4) * syl * fade(rng, .5)


def rtty(rng):
    bd = rng.choice([45.45, 50, 75])
    b = np.repeat(rng.integers(0, 2, int(DUR * bd) + 4), int(FS / bd) + 1)[:n]
    return np.exp(2j * np.pi * np.cumsum(b * rng.choice([85., 170., 450.]) + rng.uniform(-250, 150)) / FS) * fade(rng, .3)


def ft8(rng):
    k = int(rng.choice([.16, .048]) * FS)
    s = np.repeat(rng.integers(0, 8, n // k + 1), k)[:n].astype(float)
    a = np.ones(n)
    a[int(rng.uniform(.2, 1) * n):] = 0
    return a * np.exp(2j * np.pi * np.cumsum(s * FS / k + rng.uniform(-280, 200)) / FS) * fade(rng, .3)


def morse(rng):
    al = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    txt = " ".join("".join(rng.choice(al, rng.integers(2, 7))) for _ in range(14))
    on, _ = N.keying(txt, 1.2 / rng.uniform(14, 32))
    e = np.zeros(n)
    d = rng.uniform(0, 2)
    for a, b in on:
        e[max(0, int((a - d) * FS)):max(0, int((b - d) * FS))] = 1
    return tone(np.convolve(e, np.ones(40) / 40, "same") * fade(rng, .3), rng.uniform(-280, 280), rng)


def morse22(rng):                                       # fremdes Rufzeichen genau im Tempo der Baken, zum Beginn des Platzes
    al, zi = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), list("0123456789")
    c = "".join(rng.choice(al, rng.integers(1, 3))) + rng.choice(zi) + "".join(rng.choice(al, rng.integers(1, 4)))
    return N.synth(c, FS, 0, rng.uniform(-200, 200), rng.uniform(-.2, .6), seed=int(rng.integers(1 << 30)), noise=False) / amp(0)


def pulses(rng):                                        # Netzteil, Weidezaun, Radar
    g = np.mod(T * rng.uniform(.3, 9) + rng.uniform(), 1) < rng.uniform(.08, .6)
    if rng.uniform() < .5:
        return tone(g.astype(float), rng.uniform(-280, 280), rng)
    return g * (rng.normal(size=n) + 1j * rng.normal(size=n)) * 2


def packet(rng):                                        # Datenpakete (PACTOR, VARA, Packet): Blöcke mit Pausen
    s = np.fft.fft(rng.normal(size=n) + 1j * rng.normal(size=n))
    f = np.fft.fftfreq(n, 1 / FS)
    a = rng.uniform(-300, 200)
    s[(f < a) | (f > a + rng.uniform(60, 500))] = 0
    s = np.fft.ifft(s)
    s /= np.sqrt((np.abs(s) ** 2).mean())
    return s * 3 * (np.mod(T / rng.uniform(.8, 4.5) + rng.uniform(), 1) < rng.uniform(.4, .9))


FOREIGN = (("nur Rauschen", None), ("Träger mit Schwund", carrier), ("Rundfunk", broadcast), ("RTTY/FSK", rtty), ("FT8/FT4", ft8),
           ("fremdes CW", morse), ("fremdes Rufzeichen, Bakentempo", morse22), ("pulsender Störer", pulses), ("Datenpakete", packet))
ACTIVE = [c for c in B.CALLS if c not in B.OFF_AIR]


def noise(rng):
    return (rng.normal(size=n) + 1j * rng.normal(size=n)) / math.sqrt(2)


def old(x):
    m = B.measure(x[int((N.LEAD_S + B.GUARD_S[0]) * FS):int((N.LEAD_S + 10 - B.GUARD_S[1]) * FS)], FS, center=0.0, win=300)
    return bool(m and m["heard"])


def main():
    R = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rng = np.random.default_rng(11)
    top = []
    print(f"Fremdsignale, {R} Versuche je Art, 8–45 dB: alte Messung | Muster gefunden | höchste Ähnlichkeit (99 %, max)")
    for name, g in FOREIGN:
        a = b = 0
        sc = []
        for k in range(R):
            x = noise(rng) + (g(rng) * amp(rng.uniform(8, 45)) if g else 0)
            d = N.detect(x, FS, ACTIVE[k % len(ACTIVE)], B.CALLS)
            a += old(x)
            b += d["found"]
            sc.append(d["score"])
        top += sc
        print(f"  {name:32s} {100 * a / R:5.1f} % | {b:3d} von {R} | {np.percentile(sc, 99):.2f}, {max(sc):.2f}")
    print(f"  zusammen: 99,9 % unter {np.percentile(top, 99.9):.2f}, höchster Wert {max(top):.2f} (SCORE_MIN {N.SCORE_MIN})")
    print("Echte Bake (Zeitversatz −0,1 … 0,7 s, Ablage ±250 Hz): alte Messung | Muster gefunden | Ähnlichkeit (Median, 5 %)")
    for db in (4, 6, 8, 10, 12, 15, 20, 30):
        for fd in (0.0, 0.3, 1.0):
            a = b = 0
            sc = []
            for k in range(R):
                c = ACTIVE[k % len(ACTIVE)]
                x = N.synth(c, FS, db, rng.uniform(-250, 250), rng.uniform(-.1, .7), seed=int(rng.integers(1 << 30)), fade_hz=fd)
                d = N.detect(x, FS, c, B.CALLS)
                a += old(x)
                b += d["found"]
                sc.append(d["score"])
            print(f"  {db:2d} dB {'ruhig        ' if not fd else f'Schwund {fd} Hz'} {100 * a / R:5.1f} % | {100 * b / R:5.1f} % | {np.median(sc):.2f}, {np.percentile(sc, 5):.2f}")


if __name__ == "__main__":
    main()
