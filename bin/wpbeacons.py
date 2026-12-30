#!/usr/bin/env python3
"""Baken auf die eigene Webseite (1.8.246): nach jeder Bakenrunde geht der laufende Monat an das WordPress-Plugin
„Hesperos DX Baken“ (share/wordpress/hesperosdx-baken), beim Monatswechsel auch der letzte. Ohne Internet bleibt
der Monat vorgemerkt und geht nach der nächsten Runde mit.

Zugang wie bei der SSTV-Galerie (Einstellungen → Webseite (WordPress): Adresse, Benutzer, Anwendungspasswort); Haken
„Baken auf die Webseite“ = publish.beacons – unabhängig vom Haken für SSTV-Bilder. Der Benutzer braucht im Plugin die
Rolle SSTV-Melder oder Baken-Melder.

Was hinausgeht: Rufzeichen, Ort, Land, Locator und Frequenz der Baken, die Monatswerte (Mittel, bestes, gehört,
Messungen, Tage), je Bake und Band Tagesmittel, Stundenprofil (UTC) und zuletzt gehört, bei PI4-Baken (1.8.255) die
Betriebsart und wie oft die Tonfolge des Rufzeichens erkannt wurde (Minuten, erkannt, bester Wert, zuletzt) und ihre
Zustandsmeldungen (1.8.258: Code und Zeit, z. B. GPSERR), dazu
Stationsname und Rufzeichen und für den Steckbrief (1.8.248) die eingetragene Ortsbeschreibung, Empfänger, Bänder, letzte Messung und
– nur wenn eingestellt – der eigene Locator mit 4 oder 6 Stellen. Nie: Entfernung oder Richtung zu den Baken, einzelne
Messungen, IP- oder Zugangsdaten.
"""
import json
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
STATE = BASE / "data" / "wpbeacons.json"            # {"sent": {Monat: Zeit}, "pending": [Monate], "last": {...}}
ROUTE = "/wp-json/hsp-bcn/v1"
UA = "HesperosDX-wpbeacons"


def enabled(settings):
    import publish as PUB
    c = PUB.cfg(settings)
    return bool(c.get("beacons")) and bool(c["url"] and c["user"] and c["app_password"])


def missing(settings):
    """Was fürs Senden fehlt (1.8.248) – fürs Dashboard, statt den Knopf wortlos auszublenden."""
    import publish as PUB
    c = PUB.cfg(settings)
    return [k for k, ok in (("url", c["url"]), ("user", c["user"]), ("app_password", c["app_password"])) if not ok]


def _state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(d):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(STATE)


def state():
    d = _state()
    return {"last": d.get("last"), "pending": d.get("pending") or []}


def _prev_month(m):
    y, mo = int(m[:4]), int(m[5:7])
    return f"{y - (mo == 1):04d}-{(mo - 2) % 12 + 1:02d}"


def _pi4(p):
    """PI4 fürs Plugin (1.8.255, Plugin 1.3.0): Minuten mit PI4, davon Rufzeichen erkannt, bester PI4-Wert, wann zuletzt
    erkannt; seit 1.8.258 (Plugin 1.4.0) die Zustandsmeldungen des Monats (Code und Zeit, höchstens 5, neueste zuerst).
    Nicht: Zeitversatz oder Trägerablage (für die Webseite ohne Nutzen)."""
    last = p.get("last") or {}
    out = {"n": int(p.get("n") or 0), "found": int(p.get("found") or 0),
           "best": None if p.get("best") is None else round(p["best"], 1), "last": last.get("t")}
    st = [{"t": int(x["t"]), "code": x["code"]} for x in (p.get("status") or [])[:5]]
    if st:
        out["status"] = st
    return out


def payload(month, settings, db=None):
    """Monat fürs Plugin: Baken (ohne Entfernung/Richtung), Zellen der Matrix, Details je Bake und Band."""
    import beacons as BC
    c = BC.cfg(settings)
    mx = BC.matrix(month, db)
    beacons, seen = [], set()
    if c["ncdxf"] or any(call in mx for call in BC.CALLS):
        for call, place, de, en, loc in BC.BEACONS:
            beacons.append({"call": call, "kind": "ncdxf", "place": place, "country": de, "country_en": en, "loc": loc,
                            "off": call in BC.OFF_AIR})
            seen.add(call)
    heard = lambda call, band=None: any((v or {}).get("heard") for b, v in (mx.get(call) or {}).items() if band in (None, b))
    for e in c["entries"]:
        if not e.get("on") and not heard(e["call"], BC.band_of(e["f"])):
            seen.add(e["call"])                                # 1.8.270: am Pi aus und im Monat nie gehört → nicht zeigen
            continue
        beacons.append({"call": e["call"], "kind": "pool", "band": BC.band_of(e["f"]), "f": e["f"], "loc": e.get("loc") or "",
                        "qth": e.get("qth") or "", **({"mgm": "PI4"} if e.get("mgm") == "PI4" else {})})
        seen.add(e["call"])
    for call, bands in sorted(mx.items()):                     # Messungen von Baken, die nicht mehr im Pool stehen
        if call not in seen and heard(call):                   # 1.8.270: nur, wenn im Monat gehört
            for band in sorted(bands, key=BC.band_rank):
                beacons.append({"call": call, "kind": "pool", "band": band, "gone": True})
            seen.add(call)
    details = {}
    for call in mx:
        d = BC.detail(call, month, db)
        details[call] = {band: {"days": v["days"], "hours": {str(h): o for h, o in v["hours"].items()}, "last_heard": v["last_heard"],
                                **({"h24": v["h24"]} if v.get("h24") else {}),
                                **({"cw": v["cw"]} if v.get("cw") else {}),      # 1.8.299: CW-Kennung {n, found, last, wpm}
                                **({"pi4": _pi4(v["pi4"])} if v.get("pi4") else {})}
                         for band, v in d["bands"].items()}
    try:
        import station as STN
        name = STN.name(settings)
    except Exception:
        name = "Hesperos DX"
    try:
        ver = (BASE / "VERSION").read_text().strip()
    except OSError:
        ver = "?"
    import publish as PUB
    pc = PUB.cfg(settings)
    meta = BC.month_meta(month, db)
    # Steckbrief (1.8.248): Ortsbeschreibung, Locator nur so genau wie eingestellt (Vorgabe: keiner), Empfänger,
    # Bänder, letzte Messung, erster Tag. Nie: Entfernung oder Richtung zu den Baken.
    loc = str(settings.get("my_locator") or "").strip()
    prec = pc.get("loc_prec") or 0
    loc = loc[:prec] if prec in (4, 6) and len(loc) >= prec else ""
    loc = loc[:2].upper() + loc[2:4] + loc[4:6].lower() if loc else ""
    station = {"call": settings.get("my_call") or "", "name": name, "site": pc.get("site") or "", "loc": loc,
               "receivers": [d for d in ("rtlsdr", "pmsdr", "trx") if d in meta["devs"]], "bands": meta["bands"],
               "last": meta["last"], "first_day": meta["first_day"]}
    return {"v": 1, "month": month, "generated": int(time.time()), "version": ver,
            "station": station,
            "ncdxf_bands": list(BC.BAND_NAMES), "beacons": beacons, "cells": mx, "details": details}


def _post(c, path, obj, timeout=40):
    import publish as PUB
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(c["url"] + ROUTE + path, data=body, method="POST",
                                 headers={**PUB._auth(c), "User-Agent": UA, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}"), len(body)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("message")
        except Exception:
            msg = None
        hint = {401: "Benutzer oder Anwendungspasswort falsch",
                403: "dieser Benutzer darf keine Baken schicken (Rolle SSTV-Melder oder Baken-Melder)",
                404: "Plugin „Hesperos DX Baken“ nicht gefunden – installiert und aktiviert?"}.get(e.code)
        raise RuntimeError(f"HTTP {e.code}: {hint or msg or e.reason}")
    except urllib.error.URLError as e:
        raise ConnectionError(f"Webseite nicht erreichbar ({e.reason})")
    except (TimeoutError, socket.timeout):
        raise ConnectionError("Webseite antwortet nicht (Zeitüberschreitung)")


def ping(settings):
    """Verbindung zum Baken-Plugin prüfen (1.8.248, „Verbindung prüfen“): darf dieser Benutzer Baken schicken?"""
    import publish as PUB
    c = PUB.cfg(settings)
    if not (c["url"] and c["user"] and c["app_password"]):
        raise ValueError("Adresse, Benutzer und Anwendungspasswort eintragen")
    req = urllib.request.Request(c["url"] + ROUTE + "/ping", headers={**PUB._auth(c), "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        hint = {401: "Benutzer oder Anwendungspasswort falsch",
                403: "dieser Benutzer darf keine Baken schicken (Rolle SSTV-Melder oder Baken-Melder)",
                404: "Plugin „Hesperos DX Baken“ nicht gefunden – installiert und aktiviert?"}.get(e.code)
        raise RuntimeError(f"HTTP {e.code}: {hint or e.reason}")
    except urllib.error.URLError as e:
        raise ConnectionError(f"Webseite nicht erreichbar ({e.reason})")
    except (TimeoutError, socket.timeout):
        raise ConnectionError("Webseite antwortet nicht (Zeitüberschreitung)")


def send(month, settings, log=None):
    """Einen Monat schicken. → Antwort des Plugins; Fehler als Ausnahme (Monat bleibt vorgemerkt)."""
    import publish as PUB
    c = PUB.cfg(settings)
    if not (c["url"] and c["user"] and c["app_password"]):
        raise ValueError("Adresse, Benutzer und Anwendungspasswort eintragen (Einstellungen → Webseite (WordPress))")
    st = _state()
    try:
        r, size = _post(c, "/month", payload(month, settings))
    except Exception as e:
        st["pending"] = sorted(set(st.get("pending") or []) | {month})[-3:]
        st["last"] = {"t": int(time.time()), "month": month, "ok": False, "error": str(e)[:200]}
        _save_state(st)
        if log:
            log("WARN", "beacon_web_failed", month=month, error=str(e)[:200])
        raise
    st.setdefault("sent", {})[month] = int(time.time())
    st["sent"] = dict(sorted(st["sent"].items())[-6:])
    st["pending"] = [m for m in (st.get("pending") or []) if m != month]
    st["last"] = {"t": int(time.time()), "month": month, "ok": True, "beacons": r.get("beacons")}
    _save_state(st)
    if log:
        log("INFO", "beacon_web_sent", month=month, beacons=r.get("beacons"), kb=round(size / 1024, 1))
    return r


def resend(months):
    """Schon geschickte Monate wieder vormerken, weil sich ihre Zahlen geändert haben (1.8.278) – gehen mit dem nächsten
    after_round hinaus."""
    st = _state()
    again = set(months) & set(st.get("sent") or {})
    if again:
        st["pending"] = sorted(set(st.get("pending") or []) | again)[-6:]
        _save_state(st)


def after_round(settings, now=None, log=None):
    """Nach einer Bakenrunde: laufender Monat, beim Monatswechsel der letzte, dazu alles noch Vorgemerkte."""
    if not enabled(settings):
        return []
    now = now or time.time()
    month = time.strftime("%Y-%m", time.gmtime(now))
    st = _state()
    months = set(st.get("pending") or []) | {month}
    sent = st.get("sent") or {}
    if sent and max(sent) < month:
        months.add(_prev_month(month))                         # Monatswechsel: der letzte geht vollständig mit
    done = []
    for m in sorted(months):
        try:
            send(m, settings, log)
            done.append(m)
        except Exception:
            pass
    return done
