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
            "test_until": float(c.get("test_until") or 0)}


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
    hops = rx.get("hops") if rx else msg.get("hops")
    if hops is not None:
        parts.append(T("direkt (ohne Repeater)", "direct (no repeater)") if hops == 0
                     else T(f"{hops} Sprünge", f"{hops} hops") if hops != 1 else T("1 Sprung", "1 hop"))
    elif msg.get("kind") == "dm" and rx.get("route") != "flood":
        parts.append(T("feste Route", "direct route"))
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
    """„direkt“ / „2 Hops“ – wie weit die Anfrage kam (1.8.111), oder ""."""
    rx = msg.get("rx") or {}
    h = rx.get("hops") if rx else msg.get("hops")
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
