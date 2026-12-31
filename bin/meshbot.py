#!/usr/bin/env python3
"""MeshCore-Antwortbot (1.8.100): beantwortet kurze Befehle über den vorhandenen Companion-Node.

Befehle (deutsch und englisch, Groß-/Kleinschreibung egal, nur am Anfang der Nachricht):
  !ping, !test            pong – und wie der Pi die Nachricht gehört hat: SNR, RSSI, Sprünge samt Repeatern, Wegart,
                          Laufzeit, Empfangszeit (1.8.103)
  !status                 was der Pi gerade treibt (Live/Dauerwache mit Frequenz und Dekoder, Scan mit Band, Überflug),
                          heute Bilder/Treffer/Rufzeichen, nächster Scan und Überflug, Temperatur (1.8.202)
  !sat, !pass             die nächsten 3 Überflüge
  !wetter, !wx            Funkwetter (afu.tools, wenn eingeschaltet)
  !dx                     zuletzt gehörte DX-Stationen (andere Länder), Neues fürs Logbuch zuerst
  !hilfe, !help           Kurzinfo: Name, Locator, Sendedaten, was !ping liefert, eingeschaltete Befehle –
                          auch „help“, „hilfe“, „info“ oder „?“ allein (ohne !)

Geheime Befehle nur für den Besitzer (1.8.222, siehe owner_* weiter unten): !mesh, !tstmsg, !smah, !smar, !nolimit,
!cmds – nur per Direktnachricht von einem eingetragenen Node, nie in der Hilfe, Fremde bekommen keine Antwort.

Wo: nur auf Direktnachrichten („dm“) oder zusätzlich in gewählten Kanälen („dm_channel“, bis 8; Antwort immer im
Kanal der Anfrage, nie in Public – 1.8.112). Die Hilfe darf zwei Nachrichten brauchen, alles andere bleibt eine. Einstellungen unter mesh_bot in config/web_settings.json, im Dashboard Empfang → MeshCore → Antwortbot.

Rücksicht aufs Funknetz (1.8.152): je Absender und Befehl höchstens 5 Antworten pro Stunde (mindestens 60 s Abstand),
alle zusammen höchstens 10/20/30/60 pro Stunde (wählbar); der Testbetrieb hebt beides 1 h lang auf. Wer dreimal in
10 min über seiner Grenze fragt, wird gesperrt: 1 h, 3 h, 6 h, 12 h, 24 h, 1 Woche, dann dauerhaft; 30 Tage ohne
Sperre setzen die Stufe zurück. Antworten passen in eine Nachricht (bei Kanälen samt Name davor). Eigene Nachrichten, Room-Server-
Beiträge und Nachrichten ohne Befehl werden nie beantwortet. Die Antworttexte baut answer() aus Daten, die der
Webserver übergibt (providers) – so bleibt dieses Modul ohne Netz und ohne Datenbank testbar.
"""
import json
import os
import re
import threading
import time
from pathlib import Path

COMMANDS = ("ping", "status", "sat", "wx", "dx")
ALIASES = {"ping": "ping", "test": "ping", "status": "status", "sat": "sat", "pass": "sat", "passes": "sat",
           "überflug": "sat", "ueberflug": "sat", "wetter": "wx", "wx": "wx", "funkwetter": "wx", "dx": "dx",
           "hilfe": "help", "help": "help", "?": "help"}
WHERE = ("dm", "dm_channel")
PER_SENDER_S = 60                            # Mindestabstand je Absender und Befehl
PER_CMD_HOUR = 5                             # je Absender und Befehl höchstens 5 Antworten pro Stunde (1.8.152)
CAPS = (10, 20, 30, 60)                      # alle Antworten zusammen pro Stunde, im Dashboard wählbar
CAP_DEFAULT = 20
TEST_S = 3600                                # Testbetrieb: 1 h ohne Grenzen, schaltet sich selbst zurück
STRIKES_N, STRIKES_S = 3, 600                # dreimal über der Grenze in 10 min → gesperrt
BLOCK_STEPS = (3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400, 7 * 86400, None)    # None = dauerhaft
CLEAN_S = 30 * 86400                         # 30 Tage ohne Sperre: Stufe beginnt wieder bei 1 h
BLOCKS = Path(__file__).resolve().parent.parent / "data" / "meshbot_blocks.json"
_LOCK = threading.Lock()
_seen = {}                                   # (Absender, Befehl) → Zeiten der Antworten der letzten Stunde
_sent = []                                   # Zeiten aller Antworten der letzten Stunde (Grenze fürs ganze Netz)
_strikes = {}                                # Absender → Zeiten, zu denen er über der Grenze fragte
_blocks = None                               # Absender → {"name", "level", "until", "since", "last"} (Datei BLOCKS)


MAX_CHANNELS = 8
TRANSIT_MAX_S = 5                 # plausible Laufzeit je Abschnitt (direkt bzw. je Repeater)
LANGS = ("auto", "de", "en")      # Sprache der Antworten: wie das Dashboard, Deutsch, Englisch (1.8.114)


def is_public(name):
    """Der allgemeine Kanal „Public“ ist für den Bot tabu (1.8.112) – dort lesen alle mit, Antworten wären Lärm."""
    return str(name or "").strip().lstrip("#").lower() == "public"


def _chan_list(v):
    out = []
    for x in v if isinstance(v, list) else []:
        n = str(x or "").strip()[:31]
        if n and "\n" not in n and not is_public(n) and n.lower() not in [y.lower() for y in out]:
            out.append(n)
    return out[:MAX_CHANNELS]


def cfg(settings):
    c = (settings or {}).get("mesh_bot") if isinstance((settings or {}).get("mesh_bot"), dict) else {}
    cmds = [x for x in (c.get("commands") if isinstance(c.get("commands"), list) else list(COMMANDS)) if x in COMMANDS]
    # bis 1.8.111 ein Kanal („channel“), seither mehrere („channels“)
    chans = _chan_list(c.get("channels") if isinstance(c.get("channels"), list) else [c.get("channel")])
    return {"enabled": bool(c.get("enabled")), "where": c.get("where") if c.get("where") in WHERE else "dm",
            "channels": chans, "commands": cmds, "lang": c.get("lang") if c.get("lang") in LANGS else "auto",
            "bare": bool(c.get("bare")),             # Befehle auch ohne „!“ (1.8.150), Vorgabe aus
            "cap": int(c["cap"]) if str(c.get("cap")) in [str(x) for x in CAPS] else CAP_DEFAULT,   # 1.8.152
            "test_until": float(c.get("test_until") or 0), "owner": owner_cfg(c.get("owner"))}


def is_en(c, settings):
    """Antworten auf Englisch? Eigene Einstellung des Bots, sonst die Sprache des Dashboards."""
    return c.get("lang") == "en" or (c.get("lang") in (None, "auto") and (settings or {}).get("ui_lang") == "en")


def validate(data, old=None):
    """Eingaben aus dem Dashboard prüfen (feste Auswahl). Rückgabe der neue Bereich mesh_bot."""
    c = cfg({"mesh_bot": old or {}})
    if "enabled" in data:
        c["enabled"] = bool(data["enabled"])
    if "where" in data:
        if data["where"] not in WHERE:
            raise ValueError("Wo: nur Direktnachrichten oder Direktnachrichten und ein Kanal")
        c["where"] = data["where"]
    if "channels" in data:
        raw = data.get("channels")
        if not isinstance(raw, list) or len(raw) > MAX_CHANNELS:
            raise ValueError(f"Kanäle: höchstens {MAX_CHANNELS}")
        for ch in raw:
            ch = str(ch or "").strip()
            if len(ch) > 31 or "\n" in ch:
                raise ValueError("Kanalname zu lang")
            if is_public(ch):
                raise ValueError("Im Kanal Public antwortet der Bot nicht")
        c["channels"] = _chan_list(raw)
    if "bare" in data:
        c["bare"] = bool(data["bare"])
    if "cap" in data:
        if str(data["cap"]) not in [str(x) for x in CAPS]:
            raise ValueError("Antworten pro Stunde: 10, 20, 30 oder 60")
        c["cap"] = int(data["cap"])
    if "test" in data:                                   # Testbetrieb an (1 h) / aus
        c["test_until"] = time.time() + TEST_S if data["test"] else 0
    if "lang" in data:
        if data["lang"] not in LANGS:
            raise ValueError("Sprache: wie Dashboard, Deutsch oder Englisch")
        c["lang"] = data["lang"]
    if "commands" in data:
        if not isinstance(data["commands"], list) or any(x not in COMMANDS for x in data["commands"]):
            raise ValueError("Unbekannter Befehl")
        c["commands"] = [x for x in COMMANDS if x in data["commands"]]
    c["owner"] = owner_validate(data, c["owner"])
    return c


HELP_WORDS = ("help", "hilfe", "info", "?")


def parse(text, bare=False):
    """Befehl am Anfang der Nachricht („!ping“, „!WX bitte“) → Name aus COMMANDS bzw. „help“, sonst None. Steht nur
    „help“, „hilfe“, „info“ oder „?“ in der Nachricht (ohne !), gilt das auch als Hilfe (1.8.103).
    bare (1.8.150, im Dashboard einschaltbar): auch ohne „!“ – aber nur, wenn die Nachricht aus dem Befehlswort allein
    besteht („ping“, „Status?“), damit normale Sätze wie „ping mich mal an“ keine Antwort auslösen."""
    t = str(text or "").strip()
    if t.lower().rstrip("!.") in HELP_WORDS or t == "?":
        return "help"
    m = re.match(r"^\s*!([^\s!]{1,12})", t)
    if m:
        return ALIASES.get(m.group(1).lower())
    if bare:
        w = t.lower().rstrip("!.?")
        if re.fullmatch(r"[^\s!]{1,12}", w):
            return ALIASES.get(w)
    return None


def applies(msg, c, channels):
    """Soll diese Nachricht beantwortet werden? Rückgabe (Befehl, Ziel) oder None. Ziel: {"to": key} oder {"channel": idx}."""
    if not c["enabled"] or msg.get("outgoing"):
        return None
    cmd = parse(msg.get("text"), c.get("bare"))
    if not cmd or (cmd != "help" and cmd not in c["commands"]):
        return None
    if msg.get("kind") == "dm" and msg.get("sender_key"):
        return cmd, {"to": msg["sender_key"]}
    if msg.get("kind") == "chan" and c["where"] == "dm_channel" and c["channels"]:
        idx = msg.get("channel")
        name = (channels or {}).get(str(idx)) or (channels or {}).get(idx)
        # Antwort nur in dem Kanal, in dem gefragt wurde – und nie in Public (Name oder Platz 0)
        if not name or is_public(name) or str(idx) == "0":
            return None
        if name.lower().lstrip("#") in [x.lower().lstrip("#") for x in c["channels"]]:
            return cmd, {"channel": idx}
    return None


def _load_blocks():
    global _blocks
    if _blocks is None:
        try:
            d = json.loads(BLOCKS.read_text(encoding="utf-8"))
            _blocks = {str(k): v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            _blocks = {}
    return _blocks


def _save_blocks():
    """Nur bei einer Änderung schreiben (Sperre, Freischalten, Aufräumen) – schont die SD-Karte."""
    try:
        BLOCKS.parent.mkdir(parents=True, exist_ok=True)
        tmp = BLOCKS.with_suffix(".tmp")
        tmp.write_text(json.dumps(_blocks, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, BLOCKS)
    except OSError:
        pass


def blocked(sender, now=None):
    """Gesperrt? Rückgabe der Eintrag oder None. Abgelaufene Sperren bleiben als Stufe gemerkt (für die nächste),
    nach 30 Tagen ohne neue Sperre werden sie vergessen."""
    now = now or time.time()
    with _LOCK:
        b = _load_blocks()
        gone = [k for k, v in b.items() if v.get("until") is not None and now - float(v.get("last") or 0) > CLEAN_S]
        for k in gone:
            b.pop(k, None)
        if gone:
            _save_blocks()
        e = b.get(sender)
        if e and (e.get("until") is None or now < float(e["until"])):
            return dict(e)
    return None


def blocks_list(now=None):
    """Für das Dashboard: gerade gesperrte Absender (Schlüssel, Name, Stufe, bis)."""
    now = now or time.time()
    with _LOCK:
        b = _load_blocks()
        out = [{"key": k, "name": v.get("name") or "?", "level": int(v.get("level") or 1), "until": v.get("until"),
                "since": v.get("since")} for k, v in b.items() if v.get("until") is None or now < float(v["until"])]
    return sorted(out, key=lambda x: -(x.get("since") or 0))


def unblock(sender):
    """Von Hand freischalten: Sperre und Stufe vergessen. True, wenn es eine gab."""
    with _LOCK:
        b = _load_blocks()
        had = b.pop(str(sender), None) is not None
        if had:
            _save_blocks()
    return had


def _strike(sender, name, now):
    """Über der Grenze gefragt: mitzählen; dreimal in 10 min → sperren (Stufe 1 h, 3 h, … dauerhaft).
    Rückgabe der neue Sperr-Eintrag oder None. Aufruf unter _LOCK."""
    st = [x for x in _strikes.get(sender, []) if now - x < STRIKES_S] + [now]
    _strikes[sender] = st
    if len(st) < STRIKES_N:
        return None
    _strikes.pop(sender, None)
    b = _load_blocks()
    old = b.get(sender) or {}
    level = min(len(BLOCK_STEPS), int(old.get("level") or 0) + 1)
    dur = BLOCK_STEPS[level - 1]
    e = {"name": name or old.get("name") or "?", "level": level, "until": None if dur is None else now + dur,
         "since": now, "last": now}
    b[sender] = e
    _save_blocks()
    return dict(e)


def check(sender, cmd, c=None, now=None, name=""):
    """Rücksicht aufs Netz (1.8.152): None = antworten (und die Antwort merken), sonst der Grund:
    "blocked" (gesperrt), "gap" (keine 60 s seit der letzten Antwort auf diesen Befehl), "per_cmd" (schon 5 in der
    Stunde), "cap" (alle zusammen schon N in der Stunde). Im Testbetrieb gelten die Grenzen nicht. Wer dreimal in
    10 min über seiner Grenze fragt (gap/per_cmd), wird gesperrt – das Ergebnis ist dann ("blocked_now", Eintrag)."""
    now = now or time.time()
    c = c or {"cap": CAP_DEFAULT, "test_until": 0}
    if blocked(sender, now):
        return "blocked"
    test = float(c.get("test_until") or 0) > now
    with _LOCK:
        hist = [x for x in _seen.get((sender, cmd), []) if now - x < 3600]
        while _sent and now - _sent[0] >= 3600:
            _sent.pop(0)
        why = None
        if not test:
            if hist and now - hist[-1] < PER_SENDER_S:
                why = "gap"
            elif len(hist) >= PER_CMD_HOUR:
                why = "per_cmd"
            elif len(_sent) >= int(c.get("cap") or CAP_DEFAULT):
                why = "cap"
        if why in ("gap", "per_cmd"):
            e = _strike(sender, name, now)
            return ("blocked_now", e) if e else why
        if why:
            return why
        _seen[(sender, cmd)] = hist + [now]
        _sent.append(now)
        if len(_seen) > 500:                          # alte Einträge vergessen
            for k in [k for k, v in _seen.items() if not v or now - v[-1] > 3600]:
                _seen.pop(k, None)
    return None


def allowed(sender, cmd, now=None, c=None):
    """Kurzform von check(): True = antworten."""
    return check(sender, cmd, c, now) is None


def fit(text, limit):
    """Auf limit Bytes kürzen (UTF-8, an einer Wortgrenze, mit „…“). Besteht die Antwort aus Teilen „ · “, fallen
    hinten ganze Teile weg (1.8.202) – das Wichtigste steht vorn, und kein Teil endet halb."""
    text = " ".join(str(text).split())
    if len(text.encode("utf-8")) <= limit:
        return text
    parts = text.split(" · ")
    if len(parts) > 1 and len(parts[0].encode("utf-8")) <= limit:
        out = parts[0]
        for x in parts[1:]:
            if len((out + " · " + x).encode("utf-8")) > limit:
                break
            out += " · " + x
        return out
    cut = text.encode("utf-8")[:limit - 3].decode("utf-8", "ignore")
    cut = cut.rsplit(" ", 1)[0] if " " in cut[-20:] else cut
    return cut.rstrip(" ·,;") + "…"


def split(text, limit, max_parts=2):
    """Lange Antwort an den Trennern „ · “ auf höchstens max_parts Nachrichten verteilen (je ≤ limit Bytes);
    was dann noch übrig ist, wird gekürzt. Eine kurze Antwort bleibt eine Nachricht."""
    text = " ".join(str(text).split())
    if len(text.encode("utf-8")) <= limit:
        return [text]
    out, cur = [], ""
    for piece in text.split(" · "):
        cand = piece if not cur else cur + " · " + piece
        if len(cand.encode("utf-8")) <= limit or not cur:
            cur = cand
        else:
            out.append(cur)
            cur = piece
            if len(out) == max_parts - 1:
                break
    rest = text[len(" · ".join(out)):].lstrip(" ·") if out else text
    out.append(fit(rest, limit))
    return [fit(x, limit) for x in out[:max_parts]]


def _hm(t):
    return time.strftime("%H:%M", time.gmtime(t)) + "z"


def mention(text, sender):
    """Antwort im Kanal als Antwort an den Absender (1.8.162): vorn „@[Name] “ – so markieren auch die MeshCore-Apps
    eine Antwort (der Erwähnte bekommt sie hervorgehoben). Das „pong Name“ des Signalberichts fällt dann weg, der
    Platz bleibt für den Bericht. Ohne bekannten Namen bleibt der Text, wie er ist."""
    name = str(sender or "").strip()
    if not name or name.startswith("?") or any(c in name for c in "[]"):
        return text
    first, sep, rest = text.partition(" · ")
    if first.split(" ")[0] == "pong" and sep:
        text = rest
    return f"@[{name}] {text}"


def way(msg):
    """(Sprünge, feste Route) einer Anfrage. Auf fester Route (route „direct“) streicht sich jeder Repeater beim Weiterleiten aus
    dem Weg – am Ziel ist die Liste leer, auch wenn drei dazwischen waren. Die Zahl ist dann unbekannt, nicht 0 (1.8.303)."""
    rx = msg.get("rx") or {}
    if rx.get("route") == "direct":
        return None, True
    h = rx.get("hops") if rx else msg.get("hops")
    return h, h is None and msg.get("kind") == "dm" and rx.get("route") != "flood"


def ping_text(msg, p, en=False, now=None, grid="", km=None):
    """Signalbericht (1.8.103, 1.8.153 gekürzt): SNR, RSSI, Entfernung zum Absender (oder „Position fehlt“), Zahl der
    Sprünge (ohne die Repeater-Kette), Locator des Pi, Wegart, Laufzeit, Empfangszeit. Das Wichtigste zuerst –
    fit() kürzt hinten."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    num = (lambda v: f"{v:+.1f}") if en else (lambda v: f"{v:+.1f}".replace(".", ","))
    now = now or time.time()
    rx = msg.get("rx") or {}
    parts = ["pong" + (f" {msg['sender']}" if msg.get("sender") and not str(msg["sender"]).startswith("?") else "")]
    snr = rx.get("snr") if rx.get("snr") is not None else msg.get("snr")
    if snr is not None:
        parts.append(f"SNR {num(snr)} dB")
    if rx.get("rssi") is not None:
        parts.append(f"RSSI {rx['rssi']} dBm")
    # Entfernung gleich nach dem Signal (1.8.153: das Wichtigste nach vorn) – oder der Hinweis, dass der Node des
    # Absenders keine Position ankündigt
    d = km if isinstance(km, dict) else ({"km": km} if km is not None else {})
    if d.get("km") is not None:
        x = d.get("km_exact")                     # unter 1 km in m, sonst km mit 1 Stelle (1.8.182/1.8.183)
        if x is None:
            dist = f"{d['km']} km"
        elif x < 1:
            dist = f"{round(x * 1000)} m"
        else:
            dist = f"{x:.1f} km" if en else f"{x:.1f} km".replace(".", ",")
        parts.append(T(f"{dist} entfernt", f"{dist} away"))
    elif d.get("missing"):
        parts.append(T("km ? (deine Position fehlt)", "km ? (no position from you)"))
    elif d.get("unknown"):                                 # 1.8.195: kein Advert unter dem Namen gehört
        parts.append(T("km ? (kein Advert von dir)", "km ? (no advert from you)"))
    # Sprünge nur als Zahl (1.8.153): die Kette der Repeater wurde zu lang, das Gerät schnitt den Rest ab
    hops, fixed = way(msg)
    if hops is not None:
        parts.append(T("direkt (ohne Repeater)", "direct (no repeater)") if hops == 0
                     else T(f"{hops} Sprünge", f"{hops} hops") if hops != 1 else T("1 Sprung", "1 hop"))
    elif fixed:
        parts.append(T("feste Route", "fixed route"))
    if grid:
        parts.append(T("Pi in ", "Pi at ") + grid)
    ts = msg.get("sender_ts")
    # Laufzeit = Uhr des Pi minus Zeitstempel des Absenders – stimmt nur, wenn beide Uhren gehen. Höchstens 5 s je
    # Abschnitt (direkt 5 s, jeder Repeater 5 s mehr) ist plausibel, mehr heißt: eine Uhr geht falsch – dann weglassen
    # statt Unsinn zu senden (1.8.114: „47 s unterwegs“ bei direkter Verbindung)
    if ts is not None and 0 <= now - ts <= TRANSIT_MAX_S * (1 + (hops or 0)):
        parts.append(T(f"{round(now - ts)} s unterwegs", f"{round(now - ts)} s in transit"))
    loc = p.get("local")                                   # Ortszeit des Pi (1.8.151), sonst UTC
    try:
        when = loc(now) if loc else _hm(now)
    except Exception:
        when = _hm(now)
    parts.append(T("empfangen ", "received ") + when)
    if rx.get("route") == "flood" and hops:                # Wegart zuletzt – fällt bei Platzmangel als Erstes weg
        parts.append("Flood")
    return " · ".join(parts)


def advert_text(a, home=None, via=None, region="", en=False):
    """Alles, was in einem Advert stand, lesbar für die Benachrichtigung (1.8.300): Name, Art, Uhrzeit des Nodes, Position mit
    Locator, Entfernung und Kartenlink, Zusatzfelder, Schlüssel – danach, wie es ankam: Zeit, Signal, Weg, Region.
    a = mesh.last_advert, home = eigener Standort (Breite, Länge, Quelle), via = Namen der Repeater, region "" = ohne,
    None = unbekannt."""
    import math
    import stations as ST
    from satellites import COMPASS
    T = (lambda de, e: e) if en else (lambda de, e: de)
    dec = (lambda s: s) if en else (lambda s: s.replace(".", ","))
    clock = lambda t: time.strftime("%Y-%m-%d %H:%M:%S" if en else "%d.%m.%Y %H:%M:%S", time.localtime(t))
    typ = {1: "Companion", 2: "Repeater", 3: T("Room-Server", "Room server"), 4: "Sensor"}.get(a.get("type"), str(a.get("type")))
    out = [T("📡 Das hat der Node geschickt", "📡 What the node sent"), "Name: " + (a.get("name") or T("nicht mitgeschickt", "not sent")),
           T("Art: ", "Type: ") + typ]
    late = round(a["t"] - a["adv_ts"])
    if abs(late) <= 5 * (1 + (a.get("hops") or 0)):               # Laufzeit übers Mesh oder kleine Abweichung
        diff = T("Uhr geht richtig", "clock is right")
    else:
        n = abs(late)
        d = f"{n} s" if n < 120 else f"{round(n / 60)} min" if n < 7200 else f"{round(n / 3600)} h" if n < 172800 else T(f"{round(n / 86400)} Tage", f"{round(n / 86400)} days")
        diff = T(f"Uhr geht {d} {'nach' if late > 0 else 'vor'}", f"clock is {d} {'slow' if late > 0 else 'fast'}")
    out.append(T("Uhrzeit: ", "Time: ") + f"{clock(a['adv_ts'])} ({diff})")
    la, lo = a.get("lat"), a.get("lon")
    if la is None or lo is None:
        out.append(T("Position: nicht mitgeschickt", "Position: not sent"))
    else:
        g = ST.latlon_to_grid(la, lo)
        out.append("Position: " + dec(f"{abs(la):.5f}") + "° " + ("N" if la >= 0 else "S") + " · " + dec(f"{abs(lo):.5f}") + "° " + (T("O", "E") if lo >= 0 else "W"))
        out.append("Locator: " + g[:4] + g[4:6].lower())
        if home:
            p1, p2, dl = math.radians(home[0]), math.radians(la), math.radians(lo - home[1])
            km = 6371 * math.acos(max(-1.0, min(1.0, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl))))
            b = math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) % 360
            way = COMPASS[int((b + 11.25) // 22.5) % 16]
            if len(home) > 2 and home[2] == "grid":                # nur die Mitte des Locator-Felds bekannt
                dist = T("rund ", "about ") + f"{max(1, round(km))} km"
            else:
                dist = f"{round(km * 1000)} m" if km < 1 else dec(f"{km:.1f}") + " km"
            out.append(T("Entfernung: ", "Distance: ") + dist + (T(" Richtung ", " towards ") + (way.replace("O", "E") if en else way) if km >= 0.05 else ""))
        out.append(T("Karte: ", "Map: ") + f"https://www.openstreetmap.org/?mlat={la:.5f}&mlon={lo:.5f}#map=15/{la:.5f}/{lo:.5f}")
    if a.get("extra"):
        out.append(T("Zusatzfelder: ", "Extra fields: ") + ", ".join(f"0x{x:04X}" for x in a["extra"]))
    out.append(T("Schlüssel: ", "Key: ") + a["key"])
    num = (lambda v: f"{v:+.1f}") if en else (lambda v: f"{v:+.1f}".replace(".", ",").replace("-", "−"))
    out += ["", T("📶 So kam es hier an", "📶 How it arrived here"), T("Empfangen: ", "Received: ") + clock(a["t"])]
    sig = ([f"SNR {num(a['snr'])} dB"] if a.get("snr") is not None else []) + ([f"RSSI {a['rssi']} dBm".replace("-", "-" if en else "−")] if a.get("rssi") is not None else [])
    if sig:
        out.append("Signal: " + " · ".join(sig) + (T(" (vom letzten Repeater)", " (from the last repeater)") if a.get("hops") else ""))
    n = a.get("hops") or 0
    out.append(T("Weg: ", "Path: ") + (T("direkt, ohne Repeater", "direct, no repeater") if not n else
               (T("1 Sprung", "1 hop") if n == 1 else T(f"{n} Sprünge", f"{n} hops")) + T(" über ", " via ") + " › ".join(via or [h.upper() for h in a.get("path") or []])))
    out.append(T("Gesendet: ", "Sent: ") + (T("übers ganze Mesh (Flood)", "across the whole mesh (flood)") if a.get("route") == "flood" else T("nur an direkte Nachbarn", "to direct neighbours only")))
    if a.get("route") == "flood" or region != "":
        out.append("Region: " + (T("keine", "none") if region == "" else region if region else T("ja, aber der Name ist hier nicht bekannt", "yes, but its name is not known here")))
    return "\n".join(out)


def help_text(c, p, en=False):
    """Kurzinfo (1.8.103, gekürzt 1.8.111): Locator, Sendedaten, Befehle – ohne „Hesperos“ und ohne Node-Namen (beides
    zeigt die App schon als Absender), damit es in eine Nachricht passt und wenig Sendezeit braucht."""
    dec = (lambda v: f"{v:g}") if en else (lambda v: f"{v:g}".replace(".", ","))
    n = (p.get("node") or (lambda: {}))() or {}
    parts = []
    if p.get("grid"):
        parts.append(p["grid"])
    radio = []
    if n.get("freq_mhz"):
        radio.append(dec(round(n["freq_mhz"], 3)))
    if n.get("sf"):
        radio.append(f"SF{n['sf']}")
    if n.get("bw_khz"):
        radio.append(f"BW{dec(n['bw_khz'])}")
    if n.get("cr"):
        radio.append(f"CR{n['cr']}")
    if n.get("tx_power") is not None:
        radio.append(f"{n['tx_power']}dBm")
    if radio:
        parts.append(" ".join(radio))
    names = {"ping": "!ping", "status": "!status", "sat": "!sat", "wx": "!wx" if en else "!wetter", "dx": "!dx"}
    cmds = [names[x] for x in c["commands"]]
    if cmds:
        parts.append(" ".join(cmds))
    if "ping" in c["commands"]:
        parts.append("!ping = SNR/RSSI/" + ("path/km" if en else "Weg/km"))
    return " · ".join(parts)


def hops_text(msg, en=False):
    """„direkt“ / „2 Hops“ / „feste Route“ – wie weit die Anfrage kam (1.8.111), oder ""."""
    h, _ = way(msg)
    if (msg.get("rx") or {}).get("route") == "direct":
        return "fixed route" if en else "feste Route"
    if h is None:
        return ""
    return ("direct" if en else "direkt") if h == 0 else f"{h} Hop" + ("" if h == 1 else "s")


DECODERS = {"ft8": "FT8", "ft4": "FT4", "packet": "APRS", "pocsag": "POCSAG", "cw": "CW", "rtty": "RTTY", "sstv": "SSTV",
            "navtex": "NAVTEX"}


def _mhz(hz, en):
    """14230000 → „14,230“, 439987500 → „439,9875“ (mindestens 3 Nachkommastellen)."""
    t = f"{hz / 1e6:.4f}"
    t = t[:-1] if t.endswith("0") else t
    return t if en else t.replace(".", ",")


def status_text(msg, p, en=False, now=None):
    """!status (1.8.202): was der Pi gerade treibt – das Wichtigste vorn, weil eine Nachricht höchstens 150 Byte hat
    (fit schneidet ganze Teile hinten ab): gerade (Live/Dauerwache mit Frequenz, Betriebsart, Dekoder; Scan mit Band
    und Fortschritt; Überflug mit Satellit und Ende), heute (SSTV-Bilder, Scan-Treffer, gehörte Rufzeichen), nächster
    Scan (nur wenn weder Scan noch Live läuft), nächster Überflug, Temperatur des Pi, zuletzt die Sprünge der Anfrage.
    In Ruhe („Bereit“) steht, was als Nächstes kommt, vor dem Heute."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    now = now or time.time()
    s = p["status"]() or {}
    act, lv, sc, ps = s.get("activity"), s.get("live") or {}, s.get("scan") or {}, s.get("pass") or {}
    if act == "sat":
        cur = (T("Überflug ", "pass ") + (ps.get("name") or "?") + (T(" bis ", " until ") + _hm(ps["los"]) if ps.get("los") else "")
               + (f", {ps['decoder']}" if ps.get("decoder") else ""))
    elif act == "live" and lv.get("freq_hz"):
        dec = lv.get("decoder")
        dec = DECODERS.get(dec) or (T("Wetterfax", "weather fax") if dec == "wefax" else dec)
        cur = ((T("Dauerwache ", "continuous watch ") if lv.get("watch") else "Live ")
               + f"{_mhz(lv['freq_hz'], en)} {str(lv.get('mode') or '').upper()}".rstrip() + (f", {dec}" if dec else ""))
    elif act == "live":
        cur = T("Live-Empfang", "Live")
    elif act == "scan":
        cur = (T("Scan ", "scan ") + (f"{sc['band']} " if sc["band"] != "Scan" else "") + f"({sc['done']}/{sc['total']})"
               if sc.get("band")
               else T("Scan: Auswertung", "scan: analysing") if sc.get("phase") in ("analyze", "fm", "decode", "rds", "ft8decode")
               else T("Scan läuft", "scanning"))
    else:
        cur = T("Bereit", "Ready")
    td = s.get("today") or {}
    n = lambda k, one, many: f"{td[k]} {one if td[k] == 1 else many}"
    today = [x for x in (n("sstv", T("Bild", "picture"), T("Bilder", "pictures")) if td.get("sstv") else "",
                         n("hits", T("Treffer", "hit"), T("Treffer", "hits")) if td.get("hits") else "",
                         n("calls", T("Rufz.", "call"), T("Rufz.", "calls")) if td.get("calls") else "") if x]
    today = [T("heute ", "today ") + ", ".join(today)] if today else []
    nxt = []
    if s.get("next_scan") and act in ("idle", "sat") and s["next_scan"] > now - 60:   # während Scan/Live nicht
        nxt.append(T("nächster Scan ", "next scan ") + _hm(s["next_scan"]))
    ps1 = next((x for x in (p["passes"](3) or []) if x.get("aos", 0) > now), None)
    if ps1:
        nxt.append(T("Überflug ", "pass ") + f"{ps1['name']} {_hm(ps1['aos'])} {round(ps1['max_el'])}°")
    out = [cur] + (nxt + today if act == "idle" else today + nxt)   # in Ruhe zählt zuerst, was als Nächstes kommt
    if s.get("temp_c") is not None:
        out.append(f"Pi {round(s['temp_c'])}°C")
    if hops_text(msg, en):
        out.append(hops_text(msg, en))
    return " · ".join(out)


def answer(cmd, msg, c, p, en=False):
    """Antworttext. p: providers (Funktionen des Webservers) – status(), passes(n), wx(), dx(n)."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    if cmd == "help":
        return help_text(c, p, en)
    if cmd == "ping":
        km = None
        try:
            if p.get("dist") and msg.get("sender_key"):
                km = p["dist"](msg["sender_key"])
            elif p.get("dist") and msg.get("kind") == "chan" and msg.get("sender"):   # Kanal: nur der Name (1.8.174)
                km = p["dist"](None, name=msg["sender"])
            d = km if isinstance(km, dict) else ({"km": km} if km is not None else {})
            msg["_dist"] = ("ok" if d.get("km") is not None else "keine Position" if d.get("missing")
                            else "kein Advert" if d.get("unknown") else "kein eigener Standort" if p.get("dist") else "aus")
        except Exception as e:                             # 1.8.195: Grund ins Protokoll statt still ohne Entfernung
            km = None
            msg["_dist"] = f"Fehler: {type(e).__name__}: {e}"[:160]
        return ping_text(msg, p, en, grid=p.get("grid") or "", km=km)
    if cmd == "status":
        return status_text(msg, p, en)
    if cmd == "sat":
        ps = p["passes"](3)
        if not ps:
            return T("Keine Überflüge in Sicht", "No passes ahead")
        return " · ".join(f"{x['name']} {_hm(x['aos'])} {round(x['max_el'])}°" for x in ps)
    if cmd == "wx":
        w = p["wx"]() or {}
        if not w.get("on") or not w.get("head"):
            return T("Funkwetter nicht eingeschaltet (afu.tools)", "Radio weather not switched on (afu.tools)")
        h = w["head"]
        out = []
        num = (lambda v: f"{v:g}") if en else (lambda v: f"{v:g}".replace(".", ","))
        for k, lab in (("sfi", "SFI"), ("kp", "Kp"), ("a", "A"), ("ssn", "SSN")):
            if h.get(k) is not None:
                out.append(f"{lab} {num(h[k])}")
        if h.get("muf_dl") is not None:
            out.append(f"MUF {num(h['muf_dl'])} MHz")
        if h.get("fof2_dl") is not None:                 # Grenzfrequenz senkrecht (NVIS), 1.8.113
            out.append(f"foF2 {num(h['fof2_dl'])} MHz")
        try:                                             # gemessen: auf welchen Bändern Hesperos in 1 h etwas hörte
            sp = (p.get("span") or (lambda: None))()
        except Exception:
            sp = None
        if sp:
            out.append(T("gehört ", "heard ") + (sp["low"] if sp["low"] == sp["high"] else f"{sp['low']}–{sp['high']}"))
        good = [b["band"] for b in w.get("bands") or [] if b.get("jetzt") == "gut"]
        if good:
            out.append(T("gut: ", "good: ") + ",".join(good))
        return " · ".join(out) or T("Funkwetter: keine Werte", "Radio weather: no values")
    if cmd == "dx":
        xs = p["dx"](8)
        if not xs:
            return T("Keine DX in den letzten 24 h", "No DX in the last 24 h")
        return "DX: " + " · ".join(f"{x['call']} {x['band']}" + (" *" if x.get("new") else "") for x in xs)
    return ""


def handle(msg, settings, channels, providers, send, log=None, limit_dm=150, limit_chan=150, me=""):
    """Eine empfangene Nachricht prüfen und ggf. antworten (im eigenen Faden aufrufen – send wartet auf den Node).
    Rückgabe der gesendete Text oder None."""
    c = cfg(settings)
    own = parse_owner(msg.get("text"))
    if own and c["owner"]["on"]:                          # geheime Befehle (1.8.222) – eigener Weg, eigene Regeln
        return owner_handle(own, msg, c, settings, providers, send, log, limit_dm)
    hit = applies(msg, c, channels)
    if not hit:
        return None
    cmd, target = hit
    sender = msg.get("sender_key") or msg.get("sender") or "?"
    name = None if msg.get("private") else msg.get("sender")
    why = check(sender, cmd, c, name=name or ("(privater Kanal)" if msg.get("private") else ""))   # privat: Name bleibt draußen
    if why == "blocked":                                 # gesperrt: still – sonst füllt ein Spammer das Protokoll
        return None
    if isinstance(why, tuple):                           # gerade gesperrt (1.8.152)
        e = why[1]
        if log:
            log("WARN", "mesh", "mesh_bot_blocked", sender=name, level=e["level"],
                until=None if e["until"] is None else time.strftime("%Y-%m-%d %H:%M", time.gmtime(e["until"])) + " UTC")
        return None
    if why:
        if log:
            log("INFO", "mesh", "mesh_bot_skipped", cmd=cmd, sender=name,
                why={"gap": "Ruhezeit", "per_cmd": "5 pro Stunde", "cap": "Grenze pro Stunde"}.get(why, why))
        return None
    en = is_en(c, settings)
    try:
        text = answer(cmd, msg, c, providers, en=en)
    except Exception as e:
        if log:
            log("WARN", "mesh", "mesh_bot_failed", cmd=cmd, error=f"{type(e).__name__}: {e}")
        return None
    if "to" not in target:
        text = mention(text, msg.get("sender"))
    limit = limit_dm if "to" in target else limit_chan - len(me.encode("utf-8")) - 2
    # Hilfe darf zwei Nachrichten brauchen; alles andere bleibt eine (hinten gekürzt – Wichtiges steht vorn)
    texts = split(text, limit) if cmd == "help" else [fit(text, limit)]
    r = {}
    for i, part in enumerate(texts):
        if i:
            time.sleep(2)                                # dem Netz Zeit lassen, Reihenfolge bleibt
        r = send(dict(target, text=part)) or {}
        if not r.get("ok"):
            break
    text = " / ".join(texts)
    if log:
        log("INFO" if r.get("ok") else "WARN", "mesh", "mesh_bot_reply" if r.get("ok") else "mesh_bot_failed",
            cmd=cmd, sender=None if msg.get("private") else msg.get("sender"),
            where="dm" if "to" in target else ("privat" if msg.get("private") else "channel"),
            **({"dist": msg["_dist"]} if msg.get("_dist") else {}),           # !ping: Entfernung oder warum nicht (1.8.195)
            **({} if r.get("ok") else {"error": r.get("error")}))
    return text if r.get("ok") else None



# ---------- geheime Befehle nur für den Besitzer (1.8.222) ----------
# Wer: eingetragene Nodes (Dashboard → Antwortbot → „Nur für dich“), erkannt am Schlüssel, nicht am Namen. Eine
# Direktnachricht entschlüsselt der Node nur mit dem Schlüssel, den er mit diesem Kontakt teilt – als Besitzer schreiben
# kann also nur, wer dessen privaten Schlüssel hat. Kanäle nie: dort ist der Absendername nur Text.
# Gemeldet wird nur der Anfang des Schlüssels (6 Byte): kennt der Pi zwei Nodes mit demselben Anfang, gibt es keine
# geheimen Befehle (owner_auth). Gegen erneut gesendete (mitgeschnittene) Nachrichten: jede Sendezeit muss neuer sein als
# die letzte angenommene (gespeichert), und bei gestellter Uhr des Pi höchstens 10 min von ihr abweichen.
# Fremde bekommen keine Antwort (wie bei einem unbekannten Befehl); das Protokoll vermerkt den Versuch, dreimal in
# 10 min führt zu den Sperrstufen des Bots. Nicht in der Hilfe; !cmds zeigt die Liste nur dem Besitzer.
OWNER_COMMANDS = ("mesh", "tstmsg", "smah", "smar", "nolimit", "cmds",
                  "net", "sys", "log", "hinw", "logtg", "diag", "scan", "live", "wache", "stop", "pause", "reboot", "ja")   # 1.8.226
CONFIRM_S = 60                                # Rückfrage: „!ja“ binnen 60 s
DIAG_GAP_S = 600                              # Diagnosepaket höchstens alle 10 min
_pending = {}                                 # Schlüsselanfang → {"cmd", "args", "until"} (Rückfrage offen)
OWNER_VIA = ("mesh", "tg")                    # Antwort übers Mesh und/oder über Telegram (Push), je Befehl, mindestens eins
OWNER_MAX = 3
OWNER_SKEW_S = 600                            # Sendezeit höchstens 10 min neben der Uhr des Pi (nur bei gestellter Uhr)
ADVERT_GAP_S = 600                            # Flood-Advert je Node höchstens alle 10 min – außer im Testbetrieb
WARN_GAP_S = 3600                             # dieselbe Warnung im Protokoll höchstens einmal pro Stunde
OWNER_STATE = BLOCKS.with_name("meshbot_owner.json")
_owner_state = None                           # {"last_ts": {Anfang: Sendezeit}, "lock": {Ziel: Zeit}}
_warned = {}                                  # (Ereignis, Absender) → Zeit der letzten Warnung
MESH_GROUPS = (("Repeater", "Rep"), ("Room", "Room"), ("Sensor", "Sens"), ("Companion", "Chat"))
MESH_FILTER = {"rep": "Repeater", "rpt": "Repeater", "repeater": "Repeater", "room": "Room", "rooms": "Room",
               "sens": "Sensor", "sensor": "Sensor", "sensoren": "Sensor", "sensors": "Sensor", "chat": "Companion",
               "comp": "Companion", "companion": "Companion"}
OWNER_HELP = {
    "mesh": ("!mesh [rep|room|sens|chat]", "zuletzt gehörte Nodes (24 h), so viele wie passen",
             "nodes heard last (24 h), as many as fit"),
    "tstmsg": ("!tstmsg", "Testnachricht über Telegram – die Antwort sagt, ob sie rausging",
               "test message via Telegram – the answer says whether it went out"),
    "smah": ("!smah", "Flood-Advert des Hesperos-Nodes", "flood advert of the Hesperos node"),
    "smar": ("!smar [Name]", "Flood-Advert des Room-Servers (HAT oder USB)", "flood advert of the room server (HAT or USB)"),
    "nolimit": ("!nolimit [aus]", "1 h ohne Grenzen (Testbetrieb) an oder aus", "1 h without limits (test mode) on or off"),
    "cmds": ("!cmds", "diese Liste", "this list"),
    "net": ("!net", "Internet, Telegram, WLAN (normal oder Ausweich, ohne Namen)", "internet, Telegram, Wi-Fi (normal or fallback, no names)"),
    "sys": ("!sys", "Temperatur, Last, freier Speicher, Spannung, letzte Sicherung", "temperature, load, free storage, voltage, last backup"),
    "log": ("!log", "Fehler und Warnungen der letzten 24 h, die letzte Meldung", "errors and warnings of the last 24 h, the last entry"),
    "hinw": ("!hinw", "offene Hinweise", "open notices"),
    "logtg": ("!logtg", "Protokoll der letzten 24 h an Telegram", "log of the last 24 h to Telegram"),
    "diag": ("!diag", "Diagnosepaket an Telegram (höchstens alle 10 min)", "diagnostic package to Telegram (at most every 10 min)"),
    "scan": ("!scan", "Scan jetzt – läuft Live/Dauerwache: Rückfrage, die Wache macht danach weiter", "scan now – Live/continuous watch running: asks first, the watch carries on afterwards"),
    "live": ("!live <MHz> [Betriebsart] [bis HH:MM|2h] · !live fav <Nr|Name>", "Live als Dauerwache, Betriebsart sonst aus dem Bandplan",
             "Live as continuous watch, mode else from the band plan"),
    "wache": ("!wache <MHz> [Betriebsart] [bis HH:MM|2h]", "wie !live", "like !live"),
    "stop": ("!stop", "Live/Dauerwache beenden (Rückfrage)", "stop Live/continuous watch (asks first)"),
    "pause": ("!pause <3h|90m> · !pause aus", "Scans im Takt aussetzen (Rückfrage)", "pause the scans (asks first)"),
    "reboot": ("!reboot", "Pi neu starten (Rückfrage), danach „wieder da“", "restart the Pi (asks first), then “back again”"),
    "ja": ("!ja", "Rückfrage bestätigen (binnen 60 s)", "confirm a question (within 60 s)"),
}


def _hexkey(k):
    k = str(k or "").strip().lower()
    return k if 12 <= len(k) <= 64 and all(x in "0123456789abcdef" for x in k) else ""


def owner_cfg(o):
    """Bereich mesh_bot.owner: an/aus, eingetragene Nodes (Schlüssel, so lang bekannt, mindestens 12 Zeichen; Name zum
    Anzeigen), Antwortwege je Befehl."""
    o = o if isinstance(o, dict) else {}
    keys, seen = [], set()
    for x in o.get("keys") if isinstance(o.get("keys"), list) else []:
        k = _hexkey((x or {}).get("key") if isinstance(x, dict) else x)
        if k and k[:12] not in seen:
            seen.add(k[:12])
            keys.append({"key": k, "name": str((x or {}).get("name") or "")[:32] if isinstance(x, dict) else ""})
    via_in = o.get("via") if isinstance(o.get("via"), dict) else {}
    via = {}
    for cmd in OWNER_COMMANDS:
        v = via_in.get(cmd)
        v = [w for w in OWNER_VIA if w in v] if isinstance(v, list) else []
        via[cmd] = v or ["mesh"]
    return {"on": bool(o.get("on")), "keys": keys[:OWNER_MAX], "via": via}


def owner_validate(data, old):
    """Eingaben aus dem Dashboard: owner_on, owner_add {key, name} (Schlüssel schon vom Webserver aufgelöst),
    owner_remove (Schlüsselanfang), owner_via {Befehl: [Wege]} – mindestens ein Weg."""
    o = owner_cfg(old)
    if "owner_on" in data:
        o["on"] = bool(data["owner_on"])
    if "owner_add" in data:
        a = data["owner_add"] if isinstance(data["owner_add"], dict) else {"key": data["owner_add"]}
        k = _hexkey(a.get("key"))
        if not k:
            raise ValueError("Node: Schlüssel fehlt")
        if not any(x["key"][:12] == k[:12] for x in o["keys"]):
            if len(o["keys"]) >= OWNER_MAX:
                raise ValueError(f"Höchstens {OWNER_MAX} Nodes")
            o["keys"].append({"key": k, "name": str(a.get("name") or "")[:32]})
    if "owner_remove" in data:
        k = _hexkey(data["owner_remove"])
        o["keys"] = [x for x in o["keys"] if not (k and x["key"][:12] == k[:12])]
    if "owner_via" in data:
        v = data["owner_via"]
        if not isinstance(v, dict):
            raise ValueError("Antwortwege: falsches Format")
        for cmd, ways in v.items():
            if cmd not in OWNER_COMMANDS or not isinstance(ways, list) or any(w not in OWNER_VIA for w in ways):
                raise ValueError("Unbekannter Befehl oder Weg")
            if not ways:
                raise ValueError("Mindestens einen Weg ankreuzen (Mesh oder Telegram)")
            o["via"][cmd] = [w for w in OWNER_VIA if w in ways]
    return o


def parse_owner(text):
    """„!mesh rep“ → ("mesh", "rep"), sonst None. Nur mit „!“ und nur am Anfang – auch ohne „Befehle ohne !“."""
    m = re.match(r"^\s*!([A-Za-z]{2,12})(?:\s+(.*))?$", str(text or "").strip(), re.S)
    if not m or m.group(1).lower() not in OWNER_COMMANDS:
        return None
    return m.group(1).lower(), " ".join(str(m.group(2) or "").split())[:40]


def _load_owner_state():
    global _owner_state
    if _owner_state is None:
        try:
            d = json.loads(OWNER_STATE.read_text(encoding="utf-8"))
            _owner_state = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            _owner_state = {}
        _owner_state.setdefault("last_ts", {})
        _owner_state.setdefault("lock", {})
    return _owner_state


def _save_owner_state():
    """Nur nach einem angenommenen Befehl schreiben – das ist selten."""
    try:
        OWNER_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = OWNER_STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_owner_state), encoding="utf-8")
        os.replace(tmp, OWNER_STATE)
    except OSError:
        pass


def _warn_once(event, who, now):
    """True, wenn diese Warnung jetzt ins Protokoll darf (je Ereignis und Absender höchstens einmal pro Stunde)."""
    k = (event, who)
    if now - _warned.get(k, 0) < WARN_GAP_S:
        return False
    _warned[k] = now
    if len(_warned) > 300:
        for x in [x for x, t in _warned.items() if now - t > WARN_GAP_S]:
            _warned.pop(x, None)
    return True


def owner_auth(sender, owners, prefix_keys=None):
    """("ok", Eintrag) · ("stranger", None) · ("ambiguous", Eintrag). sender: Schlüsselanfang aus der Direktnachricht.
    prefix_keys(Anfang) → alle dem Pi bekannten vollen Schlüssel mit diesem Anfang (Node-Liste und Adverts)."""
    s12 = _hexkey(sender)[:12]
    o = next((x for x in owners if s12 and x["key"][:12] == s12), None)
    if not o:
        return "stranger", None
    known = set(prefix_keys(s12)) if prefix_keys else set()
    if (len(o["key"]) == 64 and any(k != o["key"] for k in known)) or (len(o["key"]) < 64 and len(known) > 1):
        return "ambiguous", o
    return "ok", o


def _ago(sec, en=False):
    m = int(max(0, sec) // 60)
    if m < 1:
        return "now" if en else "jetzt"
    if m < 60:
        return f"{m}m"
    h = m // 60
    return f"{h}h" if h < 48 else f"{h // 24}d"


def mesh_short(nodes, limit, only=None, en=False, now=None):
    """!mesh fürs Mesh: je Art die Zahl der in 24 h gehörten Nodes und reihum die zuletzt gehörten, solange es in
    limit Bytes passt („Rep 5: DB0ABC 2m, XY 9m · Sens 1: … · Chat 12: …“)."""
    now = now or time.time()
    groups = [(t, lab, [n for n in nodes if n.get("type") == t]) for t, lab in MESH_GROUPS if not only or t == only]
    groups = [g for g in groups if g[2]]
    if not groups:
        return (("No nodes heard in the last 24 h" if en else "In den letzten 24 h keine Nodes gehört")
                + (f" ({only})" if only else ""))
    shown = {t: 0 for t, _, _ in groups}

    def build():
        out = []
        for t, lab, ns in groups:
            names = ", ".join(f"{n.get('name') or n['key'][:6]} {_ago(now - n['time'], en)}" for n in ns[:shown[t]])
            out.append(f"{lab} {len(ns)}" + (f": {names}" if names else ""))
        return " · ".join(out)
    full = set()
    while len(full) < len(groups):
        moved = False
        for t, _, ns in groups:
            if t in full:
                continue
            if shown[t] >= len(ns):
                full.add(t)
                continue
            shown[t] += 1
            if len(build().encode("utf-8")) > limit:
                shown[t] -= 1
                full.add(t)
            else:
                moved = True
        if not moved:
            break
    return fit(build(), limit)


def mesh_long(nodes, only=None, en=False, now=None, per=15):
    """!mesh für Telegram: ohne 150-Byte-Grenze – je Art bis 15 Nodes mit Alter, Weg und SNR, eine Zeile je Node."""
    now = now or time.time()
    T = (lambda de, e: e) if en else (lambda de, e: de)
    num = (lambda v: f"{v:+.1f}") if en else (lambda v: f"{v:+.1f}".replace(".", ","))
    lines = []
    for t, lab in MESH_GROUPS:
        if only and t != only:
            continue
        ns = [n for n in nodes if n.get("type") == t]
        if not ns:
            continue
        lines.append(f"{t} ({len(ns)})")
        for n in ns[:per]:
            h = n.get("hops")
            way = "" if h is None else (T("direkt", "direct") if h == 0 else f"{h} Hop" + ("" if h == 1 else "s"))
            extra = ", ".join(x for x in (way, f"SNR {num(n['snr'])}" if n.get("snr") is not None else "") if x)
            lines.append(f"• {n.get('name') or n['key'][:6]} – {_ago(now - n['time'], en)}" + (f" ({extra})" if extra else ""))
        if len(ns) > per:
            lines.append(T(f"  … und {len(ns) - per} weitere", f"  … and {len(ns) - per} more"))
    return "\n".join(lines) if lines else mesh_short(nodes, 400, only, en, now)


def _esc(t):
    """Fremde Texte (Node-Namen kommen von fremden Geräten) für Telegram-HTML maskieren."""
    import html
    return html.escape(str(t or ""), quote=True)


def mesh_rich(nodes, only=None, en=False, now=None, per=15):
    """!mesh für Telegram als gestreifte Tabelle (1.8.223): je Art eine Überschrift und eine Tabelle Name · zuletzt ·
    Weg · SNR, abwechselnd hell/dunkel pro Zeile (Telegram „Rich Message“). None, wenn nichts gehört wurde."""
    now = now or time.time()
    T = (lambda de, e: e) if en else (lambda de, e: de)
    num = (lambda v: f"{v:+.1f}") if en else (lambda v: f"{v:+.1f}".replace(".", ","))
    out = []
    for t, lab in MESH_GROUPS:
        if only and t != only:
            continue
        ns = [n for n in nodes if n.get("type") == t]
        if not ns:
            continue
        rows = []
        for n in ns[:per]:
            h = n.get("hops")
            way = "–" if h is None else (T("direkt", "direct") if h == 0 else f"{h} Hop" + ("" if h == 1 else "s"))
            snr = num(n["snr"]) if n.get("snr") is not None else "–"
            rows.append(f"<tr><td>{_esc(n.get('name') or n['key'][:6])}</td><td align=\"right\">{_esc(_ago(now - n['time'], en))}</td>"
                        f"<td>{_esc(way)}</td><td align=\"right\">{_esc(snr)}</td></tr>")
        out.append(f"<h4>{_esc(t)} ({len(ns)})</h4><table striped compact><tr><th>Name</th><th>{T('zuletzt', 'last')}</th>"
                   f"<th>{T('Weg', 'path')}</th><th>SNR</th></tr>{''.join(rows)}</table>")
        if len(ns) > per:
            out.append(f"<p>{_esc(T(f'… und {len(ns) - per} weitere', f'… and {len(ns) - per} more'))}</p>")
    return "".join(out) or None


def cmds_rich(en=False):
    """!cmds für Telegram als gestreifte Tabelle (1.8.223)."""
    use = (lambda u: u.replace("[aus]", "[off]").replace("[Name]", "[name]")) if en else (lambda u: u)
    rows = "".join(f"<tr><td><code>{_esc(use(u))}</code></td><td>{_esc(e if en else d)}</td></tr>"
                   for u, d, e in (OWNER_HELP[k] for k in OWNER_COMMANDS))
    return (f"<table striped compact><tr><th>{'Command' if en else 'Befehl'}</th><th>{'What' if en else 'Was'}</th></tr>"
            f"{rows}</table>")


def cmds_text(c, en=False, long=False):
    """!cmds: die geheimen Befehle – kurz fürs Mesh, mit Erklärung für Telegram."""
    use = (lambda u: u.replace("[aus]", "[off]").replace("[Name]", "[name]")) if en else (lambda u: u)
    if long:
        return "\n".join(f"{use(u)} – {e if en else d}" for u, d, e in (OWNER_HELP[k] for k in OWNER_COMMANDS))
    return " ".join(use(OWNER_HELP[k][0]) for k in OWNER_COMMANDS)


ADVERT_ERR_EN = {"Fehler": "error", "openHop läuft nicht": "openHop is not running",
                 "Senden ist aus – erst „Senden erlauben“ anhaken": "transmitting is off – tick “Allow transmitting” first"}


def advert_wait(target, c, now):
    """Zeit des letzten Adverts, wenn die Sperre von 10 min noch läuft, sonst 0 (Testbetrieb: immer 0). Gilt für Befehl und
    Knopf gemeinsam (1.8.302)."""
    last = float(_load_owner_state()["lock"].get(target) or 0)
    return last if now - last < ADVERT_GAP_S and float((c or {}).get("test_until") or 0) <= now else 0


def advert_mark(target, now):
    _load_owner_state()["lock"][target] = now
    _save_owner_state()


def _advert(target, p, c, now, en):
    """!smah / !smar: Flood-Advert, je Ziel höchstens alle 10 min (Testbetrieb: ohne Grenze). Rückgabe (Text, ok)."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    hm = p.get("hm") or _hm
    if target == "node":
        name, run = ((p.get("node") or (lambda: {}))() or {}).get("name") or "Hesperos", p.get("advert_node")
    else:
        rooms = (p.get("rooms") or (lambda: []))() or []
        want = str(target[1] or "").lower()
        r = next((x for x in rooms if want and want in str(x.get("name") or "").lower()), None) or (rooms[0] if rooms and not want else None)
        if not r:
            return (T("Kein Room-Server da (weder HAT noch USB)", "No room server here (neither HAT nor USB)") if not rooms
                    else T(f"Kein Room-Server „{target[1]}“", f"No room server \"{target[1]}\"")), False
        name, key = r.get("name") or "Room", r.get("key")
        run = (lambda: p["advert_server"](key)) if p.get("advert_server") else None
        target = "room:" + str(key)
    last = advert_wait(target, c, now)
    if last:
        return T(f"Advert {name} schon vor {int((now - last) // 60) or 1} min – wieder ab {hm(last + ADVERT_GAP_S)} (oder !nolimit)",
                 f"Advert {name} already {int((now - last) // 60) or 1} min ago – again from {hm(last + ADVERT_GAP_S)} (or !nolimit)"), False
    if not run:
        return T("Advert geht gerade nicht", "Advert not possible right now"), False
    r = run() or {}
    if not r.get("ok"):
        err = str(r.get("error") or "Fehler")
        return T(f"Advert {name}: {err}", f"Advert {name}: {ADVERT_ERR_EN.get(err, err)}"), False
    advert_mark(target, now)
    return T(f"Flood-Advert {name} gesendet", f"Flood advert {name} sent"), True


def parse_dur(t):
    """„3h“, „90m“, „90min“, „1,5h“, „45“ (Minuten) → Sekunden oder None."""
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(h|std|m|min)?", str(t or "").strip().lower())
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return int(v * 3600) if m.group(2) in ("h", "std") else int(v * 60)


LIVE_MODES = {"nfm": "nfm", "fm": "nfm", "wfm": "wfm", "am": "am", "usb": "usb", "lsb": "lsb"}


def parse_live(args):
    """„145,5 nfm bis 18:00“ · „7165 usb 2h“ · „fav 3“ · „fav Relais“ → {"freq_hz", "mode", "until": ("at", "18:00")|("for", s),
    "fav"} oder {"error"}. Ganze Zahlen ab 1800 sind kHz (wie im Dashboard)."""
    toks = str(args or "").split()
    if not toks:
        return {"error": "Frequenz fehlt"}
    out = {"until": None, "mode": None}
    if toks[0].lower() == "fav":
        if len(toks) < 2:
            return {"error": "Favorit fehlt (Nummer oder Name)"}
        out["fav"] = " ".join(toks[1:])
        return out
    f = toks.pop(0).replace(",", ".")
    try:
        v = float(f)
    except ValueError:
        return {"error": f"„{f}“ ist keine Frequenz"}
    hz = v * 1000 if (v >= 1800 and v == int(v)) else v * 1e6
    if not 100_000 <= hz <= 1_766_000_000:
        return {"error": "Frequenz außerhalb 0,1–1766 MHz"}
    out["freq_hz"] = int(round(hz))
    while toks:
        t = toks.pop(0).lower()
        if t in LIVE_MODES:
            out["mode"] = LIVE_MODES[t]
        elif t == "bis" and toks:
            out["until"] = ("at", toks.pop(0))
        elif re.fullmatch(r"\d{1,2}:\d{2}", t):
            out["until"] = ("at", t)
        elif parse_dur(t):
            out["until"] = ("for", parse_dur(t))
        else:
            return {"error": f"„{t}“ verstehe ich nicht"}
    if out["until"] and out["until"][0] == "at" and not re.fullmatch(r"\d{1,2}:\d{2}", out["until"][1]):
        return {"error": "Ende als HH:MM oder 2h"}
    return out


def _mhz_t(hz, en):
    t = f"{hz / 1e6:.4f}"
    return t if en else t.replace(".", ",")


def owner_answer(cmd, args, msg, c, p, en=False, now=None, limit=150, confirmed=False, key=""):
    """Antwort auf einen geheimen Befehl: {"short": fürs Mesh, "long": für Telegram (None = Telegram gibt es hier
    schon als Handlung, z. B. die Testnachricht), "tg_failed": Telegram ging nicht raus, "ok"}."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    now = now or time.time()
    if cmd == "cmds":
        return {"short": cmds_text(c, en), "long": T("Geheime Befehle:\n", "Secret commands:\n") + cmds_text(c, en, True),
                "rich": cmds_rich(en), "ok": True}
    if cmd == "mesh":
        only = MESH_FILTER.get(args.split(" ")[0].lower()) if args else None
        nodes = [n for n in (p["heard"](24) or []) if not n.get("own")]
        rich = mesh_rich(nodes, only, en, now)
        return {"short": mesh_short(nodes, limit, only, en, now),
                "long": T("Mesh – zuletzt gehört (24 h)\n", "Mesh – heard last (24 h)\n") + mesh_long(nodes, only, en, now),
                "rich": (f"<p>{T('zuletzt gehört (24 h)', 'heard last (24 h)')}</p>" + rich) if rich else None, "ok": True}
    if cmd == "tstmsg":
        r = p["push"](T("Testnachricht", "Test message"),
                      T(f"Testnachricht über MeshCore angefordert ({msg.get('sender') or '?'}). 73!",
                        f"Test message requested via MeshCore ({msg.get('sender') or '?'}). 73!"))
        ok = r.get("ok")
        why = {"off": T("nicht eingerichtet", "not set up"), "net": T("nicht erreichbar (kein Internet?)", "not reachable (no internet?)")}
        short = (T("Telegram: Testnachricht gesendet ✓", "Telegram: test message sent ✓") if ok
                 else T("Telegram: ", "Telegram: ") + why.get(r.get("why"), r.get("error") or T("Fehler", "error")))
        return {"short": short, "long": None, "tg_failed": not ok, "ok": ok}
    if cmd in ("smah", "smar"):
        text, ok = _advert("node" if cmd == "smah" else ("room", args), p, c, now, en)
        return {"short": text, "long": text, "ok": ok}
    hm = p.get("hm") or _hm
    ask = lambda text: {"short": text + T(" – !ja binnen 60 s", " – !ja within 60 s"), "long": None, "ok": True, "pending": True}
    if cmd == "net":
        r = p["net"]() or {}
        wifi = {"wifi": T("WLAN", "Wi-Fi"), "fallback": T("Ausweich-WLAN", "fallback Wi-Fi"), "cable": T("Kabel", "cable"),
                "none": T("kein Netz", "no network")}.get(r.get("link"), "?")
        parts = [T("Internet ok", "internet ok") if r.get("internet") else T("KEIN Internet", "NO internet")]
        if r.get("telegram") is not None:
            parts.append("Telegram ok" if r["telegram"] else T("Telegram nicht erreichbar", "Telegram not reachable"))
        parts.append(wifi + (f" {r['dbm']} dBm" if r.get("dbm") is not None and r.get("link") in ("wifi", "fallback") else ""))
        if r.get("blips"):
            parts.append(T(f"{r['blips']} Aussetzer heute", f"{r['blips']} dropouts today"))
        text = " · ".join(parts)
        return {"short": text, "long": text, "ok": True}
    if cmd == "sys":
        r = p["sys"]() or {}
        num = (lambda v: f"{v:g}") if en else (lambda v: f"{v:g}".replace(".", ","))
        parts = []
        if r.get("temp_c") is not None:
            parts.append(f"Pi {round(r['temp_c'])}°C")
        if r.get("load"):
            parts.append(T("Last ", "load ") + num(round(r["load"], 2)))
        if r.get("free_gb") is not None:
            parts.append(T("frei ", "free ") + num(round(r["free_gb"], 1)) + " GB")
        if r.get("undervoltage") is not None:
            parts.append(T("UNTERSPANNUNG", "UNDERVOLTAGE") if r["undervoltage"] else T("Spannung ok", "voltage ok"))
        b = r.get("backup") or {}
        if b.get("error"):
            parts.append(T("Sicherung FEHLER", "backup ERROR"))
        elif b.get("last"):
            parts.append(T("Sicherung ", "backup ") + hm(b["last"]))
        if r.get("uptime_h") is not None:
            parts.append(T("läuft ", "up ") + (f"{round(r['uptime_h'] / 24)} d" if r["uptime_h"] >= 48 else f"{round(r['uptime_h'])} h"))
        text = " · ".join(parts) or "?"
        return {"short": text, "long": text, "ok": True}
    if cmd == "log":
        r = p["log"]() or {}
        last = r.get("last")
        name = lambda x: (x.get("text_en") if en else x.get("text")) or x["event"]      # Klartext wie im Dashboard (1.8.304)
        lev = lambda x: T("Fehler", "error") if x["level"] == "ERROR" else T("Warnung", "warning")
        text = (T(f"24 h: {r.get('error', 0)} Fehler, {r.get('warn', 0)} Warnungen", f"24 h: {r.get('error', 0)} errors, {r.get('warn', 0)} warnings")
                + (f" · {T('zuletzt', 'last')} {hm(last['t'])} {lev(last)}: {name(last)}" if last else ""))
        long = text + ("\n\n" + "\n".join(f"{'❌' if x['level'] == 'ERROR' else '⚠️'} {hm(x['t'])} {name(x)}" for x in r.get("recent") or []) if r.get("recent") else "")
        return {"short": text, "long": long, "ok": True}
    if cmd == "hinw":
        ns = p["notices"]() or []
        if not ns:
            text = T("Keine offenen Hinweise", "No open notices")
            return {"short": text, "long": text, "ok": True}
        text = T(f"{len(ns)} Hinweis{'e' if len(ns) > 1 else ''}: ", f"{len(ns)} notice{'s' if len(ns) > 1 else ''}: ") + " · ".join(x["title"] for x in ns)
        long = "\n".join(f"• {x['title']}" + (f"\n  {x['detail']}" if x.get("detail") else "") for x in ns)
        return {"short": text, "long": long, "ok": True}
    if cmd == "logtg":
        r = p["logtg"]() or {}
        text = (T(f"Protokoll (24 h, {r.get('n', 0)} Einträge) an Telegram geschickt", f"Log (24 h, {r.get('n', 0)} entries) sent to Telegram")
                if r.get("ok") else T("Protokoll: ", "Log: ") + (r.get("error") or T("ging nicht raus", "did not go out")))
        return {"short": text, "long": None, "ok": bool(r.get("ok"))}
    if cmd == "diag":
        st = _load_owner_state()
        last = float(st["lock"].get("diag") or 0)
        if now - last < DIAG_GAP_S and float(c.get("test_until") or 0) <= now:
            text = T(f"Diagnosepaket schon vor {int((now - last) // 60) or 1} min – wieder ab {hm(last + DIAG_GAP_S)}",
                     f"Diagnostic package already {int((now - last) // 60) or 1} min ago – again from {hm(last + DIAG_GAP_S)}")
            return {"short": text, "long": None, "ok": False}
        r = p["diag"]() or {}
        if r.get("ok"):
            st["lock"]["diag"] = now
            _save_owner_state()
        mb = (f"{r.get('mb', 0):g}" if en else f"{r.get('mb', 0):g}".replace(".", ","))
        text = (T(f"Diagnosepaket ({mb} MB) an Telegram geschickt", f"Diagnostic package ({mb} MB) sent to Telegram") if r.get("ok")
                else T("Diagnosepaket: ", "Diagnostic package: ") + (r.get("error") or T("ging nicht raus", "did not go out")))
        return {"short": text, "long": None, "ok": bool(r.get("ok"))}
    if cmd == "scan":
        r = p["scan"](confirmed) or {}
        if r.get("live") and not confirmed:
            return ask(T(f"!scan: {r['live']} pausiert für den Scan, danach geht es weiter", f"!scan: {r['live']} pauses for the scan, carries on afterwards"))
        text = (T("Scan läuft schon", "Scan already running") if r.get("already") else
                T("Scan angefordert", "Scan requested") + (T(" – Live pausiert und läuft danach weiter", " – Live pauses and carries on afterwards") if r.get("yield") else "")
                if r.get("ok") else T("Scan: ", "Scan: ") + (r.get("error") or T("ging nicht", "failed")))
        return {"short": text, "long": text, "ok": bool(r.get("ok"))}
    if cmd in ("live", "wache"):
        q = parse_live(args)
        if q.get("error"):
            text = f"!{cmd}: " + q["error"]
            return {"short": text, "long": None, "ok": False}
        r = p["live"](q) or {}
        if not r.get("ok"):
            text = f"!{cmd}: " + (r.get("error") or T("ging nicht", "failed"))
            return {"short": text, "long": None, "ok": False}
        text = (T("Dauerwache ", "Continuous watch ") + f"{_mhz_t(r['freq_hz'], en)} MHz {str(r.get('mode') or '').upper()}"
                + (T(" bis ", " until ") + hm(r["until"]) if r.get("until") else "") + (f" · {r['name']}" if r.get("name") else "")
                + (T(" – zum Hören im Dashboard „Mithören“", " – to listen: “Listen” in the dashboard")))
        return {"short": text, "long": text, "ok": True}
    if cmd == "stop":
        r = p["live_state"]() or {}
        if not r.get("active"):
            text = T("Live läuft nicht", "Live is not running")
            return {"short": text, "long": None, "ok": True}
        if not confirmed:
            return ask(T(f"!stop: {r['what']} beenden?", f"!stop: end {r['what']}?"))
        p["stop"]()
        text = T(f"{r['what']} beendet – Scans laufen wieder nach Plan", f"{r['what']} ended – scans run to plan again")
        return {"short": text, "long": text, "ok": True}
    if cmd == "pause":
        a0 = args.lower().split(" ")[0] if args else ""
        if a0 in ("aus", "off", "ende", "end", "0"):
            p["pause"](0)
            text = T("Scans laufen wieder nach Plan", "Scans run to plan again")
            return {"short": text, "long": text, "ok": True}
        sec = parse_dur(a0)
        if not sec or not 60 <= sec <= 7 * 86400:
            text = T("!pause: Dauer wie 3h oder 90m (höchstens 7 Tage) – oder !pause aus", "!pause: duration like 3h or 90m (at most 7 days) – or !pause aus")
            return {"short": text, "long": None, "ok": False}
        if not confirmed:
            return ask(T(f"!pause: Scans bis {hm(now + sec)} aussetzen?", f"!pause: pause scans until {hm(now + sec)}?"))
        until = p["pause"](sec)
        text = T(f"Scans ausgesetzt bis {hm(until)} (Überflüge und Live laufen)", f"Scans paused until {hm(until)} (passes and Live go on)")
        return {"short": text, "long": text, "ok": True}
    if cmd == "reboot":
        if not confirmed:
            return ask(T("!reboot: Pi neu starten?", "!reboot: restart the Pi?"))
        p["reboot"](key)
        text = T("Pi startet neu – ich melde mich, wenn er wieder da ist", "Pi restarting – I report back when it is up again")
        return {"short": text, "long": text, "ok": True}
    if cmd == "nolimit":
        off = args.lower() in ("aus", "off", "0", "ende", "end", "stop")
        until = p["set_test"](not off)
        hm = p.get("hm") or _hm
        text = (T("Testbetrieb aus – Grenzen gelten wieder", "Test mode off – limits apply again") if off
                else T(f"1 h ohne Grenzen bis {hm(until)}", f"1 h without limits until {hm(until)}"))
        return {"short": text, "long": text, "ok": True}
    return {"short": "", "long": None, "ok": False}


def owner_handle(own, msg, c, settings, p, send, log=None, limit_dm=150, now=None):
    """Geheimen Befehl prüfen, ausführen und auf den gewählten Wegen beantworten. Rückgabe der Text fürs Mesh oder None."""
    now = now or time.time()
    cmd, args = own
    sender, name = msg.get("sender_key") or "", msg.get("sender") or "?"
    if msg.get("outgoing") or msg.get("kind") != "dm" or not sender:
        return None                                      # Kanal, Room-Server-Beitrag, eigene Nachricht: nie
    state, o = owner_auth(sender, c["owner"]["keys"], p.get("prefix_keys"))
    if state == "stranger":
        if blocked(sender, now):
            return None
        if log and _warn_once("mesh_bot_denied", sender, now):
            log("WARN", "mesh", "mesh_bot_denied", cmd=cmd, sender=name)
        if not c["owner"]["keys"]:                        # noch niemand eingetragen: nicht sperren (sonst träfe es dich beim Ausprobieren)
            return None
        with _LOCK:
            e = _strike(sender, name, now)                # dreimal in 10 min → Sperrstufen des Bots
        if e and log:
            log("WARN", "mesh", "mesh_bot_blocked", sender=name, level=e["level"],
                until=None if e["until"] is None else time.strftime("%Y-%m-%d %H:%M", time.gmtime(e["until"])) + " UTC")
        return None
    if state == "ambiguous":
        if log and _warn_once("mesh_bot_owner_ambiguous", sender, now):
            log("WARN", "mesh", "mesh_bot_owner_ambiguous", sender=name)
        return None
    en = is_en(c, settings)
    T = (lambda de, e: e) if en else (lambda de, e: de)
    k12 = sender[:12]
    ts = msg.get("sender_ts")
    st = _load_owner_state()
    last = float(st["last_ts"].get(k12) or 0)
    clock_ok = bool((p.get("clock_ok") or (lambda: False))())
    if clock_ok and last > now + OWNER_SKEW_S:            # gemerkte Zeit liegt in der Zukunft (Uhr ging mal vor): vergessen
        last = 0
    if not ts or ts <= last:                              # schon gehabt: doppelt empfangen oder erneut gesendet
        if log and _warn_once("mesh_bot_replay", sender, now):
            log("WARN", "mesh", "mesh_bot_replay", cmd=cmd, sender=name)
        return None
    if clock_ok and abs(now - ts) > OWNER_SKEW_S:         # Uhr des Pi gestellt, Sendezeit passt nicht dazu
        if _warn_once("mesh_bot_owner_clock", sender, now):
            m = round(abs(ts - now) / 60)
            if log:
                log("WARN", "mesh", "mesh_bot_owner_clock", cmd=cmd, sender=name, skew_min=round((ts - now) / 60))
            send({"to": sender, "text": fit(T(f"!{cmd} nicht ausgeführt: Sendezeit weicht {m} min von der Uhr des Pi ab – "
                                              "Uhr deines Geräts prüfen",
                                              f"!{cmd} not run: send time is {m} min off the Pi's clock – check your device's clock"), limit_dm)})
        return None
    st["last_ts"][k12] = ts
    _save_owner_state()
    confirmed = False
    if cmd == "ja":                                       # Rückfrage bestätigen (1.8.226)
        pend = _pending.pop(k12, None)
        if not pend or now > pend["until"]:
            send({"to": sender, "text": fit(T("Nichts zu bestätigen (Rückfragen gelten 60 s)", "Nothing to confirm (questions last 60 s)"), limit_dm)})
            if log:
                log("INFO", "mesh", "mesh_bot_owner", cmd="ja", sender=name, via="mesh", ok=False)
            return None
        cmd, args, confirmed = pend["cmd"], pend["args"], True
    try:
        res = owner_answer(cmd, args, msg, c, p, en, now, limit_dm, confirmed=confirmed, key=k12)
    except Exception as e:
        if log:
            log("WARN", "mesh", "mesh_bot_failed", cmd=cmd, error=f"{type(e).__name__}: {e}")
        res = {"short": T(f"!{cmd}: Fehler", f"!{cmd}: error"), "long": None, "ok": False}
    if res.get("pending"):                                # Rückfrage: merken, nur übers Mesh fragen
        _pending[k12] = {"cmd": cmd, "args": args, "until": now + CONFIRM_S}
        r = send({"to": sender, "text": fit(res["short"], limit_dm)}) or {}
        if log:
            log("INFO", "mesh", "mesh_bot_owner", cmd=cmd, sender=name, via="mesh", ok=True, ask=True)
        return fit(res["short"], limit_dm) if r.get("ok") else None
    via = c["owner"]["via"].get(cmd) or ["mesh"]
    used, short = [], res.get("short") or ""
    tg_bad = bool(res.get("tg_failed")) and "tg" in via
    if "tg" in via and res.get("long") is not None:
        r = (p["push"]("Hesperos DX · !" + cmd, res["long"], **({"rich": res["rich"]} if res.get("rich") else {}))
             if p.get("push") else {"ok": False, "why": "off"})
        if r.get("ok"):
            used.append("tg")
        else:
            tg_bad = True
            short = T("Telegram ", "Telegram ") + ({"off": T("nicht eingerichtet", "not set up"), "net": T("nicht erreichbar", "not reachable")}
                                                     .get(r.get("why"), T("Fehler", "error"))) + " – " + short
    elif "tg" in via and res.get("long") is None and not tg_bad:
        used.append("tg")                                 # die Handlung selbst ging über Telegram (!tstmsg)
    sent = None
    if "mesh" in via or tg_bad:                           # Telegram ging nicht: kurze Antwort übers Mesh
        r = send({"to": sender, "text": fit(short, limit_dm)}) or {}
        if r.get("ok"):
            used.append("mesh")
            sent = fit(short, limit_dm)
    if log:
        log("INFO" if res.get("ok") else "WARN", "mesh", "mesh_bot_owner", cmd=cmd, sender=name, via="+".join(used) or "—",
            ok=bool(res.get("ok")))
    return sent
