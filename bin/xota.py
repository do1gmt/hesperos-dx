#!/usr/bin/env python3
"""POTA- und SOTA-Aktivierungen, die gerade laufen (1.8.102).

Alle 10 Minuten (nur eingeschaltet, Einstellungen → Dienste & Teilen → Parks & Gipfel) holt der Webserver die aktuellen
Spots der Aktivierer:
  POTA  https://api.pota.app/spot/activator          (öffentlich, ohne Schlüssel)
  SOTA  https://api-db2.sota.org.uk/api/spots/-1/all (Spots der letzten Stunde; früher api2.sota.org.uk – beide versucht)
Beide sind freiwillig betriebene Dienste – Hesperos fragt selten (alle 10 min) und nur, wenn eingeschaltet.

Hört Hesperos ein Rufzeichen, das gerade aktiviert (Spot jünger als 60 min; /P, /M, Präfixe egal), steht das an
Stationen, Treffern und auf der Übersicht („POTA DE-0123 …“), und die Beobachtungsliste kann melden
(Ereignis „xota_heard“).

Der Zwischenstand liegt im Arbeitsspeicher-Dateisystem (/dev/shm) – er ändert sich alle 10 Minuten und braucht
keinen Neustart zu überleben; so schreibt das nichts auf die Speicherkarte. Ohne /dev/shm: data/.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(os.environ.get("HSP_BASE", Path(__file__).resolve().parent.parent))
SETTINGS = BASE / "config" / "web_settings.json"
UA = "HesperosDX (POTA/SOTA spots; https://github.com/do1gmt/hesperos-dx)"
POTA_URLS = os.environ.get("HSP_POTA_URL", "https://api.pota.app/spot/activator").split()
SOTA_URLS = os.environ.get("HSP_SOTA_URL", "https://api-db2.sota.org.uk/api/spots/-1/all "
                           "https://api2.sota.org.uk/api/spots/-1/all").split()
REFRESH_S = 600
KEEP_S = 3600
_shm = Path(os.environ.get("HSP_SHM", "/dev/shm"))
CACHE = (_shm / f"hesperosdx-xota-{os.getuid()}.json") if _shm.is_dir() and os.access(_shm, os.W_OK) \
    else BASE / "data" / "xota_spots.json"
_LOCK = threading.Lock()
_MEM = {"mtime": None, "data": {}, "idx": {}}


def config(settings=None):
    if settings is None:
        try:
            settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except Exception:
            settings = {}
    c = settings.get("xota") if isinstance(settings.get("xota"), dict) else {}
    return {"enabled": bool(c.get("enabled")), "pota": c.get("pota", True) is not False, "sota": c.get("sota", True) is not False}


def validate(data, old=None):
    c = config({"xota": old or {}})
    for k in ("enabled", "pota", "sota"):
        if k in data:
            c[k] = bool(data[k])
    return c


def base_call(call):
    """Grundrufzeichen: DL1ABC/P → DL1ABC, EA8/DL1ABC → DL1ABC, OE/DL1ABC/P → DL1ABC (der längste Teil mit Ziffer)."""
    parts = [p for p in re.sub(r"[^A-Z0-9/]", "", str(call or "").upper()).split("/") if p]
    cand = [p for p in parts if re.search(r"\d", p) and re.search(r"[A-Z]", p) and len(p) >= 3]
    return max(cand, key=len) if cand else (parts[0] if parts else "")


def band_of(khz):
    try:
        f = float(khz) / 1000.0
    except (TypeError, ValueError):
        return ""
    for lo, hi, b in ((1.8, 2.0, "160m"), (3.5, 4.0, "80m"), (5.3, 5.45, "60m"), (7.0, 7.3, "40m"), (10.1, 10.15, "30m"),
                      (14.0, 14.35, "20m"), (18.068, 18.168, "17m"), (21.0, 21.45, "15m"), (24.89, 24.99, "12m"),
                      (28.0, 29.7, "10m"), (50.0, 54.0, "6m"), (144.0, 148.0, "2m"), (430.0, 440.0, "70cm")):
        if lo <= f <= hi:
            return b
    return ""


def _ts(s):
    s = str(s or "").strip()
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)                # beide Dienste geben UTC
    return d.timestamp()


def _get(urls, timeout=20):
    err = None
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read(5_000_000).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            err = f"antwortet mit {e.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = f"nicht erreichbar ({getattr(e, 'reason', type(e).__name__)})"
        except ValueError:
            err = "keine gültige Antwort"
    raise RuntimeError(err or "nicht erreichbar")


def parse_pota(data, now=None):
    now = now or time.time()
    out = []
    for x in data if isinstance(data, list) else []:
        if not isinstance(x, dict) or x.get("invalid"):
            continue
        call, ref = str(x.get("activator") or "").upper(), str(x.get("reference") or "")
        t = _ts(x.get("spotTime"))
        if not call or not ref or t is None or now - t > KEEP_S:
            continue
        try:
            lat, lon = float(x["latitude"]), float(x["longitude"])
        except (KeyError, TypeError, ValueError):
            lat = lon = None
        khz = str(x.get("frequency") or "")
        out.append({"prog": "POTA", "call": call, "base": base_call(call), "ref": ref[:20],
                    "name": str(x.get("name") or x.get("parkName") or "")[:60], "khz": khz[:12], "band": band_of(khz),
                    "mode": str(x.get("mode") or "")[:10], "t": t, "lat": lat, "lon": lon,
                    "where": str(x.get("locationDesc") or "")[:20]})
    return out


def parse_sota(data, now=None):
    now = now or time.time()
    out = []
    for x in data if isinstance(data, list) else []:
        if not isinstance(x, dict):
            continue
        call = str(x.get("activatorCallsign") or x.get("callsign") or "").upper()
        assoc, code = str(x.get("associationCode") or ""), str(x.get("summitCode") or "")
        t = _ts(x.get("timeStamp") or x.get("timestamp"))
        if not call or not code or t is None or now - t > KEEP_S:
            continue
        try:
            khz = f"{float(x.get('frequency')) * 1000:.1f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError):
            khz = ""
        out.append({"prog": "SOTA", "call": call, "base": base_call(call), "ref": f"{assoc}/{code}"[:24] if assoc else code[:24],
                    "name": str(x.get("summitDetails") or "")[:60], "khz": khz, "band": band_of(khz),
                    "mode": str(x.get("mode") or "")[:10].upper(), "t": t, "lat": None, "lon": None, "where": assoc[:10]})
    return out


def _write(d):
    tmp = CACHE.with_suffix(".tmp")
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, CACHE)


def cached():
    try:
        m = CACHE.stat().st_mtime
    except OSError:
        return {}
    if _MEM["mtime"] != m:
        try:
            _MEM["data"] = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            _MEM["data"] = {}
        idx = {}
        for x in _MEM["data"].get("spots") or []:
            idx.setdefault(x["base"], []).append(x)
        _MEM.update(mtime=m, idx=idx)
    return _MEM["data"] or {}


def refresh(settings=None, log=None, force=False):
    """Spots holen, wenn eingeschaltet und älter als 10 min. Ein Dienst darf ausfallen, der andere zählt trotzdem."""
    c = config(settings)
    if not c["enabled"]:
        if CACHE.exists():                               # ausgeschaltet: alte Spots weg, nichts wird mehr markiert
            CACHE.unlink(missing_ok=True)
            _MEM.update(mtime=None, data={}, idx={})
        return None
    with _LOCK:
        d = cached()
        if not force and time.time() - float(d.get("tried_ts") or 0) < REFRESH_S:
            return d
        spots, errors, counts = [], {}, {}
        for prog, on, urls, parse in (("POTA", c["pota"], POTA_URLS, parse_pota), ("SOTA", c["sota"], SOTA_URLS, parse_sota)):
            if not on:
                continue
            try:
                got = parse(_get(urls))
                spots += got
                counts[prog] = len(got)
            except Exception as e:
                errors[prog] = str(e)[:160]
                spots += [x for x in d.get("spots") or [] if x.get("prog") == prog and time.time() - x["t"] < KEEP_S]
        new = {"tried_ts": time.time(), "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) if counts else d.get("fetched"),
               "spots": spots, "counts": counts, "errors": errors}
        _write(new)
        if log:
            log("WARN" if errors else "INFO", "xota", "xota_spots", pota=counts.get("POTA"), sota=counts.get("SOTA"),
                error="; ".join(f"{k} {v}" for k, v in errors.items()) or None)
        return new


def active(call, band=None, now=None, settings=None):
    """Laufende Aktivierung dieses Rufzeichens (jüngster Spot, gleiches Band bevorzugt) oder None."""
    if not call or (settings is not None and not config(settings)["enabled"]):
        return None
    cached()
    now = now or time.time()
    cand = [x for x in _MEM["idx"].get(base_call(call)) or [] if now - x["t"] < KEEP_S]
    if not cand:
        return None
    same = [x for x in cand if band and x.get("band") == band]
    return max(same or cand, key=lambda x: x["t"])


def brief(x):
    return {k: x.get(k) for k in ("prog", "ref", "name", "khz", "band", "mode", "t", "call")} if x else None


def text(x):
    """Für Meldungen: „POTA DE-0123 Naturpark … (14.244 SSB)“."""
    f = ""
    try:
        f = f"{float(x['khz']) / 1000:.3f}".rstrip("0").rstrip(".") if x.get("khz") else ""
    except ValueError:
        pass
    extra = " ".join(v for v in (f, x.get("mode") or "") if v)
    return f"{x['prog']} {x['ref']}" + (f" {x['name']}" if x.get("name") else "") + (f" ({extra})" if extra else "")


def status(settings=None):
    c = config(settings)
    d = cached() if c["enabled"] else {}
    return dict(c, fetched=d.get("fetched"), counts=d.get("counts") or {}, errors=d.get("errors") or {},
                active=len(d.get("spots") or []))


def map_spots():
    """Für die Karte: laufende Aktivierungen mit Position (nur POTA liefert eine)."""
    return [brief(x) | {"lat": x["lat"], "lon": x["lon"]} for x in cached().get("spots") or [] if x.get("lat") is not None]
