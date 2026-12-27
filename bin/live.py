#!/usr/bin/env python3
"""
Live-Empfang (Betriebsmodus 2): Frequenz waehlen, sofort mithoeren, durchkurbeln,
Kanal-Suchlauf. Audio wird als PCM-Strom an den Browser geschickt.

RTL-SDR: rtl_fm uebernimmt Demodulation (fm/wbfm/am/usb/lsb), Suchlauf per
kurzer rtl_sdr-Weitbandaufnahme + Kanal-Pegel.
PMSDR:   FIFO-Abstimmung + arecord, Demodulation in Python (zustandsbehaftet,
         ohne Blockgrenzen-Knacken).
"""
import collections
import json
import math
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
from scipy.signal import butter, ellip, sosfilt, sosfilt_zi

BASE = Path(__file__).resolve().parent.parent
LIVE_LOCK = BASE / "data" / "live.lock"
_OVERLOAD = {"said": 0.0, "active": False, "last": 0.0}   # Hinweis „massiv übersteuert“ über alle Sitzungen (1.8.224)
# Wache gegen hängenden Empfang (1.8.235): liefert der Empfänger so lange nichts, wird sein Programm (rtl_sdr bzw.
# arecord) neu gestartet; ab dem dritten Versuch hintereinander mit Pause und Hinweis; so lange wieder Daten: vorbei
STALL_S, STALL_WAIT_S, STALL_NOTICE_N, STALL_OK_S, STALL_LOG_GAP_S = 5.0, 30.0, 3, 30.0, 600.0
# 1.8.237: hilft der Neustart nicht, hängt der Stick am USB – ab dem 2. Versuch hintereinander wird er am USB
# zurückgesetzt (wie Ab- und Anstecken), danach höchstens alle 10 min wieder
STALL_RESET_N, STALL_RESET_GAP_S, STALL_RESET_SETTLE_S = 2, 600.0, 2.0
STALL_NAME = {"rtlsdr": "Stick", "trx": "Soundkarte des Funkgeräts"}        # sonst „PMSDR“
OUT_RATE = 24000          # Audio zum Browser (s16le mono)
TCP_SETTLE_S = 0.6        # rtl_tcp: so lange nach dem Umstimmen Daten verwerfen (Puffer, noch alte Frequenz)



def busy_threads(skip=None, limit=12):
    """Wo ist jeder Faden gerade? Je Faden die innerste Stelle in bin/ (Datei:Zeile Funktion) – für die Aufklärung
    von Tonaussetzern (1.8.213, wie mem_jump im Webserver)."""
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for tid, fr in sys._current_frames().items():
        if tid == skip:
            continue
        spot = None
        while fr is not None:
            if fr.f_code.co_filename.startswith(here):
                spot = f"{os.path.basename(fr.f_code.co_filename)}:{fr.f_lineno} {fr.f_code.co_name}"
                break
            fr = fr.f_back
        if spot and not spot.endswith((" serve_forever", " _gap_watch")):
            out.append(f"{names.get(tid, '?')}: {spot}")
    return sorted(out)[:limit]


def _sysload():
    """Last des Systems: 1-min-Mittel und laufende Prozesse (/proc/loadavg, z. B. „1.25 3/412“)."""
    try:
        with open("/proc/loadavg", encoding="ascii") as f:
            a = f.read().split()
        return f"{a[0]} {a[3]}"
    except (OSError, IndexError):
        return None

def overload_clear(note):
    """Hinweis „Eingang massiv übersteuert“ wegnehmen (die Stundengrenze für den nächsten bleibt)."""
    _OVERLOAD["active"] = False
    try:
        import notices as NT
        NT.clear("live_overload", note)
    except Exception:
        pass


class LiveSession:
    def __init__(self, cfg, device, freq_hz, mode, squelch_db=0.0, scan=None, on_status=None):
        self.cfg = cfg
        self.device = device
        self.freq_hz = int(freq_hz)
        self.mode = mode
        self.squelch_db = float(squelch_db)
        self.scan = scan            # None oder dict(name, channels_hz, hold_s)
        self.subscribers = []
        self.lock = threading.Lock()
        self.running = False
        self.proc = None
        self.level_db = -120.0
        self.active_hz = self.freq_hz
        self.wf = {"seq": 0, "row": [], "center_hz": 0, "span_hz": 0}     # letzte Wasserfall-Zeile
        self.rds = None                                                   # RDS des UKW-Senders (Live)
        self._agc_gain = 29.7                                             # eigene Regelung bei „automatisch“
        self._agc_hold = 0.0
        self._wf_tuned = 0
        self.status_text = "bereit"
        self.thread = None
        # Wache (1.8.235): _data_wait = es sollen gerade Daten kommen; _data_t = letzte Daten; beat_t = letzter Block
        # an Dekoder und Browser (für die Dauerwache im Webserver)
        self._data_wait, self._data_t, self._flow_since = False, 0.0, None
        self._stall = {"n": 0, "since": None, "logged": 0.0, "killed": False, "noticed": False}
        self.beat_t = self.t_started = time.time()
        # rtl_tcp (1.8.264): Frequenzpool und Hintergrund-Suche stimmen den Stick um, ohne ihn neu zu öffnen
        self.use_tcp = False                   # nächster Start des Sticks über rtl_tcp
        self._retune_want = None               # (Frequenz, Betriebsart) – übernimmt die laufende Schleife
        self.tcp_tunes = 0                     # so oft ohne Neustart umgestimmt
        self.pmsdr = None
        self._pm_center = None                 # Mitte des aktuellen PMSDR-Fensters (für schnelles Abstimmen)
        self.restart_wanted = threading.Event()
        self.keep_alive = False                # Dauerwache: ohne Browser weiterlaufen (nur Dekoder)
        self.watch_until = 0.0                 # Dauerwache endet um (Unixzeit, 0 = ohne Ende)
        self.recent = collections.deque(maxlen=160)   # letzte ~16 s Ton (Zeit, Block, Frequenz) – Frequenzpool (1.8.228)
        # 1.8.229: jeder Empfänger einzeln belegt – live.lock heißt „Live hat einen Stick bzw. die PMSDR“ (Scans und
        # Überflüge warten darauf); Live über das Funkgerät belegt keinen davon, die Hintergrund-Suche hat eigene
        self.lock_path = LIVE_LOCK.with_name("live_trx.lock") if device == "trx" else LIVE_LOCK
        import live_decode
        self.dec = live_decode.LiveDecoders()          # FT8/FT4, APRS/Packet, POCSAG, Mitschnitt

    # ---------------- Abonnenten (HTTP-Streams)
    def subscribe(self):
        # höchstens ~1 s Ton puffern (Blöcke à 0,1 s bzw. 20 ms): lieber ein Stück verlieren als
        # hinterherhinken – sonst hört man jede Abstimmung erst Sekunden später
        q = queue.Queue(maxsize=12 if self.device != "rtlsdr" else 50)
        with self.lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def _publish(self, pcm_bytes):
        self.beat_t = time.time()
        self._beat = getattr(self, "_beat", 0) + 1
        if self._beat % 200 == 0:          # Heartbeat fuer scheduler/scan-now
            try:
                os.utime(self.lock_path)
            except Exception:
                pass
        self.recent.append((time.time(), pcm_bytes, int(getattr(self, "active_hz", None) or self.freq_hz)))
        try:
            self.dec.scanning = bool(self.scan)          # Suchlauf/Kanalliste: Mitschnitt bleibt eine Datei (1.8.215)
            self.dec.feed(pcm_bytes, getattr(self, "active_hz", None) or self.freq_hz, self.mode)
        except Exception:
            pass
        with self.lock:
            subs = list(self.subscribers)
        for q in subs:
            try:
                q.put_nowait(pcm_bytes)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(pcm_bytes)
                except Exception:
                    pass

    def audio_since(self, t0, freq_hz=None, tol_hz=500):
        """Ton (24 kHz, float32) ab Zeitpunkt t0, nur Blöcke dieser Frequenz – für die SSTV-Erkennung des Pools."""
        blocks = [b for t, b, f in list(self.recent)
                  if t - len(b) / 2 / 24000 >= t0 and (freq_hz is None or abs(f - freq_hz) <= tol_hz)]
        if not blocks:
            return np.zeros(0, np.float32)
        return np.frombuffer(b"".join(blocks), dtype="<i2").astype(np.float32) / 32768.0

    def _wf_row(self, z, rate, rf_center, span_hz, bins=256):
        """Eine Wasserfall-Zeile: Leistungsspektrum um rf_center (±span/2), 0–255 skaliert."""
        n = 4096 if len(z) >= 4096 else 1 << int(np.log2(max(256, len(z))))
        seg = z[-n:] * np.hanning(n)
        P = np.abs(np.fft.fftshift(np.fft.fft(seg))) ** 2
        f = np.fft.fftshift(np.fft.fftfreq(n, 1.0 / rate))
        m = np.abs(f - (rf_center - self._wf_tuned)) <= span_hz / 2
        if m.sum() < 8:
            return
        p = 10 * np.log10(P[m] + 1e-12)
        p = np.interp(np.linspace(0, len(p) - 1, bins), np.arange(len(p)), p)
        lo = float(np.percentile(p, 20))                     # Rauschen unten, 50 dB Bereich
        row = np.clip((p - lo + 5) / 50 * 255, 0, 255).astype(int).tolist()
        self.wf = {"seq": self.wf["seq"] + 1, "row": row, "center_hz": int(rf_center), "span_hz": int(span_hz)}

    def _level(self, pcm_bytes):
        a = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float64) / 32768.0
        if len(a):
            self.level_db = float(20 * np.log10(np.sqrt(np.mean(a * a)) + 1e-9))

    # ---------------- Steuerung
    def start(self):
        self.running = True
        self.beat_t = self.t_started = time.time()
        self.lock_path.write_text(str(os.getpid()))
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        threading.Thread(target=self._gap_watch, daemon=True, name="live-gapwatch").start()

    # Tonaussetzer aufklären (1.8.213): bleibt das Lesen vom Stick länger als 0,25 s stehen, wird – während es steht –
    # festgehalten, wo jeder Faden des Webservers gerade ist; der Protokolleintrag „live_gap“ nimmt das mit. Steht der
    # Lesefaden selbst beim Lesen, lieferte der Stick nichts; steht er woanders oder rechnet ein anderer Faden, liegt es
    # am Webserver. Dazu die Last des Systems. Kostet nichts: ein Blick alle 0,1 s.
    def _gap_watch(self):
        seen = None
        while self.running:
            time.sleep(0.1)
            try:
                self._stall_check(time.time())
            except Exception:
                pass
            tr = getattr(self, "_t_read", None)
            if not getattr(self, "_reading", False) or tr is None or tr == seen or time.time() - tr < 0.25:
                continue
            seen = tr
            try:
                self._gap_where = (tr, busy_threads(skip=threading.get_ident()), _sysload())
            except Exception:
                pass

    # ---------------- Wache gegen hängenden Empfang (1.8.235)
    # Der Stick hörte manchmal mitten im Betrieb auf zu liefern (rtl_sdr lief weiter, gab aber nichts aus) – bis zu
    # Stunden, bis er kurz vom USB verschwand oder jemand Live neu startete. Solange stand alles: kein Dekodieren,
    # der Frequenzpool schaltete nicht weiter (das Umstimmen wartet auf den nächsten Block). Jetzt: 5 s ohne Daten →
    # Programm des Empfängers beenden, die Hauptschleife startet es neu; ab dem 3. Versuch hintereinander 30 s Pause
    # dazwischen und ein Hinweis; 30 s lang wieder Daten → vorbei (Hinweis weg, Protokoll).
    def _data_begin(self):
        """Programm des Empfängers läuft an: ab jetzt sollen Daten kommen."""
        self._data_t, self._flow_since, self._data_wait = time.time(), None, True

    def _data_in(self):
        now = self._data_t = time.time()
        if self._flow_since is None:
            self._flow_since = now

    def _stall_name(self):
        return STALL_NAME.get(self.device, "PMSDR")

    def _stall_check(self, now):
        st = self._stall
        if self._data_wait and now - self._data_t > STALL_S:
            p = self.proc
            self._data_wait = False
            st["n"] += 1
            st["since"] = st["since"] or self._data_t
            st["killed"] = True
            secs = now - self._data_t
            self.status_text = f"{self._stall_name()} liefert seit {secs:.0f} s keine Daten – starte neu ({st['n']}. Versuch)"
            if st["n"] == 1 or now - st["logged"] >= STALL_LOG_GAP_S:
                st["logged"] = now
                self._stall_log("WARN", "live_stall", device=self.device, freq_hz=int(self.freq_hz), seconds=round(secs, 1),
                                attempt=st["n"])
            if st["n"] >= STALL_NOTICE_N and not st["noticed"]:
                st["noticed"] = True
                try:
                    import notices as NT
                    NT.raise_("live_stall", "warn", "live", f"{self._stall_name()} liefert keine Daten ({self.freq_hz / 1e6:.4f} MHz)",
                              f"Live startet den Empfang alle {STALL_WAIT_S:.0f} s neu. Solange wird nichts dekodiert, "
                              "und der Frequenzpool steht.",
                              fix=("Meist hängt der Stick am USB: direkt am Pi statt am Hub anstecken, kurzes Kabel mit "
                                   "Ferrit, Netzteil prüfen. Hilft das nicht, den Stick einmal kurz abziehen."
                                   if self.device == "rtlsdr" else
                                   "Kabel und Hub prüfen, das Gerät einmal kurz abziehen."), notify=False)
                except Exception:
                    pass
            if p is not None and p.poll() is None:
                try:
                    p.kill()                                # das Lesen kehrt zurück, die Hauptschleife startet neu
                except Exception:
                    pass
            return
        # 1.8.271: offener Hinweis einer früheren Sitzung (z. B. vor einem Neustart des Pools) – liefert dieser Empfänger
        # 30 s am Stück, ist er vorbei. Vorher räumte nur die Sitzung auf, die ihn ausgelöst hatte; er blieb tagelang stehen.
        if (not st["n"] and not getattr(self, "_stall_swept", False) and self._data_wait and self._flow_since
                and now - self._flow_since >= STALL_OK_S):
            self._stall_swept = True
            try:
                import notices as NT
                title = NT.active_title("live_stall") or ""
                if title.startswith(self._stall_name() + " liefert keine Daten"):
                    NT.clear("live_stall", "liefert wieder Daten")
            except Exception:
                pass
        if st["n"] and self._data_wait and self._flow_since and now - self._flow_since >= STALL_OK_S:
            self._stall_log("INFO", "live_stall_end", device=self.device, freq_hz=int(self.freq_hz), attempts=st["n"],
                            seconds=round(self._flow_since - st["since"]) if st["since"] else None, resets=st.get("resets") or None)
            if st["noticed"]:
                try:
                    import notices as NT
                    NT.clear("live_stall", "liefert wieder Daten")
                except Exception:
                    pass
            self._stall.update(n=0, since=None, logged=0.0, noticed=False, resets=0, reset_t=0.0)

    def _usb_reset(self):
        """Stick am USB neu anmelden lassen (USBDEVFS_RESET, wie Ab- und Anstecken; braucht dieselben Rechte wie
        rtl_sdr selbst). Bisher hing er dann, bis jemand ihn abzog oder den Pi neu startete."""
        st = self._stall
        st["reset_t"] = time.time()
        st["resets"] = st.get("resets", 0) + 1
        self.status_text = f"{self._stall_name()} liefert keine Daten – am USB zurückgesetzt, neuer Versuch"
        try:
            import devices as DV
            node = getattr(self, "_rtl_node", None)
            if not node:                                     # Haupt-Stick unbekannt: nur bei genau einem RTL-Stick
                import sticks as STK
                rtl = [d for d in STK.usb_scan() if d["kind"] == "rtl" and d.get("node")]
                node = rtl[0]["node"] if len(rtl) == 1 else None
            ok, how = DV.usb_reset_rtl(0, node=node) if node else (False, "Haupt-Stick nicht eindeutig – nichts zurückgesetzt")
        except Exception as e:
            ok, how = False, f"{type(e).__name__}: {e}"
        self._stall_log("WARN", "live_usb_reset", ok=bool(ok), attempt=st["n"], freq_hz=int(self.freq_hz),
                        node=how if ok else None, error=None if ok else str(how)[:160])
        if ok:
            end = time.time() + STALL_RESET_SETTLE_S                # der Stick meldet sich neu an
            while self.running and time.time() < end:
                time.sleep(0.1)

    @staticmethod
    def _stall_log(level, event, **kw):
        try:
            from applog import log as _alog
            _alog(level, "live", event, **kw)
        except Exception:
            pass

    def _stall_pause(self):
        """Nach einem Neustart wegen fehlender Daten: ab dem 2. Versuch den Stick am USB zurücksetzen (höchstens alle
        10 min), ab dem 3. Versuch 30 s warten (Umstimmen bricht ab)."""
        st = self._stall
        st["killed"] = False
        if self.device == "rtlsdr" and st["n"] >= STALL_RESET_N and time.time() - st.get("reset_t", 0.0) >= STALL_RESET_GAP_S:
            self._usb_reset()
        if st["n"] < STALL_NOTICE_N:
            return
        end = time.time() + STALL_WAIT_S
        while self.running and not self.restart_wanted.is_set() and time.time() < end:
            self.status_text = (f"{self._stall_name()} liefert keine Daten – nächster Versuch in "
                                f"{max(1, round(end - time.time()))} s ({st['n']} Versuche)")
            time.sleep(0.25)

    def stop(self):
        self.running = False
        self.restart_wanted.set()
        self._kill()
        if self._stall["noticed"]:
            self._stall["noticed"] = False
            try:
                import notices as NT
                NT.clear("live_stall", "Live beendet")
            except Exception:
                pass
        if self.thread:
            self.thread.join(timeout=5)
        if self.pmsdr:
            self.pmsdr.close()
        try:
            self.dec.stop()
        except Exception:
            pass
        if _OVERLOAD["active"]:
            overload_clear("Live beendet")
        self.lock_path.unlink(missing_ok=True)

    def _pm_in_window(self, f):
        """Liegt f im laufenden PMSDR-Fenster (abseits Rand und Gleichanteil)? Dann ohne Neustart abstimmen."""
        c = self._pm_center
        if c is None or not self.pmsdr:
            return False
        off = f - c
        return 1500 <= abs(off) <= self.pmsdr.rate / 2 - 4000

    def _tcp_live(self):
        import rtltcp as RT
        p = self.proc
        return isinstance(p, RT.RtlTcp) and p.poll() is None

    def tune(self, freq_hz=None, mode=None, squelch_db=None, gain=None, fast=False):
        # Verstärkung gibt es nur am Stick; unverändert mitgeschickt ist sie kein Grund für einen Neustart
        # (das Dashboard schickt sie bei jedem Abstimmen mit – dadurch startete die PMSDR jedes Mal neu)
        if self.device != "rtlsdr" or gain == getattr(self, "gain", None):
            gain = None
        # Stick, schnell (Frequenzpool, Hintergrund-Suche – 1.8.264): über rtl_tcp nur einen Befehl schicken, der Stick
        # bleibt offen. Neu gestartet wird, wenn sich Direktabtastung (Kurzwelle unter 24 MHz), UKW-Rundfunk (eigene
        # RDS-Kette), die Verstärkung oder ein Suchlauf ändern – oder rtl_tcp noch nicht läuft (dann ab jetzt damit).
        if self.device == "rtlsdr" and fast and self.running:
            import live_dsp as DSP
            f = int(freq_hz) if freq_hz is not None else self.freq_hz
            m = mode if mode is not None else self.mode
            below = f + DSP.TUNE_OFFSET < 24_000_000 and not getattr(self, "upconv", False)   # V4: kein Wechsel
            same_ds = below == bool(getattr(self, "direct", False))
            if (self._tcp_live() and same_ds and gain is None and not self.scan
                    and m != "wfm" and self.mode != "wfm"):
                self.freq_hz, self.mode = f, m
                if squelch_db is not None:
                    self.squelch_db = float(squelch_db)
                self._retune_want = (f, m)
                return
            self.use_tcp = True
        if self.device == "trx" and self.running:   # Funkgerät: per CAT umstimmen, die Soundkarte läuft weiter (1.8.227)
            if freq_hz is not None:
                self.freq_hz = int(freq_hz)
            if mode is not None:
                self.mode = mode
            if squelch_db is not None:
                self.squelch_db = float(squelch_db)
            self.scan = None
            self._trx_want = (self.freq_hz, self.mode)
            return
        # PMSDR: innerhalb des 48-kHz-Fensters nur die Ablage im Rechner ändern – sofort, ohne die
        # Soundkarte neu zu öffnen (vorher dauerte jeder Klick mehrere Sekunden)
        if (self.device != "rtlsdr" and self.running and gain is None
                and (not self.scan or self.scan.get("kind") == "seek")
                and (freq_hz is None or self._pm_in_window(int(freq_hz)))):
            self.scan = None                     # ein laufender Suchlauf endet hier (ohne Neustart)
            if freq_hz is not None:
                self.freq_hz = int(freq_hz)
            if mode is not None:
                self.mode = mode
            if squelch_db is not None:
                self.squelch_db = float(squelch_db)
            return
        if gain is not None:
            self.gain = gain
        if freq_hz is not None:
            # Richtung merken: das neue PMSDR-Fenster liegt dann in Abstimmrichtung vor der Frequenz
            self._pm_dir = 1 if int(freq_hz) >= self.freq_hz else -1
            self.freq_hz = int(freq_hz)
        if mode is not None:
            self.mode = mode
        if squelch_db is not None:
            self.squelch_db = float(squelch_db)
        self.scan = None
        self.restart_wanted.set()

    def start_scan(self, scan):
        self.scan = scan
        self.restart_wanted.set()

    def _kill(self):
        self._data_wait = False
        p = self.proc
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=2)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        self.proc = None

    def status(self, since=0, sid=None):
        return {
            "running": self.running, "device": self.device, "freq_hz": self.freq_hz,
            "active_hz": self.active_hz, "mode": self.mode, "squelch_db": self.squelch_db,
            "level_db": round(self.level_db, 1), "scan": self.scan["name"] if self.scan else None,
            "snr_db": getattr(self, "snr_db", None), "clip_pct": getattr(self, "clip_pct", None),
            "rds": self.rds if (self.mode == "wfm" and self.rds and self.rds.get("freq_hz") == self.active_hz) else None,
            "gain": self._rtl_gain() if self.device == "rtlsdr" else None,
            "direct": bool(getattr(self, "direct", False)),           # Kurzwelle per Direktabtastung
            "text": self.status_text, "listeners": len(self.subscribers), "rate": OUT_RATE,
            "decode": self.dec.status(since, sid) if getattr(self, "dec", None) else None,   # nur Neues (1.8.214)
            "watch": {"on": bool(self.keep_alive), "until": self.watch_until} if self.keep_alive else None,
            "stall": self._stall["n"] or None,           # Wache: so viele Neustarts ohne Daten hintereinander (1.8.235)
        }

    def _viewed(self):
        """FT8-Ansicht offen (oder bis vor KEEP_S)? Dann läuft Live ohne Zuhörer weiter (1.8.294)."""
        v = getattr(getattr(self, "dec", None), "view", None)
        if v is None:
            return False
        import ft8view
        return time.time() - v.seen < ft8view.KEEP_S

    # ---------------- Hauptschleife
    def _run(self):
        failures = 0
        idle_since = None
        try:
            while self.running:
                # Ohne Zuhoerer (Browser weg) nach 90 s von selbst beenden
                if not self.subscribers and not self.keep_alive and not self._viewed():
                    idle_since = idle_since or time.time()
                    if time.time() - idle_since > 90:
                        self.status_text = "beendet – kein Zuhörer mehr"
                        break
                else:
                    idle_since = None
                self.restart_wanted.clear()
                self.lock_path.write_text(str(os.getpid()))
                t0 = time.time()
                if self.device == "trx":
                    self._trx_listen()
                elif self.device == "rtlsdr":
                    if self.scan and self.scan.get("kind") == "seek":
                        self._rtl_seek()
                    elif self.scan:
                        self._rtl_scan()
                    else:
                        self._rtl_listen(self.freq_hz)
                else:
                    self._pmsdr_listen()
                if self._stall["killed"]:                # von der Wache beendet: neu starten (ab dem 3. Mal mit Pause)
                    self._stall_pause()
                    failures = 0
                    continue
                # Prozess sofort wieder weg? Nicht endlos neu starten.
                if not self.restart_wanted.is_set() and time.time() - t0 < 2.0:
                    failures += 1
                    if failures >= 3:
                        if not self.status_text.startswith("Fehler"):
                            self.status_text = "Fehler: " + self.status_text
                        break
                    time.sleep(1.0)
                else:
                    failures = 0
        except Exception as e:
            self.status_text = f"Fehler: {e}"
        finally:
            self._kill()
            self.running = False
            self.lock_path.unlink(missing_ok=True)
            # 1.8.212: Dekoder mit beenden – endete Live von selbst (kein Zuhörer mehr, rtl_sdr weg, Stick gezogen),
            # lief ihr Faden samt Puffern bisher weiter; bei jedem weiteren Live-Start kam einer dazu (Speicherleck)
            try:
                self.dec.stop()
            except Exception:
                pass

    # ---------------- RTL-SDR: hoeren
    def _direct(self, freq_hz, tool):
        """Kurzwelle mit dem Stick: unter 24 MHz Direktabtastung (Q-Zweig), wenn Stick und Treiber das
        können – Rückgabe der Schalter für tool (rtl_sdr/rtl_fm) oder [] (darüber bzw. nicht möglich)."""
        if freq_hz >= 24_000_000:
            self.direct = False
            return []
        import sdrcaps as SC
        import sticks as STK
        main = STK.effective_main()
        ok, why = SC.hf_ok(main)
        if not ok:
            raise RuntimeError(f"unter 24 MHz nicht möglich: {why}")
        flags = SC.direct_flags(main, tool)
        # 1.8.273: RTL-SDR Blog V4/V4L – Aufwärtsmischer im Stick, der Treiber stimmt selbst ab: keine Direktabtastung,
        # Verstärkung und Regelung wie oberhalb von 24 MHz
        self.upconv = not flags
        self.direct = bool(flags)
        return flags

    def _rtl_fm_cmd(self, freq_hz):
        rtl = self.cfg.get("rtlsdr", {}) if isinstance(self.cfg.get("rtlsdr"), dict) else {}
        import sticks as STK
        sp = STK.rtl_params(rtl)                    # Haupt-Stick (Seriennummer), eigener ppm/Verstärkung
        gain = sp["gain"]
        ppm = int(sp["ppm"])
        m = {"nfm": "fm", "wfm": "wbfm", "am": "am", "usb": "usb", "lsb": "lsb"}.get(self.mode, "fm")
        cmd = ["rtl_fm", "-d", sp["d"], "-M", m, "-f", str(int(freq_hz)), "-p", str(ppm)]
        if m == "wbfm":
            cmd += ["-s", "200000", "-r", str(OUT_RATE)]
        elif m in ("usb", "lsb"):
            cmd += ["-s", "24000", "-r", str(OUT_RATE)]
        else:
            cmd += ["-s", "24000", "-r", str(OUT_RATE), "-E", "deemp"] if m == "fm" else ["-s", "24000", "-r", str(OUT_RATE)]
        ds = self._direct(freq_hz, "rtl_fm")
        cmd += ds
        if gain and not ds:                             # Direktabtastung: Tuner umgangen, keine Verstärkung
            cmd += ["-g", str(gain)]
        if self.squelch_db > 0 and m in ("fm", "am"):
            cmd += ["-l", str(int(self.squelch_db * 10))]   # rtl_fm-Squelch ist eine Rohzahl, grob skaliert
        if rtl.get("bias_t"):
            cmd += ["-T"]                               # Speisung für Vorverstärker an der Antenne
        cmd.append("-")
        return cmd

    RTL_GAINS = [0.9, 1.4, 2.7, 3.7, 7.7, 8.7, 12.5, 14.4, 15.7, 16.6, 19.7, 20.7, 22.9, 25.4, 28.0, 29.7,
                 32.8, 33.8, 36.4, 37.2, 38.6, 40.2, 42.1, 43.4, 43.9, 44.5, 48.0, 49.6]

    def _agc_step(self, gain, clip, peak):
        """Nächste Verstärkungsstufe. Jeder Wechsel heißt: rtl_sdr neu starten – eine hörbare Lücke. Darum
        in einem Schritt dorthin, wo die Spitzen etwa 40 % des Bereichs erreichen (statt Stufe für Stufe, was nach
        dem Start bis zu 2 min Ruckeln bedeutete), und danach höchstens alle 10 s ändern.
        Übersteuerung (> 0,3 % am Anschlag): 6 dB runter und 30 s nicht wieder rauf."""
        now = time.time()
        if now < getattr(self, "_agc_next", 0.0):
            return gain
        g = self.RTL_GAINS
        if clip > 0.003:
            new = max([x for x in g if x <= gain - 6.0] or [g[0]])
            self._agc_hold = now + 30
        elif peak < 32 and now > self._agc_hold:
            import math
            up = min(15.0, max(2.0, 20 * math.log10(50.0 / max(peak, 1.0))))   # Ziel: Spitzen bei ~50 von 127
            new = max([x for x in g if x <= gain + up] or [gain])
            if new <= gain:
                nxt = [x for x in g if x > gain]
                new = nxt[0] if nxt else gain
        else:
            return gain
        if new != gain:
            self._agc_next = now + 10
        return new

    HEAVY_CLIP, HEAVY_S, HEAVY_GAP_S, HEAVY_CLEAR_S = 0.10, 5.0, 3600, 600

    def _overload_watch(self, now, frac, freq_hz, direct, gain):
        """Starke Übersteuerung (1.8.224): liegen länger als 5 s mehr als 10 % der Werte am Anschlag, einmal ein
        Hinweis im Dashboard (höchstens einmal pro Stunde, ohne Push) und ein Protokolleintrag – meist steht ein
        eigener Sender zu nah, und ein starkes Signal kann den Eingang des Sticks beschädigen. 10 min ohne starke
        Übersteuerung nehmen den Hinweis wieder weg."""
        if frac > self.HEAVY_CLIP:
            self._heavy_since = getattr(self, "_heavy_since", None) or now
            _OVERLOAD["last"] = now
            if now - self._heavy_since >= self.HEAVY_S and now - _OVERLOAD["said"] >= self.HEAVY_GAP_S:
                _OVERLOAD.update(said=now, active=True)
                f = f"{freq_hz / 1e6:.4f} MHz"
                fix = ("Kurzwelle mit dem Stick (Direktabtastung) hat keine Verstärkung zum Senken: ein Dämpfungsglied "
                       "(20–30 dB) zwischen Antenne und Stick, beim eigenen Senden die Antenne trennen oder eine "
                       "Empfangsantenne weiter weg vom Sender." if direct else
                       "Verstärkung im Live-Kasten senken oder auf „automatisch“ stellen; beim eigenen Senden die "
                       "Antenne trennen oder ein Dämpfungsglied (20–30 dB) davor.")
                try:
                    import notices as NT
                    NT.raise_("live_overload", "warn", "live",
                              f"Eingang des Sticks massiv übersteuert ({round(frac * 100)} % am Anschlag, {f})",
                              "Meist steht ein eigener Sender zu nah. Die Verzerrung entsteht schon im Wandler – "
                              "Software kann sie nicht mehr entfernen. Ein so starkes Signal kann den Eingang des Sticks "
                              "beschädigen.", fix=fix, notify=False)
                except Exception:
                    pass
                try:
                    from applog import log as _alog
                    _alog("WARN", "live", "live_overload", clip_pct=round(frac * 100, 1), freq_hz=freq_hz,
                          direct=direct, gain=None if direct else gain)
                except Exception:
                    pass
            return
        self._heavy_since = None
        if _OVERLOAD["active"] and now - _OVERLOAD["last"] >= self.HEAVY_CLEAR_S:
            overload_clear("seit 10 min nicht mehr übersteuert")

    def _rtl_gain(self):
        rtl = self.cfg.get("rtlsdr", {}) if isinstance(self.cfg.get("rtlsdr"), dict) else {}
        g = getattr(self, "gain", None)
        if g is None:
            import sticks as STK
            return STK.rtl_params(rtl)["gain"]          # Verstärkung des Haupt-Sticks, sonst Konfiguration
        return g

    def _rtl_listen(self, freq_hz, hold_until_silent=False, silence_s=3.0, max_s=None, hold_thr=None):
        """Hören mit eigener Demodulation (live_dsp): rtl_sdr-Rohdaten -> PCM.
        Zeigt Übersteuerung und Rauschabstand an; hold_until_silent beendet nach silence_s
        ohne Signal (für den Suchlauf)."""
        import live_dsp as DSP
        import sticks as STK
        rtl = self.cfg.get("rtlsdr", {}) if isinstance(self.cfg.get("rtlsdr"), dict) else {}
        sp = STK.rtl_params(rtl)                        # Haupt-Stick (Seriennummer), eigener ppm
        self._rtl_node = sp.get("node")                 # /dev/bus/usb/… – für den USB-Reset der Wache (1.8.237)
        self.active_hz = int(freq_hz)
        gain = self._rtl_gain()
        # „automatisch“: nicht die Regelung im Stick (übersteuert bei starken Ortssendern), sondern eine
        # eigene: feste Stufen, runter bei Übersteuerung, rauf wenn das Signal sehr leise ist
        ds = self._direct(int(freq_hz) + DSP.TUNE_OFFSET, "rtl_sdr")
        agc = not gain and not ds                       # Direktabtastung: keine Verstärkung zu regeln
        if agc:
            gain = self._agc_gain
        def spawn(g):
            if self.use_tcp:
                import rtltcp as RT
                if RT.available():
                    try:
                        return RT.RtlTcp(sp["d"], int(freq_hz) + DSP.TUNE_OFFSET, DSP.IN_RATE, ppm=int(sp["ppm"]),
                                         gain=0 if ds else g, direct=bool(ds), bias_t=bool(rtl.get("bias_t")))
                    except RuntimeError as ex:
                        err = str(ex)
                else:
                    err = "rtl_tcp nicht installiert"
                self.use_tcp = False                     # für diese Sitzung wie bisher mit rtl_sdr
                try:
                    from applog import log as _alog
                    _alog("WARN", "live", "live_tcp_failed", device="rtlsdr", error=err[:160])
                except Exception:
                    pass
            cmd = [rtl.get("binary", "rtl_sdr"), "-d", sp["d"],
                   "-f", str(int(freq_hz) + DSP.TUNE_OFFSET), "-s", str(DSP.IN_RATE), "-p", str(int(sp["ppm"]))]
            cmd += ds
            if g and not ds:
                cmd += ["-g", str(g)]
            if rtl.get("bias_t"):
                cmd += ["-T"]                           # Speisung für Vorverstärker an der Antenne
            cmd.append("-")
            return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.proc = spawn(gain)
        self._data_begin()
        self._retune_want = None
        demod, demod_mode = DSP.RtlDemod(self.mode), self.mode
        skip_until = 0.0                                 # nach dem Umstimmen über rtl_tcp: alte Daten verwerfen
        rds = None
        if self.mode == "wfm":
            import rds as RDS
            # bei Neustart auf derselben Frequenz (z. B. neue Verstärkungsstufe) den Stand behalten
            if getattr(self, "_rds_dec", None) is not None and getattr(self, "_rds_freq", None) == int(freq_hz):
                rds = self._rds_dec
            else:
                rds = RDS.RdsDecoder(DSP.MID_RATE)
                self._rds_dec, self._rds_freq = rds, int(freq_hz)
                self.rds = None
        # 1.8.217: 100 ms Rohdaten je Block statt 20 ms – der Ton ging schon immer alle 100 ms an den Browser, aber
        # die Demodulation lief 50× je Sekunde mit vielen Einzelschritten (gut 45 % der Rechenzeit gespart; Regelung,
        # Pegel und Rauschsperre arbeiten in live_dsp weiter in 20-ms-Stücken)
        blk_s = 0.1
        blk = int(DSP.IN_RATE * blk_s) * 2    # Bytes (I/Q), Vielfaches von 120 Werten
        per_pub = 1                           # jeder Block geht an den Browser
        buf, nblk = [], 0
        t_start = time.time()
        last_signal = time.time()
        idle_t = None
        # Ruckeln sichtbar machen: Rechenzeit je Block (gleitend) und Lücken beim Lesen vom Stick
        t_busy, t_read = 0.0, time.time()
        self._t_read, self._reading, self._gap_where = t_read, True, None
        self.load_pct, self.gaps, self.gap_max = 0, 0, 0.0
        gap_log_t = 0.0
        base = f"{freq_hz/1e6:.4f} MHz ({self.mode})"
        agc_clip, agc_peak, agc_n = 0.0, 0.0, 0
        self.status_text = f"Empfang {base}"
        if self._stall["n"]:                             # Wache: neuer Versuch nach Neustart ohne Daten (1.8.235)
            self.status_text = f"{self._stall_name()} liefert keine Daten – neuer Versuch ({self._stall['n'] + 1}.)"
        while self.running and not self.restart_wanted.is_set():
            if max_s is not None and time.time() - t_start > max_s:
                break
            if not self.subscribers and not self.keep_alive:
                idle_t = idle_t or time.time()
                if time.time() - idle_t > 90:
                    self.running = False
                    self.status_text = "beendet – kein Zuhörer mehr"
                    break
            else:
                idle_t = None
            rw = self._retune_want
            if rw is not None:                           # rtl_tcp: umstimmen ohne Neustart (1.8.264)
                self._retune_want = None
                try:
                    self.proc.set_freq(rw[0] + DSP.TUNE_OFFSET)
                except Exception:                        # Verbindung weg: neu starten (wieder über rtl_tcp)
                    self.restart_wanted.set()
                    break
                freq_hz = self.active_hz = rw[0]
                if rw[1] != demod_mode:
                    demod, demod_mode = DSP.RtlDemod(rw[1]), rw[1]
                base = f"{freq_hz/1e6:.4f} MHz ({demod_mode})"
                self.tcp_tunes += 1
                skip_until = time.time() + TCP_SETTLE_S
                last_signal = time.time()
            raw = self.proc.stdout.read(blk)
            if not raw:
                if self.proc.poll() is not None:
                    if not self._stall["killed"]:              # von der Wache beendet: deren Text bleibt stehen
                        self.status_text = "rtl_sdr beendet – Stick frei? Läuft ein Scan?"
                    try:                                       # Stick gar nicht da: das sagen (1.8.212)
                        import devices as _DV
                        if not _DV.detect_hardware(max_age=0)["rtlsdr"]["present"]:
                            self.status_text = "Stick nicht angesteckt"
                    except Exception:
                        pass
                    break
                time.sleep(0.02)
                continue
            self._data_in()
            now_r = time.time()
            if now_r < skip_until:                       # Daten von vor dem Umstimmen (Puffer in rtl_tcp)
                t_read = self._t_read = now_r
                continue
            if now_r - t_read > 0.3 and nblk > 1 / blk_s:   # nach 1 s Anlauf: 0,3 s ohne Daten = hörbare Lücke
                self.gaps += 1
                self.gap_max = max(self.gap_max, now_r - t_read)
                if now_r - gap_log_t > 60:
                    gap_log_t = now_r
                    gw = getattr(self, "_gap_where", None)
                    gw = gw if gw and gw[0] == t_read else None      # festgehalten während genau dieser Lücke
                    try:
                        from applog import log as _alog
                        _alog("WARN", "live", "live_gap", seconds=round(now_r - t_read, 2), gaps=self.gaps,
                              load_pct=self.load_pct, freq_hz=int(freq_hz),
                              where=" | ".join(gw[1]) if gw else None, sysload=gw[2] if gw else None)
                    except Exception:
                        pass
            t_work = time.time()
            buf.append(demod.process(raw, self.squelch_db))
            self.dec.clip(t_work, demod.clip_frac)        # Bilder merken sich, ob sie übersteuert empfangen wurden (1.8.224)
            t_busy = 0.77 * t_busy + 0.23 * (time.time() - t_work)     # wie bisher 0,95 je 20 ms
            self.load_pct = round(100 * t_busy / blk_s)
            t_read = self._t_read = time.time()
            if rds is not None and getattr(demod, "mpx", None) is not None:
                try:
                    inf = rds.feed(demod.mpx)
                    if inf["groups"]:
                        self.rds = dict(inf, freq_hz=int(freq_hz))
                except Exception:
                    rds = None
            nblk += 1
            if nblk % per_pub:
                continue
            try:                                         # Wasserfall: ±100 kHz (WFM ±250 kHz) um die Frequenz
                u = np.frombuffer(raw[-8192:], dtype=np.uint8).astype(np.float32)   # die Zeile braucht 4096 Werte
                zz = ((u[0::2] - 127.5) + 1j * (u[1::2] - 127.5)) / 127.5
                self._wf_tuned = int(freq_hz) + DSP.TUNE_OFFSET
                self._wf_row(zz, DSP.IN_RATE, int(freq_hz), 500000 if self.mode == "wfm" else 200000)
            except Exception:
                pass
            pcm = b"".join(buf)
            buf = []
            if agc:
                agc_clip += demod.clip_frac
                u = np.frombuffer(raw[-38400:], dtype=np.uint8)            # wie bisher die letzten 20 ms
                agc_peak = max(agc_peak, float(np.percentile(np.abs(u.astype(np.int16) - 127), 99.5)))
                agc_n += 1
                if agc_n >= 10:                                  # ~1 s auswerten
                    clip, peak = agc_clip / agc_n, agc_peak
                    agc_clip, agc_peak, agc_n = 0.0, 0.0, 0
                    new = self._agc_step(gain, clip, peak)
                    if new != gain and hasattr(self.proc, "set_gain"):
                        # rtl_tcp (1.8.264): neue Stufe per Befehl, ohne Neustart
                        try:
                            self.proc.set_gain(new)
                            self._agc_gain = gain = new
                            last_signal = time.time()
                            continue
                        except Exception:
                            pass
                    if new != gain:
                        # nur rtl_sdr mit neuer Stufe neu starten – Empfang, Suchlauf-Halt und RDS laufen weiter
                        self._agc_gain = gain = new
                        try:
                            self.proc.terminate(); self.proc.wait(timeout=2)
                        except Exception:
                            self.proc.kill()
                        self.proc = spawn(gain)
                        self._data_begin()
                        last_signal = time.time()
                        continue
            self.snr_db = round(demod.snr_db, 1)
            self.clip_pct = round(demod.clip_frac * 100, 2)
            self.level_db = demod.snr_db - 60.0        # Balken: 0 dB Abstand = leer, 50 dB = voll
            warn = ""
            if demod.clip_frac > 0.002 and ds:               # Direktabtastung: es gibt keine Verstärkung zum Senken (1.8.224)
                warn = (f" · ÜBERSTEUERT ({demod.clip_frac*100:.1f} %) – bei Kurzwelle mit dem Stick lässt sich nichts "
                        "herunterregeln: Dämpfungsglied davor oder mehr Abstand zum Sender")
            elif demod.clip_frac > 0.002 and not agc:
                warn = f" · ÜBERSTEUERT ({demod.clip_frac*100:.1f} %) – Verstärkung senken"
            elif agc:
                warn = f" · Verstärkung automatisch {gain:g} dB"
            if self.load_pct > 80:
                warn += f" · Rechner ausgelastet ({self.load_pct} %)"
            if self.gaps:
                warn += f" · {self.gaps}× Lücke (bis {self.gap_max:.1f} s)"
            self.status_text = f"Empfang {base} · SNR {demod.snr_db:.0f} dB{warn}"
            self._overload_watch(time.time(), demod.clip_frac, int(freq_hz), bool(ds), gain)
            self._publish(pcm)
            if hold_until_silent:
                if demod.snr_db >= (hold_thr if hold_thr is not None else 8.0):
                    last_signal = time.time()
                elif time.time() - last_signal > silence_s:
                    break
        self._kill()

    # ---------------- RTL-SDR: Suchlauf ab der eingestellten Frequenz
    SEEK_BW = {"nfm": 10000, "am": 8000, "wfm": 150000, "usb": 3000, "lsb": 3000}
    RTL_MIN, RTL_MAX = 24_000_000, 1_766_000_000

    def rtl_min(self):
        """Untere Grenze des Haupt-Sticks: mit Kurzwelle (Direktabtastung) ab 100 kHz, sonst 24 MHz."""
        try:
            import sdrcaps as SC
            import sticks as STK
            main = STK.effective_main()
            ok, _ = SC.hf_ok(main)
            if ok:
                return int(SC.caps(main)["min_hz"])
        except Exception:
            pass
        return self.RTL_MIN

    def _channel_level(self, P, f_axis, off, bw):
        """dB über Rauschen, belegte Breite (Hz) und Seitenband-Pegel (AM) eines Kanals."""
        m = (f_axis >= off - bw / 2) & (f_axis <= off + bw / 2)
        if not m.any():
            return -99.0, 0.0, -99.0
        noise = float(np.median(P))
        seg = 10 * np.log10(P[m] / noise + 1e-20)
        lvl = float(10 * np.log10(P[m].mean() / noise + 1e-20))
        width = float((seg >= max(6.0, float(seg.max()) - 20.0)).sum() * (f_axis[1] - f_axis[0]))
        rel = np.abs(f_axis - off)
        sb = (rel >= 1500) & (rel <= 3500)
        side = float(10 * np.log10(P[sb].mean() / noise + 1e-20)) if sb.any() else -99.0
        return lvl, width, side

    def _spectrum(self, dev, center, seconds=0.15, nfft=4096):
        from scipy.signal.windows import blackmanharris
        i, q = dev._grab(int(center), seconds)
        n = len(i) // nfft
        # Blackman-Harris: kaum Leckage, damit eine starke Störlinie nicht „breit“ aussieht
        win = blackmanharris(nfft).astype(np.float32)
        z = (i[: n * nfft] + 1j * q[: n * nfft]).astype(np.complex64).reshape(n, nfft) * win
        S = np.fft.fftshift(np.fft.fft(z, axis=1), axes=1)
        P = (S.real ** 2 + S.imag ** 2).mean(axis=0)
        f = np.fft.fftshift(np.fft.fftfreq(nfft, 1.0 / dev.rate))
        return P, f

    def _is_signal(self, meas, thr, bw):
        lvl, width, side = meas
        if lvl < thr:
            return False
        if bw <= 3000:                       # SSB darf schmal sein
            return True
        if self.mode == "am":                # AM: Träger + Seitenbänder (Sprache) statt einzelner Linie
            return width > 2500 or side >= 3.0
        return width > 2500                  # FM: echte Signale sind breiter als eine Störlinie

    def _rtl_seek(self):
        from devices import RtlDevice
        sc = self.scan
        d = 1 if sc.get("dir", 1) >= 0 else -1
        bw = self.SEEK_BW.get(self.mode, 10000)
        step = float(sc.get("step", 12500))
        if 8300 <= step <= 8340:
            step = 25000.0 / 3.0                     # 8,33-kHz-Flugfunkraster exakt
        if self.mode == "wfm":
            step = max(step, 100000.0)
        thr = float(sc.get("threshold_db", 10.0))
        hold = float(sc.get("hold_s", 3.0))
        dev = RtlDevice({"sample_rate": 1024000, "rtlsdr": self.cfg.get("rtlsdr", {})})
        span = 800000 if self.mode != "wfm" else 900000
        arrow = "▲" if d > 0 else "▼"
        # wie am Funkgerät: auf das Raster einrasten, dann den nächsten Kanal in Suchrichtung nehmen
        f = round(self.freq_hz / step) * step + d * step
        # UKW („FM breit“): nur im Rundfunkband 87,5–108 MHz suchen und dort im Kreis
        lo, hi = (87_500_000, 108_000_000) if self.mode == "wfm" else (self.rtl_min(), self.RTL_MAX)
        if not lo <= f <= hi:
            if self.mode != "wfm":               # nicht still auf 24 MHz springen (Kurzwelle gehört an die PMSDR)
                self.status_text = (f"Fehler: {self.freq_hz/1e6:.3f} MHz liegt außerhalb des Sticks "
                                    f"({lo/1e6:.0f} MHz – {hi/1e6:.0f} MHz)")
                self.running = False
                return
            f = lo if d > 0 else hi
        idle_t = None
        while self.running and not self.restart_wanted.is_set():
            if not self.subscribers and not self.keep_alive:
                idle_t = idle_t or time.time()
                if time.time() - idle_t > 90:
                    self.running = False
                    self.status_text = "beendet – kein Zuhörer mehr"
                    return
            else:
                idle_t = None
            if f > hi:
                f = lo
            if f < lo:
                f = hi
            blocked = sc.get("blocked") or []
            jumped = False
            for a, b in blocked:                          # gesperrtes Band: darüber hinwegspringen
                if a - 5000 <= f <= b + 5000:
                    # hinter das Band springen und wieder aufs Kanalraster einrasten
                    f = (math.floor((b + 5000) / step) + 1) * step if d > 0 else (math.ceil((a - 5000) / step) - 1) * step
                    jumped = True
            if jumped:
                continue
            n = max(1, int(span // step))
            chans = [int(round(f + d * k * step)) for k in range(n) if lo <= f + d * k * step <= hi]
            chans = [c for c in chans if not any(a - 5000 <= c <= b + 5000 for a, b in blocked)]
            if not chans and blocked:
                f = f + d * n * step
                continue
            if not chans:
                f = lo if d > 0 else hi
                continue
            # Mitte leicht neben das Kanalraster, damit kein Kanal auf dem Gleichanteil (DC) liegt
            center = (chans[0] + chans[-1]) / 2 + 2500
            self.active_hz = int(chans[0])
            self.status_text = f"Suchlauf {arrow} {chans[0]/1e6:.4f} MHz …"
            try:
                P, fa = self._spectrum(dev, center)
            except Exception as e:
                self.status_text = f"Suchlauf-Fehler: {e}"
                time.sleep(1)
                continue
            hit = None
            for k, c in enumerate(chans):
                meas = self._channel_level(P, fa, c - center, bw)
                if self._is_signal(meas, thr, bw):
                    # Flanke erwischt? Solange der nächste Kanal stärker ist, weiter zur Signalmitte
                    best = (c, meas[0])
                    for c2 in chans[k + 1:]:
                        m2 = self._channel_level(P, fa, c2 - center, bw)
                        if m2[0] > best[1] + 0.5:
                            best = (c2, m2[0])
                        else:
                            break
                    hit = best
                    break
            self.level_db = -120.0
            if not hit:
                f = chans[-1] + d * step
                continue
            c, lvl = hit
            self.freq_hz = int(c)
            self.status_text = f"Suchlauf {arrow}: Signal auf {c/1e6:.4f} MHz (SNR {lvl:.0f} dB)"
            # hören, solange der Kanal belegt ist (plus Nachlauf), dann weitersuchen
            self._rtl_listen(c, hold_until_silent=True, silence_s=max(hold, 2.0), hold_thr=max(4.0, thr - 4.0))
            if not self.running or self.restart_wanted.is_set():
                return
            f = c + d * step

    # ---------------- RTL-SDR: Kanal-Suchlauf
    def _rtl_scan(self):
        from devices import RtlDevice
        scan = self.scan
        chans = sorted(int(c) for c in scan["channels_hz"])
        thr = float(scan.get("threshold_db", 10.0))
        dev = RtlDevice({"sample_rate": 1024000, "rtlsdr": self.cfg.get("rtlsdr", {})})
        # Fenster von 900 kHz ueber die Kanalliste legen
        windows = []
        cur = []
        for c in chans:
            if cur and c - cur[0] > 900000:
                windows.append(cur)
                cur = []
            cur.append(c)
        if cur:
            windows.append(cur)
        self.status_text = f"Suchlauf {scan['name']}: {len(chans)} Kanäle"
        while self.running and not self.restart_wanted.is_set():
            for w in windows:
                if not self.running or self.restart_wanted.is_set():
                    return
                center = (w[0] + w[-1]) // 2
                dev.tune(center)
                try:
                    i, q = dev.capture(0.2)
                except Exception as e:
                    self.status_text = f"Suchlauf-Fehler: {e}"
                    time.sleep(1)
                    continue
                z = i + 1j * q
                nfft = 32768
                P = np.abs(np.fft.fftshift(np.fft.fft(z[:nfft] * np.hanning(nfft)))) ** 2
                f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / 1024000.0))
                pdb = 10 * np.log10(P + 1e-20)
                noise = float(np.median(pdb))
                best = None
                for c in w:
                    off = c - center
                    m = (f > off - 6000) & (f < off + 6000)
                    if not m.any():
                        continue
                    lvl = float(np.max(pdb[m])) - noise
                    if lvl > thr and (best is None or lvl > best[1]):
                        best = (c, lvl)
                self.level_db = -120.0
                self.active_hz = center
                if best:
                    self.status_text = f"Suchlauf {scan['name']}: aktiv {best[0]/1e6:.4f} MHz ({best[1]:.0f} dB)"
                    self._rtl_listen(best[0], hold_until_silent=True, silence_s=float(scan.get("hold_s", 3.0)))
                    if not self.running or self.restart_wanted.is_set():
                        return
                else:
                    self.status_text = f"Suchlauf {scan['name']}: suche …"
                time.sleep(0.05)

    # ---------------- PMSDR: hoeren (Python-Demodulation, zustandsbehaftet)
    def _pmsdr_init_dsp(self, rate):
        self._rate = rate
        self._phase = 0.0
        self._sos_w = ellip(8, 0.3, 70, 1500, btype="low", fs=rate, output="sos")   # Weaver-Tiefpass, steil
        self._zi_wr = sosfilt_zi(self._sos_w)
        self._zi_wi = sosfilt_zi(self._sos_w)
        self._sos_a = butter(4, [250, 3000], btype="bandpass", fs=rate, output="sos")
        self._zi_a = sosfilt_zi(self._sos_a)
        self._k0 = 0
        self._dec = max(1, rate // OUT_RATE)
        self._agc = 1.0

    def _pmsdr_process(self, z, offset):
        """Ein Block komplexes Basisband (Signal bei 'offset' Hz) -> PCM-Bytes."""
        rate = self._rate
        n = len(z)
        k = self._k0 + np.arange(n)
        self._k0 += n
        z = z * np.exp(-2j * np.pi * offset * k / rate)
        if self.mode in ("usb", "lsb"):
            side = 1.0 if self.mode == "usb" else -1.0
            w = z * np.exp(-2j * np.pi * side * 1500.0 * k / rate)
            wr, self._zi_wr = sosfilt(self._sos_w, w.real, zi=self._zi_wr)
            wi, self._zi_wi = sosfilt(self._sos_w, w.imag, zi=self._zi_wi)
            c = np.cos(2 * np.pi * 1500.0 * k / rate)
            sn = np.sin(2 * np.pi * 1500.0 * k / rate)
            audio = (wr * c - side * wi * sn) * 2.0
        elif self.mode == "am":
            audio, self._zi_a = sosfilt(self._sos_a, np.abs(z), zi=self._zi_a)
        else:  # nfm
            d = np.angle(z[1:] * np.conj(z[:-1]))
            audio, self._zi_a = sosfilt(self._sos_a, np.concatenate([[0.0], d]), zi=self._zi_a)
        audio = audio[::self._dec]
        # langsame AGC statt Normierung pro Block (sonst Pegelspruenge an Blockgrenzen)
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        target = 0.7 / max(peak, 1e-4)
        self._agc = min(target, self._agc * 1.05) if target > self._agc else target   # schnell runter, langsam rauf
        audio = audio * self._agc
        return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()

    # Empfang über das Funkgerät (1.8.227): der FT-450 macht die Demodulation, Hesperos stimmt ihn per CAT ab und hört
    # seinen Ton über die USB-Soundkarte (48 kHz mono → 24 kHz für Dekoder und Browser). Der Wasserfall zeigt den
    # Tonbereich 0–3 kHz neben der eingestellten Frequenz (bei LSB darunter). Umstimmen per CAT im Hintergrund, damit
    # der Ton weiterläuft. Suchlauf und Kanallisten gibt es hier nicht.
    def _trx_cat(self, want):
        import trx as TRX
        try:
            TRX.tune(self._trx_c, want[0], want[1])
            self._trx_err = None
        except Exception as e:
            self._trx_err = str(e)[:120]

    def _trx_listen(self):
        c = self._trx_c = getattr(self, "trx_cfg", None) or {}              # setzt der Webserver beim Start
        if not c.get("enabled") or not c.get("audio"):
            self.status_text = "Funkgerät nicht eingerichtet (System → Geräte → Funkgerät)"
            return
        if self.scan:
            self.scan = None
            self.status_text = "Suchlauf geht über das Funkgerät nicht – Empfang auf der Frequenz"
        self._trx_want, done = (self.freq_hz, self.mode), None
        self._trx_err = None
        self.trx_peaks = collections.deque(maxlen=50)                    # Spitzenpegel je Block (Pegelanzeige, 1.8.230)
        try:
            import trx as TRX
            TRX.apply_rx_level(c)                       # Empfangspegel der Soundkarte, automatische Verstärkung aus
        except Exception:
            pass
        rate = 48000
        cmd = ["arecord", "-D", c["audio"], "-f", "S16_LE", "-r", str(rate), "-c", "1", "-t", "raw"]
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.status_text = f"Fehler: Soundkarte des Funkgeräts – {e}"
            return
        self._data_begin()
        cat = None
        t_last = 0.0
        while self.running and not self.restart_wanted.is_set():
            want = self._trx_want
            if want != done and (cat is None or not cat.is_alive()):
                done = want
                cat = threading.Thread(target=self._trx_cat, args=(want,), daemon=True, name="trx-cat")
                cat.start()
                self.active_hz = want[0]
            raw = self.proc.stdout.read(rate // 10 * 2)
            if not raw:
                if self.proc.poll() is not None:
                    if not self._stall["killed"]:
                        self.status_text = "Fehler: Soundkarte des Funkgeräts liefert nichts (belegt oder abgezogen?)"
                    break
                continue
            self._data_in()
            x = np.frombuffer(raw[: len(raw) // 4 * 4], dtype="<i2").astype(np.float64)
            if len(x):
                self.trx_peaks.append((time.time(), int(np.abs(x).max())))
            pcm = ((x[0::2] + x[1::2]) / 2).astype("<i2").tobytes()         # 48 → 24 kHz (Mittel aus zwei)
            try:
                lsb = self.mode == "lsb"
                self._wf_tuned = self.freq_hz
                self._wf_row(x / 32768.0, rate, self.freq_hz + (-1500 if lsb else 1500), 3000)
            except Exception:
                pass
            self._level(pcm)
            self._publish(pcm)
            if time.time() - t_last > 1:
                t_last = time.time()
                self.status_text = (f"Empfang über das Funkgerät {self.freq_hz/1e6:.4f} MHz ({self.mode})"
                                    + (f" · CAT: {self._trx_err}" if self._trx_err else ""))
        self._kill()

    def _pmsdr_listen(self):
        from devices import PmsdrDevice
        if self.pmsdr is None:
            self.pmsdr = PmsdrDevice(self.cfg)
        dev = self.pmsdr
        rate = dev.rate
        seek = self.scan if (self.scan and self.scan.get("kind") == "seek") else None
        # DC-Spike meiden; das Fenster liegt in Abstimmrichtung vor der Frequenz, damit man die
        # nächsten Signale schon sieht und ohne Neustart hinkommt
        center = self.freq_hz + 10000 * getattr(self, "_pm_dir", 1)
        if seek:                               # Suchlauf: Fenster so legen, dass es in Suchrichtung weitergeht
            center = self.freq_hz + seek["dir"] * int(rate / 2 - 6000)
        dev.tune(center)
        self._pm_center = center
        ppm = float(self.cfg.get("frequency_correction_ppm", 0.0))
        conj = bool(self.cfg.get("iq_conjugate", False))
        self._pmsdr_init_dsp(rate)
        cmd = ["arecord", "-D", f"plughw:{dev.card},{dev.dev}", "-f", "S16_LE", "-r", str(rate), "-c", "2", "-t", "raw"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._data_begin()
        self.overruns = 0

        def watch_err(pr):                      # arecord meldet verlorene Daten als „overrun“
            for line in iter(pr.stderr.readline, b""):
                if b"overrun" in line.lower():
                    self.overruns += 1
        threading.Thread(target=watch_err, args=(self.proc,), daemon=True).start()
        chunk_frames = rate // 10
        shown = None
        t_busy, t_last = 0.0, time.time()
        sk = {"state": "search", "acc": None, "n": 0, "quiet": 0.0, "skip": 3, "from": self.freq_hz} if seek else None
        while self.running and not self.restart_wanted.is_set():
            raw = self.proc.stdout.read(chunk_frames * 4)
            if not raw:
                if self.proc.poll() is not None:
                    if not self._stall["killed"]:
                        self.status_text = "arecord beendet"
                    break
                continue
            self._data_in()
            s = np.frombuffer(raw, dtype="<i2")
            s = s[: len(s) // 2 * 2].reshape(-1, 2).astype(np.float64) / 32768.0
            i, q = s[:, 0], s[:, 1]
            z = (i - 1j * q) if conj else (i + 1j * q)
            center = self._pm_center
            offset = self.freq_hz - center * (1 + ppm * 1e-6)          # bei jedem Block neu: schnelles Abstimmen
            if self.active_hz != self.freq_hz or shown != (self.freq_hz, self.mode):
                self.active_hz = self.freq_hz
                shown = (self.freq_hz, self.mode)
                if not sk:                       # beim Suchlauf meldet der Suchlauf selbst
                    self.status_text = f"Empfang {self.freq_hz/1e6:.4f} MHz ({self.mode})"
            t_work = time.time()
            pcm = self._pmsdr_process(z, offset)
            try:                                         # Wasserfall: ganzes 48-kHz-Fenster der PMSDR
                self._wf_tuned = center
                self._wf_row(z, rate, center, rate * 0.9)
            except Exception:
                pass
            self._level(pcm)
            if sk and not self.scan:             # Suchlauf angehalten (Knopf, Abstimmen)
                sk = None
                self.status_text = f"Empfang {self.freq_hz/1e6:.4f} MHz ({self.mode})"
            if sk:
                if self._pm_seek_step(sk, z, rate, seek, dev, ppm):
                    pcm = b"\x00\x00" * (len(pcm) // 2)         # beim Weitersuchen stumm
            self._publish(pcm)
            # Rechenzeit je 100-ms-Block beobachten: über ~80 % kommt der Pi nicht mehr hinterher
            t_busy = 0.9 * t_busy + 0.1 * (time.time() - t_work)
            self.load_pct = round(100 * t_busy / 0.1)
            if not sk and time.time() - t_last > 2:
                t_last = time.time()
                warn = []
                if self.load_pct > 80:
                    warn.append(f"Rechner ausgelastet ({self.load_pct} %)")
                if self.overruns:
                    warn.append(f"{self.overruns}× Daten verloren")
                self.status_text = f"Empfang {self.freq_hz/1e6:.4f} MHz ({self.mode})" + (" · " + ", ".join(warn) if warn else "")
        self._kill()

    # Suchlauf mit der PMSDR: im 48-kHz-Fenster nach dem nächsten belegten Kanal in Suchrichtung suchen,
    # dort stehen bleiben, solange gesprochen wird, sonst weiter; am Fensterrand das Fenster versetzen
    # (nur die Frequenz der PMSDR, die Soundkarte läuft weiter).
    def _pm_seek_step(self, sk, z, rate, seek, dev, ppm):
        if sk["skip"] > 0:                       # nach dem Versetzen kurz einschwingen lassen
            sk["skip"] -= 1
            return sk["state"] == "search"
        nfft = 4096
        n = len(z) // nfft
        if n < 1:
            return sk["state"] == "search"
        S = np.fft.fftshift(np.fft.fft(z[: n * nfft].reshape(n, nfft) * np.hanning(nfft), axis=1), axes=1)
        P = (np.abs(S) ** 2).mean(axis=0)
        sk.setdefault("blocks", []).append(P)
        sk["n"] += 1
        if sk["n"] < 5:                          # 0,5 s sammeln
            return sk["state"] == "search"
        B = np.array(sk["blocks"])
        P = B.mean(axis=0)
        Pmin = B.min(axis=0)                     # in den Sprechpausen sieht man das Rauschen
        sk["blocks"], sk["n"] = [], 0
        f = np.fft.fftshift(np.fft.fftfreq(nfft, 1.0 / rate))
        # Rauschboden aus den ruhigsten Stellen: im vollen Band (Contest) ist schon das untere Viertel
        # belegt – mit dem 25-%-Wert lag die Schwelle so hoch, dass er keine Station fand und das ganze
        # Band durchlief. Fensterränder (Filterflanke) auslassen.
        inner = np.abs(f) < rate / 2 - 4000
        # Pmin über 5 Blöcke liegt bei reinem Rauschen ~7 dB unter dem Mittel (Minimum von 5 Exponential-
        # werten = Mittel/5) – daher ×5 zurückrechnen
        floor = float(min(np.percentile(P[inner], 8), 5.0 * np.percentile(Pmin[inner], 30))) or 1e-20
        ssb = self.mode in ("usb", "lsb")
        bw = 2400.0 if ssb else (6000.0 if self.mode == "am" else 10000.0)
        center = self._pm_center
        thr = float(seek.get("threshold_db", 10.0))
        if ssb:
            thr = min(thr, 8.0)

        def box_db(mid_off):
            m = np.abs(f - mid_off) <= bw / 2
            m &= np.abs(f) > 1500                # Gleichanteil der PMSDR auslassen
            return 10 * np.log10(P[m].mean() / floor) if m.any() else -99.0

        side = 1.0 if self.mode == "usb" else -1.0
        mid_of = (lambda carrier_off: carrier_off + side * 1500.0) if ssb else (lambda c: c)
        if sk["state"] == "hold":
            lvl = box_db(mid_of(self.freq_hz - center))
            if lvl >= thr - 2:
                sk["quiet"] = 0.0
            else:
                sk["quiet"] += 0.5
                if sk["quiet"] >= float(seek.get("hold_s", 3.0)):
                    sk["state"], sk["from"] = "search", self.freq_hz
            return False
        # Suche: Kandidaten in Suchrichtung ab 2,5 kHz hinter der Startfrequenz
        d = seek["dir"]
        lim = rate / 2 - 4000
        # Suche beginnt knapp hinter der jetzigen Station: bei SSB in Sprachlage gerechnet (LSB-Sprache liegt
        # unter dem Träger, USB darüber), sonst wäre die nächste Station dicht daneben übersprungen worden
        start = mid_of(sk["from"] - center) + d * (1200 + 500 if not ssb else 500 + bw / 2)
        offs = np.arange(start, d * lim, d * 250.0)
        best = None
        for o in offs:
            if abs(o) > lim:
                break
            if abs(o) < 1500 + bw / 2:
                continue
            lvl = box_db(o)
            if lvl >= thr:
                # bergauf zur stärksten Stelle (höchstens 4 kHz weiter)
                cur, cur_l = o, lvl
                for _ in range(16):
                    nl = box_db(cur + d * 250)
                    if nl < cur_l:
                        break
                    cur, cur_l = cur + d * 250, nl
                best = (cur_l, cur)
                break
        if best:
            lvl, mid = best
            carrier = mid - side * 1500.0 if ssb else mid
            if ssb:
                # Träger aus der Kante der Sprache: LSB endet ~300 Hz unter dem Träger, USB beginnt ~300 Hz darüber
                k = max(1, int(200 / (rate / nfft)))
                sm = np.convolve(P, np.ones(k) / k, mode="same")
                occ = (10 * np.log10(sm / floor + 1e-20) >= 6.0) & (np.abs(f - mid) <= 3000) & (np.abs(f) > 1500)
                idx = np.flatnonzero(occ)
                if len(idx):
                    j = int(np.argmin(np.abs(f[idx] - mid)))
                    lo_i = hi_i = idx[j]
                    while lo_i - 1 in set(idx):
                        lo_i -= 1
                    while hi_i + 1 in set(idx):
                        hi_i += 1
                    edge = (f[hi_i] + 300.0) if side < 0 else (f[lo_i] - 300.0)
                    if abs(edge - carrier) <= 3000:
                        carrier = edge
            self.freq_hz = int(round((center + carrier) / 10.0) * 10)
            sk["state"], sk["quiet"] = "hold", 0.0
            arrow = "▲" if d > 0 else "▼"
            self.status_text = f"Suchlauf {arrow}: Signal auf {self.freq_hz/1e6:.4f} MHz (SNR {lvl:.0f} dB)"
            return False
        # nichts im Fenster: Fenster in Suchrichtung versetzen (innerhalb des Kurzwellenbands)
        lo, hi = seek.get("band_lo"), seek.get("band_hi")
        new_center = int(center + d * (rate - 12000))
        if lo and hi and not (lo <= new_center - d * lim <= hi):
            new_center = int((lo + lim) if d > 0 else (hi - lim))          # am Bandende von vorn
        dev.tune(new_center)
        self._pm_center = new_center
        sk["from"] = new_center - d * lim
        sk["skip"] = 3
        if not self._pm_in_window(self.freq_hz):    # alte Frequenz liegt nicht mehr im Fenster: stumm suchen
            self.freq_hz = int(new_center - d * lim)
        arrow = "▲" if d > 0 else "▼"
        self.status_text = f"Suchlauf {arrow} {new_center/1e6:.3f} MHz …"
        return True


def live_active():
    try:
        return LIVE_LOCK.exists() and (time.time() - LIVE_LOCK.stat().st_mtime) < 120
    except Exception:
        return False
