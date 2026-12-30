"""CW-Kennung einer Bake erkennen (1.8.299): Steckt das Morsemuster des erwarteten Rufzeichens in der Messung?

Es wird nicht blind mitgelesen: Welche Bake auf der Frequenz sitzt, steht im Bakenpool. Gesucht wird ihr Rufzeichen als
Tastmuster in unbekanntem Tempo (6 bis 30 WpM) an jeder Stelle der Aufnahme, auf den stärksten Tönen im Suchfenster.
Verglichen wird der Pegelverlauf (logarithmisch über dem Rauschen – Schwund stört das Muster so kaum) mit dem
Muster: 1 = gleich, Rauschen, Träger und Störungen bleiben weit darunter. Gegenprobe: Alle Rufzeichen, die sich in einem
Zeichen unterscheiden, müssen schlechter passen. Umgekehrte Tastung (Ruheton einer F1A-Bake) zählt auch."""
import math

from ncdxf import MORSE, keying

FS = 200                      # Raster des Pegelverlaufs
WPM = (6.0, 30.0)
FRAMES = (0.036, 0.055, 0.085)   # Auswertefenster (s) – das größte, das nicht länger als ein Punkt ist
FOUND, MARGIN = 0.72, 0.004
LONGER = 0.01                 # so viel besser als jedes längere Rufzeichen, das genauso anfängt
TONES = 4                     # so viele Töne im Suchfenster ansehen
CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def dot_s(wpm):
    return 1.2 / wpm


def _frame(dot):
    return max([f for f in FRAMES if f <= dot * 1.02] or FRAMES[:1])


def template(call, dot, frame, fs=FS):
    """Erwarteter Pegelverlauf eines Rufzeichens samt je drei Punkten Pause davor und danach, Mittel 0, Länge 1."""
    import numpy as np
    on, t = keying(call, dot)
    lead, k = 3 * dot, 5                                          # fein rechnen (k-fach), dann aufs Raster
    n = int(round((t + 2 * lead) * fs))
    e = np.zeros(n * k)
    for a, b in on:
        e[int(round((a + lead) * fs * k)):int(round((b + lead) * fs * k))] = 1.0
    w = np.hanning(max(3, int(round(frame * fs * k)) + 2))
    s = np.convolve(e, w / w.sum(), "same")[k // 2::k]
    s = s - s.mean()
    return s / np.linalg.norm(s)


def _corr(y, tz):
    """Ähnlichkeit (−1 … 1) des Musters mit y an jeder Stelle. Schwankt y dort kaum, zählt mindestens die des Rauschens."""
    import numpy as np
    L = len(tz)
    if len(y) < L:
        return np.zeros(0)
    m = 1 << (len(y) + L - 1).bit_length()
    num = np.fft.irfft(np.fft.rfft(y, m) * np.conj(np.fft.rfft(tz, m)), m)[:len(y) - L + 1]
    c1, c2 = np.concatenate([[0.0], np.cumsum(y)]), np.concatenate([[0.0], np.cumsum(y * y)])
    s1, s2 = c1[L:] - c1[:-L], c2[L:] - c2[:-L]
    return num / np.sqrt(np.maximum(s2 - s1 ** 2 / L, 0.12 * L))


def _even(y, dot):
    """Pegel ausgleichen: Zeichen gleich laut, auch wenn die Bake dazwischen schwankt – sonst passt bei Schwund ein
    falsches Zeichen besser. Rauschen und voller Pegel aus der Umgebung (rund zwei Zeichen), dazwischen auf 0 … 1."""
    import numpy as np
    n = max(9, int(24 * dot * FS))
    step = max(1, n // 12)
    p = np.pad(y, n // 2, mode="reflect") if len(y) > n // 2 + 1 else np.pad(y, n // 2, mode="edge")
    w = np.lib.stride_tricks.sliding_window_view(p, n)[::step]
    at = np.arange(len(w)) * step
    hi = np.interp(np.arange(len(y)), at, np.percentile(w, 85, axis=1))
    lo = np.minimum(np.interp(np.arange(len(y)), at, np.percentile(w, 15, axis=1)), 0.7)
    return np.clip((y - lo) / np.maximum(hi - lo, 0.8), 0, 1)


def tones(x, fs, center, win, n=TONES):
    """Die stärksten Töne im Suchfenster (Hz), mindestens 40 Hz auseinander."""
    import numpy as np
    N = 1024
    fr = np.lib.stride_tricks.sliding_window_view(x, N)[::N] * np.hanning(N)
    P = np.abs(np.fft.fft(fr, axis=1)) ** 2
    f = np.fft.fftfreq(N, 1 / fs)
    sel = np.nonzero(np.abs(f - center) <= win)[0]
    p = np.percentile(P[:, sel], 90, axis=0)
    p, base, out = p.copy(), float(np.median(p)), []
    for _ in range(n):
        i = int(np.argmax(p))
        if p[i] < base * 2:
            break
        out.append(float(f[sel[i]]))
        p[np.abs(f[sel] - f[sel[i]]) < 40] = 0
    return out


def _fir(frame, fs):
    import numpy as np
    w = np.hanning(int(round(frame * fs)) + 2)[1:-1]
    return w / w.sum()


def _levels(x, fs, f0, win, center):
    """Pegelverlauf des Tons f0 je Auswertefenster, logarithmisch über dem Rauschen daneben: {Fenster: y}."""
    import numpy as np
    n = np.arange(len(x))
    lo = int(fs // 1000)                                          # erst auf 1 kHz, dann filtern: spart Rechenzeit
    m = len(x) // lo * lo
    base = lambda f: (x[:m] * np.exp(-2j * np.pi * f / fs * n[:m])).reshape(-1, lo).mean(axis=1)
    z = base(f0)
    # genaue Lage: Schwerpunkt der stärksten Linie
    S = np.abs(np.fft.fft(z[:len(z) // 500 * 500].reshape(-1, 500) * np.hanning(500), axis=1)) ** 2
    q, ff = S.mean(axis=0), np.fft.fftfreq(500, lo / fs)
    near = np.abs(ff) <= 8
    f0 = f0 + float(ff[near][np.argmax(q[near])])
    z = base(f0)
    side = [base(f0 + s * k) for k in (70, 110, 150) for s in (-1, 1) if abs(f0 + s * k - center) <= win + 60]
    r = fs / lo
    out = {}
    for fr in FRAMES:
        w = _fir(fr, r)
        pw = lambda a: np.abs(np.convolve(a, w, "same")[::int(round(r / FS))]) ** 2
        noise = float(np.median([np.median(pw(a)) for a in side])) / math.log(2)
        out[fr] = np.log1p(pw(z) / max(noise, 1e-30))
    return f0, out


def find(x, fs, call, center=0.0, win=300.0):
    """→ {found, score, wpm, tone (Hz ab center), t (s ab Beginn), rival, rival_score, inv (Ruheton)} oder None (zu kurz)."""
    import numpy as np
    x = np.asarray(x)
    d = max(1, int(fs // 8000))
    if d > 1:
        x, fs = x[:len(x) // d * d].reshape(-1, d).mean(axis=1), fs / d
    call = "".join(c for c in str(call).upper().split("/")[0] if c in MORSE)
    if len(x) < fs * 5 or len(call) < 3:
        return None
    speeds = WPM[0] * 1.015 ** np.arange(int(math.log(WPM[1] / WPM[0]) / math.log(1.015)) + 1)
    best = None
    for f in tones(x, fs, center, win):
        f0, Y = _levels(x, fs, f, win, center)
        for v in speeds:
            fr = _frame(dot_s(v))
            c = _corr(Y[fr], template(call, dot_s(v), fr))
            if not len(c):
                continue
            k = int(np.argmax(np.abs(c)))
            if best is None or abs(c[k]) > best[0]:
                best = (abs(float(c[k])), 1 if c[k] >= 0 else -1, float(v), k, fr, f0, Y[fr])
        if best and best[0] >= 0.9:
            break
    if best is None:
        return {"found": False, "score": 0.0, "wpm": None, "tone": None, "t": None, "rival": None, "rival_score": None, "inv": False}
    s, sg, v0, k0, fr, f0, y = best
    y = y * sg

    def fit(c_, vs, pad, y=y):
        b = (-1.0, None, None)
        for v in vs:
            tz = template(c_, dot_s(v), fr)
            a = max(0, k0 - pad)
            c = _corr(y[a:k0 + len(tz) + pad], tz)
            if len(c) and c.max() > b[0]:
                b = (float(c.max()), float(v), a + int(np.argmax(c)))
        return b
    s, v0, k0 = fit(call, v0 * (1 + np.arange(-6, 7) * 0.0025), 20)
    out = {"found": False, "score": round(s, 2), "wpm": round(v0, 1), "tone": round(f0 - center, 1), "t": round(k0 / FS, 1),
           "rival": None, "rival_score": None, "inv": sg < 0}
    if s < FOUND:
        return out
    # Gegenprobe am ausgeglichenen Pegel, nur um die Fundstelle herum
    ln = len(template(call, dot_s(v0), fr))
    a0 = max(0, k0 - int(40 * dot_s(v0) * FS))
    seg = y[a0:k0 + ln + int(40 * dot_s(v0) * FS)]
    if sg < 0:
        seg = seg - seg.min()
    k0, seg = k0 - a0, _even(seg, dot_s(v0))
    pad, vs = int(14 * dot_s(v0) * FS), v0 * (1 + np.array([-0.012, -0.006, 0, 0.006, 0.012]))
    own, riv = fit(call, vs, 20, seg)[0], (-1.0, None)
    swaps = [(call[:j] + ch + call[j + 1:], MARGIN) for j in range(len(call)) for ch in CHARS if ch != call[j]]
    # längeres Rufzeichen, das so anfängt (HB9F – HB9FX): das kürzere passt dort genauso gut
    for o, m in swaps + [(call + ch, LONGER) for ch in CHARS]:
        q = fit(o, vs, pad, seg)[0] + m
        if q > riv[0]:
            riv = (q, o)
    out.update(rival=riv[1], rival_score=round(riv[0], 2), even=round(own, 2), found=own > riv[0])
    return out
