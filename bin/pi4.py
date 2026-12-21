#!/usr/bin/env python3
"""PI4-Baken (1.8.254): Tonfolge aus dem Rufzeichen bauen und im Empfang suchen.

PI4 (PharusIgnis4, OZ2M, rudius.net/oz2m/ngnb/pi4.htm) ist die Digitalbetriebsart der „Next Generation Beacons“.
Jede Minute (UTC) sendet so eine Bake ab Sekunde 0 146 Symbole zu je 1/6 s (24⅓ s) in vier Tönen, dann ab Sekunde
25 die Kennung in CW (60 BpM) und danach bis 59,5 s Dauerträger. Die vier Töne liegen fest zum Träger: −117,1875,
+117,1875, +351,5625 und +585,9375 Hz (K = 40, Abstand 234,375 Hz).

Die Nachricht ist das Rufzeichen (acht Zeichen, rechts mit Leerzeichen aufgefüllt, 38 Zeichen „0–9 A–Z Leerzeichen /“,
Basis 38 → 42 Bit), gefaltet mit Rate 1/2 und Einflusslänge 32 (0xF2D05351, 0xE4613C47 → 146 Bit), durch Umkehren der
Bitadresse verschränkt und mit dem 146-Bit-Synchronwort zu Symbolen 0–3 gemischt (Symbol = Sync + 2 · Daten). Geprüft
an OZ7IGY aus der Spezifikation (Quellcodierung 2851949862724, alle 146 Symbole, die 37 gepackten Bytes).

Hesperos dekodiert PI4 nicht „blind“: Die Bakenliste sagt, welche Bake auf der Frequenz sitzt. Der Pi baut deren
Tonfolge und sucht sie im Empfang – über Zeitversatz (±2,5 s) und Frequenzablage (das Suchfenster der Bakenmessung).
Je Symbol zählt die Energie im erwarteten Ton gegen die drei anderen Töne desselben Symbols (Dauerträger und
CW-Nachbarn heben sich dabei auf). Das geht tiefer ins Rauschen als das Dekodieren (dort ist bei etwa −22 dB in
2,5 kHz Schluss), weil nichts erraten werden muss.

Statt des Rufzeichens kann eine Bake auch ihren Locator („ /JO55WM“, Leerzeichen und Schrägstrich vorweg) oder eine
Zustandsmeldung senden („/ GPSERR“ – in der Spezifikation steht „_“ für das Leerzeichen). Seit 1.8.257 sucht der Pi
neben dem Rufzeichen auch den Locator aus dem Bakenpool (zählt wie das Rufzeichen: die Bake ist erkannt) und die
sechs Alarm- und Zustandsmeldungen der Spezifikation (STATUS). Eine solche Meldung trägt kein Rufzeichen; sie gilt für
die Bake, deren Frequenz und Minute der Pi gerade hört, und zählt nicht als „erkannt“. Messwerte (/ PS13V8 …) und die
QMessage bräuchten echte Dekodierung – nicht gesucht.

Pi schonen: eine Minute I/Q bei 8 kHz, Kurzzeit-FFT über 29 s (etwa 700 Fenster à 4096 Punkte, in Stücken), Suche als
Matrixprodukt – auf einem PC 0,1–0,3 s je nach Suchfenster (der Pi braucht ein paar Mal so lange), nur für PI4-Baken,
einmal je Runde."""
import math

SYNC = (0, 0, 1, 0, 0, 1, 1, 1, 1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 1,
        0, 0, 1, 1, 0, 1, 1, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 1, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 1,
        1, 1, 1, 0, 1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 1,
        0, 1, 1, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 1, 1)
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ /"
POLY = (0xF2D05351, 0xE4613C47)
N_SYM = 146
SYM_S = 1 / 6                                     # 2000 Werte bei 12 kHz
TONES_HZ = (-117.1875, 117.1875, 351.5625, 585.9375)   # zum Träger, K = 40
PI4_END_S = N_SYM * SYM_S                         # 24,333 s
CW_START_S = 25.0
CARRIER_END_S = 59.5
DT_MAX = 2.5                                      # Suche im Zeitversatz ±
NFFT = 4096                                       # bei 8 kHz: 1,953125 Hz je Bin, die Töne liegen auf ganzen Bins (±60, 180, 300)
FOUND_T = 6.5                                     # gefunden ab diesem z-Wert (und ebenso weit über dem Rauschen des Suchgitters)
FOUND_PURE = 0.75                                 # … und wenn so viel der Energie der vier Töne im erwarteten Ton steckt
# Alarm- und Zustandsmeldungen (1.8.257, OZ2M: „/_UNLOCK“ … mit „_“ = Leerzeichen): Code → (deutsch, englisch)
STATUS = {"UNLOCK": ("etwas nicht eingerastet", "something unlocked"), "VCOULK": ("VCO nicht eingerastet", "VCO unlocked"),
          "GPSERR": ("GPS-Fehler", "GPS error"), "ERROR": ("Bake meldet Fehler", "beacon in error"),
          "PROTEC": ("Schutzmodus", "protected mode"), "INTRUD": ("Eindringen am Standort", "intrusion at the site")}


def message(call):
    """Rufzeichen → die acht Zeichen, die gesendet werden (Großbuchstaben, rechts aufgefüllt, Unbekanntes = Leerzeichen)."""
    s = "".join(c if c in CHARS else " " for c in str(call or "").upper())
    return (s + " " * 8)[:8]


def source(call):
    n = 0
    for c in message(call):
        n = n * 38 + CHARS.index(c)
    return n


def symbols(call):
    """Rufzeichen → 146 Symbole (0–3)."""
    n = source(call)
    reg, conv = 0, []
    for _ in range(73):                           # 42 Bit, dann 31 Nullen zum Leeren
        reg = ((reg << 1) | ((n >> 41) & 1)) & 0xFFFFFFFF
        n <<= 1
        conv.append(bin(reg & POLY[0]).count("1") & 1)
        conv.append(bin(reg & POLY[1]).count("1") & 1)
    inter, p = [0] * N_SYM, 0
    for i in range(256):
        r = int(f"{i:08b}"[::-1], 2)
        if p < N_SYM and r < N_SYM:
            inter[r] = conv[p]
            p += 1
    return [SYNC[i] | (inter[i] << 1) for i in range(N_SYM)]


def baseband(x, rate, center, fs=8000):
    """Ton (float, Träger bei center Hz) oder I/Q (komplex, Träger bei center) → komplexes Basisband bei fs mit dem
    Träger bei 0 Hz. Ton: Mittel über rate/fs Werte (wie die Bakenmessung), dann mischen; die Spiegel liegen weit
    außerhalb der Suche."""
    import numpy as np
    x = np.asarray(x)
    d = max(1, int(round(rate / fs)))
    n = len(x) // d * d
    y = x[:n].reshape(-1, d).mean(axis=1) if d > 1 else x[:n]
    y = y.astype(np.complex64)
    if center:
        ph = np.mod(-2 * math.pi * center / fs * np.arange(len(y), dtype=np.float64), 2 * math.pi)
        y = (y * np.exp(1j * ph)).astype(np.complex64)
    return y


def _grid(z, t0, win_hz, fs, dt_max):
    """Kurzzeit-FFT über den PI4-Teil: Fenster = ein Symbol, Schritt = Viertelsymbol, 4096 Punkte (die Töne liegen auf
    ganzen Bins). → (P [Fenster × Bins], Angaben) oder None."""
    import numpy as np
    L = int(round(fs * SYM_S))
    hop = fs * SYM_S / 4
    bin_hz = fs / NFFT
    o = [int(round(t / bin_hz)) for t in TONES_HZ]
    nb = int(math.ceil(win_hz / bin_hz))
    lo, hi = -nb + o[0], nb + o[3]                # benötigte Bins (Ablage ± Fenster, dazu die Töne)
    first = -dt_max                               # Zeit (zur Minute) des ersten Fensters
    J = int((PI4_END_S + 2 * dt_max) / (SYM_S / 4)) + 1
    starts = np.round((first - t0) * fs + np.arange(J) * hop).astype(int)
    ok = (starts >= 0) & (starts + L <= len(z))
    if ok.sum() < J * 0.6:
        return None
    bins = np.arange(lo, hi + 1) % NFFT
    P = np.zeros((J, len(bins)), np.float32)
    zz = np.asarray(z, np.complex64)
    for a in range(0, J, 64):                     # in Stücken (Speicher)
        idx = [j for j in range(a, min(J, a + 64)) if ok[j]]
        if idx:
            F = np.fft.fft(np.stack([zz[starts[j]:starts[j] + L] for j in idx]), n=NFFT, axis=1)[:, bins]
            P[idx] = (F.real ** 2 + F.imag ** 2).astype(np.float32)
    if not ok.all():                              # Fenster außerhalb der Aufnahme: Median – zählt für keinen Ton
        P[~ok] = np.median(P[ok], axis=0)
    n0 = float(np.median(P)) / math.log(2)        # Rauschen je Bin (Median einer Exponentialverteilung = ln 2 · Mittel)
    return P, {"L": L, "bin_hz": bin_hz, "o": o, "nb": nb, "lo": lo, "first": first, "fs": fs, "n0": max(n0, 1e-30)}


def _score(P, g, call):
    """Tonfolge von call im Gitter suchen. Je Symbol zählt die Energie im erwarteten Ton gegen den Ton mit demselben
    Synchronbit und umgedrehtem Datenbit (k ↔ k^2): Eine andere PI4-Nachricht trifft das Synchronwort voll, die Daten
    nur zur Hälfte – sie hebt sich dabei auf, ebenso Dauerträger und CW. Rauschen: das größere aus den beiden Tönen mit
    dem anderen Synchronbit und dem Median des ganzen Gitters. Dazu die Reinheit: Welcher Anteil der Energie in den
    vier Tönen (über dem Rauschen) steckt im erwarteten Ton? Echte Bake ≈ 1, eine andere PI4-Bake, die nur mit einem
    Teil ihrer Töne auf unseren liegt (z. B. 1 kHz daneben, zwei Tonabstände verschoben), ≤ 0,5. → dict (Bestwert)."""
    import numpy as np
    sym = np.array(symbols(call))
    o, nb, lo = g["o"], g["nb"], g["lo"]
    n0 = g["n0"]
    cols = np.arange(-nb, nb + 1)
    best, grid_t, sync = None, [], None
    for r in range(4):                            # Viertelsymbol-Versatz
        X = P[r::4]                               # Fenster r, r+4, … → Symbol n liegt in Zeile q + n
        nq = X.shape[0] - N_SYM + 1
        if nq <= 0:
            continue
        M = np.zeros((4, nq, X.shape[0]), np.float32)
        for k in range(4):
            nk = np.nonzero(sym == k)[0]
            for q in range(nq):
                M[k, q, q + nk] = 1.0
        C = np.einsum("kqj,jb->kqb", M, X)        # je erwartetem Ton k: Energie aller Bins, summiert über seine Symbole
        A = sum(C[k][:, cols + o[k] - lo] for k in range(4))
        Fl = sum(C[k][:, cols + o[k ^ 2] - lo] for k in range(4))
        O = sum(C[k][:, cols + o[k ^ 1] - lo] + C[k][:, cols + o[k ^ 3] - lo] for k in range(4))
        n = np.maximum(O / (2 * N_SYM), n0)       # Rauschen je Bin und Symbol
        T = (A - Fl) / (n * math.sqrt(2 * N_SYM))  # z-Wert der Daten (Rauschen allein ≈ 0 ± 1)
        S = (A + Fl - O) / (n * math.sqrt(4 * N_SYM))       # Synchronwort allein (irgendeine PI4-Nachricht)
        grid_t.append(T.ravel())
        qs, bs = np.unravel_index(int(np.argmax(S)), S.shape)
        if sync is None or S[qs, bs] > sync[0]:
            sync = (float(S[qs, bs]), r + 4 * qs, int(cols[bs]))
        q, b = np.unravel_index(int(np.argmax(T)), T.shape)
        if best is None or T[q, b] > best[0]:
            ea = float(A[q, b]) / N_SYM - n0      # Energie über dem Rauschen: im erwarteten Ton …
            ef = max(0.0, float(Fl[q, b]) / N_SYM - n0)          # … im Ton mit umgedrehtem Datenbit …
            eo = max(0.0, float(O[q, b]) / N_SYM - 2 * n0)       # … und in den beiden mit dem anderen Synchronbit
            fine = 0.0                            # Ablage feiner als ein Bin: Parabel durch die Energie der Nachbarn
            if 0 < b < len(cols) - 1:
                y0, y1, y2 = (float(A[q, i]) for i in (b - 1, b, b + 1))
                den = y0 - 2 * y1 + y2
                fine = max(-0.5, min(0.5, 0.5 * (y0 - y2) / den)) if den < 0 else 0.0
            best = (float(T[q, b]), r + 4 * q, int(cols[b]) + fine, ea / float(n[q, b]),
                    ea / max(ea + ef + eo, 1e-30) if ea > 0 else 0.0, float(S[q, b]))
    if best is None:
        return None
    tz, j, dfb, e, pure, s_here = best
    gt = np.concatenate(grid_t)
    med = float(np.median(gt))
    mad = float(np.median(np.abs(gt - med))) * 1.4826 or 1e-9
    snr = 10 * math.log10(max(e, 1e-3)) + 10 * math.log10((g["fs"] / g["L"]) / 2500.0)
    return {"call": message(call).strip(), "t": round(tz, 1), "z": round((tz - med) / mad, 1), "pure": round(pure, 2),
            "snr": round(snr, 1), "dt": round(float(g["first"] + j * SYM_S / 4), 2), "df": round(float(dfb * g["bin_hz"]), 1),
            "s": round(s_here, 1), "s_max": round(sync[0], 1), "s_df": round(sync[2] * g["bin_hz"], 1),
            "s_dt": round(float(g["first"] + sync[1] * SYM_S / 4), 2)}


def status_message(code):
    """Code → gesendete Nachricht: „/“, Leerzeichen, Code (ERROR mit Leerzeichen dahinter, „/_ERROR_“)."""
    return message("/ " + code)


def loc_message(loc):
    """Locator → gesendete Nachricht „ /JO55WM“ (Leerzeichen, Schrägstrich, Locator) oder None."""
    x = str(loc or "").strip().upper()
    if len(x) < 4 or not (x[:2].isalpha() and x[2:4].isdigit()):
        return None
    return message(" /" + x[:6])


def candidates(call):
    """Rufzeichen, unter denen eine Bake PI4 senden kann: wie in der Liste, ohne Zusatz (/B …) und mit /B."""
    c = message(call).strip()
    base = c.split("/")[0]
    out = [c]
    for x in (base, base + "/B"):
        if x not in out and len(x) <= 8:
            out.append(x)
    return out


def _passes(r):
    """Treffer? z-Wert und Reinheit hoch genug – und keine viel stärkere PI4-Aussendung, deren Töne sich mit unseren
    überdecken (Synchronwort woanders im Gitter): dann kann der Treffer ein Abfall ihrer Seitenbänder sein."""
    here = abs(r["s_df"] - r["df"]) <= 5 and abs(r["s_dt"] - r["dt"]) <= 0.1
    foreign = not here and r["s_max"] > 4 * max(r["s"], 1.0) and abs(r["s_df"] - r["df"]) <= 3 * 234.375 + 20
    return bool(r["t"] >= FOUND_T and r["z"] >= FOUND_T and r["pure"] >= FOUND_PURE and not foreign)


def detect(z, call, t0, win_hz, fs=8000, dt_max=DT_MAX, loc=None):
    """PI4 von dieser Bake in z suchen. z = komplexes Basisband bei fs mit dem Sollträger bei 0 Hz; t0 = Zeit von z[0]
    zur vollen Minute (s, z. B. −0,3); win_hz = Suchfenster ± für die Frequenzablage; call = Rufzeichen (geprüft werden
    auch die Formen ohne und mit /B), loc = Locator der Bake (1.8.257: auch „ /Locator“). → {found, kind, call, snr, t,
    z, pure, dt, df, status} – found = Rufzeichen oder Locator gefunden (kind „call“ bzw. „loc“), snr in 2,5 kHz (wie
    WSJT, etwa), dt = Zeitversatz der Bake (s, + = später), df = Ablage (Hz); status = Code einer Alarm-/Zustandsmeldung
    (STATUS), wenn statt der Kennung sie gefunden wurde (dann found False) – oder None (Aufnahme zu kurz)."""
    gr = _grid(z, t0, win_hz, fs, dt_max)
    if gr is None:
        return None
    P, g = gr
    ident = [(c, "call") for c in candidates(call)]
    lm = loc_message(loc)
    if lm:
        ident.append((lm, "loc"))
    best = None
    for c, kind in ident:
        r = _score(P, g, c)
        if r and (best is None or (r["t"], r["pure"]) > (best["t"], best["pure"])):
            best = dict(r, kind=kind)
    if best is None:
        return None
    best["found"] = _passes(best)
    best["status"] = None
    if not best["found"]:                         # keine Kennung: vielleicht eine Zustandsmeldung
        st = None
        for code in STATUS:
            r = _score(P, g, status_message(code))
            if r and _passes(r) and (st is None or r["t"] > st[1]["t"]):
                st = (code, r)
        if st:
            best.update(status=st[0], status_snr=st[1]["snr"], status_dt=st[1]["dt"], status_df=st[1]["df"])
    if best["kind"] == "loc":
        best["call"] = message(call).strip()
    return best


def carrier(z, t0, fs=8000, a=45.0, b=57.0, near=None, win_hz=300.0):
    """Genaue Lage des Trägers (Hz zum Sollträger) aus dem Trägerteil der Minute (a … b s): lange FFT mit Hann-Fenster,
    Parabel durch den höchsten Bin. near = nur ±15 Hz um diese Ablage suchen (z. B. aus der Grobmessung). → Hz oder None."""
    import numpy as np
    i0, i1 = int((a - t0) * fs), int((b - t0) * fs)
    if i0 < 0 or i1 > len(z) or i1 - i0 < fs * 4:
        return None
    x = np.asarray(z[i0:i1], np.complex64) * np.hanning(i1 - i0).astype(np.float32)
    n = 1 << int(math.ceil(math.log2(len(x) * 2)))
    F = np.fft.fftshift(np.abs(np.fft.fft(x, n)) ** 2)
    f = np.fft.fftshift(np.fft.fftfreq(n, 1 / fs))
    c, w = (near, 15.0) if near is not None else (0.0, win_hz)
    sel = np.nonzero((f >= c - w) & (f <= c + w))[0]
    if len(sel) < 3:
        return None
    k = sel[int(np.argmax(F[sel]))]
    if 0 < k < n - 1:
        y0, y1, y2 = (math.log(max(float(F[i]), 1e-30)) for i in (k - 1, k, k + 1))
        den = y0 - 2 * y1 + y2
        d = 0.5 * (y0 - y2) / den if den else 0.0
    else:
        d = 0.0
    return round(float(f[k]) + d * fs / n, 2)


def synth(call, fs=8000, t0=-0.3, dur=57.6, snr_db=-15.0, df=0.0, dt=0.0, cw_s=12.0, seed=1, carrier_db=None):
    """Testsignal (für den Selbsttest): eine PI4-Minute als komplexes Basisband ab t0 (zur Minute), Bake um dt s versetzt
    und df Hz neben der Sollfrequenz, PI4 mit snr_db in 2,5 kHz, danach CW-Kennung (cw_s lang, getastet) und Träger bis
    59,5 s (Pegel carrier_db in 2,5 kHz, Vorgabe wie PI4), weißes Rauschen."""
    import numpy as np
    rng = np.random.default_rng(seed)
    n = int(dur * fs)
    t = t0 + np.arange(n) / fs - dt
    sym = symbols(call)
    f = np.full(n, np.nan)
    amp = np.zeros(n)
    a_pi4 = math.sqrt(10 ** (snr_db / 10) * 2500 / fs)
    a_car = math.sqrt(10 ** ((snr_db if carrier_db is None else carrier_db) / 10) * 2500 / fs)
    m = (t >= 0) & (t < PI4_END_S)
    k = np.clip((t[m] / SYM_S).astype(int), 0, N_SYM - 1)
    f[m] = np.array(TONES_HZ)[np.array(sym)[k]]
    amp[m] = a_pi4
    cw = (t >= CW_START_S) & (t < CW_START_S + cw_s)
    key = (np.floor((t[cw] - CW_START_S) / 0.1).astype(int) % 3) != 2      # einfaches Tastmuster
    f[cw] = 0.0
    amp[cw] = a_car * key
    car = (t >= CW_START_S + cw_s + 0.5) & (t < CARRIER_END_S)
    f[car] = 0.0
    amp[car] = a_car
    ph = 2 * math.pi * np.cumsum(np.nan_to_num(f) + df) / fs
    sig = amp * np.exp(1j * ph)
    noise = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / math.sqrt(2)
    return (sig + noise).astype(np.complex64)
