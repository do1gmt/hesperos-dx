"""HAT an der Stiftleiste (1.8.234) – einrichten, nur lesend prüfen, GPS über gpsd.

Ablauf
  einrichten   nur auf Knopfdruck: der Root-Helfer /usr/local/sbin/hesperosdx-hat schaltet SPI und die serielle
               Schnittstelle ein, nimmt die Anmeldekonsole von der Schnittstelle und richtet gpsd (GPS) und chrony
               (Uhr vom GPS) ein. Danach ist ein Neustart nötig (Knopf mit Rückfrage).
  prüfen       nur lesend: antwortet der LoRa-Chip über SPI (Sync-Wort-Register lesen – es wird nichts gesendet)?
               Liefert das GPS Daten (über gpsd, sonst direkt von der Schnittstelle)? Holt die Uhr ihre Zeit vom GPS?
  Standort     „Standort vom GPS“ (Vorgabe) oder eigene Koordinaten. „Position im Advert senden“ (Vorgabe aus) gilt
               für Repeater und Room-Server auf dem HAT (kommen mit openHop).

Datenschutz: die genaue Position (GPS oder eigene Koordinaten) bleibt auf dem Pi. Das Dashboard bekommt nur den
6-stelligen Locator, ins Protokoll und ins Diagnosepaket kommt sie nie, in die Sicherung nur verschlüsselt.
"""
import json
import os
import re
import select
import socket
import subprocess
import threading
import time
from pathlib import Path

HELPER = "/usr/local/sbin/hesperosdx-hat"
RUN_STATE = Path("/run/hesperosdx-hat.json")
RUN_LOG = Path("/var/log/hesperosdx-hat.log")
SPIDEV = "/dev/spidev0.0"
DT_MODEL = Path("/proc/device-tree/model")
DT_HAT = Path("/proc/device-tree/hat")
ADVERT_STATE = Path(__file__).resolve().parent.parent / "data" / "lora_advert.json"   # letztes Advert des Repeaters (1.8.239)
CMDLINE = Path("/proc/cmdline")
GPSD = ("127.0.0.1", 2947)
MARK = "# Hesperos DX: HAT an der Stiftleiste"

MODELS = {
    "waveshare_sx1262_gnss": {"de": "Waveshare SX1262 LoRaWAN/GNSS HAT (868 MHz, GPS)",
                              "en": "Waveshare SX1262 LoRaWAN/GNSS HAT (868 MHz, GPS)", "gps": True, "lora": "SX1262"},
}
GPS_TTL, CLOCK_TTL = 15, 30
_lock = threading.Lock()
_gps = {"t": 0, "d": None}
_clock = {"t": 0, "d": None}
_probe = {"d": None}


def boot_dir():
    return Path("/boot/firmware") if Path("/boot/firmware/config.txt").exists() else Path("/boot")


def _read(p, default=""):
    try:
        return Path(p).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def pi5():
    return "Raspberry Pi 5" in _read(DT_MODEL).replace("\x00", "")


def gps_device():
    """Pi 5: GPIO 14/15 ist uart0 (/dev/ttyAMA0) – /dev/serial0 zeigt dort auf den Debug-Stecker."""
    return "/dev/ttyAMA0" if pi5() else "/dev/serial0"


def cfg(settings):
    c = (settings or {}).get("hat")
    c = c if isinstance(c, dict) else {}
    model = c.get("model") if c.get("model") in MODELS else ""
    return {"model": model, "pos_src": "own" if c.get("pos_src") == "own" else "gps",
            "has_own": own_pos(settings) is not None, "advert_pos": bool(c.get("advert_pos", False))}


def own_pos(settings):
    c = (settings or {}).get("hat")
    try:
        la, lo = float(c["own_lat"]), float(c["own_lon"])
    except (TypeError, KeyError, ValueError):
        return None
    return (la, lo) if -90 <= la <= 90 and -180 <= lo <= 180 else None


LOC_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2}([A-X]{2})?)?)?$")


def parse_pos(text):
    """„48.1234, 11.5678“, „48,1234; 11,5678“, „48.1234 11.5678“ oder ein Locator (6, 8 oder 10 Stellen).
    Rückgabe (Breite, Länge), auf 5 Nachkommastellen (gut 1 m). ValueError bei Unsinn."""
    t = str(text or "").strip()
    if LOC_RE.match(t.upper()) and len(t) >= 6:
        import satellites as SAT
        la, lo = SAT.locator_to_latlon(t.upper())
        return round(la, 5), round(lo, 5)
    m = re.fullmatch(r"\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*", t)
    if not m:
        raise ValueError("Koordinaten wie 48.1234, 11.5678 oder Locator mit 6, 8 oder 10 Stellen")
    la, lo = (float(x.replace(",", ".")) for x in m.groups())
    if not (-90 <= la <= 90 and -180 <= lo <= 180) or (la == 0 and lo == 0):
        raise ValueError("Koordinaten außerhalb des gültigen Bereichs")
    return round(la, 5), round(lo, 5)


def loc6(la, lo):
    import stations as ST
    g = ST.latlon_to_grid(la, lo)
    return g[:4] + g[4:].lower()


def helper_ok():
    return os.path.exists(HELPER)


def run_state():
    try:
        return json.loads(RUN_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def running():
    return run_state().get("state") in ("queued", "running")


def log_tail(n=40):
    try:
        return "".join(RUN_LOG.read_text(encoding="utf-8", errors="replace").splitlines(True)[-n:])
    except OSError:
        return ""


def eeprom():
    """Kennung aus dem HAT-Speicher (EEPROM) – die meisten LoRa-HATs haben keinen."""
    if not DT_HAT.is_dir():
        return None
    v = _read(DT_HAT / "vendor").replace("\x00", "").strip()
    p = _read(DT_HAT / "product").replace("\x00", "").strip()
    return (f"{v} {p}".strip()[:80]) or None


def boot_state():
    cfgtxt = _read(boot_dir() / "config.txt")
    console = bool(re.search(r"(^|\s)console=(serial0|serial1|ttyS0|ttyAMA0),", _read(CMDLINE)))
    return {"configured": MARK in cfgtxt, "spi": os.path.exists(SPIDEV), "uart": os.path.exists(gps_device()),
            "console_on_serial": console}


# ---------- GPS ----------
def _gpsd_read(addr=None, timeout=3.0):
    """Ein Blick in gpsd: Fix, Satelliten, Position. None, wenn gpsd nicht läuft."""
    try:
        s = socket.create_connection(addr or GPSD, timeout=1.0)
    except OSError:
        return None
    tpv = sky = None
    devices = []
    try:
        s.settimeout(0.4)
        s.sendall(b'?WATCH={"enable":true,"json":true};\n')
        buf, end = b"", time.time() + timeout
        while time.time() < end and not (tpv and sky):
            try:
                chunk = s.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                cls = m.get("class")
                if cls == "TPV" and "mode" in m:
                    tpv = m
                elif cls == "SKY" and ("satellites" in m or "uSat" in m):
                    sky = m
                elif cls == "DEVICES":
                    devices = m.get("devices") or []
    except OSError:
        pass
    finally:
        s.close()
    d = {"source": "gpsd", "devices": len(devices), "data": bool(tpv or sky), "fix": 0, "used": None, "seen": None}
    if tpv:
        d["fix"] = int(tpv.get("mode") or 0) if int(tpv.get("mode") or 0) >= 2 else 0
        if d["fix"] and tpv.get("lat") is not None and tpv.get("lon") is not None:
            d["lat"], d["lon"] = float(tpv["lat"]), float(tpv["lon"])
    if sky:
        sats = sky.get("satellites") or []
        d["used"] = int(sky["uSat"]) if "uSat" in sky else sum(1 for x in sats if x.get("used"))
        d["seen"] = int(sky["nSat"]) if "nSat" in sky else len(sats)
    return d


def _nmea_ok(line):
    m = re.fullmatch(r"\$([^*]+)\*([0-9A-Fa-f]{2})", line.strip())
    if not m:
        return None
    c = 0
    for ch in m.group(1):
        c ^= ord(ch)
    return m.group(1).split(",") if c == int(m.group(2), 16) else None


def _nmea_deg(v, hemi, width):
    if not v:
        return None
    d = float(v[:width]) + float(v[width:]) / 60
    return -d if hemi in ("S", "W") else d


def parse_nmea(text):
    """NMEA-Sätze (GGA, GSA, GSV) → wie _gpsd_read."""
    d = {"source": "nmea", "data": False, "fix": 0, "used": None, "seen": None}
    for line in text.splitlines():
        f = _nmea_ok(line)
        if not f or len(f[0]) < 5:
            continue
        d["data"] = True
        kind = f[0][2:]
        try:
            if kind == "GGA" and len(f) > 7:
                if f[6] and int(f[6]) > 0:
                    d["fix"] = max(d["fix"], 2)
                    la, lo = _nmea_deg(f[2], f[3], 2), _nmea_deg(f[4], f[5], 3)
                    if la is not None and lo is not None:
                        d["lat"], d["lon"] = la, lo
                if f[7]:
                    d["used"] = int(f[7])
            elif kind == "GSA" and len(f) > 2 and f[2] in ("2", "3"):
                d["fix"] = max(d["fix"], int(f[2]))
            elif kind == "GSV" and len(f) > 3 and f[3]:
                d["seen"] = max(d["seen"] or 0, int(f[3]))
        except ValueError:
            continue
    if not d["fix"]:
        d.pop("lat", None)
        d.pop("lon", None)
    return d


def _nmea_read(dev, timeout=2.5):
    """Direkt von der Schnittstelle lesen (nur wenn gpsd nicht läuft). None, wenn sie sich nicht öffnen lässt."""
    try:
        import termios
        fd = os.open(dev, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except (OSError, ImportError):
        return None
    try:
        try:
            a = termios.tcgetattr(fd)
            a[0] = a[1] = a[3] = 0
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            a[4] = a[5] = termios.B9600
            termios.tcsetattr(fd, termios.TCSANOW, a)
        except termios.error:
            pass                                          # kein echtes Gerät (Selbsttest): so lesen
        buf, end = b"", time.time() + timeout
        while time.time() < end and len(buf) < 8192:
            r, _, _ = select.select([fd], [], [], 0.2)
            if r:
                try:
                    chunk = os.read(fd, 1024)
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                buf += chunk
    finally:
        os.close(fd)
    return parse_nmea(buf.decode("ascii", "replace"))


def gps_info(force=False):
    with _lock:
        if not force and _gps["d"] is not None and time.time() - _gps["t"] < GPS_TTL:
            return _gps["d"]
    d = _gpsd_read()
    if d is None and os.path.exists(gps_device()):
        d = _nmea_read(gps_device())
    with _lock:
        _gps.update(t=time.time(), d=d)
    return d


# ---------- Uhr ----------
def parse_chrony(text):
    """chronyc -n -c sources → Zustand der GPS-Quelle und ob eine andere Quelle führt."""
    gps, other = None, False
    for line in (text or "").splitlines():
        f = line.split(",")
        if len(f) < 3:
            continue
        if f[0] == "#" and f[2] == "GPS":
            gps = {"*": "selected", "+": "combined", "-": "standby", "?": "unreachable", "x": "falseticker",
                   "~": "jitter"}.get(f[1], "unknown")
        elif f[1] == "*":
            other = True
    return {"gps": gps or "none", "other_selected": other}


def clock_info():
    with _lock:
        if _clock["d"] is not None and time.time() - _clock["t"] < CLOCK_TTL:
            return _clock["d"]
    try:
        r = subprocess.run(["chronyc", "-n", "-c", "sources"], capture_output=True, text=True, timeout=4)
        d = parse_chrony(r.stdout) if r.returncode == 0 else {"gps": "none", "chrony": False}
        d.setdefault("chrony", True)
    except (OSError, subprocess.SubprocessError):
        d = {"gps": "none", "chrony": False}
    with _lock:
        _clock.update(t=time.time(), d=d)
    return d


# ---------- LoRa-Chip ----------
def probe(runner=None):
    """Nur lesend (Root-Helfer): antwortet der SX1262 über SPI?"""
    run = runner or (lambda: subprocess.run(["sudo", "-n", HELPER, "probe"], capture_output=True, text=True, timeout=15))
    try:
        r = run()
        out = (r.stdout or "").strip().splitlines()
        d = json.loads(out[-1]) if out else {"ok": False, "error": (r.stderr or "keine Antwort").strip()[-200:]}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        d = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    d = {k: d.get(k) for k in ("ok", "chip", "sync", "error", "cs", "tcxo", "gpio_chip", "sync_ce0", "sync_gpio21")
         if k in d and (d.get(k) is not None or k == "tcxo")}
    d["ok"] = bool(d.get("ok"))
    d["t"] = time.time()
    _probe["d"] = d
    return d


def setup(model, runner=None):
    if model not in MODELS:
        raise ValueError("Unbekanntes Modell")
    if not helper_ok() and runner is None:
        raise ValueError("Das Einrichten braucht einmal „Jetzt aktualisieren“ (Hesperos-Update) – danach geht es hier")
    if running():
        raise ValueError("Das Einrichten läuft schon")
    run = runner or (lambda: subprocess.run(["sudo", "-n", HELPER, "setup", model], capture_output=True, text=True, timeout=60))
    r = run()
    if r.returncode != 0:
        raise RuntimeError(((r.stderr or r.stdout or "").strip().splitlines() or ["Einrichten fehlgeschlagen"])[-1][:200])
    _probe["d"] = None
    return run_state()


# ---------- Zusammenfassung fürs Dashboard (ohne genaue Position) ----------
def status(settings, do_probe=True):
    c = cfg(settings)
    b = boot_state()
    rs = run_state()
    out = {"cfg": c, "models": [{"id": k, "de": v["de"], "en": v["en"], "gps": bool(v.get("gps"))} for k, v in MODELS.items()],
           "eeprom": eeprom(), "boot": b, "helper": helper_ok(), "run": rs,
           "log": log_tail() if rs.get("state") == "failed" else "",
           "reboot_pending": rs.get("state") == "done" and bool(rs.get("reboot")),
           "gps_dev": gps_device()}
    lo = lora_status() if c["model"] and out["helper"] else None
    out["lora"] = lo
    lora_on = bool(lo and lo.get("active"))
    if c["model"] and b["spi"] and do_probe and out["helper"] and _probe["d"] is None and not running() and not lora_on:
        probe()
    out["probe"] = _probe["d"]
    out["chip"] = chip(settings)
    out["lora_advert"] = advert_info() if lo and lo.get("installed") else None
    g = gps_info() if c["model"] and MODELS[c["model"]].get("gps") else None
    out["gps"] = None if g is None else {k: g.get(k) for k in ("source", "data", "fix", "used", "seen")}
    if g and g.get("fix") and g.get("lat") is not None:
        out["gps"]["loc"] = loc6(g["lat"], g["lon"])
    out["clock"] = clock_info() if c["model"] else None
    pos = position(settings, g)
    own = own_pos(settings)
    out["pos"] = {"src": pos["src"], "loc": loc6(*pos["latlon"]) if pos["latlon"] else None,
                  "own_loc": loc6(*own) if own else None}
    return out


def position(settings, g=None):
    """Position, die der HAT benutzt (Repeater/Room-Server): GPS mit Fix, sonst die eigenen Koordinaten.
    Nur für den Pi selbst – nie ins Dashboard, Protokoll oder Diagnosepaket."""
    c = cfg(settings)
    own = own_pos(settings)
    if c["pos_src"] == "gps":
        g = g if g is not None else (gps_info() if c["model"] else None)
        if g and g.get("fix") and g.get("lat") is not None:
            return {"src": "gps", "latlon": (round(g["lat"], 5), round(g["lon"], 5))}
        return {"src": "own_fallback" if own else "none", "latlon": own}
    return {"src": "own" if own else "none", "latlon": own}


def diag_info(settings):
    """Fürs Diagnosepaket: wie status(), aber ohne jeden Standort (auch nicht den Locator)."""
    d = status(settings, do_probe=False)
    for k in ("gps", "pos"):
        for f in ("loc", "own_loc"):
            if isinstance(d.get(k), dict) and d[k].get(f):
                d[k][f] = "gesetzt"
    d.pop("models", None)
    return d


# ---------- openHop auf dem HAT (1.8.236, K2) ----------
# Hesperos gibt nur Werte weiter (Name, Funk, Senden ja/nein, Standort fürs Advert); Schlüssel und Passwörter erzeugt der
# Root-Helfer selbst und gibt sie nie heraus. Gesendet wird erst mit dem Haken „Senden erlauben“.
LORA_TTL = 15
_lora = {"t": 0, "d": None}
EU_NARROW = {"freq_hz": 869_618_000, "bw_hz": 62_500, "sf": 8, "cr": 8}
TX_MAX_DBM = 22                                 # SX1262 des HAT


def lora_cfg(settings):
    c = (settings or {}).get("hat")
    lc = (c or {}).get("lora") if isinstance(c, dict) else None
    lc = lc if isinstance(lc, dict) else {}
    return {"name": str(lc.get("name") or ""), "tx": bool(lc.get("tx", False))}


def chip(settings):
    """Wie der Chip angeschlossen ist (aus der letzten erfolgreichen Prüfung, gemerkt in den Einstellungen)."""
    d = _probe["d"]
    if d and d.get("ok") and d.get("cs"):
        return {"cs": d["cs"], "tcxo": d.get("tcxo"), "gpio_chip": d.get("gpio_chip")}
    c = (settings or {}).get("hat")
    ch = (c or {}).get("chip") if isinstance(c, dict) else None
    return ({"cs": ch.get("cs"), "tcxo": ch.get("tcxo"), "gpio_chip": ch.get("gpio_chip")}
            if isinstance(ch, dict) and ch.get("cs") in ("ce0", "gpio21") else None)


def default_name(settings, kind="Repeater"):
    call = str((settings or {}).get("my_call") or "").strip().upper()
    return f"{call} {kind}"[:32] if call else f"Hesperos {kind}"


def radio_from_node(me):
    """Funkwerte des USB-Nodes (Companion), sonst „EU schmal“ (869,618 MHz, 62,5 kHz, SF8, CR8)."""
    me = me or {}
    try:
        r = {"freq_hz": int(round(float(me["freq_mhz"]) * 1e6)), "bw_hz": int(round(float(me["bw_khz"]) * 1000)),
             "sf": int(me["sf"]), "cr": int(me["cr"])}
        if not (863_000_000 <= r["freq_hz"] <= 870_000_000 and 5 <= r["sf"] <= 12 and 5 <= r["cr"] <= 8):
            raise ValueError
        src = "node"
    except (KeyError, TypeError, ValueError):
        r, src = dict(EU_NARROW), "default"
    try:
        r["tx_dbm"] = max(-9, min(TX_MAX_DBM, int(me["tx_power"])))
    except (KeyError, TypeError, ValueError):
        r["tx_dbm"] = TX_MAX_DBM
    r["src"] = src
    return r


def lora_spec(settings, me=None):
    """Was an den Helfer geht (lora-config). Standort nur mit „Position im Advert senden“."""
    lc = lora_cfg(settings)
    r = radio_from_node(me)
    spec = {"name": lc["name"] or default_name(settings), "companion_name": str((me or {}).get("name") or "")[:32]
            or default_name(settings, "Bot"), "tx": lc["tx"],
            "freq_hz": r["freq_hz"], "bw_hz": r["bw_hz"], "sf": r["sf"], "cr": r["cr"], "tx_dbm": r["tx_dbm"],
            "lat": None, "lon": None}
    ch = chip(settings)
    if ch:
        spec.update(cs=ch["cs"], tcxo=ch["tcxo"])
        if ch.get("gpio_chip") is not None:
            spec["gpio_chip"] = ch["gpio_chip"]
    if cfg(settings)["advert_pos"]:
        pos = position(settings)
        if pos["latlon"]:
            spec["lat"], spec["lon"] = pos["latlon"]
    return spec


def _helper(args, data=None, timeout=30, runner=None):
    run = runner or (lambda: subprocess.run(["sudo", "-n", HELPER] + args, input=data, capture_output=True, text=True,
                                            timeout=timeout))
    return run()


def lora_status(force=False, runner=None):
    with _lock:
        if not force and _lora["d"] is not None and time.time() - _lora["t"] < LORA_TTL:
            return _lora["d"]
    try:
        r = _helper(["lora-status"], timeout=20, runner=runner)
        out = (r.stdout or "").strip().splitlines()
        d = json.loads(out[-1]) if r.returncode == 0 and out else {"installed": False, "error": (r.stderr or "").strip()[-200:]}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        d = {"installed": False, "error": f"{type(e).__name__}: {e}"}
    with _lock:
        _lora.update(t=time.time(), d=d)
    return d


def lora_install(runner=None):
    st = lora_status(force=True, runner=runner)
    if (st.get("install") or {}).get("state") in ("queued", "running"):
        raise ValueError("openHop wird schon installiert")
    r = _helper(["lora-install"], timeout=60, runner=runner)
    if r.returncode != 0:
        raise RuntimeError(((r.stderr or r.stdout or "").strip().splitlines() or ["Installieren fehlgeschlagen"])[-1][:200])
    _lora["t"] = 0


def lora_apply(spec, runner=None):
    """Werte an openHop geben (der Helfer prüft sie noch einmal und startet den Dienst neu, wenn er läuft)."""
    r = _helper(["lora-config"], data=json.dumps(spec), timeout=60, runner=runner)
    if r.returncode != 0:
        raise ValueError(((r.stderr or r.stdout or "").strip().splitlines() or ["openHop: Einstellungen abgelehnt"])[-1][:200])
    _lora["t"] = 0
    out = (r.stdout or "").strip().splitlines()
    return json.loads(out[-1]) if out else {}


def lora_run(on, runner=None):
    r = _helper(["lora-start" if on else "lora-stop"], timeout=60, runner=runner)
    if r.returncode != 0:
        raise RuntimeError("openHop ließ sich nicht " + ("starten" if on else "stoppen"))
    _lora["t"] = 0


# ---------- Advert des Repeaters (1.8.239) ----------
# openHop schickt sein erstes eigenes Advert erst eine volle Spanne (10 h) nach dem Start – jeder Neustart fängt von vorn
# an. Darum schickt Hesperos nach einem Start mit erlaubtem Senden selbst eines (höchstens einmal pro Stunde), dazu der
# Knopf „Advert senden“ (frühestens 5 min nach dem letzten).
ADVERT_AUTO_GAP_S, ADVERT_MANUAL_GAP_S, ADVERT_AFTER_START_S, ADVERT_RETRY_S = 3600, 300, 1800, 60


def advert_info():
    try:
        d = json.loads(ADVERT_STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def lora_advert(runner=None):
    """Ein Advert über openHop senden; Ergebnis gemerkt (Zeit des letzten gelungenen, letzter Versuch)."""
    try:
        r = _helper(["lora-advert"], timeout=40, runner=runner)
        out = (r.stdout or "").strip().splitlines()
        d = json.loads(out[-1]) if out else {"ok": False, "error": (r.stderr or "keine Antwort").strip()[-160:]}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        d = {"ok": False, "error": f"{type(e).__name__}: {e}"[:160]}
    info = advert_info()
    now = time.time()
    info.update(t_try=now, ok=bool(d.get("ok")), error=None if d.get("ok") else str(d.get("error") or "")[:160])
    if d.get("ok"):
        info["t"] = now
    try:
        ADVERT_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = ADVERT_STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(info), encoding="utf-8")
        tmp.replace(ADVERT_STATE)
    except OSError:
        pass
    return {"ok": bool(d.get("ok")), "error": info["error"]}


def advert_due(settings, lo, now):
    """Soll Hesperos jetzt von selbst ein Advert schicken? Nur mit erlaubtem Senden, kurz nach dem Start von openHop,
    höchstens einmal pro Stunde, nach einem Fehlversuch frühestens nach einer Minute wieder."""
    if not (cfg(settings)["model"] and lora_cfg(settings)["tx"]):
        return False
    if not (lo and lo.get("active") and (lo.get("config") or {}).get("mode") == "forward"):
        return False
    if lo.get("uptime_s") is None or lo["uptime_s"] > ADVERT_AFTER_START_S:
        return False
    a = advert_info()
    return now - float(a.get("t") or 0) >= ADVERT_AUTO_GAP_S and now - float(a.get("t_try") or 0) >= ADVERT_RETRY_S
