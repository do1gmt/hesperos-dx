#!/usr/bin/env python3
"""Tropo: Überreichweiten auf UKW, geschätzt aus Wetterdaten (1.8.291).

afu.tools hat dazu nichts. Open-Meteo (ohne Schlüssel, privat kostenlos, CC BY 4.0) liefert aus dem ICON-Modell des DWD
Temperatur, Feuchte und Höhe mehrerer Druckflächen. Daraus der Brechwert N je Höhe (ITU-R P.453) und sein stärkstes
Gefälle in den unteren 2 km. Normal sind um −40 N/km; ab −79 werden Funkwellen deutlich stärker zum Boden gebogen, ab −157
laufen sie in einer Schicht (Duct) mit. Die Druckflächen liegen rund 200 m auseinander: Dünne Schichten verschwimmen, das
ist also eine Schätzung und keine Messung.

An Open-Meteo geht nur die Mitte des Großfelds (4 Stellen des Locators), nie der genaue Standort. Ab Werk aus.
Speicher: data/tropo.json, alle 3 Stunden neu (so oft rechnet der DWD).
"""
import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(os.environ.get("HSP_BASE", Path(__file__).resolve().parent.parent))
SETTINGS = BASE / "config" / "web_settings.json"
CACHE = BASE / "data" / "tropo.json"
API = os.environ.get("HSP_OPENMETEO_URL", "https://api.open-meteo.com/v1/dwd-icon")
UA = "HesperosDX (https://github.com/do1gmt/hesperos-dx)"
LEVELS = (1000, 975, 950, 925, 900, 850, 800)
HOURS = 49                                       # jetzt und die nächsten 48 Stunden
REFRESH_S = 3 * 3600
RETRY_S = 3600
TOP_M = 2000                                     # so weit über Grund zählt eine Schicht
MIN_DZ = 60                                      # dünnere Abstände rauschen nur
GRADES = ((-157, 3), (-110, 2), (-79, 1))        # N/km → Stufe: 3 stark, 2 erhöht, 1 leicht erhöht, 0 normal
_LOCK = threading.Lock()
_MEM = {"mtime": None, "data": None}


def _settings():
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def square(settings):
    """Großfeld (4 Stellen) aus dem eigenen Locator, sonst leer."""
    loc = str((settings or {}).get("my_locator") or "").strip().upper()[:4]
    ok = len(loc) == 4 and "A" <= loc[0] <= "R" and "A" <= loc[1] <= "R" and loc[2:].isascii() and loc[2:].isdigit()
    return loc if ok else ""


def config(settings=None):
    s = _settings() if settings is None else settings
    c = s.get("tropo") if isinstance(s.get("tropo"), dict) else {}
    return {"enabled": bool(c.get("enabled")), "square": square(s)}


def center(sq):
    return -90 + 10 * (ord(sq[1]) - 65) + int(sq[3]) + 0.5, -180 + 20 * (ord(sq[0]) - 65) + 2 * int(sq[2]) + 1.0


# ---------------------------------------------------------------- Rechnung
def refractivity(p, t_c, rh):
    """Brechwert N aus Druck (hPa), Temperatur (°C) und relativer Feuchte (%) – ITU-R P.453."""
    t = t_c + 273.15
    e = max(0.0, min(100.0, rh)) / 100 * 6.1121 * math.exp(17.502 * t_c / (240.97 + t_c))
    return 77.6 / t * (p + 4810 * e / t)


def grade(g):
    return next((n for lim, n in GRADES if g <= lim), 0)


def steepest(profile, ground):
    """[(Höhe m, N)] → stärkstes Gefälle bis 2 km über Grund: {g, von, bis} (Meter über Grund); None ohne brauchbare Werte."""
    best = None
    p = sorted(profile)
    if not p:
        return None
    low = p[0]
    for z, n in p[1:]:
        if z - low[0] < MIN_DZ:
            continue
        if low[0] - ground > TOP_M:
            break
        g = (n - low[1]) / (z - low[0]) * 1000
        if best is None or g < best["g"]:
            best = {"g": round(g), "von": max(0, round(low[0] - ground)), "bis": round(z - ground)}
        low = (z, n)
    return best


def evaluate(d):
    """Antwort von Open-Meteo → Liste je Stunde {t, g, von, bis, s}. Fehlende Werte und Flächen unter dem Boden fallen weg."""
    h = d.get("hourly") if isinstance(d.get("hourly"), dict) else {}
    times = h.get("time") or []
    ground = float(d.get("elevation") or 0)

    def v(name, i):
        a = h.get(name)
        x = a[i] if isinstance(a, list) and i < len(a) else None
        return float(x) if isinstance(x, (int, float)) and math.isfinite(x) else None

    out = []
    for i, t in enumerate(times):
        prof = []
        p0, t0, r0 = v("surface_pressure", i), v("temperature_2m", i), v("relative_humidity_2m", i)
        if None not in (p0, t0, r0):
            prof.append((ground + 2, refractivity(p0, t0, r0)))
        for lv in LEVELS:
            z, tc, rh = v(f"geopotential_height_{lv}hPa", i), v(f"temperature_{lv}hPa", i), v(f"relative_humidity_{lv}hPa", i)
            if None not in (z, tc, rh) and z > ground + 2:
                prof.append((z, refractivity(lv, tc, rh)))
        b = steepest(prof, ground) if len(prof) >= 3 else None
        if b and isinstance(t, (int, float)):
            out.append(dict(b, t=int(t), s=grade(b["g"])))
    return out


# ---------------------------------------------------------------- Abruf und Speicher
def _get(sq, timeout=20):
    lat, lon = center(sq)
    names = ["temperature_2m", "relative_humidity_2m", "surface_pressure"]
    names += [f"{k}_{lv}hPa" for lv in LEVELS for k in ("temperature", "relative_humidity", "geopotential_height")]
    q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "hourly": ",".join(names), "forecast_hours": HOURS,
                                "timeformat": "unixtime", "timezone": "GMT"}, safe=",")
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read(2_000_000).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RuntimeError("Open-Meteo: zu viele Abfragen – später wieder (429)") from None
        try:
            why = str(json.loads(e.read(4000).decode("utf-8", "replace")).get("reason") or "")[:120]
        except Exception:
            why = ""
        raise RuntimeError(f"Open-Meteo antwortet mit {e.code}" + (f": {why}" if why else "")) from None
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Open-Meteo nicht erreichbar ({getattr(e, 'reason', e)})") from None
    except ValueError:
        raise RuntimeError("Open-Meteo: Antwort nicht lesbar") from None
    if not isinstance(d, dict):
        raise RuntimeError("Open-Meteo: Antwort nicht lesbar")
    return d


def cached():
    try:
        m = CACHE.stat().st_mtime
    except OSError:
        return {}
    if _MEM["mtime"] != m:
        try:
            d = json.loads(CACHE.read_text(encoding="utf-8"))
            _MEM["data"] = d if isinstance(d, dict) else {}
        except Exception:
            _MEM["data"] = {}
        _MEM["mtime"] = m
    return _MEM["data"] or {}


def refresh(settings=None, log=None, force=False):
    """Vorhersage holen, wenn eingeschaltet und älter als 3 h (oder anderes Großfeld). Nach einem Fehler bleibt die alte stehen."""
    c = config(settings)
    if not c["enabled"] or not c["square"]:
        return None
    with _LOCK:
        d = cached()
        same = d.get("square") == c["square"]
        age = time.time() - float(d.get("tried_ts") or 0)
        if same and not force and 0 <= age < (RETRY_S if d.get("error") else REFRESH_S):
            return d
        new = dict(d) if same else {"square": c["square"], "hours": []}
        new["tried_ts"] = time.time()
        try:
            hours = evaluate(_get(c["square"]))
            if not hours:
                raise RuntimeError("Open-Meteo: keine brauchbaren Höhenwerte")
            new.update(hours=hours, fetched_ts=int(time.time()), error=None)
            if log:
                m = max(hours, key=lambda x: (x["s"], -x["g"]))
                log("INFO", "tropo", "tropo_fetched", grade=hours[0]["s"], gradient=hours[0]["g"], best=m["s"])
        except Exception as e:
            new["error"] = str(e)[:200]
            if log:
                log("WARN", "tropo", "tropo_failed", error=new["error"])
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(new, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, CACHE)
        return new


def periods(hours):
    """Zusammenhängende Zeiten ab Stufe 1: [{from, to, s, g, von, bis}] – to ist das Ende der letzten Stunde."""
    out = []
    for x in hours:
        if not x["s"]:
            continue
        if out and x["t"] - out[-1]["to"] <= 0:
            p = out[-1]
            p["to"] = x["t"] + 3600
            if x["g"] < p["g"]:
                p.update(s=x["s"], g=x["g"], von=x["von"], bis=x["bis"])
        else:
            out.append({"from": x["t"], "to": x["t"] + 3600, "s": x["s"], "g": x["g"], "von": x["von"], "bis": x["bis"]})
    return out


def view(settings=None, now=None):
    """Fürs Dashboard: aktuelle Stunde, Verlauf ab jetzt und die Zeiten mit erhöhter Reichweite."""
    c = config(settings)
    out = {"on": c["enabled"], "square": c["square"]}
    if not c["enabled"]:
        return out
    d = cached()
    if d.get("square") != c["square"]:
        return out
    now = time.time() if now is None else now
    hours = [x for x in d.get("hours") or [] if x["t"] + 3600 > now]
    out.update(error=d.get("error"), fetched_ts=d.get("fetched_ts"), hours=hours, periods=periods(hours),
               now=hours[0] if hours and hours[0]["t"] <= now else None)
    return out


def forget():
    with _LOCK:
        CACHE.unlink(missing_ok=True)
        _MEM.update(mtime=None, data=None)
