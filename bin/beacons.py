#!/usr/bin/env python3
"""Baken-Monitor (1.8.242, Pool seit 1.8.243).

Zwei Arten Baken:

1. Die 18 Baken des internationalen Bakennetzes von NCDXF und IARU. Jede sendet auf 14,100 / 18,110 / 21,150 /
   24,930 / 28,200 MHz reihum je 10 s (Rufzeichen mit 100 W, dann Striche mit 100 W, 10 W, 1 W und 0,1 W); auf jedem
   Band kommt jede Bake alle 3 min dran, der Plan hängt an der vollen Stunde (UTC). Hesperos weiß damit auf die Sekunde,
   welche Bake gerade sendet – das Rufzeichen muss nicht dekodiert werden. Je Band hört eine Runde 3 min, also alle 18.

2. Der Bakenpool (1.8.243): bis zu 40 Baken mit Frequenz, Rufzeichen, Locator, Hörzeit, Zeitfenster – selbst
   eingetragen, als Liste eingefügt oder aus der Liste der IARU Region 1 im Umkreis des eigenen Locators
   (share/beacons/iaru_r1.csv, gerechnet auf dem Pi). Jede Bake wird einmal je Runde so lange abgehört (Vorgabe 30 s,
   mit Digitalbetrieb wie JT4 60 s – dort wechseln Digitalteil, Rufzeichen und Träger innerhalb einer Minute).

3. PI4-Baken im Pool (1.8.254): Sie senden jede Minute ab Sekunde 0 PI4, ab 25 s die CW-Kennung, dann Träger bis 59,5 s.
   Die Runde hört sie genau eine Minute ab der vollen Minute (−0,3 … 57 s; Lücken davor füllt eine andere Pool-Bake,
   wenn sie hineinpasst), misst den Pegel nur im CW- und Trägerteil, die Lage des Trägers auf Bruchteile eines Hertz
   (Ablage → ppm des Empfängers, die Baken hängen meist an GPS) und sucht die Tonfolge des Rufzeichens (bin/pi4.py).

Empfänger (seit 1.8.277 nach einer Regel mit Scan und Live, bin/receivers.py): unter 30 MHz das Gerät mit der
Kurzwellenantenne – Funkgerät, PMSDR oder Stick –, darüber der Stick. Stick: I/Q (240 kS/s, 60 kHz neben der Bake abgestimmt – kein Gleichanteil im Fenster –,
heruntergerechnet auf 8 kHz mit der Bake bei 0 Hz), Funkgerät: Ton (USB, TONE_HZ unter der Bakenfrequenz,
Ton bei TONE_HZ). Weil weder Funkgerät noch Stick genau auf der Frequenz liegen (Toms Hinweis: leichter Versatz),
sucht die Messung den stärksten Ton in einem Fenster um die Sollage: ±300 Hz, beim Stick mindestens 2 ppm der
Frequenz (70 cm ±864 Hz, 23 cm ±2,6 kHz); die PPM-Korrektur des Sticks rechnet rtl_sdr mit.

Gemessen wird die Stärke über dem Rauschen daneben (dB in 24 Hz Bandbreite). NCDXF: „gehört“ nur, wenn das Morsemuster
der erwarteten Bake im Empfang steckt (bin/ncdxf.py, 1.8.277 – vorher genügte irgendein Signal, das an- und ausging, und
FT8, RTTY oder ein Störer zählten als Bake); aus der Stärke beim 100-W-Teil folgt, bis zu welcher Stufe sie hörbar
wäre (−10 dB je Stufe). Pool: gehört ab
HEARD_DB, ob getastet oder Träger (viele Baken senden lange Träger) – vermerkt wird beides.

Gespeichert wird jede Messung (data/beacons.db, 90 Tage) und je Tag das Mittel der gehörten Messungen je Bake und Band
(bleibt). Die Monatsmatrix ist das Mittel der Tagesmittel. Den Empfänger holt und gibt der Webserver
(webapp.beacon_run): Scans warten, Überflüge und Zeitplan-Scans gehen vor, Live pausiert."""
import csv
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

import ncdxf as NX

BASE = Path(__file__).resolve().parent.parent
DB = BASE / "data" / "beacons.db"
LIST = BASE / "share" / "beacons" / "iaru_r1.csv"
HF_LIST = BASE / "share" / "beacons" / "hf.csv"                  # Kurzwellenbaken zum Anhaken (1.8.305)

# Rufzeichen, Ort, Land (de, en), Locator – Reihenfolge = Sendeplan (ncdxf.org, Stand Dezember 2026)
BEACONS = (("4U1UN", "New York", "Vereinte Nationen", "United Nations", "FN30as"),
           ("VE8AT", "Inuvik", "Kanada", "Canada", "CP38gh"),
           ("W6WX", "Mt. Umunhum", "USA", "USA", "CM97bd"),
           ("KH6RS", "Maui", "Hawaii", "Hawaii", "BL10ts"),
           ("ZL6B", "Masterton", "Neuseeland", "New Zealand", "RE78tw"),
           ("VK6RBP", "Rolystone", "Australien", "Australia", "OF87av"),
           ("JA2IGY", "Mt. Asama", "Japan", "Japan", "PM84jk"),
           ("RR9O", "Nowosibirsk", "Russland", "Russia", "NO14kx"),
           ("VR2B", "Hongkong", "Hongkong", "Hong Kong", "OL72bg"),
           ("4S7B", "Colombo", "Sri Lanka", "Sri Lanka", "MJ96wv"),
           ("ZS6DN", "Pretoria", "Südafrika", "South Africa", "KG33xi"),
           ("5Z4B", "Kimathi", "Kenia", "Kenya", "KI88kv"),
           ("4X6TU", "Tel Aviv", "Israel", "Israel", "KM72jb"),
           ("OH2B", "Lohja", "Finnland", "Finland", "KP20eh"),
           ("CS3B", "São Jorge", "Madeira", "Madeira", "IM12jt"),
           ("LU4AA", "Buenos Aires", "Argentinien", "Argentina", "GF05tj"),
           ("OA4B", "Lima", "Peru", "Peru", "FH17mw"),
           ("YV5B", "Caracas", "Venezuela", "Venezuela", "FK60nd"))
CALLS = tuple(b[0] for b in BEACONS)
OFF_AIR = ("4U1UN", "VE8AT", "VR2B", "5Z4B", "YV5B")          # laut NCDXF außer Betrieb (Stand 22.12.2026) – nur Anzeige
BANDS = (("20m", 14_100_000), ("17m", 18_110_000), ("15m", 21_150_000), ("12m", 24_930_000), ("10m", 28_200_000))
BAND_NAMES = tuple(b for b, _ in BANDS)
DB_PROVEN = 1                                                 # user_version der Datenbank: NCDXF nur am Morsemuster erkannt
INTERVALS = (1, 2, 3, 4)
PER_ROUND, PER_ROUND_DEFAULT = (0, 1, 2, 3), 2                # NCDXF-Bänder je Runde, reihum (1.8.281); 0 = alle auf einmal
TURN = BASE / "data" / "beacon_turn.json"                     # Band → Beginn der Runde, in der es zuletzt dran war
CYCLE_S, SLOT_S = 180, 10
TONE_HZ = 700                 # Funkgerät TONE_HZ unter der Bakenfrequenz (USB) → Ton bei TONE_HZ
WIN_HZ = 300                  # Suchfenster ± um die Sollage (Frequenzfehler von Funkgerät und Bake)
PPM_WIN = 2e-6                # Stick: Fenster mindestens 2 ppm der Frequenz (Restfehler nach der PPM-Korrektur)
HEARD_DB = 6.0                # ab hier „gehört“ (dB über dem Rauschen in 24 Hz)
KEYED_DB = 6.0                # getastet: laute und leise Zeitabschnitte im Ton liegen so weit auseinander
GUARD_S = (0.8, 0.4)          # vom Zeitfenster vorn und hinten nicht auswerten (Abstimmen, Zeitversatz)
RAW_DAYS = 90
TREND_DB = 3.0                # so viel stärker oder schwächer als sonst: Pfeil in der Liste (1.8.298)
FS = 8000                     # Auswertung bei 8 kHz (Ton: 48 kHz gemittelt; Stick: I/Q heruntergerechnet)
# Pool (1.8.243)
STICK_MIN, STICK_MAX = 24_000_000, 1_766_000_000              # Stick (R820T): 24 MHz bis 1,766 GHz
F_MIN, F_MAX = 1_000_000, STICK_MAX
MAX_ENTRIES = 40
DWELL_CHOICES = (20, 30, 60, 90)
DWELL_DEFAULT, DWELL_MGM = 30, 60
CW_S = 75                     # gehörte Pool-Bake: so lange weiterhören, um ihre CW-Kennung zu finden (1.8.299) – oft kommt sie nur einmal je Minute
NO_CW = ("WSPR", "FT8", "FT4", "OPERA", "PI4")   # laut Liste nur Digitalbetrieb: keine CW-Kennung zu erwarten
RADII = (50, 100, 150, 200, 300, 400, 500)
IQ_WIDE, IQ_OFF = 240_000, 60_000                             # Stick: Abtastrate, Ablage der Abstimmung über der Bake
PM_OFF = 10_000                                                # PMSDR (1.8.274): Abstimmung 10 kHz über der Bake (weg vom Gleichanteil)
PM_MIN, PM_MAX = 100_000, 55_000_000                           # PMSDR: bis 55 MHz
NO_DATA_S = 6.0
ENTRY_OVERHEAD_S = 2                                          # je Bake: rtl_sdr starten, einschwingen
PI4_FROM, PI4_TO = -0.3, 57.0                                 # PI4-Bake: gehört wird von … bis (s zur vollen Minute)
PI4_LEAD_S = 1.5                                              # rtl_sdr so lange vor PI4_FROM starten
PI4_PPM_DAYS, PI4_PPM_MIN = 7, 3                              # ppm des Sticks aus den PI4-Baken: Zeitraum, mindestens Messungen
CALL_RE = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?$")
LOC_RE = re.compile(r"^([A-R]{2})([0-9]{2})(?:([A-X]{2})([0-9]{2})?)?$", re.I)
HM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
# Bänder für Anzeige und Datenbank (Name, von, bis in Hz)
BAND_TABLE = (("160m", 1_810_000, 2_000_000), ("80m", 3_500_000, 3_800_000), ("60m", 5_351_500, 5_366_500),
              ("40m", 7_000_000, 7_200_000), ("30m", 10_100_000, 10_150_000), ("20m", 14_000_000, 14_350_000),
              ("17m", 18_068_000, 18_168_000), ("15m", 21_000_000, 21_450_000), ("12m", 24_890_000, 24_990_000),
              ("10m", 28_000_000, 29_700_000), ("8m", 40_660_000, 40_700_000), ("6m", 50_000_000, 54_000_000),
              ("4m", 69_900_000, 70_500_000), ("2m", 144_000_000, 146_000_000), ("70cm", 430_000_000, 440_000_000),
              ("23cm", 1_240_000_000, 1_300_000_000))


class Interrupted(RuntimeError):
    """Runde oder Messung unterbrochen (von Hand abgebrochen oder Vorrang für Überflug/Zeitplan) – rows = bis dahin
    gemessen."""
    def __init__(self, rows=None, why="abgebrochen"):
        super().__init__(why)
        self.rows = list(rows or [])


def band_of(f):
    f = int(f)
    for name, lo, hi in BAND_TABLE:
        if lo <= f <= hi:
            return name
    return f"{round(f / 1e6)} MHz"


def band_rank(name):
    """Sortierung der Bänder nach Frequenz (NCDXF-Bänder an ihrer Stelle)."""
    for i, (n, lo, _) in enumerate(BAND_TABLE):
        if n == name:
            return lo
    m = re.match(r"^(\d+) MHz$", name or "")
    return int(m.group(1)) * 1_000_000 if m else 10 ** 12


def iq_win(f):
    return max(WIN_HZ, int(round(PPM_WIN * float(f))))


def loc_norm(s):
    m = LOC_RE.match(str(s or "").strip())
    if not m:
        return None
    return m.group(1).upper() + m.group(2) + (m.group(3).lower() if m.group(3) else "")


def _freq(v):
    """14230 (kHz), „144,486“/„144.486“ (MHz) oder Hz → Hz."""
    try:
        f = float(str(v).strip().replace(",", ".").replace(" ", ""))
    except ValueError:
        raise ValueError(f"Frequenz unklar: {v}")
    if f <= 1766.5:                   # MHz (bis 1,766 GHz – „1296,9“ ist 23 cm, nicht 160 m)
        f *= 1e6
    elif f < 2_000_000:               # kHz
        f *= 1e3
    f = int(round(f))
    if not F_MIN <= f <= F_MAX:
        raise ValueError(f"Frequenz außerhalb 1–1766 MHz: {v}")
    return f


def in_window(e, now):
    a, b = e.get("from") or "", e.get("to") or ""
    if not a:
        return True
    g = time.gmtime(now)
    m = g.tm_hour * 60 + g.tm_min
    ma, mb = int(a[:2]) * 60 + int(a[3:]), int(b[:2]) * 60 + int(b[3:])
    return ma <= m < mb if ma < mb else (m >= ma or m < mb)          # über Mitternacht


# ---------------------------------------------------------------- Einstellung
def _entry_clean(e):
    """Gespeicherten Eintrag lesen (ohne Fehler: Unbrauchbares fällt weg)."""
    try:
        f = int(e.get("f") or 0)
    except (TypeError, ValueError):
        return None
    call = str(e.get("call") or "").upper()
    if not F_MIN <= f <= F_MAX or not CALL_RE.match(call):
        return None
    a, b = str(e.get("from") or ""), str(e.get("to") or "")
    if not (HM_RE.match(a) and HM_RE.match(b)):
        a = b = ""
    mgm = ("PI4" if e.get("mgm") == "PI4" else "") if "mgm" in e else mgm_of(call, f)   # vor 1.8.254: aus der Liste
    return {"f": f, "call": call, "loc": loc_norm(e.get("loc")) or "", "qth": str(e.get("qth") or "")[:40],
            "dwell": DWELL_MGM if mgm else (e.get("dwell") if e.get("dwell") in DWELL_CHOICES else DWELL_DEFAULT),
            "from": a, "to": b, "on": e.get("on", True) is not False, "mgm": mgm}


def cfg(settings):
    b = (settings or {}).get("beacons") if isinstance((settings or {}).get("beacons"), dict) else {}
    try:
        iv = int(b.get("interval_h") or 2)
    except (TypeError, ValueError):
        iv = 2
    bands = [x for x in BAND_NAMES if x in (b.get("bands") or BAND_NAMES)]
    ents = [x for x in (_entry_clean(e) for e in (b.get("entries") if isinstance(b.get("entries"), list) else [])
                        if isinstance(e, dict)) if x]
    return {"enabled": bool(b.get("enabled")), "interval_h": iv if iv in INTERVALS else 2, "bands": bands or list(BAND_NAMES),
            "per_round": b.get("per_round") if type(b.get("per_round")) is int and b.get("per_round") in PER_ROUND else PER_ROUND_DEFAULT,
            "ncdxf": b.get("ncdxf", True) is not False, "entries": sorted(ents, key=lambda e: (e["f"], e["call"])),
            "radius_km": b.get("radius_km") if b.get("radius_km") in RADII else 200}


def _entry(e):
    """Eintrag aus dem Dashboard prüfen → dict oder ValueError mit verständlichem Grund."""
    if not isinstance(e, dict):
        raise ValueError("Baken: falsches Format")
    f = _freq(e.get("f"))
    call = str(e.get("call") or "").strip().upper()
    if not CALL_RE.match(call):
        raise ValueError(f"Rufzeichen der Bake fehlt oder ist ungültig: {call or '–'}")
    loc = str(e.get("loc") or "").strip()
    if loc and not loc_norm(loc):
        raise ValueError(f"Locator ungültig: {loc}")
    dw = e.get("dwell", DWELL_DEFAULT)
    try:
        dw = int(dw)
    except (TypeError, ValueError):
        dw = 0
    if dw not in DWELL_CHOICES:
        raise ValueError("Hörzeit: 20, 30, 60 oder 90 s")
    a, b = str(e.get("from") or "").strip(), str(e.get("to") or "").strip()
    if (a or b) and not (HM_RE.match(a) and HM_RE.match(b)):
        raise ValueError("Zeitfenster: beide Zeiten als HH:MM (UTC) oder beide leer")
    if a and a == b:
        raise ValueError("Zeitfenster: Beginn und Ende gleich")
    qth = re.sub(r"[\x00-\x1f<>]", "", str(e.get("qth") or "")).strip()[:40]
    if "mgm" in e and e.get("mgm") not in ("", None, "PI4"):
        raise ValueError("Betriebsart: PI4 oder keine")
    mgm = ("PI4" if e.get("mgm") == "PI4" else "") if "mgm" in e else mgm_of(call, f)
    return {"f": f, "call": call, "loc": (loc_norm(loc) or "")[:6], "qth": qth, "dwell": DWELL_MGM if mgm else dw,
            "from": a, "to": b, "on": e.get("on", True) is not False, "mgm": mgm}


def check_entries(raw):
    if not isinstance(raw, list):
        raise ValueError("Baken: falsches Format")
    if len(raw) > MAX_ENTRIES:
        raise ValueError(f"Höchstens {MAX_ENTRIES} Baken")
    out, seen = [], {}
    for e in raw:
        x = _entry(e)
        k = (x["call"], band_of(x["f"]))
        if k in seen:
            raise ValueError(f"{x['call']} steht zweimal auf {k[1]} in der Liste")
        seen[k] = True
        out.append(x)
    return sorted(out, key=lambda e: (e["f"], e["call"]))


def validate(data, old):
    """Einstellung aus dem Dashboard prüfen → neues dict (nur bekannte Schlüssel)."""
    out = cfg({"beacons": old or {}})
    if "enabled" in data:
        out["enabled"] = data["enabled"] is True
    if "interval_h" in data:
        try:
            iv = int(data["interval_h"])
        except (TypeError, ValueError):
            iv = 0
        if iv not in INTERVALS:
            raise ValueError("Abstand: 1, 2, 3 oder 4 Stunden")
        out["interval_h"] = iv
    if "per_round" in data:
        if type(data["per_round"]) is not int or data["per_round"] not in PER_ROUND:
            raise ValueError("Bänder je Runde: 1, 2, 3 oder alle")
        out["per_round"] = data["per_round"]
    if "bands" in data:
        if not isinstance(data["bands"], list) or not data["bands"]:
            raise ValueError("Mindestens ein Band wählen")
        bad = [x for x in data["bands"] if x not in BAND_NAMES]
        if bad:
            raise ValueError("Unbekanntes Band")
        out["bands"] = [x for x in BAND_NAMES if x in data["bands"]]
    if "ncdxf" in data:
        out["ncdxf"] = data["ncdxf"] is True
    if "entries" in data:
        out["entries"] = check_entries(data["entries"])
    if "radius_km" in data:
        if data["radius_km"] not in RADII:
            raise ValueError("Umkreis: " + ", ".join(map(str, RADII)) + " km")
        out["radius_km"] = data["radius_km"]
    return out


def beacon_at(band_idx, t):
    """Welche Bake sendet zur Zeit t (Unix-Zeit) auf dem Band mit diesem Index? (Plan: 4U1UN zur vollen Stunde auf
    14,100 MHz, 10 s später auf 18,110 MHz … jede Bake rückt je Band einen Platz weiter.)"""
    return CALLS[(int(t % CYCLE_S) // SLOT_S - band_idx) % len(CALLS)]


def next_round(now, interval_h):
    """Beginn der nächsten Runde: volle Stunde (UTC), deren Stunde durch den Abstand teilbar ist."""
    h = int(now // 3600) + 1
    while h % interval_h:
        h += 1
    return h * 3600


def next_cycle(t):
    """Nächster Beginn eines 3-min-Takts der NCDXF-Baken ab t."""
    return int(math.ceil(t / CYCLE_S) * CYCLE_S)


def next_slot(t):
    """Nächster 10-s-Platz ab t (1.8.268). Jedes 3-min-Fenster ab einem beliebigen Platz enthält alle 18 Baken einmal
    (beacon_at rechnet mit der Uhrzeit) – ein weiteres Band muss nicht auf den nächsten vollen 3-min-Takt warten."""
    return int(math.ceil(t / SLOT_S) * SLOT_S)


# ---------------------------------------------------------------- Rundenplan
HF_SPLIT = 30_000_000                                         # darunter Kurzwelle (wie bin/receivers.py)


def round_items(c, now, stick_why=None, trx_why=None, stick_hf=None, pmsdr_why="keine PMSDR", prefer=None):
    """Was eine Runde jetzt hört und womit: [{kind, band, f, call, dwell, dev}], dazu was ausgelassen wird und warum.
    stick_why, trx_why, pmsdr_why = None heißt: dieser Empfänger ist bereit, sonst der Grund. stick_hf = (von, bis) in Hz,
    wenn der Stick auch unter 24 MHz hört (Direktabtastung oder Aufwärtsmischer).
    1.8.277, eine Regel mit Scan und Live: unter 30 MHz das Funkgerät, wenn es bereit ist, sonst PMSDR oder Stick – können
    beide, entscheidet prefer(f) → "pmsdr"/"rtlsdr" (das Gerät mit der passenden Antenne; ohne Angabe die PMSDR). Darüber
    der Stick, ohne ihn PMSDR (bis 55 MHz) oder Funkgerät (bis 56 MHz).
    Reihenfolge: erst alles mit dem Stick, dann PMSDR, dann Funkgerät; je Empfänger zuerst die NCDXF-Bänder (an den Takt
    gebunden), dann der Pool nach Frequenz. "direct": Stick unter 24 MHz (Direktabtastung)."""
    items, skipped = [], []

    def dev_for(f):
        stick = not stick_why and (STICK_MIN <= f <= STICK_MAX or bool(stick_hf and stick_hf[0] <= f <= stick_hf[1]))
        pm = not pmsdr_why and PM_MIN <= f <= PM_MAX
        rig = not trx_why and f < 56_000_000
        if f < HF_SPLIT and rig:
            return "trx", None
        if stick and pm:
            return (prefer(f) if prefer else None) or ("pmsdr" if f < HF_SPLIT else "rtlsdr"), None
        if stick or pm or rig:
            return ("rtlsdr" if stick else "pmsdr" if pm else "trx"), None
        if f < STICK_MIN and not stick_why:
            return None, "dieser Stick empfängt erst ab 24 MHz – darunter braucht es PMSDR, Funkgerät oder einen Stick mit Kurzwelle"
        return None, stick_why or trx_why
    if c.get("ncdxf", True):
        for b in c["bands"]:
            f = dict(BANDS)[b]
            dev, why = dev_for(f)
            if dev:
                items.append({"kind": "ncdxf", "band": b, "f": f, "call": None, "dwell": CYCLE_S, "dev": dev,
                              "direct": dev == "rtlsdr" and f < STICK_MIN})
            else:
                skipped.append({"what": "NCDXF " + b, "band": b, "why": why})
    for e in c.get("entries") or []:
        if not e.get("on") or not in_window(e, now):
            continue
        dev, why = dev_for(e["f"])
        x = {"kind": "pool", "band": band_of(e["f"]), "f": e["f"], "call": e["call"], "dwell": e["dwell"], "dev": dev,
             "mgm": e.get("mgm") or "", "loc": e.get("loc") or "",             # loc: PI4 sucht auch den Locator (1.8.257)
             "direct": dev == "rtlsdr" and e["f"] < STICK_MIN}
        if dev:
            items.append(x)
        else:
            skipped.append({"what": e["call"], "band": x["band"], "why": why})
    order = {"rtlsdr": 0, "pmsdr": 1, "trx": 2}
    items.sort(key=lambda i: (order[i["dev"]], i["kind"] != "ncdxf", i["f"]))
    return items, skipped


def turn_state(path=None):
    try:
        d = json.loads(Path(path or TURN).read_text(encoding="utf-8"))
        return {b: float(d[b]) for b in BAND_NAMES if isinstance(d.get(b), (int, float))}
    except (OSError, ValueError, AttributeError):
        return {}


def turn_mark(bands, t, path=None):
    """Diese Bänder waren in der Runde ab t dran. Wer länger gewartet hat, bekommt die frühere Zeit (je 1 s) – so geht es
    beim nächsten Mal genau reihum weiter und kein Band kommt öfter dran als die anderen."""
    p = Path(path or TURN)
    d = turn_state(p)
    for k, b in enumerate(_turn_order([b for b in bands if b in BAND_NAMES], d)):
        d[b] = int(t) + k
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(p)


def _turn_order(bands, seen):
    return sorted(set(bands), key=lambda b: (seen.get(b, 0), BAND_NAMES.index(b)))


def turn(items, per_round, seen=None):
    """Bänder reihum (1.8.281): Alle fünf Bänder am Stück belegten den Stick 16 Minuten je Runde. Je Runde kommen nur
    per_round NCDXF-Bänder dran – die, die am längsten warten; der Pool bleibt in jeder Runde. 0 = alle.
    → (Plan dieser Runde, Bänder, die danach dran sind)."""
    bands = [i["band"] for i in items if i["kind"] == "ncdxf"]
    if not per_round or len(bands) <= per_round:
        return items, []
    seen = turn_state() if seen is None else seen
    order = _turn_order(bands, seen)
    now_b = order[:per_round]
    return [i for i in items if i["kind"] != "ncdxf" or i["band"] in now_b], order[per_round:]


def slot_count(items):
    return sum(len(CALLS) if i["kind"] == "ncdxf" else 1 for i in items)


def round_seconds(items):
    """Ungefähre Dauer einer Runde. Mit Bandnamen (1.8.242): 3 min je Band."""
    if all(isinstance(i, str) for i in items):
        return len(items) * CYCLE_S
    s, first = 0, True
    for dev in ("rtlsdr", "pmsdr", "trx"):
        its = [i for i in items if i["dev"] == dev]
        if not its:
            continue
        nc = [i for i in its if i["kind"] == "ncdxf"]
        s += len(nc) * (CYCLE_S + (SLOT_S if len(nc) > 1 else 0)) + (SLOT_S if nc and not first else 0)
        s += sum(i["dwell"] + ENTRY_OVERHEAD_S for i in its if i["kind"] == "pool" and i.get("mgm") != "PI4")
        n_pi4 = sum(1 for i in its if i["kind"] == "pool" and i.get("mgm") == "PI4")
        s += n_pi4 * 60 + (30 if n_pi4 else 0)                  # je PI4-Bake eine Minute, im Mittel 30 s bis zur ersten
        first = False
    return s


def next_minute(t):
    """Nächste volle Minute ab t."""
    return int(math.ceil(t / 60.0) * 60)


def pool_next(pending, now, lead=PI4_LEAD_S, overhead=ENTRY_OVERHEAD_S):
    """Welche Pool-Bake als Nächstes (1.8.254)? PI4-Baken brauchen die volle Minute: Ist eine dran, wartet die Runde auf
    die nächste Minute (rtl_sdr startet lead s vor PI4_FROM) – es sei denn, eine andere Bake passt noch in die Lücke.
    → (Index in pending, Minute oder None)."""
    pis = [i for i, it in enumerate(pending) if it.get("mgm") == "PI4"]
    if not pis:
        return 0, None
    m = next_minute(now + lead - PI4_FROM)
    gap = m + PI4_FROM - lead - now
    for i, it in enumerate(pending):
        if it.get("mgm") != "PI4" and it["dwell"] + overhead <= gap:
            return i, None
    return pis[0], m


# ---------------------------------------------------------------- Messung
def measure(x, rate, center=TONE_HZ, win=WIN_HZ, need_keyed=True, at=None):
    """Ein Zeitfenster (Ton float ±1 oder I/Q komplex mit der Bake bei 0 Hz) → {snr, tone, heard, keyed, stages} oder
    None (zu kurz). tone = Lage des stärksten Tons (Ton: Hz im Ton; I/Q: Abstand zur Sollfrequenz). at = den Ton an
    dieser Stelle messen statt den stärksten zu suchen (PI4: Träger an der Stelle, die die Tonfolge gezeigt hat)."""
    import numpy as np
    x = np.asarray(x)
    iq = np.iscomplexobj(x)
    if not iq:
        x = x.astype(np.float64)
    d = max(1, int(rate // FS))
    n = len(x) // d * d
    y = x[:n].reshape(-1, d).mean(axis=1) if d > 1 else x[:n]
    fs = rate / d
    N, hop = 1024, 512
    if len(y) < N * 6:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(y, N)[::hop] * np.hanning(N)
    if iq:
        P = np.abs(np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)) ** 2
        f = np.fft.fftshift(np.fft.fftfreq(N, 1 / fs))
    else:
        P = np.abs(np.fft.rfft(frames, axis=1)) ** 2
        f = np.fft.rfftfreq(N, 1 / fs)
    sel = (f >= center - win) & (f <= center + win)
    Pw, fw = P[:, sel], f[sel]
    k = int(np.argmax(np.percentile(Pw, 90, axis=0))) if at is None else int(np.argmin(np.abs(fw - at)))
    sig = Pw[:, max(0, k - 1):k + 2].sum(axis=1)                  # Ton kann zwischen zwei Bins liegen
    rest = np.ones(Pw.shape[1], bool)
    rest[max(0, k - 4):k + 5] = False
    noise = float(np.median(Pw[:, rest])) / math.log(2) * 3        # Mittel des Rauschens in drei Bins
    if noise <= 0:
        return None
    s90, s10 = float(np.percentile(sig, 90)), float(np.percentile(sig, 10))
    snr = 10 * math.log10(max(s90 - noise, noise * 1e-3) / noise)
    keyed = 10 * math.log10(s90 / max(s10, noise * 1e-6)) >= KEYED_DB
    heard = bool(snr >= HEARD_DB and (keyed or not need_keyed))
    return {"snr": round(snr, 1), "tone": round(float(fw[k]), 1), "heard": heard, "keyed": bool(keyed),
            "stages": sum(1 for i in range(4) if snr - 10 * i >= 3) if heard and need_keyed else 0}


def measure_ncdxf(x, rate, call, t0, center=0.0, win=WIN_HZ):
    """Ein 10-s-Platz des Bakennetzes: Steckt das Morsemuster der erwarteten Bake darin (ncdxf.detect), und wie stark ist
    sie? x beginnt t0 s nach dem Beginn des Platzes. → wie measure, heard = Muster erkannt; dazu score (Ähnlichkeit 0–1),
    dt (Zeitversatz) und foreign = da war etwas, aber nicht diese Bake (das zählte bis 1.8.276 als gehört)."""
    import numpy as np
    x = np.asarray(x)
    d = max(1, int(rate // FS))
    if d > 1:
        n = len(x) // d * d
        x, rate = x[:n].astype(np.float64).reshape(-1, d).mean(axis=1), rate / d
    k = max(0, int((GUARD_S[0] - t0) * rate))
    if len(x) - k < 1024 * 6:
        return None
    r = NX.detect(x, rate, call, CALLS, center=center, win=win, t0=t0)
    if r and r["found"]:
        m = measure(x[k:], rate, center, win, at=center + r["tone"])
        if m:
            return dict(m, heard=True, keyed=True, stages=max(1, sum(1 for i in range(4) if m["snr"] - 10 * i >= 3)),
                        score=r["score"], dt=r["dt"], foreign=False)
    m = measure(x[k:], rate, center, win)
    return m and dict(m, heard=False, stages=0, score=(r or {}).get("score"), dt=None, foreign=bool(m["heard"]))


def measure_entry(blocks, rate, dwell_s, center=0.0, win=WIN_HZ, stop=lambda: False, settle_s=0.6, start_at=None, call=None, more=None):
    """Eine Pool-Bake: dwell_s Sekunden aus dem Datenstrom (nach settle_s Einschwingen bzw. ab start_at) messen.
    Getastet oder Träger – gehört ab HEARD_DB. → dict mit t (Beginn) oder None (Strom zu kurz).
    1.8.299: Ist etwas da und call angegeben, hört die Runde bis CW_S weiter und sucht die CW-Kennung (cwid.find): cw = 1
    erkannt, 0 nicht, dazu cw_wpm und cw_score. Der Pegel kommt weiter aus den ersten dwell_s Sekunden – sitzt die Kennung
    auf einem anderen Ton als dem stärksten, von dort. more(s) meldet, wie viel länger es dauert."""
    import numpy as np
    need = int(dwell_s * rate)
    parts, n, t_start, blocks = [], 0, None, iter(blocks)
    for t, x in blocks:
        if stop():
            raise Interrupted([])
        if start_at is None:
            start_at = t + settle_s
        if t_start is None:
            if t + len(x) / rate <= start_at:
                continue
            k = max(0, int(round((start_at - t) * rate)))
            x, t_start = x[k:], t + k / rate
        parts.append(x)
        n += len(x)
        if n >= need:
            break
    if n < need and stop():                                      # Datenstrom endete, weil abgebrochen wurde
        raise Interrupted([])
    if n < need // 2:
        return None
    first = np.concatenate(parts)[:need]
    m = measure(first, rate, center, win, need_keyed=False)
    if not m:
        return m
    m["t"] = int(t_start)
    if not (call and m["heard"]):
        return m
    want = max(need, int(CW_S * rate))
    if more and want > n:
        more((want - n) / rate)
    while n < want and not stop():
        b = _next(blocks)
        if b is None:
            break
        parts.append(b[1])
        n += len(b[1])
    if stop():                                                   # Vorrang für einen Überflug: die Messung selbst gilt
        return m
    r = _cw_find(np.concatenate(parts)[:want], rate, call, center, win, blocks, stop)
    if r:
        m.update(cw=1 if r["found"] else 0, cw_wpm=r["wpm"] if r["found"] else None, cw_score=r["score"])
        if r["found"] and not r["inv"] and abs(center + r["tone"] - m["tone"]) > 15:
            at = measure(first, rate, center, win, need_keyed=False, at=center + r["tone"])
            if at:
                m.update(snr=at["snr"], tone=at["tone"], keyed=at["keyed"])
    return m


def _next(blocks):
    """Nächster Block – None am Ende, auch wenn der Empfänger beim Weiterhören aussetzt: die Messung davor bleibt gültig."""
    try:
        return next(blocks, None)
    except RuntimeError:
        return None


def _cw_find(x, rate, call, center, win, blocks, stop):
    """Kennung suchen (auf dem Pi einige Sekunden), währenddessen den Datenstrom weiterlesen – sonst läuft der Puffer der
    Soundkarte über und die Zeit der nächsten Messung stimmt nicht mehr. None = abgebrochen oder zu kurz."""
    import cwid
    box = {}

    def work():
        try:
            box["r"] = cwid.find(x, rate, call, center, win)
        except Exception as e:                                   # die Messung zählt auch ohne Kennung
            box["error"] = f"{type(e).__name__}: {e}"
    th = threading.Thread(target=work, daemon=True, name="beacon-cw")
    th.start()
    while th.is_alive() and not stop():
        if _next(blocks) is None:
            th.join()
    if "error" in box:
        import applog
        applog.log("WARN", "beacons", "beacon_item_failed", call=call, error=box["error"][:160])
    return box.get("r")


def cw_call(it):
    """Rufzeichen, dessen CW-Kennung bei dieser Pool-Bake zu suchen ist – None bei Baken, die laut Liste nur digital senden."""
    if it.get("mgm"):
        return None
    for b in by_call(it.get("call")):
        if abs(b["f"] - it["f"]) <= 10_000 and (str(b.get("keying") or "").upper() in NO_CW or str(b.get("mgm") or "").upper() in NO_CW):
            return None
    return it.get("call")


def measure_pi4(blocks, rate, minute, call, center=0.0, win=WIN_HZ, stop=lambda: False, loc=None):
    """Eine PI4-Bake (1.8.254): die Minute ab minute + PI4_FROM bis minute + PI4_TO aus dem Datenstrom (Ton bei rate mit
    dem Träger bei center Hz oder I/Q bei FS mit dem Träger bei 0 Hz). Pegel nur im CW- und Trägerteil (ab 25,5 s), die
    genaue Lage des Trägers aus dem Trägerteil, die Tonfolge des Rufzeichens im PI4-Teil. Gehört: Träger über HEARD_DB
    oder Tonfolge gefunden. → dict (wie measure, dazu mgm, pi4 = dB in 2,5 kHz oder None, pi4_dt, off_hz) oder None.
    1.8.257: loc = Locator der Bake – auch „ /Locator“ zählt als erkannt; pi4_msg = „call“, „loc“ oder der Code einer
    Alarm-/Zustandsmeldung (pi4.STATUS – gehört, aber nicht erkannt: pi4 bleibt None)."""
    import numpy as np
    import pi4
    start_at, need = minute + PI4_FROM, int((PI4_TO - PI4_FROM) * rate)
    parts, n, t_start = [], 0, None
    for t, x in blocks:
        if stop():
            raise Interrupted([])
        if t_start is None:
            if t + len(x) / rate <= start_at:
                continue
            k = max(0, int(round((start_at - t) * rate)))
            x, t_start = x[k:], t + k / rate
        parts.append(x)
        n += len(x)
        if t_start + n / rate >= minute + PI4_TO:
            break
    if stop() and (t_start is None or t_start + n / rate < minute + PI4_TO - 1):   # Datenstrom endete, weil abgebrochen wurde
        raise Interrupted([])
    if t_start is None or n < rate * 30:
        return None
    x = np.concatenate(parts)[:need]
    t0 = t_start - minute                                        # Zeit von x[0] zur vollen Minute
    a = max(0, int((25.5 - t0) * rate))
    if len(x) - a < rate * 8:
        return None
    m = measure(x[a:], rate, center, win, need_keyed=False)
    if not m:
        return None
    z = pi4.baseband(x, rate, center)
    d = pi4.detect(z, call, t0, win, loc=loc) or {}
    st = d.get("status")                                         # Zustandsmeldung statt Kennung (1.8.257)
    off = None
    if m["heard"]:
        off = pi4.carrier(z, t0, near=m["tone"] - center)
    elif d.get("found") or st:                                   # Träger zu schwach: dort messen, wo die Tonfolge war
        df = d["df"] if d.get("found") else d["status_df"]
        m = measure(x[a:], rate, center, win, need_keyed=False, at=center + df) or m
        off = df
    return dict(m, heard=bool(m["heard"] or d.get("found") or st), keyed=False, stages=0, t=int(minute), mgm="PI4",
                pi4=d["snr"] if d.get("found") else None,
                pi4_dt=d["dt"] if d.get("found") else (d["status_dt"] if st else None),
                pi4_msg=d["kind"] if d.get("found") else st,
                off_hz=off if off is not None else (round(m["tone"] - center, 1) if m["heard"] else None))


# ---------------------------------------------------------------- Empfang
def arecord_blocks(audio, rate=48000, block_s=0.1, stop=lambda: False):
    """Ton der Soundkarte als (Zeit des ersten Werts, float-Block). Die Zeit zählt über die Zahl der Werte – kein
    Zittern durch das Lesen."""
    import subprocess
    import numpy as np
    p = subprocess.Popen(["arecord", "-q", "-D", audio, "-f", "S16_LE", "-r", str(rate), "-c", "1", "-t", "raw"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    t0, n = None, 0
    try:
        while not stop():
            raw = p.stdout.read(int(rate * block_s) * 2)
            if not raw:
                if p.poll() is not None:
                    raise RuntimeError("Soundkarte des Funkgeräts liefert nichts (belegt oder abgezogen?)")
                continue
            x = np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
            if t0 is None:
                t0 = time.time() - len(x) / rate
            yield t0 + n / rate, x
            n += len(x)
    finally:
        p.kill()
        p.wait()


def _stop_proc(p):
    import signal
    import subprocess
    for sig, wait in ((signal.SIGINT, 3), (signal.SIGKILL, 2)):
        try:
            p.send_signal(sig)
            p.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue
        except Exception:
            return


CLIP_MAX = 0.02          # Direktabtastung: mehr als 2 % der Rohwerte am Anschlag → Messung verworfen (1.8.267)


def drop_clipped(rows, clips, window_s=None, limit=CLIP_MAX):
    """Messungen verwerfen, während derer der Wandler übersteuert war. clips = [(Zeit, Anteil am Anschlag)] je
    Rohstück aus stick_blocks; window_s = SLOT_S für NCDXF (je Bake ihr 10-s-Fenster ab r["t"]), None = alles
    (Pool-Bake). → (behaltene Messungen, Zahl verworfen, schlimmster Anteil)."""
    if not clips:
        return list(rows), 0, 0.0
    keep, worst = [], 0.0
    for r in rows:
        if window_s and r.get("t") is not None:
            sel = [fr for t, fr in clips if r["t"] <= t < r["t"] + window_s]
        else:
            sel = [fr for _, fr in clips]
        fr = sum(sel) / len(sel) if sel else 0.0
        worst = max(worst, fr)
        if fr <= limit:
            keep.append(r)
    return keep, len(rows) - len(keep), worst


def stick_blocks(f_hz, rtl, stop=lambda: False, block_s=0.25, clip=None):
    """I/Q vom Stick um f_hz als (Zeit des ersten Werts, komplexer Block bei FS) mit der Bake bei 0 Hz. rtl_sdr läuft
    durchgehend, IQ_OFF über der Bake abgestimmt (der Gleichanteil des Sticks liegt so weit außerhalb des Fensters);
    gemischt und heruntergerechnet wird Stück für Stück mit Überlappung, ohne Naht (Wert k gehört zur Zeit des
    Rohwerts k·30). rtl = {binary, d, ppm, gain,
    bias_t} (webapp._beacon_rtl), dazu direct = Schalter der Direktabtastung für rtl_sdr (Kurzwelle, 1.8.267 –
    dann ohne Verstärkung). clip: Liste, bekommt je Rohstück (Zeit, Anteil der Werte am Anschlag 0/255)."""
    import select
    import subprocess
    import numpy as np
    from scipy.signal import resample_poly
    W, down = IQ_WIDE, IQ_WIDE // FS
    cmd = [rtl.get("binary") or "rtl_sdr", "-f", str(int(f_hz) + IQ_OFF), "-s", str(W), "-d", str(rtl.get("d", "0")),
           "-p", str(int(rtl.get("ppm") or 0))]
    if rtl.get("direct"):
        cmd += [str(x) for x in rtl["direct"]]
    elif rtl.get("gain"):
        cmd += ["-g", str(rtl["gain"])]
    if rtl.get("bias_t"):
        cmd += ["-T"]
    cmd.append("-")
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    fd = p.stdout.fileno()
    w = 2.0 * math.pi * IQ_OFF / W                                # Bake liegt IQ_OFF unter der Abstimmung → nach 0 Hz
    H = 10 * down                                                 # halbe Länge des Filters von resample_poly
    need = int(W * block_s) // down * down * 2
    buf, tail, n_in, n_out, t0 = bytearray(), np.zeros(H, np.complex64), 0, 0, None
    try:
        while not stop():
            r, _, _ = select.select([fd], [], [], NO_DATA_S)
            if not r:
                raise RuntimeError(f"Stick liefert keine Daten ({NO_DATA_S:.0f} s)")
            chunk = os.read(fd, 1 << 17)
            if not chunk:
                raise RuntimeError("rtl_sdr beendet – Stick belegt oder abgezogen?")
            if t0 is None:
                t0 = time.time() - (len(chunk) // 2) / W
            buf += chunk
            if len(buf) < need:
                continue
            k = len(buf) // 2 * 2
            u = np.frombuffer(bytes(buf[:k]), dtype=np.uint8).reshape(-1, 2)
            del buf[:k]
            if clip is not None:
                clip.append((t0 + n_in / W, float(np.count_nonzero((u == 0) | (u == 255))) / u.size))
            z = ((u[:, 0].astype(np.float32) - 127.5) + 1j * (u[:, 1].astype(np.float32) - 127.5)) / 127.5
            z = (z * np.exp(1j * np.mod(w * np.arange(n_in, n_in + len(z), dtype=np.float64), 2 * math.pi))).astype(np.complex64)
            n_in += len(z)
            zz = np.concatenate([tail, z])
            # nur Werte ausgeben, deren Filter ganz in zz liegt – der Rest kommt mit dem nächsten Stück (keine Naht)
            i0, i1 = H // down, (len(zz) - 1 - H) // down
            if i1 < i0:
                tail = zz
                continue
            y = resample_poly(zz, 1, down)[i0:i1 + 1].astype(np.complex64)
            tail = zz[(i1 + 1) * down - H:]
            yield t0 + n_out / FS, y
            n_out += len(y)
    finally:
        _stop_proc(p)


def pmsdr_blocks(f_hz, pm, stop=lambda: False, block_s=0.25, clip=None, reader=None):
    """I/Q der PMSDR um f_hz wie stick_blocks: (Zeit des ersten Werts, komplexer Block bei FS), Bake bei 0 Hz (1.8.274).
    pm = {tune(hz), card, dev, rate, conj, ppm}: die PMSDR wird PM_OFF über der Bake abgestimmt (ihr Quarz um ppm
    verschoben, wie bei der Kurzwellensuche), die Soundkarte liefert links I, rechts Q mit 16 Bit; gemischt und
    heruntergerechnet wird Stück für Stück ohne Naht. clip bekommt je Stück (Zeit, Anteil der Werte am Anschlag).
    reader: nur für den Selbsttest (liefert Rohbytes statt arecord)."""
    import select
    import subprocess
    import numpy as np
    from math import gcd
    from scipy.signal import resample_poly
    rate = int(pm.get("rate") or 48000)
    ppm = float(pm.get("ppm") or 0.0)
    center = int(round((int(f_hz) + PM_OFF) / (1.0 + ppm * 1e-6)))
    pm["tune"](center)
    off = int(f_hz) - center * (1.0 + ppm * 1e-6)                   # Bake im Basisband (≈ −PM_OFF)
    w = -2.0 * math.pi * off / rate
    g = gcd(rate, FS)
    up, down = FS // g, rate // g
    H = 10 * max(up, down)
    need = int(rate * block_s) * 4
    p = None
    if reader is None:
        p = subprocess.Popen(["arecord", "-q", "-D", f"plughw:{pm['card']},{pm.get('dev', 0)}", "-f", "S16_LE", "-r", str(rate),
                              "-c", "2", "-t", "raw"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        fd = p.stdout.fileno()

        def reader():
            r, _, _ = select.select([fd], [], [], NO_DATA_S + 2)       # Soundkarte öffnen dauert am Pi über 1 s
            if not r:
                raise RuntimeError(f"Soundkarte der PMSDR liefert keine Daten ({NO_DATA_S + 2:.0f} s)")
            b = os.read(fd, 1 << 16)
            if not b:
                raise RuntimeError("arecord beendet – Soundkarte der PMSDR belegt oder abgezogen?")
            return b
    buf, tail, n_in, n_out, t0 = bytearray(), np.zeros(0, np.complex64), 0, 0, None
    try:
        while not stop():
            chunk = reader()
            if t0 is None:
                t0 = time.time() - (len(chunk) // 4) / rate
            buf += chunk
            if len(buf) < need:
                continue
            k = len(buf) // 4 * 4
            a = np.frombuffer(bytes(buf[:k]), dtype="<i2").reshape(-1, 2)
            del buf[:k]
            if clip is not None:
                clip.append((t0 + n_in / rate, float(np.count_nonzero(np.abs(a.astype(np.int32)) >= 32700)) / a.size))
            i = a[:, 0].astype(np.float32) / 32768.0
            q = a[:, 1].astype(np.float32) / 32768.0
            z = (i - 1j * q) if pm.get("conj") else (i + 1j * q)
            z = (z * np.exp(1j * np.mod(w * np.arange(n_in, n_in + len(z), dtype=np.float64), 2 * math.pi))).astype(np.complex64)
            n_in += len(z)
            zz = np.concatenate([tail, z])
            # wie stick_blocks: nur Werte, deren Filter ganz in zz liegt; Länge auf Vielfache von down
            m = (len(zz) - 2 * H) // down * down
            if m <= 0:
                tail = zz
                continue
            seg = zz[:m + 2 * H]
            y = resample_poly(seg, up, down)
            a0 = H * up // down
            y = y[a0:a0 + m * up // down].astype(np.complex64)
            tail = zz[m:]
            yield t0 + n_out / FS, y
            n_out += len(y)
    finally:
        if p is not None:
            _stop_proc(p)


def purge_direct(path=None):
    """Einmal aufräumen (1.8.270): Messungen des Sticks unter 24 MHz (Direktabtastung, 1.8.267–1.8.269) waren nicht
    verlässlich – löschen und die Tagesmittel der betroffenen Tage neu rechnen. → Zahl gelöschter Messungen."""
    if not Path(path or DB).exists():
        return 0
    with _db_lock:
        db = _db(path)
        try:
            ts = [r[0] for r in db.execute("SELECT t FROM obs WHERE dev='rtlsdr' AND f IS NOT NULL AND f<?", (STICK_MIN,))]
            if not ts:
                return 0
            db.execute("DELETE FROM obs WHERE dev='rtlsdr' AND f IS NOT NULL AND f<?", (STICK_MIN,))
            for d in sorted({_day(x) for x in ts}):
                a = _day_start(d)
                db.execute("DELETE FROM daily WHERE day=?", (d,))
                db.execute("INSERT INTO daily SELECT ?, call, band, AVG(CASE WHEN heard THEN snr END), MAX(CASE WHEN heard THEN snr END), "
                           "SUM(heard), COUNT(*) FROM obs WHERE t>=? AND t<? GROUP BY call, band", (d, a, a + 86400))
            db.commit()
            return len(ts)
        finally:
            db.close()


def purge_unproven(before, path=None):
    """Einmal je Datenbank aufräumen (1.8.278): NCDXF-Messungen von vor 1.8.277 zählten jedes Signal, das an- und ausging –
    echte Baken und Fremdsignale lassen sich darin nicht mehr trennen. Löscht sie (Beginn vor before), dazu ihre
    Tagesmittel; der Tag von before wird aus dem Rest neu gerechnet. Pool-Baken bleiben, wie sie sind.
    Dass aufgeräumt ist, steht in der Datenbank selbst (user_version) – auch eine alte, später zurückgespielte Sicherung
    wird so noch bereinigt. → (Zahl gelöschter Messungen, betroffene Monate) oder None (nichts zu tun)."""
    if not Path(path or DB).exists():
        return None
    q = ",".join("?" * len(CALLS))
    b = ",".join("?" * len(BANDS))
    ncdxf = f"call IN ({q}) AND band IN ({b})"
    who = CALLS + BAND_NAMES
    freqs = tuple(f for _, f in BANDS)
    with _db_lock:
        db = _db(path)
        try:
            if db.execute("PRAGMA user_version").fetchone()[0] >= DB_PROVEN:
                return None
            last = _day(before)
            means = lambda: set(db.execute(f"SELECT day, call, band, heard, n FROM daily WHERE day<=? AND {ncdxf}", (last,) + who))
            old = means()
            n = db.execute(f"DELETE FROM obs WHERE t<? AND {ncdxf} AND (f IS NULL OR f IN ({b}))", (int(before),) + who + freqs).rowcount
            db.execute(f"DELETE FROM daily WHERE day<=? AND {ncdxf}", (last,) + who)
            db.execute("INSERT INTO daily SELECT strftime('%Y-%m-%d', t, 'unixepoch') d, call, band, AVG(CASE WHEN heard THEN snr END), "
                       f"MAX(CASE WHEN heard THEN snr END), SUM(heard), COUNT(*) FROM obs WHERE t<? AND {ncdxf} GROUP BY d, call, band",
                       (_day_start(last) + 86400,) + who)
            ms = sorted({r[0][:7] for r in old - means()})
            db.execute(f"PRAGMA user_version={DB_PROVEN}")
            db.commit()
            return n, ms
        finally:
            db.close()


def run_round(bands, tune, blocks, t0, rate=48000, state=None, stop=lambda: False, iq=False):
    """NCDXF-Bänder hören: bands = Namen in Reihenfolge, je Band 3 min ab t0 (auf 180 s ausgerichtet). Funkgerät:
    tune(hz) stellt es kurz vor jedem Band (eigener Faden, der Ton fließt weiter). Stick (iq=True, tune=None): ein
    Band je Aufruf, blocks liefert I/Q mit der Bake bei 0 Hz. → Liste der Messungen; unterbrochen: Interrupted mit dem
    bis dahin Gemessenen. state bekommt band/call/done/total (done0, rest: was die Runde davor/danach zählt)."""
    import numpy as np
    state = state if state is not None else {}
    plan = []                                                    # (Fenster-Beginn, -Ende, Band, Bake, Slot-Beginn)
    for j, name in enumerate(bands):
        bi = BAND_NAMES.index(name)
        for s in range(CYCLE_S // SLOT_S):
            ts = t0 + j * CYCLE_S + s * SLOT_S
            plan.append((ts - NX.LEAD_S, ts + SLOT_S - GUARD_S[1], name, beacon_at(bi, ts), ts))
    n_plan = len(plan)
    done0, rest = int(state.get("done0") or 0), int(state.get("rest") or 0)
    tunes = [] if tune is None else [(t0 + j * CYCLE_S - 0.5, dict(BANDS)[name] - TONE_HZ, name) for j, name in enumerate(bands)]
    if tune is None and bands:
        state["band"] = bands[0]
    out, chunks, nbuf, tb, threads = [], [], 0, None, []
    for t, x in blocks:
        if stop() or state.get("stop"):
            raise Interrupted(out)
        if tb is None:
            tb = t
        chunks.append(x)
        nbuf += len(x)
        tnow = tb + nbuf / rate
        while tunes and tnow >= tunes[0][0]:
            _, hz, name = tunes.pop(0)
            state["band"] = name
            th = threading.Thread(target=tune, args=(hz,), daemon=True, name="beacon-tune")
            th.start()
            threads.append(th)
        measured = False
        while plan and tnow >= plan[0][1]:
            if len(chunks) > 1:                                  # erst zum Messen zusammenfügen (Pi schonen)
                chunks = [np.concatenate(chunks)]
            a, b, name, call, ts = plan.pop(0)
            i0, i1 = int((a - tb) * rate), int((b - tb) * rate)
            f = dict(BANDS)[name]
            m = (measure_ncdxf(chunks[0][max(0, i0):max(0, i1)], rate, call, tb + max(0, i0) / rate - ts,
                               center=0.0 if iq else TONE_HZ, win=iq_win(f) if iq else WIN_HZ) if i1 > 0 else None)
            if m:
                out.append(dict(m, t=int(ts), band=name, call=call, f=f))
            state.update(call=call, done=done0 + n_plan - len(plan), total=done0 + n_plan + rest)
            measured = True
        if not plan:
            break
        lead = plan[0][0] - tb
        if measured or lead > 2.0:                               # was vor dem nächsten Fenster liegt, wegwerfen
            keep = min(nbuf, int(max(0.0, lead) * rate))
            if keep > 0:
                if len(chunks) > 1:
                    chunks = [np.concatenate(chunks)]
                chunks, nbuf, tb = [chunks[0][keep:]], nbuf - keep, tb + keep / rate
    for th in threads:
        th.join(timeout=10)
    if plan and (stop() or state.get("stop")):                  # Datenstrom endete, weil abgebrochen wurde
        raise Interrupted(out)
    return out


# ---------------------------------------------------------------- Bakenliste der IARU, Umkreis, eingefügte Liste
_list_cache = {"key": None, "rows": []}


def iaru_list(path=None):
    """share/beacons/iaru_r1.csv → [{call, f, loc, qth, status, keying, mgm}] (einmal gelesen, dann zwischengespeichert)."""
    p = Path(path or LIST)
    try:
        key = (str(p), p.stat().st_mtime)
    except OSError:
        return []
    if _list_cache["key"] == key:
        return _list_cache["rows"]
    rows = []
    with open(p, encoding="utf-8") as fh:
        for r in csv.DictReader((ln for ln in fh if not ln.startswith("#")), delimiter=";"):
            try:
                f = int(round(float(r["khz"]) * 1000))
            except (KeyError, TypeError, ValueError):
                continue
            loc = loc_norm(r.get("loc"))
            if not loc or not CALL_RE.match(r.get("call") or ""):
                continue
            rows.append({"call": r["call"], "f": f, "loc": loc, "qth": (r.get("qth") or "")[:40], "status": r.get("status") or "?",
                         "keying": r.get("keying") or "", "mgm": r.get("mgm") or ""})
    _list_cache.update(key=key, rows=rows)
    return rows


def hf_list(my_locator=None, path=None):
    """Kurzwellenbaken zum Anhaken (1.8.305, share/beacons/hf.csv): [{call, f, band, loc, qth, w, seen, land, mgm, dwell, from, to, km, az}]
    nach Frequenz; Entfernung und Richtung nur hier gerechnet, None ohne eigenen Locator."""
    from satellites import locator_to_latlon
    me, out = _me(my_locator), []
    try:
        with open(path or HF_LIST, encoding="utf-8") as fh:
            rows = list(csv.DictReader((ln for ln in fh if not ln.startswith("#")), delimiter=";"))
    except OSError:
        return []
    for r in rows:
        try:
            e = _entry({"call": r["call"], "f": float(r["khz"]) * 1000, "loc": r["loc"], "qth": r["qth"], "dwell": r["dwell"],
                        "from": r["from"], "to": r["to"], "mgm": r["mgm"] or ""})
        except (KeyError, TypeError, ValueError):
            continue
        km, az = _dist_az(me, locator_to_latlon(e["loc"])) if me else (None, None)
        out.append(dict(e, band=band_of(e["f"]), w=float(r["w"]) if r.get("w") else None, seen=r.get("seen") or "", land=r.get("land") or "", km=km, az=az))
    return sorted(out, key=lambda e: e["f"])


def hf_toggle(entries, call, band, on, path=None):
    """Kurzwellenbake in den Pool legen oder herausnehmen → (Liste, geändert). Was schon da ist, bleibt, wie es eingestellt ist."""
    b = next((x for x in hf_list(path=path) if (x["call"], x["band"]) == (call, band)), None)
    if not b:
        raise ValueError("Diese Bake steht nicht in der Kurzwellenliste")
    if not on:
        out = [e for e in entries if (e["call"], band_of(e["f"])) != (call, band)]
        return out, len(out) != len(entries)
    out, added, _, full = merge(entries, [{k: b[k] for k in ("f", "call", "loc", "qth", "dwell", "from", "to", "on", "mgm")}])
    if full:
        raise ValueError(f"Der Pool ist voll – höchstens {MAX_ENTRIES} Baken")
    return out, bool(added)


def by_call(call, path=None):
    """Baken der Liste mit diesem Rufzeichen (ohne /B o. Ä.), nach Frequenz – ein Eintrag je Band."""
    base = str(call or "").upper().split("/")[0]
    return sorted((b for b in iaru_list(path) if b["call"].split("/")[0] == base), key=lambda b: b["f"])


def known_list(path=None):
    """Bakenliste fürs Dashboard (Vorschläge beim Rufzeichen, 1.8.245): Rufzeichen, Frequenz, Locator, Ort, Band,
    Status, Hörzeit."""
    return [{"call": b["call"], "f": b["f"], "loc": b["loc"][:6], "qth": b["qth"], "band": band_of(b["f"]), "status": b["status"],
             "dwell": dwell_for(b), "mgm": "PI4" if (b.get("mgm") or "").upper() == "PI4" else ""}
            for b in sorted(iaru_list(path), key=lambda b: (b["call"], b["f"]))]


def mgm_of(call, f, path=None):
    """Betriebsart laut Bakenliste (1.8.254): "PI4", wenn die Bake mit diesem Rufzeichen (ohne /B) bis 10 kHz neben f
    dort mit PI4 steht, sonst ""."""
    base = str(call or "").upper().split("/")[0]
    try:
        f = int(f)
    except (TypeError, ValueError):
        return ""
    hit = next((b for b in iaru_list(path) if b["call"].split("/")[0] == base and abs(b["f"] - f) <= 10_000), None)
    return "PI4" if hit and (hit.get("mgm") or "").strip().upper() == "PI4" else ""


def dwell_for(b):
    """Hörzeit für eine Bake aus der Liste: mit Digitalbetrieb (PI4, JT4 …) 60 s, sonst 30 s."""
    return DWELL_MGM if (b.get("mgm") or "").strip() else DWELL_DEFAULT


def _me(my_locator):
    from satellites import locator_to_latlon
    try:
        return locator_to_latlon(my_locator) if my_locator else None
    except ValueError:
        return None


def nearby(my_locator, radius_km, path=None, lo=STICK_MIN, hi=STICK_MAX):
    """Baken der Liste in Betrieb, im Umkreis und im Bereich des Sticks, nach Entfernung. Rechnet nur hier – der
    Locator geht nirgends hin."""
    from satellites import locator_to_latlon
    me = _me(my_locator)
    if not me:
        raise ValueError("Erst den eigenen Locator eintragen (Einstellungen → Station)")
    out = []
    for b in iaru_list(path):
        if b["status"] != "O" or not lo <= b["f"] <= hi:
            continue
        km, az = _dist_az(me, locator_to_latlon(b["loc"]))
        if km <= radius_km:
            out.append(dict(b, km=km, az=az, band=band_of(b["f"])))
    out.sort(key=lambda b: (b["km"], b["f"]))
    return out


def merge(entries, new):
    """Neue Einträge an die Liste hängen: was (Rufzeichen, Band) schon hat, bleibt; höchstens MAX_ENTRIES.
    → (Liste, hinzugefügt, schon da, kein Platz mehr)."""
    have = {(e["call"], band_of(e["f"])) for e in entries}
    out, added, dup, full = list(entries), 0, 0, 0
    for e in new:
        k = (e["call"], band_of(e["f"]))
        if k in have:
            dup += 1
            continue
        if len(out) >= MAX_ENTRIES:
            full += 1
            continue
        have.add(k)
        out.append(e)
        added += 1
    return sorted(out, key=lambda e: (e["f"], e["call"])), added, dup, full


def from_list(b):
    return {"f": b["f"], "call": b["call"], "loc": b["loc"][:6], "qth": b.get("qth") or "", "dwell": dwell_for(b),
            "from": "", "to": "", "on": True, "mgm": "PI4" if (b.get("mgm") or "").upper() == "PI4" else ""}


def parse_paste(text, path=None):
    """Eingefügte Liste, eine Bake pro Zeile – Frequenz, Rufzeichen, Locator (optional), Trennzeichen Leerzeichen, Tab,
    Semikolon oder Komma neben Buchstaben; Reihenfolge egal. Fehlt der Locator, kommt er aus der IARU-Liste (gleiches
    Rufzeichen, Frequenz bis 10 kHz daneben), ebenso Ort und Hörzeit. Fehlt die Frequenz, kommt sie aus der Liste, wenn
    das Rufzeichen dort genau ein Band hat oder nur eins in Betrieb ist (1.8.245). → (Einträge, [(Zeile, Grund)])."""
    known = iaru_list(path)
    out, errors = [], []
    for no, line in enumerate(str(text or "").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        s = re.sub(r",(?=\s*[A-Za-z])|(?<=[A-Za-z]),", " ", s)
        f = call = loc = None
        rest = []
        for tok in re.split(r"[\s;|]+", s):
            if not tok:
                continue
            if loc is None and LOC_RE.match(tok) and not re.match(r"^\d", tok):
                loc = loc_norm(tok)
            elif f is None and re.match(r"^\d{1,10}([.,]\d+)?$", tok):
                try:
                    f = _freq(tok)
                except ValueError as e:
                    errors.append((no, str(e)))
                    f = False
            elif call is None and CALL_RE.match(tok.upper()):
                call = tok.upper()
            else:
                rest.append(tok)
        if f is False:
            continue
        if f is None and call is None:
            if not re.search(r"\d", s):
                continue                                         # Kopfzeile o. Ä.
            errors.append((no, "nicht verstanden"))
            continue
        if call is None:
            errors.append((no, "Rufzeichen fehlt"))
            continue
        if f is None:                                            # nur Rufzeichen (1.8.245): Frequenz aus der Liste
            hits = by_call(call, path)
            if len(hits) > 1 and sum(b["status"] == "O" for b in hits) == 1:
                hits = [b for b in hits if b["status"] == "O"]   # nur ein Band in Betrieb: das
            if len(hits) != 1:
                errors.append((no, "mehrere Bänder – bitte Frequenz dazu" if hits else "nicht in der Bakenliste – bitte Frequenz dazu"))
                continue
            f = hits[0]["f"]
        hit = next((b for b in known if b["call"].split("/")[0] == call.split("/")[0] and abs(b["f"] - f) <= 10_000), None)
        e = {"f": f, "call": call, "loc": (loc or (hit["loc"] if hit else ""))[:6], "qth": (hit or {}).get("qth", "")
             or " ".join(rest)[:40], "dwell": dwell_for(hit) if hit else DWELL_DEFAULT, "from": "", "to": "", "on": True,
             "mgm": "PI4" if hit and (hit.get("mgm") or "").upper() == "PI4" else ""}
        out.append(e)
    return out, errors


# ---------------------------------------------------------------- Datenbank
_db_lock = threading.Lock()


ID_SQL = "(cw IS NOT NULL OR mgm='PI4')"                       # Messungen, in denen das Rufzeichen gesucht wurde


def _db(path=None):
    p = Path(path or DB)
    p.parent.mkdir(parents=True, exist_ok=True)
    fresh = not p.exists() or p.stat().st_size == 0
    db = sqlite3.connect(p, timeout=15)
    db.execute("PRAGMA journal_mode=WAL")
    if fresh:                                                    # neu angelegt: nichts Altes drin, nie aufräumen (1.8.279)
        db.execute(f"PRAGMA user_version={DB_PROVEN}")
    db.execute("CREATE TABLE IF NOT EXISTS obs (t INTEGER, band TEXT, call TEXT, snr REAL, tone REAL, heard INTEGER, stages INTEGER)")
    cols = {r[1] for r in db.execute("PRAGMA table_info(obs)")}
    for c, typ in (("f", "INTEGER"), ("keyed", "INTEGER"), ("dev", "TEXT"),      # 1.8.243: Frequenz, getastet, Empfänger
                   ("mgm", "TEXT"), ("pi4", "REAL"), ("pi4_dt", "REAL"), ("off_hz", "REAL"),   # 1.8.254: PI4
                   ("pi4_msg", "TEXT"),
                   ("cw", "INTEGER"), ("cw_wpm", "REAL")):                            # 1.8.299: CW-Kennung erkannt (1/0), Tempo
        if c not in cols:
            db.execute(f"ALTER TABLE obs ADD COLUMN {c} {typ}")
    db.execute("CREATE INDEX IF NOT EXISTS obs_cbt ON obs (call, band, t)")
    db.execute("CREATE INDEX IF NOT EXISTS obs_t ON obs (t)")
    db.execute(f"CREATE INDEX IF NOT EXISTS obs_id ON obs (t) WHERE {ID_SQL}")
    db.execute("CREATE TABLE IF NOT EXISTS daily (day TEXT, call TEXT, band TEXT, mean REAL, best REAL, heard INTEGER, n INTEGER, "
               "PRIMARY KEY (day, call, band))")
    return db


def _day(t):
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def save(rows, path=None):
    """Messungen einer Runde speichern und die Tagesmittel der betroffenen Tage neu rechnen (ein Schreibvorgang)."""
    if not rows:
        return
    days = sorted({_day(r["t"]) for r in rows})
    with _db_lock:
        db = _db(path)
        try:
            db.executemany("INSERT INTO obs (t, band, call, snr, tone, heard, stages, f, keyed, dev, mgm, pi4, pi4_dt, off_hz, pi4_msg, cw, cw_wpm) "
                           "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           [(r["t"], r["band"], r["call"], r["snr"], r["tone"], 1 if r["heard"] else 0, r.get("stages") or 0,
                             r.get("f"), None if r.get("keyed") is None else (1 if r["keyed"] else 0), r.get("dev"),
                             r.get("mgm") or None, r.get("pi4"), r.get("pi4_dt"), r.get("off_hz"), r.get("pi4_msg") or None, r.get("cw"), r.get("cw_wpm")) for r in rows])
            for d in days:
                a = _day_start(d)
                db.execute("DELETE FROM daily WHERE day=?", (d,))
                db.execute("INSERT INTO daily SELECT ?, call, band, AVG(CASE WHEN heard THEN snr END), MAX(CASE WHEN heard THEN snr END), "
                           "SUM(heard), COUNT(*) FROM obs WHERE t>=? AND t<? GROUP BY call, band", (d, a, a + 86400))
            db.execute("DELETE FROM obs WHERE t<?", (int(time.time()) - RAW_DAYS * 86400,))
            db.commit()
        finally:
            db.close()


def _day_start(d):
    import calendar
    return calendar.timegm(time.strptime(d, "%Y-%m-%d"))


def _month_range(month):
    a = _day_start(month + "-01")
    y, m = int(month[:4]), int(month[5:7])
    return a, _day_start(f"{y + (m == 12):04d}-{m % 12 + 1:02d}-01")


def months(path=None):
    """Monate mit Daten, neueste zuerst (JJJJ-MM)."""
    if not Path(path or DB).exists():
        return []
    db = _db(path)
    try:
        return [r[0] for r in db.execute("SELECT DISTINCT substr(day,1,7) m FROM daily ORDER BY m DESC")]
    finally:
        db.close()


def month_meta(month, path=None):
    """Für den Steckbrief auf der Webseite (1.8.248): Empfänger und Bänder dieses Monats, letzte Messung, erster Tag mit
    Daten. Empfänger aus den Einzelmessungen (die 90 Tage bleiben), Bänder auch aus den Tagesmitteln."""
    out = {"devs": [], "bands": [], "last": None, "first_day": None}
    if not Path(path or DB).exists():
        return out
    a, b = _month_range(month)
    db = _db(path)
    try:
        out["devs"] = sorted({r[0] for r in db.execute("SELECT DISTINCT dev FROM obs WHERE t>=? AND t<? AND dev IS NOT NULL", (a, b))})
        bands = {r[0] for r in db.execute("SELECT DISTINCT band FROM daily WHERE substr(day,1,7)=?", (month,))}
        bands |= {r[0] for r in db.execute("SELECT DISTINCT band FROM obs WHERE t>=? AND t<?", (a, b))}
        out["bands"] = sorted(bands, key=band_rank)
        out["last"] = db.execute("SELECT MAX(t) FROM obs WHERE t>=? AND t<?", (a, b)).fetchone()[0]
        out["first_day"] = db.execute("SELECT MIN(day) FROM daily WHERE substr(day,1,7)=?", (month,)).fetchone()[0]
    finally:
        db.close()
    return out


def trends(path=None, now=None):
    """Zurzeit stärker oder schwächer als sonst (1.8.298)? {Bake: {Band: {dir: 1/0/−1, now, ref}}} – verglichen werden die
    letzten bis zu drei Messungen der letzten zwölf Stunden mit den sieben Tagen davor, ab TREND_DB zählt es. Eine sonst
    kaum gehörte Bake gilt erst mit zwei dieser Messungen als stärker: Eine einzelne kann eine Störung sein. Ohne genug
    Messungen kein Eintrag."""
    now, out = time.time() if now is None else now, {}
    if not Path(path or DB).exists():
        return out
    db = _db(path)
    try:
        cut = now - 12 * 3600
        last = {}
        for call, band, snr, heard in db.execute("SELECT call, band, snr, heard FROM obs WHERE t>=? AND t<=? ORDER BY t DESC", (cut, now)):
            r = last.setdefault((call, band), [])
            if len(r) < 3:
                r.append((snr, heard))
        for call, band, ref, hd, n in db.execute("SELECT call, band, AVG(CASE WHEN heard THEN snr END), SUM(heard), COUNT(*) FROM obs "
                                                 "WHERE t>=? AND t<? GROUP BY call, band", (now - 7 * 86400, cut)):
            r = last.get((call, band)) or []
            h = [s for s, ok in r if ok]
            if not r or n < 5:
                continue
            cur = sum(h) / len(h) if h else None
            if not h:
                way = -1 if len(r) == 3 and hd >= n * 0.5 else None      # sonst meist da, jetzt dreimal nicht
            elif hd < n * 0.2:
                way = 1 if len(h) >= 2 else None
            else:
                way = 0 if abs(cur - ref) < TREND_DB else (1 if cur > ref else -1)
            if way is not None:
                out.setdefault(call, {})[band] = {"dir": way, "now": None if cur is None else round(cur, 1),
                                                  "ref": None if ref is None else round(ref, 1)}
    finally:
        db.close()
    return out


def _this_month(month, now):
    return month == _day(now)[:7]


def matrix(month, path=None, now=None):
    """{Bake: {Band: {mean, best, heard, n, days}}} – mean = Mittel der Tagesmittel (nur gehörte Messungen). Im laufenden
    Monat dazu trend (1.8.298)."""
    now = time.time() if now is None else now
    out = {}
    if not Path(path or DB).exists():
        return out
    db = _db(path)
    try:
        for call, band, mean, best, heard, n, days in db.execute(
                "SELECT call, band, AVG(mean), MAX(best), SUM(heard), SUM(n), COUNT(mean) FROM daily WHERE substr(day,1,7)=? "
                "GROUP BY call, band", (month,)):
            out.setdefault(call, {})[band] = {"mean": round(mean, 1) if mean is not None else None,
                                              "best": round(best, 1) if best is not None else None,
                                              "heard": heard or 0, "n": n or 0, "days": days or 0}
        a, b = _month_range(month)                               # Rufzeichen erkannt? [erkannt, geprüft] (1.8.299)
        for call, band, cn, cf, pn, pf in db.execute(
                "SELECT call, band, COUNT(cw), SUM(cw), SUM(mgm='PI4'), COUNT(CASE WHEN mgm='PI4' THEN pi4 END) FROM obs INDEXED BY obs_id "
                f"WHERE t>=? AND t<? AND {ID_SQL} GROUP BY call, band", (a, b)):
            c = out.get(call, {}).get(band)
            if c is not None:
                c.update({k: [f or 0, n] for k, f, n in (("cw", cf, cn), ("pi4", pf, pn)) if n})
    finally:
        db.close()
    if _this_month(month, now):
        for call, bands in trends(path, now).items():
            for band, tr in bands.items():
                if band in out.get(call, {}):
                    out[call][band]["trend"] = tr
    return out


def detail(call, month, path=None, now=None):
    """Alles zu einer Bake im Monat: je Band Tagesmittel, Stundenprofil (UTC), zuletzt gehört, letzte Messungen. Im
    laufenden Monat dazu h24 (1.8.298): die letzten 24 Stunden bis h24_end, je Stunde [Beginn, Mittel, gehört, Messungen]."""
    out = {"call": call, "month": month, "bands": {}}
    now = int(time.time() if now is None else now)
    h0 = now // 3600 * 3600 - 23 * 3600 if _this_month(month, now) else None
    if h0 is not None:
        out["h24_end"] = now
    if not CALL_RE.match(call or "") or not Path(path or DB).exists():
        return out
    a, b = _month_range(month)
    db = _db(path)
    try:
        bands = {r[0] for r in db.execute("SELECT DISTINCT band FROM daily WHERE call=? AND substr(day,1,7)=?", (call, month))}
        bands |= {r[0] for r in db.execute("SELECT DISTINCT band FROM obs WHERE call=? AND t>=? AND t<?", (call, a, b))}
        for band in sorted(bands, key=band_rank):
            days = [{"day": d, "mean": round(mn, 1) if mn is not None else None, "heard": h, "n": n}
                    for d, mn, h, n in db.execute("SELECT day, mean, heard, n FROM daily WHERE call=? AND band=? AND substr(day,1,7)=? "
                                                  "ORDER BY day", (call, band, month))]
            hours = {int(h): {"mean": round(mn, 1) if mn is not None else None, "heard": hd, "n": n}
                     for h, mn, hd, n in db.execute("SELECT (t % 86400) / 3600 h, AVG(CASE WHEN heard THEN snr END), SUM(heard), COUNT(*) "
                                                    "FROM obs WHERE call=? AND band=? AND t>=? AND t<? GROUP BY h", (call, band, a, b))}
            last = db.execute("SELECT t, snr FROM obs WHERE call=? AND band=? AND heard=1 ORDER BY t DESC LIMIT 1", (call, band)).fetchone()
            recent = [{"t": t, "snr": s, "heard": bool(hd), "stages": st, "tone": tn, "keyed": None if ky is None else bool(ky),
                       "dev": dv, "f": fq, "mgm": mg, "pi4": p4, "pi4_dt": pdt, "off_hz": oh, "pi4_msg": pm, "cw": cw}
                      for t, s, hd, st, tn, ky, dv, fq, mg, p4, pdt, oh, pm, cw in db.execute(
                          "SELECT t, snr, heard, stages, tone, keyed, dev, f, mgm, pi4, pi4_dt, off_hz, pi4_msg, cw FROM obs "
                          "WHERE call=? AND band=? AND t>=? AND t<? ORDER BY t DESC LIMIT 12", (call, band, a, b))]
            p4n, p4f, p4b = db.execute("SELECT COUNT(*), COUNT(pi4), MAX(pi4) FROM obs WHERE call=? AND band=? AND t>=? AND t<? "
                                       "AND mgm='PI4'", (call, band, a, b)).fetchone()
            p4l = db.execute("SELECT t, pi4 FROM obs WHERE call=? AND band=? AND pi4 IS NOT NULL ORDER BY t DESC LIMIT 1",
                             (call, band)).fetchone()
            p4loc = db.execute("SELECT COUNT(*) FROM obs WHERE call=? AND band=? AND t>=? AND t<? AND pi4_msg='loc'",
                               (call, band, a, b)).fetchone()[0]          # 1.8.257: davon über den Locator
            p4st = [{"t": t_, "code": c_} for t_, c_ in db.execute(      # 1.8.257: Alarm-/Zustandsmeldungen im Monat
                "SELECT t, pi4_msg FROM obs WHERE call=? AND band=? AND t>=? AND t<? AND mgm='PI4' AND pi4_msg IS NOT NULL "
                "AND pi4_msg NOT IN ('call', 'loc') ORDER BY t DESC LIMIT 5", (call, band, a, b))]
            h24 = [] if h0 is None else [[int(h) * 3600, round(mn, 1) if mn is not None else None, hd, n] for h, mn, hd, n in db.execute(
                "SELECT t / 3600 h, AVG(CASE WHEN heard THEN snr END), SUM(heard), COUNT(*) FROM obs WHERE call=? AND band=? AND t>=? AND t<=? "
                "GROUP BY h ORDER BY h", (call, band, h0, now))]
            cwn, cwf, cwt = db.execute("SELECT COUNT(cw), SUM(cw), MAX(CASE WHEN cw THEN t END) FROM obs WHERE call=? AND band=? AND t>=? AND t<?",
                                       (call, band, a, b)).fetchone()     # 1.8.299: CW-Kennung
            cww = db.execute("SELECT cw_wpm FROM obs WHERE call=? AND band=? AND t=? AND cw", (call, band, cwt)).fetchone() if cwt else None
            if days or hours or recent:
                out["bands"][band] = {"days": days, "hours": hours, "recent": recent, "h24": h24,
                                      "cw": {"n": cwn, "found": cwf or 0, "last": cwt, "wpm": round(cww[0]) if cww and cww[0] else None} if cwn else None,
                                      "last_heard": {"t": last[0], "snr": last[1]} if last else None,
                                      "pi4": {"n": p4n, "found": p4f, "best": p4b, "loc": p4loc, "status": p4st,
                                              "last": {"t": p4l[0], "snr": p4l[1]} if p4l else None} if p4n else None}
    finally:
        db.close()
    return out


def csv_text(month, call=None, path=None):
    """Messungen des Monats als CSV (Semikolon, Zeit UTC) – eine Bake oder alle. ablage_hz = Abstand des Tons zur
    Sollfrequenz (Funkgerät: Ton − 700 Hz)."""
    a, b = _month_range(month)
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\n")
    w.writerow(["zeit_utc", "bake", "band", "mhz", "snr_db", "gehoert", "stufen", "ton_hz", "ablage_hz", "getastet", "empfaenger",
                "pi4_db", "pi4_zeitversatz_s", "traeger_ablage_hz", "pi4_nachricht", "cw_kennung", "cw_wpm"])
    if Path(path or DB).exists():
        db = _db(path)
        try:
            q = ("SELECT t, call, band, snr, heard, stages, tone, f, keyed, dev, mgm, pi4, pi4_dt, off_hz, pi4_msg, cw, cw_wpm FROM obs WHERE t>=? AND t<?"
                 + (" AND call=?" if call else "") + " ORDER BY t, band")
            for t, c, band, snr, heard, stages, tone, fq, keyed, dev, mgm, p4, pdt, oh, pm, cw, wpm in db.execute(q, (a, b, call) if call else (a, b)):
                stick = dev in ("rtlsdr", "pmsdr")                # I/Q: Ton = Ablage (1.8.274: auch die PMSDR)
                fq = fq or dict(BANDS).get(band) or 0
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)), c, band, f"{fq / 1e6:.3f}", f"{snr:.1f}",
                            "ja" if heard else "nein", stages, "" if stick else f"{tone:.0f}",
                            f"{tone:.0f}" if stick else f"{tone - TONE_HZ:.0f}", "" if keyed is None else ("ja" if keyed else "nein"),
                            {"rtlsdr": "Stick", "pmsdr": "PMSDR"}.get(dev, "Funkgerät"),
                            "" if mgm != "PI4" else ("–" if p4 is None else f"{p4:.0f}"), "" if pdt is None else f"{pdt:.2f}",
                            "" if oh is None else f"{oh:.1f}",
                            {"call": "rufzeichen", "loc": "locator", None: ""}.get(pm, pm or ""),   # 1.8.257
                            "" if cw is None else ("ja" if cw else "nein"), "" if wpm is None else f"{wpm:.0f}"])   # 1.8.299
            w.writerow([])
            w.writerow(["tag_utc", "bake", "band", "mittel_db", "bester_db", "gehoert", "messungen"])
            q = "SELECT day, call, band, mean, best, heard, n FROM daily WHERE substr(day,1,7)=?" + (" AND call=?" if call else "") + " ORDER BY day, call, band"
            for d, c, band, mean, best, heard, n in db.execute(q, (month, call) if call else (month,)):
                w.writerow([d, c, band, "" if mean is None else f"{mean:.1f}", "" if best is None else f"{best:.1f}", heard, n])
        finally:
            db.close()
    return f.getvalue()


def table_text(month, path=None, en=False):
    """Tagestabelle (1.8.298): Baken untereinander, Tage nach rechts, darin das Tagesmittel in dB. Leer = nicht gemessen,
    „-“ = gemessen, aber nicht gehört. Deutsch mit Komma – aus 13.1 macht ein deutsches Excel sonst den 13. Januar."""
    a, b = _month_range(month)
    n = round((b - a) / 86400)
    num = lambda v: "-" if v is None else f"{v:.1f}" if en else f"{v:.1f}".replace(".", ",")
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\n")
    w.writerow((["beacon", "band"] if en else ["bake", "band"]) + list(range(1, n + 1)) + ["mean" if en else "mittel"])
    rows = {}
    if Path(path or DB).exists():
        db = _db(path)
        try:
            for d, call, band, mean in db.execute("SELECT day, call, band, mean FROM daily WHERE substr(day,1,7)=?", (month,)):
                rows.setdefault((band, call), {})[int(d[8:10])] = mean
        finally:
            db.close()
    for (band, call), days in sorted(rows.items(), key=lambda x: (band_rank(x[0][0]), x[0][1])):
        means = [v for v in days.values() if v is not None]
        w.writerow([call, band] + [num(days[i]) if i in days else "" for i in range(1, n + 1)]
                   + [num(sum(means) / len(means) if means else None)])
    return f.getvalue()


def pi4_ppm(path=None, now=None, days=PI4_PPM_DAYS):
    """Abweichung des Sticks laut PI4-Baken (1.8.254): Median der Trägerablagen in ppm (Ablage ÷ Frequenz) der letzten
    days Tage, nur gehörte Messungen mit dem Stick. Die Baken hängen meist an GPS – die Ablage ist dann der Restfehler
    des Sticks (nach seiner PPM-Korrektur). → {ppm, n, beacons, days} oder None (weniger als PI4_PPM_MIN Messungen)."""
    if not Path(path or DB).exists():
        return None
    db = _db(path)
    try:
        rows = db.execute("SELECT call, f, off_hz FROM obs WHERE t>=? AND dev='rtlsdr' AND mgm='PI4' AND heard=1 AND off_hz IS NOT NULL "
                          "AND f>0", (int((now or time.time()) - days * 86400),)).fetchall()
    finally:
        db.close()
    if len(rows) < PI4_PPM_MIN:
        return None
    v = sorted(oh / f * 1e6 for _, f, oh in rows)
    mid = len(v) // 2
    med = v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2
    return {"ppm": round(med, 2), "n": len(v), "beacons": len({c for c, _, _ in rows}), "days": days}


def beacon_list(my_locator=""):
    """NCDXF-Bakenliste fürs Dashboard: Ort, Land, Locator, außer Betrieb, Entfernung und Richtung vom eigenen Locator."""
    me = _me(my_locator)
    out = []
    for call, place, de, en, loc in BEACONS:
        x = {"call": call, "place": place, "country": de, "country_en": en, "loc": loc, "off": call in OFF_AIR}
        if me:
            from satellites import locator_to_latlon
            x["km"], x["az"] = _dist_az(me, locator_to_latlon(loc))
        out.append(x)
    return out


def pool_list(entries, my_locator=""):
    """Pool-Einträge fürs Dashboard mit Band und – mit Locator – Entfernung und Richtung."""
    from satellites import locator_to_latlon
    me = _me(my_locator)
    out = []
    for e in entries:
        x = dict(e, band=band_of(e["f"]))
        if me and e.get("loc"):
            x["km"], x["az"] = _dist_az(me, locator_to_latlon(e["loc"]))
        out.append(x)
    return out


def _dist_az(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dl = lo2 - lo1
    c = math.sin(la1) * math.sin(la2) + math.cos(la1) * math.cos(la2) * math.cos(dl)
    km = 6371.0 * math.acos(max(-1.0, min(1.0, c)))
    az = math.degrees(math.atan2(math.sin(dl) * math.cos(la2), math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)))
    return round(km), round(az % 360)
