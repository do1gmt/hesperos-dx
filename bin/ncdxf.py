#!/usr/bin/env python3
"""NCDXF-Baken am Morsemuster erkennen (1.8.277).

Bis 1.8.276 zählte jedes Signal, das im Suchfenster an- und ausging, als die Bake, die laut Uhr gerade dran war – auch
FT8, RTTY, fremdes CW, Rundfunk oder ein Netzteil. So „hörte“ die Runde Baken, die gar nicht senden, mit dem Stick
genauso wie mit dem Funkgerät. FT8 kann das nicht passieren: dort prüft jede Nachricht sich selbst.

Jetzt wird geprüft, ob wirklich diese Bake sendet. Der Zeitablauf ist auf die Millisekunde bekannt (ncdxf.org, Beacon
Controller): Beginn mit dem 10-s-Platz, Rufzeichen in Morse mit 54 ms je Punkt, Wortabstand (7 Punkte), dann vier
Striche zu 1 s mit 3 Punkten Abstand. Rufzeichen und erster Strich kommen mit 100 W, danach 10, 1 und 0,1 W. Gesucht wird
das Muster „Rufzeichen, Pause, erster Strich“ im Verlauf jeder Tonlage des Suchfensters, um einen Zeitversatz verschoben
(Laufzeit der Welle bis 0,14 s, Verzögerung von Soundkarte und rtl_sdr). Der Wert (0–1) ist die Ähnlichkeit zwischen
empfangenem und erwartetem Verlauf; er hängt nicht von der Lautstärke ab. Die Bake gilt als erkannt ab SCORE_MIN und wenn
ihr Rufzeichen besser passt als das jeder anderen Bake."""
import math

DOT_S = 0.054                       # ein Punkt
DASH_S = 1.0                        # die vier langen Striche
FRAME_S, HOP_S = 0.054, 0.009       # Fenster (ein Punkt, Hann) und Schritt der Zeitauflösung
LEAD_S = 0.6                        # so weit vor dem 10-s-Platz beginnt der Ausschnitt
DT_MIN, DT_MAX = -0.4, 1.0          # Zeitversatz, in dem gesucht wird (s, + = später)
SCORE_MIN = 0.55                    # ab hier erkannt; 4000 künstliche Fremdsignale kamen höchstens auf 0,51
                                    # (devtools/beacon_pattern_test.py)
NFFT = 1024                         # bei 8 kHz: 7,8 Hz je Bin

MORSE = {"A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
         "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
         "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
         "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
         "8": "---..", "9": "----.", "/": "-..-."}


def keying(text, dot=DOT_S):
    """Tastung eines Textes: [(Beginn, Ende)] in s ab dem ersten Zeichen, dazu die Gesamtlänge."""
    on, t = [], 0.0
    for w, word in enumerate(str(text).upper().split()):
        if w:
            t += 7 * dot
        for i, ch in enumerate(word):
            if i:
                t += 3 * dot
            for j, e in enumerate(MORSE[ch]):
                if j:
                    t += dot
                d = (3 if e == "-" else 1) * dot
                on.append((t, t + d))
                t += d
    return on, t


def schedule(call):
    """Sendeablauf einer Bake ab dem 10-s-Platz: [(Beginn, Ende, dB unter 100 W)]."""
    on, t = keying(call)
    out = [(a, b, 0) for a, b in on]
    t += 7 * DOT_S
    for db in (0, 10, 20, 30):
        out.append((t, t + DASH_S, db))
        t += DASH_S + 3 * DOT_S
    return out


_tmpl = {}


def _template(call, fs):
    """Erwarteter Verlauf (Rufzeichen, Pause, erster Strich) im Raster HOP_S, auf Mittel 0 und Länge 1 gebracht."""
    import numpy as np
    key = (call, int(fs))
    if key not in _tmpl:
        on = [(a, b) for a, b, db in schedule(call) if db == 0]
        w = np.hanning(int(round(FRAME_S * fs)))
        n = int((on[-1][1] + 0.1) * fs) + len(w)
        e = np.zeros(n)
        for a, b in on:
            e[int(round(a * fs)):int(round(b * fs))] = 1.0
        # so sieht ein Ton dieser Tastung nach der Zerlegung in Fenster aus (Fenstermitte = Zeitpunkt)
        s = np.convolve(e, w / w.sum(), "same")[::int(round(HOP_S * fs))]
        s = s - s.mean()
        _tmpl[key] = s / np.linalg.norm(s)
    return _tmpl[key]


def _tracks(x, fs, center, win):
    """Pegelverlauf je Tonlage im Suchfenster, logarithmisch über dem Rauschen: (Zeit × Ton), Tonlagen in Hz ab center.
    Der Logarithmus macht Schwund klein: Eine Bake, die während des Rufzeichens um 10 dB schwankt, behält ihr Muster."""
    import numpy as np
    n, hop = int(round(FRAME_S * fs)), int(round(HOP_S * fs))
    if len(x) < n * 20:
        return None, None
    fr = np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * np.hanning(n)
    if np.iscomplexobj(x):
        P = np.abs(np.fft.fft(fr, NFFT, axis=1)) ** 2
        f = np.fft.fftfreq(NFFT, 1 / fs)
    else:
        P = np.abs(np.fft.rfft(fr, NFFT, axis=1)) ** 2
        f = np.fft.rfftfreq(NFFT, 1 / fs)
    sel = np.nonzero(np.abs(f - center) <= win)[0]
    sel = sel[np.argsort(f[sel])]
    P = P[:, sel]
    noise = max(float(np.median(P)) / math.log(2), 1e-30)
    return np.log1p(P / noise), f[sel] - center


def _similar(Y, tz, k0, k1):
    """Ähnlichkeit (Korrelation −1 … 1) des Musters tz mit jeder Spalte von Y, Beginn bei Zeile k0 … k1. → (Versätze × Töne)."""
    import numpy as np
    L = len(tz)
    k1 = min(k1, len(Y) - L)
    if k1 < k0:
        return None
    seg = Y[k0:k1 + L]
    m = 1 << (len(seg) + L - 1).bit_length()
    num = np.fft.irfft(np.fft.rfft(seg, m, axis=0) * np.conj(np.fft.rfft(tz, m))[:, None], m, axis=0)[:k1 - k0 + 1]
    c1 = np.vstack([np.zeros(seg.shape[1]), np.cumsum(seg, axis=0)])
    c2 = np.vstack([np.zeros(seg.shape[1]), np.cumsum(seg ** 2, axis=0)])
    s1, s2 = c1[L:] - c1[:-L], c2[L:] - c2[:-L]
    var = np.maximum(s2 - s1 ** 2 / L, 1e-12)
    # Fast gleichmäßiges Rauschen nicht hochrechnen: die Schwankung muss mindestens der des Rauschens entsprechen
    return num / np.sqrt(var)


def detect(x, fs, call, rivals=(), center=0.0, win=300.0, t0=-LEAD_S):
    """Sendet in diesem Ausschnitt die Bake call? x = Ton (float) mit der Bake bei center Hz oder I/Q (Bake bei center,
    meist 0), beginnend t0 s nach dem 10-s-Platz. rivals = die Rufzeichen der anderen Baken (Gegenprobe).
    → {found, score, tone (Hz ab center), dt (s), rival (bestes anderes Rufzeichen), rival_score} oder None (zu kurz)."""
    import numpy as np
    x = np.asarray(x)
    Y, f = _tracks(x, fs, center, win)
    if Y is None:
        return None
    half = FRAME_S / 2                                              # Zeile k gehört zur Zeit t0 + k·HOP_S + half
    k0 = max(0, int(math.ceil((DT_MIN - t0 - half) / HOP_S)))
    k1 = int((DT_MAX - t0 - half) / HOP_S)
    r = _similar(Y, _template(call, fs), k0, k1)
    if r is None:
        return None
    i, j = np.unravel_index(int(np.argmax(r)), r.shape)
    score = float(r[i, j])
    rc, rs = None, -1.0
    if score >= SCORE_MIN:                                         # Gegenprobe nur, wenn es darauf ankommt (Pi schonen)
        near = Y[:, max(0, j - 2):j + 3]
        for c in rivals:
            if c == call:
                continue
            q = _similar(near, _template(c, fs), k0, k1)
            if q is not None and float(q.max()) > rs:
                rc, rs = c, float(q.max())
    return {"found": bool(score >= SCORE_MIN and score > rs), "score": round(score, 3), "tone": round(float(f[j]), 1),
            "dt": round(t0 + (k0 + int(i)) * HOP_S + half, 3), "rival": rc, "rival_score": round(rs, 3) if rc else None}


def synth(call, fs=8000, snr_db=15.0, tone=0.0, dt=0.0, t0=-LEAD_S, dur=10.2, seed=1, fade_hz=0.0, noise=True, iq=True):
    """Testsignal (für den Selbsttest): ein 10-s-Platz mit der Bake, snr_db über dem Rauschen in 24 Hz beim 100-W-Teil."""
    import numpy as np
    rng = np.random.default_rng(seed)
    n = int(dur * fs)
    t = t0 + np.arange(n) / fs
    e = np.zeros(n)
    for a, b, db in schedule(call) if call else ():
        e[(t >= a + dt) & (t < b + dt)] = 10 ** (-db / 20)
    w = np.hanning(int(0.010 * fs) | 1)                             # Tastflanken etwa 5 ms
    e = np.convolve(e, w / w.sum(), "same")
    if fade_hz:
        m = int(dur * fade_hz * 4) + 8
        c = np.abs(np.convolve(rng.normal(size=m) + 1j * rng.normal(size=m), np.hanning(5), "same"))
        e = e * np.interp(np.arange(n) / fs, np.linspace(0, dur, m), c / np.sqrt((c ** 2).mean()))
    s = e * math.sqrt(10 ** (snr_db / 10) * 24.0 / fs) * np.exp(1j * (2 * np.pi * tone * t + rng.uniform(0, 6.28)))
    if noise:
        s = s + (rng.normal(size=n) + 1j * rng.normal(size=n)) / math.sqrt(2)
    return s.astype(np.complex64) if iq else (s.real * math.sqrt(2)).astype(np.float32)
