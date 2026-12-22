#!/usr/bin/env python3
"""Was kann ein angesteckter RTL-Stick? Frequenzbereich nach Tuner und Modell, Kurzwelle per
Direktabtastung (Q-Zweig) oder Aufwärtsmischer – und wie der installierte Treiber die Direktabtastung
schreibt (`rtl_sdr -D`, `-D 2`, `rtl_fm -E direct2` – je nach Version verschieden; mit der falschen
Schreibweise nahm `rtl_sdr` die „2“ als Dateinamen).

Die Tabelle ist bewusst klein; unbekannte Sticks gelten als „nur ab 24 MHz“.
   python3 bin/sdrcaps.py          zeigt Treiber-Schreibweisen und die Fähigkeiten des Haupt-Sticks
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "data" / "sdr_tools.json"
HF_SPLIT = 24_000_000            # darunter: Direktabtastung (Tuner R820T arbeitet erst ab ~24 MHz)

# Tuner -> Bereich (Hz)
TUNERS = {
    "Rafael Micro R820T": (24e6, 1766e6), "Rafael Micro R828D": (24e6, 1766e6),
    "Elonics E4000": (52e6, 2200e6), "Fitipower FC0012": (22e6, 948.6e6), "Fitipower FC0013": (22e6, 1100e6),
    "FCI FC2580": (146e6, 924e6), "Rafael Micro R860": (24e6, 1766e6),
    "Rafael Micro R828S": (24e6, 1766e6),                         # RTL-SDR Blog V4L (1.8.273)
}
# Modelle mit Kurzwelle: (Suchmuster in Hersteller/Produkt, klein geschrieben) -> Art, Bereich
MODELS = [
    (("nesdr smart v5",), {"hf": "direct_q", "hf_range": (100e3, 28.8e6), "name": "NESDR SMArt v5"}),
    (("nesdr smart", "v5"), {"hf": "direct_q", "hf_range": (100e3, 28.8e6), "name": "NESDR SMArt v5"}),
    (("blog v4l",), {"hf": "upconverter", "hf_range": (500e3, 28.8e6), "name": "RTL-SDR Blog V4L",
                     "needs": "rtl-sdr-blog", "marker": b"Blog V4L"}),                           # 1.8.273
    (("rtl-sdr blog v4",), {"hf": "upconverter", "hf_range": (500e3, 28.8e6), "name": "RTL-SDR Blog V4",
                            "needs": "rtl-sdr-blog", "marker": b"Blog V4"}),
    (("blog v4",), {"hf": "upconverter", "hf_range": (500e3, 28.8e6), "name": "RTL-SDR Blog V4",
                    "needs": "rtl-sdr-blog", "marker": b"Blog V4"}),
    (("blog v3",), {"hf": "direct_q", "hf_range": (500e3, 28.8e6), "name": "RTL-SDR Blog V3"}),
    (("rtl-sdr blog",), {"hf": "direct_q", "hf_range": (500e3, 28.8e6), "name": "RTL-SDR Blog V3"}),
]


def caps(stick):
    """Fähigkeiten eines Sticks aus dem Geräteregister (Hersteller, Produkt, Tuner).
    Rückgabe dict(min_hz, max_hz, hf, hf_range, model, note)."""
    tuner = (stick or {}).get("tuner") or ""
    text = f"{(stick or {}).get('manufacturer') or ''} {(stick or {}).get('product') or ''}".lower()
    lo, hi = TUNERS.get(tuner, (24e6, 1766e6))
    model = next((dict(m) for pats, m in MODELS if all(p in text for p in pats)), None)
    # Tuner zählt mehr als der Name (1.8.273): R828D = V4 (auch wenn das Produkt nur „RTL-SDR Blog“ heißt). Der V4L
    # (R828S) meldet sich über den Treiber als „R820T“ – erkannt wird er am Produktnamen „Blog V4L“ (oben)
    if "blog" in text and tuner in ("Rafael Micro R828D", "Rafael Micro R828S"):
        want = "RTL-SDR Blog V4L" if tuner == "Rafael Micro R828S" else "RTL-SDR Blog V4"
        model = next(dict(m) for pats, m in MODELS if m["name"] == want)
    # per Hand festgelegt (System → Geräte → „Kurzwelle“): die Modellbezeichnung im Stick stimmt nicht immer –
    # Billigsticks tragen irgendeinen Namen, ältere Modelle melden sich als neuere
    mode = (stick or {}).get("hf_mode") or "auto"
    if mode == "off":
        model = None
    elif mode == "on" and not model:
        model = {"hf": "direct_q", "hf_range": (100e3, 28.8e6), "name": None}
    out = {"min_hz": lo, "max_hz": hi, "hf": None, "hf_range": None, "model": None, "note": "", "hf_mode": mode}
    if model:
        out.update(hf=model["hf"], hf_range=list(model["hf_range"]), model=model["name"], min_hz=model["hf_range"][0])
        if mode == "on" and not model.get("name"):
            out["note"] = "Kurzwelle per Direktabtastung (per Hand eingestellt) – Kurzwellenantenne nötig, kein Verstärkungsregler"
        elif model.get("needs") == "rtl-sdr-blog":
            out["note"] = ("Kurzwelle über den eingebauten Aufwärtsmischer – ohne Spiegelungen um 14,4 MHz, mit Verstärkungsregler"
                           if blog_driver(model.get("marker") or b"Blog V4") else
                           "Kurzwelle braucht einen neueren rtl-sdr-Treiber, der diesen Stick kennt (Aufwärtsmischer im Stick)")
            out["marker"] = (model.get("marker") or b"Blog V4").decode()
        elif not out["note"]:
            out["note"] = "Kurzwelle per Direktabtastung (Q-Zweig) – Kurzwellenantenne nötig, kein Verstärkungsregler"
    if mode == "off":
        out["note"] = "Kurzwelle per Hand ausgeschaltet (System → Geräte)"
    return out


def _usage(tool):
    """Hilfetext eines Werkzeugs (rtl_sdr/rtl_fm geben ihn ohne Argumente auf stderr aus)."""
    path = shutil.which(tool)
    if not path:
        return None, None
    try:
        r = subprocess.run([path, "-h"], capture_output=True, text=True, timeout=5)
        txt = (r.stdout or "") + (r.stderr or "")
    except Exception:
        txt = ""
    return path, txt


def tool_flags(refresh=False):
    """Schreibweise der Direktabtastung je Werkzeug, zwischengespeichert (neu bei geändertem Programm).
    Rückgabe {"rtl_sdr": [...] oder None, "rtl_fm": [...] oder None, "checked": {...}}."""
    cache = {}
    if CACHE.exists() and not refresh:
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    out, stamp = {}, {}
    for tool in ("rtl_sdr", "rtl_fm"):
        path = shutil.which(tool)
        key = f"{path}:{os.stat(path).st_mtime:.0f}" if path else None
        stamp[tool] = key
        if key and cache.get("stamp", {}).get(tool) == key and tool in cache:
            out[tool] = cache[tool]
            continue
        _, txt = _usage(tool)
        flag = None
        if txt:
            if tool == "rtl_fm":
                if re.search(r"direct2", txt):
                    flag = ["-E", "direct2"]
                elif re.search(r"-D\s+direct", txt):
                    flag = ["-D", "2"]
            else:
                m = re.search(r"\[-D\s+([^\]]*)\]", txt)
                if m:
                    # „[-D enable direct sampling (default: off)]“ = Schalter ohne Wert (Q-Zweig);
                    # „[-D direct_sampling_mode, 0 (default/off), 1 (I), 2 (Q) …]“ = mit Wert
                    flag = ["-D", "2"] if re.search(r"mode|\(I\)|\(Q\)|0 \(", m.group(1)) else ["-D"]
        out[tool] = flag
    out["stamp"] = stamp
    if out != cache:                       # nur bei Änderung schreiben (1.8.28: vorher bei jeder Abfrage, ~6500×/h)
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = CACHE.with_name(CACHE.name + ".tmp")
            tmp.write_text(json.dumps(out), encoding="utf-8")
            tmp.replace(CACHE)
        except OSError:
            pass
    return out


DRIVER_CACHE = BASE / "data" / "sdr_driver.json"


def _librtlsdr():
    """Pfad der librtlsdr, die rtl_sdr tatsächlich lädt (ldd), sonst None."""
    path = shutil.which("rtl_sdr")
    if not path:
        return None
    try:
        r = subprocess.run(["ldd", path], capture_output=True, text=True, timeout=5)
    except Exception:
        return None
    m = re.search(r"librtlsdr\S*\s+=>\s+(\S+)", r.stdout)
    return m.group(1) if m else None


def blog_driver(marker=b"Blog V4", lib=None):
    """Kennt der installierte Treiber die RTL-SDR Blog V4 bzw. V4L (eingebauter Aufwärtsmischer)? (1.8.273)
    Die Treiber, die das können (RTL-SDR-Blog-Zweig, neueres Osmocom), tragen die Kennung des Sticks in der
    Bibliothek („Blog V4 Detected“, „V4L“); ältere stimmen ihn falsch ab. Ergebnis je Bibliothek und Stand
    zwischengespeichert – gelesen wird die Datei nur nach einer Änderung."""
    lib = lib or _librtlsdr()
    if not lib or not os.path.exists(lib):
        return False
    key = f"{os.path.realpath(lib)}:{os.stat(lib).st_mtime:.0f}:{marker.decode(errors='replace')}"
    try:
        cache = json.loads(DRIVER_CACHE.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    if key in cache:
        return bool(cache[key])
    try:
        with open(lib, "rb") as f:
            ok = marker in f.read()
    except OSError:
        return False
    try:
        DRIVER_CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DRIVER_CACHE.with_name(DRIVER_CACHE.name + ".tmp")
        stamp = key.rsplit(":", 1)[0]                     # V4 und V4L behalten, nur für den aktuellen Stand der Bibliothek
        keep = {k: v for k, v in cache.items() if k.rsplit(":", 1)[0] == stamp}
        keep[key] = ok
        tmp.write_text(json.dumps(keep), encoding="utf-8")
        tmp.replace(DRIVER_CACHE)
    except OSError:
        pass
    return ok


def direct_flags(stick, tool="rtl_sdr"):
    """Schalter für Kurzwelle mit diesem Stick: Direktabtastung (-D …) oder [] beim Aufwärtsmischer (V4/V4L stimmt der
    Treiber unter 28,8 MHz selbst richtig ab, mit Verstärkung) – 1.8.273."""
    if caps(stick).get("hf") == "upconverter":
        return []
    return list(tool_flags().get(tool) or [])


def hf_ok(stick):
    """Kann dieser Stick mit dem installierten Treiber Kurzwelle? (ja/nein, Begründung)"""
    c = caps(stick)
    if not c["hf"]:
        return False, c["note"] if c.get("hf_mode") == "off" else "dieser Stick empfängt erst ab 24 MHz"
    if c["hf"] == "upconverter":                  # 1.8.273: mit passendem Treiber Kurzwelle ohne Direktabtastung
        return (True, c["note"]) if blog_driver((c.get("marker") or "Blog V4").encode()) else (False, c["note"])
    fl = tool_flags()
    if not fl.get("rtl_sdr"):
        return False, "der installierte Treiber kann keine Direktabtastung (rtl_sdr ohne -D)"
    return True, c["note"]


def main():
    fl = tool_flags(refresh=True)
    print("Direktabtastung:", {k: v for k, v in fl.items() if k != "stamp"})
    try:
        sys.path.insert(0, str(BASE / "bin"))
        import sticks as STK
        main_ = STK.effective_main()
    except Exception:
        main_ = None
    if main_:
        print("Haupt-Stick:", main_.get("product"), main_.get("tuner"))
        print("Fähigkeiten:", caps(main_))
        print("Kurzwelle:", hf_ok(main_))


if __name__ == "__main__":
    main()
