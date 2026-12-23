#!/usr/bin/env python3

import argparse
import numpy as np
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CFG = BASE / "config" / "scanner.json"
SETTINGS = BASE / "config" / "web_settings.json"


def read_json(path, default):
    try:
        return json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )
    except Exception:
        return default


# Frequenzraster: Faktor auf die Schrittweite des Bandplans. Kleiner = mehr Überlappung der
# Empfangsfenster (keine Lücken an den Fensterrändern und in der Mitte), dafür längerer Scan.
RASTER = {"normal": 1.0, "fein": 0.75, "sehr_fein": 0.5}


def raster_factor(settings, device):
    r = (settings.get("scan_raster") or {}) if isinstance(settings, dict) else {}
    return RASTER.get(str(r.get(device, "normal")), 1.0)


HF_DS_MAX = 28_800_000          # Direktabtastung: Takt des RTL2832U-Wandlers, darüber nur der Tuner


def _bp(cfg):
    """Bandplan des gewählten Landes (bandplan.py) über die Datei legen."""
    try:
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import bandplan as BP
        return BP.apply(cfg)
    except Exception:
        return cfg


def band_step(band, settings):
    return max(1000, int(int(band["step_hz"]) * raster_factor(settings, str(band.get("device", "pmsdr")))))


def interval_centers(
    start,
    stop,
    step
):
    start = int(start)
    stop = int(stop)
    step = max(
        1,
        int(step)
    )

    if stop < start:
        return []

    result = []
    f = start

    while f <= stop:
        result.append(f)
        f += step

    if not result:
        result.append(start)

    return result


# ---------------------------------------------------------------- RTL-SDR: Fenster so legen,
# dass kein Kanal im Gleichanteil (Fenstermitte) oder jenseits des nutzbaren Fensters liegt.
#
# Bisher begann jedes Fenster am Bereichsanfang und lief in 900-kHz-Schritten weiter. Folgen:
#   * die Fenstermitte (Gleichanteil des RTL, ±8 kHz unbrauchbar) lag genau auf einem Kanal –
#     z. B. 438,650 MHz, 145,500 MHz (Anruf) oder 433,920 MHz,
#   * Bereiche, die schmaler als ein Schritt sind, wurden nur bis Anfang + 435 kHz abgehört –
#     bei den 70-cm-Relais 438,650–439,425 fehlte alles ab 439,085 MHz.
RTL_USABLE_HZ = 435000.0        # nutzbare Halbbreite (1,024 MS/s, Ränder des Filters ausgenommen)
RTL_DC_HZ = 6000.0              # so weit muss ein Kanal mindestens von der Mitte weg sein
RASTER_HZ = 12500.0             # Kanalraster 2 m/70 cm; Mitten liegen genau zwischen zwei Kanälen
DIGITAL_MODES = {"ft8", "ft4", "wspr", "sstv"}   # eigene Wachen mit eigener Abstimmung


def _half_raster(f, origin=0.0):
    """Auf die Mitte zwischen zwei Kanälen legen (Raster ab origin, z. B. PMR446 ab 446,00625):
    der nächste Kanal ist dann 6,25 kHz entfernt."""
    return origin + (np.floor((f - origin) / RASTER_HZ) + 0.5) * RASTER_HZ


def rtl_centers(ranges, points, step):
    """Fenstermitten für den RTL-SDR: jeder Bereich vollständig im nutzbaren Teil eines Fensters,
    keine Fenstermitte auf einem Kanal, jede Einzelfrequenz mindestens RTL_DC_HZ neben der Mitte."""
    reach = min(RTL_USABLE_HZ, max(float(step) / 2.0, 50000.0)) - 3000.0
    centers = []
    for a, b in sorted((float(min(a, b)), float(max(a, b))) for a, b in ranges):
        span = b - a
        n = max(1, int(np.ceil((span + 2 * RASTER_HZ) / (2 * reach))))
        for k in range(n):
            centers.append(_half_raster(a + (k + 0.5) * span / n, a))
    for f in sorted(points):
        if any(RTL_DC_HZ <= abs(f - c) <= reach for c in centers):
            continue
        centers.append(_half_raster(f + 100000.0, f))      # eigenes Fenster, Kanal ~100 kHz neben der Mitte
    return sorted({int(round(c)) for c in centers})


# ---------------------------------------------------------------- Zeitpläne
# web_settings.json → "schedules": [{"id", "name", "days": [0..6] (Mo=0), "from": "HH:MM", "to": "HH:MM",
#                                    "bands": [...], "profile": "Name", "enabled": true}]
# "profile" (1.8.149): Profil aus „Bänder & Betriebsarten“ – Bänder und Betriebsarten kommen von dort (resolve_schedule);
# "bands" ist die Kopie vom Speichern, falls das Profil fehlt.
# "tz": "utc" oder "local" (Ortszeit des Pi, so auch alle Einträge ohne tz) – wie beim Anlegen unter Einstellungen
# → Station → Zeitangaben eingestellt; im Dashboard wird jeder Eintrag in die gerade eingestellte Zeit umgerechnet.
# "to" < "from" heißt über Mitternacht (22:00–06:00). Ein Zeitplan gilt nur,
# wenn er Bänder des gerade gewählten Geräts enthält – sonst gilt die normale Auswahl.

def _hm(s):
    h, m = str(s).split(":")
    return int(h) * 60 + int(m)


def device_bands(settings, cfg):
    """Bänder, die das gewählte Gerät gerade empfangen kann – bei „automatisch“ (1.8.277) die aller angesteckten."""
    dev = settings.get("active_device")
    dev = dev if dev in ("auto", "rtlsdr") else "pmsdr"
    if dev == "auto":
        try:
            from devices import detect_hardware, resolve_device
            dev = resolve_device("auto", detect_hardware(max_age=60))
        except Exception:
            pass
        if dev == "auto":                                 # beide da (oder keins): alles
            return {b["name"] for b in cfg.get("ranges", [])}
    dev_bands = {b["name"] for b in cfg.get("ranges", []) if str(b.get("device", "pmsdr")) == dev}
    if dev == "rtlsdr":                                   # Kurzwelle auch mit dem Stick (Direktabtastung)
        try:
            from devices import hf_via_rtl
            if hf_via_rtl():
                dev_bands |= {b["name"] for b in cfg.get("ranges", [])
                              if str(b.get("device", "pmsdr")) == "pmsdr" and b["start_hz"] < HF_DS_MAX}
        except Exception:
            pass
    return dev_bands


def date_ok(sc, day):
    """Liegt der Tag (date, Beginn des Fensters) im Zeitraum des Zeitplans (1.8.150)? "date_from"/"date_to" als
    JJJJ-MM-TT in der Zeit des Zeitplans (UTC oder Ortszeit); leer = ohne Grenze. Ein Fenster über Mitternacht
    gehört zum Tag, an dem es beginnt – „bis 31.12.“ schließt die Nacht 31.12./1.1. also ein."""
    d = day.isoformat()
    return not ((sc.get("date_from") and d < sc["date_from"]) or (sc.get("date_to") and d > sc["date_to"]))


def expired(sc, now=None):
    """Zeitraum vorbei (date_to liegt vor heute)?"""
    import time as _t
    if not sc.get("date_to"):
        return False
    lt = _t.gmtime(now) if sc.get("tz") == "utc" else _t.localtime(now)
    return "%04d-%02d-%02d" % (lt.tm_year, lt.tm_mon, lt.tm_mday) > sc["date_to"] and not _inside(sc, now)


def _inside(sc, now=None):
    """Liegt now im Fenster des Zeitplans (Wochentage, über Mitternacht, Zeitraum)? None bei kaputten Uhrzeiten."""
    import time as _t
    from datetime import date, timedelta
    try:
        a, b = _hm(sc["from"]), _hm(sc["to"])
    except Exception:
        return None
    lt = _t.gmtime(now) if sc.get("tz") == "utc" else _t.localtime(now)
    minute, wd = lt.tm_hour * 60 + lt.tm_min, lt.tm_wday
    today = date(lt.tm_year, lt.tm_mon, lt.tm_mday)
    days = set(sc.get("days") or range(7))
    if a <= b:
        return a <= minute < b and wd in days and date_ok(sc, today)
    return ((minute >= a and wd in days and date_ok(sc, today))                     # über Mitternacht: Tag ab Beginn
            or (minute < b and (wd - 1) % 7 in days and date_ok(sc, today - timedelta(days=1))))


def next_start(sc, now=None):
    """Nächster Fensterbeginn des Zeitplans (Unix-Zeit) nach now, höchstens 8 Tage voraus – oder None."""
    import time as _t
    from datetime import datetime, timedelta, timezone
    now = _t.time() if now is None else now
    try:
        a = _hm(sc["from"])
    except Exception:
        return None
    days = set(sc.get("days") or range(7))
    if sc.get("tz") == "utc":
        base = datetime.fromtimestamp(now, timezone.utc)
    else:
        base = datetime.fromtimestamp(now).astimezone()
    if sc.get("date_from") and sc["date_from"] > base.date().isoformat():       # Zeitraum beginnt später (1.8.150)
        try:
            y, m, dd = (int(x) for x in sc["date_from"].split("-"))
            base = base.replace(year=y, month=m, day=dd, hour=0, minute=0, second=0, microsecond=0)
        except ValueError:
            return None
    for d in range(9):
        day = (base + timedelta(days=d)).date()
        if day.weekday() not in days or not date_ok(sc, day):
            continue
        if sc.get("tz") == "utc":
            t = datetime(day.year, day.month, day.day, a // 60, a % 60, tzinfo=timezone.utc).timestamp()
        else:
            t = _t.mktime((day.year, day.month, day.day, a // 60, a % 60, 0, 0, 0, -1))
        if t > now:
            return t
    return None


def resolve_schedule(sc, settings):
    """Zeitplan mit den Bändern und Betriebsarten seines Profils (1.8.149). Ein Zeitplan nennt ein Profil aus
    „Bänder & Betriebsarten“ (settings["band_profiles"]); ändert man das Profil, folgt der Zeitplan. Fehlt das
    Profil (alter Eintrag, Profil weg), gelten die im Zeitplan gemerkten Bänder mit den Betriebsarten der normalen
    Auswahl – wie vor 1.8.149."""
    out = dict(sc)
    name = str(sc.get("profile") or "")
    p = next((x for x in settings.get("band_profiles") or [] if isinstance(x, dict) and x.get("name") == name), None) if name else None
    if p and p.get("bands"):
        out["bands"] = [str(b) for b in p["bands"]]
        seg = p.get("segments") if isinstance(p.get("segments"), dict) else {}
        out["segments"] = {b: list(seg.get(b) or ["all"]) for b in out["bands"]}
    else:
        out.pop("segments", None)              # wie vor 1.8.149: Betriebsarten aus der normalen Auswahl
    return out


PROFILE_MAX = 20                                # wie BAND_PROFILE_MAX im Webserver


def link_profiles(settings):
    """Alte Zeitpläne (nur Bänder) bekommen ein Profil (1.8.149, beim Update): gibt es schon eines mit genau diesen
    Bändern und Betriebsarten, wird es genommen, sonst wird eines mit dem Namen des Zeitplans angelegt – Betriebsarten
    wie bisher aus der normalen Auswahl, damit sich nichts ändert. Ändert settings; Rückgabe: Meldungen."""
    profs = [p for p in settings.get("band_profiles") or [] if isinstance(p, dict) and p.get("name")]
    sel = settings.get("selected_segments") or {}
    norm = lambda bands, seg: (sorted(bands), {b: sorted((seg or {}).get(b) or ["all"]) for b in bands})
    msgs = []
    for sc in settings.get("schedules") or []:
        if sc.get("profile") or not sc.get("bands"):
            continue
        bands = [str(b) for b in sc["bands"]]
        seg = {b: list(sel.get(b) or ["all"]) for b in bands}
        hit = next((p for p in profs if norm(p.get("bands") or [], p.get("segments")) == norm(bands, seg)), None)
        if hit is None:
            if len(profs) >= PROFILE_MAX:
                msgs.append(f"Zeitplan „{sc.get('name')}“: kein Platz für ein Profil (höchstens {PROFILE_MAX}) – bleibt bei seinen Bändern")
                continue
            base = (str(sc.get("name") or "Zeitplan").strip() or "Zeitplan")[:30]
            name, n = base, 2
            while any(p["name"] == name for p in profs):
                name = f"{base[:26]} ({n})"; n += 1
            hit = {"name": name, "bands": bands, "segments": seg}
            profs.append(hit)
            msgs.append(f"Zeitplan „{sc.get('name')}“: Profil „{name}“ angelegt ({', '.join(bands)})")
        else:
            msgs.append(f"Zeitplan „{sc.get('name')}“: nutzt Profil „{hit['name']}“")
        sc["profile"] = hit["name"]
    if msgs:
        settings["band_profiles"] = profs
    return msgs


def active_schedule(settings, cfg=None, now=None):
    """Der gerade gültige Zeitplan (dict) oder None. Zeitpläne, deren Bänder das gewählte Gerät nicht empfangen
    kann, gelten nie (die Liste im Dashboard zeigt sie rot umrandet)."""
    cfg = cfg if cfg is not None else _bp(read_json(CFG, {"ranges": []}))
    dev_bands = device_bands(settings, cfg)
    for sc in settings.get("schedules") or []:
        sc = resolve_schedule(sc, settings)
        if not sc.get("enabled", True):
            continue
        if _inside(sc, now) and dev_bands & set(sc.get("bands") or []):
            return sc
    return None


def schedule_status(settings, cfg=None, now=None):
    """Je Zeitplan: kann das gewählte Gerät ihn (supported), gilt er gerade (active), nächster Beginn (next)."""
    cfg = cfg if cfg is not None else _bp(read_json(CFG, {"ranges": []}))
    dev_bands = device_bands(settings, cfg)
    act = active_schedule(settings, cfg, now)
    out = []
    for sc in settings.get("schedules") or []:
        sc = resolve_schedule(sc, settings)
        ok = bool(dev_bands & set(sc.get("bands") or []))
        out.append({"id": sc.get("id"), "supported": ok, "active": act is not None and act.get("id") == sc.get("id"),
                    "next": next_start(sc, now) if ok and sc.get("enabled", True) else None,
                    "expired": expired(sc, now)})
    return out


def effective_settings(settings, cfg=None, now=None):
    """Einstellungen mit den Bändern des aktiven Zeitplans (falls einer gilt)."""
    sc = active_schedule(settings, cfg, now)
    if not sc:
        return settings
    out = dict(settings)
    out["selected_bands"] = list(sc.get("bands") or [])
    out["selected_segments"] = {**(settings.get("selected_segments") or {}), **(sc.get("segments") or {})}   # Betriebsarten des Profils
    out["schedule_active"] = sc.get("name") or "Zeitplan"
    return out


def only_sats(bands):
    """Nur „Satelliten“ gewählt? Dann hat der Bandscan nichts zu tun – Überflüge nimmt der Zeitplaner von selbst auf (1.8.285)."""
    return {str(x) for x in bands or []} == {"Satelliten"}


def make_plan(
    cfg=None,
    settings=None
):
    if cfg is None:
        cfg = _bp(read_json(CFG, {"ranges": []}))

    if settings is None:
        settings = read_json(
            SETTINGS,
            {}
        )
    settings = effective_settings(settings, cfg)

    all_names = [
        str(b["name"])
        for b in cfg.get(
            "ranges",
            []
        )
    ]

    selected_bands = settings.get(
        "selected_bands"
    )

    if not isinstance(
        selected_bands,
        list
    ):
        selected_bands = [
            "80m",
            "15m"
        ]

    want_eibi = "EiBi" in [str(x) for x in selected_bands]   # Kurzwellen-Rundfunk laut EiBi (eigener Chip)
    selected_bands = [
        str(x)
        for x in selected_bands
        if str(x) in all_names
    ]

    if not selected_bands and not want_eibi:
        selected_bands = [
            x
            for x in ("80m", "15m")
            if x in all_names
        ]

    selected_segments = settings.get(
        "selected_segments",
        {}
    )

    if not isinstance(
        selected_segments,
        dict
    ):
        selected_segments = {}

    active_device = str(
        settings.get("active_device", "pmsdr")
    )
    # Steckt das gewählte Gerät nicht, aber das andere: automatisch das andere nehmen
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        from devices import resolve_device
        active_device = resolve_device(active_device)
    except Exception:
        pass
    # Kurzwelle mit dem Stick (Direktabtastung), wenn der Haupt-Stick das kann und keine PMSDR gewählt ist
    rtl_hf = False
    if active_device in ("rtlsdr", "auto"):
        try:
            from devices import hf_via_rtl
            rtl_hf = hf_via_rtl()
        except Exception:
            rtl_hf = False

    # 1.8.277: „automatisch“ mit PMSDR und Stick – je Band das Gerät mit der passenden Antenne (bin/receivers.py)
    pick = None
    if active_device == "auto":
        try:
            import receivers as RX
            from devices import detect_hardware
            hw = detect_hardware()

            def pick(freq):
                return RX.pick(freq, hw, rtl_hf)
        except Exception:
            pick = None

    plan = []

    for band in cfg.get(
        "ranges",
        []
    ):
        name = str(
            band["name"]
        )

        if name not in selected_bands:
            continue

        # Bänder, deren Mithören in vielen Ländern verboten ist (legal = restricted), nur wenn
        # in config/scanner.json ausdrücklich freigeschaltet (allow_restricted_bands)
        if band.get("legal") == "restricted" and not cfg.get("allow_restricted_bands"):
            continue

        # Nur Baender des gerade angeschlossenen Geraets (eine Antenne!) – Kurzwelle auch mit einem
        # Kurzwellen-fähigen Stick (unter 24 MHz Direktabtastung, 12/11/10 m über seinen Tuner, 1.8.280)
        via = None
        if pick is not None:                              # Bänder ab 50 MHz kann im Scan nur der Stick
            hf = str(band.get("device", "pmsdr")) == "pmsdr"
            dev = pick((band["start_hz"] + band["stop_hz"]) / 2)
            if hf and dev == "rtlsdr":
                via = "rtlhf"
        elif str(band.get("device", "pmsdr")) != active_device and active_device != "auto":
            if rtl_hf and str(band.get("device", "pmsdr")) == "pmsdr" and band["start_hz"] < HF_DS_MAX:
                via = "rtlhf"
            else:
                continue

        requested = selected_segments.get(
            name,
            ["all"]
        )

        if not isinstance(
            requested,
            list
        ) or not requested:
            requested = [
                "all"
            ]

        step = band_step(band, settings)

        centers = set()

        labels = []

        if "all" in requested:

            centers.update(
                interval_centers(
                    band["start_hz"],
                    band["stop_hz"],
                    step
                )
            )

            labels = [
                "Gesamt"
            ]

        else:

            specs = {
                str(x["id"]): x
                for x in band.get(
                    "segments",
                    []
                )
            }

            for segment_id in requested:

                spec = specs.get(
                    str(segment_id)
                )

                if not spec:
                    continue

                labels.append(
                    str(
                        spec.get(
                            "label",
                            segment_id
                        )
                    )
                )

                for a, b in spec.get(
                    "ranges",
                    []
                ):
                    centers.update(
                        interval_centers(
                            a,
                            b,
                            step
                        )
                    )

                centers.update(
                    int(x)
                    for x in spec.get(
                        "frequencies_hz",
                        []
                    )
                )

        if str(band.get("device", "pmsdr")) == "rtlsdr":
            all_specs = {str(x["id"]): x for x in band.get("segments", [])}
            rng_fm = []                     # UKW-Rundfunk: Sender sind ±100 kHz breit -> engere Fenster
            if "all" in requested:
                rng, pts, keep = [(band["start_hz"], band["stop_hz"])], [], []
                use = list(all_specs)
                if all_specs and all(x.get("mode") == "wfm" for x in all_specs.values()):
                    rng_fm, rng = rng, []
            else:
                rng, pts, keep = [], [], []
                use = [str(x) for x in requested]
            for sid in use:
                spec = all_specs.get(sid)
                if not spec:
                    continue
                if "all" not in requested:
                    (rng_fm if spec.get("mode") == "wfm" else rng).extend(tuple(x) for x in spec.get("ranges", []))
                fl = [int(x) for x in spec.get("frequencies_hz", [])]
                (keep if spec.get("mode") in DIGITAL_MODES else pts).extend(fl)
            centers = set(rtl_centers(rng, pts, step)) | set(keep)
            if rng_fm:
                centers |= set(rtl_centers(rng_fm, [], 2 * 380000))

        if not centers:
            continue

        plan.append({
            "name": name,
            "device": str(band.get("device", "pmsdr")),
            "via": via,
            "step_hz": step,
            "segments": requested,
            "labels": labels,
            "centers_hz":
                sorted(centers)
        })

    # EiBi: die gerade laufenden Rundfunksendungen der gewählten Meterbänder, zu Fenstern zusammengefasst –
    # mit der PMSDR oder dem Stick (unter 24 MHz per Direktabtastung)
    eibi_dev = active_device if pick is None else (pick(9_600_000) or "pmsdr")
    if want_eibi and (eibi_dev in ("pmsdr", "auto") or rtl_hf):
        try:
            import eibi as EI
            req = selected_segments.get("EiBi", ["all"]) or ["all"]
            wins = EI.scan_targets(req, settings)
            if rtl_hf and eibi_dev == "rtlsdr":
                wins = [w for w in wins if w["center_hz"] <= HF_DS_MAX - 24000]
            if wins:
                plan.append({"name": "EiBi", "device": "pmsdr", "via": "rtlhf" if eibi_dev == "rtlsdr" else None,
                             "step_hz": EI.WINDOW_HZ, "segments": req, "labels": ["EiBi"], "eibi": True,
                             "centers_hz": [w["center_hz"] for w in wins],
                             "targets": [[{k: d.get(k) for k in ("khz", "station", "itu", "lang", "target", "site_name",
                                                                 "distance_km", "band")} for d in w["items"]] for w in wins]})
        except Exception:
            pass

    return plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--tsv",
        action="store_true"
    )
    parser.add_argument(
        "--json",
        action="store_true"
    )

    args = parser.parse_args()

    plan = make_plan()

    if args.tsv:
        # Satelliten nimmt der Scheduler bei jedem Überflug auf, nicht der Scanlauf – nicht mitzählen
        # (sonst stimmte „… scannt 3/18“ nicht und der Fortschritt erreichte nie 100 %)
        plan = [p for p in plan if p["name"] != "Satelliten" and not p.get("satellite")]
        for p in plan:
            print(
                f"{p['name']}\t"
                f"{len(p['centers_hz'])}\t"
                f"{','.join(p['segments'])}"
            )
        return

    print(
        json.dumps(
            plan,
            indent=2,
            ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
