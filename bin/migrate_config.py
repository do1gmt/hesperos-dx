#!/usr/bin/env python3
"""Lokale config/scanner.json nach einem Update ergänzen (von bin/update.sh aufgerufen).

Übernimmt aus config/scanner.default.json: neue Einstellungen (fehlende Schlüssel), den aktuellen
Satellitenkatalog und den Rechtshinweis. Eigene Werte (PPM, Verstärkung, Antennen …) bleiben."""
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "bin"))
import satellites as SAT  # noqa: E402

local, default = BASE / "config" / "scanner.json", BASE / "config" / "scanner.default.json"
if not local.exists():
    local.write_text(default.read_text(encoding="utf-8"), encoding="utf-8")
    print("config/scanner.json angelegt")
    sys.exit(0)
c = json.loads(local.read_text(encoding="utf-8"))
d = json.loads(default.read_text(encoding="utf-8"))
added = [k for k in d if k not in c and k != "ranges"]
for k in added:
    c[k] = d[k]
c["legal_note"] = d.get("legal_note", c.get("legal_note", ""))
for r in c.get("ranges", []):
    if r.get("satellite") or r.get("name") == "Satelliten":
        r["segments"] = SAT.segments_for_bandplan()
        fs = [s["center_hz"] for s in SAT.SATELLITES]
        r["start_hz"], r["stop_hz"] = min(fs), max(fs)
# Wettersatelliten: NOAA-APT gibt es seit 2025 nicht mehr – Segment aus der Vorlage übernehmen
dw = next((r for r in d.get("ranges", []) if r["name"] == "Wettersat"), None)
for r in c.get("ranges", []):
    if dw and r.get("name") == "Wettersat":
        for sg in r.get("segments", []):
            if sg.get("id") == "apt" and "NOAA" in sg.get("label", ""):
                new = next((x for x in dw["segments"] if x["id"] == "apt"), None)
                if new:
                    sg.update(label=new["label"], frequencies_hz=new["frequencies_hz"], note=new["note"])
                    added.append("Wettersat (Meteor statt NOAA)")
# Bänder, die es nicht mehr gibt (LPD steckt als Segment im 70-cm-Band): aus Bandplan, Auswahl und Zeitplänen
GONE = ("LPD",)
if any(r.get("name") in GONE for r in c.get("ranges", [])):
    c["ranges"] = [r for r in c["ranges"] if r.get("name") not in GONE]
    added.append("LPD entfernt (Segment im 70-cm-Band)")
try:
    _wp = BASE / "config" / "web_settings.json"
    _ws = json.loads(_wp.read_text(encoding="utf-8"))
    _ch = False
    if any(b in GONE for b in _ws.get("selected_bands") or []):
        _ws["selected_bands"] = [b for b in _ws["selected_bands"] if b not in GONE]; _ch = True
    for g in GONE:
        if g in (_ws.get("selected_segments") or {}):
            _ws["selected_segments"].pop(g); _ch = True
    for sc in _ws.get("schedules") or []:
        if any(b in GONE for b in sc.get("bands") or []):
            sc["bands"] = [b for b in sc["bands"] if b not in GONE]; _ch = True
    if _ch:
        _wp.write_text(json.dumps(_ws, indent=2, ensure_ascii=False), encoding="utf-8")
except Exception:
    pass
c.setdefault("device_labels", {"pmsdr": "PMSDR", "rtlsdr": "RTL-SDR"})
c.setdefault("antennas", {"pmsdr": "", "rtlsdr": ""})
c.setdefault("allow_restricted_bands", False)
# Neue Segmente in vorhandenen Bändern (z. B. SSTV 10.132 schmal auf 30 m, 1.8.93): fehlende Kennungen ergänzen
for dr in d.get("ranges", []):
    if dr.get("satellite") or dr.get("name") == "Satelliten":
        continue
    lr = next((r for r in c.get("ranges", []) if r.get("name") == dr["name"]), None)
    if not lr:
        continue
    have = {s.get("id") for s in lr.get("segments", [])}
    for sg in dr.get("segments", []):
        if sg.get("id") not in have:
            lr.setdefault("segments", []).append(sg)
            added.append(f"{dr['name']}: {sg.get('label') or sg.get('id')}")
# SSTV-Abschnitte mit mehreren Frequenzen (1.8.147, z. B. für den SSTV-Marathon): fehlende Frequenzen aus der
# Vorlage ergänzen – eigene bleiben, die Beschriftung kommt aus der Vorlage
for dr in d.get("ranges", []):
    lr = next((r for r in c.get("ranges", []) if r.get("name") == dr["name"]), None)
    if not lr:
        continue
    for dsg in dr.get("segments", []):
        if dsg.get("mode") != "sstv":
            continue
        lsg = next((x for x in lr.get("segments", []) if x.get("id") == dsg.get("id")), None)
        if not lsg:
            continue
        have = [int(f) for f in lsg.get("frequencies_hz") or []]
        miss = [int(f) for f in dsg.get("frequencies_hz") or [] if int(f) not in have]
        if miss:
            lsg["frequencies_hz"] = sorted(have + miss)
            lsg["label"] = dsg.get("label", lsg.get("label"))
            added.append(f"{dr['name']}: {lsg['label']}")
names = {r["name"] for r in c.get("ranges", [])}
new_bands = [r for r in d.get("ranges", []) if r["name"] not in names]
c.setdefault("ranges", []).extend(new_bands)
local.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
ws_path = BASE / "config" / "web_settings.json"
try:
    ws = json.loads(ws_path.read_text(encoding="utf-8"))
    sat_sel = (ws.get("selected_segments") or {}).get("Satelliten")
    if isinstance(sat_sel, list) and "iss_aprs" in sat_sel and "iss_aprs70" not in sat_sel:
        sat_sel.append("iss_aprs70")
        ws_path.write_text(json.dumps(ws, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Satelliten: ISS-APRS 437,825 (RS0ISS) zur Auswahl hinzugefügt")
except Exception:
    pass
print("config/scanner.json ergänzt" + (": " + ", ".join(added + [b["name"] for b in new_bands]) if added or new_bands else ""))

# Neue Satellitenkanäle (z. B. Prüfsatelliten Meteor) in eine vorhandene Einzelauswahl übernehmen –
# einmalig je Kanal, damit sie nicht unbemerkt fehlen; danach entscheidet der Nutzer
ws = local.parent / "web_settings.json"
try:
    st = json.loads(ws.read_text(encoding="utf-8"))
    sel = (st.get("selected_segments") or {}).get("Satelliten")
    known = set(st.get("sat_known_ids") or [])
    if not known:                       # erster Lauf: alles vor 1.7.5 galt als bekannt
        known = {s["id"] for s in SAT.SATELLITES} - {"meteor23", "meteor24"}
    new_ids = [s["id"] for s in SAT.SATELLITES if s["id"] not in known]
    if isinstance(sel, list) and "all" not in sel and known:
        add = [i for i in new_ids if i not in sel]
        if add:
            sel.extend(add)
            print("Satelliten-Auswahl ergänzt: " + ", ".join(add))
    st["sat_known_ids"] = sorted(known | {s["id"] for s in SAT.SATELLITES})
    ws.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
except FileNotFoundError:
    pass
except Exception as e:
    print(f"Satelliten-Auswahl nicht geprüft: {e}")

# Zeitpläne nennen ein Profil aus „Bänder & Betriebsarten“ (1.8.149): alte Einträge (nur Bänder) bekommen eines
try:
    import scan_plan as _SP  # noqa: E402
    st = json.loads(ws.read_text(encoding="utf-8"))
    msgs = _SP.link_profiles(st)
    if msgs:
        ws.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
        for m_ in msgs:
            print(m_)
except FileNotFoundError:
    pass
except Exception as e:
    print(f"Zeitpläne nicht auf Profile umgestellt: {e}")

# Live-Favoriten auf der Mittenfrequenz von RTTY/NAVTEX/Wetterfax (1.8.157): auf die USB-Einstellfrequenz setzen
try:
    import live_decode as _LD  # noqa: E402
    st = json.loads(ws.read_text(encoding="utf-8"))
    ch = False
    for fv in st.get("live_favorites") or []:
        fix = _LD.utility_dial(int(fv.get("freq_hz") or 0), fv.get("mode"), fv.get("dec") or "auto") if isinstance(fv, dict) else None
        if fix:
            print(f"Live-Favorit „{fv.get('name')}“: {fv['freq_hz'] / 1e6:.4f} → {fix[0] / 1e6:.4f} MHz ({fix[1]})")
            fv["freq_hz"] = fix[0]
            ch = True
    if ch:
        ws.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
except FileNotFoundError:
    pass
except Exception as e:
    print(f"Live-Favoriten nicht geprüft: {e}")
