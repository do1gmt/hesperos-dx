"""SSTV-Bilder aus allen Quellen (1.8.251) – Unterpunkt Empfang → SSTV.

Scan und Satellit: Treffer mit Betriebsart SSTV und Bild reports/<Stamm>_sstv.png (Datenbank, Rufzeichen in der
Spalte sstv_call, ★ = geschützt). Live: reports/live_sstv_<UTC>.png (liveimages; ★ = behalten, Rufzeichen in
data/live_calls.json). Eine Liste, neueste zuerst, nach Quelle, Zeitraum und ★ gefiltert und seitenweise – die
Angaben aus den Dekoder-Ergebnissen (Modus, Vollständigkeit) werden nur für die gezeigte Seite gelesen.

Hörer-Log: alle Bilder mit Rufzeichen eines Zeitraums, aus beiden Quellen – für die Liste unter SSTV und das ADIF.
Nur lesen; die Datenbankverbindung kommt vom Webserver (db), damit Spalten und Zeitüberschreitung stimmen.
"""
import calendar
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import liveimages as LIM

BASE = Path(__file__).resolve().parent.parent
REPORTS = BASE / "reports"
SOURCES = ("all", "sat", "scan", "live")
PEAK_IMG_RE = re.compile(r"^[0-9A-Za-z_.-]{1,160}_sstv\.png$")
_SAT_NAMES = {}


def _iso_ts(s):
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return t.timestamp()
    except (TypeError, ValueError):
        return 0.0


def _t_from_stem(stem, fallback):
    """Bildzeit aus dem Stamm der Aufnahme (20261221_101500_…) – genauer als die Zeit des Scanfensters."""
    try:
        return float(calendar.timegm(time.strptime(stem[:15], "%Y%m%d_%H%M%S")))
    except ValueError:
        return fallback


def sat_name(seg):
    """Satellit zur Kennung des Treffers (segment_id) – „ISS“ statt „iss_sstv“."""
    if seg in _SAT_NAMES:
        return _SAT_NAMES[seg]
    name = ""
    try:
        import satellites as SAT
        sat = next((x for x in SAT.SATELLITES if x["id"] == seg), None)
        if sat:
            obj = SAT.OBJECTS.get(sat["norad"]) or ""
            name = sat.get("name") if not obj or obj == sat.get("name") else f"{sat.get('name')} ({obj})"
    except Exception:
        name = ""
    _SAT_NAMES[seg] = name or str(seg or "")
    return _SAT_NAMES[seg]


def _peak_rows(db, since_iso=None, with_call=False, until_iso=None):
    sql = """SELECT p.id, p.rf_hz, p.snr_db, p.recording_path, COALESCE(p.protected,0) AS protected, p.segment_id,
                    p.sstv_call, p.note, s.time, s.band
             FROM peak p JOIN scan s ON s.id = p.scan_id
             WHERE p.mode = 'sstv' AND p.recording_path IS NOT NULL AND p.recording_path != ''"""
    args = []
    if since_iso:
        sql += " AND s.time >= ?"
        args.append(since_iso)
    if until_iso:
        sql += " AND s.time <= ?"
        args.append(until_iso)
    if with_call:
        sql += " AND p.sstv_call IS NOT NULL"
    return db.execute(sql + " ORDER BY s.time DESC, p.id DESC LIMIT 5000", args).fetchall()


def peak_items(db, since=0.0):
    """Treffer mit SSTV-Bild als Einträge (ohne Modus/Vollständigkeit – die kommen erst für die gezeigte Seite)."""
    since_iso = datetime.fromtimestamp(since - 86400, timezone.utc).isoformat(timespec="seconds") if since else None
    out = []
    for r in _peak_rows(db, since_iso):
        stem = Path(r["recording_path"]).stem
        png = REPORTS / f"{stem}_sstv.png"
        try:
            mt = png.stat().st_mtime
        except OSError:
            continue
        t = _t_from_stem(stem, _iso_ts(r["time"]))
        if since and t < since:
            continue
        sat = r["band"] == "Satelliten"
        out.append({"key": f"p{r['id']}", "src": "sat" if sat else "scan", "t": t, "freq_hz": r["rf_hz"], "band": r["band"],
                    "sat": sat_name(r["segment_id"]) if sat else "", "snr": r["snr_db"], "call": r["sstv_call"] or "",
                    "keep": bool(r["protected"]), "peak_id": r["id"], "file": png.name, "mtime": int(mt),
                    "_rec": r["recording_path"], "_note": r["note"]})
    return out


def live_items(since=0.0):
    calls = LIM.calls()
    out = []
    for x in LIM.listing(limit=5000):
        if x["kind"] != "sstv" or (since and x["t"] < since):
            continue
        out.append({"key": f"l{x['name']}", "src": "live", "t": float(x["t"]), "freq_hz": x.get("freq_hz"), "band": "",
                    "sat": "", "snr": None, "call": calls.get(x["name"], ""), "fsk_call": x.get("fsk_call") or "",
                    "keep": bool(x["keep"]), "file": x["name"], "mtime": int(x["mtime"]), "mode": x.get("image_mode") or "",
                    "complete": x.get("complete"), "overload": x.get("overload")})
    return out


def _fill(e):
    """Modus und Vollständigkeit eines Treffers aus Notiz und Dekoder-Ergebnis (nur für die gezeigte Seite)."""
    rec, note = e.pop("_rec", None), e.pop("_note", None)
    if e["src"] != "live":
        try:
            import publish as PUB
            info = PUB._image_info(rec or "", note)
            e["mode"] = "" if info.get("mode") == "unbekannt" else info.get("mode") or ""
            e["complete"] = info.get("complete")
        except Exception:
            e.setdefault("mode", "")
            e.setdefault("complete", None)
    e["img"] = f"/files/{e['file']}?v={e['mtime']}"
    e["thumb"] = f"/api/sstv/thumb?f={e['file']}&v={e['mtime']}"
    return e


def items(db, source="all", days=0, keep=False, offset=0, limit=24, now=None):
    """Seite der SSTV-Bilder. days 0 = alle; keep = nur ★. counts: je Quelle (im Zeitraum, vor Quelle/★-Filter)."""
    now = now or time.time()
    since = now - days * 86400 if days else 0.0
    every = peak_items(db, since) + live_items(since)
    counts = {"all": len(every), "sat": 0, "scan": 0, "live": 0, "keep": sum(1 for e in every if e["keep"])}
    for e in every:
        counts[e["src"]] += 1
    sel = [e for e in every if (source in ("", "all") or e["src"] == source) and (not keep or e["keep"])]
    sel.sort(key=lambda e: e["t"], reverse=True)
    offset, limit = max(0, int(offset)), max(1, min(int(limit), 96))
    page = [_fill(dict(e)) for e in sel[offset:offset + limit]]
    for e in page:
        e.pop("_rec", None)
        e.pop("_note", None)
    return {"items": page, "total": len(sel), "counts": counts, "offset": offset, "limit": limit}


def find(db, key):
    """Einen Eintrag nach Schlüssel (p<Treffer> oder l<Dateiname>) – mit allen Angaben."""
    key = str(key or "")
    if key.startswith("l"):
        name = key[1:]
        LIM.checked(name)
        e = next((x for x in live_items() if x["file"] == name), None)
    elif key[1:].isdigit() and key.startswith("p"):
        r = db.execute("SELECT s.time FROM peak p JOIN scan s ON s.id = p.scan_id WHERE p.id = ?", (int(key[1:]),)).fetchone()
        e = next((x for x in peak_items(db, _iso_ts(r["time"]) - 7200) if x["key"] == key), None) if r else None
    else:
        e = None
    if not e:
        raise ValueError("Bild nicht gefunden")
    return _fill(e)


def thumb(fname):
    """Vorschaubild für ein SSTV-Bild aus Scan, Satellit oder Live – wie die Live-Bilder: im RAM, eins nach dem anderen."""
    fname = Path(str(fname or "")).name
    m = LIM.NAME_RE.match(fname)
    if not ((m and m.group(1) == "sstv") or PEAK_IMG_RE.match(fname)) or not (REPORTS / fname).is_file():
        raise ValueError("Bild nicht gefunden")
    return LIM.thumb_file(REPORTS / fname)


# ------------------------------------------------------------------ Hörer-Log
def log_rows(db, start, end, freqs=None, sat=False):
    """Bilder mit Rufzeichen im Zeitraum, beide Quellen, nach Zeit. freqs (Hz): nur ±5 kHz um diese; sat: nur Satelliten."""
    a = datetime.fromtimestamp(float(start) - 86400, timezone.utc).isoformat(timespec="seconds")
    b = datetime.fromtimestamp(float(end) + 86400, timezone.utc).isoformat(timespec="seconds")
    out = []
    for r in _peak_rows(db, a, with_call=True, until_iso=b):
        t = _t_from_stem(Path(r["recording_path"]).stem, _iso_ts(r["time"]))
        if not float(start) <= t <= float(end):
            continue
        if sat and r["band"] != "Satelliten":
            continue
        if freqs and not any(abs(float(r["rf_hz"] or 0) - f) <= 5000 for f in freqs):
            continue
        out.append({"call": r["sstv_call"], "t": t, "freq_hz": r["rf_hz"], "snr": r["snr_db"],
                    "comment": (r["note"] or "").strip(), "src": "sat" if r["band"] == "Satelliten" else "scan"})
    if not sat:
        calls = LIM.calls()
        for x in LIM.listing(limit=5000):
            c = calls.get(x["name"])
            if x["kind"] != "sstv" or not c or not float(start) <= x["t"] <= float(end):
                continue
            if freqs and not any(abs(float(x.get("freq_hz") or 0) - f) <= 5000 for f in freqs):
                continue
            out.append({"call": c, "t": float(x["t"]), "freq_hz": x.get("freq_hz"), "snr": None,
                        "comment": f"SSTV {x.get('image_mode') or ''} (Live)".replace("  ", " ").strip(), "src": "live"})
    out.sort(key=lambda e: e["t"])
    return out


def log_summary(db, start, end):
    """Hörer-Log je Rufzeichen: Zahl der Bilder, zuletzt, Quellen – neueste zuerst."""
    rows = log_rows(db, start, end)
    by = {}
    for r in rows:
        e = by.setdefault(r["call"], {"call": r["call"], "n": 0, "last": 0.0, "src": []})
        e["n"] += 1
        e["last"] = max(e["last"], r["t"])
        if r["src"] not in e["src"]:
            e["src"].append(r["src"])
    return {"total": len(rows), "calls": sorted(by.values(), key=lambda e: e["last"], reverse=True)}
