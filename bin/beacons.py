#!/usr/bin/env python3
"""Baken-Monitor (1.8.242): die 18 Baken des internationalen Bakennetzes von NCDXF und IARU.

Jede Bake sendet auf 14,100 / 18,110 / 21,150 / 24,930 / 28,200 MHz reihum je 10 s (Rufzeichen mit 100 W, dann Striche
mit 100 W, 10 W, 1 W und 0,1 W); auf jedem Band kommt jede Bake alle 3 min dran, der Plan hängt an der vollen Stunde
(UTC). Hesperos weiß damit auf die Sekunde, welche Bake gerade sendet – das Rufzeichen muss nicht dekodiert werden.

Eine Runde (alle 1/2/3/4 h, zur vollen Stunde) hört je gewähltem Band 3 min, also alle 18 Baken, über das Funkgerät in
USB: Ablage TONE_HZ unter der Bakenfrequenz, der Ton liegt dann bei TONE_HZ. Weil das Funkgerät nicht genau auf der
Frequenz liegt (Toms Hinweis: leichter Versatz), sucht die Messung den stärksten Ton in einem Fenster ±WIN_HZ darum.
Gemessen wird die Stärke über dem Rauschen daneben (dB in 24 Hz Bandbreite); „gehört“ nur, wenn der Ton getastet ist
(ein Dauerträger im Fenster ist keine Bake) und mindestens HEARD_DB über dem Rauschen liegt. Aus der Stärke beim
100-W-Teil folgt, bis zu welcher Stufe die Bake hörbar wäre (−10 dB je Stufe).

Gespeichert wird jede Messung (data/beacons.db, 90 Tage) und je Tag das Mittel der gehörten Messungen je Bake und Band
(bleibt). Die Monatsmatrix ist das Mittel der Tagesmittel."""
import csv
import io
import math
import sqlite3
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DB = BASE / "data" / "beacons.db"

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
OFF_AIR = ("4U1UN", "VE8AT", "VR2B", "5Z4B", "YV5B")          # laut NCDXF außer Betrieb (Stand Dezember 2026)
BANDS = (("20m", 14_100_000), ("17m", 18_110_000), ("15m", 21_150_000), ("12m", 24_930_000), ("10m", 28_200_000))
BAND_NAMES = tuple(b for b, _ in BANDS)
INTERVALS = (1, 2, 3, 4)
CYCLE_S, SLOT_S = 180, 10
TONE_HZ = 700                 # Funkgerät TONE_HZ unter der Bakenfrequenz (USB) → Ton bei TONE_HZ
WIN_HZ = 300                  # Suchfenster ± um den Ton (Frequenzfehler des Funkgeräts)
HEARD_DB = 6.0                # ab hier „gehört“ (dB über dem Rauschen in 24 Hz)
KEYED_DB = 6.0                # getastet: laute und leise Zeitabschnitte im Ton liegen so weit auseinander
GUARD_S = (0.8, 0.4)          # vom Zeitfenster vorn und hinten nicht auswerten (Abstimmen, Zeitversatz)
RAW_DAYS = 90
FS = 8000                     # Auswertung bei 8 kHz (48 kHz gemittelt)


def cfg(settings):
    b = (settings or {}).get("beacons") if isinstance((settings or {}).get("beacons"), dict) else {}
    try:
        iv = int(b.get("interval_h") or 2)
    except (TypeError, ValueError):
        iv = 2
    bands = [x for x in BAND_NAMES if x in (b.get("bands") or BAND_NAMES)]
    return {"enabled": bool(b.get("enabled")), "interval_h": iv if iv in INTERVALS else 2, "bands": bands or list(BAND_NAMES)}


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
    if "bands" in data:
        if not isinstance(data["bands"], list) or not data["bands"]:
            raise ValueError("Mindestens ein Band wählen")
        bad = [x for x in data["bands"] if x not in BAND_NAMES]
        if bad:
            raise ValueError("Unbekanntes Band")
        out["bands"] = [x for x in BAND_NAMES if x in data["bands"]]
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


def round_seconds(bands):
    return len(bands) * CYCLE_S


# ---------------------------------------------------------------- Messung
def measure(x, rate):
    """Ein Zeitfenster Ton (float, ±1) → {snr, tone, heard, stages} oder None (zu kurz)."""
    import numpy as np
    x = np.asarray(x, dtype=np.float64)
    d = max(1, int(rate // FS))
    n = len(x) // d * d
    y = x[:n].reshape(-1, d).mean(axis=1)
    fs = rate / d
    N, hop = 1024, 512
    if len(y) < N * 6:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(y, N)[::hop] * np.hanning(N)
    P = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    f = np.fft.rfftfreq(N, 1 / fs)
    sel = (f >= TONE_HZ - WIN_HZ) & (f <= TONE_HZ + WIN_HZ)
    Pw, fw = P[:, sel], f[sel]
    k = int(np.argmax(np.percentile(Pw, 90, axis=0)))
    sig = Pw[:, max(0, k - 1):k + 2].sum(axis=1)                  # Ton kann zwischen zwei Bins liegen
    rest = np.ones(Pw.shape[1], bool)
    rest[max(0, k - 4):k + 5] = False
    noise = float(np.median(Pw[:, rest])) / math.log(2) * 3        # Mittel des Rauschens in drei Bins
    if noise <= 0:
        return None
    s90, s10 = float(np.percentile(sig, 90)), float(np.percentile(sig, 10))
    snr = 10 * math.log10(max(s90 - noise, noise * 1e-3) / noise)
    keyed = 10 * math.log10(s90 / max(s10, noise * 1e-6)) >= KEYED_DB
    heard = bool(snr >= HEARD_DB and keyed)
    return {"snr": round(snr, 1), "tone": round(float(fw[k]), 1), "heard": heard,
            "stages": sum(1 for i in range(4) if snr - 10 * i >= 3) if heard else 0}


# ---------------------------------------------------------------- Runde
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


def run_round(bands, tune, blocks, t0, rate=48000, state=None, stop=lambda: False):
    """Eine Runde: bands = Namen in Reihenfolge, tune(hz) stellt das Funkgerät (läuft in einem eigenen Faden, damit
    der Ton weiterfließt), blocks liefert (Zeit, Werte), t0 = Beginn (auf 180 s ausgerichtet). → Liste der Messungen."""
    import numpy as np
    state = state if state is not None else {}
    plan = []                                                    # (Fenster-Beginn, -Ende, Band, Bake, Slot-Beginn)
    for j, name in enumerate(bands):
        bi = BAND_NAMES.index(name)
        for s in range(CYCLE_S // SLOT_S):
            ts = t0 + j * CYCLE_S + s * SLOT_S
            g0 = GUARD_S[0] + (0.4 if s == 0 else 0)
            plan.append((ts + g0, ts + SLOT_S - GUARD_S[1], name, beacon_at(bi, ts), ts))
    tunes = [(t0 + j * CYCLE_S - 0.5, dict(BANDS)[name] - TONE_HZ, name) for j, name in enumerate(bands)]
    out, chunks, nbuf, tb, threads = [], [], 0, None, []
    for t, x in blocks:
        if stop() or state.get("stop"):
            raise RuntimeError("abgebrochen")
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
            m = measure(chunks[0][max(0, i0):max(0, i1)], rate) if i1 > 0 else None
            if m:
                out.append(dict(m, t=int(ts), band=name, call=call))
            state.update(call=call, done=len(out), total=len(out) + len(plan))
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
    return out


# ---------------------------------------------------------------- Datenbank
_db_lock = threading.Lock()


def _db(path=None):
    p = Path(path or DB)
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=15)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS obs (t INTEGER, band TEXT, call TEXT, snr REAL, tone REAL, heard INTEGER, stages INTEGER)")
    db.execute("CREATE INDEX IF NOT EXISTS obs_cbt ON obs (call, band, t)")
    db.execute("CREATE INDEX IF NOT EXISTS obs_t ON obs (t)")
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
            db.executemany("INSERT INTO obs VALUES (?,?,?,?,?,?,?)",
                           [(r["t"], r["band"], r["call"], r["snr"], r["tone"], 1 if r["heard"] else 0, r["stages"]) for r in rows])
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


def months(path=None):
    """Monate mit Daten, neueste zuerst (JJJJ-MM)."""
    if not Path(path or DB).exists():
        return []
    db = _db(path)
    try:
        return [r[0] for r in db.execute("SELECT DISTINCT substr(day,1,7) m FROM daily ORDER BY m DESC")]
    finally:
        db.close()


def matrix(month, path=None):
    """{Bake: {Band: {mean, best, heard, n, days}}} – mean = Mittel der Tagesmittel (nur gehörte Messungen)."""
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
    finally:
        db.close()
    return out


def detail(call, month, path=None):
    """Alles zu einer Bake im Monat: je Band Tagesmittel, Stundenprofil (UTC), zuletzt gehört, letzte Messungen."""
    out = {"call": call, "month": month, "bands": {}}
    if call not in CALLS or not Path(path or DB).exists():
        return out
    a = _day_start(month + "-01")
    y, m = int(month[:4]), int(month[5:7])
    b = _day_start(f"{y + (m == 12):04d}-{m % 12 + 1:02d}-01")
    db = _db(path)
    try:
        for band in BAND_NAMES:
            days = [{"day": d, "mean": round(mn, 1) if mn is not None else None, "heard": h, "n": n}
                    for d, mn, h, n in db.execute("SELECT day, mean, heard, n FROM daily WHERE call=? AND band=? AND substr(day,1,7)=? "
                                                  "ORDER BY day", (call, band, month))]
            hours = {int(h): {"mean": round(mn, 1) if mn is not None else None, "heard": hd, "n": n}
                     for h, mn, hd, n in db.execute("SELECT (t % 86400) / 3600 h, AVG(CASE WHEN heard THEN snr END), SUM(heard), COUNT(*) "
                                                    "FROM obs WHERE call=? AND band=? AND t>=? AND t<? GROUP BY h", (call, band, a, b))}
            last = db.execute("SELECT t, snr FROM obs WHERE call=? AND band=? AND heard=1 ORDER BY t DESC LIMIT 1", (call, band)).fetchone()
            recent = [{"t": t, "snr": s, "heard": bool(hd), "stages": st, "tone": tn} for t, s, hd, st, tn in db.execute(
                "SELECT t, snr, heard, stages, tone FROM obs WHERE call=? AND band=? AND t>=? AND t<? ORDER BY t DESC LIMIT 12",
                (call, band, a, b))]
            if days or hours or recent:
                out["bands"][band] = {"days": days, "hours": hours, "recent": recent,
                                      "last_heard": {"t": last[0], "snr": last[1]} if last else None}
    finally:
        db.close()
    return out


def csv_text(month, call=None, path=None):
    """Messungen des Monats als CSV (Semikolon, Zeit UTC) – eine Bake oder alle."""
    a = _day_start(month + "-01")
    y, m = int(month[:4]), int(month[5:7])
    b = _day_start(f"{y + (m == 12):04d}-{m % 12 + 1:02d}-01")
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\n")
    w.writerow(["zeit_utc", "bake", "band", "mhz", "snr_db", "gehoert", "stufen", "ton_hz"])
    if Path(path or DB).exists():
        db = _db(path)
        try:
            q = "SELECT t, call, band, snr, heard, stages, tone FROM obs WHERE t>=? AND t<?" + (" AND call=?" if call else "") + " ORDER BY t, band"
            for t, c, band, snr, heard, stages, tone in db.execute(q, (a, b, call) if call else (a, b)):
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)), c, band, f"{dict(BANDS)[band] / 1e6:.3f}",
                            f"{snr:.1f}", "ja" if heard else "nein", stages, f"{tone:.0f}"])
            w.writerow([])
            w.writerow(["tag_utc", "bake", "band", "mittel_db", "bester_db", "gehoert", "messungen"])
            q = "SELECT day, call, band, mean, best, heard, n FROM daily WHERE substr(day,1,7)=?" + (" AND call=?" if call else "") + " ORDER BY day, call, band"
            for d, c, band, mean, best, heard, n in db.execute(q, (month, call) if call else (month,)):
                w.writerow([d, c, band, "" if mean is None else f"{mean:.1f}", "" if best is None else f"{best:.1f}", heard, n])
        finally:
            db.close()
    return f.getvalue()


def beacon_list(my_locator=""):
    """Bakenliste fürs Dashboard: Ort, Land, Locator, außer Betrieb, Entfernung und Richtung vom eigenen Locator."""
    try:
        from satellites import locator_to_latlon
        me = locator_to_latlon(my_locator) if my_locator else None
    except ValueError:
        me = None
    out = []
    for call, place, de, en, loc in BEACONS:
        x = {"call": call, "place": place, "country": de, "country_en": en, "loc": loc, "off": call in OFF_AIR}
        if me:
            from satellites import locator_to_latlon
            la, lo = locator_to_latlon(loc)
            x["km"], x["az"] = _dist_az(me, (la, lo))
        out.append(x)
    return out


def _dist_az(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dl = lo2 - lo1
    c = math.sin(la1) * math.sin(la2) + math.cos(la1) * math.cos(la2) * math.cos(dl)
    km = 6371.0 * math.acos(max(-1.0, min(1.0, c)))
    az = math.degrees(math.atan2(math.sin(dl) * math.cos(la2), math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)))
    return round(km), round(az % 360)
