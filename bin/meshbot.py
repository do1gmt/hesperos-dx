#!/usr/bin/env python3
"""MeshCore-Antwortbot (1.8.100): beantwortet kurze Befehle über den vorhandenen Companion-Node.

Befehle (deutsch und englisch, Groß-/Kleinschreibung egal, nur am Anfang der Nachricht):
  !ping, !test            pong – und wie der Pi die Nachricht gehört hat: SNR, RSSI, Sprünge samt Repeatern, Wegart,
                          Laufzeit, Empfangszeit (1.8.103)
  !status                 was Hesperos gerade macht, nächster Scan, nächster Überflug
  !sat, !pass             die nächsten 3 Überflüge
  !wetter, !wx            Funkwetter (afu.tools, wenn eingeschaltet)
  !dx                     zuletzt gehörte DX-Stationen (andere Länder), Neues fürs Logbuch zuerst
  !hilfe, !help           Kurzinfo: Name, Locator, Sendedaten, was !ping liefert, eingeschaltete Befehle –
                          auch „help“, „hilfe“, „info“ oder „?“ allein (ohne !)

Wo: nur auf Direktnachrichten („dm“) oder zusätzlich in gewählten Kanälen („dm_channel“, bis 8; Antwort immer im
Kanal der Anfrage, nie in Public – 1.8.112). Die Hilfe darf zwei Nachrichten brauchen, alles andere bleibt eine. Einstellungen unter mesh_bot in config/web_settings.json, im Dashboard Empfang → MeshCore → Antwortbot.

Rücksicht aufs Funknetz: je Absender und Befehl höchstens alle 60 s eine Antwort, insgesamt höchstens 10 Antworten
in 10 Minuten; Antworten passen in eine Nachricht (bei Kanälen samt Name davor). Eigene Nachrichten, Room-Server-
Beiträge und Nachrichten ohne Befehl werden nie beantwortet. Die Antworttexte baut answer() aus Daten, die der
Webserver übergibt (providers) – so bleibt dieses Modul ohne Netz und ohne Datenbank testbar.
"""
import re
import threading
import time

COMMANDS = ("ping", "status", "sat", "wx", "dx")
ALIASES = {"ping": "ping", "test": "ping", "status": "status", "sat": "sat", "pass": "sat", "passes": "sat",
           "überflug": "sat", "ueberflug": "sat", "wetter": "wx", "wx": "wx", "funkwetter": "wx", "dx": "dx",
           "hilfe": "help", "help": "help", "?": "help"}
WHERE = ("dm", "dm_channel")
PER_SENDER_S = 60
BURST_N, BURST_S = 10, 600
_LOCK = threading.Lock()
_seen = {}                                   # (Absender, Befehl) → Zeit der letzten Antwort
_sent = []                                   # Zeiten der letzten Antworten (Grenze fürs ganze Netz)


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
            "bare": bool(c.get("bare"))}             # Befehle auch ohne „!“ (1.8.150), Vorgabe aus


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


def allowed(sender, cmd, now=None):
    """Rücksicht aufs Netz: je Absender und Befehl 60 s, insgesamt 10 Antworten in 10 min. Merkt sich die Antwort."""
    now = now or time.time()
    with _LOCK:
        if now - _seen.get((sender, cmd), 0) < PER_SENDER_S:
            return False
        while _sent and now - _sent[0] > BURST_S:
            _sent.pop(0)
        if len(_sent) >= BURST_N:
            return False
        _seen[(sender, cmd)] = now
        _sent.append(now)
        if len(_seen) > 500:                          # alte Einträge vergessen
            for k in [k for k, v in _seen.items() if now - v > PER_SENDER_S]:
                _seen.pop(k, None)
        return True


def fit(text, limit):
    """Auf limit Bytes kürzen (UTF-8, an einer Wortgrenze, mit „…“)."""
    text = " ".join(str(text).split())
    if len(text.encode("utf-8")) <= limit:
        return text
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


def ping_text(msg, p, en=False, now=None, grid="", km=None):
    """Signalbericht (1.8.103): SNR, RSSI, Sprünge mit den Repeatern dazwischen, Standort des Pi (Locator laut
    Einstellungen) und – kennt der Pi die Position des Absenders – die Entfernung, Wegart, Laufzeit, Empfangszeit.
    Das Wichtigste zuerst – fit() kürzt hinten."""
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
    hops = rx.get("hops") if rx else msg.get("hops")
    via = (p.get("via") or (lambda x: x))(rx.get("path")) if rx.get("path") else []
    if hops is not None:
        if hops == 0:
            hop = T("direkt (ohne Repeater)", "direct (no repeater)")
        else:
            hop = T(f"{hops} Sprünge", f"{hops} hops") if hops != 1 else T("1 Sprung", "1 hop")
            if via:
                hop += T(" über ", " via ") + ">".join(str(v) for v in via)
        parts.append(hop)
    elif msg.get("kind") == "dm" and rx.get("route") != "flood":
        parts.append(T("feste Route", "direct route"))
    # Entfernung (1.8.151): km zum Absender – oder der Hinweis, dass sein Node keine Position ankündigt
    d = km if isinstance(km, dict) else ({"km": km} if km is not None else {})
    if grid or d:
        parts.append(" · ".join(x for x in (
            (T("Pi in ", "Pi at ") + grid) if grid else "",
            f"{d['km']} km" if d.get("km") is not None else "",
            T("km ? (deine Position fehlt)", "km ? (no position from you)")
            if d.get("missing") else "") if x))
    if rx.get("route") == "flood" and hops:
        parts.append("Flood")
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


def answer(cmd, msg, c, p, en=False):
    """Antworttext. p: providers (Funktionen des Webservers) – status(), passes(n), wx(), dx(n)."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    if cmd == "help":
        return help_text(c, p, en)
    if cmd == "ping":
        km = None
        if p.get("dist") and msg.get("sender_key"):
            try:
                km = p["dist"](msg["sender_key"])
            except Exception:
                km = None
        return ping_text(msg, p, en, grid=p.get("grid") or "", km=km)
    if cmd == "status":
        s = p["status"]() or {}
        act = {"idle": T("Bereit", "Ready"), "scan": T("Scan läuft", "scanning"), "live": T("Live-Empfang", "Live"),
               "sat": T("Überflug läuft", "pass recording")}.get(s.get("activity"), s.get("activity") or "?")
        out = [act] + ([hops_text(msg, en)] if hops_text(msg, en) else [])
        if s.get("next_scan"):
            out.append(T("nächster Scan ", "next scan ") + _hm(s["next_scan"]))
        ps = p["passes"](1)
        if ps:
            out.append(T("Überflug ", "pass ") + f"{ps[0]['name']} {_hm(ps[0]['aos'])} {round(ps[0]['max_el'])}°")
        return " · ".join(out)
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
    if not allowed(sender, cmd):
        if log:
            log("INFO", "mesh", "mesh_bot_skipped", cmd=cmd, sender=None if msg.get("private") else msg.get("sender"), why="Ruhezeit")
        return None
    en = is_en(c, settings)
    try:
        text = answer(cmd, msg, c, providers, en=en)
    except Exception as e:
        if log:
            log("WARN", "mesh", "mesh_bot_failed", cmd=cmd, error=f"{type(e).__name__}: {e}")
        return None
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
            **({} if r.get("ok") else {"error": r.get("error")}))
    return text if r.get("ok") else None
