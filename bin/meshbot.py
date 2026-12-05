#!/usr/bin/env python3
"""MeshCore-Antwortbot (1.8.100): beantwortet kurze Befehle über den vorhandenen Companion-Node.

Befehle (deutsch und englisch, Groß-/Kleinschreibung egal, nur am Anfang der Nachricht):
  !ping, !test            pong – und wie der Pi die Nachricht gehört hat (SNR, Sprünge)
  !status                 was Hesperos gerade macht, nächster Scan, nächster Überflug
  !sat, !pass             die nächsten 3 Überflüge
  !wetter, !wx            Funkwetter (afu.tools, wenn eingeschaltet)
  !dx                     zuletzt gehörte DX-Stationen (andere Länder), Neues fürs Logbuch zuerst
  !hilfe, !help           welche Befehle eingeschaltet sind

Wo: nur auf Direktnachrichten („dm“) oder zusätzlich in einem gewählten Kanal („dm_channel“; Antwort im selben
Kanal). Einstellungen unter mesh_bot in config/web_settings.json, im Dashboard Gehört → MeshCore → Antwortbot.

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


def cfg(settings):
    c = (settings or {}).get("mesh_bot") if isinstance((settings or {}).get("mesh_bot"), dict) else {}
    cmds = [x for x in (c.get("commands") if isinstance(c.get("commands"), list) else list(COMMANDS)) if x in COMMANDS]
    return {"enabled": bool(c.get("enabled")), "where": c.get("where") if c.get("where") in WHERE else "dm",
            "channel": str(c.get("channel") or "")[:31], "commands": cmds}


def validate(data, old=None):
    """Eingaben aus dem Dashboard prüfen (feste Auswahl). Rückgabe der neue Bereich mesh_bot."""
    c = cfg({"mesh_bot": old or {}})
    if "enabled" in data:
        c["enabled"] = bool(data["enabled"])
    if "where" in data:
        if data["where"] not in WHERE:
            raise ValueError("Wo: nur Direktnachrichten oder Direktnachrichten und ein Kanal")
        c["where"] = data["where"]
    if "channel" in data:
        ch = str(data.get("channel") or "").strip()
        if len(ch) > 31 or "\n" in ch:
            raise ValueError("Kanalname zu lang")
        c["channel"] = ch
    if "commands" in data:
        if not isinstance(data["commands"], list) or any(x not in COMMANDS for x in data["commands"]):
            raise ValueError("Unbekannter Befehl")
        c["commands"] = [x for x in COMMANDS if x in data["commands"]]
    return c


def parse(text):
    """Befehl am Anfang der Nachricht („!ping“, „!WX bitte“) → Name aus COMMANDS bzw. „help“, sonst None."""
    m = re.match(r"^\s*!([^\s!]{1,12})", str(text or ""))
    return ALIASES.get(m.group(1).lower()) if m else None


def applies(msg, c, channels):
    """Soll diese Nachricht beantwortet werden? Rückgabe (Befehl, Ziel) oder None. Ziel: {"to": key} oder {"channel": idx}."""
    if not c["enabled"] or msg.get("outgoing"):
        return None
    cmd = parse(msg.get("text"))
    if not cmd or (cmd != "help" and cmd not in c["commands"]):
        return None
    if msg.get("kind") == "dm" and msg.get("sender_key"):
        return cmd, {"to": msg["sender_key"]}
    if msg.get("kind") == "chan" and c["where"] == "dm_channel" and c["channel"]:
        idx = msg.get("channel")
        name = (channels or {}).get(str(idx)) or (channels or {}).get(idx)
        if name and name.lower().lstrip("#") == c["channel"].lower().lstrip("#"):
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


def _hm(t):
    return time.strftime("%H:%M", time.gmtime(t)) + "z"


def answer(cmd, msg, c, p, en=False):
    """Antworttext. p: providers (Funktionen des Webservers) – status(), passes(n), wx(), dx(n)."""
    T = (lambda de, e: e) if en else (lambda de, e: de)
    if cmd == "help":
        names = {"ping": "!ping", "status": "!status", "sat": "!sat", "wx": "!wx" if en else "!wetter", "dx": "!dx"}
        return T("Hesperos-Bot: ", "Hesperos bot: ") + " ".join(names[x] for x in c["commands"])
    if cmd == "ping":
        parts = ["pong"]
        if msg.get("snr") is not None:
            parts.append(f"SNR {msg['snr']:+.1f} dB".replace(".", "." if en else ","))
        h = msg.get("hops")
        if h is not None:
            parts.append(T("direkt", "direct") if h == 0 else T(f"{h} Sprünge", f"{h} hops") if h != 1 else T("1 Sprung", "1 hop"))
        return " · ".join(parts)
    if cmd == "status":
        s = p["status"]() or {}
        act = {"idle": T("Bereit", "Ready"), "scan": T("Scan läuft", "scanning"), "live": T("Live-Empfang", "Live"),
               "sat": T("Überflug läuft", "pass recording")}.get(s.get("activity"), s.get("activity") or "?")
        out = [f"Hesperos: {act}"]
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
            log("INFO", "mesh", "mesh_bot_skipped", cmd=cmd, sender=msg.get("sender"), why="Ruhezeit")
        return None
    en = (settings or {}).get("ui_lang") == "en"
    try:
        text = answer(cmd, msg, c, providers, en=en)
    except Exception as e:
        if log:
            log("WARN", "mesh", "mesh_bot_failed", cmd=cmd, error=f"{type(e).__name__}: {e}")
        return None
    limit = limit_dm if "to" in target else limit_chan - len(me.encode("utf-8")) - 2
    text = fit(text, limit)
    r = send(dict(target, text=text)) or {}
    if log:
        log("INFO" if r.get("ok") else "WARN", "mesh", "mesh_bot_reply" if r.get("ok") else "mesh_bot_failed",
            cmd=cmd, sender=msg.get("sender"), where="dm" if "to" in target else "channel",
            **({} if r.get("ok") else {"error": r.get("error")}))
    return text if r.get("ok") else None
