#!/usr/bin/env python3
"""Steckbrief eines MeshCore-Nodes als PDF (1.8.225) – dieselben Angaben wie die Karte im Dashboard (Empfang →
MeshCore → Node antippen), gebaut auf dem Pi mit minipdf (ohne Zusatzpakete), nur beim Antippen von „⬇ PDF“.

Enthält, was die Karte zeigt: Entfernung, Position, zuerst/zuletzt gehört, Adverts, SNR, RSSI, Sprünge, über wen er
meist kommt, Route und Wege der letzten 30 Tage, die beiden Verlaufskurven, die Uhr des Nodes, den ganzen öffentlichen
Schlüssel, frühere Namen, gespeicherte Telemetrie, Status, Nachbarn, Eigentümer und Ping, die letzten Nachrichten von
ihm (ohne private Kanäle – deren Inhalt verlässt den Pi nie) und deine Notiz. Emoji in Namen fallen weg (die
Standardschriften haben sie nicht), die Karte mit den Kacheln aus dem Internet auch."""
import time
from datetime import datetime

import minipdf as M

L, R, TOP, BOTTOM = 42.0, M.PAGE_W - 42.0, 50.0, M.PAGE_H - 46.0
KEY_W = 128.0
INK, MUTED, LINE, ACCENT, SHADE = (31, 41, 51), (100, 110, 120), (205, 212, 220), (15, 118, 110), (234, 243, 242)
WD = {"de": ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"], "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}
TELEM = {"voltage": ("Spannung", "Voltage"), "temperature": ("Temperatur", "Temperature"), "humidity": ("Luftfeuchte", "Humidity"),
         "pressure": ("Luftdruck", "Pressure"), "illuminance": ("Helligkeit", "Light"), "percentage": ("Anteil", "Percentage"),
         "current": ("Strom", "Current"), "power": ("Leistung", "Power"), "energy": ("Energie", "Energy"),
         "altitude": ("Höhe", "Altitude"), "analog_in": ("Analogwert", "Analog value"), "digital_in": ("Digitaleingang", "Digital input"),
         "presence": ("Anwesenheit", "Presence"), "concentration": ("Konzentration", "Concentration"),
         "distance": ("Entfernung", "Distance"), "direction": ("Richtung", "Direction"), "frequency": ("Frequenz", "Frequency"),
         "switch": ("Schalter", "Switch"), "gps": ("GPS-Position", "GPS position")}
TYPES_DE = {"Companion": "Companion", "Repeater": "Repeater", "Room": "Raum", "Sensor": "Sensor"}


class _W:
    """Schreibt den Steckbrief von oben nach unten, mit Seitenumbruch."""

    def __init__(self, doc, en, settings):
        self.d, self.en, self.st, self.y = doc, en, settings, TOP

    def T(self, de, en):
        return en if self.en else de

    # ---- Zahlen und Zeiten wie im Dashboard
    def dn(self, v, n=None):
        """Wie im Dashboard (JavaScript toFixed): halbe Stellen aufrunden – 5,25 → 5,3 (Python runden hieße 5,2)."""
        if v is None or v == "":
            return ""
        if n is not None:
            from decimal import Decimal, ROUND_HALF_UP
            s = str(Decimal(repr(float(v))).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP))
        else:
            s = str(int(v)) if float(v) == int(float(v)) else str(v)
        return s if self.en else s.replace(".", ",")

    def snr(self, v):
        return "–" if v is None else ("+" if v > 0 else "") + self.dn(v, 1) + " dB"

    def num(self, v):
        if v is None:
            return "–"
        s = f"{int(v):,}"
        return s if self.en else s.replace(",", ".")

    def dur(self, s):
        if s is None:
            return "–"
        return (f"{round(s / 60)} min" if s < 3600 else f"{self.dn(s / 3600, 1)} h" if s < 172800
                else f"{round(s / 86400)} {self.T('Tage', 'days')}")

    def when(self, x, year=True):
        """ISO-Zeit oder Unix-Zeit → „Mi 16.12.2026 21:25 MEZ“ in der eingestellten Zeit (UTC oder Ortszeit)."""
        import timefmt as TF
        if x is None or x == "":
            return ""
        try:
            t = float(x) if isinstance(x, (int, float)) else datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return str(x)
        s = TF.struct(t, self.st)
        wd = WD["en" if self.en else "de"][s.tm_wday]
        return f"{wd} {time.strftime('%d.%m.%Y %H:%M' if year else '%d.%m. %H:%M', s)} {TF.label(t, self.st)}"

    # ---- Bausteine
    def need(self, h):
        if self.y + h > BOTTOM:
            self.d.new_page()
            self.y = TOP

    def title(self, name, sub):
        self.d.text(L, self.y + 14, name, "F2", 17, INK)
        self.y += 22
        self.d.text(L, self.y + 9, sub, "F1", 9.5, MUTED)
        self.y += 15
        self.d.line(L, self.y, R, self.y, 1.2, ACCENT)
        self.y += 10

    def row(self, key, value, mono=False):
        """Eine Zeile Schlüssel/Wert; value darf mehrere Absätze haben (Liste oder \\n)."""
        if value is None or value == "" or value == []:
            return
        paras = value if isinstance(value, list) else [value]
        font, size, lh = ("F3", 8.6, 11.0) if mono else ("F1", 9.4, 12.0)
        lines = []
        for p in paras:
            ws = M.wrap(p, R - L - KEY_W, font, size)
            lines += [(w, i > 0) for i, w in enumerate(ws)]
        klines = M.wrap(key, KEY_W - 8, "F2", 9.4)
        h = max(len(lines) * lh, len(klines) * 12.0) + 6
        if h > BOTTOM - TOP:                                     # sehr lang: Zeile für Zeile über Seiten
            self._long_row(klines, lines, font, size, lh)
            return
        self.need(h)
        for i, k in enumerate(klines):
            self.d.text(L, self.y + 11 + i * 12, k, "F2", 9.4, INK)
        for i, (w, cont) in enumerate(lines):
            self.d.text(L + KEY_W + (8 if cont and len(paras) > 1 else 0), self.y + 11 + i * lh, w, font, size, INK)
        self.y += h
        self.d.line(L, self.y - 2, R, self.y - 2, 0.4, LINE)

    def _long_row(self, klines, lines, font, size, lh):
        self.need(lh * 3)
        for i, k in enumerate(klines):
            self.d.text(L, self.y + 11 + i * 12, k, "F2", 9.4, INK)
        for w, cont in lines:
            self.need(lh + 2)
            self.d.text(L + KEY_W + (8 if cont else 0), self.y + 11, w, font, size, INK)
            self.y += lh
        self.y += 6
        self.d.line(L, self.y - 2, R, self.y - 2, 0.4, LINE)

    def section(self, head, when=""):
        self.need(40)
        self.y += 8
        self.d.rect(L, self.y, R - L, 18, SHADE)
        self.d.text(L + 6, self.y + 12.5, head, "F2", 10.5, ACCENT)
        if when:
            self.d.text(L + 12 + M.width(M.clean(head), "F2", 10.5), self.y + 12.5, when, "F1", 8.5, MUTED)
        self.y += 24

    def para(self, text, color=MUTED, size=9.0):
        for w in M.wrap(text, R - L, "F1", size):
            self.need(13)
            self.d.text(L, self.y + 10, w, "F1", size, color)
            self.y += 12
        self.y += 4

    def charts(self, d):
        """Verlauf: SNR der letzten Adverts als Kurve, Adverts je Tag (14 Tage) als Balken."""
        h = [x for x in (d.get("history") or []) if x[1] is not None]
        pd = d.get("per_day") or []
        if not h and not any(x[1] for x in pd):
            return
        GAP = 24.0
        W, H, BH = (R - L - KEY_W - GAP) / 2, 40.0, 24.0         # zwei Bilder nebeneinander in der Wertespalte
        self.need(H + 30)
        self.d.text(L, self.y + 11, self.T("Verlauf", "Signal history"), "F2", 9.4, INK)
        x0, x1 = L + KEY_W, L + KEY_W + W + GAP
        top = self.y + 4
        if len(h) > 1:
            v = [x[1] for x in h]
            lo, hi = min(min(v), -15), max(max(v), 10)
            sx = W / (len(v) - 1)
            yy = lambda s: top + 12 + (H - 3 - (s - lo) / (hi - lo) * (H - 6))
            self.d.text(x0, top + 7, f"SNR ({len(v)} Adverts, {self.dn(min(v), 1)} … {self.dn(max(v), 1)} dB)", "F1", 7.6, MUTED)
            self.d.line(x0, yy(0), x0 + W, yy(0), 0.4, LINE)
            self.d.polyline([(x0 + i * sx, yy(s)) for i, s in enumerate(v)], 1.1, (37, 99, 235))
        if pd:
            mx = max([1] + [x[1] for x in pd])
            bw = W / len(pd)
            self.d.text(x1, top + 7, self.T(f"Adverts je Tag ({len(pd)} Tage, bis {mx})",
                                            f"Adverts per day ({len(pd)} days, up to {mx})"), "F1", 7.6, MUTED)
            self.d.line(x1, top + 12 + H - 2, x1 + W, top + 12 + H - 2, 0.4, LINE)
            base = top + 12 + H - 2
            for i, (_, n) in enumerate(pd):
                bh = max(2.0 if n else 0.0, n / mx * BH)
                if bh:
                    self.d.rect(x1 + i * bw + 1, base - bh, bw - 2, bh, (37, 99, 235))
        self.y += H + 22
        self.d.line(L, self.y - 2, R, self.y - 2, 0.4, LINE)


def _clock(w, c):
    if not c:
        return ""
    o = c.get("offset_s") or 0
    a = abs(o)
    if a > 365 * 86400:
        return w.T("nicht gestellt (zeigt ein Datum Jahre daneben)", "not set (shows a date years off)")
    if a < 90:
        return w.T("stimmt (±1 min)", "correct (±1 min)")
    v = f"{round(a / 60)} min" if a < 5400 else f"{w.dn(a / 3600, 1)} h" if a < 172800 else f"{round(a / 86400)} {w.T('Tage', 'days')}"
    return (w.T(f"geht {v} vor", f"{v} fast") if o > 0 else w.T(f"geht {v} nach", f"{v} slow"))


def _hop(h):
    return (M.clean(h.get("name")) + ("" if h.get("sure", True) else "?")) if h.get("name") else str(h.get("h") or "?")


def build(d, settings=None, lang="de"):
    """d: Steckbrief wie für das Dashboard (webapp.mesh_node_info). Rückgabe: PDF als Bytes."""
    en = lang == "en"
    st = dict(settings or {}, ui_lang="en" if en else "de")
    now = time.time()
    doc = M.Doc(title=f"{'Node profile' if en else 'Node-Steckbrief'} {M.clean(d.get('name'))}")
    w = _W(doc, en, st)
    doc.footer = f"Hesperos DX · {w.T('Node-Steckbrief', 'Node profile')} · {w.T('erstellt', 'created')} {w.when(now)}"
    a, m, T = d.get("adverts") or {}, d.get("messages") or {}, w.T
    typ = d.get("type") or ""
    w.title(d.get("name") or d.get("key"), f"{typ if en else TYPES_DE.get(typ, typ)} · {d.get('key') or ''}")
    km = d.get("km")
    w.row(T("Entfernung", "Distance"),
          (f"{round(km * 1000)} m" if km < 1 else f"{w.dn(km, 1)} km") if km is not None
          else ("" if d.get("has_pos") else T("kündigt keine Position an", "announces no position")))
    if d.get("has_pos"):
        w.row("Position", f"{w.dn(d.get('lat'), 5)}, {w.dn(d.get('lon'), 5)}")
    w.row(T("Zuerst / zuletzt gehört", "First / last heard"), f"{w.when(d.get('first_seen'))} / {w.when(d.get('last_seen'))}")
    w.row(T("Letztes Advert gesendet", "Last advert sent"), w.when(d.get("last_advert")))
    w.row("Adverts", f"{a['count']} ({T('30 Tage', '30 days')}: {a.get('count_30d')})" if a.get("count") else "0")
    if a.get("count"):
        w.row("SNR", f"{T('zuletzt', 'last')} {w.snr(a.get('last_snr'))} · {T('bestes', 'best')} {w.snr(a.get('best_snr'))} · Ø {w.snr(a.get('avg_snr'))}")
    if a.get("last_rssi") is not None:
        w.row("RSSI", f"{T('zuletzt', 'last')} {a['last_rssi']} dBm · {T('bestes', 'best')} {a.get('best_rssi')} dBm")
    if a.get("count"):
        dash = lambda v: "–" if v is None else v
        w.row(T("Sprünge", "Hops"), f"{T('zuletzt', 'last')} {dash(a.get('last_hops'))} · {T('meist', 'usually')} "
                                    f"{dash(a.get('usual_hops'))} · {T('kürzester', 'fewest')} {dash(a.get('min_hops'))}")
    via = ", ".join(f"{M.clean(v.get('name'))}{'?' if v.get('sure') is False else ''} ({v.get('count')}×)" for v in a.get("via") or [])
    w.row(T("Kommt meist über", "Heard via"), via)
    if d.get("route"):
        w.row("Route", " › ".join([d.get("name") or ""] + [_hop(h) if h.get("name") else f"{h.get('h')} ({T('unbekannt', 'unknown')})"
                                                           for h in d["route"]] + [T("ich", "me")]))
    ps = d.get("paths") or []
    if len(ps) >= 2:
        w.row(T("Wege (30 Tage)", "Paths (30 days)"),
              [f"{p.get('count')}× " + (" › ".join(_hop(h) for h in p.get("path") or []) or T("direkt", "direct"))
               + (f"  · {T('zuletzt', 'last')} {w.when(p.get('last'), year=False)}" if p.get("last") else "") for p in ps])
    w.charts(d)
    w.row(T("Uhr des Nodes", "Node's clock"), _clock(w, d.get("clock")))
    w.row("Public Key", d.get("pubkey") or "", mono=True)
    w.row(T("Frühere Namen", "Other names"), ", ".join(n for n in d.get("names") or [] if n != d.get("name")))
    w.row(T("Nachrichten von ihm", "Messages from him"),
          f"{m['count']} · {T('zuletzt', 'last')} {w.when(m.get('last'))}" if m.get("count") else "0")
    bb = d.get("bot_blocked")
    if bb:
        w.row(T("Antwortbot", "Answer bot"), T("gesperrt", "blocked") + (f" {T('bis', 'until')} {w.when(bb['until'])}" if bb.get("until")
                                                                       else f" ({T('dauerhaft', 'permanently')})"))
    c = d.get("contact")
    if c:
        w.row(T("Meine Kontakte", "My contacts"), T("ja", "yes") + (f" – {T('Notiz', 'note')}: {c['note']}" if c.get("note") else ""))
    if d.get("watched"):
        w.row(T("Beobachtungsliste", "Watchlist"), T("ja – meldet, wenn er sich meldet", "yes – reports when he is heard"))

    t = d.get("telemetry") or {}
    if t.get("values"):
        w.section(T("Telemetrie", "Telemetry"), w.when(t.get("time")))
        vals = t["values"]
        for i, v in enumerate(vals):
            lab = TELEM.get(v.get("type"), (v.get("type"), v.get("type")))[1 if en else 0]
            same = [j for j, x in enumerate(vals) if x.get("type") == "temperature" and x.get("ch") == v.get("ch")]
            if v.get("type") == "temperature" and len(same) > 1:
                lab += f" ({T('Chip', 'chip') if i == same[-1] else T('Sensor', 'sensor')})"
            if (v.get("ch") or 0) > 1:
                lab += f" ({T('Kanal', 'ch.')} {v['ch']})"
            if v.get("type") == "gps":
                val = (f"{w.dn(v.get('lat'), 5)}, {w.dn(v.get('lon'), 5)}" if v.get("value") and v.get("lat") is not None
                       else T("vorhanden", "present") if v.get("value") else T("kein Fix", "no fix"))
            else:
                val = w.dn(v.get("value"), 2 if v.get("unit") == "V" else None) + (f" {v['unit']}" if v.get("unit") else "")
            w.row(lab, val)
    s = d.get("status")
    if s:
        w.section("Status", w.when(s.get("time")))
        w.row(T("Akku", "Battery"), f"{w.dn(s['battery_mv'] / 1000, 2)} V" if s.get("battery_mv") else "–")
        w.row(T("Läuft seit", "Running for"), w.dur(s.get("uptime_s")))
        w.row(T("Grundrauschen", "Noise floor"), f"{s.get('noise_floor')} dBm")
        w.row(T("Zuletzt empfangen", "Last received"), f"RSSI {s.get('last_rssi')} dBm · SNR {w.dn(s.get('last_snr'), 1)} dB")
        w.row(T("Pakete empfangen", "Packets received"),
              f"{w.num(s.get('recv'))} (Flood {w.num(s.get('recv_flood'))} · {T('direkt', 'direct')} {w.num(s.get('recv_direct'))})")
        w.row(T("Pakete gesendet", "Packets sent"),
              f"{w.num(s.get('sent'))} (Flood {w.num(s.get('sent_flood'))} · {T('direkt', 'direct')} {w.num(s.get('sent_direct'))})")
        w.row(T("Doppelte", "Duplicates"), f"Flood {w.num(s.get('dup_flood'))} · {T('direkt', 'direct')} {w.num(s.get('dup_direct'))}")
        air = w.dur(s.get("airtime_s")) + (f" ({w.dn(s['airtime_s'] / s['uptime_s'] * 100, 1)} %)" if s.get("uptime_s") and s.get("airtime_s") is not None else "")
        w.row(T("Sendezeit", "Airtime"), air)
        if s.get("rx_airtime_s") is not None:
            w.row(T("Empfangszeit", "Receive time"), w.dur(s["rx_airtime_s"]))
        w.row(T("Warteschlange", "Send queue"), f"{s.get('tx_queue')}" + (f" · {T('voll', 'full')} {w.num(s['queue_full'])}×" if s.get("queue_full") else ""))
    nb = d.get("neighbours")
    if nb:
        it = nb.get("items") or []
        more = f" {T('von', 'of')} {nb.get('total')}" if (nb.get("total") or 0) > len(it) else ""
        w.section(T("Nachbarn", "Neighbours"), f"{len(it)}{more} · {w.when(nb.get('time'))}")
        if not it:
            w.para(T("Keine Nachbarn gemeldet.", "No neighbours reported."))
        for x in it:
            w.row(x.get("name") or x.get("key") or "?", f"SNR {w.dn(x.get('snr'), 1)} dB · "
                  + T(f"gehört vor {w.dur(x.get('ago_s'))}", f"heard {w.dur(x.get('ago_s'))} ago"))
    o = d.get("owner")
    if o:
        w.section(T("Eigentümerinformationen", "Owner info"), w.when(o.get("time")))
        w.row(T("Eigentümer", "Owner"), o.get("owner") or T("nichts eingetragen", "nothing entered"))
        w.row("Firmware", o.get("firmware") or "")
        w.row(T("Name am Node", "Name on the node"), o.get("name") or "")
    tr = d.get("trace")
    if tr:
        w.section("Ping", w.when(tr.get("time")))
        hop = lambda h: (h.get("name") or h.get("h") or "?") + (f" ({w.dn(h['snr'], 1)} dB)" if h.get("snr") is not None else "")
        if not tr.get("ok"):
            w.para(T("Keine Antwort – gerade nicht erreichbar.", "No answer – not reachable just now."), INK)
        elif tr.get("kind") == "discover":
            way = lambda x: " › ".join(hop(h) for h in x or []) or T("direkt", "direct")
            w.row(T("Erreichbar", "Reachable"), f"{T('hin und zurück', 'round trip')} {w.dn(tr.get('rtt_s'), 1)} s")
            w.row(T("Hin", "There"), way(tr.get("out")))
            w.row(T("Zurück", "Back"), way(tr.get("back")))
        else:
            w.row(T("Erreichbar", "Reachable"), f"{T('hin und zurück', 'round trip')} {w.dn(tr.get('rtt_s'), 1)} s")
            w.row(T("Weg", "Path"), " › ".join([hop(h) for h in tr.get("path") or []] + [T("ich", "me")])
                  + (f" ({w.dn(tr['final_snr'], 1)} dB)" if tr.get("final_snr") is not None else ""))
    msgs = [x for x in (m.get("recent") or []) if not x.get("private")]     # private Kanäle verlassen den Pi nie
    if msgs:
        w.section(T("Letzte Nachrichten von ihm", "Latest messages from him"),
                  T("ohne private Kanäle", "without private channels"))
        for x in msgs:
            w.row(w.when(x.get("time"), year=False), f"{T('direkt', 'direct') if x.get('kind') == 'dm' else (x.get('channel_name') or '')}: {x.get('text') or ''}")
    w.y += 6
    w.para(T("Emoji in Namen fehlen hier (die Standardschriften haben sie nicht); Zeiten in der im Dashboard eingestellten Zeit.",
             "Emoji in names are missing here (the standard fonts lack them); times in the time set in the dashboard."), MUTED, 7.6)
    return doc.bytes()


def filename(d, now=None):
    """„Node Kevin-DO6KP-L1Pro 2026-12-16.pdf“ – nur Buchstaben, Ziffern, Leerzeichen, Punkt, Unterstrich, Bindestrich."""
    import re
    name = re.sub(r"[^\w .-]+", "", M.clean(d.get("name") or d.get("key") or "Node"), flags=re.U).strip(" .") or str(d.get("key") or "Node")
    return f"Node {name[:40].strip()} {time.strftime('%Y-%m-%d', time.localtime(now or time.time()))}.pdf"
