#!/usr/bin/env python3
"""Dekodieren schon während des Satelliten-Überflugs (1.8.185) – zum Zuschauen auf der Übersicht.

Je FM-Kanal mit APRS oder SSTV bekommt der Ton (24 kHz), den sat_pass ohnehin erzeugt, einen Begleiter:

  APRS  multimon-ng läuft während des ganzen Überflugs mit (wie bei Live); jedes Paket erscheint sofort.
  SSTV  der Ton der letzten 150 s liegt im Speicher. Alle 30 s wird geprüft, ob das Band 1100–2400 Hz belegt
        ist; dann dekodiert ein eigener, niedrig priorisierter Prozess (nice 15) eine Vorschau – das Bild wächst
        mit. Ein eigener Prozess, damit die Aufnahme (Mischer, Doppler) nie auf die Dekodierung warten muss.

Alles liegt nur im RAM-Ordner (rundir): pass_live.json und die Vorschaubilder. Auf die Speicherkarte schreibt das
nichts. Die gründliche Auswertung nach dem Überflug (Treffer, Bilder, Webseite) bleibt wie bisher – sie liefert
das Endergebnis, die Vorschau hier ist nur zum Zuschauen.
"""
import collections
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rundir as _RD                                       # noqa: E402

BASE = Path(__file__).resolve().parent.parent
RATE = 24000
STATE = _RD.path("pass_live.json")
SSTV_EVERY_S = 30
SSTV_KEEP_S = 150
MAX_EVENTS = 60

_lock = threading.Lock()
_state = {"active": False, "sat": "", "started": 0, "ended": None, "events": [], "images": {}, "seq": 0}
_last_write = [0.0]


def _write(force=False):
    """Zustand in den RAM-Ordner – höchstens einmal je Sekunde (außer am Anfang und Ende)."""
    now = time.time()
    if not force and now - _last_write[0] < 1.0:
        return
    _last_write[0] = now
    try:
        p = Path(STATE)
        tmp = p.with_suffix(".tmp")
        with _lock:
            tmp.write_text(json.dumps(_state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def begin(sat_name):
    with _lock:
        _state.update(active=True, sat=sat_name, started=time.time(), ended=None, events=[], images={}, seq=0)
    for old in Path(STATE).parent.glob("pass_sstv_*.png"):
        old.unlink(missing_ok=True)
    _write(force=True)


def end():
    with _lock:
        _state.update(active=False, ended=time.time())
    _write(force=True)


def add(kind, text, ch=""):
    with _lock:
        _state["seq"] += 1
        _state["events"].insert(0, {"seq": _state["seq"], "t": time.time(), "type": kind, "text": text[:400], "ch": ch})
        del _state["events"][MAX_EVENTS:]
    _write()


def read():
    try:
        return json.loads(Path(STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class PassLive:
    """Begleiter eines FM-Kanals: feed() bekommt den Ton (float, 24 kHz) Block für Block."""

    def __init__(self, ch_id, label, aprs=False, sstv=False):
        self.ch, self.label = ch_id, label
        self.mm = None
        self.buf = collections.deque()
        self.buf_n = 0
        self.sstv = sstv
        self.fed = 0                                        # Takt nach dem Ton, nicht nach der Uhr (auch im Test)
        self.next_sstv = SSTV_EVERY_S * RATE
        self.proc = None
        self.img_started = False
        if aprs:
            self._start_mm()

    # ---------------- APRS (multimon-ng, wie bei Live)
    def _start_mm(self):
        mm = shutil.which("multimon-ng")
        if not mm:
            return
        try:
            self.mm = subprocess.Popen([mm, "-t", "raw", "-q", "-a", "AFSK1200", "-A", "-"], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        except Exception:
            self.mm = None
            return
        from live_decode import StreamResampler
        self.rs = StreamResampler(RATE, 22050)
        threading.Thread(target=self._mm_read, args=(self.mm,), daemon=True).start()

    def _mm_read(self, p):
        from sat_pass import aprs_tnc2
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode(errors="replace").strip()
            if line.startswith("APRS:"):
                add("APRS", aprs_tnc2(line[5:].strip()), self.label)

    def feed(self, a):
        if self.mm and self.mm.poll() is None:
            y = np.clip(self.rs(a) * 0.9, -1, 1)
            try:
                self.mm.stdin.write((y * 32767).astype("<i2").tobytes())
            except Exception:
                self.mm = None
        if self.sstv:
            self.buf.append(a.astype(np.float32))
            self.buf_n += len(a)
            while self.buf_n - len(self.buf[0]) > SSTV_KEEP_S * RATE:
                self.buf_n -= len(self.buf.popleft())
            self.fed += len(a)
            if self.fed >= self.next_sstv:
                self.next_sstv = self.fed + SSTV_EVERY_S * RATE
                self._sstv_check()

    # ---------------- SSTV-Vorschau in einem eigenen Prozess
    def _sstv_check(self):
        if self.proc and self.proc.poll() is None:
            return                                          # die letzte Vorschau rechnet noch
        if self.proc:
            self._sstv_result()
        a = np.concatenate(list(self.buf)) if self.buf else np.zeros(0, np.float32)
        if len(a) < RATE * 20:
            return
        band = a[-RATE * 15:]
        S = np.abs(np.fft.rfft(band * np.hanning(len(band)))) ** 2
        f = np.fft.rfftfreq(len(band), 1 / RATE)
        share = float(S[(f >= 1100) & (f <= 2400)].sum() / max(S[(f >= 200) & (f <= 4000)].sum(), 1e-12))
        if share < 0.55 and not self.img_started:
            return                                          # kein SSTV-Ton: nichts rechnen
        d = Path(STATE).parent
        wav, png = d / f"pass_sstv_{self.ch}.wav", d / f"pass_sstv_{self.ch}.png"
        try:
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes((np.clip(a / max(1e-6, float(np.max(np.abs(a)))), -1, 1) * 30000).astype("<i2").tobytes())
            self.proc = subprocess.Popen(["nice", "-n", "15", sys.executable, str(BASE / "bin" / "sstv_decode.py"), "--preview",
                                          str(wav), str(png)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except Exception:
            self.proc = None

    def _sstv_result(self):
        p, self.proc = self.proc, None
        try:
            out = p.stdout.read() if p.stdout else ""
            r = json.loads(out.strip().splitlines()[-1]) if out.strip() else None
        except Exception:
            r = None
        if not r:
            return
        self.img_started = True
        with _lock:
            _state["images"][self.ch] = {"t": time.time(), "mode": r.get("mode"), "complete": r.get("complete"),
                                         "label": self.label, "file": f"pass_sstv_{self.ch}.png"}
            _state["seq"] += 1
        _write(force=True)

    def close(self):
        if self.mm:
            try:
                self.mm.stdin.close()
                self.mm.wait(timeout=3)
            except Exception:
                try:
                    self.mm.kill()
                except Exception:
                    pass
            self.mm = None
        if self.proc:
            try:
                self.proc.wait(timeout=float(os.environ.get("HSP_PASS_LIVE_WAIT", "5")))   # kurz – der Stick soll frei werden
                self._sstv_result()
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        (Path(STATE).parent / f"pass_sstv_{self.ch}.wav").unlink(missing_ok=True)
        self.buf.clear()
