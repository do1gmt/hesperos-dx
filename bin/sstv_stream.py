#!/usr/bin/env python3
"""Live-SSTV fortlaufend (1.8.199): nur den neuen Ton auswerten statt alle 15 s die letzten 150 s.

Bis 1.8.198 hat Live alle 15 s die letzten 150 s Ton komplett neu ausgewertet (Tonhöhe, Kopfsuche, Bild) – je Lauf
rund 90 MB Arbeitsspeicher und auf dem Pi mehrere Sekunden Rechenzeit, und ein Bild, das länger als 150 s dauert
(PD 180/240/290), verlor seinen Kopf aus dem Puffer und wuchs nicht mehr. Jetzt:

  1. Tonhöhe nur für den neuen Ton (mit 1 s Rand für die Filter, wie tone_frequency blockweise rechnet) – das
     Ergebnis ist dasselbe wie in einem Stück.
  2. Kopf (VIS bzw. N-VIS) in den letzten 60 s suchen – seit 1.8.203 auch während eines Bildes (nur im neuen Ton,
     ab einer Zeile nach seinem Anfang): bis dahin wurde erst hinter dem Bildende gesucht, und brach die Gegenstation
     ein Bild ab und sendete sofort ein neues (oder folgte das nächste ohne Pause), ging das neue verloren – oft
     hängte sich das alte sogar dessen Zeilen als Müll an. Die Verstimmung der Gegenstation kommt aus den letzten 60 s.
  3. Ein laufendes Bild wird bei jedem Aufruf aus seinem eigenen Zeitraum dekodiert (decode_image, sparsam) und
     ist fertig, wenn seine Zeit um ist, ein neuer Kopf kommt (dann endet es vor diesem Kopf) oder 30 s nichts mehr
     dazukam.
  4. Aufbewahrt wird nur, was noch gebraucht wird: Tonhöhe der letzten 60 s bzw. ab dem Bildanfang, Ton der
     letzten 75 s (für den engen Filter der schmalen Modi).
"""
import numpy as np

import sstv_decode as SD

PAD_S = 1.0                  # Rand für Bandpass und Hilbert-Transformation (wie tone_frequency)
SEARCH_S = 60.0              # Kopf so weit zurück suchen (er wird u. U. erst gefunden, wenn die Verstimmung klar ist)
RAW_S = 75.0                 # so viel Ton aufbewahren (schmale Modi: eigener Filter ab dem Bildanfang)
STALE_S = 30.0               # so lange ohne neue Zeile: Bild fertig
MIN_LINES = 0.05             # wie bisher im Live: ab 5 % der Zeilen zeigen


class SstvStream:
    def __init__(self, rate=24000, auto_offset=True):
        self.rate = int(rate)
        self.auto_offset = auto_offset
        self.n = 0                                  # Abtastwerte bisher insgesamt
        self.raw = np.zeros(0, np.float32)          # Ton ab raw0
        self.raw0 = 0
        self.f = np.zeros(0, np.float32)            # Tonhöhe (Hz, unkorrigiert) ab f0, fertig bis f0 + len(f)
        self.f0 = 0
        self.search = 0                             # Kopfsuche ab hier (absolut)
        self.img = None                             # laufendes Bild

    # ---------------- Hilfen
    @property
    def done(self):
        return self.f0 + len(self.f)

    def _tone(self, a0, a1, band=(1000, 2600)):
        """Tonhöhe für die Abtastwerte a0..a1 (absolut) aus dem aufbewahrten Ton, mit Rand PAD_S davor und dahinter."""
        P = int(PAD_S * self.rate)
        s0 = max(self.raw0, a0 - P)
        seg = self.raw[s0 - self.raw0:min(self.n, a1 + P) - self.raw0]
        if a1 <= a0 or not len(seg):
            return np.zeros(0, np.float32)
        t = SD.tone_frequency(seg, self.rate, band=band)
        return t[a0 - s0:a1 - s0]

    def _f(self, a, b):
        """Tonhöhe absolut a..b (soweit vorhanden)."""
        a, b = max(a, self.f0), min(b, self.done)
        return self.f[a - self.f0:b - self.f0] if b > a else np.zeros(0, np.float32)

    def _offset(self, a, b):
        if not self.auto_offset:
            return 0.0
        x = self._f(max(a, b - int(SEARCH_S * self.rate)), b)
        return SD.tone_offset(x) if len(x) else 0.0

    # ---------------- Ablauf
    def feed(self, x):
        """Neuer Ton (float, self.rate). Rückgabe: Liste der Bilder, die sich geändert haben oder fertig sind –
        dict wie decode_all (mode, image, sync, complete, offset_hz) plus start_abs (Abtastwert des Bildanfangs)
        und final."""
        x = np.asarray(x, dtype=np.float32)
        if not len(x):
            return []
        self.raw = np.concatenate([self.raw, x])
        self.n += len(x)
        P = int(PAD_S * self.rate)
        old_done = self.done
        new_done = max(old_done, self.n - P)
        nf = self._tone(old_done, new_done)
        self.f = np.concatenate([self.f, nf]) if len(self.f) else nf
        if self.img and self.img.get("narrow"):
            im = self.img
            nn = self._tone(im["fn0"] + len(im["fn"]), new_done, band=im["band"])
            im["fn"] = np.concatenate([im["fn"], nn])
        out = []
        hdr = self._find_header(old_done)            # 1.8.203: auch während eines Bildes
        if self.img:
            if hdr:                                  # neuer Kopf: das laufende Bild endet davor (abgebrochen oder
                last = self.img.get("last")          # ohne Pause gefolgt) – nur bis dahin dekodieren, fertig
                cut = hdr[1] - int((SD.NVIS_S if hdr[0].get("narrow") else SD.VIS_S) * self.rate)
                r = self._decode(final=True, upto=cut)
                if r:
                    out.append(r)
                elif last:
                    out.append(dict(last, final=True))
            else:
                r = self._decode()
                if r:
                    out.append(r)
        if hdr:
            self._start(*hdr)
            r = self._decode()
            if r:
                out.append(r)
        self._trim()
        return out

    def _find_header(self, old_done):
        """Kopf suchen: in den letzten 60 s (neu nur, wenn sich die geschätzte Verstimmung geändert hat – sonst ab dem
        neuen Teil), nie vor self.search (eine Zeile nach dem Anfang des letzten Bildes – dessen eigener Kopf zählt
        nicht). Rückgabe (mode, t0_abs, noff) oder None."""
        R = self.rate
        off = self._offset(self.f0, self.done)
        a = max(self.search, self.f0, self.done - int(SEARCH_S * R))
        if round(off) == round(getattr(self, "_last_off", 0.0)):
            a = max(a, old_done - int(3 * R))        # Rest schon mit dieser Verstimmung durchsucht
        self._last_off = off
        if self.done - a < int(0.5 * R):
            return None
        f = self._f(a, self.done)
        v = SD.find_vis(f - off if off else f, R, 0)
        nv = SD.find_nvis(f, R, 0)
        if nv and (not v or nv[1] < v[1]):
            vis, t0, noff = nv
            mode = dict(SD.MODES[vis])
            for k in ("f_sync", "f_black", "f_white"):
                mode[k] += noff
        elif v:
            vis, t0 = v
            noff = 0.0
            mode = SD.MODES[vis]
        else:
            return None
        return mode, a + int(t0), noff

    def _start(self, mode, t0_abs, noff):
        R = self.rate
        T = SD.line_ms(mode) * R / 1000.0
        nlines = mode["height"] // mode.get("lines_per", 1)
        self.img = {"mode": mode, "t0": t0_abs, "T": T, "nlines": nlines, "narrow": bool(mode.get("narrow")),
                    "noff": noff, "best": 0.0, "best_at": self.done, "end_abs": t0_abs + int(T),
                    "end_time": t0_abs + int((nlines + 2) * T), "last": None}
        if self.img["narrow"]:
            # Bildsignal nur 2044–2300 Hz: eigener, enger Filter ab 1 s vor dem Bild (wie decode_all)
            lo = max(self.raw0 + int(PAD_S * R), t0_abs - R)
            band = (1800 + noff, 2400 + noff)
            self.img.update(band=band, fn0=lo, fn=self._tone(lo, self.done, band=band))
        self.search = t0_abs + int(T)

    def _decode(self, final=False, upto=None):
        """Laufendes Bild dekodieren; upto (absolut): nur der Ton davor (ein neuer Kopf folgt)."""
        im, R = self.img, self.rate
        mode, t0, T = im["mode"], im["t0"], im["T"]
        lo = int(t0 - T)
        end = self.done if upto is None else max(lo, min(self.done, int(upto)))
        if im["narrow"]:
            f, base, off = im["fn"], im["fn0"], 0.0
            f = f[max(0, lo - base):max(0, end - base)]
            base = max(base, lo)
        else:
            base = max(lo, self.f0)
            f = self._f(base, end)
            off = self._offset(t0, end)
            if off:
                f = f - off
        img, sync, complete = SD.decode_image(f, R, mode, t0 - base)
        rows = complete * im["nlines"]
        im["end_abs"] = max(im["end_abs"], int(t0 + T * rows) + 1)
        if complete > im["best"] + 1e-9:
            im["best"], im["best_at"] = complete, self.done
        if self.done >= im["end_time"] or self.done - im["best_at"] > STALE_S * R:
            final = True
        res = None
        if complete >= MIN_LINES:
            res = dict(mode=mode["name"], image=img, sync=round(sync, 2), complete=round(complete, 2),
                       offset_hz=round(im["noff"] if im["narrow"] else off), start_abs=int(t0), final=final)
            im["last"] = res
        if final:                                    # (dahinter wurde schon gesucht: self.search bleibt)
            self.img = None
        return res

    def _trim(self):
        """Nur aufbewahren, was noch gebraucht wird."""
        R = self.rate
        keep_f = self.done - int(SEARCH_S * R)
        if self.img:
            keep_f = min(keep_f, int(self.img["t0"] - self.img["T"]))
        keep_f = max(self.f0, keep_f)
        if keep_f > self.f0:
            self.f = self.f[keep_f - self.f0:].copy()
            self.f0 = keep_f
        keep_r = max(self.raw0, self.n - int(RAW_S * R))
        if keep_r > self.raw0:
            self.raw = self.raw[keep_r - self.raw0:].copy()
            self.raw0 = keep_r
        if self.img and self.img.get("narrow"):
            im = self.img
            cut = max(0, int(im["t0"] - im["T"]) - im["fn0"])
            if cut:
                im["fn"], im["fn0"] = im["fn"][cut:].copy(), im["fn0"] + cut
