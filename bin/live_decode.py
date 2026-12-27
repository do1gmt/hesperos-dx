#!/usr/bin/env python3
"""Dekoder für Live: bekommen den demodulierten Ton (24 kHz, s16 mono), den auch der Browser hört.

  FT8 / FT4   Ton im UTC-Takt (15 s / 7,5 s) sammeln, nach jedem Takt ft8_lib (wie beim Scan) – in USB auf
              der Dial-Frequenz hören (z. B. 7,074 MHz USB).
  APRS/Packet multimon-ng läuft dauerhaft mit (AFSK1200, APRS-Format mit „*“ für weitergesendete Pakete);
  POCSAG      dasselbe multimon-ng mit POCSAG 512/1200/2400 – in FM hören.
  CW          alle 8 s der letzte Abschnitt mit dem Dekoder der Trefferauswertung (decode_recordings) –
              laufender Text, stärkster Ton 300–1200 Hz.
  RTTY        fortlaufend mit Gedächtnis (rtty_stream, 1.8.159): Tonpaar und Baudrate beim ersten Signal vermessen,
              der Text läuft in einen Eintrag, nach einer Pause beginnt ein neuer.
  SSTV        der Ton der letzten 150 s; ist das Band 1100–2400 Hz belegt, wird alle 15 s dekodiert – das Bild
              wächst mit (reports/live_sstv_*.png), ein neues Bild ab dem nächsten VIS-Kopf.
  Stationen   FT8/FT4- und APRS-Absender kommen in die Stationsliste (Tabelle heard) und damit – wenn
              eingeschaltet – zu PSK Reporter (FT8/FT4).
  Mitschnitt  der Ton als WAV unter recordings/live/ (höchstens 10 min), zum Herunterladen.

Welcher Dekoder läuft: „auto“ nach dem Bandplan-Segment der Frequenz (ft8, ft4, aprs, pocsag) oder fest
gewählt. Die Dekoder laufen in eigenen Threads und nur, solange Live läuft; der Ton zum Browser wartet nie
auf sie (Warteschlange, im Zweifel wird ein Stück verworfen).
"""
import collections
import json
import math
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import wave
from pathlib import Path

import re

import numpy as np

BASE = Path(__file__).resolve().parent.parent
LIVE_DIR = BASE / "recordings" / "live"
RATE = 24000
KINDS = ("auto", "ft8", "ft4", "packet", "pocsag", "cw", "rtty", "sstv", "navtex", "wefax", "off")
# Betriebsfunk mit festen Frequenzen (Dial in USB, ±2 kHz): automatisch der passende Dekoder
UTILITY = [
    ("navtex", (490_000, 518_000, 4_209_500)),
    ("wefax", (3_855_000, 7_880_000, 13_882_500, 2_618_500, 4_610_000, 8_040_000, 11_086_500)),    # DWD, Northwood
    ("rtty", (147_300, 4_583_000, 7_646_000, 10_100_800, 11_039_000, 14_467_300)),               # DWD-Wetterfunk
]
REPORTS = BASE / "reports"
DB = BASE / "data" / "scanner.db"
REC_MAX_S = 600
# Datensignale (1.8.209): bei USB/LSB alle 5 s die letzten 5 s prüfen (datasig.py); gemeldet nach zwei Treffern in
# Folge, weg nach zwei Fehlschlägen; dasselbe Signal (±200 Hz, Breite ±35 %) innerhalb von 10 min nur einmal.
# DATA_RECENT überlebt eine Live-Sitzung – daraus zeigt die Übersicht „Jetzt“ die letzten 3 h.
DATA_LEN_S, DATA_SAME_S = 5.0, 600.0
DATA_SKIP = ("ft8", "ft4", "wefax", "rtty")      # diese Dekoder werten das Signal selbst aus
DATA_RECENT = collections.deque(maxlen=30)


def _segment_mode(freq_hz):
    """Betriebsart des Bandplan-Segments an der Frequenz (ft8, ft4, aprs, pocsag …) oder None."""
    try:
        import bandplan as BP
        cfg = BP.load()
    except Exception:
        return None
    best, rng = None, None
    for b in cfg.get("ranges", []):
        if not (b["start_hz"] - 5000 <= freq_hz <= b["stop_hz"] + 5000):
            continue
        for s in b.get("segments", []):
            for f in s.get("frequencies_hz", []):
                d = abs(freq_hz - f)
                if d <= 3000 and (best is None or d < best[0]):
                    best = (d, s.get("mode"))
            for a, z in s.get("ranges", []):
                if min(a, z) <= freq_hz <= max(a, z):
                    w = abs(z - a)
                    if rng is None or w < rng[0]:
                        rng = (w, s.get("mode"))
    return best[1] if best else (rng[1] if rng else None)


def band_of(freq_hz):
    try:
        import bandplan as BP
        for b in BP.load().get("ranges", []):
            if b["start_hz"] <= freq_hz <= b["stop_hz"] and b.get("name") != "Satelliten":
                return b["name"]
    except Exception:
        pass
    return "Live"


# Sender der festen Betriebsfunk-Frequenzen (für den Namensvorschlag der Live-Favoriten)
UTILITY_NAMES = {
    147_300: "DWD Pinneberg", 4_583_000: "DWD Pinneberg", 7_646_000: "DWD Pinneberg", 10_100_800: "DWD Pinneberg",
    11_039_000: "DWD Pinneberg", 14_467_300: "DWD Pinneberg",                                   # RTTY Wetterfunk
    3_855_000: "DWD Pinneberg", 7_880_000: "DWD Pinneberg", 13_882_500: "DWD Pinneberg",        # Wetterfax
    2_618_500: "Northwood", 4_610_000: "Northwood", 8_040_000: "Northwood", 11_086_500: "Northwood",
    518_000: "international", 490_000: "national", 4_209_500: "HF",                            # NAVTEX
}
KIND_LABEL = {"ft8": "FT8", "ft4": "FT4", "pocsag": "POCSAG", "cw": "CW", "rtty": "RTTY", "sstv": "SSTV",
              "navtex": "NAVTEX", "wefax": "WEFAX", "packet": "Packet"}
DEMOD_LABEL = {"nfm": "FM", "wfm": "WFM", "am": "AM", "usb": "USB", "lsb": "LSB"}
NAME_MAX = 60


def freq_text(freq_hz):
    """7646000 → „7.646 MHz“, 518000 → „518 kHz“ – ohne überflüssige Nullen."""
    if freq_hz < 1_000_000:
        return f"{freq_hz / 1e3:.1f}".rstrip("0").rstrip(".") + " kHz"
    return f"{freq_hz / 1e6:.5f}".rstrip("0").rstrip(".") + " MHz"


def _channel_label(freq_hz):
    """Name eines festen Kanals aus dem Bandplan (±1 kHz), aufgeräumt: ohne Frequenzangaben, Klammerzusätze und
    Demodulator – „PMR446 Kanal 1–16“ wird zu „PMR446 Kanal 3“. Bei mehreren Treffern der genaueste."""
    try:
        import bandplan as BP
        cfg = BP.load()
    except Exception:
        return ""
    best = None
    for b in cfg.get("ranges", []):
        for s in b.get("segments", []):
            fl = s.get("frequencies_hz") or []
            for i, f in enumerate(fl):
                d = abs(freq_hz - f)
                if d <= 1000 and (best is None or (d, len(fl)) < best[0]):
                    best = ((d, len(fl)), s.get("label") or "", i, fl)
    if not best:
        return ""
    _, lab, i, fl = best
    m = re.search(r"Kanal (\d+)[–-](\d+)", lab)
    if m and int(m.group(2)) - int(m.group(1)) + 1 == len(fl):
        lab = lab[:m.start()] + f"Kanal {int(m.group(1)) + i}" + lab[m.end():]
    lab = re.split(r"[(,]", lab)[0]
    # nur Frequenzen (mit Nachkommastellen, frei stehend) – „FT8“, „PMR446“, „UmKA-1“, „Kanal 3“ bleiben
    lab = re.sub(r"(?<![\w-])\d+[.,]\d+(?:\s*[–/-]\s*\d+[.,]\d+)?(?:\s*[kM]Hz)?(?![\w])", " ", lab)
    words = [w for w in lab.replace("·", " ").split() if not re.fullmatch(r"(?:FM|AM|USB|LSB|SSB)(?:/\S+)?|[–/-]", w)]
    return " ".join(words)


def suggest_name(freq_hz, mode, dec="auto", rds=""):
    """Vorschlag für den Namen eines Live-Favoriten: „Betriebsart Bezeichnung Frequenz“, z. B.
    „RTTY DWD Pinneberg 7.646 MHz“. Betriebsart: gewählter oder automatisch erkannter Dekoder, sonst der
    Demodulator. Bezeichnung: Betriebsfunk-Sender, RDS-Name, fester Kanal aus dem Bandplan, laut EiBi-Plan gerade
    sendende Station (Kurzwelle), sonst das Band."""
    f = int(freq_hz)
    kind = dec if dec in KIND_LABEL else (auto_kind(f, mode) if dec in ("auto", "", None) else None)
    label = ""
    for uf, name in UTILITY_NAMES.items():
        if abs(f - uf) <= 2500:
            label = name
            break
    label = label or " ".join(str(rds or "").split()) or _channel_label(f)
    if not label and f < 30_000_000:
        try:
            import eibi as EI
            on = EI.on_air(f / 1e3, 2)
            label = on[0]["station"] if on else ""
        except Exception:
            label = ""
    if not label:
        b = band_of(f)
        label = b if b != "Live" else ""
    mlab = KIND_LABEL.get(kind) or DEMOD_LABEL.get(mode, "")
    if kind == "packet" and "APRS" in label.upper().split():
        mlab = "APRS"
    if mlab and mlab.upper() in label.upper().split():
        mlab = ""                                       # „FT8 1.840“ → nicht „FT8 FT8 …“
    tail = freq_text(f)
    room = NAME_MAX - len(tail) - len(mlab) - 2
    if len(label) > room:
        label = label[:max(0, room - 1)].rstrip() + "…"
    return " ".join(x for x in (mlab, label, tail) if x)


# Abstand der USB-Einstellfrequenz unter der angegebenen Mittenfrequenz (1.8.157): RTTY/NAVTEX-Töne um 1500 Hz,
# Wetterfax 1500–2300 Hz (Mitte 1900). Wer genau auf der Mitte steht, schneidet die halbe Aussendung ab.
UTILITY_OFFSET = {"rtty": 1500, "navtex": 1500, "wefax": 1900}


def utility_dial(freq_hz, mode, dec="auto"):
    """Steht USB (fast) genau auf der Mittenfrequenz einer bekannten RTTY-, NAVTEX- oder Wetterfax-Aussendung (±700 Hz),
    die richtige Einstellfrequenz: (neue Frequenz, Art) – sonst None. Gilt mit dem Dekoder „automatisch“ oder dem
    passenden; schon richtig (1,5 bzw. 1,9 kHz tiefer) eingestellte Frequenzen bleiben, wie sie sind."""
    if mode != "usb":
        return None
    for kind, freqs in UTILITY:
        if dec not in ("auto", "", None, kind):
            continue
        for f in freqs:
            if abs(int(freq_hz) - f) <= 700:
                return f - UTILITY_OFFSET[kind], kind
    return None


def utility_kind(freq_hz):
    for kind, freqs in UTILITY:
        for f in freqs:
            if abs(freq_hz - f) <= 2500:
                return kind
    return None


def auto_kind(freq_hz, mode):
    u = utility_kind(freq_hz) if mode in ("usb", "lsb") else None
    if u:
        return u
    m = _segment_mode(int(freq_hz))
    if m in ("ft8", "ft4") and mode in ("usb", "lsb"):
        return m
    if m in ("aprs",) and mode in ("nfm", "am"):
        return "packet"
    if m == "pocsag" and mode == "nfm":
        return "pocsag"
    if m == "cw" and mode in ("usb", "lsb"):
        return "cw"
    if m == "digital" and mode in ("usb", "lsb"):
        return "rtty"
    if m == "sstv":
        return "sstv"
    return None


class StreamResampler:
    """24 kHz -> anderer Rate blockweise ohne Sprünge an den Blockgrenzen (Überlappung wie in follow_qso)."""

    def __init__(self, rate_in, rate_out):
        from math import gcd
        g = gcd(rate_in, rate_out)
        self.up, self.down = rate_out // g, rate_in // g
        self.pad = 20 * self.down
        self.tail = None

    def __call__(self, x):
        from scipy.signal import resample_poly
        xx = x if self.tail is None else np.concatenate([self.tail, x])
        y = resample_poly(xx, self.up, self.down)
        skip = 0 if self.tail is None else len(self.tail) * self.up // self.down
        self.tail = x[-self.pad:] if len(x) >= self.pad else xx[-self.pad:]
        return y[skip:skip + len(x) * self.up // self.down]


ON_CALLS = [None]        # Rückruf (calls, band, t) für neu gehörte Rufzeichen – das Dashboard prüft damit sofort
HEARD_FLUSH_S = 60      # gehörte Rufzeichen aus Live: so lange gesammelt, dann in einem Schreibvorgang
_HLOCK = threading.Lock()
_HBUF, _HKEYS, _HTIMER = [], set(), [None]


def _log_heard_error(e):
    try:
        from applog import log
        log("WARN", "live", "live_heard_failed", error=f"{type(e).__name__}: {e}")
    except Exception:
        pass


def _heard_timer():
    """(unter _HLOCK) Schreiben in HEARD_FLUSH_S Sekunden vormerken, falls noch nicht geschehen."""
    if _HTIMER[0] is None and _HBUF:
        tm = threading.Timer(HEARD_FLUSH_S, flush_heard)
        tm.daemon = True
        _HTIMER[0] = tm
        tm.start()


def flush_heard():
    """Gesammelte Rufzeichen in die Tabellen heard und station schreiben – ein Schreibvorgang für alle."""
    with _HLOCK:
        rows = list(_HBUF)
        _HBUF.clear()
        _HKEYS.clear()
        if _HTIMER[0] is not None:
            _HTIMER[0].cancel()
            _HTIMER[0] = None
    if not rows:
        return 0
    import sqlite3
    try:
        db = sqlite3.connect(DB, timeout=10)
        try:
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("""CREATE TABLE IF NOT EXISTS heard (
                id INTEGER PRIMARY KEY, peak_id INTEGER, time TEXT, call TEXT, band TEXT, freq_hz REAL,
                mode TEXT, grid TEXT, snr REAL, info TEXT, UNIQUE(peak_id, call))""")   # wie stations.py
            if "antenna" not in {r[1] for r in db.execute("PRAGMA table_info(heard)")}:
                db.execute("ALTER TABLE heard ADD COLUMN antenna TEXT")
            import stations as ST
            db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS station (call TEXT PRIMARY KEY, first TEXT, last TEXT,
                n INTEGER, bands TEXT, modes TEXT, best_snr REAL, grid TEXT, lat REAL, lon REAL)""")
            if "grids" not in {r[1] for r in db.execute("PRAGMA table_info(station)")}:
                db.execute("ALTER TABLE station ADD COLUMN grids TEXT")
            for pid, ts, call, band, fq, typ, grid, snr, info, ant in rows:
                cur = db.execute("""INSERT OR IGNORE INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr, info, antenna)
                              VALUES (?,?,?,?,?,?,?,?,?,?)""", (pid, ts, call, band, fq, typ, grid, snr, info, ant))
                if cur.rowcount == 1:
                    try:
                        ST.upsert_station(db, call, ts, band, typ, grid, snr)
                    except Exception:
                        pass
            db.commit()
        finally:
            db.close()
    except Exception as e:
        _log_heard_error(e)
        return 0
    return len(rows)


                         # den Rufzeichen-Alarm der Beobachtungsliste (1.8.30); calls: [{call, grid, mode, snr, f}]


class LiveDecoders:
    device = None                             # Empfänger von Live (pmsdr/rtlsdr), für die Antenne daran (1.8.277)

    @property
    def antenna(self):
        """Antenne des Live-Empfangs auf der eingestellten Frequenz (Antennen-Wahl „Live“, 1.8.33) – für Stationen,
        PSK Reporter und Bilder; bei „automatisch nach Band“ wechselt sie mit der Frequenz."""
        try:
            import antennas as AN
            return AN.label("live", self.freq_hz or None, self.device) or self._antenna
        except Exception:
            return self._antenna

    @antenna.setter
    def antenna(self, v):
        self._antenna = v

    def __init__(self):
        self.kind = "auto"                    # gewählt im Dashboard
        self._antenna = None                  # nur noch Rückfall (Antenne kommt aus der Antennen-Wahl für Live)
        self.active = None                    # gerade laufender Dekoder (ft8, ft4, packet, pocsag)
        self.freq_hz, self.mode = 0, "nfm"
        self.events = collections.deque(maxlen=200)
        self.seq = 0
        self.sid = os.urandom(4).hex()        # Kennung dieser Sitzung: das Dashboard holt nur Neues (1.8.214)
        self.q = queue.Queue(maxsize=100)     # 100 Blöcke à 20–100 ms
        self.lock = threading.Lock()
        self.running = True
        self.note = ""
        self._mm = None
        self._mm_rs = None
        self._ring = collections.deque()      # (t_ende, samples) für FT8
        self._ring_n = 0
        self._next_slot = None
        self.rec = None                       # (wave-Datei, Pfad, Dateistart, Frequenz, Betriebsart, Mitschnittstart)
        self.scanning = False                 # Suchlauf/Kanalliste: beim Weiterspringen keine neue Datei (1.8.215)
        self._blk, self._blk_n, self._busy = [], 0, False         # CW/RTTY-Abschnitte, SSTV-Puffer
        self._sstv_last = 0.0
        self._sstv_img = None                                     # (Bildanfang im Ton, Datei, Ereignis-seq, Zeit)
        self._sstv = None                                         # fortlaufender SSTV-Dekoder (1.8.199)
        self.data = None                                          # gerade erkanntes Datensignal (1.8.209)
        self._ds = {"buf": [], "n": 0, "key": None, "hits": 0, "miss": 0, "last": None, "acc": None, "cur": None, "ev": None}
        self.view = None                                          # FT8-Ansicht (ft8view.View, 1.8.294)
        self.recordings = []
        self._clip = collections.deque(maxlen=1800)              # Übersteuerung je Sekunde, 30 min (1.8.224)
        self._clip_cur = None                                     # [Sekunde, größter Anteil, Blöcke, Blöcke darüber]
        self._clip_lock = threading.Lock()
        threading.Thread(target=self._worker, daemon=True).start()

    # ---------------- Übersteuerung (1.8.224)
    CLIP_WARN = 0.002                         # wie die Statuszeile: mehr als 0,2 % der Werte am Anschlag
    CLIP_MARK_SHARE = 0.1                     # Bild „übersteuert“, wenn in mindestens 10 % seiner Sekunden übersteuert

    def clip(self, t, frac):
        """Vom Live-Empfang je Block (100 ms): Anteil der Werte am Anschlag. Je Sekunde zusammengefasst – größter
        Anteil und ob die Sekunde übersteuert war (mindestens die Hälfte der Blöcke über der Schwelle)."""
        sec = int(t)
        with self._clip_lock:
            c = self._clip_cur
            if c is None or c[0] != sec:
                if c is not None and c[2]:
                    self._clip.append((c[0], c[1], c[3] * 2 >= c[2]))
                c = self._clip_cur = [sec, 0.0, 0, 0]
            c[1] = max(c[1], float(frac))
            c[2] += 1
            c[3] += frac > self.CLIP_WARN

    def overload(self, t0, t1):
        """Übersteuerung während eines Bildes (t0 bis t1): {"max_pct", "share"} oder None, wenn in weniger als 10 % der
        Sekunden übersteuert (einzelne Spitzen zählen nicht)."""
        with self._clip_lock:
            rows = [x for x in self._clip if t0 - 1 <= x[0] <= t1]
            c = self._clip_cur
            if c and c[2] and t0 - 1 <= c[0] <= t1:
                rows.append((c[0], c[1], c[3] * 2 >= c[2]))
        if not rows:
            return None
        share = sum(1 for x in rows if x[2]) / len(rows)
        if share < self.CLIP_MARK_SHARE:
            return None
        return {"max_pct": round(max(x[1] for x in rows) * 100, 1), "share": round(share, 2)}

    @staticmethod
    def overload_text(ov):
        """„ · übersteuert (bis 35,3 %)“ für die Dekodierungen, sonst ""."""
        return f" · übersteuert (bis {ov['max_pct']:g} %)".replace(".", ",") if ov else ""

    # ---------------- vom Live-Empfang
    def feed(self, pcm_bytes, freq_hz, mode):
        self.freq_hz, self.mode = int(freq_hz or 0), mode
        try:
            self.q.put_nowait((time.time(), pcm_bytes, self.freq_hz, mode, self.scanning))   # je Block: Mitschnitt genau teilen
        except queue.Full:
            pass                                               # Dekoder hinkt: lieber ein Stück auslassen

    def set_kind(self, kind):
        if kind not in KINDS:
            raise ValueError("Dekoder: " + ", ".join(KINDS))
        self.kind = kind

    def stop(self):
        self.running = False
        self._stop_mm()
        self.record(False)
        flush_heard()                                          # Gesammeltes nicht liegen lassen

    # ---------------- Ergebnisse
    def _add(self, typ, text, **kw):
        with self.lock:
            self.seq += 1
            if getattr(self, "_band_f", None) != self.freq_hz:          # Band dazu (Dashboard: „40m · FT8“), je Frequenz einmal
                try:
                    b = band_of(self.freq_hz) if self.freq_hz else None
                except Exception:
                    b = None
                self._band_f, self._band = self.freq_hz, (None if b == "Live" else b)
            band = self._band
            self.events.appendleft(dict(seq=self.seq, t=time.time(), type=typ, text=text,
                                        freq_hz=self.freq_hz, band=band, **kw))

    def _touch(self, ev):
        """Eintrag wurde fortgeschrieben (RTTY-Text, wachsendes Bild …): neue Stände zählen, damit das Dashboard ihn
        neu holt (rev). Aufruf mit self.lock."""
        self.seq += 1
        ev["rev"] = self.seq

    def status(self, since=0, sid=None):
        """Zustand fürs Dashboard. Mit since (und der Kennung sid dieser Sitzung) nur Einträge, die seitdem neu sind
        oder fortgeschrieben wurden (1.8.214: vorher jede Sekunde alle letzten 60, bei FT8 10–15 KB); full sagt, ob
        es die ganze Liste ist (erste Abfrage, neue Sitzung)."""
        full = not since or sid != self.sid
        lim = 0 if full else int(since)
        with self.lock:
            ev = [e for e in self.events if e.get("rev", e["seq"]) > lim][:60]
        return {"kind": self.kind, "active": self.active, "note": self.note, "seq": self.seq, "events": ev, "data": self.data,
                "sid": self.sid, "full": full,
                "recording": bool(self.rec), "rec_s": round(time.time() - self.rec[5]) if self.rec else 0,
                "recordings": self.recordings[-5:]}

    # ---------------- Mitschnitt
    def record(self, on, since=None, fm=None, split=False):
        if on and not self.rec:
            LIVE_DIR.mkdir(parents=True, exist_ok=True)
            f_hz, mode = fm or (self.freq_hz, self.mode)
            p = LIVE_DIR / f"live_{time.strftime('%Y%m%d_%H%M%S', time.gmtime())}_{f_hz / 1e6:.4f}MHz_{mode}.wav"
            k = 2
            while p.exists():                                  # in derselben Sekunde zurückgestimmt: nicht überschreiben
                p = p.with_name(f"{p.stem.split('~')[0]}~{k}.wav")
                k += 1
            w = wave.open(str(p), "wb")
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            self.rec = (w, p, time.time(), f_hz, mode, since or time.time())
        elif not on and self.rec:
            w, p, t0 = self.rec[:3]
            self.rec = None
            empty = getattr(w, "_nframeswritten", 1) == 0
            try:
                w.close()
            except Exception:
                pass
            if empty and split:                     # gleich nach dem Start umgestimmt: leere Datei nicht behalten
                try:
                    p.unlink()
                except OSError:
                    pass
                return
            self.recordings.append({"name": p.name, "seconds": round(time.time() - t0), "size": p.stat().st_size})
            try:
                from applog import log
                log("INFO", "live", "live_recorded", file=p.name, seconds=round(time.time() - t0))
            except Exception:
                pass

    # ---------------- Arbeitsschleife
    @staticmethod
    def _bg(fn, *args):
        """Dekoderlauf im eigenen Faden; danach den freien Speicher ans System zurückgeben (1.8.198) – sonst
        sammelt er sich in den Speicherbereichen der vielen Fäden an und wird ausgelagert (siehe memtune)."""
        def run():
            try:
                fn(*args)
            finally:
                try:
                    import memtune
                    memtune.trim()
                except Exception:
                    pass
        threading.Thread(target=run, daemon=True).start()

    def _worker(self):
        while self.running:
            try:
                t, pcm, b_hz, b_mode, b_scan = self.q.get(timeout=0.5)
            except queue.Empty:
                self._ft8_tick(time.time())
                continue
            if self.rec and not b_scan and (b_hz, b_mode) != tuple(self.rec[3:5]):
                # 1.8.215: während des Mitschnitts umgestimmt – neue Datei mit der neuen Frequenz im Namen (vorher lief
                # die alte weiter und trug die Startfrequenz, obwohl der Rest von woanders kam)
                old, since = self.rec[3:5], self.rec[5]       # Dauer und 10-min-Grenze zählen für den ganzen Mitschnitt
                self.record(False, split=True)
                self.record(True, since=since, fm=(b_hz, b_mode))
                try:
                    from applog import log
                    log("INFO", "live", "live_record_split", from_mhz=round(old[0] / 1e6, 4), to_mhz=round(b_hz / 1e6, 4),
                        mode=b_mode, file=self.rec[1].name if self.rec else None)
                except Exception:
                    pass
            if self.rec:
                try:
                    self.rec[0].writeframes(pcm)
                    if time.time() - self.rec[5] > REC_MAX_S:
                        self.record(False)
                except Exception:
                    self.record(False)
            if self.mode in ("usb", "lsb") and not getattr(self, "no_data", False):   # Datensignale erkennen (1.8.209);
                                                                                        # nicht in der Hintergrund-Suche (1.8.229)
                self._data_feed(t, pcm)
            elif self._ds["n"] or self.data:
                self._data_reset()
            want = self.kind if self.kind != "auto" else self._auto()
            if want in (None, "off"):
                want = None
            if want != self.active:
                self._switch(want)
            elif self.active == "sstv" and abs(b_hz - getattr(self, "_sstv_f", b_hz)) > 3000:
                # 1.8.228: weit umgestimmt (Frequenzpool, Favorit) – ein angefangenes Bild nicht mit dem Ton der neuen
                # Frequenz weiterschreiben; Feinabstimmen um wenige Hertz während eines Bildes bleibt erlaubt
                self._blk, self._blk_n, self._sstv, self._sstv_img, self._fsk_tail = [], 0, None, None, None
            self._sstv_f = b_hz
            if not self.active:
                continue
            x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
            if self.active in ("packet", "pocsag"):
                self._mm_feed(x)
            elif self.active in ("ft8", "ft4"):
                self._ft8_feed(t, x)
            else:
                self._block_feed(t, x)

    # ---------------- Datensignale (1.8.209)
    def _data_reset(self):
        d = self._ds
        d.update(buf=[], n=0, hits=0, miss=0, last=None, acc=None, cur=None, ev=None)
        self.data = None

    def _data_feed(self, t, pcm):
        d = self._ds
        key = (self.freq_hz, self.mode)
        if d["key"] != key:                                      # neu abgestimmt: von vorn
            self._data_reset()
            d["key"] = key
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        d["buf"].append(x)
        d["n"] += len(x)
        if d["n"] < RATE * DATA_LEN_S:
            return
        a = np.concatenate(d["buf"])
        d["buf"], d["n"] = [], 0
        if self.active in DATA_SKIP or (self._sstv is not None and getattr(self._sstv, "img", None)):
            return self._data_miss()                             # Dekoder dafür läuft / SSTV-Bild kommt gerade
        try:
            import datasig
            res = datasig.analyze(a, RATE)
        except Exception:
            res = None
        if not res:
            return self._data_miss()
        mid = (res["lo_hz"] + res["hi_hz"]) / 2
        same = d["last"] is not None and abs(mid - (d["last"]["lo_hz"] + d["last"]["hi_hz"]) / 2) <= 150
        d["hits"] = d["hits"] + 1 if same or d["hits"] == 0 else 1
        d["miss"] = 0
        d["last"] = res
        if res["kind"] == "multi":                               # Trägerabstand: Spektren aufsummieren
            P = datasig.fine_spectrum(a, RATE)
            d["acc"] = P if (d["acc"] is None or not same or P is None) else d["acc"] + P
        if d["hits"] < 2:
            return
        lo, hi, rf_mid = datasig.rf_range(res, self.freq_hz, self.mode)
        rast = datasig.raster(d["acc"], RATE, res["lo_hz"], res["hi_hz"]) if res["kind"] == "multi" and d["acc"] is not None else None
        prev = d["cur"]
        cur = {"lo_hz": res["lo_hz"], "hi_hz": res["hi_hz"], "width_hz": res["width_hz"], "snr_db": res["snr_db"],
               "kind": res["kind"], "raster_hz": rast or (prev or {}).get("raster_hz"), "rf_lo": lo, "rf_hi": hi,
               "rf_mid": rf_mid, "since": (prev or {}).get("since", t), "t": t}
        d["cur"] = self.data = cur
        self._data_announce(cur, t)

    def _data_miss(self):
        d = self._ds
        d["hits"] = 0
        d["miss"] += 1
        if d["miss"] >= 2:
            d.update(last=None, acc=None, cur=None, ev=None)
            self.data = None

    def _data_announce(self, cur, t):
        """Einmal je Signal: Ereignis (Live, Übersicht „Dekodierungen“), Protokoll, Eintrag für „Jetzt“."""
        d = self._ds
        for r in DATA_RECENT:
            if abs(r["rf_mid"] - cur["rf_mid"]) <= 200 and t - r["t_last"] <= DATA_SAME_S \
                    and abs(r["width_hz"] - cur["width_hz"]) <= 0.35 * max(r["width_hz"], cur["width_hz"]):
                r.update(t_last=t, snr_db=max(r["snr_db"], cur["snr_db"]), raster_hz=cur["raster_hz"] or r["raster_hz"])
                if d["ev"] is not None and cur["raster_hz"] and not d["ev"]["data"].get("raster_hz"):
                    with self.lock:
                        d["ev"]["data"]["raster_hz"] = cur["raster_hz"]   # Trägerabstand kam später sicher dazu
                        self._touch(d["ev"])
                return
        try:
            b = band_of(self.freq_hz) if self.freq_hz else None
        except Exception:
            b = None
        info = {k: cur[k] for k in ("width_hz", "kind", "raster_hz", "rf_lo", "rf_hi", "snr_db")}
        DATA_RECENT.appendleft(dict(info, rf_mid=cur["rf_mid"], t_first=t, t_last=t, band=None if b == "Live" else b,
                                    freq_hz=self.freq_hz, mode=self.mode))
        w = f"{cur['width_hz'] / 1000:.1f}".replace(".", ",")
        what = ("ein Ton zur Zeit (FSK/MFSK)" if cur["kind"] == "fsk"
                else "mehrere Träger" + (f" im {cur['raster_hz']:g}-Hz-Raster".replace(".", ",") if cur["raster_hz"] else ""))
        self._add("Daten", f"Datensignal, ca. {w} kHz breit, {what}",
                  detail=f"{cur['rf_lo'] / 1e6:.4f}–{cur['rf_hi'] / 1e6:.4f} MHz · kein Dekoder in Hesperos".replace(".", ","),
                  snr=round(cur["snr_db"]), audio_hz=round((cur["lo_hz"] + cur["hi_hz"]) / 2), data=dict(info))
        with self.lock:
            d["ev"] = self.events[0] if self.events else None
        try:
            from applog import log
            log("INFO", "live", "live_data_signal", freq_mhz=round(cur["rf_mid"] / 1e6, 4), width_hz=cur["width_hz"],
                raster_hz=cur["raster_hz"], kind=cur["kind"], snr_db=cur["snr_db"], mode=self.mode)
        except Exception:
            pass

    def _auto(self):
        """Automatische Wahl – nur neu bestimmen, wenn Frequenz oder Betriebsart sich ändern (bzw. alle 30 s).
        Vorher wurde der Bandplan bei jedem 20-ms-Tonblock neu gelesen: das kostete so viel Rechenzeit, dass der
        Ton zum Browser ins Stocken kam."""
        key = (int(self.freq_hz) // 500, self.mode)
        now = time.time()
        c = getattr(self, "_auto_cache", None)
        if c and c[0] == key and now - c[1] < 30:
            return c[2]
        k = auto_kind(self.freq_hz, self.mode)
        self._auto_cache = (key, now, k)
        return k

    def _switch(self, kind):
        self._stop_mm()
        self._ring.clear()
        self._ring_n = 0
        self._next_slot = None
        self._blk, self._blk_n = [], 0
        self._sstv_img, self._sstv = None, None
        self.active, self.note = kind, ""
        if kind == "cw":
            self.note = "CW: alle 8 s wird der letzte Abschnitt dekodiert (stärkster Ton 300–1200 Hz)"
        elif kind == "rtty":
            self.note = "RTTY: fortlaufend – Tonpaar und Baudrate (45,45/50/75 Bd) werden beim ersten Signal vermessen"
            import rtty_stream as RS
            self._rt = {"dec": RS.Stream(), "down": RS.Down3(), "acc": [], "seq": None, "last": 0.0}
        elif kind == "sstv":
            self.note = "SSTV: wartet auf ein Bild – es baut sich alle 15 s weiter auf"
        elif kind == "navtex":
            self.note = "NAVTEX: alle 10 s werden die letzten 60 s dekodiert (100 Bd, 170 Hz) – fertige Meldungen erscheinen einzeln"
            self._nav = {"seen": set(), "seq": None}
        elif kind == "wefax":
            import wefax as WF
            self._fax = {"dec": WF.Decoder(), "img": None, "seq": None, "saved": 0.0, "acc": [], "t0": None}
            self.note = "Wetterfax: wartet auf den Startton bzw. zeichnet sofort – das Bild wächst mit"
        if kind in ("packet", "pocsag"):
            self._start_mm(kind)
        elif kind in ("ft8", "ft4"):
            import ft8_watch as FW
            try:
                cfg = json.loads((BASE / "config" / "scanner.json").read_text(encoding="utf-8"))
            except Exception:
                cfg = {}
            self._decoder = Path(cfg.get("ft8_decoder", str(FW.DEFAULT_DECODER))).expanduser()
            if not self._decoder.exists():
                self.note = f"FT8-Dekoder fehlt ({self._decoder}) – siehe System → Hinweise"
            else:
                self.note = f"{kind.upper()}: Ton im {FW.SLOT_S[kind]:g}-s-Takt (UTC), Dekodierung nach jedem Takt"

    # ---------------- multimon-ng (APRS/Packet, POCSAG)
    def _start_mm(self, kind):
        mm = shutil.which("multimon-ng")
        if not mm:
            self.note = "multimon-ng fehlt (sudo apt install multimon-ng)"
            return
        args = [mm, "-t", "raw", "-q"] + (["-a", "AFSK1200", "-A"] if kind == "packet" else
                                          ["-a", "POCSAG512", "-a", "POCSAG1200", "-a", "POCSAG2400"]) + ["-"]
        try:
            self._mm = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=False, bufsize=0)
        except Exception as e:
            self.note = f"multimon-ng startet nicht: {e}"
            return
        self._mm_rs = StreamResampler(RATE, 22050)
        self.note = "APRS/Packet 1200 Bd: jedes Paket erscheint sofort" if kind == "packet" else \
                    "POCSAG 512/1200/2400: Meldungen erscheinen sofort"
        threading.Thread(target=self._mm_read, args=(self._mm,), daemon=True).start()

    def _mm_feed(self, x):
        p = self._mm
        if not p or p.poll() is not None:
            return
        y = np.clip(self._mm_rs(x) * 0.9, -1, 1)
        try:
            p.stdin.write((y * 32767).astype("<i2").tobytes())
        except Exception:
            self._stop_mm()

    def _mm_read(self, p):
        from sat_pass import aprs_tnc2, aprs_text
        pend = None
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode(errors="replace").strip()
            if line.startswith("APRS:"):
                txt = aprs_tnc2(line[5:].strip())
                self._add("APRS", txt)
                try:                                                  # Absender mit Position in die Stationsliste
                    import stations as ST
                    self._heard([(c, g, None, t_, "APRS", self.freq_hz) for c, g, _s, t_ in ST.aprs_senders(txt)],
                                time.time())
                except Exception:
                    pass
            elif line.startswith("AFSK1200:"):
                pend = line.split(":", 1)[1].strip()               # Nutzlast folgt in der nächsten Zeile
            elif pend is not None:
                self._add("Packet", aprs_text(pend, line))
                pend = None
            elif line.startswith("POCSAG"):
                self._add("POCSAG", line.split(":", 1)[1].strip() if ":" in line else line)

    def _stop_mm(self):
        p, self._mm = self._mm, None
        if p:
            try:
                p.stdin.close()
            except Exception:
                pass
            try:
                p.terminate()
                p.wait(timeout=2)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    # ---------------- Stationsliste (Tabelle heard): peak_id negativ = aus Live (ein Eintrag je Takt/Paket)
    def _heard(self, rows, t):
        """Gehörte Rufzeichen merken – gesammelt und höchstens einmal pro Minute in die Datenbank (1.8.136; vorher
        ein Schreibvorgang je FT8-Takt, bei Dauerwache 240 pro Stunde). Neu ist ein Rufzeichen je Takt; die Meldung
        (Beobachtungsliste) kommt sofort, nur die Stationsliste zeigt es bis zu einer Minute später."""
        if not rows:
            return
        from datetime import datetime, timezone
        ts = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
        band = band_of(self.freq_hz)
        fresh = []
        with _HLOCK:
            for call, grid, snr, text, typ, f in rows:
                k = (-int(t), call)
                if k in _HKEYS:
                    continue
                _HKEYS.add(k)
                fq = float(f or self.freq_hz)
                _HBUF.append((k[0], ts, call, band, fq, typ, grid, snr, ("Live: " + str(text or ""))[:200], self.antenna))
                fresh.append({"call": call, "grid": grid, "mode": typ, "snr": snr, "f": fq})
            _heard_timer()
        if fresh and ON_CALLS[0]:
            try:
                ON_CALLS[0](fresh, band, t)
            except Exception as e:
                _log_heard_error(e)

    # ---------------- CW / RTTY (Abschnitte) und SSTV (wachsendes Bild)
    def _block_feed(self, t, x):
        if self.active == "wefax":
            return self._fax_feed(t, x)
        self._blk.append(x)
        self._blk_n += len(x)
        if self.active == "navtex":
            while self._blk_n > RATE * 60 and len(self._blk) > 1:
                self._blk_n -= len(self._blk.pop(0))
            if t - getattr(self, "_nav_last", 0) >= 10 and not self._busy and self._blk_n >= RATE * 10:
                self._nav_last = t
                self._busy = True
                self._bg(self._navtex_run, np.concatenate(self._blk), t)
            return
        if self.active == "rtty":
            return self._rtty_feed(t, x)
        if self.active == "sstv":
            # 1.8.199: alle 15 s nur der neue Ton an den fortlaufenden Dekoder (sstv_stream) – vorher wurden jedes Mal
            # die letzten 150 s komplett neu ausgewertet (je Lauf ~90 MB, und Bilder über 150 s blieben unvollständig)
            if t - self._sstv_last >= 15 and not self._busy:
                self._sstv_last = t
                a = np.concatenate(self._blk)
                self._blk, self._blk_n = [], 0
                self._busy = True
                self._bg(self._sstv_run, a, t)
            elif self._blk_n > RATE * 120:                           # Dekoder hängt: Ton verwerfen, neu anfangen
                self._blk, self._blk_n, self._sstv, self._sstv_img = [], 0, None, None
            return
        if self._blk_n < RATE * 8 or self._busy:
            if self._blk_n > RATE * 30:                               # Dekoder zu langsam: ältestes verwerfen
                self._blk, self._blk_n = self._blk[-50:], sum(len(b) for b in self._blk[-50:])
            return
        a = np.concatenate(self._blk)
        cut = len(a)
        if self.active == "cw":
            # an einer Pause schneiden (zwischen Wörtern), damit kein Zeichen zerteilt wird; Rest bleibt
            k = int(RATE * 0.02)
            env = np.abs(a[: len(a) // k * k]).reshape(-1, k).max(axis=1)
            thr = 0.2 * float(np.percentile(env, 95))
            quiet = env < thr
            best = None
            i = len(quiet) - 1
            while i > int(5 / 0.02):
                if quiet[i]:
                    j = i
                    while j > 0 and quiet[j - 1]:
                        j -= 1
                    if (i - j + 1) * 0.02 >= 0.25:
                        best = (i + j) // 2
                        break
                    i = j - 1
                else:
                    i -= 1
            if best is not None:
                cut = best * k
        rest = a[cut:]
        self._blk, self._blk_n = ([rest], len(rest)) if len(rest) else ([], 0)
        self._busy = True
        self._bg(self._text_run, a[:cut], self.active)

    def _rtty_feed(self, t, x):
        """RTTY fortlaufend (1.8.159): 0,5-s-Stücke in den Dekoder mit Gedächtnis (bin/rtty_stream.py). Der Text
        läuft in einen Eintrag; ein neuer beginnt nach einer Pause im Signal, nach 60 s ohne neue Zeichen
        (Dauerträger zwischen zwei Berichten) oder wenn der Eintrag zu lang wird."""
        R = self._rt
        self._blk = []
        self._blk_n = 0
        R["acc"].append(x)
        if sum(len(v) for v in R["acc"]) < RATE // 2:
            return
        a = np.concatenate(R["acc"]).astype(np.float64)
        R["acc"] = []
        try:
            evs = R["dec"].feed(R["down"].feed(a))
        except Exception as e:
            self.note = f"RTTY-Dekoder: {type(e).__name__}: {e}"
            return
        for kind, val in evs:
            if kind == "start":
                R["seq"], R["detail"] = None, val
            elif kind == "end":
                R["seq"] = None
            elif kind == "text":
                if R["seq"] is not None and t - R["last"] > 60:
                    R["seq"] = None
                R["last"] = t
                done = False
                with self.lock:
                    ev = next((e for e in self.events if e["seq"] == R["seq"]), None) if R["seq"] is not None else None
                    if ev and len(ev["text"]) < 4000:
                        ev.update(text=ev["text"] + val, t=time.time())
                        self._touch(ev)
                        done = True
                if not done:
                    self._add("RTTY", val.lstrip("\n"), detail=R.get("detail") or "")
                    R["seq"] = self.seq

    def _text_run(self, a, kind):
        try:
            from scipy.signal import resample_poly, hilbert
            import decode_recordings as DR
            r = 8000
            y = resample_poly(a.astype(np.float64), 1, 3)
            if np.max(np.abs(y)) < 1e-4:
                return
            n = np.arange(len(y)) / r
            if kind == "cw":                                          # stärkster Ton 300–1200 Hz -> 0 Hz
                S = np.abs(np.fft.rfft(y * np.hanning(len(y))))
                f = np.fft.rfftfreq(len(y), 1 / r)
                m = (f >= 300) & (f <= 1200)
                f0 = float(f[m][np.argmax(S[m])])
                res = DR.decode_cw(y * np.exp(-2j * np.pi * f0 * n), r)
            else:                                                     # RTTY: Durchlass um 1500 Hz -> 0 Hz
                z = hilbert(y) * np.exp(-2j * np.pi * 1500.0 * n)
                env = np.convolve(np.abs(z), np.ones(160) / 160, mode="same")
                on = np.flatnonzero(env > 0.3 * float(np.percentile(env, 95)))
                if len(on) < r:                                       # weniger als 1 s Signal
                    return
                z = z[max(0, on[0] - 80):on[-1] + 80]                 # nur der Teil mit Signal (sonst Zeichensalat)
                res = DR.decode_rtty(z, r)
            if res and res.get("text") and int(res.get("confidence", 100)) >= 60:   # Rauschen ergibt „??H??“
                self._add(res["type"], res["text"], detail=res.get("detail"))
        except Exception as e:
            self.note = f"{kind.upper()}-Dekoder: {type(e).__name__}: {e}"
        finally:
            self._busy = False

    def _navtex_run(self, a, t):
        """Die letzten 60 s dekodieren: der laufende Text als ein Eintrag (wird aufgefrischt), jede vollständige
        Meldung (ZCZC … NNNN) als eigener Eintrag."""
        try:
            from scipy.signal import resample_poly, hilbert
            import navtex as NX
            y = resample_poly(a.astype(np.float64), 1, 3)
            r = 8000
            z = hilbert(y) * np.exp(-2j * np.pi * 1500.0 * np.arange(len(y)) / r)
            res = NX.decode(z, r)
            if not res or not res["text"]:
                return
            st = self._nav
            for m in res["messages"]:
                key = (m["header"], m["body"][:80])
                if key in st["seen"]:
                    continue
                st["seen"].add(key)
                subj = m.get("subject_de") or m.get("subject_name") or ""
                self._add("NAVTEX", m["body"], detail=f"{m['header']} · {subj}" + (f" · Sender {m['station']}" if m.get("station") else ""))
            tail = res["text"][-600:]
            ev = None
            with self.lock:
                if st["seq"] is not None:
                    ev = next((e for e in self.events if e["seq"] == st["seq"]), None)
                if ev:
                    ev.update(text=tail, detail=f"laufend · Qualität {res['quality']} %", t=time.time())
                    self._touch(ev)
            if not ev:
                self._add("NAVTEX", tail, detail=f"laufend · Qualität {res['quality']} %")
                st["seq"] = self.seq
        except Exception as e:
            self.note = f"NAVTEX-Dekoder: {type(e).__name__}: {e}"
        finally:
            self._busy = False

    def _fax_feed(self, t, x):
        """Wetterfax läuft fortlaufend mit (0,5-s-Stücke, 8 kHz); alle 10 s das Bild speichern und den Eintrag
        auffrischen, ab einem Startton ein neues Bild."""
        from scipy.signal import resample_poly
        F = self._fax
        F["acc"].append(x)
        if sum(len(v) for v in F["acc"]) < RATE // 2:
            return
        a = np.concatenate(F["acc"]).astype(np.float64)
        F["acc"] = []
        evs = F["dec"].feed(resample_poly(a, 1, 3).astype(np.float32))
        if "start" in evs:
            F["img"], F["seq"], F["t0"] = None, None, t
        if (t - F["saved"] >= 10 or "stop" in evs) and F["dec"].lines:
            F["saved"] = t
            try:
                import wefax as WF
                if F["img"] is None:
                    F["img"] = f"live_wefax_{time.strftime('%Y%m%d_%H%M%S', time.gmtime(t))}.png"
                    if F.get("t0") is None:
                        F["t0"] = t
                REPORTS.mkdir(parents=True, exist_ok=True)
                WF.save_png(F["dec"].image(), REPORTS / F["img"])
                n = len(F["dec"].lines)
                ov = self.overload(F.get("t0") or t, t)       # während des Bildes übersteuert? (1.8.224)
                import liveimages as LI                      # Beschreibung für „Bilder aus Live“
                LI.write_meta(REPORTS / F["img"], kind="wefax", freq_hz=int(self.freq_hz), mode=self.mode, lines=n,
                              done="stop" in evs, antenna=self.antenna, **({"overload": ov} if ov else {}))
                text = (f"Wetterfax · {n} Zeilen ({n // 2 // 60} min {n // 2 % 60} s)" + (" · fertig" if "stop" in evs else "")
                        + self.overload_text(ov))
                img = f"/files/{F['img']}?v={int(t)}"
                ev = None
                with self.lock:
                    if F["seq"] is not None:
                        ev = next((e for e in self.events if e["seq"] == F["seq"]), None)
                    if ev:
                        ev.update(text=text, img=img, t=time.time())
                        self._touch(ev)
                if not ev:
                    self._add("WEFAX", text, img=img)
                    F["seq"] = self.seq
            except Exception as e:
                self.note = f"Wetterfax: {type(e).__name__}: {e}"

    def _publish(self, png, im, start):
        """Live-SSTV-Bild vormerken – es wächst noch: erst hochladen, wenn es 90 s unverändert ist."""
        try:
            import publish as PUB
            if not PUB.cfg().get("enabled"):
                return
            rows = [["Frequenz", f"{self.freq_hz / 1e6:.4f} MHz"], ["Betriebsart", str(self.mode).upper()],
                    ["Empfang", "Live (im Dashboard eingestellt)"], ["Antenne", self.antenna]]
            meta = PUB.build(f"Live {self.freq_hz / 1e6:.3f} MHz", start, im, [{"title": "Empfang", "rows": [r for r in rows if r[1]]}],
                             {"kind": "live", "freq_hz": int(self.freq_hz)})
            PUB.enqueue(png, meta, settle_s=90)
        except Exception:
            pass

    def _sstv_run(self, a, t):
        """Neuen Ton (seit dem letzten Lauf) an den fortlaufenden Dekoder; jedes geänderte Bild zeigen (1.8.199)."""
        try:
            import sstv_stream as SS
            st = self._sstv = self._sstv or SS.SstvStream(RATE)
            for im in st.feed(a):
                self._sstv_show(im, t - (st.n - im["start_abs"]) / RATE, t)
            self._fsk_check(a, t)
        except Exception as e:
            self.note = f"SSTV-Dekoder: {type(e).__name__}: {e}"
        finally:
            self._busy = False

    def _fsk_check(self, a, t):
        """FSK-ID nach dem Bild (1.8.227): das Rufzeichen, das MMSSTV/QSSTV digital hinter das Bild hängen. Gesucht wird
        im neuen Ton samt den letzten 4 s davor (die ID kann über die Grenze zweier Läufe gehen). Es gehört zum zuletzt
        gezeigten Bild, wenn das höchstens 5 min alt ist – bestätigen muss man es trotzdem (Gegenstation kann sich
        vertippt haben oder ein anderer sendete)."""
        import fskid
        tail = getattr(self, "_fsk_tail", None)
        x = np.concatenate([tail, a]) if tail is not None and len(tail) else a
        self._fsk_tail = a[-RATE * 4:]
        if not self._sstv_img or t - self._sstv_img[3] > 300:
            return
        call = fskid.decode(x, RATE)
        if not call or getattr(self, "_sstv_fsk", (None, None)) == (self._sstv_img[0], call):
            return
        self._sstv_fsk = (self._sstv_img[0], call)
        import liveimages as LI
        name = self._sstv_img[1]
        md = LI._meta(REPORTS / name)
        if md:
            md["fsk_call"] = call
            LI.write_meta(REPORTS / name, **md)
        with self.lock:
            ev = next((e for e in self.events if e["seq"] == self._sstv_img[2]), None)
            if ev and "FSK-ID" not in ev.get("text", ""):
                ev.update(text=ev["text"] + f" · FSK-ID {call}", t=time.time())
                self._touch(ev)
        try:
            from applog import log
            log("INFO", "live", "sstv_fskid", call=call, image=name, freq_hz=int(self.freq_hz))
        except Exception:
            pass

    def _sstv_show(self, im, start, t):
        """Ein (wachsendes) Bild speichern, für die Webseite vormerken und als Ereignis zeigen bzw. auffrischen."""
        import sstv_decode as SD
        # dasselbe Bild erkennt man an seinem Anfang im Ton (Abtastwert) – die Uhrzeit verschiebt sich, wenn
        # einmal Ton fehlt (Dekoder hinkte); Name und Zeit bleiben die der ersten Anzeige (1.8.199)
        if not self._sstv_img or self._sstv_img[0] != im["start_abs"]:  # neues Bild
            name = f"live_sstv_{time.strftime('%Y%m%d_%H%M%S', time.gmtime(start))}.png"
            self._sstv_img = (im["start_abs"], name, None, start)
        name, start = self._sstv_img[1], self._sstv_img[3]
        REPORTS.mkdir(parents=True, exist_ok=True)
        SD.save_png(im["image"], REPORTS / name)
        import liveimages as LI                          # Beschreibung für „Bilder aus Live“
        ov = self.overload(start, t)                     # während des Bildes übersteuert? (1.8.224)
        fsk = getattr(self, "_sstv_fsk", (None, None))
        extra = dict({"overload": ov} if ov else {}, **({"fsk_call": fsk[1]} if fsk[0] == im["start_abs"] else {}))
        LI.write_meta(REPORTS / name, kind="sstv", freq_hz=int(self.freq_hz), mode=self.mode, image_mode=im.get("mode"),
                      complete=round(float(im.get("complete") or 0), 3), start=start, antenna=self.antenna, **extra)
        self._publish(REPORTS / name, im, start)
        text, img = f"{im['mode']} – {round(im['complete'] * 100)} % der Zeilen{self.overload_text(ov)}", f"/files/{name}?v={int(t)}"
        ev = None
        with self.lock:
            if self._sstv_img[2] is not None:                      # dasselbe Bild: Eintrag auffrischen
                ev = next((e for e in self.events if e["seq"] == self._sstv_img[2]), None)
            if ev:
                ev.update(text=text, img=img, t=time.time())
                self._touch(ev)
        if not ev:
            self._add("SSTV", text, img=img)
            self._sstv_img = (self._sstv_img[0], name, self.seq, start)

    # ---------------- FT8 / FT4
    def _ft8_feed(self, t_end, x):
        self._ring.append((t_end, x))
        self._ring_n += len(x)
        if self.view is not None:
            try:
                self.view.audio(t_end, x)                         # Wasserfall der FT8-Ansicht
            except Exception:
                pass
        while self._ring_n > RATE * 20 and self._ring:            # 20 s reichen für einen Takt
            self._ring_n -= len(self._ring.popleft()[1])
        self._ft8_tick(t_end)

    def _ft8_tick(self, now):
        if self.active not in ("ft8", "ft4") or not self._ring:
            return
        import ft8_watch as FW
        slot = FW.SLOT_S[self.active]
        if self._next_slot is None:
            self._next_slot = math.ceil(now / slot) * slot             # erster voller Takt
            return
        T = self._next_slot
        if now < T + slot + 0.4:                                      # Takt noch nicht ganz im Puffer
            return
        self._next_slot = T + slot
        # Abtastwerte des Takts aus dem Puffer: jeder Block endet zu seiner Ankunftszeit
        parts = []
        for t_end, x in self._ring:
            t0 = t_end - len(x) / RATE
            if t_end <= T or t0 >= T + slot:
                continue
            a = max(0, int(round((T - t0) * RATE)))
            b = min(len(x), int(round((T + slot - t0) * RATE)))
            parts.append(x[a:b])
        if not parts:
            return
        audio = np.concatenate(parts)
        if len(audio) < 0.8 * slot * RATE:
            return                                                    # Lücke (Neustart, Abstimmen)
        if not getattr(self, "_decoder", None) or not self._decoder.exists():
            return
        proto, dial = self.active, self.freq_hz
        from scipy.signal import resample_poly
        self._bg(self._ft8_run, resample_poly(audio, 1, 2).astype(np.float32), proto, T, dial)

    def _ft8_run(self, audio12, proto, T, dial):
        import ft8_watch as FW
        view, t0 = self.view, time.monotonic()
        try:
            msgs = FW.decode(audio12, proto, self._decoder)
        except Exception as e:
            self.note = f"{proto.upper()}-Dekoder: {e}"
            return
        self._ft8_out(msgs, proto, T, dial)
        if view is None:
            return
        view.add(T, msgs, took=time.monotonic() - t0)
        import jt9dec as JT                                       # zweiter Dekoder nur in der FT8-Ansicht (1.8.294)
        t0 = time.monotonic()
        more = JT.decode(audio12, proto)
        if more is None:
            return
        more = JT.extra(msgs, more)
        view.add(T, more, second=True, took=time.monotonic() - t0)
        if more:
            self._ft8_out(more, proto, T, dial, len(msgs))

    def _ft8_out(self, msgs, proto, T, dial, before=0):
        """Meldungen eines Takts ausgeben: Ereignisse, Netz (WSJT-X-Protokoll), Stationsliste, PSK Reporter."""
        stamp = time.strftime("%H:%M:%S", time.gmtime(T))
        try:                                                          # Band abgehört – Bandöffnungs-Meldung (1.8.210)
            import bandopen as BO
            BO.observe(band_of(dial), T)
        except Exception:
            pass
        for m in sorted(msgs, key=lambda m: -m["snr"]):
            self._add(proto.upper(), m["text"], snr=round(m["snr"]), audio_hz=m["audio_hz"], slot=stamp,
                      rf_hz=dial + m["audio_hz"])
        try:                                                          # im Netz bereitstellen (WSJT-X-Protokoll)
            import wsjtx_udp as WX
            WX.publish(dial, proto.upper(), T, msgs)
        except Exception:
            pass
        try:                                                          # Stationsliste und PSK Reporter
            import stations as ST
            self._heard([(c, g, sn, txt, proto.upper(), dial + (ah or 0))
                         for c, g, sn, txt, ah in ST.ft8_senders(msgs)], T)
        except Exception:
            pass
        if not msgs:
            self.note = f"{proto.upper()} Takt {stamp} UTC: keine Dekodierung"
        else:
            self.note = f"{proto.upper()} Takt {stamp} UTC: {before + len(msgs)} Nachrichten"
