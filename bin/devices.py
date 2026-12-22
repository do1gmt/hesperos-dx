#!/usr/bin/env python3
"""
Geräteschicht: PMSDR (Soundkarte + FIFO) und RTL-SDR (RTL2832U-Sticks, z. B. NESDR, RTL-SDR Blog).

Beide liefern dem Scanner dasselbe: capture(seconds) -> (i, q) bei self.rate,
record(...) -> Pfad einer 48-kHz-I/Q-WAV um den Treffer, rerecord(...) für
längere Aufnahmen. Der Rest des Scanners bleibt hardwareunabhängig.
"""
import datetime
import json
import math
import os
import re
import fcntl
import shutil
import signal
import stat
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

BASE = Path(__file__).resolve().parent.parent
RECDIR = BASE / "recordings"

# Ein Überflug braucht den Stick: der Scheduler legt diese Datei an, der Scan prüft sie zwischen den Schritten und
# in langen Aufnahmen und gibt den Stick binnen 1–2 s frei (statt erst nach SIGTERM und Aufräumen)
YIELD_FILE = BASE / "data" / "scan_yield"
import rundir as _RD  # noqa: E402
HEARTBEAT = _RD.path("scanner.heartbeat")                   # im RAM


class ScanYield(Exception):
    """Scan bricht ab, weil ein Satellitenüberflug den Stick braucht."""


class StickNoData(RuntimeError):
    """Das Empfangsprogramm läuft, liefert aber keine Daten mehr (Stick hängt am USB)."""


NO_DATA_S = 6.0                            # so lange ohne Daten gilt ein Stick als hängend


def read_exact(fd, n, what, wait=None):
    """Bis zu n Bytes aus einer Pipe, aber nie länger als NO_DATA_S ohne Daten (dann StickNoData). Früher
    blockierte p.stdout.read() unbegrenzt – ein hängender Stick hielt so den ganzen Scan fest, auch die
    Aufforderung „Stick freigeben“ kam nicht mehr an (1.8.29). Bei Ende der Pipe: was da ist."""
    import select
    buf = bytearray()
    while len(buf) < n:
        r, _, _ = select.select([fd], [], [], NO_DATA_S if wait is None else wait)
        if not r:
            raise StickNoData(f"{what}: {NO_DATA_S if wait is None else wait:.0f} s keine Daten")
        chunk = os.read(fd, n - len(buf))
        if not chunk:
            break
        buf += chunk
    return bytes(buf)


def _stop_proc(p, first=signal.SIGINT):
    """Empfangsprogramm beenden: erst freundlich (gibt den Stick sauber frei), dann hart – und nie ewig warten."""
    for sig, wait in ((first, 3), (signal.SIGKILL, 2)):
        try:
            p.send_signal(sig)
            p.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue
        except Exception:
            return


_yield_active = [False]                    # nur im Scanner (Live, Überflüge, Prüfungen sind nicht betroffen)


def enable_yield():
    """Im Scanner beim Start aufrufen: Prüfung einschalten, eine liegengebliebene Anforderung entfernen."""
    _yield_active[0] = True
    YIELD_FILE.unlink(missing_ok=True)


def yield_requested():
    return _yield_active[0] and YIELD_FILE.exists()


def check_yield():
    if _yield_active[0] and YIELD_FILE.exists():
        raise ScanYield("Stick für einen Satellitenüberflug freigegeben")


def heartbeat():
    """Lebenszeichen des Scanners (je Fenster/Schritt) – der Scheduler erkennt daran einen hängenden Scan."""
    try:
        _RD.touch(HEARTBEAT)
    except OSError:
        pass

# Parameter, die je Gerät andere Vorgaben brauchen (band-"overrides" gewinnen)
DEVICE_DEFAULTS = {
    "pmsdr": {
        "sample_rate": 48000, "fft_size": 8192, "edge_guard_hz": 2500,
        "dc_guard_hz": 300, "min_peak_spacing_hz": 250, "iq_conjugate": None,  # None = aus scanner.json
        "settle_seconds": 0.25,
    },
    "rtlsdr": {
        "sample_rate": 1024000, "fft_size": 32768, "edge_guard_hz": 60000,
        "dc_guard_hz": 8000, "min_peak_spacing_hz": 8000, "iq_conjugate": False,
        "settle_seconds": 0.0, "max_peaks_per_tune": 20, "birdie_min_fraction": 0.6,
    },
}

# Breite des Aufnahme-Ausschnitts je Betriebsart (RTL-SDR); Standard 48 kHz
SLICE_RATE = {"wfm": 240000, "dab": 240000}

# Schmale Betriebsarten (1.8.140): gespeichert wird nur ein 12-kHz-Ausschnitt um den Treffer (±6 kHz) – genau das,
# was Spektrumbild, Dekoder und Anhören ohnehin auswerten. Vorher lagen 48 kHz auf der Karte (viermal so groß).
NARROW_MODES = ("cw", "voice", "beacon", "digital", "wspr", "ft8", "ft4", "sstv", "carrier")
NARROW_RATE = 12000


def stage_dir():
    """Treffer-Aufnahmen entstehen im RAM-Ordner; auf die Karte kommt erst die fertige (bei schmalen Betriebsarten
    schmale) Fassung – siehe finalize_recording()."""
    import rundir
    d = rundir.ensure() / "stage"
    d.mkdir(mode=0o700, exist_ok=True)
    return d


def _global_iq_cfg():
    """iq_conjugate und frequency_correction_ppm so, wie sie die Leser der Aufnahmen nehmen (config/scanner.json)."""
    try:
        import json
        c = json.loads((BASE / "config" / "scanner.json").read_text(encoding="utf-8"))
    except Exception:
        c = {}
    return bool(c.get("iq_conjugate", False)), float(c.get("frequency_correction_ppm", 0.0) or 0.0)


def _shift_resample(z, rate, shift, out_rate):
    """Komplexes Signal um shift (Hz) verschieben und auf out_rate bringen – stückweise mit Überlappung."""
    g = math.gcd(int(out_rate), int(rate))
    up, down = int(out_rate) // g, int(rate) // g
    pad = 20 * max(up, down)
    chunk = max(down, (262144 // down) * down)
    n_total, out = len(z), []
    for s0 in range(0, n_total, chunk):
        a, b = max(0, s0 - pad), min(n_total, s0 + chunk + pad)
        n = np.arange(a, b, dtype=np.float64)
        y = resample_poly(z[a:b] * np.exp(-2j * np.pi * shift * n / rate).astype(np.complex64), up, down)
        lo = (s0 - a) * up // down
        hi = lo + (min(n_total, s0 + chunk) - s0) * up // down
        out.append(y[lo:hi].astype(np.complex64))
    return np.concatenate(out) if out else np.zeros(0, np.complex64)


def finalize_recording(p):
    """Treffer-Aufnahme aus dem RAM-Ordner auf die Karte bringen (vor dem Speichern des Treffers, 1.8.140).
    Schmale Betriebsart: 12-kHz-Ausschnitt mit dem Treffer in der Mitte; die neue Aufnahme-Mitte ist so gewählt,
    dass alle Leser (Dashboard, Auswertung, Dekoder) mit ihrer üblichen Rechnung – Konjugation und ppm wie in
    config/scanner.json, unter 30 MHz – den Treffer genau bei 0 Hz finden. Sonst unverändert verschieben."""
    src = Path(p.get("recording_path") or "")
    if not p.get("recording_path") or not src.exists() or src.parent != stage_dir():
        return p
    RECDIR.mkdir(parents=True, exist_ok=True)
    dst = RECDIR / src.name
    try:
        mode = p.get("mode") or ""
        with wave.open(str(src), "rb") as w:
            rate, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
            frames = w.readframes(w.getnframes()) if (mode in NARROW_MODES and rate > NARROW_RATE and ch == 2 and sw == 2) else None
        if frames is not None:
            center, rf = float(p.get("rec_center_hz") or 0), float(p["rf_hz"])
            hf = center < 30e6
            conj, ppm = _global_iq_cfg()
            conj, ppm = (conj, ppm) if hf else (False, 0.0)
            offset = rf - center * (1.0 + ppm * 1e-6)
            s16 = np.frombuffer(frames, dtype="<i2")
            s16 = s16[: len(s16) // 2 * 2].reshape(-1, 2)
            i = s16[:, 0].astype(np.float32) / 32768.0
            q = s16[:, 1].astype(np.float32) / 32768.0
            del frames, s16
            z = (i - i.mean()) + 1j * (q - q.mean())
            del i, q
            z = _shift_resample(z.astype(np.complex64), rate, -offset if conj else offset, NARROW_RATE)
            pk = float(np.max(np.abs(z))) if len(z) else 0.0
            z = z / (pk or 1.0) * 0.8
            wav_write_iq(dst, z.real, z.imag, NARROW_RATE)
            src.unlink(missing_ok=True)
            p["rec_center_hz"] = rf / (1.0 + ppm * 1e-6)
        else:
            shutil.move(str(src), str(dst))
    except Exception as e:
        _applog("WARN", "scanner", "recording_finalize_failed", file=src.name, error=f"{type(e).__name__}: {e}")
        try:
            shutil.move(str(src), str(dst))
        except Exception:
            return p
    p["recording_path"] = str(dst)
    return p


def wav_write_iq(path, i, q, rate):
    i16 = np.clip(i * 32767, -32768, 32767).astype("<i2")
    q16 = np.clip(q * 32767, -32768, 32767).astype("<i2")
    inter = np.empty(len(i16) * 2, dtype="<i2")
    inter[0::2] = i16
    inter[1::2] = q16
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(inter.tobytes())


def recording_name(band, rf_hz):
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", str(band))
    return f"{now}_{safe}_{int(round(rf_hz))}Hz.wav"


# ------------------------------------------------------------------ PMSDR

_MIXER_OK = set()


def capture_input(card, want="Line"):
    """Aufnahme-Eingang der PMSDR-Soundkarte auf Line stellen (die PMSDR liefert I/Q mit Line-Pegel). Nach dem
    Umstecken (anderer USB-Anschluss, Hub) stellt ALSA die Karte oft auf den Vorgabewert „Mic“ zurück – dann kommt
    praktisch nichts an (so geschehen: −89 dBFS auf allen Bändern). Einmal je Karte und Prozess; Karten ohne
    Eingangswahl bleiben unberührt. want="" schaltet das ab (Einstellung alsa_capture_source in scanner.json)."""
    if not want or card in _MIXER_OK:
        return None
    _MIXER_OK.add(card)
    try:
        r = subprocess.run(["amixer", "-c", str(card), "cget", "name=PCM Capture Source"], capture_output=True,
                           text=True, timeout=5)
        if r.returncode != 0:
            return None
        items = dict(re.findall(r"Item #(\d+) '([^']+)'", r.stdout))
        cur = re.search(r": values=(\d+)", r.stdout)
        cur = items.get(cur.group(1)) if cur else None
        if want not in items.values() or cur == want:
            return None
        subprocess.run(["amixer", "-q", "-c", str(card), "cset", "name=PCM Capture Source", want], timeout=5)
        subprocess.run(["amixer", "-q", "-c", str(card), "cset", f"name={want} Capture Switch", "on"], timeout=5)
        _applog("WARN", "scanner", "pmsdr_input_set", card=card, was=cur, now=want,
                hint="Aufnahme-Eingang der Soundkarte stand nicht auf Line – umgestellt")
        return cur
    except Exception:
        return None


class PmsdrDevice:
    name = "pmsdr"

    def __init__(self, cfg):
        self.cfg = cfg
        self.rate = int(cfg["sample_rate"])
        self.card, self.dev = self._find_alsa(cfg["alsa_name"], int(cfg["alsa_device"]))
        capture_input(self.card, cfg.get("alsa_capture_source", "Line"))
        self.fifo_fd = self._open_fifo(cfg["fifo"])
        self.center = None

    @staticmethod
    def _find_alsa(name, device):
        r = subprocess.run(["env", "LC_ALL=C", "arecord", "-l"], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("arecord -l fehlgeschlagen")
        for line in r.stdout.splitlines():
            m = re.match(r"(?:card|karte) (\d+): (\S+)", line, re.I)
            if m and name.lower() in line.lower():
                return int(m.group(1)), device
        # Name nicht gefunden: Karte über die USB-Kennung suchen (ALSA benennt sie je nach Kernel anders)
        ids, _ = _pmsdr_audio_cfg()
        if ids is None:                                   # Vorgabe: Aureon, sonst eine UCA202 (nicht die des Funkgeräts)
            cc = codec_cards()
            if cc and not any(f.read_text().strip().lower() in ("0ccd:00b1",) for f in ASOUND.glob("card*/usbid")
                              if f.exists()):
                return cc[0], device
        ids = ids or USB_IDS["aureon"]
        for f in sorted(ASOUND.glob("card*/usbid")):
            try:
                vid, pid = f.read_text().strip().lower().split(":")
            except Exception:
                continue
            if (vid, pid) in ids:
                return int(f.parent.name[4:]), device
        usb_there = any((d / "idVendor").exists() and ((d / "idVendor").read_text().strip(), (d / "idProduct").read_text().strip()) in ids
                        for d in Path("/sys/bus/usb/devices").glob("*") if (d / "idProduct").exists())
        if usb_there:
            raise RuntimeError(f"Soundkarte '{name}' steckt (USB), wird aber nicht als Soundkarte erkannt – "
                               "Stecker der Soundkarte ziehen und neu stecken oder den Pi neu starten")
        raise RuntimeError(f"Soundkarte '{name}' nicht gefunden – ist die Soundkarte der PMSDR (Aureon oder Behringer UCA202) angesteckt?")

    @staticmethod
    def _open_fifo(path, wait_s=20.0):
        """FIFO zum PMSDR-Steuerprogramm öffnen. Liest dort gerade niemand (Programm startet
        neu oder läuft nicht), liefert der Kernel ENXIO – dann bis zu wait_s warten."""
        p = Path(path)
        t0 = time.time()
        while True:
            if p.exists() and stat.S_ISFIFO(p.stat().st_mode):
                try:
                    return os.open(str(p), os.O_WRONLY | os.O_NONBLOCK)
                except OSError as e:
                    if e.errno not in (6,):            # ENXIO: kein Leser
                        raise
            if time.time() - t0 > wait_s:
                raise RuntimeError(pmsdr_control_problem() or "PMSDR-Steuerung antwortet nicht – PMSDR ab- und wieder anstecken")
            time.sleep(0.5)

    def tune(self, center):
        if not 10_000 <= int(center) <= 60_000_000:       # PMSDR: bis 55 MHz (darüber rechnet der Si570 falsch)
            raise ValueError(f"{int(center) / 1e6:.3f} MHz liegt außerhalb der PMSDR (bis 55 MHz)")
        cmd = f"f {int(center)}\n".encode("ascii")
        try:
            os.write(self.fifo_fd, cmd)
        except OSError:
            # Steuerprogramm wurde neu gestartet (z. B. nach USB-Reset): neu verbinden, einmal wiederholen
            try:
                os.close(self.fifo_fd)
            except OSError:
                pass
            _applog("WARN", "scanner", "pmsdr_fifo_reconnect", fifo=self.cfg["fifo"])
            self.fifo_fd = self._open_fifo(self.cfg["fifo"])
            os.write(self.fifo_fd, cmd)
        self.center = int(center)
        time.sleep(float(self.cfg.get("settle_seconds", 0.25)))

    def capture(self, seconds):
        # Genau N Abtastwerte (-s) statt „seconds schlafen, dann abbrechen“: arecord braucht am Pi
        # bis über eine Sekunde zum Öffnen der Soundkarte – vorher kam bei 3 s nur ~1,5 s Audio an.
        frames = int(round(self.rate * seconds))
        cmd = ["arecord", "-q", "-D", f"plughw:{self.card},{self.dev}", "-f", "S16_LE",
               "-r", str(self.rate), "-c", "2", "-t", "raw", "-s", str(frames)]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            raw, _ = p.communicate(timeout=seconds + 8)
        except subprocess.TimeoutExpired:
            p.kill()
            raw, _ = p.communicate()
        if len(raw) < frames * 4 * 0.9:
            raise RuntimeError(f"Zu wenig Audiodaten: {len(raw)} von {frames * 4} Byte")
        s = np.frombuffer(raw, dtype="<i2")
        s = s[: len(s) // 2 * 2].reshape(-1, 2)
        i = s[:, 0].astype(np.float64) / 32768.0
        q = s[:, 1].astype(np.float64) / 32768.0
        return i - i.mean(), q - q.mean()

    def capture_slot(self, slot_s, lead_s=2.0):
        """Genau einen FT8/FT4-Takt aufnehmen, beginnend auf der UTC-Taktgrenze.
        arecord startet vorher (braucht am Pi > 1 s); der Anfang wird über die Ankunftszeit
        der ersten Daten bestimmt und passend abgeschnitten. Rückgabe (i, q, taktbeginn_unix)."""
        T = math.ceil((time.time() + lead_s) / slot_s) * slot_s
        cmd = ["arecord", "-q", "-D", f"plughw:{self.card},{self.dev}", "-f", "S16_LE",
               "-r", str(self.rate), "-c", "2", "-t", "raw"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        block = int(self.rate) // 20                       # 50 ms
        fd = p.stdout.fileno()
        try:
            first = read_exact(fd, block * 4, "arecord (PMSDR)", wait=NO_DATA_S + 2)   # Soundkarte öffnen dauert
            if not first:
                raise RuntimeError("arecord liefert keine Daten")
            t0 = time.time() - (len(first) // 4) / self.rate   # Zeit des ersten Abtastwerts
            if t0 > T - 0.2:
                # Soundkarte zu spät offen – nächsten Takt nehmen
                T += slot_s
            parts = [first]
            total = len(first) // 4
            end = T + slot_s + 0.3
            while t0 + total / self.rate < end:
                b = read_exact(fd, block * 4, "arecord (PMSDR)")
                if not b:
                    raise RuntimeError("arecord abgebrochen")
                parts.append(b)
                total += len(b) // 4
        finally:
            _stop_proc(p, signal.SIGTERM)
        s = np.frombuffer(b"".join(parts), dtype="<i2")
        s = s[: len(s) // 2 * 2].reshape(-1, 2)
        k = int(round((T - t0) * self.rate))
        s = s[k: k + int(slot_s * self.rate)]
        i = s[:, 0].astype(np.float64) / 32768.0
        q = s[:, 1].astype(np.float64) / 32768.0
        return i - i.mean(), q - q.mean(), T

    def record(self, center, seconds, band, rf_hz, mode=None):
        """Aufnahme auf der Scan-Mitte (die Aufnahme deckt das ganze 48-kHz-Fenster ab)."""
        self.tune(center)
        path = stage_dir() / recording_name(band, rf_hz)        # erst im RAM (finalize_recording)
        cmd = ["arecord", "-q", "-D", f"plughw:{self.card},{self.dev}", "-f", "S16_LE",
               "-r", str(self.rate), "-c", "2", "-d", str(int(math.ceil(seconds))), str(path)]
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            raise RuntimeError("Trefferaufnahme fehlgeschlagen: " + r.stderr.strip())
        return str(path), int(center)

    def rerecord(self, path, center, seconds, rf_hz, mode=None):
        Path(path).unlink(missing_ok=True)
        self.tune(center)
        cmd = ["arecord", "-q", "-D", f"plughw:{self.card},{self.dev}", "-f", "S16_LE",
               "-r", str(self.rate), "-c", "2", "-d", str(int(math.ceil(seconds))), str(path)]
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            raise RuntimeError("Langaufnahme fehlgeschlagen: " + r.stderr.strip())
        return int(center)

    def close(self):
        try:
            os.close(self.fifo_fd)
        except Exception:
            pass


# ------------------------------------------------------------------ RTL-Hilfen

RTL_USB_IDS = {("0bda", "2838"), ("0bda", "2832")}
USBDEVFS_RESET = ord("U") << 8 | 20


def _applog(level, comp, event, **kw):
    try:
        from applog import log
        log(level, comp, event, **kw)
    except Exception:
        pass


def rtl_holders():
    """Andere Prozesse, die typischerweise den Stick belegen."""
    names = ("rtl_fm", "rtl_sdr", "rtl_tcp", "rtl_test", "rtl_power", "rtl_433", "dump1090",
             "readsb", "SoapySDRServer", "gqrx", "openwebrx")
    out = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit() or int(d.name) == os.getpid():
            continue
        try:
            cmd = (d / "cmdline").read_bytes().split(b"\0")
            exe = os.path.basename(cmd[0].decode(errors="replace")) if cmd and cmd[0] else ""
        except Exception:
            continue
        if exe in names:
            try:
                state = (d / "stat").read_text().rsplit(")", 1)[1].split()[0]
            except Exception:
                state = "?"
            out.append(f"{exe} (PID {d.name}{', hängt im Kernel' if state == 'D' else ''})")
    return out


def kill_orphan_rtl():
    """Verwaiste rtl_sdr/rtl_fm (Elternprozess weg, z. B. nach abgebrochenem Scan) beenden."""
    killed = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / "cmdline").read_bytes().split(b"\0")
            exe = os.path.basename(cmd[0].decode(errors="replace")) if cmd and cmd[0] else ""
            if exe not in ("rtl_sdr", "rtl_fm"):
                continue
            st = (d / "stat").read_text()
            ppid = int(st.rsplit(")", 1)[1].split()[1])
            if ppid != 1 or d.stat().st_uid != os.getuid():
                continue
            os.kill(int(d.name), signal.SIGINT)
            killed.append(f"{exe} (PID {d.name})")
        except Exception:
            continue
    if killed:
        time.sleep(1.5)
    return killed


def rtl_diagnose(stderr, hung, got, expected, index=0):
    """Aus der rtl_sdr-Ausgabe eine verständliche Ursache machen."""
    e = stderr or ""
    if "No supported devices" in e:
        return "kein Stick gefunden (USB-Kabel/Port prüfen, lsusb)"
    if "usb_claim_interface" in e or "Failed to open" in e:
        h = rtl_holders()
        return "Stick belegt" + (f" von {', '.join(h)}" if h else " (anderes Programm oder DVB-Kerneltreiber)")
    if "Kernel driver is active" in e:
        return "DVB-Kerneltreiber aktiv – dvb_usb_rtl28xxu sperren"
    if hung and "async mode" in e:
        return (f"Stick geöffnet, aber USB-Datenstrom bleibt stehen ({got} von {expected} Bytes) – "
                "typisch für hängenden Stick, Stromversorgung oder USB-Port")
    if hung:
        h = rtl_holders()
        return ("rtl_sdr hängt schon beim Öffnen" + (f"; außerdem laufen {', '.join(h)}" if h else "")
                + (f" – Ausgabe: {e.strip().splitlines()[-1]}" if e.strip() else ""))
    return f"nur {got} von {expected} Bytes" + (f" – {e.strip().splitlines()[-1]}" if e.strip() else "")


def usb_reset_rtl(index=0, node=None):
    """RTL-Stick per USBDEVFS_RESET neu anmelden (wie Ab- und Anstecken).
    Braucht Schreibrecht auf /dev/bus/usb/… – die udev-Regel des Pakets rtl-sdr
    gibt das der Gruppe plugdev, in der der Pi-Benutzer normalerweise ist."""
    found = [node] if node else []
    for d in ([] if node else sorted(Path("/sys/bus/usb/devices").glob("*"))):
        try:
            vid = (d / "idVendor").read_text().strip()
            pid = (d / "idProduct").read_text().strip()
        except Exception:
            continue
        if (vid, pid) in RTL_USB_IDS:
            bus = int((d / "busnum").read_text())
            dev = int((d / "devnum").read_text())
            found.append(f"/dev/bus/usb/{bus:03d}/{dev:03d}")
    if not found:
        return False, "kein RTL-Stick im USB-Baum gefunden"
    node = node or found[min(int(index) if str(index).isdigit() else 0, len(found) - 1)]
    try:
        fd = os.open(node, os.O_WRONLY)
        try:
            fcntl.ioctl(fd, USBDEVFS_RESET, 0)
        finally:
            os.close(fd)
        return True, node
    except PermissionError:
        return False, f"keine Rechte auf {node} (Benutzer in Gruppe plugdev?)"
    except OSError as ex:
        return False, f"{node}: {ex}"


# ------------------------------------------------------------------ RTL-SDR

class RtlDevice:
    name = "rtlsdr"

    def __init__(self, cfg):
        self.cfg = cfg
        self.rate = int(cfg.get("sample_rate", 1024000))
        rtl = cfg.get("rtlsdr", {}) if isinstance(cfg.get("rtlsdr"), dict) else {}
        self.binary = rtl.get("binary", "rtl_sdr")
        import sticks as STK
        sp = STK.rtl_params(rtl)                  # Haupt-Stick über Seriennummer, eigener ppm/Verstärkung
        self.index = sp["d"]                      # "-d"-Argument: Seriennummer oder Nummer
        self.node = sp["node"]
        self.gain = sp["gain"]                    # 0 = automatisch
        self.ppm = int(sp["ppm"])
        self.bias_t = bool(rtl.get("bias_t", False))
        self.center = None
        if shutil.which(self.binary) is None:
            raise RuntimeError(f"'{self.binary}' nicht gefunden – Paket rtl-sdr installieren (sudo apt install rtl-sdr)")
        killed = kill_orphan_rtl()
        if killed:
            _applog("WARN", "scanner", "rtl_orphans_killed", processes=killed)

    def tune(self, center):
        self.center = int(center)   # rtl_sdr stimmt beim Start ab

    def _run_once(self, cmd, n, timeout):
        """rtl_sdr einmal starten. Rückgabe (rohdaten, stderr, hing_fest)."""
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            raw, err = p.communicate(timeout=timeout)
            return raw, err.decode(errors="replace"), False
        except subprocess.TimeoutExpired:
            pass
        # Erst SIGINT: rtl_sdr bricht den USB-Datenstrom dann sauber ab und gibt den
        # Stick frei. Ein hartes SIGKILL (wie bisher über subprocess.run) lässt den
        # RTL2832U gern in einem Zustand zurück, in dem auch der nächste Start hängt.
        raw, err = b"", b""
        for sig, wait in ((signal.SIGINT, 3), (signal.SIGTERM, 2), (signal.SIGKILL, 2)):
            try:
                p.send_signal(sig)
                raw, err = p.communicate(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                continue
            except Exception:
                break
        return raw or b"", (err or b"").decode(errors="replace"), True

    def _grab(self, center, seconds):
        n = int(self.rate * seconds)
        cmd = [self.binary, "-f", str(int(center)), "-s", str(self.rate), "-n", str(n),
               "-d", str(self.index), "-p", str(self.ppm)]
        check_yield()
        heartbeat()
        ds = list(getattr(self, "ds_flags", None) or [])
        cmd += ds                                  # Kurzwelle: Direktabtastung (Tuner umgangen, keine Verstärkung)
        if self.gain and not ds:
            cmd += ["-g", str(self.gain)]
        if self.bias_t:
            cmd += ["-T"]
        cmd.append("-")
        # Normal braucht rtl_sdr ~1 s zum Öffnen + die Aufnahmezeit
        timeout = seconds * 1.5 + 6
        problems = []
        for attempt in (1, 2):
            raw, err, hung = self._run_once(cmd, n, timeout)
            if len(raw) >= n * 2 * 0.5:
                if attempt > 1:
                    _applog("WARN", "scanner", "rtl_recovered", attempt=attempt, problems=problems)
                # float32 reicht für 8-Bit-Daten und halbiert den Speicher (wichtig am Pi)
                u = np.frombuffer(raw, dtype=np.uint8)[: len(raw) // 2 * 2].reshape(-1, 2)
                i = u[:, 0].astype(np.float32); i -= 127.5; i /= 127.5
                q = u[:, 1].astype(np.float32); q -= 127.5; q /= 127.5
                del raw, u
                i -= i.mean(); q -= q.mean()
                return i, q
            diag = rtl_diagnose(err, hung, len(raw), n * 2, self.index)
            problems.append(diag)
            _applog("WARN", "scanner", "rtl_no_data", attempt=attempt, freq_hz=int(center),
                    hung=hung, bytes=len(raw), expected=n * 2, diagnosis=diag,
                    stderr=" | ".join(err.strip().splitlines()[-6:]))
            if diag.startswith("Stick belegt von"):
                break   # ein lebender Prozess hält ihn – ein Reset würde dem nur den Stick wegziehen
            if attempt == 1:
                ok, how = usb_reset_rtl(self.index, node=self.node)
                _applog("INFO" if ok else "WARN", "scanner", "rtl_usb_reset", ok=ok, detail=how)
                time.sleep(2.0 if ok else 0.5)
        if any("usb_open error -3" in str(x) or "LIBUSB_ERROR_ACCESS" in str(x) for x in problems):
            raise RuntimeError("RTL-SDR: keine Zugriffsrechte auf den Stick (usb_open error -3) – udev-Regel fehlt: "
                               "bin/update.sh ausführen bzw. im Dashboard „Jetzt aktualisieren“, dann den Stick neu anstecken")
        raise RuntimeError("RTL-SDR liefert keine Daten: " + problems[-1])

    def capture(self, seconds):
        return self._grab(self.center, seconds)

    def _slice(self, i, q, center, rf_hz, out_rate):
        """48-kHz-Ausschnitt (oder breiter) um rf_hz aus dem breiten Fenster herausrechnen.
        Stückweise mit Überlappung, damit auch 10-s-Aufnahmen am Pi nicht den Speicher sprengen."""
        shift = float(rf_hz) - float(center)
        g = math.gcd(int(out_rate), int(self.rate))
        up, down = int(out_rate) // g, int(self.rate) // g
        pad = 20 * down                       # >= halbe Filterlänge von resample_poly (10*max(up,down))
        chunk = max(down, (262144 // down) * down)
        n_total = len(i)
        out = []
        for s0 in range(0, n_total, chunk):
            a = max(0, s0 - pad)
            b = min(n_total, s0 + chunk + pad)
            n = np.arange(a, b, dtype=np.float64)
            z = (i[a:b].astype(np.complex64) + 1j * q[a:b].astype(np.complex64)) * \
                np.exp(-2j * np.pi * shift * n / self.rate).astype(np.complex64)
            y = resample_poly(z, up, down)
            lo = (s0 - a) * up // down
            hi = lo + (min(n_total, s0 + chunk) - s0) * up // down
            out.append(y[lo:hi].astype(np.complex64))
        z = np.concatenate(out) if out else np.zeros(0, np.complex64)
        peak = float(np.max(np.abs(z))) if len(z) else 0.0
        z = z / (peak or 1.0) * 0.8
        return z.real.astype(np.float64), z.imag.astype(np.float64)

    def record(self, center, seconds, band, rf_hz, mode=None):
        """Breite Aufnahme, dann Ausschnitt um den Treffer; Aufnahme-Mitte = rf_hz."""
        out_rate = SLICE_RATE.get(mode or "", 48000)
        i, q = self._grab(center, seconds)
        ri, rq = self._slice(i, q, center, rf_hz, out_rate)
        path = stage_dir() / recording_name(band, rf_hz)        # erst im RAM (finalize_recording)
        wav_write_iq(path, ri, rq, out_rate)
        return str(path), int(round(rf_hz))

    def rerecord(self, path, center, seconds, rf_hz, mode=None):
        out_rate = SLICE_RATE.get(mode or "", 48000)
        i, q = self._grab(center, seconds)
        ri, rq = self._slice(i, q, center, rf_hz, out_rate)
        Path(path).unlink(missing_ok=True)
        wav_write_iq(path, ri, rq, out_rate)
        return int(round(rf_hz))

    def close(self):
        pass


def effective_config(base_cfg, band):
    """Gerätespezifische Vorgaben + Band-Overrides über die globale Konfiguration legen."""
    device = str(band.get("device", "pmsdr"))
    cfg = dict(base_cfg)
    for k, v in DEVICE_DEFAULTS.get(device, {}).items():
        if v is None:
            continue
        if device != "pmsdr":
            cfg[k] = v
    cfg.update(band.get("overrides", {}) or {})
    cfg["device"] = device
    return cfg


RTL_TUNER_MIN = 24_000_000                                # ab hier hört der Tuner des Sticks


class RtlHfDevice:
    """Kurzwelle mit dem RTL-Stick – sieht für den Scanner aus wie die PMSDR: 48-kHz-I/Q-Fenster um die Mitte, gleiche
    Methoden (tune, capture, capture_slot, record, rerecord). Unter 24 MHz per Direktabtastung (Q-Zweig, am Tuner vorbei,
    keine Verstärkung), ab 24 MHz über den Tuner mit der eingestellten Verstärkung wie Live und die Bakenrunde (1.8.280 –
    vorher auch 12, 11 und 10 m per Direktabtastung, und die endet bei 28,8 MHz: 10 m war nur halb dabei).
    Der Stick nimmt mit 240 kS/s auf, 60 kHz neben der Mitte abgestimmt (kein Gleichanteil/IF-Rest in der
    Fenstermitte), daraus wird das 48-kHz-Fenster herausgerechnet. Damit laufen Sprach-, FT8-, CW-, RTTY- und
    SSTV-Erkennung unverändert. Daten kommen in der I/Q-Lage der PMSDR (iq_conjugate), so dass alle Leser
    der Aufnahmen – Dashboard, Dekoder – sie wie PMSDR-Aufnahmen behandeln."""
    name = "rtlhf"
    WIDE = 240000
    OFFSET = 60000
    _below, _ds, _gain = 0, [], None                       # Direktabtastung unter _below Hz mit diesen Schaltern

    def __init__(self, cfg):
        import sdrcaps as SC
        self.cfg = cfg
        self.rate = 48000
        self.center = None
        self.rtl = RtlDevice(dict(cfg, sample_rate=self.WIDE))
        self._gain = self.rtl.gain
        try:
            import sticks as STK
            main = STK.effective_main()
        except Exception:
            main = None
        if main and SC.caps(main).get("hf") == "upconverter":
            # 1.8.273: RTL-SDR Blog V4/V4L – Aufwärtsmischer, keine Direktabtastung; Verstärkung wie auf UKW
            ok, why = SC.hf_ok(main)
            if not ok:
                raise RuntimeError(f"Kurzwelle mit dem Stick: {why}")
            self._path(0)
        else:
            self._below, self._ds = RTL_TUNER_MIN, list(SC.tool_flags().get("rtl_sdr") or [])
            self._path(0 if self._ds else RTL_TUNER_MIN)
        self.conj = bool(cfg.get("iq_conjugate", False))   # Lage wie bei der PMSDR liefern

    def _path(self, center):
        """Weg durch den Stick für diese Frequenz: Direktabtastung oder Tuner mit Verstärkung."""
        direct = center < self._below
        if direct and not self._ds:
            raise RuntimeError("Kurzwelle mit dem Stick: der installierte Treiber kann keine Direktabtastung (rtl_sdr ohne -D)")
        self.rtl.ds_flags = list(self._ds) if direct else []
        self.rtl.gain = None if direct else self._gain

    def tune(self, center):
        self.center = int(center)
        self._path(self.center)

    def _tuner_flags(self):
        """Direktabtastung: ihre Schalter, keine Verstärkung; über den Tuner: Verstärkung des Sticks."""
        ds = list(self.rtl.ds_flags or [])
        return ds if ds else (["-g", str(self.rtl.gain)] if self.rtl.gain else [])

    def _to48(self, i, q):
        zi, zq = self.rtl._slice(i, q, self.center + self.OFFSET, self.center, self.rate)
        zi, zq = np.asarray(zi, dtype=np.float64), np.asarray(zq, dtype=np.float64)
        if self.conj:
            zq = -zq
        return zi - zi.mean(), zq - zq.mean()

    def capture(self, seconds):
        """seconds Sekunden als 48-kHz-Fenster. Kurze Stücke über _grab (mit dessen Erholung bei hängendem
        Stick), lange (SSTV bis 120 s) als Datenstrom Sekunde für Sekunde heruntergerechnet – sonst lägen
        bei 120 s rund 300 MB Rohdaten im Speicher."""
        if seconds <= 12:
            i, q = self.rtl._grab(self.center + self.OFFSET, seconds + 0.05)
            return self._to48(i, q)
        return self._recover("Aufnahme", lambda: self._stream(seconds))

    def _recover(self, what, fn):
        """fn() ausführen; liefert der Stick keine Daten, einmal per USB neu anmelden (wie Ab- und Anstecken)
        und wiederholen – wie bei kurzen Aufnahmen (_grab). Vorher blieb ein hängender Stick hängen, bis der Pi
        neu startete; jeder Scan stand 10 min still (1.8.29)."""
        try:
            return fn()
        except StickNoData as e:
            first = str(e)
        _applog("WARN", "scanner", "rtl_no_data", attempt=1, freq_hz=int((self.center or 0) + self.OFFSET),
                hung=True, bytes=0, diagnosis=f"Kurzwelle, {first}")
        kill_orphan_rtl()
        ok, how = usb_reset_rtl(self.rtl.index, node=self.rtl.node)
        _applog("INFO" if ok else "WARN", "scanner", "rtl_usb_reset", ok=ok, detail=how)
        time.sleep(2.0 if ok else 0.5)
        try:
            out = fn()
        except StickNoData as e:
            raise RuntimeError(f"RTL-Stick liefert keine Daten (Kurzwelle, {what}) – auch nach dem USB-Neustart "
                               f"nicht ({e}). Stick ab- und wieder anstecken.") from None
        _applog("WARN", "scanner", "rtl_recovered", attempt=2, problems=[first])
        return out

    def _stream(self, seconds):
        import select
        from scipy.signal import resample_poly
        rate = self.WIDE
        g = math.gcd(self.rate, rate)
        up, down = self.rate // g, rate // g
        pad = 20 * down
        n_total = int(rate * seconds)
        cmd = [self.rtl.binary, "-f", str(int(self.center + self.OFFSET)), "-s", str(rate), "-n", str(n_total),
               "-d", str(self.rtl.index), "-p", str(self.rtl.ppm)] + self._tuner_flags() + \
              (["-T"] if self.rtl.bias_t else []) + ["-"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        fd = p.stdout.fileno()
        out, tail, n_done, buf = [], None, 0, bytearray()
        w = 2.0 * np.pi * self.OFFSET / rate                  # Fenstermitte liegt OFFSET unter der Abstimmung
        try:
            while n_done < n_total:
                if yield_requested():                 # Überflug wartet: das bisher Aufgenommene behalten
                    break
                heartbeat()                           # lange Aufnahmen (SSTV bis 120 s): Lebenszeichen
                r, _, _ = select.select([fd], [], [], NO_DATA_S)
                if not r:
                    raise StickNoData(f"Datenstrom, {NO_DATA_S:.0f} s keine Daten")
                chunk = os.read(fd, 1 << 18)
                if not chunk:
                    break
                buf += chunk
                if len(buf) < rate * 2 and n_done + len(buf) // 2 < n_total:
                    continue
                k = len(buf) // 2 * 2
                u = np.frombuffer(bytes(buf[:k]), dtype=np.uint8).reshape(-1, 2)
                del buf[:k]
                z = ((u[:, 0].astype(np.float32) - 127.5) + 1j * (u[:, 1].astype(np.float32) - 127.5)) / 127.5
                n = np.arange(n_done, n_done + len(z), dtype=np.float64)
                z = (z * np.exp(1j * np.mod(w * n, 2 * np.pi))).astype(np.complex64)
                zz = z if tail is None else np.concatenate([tail, z])
                y = resample_poly(zz, up, down)
                skip = 0 if tail is None else len(tail) * up // down
                out.append(y[skip:skip + len(z) * up // down].astype(np.complex64))
                tail = z[-pad:]
                n_done += len(z)
        finally:
            _stop_proc(p)
        y = np.concatenate(out) if out else np.zeros(0, np.complex64)
        zi, zq = y.real.astype(np.float64), y.imag.astype(np.float64)
        if self.conj:
            zq = -zq
        return zi - (zi.mean() if len(zi) else 0), zq - (zq.mean() if len(zq) else 0)

    def capture_slot(self, slot_s, lead_s=2.0):
        """Genau einen FT8/FT4-Takt ab der UTC-Taktgrenze (wie bei der PMSDR): rtl_sdr läuft vorher an,
        der Anfang wird über die Ankunftszeit der ersten Daten bestimmt. Hängt der Stick: USB-Neustart, einmal neu."""
        return self._recover("FT8-Takt", lambda: self._capture_slot(slot_s, lead_s))

    def _capture_slot(self, slot_s, lead_s=2.0):
        rate = self.WIDE
        T = math.ceil((time.time() + lead_s + 1.0) / slot_s) * slot_s
        cmd = [self.rtl.binary, "-f", str(int(self.center + self.OFFSET)), "-s", str(rate), "-d", str(self.rtl.index),
               "-p", str(self.rtl.ppm)] + self._tuner_flags() + (["-T"] if self.rtl.bias_t else []) + ["-"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        fd = p.stdout.fileno()
        block = rate // 20
        try:
            heartbeat()
            first = read_exact(fd, block * 2, "FT8-Takt")
            if not first:
                raise RuntimeError("rtl_sdr liefert keine Daten")
            t0 = time.time() - (len(first) // 2) / rate
            if t0 > T - 0.2:
                T += slot_s
            parts, total = [first], len(first) // 2
            end = T + slot_s + 0.3
            while t0 + total / rate < end:
                check_yield()
                b = read_exact(fd, block * 2, "FT8-Takt")
                if not b:
                    raise RuntimeError("rtl_sdr abgebrochen")
                parts.append(b)
                total += len(b) // 2
            heartbeat()
        finally:
            _stop_proc(p)
        u = np.frombuffer(b"".join(parts), dtype=np.uint8)
        u = u[: len(u) // 2 * 2].reshape(-1, 2)
        k = int(round((T - t0) * rate))
        u = u[k: k + int(slot_s * rate)]
        i = (u[:, 0].astype(np.float32) - 127.5) / 127.5
        q = (u[:, 1].astype(np.float32) - 127.5) / 127.5
        zi, zq = self._to48(i, q)
        return zi, zq, T

    def record(self, center, seconds, band, rf_hz, mode=None):
        self.tune(center)
        path = stage_dir() / recording_name(band, rf_hz)        # erst im RAM (finalize_recording)
        i, q = self.capture(seconds)
        wav_write_iq(path, i, q, self.rate)
        return str(path), int(center)

    def rerecord(self, path, center, seconds, rf_hz, mode=None):
        self.tune(center)
        i, q = self.capture(seconds)
        wav_write_iq(path, i, q, self.rate)
        return int(center)

    def close(self):
        pass


class RtlNarrowDevice(RtlHfDevice):
    """UKW/UHF mit dem RTL-Stick als schmales 48-kHz-Fenster (1.8.151) – für die SSTV-Wache auf 6 m, 2 m und 70 cm:
    wie RtlHfDevice (240 kS/s, 60 kHz neben der Mitte abgestimmt, Datenstrom bei langen Aufnahmen), aber über den
    Tuner mit der eingestellten Verstärkung statt Direktabtastung. So braucht eine 2-min-Aufnahme ~90 MB statt ~2 GB."""
    name = "rtlvhf"

    def __init__(self, cfg):
        self.cfg = cfg
        self.rate = 48000
        self.center = None
        self.rtl = RtlDevice(dict(cfg, sample_rate=self.WIDE))
        self._gain = self.rtl.gain
        self._path(0)
        self.conj = bool(cfg.get("iq_conjugate", False))


def _beacon_holds_stick():
    """Bakenrunde mit dem Stick (1.8.243, data/beacon_stick.lock frisch)?"""
    try:
        return time.time() - (BASE / "data" / "beacon_stick.lock").stat().st_mtime < 60
    except OSError:
        return False


def open_device(name, cfg):
    if name in ("rtlhf", "rtlsdr", "rtlvhf") and _beacon_holds_stick():
        raise RuntimeError("Stick belegt: die Bakenrunde läuft – der Scan startet danach")
    if name == "rtlhf":
        lk = BASE / "data" / "live.lock"
        if lk.exists() and (time.time() - lk.stat().st_mtime) < 120:
            raise RuntimeError("Stick belegt: Live-Empfang läuft – erst im Dashboard unter Live stoppen")
        return RtlHfDevice(cfg)
    if name in ("rtlsdr", "rtlvhf"):
        lk = BASE / "data" / "live.lock"
        if lk.exists() and (time.time() - lk.stat().st_mtime) < 120:
            raise RuntimeError("Stick belegt: Live-Empfang läuft – erst im Dashboard unter Live stoppen")
        return RtlNarrowDevice(cfg) if name == "rtlvhf" else RtlDevice(cfg)
    return PmsdrDevice(cfg)


# ------------------------------------------------------------------ angesteckte Hardware

USB_IDS = {
    "rtlsdr": {("0bda", "2838"), ("0bda", "2832")},     # RTL2832U-Sticks
    "pmsdr_usb": {("04d8", "000c")},                     # PMSDR USB Board (IW3AUT)
    "aureon": {("0ccd", "00b1")},                        # TerraTec Aureon 7.1 USB (I/Q der PMSDR)
}
# 1.8.274: Behringer UCA202/UCA222 (TI PCM2902, Stereo-Line-Eingang) als Soundkarte der PMSDR. Denselben Baustein haben
# viele Funkgeräte eingebaut („USB Audio CODEC“) – die Soundkarte des Funkgeräts zählt deshalb nie als PMSDR-Karte.
CODEC_IDS = {("08bb", "2902")}
ASOUND = Path("/proc/asound")


def _trx_card_index():
    """ALSA-Nummer der Soundkarte, die als Funkgerät eingerichtet ist (Einstellungen → Funkgerät), sonst None."""
    try:
        st = json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
        t = (st.get("trx") or {}) if isinstance(st.get("trx"), dict) else {}
        # 1.8.276: nur ein eingerichtetes, echtes Funkgerät belegt die Karte – nicht der Hamlib-Dummy (Modell 1) und nicht
        # eine Soundkarte, die nur noch in einer ausgeschalteten Einrichtung steht
        if not t.get("enabled") or int(t.get("model") or 1027) == 1:
            return None
        a = str(t.get("audio") or "")
    except Exception:
        return None
    m = re.search(r"CARD=([^,]+)", a)
    if not m:
        return None
    try:
        name = (ASOUND / m.group(1)).resolve().name          # /proc/asound/CODEC → card2
        return int(name[4:]) if name.startswith("card") else None
    except Exception:
        return None


def codec_cards(ids=None):
    """ALSA-Nummern angesteckter PCM2902-Soundkarten ohne die des Funkgeräts (1.8.274)."""
    ids = ids or CODEC_IDS
    skip = _trx_card_index()
    out = []
    for f in sorted(ASOUND.glob("card*/usbid")):
        try:
            vid, pid = f.read_text().strip().lower().split(":")
            n = int(f.parent.name[4:])
        except Exception:
            continue
        if (vid, pid) in ids and n != skip:
            out.append(n)
    return out


def pmsdr_control_problem():
    """Warum die PMSDR-Steuerung nicht läuft – mit dem richtigen nächsten Schritt; None, wenn sie läuft."""
    if not Path("/usr/local/bin/pmsdr").exists():
        return ("PMSDR-Steuerprogramm fehlt (/usr/local/bin/pmsdr) – System → Version · Update → „Jetzt aktualisieren“ "
                "baut es, danach die PMSDR einmal ab- und wieder anstecken")
    st = _unit_state("pmsdr-control")
    if st in ("active", "activating"):
        return None
    r = subprocess.run(["systemctl", "cat", "pmsdr-control"], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        return "Dienst pmsdr-control fehlt – System → Version · Update → „Jetzt aktualisieren“ richtet ihn ein"
    return f"PMSDR-Steuerung läuft nicht (pmsdr-control: {st}) – PMSDR ab- und wieder anstecken"


def _unit_state(unit):
    try:
        r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=3)
        return r.stdout.strip() or "unbekannt"
    except Exception:
        return "unbekannt"


def _pmsdr_audio_cfg():
    """(USB-Kennungen der PMSDR-Soundkarte oder None für den eingebauten Standard, ALSA-Name)."""
    try:
        cfg = json.loads((BASE / "config" / "scanner.json").read_text(encoding="utf-8"))
    except Exception:
        return None, ""
    v = cfg.get("pmsdr_soundcard_usb")
    if v is None:
        return None, cfg.get("alsa_name", "")
    return {tuple(x.lower().split(":")) for x in v if ":" in x}, cfg.get("alsa_name", "")


_HW_CACHE = {"t": 0.0, "v": None}


def detect_hardware(max_age=10.0):
    """Welche Geräte stecken gerade? Ergebnis höchstens max_age Sekunden alt – sonst startete jede
    Statusabfrage des Dashboards mehrere systemctl-Prozesse (auf dem Pi spürbar)."""
    import time as _t
    if _HW_CACHE["v"] is not None and _t.time() - _HW_CACHE["t"] < max_age:
        return _HW_CACHE["v"]
    v = _detect_hardware()
    _HW_CACHE.update(t=_t.time(), v=v)
    return v


def _detect_hardware():
    """Welche Geräte stecken gerade? Erkennung über USB-Kennung, unabhängig vom Port."""
    seen = {k: [] for k in USB_IDS}
    fake = os.environ.get("PMSDR_FAKE_HW")          # nur zum Testen ohne Hardware: "rtlsdr,pmsdr"
    if fake is not None:
        f = {x.strip() for x in fake.split(",")}
        seen = {"rtlsdr": ["test"] if "rtlsdr" in f else [], "pmsdr_usb": ["test"] if "pmsdr" in f else [],
                "aureon": ["test"] if "pmsdr" in f else []}
    # Soundkarte der PMSDR: USB-Kennungen aus config/scanner.json (pmsdr_soundcard_usb, z. B. ["0ccd:00b1"]);
    # ohne Eintrag zählt jede ALSA-Karte, deren Name alsa_name enthält
    ids_cfg, alsa_name = _pmsdr_audio_cfg()
    usb_ids = dict(USB_IDS)
    if ids_cfg is not None:
        usb_ids["aureon"] = ids_cfg
    import sticks as STK
    for d in ([] if fake is not None else STK.sysfs().glob("*")):
        try:
            vid = (d / "idVendor").read_text().strip()
            pid = (d / "idProduct").read_text().strip()
        except Exception:
            continue
        for k, ids in usb_ids.items():
            if (vid, pid) in ids:
                seen[k].append(d.name)
    if fake is None and not seen["aureon"] and ids_cfg is None and codec_cards():
        seen["aureon"].append("uca202")                   # 1.8.274: Behringer UCA202/UCA222 an der PMSDR
    if fake is None and not seen["aureon"] and ids_cfg is not None and not ids_cfg and alsa_name:
        try:
            r = subprocess.run(["env", "LC_ALL=C", "arecord", "-l"], capture_output=True, text=True, timeout=3)
            if alsa_name.lower() in r.stdout.lower():
                seen["aureon"].append("alsa")
        except Exception:
            pass
    rtl = {"present": bool(seen["rtlsdr"]), "port": ", ".join(seen["rtlsdr"])}
    if fake is None and seen["rtlsdr"]:
        try:                                       # mehrere Sticks: zählt nur der Haupt-Stick (System → Geräte)
            import sticks as STK
            reg, present, _ = STK.sync()
            hit = STK.main_device(present, reg)
            rtl.update(present=hit is not None, port=hit[1]["port"] if hit else "", label=STK._label(hit[0]) if hit else None,
                       others=sum(1 for d in present if d["kind"] == "rtl") - (1 if hit else 0),
                       pending=sum(1 for d in present if d["kind"] == "rtl"
                                   and (reg["sticks"].get(STK.reg_key(d, reg)) or {}).get("role") is None
                                   and not (hit and STK.reg_key(d, reg) == hit[0]["key"])))
        except Exception:
            pass
    return {
        "rtlsdr": rtl,
        "pmsdr": {"present": bool(seen["pmsdr_usb"]) and bool(seen["aureon"]),
                  "usb": bool(seen["pmsdr_usb"]), "audio": bool(seen["aureon"]),
                  "control": (("fehlt" if not Path("/usr/local/bin/pmsdr").exists() else _unit_state("pmsdr-control"))
                              if seen["pmsdr_usb"] and fake is None
                              else ("active" if seen["pmsdr_usb"] else "inactive")),
                  "port": ", ".join(seen["pmsdr_usb"] + seen["aureon"])},
    }


def hf_via_rtl():
    """Kann der Haupt-Stick Kurzwelle (Direktabtastung) mit dem installierten Treiber?"""
    try:
        import sdrcaps as SC
        import sticks as STK
        main = STK.effective_main()
        return bool(main) and SC.hf_ok(main)[0]
    except Exception:
        return False


def device_choice(settings):
    """Gerätewahl aus den Einstellungen: "auto" (nach Frequenz und Antenne, 1.8.277), "pmsdr" oder "rtlsdr"."""
    v = (settings or {}).get("active_device")
    return v if v in ("auto", "rtlsdr") else "pmsdr"


def resolve_device(choice, hw=None):
    """Gewähltes Gerät, solange es steckt – sonst automatisch das andere, falls das steckt. "auto" bleibt "auto", wenn
    beide da sind (dann entscheidet receivers.pick je Frequenz), sonst wird daraus das eine Gerät."""
    hw = hw or detect_hardware()
    if choice == "auto":
        import receivers as RX
        pm, rtl = RX.pmsdr_usable(hw), hw["rtlsdr"]["present"]
        return "pmsdr" if pm and not rtl else "rtlsdr" if rtl and not pm else "auto"
    choice = "rtlsdr" if choice == "rtlsdr" else "pmsdr"
    other = "pmsdr" if choice == "rtlsdr" else "rtlsdr"
    if hw[choice]["present"] or not hw[other]["present"]:
        return choice
    return other
