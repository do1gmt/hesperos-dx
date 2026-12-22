#!/usr/bin/env python3
"""Funkgerät am Pi: CAT über Hamlib (rigctl), Ton über eine USB-Soundkarte – SSTV senden (1.8.226), Empfang über das
Funkgerät und Antwort-/73-Karten (1.8.227).

Gedacht für den Yaesu FT-450/FT-450D am CAT-Kabel (seriell) und einer USB-Soundkarte am DATA-Anschluss; jedes andere
Funkgerät, das Hamlib kennt, geht über die Modellnummer. Zum Ausprobieren ohne Funkgerät: Modell 1 (Hamlib-Dummy,
sendet nichts, spielt den Ton nirgends hin).

Senden nur, wenn alles stimmt (send_ok): eingeschaltet, Dashboard-Passwort gesetzt, Aufruf aus dem Heimnetz (mit
Klasse E kein Remote-Betrieb), eigenes Rufzeichen eingetragen, Frequenz in einem angehakten Band (die Bänder deiner
Zeugnisklasse – AFuV Anlage 1), kein Scan, keine andere Sendung. Die Sendung selbst läuft in einem eigenen Prozess
(python3 bin/trx.py tx …): stirbt der Webserver, sendet er zu Ende und lässt die Sendetaste los; eine harte Höchstdauer
(Bilddauer + 8 s, SIGALRM) und SIGTERM (STOPP) lassen sie in jedem Fall los, danach wird geprüft, dass sie los ist.
Letzte Notbremse ist der Zeitbegrenzer (TOT) im Funkgerät."""
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
TXDIR = BASE / "data" / "sstv_tx"
STATE = TXDIR / "tx_state.json"
CQ_IMG = TXDIR / "cq.png"
MODELS = {1027: "Yaesu FT-450", 1046: "Yaesu FT-450D", 1: "Test ohne Funkgerät (Hamlib-Dummy)"}
BAUDS = (4800, 9600, 19200, 38400, 57600, 115200)   # 1.8.275: dazu 19200/57600/115200 (Icom, neuere Yaesu)
TESTED = (1027, 1046, 1)                     # mit Hesperos erprobt; alle anderen kommen aus der Hamlib-Liste (1.8.275)
MODELS_CACHE = BASE / "data" / "hamlib_models.json"
_MODELS_ALL = {"key": None, "v": None}


def all_models():
    """Alle Funkgeräte, die das installierte Hamlib kennt (rigctl -l), als {Nummer: „Hersteller Modell“} – je Stand
    von rigctl einmal gelesen und zwischengespeichert (1.8.275). Ohne rigctl nur die erprobten."""
    path = None
    try:
        import shutil
        path = shutil.which("rigctl")
        key = f"{path}:{os.stat(path).st_mtime:.0f}" if path else None
    except OSError:
        key = None
    if key and _MODELS_ALL["key"] == key:
        return _MODELS_ALL["v"]
    out = {}
    if key:
        try:
            c = json.loads(MODELS_CACHE.read_text(encoding="utf-8"))
            if c.get("key") == key:
                out = {int(k): v for k, v in c["models"].items()}
        except Exception:
            out = {}
        if not out:
            try:
                r = subprocess.run([path, "-l"], capture_output=True, text=True, timeout=15)
                for line in r.stdout.splitlines()[1:]:
                    m = re.match(r"^\s*(\d+)\s+(.+?)\s{2,}(.+?)\s{2,}\S+\s+(\S+)", line)
                    if m:
                        out[int(m.group(1))] = f"{m.group(2).strip()} {m.group(3).strip()}"[:48]
            except (OSError, subprocess.SubprocessError):
                out = {}
            if out:
                try:
                    MODELS_CACHE.parent.mkdir(parents=True, exist_ok=True)
                    MODELS_CACHE.write_text(json.dumps({"key": key, "models": out}), encoding="utf-8")
                except OSError:
                    pass
    v = dict(out)
    v.update(MODELS)                                    # erprobte immer mit ihrem Namen
    _MODELS_ALL.update(key=key, v=v)
    return v


def model_list():
    """Für die Auswahl: erprobte zuerst, dann alle anderen nach Name (Dummy ans Ende)."""
    allm = all_models()
    first = [{"id": k, "name": MODELS[k], "tested": True} for k in (1027, 1046)]
    rest = sorted(({"id": k, "name": v, "tested": False} for k, v in allm.items() if k not in TESTED and k > 10),
                  key=lambda x: x["name"].lower())
    return first + rest + [{"id": 1, "name": MODELS[1], "tested": True}]
BANDS = (("160m", 1_810_000, 2_000_000), ("80m", 3_500_000, 3_800_000), ("60m", 5_351_500, 5_366_500),
         ("40m", 7_000_000, 7_200_000), ("30m", 10_100_000, 10_150_000), ("20m", 14_000_000, 14_350_000),
         ("17m", 18_068_000, 18_168_000), ("15m", 21_000_000, 21_450_000), ("12m", 24_890_000, 24_990_000),
         ("10m", 28_000_000, 29_700_000), ("6m", 50_000_000, 52_000_000))
# Betriebsart: Name, Klasse in pysstv, Dauer in s (Vorgabe Martin 1 – auf KW in Europa am häufigsten)
SSTV_MODES = {"martin1": ("Martin 1", "MartinM1", 115), "robot36": ("Robot 36", "Robot36", 38),
              "scottie1": ("Scottie 1", "ScottieS1", 110), "pd120": ("PD120", "PD120", 127)}
TX_MODES = ("keep", "ssb", "data")           # Betriebsart beim Senden: wie eingestellt · USB/LSB nach Band · DATA
RATE = 48000
EXTRA_S = 8                                  # Höchstdauer = Bilddauer + 8 s


def cfg(settings):
    t = (settings or {}).get("trx") if isinstance((settings or {}).get("trx"), dict) else {}
    try:
        model = int(t.get("model") or 1027)
    except (TypeError, ValueError):
        model = 1027
    try:
        baud = int(t.get("baud") or 4800)
    except (TypeError, ValueError):
        baud = 4800
    try:
        mw = int(t.get("max_w") or 50)
    except (TypeError, ValueError):
        mw = 50
    return {"enabled": bool(t.get("enabled")), "model": model if model in MODELS or model in all_models() else 1027,
            # 1.8.275: „Senden erlauben“ getrennt von „eingerichtet“ (vorher ein Haken für beides) – alte Einstellung gilt
            "tx": bool(t.get("tx", t.get("enabled"))),
            "beacons": bool(t.get("beacons", True)),          # Bakenrunde darf das Funkgerät nutzen (1.8.275)
            "port": str(t.get("port") or ""), "baud": baud if baud in BAUDS else 4800, "audio": str(t.get("audio") or ""),
            "max_w": max(5, min(100, mw)), "bands": [b for b, _, _ in BANDS if b in (t.get("bands") or [])],
            "tx_mode": t.get("tx_mode") if t.get("tx_mode") in TX_MODES else "keep",
            "sstv_mode": t.get("sstv_mode") if t.get("sstv_mode") in SSTV_MODES else "martin1",
            "rx": bool(t.get("rx")),                         # Live unter 56 MHz über das Funkgerät hören (1.8.227)
            "name": str(t.get("name") or "")[:24], "qth": str(t.get("qth") or "")[:32],
            "loc": str(t.get("loc") or "")[:6],                # für die Karten: Name, QTH, Locator (selbst eingetragen)
            # 1.8.230: Pegel – Sendeton in dB unter Vollaussteuerung (im Programm gerechnet), Empfang über den
            # Aufnahme-Regler der Soundkarte (amixer; None = nicht anfassen)
            "tx_db": _int_in(t.get("tx_db"), TX_DB_MIN, 0, TX_DB_DEFAULT),
            "rx_pct": _int_in(t.get("rx_pct"), 0, 100, None)}


TX_DB_MIN, TX_DB_DEFAULT = -50, -30


def _int_in(v, lo, hi, default):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return default
    return v if lo <= v <= hi else default


PORT_RE = re.compile(r"^/dev/(serial/by-id/[\w.:+@-]+|tty(USB|ACM)\d{1,2})$")
AUDIO_RE = re.compile(r"^plughw:CARD=[\w-]{1,32},DEV=\d{1,2}$")


def validate(data, old):
    c = cfg({"trx": old or {}})
    for k in ("enabled", "rx", "tx", "beacons"):
        if k in data:
            c[k] = bool(data[k])
    for k, n in (("name", 24), ("qth", 32)):
        if k in data:
            v = str(data[k] or "").strip()
            if len(v) > n or any(ch in v for ch in "\n\r\t"):
                raise ValueError(f"{'Name' if k == 'name' else 'QTH'}: höchstens {n} Zeichen")
            c[k] = v
    if "loc" in data:
        v = str(data["loc"] or "").strip()
        v = v[:2].upper() + v[2:4] + v[4:6].lower()
        if v and not LOC_RE.match(v):
            raise ValueError("Locator: 4 oder 6 Stellen wie AB12 oder AB12cd")
        c["loc"] = v
    if "tx_db" in data:
        try:
            v = int(data["tx_db"])
        except (TypeError, ValueError):
            v = 99
        if not TX_DB_MIN <= v <= 0:
            raise ValueError(f"Sendepegel: {TX_DB_MIN} bis 0 dB")
        c["tx_db"] = v
    if "rx_pct" in data:
        if data["rx_pct"] is None:
            c["rx_pct"] = None
        else:
            try:
                v = int(data["rx_pct"])
            except (TypeError, ValueError):
                v = -1
            if not 0 <= v <= 100:
                raise ValueError("Empfangspegel: 0–100 %")
            c["rx_pct"] = v
    if "model" in data:
        if int(data["model"]) not in MODELS and int(data["model"]) not in all_models():
            raise ValueError("Unbekanntes Funkgerät")
        c["model"] = int(data["model"])
    if "port" in data:
        p = str(data["port"] or "")
        if p and not PORT_RE.match(p):
            raise ValueError("Anschluss: nur serielle Geräte (/dev/serial/by-id/…, /dev/ttyUSB…)")
        c["port"] = stable_port(p)                            # 1.8.275: fester Pfad, bleibt nach dem Umstecken richtig
    if "baud" in data:
        if int(data["baud"]) not in BAUDS:
            raise ValueError("Geschwindigkeit: " + ", ".join(str(b) for b in BAUDS) + " Bd")
        c["baud"] = int(data["baud"])
    if "audio" in data:
        a = str(data["audio"] or "")
        if a and not AUDIO_RE.match(a):
            raise ValueError("Soundkarte aus der Liste wählen")
        c["audio"] = a
    if "max_w" in data:
        w = int(data["max_w"])
        if not 5 <= w <= 100:
            raise ValueError("Leistung: 5–100 W")
        c["max_w"] = w
    if "bands" in data:
        if not isinstance(data["bands"], list) or any(b not in [x for x, _, _ in BANDS] for b in data["bands"]):
            raise ValueError("Unbekanntes Band")
        c["bands"] = [b for b, _, _ in BANDS if b in data["bands"]]
    if "tx_mode" in data:
        if data["tx_mode"] not in TX_MODES:
            raise ValueError("Betriebsart beim Senden: unbekannt")
        c["tx_mode"] = data["tx_mode"]
    if "sstv_mode" in data:
        if data["sstv_mode"] not in SSTV_MODES:
            raise ValueError("SSTV-Betriebsart: unbekannt")
        c["sstv_mode"] = data["sstv_mode"]
    return c


SYS = Path("/sys")


def _usb_of(sys_dev):
    """USB-Gerät (z. B. „1-1.2“) zu einem Gerät unter /sys – None, wenn es nicht am USB hängt (1.8.275)."""
    try:
        d = Path(os.path.realpath(sys_dev))
    except OSError:
        return None
    for _ in range(8):
        if (d / "idVendor").exists():
            return d.name
        if d.parent == d:
            break
        d = d.parent
    return None


def usb_of_tty(dev):
    return _usb_of(SYS / "class" / "tty" / Path(os.path.realpath(dev)).name / "device") if dev else None


def usb_of_card(n):
    return _usb_of(SYS / "class" / "sound" / f"card{n}" / "device")


def audio_partner(port_usb, audio):
    """Soundkarte, die zum CAT-Anschluss gehört (1.8.275): viele Funkgeräte haben CAT-Chip und Soundkarte in einem
    USB-Kabel (IC-7300, IC-705, FTDX10 …) – im selben USB-Gerät oder als die zwei Geräte an einem eingebauten Hub.
    Nur eindeutig: ein anderer Hub mit weiteren Geräten (externer USB-Hub) zählt nicht. → Eintrag aus audio oder None."""
    if not port_usb:
        return None
    same = [a for a in audio if a.get("usb") == port_usb]
    if len(same) == 1:
        return same[0]
    hub = port_usb.rsplit(".", 1)[0] if "." in port_usb else None
    if not hub:
        return None
    kids = [d.name for d in (SYS / "bus" / "usb" / "devices").glob(hub + ".*") if "." not in d.name[len(hub) + 1:] and ":" not in d.name]
    if len(kids) != 2:
        return None
    sib = [a for a in audio if a.get("usb") and a["usb"] != port_usb and a["usb"].rsplit(".", 1)[0] == hub]
    return sib[0] if len(sib) == 1 else None


def ports(exclude=()):
    """Serielle Geräte zur Wahl – ohne die, die schon belegt sind (MeshCore-Node, Room-Server)."""
    out = []
    byid = Path("/dev/serial/by-id")
    real_ex = {os.path.realpath(x) for x in exclude if x}
    seen = set()
    for p in sorted(byid.glob("*")) if byid.exists() else []:
        r = os.path.realpath(p)
        seen.add(r)
        if r in real_ex:
            continue
        name = p.name
        name = re.sub(r"^usb-", "", name)
        name = re.sub(r"-if\d+.*$", "", name)
        out.append({"id": str(p), "name": f"{name[:48]} ({Path(r).name})", "usb": usb_of_tty(r)})
    for p in sorted(Path("/dev").glob("ttyUSB*")) + sorted(Path("/dev").glob("ttyACM*")):
        if str(p) in seen or str(p) in real_ex:
            continue
        out.append({"id": str(p), "name": p.name, "usb": usb_of_tty(str(p))})
    return out


def stable_port(port):
    """/dev/ttyUSB0 → fester Pfad unter /dev/serial/by-id, wenn es einen gibt (1.8.275): die Nummer wechselt nach dem
    Umstecken, der Name unter by-id nicht."""
    if not port or str(port).startswith("/dev/serial/by-id/"):
        return port
    byid = Path("/dev/serial/by-id")
    real = os.path.realpath(port)
    for p in sorted(byid.glob("*")) if byid.exists() else []:
        if os.path.realpath(p) == real:
            return str(p)
    return port


def audio_devices():
    """USB-Soundkarten (und andere Wiedergabegeräte) aus aplay -l: [{id: plughw:CARD=…,DEV=…, name}]."""
    try:
        r = subprocess.run(["aplay", "-l"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for m in re.finditer(r"^card (\d+): (\w+) \[(.*?)\], device (\d+): .*?\[(.*?)\]", r.stdout, re.M):
        out.append({"id": f"plughw:CARD={m.group(2)},DEV={m.group(4)}", "name": f"{m.group(3)} – {m.group(5)}"[:60],
                    "usb": usb_of_card(m.group(1))})
    return out


def card_of(audio):
    m = re.search(r"CARD=([^,]+)", audio or "")
    return m.group(1) if m else None


def mixer(audio):
    """Regler der Soundkarte (amixer scontents): der Aufnahme-Regler (Name, %) und die automatische Verstärkung, falls
    vorhanden (bei USB-Soundkarten mit CM108 heißt sie „Auto Gain Control“). {} ohne Soundkarte oder amixer."""
    card = card_of(audio)
    if not card:
        return {}
    try:
        r = subprocess.run(["amixer", "-c", card, "scontents"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return {}
    if r.returncode:
        return {}
    out = {"capture": None, "capture_pct": None, "agc": None, "agc_on": None}
    for blk in re.split(r"(?m)^Simple mixer control ", r.stdout)[1:]:
        m = re.match(r"'([^']+)',\d+", blk)
        if not m:
            continue
        name = m.group(1)
        caps = re.search(r"Capabilities: (.*)", blk)
        caps = caps.group(1).split() if caps else []
        if "cvolume" in caps and out["capture"] is None:
            out["capture"] = name
            pc = re.search(r"Capture \d+ \[(\d+)%\]", blk)
            out["capture_pct"] = int(pc.group(1)) if pc else None
        if "auto gain" in name.lower():
            out["agc"] = name
            v = re.search(r"\[(on|off)\]", blk)
            out["agc_on"] = (v.group(1) == "on") if v else None
    return out


def apply_rx_level(c):
    """Empfangspegel setzen (Aufnahme-Regler der Soundkarte, gleichmäßig verteilt mit -M) und die automatische
    Verstärkung ausschalten – sie zieht den Pegel während eines Bildes nach. Nur wenn ein Pegel eingestellt ist."""
    if c.get("rx_pct") is None or not c.get("audio"):
        return None
    card = card_of(c["audio"])
    mx = mixer(c["audio"])
    if not mx.get("capture"):
        return mx
    try:
        subprocess.run(["amixer", "-q", "-c", card, "-M", "sset", mx["capture"], f"{int(c['rx_pct'])}%", "cap"],
                       capture_output=True, timeout=5)
        if mx.get("agc"):
            subprocess.run(["amixer", "-q", "-c", card, "sset", mx["agc"], "off"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
    return mixer(c["audio"])


def band_of(hz):
    return next((b for b, lo, hi in BANDS if lo <= hz <= hi), None)


# ---------------- CAT über rigctl
LOC_RE = re.compile(r"^[A-R]{2}[0-9]{2}([a-x]{2})?$")
CALL_RE = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?$")
RSV_RE = re.compile(r"^[1-5][1-9][1-9]$")
RX_MAX_HZ = 56_000_000                       # FT-450: Empfang bis 56 MHz


def _rig(c, *args, timeout=6):
    """Ein rigctl-Aufruf – über eine Sperrdatei nacheinander (Live stimmt ab, „CAT prüfen“, Sendung)."""
    import fcntl
    TXDIR.mkdir(parents=True, exist_ok=True)
    with open(TXDIR / "cat.lock", "w") as lk:
        end = time.time() + timeout
        while True:
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > end:
                    raise RuntimeError("Funkgerät gerade belegt (CAT)")
                time.sleep(0.05)
        return _rig_now(c, *args, timeout=timeout)


MODE_FAMILY = {"USB": "usb", "PKTUSB": "usb", "LSB": "lsb", "PKTLSB": "lsb", "FM": "fm", "PKTFM": "fm", "FMN": "fm",
               "AM": "am", "PKTAM": "am"}


def tune(c, freq_hz, mode):
    """Funkgerät auf Frequenz und Betriebsart stellen (Live über das Funkgerät, Bakenrunde).
    1.8.272: Passt die eingestellte Betriebsart schon zum Seitenband (USB oder DATA-USB = PKTUSB …), wird nur die
    Frequenz gestellt – vorher schaltete jedes Umstimmen DATA weg und änderte damit Filter und Tonweg des Funkgeräts.
    mode: usb/lsb/am/nfm/wfm oder ein Hamlib-Name (z. B. „pktusb“ aus TRX.status beim Zurückstellen)."""
    m = {"usb": "USB", "lsb": "LSB", "am": "AM", "nfm": "FM", "wfm": "FM"}.get(mode) or (str(mode).upper() if str(mode).upper() in MODE_FAMILY else "USB")
    try:
        cur = (_rig(c, "m") or [""])[0].strip().upper()
    except RuntimeError:
        cur = ""
    if cur and MODE_FAMILY.get(cur) == MODE_FAMILY.get(m) and (m == cur or m not in ("PKTUSB", "PKTLSB", "PKTFM", "PKTAM")):
        _rig(c, "F", int(freq_hz))
    else:
        _rig(c, "F", int(freq_hz), "M", m, 0)


def _rig_now(c, *args, timeout=6):
    cmd = ["rigctl", "-m", str(c["model"])]
    if c["model"] != 1:
        if not c.get("port"):
            raise RuntimeError("Kein Anschluss gewählt")
        cmd += ["-r", c["port"], "-s", str(c["baud"])]
    try:
        r = subprocess.run(cmd + [str(a) for a in args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("rigctl fehlt – Paket libhamlib-utils (wird beim Update installiert)")
    except subprocess.TimeoutExpired:
        raise RuntimeError("Funkgerät antwortet nicht (CAT-Kabel, Anschluss, Geschwindigkeit?)")
    if r.returncode != 0:
        msg = (r.stderr.strip().splitlines() or ["Fehler"])[-1]
        raise RuntimeError(f"Funkgerät: {msg[:120]}")
    return [x for x in r.stdout.splitlines() if x.strip()]


def status(c):
    """Frequenz, Betriebsart, eingestellte Leistung und Sendetaste vom Funkgerät."""
    out = _rig(c, "f", "m", "l", "RFPOWER", "t")
    try:
        f = int(float(out[0]))
        mode = out[1]
        pw = float(out[3]) if len(out) > 3 else None
        ptt = out[4].strip() == "1" if len(out) > 4 else None
    except (ValueError, IndexError):
        raise RuntimeError("Antwort des Funkgeräts nicht verstanden: " + " ".join(out)[:80])
    return {"freq_hz": f, "mode": mode, "power_w": round(pw * 100) if pw is not None else None, "ptt": ptt,
            "band": band_of(f)}


def find_baud(c, timeout=3):
    """Geschwindigkeit suchen (1.8.275): die eingestellte zuerst, dann die übrigen – die erste, bei der das Funkgerät
    die Frequenz meldet. → (Baud, Frequenz) oder (None, letzter Fehler)."""
    err = None
    for b in [c["baud"]] + [x for x in BAUDS if x != c["baud"]]:
        try:
            out = _rig(dict(c, baud=b), "f", timeout=timeout)
            return b, int(float(out[0]))
        except (RuntimeError, ValueError, IndexError) as e:
            err = str(e)
    return None, err


def level(c, secs=1.0):
    """Pegel am Eingang der Soundkarte des Funkgeräts (1.8.275, für „Verbindung prüfen“): Spitze und Mittel in dBFS
    über secs Sekunden. RuntimeError, wenn die Karte nicht aufnimmt (belegt, abgezogen)."""
    import math
    if not c.get("audio"):
        raise RuntimeError("Keine Soundkarte gewählt")
    n = int(RATE * secs)
    try:
        r = subprocess.run(["arecord", "-q", "-D", c["audio"], "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw",
                            "-s", str(n)], capture_output=True, timeout=secs + 8)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Soundkarte nimmt nicht auf (belegt oder abgezogen?)")
    raw = r.stdout
    if len(raw) < n:                                   # weniger als die Hälfte der Werte: belegt oder abgezogen
        raise RuntimeError("Soundkarte nimmt nicht auf (belegt oder abgezogen?)")
    import struct
    vals = struct.unpack(f"<{len(raw) // 2}h", raw[:len(raw) // 2 * 2])
    pk = max(1, max(abs(v) for v in vals))
    rms = max(1.0, math.sqrt(sum(v * v for v in vals) / len(vals)))
    return {"peak_db": round(20 * math.log10(pk / 32768.0), 1), "rms_db": round(20 * math.log10(rms / 32768.0), 1)}


def ptt(c, on):
    _rig(c, "T", 1 if on else 0)


def ptt_off_sure(c, tries=3):
    """Sendetaste los – mehrmals versucht und nachgeprüft. True, wenn sicher los."""
    for _ in range(tries):
        try:
            _rig(c, "T", 0)
            if c["model"] == 1 or _rig(c, "t")[0].strip() == "0":
                return True
        except Exception:
            time.sleep(0.5)
    return False


# ---------------- SSTV-Ton erzeugen
def render(img_path, mode, call, out_dir=TXDIR, level_db=0):
    """Bild → WAV (48 kHz, 16 bit) in der gewählten Betriebsart, mit FSK-ID (Rufzeichen digital am Ende, wie MMSSTV/
    QSSTV), im Sendepegel level_db (dB unter Vollaussteuerung, 1.8.230). Zwischengespeichert: dasselbe Bild in
    derselben Betriebsart und demselben Pegel wird nicht neu gerechnet."""
    from PIL import Image
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
    import pysstv.color as PC
    name, cls, secs = SSTV_MODES[mode]
    raw = Path(img_path).read_bytes()
    level_db = max(TX_DB_MIN, min(0, int(level_db)))
    key = hashlib.sha256(raw + f"|{mode}|{call}|fsk2|{level_db}".encode()).hexdigest()[:16]
    out_dir.mkdir(parents=True, exist_ok=True)
    wav = out_dir / f"tx_{mode}_{key}.wav"
    if wav.exists():
        return wav, secs
    for old in out_dir.glob(f"tx_{mode}_*.wav"):              # nur die jüngste je Betriebsart behalten
        old.unlink(missing_ok=True)
    klass = getattr(PC, cls)
    im = Image.open(img_path).convert("RGB")
    im = _fit(im, klass.WIDTH, klass.HEIGHT)
    s = klass(im, RATE, 16)
    if call:
        s.add_fskid_text(str(call)[:12].upper())            # Rahmen 0x20 0x2A … 0x01 wie MMSSTV (1.8.227: vorher roh – unlesbar)
    tmp = wav.with_suffix(".tmp.wav")
    s.write_wav(str(tmp))
    if level_db < 0:
        _scale_wav(tmp, level_db)
    os.replace(tmp, wav)
    return wav, secs


TEST_S, TEST_HZ = 10, 1900                   # Pegeltest (1.8.232): 10 s Ton 1900 Hz


def render_test(call, out_dir=TXDIR, level_db=0, secs=TEST_S):
    """Pegeltest (1.8.232): ein gleichbleibender Ton 1900 Hz (Mitte des SSTV-Bereichs) im Sendepegel level_db, am Ende
    das Rufzeichen als FSK-ID wie bei jedem Bild. SSTV hat eine gleichbleibende Hüllkurve – der Ton steuert das
    Funkgerät also genauso aus wie ein Bild im selben Pegel, nur lange genug, um die ALC in Ruhe anzusehen. Mit numpy
    gerechnet (schnell, Pi schonen), zwischengespeichert je Pegel und Rufzeichen; nur der jüngste Testton bleibt."""
    import wave
    import numpy as np
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
    from pysstv.sstv import FREQ_FSKID_BIT0, FREQ_FSKID_BIT1, MSEC_FSKID_BIT
    level_db = max(TX_DB_MIN, min(0, int(level_db)))
    call = str(call or "")[:12].upper()
    key = hashlib.sha256(f"test|{call}|{level_db}|{secs}|{TEST_HZ}".encode()).hexdigest()[:16]
    out_dir.mkdir(parents=True, exist_ok=True)
    wav = out_dir / f"test_{key}.wav"
    if wav.exists():
        return wav
    for old in out_dir.glob("test_*.wav"):
        old.unlink(missing_ok=True)
    segs = [(TEST_HZ, secs * 1000)]
    if call:                                                 # FSK-ID wie pysstv/MMSSTV: 0x20 0x2A Text-0x20 0x01, 6 Bit
        for byte in map(ord, "\x20\x2a" + "".join(chr(ord(ch) - 0x20) for ch in call) + "\x01"):
            for _ in range(6):
                segs.append((FREQ_FSKID_BIT1 if byte & 1 else FREQ_FSKID_BIT0, MSEC_FSKID_BIT))
                byte >>= 1
    f = np.concatenate([np.full(int(round(RATE * ms / 1000)), fr, dtype=np.float64) for fr, ms in segs])
    x = np.sin(2 * np.pi * np.cumsum(f) / RATE)              # Phase läuft durch – kein Knacken beim Tonwechsel
    n = int(RATE * 0.01)
    x[:n] *= np.linspace(0.0, 1.0, n)                        # 10 ms weich einblenden
    x *= 32767 * (10 ** (level_db / 20.0))
    tmp = wav.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.clip(np.round(x), -32768, 32767).astype("<i2").tobytes())
    os.replace(tmp, wav)
    return wav


def _scale_wav(path, db):
    """Ton leiser rechnen: der FT-450 will an DATA IN nur etwa 60 mV Spitze-Spitze, eine USB-Soundkarte gibt bei
    Vollaussteuerung ein Vielfaches – zu laut macht das Signal breit (ALC)."""
    import wave
    import numpy as np
    with wave.open(str(path)) as w:
        params = w.getparams()
        data = w.readframes(w.getnframes())
    x = np.frombuffer(data, dtype="<i2").astype(np.float32) * (10 ** (db / 20.0))
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(np.clip(np.round(x), -32768, 32767).astype("<i2").tobytes())


def _fit(im, w, h):
    """Auf die Größe der Betriebsart bringen, Seitenverhältnis behalten, Rand schwarz."""
    from PIL import Image
    im = im.copy()
    im.thumbnail((w, h))
    bg = Image.new("RGB", (w, h), (0, 0, 0))
    bg.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return bg


CARD_IMG = TXDIR / "card.png"
CARD_KINDS = ("reply", "73")
CARD_BG = {"reply": TXDIR / "bg_reply.png", "73": TXDIR / "bg_73.png"}   # eigene Hintergründe (1.8.230), sonst das CQ-Bild


def _font(size, bold=True):
    from PIL import ImageFont
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def card_lines(kind, d):
    """Textzeilen der Antwort- bzw. 73-Karte aus den Angaben d (call, mycall, rsv, name, qth, locator, utc, freq_mhz)."""
    first = f"{d.get('call') or '?'} de {d.get('mycall') or '?'}"
    who = " · ".join(x for x in (d.get("name"), d.get("qth"), d.get("locator")) if x)
    when = f"{d.get('utc') or ''} UTC" + (f" · {d['freq_mhz']} MHz" if d.get("freq_mhz") else "")
    if kind == "73":
        return [first, "TNX QSO · 73", who, when]
    return [first, f"UR RSV {d.get('rsv') or '595'}", who, when]


def render_card(kind, d, their=None, base=None, out=None):
    """Antwort- oder 73-Karte: eigener Hintergrund der Karte, sonst dein CQ-Bild (sonst dunkel), unten ein Band mit den
    Zeilen, oben rechts klein das Bild der Gegenstation. 640×496 – wird beim Senden auf die Betriebsart gebracht."""
    from PIL import Image, ImageDraw
    W, H = 640, 496
    if base is None:                                         # eigener Hintergrund der Karte, sonst das CQ-Bild (1.8.230)
        base = CARD_BG[kind] if kind in CARD_BG and CARD_BG[kind].exists() else CQ_IMG
    base = Path(base)
    im = Image.open(base).convert("RGB") if base.exists() else Image.new("RGB", (W, H), (18, 30, 48))
    im = _fit(im, W, H)
    dr = ImageDraw.Draw(im, "RGBA")
    lines = [x for x in card_lines(kind, d) if x]
    band_h = 34 + 46 * len(lines)
    dr.rectangle([0, H - band_h, W, H], fill=(0, 0, 0, 175))
    y = H - band_h + 16
    for i, t in enumerate(lines):
        f = _font(40 if i == 0 else 30, bold=i < 2)
        dr.text((22, y), t, font=f, fill=(255, 214, 10) if i == 0 else (255, 255, 255))
        y += 46
    if their and Path(their).exists():
        th = Image.open(their).convert("RGB")
        th.thumbnail((200, 156))
        x0, y0 = W - th.width - 14, 14
        dr.rectangle([x0 - 4, y0 - 4, x0 + th.width + 3, y0 + th.height + 3], fill=(255, 255, 255, 230))
        im.paste(th, (x0, y0))
    out = Path(out or CARD_IMG)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "PNG")
    return out


def wav_seconds(p):
    import wave
    with wave.open(str(p)) as w:
        return w.getnframes() / float(w.getframerate())


# ---------------- Sendung (eigener Prozess)
def tx_state():
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"active": False}
    pid = st.get("pid")
    alive = False
    if pid:
        try:
            os.kill(int(pid), 0)
            alive = True
        except OSError:
            alive = False
    st["active"] = bool(alive and not st.get("done"))
    return st


def _write_state(d):
    TXDIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.replace(tmp, STATE)


def start_tx(c, wav, meta):
    """Sendeprozess starten (losgelöst vom Webserver). Rückgabe: Zustand."""
    if tx_state().get("active"):
        raise ValueError("Es läuft schon eine Sendung")
    secs = wav_seconds(wav)
    _write_state({"pid": None, "start": time.time(), "secs": secs, "done": False, **meta})
    p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "tx", str(wav), json.dumps(c), json.dumps(meta)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    st = {"pid": p.pid, "start": time.time(), "secs": secs, "done": False, **meta}
    _write_state(st)
    return dict(st, active=True)


def stop_tx(c=None):
    """STOPP: Sendeprozess beenden – er lässt die Sendetaste selbst los. Endet er nicht binnen 3 s oder ohne Abschluss
    (z. B. gestoppt, bevor er bereit war), lässt der Aufrufer sie hier los und vermerkt das."""
    st = tx_state()
    if not (st.get("pid") and st.get("active")):
        return False
    pid = int(st["pid"])
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    for _ in range(30):
        try:
            os.kill(pid, 0)
        except OSError:
            break
        time.sleep(0.1)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    st = tx_state()
    if not st.get("done"):
        off = ptt_off_sure(c) if c else False
        st.update(done=True, end=time.time(), ok=False, why="STOPP", ptt_off=off)
        _write_state(st)
    return True


def _tx_main(wav, c, meta):
    """Im Sendeprozess: Leistung setzen, Sendetaste, Ton abspielen, Sendetaste los – mit harter Höchstdauer."""
    from applog import log
    secs = wav_seconds(wav)
    play = {"p": None}
    done = {"why": "fertig"}

    def bail(signum, frame):
        done["why"] = "STOPP" if signum == signal.SIGTERM else "Höchstdauer überschritten"
        if play["p"] and play["p"].poll() is None:
            play["p"].kill()
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, bail)
    signal.signal(signal.SIGALRM, bail)
    signal.alarm(int(secs + EXTRA_S + 4))                     # +4: Leistung/Sendetaste vorher
    ok = False
    try:
        _rig(c, "L", "RFPOWER", f"{c['max_w'] / 100:.2f}")
        if c.get("tx_mode") != "keep" and meta.get("freq_hz"):
            low = meta["freq_hz"] < 10_000_000
            m = ("PKTLSB" if low else "PKTUSB") if c["tx_mode"] == "data" else ("LSB" if low else "USB")
            _rig(c, "M", m, 0)
        ptt(c, True)
        time.sleep(0.3)
        if c["model"] == 1 or not c.get("audio"):
            time.sleep(min(secs, 2.0) if c["model"] == 1 else 0)          # Dummy: nur so tun
            if c["model"] != 1:
                raise RuntimeError("Keine Soundkarte gewählt")
        else:
            play["p"] = subprocess.Popen(["aplay", "-q", "-D", c["audio"], str(wav)],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            _, err = play["p"].communicate(timeout=secs + EXTRA_S)
            if play["p"].returncode not in (0, None):
                raise RuntimeError("Soundkarte: " + (err.decode(errors="replace").strip().splitlines() or ["Fehler"])[-1][:100])
        ok = True
    except KeyboardInterrupt:
        pass
    except subprocess.TimeoutExpired:
        done["why"] = "Höchstdauer überschritten"
        if play["p"]:
            play["p"].kill()
    except Exception as e:
        done["why"] = f"Fehler: {e}"[:160]
    finally:
        signal.alarm(0)
        off = ptt_off_sure(c)
        st = tx_state()
        st.update(done=True, end=time.time(), ok=ok, why=done["why"], ptt_off=off)
        _write_state(st)
        log("INFO" if ok else "WARN", "trx", "trx_tx_end", why=done["why"], secs=round(time.time() - float(st.get("start") or time.time()), 1),
            freq_hz=meta.get("freq_hz"), mode=meta.get("mode"), ptt_off=off)
        if not off:
            log("ERROR", "trx", "trx_ptt_stuck", note="Sendetaste ließ sich nicht sicher loslassen – Funkgerät prüfen!")


def send_ok(c, settings, auth_enabled, client_local, scanning, freq_hz):
    """Darf jetzt gesendet werden? Rückgabe None oder der Grund."""
    if not c["enabled"]:
        return "Funkgerät nicht eingerichtet (System → Geräte → Funkgerät)"
    if not c.get("tx"):                                       # 1.8.275: eigener Haken
        return "Senden noch nicht erlaubt – unter Empfang → SSTV → SSTV senden „Senden erlauben“ anhaken"
    if not auth_enabled:
        return "Erst ein Passwort fürs Dashboard setzen (Einstellungen → Zugang & Ansicht) – ohne Passwort wird nie gesendet"
    if not client_local:
        return "Senden nur aus dem Heimnetz (kein Remote-Betrieb)"
    call = str((settings or {}).get("my_call") or "").strip()
    if not re.fullmatch(r"[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?", call.upper()):
        return "Erst das eigene Rufzeichen eintragen (Einstellungen → Station)"
    b = band_of(int(freq_hz or 0))
    if not b:
        return f"{(freq_hz or 0) / 1e6:.4f} MHz liegt in keinem Amateurfunkband"
    if b not in c["bands"]:
        return f"Band {b} ist nicht freigegeben (Einrichten → Sendebänder, nur die deiner Zeugnisklasse)"
    if scanning:
        return "Gerade läuft ein Scan – danach senden"
    if tx_state().get("active"):
        return "Es läuft schon eine Sendung"
    return None


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "tx":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        _tx_main(Path(sys.argv[2]), json.loads(sys.argv[3]), json.loads(sys.argv[4]))
    elif len(sys.argv) >= 2 and sys.argv[1] == "off":            # von Hand: Sendetaste los (Notfall)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        st = json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
        print("los" if ptt_off_sure(cfg(st)) else "NICHT SICHER LOS – Funkgerät ausschalten!")
