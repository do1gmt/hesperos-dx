#!/usr/bin/env python3
"""SSTV-Termine: wann die ISS (und andere Satelliten) Bilder senden.

Eine offizielle, maschinenlesbare Liste gibt es nicht. Darum einmal am Tag zwei öffentliche Quellen auswerten und
dazu die eigenen Einträge und den eigenen Empfang:

  - Libre-Space-Forum (Discourse, RSS der Kategorie „Satellites & Observations“): Themen heißen seit Jahren
    „ISS SSTV Event - from 2026-05-08 to 2026-05-12“ – verlässliche Tage, keine Uhrzeiten.
  - AMSAT-UK (WordPress-RSS): „An SSTV event on the ISS is scheduled to begin on Thursday October 22, 2026 around
    15:10 UTC and will end on Monday October 26, 2026 at 17:45 UTC.“ – mit Uhrzeiten.
  - eigene Einträge (Einstellungen „sstv_events_manual“), z. B. für Aktionen anderer Satelliten – oder (ab 1.8.79)
    für Bodenstationen auf Kurzwelle/UKW wie den „NY SSTV Marathon“: Art „ground“, Bezeichnung statt Satellit,
    mehrere Frequenzen („freqs“); eigener Empfang zählt dann SSTV-Treffer auf diesen Frequenzen.
  - eigener Empfang: SSTV-Bilder der letzten 48 h je Satellitenkanal („läuft gerade“, auch ohne Ankündigung).

Termine derselben Quelle bzw. desselben Satelliten, die sich überschneiden, werden zusammengeführt: Uhrzeiten aus der
genauesten Quelle, alle Links zur Ankündigung bleiben. Fällt eine Quelle aus, bleiben ihre zuletzt geholten Termine.
Geschrieben wird data/sstv_events.json höchstens einmal je Abruf (Speicherkarte schonen).
"""
import html
import json
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from calendar import timegm
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "data" / "sstv_events.json"
SETTINGS = BASE / "config" / "web_settings.json"
REFRESH_S = 86400
KEEP_ENDED_S = 3 * 86400            # beendete Termine noch 3 Tage zeigen (Bilder einreichen, Diplom)
SOURCES = {
    "libre": {"name": "Libre-Space-Forum", "url": "https://community.libre.space/c/satellites-observations/16.rss"},
    "amsatuk": {"name": "AMSAT-UK", "url": "https://amsat-uk.org/feed/"},
}
UA = "HesperosDX/1.0 (+https://github.com/do1gmt/hesperos-dx; SSTV event calendar)"
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTHS.update({"mär": 3, "mai": 5, "okt": 10, "dez": 12})
FREQ_RX = re.compile(r"\b(14[45]\.\d{2,3}|43[5-8]\.\d{2,3})\s*MHz", re.I)
MODE_RX = re.compile(r"\b(PD[\s-]?(?:90|120|180)|Robot[\s-]?(?:36|72)|Scottie[\s-]?(?:1|2|DX)|Martin[\s-]?[12])\b", re.I)


def _log(level, event, **d):
    try:
        from applog import log
        log(level, "sstv_events", event, **d)
    except Exception:
        pass


def _get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(3_000_000)


def _text(s):
    """HTML einer Feed-Beschreibung zu schlichtem Text."""
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t\xa0]+", " ", html.unescape(s)).strip()


def _items(xml_bytes):
    """RSS-Einträge: [{title, link, text}]."""
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.iter("item"):
        g = lambda tag: (it.findtext(tag) or "")
        body = it.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or g("description")
        out.append({"title": html.unescape(g("title")).strip(), "link": g("link").strip(), "text": _text(body)})
    return out


def _day(y, m, d, hm=None):
    hh, mm = (int(x) for x in hm.split(":")) if hm else (0, 0)
    return timegm((int(y), int(m), int(d), hh, mm, 0, 0, 0, 0))


def _details(text):
    f = FREQ_RX.search(text or "")
    m = MODE_RX.search(text or "")
    return (f.group(1) if f else ""), (_mode_name(m.group(1)) if m else "")


def _mode_name(s):
    """„pd-120“ → „PD120“, „robot36“ → „Robot 36“, „scottie 1“ → „Scottie 1“."""
    k = re.sub(r"[\s-]+", "", s or "").lower()
    for pre, name in (("pd", "PD"), ("robot", "Robot "), ("scottie", "Scottie "), ("martin", "Martin ")):
        if k.startswith(pre):
            return (name + k[len(pre):].upper()).strip()
    return s


# ---------------------------------------------------------------- Quellen auswerten
TITLE_RX = re.compile(r"SSTV.*?(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}:\d{2}))?\s*(?:UTC)?\s*(?:to|bis|-|–)\s*"
                      r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}:\d{2}))?", re.I)


def parse_libre(items):
    """Forum: „ISS SSTV Event - from 2026-05-08 to 2026-05-12“ (auch mit Uhrzeiten, auch andere Satelliten)."""
    out = []
    for it in items:
        m = TITLE_RX.search(it["title"])
        if not m:
            continue
        y1, m1, d1, t1, y2, m2, d2, t2 = m.groups()
        sat = it["title"][:it["title"].upper().find("SSTV")].strip(" -–:") or "ISS"
        freq, mode = _details(it["text"])
        out.append({"sat": sat, "start": _day(y1, m1, d1, t1), "end": _day(y2, m2, d2, t2 or "23:59"),
                    "dates_only": not (t1 and t2), "freq": freq, "mode": mode, "title": it["title"],
                    "links": [it["link"]] if it["link"] else [], "source": "libre"})
    return out


_DATE = (r"(?:(?:mon|tue|wed|thu|fri|sat|sun)\w*,?\s+)?"
         r"(?:(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+(?P<m1>[a-zäöü]{3,})\.?,?|(?P<m2>[a-zäöü]{3,})\.?\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?,?)"
         r"\s+(?P<y>\d{4}),?\s+(?:at\s+|around\s+|approximately\s+|at\s+approximately\s+|about\s+|~\s*)*(?P<t>\d{1,2}:\d{2})\s*UTC")
DT_RX = re.compile(_DATE, re.I)


def _dt(m):
    mon = (m.group("m1") or m.group("m2") or "")[:3].lower()
    if mon not in MONTHS:
        return None
    try:
        return _day(m.group("y"), MONTHS[mon], m.group("d1") or m.group("d2"), m.group("t"))
    except (ValueError, OverflowError):
        return None


def parse_amsatuk(items):
    """AMSAT-UK: Satz mit Beginn und Ende samt Uhrzeit („begin on … 15:10 UTC and will end on … 17:45 UTC“)."""
    out = []
    for it in items:
        if not re.search(r"SSTV|slow scan", it["title"] + " " + it["text"], re.I):
            continue
        sents = re.split(r"(?<=[.!])\s+|\n", it["text"])
        # zuerst Sätze, die selbst SSTV nennen; sonst jeder Satz mit Beginn und Ende (der Beitrag handelt von SSTV)
        sents = [x for x in sents if re.search(r"SSTV|slow scan", x, re.I)] + [x for x in sents if not re.search(r"SSTV|slow scan", x, re.I)]
        for sent in sents:
            if not re.search(r"begin|began|start|kick", sent, re.I):
                continue
            ds = [x for x in (_dt(m) for m in DT_RX.finditer(sent)) if x]
            if len(ds) >= 2 and ds[1] > ds[0]:
                freq, mode = _details(it["text"])
                sat = "ISS" if re.search(r"\bISS\b|space station", it["title"] + " " + it["text"], re.I) else it["title"].split()[0]
                out.append({"sat": sat, "start": ds[0], "end": ds[1], "dates_only": False, "freq": freq, "mode": mode,
                            "title": it["title"], "links": [it["link"]] if it["link"] else [], "source": "amsatuk"})
                break
    return out


PARSERS = {"libre": parse_libre, "amsatuk": parse_amsatuk}


# ---------------------------------------------------------------- Zusammenführen
def _same(a, b):
    """Derselbe Termin: derselbe Satellit (ISS ~ ISS), Zeiträume überschneiden sich (Tagesgrenzen großzügig).
    Termine von Bodenstationen (ohne Satellit) werden nie zusammengelegt."""
    if not a.get("sat") or not b.get("sat"):
        return False
    na, nb = a["sat"].upper().split()[0] if a["sat"] else "", b["sat"].upper().split()[0] if b["sat"] else ""
    return na == nb and a["start"] <= b["end"] + 86400 and b["start"] <= a["end"] + 86400


def merge(events):
    out = []
    for e in sorted(events, key=lambda x: x["start"]):
        for o in out:
            if _same(o, e):
                if o["dates_only"] and not e["dates_only"]:          # genaue Uhrzeiten gewinnen
                    o.update(start=e["start"], end=e["end"], dates_only=False)
                o["links"] = o["links"] + [l for l in e["links"] if l not in o["links"]]
                o["sources"] = sorted(set(o.get("sources", [o.get("source")])) | {e.get("source")})
                o["freq"] = o["freq"] or e["freq"]
                o["mode"] = o["mode"] or e["mode"]
                break
        else:
            out.append(dict(e, sources=[e.get("source")]))
    for e in out:
        key = e["sat"].split()[0].lower() if e["sat"] else re.sub(r"\W+", "", (e.get("title") or "x").lower())[:20] or "x"
        e["id"] = f"{key}-{time.strftime('%Y%m%d', time.gmtime(e['start']))}"
        e["name"] = e["sat"] or e.get("title") or "SSTV"           # Anzeige: Satellit oder Bezeichnung
        e.setdefault("kind", "sat" if e["sat"] else "ground")
        e.setdefault("freqs", [e["freq"]] if e.get("freq") else [])
    return out


# Anrufrufrequenzen für SSTV am Boden (kHz-genau, in MHz) – Auswahl im Dashboard; MP-N nur auf den Sonderfrequenzen
GROUND_FREQS = ["3.730", "3.733", "7.165", "7.171", "14.227", "14.230", "14.233", "14.235", "21.337", "21.340",
                "28.680", "50.300", "144.500", "433.700"]
GROUND_FREQS_MPN = ["10.132", "10.144", "18.117", "24.927"]
MODES = ["PD120", "PD180", "PD90", "Robot 36", "Robot 72", "Martin 1", "Martin 2", "Scottie 1", "Scottie 2",
         "Scottie DX", "MP-73N", "MP-110N", "MP-140N", "verschiedene"]


def sat_choices():
    """Satelliten mit SSTV für die Auswahl beim Eintragen: [{name, freqs}] (ISS: 145.800 und 437.550)."""
    try:
        import satellites as SAT
    except Exception:
        return [{"name": "ISS", "freqs": ["145.800", "437.550"]}]
    out = {}
    for c in SAT.SATELLITES:
        if not c.get("sstv"):
            continue
        name = SAT.OBJECTS.get(c["norad"], c["id"])
        name = "ISS" if c["norad"] == 25544 else name
        out.setdefault(name, []).append(f"{c['center_hz'] / 1e6:.3f}")
    return [{"name": k, "freqs": sorted(set(v), key=float)} for k, v in out.items()]


# ---------------------------------------------------------------- Abrufen und Lesen
def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"events": {}, "sources": {}}


def refresh(force=False, fetch=_get):
    """Quellen abrufen, wenn fällig (oder erzwungen). Fehler einer Quelle lassen deren letzte Termine stehen."""
    st = load()
    if not force and time.time() - float(st.get("fetched", 0)) < REFRESH_S:
        return st
    st.setdefault("events", {}); st.setdefault("sources", {})
    for key, src in SOURCES.items():
        info = st["sources"].setdefault(key, {})
        try:
            evs = PARSERS[key](_items(fetch(src["url"])))
            # nur Termine, die noch nicht lange vorbei sind (die Feeds reichen weit zurück)
            evs = [e for e in evs if e["end"] > time.time() - 30 * 86400]
            st["events"][key] = evs
            info.update(ok_at=time.time(), error=None, n=len(evs))
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:200]
            if info.get("error") != err:
                _log("WARN", "sstv_events_source_failed", source=src["name"], error=err)
            info.update(error=err, tried=time.time())
    st["fetched"] = time.time()
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)
    _log("INFO", "sstv_events_fetched", **{k: (v.get("n") if not v.get("error") else "Fehler") for k, v in st["sources"].items()})
    return st


def manual(settings=None):
    if settings is None:
        try:
            settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except Exception:
            settings = {}
    out = []
    for i, m in enumerate(settings.get("sstv_events_manual") or []):
        try:
            ground = m.get("kind") == "ground"
            freqs = [str(f) for f in (m.get("freqs") or ([m["freq"]] if m.get("freq") else []))]
            out.append({"sat": "" if ground else (m.get("sat") or "ISS"), "kind": "ground" if ground else "sat",
                        "start": float(m["start"]), "end": float(m["end"]),
                        "dates_only": bool(m.get("dates_only")), "freq": freqs[0] if freqs else "", "freqs": freqs,
                        "mode": m.get("mode", ""), "title": m.get("title") or "",
                        "links": [m["link"]] if m.get("link") else [], "source": "manual", "manual_index": i})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _freq(v):
    """„14230“ (kHz), „14,230“ oder „14.230“ (MHz) → „14.230“ (MHz, drei Stellen)."""
    try:
        f = float(str(v).strip().replace(",", ".").replace(" ", ""))
    except ValueError:
        raise ValueError(f"Frequenz unklar: {v}")
    if f > 1000:                                            # in kHz eingegeben
        f /= 1000.0
    if not 1.0 <= f <= 1300.0:
        raise ValueError(f"Frequenz außerhalb 1–1300 MHz: {v}")
    return f"{f:.3f}"


def clean_manual(item):
    """Eintrag aus dem Dashboard prüfen: Art (Satellit/Bodenstation), Satellit bzw. Bezeichnung, Beginn/Ende (UTC,
    Datum oder Datum+Uhrzeit), Frequenzen, Modus, Link."""
    ground = item.get("kind") == "ground"
    sat = "" if ground else str(item.get("sat") or "").strip()[:40]
    if not ground and not sat:
        raise ValueError("Satellit fehlt")
    if ground and not str(item.get("title") or "").strip():
        raise ValueError("Bezeichnung fehlt (z. B. NY SSTV Marathon)")

    def ts(v, end=False):
        v = str(v or "").strip()
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}:\d{2}))?", v)
        if not m:
            raise ValueError("Zeit als JJJJ-MM-TT oder JJJJ-MM-TT HH:MM")
        return _day(*m.groups()[:3], m.group(4) or ("23:59" if end else None)), not m.group(4)
    s, s_day = ts(item.get("from"))
    e, e_day = ts(item.get("to"), end=True)
    if e <= s:
        raise ValueError("Ende liegt vor dem Beginn")
    link = str(item.get("link") or "").strip()
    if link and not re.fullmatch(r"https?://\S{3,300}", link):
        raise ValueError("Link muss mit http:// oder https:// beginnen")
    raw = item.get("freqs")
    if raw is None:
        raw = [item.get("freq")] if str(item.get("freq") or "").strip() else []
    if isinstance(raw, str):
        raw = re.split(r"[;\s]+|,(?=\s)", raw)
    freqs = []
    for f in raw:
        if str(f).strip():
            f = _freq(f)
            if f not in freqs:
                freqs.append(f)
    if len(freqs) > 30:
        raise ValueError("Höchstens 30 Frequenzen")
    mode = str(item.get("mode") or "").strip()[:20]
    return {"kind": "ground" if ground else "sat", "sat": sat, "start": s, "end": e, "dates_only": s_day and e_day,
            "freq": freqs[0] if freqs else "", "freqs": freqs, "mode": _mode_name(mode) if mode else "",
            "title": str(item.get("title") or "")[:80], "link": link}


def events(now=None, settings=None):
    """Alle Termine (Quellen + eigene), zusammengeführt, mit Zustand: läuft / kommt / vorbei – ohne lang Vergangenes."""
    now = now or time.time()
    st = load()
    allev = [e for evs in (st.get("events") or {}).values() for e in evs] + manual(settings)
    out = []
    for e in merge(allev):
        if e["end"] < now - KEEP_ENDED_S:
            continue
        e["state"] = "running" if e["start"] <= now <= e["end"] else ("upcoming" if e["start"] > now else "ended")
        out.append(e)
    out.sort(key=lambda e: ({"running": 0, "upcoming": 1, "ended": 2}[e["state"]], e["start"]))
    return out


def status():
    st = load()
    return {"fetched": st.get("fetched"),
            "sources": [{"key": k, "name": SOURCES[k]["name"], "url": SOURCES[k]["url"], **(st.get("sources") or {}).get(k, {})}
                        for k in SOURCES]}


def received(db, hours=48, now=None):
    """Eigener Empfang: SSTV-Bilder je Satellitenkanal in den letzten Stunden – [{id, label, last, n}]."""
    now = now or time.time()
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - hours * 3600))
    try:
        rows = db.execute("""SELECT p.segment_id, COUNT(*) n, MAX(s.time) last FROM peak p JOIN scan s ON s.id = p.scan_id
                             WHERE p.mode = 'sstv' AND s.band = 'Satelliten' AND s.time >= ? GROUP BY p.segment_id""",
                          (since,)).fetchall()
    except Exception:
        return []
    try:
        import satellites as SAT
        labels = {c["id"]: c.get("label", c["id"]) for c in SAT.SATELLITES}
    except Exception:
        labels = {}
    return sorted(({"id": r[0], "label": labels.get(r[0], r[0]), "n": r[1], "last": r[2]} for r in rows if r[0]),
                  key=lambda x: x["last"], reverse=True)


def received_in(db, ev):
    """Wie viele SSTV-Bilder habe ich während dieses Termins selbst empfangen (gleicher Satellit; bei Bodenstationen:
    SSTV-Treffer auf einer der Frequenzen, ±5 kHz)?"""
    if ev.get("kind") == "ground" or not ev.get("sat"):
        fq = []
        for f in ev.get("freqs") or []:
            try:
                fq.append(float(f) * 1e6)
            except ValueError:
                pass
        if not fq:
            return 0
        a = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ev["start"]))
        b = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ev["end"]))
        cond = " OR ".join("ABS(p.rf_hz - ?) <= 5000" for _ in fq)
        try:
            return db.execute(f"""SELECT COUNT(*) FROM peak p JOIN scan s ON s.id = p.scan_id WHERE p.mode = 'sstv'
                                  AND s.time BETWEEN ? AND ? AND ({cond})""", (a, b, *fq)).fetchone()[0]
        except Exception:
            return 0
    sat = (ev.get("sat") or "").upper().split()[0] if ev.get("sat") else ""
    try:
        import satellites as SAT
        ids = [c["id"] for c in SAT.SATELLITES if c.get("sstv") and (c["id"].upper().startswith(sat) or sat in c.get("label", "").upper())]
    except Exception:
        ids = []
    if not ids:
        return 0
    a = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ev["start"] - 3600))
    b = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ev["end"] + 3600))
    try:
        return db.execute(f"""SELECT COUNT(*) FROM peak p JOIN scan s ON s.id = p.scan_id WHERE p.mode = 'sstv'
                              AND s.time BETWEEN ? AND ? AND p.segment_id IN ({','.join('?' * len(ids))})""",
                          (a, b, *ids)).fetchone()[0]
    except Exception:
        return 0



# ---------------------------------------------------------------- Alarm (1.8.39)
ALERTS = BASE / "data" / "sstv_alerts.json"
ALERT_BEFORE_DEFAULT = 30                    # Minuten Vorwarnung (0 = nur zu Beginn)
ALERT_BEFORE_CHOICES = (0, 15, 30, 60, 120)


def alert_before(settings=None):
    settings = settings if settings is not None else _settings()
    try:
        v = int(settings.get("sstv_alert_before_min", ALERT_BEFORE_DEFAULT))
    except (TypeError, ValueError):
        v = ALERT_BEFORE_DEFAULT
    return v if v in ALERT_BEFORE_CHOICES else ALERT_BEFORE_DEFAULT


def _settings():
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _ekey(e):
    return f"{e.get('sat') or e.get('title')}|{int(e['start'])}"


def _when(t, dates_only=False):
    """„Do 26.11. 18:00 UTC (19:00 Ortszeit)“ – bei Terminen ohne Uhrzeit nur der Tag."""
    wd = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    g = time.gmtime(t)
    day = f"{wd[g.tm_wday]} {g.tm_mday:02d}.{g.tm_mon:02d}."
    if dates_only:
        return day
    lt = time.localtime(t)
    loc = f" ({lt.tm_hour:02d}:{lt.tm_min:02d} Ortszeit)" if (lt.tm_hour, lt.tm_min) != (g.tm_hour, g.tm_min) else ""
    return f"{day} {g.tm_hour:02d}:{g.tm_min:02d} UTC{loc}"


def alert_tick(now=None, settings=None, raise_event=None, log=None):
    """Vom Zeitplaner (jede Minute): SSTV-Termin meldet sich vorher (eingestellte Vorwarnung) und zu Beginn – je
    Termin einmal, als Hinweis-Ereignis „sstv“ (Einstellungen → Benachrichtigungen → „SSTV-Termin“, kommt immer
    sofort). Steht „Satelliten“ bei den Bändern nicht an, sagt die Meldung, dass dann nicht aufgenommen wird.
    Rückgabe: Liste der gemeldeten (art, termin)."""
    now = now or time.time()
    settings = settings if settings is not None else _settings()
    before = alert_before(settings)
    try:
        done = json.loads(ALERTS.read_text(encoding="utf-8"))
    except Exception:
        done = {}
    if raise_event is None:
        import notices as NT
        raise_event = NT.event
    sat_on = "Satelliten" in (settings.get("selected_bands") or [])
    sent, changed = [], False
    for e in events(now, settings):
        if e["state"] == "ended":
            continue
        k = _ekey(e)
        d = done.get(k) or {}
        ground = e.get("kind") == "ground" or not e.get("sat")
        fq = e.get("freqs") or ([e["freq"]] if e.get("freq") else [])
        fqt = (", ".join(fq[:6]) + (" …" if len(fq) > 6 else "") + " MHz") if fq else ""
        det = " · ".join(x for x in (e.get("title") if e.get("title") and e.get("title") != e.get("sat") and not ground else "",
                                      fqt, e.get("mode") or "") if x)
        name = e.get("sat") or e.get("title") or "SSTV"
        # Satelliten-Hinweis nur bei Satelliten-Terminen (Bodenstationen hört der Kurzwellen-Scan bzw. Live)
        rec = "" if sat_on or ground else (" Achtung: „Satelliten“ ist bei Bänder & Betriebsarten aus – Hesperos DX "
                                           "nimmt so nichts auf.")
        fix_sat = "" if sat_on or ground else "Scan → Bänder & Betriebsarten: „Satelliten“ einschalten."
        if e["state"] == "running" and not d.get("start"):
            raise_event("sstv", "info", "satellite", f"SSTV läuft jetzt: {name}",
                        f"{det + ' · ' if det else ''}bis {_when(e['end'], e.get('dates_only')).rstrip('.')}.{rec}",
                        fix=fix_sat)
            d["start"] = int(now); d.setdefault("pre", int(now))
            sent.append(("start", e)); changed = True
        elif e["state"] == "upcoming" and before and not d.get("pre") and not e.get("dates_only") \
                and e["start"] - now <= before * 60:
            mins = max(1, round((e["start"] - now) / 60))
            raise_event("sstv", "info", "satellite", f"SSTV in {mins} min: {name}",
                        f"Beginn {_when(e['start'])}{' · ' + det if det else ''}.{rec}",
                        fix=fix_sat)
            d["pre"] = int(now)
            sent.append(("pre", e)); changed = True
        if d:
            done[k] = dict(d, end=int(e["end"]))
    for k in [k for k, v in done.items() if v.get("end", 0) < now - KEEP_ENDED_S]:
        done.pop(k); changed = True
    if changed:
        try:
            ALERTS.parent.mkdir(parents=True, exist_ok=True)
            tmp = ALERTS.with_suffix(".tmp")
            tmp.write_text(json.dumps(done), encoding="utf-8")
            os.replace(tmp, ALERTS)
        except OSError:
            pass
        if log:
            for kind, e in sent:
                log("INFO", "sstv_events", "sstv_alert", kind=kind, sat=e.get("sat") or e.get("title"))
    return sent

if __name__ == "__main__":
    import sys
    st = refresh(force="--force" in sys.argv)
    for e in events():
        print(e["state"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(e["start"])), "–",
              time.strftime("%Y-%m-%d %H:%M", time.gmtime(e["end"])), e["sat"], e["freq"], e["mode"], " ".join(e["links"]))
