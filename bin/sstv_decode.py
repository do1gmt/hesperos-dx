#!/usr/bin/env python3
"""
SSTV-Dekoder für Tonaufnahmen (FM-demoduliert, z. B. ISS 145,800 MHz).

  1. Momentanfrequenz des Tons (Hilbert-Transformation, 1–2,6 kHz Bandpass)
  2. VIS-Kopf suchen: 1900 Hz Vorton, 1200 Hz Startbit, 7 Datenbits + Parität (1100/1300 Hz)
  3. Zeilen dekodieren; die Zeilenanfänge werden über die 1200-Hz-Synchronimpulse nachgeführt
     (lineare Ausgleichsgerade) – das gleicht Taktabweichungen der Soundkarte und Doppler-Reste aus.

Unterstützt: Martin 1/2, Scottie 1/2/DX, Robot 36/72, PD 90/120/160/180/240/290
(die ISS sendet meist PD120 oder PD180) und die schmalen MMSSTV-Modi MP73-N, MP110-N, MP140-N, MC110-N, MC140-N,
MC180-N (1.8.93): Bildsignal 2044–2300 Hz, Synchron 1900 Hz, eigener Kopf N-VIS (24 Bit zu 22 ms, 1 = 1900 Hz,
0 = 2100 Hz, Gruppen 101101 · 010101 · Code · 010101 XOR Code) – gebräuchlich auf 30 m (10,132 MHz), wo nur sie
erlaubt sind.

Aufruf:  python3 sstv_decode.py ton.wav [ausgabe_präfix]
"""
import os
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, hilbert, sosfiltfilt

F_SYNC, F_BLACK, F_WHITE = 1200.0, 1500.0, 2300.0


def _martin(scan, width, vis, name):
    g = 0.572
    segs = [("sync", 4.862), ("gap", g), ("G", scan), ("gap", g), ("B", scan), ("gap", g), ("R", scan), ("gap", g)]
    return dict(name=name, vis=vis, width=width, height=256, segs=segs, color="rgb")


def _scottie(scan, width, vis, name):
    g = 1.5
    segs = [("gap", g), ("G", scan), ("gap", g), ("gap", g), ("B", scan), ("gap", g),
            ("sync", 9.0), ("gap", g), ("R", scan), ("gap", g)]
    return dict(name=name, vis=vis, width=width, height=256, segs=segs, color="rgb")


def _pd(pixel, width, height, vis, name):
    t = pixel * width
    segs = [("sync", 20.0), ("gap", 2.08), ("Y0", t), ("Cr", t), ("Cb", t), ("Y1", t)]
    return dict(name=name, vis=vis, width=width, height=height, segs=segs, color="pd", lines_per=2)


def _narrow(nvis, name, color, y, sync=9.0, gap=1.0):
    """Schmale MMSSTV-Modi: MP-N wie PD (Y gerade, R-Y, B-Y, Y ungerade je Zeilenpaar), MC-N wie RGB."""
    if color == "pd":
        segs = [("sync", sync), ("gap", gap), ("Y0", y), ("Cr", y), ("Cb", y), ("Y1", y)]
        m = dict(name=name, width=320, height=256, segs=segs, color="pd", lines_per=2)
    else:
        segs = [("sync", sync), ("gap", gap), ("R", y), ("G", y), ("B", y)]
        m = dict(name=name, width=320, height=256, segs=segs, color="rgb")
    return dict(m, vis=0x100 | nvis, nvis=nvis, narrow=True, f_sync=1900.0, f_black=2044.0, f_white=2300.0, sync_tol=70.0)


NARROW = [_narrow(0x02, "MP73-N", "pd", 140.0), _narrow(0x04, "MP110-N", "pd", 212.0), _narrow(0x05, "MP140-N", "pd", 270.0),
          _narrow(0x14, "MC110-N", "rgb", 143.0, 8.0, 0.5), _narrow(0x15, "MC140-N", "rgb", 180.0, 8.0, 0.5),
          _narrow(0x16, "MC180-N", "rgb", 232.0, 8.0, 0.5)]

MODES = {m["vis"]: m for m in NARROW + [
    _martin(146.432, 320, 0x2C, "Martin 1"),
    _martin(73.216, 160, 0x28, "Martin 2"),
    _scottie(138.24 - 1.5, 320, 0x3C, "Scottie 1"),
    _scottie(88.064 - 1.5, 160, 0x38, "Scottie 2"),
    _scottie(345.6 - 1.5, 320, 0x4C, "Scottie DX"),
    dict(name="Robot 36", vis=0x08, width=320, height=240, color="robot36",
         segs=[("sync", 9.0), ("gap", 3.0), ("Y", 88.0), ("gap", 4.5), ("gap", 1.5), ("C", 44.0)]),
    dict(name="Robot 72", vis=0x0C, width=320, height=240, color="robot72",
         segs=[("sync", 9.0), ("gap", 3.0), ("Y", 138.0), ("gap", 4.5), ("gap", 1.5), ("V", 69.0),
               ("gap", 4.5), ("gap", 1.5), ("U", 69.0)]),
    _pd(0.532, 320, 256, 0x63, "PD 90"),
    _pd(0.19, 640, 496, 0x5F, "PD 120"),
    _pd(0.382, 512, 400, 0x62, "PD 160"),
    _pd(0.286, 640, 496, 0x60, "PD 180"),
    _pd(0.382, 640, 496, 0x61, "PD 240"),
    _pd(0.286, 800, 616, 0x5E, "PD 290"),
]}
NVIS = {m["nvis"]: m for m in NARROW}


def tone_frequency(audio, rate, chunk_s=30.0, pad_s=1.0, inplace=False, band=(1000, 2600)):
    """Momentanfrequenz in Hz je Abtastwert (float32).

    Blockweise (30 s mit 1 s Überlappung): ein ISS-Überflug hat 10–11 min Ton; in einem Stück
    brauchten Filter und Hilbert-Transformation rund 1,4 GB Speicher – auf dem Pi wurde der
    Auswerteprozess dabei vom System beendet, ohne dass etwas im Protokoll stand.
    inplace=True schreibt das Ergebnis in das float32-Tonarray selbst (kein zweites Array:
    bei einem 20-min-Überflug 110 MB weniger)."""
    sos = butter(4, list(band), btype="bandpass", fs=rate, output="sos")
    n = len(audio)
    if inplace and isinstance(audio, np.ndarray) and audio.dtype == np.float32:
        out = audio
    else:
        out = np.empty(n, dtype=np.float32)
    C, P = int(chunk_s * rate), int(pad_s * rate)
    k = max(1, int(rate * 0.00025))                    # kurze Glättung (~0,25 ms) gegen Rauschspitzen
    prev_tail = None                                   # Original-Ton vor dem Block (beim Überschreiben gesichert)
    for s0 in range(0, max(n, 1), C):
        e0 = min(n, s0 + C)
        a1 = min(n, s0 + C + P)
        head = prev_tail if prev_tail is not None else np.zeros(0, np.float32)
        seg = np.concatenate([head, np.asarray(audio[s0:a1], dtype=np.float32)]).astype(np.float64)
        lead = len(head)
        prev_tail = np.array(audio[max(s0, e0 - P):e0], dtype=np.float32)   # vor dem Überschreiben sichern
        if len(seg) < 32:
            out[s0:e0] = 0.0
            continue
        padlen = min(3 * (2 * len(sos) + 1), len(seg) - 1)
        a = sosfiltfilt(sos, seg, padlen=padlen)
        ph = np.unwrap(np.angle(hilbert(a)))
        f = np.diff(ph) * rate / (2 * np.pi)
        f = np.concatenate([f, f[-1:]])
        f = np.convolve(f, np.ones(k) / k, mode="same")
        out[s0:e0] = f[lead:lead + (e0 - s0)]
    return out


def _mean(f, a, b):
    a, b = int(max(0, a)), int(min(len(f), b))
    return float(np.median(f[a:b])) if b > a else 0.0


def find_vis(f, rate, start=0, chunk_s=60.0):
    """Sucht den nächsten VIS-Kopf ab Abtastwert start. Rückgabe (vis, bild_beginn) oder None.
    Blockweise (60 s), damit der Speicherbedarf nicht mit der Aufnahmelänge wächst."""
    n = len(f)
    C = int(chunk_s * rate)
    pre, post = int(0.2 * rate), int(0.4 * rate)
    c0 = int(start)
    while c0 < n - int(0.32 * rate):
        a = max(0, c0 - pre)
        b = min(n, c0 + C + post)
        r = _find_vis_block(f[a:b], rate, c0 - a, min(C, n - c0))
        if r:
            return r[0], r[1] + a
        c0 += C
    return None


def _find_vis_block(f, rate, start, length):
    """find_vis innerhalb eines Blocks: Kandidaten nur ab start, höchstens length Abtastwerte weit."""
    ms = rate / 1000.0
    k = max(1, int(5 * ms))
    sm = np.convolve(f, (np.ones(k) / k).astype(np.float32), mode="same")
    is1200 = np.abs(sm - 1200) < 70
    is1900 = np.abs(sm - 1900) < 70
    # Startbit: ≥ 20 ms 1200 Hz direkt nach ≥ 150 ms 1900 Hz
    i = start
    n = min(len(f), start + length + int(320 * ms))
    step = int(2 * ms)
    while i < n - int(320 * ms):
        lo, hi = max(0, i - int(150 * ms)), i - int(2 * ms)     # 1.8.206: am Blockanfang leer (numpy-Warnung) bzw.
        if is1200[i] and hi > lo and np.mean(is1900[lo:hi]) > 0.85 \
                and np.mean(is1200[i:i + int(20 * ms)]) > 0.8:   # negativ (fast der ganze Block) – dann kein Startbit
            # genauen Anfang des Startbits suchen
            j = i
            while j > 0 and is1200[j - 1]:
                j -= 1
            bits = []
            for b in range(8):
                c = j + (30 + 30 * b) * ms
                bits.append(1 if _mean(sm, c + 5 * ms, c + 25 * ms) < 1200 else 0)
            stop = _mean(sm, j + 270 * ms + 5 * ms, j + 270 * ms + 25 * ms)
            vis = sum(bit << b for b, bit in enumerate(bits[:7]))
            parity_ok = (sum(bits[:7]) % 2) == bits[7]
            if parity_ok and abs(stop - 1200) < 120 and vis in MODES:
                return vis, int(round(j + 300 * ms))
            i = j + int(30 * ms)
        i += step
    return None


def find_nvis(f, rate, start=0, chunk_s=60.0, shift=0.0):
    """Kopf der schmalen Modi (N-VIS) ab Abtastwert start suchen. Rückgabe (vis, bild_beginn, verstimmung) oder None.
    24 Zellen zu 22 ms: 1 = 1900 Hz, 0 = 2100 Hz; die ersten beiden Gruppen stehen fest (101101 010101), die vierte ist
    010101 XOR Code – so fällt Rauschen sicher heraus. Bitfolge je Gruppe in beiden Richtungen geprüft.
    shift (1.8.200): um so viel wurde f schon verschoben (f = Tonhöhe − shift, die Verstimmung der breiten Modi aus
    den 1200-Hz-Synchrontönen) – hier wieder zurückgerechnet: diese Schätzung gilt für die schmalen Modi nicht
    (sie haben keinen 1200-Hz-Ton, auf einer Aufnahme nur mit ihnen kommt sie aus dem Rauschen und lag bis über
    100 Hz daneben); die Verstimmung misst N-VIS selbst. Die zurückgegebene Verstimmung gilt für die Tonhöhe ohne shift."""
    ms = rate / 1000.0
    n = len(f)
    C, cell = int(chunk_s * rate), 22.0 * ms
    fixed = [1, 0, 1, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    c0 = int(start)
    while c0 < n - int(30 * cell):
        a, b = c0, min(n, c0 + C + int(26 * cell))
        blk = f[a:b] + shift if shift else f[a:b]
        r = _find_nvis_block(blk, rate, cell, fixed, min(C, n - c0))
        if r:
            vis, t_end, off = r
            t0 = _first_sync(f, rate, a + t_end, 1900.0 + off - shift)
            return vis, t0, off
        c0 += C
    return None


def _find_nvis_block(f, rate, cell, fixed, length):
    ms = rate / 1000.0
    w = int(cell * 0.6)                                    # Mitte jeder Zelle (Flanken auslassen)
    cs = np.concatenate([[0.0], np.cumsum(np.clip(np.asarray(f, dtype=np.float64), 1000, 2600))])
    step = max(1, int(1 * ms))
    starts = np.arange(0, max(0, min(length, len(f) - int(24 * cell))), step)
    if not len(starts):
        return None
    def cellmean(k):
        a = (starts + k * cell + (cell - w) / 2).astype(int)
        return (cs[a + w] - cs[a]) / w
    means = [cellmean(k) for k in range(24)]
    bit = [np.where(np.abs(m - 1900) < 90, 1, np.where(np.abs(m - 2100) < 90, 0, -1)) for m in means]
    ok = np.ones(len(starts), bool)
    for k, v in enumerate(fixed):
        ok &= bit[k] == v
    for i in np.flatnonzero(ok):
        g2 = [int(bit[12 + j][i]) for j in range(6)]
        g3 = [int(bit[18 + j][i]) for j in range(6)]
        if -1 in g2 or -1 in g3:
            continue
        if [x ^ y for x, y in zip(g2, g3)] != [0, 1, 0, 1, 0, 1]:
            continue
        for order in (g2, g2[::-1]):
            code = int("".join(map(str, order)), 2)
            if code in NVIS:
                ones = [means[k][i] for k in range(24) if bit[k][i] == 1]
                zeros = [means[k][i] for k in range(24) if bit[k][i] == 0]
                off = float(np.median(ones) - 1900 + np.median(zeros) - 2100) / 2 if ones and zeros else 0.0
                return 0x100 | code, int(starts[i] + 24 * cell), off
    return None


def _first_sync(f, rate, t, fsync, max_ms=400.0):
    """Erster Zeilen-Synchronimpuls (≥ 6 ms Synchronton, danach Bildsignal) nach dem Kopf; sonst t."""
    ms = rate / 1000.0
    a, b = int(t), int(min(len(f), t + max_ms * ms))
    if b - a < int(20 * ms):
        return t
    k = max(1, int(1 * ms))
    sm = np.convolve(np.asarray(f[a:b], dtype=np.float32), (np.ones(k) / k).astype(np.float32), mode="same")
    on = np.abs(sm - fsync) < 60
    i, n = 0, len(on)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            if 6 * ms <= j - i <= 12 * ms and j < n and sm[min(n - 1, j + int(2 * ms))] > fsync + 90:
                return a + i
            i = j
        i += 1
    return t


def decode_image(f, rate, mode, t0):
    """Bild ab Abtastwert t0 dekodieren. Rückgabe (RGB-Array, Anteil gefundener Syncs)."""
    ms = rate / 1000.0
    F_SYNC, F_BLACK, F_WHITE = mode.get("f_sync", 1200.0), mode.get("f_black", 1500.0), mode.get("f_white", 2300.0)
    tol = mode.get("sync_tol", 150.0)
    segs = mode["segs"]
    T = sum(d for _, d in segs) * ms                       # Zeilendauer in Abtastwerten
    sync_off = 0.0
    for name, d in segs:
        if name == "sync":
            break
        sync_off += d
    sync_len = dict(segs)["sync"] * ms
    nlines = mode["height"] // mode.get("lines_per", 1)

    # Sync-Impulse suchen: Mitte eines 1200-Hz-Abschnitts nahe der erwarteten Lage
    k = max(1, int(sync_len * 0.6))
    # nur den Zeitraum dieses Bildes betrachten (früher die ganze Aufnahme: bei 11 min ~450 MB)
    lo = max(0, int(t0 - T))
    hi = min(len(f), int(t0 + (nlines + 2) * T))
    # 1.8.199: Anteil Synchronton je Zeile nur im Suchfenster rechnen (vorher über das ganze Bild: bei PD290 gut
    # 30 MB, und das Live-SSTV dekodiert ein wachsendes Bild alle 15 s neu) – Werte wie mit der Faltung über alles
    kern = (np.ones(k) / k).astype(np.float32)
    kc = (k - 1) // 2

    def ind(a, b):
        """Anteil Synchronton (gleitend über k Werte) für die Abtastwerte a..b-1 (Bereichskoordinaten)."""
        x0, x1 = a - (k - 1 - kc), b + kc
        x = (np.abs(f[lo + max(0, x0):lo + min(hi - lo, x1)] - F_SYNC) < tol).astype(np.float32)
        x = np.concatenate([np.zeros(max(0, -x0), np.float32), x, np.zeros(max(0, x1 - (hi - lo)), np.float32)])
        return np.convolve(x, kern, mode="valid")
    found = []
    win = int(min(T * 0.05, 15 * ms))
    drift = lambda L: 0.0                                  # laufende Schätzung der Abweichung
    for L in range(nlines):
        exp = t0 + L * T + sync_off * ms + sync_len / 2 + drift(L)
        a, b = int(exp - win), int(exp + win)
        if b >= hi:
            break
        if a < lo:
            continue
        seg = ind(a - lo, b - lo)
        mx = seg.max()
        if mx > 0.6:
            top = np.flatnonzero(seg >= mx - 0.02)              # Mitte des Plateaus, nicht sein Anfang
            found.append((L, a + float(np.mean(top)) - exp + drift(L)))
            # Abweichung nachführen (Taktfehler wächst linear mit der Zeilenzahl)
            if len(found) >= 6:
                Ls = np.array([x[0] for x in found[-30:]], float)
                ds = np.array([x[1] for x in found[-30:]], float)
                c1, c0 = np.polyfit(Ls, ds, 1)
                drift = (lambda c0, c1: (lambda L: c0 + c1 * L))(c0, c1)
    frac = len(found) / max(1, nlines)
    # Ausgleichsgerade über die gefundenen Syncs (robust: zweimal mit Ausreißerfilter)
    a0, slope = 0.0, 0.0
    if len(found) >= 8:
        L = np.array([x[0] for x in found], float)
        d = np.array([x[1] for x in found], float)
        for _ in range(2):
            A = np.vstack([np.ones_like(L), L]).T
            coef, *_ = np.linalg.lstsq(A, d, rcond=None)
            res = d - A @ coef
            keep = np.abs(res) < max(2 * ms, 3 * np.median(np.abs(res)) + 1)
            L, d = L[keep], d[keep]
            if len(L) < 8:
                break
        a0, slope = coef

    W = mode["width"]
    chans = {}

    # nur der Zeitraum des Bildes (lo..hi); kumulierte Summe je Abschnitt einer Zeile statt über das ganze Bild
    # (1.8.199: vorher zwei float64-Felder über alles – bei PD290 gut 110 MB)
    nf = hi - lo

    def sample(start, dur):
        # Mittelwert je Pixel über kumulierte Summe (schnell); 10 % Rand je Seite auslassen
        edges = (start - lo) + np.linspace(0, dur, W + 1)
        w = edges[1:] - edges[:-1]
        a = np.clip(np.round(edges[:-1] + 0.1 * w).astype(int), 0, nf)
        b = np.clip(np.round(edges[1:] - 0.1 * w).astype(int), 0, nf)
        b = np.maximum(b, a + 1)
        b = np.minimum(b, nf)
        base, end = int(a.min()), int(b.max())
        cs = np.concatenate([[0.0], np.cumsum(np.clip(np.asarray(f[lo + base:lo + end], dtype=np.float64), 1000, 2600))])
        out = (cs[b - base] - cs[a - base]) / np.maximum(b - a, 1)
        return np.clip((out - F_BLACK) / (F_WHITE - F_BLACK) * 255.0, 0, 255)

    rows = {}
    for L in range(nlines):
        s = t0 + L * T + a0 + slope * L
        if s + T > len(f):
            break
        pos = s
        line = {}
        for name, d in segs:
            if name not in ("sync", "gap"):
                line[name] = sample(pos, d * ms)
            pos += d * ms
        rows[L] = line
    H = mode["height"]
    img = np.zeros((H, W, 3))
    if mode["color"] == "rgb":
        for L, ln in rows.items():
            img[L] = np.stack([ln["R"], ln["G"], ln["B"]], axis=1)
    elif mode["color"] == "pd":
        for L, ln in rows.items():
            for k_, yk in ((0, "Y0"), (1, "Y1")):
                img[2 * L + k_] = _ycc(ln[yk], ln["Cb"], ln["Cr"])
    elif mode["color"] == "robot72":
        for L, ln in rows.items():
            img[L] = _ycc(ln["Y"], ln["U"], ln["V"])
    elif mode["color"] == "robot36":
        for L in range(0, len(rows) - 1, 2):
            cr, cb = rows[L]["C"], rows[L + 1]["C"]          # gerade Zeile R-Y, ungerade B-Y
            img[L] = _ycc(rows[L]["Y"], cb, cr)
            img[L + 1] = _ycc(rows[L + 1]["Y"], cb, cr)
    n_rows = len(rows)
    if found:                                              # nach dem letzten Sync nur noch Rauschen
        last = found[-1][0] + 2
        if last < n_rows:
            img[last * mode.get("lines_per", 1):] = 0
            n_rows = last
    return np.clip(img, 0, 255).astype(np.uint8), frac, n_rows / max(1, nlines)


def _ycc(y, cb, cr):
    r = y + 1.402 * (cr - 128)
    g = y - 0.344136 * (cb - 128) - 0.714136 * (cr - 128)
    b = y + 1.772 * (cb - 128)
    return np.stack([r, g, b], axis=1)


def tone_offset(f):
    """Ablage der Töne gegen die Norm (Hz), aus den 1200-Hz-Synchronimpulsen geschätzt.
    Auf Kurzwelle ist eine SSB-Station oft um einige 10 Hz verstimmt; das verfälscht Farben
    und lässt Sync und VIS kippen. 0, wenn kein klarer Synchronton erkennbar ist."""
    x = f[(f > 1000) & (f < 1400)]
    if len(x) < 2000:
        return 0.0
    h, e = np.histogram(x, bins=80, range=(1000, 1400))
    hs = np.convolve(h, np.ones(3), mode="same")
    # nur echte Spitzen im Inneren: am oberen Rand läuft sonst der Schwarzpegel (1500 Hz) hinein
    cand = [k for k in range(3, 77) if hs[k] >= hs[k - 1] and hs[k] >= hs[k + 1] and hs[k] > 0]
    if not cand:
        return 0.0
    k = max(cand, key=lambda j: hs[j])
    peak = (e[k] + e[k + 1]) / 2
    sel = x[np.abs(x - peak) < 25]
    if len(sel) < 1000:
        return 0.0
    off = float(np.median(sel)) - F_SYNC
    return off if 10 <= abs(off) <= 180 else 0.0


def line_ms(mode):
    return sum(d for _, d in mode["segs"])


VIS_S, NVIS_S = 0.91, 0.53   # so lang ist der Kopf vor dem Bildanfang (VIS bzw. N-VIS): dort endet ein Bild davor


def decode_headless(f, rate, min_lines=40):
    """Bild ohne VIS-Kopf (Aufnahme hat mitten im Bild begonnen): Modus über den Abstand der
    Synchronimpulse bestimmen, ab dem ersten Impuls dekodieren. Rückgabe dict oder None."""
    ms = rate / 1000.0
    k = max(1, int(4 * ms))
    # Synchronimpulse blockweise suchen (ganze 20-min-Aufnahme auf einmal: über 200 MB)
    n = len(f)
    ind = np.zeros(n, dtype=bool)
    C = int(60 * rate)
    kern = (np.ones(k) / k).astype(np.float32)
    for s0 in range(0, n, C):
        a, b = max(0, s0 - k), min(n, s0 + C + k)
        m = np.convolve((np.abs(f[a:b] - F_SYNC) < 120).astype(np.float32), kern, mode="same") > 0.7
        ind[s0:min(n, s0 + C)] = m[s0 - a:s0 - a + min(C, n - s0)]
    edges = np.flatnonzero(ind[1:] & ~ind[:-1])
    del ind
    if len(edges) < min_lines:
        return None
    best = None
    for mode in MODES.values():
        if mode.get("narrow"):                                 # Synchronton 1900 Hz – hier wird nach 1200 Hz gesucht
            continue
        T = line_ms(mode) * ms
        sync_len = dict(mode["segs"])["sync"]
        # nur Impulse passender Länge (Robot/Martin ~5–9 ms, PD 20 ms)
        d = np.diff(edges)
        k_ = np.round(d / T)
        ok = (k_ >= 1) & (k_ <= 3) & (np.abs(d - k_ * T) < 0.004 * T + 1.5 * ms)
        n_ok = int(ok.sum())
        if n_ok >= min_lines and (best is None or n_ok > best[0]):
            first = int(edges[np.flatnonzero(ok)[0]])
            best = (n_ok, mode, first, sync_len)
    if not best:
        return None
    n_ok, mode, first, _ = best
    sync_off = 0.0
    for name, d in mode["segs"]:
        if name == "sync":
            break
        sync_off += d
    t0 = first - sync_off * ms
    if t0 < 0:
        t0 += line_ms(mode) * ms
    img, sync, complete = decode_image(f, rate, mode, t0)
    if sync < 0.5 * complete or complete < 0.15:
        return None
    return dict(mode=mode["name"], image=img, sync=round(sync, 2), complete=round(complete, 2),
                start_s=round(t0 / rate, 1), headless=True)


def decode_all(audio, rate, min_lines=0.3, auto_offset=False, headless=False):
    """Alle SSTV-Bilder einer Aufnahme. Rückgabe Liste dict(mode, image, sync, complete, start_s).
    auto_offset: Verstimmung (Kurzwelle) aus dem Synchronton ausgleichen.
    headless: zusätzlich ein Bild ohne VIS-Kopf suchen (Aufnahme begann mitten im Bild).
    audio darf eine Liste mit genau einem Array sein: dann wird es daraus entnommen und nach der
    Tonfrequenzbestimmung freigegeben (bei 20-min-Überflügen ~110 MB weniger – wichtig am Pi mit 1 GB)."""
    owned = isinstance(audio, list)                       # nur dann darf der Ton überschrieben werden
    if owned:
        audio = audio.pop()
    audio = np.asarray(audio, dtype=np.float32)
    if rate > 24000:                                       # Speicher (Pi: 1 GB) – 24 kHz reichen
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(24000, int(rate))
        audio = resample_poly(audio, 24000 // g, int(rate) // g).astype(np.float32)
        rate = 24000
    f = tone_frequency(audio, rate, inplace=owned)
    keep = None if owned else audio                        # für die schmalen Modi: engerer Filter, weniger Rauschen
    del audio
    off = tone_offset(f) if auto_offset else 0.0
    if off:
        f -= off
    def header(pos):
        """Nächster Kopf ab pos: (Modus, Bildanfang, Verstimmung aus dem N-VIS) oder None."""
        v = find_vis(f, rate, pos)
        nv = find_nvis(f, rate, pos, shift=off)            # schmale MMSSTV-Modi (1.8.93), ohne die Schätzung oben (1.8.200)
        if nv and (not v or nv[1] < v[1]):
            vis, t0, noff = nv
            mode = dict(MODES[vis])
            adj = noff if keep is not None else noff - off   # eigener enger Filter rechnet ohne, f hier mit Verschiebung
            for k in ("f_sync", "f_black", "f_white"):    # Verstimmung aus den Kopftönen ausgleichen
                mode[k] += adj
            return mode, t0, noff
        return (MODES[v[0]], v[1], 0.0) if v else None

    out = []
    hdr = header(0)
    while hdr:
        mode, t0, noff = hdr
        T = sum(d for _, d in mode["segs"]) * rate / 1000.0
        # 1.8.203: den nächsten Kopf ab der zweiten Zeile suchen, nicht erst hinter dem Bildende – brach die
        # Gegenstation ab und sendete sofort ein neues Bild (oder folgte es ohne Pause), ging es verloren, und das
        # alte hängte sich dessen Zeilen als Müll an. Liegt er im Bild, endet das Bild vor ihm.
        nxt = header(int(t0 + T))
        end = len(f)
        if nxt:
            end = max(int(t0), int(nxt[1] - (NVIS_S if nxt[0].get("narrow") else VIS_S) * rate))
        if mode.get("narrow") and keep is not None:
            # Bildsignal nur 2044–2300 Hz: mit engem Filter (1800–2400 Hz) neu bestimmen – das Rauschen im breiten
            # Filter verfälscht sonst die Helligkeit dreimal so stark wie bei den üblichen Modi
            lo = max(0, int(t0 - rate))
            hi = min(len(keep), end, int(t0 + (line_ms(mode) * mode["height"] / mode.get("lines_per", 1) + 1000) * rate / 1000))
            fn = tone_frequency(keep[lo:hi], rate, band=(1800 + noff, 2400 + noff))
            img, sync, complete = decode_image(fn, rate, mode, t0 - lo)
            del fn
        else:
            img, sync, complete = decode_image(f[:end], rate, mode, t0)
        if complete >= min_lines:
            out.append(dict(mode=mode["name"], image=img, sync=round(sync, 2),
                            complete=round(complete, 2), start_s=round(t0 / rate, 1)))
            if mode.get("narrow"):                         # schmal: die Verstimmung aus dem N-VIS (1.8.200)
                out[-1]["offset_hz"] = round(noff)
        hdr = nxt
    if headless:
        first_vis = min((int(o["start_s"] * rate) for o in out), default=len(f))
        if first_vis > 20 * rate:                           # vor dem ersten Kopf war noch ein Bildrest
            h = decode_headless(f[:first_vis], rate)
            if h and h["complete"] >= 0.15:
                out.insert(0, h)
    for o in out:
        o.setdefault("offset_hz", round(off))
    return out


def save_png(img, path):
    """Als PNG speichern. Martin 2 und Scottie 2 senden nur 160 Bildpunkte je Zeile bei 256 Zeilen – auf 320 Breite
    gebracht, damit das Bild nicht schmal und hoch dasteht (1.8.230)."""
    from PIL import Image
    im = Image.fromarray(img)
    if im.width <= 160 and im.height >= 200:
        im = im.resize((im.width * 2, im.height), Image.BICUBIC)
    im.save(str(path))


def preview_main(wav, png):
    """Vorschau während des Überflugs (1.8.185, pass_live): das jüngste Bild aus dem Ton dekodieren, als PNG
    speichern, eine JSON-Zeile (mode, complete) ausgeben – oder nichts, wenn kein Bild drin ist."""
    import json
    import wave as _w
    with _w.open(wav, "rb") as w:
        r = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    imgs = decode_all(a, r, min_lines=0.05, auto_offset=True)
    if not imgs:
        return
    im = imgs[-1]
    tmp = png + ".tmp.png"
    save_png(im["image"], tmp)
    os.replace(tmp, png)
    print(json.dumps({"mode": im.get("mode"), "complete": round(float(im.get("complete") or 0), 3)}))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--preview":
        preview_main(sys.argv[2], sys.argv[3])
        sys.exit(0)
    import soundfile as sf
    a, r = sf.read(sys.argv[1])
    if a.ndim > 1:
        a = a[:, 0]
    pre = sys.argv[2] if len(sys.argv) > 2 else Path(sys.argv[1]).with_suffix("").as_posix()
    res = decode_all(a, r)
    for k, d in enumerate(res):
        p = f"{pre}_sstv{k + 1}.png"
        save_png(d["image"], p)
        print(f"{d['mode']}: {p}  (ab {d['start_s']} s, {d['complete']*100:.0f} % der Zeilen, Sync {d['sync']*100:.0f} %)")
    if not res:
        print("kein SSTV-Bild gefunden")
