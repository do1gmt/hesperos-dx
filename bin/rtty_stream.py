#!/usr/bin/env python3
"""RTTY fortlaufend dekodieren (1.8.159) – für Live: statt alle 8 s einen Abschnitt neu auszuwerten (an den
Schnittstellen gingen Zeichen verloren, ein Bericht zerfiel in viele Einträge) läuft ein Dekoder mit Gedächtnis.

Ablauf: Ton (8 kHz) -> auf 1500 Hz gemischt, je Ton ein Filter mit Zustand über die Stücke hinweg -> Leistung
Mark minus Space -> auf 32 Werte je Bit verkleinert -> Start-/Stoppbit-Erkennung (5 Datenbits, ITA2 mit
Buchstaben/Ziffern-Umschaltung, die ebenfalls erhalten bleibt). Tonpaar und Baudrate werden aus den ersten
4 s mit Signal bestimmt (Dekoder der Trefferauswertung); beide Polaritäten laufen mit, gezeigt wird die mit
den lesbareren Zeichen. Fehlt das Signal länger als PAUSE_S, gilt die Aussendung als beendet: das nächste Signal
wird neu vermessen und beginnt einen neuen Eintrag. Ob Signal da ist, zeigt der Anteil der beiden Töne an der
Leistung im Durchlass (Rauschen allein: etwa 0,1) – unabhängig von der Lautstärke, auch bei stundenlangem Dauerträger.
"""
import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi

RATE = 8000
CENTER = 1500.0
ACQ_S = 4.0                      # so viel Signal, bevor Tonpaar und Baudrate bestimmt werden
KEEP_S = 10.0                    # so viel wird beim Start mit dekodiert (der Anfang, falls das Vermessen dauerte)
BAUDS = (45.45, 50, 75)
PAUSE_S = 8.0                    # ohne Signal: Aussendung zu Ende
SQUELCH = 0.3                    # Anteil der Töne an der Leistung, darunter gilt: kein Signal
PER_BIT = 32                     # Werte je Bit nach dem Verkleinern


class Down3:
    """24 kHz -> 8 kHz mit Zustand (Tiefpass 3,4 kHz, jeder dritte Wert) – ohne Kanten an den Stückgrenzen."""

    def __init__(self):
        self.sos = butter(8, 3400, fs=24000, output="sos")
        self.zi = sosfilt_zi(self.sos) * 0.0
        self.ph = 0

    def feed(self, a):
        y, self.zi = sosfilt(self.sos, a, zi=self.zi)
        out = y[self.ph::3]
        self.ph = (self.ph - len(y)) % 3
        return out


class _Uart:
    """Start-/Stoppbit-Erkennung auf den verkleinerten Diskriminator-Werten (>0 = Mark)."""

    def __init__(self, pol):
        self.pol = pol
        self.buf = np.zeros(0, dtype=np.float32)
        self.figs = False
        self.good = 0
        self.bad = 0

    def feed(self, d):
        from decode_recordings import ITA2_LETTERS, ITA2_FIGURES
        self.buf = np.concatenate([self.buf, d * self.pol])
        b = self.buf
        T = PER_BIT
        out = []
        i = 1
        n = len(b)
        while i + int(7 * T) < n:
            if b[i - 1] > 0 and b[i] <= 0:                    # Mark -> Space: Startbit beginnt
                mid = i + T // 2
                if b[mid] > 0:                                 # Startbit nicht stabil: Störung
                    i += 1
                    continue
                bits = [1 if b[int(i + (1.5 + k) * T)] > 0 else 0 for k in range(5)]
                if b[int(i + 6.5 * T)] > 0:                    # Stoppbit (Mark) da: gültiges Zeichen
                    code = sum(bit << k for k, bit in enumerate(bits))
                    if code == 31:
                        self.figs = False
                    elif code == 27:
                        self.figs = True
                    else:
                        ch = (ITA2_FIGURES if self.figs else ITA2_LETTERS).get(code, "")
                        if ch and not ch.startswith("<"):
                            out.append(ch)
                            if ch.isalnum() or ch in " .,:/-+?()'\n\r":
                                self.good += 1
                            else:
                                self.bad += 1
                    i += int(7 * T)
                    continue
                self.bad += 1
                i += T // 4
                continue
            i += 1
        self.buf = b[i - 1:]                                     # Rest (ein angefangenes Zeichen) aufheben
        return "".join(out)

    def score(self):
        return self.good - 2 * self.bad


class Stream:
    """RTTY fortlaufend: feed(audio 8 kHz) -> Liste von Ereignissen
    ("start", detail) | ("text", neuer Text) | ("end", None)."""

    def __init__(self, rate=RATE):
        self.rate = rate
        self.n = 0
        self.lp = butter(4, 1000, fs=rate, output="sos")       # Durchlass ±1 kHz um 1500 Hz
        self.zlp = None
        self.acq = []                                          # letzte ACQ_S Sekunden zum Vermessen
        self.acq_try = 0.0
        self.params = None                                     # (f1, f2, baud, shift)
        self.quiet = 0.0

    def _baseband(self, audio):
        t = (self.n + np.arange(len(audio))) / self.rate
        self.n += len(audio)
        z = audio.astype(np.float64) * np.exp(-2j * np.pi * CENTER * t)
        if self.zlp is None:
            zi = sosfilt_zi(self.lp)
            self.zlp = [zi * 0.0, zi * 0.0]
        re, self.zlp[0] = sosfilt(self.lp, z.real, zi=self.zlp[0])
        im, self.zlp[1] = sosfilt(self.lp, z.imag, zi=self.zlp[1])
        return re + 1j * im

    def _setup(self, f1, f2, baud):
        cut = min(80.0, abs(f1 - f2) * 0.4, baud * 1.2)
        self.ch = butter(3, cut, fs=self.rate, output="sos")
        zi = sosfilt_zi(self.ch)
        self.zch = [[zi * 0.0, zi * 0.0], [zi * 0.0, zi * 0.0]]
        self.decim = self.rate / baud / PER_BIT                  # Abtastwerte je verkleinertem Wert
        self.dpos = 0.0
        self.dacc = np.zeros(0)
        self.uarts = [_Uart(1), _Uart(-1)]
        self.hold = ""

    def _tone(self, z, f, i, k0):
        """Leistung des Tons f (Basisband) – Filter mit Zustand, Mischer mit absoluter Zeit (k0 = Abtastindex)."""
        m = z * np.exp(-2j * np.pi * f * (k0 + np.arange(len(z))) / self.rate)
        re, self.zch[i][0] = sosfilt(self.ch, m.real, zi=self.zch[i][0])
        im, self.zch[i][1] = sosfilt(self.ch, m.imag, zi=self.zch[i][1])
        return re * re + im * im

    def feed(self, audio):
        ev = []
        k0 = self.n
        z = self._baseband(audio)
        if self.params is None:
            # Suchen: die letzten ACQ_S Sekunden, jede Sekunde ein Versuch (Tonpaar mit üblicher Ablage + Baudrate)
            self.acq.append((k0, z))
            while sum(len(x) for _, x in self.acq) - len(self.acq[0][1]) >= KEEP_S * self.rate:
                self.acq.pop(0)
            self.acq_try += len(audio) / self.rate
            if self.acq_try >= 1.0 and sum(len(x) for _, x in self.acq) >= ACQ_S * self.rate:
                self.acq_try = 0.0
                self._acquire(ev)
            return ev
        ev += self._run(z, k0)
        if self.quiet >= PAUSE_S:                                # Aussendung zu Ende
            self.params, self.acq, self.quiet = None, [], 0.0
            ev.append(("end", None))
        return ev

    def _acquire(self, ev):
        import decode_recordings as DR
        k0 = self.acq[0][0]
        z = np.concatenate([x for _, x in self.acq])
        pair = DR.find_rtty_pair(z[-int(ACQ_S * self.rate):], self.rate)
        if pair is None:
            return
        _, f1, f2, shift = pair
        # Baudrate: aus den Bitlängen; bei Rauschen klappt das oft nicht – dann zur Probe mit 45,45/50/75 Bd
        # dekodieren und die Rate mit den meisten gültigen Zeichen (Stoppbit da) nehmen.
        est = self._baud(z[-int(ACQ_S * self.rate):], f1, f2) or DR.estimate_rtty_baud(z, self.rate, f1, f2)
        best = None
        for baud in ([est] if est else []) + [b for b in BAUDS if b != est]:
            self.params = (f1, f2, baud, shift)
            self._setup(f1, f2, baud)
            self._run(z[-int(ACQ_S * self.rate):], k0 + len(z) - int(ACQ_S * self.rate))
            u = self.uarts[max(range(2), key=lambda i: self.uarts[i].score())]
            ok = u.good >= 8 and u.bad * 3 <= u.good
            if ok and (best is None or u.score() > best[0]):
                best = (u.score(), baud)
            if ok and baud == est:                               # gemessene Rate passt: keine weiteren Proben
                break
        self.params = None
        if best is None:                                         # Tonpaar ohne lesbare Zeichen: kein RTTY
            return
        baud = best[1]
        self.acq = []
        self.params = (f1, f2, baud, shift)
        self._setup(f1, f2, baud)
        self.quiet = 0.0
        ev.append(("start", f"{baud:g} Bd, {abs(shift):.0f} Hz Shift"))
        ev += self._run(z, k0)                                   # alles Gesammelte gleich mit dekodieren

    def _baud(self, z, f1, f2):
        """Baudrate aus den Laufzeiten von Mark/Space (Leistung je Ton statt Frequenz – hält mehr Rauschen aus):
        welche der üblichen Raten teilt die Laufzeiten am saubersten?"""
        from scipy.signal import sosfiltfilt
        sos = butter(3, min(90.0, abs(f1 - f2) * 0.45), fs=self.rate, output="sos")
        t = np.arange(len(z)) / self.rate
        p = []
        for f in (f1, f2):
            m = z * np.exp(-2j * np.pi * f * t)
            p.append(sosfiltfilt(sos, m.real) ** 2 + sosfiltfilt(sos, m.imag) ** 2)
        d = p[0] - p[1]
        ch = np.flatnonzero(np.diff((d > 0).astype(np.int8)) != 0)
        runs = np.diff(ch) / self.rate
        runs = runs[(runs > 0.011) & (runs < 0.2)]
        if len(runs) < 20:
            return None
        best = None
        for b in BAUDS:
            k = np.round(runs * b)
            m = k >= 1
            if m.sum() < 10:
                continue
            err = float(np.mean(np.abs(runs[m] * b - k[m])))
            if best is None or err < best[0]:
                best = (err, b)
        return best[1] if best and best[0] < 0.2 else None

    def _run(self, z, k0):
        f1, f2, _, _ = self.params
        p1, p2 = self._tone(z, f1, 0, k0), self._tone(z, f2, 1, k0)
        pz = np.abs(z) ** 2
        out = []
        B = self.rate // 5                                       # in 0,2-s-Stücken prüfen, ob Signal da ist
        for a in range(0, len(z), B):
            out += self._block(p1[a:a + B], p2[a:a + B], pz[a:a + B])
        t = "".join(out)
        return [("text", t)] if t else []

    def _block(self, p1, p2, pz):
        # Signal da? Anteil der beiden Töne an der Leistung im Durchlass (Rauschen allein: etwa 0,1)
        ratio = float(np.mean(p1 + p2)) / (float(np.mean(pz)) + 1e-20)
        if ratio < SQUELCH:
            self.quiet += len(pz) / self.rate
            self.dacc, self.dpos = np.zeros(0), 0.0
            self.hold = ""                                       # letztes Stück vor der Lücke: halb Rauschen
            for u in self.uarts:                                 # kein Zeichensalat aus dem Rauschen
                u.buf = np.zeros(0, dtype=np.float32)
                u.figs = False                                   # nach einer Lücke wieder Buchstaben
            return []
        fresh = self.quiet > 0                                   # erstes Stück nach einer Lücke: halb Rauschen
        self.quiet = 0.0
        d = p1 - p2
        acc = np.concatenate([self.dacc, d])
        step = self.decim
        n = int((len(acc) - self.dpos) // step)
        if n <= 0:
            self.dacc = acc
            return []
        edges = (self.dpos + step * np.arange(n + 1)).astype(np.int64)
        cs = np.concatenate([[0.0], np.cumsum(acc)])
        vals = ((cs[edges[1:]] - cs[edges[:-1]]) / np.maximum(1, edges[1:] - edges[:-1])).astype(np.float32)
        used = self.dpos + step * n
        cut = int(used)
        self.dpos = used - cut
        self.dacc = acc[cut:]
        txt = [u.feed(vals) for u in self.uarts]
        best = max(range(2), key=lambda i: self.uarts[i].score())
        if fresh:                                                # dessen Zeichen verwerfen, Buchstaben-Modus
            for u in self.uarts:
                u.figs = False
            return []
        out, self.hold = self.hold, txt[best].replace("\r", "")    # ein Stück (0,2 s) zurückhalten
        return [out]
