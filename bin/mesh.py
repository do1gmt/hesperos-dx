#!/usr/bin/env python3
"""MeshCore-Node am USB mithören – nur empfangen (Schritt 1).

Ein LoRa-Node mit der Firmware „Companion Radio (USB)“ (z. B. Heltec V3/V4, RAK) steckt am Pi. Hesperos DX
spricht mit ihm über das Companion-Protokoll (seriell, 115200 Bd) und liest:
  • Nachrichten aus den Kanälen des Nodes (öffentlicher Kanal u. a.) und Direktnachrichten an den Node,
  • die Nodes, die er gehört hat (Name, Art, Position, letzte Ankündigung),
  • eine Zählung aller empfangenen Pakete (SNR/RSSI des letzten) – nur im Speicher.
Der Node dekodiert selbst; der Pi liest nur ein paar Bytes. Ins Mesh gesendet wird nichts.
Einstellen (Schritt 3, 1.8.48): Uhr stellt der Pi selbst (beim Verbinden und täglich, nur bei mehr als 10 s
Abweichung); Name, Position und #Kanäle nur auf Knopfdruck im Dashboard (command()); Funkdaten bleiben, wie sie sind.
Statistik (Akku, Laufzeit, Rauschen, Sendezeit) jede Minute aus dem Node, nur im Speicher.

Ohne Zusatzpakete (nur Standardbibliothek): Rahmen vom Pi an den Node beginnen mit „<“, vom Node mit „>“,
danach 2 Byte Länge (little endian) und die Nutzdaten; Aufbau wie in der MeshCore-Doku (Companion Radio Protocol).
Gespeichert wird in scanner.db (mesh_node, mesh_msg) – nur bei neuen Nachrichten und geänderten Knoten.
"""
import glob
import hashlib
import os
import re
import queue
import select
import socket
import sqlite3
import termios
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DB = BASE / "data" / "scanner.db"
# USB-Hersteller typischer LoRa-Node: Espressif (ESP32-S3 direkt), Silicon Labs CP210x, WCH CH340/CH9102,
# Adafruit/RAK (nRF52), Seeed, Nordic. Andere serielle Geräte (GPS, Funkgeräte) werden nie angesprochen.
VENDORS = {"303a", "10c4", "1a86", "239a", "2886", "1915"}
DEV_GLOB = os.environ.get("HSP_MESH_DEV_GLOB", "/dev/serial/by-id/*")
SYS_TTY = os.environ.get("HSP_MESH_SYS_TTY", "/sys/class/tty")
NODE_TYPES = {1: "Companion", 2: "Repeater", 3: "Room", 4: "Sensor"}
PAYLOAD_TYPES = ["REQ", "RESPONSE", "TEXT_MSG", "ACK", "ADVERT", "GRP_TXT", "GRP_DATA", "ANON_REQ", "PATH",
                 "TRACE", "MULTIPART", "CONTROL"]
KEEP_DAYS = 90                                   # Nachrichten älter als das werden einmal am Tag gelöscht
MAX_DM, MAX_CHAN = 150, 150                       # Nutzlast einer Textnachricht (Bytes) – mit Abstand zur Grenze der Firmware
ADVERT_DAYS = 30                                 # empfangene Ankündigungen älter als das ebenso

STATUS = {"state": "off", "port": "", "error": "", "since": None, "self": {}, "device": {}, "channels": {},
          "last_rx": None, "nodes_known": 0, "stats": {}, "clock": {}}
ROOMS = {}                                       # Schlüssel eines Room-Servers → Anmeldung (name, logged_in, pending …)
_CMDS = queue.Queue()                            # Aufträge aus dem Dashboard an den Lesefaden (command())
# Weck-Pipe (1.8.256): command() schreibt ein Byte hinein, Session.loop wartet in frame() auch auf sie – ein Auftrag
# aus dem Dashboard geht sofort zum Node statt bis zu 1 s später. Nur die Hauptschleife wartet darauf, request() nicht
# (dort käme frame() sonst zu früh mit None zurück und die Antwort ginge verloren).
_WAKE = []                                       # [Lese-fd, Schreib-fd], beim ersten Gebrauch angelegt
_WAKE_LOCK = threading.Lock()


def _wake_fds():
    if not _WAKE:
        with _WAKE_LOCK:
            if not _WAKE:
                r, w = os.pipe()                     # nicht vererbbar (Python ≥ 3.4) – Kindprozesse erben sie nicht
                os.set_blocking(r, False)
                os.set_blocking(w, False)
                _WAKE.extend((r, w))
    return _WAKE


def _wake():
    try:
        os.write(_wake_fds()[1], b"!")
    except (BlockingIOError, OSError):           # Pipe voll: die Schleife wacht ohnehin auf
        pass


def _drain_wake(fd):
    try:
        while os.read(fd, 4096):
            pass
    except (BlockingIOError, OSError):
        pass
CLOCK_MAX_DRIFT = 10                             # s – darüber stellt der Pi die Uhr des Nodes
_RX = deque(maxlen=20000)                        # (Zeit, Pakettyp) der letzten Stunde
_RXTXT = deque(maxlen=30)                         # zuletzt empfangene Text-Pakete mit Signal und Weg (Antwortbot, 1.8.103)
_LOCK = threading.Lock()
_started = [False]
# Rückruf fürs Dashboard (Beobachtungsliste): ON_EVENT[0](art, daten) – art „msg“ (neue Nachricht) oder „node“
# (Node hat sich gemeldet). Wird im Lesefaden gerufen und darf nicht blockieren.
ON_EVENT = [None]
# Private Kanäle (1.8.124): Schlüssel zufällig statt aus dem Namen. Ihre Nachrichten verlassen den Pi nie – keine
# Webseite, keine Benachrichtigung, keine Sicherung, kein Name/Text im Protokoll. Angezeigt werden sie nur, wenn das
# Dashboard ein Passwort hat: SHOW_PRIVATE[0]() setzt der Webserver (auth.enabled). Der Schlüssel liegt nur im Node.
SHOW_PRIVATE = [lambda: True]
PUBLIC_KEY = bytes.fromhex("8b3387e9c5cdea6ac9e5edbaa115cd72")   # Schlüssel des allgemeinen Kanals „Public“



# Unsichtbare Zeichen zusammengesetzter Emoji (1.8.212): der Verbinder U+200D (⛓️‍💥, 🏳️‍🌈, Familien), U+200C und die
# Tag-Zeichen der Regionalflaggen (Schottland, Wales). str.isprintable() hält sie für Steuerzeichen – Adverts solcher Nodes wurden
# verworfen, Nachrichten an und von ihnen abgelehnt. Echte Steuerzeichen (Zeilenumbruch, Tab, Nullbyte …) bleiben gesperrt.
_EMOJI_JOIN = {"\u200d", "\u200c"}


def printable(s):
    return all(c.isprintable() or c in _EMOJI_JOIN or 0xE0020 <= ord(c) <= 0xE007F for c in str(s))

def key_is_public(name, secret):
    """Öffentlich ist ein Kanal, dessen Schlüssel der von Public ist oder sich aus seinem Namen ergibt (#Kanal)."""
    return secret == PUBLIC_KEY or secret == hashlib.sha256(str(name).encode("utf-8")).digest()[:16]


def is_private(ch):
    try:
        return int(ch) in STATUS.get("private", [])
    except (TypeError, ValueError):
        return False


def parse_secret(text):
    """Schlüssel eines privaten Kanals aus der Eingabe: 32 Hex-Zeichen (Leerzeichen, Doppelpunkte, Bindestriche
    egal) oder ein Link meshcore://…?…secret=<hex>…&name=… – Rückgabe (bytes, name aus dem Link oder "")."""
    import urllib.parse
    t, name = str(text or "").strip(), ""
    if "://" in t or "secret=" in t:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(t).query)
        name = (q.get("name") or [""])[0].strip()
        t = (q.get("secret") or q.get("key") or [""])[0]
    h = "".join(c for c in t.lower() if c not in " :-")
    if len(h) != 32 or any(c not in "0123456789abcdef" for c in h):
        raise ValueError("Schlüssel: 32 Zeichen 0–9/a–f (wie in der MeshCore-App geteilt)")
    return bytes.fromhex(h), name


_CONNECTED_AT = [0.0]                 # Zeitpunkt des letzten Verbindens (1.8.166)
# Bot über den HAT (1.8.240, K3): openHop stellt einen Companion auf 127.0.0.1:5000 bereit – gleiche Rahmen wie am USB.
# _HAT[0]() liefert die Adresse, wenn der Bot über den HAT laufen soll (Einstellung im Dashboard), sonst None.
HAT_ADDR = "tcp:127.0.0.1:5000"
_HAT = [lambda: None]
HAT_RETRY_S = 15                      # openHop nicht erreichbar: so bald wieder versuchen (USB: 15 min)
SLOW_SEND_S = 15                      # openHop sendet erst nach seiner Wartezeit (Flood bis 5 s) und der Sendezeit
_PARKED = {}                          # USB-Companion, der ruht, solange der Bot über den HAT läuft: Anschluss → Kennung
_TCP_DOWN = set()                     # openHop nicht erreichbar: nur einmal je Ausfall ins Protokoll (sonst alle 15 s)
# Room-Server auf dem HAT (1.8.241, K6): HAT_ROOMS[0]() → [{"key": öffentlicher Schlüssel (64 Hex), "name"}]. Der Companion
# meldet sich dort ohne Passwort an – er steht seit dem Übernehmen als Admin in der Zugriffsliste des Rooms.
HAT_ROOMS = [lambda: []]
HAT_ROOM_RETRY_S = 6 * 3600           # abgelehnt: erst nach 6 h wieder (jede Anmeldung ist ein Paket übers Mesh)
_LOGINS = {}       # Kennungsanfang → {"time", "role"}: zuletzt angemeldet (1.8.172) – nur im Speicher, nie das Kennwort
LOGIN_FRESH_S = 900                   # so lange gilt eine Anmeldung am Repeater als noch gültig (dann ohne neues Anmelden fragen)
LOGIN_ROLES = {0: "guest", 1: "read_only", 2: "read_write", 3: "admin"}


def _emit(kind, data):
    cb = ON_EVENT[0]
    if cb:
        try:
            cb(kind, data)
        except Exception:
            pass


def _iso(t=None):
    return datetime.fromtimestamp(t if t is not None else time.time(), timezone.utc).isoformat(timespec="seconds")


_MIGRATED = []


def ensure_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mesh_node (
        key TEXT PRIMARY KEY, name TEXT, type INTEGER, lat REAL, lon REAL, last_advert INTEGER,
        first_seen TEXT, last_seen TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS mesh_msg (
        id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, sender_ts INTEGER, kind TEXT, channel INTEGER,
        channel_name TEXT, sender TEXT, text TEXT, snr REAL, hops INTEGER, UNIQUE(kind, channel, sender_ts, text))""")
    db.execute("CREATE INDEX IF NOT EXISTS mesh_msg_time ON mesh_msg(time)")
    # gelöschte Beiträge (1.8.130): nur ein Fingerabdruck, damit der Room-Server sie nach einer neuen Anmeldung nicht
    # wieder einträgt – kein Text
    db.execute("CREATE TABLE IF NOT EXISTS mesh_gone (h TEXT PRIMARY KEY, time TEXT)")
    # Telemetrie auf Anfrage (1.8.157): je Abfrage eine Zeile, nur von Hand ausgelöst – kaum Schreiblast
    db.execute("CREATE TABLE IF NOT EXISTS mesh_telem (id INTEGER PRIMARY KEY, time TEXT, key TEXT, data TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS mesh_telem_login (key TEXT PRIMARY KEY, time TEXT)")   # Telemetrie braucht Kennwort (1.8.163)
    db.execute("CREATE TABLE IF NOT EXISTS mesh_query (key TEXT, kind TEXT, time TEXT, data TEXT, PRIMARY KEY (key, kind))")   # Status/Nachbarn (1.8.165)
    if not _MIGRATED:                                    # 1.8.60: eigene Nachrichten (Richtung, Bestätigung)
        cols = {r[1] for r in db.execute("PRAGMA table_info(mesh_msg)")}
        for c, t in (("outgoing", "INTEGER DEFAULT 0"), ("ack", "TEXT"), ("delivered", "TEXT"),
                     ("private", "INTEGER DEFAULT 0")):                 # 1.8.124: privater Kanal
            if c not in cols:
                db.execute(f"ALTER TABLE mesh_msg ADD COLUMN {c} {t}")
        _MIGRATED.append(1)
    # empfangene Ankündigungen (1.8.58) – je Node und Ankündigung einmal (Wiederholungen über andere Wege zählen nicht)
    db.execute("""CREATE TABLE IF NOT EXISTS mesh_advert (
        id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, key TEXT, adv_ts INTEGER, name TEXT, type INTEGER,
        lat REAL, lon REAL, snr REAL, rssi INTEGER, hops INTEGER, path TEXT, UNIQUE(key, adv_ts))""")
    db.execute("CREATE INDEX IF NOT EXISTS mesh_advert_key ON mesh_advert(key, id)")


def _db():
    db = sqlite3.connect(DB, timeout=15)
    db.execute("PRAGMA busy_timeout=15000")
    db.execute("PRAGMA synchronous=NORMAL")                  # fsync nur beim Checkpoint (1.8.136)
    return db


# ---------- Geräte finden ----------

def _vendor(tty):
    d = os.path.realpath(os.path.join(SYS_TTY, tty, "device"))
    for _ in range(5):                                       # ttyACM: eine Ebene, ttyUSB: zwei Ebenen darüber
        f = os.path.join(d, "idVendor")
        if os.path.exists(f):
            try:
                return Path(f).read_text().strip().lower()
            except OSError:
                return ""
        d = os.path.dirname(d)
    return ""


VENDOR_NAMES = {"303a": "Espressif", "10c4": "Silicon Labs", "1a86": "WCH", "239a": "Adafruit", "2886": "Seeed",
                "1915": "Nordic"}
_MAC_RX = re.compile(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}")


def is_tcp(p):
    """Companion über TCP (openHop auf dem HAT, 1.8.240) statt am USB."""
    return str(p or "").startswith("tcp:")


def port_name(p):
    """Kurzer Name eines Anschlusses für Dashboard und Protokoll (1.8.207): „ttyACM0“ statt des festen Pfads unter
    /dev/serial/by-id – der enthält bei den ESP32-Boards (Heltec, T-Beam …) die MAC als Seriennummer, und eine MAC
    gehört nicht ins Dashboard. Ohne Gerät dahinter: der Name aus dem Pfad, MAC durch „…“ ersetzt."""
    if not p:
        return ""
    if is_tcp(p):                                            # Companion von openHop auf dem HAT (1.8.240)
        return "HAT"
    real = os.path.realpath(p)
    if real != os.path.abspath(p):                           # Verweis aufs Gerät: dessen Name (ttyACM0, ttyUSB0 …)
        return os.path.basename(real)
    return _MAC_RX.sub("…", os.path.basename(p))


def port_id(p):
    """Kennung eines Anschlusses fürs Dashboard (Auswahl „Node am USB“) statt des Pfads (1.8.207)."""
    return "dev:" + hashlib.sha1(p.encode("utf-8")).hexdigest()[:10] if p else ""


def port_from_id(pid, also=()):
    """Pfad zu einer Kennung aus port_id: unter den gesteckten Geräten oder den Pfaden in also (die gespeicherte
    Einstellung, auch wenn das Gerät gerade nicht steckt). None: unbekannt."""
    for p in [c[0] for c in candidates()] + [x for x in also if x]:
        if port_id(p) == pid:
            return p
    return None


def candidates():
    """Serielle USB-Geräte, die ein LoRa-Node sein könnten: [(Pfad by-id, /dev/tty…, Hersteller)]."""
    out = []
    for p in sorted(glob.glob(DEV_GLOB)):
        real = os.path.realpath(p)
        vid = _vendor(os.path.basename(real))
        if vid in VENDORS:
            out.append((p, real, vid))
    return out


# ---------- Verbindung ----------

class NoAccess(Exception):
    pass


class Link:
    def __init__(self, path):
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except PermissionError as e:
            raise NoAccess(str(e))
        a = termios.tcgetattr(self.fd)
        a[0] = 0                                             # iflag: roh
        a[1] = 0                                             # oflag
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL  # cflag
        a[3] = 0                                             # lflag
        a[4] = a[5] = termios.B115200
        a[6][termios.VMIN] = 0
        a[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        termios.tcflush(self.fd, termios.TCIOFLUSH)
        self.buf = b""

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def send(self, payload):
        os.write(self.fd, b"<" + len(payload).to_bytes(2, "little") + payload)

    def frame(self, timeout, wake=None):
        """Nächster Rahmen vom Node oder None nach timeout s – oder früher, wenn wake (Lese-fd der Weck-Pipe, 1.8.256)
        etwas meldet. OSError/EOFError = Verbindung weg."""
        end = time.time() + timeout
        while True:
            i = self.buf.find(b">")
            if i < 0:
                self.buf = b""
            elif len(self.buf) >= i + 3:
                n = int.from_bytes(self.buf[i + 1:i + 3], "little")
                if n == 0 or n > 300:                        # kaputter Kopf: ein Byte weiter suchen
                    self.buf = self.buf[i + 1:]
                    continue
                if len(self.buf) >= i + 3 + n:
                    f = self.buf[i + 3:i + 3 + n]
                    self.buf = self.buf[i + 3 + n:]
                    return f
                self.buf = self.buf[i:]
            left = end - time.time()
            if left <= 0:
                return None
            r, _, _ = select.select([self.fd] + ([wake] if wake is not None else []), [], [], left)
            if wake is not None and wake in r:
                _drain_wake(wake)
                if self.fd not in r:
                    return None
            if self.fd in r:
                d = os.read(self.fd, 4096)
                if not d:
                    raise EOFError("Gerät liefert nichts mehr")
                self.buf += d


class TcpLink:
    """Companion von openHop auf dem HAT (1.8.240, K3): dieselben Rahmen wie am USB („<“ an den Node, „>“ vom Node,
    2 Byte Länge), nur über TCP auf 127.0.0.1. openHop nimmt einen Client – ein zweiter verdrängt den ersten."""

    def __init__(self, addr):
        self.path = addr
        host, _, port = addr[4:].rpartition(":")
        self.sock = socket.create_connection((host or "127.0.0.1", int(port)), timeout=3)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock.settimeout(5)
        self.buf = b""

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def send(self, payload):
        self.sock.sendall(b"<" + len(payload).to_bytes(2, "little") + payload)

    def frame(self, timeout, wake=None):
        """Nächster Rahmen oder None nach timeout s bzw. wenn wake etwas meldet (1.8.256). OSError/EOFError =
        Verbindung weg (openHop beendet)."""
        end = time.time() + timeout
        while True:
            i = self.buf.find(b">")
            if i < 0:
                self.buf = b""
            elif len(self.buf) >= i + 3:
                n = int.from_bytes(self.buf[i + 1:i + 3], "little")
                if n == 0 or n > 300:
                    self.buf = self.buf[i + 1:]
                    continue
                if len(self.buf) >= i + 3 + n:
                    f = self.buf[i + 3:i + 3 + n]
                    self.buf = self.buf[i + 3 + n:]
                    return f
                self.buf = self.buf[i:]
            left = end - time.time()
            if left <= 0:
                return None
            r, _, _ = select.select([self.sock] + ([wake] if wake is not None else []), [], [], left)
            if wake is not None and wake in r:
                _drain_wake(wake)
                if self.sock not in r:
                    return None
            if self.sock in r:
                d = self.sock.recv(4096)
                if not d:
                    raise EOFError("openHop hat die Verbindung beendet")
                self.buf += d


def open_link(p):
    return TcpLink(p) if is_tcp(p) else Link(p)


# ---------- Rahmen lesen ----------

def _s8(b):
    return b - 256 if b > 127 else b


def _i32(b):
    return int.from_bytes(b, "little", signed=True)


def _u32(b):
    return int.from_bytes(b, "little")


def _str(b):
    return b.split(b"\0", 1)[0].decode("utf-8", "replace").strip()


def parse_self(f):
    # Byte 44–47 (1.8.132): Mehrfach-Bestätigung, Position im Advert, Telemetrie (Grundwerte Bit 0–1, Position 2–3,
    # Umwelt 4–5; 0 = niemand, 1 = freigegebene Kontakte, 2 = alle), Kontakte nur von Hand
    return {"type": f[1], "tx_power": f[2], "max_tx_power": f[3], "key": f[4:36].hex(), "lat": _i32(f[36:40]) / 1e6, "lon": _i32(f[40:44]) / 1e6,
            "multi_acks": f[44], "adv_loc": f[45], "telem_base": f[46] & 3, "telem_loc": (f[46] >> 2) & 3,
            "telem_env": (f[46] >> 4) & 3, "manual_add": f[47],
            "freq_mhz": _u32(f[48:52]) / 1000, "bw_khz": _u32(f[52:56]) / 1000, "sf": f[56], "cr": f[57],
            "name": f[58:].decode("utf-8", "replace").strip("\0 ")}


# Companion-Einstellungen (1.8.132) – nur diese Werte, über CMD_SET_OTHER_PARAMS (0x26, alle vier auf einmal)
SELF_OTHER = {"manual_add": (0, 1), "adv_loc": (0, 1), "telem_base": (0, 1, 2), "telem_loc": (0, 1, 2),
              "telem_env": (0, 1, 2), "multi_acks": (0, 1)}


def parse_device(f):
    d = {"fw": f[1]}
    if f[1] >= 3 and len(f) >= 80:
        d.update(max_channels=f[3], build=_str(f[8:20]), model=_str(f[20:60]), version=_str(f[60:80]))
    return d


def parse_contact(f):
    lat, lon = _i32(f[136:140]) / 1e6, _i32(f[140:144]) / 1e6
    return {"key": f[1:33].hex(), "type": f[33], "name": _str(f[100:132]), "last_advert": _u32(f[132:136]),
            "lat": lat if (lat or lon) else None, "lon": lon if (lat or lon) else None}


def parse_msg(f):
    """Kanal- oder Direktnachricht (Antwort auf „nächste Nachricht“), Protokoll ab Version 3 mit SNR."""
    code, p = f[0], 1
    snr = None
    if code in (16, 17):
        snr, p = _s8(f[1]) / 4, 4
    if code in (7, 16):
        kind, chan, sender = "dm", None, f[p:p + 6].hex()
        p += 6
    else:
        kind, chan, sender = "chan", f[p], None
        p += 1
    plen = f[p]
    hops = None if plen == 255 else plen & 0x3F
    txt_type = f[p + 1]
    ts = _u32(f[p + 2:p + 6])
    p += 6
    author = None
    if kind == "dm" and txt_type == 2:                       # „signiert“: bei Room-Servern die ersten 4 Byte des Autors
        author = f[p:p + 4].hex()
        p += 4
    text = f[p:].rstrip(b"\0").decode("utf-8", "replace")
    if kind == "chan" and ": " in text[:40]:                 # Kanal: „Name: Text“
        sender, text = text.split(": ", 1)
    return {"kind": kind, "channel": chan if kind == "chan" else -1, "sender": sender, "text": text, "sender_ts": ts,
            "snr": snr, "hops": hops, "txt_type": txt_type, "author": author}


# ---------- Ablauf ----------

class Session:
    def __init__(self, link, log):
        self.l, self.log = link, log
        self.waiting = True
        self.contacts_mod = 0
        self.tx_s = SLOW_SEND_S if is_tcp(getattr(link, "path", "")) else 6      # Antwort aufs Senden (1.8.240)
        # 1.8.241: auch Anfragen an Nodes (Status, Telemetrie, Anmeldung …) beantwortet openHop erst nach dem Senden
        self.req_s = SLOW_SEND_S if is_tcp(getattr(link, "path", "")) else 4

    def probe(self):
        """Antwortet hier ein Companion? Ohne etwas zu übernehmen (1.8.240: ruhender USB-Companion)."""
        return bool(self.request(b"\x01\x03      hesperos", (5,), timeout=5))

    def drain(self):
        while True:                                          # Aufträge aus einer früheren Verbindung verwerfen
            try:
                _n, _k, box, done = _CMDS.get_nowait()
                box.update(ok=False, error="Verbindung war weg – bitte nochmal")
                done.set()
            except queue.Empty:
                break

    def request(self, payload, want, timeout=None):
        if timeout is None:
            timeout = getattr(self, "req_s", 4)
        self.l.send(payload)
        end = time.time() + timeout
        while time.time() < end:
            f = self.l.frame(end - time.time())
            if f is None:
                break
            if f[0] in want:
                return f
            self.handle(f)
        return None

    def start(self):
        f = self.request(b"\x01\x03      hesperos", (5,), timeout=5)
        if not f:
            return False
        with _LOCK:
            STATUS["self"] = parse_self(f)
        d = self.request(b"\x16\x03", (13, 1))
        if d and d[0] == 13:
            STATUS["device"] = parse_device(d)
        self.read_channels()
        self.clock()
        self.stats()
        self.contacts()
        return True

    def read_channels(self):
        chans, priv, n = {}, [], int(STATUS["device"].get("max_channels") or 16)
        for i in range(min(n, 40)):
            c = self.request(b"\x1f" + bytes([i]), (18, 1), timeout=2)
            if not c or c[0] != 18:
                break
            name = _str(c[2:34])
            if name:
                chans[i] = name
                if not key_is_public(name, bytes(c[34:50])):    # Schlüssel nur prüfen, nie aufheben
                    priv.append(i)
        STATUS["channels"] = chans
        STATUS["private"] = priv
        mark_private([chans[i] for i in priv])
        STATUS["free_channel"] = next((i for i in range(1, min(n, 40)) if i not in chans), None)

    def clock(self):
        """Uhr des Nodes mit der des Pi vergleichen und bei mehr als CLOCK_MAX_DRIFT s stellen (der Pi hat NTP)."""
        f = self.request(b"\x05", (9, 1), timeout=3)
        if not f or f[0] != 9 or len(f) < 5:
            return
        drift = _u32(f[1:5]) - int(time.time())
        c = {"drift_s": drift, "checked": _iso()}
        if abs(drift) > CLOCK_MAX_DRIFT:
            r = self.request(b"\x06" + int(time.time()).to_bytes(4, "little"), (0, 1), timeout=3)
            c["set"] = bool(r and r[0] == 0)
            self.log("INFO" if c["set"] else "WARN", "mesh", "mesh_clock_set" if c["set"] else "mesh_clock_failed",
                     drift_s=drift)
        STATUS["clock"] = c

    def stats(self):
        """Akku, Laufzeit, Rauschen, Sende-/Empfangszeit und Paketzähler (ältere Firmware: kennt das nicht)."""
        if STATUS["stats"].get("unsupported"):
            return
        st = {}
        for sub in (0, 1, 2):
            f = self.request(bytes([56, sub]), (24, 1), timeout=3)
            if not f or f[0] != 24:
                if sub == 0:
                    STATUS["stats"] = {"unsupported": True}
                    return
                continue
            if sub == 0 and len(f) >= 11:
                st.update(battery_mv=int.from_bytes(f[2:4], "little"), uptime_s=_u32(f[4:8]))
            elif sub == 1 and len(f) >= 14:
                st.update(noise_floor=int.from_bytes(f[2:4], "little", signed=True), tx_air_s=_u32(f[6:10]),
                          rx_air_s=_u32(f[10:14]))
            elif sub == 2 and len(f) >= 26:
                st.update(recv=_u32(f[2:6]), sent=_u32(f[6:10]))
        st["time"] = _iso()
        STATUS["stats"] = st
        STATUS["radio_check"] = radio_check("companion", st.get("recv"), st.get("uptime_s"), self.log,
                                            (STATUS.get("self") or {}).get("name"))
        _emit("self_stats", dict(st, key=(STATUS.get("self") or {}).get("key", "")[:12],
                                 name=(STATUS.get("self") or {}).get("name", "")))

    def room_logins(self):
        """Am eigenen Room-Server (am USB, Text-Konsole) anmelden, damit er seine Beiträge an diesen Node schickt –
        mit dem Gast-Passwort aus seiner Konsole (wird nie angezeigt). Beim ersten Mal, nach einem Neustart des
        Servers und alle 6 h; kennt der Companion den Server noch nicht, sendet der Server eine Ankündigung."""
        for port, sv in list(SERVERS.items()):
            key = sv.get("_key")
            if sv.get("role_id") != "room_server" or not key:
                continue
            r = ROOMS.setdefault(key, {"name": sv.get("name"), "own": True})
            r["name"] = sv.get("name")
            fresh = r.get("logged_in") and r.get("server_since") == sv.get("since") and time.time() - r.get("tried", 0) < 6 * 3600
            if fresh or r.get("pending") or time.time() - r.get("tried", 0) < 120:
                continue
            r.update(tried=time.time(), server_since=sv.get("since"))
            res = self.request(b"\x1a" + bytes.fromhex(key) + (sv.get("_pw") or "").encode("utf-8"), (6, 1))
            if res and res[0] == 6:
                r.update(pending=True, failed=False)
            else:                                            # Kontakt fehlt: Server soll sich ankündigen
                r.update(pending=False, failed=False, no_contact=True, logged_in=None)
                sv["_advert"] = True
        # Room-Server auf dem HAT (1.8.241): ohne Passwort – der Companion ist dort Admin; abgelehnt: erst nach 6 h wieder
        try:
            hat_rooms = HAT_ROOMS[0]() or []
        except Exception:
            hat_rooms = []
        for hr in hat_rooms:
            key = str(hr.get("key") or "").lower()
            if len(key) != 64 or any(sv.get("_key") == key for sv in SERVERS.values()):
                continue
            r = ROOMS.setdefault(key, {"own": True})
            r.update(name=hr.get("name"), hat=True, own=True)
            wait = HAT_ROOM_RETRY_S if (r.get("logged_in") or r.get("failed")) else 120
            if r.get("pending") and time.time() - r.get("tried", 0) > 120:
                r["pending"] = False                         # Antwort kam nie: als nicht angemeldet weiter
            if r.get("pending") or time.time() - r.get("tried", 0) < wait:
                continue
            r["tried"] = time.time()
            res = self.request(b"\x1a" + bytes.fromhex(key), (6, 1))
            if res and res[0] == 6:
                r.update(pending=True, failed=False)
            else:
                r.update(pending=False, no_contact=True, logged_in=None)

    def _telemetry(self, n):
        """Telemetrie anfragen und auf die Antwort warten (bis 40 s)."""
        r = self.request(b"\x27\x00\x00\x00" + bytes.fromhex(n["key"]), (6, 1))
        if not r or r[0] != 6:
            return {"ok": False, "error": "Node hat die Anfrage abgelehnt"}
        est = int.from_bytes(r[6:10], "little") / 1000 if len(r) >= 10 else 10.0
        want, end = n["key"][:12], time.time() + max(8.0, min(40.0, est + 5))
        while time.time() < end:
            f = self.l.frame(end - time.time())
            if f is None:
                break
            if f[0] == 0x8B and f[2:8].hex() == want:
                vals = parse_lpp(f[8:])
                store_telemetry(n["key"][:12], vals)
                return {"ok": True, "values": vals}
            self.handle(f)
        return {"ok": False, "error": "Keine Antwort – der Node erlaubt Telemetrie vielleicht nur angemeldeten Nutzern", "no_answer": True}

    def _await(self, r, match, lo=8.0, hi=40.0):
        """Nach RESP_CODE_SENT (6, geschätzte Zeit in Byte 6–10) auf die passende Antwort warten; andere Rahmen
        werden normal verarbeitet. Rückgabe: Rahmen oder None."""
        est = int.from_bytes(r[6:10], "little") / 1000 if len(r) >= 10 else 10.0
        end = time.time() + max(lo, min(hi, est + 5))
        while time.time() < end:
            f = self.l.frame(end - time.time())
            if f is None:
                break
            if match(f):
                return f
            self.handle(f)
        return None

    def _status(self, n):
        """Status eines Repeaters/Room-Servers (1.8.165): Befehl 27 + Schlüssel, Antwort 0x87 (Kürzel in Byte 2–8)."""
        r = self.request(b"\x1b" + bytes.fromhex(n["key"]), (6, 1))
        if not r or r[0] != 6:
            return {"ok": False, "error": "Node hat die Anfrage abgelehnt"}
        want = n["key"][:12]
        f = self._await(r, lambda f: f[0] == 0x87 and len(f) >= 8 and f[2:8].hex() == want)
        if f is None:
            return {"ok": False, "error": "Keine Antwort – der Node gibt seinen Status vielleicht nur angemeldeten Nutzern", "no_answer": True}
        st = parse_status(f[8:])
        if not st:
            return {"ok": False, "error": "Antwort unvollständig"}
        store_query(want, "status", st)
        return {"ok": True, "status": st}

    def _neighbours(self, n):
        """Nachbarn eines Repeaters (1.8.165): binäre Anfrage (Befehl 50) Typ 6, Seiten zu 8, bis 40 Nachbarn.
        Antwort 0x8C mit derselben Kennung (tag) wie in RESP_CODE_SENT."""
        import os as _os
        out, total, off = [], None, 0
        while off < 40:
            req = bytes([6, 0, 8]) + off.to_bytes(2, "little") + bytes([0, 6]) + _os.urandom(4)
            r = self.request(b"\x32" + bytes.fromhex(n["key"]) + req, (6, 1))
            if not r or r[0] != 6:
                return {"ok": False, "error": "Node hat die Anfrage abgelehnt"} if not out else {"ok": True, "neighbours": out, "total": total}
            tag = r[2:6]
            f = self._await(r, lambda f: f[0] == 0x8C and len(f) >= 6 and f[2:6] == tag)
            if f is None:
                if out:
                    break
                return {"ok": False, "error": "Keine Antwort – der Node zeigt seine Nachbarn vielleicht nur angemeldeten Nutzern (oder seine Firmware kennt die Abfrage nicht)", "no_answer": True}
            page = parse_neighbours(f[6:], 6)
            if page is None:
                return {"ok": False, "error": "Antwort unvollständig"}
            total = page["total"]
            out += page["items"]
            off += len(page["items"])
            if not page["items"] or off >= total:
                break
        store_query(n["key"][:12], "neighbours", {"total": total, "items": out})
        return {"ok": True, "neighbours": out, "total": total}

    def _owner(self, n):
        """Eigentümerinformationen eines Repeaters/Room-Servers (1.8.172): binäre Anfrage (Befehl 50) Typ 7 – Antwort
        0x8C mit Firmware-Version, Name und dem Eigentümer-Text (je eine Zeile). Nur für Angemeldete (auch Gäste)
        und erst ab neuerer Firmware."""
        r = self.request(b"\x32" + bytes.fromhex(n["key"]) + bytes([7]), (6, 1))
        if not r or r[0] != 6:
            return {"ok": False, "error": "Node hat die Anfrage abgelehnt"}
        tag = r[2:6]
        f = self._await(r, lambda f: f[0] == 0x8C and len(f) >= 6 and f[2:6] == tag)
        if f is None:
            return {"ok": False, "error": "Keine Antwort – Eigentümerinfos gibt der Node nur angemeldeten Nutzern (oder seine Firmware kennt die Abfrage nicht)", "no_answer": True}
        o = parse_owner(f[6:])
        store_query(n["key"][:12], "owner", o)
        return {"ok": True, "owner": o}

    def _login(self, n, pw):
        """Am Node anmelden (1.8.162, eigene Funktion seit 1.8.172). Rückgabe None (angemeldet, Rolle in _LOGINS)
        oder ein Fehler-dict. Das Kennwort wird nirgends gespeichert oder protokolliert."""
        seen, res = [], None
        for attempt in (1, 2):
            r = self.request(b"\x1a" + bytes.fromhex(n["key"]) + pw.encode("utf-8"), (6, 1))
            if not r or r[0] != 6:
                return {"ok": False, "error": "Anmeldung ließ sich nicht senden"}
            flood = len(r) > 1 and r[1] == 1
            est = int.from_bytes(r[6:10], "little") / 1000 if len(r) >= 10 else 10.0
            want, end = n["key"][:12], time.time() + max(20.0, min(60.0, est + 10))
            while time.time() < end:
                f = self.l.frame(end - time.time())
                if f is None:
                    break
                if f[0] in (0x85, 0x86) and len(f) >= 8 and f[2:8].hex() == want:
                    res = f
                    break
                seen.append(f"{f[0]:02x}")
                self.handle(f)
            if res is not None or flood or attempt == 2:
                break
            # über einen gespeicherten (vielleicht veralteten) Weg gesendet: Weg vergessen, noch einmal als Flood
            self.request(b"\x0d" + bytes.fromhex(n["key"]), (0, 1))
        if res is None:
            return {"ok": False, "error": "Keine Antwort auf die Anmeldung – Kennwort falsch oder Node gerade nicht erreichbar",
                    "login": "no_answer", "seen": " ".join(sorted(set(seen)))[:60]}
        if res[0] == 0x86:
            return {"ok": False, "error": "Kennwort abgelehnt", "login": "refused"}
        _LOGINS[n["key"][:12]] = {"time": time.time(), "role": login_role(res)}
        return None

    def _trace(self, n):
        """Ist der Node gerade erreichbar? (1.8.167) MeshCore-Trace: ein Paket läuft den angegebenen Weg ab – vom Pi
        über die Repeater zum Node und denselben Weg zurück – und sammelt an jedem Sprung das SNR. Den Weg dorthin
        kennt der Pi aus dem letzten Advert des Nodes (dessen Weg rückwärts). Weiterleiten können nur Repeater und
        Room-Server; ein Companion lässt sich so nicht anpingen. Befehl 36: Kennung (4), Prüfcode (4, hier 0),
        Flags (Bit 0–1: Kennungsgröße 1 << n Bytes), Weg. Antwort 0x89 mit derselben Kennung."""
        import os as _os
        if n.get("type") not in (2, 3):                       # Companion & Co. leiten nichts weiter: Wegsuche (1.8.173)
            return self._discover(n)
        hops = last_path(n["key"][:12])
        if hops is None:
            return {"ok": False, "error": "Kein Weg zu diesem Node bekannt (noch kein Advert empfangen)"}
        size = len(hops[0]) // 2 if hops else 1
        if size not in (1, 2) or any(len(h) != size * 2 for h in hops):
            size, hops = 1, [h[:2] for h in hops]                 # 3-Byte-Kennungen kennt Trace nicht: das erste Byte reicht
        bits = {1: 0, 2: 1}[size]
        way = list(reversed(hops)) + [n["key"][:size * 2]] + hops      # hin (vom Pi aus), der Node, zurück
        tag = _os.urandom(4)
        t0 = time.time()
        r = self.request(b"\x24" + tag + bytes(4) + bytes([bits]) + bytes.fromhex("".join(way)), (6, 1))
        if not r or r[0] != 6:
            return {"ok": False, "error": "Node hat den Ping abgelehnt"}
        f = self._await(r, lambda f: f[0] == 0x89 and len(f) >= 12 and f[4:8] == tag, lo=10.0, hi=60.0)
        rtt = round(time.time() - t0, 1)
        if f is None:
            store_query(n["key"][:12], "trace", {"ok": False, "hops": len(way)})
            return {"ok": True, "reached": False, "hops": len(way)}
        res = parse_trace(f)
        res.update(ok=True, reached=True, rtt_s=rtt)
        store_query(n["key"][:12], "trace", {"ok": True, "rtt_s": rtt, "path": res["path"], "final_snr": res["final_snr"]})
        return res

    def _discover(self, n):
        """„Ping“ für Companions (1.8.173): MeshCore-Wegsuche (Befehl 52) – eine Telemetrie-Anfrage als Flood, der Node
        antwortet selbst und schickt beide Wege mit (0x8D: Kennungsanfang, Weg hin, Weg zurück; Weglänge je wie im
        Paketkopf: Bit 0–5 Anzahl, Bit 6–7 Kennungsgröße − 1). Geht nur an Kontakte des Companions – fehlt der Node,
        wird er dafür kurz eingetragen und danach wieder entfernt. Gibt der Node Telemetrie an niemanden heraus,
        kommt keine Antwort, obwohl er erreichbar wäre."""
        added = False
        try:
            if n["key"] not in self.contact_keys():
                r = self.request(contact_frame(n), (0, 1))
                if not r or r[0] != 0:
                    return {"ok": False, "error": "Node ließ sich nicht als Kontakt eintragen (Liste voll?)"}
                added = True
            t0 = time.time()
            r = self.request(b"\x34\x00" + bytes.fromhex(n["key"]), (6, 1))
            if not r or r[0] != 6:
                return {"ok": False, "error": "Node hat den Ping abgelehnt"}
            want = n["key"][:12]
            f = self._await(r, lambda f: f[0] == 0x8D and len(f) >= 9 and f[2:8].hex() == want, lo=15.0, hi=60.0)
            rtt = round(time.time() - t0, 1)
        finally:
            if added:
                self.request(b"\x0f" + bytes.fromhex(n["key"]), (0, 1))
        if f is None:
            store_query(want, "trace", {"ok": False, "kind": "discover"})
            return {"ok": True, "reached": False, "kind": "discover"}
        res = parse_discovery(f)
        res.update(ok=True, reached=True, rtt_s=rtt, kind="discover")
        store_query(want, "trace", {"ok": True, "kind": "discover", "rtt_s": rtt, "out": res["out"], "back": res["back"]})
        return res

    # ------------------------------------------------ Region (Scope) des Companions (1.8.186)
    def _scope_get(self):
        """Standard-Region, mit der der Companion Flood-Pakete markiert (Befehl 64 → 28 [Name 31][Schlüssel 16]).
        Rückgabe {"ok", "name"} – name "" = keine Region; ok False bei Firmware ohne Region."""
        f = self.request(bytes([64]), (28, 1), timeout=5)
        if not f or f[0] != 28:
            return {"ok": False, "error": "Der Node kennt keine Regionen (Companion-Firmware ab 1.12 nötig)"}
        name = f[1:32].split(b"\0", 1)[0].decode("utf-8", "replace") if len(f) >= 32 else ""
        return {"ok": True, "name": name}

    def _scope_set(self, name):
        """Standard-Region setzen (Befehl 63): Name und Schlüssel = SHA-256 von „#name“ (öffentliche Region, wie in
        der Firmware). Leer = keine Region (ohne Markierung senden)."""
        if not name:
            r = self.request(bytes([63]), (0, 1), timeout=5)
        else:
            nb = name.encode("utf-8")
            key = hashlib.sha256(b"#" + nb).digest()[:16]
            r = self.request(bytes([63]) + nb + bytes(31 - len(nb)) + key, (0, 1), timeout=5)
        if not r or r[0] != 0:
            return {"ok": False, "error": "Der Node hat die Region abgelehnt (Companion-Firmware ab 1.12 nötig)"}
        return {"ok": True, "name": name}

    def _regions(self, n, hops):
        """Welche Regionen leitet ein Repeater weiter? (1.8.186) Anonyme Anfrage (Befehl 57, Typ 1) – geht nur
        direkt, also über den Weg seines letzten Adverts (hin: rückwärts, zurück: wie gehört). Antwort 0x8C mit
        derselben Kennung: Uhr (4 Byte), dann die Namen durch Kommas („*“ = auch ohne Region). Fehlt der Repeater in
        den Kontakten, wird er dafür mit diesem Weg eingetragen und danach wieder entfernt."""
        size = len(hops[0]) // 2 if hops else 1
        if size not in (1, 2, 3) or any(len(h) != size * 2 for h in hops):
            return {"ok": False, "error": "Weg nicht lesbar"}
        plen = len(hops) | ((size - 1) << 6)
        out = bytes.fromhex("".join(reversed(hops)))
        back = bytes.fromhex("".join(hops))
        added, old = False, None
        try:
            have = self.contact_frames()
            old = have.get(n["key"])                             # schon Kontakt: danach genau so zurückschreiben
            fr = bytearray(b"\x09" + old) if old and len(old) == 143 else bytearray(contact_frame(n))
            fr[35] = plen                                        # Weg statt „unbekannt“: die Anfrage muss direkt gehen
            fr[36:100] = out + bytes(64 - len(out))
            r = self.request(bytes(fr), (0, 1))
            if not r or r[0] != 0:
                old = None
                return {"ok": False, "error": "Repeater ließ sich nicht als Kontakt eintragen (Liste voll?)"}
            added = not old
            r = self.request(b"\x39" + bytes.fromhex(n["key"]) + bytes([1, plen]) + back, (6, 1))
            if not r or r[0] != 6:
                return {"ok": False, "error": "Anfrage abgelehnt"}
            tag = r[2:6]
            f = self._await(r, lambda f: f[0] == 0x8C and len(f) >= 10 and f[2:6] == tag, lo=8.0, hi=25.0)
        finally:
            if added:
                self.request(b"\x0f" + bytes.fromhex(n["key"]), (0, 1))
            elif old and len(old) == 143:
                self.request(b"\x09" + old, (0, 1))             # Kontakt wie vorher (auch sein Weg)
        if f is None:
            return {"ok": True, "answered": False}
        txt = f[10:].split(b"\0", 1)[0].decode("utf-8", "replace")
        names = [x.strip() for x in txt.split(",") if x.strip()]
        return {"ok": True, "answered": True, "regions": [x for x in names if x != "*" and not x.startswith("$")],
                "unscoped": "*" in names}

    def refresh_self(self):
        f = self.request(b"\x01\x03      hesperos", (5,), timeout=5)
        if f:
            with _LOCK:
                STATUS["self"] = parse_self(f)

    def run_command(self, name, kw):
        """Ein Auftrag aus dem Dashboard. Rückgabe dict(ok, error?)."""
        ok = lambda r: bool(r and r[0] == 0)
        if name == "name":
            n = str(kw.get("name", "")).strip()
            if not 0 < len(n.encode("utf-8")) <= 31:
                return {"ok": False, "error": "Name: 1 bis 31 Zeichen"}
            r = self.request(b"\x08" + n.encode("utf-8"), (0, 1))
            self.refresh_self()
            return {"ok": ok(r)}
        if name == "position":
            lat, lon = kw.get("lat"), kw.get("lon")
            if lat is None or lon is None:
                lat = lon = 0.0                              # 0/0 = keine Position
            r = self.request(b"\x0e" + int(float(lat) * 1e6).to_bytes(4, "little", signed=True)
                             + int(float(lon) * 1e6).to_bytes(4, "little", signed=True) + bytes(4), (0, 1))
            self.refresh_self()
            return {"ok": ok(r)}
        if name == "channel_add":
            mode = str(kw.get("mode") or "public")              # public (#Kanal) · new (privat anlegen) · join (beitreten)
            n = str(kw.get("name", "")).strip()
            if mode == "public":
                if not n.startswith("#"):
                    n = "#" + n
                if not 1 < len(n.encode("utf-8")) <= 31 or " " in n:
                    return {"ok": False, "error": "Kanal: #name ohne Leerzeichen, höchstens 30 Zeichen"}
                secret = hashlib.sha256(n.encode("utf-8")).digest()[:16]   # öffentlicher #Kanal: Schlüssel aus dem Namen
            elif mode in ("new", "join"):
                if mode == "join":
                    try:
                        secret, link_name = parse_secret(kw.get("secret"))
                    except ValueError as e:
                        return {"ok": False, "error": str(e)}
                    n = n or link_name
                else:
                    secret = os.urandom(16)                     # 128 Bit Zufall – nur im Node gespeichert
                if not n or n.startswith("#") or not 0 < len(n.encode("utf-8")) <= 31 or not printable(n):
                    return {"ok": False, "error": "Privater Kanal: Name ohne # davor, höchstens 31 Zeichen"}
                if key_is_public(n, secret):
                    return {"ok": False, "error": "Dieser Schlüssel ist der eines öffentlichen Kanals"}
            else:
                return {"ok": False, "error": "unbekannte Art"}
            if n.lower() in (v.lower() for v in STATUS["channels"].values()):
                return {"ok": False, "error": "Kanal ist schon eingetragen"}
            idx = STATUS.get("free_channel")
            if idx is None:
                return {"ok": False, "error": "Kein Kanalplatz mehr frei"}
            r = self.request(b"\x20" + bytes([idx]) + n.encode("utf-8").ljust(32, b"\0") + secret, (0, 1))
            secret = None
            self.read_channels()
            return {"ok": ok(r), "index": idx, "private": mode != "public"}
        if name == "channel_secret":                         # nur private Kanäle, frisch aus dem Node (1.8.124)
            idx = int(kw.get("index", -1))
            if not is_private(idx):
                return {"ok": False, "error": "Nur bei privaten Kanälen"}
            c = self.request(b"\x1f" + bytes([idx]), (18, 1), timeout=3)
            if not c or c[0] != 18:
                return {"ok": False, "error": "Node antwortet nicht"}
            return {"ok": True, "name": _str(c[2:34]), "secret": bytes(c[34:50]).hex()}
        if name == "channel_delete":
            idx = int(kw.get("index", -1))
            if idx <= 0 or idx not in STATUS["channels"]:
                return {"ok": False, "error": "Diesen Kanal gibt es nicht (Public bleibt)"}
            r = self.request(b"\x20" + bytes([idx]) + bytes(32) + bytes(16), (0, 1))
            self.read_channels()
            return {"ok": ok(r)}
        if name in ("telemetry", "status", "neighbours", "owner", "all"):    # Abfragen bei einem Node (1.8.157, 1.8.165, 1.8.172)
            n = node_row(kw.get("key"))
            if not n or len(n["key"]) != 64:
                return {"ok": False, "error": "Node unbekannt oder Schlüssel unvollständig"}
            pw = str(kw.get("password") or "")
            if len(pw.encode("utf-8")) > 15:
                return {"ok": False, "error": "Kennwort: höchstens 15 Zeichen"}
            parts = QUERY_ALL if name == "all" else (name,)
            k12 = n["key"][:12]
            # 1.8.162: mit dem Kennwort anmelden, das im Steckbrief eingegeben wurde (Repeater geben vieles nur
            # angemeldeten Nutzern). Anmelden geht nur an Kontakte des Companions – fehlt der Node dort, wird er dafür
            # kurz eingetragen und danach wieder entfernt. 1.8.172: eine Anmeldung gilt 15 min – so lange wird ohne
            # neues Anmelden gefragt; kommt dann keine Antwort, wird mit dem Kennwort neu angemeldet.
            added, out, login = False, {}, None
            try:
                if pw and n["key"] not in self.contact_keys():
                    r = self.request(contact_frame(n), (0, 1))
                    if not r or r[0] != 0:
                        return {"ok": False, "error": "Node ließ sich nicht als Kontakt eintragen (Liste voll?)"}
                    added = True
                fresh = time.time() - (_LOGINS.get(k12) or {}).get("time", 0) < LOGIN_FRESH_S
                if pw and not fresh:
                    err = self._login(n, pw)
                    if err:
                        return err
                    login = "ok"
                for q in parts:
                    res = getattr(self, "_" + q)(n)
                    if not res.get("ok") and res.get("no_answer") and pw and login is None:
                        err = self._login(n, pw)               # Anmeldung abgelaufen: neu anmelden, noch einmal fragen
                        if err:
                            return err
                        login = "ok"
                        res = getattr(self, "_" + q)(n)
                    out[q] = res
            finally:
                if added:
                    self.request(b"\x0f" + bytes.fromhex(n["key"]), (0, 1))
            if pw and k12 in _LOGINS:                          # angemeldet (eben oder noch gültig)
                login = "ok"
            role = (_LOGINS.get(k12) or {}).get("role") if pw else None
            if name != "all":
                res = dict(out[name])
            else:
                res = {"ok": any(r.get("ok") for r in out.values()), "parts": {q: {"ok": bool(r.get("ok")), "error": r.get("error")} for q, r in out.items()}}
                if not res["ok"]:
                    res["error"] = next((r.get("error") for r in out.values() if r.get("error")), "Keine Antwort")
                    res["no_answer"] = all(r.get("no_answer") for r in out.values())
            if login:
                res.update(login=login, role=role)
            return res
        if name == "scope_get":                              # Region (Scope) des Companions (1.8.186)
            return self._scope_get()
        if name == "scope_set":
            nm = str(kw.get("name") or "").strip().lstrip("#")
            if nm and not REGION_RE.fullmatch(nm):
                return {"ok": False, "error": "Region: 1 bis 29 Zeichen, nur Buchstaben, Ziffern, - _ ."}
            return self._scope_set(nm)
        if name == "regions":                                # welche Regionen leitet ein Repeater weiter?
            n = node_row(kw.get("key"))
            if not n or len(n["key"]) != 64:
                return {"ok": False, "error": "Node unbekannt oder Schlüssel unvollständig"}
            hops = last_path(n["key"][:12])
            if hops is None:
                return {"ok": False, "error": "Kein Weg bekannt"}
            res = self._regions(n, hops)
            if res.get("ok"):
                store_regions(n["key"][:12], res, n.get("name"))
            return res
        if name == "trace":                                  # „Ping“ (1.8.167): Trace den Weg hin und zurück
            n = node_row(kw.get("key"))
            if not n or len(n["key"]) != 64:
                return {"ok": False, "error": "Node unbekannt oder Schlüssel unvollständig"}
            return self._trace(n)
        if name == "path_hash":                              # Kennung im Weg 1/2/3 Byte (1.8.165): Befehl 61, [61, 0, Modus]
            try:
                mode = int(kw.get("mode"))
            except (TypeError, ValueError):
                mode = -1
            if mode not in (0, 1, 2):
                return {"ok": False, "error": "Wert nicht erlaubt"}
            r = self.request(bytes([61, 0, mode]), (0, 1))
            if not r or r[0] != 0:
                return {"ok": False, "error": "Node hat die Einstellung abgelehnt (Firmware ab 1.14 nötig)"}
            return {"ok": True, "mode": mode}
        if name == "contact_add":                            # Kontakt am Node speichern (1.8.154)
            n = node_row(kw.get("key"))
            if not n or len(n["key"]) != 64:
                return {"ok": False, "error": "Node unbekannt oder Schlüssel unvollständig"}
            have = self.contact_keys()
            if n["key"] in have:
                return {"ok": True, "already": True}
            r = self.request(contact_frame(n), (0, 1))
            return {"ok": ok(r), **({} if ok(r) else {"error": "Node hat den Kontakt abgelehnt (Liste voll?)"})}
        if name == "send":                                   # Nachricht ins Mesh (1.8.60)
            return self.send_text(kw)
        if name == "other":                                  # Verhalten (1.8.132): eine Einstellung, die übrigen wie sie sind
            k = str(kw.get("setting", ""))
            try:
                v = int(kw.get("value"))
            except (TypeError, ValueError):
                v = -1
            me = dict(STATUS.get("self") or {})
            if k not in SELF_OTHER or v not in SELF_OTHER[k] or "manual_add" not in me:
                return {"ok": False, "error": "Wert nicht erlaubt"}
            me[k] = v
            tel = (me["telem_base"] & 3) | ((me["telem_loc"] & 3) << 2) | ((me["telem_env"] & 3) << 4)
            r = self.request(b"\x26" + bytes([me["manual_add"], tel, me["adv_loc"], me["multi_acks"]]), (0, 1))
            self.refresh_self()
            if ok(r) and (STATUS.get("self") or {}).get(k) not in (v, None):
                return {"ok": False, "error": f"Node hat {STATUS['self'][k]} übernommen statt {v}"}
            return {"ok": ok(r)} if ok(r) else {"ok": False, "error": "Node hat die Einstellung abgelehnt"}
        if name == "radio_profile":                          # Funkprofil (1.8.132): speichern, neu starten, prüfen
            pid = str(kw.get("profile", ""))
            if pid not in RADIO_PROFILES:
                return {"ok": False, "error": "unbekanntes Profil"}
            me = STATUS.get("self") or {}
            if radio_profile(me.get("freq_mhz"), me.get("bw_khz"), me.get("sf"), me.get("cr")) == pid:
                return {"ok": True, "reply": "schon eingestellt"}
            f_, b_, sf_, cr_ = RADIO_PROFILES[pid]
            r = self.request(b"\x0b" + int(round(float(f_) * 1000)).to_bytes(4, "little")
                             + int(round(float(b_) * 1000)).to_bytes(4, "little") + bytes([int(sf_), int(cr_)]), (0, 1))
            if not ok(r):
                return {"ok": False, "error": "Node hat die Funkwerte abgelehnt"}
            _RADIO_CHECK["companion"] = {"profile": pid, "t": time.time(), "state": "pending"}
            STATUS["radio_check"] = {"profile": pid, "state": "pending"}
            self.log("INFO", "mesh", "mesh_radio_changed", profile=pid, device=me.get("name"))
            self.l.send(b"\x13reboot")              # Funkwerte gelten erst nach dem Neustart
            return {"ok": True}
        if name == "reboot":
            self.l.send(b"\x13reboot")
            return {"ok": True}
        if name == "advert":                                 # Advert versenden: 0 = nur direkte Nachbarn, 1 = übers Mesh
            flood = bool(kw.get("flood"))
            r = self.request(b"\x07" + bytes([1 if flood else 0]), (0, 1), timeout=max(4, self.tx_s))
            if ok(r):
                self.log("INFO", "mesh", "mesh_advert_sent", flood=flood)
                _emit("advert_sent", {"flood": flood})
            return {"ok": ok(r)} if ok(r) else {"ok": False, "error": "Node hat das Advert abgelehnt"}
        if name in ("clone_read", "identity_new", "clone_write"):         # Übernehmen auf den HAT (1.8.240, K4)
            return self._clone(name, kw)
        if name == "room_login":                             # Room-Server auf dem HAT (1.8.241): einmal als Admin anmelden
            key = str(kw.get("key") or "").lower()
            pw = str(kw.get("password") or "")
            if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
                return {"ok": False, "error": "Schlüssel des Rooms unbekannt"}
            if not 0 < len(pw.encode("utf-8")) <= 15:
                return {"ok": False, "error": "Passwort: 1 bis 15 Zeichen"}
            if key not in self.contact_keys():                # Room als Kontakt eintragen (bleibt – er gehört uns)
                nb = str(kw.get("name") or "Room").encode("utf-8")[:31]
                fr = b"\x09" + bytes.fromhex(key) + bytes([3, 0, 0xFF]) + bytes(64) + nb + bytes(32 - len(nb)) + bytes(12)
                if not ok(self.request(fr, (0, 1))):
                    return {"ok": False, "error": "Room ließ sich nicht als Kontakt eintragen (Liste voll?)"}
            err = self._login({"key": key}, pw)
            pw = None
            r = ROOMS.setdefault(key, {"own": True})
            r.update(name=kw.get("name") or r.get("name"), hat=True, own=True, tried=time.time(), pending=False)
            if err:
                r.update(failed=True, logged_in=None)
                return err
            role = (_LOGINS.get(key[:12]) or {}).get("role")
            r.update(failed=False, logged_in=_iso(), admin=role == "admin", no_contact=False)
            return {"ok": True, "role": role}
        return {"ok": False, "error": "unbekannter Auftrag"}

    # ------------------------------------------------ Übernehmen auf den HAT (1.8.240, K4)
    # Was der USB-Node weiß, kommt in den Companion von openHop: Identität (privater Schlüssel, wenn die Firmware ihn
    # herausgibt), Kanäle samt Schlüsseln, Kontakte (genau so, mit Weg), Name, Position, Verhalten, Region. Das Ergebnis
    # von clone_read bleibt nur im Speicher des Webservers; Schlüssel kommen nie ins Protokoll oder Dashboard.
    def _clone(self, name, kw):
        tcp = is_tcp(getattr(self.l, "path", ""))
        if name in ("clone_read", "identity_new") and tcp:
            return {"ok": False, "error": "Das geht nur mit dem Node am USB"}
        if name == "clone_write" and not tcp:
            return {"ok": False, "error": "Das geht nur mit dem Companion auf dem HAT"}
        n_ch = min(int(STATUS["device"].get("max_channels") or 16), 40)
        if name == "clone_read":
            out = {"ok": True, "key": None}
            r = self.request(b"\x17", (14, 15, 1), timeout=4)
            if r and r[0] == 14 and len(r) >= 65:
                out.update(key=bytes(r[1:65]).hex(), key_state="ok")
            else:                                            # 15: Firmware ohne ENABLE_PRIVATE_KEY_EXPORT
                out["key_state"] = "disabled" if r and r[0] == 15 else "error"
            r = None
            chans = []
            for i in range(n_ch):
                c = self.request(b"\x1f" + bytes([i]), (18, 1), timeout=2)
                if not c or c[0] != 18:
                    break
                if _str(c[2:34]):
                    chans.append({"index": i, "name": _str(c[2:34]), "secret": bytes(c[34:50]).hex()})
            out["channels"] = chans
            out["contacts"] = [f.hex() for f in self.contact_frames().values()]
            self.refresh_self()
            me = dict(STATUS.get("self") or {})
            out["self"] = {k: me.get(k) for k in ("name", "lat", "lon", "tx_power", "freq_mhz", "bw_khz", "sf", "cr") + tuple(SELF_OTHER)}
            out["self"]["model"] = (STATUS.get("device") or {}).get("model")       # Verstärker mitrechnen (1.8.301)
            f = self.request(bytes([64]), (28, 1), timeout=5)           # Region: Name und Schlüssel, wie sie sind
            out["scope"] = ({"name": f[1:32].split(b"\0", 1)[0].decode("utf-8", "replace"), "key": bytes(f[32:48]).hex()}
                            if f and f[0] == 28 and len(f) >= 48 else None)
            return out
        if name == "identity_new":
            # Zufälliger Schlüssel im Format der Firmware (SHA-512 des Zufalls, geklemmt); den öffentlichen Teil rechnet
            # der Node selbst und lehnt ab, wenn er mit 00/FF beginnt (Fehler 6) – dann mit neuem Zufall noch einmal
            old = (STATUS.get("self") or {}).get("key", "")
            for _ in range(8):
                prv = bytearray(hashlib.sha512(os.urandom(32)).digest())
                prv[0] &= 248
                prv[31] = (prv[31] & 63) | 64
                r = self.request(b"\x18" + bytes(prv), (0, 1, 15), timeout=5)
                prv = None
                if not r:
                    return {"ok": False, "error": "Node antwortet nicht"}
                if r[0] == 15:
                    return {"ok": False, "error": "Die Firmware des Nodes nimmt keinen neuen Schlüssel an"}
                if r[0] == 0:
                    self.refresh_self()
                    if (STATUS.get("self") or {}).get("key", "") == old:
                        return {"ok": False, "error": "Node meldet noch den alten Schlüssel"}
                    self.log("INFO", "mesh", "mesh_identity_new", node=(STATUS.get("self") or {}).get("name"))
                    return {"ok": True}
                if len(r) < 2 or r[1] != 6:
                    return {"ok": False, "error": f"Node hat den Schlüssel abgelehnt (Fehler {r[1] if len(r) > 1 else '?'})"}
            return {"ok": False, "error": "Node hat keinen neuen Schlüssel angenommen"}
        # clone_write
        d = kw.get("data") or {}
        me = d.get("self") or {}
        ok = lambda r: bool(r and r[0] == 0)
        res = {"ok": True, "channels": 0, "contacts": 0, "failed": 0}
        nb = str(me.get("name") or "").strip().encode("utf-8")[:31]
        if nb and not ok(self.request(b"\x08" + nb, (0, 1))):
            res["failed"] += 1
        if me.get("lat") is not None and me.get("lon") is not None:
            r = self.request(b"\x0e" + int(round(float(me["lat"]) * 1e6)).to_bytes(4, "little", signed=True)
                             + int(round(float(me["lon"]) * 1e6)).to_bytes(4, "little", signed=True) + bytes(4), (0, 1))
            res["failed"] += 0 if ok(r) else 1
        if all(isinstance(me.get(k), int) for k in SELF_OTHER):
            tel = (me["telem_base"] & 3) | ((me["telem_loc"] & 3) << 2) | ((me["telem_env"] & 3) << 4)
            res["failed"] += 0 if ok(self.request(b"\x26" + bytes([me["manual_add"], tel, me["adv_loc"], me["multi_acks"]]), (0, 1))) else 1
        sc = d.get("scope")
        if isinstance(sc, dict):
            scn = str(sc.get("name") or "").encode("utf-8")[:31]
            r = self.request(bytes([63]) + (scn + bytes(31 - len(scn)) + bytes.fromhex(sc.get("key") or "")[:16].ljust(16, b"\0") if scn else b""), (0, 1))
            res["failed"] += 0 if ok(r) else 1
        if kw.get("path_hash") in (0, 1, 2):
            res["failed"] += 0 if ok(self.request(bytes([61, 0, kw["path_hash"]]), (0, 1))) else 1
        # Kanäle auf dieselben Plätze; was der Companion auf dem HAT sonst noch hat, wird geleert
        want = {int(c["index"]): c for c in d.get("channels") or []}
        have = set()
        for i in range(n_ch):
            c = self.request(b"\x1f" + bytes([i]), (18, 1), timeout=2)
            if not c or c[0] != 18:
                break
            if _str(c[2:34]):
                have.add(i)
        for i in sorted(set(want) | have):
            c = want.get(i)
            if i >= n_ch:
                res["failed"] += 1
                continue
            body = c["name"].encode("utf-8")[:31].ljust(32, b"\0") + bytes.fromhex(c["secret"])[:16].ljust(16, b"\0") if c else bytes(48)
            if ok(self.request(b"\x20" + bytes([i]) + body, (0, 1))):
                res["channels"] += 1 if c else 0
            else:
                res["failed"] += 1
            body = None
        for fh in d.get("contacts") or []:
            if ok(self.request(b"\x09" + bytes.fromhex(fh), (0, 1), timeout=5)):
                res["contacts"] += 1
            else:
                res["failed"] += 1
        self.read_channels()
        self.refresh_self()
        self.contacts_mod = 0
        self.contacts()
        res["private"] = len(STATUS.get("private") or [])
        return res

    def send_text(self, kw):
        """Kanalnachricht (channel = Nummer) oder Direktnachricht (to = Schlüsselanfang, 12 Zeichen) senden und als
        eigene Nachricht eintragen. Bei Direktnachrichten merkt sich der Pi den Bestätigungscode des Nodes."""
        text = str(kw.get("text", "")).strip()
        me = STATUS.get("self", {}).get("name") or "?"
        ts = int(time.time())
        if not text:
            return {"ok": False, "error": "Kein Text"}
        if "\n" in text or not printable(text):
            return {"ok": False, "error": "Nur eine Zeile ohne Steuerzeichen"}
        if kw.get("to"):
            to = str(kw["to"]).lower()
            if len(to) != 12 or any(c not in "0123456789abcdef" for c in to):
                return {"ok": False, "error": "Empfänger unbekannt"}
            if len(text.encode("utf-8")) > MAX_DM:
                return {"ok": False, "error": f"Zu lang – höchstens {MAX_DM} Byte"}
            reset = False
            if path_stale(to):                               # alter Weg: vergessen, dann sendet der Node per Flood (1.8.301)
                n = node_row(to)
                if n and len(n["key"]) == 64:
                    q = self.request(b"\x0d" + bytes.fromhex(n["key"]), (0, 1))
                    reset = bool(q) and q[0] == 0
                _FLOODED.discard(to)
            r = self.request(b"\x02\x00\x00" + ts.to_bytes(4, "little") + bytes.fromhex(to) + text.encode("utf-8"), (6, 1), timeout=self.tx_s)
            if not r or r[0] != 6:
                return {"ok": False, "error": "Node kennt den Empfänger nicht (nicht in seinen Kontakten)" if r else "Node antwortet nicht"}
            ack = r[2:6].hex() if len(r) >= 6 else None
            if len(_SENT_DM) > 200:
                _SENT_DM.clear()
            _SENT_DM[to] = [ack, time.time(), not ack or ack == "00000000"]     # ohne Code kommt keine Bestätigung
            store_msg({"sender_ts": ts, "kind": "dm", "channel": -1, "channel_name": "", "sender": to, "text": text,
                       "snr": None, "hops": None}, outgoing=True, ack=ack)
            self.log("INFO", "mesh", "mesh_sent", kind="dm", to=_dm_name(to), flood=bool(r[1]) if len(r) > 1 else None,
                     **({"path_reset": True} if reset else {}))
            return {"ok": True, "flood": bool(r[1]) if len(r) > 1 else None}
        try:
            ch = int(kw.get("channel"))
        except (TypeError, ValueError):
            return {"ok": False, "error": "Kanal wählen"}
        if ch not in STATUS["channels"]:
            return {"ok": False, "error": "Diesen Kanal gibt es nicht"}
        priv = is_private(ch)
        if priv and not SHOW_PRIVATE[0]():
            return {"ok": False, "error": "Privater Kanal: erst ein Passwort fürs Dashboard festlegen"}
        room = MAX_CHAN - len(me.encode("utf-8")) - 2           # der Node setzt „Name: “ davor
        if len(text.encode("utf-8")) > room:
            return {"ok": False, "error": f"Zu lang – höchstens {room} Byte"}
        r = self.request(b"\x03\x00" + bytes([ch]) + ts.to_bytes(4, "little") + text.encode("utf-8"), (0, 1), timeout=self.tx_s)
        if not r or r[0] != 0:
            return {"ok": False, "error": "Node hat die Nachricht abgelehnt" if r else "Node antwortet nicht"}
        store_msg({"sender_ts": ts, "kind": "chan", "channel": ch, "channel_name": STATUS["channels"][ch], "sender": me,
                   "text": text, "snr": None, "hops": None, "private": priv}, outgoing=True)
        self.log("INFO", "mesh", "mesh_sent", kind="chan", channel="privat" if priv else STATUS["channels"][ch])
        _emit("sent", {"kind": "chan", "channel": ch, "channel_name": STATUS["channels"][ch], "sender": me, "text": text,
                       "sender_ts": ts, "private": priv})
        return {"ok": True}

    def contact_keys(self):
        """Alle Kontakte am Node (volle Liste, nicht nur Änderungen): Menge der Schlüssel."""
        return set(self.contact_frames())

    def contact_frames(self):
        """Alle Kontakte am Node: {Schlüssel: Rahmen} – der Rahmen (ohne Code) passt als Inhalt für
        CMD_ADD_UPDATE_CONTACT, damit lässt sich ein Kontakt genau so wiederherstellen (1.8.186)."""
        self.l.send(b"\x04")
        out, end = {}, time.time() + 15
        while time.time() < end:
            f = self.l.frame(end - time.time())
            if f is None or f[0] in (1, 4):
                break
            if f[0] == 3:
                out[f[1:33].hex()] = bytes(f[1:144])
            elif f[0] != 2:
                self.handle(f)
        return out

    def contacts(self):
        self.l.send(b"\x04" + (self.contacts_mod.to_bytes(4, "little") if self.contacts_mod else b""))
        got, end = [], time.time() + 15
        while time.time() < end:
            f = self.l.frame(end - time.time())
            if f is None:
                break
            if f[0] == 3:
                got.append(parse_contact(f))
            elif f[0] == 4:
                self.contacts_mod = _u32(f[1:5]) or self.contacts_mod
                break
            elif f[0] == 1:
                break
            elif f[0] != 2:
                self.handle(f)
        store_nodes(got)

    def sync(self):
        for _ in range(200):
            f = self.request(b"\x0a", (7, 8, 16, 17, 10, 1), timeout=4)
            if not f or f[0] in (10, 1):
                break
            m = parse_msg(f)
            m["channel_name"] = STATUS["channels"].get(m["channel"], "") if m["kind"] == "chan" else ""
            m["private"] = m["kind"] == "chan" and is_private(m["channel"])
            if m["kind"] == "dm":
                room = _node_by_prefix(m["sender"])
                if room and room["type"] == 3 and m["author"]:   # Beitrag vom schwarzen Brett eines Room-Servers
                    a = _node_by_prefix(m["author"])
                    m.update(kind="room", channel=-2, channel_name=room["name"] or m["sender"],
                             sender=(a["name"] if a and a["name"] else "?" + m["author"]))
            if m["kind"] == "dm":                            # per Flood: er hat keinen Weg zu uns, unserer zu ihm ist wohl alt
                (_FLOODED.discard if m.get("hops") is None else _FLOODED.add)(m["sender"][:12])
            if store_msg(m):
                # nach dem (Wieder-)Verbinden holt der Node aufgelaufene Nachrichten nach – die sind alt: kein Antwortbot,
                # keine Meldung (1.8.166; sonst beantwortete der Bot nach einem Neustart alte Befehle auf einen Schlag)
                now = time.time()
                m["backlog"] = now - _CONNECTED_AT[0] < 120 and (not m.get("sender_ts") or now - m["sender_ts"] > 120)
                _emit("msg", dict(m, sender=_dm_name(m["sender"]) if m["kind"] == "dm" else m["sender"],
                                  sender_key=m["sender"] if m["kind"] == "dm" else None,      # Antwortbot (1.8.100)
                                  rx=rx_meta(m["kind"]) if m["kind"] in ("dm", "chan") else None))  # Signal und Weg (1.8.103)
                if m["private"]:                             # privat: weder Kanal noch Absender ins Protokoll
                    self.log("DEBUG", "mesh", "mesh_msg", kind="chan", channel="privat", hops=m["hops"])
                else:
                    self.log("DEBUG", "mesh", "mesh_msg", kind=m["kind"], channel=m["channel_name"] or m["channel"],
                             sender=m["sender"], hops=m["hops"])
        self.waiting = False

    def handle(self, f):
        c = f[0]
        if c == 0x83:                                        # Nachrichten warten
            self.waiting = True
        elif c in (0x85, 0x86):                              # Anmeldung an einem Room-Server: ja / nein
            pre = f[2:8].hex() if len(f) >= 8 else ""
            for k, r in ROOMS.items():
                if k.startswith(pre) and r.get("pending"):
                    r.update(pending=False, logged_in=_iso() if c == 0x85 else None, failed=c == 0x86,
                             admin=bool(c == 0x85 and len(f) > 1 and f[1] & 1), tried=time.time())
                    self.log("INFO" if c == 0x85 else "WARN", "mesh", "mesh_room_login" if c == 0x85 else "mesh_room_login_failed",
                             room=r.get("name"))
        elif c == 0x82 and len(f) >= 5:                      # Direktnachricht vom Empfänger bestätigt
            mark_delivered(f[1:5].hex(), _u32(f[5:9]) if len(f) >= 9 else None)
        elif c == 0x8A:                                      # neue Ankündigung (ganzer Kontakt)
            store_nodes([parse_contact(f)], live=True)
        elif c == 0x80:                                      # bekannter Node hat sich gemeldet
            store_seen(f[1:33].hex())
        elif c == 0x88 and len(f) >= 4:                      # jedes empfangene Paket (nur gezählt)
            t = time.time()
            pt = (f[3] & 0x3C) >> 2
            _RX.append((t, pt))
            with _LOCK:
                STATUS["last_rx"] = {"time": _iso(t), "snr": _s8(f[1]) / 4, "rssi": _s8(f[2]),
                                     "type": PAYLOAD_TYPES[pt] if pt < len(PAYLOAD_TYPES) else str(pt)}
            if pt in (2, 5):                                 # Text (direkt / Kanal): Signal und Weg merken – fürs „!ping“
                h = parse_header(f[3:])
                if h:
                    _RXTXT.append(dict(h, t=t, pt=pt, snr=_s8(f[1]) / 4, rssi=_s8(f[2])))
            if pt == 4:                                      # Ankündigung: auswerten (Name, Art, Position, Weg)
                adv = parse_advert(f[3:])
                if adv:
                    a = dict(adv, snr=_s8(f[1]) / 4, rssi=_s8(f[2]))
                    keep_advert(a, f[3:], t)                 # für die Benachrichtigung (1.8.300)
                    if store_advert(a):                      # neu (nicht dieselbe über einen zweiten Weg)
                        _emit("advert", a)                   # z. B. an die Webseite (1.8.115)

    def loop(self, stop):
        t_sync, t_contacts, t_stats, t_clock = 0, time.time(), time.time(), time.time()
        while not stop():
            try:
                name, kw, box, done = _CMDS.get_nowait()
                try:
                    box.update(self.run_command(name, kw))
                except (OSError, EOFError):
                    box.update(ok=False, error="Verbindung weg")
                    raise
                finally:
                    done.set()
            except queue.Empty:
                pass
            if self.waiting or time.time() - t_sync > 60:
                self.sync()
                t_sync = time.time()
            if time.time() - t_stats > 60:
                self.stats()
                t_stats = time.time()
            self.room_logins()                               # eigener Room-Server: anmelden (gedrosselt)
            if time.time() - t_clock > 86400:
                self.clock()
                t_clock = time.time()
            if time.time() - t_contacts > 600:
                self.contacts()
                t_contacts = time.time()
            f = self.l.frame(1.0, wake=_wake_fds()[0])      # 1.8.256: ein Auftrag weckt sofort
            if f is not None:
                self.handle(f)


# ---------- Speichern ----------

_BOARD = {}                                          # letzter Beitrag am schwarzen Brett (für /api/status, 1.8.54)


def _gone_hash(kind, channel, sender_ts, text):
    return hashlib.sha256(f"{kind}|{channel}|{sender_ts}|{text}".encode("utf-8")).hexdigest()[:32]


def store_msg(m, outgoing=False, ack=None):
    db = _db()
    try:
        ensure_tables(db)
        if m["kind"] == "room" and db.execute("SELECT 1 FROM mesh_gone WHERE h = ?",
                                              (_gone_hash("room", m["channel"], m["sender_ts"], m["text"]),)).fetchone():
            return False                                     # gelöscht – auch wenn der Server ihn noch einmal schickt
        cur = db.execute("""INSERT OR IGNORE INTO mesh_msg (time, sender_ts, kind, channel, channel_name, sender, text, snr, hops, outgoing, ack, private)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (_iso(), m["sender_ts"], m["kind"], m["channel"], m.get("channel_name", ""), m["sender"],
                          m["text"], m["snr"], m["hops"], 1 if outgoing else 0, ack, 1 if m.get("private") else 0))
        db.commit()
        if cur.rowcount > 0 and m["kind"] == "room":
            _BOARD.update(id=cur.lastrowid, board=m.get("channel_name", ""), sender=m["sender"], text=m["text"][:200])
        return cur.rowcount > 0
    finally:
        db.close()


def delete_board(ids=None, board=None):
    """Beiträge am schwarzen Brett aus der Liste des Pi löschen (1.8.130): die gewählten (ids) oder alle eines Bretts
    (board = Name des Room-Servers). Auf dem Room-Server und bei den Mitgliedern bleiben sie – das kann MeshCore
    nicht löschen. Rückgabe: Zahl der gelöschten Beiträge."""
    db = _db()
    try:
        ensure_tables(db)
        if ids:
            ids = [int(i) for i in ids][:5000]
            rows = db.execute(f"SELECT id, channel, sender_ts, text FROM mesh_msg WHERE kind = 'room' AND id IN "
                              f"({','.join('?' * len(ids))})", ids).fetchall()
        elif board is not None:
            rows = db.execute("SELECT id, channel, sender_ts, text FROM mesh_msg WHERE kind = 'room' AND channel_name = ?",
                              (str(board),)).fetchall()
        else:
            return 0
        now = _iso()
        db.executemany("INSERT OR IGNORE INTO mesh_gone (h, time) VALUES (?, ?)",
                       [(_gone_hash("room", c, ts, t), now) for _, c, ts, t in rows])
        db.executemany("DELETE FROM mesh_msg WHERE id = ?", [(r[0],) for r in rows])
        db.commit()
        if rows and _BOARD.get("id") in {r[0] for r in rows}:
            _BOARD.clear()
        return len(rows)
    finally:
        db.close()


def mark_private(names):
    """Nachrichten privater Kanäle als privat kennzeichnen – auch ältere, die vor dem Erkennen gespeichert wurden."""
    if not names:
        return
    db = _db()
    try:
        ensure_tables(db)
        db.execute(f"UPDATE mesh_msg SET private = 1 WHERE kind = 'chan' AND private = 0 AND channel_name IN "
                   f"({','.join('?' * len(names))})", list(names))
        db.commit()
    except sqlite3.Error:
        pass
    finally:
        db.close()


# Gemerkte Wege, die nicht mehr stimmen (1.8.301): Ein Node, der umgezogen ist, bekam die Antwort weiter über den Weg von
# früher. Vergessen wird der Weg, wenn seine letzte Direktnachricht per Flood kam oder unsere letzte nicht bestätigt wurde.
_FLOODED = set()
_SENT_DM = {}                                    # Empfänger → [Bestätigungscode, Zeit, bestätigt]
ACK_WAIT_S = 20


def path_stale(to):
    x = _SENT_DM.get(to)
    return to in _FLOODED or bool(x and not x[2] and time.time() - x[1] > ACK_WAIT_S)


def mark_delivered(ack, rtt_ms=None):
    for x in _SENT_DM.values():
        if x[0] == ack:
            x[2] = True
    db = _db()
    try:
        ensure_tables(db)
        db.execute("UPDATE mesh_msg SET delivered = ? WHERE ack = ? AND outgoing = 1 AND delivered IS NULL", (_iso(), ack))
        db.commit()
    finally:
        db.close()


def _unreadable(t):
    """Zeichensalat (Nachricht mit fremdem Schlüssel oder Binärdaten): mehrere Ersatz-/Steuerzeichen."""
    bad = sum(1 for c in t or "" if c == "\ufffd" or (not printable(c) and c not in "\n\t"))
    return bad >= 2 and bad >= 0.15 * len(t)


def board_latest():
    """Neuester Beitrag am schwarzen Brett: {id, board, sender, text} oder {} – das Dashboard fragt das alle 2 s mit
    dem Scan-Zustand ab und hebt neue Beiträge hervor, auch wenn die Karte zugeklappt ist. Die Datenbank wird nur
    einmal gelesen (nach dem Start), danach merkt sich store_msg den letzten Beitrag."""
    if "id" not in _BOARD:
        try:
            db = _db()
            try:
                ensure_tables(db)
                r = db.execute("SELECT id, channel_name, sender, text FROM mesh_msg WHERE kind='room' ORDER BY id DESC LIMIT 1").fetchone()
            finally:
                db.close()
            _BOARD.setdefault("id", r[0] if r else 0)
            if r:
                _BOARD.setdefault("board", r[1]); _BOARD.setdefault("sender", r[2]); _BOARD.setdefault("text", (r[3] or "")[:200])
        except Exception:
            return {}
    return dict(_BOARD) if _BOARD.get("id") else {}


def store_nodes(nodes, live=False):
    """Nodes eintragen – geschrieben wird nur, was neu ist oder sich geändert hat (SD-Karte schonen). live: der Node meldet
    sich gerade (0x8A). Dann gilt auch ein Advert als neu, dessen Zeit store_advert schon eingetragen hat – nach einem
    Ortswechsel blieb die Meldung sonst aus (1.8.300)."""
    if not nodes:
        return
    db = _db()
    try:
        ensure_tables(db)
        now, changed, heard = _iso(), False, []
        for n in nodes:
            r = db.execute("SELECT name, type, lat, lon, last_advert FROM mesh_node WHERE key=?", (n["key"],)).fetchone()
            new = (n["name"], n["type"], n["lat"], n["lon"], n["last_advert"])
            again = live and _TOLD.get(n["key"][:12]) != n["last_advert"]
            if r is not None and r[4] and n["last_advert"] and r[4] > n["last_advert"]:
                new = (n["name"], n["type"], r[2], r[3], r[4])  # Advert ist neuer als die Kontaktliste: dessen Position bleibt
            if r is None:
                db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (n["key"], *new, now, now))
                changed = True
            elif tuple(r) != new:
                db.execute("UPDATE mesh_node SET name=?, type=?, lat=?, lon=?, last_advert=?, last_seen=? WHERE key=?",
                           (*new, now, n["key"]))
                changed = True
            elif not again:
                continue
            # neu oder neue Ankündigung = „hat sich gemeldet“ – nur frische (sonst meldete der erste Abgleich nach
            # dem Anstecken alle Nodes, die der Node seit Wochen kennt)
            if (r is None or r[4] != n["last_advert"] or again) and n["last_advert"] > time.time() - 900:
                heard.append(n)
                _TOLD[n["key"][:12]] = n["last_advert"]
        if changed:
            db.commit()
        STATUS["nodes_known"] = db.execute("SELECT COUNT(*) FROM mesh_node").fetchone()[0]
    finally:
        db.close()
    for n in heard:
        _emit("node", _node_out(n))


_seen = {}


def parse_header(pkt):
    """Kopf eines rohen Pakets: Wegart (flood/direct), Weg (Kürzel der Repeater, hex). None, wenn er nicht passt."""
    try:
        i = 1 + (4 if pkt[0] & 3 in (0, 3) else 0)
        pl = pkt[i]
        n, size = pl & 0x3F, (pl >> 6) + 1
        path = pkt[i + 1:i + 1 + n * size]
        if len(path) != n * size:
            return None
        return {"route": "flood" if pkt[0] & 3 in (0, 1) else "direct",
                "path": [path[k:k + size].hex() for k in range(0, len(path), size)]}
    except IndexError:
        return None


def rx_meta(kind, t=None, window=20):
    """Signal und Weg des zuletzt empfangenen Text-Pakets passender Art (dm/chan) aus den letzten window Sekunden –
    das Paket-Log kommt vor der eigentlichen Nachricht. Nur aus dem Speicher (läuft im Lesefaden). None, wenn keins da ist."""
    t = t or time.time()
    pt = 2 if kind == "dm" else 5
    x = next((r for r in reversed(_RXTXT) if r["pt"] == pt and 0 <= t - r["t"] <= window), None)
    if not x:
        return None
    return {"snr": x["snr"], "rssi": x["rssi"], "route": x["route"], "hops": len(x["path"]), "path": list(x["path"])}


def via_names(path):
    """Repeater-Kürzel → Namen (wo eindeutig) – außerhalb des Lesefadens aufrufen (Datenbank)."""
    if not path:
        return []
    db = _db()
    try:
        ensure_tables(db)
        return _via(db, " ".join(path))
    finally:
        db.close()


def parse_advert(pkt):
    """Rohes MeshCore-Paket (aus dem Paket-Log 0x88) als Ankündigung lesen. Aufbau: Kopf (Wegart Bit 0–1, Nutzlast-
    Typ Bit 2–5), bei Wegart 0/3 vier Bytes Transport-Codes, Weglänge (Bit 0–5 Anzahl, Bit 6–7 Bytes je Eintrag − 1),
    Weg, Nutzlast: Schlüssel (32), Zeit (4), Signatur (64), Flags (Art Bit 0–3, 0x10 Position, 0x20/0x40 je 2 Bytes
    Zusatz, 0x80 Name), Breite/Länge (int32 · 10⁻⁶), Name. Passt etwas nicht, None – lieber nichts als Unsinn."""
    try:
        if len(pkt) < 2 or (pkt[0] >> 2) & 0x0F != 4:
            return None
        i = 1 + (4 if pkt[0] & 3 in (0, 3) else 0)
        pl = pkt[i]
        n, size = pl & 0x3F, (pl >> 6) + 1
        path = pkt[i + 1:i + 1 + n * size]
        p = pkt[i + 1 + n * size:]
        if len(path) != n * size or len(p) < 101:
            return None
        key, ts, flags = p[:32].hex(), int.from_bytes(p[32:36], "little"), p[100]
        typ, j = flags & 0x0F, 101
        if typ not in NODE_TYPES or not any(p[:32]):
            return None
        lat = lon = None
        if flags & 0x10:
            if len(p) < j + 8:
                return None
            la, lo = int.from_bytes(p[j:j + 4], "little", signed=True) / 1e6, int.from_bytes(p[j + 4:j + 8], "little", signed=True) / 1e6
            j += 8
            if abs(la) <= 90 and abs(lo) <= 180 and (la or lo):
                lat, lon = la, lo
        j += (2 if flags & 0x20 else 0) + (2 if flags & 0x40 else 0)
        name = ""
        if flags & 0x80:
            name = p[j:].split(b"\0")[0].decode("utf-8")
            if not name or len(name) > 32 or not printable(name):
                return None
        return {"key": key, "adv_ts": ts, "type": typ, "lat": lat, "lon": lon, "name": name, "hops": n,
                "path": [path[k:k + size].hex() for k in range(0, len(path), size)], "route": "flood" if pkt[0] & 3 in (0, 1) else "direct"}
    except (IndexError, UnicodeDecodeError):
        return None


_ADV = {}                                        # Kennungsanfang → letztes Advert mit allem, was darin stand (1.8.300) – nur im Speicher
_TOLD = {}                                       # Kennungsanfang → Zeitstempel des Adverts, zu dem schon „hat sich gemeldet“ kam
# übliche Regionsnamen, falls noch keine Suche lief – die 16-Bit-Kennung trifft einen falschen Namen praktisch nie
REGION_NAMES = ("eu", "de", "at", "ch") + tuple("de-" + x for x in "bw by be bb hb hh he mv ni nw rp sl sn st sh th".split())


def keep_advert(a, pkt, t=None):
    """Advert für die Benachrichtigung merken (1.8.300) – dasselbe über einen weiteren Weg ändert nichts mehr daran."""
    k = a["key"][:12]
    if (_ADV.get(k) or {}).get("adv_ts") == a["adv_ts"]:
        return
    i = 1 + (4 if pkt[0] & 3 in (0, 3) else 0)
    n, size = pkt[i] & 0x3F, (pkt[i] >> 6) + 1
    p = bytes(pkt[i + 1 + n * size:])
    j = 101 + (8 if p[100] & 0x10 else 0)
    extra = []
    for bit in (0x20, 0x40):                                     # zwei Zusatzfelder, in der Firmware noch ohne Bedeutung
        if p[100] & bit:
            extra.append(int.from_bytes(p[j:j + 2], "little"))
            j += 2
    if len(_ADV) > 500:
        for old in sorted(_ADV, key=lambda x: _ADV[x]["t"])[:100]:
            _ADV.pop(old, None)
    _ADV[k] = dict(a, t=t or time.time(), extra=extra, code=bytes(pkt[1:3]) if pkt[0] & 3 in (0, 3) else None, payload=p)


def last_advert(key12, max_age=900):
    """Zuletzt empfangenes Advert eines Nodes samt Regionskennung und Zusatzfeldern, höchstens max_age Sekunden alt."""
    a = _ADV.get(str(key12 or "")[:12])
    return dict(a) if a and time.time() - a["t"] <= max_age else None


def region_code(name, payload, ptype=4):
    """Kennung einer Region im Paketkopf (wie TransportKey::calcTransportCode der Firmware): HMAC-SHA256 über Paketart
    und Nutzlast, Schlüssel = SHA-256(„#name“), davon je 16 Byte bzw. die ersten 2; 0000 und FFFF sind reserviert."""
    import hmac
    key = hashlib.sha256(b"#" + name.lstrip("#").encode("utf-8")).digest()[:16]
    c = int.from_bytes(hmac.new(key, bytes([ptype]) + payload, hashlib.sha256).digest()[:2], "little")
    return (1 if c == 0 else 0xFFFE if c == 0xFFFF else c).to_bytes(2, "little")


def region_of(a, names=()):
    """Region eines Adverts: "" = ohne Region, Name, wenn er unter den bekannten ist, sonst None (unbekannte Region)."""
    if not a.get("code"):
        return ""
    try:
        found = list(region_summary()["regions"])
    except Exception:
        found = []
    for n in dict.fromkeys([x for x in names if x] + found + list(REGION_NAMES)):
        if region_code(n, a["payload"]) == a["code"]:
            return n.lstrip("#")
    return None


def path_names(path, home=None):
    """Repeater eines Wegs mit Namen, unsichere mit „?“ (mehrere teilen sich das Kürzel), sonst das Kürzel."""
    db = _db()
    try:
        ensure_tables(db)
        reps = _reps(db)
    finally:
        db.close()
    return [(x["name"] + ("" if x["sure"] or not x["alt"] else "?")) if x["name"] else x["h"] for x in _resolve(" ".join(path), home, reps)]


def store_advert(a):
    """Empfangene Ankündigung eintragen – dieselbe Ankündigung über einen weiteren Weg wird nicht noch einmal
    geschrieben (SD-Karte); gezählt wird je Node, wie oft er sich gemeldet hat."""
    db = _db()
    try:
        ensure_tables(db)
        cur = db.execute("""INSERT OR IGNORE INTO mesh_advert (time, key, adv_ts, name, type, lat, lon, snr, rssi, hops, path)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (_iso(), a["key"], a["adv_ts"], a["name"], a["type"], a["lat"], a["lon"], a["snr"], a["rssi"],
                          a["hops"], " ".join(a["path"])))
        if cur.rowcount > 0 and a.get("lat") is not None and a.get("lon") is not None and a.get("adv_ts"):
            # neue Position aus dem Advert gleich in die Node-Liste (1.8.169): bisher kam sie dort nur über die
            # Kontaktliste des Companions an – ein Node, der umgezogen ist, stand auf den Karten noch am alten Ort
            db.execute("""UPDATE mesh_node SET lat=?, lon=?, last_advert=? WHERE key=? AND (last_advert IS NULL OR last_advert <= ?)
                          AND (lat IS NULL OR lat != ? OR lon != ?)""",
                       (a["lat"], a["lon"], a["adv_ts"], a["key"], a["adv_ts"], a["lat"], a["lon"]))
        if cur.rowcount > 0 and a.get("adv_ts"):             # „Letztes Advert gesendet“ sofort (1.8.304), nicht erst mit dem
            db.execute("UPDATE mesh_node SET last_advert=? WHERE key=? AND (last_advert IS NULL OR last_advert < ?)",      # nächsten Abgleich der Kontakte
                       (a["adv_ts"], a["key"], a["adv_ts"]))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def _via(db, path):
    """Weg einer Ankündigung lesbar: Repeater-Kürzel (erste Bytes des Schlüssels) → Name, wenn eindeutig."""
    out = []
    for h in (path or "").split():
        r = db.execute("SELECT name FROM mesh_node WHERE key LIKE ? AND type = 2 LIMIT 2", (h + "%",)).fetchall()
        out.append(r[0][0] if len(r) == 1 and r[0][0] else h.upper())
    return out


def adverts(limit=25, offset=0):
    """Empfangene Ankündigungen, neueste zuerst, mit Gesamtzahl."""
    db = _db()
    try:
        ensure_tables(db)
        rows = db.execute("""SELECT time, key, name, type, lat, lon, snr, rssi, hops, path FROM mesh_advert
                             ORDER BY id DESC LIMIT ? OFFSET ?""", (int(limit), int(offset))).fetchall()
        total = db.execute("SELECT COUNT(*) FROM mesh_advert").fetchone()[0]
        # ohne Position im Advert: die bekannte aus der Node-Liste (für die Entfernung, 1.8.171)
        npos = {k: (la, lo) for k, la, lo in db.execute(
            "SELECT key, lat, lon FROM mesh_node WHERE lat IS NOT NULL AND (lat != 0 OR lon != 0)")}
        out = []
        for t, k, n, ty, la, lo, sn, rs, h, p in rows:
            if la is None and k in npos:
                la, lo = npos[k]
            out.append({"time": t, "key": k[:12], "name": n or k[:8], "type": NODE_TYPES.get(ty, str(ty)), "lat": la, "lon": lo,
                        "snr": sn, "rssi": rs, "hops": h, "via": _via(db, p)})
    finally:
        db.close()
    return {"adverts": out, "total": total}


def advert_stats(keys):
    """Je Node (Schlüsselanfang, 12 Zeichen): Ankündigungen der letzten 30 Tage, bestes und letztes SNR, letzter Weg."""
    if not keys:
        return {}
    db = _db()
    try:
        ensure_tables(db)
        out = {}
        for k in keys:
            rng = (k, k + "g")                               # Schlüssel in Hex: Bereich statt LIKE, nutzt den Index
            r = db.execute("SELECT COUNT(*), MAX(snr) FROM mesh_advert WHERE key >= ? AND key < ?", rng).fetchone()
            if not r[0]:
                continue
            last = db.execute("SELECT snr, hops, path FROM mesh_advert WHERE key >= ? AND key < ? ORDER BY id DESC LIMIT 1", rng).fetchone()
            out[k] = {"count": r[0], "best_snr": r[1], "last_snr": last[0], "hops": last[1], "via": _via(db, last[2])}
        return out
    finally:
        db.close()


def store_seen(key):
    """„Hat sich gemeldet“ höchstens alle 10 min je Node schreiben. Gemeldet wird jedes neue Advert (1.8.300) – wie oft
    daraus eine Benachrichtigung wird, bestimmt allein die Ruhezeit der Regel."""
    a, k = last_advert(key[:12]), key[:12]
    fresh = bool(a) and _TOLD.get(k) != a["adv_ts"]
    write = time.time() - _seen.get(key, 0) >= 600
    if not write and not fresh:
        return
    if a:
        _TOLD[k] = a["adv_ts"]
    db = _db()
    try:
        ensure_tables(db)
        if write:
            _seen[key] = time.time()
            db.execute("UPDATE mesh_node SET last_seen=? WHERE key=?", (_iso(), key))
            db.commit()
        r = db.execute("SELECT key, name, type, lat, lon, last_advert FROM mesh_node WHERE key=?", (key,)).fetchone()
    finally:
        db.close()
    if r and (fresh or not a):
        _emit("node", _node_out(dict(zip(("key", "name", "type", "lat", "lon", "last_advert"), r))))


def _node_out(n):
    return {"key": n["key"][:12], "name": n.get("name") or "", "type": NODE_TYPES.get(n.get("type"), str(n.get("type"))),
            "lat": n.get("lat"), "lon": n.get("lon")}


def node_pos(prefix):
    """Bekannte Position eines Nodes (aus seiner Ankündigung) über den Schlüsselanfang: (Breite, Länge) oder None."""
    if not prefix:
        return None
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT lat, lon FROM mesh_node WHERE key LIKE ? AND lat IS NOT NULL AND (lat != 0 OR lon != 0) LIMIT 1",
                       (str(prefix).lower() + "%",)).fetchone() or db.execute(
            "SELECT lat, lon FROM mesh_advert WHERE key LIKE ? AND lat IS NOT NULL AND (lat != 0 OR lon != 0) ORDER BY id DESC LIMIT 1",
            (str(prefix).lower() + "%",)).fetchone()
    finally:
        db.close()
    return (r[0], r[1]) if r and (r[0] or r[1]) else None


def node_pos_by_name(name):
    """Position eines Nodes über seinen Namen (1.8.174, !ping im Kanal – dort kommt nur der Name mit).
    Rückgabe: (Breite, Länge); "nopos", wenn der Node mit dem Namen keine Position ankündigt; None, wenn der Name
    unbekannt ist oder mehrere gleichnamige Nodes zuletzt zur selben Zeit gehört wurden."""
    name = str(name or "").strip()
    if not name:
        return None
    db = _db()
    try:
        ensure_tables(db)
        # je Schlüssel der letzte Kontakt (1.8.195): heißen mehrere Nodes gleich – etwa ein neu aufgesetztes Gerät oder ein
        # zweites mit demselben Namen –, ist der zuletzt gehörte der, der gerade schreibt. Nur bei gleichem Zeitpunkt
        # bleibt es unklar (dann keine Entfernung statt einer falschen).
        rows = db.execute("""SELECT key, MAX(t) FROM (SELECT key, last_seen t FROM mesh_node WHERE name = ?
                             UNION ALL SELECT key, time t FROM mesh_advert WHERE name = ?) GROUP BY key ORDER BY 2 DESC""",
                          (name, name)).fetchall()
    finally:
        db.close()
    if not rows or (len(rows) > 1 and rows[0][1] == rows[1][1]):
        return None
    return node_pos(rows[0][0]) or "nopos"


def _node_by_prefix(prefix):
    """Node aus der Liste über die ersten Byte seines Schlüssels (6 bei Direktnachrichten, 4 bei Room-Beiträgen)."""
    if not prefix:
        return None
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT key, name, type FROM mesh_node WHERE key LIKE ? LIMIT 1", (prefix.lower() + "%",)).fetchone()
    finally:
        db.close()
    return {"key": r[0], "name": r[1], "type": r[2]} if r else None


def _dm_name(prefix):
    """Absender einer Direktnachricht: Name aus der Node-Liste statt der ersten 6 Byte des Schlüssels."""
    if not prefix:
        return prefix
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT name FROM mesh_node WHERE substr(key,1,12)=?", (prefix,)).fetchone()
    finally:
        db.close()
    return r[0] if r and r[0] else prefix


def prune():
    db = _db()
    try:
        ensure_tables(db)
        db.execute("DELETE FROM mesh_msg WHERE time < ?", (_iso(time.time() - KEEP_DAYS * 86400),))
        db.execute("DELETE FROM mesh_advert WHERE time < ?", (_iso(time.time() - ADVERT_DAYS * 86400),))
        db.commit()
    finally:
        db.close()


# ---------- Abfragen fürs Dashboard ----------

def status():
    t = time.time()
    with _LOCK:
        s = {k: (dict(v) if isinstance(v, dict) else v) for k, v in STATUS.items()}
    recent = [p for x, p in list(_RX) if t - x < 3600]
    me = s.get("self") or {}
    if me:
        me["profile"] = radio_profile(me.get("freq_mhz"), me.get("bw_khz"), me.get("sf"), me.get("cr"))
    s["packets_hour"] = len(recent)
    s["packet_types"] = {PAYLOAD_TYPES[p] if p < len(PAYLOAD_TYPES) else str(p): recent.count(p) for p in set(recent)}
    priv = set(s.get("private") or [])
    show = SHOW_PRIVATE[0]()
    s["channels"] = {str(k): v for k, v in (s.get("channels") or {}).items() if show or k not in priv}
    s["private"] = [str(k) for k in sorted(priv)] if show else []
    s["private_hidden"] = 0 if show else len(priv)          # ohne Dashboard-Passwort: nur die Zahl
    # 1.8.207: Anschlüsse nur mit kurzem Namen und Kennung – der Pfad unter /dev/serial/by-id enthält die MAC
    cands = candidates()
    unused = [p for p, _, _ in cands if p not in _ACTIVE]              # gesteckt, aber nicht in Gebrauch
    s["via"] = "hat" if is_tcp(s.get("port")) else ("usb" if s.get("port") else "")    # 1.8.240
    s["parked"] = sorted(port_name(p) for p in list(_PARKED))                         # USB-Companion ruht (Bot über den HAT)
    s["hat"] = bool(_HAT[0]())                                                        # Bot soll über den HAT laufen
    s["port"] = port_name(s.get("port"))
    s["candidates"] = [{"id": port_id(p), "name": port_name(p), "vendor": VENDOR_NAMES.get(v, "")} for p, _, v in cands]
    s["unused"] = [port_id(p) for p in unused]
    # gesteckt, aber stumm (weder Companion noch Text-Konsole) – nur der Gerätename, keine MAC (1.8.197)
    s["silent"] = sorted(port_name(p) for p in list(_FAILED) if p in unused)
    s["servers"] = [dict({k: v for k, v in sv.items() if not k.startswith("_")}, port=port_name(sv.get("port")))
                    for sv in list(SERVERS.values())]
    s["rooms"] = [dict(r, key=k[:12]) for k, r in list(ROOMS.items())]
    return s


def messages(limit=100, before=None, kind=None, not_kind=None, offset=0, channel_name=None):
    """Nachrichten, neueste zuerst; seitenweise mit offset (1.8.56), wahlweise nur ein Kanal (channel_name)."""
    db = _db()
    try:
        ensure_tables(db)
        q, a, w = "SELECT id, time, kind, channel, channel_name, sender, text, snr, hops, outgoing, delivered, private FROM mesh_msg", [], []
        if not SHOW_PRIVATE[0]():
            w.append("private = 0")
        if kind:
            w.append("kind = ?")
            a.append(kind)
        if not_kind:
            w.append("kind != ?")
            a.append(not_kind)
        if channel_name:
            w.append("kind = 'chan' AND channel_name = ?")
            a.append(channel_name)
        where = (" WHERE " + " AND ".join(w)) if w else ""
        total = db.execute("SELECT COUNT(*) FROM mesh_msg" + where, a).fetchone()[0]
        if before:
            where += (" AND " if where else " WHERE ") + "id < ?"
            a = a + [int(before)]
        rows = db.execute(q + where + " ORDER BY id DESC LIMIT ? OFFSET ?", a + [int(limit), int(offset)]).fetchall()
        names = dict(db.execute("SELECT substr(key,1,12), name FROM mesh_node"))
        # Position des Absenders für die Entfernung (1.8.171): Node-Liste, sonst sein letztes Advert mit Position;
        # Kanalnachrichten tragen nur den Namen – dann über den Namen
        pos_k, pos_n = {}, {}
        for k, nm, la, lo in db.execute("SELECT substr(key,1,12), name, lat, lon FROM mesh_node WHERE lat IS NOT NULL AND (lat != 0 OR lon != 0)"):
            pos_k[k] = (la, lo)
            if nm:
                pos_n[nm] = (la, lo)
        for r in rows:                                      # nur aus Adverts bekannt: je Absender der Seite einmal nachsehen
            snd, dm = r[5], r[2] == "dm"
            if not snd or r[9] or (dm and any(k.startswith(snd) for k in pos_k)) or (not dm and snd in pos_n):
                continue
            x = db.execute("""SELECT lat, lon FROM mesh_advert WHERE """ + ("key >= ? AND key < ?" if dm else "name = ? AND ? IS NOT NULL")
                           + " AND lat IS NOT NULL AND (lat != 0 OR lon != 0) ORDER BY id DESC LIMIT 1",
                           (snd, snd + "g") if dm else (snd, 1)).fetchone()
            if x:
                if dm:
                    pos_k[snd] = (x[0], x[1])
                else:
                    pos_n[snd] = (x[0], x[1])
    finally:
        db.close()
    out = []
    for i, t, kind, ch, chn, sender, text, snr, hops, outg, dlv, prv in rows:
        key = sender if kind == "dm" else None                 # Direktnachricht: Schlüsselanfang zum Antworten
        if kind == "dm" and sender:
            sender = names.get(sender, sender)               # Direktnachricht: Name aus der Node-Liste
        pos = None if outg else (next((v for kk, v in pos_k.items() if key and kk.startswith(key)), None) if key else pos_n.get(sender))
        out.append({"id": i, "time": t, "kind": kind, "channel": ch, "channel_name": chn, "sender": sender, "key": key,
                    "text": text, "snr": snr, "hops": hops, "outgoing": bool(outg), "delivered": dlv,
                    "unreadable": _unreadable(text), "private": bool(prv),
                    "lat": pos[0] if pos else None, "lon": pos[1] if pos else None})
    return {"messages": out, "total": total}


def nodes(limit=1000, offset=0, total=None):
    """Gehörte Nodes, zuletzt gehörte zuerst – seitenweise (limit/offset); total (Liste) bekommt die Gesamtzahl."""
    db = _db()
    try:
        ensure_tables(db)
        rows = db.execute("""SELECT key, name, type, lat, lon, last_advert, first_seen, last_seen FROM mesh_node
                             ORDER BY last_seen DESC LIMIT ? OFFSET ?""", (int(limit), int(offset))).fetchall()
        if total is not None:
            total.append(db.execute("SELECT COUNT(*) FROM mesh_node").fetchone()[0])
    finally:
        db.close()
    st = advert_stats([r[0][:12] for r in rows])          # Ankündigungen je Node (1.8.58)
    return [{"key": k[:12], "name": n, "type": NODE_TYPES.get(t, str(t)), "lat": la, "lon": lo,
             "last_advert": _iso(adv) if adv else None, "first_seen": fs, "last_seen": ls, "adverts": st.get(k[:12])}
            for k, n, t, la, lo, adv, fs, ls in rows]


def heard_recent(hours=24, rows=800):
    """Zuletzt gehörte Nodes für den Antwortbot (!mesh, 1.8.222): je Node die jüngste Ankündigung der letzten hours
    Stunden – neueste zuerst, mit Art, Sprüngen und SNR; dazu Nodes, die nur über die Kontaktliste des Companions als
    gehört gelten. Liest die Ankündigungen von hinten (Index der Zeilennummer) statt die ganze Tabelle zu gruppieren.
    own: der eigene Companion oder ein Server am USB."""
    since = _iso(time.time() - hours * 3600)
    db = _db()
    try:
        ensure_tables(db)
        rs = db.execute("SELECT key, name, type, time, hops, snr FROM mesh_advert ORDER BY id DESC LIMIT ?", (int(rows),)).fetchall()
        nodes = db.execute("SELECT key, name, type, last_seen FROM mesh_node WHERE last_seen >= ?", (since,)).fetchall()
    finally:
        db.close()
    own = {(STATUS.get("self") or {}).get("key", "")[:12]} | {(sv.get("_key") or sv.get("key") or "")[:12] for sv in SERVERS.values()}
    out, seen = [], set()

    def ts(iso):
        try:
            return datetime.fromisoformat(iso).timestamp()
        except (TypeError, ValueError):
            return 0.0
    for k, n, t, tm, h, snr in rs:
        if not tm or tm < since:                 # weiterlesen statt aufhören: nach einem Uhrsprung (NTP) stimmt die Reihenfolge nicht
            continue
        if k[:12] in seen:
            continue
        seen.add(k[:12])
        out.append({"key": k[:12], "name": n or k[:8], "type": NODE_TYPES.get(t, str(t)), "time": ts(tm), "hops": h,
                    "snr": snr, "own": k[:12] in own})
    for k, n, t, ls in nodes:
        if k[:12] not in seen:
            seen.add(k[:12])
            out.append({"key": k[:12], "name": n or k[:8], "type": NODE_TYPES.get(t, str(t)), "time": ts(ls), "hops": None,
                        "snr": None, "own": k[:12] in own})
    return sorted(out, key=lambda x: -x["time"])


def prefix_keys(prefix):
    """Alle dem Pi bekannten vollen Schlüssel mit diesem Anfang (Node-Liste und Ankündigungen) – für den Antwortbot:
    zwei Nodes mit demselben Anfang, dann keine geheimen Befehle (1.8.222)."""
    p = str(prefix or "").lower()[:12]
    if len(p) < 12 or any(c not in "0123456789abcdef" for c in p):
        return set()
    db = _db()
    try:
        ensure_tables(db)
        rng = (p, p + "g")
        a = {r[0] for r in db.execute("SELECT key FROM mesh_node WHERE key >= ? AND key < ?", rng)}
        b = {r[0] for r in db.execute("SELECT DISTINCT key FROM mesh_advert WHERE key >= ? AND key < ?", rng)}
    finally:
        db.close()
    return {k for k in a | b if len(k) == 64}


def node_search(q, limit=20):
    """Suche nach Nodes (1.8.154): Teil des Namens (Groß/klein egal) oder Anfang des Schlüssels (Hex). Zuletzt gehörte
    zuerst. Rückgabe [{key (12 Zeichen), name, type, last_seen}]."""
    q = str(q or "").strip()
    if len(q) < 2:
        return []
    db = _db()
    try:
        ensure_tables(db)
        hexq = q.lower() if all(c in "0123456789abcdef" for c in q.lower()) else None
        like = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        # 1.8.156: auch Nodes, die nur aus Adverts bekannt sind (nicht in der Kontaktliste des Nodes)
        rows = db.execute("""SELECT key, name, type, last_seen FROM (
                               SELECT key, name, type, last_seen FROM mesh_node
                               UNION ALL
                               SELECT a.key, a.name, a.type, a.time FROM mesh_advert a
                                 JOIN (SELECT key k, MAX(id) m FROM mesh_advert GROUP BY key) x ON a.id = x.m
                                 WHERE substr(a.key, 1, 12) NOT IN (SELECT substr(key, 1, 12) FROM mesh_node))
                             WHERE lower(name) LIKE ? ESCAPE '\\' OR (? IS NOT NULL AND key LIKE ?)
                             ORDER BY last_seen DESC LIMIT ?""",
                          (like, hexq, (hexq or "") + "%", int(limit))).fetchall()
    finally:
        db.close()
    return [{"key": k[:12], "name": n or k[:8], "type": NODE_TYPES.get(t, str(t)), "last_seen": ls} for k, n, t, ls in rows]


def node_detail(prefix):
    """Steckbrief eines Nodes (1.8.154): alles, was der Pi über ihn weiß – Liste der Nodes, Ankündigungen (Anzahl,
    erste/letzte, SNR/RSSI, Sprünge, häufigste Repeater, frühere Namen) und Nachrichten von ihm. None, wenn unbekannt."""
    prefix = str(prefix or "").lower()
    if len(prefix) < 8 or any(c not in "0123456789abcdef" for c in prefix):
        return None
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("""SELECT key, name, type, lat, lon, last_advert, first_seen, last_seen FROM mesh_node
                          WHERE key LIKE ? LIMIT 1""", (prefix + "%",)).fetchone()
        if not r:                                         # nur aus Adverts bekannt (1.8.156)
            r = db.execute("""SELECT a.key, a.name, a.type, a.lat, a.lon, a.adv_ts,
                                     (SELECT MIN(time) FROM mesh_advert WHERE key = a.key), a.time
                              FROM mesh_advert a WHERE a.key LIKE ? ORDER BY a.id DESC LIMIT 1""", (prefix + "%",)).fetchone()
        if not r:
            return None
        key, name, typ, lat, lon, adv, fs, ls = r
        rng = (key[:12], key[:12] + "g")
        if lat is None or not (lat or lon):               # Position aus dem letzten Advert, das eine hatte (1.8.157)
            p = db.execute("""SELECT lat, lon FROM mesh_advert WHERE key >= ? AND key < ? AND lat IS NOT NULL
                              AND (lat != 0 OR lon != 0) ORDER BY id DESC LIMIT 1""", rng).fetchone()
            lat, lon = (p[0], p[1]) if p else (None, None)
        a = db.execute("""SELECT COUNT(*), MIN(time), MAX(time), MAX(snr), AVG(snr), MAX(rssi), MIN(hops)
                          FROM mesh_advert WHERE key >= ? AND key < ?""", rng).fetchone()
        last = db.execute("""SELECT time, snr, rssi, hops, path FROM mesh_advert WHERE key >= ? AND key < ?
                             ORDER BY id DESC LIMIT 1""", rng).fetchone()
        a30 = db.execute("SELECT COUNT(*) FROM mesh_advert WHERE key >= ? AND key < ? AND time >= ?",
                         rng + (_iso(time.time() - 30 * 86400),)).fetchone()[0]
        hops = {}
        rep = {}
        for h, pth in db.execute("SELECT hops, path FROM mesh_advert WHERE key >= ? AND key < ? ORDER BY id DESC LIMIT 200", rng):
            if h is not None:
                hops[h] = hops.get(h, 0) + 1
            pp = (pth or "").split()
            if pp:                                           # letzter Repeater vor dem Pi
                rep[pp[-1]] = rep.get(pp[-1], 0) + 1
        top = sorted(rep.items(), key=lambda x: -x[1])[:3]
        via = [{"name": (_via(db, h) or [h.upper()])[0], "count": n, "h": h.upper()} for h, n in top]
        # 1.8.164: Uhr des Nodes (Zeitstempel im Advert minus Empfang, Median der letzten 10), Verlauf SNR/RSSI (bis 60
        # Adverts in 30 Tagen) und Adverts je Tag (14 Tage, UTC)
        from datetime import datetime as _dt
        offs = []
        for t, ts in db.execute("""SELECT time, adv_ts FROM mesh_advert WHERE key >= ? AND key < ? AND adv_ts > 0
                                   ORDER BY id DESC LIMIT 10""", rng):
            try:
                offs.append(int(ts) - _dt.fromisoformat(t).timestamp())
            except (TypeError, ValueError):
                pass
        offs.sort()
        clock = {"offset_s": int(offs[len(offs) // 2]), "n": len(offs)} if offs else None
        hist = [[t, sn, rs] for t, sn, rs in reversed(db.execute(
            """SELECT time, snr, rssi FROM mesh_advert WHERE key >= ? AND key < ? AND time >= ? ORDER BY id DESC LIMIT 60""",
            rng + (_iso(time.time() - 30 * 86400),)).fetchall())]
        per_day = dict(db.execute("""SELECT substr(time, 1, 10), COUNT(*) FROM mesh_advert WHERE key >= ? AND key < ?
                                     AND time >= ? GROUP BY substr(time, 1, 10)""",
                                  rng + (_iso(time.time() - 14 * 86400)[:10],)).fetchall())
        days = [time.strftime("%Y-%m-%d", time.gmtime(time.time() - i * 86400)) for i in range(13, -1, -1)]
        names = [x[0] for x in db.execute("""SELECT name FROM mesh_advert WHERE key >= ? AND key < ? AND name IS NOT NULL
                                              AND name != '' GROUP BY name ORDER BY MAX(id) DESC LIMIT 6""", rng)]
        who = [x for x in {name, key[:12]} if x]
        q = ",".join("?" * len(who))
        mt = db.execute(f"SELECT COUNT(*), MAX(time) FROM mesh_msg WHERE outgoing = 0 AND sender IN ({q})", who).fetchone()
        msgs = [{"time": t, "kind": k, "channel_name": ch, "text": tx, "snr": sn, "hops": hp, "private": bool(pv)}
                for t, k, ch, tx, sn, hp, pv in db.execute(
                    f"""SELECT time, kind, channel_name, text, snr, hops, private FROM mesh_msg WHERE outgoing = 0
                        AND sender IN ({q}) ORDER BY id DESC LIMIT 5""", who)]
    finally:
        db.close()
    return {"key": key[:12], "key_full": key, "name": name or key[:8], "type": NODE_TYPES.get(typ, str(typ)),
            "lat": lat, "lon": lon, "last_advert": _iso(adv) if adv else None, "first_seen": fs, "last_seen": ls,
            "adverts": {"count": a[0], "count_30d": a30, "first": a[1], "last": a[2], "best_snr": a[3],
                        "avg_snr": round(a[4], 1) if a[4] is not None else None, "best_rssi": a[5], "min_hops": a[6],
                        "last_snr": last[1] if last else None, "last_rssi": last[2] if last else None,
                        "last_hops": last[3] if last else None,
                        "usual_hops": max(hops, key=hops.get) if hops else None, "via": via},
            "names": names, "messages": {"count": mt[0], "last": mt[1], "recent": msgs},
            "telemetry": last_telemetry(key[:12]), "telem_login": telem_login(key[:12]),
            "clock": clock, "history": hist, "per_day": [[d, per_day.get(d, 0)] for d in days],
            "status": last_query(key[:12], "status"), "neighbours": last_query(key[:12], "neighbours"),
            "trace": last_query(key[:12], "trace"), "owner": last_query(key[:12], "owner")}


def _reps(db):
    """Repeater und Room-Server (auch nur aus Adverts bekannte): (Schlüssel, Name, Breite, Länge)."""
    return db.execute("""SELECT key, name, lat, lon FROM mesh_node WHERE type IN (2, 3)
                         UNION ALL
                         SELECT a.key, a.name, a.lat, a.lon FROM mesh_advert a
                           JOIN (SELECT key k, MAX(id) m FROM mesh_advert WHERE type IN (2, 3) GROUP BY key) x ON a.id = x.m
                           WHERE substr(a.key, 1, 12) NOT IN (SELECT substr(key, 1, 12) FROM mesh_node)""").fetchall()


def _dist(a, b):
    import math
    rad = math.pi / 180
    c = (math.sin(a[0] * rad) * math.sin(b[0] * rad)
         + math.cos(a[0] * rad) * math.cos(b[0] * rad) * math.cos((b[1] - a[1]) * rad))
    return 6371 * math.acos(max(-1.0, min(1.0, c)))


def hop_name(h, home):
    """Name des Repeaters, dessen Schlüssel mit h beginnt und der dem Pi am nächsten liegt (der letzte Sprung vor
    dem Pi, 1.8.160). (Name, sicher) – sicher nur bei genau einem Kandidaten; (None, False) ohne Kandidaten."""
    h = str(h or "").lower()
    if not h or any(c not in "0123456789abcdef" for c in h):
        return None, False
    db = _db()
    try:
        ensure_tables(db)
        cands = [x for x in _reps(db) if x[0].startswith(h)]
    finally:
        db.close()
    if not cands:
        return None, False
    pos = [x for x in cands if x[2] is not None and x[3] is not None and (x[2] or x[3])]
    pick = (min(pos, key=lambda x: _dist(tuple(home[:2]), (x[2], x[3]))) if home else pos[0]) if pos else cands[0]
    return pick[1] or pick[0][:8], len(cands) == 1


def node_routes(prefix, home, n=1):
    """Funkwege der letzten n Adverts eines Nodes für die Karte (1.8.155). Im Weg steht je Repeater nur der Anfang
    seines Schlüssels (meist 1 Byte) – bei vielen Nodes teilen sich mehrere Repeater denselben. Aufgelöst wird vom Pi
    aus rückwärts (der letzte Eintrag ist der Repeater am Pi): unter den Kandidaten mit Position der nächste zum
    vorigen Punkt. "sure" nur, wenn es genau einen Kandidaten gibt; ohne Position bleibt der Sprung ohne Punkt.
    home = (Breite, Länge) des Pi als Startpunkt der Auflösung (wird nicht zurückgegeben)."""
    import math
    prefix = str(prefix or "").lower()
    if len(prefix) < 8 or any(c not in "0123456789abcdef" for c in prefix):
        return []
    db = _db()
    try:
        ensure_tables(db)
        k = prefix[:12]
        rows = db.execute("""SELECT time, path, snr, hops FROM mesh_advert WHERE key >= ? AND key < ?
                             AND path IS NOT NULL AND path != '' ORDER BY id DESC LIMIT ?""",
                          (k, k + "g", max(1, min(int(n), 10)))).fetchall()
        reps = _reps(db)
    finally:
        db.close()
    return [{"time": t, "snr": snr, "hops": hops, "path": _resolve(path, home, reps)} for t, path, snr, hops in rows]


def _resolve(path, home, reps):
    """Weg (Kürzel der Repeater) vom Pi aus rückwärts auflösen – siehe node_routes."""
    hs = [h.lower() for h in str(path or "").split() if h]
    prev, res = (tuple(home[:2]) if home else None), []
    for h in reversed(hs):
        cands = [x for x in reps if x[0].startswith(h)]
        pos = [x for x in cands if x[2] is not None and x[3] is not None and (x[2] or x[3])]
        pick = (min(pos, key=lambda x: _dist(prev, (x[2], x[3]))) if prev else pos[0]) if pos else None
        if pick:
            prev = (pick[2], pick[3])
        named = pick or (cands[0] if len(cands) == 1 else None)
        res.append({"h": h.upper(), "name": named[1] if named else None,
                    "lat": pick[2] if pick else None, "lon": pick[3] if pick else None,
                    "sure": len(cands) == 1 and pick is not None,
                    "alt": [x[1] or x[0][:8] for x in cands if x is not named][:4]})
    res.reverse()
    return res


def node_paths(prefix, home, days=30):
    """Alle verschiedenen Wege der Adverts eines Nodes in den letzten Tagen (1.8.164): je Weg Anzahl, zuletzt,
    aufgelöste Sprünge (wie node_routes), häufigster zuerst; direkt gehörte als leerer Weg."""
    prefix = str(prefix or "").lower()
    if len(prefix) < 8 or any(c not in "0123456789abcdef" for c in prefix):
        return []
    db = _db()
    try:
        ensure_tables(db)
        k = prefix[:12]
        rows = db.execute("""SELECT COALESCE(path, ''), COUNT(*), MAX(time) FROM mesh_advert WHERE key >= ? AND key < ?
                             AND time >= ? GROUP BY COALESCE(path, '') ORDER BY COUNT(*) DESC, MAX(time) DESC LIMIT 12""",
                          (k, k + "g", _iso(time.time() - days * 86400))).fetchall()
        reps = _reps(db)
    finally:
        db.close()
    return [{"count": n, "last": t, "path": [{"h": x["h"], "name": x["name"], "sure": x["sure"]} for x in _resolve(p, home, reps)]}
            for p, n, t in rows]


LPP = {   # Cayenne LPP (Big-Endian): Typ -> (Name, Bytes, Teiler, mit Vorzeichen, Einheit)
    0: ("digital_in", 1, 1, False, ""), 1: ("digital_out", 1, 1, False, ""), 2: ("analog_in", 2, 100, True, ""),
    3: ("analog_out", 2, 100, True, ""), 101: ("illuminance", 2, 1, False, "lux"), 102: ("presence", 1, 1, False, ""),
    103: ("temperature", 2, 10, True, "°C"), 104: ("humidity", 1, 2, False, "%"), 115: ("pressure", 2, 10, False, "hPa"),
    116: ("voltage", 2, 100, False, "V"), 117: ("current", 2, 1000, False, "A"), 118: ("frequency", 4, 1, False, "Hz"),
    120: ("percentage", 1, 1, False, "%"), 121: ("altitude", 2, 1, True, "m"), 125: ("concentration", 2, 1, False, "ppm"),
    128: ("power", 2, 1, False, "W"), 130: ("distance", 4, 1000, False, "m"), 131: ("energy", 4, 1000, False, "kWh"),
    132: ("direction", 2, 1, False, "°"), 133: ("time", 4, 1, False, ""), 142: ("switch", 1, 1, False, ""),
}


def parse_lpp(b):
    """Cayenne-LPP-Daten einer Telemetrie-Antwort -> [{ch, type, value, unit}] (1.8.157). GPS (136) wird nur als
    „Position vorhanden“ geführt – Koordinaten zeigt das Dashboard nicht. Unbekannter Typ: Rest nicht lesbar, Ende."""
    out, i = [], 0
    while i + 2 <= len(b):
        ch, t = b[i], b[i + 1]
        i += 2
        if t == 136:                                       # GPS: 3+3+3 Byte
            if i + 9 > len(b):
                break
            la = int.from_bytes(b[i:i + 3], "big", signed=True) / 10000
            lo = int.from_bytes(b[i + 3:i + 6], "big", signed=True) / 10000
            out.append({"ch": ch, "type": "gps", "value": bool(la or lo), "unit": "", "lat": la, "lon": lo})
            i += 9
            continue
        if t in (113, 134):                                # Beschleunigung/Drehrate: 3×2 Byte, überspringen
            i += 6
            continue
        d = LPP.get(t)
        if not d or i + d[1] > len(b):
            break
        v = int.from_bytes(b[i:i + d[1]], "big", signed=d[3]) / d[2]
        i += d[1]
        out.append({"ch": ch, "type": d[0], "value": round(v, 3), "unit": d[4]})
    return out


def store_telemetry(key12, vals):
    import json
    db = _db()
    try:
        ensure_tables(db)
        db.execute("INSERT INTO mesh_telem (time, key, data) VALUES (?,?,?)", (_iso(), key12, json.dumps(vals)))
        db.execute("DELETE FROM mesh_telem WHERE key = ? AND id NOT IN (SELECT id FROM mesh_telem WHERE key = ? ORDER BY id DESC LIMIT 20)",
                   (key12, key12))
        db.commit()
    finally:
        db.close()


def parse_status(d):
    """Status eines Repeaters (Little Endian): Akku mV, Warteschlange, Grundrauschen, letztes RSSI, Pakete empfangen/
    gesendet, Sendezeit s, Laufzeit s, gesendet Flood/direkt, empfangen Flood/direkt, volle Warteschlange, letztes SNR
    (·4), doppelte direkt/Flood, Empfangszeit s (neuere Firmware). Felder, die fehlen, bleiben weg."""
    import struct
    if len(d) < 48:
        return None
    v = struct.unpack_from("<HHhhIIIIIIIIHhHH", d, 0)
    keys = ("battery_mv", "tx_queue", "noise_floor", "last_rssi", "recv", "sent", "airtime_s", "uptime_s",
            "sent_flood", "sent_direct", "recv_flood", "recv_direct", "queue_full", "last_snr", "dup_direct", "dup_flood")
    st = dict(zip(keys, v))
    st["last_snr"] = round(st["last_snr"] / 4, 2)
    if len(d) >= 52:
        st["rx_airtime_s"] = struct.unpack_from("<I", d, 48)[0]
    return st


def parse_neighbours(d, plen=6):
    """Antwort auf die Nachbarn-Abfrage: Gesamtzahl (u16), Anzahl hier (u16), je Eintrag Schlüssel-Anfang (plen
    Bytes), vor wie vielen Sekunden gehört (u32), SNR (int8 ·4). Namen aus der Node-Liste dazu."""
    if len(d) < 4:
        return None
    total, cnt = int.from_bytes(d[0:2], "little"), int.from_bytes(d[2:4], "little")
    rec = plen + 5
    if cnt > 64 or len(d) < 4 + cnt * rec:
        return None
    items = []
    for i in range(cnt):
        e = d[4 + i * rec:4 + (i + 1) * rec]
        pre = e[:plen].hex()
        snr = int.from_bytes(e[plen + 4:plen + 5], "little", signed=True) / 4
        nr = node_row(pre)
        items.append({"key": pre, "name": nr["name"] if nr else None, "ago_s": int.from_bytes(e[plen:plen + 4], "little"), "snr": snr})
    return {"total": total, "items": items}


def reach(days=7):
    """Reichweite des eigenen Companions (1.8.193): Nodes, deren Adverts direkt ankamen (0 Sprünge, kein Repeater
    dazwischen) – je Node Zahl, bestes und mittleres SNR, bester RSSI, zuletzt, Position (Advert, sonst Node-Liste).
    Dazu, wie viele Nodes im selben Zeitraum überhaupt gehört wurden."""
    since = _iso(time.time() - max(1, min(int(days), 30)) * 86400)
    db = _db()
    try:
        ensure_tables(db)
        rows = db.execute("""SELECT key, MAX(name), MAX(type), COUNT(*), MAX(snr), AVG(snr), MAX(rssi), MAX(time)
                             FROM mesh_advert WHERE hops = 0 AND time >= ? GROUP BY key""", (since,)).fetchall()
        heard = db.execute("SELECT COUNT(DISTINCT key) FROM mesh_advert WHERE time >= ?", (since,)).fetchone()[0]
        pos = {k: (la, lo) for k, la, lo in db.execute(
            "SELECT key, lat, lon FROM mesh_node WHERE lat IS NOT NULL AND (lat != 0 OR lon != 0)")}
        for k, la, lo in db.execute("""SELECT a.key, a.lat, a.lon FROM mesh_advert a JOIN (SELECT key, MAX(id) m FROM mesh_advert
                                       WHERE lat IS NOT NULL AND (lat != 0 OR lon != 0) AND hops = 0 AND time >= ? GROUP BY key) x
                                       ON a.id = x.m""", (since,)):
            pos[k] = (la, lo)
    finally:
        db.close()
    own = {(STATUS.get("self") or {}).get("key", "")[:12]} | {(sv.get("_key") or "")[:12] for sv in SERVERS.values()}
    out = []
    for k, nm, ty, n, best, avg, rssi, last in rows:
        p = pos.get(k)
        out.append({"key": k[:12], "name": nm or k[:8], "type": NODE_TYPES.get(ty, str(ty)), "count": n,
                    "snr_best": best, "snr_avg": round(avg, 1) if avg is not None else None, "rssi_best": rssi, "last": last,
                    "lat": p[0] if p else None, "lon": p[1] if p else None, "own": k[:12] in own})
    return {"days": days, "nodes": out, "heard": heard}


REGION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,28}")


def region_candidates(max_n=15, max_hops=3, hours=72):
    """Repeater für die Suche nach Regionen (1.8.186): in den letzten 72 h gehört, Weg bekannt, höchstens 3 Sprünge
    – die nächsten zuerst, je Weglänge die zuletzt gehörten. [(Schlüssel 12, Name, Sprünge)]"""
    since = _iso(time.time() - hours * 3600)
    db = _db()
    try:
        ensure_tables(db)
        rows = db.execute("""SELECT substr(a.key,1,12), a.name, a.path, MAX(a.time) FROM mesh_advert a
                             WHERE a.type = 2 AND a.time >= ? GROUP BY a.key""", (since,)).fetchall()
    finally:
        db.close()
    out = []
    for k, nm, path, t in rows:
        hops = [h for h in (path or "").split() if h]
        if len(hops) <= max_hops:
            out.append((k, nm or k[:8], len(hops), t))
    out.sort(key=lambda x: x[3] or "", reverse=True)       # zuletzt gehörte zuerst …
    out.sort(key=lambda x: x[2])                             # … innerhalb derselben Weglänge
    return [(k, nm, h) for k, nm, h, _ in out[:max_n]]


def store_regions(key12, res, name=None, days=14):
    """Antwort auf die Frage nach den Regionen merken. Schweigt der Repeater diesmal, bleibt seine letzte Antwort (höchstens
    days Tage) mit ihrer Zeit stehen, dazu „missed“ = seit wann er nicht antwortet (1.8.301) – vorher löschte jede
    vergebliche Suche, was schon bekannt war."""
    import json
    if not res.get("answered"):
        old = last_query(key12, "regions")
        if old and old.get("answered") and old["time"] >= _iso(time.time() - days * 86400):
            keep = {k: old.get(k) for k in ("answered", "regions", "unscoped", "name")}
            db = _db()
            try:
                db.execute("UPDATE mesh_query SET data=? WHERE key=? AND kind='regions'", (json.dumps(dict(keep, missed=_iso())), key12))
                db.commit()
            finally:
                db.close()
            return
    store_query(key12, "regions", {"answered": res.get("answered"), "regions": res.get("regions") or [], "unscoped": res.get("unscoped"), "name": name})


def region_summary(days=14):
    """Gefundene Regionen aus den Abfragen der letzten Tage: {Name: [Repeater …]}, dazu wer geantwortet hat."""
    import json
    since = _iso(time.time() - days * 86400)
    db = _db()
    try:
        ensure_tables(db)
        rows = db.execute("SELECT key, time, data FROM mesh_query WHERE kind = 'regions' AND time >= ?", (since,)).fetchall()
    finally:
        db.close()
    regions, asked = {}, []
    for k, t, d in rows:
        try:
            d = json.loads(d)
        except ValueError:
            continue
        asked.append({"key": k, "name": d.get("name") or k[:8], "time": t, "answered": bool(d.get("answered")),
                      "regions": d.get("regions") or [], "unscoped": d.get("unscoped"), "missed": d.get("missed")})
        for r in d.get("regions") or []:
            regions.setdefault(r, []).append(d.get("name") or k[:8])
    return {"regions": dict(sorted(regions.items(), key=lambda x: (-len(x[1]), x[0].lower()))), "asked": asked}


def last_path(key12):
    """Weg des letzten Adverts eines Nodes (Liste der Kürzel, vom Node zum Pi; [] = direkt gehört) oder None."""
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT path FROM mesh_advert WHERE key >= ? AND key < ? ORDER BY id DESC LIMIT 1",
                       (key12, key12 + "g")).fetchone()
    finally:
        db.close()
    return None if r is None else [h.lower() for h in (r[0] or "").split() if h]


def parse_trace(f):
    """Antwort 0x89: reserviert, Weglänge in Bytes, Flags (Kennungsgröße 1 << n), Kennung (4), Prüfcode (4),
    Kennungen, je Sprung ein SNR (int8 ·4), zuletzt das SNR hier am Pi. Namen aus der Node-Liste."""
    plen, bits = f[2], f[3] & 3
    size = 1 << bits
    hs = f[12:12 + plen]
    nh = plen // size
    snrs = f[12 + plen:12 + plen + nh]
    fin = f[12 + plen + nh:12 + plen + nh + 1]
    path = []
    for i in range(nh):
        h = hs[i * size:(i + 1) * size].hex()
        path.append({"h": h.upper(), "name": _hop_guess(h),
                     "snr": int.from_bytes(snrs[i:i + 1], "little", signed=True) / 4 if i < len(snrs) else None})
    return {"path": path, "final_snr": int.from_bytes(fin, "little", signed=True) / 4 if fin else None}


def parse_discovery(f):
    """Antwort 0x8D der Wegsuche (1.8.173): reserviert, Kennungsanfang (6), Weg hin, Weg zurück – je ein Längenbyte
    (Bit 0–5 Anzahl, Bit 6–7 Kennungsgröße − 1) und die Kennungen. Namen aus der Node-Liste."""
    i, ways = 8, []
    for _ in (0, 1):
        if i >= len(f):
            ways.append([])
            continue
        cnt, size = f[i] & 0x3F, (f[i] >> 6) + 1
        hs = f[i + 1:i + 1 + cnt * size]
        ways.append([{"h": hs[k:k + size].hex().upper(), "name": _hop_guess(hs[k:k + size].hex())} for k in range(0, len(hs) - size + 1, size)])
        i += 1 + cnt * size
    return {"out": ways[0], "back": ways[1]}


def _hop_guess(h):
    """Name zu einer kurzen Kennung, nur wenn sie eindeutig ist."""
    db = _db()
    try:
        ensure_tables(db)
        c = [x for x in _reps(db) if x[0].startswith(h)]
    finally:
        db.close()
    return (c[0][1] or None) if len(c) == 1 else None


QUERY_ALL = ("status", "neighbours", "telemetry", "owner")      # „Alles abfragen“ (1.8.172)


def parse_owner(d):
    """Antwort auf die Eigentümer-Abfrage (1.8.172): „Firmware\nName\nEigentümer-Text“ (der Text darf selbst Zeilen haben)."""
    t = bytes(d).split(b"\0", 1)[0].decode("utf-8", "replace")
    p = t.split("\n", 2)
    return {"firmware": p[0].strip() if p else "", "name": p[1].strip() if len(p) > 1 else "",
            "owner": p[2].strip()[:400] if len(p) > 2 else ""}


def login_role(f):
    """Rolle aus PUSH_CODE_LOGIN_SUCCESS (1.8.172): Byte 1 Bit 0 = Admin; ab Companion v7 Byte 12 = Rechte (Bit 0–1 Rolle)."""
    if len(f) >= 13:
        return LOGIN_ROLES.get(f[12] & 3, "guest") if not f[1] & 1 else "admin"
    return "admin" if len(f) > 1 and f[1] & 1 else "guest"


def store_query(key12, kind, data):
    """Letztes Ergebnis einer Abfrage (Status, Nachbarn) je Node merken (1.8.165)."""
    import json
    db = _db()
    try:
        ensure_tables(db)
        db.execute("INSERT OR REPLACE INTO mesh_query (key, kind, time, data) VALUES (?,?,?,?)", (key12, kind, _iso(), json.dumps(data)))
        db.commit()
    finally:
        db.close()


def last_query(key12, kind):
    import json
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT time, data FROM mesh_query WHERE key = ? AND kind = ?", (key12, kind)).fetchone()
    finally:
        db.close()
    return dict(json.loads(r[1]), time=r[0]) if r else None


def set_telem_login(key12, on):
    """Merken, dass ein Node für Telemetrie ein Kennwort will (1.8.163) – dann steht das Kennwortfeld im Steckbrief
    gleich da. Gemerkt wird nur das „ja/nein“, nie das Kennwort. Geschrieben nur bei einer Änderung."""
    key12 = str(key12 or "").lower()[:12]
    if len(key12) != 12:
        return
    db = _db()
    try:
        ensure_tables(db)
        have = db.execute("SELECT 1 FROM mesh_telem_login WHERE key = ?", (key12,)).fetchone() is not None
        if on and not have:
            db.execute("INSERT INTO mesh_telem_login (key, time) VALUES (?,?)", (key12, _iso()))
            db.commit()
        elif not on and have:
            db.execute("DELETE FROM mesh_telem_login WHERE key = ?", (key12,))
            db.commit()
    finally:
        db.close()


def telem_login(key12):
    db = _db()
    try:
        ensure_tables(db)
        return db.execute("SELECT 1 FROM mesh_telem_login WHERE key = ?", (str(key12 or "").lower()[:12],)).fetchone() is not None
    finally:
        db.close()


def last_telemetry(key12):
    """Letzte gespeicherte Telemetrie eines Nodes: {"time", "values"} oder None."""
    import json
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT time, data FROM mesh_telem WHERE key = ? ORDER BY id DESC LIMIT 1", (key12,)).fetchone()
    finally:
        db.close()
    return {"time": r[0], "values": json.loads(r[1])} if r else None


def contact_frame(n):
    """Rahmen für CMD_ADD_UPDATE_CONTACT (9) aus einem Eintrag der Node-Liste (1.8.154): Schlüssel (32 Byte), Typ,
    Merker 0, Weg unbekannt (0xFF = Flood, der Node lernt ihn selbst), Name, letzte Ankündigung, Position."""
    k = bytes.fromhex(n["key"])
    if len(k) != 32:
        raise ValueError("Schlüssel unvollständig")
    name = str(n.get("name") or "").encode("utf-8")[:31]
    la, lo = n.get("lat") or 0.0, n.get("lon") or 0.0
    return (b"\x09" + k + bytes([int(n.get("type") or 1), 0, 0xFF]) + bytes(64) + name + bytes(32 - len(name))
            + int(n.get("last_advert") or 0).to_bytes(4, "little")
            + int(round(la * 1e6)).to_bytes(4, "little", signed=True) + int(round(lo * 1e6)).to_bytes(4, "little", signed=True))


def node_row(prefix):
    """Vollständiger Eintrag aus der Node-Liste (Schlüssel 64 Hex) – für contact_frame."""
    db = _db()
    try:
        ensure_tables(db)
        r = db.execute("SELECT key, name, type, lat, lon, last_advert FROM mesh_node WHERE key LIKE ? LIMIT 1",
                       (str(prefix).lower() + "%",)).fetchone() or db.execute(
            "SELECT key, name, type, lat, lon, adv_ts FROM mesh_advert WHERE key LIKE ? ORDER BY id DESC LIMIT 1",
            (str(prefix).lower() + "%",)).fetchone()
    finally:
        db.close()
    if not r:
        return None
    d = dict(zip(("key", "name", "type", "lat", "lon", "last_advert"), r))
    if d["lat"] is None or not (d["lat"] or d["lon"]):           # Position aus den Adverts (1.8.157)
        pos = node_pos(d["key"][:12])
        d["lat"], d["lon"] = pos if pos else (None, None)
    return d


def map_nodes(days=30, limit=2000):
    """Für die Karte auf der eigenen Webseite (1.8.117): gehörte Nodes mit angekündigter Position, zuletzt gehört in
    den letzten `days` Tagen – voller Schlüssel (wie die MeshCore-Karte), Art, Position, zuletzt gehört (Sekunden),
    Hops und SNR der letzten Ankündigung. Dazu der eigene Node, wenn er eine Position ankündigt."""
    since = _iso(time.time() - days * 86400)
    db = _db()
    try:
        ensure_tables(db)
        rows = db.execute("""SELECT n.key, n.name, n.type, n.lat, n.lon, n.last_seen,
                                    (SELECT a.hops FROM mesh_advert a WHERE a.key = n.key ORDER BY a.id DESC LIMIT 1),
                                    (SELECT a.snr FROM mesh_advert a WHERE a.key = n.key ORDER BY a.id DESC LIMIT 1)
                             FROM mesh_node n
                             WHERE n.lat IS NOT NULL AND n.lon IS NOT NULL AND NOT (n.lat = 0 AND n.lon = 0) AND n.last_seen >= ?
                             ORDER BY n.last_seen DESC LIMIT ?""", (since, int(limit))).fetchall()
    finally:
        db.close()
    out = []
    for k, n, t, la, lo, ls, hops, snr in rows:
        try:
            seen = int(datetime.fromisoformat(ls).timestamp())
        except (TypeError, ValueError):
            seen = None
        out.append({k2: v for k2, v in (("id", k), ("name", n or ""), ("type", t), ("lat", la), ("lon", lo),
                                        ("last_seen", seen), ("hops", hops), ("snr", snr)) if v is not None})
    me = STATUS.get("self") or {}
    if me.get("key") and me.get("lat") and me.get("lon") and not any(x["id"] == me["key"] for x in out):
        out.insert(0, {"id": me["key"], "name": me.get("name") or "", "type": 1, "lat": me["lat"], "lon": me["lon"],
                       "last_seen": int(time.time()), "hops": 0})
    return out


# ---------- Hintergrund ----------

# ---------- Repeater, Room-Server, Sensor am USB (Text-Konsole, 1.8.49) ----------
# Diese Firmwares sprechen kein Companion-Protokoll, sondern eine Text-Konsole (115200 Bd): Befehl + „\r“, das Gerät
# wiederholt die Zeichen und antwortet mit „  -> Antwort“. Gelesen wird nur (ver, get …, stats-*, clock); geschrieben
# wird allein die Uhr (time <epoch>, nur vorwärts – so will es die Firmware).
SERVERS = {}                                     # Anschluss → Zustand eines Repeaters/Room-Servers am USB
_SCMDS = {}                                      # Anschluss → Auftragsschlange (Verwaltung aus dem Dashboard)
ROLES = {"room_server": "Room-Server", "repeater": "Repeater", "sensor": "Sensor"}


# Einstellungen von Repeater/Room-Server (1.8.129): nur diese Werte, nur aus dieser Auswahl (DAU). Was die Firmware
# nicht kennt (ältere Version), liefert bei „get“ nichts und wird im Dashboard nicht gezeigt.
SRV_SETTINGS = {
    "advert.interval": ("0", "60", "120", "180", "240"),              # Advert an die Nachbarn, Minuten (0 = aus)
    "flood.advert.interval": ("0", "3", "6", "12", "24", "47", "72", "168"),   # Advert übers Mesh, Stunden
    "flood.max": ("8", "16", "32", "64"),                             # Erweitert
    "path.hash.mode": ("0", "1", "2"),
    "loop.detect": ("off", "minimal", "moderate", "strict"),
    "txdelay": ("0", "0.3", "0.5", "1", "1.5", "2"),
    "direct.txdelay": ("0", "0.2", "0.3", "0.5", "1", "2"),
    "rxdelay": ("0", "3", "5", "10", "20"),
    "agc.reset.interval": ("0", "120", "300", "500", "1000"),
}
SRV_SHOW = ("repeat", "dutycycle", "af")                                # nur anzeigen
# Funkprofile (feste Auswahl; Frequenz MHz, Bandbreite kHz, SF, CR) – alle im Netz brauchen dasselbe
RADIO_PROFILES = {"eu_narrow": ("869.618", "62.5", "8", "8"), "eu_old": ("869.525", "250", "11", "5")}
RADIO_CHECK_S = 600                                                     # so lange nach dem Wechsel hören wollen
_RADIO_CHECK = {}                                                       # Anschluss → Kontrolle nach Funkwechsel


def radio_check(port, recv, uptime, log, name=""):
    """Nach einem Funkwechsel (Room-Server/Repeater 1.8.129, Companion 1.8.132): hört der Node in den ersten 10 min
    etwas? Sonst deutlich melden. Rückgabe {profile, state} oder None."""
    rc = _RADIO_CHECK.get(port)
    if not rc:
        return None
    if recv is not None and rc["state"] == "pending":
        if "base" not in rc:
            # Ausgangswert erst nach dem Neustart (Laufzeit kürzer als seit dem Wechsel) – die Zähler beginnen bei 0
            if uptime is None or uptime <= time.time() - rc["t"] + 30:
                rc.update(base=recv, tb=time.time())
        elif recv > rc["base"]:
            rc["state"] = "ok"
            log("INFO", "mesh", "mesh_radio_ok", profile=rc["profile"], device=name)
        elif time.time() - rc["tb"] >= RADIO_CHECK_S:
            rc["state"] = "deaf"
            log("WARN", "mesh", "mesh_radio_deaf", profile=rc["profile"], device=name, minutes=RADIO_CHECK_S // 60)
    return {k: rc[k] for k in ("profile", "state")}


def _norm(v):
    """Zahlen einheitlich („0.50“ → „0.5“, „47.0“ → „47“), Text klein."""
    v = str(v or "").strip()
    try:
        return f"{float(v):g}"
    except ValueError:
        return v.lower()


def radio_profile(freq, bw, sf, cr):
    """Welches feste Profil passt zu diesen Funkwerten? None = anders eingestellt."""
    for k, (f, b, s_, c) in RADIO_PROFILES.items():
        try:
            if abs(float(freq) - float(f)) < 0.0005 and abs(float(bw) - float(b)) < 0.05 and int(sf) == int(s_) and int(cr) == int(c):
                return k
        except (TypeError, ValueError):
            return None
    return None


class CliSession:
    def __init__(self, link, log, port):
        self.l, self.log, self.port = link, log, port
        self.buf = b""

    def _read(self, timeout):
        r, _, _ = select.select([self.l.fd], [], [], timeout)
        if r:
            d = os.read(self.l.fd, 4096)
            if not d:
                raise EOFError("Gerät liefert nichts mehr")
            self.buf += d

    def cmd(self, text, timeout=3.0):
        """Befehl schicken, Antwort hinter „  -> “ zurückgeben (None = keine Antwort)."""
        self.buf = b""
        os.write(self.l.fd, text.encode("utf-8") + b"\r")
        end = time.time() + timeout
        while time.time() < end:
            self._read(max(0.05, end - time.time()))
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                t = line.decode("utf-8", "replace")
                if "  -> " in t:
                    return t.rsplit("  -> ", 1)[1].strip("\r ")
        return None

    def get(self, key):
        r = self.cmd("get " + key)
        return r[2:].strip() if r and r.startswith("> ") else None

    def start(self):
        self.cmd("", timeout=1.0)                            # Reste vom Companion-Versuch abschließen
        ver = self.cmd("ver")
        if not ver or "Build" not in ver and not ver.startswith("v"):
            return False
        role = self.get("role") or ""
        radio = (self.get("radio") or "").split(",")
        st = {"port": self.port, "role": ROLES.get(role, role or "?"), "role_id": role, "version": ver,
              "board": self.cmd("board") or "", "name": self.get("name") or "", "since": _iso(), "stats": {}, "clock": {}}
        try:
            st.update(freq_mhz=float(radio[0]), bw_khz=float(radio[1]), sf=int(radio[2]), cr=int(radio[3]))
        except (ValueError, IndexError):
            pass
        try:
            st["tx_power"] = int(self.get("tx") or "")
        except ValueError:
            pass
        try:
            la, lo = float(self.get("lat") or 0), float(self.get("lon") or 0)
            st.update(lat=la if (la or lo) else None, lon=lo if (la or lo) else None)
        except ValueError:
            pass
        st["profile"] = radio_profile(st.get("freq_mhz"), st.get("bw_khz"), st.get("sf"), st.get("cr"))
        SERVERS[self.port] = st
        self.read_settings()
        self.read_admin()
        self.clock()
        self.stats()
        return True

    def read_admin(self):
        """Einstellungen für die Verwaltung. Das Gast-Passwort bleibt intern (_pw, für die Anmeldung des Companion)
        – angezeigt wird nur, ob eines gesetzt ist."""
        st = SERVERS[self.port]
        key = self.get("public.key") or ""
        st["_key"] = key.lower() if len(key) == 64 else ""
        st["key"] = st["_key"][:12]
        pw = self.get("guest.password")
        st["_pw"] = pw or ""
        st["guest_password_set"] = bool(pw)
        st["read_only"] = (self.get("allow.read.only") or "") == "on"
        st["owner_info"] = (self.get("owner.info") or "").replace("|", "\n")
        # Standard-Region (1.8.186): „region default“ → „default scope is de-by“ / „<null>“; ältere Firmware: fehlt
        rd = self.cmd("region default") or ""
        if rd.startswith("default scope is"):
            v = rd[len("default scope is"):].strip()
            st["scope"] = "" if v in ("<null>", "") else v.lstrip("#")
        else:
            st.pop("scope", None)
        st["name"] = self.get("name") or st.get("name", "")
        try:
            la, lo = float(self.get("lat") or 0), float(self.get("lon") or 0)
            st.update(lat=la if (la or lo) else None, lon=lo if (la or lo) else None)
        except ValueError:
            pass

    def read_settings(self, keys=None):
        """Werte aus SRV_SETTINGS/SRV_SHOW lesen; unbekannte (ältere Firmware) bleiben weg."""
        st = SERVERS[self.port]
        cfg = st.setdefault("cfg", {})
        for k in keys or (tuple(SRV_SETTINGS) + SRV_SHOW):
            v = self.get(k)
            if v is None or v.lower().startswith(("unknown", "err", "?")):
                cfg.pop(k, None)
            else:
                cfg[k] = _norm(v)

    def raw_lines(self, text, wait=1.5):
        """Befehl, dessen Ausgabe als eigene Zeilen kommt (get acl) – alles einsammeln, was in wait s eintrifft."""
        self.buf = b""
        os.write(self.l.fd, text.encode("utf-8") + b"\r")
        end = time.time() + wait
        while time.time() < end:
            self._read(max(0.05, end - time.time()))
        return [x.decode("utf-8", "replace").strip("\r ") for x in self.buf.split(b"\n")]

    def acl(self):
        perm = {0: "Gast (nur lesen)", 1: "Admin", 2: "Lesen und schreiben", 3: "Admin"}
        out = []
        for line in self.raw_lines("get acl"):
            m = __import__("re").match(r"^([0-9A-Fa-f]{2}) ([0-9A-Fa-f]{64})$", line)
            if m:
                p, k = int(m[1], 16), m[2].lower()
                n = _node_by_prefix(k[:12])
                me = (STATUS.get("self") or {}).get("key", "")[:12] == k[:12]
                out.append({"key": k[:12], "name": n["name"] if n else "", "me": me, "perm": perm.get(p & 3, str(p)),
                            "admin": bool(p & 1)})
        return out

    def run_command(self, name, kw):
        ok = lambda r: bool(r) and (r.startswith("OK") or r.startswith("> "))
        if name == "name":
            n = str(kw.get("name", "")).strip()
            if not 0 < len(n.encode("utf-8")) <= 31:
                return {"ok": False, "error": "Name: 1 bis 31 Zeichen"}
            r = self.cmd("set name " + n)
        elif name == "position":
            lat, lon = kw.get("lat"), kw.get("lon")
            r1 = self.cmd(f"set lat {0 if lat is None else round(float(lat), 5)}")
            r = self.cmd(f"set lon {0 if lon is None else round(float(lon), 5)}") if ok(r1) else r1
        elif name == "owner_info":
            t = str(kw.get("text", "")).replace("\n", "|").strip()
            if len(t) > 119:
                return {"ok": False, "error": "Höchstens 119 Zeichen"}
            r = self.cmd("set owner.info " + t)
        elif name == "guest_password":
            pw = str(kw.get("password", ""))
            if len(pw) > 15 or " " in pw:
                return {"ok": False, "error": "Gast-Passwort: höchstens 15 Zeichen, ohne Leerzeichen"}
            r = self.cmd("set guest.password " + pw)
        elif name == "read_only":
            r = self.cmd("set allow.read.only " + ("on" if kw.get("on") else "off"))
        elif name == "advert":
            r = self.cmd("advert")
        elif name == "post":
            t = str(kw.get("text", "")).strip()
            if not 0 < len(t.encode("utf-8")) <= 140:
                return {"ok": False, "error": "Beitrag: 1 bis 140 Zeichen"}
            r = self.cmd("room.post " + t)
            if r and r.startswith("Unknown"):
                return {"ok": False, "error": "Diese Firmware kann noch keine Beiträge vom Server (room.post) – MeshCore aktualisieren"}
        elif name == "acl":
            return {"ok": True, "acl": self.acl()}
        elif name == "scope":                                # Standard-Region des Servers (1.8.186)
            nm = str(kw.get("name") or "").strip().lstrip("#")
            if nm and not REGION_RE.fullmatch(nm):
                return {"ok": False, "error": "Region: 1 bis 29 Zeichen, nur Buchstaben, Ziffern, - _ ."}
            if "scope" not in SERVERS[self.port]:
                return {"ok": False, "error": "Diese Firmware kennt keine Regionen (MeshCore aktualisieren)"}
            r = self.cmd("region default " + (nm or "<null>"))
            self.read_admin()
            if r and r.startswith("default scope is now"):
                r = "OK"
        elif name == "set":                                  # Verhalten/Erweitert (1.8.129): nur aus der Auswahl
            k, v = str(kw.get("setting", "")), _norm(kw.get("value"))
            if k not in SRV_SETTINGS or v not in SRV_SETTINGS[k]:
                return {"ok": False, "error": "Wert nicht erlaubt"}
            if k not in SERVERS[self.port].get("cfg", {}):
                return {"ok": False, "error": "Diese Firmware kennt die Einstellung nicht"}
            r = self.cmd(f"set {k} {v}")
            self.read_settings((k,))
            if ok(r) and SERVERS[self.port]["cfg"].get(k) not in (v, None):
                return {"ok": False, "error": f"Node hat {SERVERS[self.port]['cfg'][k]} übernommen statt {v}"}
        elif name == "radio_profile":                        # Funkprofil wechseln: speichern, neu starten, danach prüfen
            pid = str(kw.get("profile", ""))
            if pid not in RADIO_PROFILES:
                return {"ok": False, "error": "unbekanntes Profil"}
            if SERVERS[self.port].get("profile") == pid:
                return {"ok": True, "reply": "schon eingestellt"}
            r = self.cmd("set radio " + ",".join(RADIO_PROFILES[pid]))
            if not ok(r):
                return {"ok": False, "error": (r or "keine Antwort")[:160]}
            _RADIO_CHECK[self.port] = {"profile": pid, "t": time.time(), "state": "pending"}
            self.log("INFO", "mesh", "mesh_radio_changed", profile=pid, device=SERVERS[self.port].get("name"))
            os.write(self.l.fd, b"reboot\r")                 # Funkwerte gelten erst nach dem Neustart
            return {"ok": True}
        elif name == "clear_stats":
            r = self.cmd("clear stats")
            if r is not None and not r.startswith(("ERR", "Err", "Unknown")):
                r = "OK"
        elif name == "reboot":
            os.write(self.l.fd, b"reboot\r")                 # antwortet nicht; die Verbindung kommt danach neu
            return {"ok": True}
        elif name == "room_clone_read":                      # Room-Server auf den HAT (1.8.241, K6) – nur im Speicher
            if SERVERS[self.port].get("role_id") != "room_server":
                return {"ok": False, "error": "Das ist kein Room-Server"}
            prv = (self.get("prv.key") or "").lower()          # geht nur über die serielle Konsole
            if not re.fullmatch(r"[0-9a-f]{128}", prv):
                return {"ok": False, "error": "Room-Server gibt seinen Schlüssel nicht heraus (Firmware zu alt?)"}
            self.read_admin()
            self.read_settings(("advert.interval", "flood.advert.interval"))
            sv = SERVERS[self.port]
            num = lambda k: int(float(sv.get("cfg", {}).get(k) or 0))
            out = {"ok": True, "key": prv, "pub": sv.get("_key"), "name": sv.get("name") or "", "lat": sv.get("lat"),
                   "lon": sv.get("lon"), "guest_password": sv.get("_pw") or "", "read_only": bool(sv.get("read_only")),
                   "advert_min": num("advert.interval"), "flood_h": num("flood.advert.interval")}
            prv = None
            return out
        elif name == "identity_new":                         # neuer Zufallsschlüssel, dann Neustart (1.8.241)
            # Format der Firmware (SHA-512 des Zufalls, geklemmt); „Error, bad key“ (öffentlicher Teil beginnt mit 00/FF):
            # neuer Zufall
            for _ in range(8):
                prv = bytearray(hashlib.sha512(os.urandom(32)).digest())
                prv[0] &= 248
                prv[31] = (prv[31] & 63) | 64
                r = self.cmd("set prv.key " + bytes(prv).hex(), timeout=5)
                prv = None
                if r and r.startswith("OK"):
                    self.log("INFO", "mesh", "mesh_identity_new", node=SERVERS[self.port].get("name"))
                    os.write(self.l.fd, b"reboot\r")         # gilt erst nach dem Neustart
                    return {"ok": True}
                if not r or "bad key" not in r:
                    return {"ok": False, "error": (r or "keine Antwort")[:120]}
            return {"ok": False, "error": "Room-Server hat keinen neuen Schlüssel angenommen"}
        else:
            return {"ok": False, "error": "unbekannter Auftrag"}
        if name == "clear_stats":
            self.stats()
        if name in ("name", "position", "owner_info", "guest_password", "read_only"):
            self.read_admin()
            for k, rr in ROOMS.items():                       # neues Passwort/Name: Companion meldet sich neu an
                if k == SERVERS[self.port].get("_key"):
                    rr.update(tried=0, logged_in=None)
        if ok(r) or (name == "advert" and r is not None and not r.startswith(("ERR", "Err", "Unknown"))):
            return {"ok": True, "reply": (r or "")[:160]}
        return {"ok": False, "error": (r or "keine Antwort")[:160]}

    def clock(self):
        """Uhr lesen („21:28 - 24/11/2026 UTC“, minutengenau) und stellen, wenn sie mehr als 90 s nachgeht."""
        import calendar
        r = self.cmd("clock") or ""
        try:
            hm, dmy = r.replace(" UTC", "").split(" - ")
            hh, mm = map(int, hm.split(":"))
            d, mo, y = map(int, dmy.split("/"))
            t = calendar.timegm((y, mo, d, hh, mm, 0))
        except ValueError:
            return
        drift = t - int(time.time())                         # minutengenau: ±60 s sind „stimmt“
        c = {"drift_s": drift, "checked": _iso()}
        if drift < -90:
            res = self.cmd(f"time {int(time.time())}") or ""
            c["set"] = res.startswith("OK")
            self.log("INFO" if c["set"] else "WARN", "mesh", "mesh_clock_set" if c["set"] else "mesh_clock_failed",
                     drift_s=drift, device=SERVERS[self.port].get("name"))
        elif drift > 90:
            c["ahead"] = True                                # vorgehende Uhr lässt die Firmware nicht zurückstellen
        SERVERS[self.port]["clock"] = c

    def stats(self):
        import json as _j
        st = {}
        for c in ("stats-core", "stats-radio", "stats-packets"):
            r = self.cmd(c)
            try:
                st.update(_j.loads(r))
            except (TypeError, ValueError):
                pass
        if st:
            st["time"] = _iso()
            SERVERS[self.port]["stats"] = st
            self._radio_check(st)
            sv = SERVERS[self.port]
            _emit("server_stats", dict(st, key=sv.get("key", ""), name=sv.get("name", ""), role=sv.get("role", "")))

    def _radio_check(self, st):
        SERVERS[self.port]["radio_check"] = radio_check(self.port, st.get("recv"), st.get("uptime_secs"), self.log,
                                                        SERVERS[self.port].get("name"))

    def loop(self, stop):
        t_stats, t_clock = time.time(), time.time()
        q = _SCMDS.setdefault(self.port, queue.Queue())
        while not stop():
            try:
                name, kw, box, done = q.get_nowait()
                try:
                    box.update(self.run_command(name, kw))
                finally:
                    done.set()
            except queue.Empty:
                pass
            if SERVERS[self.port].pop("_advert", False):     # der Companion kennt diesen Server noch nicht
                self.cmd("advert")
            self._read(1.0)                                  # Ausgaben des Geräts zwischendurch verwerfen
            self.buf = self.buf[-4096:]
            if time.time() - t_stats > 60:
                self.stats()
                t_stats = time.time()
            if time.time() - t_clock > 3600:                 # ohne Akku-Uhr: nach jedem Neustart wieder stellen
                self.clock()
                t_clock = time.time()


# ---------- Hintergrund ----------

_ACTIVE = {}                                     # Anschluss → "probing" | "companion" | "server"
_FAILED = {}                                     # Anschluss → (Zeit, Kennung): antwortete nicht, ruht (1.8.197)


def _ident(p):
    """Kennung des gesteckten Geräts. Sie ändert sich, wenn es sich am USB neu meldet (Reset-Knopf, kurz
    abgezogen) – dann sofort wieder versuchen statt erst nach 15 min (1.8.197)."""
    try:
        return (os.path.realpath(p), os.stat(p).st_ino, os.lstat(p).st_ino)
    except OSError:
        return None


def _worker(p, log, notice, stop, failed):
    tcp = is_tcp(p)
    try:
        link = open_link(p)
    except NoAccess as e:
        failed[p] = (time.time(), _ident(p))
        STATUS.update(state="error", error="no_access", port=p)
        log("WARN", "mesh", "mesh_no_access", port=port_name(p), error=_MAC_RX.sub("…", str(e)))
        if notice:
            notice("access", p)
        _ACTIVE.pop(p, None)
        return
    except OSError as e:
        failed[p] = (time.time(), _ident(p))
        if not (tcp and p in _TCP_DOWN):
            log("DEBUG", "mesh", "mesh_open_failed", port=port_name(p), error=_MAC_RX.sub("…", str(e)))
        if tcp:
            _TCP_DOWN.add(p)
        _ACTIVE.pop(p, None)
        return
    kind = None
    try:
        if not tcp:
            time.sleep(1.5)                                  # ESP32 startet beim Öffnen manchmal neu
        hat = _HAT[0]()
        if tcp or (not hat and "companion" not in _ACTIVE.values()):
            s = Session(link, log)
            if s.start():
                s.drain()
                _TCP_DOWN.discard(p)
                kind = _ACTIVE[p] = "companion"
                me, dev = STATUS["self"], STATUS["device"]
                STATUS.update(state="connected", port=p, error="", since=_iso())
                _CONNECTED_AT[0] = time.time()               # Nachholen nach dem Verbinden erkennen (1.8.166)
                log("INFO", "mesh", "mesh_connected", port=port_name(p), node=me.get("name"), model=dev.get("model"),
                    version=dev.get("version"), freq_mhz=me.get("freq_mhz"), sf=me.get("sf"), bw_khz=me.get("bw_khz"))
                if notice:
                    notice("ok", p)
                # 1.8.240: Bot über den HAT – der USB-Companion hört auf, sobald das eingeschaltet wird, der HAT-Companion,
                # sobald es aus ist
                s.loop(lambda: stop(p) or (_HAT[0]() != p if tcp else _HAT[0]() is not None))
                log("INFO", "mesh", "mesh_stopped", port=port_name(p))
                return
            if tcp:
                failed[p] = (time.time(), None)
                log("INFO", "mesh", "mesh_no_answer", port=port_name(p), hint="openHop-Companion antwortet nicht")
                return
        elif hat and Session(link, log).probe():           # USB-Companion, Bot läuft über den HAT: ruht (1.8.240)
            _PARKED[p] = _ident(p)
            log("INFO", "mesh", "mesh_usb_parked", port=port_name(p))
            return
        cli = CliSession(link, log, p)
        if cli.start():
            kind = _ACTIVE[p] = "server"
            sv = SERVERS[p]
            log("INFO", "mesh", "mesh_server_connected", port=port_name(p), role=sv["role"], node=sv["name"], version=sv["version"],
                board=sv["board"])
            if notice:
                notice("ok", p)
            cli.loop(lambda: stop(p))
            log("INFO", "mesh", "mesh_stopped", port=port_name(p))
            return
        failed[p] = (time.time(), _ident(p))
        log("INFO", "mesh", "mesh_no_answer", port=port_name(p), hint="keine MeshCore-Firmware mit Companion (USB) oder Text-Konsole?")
    except (OSError, EOFError) as e:
        log("WARN", "mesh", "mesh_lost", port=port_name(p), error=_MAC_RX.sub("…", f"{type(e).__name__}: {e}"))
        if kind == "companion" and STATUS.get("port") == p:
            STATUS.update(error=_MAC_RX.sub("…", str(e)))
    finally:
        link.close()
        _ACTIVE.pop(p, None)
        SERVERS.pop(p, None)
        _SCMDS.pop(p, None)
        if kind == "companion" and STATUS.get("port") == p:   # beim Wechsel USB ↔ HAT ist der andere evtl. schon da
            STATUS.update(state="searching")


def run(get_port, log, notice=None, stop=lambda: False, rescan=30):
    """Dauerschleife (eigener Faden im Dashboard): Geräte suchen und je Gerät einen Faden starten – ein Companion
    (Nachrichten, Nodes, Einstellungen) und beliebig viele Repeater/Room-Server (Zustand, Uhr). Ein Gerät, das gar
    nicht antwortet, wird erst nach dem Abziehen wieder versucht. get_port() → "auto" | "off" | Pfad.
    1.8.240: Läuft der Bot über den HAT (_HAT[0]() liefert die Adresse), ist der Companion der von openHop (TCP); ein
    Companion am USB ruht dann, Repeater/Room-Server am USB bleiben wie bisher."""
    failed, last_prune = _FAILED, 0
    failed.clear()
    while not stop():
        port = (get_port() or "auto").strip()
        hat = _HAT[0]()
        if time.time() - last_prune > 86400:
            try:
                prune()
            except Exception:
                pass
            last_prune = time.time()
        if not hat:
            _PARKED.clear()
        # Wechsel USB ↔ HAT: erst den bisherigen Companion aufhören lassen (höchstens ein paar Sekunden), sonst
        # bedienten zwei Companions dieselbe Auftragsschlange
        if any(v == "companion" and is_tcp(q) != bool(hat) for q, v in list(_ACTIVE.items())):
            time.sleep(1)
            continue
        if port == "off" and not hat:
            if not _ACTIVE:
                STATUS.update(state="off", port="", error="")
            time.sleep(min(rescan, 5))
            continue
        cands = [] if port == "off" else [(port, os.path.realpath(port), "")] if port != "auto" else candidates()
        if hat:
            cands = cands + [(hat, hat, "")]
        present = {p for p, _, _ in cands}
        for p in list(failed):
            # abgezogen: beim nächsten Anstecken wieder versuchen; sonst nach 15 min (Node war beim ersten Mal noch
            # nicht bereit, z. B. nach einem Neustart des Pi beide Boards gleichzeitig). Hat sich das Gerät am USB
            # neu gemeldet (Reset-Knopf, kurz abgezogen – schneller als diese Schleife schaut): sofort (1.8.197).
            # openHop (HAT) nach 15 s wieder (startet gerade neu)
            t0, idn = failed[p]
            if p not in present or time.time() - t0 > (HAT_RETRY_S if is_tcp(p) else 900):
                failed.pop(p)
            elif _ident(p) != idn:
                failed.pop(p)
                log("INFO", "mesh", "mesh_port_back", port=port_name(p))
        for p in list(_PARKED):                              # ruhender USB-Companion: abgezogen oder neu gemeldet
            if p not in present or _ident(p) != _PARKED[p]:
                _PARKED.pop(p, None)
        for p, _r, _v in cands:
            if p in failed or p in _ACTIVE or p in _PARKED:
                continue
            _ACTIVE[p] = "probing"
            if is_tcp(p):
                keep = lambda q: stop() or _HAT[0]() != q
            else:
                keep = lambda q, port_now=port: (stop() or (get_port() or "auto").strip() not in ("auto", q))
            threading.Thread(target=_worker, args=(p, log, notice, keep, failed), daemon=True, name="mesh-" + p[-12:]).start()
        if "companion" not in _ACTIVE.values() and "probing" not in _ACTIVE.values() and STATUS.get("state") != "error":
            STATUS.update(state="searching", port="")
        time.sleep(2 if any(v == "probing" for v in _ACTIVE.values()) else min(rescan, 10))


def server_command(key, cmd, timeout=15, **kw):
    """Auftrag an einen Repeater/Room-Server am USB (key = die ersten 12 Zeichen seines Schlüssels)."""
    port = next((p for p, sv in SERVERS.items() if sv.get("key") == key), None)
    if not port or port not in _SCMDS:
        return {"ok": False, "error": "Server nicht verbunden"}
    box, done = {}, threading.Event()
    _SCMDS[port].put((cmd, kw, box, done))
    if not done.wait(timeout):
        return {"ok": False, "error": "Server antwortet nicht"}
    return box


def command(cmd, timeout=None, **kw):
    """Auftrag ans verbundene Gerät (aus dem Dashboard): wartet auf das Ergebnis. dict(ok, error?, …). Über den HAT
    länger (1.8.240): openHop antwortet aufs Senden erst, wenn es gesendet hat."""
    if STATUS.get("state") != "connected":
        return {"ok": False, "error": "Kein Node verbunden"}
    if timeout is None:
        timeout = 30 if is_tcp(STATUS.get("port")) else 15
    box, done = {}, threading.Event()
    _CMDS.put((cmd, kw, box, done))
    _wake()                                              # 1.8.256: Lesefaden sofort wecken
    if not done.wait(timeout):
        return {"ok": False, "error": "Node antwortet nicht"}
    return box


def start(get_port, log, notice=None, get_hat=None):
    if _started[0]:
        return
    _started[0] = True
    if get_hat:
        _HAT[0] = get_hat
    threading.Thread(target=run, args=(get_port, log, notice), daemon=True, name="mesh").start()
