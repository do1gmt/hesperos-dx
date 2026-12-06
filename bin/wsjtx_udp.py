#!/usr/bin/env python3
"""FT8/FT4-Dekodierungen im Netzwerk bereitstellen – wie WSJT-X, damit OpenHamClock, GridTracker, JTAlert & Co.
die von Hesperos DX empfangenen Stationen anzeigen.

Protokoll: WSJT-X „UDP Server“ (NetworkMessage.hpp, Schema 2): Qt-QDataStream, big-endian.
  Kopf      magic 0xADBCCBDA, schema 2, Typ, Id (utf8)
  Typ 0     Heartbeat: max. Schema 3, Version, Revision         – alle 15 s, damit der Empfänger uns kennt
  Typ 1     Status: Dial-Frequenz, Betriebsart, eigenes Rufzeichen/Locator …  – vor jedem Takt mit Dekodierungen
  Typ 2     Decode: neu, Zeit (ms seit 0 UTC), SNR, DT, Ablage (Hz), Betriebsart (~ FT8, + FT4), Nachricht …
  Typ 6     Close – beim Abschalten
Ziele (Einstellungen → Netzwerk-Ausgabe): eine oder mehrere Adressen „Rechner:Port“, z. B. der Rechner mit
OpenHamClock auf Port 2237, oder eine Multicast-Gruppe (224.0.0.1:2237), die mehrere Programme gleichzeitig hören.

Kennung je Band (ab 1.8.72, Vorgabe an): „Name 20m“, „Name 40m“ … OpenHamClock leert seine ganze Liste, sobald eine
Kennung das Band wechselt – der Scan springt aber dauernd zwischen den Bändern. Mit eigener Kennung je Band behält
jedes Band seine Dekodierungen. Heartbeats gehen an die Kennungen der letzten 15 Minuten. Die zuletzt gemeldete
Dial-Frequenz liegt im RAM-Ordner (wsjtx_last.json) – das Testpaket meldet sich darauf, statt fest auf 20 m.

Ohne Netz: Senden passiert in einem eigenen Faden mit Warteschlange – Scan und Live warten nie darauf. Namen werden
mit Zeitgrenze aufgelöst und zwischengespeichert. Klappt ein Ziel nicht (kein Netz, Rechner aus), wird das einmal
protokolliert, die Dekodierungen der letzten 2 Minuten werden aufgehoben und nachgeschickt, sobald es wieder geht
(ältere sind für eine Live-Anzeige wertlos und werden verworfen). Zustand: wsjtx_udp_state.json im RAM-Ordner (rundir, ab 1.8.28 – vorher alle 10 s auf die Karte).
"""
import json
import queue
import socket
import struct
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SETTINGS = BASE / "config" / "web_settings.json"
try:                                                   # laufend wechselnder Zustand: im Arbeitsspeicher
    import rundir as _RD
    STATE = _RD.path("wsjtx_udp_state.json")
except Exception:
    STATE = BASE / "data" / "wsjtx_udp_state.json"

MAGIC = 0xADBCCBDA
SCHEMA = 2
MODE_CHAR = {"FT8": "~", "FT4": "+"}
KEEP_S = 120                       # so lange werden Dekodierungen bei Netzausfall aufgehoben
HEARTBEAT_S = 15
IDENT_KEEP_S = 900                 # Kennungen (je Band) so lange mit Heartbeats wach halten
TEST_DIAL = (14_074_000, "FT8")    # Testpaket, wenn noch nie etwas gemeldet wurde
FT8_DIALS = (1_840_000, 3_573_000, 5_357_000, 7_074_000, 10_136_000, 14_074_000, 18_100_000, 21_074_000, 24_915_000,
             28_074_000, 50_313_000, 144_174_000)


def dial_of(rf_hz):
    """FT8-Dialfrequenz zu einer gehörten Frequenz (Signal liegt 0–4 kHz darüber) – oder None."""
    for d in FT8_DIALS:
        if 0 <= float(rf_hz) - d <= 4000:
            return d
    return None
try:
    LAST = _RD.path("wsjtx_last.json")
except Exception:
    LAST = BASE / "data" / "wsjtx_last.json"
BANDS = ((1.8e6, 2.0e6, "160m"), (3.5e6, 4.0e6, "80m"), (5.25e6, 5.45e6, "60m"), (7.0e6, 7.3e6, "40m"),
         (10.1e6, 10.15e6, "30m"), (14.0e6, 14.35e6, "20m"), (18.068e6, 18.168e6, "17m"), (21.0e6, 21.45e6, "15m"),
         (24.89e6, 24.99e6, "12m"), (26.9e6, 27.5e6, "11m"), (28.0e6, 29.7e6, "10m"), (50.0e6, 54.0e6, "6m"),
         (70.0e6, 70.5e6, "4m"), (144.0e6, 148.0e6, "2m"), (420.0e6, 450.0e6, "70cm"))


def band_of(hz):
    """Dial-Frequenz -> Bandname („20m“); außerhalb der Amateurbänder die runde MHz-Zahl."""
    try:
        hz = float(hz)
    except (TypeError, ValueError):
        return ""
    for lo, hi, name in BANDS:
        if lo <= hz <= hi:
            return name
    return f"{hz / 1e6:.0f}MHz" if hz > 0 else ""


def ident_for(c, dial_hz):
    """Kennung für diese Dial-Frequenz: „Name 20m“ (Vorgabe) oder nur „Name“ (Kennung je Band aus)."""
    base = str(c.get("ident") or "Hesperos DX")
    b = band_of(dial_hz) if c.get("per_band", True) else ""
    return f"{base} {b}" if b else base


def last_dial():
    """(Dial-Frequenz, Betriebsart) der zuletzt gemeldeten Dekodierungen (Scan oder Live) – oder None."""
    try:
        d = json.loads(LAST.read_text(encoding="utf-8"))
        return int(d["dial"]), str(d.get("mode") or "FT8").upper()
    except Exception:
        return None


def _remember_dial(dial_hz, mode):
    try:
        if last_dial() == (int(dial_hz), mode):
            return
        LAST.parent.mkdir(parents=True, exist_ok=True)
        tmp = LAST.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps({"dial": int(dial_hz), "mode": mode, "t": time.time()}), encoding="utf-8")
        tmp.replace(LAST)
    except (OSError, TypeError, ValueError):
        pass


def _u32(v):
    return struct.pack(">I", int(v) & 0xFFFFFFFF)


def _utf8(s):
    if s is None:
        return b"\xff\xff\xff\xff"
    b = str(s).encode("utf-8")
    return _u32(len(b)) + b


def _bool(v):
    return b"\x01" if v else b"\x00"


def _head(typ, ident):
    return _u32(MAGIC) + _u32(SCHEMA) + _u32(typ) + _utf8(ident)


def heartbeat(ident, version):
    return _head(0, ident) + _u32(3) + _utf8(version) + _utf8("")


def status(ident, dial_hz, mode, de_call="", de_grid="", decoding=True):
    return (_head(1, ident) + struct.pack(">Q", int(dial_hz)) + _utf8(mode) + _utf8("") + _utf8("") + _utf8(mode)
            + _bool(False) + _bool(False) + _bool(decoding) + _u32(0) + _u32(0) + _utf8(de_call) + _utf8(de_grid)
            + _utf8("") + _bool(False) + _utf8("") + _bool(False) + struct.pack(">B", 0) + _u32(0)
            + _u32(15 if mode == "FT8" else 7) + _utf8("Hesperos DX") + _utf8(""))


def decode(ident, t_utc, snr, dt, df_hz, mode, text, new=True):
    """t_utc: Unixzeit des Takts; Zeitfeld = Millisekunden seit Mitternacht UTC (QTime)."""
    ms = int((t_utc % 86400) * 1000)
    return (_head(2, ident) + _bool(new) + _u32(ms) + struct.pack(">i", int(round(snr)))
            + struct.pack(">d", float(dt or 0.0)) + _u32(max(0, int(round(df_hz)))) + _utf8(MODE_CHAR.get(mode, "~"))
            + _utf8(text) + _bool(False) + _bool(False))


def close(ident):
    return _head(6, ident)


def parse(data):
    """Rückweg für Tests: Kopf und Typ eines Pakets (magic, schema, Typ, Id)."""
    magic, schema, typ = struct.unpack(">III", data[:12])
    n = struct.unpack(">I", data[12:16])[0]
    return magic, schema, typ, data[16:16 + n].decode()


# ---------------------------------------------------------------- Einstellungen und Ziele
def cfg():
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        s = {}
    c = dict(s.get("wsjtx_udp") or {})
    c.setdefault("enabled", False)
    c.setdefault("targets", "")
    c["per_band"] = c.get("per_band", True) is not False
    if not str(c.get("ident") or "").strip() or c.get("ident") in ("Hesperos DX", "HamScanPi"):
        import station as STN                          # Vorgabe: Name dieser Station (zwei Pis unterscheidbar)
        c["ident"] = STN.name(s)
    c["my_call"], c["my_locator"] = s.get("my_call", ""), s.get("my_locator", "")
    return c


def parse_targets(text):
    """„192.168.178.50:2237, 224.0.0.1:2237, ohc.local“ -> [(Rechner, Port)] (Port fehlt: 2237)."""
    out = []
    for part in str(text or "").replace(";", ",").replace("\n", ",").split(","):
        p = part.strip()
        if not p:
            continue
        host, _, port = p.rpartition(":") if p.count(":") == 1 else (p, "", "")
        host = host or p
        try:
            port = int(port) if port else 2237
        except ValueError:
            raise ValueError(f"Port ungültig: {p}")
        if not 1 <= port <= 65535 or not host or " " in host:
            raise ValueError(f"Ziel ungültig: {p} (Rechner:Port, z. B. 192.168.178.50:2237)")
        out.append((host, port))
    return out


# ---------------------------------------------------------------- Sender (eigener Faden)
class Sender:
    def __init__(self):
        self.q = queue.Queue(maxsize=2000)
        self.pending = []              # (t, ziel, paket) – bei Netzausfall aufgehoben
        self.addr_cache = {}           # host -> (addr, Zeit)
        self.state = {"sent": 0, "dropped": 0, "last_ok": None, "last_error": None, "error_since": None, "targets": {}}
        self.sock = None
        self.last_hb = 0.0
        self.idents = {}               # Kennung -> zuletzt benutzt (Heartbeats nur für diese)
        self.idents_hb = set()         # Kennungen beim letzten Heartbeat (neue bekommen sofort einen)
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def submit(self, items):
        try:
            self.q.put_nowait(items)
        except queue.Full:
            self.state["dropped"] += len(items)

    def _resolve(self, host, port):
        c = self.addr_cache.get((host, port))
        if c and time.time() - c[1] < 300:
            return c[0]
        res = [None]

        def look():
            try:
                res[0] = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)[0][4]
            except OSError:
                pass
        t = threading.Thread(target=look, daemon=True)
        t.start()
        t.join(3.0)                    # Namensauflösung ohne Netz kann lange hängen
        if res[0] is None:
            raise OSError(f"Name {host} nicht auflösbar")
        self.addr_cache[(host, port)] = (res[0], time.time())
        return res[0]

    def _send(self, target, pkt):
        if self.sock is None:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            self.sock.settimeout(1.0)
        self.sock.sendto(pkt, self._resolve(*target))

    def _deliver(self, target, pkt, t):
        key = f"{target[0]}:{target[1]}"
        try:
            self._send(target, pkt)
            self.state["sent"] += 1
            ts = self.state["targets"].setdefault(key, {})
            if ts.get("error"):
                _log("INFO", "wsjtx_udp_resumed", target=key)
            ts.update(ok=time.time(), error=None)
            self.state["last_ok"] = time.time()
            return True
        except OSError as e:
            ts = self.state["targets"].setdefault(key, {})
            if not ts.get("error"):
                _log("WARN", "wsjtx_udp_failed", target=key, error=f"{type(e).__name__}: {e}",
                     hint="Dekodierungen der letzten 2 min werden nachgeschickt, sobald das Ziel erreichbar ist")
            ts.update(error=f"{type(e).__name__}: {e}", error_t=time.time())
            self.state["last_error"] = f"{key}: {type(e).__name__}: {e}"
            if t is not None:
                self.pending.append((t, target, pkt))
            return False

    def _run(self):
        last_state = 0.0
        while True:
            try:
                items = self.q.get(timeout=5.0)
            except queue.Empty:
                items = []
            c = cfg()
            try:
                targets = parse_targets(c["targets"]) if c.get("enabled") else []
            except ValueError:
                targets = []
            now = time.time()
            for it in items:                                   # Kennungen dieses Takts (je Band)
                if len(it) > 2 and it[2]:
                    self.idents[ident_for(c, it[2])] = now
            if targets and (now - self.last_hb >= HEARTBEAT_S or any(k not in self.idents_hb for k in self.idents)):
                self.last_hb = now
                for k in [k for k, t in self.idents.items() if now - t > IDENT_KEEP_S]:
                    self.idents.pop(k)
                self.idents_hb = set(self.idents)
                for ident in sorted(self.idents) or [c["ident"]]:
                    for tg in targets:
                        self._deliver(tg, heartbeat(ident, _version()), None)
            if self.pending and targets:                       # Nachholen, was während des Ausfalls liegen blieb
                old, self.pending = self.pending, []
                for k, (t, tg, pkt) in enumerate(old):
                    if now - t > KEEP_S or tg not in targets:
                        self.state["dropped"] += 1
                    elif not self._deliver(tg, pkt, t):         # noch nicht erreichbar: Rest bleibt liegen
                        self.pending.extend(x for x in old[k + 1:] if now - x[0] <= KEEP_S)
                        break
            for t, pkt_fn, *_ in items:
                for tg in targets:
                    self._deliver(tg, pkt_fn(c), t)
            if len(self.pending) > 2000:
                self.state["dropped"] += len(self.pending) - 2000
                self.pending = self.pending[-2000:]
            if now - last_state > 10 or items:
                last_state = now
                try:
                    STATE.parent.mkdir(parents=True, exist_ok=True)
                    st = dict(self.state, pending=len(self.pending), updated=now)
                    tmp = STATE.with_suffix(f".{threading.get_ident()}.tmp")
                    tmp.write_text(json.dumps(st), encoding="utf-8")
                    tmp.replace(STATE)
                except OSError:
                    pass


def _version():
    try:
        return (BASE / "VERSION").read_text().strip()
    except OSError:
        return "?"


def _log(level, event, **d):
    try:
        from applog import log
        log(level, "wsjtx_udp", event, **d)
    except Exception:
        pass


_sender = [None]
_lock = threading.Lock()


def _get():
    with _lock:
        if _sender[0] is None:
            _sender[0] = Sender()
        return _sender[0]


def publish(dial_hz, mode, t_slot, messages):
    """Einen Takt mit Dekodierungen ausgeben (Status mit Dial-Frequenz, dann je Nachricht ein Decode).
    Kehrt sofort zurück; ist die Ausgabe aus, passiert nichts."""
    c = cfg()
    if not c.get("enabled") or not c.get("targets") or not messages:
        return False
    mode = str(mode).upper()
    _remember_dial(dial_hz, mode)
    items = [(t_slot, lambda cc, d=dial_hz, m=mode: status(ident_for(cc, d), d, m, cc["my_call"], cc["my_locator"]),
              dial_hz)]
    for msg in messages:
        items.append((t_slot, lambda cc, x=msg: decode(ident_for(cc, dial_hz), t_slot, x.get("snr", 0), x.get("dt", 0.0),
                                                       x.get("audio_hz", 0), mode, x.get("text", "")), dial_hz))
    _get().submit(items)
    return True


def flush(timeout=3.0):
    """Vor dem Beenden eines kurzlebigen Prozesses (Scanner): Warteschlange abarbeiten lassen."""
    s = _sender[0]
    if not s:
        return
    t0 = time.time()
    while not s.q.empty() and time.time() - t0 < timeout:
        time.sleep(0.05)
    time.sleep(0.1)


# Freitext (FT8: höchstens 13 Zeichen), kein Rufzeichen: eine Nachricht mit dem eigenen Rufzeichen halten Programme wie
# OpenHamClock für die eigene Aussendung und blenden sie nach Sekunden wieder aus; ein erfundenes Rufzeichen
# landete auf deren Karte.
TEST_TEXT = "HESPEROS TEST"


def test(targets_text, ident="Hesperos DX", fallback=None):
    """„Testpaket senden“: Heartbeat, Status und eine Dekodierung direkt (ohne Warteschlange) – Ergebnis je Ziel.
    Auf der zuletzt gemeldeten Dial-Frequenz (sonst 20 m): ein fremdes Band ließe OpenHamClock seine Liste leeren –
    samt Testpaket, zwei Sekunden später."""
    out = []
    s = Sender.__new__(Sender)
    s.addr_cache, s.sock = {}, None
    c = cfg()
    # Nach einem Neustart ist der RAM-Ordner leer: dann das Band des letzten FT8-Treffers (fallback, 1.8.111) –
    # sonst sprang der Test auf 20 m und OpenHamClock leerte seine Liste beim nächsten echten Paket
    got = last_dial()
    if not got and fallback:
        try:
            got = fallback()
        except Exception:
            got = None
        if got:
            _remember_dial(*got)
    dial, mode = got or TEST_DIAL
    mode = mode if mode in MODE_CHAR else "FT8"
    ident = ident_for(dict(c, ident=ident), dial)
    for tg in parse_targets(targets_text):
        try:
            s._send(tg, heartbeat(ident, _version()))
            s._send(tg, status(ident, dial, mode, c["my_call"], c["my_locator"]))
            s._send(tg, decode(ident, time.time() // 15 * 15, -10, 0.2, 1500, mode, TEST_TEXT))
            out.append({"target": f"{tg[0]}:{tg[1]}", "ok": True, "ident": ident, "dial": dial, "mode": mode})
        except OSError as e:
            out.append({"target": f"{tg[0]}:{tg[1]}", "ok": False, "error": f"{type(e).__name__}: {e}"})
    return out


def state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}
