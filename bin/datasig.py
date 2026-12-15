#!/usr/bin/env python3
"""Datensignale im Live-Ton erkennen (1.8.209).

Auf 21,340 MHz lag ein gut 1 kHz breites Mehrträger-Datensignal – für das Ohr Rauschen, für die SSTV-Erkennung
nichts. Hesperos kann solche Betriebsarten (VARA, FreeDATA, digitales SSTV …) nicht dekodieren, soll sie aber
erkennen und benennen. Ausgewertet wird der SSB-Ton (USB/LSB) in Stücken von 5 s:

  1. mittleres Spektrum (2048er-FFT, ~12 Hz), über 50 Hz geglättet; Rauschboden = unteres 8-%-Quantil im flachen
     Teil des Durchlasses (300–2850 Hz) – darum werden Signale bis etwa 2,3 kHz Breite erkannt, breitere füllen den
     Durchlass und lassen keinen Boden übrig;
  2. ein Block: zusammenhängend mindestens 300 Hz breit, mindestens 6 dB über dem Boden;
  3. Datensignal statt Sprache, Bild oder Rauschen: oben flach (das Dach – höchstens 3 dB unter dem Plateau – deckt
     mindestens 60 % der Breite, darin höchstens 2,5 dB Streuung), steile Flanken (vom Dach bis 10 dB darunter
     höchstens 350 Hz, außer am Rand des Durchlasses), fast ohne Pausen (in mindestens 70 % der 85-ms-Stücke 3 dB
     über dem Rauschen) und ohne Silbenrhythmus (Schwankung der Stücke klein);
  4. Art: hat in 21-ms-Stücken meist ein Ton den Großteil der Energie, sendet es einen Ton zur Zeit (FSK/MFSK),
     sonst mehrere Träger zugleich; bei mehreren Trägern der Abstand, wenn er sich im Spektrum (2 Hz) zeigt – aus
     5 s noch unsicher, darum summiert Live die Spektren, solange das Signal da ist (fine_spectrum + raster);
  5. ein Ton zur Zeit ganz zwischen 1,35 und 2,45 kHz ist ein analoges Bild (SSTV, Wetterfax) – kein Datensignal.

analyze(x, rate) → dict oder None. Frequenzen im Ton (Hz über bzw. bei LSB unter der Anzeige).
"""
import numpy as np

N, HOP = 2048, 1024
PASS = (300.0, 2850.0)          # flacher Teil des SSB-Durchlasses im Live-Ton (Bandpass 250–3400, Weaver 50–2950)
SEARCH = (200.0, 2950.0)
MIN_W, MIN_DB, EDGE_DB = 300.0, 6.0, 3.0
PICTURE = (1350.0, 2450.0)      # Bildinhalt von analogem SSTV (schwarz 1500 … weiß 2300, schmal 2044 … 2300) und Fax
MAX_FLAT, MAX_EDGE_HZ, MIN_COVER, MAX_CV = 2.5, 350.0, 0.70, 1.1


def _runs(mask):
    """Zusammenhängende True-Bereiche als (Anfang, Ende) – Ende ausschließlich."""
    d = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def fine_spectrum(x, rate):
    """Mittleres Spektrum mit 2 Hz Auflösung (für den Trägerabstand) – mehrere Stücke lassen sich aufsummieren."""
    n = int(rate / 2)
    if len(x) < 2 * n:
        return None
    w = np.hanning(n)
    return np.mean([np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2 for i in range(0, len(x) - n + 1, n // 2)], axis=0)


def raster(P, rate, lo, hi):
    """Trägerabstand eines Mehrträgersignals aus dem 2-Hz-Spektrum P: Wiederholung im Spektrum (20–200 Hz)."""
    if P is None:
        return None
    n = int(rate / 2)
    fr = np.fft.rfftfreq(n, 1 / rate)
    m = (fr >= lo + 40) & (fr <= hi - 40)
    if m.sum() < 60:
        return None
    s = 10 * np.log10(P[m] + 1e-20)
    s = s - np.convolve(s, np.ones(25) / 25, "same")         # langsamen Verlauf abziehen
    s = s[12:-12]
    if len(s) < 60:
        return None
    df = fr[1] - fr[0]
    ac = np.correlate(s, s, "full")[len(s) - 1:]
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]
    # Kamm über die Vielfachen (Abstand, doppelter, dreifacher): der echte Abstand wiederholt sich, Nebenlinien
    # (z. B. vom Rahmentakt, 75 ± 9 Hz) nicht – aus einem einzelnen Gipfel wurde sonst oft 84 statt 75 Hz
    lag = np.arange(len(ac)) * df
    at = lambda f: float(np.interp(f, lag, ac))
    cands = np.arange(20.0, 200.0, 0.5)
    score = [np.mean([at(h * c) for h in (1, 2, 3) if h * c <= lag[-1]]) for c in cands]
    c = float(cands[int(np.argmax(score))])
    if at(c) < 0.3 or max(score) < 0.25:
        return None
    return round(c, 1)


def analyze(x, rate=24000):
    x = np.asarray(x, dtype=np.float32)
    if len(x) < rate * 3 or not np.any(x):
        return None
    nfr = (len(x) - N) // HOP + 1
    idx = np.arange(N)[None, :] + HOP * np.arange(nfr)[:, None]
    S = np.abs(np.fft.rfft(x[idx] * np.hanning(N).astype(np.float32), axis=1)) ** 2
    fr = np.fft.rfftfreq(N, 1 / rate)
    df = fr[1]
    P = S.mean(axis=0)
    k = max(1, int(round(50 / df)))
    Pd = 10 * np.log10(np.convolve(P, np.ones(k) / k, "same") + 1e-20)
    pas = (fr >= PASS[0]) & (fr <= PASS[1])
    floor = float(np.percentile(Pd[pas], 8))
    srch = (fr >= SEARCH[0]) & (fr <= SEARCH[1])
    above = srch & (Pd >= floor + MIN_DB)
    gap = int(round(60 / df))                                # Lücken unter 60 Hz überbrücken
    runs = []
    for a, b in _runs(above):
        if runs and a - runs[-1][1] <= gap:
            runs[-1] = (runs[-1][0], b)
        else:
            runs.append((a, b))
    runs = [(a, b) for a, b in runs if (b - a) * df >= MIN_W]
    if not runs:
        return None
    a, b = max(runs, key=lambda r: float(np.mean(Pd[r[0]:r[1]])) * (r[1] - r[0]))
    plateau = float(np.percentile(Pd[a:b], 80))
    if plateau - floor < MIN_DB:
        return None
    # Dach: vom ersten bis zum letzten Punkt höchstens 3 dB unter dem Plateau; Ränder: nach außen bis 10 dB unter dem
    # Plateau, höchstens bis 3 dB über dem Boden (bei starken Signalen zählen die Ausläufer nicht zur Breite)
    top = np.flatnonzero(Pd[a:b] >= plateau - 3.0) + a
    t_lo, t_hi = int(top[0]), int(top[-1])
    lim = max(floor + EDGE_DB, plateau - 10.0)
    lo_i, hi_i = t_lo, t_hi
    while lo_i > 0 and srch[lo_i - 1] and Pd[lo_i - 1] >= lim:
        lo_i -= 1
    while hi_i < len(Pd) - 1 and srch[hi_i + 1] and Pd[hi_i + 1] >= lim:
        hi_i += 1
    lo, hi = float(fr[lo_i]), float(fr[hi_i])
    width = hi - lo
    if width < MIN_W:
        return None
    # oben flach (Sprache fällt ab): das Dach deckt den größten Teil des Signals, darin wenig Streuung
    flat = float(np.std(Pd[t_lo:t_hi + 1]))
    if (t_hi - t_lo) * df < 0.6 * width or flat > MAX_FLAT:
        return None
    # steile Flanken: vom Dach bis zum Rand höchstens 350 Hz – am Rand des Durchlasses macht die Flanke das Filter
    if (lo_i > 0 and srch[lo_i - 1] and (t_lo - lo_i) * df > MAX_EDGE_HZ) or \
            (hi_i < len(Pd) - 1 and srch[hi_i + 1] and (hi_i - t_hi) * df > MAX_EDGE_HZ):
        return None
    # fast ohne Pausen, ohne Silbenrhythmus
    band = (fr >= lo) & (fr <= hi)
    nb = int(band.sum())
    Pb = S[:, band].sum(axis=1)
    noise = 10 ** (floor / 10) * nb * 0.9                    # Rauschen im Block (Boden je Bin, leicht vorsichtig)
    cover = float(np.mean(10 * np.log10(Pb / noise + 1e-20) >= 3.0))
    cv = float(np.std(Pb) / (np.mean(Pb) + 1e-20))
    if cover < MIN_COVER or cv > MAX_CV:
        return None
    # ein Ton zur Zeit? In 21-ms-Stücken (kürzer als ein MFSK-Schritt) hat dann ein Ton den Großteil der Energie
    n2 = 512
    nf2 = (len(x) - n2) // n2 + 1
    S2 = np.abs(np.fft.rfft(x[:nf2 * n2].reshape(nf2, n2) * np.hanning(n2).astype(np.float32), axis=1)) ** 2
    f2 = np.fft.rfftfreq(n2, 1 / rate)
    b2 = (f2 >= lo) & (f2 <= hi)
    dom = float(np.median(S2[:, b2].max(axis=1) / (S2[:, b2].sum(axis=1) + 1e-20)))
    kind = "fsk" if dom > 0.3 else "multi"
    if kind == "fsk" and lo >= PICTURE[0] and hi <= PICTURE[1]:
        return None                    # ein Ton zur Zeit zwischen 1,35 und 2,45 kHz: analoges Bild (SSTV, Fax), kein Datensignal
    return {"lo_hz": round(lo), "hi_hz": round(hi), "width_hz": round(width), "snr_db": round(plateau - floor, 1),
            "kind": kind, "raster_hz": raster(fine_spectrum(x, rate), rate, lo, hi) if kind == "multi" else None,
            "flat_db": round(flat, 1), "cover": round(cover, 2), "cv": round(cv, 2), "dom": round(dom, 2)}


def rf_range(res, dial_hz, mode):
    """Ton (Hz) → Frequenz: bei USB über, bei LSB unter der Anzeige. Rückgabe (unten, oben, Mitte) in Hz."""
    s = -1 if str(mode).lower() == "lsb" else 1
    a, b = dial_hz + s * res["lo_hz"], dial_hz + s * res["hi_hz"]
    lo, hi = min(a, b), max(a, b)
    return int(lo), int(hi), int((lo + hi) / 2)
