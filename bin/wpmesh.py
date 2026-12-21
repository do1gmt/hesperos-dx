#!/usr/bin/env python3
"""MeshCore an die eigene Webseite (1.8.115): was die MeshCore-Geräte am Pi senden und empfangen, geht gebündelt
an das WordPress-Plugin „DO1GMT LoRa Monitor“ (ab 0.10.0) – ohne MQTT-Server.

Format: wie die Meshtastic-MQTT-JSON-Bridge, damit der Importer des Plugins es ohne Umbau versteht –
{from, to, type, payload, rxRssi, rxSnr, sender, timestamp}. Das Thema endet auf „!<ID>“ des Geräts am Pi, das das
Paket empfangen oder gesendet hat; im Plugin (Match-Modus „gateway“) gehört es damit zu diesem Node. IDs sind die
ersten 12 Zeichen des öffentlichen Schlüssels (wie im Dashboard), als Zahl in „from“.

Was hinausgeht (Einstellung wp_mesh.what, feste Auswahl):
  own      eigene Sendungen in öffentlichen Kanälen (auch die Antworten des Bots) und eigene Adverts
  public   empfangene Nachrichten in öffentlichen Kanälen (Public und #Kanäle – deren Schlüssel steht im Namen)
  adverts  empfangene Adverts: Name/Art (nodeinfo) und Position (position)
  servers  Werte von Companion, Room-Server und Repeater (telemetry, höchstens alle 15 min je Gerät)
  map      (1.8.117) an das Plugin „DO1GMT Mesh Map“ ab 6.0.0: alle 15 min die gehörten Nodes mit angekündigter
           Position (voller Schlüssel, Art, Hops, SNR, zuletzt gehört – letzte 30 Tage) für die Karte
Nie: Direktnachrichten, private Kanäle, Beiträge am schwarzen Brett eines Room-Servers – und (1.8.260) keine
Kanalnachricht, die ein geheimer Befehl des Antwortbots ist (!mesh, !sys …; wirken ohnehin nur per Direktnachricht).

Zugang: Adresse, Benutzer und Anwendungspasswort aus dem Webseiten-Upload (Einstellungen → Webseite (WordPress)) – das
Passwort steht dort und nirgends sonst. Gesammelt wird im Arbeitsspeicher, einmal pro Minute geschickt (höchstens
200 je Lieferung). Ohne Internet bleibt es bis zu 1 h liegen und geht dann nach; nichts wird auf die Karte geschrieben.
"""
import base64
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from collections import deque

WHAT = ("own", "public", "adverts", "servers", "map")
LORA = ("own", "public", "adverts", "servers")        # gehen an den LoRa Monitor
ROUTE = "/wp-json/do1gmt-lora/v1"
MAP_ROUTE = "/wp-json/do1gmt-mesh/v1"
MAP_EVERY_S = 900
MAP_DAYS = 30
UA = "HesperosDX-wpmesh"
BATCH = 200
KEEP_S = 3600
QUEUE_MAX = 3000
STATS_EVERY_S = 3600                                 # Vorgabe für Gerätewerte (bis 1.8.124 fest 15 min)
# Gerätewerte höchstens alle … (1.8.125, feste Auswahl): 15 min bis 1 Monat; aus = Häkchen „Gerätewerte“ weg
STATS_CHOICES = (900, 3600, 10800, 21600, 43200, 86400, 604800, 2592000)
STATS_FILE = None                                    # data/wpmesh_stats.json – zuletzt geschickt je Gerät (übersteht Neustarts)
BROADCAST = 0xFFFFFFFF
ROLE = {1: "Companion", 2: "Repeater", 3: "Room-Server", 4: "Sensor", "companion": "Companion",
        "repeater": "Repeater", "room_server": "Room-Server"}

_Q = deque(maxlen=QUEUE_MAX)                       # (Nummer, Zeit, Thema, Paket)
_SEQ = [0]
_LOCK = threading.Lock()
_STATS_T = {}
_STATS_LOADED = [False]


def _stats_path():
    from pathlib import Path
    return Path(STATS_FILE) if STATS_FILE else Path(__file__).resolve().parent.parent / "data" / "wpmesh_stats.json"


def _stats_load():
    if _STATS_LOADED[0]:
        return
    _STATS_LOADED[0] = True
    try:
        _STATS_T.update({k: float(v) for k, v in json.loads(_stats_path().read_text(encoding="utf-8")).items()})
    except (OSError, ValueError, AttributeError):
        pass


def _stats_save():
    """Nur wenn Gerätewerte geschickt wurden (höchstens alle 15 min) – schont die Karte."""
    try:
        p = _stats_path()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(_STATS_T), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass
STATE = {"last_ok": None, "last_try": None, "error": None, "sent_total": 0, "dropped": 0}
MAP_STATE = {"last_ok": None, "last_try": 0.0, "error": None, "nodes": 0}


def cfg(settings):
    c = (settings or {}).get("wp_mesh") if isinstance((settings or {}).get("wp_mesh"), dict) else {}
    what = [x for x in (c.get("what") if isinstance(c.get("what"), list) else list(WHAT)) if x in WHAT]
    if isinstance(c.get("what"), list) and "map" not in c["what"] and not c.get("map_offered"):
        what.append("map")                                 # 1.8.117: Karte für bestehende Einstellungen dazu
    every = c.get("stats_every")
    return {"enabled": bool(c.get("enabled")), "what": what,
            "stats_every": every if every in STATS_CHOICES else STATS_EVERY_S}


def validate(data, old=None):
    c = cfg({"wp_mesh": old or {}})
    c["map_offered"] = True                               # ab jetzt gilt die Auswahl, wie sie ist (auch ohne „map“)
    if "enabled" in data:
        c["enabled"] = bool(data["enabled"])
    if "what" in data:
        if not isinstance(data["what"], list) or any(x not in WHAT for x in data["what"]):
            raise ValueError("Unbekannte Auswahl")
        c["what"] = [x for x in WHAT if x in data["what"]]
    if "stats_every" in data:
        try:
            v = int(data["stats_every"])
        except (TypeError, ValueError):
            v = -1
        if v not in STATS_CHOICES:
            raise ValueError("Gerätewerte: 15 min, 1 h, 3 h, 6 h, 12 h, 1 Tag, 1 Woche oder 1 Monat")
        c["stats_every"] = v
    return c


def site(settings):
    """Zugang aus dem Webseiten-Upload: (url, user, app_password) oder None."""
    p = (settings or {}).get("publish") or {}
    url, user, pw = str(p.get("url") or "").rstrip("/"), str(p.get("user") or ""), str(p.get("app_password") or "")
    return (url, user, pw) if url and user and pw else None


def is_public(name, idx=None):
    """Öffentlich: Public (Platz 0) und #Kanäle – deren Schlüssel ergibt sich aus dem Namen, jeder kann mitlesen."""
    n = str(name or "").strip()
    return str(idx) == "0" or n.lower() == "public" or n.startswith("#")


def num(key):
    """„64b572467f1e…“ → Zahl der ersten 12 Zeichen (wie das Plugin „!hex“ liest), sonst None."""
    k = str(key or "").lower()[:12]
    return int(k, 16) if len(k) == 12 and re.fullmatch(r"[0-9a-f]{12}", k) else None


def _put(t, gw_key, kind, packet):
    gw = str(gw_key or "").lower()[:12]
    if num(gw) is None:
        return False
    packet = dict(packet, sender="!" + gw, timestamp=int(t))
    with _LOCK:
        if len(_Q) == _Q.maxlen:
            STATE["dropped"] += 1
        _SEQ[0] += 1
        _Q.append((_SEQ[0], t, f"meshcore/{kind}/!{gw}", packet))
    return True


def _secret(text):
    """Text ist ein geheimer Befehl des Antwortbots (meshbot.OWNER_COMMANDS, mit „!“ am Anfang)?"""
    try:
        import meshbot as MB
        return bool(MB.parse_owner(text))
    except Exception:
        return False


def on_event(kind, data, settings, me, now=None):
    """Ereignis aus bin/mesh.py einsortieren. me: {"key", "name"} des Companion-Nodes. Rückgabe: aufgenommen ja/nein."""
    me = me or {}
    me_key = str(me.get("key") or "")[:12]
    c = cfg(settings)
    if not c["enabled"] or not site(settings):
        return False
    t = now or time.time()
    w = set(c["what"])
    d = data or {}
    if kind in ("msg", "sent") and _secret(d.get("text")):          # geheimer Befehl (1.8.260): nicht auf die Webseite
        return False
    if kind == "msg" and "public" in w and d.get("kind") == "chan" and not d.get("private") and is_public(d.get("channel_name"), d.get("channel")):
        rx = d.get("rx") or {}
        p = {"to": BROADCAST, "type": "text", "channel": d.get("channel_name") or "",
             "payload": {"text": f"{d.get('sender') or '?'}: {d.get('text') or ''}"[:500]},
             "rxSnr": rx.get("snr", d.get("snr")), "rxRssi": rx.get("rssi"), "hops_away": rx.get("hops", d.get("hops"))}
        return _put(t, me_key, "text", {k: v for k, v in p.items() if v is not None})
    if kind == "sent" and "own" in w and d.get("kind") == "chan" and not d.get("private") and is_public(d.get("channel_name"), d.get("channel")):
        p = {"from": num(me_key), "to": BROADCAST, "type": "text", "channel": d.get("channel_name") or "",
             "payload": {"text": str(d.get("text") or "")[:500]}}
        return _put(t, me_key, "text", {k: v for k, v in p.items() if v is not None})
    if kind == "advert_sent" and "own" in w:
        return _put(t, me_key, "nodeinfo", {"from": num(me_key), "to": BROADCAST, "type": "nodeinfo",
                                            "payload": {"longname": me.get("name") or "", "role": "Companion",
                                                        "flood": bool(d.get("flood"))}})
    if kind == "advert" and "adverts" in w and num(d.get("key")) is not None:
        base = {"from": num(d["key"]), "to": BROADCAST, "rxSnr": d.get("snr"), "rxRssi": d.get("rssi"),
                "hops_away": d.get("hops")}
        base = {k: v for k, v in base.items() if v is not None}
        ok = _put(t, me_key, "nodeinfo", dict(base, type="nodeinfo",
                                              payload={"longname": d.get("name") or "", "role": ROLE.get(d.get("type"), "")}))
        if d.get("lat") is not None and d.get("lon") is not None:
            _put(t, me_key, "position", dict(base, type="position",
                                             payload={"latitude_i": round(d["lat"] * 1e7), "longitude_i": round(d["lon"] * 1e7)}))
        return ok
    if kind in ("self_stats", "server_stats") and "servers" in w and num(d.get("key")) is not None:
        k = d["key"][:12]
        _stats_load()
        if t - _STATS_T.get(k, 0) < c["stats_every"]:
            return False
        m = {}
        mv = d.get("battery_mv")
        if mv:
            m["voltage"] = round(mv / 1000, 2)
        up = d.get("uptime_s", d.get("uptime_secs"))
        if up is not None:
            m["uptime_seconds"] = int(up)
        for a, b in (("noise_floor", "noise_floor_dbm"), ("recv", "packets_received"), ("sent", "packets_sent"),
                     ("tx_air_s", "airtime_tx_s"), ("tx_air_secs", "airtime_tx_s"), ("rx_air_s", "airtime_rx_s"),
                     ("rx_air_secs", "airtime_rx_s"), ("recv_errors", "receive_errors")):
            if d.get(a) is not None:
                m[b] = d[a]
        if not m:
            return False
        _STATS_T[k] = t
        _stats_save()
        return _put(t, k, "telemetry", {"from": num(k), "to": BROADCAST, "type": "telemetry", "payload": m})
    return False


def pending():
    with _LOCK:
        return len(_Q)


def _request(site_, path, body=None, timeout=30, route=ROUTE):
    url, user, pw = site_
    tok = base64.b64encode(f"{user}:{pw}".encode()).decode()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url + route + path, data=data, method="POST" if data is not None else "GET",
                                 headers={"Authorization": "Basic " + tok, "User-Agent": UA,
                                          **({"Content-Type": "application/json"} if data is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        hint = {401: "Benutzer oder Anwendungspasswort falsch",
                403: "dieser WordPress-Benutzer darf nicht liefern – Plugin „DO1GMT LoRa Monitor“ ab 0.10.1 "
                     "einspielen (nimmt die Rolle „SSTV-Melder“) oder einem Benutzer mit „Beiträge veröffentlichen“",
                409: "die Quelle „Hesperos DX“ ist im Plugin ausgeschaltet",
                404: ("Plugin „DO1GMT Mesh Map“ ab 6.0.0" if route == MAP_ROUTE else "Plugin „DO1GMT LoRa Monitor“ ab 0.10.0")
                     + " nicht gefunden – hochgeladen und aktiviert?"}.get(e.code)
        raise RuntimeError(f"HTTP {e.code}: {hint or e.reason}")
    except urllib.error.URLError as e:
        raise ConnectionError(f"Webseite nicht erreichbar ({e.reason})")
    except (TimeoutError, socket.timeout):
        raise ConnectionError("Webseite antwortet nicht (Zeitüberschreitung)")


def ping(settings, route=ROUTE):
    s = site(settings)
    if not s:
        raise ValueError("Erst unter Einstellungen → Dienste & Teilen → Webseite (WordPress) Adresse, Benutzer und "
                         "Anwendungspasswort eintragen")
    return _request(s, "/ping", timeout=20, route=route)


def flush_map(settings, nodes_fn, station="Hesperos DX", now=None, log=None, force=False):
    """Alle 15 min die Node-Liste an die Mesh Map. nodes_fn(days) liefert die Nodes (bin/mesh.py map_nodes).
    Rückgabe: Zahl geschickt (0 = nicht dran, aus oder Fehler)."""
    now = now or time.time()
    c = cfg(settings)
    s = site(settings)
    if not (c["enabled"] and "map" in c["what"] and s):
        return 0
    if not force and now - (MAP_STATE["last_try"] or 0) < MAP_EVERY_S:
        return 0
    MAP_STATE["last_try"] = now
    nodes = nodes_fn(MAP_DAYS) or []
    try:
        _request(s, "/nodes", {"source": station[:60], "nodes": nodes[:2000]}, route=MAP_ROUTE)
    except (ConnectionError, RuntimeError) as e:
        if MAP_STATE["error"] != str(e) and log:
            log("WARN", "mesh", "wp_map_failed", error=str(e)[:200])
        MAP_STATE["error"] = str(e)
        return 0
    MAP_STATE.update(last_ok=now, error=None, nodes=len(nodes))
    if log:
        log("DEBUG", "mesh", "wp_map_sent", nodes=len(nodes))
    return len(nodes)


def flush(settings, station="Hesperos DX", now=None, log=None):
    """Einmal pro Minute: Gesammeltes schicken. Älteres als 1 h wird verworfen. Rückgabe: Zahl geschickt."""
    now = now or time.time()
    with _LOCK:
        while _Q and now - _Q[0][1] > KEEP_S:
            _Q.popleft()
            STATE["dropped"] += 1
        batch = list(_Q)[:BATCH]
    if not batch:
        return 0
    s = site(settings)
    if not s or not cfg(settings)["enabled"]:
        return 0
    STATE["last_try"] = now
    body = {"source": station[:60], "packets": [{"topic": tp, "payload": p, "time": int(t)} for _, t, tp, p in batch]}
    try:
        r = _request(s, "/ingest", body)
    except (ConnectionError, RuntimeError) as e:
        if STATE["error"] != str(e) and log:
            log("WARN", "mesh", "wp_mesh_failed", error=str(e)[:200])
        STATE["error"] = str(e)
        return 0
    last = batch[-1][0]
    with _LOCK:
        while _Q and _Q[0][0] <= last:                # nur Geschicktes weg – Neues kam evtl. dazu
            _Q.popleft()
    STATE.update(last_ok=now, error=None, sent_total=STATE["sent_total"] + len(batch))
    if log:
        log("DEBUG", "mesh", "wp_mesh_sent", packets=len(batch), saved=r.get("saved"))
    return len(batch)


def status():
    return dict(STATE, pending=pending(), map=dict(MAP_STATE))
