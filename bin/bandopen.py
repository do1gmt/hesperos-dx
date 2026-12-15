#!/usr/bin/env python3
"""Bandöffnung (1.8.210): Meldung, wenn auf einem Band nach einer ruhigen Zeit wieder FT8/FT4-Stationen zu hören sind.

Regel der Beobachtungsliste
  {"type": "band_open", "value": "all" | "10m", "min_calls": 5, "quiet_h": 2, "dx_km": 0, ...}

Abgehört
  Jeder FT8/FT4-Takt des Scans (bin/ft8_watch.py) und von Live (bin/live_decode.py) – mit oder ohne Dekodierung – wird
  je Band als Zeitpunkt vermerkt, höchstens alle 5 min, im RAM-Ordner (`ft8_seen.json`, nichts auf die Karte; nach einem
  Neustart leer). Nur so lässt sich „ruhig“ von „nicht abgehört“ unterscheiden.

Gehört
  Tabelle heard (Scan und Live), Betriebsart FT8 oder FT4.

Öffnung
  Eine Folge gehörter Stationen ohne Lücke von quiet_h Stunden. Gemeldet wird einmal je Öffnung, sobald darin
  min_calls verschiedene Stationen zu hören waren (oder eine weiter als dx_km, wenn eingestellt) – aber nur, wenn das
  Band vor der ersten Station nachweislich ruhig war: in den quiet_h Stunden davor keine Station, obwohl es in beiden
  Hälften dieser Zeit mindestens einmal abgehört wurde. War es nicht abgehört (Scan pausiert, Live auf einem anderen
  Band), gibt es keine Meldung. Nach einem Neustart des Webservers mitten in einer Öffnung ebenfalls nicht.
"""
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

OBS_FILE = "ft8_seen.json"
OBS_EVERY_S = 300            # je Band höchstens ein Vermerk in 5 min
OBS_KEEP_S = 13 * 3600       # so lange zurück (größte Ruhezeit 12 h)
EDGE_S = 60                  # der Takt der ersten Station zählt nicht als „ruhig abgehört“
MODES = ("FT8", "FT4")
SKIP_BANDS = ("", "Live", "Satelliten")
MIN_CALLS = (3, 5, 10, 20)
QUIET_H = (1, 2, 3, 4, 6)
DX_KM = (0, 1000, 2000, 3000, 5000, 8000)

_obs_last = {}               # Band -> Zeit des letzten Vermerks (je Prozess)
_lock = threading.Lock()


def _dir():
    import rundir
    return rundir.ensure()


def observe(band, t=None):
    """Ein FT8/FT4-Takt auf diesem Band wurde abgehört (mit oder ohne Dekodierung)."""
    band = str(band or "")
    if band in SKIP_BANDS:
        return
    t = float(t or time.time())
    if t - _obs_last.get(band, 0.0) < OBS_EVERY_S:
        return
    _obs_last[band] = t
    try:
        import fcntl
        d = _dir()
        with open(d / (OBS_FILE + ".lock"), "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            p = d / OBS_FILE
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            out = {}
            for b, lst in (data if isinstance(data, dict) else {}).items():
                keep = [x for x in lst if isinstance(x, (int, float)) and t - x < OBS_KEEP_S]
                if keep:
                    out[b] = keep[-400:]
            out[band] = (out.get(band, []) + [round(t)])[-400:]
            tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(out), encoding="utf-8")
            os.replace(tmp, p)
    except Exception:
        pass


def observations(band):
    try:
        data = json.loads((_dir() / OBS_FILE).read_text(encoding="utf-8"))
        return [float(x) for x in data.get(band, [])]
    except Exception:
        return []


def quiet_observed(band, t0, quiet_s):
    """War das Band vor t0 nachweislich abgehört – in beiden Hälften der Ruhezeit mindestens einmal?"""
    obs = observations(band)
    first = any(t0 - quiet_s <= x < t0 - quiet_s / 2 for x in obs)
    second = any(t0 - quiet_s / 2 <= x < t0 - EDGE_S for x in obs)
    return first and second


def _ts(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d.timestamp()
    except Exception:
        return None


def _num(v, allowed, default):
    try:
        v = int(float(v))
    except (TypeError, ValueError):
        return default
    return v if v in allowed else default


def rule_params(rule):
    """Werte einer Regel – nur aus den festen Auswahllisten."""
    return {"band": str(rule.get("value") or "all"),
            "min_calls": _num(rule.get("min_calls"), MIN_CALLS, 5),
            "quiet_h": _num(rule.get("quiet_h"), QUIET_H, 2),
            "dx_km": _num(rule.get("dx_km"), DX_KM, 0)}


def _thousands(n, en):
    s = f"{int(n):,}"
    return s if en else s.replace(",", ".")


def text(band, run, quiet_h, en=False):
    n = len(run["calls"])
    modes = "/".join(m for m in MODES if m in run["modes"]) or "FT8"
    far = run.get("far")
    if en:
        s = f"{band} is opening: {n} station{'s' if n != 1 else ''} on {modes}"
        if far:
            s += f", farthest {far[1]} {_thousands(far[0], True)} km ({far[2]})"
        return s + f" – quiet for at least {quiet_h} h before"
    s = f"{band} geht auf: {n} Station{'en' if n != 1 else ''} in {modes}"
    if far:
        s += f", weiteste {far[1]} {_thousands(far[0], False)} km ({far[2]})"
    return s + f" – vorher mindestens {quiet_h} h ruhig"


class Watch:
    """Zustand im Webserver: zuletzt gelesene Zeile von heard, letzte Station je Band, laufende Öffnungen je Regel."""

    def __init__(self):
        self.last_id = None
        self.last_heard = {}     # Band -> Zeit der letzten Station (aus heard)
        self.runs = {}           # (Regel, Band) -> {t0, last, calls{call: grid}, modes, far, qualified, alerted}

    def check(self, db, rules, my_locator="", en=False, now=None):
        """Neue Zeilen von heard auswerten. Rückgabe [(rule, band, detail, info)] für jede neue Bandöffnung."""
        rules = [r for r in rules or [] if r.get("type") == "band_open" and r.get("enabled", True)]
        with _lock:
            if not rules:
                self.last_id = None              # beim Einschalten von vorn (nichts Altes melden)
                self.runs.clear()
                return []
            if self.last_id is None:
                self.last_id = db.execute("SELECT COALESCE(MAX(id), 0) FROM heard").fetchone()[0]
                return []
            rows = db.execute("SELECT id, time, call, band, mode, grid FROM heard WHERE id > ? ORDER BY id LIMIT 20000",
                              (self.last_id,)).fetchall()
            if not rows:
                return []
            self.last_id = rows[-1][0]
            out, pending = [], []
            import stations as ST
            seen_bands = set()
            for rid, tm, call, band, mode, grid in rows:
                if str(mode or "").upper() not in MODES or str(band or "") in SKIP_BANDS:
                    continue
                t = _ts(tm)
                if t is None:
                    continue
                if band not in self.last_heard and band not in seen_bands:
                    seen_bands.add(band)          # letzte Station vor diesen neuen Zeilen (einmal je Band)
                    r = db.execute("SELECT MAX(time) FROM heard WHERE band = ? AND mode IN ('FT8', 'FT4') AND id < ?",
                                   (band, rid)).fetchone()
                    if r and r[0] and _ts(r[0]) is not None:
                        self.last_heard[band] = _ts(r[0])
                prev = self.last_heard.get(band)
                for rule in rules:
                    p = rule_params(rule)
                    if p["band"] not in ("all", band):
                        continue
                    q = p["quiet_h"] * 3600.0
                    key = (rule.get("id"), band)
                    run = self.runs.get(key)
                    if run is None or t - run["last"] >= q:
                        if run is None and prev is not None and t - prev < q:
                            run = {"t0": None, "last": t, "calls": {}, "modes": set(), "far": None,
                                   "qualified": False, "alerted": True}   # mitten in einer Öffnung (Neustart): still
                        else:
                            run = {"t0": t, "last": t, "calls": {}, "modes": set(), "far": None,
                                   "qualified": quiet_observed(band, t, q), "alerted": False}
                        self.runs[key] = run
                    run["last"] = max(run["last"], t)
                    run["calls"].setdefault(call, grid)
                    run["modes"].add(str(mode).upper())
                    if grid and my_locator:
                        try:
                            d, _b = ST.distance_bearing(grid, my_locator)
                        except Exception:
                            d = None
                        if d and (run["far"] is None or d > run["far"][0]):
                            run["far"] = (d, call, grid)
                    if run["alerted"] or not run["qualified"]:
                        continue
                    far_km = run["far"][0] if run["far"] else 0
                    if len(run["calls"]) >= p["min_calls"] or (p["dx_km"] and far_km >= p["dx_km"]):
                        run["alerted"] = True
                        pending.append((rule, band, p, run))      # Text erst am Ende: mit allen neuen Stationen
                self.last_heard[band] = max(prev or t, t)
            for rule, band, p, run in pending:
                out.append((rule, band, text(band, run, p["quiet_h"], en),
                            {"calls": len(run["calls"]), "farthest_km": run["far"][0] if run["far"] else None,
                             "modes": "/".join(m for m in MODES if m in run["modes"])}))
            cut = time.time() - 24 * 3600 if now is None else now - 24 * 3600
            for k in [k for k, r in self.runs.items() if r["last"] < cut]:
                del self.runs[k]
            return out


WATCH = Watch()
