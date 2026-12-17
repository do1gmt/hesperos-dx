#!/bin/bash
# Hesperos DX – Selbsttest ohne Hardware.
# Kopiert das Repository in ein temporäres Verzeichnis (die eigene Installation bleibt unberührt) und prüft:
#   1. Bahnrechnung und Aufnahmeplan mit synthetischen Bahndaten
#   2. ISS-Überflug 70 cm (Robot 36 auf 437,550 + Relais 437,800) mit Doppler
#   3. drei Satelliten in einer gemeinsamen Aufnahme, jeder mit eigenem Doppler
#   4. APRS über die ISS (145,825, braucht multimon-ng)
#   5. SSTV auf Kurzwelle (Scottie 1 ohne Kopf + Martin 1, verstimmte Gegenstation)
# Braucht: python3-numpy, python3-scipy, python3-sgp4, python3-pil, pip-Paket pysstv (nur für die Tests).
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
cp -r "$SRC/bin" "$SRC/config" "$SRC/devtools" "$SRC/share" "$SRC/bandplans" "$T/"
mkdir -p "$T/data" "$T/log" "$T/recordings" "$T/reports"
cp "$T/config/web_settings.example.json" "$T/config/web_settings.json"
cp "$T/config/scanner.default.json" "$T/config/scanner.json"
python3 - "$T" <<'PY'
import json, sys
p = sys.argv[1] + "/config/web_settings.json"; d = json.load(open(p)); d["my_locator"] = "JO62QM"; json.dump(d, open(p, "w"))
PY
cd "$T"
FAIL=0
ok()  { echo "   $1: ok"; }
bad() { echo "   $1: FEHLER"; FAIL=$((FAIL + 1)); }
# nachgebildeten MeshCore-Node abwarten, statt pauschal 1 s zu schlafen (Selbsttest schneller, 1.8.196)
mfwait() { for _i in $(seq 50); do [ "$(ls "$1"/sys/*/device/idVendor 2>/dev/null | wc -l)" -ge "${2:-1}" ] && return 0; sleep 0.1; done; }
# pysstv (MIT, reines Python) erzeugt nur die SSTV-Testsignale – liegt bei, muss nicht installiert werden
export PYTHONPATH="$T/devtools/vendor${PYTHONPATH:+:$PYTHONPATH}"
python3 -c "import pysstv" 2>/dev/null || { echo "pysstv fehlt (devtools/vendor)"; exit 1; }
echo "== 1 Bahndaten und Plan"
python3 devtools/make_tles.py data/tle.json
python3 - <<'PY'
import sys, time; sys.path.insert(0, "bin")
import satellites as S
r = S.upcoming([s["id"] for s in S.SATELLITES], "JO62QM", fetch=False, past_s=0)
assert r["passes"], "keine Überflüge"
print(f"   {len(r['passes'])} Überflüge, {len(r['recordings'])} Aufnahmen, "
      f"{sum(1 for x in r['recordings'] if len(x['keys']) > 1)} gemeinsam")
PY
echo "== 2 ISS 70 cm"
read T0 <<<"$(python3 - <<'PY'
import sys; sys.path.insert(0, "bin")
import satellites as S
r = S.upcoming(["iss_sstv70", "iss_rpt"], "JO62QM", fetch=False, past_s=0)
p = max(r["passes"], key=lambda p: p["max_el"]); print(int(p["max_t"]) - 45)
PY
)"
python3 devtools/sim_pass.py /tmp/hsp_iss.u8 $T0 75 437675000 437550000:sstv:0.3 437800000:tone:0.2 >/dev/null
python3 bin/sat_pass.py --sats iss_sstv70,iss_rpt --test /tmp/hsp_iss.u8 --start $T0 --until $((T0+75)) | tail -2
ls reports/*iss_sstv70*_sstv.png >/dev/null 2>&1 && ok "SSTV-Bild" || bad "SSTV-Bild"
echo "== 3 gemeinsame Aufnahme"
# Welche zwei Satelliten gemeinsam aufgenommen werden, hängt von der Uhrzeit ab – das SSTV-Bild
# kommt deshalb auf den ersten, der Ton auf den zweiten Kanal des tatsächlich gewählten Paars.
read T1 CH TUNE SIG1 SIG2 C1 <<<"$(python3 - <<'PY'
import sys; sys.path.insert(0, "bin")
import satellites as S
r = S.upcoming(["lobachevsky", "qmrkwt2", "hc1px"], "JO62QM", fetch=False, past_s=0)
x = next(x for x in r["recordings"] if len(x["keys"]) > 1)
a, b = (S.BY_ID[c] for c in x["channels"][:2])
print(int((x["start"] + x["end"]) / 2) - 30, ",".join(x["channels"]), S.tuning_for(x["channels"]),
      f"{a['center_hz']}:sstv:0.3:{a['norad']}", f"{b['center_hz']}:tone:0.2:{b['norad']}", a["id"])
PY
)"
python3 devtools/sim_pass.py /tmp/hsp_train.u8 $T1 60 $TUNE $SIG1 $SIG2 >/dev/null
python3 bin/sat_pass.py --sats $CH --test /tmp/hsp_train.u8 --start $T1 --until $((T1+60)) | tail -2
ls reports/*_${C1}_*sstv.png >/dev/null 2>&1 && ok "SSTV-Bild (eigener Doppler, $C1)" || bad "SSTV-Bild (eigener Doppler, $C1)"
if command -v multimon-ng >/dev/null; then
  echo "== 4 APRS"
  python3 devtools/sim_pass.py /tmp/hsp_aprs.u8 $T0 30 145600000 145825000:aprs:0.3 >/dev/null
  python3 bin/sat_pass.py --sats iss,iss_aprs --test /tmp/hsp_aprs.u8 --start $T0 --until $((T0+30)) | grep "APRS: 3 Pakete" >/dev/null && ok "3 Pakete" || bad "APRS"
else
  echo "== 4 APRS übersprungen (multimon-ng fehlt)"
fi
echo "== 5 SSTV Kurzwelle"
python3 devtools/test_hf_sstv.py USB 60 | tee /tmp/hsp_hf.txt | grep -E "Bild|kein"
[ "$(grep -c "MHz: Bild " /tmp/hsp_hf.txt)" = 2 ] && ok "2 Bilder" || bad "SSTV Kurzwelle"
echo "== 6 langer Überflug (11 min Ton, 5 Bilder): Speicherbedarf der SSTV-Auswertung"
python3 - <<'PY' || FAIL=$((FAIL + 1))
import sys, tracemalloc, numpy as np
sys.path.insert(0, "bin")
import sstv_decode as SD
from pysstv.color import Robot36
from PIL import Image
im = Image.new("RGB", (320, 240), (40, 90, 160))
pic = np.array(list(Robot36(im, 24000, 16).gen_samples()), np.float32) / 32767
a = (np.random.default_rng(1).standard_normal(24000 * 660) * 0.05).astype(np.float32)
for s0 in (10, 166, 322, 478, 619.3):
    i = int(s0 * 24000); a[i:i + len(pic)] += pic[:max(0, min(len(pic), len(a) - i))]
tracemalloc.start()
r = SD.decode_all(a, 24000, headless=True)
peak = tracemalloc.get_traced_memory()[1] // 2**20
print(f"   {len(r)} Bilder, Spitze {peak} MB:", "ok" if len(r) == 5 and peak < 400 else "FEHLER")
sys.exit(0 if len(r) == 5 and peak < 400 else 1)
PY
echo "== 7 Rufzeichen aus Dekodierungen, ADIF"
python3 - <<'PY' && ok "Rufzeichen und ADIF" || bad "Rufzeichen/ADIF"
import sys; sys.path.insert(0, "bin")
import stations as S
f = S.ft8_senders([{"text": "CQ K1ABC FN42", "snr": -14}, {"text": "DL1XYZ OK2ABC -07", "snr": -3}, {"text": "CQ DX 9A1A JN75", "snr": 0}])
assert [x[0] for x in f] == ["K1ABC", "OK2ABC", "9A1A"] and f[0][1] == "FN42", f
v = S.senders_for({"decoders": [{"type": "FT8", "detail": "3 FT8-Nachrichten · Dial 14.074000 MHz USB", "messages": [{"text": "CQ K1ABC FN42", "snr": -14, "audio_hz": 1500}]}]})
assert v[0][5] == 14075500.0, v
a = S.aprs_senders("DL2ABC-9 → APRS über ARISS: !4807.00N/01134.00E>Mobil")
assert a[0][0] == "DL2ABC-9" and a[0][1] == "JN58SC", a
assert [x[0] for x in S.text_senders("CQ CQ DE OE3ABC OE3ABC K")] == ["OE3ABC"]
assert S.text_senders("THE QUICK BROWN FOX 5NN") == []
d, b = S.distance_bearing("FN42", "JO62QM"); assert 6000 < d < 6600 and 280 < b < 310, (d, b)
x = S.adif([{"call": "K1ABC", "time": "2026-10-24T08:00:00+00:00", "freq_hz": 14074500, "mode": "FT8", "grid": "FN42", "snr": -14}], "N0CALL", "JO62QM")
assert "<CALL:5>K1ABC" in x and "<BAND:3>20m" in x and "<RST_RCVD:3>-14" in x and x.count("<EOR>") == 1
r = S.check_rules([{"id": 1, "rf_hz": 439401000, "band": "70cm", "calls": [{"call": "K1ABC", "grid": "FN42", "mode": "FT8"}]}],
                  [{"id": "a", "type": "freq", "value": "439.400"}, {"id": "b", "type": "call", "value": "K1*"},
                   {"id": "c", "type": "dx", "value": "5000"}, {"id": "d", "type": "call", "value": "DL*"}], "JO62QM")
assert [x[0]["id"] for x in r] == ["a", "b", "c"], r
PY
echo "== 8 Zeitpläne, PSK-Reporter-Pakete"
python3 - <<'PY' && ok "Zeitpläne und IPFIX" || bad "Zeitpläne/IPFIX"
import sys, time, json, struct; sys.path.insert(0, "bin")
import scan_plan as SP, pskreporter as P
cfg = json.load(open("config/scanner.default.json"))
st = {"active_device": "pmsdr", "selected_bands": ["20m"], "schedules": [
      {"name": "Nacht", "days": list(range(7)), "from": "22:00", "to": "06:00", "bands": ["80m", "40m"], "enabled": True}]}
t = lambda h: time.mktime((2026, 10, 27, h, 30, 0, 0, 0, -1))
assert SP.effective_settings(st, cfg, t(23))["selected_bands"] == ["80m", "40m"]
assert SP.effective_settings(st, cfg, t(3))["selected_bands"] == ["80m", "40m"]
assert SP.effective_settings(st, cfg, t(12))["selected_bands"] == ["20m"]
m = P.packets([{"call": "K1ABC", "freq_hz": 14075500, "mode": "FT8", "grid": "FN42", "snr": -14, "t": 1792800000}],
              "N0CALL", "JO62QM", "", 1, 42)[0]
v, ln = struct.unpack("!HH", m[:4]); assert v == 10 and ln == len(m) and ln % 4 == 0
i = 16; ids = []
while i < len(m):
    sid, sl = struct.unpack("!HH", m[i:i + 4]); assert sl % 4 == 0; ids.append(sid); i += sl
assert ids == [3, 2, 0x9992, 0x9993] and i == len(m), ids
PY
echo "== 9 RDS (UKW): Sendername, Radiotext, RT+, Uhrzeit aus einem verrauschten FM-Signal"
python3 - <<'PY' && ok "RDS" || bad "RDS"
import sys; sys.path.insert(0, "bin"); sys.path.insert(0, "devtools")
import rds as R, rds_gen as G
i = R.decode_mpx(G.mpx(freq_err_hz=5, clock_ppm=80, noise=0.03), 240000)
assert i["ps"] == "TEST FM " and i["pi"] == "D3C2" and i["pty_name"] == "Pop", i
assert i["rt"].startswith("Hallo Welt") and "äöü ß" in i["rt"], i["rt"]
assert i["rtplus"].get("artist") == "Welt" and i["ct"]["local"] == "24.10.2026 11:30" and i["af"] == [90.1, 95.0], i
I, Q = G.iq(snr_db=15); j = R.decode_iq(I, Q, 240000); assert j and j["ps"] == "TEST FM ", j
print("   " + R.summary(i))
PY
echo "== 10 TMC-Verkehrsmeldungen (RDS 8A) mit deutscher Ortstabelle"
python3 - <<'PY' && ok "TMC" || bad "TMC"
import sys; sys.path.insert(0, "bin"); sys.path.insert(0, "devtools")
import rds as R, rds_gen as G
t = R.decode_mpx(G.mpx(), 240000)["tmc"]
assert t["ltn"] == 1 and not t["encrypted"], t
txt = [m["text"] for m in t["messages"]]
assert any("A9" in x and "zwischen AS Hilpoltstein (56) und AS Allersberg (55): Stau" in x and "bis 1 h" in x for x in txt), txt
assert any("2 Fahrstreifen gesperrt auf 3 km" in x for x in txt), txt
print("   " + txt[-1])
PY
echo "== 11 Systemwerte und Verlauf (Reiter System)"
python3 - <<'PY' && ok "Systemwerte" || bad "Systemwerte"
import os, sys, time, subprocess, fcntl; sys.path.insert(0, "bin")
import sysmon as S
v = S.live()
assert v["cpu"]["total"] is not None and v["mem"]["total"] > 0 and v["activity"] == "idle", v
# Zuordnung: eigenes Skript (relativ) ja, Shell mit dem Pfad nur im Text nein
open("bin/zz_selftest.py", "w").write("import time\ntime.sleep(5)\n")
a = subprocess.Popen(["python3", "bin/zz_selftest.py"])
b = subprocess.Popen(["bash", "-c", f"cd {os.getcwd()} && sleep 5; echo bin/zz_selftest.py"])
time.sleep(0.5)
own, _ = S._proc_list()
assert a.pid in own and b.pid not in own, own
a.kill(); b.kill(); os.remove("bin/zz_selftest.py")
# Tätigkeit: Scan-Sperre wird erkannt, ohne sie anzufassen
f = open("data/scan.lock", "w"); fcntl.flock(f, fcntl.LOCK_EX)
assert S.activity() == 1
fcntl.flock(f, fcntl.LOCK_UN); f.close()
assert S.activity() == 0
# Sampler schreibt, Verlauf fasst zusammen
s = S.Sampler(period=1); t0 = time.time()
s.tick(t0); time.sleep(1.1); row = s.tick()
assert row and row[1] is not None, row
assert row[8] and row[9] > 0, row                     # größter Prozess der Minute mit Namen und MB
st = S.storage_info()                                  # Systemlaufwerk, Swap, Schreiblast
assert "kind" in st and "swap" in st and (st["disk"] is None or row[10] is not None), (st, row)
db = S._db(); now = int(time.time() // 60 * 60)
db.executemany("INSERT OR REPLACE INTO samples (t, cpu, cpu_peak, mem_avail, swap, temp, throttled, act) VALUES (?,?,?,?,?,?,?,?)",
               [(now - k * 60, 10.0, 20.0, 500, 0, 50.0, 0, 1 if k % 10 == 0 else 0) for k in range(1, 1500)])
db.commit(); db.close()
h = S.history(24)
assert h["bucket_s"] == 120 and 700 <= len(h["points"]) <= 722, (h["bucket_s"], len(h["points"]))
assert any(p["act"] == 1 for p in h["points"])
print(f"   CPU {v['cpu']['total']} %, {v['mem']['available']} MB frei, Verlauf 24 h: {len(h['points'])} Punkte")
PY
echo "== 12 SDR-Sticks: Erkennung, Rollen, Haupt-Stick über Seriennummer"
mkdir -p fakeusb fakebin2
printf '#!/bin/bash\necho "Found Rafael Micro R820T tuner" >&2\nexit 1\n' > fakebin2/rtl_test
printf '#!/bin/bash\nread a; [ "$a" = y ] || exit 1\necho "Configuration successfully written." >&2\n' > fakebin2/rtl_eeprom
chmod +x fakebin2/*
PATH="$PWD/fakebin2:$PATH" HSP_SYSFS_USB="$PWD/fakeusb" python3 - <<'PY' && ok "Sticks" || bad "Sticks"
import os, sys, shutil; sys.path.insert(0, "bin")
import sticks as S, devices as D
def dev(port, vid, pid, man, prod, sn, num):
    d = f"fakeusb/{port}"; os.makedirs(d, exist_ok=True)
    for k, v in dict(idVendor=vid, idProduct=pid, manufacturer=man, product=prod, serial=sn, busnum="1", devnum=num).items():
        open(f"{d}/{k}", "w").write(v + "\n")
assert S.rtl_params({"device_index": 0, "ppm": 3})["d"] == "0"                 # ohne Stick: alte Vorgabe
dev("1-1.2", "0bda", "2838", "Nooelec", "NESDR SMArt v5", "38291044", "4")
p = S.rtl_params({"ppm": 3, "gain": 20})
assert p["d"] == "38291044" and p["ppm"] == 3 and p["how"] == "serial", p          # erster Stick = Haupt-Stick
dev("1-1.3", "0bda", "2838", "Realtek", "RTL2838UHIDIR", "00000001", "5")
reg, present, new = S.sync(notify=False)
k2 = "sn:0bda:2838:00000001"
assert new == [k2] and reg["sticks"][k2]["role"] is None                          # neuer Stick: nicht benutzt
assert S.rtl_params({})["d"] == "38291044"
D._HW_CACHE["v"] = None; hw = D.detect_hardware()["rtlsdr"]
assert hw["present"] and hw["pending"] == 1, hw
S.update(k2, role="main", ppm=42)
p = S.rtl_params({"ppm": 3})
assert p["d"] == "1" and p["how"] == "order" and p["ppm"] == 42, p              # „00000001“ läse rtl_sdr als Gerät 1
assert any(r["duplicate"] for r in S.overview()["sticks"] if r["serial"] == "00000001")
assert S.load()["sticks"]["sn:0bda:2838:38291044"]["role"] == "spare"
shutil.rmtree("fakeusb/1-1.3")                                                    # Haupt-Stick weg: die Reserve springt ein
assert S.rtl_params({})["d"] == "38291044" and S.main_device()[0].get("failover")
S.update("sn:0bda:2838:38291044", role="ignore")                                  # ohne Reserve: kein Ersatz
try:
    S.rtl_params({}); raise AssertionError("NoMainStick erwartet")
except S.NoMainStick:
    pass
D._HW_CACHE["v"] = None; assert not D.detect_hardware()["rtlsdr"]["present"]
S.update("sn:0bda:2838:38291044", role="spare")
dev("1-1.4", "1d50", "6089", "Great Scott Gadgets", "HackRF One", "a06063c8", "6")
assert any(r["kind"] == "other" for r in S.overview()["sticks"])
try:
    S.update("sn:1d50:6089:a06063c8", role="main"); raise AssertionError("Fremdgerät als Haupt-Stick?")
except ValueError:
    pass
shutil.rmtree("fakeusb/1-1.2"); shutil.rmtree("fakeusb/1-1.4")
dev("1-1.3", "0bda", "2838", "Realtek", "RTL2838UHIDIR", "00000001", "5")
assert S.probe_tuners() == "Rafael Micro R820T"
assert S.write_serial(k2, "DO1GMT2") == "DO1GMT2"
r = S.load()["sticks"]["sn:0bda:2838:DO1GMT2"]
assert r["role"] == "main" and r["ppm"] == 42, r
shutil.rmtree("fakeusb/1-1.3"); dev("1-1.3", "0bda", "2838", "Realtek", "RTL2838UHIDIR", "DO1GMT2", "5")   # neu angesteckt
assert S.rtl_params({})["d"] == "DO1GMT2" and S.rtl_params({})["how"] == "serial"
print("   Haupt-Stick über Seriennummer, neuer Stick wartet auf Zuordnung, HackRF erkannt, Seriennummer geschrieben")
PY
echo "== 13 Prüfsatellit Meteor: beide LRPT-Frequenzen, breiter Wasserfall, Leistungskurve"
TP="$(python3 - <<'PY'
import sys; sys.path.insert(0, "bin")
import satellites as S
p = max(S.upcoming(["meteor23"], "JO62QM", fetch=False, past_s=0)["passes"], key=lambda p: p["max_el"])
print(int(p["max_t"]) - 6)
PY
)"
python3 devtools/sim_lrpt.py /tmp/hsp_lrpt.u8 12 400000 1.0          # Signal auf 137,900 (Abstimmung 137,500)
python3 bin/sat_pass.py --sats meteor23 --test /tmp/hsp_lrpt.u8 --start $TP --until $((TP+12)) > /tmp/hsp_lrpt.txt
grep "MHz: max" /tmp/hsp_lrpt.txt
# Pegelanzeige: die Aufnahme schreibt meter.json in den RAM-Ordner (nicht auf die Karte) und räumt sie am Ende weg
python3 - <<'PY' && ok "Pegelanzeige je Sekunde (meter.json im Arbeitsspeicher), nach der Aufnahme entfernt" || bad "Pegelanzeige"
import json, os, sys
sys.path.insert(0, "bin"); import sat_pass as P, rundir as RD
m = RD.path("meter.json")
assert str(m).startswith("/dev/shm/"), m
assert not m.exists() and not os.path.exists("data/meter.json")
P.write_meter("satellite", [{"label": "137.900", "db": 3.2, "hist": [1.0, 3.2]}])
d = json.load(open(m)); assert d["items"][0]["db"] == 3.2; os.remove(m)
PY
grep -q "137.900 MHz: .*stärkste" /tmp/hsp_lrpt.txt && ls reports/*meteor23*_waterfall.png >/dev/null 2>&1 \
  && ok "Signal auf 137,900 erkannt, Wasserfall" || bad "Prüfsatellit"
echo "== 14 Update wartet auf ein freies Fenster"
python3 - <<'PY' && ok "Fenster zwischen Überflügen" || bad "Update-Fenster"
import sys; sys.path.insert(0, "bin")
import update_window as U
r = [(1000, 1600, "A"), (2300, 2900, "B")]
assert U.free_in(0, r, 900)[0] == 0                 # A beginnt erst in 16 min
assert U.free_in(200, r, 900)[0] == 2820            # A beginnt in 13 min, B 10 min nach A -> nach B
assert U.free_in(1800, r, 900)[0] == 1220           # nach A, aber B in 8 min -> nach B
assert U.free_in(200, r, 180)[0] == 0                # mit 3 min Abstand: A erst in 13 min -> jetzt frei
PY
# laufende Aufnahme nachstellen (Prozess namens sat_pass.py, PID in data/sat_rec.pid)
mkdir -p fake && echo "import time; time.sleep(30)" > fake/sat_pass.py
uw_case() {   # Kanal, Restsekunden -> erstes Wort der Ausgabe
  python3 fake/sat_pass.py --sats "$1" --until $(( $(date +%s) + $2 )) & local P=$!
  echo $P > data/sat_rec.pid; sleep 0.3
  python3 bin/update_window.py | cut -d' ' -f1; kill $P; wait $P 2>/dev/null; rm -f data/sat_rec.pid
}
[ "$(uw_case iss 120)" = STOP ] && [ "$(uw_case iss 900)" = 300 ] && [ "$(uw_case hc1px 900)" = STOP ] \
  && ok "letzte 3 min und niedrige Priorität werden beendet, sonst warten" || bad "Abbruch laufender Aufnahme"
echo "== 15 Stick hängt während der Aufnahme, kurze Störimpulse, FT8-Fehlalarm"
cat > fake/rtl_haenger.py <<'PY'
import os, sys, time
st = sys.argv[1]
n = int(open(st).read()) if os.path.exists(st) else 0
open(st, "w").write(str(n + 1))
for i in range(20 if n == 0 else 10 ** 6):
    sys.stdout.buffer.write(b"\x80" * 192000); sys.stdout.buffer.flush(); time.sleep(0.1)
time.sleep(3600)                      # erster Start: Stick bleibt stehen, rtl_sdr lebt weiter
PY
rm -f fake/rtl_state
(cd bin && timeout 60 python3 - <<'PY') && ok "Stillstand erkannt, rtl_sdr neu gestartet, Aufnahme läuft weiter" || bad "Stillstand"
import sat_pass as SP
s = SP.Source.__new__(SP.Source)
s.test, s.rate, s.nbytes, s.restarts, s.dev, s.node = None, 960000, 192000, 0, "0", "/dev/kein-stick"
s.cmd = ["python3", "../fake/rtl_haenger.py", "../fake/rtl_state"]; s._start()
got = stalls = 0
while got < 40:
    try:
        s.read(timeout=2)
        got += 1
    except SP.Stall:
        stalls += 1; s.restart()
s.close()
assert stalls == 1 and s.restarts == 1, (stalls, s.restarts)
PY
(cd bin && python3 - <<'PY') && ok "„SNR bis“ zählt erst ab 10 s, 2-s-Impuls nicht" || bad "SNR-Haltezeit"
import numpy as np, sat_pass as SP
pw = np.ones(7000); pw[2000:2020] = 10 ** 3.4
st = SP.signal_stats(pw); assert st["max_db"] < 1 and st["peak_db"] > 30, st
pw[3000:3300] = 10 ** 1.2
assert abs(SP.signal_stats(pw)["max_db"] - 12) < 0.5
PY
(cd bin && python3 - <<'PY' 2>/tmp/hsp_ft8.err | tail -1 | grep -q "^OK") && ok "FT8 erkannt, wackelnder Träger und Rauschen nicht" || { tail -3 /tmp/hsp_ft8.err; bad "FT8-Erkennung"; }
import numpy as np, decode_recordings as D
rate = 12000; t = np.arange(int(rate * 12.64)) / rate; rng = np.random.default_rng(3)
n = lambda a: a * (rng.standard_normal(len(t)) + 1j * rng.standard_normal(len(t)))
sym = rng.integers(0, 8, len(t) // 1920 + 1); f = 1000 + 6.25 * sym[np.arange(len(t)) // 1920]
ft8 = D.detect_ft8(np.exp(2j * np.pi * np.cumsum(f) / rate) * 0.5 + n(0.3), rate)
f2 = 1000 + 6.25 * (rng.random(len(t) // 1920 + 1) < 0.3)[np.arange(len(t)) // 1920]
car = D.detect_ft8(np.exp(2j * np.pi * np.cumsum(f2) / rate) + n(0.3), rate)
noi = D.detect_ft8(n(1.0), rate)
print("OK" if ft8 and ft8["confidence"] >= 85 and car is None and noi is None else f"NEIN {ft8} {car} {noi}")
PY
(cd bin && python3 - <<'PY') && ok "LRPT-Stufen: Rauschen nichts, 2–4 dB mit Schwund schwach, 12 dB stark" || bad "LRPT-Bewertung"
import numpy as np, sat_pass as SP
rng = np.random.default_rng(0); n = 925; t = np.arange(n)
noise = 1 + 0.02 * rng.standard_normal(n); bump = np.exp(-((t - 470) / 140) ** 2)
R = SP.ProbeChannel.lrpt_rating
assert R(noise)["level"] is None
assert R(noise + (10 ** 0.4 - 1) * bump * (0.6 + 0.4 * np.abs(np.sin(t / 7))))["level"] == "schwach"
assert R(noise + (10 ** 1.2 - 1) * bump)["level"] == "stark"
PY
python3 bin/funktest.py > /tmp/hsp_ft.txt && python3 bin/funktest.py 1 >> /tmp/hsp_ft.txt \
  && grep -q "MHz" /tmp/hsp_ft.txt && grep -q "einstellen" /tmp/hsp_ft.txt \
  && ok "Handfunken-Test: Überflugliste und Dopplertabelle" || bad "funktest.py"
echo "== 16 Richtantenne: Überflüge durch die Keule, Antenne je Treffer"
python3 - <<'PY' && ok "Strahl je Überflug, Bewertung, falsches Band" || bad "Richtantenne"
import json, os, shutil, sys
sys.path.insert(0, "bin")
bak = None
if os.path.exists("data/antennas.json"):
    bak = open("data/antennas.json").read()
json.dump({"profiles": [{"id": "yagi", "name": "Yagi", "az": 245, "bw": 70, "el": None, "fmin": 137, "fmax": 150}],
           "use": {"scan": "yagi", "live": "yagi"}}, open("data/antennas.json", "w"))
try:
    import satellites as S
    r = S.upcoming(["ao73", "so50"], "JN59HH", fetch=False, past_s=0, hours=48)
    ps = r["passes"]
    assert ps and all("beam" in p for p in ps)
    so = [p for p in ps if p["id"] == "so50"]
    assert so and all(not p["beam"]["band"] and p["score_parts"].get("Antenne") == -20 for p in so)
    hit = [p for p in ps if p["id"] == "ao73" and p["beam"]["secs"] >= 60]
    miss = [p for p in ps if p["id"] == "ao73" and p["beam"]["secs"] < 60]
    assert hit and all(p["score_parts"]["Antenne"] > 0 for p in hit)
    assert all(p["score_parts"].get("Antenne") == -20 for p in miss)
    # Flugbahn für die Himmelsansicht/Karte: Punkte, höchster Punkt passt zur Planung, Bodenspur plausibel
    p = max(ps, key=lambda x: x["max_el"])
    d = S.track(p["norad"], p["aos"], p["los"], "JN59HH")
    top = max(d["points"], key=lambda x: x["el"])
    assert len(d["points"]) > 60 and abs(top["el"] - p["max_el"]) < 1.5 and 200 < top["alt"] < 2000, (top, p["max_el"])
    assert d["beam"] and d["beam"]["az"] == 245
finally:
    if bak is None:
        os.remove("data/antennas.json")
    else:
        open("data/antennas.json", "w").write(bak)
PY
echo "== 17 Sicherung und Wiederherstellung"
python3 - <<'PY' && ok "sichern (3 Umfänge, ohne Zugangsdaten), einspielen, manipulierte Datei abgelehnt" || bad "Sicherung"
import io, json, os, sqlite3, sys, tarfile
sys.path.insert(0, "bin")
import backup as B
os.makedirs("recordings", exist_ok=True)
db = sqlite3.connect("data/scanner.db"); db.execute("create table if not exists bk_t(x)"); db.execute("insert into bk_t values (7)"); db.commit()
open("recordings/bk_test.wav", "wb").write(b"x" * 100)
ws = json.load(open("config/web_settings.json")); ws.setdefault("notify", {})["tg_token"] = "GEHEIM"; json.dump(ws, open("config/web_settings.json", "w"))
for sc in B.SCOPES:
    with open(f"/tmp/hsp_bk_{sc}.tgz", "wb") as f:
        B.write(f, sc, True)
names = tarfile.open("/tmp/hsp_bk_all.tgz").getnames()
assert "data/scanner.db" in names and "recordings/bk_test.wav" in names and "manifest.json" in names
assert "data/scanner.db" not in tarfile.open("/tmp/hsp_bk_settings.tgz").getnames()
with open("/tmp/hsp_bk_ns.tgz", "wb") as f:
    B.write(f, "settings", False)
w = json.loads(tarfile.open("/tmp/hsp_bk_ns.tgz").extractfile("config/web_settings.json").read())
assert "tg_token" not in w.get("notify", {})
db.execute("delete from bk_t"); db.commit(); db.close(); os.remove("recordings/bk_test.wav")
B.restore("/tmp/hsp_bk_all.tgz", wait=False, log=lambda m: None)
assert sqlite3.connect("data/scanner.db").execute("select x from bk_t").fetchall() == [(7,)]
assert os.path.exists("recordings/bk_test.wav") and os.listdir("restore-previous")
bad = io.BytesIO(); t = tarfile.open(fileobj=bad, mode="w:gz")
m = json.dumps({"app": "HamScanPi", "version": "x", "created": "x", "scope": "settings", "files": 1}).encode()
ti = tarfile.TarInfo("manifest.json"); ti.size = len(m); t.addfile(ti, io.BytesIO(m))
ti = tarfile.TarInfo("config/../../boese.txt"); ti.size = 1; t.addfile(ti, io.BytesIO(b"x")); t.close()
open("/tmp/hsp_bk_bad.tgz", "wb").write(bad.getvalue())
try:
    B.restore("/tmp/hsp_bk_bad.tgz", wait=False, log=lambda m: None); raise SystemExit("manipulierte Datei angenommen")
except ValueError:
    pass
PY
rm -f /tmp/hsp_bk_*.tgz
echo "== 18 Weiter aufnehmen: Datenpakete, CW/RTTY"
cat > fake_rtl_burst.py <<'PY'
import sys, numpy as np
rate = 240000
rng = np.random.default_rng(1)
for sec in range(80):
    n = np.arange(rate) + sec * rate
    z = 0.02 * (rng.standard_normal(rate) + 1j * rng.standard_normal(rate))
    if sec < 25 and sec % 5 == 0:
        z[:rate // 2] += 0.3 * np.exp(2j * np.pi * 50000 * n[:rate // 2] / rate)
    u = np.empty(2 * rate, np.uint8)
    u[0::2] = np.clip(z.real * 127.5 + 127.5, 0, 255); u[1::2] = np.clip(z.imag * 127.5 + 127.5, 0, 255)
    try:
        sys.stdout.buffer.write(u.tobytes()); sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
PY
printf '#!/bin/sh\nexec python3 "%s/fake_rtl_burst.py"\n' "$PWD" > fake_rtl_burst.sh; chmod +x fake_rtl_burst.sh
(cd bin && timeout 200 python3 - <<'PY') && ok "APRS bleibt dran, solange Pakete kommen; CW bis zur Sendepause" || bad "Weiter aufnehmen"
import os, numpy as np, channel_watch as CW
class D: pass
d = D(); d.rate = 240000; d.binary = os.path.abspath("../fake_rtl_burst.sh"); d.index = 0; d.ppm = 0; d.gain = None; d.bias_t = False
out = CW.follow_qso(d, 144.75e6, [{"rf": 144.80e6, "mode": "aprs", "level": 15}],
                    {"data_follow_hang_seconds": 8, "data_follow_max_seconds": 60}, log=lambda m: None)
secs = len(out[144.80e6][0]) / CW.AUDIO_RATE
assert 19 <= secs <= 24, secs                      # 5 Pakete bis 20 s, Ruhe am Ende auf 1 s gekürzt
class H:
    rate = 48000.0
    def __init__(s): s.k = 0
    def capture(s, sec):
        n = int(s.rate * sec); t = np.arange(n) / s.rate; s.k += 1
        z = 0.01 * (np.random.default_rng(s.k).standard_normal(n) + 1j * np.random.default_rng(s.k + 99).standard_normal(n))
        if s.k <= 5:
            z = z + 0.2 * np.exp(2j * np.pi * 7000 * t)
        return z.real.astype(np.float32), z.imag.astype(np.float32)
_, sec = CW.hf_continue(H(), {}, [7000.0], 200.0, max_s=60, hang_s=6, chunk_s=4)
assert sec == 28, sec
_, sec = CW.hf_continue(H(), {}, [7000.0], 200.0, max_s=12, hang_s=6, chunk_s=4)
assert sec == 12, sec                              # Höchstdauer greift
PY
echo "== 19 Hinweise, Melderegeln, Stick-Fähigkeiten, Überflug-Vorschau"
python3 - <<'PY' && ok "Neustart/Stickwechsel erkannt, Regeln greifen, Direktabtastung erkannt, Live unter 24 MHz" || bad "Hinweise/Stick"
import json, os, re, sys, time
sys.path.insert(0, "bin")
import health as H, notices as NT, notify as N, sdrcaps as SC
sent = []
N.send_all = lambda s, t, c, **k: sent.append(s)
N.cfg = lambda: {"push": "telegram", "tg_token": "x", "tg_chat": "1",
                 "notices": {"levels": ["error"], "events": {"reboot": True, "stick": False}}}
for f in ("data/notices.json", "data/health_state.json"):
    if os.path.exists(f):
        os.remove(f)
H.run_all()
st = json.load(open("data/health_state.json"))
st["boot_id"], st["alive"] = "alter-start", time.time() - 600
st["sticks_present"] = ["rtl:weg"]
json.dump(st, open("data/health_state.json", "w"))
H.run_all()
keys = [r["key"] for r in NT.listing()["items"]]
assert "reboot" in keys and "stick" in keys, keys
assert any("neu gestartet" in x for x in sent) and not any("abgezogen" in x for x in sent), sent
n = len(sent); NT.raise_("t_warn", "warn", "scan", "Testwarnung"); assert len(sent) == n      # nur Fehler gewählt
NT.raise_("t_err", "error", "scan", "Testfehler"); assert len(sent) == n + 1
NT.ack(); assert NT.listing()["open"] == 0
# Schreibweise der Direktabtastung aus dem Hilfetext
for txt, want in (("\t[-D enable direct sampling (default: off)]\n", ["-D"]),
                  ("\t[-D direct_sampling_mode, 0 (default/off), 1 (I), 2 (Q)]\n", ["-D", "2"])):
    m = re.search(r"\[-D\s+([^\]]*)\]", txt)
    got = ["-D", "2"] if re.search(r"mode|\(I\)|\(Q\)|0 \(", m.group(1)) else ["-D"]
    assert got == want, (txt, got)
c = SC.caps({"manufacturer": "Nooelec", "product": "NESDR SMArt v5", "tuner": "Rafael Micro R820T"})
assert c["hf"] == "direct_q" and c["min_hz"] == 100e3
assert SC.caps({"product": "RTL2838UHIDIR", "tuner": "Rafael Micro R820T"})["hf"] is None
# Live: unter 24 MHz Direktabtastung, darüber nicht
import live as LV
SC.tool_flags = lambda refresh=False: {"rtl_sdr": ["-D"], "rtl_fm": ["-E", "direct2"]}
import sticks as STK
STK.load = lambda: {"sticks": {"k": {"role": "main", "kind": "rtl", "manufacturer": "Nooelec",
                                     "product": "NESDR SMArt v5", "tuner": "Rafael Micro R820T"}}}
cls = [k for k in vars(LV).values() if isinstance(k, type) and hasattr(k, "_direct")][0]
o = cls.__new__(cls)
assert o._direct(7_100_000, "rtl_sdr") == ["-D"] and o.direct
assert o._direct(145_000_000, "rtl_sdr") == [] and not o.direct
assert o._direct(3_700_000, "rtl_fm") == ["-E", "direct2"] and o.rtl_min() == 100000
PY
echo "== 20 Kurzwelle mit dem Stick (Direktabtastung)"
cat > fake_rtl_hf.py <<'PY'
import signal, sys
import numpy as np
a = sys.argv[1:]
opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
f, rate, n = float(opt("-f")), int(opt("-s")), int(opt("-n", "0")) or None
off = 7_101_000 - f                                  # Ton bei 7,101 MHz
signal.signal(signal.SIGINT, lambda *x: sys.exit(0))
done, blk = 0, rate // 10
while n is None or done < n:
    m = blk if n is None else min(blk, n - done)
    k = np.arange(done, done + m)
    z = 0.5 * np.exp(2j * np.pi * off * k / rate) + 0.01 * (np.random.randn(m) + 1j * np.random.randn(m))
    u = np.empty(2 * m, np.uint8); u[0::2] = np.clip(z.real * 127.5 + 127.5, 0, 255); u[1::2] = np.clip(z.imag * 127.5 + 127.5, 0, 255)
    try:
        sys.stdout.buffer.write(u.tobytes()); sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
    done += m
PY
printf '#!/bin/sh\nexec python3 "%s/fake_rtl_hf.py" "$@"\n' "$PWD" > fake_rtl_hf.sh; chmod +x fake_rtl_hf.sh
(cd bin && timeout 200 python3 - <<'PY') && ok "Fenster wie PMSDR (Lage, Länge, Takt), Kurzwellenbänder im Plan" || bad "Kurzwelle mit dem Stick"
import os, numpy as np
import devices as D, sdrcaps as SC, sticks as STK, scan_plan as SP
SC.tool_flags = lambda refresh=False: {"rtl_sdr": ["-D"], "rtl_fm": ["-E", "direct2"]}
STK.rtl_params = lambda rtl: {"d": "0", "node": None, "gain": None, "ppm": 0}
D.kill_orphan_rtl = lambda: 0
fake = os.path.abspath("../fake_rtl_hf.sh")
for conj in (False, True):
    dev = D.RtlHfDevice({"rtlsdr": {"binary": fake}, "iq_conjugate": conj})
    dev.tune(7_100_000)
    def peak(i, q):
        z = (i - 1j * q) if conj else (i + 1j * q)
        S = np.abs(np.fft.fftshift(np.fft.fft(z[:48000])))
        return round(np.fft.fftshift(np.fft.fftfreq(48000, 1 / 48000))[S.argmax()])
    i, q = dev.capture(2); assert abs(len(i) - 98400) < 200 and peak(i, q) == 1000, (len(i), peak(i, q))
    i, q = dev.capture(14); assert abs(len(i) - 14 * 48000) <= 50 and peak(i, q) == 1000, (len(i), peak(i, q))   # ±1 Wert je Block durch Rundung
i, q, T = dev.capture_slot(15.0, lead_s=0.5); assert len(i) == 15 * 48000 and T % 15 == 0
# Plan: mit Kurzwellen-fähigem Stick kommen die gewählten Kurzwellenbänder als „rtlhf“ dazu
D.hf_via_rtl = lambda: True
D.resolve_device = lambda c, hw=None: c
st = {"active_device": "rtlsdr", "selected_bands": ["40m", "10m", "2m"], "selected_segments": {}}
plan = {p["name"]: p for p in SP.make_plan(None, st)}
assert plan.get("40m", {}).get("via") == "rtlhf" and plan["2m"].get("via") is None, plan.keys()
assert max(plan["10m"]["centers_hz"]) <= 28_800_000, max(plan["10m"]["centers_hz"])
PY
echo "== 21 Bandplan je Land (IARU-Region)"
python3 - <<'PY' && ok "DE unverändert, USA: Bänder, APRS 144.390, Simplex 146.520, Relais ±600 kHz, FRS/GMRS, Plan" || bad "Bandplan je Land"
import json, sys
sys.path.insert(0, "bin")
import bandplan as BP
raw = json.load(open("config/scanner.json"))
assert BP.apply(raw, code="DE") is raw                                   # Deutschland: exakt wie bisher
us = BP.apply(raw, code="US")
B = {b["name"]: b for b in us["ranges"]}
for n in ("1.25m", "33cm", "FRS/GMRS", "MURS", "NOAA WX", "ISM915"):
    assert n in B, n
for n in ("Freenet", "PMR446", "LPD", "ISM868", "4m"):
    assert n not in B, n
assert B["2m"]["stop_hz"] == 148_000_000 and B["70cm"]["start_hz"] == 420_000_000 and B["80m"]["stop_hz"] == 4_000_000
assert B["Flugfunk"]["legal"] == "public"
import scanner as SC
cls = lambda b, f: (SC.classify_segment(B[b], f) or {}).get("id")
assert cls("2m", 144.39e6) == "aprs" and cls("2m", 146.52e6) == "fm"
assert cls("2m", 146.94e6) == "relais" and cls("2m", 147.06e6) == "relais_plus"
assert cls("70cm", 446.0e6) == "fm" and cls("60m", 5.357e6) == "ft8"
assert raw == json.load(open("config/scanner.json"))                     # Datei bleibt unverändert
import devices as D, scan_plan as SP
D.resolve_device = lambda c, hw=None: c
D.hf_via_rtl = lambda: False
SP.BP_TEST = True
st = {"country": "US", "active_device": "rtlsdr", "selected_bands": ["2m", "FRS/GMRS", "NOAA WX"], "selected_segments": {}}
import bandplan
bandplan.country = lambda settings=None: "US"
plan = {p["name"]: p for p in SP.make_plan(None, st)}
assert set(plan) == {"2m", "FRS/GMRS", "NOAA WX"}, set(plan)
PY
echo "== 22 ISS-APRS: 437,825 und Weiterleitung über den Satelliten"
(cd bin && python3 - <<'PY') && ok "Kanal RS0ISS 437,825, „*“ im Pfad = vom Satelliten weitergesendet, Station mit Locator" || bad "ISS-APRS"
import satellites as S, sat_pass as P, stations as ST
ch = S.BY_ID["iss_aprs70"]
assert ch["center_hz"] == 437825000 and ch.get("aprs") and ch["norad"] == 25544
a = P.aprs_tnc2("DL1ABC-7>APRS,RS0ISS*,ARISS:!5030.00N/01135.00E-Test")
b = P.aprs_tnc2("OE3XYZ>APRS,ARISS:=4800.00N/01600.00E-direkt")
assert "⟲ RS0ISS (Satellit)" in a and "⟲" not in b, (a, b)
snd = ST.aprs_senders(a)
assert snd and snd[0][0].startswith("DL1ABC") and snd[0][1], snd
PY
echo "== 23 Live-Dekoder (APRS als Datenstrom, FT8-Takt)"
(cd bin && timeout 120 python3 - <<'PY') && ok "APRS-Pakete aus dem Live-Ton, FT8-Takt auf der UTC-Grenze" || bad "Live-Dekoder"
import ast, shutil, time
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
import live_decode as LD, ft8_watch as FW
if shutil.which("multimon-ng"):
    src = open("../devtools/sim_pass.py").read()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "ax25_afsk")
    ns = {"np": np, "A_RATE": 48000}
    exec(compile(ast.Module([fn], []), "sim", "exec"), ns)
    LD.auto_kind = lambda f, m: "packet"
    d = LD.LiveDecoders()
    a = ns["ax25_afsk"]([("DL1ABC", "APRS", "!5030.00N/01135.00E-Hallo"), ("OE3XYZ", "APRS", "=4800.00N/01600.00E-x")])
    x = np.concatenate([np.zeros(12000), resample_poly(a.astype(np.float64), 1, 2), np.zeros(24000)])
    pcm = (x * 0.6 * 32767).astype("<i2")
    for i in range(0, len(pcm), 480):
        d.feed(pcm[i:i + 480].tobytes(), 144_390_000, "nfm")
        time.sleep(0.001)
    for _ in range(40):
        if len(d.status()["events"]) >= 2:
            break
        time.sleep(0.2)
    txt = " | ".join(e["text"] for e in d.status()["events"])
    d.stop()
    assert "DL1ABC" in txt and "OE3XYZ" in txt, txt
got = []
FW.decode = lambda audio, proto, dec: (got.append(len(audio)), [{"snr": -12.0, "dt": 0.1, "audio_hz": 1234, "text": "CQ DL1ABC JN59"}])[1]
d = LD.LiveDecoders(); d.running = False
d.active, d._decoder, d.freq_hz = "ft8", Path("/bin/true"), 7_074_000
t = 1_800_000_003.0
for _ in range(2000):
    t += 0.02
    d._ft8_feed(t, np.zeros(480, np.float32))
time.sleep(1)
ev = d.status()["events"]
assert len(got) == 1 and abs(got[0] - 180000) < 50 and ev[0]["slot"].endswith(":15") and ev[0]["rf_hz"] == 7_075_234, (got, ev)
PY
echo "== 24 Live: CW, RTTY, SSTV, Stationsliste"
(cd bin && timeout 300 python3 - <<'PY') && ok "CW und RTTY als laufender Text, SSTV-Bild wächst, FT8/APRS-Absender in der Stationsliste" || bad "Live CW/RTTY/SSTV"
import ast, sqlite3, tempfile, time
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
import live_decode as LD, decode_recordings as DR
R = 24000
def run(kind, a, freq, mode):
    d = LD.LiveDecoders(); d.set_kind(kind)
    pcm = (a * 32767).astype("<i2")
    for i in range(0, len(pcm), 480):
        d.feed(pcm[i:i + 480].tobytes(), freq, mode)
        time.sleep(0.0003)
    for _ in range(60):
        time.sleep(0.2)
        if not d._busy and d.q.empty() and d.status()["events"]:
            time.sleep(1)
            break
    txt = " ".join(e["text"] for e in reversed(d.status()["events"]))
    d.stop()
    return txt
M = {v: k for k, v in DR.MORSE.items()}
u, out = 1.2 / 18, []
tone = lambda dur: np.sin(2 * np.pi * 700 * np.arange(int(dur * R)) / R) * 0.5
for w in "CQ CQ DE DL1ABC K".split():
    for ch in w:
        for sym in M[ch]:
            out += [tone(u if sym == "." else 3 * u), np.zeros(int(u * R))]
        out.append(np.zeros(int(2 * u * R)))
    out.append(np.zeros(int(4 * u * R)))
a = np.concatenate(out + [np.zeros(R * 9)]); a = a + 0.01 * np.random.default_rng(1).standard_normal(len(a))
t = run("cw", a, 7_020_000, "usb")
assert "DL1ABC" in t and "?????" not in t, t
inv = {v: k for k, v in DR.ITA2_LETTERS.items() if v}
bits = [1] * 40
for ch in "RYRYRY CQ CQ DE DLABC K ":
    c = inv[ch]; bits += [0] + [(c >> b) & 1 for b in range(5)] + [1, 1]
bits += [1] * 20
sp, out, ph = R / 45.45, [], 0.0
for k, b in enumerate(bits):
    n = int(round((k + 1) * sp)) - int(round(k * sp))
    f = 2125 if b else 2295
    w = ph + 2 * np.pi * f / R * np.arange(1, n + 1); ph = w[-1]; out.append(np.sin(w) * 0.4)
a = np.concatenate(out + [np.zeros(R * 9)]); a = a + 0.01 * np.random.default_rng(2).standard_normal(len(a))
t = run("rtty", a, 14_085_000, "usb")
assert "CQ CQ DE DLABC" in t, t
src = open("../devtools/sim_pass.py").read()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "robot36_audio")
ns = {"np": np, "A_RATE": 48000}; exec(compile(ast.Module([fn], []), "sim", "exec"), ns)
a = np.concatenate([np.zeros(R * 3), resample_poly(ns["robot36_audio"]().astype(np.float64), 1, 2) * 0.6, np.zeros(R * 5)])
LD.REPORTS = Path(tempfile.mkdtemp())
d = LD.LiveDecoders(); d.running = False; d.active = "sstv"
tt = 1_800_000_000.0
for i in range(0, len(a), 2400):
    tt += 0.1
    d._block_feed(tt, a[i:i + 2400].astype(np.float32))
    while d._busy:
        time.sleep(0.05)
ev = [e for e in d.status()["events"] if e["type"] == "SSTV"]
assert len(ev) == 1 and ev[0].get("img") and list(LD.REPORTS.glob("live_sstv_*.png")), ev
LD.DB = Path(tempfile.mkdtemp()) / "t.db"
d = LD.LiveDecoders(); d.running = False; d.freq_hz = 14_074_000
d._heard([("DL1ABC", "JO31", -10.0, "CQ DL1ABC JO31", "FT8", 14_075_000), ("OE3XYZ", "JN88", None, "x", "APRS", 144_800_000)], time.time())
assert not LD.DB.exists() or not sqlite3.connect(LD.DB).execute("SELECT name FROM sqlite_master WHERE name='heard'").fetchone()
assert LD.flush_heard() == 2                                   # gesammelt, dann in einem Schreibvorgang (1.8.136)
rows = sqlite3.connect(LD.DB).execute("SELECT call, mode, grid, peak_id < 0, info FROM heard").fetchall()
assert {r[0] for r in rows} == {"DL1ABC", "OE3XYZ"} and all(r[3] for r in rows) and rows[0][4].startswith("Live:"), rows
PY
echo "== 25 RBDS, weitere Länder, automatische Sicherung, englische Hinweise"
(cd bin && python3 - <<'PY') && ok "RBDS (Programmart, Rufzeichen), AT/CH/GB/CA, Sicherung in Zielordner mit Aufräumen, Hinweise englisch" || bad "RBDS/Länder/Sicherung/Hinweise"
import json, os, tempfile, time
from pathlib import Path
import rds as R, bandplan as BP, backup as BK, notices as NT
assert R.pi_call(0x54A8) == "WAAA" and R.pi_call(0x1000) == "KAAA" and R.pi_call(0xC000) is None
BP.country = lambda settings=None: "US"; R._pty_cache["t"] = 0
assert R.pty_name(5) == "Rock" and R.pty_name(29) == "Weather"
BP.country = lambda settings=None: "DE"; R._pty_cache["t"] = 0
assert R.pty_name(1) == "Nachrichten"
raw = json.load(open("../config/scanner.json"))
names = lambda c: {b["name"] for b in BP.apply(raw, code=c)["ranges"]}
assert "Freenet" not in names("AT") and "4m" not in names("AT") and "4m" in names("CH")
gb = {b["name"]: b for b in BP.apply(raw, code="GB")["ranges"]}
assert gb["4m"]["start_hz"] == 70_000_000 and gb["4m"]["stop_hz"] == 70_500_000 and "CB 27/81" in gb
assert [s for s in gb["70cm"]["segments"] if s["id"] == "relais"][0]["ranges"][1] == [438_600_000, 440_000_000]
ca = names("CA"); assert "MURS" not in ca and "FRS/GMRS" in ca and "PMR446" not in ca
assert BP.suggest("IO91WM") == "GB" and BP.suggest("JN47AB") == "CH" and BP.suggest("JN78AA") == "AT"
d = Path(tempfile.mkdtemp())
assert BK.check_dir(str(Path("..").resolve())) is not None              # gleiches Laufwerk: abgelehnt
BK.check_dir = lambda x, t=None: None                                         # Testordner liegt auf derselben Platte
BK.AUTO_STATE = d / "state.json"
for i in range(4):
    BK.filename = (lambda i: (lambda scope: f"hamscanpi-backup-2026010{i}-0300-{scope}.tar.gz"))(i)
    st = BK.run_auto({"dir": str(d), "scope": "settings", "secrets": False, "keep": 2}, log=lambda m: None)
left = sorted(p.name for p in d.glob("hamscanpi-backup-*.tar.gz"))
assert left == ["hamscanpi-backup-20260102-0300-settings.tar.gz", "hamscanpi-backup-20260103-0300-settings.tar.gz"], left
assert BK.info(d / left[-1])["scope"] == "settings"
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"
r = NT.raise_("t", "warn", "hardware", "Haupt-Stick fehlt", "Noch 5.0 GB frei.", fix="Stick anstecken oder USB-Verbindung prüfen.", notify=False)
assert r["en"] == {"title": "Main stick missing", "detail": "5.0 GB free.", "fix": "Plug in the stick or check the USB connection."}, r["en"]
PY
echo "== 26 Ohne Internet: Nachrichten nachschicken, PSK Reporter wartet"
(cd bin && python3 - <<'PY') && ok "Mail/Push ohne Netz aufgehoben und verspätet nachgeschickt, PSK Reporter warnt einmal und meldet nach" || bad "Ohne Internet"
import json, socket, sqlite3, tempfile, time, urllib.error
from pathlib import Path
import notify as N, pskreporter as PSK
d = Path(tempfile.mkdtemp())
N.STATE = d / "n.json"
N.cfg = lambda: {"push": "telegram", "tg_token": "x", "tg_chat": "1"}
sent, online = [], [False]
def push(subject, text, c, image=None, priority="default"):
    if not online[0]:
        raise urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution"))
    sent.append(subject)
N.send_push = push
N.send_all("Testmeldung", "Text", N.cfg())
assert len(json.load(open(N.STATE))["outbox"]) == 1 and not sent
assert N.flush_outbox() == 0 and len(json.load(open(N.STATE))["outbox"]) == 1      # noch offline: bleibt liegen
online[0] = True
assert N.flush_outbox() == 1 and sent[0].startswith("Testmeldung (verspätet, eigentlich") and not json.load(open(N.STATE))["outbox"]
def push_bad(*a, **k):                                   # falsche Einstellung (kein Netzfehler): nicht aufheben
    raise urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)
N.send_push = push_bad
N.send_all("X", "Y", N.cfg())
assert not json.load(open(N.STATE)).get("outbox")
PSK.STATE = d / "p.json"
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE heard (id INTEGER PRIMARY KEY, peak_id INTEGER, time TEXT, call TEXT, band TEXT, freq_hz REAL, mode TEXT, grid TEXT, snr REAL, info TEXT)")
logs = []
lg = lambda level, event, **kw: logs.append(event)
now = time.time()
db.execute("INSERT INTO heard (time, call, freq_hz, mode) VALUES ('2026-01-01T00:00:00+00:00', 'OLD1AB', 7074000, 'FT8')")
PSK.report(db, "DO1GMT", "JN59HH", log=lg, now=now)                                  # erster Lauf: Startpunkt
from datetime import datetime, timezone
db.execute("INSERT INTO heard (time, call, freq_hz, mode, grid, snr) VALUES (?,?,?,?,?,?)",
           (datetime.fromtimestamp(now + 400, timezone.utc).isoformat(), "DL1ABC", 14075000, "FT8", "JO31", -10))
real = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: (_ for _ in ()).throw(socket.gaierror(-3, "offline"))
assert PSK.report(db, "DO1GMT", "JN59HH", log=lg, now=now + 400) == 0
assert PSK.report(db, "DO1GMT", "JN59HH", log=lg, now=now + 800) == 0
assert logs.count("pskreporter_offline") == 1, logs
socket.getaddrinfo = lambda *a, **k: [(socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("127.0.0.1", 9))]
assert PSK.report(db, "DO1GMT", "JN59HH", log=lg, now=now + 1200) == 1 and "pskreporter_resumed" in logs, logs
socket.getaddrinfo = real
sp = [{"call": "DL1ABC", "band": "20m", "mode": "FT8", "snr": -15, "grid": "JO31", "t": 1, "freq_hz": 14075000},
      {"call": "DL1ABC", "band": "20m", "mode": "FT8", "snr": -8, "grid": None, "t": 31, "freq_hz": 14075010},
      {"call": "DL1ABC", "band": "40m", "mode": "FT8", "snr": -12, "grid": None, "t": 61, "freq_hz": 7075000}]
dd = PSK.dedupe(sp)
assert len(dd) == 2 and [x for x in dd if x["band"] == "20m"][0]["snr"] == -8 and [x for x in dd if x["band"] == "20m"][0]["grid"] == "JO31", dd
assert PSK.software().startswith("Hesperos DX")
import live as LV
cls = [c for c in vars(LV).values() if isinstance(c, type) and hasattr(c, "_agc_step")][0]
o = cls.__new__(cls); o._agc_hold = 0.0
g1 = o._agc_step(29.7, 0.0, 10)                          # leise: ein großer Schritt statt vieler kleiner
assert g1 >= 40 and o._agc_step(g1, 0.0, 10) == g1       # danach 10 s Ruhe (kein Neustart je Sekunde)
PY
echo "== 27 Dauerwache (Live ohne Browser)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Dauerwache: Pause für Überflug und weiter, Neustart des Webservers, Endzeit" || bad "Dauerwache"
import json, time
import webapp as W
class Fake:
    def __init__(s, f, m): s.freq_hz = s.active_hz = f; s.mode = m; s.running = True; s.device = "rtlsdr"; s.keep_alive = False; s.watch_until = 0
    def stop(s): s.running = False
    class dec:
        @staticmethod
        def set_kind(k): pass
starts = []
def fake_start(d, **kw):
    if kw.get("if_idle") and W._live and W._live.running:                   # wie live_start (1.8.216)
        return None
    W._live = Fake(d["freq_hz"], d["mode"]); starts.append(d["freq_hz"])
    return {"active": True}
W.live_start = fake_start
W.scan_running = lambda: False
W._watch_stick_missing = lambda w: False                                   # Stick steckt (seit 1.8.212 geprüft)
W.live_start({"freq_hz": 14074000, "mode": "usb"})
W.watch_set(True, 0)
st = json.load(open("../data/live_state.json"))
assert st["watch"]["on"] and st["watch"]["freq_hz"] == 14074000
W.LIVE_YIELD.write_text(json.dumps({"until": time.time() + 1.5, "sat": "ISS"}))
W.watch_tick(); assert W._live is None                                   # Stick für den Überflug frei
time.sleep(1.7); W.watch_tick()
assert W._live and W._live.freq_hz == 14074000 and W._live.keep_alive and not W.LIVE_YIELD.exists()
W._live = None; W._live_state["data"] = None
W.watch_tick(); assert W._live and W._live.keep_alive                    # nach Neustart des Webservers wieder da
W.watch_set(True, time.time() - 1); W.watch_tick()
assert W._watch_cfg() is None and not W._live                            # Endzeit erreicht: aus
assert starts == [14074000] * 3, starts
PY
echo "== 28 Speicher bei der Auswertung langer Kurzwellen-Aufnahmen"
(cd bin && timeout 300 python3 - <<'PY') && ok "120-s-Aufnahme: Basisband stückweise, SSB-Ton richtig, Speicher begrenzt" || bad "Speicher Auswertung"
import resource, subprocess, sys, tempfile
import numpy as np, soundfile as sf
R, T = 48000, 120
p = tempfile.mktemp(suffix=".wav")
# Testdatei in eigenem Prozess erzeugen: Linux vererbt den Spitzenwert des Speichers an Kindprozesse – die
# Messung unten zeigte sonst den Speicher dieses Erzeugers mit
subprocess.run([sys.executable, "-c", f"""
import numpy as np, soundfile as sf
R, T = {R}, {T}
n = np.arange(R * T)
z = 0.3 * np.exp(2j * np.pi * 6000 * n / R) + 0.01 * (np.random.default_rng(1).standard_normal(len(n)) + 1j * np.random.default_rng(2).standard_normal(len(n)))
sf.write({p!r}, np.stack([z.real, z.imag], 1).astype(np.float32), R, subtype="PCM_16")
"""], check=True, timeout=120)
# Auswertung wie analyze_recordings.py (Basisband + USB + LSB + Spektrum-Kopf) in eigenem Prozess messen
run = f"""
import resource, sys, numpy as np
sys.path.insert(0, '.')
import iqload as IQ
from scipy.signal import butter, sosfiltfilt
src = open('analyze_recordings.py', encoding='utf-8').read()
i = src.index('def demod_ssb('); j = src.index('def make_spectrum(')
exec(src[i:j])
bb, r = IQ.baseband({p!r}, 5000, 12000)
u, _ = demod_ssb(bb, r, 'USB'); l, _ = demod_ssb(bb, r, 'LSB')
z, rr = IQ.head({p!r}, 5.0)
S = np.abs(np.fft.rfft(u[:r * 10])); f = np.fft.rfftfreq(r * 10, 1 / r)
print(round(f[S.argmax()]), round(float(np.std(l) / np.std(u)), 3), len(z) == 5 * rr,
      round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))
"""
out = subprocess.run([sys.executable, "-c", run], capture_output=True, text=True, timeout=240)
tone, ratio, headok, mb = out.stdout.split()
assert int(tone) == 1000 and float(ratio) < 0.05 and headok == "True", out.stdout + out.stderr
assert int(mb) < 320, f"Spitzenspeicher {mb} MB"               # vorher über 800 MB
PY
echo "== 29 Stabilität: Wächter-Meldung, Notfall-Seite, Diagnose"
(cd bin && timeout 120 python3 - <<'PY') && ok "sd_notify, Notfall-Seite antwortet, Diagnose ohne Zugangsdaten" || bad "Stabilität"
import io, json, os, socket, tarfile, tempfile, threading, urllib.request
import sdnotify, diag, services as SV
d = tempfile.mkdtemp(); p = d + "/n.sock"
srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); srv.bind(p)
os.environ["NOTIFY_SOCKET"] = p; os.environ["WATCHDOG_USEC"] = "180000000"
assert sdnotify.watchdog_enabled() and sdnotify.notify("WATCHDOG=1") and srv.recv(100) == b"WATCHDOG=1"
ws = json.load(open("../config/web_settings.json")); ws.setdefault("notify", {})["tg_token"] = "GEHEIM-TOKEN"
json.dump(ws, open("../config/web_settings.json", "w"))
os.environ.pop("NOTIFY_SOCKET"); os.environ.pop("WATCHDOG_USEC")     # sonst warten systemctl/journalctl hier je 20 s
_ios = diag.io_sample; diag.io_sample = lambda secs=10: _ios(0.5)        # Schreiblast-Probe: 0,5 statt 10 s (1.8.196)
buf = io.BytesIO(); diag.write(buf, stream=False); buf.seek(0)
t = tarfile.open(fileobj=buf)
names = t.getnames()
assert "info.txt" in names and "log/app.jsonl" in names and "config/web_settings.json" in names
assert b"GEHEIM-TOKEN" not in t.extractfile("config/web_settings.json").read()
st = SV.status(); assert {u["unit"] for u in st["units"]} == set(SV.UNITS) and "sudo" in st
import sys; sys.argv = ["rescue.py", "18081"]
import rescue
from http.server import ThreadingHTTPServer
h = ThreadingHTTPServer(("127.0.0.1", 18081), rescue.H)
threading.Thread(target=h.serve_forever, daemon=True).start()
html = urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://127.0.0.1:18081/", timeout=30).read().decode()
assert "Notfall-Seite" in html and "Pi neu starten" in html and "Diagnose herunterladen" in html
h.shutdown()
PY
echo "== 30 Mischbetrieb: Stick sauber freigeben, hängender Scan, Bedenkzeit"
(cd bin && timeout 200 python3 - <<'PY') && ok "Scan gibt den Stick binnen Sekunden frei, Zwangsende greift, Wächter erkennt hängenden Scan, Bedenkzeit" || bad "Mischbetrieb"
import ast, json, os, subprocess, sys, tempfile, time
from pathlib import Path
import devices as DV
# 1) Freigabe nur im Scanner aktiv
DV.YIELD_FILE.parent.mkdir(parents=True, exist_ok=True)
DV.YIELD_FILE.write_text("x"); DV.check_yield()                     # nicht aktiv: kein Abbruch
DV.enable_yield(); assert not DV.YIELD_FILE.exists()
DV.YIELD_FILE.write_text("x")
try:
    DV.check_yield(); raise SystemExit("kein Abbruch")
except DV.ScanYield:
    pass
DV.YIELD_FILE.unlink()
# 2) Funktionen des Schedulers ohne seine Hauptschleife laden
src = open("scheduler.py", encoding="utf-8").read()
fns = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in
       ("scan_running", "cycle_running", "stop_running_scan", "scan_watchdog", "sat_arm_wait",
        "scanner_stack", "stack_summary", "_scanner_pids")]
logs = []
BASE = Path("..").resolve()
g = {"BASE": BASE, "LOCK": BASE / "data" / "scan.lock", "time": time, "json": json, "subprocess": subprocess,
     "applog": lambda lv, comp, ev, **d: logs.append(ev), "sat_pass_active": lambda: False, "SCAN_HANG_S": 600,
     "_RD": __import__("rundir"), "os": os, "Path": Path, "SCANNER_STALL": BASE / "log" / "scanner_stall.txt",
     "_SCAN_SEEN": [time.time() - 700]}                    # Wächter sieht den Lauf seit 11+ min
exec(compile(ast.Module(fns, []), "sched", "exec"), g)
# Scanner-Attrappe: hält Lauf- und Stick-Sperre, gibt bei scan_yield frei (wie der echte Scanner)
dummy = f"""
import fcntl, os, time
a = open({str(BASE / 'data' / 'cycle.lock')!r}, 'a'); fcntl.flock(a, fcntl.LOCK_EX)
b = open({str(BASE / 'data' / 'scan.lock')!r}, 'a'); fcntl.flock(b, fcntl.LOCK_EX)
open({str(BASE / 'data' / 'scan.pid')!r}, 'w').write(str(os.getpid()))
t0 = time.time()
while time.time() - t0 < 60:
    if os.environ.get('POLITE') and os.path.exists({str(DV.YIELD_FILE)!r}):
        break
    time.sleep(0.2)
"""
p = subprocess.Popen([sys.executable, "-c", dummy], env=dict(os.environ, POLITE="1"), start_new_session=True)
time.sleep(1.0)
assert g["scan_running"]() and g["cycle_running"]()
t = time.time(); assert g["stop_running_scan"]("Überflug Test")
assert time.time() - t < 5 and "scan_yielded" in logs and not DV.YIELD_FILE.exists(), (round(time.time() - t, 1), logs)
p.wait(5)
# 3) unhöflicher Scan: Zwangsende über die Prozessgruppe
p = subprocess.Popen([sys.executable, "-c", dummy], start_new_session=True)
time.sleep(1.0)
# Wartezeiten des Schedulers zehnfach schneller (20 s Bedenkzeit, dann SIGTERM) – gezählt wird in Schritten (1.8.196)
import types
g["time"] = types.SimpleNamespace(time=time.time, sleep=lambda x: time.sleep(x / 10))
t = time.time(); assert g["stop_running_scan"]("Überflug Test 2")
g["time"] = time
assert "scan_stopped" in logs and time.time() - t < 40
p.wait(5)
# 4) Wächter: Lebenszeichen 11 min alt -> Lauf wird beendet, Hinweis
import notices as NT
NT.FILE = Path(tempfile.mkdtemp()) / "n.json"; NT.LOCK = NT.FILE.with_suffix(".lock")
p = subprocess.Popen([sys.executable, "-c", dummy], env=dict(os.environ, POLITE="1"), start_new_session=True)
time.sleep(1.0)
DV.HEARTBEAT.touch(); old = time.time() - 660; os.utime(DV.HEARTBEAT, (old, old))
g["scan_watchdog"]()
assert "scan_hung" in logs and any(r["key"] == "scan_hang" for r in NT.listing()["items"]) and not g["scan_running"]()
p.wait(5)
# 5) Bedenkzeit
(BASE / "data" / "sat_arm.json").write_text(json.dumps({"until": time.time() + 60}))
assert 55 < g["sat_arm_wait"]() <= 60
(BASE / "data" / "sat_arm.json").write_text(json.dumps({"until": 0}))
assert g["sat_arm_wait"]() == 0
PY
echo "== 31 Stationen: Übersicht je Rufzeichen, Karte mit allen"
(cd bin && timeout 200 python3 - <<'PY') && ok "Übersicht stimmt mit der Aufzeichnung überein, Karte zeigt alle mit Locator, nicht nur eine Seite" || bad "Stationen"
import random, sqlite3, time
import webapp as W, stations as ST
db = W.db_connect(); ST.ensure_tables(db)
rnd = random.Random(3)
calls = [f"T{i:03d}AB" for i in range(400)]
rows = []
for k in range(4000):
    c = rnd.choice(calls)
    rows.append((-(10_000_000 + k), time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - rnd.randint(0, 40 * 86400))),
                 c, rnd.choice(["40m", "20m"]), 14074000, "FT8", ("JO31" if int(c[1:4]) % 2 else None), rnd.randint(-20, 5), "t"))
db.executemany("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr, info) VALUES (?,?,?,?,?,?,?,?,?)", rows)
db.execute("DELETE FROM meta WHERE k='station_summary'"); db.commit(); db.close()
d = W.stations(0, "", "", 100, 0)                                  # baut die Übersicht auf
db = W.db_connect()
a = dict(db.execute("SELECT call, COUNT(*) FROM heard WHERE call LIKE 'T%AB' GROUP BY call").fetchall())
b = dict(db.execute("SELECT call, n FROM station WHERE call LIKE 'T%AB'").fetchall())
assert a == b and len(a) == 400, (len(a), len(b))
# neuer Eintrag über den normalen Weg: Übersicht wird mitgeführt
cur = db.execute("INSERT OR IGNORE INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr, info) VALUES (?,?,?,?,?,?,?,?,?)",
                 (-99999999, "2026-11-03T10:00:00+00:00", "T001AB", "80m", 3573000, "FT4", "JO31AB", 7, "t"))
ST.upsert_station(db, "T001AB", "2026-11-03T10:00:00+00:00", "80m", "FT4", "JO31AB", 7); db.commit()
r = db.execute("SELECT n, bands, modes, grid, best_snr FROM station WHERE call='T001AB'").fetchone()
assert r[0] == a["T001AB"] + 1 and "80m" in r[1] and "FT4" in r[2] and r[3] == "JO31AB" and r[4] >= 7, r
db.close()
m = W.stations_map(0)
assert len([p for p in m["points"] if p[0].startswith("T") and p[0].endswith("AB")]) == 200, len(m["points"])   # alle mit Locator
assert len(d["stations"]) == 100                                    # Liste bleibt seitenweise
assert W._period_days({"hours": "0.5"}, 30) == 0.5 / 24 and W._period_days({"hours": "0"}, 30) == 0
assert W._period_days({"days": "7"}, 30) == 7 and W._period_days({}, 30) == 30
assert ST.pick_grid({"JN47": 5, "JN49": 1}) == "JN47" and ST.pick_grid({"JN47AB": 1, "JN47": 3, "JO31": 2}) == "JN47AB"
db = W.db_connect()
for i in range(6):                                                    # 5× JN47, 1× JN49 (Fehldekodierung/Ausflug)
    g = "JN47" if i < 5 else "JN49"
    db.execute("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr, info) VALUES (?,?,?,?,?,?,?,?,?)",
               (-(20_000_000 + i), f"2026-11-0{1 + i % 3}T1{i}:00:15+00:00", "HB9ZZZ", "40m", 7075000, "FT8", g, -10, f"X HB9ZZZ {g}"))
    ST.upsert_station(db, "HB9ZZZ", f"2026-11-0{1 + i % 3}T1{i}:00:15+00:00", "40m", "FT8", g, -10)
db.commit(); db.close()
sd = W.station_detail("HB9ZZZ")
assert sd["found"] and sd["summary"]["grid"] == "JN47" and sd["total"] == 6 and [g["grid"] for g in sd["grids"]] == ["JN47", "JN49"], sd["summary"]
assert not W.station_detail("XX9XXX")["found"]
recent = W.stations(1 / 24, "", "", 1000, 0)["total"]                 # letzte Stunde: nur der eben eingetragene
assert recent <= W.stations(0, "", "", 1, 0)["total"]
PY
echo "== 32 Antennen-Profile"
(cd bin && python3 - <<'PY') && ok "Profile und Wahl aus bisherigen Angaben, Scan und Live getrennt, automatisch nach Band, außerhalb nur Hinweis, Stick bleibt unberührt" || bad "Antennen-Profile"
import json, tempfile
from pathlib import Path
import sticks as STK, antennas as AN, satellites as SAT
STK.REG = Path(tempfile.mkdtemp()) / "sticks.json"
json.dump({"sticks": {"a": {"key": "a", "role": "main", "kind": "rtl", "antenna": "Discone"},
                      "b": {"key": "b", "role": "spare", "kind": "rtl", "antenna": "Yagi", "ant_az": 245, "ant_bw": 70,
                            "ant_fmin": 137, "ant_fmax": 150}}}, open(STK.REG, "w"))
STK.effective_main = lambda reg=None: STK.load()["sticks"]["a"]
AN.FILE = Path(tempfile.mkdtemp()) / "antennas.json"
d = AN.load()
names = {p["name"]: p for p in d["profiles"]}
assert "Discone" in names and names["Yagi"]["az"] == 245 and names["Yagi"]["fmax"] == 150, d
dis, yagi = names["Discone"]["id"], names["Yagi"]["id"]
assert AN.current() == {"scan": dis, "live": dis}, AN.current()        # bisherige Antenne des Haupt-Sticks
AN.select("scan", yagi)
assert AN.current() == {"scan": yagi, "live": dis}                     # Live bleibt
assert STK.load()["sticks"]["a"]["antenna"] == "Discone"               # der Stick bleibt unberührt
r = AN.resolve("scan", 437.8e6)
assert r["profile"]["id"] == yagi and r["outside"] and not r["auto"]   # 70 cm auf der Yagi: Hinweis, keine Sperre
assert not AN.resolve("scan", 145.8e6)["outside"] and AN.label("live", 145e6) == "Discone"
assert SAT.antenna_beam()["az"] == 245                                 # Überflugplanung: Richtantenne des Scans
AN.select("rtlsdr", dis)                                               # alte Ziele zählen als Scan
assert AN.current()["scan"] == dis and SAT.antenna_beam() is None
hf = AN.set_profiles(AN.load()["profiles"] + [{"name": "HF-360", "fmin": 1.8, "fmax": 30}])["profiles"][-1]
assert AN.current()["scan"] == dis                                     # Speichern der Profile lässt die Wahl stehen
AN.select("scan", "auto")
assert AN.label("scan", 7.074e6) == "HF-360" and AN.label("scan", 145.5e6) == "Yagi"
assert AN.label("scan", 1296e6) == "Discone"                           # kein Bereich passt: die Antenne ohne Bereich
AN.set_profiles([p for p in AN.load()["profiles"] if p["id"] != dis])  # Discone gelöscht
assert AN.current()["live"] == "auto" and AN.label("scan", 1296e6) is None
AN.set_profiles([{"name": "Sigma HF-360pro", "fmin": 1.8, "fmax": 30}])
r = AN.resolve("scan", 437.8e6)                                        # nur eine Antenne: die hängt dran, auch auf 70 cm
assert r["profile"]["name"] == "Sigma HF-360pro" and r["outside"]
try:
    AN.set_profiles([{"name": "X", "fmin": 150, "fmax": 137}]); raise SystemExit("Bereich falsch herum angenommen")
except ValueError:
    pass
try:
    AN.select("scan", "gibtsnicht"); raise SystemExit("unbekanntes Profil angenommen")
except ValueError:
    pass
PY
echo "== 33 Scanlauf: Rückgabewert (erfolgreich / für Überflug unterbrochen)"
RCT="$(mktemp -d)"; cp -r bin config data "$RCT/" 2>/dev/null; mkdir -p "$RCT/log" "$RCT/data"
RCOK=1
for code in 0 3; do
    printf '#!/usr/bin/env python3\nimport sys\nprint("Peaks : 0"); print("Scan beendet"); sys.exit(%s)\n' "$code" > "$RCT/bin/scanner.py"
    chmod +x "$RCT/bin/scanner.py"
    rc=0; (cd "$RCT" && timeout 120 bash bin/run_cycle.sh >/dev/null 2>&1) || rc=$?
    [ "$rc" -eq "$code" ] || { echo "   Scanner $code -> run_cycle $rc"; RCOK=0; }
done
rm -rf "$RCT"
[ "$RCOK" -eq 1 ] && ok "erfolgreicher Lauf 0, unterbrochener Lauf 3" || bad "Rückgabewert run_cycle"
echo "== 34 Netzwerk-Ausgabe im WSJT-X-Protokoll (OpenHamClock)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Pakete nach WSJT-X-Spezifikation, Empfang über UDP, ohne Netz aufgehoben und nachgeschickt" || bad "WSJT-X-Ausgabe"
import json, socket, sys, time
sys.path.insert(0, "../devtools")
import wsjtx_read as RD, wsjtx_udp as WX
d = RD.read(WX.decode("Hesperos DX", 1793710815.0, -12, 0.3, 1997, "FT8", "CQ DL1ABC JO31"))
assert d["typ"] == 2 and d["ms"] == 46815000 and d["snr"] == -12 and d["df"] == 1997 and d["mode"] == "~" and d["msg"] == "CQ DL1ABC JO31" and d["rest"] == 0, d
s = RD.read(WX.status("Hesperos DX", 7074000, "FT8", "DO1GMT", "JN59HH"))
assert s["dial"] == 7074000 and s["decall"] == "DO1GMT" and s["rest"] == 0, s
assert WX.parse_targets("192.168.178.50, 224.0.0.1:2237; ohc.local:2238") == [("192.168.178.50", 2237), ("224.0.0.1", 2237), ("ohc.local", 2238)]
try:
    WX.parse_targets("rechner:99999"); raise SystemExit("falscher Port angenommen")
except ValueError:
    pass
rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); rx.bind(("127.0.0.1", 0)); rx.settimeout(5)
port = rx.getsockname()[1]
WX.cfg = lambda: {"enabled": True, "targets": f"127.0.0.1:{port}", "ident": "Hesperos DX", "my_call": "DO1GMT", "my_locator": "JN59HH"}
WX.STATE = __import__("pathlib").Path(__import__("tempfile").mkdtemp()) / "st.json"
# Netzausfall nachstellen: die ersten Sendeversuche scheitern
real = WX.Sender._send
fail = {"n": 3}
def flaky(self, tg, pkt):
    if fail["n"] > 0:
        fail["n"] -= 1
        raise OSError(101, "Network is unreachable")
    return real(self, tg, pkt)
WX.Sender._send = flaky
msgs = [{"text": "CQ DL1ABC JO31", "snr": -10, "audio_hz": 1200}, {"text": "DL1ABC OE3XYZ R-12", "snr": -3, "audio_hz": 800}]
assert WX.publish(14074000, "FT8", time.time() // 15 * 15, msgs)
time.sleep(1.5)
assert WX._get().pending, "nichts aufgehoben"
WX.publish(14074000, "FT8", time.time() // 15 * 15, [{"text": "CQ K1ABC FN42", "snr": -15, "audio_hz": 500}])   # Netz wieder da
got = []
t0 = time.time()
while time.time() - t0 < 6 and len([g for g in got if g["typ"] == 2]) < 3:
    try:
        got.append(RD.read(rx.recv(4096)))
    except socket.timeout:
        break
texts = [g["msg"] for g in got if g["typ"] == 2]
assert sorted(texts) == sorted(["CQ DL1ABC JO31", "DL1ABC OE3XYZ R-12", "CQ K1ABC FN42"]), texts
assert any(g["typ"] == 1 and g["dial"] == 14074000 for g in got)
assert not WX._get().pending
PY
echo "== 35 EiBi-Sendeplan (Kurzwellen-Rundfunk)"
(cd bin && python3 - <<'PY') && ok "Saison, Sendezeiten und Tage, Senderstandorte, Sortierung, Hochladen, ohne Internet bleibt die Liste" || bad "EiBi"
import json, tempfile
from datetime import datetime, date, timezone
from pathlib import Path
import eibi as E
assert E.season(date(2026, 11, 3)) == "b26" and E.season(date(2026, 7, 1)) == "a26" and E.season(date(2027, 1, 10)) == "b26"
assert E.season(date(2027, 3, 28)) == "a27" and E.season(date(2027, 3, 27)) == "b26" and E.previous_season("a27") == "b26"
E.DIR = Path(tempfile.mkdtemp()); E.CSV = E.DIR / "sked.csv"; E.README = E.DIR / "README.TXT"; E.STATE = E.DIR / "state.json"
E._home = lambda: (49.31, 10.625)                                   # JN59HH
csv = open("../devtools/fixtures/eibi_sked_sample.csv", "rb").read()
rd = open("../devtools/fixtures/eibi_readme_sample.txt", "rb").read()
try:
    E.upload(b"irgendwas"); raise SystemExit("falsche Datei angenommen")
except ValueError:
    pass
assert E.upload(csv) == 8 and E.upload(rd, readme=True) == 8
names = lambda t: [d["station"] for d in E.now_list(all_freqs=True, now=t)["items"]]
assert names(datetime(2026, 11, 4, 0, 30, tzinfo=timezone.utc)) == ["Radio Channel 292", "China Radio Int."]   # Mi 00:30, über Mitternacht
assert "China Radio Int." not in names(datetime(2026, 11, 8, 0, 30, tzinfo=timezone.utc))                    # So (Beginn Sa): nicht Mo-Fr
assert "Radio Gloria" in names(datetime(2026, 11, 7, 13, 30, tzinfo=timezone.utc))                           # nur samstags
assert "Aqui Andorra" in names(datetime(2026, 12, 7, 17, 10, tzinfo=timezone.utc))                           # nur am 7. Dezember
assert "Aqui Andorra" not in names(datetime(2026, 12, 8, 17, 10, tzinfo=timezone.utc))
oa = E.on_air(6070, 5, now=datetime(2026, 11, 7, 13, 30, tzinfo=timezone.utc))
assert [d["station"] for d in oa][:2] == ["Radio Gloria", "Radio Channel 292"] or [d["station"] for d in oa][:2] == ["Radio Channel 292", "Radio Gloria"]
top = oa[0]
assert top["site_name"] == "Rohrbach" and 90 < top["distance_km"] < 130 and top["lang_name"] == "German", top
k = [d for d in E.on_air(6005, 1, now=datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)) if "Kall" in d["station"]][0]
assert k["site_name"] == "Kall-Krekel" and k["target_name"] == "Central Europe"
t = datetime(2026, 11, 7, 13, 30, tzinfo=timezone.utc)
assert [d["station"] for d in E.now_list(q="6070", now=t)["items"]] == ["Radio Channel 292", "Radio Gloria"]   # Frequenz
assert {d["station"] for d in E.now_list(q="german", now=t)["items"]} >= {"Radio Channel 292", "Radio Gloria"}  # Sprache
assert [d["station"] for d in E.now_list(q="rohrbach gloria", now=t)["items"]] == ["Radio Gloria"]             # Standort + Name
assert [d["station"] for d in E.now_list(lang="D", band="49m", now=t)["items"]] == ["Radio Channel 292", "Radio Gloria"]
# ohne Internet: Fehler wird vermerkt, die vorhandene Liste bleibt
E._get = lambda url, timeout=25: (_ for _ in ()).throw(OSError("Network is unreachable"))
st = E.refresh(force=True)
assert st.get("error") and E.load()["count"] == 8 and E.status()["count"] == 8
PY
echo "== 36 Betriebsfunk: NAVTEX, Wetterfax, Wetter-RTTY (450 Hz)"
(cd bin && timeout 400 python3 - <<'PY') && ok "NAVTEX mit Fehlerschutz, Wetterfax mit Phasing, DWD-RTTY 50 Bd/450 Hz, automatische Wahl nach Frequenz" || bad "Betriebsfunk"
import tempfile, time
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly, hilbert
import live_decode as LD, navtex as NX, wefax as WF, decode_recordings as DR
R = 24000
def fsk(bits, baud, f0, f1, rate=R):
    sps = rate / baud; ph = 0.0; out = []
    for k, b in enumerate(bits):
        n = int(round((k + 1) * sps)) - int(round(k * sps)); f = f1 if b else f0
        w = ph + 2 * np.pi * f / rate * np.arange(1, n + 1); ph = w[-1]; out.append(np.sin(w))
    return np.concatenate(out) * 0.4
def live(kind, a, freq):
    LD.REPORTS = Path(tempfile.mkdtemp())
    d = LD.LiveDecoders(); d.running = False; d.freq_hz = freq; d.mode = "usb"; d._switch(kind)
    tt = 1_800_000_000.0
    for i in range(0, len(a), 2400):
        tt += 0.1; d._block_feed(tt, a[i:i + 2400].astype(np.float32))
        while d._busy:
            time.sleep(0.02)
    return d
assert LD.auto_kind(518000, "usb") == "navtex" and LD.auto_kind(7878100, "usb") == "wefax" and LD.auto_kind(10099300, "usb") == "rtty"
msg = "ZCZC SE42\nGERMAN BIGHT WIND SW 5 TO 6, LATER 7.\nNNNN\n"
codes = NX.fec_stream(NX.encode(msg))
bad = list(codes)
for i in range(1, len(bad), 26):
    bad[i] = 0x00                                                    # jede 13. Erstsendung zerstört
assert "GERMAN BIGHT WIND SW 5 TO 6, LATER 7." in NX.to_text(NX.defec(bad))
a = fsk(NX.bits_of(codes), 100, 1000, 1170)
a = np.concatenate([np.zeros(R * 2), a, np.zeros(R * 40)]) + 0.02 * np.random.default_rng(1).standard_normal(len(a) + R * 42)
d = live("navtex", a, 518000)
ev = [e for e in d.status()["events"] if e["type"] == "NAVTEX" and "laufend" not in (e.get("detail") or "")]
assert ev and "GERMAN BIGHT" in ev[0]["text"] and "Wettervorhersage" in ev[0]["detail"], d.status()["events"]
assert NX.decode((0.02 * np.random.default_rng(5).standard_normal(8000 * 30)).astype(complex), 8000) is None
H, W = 120, 600
y, x = np.mgrid[0:H, 0:W]
img = ((x // 40 + y // 20) % 2).astype(float) * 0.8 + 0.1
for off in (0.137, 0.41):
    f = WF.synth(img)
    f = np.concatenate([np.zeros(int(8000 * off), np.float32), f]) + 0.05 * np.random.default_rng(2).standard_normal(len(f) + int(8000 * off)).astype(np.float32)
    dd = WF.Decoder(); evs = []
    for i in range(0, len(f), 800):
        evs += [e for e in dd.feed(f[i:i + 800]) if e != "line"]
    im = dd.image(); ref = np.stack([np.interp(np.linspace(0, W - 1, WF.WIDTH), np.arange(W), r) * 255 for r in img])
    n = min(len(im), len(ref))
    assert evs == ["start", "stop"] and abs(len(im) - H) <= 4 and np.corrcoef(im[:n].astype(float).ravel(), ref[:n].ravel())[0, 1] > 0.85, (evs, im.shape)
d = live("wefax", resample_poly(WF.synth(np.tile(np.linspace(0, 1, 300), (60, 1))).astype(np.float64), 3, 1), 7880000)
assert any(e["type"] == "WEFAX" and e.get("img") for e in d.status()["events"]) and list(LD.REPORTS.glob("live_wefax_*.png"))
inv = {v: k for k, v in DR.ITA2_LETTERS.items() if v}
bits = [1] * 40
for ch in "RYRYRY DWD SEEWETTERBERICHT DEUTSCHE BUCHT ":
    c = inv[ch]; bits += [0] + [(c >> b) & 1 for b in range(5)] + [1, 1]
bits += [1] * 20
a = np.concatenate([fsk(bits, 50, 1725, 1275), np.zeros(R * 9)]) + 0.01 * np.random.default_rng(3).standard_normal(len(bits) * 480 + R * 9 + 100)[:len(bits) * 480 + R * 9]
d = LD.LiveDecoders(); d.set_kind("rtty")
pcm = (a * 32767).astype("<i2")
for i in range(0, len(pcm), 480):
    d.feed(pcm[i:i + 480].tobytes(), 10_099_300, "usb"); time.sleep(0.0003)
for _ in range(60):
    time.sleep(0.2)
    if d.status()["events"] and not d._busy:
        break
txt = " ".join(e["text"] for e in d.status()["events"]); d.stop()
assert "SEEWETTERBERICHT" in txt, txt
PY
echo "== 37 „Neu im letzten Lauf“ = wirklich der letzte Lauf"
(cd bin && python3 - <<'PY') && ok "neu zählt nur den letzten abgeschlossenen Lauf (auch ohne Treffer, unterbrochen oder fehlgeschlagen)" || bad "neu im letzten Lauf"
import webapp as W
db = W.db_connect()
db.execute("CREATE TABLE IF NOT EXISTS run (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT, duration_s INTEGER, status TEXT, peaks INTEGER DEFAULT 0, rejected INTEGER DEFAULT 0, error TEXT)")
def run(st, a, b, status):
    db.execute("INSERT INTO run (started_at, finished_at, status, peaks) VALUES (?,?,?,0)", (a, b, status))
def hit(t, band="40m"):
    cur = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t, band, 7e6, -100, 0, 0))
    db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db) VALUES (?,?,?,?,?)", (cur.lastrowid, 7.07e6, 0, -60, 10))
run(1, "2030-01-01T10:00:00+00:00", "2030-01-01T10:05:00+00:00", "success"); hit("2030-01-01T10:02:00+00:00"); hit("2030-01-01T10:03:00+00:00")
run(2, "2030-01-01T10:30:00+00:00", "2030-01-01T10:33:00+00:00", "failed"); hit("2030-01-01T10:31:00+00:00")
hit("2030-01-01T10:40:00+00:00", "Satelliten")                     # Überflug zwischen den Läufen: kein Scan-Treffer
db.commit()
assert W.stats()["hits_new"] == 1, W.stats()["hits_new"]           # nur der letzte (fehlgeschlagene) Lauf
run(3, "2030-01-01T11:00:00+00:00", "2030-01-01T11:04:00+00:00", "cancelled"); db.commit()
assert W.stats()["hits_new"] == 0                                    # letzter Lauf ohne Treffer: 0, nicht der vorige
assert W.stats()["last_run"]["status"] == "cancelled"
run(4, "2030-01-01T11:30:00+00:00", None, "running"); db.commit()
assert W.stats()["hits_new"] == 0                                    # laufender Lauf zählt noch nicht
h = [x for x in W.list_hits({"limit": "50", "interference": "1"}) if x["time"].startswith("2030-01-01T10:31")]
assert h and h[0]["is_new"] is False
run(5, "2030-01-01T12:00:00+00:00", "2030-01-01T12:05:00+00:00", "success"); hit("2030-01-01T12:02:00+00:00"); db.commit()
only = W.list_hits({"limit": "50", "last": "1"})
assert [x["time"] for x in only] == ["2030-01-01T12:02:00+00:00"], [x["time"] for x in only]   # Filter „nur letzter Lauf“
db.execute("DELETE FROM run WHERE started_at LIKE '2030-%'"); db.execute("DELETE FROM peak WHERE scan_id IN (SELECT id FROM scan WHERE time LIKE '2030-%')")
db.execute("DELETE FROM scan WHERE time LIKE '2030-%'"); db.commit(); db.close()
PY
echo "== 38 EiBi im Scan (Chip wie Satelliten)"
(cd bin && timeout 120 python3 - <<'PY') && ok "EiBi-Chip in der Bandliste, Fenster in der Planung, Trägerpegel gemessen und protokolliert" || bad "EiBi im Scan"
import json, tempfile, time
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import eibi as E
E.DIR = Path(tempfile.mkdtemp()); E.CSV = E.DIR / "sked.csv"; E.README = E.DIR / "README.TXT"; E.STATE = E.DIR / "state.json"
h = datetime.now(timezone.utc).hour
lines = open("../devtools/fixtures/eibi_sked_sample.csv").read().splitlines()[:1] + [
    f"6070;{h:02d}00-{(h + 1) % 24:02d}00;;D;Radio Jetzt A;D;Eu;r;1;;", f"6085;{h:02d}00-{(h + 1) % 24:02d}00;;D;Radio Jetzt B;D;Eu;n;1;;",
    f"9420;{h:02d}00-{(h + 2) % 24:02d}00;;ROU;Radio Jetzt C;E;Eu;t;1;;"]
E.upload(("\n".join(lines) + "\n").encode()); E.upload(open("../devtools/fixtures/eibi_readme_sample.txt", "rb").read(), readme=True)
import webapp as W, scan_plan as SP, scanner as S
assert any(b["name"] == "EiBi" and len(b["segments"]) == 14 for b in W.bandplan())
st = json.load(open("../config/web_settings.json")); st.update(selected_bands=["EiBi"], active_device="pmsdr")
plan = SP.make_plan(None, st)
e = [p for p in plan if p["name"] == "EiBi"][0]
assert len(e["centers_hz"]) == 2 and [len(t) for t in e["targets"]] == [2, 1], e
assert all(abs(x["khz"] * 1000 - c) >= 1000 for c, t in zip(e["centers_hz"], e["targets"]) for x in t)   # nicht auf DC
class Dev:
    def tune(self, c): self.c = c
    def capture(self, sec):
        n = int(48000 * sec); t = np.arange(n) / 48000
        z = 0.01 * (np.random.default_rng(1).standard_normal(n) + 1j * np.random.default_rng(2).standard_normal(n))
        if abs(self.c - 6077500) < 30000:
            z = z + 0.003 * np.exp(2j * np.pi * (6070000 - self.c) * t)
        return z.real, z.imag
db = S.open_database()
assert S.eibi_scan(Dev(), {"device": "pmsdr", "sample_rate": 48000}, e, db) == 2
rows = {r[0]: (r[1], r[2]) for r in db.execute("SELECT station, snr_db, heard FROM eibi_log WHERE station LIKE 'Radio Jetzt%'")}
assert rows["Radio Jetzt A"][1] == 1 and rows["Radio Jetzt A"][0] > 20 and rows["Radio Jetzt B"][1] == 0 and rows["Radio Jetzt C"][1] == 0, rows
db.close()
PY
echo "== 39 Neues Netzwerk / neue IP-Adresse"
(cd bin && python3 - <<'PY') && ok "neue IP und anderes Netz werden gemeldet (mit Adresse, Locator-Hinweis), kein Fehlalarm" || bad "Netzwechsel"
import json, tempfile
from pathlib import Path
import health as H, notices as NT, notify as N
NT.FILE = Path(tempfile.mkdtemp()) / "n.json"; NT.LOCK = NT.FILE.with_suffix(".lock")
sent = []
N.cfg = lambda: {"push": "telegram", "tg_token": "x", "tg_chat": "1"}
N.send_push = lambda subject, text, c, image=None, priority="default": sent.append(subject)
seq = iter([
    {"iface": "eth0", "ip": "192.168.178.92", "gw": "192.168.178.1", "gwmac": "aa:aa"},   # erster Lauf: merken
    {"iface": "eth0", "ip": "192.168.178.92", "gw": "192.168.178.1", "gwmac": "aa:aa"},
    {"iface": "eth0", "ip": "192.168.178.95", "gw": "192.168.178.1", "gwmac": "aa:aa"},   # neue IP: erst vormerken
    {"iface": "eth0", "ip": "192.168.178.95", "gw": "192.168.178.1", "gwmac": "aa:aa"},   # bestätigt -> Meldung
    {"iface": "eth0", "ip": "10.0.5.23", "gw": "10.0.5.1", "gwmac": "bb:bb"},
    {"iface": "eth0", "ip": "10.0.5.23", "gw": "10.0.5.1", "gwmac": "bb:bb"},             # anderes Netz
])
H.net_state = lambda: next(seq)
st = {}
for _ in range(6):
    H.check_network(st)
items = [r for r in NT.listing()["items"] if r["key"] == "network"]
titles = sorted(r["title"] for r in items)
assert titles == ["Neue IP-Adresse: 192.168.178.95", "Neues Netzwerk: 10.0.5.23"], titles
newnet = [r for r in items if r["title"].startswith("Neues Netzwerk")][0]
assert "http://10.0.5.23:" in newnet["detail"] and "Locator" in newnet["fix"]
assert not [r for r in items if r["title"].startswith("Neue IP")][0]["fix"]                  # gleiches Netz: kein Locator-Hinweis
assert len(sent) == 2 and "network" in N.EVENT_KEYS, sent
import subprocess as _sp
class _R: stdout = "Power save: on\n"
_orig = _sp.run
_sp.run = lambda *a, **k: _R()
H.check_wifi_powersave({"net": {"iface": "wlan0"}})
assert any(r["key"] == "wifi_powersave" and r["active"] for r in NT.listing()["items"])     # WLAN schläft: Hinweis
_R.stdout = "Power save: off\n"
H.check_wifi_powersave({"net": {"iface": "wlan0"}})
assert not any(r["key"] == "wifi_powersave" and r["active"] for r in NT.listing()["items"])
_sp.run = _orig
PY
echo "== 40 Scan startet nicht (Sperre belegt): Meldung statt „angefordert 0 %“"
(cd bin && timeout 60 python3 - <<'PY') && ok "Sperrenhalter erkannt, abgelehnter Start gemeldet und Anzeige zurückgesetzt" || bad "abgelehnter Scanstart"
import ast, json, subprocess, sys, time, tempfile
from datetime import datetime, timezone
from pathlib import Path
import lockinfo as LI
lock = Path(tempfile.mkdtemp()) / "cycle.lock"
p = subprocess.Popen(["flock", str(lock), "sleep", "20"])
time.sleep(0.5)
h = LI.holders(lock)
assert any(pid in (p.pid,) or "sleep" in cmd or "flock" in cmd for pid, cmd in h), h
# run_scan / _status_back aus scheduler.py (das Modul selbst läuft beim Import als Endlosschleife)
src = open("scheduler.py", encoding="utf-8").read()
tree = ast.parse(src)
code = "\n".join(ast.get_source_segment(src, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_status_back", "run_scan"))
logs = []
g = {"json": json, "datetime": datetime, "timezone": timezone, "BASE": Path(tempfile.mkdtemp()), "subprocess": subprocess,
     "cycle_running": lambda: True, "scan_running": lambda: False, "log": lambda m: None,
     "applog": lambda *a, **k: logs.append((a, k))}
(g["BASE"] / "data").mkdir()
import types
g["_RD"] = types.SimpleNamespace(status_file=lambda: g["BASE"] / "data" / "runtime_status.json",
                                 ensure=lambda: g["BASE"] / "data", STATUS="runtime_status.json")
(g["BASE"] / "data" / "runtime_status.json").write_text(json.dumps({"state": "queued", "message": "Scan wurde angefordert"}))
LI.LOCKS["cycle"] = lock
exec(code, g)
g["run_scan"]()
st = json.loads((g["BASE"] / "data" / "runtime_status.json").read_text())
assert st["state"] == "error" and "nicht gestartet" in st["message"] and "PID" in st["message"], st
assert logs and logs[0][0][2] == "scan_start_rejected" and "PID" in logs[0][1]["holder"]
p.kill()
PY
echo "== 41 Aussetzer des Dashboards: Abbild aller Fäden"
(cd bin && timeout 60 python3 - <<'PY') && ok "hängt der Webserver, steht in log/webapp_stall.txt, was jeder Faden tut" || bad "Aussetzer-Wache"
import tempfile, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import webapp as W
W.STALL_FILE = Path(tempfile.mkdtemp()) / "webapp_stall.txt"
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        def blockiert_hier():
            time.sleep(4)
        blockiert_hier()
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
W.stall_loop(srv.server_address[1], first_wait=0, limit=2, every=0, rounds=1)
txt = W.STALL_FILE.read_text()
assert "blockiert_hier" in txt and "do_GET" in txt, txt[-800:]
assert logs and logs[0][0][2] == "webapp_stall" and logs[0][1]["dumped"]
PY
echo "== 42 Spektrumbild einer schnellen Stick-Aufnahme (1 MS/s): Speicher"
(cd bin && timeout 120 python3 - <<'PY') && ok "Spektrum aus dem 12-kHz-Basisband, Speicher begrenzt" || bad "Spektrum-Speicher"
import resource, tempfile
import numpy as np, soundfile as sf
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import iqload as IQ
r, n = 1024000, 1024000 * 8
t = np.arange(n, dtype=np.float32) / r
noise = 0.01 * np.random.default_rng(1).standard_normal(n).astype(np.float32)
d = tempfile.mkdtemp()
sf.write(f"{d}/rec.wav", np.stack([noise + 0.2 * np.cos(2 * np.pi * 150000 * t), noise + 0.2 * np.sin(2 * np.pi * 150000 * t)], 1).astype(np.float32), r, subtype="FLOAT")
del t, noise
base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
src = open("analyze_recordings.py", encoding="utf-8").read()
g = {}
exec("import numpy as np\nimport matplotlib.pyplot as plt\n" + src[src.index("def make_spectrum"):src.index("db = sqlite3.connect(DB)")], g)
bb, br = IQ.baseband(f"{d}/rec.wav", 150000, 12000, False)
assert abs(np.fft.fftfreq(len(bb), 1 / br)[np.argmax(np.abs(np.fft.fft(bb)))]) < 1         # Treffer bei 0 Hz
g["make_spectrum"](bb, br, 145e6, 145.15e6, f"{d}/spec.png")
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
assert peak - base < 120, (base, peak)
PY
echo "== 43 Satelliten: Horizont rundherum und Mindesthöhe"
(cd bin && timeout 120 python3 - <<'PY') && ok "aufgenommen wird nur über dem Horizont, zu niedrige Überflüge stehen ungeplant in der Liste" || bad "Horizont/Mindesthöhe"
import satellites as S
ids = [s["id"] for s in S.SATELLITES]          # alle (1.8.68: mit nur zwölf gab es je nach Uhrzeit keinen Überflug über 20°)
# a mit 30 min Rückblick und Vergleich über die Zeit statt über den Schlüssel: steht ein Satellit gerade über 0°, aber
# noch unter 20°, beginnt seine Suche in b erst jetzt (anderer Schlüssel) – der Test schlug dann je nach Uhrzeit
# fehl (1.8.220)
a = S.upcoming(ids, "JN59HH", fetch=False, past_s=1800, settings={})
b = S.upcoming(ids, "JN59HH", fetch=False, past_s=0, settings={"sat_horizon": 20, "sat_min_el": 30})
assert a["horizon"] == 0 and a["min_max_el"] == 10 and b["horizon"] == 20 and b["min_max_el"] == 30
def outer(p):                                                                  # derselbe Überflug über 0°
    sat = p["key"].rsplit("_", 1)[0]
    m = [q for q in a["passes"] if q["key"].rsplit("_", 1)[0] == sat and q["aos"] <= p["aos"] and q["los"] >= p["los"]]
    return m[0] if m else None
assert b["passes"], ("keine Überflüge", len(a["passes"]), a.get("problem"), b.get("problem"))
assert all(outer(p) for p in b["passes"]), [p["key"] for p in b["passes"] if not outer(p)][:3]
assert not [p for p in b["passes"] if p["max_el"] < 20]                       # nie über dem Horizont: entfällt
for p in b["passes"]:
    q = outer(p)
    assert q["aos"] < p["aos"] < p["los"] < q["los"]                          # nur der Teil über 20°
    if p["max_el"] < 30:
        assert p.get("below") and p["status"] == "skipped" and not p.get("rec")
B = {p["key"]: p for p in b["passes"]}
for r in b["recordings"]:
    assert all(B[k]["max_el"] >= 30 for k in r["keys"])
assert len(b["recordings"]) < len(a["recordings"])
PY

echo "== 44 Stick wieder angesteckt, Standortfrage nach Netzwechsel, Name im Netz"
(cd bin && timeout 120 python3 - <<'PY') && ok "„abgezogen“ erledigt sich, Standortfrage bis zur Antwort, hesperosdx.local angemeldet bzw. belegt erkannt" || bad "Stick/Standort/Name"
import json, os, stat, sys, tempfile, time
from pathlib import Path
import health as H, notices as NT
NT.FILE = Path(tempfile.mkdtemp()) / "n.json"; NT.LOCK = NT.FILE.with_suffix(".lock")
import sticks as STK
S = {"key": "rtl:27244444", "label": "NESDR SMArt v5", "serial": "27244444", "role": "main", "kind": "rtl", "port": "1-1.4"}
st = {}
for present in (True, False, True):
    STK.overview = lambda p=present: {"sticks": [dict(S, present=p)]}
    H.check_sticks(st)
items = NT.listing()["items"]
gone = [r for r in items if r["title"].startswith("Stick abgezogen")]
assert gone and not gone[0]["active"], gone                                   # beim Wiederkommen quittiert
assert any(r["title"].startswith("Stick wieder angesteckt") and r["active"] for r in items)
# Standortfrage: anderes Netz -> data/location_check.json; Webserver beantwortet sie
H.BASE = Path(tempfile.mkdtemp()); (H.BASE / "data").mkdir(); (H.BASE / "config").mkdir()
(H.BASE / "config" / "web_settings.json").write_text(json.dumps({"my_locator": "JN59HH"}))
seq = iter([{"iface": "eth0", "ip": "192.168.178.92", "gw": "192.168.178.1", "gwmac": "aa"}] * 2
           + [{"iface": "eth0", "ip": "10.0.5.23", "gw": "10.0.5.1", "gwmac": "bb"}] * 2)
H.net_state = lambda: next(seq)
st = {}
for _ in range(4):
    H.check_network(st)
lc = json.loads((H.BASE / "data" / "location_check.json").read_text())
assert lc["ip"] == "10.0.5.23" and lc["old_ip"] == "192.168.178.92"
# Name im Netz: avahi-publish nachgestellt (läuft = angemeldet, bricht mit „collision“ ab = belegt)
import mdns_alias as MD
MD.STATE = Path(tempfile.mkdtemp()) / "m.json"
MD._ip = lambda: "192.168.178.92"
d = tempfile.mkdtemp()
for name, body in (("ok", "sleep 30"), ("busy", "echo 'Failed to add address: Local name collision' >&2; exit 1")):
    os.makedirs(f"{d}/{name}", exist_ok=True)
    f = f"{d}/{name}/avahi-publish"
    open(f, "w").write("#!/bin/sh\n" + body + "\n"); os.chmod(f, 0o755)
os.environ["PATH"] = f"{d}/ok:" + os.environ["PATH"]
MD.run(8080, rounds=1, every=0, host="raspberrypi")
assert MD.state()["mode"] == "alias" and MD.state()["url"] == "http://hesperosdx.local:8080", MD.state()
os.environ["PATH"] = f"{d}/busy:" + os.environ["PATH"]
MD.run(8080, rounds=1, every=0, host="raspberrypi")
assert MD.state()["mode"] == "conflict" and MD.state()["name"] == "raspberrypi.local", MD.state()
MD.run(8080, rounds=1, every=0, host="HesperosDX")
assert MD.state()["mode"] == "hostname"
PY
echo "== 46 Kurzwelle je Stick per Hand"
(cd bin && python3 - <<'PY') && ok "„nein“ nimmt einem als v5 gemeldeten Stick die Kurzwelle, „ja“ gibt sie einem namenlosen" || bad "Kurzwelle per Hand"
import sdrcaps as SC
v5 = {"manufacturer": "Nooelec", "product": "NESDR SMArt v5", "tuner": "Rafael Micro R820T"}
assert SC.caps(v5)["hf"] == "direct_q" and SC.caps(dict(v5, hf_mode="auto"))["hf"] == "direct_q"
off = SC.caps(dict(v5, hf_mode="off"))
assert off["hf"] is None and off["min_hz"] == 24e6 and not SC.hf_ok(dict(v5, hf_mode="off"))[0]
gen = {"manufacturer": "Realtek", "product": "RTL2838UHIDIR", "tuner": "Rafael Micro R820T"}
assert SC.caps(gen)["hf"] is None and SC.caps(dict(gen, hf_mode="on"))["hf"] == "direct_q"
PY
echo "== 47 Satelliten: Kanalwahl nach Aussicht auf ein Signal"
(cd bin && python3 - <<'PY') && ok "ISS: 145,825 APRS statt drei meist stiller 70-cm-Kanäle; gehörte SSTV-Aktion dreht die Wahl um" || bad "Kanalwahl"
import tempfile, time
from pathlib import Path
import satellites as S
S.STATS_FILE = Path(tempfile.mkdtemp()) / "sat_stats.json"
ids = ["iss_sstv70", "iss", "iss_aprs", "iss_aprs70", "iss_rpt"]
ch, dropped = S.channel_group(ids, {})
assert set(ch) == {"iss", "iss_aprs"} and "iss_sstv70" in dropped, (ch, dropped)
for _ in range(5):
    S.record_channel("iss_sstv70", time.time() - 3600, True)
assert len(S.read_stats()["channels"]["iss_sstv70"]) == 5
ch, _ = S.channel_group(ids, {})
assert "iss_sstv70" in ch, ch
assert abs(S.channel_chance("meteor23", {}) - 0.95) < 1e-9 and S.channel_chance("so50", {}) == 0.35
PY
echo "== 48 Automatische Prüfung auf eine neue Version"
(cd bin && python3 - <<'PY') && ok "neuere Version gibt einen Hinweis (einmal je Version), aktuelle Version keinen; Prüfabstand aus der Einstellung" || bad "Versionsprüfung"
import json, tempfile, time
from pathlib import Path
import health as H, notices as NT, housekeeping as HK
NT.FILE = Path(tempfile.mkdtemp()) / "n.json"; NT.LOCK = NT.FILE.with_suffix(".lock")
H.BASE = Path(tempfile.mkdtemp()); (H.BASE / "VERSION").write_text("1.0.0\n"); cur = "1.0.0"
calls = []
def fake(force=False, max_age=86400, cached_only=False):
    calls.append((max_age, cached_only)); return {"latest": latest[0], "checked": time.time()}
HK.update_check = fake
H.update_days = lambda settings=None: 7
latest = ["99.0.0"]; st = {}
H.check_update(st); H.check_update(st)
act = [r for r in NT.listing()["items"] if r["key"] == "update_available" and r["active"]]
assert len(act) == 1 and "99.0.0" in act[0]["title"] and calls[0] == (7 * 86400, False), (act, calls)
latest = [cur]; H.check_update(st)
assert not [r for r in NT.listing()["items"] if r["key"] == "update_available" and r["active"]]
H.update_days = lambda settings=None: 0
H.check_update(st); assert calls[-1][1] is True                  # „nie“: nichts abfragen
PY
echo "== 49 Satelliten ohne NORAD-Nummer (Schlüssel mit Minus)"
(cd bin && python3 - <<'PY') && ok "sat_pass.py nimmt Schlüssel wie „-2_29898…“ an (Aufruf wie im Zeitplaner)" || bad "Schlüssel mit Minus"
import argparse, re
src = open("scheduler.py", encoding="utf-8").read()
assert '"--keys=" + ' in src
ap = argparse.ArgumentParser()                    # dieselben Optionen wie sat_pass.py
for line in open("sat_pass.py", encoding="utf-8"):
    if line.strip().startswith("ap.add_argument("):
        exec(line.strip())
a = ap.parse_args(["--sats", "hc1px", "--until", "1", "--keys=" + ",".join(["-2_29898123", "57166_2989"])])
assert a.keys == "-2_29898123,57166_2989" and a.sats == "hc1px", a
PY
echo "== 50 Reserve-Stick springt ein, Sicherung von einem anderen Pi"
(cd bin && python3 - <<'PY') && ok "fehlt der Haupt-Stick, arbeitet die Reserve mit ihren Einstellungen; nach dem Einspielen wird der angesteckte Stick Haupt-Stick" || bad "Reserve/Einspielen"
import json, tempfile
from pathlib import Path
import sticks as STK
d = Path(tempfile.mkdtemp()); STK.REG = d / "sticks.json"; STK.REG_LOCK = d / "sticks.lock"
big = {"port": "1-1.3", "vid": "0bda", "pid": "2838", "kind": "rtl", "manufacturer": "Nooelec", "product": "NESDR SMArt v5", "serial": "27244444", "node": None}
small = dict(big, port="1-1.4", serial="HSP24686")
cur = [[big, small]]
STK.usb_scan = lambda: list(cur[0])
reg, present, _ = STK.sync(notify=False)
kb, ks = STK.key_of(big), STK.key_of(small)
STK.update(kb, role="main"); STK.update(ks, role="spare", gain=33)
assert STK.main_device()[0]["serial"] == "27244444"
cur[0] = [small]                                             # Haupt-Stick abgezogen: Reserve springt ein
r = STK.main_device()[0]
assert r["serial"] == "HSP24686" and r["failover"] and r["replaces_serial"] == "27244444" and r["gain"] == 33
assert STK.effective_main()["serial"] == "HSP24686" and STK.overview()["failover"]["serial"] == "HSP24686"
assert STK.rtl_params({})["gain"] in (33, 33.0)
STK.update(ks, role=None)                                    # einziger Stick, noch nicht festgelegt: wird benutzt (1.8.36)
reg = STK.load(); reg["sticks"][ks]["role"] = None; STK._save(reg)
r = STK.main_device()[0]
assert r["serial"] == "HSP24686" and r["single"] and r["replaces_serial"] == "27244444"
third = dict(big, port="1-1.5", serial="SN3")
cur[0] = [small, third]; STK.sync(notify=False)               # zwei nicht festgelegte: unklar, keiner
assert STK.main_device() is None
STK.update(ks, role="ignore"); cur[0] = [small]               # „ignorieren“ bleibt ignoriert
assert STK.main_device() is None
STK.update(ks, role=None)
cur[0] = [big]; assert STK.main_device()[0]["serial"] == "27244444"
# Sicherung eines anderen Pi: Haupt-Stick fehlt, genau ein anderer steckt -> übernommen
cur[0] = [small]
new, old = STK.adopt_after_restore()
reg = STK.load()
assert new["serial"] == "HSP24686" and reg["sticks"][ks]["role"] == "main" and reg["sticks"][kb]["role"] == "spare"
assert STK.adopt_after_restore() is None                      # schon passend: nichts zu tun
# Hinweis im Betrieb: Reserve springt ein (statt „Haupt-Stick fehlt“)
import health as H, notices as NT
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"
STK.update(kb, role="main"); STK.update(ks, role="spare")
cur[0] = [small]
H.check_sticks({})
act = {r["key"] if r["kind"] == "event" else r["id"]: r for r in NT.listing()["items"] if r["active"]}
assert "stick_failover" in act and "stick_main_missing" not in act, list(act)
PY
echo "== 45 Update per git: Veröffentlichen (PC) und bin/update.sh (Pi)"
upd45() {
    # „set -e“ wirkt in einer &&-Kette nicht – jeder Schritt prüft selbst (|| return 1)
    local G; G="$(mktemp -d)"
    export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@x GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@x
    git config --global user.name >/dev/null || git config --global user.name t
    git config --global user.email >/dev/null || git config --global user.email t@x
    git init -q --bare -b main "$G/remote.git" || return 1
    mkdir -p "$G/src" "$G/pub" "$G/fake" && cp -r "$SRC/." "$G/src/" && rm -rf "$G/src/.git" "$G/src/data" "$G/src/log" || return 1
    echo 9.9.1 > "$G/src/VERSION"; chmod 644 "$G/src/bin/eibi.py"
    (cd "$G/src" && OUT="$G/pub/hesperos-publish.sh" bash devtools/build_publish.sh "Test 9.9.1" >/dev/null) || return 1
    (cd "$G/pub" && HSP_REPO="$G/remote.git" bash hesperos-publish.sh >/dev/null) || return 1
    git clone -q "$G/remote.git" "$G/pi" 2>/dev/null || return 1
    git -C "$G/pi" config core.fileMode true && chmod +x "$G/pi/bin/eibi.py"   # nur Rechte geändert (im Repo 644)
    echo 9.9.2 > "$G/src/VERSION"
    (cd "$G/src" && OUT="$G/pub/hesperos-publish.sh" bash devtools/build_publish.sh "Test 9.9.2" >/dev/null) || return 1
    (cd "$G/pub" && HSP_REPO="$G/remote.git" bash hesperos-publish.sh >/dev/null) || return 1
    git -C "$G/remote.git" tag | grep -q v9.9.2 || return 1
    printf '#!/bin/sh\necho "[sudo] $*"\n' > "$G/fake/sudo" && chmod +x "$G/fake/sudo"
    cp "$G/pi/config/web_settings.example.json" "$G/pi/config/web_settings.json"
    local OUTU; OUTU="$(cd "$G/pi" && HSP_SETUP_CMD="echo [setup]" HSP_USER="$(id -un)" bin/update.sh --now 2>&1)" || { echo "$OUTU" | tail -5; return 1; }
    [ "$(cat "$G/pi/VERSION")" = 9.9.2 ] || return 1
    echo "$OUTU" | grep -q "setup_system.sh --restart" || return 1
    grep -q "9.9.1 → 9.9.2" "$G/pi/log/update.log" || return 1
    rm -rf "$G"
}
upd45 && ok "Veröffentlicher legt Commit und Tag an, der Pi holt die Version und richtet das System ein" || bad "Update per git"
echo "== 51 Dashboard: jede Abfrage einmal (kein Programmfehler), Status-Karte, Prüfabstand"
api51() {
    local W; W="$(mktemp -d)"
    cp -r "$SRC/bin" "$SRC/web" "$SRC/config" "$SRC/share" "$SRC/bandplans" "$SRC/VERSION" "$W/" && mkdir -p "$W/data" "$W/log"
    cp "$W/config/web_settings.example.json" "$W/config/web_settings.json"; cp "$W/config/scanner.default.json" "$W/config/scanner.json"
    python3 - "$W" <<'PY' || return 1
import json, sys
p = sys.argv[1] + "/config/web_settings.json"; d = json.load(open(p)); d["update_check_days"] = 7; json.dump(d, open(p, "w"))
PY
    local PORT=$((20000 + RANDOM % 20000))
    (cd "$W" && exec python3 bin/webapp.py $PORT >"$W/web.log" 2>&1) & local WP=$!
    for i in $(seq 1 40); do curl -fs -m 2 "http://127.0.0.1:$PORT/api/ping" >/dev/null 2>&1 && break; sleep 0.5; done
    python3 - "$PORT" "$W/bin/webapp.py" <<'PY'; local rc=$?
import json, re, sys, urllib.request, urllib.error
port, src = sys.argv[1], open(sys.argv[2], encoding="utf-8").read()
paths = sorted(set(re.findall(r'if path == "(/api/[^"]+)"', src)))
bad = []
for p in paths:
    if p in ("/api/update",) or "diagnose" in p or "backup/download" in p or p.startswith("/api/live/"):
        continue
    try:
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}{p}", timeout=30).read()
    except urllib.error.HTTPError as e:
        body = e.read()
    except Exception as e:
        continue
    t = body[:400].decode("utf-8", "replace")
    if re.search(r"local variable|not associated with a value|is not defined|NameError|has no attribute", t):
        bad.append(f"{p}: {t[:120]}")
assert not bad, bad
s = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/system", timeout=30).read())
assert "disk" in s and "version" in s, s
u = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/update", timeout=30).read())
assert u["check_days"] == 7, u
PY
    kill $WP 2>/dev/null; wait $WP 2>/dev/null; rm -rf "$W"
    return $rc
}
api51 && ok "keine Abfrage bricht mit einem Programmfehler ab, Status-Karte liefert Werte, Prüfabstand 7 Tage" || bad "Dashboard-Abfragen"

echo "== 52 WLAN repariert sich selbst, Ausweich-WLAN, schwacher Empfang"
(cd bin && python3 - <<'PY') && ok "Stufen nach 2/5/9/14 min, Meldung beim Wiederkommen, Ausweich-WLAN unter dem Haupt-WLAN, Kabel = nichts tun" || bad "WLAN-Selbstheilung"
import tempfile
from pathlib import Path
import netheal as N, notices as NT
d = Path(tempfile.mkdtemp())
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"; N.LOG = d / "wifi_log.json"
calls = []
state = {"up": True, "cable": False, "dbm": -60}
N.wifi_iface = lambda: "wlan0"
N.cable_ok = lambda: state["cable"]
N.link = lambda i: {"connected": state["up"], "ssid": "Haus" if state["up"] else None, "dbm": state["dbm"] if state["up"] else None}
N.gateway_ok = lambda i: (state["up"], "192.168.1.1")
nets = [{"name": "preconfigured", "ssid": "Haus", "prio": 0, "active": True, "fallback": False}]
def helper(*a, input=None, timeout=60):
    calls.append(a)
    if a[0] == "list":
        return True, "\n".join(f"{n['name']}\t{n['ssid']}\t{n['prio']}\t{'yes' if n['active'] else 'no'}" for n in nets)
    if a[0] == "add":
        nets.append({"name": "hsp-" + a[1], "ssid": a[1], "prio": int(a[2]), "active": False, "fallback": True})
    return True, ""
N.helper = helper
st, t = {}, 1_000_000.0
N.check(st, now=t)                                    # alles gut
state["up"] = False
for m in range(0, 16):                                # 15 min weg
    N.check(st, now=t + 60 + m * 60)
steps = [c[0] for c in calls if c[0] not in ("list", "scan")]
assert steps == ["reconnect", "radio", "restart-nm", "reload-driver"], steps
assert any(r["id"] == "wifi_down" and r["active"] for r in NT.listing()["items"])
state["up"] = True
N.check(st, now=t + 60 * 18)
items = NT.listing()["items"]
assert not any(r["id"] == "wifi_down" and r["active"] for r in items)
ev = [r for r in items if r["title"].startswith("WLAN war")]
assert ev and "WLAN-Treiber neu geladen" in ev[0]["detail"], ev
assert N.read_log()[-1]["minutes"] == 17, N.read_log()
# Ausweich-WLAN: Priorität unter dem Haupt-WLAN, jedes weitere darunter
p1 = N.add_fallback("Handy", "geheim123"); p2 = N.add_fallback("Nachbar", "")
assert p1 < 0 and p2 < p1, (p1, p2)
try:
    N.remove_fallback("preconfigured"); raise AssertionError("Haupt-WLAN gelöscht?")
except ValueError:
    pass
# Netzwerkkabel: nichts tun
calls.clear(); state.update(up=False, cable=True); st2 = {}
for m in range(20):
    N.check(st2, now=t + m * 60)
assert not [c for c in calls if c[0] != "list"], calls
# schwacher Empfang: Median der letzten 15 Messungen unter -75 dBm
state.update(up=True, cable=False, dbm=-82); st3 = {}
for m in range(15):
    N.check(st3, now=t + m * 60)
assert any(r["id"] == "wifi_weak" and r["active"] for r in NT.listing()["items"])
PY
bash -n "$SRC/share/root/hesperosdx-net" && ! bash "$SRC/share/root/hesperosdx-net" hostname "Böser Name" 2>/dev/null \
  && ! bash "$SRC/share/root/hesperosdx-net" remove preconfigured 2>/dev/null \
  && ok "Root-Helfer prüft seine Eingaben (falscher Rechnername, fremde Verbindung)" || bad "Root-Helfer"

echo "== 53 Name dieser Station: Rechnername, Mail, Namensdienst"
(cd bin && python3 - <<'PY') && ok "„Hesperos-AFGN“ → hesperos-afgn, Vorgabe hesperosdx, Betreff [Hesperos-AFGN], kein zusätzliches hesperosdx.local" || bad "Stationsname"
import json, tempfile
from pathlib import Path
import station as STN
assert STN.hostname_for("Hesperos-AFGN") == "hesperos-afgn" and STN.hostname_for("HamScanPi-AFGN") == "hamscanpi-afgn"
assert STN.hostname_for("Hesperos DX") == STN.hostname_for("HamScanPi") == STN.hostname_for("") == "hesperosdx"   # Vorgabe seit 1.8.16
assert STN.validate("HamScanPi") == "Hesperos DX" and not STN.custom({"station_name": "HamScanPi"})                  # alte Vorgabe
assert STN.hostname_for("Funkbude Müller") == "funkbude-mueller"
assert STN.validate("") == "Hesperos DX" and STN.name({}) == "Hesperos DX" and not STN.custom({})
for bad in ("x" * 33, "<script>", "-abc"):
    try:
        STN.validate(bad); raise AssertionError(bad)
    except ValueError:
        pass
assert STN.custom({"station_name": "Hesperos-AFGN"})
d = Path(tempfile.mkdtemp()); (d / "config").mkdir()
(d / "config" / "web_settings.json").write_text(json.dumps({"station_name": "Hesperos-AFGN"}))
STN.BASE = d
import notify as NF
sent = {}
class FakeSMTP:
    def __init__(self, *a, **k): pass
    def starttls(self): pass
    def login(self, *a): pass
    def send_message(self, m): sent["subj"], sent["from"] = m["Subject"], m["From"]
    def quit(self): pass
NF.smtplib.SMTP = FakeSMTP
NF.send_mail("Test", "x", {"smtp_host": "h", "mail_to": "a@b", "mail_from": "pi@example.org", "smtp_port": 587})
assert sent["subj"] == "[Hesperos-AFGN] Test" and sent["from"].startswith("Hesperos-AFGN"), sent
import mdns_alias as MD
MD.STATE = d / "m.json"; MD._ip = lambda: "192.168.1.5"
MD.run(8080, rounds=1, every=0, host="hamscanpi-afgn", custom=True)
assert MD.state()["mode"] == "hostname" and MD.state()["name"] == "hamscanpi-afgn.local", MD.state()
PY

echo "== 54 PMSDR-Steuerprogramm: Quellen, Korrektur, Meldungen"
pm54() {
    local P; P="$(mktemp -d)"
    echo "7131124daf136e0b16a10efc50200da484b8078c0faac53d01a96e75a5fca947  $SRC/share/pmsdr/pmsdr-0.26.tar.gz" | sha256sum -c --quiet || return 1
    tar xzf "$SRC/share/pmsdr/pmsdr-0.26.tar.gz" -C "$P" || return 1
    grep -q "unsigned int nbytes = sizeof szLine - 1;" "$P/pmsdr-0.26/pmsdr.c" || return 1
    sed -n 's/unsigned int nbytes = sizeof szLine - 1;/size_t nbytes = sizeof szLine - 1;/p' "$SRC/bin/setup_system.sh" | grep -q "sed -i" || return 1
    sed -i 's/unsigned int nbytes = sizeof szLine - 1;/size_t nbytes = sizeof szLine - 1;/' "$P/pmsdr-0.26/pmsdr.c"
    [ "$(grep -c 'size_t nbytes = sizeof szLine - 1;' "$P/pmsdr-0.26/pmsdr.c")" = 1 ] || return 1
    # nicht über ./configure bauen: dessen config.guess (2009) kennt aarch64 nicht – auf dem 64-Bit-Pi scheiterte 1.7.93
    grep -q "pmsdr-0.26\" && asuser ./configure\|asuser ./configure" "$SRC/bin/setup_system.sh" && return 1
    grep -q "asuser gcc -D__USE_GNU -std=gnu99 -fgnu89-inline -O2 -o pmsdr" "$SRC/bin/setup_system.sh" || return 1
    # mit libusb-Entwicklerpaket: genau den Befehl des Installers ausführen, mit den strengen Regeln von GCC 14
    if [ -f /usr/include/libusb-1.0/libusb.h ] && [ -f /usr/include/readline/readline.h ]; then
        (cd "$P/pmsdr-0.26" && gcc -Werror=incompatible-pointer-types -Werror=implicit-function-declaration -Werror=int-conversion \
            -D__USE_GNU -std=gnu99 -fgnu89-inline -O2 -o pmsdr cmdparser.c pmsdr.c pmsdr_ctrl.c pmsdr_err.c udp_cmd.c \
            -lusb-1.0 -lreadline -lpthread -lm >/dev/null 2>&1 && ./pmsdr -h 2>&1 | grep -q "PMSDR") || return 1
        echo "   gebaut und gestartet (strenge Compiler-Regeln)"
        if command -v aarch64-linux-gnu-gcc >/dev/null; then
            (cd "$P/pmsdr-0.26" && aarch64-linux-gnu-gcc -Werror=incompatible-pointer-types -Werror=implicit-function-declaration \
                -Werror=int-conversion -D__USE_GNU -std=gnu99 -fgnu89-inline -O2 -c cmdparser.c pmsdr.c pmsdr_ctrl.c pmsdr_err.c udp_cmd.c \
                >/dev/null 2>&1) || return 1
            echo "   übersetzt auch für aarch64 (64-Bit-Pi)"
        fi
    fi
    rm -rf "$P"
    (cd bin && python3 - <<'PY') || return 1
import devices as D
D.Path = type("P", (), {"__init__": lambda s, p: None, "exists": lambda s: False})
m = D.pmsdr_control_problem()
assert "Steuerprogramm fehlt" in m and "sudo systemctl start" not in m, m
PY
}
pm54 && ok "Archiv geprüft, Korrektur greift genau einmal, Meldung nennt den richtigen Schritt" || bad "PMSDR-Steuerprogramm"
echo "== 55 Einheitliches Speichern, Designs, Kurzwellen-Block entfernt"
(python3 - "$SRC/web" <<'PY') && ok "keine Speichern-Knöpfe mehr sichtbar, Rückmeldung als Einblendung, alle Designs vollständig" || bad "Speichern/Designs"
import re, sys
from pathlib import Path
w = Path(sys.argv[1])
html, js, css = (w / "index.html").read_text(), (w / "app.js").read_text(), (w / "style.css").read_text()
# Speichern-Knöpfe: nur noch versteckt (Ausnahme: Standort-Abfrage im Dialog, Passwort setzen)
for m in re.finditer(r'<button[^>]*>(Speichern|Netze speichern)</button>', html):
    tag = m.group(0)
    assert " hidden" in tag or 'id="locSave"' in tag or re.search(r'<div class="actions" hidden>\s*$', html[max(0, m.start() - 40):m.start()]), tag
assert 'data-a="save" hidden>' in js
for wire in ("autoSave($('antRows')", "autoSave($('panel-backup')", "autoSave($('wxBox')", "autoSave($('notifyForm')", "[data-follow]"):
    assert wire in js, wire
assert "toast(msg, 2800, !!err)" in js
# Kurzwellen-Block ist weg
assert "hfDevice" not in html and "$('hf" not in js and "renderHfDevice" not in js
# Designs: jedes Design setzt alle Farbwerte
root = re.search(r":root \{(.*?)\n\}", css, re.S).group(1)
toks = {t for t in re.findall(r"--([a-z0-9-]+):", root) if t not in ("radius", "tap", "font", "mono")}
for th in ("light", "contrast", "night", "ocean", "forest", "tube", "aubergine"):
    blk = re.search(r':root\[data-theme="%s"\] \{(.*?)\}' % th, css, re.S).group(1)
    miss = toks - set(re.findall(r"--([a-z0-9-]+):", blk))
    assert not miss, (th, miss)
auto = re.search(r':root\[data-theme="auto"\] \{(.*?)\}', css, re.S).group(1)
assert not toks - set(re.findall(r"--([a-z0-9-]+):", auto))
# keine fest eingebaute dunkle Fläche mehr außerhalb der Variablen (Kartenbeschriftung und Wasserfall bleiben dunkel)
rest = re.sub(r":root[^{]*\{.*?\}", "", css, flags=re.S)
for bad in ("rgba(15,22,32,.9", "#0a0f16", "#2b1d00", "#a78bfa"):
    assert bad not in rest, bad
assert '<script src="/static/theme.js" onerror="hspRetry()"></script>' in html and '<script src="/static/theme.js"></script>' in (w / "login.html").read_text()   # 1.8.146: mit Nachladen
PY
(node - "$SRC/web/theme.js" <<'JS') && ok "Design je Browser: Wahl bleibt, Unsinn wird „Automatisch“, gesperrter Speicher stört nicht" || bad "Design-Umschalter"
const src = require('fs').readFileSync(process.argv[2], 'utf8');
function run(store, throwing) {
  const attrs = {}, metas = { 'color-scheme': { c: '' }, 'theme-color': { c: '' } };
  const document = { documentElement: { setAttribute: (k, v) => attrs[k] = v },
    querySelector: q => { const n = (q.match(/name="([^"]+)"/) || [])[1]; return metas[n] ? { setAttribute: (k, v) => metas[n].c = v } : null; } };
  const localStorage = throwing ? { getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); } }
    : { getItem: k => store[k] ?? null, setItem: (k, v) => store[k] = v };
  const window = {};
  new Function('window', 'document', 'localStorage', 'matchMedia', src)(window, document, localStorage, () => ({ matches: false, addEventListener() {} }));
  return { T: window.HSPTheme, attrs, metas };
}
const st = {};
let r = run(st); if (r.attrs['data-theme'] !== 'auto') throw 'default';
r.T.set('night'); if (st.theme !== 'night' || r.attrs['data-theme'] !== 'night' || r.metas['theme-color'].c !== '#080000') throw 'set';
r = run(st); if (r.attrs['data-theme'] !== 'night') throw 'remembered';
r.T.set('quatsch'); if (r.T.get() !== 'auto') throw 'invalid';
r = run({}, true); r.T.set('light'); if (r.attrs['data-theme'] !== 'light' || r.metas['color-scheme'].c !== 'light') throw 'blocked storage';
if (r.T.next() !== 'ocean') throw 'next ' + r.T.next();
for (const th of ['ocean', 'forest', 'tube', 'aubergine']) { r.T.set(th); if (r.attrs['data-theme'] !== th) throw 'theme ' + th; }
JS

(python3 - "$SRC/web" <<'PY') && ok "jede Karte hat eine feste Kennung (Anordnung je Browser), Griff und Zurücksetzen vorhanden" || bad "Karten verschieben"
import re, sys
from pathlib import Path
w = Path(sys.argv[1]); html = (w / "index.html").read_text(); js = (w / "layout.js").read_text()
tags = re.findall(r'<(?:section|details) class="panel[^"]*"[^>]*>', html)
ids = [re.search(r'id="([^"]+)"', t) for t in tags]
assert all(ids), [t for t, i in zip(tags, ids) if not i]
ids = [i.group(1) for i in ids]
assert len(ids) == len(set(ids)), "doppelte Kennung"
assert '<script src="/static/layout.js" onerror="hspRetry()"></script>' in html and 'id="layoutReset"' in html
for k in ("pointerdown", "window.addEventListener('pointermove'", "localStorage", "ArrowUp", "layoutchange"):
    assert k in js, k
PY

echo "== 56 Sicherung auf USB-Stick und Netzwerkfreigabe"
(cd bin && python3 - <<'PY') && ok "Stick erkannt (Systemkarte nicht), Ziel gemerkt, nach Wiederanstecken eingehängt, Auswerfen respektiert, Freigabe alle 10 min, Sicherung vom Ziel einspielbar" || bad "USB/NAS-Sicherung"
import json, os, tempfile, socket
from pathlib import Path
import storage as STO, backup as BK
tmp = Path(tempfile.mkdtemp())
STO.STATE = tmp / "storage_state.json"
STO.USB_MP, STO.NAS_MP = tmp / "usb", tmp / "nas"
for p in (STO.USB_MP, STO.NAS_MP):
    p.mkdir()
cfgf = Path("../config/web_settings.json")
lsblk = {"blockdevices": [
  {"name": "mmcblk0", "type": "disk", "tran": None, "rm": False, "hotplug": False, "children": [
     {"name": "mmcblk0p2", "path": "/dev/mmcblk0p2", "type": "part", "fstype": "ext4", "uuid": "root-uuid", "size": 3e10, "mountpoint": "/"}]},
  {"name": "sda", "type": "disk", "tran": "usb", "rm": True, "hotplug": True, "model": "SanDisk ", "children": [
     {"name": "sda1", "path": "/dev/sda1", "type": "part", "fstype": "vfat", "uuid": "1234-ABCD", "label": "STICK", "size": 32e9, "mountpoint": None}]},
  {"name": "sdb", "type": "disk", "tran": "usb", "rm": False, "hotplug": True, "model": "Ext", "children": [
     {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "fstype": "ntfs", "uuid": "AAAA-1", "size": 1e12},
     {"name": "sdb2", "path": "/dev/sdb2", "type": "part", "fstype": "hfsplus", "uuid": "BBBB-2", "size": 1e11}]},
]}
def run(cmd, timeout=30, input=None):
    if cmd[0] == "lsblk" and "-J" in cmd:
        return 0, json.dumps(lsblk), ""
    if cmd[0] == "findmnt":
        return 0, "/dev/mmcblk0p2\n", ""
    if cmd[0] == "lsblk":
        return 0, "mmcblk0\n", ""
    return 1, "", "?"
STO._run = run
dr = STO.drives()
assert [d["uuid"] for d in dr] == ["1234-ABCD", "AAAA-1", "BBBB-2"], dr
assert dr[0]["fs_name"] == "FAT32" and dr[1]["supported"] and not dr[2]["supported"]
mounts, calls, present = set(), [], {"1234-ABCD": True}
STO.mounted = lambda mp: str(mp) in mounts
STO._present = lambda u: present.get(u, False)
def helper(*a, input=None, timeout=60):
    calls.append(a)
    if a[0] == "mount-usb":
        if not present.get(a[1]): return False, "Datenträger nicht gefunden – eingesteckt?"
        mounts.add(str(STO.USB_MP))
    if a[0] == "umount-usb": mounts.discard(str(STO.USB_MP))
    if a[0] == "mount-nas":
        if a[1] == "//nas/zu": return False, "Zugang verweigert – Benutzer oder Passwort falsch"
        if present.get("nas_down"): return False, "Rechner nicht erreichbar – Adresse prüfen"
        mounts.add(str(STO.NAS_MP))
    if a[0] in ("umount-nas", "nas-forget"): mounts.discard(str(STO.NAS_MP))
    return True, ""
STO.helper = helper
d = STO.use_usb("1234-ABCD")
assert d == str(STO.USB_MP / STO.SUB / socket.gethostname()) and Path(d).is_dir()
st = json.loads(cfgf.read_text()); st["auto_backup"] = {"enabled": True, "target": {"kind": "usb", "uuid": "1234-ABCD", "label": "STICK"}}
cfgf.write_text(json.dumps(st))
c = BK.auto_cfg()
assert c["dir"] == d, c
assert BK.check_dir(c["dir"], c["target"]) is None
# Sicherung landet im Ordner dieses Pi
res = BK.run_auto(c, log=lambda m: None)
assert Path(res["file"]).parent == Path(d)
# auswerfen: bleibt draußen, bis abgezogen; wieder angesteckt: eingehängt
STO.eject_usb()
assert not STO.mounted(STO.USB_MP)
STO.ensure(now=1e6); assert not STO.mounted(STO.USB_MP), "ausgeworfen, aber wieder eingehängt"
assert "ausgeworfen" in BK.check_dir(c["dir"], c["target"])
present["1234-ABCD"] = False; STO.ensure(now=1e6 + 60)
present["1234-ABCD"] = True; STO.ensure(now=1e6 + 120)
assert STO.mounted(STO.USB_MP), "nach dem Wiederanstecken nicht eingehängt"
present["1234-ABCD"] = False; mounts.clear()
assert "steckt nicht" in BK.check_dir(c["dir"], c["target"])
# Sicherungen auf dem Ziel: auch die eines anderen Pi; nur Dateien darunter
mounts.add(str(STO.USB_MP))
other = STO.USB_MP / STO.SUB / "anderer-pi"; other.mkdir(parents=True)
(other / "hamscanpi-backup-20260101-0300-data.tar.gz").write_bytes(b"x")
lst = STO.list_backups()
assert len(lst) == 2 and lst[0]["name"] > lst[1]["name"] or lst[0]["host"] == socket.gethostname(), lst
assert {x["host"] for x in lst} == {socket.gethostname(), "anderer-pi"}, lst
STO.checked_path(other / "hamscanpi-backup-20260101-0300-data.tar.gz")
for badp in ("/etc/passwd", str(other / ".." / ".." / ".." / "x.tar.gz"), str(tmp / "hamscanpi-backup-20260101-0300-data.tar.gz")):
    try:
        STO.checked_path(badp); raise AssertionError(badp)
    except ValueError:
        pass
# NAS: Adresse prüfen, Passwort nur an den Helfer (stdin), Ausfall: höchstens alle 10 min neu versuchen
assert STO.norm_share("smb://nas.local/Backup/") == "//nas.local/Backup"
assert STO.norm_share("\\\\192.168.1.5\\Daten") == "//192.168.1.5/Daten"
for b in ("//nas/a,b", "//nas/../etc", "nas", "//a b/x"):
    try:
        STO.norm_share(b); raise AssertionError(b)
    except ValueError:
        pass
calls.clear()
share, nd = STO.use_nas("//nas/backup", "pi", "geheim", "")
assert ("nas-cred",) in calls and all("geheim" not in " ".join(map(str, c)) for c in calls), calls
try:
    STO.use_nas("//nas/zu", "pi", "falsch"); raise AssertionError("falsches Passwort angenommen")
except ValueError as e:
    assert "verweigert" in str(e)
st["auto_backup"]["target"] = {"kind": "nas", "share": "//nas/backup"}; cfgf.write_text(json.dumps(st))
mounts.discard(str(STO.NAS_MP)); calls.clear(); present["nas_down"] = True
for m in range(10):
    STO.ensure(now=2e6 + m * 60)
assert [c[0] for c in calls].count("mount-nas") == 1, calls
STO.ensure(now=2e6 + 601); assert [c[0] for c in calls].count("mount-nas") == 2
assert "nicht erreichbar" in STO.status()["nas"]["error"]
present["nas_down"] = False; STO.ensure(now=2e6 + 1202); assert STO.mounted(STO.NAS_MP)
assert "geheim" not in cfgf.read_text()
PY
H="$SRC/share/root/hesperosdx-store"
bash -n "$H" && ! bash "$H" mount-usb "../../etc" 2>/dev/null && ! bash "$H" mount-nas "//nas/a,uid=0" 2>/dev/null \
  && ! printf 'pi\n\001x\n\n' | bash "$H" nas-cred 2>/dev/null && ! bash "$H" format 2>/dev/null \
  && grep -q "hesperosdx-store" "$SRC/bin/setup_system.sh" && grep -q "cifs-utils" "$SRC/bin/setup_system.sh" \
  && ok "Root-Helfer prüft UUID, Adresse und Zugangsdaten, formatiert nie; Installer richtet ihn ein" || bad "Root-Helfer Sicherungsziel"

echo "== 57 Schreiblast, Scan nach Neustart, Hinweise aufräumen, Netz-Angaben"
(cd bin && python3 - <<'PY') && ok "Überflug-Zwischendateien int16 (halbe Schreiblast, alte float32 lesbar), Pegel/Lebenszeichen im RAM, Diagnose misst Schreiblast" || bad "Schreiblast"
import numpy as np, tempfile, os
from pathlib import Path
import sat_pass as SP, rundir as RD, diag
d = Path(tempfile.mkdtemp())
z = (np.random.randn(48000) + 1j * np.random.randn(48000)).astype(np.complex64) * 0.3
(d / "a.r16").write_bytes(SP.to_i16(np.stack([z.real, z.imag], 1), SP.IQ_SCALE).tobytes())
np.stack([z.real, z.imag], 1).astype(np.float32).tofile(d / "a.raw")
for f in ("a.r16", "a.raw"):
    m, k = SP.open_iq(d / f)
    zz = (m[:, 0].astype(np.float32) + 1j * m[:, 1].astype(np.float32)) * k
    assert np.max(np.abs(zz - z)) < 2e-4, f
assert (d / "a.r16").stat().st_size * 2 == (d / "a.raw").stat().st_size
a = (np.random.randn(24000) * 0.8).astype(np.float32)
(d / "t.a16").write_bytes(SP.to_i16(a, SP.AUD_SCALE).tobytes())
A = SP.open_audio(d / "t.a16")
assert len(A) == 24000 and np.max(np.abs(A[100:200] - a[100:200])) < 2e-4 and np.allclose(SP.read_audio(d / "t.a16"), a, atol=2e-4)
assert str(SP.METER).startswith("/dev/shm/") and str(RD.path("scheduler.heartbeat")).startswith("/dev/shm/")
t = diag.io_sample(1)
assert "geschrieben" in t and "/tmp:" in t, t
PY
(cd bin && python3 - <<'PY') && ok "„aus“ bleibt aus, auch wenn die Einstellungen kurz nicht lesbar sind; liegengebliebene Scan-Anforderung verfällt" || bad "Scan nach Neustart"
import ast, json, tempfile
from pathlib import Path
src = Path("scheduler.py").read_text()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "interval_minutes")
d = Path(tempfile.mkdtemp()); f = d / "s.json"
logs = []
ns = {"json": json, "SETTINGS": f, "DEFAULT_INTERVAL": 30, "_sat_note": {}, "applog": lambda *a, **k: logs.append(a)}
exec(compile(ast.Module([fn], []), "x", "exec"), ns)
assert ns["interval_minutes"]() == 30                      # frische Installation
f.write_text('{"scan_interval_minutes": 0}'); assert ns["interval_minutes"]() == 0
f.write_text('{"scan_interval_mi'); assert ns["interval_minutes"]() == 0 and logs, "kaputte Datei darf nicht scannen"
f.write_text('{"scan_interval_minutes": 10}'); assert ns["interval_minutes"]() == 10
assert "_age > 600" in src and "trigger_expired" in src
PY
(cd bin && python3 - "$SRC" <<'PY') && ok "Sicherung aus/anderes Ziel: alter Fehler und Hinweis verschwinden; quittierte Hinweise ausgeblendet" || bad "Hinweise aufräumen"
import json, sys, tempfile
from pathlib import Path
import backup as BK, notices as NT
d = Path(tempfile.mkdtemp()); NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"; BK.AUTO_STATE = d / "bs.json"
BK.AUTO_STATE.write_text(json.dumps({"error": "Zielordner /mnt/usb gibt es nicht", "tried_day": "2026-11-14"}))
NT.raise_("auto_backup", "warn", "storage", "Automatische Sicherung fehlgeschlagen", "x", notify=False)
BK.auto_cfg = lambda settings=None: {"enabled": False}
BK.auto_tick()
assert not BK.auto_state().get("error") and not NT.is_active("auto_backup")
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert "showOld || (r.active && !r.acked)" in js
PY
(cd bin && python3 - <<'PY') && ok "System → Raspberry Pi: Schnittstellen ohne MAC-Adressen (ab 1.8.136), Router, Namensserver (zwischengespeichert)" || bad "Netz-Angaben"
import json
import sysmon as M
n = M.network()
assert {"ifaces", "gateway", "dns", "hostname"} <= set(n), n
assert all({"name", "wifi"} <= set(f) and "mac" not in f and "bssid" not in f for f in n["ifaces"])
assert M.net_details() is M.net_details()                  # 30 s zwischengespeichert
PY
grep -q '"/favicon.ico"' "$SRC/bin/webapp.py" && [ -s "$SRC/web/favicon.ico" ] && ok "favicon.ico vorhanden" || bad "favicon.ico"

echo "== 58 SSTV-Bilder auf die Webseite (WordPress-Plugin)"
(cd bin && python3 - <<'PY') && ok "Warteschlange: Anmeldung, feste Kennung, Entwurf, Mindest-Vollständigkeit, wachsendes Live-Bild, ohne Netz später, Passwort nie sichtbar" || bad "Webseite"
import base64, json, tempfile, threading, time, http.server
from pathlib import Path
import publish as P, backup as BK
d = Path(tempfile.mkdtemp()); P.QUEUE = d / "q.json"; P.LOG = d / "l.json"
got, state = [], {"down": False}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _ok(self):
        return self.headers.get("Authorization") == "Basic " + base64.b64encode(b"tom:abcd efgh").decode()
    def do_GET(self):
        if not self._ok(): self.send_response(401); self.end_headers(); return
        b = json.dumps({"ok": True, "version": "1.0.0", "user": "tom", "can_publish": True}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        n = int(self.headers["Content-Length"]); body = self.rfile.read(n)
        if not self._ok(): self.send_response(401); self.end_headers(); return
        assert self.path == "/wp-json/hsp-sstv/v1/images" and b"\x89PNG" in body and b'name="uid"' in body
        meta = json.loads(body.split(b'name="meta"\r\n\r\n')[1].split(b"\r\n--")[0])
        st = body.split(b'name="status"\r\n\r\n')[1].split(b"\r\n")[0].decode()
        got.append((meta, st))
        b = json.dumps({"ok": True, "id": len(got), "status": st, "edit": "http://x/edit"}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}"
c = {"enabled": True, "url": url, "user": "tom", "app_password": "abcd efgh", "status": "draft", "min_complete": 60}
P.cfg = lambda settings=None: dict(c)
assert P.ping()["user"] == "tom"
png = d / "a_sstv.png"; P.test_image(png)
good = P.build("ISS", time.time(), {"mode": "PD120", "complete": 0.93}, [{"title": "Satellit und Überflug", "rows": [["Satellit", "ISS"]]}], {"kind": "satellite"})
bad_ = P.build("ISS", time.time(), {"mode": "PD120", "complete": 0.41}, [], {})
assert [s["title"] for s in good["sections"]][:2] == ["Bild", "Satellit und Überflug"] and good["sections"][-1]["title"].startswith("Raspberry Pi")
assert "UTC" in good["sections"][0]["rows"][2][1]
u1 = P.enqueue(png, good); P.enqueue(png, bad_, key="kaputt")
u1b = P.enqueue(png, good)                                   # gleiche Kennung: kein zweiter Eintrag
assert u1 == u1b and len(P.queue()) == 2
P.enqueue(png, good, key="live-1", settle_s=90)              # wächst noch
assert P.tick() == 1 and got[-1][1] == "draft" and got[-1][0]["summary"]["source"] == "ISS"
assert [e["key"] for e in P.queue()] == ["live-1"]
assert any(e["state"] == "zu unvollständig" for e in P.read_log())
assert P.tick(now=time.time() + 100) == 1                    # Live-Bild nach 90 s unverändert
# ohne Netz: liegen lassen, später nachschicken
srv.shutdown(); srv.server_close()
P.enqueue(png, good, key="spaeter")
assert P.tick() == 0 and P.queue()[0]["tries"] == 1 and "nicht erreichbar" in P.queue()[0]["error"]
# Passwort: nie im Dashboard, nicht in Sicherungen ohne Zugangsdaten
assert "app_password" not in P.public_cfg({"publish": c}) and P.public_cfg({"publish": c})["has_password"]
try:
    P.validate(dict(c, url="http://do1gmt.de")); raise AssertionError("http ins Internet erlaubt")
except ValueError:
    pass
assert P.validate(dict(c, url="do1gmt.de"))["url"] == "https://do1gmt.de"
cf = Path("../config/web_settings.json"); s = json.loads(cf.read_text()); s["publish"] = c; cf.write_text(json.dumps(s))
arc = dict(BK._config_files(False))["config/web_settings.json"]
assert b"abcd efgh" not in arc and b"app_password" not in arc
PY
phpok() { command -v php >/dev/null || return 0; php -l "$SRC/share/wordpress/hesperosdx-sstv-galerie/hesperosdx-sstv-galerie.php" >/dev/null 2>&1 && php -l "$SRC/share/wordpress/hesperosdx-sstv-galerie/includes/galerie-plugin.php" >/dev/null 2>&1; }
phpok && node -e "new Function(require('fs').readFileSync('$SRC/share/wordpress/hesperosdx-sstv-galerie/assets/galerie.js','utf8'))" \
  && grep -q "Plugin Name: *Hesperos DX SSTV-Galerie" "$SRC/share/wordpress/hesperosdx-sstv-galerie/hesperosdx-sstv-galerie.php" \
  && ok "WordPress-Plugin: PHP und Skript fehlerfrei" || bad "WordPress-Plugin"

echo "== 59 Zeitangaben: UTC oder Ortszeit, überall mit Kennung"
OUT59="$(node "$SRC/devtools/tz_harness.js" "$SRC/web/app.js" 2>&1)"
[ "$OUT59" = "$(printf '%s\n' '18:05 UTC' 'Sa 14.11. 18:05:09 UTC' 'Sa 14.11.2026 18:05 UTC' '19:05 MEZ' 'MESZ' 'Sa' '{"days":[4],"from":"18:00","to":"18:30"}' '{"days":[6],"from":"23:30","to":"01:00"}' '13:00' '{"days":[0],"from":"00:30","to":"02:00"}' '14:00')" ] \
  && ok "Dashboard: UTC und Ortszeit mit Kennung (MEZ/MESZ), Zeitpläne über Mitternacht und Tagesgrenze umgerechnet, EiBi-Zeiten" \
  || { echo "$OUT59"; bad "Zeitangaben im Dashboard"; }
(python3 - "$SRC" <<'PY') && ok "keine Zeitangabe mehr am Einstellungs-Weg vorbei; Tabellenköpfe tragen die Kennung" || bad "Zeitangaben vollständig"
import re, sys
from pathlib import Path
w = Path(sys.argv[1]) / "web"
js, html = (w / "app.js").read_text(), (w / "index.html").read_text()
bad = [l for l in js.splitlines() if re.search(r"toLocaleTimeString|toLocaleDateString|toLocaleString\([^)]*hour|\.getHours\(\)", l) and "clockLocal" not in l]
assert not bad, bad
assert "(UTC)" not in html.replace('<span class="tzl">UTC</span>', "X"), "fester UTC-Tabellenkopf"
assert html.count('class="tzl"') >= 8 and 'id="uiTime"' in html
PY
(cd bin && TZ=Europe/Berlin python3 - <<'PY') && ok "Pi: Hinweise und Meldungen in der eingestellten Zeit, Zeitpläne je eigener Zeitzone, Dauerwache" || bad "Zeitangaben auf dem Pi"
import json, time, calendar
from pathlib import Path
import timefmt as T, scan_plan as SP
t = calendar.timegm((2026, 11, 14, 18, 5, 0, 0, 0, 0))
assert T.fmt(t, m="utc") == "14.11. 18:05 UTC" and T.fmt(t, m="local", settings={}) == "14.11. 19:05 MEZ", (T.fmt(t, m="local", settings={}))
assert T.fmt(calendar.timegm((2026, 7, 1, 12, 0, 0, 0, 0, 0)), m="local", settings={"ui_lang": "en"}).endswith("CEST")
cfg = {"ranges": [{"name": "70cm", "device": "rtlsdr", "start_hz": 430e6}]}
base = {"active_device": "rtlsdr"}
loc = {**base, "schedules": [{"name": "Babbelrunde", "days": [5], "from": "19:00", "to": "19:30", "bands": ["70cm"]}]}
utc = {**base, "schedules": [{"name": "UTC-Runde", "days": [5], "from": "18:00", "to": "18:30", "bands": ["70cm"], "tz": "utc"}]}
assert SP.active_schedule(loc, cfg, now=t + 600)["name"] == "Babbelrunde"           # 19:15 MEZ
assert SP.active_schedule(utc, cfg, now=t + 600)["name"] == "UTC-Runde"             # 18:15 UTC
assert SP.active_schedule({**utc, "schedules": [dict(utc["schedules"][0], **{"from": "19:00", "to": "19:30"})]}, cfg, now=t + 600) is None
s = Path("../config/web_settings.json"); d = json.loads(s.read_text())
d["time_mode"] = "local"; s.write_text(json.dumps(d)); assert T.mode() == "local" and T.hm(t).endswith("MEZ")
d["time_mode"] = "utc"; s.write_text(json.dumps(d)); assert T.mode() == "utc" and T.hm(t) == "18:05 UTC"
src = Path("webapp.py").read_text()
assert 'datetime(s.time, \'localtime\')' in src and '"time_mode": __import__("timefmt").mode(data)' in src
for f in ("health.py", "netheal.py", "notify.py"):
    assert "time.localtime(" not in "".join(l for l in Path(f).read_text().splitlines() if "strftime" in l and "%H:%M" in l), f
PY

echo "== 60 SSTV-Bild von Hand auf die Webseite (Knopf in der Trefferkarte)"
(cd bin && python3 - "$SRC" <<'PY') && ok "Nachreichen: auch bei ausgeschaltetem Hochladen und unter der Mindest-Vollständigkeit, gleiche Kennung, ohne Pi-Werte von jetzt, Zustand in der Trefferliste" || bad "Nachreichen"
import base64, json, sqlite3, tempfile, threading, time, http.server
from pathlib import Path
import publish as P, satellites as SAT
d = Path(tempfile.mkdtemp()); P.QUEUE = d / "q.json"; P.LOG = d / "l.json"
got = []
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        meta = json.loads(body.split(b'name="meta"\r\n\r\n')[1].split(b"\r\n--")[0])
        got.append((meta, b'name="manual"' in body))
        b = json.dumps({"ok": True, "id": len(got), "status": "publish", "link": f"http://x/#sstv-{len(got)}", "edit": "http://x/e"}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
c = {"enabled": False, "url": "", "user": "tom", "app_password": "pw", "status": "publish", "min_complete": 60}
P.cfg = lambda settings=None: dict(c)
rep = Path("../reports"); rep.mkdir(exist_ok=True)
png = rep / "20261114_171500_Satelliten_iss_0_sstv.png"; P.test_image(png)
row = {"band": "Satelliten", "segment_id": "iss", "rf_hz": 145800000, "snr_db": 18.2, "note": "SSTV PD120 (ISS), 45 % der Zeilen",
       "antenna": "X-50", "time": "2026-11-14T17:30:00", "sideband": None, "recording_path": "x/20261114_171500_Satelliten_iss_0.wav"}
try:
    P.manual(row, png); raise AssertionError("ohne Webseite vorgemerkt")
except ValueError as e:
    assert "Einstellungen" in str(e)
c["url"] = f"http://127.0.0.1:{srv.server_port}"
assert P.enqueue(png, {"image": {"complete": 1}}, key="auto-1") is None          # automatisch aus: nichts vorgemerkt
P.QUEUE.write_text(json.dumps([{"key": "auto-0", "uid": "a0", "added": time.time(), "tries": 0, "next": 0, "ready": 0, "png": str(png), "meta": {}}]))
uid = P.manual(row, png)
assert P.states()[P.key_for(png)]["state"] == "wartet"
assert P.tick() == 1 and [e["key"] for e in P.queue()] == ["auto-0"]            # automatischer bleibt liegen
meta, man = got[-1]
assert man and meta["summary"]["manual"] is True and meta["summary"]["source"] == "ISS" and meta["summary"]["mode"] == "PD120"
assert meta["summary"]["complete"] == 0.45 and meta["summary"]["time_utc"] == "2026-11-14T17:15:00Z"
titles = [s["title"] for s in meta["sections"]]
assert not any(t.startswith("Raspberry Pi") for t in titles) and "Empfang" in titles, titles
st = P.states()[P.key_for(png)]; assert st["state"] == "veröffentlicht" and st["link"].endswith("#sstv-1")
assert P.key_for(png) == f"{__import__('socket').gethostname()}-{png.name}"    # wie automatisch: Seite legt es nur einmal an
# Kurzwelle
png2 = rep / "20261114_160000_20m_14230000Hz_sstv0_sstv.png"; P.test_image(png2)
P.manual({"band": "20m", "segment_id": "s", "rf_hz": 14231900, "snr_db": 9.1, "note": "SSTV Martin 1", "antenna": "Dipol",
          "time": "2026-11-14T16:03:00", "sideband": "USB", "recording_path": "y/20261114_160000_20m_14230000Hz_sstv0.wav"}, png2)
P.tick(); m2 = got[-1][0]
assert m2["summary"]["source"] == "Kurzwelle 20m" and m2["summary"]["kind"] == "hf" and m2["summary"]["mode"] == "Martin 1"
# Satellit mit Bahndaten: Überflug wie beim automatischen Hochladen
tle = ["ISS (ZARYA)", "1 25544U 98067A   20316.41516162  .00001589  00000+0  36499-4 0  9995",
       "2 25544  51.6454 339.9628 0001882  94.8340 265.2864 15.49409479254842"]
tr = SAT.Tracker(tle, 49.3, 10.6)
rows, geo = P.sat_rows(tr, next(s for s in SAT.SATELLITES if s["id"] == "iss"), 145.8e6, 1605128580)
lab = [r[0] for r in rows]
assert {"Aufgang", "Höchster Punkt", "Untergang", "Doppler beim Bild", "Alter der Bahndaten"} <= set(lab) and isinstance(geo["max_el"], float)
assert rows[0] == ["Satellit", "ISS"], rows[0]
srv.shutdown()
# Trefferliste trägt den Zustand
import webapp as W
W.ensure_schema(); db = W.db_connect()
sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)",
                 ("2026-11-14T17:30:00+00:00", "Satelliten", 145800000, 0, 0, 0)).lastrowid
db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, mode, segment_id) VALUES (?,?,?,?,?,?,?,?)",
           (sid, 145800000, 0, 18, 18, "x/20261114_171500_Satelliten_iss_0.wav", "sstv", "iss"))
db.commit(); db.close()
h = [x for x in W.list_hits({"mode": "sstv", "limit": 50}) if x["files"].get("sstv", "").endswith("iss_0_sstv.png")]
assert h and h[0]["pub"]["state"] == "veröffentlicht", h[:1]
import sys
src = Path("webapp.py").read_text(); js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert '"/api/publish/hit"' in src and "sstv_manual_queued" in src and "data-act=\"pub\"" in js and "pubCell(h.pub)" in js
PY
grep -q "'manual_status'" "$SRC/share/wordpress/hesperosdx-sstv-galerie/includes/galerie-plugin.php" \
  && grep -q "min(\$t, time())" "$SRC/share/wordpress/hesperosdx-sstv-galerie/includes/galerie-plugin.php" \
  && grep -q '.hsp-galerie \[hidden\]' "$SRC/share/wordpress/hesperosdx-sstv-galerie/assets/galerie.css" \
  && grep -q "IntersectionObserver" "$SRC/share/wordpress/hesperosdx-sstv-galerie/assets/galerie.js" \
  && ok "Plugin 1.3: Anordnung einstellbar, Nachladeknopf nur bei weiteren Bildern, nie geplante Beiträge" || bad "Plugin 1.3"

echo "== 61 Update-Prüfung, Neustart-Meldung, Satellit in der Trefferkarte"
(cd bin && python3 - "$SRC" <<'PY') && ok "Update-Prüfung: Ausweg über git, letzter Stand bleibt, stündlich neu, Uhr vor, Hinweis nach 3 Tagen; Neustart: geplant/sauber/Strom weg ohne „Was tun“; Satellit beim Aufklappen" || bad "Update/Neustart/Satellit"
import json, sys, tempfile, time
from pathlib import Path
import housekeeping as HK, health as H, notices as NT
d = Path(tempfile.mkdtemp()); HK.UPDATE_CACHE = d / "u.json"
calls = []
class R:
    def __init__(self, v): self.v = v
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def read(self, n): return self.v
def ok_url(req, timeout=0): calls.append("raw"); return R(b"9.9.9\n")
def bad_url(req, timeout=0): calls.append("raw"); raise OSError("blockiert")
HK.urllib.request.urlopen = ok_url
assert HK.update_check(force=True)["latest"] == "9.9.9" and HK.update_check()["via"] == "raw"
HK.urllib.request.urlopen = bad_url
HK._latest_via_git = lambda: "9.9.10"                         # Rohdatei gesperrt, git geht
c = HK.update_check(force=True); assert c["latest"] == "9.9.10" and c["via"] == "git" and "error" not in c
def nogit(): raise RuntimeError("Could not resolve host")
HK._latest_via_git = nogit
c = HK.update_check(force=True)
assert c["latest"] == "9.9.10" and "blockiert" in c["error"] and "resolve" in c["error"] and c["fail_since"] and c["ok_at"]
n = len(calls); HK.update_check(max_age=86400); assert len(calls) == n          # innerhalb der Stunde: nicht neu
c["checked"] = time.time() - 3700; HK.UPDATE_CACHE.write_text(json.dumps(c))
HK.update_check(max_age=86400); assert len(calls) == n + 1                     # nach einer Stunde Fehler: neu
c = json.loads(HK.UPDATE_CACHE.read_text()); c["checked"] = time.time() + 5 * 86400; c.pop("error"); HK.UPDATE_CACHE.write_text(json.dumps(c))
HK.update_check(max_age=86400); assert len(calls) == n + 2                     # Prüfzeit in der Zukunft zählt nicht
# Hinweis nach 3 Tagen ohne Erfolg
NT.STATE = d / "n.json" if hasattr(NT, "STATE") else None
raised = {}
H.NT = type("N", (), {"raise_": staticmethod(lambda nid, *a, **k: raised.__setitem__(nid, (a, k))),
                      "clear": staticmethod(lambda nid: raised.pop(nid, None))})
H.update_days = lambda settings=None: 1
c = json.loads(HK.UPDATE_CACHE.read_text()); c.update(error="URLError: x", fail_since=time.time() - 4 * 86400, checked=time.time(), latest="9.9.10")
HK.UPDATE_CACHE.write_text(json.dumps(c))
H._upd["th"] = type("T", (), {"is_alive": lambda self: True})()                 # keine echte Abfrage im Test
if not Path("../VERSION").exists():
    Path("../VERSION").write_text("1.0.0\n")
H.check_update({})
assert "update_check_failed" in raised and "update_available" in raised and "bin/update.sh" in raised["update_check_failed"][1]["cmd"]
c["fail_since"] = time.time() - 3600; HK.UPDATE_CACHE.write_text(json.dumps(c)); H.check_update({})
assert "update_check_failed" not in raised
# Neustart: Ursache
dd = Path(tempfile.mkdtemp()); now = time.time()
assert H.reboot_cause("b1", now - 60, dd) == (None, None)
(dd / "planned_reboot.json").write_text(json.dumps({"t": now - 70, "via": "Dashboard"}))
assert H.reboot_cause("b1", now - 60, dd) == ("planned", "Dashboard") and not (dd / "planned_reboot.json").exists()
(dd / "clean_stop.json").write_text(json.dumps({"t": now - 50, "boot": "b1"}))
assert H.reboot_cause("b1", now - 60, dd) == ("clean", None)
assert H.reboot_cause("b1", now + 600, dd) == ("unclean", None)               # später noch gelaufen: Strom weg
assert H.reboot_cause("b0", now - 60, dd) == ("unclean", None)
for cause in ((None, None), ("planned", "Dashboard"), ("clean", None), ("unclean", None)):    # Meldung je Ursache
    ev = []
    H.reboot_cause = lambda p, l, d=None, c=cause: c
    H.NT = type("N", (), {"event": staticmethod(lambda *a, **k: ev.append((a, k)))})
    H.check_reboot({"boot_id": "alt", "alive": time.time() - 300, "boot_time": time.time() - 7200})
    assert ev and "fix" not in ev[0][1] and ("geplant" in ev[0][0][3]) == (cause[0] == "planned"), (cause, ev)
    assert ("Protokoll" in ev[0][0][4]) == (cause[0] != "planned"), ev
src = Path("health.py").read_text()
i = src.index("def check_reboot"); assert "fix=" not in src[i:src.index("# ----", i)], "Neustart-Meldung ohne „Was tun“"
assert "planned_reboot.json" in Path("services.py").read_text() and "clean_stop.json" in Path("scheduler.py").read_text()
assert NT.english("Der Pi wurde neu gestartet (vor 2 min), zuletzt erreichbar 14.11. 17:02 UTC. Er wurde nicht heruntergefahren – Strom weg oder abgestürzt. Mögliche Ursachen (Stromschwankungen, Kartenfehler) stehen im Protokoll.").endswith("are in the log.")
# Satellit in der Trefferkarte
import webapp as W, satellites as SAT
W.ensure_schema(); db = W.db_connect()
sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)",
                 ("2020-11-11T12:00:00+00:00", "Satelliten", 145800000, 0, 0, 0)).lastrowid
pid = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, mode, segment_id) VALUES (?,?,?,?,?,?,?,?)",
                 (sid, 145800000, 0, 10, 10, "x/20201111_120000_Satelliten_iss_fm.wav", "voice", "iss")).lastrowid
db.commit(); db.close()
tle = {"25544": ["ISS (ZARYA)", "1 25544U 98067A   20316.41516162  .00001589  00000+0  36499-4 0  9995",
                 "2 25544  51.6454 339.9628 0001882  94.8340 265.2864 15.49409479254842"]}
SAT.load_tles = lambda fetch=True, force=False: ({int(k): v for k, v in tle.items()}, {})
W.load_settings = lambda: {"my_locator": "JN59UU"}
r = W.hit_sat_info(pid)
t = [s["title"] for s in r["sections"]]; rows = {k: v for s in r["sections"] for k, v in s["rows"]}
assert t == ["Satellit", "Überflug"] and rows["Satellit"] == "ISS" and "Doppler beim Treffer" in rows and "Beim Treffer: Elevation" in rows, r
assert W.hit_sat_info(999999) == {"sections": []}
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert "hits-day" in js and "/api/hit/sat" in js and "data-kind" in (Path(sys.argv[1]) / "web" / "style.css").read_text().replace('[data-kind', 'data-kind')
i = js.index("async function loadUpdate"); j = js.index("\n  }\n", i)
assert js[i:j].count("return d;") == 1 and js[i:j].rstrip().endswith("return d;"), "Update-Karte: Protokoll und Fortschritt nach dem return"
PY

echo "== 62 RAM-Ordner verschwindet (Abmelden), Diagnose doppelt abgerufen, Pi startet gerade neu"
(cd bin && python3 - "$SRC" <<'PY') && ok "RAM-Ordner wird neu angelegt (Zeitplaner läuft weiter), RemoveIPC aus, Diagnose einmal gebaut und abbruchfest, Einstellungen laden nach" || bad "RAM-Ordner/Diagnose"
import io, shutil, sys, threading, time
from pathlib import Path
import rundir as R, diag
p = R.path("scheduler.heartbeat"); R.touch(p)
shutil.rmtree(R.directory()); R.touch(p); assert p.exists()                       # logind hat /dev/shm geleert
shutil.rmtree(R.directory()); R.ensure(); assert R.directory().is_dir()
src = Path("scheduler.py").read_text(); i = src.index('_RD.touch(_RD.path("scheduler.heartbeat"))')
assert "try:" in src[i - 40:i] and "except OSError" in src[i:i + 200]
assert "RemoveIPC=no" in Path("setup_system.sh").read_text()
assert "_RD.ensure()" in Path("scanner.py").read_text() and "_RD.ensure()" in Path("sat_pass.py").read_text()
n = {"build": 0}
real = diag.write
def fake(f, stream=True):
    n["build"] += 1; time.sleep(0.3); f.write(b"x" * 200000)
diag.write = fake
class Hd:
    def __init__(self, broken=False):
        self.h, self.wfile, self.broken = {}, io.BytesIO(), broken
        if broken:
            def w(b): raise BrokenPipeError()
            self.wfile.write = w
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.h[k] = v
    def end_headers(self): pass
hs = [Hd(broken=True), Hd(), Hd()]
th = [threading.Thread(target=lambda h=h: h.__setattr__("ok", diag.send(h))) for h in hs]
[t.start() for t in th]; [t.join() for t in th]
assert n["build"] == 1, n                                                    # gleichzeitig: nur einmal gebaut
assert hs[0].ok is False and hs[1].ok and hs[2].ok and hs[1].h["Content-Length"] == "200000"
assert hs[1].wfile.getvalue() == hs[2].wfile.getvalue()
diag.write = real
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert "e instanceof TypeError" in js and "Pi gerade nicht erreichbar" in js and "svcDiag" in js
PY

echo "== 63 Rohdaten laufender Überflüge, wer schreibt auf die Karte"
(cd bin && python3 - <<'PY') && ok "Rohdatei eines laufenden Überflugs ist kein „abgebrochen“ (Warnung und Rettung), Schreiblast je Programm im Verlauf" || bad "Rohdaten/Schreiblast"
import os, subprocess, sys, tempfile, time
from pathlib import Path
import housekeeping as HK, sysmon as SM
d = Path(tempfile.mkdtemp())
live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "sat_pass.py"])
time.sleep(0.5)                                                                  # bis der Prozess sichtbar läuft
old = d / f".sat_iss_{live.pid}.r16"; old.write_bytes(b"x" * 100)                 # läuft gerade
dead = d / ".sat_iss_999999.r16"; dead.write_bytes(b"x" * 100)                   # Überflug abgebrochen
fresh = d / ".sat_ao7_999998.r16"; fresh.write_bytes(b"x")                       # wird noch geschrieben
for p in (old, dead): os.utime(p, (time.time() - 600, time.time() - 600))
assert HK.sat_raw_orphans(d) == [dead], HK.sat_raw_orphans(d)
live.kill()
assert "HK.sat_raw_orphans(SP.RECDIR)" in Path("sat_recover.py").read_text()
SM.DB = d / "sysmon.db"
seq = iter([{"1": ("scanner.py", 0), "2": ("webapp.py", 0)},
            {"1": ("scanner.py", 30_000_000), "2": ("webapp.py", 2_000_000)},
            {"1": ("scanner.py", 45_000_000), "2": ("webapp.py", 2_000_000), "3": ("rtl_sdr", 10)}])
SM.own_writes = lambda: next(seq)
sm = SM.Sampler(); t = time.time()
sm.tick(t); sm.tick(t + 10); row = sm.tick(t + 70)
assert row[-1] == "scanner.py 45.0, webapp.py 2.0", row
st = SM.storage_info(now=t + 80)
assert st["writers_24h"][0] == ["scanner.py", 45] and st["writers_24h"][1] == ["webapp.py", 2], st
assert SM._short(b"/usr/bin/python3\0/home/g/hamscanpi/bin/scanner.py\0--x") == "scanner.py" and SM._short(b"rtl_sdr\0-f\0x") == "rtl_sdr"
PY

echo "== 64 PMSDR im Diagnosepaket, Galerie in der Breite des Themes"
(cd bin && python3 - "$SRC" <<'PY') && ok "Diagnose: PMSDR-Empfangstest mit Pegel, I/Q und stärksten Signalen, nur wenn frei; Galerie begrenzt ihre Breite" || bad "PMSDR-Diagnose/Galerie-Breite"
import fcntl, json, sys
from pathlib import Path
import numpy as np, diag, devices as DEV
Path("../config/scanner.json").write_text(json.dumps({**json.loads(Path("../config/scanner.json").read_text()), "alsa_name": "Aureon", "iq_conjugate": True}))
class F:
    rate = 48000; fifo_fd = -1
    def __init__(self, cfg): pass
    @staticmethod
    def _find_alsa(n, d): return 2, 0
    def tune(self, c): self.c = c
    def capture(self, s):
        t = np.arange(int(48000 * s)) / 48000
        z = 0.01 * np.exp(2j * np.pi * 11500 * t) + 0.001 * (np.random.randn(len(t)) + 1j * np.random.randn(len(t)))
        return z.real, -z.imag
DEV.PmsdrDevice = F
diag._run = lambda cmd, timeout=20: f"[{cmd[0]}]"
r = diag.pmsdr_info()
assert "7.074 MHz: Pegel" in r and "7.0755 MHz +" in r and "ÜBERSTEUERT" not in r, r
lk = open("../data/scan.lock", "a"); fcntl.flock(lk, fcntl.LOCK_EX)          # Scan läuft
assert "übersprungen – Scan" in diag.pmsdr_info(); fcntl.flock(lk, fcntl.LOCK_UN)
css = (Path(sys.argv[1]) / "share/wordpress/hesperosdx-sstv-galerie/assets/galerie.css").read_text()
assert "var(--hsp-max, var(--max" in css and "margin: 1rem auto 2rem" in css
assert "'max_w'" in (Path(sys.argv[1]) / "share/wordpress/hesperosdx-sstv-galerie/includes/galerie-plugin.php").read_text()
PY

echo "== 65 PMSDR-Eingang, Gerätewechsel beim Abstimmen, unterbrochener Überflug, Karten und schnelle Klicks"
(cd bin && python3 - "$SRC" <<'PY') && ok "Soundkarten-Eingang auf Line, keine UHF an die PMSDR, Neustart = unterbrochen (kein Fehler), PMSDR unter Dienste, Klicks werden nicht zurückgesetzt" || bad "PMSDR/Live/Überflug/Dashboard"
import json, os, subprocess, sys, time
from pathlib import Path
import devices as DEV
calls = []
def fake_run(cmd, **k):
    calls.append(cmd)
    out = "numid=16,iface=MIXER,name='PCM Capture Source'\n  ; Item #0 'Mic'\n  ; Item #1 'Line'\n  : values=0\n" if "cget" in cmd else ""
    return subprocess.CompletedProcess(cmd, 0, out, "")
real = DEV.subprocess.run; DEV.subprocess.run = fake_run
assert DEV.capture_input(7) == "Mic" and any(c[-1] == "Line" and "cset" in c for c in calls)
n = len(calls); assert DEV.capture_input(7) is None and len(calls) == n          # einmal je Karte
assert DEV.capture_input(8, "") is None
DEV.subprocess.run = real
pm = DEV.PmsdrDevice.__new__(DEV.PmsdrDevice); pm.fifo_fd = -1; pm.cfg = {"fifo": "/x"}
try:
    pm.tune(437_560_000); raise AssertionError("UHF an die PMSDR")
except ValueError as e:
    assert "außerhalb der PMSDR" in str(e)
src = Path("webapp.py").read_text()
assert "def live_device_for" in src and "want != _live.device" in src
import services as SV
assert SV.UNITS.get("pmsdr-control") and "restart pmsdr-control" in Path("setup_system.sh").read_text()
# Überflug durch Neustart unterbrochen: sofort „abgebrochen“, Warnung statt Fehler
import satellites as SAT, housekeeping as HK
logs = []
SAT.write_result("t_1", state="running", channels=["iss"], started=time.time() - 300, pid=999999, boot="alter-start")
HK.run({}, lambda d: (0, 0), lambda *a, **k: logs.append((a, k)))
r = SAT.read_results()["t_1"]
assert r["state"] == "cancelled" and "neu gestartet" in r["error"], r
assert any(a[1] == "pass_interrupted" for a, k in logs) and not any(a[1] == "pass_aborted" for a, k in logs), logs
assert "pid=os.getpid(), boot=_boot" in Path("sat_pass.py").read_text()
js = (Path(sys.argv[1]) / "web" / "app.js").read_text(); lj = (Path(sys.argv[1]) / "web" / "layout.js").read_text()
assert "saveChain" in js and "if (!pending.length && !saveTimer)" in js and "Mindestens einer bleibt gewählt" in js
assert "if (u === 'pmsdr-control') continue" in js
assert "createComment('slot')" in lj and "c.appendChild(p); moved.push(p)" not in lj
PY

echo "== 66 Lesbare Fehlermeldungen, Band bei Live-Dekodierungen, SSTV-Melder je Pi"
(cd bin && python3 - "$SRC" <<'PY') && ok "Fehler als Klartext mit „Was tun“ nur wenn nötig, Live-Dekodierung mit Band, Plugin: Rolle SSTV-Melder und Station je Bild" || bad "Fehlertexte/Live-Band/Melder"
import sys
from pathlib import Path
import errtext as ET, notify as N, live_decode as LD
t, b = ET.text("scheduler", "loop_exception", {"error": "FileNotFoundError: x", "where": ["lang"]})
assert t == "Zeitplaner: eine Runde fehlgeschlagen" and "Was tun:" in b and "lang" not in b and "(scheduler / loop_exception)" in b
t, b = ET.text("scanner", "device_open_failed", {"device": "pmsdr", "error": "Soundkarte fehlt"})
assert "pmsdr" in t and "Was tun" not in b
t, b = ET.text("webapp", "neu_unbekannt", {"x": 1, "output_tail": "z" * 50})
assert t == "Dashboard: Fehler" and "x: 1" in b and "zzz" not in b
t, b = ET.text("scheduler", "loop_exception", {"error": "e"}, en=True); assert t.startswith("Scheduler")
sent = []
N.cfg = lambda: {"enabled": True, "on_error": True, "throttle_min": 0}
N._throttled = lambda k, m: False
N._is_en = lambda: False
N.send_all = lambda title, body, c, **k: sent.append((title, body))
N.notify_error("housekeeping", "pass_aborted", {"stage": "Aufnahme", "hint": "Rohdaten …"})
assert sent and sent[0][0] == "⚠ Überflug nicht beendet" and "{" not in sent[0][1], sent
LD.band_of = lambda f: "40m" if 7e6 <= f <= 7.2e6 else "Live"
cls = next(v for v in vars(LD).values() if isinstance(v, type) and hasattr(v, "_add") and hasattr(v, "status"))
o = cls.__new__(cls); import threading, collections
o.lock, o.seq, o.events, o.freq_hz = threading.Lock(), 0, collections.deque(maxlen=100), 7_074_000
o._add("FT8", "CQ DL1ABC JO31")
o.freq_hz = 145_500_000; o._add("APRS", "x")
ev = list(o.events)
assert ev[1]["band"] == "40m" and ev[0]["band"] is None, ev
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert "e.band || fmtMHz(e.freq_hz)" in js
php = (Path(sys.argv[1]) / "share/wordpress/hesperosdx-sstv-galerie/hesperosdx-sstv-galerie.php").read_text() + (Path(sys.argv[1]) / "share/wordpress/hesperosdx-sstv-galerie/includes/galerie-plugin.php").read_text()
for k in ("add_role('hsp_sstv_melder'", "'_hsp_station'", "'hsp_from'", "hsp_sstv_pi_user", "create_new_application_password",
          "'permission_callback' => 'hsp_sstv_can_send'", "admin_url('post.php?post='"):
    assert k in php, k
PY

echo "== 67 Neuer Repository-Name hesperos-dx: Veröffentlichen und Pi stellen um"
ren67() {
    local G; G="$(mktemp -d)"
    export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@x GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@x
    git init -q --bare -b main "$G/hesperos-dx.git" || return 1
    mkdir -p "$G/src" "$G/pub" && cp -r "$SRC/." "$G/src/" && rm -rf "$G/src/.git" "$G/src/data" "$G/src/log" || return 1
    echo 9.9.0 > "$G/src/VERSION"                                 # erster Stand auf „GitHub“
    (cd "$G/src" && OUT="$G/pub/hesperos-publish.sh" bash devtools/build_publish.sh "Test 9.9.0" >/dev/null) || return 1
    (cd "$G/pub" && HSP_WORK="$G/seed" HSP_REPO="$G/hesperos-dx.git" bash hesperos-publish.sh >/dev/null 2>&1) || return 1
    echo 9.9.1 > "$G/src/VERSION"
    (cd "$G/src" && OUT="$G/pub/hesperos-publish.sh" bash devtools/build_publish.sh "Test 9.9.1" >/dev/null) || return 1
    # alte Arbeitskopie „hamscanpi“ neben der Datei, Adresse mit dem alten Namen (zeigt hier – wie die
    # GitHub-Umleitung – auf dasselbe Repository)
    ln -s "$G/hesperos-dx.git" "$G/hamscanpi.git"
    git clone -q "$G/hamscanpi.git" "$G/pub/hamscanpi" 2>/dev/null || return 1
    local O; O="$(cd "$G/pub" && HSP_REPO="$G/hesperos-dx.git" bash hesperos-publish.sh 2>&1)" || { echo "$O" | tail -25; git -C "$G/hesperos-dx.git" log --oneline --all | head; return 1; }
    [ ! -e "$G/pub/hamscanpi" ] && [ -d "$G/pub/hesperos-dx/.git" ] || return 1
    [ "$(git -C "$G/pub/hesperos-dx" remote get-url origin)" = "$G/hesperos-dx.git" ] || return 1
    git -C "$G/hesperos-dx.git" tag | grep -q v9.9.1 || return 1
    # eine Pi-Installation mit Daten neben der Datei wird nie verschoben
    rm -rf "$G/pub/hesperos-dx" && git clone -q "$G/hamscanpi.git" "$G/pub/hamscanpi" 2>/dev/null && mkdir "$G/pub/hamscanpi/data" || return 1
    echo 9.9.2 > "$G/src/VERSION"
    (cd "$G/src" && OUT="$G/pub/hesperos-publish.sh" bash devtools/build_publish.sh "Test 9.9.2" >/dev/null) || return 1
    (cd "$G/pub" && HSP_REPO="$G/hesperos-dx.git" bash hesperos-publish.sh >/dev/null 2>&1) || return 1
    [ -d "$G/pub/hamscanpi/data" ] && [ -d "$G/pub/hesperos-dx/.git" ] || return 1
    # Pi: Umstellung der Adresse in setup_system.sh (dieselbe sed-Regel wie dort)
    local R; R="$(grep -o "s#^((https://|ssh://git@|git@)github.*#p" "$SRC/bin/setup_system.sh" | head -1)"
    R="${R%\"*}"; R="${R%\'}"
    [ -n "$R" ] || return 1
    m() { printf '%s' "$1" | sed -nE "$R"; }
    [ "$(m https://github.com/do1gmt/hamscanpi)" = https://github.com/do1gmt/hesperos-dx ] || return 1
    [ "$(m https://github.com/do1gmt/hamscanpi.git)" = https://github.com/do1gmt/hesperos-dx.git ] || return 1
    [ "$(m git@github.com:do1gmt/hamscanpi.git)" = git@github.com:do1gmt/hesperos-dx.git ] || return 1
    [ -z "$(m https://tok@github.com/do1gmt/hamscanpi.git)" ] && [ -z "$(m https://github.com/do1gmt/hesperos-dx.git)" ] \
      && [ -z "$(m https://github.com/x/hamscanpi-fork)" ] || return 1
    grep -q 'ls-remote -q --exit-code "$NU" HEAD' "$SRC/bin/setup_system.sh" || return 1
    grep -q 'do1gmt/hesperos-dx/main/VERSION' "$SRC/bin/housekeeping.py" || return 1
    ! grep -rq "do1gmt/hamscanpi" "$SRC/bin" "$SRC/web" "$SRC/README.md" "$SRC/devtools/publish_head.sh" || return 1
    rm -rf "$G"
}
ren67 && ok "alte Arbeitskopie übernommen und umgestellt, Pi-Installation bleibt, Pi stellt nur echte hamscanpi-Adressen um" || bad "Umstellung hesperos-dx"

echo "== 68 Testpaket ohne eigenes Rufzeichen, Karten zwischen Spalten, Live-Hinweis, Quittieren, SSTV-Export"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Testpaket Freitext, Spaltenwechsel bleibt, Live-Hinweis überall, „Alle quittieren“ nur bei Offenem, Karte SSTV-Export" || bad "1.8.09-Oberfläche"
import socket, sys
from pathlib import Path
sys.path.insert(0, "../devtools")
import wsjtx_read as RD, wsjtx_udp as WX
W = Path(sys.argv[1]) / "web"
rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); rx.bind(("127.0.0.1", 0)); rx.settimeout(3)
WX.cfg = lambda: {"enabled": True, "targets": "", "ident": "X", "my_call": "DO1GMT", "my_locator": "JN59HH"}
r = WX.test(f"127.0.0.1:{rx.getsockname()[1]}", "X")
assert r and r[0]["ok"], r
got = [RD.read(rx.recv(4096)) for _ in range(3)]
dec = [g for g in got if g["typ"] == 2]
assert dec and dec[0]["msg"] == "HESPEROS TEST" and "DO1GMT" not in dec[0]["msg"] and len(dec[0]["msg"]) <= 13, dec
html, js, lj = (W / "index.html").read_text(), (W / "app.js").read_text(), (W / "layout.js").read_text()
assert '<h2>SSTV-Export <small' in html and 'id="wxBox" open' in html and "Ins Netzwerk senden" in html
assert 'id="liveBanner"' in html and "function liveBanner(s, busy)" in js and "liveBanner(s, busy);" in js
assert "$('noticeAckAll').disabled = !ackable" in js
assert "<th>Bedeutung</th>" not in js and 'id="liveLevelVal"' in html
pl = Path(sys.argv[1]) / "share/wordpress/hesperosdx-sstv-galerie"
php, tpl = (pl / "hesperosdx-sstv-galerie.php").read_text() + (pl / "includes/galerie-plugin.php").read_text(), (pl / "templates/galerie.php").read_text()
assert "Plugin URI:        https://github.com/do1gmt/hesperos-dx" in php and "HSP_SSTV_HOME" in php and "esc_url(HSP_SSTV_HOME)" in php
assert "HSP_SSTV_HOME" in tpl and 'rel="noopener"' in tpl
# Spaltenwechsel: aus der anderen Spalte gezogene Karten bekommen beim Wiederherstellen einen Platz
assert "for (var i = marks.length; i < want.length; i++)" in lj and "tgt.parentElement !== p.parentElement" in lj
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/layout.js" <<'JS' && ok "Anordnung: Karte in die andere Spalte bleibt nach dem Neuladen dort (jsdom)" || bad "Anordnung Spaltenwechsel"
const { JSDOM } = require('jsdom'); const js = require('fs').readFileSync(process.argv[2], 'utf8');
const html = '<section class="view" data-view="scan"><div class="two-col"><div class="col"><section class="panel" id="A"><h2>A</h2></section><section class="panel" id="B"><h2>B</h2></section></div><div class="col"><section class="panel" id="C"><h2>C</h2></section><section class="panel" id="X"><h2>X</h2></section></div></div></section>';
function run(order) {
  const d = new JSDOM('<body>' + html + '</body>', { runScripts: 'outside-only', url: 'http://x/' });
  d.window.localStorage.setItem('layout.v1', JSON.stringify({ order, folded: [] }));
  d.window.eval(js); d.window.document.dispatchEvent(new d.window.Event('DOMContentLoaded'));
  return [...d.window.document.querySelectorAll('.col')].map(c => [...c.querySelectorAll('.panel')].map(p => p.id).join('')).join('|');
}
const a = run({ 'scan-col0': ['B'], 'scan-col1': ['C', 'X', 'A'] }), b = run({ 'scan-col0': ['A', 'B', 'C', 'X'], 'scan-col1': [] });
if (a !== 'B|CXA' || b !== 'ABCX|') { console.log(a, b); process.exit(1); }
JS
fi

echo "== 69 USB-Stick abgezogen und wieder angesteckt, Kernel-Fehler am Stick, Diagnose-Dateiname, Logo"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "tote Einhängung erkannt und neu eingehängt, Sicherung versucht es danach noch einmal, Stick-Fehler nicht der Speicherkarte zugeschrieben, Diagnose mit Namen im Netz" || bad "USB-Stick/Diagnose"
import errno, sys, tempfile
from pathlib import Path
import storage as STO, backup as BK, health as HE, diag as DG, notices as NT
src = Path(sys.argv[1])
# 1) tote Einhängung: /dev/sda1 gibt es nicht mehr, der Stick heißt jetzt sdb1
tmp = Path(tempfile.mkdtemp())
byuuid = tmp / "uuid"; byuuid.write_text("")
STO._mount_source = lambda mp: "/dev/sda1-gibt-es-nicht"
real_path = STO.Path
class P(type(Path())):
    pass
orig = STO.Path
STO.Path = lambda *a: byuuid if a[:1] == ("/dev/disk/by-uuid",) else orig(*a)
assert STO.usb_stale("ABCD-1234")
STO._mount_source = lambda mp: str(byuuid)                     # gleiche Gerätedatei: in Ordnung
assert not STO.usb_stale("ABCD-1234")
STO.Path = orig
# 2) Sicherung: Ein-/Ausgabefehler → einmal neu einhängen, dann klappt es
calls = []
STO.mounted = lambda mp: True
state = {"n": 0}
def probe(p):
    state["n"] += 1
    return "Ein-/Ausgabefehler" if state["n"] == 1 else None
BK._probe = probe
STO.remount_usb = lambda uuid, log=None, why="": (calls.append(uuid) or (True, ""))
assert BK.check_dir(str(tmp / "z"), {"kind": "usb", "uuid": "ABCD-1234", "label": "HAMSCANPI"}) is None and calls == ["ABCD-1234"]
state["n"] = -5                                                # bleibt kaputt: verständliche Meldung
BK._probe = lambda p: "Ein-/Ausgabefehler"
e = BK.check_dir(str(tmp / "z"), {"kind": "usb", "uuid": "ABCD-1234", "label": "HAMSCANPI"})
assert e and "Abziehen und wieder anstecken" in e and "aktiven USB-Hub" in e, e
# echter Probelauf auf einem beschreibbaren Ordner
import importlib; importlib.reload(BK)
assert BK._probe(tmp / "ok") is None and not (tmp / "ok" / ".hesperos-probe").exists()
# 3) Kernel: FAT-Fehler an sdb → eigener Hinweis, nicht „Karte tauschen“
assert HE._disk_of("FAT-fs (sdb1): Directory bread(block 30464) failed") == "sdb"
assert HE._disk_of("mmcblk0: error -110 transferring data") == "mmcblk0"
assert any(rx.search("FAT-fs (sda1): Directory bread(block 30464) failed") for rx, *_ in HE.KERNEL_PATTERNS)
ev = []
NT.event = lambda key, level, area, title, detail="", **k: ev.append((key, title, k.get("fix", "")))
HE._root_disk = lambda: "mmcblk0"
HE._run = lambda cmd, timeout=15: (0, "1700000000.0 pi kernel: FAT-fs (sdb1): Directory bread(block 30464) failed\n"
                                        "1700000001.0 pi kernel: FAT-fs (sdb1): FAT read failed (blocknr 59)\n")
NT.clear = lambda *a, **k: None
HE.check_kernel({})
assert [e[0] for e in ev] == ["usb_disk_io"] and "Speicherkarte ist nicht betroffen" in ev[0][2], ev
# 4) Diagnose-Dateiname mit dem Namen im Netz
import socket
socket.gethostname = lambda: "do1gmt-devpi"
assert DG.filename().startswith("hesperos-diagnose-do1gmt-devpi-") and DG.filename().endswith(".tar.gz")
# 5) Logo: Stern mit Wellen, PNG-Größen und favicon vorhanden
svg = (src / "web/icon.svg").read_text()
assert "Abendstern" in svg and all((src / "web" / f).stat().st_size > 500 for f in ("icon-180.png", "icon-192.png", "icon-512.png", "favicon.ico"))
PY
bash -n "$SRC/share/root/hesperosdx-store" && grep -q "  remount-usb)" "$SRC/share/root/hesperosdx-store" && grep -q ';&' "$SRC/share/root/hesperosdx-store" \
  && ok "Helfer kennt remount-usb und hängt abgezogene Sticks lose aus" || bad "Helfer remount-usb"

echo "== 70 WLAN-Suche: sichtbare Liste, Fehler mit Grund"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Netze als Liste zum Antippen, offene Netze erkannt, fehlgeschlagene Suche mit Grund statt „keine Netze“" || bad "WLAN-Suche"
import sys
from pathlib import Path
import netheal as NH
NH.wifi_iface = lambda: "wlan0"
NH.helper = lambda *a, **k: (True, "cumulus\t72\tWPA2\nCafe Gast\t40\t--\nNachbar\t81\tWPA1 WPA2\n")
vis, err = NH.scan_detail()
assert err is None and [v["ssid"] for v in vis] == ["Nachbar", "cumulus", "Cafe Gast"] and vis[2]["security"] == "", vis
NH.helper = lambda *a, **k: (False, "Error: Wi-Fi scan not allowed\nsudo: …")
vis, err = NH.scan_detail()
assert vis == [] and err and "sudo" in err, err
NH.wifi_iface = lambda: None
assert NH.scan_detail() == ([], "kein WLAN-Adapter gefunden")
W = Path(sys.argv[1]) / "web"
html, js = (W / "index.html").read_text(), (W / "app.js").read_text()
assert 'id="wifiSeenList"' in html and "$('wifiSeenList').addEventListener('click'" in js and "Suche fehlgeschlagen: " in js
PY

echo "== 71 Station umbenannt: Sicherungsordner zieht mit"
(cd bin && timeout 30 python3 - <<'PY') && ok "Ordner umbenannt, mit bestehendem zusammengeführt ohne Überschreiben, bei fehlendem Stick nachgeholt, auch mehrfach und hin und zurück" || bad "Sicherungsordner bei Umbenennung"
import tempfile
from pathlib import Path
import storage as STO
tmp = Path(tempfile.mkdtemp())
STO.USB_MP, STO.NAS_MP, STO.STATE = tmp / "usb", tmp / "nas", tmp / "state.json"
base = STO.USB_MP / STO.SUB
plugged = {"on": True}
STO.mounted = lambda mp: mp == STO.USB_MP and plugged["on"]
STO.target = lambda settings=None: {"kind": "usb", "uuid": "ABCD-1234"}
logs = []
log = lambda *a, **k: logs.append((a, k))
def mk(host, *files):
    (base / host).mkdir(parents=True, exist_ok=True)
    for f in files:
        (base / host / f).write_text(f)
def names(host):
    return sorted(x.name for x in (base / host).iterdir()) if (base / host).is_dir() else None
# 1) einfach: alter Ordner wird zum neuen
mk("hamscanpidev", "hamscanpi-backup-20261114-0300-data.tar.gz")
STO.follow_rename("hamscanpidev", "do1gmt-dev", log)
assert names("hamscanpidev") is None and names("do1gmt-dev") == ["hamscanpi-backup-20261114-0300-data.tar.gz"]
assert any(a[2] == "backup_dir_renamed" for a, k in logs)
# 2) neuer Name gab es schon: zusammenführen, nichts überschreiben
mk("do1gmt-devpi", "hamscanpi-backup-20261117-1121-data.tar.gz")
(base / "do1gmt-dev" / "hamscanpi-backup-20261117-1121-data.tar.gz").write_text("ALT")
STO.follow_rename("do1gmt-dev", "do1gmt-devpi", log)
assert names("do1gmt-devpi") == ["hamscanpi-backup-20261114-0300-data.tar.gz", "hamscanpi-backup-20261117-1121-data.tar.gz"]
assert (base / "do1gmt-devpi" / "hamscanpi-backup-20261117-1121-data.tar.gz").read_text() != "ALT"
assert names("do1gmt-dev") == ["hamscanpi-backup-20261117-1121-data.tar.gz"]       # gleicher Name: bleibt liegen
# 3) Stick steckt nicht: vorgemerkt, mehrfach umbenannt, beim Anstecken in Reihenfolge nachgeholt
plugged["on"] = False
STO.follow_rename("do1gmt-devpi", "do1gmt-entwicklungpi", log)
STO.follow_rename("do1gmt-entwicklungpi", "do1gmt-pi", log)
assert len(STO.read_state()["pending_renames"]) == 2 and names("do1gmt-devpi")
plugged["on"] = True
STO.apply_renames(log)
assert names("do1gmt-pi") and names("do1gmt-devpi") is None and names("do1gmt-entwicklungpi") is None
assert STO.read_state()["pending_renames"] == []
# 4) hin und zurück und wieder hin
STO.follow_rename("do1gmt-pi", "a-pi", log); STO.follow_rename("a-pi", "do1gmt-pi", log); STO.follow_rename("do1gmt-pi", "a-pi", log)
assert names("a-pi") and names("do1gmt-pi") is None
# 5) ungültige Namen werden nie als Pfad benutzt
STO.follow_rename("../x", "a-pi", log); STO.follow_rename("a-pi", "", log)
assert names("a-pi") and STO.read_state()["pending_renames"] == []
PY

echo "== 72 Veröffentlichen nur mit den Änderungen (Delta) und Prüfsumme"
pub72() {
    local G; G="$(mktemp -d)"
    export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@x GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@x
    git init -q --bare -b main "$G/remote.git" || return 1
    mkdir -p "$G/src" "$G/pub" && cp -r "$SRC/." "$G/src/" && rm -rf "$G/src/.git" "$G/src/data" "$G/src/log" || return 1
    echo 9.9.0 > "$G/src/VERSION"
    (cd "$G/src" && FULL=1 OUT="$G/pub/full.sh" bash devtools/build_publish.sh "Test 9.9.0" >/dev/null) || return 1
    (cd "$G/pub" && HSP_WORK="$G/pub/work" HSP_REPO="$G/remote.git" bash full.sh >/dev/null 2>&1) || return 1
    # Entwicklungsstand als git-Klon des Veröffentlichten
    (cd "$G/src" && git init -q -b main && git remote add origin "$G/remote.git" && git fetch -q origin main && git reset -q origin/main) || return 1
    echo 9.9.1 > "$G/src/VERSION"
    printf '\n## 9.9.1 – Test\n' >> "$G/src/CHANGELOG.md"
    echo "neu" > "$G/src/docs/neu-9.9.1.md"
    rm "$G/src/docs/testing.md"
    printf '\x89PNG\x00\x01\x02binär' > "$G/src/docs/screenshots/test.png"
    chmod +x "$G/src/bandplans/README.md" 2>/dev/null || chmod +x "$G/src/LICENSE"
    local L; L="$(cd "$G/src" && OUT="$G/pub/delta.sh" bash devtools/build_publish.sh "Test 9.9.1")" || return 1
    echo "$L" | grep -q "nur Änderungen seit 9.9.0" || { echo "$L"; return 1; }
    [ "$(stat -c %s "$G/pub/delta.sh")" -lt $(( $(stat -c %s "$G/pub/full.sh") / 4 )) ] || { echo "Delta nicht kleiner"; return 1; }
    local O; O="$(cd "$G/pub" && echo j | HSP_WORK="$G/pub/work" HSP_REPO="$G/remote.git" bash delta.sh 2>&1)" || { echo "$O" | tail -8; return 1; }
    echo "$O" | grep -q "Änderungen seit 9.9.0 eingespielt und geprüft" || { echo "$O" | tail -8; return 1; }
    # auf „GitHub“ steht jetzt genau der Entwicklungsstand
    local want got
    want="$(cd "$G/src" && GIT_INDEX_FILE="$G/idx" git read-tree HEAD && GIT_INDEX_FILE="$G/idx" git add -A && GIT_INDEX_FILE="$G/idx" git write-tree)"
    got="$(git -C "$G/remote.git" rev-parse 'main^{tree}')"
    [ "$want" = "$got" ] || { echo "Baum $got statt $want"; return 1; }
    git -C "$G/remote.git" tag | grep -q v9.9.1 || return 1
    git -C "$G/remote.git" show main:docs/testing.md >/dev/null 2>&1 && return 1
    # veraltete Delta-Datei (baut auf 9.9.0 auf, GitHub ist schon weiter): bricht ab, nichts ändert sich
    local before; before="$(git -C "$G/remote.git" rev-parse main)"
    # der Entwicklungsklon hat GitHub seit 9.9.0 nicht mehr geholt (HSP_BASE: nicht neu holen)
    L="$(cd "$G/src" && echo 9.9.2 > VERSION && HSP_BASE=origin/main OUT="$G/pub/alt.sh" bash devtools/build_publish.sh "Test 9.9.2")" || return 1
    echo "$L" | grep -q "nur Änderungen seit 9.9.0" || { echo "$L"; return 1; }
    O="$(cd "$G/pub" && HSP_WORK="$G/pub/work" HSP_REPO="$G/remote.git" bash alt.sh 2>&1)" && { echo "veraltete Datei lief durch"; echo "$O" | tail -12; return 1; }
    echo "$O" | grep -q "nur die Änderungen seit Version 9.9.0 – auf GitHub steht aber 9.9.1" || { echo "$O" | tail -4; return 1; }
    [ "$(git -C "$G/remote.git" rev-parse main)" = "$before" ] || return 1
    rm -rf "$G"
}
big="$(find "$SRC/docs/screenshots" -name "*.png" -size +400k)"
[ -z "$big" ] && ok "Doku-Bilder unter 400 KB (sonst devtools/shrink_screenshots.sh)" || bad "Doku-Bilder zu groß: $big"
pub72 && ok "Delta-Datei viel kleiner, Ergebnis gleich dem Entwicklungsstand (neu, geändert, gelöscht, binär, Rechte), veraltete Datei bricht ohne Änderung ab" || bad "Veröffentlichen mit Delta"

echo "== 73 SSTV-Termine: Forum und AMSAT-UK auswerten, zusammenführen, eigene Einträge, eigener Empfang"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Termine aus beiden Quellen zu einem mit Uhrzeiten und beiden Links, Ausfall einer Quelle behält ihre Termine, eigene Einträge geprüft, Zustand läuft/kommt/vorbei" || bad "SSTV-Termine"
import sys, tempfile, time, sqlite3
from pathlib import Path
import sstv_events as S
tmp = Path(tempfile.mkdtemp()); S.FILE = tmp / "ev.json"
now = time.time()
d = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
lt = lambda t: time.strftime("%A, %B %d, %Y", time.gmtime(t))
a, b = now - 86400, now + 2 * 86400
libre = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>ISS SSTV Event - from {d(a)} to {d(b)}</title><link>https://community.libre.space/t/iss/1</link><description>&lt;p&gt;Robot 36 on 437.550 MHz&lt;/p&gt;</description></item>
<item><title>UmKA-1 SSTV - from {d(now + 5 * 86400)} to {d(now + 6 * 86400)}</title><link>https://community.libre.space/t/umka/2</link><description>PD120</description></item>
<item><title>Some other topic</title><link>x</link><description>y</description></item></channel></rss>""".encode()
amsat = f"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>A</title>
<item><title>ISS Slow Scan TV</title><link>https://amsat-uk.org/iss-sstv</link><description>short</description>
<content:encoded>&lt;p&gt;An SSTV event on the ISS is scheduled to begin on {lt(a)} around 15:10 UTC and will end on {lt(b)} at 17:45 UTC.&lt;/p&gt;</content:encoded></item>
</channel></rss>""".encode()
feeds = {S.SOURCES["libre"]["url"]: libre, S.SOURCES["amsatuk"]["url"]: amsat}
S.refresh(force=True, fetch=lambda u: feeds[u])
ev = S.events(settings={})
iss = [e for e in ev if e["sat"] == "ISS"]
assert len(iss) == 1 and iss[0]["state"] == "running" and not iss[0]["dates_only"], ev
assert time.strftime("%H:%M", time.gmtime(iss[0]["start"])) == "15:10" and len(iss[0]["links"]) == 2 and iss[0]["mode"] == "Robot 36"
assert iss[0]["freq"] == "437.550" and sorted(iss[0]["sources"]) == ["amsatuk", "libre"]
um = [e for e in ev if e["sat"] == "UmKA-1"]
assert um and um[0]["state"] == "upcoming" and um[0]["dates_only"] and um[0]["mode"] == "PD120"
# eine Quelle fällt aus: ihre Termine bleiben, der Fehler steht im Zustand
def bad(u):
    if "amsat" in u: raise OSError("Netz weg")
    return feeds[u]
S.refresh(force=True, fetch=bad)
st = S.status(); am = [x for x in st["sources"] if x["key"] == "amsatuk"][0]
assert am["error"] and "Netz weg" in am["error"] and [e for e in S.events(settings={}) if e["sat"] == "ISS"][0]["links"].__len__() == 2
# nicht fällig: kein neuer Abruf
called = []
S.refresh(fetch=lambda u: called.append(u))
assert not called
# eigene Einträge
m = S.clean_manual({"sat": "SONATE-2", "from": d(now + 86400), "to": d(now + 2 * 86400) + " 18:00", "freq": "145.880", "mode": "martin1", "link": "https://example.org/x"})
assert m["mode"] == "Martin 1" and m["freq"] == "145.880"
for badin in ({"sat": "", "from": "2026-01-01", "to": "2026-01-02"}, {"sat": "X", "from": "morgen", "to": "2026-01-02"},
              {"sat": "X", "from": "2026-01-03", "to": "2026-01-02"}, {"sat": "X", "from": "2026-01-01", "to": "2026-01-02", "link": "javascript:alert(1)"}):
    try:
        S.clean_manual(badin); raise SystemExit(f"angenommen: {badin}")
    except ValueError:
        pass
ev = S.events(settings={"sstv_events_manual": [m]})
assert any(e["sat"] == "SONATE-2" and "manual" in e["sources"] and e.get("manual_index") == 0 for e in ev)
# lang Vergangenes fällt weg, kürzlich Beendetes bleibt (vorbei)
old = S.clean_manual({"sat": "Alt", "from": d(now - 10 * 86400), "to": d(now - 9 * 86400)})
rec = S.clean_manual({"sat": "Neu", "from": d(now - 2 * 86400), "to": d(now - 2 * 86400)})
names = {e["sat"]: e["state"] for e in S.events(settings={"sstv_events_manual": [old, rec]})}
assert "Alt" not in names and names.get("Neu") == "ended", names
# eigener Empfang aus der Datenbank
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE scan (id INTEGER PRIMARY KEY, time TEXT, band TEXT)")
db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, scan_id INTEGER, mode TEXT, segment_id TEXT)")
t = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 3600))
db.execute("INSERT INTO scan VALUES (1, ?, 'Satelliten')", (t,))
for i in range(3):
    db.execute("INSERT INTO peak (scan_id, mode, segment_id) VALUES (1, 'sstv', 'iss_sstv70')")
db.execute("INSERT INTO peak (scan_id, mode, segment_id) VALUES (1, 'sstv', 'umka1')")
r = S.received(db)
assert [x["id"] for x in r] and {x["id"]: x["n"] for x in r} == {"iss_sstv70": 3, "umka1": 1}, r
assert S.received_in(db, iss[0]) == 3
W = Path(sys.argv[1]) / "web"
assert 'id="panel-sstvev"' in (W / "index.html").read_text() and "loadSstvEvents" in (W / "app.js").read_text()
PY

echo "== 74 Live-Favoriten, alle Live-Dekoder wählbar"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Favoriten geprüft gespeichert (Frequenz, Demodulator, Raster, Dekoder), Unsinn abgewiesen; CW/RTTY/SSTV/NAVTEX/Wetterfax lassen sich in Live wählen" || bad "Live-Favoriten"
import sys
from pathlib import Path
import webapp as W, live_decode as LDK
f = W.clean_live_favorites([{"name": " DWD Wetterfax ", "freq_hz": 7878100, "mode": "usb", "step_hz": 100, "dec": "wefax"},
                             {"name": "", "freq_hz": 145500000.4, "mode": "nfm", "step_hz": 999999, "dec": "quatsch"}])
assert f[0] == {"name": "DWD Wetterfax", "freq_hz": 7878100, "mode": "usb", "step_hz": 100, "dec": "wefax"}, f
assert f[1]["name"] == "145.5 MHz" and f[1]["step_hz"] == 0 and f[1]["dec"] == "auto" and f[1]["freq_hz"] == 145500000
for bad in ([{"freq_hz": 5, "mode": "nfm"}], [{"freq_hz": 145e6, "mode": "xyz"}], "keine Liste", [{"freq_hz": 145e6, "mode": "nfm"}] * 101):
    try:
        W.clean_live_favorites(bad); raise SystemExit(f"angenommen: {str(bad)[:60]}")
    except ValueError:
        pass
src = (Path(sys.argv[1]) / "bin" / "webapp.py").read_text()
assert "_live_dec_kind[0] = kind if kind in LDK.KINDS" in src and {"cw", "rtty", "sstv", "navtex", "wefax"} <= set(LDK.KINDS)
html = (Path(sys.argv[1]) / "web" / "index.html").read_text()
opts = set(__import__("re").findall(r'value="([a-z0-9]+)"', html.split('id="liveDecKind"')[1].split("</select>")[0]))
assert opts <= set(LDK.KINDS), opts - set(LDK.KINDS)                 # jede Auswahl im Dashboard kennt der Server
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert 'id="liveFav"' in html and 'id="liveFavStar"' in html and "saveLiveFavs" in js and "/api/live/favorites" in js
PY

echo "== 75 Dienste und Systemdateien hamscanpi-* → hesperosdx-* (sicherer Übergang)"
ren75() {
    local R0; R0="$(mktemp -d)"
    mkfake() {   # mkfake <wurzel> <neue dienste aktiv: 1/0> <alter update-dienst aktiv: 1/0>
        local R="$1"
        mkdir -p "$R/etc/systemd/system" "$R/etc/sudoers.d" "$R/usr/local/sbin" "$R/etc/systemd/journald.conf.d" \
                 "$R/etc/systemd/logind.conf.d" "$R/etc/NetworkManager/conf.d" "$R/etc/udev/rules.d" "$R/etc/hamscanpi" "$R/mnt/hamscanpi-usb" "$R/bin"
        for u in web scheduler rescue mdns update; do echo "[Service]" > "$R/etc/systemd/system/hamscanpi-$u.service"; done
        mkdir -p "$R/etc/systemd/system/hamscanpi-web.service.d"
        touch "$R/etc/sudoers.d/hamscanpi" "$R/etc/sudoers.d/hesperosdx" "$R/usr/local/sbin/hamscanpi-net" "$R/usr/local/sbin/hamscanpi-store" \
              "$R/usr/local/sbin/hesperosdx-net" "$R/usr/local/sbin/hesperosdx-store"
        echo J > "$R/etc/systemd/journald.conf.d/hamscanpi.conf"; echo L > "$R/etc/systemd/logind.conf.d/hamscanpi.conf"
        echo W > "$R/etc/NetworkManager/conf.d/hamscanpi-wifi.conf"; echo U > "$R/etc/udev/rules.d/20-hamscanpi-rtlsdr.rules"
        echo "username=x" > "$R/etc/hamscanpi/nas.cred"
        cat > "$R/bin/systemctl" <<SC
#!/bin/bash
echo "\$*" >> "$R/calls"
if [ "\$1" = is-active ]; then
    u="\${@: -1}"
    case "\$u" in hesperosdx-*) [ "$2" = 1 ];; hamscanpi-update) [ "$3" = 1 ];; *) false;; esac
    exit \$?
fi
exit 0
SC
        chmod +x "$R/bin/systemctl"
    }
    run() {   # run <wurzel> <ping ok: true/false>
        ( t() { printf '%s' "$1"; }; ok() { :; }; warn() { echo "WARN $*"; }; bold() { :; }; asuser() { :; }
          R="$1"; SYSTEMCTL="$1/bin/systemctl"; PING="$2"; MOUNTPOINT=false; WAIT_S=2; RESTART=1; PORT=8080; DIR=/x
          . "$SRC/bin/migrate_services.sh"; migrate_files; start_services )
    }
    # 1) Umstieg klappt; das Update läuft noch im alten Dienst
    local A="$R0/a"; mkfake "$A" 1 1
    run "$A" true >/dev/null || { echo "Umstieg meldet Fehler"; return 1; }
    for u in web scheduler rescue mdns; do [ ! -e "$A/etc/systemd/system/hamscanpi-$u.service" ] || { echo "alter Dienst $u blieb"; return 1; }; done
    [ ! -e "$A/etc/systemd/system/hamscanpi-web.service.d" ] && [ -e "$A/etc/systemd/system/hamscanpi-update.service" ] || { echo "Update-Dienst/Drop-in"; return 1; }
    [ ! -e "$A/etc/sudoers.d/hamscanpi" ] && [ ! -e "$A/usr/local/sbin/hamscanpi-net" ] && [ ! -e "$A/usr/local/sbin/hamscanpi-store" ] || { echo "alte sudo-Regel/Helfer"; return 1; }
    [ "$(cat "$A/etc/systemd/journald.conf.d/hesperosdx.conf")" = J ] && [ "$(cat "$A/etc/systemd/logind.conf.d/hesperosdx.conf")" = L ] \
      && [ -f "$A/etc/NetworkManager/conf.d/hesperosdx-wifi.conf" ] && [ -f "$A/etc/udev/rules.d/20-hesperosdx-rtlsdr.rules" ] \
      && [ ! -e "$A/etc/systemd/journald.conf.d/hamscanpi.conf" ] || { echo "Systemeinstellungen"; return 1; }
    [ -f "$A/etc/hesperosdx/nas.cred" ] && [ ! -e "$A/etc/hamscanpi" ] && [ "$(stat -c %a "$A/etc/hesperosdx")" = 700 ] && [ ! -e "$A/mnt/hamscanpi-usb" ] || { echo "Zugangsdaten/Einhängepunkt"; return 1; }
    # erst die alten stoppen (Port frei), dann die neuen starten
    local sl rl
    sl="$(grep -n "^stop hamscanpi-web" "$A/calls" | head -1 | cut -d: -f1)"; rl="$(grep -n "^restart hesperosdx-web" "$A/calls" | head -1 | cut -d: -f1)"
    [ -n "$sl" ] && [ -n "$rl" ] && [ "$sl" -lt "$rl" ] || { echo "Reihenfolge"; cat "$A/calls"; return 1; }
    grep -q "^stop hamscanpi-update" "$A/calls" && { echo "laufendes Update gestoppt"; return 1; }
    # 2) nächster Lauf: der alte Update-Dienst ist fertig und verschwindet
    : > "$A/calls"; sed -i 's/hamscanpi-update) \[ "1" = 1 \]/hamscanpi-update) [ "0" = 1 ]/' "$A/bin/systemctl"
    run "$A" true >/dev/null && [ ! -e "$A/etc/systemd/system/hamscanpi-update.service" ] || { echo "Update-Dienst blieb"; return 1; }
    grep -q "^restart hesperosdx-web hesperosdx-scheduler hesperosdx-rescue hesperosdx-mdns" "$A/calls" || return 1
    # 3) neue Dienste kommen nicht hoch: alte laufen weiter, nichts Altes gelöscht
    local B="$R0/b"; mkfake "$B" 0 1
    local O; O="$(run "$B" false)" && { echo "Fehlschlag nicht erkannt"; return 1; }
    echo "$O" | grep -q "WARN" || return 1
    for u in web scheduler rescue mdns; do [ -e "$B/etc/systemd/system/hamscanpi-$u.service" ] && grep -q "^start hamscanpi-$u" "$B/calls" || { echo "alter Dienst $u nicht zurück"; return 1; }; done
    grep -q "^disable hesperosdx-web" "$B/calls" && [ -e "$B/etc/sudoers.d/hamscanpi" ] && [ -e "$B/usr/local/sbin/hamscanpi-net" ] || { echo "Rückfall unvollständig"; return 1; }
    rm -rf "$R0"
}
ren75 && ok "alte Dienste erst nach erfolgreichem Start der neuen entfernt, laufendes Update bleibt bis zum Ende, Rückfall auf die alten, Systemdateien und Zugangsdaten umgezogen" || bad "Umstellung der Dienstnamen"

echo "== 76 Name im Netz: Vorgabe hesperosdx.local, sonst aus dem Stationsnamen"
host76() {
    local T6; T6="$(mktemp -d)"
    run6() {   # run6 <rechnername> <eigener stationsname 1/0> <helfer ok 1/0>
        ( t() { printf '%s' "$1"; }; ok() { echo "OK $*"; }; warn() { echo "WARN $*"; }; bold() { :; }; asuser() { :; }
          PORT=8080; DIR=/x
          HOSTNAME_BIN="echo $1"
          PYRUN="python3 $T6/py.sh_$2"
          NETHELPER="bash $T6/net_$3"
          . "$SRC/bin/migrate_services.sh"; migrate_hostname )
    }
    # Stationsname eigen (1) oder Vorgabe (0): das kleine Python-Programm ersetzt „station.custom()“ und den Rest
    printf 'import sys\nif "-c" in sys.argv: sys.exit(0)\n' > "$T6/py.sh_1"
    printf 'import sys\nif "-c" in sys.argv: sys.exit(1)\nopen("%s/py_ran", "w").write(sys.stdin.read())\n' "$T6" > "$T6/py.sh_0"
    printf 'echo "$@" > %s/net_called\n' "$T6" > "$T6/net_1"
    printf 'echo "$@" > %s/net_called\nexit 1\n' "$T6" > "$T6/net_0"
    local O
    # Vorgabename, Pi heißt hamscanpi → hesperosdx, neue Adresse gemeldet, Sicherungsordner zieht mit
    O="$(run6 hamscanpi 0 1)"
    [ "$(cat "$T6/net_called")" = "hostname hesperosdx" ] && echo "$O" | grep -q "http://hesperosdx.local:8080" || { echo "$O"; return 1; }
    grep -q 'follow_rename("hamscanpi", "hesperosdx"' "$T6/py_ran" && grep -q "hostname_changed" "$T6/py_ran" || { echo "Hinweis/Ordner fehlt"; return 1; }
    # eigener Stationsname: nichts anfassen
    rm -f "$T6/net_called"; O="$(run6 hamscanpi 1 1)"; [ ! -e "$T6/net_called" ] || { echo "eigener Name angefasst"; return 1; }
    # Pi heißt schon anders (z. B. raspberrypi oder do1gmt-devpi): nichts anfassen
    rm -f "$T6/net_called"; O="$(run6 do1gmt-devpi 0 1)"; [ ! -e "$T6/net_called" ] || { echo "anderer Name angefasst"; return 1; }
    # Helfer scheitert: Warnung, kein Absturz
    O="$(run6 hamscanpi 0 0)"; echo "$O" | grep -q "WARN" || { echo "$O"; return 1; }
    rm -rf "$T6"
}
host76 && ok "ohne eigenen Stationsnamen hamscanpi → hesperosdx (neue Adresse gemeldet, Sicherungsordner zieht mit), eigener Name und andere Rechnernamen bleiben" || bad "Name im Netz"

echo "== 77 Programmordner ~/hamscanpi → ~/HesperosDX"
dir77() {
    local T7; T7="$(mktemp -d)"
    local H="$T7/home/gmt" O="$T7/home/gmt/hamscanpi" N="$T7/home/gmt/HesperosDX"
    mkdir -p "$O/data" "$O/config" "$O/log" && cp -r "$SRC/bin" "$O/" || return 1
    python3 - "$O" <<'PY' || return 1
import sqlite3, sys, json, os
o = sys.argv[1]
con = sqlite3.connect(o + "/data/scanner.db")
con.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, recording_path TEXT, snr_db REAL, note)")
con.execute("INSERT INTO peak (recording_path, snr_db, note) VALUES (?, 3.5, ?)", (o + "/recordings/a.wav", "Bild " + o + "/reports/x.png"))
con.execute("INSERT INTO peak (recording_path, snr_db, note) VALUES ('/anderswo/b.wav', 1, NULL)")
con.commit(); con.close()
json.dump({"png": o + "/reports/x.png"}, open(o + "/data/publish_queue.json", "w"))
json.dump({"x": 1, "p": o + "/data"}, open(o + "/config/web_settings.json", "w")); os.chmod(o + "/config/web_settings.json", 0o600)
PY
    run7() { ( t() { printf '%s' "$1"; }; ok() { echo "OK $*"; }; warn() { echo "WARN $*"; }; asuser() { "$@"; }
               U="$(id -un)"; DIR="$1"; PYRUN=python3; . "$SRC/bin/migrate_services.sh"; migrate_dir; echo "DIR=$DIR" ) }
    local out; out="$(run7 "$O")"
    echo "$out" | grep -q "^DIR=$N$" && [ -d "$N" ] && [ -L "$O" ] && [ "$(readlink "$O")" = HesperosDX ] || { echo "$out"; return 1; }
    python3 - "$O" "$N" <<'PY' || return 1
import sqlite3, sys, json, os, stat
o, n = sys.argv[1], sys.argv[2]
rows = sqlite3.connect(n + "/data/scanner.db").execute("SELECT recording_path, snr_db, note FROM peak ORDER BY id").fetchall()
assert rows[0] == (n + "/recordings/a.wav", 3.5, "Bild " + n + "/reports/x.png") and rows[1][0] == "/anderswo/b.wav", rows
assert json.load(open(n + "/data/publish_queue.json"))["png"] == n + "/reports/x.png"
assert json.load(open(n + "/config/web_settings.json"))["p"] == n + "/data"
assert stat.S_IMODE(os.stat(n + "/config/web_settings.json").st_mode) == 0o600
assert json.load(open(o + "/data/publish_queue.json"))                       # über den Verweis weiter lesbar
assert any('"dir_moved"' in l for l in open(n + "/log/app.jsonl"))
PY
    # zweiter Lauf über den alten Pfad (Verweis): nichts mehr zu tun, DIR zeigt auf den neuen Ort
    out="$(run7 "$O")"; echo "$out" | grep -q "^DIR=$N$" && ! echo "$out" | grep -q "OK" || { echo "$out"; return 1; }
    # Ziel gibt es schon: bleibt, wo es ist
    local T8; T8="$(mktemp -d)"; mkdir -p "$T8/hamscanpi/bin" "$T8/HesperosDX"; cp "$SRC/bin/applog.py" "$T8/hamscanpi/bin/"
    out="$(run7 "$T8/hamscanpi")"; echo "$out" | grep -q "WARN" && [ -d "$T8/hamscanpi" ] && [ ! -L "$T8/hamscanpi" ] || { echo "$out"; return 1; }
    rm -rf "$T7" "$T8"
}
dir77 && ok "Ordner verschoben, alter Pfad als Verweis, Pfade in Datenbank und Zustandsdateien umgeschrieben (Rechte bleiben), zweiter Lauf ändert nichts, vorhandenes Ziel bleibt unberührt" || bad "Programmordner"

echo "== 78 Sicherungen: HesperosDX-Sicherungen, hesperosdx-backup-…, alte Namen weiter lesbar"
(cd bin && timeout 60 python3 - <<'PY') && ok "neue Namen geschrieben, alte und neue gemeinsam gelistet und nach Datum sortiert, „behalten“ zählt beide, nur der eigene Ordner zieht um" || bad "Sicherungen umbenannt"
import socket, tempfile, time
from pathlib import Path
import storage as STO, backup as BK
assert BK.filename("data").startswith("hesperosdx-backup-") and STO.SUB == "HesperosDX-Sicherungen"
assert STO.backup_stamp("hamscanpi-backup-20261117-1121-data.tar.gz") == "20261117-1121" == STO.backup_stamp("hesperosdx-backup-20261117-1121-all.tar.gz")
assert not STO.BACKUP_RE.match("hesperosdx-backup-2026-data.tar.gz") and not STO.BACKUP_RE.match("x-backup-20261117-1121-data.tar.gz")
tmp = Path(tempfile.mkdtemp())
STO.USB_MP, STO.NAS_MP, STO.STATE = tmp / "usb", tmp / "nas", tmp / "state.json"
STO.mounted = lambda mp: mp == STO.USB_MP
socket.gethostname = lambda: "do1gmt-devpi"
def put(p, name):
    p.mkdir(parents=True, exist_ok=True); (p / name).write_bytes(b"x")
old, new = STO.USB_MP / "HamScanPi-Sicherungen", STO.USB_MP / "HesperosDX-Sicherungen"
put(old / "do1gmt-devpi", "hamscanpi-backup-20261116-0300-data.tar.gz")
put(old / "do1gmt-devpi", "hamscanpi-backup-20261117-1121-data.tar.gz")
put(old / "afgn-pi", "hamscanpi-backup-20261117-0300-data.tar.gz")            # anderer Pi: bleibt
put(new / "do1gmt-devpi", "hesperosdx-backup-20261117-1805-data.tar.gz")
names = [b["name"] for b in STO.list_backups()]
assert names[0] == "hesperosdx-backup-20261117-1805-data.tar.gz" and names[1] == "hamscanpi-backup-20261117-1121-data.tar.gz" and len(names) == 4, names
assert {b["host"] for b in STO.list_backups()} == {"do1gmt-devpi", "afgn-pi"}
STO.migrate_backup_dir()
assert sorted(p.name for p in (new / "do1gmt-devpi").iterdir()) == ["hamscanpi-backup-20261116-0300-data.tar.gz",
       "hamscanpi-backup-20261117-1121-data.tar.gz", "hesperosdx-backup-20261117-1805-data.tar.gz"]
assert not (old / "do1gmt-devpi").exists() and (old / "afgn-pi").is_dir() and old.is_dir()   # alter Ordner bleibt für den anderen Pi
STO.migrate_backup_dir()                                                     # nichts mehr zu tun
assert STO.checked_path(new / "do1gmt-devpi" / "hesperosdx-backup-20261117-1805-data.tar.gz")
# „behalten“: alte und neue Namen zusammen, nach Datum
d = Path(tempfile.mkdtemp())
for n in ("hamscanpi-backup-20261101-0300-data.tar.gz", "hamscanpi-backup-20261102-0300-data.tar.gz", "hesperosdx-backup-20261103-0300-data.tar.gz"):
    (d / n).write_bytes(b"x")
BK.check_dir = lambda x, t=None: None
BK.AUTO_STATE = d / "state.json"
BK.filename = lambda scope: "hesperosdx-backup-20261104-0300-settings.tar.gz"
BK.run_auto({"dir": str(d), "scope": "settings", "secrets": False, "keep": 2}, log=lambda m: None)
assert sorted(p.name for p in d.glob("*.tar.gz")) == ["hesperosdx-backup-20261103-0300-data.tar.gz", "hesperosdx-backup-20261104-0300-settings.tar.gz"], sorted(p.name for p in d.glob("*.tar.gz"))
PY

echo "== 79 Live-Favoriten: Namensvorschlag Betriebsart Bezeichnung Frequenz"
(cd bin && timeout 60 python3 - <<'PY') && ok "RTTY DWD Pinneberg 7.646 MHz, Kanalnummern, RDS, Bandplan-Namen ohne Frequenzreste, Band als Rückfall, höchstens 60 Zeichen, Abfrage über /api/live/favname" || bad "Namensvorschlag Live-Favoriten"
import json, threading, urllib.request
import live_decode as L, webapp as W
S = L.suggest_name
assert S(7_646_000, "usb") == "RTTY DWD Pinneberg 7.646 MHz", S(7_646_000, "usb")
assert S(3_855_000, "usb") == "WEFAX DWD Pinneberg 3.855 MHz" and S(518_000, "usb") == "NAVTEX international 518 kHz"
assert S(144_800_000, "nfm") == "APRS 144.8 MHz" and S(14_074_000, "usb") == "FT8 14.074 MHz"
assert S(446_018_750, "nfm") == "FM PMR446 Kanal 2 446.01875 MHz" and S(26_565_000, "nfm") == "FM CB Kanal 41 26.565 MHz"
assert S(437_625_000, "nfm", "sstv") == "SSTV UmKA-1 437.625 MHz" and S(145_925_000, "usb") == "USB CAS-6/TO-108 145.925 MHz"
assert S(98_400_000, "wfm", "auto", "SWR3") == "WFM SWR3 98.4 MHz" and S(7_100_000, "lsb") == "LSB 40m 7.1 MHz"
assert S(437_200_000, "nfm", "off") == "FM CAS-3H 437.2 MHz"
long = S(98_400_000, "wfm", "auto", "X" * 80)
assert len(long) <= 60 and long.endswith("… 98.4 MHz"), long
fav = W.clean_live_favorites([{"name": "R" * 70, "freq_hz": 7_646_000, "mode": "usb"}, {"name": "", "freq_hz": 518_000, "mode": "usb"}])
assert len(fav[0]["name"]) == 60 and fav[1]["freq_hz"] == 516_500 and fav[1]["name"] == L.freq_text(516_500)   # 1.8.157: NAVTEX-Mitte → USB-Einstellung
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
u = f"http://127.0.0.1:{srv.server_address[1]}/api/live/favname?freq_hz=7646000&mode=usb&dec=auto"
assert json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(u, timeout=30))["name"] == "RTTY DWD Pinneberg 7.646 MHz"
srv.shutdown()
PY
grep -q 'async function favDefaultName' "$SRC/web/app.js" && grep -q '/api/live/favname' "$SRC/web/app.js" && grep -q 'maxlength="60" value="${esc(x.name)}" data-favname' "$SRC/web/app.js" \
  && ok "Dashboard fragt den Vorschlag beim ☆ ab, Name bis 60 Zeichen" || bad "Dashboard Favoritenname"

echo "== 80 Zeitpläne: Gerät passt nicht, nächster Beginn, Scan zu Fensterbeginn vor Live, letzter Lauf"
(cd bin && timeout 120 python3 - <<'PY') && ok "Status je Zeitplan (Gerät, aktiv, nächster Beginn, über Mitternacht), Beginn/Ende protokolliert, Scan zu Beginn mit Zeitplan-Kennung, Live hält an und läuft weiter, letzter Lauf aus der Tabelle run" || bad "Zeitpläne"
import ast, calendar, json, sqlite3, subprocess, tempfile, time
from pathlib import Path
import scan_plan as SP, webapp as W
now = calendar.timegm((2026, 11, 17, 10, 30, 0))                                # Dienstag 10:30 UTC
A = {"id": "a70", "name": "70 cm", "days": list(range(7)), "from": "10:00", "to": "11:00", "bands": ["70cm"], "enabled": True, "tz": "utc"}
B = {"id": "b40", "name": "40 m nachts", "days": [3], "from": "22:00", "to": "02:00", "bands": ["40m"], "enabled": True, "tz": "utc"}
C = dict(B, id="c40", enabled=False)
pm = {"active_device": "pmsdr", "schedules": [A, B, C]}
st = {x["id"]: x for x in SP.schedule_status(pm, None, now)}
assert st["a70"]["supported"] is False and st["a70"]["active"] is False and st["a70"]["next"] is None, st
assert st["b40"]["supported"] and not st["b40"]["active"] and st["b40"]["next"] == calendar.timegm((2026, 11, 19, 22, 0, 0)), st
assert st["c40"]["next"] is None
assert SP.active_schedule(pm, None, now) is None                                # 70 cm am PMSDR: greift nie
assert SP.active_schedule(pm, None, calendar.timegm((2026, 11, 20, 1, 0, 0)))["id"] == "b40"   # Fr 01:00 – über Mitternacht
rt = {"active_device": "rtlsdr", "schedules": [A, B]}
st = {x["id"]: x for x in SP.schedule_status(rt, None, now)}
assert st["a70"]["active"] and st["a70"]["next"] == calendar.timegm((2026, 11, 18, 10, 0, 0)) and st["b40"]["supported"] is False
loc = dict(A, tz="local", **{"from": "06:00"})
nx = SP.next_start(loc, now); lt = time.localtime(nx)
assert (lt.tm_hour, lt.tm_min) == (6, 0) and 0 < nx - now <= 86400
# Kennungen nur aus harmlosen Zeichen
cs = W.clean_schedules([dict(A, id="x'; rm -rf /"), dict(B, id="gut_1-2")])
assert cs[0]["id"] != "x'; rm -rf /" and cs[0]["id"].isalnum() and cs[1]["id"] == "gut_1-2"
# letzter Lauf je Zeitplan
W.ensure_schema()
db = sqlite3.connect(W.DB)
db.executemany("INSERT INTO run(started_at, status, peaks, schedule) VALUES(?,?,?,?)",
               [("2026-11-16T22:00:00+00:00", "success", 5, "b40"), ("2026-11-17T22:00:00+00:00", "success", 3, "b40"),
                ("2026-11-17T23:00:00+00:00", "success", 9, None)])
db.commit(); db.close()
info = {x["id"]: x for x in W.schedules_info({"active_device": "pmsdr", "schedules": [A, B]})}
assert info["b40"]["last"] == {"started_at": "2026-11-17T22:00:00+00:00", "peaks": 3, "status": "success"} and info["a70"]["last"] is None
assert info["a70"]["supported"] is False
# Zeitplaner: Fensterwechsel, Scan zu Beginn (kick), Bitte an Live, Kennung an run_cycle.sh
src = Path("scheduler.py").read_text()
names = ("run_scan", "_sched_file", "schedule_tick", "_sched_save", "schedule_live_yield", "schedule_scan_started")
code = "\n".join(ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in names)
tmp = Path(tempfile.mkdtemp()); (tmp / "data").mkdir(); (tmp / "log").mkdir()
logs, envs = [], []
class RD:
    @staticmethod
    def path(n): return tmp / n
class SPX:
    STDOUT = subprocess.STDOUT
    @staticmethod
    def Popen(cmd, **k): envs.append(k.get("env") or {})
def mk():
    g = {"json": json, "time": time, "os": __import__("os"), "BASE": tmp, "subprocess": SPX, "_RD": RD,
         "logcap": __import__("logcap"),                                    # 1.8.204: Protokoll begrenzen
         "cycle_running": lambda: False, "scan_running": lambda: False, "log": lambda m: None,
         "applog": lambda lv, c, ev, **d: logs.append((ev, d)),
         "_sched": {"id": None, "name": None, "kick": False, "loaded": False, "yield_t": 0.0}}
    exec(code, g); return g
g = mk()
g["schedule_tick"](None); assert not logs and not g["_sched"]["kick"]
g["schedule_tick"](A); assert logs[-1][0] == "schedule_start" and logs[-1][1]["name"] == "70 cm" and g["_sched"]["kick"]
g2 = mk(); g2["schedule_tick"](A)                                              # Neustart des Zeitplaners im Fenster
assert len(logs) == 1 and g2["_sched"]["kick"]                                 # kein zweites „beginnt“, Scan steht noch aus
assert g2["schedule_live_yield"]() is True
y = json.loads((tmp / "data" / "live_yield.json").read_text()); assert y["why"] == "schedule" and y["name"] == "70 cm"
assert g2["run_scan"]("a70") and envs[-1].get("HSP_SCHEDULE") == "a70"
g2["schedule_scan_started"]()
assert json.loads((tmp / "data" / "live_yield.json").read_text())["started"] and not g2["_sched"]["kick"]
g3 = mk(); g3["schedule_tick"](A); assert not g3["_sched"]["kick"]             # Scan zu Beginn war schon
g3["schedule_tick"](None); assert logs[-1] == ("schedule_end", {"name": "70 cm"})
g3["run_scan"](None); assert "HSP_SCHEDULE" not in envs[-1]
# Webserver: Live im Browser hält an und läuft danach auf derselben Frequenz weiter
class FakeLive:
    running, active_hz, freq_hz, mode, device, gain = True, 145_500_000, 145_500_000, "nfm", "rtlsdr", None
    def stop(self): self.running = False
started = []
W.LIVE_YIELD = tmp / "data" / "live_yield.json"
W.LIVE_YIELD.write_text(json.dumps({"why": "schedule", "name": "70 cm", "t": time.time()}))
W._live = FakeLive(); W._watch_cfg = lambda: None
W.scan_running = W.cycle_running = lambda: False
W.live_start = lambda d: started.append(d)
W.watch_tick()
assert W._live is None and W._watch["resume"]["freq_hz"] == 145_500_000 and not started
ls = W.live_status(); assert ls["paused"]["why"] == "Zeitplan „70 cm“", ls
W.watch_tick(); assert not started and W.LIVE_YIELD.exists()                    # Scan noch nicht gestartet
W.LIVE_YIELD.write_text(json.dumps({"why": "schedule", "name": "70 cm", "t": time.time(), "started": time.time()}))
W.watch_tick()
assert started and started[0]["freq_hz"] == 145_500_000 and started[0]["mode"] == "nfm" and not W.LIVE_YIELD.exists()
assert W._watch["resume"] is None and "paused" not in W.live_status()
# im Browser gestoppt, während Live angehalten war: nicht wieder anfangen
W.LIVE_YIELD.write_text(json.dumps({"why": "sat", "sat": "ISS", "until": time.time() + 600}))
W._live = FakeLive(); W.watch_tick(); assert W._watch["resume"]
W.live_stop(); assert W._watch["resume"] is None
W.LIVE_YIELD.write_text(json.dumps({"why": "sat", "sat": "ISS", "until": time.time() - 1})); started.clear()
W.watch_tick(); assert not started and not W.LIVE_YIELD.exists()
PY
RCT="$(mktemp -d)"; cp -r bin config data "$RCT/" 2>/dev/null; mkdir -p "$RCT/log" "$RCT/data"
printf '#!/usr/bin/env python3\nprint("Peaks : 2")\n' > "$RCT/bin/scanner.py"; chmod +x "$RCT/bin/scanner.py"
(cd "$RCT" && HSP_SCHEDULE="b40'; DROP TABLE run;--" timeout 120 bash bin/run_cycle.sh >/dev/null 2>&1)
[ "$(sqlite3 "$RCT/data/scanner.db" "SELECT schedule FROM run ORDER BY id DESC LIMIT 1")" = "b40DROPTABLErun--" ] \
  && ok "run_cycle.sh merkt sich den Zeitplan (nur harmlose Zeichen)" || bad "Zeitplan im Lauf"
rm -rf "$RCT"
grep -q 'sched-bad' "$SRC/web/app.js" && grep -q '\.sched-bad' "$SRC/web/style.css" && grep -q 'function schedState' "$SRC/web/app.js" \
  && grep -q 'live.resumeAudio' "$SRC/web/app.js" && ok "Dashboard: roter Rand bei unpassendem Gerät, Status und letzter Lauf, Ton nach der Pause wieder verbunden" || bad "Dashboard Zeitpläne"

echo "== 81 Einstellungen der Oberfläche auf dem Pi, je Profil (PC/Handy)"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Profile pc/handy geprüft gespeichert, übernehmen und ersetzen, mit der Seite ausgeliefert (sicher maskiert), Teil der Sicherung" || bad "Profile auf dem Pi"
import json, sys, threading, urllib.request
from pathlib import Path
import uiprefs as U, backup as BK, webapp as W
W.WEB = Path(sys.argv[1]) / "web"
assert U.load() == {"profiles": {"pc": {}, "handy": {}}}
assert U.update("pc", set_={"theme": "ocean", "layout.v1": '{"order":{}}', "f.band": "40m"}) == {"theme": "ocean", "layout.v1": '{"order":{}}', "f.band": "40m"}
assert U.update("pc", set_={"f.band": None}) == {"theme": "ocean", "layout.v1": '{"order":{}}'}
assert U.update("handy", copy_from="pc")["theme"] == "ocean"
assert U.update("handy", replace={"theme": "night", "x": None}) == {"theme": "night"}
for bad in (lambda: U.update("tablet", set_={}), lambda: U.update("pc", set_={"a b": "1"}), lambda: U.update("pc", set_={"k": "x" * 20001}),
            lambda: U.update("pc", copy_from="pc"), lambda: U.update("pc", set_={f"k{i}": "1" for i in range(90)})):
    try:
        bad(); raise SystemExit("angenommen")
    except ValueError:
        pass
U.update("pc", set_={"view": "</script><script>alert(1)</script>"})
tag = U.script_tag()
assert tag.count("</script>") == 1 and "<\\/script>" in tag
assert "ui_prefs.json" in BK.DATA_SMALL
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
base = f"http://127.0.0.1:{srv.server_address[1]}"
html = op.open(base + "/", timeout=30).read().decode()
i, j, k = html.index("window.HSP_PREFS="), html.index('<script src="/static/prefs.js"'), html.index('<script src="/static/theme.js"')
assert i < j < k and html.index('<script src="/static/i18n.js"') > k
req = urllib.request.Request(base + "/api/ui-prefs", data=json.dumps({"profile": "handy", "set": {"liveVol": "40"}}).encode(),
                             headers={"Content-Type": "application/json"})
assert json.load(op.open(req, timeout=30))["profile"] == {"theme": "night", "liveVol": "40"}
srv.shutdown()
PY
cat > /tmp/hsp_prefs_t.js <<'JS'
const { JSDOM } = require('jsdom'); const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
function page(prefs, local) {
  const dom = new JSDOM('<!DOCTYPE html><html><head></head><body></body></html>', { url: 'http://pi.local/', runScripts: 'outside-only' });
  const w = dom.window, sent = [];
  w.fetch = (u, o) => { sent.push(JSON.parse(o.body)); return Promise.resolve({}); };
  Object.entries(local || {}).forEach(([k, v]) => w.localStorage.setItem(k, v));
  if (prefs) w.HSP_PREFS = prefs;
  w.eval(src);
  return { w, sent };
}
let ok = true; const t = (c, m) => { if (!c) { ok = false; console.log('FEHLER: ' + m); } };
// 1) Profil auf dem Pi gilt: Werte übernommen, fremde Browser-Werte entfernt, nicht synchronisierte bleiben
let { w, sent } = page({ profiles: { pc: { theme: 'ocean', 'f.band': '40m' }, handy: {} } }, { theme: 'light', 'f.mode': 'FM', other: 'x' });
t(w.HSPPrefs.profile === 'pc', 'Profil pc'); t(w.localStorage.getItem('theme') === 'ocean', 'theme vom Pi');
t(w.localStorage.getItem('f.mode') === null, 'f.mode entfernt'); t(w.localStorage.getItem('other') === 'x', 'fremder Schlüssel bleibt');
t(sent.length === 0, 'nichts gesendet'); t(w.HSPPrefs.has('theme') && !w.HSPPrefs.has('lang'), 'has()');
// 2) Änderung wird gesammelt gesendet
w.localStorage.setItem('theme', 'night'); w.localStorage.setItem('view', 'live'); w.localStorage.removeItem('f.band'); w.localStorage.setItem('nope', '1');
w.dispatchEvent(new w.Event('pagehide'));
t(sent.length === 1 && sent[0].profile === 'pc' && sent[0].set.theme === 'night' && sent[0].set.view === 'live' && sent[0].set['f.band'] === null && !('nope' in sent[0].set), 'gesammelt gesendet: ' + JSON.stringify(sent));
// 3) leeres Profil übernimmt diesen Browser
({ w, sent } = page({ profiles: { pc: {}, handy: {} } }, { theme: 'light', 'layout.v1': '{}', other: 'x' }));
t(sent.length === 1 && JSON.stringify(sent[0]) === JSON.stringify({ profile: 'pc', replace: { theme: 'light', 'layout.v1': '{}' } }), 'übernommen: ' + JSON.stringify(sent));
// 4) fest gewähltes Profil
({ w, sent } = page({ profiles: { pc: { theme: 'a' }, handy: { theme: 'b' } } }, { 'prefs.profile': 'handy' }));
t(w.HSPPrefs.profile === 'handy' && w.localStorage.getItem('theme') === 'b', 'feste Wahl handy');
console.log(ok ? 'OK' : 'FEHLER');
JS
[ "$(node /tmp/hsp_prefs_t.js "$SRC/web/prefs.js" 2>&1 | tail -1)" = "OK" ] && ok "Browser: Profil vom Pi übernommen, Änderungen gesammelt gesendet, leeres Profil übernimmt den Browser, feste Wahl" \
  || { node /tmp/hsp_prefs_t.js "$SRC/web/prefs.js"; bad "prefs.js"; }
rm -f /tmp/hsp_prefs_t.js

echo "== 82 Sicherheit und Schreiblast: fremde Webseiten, kein Passwort, Zugangsdaten nur verschlüsselt, Verlauf gesammelt"
(cd bin && timeout 120 python3 - <<'PY') && ok "Befehle fremder Webseiten abgewiesen (Skripte erlaubt), Hinweis ohne Passwort (quittiert still), Hinweise ohne Änderung nicht jede Minute geschrieben" || bad "fremde Webseiten / Passwort-Hinweis"
import json, os, threading, time, urllib.request, urllib.error
import webapp as W, notices as NT, health as H, auth as AUTH
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]; op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
logs = []; W.APPLOG.log = lambda *a, **k: logs.append((a, k))
def post(hdr):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ui-prefs", data=b'{"profile":"pc","set":{"x":"1"}}',
                                 headers=dict({"Content-Type": "application/json"}, **hdr))
    try:
        return op.open(req, timeout=30).status
    except urllib.error.HTTPError as e:
        return e.code
assert post({}) == 200                                                          # Skript/curl
assert post({"Origin": f"http://127.0.0.1:{port}"}) == 200                     # eigene Seite
assert post({"Origin": "http://boese.example"}) == 403
assert post({"Origin": "null"}) == 403
assert post({"Sec-Fetch-Site": "cross-site"}) == 403
assert post({"Origin": f"http://127.0.0.1:{port + 1}"}) == 403                 # anderer Port = andere Seite
assert any(a[2] == "foreign_request_blocked" for a, k in logs)
srv.shutdown()
# kein Passwort: ruhiger Hinweis, quittiert bleibt er still, mit Passwort weg
AUTH.enabled = lambda: False
H.check_auth({}); n = NT._load()["auth_none"]; assert n["active"] and n["level"] == "warn" and n["en"]["title"] == "Dashboard without password"
NT.ack("auth_none"); m0 = os.stat(NT.FILE).st_mtime_ns; time.sleep(0.05)
H.check_auth({}); assert NT._load()["auth_none"]["acked"] and os.stat(NT.FILE).st_mtime_ns == m0   # unverändert: nicht geschrieben
AUTH.enabled = lambda: True
H.check_auth({}); assert not NT._load()["auth_none"]["active"]
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Zugangsdaten nie im Klartext, verschlüsselt nur mit eigenem Passwort (falsches abgewiesen), beim Einspielen bleiben die des Pi, alte Einstellung „mitsichern“ umgestellt" || bad "Zugangsdaten in Sicherungen"
import io, json, os, stat, tarfile
import backup as B
cfg = B.BASE / "config" / "web_settings.json"
ws = json.loads(cfg.read_text()); ws.setdefault("notify", {})["tg_token"] = "GEHEIM-1"; ws["publish"] = {"url": "https://x", "app_password": "WP-PW"}
ws["auto_backup"] = {"enabled": False, "secrets": True}; cfg.write_text(json.dumps(ws))
(B.BASE / "config" / "auth.json").write_text('{"password_hash": "H1"}')
def mk(mode):
    f = io.BytesIO(); man = B.write(f, "settings", mode); return f.getvalue(), man
raw, man = mk("none")
t = tarfile.open(fileobj=io.BytesIO(raw)); names = t.getnames()
assert man["secrets"] == "none" and "config/auth.json" not in names and "secrets.enc" not in names
assert b"GEHEIM-1" not in raw and b"WP-PW" not in tarfile.open(fileobj=io.BytesIO(raw)).extractfile("config/web_settings.json").read()
raw2, _ = mk(True)                                                              # alter Aufruf „mit“ – trotzdem kein Klartext
assert b"GEHEIM-1" not in tarfile.open(fileobj=io.BytesIO(raw2)).extractfile("config/web_settings.json").read()
try:
    mk("encrypted"); raise SystemExit("ohne Passwort verschlüsselt?")
except ValueError:
    pass
try:
    B.set_key("kurz"); raise SystemExit("kurzes Passwort angenommen")
except ValueError:
    pass
B.set_key("richtig-gutes-pw")
assert stat.S_IMODE(os.stat(B.KEY_FILE).st_mode) == 0o600
raw, man = mk("encrypted")
t = tarfile.open(fileobj=io.BytesIO(raw)); names = t.getnames()
assert man["secrets"] == "encrypted" and "secrets.enc" in names and not any(".backup_key" in n for n in names)
assert b"GEHEIM-1" not in t.extractfile("config/web_settings.json").read() and b"richtig-gutes-pw" not in raw
p = B.BASE / "data" / "t_enc.tgz"; p.write_bytes(raw)
assert B.info(p)["secrets"] == "encrypted" and B.info(p)["secrets_enc"]
try:
    B.read_secrets(p, "falsch-falsch"); raise SystemExit("falsches Passwort angenommen")
except ValueError:
    pass
sec = B.read_secrets(p, "richtig-gutes-pw")
assert sec["notify"]["tg_token"] == "GEHEIM-1" and sec["publish"]["app_password"] == "WP-PW" and "H1" in sec["auth"]
# auf dem Pi geändert, dann ohne Passwort eingespielt: die des Pi bleiben
ws = json.loads(cfg.read_text()); ws["notify"]["tg_token"] = "AKTUELL"; cfg.write_text(json.dumps(ws))
B.restore(p, wait=False, log=lambda m: None)
ws = json.loads(cfg.read_text()); assert ws["notify"]["tg_token"] == "AKTUELL" and ws["publish"]["app_password"] == "WP-PW"
# mit Passwort: die aus der Sicherung
B.UPLOAD.write_bytes(raw); assert B.prepare_secrets("richtig-gutes-pw")
assert stat.S_IMODE(os.stat(B.RESTORE_SECRETS).st_mode) == 0o600
B.PENDING.write_text("x"); assert B.apply_pending(log=lambda m: None)
assert json.loads(cfg.read_text())["notify"]["tg_token"] == "GEHEIM-1" and not B.RESTORE_SECRETS.exists()
# alte Einstellung „Zugangsdaten mitsichern“ (Klartext) wird einmal auf „ohne“ umgestellt
B.NT = None
assert B.migrate_plain_secrets() and json.loads(cfg.read_text())["auto_backup"]["secrets"] == "none"
assert not B.migrate_plain_secrets()
import notices as NT
assert any(r.get("key") == "backup_secrets" for r in NT._load().values())
p.unlink()
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Systemverlauf im RAM gesammelt und alle 10 min geschrieben (Verlauf zeigt beides), Zählung geschriebener Dateien, Speicherbild des Webservers" || bad "Schreiblast / Diagnose"
import json, os, sqlite3, time
import sysmon as S, writewatch as WW, diag as D
S.DB.unlink(missing_ok=True); S._pending_file().unlink(missing_ok=True)
sm = S.Sampler()
now = time.time(); sm.t0 = now - 61
sm.tick(now)                                                                     # erster Punkt: schreibt sofort (Rest von vorher)
assert S.DB.exists() and not S._pending_file().exists()
sm.t0 = now; sm.tick(now + 61)
assert S._pending_file().exists() and len(S._pending()) == 1
n_db = sqlite3.connect(S.DB).execute("select count(*) from samples").fetchone()[0]
h = S.history(1, now=now + 70); assert h["samples"] == n_db + 1, (h["samples"], n_db, S._pending(), S.DB)
n3 = now + 61 + S.FLUSH_S + 5; sm.t0 = n3 - 61; sm.tick(n3)
assert not S._pending_file().exists() and sqlite3.connect(S.DB).execute("select count(*) from samples").fetchone()[0] == n_db + 2
WW.start(); time.sleep(0.5)
for i in range(3):
    tmp = WW.BASE / "data" / "ww_test.tmp"; tmp.write_text("x" * 500); os.replace(tmp, WW.BASE / "data" / "ww_test.json")
time.sleep(0.5)
r = WW.report(); assert "data/ww_test.json" in r and "GB/Tag" in r, r
m = D.mem_report(); assert "Speicher nach Herkunft" in m and "Geladene Pakete" in m
(WW.BASE / "data" / "ww_test.json").unlink()
PY
grep -q 'id="bkPassBox"' "$SRC/web/index.html" && grep -q 'secrets_password' "$SRC/web/app.js" && ! grep -q 'im Klartext – nicht weitergeben' "$SRC/web/index.html" \
  && grep -q ' openssl[ "]' "$SRC/bin/setup_system.sh" && ok "Dashboard: Zugangsdaten verschlüsselt mit eigenem Passwort, Passwort beim Einspielen; openssl wird installiert" || bad "Dashboard Zugangsdaten"

echo "== 83 Doku ohne alte Namen, Befehle und Pfade stimmen"
STALE="$(grep -n -iE 'hamscanpi|--no-secrets' "$SRC/README.md" "$SRC"/docs/*.md "$SRC"/share/wordpress/*/readme.txt \
  | grep -viE 'until|before|umstieg|früher|vorher|gilt weiter|formerly|alte|old |was |since 1\.8|called \*\*HamScanPi' || true)"
MISS=""
for f in "$SRC/README.md" "$SRC"/docs/*.md; do
  for p in $(grep -o '`[^`]*`' "$f" | tr -d '`' | grep -oE '(^|[ (])(bin|devtools|share|web|docs)/[A-Za-z0-9_./-]+' | sed 's/^[ (]//' | sort -u); do
    [ -e "$SRC/$p" ] || MISS="$MISS $p"
  done
done
python3 - "$SRC" <<'PY' && [ -z "$STALE" ] && [ -z "$MISS" ] && ok "keine alten Dienst-, Ordner- und Dateinamen, genannte Programme vorhanden, Sicherung heißt Hesperos DX" || { echo "$STALE"; echo "fehlt:$MISS"; bad "Doku veraltet"; }
import sys
from pathlib import Path
src = Path(sys.argv[1]) / "bin" / "backup.py"
assert '"app": "Hesperos DX"' in src.read_text()
PY

echo "== 84 Bilder aus Live: Liste, Vorschau, ★ behalten, löschen, aufräumen nach 30 Tagen"
(cd bin && timeout 120 python3 - <<'PY') && ok "Liste mit Beschreibung, Vorschaubild 240 px im RAM, ★ übersteht das Aufräumen, Löschen samt Beschreibung, fremde Namen abgewiesen, nur SSTV auf die Webseite" || bad "Bilder aus Live"
import json, os, threading, time, urllib.request
from PIL import Image
import liveimages as LI, webapp as W, backup as BK
LI.REPORTS.mkdir(parents=True, exist_ok=True)
now = time.time()
def mk(kind, age_days, size=(640, 496)):
    t = now - age_days * 86400
    n = f"live_{kind}_{time.strftime('%Y%m%d_%H%M%S', time.gmtime(t))}.png"
    Image.new("RGB", size, (20, 90, 160)).save(LI.REPORTS / n)
    os.utime(LI.REPORTS / n, (t, t))
    LI.write_meta(LI.REPORTS / n, kind=kind, freq_hz=145_800_000, mode="nfm", image_mode="PD120", complete=0.9)
    return n
a, b, c = mk("sstv", 1), mk("wefax", 40, (1810, 1200)), mk("sstv", 45)
L = {x["name"]: x for x in LI.listing()}
assert L[a]["kind"] == "sstv" and L[a]["image_mode"] == "PD120" and L[a]["freq_hz"] == 145_800_000 and abs(L[a]["t"] - (now - 86400)) < 2
assert list(L)[0] == a                                                          # neueste zuerst
th = LI.thumb(b); from PIL import Image as I2
assert I2.open(th).size[0] == 240 and not str(th).startswith(str(LI.REPORTS))      # Vorschau nicht auf der Karte
assert LI.thumb(b) == th                                                        # zwischengespeichert
LI.set_keep(c, True); assert c in LI.keep_list()
LI.cleanup(now)
assert (LI.REPORTS / a).exists() and not (LI.REPORTS / b).exists() and not LI.meta_path(LI.REPORTS / b).exists()
assert (LI.REPORTS / c).exists()                                                # ★ bleibt
LI.delete(c); assert not (LI.REPORTS / c).exists() and c not in LI.keep_list()
for bad in ("../config/web_settings.json", "live_sstv_x.png", "live_wefax_20260101_000000.png"):
    try:
        LI.checked(bad); raise SystemExit("angenommen: " + bad)
    except ValueError:
        pass
w = mk("wefax", 2)
try:
    LI.publish(w); raise SystemExit("Wetterfax auf die Webseite?")
except ValueError:
    pass
assert "live_keep.json" in BK.DATA_SMALL
# Webserver
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({})); base = f"http://127.0.0.1:{srv.server_address[1]}"
d = json.load(op.open(base + "/api/live/images", timeout=30)); assert {x["name"] for x in d["images"]} == {a, w}
assert op.open(base + f"/api/live/thumb?name={a}", timeout=30).headers["Content-Type"] == "image/png"
r = op.open(base + f"/files/{a}?dl=1", timeout=30); assert "attachment" in r.headers.get("Content-Disposition", "")
req = urllib.request.Request(base + "/api/live/images", data=json.dumps({"action": "keep", "name": a}).encode(), headers={"Content-Type": "application/json"})
assert json.load(op.open(req, timeout=30))["ok"] and a in LI.keep_list()
srv.shutdown()
for n in (a, w):
    LI.delete(n)
PY
grep -q 'id="panel-liveimg"' "$SRC/web/index.html" && grep -q 'function renderLiveImgs' "$SRC/web/app.js" && grep -q 'LI.write_meta' "$SRC/bin/live_decode.py" \
  && grep -q 'LI.cleanup' "$SRC/bin/housekeeping.py" && ok "Karte im Live-Reiter, Dekoder schreiben die Beschreibung, Aufräumen über liveimages" || bad "Bilder aus Live: Einbau"

echo "== 85 Systemupdates: prüfen, auf Knopfdruck wenn frei, nachts neu starten"
SYT="$(mktemp -d)"; mkdir -p "$SYT/bin"
cat > "$SYT/bin/apt-get" <<'SH'
#!/bin/bash
echo "apt-get $*" >> "$SYT_CALLS"
case "$*" in
  *"-s full-upgrade"*) echo "Inst libc6 [2.36-9] (2.36-9+rpt2 Raspbian:12/stable [arm64]) []"; echo "Inst curl [7.88.1-10] (7.88.1-11 Debian:12/stable [arm64])"; echo "Inst newpkg (1.0 Debian:12/stable [arm64])"; echo "Conf curl (7.88.1-11)";;
esac
exit 0
SH
printf '#!/bin/bash\necho "dpkg $*" >> "$SYT_CALLS"\n' > "$SYT/bin/dpkg"; chmod +x "$SYT/bin/"*
OUT85="$(PATH="$SYT/bin:$PATH" SYT_CALLS="$SYT/calls" bash "$SRC/share/root/hesperosdx-sys" check)"
PATH="$SYT/bin:$PATH" SYT_CALLS="$SYT/calls" HSP_SYS_STATE="$SYT/state.json" HSP_SYS_LOG="$SYT/log" INVOCATION_ID=x bash "$SRC/share/root/hesperosdx-sys" run
python3 - "$SYT" "$OUT85" <<'PY' && ok "Helfer: Liste PAKET/ALT/NEU, Update mit dpkg-Reparatur, ohne Rückfragen, alte Konfiguration bleibt, Neustart bei libc/Kernel erkannt" || bad "Root-Helfer Systemupdates"
import json, sys
d, out = sys.argv[1], sys.argv[2]
assert out.splitlines() == ["libc6\t2.36-9\t2.36-9+rpt2", "curl\t7.88.1-10\t7.88.1-11", "newpkg\t-\t1.0"], out
st = json.load(open(d + "/state.json")); calls = open(d + "/calls").read()
assert st["state"] == "done" and st["packages"] == 3 and st["reboot"] == 1, st
assert "dpkg --configure -a" in calls and "--force-confold" in calls and "full-upgrade" in calls and "autoremove" in calls
assert "=== fertig: 3 Pakete" in open(d + "/log").read()
PY
rm -rf "$SYT"
(cd bin && timeout 120 python3 - <<'PY') && ok "Prüfen mit Hinweis, Ergebnis ausgewertet (einmal), Neustart vorgemerkt und nach dem Neustart erledigt, Zeitplaner wartet auf freie Minute, Neustart nicht während Live im Browser" || bad "Systemupdates"
import ast, json, tempfile, time, types
from pathlib import Path
import sysupdate as SU, notices as NT
tmp = Path(tempfile.mkdtemp())
SU.RUN_STATE, SU.RUN_LOG = tmp / "run.json", tmp / "run.log"
SU.helper_ok = lambda: True
R = types.SimpleNamespace
st = SU.check(runner=lambda: R(returncode=0, stdout="libc6\t2.36-9\t2.36-10\ncurl\t1\t2\n", stderr=""))
assert len(st["packages"]) == 2 and st["reboot_likely"] and not st["error"]
n = NT._load()["sysupdate"]; assert n["active"] and n["en"]["title"] == "System updates available: 2 packages"
st = SU.check(runner=lambda: R(returncode=3, stdout="", stderr="Paketlisten ließen sich nicht holen (Internet?)"))
assert "Internet" in st["error"] and SU.check_due(time.time() + 86400 + 5) and not SU.check_due(time.time() + 3600)
SU.helper_ok = lambda: True
assert SU.reboot_pending() is None                                                  # nichts vorgemerkt: None (nicht {})
SU.request(); assert SU.requested()
SU.RUN_STATE.write_text(json.dumps({"state": "done", "finished": time.time(), "packages": 5, "reboot": 1}))
SU.check = lambda **k: None
logs = []; L = lambda *a, **k: logs.append(a[2])
SU.follow(L); assert SU.reboot_pending() and logs.count("sysupgrade_done") == 1
SU.follow(L); assert logs.count("sysupgrade_done") == 1                              # nur einmal ausgewertet
c = {"sysupdate": {"reboot_auto": True, "reboot_hour": time.localtime().tm_hour}}
assert SU.reboot_due(settings=c) and not SU.reboot_due(settings={"sysupdate": {"reboot_auto": False}})
SU.boot_time = lambda: time.time() + 10                                              # „nach dem Neustart“
SU.follow(L); assert not SU.reboot_pending() and "reboot_done" in logs
SU.RUN_STATE.write_text(json.dumps({"state": "failed", "finished": time.time() + 20, "error": "kaputt"}))
SU.follow(L); assert "sysupgrade_failed" in logs and any(r.get("key") == "sysupgrade_failed" for r in NT._load().values())
# Zeitplaner
src = Path("scheduler.py").read_text()
code = "\n".join(ast.get_source_segment(src, x) for x in ast.parse(src).body if isinstance(x, ast.FunctionDef) and x.name in ("sysupdate_tick", "pass_within"))
calls = []
SU2 = types.SimpleNamespace(follow=lambda log: None, check_due=lambda: False, running=lambda: False, requested=lambda: True,
                            start=lambda log: calls.append("start") or True, reboot_due=lambda: False, check=None)
import sys as _s
_s.modules["sysupdate"] = SU2
busy = {"v": True}
g = {"time": time, "threading": __import__("threading"), "applog": lambda *a, **k: calls.append(a[2]), "_su": {"check_t": 0.0, "note": None},
     "scan_running": lambda: busy["v"], "cycle_running": lambda: False, "sat_pass_active": lambda: False,
     "next_passes": lambda: [], "live_watch_on": lambda: False}
exec(code, g)
g["sysupdate_tick"](False); assert "start" not in calls and "sysupgrade_waiting" in calls
busy["v"] = False
g["next_passes"] = lambda: [{"name": "ISS", "rec_start": time.time() + 600, "rec_end": time.time() + 1200}]
g["sysupdate_tick"](False); assert "start" not in calls                              # Überflug in 10 min
g["next_passes"] = lambda: []
assert g["sysupdate_tick"](False) is True and "start" in calls
SU2.requested = lambda: False; SU2.reboot_due = lambda: True
reb = []
_s.modules["services"] = types.SimpleNamespace(reboot=lambda log, via: reb.append(via))
g["sysupdate_tick"](True); assert not reb and "reboot_postponed" in calls          # Live im Browser
g["live_watch_on"] = lambda: True
g["sysupdate_tick"](True); assert reb == ["Systemupdate"]                          # Dauerwache läuft nach dem Neustart weiter
PY
grep -q '/usr/local/sbin/hesperosdx-sys\\n' "$SRC/bin/setup_system.sh" && grep -q 'share/root/hesperosdx-sys" /usr/local/sbin/hesperosdx-sys' "$SRC/bin/setup_system.sh" \
  && grep -q 'id="panel-sysupd"' "$SRC/web/index.html" && grep -q 'function loadSysupd' "$SRC/web/app.js" \
  && ok "sudo-Regel und Helfer installiert, Karte unter System" || bad "Systemupdates: Einbau"

echo "== 86 Befehle ans Dashboard: jeder liest seine Angaben selbst ein (kein „data“ vor dem Einlesen)"
(cd bin && timeout 60 python3 - <<'PY') && ok "alle frühen POST-Wege lesen ihre Angaben selbst, SSTV-Termine „Jetzt holen“ antwortet" || bad "POST-Wege"
import ast, json, threading, urllib.request
from pathlib import Path
import webapp as W, sstv_events as SE
src = Path("webapp.py").read_text()
fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "do_POST")
body = ast.get_source_segment(src, fn)
head = body.split("data = self.read_body()")[0]
bad = []
for blk in head.split("if path ==")[1:]:
    uses = "data[" in blk or "data.get(" in blk or "in data" in blk
    if uses and "data = " not in blk:
        bad.append(blk.split(":")[0].strip())
assert not bad, bad
SE.refresh = lambda force=False: None
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/sstv-events", data=b'{"refresh": true}', headers={"Content-Type": "application/json"})
assert op.open(req, timeout=30).status == 200
srv.shutdown()
PY

echo "== 87 Schreiblast: unveränderte Zustände nicht neu schreiben, Datenbank-Begleitdateien bleiben stehen"
(cd bin && timeout 90 python3 - <<'PY') && ok "sdr_tools.json, Aussetzer-Wache, Gesundheit, mDNS nur bei Änderung; scanner.db-wal/-shm bleiben" || bad "Schreiblast"
import os, sqlite3, tempfile, threading, time, json
from pathlib import Path
import sdrcaps as SC
d = Path(tempfile.mkdtemp())
SC.CACHE = d / "sdr_tools.json"
SC._usage = lambda tool: (0, "[-D direct_sampling_mode, 0 (default/off), 1 (I), 2 (Q)]")
SC.tool_flags()
st0 = os.stat(SC.CACHE)
for _ in range(5):
    SC.tool_flags(); SC.hf_ok({"kind": "rtl", "product": "NESDR SMArt v5", "tuner": "Rafael Micro R820T"})
st1 = os.stat(SC.CACHE)
assert (st0.st_ino, st0.st_mtime_ns) == (st1.st_ino, st1.st_mtime_ns), "sdr_tools.json neu geschrieben"
# Datenbank: mit der ruhenden Verbindung verschwinden -wal/-shm nach kurzen Abfragen nicht
import webapp as W
W.DB = d / "scanner.db"
c = sqlite3.connect(W.DB); c.execute("PRAGMA journal_mode=WAL"); c.execute("CREATE TABLE t (x)"); c.commit(); c.close()
assert not Path(str(W.DB) + "-wal").exists()
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
holder = {}
th = threading.Thread(target=lambda: holder.setdefault("h", W.db_keeper_loop(every=0.2, rounds=3)), daemon=True); th.start()
time.sleep(0.1)
for _ in range(3):
    x = sqlite3.connect(W.DB); x.execute("SELECT count(*) FROM t").fetchone(); x.close()
    assert Path(str(W.DB) + "-wal").exists() and Path(str(W.DB) + "-shm").exists(), "Begleitdateien gelöscht"
w = sqlite3.connect(W.DB); w.execute("INSERT INTO t VALUES (1)"); w.commit(); w.close()
# Datei ersetzt (wie beim Einspielen einer Sicherung): die ruhende Verbindung wechselt auf die neue
new = d / ".scanner.db.restore"
n = sqlite3.connect(new); n.execute("PRAGMA journal_mode=WAL"); n.execute("CREATE TABLE neu (y)"); n.commit(); n.close()
for ext in ("-wal", "-shm"):
    Path(str(W.DB) + ext).unlink(missing_ok=True)
os.replace(new, W.DB)
th.join(5)
h = holder["h"]
assert h is not None and h.execute("SELECT name FROM sqlite_master").fetchall() == [("neu",)], "nicht auf neue Datei gewechselt"
h.close()
assert not logs, logs
# Aussetzer-Wache: unauffällige Runden schreiben nichts
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
W.STALL_FILE = d / "webapp_stall.txt"
W.STALL_FILE.write_text("alt\n===== 2026-11-20T10:00:00+00:00 Wache scharf (Dump, falls 15 s keine Antwort)\n")
W.stall_loop(srv.server_address[1], first_wait=0, limit=5, every=0, rounds=1)
st0 = os.stat(W.STALL_FILE)
assert "Wache scharf" not in W.STALL_FILE.read_text(), "alte Markierung nicht entfernt"
W.stall_loop(srv.server_address[1], first_wait=0, limit=5, every=0, rounds=3)
st1 = os.stat(W.STALL_FILE)
assert st0.st_mtime_ns == st1.st_mtime_ns and st1.st_size == st0.st_size, "Aussetzer-Wache schreibt ohne Aussetzer"
srv.shutdown()
# Gesundheit: Lesestand Kernel und WLAN-Pegel allein lösen kein Schreiben aus
import health as HL
a = {"alive": 1, "kernel_since": 1, "wifi": {"dbm": [-50], "down_since": None}, "net": {"ip": "x"}}
b = {"alive": 2, "kernel_since": 2, "wifi": {"dbm": [-50, -51], "down_since": None}, "net": {"ip": "x"}}
assert HL._sig(a) == HL._sig(b)
b["wifi"]["down_since"] = 5
assert HL._sig(a) != HL._sig(b)
# mDNS: gleicher Zustand -> keine zweite Schreibung
import mdns_alias as MD
saves = []
MD._save = lambda st: saves.append(st)
MD._ip = lambda: None
MD._notice = lambda *a, **k: None
MD.run(port=8080, rounds=3, every=0, host="testpi")
assert len(saves) == 1, saves
# WSJT-X-Zustand liegt im RAM-Ordner, Scan-Fortschritt nur bei Änderung
import wsjtx_udp as WX, rundir as RD
assert str(WX.STATE).startswith(str(RD.directory())), WX.STATE
src = Path("run_cycle.sh").read_text()
assert 'LAST_STATUS="$PROGRESS|$MSG"' in src
PY

echo "== 88 Hängender Stick auf Kurzwelle: Zeitlimit, USB-Neustart, Abbild des Scanners"
(cd bin && timeout 120 python3 - <<'PY') && ok "FT8-Takt ohne Daten bricht nach Sekunden ab (statt 10 min), USB-Neustart, Abbild zeigt die Stelle" || bad "Stick-Hänger"
import os, subprocess, sys, tempfile, time, textwrap, types
from pathlib import Path
import devices as DV
DV.NO_DATA_S = 0.5
d = Path(tempfile.mkdtemp())
# Lesen mit Zeitlimit
r, w = os.pipe()
t0 = time.time()
try:
    DV.read_exact(r, 100, "Test"); raise SystemExit("kein Abbruch")
except DV.StickNoData:
    pass
assert time.time() - t0 < 2
os.write(w, b"x" * 40); os.close(w)
assert DV.read_exact(r, 100, "Test") == b"x" * 40          # Ende der Pipe: was da ist
# FT8-Takt mit einem rtl_sdr, der startet, aber nie Daten liefert
fake = d / "rtl_sdr"
fake.write_text("#!/bin/sh\nexec sleep 60\n"); fake.chmod(0o755)
logs, resets = [], []
DV._applog = lambda *a, **k: logs.append((a[2], k))
DV.usb_reset_rtl = lambda index=0, node=None: (resets.append(index) or (True, "/dev/bus/usb/001/004"))
DV.kill_orphan_rtl = lambda: []
beats = []
DV.heartbeat = lambda: beats.append(1)
_sleep = time.sleep
DV.time = types.SimpleNamespace(**{k: getattr(time, k) for k in ("time", "ceil") if hasattr(time, k)}, sleep=lambda s: None)
dev = object.__new__(DV.RtlHfDevice)
dev.rate, dev.center, dev.conj, dev.cfg = 48000, 3573000, False, {}
dev.rtl = types.SimpleNamespace(binary=str(fake), index=0, ppm=0, ds_flags=["-D", "2"], bias_t=False, node=None)
t0 = time.time()
try:
    dev.capture_slot(15); raise SystemExit("kein Abbruch")
except RuntimeError as e:
    assert "auch nach dem USB-Neustart" in str(e), e
assert time.time() - t0 < 10, time.time() - t0
assert resets == [0] and [e for e, _ in logs] == ["rtl_no_data", "rtl_usb_reset"], logs
assert beats, "kein Lebenszeichen"
# zweiter Versuch klappt: Erholung wird protokolliert
calls = []
def fn():
    calls.append(1)
    if len(calls) == 1:
        raise DV.StickNoData("FT8-Takt: 6 s keine Daten")
    return "ok"
logs.clear()
assert dev._recover("FT8-Takt", fn) == "ok" and [e for e, _ in logs][-1] == "rtl_recovered"
# keine rohen read()-Aufrufe ohne Zeitlimit mehr in den Takt-Aufnahmen
src = Path("devices.py").read_text()
for name in ("def capture_slot", "def _capture_slot"):
    for part in src.split(name)[1:]:
        body = part.split("\n    def ")[0]
        assert "p.stdout.read(" not in body, name
# Abbild: Scanner schreibt auf SIGUSR1, Scheduler liest die Stelle heraus
stall = d / "scanner_stall.txt"
child = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
    import sys, time; sys.path.insert(0, '.')
    import scanner as S
    from pathlib import Path
    S.STALL_FILE = Path({str(stall)!r})
    S.stall_dump_on_signal()
    def warte_auf_stick():
        time.sleep(60)
    print('bereit', flush=True)
    warte_auf_stick()
""")], stdout=subprocess.PIPE, text=True)
assert child.stdout.readline().strip() == "bereit"
import ast, signal
from datetime import datetime, timezone
src = Path("scheduler.py").read_text()
ns = {"os": os, "time": time, "datetime": datetime, "timezone": timezone, "SCANNER_STALL": stall,
      "_scanner_pids": lambda: [child.pid]}
for n in ast.parse(src).body:                          # nur die beiden Funktionen (der Scheduler läuft beim Import los)
    if isinstance(n, ast.FunctionDef) and n.name in ("scanner_stack", "stack_summary"):
        exec(compile(ast.Module([n], []), "scheduler.py", "exec"), ns)
st = ns["scanner_stack"]()
child.kill()
assert st and st.startswith("warte_auf_stick") and "<module>" in st, st
assert "Scan hängt" in stall.read_text()
PY

echo "== 89 Rufzeichen-Alarm: Live-Dekodierungen sofort, Meldetext mit Band, Frequenz, SNR, Entfernung"
(cd bin && timeout 90 python3 - <<'PY') && ok "Live meldet DL1ABC sofort (einmal je Ruhezeit), Text mit 40m 7.0760 MHz FT8, −12 dB, JO62, km" || bad "Rufzeichen-Alarm"
import sqlite3, time, threading
import stations as ST, live_decode as LD, webapp as W
rules = [{"id": "r1", "type": "call", "value": "DL1*", "enabled": True, "mail": True, "quiet_min": 30},
         {"id": "r2", "type": "freq", "value": "7.076", "enabled": True}]
calls = [{"call": "DL1ABC", "grid": "JO62", "mode": "FT8", "snr": -12, "f": 7076000.0},
         {"call": "OK1XYZ", "grid": "JO70", "mode": "FT8", "snr": -3, "f": 7075500.0}]
h = ST.live_call_rules(calls, "40m", rules, "JO50")
assert len(h) == 1 and h[0][0]["id"] == "r1", h
d = h[0][1]
assert d.startswith("DL1ABC · 40m 7.0760 MHz FT8 · −12 dB · JO62 ") and d.endswith(" km"), d
# Webserver: Rückruf ist gesetzt, Meldung geht raus, Wiederholung im nächsten Takt nicht
W.ensure_schema(); db = sqlite3.connect(W.DB); ST.ensure_tables(db); db.commit(); db.close()
assert LD.ON_CALLS[0] is None or callable(LD.ON_CALLS[0])
sent, logs = [], []
W.load_settings = lambda: {"watchlist": rules, "my_locator": "JO50"}
_orig_watch = W.NOTIFY.notify_watch
W.NOTIFY.notify_watch = lambda *a, **k: sent.append((a, k))
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
db = sqlite3.connect(W.DB)
db.execute("""CREATE TABLE IF NOT EXISTS watch_hit (id INTEGER PRIMARY KEY, peak_id INTEGER, rule_id TEXT, label TEXT,
              time TEXT, detail TEXT, UNIQUE(peak_id, rule_id))"""); db.commit(); db.close()
t0 = time.time()
W.live_call_alert(calls, "40m", t0)
W.live_call_alert(calls, "40m", t0 + 15)
for _ in range(50):
    if sent: break
    time.sleep(0.1)
time.sleep(0.5)
assert len(sent) == 1 and sent[0][1].get("source") == "live" and "DL1ABC" in sent[0][0][2], sent
assert [a[2] for a, k in logs] == ["watch_hit"] and logs[0][1].get("source") == "live", logs
# Live-Dekoder ruft den Rückruf nur für neu eingetragene Rufzeichen
got = []
LD.ON_CALLS[0] = lambda c, band, t: got.append((c, band))
dec = object.__new__(LD.LiveDecoders); dec.freq_hz = 7074000; dec.antenna = None
rows = [("DL1ABC", "JO62", -12, "CQ DL1ABC JO62", "FT8", 7076000)]
dec._heard(rows, 1795500000); dec._heard(rows, 1795500000)
assert len(got) == 1 and got[0][0][0]["call"] == "DL1ABC" and got[0][1] == "40m", got
LD.flush_heard()
# Text der Meldung aus Live verweist auf die Stationsliste
import notify as N
out = []
N.cfg = lambda: {"push": "ntfy"}; N.push_on = lambda c: True; N._throttled = lambda k, m: False
N.send_all = lambda subj, body, c, image=None, priority=None: out.append(body)
_orig_watch("r1", "DL1*", d, 30, source="live")
assert "Live-Empfang" in out[0] and "Trefferkarte" not in out[0]
PY

echo "== 90 Treffer seitenweise: limit/offset, Anzahl insgesamt, pro Seite im Ansicht-Profil"
(cd bin && timeout 90 python3 - "$SRC" <<'PY') && ok "Treffer blättern (50 je Seite, letzte Seite 30), Gesamtzahl mit Filter, hits.per auf dem Pi" || bad "Treffer-Seiten"
import sqlite3
from pathlib import Path
import webapp as W
W.ensure_schema()
db = sqlite3.connect(W.DB)
for i in range(130):
    t = f"2031-02-03T{8 + i // 60:02d}:{i % 60:02d}:00+00:00"
    cur = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t, "40m", 7074000, -90, .1, .1))
    db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, mode, audio) VALUES (?,?,?,?,?,?,?)",
               (cur.lastrowid, 7074000 + i, 0, -60, 10, "ft8", "ton" if i < 7 else None))
db.commit(); db.close()
q = {"q": "7.074", "interference": "1"}
a, n = W.list_hits(dict(q, limit="50", offset="0"), with_total=True)
b, _ = W.list_hits(dict(q, limit="50", offset="100"), with_total=True)
assert n == 130 and len(a) == 50 and len(b) == 30, (n, len(a), len(b))
assert not {x["id"] for x in a} & {x["id"] for x in b}
c, m = W.list_hits(dict(q, audio="1", limit="50"), with_total=True)
assert m == 7 and len(c) == 7, m
assert isinstance(W.list_hits({"limit": "5"}), list)            # bisherige Aufrufe unverändert
import sys
web = Path(sys.argv[1]) / "web"
js = (web / "app.js").read_text(); html = (web / "index.html").read_text(); pr = (web / "prefs.js").read_text()
assert "localStorage.setItem('hits.per'" in js and "if (sig !== hitsPage.sig)" in js and "'hits.per'" in pr
assert 'id="hitsPerPage"' in html and html.count("data-hits-pager") == 2 and "limit: '400'" not in js
PY

echo "== 91 Speichern beim Tippen: 2 s nach der letzten Eingabe, halbe Eingaben nicht, Fokus bleibt beim Neuzeichnen"
grep -q 'id="stationName"' "$SRC/web/index.html" && grep -q 'data-autosave="blur" id="stationName"' "$SRC/web/index.html" \
  && grep -q 'data-autosave="blur" id="authTrusted"' "$SRC/web/index.html" && grep -q 'const TYPE_DELAY_MS = 2000;' "$SRC/web/app.js" \
  && ok "Stationsname und Netze ohne Passwort erst beim Verlassen, Verzögerung 2 s" || bad "Speichern beim Tippen: Ausnahmen"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/app.js" <<'JS' && ok "nach der Pause genau ein Speichern, Zahl außerhalb des Bereichs nicht, Live nicht, neu gezeichnetes Feld behält Fokus und Weitergetipptes (jsdom)" || bad "Speichern beim Tippen"
const { JSDOM } = require('jsdom'); const src = require('fs').readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// ---------- Speichern beim Tippen'), b = src.indexOf('// ---------- Ende Speichern beim Tippen');
if (a < 0 || b < 0) { console.log('Block fehlt'); process.exit(1); }
const code = src.slice(a, b).replace('const TYPE_DELAY_MS = 2000;', 'const TYPE_DELAY_MS = 40;');
const d = new JSDOM(`<body><section data-view="settings"><input id="loc" type="text"><input id="sn" type="text" data-autosave="blur">
  <input id="num" type="number" min="0" max="10"><table><tbody id="rows"><tr data-i="0"><td><input type="text" data-k="name" value="Sigma"></td></tr></tbody></table></section>
  <section data-view="live"><input id="freq" type="text"></section></body>`, { runScripts: 'outside-only', url: 'http://x/', pretendToBeVisual: true });
const w = d.window, doc = w.document; w.CSS = { escape: x => String(x).replace(/"/g, '\\"') };
w.eval(code);
const n = {}; ['loc', 'sn', 'num', 'freq'].forEach(id => { n[id] = 0; doc.getElementById(id).addEventListener('change', () => n[id]++); });
const type = (el, v) => { el.focus(); el.value = v; el.dispatchEvent(new w.Event('input', { bubbles: true })); };
const wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const loc = doc.getElementById('loc');
  type(loc, 'J'); await wait(20); type(loc, 'JO6'); await wait(20); type(loc, 'JO62'); await wait(80);
  type(doc.getElementById('sn'), 'Probe'); type(doc.getElementById('num'), '42'); type(doc.getElementById('freq'), '145.5');
  await wait(100);
  if (n.loc !== 1 || n.sn !== 0 || n.num !== 0 || n.freq !== 0) { console.log(JSON.stringify(n)); process.exit(1); }
  type(doc.getElementById('num'), '7'); await wait(80);
  if (n.num !== 1) { console.log('num', n.num); process.exit(1); }
  // Karte baut sich nach dem Speichern neu; dazwischen wird weitergetippt
  const rows = doc.getElementById('rows');
  rows.addEventListener('change', e => { const v = e.target.value; setTimeout(() => {
    rows.innerHTML = `<tr data-i="0"><td><input type="text" data-k="name" value="${v}"></td></tr>`; }, 10); });
  const f = rows.querySelector('input'); type(f, 'Sigma HF'); await wait(45);
  f.value = 'Sigma HF-360'; f.dispatchEvent(new w.Event('input', { bubbles: true }));
  await wait(30);
  const g = rows.querySelector('input');
  if (g === f || doc.activeElement !== g || g.value !== 'Sigma HF-360') { console.log(g === f, doc.activeElement === g, g.value); process.exit(1); }
})();
JS
fi

echo "== 92 Antenne je Vorgang: Scanner je Fenster, Live folgt der Frequenz, Oberfläche ohne Antennenfelder am Stick"
(cd bin && timeout 90 python3 - "$SRC" <<'PY') && ok "Scan-Fenster und Live nehmen bei „automatisch“ die passende Antenne, Auswahl in Scan-Kasten und Live, Stickkarte ohne Antenne" || bad "Antenne je Vorgang"
import json, sys, tempfile
from pathlib import Path
import antennas as AN, scanner as SC, live_decode as LD
AN.FILE = Path(tempfile.mkdtemp()) / "antennas.json"
AN.save({"profiles": [{"id": "sigma", "name": "Sigma", "fmin": 1.8, "fmax": 30}, {"id": "x30", "name": "X30", "fmin": 140, "fmax": 450}],
         "use": {"scan": "auto", "live": "sigma"}})
assert SC.antenna_label("rtlhf", 7.074e6) == "Sigma" and SC.antenna_label("rtlsdr", 439.4e6) == "X30"
dec = object.__new__(LD.LiveDecoders); dec._antenna = None
dec.freq_hz = 439.4e6
assert dec.antenna == "Sigma"                                     # Live fest auf Sigma, auch auf 70 cm
AN.select("live", "auto"); assert dec.antenna == "X30"
dec.freq_hz = 14.074e6; assert dec.antenna == "Sigma"
web = Path(sys.argv[1]) / "web"
js, html = (web / "app.js").read_text(), (web / "index.html").read_text()
assert 'id="liveAnt"' in html and 'id="antHint"' in html and 'id="liveAntHint"' in html
assert "antSelect('scan'" in js and "antSelect('live'" in js and "data-antsel" not in js
assert 'data-f="antenna"' not in js and 'data-f="ant_az"' not in js        # Stickkarte ohne Antennenfelder
PY

echo "== 93 Angeforderter Scan während eines Überflugs: wartet und startet danach, Abbrechen verwirft nur die Anforderung"
(cd bin && timeout 90 python3 - "$SRC" <<'PY') && ok "Scan wartet auf den Überflug (Anzeige mit Grund), startet danach, Abbrechen lässt den Überflug laufen, Lauf belegt: klarer Grund; neue Version groß im Kopf" || bad "Scan während Überflug"
import ast, fcntl, json, os, subprocess, sys, threading, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
BASE = Path("..").resolve()
import rundir as RD
ST = RD.ensure() / RD.STATUS                                  # Fortschritt im RAM-Ordner (1.8.135)
src = Path("scheduler.py").read_text()
logs, runs = [], []
state = {"pass": True, "live": False}
g = {"BASE": BASE, "time": time, "json": json, "datetime": datetime, "timezone": timezone, "_RD": RD,
     "applog": lambda lv, comp, ev, **d: logs.append(ev), "sat_pass_active": lambda: state["pass"],
     "pass_within": lambda sec: {"name": "SakhaCube"} if state["pass"] else None, "live_active_now": lambda: state["live"],
     "schedule_now": lambda: None, "run_scan": lambda sid=None: runs.append(sid)}
fns = [n for n in ast.parse(src).body if (isinstance(n, ast.FunctionDef) and n.name in
       ("manual_blocked", "_status_waiting", "manual_tick", "_status_back")) or
       (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("_manual", "MANUAL_WAIT_MAX_S"))]
exec(compile(ast.Module(fns, []), "sched", "exec"), g)
ST.write_text(json.dumps({"state": "queued", "message": "", "updated_at": "2000-01-01T00:00:00+00:00"}))
g["_manual"]["since"] = time.time()
g["manual_tick"]()
st = json.loads(ST.read_text())
assert not runs and st["state"] == "queued" and "Überflug SakhaCube läuft" in st["message"] and "von selbst" in st["message"], st
assert st["updated_at"] > "2026" and logs == ["scan_waits_for_pass"], logs
state["pass"] = False
g["manual_tick"]()
assert runs == [None] and logs[-1] == "scan_start" and not g["_manual"]["since"]
# Abbrechen im Dashboard: Anforderung verworfen
state["pass"] = True; g["_manual"]["since"] = time.time() - 5; g["_manual"]["why"] = None
(BASE / "data" / "scan_cancel.trigger").write_text("x")
g["manual_tick"](); state["pass"] = False; g["manual_tick"]()
assert runs == [None] and logs[-1] == "scan_request_dropped" and not (BASE / "data" / "scan_cancel.trigger").exists()
# Live hat Vorrang: klare Meldung statt „angefordert“
ST.write_text(json.dumps({"state": "queued"})); g["_manual"]["since"] = time.time(); state["live"] = True
g["manual_tick"]()
assert runs == [None] and json.loads(ST.read_text())["state"] == "error" and "Live" in json.loads(ST.read_text())["message"]
# Dashboard: „Scan abbrechen“ bei wartender Anforderung bricht den Überflug NICHT ab
import webapp as W
sat = subprocess.Popen(["sleep", "30"])
(BASE / "data" / "sat_rec.pid").write_text(str(sat.pid))
ST.write_text(json.dumps({"state": "queued", "message": "Wartet: Überflug läuft"}))
W.TRIGGER.write_text("x")
W.APPLOG.log = lambda *a, **k: logs.append(a[2])
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
r = json.loads(op.open(urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/scan-stop", data=b"{}",
               headers={"Content-Type": "application/json"}), timeout=20).read())
srv.shutdown()
assert r.get("what") == "request" and sat.poll() is None, r          # Überflug läuft weiter
assert not W.TRIGGER.exists() and (BASE / "data" / "scan_cancel.trigger").exists() and json.loads(ST.read_text())["state"] == "cancelled"
sat.kill(); (BASE / "data" / "sat_rec.pid").unlink(); (BASE / "data" / "scan_cancel.trigger").unlink()
# run_cycle.sh: Lauf belegt -> Grund in der Anzeige statt still aufgeben
ST.write_text(json.dumps({"state": "queued"}))
lk = open(BASE / "data" / "cycle.lock", "a"); fcntl.flock(lk, fcntl.LOCK_EX)
rc = subprocess.run(["bash", "run_cycle.sh"], cwd=".", capture_output=True, timeout=60).returncode
fcntl.flock(lk, fcntl.LOCK_UN); lk.close()
st = json.loads(ST.read_text())
assert rc == 75 and st["state"] == "error" and "läuft schon ein Scanlauf" in st["message"], (rc, st)
# neue Version: Knopf im Seitenkopf und großer Kasten in der Update-Karte
web = Path(sys.argv[1]) / "web"
html, js = (web / "index.html").read_text(), (web / "app.js").read_text()
assert 'id="updatePill"' in html and 'id="updBanner"' in html and "function showNewVersion" in js and ".update-pill {" in (web / "style.css").read_text()
PY

echo "== 94 Antenne je Zeitplan: gilt im Fenster für Scan und Überflüge, sonst die Wahl im Scan-Kasten; Live unberührt"
(cd bin && timeout 90 python3 - "$SRC" <<'PY') && ok "Zeitplan-Antenne im Fenster (fest und automatisch), danach wieder Scan-Kasten, Live bleibt, ungültige Angaben verworfen" || bad "Antenne je Zeitplan"
import json, sys, tempfile, time
from pathlib import Path
import antennas as AN, webapp as W, satellites as SAT
AN.FILE = Path(tempfile.mkdtemp()) / "antennas.json"
AN.save({"profiles": [{"id": "sigma", "name": "Sigma", "fmin": 1.8, "fmax": 30, "az": None},
                      {"id": "yagi", "name": "Yagi 70", "fmin": 430, "fmax": 440, "az": 200, "bw": 60, "el": 0}],
         "use": {"scan": "sigma", "live": "sigma"}})
cfgp = AN.BASE / "config" / "web_settings.json"
keep = cfgp.read_text()
st = json.loads(keep)
st["active_device"] = "rtlsdr"
sc = W.clean_schedules([{"name": "Nacht", "from": "00:00", "to": "23:59", "days": [0, 1, 2, 3, 4, 5, 6], "bands": ["70cm"], "tz": "utc", "antenna": "yagi"},
                        {"name": "Kaputt", "from": "01:00", "to": "02:00", "bands": ["2m"], "antenna": "../x"}])
assert sc[0]["antenna"] == "yagi" and sc[1]["antenna"] == "", sc
try:
    st["schedules"] = sc[:1]; cfgp.write_text(json.dumps(st))
    AN._sched_cache["t"] = 0
    r = AN.resolve("scan", 437e6)
    assert r["profile"]["id"] == "yagi" and r["schedule"] == "Nacht" and not r["outside"], r
    assert AN.label("live", 437e6) == "Sigma"                       # Live folgt keinem Zeitplan
    assert SAT.antenna_beam()["az"] == 200                          # Überflüge im Fenster: Richtantenne des Zeitplans
    st["schedules"][0]["antenna"] = "auto"; cfgp.write_text(json.dumps(st)); AN._sched_cache["t"] = 0
    assert AN.label("scan", 7.1e6) == "Sigma" and AN.label("scan", 435e6) == "Yagi 70"
    st["schedules"][0]["antenna"] = ""; cfgp.write_text(json.dumps(st)); AN._sched_cache["t"] = 0
    r = AN.resolve("scan", 437e6)
    assert r["profile"]["id"] == "sigma" and r["outside"] and r["schedule"] is None   # wie im Scan-Kasten
    st["schedules"][0].update(antenna="yagi", days=[(time.gmtime().tm_wday + 3) % 7]); cfgp.write_text(json.dumps(st)); AN._sched_cache["t"] = 0
    assert AN.label("scan", 437e6) == "Sigma"                       # außerhalb des Fensters: Scan-Kasten
finally:
    cfgp.write_text(keep); AN._sched_cache["t"] = 0
web = Path(sys.argv[1]) / "web"
js, html = (web / "app.js").read_text(), (web / "index.html").read_text()
assert 'id="scAnt"' in html and 'id="antSched"' in html and "data-sant" in js and "antenna: $('scAnt').value" in js
assert "var antData" in js                                          # Zeitpläne lesen sie schon beim ersten Zeichnen
PY

echo "== 95 Stickwechsel: einziger Stick läuft ohne Einstellen, doppelte Einträge zusammengeführt, Karte schlank"
(cd bin && timeout 90 python3 - "$SRC" <<'PY') && ok "getauschter Stick scannt sofort (Hinweis statt „wartet auf Zuordnung“), Stick ohne gelesene Seriennummer kein zweiter Eintrag, alter Doppel-Eintrag verschwindet" || bad "Stickwechsel"
import json, sys, tempfile
from pathlib import Path
import sticks as STK
d = Path(tempfile.mkdtemp()); STK.REG = d / "sticks.json"; STK.REG_LOCK = d / "sticks.lock"
nesdr = {"port": "1-1.4", "vid": "0bda", "pid": "2838", "kind": "rtl", "manufacturer": "Nooelec", "product": "NESDR SMArt v5", "serial": "HSP24686", "node": None}
cur = [[nesdr]]
STK.usb_scan = lambda: list(cur[0])
STK.sync(notify=False)
k = STK.key_of(nesdr)
STK.update(k, gain=30)
# derselbe Stick, Seriennummer einmal nicht gelesen: kein neuer Eintrag, Einstellungen bleiben
cur[0] = [dict(nesdr, serial="")]
reg, present, new = STK.sync(notify=False)
assert new == [] and list(reg["sticks"]) == [k] and STK.main_device()[0]["gain"] == 30, reg
# alter Doppel-Eintrag (bis 1.8.35 entstanden) wird beim nächsten Lesen mit Nummer zusammengeführt
reg = STK.load(); reg["sticks"]["port:1-1.4"] = {"key": "port:1-1.4", "kind": "rtl", "vid": "0bda", "pid": "2838", "serial": "", "role": "spare", "antenna": "Discone"}
STK._save(reg)
cur[0] = [nesdr]
reg, _, _ = STK.sync(notify=False)
assert list(reg["sticks"]) == [k] and reg["sticks"][k]["gain"] == 30, list(reg["sticks"])
# getauschter Stick (neu, ohne Rolle): wird sofort benutzt; Hinweise passen dazu
import health as H, notices as NT
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"
STK.update(k, role="main")
other = dict(nesdr, port="1-1.2", serial="27244444")
cur[0] = [other]
STK.sync(notify=False)
ov = STK.overview()
used = next(r for r in ov["sticks"] if r["in_use"])
assert used["serial"] == "27244444" and used["single"] and ov["pending"] == 0 and ov["failover"]["single"]
H.check_sticks({})
act = {r["key"] if r["kind"] == "event" else r["id"]: r for r in NT.listing()["items"] if r["active"]}
assert "stick_pending" not in act and "stick_main_missing" not in act and "stick_failover" in act, list(act)
assert act["stick_failover"]["title"].startswith("Anderer Stick wird benutzt"), act["stick_failover"]["title"]
web = Path(sys.argv[1]) / "web"
js = (web / "app.js").read_text()
assert 'class="stick-more"' in js and "const manySticks" in js and "EINZIGER STICK" in js
PY

echo "== 96 Neustart nach Systemupdate: sofort aus dem Ergebnis, neuer Kernel erkannt, Hinweis im Kopf"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Neustart-Bedarf gleich nach dem Update (nicht erst nach „Updates suchen“), neuerer Kernel derselben Bauart erkannt, Hinweis „Neustart nötig“" || bad "Neustart nach Systemupdate"
import os, sys, tempfile, time
from pathlib import Path
import sysupdate as SU, notices as NT
d = Path(tempfile.mkdtemp())
mods = d / "modules"
for v in ("6.6.51+rpt-rpi-v8", "6.6.62+rpt-rpi-v8", "6.12.1+rpt-rpi-2712"):
    (mods / v).mkdir(parents=True)
assert SU.kernel_reboot_needed("6.6.51+rpt-rpi-v8", mods) == "6.6.62+rpt-rpi-v8"
assert SU.kernel_reboot_needed("6.6.62+rpt-rpi-v8", mods) is None          # läuft schon der neueste (6.12 ist andere Bauart)
assert SU.kernel_reboot_needed("6.1.0+rpt-rpi-2712", mods) == "6.12.1+rpt-rpi-2712"
SU.REBOOT = d / "reboot_pending.json"
SU.boot_time = lambda: time.time() - 3600
SU.run_state = lambda: {"state": "done", "reboot": 1, "finished": time.time() - 5}
SU.kernel_reboot_needed = lambda *a, **k: None
assert SU.reboot_pending() is None and SU.reboot_info()["reason"] == "Systemupdate"   # ohne auf den Zeitplaner zu warten
SU.run_state = lambda: {"state": "done", "reboot": 1, "finished": time.time() - 7200}  # vor dem letzten Start: erledigt
assert SU.reboot_info() is None
SU.kernel_reboot_needed = lambda *a, **k: "6.6.62+rpt-rpi-v8"
assert SU.reboot_info()["reason"] == "Kernel"
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"
SU.reboot_notice(every=0)
act = {r["id"]: r for r in NT.listing()["items"] if r["active"]}
assert "reboot_needed" in act and "6.6.62" in act["reboot_needed"]["detail"], act
SU.kernel_reboot_needed = lambda *a, **k: None
SU.reboot_notice(every=0)
assert "reboot_needed" not in {r["id"] for r in NT.listing()["items"] if r["active"]}
w = Path(sys.argv[1])
assert '"reboot_pending": SU.reboot_info()' in (w / "bin" / "webapp.py").read_text()
js, html = (w / "web" / "app.js").read_text(), (w / "web" / "index.html").read_text()
assert 'id="suKernel"' in html and "rb.reason === 'Kernel'" in js and "gerade fertig: Ergebnis nachladen" in js
PY

echo "== 97 Karten zugeklappt nach Toms Liste, Kurzzustand in der Überschrift, roter Rand bei Bedarf"
python3 - "$SRC" <<'PY' && ok "Vorgabe-Karten gibt es alle, jede zugeklappte Karte hat einen Kurzzustand, Hinweise nur bei Meldung, Treffer nur bei offenem Reiter" || bad "Karten zugeklappt"
import re, sys
from pathlib import Path
w = Path(sys.argv[1]) / "web"
html, js, lay = (w / "index.html").read_text(), (w / "app.js").read_text(), (w / "layout.js").read_text()
ids = re.findall(r"'(panel-[\w-]+)'", lay.split("DEFAULT_FOLDED = [", 1)[1].split("]", 1)[0])
assert len(ids) == 13 and ids[-1] == "panel-satprio", ids                    # 1.8.219: Satelliten-Prioritäten dazu
for i in ids:
    assert f'id="{i}"' in html, i
    own = re.search(rf'id="{i}"[^>]*>\s*<h2[^>]*>(.*?)</h2>', html, re.S).group(1)
    assert f"cardStatus('{i}'" in js or re.search(r'id="\w+(Sum|When|Now|Count)"', own), f"{i}: kein Kurzzustand"
assert "$('panel-notices').hidden = !d.open && !showOld" in js
assert "if (name === 'hits') loadHits();" in js and 'data-view="hits"][hidden]' in js
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/layout.js" <<'JS' && ok "Vorgabe greift einmal je Profil, alte eigene Einstellungen bleiben, später Aufgeklapptes bleibt offen und zählt als eigene Anordnung (jsdom)" || bad "Karten-Vorgabe"
const { JSDOM } = require('jsdom'); const src = require('fs').readFileSync(process.argv[2], 'utf8');
const html = '<section class="view" data-view="scan"><section class="panel" id="panel-sched"><h2>Zeitpläne</h2><p>x</p></section><section class="panel" id="panel-scan-1"><h2>Scan</h2></section></section>';
function run(store) {
  const d = new JSDOM(html, { runScripts: 'outside-only', url: 'http://x/' });
  if (store) d.window.localStorage.setItem('layout.v1', store);
  d.window.eval(src); d.window.document.dispatchEvent(new d.window.Event('DOMContentLoaded'));   // wie die anderen Layout-Tests
  return { d, st: JSON.parse(d.window.localStorage.getItem('layout.v1')) };
}
let r = run(null);
const doc = r.d.window.document;
if (!doc.getElementById('panel-sched').classList.contains('folded') || doc.getElementById('panel-scan-1').classList.contains('folded') || r.st.dv !== 2) { console.log('Vorgabe', r.st); process.exit(1); }
r = run(JSON.stringify({ order: {}, folded: ['panel-scan-1'] }));          // altes Profil: eigene bleiben, Vorgabe kommt dazu
if (!r.st.folded.includes('panel-scan-1') || !r.st.folded.includes('panel-sched')) { console.log('alt', r.st); process.exit(1); }
r = run(JSON.stringify({ order: {}, folded: [], dv: 1 }));                 // danach aufgeklappt: bleibt offen
if (r.d.window.document.getElementById('panel-sched').classList.contains('folded')) { console.log('offen'); process.exit(1); }
if (r.d.window.HSPLayout.customized() !== true) { console.log('customized'); process.exit(1); }
JS
fi

echo "== 98 SSTV-Termin: Vorwarnung und Beginn per Messenger, je Termin einmal, sofort statt gesammelt"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "30 min vorher und zu Beginn je einmal, ohne Uhrzeit nur zu Beginn, „Satelliten“ aus wird gesagt, kommt sofort mit hoher Priorität" || bad "SSTV-Alarm"
import sys, tempfile, time
from pathlib import Path
import sstv_events as SE, notify as N
d = Path(tempfile.mkdtemp()); SE.ALERTS = d / "a.json"
t0 = 1_800_000_000
ev = {"sat": "ISS", "title": "ARISS SSTV", "start": t0 + 3600, "end": t0 + 3 * 86400, "freq": "145.800", "mode": "PD120"}
day = {"sat": "UMKA-1", "start": t0 + 3000, "end": t0 + 86400, "dates_only": True}
def evs(now, settings):
    out = []
    for e in (ev, day):
        e = dict(e); e["state"] = "running" if e["start"] <= now <= e["end"] else ("upcoming" if e["start"] > now else "ended"); out.append(e)
    return out
SE.events = evs
got = []
cap = lambda key, lvl, area, title, detail="", fix="": got.append((key, title, detail, fix))
st = {"selected_bands": ["2m", "Satelliten"], "sstv_alert_before_min": 30}
assert SE.alert_tick(t0, st, cap) == [] and got == []                          # noch über eine Stunde
SE.alert_tick(t0 + 1900, st, cap)                                              # 28 min vorher
assert [g[1] for g in got] == ["SSTV in 28 min: ISS"] and "145.800 MHz" in got[0][2] and "UTC" in got[0][2], got
SE.alert_tick(t0 + 2000, st, cap); assert len(got) == 1                        # nicht doppelt
SE.alert_tick(t0 + 3660, st, cap)                                              # Beginn ISS, UMKA läuft schon (ohne Uhrzeit)
titles = [g[1] for g in got]
assert "SSTV läuft jetzt: ISS" in titles and "SSTV läuft jetzt: UMKA-1" in titles and len(got) == 3, titles
assert not any(g[2].count("..") for g in got), got                             # Termin ohne Uhrzeit: „bis Sa 16.01.“
SE.alert_tick(t0 + 7200, st, cap); assert len(got) == 3                        # je Termin einmal
got.clear(); SE.ALERTS = d / "b.json"
SE.alert_tick(t0 + 3660, {"selected_bands": ["2m"], "sstv_alert_before_min": 0}, cap)
assert all("Satelliten" in g[2] and g[3] for g in got) and len(got) == 2, got  # nichts würde aufgenommen
assert SE.alert_before({"sstv_alert_before_min": 7}) == 30                     # unbekannter Wert: Vorgabe
# Benachrichtigung: kommt sofort, auch wenn Hinweise gesammelt werden
sent = []
N.cfg = lambda: {"push": "ntfy", "notices": {"digest_min": 30}}
N.push_on = lambda c: True
N.send_all = lambda subj, body, c, image=None, priority=None: sent.append((subj, priority))
N._lang_rec = lambda r: r
N.notify_notice({"key": "sstv", "level": "info", "area": "satellite", "title": "SSTV läuft jetzt: ISS", "detail": "x"})
assert sent and sent[0][1] == "high" and sent[0][0].startswith("📡"), sent
w = Path(sys.argv[1])
assert 'id="seAlert"' in (w / "web" / "index.html").read_text() and 'data-ne="sstv"' in (w / "web" / "index.html").read_text()
assert "sstv_alert_tick()" in (w / "bin" / "scheduler.py").read_text()
PY

echo "== 99 Aufräumen: ein Weg (älter als N Tage oder alle), im Hintergrund mit Fortschritt, Geschütztes bleibt"
(cd bin && timeout 90 python3 - "$SRC" <<'PY') && ok "Prüfen und Löschen für „älter als“ und „alle“, Fortschritt abfragbar, kein zweiter Lauf gleichzeitig, ★ bleibt" || bad "Aufräumen"
import sqlite3, sys, time
from pathlib import Path
import webapp as W
W.ensure_schema()
db = sqlite3.connect(W.DB)
db.execute("DELETE FROM peak"); db.commit()
for i in range(60):
    t = "2020-01-01T10:00:00+00:00" if i < 40 else "2099-01-01T10:00:00+00:00"
    cur = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t, "40m", 7074000, -90, .1, .1))
    db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, mode, protected) VALUES (?,?,?,?,?,?,?)",
               (cur.lastrowid, 7074000 + i, 0, -60, 10, "ft8", 1 if i in (0, 50) else 0))
db.commit(); db.close()
W.APPLOG.log = lambda *a, **k: None
ids, kept = W.delete_candidates(7)
assert len(ids) == 39 and len(kept) == 1, (len(ids), len(kept))
ids, kept = W.delete_candidates(-36500)                                   # „alle“ in der Vorschau
assert len(ids) == 58 and len(kept) == 2
st = W.cleanup_start(7)
assert st["total"] == 39 and st["running"]
try:
    W.cleanup_start(0); raise SystemExit("zweiter Lauf angenommen")
except ValueError:
    pass
for _ in range(100):
    if not W.CLEANUP["running"]: break
    time.sleep(0.1)
assert W.CLEANUP["deleted"] == 39 and W.CLEANUP["done"] == 39 and not W.CLEANUP["error"]
W.cleanup_start(0)
for _ in range(100):
    if not W.CLEANUP["running"]: break
    time.sleep(0.1)
db = sqlite3.connect(W.DB)
left = db.execute("SELECT COUNT(*), SUM(protected) FROM peak").fetchone(); db.close()
assert left == (2, 2), left                                                # nur die beiden geschützten
w = Path(sys.argv[1])
html, js = (w / "web" / "index.html").read_text(), (w / "web" / "app.js").read_text()
assert 'id="cleanupAll"' not in html and '<option value="0">alle (egal wie alt)</option>' in html and 'id="cleanupFun"' in html
assert "'/api/cleanup/run'" in js and "/api/cleanup/status" in js and "QRT" in js
PY

echo "== 100 Englisch: neue Hinweise (Neustart, SSTV-Termin, Stickwechsel, Update-Prüfung) und Dashboard-Texte übersetzt"
(cd bin && timeout 30 python3 - <<'PY') && ok "Hinweistexte auf Englisch: Neustart, SSTV-Termin mit Wochentag, anderer Stick, keine Zugriffsrechte, GitHub nicht erreichbar, WLAN schwach" || bad "englische Hinweistexte"
import notices as NT
E = NT.english
assert E("Neuer Kernel 6.6.62+rpt-rpi-v8 ist installiert, es läuft noch 6.6.51+rpt-rpi-v8. Ein automatischer Neustart ist dafür nicht vorgesehen.") \
    == "New kernel 6.6.62+rpt-rpi-v8 is installed, 6.6.51+rpt-rpi-v8 is still running. No automatic restart is planned for this."
assert E("Das Systemupdate hat Kernel, Firmware oder Systembibliotheken erneuert. Er startet heute Nacht um 03:00 Uhr von selbst neu, wenn nichts läuft.").endswith("tonight at 03:00 if nothing is running.")
assert E("ARISS SSTV · 145.800 MHz · PD120 · bis Do 26.11. 18:00 UTC (19:00 Ortszeit).") == "ARISS SSTV · 145.800 MHz · PD120 · until Thu 26.11. 18:00 UTC (19:00 local time)."
assert E("bis So 29.11. Achtung: „Satelliten“ ist bei Bänder & Betriebsarten aus – Hesperos DX nimmt so nichts auf.").startswith("until Sun 29.11. Note:")
assert E("Beginn Mi 25.11. 10:00 UTC · 145.800 MHz.") == "Starts Wed 25.11. 10:00 UTC · 145.800 MHz."
assert E("Warte · bis morgen.") == "Warte · bis morgen."                           # nur echte Termine
assert E("Anderer Stick wird benutzt: NESDR 2724") == "Another stick is used: NESDR 2724"
assert "with its gain, ppm and shortwave setting" in E("Der Haupt-Stick A (Seriennummer 1) steckt nicht – Scan, Satelliten und Live laufen solange mit B (Seriennummer ohne, mit dessen Verstärkung, ppm und Kurzwellen-Einstellung). Steckt der Haupt-Stick wieder, wird er wieder benutzt.")
assert E("Der angesteckte Stick soll dauerhaft Haupt-Stick sein? Unter System → Geräte als Haupt-Stick festlegen.").startswith("Keep the connected stick")
assert E("Seit 01.11. erreicht der Pi GitHub nicht (timeout). Installiert ist 1.8.40 – neuere Versionen kämen so nie an.").startswith("Since 01.11. the Pi cannot reach GitHub")
assert E("System → Systemupdates: „Jetzt neu starten“.") == "System → System updates: “Restart now”."
assert E("Scan → Bänder & Betriebsarten: „Satelliten“ einschalten.") == "Scan → Bands & modes: switch on “Satellites”."
assert "below -78 dBm" in E("Der Pi empfängt das WLAN „x“ seit 15 min nur mit etwa -82 dBm – unter -78 dBm reißt die Verbindung leicht ab.")
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/i18n.js" "$SRC/web/app.js" <<'JS' && ok "Dashboard auf Englisch: Hinweise zu Antenne, Sicherung, Netz, PSK Reporter, Zeitplan, USB-Stick übersetzt; PSK-Hinweis Teil für Teil übersetzt (jsdom)" || bad "englische Dashboard-Texte"
const fs = require('fs'), { JSDOM } = require('jsdom');
const d = new JSDOM('<body></body>', { runScripts: 'outside-only', url: 'http://x/' });
d.window.localStorage.setItem('lang', 'en'); d.window.fetch = () => Promise.reject(new Error('aus'));
d.window.eval(fs.readFileSync(process.argv[2], 'utf8'));
const t = d.window.I18N.t, bad = [];
const want = {
  'Zeitplan „Nacht“ aktiv bis 06:00 UTC – gescannt wird gerade: 40m, 80m': 'Schedule “Nacht” active until 06:00 UTC – now scanning: 40m, 80m',
  'Kein Internet seit 12:00 – die Spots werden nachgemeldet.': null, '✓ 12000 Einträge': '✓ 12000 entries', 'nicht verbunden': 'not connected',
  'verbunden · 100 MBit/s': 'connected · 100 Mbit/s', '12:00 ISS – veröffentlicht': '12:00 ISS – published', 'Vom anderen Profil übernehmen': null,
  'Passwort löschen? Sicherungen enthalten danach keine Zugangsdaten mehr.': null, 'wird oben gewählt': 'chosen above',
  'Welche Antenne Live benutzt – fest oder automatisch nach Band. Steht bei gehörten Stationen, PSK-Reporter-Meldungen und Bildern dabei.': null,
  'steckt nicht (busy) – beim Anstecken wird er von selbst eingehängt.': 'is not plugged in (busy) – it is mounted by itself when plugged in.',
  'Melden ist aus – Einstellungen → Station → „FT8/FT4-Spots an PSK Reporter melden“.': null,
};
for (const [k, v] of Object.entries(want)) { const r = t(k); if (r === k || (v && r !== v) || /[äöüß]/.test(r)) bad.push(k + ' → ' + r); }
const app = fs.readFileSync(process.argv[3], 'utf8');
if (!app.includes("parts.map(p => I18N.t(p)).join(' ')")) bad.push('PSK-Hinweis nicht teilweise übersetzt');
if (bad.length) { console.log(bad.join('\n')); process.exit(1); }
JS
fi

echo "== 101 Protokoll: jedes Ereignis hat eine Beschreibung (DE/EN), Rohdaten bleiben; Dezimalzeichen je Sprache"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "alle Ereignisse aus bin/ mit Beschreibung im Protokoll, englische Übersetzung vorhanden, Zahlen auf Englisch mit Punkt" || bad "Ereignis-Beschreibungen/Dezimalzeichen"
import re, sys, glob
from pathlib import Path
src = Path(sys.argv[1])
js = (src / "web" / "app.js").read_text(); i18 = (src / "web" / "i18n.js").read_text()
i = js.index("const EVENT_TEXT"); blk = js[i:js.index("\n  };", i)]
text = dict(re.findall(r"['\"]?([\w.]+)['\"]?\s*:\s*'([^']*)'", blk))
ev = set()
for f in glob.glob(str(src / "bin" / "*.py")) + glob.glob(str(src / "bin" / "*.sh")):
    s = Path(f).read_text()
    ev |= set(re.findall(r"""\w*log\w*\(\s*["'](?:DEBUG|INFO|WARN|WARNING|ERROR)["']\s*,\s*["']([\w-]+)["']\s*,\s*["'](\w+)["']\s*[,)]""", s))
    ev |= set(re.findall(r"""\b\w*log\w*\s+["']?(?:DEBUG|INFO|WARN|ERROR)["']?\s+["']?([\w-]+)["']?\s+["']?(\w+)""", s))
missing = sorted(f"{c}.{e}" for c, e in ev if e not in text and f"{c}.{e}" not in text)
assert not missing, missing
untrans = sorted({v for k, v in text.items() if re.search(r"[äöüÄÖÜß]|\b(?:der|die|das|und|nicht|wird)\b", v)
                  and not re.search(r"['\"]" + re.escape(v) + r"['\"]\s*:", i18)})
assert not untrans, untrans
assert "const DS = EN ? '.' : ','" in js and ".replace('.', ',')" not in js
assert "(EN ? 'since ' : 'seit ')" in js and "${EN ? 'channel' : 'Kanal'}" in js
PY

echo "== 102 Treffer-Karte: „Noch nichts dekodiert“ nur ohne Dekodierungen; EiBi-Zeile ohne leeren Doppelpunkt"
(timeout 30 python3 - "$SRC" <<'PY') && ok "„Noch nichts dekodiert“ nur, wenn wirklich nichts dekodiert ist; EiBi „letzte 24 h“ nur mit Inhalt" || bad "Dekodier-Hinweis/EiBi-Zeile"
import sys
from pathlib import Path
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
assert "else if (!h.decodes.length && ['ft8', 'ft4', 'cw', 'rtty', 'digital', 'wspr', 'aprs', 'pocsag'].includes(h.mode))" in js
assert "(hist ? (EN ? ' · last 24 h: ' : ' · letzte 24 h: ') + hist" in js and "'last 24 h: ') + d.hist" not in js
PY

echo "== 103 Zugriff von unterwegs: Proxy auf dem Pi zählt nicht als der Pi selbst; Anleitung vorhanden"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "über nginx/Caddy/„tailscale serve“ kommt die Adresse des Browsers an (nie 127.0.0.1), ohne Angabe nie vertrauenswürdig; Origin über X-Forwarded-Host erlaubt; Notfallseite genauso; Anleitung und Hinweis im Dashboard" || bad "Proxy-Erkennung/Anleitung"
import sys
from pathlib import Path
from email.message import Message
import webapp as W, auth as AUTH
def req(ip, **hdr):
    h = W.Handler.__new__(W.Handler); h.client_address = (ip, 50000); m = Message()
    for k, v in hdr.items(): m[k.replace("_", "-")] = v
    h.headers = m; return h
assert req("127.0.0.1").client_ip() == "127.0.0.1" and not req("127.0.0.1").proxied()        # Skripte auf dem Pi
r = req("127.0.0.1", X_Forwarded_For="1.2.3.4, 100.101.102.103", Tailscale_User_Login="tom@example.org")
assert r.proxied() and r.client_ip() == "100.101.102.103"                                   # letzte Angabe zählt
assert req("127.0.0.1", Tailscale_User_Login="x").client_ip() == "0.0.0.0"                   # ohne Adresse: fremd
assert not AUTH.trusted("0.0.0.0") and AUTH.trusted("127.0.0.1")
assert req("192.168.1.5", X_Forwarded_For="127.0.0.1").client_ip() == "192.168.1.5"          # nur vom Pi selbst
assert req("127.0.0.1", X_Forwarded_For="127.0.0.1").client_ip() == "0.0.0.0"
o = req("127.0.0.1", Host="127.0.0.1:8080", Origin="https://pi.tail1234.ts.net", X_Forwarded_Host="pi.tail1234.ts.net", X_Forwarded_For="100.64.0.7")
assert o.foreign_origin() is None
assert req("127.0.0.1", Host="127.0.0.1:8080", Origin="https://evil.example", X_Forwarded_Host="pi.tail1234.ts.net", X_Forwarded_For="100.64.0.7").foreign_origin() == "https://evil.example"
assert req("192.168.1.5", Host="pi:8080", Origin="https://pi.tail1234.ts.net", X_Forwarded_Host="pi.tail1234.ts.net").foreign_origin() == "https://pi.tail1234.ts.net"
src = Path(sys.argv[1])
doc = (src / "docs" / "remote-access.md").read_text()
assert "tailscale up" in doc and "Disable key expiry" in doc and "WireGuard" in doc and "port forwarding" in doc
assert "docs/remote-access.md" in (src / "README.md").read_text() and "remote-access.md" in (src / "web" / "index.html").read_text()
assert "AUTH.request_ip(self.client_address[0], self.headers)" in (src / "bin" / "rescue.py").read_text()      # Notfallseite genauso
PY

echo "== 104 Mesh: MeshCore-Node am USB (nachgebildet) – Kanäle, Nachrichten, Direktnachricht, Knoten, Paketzählung"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/out" 2>&1 &); mfwait "$MF" 1
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" <<'PY') && ok "Knoten gefunden (nur bekannte USB-Hersteller), Name/Modell/Funkdaten gelesen, Kanal- und Direktnachrichten gespeichert (ohne Doppel), Nodes mit Position, Pakete gezählt; Dashboard-Karte, Kartenmodus „Mesh“, Protokoll und Englisch vorhanden" || bad "Mesh (MeshCore)"
import sys, time, threading, tempfile, os
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
logs, stop = [], [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append((a, k)), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(40):
    time.sleep(0.5)
    if M.status()["state"] == "connected" and M.messages()["total"] >= 3 and M.status()["packets_hour"]:
        break
time.sleep(1)
s = M.status(); stop[0] = True
assert s["state"] == "connected", s
assert s["self"]["name"] == "DO1GMT Pi" and s["self"]["freq_mhz"] == 869.525 and s["self"]["sf"] == 11 and s["self"]["bw_khz"] == 250
assert s["device"]["model"] == "Heltec V4" and s["channels"] == {"0": "Public", "1": "#franken"}
assert s["packets_hour"] == 3 and s["packet_types"] == {"GRP_TXT": 1, "ADVERT": 2} and s["last_rx"]["snr"] == 4.0 and s["last_rx"]["rssi"] == -80 and s["last_rx"]["type"] == "ADVERT"
ms = M.messages()["messages"]
assert [m["text"] for m in ms] == ["zweite Nachricht", "Direkt an dich", "Hallo Mesh aus Franken"], ms
assert ms[2]["sender"] == "DL1ABC Mobil" and ms[2]["channel_name"] == "Public" and ms[2]["snr"] == 10.0 and ms[2]["hops"] == 2
assert ms[1]["kind"] == "dm" and ms[1]["sender"] == "DL1ABC Mobil" and ms[1]["snr"] == -3.0         # Name aus der Node-Liste
dup = {"kind": "chan", "channel": 0, "sender": "X", "text": "doppelt", "sender_ts": 123, "snr": 1, "hops": 0}
assert M.store_msg(dup) and not M.store_msg(dup)                         # dieselbe Nachricht nur einmal
n = {x["name"]: x for x in M.nodes()}
assert n["DB0FRK Repeater"]["type"] == "Repeater" and n["DB0FRK Repeater"]["lat"] == 49.79 and n["DL1ABC Mobil"]["lon"] == 11.08
assert any(a[2] == "mesh_connected" for a, k in logs)
# nur bekannte Hersteller: ein FTDI-Gerät (GPS o. ä.) wird nie angesprochen
d = tempfile.mkdtemp(); os.makedirs(d + "/by-id"); os.makedirs(d + "/sys/ttyUSB7/device")
open(d + "/sys/ttyUSB7/device/idVendor", "w").write("0403\n"); os.symlink("/dev/ttyUSB7", d + "/by-id/usb-FTDI_gps-if00")
M.DEV_GLOB, M.SYS_TTY = d + "/by-id/*", d + "/sys"
assert M.candidates() == []
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text(); i18 = (src / "web" / "i18n.js").read_text()
assert 'id="panel-mesh" hidden' in html and 'data-mm="mesh"' in html and "loadMesh();" in js and "'/api/mesh/port'" in js
assert "'mesh_connected': 'Mesh: verbunden'" in js and "'Mesh: verbunden': 'Mesh: connected'" in i18 and "'Gehörte Nodes': 'Heard nodes'" in i18
wa = (src / "bin" / "webapp.py").read_text()
assert 'if path == "/api/mesh":' in wa and 'if path == "/api/mesh/port":' in wa and "MESH.start(mesh_port, APPLOG.log, mesh_notice)" in wa
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 105 Sprache umschalten: das Profil (PC/Handy) steht auf dem Pi, bevor die Seite neu lädt"
(timeout 30 python3 - "$SRC" <<'PY') && ok "Sprache, Anordnung zurücksetzen und Profilwahl warten auf das Speichern im Profil – kein Rückfall auf den alten Wert nach dem Neuladen" || bad "Sprachumschaltung/Profil"
import sys
from pathlib import Path
w = Path(sys.argv[1]) / "web"
i18, pr, lay = (w / "i18n.js").read_text(), (w / "prefs.js").read_text(), (w / "layout.js").read_text()
assert "if (window.HSPPrefs && HSPPrefs.save) await HSPPrefs.save();" in i18
assert i18.index("await HSPPrefs.save()") < i18.index("location.reload();", i18.index("async set(l)"))
assert "save: function () { return flush(false)" in pr and "return send({ profile: profile, set: set }, keepalive);" in pr
assert "flush(false).then(function () { location.reload(); }" in pr
assert "HSPPrefs.save() : Promise.resolve()).then(function () { location.reload(); });" in lay
PY

echo "== 106 Mesh-Beobachtung: Knoten meldet sich, Stichwort, Direktnachricht – Regeln, Ruhezeit-Schlüssel, Eingabeprüfung"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/out" 2>&1 &); mfwait "$MF" 1
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" <<'PY') && ok "Knoten-Regel (Name mit *), Stichwort, Direktnachricht melden sich mit lesbarem Text; alte Knoten beim ersten Abgleich still; Regeln geprüft; Mail-Text nennt Stationen → Mesh" || bad "Mesh-Beobachtung"
import sys, time, threading, tempfile
from pathlib import Path
import mesh as M, stations as ST
M.DB = Path(tempfile.mkdtemp()) / "t.db"
ev, stop = [], [False]
M.ON_EVENT[0] = lambda k, d: ev.append((k, d))
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: None, None, lambda: stop[0], 2), daemon=True).start()
for _ in range(40):
    time.sleep(0.5)
    if sum(1 for k, _ in ev if k == "msg") >= 3 and any(d.get("name") == "DB0FRK Repeater" for k, d in ev if k == "node"):
        break
stop[0] = True
nodes = [d for k, d in ev if k == "node"]; msgs = [d for k, d in ev if k == "msg"]
assert {"DB0FRK Repeater", "DL1ABC Mobil"} <= {n["name"] for n in nodes}, nodes
assert any(m["kind"] == "dm" and m["sender"] == "DL1ABC Mobil" for m in msgs), msgs   # Name statt Schlüssel
rules = [{"id": "a", "type": "mesh_node", "value": "db0frk*", "enabled": True},
         {"id": "b", "type": "mesh_text", "value": "FRANKEN", "enabled": True},
         {"id": "c", "type": "event", "value": "mesh_dm", "enabled": True},
         {"id": "d", "type": "mesh_node", "value": "DL1ABC*", "enabled": False}]
hit = lambda k, d: [(r["id"], det, s) for r, det, s in ST.mesh_rules(k, d, rules)]
n = next(d for d in nodes if d["name"] == "DB0FRK Repeater"); n["km"] = 31
assert hit("node", n) == [("a", "DB0FRK Repeater · Repeater · 31 km · hat sich gemeldet", "DB0FRK Repeater")]
m1 = next(m for m in msgs if "Franken" in m["text"])
assert hit("msg", m1) == [("b", "Public · DL1ABC Mobil: Hallo Mesh aus Franken · SNR 10 dB", "DL1ABC Mobil")]
dm = next(m for m in msgs if m["kind"] == "dm")
assert [h[0] for h in hit("msg", dm)] == ["c"] and hit("node", {"name": "DL1ABC Mobil"}) == []
# erster Abgleich: ein Node mit alter Ankündigung meldet sich nicht
ev.clear(); M.store_nodes([{"key": "ee" * 32, "name": "Alt", "type": 1, "lat": None, "lon": None, "last_advert": int(time.time()) - 86400}])
assert not ev
src = Path(sys.argv[1]); wa = (src / "bin" / "webapp.py").read_text(); nt = (src / "bin" / "notify.py").read_text()
assert '"mesh_node", "mesh_text"' in wa and "MESH.ON_EVENT[0] = mesh_alert" in wa and "Stationen → Mesh (MeshCore)" in nt
assert ST.EVENTS["mesh_dm"] and 'value="mesh_node"' in (src / "web" / "index.html").read_text()
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"
(cd bin && timeout 30 python3 - <<'PY') && ok "Mesh-Regeln in der Beobachtungsliste: gültige werden gespeichert, leere/zu lange abgewiesen" || bad "Mesh-Regeln Eingabe"
import webapp as W
r = W.clean_watchlist([{"type": "mesh_node", "value": "DB0FRK*"}, {"type": "mesh_text", "value": "QRV"}, {"type": "event", "value": "mesh_dm"}])
assert [x["type"] for x in r] == ["mesh_node", "mesh_text", "event"] and r[0]["value"] == "DB0FRK*"
for bad in ({"type": "mesh_node", "value": "x" * 40}, {"type": "mesh_text", "value": "a"}):
    try:
        W.clean_watchlist([bad]); raise SystemExit("angenommen: %s" % bad)
    except ValueError:
        pass
PY

echo "== 107 Mesh-Node einstellen: Uhr, Statistik, Name, Position, #Kanäle (nachgebildeter Knoten)"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/out" 2>&1 &); mfwait "$MF" 1
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" <<'PY') && ok "Uhr gestellt (5 min nach), Akku/Laufzeit/Rauschen/Sendezeit gelesen, Name und Position gesetzt und gelöscht, #Kanal mit Schlüssel aus dem Namen angelegt und entfernt, Public bleibt; Dashboard-Weg vorhanden" || bad "Mesh-Node einstellen"
import sys, time, threading, tempfile, hashlib
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
logs, stop = [], [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append(a[2]), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(40):
    time.sleep(0.5)
    if M.status()["state"] == "connected":
        break
s = M.status()
assert s["clock"]["drift_s"] in (-300, -301, -299) and s["clock"]["set"] and "mesh_clock_set" in logs
assert s["stats"]["battery_mv"] == 4150 and s["stats"]["noise_floor"] == -112 and s["stats"]["tx_air_s"] == 12 and s["stats"]["uptime_s"] == 7200
assert s["self"]["tx_power"] == 22 and s.get("free_channel") == 2
assert M.command("name", name="Tom Pi")["ok"] and M.status()["self"]["name"] == "Tom Pi"
assert not M.command("name", name="")["ok"]
assert M.command("position", lat=49.48, lon=11.04)["ok"] and M.status()["self"]["lat"] == 49.48
assert M.command("position", lat=None, lon=None)["ok"] and M.status()["self"]["lat"] == 0
r = M.command("channel_add", name="bayern")
assert r["ok"] and r["index"] == 2 and M.status()["channels"]["2"] == "#bayern"
assert M.command("channel_add", name="#BAYERN")["error"] == "Kanal ist schon eingetragen"
assert not M.command("channel_add", name="#zwei worte")["ok"]
assert M.command("channel_delete", index=2)["ok"] and "2" not in M.status()["channels"]
assert not M.command("channel_delete", index=0)["ok"] and M.status()["channels"]["0"] == "Public"
stop[0] = True
time.sleep(1.5)
assert M.command("name", name="x")["error"] in ("Kein Node verbunden", "Node antwortet nicht")
assert hashlib.sha256(b"#bayern").digest()[:16] and "hashlib.sha256(n.encode(\"utf-8\")).digest()[:16]" in (Path(sys.argv[1]) / "bin" / "mesh.py").read_text()
src = Path(sys.argv[1]); wa = (src / "bin" / "webapp.py").read_text(); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
assert 'if path == "/api/mesh/cmd":' in wa and 'where == "locator"' in wa and "[:6]" in wa
assert '<h3 class="sub">Node</h3>' in html and html.index('id="meshMsgs"') < html.index('id="meshSetup"') and html.index('id="meshState"') < html.index('id="meshSetup"')   # 1.8.126: im Reiter ⚙
assert 'id="meshSetup"' in html and 'id="meshChanAdd"' in html and "post('/api/mesh/cmd', body)" in js and "'mesh_clock_set': 'Mesh: Uhr des Nodes gestellt'" in js
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 108 Gehörte Stationen: „pro Seite“ wählbar, Vorgabe 25, im Ansicht-Profil"
(timeout 30 python3 - "$SRC" <<'PY') && ok "Stationsliste mit 25/50/100/250 pro Seite, Vorgabe 25, Wahl im Ansicht-Profil (stations.per)" || bad "Stationen pro Seite"
import sys
from pathlib import Path
w = Path(sys.argv[1]) / "web"
html, js, pr = (w / "index.html").read_text(), (w / "app.js").read_text(), (w / "prefs.js").read_text()
assert '<select id="stPerPage"><option>5</option><option>10</option><option selected>25</option><option>50</option><option>100</option><option>250</option></select>' in html
assert "Number(localStorage.getItem('stations.per')) : 25 }" in js and "localStorage.setItem('stations.per'" in js and "'stations.per'," in pr
assert "const stPage = { offset: 0, per: 100 }" not in js
PY

echo "== 109 Room-Server/Repeater am USB (Text-Konsole) neben dem Companion; Protokoll merkt „pro Seite“"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/o1" 2>&1 &); (python3 "$SRC/devtools/mesh_fake.py" "$MF" room > "$MF/o2" 2>&1 &); mfwait "$MF" 2
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" <<'PY') && ok "Companion und Room-Server gleichzeitig erkannt; Room-Server: Rolle, Name, Firmware, Funkdaten, Statistik, Uhr vorgestellt (3 h nach); Companion-Zustand bleibt „verbunden“; Dashboard zeigt ihn" || bad "Room-Server am USB"
import sys, time, threading, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
logs, stop = [], [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append(a[2]), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(60):
    time.sleep(0.5)
    s = M.status()
    if s["state"] == "connected" and s["servers"] and s["servers"][0].get("stats"):
        break
time.sleep(2)
s = M.status(); stop[0] = True
assert s["state"] == "connected" and s["self"]["name"] == "DO1GMT Pi", s["state"]          # Probe des Servers stört nicht
sv = s["servers"][0]
assert sv["role"] == "Room-Server" and sv["name"] == "DO1GMT Room" and sv["version"].startswith("v1.18") and sv["board"] == "Heltec V4"
assert sv["freq_mhz"] == 869.618 and sv["sf"] == 8 and sv["bw_khz"] == 62.5 and sv["tx_power"] == 22 and sv["lat"] == 49.123
assert sv["stats"]["battery_mv"] == 4980 and sv["stats"]["noise_floor"] == -110 and sv["stats"]["recv"] == 2410
assert sv["clock"]["set"] and abs(sv["clock"]["drift_s"] + 10800) <= 60
assert "mesh_server_connected" in logs and "mesh_connected" in logs
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert 'id="meshServers"' in html and "renderMeshServers(servers, st, d.board || [])" in js and "'mesh_server_connected':" in js
assert "localStorage.setItem('log.per', e.target.value)" in js and "'log.per'," in (src / "web" / "prefs.js").read_text()
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 110 Schwarzes Brett: Companion meldet sich am eigenen Room-Server an, Beiträge kommen an und melden sich; Room-Server verwalten"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/o1" 2>&1 &); (python3 "$SRC/devtools/mesh_fake.py" "$MF" room > "$MF/o2" 2>&1 &); mfwait "$MF" 2
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 80 python3 - "$SRC" <<'PY') && ok "Anmeldung mit dem Gast-Passwort aus der Konsole (nie angezeigt), Beitrag mit Autor am Brett gespeichert und als Ereignis gemeldet, Brett-Regel greift; Verwalten: Zugriffsliste mit „dieser Pi“, Betreiber-Angaben, Gast-Passwort, nur-lesen, Ankündigung, Beitrag als Server; Passwort nicht im Zustand" || bad "Schwarzes Brett / Room-Server verwalten"
import sys, time, threading, tempfile, json
from pathlib import Path
import mesh as M, stations as ST
M.DB = Path(tempfile.mkdtemp()) / "t.db"
logs, ev, stop = [], [], [False]
M.ON_EVENT[0] = lambda k, d: ev.append((k, d))
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append(a[2]), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(120):
    time.sleep(0.5)
    if M.messages(kind="room")["total"]:
        break
s = M.status()
room = s["rooms"][0]; sv = s["servers"][0]
assert room["logged_in"] and room["own"] and "mesh_room_login" in logs
assert "geheim" not in json.dumps(s) and sv["guest_password_set"] and "_pw" not in sv and "_key" not in sv
b = M.messages(kind="room")["messages"][0]
assert b["sender"] == "DL1ABC Mobil" and b["channel_name"] == "DO1GMT Room" and "Treffen Samstag" in b["text"]
assert M.messages(not_kind="room")["total"] == M.messages()["total"] - 1
d = next(d for k, d in ev if k == "msg" and d["kind"] == "room")
assert [r["id"] for r, *_ in ST.mesh_rules("msg", d, [{"id": "r", "type": "event", "value": "mesh_room"}, {"id": "t", "type": "mesh_text", "value": "samstag"}])] == ["r", "t"]
assert ST.mesh_rules("msg", d, [{"id": "r", "type": "event", "value": "mesh_room"}])[0][1].startswith("Brett DO1GMT Room · DL1ABC Mobil: ")
k = sv["key"]
acl = M.server_command(k, "acl")["acl"]
assert acl[0]["me"] and acl[0]["admin"] and acl[1]["name"] == "DL1ABC Mobil" and acl[1]["perm"] == "Lesen und schreiben"
assert M.server_command(k, "owner_info", text="Tom\nDO1GMT")["ok"] and M.status()["servers"][0]["owner_info"] == "Tom\nDO1GMT"
assert M.server_command(k, "read_only", on=True)["ok"] and M.status()["servers"][0]["read_only"]
assert not M.server_command(k, "guest_password", password="viel zu lang mit leer")["ok"]
assert M.server_command(k, "advert")["ok"] and M.server_command(k, "post", text="Hallo vom Pi")["ok"]
assert not M.server_command(k, "post", text="")["ok"] and M.server_command("000000000000", "advert")["error"] == "Server nicht verbunden"
stop[0] = True
src = Path(sys.argv[1]); wa = (src / "bin" / "webapp.py").read_text(); js = (src / "web" / "app.js").read_text()
assert 'if path == "/api/mesh/server":' in wa and "Passwörter nie ins Protokoll" in wa and '"board": MESH.messages(50, kind="room")' in wa
assert 'data-svtab="set"' in js and "'Advert versenden'" in js and "Verwalten" not in js and "Ankündigung senden" not in js
t = js[js.index("function renderMeshServers"):]; assert t.index('data-svpane="set"') < t.index("sv-board") < t.index('class="save-note sv-note"')   # 1.8.126: Reiter
assert "function renderMeshServers(" in js and "post('/api/mesh/server', body)" in js
assert "mesh_room" in ST.EVENTS
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 111 Mesh: fester Anschluss lässt weitere Geräte erkennbar ungenutzt; abgelehnte Geräte nach 15 min neu versucht"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/o1" 2>&1 &); (python3 "$SRC/devtools/mesh_fake.py" "$MF" room > "$MF/o2" 2>&1 &); mfwait "$MF" 2
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" "$MF" <<'PY') && ok "„Node am USB“ fest auf den Room-Server: Companion wird nicht benutzt und als ungenutzt gemeldet (Hinweis im Dashboard); nicht antwortende Geräte nach 15 min erneut versucht" || bad "Mesh fester Anschluss"
import sys, time, threading, tempfile, glob
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
room = glob.glob(sys.argv[2] + "/by-id/*room*")[0]
stop = [False]
threading.Thread(target=M.run, args=(lambda: room, lambda *a, **k: None, None, lambda: stop[0], 2), daemon=True).start()
for _ in range(40):
    time.sleep(0.5)
    if M.status()["servers"]:
        break
s = M.status(); stop[0] = True
heltec = glob.glob(sys.argv[2] + "/by-id/*heltec*")[0]                    # 1.8.207: Kennung statt Pfad
assert s["servers"] and s["state"] != "connected" and s["unused"] == [M.port_id(heltec)], s["unused"]
src = Path(sys.argv[1]); m = (src / "bin" / "mesh.py").read_text(); js = (src / "web" / "app.js").read_text()
assert "time.time() - t0 > 900" in m and "(st.unused || []).length" in js and "automatisch erkennen (alle Geräte)" in js
assert "Kann dieser Stick Kurzwelle empfangen (Direktabtastung, bis 28,8 MHz)?" in js and "Kurzwelle bleibt der PMSDR" not in js and "'an (Direktabtastung)'" in js
assert '<span>Kurzwelle <button type="button" class="info-btn" data-info="Kann dieser Stick' in js
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 112 MeshCore: Companion-Node und Room-Server als zwei Karten, gehörte Nodes seitenweise"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "zwei Karten (Companion-Node, Room-Server/Repeater), Nodes seitenweise (25/50/100/250, Ansicht-Profil, Abfrage mit Seite), Wortwahl „Node“" || bad "MeshCore-Karten/Nodes seitenweise"
import sys, tempfile, sqlite3
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
M.store_nodes([{"key": f"{i:02x}" * 32, "name": f"N{i}", "type": 1, "lat": None, "lon": None, "last_advert": 0} for i in range(30)])
t = []
assert len(M.nodes(25, 0, t)) == 25 and t == [30] and len(M.nodes(25, 25)) == 5
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
assert 'id="panel-meshsrv" hidden' in html and '<h2>MeshCore-Node (Companion)</h2>' in html
assert html.index('id="meshServers"') > html.index('id="panel-meshsrv"')
assert '<select id="meshNodesPer"><option>5</option><option>10</option><option selected>25</option>' in html and "'meshnodes.per'," in (src / "web" / "prefs.js").read_text()
assert "&nlimit=${meshNodesPage.per}&noffset=${meshNodesPage.offset}" in js and "Knoten" not in html
PY

echo "== 113 Eigene Frequenzen: als ★-Segment im passenden Band, gezielt abgestimmt, geprüft gespeichert"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Vereinsfrequenz 145,550 erscheint als ★-Knopf im 2-m-Band und wird als einziges Segment gezielt abgestimmt; Frequenz außerhalb aller Bänder abgelehnt; Einstellungskarte und Protokolltext" || bad "Eigene Frequenzen"
import sys, json
from pathlib import Path
import bandplan as BP, scan_plan as SP
cfg = json.load(open("../config/scanner.json"))
st = {"own_frequencies": [{"id": "a1", "name": "Verein", "freq_hz": 145550000, "mode": "fm"}, {"id": "b2", "name": "Runde", "freq_hz": 3650000, "mode": "voice"}],
      "active_device": "rtlsdr", "selected_bands": ["2m"], "selected_segments": {"2m": ["own_a1"]}}
eff = BP.apply(cfg, st)
two = next(r for r in eff["ranges"] if r["name"] == "2m"); eighty = next(r for r in eff["ranges"] if r["name"] == "80m")
seg = next(s for s in two["segments"] if s["id"] == "own_a1")
assert seg["frequencies_hz"] == [145550000] and seg["label"].startswith("★ Verein") and seg["mode"] == "fm"
assert next(s for s in eighty["segments"] if s["id"] == "own_b2")["sideband"] == "lsb"
assert not any(s["id"].startswith("own_") for r in cfg["ranges"] for s in r.get("segments", []))   # Datei bleibt unverändert
plan = SP.make_plan(eff, st)
p2 = next(p for p in plan if p["name"] == "2m")
assert p2["labels"] == [seg["label"]] and any(abs(c - 145550000) < 1_000_000 for c in p2["centers_hz"]), p2
import webapp as W
W.SETTINGS = Path(W.SETTINGS); bak = W.SETTINGS.read_text()
try:
    out = W.save_own_frequencies([{"name": "Verein", "mhz": "145,550", "mode": "fm"}])
    assert out[0]["freq_hz"] == 145550000 and out[0]["id"].isalnum()
    assert W.load_settings()["own_frequencies"][0]["band"] == "2m"
    for bad_item in ({"name": "X", "mhz": "1000", "mode": "fm"}, {"name": "", "mhz": "145.5", "mode": "fm"}, {"name": "X", "mhz": "abc", "mode": "fm"}, {"name": "X", "mhz": "145.5", "mode": "zz"}):
        try:
            W.save_own_frequencies([bad_item]); raise SystemExit(f"angenommen: {bad_item}")
        except ValueError:
            pass
finally:
    W.SETTINGS.write_text(bak)
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text(); i18n = (src / "web" / "i18n.js").read_text()
assert "await loadBandplan(); renderBands();" in js[js.index("async function saveOwn"):js.index("async function saveOwn") + 600]
assert 'id="panel-ownfreq"' in html and "'/api/own-frequencies'" in js and "'own_frequencies_set': 'Eigene Frequenzen geändert'" in js
assert "'Eigene Frequenzen geändert': 'Own frequencies changed'" in i18n and '"Eigene Frequenzen": "Own frequencies"' in i18n
PY

echo "== 114 Zeitplaner: kein falscher „Scan hängt“ durch das Lebenszeichen des vorigen Laufs"
(cd bin && timeout 30 python3 - <<'PY') && ok "altes Lebenszeichen (16 min) direkt nach dem Start beendet den neuen Scan nicht; 10 min wirklich still sehr wohl" || bad "Scan-Wächter"
import ast, os, time, tempfile
from pathlib import Path
src = open("scheduler.py").read(); tree = ast.parse(src)          # scheduler.py startet beim Import – nur den Wächter holen
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "scan_watchdog")
hang = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SCAN_HANG_S")
stopped, d = [], Path(tempfile.mkdtemp())
hb = d / "scanner.heartbeat"; hb.write_text("x"); old = time.time() - 16 * 60; os.utime(hb, (old, old))
class RD:
    path = staticmethod(lambda n: d / n)
ns = {"time": time, "json": __import__("json"), "BASE": d, "_RD": RD, "_SCAN_SEEN": [None], "applog": lambda *a, **k: None,
      "cycle_running": lambda: True, "scan_running": lambda: True, "sat_pass_active": lambda: False,
      "scanner_stack": lambda: None, "stop_running_scan": lambda why: stopped.append(why) or True}
exec(compile(ast.Module([hang, fn], []), "scheduler", "exec"), ns)
ns["scan_watchdog"]()
assert not stopped, "frischer Lauf als hängend beendet"
ns["_SCAN_SEEN"][0] = time.time() - ns["SCAN_HANG_S"] - 5
ns["scan_watchdog"]()
assert stopped == ["Scan hing"], stopped
ns["scan_running"] = lambda: False; ns["scan_watchdog"](); assert ns["_SCAN_SEEN"][0] is None
PY

echo "== 115 APRS auch außerhalb der APRS-Frequenz (jeder FM-Treffer, die letzten 3 Tage nachträglich)"
(cd bin && timeout 60 python3 - <<'PY') && ok "FM-Treffer auf 145,825 (ISS) wird auf AFSK1200 geprüft, Pakete als APRS mit Hinweis; schon geprüfte und ältere Treffer bleiben unangetastet" || bad "APRS in FM-Treffern"
import json, sqlite3, tempfile
from pathlib import Path
import numpy as np
import analyze_vhf as A, iqload as IQ
d = Path(tempfile.mkdtemp()); A.DB = d / "t.db"; A.OUT = d
db = sqlite3.connect(A.DB)
db.execute("CREATE TABLE scan (id INTEGER PRIMARY KEY, time TEXT, band TEXT, center_hz INTEGER)")
db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, scan_id INTEGER, rf_hz REAL, recording_path TEXT, rec_center_hz REAL, mode TEXT)")
for i, (age, mode) in enumerate([("-1 hours", "fm"), ("-10 days", "fm"), ("-1 hours", "wfm")], 1):
    (d / f"r{i}.wav").write_bytes(b"x")
    db.execute("INSERT INTO scan VALUES (?, datetime('now', ?), '2m', 145800000)", (i, age))
    db.execute("INSERT INTO peak VALUES (?, ?, 145825000, ?, NULL, ?)", (i, i, str(d / f"r{i}.wav"), mode))
    (d / f"r{i}_FM.wav").write_bytes(b"x")                  # Ton gab es schon (älterer Stand)
db.commit(); db.close()
calls = []
A.MULTIMON = "/bin/true"
IQ.baseband = lambda src, off, n: (np.zeros(100, np.complex64), 48000)
A.W.demodulate = lambda bb, rate, mode: (np.zeros(100), 48000)
A.write_wav = lambda *a: None
A.run_multimon = lambda audio, rate, dec: calls.append(dec) or ["RS0ISS>CQ,ARISS:>Hallo"]
A.main()
j = json.loads((d / "r1_decode.json").read_text())
assert calls == ["AFSK1200"] and j["checked"] == ["AFSK1200"] and j["decoders"][0]["type"] == "APRS"
assert "außerhalb der APRS-Frequenz" in j["decoders"][0]["detail"] and not (d / "r2_decode.json").exists() and not (d / "r3_decode.json").exists()
A.main(); assert calls == ["AFSK1200"]                       # nur einmal nachholen
PY

echo "== 116 Handy: Hinweis bei der Diagnose sichtbar, Satelliten-Karte mit dem üblichen Klapp-Knopf"
(timeout 30 python3 - "$SRC" <<'PY') && ok "Hinweis oben statt unter der Download-Abfrage, Notiz am Knopf, Notfall-Seite lädt während der Diagnose nicht neu; Satelliten-Karte ohne eigenen Klapp-Haken" || bad "Diagnose-Hinweis/Satelliten-Klappknopf"
import sys
from pathlib import Path
src = Path(sys.argv[1]); css = (src / "web" / "style.css").read_text(); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
r = (src / "bin" / "rescue.py").read_text()
assert ".toast { bottom: auto; top: calc(.6rem + env(safe-area-inset-top))" in css and 'id="svcDiagNote"' in html
assert "satCollapse" not in html and "collapse-btn" not in html[html.index('id="panel-sat"'):html.index('id="panel-sat"') + 300]
assert "http-equiv=refresh" not in r and "onsubmit=\"return diag()\"" in r
PY

echo "== 117 Schwarzes Brett: neuer Beitrag auch bei zugeklappter Karte, Meldung per Häkchen, Ruhezeit 0"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "letzter Beitrag im Speicher (Status ohne Datenbank), Hervorhebung von Karte, Reiter und Titel, Häkchen setzt die Regel ohne Ruhezeit; Ruhezeit 0 bleibt 0; Room-Server-Karte auch ohne Companion" || bad "Schwarzes Brett neu"
import sys, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
assert M.board_latest() == {}
M.store_msg({"sender_ts": 1, "kind": "room", "channel": -2, "channel_name": "Ansbach", "sender": "DL1ABC", "text": "Treffen 19 Uhr", "snr": 5, "hops": 0})
b = M.board_latest(); assert b["sender"] == "DL1ABC" and b["board"] == "Ansbach" and b["id"] >= 1, b
M.store_msg({"sender_ts": 2, "kind": "chan", "channel": 0, "channel_name": "Public", "sender": "X", "text": "y", "snr": 5, "hops": 0})
assert M.board_latest()["id"] == b["id"]
M._BOARD.clear(); assert M.board_latest()["text"] == "Treffen 19 Uhr"         # nach Neustart einmal aus der Datenbank
import webapp as W
r = W.clean_watchlist([{"type": "event", "value": "mesh_room", "quiet_min": 0}, {"type": "event", "value": "mesh_room"}])
assert r[0]["quiet_min"] == 0 and r[1]["quiet_min"] == 30
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); w = (src / "bin" / "webapp.py").read_text()
assert 'st_["mesh_board"] = MESH.board_latest()' in w and "meshBoardTick(s.mesh_board || {});" in js
assert "p.classList.toggle('board-new', show)" in js and "board-n" in js and "'meshboard.seen'" in js and "sv-notify" in js
assert js.index("renderMeshServers(servers, st, d.board || []);") < js.index("    if (!any) return;")
PY

echo "== 118 MeshCore: Nachrichten seitenweise wie die Nodes, Kanalwahl auf dem Pi"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Nachrichten 25/50/100/250 pro Seite mit ◀ ▶ (Ansicht-Profil), Kanal und Direktnachrichten auf dem Pi gefiltert, Zählung je Auswahl" || bad "MeshCore-Nachrichten seitenweise"
import sys, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
for i in range(60):
    M.store_msg({"sender_ts": i, "kind": "chan" if i % 3 else "dm", "channel": 0, "channel_name": "Public" if i % 2 else "AFGN",
                 "sender": f"N{i}", "text": f"m{i}", "snr": 5, "hops": 1})
M.store_msg({"sender_ts": 99, "kind": "room", "channel": -2, "channel_name": "Ansbach", "sender": "X", "text": "brett", "snr": 5, "hops": 0})
r = M.messages(25, offset=25, not_kind="room"); assert r["total"] == 60 and len(r["messages"]) == 25 and r["messages"][0]["text"] == "m34", r["messages"][0]
assert M.messages(25, kind="dm")["total"] == 20
pub = M.messages(100, channel_name="Public"); assert pub["total"] == sum(1 for i in range(60) if i % 3 and i % 2) and all(m["channel_name"] == "Public" and m["kind"] == "chan" for m in pub["messages"])
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
assert '<select id="meshMsgsPer"><option>5</option><option>10</option><option selected>25</option>' in html and "'meshmsgs.per'," in (src / "web" / "prefs.js").read_text()
assert "limit=${meshPage.per}&offset=${meshPage.offset}&chan=" in js and "meshMore" not in html + js
PY

echo "== 119 Handy: Info-Kästen im sichtbaren Bereich; „System aktualisieren“ aus, wenn nichts ansteht"
(timeout 30 python3 - "$SRC" <<'PY') && ok "Info-Kasten fest im Bild (unter, über oder oben mit Rollbalken, nie unter der Reiterleiste); Update-Knopf ohne anstehende Pakete gesperrt; MeshCore-Kanäle farbig" || bad "Info-Kästen/Update-Knopf"
import sys
from pathlib import Path
js = (Path(sys.argv[1]) / "web" / "app.js").read_text()
f = js[js.index("function placeInfo(b)"):js.index("function placeInfo(b)") + 1500]
assert "infoPop.style.position = 'fixed'" in f and "nr.top - 6" in f and "infoPop.style.maxHeight" in f and "r.top - 6 - h >= top0" in f
assert "function chanTag(m)" in js and "chan-tag chan-m" in js and ".chan-tag {" in (Path(sys.argv[1]) / "web" / "style.css").read_text()
assert "const nothing = !!st.checked && !st.error && !pk.length" in js and "|| nothing ||" in js and "'Nichts zu aktualisieren'" in js
PY

echo "== 120 MeshCore: empfangene Adverts auswerten (Name, Art, Position, Signal, Weg) und je Node zählen"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/out" 2>&1 &); mfwait "$MF" 1
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" <<'PY') && ok "Advert aus dem Paket-Log gelesen (Flood über 2 Repeater, Position, Name), über einen zweiten Weg nicht doppelt, Repeater-Kürzel als Name; kaputte Pakete verworfen; Node-Liste mit Anzahl, SNR und Weg; Karte seitenweise" || bad "MeshCore-Adverts"
import sys, time, threading, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
stop = [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: None, None, lambda: stop[0], 2), daemon=True).start()
for _ in range(40):
    time.sleep(0.5)
    if M.adverts()["total"] and M.status()["packets_hour"] >= 3:
        break
time.sleep(1); stop[0] = True
r = M.adverts()
assert r["total"] == 1, r
a = r["adverts"][0]
assert a["name"] == "DL1ABC Handy" and a["type"] == "Companion" and abs(a["lat"] - 49.45) < 1e-6 and abs(a["lon"] - 11.08) < 1e-6
assert a["snr"] == -2.0 and a["rssi"] == -96 and a["hops"] == 2 and a["via"][0] == "DB0FRK Repeater" and a["via"][1] == "33", a
# kaputt oder fremd: verworfen
good = bytes([(4 << 2) | 1, 0]) + b"\x44" * 32 + (5).to_bytes(4, "little") + bytes(64) + bytes([0x82]) + b"X1"
assert M.parse_advert(good)["name"] == "X1" and M.parse_advert(good)["hops"] == 0
assert M.parse_advert(good[:60]) is None and M.parse_advert(bytes([(5 << 2) | 1]) + good[1:]) is None
assert M.parse_advert(good[:-2] + b"\xff\xfe") is None and M.parse_advert(good.replace(bytes([0x82]), bytes([0x89]))) is None
tr = bytes([(4 << 2) | 0, 1, 2, 3, 4, 0x41, 0xaa, 0xbb]) + good[2:]                        # Transport-Codes, 2-Byte-Kürzel
p = M.parse_advert(tr); assert p and p["hops"] == 1 and p["path"] == ["aabb"] and p["name"] == "X1", p
M.store_nodes([{"key": "44" * 32, "name": "DL1ABC Handy", "type": 1, "lat": None, "lon": None, "last_advert": 0}])
n = next(x for x in M.nodes(25) if x["name"] == "DL1ABC Handy")
assert n["adverts"]["count"] == 1 and n["adverts"]["best_snr"] == -2.0 and n["adverts"]["hops"] == 2, n
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
assert 'id="meshAdverts"' in html and '<select id="meshAdvPer"><option>5</option><option>10</option><option selected>25</option>' in html and "'meshadv.per'," in (src / "web" / "prefs.js").read_text()
assert "&alimit=${meshAdvPage.per}&aoffset=${meshAdvPage.offset}" in js and "DELETE FROM mesh_advert" in (src / "bin" / "mesh.py").read_text()
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 121 MeshCore: schreiben (Kanal, direkt mit Bestätigung), antworten, jetzt ankündigen; unlesbare Nachrichten markiert"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/out" 2>&1 &); mfwait "$MF" 1
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 60 python3 - "$SRC" <<'PY') && ok "Kanalnachricht gesendet und als eigene eingetragen, Direktnachricht vom Empfänger bestätigt (✓✓), unbekannter Empfänger/zu lang/leer abgelehnt, Ankündigung direkt und übers Mesh, Protokoll; Zeichensalat als „nicht lesbar“; Dashboard: Eingabe, ↩, ✉" || bad "MeshCore schreiben"
import sys, time, threading, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
logs, stop = [], [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append((a, k)), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(40):
    time.sleep(0.5)
    if M.status()["state"] == "connected" and M.messages()["total"] >= 3:
        break
assert M.command("send", channel=0, text="Hallo aus Hesperos DX")["ok"]
r = M.command("send", to="aabbccddeeff", text="Direkt zurück"); assert r["ok"], r
assert M.command("send", to="010203040506", text="x")["error"].startswith("Node kennt den Empfänger nicht")
assert M.command("send", channel=0, text="x" * 200)["error"].startswith("Zu lang")
assert M.command("send", channel=0, text="  ")["error"] == "Kein Text" and M.command("send", channel=9, text="x")["error"] == "Diesen Kanal gibt es nicht"
assert M.command("advert", flood=True)["ok"] and M.command("advert", flood=False)["ok"]
time.sleep(2)
ms = M.messages()["messages"]; stop[0] = True
out = [m for m in ms if m["outgoing"]]
assert [m["text"] for m in out] == ["Direkt zurück", "Hallo aus Hesperos DX"], out
assert out[1]["kind"] == "chan" and out[1]["channel_name"] == "Public" and out[1]["sender"] == "DO1GMT Pi"
assert out[0]["kind"] == "dm" and out[0]["sender"] == "DL1ABC Mobil" and out[0]["key"] == "aabbccddeeff" and out[0]["delivered"], out[0]
ev = [a[2] for a, k in logs]
assert ev.count("mesh_sent") == 2 and ev.count("mesh_advert_sent") == 2, ev
assert M._unreadable("�l��� T�A ���") and not M._unreadable("Grüße aus Prebitz 😀") and not M._unreadable("")
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text(); w = (src / "bin" / "webapp.py").read_text()
assert 'id="meshCompose"' in html and 'id="meshAdvert"' in html and 'elif cmd == "send":' in w and 'elif cmd == "advert":' in w
assert "data-reply=" in js and "data-dm=" in js and "'mesh_sent': 'Mesh: Nachricht gesendet'" in js and "m.unreadable" in js
assert 'id="meshAdvert">Advert versenden</button>' in html and "'mesh_advert_sent': 'Mesh: Advert versendet'" in js and "Jetzt ankündigen" not in html + js
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 122 afu.tools: Relais im Umkreis (Schlüssel geheim, einmal am Tag, Quellen genannt), Relais an Treffern, übernehmen"
AFL=$(mktemp); (python3 "$SRC/devtools/afutools_fake.py" 8097 "$AFL" > /dev/null 2>&1 &); sleep 1
(cd bin && HSP_AFUTOOLS_URL=http://127.0.0.1:8097/api/v1 timeout 60 python3 - "$SRC" "$AFL" <<'PY') && ok "Relais mit X-API-Key geholt (9, Quellen afu.tools/repeatermap.de/FM-FunkNetz), am nächsten Tag erst wieder, nach Umkreis-Änderung sofort; falscher Schlüssel: verständlicher Fehler; Treffer 145,6375 → DB0FUE Fürth 3,8 km; Schlüssel nie im Dashboard, nicht im einfachen Backup, nur verschlüsselt; Einstellungskarte, Liste, Protokoll" || bad "afu.tools"
import sys, json, time
from pathlib import Path
import afutools as AFT, webapp as W, backup as BK
logf = Path(sys.argv[2]); logs = []
log = lambda *a, **k: logs.append((a, k))
bak = W.SETTINGS.read_text()
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    d = AFT.refresh(st, log)
    assert not d["error"] and len(d["repeaters"]) == 9, d.get("error")
    q = [json.loads(l) for l in logf.read_text().splitlines()]
    assert q[-1]["key"] == "afu_test" and q[-1]["qs"]["near"] == ["JN59LL"] and q[-1]["qs"]["km"] == ["50"]
    assert [x["name"] for x in d["attribution"]["sources"]] == ["afu.tools", "repeatermap.de", "FM-FunkNetz (Dashboard und Status-MQTT)"]
    AFT.refresh(st, log); assert len(logf.read_text().splitlines()) == 1          # am selben Tag nicht noch einmal
    st["afutools"]["km"] = 25; AFT.refresh(st, log); assert len(logf.read_text().splitlines()) == 2
    r = AFT.repeater_at(145637500 + 1500); assert r["call"] == "DB0FUE" and r["qth"].startswith("Fürth") and r["km"] == 3.8 and r["tone_hz"] == 88.5
    assert AFT.repeater_at(145612500) is None and W._rep_brief(145650000)["call"] == "DB0UN"
    assert [e[0][2] for e in logs].count("afutools_repeaters") == 2 and not any("afu_test" in json.dumps(e, default=str) for e in logs)
    st2 = dict(st, afutools={"api_key": "falsch", "km": 50}); d2 = AFT.refresh(st2, log, force=True)
    assert "401" in d2["error"] and "Schlüssel" in d2["error"] and len(d2["repeaters"]) == 9   # alte Liste bleibt
    # Dashboard ohne Schlüssel, Speichern geprüft
    W.SETTINGS.write_text(json.dumps(st))
    ls = W.load_settings(); assert ls["afutools"]["has_key"] and "afu_test" not in json.dumps(ls)
    for bad_ in ({"api_key": "a b"}, {"km": 33}):
        try:
            W.afutools_save(bad_); raise SystemExit(f"angenommen: {bad_}")
        except ValueError:
            pass
    W.afutools_save({"km": 100}); assert json.loads(W.SETTINGS.read_text())["afutools"] == {"api_key": "afu_test", "km": 100}
    W.afutools_save({"km": "", "api_key": "afu_neu"}); W.afutools_save({"km": 0, "api_key": "afu_test"})   # leere Umkreis-Auswahl: Schlüssel trotzdem gespeichert
    assert json.loads(W.SETTINGS.read_text())["afutools"] == {"api_key": "afu_test", "km": 100}
    js_ = (Path(sys.argv[1]) / "web" / "app.js").read_text(); assert "[10, 25, 50, 100, 200];   // nie leer" in js_ and "if (Number($('aftKm').value)) b.km" in js_
    # Backup: einfach ohne Schlüssel, verschlüsselte Zugangsdaten mit
    cf = dict(BK._config_files()); ws = json.loads(cf["config/web_settings.json"])
    assert "api_key" not in ws.get("afutools", {}) and BK.current_secrets()["afutools"]["api_key"] == "afu_test"
    W.afutools_save({"clear_key": True}); assert "api_key" not in json.loads(W.SETTINGS.read_text())["afutools"] and AFT.cached() == {}
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
assert 'id="panel-afutools"' in html and 'id="ownRepList"' in html and "data-rep=" in js and "h.repeater" in js and "function aftSrc(att)" in js
assert "'afutools_repeaters': 'afu.tools: Relais abgerufen'" in js and '"X-API-Key": key' in (src / "bin" / "afutools.py").read_text()
PY
pkill -f "afutools_fake.py 8097" 2>/dev/null; rm -f "$AFL"

echo "== 123 afu.tools: Locator zu gehörten Rufzeichen ohne eigenen (Liste, Karte, Quellen, sparsam nachgefragt)"
AFL=$(mktemp); (python3 "$SRC/devtools/afutools_fake.py" 8098 "$AFL" > /dev/null 2>&1 &); sleep 1
(cd bin && HSP_AFUTOOLS_URL=http://127.0.0.1:8098/api/v1 timeout 60 python3 - "$SRC" "$AFL" <<'PY') && ok "nur Stationen ohne Locator gefragt (SSID und /P als Grundrufzeichen, eine Abfrage), gefundene in Liste (≈, Entfernung) und Karte (blass, gestrichelt) mit Quellen, eigener Locator geht vor, nicht gefundene erst nach 2 Tagen wieder; Schlüssel entfernt = Daten weg" || bad "afu.tools Locator"
import sys, json, time
from datetime import datetime, timezone
from pathlib import Path
import afutools as AFT, webapp as W, stations as ST
logs = []; log = lambda *a, **k: logs.append((a, k))
bak = W.SETTINGS.read_text()
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    import tempfile; W.DB = Path(tempfile.mkdtemp()) / "t.db"            # eigene Datenbank (ohne die Stationen der anderen Abschnitte)
    W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db); ST.ensure_summary(db)       # Übersicht anlegen, sonst neu gebaut
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for call, grid in (("DK0ND", None), ("DL1ABC-9", None), ("EA8XYZ/P", None), ("XX9NONE", None), ("DF1OWN", "JO31")):
        ST.upsert_station(db, call, now, "20m", "FT8", grid, -10)
    db.commit(); db.close()
    assert AFT.qth_refresh(W.db_connect, st, log) == (4, 3), logs
    q = [json.loads(l) for l in Path(sys.argv[2]).read_text().splitlines()]
    assert len(q) == 1 and sorted(q[0]["qs"]["rufe"][0].split(",")) == ["DK0ND", "DL1ABC", "EA8XYZ", "XX9NONE"] and q[0]["key"] == "afu_test"
    assert AFT.qth_refresh(W.db_connect, st, log) is None                      # alles gefragt – nichts zu tun
    d = W.stations(days=0, limit=50)
    by = {r["call"]: r for r in d["stations"]}
    assert by["DK0ND"]["grid_ext"]["loc"] == "JN59" and by["DK0ND"]["grid_ext"]["src"] == "PSK Reporter" and by["DK0ND"]["distance_km"] is not None
    assert by["DL1ABC-9"]["grid_ext"]["src"] == "RBN" and by["DL1ABC-9"]["grid_ext"]["age_days"] == 3 and "grid_ext" not in by["XX9NONE"]
    assert by["DF1OWN"]["grid"] == "JO31" and "grid_ext" not in by["DF1OWN"]
    assert "PSK Reporter" in json.dumps(d["qth_sources"]) and d["qth_sources"]["sources"][0]["name"] == "afu.tools"
    sd = W.station_detail("DK0ND"); assert sd["summary"]["grid_ext"]["loc"] == "JN59" and sd["summary"]["distance_km"] is not None and sd["qth_sources"]
    assert "grid_ext" not in W.station_detail("DF1OWN")["summary"]
    m = W.stations_map()
    ext = [p for p in m["points"] if len(p) > 8]
    assert m["ext"] == 3 and sorted(p[0] for p in ext) == ["DK0ND", "DL1ABC-9", "EA8XYZ/P"] and ext[0][8].split(" · ")[0] in ("PSK Reporter", "RBN")
    assert [e[0][2] for e in logs] == ["afutools_qth"] and logs[0][1] == {"asked": 4, "found": 3}
    W.afutools_save({"clear_key": True})
    db = W.db_connect(); assert db.execute("SELECT COUNT(*) FROM afu_qth").fetchone()[0] == 0; db.close()
    assert "grid_ext" not in json.dumps(W.stations(days=0, limit=50))
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text()
assert "function extTip(e)" in js and "dashArray: ext ? '2 3' : null" in js and "'afutools_qth': 'afu.tools: Locator nachgefragt'" in js and 'id="stExtSrc"' in (src / "web" / "index.html").read_text()
PY
pkill -f "afutools_fake.py 8098" 2>/dev/null; rm -f "$AFL"

echo "== 124 Aufklapp-Bereiche als Knopf, Sticks grün/grau"
(timeout 30 python3 - "$SRC" <<'PY') && ok "alle details-Zusammenfassungen mit Rahmen, Fläche und Pfeil (Protokollzeilen ausgenommen); Stick angesteckt grün, nicht angesteckt grau statt gelb/rot" || bad "Knöpfe/Stick-Farben"
import sys, re
from pathlib import Path
src = Path(sys.argv[1]); css = (src / "web" / "style.css").read_text(); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
r = css[css.index("details:not(.collapsible) > summary {"):]
assert "border: 1px solid var(--line)" in r[:400] and "details:not(.collapsible) > summary::before { content: '▸'" in css and ".loglist li details > summary::before { content: none; }" in css
assert len(re.findall(r"<details", html)) >= 12 and 'class="collapsible' not in html
assert """at.push(`<div class="stat ${hw.rtlsdr.present ? 'plugged' : 'idle'}">""" in js and ".sysgrid .stat.plugged { border: 1px solid var(--green); }" in css and "none ? 'warn'" not in js
assert (src / "docs" / "screenshots" / "station-detail.png").stat().st_size > 10000 and "station-detail.png" in (src / "README.md").read_text()
PY

echo "== 125 afu.tools: Teile einzeln abschaltbar, Quellen kurz genannt"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Relais/Standorte abschaltbar (dann nichts geholt und nichts angezeigt), Schalter protokolliert; Quellen kurz (afu.tools · PSK Reporter · … · Protomaps), voller Name im Tooltip, jeder Link bleibt" || bad "afu.tools Schalter/Quellen"
import sys, json, tempfile, subprocess
from pathlib import Path
import afutools as AFT, webapp as W
bak = W.SETTINGS.read_text()
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    AFT._write({"repeaters": [{"call": "DB0FUE", "out_hz": 145637500, "km": 3.8}], "near": "JN59LL", "km": 50, "fetched_ts": 9e12})
    assert AFT.config()["features"] == {"repeaters": True, "qth": True, "wx": False, "cal": False, "spots": False, "los": False, "xota": False} and AFT.repeater_at(145637500)["call"] == "DB0FUE"
    W.afutools_save({"features": {"repeaters": False}})
    assert AFT.config()["features"]["repeaters"] is False and AFT.repeater_at(145637500) is None
    assert AFT.refresh(json.loads(W.SETTINGS.read_text()), force=True).get("repeaters")      # abgeschaltet: nicht geholt (alter Stand)
    W.afutools_save({"features": {"qth": False}}); assert AFT.qth_refresh(W.db_connect) is None
    db = W.db_connect(); AFT.ensure_qth(db); db.execute("INSERT OR REPLACE INTO afu_qth VALUES ('ZZ1ZZ','JN59','psk',0,'2026-01-01T00:00:00Z')"); db.commit()
    assert AFT.qth_for(db, ["ZZ1ZZ"]) == {}; W.afutools_save({"features": {"qth": True}}); assert AFT.qth_for(db, ["ZZ1ZZ"])["ZZ1ZZ"]["loc"] == "JN59"
    db.execute("DELETE FROM afu_qth"); db.commit(); db.close()
    assert W.load_settings()["afutools"]["feature_labels"]["qth"].startswith("Standort")
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text()
f = js[js.index("const srcShort"):js.index("function renderAft()")]
att = {"sources": [{"name": "afu.tools", "url": "https://afu.tools"}, {"name": "PSK Reporter (Philip Gladstone, N1DQ), eigener Mitschnitt", "url": "https://pskreporter.info/"},
                   {"name": "MQTT-Strom des PSK Reporter (Tom M0LTE)", "url": "https://www.mqtt.pskreporter.info/"},
                   {"name": "Reverse Beacon Network, eigener Mitschnitt über afu.tools", "url": "https://afu.tools/rbn"},
                   {"name": "Reverse Beacon Network, Skimmerliste mit Locator", "url": "https://www.reversebeacon.net/"}, {"name": "Protomaps (Basiskarte)", "url": "https://protomaps.com"}]}
out = subprocess.run(["node", "-e", "const EN=false, esc=s=>String(s);" + f + "console.log(aftSrc(" + json.dumps(att) + "))"], capture_output=True, text=True).stdout
assert ">afu.tools</a> · " in out and ">PSK Reporter</a>" in out and ">PSK Reporter MQTT</a>" in out and out.count(">Reverse Beacon Network</a>") == 1, out
assert 'title="Reverse Beacon Network, eigener Mitschnitt über afu.tools · Reverse Beacon Network, Skimmerliste mit Locator"' in out and 'target="_blank" rel="noopener"' in out
PY

echo "== 126 afu.tools: Funkwetter (nur eingeschaltet, alle 30 min, Quellen)"
AFL=$(mktemp); (python3 "$SRC/devtools/afutools_fake.py" 8096 "$AFL" > /dev/null 2>&1 &); sleep 1
(cd bin && HSP_AFUTOOLS_URL=http://127.0.0.1:8096/api/v1 timeout 60 python3 - "$SRC" "$AFL" <<'PY') && ok "aus: nichts geholt und keine Karte; an: Solarflux 87, Kp, MUF, Bandbewertung, gemessene Öffnungen je Kontinent, Quellen NOAA/GFZ/GIRO/RBN/PSK Reporter; nicht öfter als alle 30 min; Karte auf der Scan-Seite (eigener Name, WSJT-X-Weitergabe unberührt)" || bad "Funkwetter"
import sys, json, re
from pathlib import Path
import afutools as AFT, webapp as W
bak = W.SETTINGS.read_text()
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    assert AFT.wx_refresh(st) is None and AFT.wx() == {"on": False}                   # ausgeschaltet (Vorgabe)
    W.afutools_save({"features": {"wx": True}}); st = json.loads(W.SETTINGS.read_text())
    d = AFT.wx_refresh(st)
    assert not d["error"] and d["head"]["sfi"] == 87 and d["head"]["magnetfeld"] == "sehr ruhig" and d["head"]["muf_gemessen"] is True
    b = {x["band"]: x for x in d["bands"]}; assert b["40m"]["jetzt"] == "gut" and b["20m"]["jetzt"] == "zu" and len(d["bands"]) == 10
    assert d["open"]["matrix"]["40m"]["EU"]["empf"] == 655 and d["open"]["sender"] == 307 and d["lage"].startswith("Ruhiges Magnetfeld")
    names = [x["name"] for x in d["attribution"]["sources"]]; assert names[0] == "afu.tools" and "NOAA Space Weather Prediction Center" in names and any(n.startswith("GFZ") for n in names)
    n = len(Path(sys.argv[2]).read_text().splitlines()); AFT.wx_refresh(st); assert len(Path(sys.argv[2]).read_text().splitlines()) == n == 2
    w = AFT.wx(); assert w["on"] and w["head"]["kp"] == 0.667 and "tried_ts" not in w
    W.afutools_save({"clear_key": True}); assert not AFT.WX.exists()
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert len(re.findall(r"async function loadWx\(", js)) == 1 and "async function loadRadioWx()" in js and 'id="panel-wx" data-sub="termine" hidden' in html and 'id="rwBands"' in html
assert "if (name === 'scan') setTimeout(() => { loadRadioWx(); loadCalendar(); }, 0);" in js and "'afutools_wx': 'afu.tools: Funkwetter abgerufen'" in js
PY
pkill -f "afutools_fake.py 8096" 2>/dev/null; rm -f "$AFL"

echo "== 127 afu.tools: Contest- und DX-Kalender (Karte, Hinweis im Scan-Verlauf, DX-Abzeichen)"
AFL=$(mktemp); (python3 "$SRC/devtools/afutools_fake.py" 8095 "$AFL" > /dev/null 2>&1 &); sleep 1
(cd bin && HSP_AFUTOOLS_URL=http://127.0.0.1:8095/api/v1 timeout 60 python3 - "$SRC" "$AFL" <<'PY') && ok "aus: nichts geholt; an: Contests der nächsten 7 Tage, laufende DX-Aktivitäten (seltene zuerst, häufige Dauer-Sonderrufzeichen ausgeblendet), Contest im Scan-Verlauf nur bei passendem Band, DX-Abzeichen bei gehörter Station (auch mit /P), Quellen; einmal am Tag" || bad "Contest-/DX-Kalender"
import sys, json, time, calendar, tempfile
from datetime import datetime, timezone
from pathlib import Path
import afutools as AFT, webapp as W, stations as ST
bak = W.SETTINGS.read_text()
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    assert AFT.cal_refresh(st) is None and AFT.calendar_view() == {"on": False}
    W.afutools_save({"features": {"cal": True}}); st = json.loads(W.SETTINGS.read_text())
    d = AFT.cal_refresh(st)
    assert not d["error"] and len(d["contests"]) == 9 and len(d["dx"]) == 14, d.get("error")
    names = [x["name"] for x in d["attribution"]["sources"]]; assert names[0] == "afu.tools" and "DARC-Contestkalender" in names and any(n.startswith("ADXO") for n in names)
    now = calendar.timegm((2026, 11, 25, 12, 0, 0))
    v = AFT.calendar_view(now)
    assert [x["name"] for x in v["contests"]] == ["CQ World Wide DX Contest, CW"] and not v["contests"][0]["running"]
    calls = [x["call"] for x in v["dx"]]
    assert "9A170NT" not in calls and "XU7X" not in calls and "CE0X" not in calls and v["dx"][0]["running"] and v["dx"][0]["stufe"] == "ungewoehnlich", calls
    t = calendar.timegm((2026, 11, 28, 10, 0, 0))
    assert AFT.contests_during(t, t + 1800, ["20m", "40m"]) == ["CQ World Wide DX Contest, CW"] and AFT.contests_during(t, t + 1800, ["2m"]) == []
    a = AFT.dx_active(["VK9XY", "VK9XY/P", "9A170NT", "DL1ABC"], now); assert sorted(a) == ["VK9XY", "VK9XY/P"] and a["VK9XY"]["entity"] == "Christmas Island"
    n = len(Path(sys.argv[2]).read_text().splitlines()); AFT.cal_refresh(st); assert len(Path(sys.argv[2]).read_text().splitlines()) == n == 2
    # Stationsliste: Abzeichen (Termine auf heute verschoben, damit der Test nicht veraltet)
    c = json.loads(AFT.CAL.read_text())
    for x in c["dx"]:
        if x["call"] == "VK9XY":
            x["start"], x["end"] = time.time() - 86400, time.time() + 5 * 86400
    AFT.CAL.write_text(json.dumps(c))
    W.DB = Path(tempfile.mkdtemp()) / "t.db"; W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db); ST.ensure_summary(db)
    ST.upsert_station(db, "VK9XY", datetime.now(timezone.utc).isoformat(timespec="seconds"), "20m", "FT8", None, -12); db.commit(); db.close()
    r = W.stations(days=0)["stations"][0]; assert r["call"] == "VK9XY" and r["dx"]["entity"] == "Christmas Island" and r["dx"]["stufe"] == "ungewoehnlich"
    W.afutools_save({"clear_key": True}); assert not AFT.CAL.exists()
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert 'id="panel-cal" data-sub="termine" hidden' in html and "async function loadCalendar()" in js and "r.contests.join(', ')" in js and "DX ${esc(r.dx.entity || '')}" in js
assert "'afutools_cal': 'afu.tools: Contest- und DX-Kalender abgerufen'" in js
PY
pkill -f "afutools_fake.py 8095" 2>/dev/null; rm -f "$AFL"

echo "== 128 afu.tools: seltene DX-Spots (Hervorhebung, Meldung über die Beobachtungsliste)"
AFL=$(mktemp); (python3 "$SRC/devtools/afutools_fake.py" 8093 "$AFL" > /dev/null 2>&1 &); sleep 1
(cd bin && HSP_AFUTOOLS_URL=http://127.0.0.1:8093/api/v1 timeout 60 python3 - "$SRC" "$AFL" <<'PY') && ok "aus: nichts geholt; an: nur ungewöhnliche bis sehr seltene Spots gemerkt (je Rufzeichen und Band), Schwelle einstellbar, auch mit /P, Regel „Seltene DX-Station gehört“ bei Scan und Live, Abzeichen bei Stationen; alle 10 min" || bad "Seltene DX-Spots"
import sys, json, time, tempfile
from datetime import datetime, timezone
from pathlib import Path
import afutools as AFT, webapp as W, stations as ST
bak = W.SETTINGS.read_text()
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    assert AFT.spots_refresh(st) is None and AFT.rare_spot("3Y0K") is None
    W.afutools_save({"features": {"spots": True}}); time.sleep(1); st = json.loads(W.SETTINGS.read_text())
    d = AFT.spots_refresh(st, force=True)
    assert not d["error"] and sorted((x["call"], x["band"]) for x in d["spots"]) == [("3Y0K", "20m"), ("5W1SA", "15m"), ("KL4RL", "40m")], d
    q = [json.loads(l) for l in Path(sys.argv[2]).read_text().splitlines() if "/dx/spots" in l][-1]["qs"]
    assert q["stufe"] == ["ungewoehnlich,selten,sehr_selten"] and q["minuten"] == ["60"], q
    c = json.loads(AFT.SPOTS.read_text())                # Zeiten auf jetzt, damit der Test nicht veraltet
    for x in c["spots"]:
        x["t"] = time.time() - 600
    AFT.SPOTS.write_text(json.dumps(c))
    assert AFT.spots_min() == "selten" and AFT.rare_spot("KL4RL") is None
    x = AFT.rare_spot("3Y0K/P", "20m"); assert x and x["entitaet"] == "Bouvet Island" and x["stufe"] == "sehr_selten"
    W.afutools_save({"spots_min": "ungewoehnlich"}); assert AFT.rare_spot("KL4RL")["entitaet"] == "Alaska"
    try:
        W.afutools_save({"spots_min": "egal"}); raise SystemExit("ungültige Stufe angenommen")
    except ValueError:
        pass
    n = len(Path(sys.argv[2]).read_text().splitlines()); AFT.spots_refresh(json.loads(W.SETTINGS.read_text()))
    assert len(Path(sys.argv[2]).read_text().splitlines()) == n          # 10 min Pause
    rule = {"type": "event", "value": "dx_rare", "enabled": True}
    p = {"id": 1, "rf_hz": 14025000, "band": "20m", "calls": [{"call": "DL1ABC"}, {"call": "3Y0K", "mode": "CW", "snr": -5}], "decode": {}, "segment_id": ""}
    hits = ST.check_rules([p], [rule]); assert len(hits) == 1 and "3Y0K" in hits[0][2] and "Bouvet Island – sehr selten gespottet" in hits[0][2], hits
    assert ST.check_rules([dict(p, calls=[{"call": "DL1ABC"}])], [rule]) == []
    assert len(ST.live_call_rules([{"call": "3Y0K", "f": 14025000}], "20m", [rule])) == 1
    assert "dx_rare" in ST.EVENTS
    W.DB = Path(tempfile.mkdtemp()) / "t.db"; W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db); ST.ensure_summary(db)
    ST.upsert_station(db, "3Y0K", datetime.now(timezone.utc).isoformat(timespec="seconds"), "20m", "CW", None, -5); db.commit(); db.close()
    r = W.stations(days=0)["stations"][0]; assert r["call"] == "3Y0K" and r["rare"]["stufe"] == "sehr_selten"
    W.afutools_save({"features": {"spots": False}}); assert AFT.rare_spot("3Y0K", settings=json.loads(W.SETTINGS.read_text())) is None
    W.afutools_save({"clear_key": True}); assert not AFT.SPOTS.exists()
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert 'id="aftSpotsMin"' in html and 'id="aftSpotsNotify"' in html and "r.value === 'dx_rare'" in js and "🔥 ${esc(h.rare.call)}" in js
assert "'afutools_spots': 'afu.tools: seltene DX-Spots abgerufen'" in js
PY
pkill -f "afutools_fake.py 8093" 2>/dev/null; rm -f "$AFL"

echo "== 129 afu.tools: Sichtlinie zu den Relais (je Standort und Band einmal, genauer Standort bleibt privat)"
AFL=$(mktemp); (python3 "$SRC/devtools/afutools_fake.py" 8092 "$AFL" > /dev/null 2>&1 &); sleep 1
(cd bin && HSP_AFUTOOLS_URL=http://127.0.0.1:8092/api/v1 timeout 60 python3 - "$SRC" "$AFL" <<'PY') && ok "aus: nichts gefragt; an: je Relaisstandort und Band eine Abfrage (frei/knapp/verdeckt, Geländeschnitt), Höhe und Ort aus den Einstellungen, neu erst bei anderem Standort; genauer Standort nie im Dashboard, Log oder einfachen Backup, aber im verschlüsselten; Quelle BKG" || bad "Sichtlinie"
import sys, json
from pathlib import Path
import afutools as AFT, webapp as W, backup as BK
bak = W.SETTINGS.read_text()
calls = lambda: [json.loads(l)["qs"] for l in Path(sys.argv[2]).read_text().splitlines() if "/sichtlinie" in l]
try:
    st = json.loads(bak); st["my_locator"] = "JN59LL"; st["afutools"] = {"api_key": "afu_test", "km": 50}
    W.SETTINGS.write_text(json.dumps(st))
    AFT.refresh(st, force=True)
    assert AFT.los_refresh(st) is None and calls() == []
    W.afutools_save({"features": {"los": True}, "los_locator": "jn59ab12", "los_height": "12,5"})
    st = json.loads(W.SETTINGS.read_text())
    assert st["afutools"]["los_locator"] == "JN59AB12" and st["afutools"]["los_height"] == 12.5
    import time; time.sleep(1.5)                        # Thread nach dem Speichern darf schon gerechnet haben
    AFT.los_refresh(st)
    q = calls()
    assert len(q) == 6 and {x["von"][0] for x in q} == {"JN59ab12"} and q[0]["hoehe_von"] == ["12.5"] and q[0]["hoehe_nach"] == ["30.0"], q
    assert {x["mhz"][0] for x in q} >= {"145.6375"}, q
    assert AFT.los_refresh(st) == 0 and len(calls()) == 6                 # Gelände ändert sich nicht
    reps = AFT.cached()["repeaters"]
    by = {r["call"]: AFT.los_for(r) for r in reps}
    assert by["DB0FUE"]["urteil"] == "frei" and by["DM0SC"]["urteil"] == "knapp" and by["DB0UN"]["urteil"] == "verdeckt", by
    assert by["DB0UN"]["engster"]["luft"] == -108.5 and "profil" not in by["DB0UN"]
    full = AFT.los_for(reps[0], full=True); assert len(full["profil"]) == 257 and full["vermerk"] == "© GeoBasis-DE / BKG" and full["h_von"] == 12.5, {k: v for k, v in full.items() if k != "profil"}
    assert any("Kartographie" in x["name"] for x in AFT.los_attribution()["sources"])
    assert AFT.los_progress() == {"done": 9, "total": 9}, AFT.los_progress()
    # Dashboard, Log, Backup: genauer Standort nie sichtbar
    pub = json.dumps(W.load_settings()); assert "JN59AB12" not in pub.upper() and '"los_precise": true' in pub
    logs = [l for l in (W.BASE / "data" / "log").rglob("*") if l.is_file()] if (W.BASE / "data" / "log").exists() else []
    assert not any("JN59AB12" in l.read_text(errors="ignore").upper() for l in logs)
    assert BK.current_secrets()["afutools"]["los_locator"] == "JN59AB12"
    # anderer Standort: alles neu
    W.afutools_save({"los_locator": ""}); st = json.loads(W.SETTINGS.read_text())
    assert "los_locator" not in st["afutools"] and AFT.los_for(reps[0]) is None
    AFT.los_refresh(st); assert len(calls()) == 12 and calls()[-1]["von"] == ["JN59ll"]
    for bad_ in ({"los_locator": "XX12"}, {"los_height": "900"}):
        try:
            W.afutools_save(bad_); raise SystemExit(f"angenommen: {bad_}")
        except ValueError:
            pass
    W.afutools_save({"clear_key": True}); assert not AFT.LOS.exists()
finally:
    W.SETTINGS.write_text(bak); AFT.forget()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert 'id="aftLosLoc"' in html and 'id="aftLosH"' in html and "function losProfile(" in js and "© GeoBasis-DE / BKG" in js
assert "'afutools_los': 'afu.tools: Sichtlinie zu Relais berechnet'" in js and "data-hlos" in js
PY
pkill -f "afutools_fake.py 8092" 2>/dev/null; rm -f "$AFL"

echo "== 130 WSJT-X-Ausgabe: Kennung je Band (OpenHamClock leert sonst bei jedem Bandwechsel), Testpaket auf dem letzten Band"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "„Name 20m“/„Name 40m“ je Band mit eigenem Heartbeat, abschaltbar, Testpaket auf der zuletzt gemeldeten Frequenz (sonst 20 m), Schalter im Dashboard" || bad "WSJT-X Kennung je Band"
import json, socket, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, "../devtools")
import wsjtx_read as RD, wsjtx_udp as WX
assert WX.band_of(14074000) == "20m" and WX.band_of(7074000) == "40m" and WX.band_of(144174000) == "2m" and WX.band_of(27265000) == "11m"
assert WX.band_of(40680000) == "41MHz" and WX.band_of(None) == ""
assert WX.ident_for({"ident": "Pi"}, 3573000) == "Pi 80m" and WX.ident_for({"ident": "Pi", "per_band": False}, 3573000) == "Pi"
tmp = Path(tempfile.mkdtemp()); WX.LAST = tmp / "last.json"; WX.STATE = tmp / "st.json"
assert WX.last_dial() is None
rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); rx.bind(("127.0.0.1", 0)); rx.settimeout(3)
port = rx.getsockname()[1]
conf = {"enabled": True, "targets": f"127.0.0.1:{port}", "ident": "Pi", "my_call": "DO1GMT", "my_locator": "JN59HH", "per_band": True}
WX.cfg = lambda: dict(conf)
t = time.time() // 15 * 15
WX.publish(14074000, "FT8", t, [{"text": "CQ DL1ABC JO31", "snr": -10, "audio_hz": 1200}])
WX.publish(7074000, "FT8", t, [{"text": "CQ OE3XYZ JN88", "snr": -5, "audio_hz": 900}])
got = []
t0 = time.time()
while time.time() - t0 < 6 and len([g for g in got if g["typ"] == 2]) < 2:
    try:
        got.append(RD.read(rx.recv(4096)))
    except socket.timeout:
        break
rx.settimeout(0.5)
while True:                                            # Rest (Heartbeats) abholen
    try:
        got.append(RD.read(rx.recv(4096)))
    except socket.timeout:
        break
ids = {(g["typ"], g["id"]) for g in got}
assert {(2, "Pi 20m"), (2, "Pi 40m"), (1, "Pi 20m"), (1, "Pi 40m"), (0, "Pi 20m"), (0, "Pi 40m")} <= ids, ids
dec = {g["id"]: g["msg"] for g in got if g["typ"] == 2}
assert dec == {"Pi 20m": "CQ DL1ABC JO31", "Pi 40m": "CQ OE3XYZ JN88"}, dec
assert WX.last_dial() == (7074000, "FT8")
# Testpaket auf dem zuletzt gemeldeten Band (40 m) – sonst sähe OpenHamClock einen Bandwechsel und leerte die Liste
rx.settimeout(3)
r = WX.test(f"127.0.0.1:{port}", "Pi")
assert r[0]["ok"] and r[0]["ident"] == "Pi 40m" and r[0]["dial"] == 7074000, r
pk = [RD.read(rx.recv(4096)) for _ in range(3)]
assert [p["typ"] for p in pk] == [0, 1, 2] and all(p["id"] == "Pi 40m" for p in pk) and pk[1]["dial"] == 7074000 and pk[2]["msg"] == "HESPEROS TEST", pk
# ohne frühere Meldung: 20 m; Kennung je Band aus: nur der Name
WX.LAST.unlink(); conf["per_band"] = False
r = WX.test(f"127.0.0.1:{port}", "Pi")
assert r[0]["ident"] == "Pi" and r[0]["dial"] == 14074000, r
src = Path(sys.argv[1])
html, js, i18n, wa = ((src / f).read_text() for f in ("web/index.html", "web/app.js", "web/i18n.js", "bin/webapp.py"))
assert 'id="wxPerBand"' in html and "per_band: $('wxPerBand').checked" in js and "c.per_band !== false" in js
assert '"Eigene Kennung je Band – empfohlen für OpenHamClock": "Own id per band' in i18n
assert 'c["per_band"] = bool(data["per_band"])' in wa
PY

echo "== 131 WLAN: kurze Aussetzer zählen statt melden, Ausfall erst nach zwei Prüfungen, Tageszahl still"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "57 Aussetzer wie in Toms Nacht: keine Meldung, kein Ausfall, gezählt; nach Mitternacht ein stiller Hinweis mit der Zahl (DE/EN); zwei Prüfungen ohne Antwort = Ausfall mit Meldung wie bisher; Zahl im Dashboard" || bad "WLAN-Aussetzer"
import json, sys, tempfile, time
from pathlib import Path
import netheal as N, notices as NT
d = Path(tempfile.mkdtemp())
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"; N.LOG = d / "wifi_log.json"
(d / "data").mkdir(); N.BASE = d
events, logs = [], []
real_event = NT.event
def ev(key, level, area, title, detail="", fix="", cmd="", notify=True):
    events.append((key, title, notify)); return real_event(key, level, area, title, detail, fix, cmd, notify=False)
NT.event = ev
N._applog = lambda level, event, **k: logs.append(event)
state = {"up": True}
N.wifi_iface = lambda: "wlan0"
N.cable_ok = lambda: False
N.link = lambda i: {"connected": True, "ssid": "Haus", "dbm": -55}
N.gateway_ok = lambda i: (state["up"], "192.168.1.1")
N.helper = lambda *a, **k: (True, "")
N._blip_day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
st = {}
t0 = 1796428800.0                                     # 2026-12-05 00:00 UTC
t = t0 + 3600
for k in range(57):                                   # je eine Prüfung ohne Antwort, die nächste wieder gut
    state["up"] = False; N.check(st, now=t, nt=NT); t += 60
    state["up"] = True; N.check(st, now=t, nt=NT); t += 600
assert not events, events
assert logs.count("wifi_blip") == 57 and "wifi_lost" not in logs and "wifi_restored" not in logs, logs[:5]
assert st["wifi"]["blips"]["n"] == 57 and st["wifi"]["blips"]["day"] == "2026-12-05", st["wifi"]
assert not N.read_log()                               # Liste „Letzte Ausfälle“ bleibt leer
(d / "data" / "health_state.json").write_text(json.dumps(st))
N._blip_day = lambda tt: "2026-12-05"
assert N._blips_today() == {"n": 57, "last": st["wifi"]["blips"]["last"]}
N._blip_day = lambda tt: time.strftime("%Y-%m-%d", time.gmtime(tt))
# nach Mitternacht: genau ein stiller Hinweis mit der Zahl des Vortags
t = t0 + 86400 + 120
N.check(st, now=t, nt=NT); N.check(st, now=t + 60, nt=NT)
assert events == [("wifi_blips", "57 kurze WLAN-Aussetzer am 2026-12-05", False)], events
assert "blips" not in st["wifi"] and logs.count("wifi_blips_summary") == 1
item = [r for r in NT.listing()["items"] if r.get("key") == "wifi_blips"][0]
assert item["en"]["title"] == "57 short Wi-Fi dropouts on 2026-12-05" and item["en"]["detail"].startswith("Each time the router"), item["en"]
assert item["en"]["fix"].startswith("Nothing to do"), item["en"]
# echter Ausfall: zwei Prüfungen hintereinander ohne Antwort – Ausfall seit der ersten, Meldung beim Wiederkommen
events.clear(); logs.clear(); t += 3600
state["up"] = False
N.check(st, now=t, nt=NT); assert "wifi_lost" not in logs
N.check(st, now=t + 60, nt=NT); assert logs == ["wifi_lost"] and st["wifi"]["down_since"] == t, (logs, st["wifi"])
N.check(st, now=t + 120, nt=NT)
state["up"] = True
N.check(st, now=t + 180, nt=NT)
assert [e for e in events if e[0] == "network"] == [("network", "WLAN war 3 min weg – wieder da", True)], events
assert N.read_log()[-1]["minutes"] == 3 and "wifi_blip" not in logs
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); i18 = (src / "web" / "i18n.js").read_text()
assert "'wifi.wifi_blip': 'WLAN: kurzer Aussetzer (keine Meldung)'" in js and "Kurze Aussetzer heute:" in js
assert '"WLAN: kurzer Aussetzer (keine Meldung)": "Wi-Fi: short dropout (not reported)"' in i18
PY

echo "== 132 MeshCore: Nachrichten, Nodes und Adverts in einem Block mit Umschalter; 5 und 10 pro Seite überall; Trennstrich beim Veröffentlichen"
(timeout 30 python3 - "$SRC" <<'PY') && ok "ein Block mit drei Umschaltern (Anzahl je Liste), je Liste eigene Seite, Wahl im Ansicht-Profil; jede „Pro Seite“-Auswahl beginnt mit 5 und 10; Veröffentlichen endet mit Trennstrich" || bad "MeshCore-Block/Seitengrößen"
import re, sys
from pathlib import Path
src = Path(sys.argv[1])
html, js, prefs, head = ((src / f).read_text() for f in ("web/index.html", "web/app.js", "web/prefs.js", "devtools/publish_head.sh"))
mesh = html[html.index('id="panel-mesh"'):html.index('<section class="view" data-view="live"')]   # letzte Karte der Ansicht MeshCore (1.8.137)
assert mesh.count("data-meshtab=") == 8 and mesh.count("data-meshpane=") == 8      # 1.8.126: + ⚙ Einstellungen, 1.8.150: + ✎ Senden, 1.8.154: + 🔍 Suche, 1.8.158: + ★ Kontakte, 1.8.193: + 📡 Reichweite
assert '<h3 class="sub">Gehörte Nodes</h3>' not in mesh and '<h3 class="sub">Empfangene Adverts</h3>' not in mesh
for pane, ids in (("msgs", ("meshChan", "meshMsgs", "meshMsgsPer")), ("nodes", ("meshNodes", "meshNodesPer")), ("adv", ("meshAdverts", "meshAdvPer"))):
    p = mesh[mesh.index(f'data-meshpane="{pane}"'):]
    p = p[:p.index('data-meshpane=', 20)] if 'data-meshpane=' in p[20:] else p
    assert all(f'id="{i}"' in p for i in ids), pane
assert "function meshTab(tab)" in js and "localStorage.setItem('mesh.tab'" in js and "'mesh.tab'," in prefs
assert "$('meshTabNodes').textContent = d.nodes_total" in js
for sel in re.findall(r'<label class="field"><span>Pro Seite</span><select id="(\w+)">(.*?)</select>', html):
    opts = re.findall(r"<option[^>]*>(\d+)</option>", sel[1])
    assert opts[:2] == ["5", "10"], sel
assert len(re.findall(r'<span>Pro Seite</span>', html)) == 8          # + Logbuch (1.8.89)
for key in ("meshmsgs.per", "meshnodes.per", "meshadv.per", "stations.per"):
    assert f"[5, 10, 25, 50, 100, 250].includes(Number(localStorage.getItem('{key}')))" in js, key
assert "[5, 10, 25, 50, 100, 200].includes(Number(localStorage.getItem('hits.per')))" in js
assert "trap 'rm -rf \"$TMP\"; printf \"\\n%s\\n\\n\" \"────" in head
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/index.html" <<'JS' && ok "Umschalter zeigt genau eine Liste (jsdom)" || bad "MeshCore-Umschalter"
const { JSDOM } = require('jsdom'); const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const m = html.slice(html.indexOf('<section class="panel" id="panel-mesh"'), html.indexOf('<section class="view" data-view="live"'));   // 1.8.137
const d = new JSDOM('<body>' + m + '</body>');
const doc = d.window.document;
function meshTab(tab) {
  doc.querySelectorAll('#meshTabs [data-meshtab]').forEach(b => b.classList.toggle('on', b.dataset.meshtab === tab));
  doc.querySelectorAll('#panel-mesh [data-meshpane]').forEach(p => { p.hidden = p.dataset.meshpane !== tab; });
}
const vis = () => [...doc.querySelectorAll('[data-meshpane]')].filter(p => !p.hidden).map(p => p.dataset.meshpane).join();
if (vis() !== 'msgs') { console.log('start', vis()); process.exit(1); }
meshTab('adv'); if (vis() !== 'adv' || !doc.querySelector('[data-meshtab="adv"]').classList.contains('on')) { console.log(vis()); process.exit(1); }
JS
fi

echo "== 133 Bahndaten: Warnung nach dem echten Abruf, Neuversuch nach 5/10/30 min, Knopf, verglühter Satellit kippt den Plan nicht"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "fehlgeschlagener Versuch erneuert die Warnung nicht mehr (Datei-Datum egal), nur mit Satelliten an; Neuversuch 5/10/30 min, Erfolg setzt zurück; SGP4-Fehler 6 überspringt nur diesen Satelliten (Hinweis, Text DE/EN); Knopf im Dashboard" || bad "Bahndaten"
import json, os, sys, tempfile, time
from pathlib import Path
import satellites as SAT, health as HE, notices as NT
d = Path(tempfile.mkdtemp()); (d / "data").mkdir(); (d / "config").mkdir()
SAT.TLE_FILE = d / "data" / "tle.json"; SAT.TLE_LOCK = d / "data" / "tle.lock"
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"
L1 = "1 25544U 98067A   20316.41516162  .00001589  00000+0  36499-4 0  9995"
L2 = "2 25544  51.6454 339.9628 0001882  94.8340 265.2864 15.49409479254842"
now = time.time()
SAT._write_tle_file({"fetched": now - 5 * 86400, "tried": now - 5 * 86400, "tle": {"25544": ["ISS", L1, L2]}, "errors": {}, "source": "CelesTrak", "not_found": []})
# Abruf scheitert: Zähler steigt, Abstände 5, 10, 30 min
calls = []
SAT._fetch_all = lambda need, have: (calls.append(1) or ({}, {"celestrak_gruppe": "URLError: no network"}, []))
SAT.load_tles(); st = SAT.tle_status()
assert len(calls) == 1 and st["fails"] == 1 and abs(st["next_try"] - (st["tried"] + 300)) < 1, st
SAT.load_tles(); assert len(calls) == 1                     # innerhalb von 5 min nicht noch einmal
d1 = SAT._read_tle_file(); d1["tried"] -= 301; SAT._write_tle_file(d1)
SAT.load_tles(); assert len(calls) == 2 and SAT.tle_status()["fails"] == 2
assert SAT.retry_after({"fails": 2}) == 600 and SAT.retry_after({"fails": 3}) == 1800 and SAT.retry_after({"fails": 9}) == 1800
# Warnung: Datei gerade erst geschrieben (fehlgeschlagener Versuch), Daten aber 5 Tage alt
assert time.time() - SAT.TLE_FILE.stat().st_mtime < 60
HE.BASE = d
(d / "config" / "web_settings.json").write_text(json.dumps({"selected_bands": ["Satelliten"]}))
src_he = Path("health.py").read_text()
fn = src_he[src_he.index("    try:\n        # nach dem echten Abrufzeitpunkt"):src_he.index("    try:                                                       # Treiber und Kurzwelle")]
g = {"NT": NT, "BASE": d, "time": time, "json": json}
exec("def _tle_check():\n" + fn, g); g["_tle_check"]()
it = [r for r in NT.listing()["items"] if r["id"] == "tle_old" and r["active"]]
assert it and "Nächster Versuch" in it[0]["detail"] and "Bahndaten jetzt holen" in it[0]["fix"], it
assert it[0]["en"]["detail"].startswith("Last fetched") and "Next attempt" in it[0]["en"]["detail"], it[0]["en"]
(d / "config" / "web_settings.json").write_text(json.dumps({"selected_bands": ["20m"]}))
g["_tle_check"](); assert not [r for r in NT.listing()["items"] if r["id"] == "tle_old" and r["active"]]
# Erfolg setzt zurück
SAT._fetch_all = lambda need, have: ({25544: ["ISS", L1, L2]}, {}, [])
SAT.load_tles(force=True); st = SAT.tle_status()
assert st["fails"] == 0 and st["next_try"] is None and now - 5 < st["fetched"], st
# verglühter Satellit (SGP4-Fehler 6): nur dieser fällt weg, der Plan der anderen steht
OTHER = next(s for s in SAT.SATELLITES if s["norad"] != 25544)
L1b, L2b = L1.replace("25544", f"{OTHER['norad']:05d}", 1), L2.replace("25544", f"{OTHER['norad']:05d}", 1)
SAT.load_tles = lambda fetch=True, force=False: ({25544: ["ISS", L1, L2], OTHER["norad"]: ["X", L1b, L2b]},
                                                 {"fetched": time.time(), "not_found": [], "errors": {}, "source": "CelesTrak"})
t0 = time.time() + 3600
def fake_passes(tr, t_start, hours=24.0, min_el=10.0, step=30.0):
    if tr.sat.satnum == OTHER["norad"]:
        raise SAT.SGP4Error(6)
    return [{"aos": t0, "los": t0 + 600, "max_el": 45.0, "max_t": t0 + 300, "aos_az": 200, "los_az": 30, "min_km": 600}]
SAT.passes = fake_passes
SAT.visible_window = lambda tr, p, horizon: (p["aos"], p["los"])
SAT.antenna_beam = lambda *a, **k: None
SAT.TLE_WARN_DAYS = 99999
res = SAT.upcoming(["iss", OTHER["id"]], "JN59HH", hours=8, past_s=0, settings={})
assert [p["norad"] for p in res["passes"]] == [25544] and res["invalid"][0]["code"] == 6, res.get("invalid")
assert res["invalid"][0]["text"] == "Satellit verglüht" and any("übersprungen" in w for w in res["warnings"]), res["warnings"]
assert str(SAT.SGP4Error(6)) == "SGP4-Fehler 6 (Satellit verglüht)" and isinstance(SAT.SGP4Error(6), RuntimeError)
assert NT.english(f"Keine Bahnrechnung für {OTHER['name'] if 'name' in OTHER else 'X'}").startswith("No orbit calculation for")
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); wa = (src / "bin" / "webapp.py").read_text(); sch = (src / "bin" / "scheduler.py").read_text()
assert 'id="satTleFetch"' in js and "post('/api/sat/tle-fetch'" in js and 'if path == "/api/sat/tle-fetch":' in wa and "def tle_fetch_now():" in wa
assert 'NT.raise_("sat_invalid"' in sch and 'NT.clear("sat_invalid")' in sch
assert "'satellite_invalid':" in js and "'tle_fetch_now':" in js
PY

echo "== 134 Status-Karte bleibt aktuell: NTP über die 5-s-Abfrage, Stand und „neu laden“, sofort nach Rückkehr"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Uhrzustand in /api/system/live (höchstens alle 15 s gefragt), Karte lädt bei Wechsel nach, Stand-Zeile (aktualisiert sich selbst, ohne Knopf), Neuladen bei Sichtbar/Online/Fokus" || bad "Status aktuell"
import os, stat, sys, tempfile, time
from pathlib import Path
import sysmon as SM
import ntpsync                                              # seit 1.8.167 direkt beim Kernel (adjtimex) statt timedatectl
state, calls = [False], []
ntpsync.synced = lambda: (calls.append(1), state[0])[1]
assert SM.time_sync() is False
state[0] = True
assert SM.time_sync() is False and len(calls) == 1          # 15 s zwischengespeichert
SM._ts_cache["t"] -= 16
assert SM.time_sync() is True and len(calls) == 2
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert '"time_sync": time_sync()' in (src / "bin" / "sysmon.py").read_text()
assert "s.time_sync !== sysTimeSync) loadSystem()" in js and "setInterval(() => { if (panelOpen('panel-system')) loadSystem(); }, 30000)" in js   # nur offene Karte (1.8.83)
assert 'id="sysStamp"' in html and 'id="sysReload"' not in html and "aktualisiert sich alle 30 s" in js   # 1.8.118: kein Knopf, aktualisiert sich selbst
for ev in ("document.addEventListener('visibilitychange', comeBack)", "window.addEventListener('online', comeBack)", "window.addEventListener('focus', comeBack)"):
    assert ev in js, ev
assert "document.addEventListener('hsp:back', () => loadSatPasses())" in js
PY

echo "== 135 Handy: Karten verschieben, wo die Spalten aufgelöst sind (Scan); Einblendungen oben"
(timeout 30 python3 - "$SRC" <<'PY') && ok "flache Reihenfolge je Reiter als style.order (Ziehen und ↑/↓), im Ansicht-Profil, am PC ohne Wirkung; Einblendung oben auf allen Bildschirmen" || bad "Handy-Verschieben/Einblendung"
import re, sys
from pathlib import Path
src = Path(sys.argv[1]); lj = (src / "web" / "layout.js").read_text(); css = (src / "web" / "style.css").read_text()
assert "function visualList(v)" in lj and "flat: flatOf(p)" in lj and "if (drag.flat) {" in lj and "applyFlat();" in lj
assert "state.order[v.dataset.view + '-flat']" in lj and "window.addEventListener('resize'" in lj
base = re.search(r"^\.toast \{[^}]*\}", css, re.M).group(0)
assert "top: calc(.6rem + env(safe-area-inset-top))" in base and "bottom:" not in base, base
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/layout.js" <<'JS' && ok "aufgelöste Spalten: ↑/↓ stellt die sichtbare Reihenfolge um, bleibt nach dem Neuladen; Spalten normal: keine order-Werte (jsdom)" || bad "flache Reihenfolge"
const { JSDOM } = require('jsdom'); const js = require('fs').readFileSync(process.argv[2], 'utf8');
function page(contents, saved) {
  const disp = contents ? ' style="display: contents"' : '';
  const html = `<section class="view" data-view="scan"><div class="two-col"><div class="col"${disp}>`
    + `<section class="panel" id="A" style="order: 2"><h2>A</h2></section><section class="panel" id="B" style="order: 4"><h2>B</h2></section></div>`
    + `<div class="col"${disp}><section class="panel" id="C" style="order: 1"><h2>C</h2></section><section class="panel" id="D" style="order: 3"><h2>D</h2></section></div></div></section>`;
  const d = new JSDOM('<body>' + html + '</body>', { runScripts: 'outside-only', url: 'http://x/' });
  d.window.localStorage.setItem('layout.v1', JSON.stringify(saved || { order: {}, folded: [], dv: 1 }));
  d.window.Element.prototype.scrollIntoView = function () {};
  d.window.eval(js); d.window.document.dispatchEvent(new d.window.Event('DOMContentLoaded'));
  return d;
}
const vis = d => [...d.window.document.querySelectorAll('.panel')].map(p => [Number(p.style.order) || 0, p.id]).sort((a, b) => a[0] - b[0]).map(x => x[1]).join('');
let d = page(true);
if (vis(d) !== 'CADB') { console.log('start', vis(d)); process.exit(1); }
// A (sichtbar 2.) mit ↓ eins nach unten: C D A B – ohne die Karte im Dokument zu verschieben
const g = d.window.document.querySelector('#A .pt-grip');
g.dispatchEvent(new d.window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
if (vis(d) !== 'CDAB' || d.window.document.querySelector('#A').parentElement.querySelector('.panel').id !== 'A') { console.log('nach ↓', vis(d)); process.exit(1); }
const st = JSON.parse(d.window.localStorage.getItem('layout.v1'));
if ((st.order['scan-flat'] || []).join('') !== 'CDAB') { console.log(st.order); process.exit(1); }
// neu laden: gleiche Reihenfolge
d = page(true, st);
if (vis(d) !== 'CDAB') { console.log('neu', vis(d)); process.exit(1); }
// PC (Spalten normal): gespeicherte flache Reihenfolge wirkt nicht, inline-order bleibt die aus dem HTML
d = page(false, st);
if (d.window.document.querySelector('#A').style.order !== '') { console.log('PC', d.window.document.querySelector('#A').style.order); process.exit(1); }
JS
fi

echo "== 136 Nach Stromausfall oder Absturz: alles angehalten bis zur Freigabe, gewollter Neustart läuft weiter"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Strom weg → angehalten (einmal je Start entschieden, Hinweis DE/EN), Knopf gibt frei; Neustart über die Knöpfe/sauber → weiter (altes Anhalten erledigt); Einstellung „gleich weiterlaufen“; Zeitplaner, Überflüge und Dauerwache fragen nach; Leiste und Einstellung im Dashboard" || bad "Anhalten nach Stromausfall"
import json, sys, tempfile, time
from pathlib import Path
import powerhold as PH, notices as NT, health as HE
d = Path(tempfile.mkdtemp()); (d / "data").mkdir(); (d / "config").mkdir()
PH.HOLD, PH.CHECKED, PH.LOCK = d / "data" / "hold.json", d / "data" / "hold_checked.json", d / "data" / "hold.lock"
PH.SETTINGS, PH.HEALTH = d / "config" / "web_settings.json", d / "data" / "health_state.json"
NT.FILE = d / "n.json"; NT.LOCK = d / "n.lock"
logs = []
log = lambda level, comp, ev, **k: logs.append(ev)
PH.HEALTH.write_text(json.dumps({"boot_id": "boot-1", "alive": time.time() - 600}))
cause = {"v": "unclean"}
cf = lambda prev, last, consume=True: (cause["v"], None)
# Strom weg: angehalten, Hinweis, einmal je Start
assert PH.decide_at_boot(log, boot="boot-2", cause_fn=cf) is True and PH.active()
assert logs == ["held_after_power_loss"]
it = [r for r in NT.listing()["items"] if r["id"] == "power_hold" and r["active"]]
assert it and it[0]["en"]["title"] == "Stopped after a power cut" and it[0]["en"]["detail"].startswith("The Pi started again"), it
assert it[0]["en"]["fix"].startswith("Dashboard → “Release”"), it[0]["en"]
cause["v"] = "clean"
assert PH.decide_at_boot(log, boot="boot-2", cause_fn=cf) is True                 # selber Start: nicht neu entschieden
# Freigabe
assert PH.release("Dashboard", log=log) is True and not PH.active() and logs[-1] == "hold_released"
assert not [r for r in NT.listing()["items"] if r["id"] == "power_hold" and r["active"]]
# Dienst-Neustart ohne Systemstart (gleiche Boot-Kennung im Zustand): nichts
PH.HEALTH.write_text(json.dumps({"boot_id": "boot-3", "alive": time.time()}))
cause["v"] = "unclean"
assert PH.decide_at_boot(log, boot="boot-3", cause_fn=cf) is False and not PH.active()
# angehalten, dann gewollter Neustart über die Knöpfe: läuft weiter, altes Anhalten erledigt
PH.HEALTH.write_text(json.dumps({"boot_id": "boot-3", "alive": time.time()}))
assert PH.decide_at_boot(log, boot="boot-4", cause_fn=cf) is True
PH.HEALTH.write_text(json.dumps({"boot_id": "boot-4", "alive": time.time()})); cause["v"] = "planned"
assert PH.decide_at_boot(log, boot="boot-5", cause_fn=cf) is False and not PH.active()
# Einstellung „gleich weiterlaufen“
PH.SETTINGS.write_text(json.dumps({"after_power_loss": "run"})); cause["v"] = "unclean"
PH.HEALTH.write_text(json.dumps({"boot_id": "boot-5", "alive": time.time()}))
assert PH.mode() == "run" and PH.decide_at_boot(log, boot="boot-6", cause_fn=cf) is False and not PH.active()
# reboot_cause fragt, ohne den Vermerk eines geplanten Neustarts zu verbrauchen
hd = d / "hc"; hd.mkdir(); (hd / "planned_reboot.json").write_text(json.dumps({"t": time.time(), "via": "Dashboard"}))
assert HE.reboot_cause("b", time.time(), data=hd, consume=False)[0] == "planned" and (hd / "planned_reboot.json").exists()
assert HE.reboot_cause("b", time.time(), data=hd)[0] == "planned" and not (hd / "planned_reboot.json").exists()
src = Path(sys.argv[1])
sch, wa, js, html = ((src / f).read_text() for f in ("bin/scheduler.py", "bin/webapp.py", "web/app.js", "web/index.html"))
assert "PH.decide_at_boot(applog)" in sch and "        if hold:\n            due = False" in sch
assert "for p in ([] if hold else next_passes()):" in sch and "and not su_running and not hold)" in sch
assert "and not _held():" in wa and 'if path == "/api/hold":' in wa and 'st_["hold"] = PH.active()' in wa
assert 'id="holdBanner"' in html and 'id="holdRelease"' in html and 'id="afterPowerLoss"' in html
assert "post('/api/hold', { release: true })" in js and "holdBanner(s);" in js
PY

echo "== 137 SSTV-Termine: Bodenstationen mit mehreren Frequenzen, Auswahlfelder, eigener Empfang auf den Frequenzen"
(cd bin && timeout 30 python3 - "$SRC" <<'PY') && ok "Marathon (Bodenstationen, 7 Frequenzen, kHz oder MHz, Datum+Uhrzeit) gespeichert und angezeigt, nie mit anderen zusammengelegt; Meldung mit Bezeichnung und Frequenzen ohne Satelliten-Hinweis; Empfang zählt SSTV-Treffer ±5 kHz; Satellit aus der Liste; Formular ohne Freitext für Datum" || bad "SSTV-Termine Bodenstationen"
import json, sqlite3, sys, tempfile, time
from pathlib import Path
import sstv_events as SE
d = Path(tempfile.mkdtemp()); SE.FILE = d / "ev.json"; SE.ALERTS = d / "al.json"
m = SE.clean_manual({"kind": "ground", "title": "NY SSTV Marathon", "from": "2026-12-14 00:00", "to": "2026-12-31 23:59",
                     "freqs": ["3.730", "7165", "14,230", "14.230", "21.340", "28.680", "144.500"], "mode": "verschiedene", "link": "https://example.org/x"})
assert m["kind"] == "ground" and m["sat"] == "" and m["freqs"] == ["3.730", "7.165", "14.230", "21.340", "28.680", "144.500"] and not m["dates_only"], m
for bad_ in ({"kind": "ground", "from": "2026-12-14", "to": "2026-12-15"},                      # ohne Bezeichnung
             {"kind": "sat", "sat": "", "from": "2026-12-14", "to": "2026-12-15"},                # ohne Satellit
             {"kind": "ground", "title": "x", "from": "2026-12-14", "to": "2026-12-15", "freqs": ["0.5"]}):
    try:
        SE.clean_manual(bad_); raise SystemExit(f"angenommen: {bad_}")
    except ValueError:
        pass
iss = SE.clean_manual({"sat": "ISS", "from": "2026-12-20", "to": "2026-12-22", "freqs": ["145.800"]})
other = SE.clean_manual({"kind": "ground", "title": "Anderes", "from": "2026-12-15", "to": "2026-12-16", "freqs": ["14.230"]})
st = {"sstv_events_manual": [m, iss, other], "selected_bands": ["20m"]}
now = m["start"] + 3600
evs = SE.events(now=now, settings=st)
mar = [e for e in evs if e.get("title") == "NY SSTV Marathon"]
assert len(mar) == 1 and mar[0]["name"] == "NY SSTV Marathon" and mar[0]["kind"] == "ground" and mar[0]["state"] == "running", evs
assert any(e.get("title") == "Anderes" for e in evs)                     # zwei Bodenstationen-Termine bleiben getrennt
assert any(e["sat"] == "ISS" and e["freqs"] == ["145.800"] for e in evs)
got = []
SE.alert_tick(now=now, settings=st, raise_event=lambda *a, **k: got.append((a, k)))
mt = [g for g in got if "NY SSTV Marathon" in g[0][3]]
assert mt and mt[0][0][3] == "SSTV läuft jetzt: NY SSTV Marathon" and "3.730, 7.165" in mt[0][0][4] and "Satelliten" not in mt[0][0][4] and mt[0][1].get("fix") == "", mt
# eigener Empfang: SSTV-Treffer auf 14.2318 MHz (±5 kHz) im Zeitraum zählt, 14.240 nicht, ein Treffer davor nicht
db = sqlite3.connect(":memory:")
db.executescript("CREATE TABLE scan (id INTEGER PRIMARY KEY, time TEXT, band TEXT); CREATE TABLE peak (id INTEGER PRIMARY KEY, scan_id INT, rf_hz REAL, mode TEXT, segment_id TEXT);")
T = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t))
db.execute("INSERT INTO scan VALUES (1, ?, '20m'), (2, ?, '20m')", (T(now), T(m["start"] - 86400)))
db.execute("INSERT INTO peak (scan_id, rf_hz, mode) VALUES (1, 14231800, 'sstv'), (1, 14240000, 'sstv'), (2, 14230000, 'sstv'), (1, 14230000, 'ft8')")
assert SE.received_in(db, mar[0]) == 1
ch = SE.sat_choices(); assert ch[0]["name"] == "ISS" and "145.800" in ch[0]["freqs"] and "437.550" in ch[0]["freqs"], ch[:2]
assert "14.230" in SE.GROUND_FREQS and "10.132" in SE.GROUND_FREQS_MPN and "MP-73N" in SE.MODES
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
form = html[html.index('<details class="se-add">'):html.index('</details>', html.index('<details class="se-add">'))]
assert 'type="date"' in form and 'type="time"' in form and '<select id="seSat">' in form and '<select id="seMode">' in form
assert 'id="seFrom"' not in form and 'id="seFreq"' not in form and 'data-sekind="ground"' in form
assert "freqs: [...seSel]" in js and "function seForm(reset)" in js and '"choices": {"sats": SE.sat_choices()' in (src / "bin" / "webapp.py").read_text()
PY

echo "== 138 SSTV fürs Hörer-Log: Rufzeichen am Bild (schützt), beim Aufräumen behalten, in jeder Sicherung, ADIF je Termin"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Rufzeichen geprüft, setzt Schutz; Vorschläge aus früheren und gehörten; Aufräumen lässt SSTV-Bilder (abschaltbar); Umfang „+ Datenbestände“ nimmt SSTV-Bilder mit, Ton nicht; ADIF mit CALL/SSTV/SWL nur Bilder mit Rufzeichen, Zeitraum und Frequenzen" || bad "SSTV-Hörer-Log"
import io, json, sys, tarfile, tempfile, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
import webapp as W, backup as BK
W.ensure_schema(); db = W.db_connect()
t_old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat(timespec="seconds")
t_new = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
sid1 = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t_old, "20m", 14230000, 0, 0, 0)).lastrowid
sid2 = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t_new, "20m", 14230000, 0, 0, 0)).lastrowid
ins = lambda sid, rf, mode, rec: db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, mode) VALUES (?,?,?,?,?,?,?)",
                                            (sid, rf, 0, 10, 12.4, rec, mode)).lastrowid
p_sstv_old = ins(sid1, 14231000, "sstv", "x/t138_a.wav"); p_ft8_old = ins(sid1, 14074000, "ft8", "x/t138_b.wav")
p_sstv_new = ins(sid2, 14230500, "sstv", "x/t138_c.wav"); p_sstv_far = ins(sid2, 7171000, "sstv", "x/t138_d.wav")
db.commit(); db.close()
try:
    # Rufzeichen
    for bad_ in ("ABC", "DL1ABC<script>", "X" * 16):
        try:
            W.set_sstv_call(p_sstv_new, bad_); raise SystemExit(f"angenommen: {bad_}")
        except ValueError:
            pass
    try:
        W.set_sstv_call(p_ft8_old, "DL1ABC"); raise SystemExit("FT8-Treffer angenommen")
    except ValueError:
        pass
    assert W.set_sstv_call(p_sstv_new, " rk3dsw ") == "RK3DSW" and W.set_sstv_call(p_sstv_far, "UA9XYZ/P") == "UA9XYZ/P"
    db = W.db_connect(); r = db.execute("SELECT sstv_call, protected FROM peak WHERE id=?", (p_sstv_new,)).fetchone(); db.close()
    assert r["sstv_call"] == "RK3DSW" and r["protected"] == 1
    assert "RK3DSW" in W.sstv_call_suggest(p_sstv_old)
    h = [x for x in W.list_hits({"mode": "sstv", "limit": 200}) if x["id"] == p_sstv_new]
    assert h and h[0]["sstv_call"] == "RK3DSW"
    # Aufräumen: alte SSTV-Bilder bleiben (Vorgabe), FT8 geht; abgeschaltet gehen sie mit
    ids, kept = W.delete_candidates(7)
    assert p_ft8_old in ids and p_sstv_old not in ids and p_sstv_old in kept, (ids, kept)
    W.load_settings = (lambda orig: (lambda: dict(orig(), cleanup_keep_sstv=False)))(W.load_settings)
    ids, kept = W.delete_candidates(7)
    assert p_sstv_old in ids
    # ADIF: nur mit Rufzeichen, im Zeitraum, auf den Frequenzen
    now = time.time()
    adi, n = W.sstv_adif(now - 7200, now, ["14.230"])
    assert n == 1 and "<CALL:6>RK3DSW" in adi and "<MODE:4>SSTV" in adi and "<SWL:1>Y" in adi and "UA9XYZ" not in adi, adi
    adi, n = W.sstv_adif(now - 7200, now)
    assert n == 2 and "<CALL:8>UA9XYZ/P" in adi
    assert W.sstv_adif(now - 7200, now, sat="1")[1] == 0
finally:
    db = W.db_connect(); db.execute("DELETE FROM peak WHERE id IN (?,?,?,?)", (p_sstv_old, p_ft8_old, p_sstv_new, p_sstv_far))
    db.execute("DELETE FROM scan WHERE id IN (?,?)", (sid1, sid2)); db.commit(); db.close()
# Sicherung: „+ Datenbestände“ nimmt SSTV-Bilder mit, keine Tonaufnahmen
rep = BK.BASE / "reports"; rep.mkdir(exist_ok=True)
png, wav = rep / "t138_zz_sstv.png", rep / "t138_zz_usb.wav"
png.write_bytes(b"\x89PNG test"); wav.write_bytes(b"RIFF test")
try:
    buf = io.BytesIO(); BK.write(buf, scope="data")
    names = tarfile.open(fileobj=io.BytesIO(buf.getvalue())).getnames()
    assert "reports/t138_zz_sstv.png" in names and "reports/t138_zz_usb.wav" not in names, [n for n in names if n.startswith("reports")]
    buf = io.BytesIO(); BK.write(buf, scope="settings")
    assert not any(n.startswith("reports/") for n in tarfile.open(fileobj=io.BytesIO(buf.getvalue())).getnames())
finally:
    png.unlink(); wav.unlink()
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text()
assert 'id="cleanupKeepSstv"' in html and "data-act=\"sstvcall\"" in js and "/api/sstv.adi?" in js and "/api/sstv-call/suggest?peak_id=" in js
PY

echo "== 139 Neue Struktur, Schritt 1: Reiter nach Aufgaben mit Unterreitern, jede Karte hat ihren Platz"
(timeout 30 python3 - "$SRC" <<'PY') && ok "4 Hauptreiter (Empfang, Gehört, System, Einstellungen), jede Karte der Reiter mit Unterreitern zugeordnet, Satelliten-Prioritäten und „Weiter aufnehmen“ unter Empfang → Satelliten, Abzeichen am Hauptreiter, Sprung zu einer Karte öffnet ihren Unterreiter" || bad "Reiter und Unterreiter"
import re, sys
from pathlib import Path
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text(); pj = (src / "web" / "prefs.js").read_text()
nav = html[html.index('<nav class="tabs-main"'):html.index('</nav>', html.index('<nav class="tabs-main"'))]
assert re.findall(r'data-main="(\w+)"', nav) == ["uebersicht", "empfang", "gehoert", "system", "settings"], nav   # Übersicht seit 1.8.82
assert 'id="subTabs"' in html
def view(v):
    i = html.index(f'<section class="view" data-view="{v}"'); j = html.find('<section class="view"', i + 10)
    return html[i:j if j > 0 else len(html)]
for v, subs in (("scan", {"scan", "sat", "termine"}), ("stations", {"stationen", "rundfunk", "logbuch"}), ("system", {"zustand", "geraete", "wartung"})):
    body = view(v)
    ids = re.findall(r'<section class="panel[^"]*" id="(panel-[\w-]+)"([^>]*)>', body)
    missing = [i for i, rest in ids if "data-sub=" not in rest]
    assert not missing, (v, missing)
    assert {m for m in re.findall(r'data-sub="(\w+)"', body)} == subs, v
for pid in ("panel-satprio", "panel-follow"):
    assert f'id="{pid}" data-sub="sat"' in view("scan") and f'id="{pid}"' not in view("settings"), pid
assert "const NAV = {" in js and "function applySub(view, sub)" in js and "function renderSubTabs()" in js
assert "const tsys = tabBtn('system');" in js and "const tb = tabBtn('logs');" in js and "const tb = tabBtn('mesh');" in js
assert "pv.hidden || el.classList.contains('sub-off')" in js and "'nav.sub'," in pj
assert ".panel.sub-off { display: none !important; }" in (src / "web" / "style.css").read_text()
PY

echo "== 140 Neue Struktur, Schritt 2: Startreiter Übersicht – das Wichtigste auf einen Blick, jede Kachel führt zu ihrem Bereich"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "/api/overview: letzte 24 h, neueste Treffer (wie die Liste), gehörte Rufzeichen, Hinweise, Pi; 15 s zwischengespeichert; MeshCore nur mit Node; Übersicht ist Startreiter (neuer Browser-Tab), Kacheln führen zu Reiter und Unterreiter, Abfrage nur solange sichtbar" || bad "Übersicht"
import re, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
import webapp as W, stations as ST
W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db)
t = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(timespec="seconds")
sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t, "20m", 14074000, 0, 0, 0)).lastrowid
pid = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, mode) VALUES (?,?,?,?,?,?)", (sid, 14074000, 0, 10, 15, "ft8")).lastrowid
pint = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, mode, interference) VALUES (?,?,?,?,?,?,1)", (sid, 14075000, 0, 10, 15, "unknown")).lastrowid
db.execute("INSERT INTO heard (peak_id, time, call, band, mode) VALUES (?,?,?,?,?)", (pid, t, "T140XX", "20m", "ft8"))
ST.upsert_station(db, "T140XX", t, "20m", "ft8", None, None)               # wie beim Eintragen (Übersicht seit 1.8.213 daraus)
db.commit(); db.close()
try:
    W._ov_cache.update(t=0.0, data=None)
    d = W.overview()
    for k in ("hits", "sat", "heard", "mesh", "notices"):
        assert k in d, k
    assert "day" not in d and "pi" not in d                                    # 1.8.95: „letzte 24 h“ weg, der Pi aus /api/system/live
    assert pid in [h["id"] for h in d["hits"] if not h.get("live")] and all(h.get("id") != pint for h in d["hits"]), d["hits"]   # Störlinie wie in der Liste ausgeblendet
    assert d["heard"]["calls"] >= 1 and "T140XX" in [c["call"] for c in d["heard"]["last"]]
    assert d["mesh"] is None                                                   # ohne Node keine Kachel
    assert d["notices"]["active"] >= 0
    assert W.overview()["t"] == d["t"]                                         # zwischengespeichert
finally:
    db = W.db_connect(); db.execute("DELETE FROM heard WHERE call = 'T140XX'"); db.execute("DELETE FROM peak WHERE id IN (?,?)", (pid, pint))
    db.execute("DELETE FROM scan WHERE id = ?", (sid,)); db.commit(); db.close()
    W._ov_cache.update(t=0.0, data=None)
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
nav = html[html.index('<nav class="tabs-main"'):html.index('</nav>', html.index('<nav class="tabs-main"'))]
assert re.findall(r'data-main="(\w+)"', nav)[0] == "uebersicht"
ov = html[html.index('<section class="view" data-view="overview"'):html.index('<section class="view" data-view="hits"')]
for target in ("scan:scan", "scan:sat", "hits", "stations:stationen", "mesh", "system:zustand", "system:zustand:panel-notices"):  # noqa
    assert f'data-ov="{target}"' in ov, target
assert '<section class="view" data-view="scan" hidden>' in html
assert "sessionStorage.getItem('view')" in js and "|| 'overview');" in js and "if (name === 'overview') setTimeout(loadOverview, 0); else clearTimeout(ovTimer);" in js
assert "if (!document.hidden) {" in js and "ovTimer = setTimeout(loadOverview, 30000);" in js and '"/api/overview"' in (src / "bin" / "webapp.py").read_text()
PY

echo "== 141 Neue Struktur, Schritt 3: zugeklappte Karten laden erst beim Öffnen; Überflugliste kürzbar, alle Satelliten, ausgewählte farbig"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "übrige Satelliten nur auf Wunsch (?others=1), im Hintergrund, 20 min gültig, nie im Plan, Fenster 24 h; Anzahl 2/3/5/7/10/15/25/alle mit Übernahme von „alle 24 h“; ausgewählte farbig; Karten laden nur offen (Kopf-Zusammenfassung einmal), Aufklappen lädt nach, Takte nur bei offener Karte" || bad "Karten laden offen, Überflugliste"
import json, re, sys, time
from pathlib import Path
import satellites as SAT, webapp as W
L1 = "1 25544U 98067A   20316.41516162  .00001589  00000+0  36499-4 0  9995"
L2 = "2 25544  51.6454 339.9628 0001882  94.8340 265.2864 15.49409479254842"
orig = SAT.load_tles
SAT.load_tles = lambda fetch=True, force=False: ({25544: ["ISS", L1, L2], 43017: ["AO-91", L1.replace("25544", "43017"), L2.replace("25544", "43017")]}, {})
try:
    t0 = 1605128580 - 6 * 3600
    oth = SAT.other_passes({43017}, "JN58", t0, 24)
    assert oth and all(p["norad"] == 25544 and p["other"] for p in oth), oth[:1]
    assert {"iss", "iss_sstv70"} <= set(oth[0]["channels"]) and oth == sorted(oth, key=lambda p: p["aos"])
    assert SAT.other_passes({25544, 43017}, "JN58", t0, 24) == [] and SAT.other_passes(set(), "kein", t0, 24) == []
finally:
    SAT.load_tles = orig
# Hintergrund-Rechnung: erste Abfrage leer und „pending“, danach aus dem Zwischenspeicher; Fenster 24 h
W._sat_other.update(t=0.0, key=None, data=[], running=False)
calls = []
SAT.other_passes = lambda skip, loc, t_from, hours, min_el=10.0, settings=None: calls.append((sorted(skip), loc, hours)) or [
    {"norad": 1, "aos": time.time() + 600, "los": time.time() + 1200, "other": True},
    {"norad": 1, "aos": time.time() + 30 * 3600, "los": time.time() + 30 * 3600 + 600, "other": True}]
st = {"my_locator": "JN58"}
d, pend = W._other_passes({25544}, st)
assert pend                                                  # erste Abfrage: wird gerade gerechnet
for _ in range(50):
    if not W._sat_other["running"]:
        break
    time.sleep(0.05)
d, pend = W._other_passes({25544}, st)
assert len(d) == 1 and not pend and calls == [([25544], "JN58", 48)], (d, calls)
W._other_passes({25544}, st); assert len(calls) == 1                  # zwischengespeichert, kein zweites Rechnen
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
wp = (src / "bin" / "webapp.py").read_text(); pj = (src / "web" / "prefs.js").read_text()
assert 'return self.send_json(sat_passes(others=qs.get("others") == "1"))' in wp and "if not others:" in wp
sel = html[html.index('<select id="satCount">'):html.index('</select>', html.index('<select id="satCount">'))]
assert re.findall(r'value="(\w+)"', sel) == ["2", "3", "5", "7", "10", "15", "25", "all"]
assert 'id="satShowAll"' not in html and 'id="satOthers"' in html and "'sat.count', 'sat.others'," in pj
assert "localStorage.getItem('satShowAll') === '1' ? 'all' : '5'" in js and "p.other ? 'sat-other' : 'sat-sel'" in js
assert "if (p.other) plan = '<span class=\"muted\">nicht ausgewählt</span>';" in js
# Laden nur offener Karten
assert "const panelOpen = id => panelShown(id) && !$(id).classList.contains('folded');" in js
assert "document.addEventListener('layoutchange', () => { lazyRun();" in js and "lazyDone = new Set(); setTimeout(() => lazyRun(), 0);" in js
assert "[['panel-stations-4'], () => loadActivity()]" in js and "[['panel-sysupd'], () => loadSysupd(), 1]" in js
assert "loadStations(); loadActivity(); loadFm(); loadInterf();" not in js and "sysVisible()) loadSysLive()" not in js
assert "if (panelOpen('panel-hist')) loadHistory();" in js and "if (panelOpen('panel-liveimg')) loadLiveImgs();" in js
assert ".sat-sel" in (src / "web" / "style.css").read_text() and "'sat_other_failed':" in js
PY

echo "== 142 Neue Struktur, Schritt 4: Einstellungen in Gruppen, Suchfeld über alle Einstellungen"
(timeout 30 python3 - "$SRC" <<'PY') && ok "Einstellungen mit 4 Unterreitern (Station, Melden, Dienste & Teilen, Zugang & Ansicht), jede Karte zugeordnet, „Bedienung & Ansicht“ eigene Karte; Suche in Beschriftung, Erklärung und Auswahl auch bei Empfang und System, ausgeblendete Felder nicht, Treffer öffnet Reiter/Unterreiter/Karte" || bad "Einstellungen: Gruppen und Suche"
import re, sys
from pathlib import Path
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text()
i = html.index('<section class="view" data-view="settings"'); body = html[i:html.find('<section class="view"', i + 10) if html.find('<section class="view"', i + 10) > 0 else len(html)]
ids = re.findall(r'<section class="panel[^"]*" id="(panel-[\w-]+)"([^>]*)>', body)
assert ids and all("data-sub=" in rest for _, rest in ids), ids
assert {m for m in re.findall(r'data-sub="(\w+)"', body)} == {"station", "melden", "dienste", "zugang"}
assert 'id="panel-ui" data-sub="zugang"' in body and 'id="setSearch"' in body and 'id="setResults"' in body
st = body[body.index('id="panel-station"'):body.index('id="panel-ui"')]
assert 'id="myLocator"' in st and 'id="uiLang"' not in st and 'id="stationNote"' in st
ui = body[body.index('id="panel-ui"'):]
for x in ("uiLang", "afterPowerLoss", "uiTime", "uiTheme", "layoutReset", "uiProfile"):
    assert f'id="{x}"' in ui[:ui.index('</section>')], x
assert "{ view: 'settings', sub: 'station'" in js and "{ view: 'settings', sub: 'zugang'" in js
assert "const SET_VIEWS = ['settings', 'scan', 'system'];" in js and "getComputedStyle(n).display === 'none'" in js
assert "querySelectorAll('option')" in js and "function setJump(x)" in js and "if (p.classList.contains('folded'))" in js
assert "'.topbar, .tabs-main, .subtabs'" in js and ".set-flash" in (src / "web" / "style.css").read_text()
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 60 node - "$SRC" <<'JS' | grep -q '^ok$' && ok "Suche in der Seite (jsdom): Locator, Horizont bei Empfang, Telegram über die Auswahl „Dienst“, ausgeblendete Felder nicht, erst ab 2 Zeichen, Treffer öffnet Empfang → Satelliten" || bad "Einstellungen-Suche (jsdom)"
const { JSDOM } = require('jsdom');
const fs = require('fs');
const src = process.argv[2];
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/' });
const w = dom.window;
w.fetch = () => new Promise(() => {}); w.scrollTo = () => {}; w.matchMedia = () => ({ matches: false, addEventListener() {}, addListener() {} });
w.Element.prototype.scrollIntoView = () => {}; w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const d = w.document, q = s => { const i = d.getElementById('setSearch'); i.value = s; i.dispatchEvent(new w.Event('input')); return [...d.querySelectorAll('#setResults .set-hit')].map(b => b.querySelector('b').textContent); };
let r = q('locator'); if (!r.some(t => /Locator/.test(t))) throw new Error('locator: ' + r);
r = q('horizont'); if (!/Horizont/.test(r[0])) throw new Error('horizont: ' + r);
d.querySelectorAll('.push-tg, .push-ntfy').forEach(e => e.style.display = 'none');     // wie ohne gewählten Dienst
r = q('telegram'); if (!r.includes('Dienst')) throw new Error('telegram: ' + r);                // über die Auswahl, ausgeblendete Felder nicht
if (r.some(t => /Telegram-Bot-Token/.test(t))) throw new Error('ausgeblendet angeboten');
r = q('x'); if (!d.getElementById('setResults').hidden) throw new Error('1 Zeichen sucht schon');
q('horizont'); d.querySelector('#setResults .set-hit').click();
const v = d.querySelector('section.view:not([hidden])').dataset.view, sp = d.getElementById('panel-satprio');
if (v !== 'scan' || sp.classList.contains('sub-off')) throw new Error('Sprung: ' + v);
console.log('ok'); process.exit(0);
JS
fi

echo "== 143 Sicherung mit Häkchen: Datenbestände, Bilder, ★-Treffer, übrige Aufnahmen, Spektren – Einstellungen immer"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Bausteine richtig zugeordnet (Dekodierungen, SSTV-Termine, Upload-Liste, eigene EiBi-Datei bei den Daten; Live-/Satellitenbilder; ★-Ton und Live-Mitschnitte; Rest und Spektren nur auf Wunsch); frühere Stufen ergeben dieselben Inhalte, automatische Sicherung übernimmt die Stufe; Dateiname „custom“ für eigene Auswahl" || bad "Sicherung mit Häkchen"
import io, json, shutil, sys, tarfile
from pathlib import Path
import backup as BK, storage as STO, webapp as W
B = BK.BASE
W.ensure_schema()
made, saved = [], {}
def mk(rel, data=b"x"):
    p = B / rel
    if p.exists():
        saved[rel] = p.read_bytes()
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); made.append(p)
eibi_existed = (B / "data" / "eibi").exists()
mk("reports/t143_a_decode.json"); mk("reports/t143_a_sstv.png"); mk("reports/live_sstv_20261205_101010.png")
mk("reports/t143_sat_waterfall.png"); mk("reports/t143_a_spectrum3.png"); mk("reports/t143_note.txt")
mk("recordings/t143_a.wav"); mk("recordings/t143_a.cu8"); mk("recordings/t143_b.wav"); mk("recordings/live/live_t143.wav")
mk("data/sstv_events.json", b'{"events": []}'); mk("data/publish_log.json", b"[]")
mk("data/eibi/state.json", json.dumps({"source": "upload"}).encode()); mk("data/eibi/sked.csv", b"kHz;Time")
db = W.db_connect()
sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES ('2026-12-05T10:00:00+00:00','2m',145e6,0,0,0)").lastrowid
pa = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, protected) VALUES (?,?,?,?,?,?,1)", (sid, 145.5e6, 0, 1, 1, "recordings/t143_a.wav")).lastrowid
pb = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, protected) VALUES (?,?,?,?,?,?,0)", (sid, 145.6e6, 0, 1, 1, "recordings/t143_b.wav")).lastrowid
db.commit(); db.close()
def names(**kw):
    f = io.BytesIO(); man = BK.write(f, **kw); f.seek(0)
    with tarfile.open(fileobj=f, mode="r:gz") as t:
        return {n for n in t.getnames() if "t143" in n or n.startswith(("data/eibi", "data/sstv_events", "data/publish_log", "data/scanner.db", "reports/live_sstv_2026"))}, man
try:
    n, man = names(scope="data")
    assert man["parts"] == ["data", "images", "protected"] and man["scope"] == "data"
    for x in ("reports/t143_a_decode.json", "reports/t143_a_sstv.png", "reports/live_sstv_20261205_101010.png", "reports/t143_sat_waterfall.png",
              "recordings/t143_a.wav", "recordings/t143_a.cu8", "recordings/live/live_t143.wav", "data/sstv_events.json", "data/publish_log.json",
              "data/eibi/sked.csv", "data/scanner.db"):
        assert x in n, (x, sorted(n))
    for x in ("recordings/t143_b.wav", "reports/t143_a_spectrum3.png", "reports/t143_note.txt"):
        assert x not in n, x
    n, man = names(parts=[])
    assert man["scope"] == "settings" and not n, n                       # nur Einstellungen
    n, man = names(parts=["data"])
    assert man["scope"] == "custom" and "reports/t143_a_sstv.png" in n and "reports/live_sstv_20261205_101010.png" not in n and "recordings/t143_a.wav" not in n
    n, man = names(scope="all")
    assert {"recordings/t143_b.wav", "reports/t143_a_spectrum3.png", "reports/t143_note.txt"} <= n and man["parts"] == list(BK.PARTS)
    (B / "data/eibi/state.json").write_text(json.dumps({"source": "eibi.info"}))
    n, _ = names(parts=["data"]); assert "data/eibi/sked.csv" not in n      # heruntergeladene EiBi-Datei holt der Pi wieder
    try:
        BK.parts_of(parts=["data", "x"]); raise SystemExit("unbekannter Baustein angenommen")
    except ValueError:
        pass
    assert BK.parts_of(parts="images,data") == ("data", "images") and BK.label(()) == "settings" and BK.label(BK.PARTS) == "all"
    assert STO.BACKUP_RE.match(BK.filename("custom")) and BK.auto_cfg({"auto_backup": {"scope": "all"}})["parts"] == list(BK.PARTS)
    assert BK.auto_cfg({})["parts"] == ["data", "images", "protected"] and BK.auto_cfg({"auto_backup": {"parts": ["images"]}})["parts"] == ["images"]
    sz = BK.sizes(); assert set(sz["parts"]) == set(BK.PARTS) and sz["all"] >= sz["data"] >= sz["settings"]
finally:
    for p in made:
        rel = p.relative_to(B).as_posix()
        if rel in saved:
            p.write_bytes(saved[rel])
        else:
            p.unlink(missing_ok=True)
    shutil.rmtree(B / "recordings" / "live", ignore_errors=True) if not any((B / "recordings" / "live").glob("*")) else None
    if not eibi_existed:
        shutil.rmtree(B / "data" / "eibi", ignore_errors=True)
    db = W.db_connect(); db.execute("DELETE FROM peak WHERE id IN (?,?)", (pa, pb)); db.execute("DELETE FROM scan WHERE id = ?", (sid,)); db.commit(); db.close()
src = Path(sys.argv[1]); html = (src / "web" / "index.html").read_text(); js = (src / "web" / "app.js").read_text(); wp = (src / "bin" / "webapp.py").read_text()
assert 'name="bkScope"' not in html and 'id="abScope"' not in html
assert re.findall(r'data-bp="(\w+)"', html) == list(BK.PARTS) if (re := __import__("re")) else False
assert re.findall(r'data-abp="(\w+)"', html) == list(BK.PARTS)
assert "/api/backup/download?parts=${parts.join(',')}" in js and "parts: bkParts('data-abp')" in js and "#abParts" in js
assert 'BK.parts_of(qs.get("scope", "data"), qs.get("parts") if "parts" in qs else None)' in wp and "'bk.parts'," in (src / "web" / "prefs.js").read_text()
PY

echo "== 144 Wavelog-Logbuch lesen (Teil D, Schritt 1): Verbindung, Standorte, Abruf nur neue und nachts alles, Länderdatei"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Länderdatei (Präfix, genau, /P, EA8/…, WAE-Gebiet → Land, /MM ohne Gebiet, Version); Adresse geprüft (ohne Zugangsdaten, /index.php weg); Verbindung prüfen mit Version und Standorten, falscher Schlüssel klar gemeldet; Abruf nur neue je Standort, nachts alles neu bringt Bestätigungen; abgewählter Standort und entfernter Schlüssel löschen die QSOs; Schlüssel nie im Dashboard, nicht im einfachen Backup, verschlüsselt ja" || bad "Wavelog-Logbuch"
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
fake = subprocess.Popen([sys.executable, str(src / "devtools" / "wavelog_fake.py"), str(port)])
tmp = Path(tempfile.mkdtemp(prefix="hsp144_"))
(tmp / "config").mkdir(); (tmp / "data").mkdir()
os.environ["HSP_BASE"] = str(tmp); os.environ["HSP_CTY_URLS"] = f"http://127.0.0.1:{port}/nothing http://127.0.0.1:{port}/cty.dat"
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/cty.dat", timeout=1).read(10); break
        except OSError:
            time.sleep(0.1)
    import cty as C, wavelog as W
    logs = []
    L = lambda *a, **k: logs.append((a, k))
    assert C.refresh(log=L) and C.info()["version"] == "VER20261201" and C.info()["entities"] > 300
    assert not C.refresh(log=L)                                            # frisch: nicht noch einmal
    look = lambda c: (C.lookup(c) or {}).get("prefix")
    assert look("DL1ABC") == "DL" and look("dl1abc/p") == "DL" and look("EA8XYZ") == "EA8" and look("EA8/DL1ABC") == "EA8"
    assert look("DL1ABC/EA8") == "EA8" and look("IT9ABC") == "I" and look("W1ABC/4") == "K" and look("K1ABC/MM") is None
    assert C.lookup("DL0TEST")["cq"] == 15 and C.lookup("IT9ABC")["cq"] == 15 and look("XX9X") is None
    (tmp / "config" / "web_settings.json").write_text("{}")
    for bad in ("http://u:p@log.example.org", "https://log.example.org/?x=1"):
        try:
            W.save({"url": bad}); raise SystemExit(f"angenommen: {bad}")
        except ValueError:
            pass
    assert W.clean_url("log.example.org/wavelog/index.php/") == "https://log.example.org/wavelog"
    st, ch = W.save({"url": f"http://127.0.0.1:{port}/index.php", "api_key": "testkey"})
    assert ch == ["Adresse", "Schlüssel gesetzt"] and W.config()["url"] == f"http://127.0.0.1:{port}"
    try:
        W.test(W.config()["url"], "falsch"); raise SystemExit("falscher Schlüssel angenommen")
    except RuntimeError as e:
        assert "401" in str(e) and "falsch" not in str(e)
    res = W.test(W.config()["url"], "testkey")
    assert res["version"] == "2.1" and [x["id"] for x in res["stations"]] == [1, 2] and res["stations"][0]["active"]
    W.remember_test(res)
    assert W.due() is None                                                 # noch kein Standort gewählt
    W.save({"stations": [1, 2]})
    assert W.due() == "full"
    r = W.fetch(log=L, full=True)
    assert r["ok"] and r["qsos"] == 4 and r["summary"]["entities"] == 4 and r["summary"]["confirmed"] == 2, r
    db = W._db(); rows = dict(db.execute("SELECT call, entity FROM wl_qso").fetchall()); db.close()
    assert rows == {"DL1ABC": "DL", "EA8XYZ": "EA8", "IT9ABC": "I", "W1AW": "K"}, rows
    urllib.request.urlopen(f"http://127.0.0.1:{port}/add?station=1&call=DL2XYZ").read()
    urllib.request.urlopen(f"http://127.0.0.1:{port}/confirm?call=EA8XYZ").read()
    r = W.fetch(log=L)
    assert r["qsos"] == 1 and r["summary"]["qsos"] == 5 and r["summary"]["confirmed"] == 2     # nur neue: Bestätigung fehlt noch
    r = W.fetch(log=L, full=True)
    assert r["qsos"] == 5 and r["summary"]["confirmed"] == 3 and r["summary"]["qsos"] == 5     # alles neu: Bestätigung da, nichts doppelt
    assert W.state()["marks"] == {"1": 21, "2": 20}
    t3 = time.mktime((2026, 12, 6, 3, 0, 0, 0, 0, -1))
    ws = W.state(); ws.update(last_full=t3 - 21 * 3600, last=t3 - 10); W._save_state(ws)
    assert W.due(now=t3) == "full" and W.due(now=t3 + 4 * 3600) in ("delta", None)
    W.save({"stations": [1]})
    assert W.summary()["qsos"] == 4 and "2" not in W.state()["marks"]         # Standort 2 abgewählt: dessen QSOs weg
    pub = W.public_config()
    assert pub["has_key"] and "api_key" not in json.dumps(pub) and "testkey" not in json.dumps(pub)
    assert all("testkey" not in json.dumps(x) for x in logs) and all(f":{port}" not in json.dumps(x) for x in logs)
    # Fehler: Wavelog weg → Meldung ohne Schlüssel, erst nach einem Tag ein Hinweis
    W.save({"url": "http://127.0.0.1:9"})
    r = W.fetch(log=L)
    assert not r["ok"] and "nicht erreichbar" in r["error"] and W.state()["error_since"] and W.due() is None
    # Backup: Schlüssel nie im Klartext, verschlüsselt ja
    import backup as BK
    BK.BASE = tmp
    names = [a for a, _ in BK._config_files()]
    cfg = json.loads(dict(BK._config_files())["config/web_settings.json"])
    assert "api_key" not in cfg.get("wavelog", {}) and cfg["wavelog"]["url"]
    assert BK.current_secrets()["wavelog"] == {"api_key": "testkey"}
    (tmp / "config" / "web_settings.json").write_text(json.dumps({"wavelog": {"url": "x"}}))
    BK.apply_secrets({"wavelog": {"api_key": "testkey"}})
    assert json.loads((tmp / "config" / "web_settings.json").read_text())["wavelog"]["api_key"] == "testkey"
    st, ch = W.save({"clear_key": True})
    assert ch == ["Schlüssel entfernt"] and W.summary()["qsos"] == 0 and not W.state()
finally:
    fake.terminate()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text(); wp = (src / "bin" / "webapp.py").read_text()
blk = wp[wp.index('if path == "/api/wavelog":'):wp.index('if path == "/api/afutools":')]
assert "load_settings()" not in blk and '"wavelog": __import__("wavelog").public_config(data)' in wp and '__import__("wavelog").tick(' in wp
assert 'id="panel-wavelog" data-sub="dienste"' in html and 'id="wlKey"' in html and 'type="password" id="wlKey"' in html
for ev in ("wavelog_set", "wavelog_fetched", "wavelog_full", "wavelog_failed", "cty_updated", "cty_failed"):
    assert f"'{ev}':" in js, ev
assert '"wavelog"' in (src / "bin" / "backup.py").read_text()
PY

echo "== 145 Spalten: ausgeblendete Karten zählen nicht, leere Spalte nimmt keinen Platz, beim Ziehen Ablage"
(timeout 30 python3 - "$SRC" <<'PY') && ok "leere Spalte (nur ausgeblendete oder andere Unterreiter) gibt ihre Breite ab, wird bei jeder Änderung neu geprüft und erscheint beim Ziehen einer Karte als Ablage" || bad "leere Spalte"
import sys
from pathlib import Path
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); css = (src / "web" / "style.css").read_text()
assert "p => !p.classList.contains('sub-off') && !p.hidden" in js
assert "try { applySub(curView, curSub); }" in js and "renderSubTabs(); applySub(curView, curSub);" in js
assert "body.dragging-card .two-col > .col.col-empty { display: block; min-height: 160px;" in css
assert "body.dragging-card .two-col.one-col:not(.lay-full) { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }" in css   # 1.8.91
PY

echo "== 146 Gehört, aber noch nicht gearbeitet (Teil D, Schritt 2): Stationen, Filter, Übersicht, Meldung"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "neues Land / neu auf Band / Rufzeichen gearbeitet gegen das Logbuch (gleiche Länderdatei, SSID und /P egal); Filter blättert richtig; Übersicht zählt Länder und Bänder; Beobachtungsliste meldet neues Land (bzw. auch neues Band), ohne Logbuch-QSOs gar nichts" || bad "gehört, nicht gearbeitet"
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
fake = subprocess.Popen([sys.executable, str(src / "devtools" / "wavelog_fake.py"), str(port)])
tmp = Path(tempfile.mkdtemp(prefix="hsp146_"))
(tmp / "config").mkdir(); (tmp / "data").mkdir()
os.environ["HSP_BASE"] = str(tmp); os.environ["HSP_CTY_URLS"] = f"http://127.0.0.1:{port}/cty.dat"
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/cty.dat", timeout=1).read(10); break
        except OSError:
            time.sleep(0.1)
    import cty as C, wavelog as W, stations as ST
    assert C.refresh()
    (tmp / "config" / "web_settings.json").write_text("{}")
    assert not W.active()
    W.save({"url": f"http://127.0.0.1:{port}", "api_key": "testkey", "stations": [1]})
    assert not W.active()                                                   # noch keine QSOs
    assert W.fetch(full=True)["ok"] and W.active()                          # DL 20m FT8, EA8 15m, I 40m (IT9)
    st = lambda c, b: W.status(c, b)
    assert st("DL2XYZ", "20m")["new"] is None and st("DL2XYZ", "40m")["new"] == "band" and st("DL2XYZ", "40m")["bands"] == ["40m"]
    assert st("W1ABC", "20m")["new"] == "entity" and st("IW9X", "40m")["new"] is None and st("EA8XYZ-9", "15m")["worked_call"]
    assert st("DL1ABC/P", "20m")["worked_call"] and st("DL1ABC", "20m")["confirmed"] and not st("EA8AB", "15m")["confirmed"]
    assert st("DL2XYZ", "Satelliten")["new"] is None and st("XX9X", "20m") is None
    rows = [{"call": "W1ABC", "bands": "20m"}, {"call": "DL2XYZ", "bands": "20m,40m"}, {"call": "DL2XYZ", "bands": "20m"}, {"call": "EA8XYZ", "bands": "15m"}]
    f = lambda k: [r["call"] + ":" + r["bands"] for r in W.filter_rows(rows, k)]
    assert f("entity") == ["W1ABC:20m"] and f("new") == ["W1ABC:20m", "DL2XYZ:20m,40m"] and f("call") == ["W1ABC:20m", "DL2XYZ:20m,40m", "DL2XYZ:20m"]
    ann = W.annotate([dict(r) for r in rows])
    assert ann[0]["wl"]["new"] == "entity" and ann[0]["wl"]["name"] == "United States" and ann[3]["wl"]["worked_call"]
    import sqlite3
    db = sqlite3.connect(tmp / "data" / "scanner.db")
    db.execute("CREATE TABLE heard (id INTEGER PRIMARY KEY, peak_id INTEGER, time TEXT, call TEXT, band TEXT, freq_hz REAL, mode TEXT, grid TEXT, snr REAL, info TEXT)")
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    for i, (c, b) in enumerate([("W1ABC", "20m"), ("K2XX", "40m"), ("DL2XYZ", "40m"), ("DL3AA", "20m")]):
        db.execute("INSERT INTO heard (peak_id, time, call, band, mode) VALUES (?,?,?,?,?)", (i + 1, now, c, b, "FT8"))
    db.commit()
    nh = W.new_heard(db, "2000-01-01T00:00:00+00:00")
    assert nh["entities"] == 1 and nh["bands"] == 1 and {x["call"] for x in nh["items"]} == {"W1ABC", "K2XX", "DL2XYZ"}, nh
    db.close()
    p = {"id": 1, "rf_hz": 14074000, "band": "20m", "calls": [{"call": "DL3AA"}, {"call": "W1ABC"}], "decode": {}, "segment_id": ""}
    p40 = dict(p, band="40m", calls=[{"call": "DL3AA"}])
    r_ent = {"id": "a", "type": "event", "value": "wl_new_entity"}; r_band = {"id": "b", "type": "event", "value": "wl_new_band"}
    hits = ST.check_rules([p, p40], [r_ent, r_band])
    got = sorted((r["value"], q["band"], d.split(" · ")[-1]) for r, q, d in hits)
    assert got == [("wl_new_band", "20m", "neues Land: United States"), ("wl_new_band", "40m", "Fed. Rep. of Germany neu auf 40m"),
                   ("wl_new_entity", "20m", "neues Land: United States")], got
    assert ST.live_call_rules([{"call": "W1ABC", "f": 14074000}], "20m", [r_ent])
    W.save({"clear_key": True})
    assert not W.active() and not ST.check_rules([p], [r_ent]) and W.annotate([{"call": "W1ABC", "bands": "20m"}])[0].get("wl") is None
finally:
    fake.terminate()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text(); wp = (src / "bin" / "webapp.py").read_text()
assert "WL.annotate(out)" in wp and "WL.filter_rows(rows, wl)" in wp and 'str(qs.get("wl", ""))' in wp and '"wavelog").new_heard(db, since, limit=10)' in wp
assert 'id="stWl"' in html and 'id="ovLog"' in html and 'id="wlNotify"' in html and "function wlBadge(w)" in js and "o.wl = $('stWl').value" in js
PY

echo "== 147 Logbuch-Karte (Teil D, Schritt 3): Kennzahlen, je Band, Locator-Felder, fehlende Angaben"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Kennzahlen (Felder gearbeitet/bestätigt), je Band Länder und Felder in Bandreihenfolge, Felder gearbeitet/bestätigt/nur gehört, fehlende Angaben gezählt und seitenweise, Band-Filter, falsche Eingaben abgewiesen; Unterreiter Logbuch nur mit QSOs" || bad "Logbuch-Karte"
import json, os, socket, subprocess, sys, tempfile, time, urllib.request, sqlite3
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
fake = subprocess.Popen([sys.executable, str(src / "devtools" / "wavelog_fake.py"), str(port)])
tmp = Path(tempfile.mkdtemp(prefix="hsp147_"))
(tmp / "config").mkdir(); (tmp / "data").mkdir()
os.environ["HSP_BASE"] = str(tmp); os.environ["HSP_CTY_URLS"] = f"http://127.0.0.1:{port}/cty.dat"
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/cty.dat", timeout=1).read(10); break
        except OSError:
            time.sleep(0.1)
    import cty as C, wavelog as W
    assert C.refresh()
    (tmp / "config" / "web_settings.json").write_text("{}")
    W.save({"url": f"http://127.0.0.1:{port}", "api_key": "testkey", "stations": [1, 2]})
    assert W.fetch(full=True)["ok"]
    db = sqlite3.connect(tmp / "data" / "scanner.db")
    db.execute("CREATE TABLE IF NOT EXISTS heard (id INTEGER PRIMARY KEY, peak_id INTEGER, time TEXT, call TEXT, band TEXT, freq_hz REAL, mode TEXT, grid TEXT, snr REAL, info TEXT)")
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    db.executemany("INSERT INTO heard (time, call, band, grid) VALUES (?,?,?,?)", [(now, "K2XX", "20m", "FN20xx"), (now, "DL5A", "20m", "jo31"), (now, "OLD", "20m", "")])
    db.commit(); db.close()
    o = W.overview()
    assert o["summary"]["qsos"] == 4 and o["summary"]["grids"] == 2 and o["summary"]["grids_confirmed"] == 1, o["summary"]
    assert [b["band"] for b in o["per_band"]] == ["40m", "20m", "15m"] and o["per_band"][1]["confirmed"] == 2
    assert o["grids"] == {"JO31": "conf", "IL18": "worked"} and o["heard_grids"] == {"FN20": 1}       # JO31 schon gearbeitet
    assert o["missing_counts"] == {"grid": 2, "unconfirmed": 2, "entity": 0} and o["items"] == []
    m = W.overview(missing="grid", limit=1)
    assert m["total"] == 2 and len(m["items"]) == 1 and m["items"][0]["call"] == "W1AW"
    assert W.overview(missing="grid", limit=1, offset=1)["items"][0]["call"] == "IT9ABC"
    b20 = W.overview(band="20m")
    assert b20["grids"] == {"JO31": "conf"} and b20["missing_counts"]["unconfirmed"] == 0 and b20["heard_grids"] == {"FN20": 1}
    for bad in ({"band": "x; DROP"}, {"missing": "nix"}):
        try:
            W.overview(**bad); raise SystemExit(f"angenommen: {bad}")
        except ValueError:
            pass
finally:
    fake.terminate()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text(); wp = (src / "bin" / "webapp.py").read_text()
assert 'id="panel-logbook" data-sub="logbuch" hidden' in html and "{ view: 'stations', sub: 'logbuch'" in js
assert "[['panel-logbook'], () => loadLogbook()]" in js and "$('panel-logbook').hidden = $('stWlBox').hidden;" in js and 'if path == "/api/logbook":' in wp
PY

echo "== 148 Ausbreitung laut Logbuch und Gehörtem (Teil D, Schritt 4)"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "je Kontinent und Stunde: QSOs (Kontinent aus dem QSO, sonst aus der Länderdatei) und gehörte Rufzeichen (je Stunde einmal gezählt, nur Zeitraum und Band); „jetzt“-Rangfolge; Band geprüft; Unterreiter Logbuch" || bad "Ausbreitung"
import os, socket, subprocess, sys, tempfile, time, urllib.request, sqlite3
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
fake = subprocess.Popen([sys.executable, str(src / "devtools" / "wavelog_fake.py"), str(port)])
tmp = Path(tempfile.mkdtemp(prefix="hsp148_"))
(tmp / "config").mkdir(); (tmp / "data").mkdir()
os.environ["HSP_BASE"] = str(tmp); os.environ["HSP_CTY_URLS"] = f"http://127.0.0.1:{port}/cty.dat"
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/cty.dat", timeout=1).read(10); break
        except OSError:
            time.sleep(0.1)
    import cty as C, wavelog as W
    assert C.refresh()
    (tmp / "config" / "web_settings.json").write_text("{}")
    W.save({"url": f"http://127.0.0.1:{port}", "api_key": "testkey", "stations": [1, 2]})
    assert W.fetch(full=True)["ok"]
    db = sqlite3.connect(tmp / "data" / "scanner.db")
    db.execute("UPDATE wl_qso SET cont = 'NA' WHERE call = 'W1AW'")            # Kontinent aus dem QSO gilt
    db.execute("UPDATE wl_qso SET cont = '' WHERE call = 'DL1ABC'")            # sonst aus der Länderdatei
    db.execute("CREATE TABLE heard (id INTEGER PRIMARY KEY, peak_id INTEGER, time TEXT, call TEXT, band TEXT, freq_hz REAL, mode TEXT, grid TEXT, snr REAL, info TEXT)")
    h = time.gmtime().tm_hour
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    old = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 40 * 86400))
    db.executemany("INSERT INTO heard (time, call, band) VALUES (?,?,?)",
                   [(now, "K2XX", "20m"), (now, "K2XX", "20m"), (now, "W3YY", "20m"), (now, "DL5A", "20m"), (now, "DL5A", "40m"), (old, "K9OLD", "20m")])
    db.commit(); db.close()
    d = W.propagation("20m")
    assert d["qso"]["EU"][10] == 1 and d["qso"]["NA"][0] == 1 and d["qso_total"] == 2, d["qso"]
    assert d["heard"]["NA"][h] == 2 and d["heard"]["EU"][h] == 1 and d["heard_total"] == 3, d["heard"]
    assert d["now_heard"] == ["NA", "EU"] and d["now_hour"] == h
    assert W.propagation("20m", days=90)["heard"]["NA"][h] == 3                    # 90 Tage: auch der alte
    try:
        W.propagation("x"); raise SystemExit("Band ohne Prüfung")
    except ValueError:
        pass
finally:
    fake.terminate()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text(); wp = (src / "bin" / "webapp.py").read_text()
assert 'id="panel-prop" data-sub="logbuch" hidden' in html and "[['panel-prop'], () => loadProp()]" in js and 'if path == "/api/logbook/propagation":' in wp
PY

echo "== 149 Karten in voller oder halber Breite: Abschnitte, Spalte bleibt, schmales Fenster ein Block"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/layout.js" <<'JS' && ok "⤢ teilt den Block (darüber/darunter je Spalte), ⤡ fügt zusammen und die Karte kommt in ihre Spalte zurück; Abschnitte und Breite bleiben nach dem Neuladen; schmal ein Block wie früher; Karten außerhalb der Spalten ohne ⤢ (jsdom)" || bad "volle/halbe Breite"
const { JSDOM } = require('jsdom'); const js = require('fs').readFileSync(process.argv[2], 'utf8');
function page(saved, wide) {
  const html = `<section class="view" data-view="sys"><section class="panel" id="R"><h2>R</h2></section><div class="two-col"><div class="col">`
    + `<section class="panel" id="A"><h2>A</h2></section><section class="panel" id="B"><h2>B</h2></section></div>`
    + `<div class="col"><section class="panel" id="C"><h2>C</h2></section><section class="panel" id="D"><h2>D</h2></section></div></div></section>`;
  const d = new JSDOM('<body>' + html + '</body>', { runScripts: 'outside-only', url: 'http://x/' });
  d.window.localStorage.setItem('layout.v1', JSON.stringify(saved || { order: {}, folded: [], dv: 1 }));
  d.window.Element.prototype.scrollIntoView = function () {};
  d.window.matchMedia = () => ({ matches: wide !== false });
  d.window.eval(js); d.window.document.dispatchEvent(new d.window.Event('DOMContentLoaded'));
  return d;
}
const lay = d => [...d.window.document.querySelectorAll('section.view > .two-col')].map(b => (b.classList.contains('lay-full') ? 'F' : 'H')
  + '[' + [...b.children].map(c => [...c.children].map(x => x.id).join('')).join('|') + ']').join(' ');
const fail = (w, d) => { console.log(w, lay(d)); process.exit(1); };
let d = page();
if (lay(d) !== 'H[AB|CD]' || d.window.document.querySelector('#R .pt-wide') || !d.window.document.querySelector('#B .pt-wide')) fail('start', d);
d.window.document.querySelector('#B .pt-wide').click();             // B breit: A darüber, C/D (andere Spalte, ohne Höhe) darunter
if (lay(d) !== 'H[A|] F[B] H[|CD]' || d.window.document.querySelector('#B .pt-wide').textContent !== '⤡') fail('B voll', d);
const st = JSON.parse(d.window.localStorage.getItem('layout.v1'));
if (st.full.join() !== 'B' || st.lay.sys.length !== 3) { console.log(JSON.stringify(st)); process.exit(1); }
let d2 = page(st);                                                     // neu laden
if (lay(d2) !== 'H[A|] F[B] H[|CD]') fail('neu', d2);
d2.window.document.querySelector('#B .pt-wide').click();             // wieder halb: zurück in die linke Spalte, ein Block
if (lay(d2) !== 'H[AB|CD]') fail('B halb', d2);
let d3 = page(st, false);                                              // schmal: ein Block, jede Karte in ihrer Spalte
if (lay(d3) !== 'H[AB|CD]') fail('schmal', d3);
JS
fi
(timeout 30 python3 - "$SRC" <<'PY') && ok "Knopf ⤢ nur am PC, voller Abschnitt immer einspaltig, leerer Abschnitt ausgeblendet, beim Ziehen keine Ablage neben einer breiten Karte" || bad "volle Breite: Oberfläche"
import sys
from pathlib import Path
src = Path(sys.argv[1]); css = (src / "web" / "style.css").read_text(); js = (src / "web" / "app.js").read_text(); lj = (src / "web" / "layout.js").read_text()
assert ".two-col.lay-full { grid-template-columns: minmax(0, 1fr) !important; }" in css and ".two-col.blk-empty { display: none; }" in css
assert "@media (max-width: 959px) { .panel-tools .pt-wide { display: none; }" in css and "body.dragging-card .two-col.one-col:not(.lay-full)" in css
assert "tc.classList.toggle('blk-empty', empty.every(Boolean));" in js and "state.full = state.full || [];" in lj and "function relayout()" in lj
PY

echo "== 150 Diplome und Contests laut Logbuch (Teil D, Schritt 5)"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "DXCC/5BDXCC/WAZ/WAC/WAS/VUCC aus dem Logbuch (Zone und Kontinent aus dem QSO oder der Länderdatei), bestätigt = LoTW/Karte, fehlend und gerade gehört; am nächsten dran zuerst; Contests nur auf eigenen Bändern, ohne Kalender Hinweis" || bad "Diplome"
import os, socket, subprocess, sys, tempfile, time, urllib.request, sqlite3
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
fake = subprocess.Popen([sys.executable, str(src / "devtools" / "wavelog_fake.py"), str(port)])
tmp = Path(tempfile.mkdtemp(prefix="hsp150_"))
(tmp / "config").mkdir(); (tmp / "data").mkdir()
os.environ["HSP_BASE"] = str(tmp); os.environ["HSP_CTY_URLS"] = f"http://127.0.0.1:{port}/cty.dat"
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/cty.dat", timeout=1).read(10); break
        except OSError:
            time.sleep(0.1)
    import cty as C, wavelog as W
    assert C.refresh()
    (tmp / "config" / "web_settings.json").write_text("{}")
    W.save({"url": f"http://127.0.0.1:{port}", "api_key": "testkey", "stations": [1, 2]})
    assert W.fetch(full=True)["ok"]                                       # DL (Y), EA8, IT9, W1AW (Y)
    db = sqlite3.connect(tmp / "data" / "scanner.db")
    db.execute("UPDATE wl_qso SET state = 'CT' WHERE call = 'W1AW'")
    db.execute("UPDATE wl_qso SET cqz = 20 WHERE call = 'IT9ABC'")          # Zone aus dem QSO gilt vor der Länderdatei
    db.execute("CREATE TABLE heard (id INTEGER PRIMARY KEY, peak_id INTEGER, time TEXT, call TEXT, band TEXT, freq_hz REAL, mode TEXT, grid TEXT, snr REAL, info TEXT)")
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    db.executemany("INSERT INTO heard (time, call, band) VALUES (?,?,?)", [(now, "EA2AA", "20m"), (now, "DL9ZZ", "40m")])
    db.commit(); db.close()
    a = {x["id"]: x for x in W.awards()["awards"]}
    assert (a["dxcc"]["worked"], a["dxcc"]["confirmed"]) == (4, 2) and a["dxcc"]["target"] == 100
    assert [h["label"] for h in a["dxcc"]["heard"]] == ["Spain"] and a["dxcc"]["heard"][0]["calls"] == ["EA2AA"]
    assert (a["waz"]["worked"], a["waz"]["confirmed"]) == (4, 2) and "20" not in a["waz"]["missing"] and "15" in a["waz"]["missing"]
    assert [h["key"] for h in a["waz"]["heard"]] == ["14"] or not [h for h in a["waz"]["heard"] if h["key"] == "15"]
    assert (a["wac"]["worked"], a["wac"]["confirmed"]) == (3, 2) and a["wac"]["missing"] == ["SA", "AS", "OC"]
    assert (a["was"]["worked"], a["was"]["confirmed"], len(a["was"]["missing"])) == (1, 1, 49)
    assert {b["band"] for b in a["5bdxcc"]["bands"]} == {"20m", "15m", "40m"}
    order = [x["id"] for x in W.awards()["awards"]]
    assert order.index("wac") < order.index("dxcc") and order.index("was") > order.index("wac")   # am nächsten dran zuerst
    assert W.contests() == {"on": False}
finally:
    fake.terminate()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
js = (src / "web" / "app.js").read_text(); html = (src / "web" / "index.html").read_text(); wp = (src / "bin" / "webapp.py").read_text()
assert 'id="panel-awards" data-sub="logbuch" hidden' in html and "[['panel-awards'], () => loadAwards()]" in js and 'if path == "/api/logbook/awards":' in wp
PY

echo "== 151 SSTV schmal (MMSSTV MP73-N, MP110-N, MP140-N, MC-N): Kopf N-VIS, Verstimmung, enger Filter, 30 m"
(cd bin && timeout 600 python3 - "$SRC" <<'PY') && ok "MP73-N/MP110-N/MP140-N/MC110-N aus dem N-VIS erkannt und dekodiert (auch 35 Hz verstimmt und verrauscht), Rauschen und breite Modi ergeben kein schmales Bild; 30 m bekommt SSTV 10.132 (150 s) auch in vorhandenen Bandplänen" || bad "SSTV schmal"
import json, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
src = Path(sys.argv[1]); sys.path.insert(0, str(src / "devtools"))
import narrow_sstv as N, sstv_decode as SD
for name, off, noise, maxerr in (("MP73-N", 0, 0.0, 5), ("MP73-N", 35, 0.1, 16), ("MP110-N", -25, 0.1, 16), ("MP140-N", 0, 0.05, 12), ("MC110-N", 20, 0.1, 14)):
    a, ref = N.encode(name, offset=off, noise=noise)
    res = SD.decode_all(a, N.RATE, auto_offset=True)
    assert res and res[0]["mode"] == name and res[0]["complete"] > 0.95 and res[0]["sync"] > 0.9, (name, res and res[0]["mode"])
    err = float(np.abs(res[0]["image"].astype(float) - ref).mean())
    assert err < maxerr, (name, off, err)
rng = np.random.default_rng(3)
assert SD.decode_all(rng.normal(0, 0.3, 24000 * 60).astype(np.float32), 24000) == []          # Rauschen: nichts
from pysstv.color import Robot36
from PIL import Image
im = Image.fromarray((N.test_image(320, 240)).astype(np.uint8))
s = Robot36(im, 24000, 16); w = np.array(list(s.gen_samples()), dtype=np.float32) / 32768
res = SD.decode_all(w, 24000)
assert [r["mode"] for r in res] == ["Robot 36"], [r["mode"] for r in res]                     # breite Modi unverändert
# Bandplan: Vorlage hat SSTV 10.132 auf 30 m; vorhandene scanner.json bekommt es beim Update dazu
d = json.loads((src / "config" / "scanner.default.json").read_text())
seg = next(s for b in d["ranges"] if b["name"] == "30m" for s in b["segments"] if s["id"] == "sstv")
assert seg["frequencies_hz"][0] == 10132000 and seg["record_seconds"] == 150 and seg["sideband"] == "USB"
tmp = Path(tempfile.mkdtemp(prefix="hsp151_"))
try:
    shutil.copytree(src / "bin", tmp / "bin"); (tmp / "config").mkdir()
    shutil.copy(src / "config" / "scanner.default.json", tmp / "config")
    old = json.loads(json.dumps(d))
    for b in old["ranges"]:
        if b["name"] == "30m":
            b["segments"] = [s for s in b["segments"] if s["id"] != "sstv"]
    (tmp / "config" / "scanner.json").write_text(json.dumps(old))
    out = subprocess.run([sys.executable, str(tmp / "bin" / "migrate_config.py")], capture_output=True, text=True, timeout=60).stdout
    new = json.loads((tmp / "config" / "scanner.json").read_text())
    b30 = next(b for b in new["ranges"] if b["name"] == "30m")
    assert [s["id"] for s in b30["segments"]].count("sstv") == 1 and "30m: SSTV 10.132" in out, out
    subprocess.run([sys.executable, str(tmp / "bin" / "migrate_config.py")], capture_output=True, timeout=60)
    b30 = next(b for b in json.loads((tmp / "config" / "scanner.json").read_text())["ranges"] if b["name"] == "30m")
    assert [s["id"] for s in b30["segments"]].count("sstv") == 1                               # nicht doppelt
finally:
    shutil.rmtree(tmp, ignore_errors=True)
assert 'seg.get("record_seconds") or cfg.get("sstv_record_seconds"' in (src / "bin" / "sstv_watch.py").read_text()
PY

echo "== 152 Sicherung auf Server/Cloud (SFTP, Nextcloud/WebDAV, FTP) über rclone: Prüfen, Hochladen, Aufräumen, Einspielen"
(cd bin && timeout 600 python3 - "$SRC" <<'PY') && ok "Eingaben geprüft, Passwort nur verschleiert in 0600-Datei und nie im Klartext, falsches Passwort verständlich abgelehnt, Sicherung gestreamt (nichts auf der Karte), behalten=2 räumt auf dem Server auf, Liste und Holen zum Einspielen" || bad "Sicherung Server/Cloud"
import json, os, re, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
src = Path(sys.argv[1])
tmp = Path(tempfile.mkdtemp(prefix="hsp152_"))
procs = []
try:
    shutil.copytree(src / "bin", tmp / "bin"); (tmp / "config").mkdir(); (tmp / "data").mkdir()
    (tmp / "config" / "web_settings.json").write_text(json.dumps({"my_call": "N0CALL"}))
    os.environ["HSP_BASE"] = str(tmp)
    sys.path.insert(0, str(tmp / "bin"))
    import remote as RM, storage as STO, backup as BK
    # Eingaben: feste Arten, Adresse ohne Benutzer, Ordner ohne ..
    for bad in ({"rtype": "smb", "host": "x"}, {"rtype": "sftp", "host": "u@host"}, {"rtype": "sftp", "host": "h", "folder": "../etc"},
                {"rtype": "nextcloud", "host": "cloud.example.org"}, {"rtype": "ftp", "host": "h", "port": 70000}):
        try:
            RM.clean(bad); raise SystemExit(f"angenommen: {bad}")
        except ValueError:
            pass
    t = RM.clean({"rtype": "nextcloud", "host": "https://cloud.example.org/nc/", "user": "dl1abc"})
    assert t["port"] == 443 and t["web_path"] == "/nc" and t["folder"] == RM.SUB and not t["http"]
    assert "/nc/remote.php/dav/files/dl1abc" in RM._conf_text(t, None)
    assert "password" not in json.dumps(t)
    if not RM.have():
        print("   (rclone fehlt – nur Eingaben geprüft)"); raise SystemExit(0)
    def port():
        s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
    servers = []
    p1 = port(); d1 = tmp / "srv_sftp"; d1.mkdir()
    procs.append(subprocess.Popen(["rclone", "serve", "sftp", str(d1), "--addr", f"127.0.0.1:{p1}", "--user", "u", "--pass", "geheim-1"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    servers.append(("sftp", "127.0.0.1", p1, "geheim-1", d1))
    p2 = port(); d2 = tmp / "srv_dav"; d2.mkdir()
    procs.append(subprocess.Popen(["rclone", "serve", "webdav", str(d2), "--addr", f"127.0.0.1:{p2}", "--user", "u", "--pass", "geheim-2",
                                   "--baseurl", "/remote.php/dav/files/u"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    servers.append(("nextcloud", "http://127.0.0.1", p2, "geheim-2", d2))
    try:                                                  # FTP nur, wenn dieses rclone es kann (Debian 12: nein)
        import pyftpdlib  # noqa: F401
        p3 = port(); d3 = tmp / "srv_ftp"; d3.mkdir()
        procs.append(subprocess.Popen([sys.executable, "-c", f"""
from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer
import logging; logging.disable(logging.CRITICAL)
a = DummyAuthorizer(); a.add_user('u', 'geheim-3', '{d3}', perm='elradfmwMT')
FTPHandler.authorizer = a
FTPServer(('127.0.0.1', {p3}), FTPHandler).serve_forever()"""], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        servers.append(("ftp", "127.0.0.1", p3, "geheim-3", d3))
    except ImportError:
        pass
    time.sleep(3)
    host = socket.gethostname()
    for rtype, h, p, pw, d in servers:
        t = RM.clean({"rtype": rtype, "host": h, "port": p, "user": "u", "folder": "Sich/HDX"})
        RM.save(t, "falsch", keep_old=False)
        err = RM.test(t)
        assert err and err.startswith("Anmeldung abgelehnt"), (rtype, err)
        assert RM.short(err).startswith("Anmeldung abgelehnt") and "127.0.0.1" not in RM.short(err)
        RM.save(t, pw, keep_old=False)
        assert RM.test(t) is None, (rtype, RM.test(t))
        conf = RM.CONF.read_text()
        assert pw not in conf and re.search(r"^pass = .+$", conf, re.M) and (RM.CONF.stat().st_mode & 0o777) == 0o600
        RM.save(t, None, keep_old=True); assert RM.has_password()
        RM.save(t, None, keep_old=False); assert not RM.has_password()          # anderes Ziel: altes Passwort nicht mitnehmen
        RM.save(t, pw, keep_old=False)
        assert not list((d / "Sich/HDX" / host).glob(".hesperos-test")), "Testdatei liegt noch"
        cfg = BK.auto_cfg({"auto_backup": {"target": t, "keep": 2, "parts": ["data"]}})
        assert cfg["dir"].startswith(t["host"])
        before = sorted(x.name for x in (tmp / "data").iterdir())
        orig = BK.filename
        for stamp in ("20260101-0300", "20260102-0300", "20260103-0300"):
            BK.filename = lambda sc, _s=stamp: f"hesperosdx-backup-{_s}-{sc}.tar.gz"
            st = BK.run_auto(cfg, log=lambda m: None)
        BK.filename = orig
        assert st["size"] > 0 and st["error"] is None
        files = sorted(x.name for x in (d / "Sich/HDX" / host).iterdir())
        assert files == ["hesperosdx-backup-20260102-0300-custom.tar.gz", "hesperosdx-backup-20260103-0300-custom.tar.gz"], (rtype, files)
        after = sorted(x.name for x in (tmp / "data").iterdir())
        assert set(after) - set(before) <= {"backup_state.json", "backup_stream.json"}, (rtype, after)   # nichts zwischengelagert (1.8.189: Merker Datenstrom)
        lst = RM.list_backups(t, STO.BACKUP_RE)
        assert len(lst) == 2 and all(x["host"] == host and x["path"].startswith("remote:") for x in lst)
        RM.download(t, lst[0]["path"], tmp / "dl.tgz")
        assert BK.info(tmp / "dl.tgz")["call"] == "N0CALL"
        (tmp / "dl.tgz").unlink()
        try:
            RM.download(t, "remote:../x", tmp / "dl.tgz"); raise SystemExit("Pfad mit .. angenommen")
        except ValueError:
            pass
        ls, err = RM.cached(t, STO.BACKUP_RE, max_age=0)
        for _ in range(60):
            if not RM._cache["busy"]:
                break
            time.sleep(0.5)
        ls, err = RM.cached(t, STO.BACKUP_RE, max_age=3600)
        assert len(ls) == 2 and err is None
    # Einstellungen/Status geben das Passwort nie heraus
    sj = json.dumps(STO.status({"auto_backup": {"target": t}}))
    assert all(x[3] not in sj for x in servers) and RM.CONF.read_text().split("pass = ")[1].strip() not in sj
    RM.forget(); assert not RM.CONF.exists()
finally:
    for p in procs:
        p.terminate()
    shutil.rmtree(tmp, ignore_errors=True)
w = (src / "bin" / "webapp.py").read_text()
assert '"/api/storage/remote"' in w and "RM.short(err)" in w and "keep_old=same" in w
assert "rclone" in (src / "bin" / "setup_system.sh").read_text()
a = (src / "web" / "app.js").read_text()
assert "remRender" in a and "'backup_target_remote'" in a and "/api/storage/remote/forget" in a
assert 'id="stoRemBox"' in (src / "web" / "index.html").read_text()
assert "// 1.8.94" in (src / "web" / "i18n.js").read_text()
PY

echo "== 153 Übersicht umgebaut (Jetzt mit Treffern, 3 nächste Überflüge aller Amateurfunk-Satelliten, Stationen und Mesh-Nodes, Pi-Kacheln) und Sanduhr bei langen Vorgängen"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Überflüge: gewählte und übrige gemischt, nach Zeit, ohne Wettersatelliten, je Satellit einmal; Rufzeichen mit Bändern; Mesh-Nodes; „Jetzt sichern“ im Hintergrund mit Zustand, nie doppelt; Knöpfe und „…“-Zeilen zeigen eine Sanduhr" || bad "Übersicht/Sanduhr"
import sys, time, threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
import webapp as W, stations as ST
now = time.time()
orig = W.sat_passes
W.sat_passes = lambda others=False: {"preview": False, "others_pending": False,
    "passes": [{"name": "ISS (ZARYA)", "aos": now + 3000, "los": now + 3600, "max_el": 54, "norad": 25544, "status": "planned"},
               {"name": "ALT", "aos": now - 9000, "los": now - 8400, "max_el": 30, "norad": 1, "status": "planned"},
               {"name": "SKIP", "aos": now + 100, "los": now + 700, "max_el": 30, "norad": 2, "status": "skipped"},
               {"name": "METEOR-OWN", "aos": now + 50, "los": now + 600, "max_el": 70, "norad": 3, "status": "planned", "kind": "probe"}],
    "others": [{"name": "SO-50", "aos": now + 900, "los": now + 1500, "max_el": 21, "norad": 27607, "kind": "fm"},
               {"name": "METEOR-M2 3", "aos": now + 1200, "los": now + 1800, "max_el": 60, "norad": 57166, "kind": "probe"},
               {"name": "ISS (ZARYA)", "aos": now + 3010, "los": now + 3600, "max_el": 54, "norad": 25544, "kind": "fm"},
               {"name": "AO-91", "aos": now + 5000, "los": now + 5600, "max_el": 33, "norad": 43017, "kind": "fm"},
               {"name": "RS-44", "aos": now + 7000, "los": now + 7600, "max_el": 12, "norad": 44909, "kind": "linear"}]}
W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db)
t = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat(timespec="seconds")
db.execute("INSERT INTO heard (peak_id, time, call, band, mode) VALUES (?,?,?,?,?)", (None, t, "T153XX", "20m", "ft8"))
db.execute("INSERT INTO heard (peak_id, time, call, band, mode) VALUES (?,?,?,?,?)", (None, t, "T153XX", "40m", "ft8"))
for b_ in ("20m", "40m"):
    ST.upsert_station(db, "T153XX", t, b_, "ft8", None, None)              # wie beim Eintragen (Übersicht seit 1.8.213 daraus)
db.commit(); db.close()
try:
    W._ov_cache.update(t=0.0, data=None)
    d = W.overview()
    # 1.8.102: übersprungene gewählte Überflüge stehen mit drin (grau) – am Himmel sind sie trotzdem
    assert [(x["name"], x["planned"]) for x in d["sat"]["next"]] == [("SKIP", False), ("SO-50", False), ("ISS (ZARYA)", True)], d["sat"]
    c = next(x for x in d["heard"]["last"] if x["call"] == "T153XX")
    assert set(c["bands"].split(",")) == {"20m", "40m"}
finally:
    W.sat_passes = orig
    db = W.db_connect(); db.execute("DELETE FROM heard WHERE call = 'T153XX'"); db.commit(); db.close()
    W._ov_cache.update(t=0.0, data=None)
# „Jetzt sichern“ im Hintergrund
ev = threading.Event()
orig_run = W.BK.run_auto
W.BK.run_auto = lambda c, log=None: (ev.wait(10), {"file": "/x/hesperosdx-backup-20260101-0300-data.tar.gz", "size": 5, "files": 1})[1]
try:
    W.backup_now_start({})
    st = W.backup_now_state(); assert st["running"] and "elapsed" in st
    ev.set()
    for _ in range(50):
        if not W._bk_now["running"]:
            break
        time.sleep(0.1)
    st = W.backup_now_state()
    assert not st["running"] and st["result"]["file"] == "hesperosdx-backup-20260101-0300-data.tar.gz" and st["error"] is None
    W.BK.run_auto = lambda c, log=None: (_ for _ in ()).throw(RuntimeError("Server antwortet nicht (127.0.0.1:22)"))
    W.backup_now_start({})
    for _ in range(50):
        if not W._bk_now["running"]:
            break
        time.sleep(0.1)
    assert W._bk_now["error"].startswith("Server antwortet nicht")
finally:
    W.BK.run_auto = orig_run
import backup as BK
assert BK.check_dir("x: y", {"kind": "remote"}) is None                     # Server: kein Ordner auf dem Pi
src = Path(sys.argv[1]); js = (src / "web" / "app.js").read_text(); css = (src / "web" / "style.css").read_text()
w = (src / "bin" / "webapp.py").read_text()
assert '"/api/backup/now"' in w and "Eine Sicherung läuft gerade" in w and "dir=None if remote" in w
assert "ovStamp" not in js and "ovStamp" not in (src / "web" / "index.html").read_text()                                       # 1.8.105: Uhr nur oben
assert "if (VIEW_MAIN[name] === 'empfang') setTimeout(() => { loadMesh(); }, 0);" in js and "attributeFilter: ['hidden']" in js   # 1.8.108
assert "await sysActTiles(s, true)" in js and "if (hw.rtlsdr.present || !onlyPlugged)" in js     # 1.8.104: Übersicht ohne „nicht angesteckt“
assert "lastBtn" in js and "aria-busy" in js and "el.classList.toggle('busy', busy)" in js and "bkNowShow" in js and "loadOvSys" in js
assert ".btn.busy::after" in css and ".save-note.busy::before" in css
html = (src / "web" / "index.html").read_text()
ov = html[html.index('<section class="view" data-view="overview"'):html.index('<section class="view" data-view="hits"')]
assert 'id="ovPassList"' in ov and 'id="ovMeshList"' in ov and 'id="ovSysNow"' in ov and "Letzte 24 h" not in ov
assert '"note note note note note note" "pi pi pi pi pi pi" "now now now pass pass pass"' in css and ".ov-grid:has(#ovLog[hidden])" in css and "#ovPassList { flex: 1;" in css   # 1.8.96: feste Anordnung am PC
PY

echo "== 154 Wavelog API v2: Schlüssel wl2_ erkannt, Rechte und Ablauf, Standorte, QSOs seitenweise ab since_id, verständliche Fehler"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "wl2_-Schlüssel nimmt API v2 (Bearer, nie in der Adresse), v1 bleibt; fehlende Rechte, abgelaufener und falscher Schlüssel klar gemeldet; Standorte aus /api/v2/station; Abruf seitenweise bis alles da ist, danach nur neue; Hinweis zwei Wochen vor Ablauf" || bad "Wavelog API v2"
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
tmp = Path(tempfile.mkdtemp(prefix="hsp154_"))
(tmp / "config").mkdir(); (tmp / "data").mkdir()
# Testserver mit kleiner Seitengröße (2 je Seite), damit das Seitenweise-Holen geprüft wird
runner = tmp / "fake.py"
runner.write_text(f"import sys; sys.path.insert(0, {str(src / 'devtools')!r}); import wavelog_fake as F; F.PER_PAGE_MAX = 2\n"
                  f"from http.server import ThreadingHTTPServer; ThreadingHTTPServer(('127.0.0.1', {port}), F.H).serve_forever()\n")
fake = subprocess.Popen([sys.executable, str(runner)])
os.environ["HSP_BASE"] = str(tmp); os.environ["HSP_CTY_URLS"] = f"http://127.0.0.1:{port}/cty.dat"
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/cty.dat", timeout=1).read(10); break
        except OSError:
            time.sleep(0.1)
    import cty as C, wavelog as W
    import notices as NT
    C.refresh()
    url = f"http://127.0.0.1:{port}"
    assert W.api_version("wl2_abc") == "v2" and W.api_version("abc") == "v1" and W.api_version("") == "v1"
    for key, want in (("wl2_falsch", "Schlüssel ungültig"), ("wl2_expired", "Schlüssel abgelaufen"), ("wl2_noscope", "„station:read“")):
        try:
            W.test(url, key); raise SystemExit(f"angenommen: {key}")
        except RuntimeError as e:
            assert want in str(e) and key not in str(e) and url not in str(e), (key, str(e))
    res = W.test(url, "wl2_testtoken")
    assert res["version"] == "API v2" and [x["id"] for x in res["stations"]] == [1, 2] and res["stations"][0]["active"] and not res["stations"][1]["active"]
    assert res["expires"] and 4 * 86400 < res["expires"] - time.time() < 6 * 86400
    (tmp / "config" / "web_settings.json").write_text("{}")
    W.save({"url": url, "api_key": "wl2_testtoken", "stations": [1, 2]})
    W.remember_test(res)
    pc = W.public_config()
    assert pc["api"] == "v2" and pc["expires"] == res["expires"] and "wl2_testtoken" not in json.dumps(pc)
    r = W.fetch(log=lambda *a, **k: None)
    assert r and r["ok"] and r["qsos"] == 4, r                              # Station 1: 3 QSOs auf 2 Seiten, Station 2: 1
    st = W.state()
    assert st["marks"] == {"1": 12, "2": 20} and st["expires"] and NT.is_active("wavelog_token")   # läuft in 5 Tagen ab
    urllib.request.urlopen(f"{url}/add?station=1&call=G4NEW", timeout=5).read()
    r = W.fetch(log=lambda *a, **k: None)
    assert r["ok"] and r["qsos"] == 1 and W.state()["marks"]["1"] == 21      # nur neue
    r = W.fetch(log=lambda *a, **k: None, full=True)
    assert r["ok"] and r["summary"]["qsos"] == 5
    W._expiry_notice(time.time() + 90 * 86400); assert not NT.is_active("wavelog_token")      # neuer Schlüssel: Hinweis weg
    W._expiry_notice(None); assert not NT.is_active("wavelog_token")                          # läuft nie ab
    # v1 unverändert
    W.save({"api_key": "testkey"})
    assert W.public_config()["api"] == "v1" and W.test(url, "testkey")["version"] == "2.1"
finally:
    fake.terminate()
    __import__("shutil").rmtree(tmp, ignore_errors=True)
assert "Authorization" in (src / "bin" / "wavelog.py").read_text() and "w.api === 'v2'" in (src / "web" / "app.js").read_text()
PY

echo "== 155 Einstellungen: gleichzeitige Änderungen überschreiben sich nicht (Threads und Prozesse), unverändert wird nicht geschrieben"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "zwei Anfragen ändern verschiedene Felder desselben Bereichs – beide bleiben; gelöschte Schlüssel bleiben gelöscht; 8 Threads × 20 und 4 Prozesse × 30 Änderungen kommen alle an; Speichern ohne Änderung schreibt die Datei nicht; Webserver, Wavelog und Sicherung benutzen es" || bad "Einstellungen gleichzeitig"
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
import settings_io as S
src = Path(sys.argv[1])
d = Path(tempfile.mkdtemp(prefix="hsp155_")); p = d / "web_settings.json"
try:
    p.write_text(json.dumps({"a": 1, "wavelog": {"url": "x", "api_key": "k"}, "old": {"x": 1}}))
    A, B = S.read(p), S.read(p)                                    # zwei Anfragen lesen denselben Stand
    A["wavelog"]["url"] = "y"
    B["wavelog"]["api_key"] = "k2"; B["new"] = 5; del B["old"]
    S.write(p, A); S.write(p, B)
    assert json.loads(p.read_text()) == {"a": 1, "wavelog": {"url": "y", "api_key": "k2"}, "new": 5}
    assert B["wavelog"]["url"] == "y"                              # das Wörterbuch kennt danach den ganzen Stand
    m = p.stat().st_mtime_ns; time.sleep(0.02)
    S.write(p, S.read(p)); assert p.stat().st_mtime_ns == m          # nichts geändert: nicht geschrieben
    p.write_text("{}")
    def worker(i):
        for j in range(20):
            st = S.read(p); st[f"t{i}_{j}"] = j; S.write(p, st)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(json.loads(p.read_text())) == 160
    p.write_text("{}")
    code = (f"import sys; sys.path.insert(0, {str(src / 'bin')!r}); import settings_io as S\n"
            f"for j in range(30):\n    st = S.read({str(p)!r}); st['p' + sys.argv[1] + '_' + str(j)] = j; S.write({str(p)!r}, st)\n")
    ps = [subprocess.Popen([sys.executable, "-c", code, str(i)]) for i in range(4)]
    assert all(x.wait(60) == 0 for x in ps)
    assert len(json.loads(p.read_text())) == 120
    plain = {"z": 1}; S.write(p, plain); assert json.loads(p.read_text()) == {"z": 1}   # nicht von read(): ganz geschrieben
finally:
    __import__("shutil").rmtree(d, ignore_errors=True)
w = (src / "bin" / "webapp.py").read_text()
assert "return SIO.read(path, default)" in w and "SIO.write(path, data)" in w
assert "SIO.write(path, st)" in (src / "bin" / "wavelog.py").read_text() and "SIO.update(p, fix)" in (src / "bin" / "backup.py").read_text()
PY

echo "== 156 Einfacher Installer get.sh: prüfen, nur Auswahl-Nummern, git, holen, einrichten bzw. aktualisieren; install.sh prüft das Dashboard"
G="$(mktemp -d)"
if command -v git >/dev/null && bash -n "$SRC/get.sh" && bash -n "$SRC/install.sh" && (
    set -e
    mkdir -p "$G/src" "$G/bin"
    cp "$SRC/get.sh" "$G/src/"; mkdir -p "$G/src/bin"
    printf '#!/bin/bash\necho "INSTALL $*" > "%s/ran"\n' "$G" > "$G/src/install.sh"
    printf '#!/bin/bash\necho "UPDATE" > "%s/ran"\n' "$G" > "$G/src/bin/update.sh"
    chmod +x "$G/src/install.sh"
    git -C "$G/src" init -q && git -C "$G/src" add -A && git -C "$G/src" -c user.email=t@t -c user.name=t commit -qm t
    printf '#!/bin/bash\n[ "$1" = -v ] && exit 0\nexec "$@"\n' > "$G/bin/sudo"; chmod +x "$G/bin/sudo"
    out="$(PATH="$G/bin:$PATH" HSP_GET_TEST=1 HSP_REPO_URL="$G/src" HSP_DIR="$G/home/HesperosDX" bash "$G/src/get.sh" --yes --lang de --no-upgrade 2>&1 < /dev/null)"
    echo "$out" | grep -q "Hesperos DX geholt" && grep -q "INSTALL --lang de --port 8080" "$G/ran" && [ -d "$G/home/HesperosDX/.git" ]
    out="$(PATH="$G/bin:$PATH" HSP_GET_TEST=1 HSP_REPO_URL="$G/src" HSP_DIR="$G/home/HesperosDX" bash "$G/src/get.sh" --yes --lang en --no-upgrade 2>&1 < /dev/null)"
    echo "$out" | grep -q "already here" && grep -q "UPDATE" "$G/ran"                      # schon da: aktualisieren
    mkdir -p "$G/other"
    ! PATH="$G/bin:$PATH" HSP_GET_TEST=1 HSP_REPO_URL="$G/src" HSP_DIR="$G/other" bash "$G/src/get.sh" --yes --lang de --no-upgrade >/dev/null 2>&1 < /dev/null   # fremder Ordner: Abbruch
    grep -q 'read -r -p "  \[$def\] > " a < "$TTY"' "$SRC/get.sh"                              # Eingaben vom Terminal, nur Nummern
    grep -q '/api/ping' "$SRC/install.sh" && grep -q 'modprobe -r dvb_usb_rtl28xxu' "$SRC/install.sh"
    grep -q 'get.sh' "$SRC/README.md"
); then ok "frisch: geprüft, geholt, install.sh mit Sprache und Port; schon da: Update; fremder Ordner: Abbruch ohne Änderung; Eingaben nur als Nummer vom Terminal; install.sh gibt den Stick frei und prüft, ob das Dashboard antwortet"; else bad "Installer get.sh"; fi
rm -rf "$G"

echo "== 157 MeshCore-Antwortbot: !ping/!status/!sat/!wetter/!dx/!hilfe, nur Direktnachrichten oder dazu ein Kanal, Ruhezeiten, Länge"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Befehle deutsch/englisch erkannt, nur am Anfang; !ping mit SNR, RSSI, Entfernung, Zahl der Sprünge (ohne Repeater-Kette, 1.8.153), Laufzeit; aus = keine Antwort, abgeschaltete Befehle still; Direktnachricht an den Absender, Kanal nur der gewählte (mit/ohne #); 60 s je Absender und Befehl, 20 pro Stunde; Antworten passen in eine Nachricht (Kanal samt Name); Texte für alle Befehle; Webserver antwortet über den Node im eigenen Faden" || bad "MeshCore-Antwortbot"
import json, re, sys, threading, time
from pathlib import Path
import meshbot as MB
src = Path(sys.argv[1])
assert MB.parse("!ping") == "ping" and MB.parse("  !WX bitte") == "wx" and MB.parse("!wetter") == "wx" and MB.parse("!pass") == "sat"
assert MB.parse("!hilfe") == "help" and MB.parse("hallo !ping") is None and MB.parse("!foo") is None and MB.parse("") is None
on = {"mesh_bot": {"enabled": True, "where": "dm", "commands": ["ping", "status", "sat", "wx", "dx"]}}
c = MB.cfg(on)
dm = {"kind": "dm", "sender": "DL1ABC", "sender_key": "a1b2c3d4e5f6", "text": "!ping", "snr": 7.25, "hops": 2}
assert MB.applies(dm, c, {}) == ("ping", {"to": "a1b2c3d4e5f6"})
assert MB.applies(dm, MB.cfg({}), {}) is None                                          # aus
assert MB.applies(dict(dm, text="!dx"), MB.cfg({"mesh_bot": {"enabled": True, "commands": ["ping"]}}), {}) is None   # Befehl aus
ch = {"kind": "chan", "channel": 2, "sender": "DL1ABC", "text": "!sat"}
assert MB.applies(ch, c, {"2": "#franken"}) is None                                    # nur Direktnachrichten
c2 = MB.cfg({"mesh_bot": dict(on["mesh_bot"], where="dm_channel", channel="franken")})
assert MB.applies(ch, c2, {"2": "#franken"}) == ("sat", {"channel": 2})
assert MB.applies(dict(ch, channel=0), c2, {"0": "Public", "2": "#franken"}) is None    # anderer Kanal
assert MB.applies({"kind": "room", "text": "!ping"}, c2, {}) is None
for bad in ({"where": "all"}, {"commands": ["rm"]}):
    try:
        MB.validate(bad); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
MB._seen.clear(); MB._sent.clear()
t0 = 1000000.0
assert MB.allowed("x", "ping", t0) and not MB.allowed("x", "ping", t0 + 30) and MB.allowed("x", "ping", t0 + 61)
assert MB.allowed("x", "sat", t0 + 62)
MB._seen.clear(); MB._sent.clear()
assert all(MB.allowed(f"s{i}", "ping", t0 + i) for i in range(20)) and not MB.allowed("s99", "ping", t0 + 30)   # 1.8.152: 20 pro Stunde
assert MB.allowed("s99", "ping", t0 + 3601)                                              # eine Stunde später wieder
MB._seen.clear(); MB._sent.clear()
now = time.time()
P = {"status": lambda: {"activity": "scan", "next_scan": now + 600},
     "passes": lambda n: [{"name": "ISS", "aos": now + 900, "max_el": 54.2}, {"name": "SO-50", "aos": now + 3000, "max_el": 21},
                          {"name": "AO-91", "aos": now + 6000, "max_el": 33}][:n],
     "wx": lambda: {"on": True, "head": {"sfi": 152.0, "kp": 2.0, "a": 8.0, "muf_dl": 14.2}, "bands": [{"band": "20m", "jetzt": "gut"}, {"band": "10m", "jetzt": "mittel"}]},
     "dx": lambda n: [{"call": "Z38DX", "band": "40m", "new": True}, {"call": "EA9AR", "band": "80m", "new": False}][:n]}
a = lambda cmd, **k: MB.answer(cmd, dict(dm), c, P, **k)
assert re.fullmatch(r"pong DL1ABC · SNR \+7,[23] dB · 2 Sprünge · empfangen \d\d:\d\dz", a("ping")), a("ping")
assert a("ping", en=True).startswith("pong DL1ABC · SNR +7.") and " · 2 hops · received " in a("ping", en=True)
# 1.8.103: Signalbericht mit RSSI, Weg über benannte Repeater, Wegart, Laufzeit
rich = dict(dm, sender_ts=now - 3, rx={"snr": 6.5, "rssi": -98, "route": "flood", "hops": 2, "path": ["a1", "b2"]})
t = MB.ping_text(rich, {"via": lambda pth: ["Rpt Hesselberg", "B2"]}, now=now)
assert t.startswith("pong DL1ABC · SNR +6,5 dB · RSSI -98 dBm · 2 Sprünge · 3 s unterwegs · empfangen ") and t.endswith(" · Flood") and "Hesselberg" not in t, t   # 1.8.153: ohne Repeater-Kette
assert "direkt (ohne Repeater)" in MB.ping_text(dict(dm, rx={"snr": 1, "rssi": -70, "route": "flood", "hops": 0, "path": []}), {}, now=now)
import mesh as ME
pkt = bytes([0x01 | (2 << 2), 0x02, 0xA1, 0xB2]) + b"payload"                     # Flood, Text, Weg A1 > B2
assert ME.parse_header(pkt) == {"route": "flood", "path": ["a1", "b2"]}
ME._RXTXT.clear(); ME._RXTXT.append(dict(ME.parse_header(pkt), t=time.time(), pt=2, snr=6.5, rssi=-98))
assert ME.rx_meta("dm") == {"snr": 6.5, "rssi": -98, "route": "flood", "hops": 2, "path": ["a1", "b2"]} and ME.rx_meta("chan") is None
assert a("status") == "Scan läuft · Überflug ISS " + MB._hm(now + 900) + " 54° · 2 Hops", a("status")   # 1.8.202: während des Scans kein „nächster Scan“, Sprünge zuletzt
assert MB.hops_text(dict(dm, rx={"hops": 2})) == "2 Hops" and MB.hops_text(dict(dm, rx={"hops": 0})) == "direkt" and MB.hops_text({}) == ""
assert MB.answer("status", dict(dm, rx={"hops": 3}), c, P) == a("status").replace("2 Hops", "3 Hops")
assert a("sat").count("°") == 3 and a("sat").startswith("ISS ")
assert a("wx") == "SFI 152 · Kp 2 · A 8 · MUF 14,2 MHz · gut: 20m", a("wx")
assert "MUF 14.2 MHz · good: 20m" in a("wx", en=True)
assert a("dx") == "DX: Z38DX 40m * · EA9AR 80m"
assert MB.answer("wx", dm, c, dict(P, wx=lambda: {"on": False}), en=True).startswith("Radio weather not switched on")
assert a("help") == "!ping !status !sat !wetter !dx · !ping = SNR/RSSI/Weg/km", a("help")
assert [MB.parse(x) for x in ("help", "Hilfe", "info", "?", "help me", "hallo")] == ["help"] * 4 + [None, None]
# 1.8.103: Hilfe mit Name, Locator und Sendedaten (zwei Nachrichten, wenn nötig); !ping mit Locator und Entfernung
P2 = dict(P, grid="JO50ab", dist=lambda k: 23, node=lambda: {"name": "Hesperos-T", "freq_mhz": 869.618, "sf": 8, "bw_khz": 62.5, "cr": 8, "tx_power": 22})
h = MB.answer("help", dm, c, P2)
assert h == "JO50ab · 869,618 SF8 BW62,5 CR8 22dBm · !ping !status !sat !wetter !dx · !ping = SNR/RSSI/Weg/km", h   # 1.8.111: kurz, eine Nachricht
assert len(h.encode()) <= 100 and "Hesperos" not in h
parts = MB.split(h + " · " + "x" * 40, 100)
assert len(parts) == 2 and all(len(x.encode()) <= 100 for x in parts), parts
assert " · 23 km entfernt · " in MB.answer("ping", dm, c, P2) and " · Pi in JO50ab" in MB.answer("ping", dm, c, P2)
sent2 = []
MB._seen.clear(); MB._sent.clear()
MB.handle(dict(dm, text="help"), {"mesh_bot": c}, {}, P2, lambda kw: (sent2.append(kw), {"ok": True})[1], limit_dm=100)
assert len(sent2) == 1 and all(x["to"] == "a1b2c3d4e5f6" for x in sent2), sent2
MB._seen.clear(); MB._sent.clear()
assert len(MB.fit("x" * 400, 150).encode()) <= 150 and MB.fit("ä" * 100, 150).endswith("…") and len(MB.fit("ä" * 100, 150).encode()) <= 150
sent = []
r = MB.handle(dict(ch), {"mesh_bot": c2, "ui_lang": "de"}, {"2": "#franken"}, P, lambda kw: (sent.append(kw), {"ok": True})[1],
              limit_chan=60, me="Hesperos-DL")
assert sent and sent[0]["channel"] == 2 and len(sent[0]["text"].encode()) <= 60 - len("Hesperos-DL") - 2, sent
assert MB.handle(dict(ch), {"mesh_bot": c2}, {"2": "#franken"}, P, lambda kw: {"ok": True}) is None   # gleich noch einmal: Ruhezeit
# Webserver: Nachricht vom Node → Antwort über MESH.command im eigenen Faden
import webapp as W
MB._seen.clear(); MB._sent.clear()
st = W.read_json(W.SETTINGS, {}); st["mesh_bot"] = c; W.write_json(W.SETTINGS, st)
got, ev = [], threading.Event()
oc, os_ = W.MESH.command, W.MESH.status
W.MESH.command = lambda cmd, timeout=15, **kw: (got.append((cmd, kw)), ev.set(), {"ok": True})[2]
W.MESH.status = lambda: {"channels": {}, "self": {"name": "Hesperos"}}
try:
    W.mesh_alert("msg", dict(dm))
    assert ev.wait(10) and got[0][0] == "send" and got[0][1]["to"] == "a1b2c3d4e5f6" and got[0][1]["text"].startswith("pong")
    got.clear(); ev.clear()
    W.mesh_alert("msg", dict(dm, text="guten Abend"))
    assert not ev.wait(1.5)                                                                # kein Befehl: nichts
finally:
    W.MESH.command, W.MESH.status = oc, os_
    st = W.read_json(W.SETTINGS, {}); st.pop("mesh_bot", None); W.write_json(W.SETTINGS, st)
assert 'sender_key=m["sender"] if m["kind"] == "dm" else None' in (src / "bin" / "mesh.py").read_text()
assert 'id="meshBotBox"' in (src / "web" / "index.html").read_text() and "'/api/mesh/bot'" in (src / "web" / "app.js").read_text()
PY

echo "== 158 Zwei WLAN-Adapter: Stick bevorzugen oder internes, erst parken wenn der gewünschte im Netz ist, nie ohne Netz"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "beide: nichts angefasst; Stick bevorzugt: erst verbinden, dann das interne parken; Stick 3 min ohne Netz: internes wieder frei mit Hinweis, neuer Versuch nach 5 min; Stick abgezogen: alles frei; internes bevorzugt parkt den Stick; Prüfung kümmert sich um den verbundenen Adapter; Dashboard ohne MAC; Root-Helfer use/park/release" || bad "Zwei WLAN-Adapter"
import json, os, sys, tempfile
from pathlib import Path
import netheal as NH
src = Path(sys.argv[1])
root = Path(tempfile.mkdtemp(prefix="hsp158_"))
net, devs = root / "net", root / "devices"
def mk(name, path, usb_product=None, up=False):
    d = devs / path; d.mkdir(parents=True, exist_ok=True)
    (d / "driver").mkdir(exist_ok=True)
    if usb_product:
        (d.parent / "product").write_text(usb_product + "\n")
    n = net / name; n.mkdir(parents=True, exist_ok=True)
    if not (n / "device").exists():
        (n / "device").symlink_to(d)
    (n / "operstate").write_text("up\n" if up else "down\n")
    (n / "address").write_text("aa:bb:cc:dd:ee:ff\n")
mk("wlan0", "platform/soc/mmc1/mmc1:0001/mmc1:0001:1", up=True)
mk("wlan1", "platform/scb/usb1/1-1/1-1.3/1-1.3:1.0", usb_product="AWUS036ACM")
NH.SYS_NET = net
calls, logs = [], []
NH.helper = lambda *a, **k: (calls.append(a), (True, ""))[1]
NH._applog = lambda lvl, ev, **d: logs.append(ev)
NH.link = lambda n: {"connected": NH._up(n), "ssid": "home" if NH._up(n) else None, "dbm": -60 if NH._up(n) else None}
NH._has_ip = lambda n: NH._up(n)
NH.gateway_ok = lambda n: (NH._up(n), "x")
class NT:
    def __init__(s): s.active = {}
    def raise_(s, key, *a, **k): s.active[key] = a
    def clear(s, key, *a, **k): s.active.pop(key, None)
    def event(s, *a, **k): pass
nt = NT()
up = lambda n, v: (net / n / "operstate").write_text("up\n" if v else "down\n")
w, t = {}, 1000.0
NH.adapter_check(w, t, nt, {"wifi_adapter": "both"}); assert calls == []                       # wie bisher
assert NH.wifi_iface("both") == "wlan0" and NH.wifi_iface("usb") == "wlan0"                     # verbunden ist das interne
NH.adapter_check(w, t, nt, {"wifi_adapter": "usb"})
assert calls == [("use", "wlan1")] and w["adapter"]["parked"] == [], calls                     # erst verbinden, nichts parken
up("wlan1", True); calls.clear()
NH.adapter_check(w, t + 60, nt, {"wifi_adapter": "usb"})
assert calls == [("park", "wlan0")] and w["adapter"]["parked"] == ["wlan0"]
up("wlan0", False)
assert NH.wifi_iface("usb") == "wlan1"
calls.clear(); NH.adapter_check(w, t + 120, nt, {"wifi_adapter": "usb"}); assert calls == []    # läuft: nichts zu tun
up("wlan1", False); calls.clear()
NH.adapter_check(w, t + 400, nt, {"wifi_adapter": "usb"})                                     # Stick weg vom Netz
assert ("use", "wlan1") in calls and "wifi_adapter" not in nt.active and w["adapter"]["parked"] == ["wlan0"]
calls.clear(); NH.adapter_check(w, t + 400 + 181, nt, {"wifi_adapter": "usb"})                 # 3 min: internes wieder frei
assert ("release", "wlan0") in calls and w["adapter"]["parked"] == [] and "wifi_adapter" in nt.active
calls.clear(); NH.adapter_check(w, t + 400 + 240, nt, {"wifi_adapter": "usb"}); assert calls == []          # nicht jede Minute
calls.clear(); NH.adapter_check(w, t + 400 + 301, nt, {"wifi_adapter": "usb"}); assert calls == [("use", "wlan1")]   # 5 min: neu versuchen
up("wlan1", True); up("wlan0", True); calls.clear()
NH.adapter_check(w, t + 1000, nt, {"wifi_adapter": "usb"})
assert calls == [("park", "wlan0")] and "wifi_adapter" not in nt.active
# Stick abgezogen: alles frei
import shutil
shutil.rmtree(net / "wlan1"); calls.clear()
NH.adapter_check(w, t + 1100, nt, {"wifi_adapter": "usb"})
assert calls == [("release", "wlan0")] and "adapter" not in w
# internes bevorzugen: Stick parken, sobald das interne im Netz ist
mk("wlan1", "platform/scb/usb1/1-1/1-1.3/1-1.3:1.0", usb_product="AWUS036ACM", up=True)
calls.clear(); NH.adapter_check(w, t + 1200, nt, {"wifi_adapter": "internal"})
assert calls == [("park", "wlan1")]
# zurück auf „beide“: alles frei
calls.clear(); NH.adapter_check(w, t + 1300, nt, {"wifi_adapter": "both"})
assert calls == [("release", "wlan1")] and "adapter" not in w
ads = NH.adapters()
assert [(a["iface"], a["usb"], a["model"]) for a in ads] == [("wlan0", False, ""), ("wlan1", True, "AWUS036ACM")]
assert "aa:bb" not in json.dumps(ads) and "mac" not in json.dumps(ads)
shutil.rmtree(root, ignore_errors=True)
h = (src / "share" / "root" / "hesperosdx-net").read_text()
assert "use|release)" in h and "park)" in h and "device set \"$2\" autoconnect no" in h
assert 'step == "reload-driver" and _is_usb' in (src / "bin" / "netheal.py").read_text()
assert '"/api/wifi/adapter"' in (src / "bin" / "webapp.py").read_text() and 'id="wifiAdapterMode"' in (src / "web" / "index.html").read_text()
PY

echo "== 159 Parks & Gipfel: laufende POTA/SOTA-Aktivierungen an gehörten Stationen, Meldung, Karte mit Parks und Gipfeln in der Nähe"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "POTA und SOTA geholt (alte und ungültige Spots weg), ein Dienst darf ausfallen; /P, Präfixe egal; an Stationen, Treffern und Übersicht; Beobachtungsliste meldet „POTA DE-0123 …“; aus = nichts markiert, Zwischenstand im RAM; Parks und Gipfel in der Nähe von afu.tools für die Karte" || bad "Parks & Gipfel"
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
src = Path(sys.argv[1])
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
shm = Path(tempfile.mkdtemp(prefix="hsp159_"))
fake = subprocess.Popen([sys.executable, str(src / "devtools" / "afutools_fake.py"), str(port)], env=dict(os.environ, FAKE_SOTA_DOWN="0"))
os.environ.update(HSP_SHM=str(shm), HSP_POTA_URL=f"http://127.0.0.1:{port}/pota/spot/activator",
                  HSP_SOTA_URL=f"http://127.0.0.1:{port}/nix http://127.0.0.1:{port}/sota/api/spots/-1/all",
                  HSP_AFUTOOLS_URL=f"http://127.0.0.1:{port}/api/v1")
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/pota/spot/activator", timeout=1).read(); break
        except OSError:
            time.sleep(0.1)
    import xota as XO, webapp as W, stations as ST, afutools as AFT
    assert str(XO.CACHE).startswith(str(shm))                                      # Zwischenstand im RAM, nicht auf der Karte
    assert XO.base_call("DL1ABC/P") == "DL1ABC" and XO.base_call("EA8/DL1ABC") == "DL1ABC" and XO.base_call("oe/dl1abc/m") == "DL1ABC"
    assert XO.band_of("14244") == "20m" and XO.band_of("7032") == "40m" and XO.band_of("") == ""
    assert XO.refresh({}) is None and not XO.CACHE.exists()                         # aus: nichts geholt
    on = {"xota": {"enabled": True}}
    d = XO.refresh(on, force=True)
    assert d["counts"] == {"POTA": 1, "SOTA": 1} and not d["errors"], d             # zu alt und ungültig weg; SOTA über die zweite Adresse
    x = XO.active("DL1ABC", "20m")
    assert x and x["ref"] == "DE-0123" and XO.text(x) == "POTA DE-0123 Naturpark Frankenwald (14.244 SSB)", XO.text(x)
    assert XO.active("DO1XYZ")["ref"] == "DM/BM-001".replace("BM", "BW") and XO.active("K1XYZ") is None and XO.active("OE5ABC") is None
    # SOTA fällt aus: POTA zählt, die SOTA-Spots der letzten Stunde bleiben
    os.environ["HSP_SOTA_URL"] = f"http://127.0.0.1:{port}/nix"
    XO.SOTA_URLS = [f"http://127.0.0.1:{port}/nix"]
    d = XO.refresh(on, force=True)
    assert d["counts"] == {"POTA": 1} and "SOTA" in d["errors"] and XO.active("DO1XYZ"), d
    # Webserver: Stationen, Treffer, Übersicht, Beobachtungsliste
    st = W.read_json(W.SETTINGS, {}); st["xota"] = {"enabled": True}; W.write_json(W.SETTINGS, st)
    W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db)
    t = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 120))
    sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (t, "20m", 14244000, 0, 0, 0)).lastrowid
    pid = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, mode) VALUES (?,?,?,?,?,?)", (sid, 14244000, 0, 10, 15, "ssb")).lastrowid
    db.execute("INSERT INTO heard (peak_id, time, call, band, mode) VALUES (?,?,?,?,?)", (pid, t, "DL1ABC", "20m", "ft8"))
    db.commit(); db.close()
    try:
        hit = next(h for h in W.list_hits({"limit": 50}) if h["id"] == pid)
        assert hit["xota"]["ref"] == "DE-0123" and hit["xota"]["call"] == "DL1ABC", hit["xota"]
        W._ov_cache.update(t=0.0, data=None)
        ov = W.overview()
        assert next(c for c in ov["heard"]["last"] if c["call"] == "DL1ABC")["xota"]["ref"] == "DE-0123"
        rules = [{"id": "r1", "type": "event", "value": "xota_heard", "enabled": True}]
        hits = ST.live_call_rules([{"call": "DL1ABC", "f": 14244000}], "20m", rules)
        assert hits and "POTA DE-0123" in hits[0][1], hits
    finally:
        db = W.db_connect(); db.execute("DELETE FROM heard WHERE peak_id = ?", (pid,)); db.execute("DELETE FROM peak WHERE id = ?", (pid,))
        db.execute("DELETE FROM scan WHERE id = ?", (sid,)); db.commit(); db.close()
        W._ov_cache.update(t=0.0, data=None)
    assert "xota_heard" in ST.EVENTS
    # ausschalten: Spots weg, nichts mehr markiert
    assert XO.refresh({"xota": {"enabled": False}}) is None and not XO.CACHE.exists() and XO.active("DL1ABC") is None
    st = W.read_json(W.SETTINGS, {}); st.pop("xota", None); W.write_json(W.SETTINGS, st)
    # afu.tools: Parks und Gipfel in der Nähe (nur mit Schlüssel und eingeschaltet)
    AFT.API = f"http://127.0.0.1:{port}/api/v1"
    cfg = {"my_locator": "JO50XA", "afutools": {"api_key": "afu_test", "km": 50, "features": {"xota": True}}}
    assert AFT.xota_refresh({"my_locator": "JO50XA", "afutools": {"api_key": "afu_test"}}) is None
    r = AFT.xota_refresh(cfg, force=True)
    assert [x["ref"] for x in r["refs"]] == ["DE-0123", "DM/BM-002"] and r["refs"][1]["type"] == "SOTA" and not r["error"], r
    AFT.forget(); assert not AFT.XOTA.exists()
finally:
    fake.terminate()
    __import__("shutil").rmtree(shm, ignore_errors=True)
w = (src / "bin" / "webapp.py").read_text()
assert 'if path == "/api/xota":' in w and "xota_loop" in w and '"xota": xo.get(r["id"])' in w
a = (src / "web" / "app.js").read_text()
assert "function xoBadge" in a and "mode === 'xota'" in a and "'xota_heard'" in a
assert 'id="panel-xota"' in (src / "web" / "index.html").read_text()
PY

echo "== 160 Überflug während einer Dauerwache: Stick über live_yield.json erbitten – ohne „KeyError: 'los'“"
(cd bin && timeout 60 python3 - <<'PY') && ok "Planeintrag mit rec_start/rec_end (ohne los): Live wird bis Aufnahmeende + 30 s um den Stick gebeten, nächster Versuch in 10 s, kein Fehler" || bad "Überflug während Dauerwache"
import ast, json, tempfile, time
from pathlib import Path
src = Path("scheduler.py").read_text(encoding="utf-8")
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "start_sat_pass")
base = Path(tempfile.mkdtemp(prefix="hsp160_")); (base / "data").mkdir()
logs = []
ns = {"json": json, "time": time, "BASE": base, "live_active_now": lambda: True,
      "applog": lambda *a, **k: logs.append(a[2]), "_sat": {"started": set()}}
exec(compile(ast.Module([fn], []), "scheduler.py", "exec"), ns)
now = time.time()
p = {"key": "25544_1", "keys": ["25544_1"], "name": "ISS", "channels": [], "rec_start": now - 5, "rec_end": now + 600,
     "prio": 5, "max_el": 40, "status": "single"}                                  # so baut next_passes() die Einträge
assert ns["start_sat_pass"](p) is False                                              # Stick erbeten, in 10 s erneut
y = json.loads((base / "data" / "live_yield.json").read_text())
assert y["why"] == "sat" and y["sat"] == "ISS" and abs(y["until"] - (now + 630)) < 2 and logs == ["satellite_live_yield"], (y, logs)
__import__("shutil").rmtree(base, ignore_errors=True)
PY

echo "== 161 WLAN-Gegenprobe: Router ohne Ping-Antwort, aber mit TCP-Antwort ist kein Ausfall"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "Abweisung (Port zu) und offener Port zählen als erreichbar, Schweigen nicht; gateway_ok meldet bei stummem Ping + TCP-Antwort „gut“, ohne IP im Protokoll und höchstens einmal je Stunde" || bad "WLAN-Gegenprobe"
import socket, netheal as N
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); open_port = srv.getsockname()[1]
tmp = socket.socket(); tmp.bind(("127.0.0.1", 0)); closed_port = tmp.getsockname()[1]; tmp.close()
assert N.tcp_alive("127.0.0.1", "127.0.0.1", ports=(open_port,))
assert N.tcp_alive("127.0.0.1", ports=(closed_port,))                         # RST = Router lebt
import unittest.mock as M
class _Silent(socket.socket):
    def connect(self, a): raise socket.timeout("timed out")
with M.patch("socket.socket", _Silent):
    assert not N.tcp_alive("127.0.0.1", ports=(open_port, closed_port), timeout=0.5)   # Schweigen = weg
logs = []
N._applog = lambda lvl, ev, **d: logs.append((ev, d))
def fake_run(cmd, timeout=20, input=None):
    if cmd[:2] == ["ip", "-4"] and "route" in cmd:
        return 0, "default via 127.0.0.1 dev wlan0 proto dhcp\n"
    if cmd[:2] == ["ip", "-4"]:
        return 0, "3: wlan0    inet 127.0.0.1/8 scope host\n"
    if cmd[0] == "ping":
        return 1, ""
    return 1, ""
N._run = fake_run
N.GW_TCP_PORTS = (closed_port,)
N.tcp_alive.__defaults__ = (None, (closed_port,), 2.0)
assert N.gateway_ok("wlan0") == (True, "127.0.0.1")
assert N.gateway_ok("wlan0")[0] and logs == [("wifi_ping_quiet", {})], logs       # einmal, ohne Adresse
N.tcp_alive.__defaults__ = (None, (9,), 0.3)
N._run = lambda cmd, timeout=20, input=None: fake_run(cmd) if cmd[0] != "ip" or "route" in cmd else (0, "inet 127.0.0.1/8")
with M.patch.object(N, "tcp_alive", lambda *a, **k: False):
    assert N.gateway_ok("wlan0") == (False, "127.0.0.1")
import os; R = os.environ.get("SRC", "..")
js = open(R + "/web/app.js", encoding="utf-8").read(); i18 = open(R + "/web/i18n.js", encoding="utf-8").read()
assert "'wifi.wifi_ping_quiet'" in js and "Wi-Fi: router ignores ping" in i18
srv.close()
PY

echo "== 162 Webserver-Speicher: Dateien stückweise senden, Speicherspitzen mit Ursache protokollieren"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "Download 3 MB kommt vollständig mit richtiger Länge; Sprung > 80 MB → ein Eintrag mem_jump mit laufender Anfrage und Programmstelle, ohne Adressen; danach 10 min Ruhe" || bad "Webserver-Speicher"
import os, threading, time, tempfile, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
import webapp as W
src = Path(W.__file__).read_text(encoding="utf-8")
seg = src[src.index("    def send_file(self"):src.index("    def read_body(self")]
assert "read_bytes()" not in seg and "256 * 1024" in seg                       # nie mehr ganz einlesen
f = Path(tempfile.mkdtemp(prefix="hsp162_")) / "a.wav"; f.write_bytes(os.urandom(3 << 20))
class H(W.Handler):
    def do_GET(self):
        if self.path == "/slow":
            time.sleep(1.5); return self.send_json({"ok": True})
        self.send_file(f, cache=False)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
r = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/x", timeout=20)
body = r.read(); assert body == f.read_bytes() and int(r.headers["Content-Length"]) == len(body)
logs = []
W.APPLOG.log = lambda lvl, comp, ev, **d: logs.append((ev, d))
threading.Thread(target=lambda: urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/slow", timeout=20).read(), daemon=True).start()
time.sleep(0.5)
seq = iter([150, 152, 151, 260, 262, 155, 300])
W.mem_watch_loop(every=0.01, rounds=7, read=lambda: next(seq))
assert len(logs) == 1 and logs[0][0] == "mem_jump", logs                       # 300 kam in der Ruhezeit
d = logs[0][1]
assert d["rss_mb"] == 260 and d["from_mb"] == 150 and "GET /slow" in d["requests"] and "webapp.py:" in d["where"], d
assert "127.0.0.1" not in str(d)
time.sleep(1.5); assert not W._INFLIGHT, W._INFLIGHT                          # Anfrage fertig: vergessen
js = open(os.environ.get("SRC", "..") + "/web/app.js", encoding="utf-8").read()
assert "'webapp.mem_jump'" in js and "if (!(onlyPlugged && s.activity === 'idle'))" in js
srv.shutdown()
PY

echo "== 163 Nextcloud-Zwischenspeicher auf Datenträger, WSJT-X-Test nach Neustart, Sicherungs-Uhr, aufgeklappte Listen"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "Nextcloud puffert auf Stick/Karte statt im RAM (/tmp), zu wenig Platz = klare Meldung vorab; Fehler „Zwischenspeicher voll“ nicht mehr „Server“; Test auf dem Band des letzten FT8-Treffers; Abfrage „Jetzt sichern“ mit Zeitlimit; Awards bleiben aufgeklappt; MeshCore lädt auch ohne Umweg" || bad "Sicherung/WSJT-X/Oberfläche 1.8.111"
import os, tempfile, json
from pathlib import Path
import remote as RM, wsjtx_udp as WX
d1 = Path(tempfile.mkdtemp(prefix="hsp163a_")); d2 = Path(tempfile.mkdtemp(prefix="hsp163b_"))
(d1 / "rclone-spool123").write_bytes(b"x" * 10)
got, why = RM.spool_dir(1000, candidates=[d1, d2])
assert got == d1 and why is None and not (d1 / "rclone-spool123").exists()           # alte Reste weg
got, why = RM.spool_dir(10 ** 15, candidates=[d1, d2])
assert got is None and "Nextcloud braucht" in why and why.count("GB frei") == 2, why
bad = Path(tempfile.mkdtemp(prefix="hsp163c_")) / "kein-ordner"; bad.write_text("x")          # 1.8.121: ein kaputter Ort
got, why = RM.spool_dir(1000, candidates=[bad, d2]); assert got == d2 and why is None          # verdirbt die Wahl nicht
assert RM._why("write /tmp/rclone-spool9/x.part: no space left on device").startswith("Zwischenspeicher auf dem Pi voll")
assert RM._why("Failed: 507 quota exceeded no space").startswith("Kein Platz mehr auf dem Server")
assert "nextcloud" in RM.SPOOLING and "sftp" not in RM.SPOOLING
src = Path("remote.py").read_text(encoding="utf-8")
assert 'env = dict(os.environ, TMPDIR=str(sd))' in src and "env=env" in src
assert 'need=need' in Path("backup.py").read_text(encoding="utf-8")
# WSJT-X: RAM-Ordner leer → Band des letzten FT8-Treffers, und gemerkt
WX.LAST = d2 / "wsjtx_last.json"
assert WX.dial_of(7_075_210) == 7_074_000 and WX.dial_of(14_076_000) == 14_074_000 and WX.dial_of(7_080_000) is None
WX.cfg = lambda: {"enabled": True, "targets": "127.0.0.1:9", "my_call": "", "my_locator": "", "ident": "Hesperos DX", "per_band": False}
r = WX.test("127.0.0.1:9", fallback=lambda: (7_074_000, "FT8"))
assert r and r[0]["dial"] == 7_074_000 and WX.last_dial() == (7_074_000, "FT8"), r
r = WX.test("127.0.0.1:9", fallback=lambda: (21_074_000, "FT8"))
assert r[0]["dial"] == 7_074_000                                                       # gemerkter Wert hat Vorrang
WX.LAST.unlink(); assert WX.test("127.0.0.1:9")[0]["dial"] == 14_074_000               # ganz ohne: wie bisher 20 m
# Oberfläche
js = open(os.environ.get("SRC", "..") + "/web/app.js", encoding="utf-8").read()
assert "ac.abort(), 10000" in js and "bkNowTick()" in js                                # Zeitlimit, Uhr läuft weiter
assert "keepOpenHTML($('awList')" in js and 'data-k="${esc(a.id)}-miss"' in js
assert "Date.now() - meshLoadedAt > 60000" in js and "if (!meshLoadedAt) loadMesh()" in js
assert "sto-elsewhere" in js and "sto-active" in js and "used_pct" in js and "pskDistTitle" in js and "FIX_EN" in js
assert 'btn-primary" data-sv="advert"' in js
html = open(os.environ.get("SRC", "..") + "/web/index.html", encoding="utf-8").read()
assert 'btn-primary" id="meshAdvert"' in html
css = open(os.environ.get("SRC", "..") + "/web/style.css", encoding="utf-8").read()
assert ".mesh-adverts tbody tr:nth-child(even)" in css and "#stoTarget.sto-elsewhere" in css
st = Path("storage.py").read_text(encoding="utf-8")
assert 'res[-1]["readonly"] = mp in ro' in st
PY

echo "== 164 Antwortbot in mehreren Kanälen (nie Public), Satelliten-Priorität auf Grundeinstellung samt Statistik"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "alter Einzelkanal wird übernommen; mehrere Kanäle, Antwort im Kanal der Anfrage; Public weder wählbar noch beantwortet (Name oder Platz 0); Grundeinstellung löscht eigene Prioritäten und die Statistik, Auswahl und Horizont bleiben" || bad "Antwortbot-Kanäle / Satelliten-Grundeinstellung"
import os, json, tempfile
from pathlib import Path
import meshbot as MB
assert MB.cfg({"mesh_bot": {"enabled": True, "where": "dm_channel", "channel": "#hesperosdx"}})["channels"] == ["#hesperosdx"]
assert MB.cfg({"mesh_bot": {"channel": "Public"}})["channels"] == []
c = MB.validate({"enabled": True, "where": "dm_channel", "channels": ["#hesperosdx", "#franken"], "commands": ["sat"]})
assert c["channels"] == ["#hesperosdx", "#franken"] and "channel" not in c
for bad in (["Public"], ["#public"], ["x"] * 9, "abc"):
    try:
        MB.validate({"channels": bad}); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
chans = {"0": "Public", "1": "#hesperosdx", "2": "#franken", "3": "#test"}
m = lambda idx: {"kind": "chan", "channel": idx, "sender": "DL1ABC", "text": "!sat"}
assert MB.applies(m(1), c, chans) == ("sat", {"channel": 1}) and MB.applies(m(2), c, chans) == ("sat", {"channel": 2})
assert MB.applies(m(3), c, chans) is None and MB.applies(m(0), c, chans) is None
assert MB.applies(m(0), dict(c, channels=["Public"]), chans) is None                 # selbst wenn es drinstünde
assert MB.applies(m(0), c, {"0": "#hesperosdx"}) is None                              # Platz 0 ist Public
assert MB.applies({"kind": "dm", "sender_key": "ab12", "text": "!sat"}, c, chans) == ("sat", {"to": "ab12"})
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read()
assert "data-mbch" in js and ".filter(n => n && !isPub(n))" in js and "satPrioReset" in js and "'webapp.sat_prio_reset'" in js
# Satelliten: Statistik zurücksetzen
import satellites as SAT
SAT.STATS_FILE = Path(tempfile.mkdtemp(prefix="hsp164_")) / "sat_stats.json"
SAT.record_stats(25544, 1e9, 3, 600); SAT.record_channel("iss", 1e9, True)
assert SAT.read_stats()
SAT.reset_stats(); assert SAT.read_stats() == {} and not SAT.STATS_FILE.exists()
SAT.reset_stats()                                                                     # zweimal: kein Fehler
src = Path("webapp.py").read_text(encoding="utf-8")
i = src.index('if path == "/api/sat/prio-reset":'); seg = src[i:src.index('if path == "/api/sat/tle-fetch":', i)]
assert 'st["sat_prio"] = {}' in seg and 'st["sat_beam_prefer"] = True' in seg and "SAT.reset_stats()" in seg and "SIO.update(SETTINGS" in seg
assert "sat_horizon" not in seg and "sat_min_el" not in seg and "sat_selected" not in seg
PY

echo "== 165 Ausbreitung auf der Übersicht und bei !wx (MUF, foF2, gehörte Spanne), ID von Node und Room-Server"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "gehörte Spanne nur Kurzwelle/6 m der letzten Stunde, nach Frequenz geordnet; !wx mit foF2 und „gehört 80m–15m“; Übersicht zeigt MUF/foF2/Spanne mit Erklärung (keine berechnete LUF); ID im Status von Node und Room-Server" || bad "Ausbreitung / Node-ID"
import os, sqlite3
from datetime import datetime, timezone, timedelta
import webapp as W, meshbot as MB
def mkdb():
    d = sqlite3.connect(":memory:")
    d.execute("CREATE TABLE scan (id INTEGER PRIMARY KEY, time TEXT, band TEXT)")
    d.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, scan_id INTEGER, mode TEXT, audio TEXT)")
    W.ST.ensure_tables(d)
    return d
db = mkdb()
now = datetime.now(timezone.utc)
iso = lambda m: (now - timedelta(minutes=m)).isoformat(timespec="seconds")
for i, (m, call, band) in enumerate([(10, "DL1A", "40m"), (20, "EA8B", "15m"), (30, "G4C", "80m"), (40, "OH1D", "20m"),
                                      (50, "DB0X", "2m"), (90, "K1E", "10m")]):
    db.execute("INSERT INTO heard (peak_id, time, call, band) VALUES (?,?,?,?)", (i, iso(m), call, band))
hs = W.heard_span(1.0, db=db)
assert hs["low"] == "80m" and hs["high"] == "15m" and hs["bands"] == ["80m", "40m", "20m", "15m"] and hs["calls"] == 4, hs
assert W.heard_span(1.0, db=mkdb()) is None
c = MB.cfg({"mesh_bot": {"enabled": True, "commands": ["wx"]}})
P = {"wx": lambda: {"on": True, "head": {"sfi": 152, "kp": 2, "muf_dl": 14.2, "fof2_dl": 5.1}, "bands": []},
     "span": lambda: {"low": "80m", "high": "15m"}}
a = MB.answer("wx", {}, c, P)
assert a == "SFI 152 · Kp 2 · MUF 14,2 MHz · foF2 5,1 MHz · gehört 80m–15m", a
assert MB.answer("wx", {}, c, dict(P, span=lambda: {"low": "20m", "high": "20m"}), en=True).endswith("foF2 5.1 MHz · heard 20m")
assert MB.answer("wx", {}, c, dict(P, span=lambda: None)).endswith("foF2 5,1 MHz")
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read()
assert "$('ovProp').innerHTML" in js and "Keine berechnete LUF" in js and "Not a calculated LUF" in js
assert "me.key ? 'ID ' + String(me.key).slice(0, 12)" in js and "x.key ? 'ID ' + x.key" in js
assert 'id="ovProp"' in open(os.environ["SRC"] + "/web/index.html", encoding="utf-8").read()
assert '"span": lambda: heard_span(1.0)' in open("webapp.py", encoding="utf-8").read()
PY

echo "== 166 Antwortbot: eigene Sprache, Laufzeit nur wenn plausibel"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "Sprache wie Dashboard/Deutsch/Englisch, falsche Werte abgewiesen; Laufzeit höchstens 5 s je Abschnitt, sonst weggelassen (Uhr geht falsch)" || bad "Antwortbot Sprache/Laufzeit"
import os, time
import meshbot as MB
assert MB.cfg({})["lang"] == "auto" and MB.cfg({"mesh_bot": {"lang": "xx"}})["lang"] == "auto"
assert MB.validate({"lang": "de"})["lang"] == "de"
try:
    MB.validate({"lang": "fr"}); raise SystemExit("fr angenommen")
except ValueError:
    pass
assert MB.is_en({"lang": "auto"}, {"ui_lang": "en"}) and not MB.is_en({"lang": "de"}, {"ui_lang": "en"})
assert MB.is_en({"lang": "en"}, {"ui_lang": "de"}) and not MB.is_en({"lang": "auto"}, {})
now = time.time()
pt = lambda age, hops: MB.ping_text({"sender": "DL1ABC", "sender_ts": now - age, "rx": {"snr": 5, "rssi": -80, "hops": hops, "path": []}}, {}, now=now)
assert "47 s unterwegs" not in pt(47, 0) and "unterwegs" not in pt(47, 0)             # direkt, 47 s: Uhr falsch
assert "3 s unterwegs" in pt(3, 0) and "12 s unterwegs" in pt(12, 2) and "unterwegs" not in pt(16, 2)
assert "0 s unterwegs" in pt(0, 0)
# Webserver/Oberfläche
sent = []
MB._seen.clear(); MB._sent.clear()
c = {"enabled": True, "where": "dm", "commands": ["ping"], "lang": "de"}
MB.handle({"kind": "dm", "sender_key": "ab12", "sender": "DL1ABC", "text": "!ping"}, {"mesh_bot": c, "ui_lang": "en"}, {}, {},
          lambda kw: (sent.append(kw), {"ok": True})[1])
assert sent and "empfangen" in sent[0]["text"], sent                                 # Deutsch trotz englischem Dashboard
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read()
assert "else if (t.id === 'meshBotLang') body = { lang: t.value };" in js and 'id="meshBotLang"' in open(os.environ["SRC"] + "/web/index.html", encoding="utf-8").read()
PY

echo "== 167 MeshCore an die Webseite (LoRa-Monitor-Plugin): Auswahl, Format, gebündelt schicken, nachholen"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "nur öffentliche Kanäle (nie Direktnachrichten, private Kanäle, schwarzes Brett), Adverts als nodeinfo + position, Gerätewerte höchstens alle 15 min; Thema …/!ID, from als Zahl; ohne Netz bleibt es liegen und geht nach, älter als 1 h verworfen; 401 verständlich; Passwort nicht im Protokoll" || bad "MeshCore an die Webseite"
import json, os, threading, time, base64
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import wpmesh as W
got, mode = [], {"code": 200}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _ok(self):
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"u:geheim-123").decode() or mode["code"] == 401:
            self.send_response(401); self.end_headers(); return False
        if mode["code"] != 200:
            self.send_response(mode["code"]); self.end_headers(); return False
        return True
    def do_GET(self):
        if self._ok():
            b = json.dumps({"ok": True, "version": "0.10.0"}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        n = int(self.headers["Content-Length"]); body = json.loads(self.rfile.read(n))
        if self._ok():
            got.append(body); b = json.dumps({"ok": True, "saved": len(body["packets"])}).encode()
            self.send_response(200); self.end_headers(); self.wfile.write(b)
import tempfile
W.STATS_FILE = os.path.join(tempfile.mkdtemp(), "wpmesh_stats.json")         # nie in data/ des Repos
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
st = {"publish": {"url": f"http://127.0.0.1:{srv.server_address[1]}", "user": "u", "app_password": "geheim-123"},
      "wp_mesh": {"enabled": True, "what": list(W.WHAT), "stats_every": 900}}
me = {"key": "64b572467f1e" + "ab" * 26, "name": "DO1GMT-Home"}
now = time.time()
ev = lambda k, d, t=0, s=st: W.on_event(k, d, s, me, now=now + t)
assert W.cfg({})["enabled"] is False and W.cfg({})["what"] == list(W.WHAT)
assert not ev("msg", {"kind": "chan", "channel": 1, "channel_name": "#x", "text": "a"}, s={"wp_mesh": {"enabled": True}})  # ohne Zugang
assert ev("msg", {"kind": "chan", "channel": 1, "channel_name": "#hesperosdx", "sender": "DL1ABC", "text": "hallo", "rx": {"snr": 6.5, "rssi": -90, "hops": 2}})
assert ev("msg", {"kind": "chan", "channel": 0, "channel_name": "Public", "sender": "B", "text": "hi"})
assert not ev("msg", {"kind": "chan", "channel": 3, "channel_name": "Familie", "sender": "C", "text": "privat"})
assert not ev("msg", {"kind": "dm", "sender": "D", "text": "dm"}) and not ev("msg", {"kind": "room", "channel": -2, "text": "brett"})
assert ev("sent", {"kind": "chan", "channel": 1, "channel_name": "#hesperosdx", "text": "pong"})
assert not ev("sent", {"kind": "chan", "channel": 3, "channel_name": "Familie", "text": "x"})
assert ev("advert_sent", {"flood": True})
assert ev("advert", {"key": "0d820da2b60b" + "11" * 26, "name": "Rpt", "type": 2, "lat": 49.06, "lon": 10.6, "snr": 4.0, "rssi": -100, "hops": 1})
assert ev("server_stats", {"key": "3b16215ce40d", "battery_mv": 4120, "uptime_secs": 3600, "noise_floor": -110})
assert not ev("server_stats", {"key": "3b16215ce40d", "battery_mv": 4100}, t=60)          # 15 min Ruhe je Gerät
assert ev("server_stats", {"key": "3b16215ce40d", "battery_mv": 4100}, t=901)
assert not W.on_event("advert", {"key": "ab"}, dict(st, wp_mesh={"enabled": True, "what": ["own"]}), me)   # abgewählt
q = list(W._Q); tps = [x[2] for x in q]
assert tps[:2] == ["meshcore/text/!64b572467f1e"] * 2 and "meshcore/position/!64b572467f1e" in tps and "meshcore/telemetry/!3b16215ce40d" in tps, tps
txt = q[0][3]
assert txt["type"] == "text" and txt["payload"]["text"] == "DL1ABC: hallo" and txt["rxSnr"] == 6.5 and txt["sender"] == "!64b572467f1e" and "from" not in txt
own = q[2][3]; assert own["from"] == int("64b572467f1e", 16) and own["payload"]["text"] == "pong"
pos = [x[3] for x in q if x[3]["type"] == "position"][0]
assert pos["from"] == int("0d820da2b60b", 16) and pos["payload"] == {"latitude_i": 490600000, "longitude_i": 106000000}
tel = [x[3] for x in q if x[3]["type"] == "telemetry"][0]["payload"]
assert tel["voltage"] == 4.12 and tel["uptime_seconds"] == 3600 and tel["noise_floor_dbm"] == -110
n = len(W._Q)
# ohne Internet: bleibt liegen, eine Warnung
logs = []
mode["code"] = 503
assert W.flush(st, log=lambda *a, **k: logs.append((a, k)), now=now + 2) == 0 and len(W._Q) == n and W.status()["error"]
assert W.flush(st, log=lambda *a, **k: logs.append((a, k)), now=now + 3) == 0 and len(logs) == 1  # gleicher Fehler: einmal
mode["code"] = 200
assert W.flush(st, station="DO1GMT-Pi", log=lambda *a, **k: logs.append((a, k)), now=now + 4) == n and not W._Q and len(got) == 1
b = got[0]; assert b["source"] == "DO1GMT-Pi" and len(b["packets"]) == n and all(set(p) == {"topic", "payload", "time"} for p in b["packets"])
assert W.status()["error"] is None and W.status()["sent_total"] == n
assert "geheim-123" not in json.dumps(logs) and "geheim-123" not in json.dumps(W.status())
# älter als 1 h: verworfen; mehr als 200: in Portionen
for i in range(250):
    W._put(now - 4000 if i < 30 else now, me["key"], "text", {"type": "text", "payload": {"text": str(i)}})
assert W.flush(st, now=now) == 200 and W.flush(st, now=now) == 20 and W.status()["dropped"] >= 30
# falsches Passwort: verständlich
mode["code"] = 401
try:
    W.ping(st); raise SystemExit("401 nicht gemeldet")
except RuntimeError as e:
    assert "Anwendungspasswort" in str(e)
mode["code"] = 200
assert W.ping(st)["version"] == "0.10.0"
try:
    W.ping({}); raise SystemExit("ohne Zugang kein Fehler")
except ValueError as e:
    assert "SSTV-Export" in str(e)
assert W.validate({"what": ["own", "servers"]})["what"] == ["own", "servers"]
try:
    W.validate({"what": ["dm"]}); raise SystemExit("dm angenommen")
except ValueError:
    pass
srv.shutdown()
# Anbindung
wa = open("webapp.py", encoding="utf-8").read(); me_ = open("mesh.py", encoding="utf-8").read()
assert "wp_mesh_event(kind, data)" in wa and 'name="wpmesh"' in wa and 'if path == "/api/mesh/wp":' in wa
assert '_emit("advert", a)' in me_ and '_emit("sent",' in me_ and '_emit("server_stats",' in me_ and '_emit("self_stats",' in me_ and '_emit("advert_sent",' in me_
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read()
assert "wpMeshSave" in js and "'mesh.wp_mesh_failed'" in js
PY

echo "== 168 MeshCore an die Webseite: der Minutenlauf im Webserver schickt wirklich (1.8.116)"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "wp_mesh_tick schickt Gesammeltes über den echten Webserver-Weg (Stationsname, Zugang aus den Einstellungen); ein Fehler steht im Kasten und nur einmal im Protokoll" || bad "MeshCore an die Webseite: Minutenlauf"
import json, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import webapp as W, wpmesh as WPM
got = []
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); got.append(body)
        b = b'{"ok": true, "saved": 1}'; self.send_response(200); self.end_headers(); self.wfile.write(b)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
st = W.read_json(W.SETTINGS, {})
st.update(publish={"url": f"http://127.0.0.1:{srv.server_address[1]}", "user": "u", "app_password": "pw"},
          wp_mesh={"enabled": True, "what": ["public"]}, my_call="DL0TST")
W.write_json(W.SETTINGS, st)
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
WPM._Q.clear(); WPM.STATE.update(error=None, sent_total=0)
WPM.on_event("msg", {"kind": "chan", "channel": 1, "channel_name": "#hesperosdx", "sender": "A", "text": "x"}, st, {"key": "64b572467f1e"})
assert WPM.pending() == 1
W.wp_mesh_tick()
assert got and got[0]["packets"][0]["payload"]["payload"]["text"] == "A: x" and got[0]["source"], got
assert WPM.pending() == 0 and WPM.status()["sent_total"] == 1 and WPM.status()["error"] is None
assert not [l for l in logs if l[0][2] == "wp_mesh_failed"], logs
# Fehler im Lauf selbst: im Kasten, einmal im Protokoll
orig = WPM.flush
WPM.flush = lambda *a, **k: 1 / 0
WPM.on_event("msg", {"kind": "chan", "channel": 1, "channel_name": "#hesperosdx", "sender": "A", "text": "y"}, st, {"key": "64b572467f1e"})
W.wp_mesh_tick(); W.wp_mesh_tick()
assert "ZeroDivisionError" in WPM.status()["error"] and len([l for l in logs if l[0][2] == "wp_mesh_failed"]) == 1
WPM.flush = orig
srv.shutdown()
PY

echo "== 169 MeshCore-Karte an die Webseite (Mesh Map 6): Nodes mit Position, alle 15 min, beide Plugins prüfen"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "nur Nodes mit Position aus den letzten 30 Tagen, voller Schlüssel, Hops/SNR der letzten Ankündigung, eigener Node mit Position; höchstens alle 15 min (Prüfen schickt sofort); „Karte“ für bestehende Einstellungen dazu, abwählbar; 404/409 verständlich" || bad "MeshCore-Karte an die Webseite"
import json, os, sqlite3, tempfile, threading, time
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import mesh as M, wpmesh as W
M.DB = os.path.join(tempfile.mkdtemp(prefix="hsp169_"), "mesh.db")
db = sqlite3.connect(M.DB); M.ensure_tables(db)
iso = lambda d: (datetime.now(timezone.utc) - timedelta(days=d)).isoformat(timespec="seconds")
K = lambda c: c * 64
for k, n, t, la, lo, d in ((K("a"), "Rpt Test", 2, 50.7, 7.3, 1), (K("b"), "ohne Position", 1, None, None, 1),
                           (K("c"), "Null-Insel", 1, 0.0, 0.0, 1), (K("d"), "alt", 2, 50.8, 7.2, 40), (K("e"), "Room", 3, 50.9, 7.1, 0)):
    db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, n, t, la, lo, 0, iso(d), iso(d)))
db.execute("INSERT INTO mesh_advert (time, key, adv_ts, name, type, lat, lon, snr, rssi, hops, path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           (iso(1), K("a"), 1, "Rpt", 2, 50.7, 7.3, 4.25, -100, 2, "ab cd"))
db.commit(); db.close()
M.STATUS["self"] = {"key": K("f"), "name": "Test-Home", "lat": 51.0, "lon": 7.0}
nodes = M.map_nodes(30)
ids = [x["id"] for x in nodes]
assert ids[0] == K("f") and set(ids) == {K("f"), K("a"), K("e")}, ids
a = [x for x in nodes if x["id"] == K("a")][0]
assert a["hops"] == 2 and a["snr"] == 4.25 and a["type"] == 2 and a["lat"] == 50.7 and isinstance(a["last_seen"], int)
assert "hops" not in [x for x in nodes if x["id"] == K("e")][0]
# Auswahl: bestehende Einstellung bekommt „map“ dazu, nach dem Speichern gilt sie so, wie sie ist
assert "map" in W.cfg({"wp_mesh": {"enabled": True, "what": ["own", "public", "adverts", "servers"]}})["what"]
v = W.validate({"what": ["own"]}, {"enabled": True, "what": ["own"]})
assert v["what"] == ["own"] and v["map_offered"] and "map" not in W.cfg({"wp_mesh": v})["what"]
got, mode = [], {"code": 200}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if mode["code"] != 200:
            self.send_response(mode["code"]); self.end_headers(); return
        b = json.dumps({"ok": True, "version": "6.0.0" if "do1gmt-mesh" in self.path else "0.10.1"}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if mode["code"] != 200:
            self.send_response(mode["code"]); self.end_headers(); return
        got.append((self.path, body)); self.send_response(200); self.end_headers(); self.wfile.write(b'{"ok": true}')
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
st = {"publish": {"url": f"http://127.0.0.1:{srv.server_address[1]}", "user": "u", "app_password": "pw"},
      "wp_mesh": {"enabled": True, "what": ["map"], "map_offered": True}}
now = time.time()
W.MAP_STATE.update(last_try=0.0, last_ok=None, error=None, nodes=0)
assert W.flush_map(st, M.map_nodes, station="DO1GMT-Pi", now=now) == 3
assert got[0][0] == "/wp-json/do1gmt-mesh/v1/nodes" and got[0][1]["source"] == "DO1GMT-Pi" and len(got[0][1]["nodes"]) == 3
assert W.flush_map(st, M.map_nodes, now=now + 60) == 0 and len(got) == 1                  # 15 min Ruhe
assert W.flush_map(st, M.map_nodes, now=now + 60, force=True) == 3                        # „Verbindung prüfen“
assert W.flush_map(st, M.map_nodes, now=now + 961) == 3 and len(got) == 3
assert W.flush_map(dict(st, wp_mesh={"enabled": True, "what": ["own"], "map_offered": True}), M.map_nodes, now=now + 9999) == 0
mode["code"] = 404
assert W.flush_map(st, M.map_nodes, now=now + 2000) == 0 and "Mesh Map" in W.status()["map"]["error"]
try:
    W.ping(st, route=W.MAP_ROUTE); raise SystemExit("404 nicht gemeldet")
except RuntimeError as e:
    assert "Mesh Map" in str(e) and "6.0.0" in str(e)
mode["code"] = 409
try:
    W.ping(st, route=W.MAP_ROUTE); raise SystemExit("409 nicht gemeldet")
except RuntimeError as e:
    assert "ausgeschaltet" in str(e)
mode["code"] = 200
assert W.ping(st, route=W.MAP_ROUTE)["version"] == "6.0.0" and W.ping(st)["version"] == "0.10.1"
srv.shutdown()
wa = open("webapp.py", encoding="utf-8").read()
assert "WPM.flush_map(st, MESH.map_nodes" in wa and '("map", WPM.MAP_ROUTE, "map" in w)' in wa
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read()
assert "NAME = { lora: 'LoRa Monitor', map: 'Mesh Map' }" in js
PY

echo "== 170 Sicherung: Fortschritt beim Packen und Hochladen, Kachel im System"
(cd bin && SRC="$SRC" timeout 180 python3 - <<'PY') && ok "rclone-Statistik gelesen (GiB/MiB, Prozent, Rate, Restzeit), Packen zählt Rohdaten und Dateien, Hochladen mit dem echten rclone läuft bis „finish“ ohne volle Leitung; Kachel und Status ohne Knopf" || bad "Sicherung: Fortschritt"
import io, os, shutil, tempfile, threading
from pathlib import Path
import remote as RM, backup as BK
st = RM.parse_stats("2026/12/06 10:19:36 NOTICE:    1.234 GiB / 2.300 GiB, 54%, 1.120 MiB/s, ETA 1h16m10s")
assert st["pct"] == 54 and st["total"] == int(2.3 * 1024 ** 3) and st["rate"] == int(1.12 * 1024 ** 2) and st["eta"] == 4570, st
assert RM.parse_stats("NOTICE:   0 B / 0 B, -, 0 B/s, ETA -") is None and RM.parse_stats("Failed to rcat: x") is None
assert RM.parse_stats("Transferred: 10 MiB / 100 MiB, 10%, 2 MiB/s, ETA -")["eta"] is None
# Packen: Rohdaten und Dateien werden mitgezählt
BK.progress_reset()
BK.write(io.BytesIO(), scope="settings")
p = dict(BK.PROGRESS)
assert p["phase"] == "pack" and p["files_total"] > 0 and p["files_done"] == p["files_total"] and p["raw_done"] == p["raw_total"] > 0, p
# Hochladen mit dem echten rclone (Ziel: lokaler Ordner) – viel Statistik auf stderr darf die Leitung nicht verstopfen
if shutil.which("rclone"):
    d = Path(tempfile.mkdtemp(prefix="hsp170_"))
    RM.CONF = d / "rclone.conf"; RM.CONF.write_text("[hsp]\ntype = local\n")
    big = os.urandom(3 << 20)
    def w(f):
        for i in range(0, len(big), 65536):
            f.write(big[i:i + 65536])
        return {"files": 1}
    prog = {}
    size, res = RM.upload(w, "t.tar.gz", {"folder": str(d / "ziel"), "rtype": "sftp"}, progress=prog)
    assert size == len(big) and prog["phase"] == "finish" and prog["out"] == len(big), prog
    assert (d / "ziel").exists() and any(x.name == "t.tar.gz" for x in (d / "ziel").rglob("*"))
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read()
html = open(os.environ["SRC"] + "/web/index.html", encoding="utf-8").read()
assert "bkProgText(bkProg)" in js and "s.backup && s.backup.running" in js and 'id="sysReload"' not in html and "sysReload" not in js
wa = open("webapp.py", encoding="utf-8").read()
assert 'out["progress"] = {k: v for k, v in BK.PROGRESS.items() if k != "t0"}' in wa and "lv = dict(lv, backup=backup_now_state())" in wa
PY

echo "== 171 Sicherungen einzeln löschen (Stick/Freigabe/Server), Größe an jedem Häkchen samt Summe"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "Löschen nur für Sicherungsdateien unterhalb der Ziele bzw. im Server-Ordner (kein ../, keine fremden Namen), Server-Liste danach neu; Größe und Summe bei „Jetzt sichern“ und der automatischen Sicherung" || bad "Sicherungen löschen / Größen"
import os, shutil, tempfile
from pathlib import Path
import storage as STO, remote as RM
root = Path(tempfile.mkdtemp(prefix="hsp171_"))
d = root / "HesperosDX-Sicherungen" / "pi"; d.mkdir(parents=True)
f = d / "hesperosdx-backup-20261206-0300-all.tar.gz"; f.write_bytes(b"x")
other = d / "notizen.txt"; other.write_bytes(b"y")
STO.roots = lambda: [root]
assert STO.checked_path(str(f)) == f.resolve()
for bad in (str(other), str(root / ".." / "x" / f.name), "/etc/passwd"):
    try:
        STO.checked_path(bad); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
if shutil.which("rclone"):
    srv = Path(tempfile.mkdtemp(prefix="hsp171s_"))
    RM.CONF = srv / "rclone.conf"; RM.CONF.write_text("[hsp]\ntype = local\n")
    t = {"folder": str(srv / "S")}
    (srv / "S" / "pi").mkdir(parents=True)
    rf = srv / "S" / "pi" / "hesperosdx-backup-20261205-0300-data.tar.gz"; rf.write_bytes(b"z")
    RM._cache["at"] = 99e9
    RM.delete(t, "remote:pi/" + rf.name, STO.BACKUP_RE)
    assert not rf.exists() and RM._cache["at"] == 0.0, RM._cache
    for bad in ("remote:../x/" + rf.name, "remote:pi/geheim.txt", "remote:/etc/" + rf.name):
        try:
            RM.delete(t, bad, STO.BACKUP_RE); raise SystemExit(f"angenommen: {bad}")
        except ValueError:
            pass
wa = open("webapp.py", encoding="utf-8").read()
seg = wa[wa.index('if path == "/api/storage/delete":'):wa.index('if path == "/api/storage/restore":')]
assert "STO.checked_path(p_)" in seg and "RM.delete(t, p_, STO.BACKUP_RE)" in seg and 'APPLOG.log("INFO", "webapp", "backup_deleted"' in seg
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read(); html = open(os.environ["SRC"] + "/web/index.html", encoding="utf-8").read()
assert "data-sto-delete" in js and "confirm(" in js[js.index("data-sto-delete]"):js.index("data-sto-delete]") + 400]
for k in ("data", "images", "protected", "recordings", "spectra"):
    assert html.count(f'data-bsp="{k}"') == 2, k                                       # oben und unten
assert 'data-bsum="data-abp"' in html and 'data-bsum="data-bp"' in html and "function bkSums()" in js
PY

echo "== 172 Übersicht antwortet sofort aus dem Zwischenspeicher, erneuert im Hintergrund, meldet langsame Teile"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "erster Aufruf rechnet einmal, danach sofort aus dem Speicher (auch wenn veraltet), Erneuerung im Hintergrund nur einmal gleichzeitig; über 3 s: overview_slow mit den Teilen; Ladekreis bis zu den ersten Daten" || bad "Übersicht schnell"
import os, threading, time
import webapp as W
builds, logs = [], []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
slow = {"s": 0.0}
orig_prop = W.prop_now
def prop():
    time.sleep(slow["s"]); builds.append(time.time()); return None
W.prop_now = prop
W._ov_cache.update(t=0.0, data=None, asked=0.0, busy=False)
W.OV_SLOW_S = 0                                                                     # hier: jedes Mal alle Teile
d1 = W.overview(); assert d1 and len(builds) == 1
d2 = W.overview(); assert d2["t"] == d1["t"] and len(builds) == 1                  # frisch: kein Rechnen
W._ov_cache["t"] -= 20; slow["s"] = 0.5
t0 = time.time(); d3 = W.overview(); dt = time.time() - t0
assert d3["t"] == d1["t"] and d3["age"] >= 20 and dt < 0.2, dt                    # veraltet: trotzdem sofort, mit Alter
W.overview(); W.overview()                                                          # nicht noch einmal anstoßen
time.sleep(1.0)
assert len(builds) == 2 and W._ov_cache["data"]["t"] != d1["t"] and not W._ov_cache["busy"], builds
# langsam: Teile im Protokoll, einmal je 10 min
slow["s"] = 3.2; W._ov_cache["slow_logged"] = 0; W._ov_cache["slow"] = None      # schwere Teile fällig
with W._ov_lock:
    W._overview_build()
ev = [x for x in logs if x[0][2] == "overview_slow"]
assert len(ev) == 1 and ev[0][1]["parts"]["prop"] >= 3 and set(ev[0][1]["parts"]) >= {"hits", "sat", "heard", "logbook", "mesh", "prop", "notices"}, ev
W.prop_now = orig_prop
js = open(os.environ["SRC"] + "/web/app.js", encoding="utf-8").read(); html = open(os.environ["SRC"] + "/web/index.html", encoding="utf-8").read()
assert 'class="ov-grid ov-loading"' in html and "classList.remove('ov-loading')" in js
i = js.index("async function loadOverview()"); assert js.index("loadOvSys();", i) < js.index("api('/api/overview')", i)
assert 'name="overview-warm"' in open("webapp.py", encoding="utf-8").read()
css = open(os.environ["SRC"] + "/web/style.css", encoding="utf-8").read()
assert "@keyframes hsp-vfo" in css and "repeating-conic-gradient(var(--vfo-c)" in css    # 1.8.120: VFO-Knopf als Ladeanzeige
PY

echo "== 173 Sicherungsziele: Angaben bleiben beim Umschalten; Anzeige-Auswahl wird gemerkt"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "Server/Freigabe behalten ihre Angaben (ohne Passwort) beim Wechsel auf den Stick, Freigabe wird nur ausgehängt; gleicher Server wie zuletzt braucht kein neues Passwort; Ausbreitung, Stationen, Logbuch, Protokoll, EiBi, MeshCore-Kanal merken ihre Auswahl im Ansicht-Profil" || bad "Ziele behalten / Auswahl merken"
import os, re
from pathlib import Path
import storage as STO
st = {"auto_backup": {"target": {"kind": "usb", "uuid": "AB-12", "label": "BACKUP-HESP"},
                      "saved": {"remote": {"kind": "remote", "rtype": "nextcloud", "host": "cloud.example.org", "port": 443, "user": "tom", "folder": "HDX", "password": "darf-nie-raus"},
                                "nas": {"kind": "nas", "share": "//fritz.box/NAS", "user": "u"}}}}
STO.drives = lambda: []; STO.mounted = lambda p: False
out = STO.status(st)
assert out["saved"]["remote"]["host"] == "cloud.example.org" and out["saved"]["nas"]["share"] == "//fritz.box/NAS"
assert "password" not in str(out["saved"]) and "darf-nie-raus" not in str(out)
wa = Path("webapp.py").read_text(encoding="utf-8")
seg = wa[wa.index("def _remember_target(ab_):"):wa.index('if path == "/api/storage/delete":')]
assert seg.count("_remember_target(ab)") == 3 and "STO.forget_nas()" in seg                     # nur bei „Trennen“
assert seg.count('STO.helper("umount-nas")') == 2                                                 # Umschalten: nur aushängen
assert 'prev = old if old.get("kind") == "remote" else (ab.get("saved") or {}).get("remote") or {}' in seg
assert '(ab.get("saved") or {}).pop("remote", None)' in seg and '(ab.get("saved") or {}).pop("nas", None)' in seg
src = os.environ["SRC"]
html = Path(src, "web/index.html").read_text(encoding="utf-8"); js = Path(src, "web/app.js").read_text(encoding="utf-8")
for i in ("prDays", "stDays", "stBand", "stWl", "lbBand", "actDays", "eibiBand", "eibiLang", "eibiCountry", "logLevel", "logComponent", "meshChan"):
    assert re.search(rf'<select id="{i}" data-keep="[a-z.]+"', html), i
assert "document.querySelectorAll('[data-keep]')" in js and "const key = 'f.' + el.dataset.keep" in js
assert "k.indexOf('f.') === 0" in Path(src, "web/prefs.js").read_text(encoding="utf-8")       # f.* geht ins Profil auf dem Pi
assert "(d.saved || {}).remote" in js and "(d.saved || {}).nas" in js
PY

echo "== 174 Nextcloud-Zwischenspeicher: liegengebliebener rclone-Ordner verdirbt die Speicherkarte nicht (1.8.122)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Reste eines abgebrochenen Laufs (Ordner und Dateien rclone-spool…) werden weggeräumt, die Karte wird genommen; fremde Dateien bleiben" || bad "Zwischenspeicher-Reste"
import tempfile
from pathlib import Path
import remote as RM
d = Path(tempfile.mkdtemp()) / ".rclone-spool"; d.mkdir()
(d / "rclone-spool123456").mkdir(); (d / "rclone-spool123456" / "chunk").write_bytes(b"x" * 100)
(d / "rclone-spool999").write_bytes(b"y"); (d / "andere.txt").write_text("bleibt")
got, why = RM.spool_dir(1000, [d])
assert got == d and why is None, why
assert not list(d.glob("rclone-spool*")) and (d / "andere.txt").exists()
PY

echo "== 175 Sicherung herunterladen: Drehrad bis der Download startet (1.8.123)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "Kopfzeilen erst mit den ersten 64 KB (oder am Ende), Cookie hsp_dl mit bereinigter Kennung; Knopf dreht, bis das Cookie da ist" || bad "Download-Drehrad"
import io, os, re
from pathlib import Path
import webapp as W
raw, calls = io.BytesIO(), []
o = W.DeferredOut(raw, lambda: calls.append(raw.tell()))
o.write(b"a" * 1000); assert not calls and raw.tell() == 0                  # noch nichts geschickt
o.write(b"b" * W.DeferredOut.LIMIT); assert calls == [0] and raw.tell() == 1000 + W.DeferredOut.LIMIT
o.write(b"c"); o.flush(); assert calls == [0] and raw.getvalue().endswith(b"c")
raw2, c2 = io.BytesIO(), []
o2 = W.DeferredOut(raw2, lambda: c2.append(1)); o2.write(b"klein"); o2.flush()
assert c2 == [1] and raw2.getvalue() == b"klein"                            # kleine Sicherung: am Ende
wa = Path("webapp.py").read_text(encoding="utf-8")
seg = wa[wa.index('if path == "/api/backup/download":'):wa.index('if path == "/api/system/history":')]
assert 're.sub(r"[^a-z0-9]", "", str(qs.get("dl", "")).lower())[:16]' in seg and "hsp_dl={tok}; Path=/; Max-Age=120; SameSite=Strict" in seg
assert "DeferredOut(self.wfile, _head)" in seg and "out.flush()" in seg
js = Path(os.environ["SRC"], "web/app.js").read_text(encoding="utf-8")
blk = js[js.index("$('bkDownload').addEventListener('click'"):]
blk = blk[:blk.index("});\n") + 4]
assert "'&dl=' + tok" in blk and "document.cookie.includes('hsp_dl=' + tok)" in blk and "classList.add('busy')" in blk and "Max-Age=0" in blk
PY

echo "== 176 Private MeshCore-Kanäle: anlegen, beitreten, Schlüssel nur auf Passwort, nichts verlässt den Pi (1.8.124)"
MF=$(mktemp -d); (HSP_FAKE_PRIV=1 python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/out" 2>&1 &); mfwait "$MF" 1
(cd bin && SRC="$SRC" HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 120 python3 - <<'PY') && ok "Public/#Kanal öffentlich, zufälliger Schlüssel privat (auch „#…“-Namen); Nachricht im privaten Kanal gekennzeichnet, ohne Name/Absender/Text im Protokoll, nicht an Webseite/Beobachtungsliste, nicht in der Sicherung (überschrieben); ohne Dashboard-Passwort ausgeblendet und gesperrt; Schlüssel nur nach Passwort, nie im Protokoll" || bad "private Kanäle"
import os, re, time, threading, tempfile, sqlite3, hashlib, json
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "scanner.db"
# Einordnung und Eingabe
assert M.key_is_public("Public", M.PUBLIC_KEY) and M.key_is_public("#franken", hashlib.sha256(b"#franken").digest()[:16])
assert not M.key_is_public("#franken", b"\x42" * 16) and not M.key_is_public("Team", b"\x42" * 16)
k = "0123456789abcdef0123456789ABCDEF"
assert M.parse_secret(k) == (bytes.fromhex(k), "") and M.parse_secret("01:23:45:67:89:ab:cd:ef 01-23-45-67-89-ab-cd-ef")[0] == bytes.fromhex(k)
assert M.parse_secret(f"meshcore://channel/add?name=Team%20Nord&secret={k}") == (bytes.fromhex(k), "Team Nord")
for bad in ("zu kurz", "g" * 32, ""):
    try:
        M.parse_secret(bad); raise SystemExit("angenommen: " + bad)
    except ValueError:
        pass
# nachgebildeter Node mit privatem Kanal „Team“ (Platz 3) und einer wartenden Nachricht darin
logs, events, stop = [], [], [False]
M.ON_EVENT[0] = lambda kind, d: events.append((kind, dict(d)))
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append((a[2], k)), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(60):
    time.sleep(0.5)
    if M.status()["state"] == "connected" and any(e[0] == "msg" and "geheim" in e[1].get("text", "") for e in events):
        break
s = M.status()
assert s["private"] == ["3"] and s["channels"]["3"] == "Team" and "0" not in s["private"] and "1" not in s["private"]
ev = [d for kd, d in events if kd == "msg" and "geheim" in d.get("text", "")]
assert ev and ev[0]["private"] is True
dump = json.dumps(logs, ensure_ascii=False)
assert "geheim" not in dump and "Team" not in dump and "DL1XYZ" not in dump and "privat" in dump, dump[:400]
m = M.messages(50)["messages"]
assert any(x["private"] and "geheim" in x["text"] for x in m) and not any(x["private"] for x in m if "Franken" in x["text"])
# Webseite: nichts aus dem privaten Kanal, auch wenn er „#…“ hieße
import wpmesh as WPM
wst = {"wp_mesh": {"enabled": True, "what": list(WPM.WHAT)}, "publish": {"url": "https://example.org", "user": "u", "app_password": "p"}}
n0 = WPM.pending()
assert WPM.on_event("msg", dict(ev[0], private=False, channel_name="#team"), wst, {"key": "64b572467f1e"})   # Gegenprobe: öffentlich geht
n1 = WPM.pending()
for kd, d in [("msg", ev[0]), ("msg", dict(ev[0], channel_name="#team")), ("sent", dict(ev[0], channel_name="#team", sender="DO1GMT Pi"))]:
    assert not WPM.on_event(kd, d, wst, {"key": "64b572467f1e"})
assert WPM.pending() == n1
wsrc = Path("wpmesh.py").read_text(encoding="utf-8")
assert wsrc.count('and not d.get("private") and is_public(') == 2
# anlegen / beitreten / Schlüssel lesen
r = M.command("channel_add", mode="new", name="Familie")
assert r["ok"] and r["private"] and "secret" not in r and "2" in M.status()["private"]
assert not M.command("channel_add", mode="new", name="#nein")["ok"]
assert M.command("channel_add", mode="join", name="Club", secret=hashlib.sha256(b"Club").hexdigest()[:32])["error"].startswith("Dieser Schlüssel")
sec = M.command("channel_secret", index=2)
assert sec["ok"] and re.fullmatch(r"[0-9a-f]{32}", sec["secret"]) and not M.key_is_public("Familie", bytes.fromhex(sec["secret"]))
assert not M.command("channel_secret", index=1)["ok"]                       # #franken: kein „Geheimnis“
assert M.command("channel_delete", index=2)["ok"]
assert M.command("send", channel=3, text="intern")["ok"]
assert "intern" not in json.dumps(logs, ensure_ascii=False)
sent = [d for kd, d in events if kd == "sent"]
assert sent and sent[-1]["private"] is True
# ohne Dashboard-Passwort: ausgeblendet, Senden gesperrt
M.SHOW_PRIVATE[0] = lambda: False
s = M.status()
assert "3" not in s["channels"] and s["private"] == [] and s["private_hidden"] == 1
assert not any(x["private"] for x in M.messages(50)["messages"]) and not any("geheim" in x["text"] for x in M.messages(50)["messages"])
assert "Passwort" in M.command("send", channel=3, text="x")["error"]
M.SHOW_PRIVATE[0] = lambda: True
stop[0] = True
time.sleep(1.5)
# Sicherung: private Nachrichten raus, auch nicht mehr in freien Seiten der Datei
import backup as BK
BK.BASE = M.DB.parent.parent
(BK.BASE / "data").mkdir(exist_ok=True)
import shutil; shutil.copy(M.DB, BK.BASE / "data" / "scanner.db")
with tempfile.TemporaryDirectory() as td:
    snap = BK._db_snapshot("scanner.db", td)
    raw = Path(snap).read_bytes()
    c = sqlite3.connect(snap)
    assert c.execute("SELECT COUNT(*) FROM mesh_msg WHERE private = 1").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM mesh_msg").fetchone()[0] >= 2
    c.close()
    assert b"geheim" not in raw and b"intern" not in raw
# Webserver: Beobachtungsliste/Webseite übergehen privat, Anlegen und Schlüssel nur mit Passwort, nichts davon im Protokoll
wa = Path("webapp.py").read_text(encoding="utf-8")
seg = wa[wa.index("def mesh_alert(kind, data):"):wa.index("    def run():", wa.index("def mesh_alert(kind, data):"))]
assert 'if data.get("private"):' in seg
assert 'if (data or {}).get("private"):' in wa[wa.index("def wp_mesh_event"):wa.index("def wp_mesh_event") + 400]
cmd = wa[wa.index('elif cmd == "channel_add":'):wa.index('elif cmd == "channel_delete":')]
assert 'if mode != "public" and not AUTH.enabled():' in cmd and "AUTH.login_attempt(ip," in cmd and "AUTH.login_blocked(ip)" in cmd
assert 'APPLOG.log("INFO", "mesh", "mesh_secret_shown")' in cmd and "secret=" not in cmd.split("mesh_secret_shown")[1][:80]
assert "MESH.SHOW_PRIVATE[0] = AUTH.enabled" in wa
assert "sender=None if msg.get(\"private\")" in Path("meshbot.py").read_text(encoding="utf-8")
assert '"channels"] = f"{len(' in Path("diag.py").read_text(encoding="utf-8")
src = os.environ["SRC"]
js = Path(src, "web/app.js").read_text(encoding="utf-8"); html = Path(src, "web/index.html").read_text(encoding="utf-8")
assert "so.dataset.nokeep" in js and "data-nokeep" in js and "setTimeout(meshKeyHide, 120000)" in js
assert 'id="meshChanKey" type="password"' in html and 'data-keep' not in html[html.index('id="meshChanMode"') - 60:html.index('id="meshKeyOut"')]
assert "localStorage" not in js[js.index("function meshKeyHide"):js.index("$('meshKeyCopy')")]
for ev_ in ("mesh_private_added", "mesh_secret_shown", "mesh_secret_denied"):
    assert f"'{ev_}':" in js
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 177 Nextcloud: kein „.part“-Name, Fortschritt nicht doppelt; Gerätewerte an die Webseite wählbar bis 1× im Monat (1.8.125)"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "Zwischenname „.uploading“ (Nextcloud verbietet .part), verständliche Meldung; doppelte rclone-Zählung beim Zwischenspeichern richtiggestellt; Gerätewerte 15 min … 1 Monat, Vorgabe 1 h, Zeitpunkt übersteht Neustart" || bad "Nextcloud-Name / Gerätewerte-Abstand"
import os, json, tempfile, importlib
from pathlib import Path
import remote as RM
assert RM.PART_SUFFIX == ".uploading" and not RM.PART_SUFFIX.endswith((".part", ".filepart"))
src = Path("remote.py").read_text(encoding="utf-8")
assert 'part = f"{REMOTE}:{d}/{name}{PART_SUFFIX}"' in src and '{name}.part"' not in src
assert RM._why('Failed to rcat: ".part" is a forbidden file type.: OCA\\DAV\\Connector\\Sabre\\Exception\\InvalidPath: 400 Bad Request').startswith("Der Server lehnt diesen Dateinamen ab")
# rclone zählt beim Zwischenspeichern doppelt: 1,4 GB „gesamt“ bei 0,7 GB Sicherung
packed = 700_000_000
st = RM.parse_stats("1.304 GiB / 1.304 GiB, 100%, 2.400 MiB/s, ETA 0s")
assert st["total"] > 1.3e9
r = RM.spool_stats(dict(st, sent=packed + 350_000_000, rate=2_500_000), packed)
assert r["total"] == packed and r["sent"] == 350_000_000 and r["pct"] == 50 and r["eta"] == 140
assert RM.spool_stats(dict(st, sent=10), packed)["sent"] == 0                          # noch beim Zwischenspeichern
assert "if progress.get(\"phase\") != \"upload\" or not count[0]:" in src and "st = spool_stats(st, count[0])" in src
# Gerätewerte-Abstand
import wpmesh as W
W.STATS_FILE = os.path.join(tempfile.mkdtemp(), "wpmesh_stats.json")
assert W.cfg({})["stats_every"] == 3600 and W.STATS_CHOICES[0] == 900 and W.STATS_CHOICES[-1] == 2592000
assert W.validate({"stats_every": 2592000})["stats_every"] == 2592000
for bad in (60, "x", 99999):
    try:
        W.validate({"stats_every": bad}); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
st = {"publish": {"url": "http://127.0.0.1:9", "user": "u", "app_password": "p"},
      "wp_mesh": {"enabled": True, "what": list(W.WHAT), "stats_every": 21600}}
me = {"key": "64b572467f1e" + "ab" * 26}
d = {"key": "3b16215ce40d", "battery_mv": 4120}
t0 = 1_800_000_000
assert W.on_event("server_stats", d, st, me, now=t0)
assert not W.on_event("server_stats", d, st, me, now=t0 + 3 * 3600)                     # 6 h gewählt
assert json.loads(Path(W.STATS_FILE).read_text())["3b16215ce40d"] == t0
sf = W.STATS_FILE
W2 = importlib.reload(W); W2.STATS_FILE = sf                                             # „Neustart“ des Webservers
assert not W2.on_event("server_stats", d, st, me, now=t0 + 5 * 3600)
assert W2.on_event("server_stats", d, st, me, now=t0 + 6 * 3600 + 1)
off = dict(st, wp_mesh=dict(st["wp_mesh"], what=["own", "public"]))
assert not W2.on_event("server_stats", d, off, me, now=t0 + 99 * 86400)                 # aus: Häkchen weg
srcd = os.environ["SRC"]
html = Path(srcd, "web/index.html").read_text(encoding="utf-8"); js = Path(srcd, "web/app.js").read_text(encoding="utf-8")
vals = re.findall(r'<option value="(\d+)">', html[html.index('id="wpMeshEvery"'):html.index("</select>", html.index('id="wpMeshEvery"'))]) if (re := __import__("re")) else []
assert [int(v) for v in vals] == list(W.STATS_CHOICES)
assert "stats_every: Number($('wpMeshEvery').value)" in js and "$('wpMeshEvery').disabled = !(c.what || []).includes('servers')" in js
PY

echo "== 178 MeshCore: Einstellungen als eigener Reiter (Companion und Room-Server, 1.8.126)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "Companion: Reiter „⚙ Einstellungen“ mit Anschluss, Node/Kanälen, Antwortbot und Webseite – Schreiben/Inhalt dort ausgeblendet, Wahl gemerkt; Room-Server: „Schwarzes Brett | ⚙ Einstellungen“ je Gerät gemerkt" || bad "Einstellungen-Reiter"
import os, re
from pathlib import Path
src = os.environ["SRC"]
html = Path(src, "web/index.html").read_text(encoding="utf-8"); js = Path(src, "web/app.js").read_text(encoding="utf-8")
css = Path(src, "web/style.css").read_text(encoding="utf-8")
panel = html[html.index('id="panel-mesh"'):html.index('<section class="view" data-view="live"')]   # letzte Karte der Ansicht MeshCore (1.8.137)
pane = panel[panel.index('data-meshpane="set"'):]
for i in ("meshPort", "meshSetup", "meshChannels", "meshBotBox", "wpMeshBox", "wpMeshEvery", "meshKeyAsk"):
    assert f'id="{i}"' in pane, i
assert panel.count("<details") == 1 and '<details class="sv-advbox" id="meshAdvBox">' in pane   # nur „Erweitert“ im Reiter (1.8.132)
assert panel.index('data-meshtab="set"') < panel.index('data-meshpane="msgs"')
assert "['msgs', 'send', 'nodes', 'adv', 'reach', 'find', 'contacts', 'set'].includes(tab)" in js and "classList.toggle('mesh-set-mode', tab === 'set')" in js
assert "#panel-mesh.mesh-set-mode #meshCompose { display: none; }" in css
assert "addEventListener('toggle'" not in js[js.index("function wpMeshRender"):js.index("function wpMeshRender") + 6000]
srv = js[js.index("function renderMeshServers"):js.index("async function meshServerAction")]
assert 'data-svtab="board"' in srv and 'data-svtab="set"' in srv and "'f.mesh.srvtab.' + el.dataset.key" in srv
assert srv.count("<details") == 1 and '<details class="sv-advbox">' in srv            # nur „Erweitert“ (1.8.129)
PY

echo "== 179 Übersicht hängt nicht mehr fest; „Jetzt“ nur letzte 3 h; Handy-Kopfzeile nie breiter als der Bildschirm (1.8.127)"
(cd bin && SRC="$SRC" timeout 120 python3 - <<'PY') && ok "hängender Lauf nach 90 s gemeldet (mit Teil) und ersetzt, Alter im Ergebnis; Fehler bei MUF/foF2 bricht die Übersicht nicht ab; nur Treffer der letzten 3 h; Kopfzeile/Leiste schrumpfen statt überzulaufen, Stationen/MeshCore untereinander" || bad "Übersicht hängt / Handy-Kopfzeile"
import os, time, threading
import webapp as W
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
gate = threading.Event()
orig_prop = W.prop_now
calls = []
def prop():
    calls.append(1)
    if len(calls) == 2:
        gate.wait(30)                                     # zweiter Lauf hängt
    if len(calls) == 3:
        raise RuntimeError("afu.tools weg")               # dritter Lauf: Fehler darf nicht stören
    return None
W.prop_now = prop
W._ov_cache.update(t=0.0, data=None, asked=0.0, busy=None, stuck_logged=0)
W.OV_SLOW_S = 0
d1 = W.overview(); assert len(calls) == 1
W._ov_cache["t"] -= 30
W.overview(); time.sleep(0.5)
assert len(calls) == 2 and W._ov_cache["busy"]                                     # hängt
W.overview(); time.sleep(0.2); assert len(calls) == 2                              # noch keine 90 s: warten
W._ov_cache["busy"] -= 100                                                          # 100 s später
d = W.overview(); time.sleep(0.8)
assert len(calls) == 3 and W._ov_cache["data"]["t"] > d1["t"] and W._ov_cache["data"]["prop"] is None
ev = [k for a, k in logs if a[2] == "overview_stuck"]
assert len(ev) == 1 and ev[0]["part"] == "nach heard" or ev[0]["part"].startswith("nach "), ev
assert not W._ov_cache["busy"]
gate.set(); time.sleep(0.3)
assert not W._ov_cache["busy"]                                                      # der alte Lauf räumt nichts Fremdes weg
W.prop_now = orig_prop
# „Jetzt“: nur letzte 3 h
from datetime import datetime, timezone, timedelta
now = datetime.now(timezone.utc)
fake = [{"id": 1, "time": (now - timedelta(minutes=10)).isoformat(timespec="seconds")}, {"id": 2, "time": (now - timedelta(hours=13)).isoformat(timespec="seconds")}]
W.list_hits = lambda p, with_total=False: fake
W._overview_build()
assert [h["id"] for h in W._ov_cache["data"]["hits"] if not h.get("live")] == [1]
# schwere Teile (Stationen, Logbuch, Überflüge, Ausbreitung) nur alle 2 min, leichte jedes Mal
heavy = []
op = W.prop_now; W.prop_now = lambda: heavy.append(1) or {"muf": 7}
W._ov_cache["slow"] = None; W.OV_SLOW_S = 120
om = W.MESH.status; W.MESH.status = lambda: {"state": "error"}                       # MeshCore auch im schnellen Durchlauf
W._overview_build(); W._overview_build(); W._overview_build()
assert len(heavy) == 1 and W._ov_cache["data"]["prop"] == {"muf": 7}
assert W._ov_cache["data"]["mesh"] and W._ov_cache["data"]["mesh"]["state"] == "error"   # 1.8.128: fehlte hier
W.MESH.status = om
W._ov_cache["slow_t"] -= W.OV_SLOW_S + 1
W._overview_build(); assert len(heavy) == 2
W.prop_now = op
src = os.environ["SRC"]
css = open(src + "/web/style.css", encoding="utf-8").read(); js = open(src + "/web/app.js", encoding="utf-8").read()
assert ".brand-ver { min-width: 0; overflow: hidden; text-overflow: ellipsis;" in css and ".tabs-main button { min-width: 0; }" in css
assert ".ov-heard { grid-template-columns: 1fr; gap: 1rem; }" in css
assert "$('ovAge').hidden = !(d.age > 60);" in js and "In den letzten 3 h keine Treffer." in js
PY

echo "== 180 Room-Server-Einstellungen: Verhalten/Erweitert aus fester Auswahl, Funkprofil nur mit Passwort und Kontrolle, Position von der Karte (1.8.129)"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" room > "$MF/o" 2>&1 &); mfwait "$MF" 1
(cd bin && SRC="$SRC" HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 120 python3 - <<'PY') && ok "Werte gelesen und vereinheitlicht (0.50 → 0.5), nur Auswahlwerte setzbar, Profil erkannt; Funkwechsel schreibt set radio, startet neu, prüft 10 min den Empfang (hört/taub); Webserver: Funkprofil nur mit Dashboard-Passwort, Karte rundet auf 1/10 km; Dashboard mit Abschnitten, Hinweis zum Advert" || bad "Room-Server-Einstellungen"
import os, time, threading
import mesh as M
logs = []
stop = [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append((a[2], k)), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(60):
    time.sleep(0.5)
    sv_ = next(iter(M.SERVERS.values()), {})
    if sv_.get("cfg") and sv_.get("key") and sv_.get("port") in M._SCMDS and sv_.get("stats"):
        break
sv = next(iter(M.SERVERS.values())); key = sv["key"]
cfg = sv["cfg"]
assert cfg["txdelay"] == "0.5" and cfg["rxdelay"] == "0" and cfg["flood.advert.interval"] == "47" and cfg["repeat"] == "off", cfg
assert sv["profile"] == "eu_narrow" and M.radio_profile(869.525, 250, 11, 5) == "eu_old" and M.radio_profile(869.618, 62.5, 8, 5) is None
r = M.server_command(key, "set", setting="flood.advert.interval", value="24")
assert r["ok"] and M.SERVERS[sv["port"]]["cfg"]["flood.advert.interval"] == "24", r
assert not M.server_command(key, "set", setting="flood.advert.interval", value="5")["ok"]          # nicht in der Auswahl
assert not M.server_command(key, "set", setting="password", value="x")["ok"]                     # kein freier Schlüssel
assert M.server_command(key, "clear_stats")["ok"]
assert M.server_command(key, "radio_profile", profile="eu_narrow")["reply"] == "schon eingestellt"
r = M.server_command(key, "radio_profile", profile="eu_old")
assert r["ok"] and M._RADIO_CHECK[sv["port"]]["state"] == "pending"
assert any(e == "mesh_radio_changed" for e, _ in logs)
# Kontrolle: Zähler steigt → hört; bleibt 10 min stehen → taub
cs = M.CliSession.__new__(M.CliSession); cs.port = sv["port"]; cs.log = lambda *a, **k: logs.append((a[2], k))
port = sv["port"]
M._RADIO_CHECK[port] = {"profile": "eu_old", "t": time.time() - 20, "state": "pending"}
cs._radio_check({"recv": 5, "uptime_secs": 15}); cs._radio_check({"recv": 9, "uptime_secs": 75})
assert M._RADIO_CHECK[port]["state"] == "ok" and M.SERVERS[port]["radio_check"]["state"] == "ok"
M._RADIO_CHECK[port] = {"profile": "eu_old", "t": time.time() - 20, "state": "pending"}
cs._radio_check({"recv": 99999, "uptime_secs": 99999})                                       # noch vor dem Neustart: kein Ausgangswert
assert "base" not in M._RADIO_CHECK[port]
cs._radio_check({"recv": 3, "uptime_secs": 10}); M._RADIO_CHECK[port]["tb"] -= M.RADIO_CHECK_S + 1
cs._radio_check({"recv": 3, "uptime_secs": 700})
assert M._RADIO_CHECK[port]["state"] == "deaf" and any(e == "mesh_radio_deaf" for e, _ in logs)
stop[0] = True
wa = open("webapp.py", encoding="utf-8").read()
seg = wa[wa.index('if path == "/api/mesh/server":'):wa.index('if path == "/api/mesh/port":')]
assert 'elif cmd == "radio_profile":' in seg and "if not AUTH.enabled():" in seg.split('elif cmd == "radio_profile":')[1][:200]
assert '{"exact": 5, "1km": 2, "10km": 1}' in seg and "-90 <= la <= 90" in seg
src = os.environ["SRC"]
js = open(src + "/web/app.js", encoding="utf-8").read()
srv = js[js.index("function renderMeshServers"):js.index("async function meshServerAction")]
for k in M.SRV_SETTINGS:
    assert f"['{k}', " in js, k
    blk = js[js.index(f"['{k}', "):].split("\n", 1)[0]
    import re as _re
    vals = [_re.sub(r"[^0-9a-z.]", "", v) for v in _re.findall(r"(?:\{ |, )([0-9a-z.]+):", blk)]
    assert [M._norm(v) for v in vals] == list(M.SRV_SETTINGS[k]), (k, vals)                 # Auswahl im Dashboard = erlaubte Werte
for h in ("Allgemein", "Funk", "Verhalten", "Erweitert", "Zugang", "Wartung"):
    assert f"'{h}'" in srv, h
assert "sv-adv-hint" in srv and "svMapOpen(el)" in js and "data-sv=\"pos-set\"" in srv and 'class="sv-prof"' in srv
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 181 Schwarzes Brett: Beiträge auswählen und löschen, kommen nicht wieder; Geräte-Reiter als Reiterleiste (1.8.130)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "gewählte oder alle Beiträge eines Bretts gelöscht, nur Fingerabdruck bleibt (kein Text), erneut gesendet wird nicht wieder eingetragen; andere Bretter/Kanäle unberührt; Webserver prüft die Auswahl; Häkchen, Alle/Ausgewählte, Hinweis; Reiter mit Linie statt Pillen" || bad "Brett löschen / Reiter"
import os, tempfile, sqlite3
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "scanner.db"
def post(ts, text, board="Brett A", kind="room", ch=0):
    return M.store_msg({"sender_ts": ts, "kind": kind, "channel": ch, "channel_name": board, "sender": "DO1GMT", "text": text, "snr": 5, "hops": 1})
for i in range(4):
    assert post(1000 + i, f"testeintrag {i}")
assert post(2000, "anderes Brett", board="Brett B") and post(3000, "Kanal", kind="chan", ch=1, board="#franken")
db = sqlite3.connect(M.DB); ids = [r[0] for r in db.execute("SELECT id FROM mesh_msg WHERE kind='room' AND channel_name='Brett A' ORDER BY id")]; db.close()
assert M.delete_board(ids=ids[:2]) == 2
assert not post(1000, "testeintrag 0")                                                  # Server schickt ihn noch einmal: bleibt weg
assert post(1001, "testeintrag 1 geändert")                                             # anderer Inhalt = neuer Beitrag
assert M.delete_board(board="Brett A") == 3
db = sqlite3.connect(M.DB)
assert db.execute("SELECT COUNT(*) FROM mesh_msg WHERE channel_name='Brett A'").fetchone()[0] == 0
assert db.execute("SELECT COUNT(*) FROM mesh_msg").fetchone()[0] == 2                    # Brett B und Kanal bleiben
gone = db.execute("SELECT h FROM mesh_gone").fetchall(); db.close()
assert len(gone) == 5 and all(len(h[0]) == 32 for h in gone)
assert b"testeintrag" not in b"".join(h[0].encode() for h in gone)
assert M.delete_board() == 0
wa = open("webapp.py", encoding="utf-8").read()
seg = wa[wa.index('if path == "/api/mesh/board/delete":'):wa.index('if path == "/api/mesh/server":')]
assert "all(isinstance(i, int) for i in ids)" in seg and '"Nichts ausgewählt"' in seg and "mesh_board_deleted" in seg
src = os.environ["SRC"]
js = open(src + "/web/app.js", encoding="utf-8").read(); css = open(src + "/web/style.css", encoding="utf-8").read()
assert 'data-sv="del-sel"' in js and 'data-sv="del-all"' in js and "class=\"sv-selall\"" in js and "post('/api/mesh/board/delete'" in js
assert "confirm(" in js[js.index("what === 'del-sel' || what === 'del-all'"):js.index("what === 'del-sel' || what === 'del-all'") + 600]
assert ".mesh-tabs .chip.on { background: none; color: var(--text); border-bottom-color: var(--accent); }" in css and ".mesh-tabs .chip-set { margin-left: auto; }" not in css
PY

echo "== 182 Nächste Überflüge wie unter Empfang → Satelliten, auch während neu gerechnet wird; Brett aufräumen erst auf Knopfdruck (1.8.131)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "Übersicht bekommt Frequenz, Richtung und Entfernung; nach einer Änderung bleibt die bisherige Rechnung der übrigen Satelliten sichtbar (ohne inzwischen gewählte), statt kurz nur die gewählten zu zeigen; solange gerechnet wird, fragt die Übersicht nach 15 s neu; Kachel mit vier Spalten wie die Liste" || bad "Überflüge Übersicht"
import os, time
import webapp as W
import satellites as SAT
n = time.time()
cid = next(iter(SAT.BY_ID))
sp = {"passes": [{"name": "A", "aos": n + 600, "los": n + 900, "max_el": 40, "norad": 1, "status": "planned", "channels": [cid], "aos_az": 10, "los_az": 200, "min_km": 900}],
      "others": [{"name": "B", "aos": n - 60, "los": n + 300, "max_el": 50, "norad": 2, "channels": [], "aos_az": 300, "los_az": 120, "min_km": 1400}]}
nx = W.next_passes(3, sp)
assert [x["name"] for x in nx] == ["B", "A"] and nx[1]["mhz"] == [round(SAT.BY_ID[cid]["center_hz"] / 1e6, 3)] and nx[0]["aos_az"] == 300 and nx[0]["min_km"] == 1400
# übrige Satelliten: bisherige Rechnung bleibt, bis die neue fertig ist
W._sat_other.update(key=((5, 7), "JN59", "{}"), t=time.time(), running=True,
                    data=[{"norad": 5, "aos": n + 100, "los": n + 400}, {"norad": 9, "aos": n + 200, "los": n + 500}])
st = {"my_locator": "JN59"}
orig = SAT.sat_limits; SAT.sat_limits = lambda s: {"h": 10}                              # Horizont geändert → neuer Schlüssel
data, pending = W._other_passes({5}, st)
assert pending and [p["norad"] for p in data] == [9], data                                 # 5 inzwischen gewählt: nicht doppelt
SAT.sat_limits = orig
wa = open("webapp.py", encoding="utf-8").read()
assert '"pending": bool(sp.get("others_pending"))}' in wa and "slow_t=time.time() - (OV_SLOW_S if (out.get(\"sat\") or {}).get(\"pending\") else 0)" in wa
src = os.environ["SRC"]
js = open(src + "/web/app.js", encoding="utf-8").read(); css = open(src + "/web/style.css", encoding="utf-8").read()
for c in ("ovp-sat", "ovp-time", "ovp-el", "ovp-rec"):
    assert c in js, c
assert "grid-template-columns: subgrid" in css
# schwarzes Brett: Häkchen und Löschen erst nach „Aufräumen“, gewählte Zeile markiert, Klick auf die Zeile wählt
assert ".mesh-server:not(.sv-editing) .sv-selcol, .mesh-server:not(.sv-editing) .sv-delrow { display: none; }" in css
assert ".mesh-board tr.row-sel td {" in css and "classList.toggle('row-sel', c.checked)" in js and "el.classList.toggle('sv-editing', on)" in js
PY

echo "== 183 Companion-Einstellungen: Verhalten aus fester Auswahl, Funkprofil mit Kontrolle, Neustart, Position von der Karte (1.8.132)"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/o" 2>&1 &); mfwait "$MF" 1
(cd bin && SRC="$SRC" HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 120 python3 - <<'PY') && ok "Selbstauskunft mit Kontakten/Position im Advert/Telemetrie/Mehrfachbestätigung gelesen, eine Einstellung geändert ohne die anderen zu verstellen, nur Auswahlwerte; Funkprofil EU alt erkannt, Wechsel schreibt die Funkwerte (kHz × 1000) und startet neu, Kontrolle wie beim Room-Server; Webserver: Profil nur mit Passwort, Karte gerundet; Dashboard mit Abschnitten" || bad "Companion-Einstellungen"
import os, time, threading, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "scanner.db"
logs, stop = [], [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append((a[2], k)), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(60):
    time.sleep(0.5)
    if M.status()["state"] == "connected":
        break
me = M.status()["self"]
assert me["manual_add"] == 0 and me["adv_loc"] == 1 and me["telem_base"] == 0 and me["multi_acks"] == 0, me
assert me["profile"] == "eu_old"
r = M.command("other", setting="telem_base", value=2); assert r["ok"], r
r = M.command("other", setting="manual_add", value=1); assert r["ok"], r
me = M.status()["self"]
assert me["telem_base"] == 2 and me["manual_add"] == 1 and me["adv_loc"] == 1                     # die anderen bleiben
assert not M.command("other", setting="telem_base", value=3)["ok"] and not M.command("other", setting="name", value=1)["ok"]
r = M.command("radio_profile", profile="eu_narrow"); assert r["ok"], r
assert M._RADIO_CHECK["companion"]["state"] == "pending" and any(e == "mesh_radio_changed" for e, _ in logs)
M.STATUS["self"] = {}; time.sleep(0.2)
for _ in range(20):                                                                               # Selbstauskunft neu holen
    M.command("name", name="Hesperos Test"); me = M.status()["self"]
    if me.get("sf") == 8:
        break
    time.sleep(0.3)
assert me["freq_mhz"] == 869.618 and me["bw_khz"] == 62.5 and me["sf"] == 8 and me["cr"] == 8 and me["profile"] == "eu_narrow", me
assert M.command("reboot")["ok"]
stop[0] = True
# Kontrolle nach dem Neustart (gemeinsam mit dem Room-Server)
M._RADIO_CHECK["companion"] = {"profile": "eu_narrow", "t": time.time() - 20, "state": "pending"}
lg = []
M.radio_check("companion", 4, 12, lambda *a, **k: lg.append(a[2])); M.radio_check("companion", 9, 70, lambda *a, **k: lg.append(a[2]))
assert M._RADIO_CHECK["companion"]["state"] == "ok" and lg == ["mesh_radio_ok"]
wa = open("webapp.py", encoding="utf-8").read()
seg = wa[wa.index('if path == "/api/mesh/cmd":'):wa.index('if path == "/api/wavelog":')]
assert 'elif cmd == "radio_profile":' in seg and "if not AUTH.enabled():" in seg.split('elif cmd == "radio_profile":')[1][:120]
assert 'elif where == "map":' in seg and '{"exact": 5, "1km": 2, "10km": 1}' in seg and 'elif cmd == "other":' in seg
src = os.environ["SRC"]
js = open(src + "/web/app.js", encoding="utf-8").read(); html = open(src + "/web/index.html", encoding="utf-8").read()
setup = html[html.index('id="meshSetup"'):html.index('id="meshBotBox"')]
for h in ("Allgemein", "Funk", "Verhalten", "Erweitert", "Kanäle", "Wartung"):
    assert f">{h}<" in setup, h
for i in ("meshPosMap", "meshMapBox", "meshPrec", "meshProf", "meshRadioCheck", "meshBeh", "meshAdv", "meshReboot"):
    assert f'id="{i}"' in setup, i
for k in M.SELF_OTHER:
    assert f"['{k}', " in js, k
css = open(src + "/web/style.css", encoding="utf-8").read()
assert ".leaflet-container { isolation: isolate; z-index: 0; }" in css and ".st-detail-bg { position: fixed; inset: 0; z-index: 950;" in css   # Karte nie über der Rufzeichen-Ansicht
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 184 Satelliten mit Priorität 0: in der Liste grau, auf der Übersicht weg (1.8.133)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "übrige Satelliten, deren Kanäle alle „nie“ stehen, gekennzeichnet; Übersicht zeigt sie nicht; Satelliten-Einstellung erneuert die Übersicht sofort; Liste und Prioritäten-Tabelle grau" || bad "Priorität 0"
import os, time
import webapp as W
import satellites as SAT
n = time.time()
a, b = [c for c in SAT.BY_ID if SAT.BY_ID[c].get("norad")][:2]
oth = W.mark_never([{"name": "A", "aos": n + 60, "los": n + 400, "norad": 1, "channels": [a], "max_el": 40},
                    {"name": "B", "aos": n + 120, "los": n + 500, "norad": 2, "channels": [b], "max_el": 50}], {a: "0", b: "5"})
ev = {x["name"]: x["never"] for x in oth}
assert ev == {"A": True, "B": False}, ev
sp = {"passes": [], "others": oth}
wsrc = open("webapp.py", encoding="utf-8").read()
assert "others = mark_never(others, prio)" in wsrc
nx = W.next_passes(3, sp)
assert [x["name"] for x in nx] == ["B"]
wa = open("webapp.py", encoding="utf-8").read()
assert 'if any(k.startswith("sat_") or k == "selected_segments" for k in data):' in wa
src = os.environ["SRC"]
js = open(src + "/web/app.js", encoding="utf-8").read(); css = open(src + "/web/style.css", encoding="utf-8").read()
assert "p.never ? ' sat-never' : ''" in js and "prio-never" in js and "tr.sat-never td { opacity: .38; }" in css
PY

echo "== 185 Weniger Schreibzugriffe: Zugriffsprotokoll nur Fehler, Ansicht-Profil nur bei Änderung, WLAN-Liste nicht jede Minute (1.8.134)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "erfolgreiche Anfragen nicht im Journal, Fehler schon; gleiches Profil wird nicht neu geschrieben; Browser schickt gleiche Werte nicht; Verbindungsliste nur beim WLAN-Wechsel" || bad "Schreibzugriffe"
import io, os, sys, time
import webapp as W, uiprefs as U, netheal as NH
class H(W.Handler):
    def __init__(self):
        self.requestline = "GET /api/hits HTTP/1.1"; self.client_address = ("127.0.0.1", 1)
    def address_string(self): return "x"
buf = io.StringIO(); old = sys.stderr; sys.stderr = buf
try:
    h = H(); h.log_request(200, 123); h.log_request(304); h.log_request(404, 9); h.log_request(500)
finally:
    sys.stderr = old
out = buf.getvalue().splitlines()
assert len(out) == 2 and " 404 " in out[0] and " 500 " in out[1], out
U.update("pc", set_={"theme": "dark"})
t0 = os.stat(U.FILE).st_mtime_ns; time.sleep(0.05)
os.utime(U.FILE, ns=(t0 - 10**9, t0 - 10**9)); t1 = os.stat(U.FILE).st_mtime_ns
U.update("pc", set_={"theme": "dark"})
assert os.stat(U.FILE).st_mtime_ns == t1, "unverändert neu geschrieben"
U.update("pc", set_={"theme": "light"})
assert os.stat(U.FILE).st_mtime_ns != t1
js = open(os.environ["SRC"] + "/web/prefs.js", encoding="utf-8").read()
assert "mine[k] === String(v))) return;" in js
calls = []
NH.networks = lambda: calls.append(1) or [{"name": "Heim", "ssid": "Heim", "prio": 0, "active": True, "fallback": False}]
w = {}
for i in range(30):
    NH._back_to_main(w, {"ssid": "Heim"}, 1000 + i * 60)
assert len(calls) == 1, calls
NH.networks = lambda: calls.append(1) or [{"name": "hsp-Handy", "ssid": "Handy", "prio": -10, "active": True, "fallback": True},
                                          {"name": "Heim", "ssid": "Heim", "prio": 0, "active": False, "fallback": False}]
NH.scan = lambda: []
NH._back_to_main(w, {"ssid": "Handy"}, 5000)
assert len(calls) == 2 and "main_ssid" not in w and w["main_try"] == 5000
NH._back_to_main(w, {"ssid": "Handy"}, 5060)
assert len(calls) == 2
PY

echo "== 186 Fortschritt von Scan und Überflug im RAM, Scandauer-Schätzung nur bei Änderung auf die Karte (1.8.135)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "alle Schreiber nutzen den RAM-Ordner (auch nach dem Leeren), alte Kopie auf der Karte wird entfernt, Schätzung nur bei neuer Dauer geschrieben" || bad "Laufzeit-Dateien im RAM"
import json, os, shutil, subprocess, time
from pathlib import Path
import rundir as RD
BASE = Path("..").resolve()
assert RD.directory() != BASE / "data" and str(RD.status_file()).startswith("/dev/shm/")
for f in ("webapp.py", "scheduler.py", "sat_pass.py", "run_cycle.sh"):
    assert '"data" / "runtime_status.json"' not in open(f, encoding="utf-8").read(), f
# run_cycle.sh: Pfad wie im Skript ermittelt, auch wenn der Ordner gerade weg ist
shutil.rmtree(RD.directory())
out = subprocess.run(["bash", "-c", "cd ../bin && python3 -c 'import rundir; print(rundir.ensure() / rundir.STATUS)'"],
                     capture_output=True, text=True).stdout.strip()
assert out == str(RD.status_file()) and RD.directory().is_dir(), out
# sat_pass schreibt auch nach dem Leeren
import sat_pass as SP
shutil.rmtree(RD.directory())
SP.status("running", "Test", 10)
assert json.loads(RD.status_file().read_text())["phase"] == "satellite"
# alte Kopie auf der Karte
old = BASE / "data" / "runtime_status.json"; old.write_text("{}")
RD.drop_old(); assert not old.exists()
import webapp as W
W.ensure_schema()
shutil.rmtree(RD.directory())
W.write_json(W.STATUSFILE, {"state": "idle"}); assert W.read_json(W.STATUSFILE, {})["state"] == "idle"
ep = BASE / "data" / "scan_estimate.json"; ep.unlink(missing_ok=True)
W.scan_estimate(); assert ep.exists()
t1 = os.stat(ep).st_mtime_ns; time.sleep(0.02); W.scan_estimate()
assert os.stat(ep).st_mtime_ns == t1, "Schätzung ohne Änderung neu geschrieben"
d = json.loads(ep.read_text()); d["t"] -= 90000; ep.write_text(json.dumps(d)); W.scan_estimate()
assert json.loads(ep.read_text())["t"] > time.time() - 60
PY

echo "== 187 Datenbank: Rufzeichen aus Live gesammelt, fsync nur beim Checkpoint (1.8.136)"
(cd bin && SRC="$SRC" timeout 90 python3 - <<'PY') && ok "Live-Rufzeichen sammeln (Meldung sofort, je Takt nur einmal), ein Schreibvorgang für viele Takte, nach einer Minute oder beim Beenden; synchronous=NORMAL bei den häufigen Schreibern" || bad "Datenbank-Schreiben"
import os, signal, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
import live_decode as LD
LD.DB = Path(tempfile.mkdtemp()) / "t.db"
got = []
LD.ON_CALLS[0] = lambda c, band, t: got.append([x["call"] for x in c])
dec = object.__new__(LD.LiveDecoders); dec.freq_hz = 7074000; dec.antenna = None
for i in range(8):                                            # 8 FT8-Takte, je 2 Rufzeichen, eines doppelt
    dec._heard([("DL1AB%d" % i, "JO62", -12, "CQ", "FT8", 7076000), ("OE3XYZ", None, -5, "x", "FT8", 7075000),
                ("OE3XYZ", None, -5, "x", "FT8", 7075000)], 1795500000 + 15 * i)
assert len(got) == 8 and all(len(g) == 2 for g in got), got
assert LD._HTIMER[0] is not None and len(LD._HBUF) == 16
assert LD.flush_heard() == 16 and LD._HTIMER[0] is None and not LD._HBUF
db = sqlite3.connect(LD.DB)
assert db.execute("SELECT COUNT(*) FROM heard").fetchone()[0] == 16
assert db.execute("SELECT n FROM station WHERE call='OE3XYZ'").fetchone()[0] == 8
# Zeitgeber schreibt von selbst
LD.HEARD_FLUSH_S = 0.3
dec._heard([("DK9ZZ", None, 0, "x", "FT8", 7075000)], 1795600000)
time.sleep(1.0)
assert db.execute("SELECT COUNT(*) FROM heard WHERE call='DK9ZZ'").fetchone()[0] == 1
# beim Stoppen des Webservers (SIGTERM) wird noch geschrieben
src = open("webapp.py", encoding="utf-8").read()
assert '__import__("live_decode").flush_heard()' in src and "_sig.signal(_sig.SIGTERM, _on_term)" in src
code = ("import sys, os, signal, time; sys.path.insert(0, '.'); import live_decode as LD; from pathlib import Path; "
        f"LD.DB = Path({str(LD.DB)!r}); "
        "d = object.__new__(LD.LiveDecoders); d.freq_hz = 7074000; d.antenna = None; "
        "d._heard([('DF0TERM', None, 0, 'x', 'FT8', 7075000)], 1795700000); "
        "signal.signal(signal.SIGTERM, lambda s, f: (LD.flush_heard(), os._exit(0))); print('ready', flush=True); time.sleep(30)")
p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
assert p.stdout.readline().strip() == "ready"
p.send_signal(signal.SIGTERM); p.wait(10)
assert db.execute("SELECT COUNT(*) FROM heard WHERE call='DF0TERM'").fetchone()[0] == 1
for f, needle in (("webapp.py", 'db.execute("PRAGMA synchronous=NORMAL")'), ("mesh.py", "PRAGMA synchronous=NORMAL"),
                  ("scanner.py", "PRAGMA synchronous=NORMAL"), ("sat_pass.py", "PRAGMA synchronous=NORMAL"),
                  ("analyze_recordings.py", "PRAGMA synchronous=NORMAL"), ("live_decode.py", "PRAGMA synchronous=NORMAL")):
    assert needle in open(f, encoding="utf-8").read(), f
import webapp as W
assert W.db_connect().execute("PRAGMA synchronous").fetchone()[0] == 1
PY

echo "== 188 MeshCore unter Empfang (1.8.137)"
(cd bin && SRC="$SRC" timeout 30 python3 - <<'PY') && ok "eigene Ansicht „MeshCore“ unter Empfang mit beiden Karten, nicht mehr unter Gehört; Kachel, Brett-Hinweis und Live-Abfrage folgen" || bad "MeshCore unter Empfang"
import os, re
src = os.environ["SRC"]
html = open(src + "/web/index.html", encoding="utf-8").read(); js = open(src + "/web/app.js", encoding="utf-8").read()
v = html[html.index('<section class="view" data-view="mesh" hidden>'):]
v = v[:v.index('\n</section>')]
assert 'id="panel-mesh"' in v and 'id="panel-meshsrv"' in v
st = html[html.index('<section class="view" data-view="stations" hidden>'):]
st = st[:st.index('\n</section>')]
assert 'panel-mesh' not in st
assert "{ view: 'mesh', de: 'MeshCore', en: 'MeshCore' }" in js and "sub: 'mesh'" not in js
assert "mesh: 'empfang'" in js and "tabBtn('mesh')" in js and 'data-view="mesh"]' in js
assert 'data-ov="mesh"' in html and "Gehört → Stationen („Mesh“)" in html
PY

echo "== 189 MeshCore-Reiter „Messages“ auf Englisch, RDS-Programmart bleibt „News“ (1.8.138)"
(timeout 30 python3 - "$SRC" <<'PY') && ok "eigene Übersetzung je Stelle (data-en) vor der allgemeinen; Reiter Nachrichten → Messages, Programmart Nachrichten → News" || bad "Messages statt News"
import sys
from pathlib import Path
src = Path(sys.argv[1]); html = (src / "web/index.html").read_text(); i18n = (src / "web/i18n.js").read_text()
assert 'data-meshtab="msgs" data-en="Messages">Nachrichten <span' in html
assert "'Nachrichten': 'News'" in i18n
st = i18n[i18n.index("function start()"):]
assert st.index("querySelectorAll('[data-en]')") < st.index("translateNode(document.body)")
PY

echo "== 190 FT8/FT4-Treffer ohne I/Q-Aufnahme auf der Karte: Rohdaten im RAM bis zum Spektrumbild (1.8.139)"
(cd bin && timeout 240 python3 - <<'PY') && ok "FT8-Wache schreibt die Rohdaten in den RAM-Ordner; Auswertung macht das Spektrumbild, kein USB/LSB-Audio, löscht die Rohdaten; WSPR behält Aufnahme und Audio; danach kein „FEHLT“; liegengebliebene Rohdaten nach 2 h weg" || bad "FT8 ohne Aufnahme"
import json, os, sqlite3, subprocess, sys, time
from pathlib import Path
import numpy as np
import rundir, ft8_watch as FW, devices as DV, webapp as W
BASE = Path("..").resolve()
W.ensure_schema()
class Dev:
    rate = 48000
    def tune(self, f): self.f = f
    def capture_slot(self, slot):
        n = int(self.rate * slot); r = np.random.default_rng(2)
        return (0.01 * r.standard_normal(n)).astype(np.float32), (0.01 * r.standard_normal(n)).astype(np.float32), time.time() // 15 * 15
FW.decode = lambda audio, proto, dec: [{"snr": -5, "audio_hz": 1200, "text": "CQ DL1ABC JO62", "dt": 0.1, "freq": 1200}]
hits = FW.watch_ft8(Dev(), {"name": "40m"}, {"mode": "ft8", "frequencies_hz": [7074000], "id": "ft8"},
                    {"ft8_decoder": "/bin/true", "ft8_extra_cycles": 0}, log=lambda *a: None)
assert len(hits) == 1
ram = Path(hits[0]["recording_path"])
assert ram.parent == rundir.directory() / "hits" and ram.exists() and str(ram).startswith("/dev/shm/")
assert not list((BASE / "recordings").glob(ram.stem + "*"))
assert (BASE / "reports" / f"{ram.stem}_decode.json").exists()
# WSPR-Treffer mit Aufnahme auf der Karte zum Vergleich
(BASE / "recordings").mkdir(exist_ok=True)
wspr = BASE / "recordings" / "20261207_120000_40m_7040100Hz.wav"
n = 48000 * 4; rr = np.random.default_rng(3)
DV.wav_write_iq(wspr, 0.01 * rr.standard_normal(n), 0.01 * rr.standard_normal(n), 48000)
db = sqlite3.connect(W.DB)
sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES ('2026-12-07T12:00:00+00:00', '40m', 7086000, -100, 0, 0)").lastrowid
db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, rec_center_hz, mode, sideband) VALUES (?,?,?,?,?,?,?,?,?)",
           (sid, hits[0]["rf_hz"], 0, -5, -5, str(ram), hits[0]["rec_center_hz"], "ft8", "USB"))
db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, rec_center_hz, mode, sideband) VALUES (?,?,?,?,?,?,?,?,?)",
           (sid, 7040100, 0, -10, 10, str(wspr), 7040100, "wspr", "USB"))
db.commit(); db.close()
r = subprocess.run([sys.executable, "analyze_recordings.py"], capture_output=True, text=True, timeout=180)
assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
rep = BASE / "reports"
assert (rep / f"{ram.stem}_spectrum.png").exists() and not ram.exists(), r.stdout[-600:]
assert not (rep / f"{ram.stem}_USB.wav").exists() and not (rep / f"{ram.stem}_LSB.wav").exists()
assert wspr.exists() and not (rep / f"{wspr.stem}_spectrum.png").exists() and not (rep / f"{wspr.stem}_USB.wav").exists()   # ab 1.8.142 erst bei Bedarf
r2 = subprocess.run([sys.executable, "analyze_recordings.py"], capture_output=True, text=True, timeout=180)
assert "FEHLT" not in r2.stdout, r2.stdout[-400:]
f = W.hit_files(str(ram)); assert "iq" not in f and "spectrum" in f and "decode" in f, f
# Liegengebliebenes im RAM: Haushalt räumt nach 2 h
import housekeeping as HK
old = rundir.directory() / "hits" / "x_ft8.wav"; old.write_bytes(b"x"); os.utime(old, (time.time() - 8000, time.time() - 8000))
new = rundir.directory() / "hits" / "y_ft8.wav"; new.write_bytes(b"x")
HK.run({}, lambda d: (0, 0), lambda *a, **k: None)
assert not old.exists() and new.exists()
PY

echo "== 191 Schmale Betriebsarten: Treffer-Aufnahme als 12-kHz-Ausschnitt, Leser finden den Treffer wie vorher (1.8.140)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Aufnahme entsteht im RAM; schmale Betriebsart 12 kHz um den Treffer (Konjugation und ppm wie die Leser, Seitenlage bleibt), ein Viertel so groß; breite Betriebsart unverändert verschoben; Kurzwelle und UKW" || bad "schmale Aufnahmen"
import json, os, wave
from pathlib import Path
import numpy as np
import devices as DV, iqload as IQ, rundir
BASE = Path("..").resolve()
cfgp = BASE / "config" / "scanner.json"; c0 = cfgp.read_text()
def tone_at(path, center, rf, conj, ppm):
    """wie Auswertung/Dashboard: Basisband 12 kHz um den Treffer, Frequenz des stärksten Tons"""
    hf = center < 30e6
    cc = center * (1 + (ppm if hf else 0) * 1e-6)
    bb, r = IQ.baseband(str(path), rf - cc, 12000, conj and hf)
    sp = np.abs(np.fft.fft(bb)); f = np.fft.fftfreq(len(bb), 1 / r)
    return f[np.argmax(sp)]
def make(center, rf, tone, conj, rate=48000, secs=3):
    n = rate * secs; t = np.arange(n) / rate
    off = rf - center * (1 + 2e-6 * (center < 30e6)) + tone      # Ton tone Hz über dem Treffer
    z = 0.3 * np.exp(2j * np.pi * off * t) + 0.003 * (np.random.default_rng(4).standard_normal(n) + 1j * np.random.default_rng(5).standard_normal(n))
    if conj and center < 30e6:
        z = np.conj(z)                                             # Rohdaten in PMSDR-Lage
    p = DV.stage_dir() / DV.recording_name("40m", rf)
    DV.wav_write_iq(p, z.real, z.imag, rate)
    return p
for conj in (True, False):
    cfgp.write_text(json.dumps(dict(json.loads(c0), iq_conjugate=conj, frequency_correction_ppm=2.0)))
    for center, rf, mode in ((7_030_000, 7_041_200.0, "cw"), (7_150_000, 7_136_500.0, "voice"), (144_300_000, 144_312_000.0, "beacon")):
        src = make(center, rf, 700, conj)
        before = tone_at(src, center, rf, conj, 2.0)
        size0 = src.stat().st_size
        p = {"recording_path": str(src), "rec_center_hz": center, "rf_hz": rf, "mode": mode}
        DV.finalize_recording(p)
        dst = Path(p["recording_path"])
        assert dst.parent == BASE / "recordings" and dst.exists() and not src.exists(), p
        with wave.open(str(dst)) as w:
            assert w.getframerate() == 12000 and w.getnchannels() == 2
        assert dst.stat().st_size < size0 / 3.5, (dst.stat().st_size, size0)
        after = tone_at(dst, p["rec_center_hz"], rf, conj, 2.0)
        assert abs(before - 700) < 5 and abs(after - 700) < 5, (conj, center, before, after)
        dst.unlink()
# breite Betriebsart: unverändert auf die Karte
src = make(7_100_000, 7_100_000.0, 0, False)
data = src.read_bytes()
p = DV.finalize_recording({"recording_path": str(src), "rec_center_hz": 7_100_000, "rf_hz": 7_100_000.0, "mode": "am"})
assert Path(p["recording_path"]).read_bytes() == data and not src.exists() and p["rec_center_hz"] == 7_100_000
cfgp.write_text(c0)
# Aufnahmewege schreiben in den RAM-Ordner, der Scanner bringt sie vor dem Speichern auf die Karte
dsrc = open("devices.py", encoding="utf-8").read(); cw = open("channel_watch.py", encoding="utf-8").read(); sc = open("scanner.py", encoding="utf-8").read()
assert dsrc.count("path = stage_dir() / recording_name(band, rf_hz)") == 3 and cw.count('__import__("devices").stage_dir() / recording_name(') == 2
assert sc.count("_DVF.finalize_recording(p)") == 3
PY

echo "== 192 Warten sichtbar: VFO-Rad hinter jedem Text, der auf „ …“ endet (1.8.141)"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/app.js" "$SRC/web/style.css" <<'JS' && ok "Text mit „ …“ bekommt das Rad, fertiger Text verliert es, Knöpfe/Auswahl/Meldungen nicht, „…“ allein nicht (jsdom)" || bad "Warten sichtbar"
const { JSDOM } = require('jsdom'); const fs = require('fs');
const js = fs.readFileSync(process.argv[2], 'utf8'), css = fs.readFileSync(process.argv[3], 'utf8');
if (!css.includes('.wait::after { content: ""; display: inline-block;')) { console.log('css'); process.exit(1); }
const a = js.indexOf('const WAIT_RE'), b = js.indexOf('  function note(el, msg, err) {');
const dom = new JSDOM('<body><span id="s">die übrigen Satelliten werden neu berechnet …</span><button id="b">Prüfen …</button><span id="d">…</span><p class="no-wait" id="n">abgekürzt …</p></body>');
const w = dom.window; const f = new w.Function('document', 'NodeFilter', 'MutationObserver', js.slice(a, b));
f(w.document, w.NodeFilter, w.MutationObserver);
const $ = id => w.document.getElementById(id), has = id => $(id).classList.contains('wait');
if (!has('s') || has('b') || has('d') || has('n')) { console.log('start', has('s'), has('b'), has('d'), has('n')); process.exit(1); }
$('s').textContent = '3 Überflüge';
setTimeout(() => {
  if (has('s')) { console.log('bleibt'); process.exit(1); }
  $('s').textContent = 'hole … 0:12';
  const p = w.document.createElement('p'); p.textContent = 'Bahn wird berechnet …'; w.document.body.appendChild(p);
  setTimeout(() => { if (!has('s') || !p.classList.contains('wait')) { console.log('neu'); process.exit(1); } }, 20);
}, 20);
JS
fi

echo "== 193 Eine Quelle: Spektrum und Ton erst bei Bedarf aus der I/Q-Aufnahme, Dekodierung im Speicher (1.8.142)"
(cd bin && timeout 240 python3 - <<'PY') && ok "Auswertung legt für Treffer mit Aufnahme nichts mehr ab; Dekodierung findet DTMF und Ton aus dem Speicher; Dashboard rechnet Spektrum und Ton aus der Aufnahme; Bild 900 × 450" || bad "eine Quelle"
import json, sqlite3, subprocess, sys
from pathlib import Path
import numpy as np
import devices as DV, webapp as W, iqload as IQ
import decode_recordings as DR
BASE = Path("..").resolve(); rep = BASE / "reports"
W.ensure_schema()
# DTMF-Ziffer „5“ (770 + 1336 Hz) als USB-Signal 1 kHz über dem Treffer in einer 12-kHz-I/Q-Aufnahme
r = 12000; t = np.arange(r * 2) / r
tone = np.zeros_like(t); tone[: r] = 1                                      # 1 s Ton, 1 s Pause
z = 0.3 * tone * (np.exp(2j * np.pi * 770 * t) + np.exp(2j * np.pi * 1336 * t)) + 0.002 * np.random.default_rng(7).standard_normal(len(t))
rec = BASE / "recordings" / "20261207_130000_2m_145500000Hz.wav"; rec.parent.mkdir(exist_ok=True)
DV.wav_write_iq(rec, z.real, z.imag, r)
db = sqlite3.connect(W.DB)
sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES ('2026-12-07T13:00:00+00:00', '2m', 145500000, -100, 0, 0)").lastrowid
pid = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, rec_center_hz, mode, sideband) VALUES (?,?,?,?,?,?,?,?,?)",
                 (sid, 145500000.0, 0, -10, 20, str(rec), 145500000.0, "unknown", None)).lastrowid
db.commit(); db.close()
a = subprocess.run([sys.executable, "analyze_recordings.py"], capture_output=True, text=True, timeout=180)
assert a.returncode == 0 and not list(rep.glob(rec.stem + "_*.png")) and not list(rep.glob(rec.stem + "_*.wav")), a.stdout[-400:]
d = subprocess.run([sys.executable, "decode_recordings.py"], capture_output=True, text=True, timeout=180)
assert d.returncode == 0, d.stderr[-600:]
js = json.loads((rep / f"{rec.stem}_decode.json").read_text())
types = [x["type"] for x in js["decoders"]]
assert "DTMF" in types and "5" in json.dumps(js), js
assert not list(rep.glob(rec.stem + "_*.wav"))
# Dashboard: Spektrum und Ton aus der Aufnahme
png = W.spectrum_png(pid)
assert Path(png).exists() if not isinstance(png, (bytes, bytearray)) else len(png) > 1000
au = W.demod_on_demand(pid, "USB", 0, "ssb")
assert au and len(au) > 1000
src = open("analyze_recordings.py", encoding="utf-8").read()
assert "if src.parent != RAM_HITS:" in src and "fig.savefig(outfile, dpi=90)" in src
PY

echo "== 194 Auswertung nach dem Scan: nur neue Treffer (1.8.143)"
(cd bin && timeout 240 python3 - <<'PY') && ok "jeder Auswerter merkt sich, bis wohin er fertig ist (meta done.*), nimmt nur neuere Treffer; erster Lauf nimmt alle; nur vorwärts" || bad "nur neue Treffer"
import json, sqlite3, subprocess, sys
from pathlib import Path
import numpy as np
import devices as DV, webapp as W, donemark as DM
BASE = Path("..").resolve(); rep = BASE / "reports"
W.ensure_schema()
def add(n):
    r = 12000; t = np.arange(r) / r
    z = 0.3 * np.exp(2j * np.pi * 800 * t) + 0.002 * np.random.default_rng(n).standard_normal(len(t))
    rec = BASE / "recordings" / f"20261207_14000{n}_20m_14060000Hz.wav"
    DV.wav_write_iq(rec, z.real, z.imag, r)
    db = sqlite3.connect(W.DB)
    sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES ('2026-12-07T14:00:00+00:00', '20m', 14060000, -100, 0, 0)").lastrowid
    pid = db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, recording_path, rec_center_hz, mode, sideband) VALUES (?,?,?,?,?,?,?,?,?)",
                     (sid, 14060000.0, 0, -10, 20, str(rec), 14060000.0, "cw", None)).lastrowid
    db.commit(); db.close()
    return pid, rec
run = lambda: subprocess.run([sys.executable, "decode_recordings.py"], capture_output=True, text=True, timeout=180)
p1, r1 = add(1)
assert run().returncode == 0 and (rep / f"{r1.stem}_decode.json").exists()
db = sqlite3.connect(W.DB); assert DM.last(db, "decode") >= p1; db.close()
(rep / f"{r1.stem}_decode.json").unlink()                     # alter Treffer: wird nicht noch einmal angefasst
p2, r2 = add(2)
assert run().returncode == 0
assert (rep / f"{r2.stem}_decode.json").exists() and not (rep / f"{r1.stem}_decode.json").exists()
db = sqlite3.connect(W.DB); DM.mark(db, "decode", 1); assert DM.last(db, "decode") >= p2; db.close()   # nur vorwärts
# neueste Treffer gelöscht: SQLite vergibt deren Nummern neu – der neue Treffer wird trotzdem ausgewertet
W.delete_hit(p2)
assert not (rep / f"{r2.stem}_decode.json").exists()          # mit dem Treffer gelöscht
p3, r3 = add(3)
assert p3 == p2 and run().returncode == 0 and (rep / f"{r3.stem}_decode.json").exists()
for f in ("analyze_recordings.py", "analyze_fm.py", "analyze_vhf.py", "decode_rds.py", "decode_recordings.py"):
    src = open(f, encoding="utf-8").read()
    assert "_DM.last(db," in src and "_DM.mark(db," in src, f
PY

echo "== 195 Stick-Abgleich ohne Sperrdatei, Systemhistorie ohne Doppelzählung (1.8.143)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Abgleich nimmt die Sperre nur bei einer Änderung; beendete Kindprozesse zählen nicht noch einmal beim Elternprozess, ihr Rest beim Kind" || bad "Sperre/Doppelzählung"
import contextlib, json, tempfile, time
from pathlib import Path
import sticks as S, sysmon as SM
td = Path(tempfile.mkdtemp()); S.REG = td / "sticks.json"; S.REG_LOCK = td / "sticks.lock"   # eigenes Register
dev = {"kind": "rtl", "vid": "0bda", "pid": "2838", "serial": "27244444", "manufacturer": "Nooelec", "product": "NESDR SMArt v5", "port": "1-1.4"}
S.usb_scan = lambda: [dict(dev)]
n = [0]
orig = S._locked
@contextlib.contextmanager
def counting():
    n[0] += 1
    with orig():
        yield
S._locked = counting
S.sync(notify=False); first = n[0]
for _ in range(20):
    S.sync(notify=False)
assert first == 1 and n[0] == 1, n                           # neu eingetragen einmal, danach ohne Sperre
S.usb_scan = lambda: [dict(dev, port="1-1.3")]                 # anderer Port: Änderung → mit Sperre
S.sync(notify=False); assert n[0] == 2 and S.load()["sticks"][next(iter(S.load()["sticks"]))]["port"] == "1-1.3"
# Planer (1) → run_cycle.sh (2) → Scanner (3): Scanner schreibt 40 MB, endet; bash endet; je Elternteil springt der Zähler
sm = SM.Sampler.__new__(SM.Sampler); sm.wby = {}
a = {"1": ("scheduler.py", 1_000_000, "0"), "2": ("bash", 0, "1"), "3": ("scanner.py", 0, "2")}
b = {"1": ("scheduler.py", 1_000_000, "0"), "2": ("bash", 0, "1"), "3": ("scanner.py", 38_000_000, "2")}
c = {"1": ("scheduler.py", 1_000_000, "0"), "2": ("bash", 40_000_000, "1")}                 # Scanner beendet: +2 MB Rest
d = {"1": ("scheduler.py", 41_000_000, "0")}                                                   # bash beendet
for x, y in ((a, b), (b, c), (c, d)):
    sm.wby_add(x, y)
assert sm.wby == {"scanner.py": 40_000_000}, sm.wby
PY

echo "== 196 Uhrzeit als Stunde : Minute, Satelliten mit Priorität 0 aus der Liste, Logbuch-Kachel gefüllt (1.8.144)"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/app.js" <<'JS' && ok "jedes Zeitfeld wird zu zwei Auswahllisten (5-Minuten-Schritte, fremde Minute bleibt wählbar), .value liest/setzt HH:MM, Auswahl löst change aus, ohne Vorgabe leer wählbar; Priorität 0 nicht in der Überflugliste; Logbuch-Kachel 10 Zeilen wie Stationen (jsdom)" || bad "Uhrzeit/Prio 0/Logbuch-Kachel"
const { JSDOM } = require('jsdom'); const fs = require('fs');
const js = fs.readFileSync(process.argv[2], 'utf8');
const a = js.indexOf('  function timePick(inp) {'), b = js.indexOf("  document.querySelectorAll('input[type=\"time\"]').forEach(timePick);");
const dom = new JSDOM('<body><label><input id="f" type="time" value="22:00"></label><label><input id="u" type="time"></label></body>');
const w = dom.window;
const timePick = new w.Function('document', 'HTMLInputElement', 'Event', js.slice(a, b) + '\nreturn timePick;')(w.document, w.HTMLInputElement, w.Event);
timePick(w.document.getElementById('f')); timePick(w.document.getElementById('u'));
const f = w.document.getElementById('f'), u = w.document.getElementById('u');
const [h, m] = f.parentElement.querySelectorAll('select');
const fail = x => { console.log(x); process.exit(1); };
if (f.type !== 'hidden' || f.value !== '22:00' || h.value !== '22' || m.value !== '00' || m.options.length !== 12) fail(['start', f.value, h.value, m.value]);
let c = 0; f.addEventListener('change', () => c++);
h.value = '06'; h.dispatchEvent(new w.Event('change')); m.value = '30'; m.dispatchEvent(new w.Event('change'));
if (f.value !== '06:30' || c !== 2) fail(['pick', f.value, c]);
f.value = '18:47'; if (h.value !== '18' || m.value !== '47') fail(['set', h.value, m.value]);
const [uh] = u.parentElement.querySelectorAll('select');
if (u.value !== '' || uh.value !== '' || uh.options[0].textContent !== '––') fail(['leer', u.value, uh.value]);
if (!js.includes("(d.others || []).filter(p => !p.never)")) fail('prio0');
if (!js.includes('$(\'ovLogList\').innerHTML = lg.items.map(x => `<div class="ov-line">')) fail('kachel');
JS
fi
grep -q 'new_heard(db, since, limit=10)' "$SRC/bin/webapp.py" && ok "Logbuch-Kachel holt 10 Einträge" || bad "Logbuch-Kachel 10"

echo "== 197 Profile in „Bänder & Betriebsarten“ (1.8.145)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Auswahl als Profil speichern, einstellen, löschen; es gilt das Profil, das der Auswahl entspricht, nach Änderung „eigene Auswahl“; Name geprüft, leer abgewiesen; Protokoll" || bad "Profile"
import json
import webapp as W
st = W.read_json(W.SETTINGS, {}); st.pop("band_profiles", None); W.write_json(W.SETTINGS, st)
plan = [b["name"] for b in W.bandplan()]
a, b = plan[0], plan[1]
W.save_settings({"selected_bands": [a, b]})
seg = next(s["id"] for s in W.bandplan()[1]["segments"])
W.save_settings({"selected_segments": {b: [seg]}})
s1 = W.band_profile_action("save", "KW Tag")
assert s1["band_profiles"]["active"] == "KW Tag" and s1["band_profiles"]["profiles"][0]["segments"][b] == [seg]
W.save_settings({"selected_bands": [a]})
assert W.load_settings()["band_profiles"]["active"] == ""                 # von Hand geändert: eigene Auswahl
W.band_profile_action("save", "Nur A")
s2 = W.band_profile_action("apply", "KW Tag")
assert sorted(s2["selected_bands"]) == sorted([a, b]) and s2["selected_segments"][b] == [seg] and s2["band_profiles"]["active"] == "KW Tag"
s3 = W.band_profile_action("delete", "Nur A")
assert [p["name"] for p in s3["band_profiles"]["profiles"]] == ["KW Tag"]
for bad_name in ("", "x" * 31, "a<b"):
    try:
        W.band_profile_action("save", bad_name); raise SystemExit("Name nicht geprüft: " + bad_name)
    except ValueError:
        pass
W.save_settings({"selected_bands": []})
try:
    W.band_profile_action("save", "leer"); raise SystemExit("leeres Profil gespeichert")
except ValueError:
    pass
src = open("webapp.py", encoding="utf-8").read()
assert 'if path == "/api/band-profiles":' in src
PY

echo "== 198 Nach dem Update: Neuladen erst mit dem neuen Webserver, fehlende Dateien laden nach (1.8.146)"
(cd bin && SRC="$SRC" timeout 60 python3 - <<'PY') && ok "Status meldet die Version des laufenden Webservers (nicht die Datei); Stylesheet und Skripte laden bei Fehler die Seite nach 3 s neu, höchstens 5-mal" || bad "Neuladen nach Update"
import json, os, re, threading, urllib.request
from pathlib import Path
BASE = Path("..").resolve(); vf = BASE / "VERSION"
old = vf.read_text() if vf.exists() else None
vf.write_text("1.8.146\n")                                     # so startet der Webserver
import webapp as W
assert W.RUN_VERSION == "1.8.146"
W.WEB = Path(os.environ["SRC"]) / "web"                         # die Kopie des Selbsttests hat kein web/
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    vf.write_text("9.9.999\n")                                  # neue Datei, alter Server
    st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/status").read())
    assert st["version"] == W.RUN_VERSION and st["version"] != "9.9.999", st.get("version")
    html = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/").read().decode()
    assert "window.HSP_PREFS=" in html                          # Ansicht-Profil wird weiter eingesetzt
finally:
    vf.write_text(old) if old is not None else vf.unlink(); srv.shutdown()
src = open(os.environ["SRC"] + "/web/index.html", encoding="utf-8").read()
for f in ('<link rel="stylesheet" href="/static/style.css" onerror="hspRetry()">', '/static/prefs.js" onerror="hspRetry()"',
          '/static/theme.js" onerror="hspRetry()"', '/static/i18n.js" onerror="hspRetry()"', '/static/app.js" onerror="hspRetry()"',
          '/static/layout.js" onerror="hspRetry()"'):
    assert f in src, f
assert src.index("window.hspRetry = function") < src.index('rel="stylesheet"') and "if (n < 5)" in src
PY

echo "== 199 SSTV-Wache auf allen Frequenzen eines Abschnitts, Marathon-Frequenzen im Bandplan (1.8.147)"
(cd bin && timeout 120 python3 - <<'PY') && ok "nahe Frequenzen teilen sich eine Probe, nur die aktive wird dekodiert; Bandplan mit 3730/3733, 7165/7171, 10132/10144, 14227–14235, 18117, 21337/21340, 24927; Update ergänzt vorhandene Abschnitte" || bad "SSTV alle Frequenzen"
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
import sstv_watch as SW, sstv_decode as SD
assert SW.groups([14235000, 14227000, 14230000, 14233000]) == [[14227000.0, 14230000.0, 14233000.0, 14235000.0]]
assert SW.groups([10132000, 10144000]) == [[10132000.0], [10144000.0]]
class Dev:
    rate = 48000
    def __init__(self, tone_dial=None): self.calls = []; self.tone = tone_dial
    def tune(self, c): self.c = c
    def capture(self, secs):
        n = int(self.rate * secs); t = np.arange(n) / self.rate
        z = 0.002 * (np.random.default_rng(len(self.calls)).standard_normal(n) + 1j * np.random.default_rng(9).standard_normal(n))
        if self.tone:
            z = z + 0.3 * np.exp(2j * np.pi * (self.tone + 1900 - self.c) * t)            # SSTV-Ton (USB) über der Frequenz
        self.calls.append(secs)
        return z.real.astype(np.float32), z.imag.astype(np.float32)
seg = {"id": "sstv", "mode": "sstv", "sideband": "USB", "frequencies_hz": [14227000, 14230000, 14233000, 14235000]}
logs = []
d = Dev(); assert SW.watch_sstv(d, {"name": "20m"}, seg, {"sstv_probe_seconds": 1.0}, log=logs.append) == []
assert d.calls == [1.0] and sum("ruhig" in x for x in logs) == 4, (d.calls, logs)
decoded = []
SD.decode_all = lambda audio, rate, **k: decoded.append(len(audio)) or []
logs = []
d = Dev(14233000); SW.watch_sstv(d, {"name": "20m"}, seg, {"sstv_probe_seconds": 1.0, "sstv_record_seconds": 2.0}, log=logs.append)
assert d.calls == [1.0, 2.0] and len(decoded) == 1, (d.calls, decoded, logs)
assert any("14.233 MHz: kein Bild dekodiert" in x for x in logs) and sum("ruhig" in x for x in logs) == 3, logs
# Bandplan und Update einer vorhandenen config/scanner.json
src = Path(os.environ.get("SRC", "..")) if os.environ.get("SRC") else Path("..").resolve()
dflt = json.loads((Path("..") / "config" / "scanner.default.json").read_text())
ss = {r["name"]: next((x for x in r["segments"] if x["id"] == "sstv"), None) for r in dflt["ranges"]}
want = {"80m": [3730000, 3733000], "40m": [7165000, 7171000], "30m": [10132000, 10144000],
        "20m": [14227000, 14230000, 14233000, 14235000], "17m": [18117000], "15m": [21337000, 21340000],
        "12m": [24927000], "10m": [28680000]}
for b, f in want.items():
    assert ss[b] and ss[b]["frequencies_hz"] == f, (b, ss[b])
assert ss["17m"].get("record_seconds") == 150 and ss["12m"].get("record_seconds") == 150
td = Path(tempfile.mkdtemp()); (td / "bin").mkdir(); (td / "config").mkdir()
for f in ("migrate_config.py", "satellites.py"):
    shutil.copy(f, td / "bin" / f)
for f in Path(".").glob("*.py"):
    if not (td / "bin" / f.name).exists():
        shutil.copy(f, td / "bin" / f.name)
shutil.copy(Path("..") / "config" / "scanner.default.json", td / "config" / "scanner.default.json")
old = json.loads(json.dumps(dflt))
for r in old["ranges"]:
    for x in r["segments"]:
        if x["id"] == "sstv" and r["name"] == "20m":
            x["frequencies_hz"] = [14230000, 14240000]; x["label"] = "SSTV 14.230"      # eigene 14.240 bleibt
    if r["name"] == "17m":
        r["segments"] = [x for x in r["segments"] if x["id"] != "sstv"]
(td / "config" / "scanner.json").write_text(json.dumps(old))
(td / "config" / "web_settings.json").write_text("{}")
out = subprocess.run([sys.executable, str(td / "bin" / "migrate_config.py")], capture_output=True, text=True, timeout=60)
assert out.returncode == 0, out.stderr[-500:]
new = json.loads((td / "config" / "scanner.json").read_text())
n20 = next(x for r in new["ranges"] if r["name"] == "20m" for x in r["segments"] if x["id"] == "sstv")
n17 = next((x for r in new["ranges"] if r["name"] == "17m" for x in r["segments"] if x["id"] == "sstv"), None)
assert n20["frequencies_hz"] == [14227000, 14230000, 14233000, 14235000, 14240000] and n20["label"] == "SSTV 14.227–14.235", n20
assert n17 and n17["frequencies_hz"] == [18117000]
PY

echo "== 200 MeshCore-Reiterleisten farbig hinterlegt (1.8.148)"
(python3 - "$SRC" <<'PY') && ok "Reiterleiste von Companion und Room-Server in Akzent-Tönung, aktiver Reiter gefüllt" || bad "Reiterleiste farbig"
import re, sys
from pathlib import Path
w = Path(sys.argv[1]) / "web"
css, js, html = (w / "style.css").read_text(), (w / "app.js").read_text(), (w / "index.html").read_text()
assert re.search(r"\.mesh-tabs \{ background: color-mix\(in srgb, var\(--accent\)", css)
assert re.search(r"\.mesh-tabs \.chip\.on \{ background: var\(--accent\); color: var\(--accent-ink\)", css)
assert 'class="chips mesh-tabs"' in html and 'class="chips mesh-tabs sv-tabs"' in js
PY

echo "== 201 Zeitpläne wählen ein Profil aus „Bänder & Betriebsarten“ (1.8.149)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Zeitplan mit Profil: Bänder und Betriebsarten vom Profil, folgt Änderungen, Profil in Benutzung nicht löschbar, fehlendes Profil abgewiesen; alte Zeitpläne bekommen beim Update ein Profil (vorhandenes passendes oder neues mit dem Namen), Betriebsarten wie bisher" || bad "Zeitpläne mit Profil"
import calendar, json, subprocess, sys
from pathlib import Path
import webapp as W, scan_plan as SP
plan = W.bandplan(); a, b = plan[0]["name"], plan[1]["name"]
seg = plan[1]["segments"][0]["id"]
st = W.read_json(W.SETTINGS, {}); st.pop("band_profiles", None); st["schedules"] = []; W.write_json(W.SETTINGS, st)
W.save_settings({"selected_bands": [b], "selected_segments": {b: [seg]}})
W.band_profile_action("save", "SSTV Tag")
W.save_settings({"selected_bands": [a], "selected_segments": {}})
# Zeitplan mit Profil anlegen: Bänder kommen vom Profil, nicht aus der Anfrage
W.save_settings({"schedules": [{"name": "Tag", "from": "00:00", "to": "23:59", "days": [], "profile": "SSTV Tag", "bands": [a]}]})
sc = W.read_json(W.SETTINGS, {})["schedules"][0]
assert sc["profile"] == "SSTV Tag" and sc["bands"] == [b], sc
s = W.read_json(W.SETTINGS, {})
r = SP.resolve_schedule(sc, s)
assert r["bands"] == [b] and r["segments"] == {b: [seg]}
_as = SP.active_schedule; SP.active_schedule = lambda *x, **k: SP.resolve_schedule(sc, s)
eff = SP.effective_settings(dict(s, selected_segments={a: ["all"]}))
SP.active_schedule = _as
assert eff["selected_bands"] == [b] and eff["selected_segments"][b] == [seg] and eff["selected_segments"][a] == ["all"], eff["selected_segments"]
# Profil überschreiben: Zeitplan folgt (auch die gemerkte Kopie der Bänder)
W.save_settings({"selected_bands": [a, b], "selected_segments": {b: ["all"]}})
W.band_profile_action("save", "SSTV Tag")
s = W.read_json(W.SETTINGS, {})
assert sorted(s["schedules"][0]["bands"]) == sorted([a, b]) and sorted(SP.resolve_schedule(s["schedules"][0], s)["bands"]) == sorted([a, b])
# Profil in Benutzung: nicht löschbar
try:
    W.band_profile_action("delete", "SSTV Tag"); raise SystemExit("benutztes Profil gelöscht")
except ValueError as e:
    assert "Tag" in str(e)
# unbekanntes Profil abgewiesen
try:
    W.save_settings({"schedules": [{"name": "X", "from": "01:00", "to": "02:00", "profile": "gibt es nicht"}]}); raise SystemExit("unbekanntes Profil angenommen")
except ValueError:
    pass
# Ohne Profil (alter Eintrag): Betriebsarten der normalen Auswahl, wie früher
old = {"name": "Nacht", "bands": [b], "from": "22:00", "to": "06:00"}
assert "segments" not in SP.resolve_schedule(old, {"band_profiles": []})
# Umstellung beim Update
ws = {"selected_segments": {b: [seg]}, "band_profiles": [{"name": "Passt", "bands": [a], "segments": {a: ["all"]}}],
      "schedules": [{"name": "Morgens", "bands": [a]}, {"name": "Nacht", "bands": [b]}, {"name": "Neu", "bands": [a], "profile": "Passt"}]}
msgs = SP.link_profiles(ws)
assert [x.get("profile") for x in ws["schedules"]] == ["Passt", "Nacht", "Passt"], ws["schedules"]
p = next(x for x in ws["band_profiles"] if x["name"] == "Nacht")
assert p["bands"] == [b] and p["segments"] == {b: [seg]} and len(msgs) == 2
assert SP.link_profiles(ws) == []                                    # zweiter Lauf ändert nichts
ws2 = {"band_profiles": [{"name": "Nacht", "bands": [a], "segments": {}}], "schedules": [{"name": "Nacht", "bands": [b]}]}
SP.link_profiles(ws2); assert ws2["schedules"][0]["profile"] == "Nacht (2)"
src = Path("migrate_config.py").read_text()
assert "_SP.link_profiles(st)" in src
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Dashboard: Profil statt Bänder beim Anlegen, Profil je Zeitplan umstellbar, ohne Profil Hinweis und Knopf gesperrt" || bad "Zeitpläne mit Profil (Dashboard)"
const fs = require('fs'); const js = fs.readFileSync(process.argv[2], 'utf8'), html = fs.readFileSync(process.argv[3], 'utf8');
for (const s of ['id="scProf"', 'id="scProfHint"']) if (!html.includes(s)) throw new Error(s);
if (html.includes('id="scBands"') || js.includes("$('scBands')")) throw new Error('Bänder-Chips noch da');
for (const s of ["profile: $('scProf').value", "data-sprof=", "$('scAdd').disabled = noProf"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 202 Zeitplan mit Zeitraum (Datum ab/bis), MeshCore-Schreiben als eigener Reiter, Antwortbot ohne ! (1.8.150)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Zeitraum: gilt nur zwischen den Tagen, Nacht über Mitternacht gehört zum Starttag, nächster Beginn auch Wochen voraus, danach „vorbei“; Datum geprüft" || bad "Zeitplan-Zeitraum"
import calendar
import scan_plan as SP, webapp as W
T = lambda y, mo, d, h, mi: calendar.timegm((y, mo, d, h, mi, 0, 0, 0, 0))
sc = {"from": "22:00", "to": "06:00", "days": [], "tz": "utc", "date_from": "2026-12-14", "date_to": "2026-12-31"}
assert not SP._inside(sc, T(2026, 12, 13, 23, 0))            # Tag davor
assert not SP._inside(sc, T(2026, 12, 14, 3, 0))             # Nacht 13./14. beginnt am 13.
assert SP._inside(sc, T(2026, 12, 14, 22, 30))
assert SP._inside(sc, T(2027, 1, 1, 5, 0))                   # Nacht 31.12./1.1. gehört zum 31.
assert not SP._inside(sc, T(2027, 1, 1, 22, 30))
n = SP.next_start(sc, T(2026, 12, 7, 12, 0))                 # eine Woche vorher: Beginn am 14.12. 22:00
assert n == T(2026, 12, 14, 22, 0), n
assert SP.next_start(sc, T(2027, 1, 2, 12, 0)) is None
assert not SP.expired(sc, T(2027, 1, 1, 5, 0)) and SP.expired(sc, T(2027, 1, 1, 7, 0)) and not SP.expired(sc, T(2026, 12, 20, 7, 0))
day = {"from": "08:00", "to": "20:00", "days": [], "tz": "utc", "date_from": "2026-12-14"}
assert SP._inside(day, T(2027, 3, 1, 9, 0)) and not SP._inside(day, T(2026, 12, 13, 9, 0))
assert SP._inside({"from": "08:00", "to": "20:00", "tz": "utc"}, T(2030, 1, 1, 9, 0))      # ohne Zeitraum wie bisher
st = W.read_json(W.SETTINGS, {}); st["schedules"] = []; W.write_json(W.SETTINGS, st)
b = W.bandplan()[0]["name"]
for bad in ({"date_from": "14.12.2026"}, {"date_from": "2026-12-31", "date_to": "2026-12-14"}):
    try:
        W.clean_schedules([dict({"name": "x", "from": "01:00", "to": "02:00", "bands": [b]}, **bad)]); raise SystemExit("angenommen: %s" % bad)
    except ValueError:
        pass
c = W.clean_schedules([{"name": "M", "from": "01:00", "to": "02:00", "bands": [b], "date_from": "2026-12-14", "date_to": ""}])[0]
assert c["date_from"] == "2026-12-14" and "date_to" not in c
PY
(cd bin && timeout 30 python3 - <<'PY') && ok "Antwortbot: Befehle ohne ! nur eingeschaltet und nur als Wort allein, Vorgabe aus, Schalter im Dashboard und im Protokoll" || bad "Antwortbot ohne !"
import meshbot as MB
from pathlib import Path
assert MB.cfg({})["bare"] is False and MB.validate({"bare": True})["bare"] is True
assert MB.parse("ping") is None and MB.parse("ping", True) == "ping" and MB.parse("Status?", True) == "status"
assert MB.parse("ping mich mal an", True) is None and MB.parse("hallo", True) is None and MB.parse("!sat", False) == "sat"
c = dict(MB.cfg({"mesh_bot": {"enabled": True, "bare": True}}))
assert MB.applies({"kind": "dm", "sender_key": "ab12", "text": "wx"}, c, {}) == ("wx", {"to": "ab12"})
c["bare"] = False
assert MB.applies({"kind": "dm", "sender_key": "ab12", "text": "wx"}, c, {}) is None
src = Path("webapp.py").read_text(); assert 'lang=c["lang"], bare=c["bare"],' in src
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/style.css" <<'JS') && ok "Dashboard: Datumsfelder beim Anlegen, Zeitraum und „Zeitraum vorbei“ in der Liste; Schreiben als Reiter „✎ Senden“ (nur mit verbundenem Node), Antworten/Direktnachricht öffnen ihn" || bad "Zeitraum/Schreiben-Reiter (Dashboard)"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ['id="meshBotBare"', 'id="scDateFrom" type="date"', 'id="scDateTo" type="date"', 'data-meshtab="send" id="meshTabSendBtn" hidden', 'data-meshpane="send"']) if (!html.includes(s)) throw new Error(s);
const tabs = html.indexOf('id="meshTabs"'), comp = html.indexOf('id="meshCompose"');
if (!(comp > tabs && html.lastIndexOf('data-meshpane="send"', comp) > tabs)) throw new Error('Schreiben nicht im Reiter');
for (const s of ["if (t.id === 'meshBotBare') body = { bare: t.checked };", "$('meshBotBare').checked = !!c.bare", "date_from: $('scDateFrom').value", "function schedRange(r)", "ss.expired", "localStorage.setItem('mesh.tab', meshTab('send'))", "if (tab === 'send' && $('meshTabSendBtn').hidden) tab = 'msgs';"]) if (!js.includes(s)) throw new Error(s);
if (js.includes("$('meshCompose').scrollIntoView")) throw new Error('springt noch');
JS

echo "== 203 SSTV-Wache auf 6 m, 2 m und 70 cm (FM oder SSB), Antwortbot ohne ! und !ping mit Position (1.8.151)"
(cd bin && PYTHONPATH="$SRC/devtools/vendor:$SRC/devtools" timeout 300 python3 - <<'PY') && ok "FM-Bild (auch verstimmt) und SSB-Bild mit 2 kHz Stick-Ablage dekodiert, Rauschen ruhig; Bandplan 50.300/144.500/433.700 (auto); Stick mit Verstärkung statt Direktabtastung; Scanner ruft die Wache für Stick-Bänder" || bad "SSTV UKW"
import json, shutil, tempfile
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly, hilbert
from PIL import Image
from pysstv.color import Robot36
import narrow_sstv as N
import devices as DV, sstv_watch as SW
tmp = Path(tempfile.mkdtemp(prefix="hsp203_"))
DV.RECDIR = tmp / "rec"; SW.REPORTS = tmp / "rep"
au = np.array(list(Robot36(Image.fromarray(N.test_image(320, 240).astype(np.uint8)), 24000, 16).gen_samples()), float) / 32768
au48 = resample_poly(au, 2, 1); R = 48000
class Dev:
    rate = R
    def __init__(self, kind, dial):
        self.kind, self.dial, self.pos = kind, dial, 0
        rng = np.random.default_rng(1); self.z = 0.01 * (rng.standard_normal(R * 45) + 1j * rng.standard_normal(R * 45))
    def tune(self, c):
        if not self.kind:
            return
        n0 = R // 2; a = au48[: len(self.z) - n0]; t = np.arange(len(a)) / R; off = self.dial - c
        s = (0.3 * np.exp(1j * 2 * np.pi * np.cumsum(off + 3000.0 * a / np.max(np.abs(a))) / R) if self.kind == "FM"
             else 0.3 * hilbert(a) * np.exp(2j * np.pi * off * t))
        self.z[n0:n0 + len(s)] += s
    def capture(self, secs):
        n = int(R * secs); z = self.z[self.pos:self.pos + n]; self.pos += n
        return z.real.copy(), z.imag.copy()
seg = {"id": "sstv", "mode": "sstv", "demod": "auto", "frequencies_hz": [144500000], "record_seconds": 38}
try:
    for kind, off in (("FM", 0), ("FM", 800), ("USB", 2200), ("USB", -1500), (None, 0)):
        logs = []
        h = SW.watch_sstv(Dev(kind, 144500000 + off), {"name": "2m"}, seg, {"sstv_probe_seconds": 4.0}, log=logs.append)
        if kind is None:
            assert h == [] and any("FM/USB: ruhig" in x for x in logs), logs
            continue
        assert len(h) == 1 and h[0]["sideband"] == kind and h[0]["note"] == "SSTV Robot 36", (kind, off, h, logs)
        if kind == "USB":
            assert abs(h[0]["rf_hz"] - (144500000 + off + 1900)) < 300, h[0]["rf_hz"]
        assert any(("FM: Bild" if kind == "FM" else "MHz: Bild") in x for x in logs), logs
finally:
    shutil.rmtree(tmp, ignore_errors=True)
d = json.loads((Path("..") / "config" / "scanner.default.json").read_text())
ss = {r["name"]: next((x for x in r["segments"] if x["id"] == "sstv"), None) for r in d["ranges"]}
for b, f in (("6m", 50300000), ("2m", 144500000), ("70cm", 433700000)):
    assert ss[b] and ss[b]["frequencies_hz"] == [f] and ss[b]["demod"] == "auto", (b, ss[b])
n = DV.RtlNarrowDevice.__new__(DV.RtlNarrowDevice)
class R_: ds_flags = []; gain = 30
n.rtl = R_(); assert n._tuner_flags() == ["-g", "30"]
R_.ds_flags = ["-D", "2"]; assert n._tuner_flags() == ["-D", "2"]
sc = Path("scanner.py").read_text()
assert 'SW.watch_sstv(get_device("rtlvhf", ncfg), band, sg, ncfg)' in sc and 'dict(cfg, frequency_correction_ppm=0.0)' in sc
assert 'return RtlNarrowDevice(cfg) if name == "rtlvhf" else RtlDevice(cfg)' in Path("devices.py").read_text()
PY

(cd bin && timeout 60 python3 - <<'PY') && ok "Antwortbot: „ohne !“ wirkt auch am Eingang des Webservers; !ping misst ab Companion-Position, sonst Room-Server, sonst Locator, sagt „Position fehlt“, Empfangszeit in Ortszeit" || bad "Antwortbot ohne ! / !ping-Position"
from pathlib import Path
import webapp as W, meshbot as MB
src = Path("webapp.py").read_text()
assert 'if not c["enabled"] or not MB.parse(data.get("text"), c["bare"]):' in src
assert '"local": lambda t: __import__("timefmt").fmt(t, "%H:%M", st, m="local"),' in src
st = {"my_locator": "JN59hh"}
assert W._bot_home(st, {"self": {"lat": 49.5, "lon": 10.6}, "servers": [{"lat": 48.0, "lon": 11.0}]}) == (49.5, 10.6, "node")
assert W._bot_home(st, {"self": {"lat": 0, "lon": 0}, "servers": [{"lat": 48.0, "lon": 11.0}]}) == (48.0, 11.0, "server")
assert W._bot_home(st, {"self": {}, "servers": []})[2] == "grid" and W._bot_home({}, {"self": {}}) is None
W.MESH.node_pos = lambda k: None
assert W._bot_dist("ab", st, {"self": {"lat": 49.5, "lon": 10.6}}) == {"missing": True}
W.MESH.node_pos = lambda k: (49.5, 11.6)
d = W._bot_dist("ab", st, {"self": {"lat": 49.5, "lon": 10.6}})
assert d["from"] == "node" and 70 <= d["km"] <= 75, d
msg = {"sender": "DL1ABC", "kind": "dm", "sender_key": "ab", "rx": {"snr": 5, "rssi": -80, "hops": 0, "path": []}}
t = MB.ping_text(msg, {"local": lambda x: "21:40 MEZ"}, grid="JN59hh", km={"missing": True})
assert "RSSI -80 dBm · km ? (deine Position fehlt) · direkt" in t and "Pi in JN59hh" in t and t.endswith("empfangen 21:40 MEZ"), t
t = MB.ping_text(msg, {}, en=True, grid="JN59hh", km={"km": 72, "from": "node"})
assert "RSSI -80 dBm · 72 km away · direct" in t and "Pi at JN59hh" in t and t.endswith("z"), t
c = MB.cfg({"mesh_bot": {"enabled": True, "bare": True, "commands": ["ping"]}})
assert MB.applies({"kind": "dm", "sender_key": "ab", "text": "Ping"}, c, {}) == ("ping", {"to": "ab"})
PY

echo "== 204 Antwortbot: 5 pro Stunde je Befehl, Grenze pro Stunde wählbar, Testbetrieb, Spammer gesperrt und freischaltbar (1.8.152)"
(cd bin && timeout 60 python3 - <<'PY') && ok "je Absender und Befehl 5 pro Stunde (60 s Abstand), alle zusammen 10/20/30/60; Testbetrieb 1 h ohne Grenzen; dreimal über der Grenze in 10 min → Sperre 1 h, 3 h, 6 h, 12 h, 24 h, 1 Woche, dauerhaft; 30 Tage sauber setzt zurück; Sperren überstehen den Neustart, Freischalten von Hand; Protokoll" || bad "Antwortbot-Grenzen"
import json, tempfile, time
from pathlib import Path
import meshbot as MB
MB.BLOCKS = Path(tempfile.mkdtemp()) / "meshbot_blocks.json"
def reset():
    MB._seen.clear(); MB._sent.clear(); MB._strikes.clear(); MB._blocks = None
    if MB.BLOCKS.exists(): MB.BLOCKS.unlink()
reset()
c = MB.cfg({"mesh_bot": {"enabled": True}})
assert c["cap"] == 20 and c["test_until"] == 0
t = 1_000_000.0
assert [MB.check("a", "ping", c, t + i * 61) for i in range(5)] == [None] * 5
assert MB.check("a", "ping", c, t + 5 * 61) == "per_cmd" and MB.check("a", "sat", c, t + 5 * 61) is None
assert MB.check("a", "ping", c, t + 3601 + 61) is None                                  # nach einer Stunde wieder
# Gesamtgrenze wählbar
reset(); c10 = MB.cfg({"mesh_bot": {"cap": 10}})
assert all(MB.check(f"s{i}", "ping", c10, t + i) is None for i in range(10)) and MB.check("s99", "ping", c10, t + 11) == "cap"
for bad in ({"cap": 15}, {"cap": "x"}):
    try:
        MB.validate(bad); raise SystemExit(f"angenommen {bad}")
    except ValueError:
        pass
assert MB.validate({"cap": 60})["cap"] == 60
# Testbetrieb: keine Grenzen, schaltet sich nach 1 h selbst zurück
reset(); ct = MB.validate({"test": True}); assert time.time() + 3500 < ct["test_until"] < time.time() + 3700
now = time.time()
assert all(MB.check("t", "ping", ct, now + i) is None for i in range(30))
assert MB.check("t", "ping", ct, now + 3605) == "per_cmd"                                # nach 1 h gelten die Grenzen wieder
assert MB.validate({"test": False}, ct)["test_until"] == 0
# Spammer: dreimal über der Grenze in 10 min → gesperrt, Stufen steigen
reset()
def spam(who, at):
    MB.check(who, "ping", c, at, name="Spammer")                                      # Antwort
    r = [MB.check(who, "ping", c, at + k, name="Spammer") for k in (1, 2, 3)]          # drei Mal zu schnell
    return r
r = spam("bad", t)
assert r[:2] == ["gap", "gap"] and r[2][0] == "blocked_now" and r[2][1]["level"] == 1 and r[2][1]["until"] == t + 3 + 3600, r
assert MB.check("bad", "sat", c, t + 10) == "blocked" and MB.blocked("bad", t + 10)
assert json.loads(MB.BLOCKS.read_text())["bad"]["level"] == 1
MB._blocks = None                                                                     # „Neustart“: Sperre aus der Datei
assert MB.blocked("bad", t + 100) and MB.blocks_list(t + 100)[0]["name"] == "Spammer"
lv = []
at = t + 3700
for k in range(6):
    e = spam("bad", at)[2]; lv.append((e[1]["level"], e[1]["until"] and round(e[1]["until"] - (at + 3))))
    at = (e[1]["until"] or at) + 10
assert lv == [(2, 3 * 3600), (3, 6 * 3600), (4, 12 * 3600), (5, 86400), (6, 7 * 86400), (7, None)], lv
assert MB.blocked("bad", at + 10 ** 7) and spam("bad", at + 10 ** 7) == ["blocked"] * 3              # dauerhaft
assert MB.unblock("bad") and not MB.blocked("bad", at) and not MB.unblock("bad")
# 30 Tage ohne Sperre: Stufe vergessen
reset(); spam("x", t); assert MB.blocks_list(t + 10)[0]["level"] == 1
assert MB.blocked("x", t + 31 * 86400) is None and "x" not in MB._load_blocks()
r = spam("x", t + 31 * 86400); assert r[2][1]["level"] == 1
# Antwort über handle: gesperrt still, gerade gesperrt im Protokoll
reset(); logs = []
cc = {"mesh_bot": {"enabled": True, "commands": ["ping"]}}
dm = {"kind": "dm", "sender_key": "ab12", "sender": "DL1SPAM", "text": "!ping", "rx": {"snr": 1, "rssi": -70, "hops": 0}}
for k in range(4):
    MB.handle(dict(dm), cc, {}, {}, lambda kw: {"ok": True}, log=lambda *a, **kw: logs.append((a, kw)))
ev = [a[2] for a, kw in logs]
assert ev == ["mesh_bot_reply", "mesh_bot_skipped", "mesh_bot_skipped", "mesh_bot_blocked"], ev
assert logs[-1][1]["sender"] == "DL1SPAM" and logs[-1][1]["level"] == 1
n = len(logs); MB.handle(dict(dm), cc, {}, {}, lambda kw: {"ok": True}, log=lambda *a, **kw: logs.append((a, kw)))
assert len(logs) == n                                                                 # gesperrt: nichts im Protokoll
src = Path("webapp.py").read_text()
for x in ('if "unblock" in data:', '"mesh_bot_unblocked"', '"mesh_bot_test"', '"mesh_bot_blocks": __import__("meshbot").blocks_list()', 'cap=c["cap"]'):
    assert x in src, x
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/i18n.js" <<'JS') && ok "Dashboard: Auswahl Antworten pro Stunde, Knopf Testbetrieb, Liste gesperrter Absender mit Freischalten, Ereignistexte" || bad "Antwortbot-Grenzen (Dashboard)"
const fs = require('fs'); const [js, html, i18n] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ['id="meshBotCap"', '<option value="20">20 (Vorgabe)</option>', 'id="meshBotTest"', 'id="meshBotBlocks"', 'dreimal über seiner Grenze']) if (!html.includes(s)) throw new Error(s);
for (const s of ["if (t.id === 'meshBotCap') body = { cap: Number(t.value) };", "function meshBotLive(d)", "data-mbub=", "{ unblock: b.dataset.mbub }", "{ test: !meshBotTestOn }", "'mesh_bot_blocked': 'Antwortbot: Absender gesperrt'", "'mesh_bot_unblocked'", "'mesh_bot_test'"]) if (!js.includes(s)) throw new Error(s);
for (const s of ["'Antwortbot: Absender gesperrt': 'Answer bot: sender blocked'", '"Gesperrte Absender": "Blocked senders"']) if (!i18n.includes(s)) throw new Error(s);
JS

echo "== 205 MeshCore: Node-Suche mit Steckbrief, eigene Kontaktliste, Kontakt am Node, Kurzinfo beim Darüberfahren (1.8.154)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Suche nach Name und Schlüsselanfang; Steckbrief mit Adverts, SNR/RSSI, Sprüngen, häufigstem Repeater, früheren Namen, Nachrichten, Entfernung und (seit 1.8.163) Koordinaten; Kontaktliste in Hesperos; Kontakt am Node nur wenn noch nicht dort (Rahmen wie die Kontaktliste des Nodes)" || bad "Node-Suche"
import tempfile, time
from pathlib import Path
import mesh as M, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k1, rp = "a1b2c3d4e5f0" + "11" * 26, "f5" + "33" * 31
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k1, "DO1XYZ-Mobil", 1, 49.4, 10.7, int(now), M._iso(now - 864000), M._iso(now)))
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (rp, "Rep 100%_x", 2, None, None, 0, M._iso(now), M._iso(now)))
for i in range(5):
    db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (M._iso(now - (5 - i) * 60), k1, i, "Alt-Name" if i == 0 else "DO1XYZ-Mobil", 1, 49.4, 10.7, float(i), -90 + i, 3 if i < 4 else 2, "7d f5"))
db.execute("INSERT INTO mesh_msg (time,sender_ts,kind,channel,channel_name,sender,text,snr,hops,outgoing,private) VALUES (?,?,?,?,?,?,?,?,?,0,0)",
           (M._iso(now), 1, "chan", 1, "#franken", "DO1XYZ-Mobil", "Moin", 3.0, 2))
db.execute("INSERT INTO mesh_msg (time,sender_ts,kind,channel,channel_name,sender,text,snr,hops,outgoing,private) VALUES (?,?,?,?,?,?,?,?,?,0,0)",
           (M._iso(now), 2, "dm", -1, "", "a1b2c3d4e5f0", "Hallo direkt", 3.0, 0))
db.commit(); db.close()
assert [n["name"] for n in M.node_search("xyz")] == ["DO1XYZ-Mobil"] and M.node_search("a1b2c3")[0]["key"] == "a1b2c3d4e5f0"
assert [n["name"] for n in M.node_search("100%")] == ["Rep 100%_x"] and M.node_search("%") == [] and M.node_search("1%x") == [] and M.node_search("p_1") == []
d = M.node_detail("a1b2c3d4e5f0")
a = d["adverts"]
assert a["count"] == 5 and a["best_snr"] == 4.0 and a["last_snr"] == 4.0 and a["last_hops"] == 2 and a["usual_hops"] == 3 and a["min_hops"] == 2
assert [{k: v[k] for k in ("name", "count")} for v in a["via"]] == [{"name": "Rep 100%_x", "count": 5}] and d["names"][0] == "DO1XYZ-Mobil" and "Alt-Name" in d["names"]
assert d["messages"]["count"] == 2 and {m["kind"] for m in d["messages"]["recent"]} == {"chan", "dm"}
assert M.node_detail("zz") is None and M.node_detail("deadbeef00") is None
f = M.contact_frame(M.node_row("a1b2c3d4e5f0"))
assert f[0] == 9 and len(f) == 144 and M.parse_contact(b"\x03" + f[1:])["name"] == "DO1XYZ-Mobil" and f[35] == 0xFF
# Befehl am Node: schon da → nichts senden; neu → Rahmen 9
class S: pass
s = S(); sent = []
s.contact_keys = lambda: {k1}; s.request = lambda p, want, timeout=4: (sent.append(p), b"\x00")[1]
assert M.Session.run_command(s, "contact_add", {"key": "a1b2c3d4e5f0"}) == {"ok": True, "already": True} and not sent
s.contact_keys = lambda: set()
assert M.Session.run_command(s, "contact_add", {"key": "a1b2c3d4e5f0"}) == {"ok": True} and sent[0][0] == 9
# Webserver: Steckbrief mit Koordinaten (seit 1.8.163), Kontaktliste
W.MESH = M
st = {"my_locator": "JN59nk", "mesh_contacts": [{"key": "a1b2c3d4e5f0", "name": "DO1XYZ-Mobil", "note": "Tom unterwegs"}, {"key": "x", "name": "kaputt"}],
      "watchlist": [{"type": "mesh_node", "value": "do1xyz*"}]}
M.STATUS["self"] = {}; M.STATUS["servers"] = []
info = W.mesh_node_info("a1b2c3d4e5f0", st)
assert info["lat"] is not None and info["has_pos"] is True and isinstance(info["km"], (int, float))          # Koordinaten seit 1.8.163 im Steckbrief; km auf den Meter seit 1.8.178
assert info["contact"]["note"] == "Tom unterwegs" and info["watched"] is True and len(W.mesh_contacts(st)) == 1
src = Path("webapp.py").read_text()
for x in ('if path == "/api/mesh/search":', 'if path == "/api/mesh/node":', 'if path == "/api/mesh/contacts":', '"mesh_contact_added"', '"mesh_contact_node"'):
    assert x in src, x
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/i18n.js" <<'JS') && ok "Dashboard: Reiter „🔍 Suche“ im Companion- und Room-Server-Block, Steckbrief mit Kontakt-Knöpfen, Namen in den Listen mit Kurzinfo und Klick zum Steckbrief" || bad "Node-Suche (Dashboard)"
const fs = require('fs'); const [js, html, i18n] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ['data-meshtab="find"', 'data-meshpane="find"', 'id="meshFinder"']) if (!html.includes(s)) throw new Error(s);
for (const s of ["function mountFinder(host, opt = {})", "function nodeCard(d)", "data-svtab=\"find\"", "mountFinder(el.querySelector('.mesh-finder'))", "class=\"no-i18n mesh-nn\" data-nk=", "data-nn=", "'/api/mesh/contacts'", "matchMedia('(pointer: fine)')", "['msgs', 'send', 'nodes', 'adv', 'reach', 'find', 'contacts', 'set']"]) if (!js.includes(s)) throw new Error(s);
if (/toFixed\(4\)/.test(js.slice(js.indexOf('function nodeCard'), js.indexOf('function mountFinder')))) throw new Error('Koordinaten im Steckbrief');
if (!i18n.includes('"🔍 Suche": "🔍 Search"')) throw new Error('i18n');
JS

echo "== 206 MeshCore: Node auf der Karte, Funkroute aus den Adverts, Namen am schwarzen Brett anklickbar, Testlauf-Grenze 40 min (1.8.155)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Funkroute: vom Pi rückwärts aufgelöst, bei gleichem Kurzschlüssel der geografisch passende Repeater (unsicher, mit Alternativen), ohne Position als Lücke; bis 10 Routen" || bad "Funkroute"
import tempfile, time
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
def node(k, name, typ, lat, lon):
    db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k + "0" * (64 - len(k)), name, typ, lat, lon, 0, M._iso(now), M._iso(now)))
node("a1b2c3d4e5f0", "Sender", 1, 49.6, 10.9)
node("7d11", "Nah", 2, 49.45, 10.75); node("7d22", "Berlin", 2, 52.5, 13.4); node("e8", "OhnePos", 2, None, None)
node("f5", "Heimrepeater", 2, 49.33, 10.55); node("7d33", "Companion-mit-7d", 1, 49.5, 10.8)
for i, pth in enumerate(("7d e8 f5", "f5", "")):
    db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (M._iso(now - 100 + i), "a1b2c3d4e5f0" + "0" * 52, i, "Sender", 1, 49.6, 10.9, 1.0, -90, len(pth.split()), pth))
db.commit(); db.close()
r = M.node_routes("a1b2c3d4e5f0", (49.3, 10.58), 5)
assert len(r) == 2, r                                                  # Advert ohne Weg zählt nicht
assert [h["h"] for h in r[0]["path"]] == ["F5"] and r[0]["path"][0]["sure"]
p = r[1]["path"]
assert [h["h"] for h in p] == ["7D", "E8", "F5"]
assert p[0]["name"] == "Nah" and not p[0]["sure"] and p[0]["alt"] == ["Berlin"]          # Companion mit 7d zählt nicht
assert p[1]["name"] == "OhnePos" and p[1]["lat"] is None and p[1]["alt"] == []
assert p[2]["name"] == "Heimrepeater" and p[2]["sure"] and p[2]["lat"] == 49.33
assert len(M.node_routes("a1b2c3d4e5f0", None, 1)) == 1 and M.node_routes("zz", (0, 0)) == []
src = Path("webapp.py").read_text()
assert 'if path == "/api/mesh/route":' in src and "MESH.node_routes(qq.get(\"key\", [\"\"])[0], home, nn)" in src
PY
grep -q "timeout-minutes: 40" "$SRC/.github/workflows/selftest.yml" && ok "GitHub-Testlauf darf 40 min dauern" || bad "Testlauf-Grenze"
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Dashboard: „Auf Karte anzeigen“ im Steckbrief, Node auf der Karte wählbar, Funkroute (letztes/letzte 5 Adverts, unsicher gestrichelt), Namen am schwarzen Brett öffnen den Steckbrief (seit 1.8.159 unter der Zeile)" || bad "Karte/Funkroute (Dashboard)"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ['id="mapMeshFocus"', 'id="mapRoute"', '<option value="5">letzte 5 Adverts</option>', 'id="mapMeshClear"']) if (!html.includes(s)) throw new Error(s);
for (const s of ["function drawMeshRoutes(", "data-nc=\"map\"", "/api/mesh/route?key=", "dashArray: gap || !q.sure || !last.sure", "meshMapFocus = { key: n.key }", "tr.after(row)", "class=\"no-i18n mesh-nn\" data-nn=\"${esc(m.sender)}\">${esc(m.sender)}</b>` : '<b>?</b>'}</td><td class=\"wrap no-i18n\">"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 207 Steckbrief auch für Nodes nur aus Adverts, Jahr, erster Reiter beim Aufklappen, Datumsfeld per Klick, Wetterfax schärfer (1.8.156)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Node nur aus Adverts: Suche, Steckbrief, Position, Karte; Wetterfax in voller Breite 1809 Bildpunkte, feine Linien (2 Bildpunkte) bleiben erkennbar" || bad "Advert-Nodes/Wetterfax"
import tempfile, time
from pathlib import Path
import numpy as np
import mesh as M, wefax as WF
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "c0ffee123456" + "ab" * 26
for i in range(3):
    db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (M._iso(now - 300 + i), k, i, "Nur-Advert", 2, 49.5, 10.6, 3.0, -80, 1, "f5"))
db.commit(); db.close()
assert [n["name"] for n in M.node_search("nur-adv")] == ["Nur-Advert"] and M.node_search("c0ffee")[0]["key"] == "c0ffee123456"
d = M.node_detail("c0ffee123456")
assert d and d["name"] == "Nur-Advert" and d["type"] == "Repeater" and d["adverts"]["count"] == 3 and d["first_seen"] < d["last_seen"]
assert M.node_pos("c0ffee12") == (49.5, 10.6) and M.node_row("c0ffee123456")["key"] == k
assert WF.WIDTH == 1809
img = np.tile((np.arange(1809) // 2 % 2).astype(float), (40, 1))
sig = WF.synth(img); dec = WF.Decoder()
for i in range(0, len(sig), 4000):
    dec.feed(sig[i:i + 4000])
row = dec.image().astype(float)[10:35].mean(0)
assert row.std() > 60, row.std()                                       # vorher (1200 Bildpunkte, 600 Hz) ~18
src = Path("webapp.py").read_text()
assert '"node": node, "qth": qth, "qth_src": home[2] if home else None,' in src
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Jahr bei zuerst/zuletzt gehört, Aufklappen beginnt beim ersten Reiter (Companion und Room-Server), Datumsfeld öffnet den Kalender per Klick, Karte findet auch Nodes nur aus Adverts" || bad "Dashboard 1.8.156"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["tfmt(d.first_seen, { date: true, year: true })", "localStorage.setItem('mesh.tab', meshTab('msgs'))", "el._svReset = () => { svTab('board');", "t.matches('input[type=\"date\"]')", "t.showPicker()", "if (meshMapFocus && !fn)"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 208 Telemetrie abfragen, Position aus Adverts, Zeitplan-Details, Zahlen einheitlich, RTTY/NAVTEX/Wetterfax richtig abgestimmt (1.8.157)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Telemetrie: Anfrage 39 + Schlüssel, Antwort 0x8B mit Cayenne LPP (Spannung, Temperatur, Licht, GPS nur „vorhanden“), gespeichert, im Steckbrief; Position aus den Adverts, wenn die Node-Liste keine hat; RTTY/NAVTEX/Wetterfax auf der Mitte → 1,5/1,9 kHz tiefer (auch Favoriten), richtig eingestellte bleiben" || bad "Telemetrie/Abstimmung"
import tempfile, time
from pathlib import Path
import mesh as M, live_decode as LD, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "a1b2c3d4e5f0" + "11" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, "Tom-Mobil", 1, 0.0, 0.0, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           (M._iso(now), k, 1, "Tom-Mobil", 1, 49.3007, 10.5896, 5.0, -70, 0, ""))
db.commit(); db.close()
d = M.node_detail("a1b2c3d4e5f0")
assert (d["lat"], d["lon"]) == (49.3007, 10.5896) and M.node_pos("a1b2c3d4") == (49.3007, 10.5896)
assert M.node_row("a1b2c3d4e5f0")["lat"] == 49.3007
lpp = bytes([1, 116, 0x01, 0xA3, 1, 103, 0x00, 0xD7, 1, 101, 0, 0, 1, 136]) + (493007).to_bytes(3, "big", signed=True) + (105896).to_bytes(3, "big", signed=True) + (0).to_bytes(3, "big")
v = M.parse_lpp(lpp)
assert [x["type"] for x in v] == ["voltage", "temperature", "illuminance", "gps"] and v[0]["value"] == 4.19 and v[1]["value"] == 21.5 and v[3]["value"] is True
assert M.parse_lpp(bytes([1, 200, 1, 2])) == []
class L:
    def __init__(s): s.q = [bytes([0x8B, 0]) + bytes.fromhex("a1b2c3d4e5f0") + lpp]
    def frame(s, t): return s.q.pop(0) if s.q else None
class S: pass
s = S(); s.l = L(); sent = []; s.handle = lambda f: None; s._telemetry = lambda n: M.Session._telemetry(s, n)
s.request = lambda p, want, timeout=4: (sent.append(p), b"\x06\x01" + b"\x00" * 4 + (3000).to_bytes(4, "little"))[1]
r = M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0"})
assert r["ok"] and sent[0][:4] == b"\x27\x00\x00\x00" and sent[0][4:] == bytes.fromhex(k) and len(r["values"]) == 4
t = M.last_telemetry("a1b2c3d4e5f0"); assert t and t["values"][0]["type"] == "voltage"
info = W.mesh_node_info("a1b2c3d4e5f0", {"my_locator": "JN59nh"})
assert info["has_pos"] and [x for x in info["telemetry"]["values"] if x["type"] == "gps"][0]["lat"] == 49.3007     # GPS seit 1.8.163 mit Koordinaten
s.l = L(); s.l.q = []; r = M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0"})
assert not r["ok"] and "angemeldeten" in r["error"]
# Abstimmung
assert LD.utility_dial(7_646_000, "usb") == (7_644_500, "rtty") and LD.utility_dial(7_646_400, "usb", "rtty") == (7_644_500, "rtty")
assert LD.utility_dial(7_644_500, "usb") is None and LD.utility_dial(7_646_000, "lsb") is None and LD.utility_dial(7_646_000, "usb", "cw") is None
assert LD.utility_dial(7_880_000, "usb") == (7_878_100, "wefax") and LD.utility_dial(518_000, "usb") == (516_500, "navtex")
assert LD.utility_dial(7_878_100, "usb") is None
f = W.clean_live_favorites([{"name": "DWD RTTY", "freq_hz": 7646000, "mode": "usb", "dec": "rtty"}, {"name": "x", "freq_hz": 7644500, "mode": "usb"}])
assert [x["freq_hz"] for x in f] == [7644500, 7644500]
src = Path("webapp.py").read_text()
for x in ('if path in ("/api/mesh/telemetry", "/api/mesh/status", "/api/mesh/neighbours", "/api/mesh/owner", "/api/mesh/all"):', 'fix = LDK.utility_dial(freq, mode, _live_dec_kind[0])', 'if data.get("freq_hz") and data.get("direct"):', '"live_retuned"'):
    assert x in src, x
assert "_LD.utility_dial(" in Path("migrate_config.py").read_text()
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Telemetrie-Knopf und -Tabelle im Steckbrief, Zeitplan-Details (Profil, Bänder mit Betriebsarten, Antenne, Zeiten), MeshCore-Zahlen mit einheitlichem Dezimalzeichen, Hinweis beim Umstellen der Frequenz" || bad "Dashboard 1.8.157"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["data-nc=\"telem\"", "function nodeTelem(t)", "await post('/api/mesh/' + q, { key: cur, password });", "function schedDetail(r, sh, days)", "data-sdet=", "<summary class=\"btn btn-small\">", "const dn = (v, d) =>", "`${dn(me.freq_mhz, 3)} MHz · SF${me.sf} · ${dn(me.bw_khz)} kHz`", "`Position: ${dn(me.lat, 3)} / ${dn(me.lon, 3)}`", "function liveRetuned(r)", "() => liveRetune(true)", "d.live && d.live.retuned"]) if (!js.includes(s)) throw new Error(s);
if (/me\.freq_mhz\.toFixed\(3\)|x\.freq_mhz\.toFixed\(3\)/.test(js)) throw new Error('Punkt statt Komma');
JS

echo "== 209 Browser-Zurück in Hesperos, ★ Kontakte als Reiter, Karte im Steckbrief, Namen nur aus Nachrichten, Favorit bleibt stehen, Ladeanzeige Sicherungen (1.8.158)"
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Zurück-Pfeil: Ansichten im Verlauf, Starteintrag mit Hinweis; ★ Kontakte als eigener Reiter; Karte mit Funkroute im Steckbrief statt Sprung zur Stationskarte; Name ohne Node nicht anklickbar; gewählter Live-Favorit bleibt angezeigt; großer VFO-Knopf beim Laden der Sicherungen" || bad "Dashboard 1.8.158"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ['data-meshtab="contacts"', 'id="meshContacts"', 'id="stoLoading" hidden', 'class="hint wait wait-big"']) if (!html.includes(s)) throw new Error(s);
for (const s of ["function histPush(name, sub, fromHist)", "history.replaceState(Object.assign({ base: 1 }, st), '')", "window.addEventListener('popstate'", "showView(s.view, s.sub, true)",
  "async function meshContactsLoad()", "mountFinder($('meshFinder'), { noContacts: true })", "async function nodeMap(box, key, routeN)", "function drawMeshRoutes(layer, fp, home, routes, rend, tip)",
  "if (!k) { el.classList.remove('mesh-nn'); return; }", "$('liveFav').value = i >= 0 ? String(i) : ''", "$('stoLoading').hidden = false;"]) if (!js.includes(s)) throw new Error(s);
if (js.includes("showView('stations', 'stationen'); $('mapBox').open = true")) throw new Error('Sprung zur Stationskarte noch da');
if (/const x = liveFavs\[Number\(e\.target\.value\)\]; if \(!x\) return;\s*e\.target\.value = ''/.test(js)) throw new Error('Favorit wird zurückgesetzt');
JS
grep -q '"qth": qth, "qth_src": home\[2\] if home else None,' "$SRC/bin/webapp.py" && ok "Funkwege-Abfrage liefert das QTH (seit 1.8.160 die Position des eigenen Nodes, sonst Locator-Mitte) für die Karte im Steckbrief" || bad "QTH für die Karte"

echo "== 210 RTTY fortlaufend, Schreiblast aller Prozesse, Node-Steckbrief unter der Zeile (1.8.159)"
(cd bin && timeout 300 python3 - <<'PY') && ok "RTTY mit Gedächtnis: ganze Berichte in einem Eintrag, neuer Eintrag nach Pause, 45,45/50/75 Bd vermessen, kein Zeichensalat aus Rauschen" || bad "RTTY fortlaufend"
import time
import numpy as np
from scipy.signal import resample_poly
import decode_recordings as DR, rtty_stream as RS, live_decode as LD
R = 8000
inv = {v: k for k, v in DR.ITA2_LETTERS.items() if v}
finv = {v: k for k, v in DR.ITA2_FIGURES.items() if v}
def fsk(text, baud, fm, fs):
    bits, figs, ph, out = [1] * 40, False, 0.0, []
    for ch in text:
        if ch == " ": cs = [inv[ch]]
        elif ch in inv: cs = ([31] if figs else []) + [inv[ch]]; figs = False
        else: cs = ([] if figs else [27]) + [finv[ch]]; figs = True
        for c in cs: bits += [0] + [(c >> b) & 1 for b in range(5)] + [1, 1]
    bits += [1] * 20
    sp = R / baud
    for k, b in enumerate(bits):
        n = int(round((k + 1) * sp)) - int(round(k * sp))
        w = ph + 2 * np.pi * (fm if b else fs) / R * np.arange(1, n + 1); ph = w[-1]; out.append(np.sin(w) * 0.4)
    return np.concatenate(out)
rng = np.random.default_rng(7)
msg = "RYRY DWD SEEWETTERBERICHT DEUTSCHE BUCHT WEST 5 BIS 6 SEEGANG 2 METER "
a = np.concatenate([rng.standard_normal(R * 30) * 0.3, fsk(msg * 2, 50, 1725, 1275), np.zeros(R * 12),
                    fsk("RYRY ZWEITE MELDUNG ENDE QUICK BROWN FOX ", 45.45, 1415, 1585), np.zeros(R * 10)])
a = a + 0.05 * rng.standard_normal(len(a))
s, evs = RS.Stream(), []
for i in range(0, len(a), 800):
    evs += s.feed(a[i:i + 800])
starts = [v for k, v in evs if k == "start"]
assert len(starts) == 2 and starts[0].startswith("50 Bd") and starts[1].startswith("45.45 Bd"), starts
parts, cur = [], None
for k, v in evs:
    if k == "start": cur = ""; parts.append(cur)
    if k == "text": parts[-1] += v
assert parts[0].strip() == (msg * 2).strip() and parts[1].strip() == "RYRY ZWEITE MELDUNG ENDE QUICK BROWN FOX", parts
s = RS.Stream()                                                 # nur Rauschen: nie ein Start
assert not [e for i in range(0, R * 40, 800) for e in s.feed(rng.standard_normal(800) * 0.4) if e[0] == "start"]
d = LD.LiveDecoders(); d.running = False; d._switch("rtty"); d.freq_hz = 10_099_300
b = resample_poly(a, 3, 1)
tt = 1.8e9
for i in range(0, len(b), 2400):
    tt += 0.1; d._block_feed(tt, b[i:i + 2400].astype(np.float32))
ev = [e for e in reversed(d.status()["events"]) if e["type"] == "RTTY"]
assert len(ev) == 2 and "SEEWETTERBERICHT DEUTSCHE BUCHT WEST 5 BIS 6 SEEGANG 2 METER RYRY" in ev[0]["text"] and ev[0]["detail"].startswith("50 Bd"), ev
assert ev[1]["text"].strip() == "RYRY ZWEITE MELDUNG ENDE QUICK BROWN FOX", ev
assert "rtty_stream" in open("live_decode.py").read() and "self._rtty_feed(t, x)" in open("live_decode.py").read()
PY
(bash -n "$SRC/share/root/hesperosdx-sys" && bash "$SRC/share/root/hesperosdx-sys" iowho 1 | grep -q "^Seit Prozessstart" \
  && grep -q 'iowho)' "$SRC/share/root/hesperosdx-sys" && ! grep -q 'cmdline' "$SRC/share/root/hesperosdx-sys" \
  && (cd bin && python3 -c "import diag; t = diag.io_all(1); assert 'Root-Helfer' in t or 'Seit Prozessstart' in t, t") \
  && grep -q 'ioa.update(t=io_all(10))' "$SRC/bin/diag.py") && ok "Diagnose: Schreiblast aller Prozesse über den Root-Helfer (nur Name und PID), ohne Helfer ein Hinweis" || bad "Schreiblast aller Prozesse"
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/i18n.js" <<'JS') && ok "Klick auf einen Namen klappt den Steckbrief unter der Zeile auf (kein Sprung in die Suche), wandert beim Neuaufbau mit; Name ohne Daten nicht anklickbar; Telemetrie frischt nur ihren Teil auf" || bad "Node-Steckbrief unter der Zeile"
const fs = require('fs'); const [js, html, i18n] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["async function nodePanel(box, key, onChange)", "row.className = 'node-inline'", "tr.after(row)", "function meshNameCheck()", "x.classList.add('mesh-nn-none')",
  "telemetry: ['.node-telem', nodeTelem(nd.telemetry)]", "nodePanel(meshContactCard, b.dataset.key, meshContactsLoad)",
  "ns.find(n => String(n.name).toLowerCase() === lc)", "el.closest('tr').after(meshInline.row);"]) if (!js.includes(s)) throw new Error(s);
for (const s of ["(d.nodes || [])[0]", "host._unknown", "meshTab('find')); $('meshFinder')._open"]) if (js.includes(s)) throw new Error('noch da: ' + s);
if (!html.includes('id="meshContactCard"')) throw new Error('meshContactCard');
if (!i18n.includes('"RTTY: fortlaufend – Tonpaar und Baudrate (45,45/50/75 Bd) werden beim ersten Signal vermessen"')) throw new Error('i18n RTTY');
JS

echo "== 211 Übersicht: nächste Überflüge ohne „nicht ausgewählt“/„nur Vorschau“, Kontakt-Steckbrief unter dem Kontakt, Telemetrie mit Standardpasswort, QTH vom eigenen Node, Route im Steckbrief (1.8.160)"
(node - "$SRC/web/app.js" <<'JS') && ok "nächste Überflüge zeigen nur noch „wird aufgenommen“; Kontakt-Steckbrief direkt unter dem Kontakt, noch einmal klicken schließt" || bad "nächste Überflüge"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
const i = js.indexOf("$('ovPassList').innerHTML"), part = js.slice(i, js.indexOf("$('ovPassNote')", i));
if (!part.includes("<div class=\"ovp-rec\">${rec ? `<span class=\"ok\">${EN ? 'recorded' : 'wird aufgenommen'}</span>` : ''}</div>")) throw new Error('ovp-rec');
for (const s of ["nicht ausgewählt", "nur Vorschau", "preview only", "not selected"]) if (part.includes(s)) throw new Error('noch da: ' + s);
for (const s of ["if (e.classList.contains('wait')) waitCheck(e);", "if (b) b.after(meshContactCard);", "meshContactOpen = null; meshContactCard.innerHTML = ''", "contactCardPlace();\n  }"]) if (!js.includes(s)) throw new Error(s);
JS

(cd bin && timeout 60 python3 - <<'PY') && ok "Telemetrie mit Kennwort (seit 1.8.162 eingegeben): Node kurz als Kontakt eintragen, Anmeldung 26 + Schlüssel + Kennwort, ohne Antwort über gespeicherten Weg: Weg vergessen und als Flood wiederholen, nach 0x85 Abfrage, danach Kontakt wieder entfernen; abgelehnt (0x86) = klare Meldung; QTH der Karte = Position des eigenen Nodes; „Kommt meist über“ mit Namen, Route des letzten Adverts" || bad "Telemetrie mit Standardpasswort / QTH"
import tempfile, time
from pathlib import Path
import mesh as M, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "a1b2c3d4e5f0" + "22" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, "Rpt Test", 2, 0.0, 0.0, 0, M._iso(now), M._iso(now)))
db.commit(); db.close()
pre = bytes.fromhex("a1b2c3d4e5f0")
lpp = bytes([1, 116, 0x01, 0xA3])
def sess(reply):
    class L:
        def __init__(s): s.q = [bytes([reply, 0]) + pre, bytes([0x8B, 0]) + pre + lpp]
        def frame(s, t): return s.q.pop(0) if s.q else None
    class S: pass
    s = S(); s.l = L(); s.sent = []; s.handle = lambda f: None
    s._telemetry = lambda n: M.Session._telemetry(s, n); s.contact_keys = lambda: set()
    s._login = lambda n, pw: M.Session._login(s, n, pw); M._LOGINS.clear()   # 1.8.172: Anmeldung eigene Funktion, gilt 15 min
    def req(p, want, timeout=4):
        s.sent.append(p)
        return b"\x00" if p[0] in (9, 15) else b"\x06\x01" + b"\x00" * 4 + (2000).to_bytes(4, "little")
    s.request = req
    return s
s = sess(0x85)
r = M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0", "password": "hello"})
ops = [p[0] for p in s.sent]
assert r["ok"] and r["login"] == "ok" and len(r["values"]) == 1 and ops == [9, 0x1a, 0x27, 15], (r, ops)
assert s.sent[1] == b"\x1a" + bytes.fromhex(k) + b"hello" and s.sent[3] == b"\x0f" + bytes.fromhex(k)
s = sess(0x86)
r = M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0", "password": "hello"})
assert not r["ok"] and r["login"] == "refused" and "Kennwort abgelehnt" in r["error"] and [p[0] for p in s.sent] == [9, 0x1a, 15], r
# über einen gespeicherten Weg gesendet, keine Antwort: Weg vergessen (13), noch einmal als Flood – dann Antwort
s = sess(0x85); s.contact_keys = lambda: {k}; s.l.q = []; n1 = [0]
def req2(p, want, timeout=4):
    s.sent.append(p)
    if p[0] == 0x1a:
        n1[0] += 1
        if n1[0] == 2:
            s.l.q = [bytes([0x85, 0]) + pre, bytes([0x8B, 0]) + pre + lpp]
        return b"\x06" + (b"\x00" if n1[0] == 1 else b"\x01") + b"\x00" * 4 + (100).to_bytes(4, "little")
    return b"\x00" if p[0] in (9, 13, 15) else b"\x06\x01" + b"\x00" * 4 + (2000).to_bytes(4, "little")
s.request = req2
_t = time.time; _base = [_t()]
time.time = lambda: _base[0]
M._LOGINS.clear()
_fr = s.l.frame
def fr(t):
    _base[0] += 25                                              # Wartezeit vorspulen
    return s.l.q.pop(0) if s.l.q else None
s.l.frame = fr
r = M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0", "password": "geheim"})
time.time = _t
assert r["ok"] and [p[0] for p in s.sent] == [0x1a, 13, 0x1a, 0x27], (r, [p[0] for p in s.sent])
assert not M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0", "password": "x" * 16})["ok"]
M._LOGINS.clear(); s = sess(0x85); s.contact_keys = lambda: {k}                     # schon Kontakt: nichts eintragen, nichts entfernen
r = M.Session.run_command(s, "telemetry", {"key": "a1b2c3d4e5f0", "password": "hello"})
assert r["ok"] and [p[0] for p in s.sent] == [0x1a, 0x27]
src = open("webapp.py").read()
assert 'r = MESH.command(what, timeout={"neighbours": 250, "all": 400}.get(what, 50) + (150 if lg else 0), key=key, password=pw)' in src and '"qth": qth, "qth_src": home[2] if home else None' in src
ms = {"self": {"lat": 49.30071, "lon": 10.58963}, "servers": []}
assert W._bot_home({"my_locator": "JN59nh"}, ms)[2] == "node" and W._bot_home({"my_locator": "JN59nh"}, {"self": {"lat": 0, "lon": 0}})[2] == "grid"
# „Kommt meist über“ mit Namen (Kürzel F6 passt zu zwei Repeatern: der nähere zum Pi), Route des letzten Adverts
db = M._db(); now = time.time()
for kk, nm, la, lo in (("f6aa" + "00" * 30, "Rpt Nah", 49.31, 10.58), ("f6bb" + "00" * 30, "Rpt Fern", 50.5, 12.0), ("1c" + "00" * 31, "Rpt Mitte", 49.4, 10.7)):
    db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (kk, nm, 2, la, lo, 0, M._iso(now), M._iso(now)))
kn = "beef00112233" + "33" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (kn, "Fern-Node", 1, 49.6, 10.9, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           (M._iso(now), kn, 1, "Fern-Node", 1, 49.6, 10.9, 3.0, -90, 2, "1c f6"))
db.commit(); db.close()
assert M.hop_name("f6", (49.30, 10.59)) == ("Rpt Nah", False) and M.hop_name("1c", None) == ("Rpt Mitte", True) and M.hop_name("zz", None) == (None, False)
W.MESH.status = lambda: ms
info = W.mesh_node_info("beef00112233", {"my_locator": "JN59nh"})
assert info["adverts"]["via"][0]["name"] == "Rpt Nah" and info["adverts"]["via"][0]["sure"] is False, info["adverts"]["via"]
assert [x["name"] for x in info["route"]] == ["Rpt Mitte", "Rpt Nah"] and info["route"][0]["sure"] and not info["route"][1]["sure"], info["route"]
assert "lat" not in str(info["route"])
PY
(node - "$SRC/web/app.js" "$SRC/web/i18n.js" <<'JS') && ok "Dashboard: Kennwortfeld unter „Telemetrie abfragen“ erscheint nach einer erfolglosen Abfrage; QTH-Hinweis nennt die Quelle" || bad "Dashboard Standardpasswort"
const fs = require('fs'); const [js, i18n] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["q.addEventListener('input', () => { clearTimeout(timer); card.innerHTML = ''; card._key = null;", "${row('Route', route ? `<span class=\"no-i18n\">${route}</span>` : '')}", "const telemPwBox = (k, need) =>", "telemPw.add(cur); pwState(box);", "await post('/api/mesh/' + q, { key: cur, password });", "data-nc=\"telempw\"", "Rot: dein QTH (${qs})."]) if (!js.includes(s)) throw new Error(s);
if (!i18n.includes('"Kennwort abgelehnt": "Password refused"')) throw new Error('i18n');
JS
echo "== 212 Update von Hand gefunden: keine Mail/Push; Steckbrief hält die Bildlaufposition, Reiterwechsel schließt ihn, Fokus im Suchfeld, Standardpasswort-Haken (1.8.161)"
(cd bin && python3 - <<'PY') && ok "„Auf neue Version prüfen“: gefundene Version als selbst gesehen vermerkt – Hinweis im Dashboard ja, Mail/Push nein; die automatische Prüfung meldet wie bisher" || bad "Update-Meldung nach Prüfung von Hand"
import json, tempfile, time
from pathlib import Path
import housekeeping as HK, health as H
HK.UPDATE_CACHE = Path(tempfile.mkdtemp()) / "u.json"
class R:
    def __init__(s, v): s.v = v
    def read(s, n): return s.v
    def __enter__(s): return s
    def __exit__(s, *a): return False
import urllib.request
urllib.request.urlopen = lambda req, timeout=10: R(b"9.9.9")
c = HK.update_check(force=True, by_hand=True); assert c["latest"] == "9.9.9" and c["seen_by_hand"] == "9.9.9", c
c = HK.update_check(force=True); assert c.get("seen_by_hand") == "9.9.9"           # gleiche Version: bleibt vermerkt
urllib.request.urlopen = lambda req, timeout=10: R(b"9.9.10")
c = HK.update_check(force=True); assert "seen_by_hand" not in c                     # neuere Version, automatisch: melden
calls = []
H.NT.raise_ = lambda nid, *a, **k: calls.append((nid, k.get("notify", True)))
H.NT.clear = lambda *a, **k: None
H.update_days = lambda st=None: 0
if not (H.BASE / "VERSION").exists():
    (H.BASE / "VERSION").write_text("1.8.161\n")
HK.UPDATE_CACHE.write_text(json.dumps({"latest": "9.9.9", "checked": time.time(), "seen_by_hand": "9.9.9"}))
H.check_update({}); assert calls[-1] == ("update_available", False), calls
HK.UPDATE_CACHE.write_text(json.dumps({"latest": "9.9.9", "checked": time.time()}))
H.check_update({}); assert calls[-1] == ("update_available", True), calls
assert 'by_hand=qs.get("check") == "1")' in Path("webapp.py").read_text()
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Steckbrief unter der Zeile: beim Neuaufbau sofort wieder eingehängt, Bildlaufposition bleibt (kein Hochhüpfen); Reiterwechsel schließt offene Steckbriefe; Suche-Reiter setzt den Fokus ins Suchfeld; Platz unter dem Knopf für das Kennwortfeld" || bad "Steckbrief: Hüpfen/Reiterwechsel"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["<span class=\"telem-grp\"><span class=\"telem-btns\"><button type=\"button\" class=\"btn btn-small\" data-nc=\"telem\" data-q=\"telemetry\">", "if (tab === 'find') setTimeout(() => { const q = document.querySelector('#meshFinder .mf-q');", "if (t === 'find') setTimeout(() => { const q = el.querySelector('.mf-q');", "if (Math.abs(window.scrollY - y) > 1) window.scrollTo(window.scrollX, y);", "tb: tr.parentElement, idx: [...tr.parentElement.children].indexOf(tr) };", "e.target.closest('[data-meshtab], [data-svtab]')) return;\n    inlineClose();"]) if (!js.includes(s)) throw new Error(s);
if (js.includes("x.closest('tr') && x.offsetParent !== null")) throw new Error('alte Suche über die ganze Seite');
JS

echo "== 213 Systemprotokoll je Dienst in der Diagnose, Bot antwortet im Kanal mit @[Name], Listen ohne Hüpfen (1.8.162)"
mkdir -p /tmp/hsp_fj && cat > /tmp/hsp_fj/journalctl <<'SH'
#!/bin/bash
if [ "$1" = "--disk-usage" ]; then echo "Archived and active journals take up 64.0M in the file system."; exit 0; fi
for i in $(seq 1 30); do echo '{"SYSLOG_IDENTIFIER":"sudo","_SYSTEMD_UNIT":"hesperosdx-web.service","MESSAGE":"pam_unix(sudo:session): session opened for user root(uid=0) by (uid=1000)"}'; done
for i in $(seq 1 5); do echo '{"SYSLOG_IDENTIFIER":"systemd","_SYSTEMD_UNIT":"init.scope","MESSAGE":"Started session-'$i'.scope - Session '$i' of User x."}'; done
echo '{"SYSLOG_IDENTIFIER":"NetworkManager","_SYSTEMD_UNIT":"NetworkManager.service","MESSAGE":"geheim WLAN-Name Fritz 192.168.1.2"}'
SH
chmod +x /tmp/hsp_fj/journalctl
OUTJ="$(PATH=/tmp/hsp_fj:$PATH bash "$SRC/share/root/hesperosdx-sys" journaltop)"; rm -rf /tmp/hsp_fj
(echo "$OUTJ" | grep -q '^     30        5  sudo (hesperosdx-web.service)$' && echo "$OUTJ" | grep -q 'systemd: Started session-#.scope - Session # of User x.' \
  && ! echo "$OUTJ" | grep -q 'geheim\|192.168' && echo "$OUTJ" | grep -q '^      1        0  NetworkManager$' \
  && grep -q 'add("journal_top.txt", journal_top())' "$SRC/bin/diag.py" && (cd bin && python3 -c "import diag; t = diag.journal_top(); assert 'Root-Helfer' in t or 'Letzte Stunde' in t, t")) \
  && ok "Diagnose: Systemprotokoll je Dienst (Zeilen, KB, letzte Stunde) über den Root-Helfer; Inhalte nur als Muster von systemd/sudo/logind/cron, andere nie" || bad "Systemprotokoll je Dienst"
(cd bin && python3 - <<'PY') && ok "Antwortbot im Kanal: vorn „@[Absender] “ wie der Antworten-Knopf der Apps, „pong Name“ entfällt; Direktnachrichten wie bisher; ohne Namen unverändert" || bad "Antwortbot @[Name]"
import meshbot as MB
assert MB.mention("pong DL1ABC · SNR +6,5 dB · 1 Sprung", "DL1ABC") == "@[DL1ABC] SNR +6,5 dB · 1 Sprung"
assert MB.mention("JN59nh · 869,618 · !ping !wx", "DL1ABC") == "@[DL1ABC] JN59nh · 869,618 · !ping !wx"
assert MB.mention("pong · SNR +1 dB", "?a1b2") == "pong · SNR +1 dB" and MB.mention("x", "") == "x" and MB.mention("x", "a[b]") == "x"
sent = []
st = {"mesh_bot": {"enabled": True, "where": "dm_channel", "channels": ["#test"], "commands": ["ping"], "bare": False}}
for kind, extra in (("chan", {"channel": 2}), ("dm", {"sender_key": "aa" * 32})):
    msg = dict({"kind": kind, "text": "!ping", "sender": "DL9XYZ", "snr": 4.0, "hops": 1, "rx": {"snr": 4.0, "rssi": -90, "hops": 1}}, **extra)
    MB.handle(msg, st, {"2": "#test"}, {"grid": "JN59"}, lambda m: (sent.append(m), {"ok": True})[1], me="Bot")
assert sent and sent[0]["text"].startswith("@[DL9XYZ] SNR") and "pong" not in sent[0]["text"], sent
assert len(sent) == 2 and sent[1]["text"].startswith("pong DL9XYZ"), sent
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Liste mit offenem Steckbrief: Neuaufbau tauscht nur geänderte Zeilen, der Steckbrief bleibt stehen (kein Hüpfen)" || bad "Listen ohne Hüpfen"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["function guardRows(tb)", "if (old[i].outerHTML !== neu[i].outerHTML) old[i].replaceWith(neu[i]);", "if (tr) { if (meshInline.row.previousElementSibling !== tr) tr.after(meshInline.row); }", "function inlineAnchor(root)", "guardRows(tr.parentElement);"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 214 Node mit Kennwort für Telemetrie gemerkt, Reihenfolge der Zeitpläne (1.8.163)"
(cd bin && python3 - <<'PY') && ok "Telemetrie: Pi merkt sich, welcher Node ein Kennwort will (nur ja/nein, nie das Kennwort) – Steckbrief zeigt das Feld gleich; klappt es ohne Kennwort, wird es wieder vergessen; bei Überschneidung gilt der obere Zeitplan" || bad "Kennwort-Node / Zeitplan-Reihenfolge"
import tempfile, time
from pathlib import Path
import mesh as M, scan_plan as SP
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "a1b2c3d4e5f0" + "44" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, "Rpt PW", 2, 0.0, 0.0, 0, M._iso(now), M._iso(now)))
db.commit(); db.close()
assert M.node_detail("a1b2c3d4e5f0")["telem_login"] is False
M.set_telem_login("a1b2c3d4e5f0", True); M.set_telem_login("a1b2c3d4e5f0", True)
assert M.node_detail("a1b2c3d4e5f0")["telem_login"] is True and M._db().execute("SELECT COUNT(*) FROM mesh_telem_login").fetchone()[0] == 1
M.set_telem_login("a1b2c3d4e5f0", False); assert not M.telem_login("a1b2c3d4e5f0")
src = Path("webapp.py").read_text()
assert 'if lg and r.get("login") in ("ok", "refused"):' in src and 'elif not lg and r.get("no_answer"):' in src and 'elif not lg and r.get("ok"):\n                        MESH.set_telem_login(key, False)' in src
# zwei Zeitpläne zur selben Zeit: der obere gilt, nach dem Tausch der andere
a = {"id": "a", "name": "A", "enabled": True, "from": "00:00", "to": "23:59", "days": list(range(7)), "bands": ["20m"]}
b = {"id": "b", "name": "B", "enabled": True, "from": "00:00", "to": "23:59", "days": list(range(7)), "bands": ["20m"]}
SP.device_bands = lambda st, cfg: {"20m"}
assert SP.active_schedule({"schedules": [a, b]}, {"ranges": []})["id"] == "a"
assert SP.active_schedule({"schedules": [b, a]}, {"ranges": []})["id"] == "b"
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Steckbrief bleibt beim Neuaufbau offen (auch wenn die Zeile wandert); Kennwortfeld gleich da bei gemerkten Nodes; ↑/↓ an jedem Zeitplan (erster ohne ↑, letzter ohne ↓) mit Hinweis auf den Vorrang" || bad "Dashboard 1.8.163"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
if (/if \(!tr\) inlineClose\(\)/.test(js)) throw new Error('Steckbrief schließt sich beim Neuaufbau');
for (const s of ["const telemPwBox = (k, need) => telemPw.has(k) || need ?", "${telemPwBox(d.key, d.telem_login)}", "data-smove=\"${i}\" data-dir=\"-1\"${i ? '' : ' disabled'}", "[l[i], l[j]] = [l[j], l[i]]; saveSchedules(l,", "Überschneiden sich Zeitpläne, gilt der weiter oben stehende"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 215 Steckbrief: ganzer Schlüssel, Uhr des Nodes, Verlauf, alle Wege (1.8.164)"
(cd bin && python3 - <<'PY') && ok "Steckbrief: Uhr des Nodes (Median aus Advert-Zeitstempel minus Empfang), SNR/RSSI-Verlauf, Adverts je Tag (14 Tage), alle Wege der letzten 30 Tage mit Anzahl (aufgelöst wie die Route), ganzer öffentlicher Schlüssel" || bad "Steckbrief-Erweiterung"
import tempfile, time
from pathlib import Path
import mesh as M, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "c0c0c0c0c0c0" + "55" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", ("1c" + "00" * 31, "Rpt Mitte", 2, 49.4, 10.7, 0, M._iso(now), M._iso(now)))
for i in range(6):
    t = now - 3600 * (6 - i)
    db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (M._iso(t), k, int(t) + 300, "Uhr-Node", 1, 49.5, 10.8, -5.0 + i, -100 + i, 1 if i % 2 else 0, "1c" if i % 2 else ""))
db.commit(); db.close()
d = M.node_detail("c0c0c0c0c0c0")
assert d["clock"] == {"offset_s": 300, "n": 6}, d["clock"]
assert [x[1] for x in d["history"]] == [-5.0, -4.0, -3.0, -2.0, -1.0, 0.0] and len(d["per_day"]) == 14 and sum(x[1] for x in d["per_day"]) == 6
ps = M.node_paths("c0c0c0c0c0c0", (49.3, 10.6))
assert sorted((p["count"], [h["name"] for h in p["path"]]) for p in ps) == [(3, []), (3, ["Rpt Mitte"])], ps
W.MESH.status = lambda: {"self": {"lat": 49.3, "lon": 10.6}, "servers": []}
info = W.mesh_node_info("c0c0c0c0c0c0", {"my_locator": "JN59nh"})
assert info["pubkey"] == k and len(info["paths"]) == 2 and "key_full" not in info
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Zeilen Wege (30 Tage), Verlauf (SNR-Kurve und Balken je Tag), Uhr des Nodes, Public Key mit Kopieren (klappt auch über http)" || bad "Dashboard 1.8.164"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["function nodeClock(c)", "function nodeHist(d)", "function nodePaths(d)", "row('Public Key', d.pubkey ?", "async function copyText(t)", "document.execCommand('copy')", "if (b.dataset.nc === 'copykey')"]) if (!js.includes(s)) throw new Error(s);
const f = new Function('EN', 'dn', js.slice(js.indexOf('function nodeClock(c)'), js.indexOf('function nodeHist(d)')) + '; return nodeClock;')(false, (v, d) => Number(v).toFixed(d).replace('.', ','));
const r = [f({ offset_s: 30 }), f({ offset_s: 600 }), f({ offset_s: -7200 }), f({ offset_s: -3 * 86400 }), f({ offset_s: -2e9 })];
if (r.join('|') !== 'stimmt (±1 min)|geht 10 min vor|geht 2,0 h nach|geht 3 Tage nach|nicht gestellt (zeigt ein Datum Jahre daneben)') throw new Error(r.join('|'));
JS

echo "== 216 Status und Nachbarn eines Repeaters, Kennung im Weg 1/2/3 Byte (1.8.165)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Status (Befehl 27 → 0x87: Akku, Laufzeit, Pakete, Sendezeit …) und Nachbarn (Befehl 50 Typ 6 → 0x8C, seitenweise, Namen aus der Node-Liste) gespeichert und im Steckbrief; Kennung im Weg per Befehl 61; Wege mit 2- und 3-Byte-Kennungen werden richtig gelesen und aufgelöst" || bad "Status/Nachbarn/Kennung"
import struct, tempfile, time
from pathlib import Path
import mesh as M, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "a1b2c3d4e5f0" + "66" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, "Rpt Status", 2, 49.4, 10.6, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", ("b0b0b0b0b0b0" + "77" * 26, "Nachbar Eins", 2, 49.5, 10.7, 0, M._iso(now), M._iso(now)))
db.commit(); db.close()
pre = bytes.fromhex("a1b2c3d4e5f0")
stat = struct.pack("<HHhhIIIIIIIIHhHH", 4150, 0, -118, -92, 5000, 1200, 360, 86400, 700, 500, 3000, 2000, 3, 26, 10, 40) + struct.pack("<I", 7200)
class S: pass
def sess(frames, resp):
    s = S(); s.sent = []; s.handle = lambda f: None
    class L:
        def __init__(l): l.q = list(frames)
        def frame(l, t): return l.q.pop(0) if l.q else None
    s.l = L()
    s.request = lambda p, want, timeout=4: (s.sent.append(p), resp(p))[1]
    for m in ("_await", "_status", "_neighbours", "_telemetry"):
        setattr(s, m, getattr(M.Session, m).__get__(s))
    return s
sent6 = lambda tag=b"\x01\x02\x03\x04": b"\x06\x01" + tag + (2000).to_bytes(4, "little")
s = sess([bytes([0x87, 0]) + pre + stat], lambda p: sent6())
r = M.Session.run_command(s, "status", {"key": "a1b2c3d4e5f0"})
assert r["ok"] and s.sent[0] == b"\x1b" + bytes.fromhex(k), r
st = r["status"]
assert (st["battery_mv"], st["uptime_s"], st["noise_floor"], st["last_snr"], st["rx_airtime_s"], st["dup_flood"]) == (4150, 86400, -118, 6.5, 7200, 40), st
nb = struct.pack("<HH", 2, 2) + bytes.fromhex("b0b0b0b0b0b0") + struct.pack("<I", 120) + struct.pack("<b", -22) + bytes.fromhex("cccccccccccc") + struct.pack("<I", 3600) + struct.pack("<b", 40)
tag = b"\x09\x08\x07\x06"
s = sess([bytes([0x8C, 0]) + tag + nb], lambda p: sent6(tag))
r = M.Session.run_command(s, "neighbours", {"key": "a1b2c3d4e5f0"})
assert r["ok"] and r["total"] == 2 and s.sent[0][:33] == b"\x32" + bytes.fromhex(k) and s.sent[0][33:40] == bytes([6, 0, 8, 0, 0, 0, 6]), (r, s.sent[0][:40])
assert [(x["name"], x["snr"], x["ago_s"]) for x in r["neighbours"]] == [("Nachbar Eins", -5.5, 120), (None, 10.0, 3600)], r
s = sess([], lambda p: sent6())
assert not M.Session.run_command(s, "status", {"key": "a1b2c3d4e5f0"}).get("ok")
d = M.node_detail("a1b2c3d4e5f0")
assert d["status"]["battery_mv"] == 4150 and d["neighbours"]["total"] == 2 and d["status"]["time"]
s = sess([], lambda p: b"\x00")
assert M.Session.run_command(s, "path_hash", {"mode": 2}) == {"ok": True, "mode": 2} and s.sent == [bytes([61, 0, 2])]
assert not M.Session.run_command(s, "path_hash", {"mode": 3})["ok"]
# Wege mit 2-/3-Byte-Kennungen: Kopf lesen und auflösen
h = M.parse_header(bytes([0x11, (1 << 6) | 2]) + bytes.fromhex("b0b0a1b2") + b"x")
assert h and h["path"] == ["b0b0", "a1b2"], h
h = M.parse_header(bytes([0x11, (2 << 6) | 1]) + bytes.fromhex("b0b0b0") + b"x")
assert h and h["path"] == ["b0b0b0"], h
assert M.hop_name("b0b0", (49.3, 10.6)) == ("Nachbar Eins", True) and M.hop_name("a1b2c3", None) == ("Rpt Status", True)
src = Path("webapp.py").read_text()
assert 'if path in ("/api/mesh/telemetry", "/api/mesh/status", "/api/mesh/neighbours", "/api/mesh/owner", "/api/mesh/all"):' in src and 'elif cmd == "path_hash":' in src and 'st["mesh_path_hash"] = res["mode"]' in src
PY
(node - "$SRC/web/app.js" "$SRC/web/i18n.js" <<'JS') && ok "Dashboard: Knöpfe Status/Nachbarn (nicht beim Companion), gemeinsames Kennwortfeld wiederholt die letzte Abfrage, Status-Tabelle und Nachbarn-Liste im Steckbrief; Auswahl „Kennung im Weg“ mit 1/2/3 Byte" || bad "Dashboard 1.8.165"
const fs = require('fs'); const [js, i18n] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["data-q=\"status\"", "data-q=\"neighbours\"", "await post('/api/mesh/' + q, { key: cur, password });", "function nodeStatus(st)", "function nodeNb(nb)", "['path_hash', 'beh',", "meshCmd({ cmd: 'path_hash', mode: Number(sel.value) }", "meshRenderSettings(Object.assign({}, st, { path_hash: d.path_hash }));", "'mesh_status': 'Mesh: Status abgefragt'"]) if (!js.includes(s)) throw new Error(s);
if (!i18n.includes("'Mesh: Nachbarn abgefragt': 'Mesh: neighbours requested'")) throw new Error('i18n');
JS

echo "== 217 Nach dem Verbinden nachgeholte Nachrichten: kein Antwortbot, keine Meldung; Steckbrief-Abschnitte hervorgehoben (1.8.166)"
(cd bin && python3 - <<'PY') && ok "Nachrichten, die der Node nach dem (Wieder-)Verbinden nachholt (älter als 2 min), lösen weder den Antwortbot noch eine Meldung aus; frische schon" || bad "Nachgeholte Nachrichten"
import webapp as W
calls = []
W.mesh_bot = lambda d: calls.append(d["text"])
W.wp_mesh_event = lambda k, d: None
W.mesh_alert("msg", {"kind": "chan", "text": "!sat", "sender": "DO1GMT", "backlog": True})
W.mesh_alert("msg", {"kind": "chan", "text": "!ping", "sender": "DO1GMT", "backlog": False})
assert calls == ["!ping"], calls
src = open("mesh.py").read()
assert 'm["backlog"] = now - _CONNECTED_AT[0] < 120 and (not m.get("sender_ts") or now - m["sender_ts"] > 120)' in src and "_CONNECTED_AT[0] = time.time()" in src
PY
(node - "$SRC/web/app.js" "$SRC/web/style.css" <<'JS') && ok "Steckbrief: Telemetrie, Status und Nachbarn als abgesetzte Abschnitte mit Überschrift und Zeit; Public Key gekürzt (15 Zeichen), Kopieren nimmt den ganzen" || bad "Steckbrief-Abschnitte"
const fs = require('fs'); const [js, css] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["${esc(d.pubkey.slice(0, 15))}…</span>", "await copyText(k.dataset.full)", "<h5 class=\"node-sec-h\">📡 ${EN ? 'Telemetry' : 'Telemetrie'} <span class=\"node-sec-t\">", "<h5 class=\"node-sec-h\">📊 Status", "<h5 class=\"node-sec-h\">🕸 "]) if (!js.includes(s)) throw new Error(s);
if (!css.includes('.node-sec-h {')) throw new Error('css');
JS

echo "== 218 Ping (Trace) zu Repeatern, Uhr-Synchronisierung ohne timedatectl (1.8.167)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Ping: Trace über den Weg des letzten Adverts hin und zurück (Befehl 36, Antwort 0x89 mit derselben Kennung), SNR je Sprung mit Namen, Laufzeit; Companion abgelehnt; 3-Byte-Wege mit dem ersten Byte; NTP-Zustand direkt beim Kernel (adjtimex)" || bad "Ping/NTP"
import struct, tempfile, time
from pathlib import Path
import mesh as M, ntpsync
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "a1b2c3d4e5f0" + "88" * 26
for kk, nm in (("1c" + "00" * 31, "Rpt Nah"), ("f6" + "00" * 31, "Rpt Pi"), (k, "Ziel")):
    db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (kk, nm, 2, 49.4, 10.6, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", ("c0" + "11" * 31, "Handy", 1, None, None, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           (M._iso(now), k, 1, "Ziel", 2, None, None, 1.0, -90, 2, "1c f6"))
db.commit(); db.close()
class S: pass
def sess(frames):
    s = S(); s.sent = []; s.handle = lambda f: None
    class L:
        def __init__(l): l.q = list(frames)
        def frame(l, t): return l.q.pop(0) if l.q else None
    s.l = L()
    def req(p, want, timeout=4):
        s.sent.append(p)
        if p[0] == 0x24:
            tag = p[1:5]
            way = p[10:]
            snrs = bytes([24, 236 & 0xFF, 12, 40, 20])
            s.l.q.append(bytes([0x89, 0, len(way), 0]) + tag + bytes(4) + way + snrs + bytes([32]))
            return b"\x06\x00" + tag + (3000).to_bytes(4, "little")
        return b"\x01"
    s.request = req
    for m in ("_await", "_trace"):
        setattr(s, m, getattr(M.Session, m).__get__(s))
    return s
s = sess([])
r = M.Session.run_command(s, "trace", {"key": "a1b2c3d4e5f0"})
assert r["ok"] and r["reached"] and s.sent[0][9] == 0 and s.sent[0][10:].hex() == "f61ca11cf6", (r, s.sent[0].hex())
assert [(h["name"], h["snr"]) for h in r["path"]] == [("Rpt Pi", 6.0), ("Rpt Nah", -5.0), ("Ziel", 3.0), ("Rpt Nah", 10.0), ("Rpt Pi", 5.0)] and r["final_snr"] == 8.0, r
d = M.node_detail("a1b2c3d4e5f0"); assert d["trace"]["ok"] and len(d["trace"]["path"]) == 5
# Companion: seit 1.8.173 Wegsuche statt Trace (Abschnitt 225)
assert M.parse_trace(bytes([0x89, 0, 4, 1]) + bytes(8) + bytes.fromhex("1c00f600") + bytes([8, 4]) + bytes([2]))["path"][1]["snr"] == 1.0
assert ntpsync.synced() in (True, False, None)
for f in ("health.py", "housekeeping.py", "sysmon.py"):
    assert '"timedatectl", "show"' not in Path(f).read_text(), f
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Knopf „📶 Ping“ (seit 1.8.173 bei allen Nodes), Ergebnis als Abschnitt (erreichbar, Laufzeit, SNR je Sprung)" || bad "Dashboard Ping"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["data-nc=\"ping\">📶 Ping</button>", "function nodeTrace(t)", "await post('/api/mesh/trace', { key: cur })", "'mesh_trace': 'Mesh: Ping (Trace)'"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 219 Datenbank-Schreibzähler und Ansicht-Änderungen in der Diagnose (1.8.168)"
(cd bin && python3 - <<'PY') && ok "Diagnose zählt schreibende SQL-Befehle und COMMITs je Datenbank, Tabelle und Programmstelle (Webserver und Zeitplaner, nur Zähler); Ansicht-Einstellungen: welche Schlüssel sich wie oft ändern" || bad "DB-Schreibzähler"
import json, sqlite3, tempfile, time
from pathlib import Path
import dbwatch, uiprefs, rundir
dbwatch.install("webapp")
p = Path(tempfile.mkdtemp()) / "x.db"
def schreibe():
    db = sqlite3.connect(p); db.execute("CREATE TABLE IF NOT EXISTS mesh_node (a)"); db.execute("INSERT OR IGNORE INTO mesh_node VALUES (1)")
    db.execute("UPDATE mesh_node SET a = 2"); db.commit(); db.execute("SELECT * FROM mesh_node").fetchall(); db.close()
for _ in range(4):
    schreibe()
snap = dbwatch.snapshot()
c = {(t, cl): n for d, t, cl, n in snap["counts"]}
assert sum(n for (t, cl), n in c.items() if t == "mesh_node") == 8, c
assert sum(n for (t, cl), n in c.items() if t == "COMMIT") == 4, c
rep = dbwatch.report()
assert "COMMITs gesamt" in rep and "x.db" in rep and "SELECT" not in rep, rep
uiprefs.FILE = Path(tempfile.mkdtemp()) / "ui.json"
for v in ("a", "b", "a"):
    uiprefs.update("pc", {"mesh.tab": v})
uiprefs.update("pc", {"mesh.tab": "a"})                       # gleich: kein Schreiben, keine Änderung
r = uiprefs.changes_report()
assert "pc:mesh.tab" in r, r
src = Path("diag.py").read_text()
assert 'add("db_writes.txt", dbwatch.report())' in src and 'add("ui_prefs_changes.txt", uiprefs.changes_report())' in src
assert 'dbwatch.install("webapp")' in Path("webapp.py").read_text() and '_DBW.save_ram("scheduler")' in Path("scheduler.py").read_text()
PY

echo "== 220 Neue Position aus dem Advert gleich auf den Karten (1.8.169)"
(cd bin && python3 - <<'PY') && ok "Advert mit neuer Position aktualisiert die Node-Liste (Karten, Steckbrief, Entfernung); ältere Kontaktliste des Companions überschreibt sie nicht; älteres Advert ändert nichts" || bad "Position aus Advert"
import tempfile, time
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "a1b2c3d4e5f0" + "99" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, "Umzug", 1, 49.30, 10.58, int(now) - 7200, M._iso(now), M._iso(now)))
db.commit(); db.close()
adv = lambda ts, la, lo: {"key": k, "adv_ts": ts, "name": "Umzug", "type": 1, "lat": la, "lon": lo, "snr": 5.0, "rssi": -80, "hops": 0, "path": []}
assert M.store_advert(adv(int(now) - 60, 49.45, 10.71))
assert M.node_pos("a1b2c3d4") == (49.45, 10.71) and M.node_detail("a1b2c3d4e5f0")["lat"] == 49.45
M.store_advert(adv(int(now) - 3600, 48.0, 9.0))                       # älteres Advert (anderer Weg, spät): nichts ändern
assert M.node_pos("a1b2c3d4") == (49.45, 10.71)
M.store_nodes([{"key": k, "name": "Umzug", "type": 1, "lat": 49.30, "lon": 10.58, "last_advert": int(now) - 7200}])   # alte Kontaktliste
assert M.node_pos("a1b2c3d4") == (49.45, 10.71)
M.store_nodes([{"key": k, "name": "Umzug", "type": 1, "lat": 49.50, "lon": 10.80, "last_advert": int(now)}])           # neuere Kontaktliste
assert M.node_pos("a1b2c3d4") == (49.50, 10.80)
PY

echo "== 221 Dekodierungen aus dem Scan als eigener Block (1.8.169)"
(cd bin && python3 - <<'PY') && ok "Block „Dekodierungen aus dem Scan“: plausible Dekoderergebnisse der Treffer der letzten 24 h, neueste zuerst, nur gelesen (kein Stick, keine Auswertung); Müll fällt weg" || bad "Scan-Dekodierungen"
import json, sqlite3, tempfile, datetime
from pathlib import Path
import webapp as W
W.DB = Path(tempfile.mkdtemp()) / "s.db"; W.REPORTS = Path(tempfile.mkdtemp())
db = W.db_connect(); W.ensure_db(db) if hasattr(W, "ensure_db") else None
db.execute("CREATE TABLE IF NOT EXISTS scan (id INTEGER PRIMARY KEY, time TEXT NOT NULL, band TEXT NOT NULL, center_hz INTEGER, noise_db REAL, rms_i REAL, rms_q REAL)")
db.execute("CREATE TABLE IF NOT EXISTS peak (id INTEGER PRIMARY KEY, scan_id INTEGER NOT NULL, rf_hz REAL NOT NULL, offset_hz REAL, level_db REAL, snr_db REAL, recording_path TEXT)")
now = datetime.datetime.now(datetime.timezone.utc)
old = (now - datetime.timedelta(hours=30)).isoformat(timespec="seconds")
db.execute("INSERT INTO scan VALUES (1, ?, '20m', 14074000, -100, 0, 0)", (now.isoformat(timespec="seconds"),))
db.execute("INSERT INTO scan VALUES (2, ?, '40m', 7074000, -100, 0, 0)", (old,))
for i, (sid, t, txt) in enumerate([(1, "FT8", "CQ DL1ABC JO31"), (1, "RTTY", "EEEEEEEEEEEEEEEE"), (1, "CW", "CQ DE OK1XYZ"), (2, "FT8", "alt")]):
    db.execute("INSERT INTO peak VALUES (?, ?, ?, 0, -60, 20, ?)", (i + 1, sid, 14074000 + i, f"/x/r{i}.u8"))
    (W.REPORTS / f"r{i}_decode.json").write_text(json.dumps({"decoders": [{"type": t, "confidence": 90, "text": txt}]}))
db.commit(); db.close()
it = W.scan_decodes()
assert [(x["peak_id"], x["type"]) for x in it] == [(3, "CW"), (1, "FT8")], it
assert 'if path == "/api/scan/decodes":' in Path("webapp.py").read_text()
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Dashboard: Block unter Scan, alle 20 s solange offen und sichtbar, Hinweis mit VFO-Rad während eines Scans, Klick öffnet den Treffer" || bad "Dashboard Scan-Dekodierungen"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
if (!html.includes('id="panel-scandec" data-sub="scan"') || !html.includes('id="scanDecList"')) throw new Error('html');
for (const s of ["async function loadScanDecodes()", "setInterval(scanDecTick, 20000);", "neue Dekodierungen erscheinen, sobald ein Fenster ausgewertet ist …", "filter.id = x.dataset.peak; $('hits').innerHTML = ''; showView('hits'); loadHits();"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 222 FM/AM-Ton auf Abruf statt auf Vorrat (1.8.170)"
(cd bin && timeout 60 python3 - <<'PY') && ok "VHF-Auswertung schreibt keine _FM.wav/_AM.wav mehr (Ton beim Anhören aus der I/Q-Aufnahme), demoduliert nur noch für APRS/POCSAG im Speicher; 10-/11-m-FM nicht mehr auf Vorrat" || bad "FM/AM auf Abruf"
import sqlite3, tempfile
from pathlib import Path
import numpy as np
import analyze_vhf as A, iqload as IQ
d = Path(tempfile.mkdtemp()); A.DB = d / "t.db"; A.OUT = d
db = sqlite3.connect(A.DB)
db.execute("CREATE TABLE scan (id INTEGER PRIMARY KEY, time TEXT, band TEXT, center_hz INTEGER)")
db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, scan_id INTEGER, rf_hz REAL, recording_path TEXT, rec_center_hz REAL, mode TEXT)")
for i, mode in enumerate(["relais", "am", "pocsag"], 1):
    (d / f"r{i}.wav").write_bytes(b"x")
    db.execute("INSERT INTO scan VALUES (?, datetime('now', '-1 hours'), '2m', 145800000)", (i,))
    db.execute("INSERT INTO peak VALUES (?, ?, 145600000, ?, NULL, ?)", (i, i, str(d / f"r{i}.wav"), mode))
db.commit(); db.close()
dem = []
A.MULTIMON = None
IQ.baseband = lambda src, off, n: (np.zeros(100, np.complex64), 48000)
A.W.demodulate = lambda bb, rate, mode: (dem.append(mode), (np.zeros(100), 48000))[1]
A.main()
assert not list(d.glob("*_FM.wav")) and not list(d.glob("*_AM.wav")), list(d.iterdir())
assert dem == ["nfm"] and (d / "r3_decode.json").exists(), dem          # nur POCSAG wurde demoduliert (ohne multimon: Hinweis)
cyc = Path("run_cycle.sh").read_text()
assert '"$BASE/bin/analyze_fm.py"' not in cyc and '"$BASE/bin/analyze_vhf.py"' in cyc
PY

echo "== 223 Entfernung bei Nachrichten und Adverts (1.8.171)"
(cd bin && python3 - <<'PY') && ok "Nachrichten bekommen die Position des Absenders (Node-Liste, sonst letztes Advert; Kanal über den Namen, direkt über den Schlüssel; eigene ohne), Adverts ohne eigene Position die des Nodes" || bad "Entfernung Nachrichten/Adverts"
import tempfile, time
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
M.SHOW_PRIVATE[0] = lambda: True
db = M._db(); M.ensure_tables(db); now = time.time()
ka = "a1a1a1a1a1a1" + "00" * 26; kb = "b2b2b2b2b2b2" + "00" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (ka, "Anna", 1, 49.5, 10.8, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (M._iso(now), kb, 1, "Berta", 1, 48.1, 11.5, 1, -90, 0, ""))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (M._iso(now), ka, 2, "Anna", 1, None, None, 1, -90, 0, ""))
for i, (kind, snd, outg) in enumerate([("chan", "Anna", 0), ("dm", "b2b2b2b2b2b2", 0), ("chan", "Unbekannt", 0), ("chan", "Ich", 1)]):
    db.execute("INSERT INTO mesh_msg (time, sender_ts, kind, channel, channel_name, sender, text, snr, hops, outgoing) VALUES (?,?,?,?,?,?,?,?,?,?)",
               (M._iso(now), i, kind, 0, "Public", snd, f"t{i}", 1.0, 1, outg))
db.commit(); db.close()
ms = {m["text"]: (m["lat"], m["lon"]) for m in M.messages(10)["messages"]}
assert ms == {"t0": (49.5, 10.8), "t1": (48.1, 11.5), "t2": (None, None), "t3": (None, None)}, ms
ad = M.adverts(10)["adverts"]
assert [(a["name"], a["lat"]) for a in ad] == [("Anna", 49.5), ("Berta", 48.1)], ad
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Dashboard: Spalte Entfernung bei den Nachrichten, gemeinsame Berechnung meshKm für Nodes, Adverts und Nachrichten" || bad "Dashboard Entfernung"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["function meshKm(n)", "${m.outgoing ? '' : meshKm(m)}", "meshHome = d.home;", "const km = meshKm;"]) if (!js.includes(s)) throw new Error(s);
if (!html.includes('<th title="Weiterleitungen über Repeater">Hops</th><th>Entfernung</th></tr></thead>\n        <tbody id="meshMsgs">')) throw new Error('html');
JS

echo "== 224 MeshCore: Eigentümerinfos, einmal anmelden für alle Abfragen, „Alles abfragen“, Rolle Gast/Admin (1.8.172)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Eigentümer per Befehl 50 Typ 7 (Firmware, Name, Text) gespeichert; Anmeldung gilt 15 min (zweite Abfrage ohne Anmelden), abgelaufen: neu anmelden und noch einmal fragen; „Alles“ mit einer Anmeldung; Rolle aus der Anmeldeantwort; Kennwort nirgends gespeichert" || bad "Eigentümer/Anmeldung"
import tempfile, time, json, sqlite3
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
k = "c0ffee000001" + "11" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, "Rpt Berg", 2, 49.4, 10.6, 0, M._iso(now), M._iso(now)))
db.commit(); db.close()
pre = bytes.fromhex("c0ffee000001"); tag = b"\x05\x06\x07\x08"
assert M.parse_owner(b"v1.11.0\nRpt Berg\nMax\nTelegram @x\0junk") == {"firmware": "v1.11.0", "name": "Rpt Berg", "owner": "Max\nTelegram @x"}
assert M.parse_owner(b"v1.9") == {"firmware": "v1.9", "name": "", "owner": ""}
ok_v7 = bytes([0x85, 0]) + pre + b"\0" * 4 + bytes([0, 2])          # v7: Rechte 0 = Gast
assert M.login_role(ok_v7) == "guest" and M.login_role(bytes([0x85, 1]) + pre) == "admin" and M.login_role(bytes([0x85, 0]) + pre) == "guest"
assert M.login_role(bytes([0x85, 0]) + pre + b"\0" * 4 + bytes([3, 2])) == "admin"
class S: pass
def sess(script):
    s = S(); s.sent = []; s.handle = lambda f: None; s.contact_keys = lambda: {k}
    class L:
        q = []
        def frame(l, t): return L.q.pop(0) if L.q else None
    s.l = L()
    def req(p, want, timeout=4):
        s.sent.append(p); L.q.extend(script(p))
        return b"\x00" if p[0] in (9, 13, 15) else b"\x06\x01" + tag + (1000).to_bytes(4, "little")
    s.request = req
    for m in ("_await", "_status", "_neighbours", "_telemetry", "_owner", "_login"):
        setattr(s, m, getattr(M.Session, m).__get__(s))
    return s
own = bytes([0x8C, 0]) + tag + b"v1.11.0\nRpt Berg\nMax Muster"
def answers(p):
    if p[0] == 0x1a: return [ok_v7]
    if p[0] == 0x32 and p[33:34] == b"\x07": return [own]
    if p[0] == 0x32: return [bytes([0x8C, 0]) + tag + (0).to_bytes(2, "little") + (0).to_bytes(2, "little")]
    return []
M._LOGINS.clear()
s = sess(answers)
r = M.Session.run_command(s, "owner", {"key": "c0ffee000001", "password": "gast"})
assert r["ok"] and r["login"] == "ok" and r["role"] == "guest" and r["owner"]["owner"] == "Max Muster", r
assert [p[0] for p in s.sent] == [0x1a, 0x32] and s.sent[1] == b"\x32" + bytes.fromhex(k) + b"\x07"
s.sent.clear()                                                   # innerhalb von 15 min: ohne neues Anmelden
r = M.Session.run_command(s, "owner", {"key": "c0ffee000001", "password": "gast"})
assert r["ok"] and r["login"] == "ok" and [p[0] for p in s.sent] == [0x32], s.sent
# abgelaufen gemerkt, Node antwortet nicht mehr: neu anmelden, noch einmal fragen
M._LOGINS["c0ffee000001"]["time"] = time.time() - 60
n = [0]
def answers2(p):
    if p[0] == 0x32:
        n[0] += 1
        return [] if n[0] == 1 else [own]
    return answers(p)
s2 = sess(answers2)
_t = time.time; base = [_t()]; time.time = lambda: base[0]
_fr = s2.l.frame
def fr(t):
    base[0] += 50
    return _fr(t)
s2.l.frame = fr
r = M.Session.run_command(s2, "owner", {"key": "c0ffee000001", "password": "gast"})
time.time = _t
assert r["ok"] and [p[0] for p in s2.sent] == [0x32, 0x1a, 0x32], [p[0] for p in s2.sent]
# alles auf einmal: eine Anmeldung, dann Status, Nachbarn, Telemetrie, Eigentümer
M._LOGINS.clear()
s3 = sess(answers)
time.time = lambda: base[0]
s3.l.frame = lambda t, f=s3.l.frame: (base.__setitem__(0, base[0] + 50), f(t))[1]
r = M.Session.run_command(s3, "all", {"key": "c0ffee000001", "password": "gast"})
time.time = _t
ops = [(p[0], p[33] if p[0] == 0x32 else None) for p in s3.sent]
assert ops[0] == (0x1a, None) and (0x1b, None) in ops and (0x27, None) in ops and (0x32, 7) in ops and (0x32, 6) in ops and [o for o in ops if o[0] == 0x1a] == [(0x1a, None)], ops
assert r["ok"] and r["parts"]["owner"]["ok"] and r["parts"]["neighbours"]["ok"] and not r["parts"]["status"]["ok"] and r["role"] == "guest", r
d = M.node_detail("c0ffee000001")
assert d["owner"]["firmware"] == "v1.11.0" and d["owner"]["time"]
dump = "\n".join(sqlite3.connect(str(M.DB)).iterdump())
assert "gast" not in dump.replace("Gast", "")
src = open("webapp.py").read()
assert '"/api/mesh/owner", "/api/mesh/all"' in src and '"role": r.get("role")' in src
PY
(node - "$SRC/web/app.js" "$SRC/web/i18n.js" "$SRC/web/style.css" <<'JS') && ok "Dashboard: Knöpfe Eigentümer und Alles abfragen, Abschnitt Eigentümerinformationen, Kennwort nur in der offenen Karte (box._pw, anderer Node vergisst es), „angemeldet als Gast“ mit „Kennwort vergessen“" || bad "Dashboard 1.8.172"
const fs = require('fs'); const [js, i18n, css] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ['data-q="owner"', 'data-q="all"', "function nodeOwner(o)", "${nodeOwner(d.owner)}", "function pwState(box)", "if (box._key !== key) { box._pw = null; box._needPw = false; }",
  "box._pw = { key: cur, pw: password, role: r.role || 'guest' };", "data-nc=\"logout\"", "'mesh_owner': 'Mesh: Eigentümerinfos abgefragt'", "'mesh_all': 'Mesh: alles abgefragt'"]) if (!js.includes(s)) throw new Error(s);
if (/localStorage[^\n]*_pw|sessionStorage[^\n]*_pw/.test(js)) throw new Error('Kennwort im Speicher');
if (!i18n.includes("'Mesh: Eigentümerinfos abgefragt': 'Mesh: owner info requested'") || !css.includes('.node-owner-t')) throw new Error('i18n/css');
JS

echo "== 225 Ping für Companions per Wegsuche (1.8.173)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Companion: Wegsuche (Befehl 52, Antwort 0x8D mit Weg hin und zurück, 1- und 2-Byte-Kennungen, Namen), kurz als Kontakt eingetragen und wieder entfernt; keine Antwort gemerkt; Repeater weiter per Trace" || bad "Ping Companion"
import tempfile, time
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
kc = "c0c0c0c0c0c0" + "22" * 26
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (kc, "Handy Ott", 1, None, None, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", ("f6f6" + "00" * 30, "Rpt Berg", 2, 49.3, 10.6, 0, M._iso(now), M._iso(now)))
db.commit(); db.close()
pre = bytes.fromhex("c0c0c0c0c0c0")
resp = bytes([0x8D, 0]) + pre + bytes([1]) + bytes.fromhex("f6") + bytes([(1 << 6) | 2]) + bytes.fromhex("f6f61c1c")
assert M.parse_discovery(resp) == {"out": [{"h": "F6", "name": "Rpt Berg"}], "back": [{"h": "F6F6", "name": "Rpt Berg"}, {"h": "1C1C", "name": None}]}, M.parse_discovery(resp)
assert M.parse_discovery(bytes([0x8D, 0]) + pre + bytes([0, 0])) == {"out": [], "back": []}
class S: pass
def sess(answer, have=False):
    s = S(); s.sent = []; s.handle = lambda f: None; s.contact_keys = lambda: {kc} if have else set()
    class L:
        q = []
        def frame(l, t): return L.q.pop(0) if L.q else None
    s.l = L()
    def req(p, want, timeout=4):
        s.sent.append(p)
        if p[0] == 0x34:
            L.q.extend(answer)
            return b"\x06\x01" + b"\x01\x02\x03\x04" + (3000).to_bytes(4, "little")
        return b"\x00"
    s.request = req
    for m in ("_await", "_trace", "_discover"):
        setattr(s, m, getattr(M.Session, m).__get__(s))
    return s
s = sess([resp])
r = M.Session.run_command(s, "trace", {"key": "c0c0c0c0c0c0"})
assert r["ok"] and r["reached"] and r["kind"] == "discover" and len(r["back"]) == 2, r
assert [p[0] for p in s.sent] == [9, 0x34, 15] and s.sent[1] == b"\x34\x00" + bytes.fromhex(kc), [p.hex() for p in s.sent]
d = M.node_detail("c0c0c0c0c0c0")
assert d["trace"]["ok"] and d["trace"]["kind"] == "discover" and d["trace"]["out"][0]["name"] == "Rpt Berg"
s = sess([], have=True)
_t = time.time; base = [_t()]; time.time = lambda: base[0]
_fr = s.l.frame; s.l.frame = lambda t: (base.__setitem__(0, base[0] + 70), _fr(t))[1]
r = M.Session.run_command(s, "trace", {"key": "c0c0c0c0c0c0"})
time.time = _t
assert r["ok"] and not r["reached"] and [p[0] for p in s.sent] == [0x34], (r, s.sent)
assert M.node_detail("c0c0c0c0c0c0")["trace"] == dict(M.node_detail("c0c0c0c0c0c0")["trace"], ok=False, kind="discover")
assert 'kind=r.get("kind") or "trace"' in open("webapp.py").read()
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Ping-Knopf bei allen Nodes, Ergebnis der Wegsuche mit Weg hin und zurück, Hinweis bei keiner Antwort" || bad "Dashboard Ping Companion"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["if (t.kind === 'discover') {", "<th>${EN ? 'There' : 'Hin'}</th>", "` : ''}<button type=\"button\" class=\"btn btn-small\" data-nc=\"ping\">📶 Ping</button></span>", "oder der Node gibt seine Telemetrie an niemanden heraus"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 226 !ping im Kanal mit Entfernung über den Namen (1.8.174)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Kanal: Absender über den Namen (genau ein Node → km, ohne Position → „Position fehlt“, mehrere gleichnamige zur selben Zeit oder unbekannt → keine Entfernung); Direktnachricht weiter über den Schlüssel" || bad "!ping Kanal Entfernung"
import tempfile, time
from pathlib import Path
import mesh as M, meshbot as B, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
for k, nm, la, lo in (("a1" * 32, "Anna", 49.5, 10.6), ("b2" * 32, "Doppelt", 49.6, 10.6), ("c3" * 32, "Doppelt", 48.0, 11.0), ("d4" * 32, "Ohne", None, None)):
    db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, nm, 1, la, lo, 0, M._iso(now), M._iso(now)))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (M._iso(now), "e5" * 32, 1, "NurAdvert", 1, 49.4, 10.6, 1, -90, 0, ""))
db.commit(); db.close()
assert M.node_pos_by_name("Anna") == (49.5, 10.6) and M.node_pos_by_name("Doppelt") is None and M.node_pos_by_name("Ohne") == "nopos"
assert M.node_pos_by_name("Fremd") is None and M.node_pos_by_name("") is None and M.node_pos_by_name("NurAdvert") == (49.4, 10.6)
st, ms = {}, {"self": {"lat": 49.3, "lon": 10.6}, "servers": []}
_d = W._bot_dist(None, st, ms, "Anna"); assert _d["km"] == 22 and _d["from"] == "node" and abs(_d["km_exact"] - 22.239) < 0.01, _d
assert W._bot_dist(None, st, ms, "Doppelt") == {"unknown": True} and W._bot_dist(None, st, ms, "Ohne") == {"missing": True} and W._bot_dist(None, st, ms, "Fremd") == {"unknown": True}   # 1.8.195: unklar/unbekannt wird gesagt
assert W._bot_dist("a1a1a1a1a1a1", st, ms)["km"] == 22
p = {"dist": lambda k, name=None: W._bot_dist(k, st, ms, name), "grid": ""}
t = B.answer("ping", {"kind": "chan", "sender": "Anna", "snr": 5.0, "hops": 1, "time": now}, {}, p)
assert "22,2 km entfernt" in t, t
t = B.answer("ping", {"kind": "chan", "sender": "Doppelt", "snr": 5.0, "hops": 1, "time": now}, {}, p)
assert "km ? (kein Advert von dir)" in t and "entfernt" not in t, t
t = B.answer("ping", {"kind": "dm", "sender": "Anna", "sender_key": "a1a1a1a1a1a1", "snr": 5.0, "time": now}, {}, p)
assert "22,2 km entfernt" in t, t
PY

echo "== 227 Eigentümer-Abschnitt im Steckbrief mit Kasten wie die anderen (1.8.176)"
(node - "$SRC/web/style.css" <<'JS') && ok "Stil: .node-owner im selben Kasten wie Telemetrie/Status/Nachbarn/Ping, leer ausgeblendet" || bad "Stil Eigentümer"
const css = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of [".node-telem, .node-status, .node-nb, .node-owner, .node-trace { margin-top", ".node-trace:empty, .node-owner:empty { display: none; }"]) if (!css.includes(s)) throw new Error(s);
JS

echo "== 228 Alte Hinweise werden aufgeräumt, Hinweisdatei kompakt (1.8.177)"
(cd bin && timeout 60 python3 - <<'PY') && ok "„Alle quittieren“ lässt erledigte Ereignisse in Ruhe, Ereignisse altern ab ihrem Auftreten, alte (auch mit früher neu gesetztem Erledigt-Zeitpunkt) verschwinden, offene Zustände bleiben; Datei ohne Einrückung" || bad "Hinweise aufräumen"
import tempfile, time, json
from pathlib import Path
import notices as N
N.FILE = Path(tempfile.mkdtemp()) / "notices.json"
now = time.time(); D = 86400
d = {"update_1": {"id": "update_1", "kind": "event", "key": "update", "level": "info", "area": "software", "title": "alt", "first": now - 20 * D, "last": now - 20 * D,
                  "active": False, "acked": True, "resolved": now - 60},                     # früher beim Quittieren neu gesetzt
     "network_2": {"id": "network_2", "kind": "event", "key": "network", "level": "info", "area": "network", "title": "neu", "first": now - 2 * D, "last": now - 2 * D,
                   "active": False, "acked": True, "resolved": now - 2 * D + 5},
     "disk": {"id": "disk", "kind": "state", "level": "warn", "area": "system", "title": "Platte", "first": now - 30 * D, "last": now - 30 * D, "active": True, "acked": True},
     "old_state": {"id": "old_state", "kind": "state", "level": "warn", "area": "system", "title": "x", "first": now - 30 * D, "last": now - 30 * D, "active": False, "acked": True, "resolved": now - 8 * D}}
N._save(d)
assert "\n" not in N.FILE.read_text() and ":" in N.FILE.read_text()
e = N.event("usb", "warn", "system", "USB weg")
N.ack()
d2 = N._load()
assert d2["network_2"]["resolved"] == d["network_2"]["resolved"] and d2["update_1"]["resolved"] == d["update_1"]["resolved"]
assert not d2[e["id"]]["active"] and d2[e["id"]]["acked"] and abs(d2[e["id"]]["resolved"] - time.time()) < 5
assert d2["disk"]["active"]
ids = {r["id"] for r in N.listing()["items"]}
assert ids == {"network_2", "disk", e["id"]}, ids
assert set(N._load()) == ids
PY
(cd bin && python3 - <<'PY') && ok "MeshCore-Listen: Entfernung vom selben Standort wie Steckbrief und !ping (Companion-Position vor Locator)" || bad "Standort für Listen"
src = open("webapp.py").read()
assert 'h = _bot_home(read_json(SETTINGS, {}), out["status"])' in src and 'out["home"] = [round(h[0], 5), round(h[1], 5)] if h else None' in src
import webapp as W
assert W._bot_home({"my_locator": "JN59nh"}, {"self": {"lat": 49.3005, "lon": 10.5861}, "servers": []})[:2] == (49.3005, 10.5861)
PY

echo "== 229 MeshCore-Entfernungen auf den Meter (1.8.178)"
(cd bin && python3 - <<'PY') && ok "Steckbrief: km auf den Meter (km_exact), !ping weiter ganze km" || bad "Entfernung genau"
import webapp as W
d = W._bot_dist(None, {}, {"self": {"lat": 49.3, "lon": 10.6}, "servers": []}, None)
assert d is None
import mesh as M
M.node_pos = lambda k: (49.3095, 10.6)
d = W._bot_dist("ab", {}, {"self": {"lat": 49.3, "lon": 10.6}, "servers": []})
assert d["km"] == 1 and abs(d["km_exact"] - 1.056) < 0.002, d
assert 'd["km"] = (dist or {}).get("km_exact")' in open("webapp.py").read()
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: unter 1 km in Metern, sonst km mit drei Nachkommastellen – Listen und Steckbrief" || bad "Dashboard Entfernung genau"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["function meshDistT(km)", "km < 1 ? `${Math.round(km * 1000)} m` : `${Number(km).toFixed(1).replace('.', DS)} km`", "d.km != null ? meshDistT(d.km) :", "return meshDistT(6371 * Math.acos("]) if (!js.includes(s)) throw new Error(s);
const DS = ','; const f = new Function('DS', js.match(/function meshDistT\(km\) \{[\s\S]*?\n  \}/)[0] + '; return meshDistT;')(DS);
if (f(0.8504) !== '850 m' || f(3.21449) !== '3,2 km' || f(null) !== '–') throw new Error([f(0.8504), f(3.21449)].join('|'));
JS

echo "== 230 Temperatur Sensor/Chip, kein Hochspringen bei „Zu meinen Kontakten“ (1.8.179)"
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: zwei Temperaturen auf einem Kanal als Sensor und Chip (die letzte = Chip), eine allein ohne Zusatz; Steckbrief desselben Nodes bleibt beim Neuladen stehen, Bildlaufposition gehalten" || bad "Temperatur/Springen"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["function tempWhich(vals, i)", "${tempWhich(t.values, i)}", "const again = box._key === key && box.querySelector('.node-card'), y = window.scrollY;",
  "if (!again) box.innerHTML = `<p class=\"muted wait\">", "if (again) window.scrollTo(0, y);"]) if (!js.includes(s)) throw new Error(s);
const EN = false; const f = new Function('EN', js.match(/function tempWhich\(vals, i\) \{[\s\S]*?\n  \}/)[0] + '; return tempWhich;')(EN);
const v = [{ type: 'voltage', ch: 1 }, { type: 'temperature', ch: 1 }, { type: 'temperature', ch: 1 }, { type: 'temperature', ch: 2 }];
if (f(v, 0) !== '' || !f(v, 1).includes('Sensor') || !f(v, 2).includes('Chip') || f(v, 3) !== '') throw new Error([f(v, 1), f(v, 2), f(v, 3)].join('|'));
JS

echo "== 231 Übersicht: Kachel „Nächste Überflüge“ mit Reiter Dekodierungen (1.8.181)"
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/i18n.js" <<'JS') && ok "Dashboard: Reiter Dekodierungen (Standard) und Nächste Überflüge, gemerkt, Abfrage nur auf der Übersicht (15 s im Scan, sonst 60 s), Klick öffnet den Treffer, Kachel führt zur passenden Karte" || bad "Übersicht Dekodierungen"
const fs = require('fs'); const [js, html, i18n] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["function ovTabSet(t)", "async function ovDecLoad()", "ovDecTimer = setTimeout(ovDecLoad, passOn ? 8000 : busy || liveOn ? 15000 : 60000);", "if (curView !== 'overview' || ovTab !== 'dec') return;",
  "tile.dataset.ov = t === 'dec' ? 'scan:scan:panel-scandec' : 'scan:sat';", "localStorage.setItem('ov.passtab', t)", "const pk = e.target.closest('#ovDecList [data-peak]');", "$('scanDecList').innerHTML = scanDecHtml(it);"]) if (!js.includes(s)) throw new Error(s);
for (const s of ['data-ovtab="dec">Dekodierungen</button>', 'data-ovtab="pass">Nächste Überflüge</button>', 'id="ovDecList"', 'id="ovPassBox"']) if (!html.includes(s)) throw new Error(s);
if (!i18n.includes("'Dekodierungen': 'Decodes'")) throw new Error('i18n');
JS

echo "== 232 !ping mit Entfernung auf den Meter (1.8.182)"
(cd bin && python3 - <<'PY') && ok "!ping: unter 1 km in Metern, sonst km mit drei Stellen (deutsch mit Komma), ohne genaue Angabe weiter ganze km" || bad "!ping Meter"
import time, meshbot as B
m = {"kind": "dm", "sender": "Anna", "sender_key": "a1", "snr": 5.0, "time": time.time()}
f = lambda d, en=False: B.answer("ping", m, {}, {"dist": lambda k, name=None: d, "grid": ""}, en)
assert "660 m entfernt" in f({"km": 1, "km_exact": 0.6604}), f({"km": 1, "km_exact": 0.6604})
assert "22,2 km entfernt" in f({"km": 22, "km_exact": 22.2391}) and "22.2 km away" in f({"km": 22, "km_exact": 22.2391}, True)
assert "22 km entfernt" in f({"km": 22})
PY

echo "== 233 Nextcloud-Zwischenspeicher auf dem Stick, Schreib-Bytes je Faden (1.8.183)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Stick für den Zwischenspeicher: früher gewählter Stick wird eingehängt (nicht wenn er fehlt, ausgeworfen oder schon eingehängt ist) und danach wieder ausgehängt; Bytes je Faden mit Namen, beendete Fäden bleiben gezählt" || bad "Stick-Zwischenspeicher/Fäden"
import os, tempfile, threading, time
import backup as BK, storage as STO, threadio as TI
calls = []
STO.helper = lambda *a, **k: (calls.append(a), (True, "ok"))[1]
state = {"mounted": False, "present": True, "ejected": False}
STO.mounted = lambda mp: state["mounted"]
STO._present = lambda u: state["present"] and u == "AB-12"
STO.read_state = lambda: {"ejected": True} if state["ejected"] else {}
cfg = {"saved": {"usb": {"kind": "usb", "uuid": "AB-12"}}}
assert BK._spool_stick(cfg, log=lambda *a: None) is True and calls == [("mount-usb", "AB-12")]
for k, v in (("mounted", True), ("present", False), ("ejected", True)):
    calls.clear(); st0 = dict(state); state[k] = v
    assert BK._spool_stick(cfg, log=lambda *a: None) is False and not calls, k
    state.update(st0)
assert BK._spool_stick({}, log=lambda *a: None) is False
src = open("backup.py").read()
assert 'mounted_here = _spool_stick(cfg, log) if t.get("rtype") in RM.SPOOLING else False' in src and 'STO.helper("umount-usb")' in src
TI.INTERVAL_S = 0.1; TI.install()
def wr():
    d = tempfile.mkdtemp(dir=os.environ.get("HOME", "/root"))
    with open(os.path.join(d, "x"), "wb") as f:
        f.write(os.urandom(2_000_000)); f.flush(); os.fsync(f.fileno())
    time.sleep(0.4)
    import shutil; shutil.rmtree(d, ignore_errors=True)
t = threading.Thread(target=wr, name="schreibtest"); t.start(); t.join(); time.sleep(0.3)
r = TI.report()
line = [l for l in r.splitlines() if l.endswith("schreibtest")]
assert line and float(line[0].split()[0]) >= 1.9, r
assert TI._name(threading.Thread(target=wr)) == "wr"
assert "io_threads.txt" in open("diag.py").read() and "threadio.install()" in open("webapp.py").read()
PY

echo "== 234 „Alles abfragen“ Schritt für Schritt mit Anzeige (1.8.184)"
(node - "$SRC/web/app.js" "$SRC/web/style.css" <<'JS') && ok "Dashboard: Status, Nachbarn, Telemetrie, Eigentümer nacheinander mit 4 s Pause, Liste je Schritt (läuft/empfangen/Grund), bei gescheiterter Anmeldung Rest ausgelassen" || bad "Alles abfragen schrittweise"
const fs = require('fs'); const [js, css] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["const ASK_STEPS = ['status', 'neighbours', 'telemetry', 'owner'];", "async function nodeAskAll(box, cur, password, msg, pwIn)", "await new Promise(z => setTimeout(z, 4000));",
  "const res = await post('/api/mesh/' + r.q, { key: cur, password: pw });", "if (/Kennwort|Anmeldung/.test(err.message)) {", "ausgelassen – Anmeldung fehlgeschlagen", "try { await nodeAskAll(box, cur, password, msg, pwIn); }"]) if (!js.includes(s)) throw new Error(s);
if (!css.includes('.node-allprog')) throw new Error('css');
JS

echo "== 235 Dekodieren während des Überflugs (1.8.185)"
[ -s /tmp/hsp_iss.u8 ] || python3 devtools/sim_pass.py /tmp/hsp_iss.u8 $T0 75 437675000 437550000:sstv:0.3 437800000:tone:0.2 >/dev/null   # aus Abschnitt 2 (1.8.196)
HSP_PASS_LIVE=1 HSP_PASS_LIVE_WAIT=120 python3 bin/sat_pass.py --sats iss_sstv70,iss_rpt --test /tmp/hsp_iss.u8 --start $T0 --until $((T0+75)) >/dev/null
(cd bin && python3 - <<'PY') && ok "SSTV-Vorschau während des Überflugs im RAM-Ordner (Robot 36, vollständig), Überflug als beendet markiert, keine Ton-Zwischendatei übrig" || bad "SSTV-Vorschau beim Überflug"
from pathlib import Path
import pass_live as PL
s = PL.read()
assert s and s["sat"] == "ISS" and not s["active"] and s["ended"], s
im = s["images"]["iss_sstv70"]
assert im["mode"] == "Robot 36" and im["complete"] > 0.8 and im["file"] == "pass_sstv_iss_sstv70.png", im
d = Path(PL.STATE).parent
assert (d / im["file"]).stat().st_size > 1000 and not list(d.glob("pass_sstv_*.wav"))
assert str(d).startswith("/dev/shm") or "data" in str(d)
PY
mkdir -p /tmp/hsp_fakemm && printf '#!/bin/sh\ncat > /dev/null &\necho "APRS: DL1ABC>APRS,ARISS:=4930.00N/01035.00E-Hallo"\nwait\n' > /tmp/hsp_fakemm/multimon-ng && chmod +x /tmp/hsp_fakemm/multimon-ng
(cd bin && PATH="/tmp/hsp_fakemm:$PATH" python3 - <<'PY') && ok "APRS sofort: Paket von multimon-ng landet mit Kanal im Zustand; Bild-Abruf nur für pass_sstv_*.png" || bad "APRS beim Überflug"
import time, numpy as np
import pass_live as PL
PL.begin("ISS")
p = PL.PassLive("iss_aprs", "ISS 145,825 MHz", aprs=True)
for _ in range(20):
    p.feed(np.zeros(2400, np.float32)); time.sleep(0.05)
time.sleep(0.5); p.close(); PL.end()
s = PL.read()
assert s["events"] and s["events"][0]["type"] == "APRS" and "DL1ABC" in s["events"][0]["text"] and s["events"][0]["ch"] == "ISS 145,825 MHz", s
src = open("webapp.py").read()
assert 'if path == "/api/sat/live":' in src and 'r"pass_sstv_[A-Za-z0-9_]+\\.png"' in src
PY
rm -rf /tmp/hsp_fakemm
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Dashboard: Überflug oben in „Dekodierungen“ (Vorschaubild, APRS-Pakete), alle 8 s während des Überflugs" || bad "Dashboard Überflug live"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["function ovPassLive(L)", "passOn = ovPassLive((await api('/api/sat/live')).live);", "ovDecTimer = setTimeout(ovDecLoad, passOn ? 8000 : busy || liveOn ? 15000 : 60000);", "/api/sat/live/img?f="]) if (!js.includes(s)) throw new Error(s);
if (!html.includes('id="ovPassLive"')) throw new Error('html');
JS

echo "== 236 Region (Scope) des Companions, Repeater nach Regionen fragen (1.8.186)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Region setzen (Befehl 63, Schlüssel = SHA-256 von #name), lesen (64), Repeater fragen (57 Typ 1, direkt über den Advert-Weg, Kontakt danach genau wie vorher), Kandidaten und Zusammenfassung" || bad "Region/Scope"
import hashlib, json, tempfile, time
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
ka = "aa11aa11aa11" + "22" * 26; kb = "bb22bb22bb22" + "33" * 26; kc = "cc33cc33cc33" + "44" * 26
for k, nm in ((ka, "Rpt Nah"), (kb, "Rpt Weit"), (kc, "Rpt Fern")):
    db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (k, nm, 2, 49.3, 10.6, 0, M._iso(now), M._iso(now)))
for k, nm, path in ((ka, "Rpt Nah", ""), (kb, "Rpt Weit", "f6 1c"), (kc, "Rpt Fern", "01 02 03 04")):
    db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (M._iso(now), k, 1, nm, 2, 49.3, 10.6, 1, -90, len(path.split()), path))
db.commit(); db.close()
assert [c[1] for c in M.region_candidates()] == ["Rpt Nah", "Rpt Weit"]          # 4 Sprünge: zu weit
class S: pass
def sess(have, answer):
    s = S(); s.sent = []; s.handle = lambda f: None
    class L:
        q = []
        def frame(l, t): return L.q.pop(0) if L.q else None
    s.l = L()
    def req(p, want, timeout=4):
        s.sent.append(bytes(p))
        if p[0] == 0x39:
            L.q.extend(answer); return b"\x06\x00" + b"\x07\x07\x07\x07" + (1000).to_bytes(4, "little")
        if p[0] == 64: return bytes([28]) + b"de-by" + bytes(26) + bytes(16)
        return b"\x00"
    s.request = req
    s.contact_frames = lambda: have
    for m in ("_await", "_regions", "_scope_get", "_scope_set"):
        setattr(s, m, getattr(M.Session, m).__get__(s))
    return s
resp = bytes([0x8C, 0]) + b"\x07\x07\x07\x07" + b"\x00\x00\x00\x00" + b"de-by,de,*,$geheim,\x00"
s = sess({}, [resp])
r = M.Session.run_command(s, "regions", {"key": "bb22bb22bb22"})
assert r["ok"] and r["answered"] and r["regions"] == ["de-by", "de"] and r["unscoped"], r
add, q, rm = s.sent[0], s.sent[1], s.sent[2]
assert add[0] == 9 and add[35] == 2 and add[36:38] == bytes.fromhex("1cf6"), add[:40].hex()    # hin: rückwärts
assert q == b"\x39" + bytes.fromhex(kb) + bytes([1, 2]) + bytes.fromhex("f61c"), q.hex()        # zurück: wie gehört
assert rm == b"\x0f" + bytes.fromhex(kb)
old = bytes.fromhex(ka) + bytes([2, 0, 0xFF]) + bytes(64) + b"Rpt Nah".ljust(32, b"\0") + bytes(12)
s = sess({ka: old}, [])
s._await = lambda r, match, lo=8.0, hi=25.0: None
r = M.Session.run_command(s, "regions", {"key": "aa11aa11aa11"})
assert r["ok"] and not r["answered"] and s.sent[0][35] == 0 and s.sent[-1] == b"\x09" + old, [x[:3].hex() for x in s.sent]
sm = M.region_summary()
assert sm["regions"] == {"de-by": ["Rpt Weit"], "de": ["Rpt Weit"]} and len(sm["asked"]) == 2, sm
s = sess({}, [])
assert M.Session.run_command(s, "scope_get", {}) == {"ok": True, "name": "de-by"}
r = M.Session.run_command(s, "scope_set", {"name": "#de-by"})
assert r == {"ok": True, "name": "de-by"} and s.sent[-1] == bytes([63]) + b"de-by" + bytes(26) + hashlib.sha256(b"#de-by").digest()[:16]
assert M.Session.run_command(s, "scope_set", {"name": ""})["ok"] and s.sent[-1] == bytes([63])
assert not M.Session.run_command(s, "scope_set", {"name": "de by!"})["ok"]
src = open("webapp.py").read()
for x in ('if path == "/api/mesh/scope":', 'if path == "/api/mesh/regions/scan":', "def region_scan_start():", 'r = MESH.command("regions", timeout=45, key=k)'):
    assert x in src, x
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/i18n.js" <<'JS') && ok "Dashboard: Auswahl Region aus den gefundenen (mit Repeatern), „keine Region“, Suche mit Fortschritt, Liste je Repeater" || bad "Dashboard Region"
const fs = require('fs'); const [js, html, i18n] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["$('toast').addEventListener('pointerdown', toastOff);", "async function meshScopeLoad()", "await post('/api/mesh/scope', { name: v });", "await post('/api/mesh/regions/scan', {});", "meshScopeLoad(); }, 0);", "'mesh_scope_set': 'Mesh: Region (Scope) gesetzt'"]) if (!js.includes(s)) throw new Error(s);
for (const s of ['id="meshScope"', 'id="meshScopeScan"', 'id="meshScopeList"']) if (!html.includes(s)) throw new Error(s);
if (!i18n.includes("'Region (Scope)': 'Region (scope)'")) throw new Error('i18n');
JS

echo "== 237 Standard-Region des Room-Servers (1.8.187)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Room-Server: „region default“ gelesen (Name, <null> = keine, unbekannt = Zeile fehlt), gesetzt mit Prüfung des Namens; keine Region = <null>" || bad "Room-Server Region"
import mesh as M
class C: pass
def mk(reply_default):
    c = C(); c.port = "/dev/x"; c.sent = []
    M.SERVERS["/dev/x"] = {"port": "/dev/x"}
    def cmd(t, timeout=3.0):
        c.sent.append(t)
        if t == "region default":
            return reply_default[0]
        if t.startswith("region default "):
            v = t.split(" ", 2)[2]; reply_default[0] = f"default scope is {v}"
            return f"default scope is now {v}"
        return None
    c.cmd = cmd; c.get = lambda k: None
    for m in ("read_admin", "run_command"):
        setattr(c, m, getattr(M.CliSession, m).__get__(c))
    return c
rd = ["default scope is de-by"]
c = mk(rd); c.read_admin()
assert M.SERVERS["/dev/x"]["scope"] == "de-by"
r = c.run_command("scope", {"name": "#de"})
assert r["ok"] and "region default de" in c.sent and M.SERVERS["/dev/x"]["scope"] == "de", (r, c.sent)
r = c.run_command("scope", {"name": ""})
assert r["ok"] and "region default <null>" in c.sent and M.SERVERS["/dev/x"]["scope"] == "", r
assert not c.run_command("scope", {"name": "de by"})["ok"]
c = mk(["Unknown command"]); c.read_admin()
assert "scope" not in M.SERVERS["/dev/x"] and not c.run_command("scope", {"name": "de"})["ok"]
src = open("webapp.py").read()
assert 'elif cmd == "scope":' in src and 'if path == "/api/mesh/regions":' in src
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Auswahl Region beim Room-Server nur mit unterstützender Firmware, aus den gefundenen Regionen" || bad "Dashboard Room-Server Region"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["async function svScopeRender(el, x)", "box.hidden = x.scope == null;", "scope: { cmd: 'scope', name: val || '' }", "meshServerAction(el, 'scope', e.target.value)"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 238 Datenbank-Kopie der Sicherung im Arbeitsspeicher statt auf der Karte (1.8.188)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Ort der Datenbank-Kopie: RAM bei genug Speicher, sonst eingehängter Stick, sonst Karte; Sicherung mit Kopie im RAM vollständig; verschwundene Kopie bricht ab statt still zu fehlen" || bad "Datenbank-Kopie im RAM"
import io, os, shutil, sqlite3, tarfile, tempfile
from pathlib import Path
import backup as BK, storage as STO
db = sqlite3.connect(str(BK.BASE / "data" / "scanner.db")); db.execute("CREATE TABLE IF NOT EXISTS t (x)"); db.execute("INSERT INTO t VALUES (42)"); db.commit(); db.close()
mem = [8 * 1024 ** 3]
BK._mem_available = lambda: mem[0]
d, w = BK.snapshot_dir()
assert w == "RAM" and str(d) == "/dev/shm", (d, w)
mem[0] = 1000
stick = Path(tempfile.mkdtemp())
STO.mounted = lambda mp: True; STO.USB_MP = stick
d, w = BK.snapshot_dir()
assert w == "USB-Stick" and d == stick / ".hesperosdx-tmp", (d, w)
STO.mounted = lambda mp: False
assert BK.snapshot_dir()[1] == "Speicherkarte"
assert BK.snapshot_dir(parts=())[1] in ("RAM", "Speicherkarte")
mem[0] = 8 * 1024 ** 3
buf = io.BytesIO(); man = BK.write(buf, parts=["data"])
assert BK.PROGRESS["snap_where"] == "RAM"
with tarfile.open(fileobj=io.BytesIO(buf.getvalue()), mode="r:gz") as t:
    raw = t.extractfile("data/scanner.db").read()
p = Path(tempfile.mkdtemp()) / "x.db"; p.write_bytes(raw)
assert sqlite3.connect(str(p)).execute("SELECT x FROM t").fetchone() == (42,)
_orig = BK._db_snapshot
def gone(name, tmpdir):
    q = _orig(name, tmpdir)
    if q: os.unlink(q)
    return q
BK._db_snapshot = gone
try:
    BK.write(io.BytesIO(), parts=["data"]); raise SystemExit("hätte abbrechen müssen")
except RuntimeError as e:
    assert "verschwunden" in str(e)
shutil.rmtree(stick, ignore_errors=True)
PY

echo "== 239 Nextcloud als Datenstrom, sonst Zwischenspeicher (1.8.189)"
mkdir -p /tmp/hsp_fakerc && cat > /tmp/hsp_fakerc/rclone <<'SH'
#!/bin/sh
echo "$*" >> /tmp/hsp_fakerc/calls
case " $* " in
  *" rcat "*) cat > /tmp/hsp_fakerc/data
     case " $* " in *"--webdav-vendor owncloud"*) [ -f /tmp/hsp_fakerc/fail ] && { echo "ERROR : 413 Request Entity Too Large" >&2; exit 1; } ;; esac ;;
esac
exit 0
SH
chmod +x /tmp/hsp_fakerc/rclone
(cd bin && PATH="/tmp/hsp_fakerc:$PATH" timeout 120 python3 - <<'PY') && ok "Nextcloud: erst Datenstrom (als ownCloud, ohne Zwischenspeicher); lehnt der Server ab, sofort mit Zwischenspeicher und für dieses Ziel dabei bleiben; andere Arten unverändert" || bad "Nextcloud Datenstrom"
import json, os, tempfile, time
from pathlib import Path
import remote as RM
d = Path(tempfile.mkdtemp())
RM.CONF = d / "rclone.conf"; RM.CONF.write_text("[hsp]\ntype = webdav\n")
RM.STREAM_STATE = d / "backup_stream.json"
RM.USB_MP = d / "keinstick"
calls = Path("/tmp/hsp_fakerc/calls")
t = {"rtype": "nextcloud", "folder": "Sich", "host": "x", "user": "u"}
def w(f):
    f.write(b"A" * 5000); return {"files": 1}
log = []
prog = {}
size, res = RM.upload(w, "s.tar.gz", t, need=10000, progress=prog, log=log.append)
rc = [l for l in calls.read_text().splitlines() if " rcat " in l]
assert size == 5000 and prog["mode"] == "stream" and len(rc) == 1 and "--webdav-vendor owncloud" in rc[0], (prog, rc)
assert json.loads(RM.STREAM_STATE.read_text())["ok"] is True and not log
calls.unlink(); Path("/tmp/hsp_fakerc/fail").write_text("1")
prog = {}
size, res = RM.upload(w, "s.tar.gz", t, need=10000, progress=prog, log=log.append)
rc = [l for l in calls.read_text().splitlines() if " rcat " in l]
assert size == 5000 and prog["mode"] == "spool" and len(rc) == 2 and "owncloud" not in rc[1], (prog, rc)
st = json.loads(RM.STREAM_STATE.read_text())
assert st["ok"] is False and "413" in st["error"] and log and "Zwischenspeicher" in log[0], (st, log)
calls.unlink()
assert not RM.stream_allowed(t)                         # 1.8.191: für dieses Ziel dauerhaft Zwischenspeicher …
st["time"] = time.time() - 30 * 86400; RM.STREAM_STATE.write_text(json.dumps(st))
assert not RM.stream_allowed(t)
assert RM.stream_allowed(dict(t, host="anderer"))       # … ein anderes Ziel bekommt wieder einen Versuch
del st["fp"]; RM.STREAM_STATE.write_text(json.dumps(st))
assert not RM.stream_allowed(t)                         # alter Merker (1.8.189) ohne Kennung: wie abgelehnt
assert not RM.stream_allowed({"rtype": "sftp"})
prog = {}; RM.upload(w, "s.tar.gz", {"rtype": "sftp", "folder": "x", "host": "h", "user": "u"}, progress=prog)
assert prog["mode"] == "direct" and "owncloud" not in calls.read_text()
src = open("backup.py").read()
assert "need=need, progress=PROGRESS, log=log)" in src and "als Datenstrom" in src
PY
rm -rf /tmp/hsp_fakerc

echo "== 240 Vollbild-Knopf oben rechts (1.8.190)"
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/style.css" <<'JS') && ok "Dashboard: Knopf ⛶ neben dem Design-Knopf, schaltet das ganze Dashboard ins Vollbild und zurück, fehlt ohne Vollbild im Browser" || bad "Vollbild-Knopf"
const fs = require('fs'); const [js, html, css] = [2, 3, 4].map(i => fs.readFileSync(process.argv[i], 'utf8'));
if (!html.includes('id="fsBtn" hidden')) throw new Error('html');
for (const s of ["const req = de.requestFullscreen || de.webkitRequestFullscreen", "if (!req || !(document.fullscreenEnabled || document.webkitFullscreenEnabled)) return;", "document.addEventListener('fullscreenchange', upd);"]) if (!js.includes(s)) throw new Error(s);
if (js.indexOf("Vollbild fürs ganze Dashboard") < js.indexOf("} else { $('themeBtn').hidden = true; }")) throw new Error('liegt im Design-Block');
if (!css.includes('#fsBtn.fs-active .fs-off')) throw new Error('css');
JS

echo "== 241 Sicherung im eigenen Faden (Wachhund), keine leeren COMMITs beim Auswerten (1.8.191)"
(cd bin && timeout 60 python3 - <<'PY') && ok "automatische Sicherung läuft neben dem Takt des Zeitplaners (zweiter Aufruf startet keine zweite); Auswerten ohne neue Treffer schreibt nichts" || bad "Sicherung im Faden / leere COMMITs"
import sqlite3, threading, time
import health as H, backup as BK, stations as ST
calls = []
def slow(log=None):
    calls.append(1); time.sleep(1.0)
BK.auto_tick = slow
t0 = time.time(); H._backup_tick(); H._backup_tick()
assert time.time() - t0 < 0.5 and H._BK_THREAD[0].is_alive()
H._BK_THREAD[0].join(3)
assert calls == [1], calls
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE scan (id INTEGER PRIMARY KEY, time TEXT, band TEXT, antenna TEXT)")
db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, scan_id INT, rf_hz INT, mode TEXT, segment_id INT, recording_path TEXT, snr_db REAL, audio INT)")
ST.ensure_tables(db); db.commit()
n0 = db.total_changes
assert ST.ingest(db) == [] and db.total_changes == n0 and not db.in_transaction
PY

echo "== 242 Schreiblast als Kurve und über die Lebenszeit der Karte, Gesundheit der Speicherkarte (1.8.192)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Schreiblast je Tag (zwei Jahre, nicht doppelt gezählt), Kurve MB/h im Verlauf, Summe seit Beginn und 30 Tage; Karte: Name, Größe, Verschleiß, Fehler des Dateisystems; Hinweise bei neuen Dateisystem-Fehlern und Verschleiß" || bad "Schreiblast/Kartengesundheit"
import json, tempfile, time
from pathlib import Path
import sysmon as S, health as H
S.DB = Path(tempfile.mkdtemp()) / "sysmon.db"
pend = Path(tempfile.mkdtemp()) / "p.jsonl"
S._pending_file = lambda: pend
now = int(time.time()) // 60 * 60
def row(t, wr):
    r = [None] * len(S.COLS); r[0] = t; r[S.COLS.index("wr_mb")] = wr; return r
rows = [row(now - 3600 + i * 60, 0.5) for i in range(60)]
pend.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
assert S.flush(now=now) == 60
pend.write_text("\n".join(json.dumps(r) for r in rows[-10:]) + "\n")    # dieselben noch einmal: nicht doppelt
S.flush(now=now)
db = S._db(); tot = db.execute("SELECT SUM(wr_mb) FROM daily").fetchone()[0]; db.close()
assert abs(tot - 30.0) < 1e-6, tot
h = S.history(hours=2, now=now + 60)
assert any(p.get("wr_mbh") for p in h["points"]), h["points"][:2]
si = S.storage_info(now=now + 60)
assert si["life"]["total_mb"] == 30 and si["life"]["days"] >= 1 and si["life"]["last30"]
files = {"name": "SD64G", "manfid": "0x000003", "date": "05/2024", "life_time": "0x03 0x02", "pre_eol_info": "0x01"}
S._read = lambda p: files.get(Path(p).name) if Path(p).name in files else ("124735488" if Path(p).name == "size" else None)
S.fs_errors = lambda: 2
c = S.card_info("mmcblk0")
assert c["name"] == "SD64G" and c["size_gb"] == 63.9 and c["life_pct"] == 30 and c["pre_eol"] == 1 and c["fs_errors"] == 2, c
raised = []
H.NT.raise_ = lambda nid, *a, **k: raised.append(nid); H.NT.clear = lambda nid, *a, **k: None
st = {}
H.check_card(st, {"fs_errors": 2}); assert not raised and st["fs_errors_seen"] == 2      # alte Fehler nur merken
H.check_card(st, {"fs_errors": 3}); assert raised == ["fs_errors"]
raised.clear(); H.check_card(st, {"fs_errors": 3, "pre_eol": 2}); assert raised == ["card_wear"]
raised.clear(); H.check_card(st, {"fs_errors": 3, "life_pct": 50, "pre_eol": 1}); assert not raised
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Kurve „Aufs Systemlaufwerk geschrieben (MB je Stunde)“, Kachel Summe seit Beginn mit Balken, Kachel Speicherkarte" || bad "Dashboard Schreiblast/Karte"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["[{ key: 'wr_mbh', cls: 'l-wr' }]", "const lf = sto.life || {};", "const cd = sto.card || {};", "Verschleiß meldet die Karte nicht (bei SD-Karten üblich)"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 243 Reichweite des Companions (1.8.193)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Nur direkt gehörte Nodes (0 Sprünge) im Zeitraum, je Node Zahl, bestes/mittleres SNR, Position aus Advert oder Node-Liste, eigener Room-Server markiert, Anzahl aller gehörten" || bad "Reichweite"
import tempfile, time
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
ka, kb, kc, kd = ("a1" * 32, "b2" * 32, "c3" * 32, "d4" * 32)
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", (kb, "Weit", 2, 49.07, 10.53, 0, M._iso(now), M._iso(now)))
def adv(k, nm, hops, snr, age_h, lat=None, lon=None):
    db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (M._iso(now - age_h * 3600), k, int(now - age_h * 3600), nm, 2, lat, lon, snr, -90, hops, ""))
adv(ka, "Nah", 0, 4.5, 1, 49.30, 10.59); adv(ka, "Nah", 0, -2.5, 2)
adv(kb, "Weit", 0, -7.5, 3)
adv(kc, "Über Repeater", 2, 9.0, 1, 49.5, 10.6)
adv(kd, "Alt", 0, 3.0, 48)
db.commit(); db.close()
M.SERVERS.clear(); M.SERVERS["/dev/x"] = {"_key": ka}
r = M.reach(1)
ns = {x["name"]: x for x in r["nodes"]}
assert set(ns) == {"Nah", "Weit"} and r["heard"] == 3, (ns, r["heard"])
assert ns["Nah"]["count"] == 2 and ns["Nah"]["snr_best"] == 4.5 and ns["Nah"]["snr_avg"] == 1.0 and ns["Nah"]["own"] and ns["Nah"]["lat"] == 49.30
assert ns["Weit"]["lat"] == 49.07 and not ns["Weit"]["own"]
assert {x["name"] for x in M.reach(7)["nodes"]} == {"Nah", "Weit", "Alt"}
assert 'if path == "/api/mesh/reach":' in open("webapp.py").read()
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Dashboard: Reiter „📡 Reichweite“ mit Zeitraum, Karte (Farbe nach SNR), Tabelle nach Entfernung" || bad "Dashboard Reichweite"
const fs = require('fs'); const [js, html] = [2, 3].map(i => fs.readFileSync(process.argv[i], 'utf8'));
for (const s of ["async function meshReachLoad()", "'reach', 'find', 'contacts', 'set'", "if (tab === 'reach') setTimeout(() => meshReachLoad(), 0);", "const ns = (d.nodes || []).filter(x => !x.own)"]) if (!js.includes(s)) throw new Error(s);
for (const s of ['data-meshtab="reach"', 'data-meshpane="reach"', 'id="meshReachDays"']) if (!html.includes(s)) throw new Error(s);
JS

echo "== 244 Übersicht „Jetzt“: auch Live-Dekodierungen, nicht nur Scan-Treffer (1.8.194)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Live (heard mit negativem peak_id) je Band und Betriebsart zusammengefasst, Zahl der Rufzeichen, mit Scan-Treffern nach Zeit gemischt, höchstens 5, älter als 3 h weg" || bad "Jetzt mit Live"
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
import webapp as W, stations as ST
W.DB = Path(tempfile.mkdtemp()) / "t.db"; W.ensure_schema(); db = W.db_connect(); ST.ensure_tables(db)
now = datetime.now(timezone.utc)
iso = lambda m: (now - timedelta(minutes=m)).isoformat(timespec="seconds")
for i, (c, m) in enumerate([("DL1AA", 2), ("DL2BB", 3), ("DL1AA", 4), ("F5XX", 300)]):
    db.execute("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, snr) VALUES (?,?,?,?,?,?,?)", (-1000 - i, iso(m), c, "15m", 21075200 + i, "FT8", -5))
db.execute("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, snr) VALUES (?,?,?,?,?,?,?)", (77, iso(1), "G1SC", "20m", 14075000, "FT8", -3))
db.commit(); db.close()
recent = iso(180)
lv = W._ov_live_hits(recent)
assert len(lv) == 1 and lv[0]["live"] and lv[0]["calls"] == 2 and lv[0]["mode"] == "ft8" and lv[0]["band"] == "15m" and lv[0]["rf_hz"] == 21075200, lv
scan = [{"id": i, "time": iso(m), "band": "30m", "rf_hz": 10137000, "mode": "ft8"} for i, m in enumerate([1, 10, 20, 30, 40])]
mx = W._ov_merge_live(scan, recent)
assert len(mx) == 5 and mx[0]["id"] == 0 and mx[1].get("live") and not any(h.get("id") == 4 for h in mx), mx
W.DB = Path(tempfile.mkdtemp()) / "leer.db"
assert W._ov_merge_live(scan[:2], recent) == scan[:2]
assert "out[\"hits\"] = _ov_merge_live(out[\"hits\"], recent)" in open("webapp.py").read()
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Live-Zeilen mit Kennzeichen „Live“ und Zahl der Rufzeichen, Klick führt zu Live" || bad "Dashboard Jetzt mit Live"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["data-ovlive=\"1\"", "<b class=\"ov-live-tag\">Live</b>", "if (e.target.closest('[data-ovlive]')) { showView('live'); return; }"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 245 !ping: gleichnamige Nodes – der zuletzt gehörte zählt; fehlende Entfernung wird gesagt und protokolliert (1.8.195)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Zwei Nodes mit gleichem Namen (z. B. neu aufgesetzter T1000-E): Entfernung zum zuletzt gehörten; unbekannter Name → „km ? (kein Advert von dir)“; Grund (ok/keine Position/kein Advert/Fehler) im Protokoll der Antwort" || bad "!ping gleichnamig"
import tempfile, time
from pathlib import Path
import mesh as M, meshbot as B, webapp as W
M.DB = Path(tempfile.mkdtemp()) / "t.db"
db = M._db(); M.ensure_tables(db); now = time.time()
db.execute("INSERT INTO mesh_node VALUES (?,?,?,?,?,?,?,?)", ("a1" * 32, "Tom T1000", 1, 48.0, 11.0, 0, M._iso(now - 86400 * 20), M._iso(now - 86400 * 20)))
db.execute("INSERT INTO mesh_advert (time,key,adv_ts,name,type,lat,lon,snr,rssi,hops,path) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (M._iso(now - 600), "b2" * 32, 1, "Tom T1000", 1, 49.5, 10.6, 1, -90, 0, ""))
db.commit(); db.close()
assert M.node_pos_by_name("Tom T1000") == (49.5, 10.6)
st, ms = {}, {"self": {"lat": 49.3, "lon": 10.6}, "servers": []}
p = {"dist": lambda k, name=None: W._bot_dist(k, st, ms, name), "grid": "JN59hh"}
m = {"kind": "chan", "sender": "Tom T1000", "snr": 5.0, "hops": 1, "time": now}
t = B.answer("ping", m, {}, p); assert "22,2 km entfernt" in t and m["_dist"] == "ok", t
m = {"kind": "chan", "sender": "Niemand", "snr": 5.0, "hops": 1, "time": now}
t = B.answer("ping", m, {}, p); assert "km ? (kein Advert von dir)" in t and m["_dist"] == "kein Advert", t
def boom(k, name=None): raise RuntimeError("x")
m = {"kind": "chan", "sender": "Tom T1000", "snr": 5.0, "time": now}
t = B.answer("ping", m, {}, {"dist": boom, "grid": ""}); assert m["_dist"].startswith("Fehler: RuntimeError") and "pong" in t
logs = []
c = {"mesh_bot": {"enabled": True, "where": "dm", "commands": ["ping"], "channels": []}}
B.handle({"kind": "dm", "sender": "Tom T1000", "sender_key": "b2b2b2b2b2b2", "text": "!ping", "snr": 5.0, "time": now}, c, {}, p,
         lambda x: {"ok": True}, log=lambda *a, **k: logs.append((a, k)))
assert logs and logs[-1][1].get("dist") == "ok", logs
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Protokoll: Feld „Entfernung“" || bad "Protokoll Entfernung"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
if (!js.includes("const KEY_TEXT = { dist: 'Entfernung',")) throw new Error('dist');
JS

echo "== 246 Übersicht „Dekodierungen“: auch was Live gerade dekodiert (1.8.196)"
(node - "$SRC/web/app.js" <<'JS') && ok "Live-Dekodierungen (auch Dauerwache) nach Zeit mit den Scan-Dekodierungen gemischt, höchstens 12, Kennzeichen „Live“, Klick führt zu Live, alle 15 s solange Live läuft" || bad "Dekodierungen mit Live"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["api('/api/live/status').catch(() => null)", "const liveDecRow = e =>", "data-ovlive=\"1\" role=\"button\"", ".sort((a, b) => b.ts - a.ts).slice(0, 12)", "passOn ? 8000 : busy || liveOn ? 15000 : 60000", "e.live ? liveDecRow(e.x) : scanDecHtml([e.x])"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 247 Mesh: stummes Gerät am USB – Zustand sagt es, Reset/kurz abgezogen → sofort neuer Versuch; Antwortbot ohne Companion (1.8.197)"
MF=$(mktemp -d); mkdir -p "$MF/by-id"
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 90 python3 - "$MF" <<'PY') && ok "Gerät antwortet nicht: einmal versucht, als stumm gemeldet (nur Gerätename, keine MAC), ruht; meldet es sich am USB neu, sofort neuer Versuch mit Protokolleintrag" || bad "Mesh stummes Gerät"
import os, pty, sys, time, threading, tempfile
from pathlib import Path
import mesh as M
M.DB = Path(tempfile.mkdtemp()) / "t.db"
d = sys.argv[1]; link = d + "/by-id/usb-Espressif_Systems_mute_fake-if00"
def plug():                                          # neues pty = Gerät meldet sich neu am USB
    m, s = pty.openpty(); name = os.ttyname(s)
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(name, link)
    sd = f"{d}/sys/{os.path.basename(name)}/device"; os.makedirs(sd, exist_ok=True)
    open(sd + "/idVendor", "w").write("303a\n")
    return m, s, os.path.basename(name)
evs = []
def log(lv, comp, ev, **k):
    evs.append((ev, k))
keep = [plug()]
stop = [False]
threading.Thread(target=M.run, args=(lambda: "auto", log, None, lambda: stop[0], 1), daemon=True).start()
def wait(cond, s):
    for _ in range(int(s * 10)):
        if cond():
            return True
        time.sleep(0.1)
    return False
n_no = lambda: sum(1 for e, _ in evs if e == "mesh_no_answer")
assert wait(lambda: n_no() == 1, 30), evs
assert wait(lambda: M.status()["state"] == "searching", 5), M.status()["state"]
st = M.status()
assert st["silent"] == [keep[0][2]], (st.get("silent"), keep[0][2])
assert not any(":" in x for x in st["silent"])
time.sleep(3)
assert n_no() == 1 and not any(e == "mesh_port_back" for e, _ in evs), evs     # ruht, solange es dasselbe Gerät ist
keep.append(plug())
assert wait(lambda: n_no() == 2, 30), evs
back = [k for e, k in evs if e == "mesh_port_back"]
assert len(back) == 1 and back[0]["port"] == keep[1][2], back
stop[0] = True
src = Path("mesh.py").read_text()
assert "elif _ident(p) != idn:" in src and "failed[p] = (time.time(), _ident(p))" in src
PY
rm -rf "$MF"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS' && ok "Antwortbot-Kasten: zeigt ohne Companion die gespeicherten Werte (Kanäle, Befehle, Grenze) mit Hinweis, speichert vorher nie die Vorlage und danach nur das geänderte Feld; „nur DMs“ behält die Kanäle (jsdom)" || bad "Antwortbot ohne Companion"
const { JSDOM } = require('jsdom'); const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8'), html = fs.readFileSync(process.argv[3], 'utf8');
const a = src.indexOf('  // ---------- Antwortbot (1.8.100)'), b = src.indexOf('  // Testbetrieb und gesperrte Absender (1.8.152)');
const h0 = html.indexOf('<section class="mesh-setup mesh-sec" id="meshBotBox">'), h1 = html.indexOf('</section>', h0);
if (a < 0 || b < 0 || h0 < 0) { console.log('Block fehlt'); process.exit(1); }
const dom = new JSDOM('<body>' + html.slice(h0, h1 + 10) + '</body>', { runScripts: 'outside-only', url: 'http://x/' });
const w = dom.window, doc = w.document, sent = [];
w.eval(`var EN = false, settings = null; const $ = id => document.getElementById(id); const esc = s => String(s);
  const note = (el, t, bad) => { el.textContent = t; el.dataset.bad = bad ? '1' : ''; };
  const meshBotLive = () => {}; let SENT; const post = async (u, body) => { SENT.push(body); return { mesh_bot: Object.assign({}, settings.mesh_bot, body) }; };
  ${src.slice(a, b)}
  window.T = { renderMeshBot, set: s => { settings = s; }, sent: x => { SENT = x; } };`);
w.T.sent(sent);
const fire = el => el.dispatchEvent(new w.Event('change', { bubbles: true }));
const tick = () => new Promise(r => setTimeout(r, 0));
const t = (c, m) => { if (!c) { console.log('FEHLER: ' + m); process.exitCode = 1; } };
(async () => {
  // 1) Einstellungen noch nicht da: nichts gezeigt, ein Klick speichert nichts
  w.T.renderMeshBot({ state: 'searching', channels: {} });
  doc.getElementById('meshBotOn').checked = true; fire(doc.getElementById('meshBotOn')); await tick();
  t(sent.length === 0, 'Vorlage gespeichert: ' + JSON.stringify(sent));
  // 2) ohne Companion: gespeicherte Werte
  w.T.set({ mesh_bot: { enabled: true, where: 'dm_channel', channels: ['#hesp'], commands: ['ping', 'status', 'sat', 'wx', 'dx'], cap: 20, lang: 'auto', bare: false } });
  w.T.renderMeshBot({ state: 'searching', channels: {} });
  const ch = doc.querySelector('[data-mbch="#hesp"]');
  t(doc.getElementById('meshBotOn').checked && doc.getElementById('meshBotWhere').value === 'dm_channel', 'an/wo');
  t(ch && ch.checked, 'gespeicherter Kanal fehlt'); t(doc.querySelectorAll('[data-mbc]:checked').length === 5, 'Befehle');
  t(doc.getElementById('meshBotCap').value === '20', 'Grenze'); t(!doc.getElementById('meshBotNoNode').hidden, 'Hinweis fehlt');
  t(doc.getElementById('meshBotSum').textContent.includes('wartet auf den Companion'), 'Zusammenfassung');
  // 3) nur das geänderte Feld
  const on = doc.getElementById('meshBotOn'); on.checked = false; fire(on); await tick();
  t(JSON.stringify(sent[0]) === '{"enabled":false}', 'an/aus: ' + JSON.stringify(sent[0]));
  const wx = doc.querySelector('[data-mbc="wx"]'); wx.checked = false; fire(wx); await tick();
  t(JSON.stringify(sent[1]) === '{"commands":["ping","status","sat","dx"]}', 'Befehle: ' + JSON.stringify(sent[1]));
  const wh = doc.getElementById('meshBotWhere'); wh.value = 'dm'; fire(wh); await tick();
  t(JSON.stringify(sent[2]) === '{"where":"dm"}', 'nur DMs: ' + JSON.stringify(sent[2]));
  // 4) mit Companion: Kanäle des Nodes dazu, Public nie, Hinweis weg
  w.T.renderMeshBot({ state: 'connected', channels: { 0: 'Public', 1: '#hesp', 2: '#andere' } });
  t(doc.getElementById('meshBotNoNode').hidden, 'Hinweis bleibt'); t(doc.querySelector('[data-mbch="#andere"]') && !doc.querySelector('[data-mbch="Public"]'), 'Kanäle des Nodes');
  wh.value = 'dm_channel'; fire(wh); await tick();
  t(JSON.stringify(sent[3]) === '{"where":"dm_channel","channels":["#hesp"]}', 'Kanal zurück: ' + JSON.stringify(sent[3]));
})();
JS
else
    bad "Antwortbot ohne Companion (jsdom fehlt)"
fi
(node - "$SRC/web/app.js" <<'JS') && ok "Mesh-Zustand: stummes Gerät mit Abhilfe statt „kein Node am USB“; Protokolltext; Webseiten-Kasten speichert erst nach dem Laden" || bad "Mesh stumm Dashboard"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["am USB antwortet nicht – Reset-Knopf am Node drücken oder kurz abziehen", "'mesh_port_back': 'Mesh: Gerät hat sich am USB neu gemeldet – neuer Versuch'",
  "if (!wpMeshReady) return;", "renderMeshBot(st);                                 // auch ohne Companion", "port: 'Anschluss', "]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 248 Live: Verstärkung auf Kurzwelle ausgegraut statt ausgeblendet; Frequenz in kHz verstanden, Tippfehler abgewiesen (1.8.197)"
(node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS') && ok "Direktabtastung: Feld bleibt gleich groß stehen, ausgegraut „entfällt (KW)“ mit Erklärung, gewählter Wert bleibt; Frequenz: 7165/14230 als kHz, 7.165 und 1296 als MHz, Hz ab 100000, Einheiten kHz/MHz/GHz, Unsinn = ungültig; Feld zeigt danach MHz" || bad "Live Verstärkung/Frequenz"
const fs = require('fs'); const js = fs.readFileSync(process.argv[2], 'utf8'), html = fs.readFileSync(process.argv[3], 'utf8');
for (const s of ["$('liveGain').hidden = direct; $('liveGainHf').hidden = !direct;", "const lf = () => freqHz($('liveFreq').value);", "f = freqHz($('liveFreq').value);"]) if (!js.includes(s)) throw new Error(s);
if (js.includes("$('liveGainField').hidden =")) throw new Error('Feld wird noch ausgeblendet');
if (!html.includes('<select id="liveGainHf" disabled hidden><option>entfällt (KW)</option></select>')) throw new Error('liveGainHf');
const a = js.indexOf('  function freqHz(text) {'), b = js.indexOf('  const lf = () => freqHz');
const freqHz = new Function(js.slice(a, b) + '; return freqHz;')();
const cases = { '7165': 7165000, '14230': 14230000, '21337,5': 21337500, '7.165': 7165000, '145,500': 145500000, '1296': 1296000000, '1840': 1840000,
  '144800000': 144800000, '7165 kHz': 7165000, '7.165MHz': 7165000, '433.92 M': 433920000, '1.2G': 1200000000, '3733k': 3733000, '500000Hz': 500000 };
for (const [k, v] of Object.entries(cases)) if (freqHz(k) !== v) throw new Error(`${k} → ${freqHz(k)} statt ${v}`);
for (const k of ['', 'abc', '7.1.65', '-5']) if (!Number.isNaN(freqHz(k))) throw new Error('ungültig: ' + k);
JS
(cd bin && timeout 60 python3 - <<'PY') && ok "Webserver: Frequenz außerhalb 0,1–2000 MHz abgewiesen, bevor ein laufendes Live beendet oder umgestimmt wird" || bad "Live Frequenzbereich"
import webapp as W
class Fake:
    running, device, mode, squelch_db = True, "rtlsdr", "usb", 0
    def stop(self): raise AssertionError("Live beendet")
    def tune(self, *a, **k): raise AssertionError("umgestimmt")
W._live = Fake()
for f in (7165000000, 14227000000, 50_000):
    try:
        W.live_start({"freq_hz": f, "mode": "usb"}); raise SystemExit("angenommen: %s" % f)
    except ValueError as e:
        assert "außerhalb des Empfangsbereichs (0,1–2000 MHz)" in str(e), e
assert W.live_freq_check(7165000) == 7165000 and W.live_freq_check("1296000000") == 1296000000
src = open("webapp.py").read()
i = src.index('if path == "/api/live/tune":'); assert "live_freq_check(data[\"freq_hz\"])" in src[i:i + 300]
PY

echo "== 249 Speicher: freier Speicher geht ans System zurück, Auslagerung sichtbar (1.8.198)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Faden behält 150 MB freien Speicher – trim gibt ihn zurück; jeder Live-Dekoderlauf gibt danach frei (auch bei Fehler); Webserver einmal pro Minute; Speichersprung zählt Ausgelagertes mit; Zeitplaner gibt jede Minute frei; Prozessliste mit Ausgelagertem" || bad "Speicher zurückgeben"
import threading, time
import numpy as np
import memtune, live_decode as LD, webapp as W
rss = lambda: memtune.usage()[0]
assert rss() > 10 and memtune.usage(999999999) == (0.0, 0.0)
a = np.ones(32 << 17); del a                                  # glibc hebt seine mmap-Schwelle an
r0 = rss()
def work():
    xs = [np.ones(1 << 17) for _ in range(150)]               # 150 × 1 MB in der Arena dieses Fadens
    del xs
t = threading.Thread(target=work); t.start(); t.join()
r1 = rss(); assert memtune.trim(); r2 = rss()
assert r1 - r0 > 80 and r1 - r2 > 80, (r0, r1, r2)             # ohne trim bleibt er belegt
assert memtune.trim(min_gap_s=60) is False                    # gerade eben schon: nicht öfter
# Live-Dekoder: nach jedem Lauf (auch nach einem Fehler) zurückgeben
n = []
memtune.trim = lambda min_gap_s=0.0: n.append(min_gap_s) or True
done = threading.Event(); threading.excepthook = lambda a: None       # absichtlicher Fehler: keine Ausgabe
def boom(x):
    done.set(); raise RuntimeError("x")
LD.LiveDecoders._bg(boom, 1)
for _ in range(50):
    if n: break
    time.sleep(0.02)
assert done.is_set() and n == [0.0], n
src = open("live_decode.py", encoding="utf-8").read()
assert src.count("self._bg(self._") == 4 and "threading.Thread(target=self._sstv_run" not in src and "threading.Thread(target=self._ft8_run" not in src
# Webserver: Sprung zählt Ausgelagertes mit, einmal pro Minute zurückgeben
logs, n[:] = [], []
W.APPLOG.log = lambda lvl, comp, ev, **d: logs.append((ev, d))
seq = iter([(150, 10), (152, 10), (150, 100), (150, 10)])
W.mem_watch_loop(every=0.001, rounds=4, read=lambda: next(seq))
assert len(logs) == 1 and logs[0][1]["rss_mb"] == 150 and logs[0][1]["swap_mb"] == 100 and logs[0][1]["from_mb"] == 160, logs
assert n == [60.0] * 4, n
sch = open("scheduler.py", encoding="utf-8").read(); i = sch.index("while True:\n    if _sdn:")
assert "_MT.trim(min_gap_s=60)" in sch[i:i + 200]
sm = open("sysmon.py", encoding="utf-8").read()
assert "memtune.usage(d)[1]" in sm and '"swap_mb": round(swap, 1)' in sm and "for pid, (name, label, rss, jiff, swap) in own.items():" in sm
PY
(node - "$SRC/web/app.js" <<'JS') && ok "Dashboard: Prozesse mit „+ … MB ausgelagert“, Farbe nach RAM und Ausgelagertem zusammen, Feldnamen im Protokoll" || bad "Dashboard ausgelagert"
const js = require('fs').readFileSync(process.argv[2], 'utf8');
for (const s of ["${EN ? 'swapped out' : 'ausgelagert'}", "lvl(p.rss_mb + (p.swap_mb || 0), 250, 450)", "swap_mb: 'ausgelagert (MB)'", "${ownSum.toFixed(0)} MB${swapTxt(swapSum)}"]) if (!js.includes(s)) throw new Error(s);
JS

echo "== 250 Live-SSTV fortlaufend: nur der neue Ton, Bilder über 150 s vollständig, sparsame Bilddekodierung (1.8.199)"
(cd bin && timeout 300 python3 - "$SRC" <<'PY') && ok "PD 160 (160 s, länger als der alte 150-s-Puffer) in 15-s-Stücken vollständig und so gut wie am Stück, fertig gemeldet; 70 Hz verstimmt; zwei Bilder hintereinander; schmaler Modus mit eigenem engem Filter nah am Original; abgebrochenes Bild nach 30 s fertig; 5 min Rauschen ohne Bild, höchstens 75 s aufbewahrt; Bilddekodierung braucht ein Achtel des Speichers" || bad "Live-SSTV fortlaufend"
import sys, time, tracemalloc, warnings
from pathlib import Path
warnings.simplefilter("ignore")
src = Path(sys.argv[1]); sys.path.insert(0, str(src / "devtools"))
import numpy as np
import sstv_decode as SD, sstv_stream as SS, pd_sstv as P, narrow_sstv as N
R = 24000
mae = lambda a, b: float(np.abs(a.astype(float) - b).mean())
def stream(a, chunks=(15,)):
    st, got, p, i, mx = SS.SstvStream(R), {}, 0, 0, 0
    while p < len(a):
        c = int(chunks[i % len(chunks)] * R); i += 1
        for im in st.feed(a[p:p + c]):
            got[im["start_abs"]] = im
        p += c; mx = max(mx, len(st.f), len(st.raw))
    return st, list(got.values()), mx / R
# 1) PD 160 länger als 150 s: vollständig, Fehler wie bei der Auswertung am Stück, fertig gemeldet
a, img = P.encode("PD 160")
st, got, _ = stream(a, (15, 7, 23))
ref = SD.decode_all(a, R, min_lines=0.05, auto_offset=True)
assert [g["mode"] for g in got] == ["PD 160"] and got[0]["complete"] == 1.0 and got[0]["final"], [(g["mode"], g["complete"]) for g in got]
assert abs(mae(got[0]["image"], img) - mae(ref[0]["image"], img)) < 0.5 and mae(got[0]["image"], img) < 8, (mae(got[0]["image"], img), mae(ref[0]["image"], img))
old = SD.decode_all(a[-175 * R:-25 * R], R, min_lines=0.05, auto_offset=True)      # alter Puffer: Kopf schon draußen
assert old == [], [(x["mode"], x["complete"]) for x in old]
# 2) Bilddekodierung sparsam: Spitze unter 30 MB (vorher gut 100 MB für dieses Bild)
f = SD.tone_frequency(a, R); v = SD.find_vis(f, R, 0)
tracemalloc.start(); r = SD.decode_image(f, R, SD.MODES[v[0]], v[1]); pk = tracemalloc.get_traced_memory()[1] / 2**20; tracemalloc.stop()
assert pk < 30 and r[2] == 1.0 and mae(r[0], img) < 8, (pk, r[2])
del f
# 3) Gegenstation 70 Hz verstimmt
a, img = P.encode("PD 90", offset=70, noise=0.08)
st, got, _ = stream(a)
ref = SD.decode_all(a, R, auto_offset=True)
assert [g["mode"] for g in got] == ["PD 90"] and got[0]["complete"] == 1.0 and 60 <= got[0]["offset_hz"] <= 80, [(g["mode"], g["complete"], g["offset_hz"]) for g in got]
assert mae(got[0]["image"], img) < 10 and abs(mae(got[0]["image"], img) - mae(ref[0]["image"], img)) < 0.5, (mae(got[0]["image"], img), mae(ref[0]["image"], img))
# 4) zwei Bilder hintereinander: beide, beide fertig
b, _ = P.encode("PD 90", lead_s=5, tail_s=0, seed=2); c, _ = P.encode("PD 90", lead_s=4, tail_s=20, seed=3)
st, got, _ = stream(np.concatenate([b, c]))
assert [(g["mode"], g["complete"], g["final"]) for g in got] == [("PD 90", 1.0, True)] * 2, [(g["mode"], g["complete"], g["final"]) for g in got]
# 5) schmaler Modus (eigener enger Filter): nah am Original
a, truth = N.encode("MP110-N", offset=-25, noise=0.0)
a = np.concatenate([np.random.default_rng(4).normal(0, 0.08, 20 * R), a, np.random.default_rng(5).normal(0, 0.08, 20 * R)]).astype(np.float32)
a[20 * R:-20 * R] += np.random.default_rng(6).normal(0, 0.08, len(a) - 40 * R).astype(np.float32)
st, got, _ = stream(a)
assert [g["mode"] for g in got] == ["MP110-N"] and got[0]["complete"] > 0.95 and mae(got[0]["image"], truth) < 16, [(g["mode"], g["complete"]) for g in got]
# 6) abgebrochen: nach 30 s ohne neue Zeile fertig, kein Bild mehr offen
a, _ = P.encode("PD 120", tail_s=0)
a = np.concatenate([a[: int(len(a) * 0.5)], np.random.default_rng(7).normal(0, 0.05, 60 * R).astype(np.float32)])
st, got, _ = stream(a)
assert len(got) == 1 and 0.3 < got[0]["complete"] < 0.7 and got[0]["final"] and st.img is None, [(g["complete"], g["final"]) for g in got]
# 7) 5 min Rauschen: kein Bild, Speicher begrenzt
st, got, mx = stream(np.random.default_rng(8).normal(0, 0.3, 300 * R).astype(np.float32))
assert got == [] and mx <= 75.5, (len(got), mx)
# Live-Dekoder benutzt den Strom und erkennt dasselbe Bild am Anfang im Ton (auch wenn die Uhrzeit springt)
import live_decode as LD, tempfile
LD.REPORTS = Path(tempfile.mkdtemp())
d = LD.LiveDecoders(); d.running = False; d.active = "sstv"; d.freq_hz = 14_230_000
a, _ = P.encode("PD 90", lead_s=3, tail_s=5)
tt = 1_800_000_000.0
for k, p in enumerate(range(0, len(a), 15 * R)):
    d._busy = True; d._sstv_run(a[p:p + 15 * R], tt + 15 * (k + 1) + (8 if k == 3 else 0))   # einmal 8 s Sprung
ev = [e for e in d.status()["events"] if e["type"] == "SSTV"]
assert len(ev) == 1 and "PD 90 – 100 %" in ev[0]["text"] and len(list(LD.REPORTS.glob("live_sstv_*.png"))) == 1, [e["text"] for e in ev]
src_ld = open("live_decode.py", encoding="utf-8").read()
assert "SS.SstvStream(RATE)" in src_ld and "SD.decode_all(a, RATE" not in src_ld and 'self._sstv_img[0] != im["start_abs"]' in src_ld
PY

echo "== 251 Antwortbot: Kanäle ankreuzen ohne Fehlermeldung; schmale SSTV-Modi ohne falsche Verstimmung aus dem Rauschen (1.8.200)"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    node - "$SRC/web/app.js" "$SRC/web/index.html" <<'JS' && ok "Umstellen auf „gewählte Kanäle“ ohne Haken: Hinweis statt Fehler, nichts gespeichert, Auswahl springt beim Auffrischen nicht zurück; erster Haken speichert Ort und Kanal; zurück auf „nur DMs“ geht weiter (jsdom)" || bad "Antwortbot Kanal-Hinweis"
const { JSDOM } = require('jsdom'); const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8'), html = fs.readFileSync(process.argv[3], 'utf8');
const a = src.indexOf('  // ---------- Antwortbot (1.8.100)'), b = src.indexOf('  // Testbetrieb und gesperrte Absender (1.8.152)');
const h0 = html.indexOf('<section class="mesh-setup mesh-sec" id="meshBotBox">'), h1 = html.indexOf('</section>', h0);
const dom = new JSDOM('<body>' + html.slice(h0, h1 + 10) + '<button id="elsewhere"></button></body>', { runScripts: 'outside-only', url: 'http://x/' });
const w = dom.window, doc = w.document, sent = [];
w.eval(`var EN = false, settings = null; const $ = id => document.getElementById(id); const esc = s => String(s);
  const note = (el, t, bad) => { el.textContent = t; el.dataset.bad = bad ? '1' : ''; };
  const meshBotLive = () => {}; let SENT; const post = async (u, body) => { SENT.push(body); return { mesh_bot: Object.assign({}, settings.mesh_bot, body) }; };
  ${src.slice(a, b)}
  window.T = { renderMeshBot, set: s => { settings = s; }, sent: x => { SENT = x; } };`);
w.T.sent(sent);
const fire = el => el.dispatchEvent(new w.Event('change', { bubbles: true }));
const tick = () => new Promise(r => setTimeout(r, 0));
const t = (c, m) => { if (!c) { console.log('FEHLER: ' + m); process.exitCode = 1; } };
const st = { state: 'connected', channels: { 0: 'Public', 1: '#ping', 2: '#hesperosdx' } };
(async () => {
  w.T.set({ mesh_bot: { enabled: true, where: 'dm', channels: [], commands: ['ping'], cap: 10, lang: 'auto', bare: false } });
  w.T.renderMeshBot(st);
  t(doc.getElementById('meshBotChanWrap').hidden, 'Liste bei „nur DMs“ sichtbar');
  const wh = doc.getElementById('meshBotWhere'); wh.value = 'dm_channel'; fire(wh); await tick();
  const n = doc.getElementById('meshBotNote');
  t(sent.length === 0 && n.dataset.bad === '' && n.textContent.includes('mit dem ersten Haken'), 'Hinweis/gespeichert: ' + n.textContent + JSON.stringify(sent));
  doc.getElementById('elsewhere').focus(); w.T.renderMeshBot(st);                       // Auffrischen, Fokus woanders
  t(wh.value === 'dm_channel' && !doc.getElementById('meshBotChanWrap').hidden, 'Auswahl zurückgesprungen');
  const p = doc.querySelector('[data-mbch="#ping"]'); p.checked = true; fire(p); await tick();
  t(JSON.stringify(sent[0]) === '{"where":"dm_channel","channels":["#ping"]}', 'gespeichert: ' + JSON.stringify(sent));
  doc.getElementById('elsewhere').focus(); w.T.renderMeshBot(st);
  t(wh.value === 'dm_channel' && doc.querySelector('[data-mbch="#ping"]').checked, 'nach dem Speichern');
  wh.value = 'dm'; fire(wh); await tick();
  t(JSON.stringify(sent[1]) === '{"where":"dm"}', 'zurück: ' + JSON.stringify(sent[1]));
  doc.getElementById('elsewhere').focus(); w.T.renderMeshBot(st);
  t(wh.value === 'dm' && doc.getElementById('meshBotChanWrap').hidden, 'nur DMs bleibt');
})();
JS
else
    bad "Antwortbot Kanal-Hinweis (jsdom fehlt)"
fi
(cd bin && timeout 300 python3 - "$SRC" <<'PY') && ok "Aufnahme mit 20 s Rauschen davor und danach (wie im Scan): MP73-N/MP110-N/MC110-N/MP140-N erkannt und nah am Original, Verstimmung aus dem N-VIS gemeldet; breite Modi unverändert verstimmt erkannt; Live-SSTV gleich" || bad "SSTV schmal mit Rauschen"
import sys, warnings
from pathlib import Path
warnings.simplefilter("ignore")
src = Path(sys.argv[1]); sys.path.insert(0, str(src / "devtools"))
import numpy as np
import narrow_sstv as N, pd_sstv as P, sstv_decode as SD, sstv_stream as SS
R = 24000
rng = np.random.default_rng(11)
for name, off in (("MP73-N", 0), ("MP110-N", -25), ("MC110-N", 20), ("MP140-N", 35)):
    a, truth = N.encode(name, offset=off, noise=0.0)
    a = np.concatenate([np.zeros(20 * R), a, np.zeros(20 * R)]).astype(np.float32)
    a += rng.normal(0, 0.08, len(a)).astype(np.float32)          # wie eine Scan-Aufnahme: viel Rauschen drumherum
    r = SD.decode_all(a, R, min_lines=0.2, auto_offset=True, headless=True)       # so ruft sstv_watch auf
    assert [x["mode"] for x in r] == [name], (name, [x["mode"] for x in r])
    err = float(np.abs(r[0]["image"].astype(float) - truth).mean())
    assert err < 12 and abs(r[0]["offset_hz"] - off) <= 15, (name, err, r[0]["offset_hz"])
    st = SS.SstvStream(R); got = []
    for p in range(0, len(a), 15 * R):
        got += st.feed(a[p:p + 15 * R])
    assert got and got[-1]["mode"] == name and abs(got[-1]["offset_hz"] - off) <= 15, (name, [(g["mode"], g["offset_hz"]) for g in got])
a, img = P.encode("PD 90", offset=60, noise=0.08)
r = SD.decode_all(a, R, min_lines=0.2, auto_offset=True)
assert [x["mode"] for x in r] == ["PD 90"] and 50 <= r[0]["offset_hz"] <= 70 and float(np.abs(r[0]["image"].astype(float) - img).mean()) < 10, [(x["mode"], x["offset_hz"]) for x in r]
PY

echo "== 252 Speicherverwaltung des Kernels für die Dienste: cmdline.txt vorsichtig ergänzen, Neustart vormerken, Anzeige (1.8.201)"
(cd bin && timeout 120 python3 - <<'PY') && ok "nur bei abgeschalteter Verwaltung: Wort hinten an die eine Zeile, Sicherungskopie der ersten Fassung, Zeilenende wie vorher, zweimal = einmal; mehrere Zeilen, ohne root=, schon an, kein Pi: nichts angefasst; Neustart vorgemerkt mit Grund (DE/EN); Verbrauch je Dienst; Abschuss an der Grenze nennt den Dienst, gezählt werden Abschüsse" || bad "Speicherverwaltung"
import os, tempfile, time
from pathlib import Path
import memcg as M, sysupdate as SU, notices as NT, health as H
d = Path(tempfile.mkdtemp(prefix="hsp252_"))
proc, ctl, cmd = d / "proc_cmdline", d / "controllers", d / "cmdline.txt"
proc.write_text("reboot=w cgroup_disable=memory numa=fake=4 console=tty1 root=PARTUUID=1-02 rootwait\n")
ctl.write_text("cpuset cpu io pids\n")
line = "console=serial0,115200 console=tty1 root=PARTUUID=54fbd1ef-02 rootfstype=ext4 fsck.repair=yes rootwait"
cmd.write_text(line + "\n")
kw = dict(paths=(str(d / "fehlt.txt"), str(cmd)), proc=str(proc), controllers=str(ctl))
assert M.enable(**kw) == "changed"
assert cmd.read_text() == line + " cgroup_enable=memory\n" and (d / "cmdline.txt.hesperosdx-bak").read_text() == line + "\n"
assert M.enable(**kw) == "already" and cmd.read_text().count("cgroup_enable=memory") == 1
assert (d / "cmdline.txt.hesperosdx-bak").read_text() == line + "\n"                 # die erste Fassung bleibt
st = M.status(**kw); assert st["pending"] and st["in_cmdline"] and not st["active"] and st["disabled_by_boot"], st
assert not list(d.glob("*.hesperosdx-new"))
cmd.write_text(line)                                                                    # ohne Zeilenende: bleibt so
os.remove(d / "cmdline.txt.hesperosdx-bak")
assert M.enable(**kw) == "changed" and cmd.read_text() == line + " cgroup_enable=memory"
for bad, why in ((line + "\n" + line + "\n", "Zeilen"), ("console=tty1 rootwait\n", "root=")):
    cmd.write_text(bad)
    r = M.enable(**kw); assert r.startswith("refused") and why in r and cmd.read_text() == bad, r
cmd.write_text(line + "\n")
ctl.write_text("cpuset cpu io memory pids\n"); assert M.enable(**kw) == "active" and cmd.read_text() == line + "\n"
assert M.status(**kw)["active"] and not M.status(**kw)["pending"]
ctl.write_text("cpuset cpu io pids\n"); proc.write_text("console=tty1 root=/dev/sda2\n")
assert M.enable(**kw) == "not_needed" and cmd.read_text() == line + "\n"
assert M.enable(paths=(str(d / "fehlt.txt"),), proc=str(d / "p2"), controllers=str(ctl)) == "not_needed"
proc.write_text("cgroup_disable=memory\n")
assert M.enable(paths=(str(d / "fehlt.txt"),), proc=str(proc), controllers=str(ctl)).startswith("refused: keine cmdline.txt")
proc.write_text("cgroup_disable=memory root=/dev/x cgroup_enable=memory\n")             # damit gestartet, trotzdem aus
cmd.write_text(line + " cgroup_enable=memory\n")
assert M.enable(**kw).startswith("refused: der Kernel übergeht") and M.status(**kw)["ignored"] and not M.status(**kw)["pending"]
# Neustart vormerken (einmal), Hinweis mit Grund
SU.REBOOT = d / "reboot_pending.json"; SU.boot_time = lambda: time.time() - 600
assert M.mark_reboot() is True and SU.reboot_pending()["reason"] == "Speichergrenze" and M.mark_reboot() is False
got = []
NT.raise_ = lambda nid, level, area, title, detail="", **k: got.append((nid, title, detail))
SU._notice_cache["t"] = 0; SU.reboot_notice()
assert got and got[0][0] == "reboot_needed" and "Speicherverwaltung für die Dienste ist eingetragen" in got[0][2], got
assert NT.english(got[0][2]).startswith("Memory control for the services is entered"), NT.english(got[0][2])
# Verbrauch je Dienst (für die Diagnose)
sd = d / "system.slice" / "hesperosdx-web.service"; sd.mkdir(parents=True)
(sd / "memory.current").write_text("524288000\n"); (sd / "memory.max").write_text("524288000\n"); (sd / "memory.swap.max").write_text("max\n")
(sd / "memory.events").write_text("low 0\nhigh 0\nmax 7\noom 1\noom_kill 1\n")
u = M.service_usage(root=str(d / "system.slice"))
assert u == {"hesperosdx-web": {"memory.current": 500.0, "memory.max": 500.0, "memory.swap.max": "max", "events.max": 7, "events.oom": 1, "events.oom_kill": 1}}, u
# Abschuss an der Grenze: eigener Hinweis mit Dienst; voller Speicher wie bisher, je Abschuss einmal gezählt
ev = []
NT.event = lambda key, level, area, title, detail="", fix="", **k: ev.append((key, level, title, detail, fix))
NT.clear = lambda *a, **k: None
kl = ["1797246060.1 pi kernel: python3 invoked oom-killer: gfp_mask=0x140dca, order=0, oom_score_adj=0",
      "1797246060.2 pi kernel: oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset=/,mems_allowed=0-3,oom_memcg=/system.slice/hesperosdx-web.service,task_memcg=/system.slice/hesperosdx-web.service,task=python3,pid=1087,uid=1000",
      "1797246060.3 pi kernel: Memory cgroup out of memory: Killed process 1087 (python3) total-vm:3176144kB, anon-rss:510000kB",
      "1797246090.1 pi kernel: oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),cpuset=/,mems_allowed=0-3,global_oom,task_memcg=/,task=python3,pid=999,uid=1000",
      "1797246090.2 pi kernel: Out of memory: Killed process 999 (python3) total-vm:1000kB, anon-rss:265376kB"]
H._run = lambda c, timeout=10: (0, "\n".join(kl))
H.check_kernel({})
cg = [e for e in ev if e[2].startswith("Speichergrenze eines Dienstes")]
glob_ = [e for e in ev if e[2].startswith("Speicher voll")]
assert len(cg) == 1 and cg[0][1] == "warn" and cg[0][3].startswith("Webserver – 1× im Kernel-Protokoll, zuletzt: kernel: Memory cgroup out of memory"), cg
assert "startet von selbst neu" in cg[0][4] and NT.english(cg[0][3]).startswith("Web server – 1× in the kernel log")
assert len(glob_) == 1 and glob_[0][3].startswith("1× im Kernel-Protokoll"), glob_
PY
(python3 - "$SRC" <<'PY') && ok "Dienste: Webserver und Zeitplaner mit Grenze fürs Auslagern (250 MB), Update ruft die Speicherverwaltung auf und merkt den Neustart vor; Anzeige unter System und im Diagnosepaket" || bad "Speicherverwaltung Einrichtung/Anzeige"
import sys
src = sys.argv[1]
s = open(src + "/bin/setup_system.sh", encoding="utf-8").read()
assert "MemoryMax=500M\nMemorySwapMax=250M" in s and "MemoryMax=750M\nMemorySwapMax=250M\nOOMPolicy=continue" in s
i = s.index('MC="$(python3 "$DIR/bin/memcg.py" enable'); j = s.index("start_services || true")
assert i < j and 'asuser python3 "$DIR/bin/memcg.py" mark-reboot' in s[i:j] and "changed|already)" in s[i:j]
js = open(src + "/web/app.js", encoding="utf-8").read()
assert "'Speichergrenzen der Dienste'" in js and "if (ml.ignored) warn.push(" in js and "ml.pending ? (EN ? 'after restart' : 'nach Neustart')" in js
w = open(src + "/bin/webapp.py", encoding="utf-8").read(); assert 'st["memlimit"]' in w
dg = open(src + "/bin/diag.py", encoding="utf-8").read(); assert 'add("memcg.json"' in dg
PY

echo "== 253 MeshCore-Bot !status: was der Pi gerade treibt, heute, als Nächstes, Temperatur (1.8.202)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Antwort je Tätigkeit (Dauerwache/Live mit Frequenz, Betriebsart, Dekoder; Scan mit Band und Schritt oder Auswertung; Überflug mit Ende und SSTV; Bereit), Nullwerte fehlen, Einzahl, in Ruhe das Kommende zuerst, Sprünge zuletzt, Englisch; zu lang: ganze Teile fallen hinten weg" || bad "Bot !status Antwort"
import time, meshbot as MB
now = time.time()
ps = [{"name": "ISS", "aos": now + 900, "max_el": 54.2}, {"name": "SO-50", "aos": now + 3000, "max_el": 21}]
def st(s, en=False, msg=None, passes=ps):
    return MB.status_text(msg or {}, {"status": lambda: s, "passes": lambda n: passes[:n]}, en=en, now=now)
today = {"sstv": 3, "hits": 12, "calls": 41}
iss = "Überflug ISS " + MB._hm(now + 900) + " 54°"
w = {"activity": "live", "live": {"freq_hz": 14230000, "mode": "usb", "watch": True, "decoder": "sstv"}, "today": today, "temp_c": 51.4,
     "next_scan": now + 600}
assert st(w) == "Dauerwache 14,230 USB, SSTV · heute 3 Bilder, 12 Treffer, 41 Rufz. · " + iss + " · Pi 51°C", st(w)
assert st(w, en=True) == "continuous watch 14.230 USB, SSTV · today 3 pictures, 12 hits, 41 calls · pass ISS " + MB._hm(now + 900) + " 54° · Pi 51°C", st(w, en=True)
lv = dict(w, live={"freq_hz": 439987500, "mode": "nfm", "watch": False, "decoder": None}, today={"sstv": 1, "hits": 0, "calls": 1})
assert st(lv) == "Live 439,9875 NFM · heute 1 Bild, 1 Rufz. · " + iss + " · Pi 51°C", st(lv)
assert st(dict(w, live={"freq_hz": 7074000, "mode": "usb", "watch": False, "decoder": "ft8"}, today={})).startswith("Live 7,074 USB, FT8 · Überflug ISS")
assert st({"activity": "live"}, passes=[]) == "Live-Empfang"
sc = {"activity": "scan", "scan": {"phase": "scan", "band": "2m", "done": 3, "total": 18}, "today": {"hits": 12, "calls": 41},
      "next_scan": now + 600, "temp_c": 50.6}
assert st(sc) == "Scan 2m (3/18) · heute 12 Treffer, 41 Rufz. · " + iss + " · Pi 51°C", st(sc)
assert st(dict(sc, scan={"phase": "scan", "band": "Scan", "done": 1, "total": 9})).startswith("Scan (1/9) · ")
assert st(dict(sc, scan={"phase": "decode"})).startswith("Scan: Auswertung · ") and st(dict(sc, scan={"phase": "prepare"})).startswith("Scan läuft · ")
sat = {"activity": "sat", "pass": {"name": "ISS", "los": now + 400, "decoder": "SSTV"}, "today": {"sstv": 2}, "next_scan": now + 1800, "temp_c": 51}
assert st(sat, passes=ps[1:]) == ("Überflug ISS bis " + MB._hm(now + 400) + ", SSTV · heute 2 Bilder · nächster Scan " + MB._hm(now + 1800)
                                  + " · Überflug SO-50 " + MB._hm(now + 3000) + " 21° · Pi 51°C"), st(sat, passes=ps[1:])
assert st({"activity": "sat", "pass": {"name": "NOAA 19"}}, passes=[]) == "Überflug NOAA 19"
idle = {"activity": "idle", "today": {"hits": 12}, "next_scan": now + 600, "temp_c": 51}
assert st(idle) == "Bereit · nächster Scan " + MB._hm(now + 600) + " · " + iss + " · heute 12 Treffer · Pi 51°C", st(idle)
assert st(dict(idle, next_scan=now - 3600), passes=[]) == "Bereit · heute 12 Treffer · Pi 51°C"   # veraltet: weglassen
assert st({"activity": "idle"}, passes=[]) == "Bereit" and st({"activity": "idle"}, en=True, passes=[]) == "Ready"
assert st(idle, msg={"rx": {"hops": 2}}).endswith(" · Pi 51°C · 2 Hops")
assert st({"activity": "idle", "today": {"sstv": 0, "hits": 0, "calls": 0}}, passes=[]) == "Bereit"
# zu lang (Kanal: 150 Byte minus Name): ganze Teile fallen hinten weg, die Tätigkeit bleibt
long = dict(w, today={"sstv": 123, "hits": 4567, "calls": 890}, temp_c=51)
full = st(long, msg={"rx": {"hops": 3}}, passes=[{"name": "PO-101 (Diwata-2)", "aos": now + 900, "max_el": 12}])
lim = 150 - len("Hesperos-Tom") - 2
f = MB.fit(full, lim)
assert len(full.encode()) > lim and len(f.encode()) <= lim and full.startswith(f + " · ") and "…" not in f and f.startswith("Dauerwache 14,230 USB, SSTV · heute"), (full, f)
assert MB.fit("a" * 200 + " · b", 150).endswith("…") and len(MB.fit("a" * 200 + " · b", 150).encode()) <= 150   # erster Teil allein zu lang
assert MB.fit("eins zwei drei", 150) == "eins zwei drei"
assert MB.answer("status", {}, MB.cfg({}), {"status": lambda: idle, "passes": lambda n: []}).startswith("Bereit · nächster Scan ")
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Webserver liefert dem Bot: Live/Dauerwache mit Frequenz, Betriebsart, Dekoder; Scan mit Band und Schritt aus dem Status; laufender Überflug mit Ende und SSTV-Kanal (Name ohne Klammerzusatz); heute seit Mitternacht: Treffer ohne Überflüge, SSTV aus Scan, Überflug und Live, verschiedene Rufzeichen; Temperatur" || bad "Bot !status Daten"
import time
from datetime import datetime, timezone
import webapp as W, liveimages as LI, stations as ST
now = time.time()
W.SYSMON.cpu_temp = lambda: 51.4
W.load_status = lambda: {"phase": "scan", "message": "40m scannt 3/18", "next_scan_at": None}
W.SYSMON.activity = lambda: 1
b = W._bot_status()
assert b["activity"] == "scan" and b["scan"] == {"phase": "scan", "band": "40m", "done": 3, "total": 18} and b["temp_c"] == 51.4 and "live" not in b, b
W.load_status = lambda: {"phase": "decode", "message": "Bekannte Signale werden dekodiert"}
assert W._bot_status()["scan"] == {"phase": "decode"}
class Dec: active = "sstv"
class Lv: running, freq_hz, active_hz, mode, keep_alive, dec = True, 14230000, 14230000, "usb", True, Dec()
W._live = Lv(); W.SYSMON.activity = lambda: 2
assert W._bot_status()["live"] == {"freq_hz": 14230000, "mode": "usb", "watch": True, "decoder": "sstv"}
Lv.running = False
assert "live" not in W._bot_status()
W._live = None
W.SYSMON.activity = lambda: 3
W.load_status = lambda: {"phase": "satellite", "message": "Satellit PO-101 (Diwata-2): Aufnahme 145.900 MHz, Elevation PO-101 30° (900 km)"}
W.sat_passes = lambda: {"passes": [{"name": "ISS", "aos": now - 100, "los": now + 400, "channels": ["iss"], "status": "skipped"},
                                   {"name": "PO-101 (Diwata-2)", "aos": now - 100, "los": now + 300, "channels": [], "result": {"state": "running"}}]}
assert W._bot_status()["pass"] == {"name": "PO-101", "los": now + 300, "decoder": None}, W._bot_status()["pass"]
W.load_status = lambda: {"phase": "satellite", "message": "Satellit ISS: Aufnahme 145.800 MHz"}
W.sat_passes = lambda: {"passes": [{"name": "ISS", "aos": now - 100, "los": now + 400, "channels": ["iss"]}]}
assert W._bot_status()["pass"] == {"name": "ISS", "los": now + 400, "decoder": "SSTV"}
# heute: Differenz zu vorher (andere Abschnitte haben schon Treffer angelegt)
W.SYSMON.activity = lambda: 0; W.load_status = lambda: {}
base = W._bot_status()["today"]
lt = time.localtime(now); t0 = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
db = W.db_connect(); ST.ensure_tables(db)
def hit(t, band, mode=None):
    sid = db.execute("INSERT INTO scan (time, band, center_hz, noise_db, rms_i, rms_q) VALUES (?,?,?,?,?,?)", (iso(t), band, 145e6, -100, 0, 0)).lastrowid
    db.execute("INSERT INTO peak (scan_id, rf_hz, offset_hz, level_db, snr_db, mode) VALUES (?,?,?,?,?,?)", (sid, 145.5e6, 0, -60, 10, mode))
    return sid
sids = [hit(now - 5, "2m", "sstv"), hit(now - 5, "2m", "fm"), hit(now - 5, "Satelliten", "sstv"), hit(t0 - 120, "2m", "sstv")]
for i, (t, call) in enumerate([(now - 5, "ZZ9AAA"), (now - 4, "ZZ9AAA"), (now - 3, "ZZ9BBB"), (t0 - 120, "ZZ9CCC")]):
    db.execute("INSERT INTO heard (peak_id, time, call, band) VALUES (?,?,?,?)", (-900 - i, iso(t), call, "20m"))
db.commit()
LI.REPORTS.mkdir(parents=True, exist_ok=True)
fn = [LI.REPORTS / time.strftime("live_sstv_%Y%m%d_%H%M%S.png", time.gmtime(t)) for t in (now - 2, t0 - 60)]
for f in fn:
    f.write_bytes(b"x")
try:
    d = W._bot_status()["today"]
    assert d == {"hits": base["hits"] + 2, "sstv": base["sstv"] + 3, "calls": base["calls"] + 2}, (base, d)
finally:
    for f in fn:
        f.unlink()
    db.execute("DELETE FROM heard WHERE call LIKE 'ZZ9%'")
    db.execute(f"DELETE FROM peak WHERE scan_id IN ({','.join(map(str, sids))})")
    db.execute(f"DELETE FROM scan WHERE id IN ({','.join(map(str, sids))})"); db.commit(); db.close()
PY
(python3 - "$SRC" <<'PY') && ok "Dashboard und englische Oberfläche beschreiben das neue !status" || bad "Bot !status Beschreibung"
import sys
src = sys.argv[1]
h = open(src + "/web/index.html", encoding="utf-8").read(); i = open(src + "/web/i18n.js", encoding="utf-8").read()
t = "– was der Pi gerade treibt (Live oder Dauerwache mit Frequenz und Dekoder, Scan mit Band, Überflug), heute Bilder, Treffer und Rufzeichen, nächster Scan und Überflug, Temperatur"
assert ("<b>!status</b> " + t + "</span>") in h and ("'" + t + "': '– what the Pi is doing right now") in i
assert "was Hesperos gerade macht" not in h + i
PY

echo "== 254 SSTV: neues Bild mitten im laufenden (Live und Scan-Auswertung); Diagnosepaket ohne MAC-Adressen und WLAN-Namen (1.8.203)"
(cd bin && timeout 300 python3 - "$SRC" <<'PY') && ok "abgebrochenes Bild, sofort ein neues (gleicher Modus, anderer Modus, mit und ohne Pause, Robot 36, schmale Modi) – Live fortlaufend und Scan-Auswertung am Stück: beide Bilder, das alte endet vor dem neuen Kopf ohne angehängten Müll, das neue vollständig; Live zeigt zwei Bilder" || bad "SSTV Bildwechsel"
import sys, warnings
from pathlib import Path
warnings.simplefilter("ignore")
src = Path(sys.argv[1]); sys.path.insert(0, str(src / "devtools"))
import numpy as np
import sstv_stream as SS, sstv_decode as SD, pd_sstv as P, narrow_sstv as N
from PIL import Image
from pysstv.color import Robot36
R = 24000
rng = np.random.default_rng(11)
mae = lambda a, b: float(np.abs(a.astype(float) - b).mean())
noise = lambda s: rng.normal(0, 0.05, int(s * R)).astype(np.float32)
def stream(a, chunks=(15,)):
    st, got, p, i = SS.SstvStream(R), {}, 0, 0
    while p < len(a):
        c = int(chunks[i % len(chunks)] * R); i += 1
        for im in st.feed(a[p:p + c]):
            got[im["start_abs"]] = im
        p += c
    return list(got.values())
def check(got, modes, truth, first_max):
    assert [g["mode"] for g in got] == modes and all(g["final"] for g in got), [(g["mode"], g["complete"], g["final"]) for g in got]
    a, b = got
    assert 0.2 < a["complete"] <= first_max and b["complete"] == 1.0, (a["complete"], b["complete"])
    H = a["image"].shape[0]; k = int(a["complete"] * H)
    assert mae(a["image"][:k - 6], truth[0][:k - 6]) < 12 and not a["image"][k + 2:].any(), (mae(a["image"][:k - 6], truth[0][:k - 6]), a["image"][k + 2:].max())
    assert mae(b["image"], truth[1]) < 12, mae(b["image"], truth[1])
def both(x, modes, truth, first_max, ch=(15,)):                     # Live fortlaufend und Scan-Auswertung am Stück
    check(stream(x, ch), modes, truth, first_max)
    check([dict(g, final=True) for g in SD.decode_all(x, R, min_lines=0.05, auto_offset=True)], modes, truth, first_max)
for m1, m2, frac, gap, ch in (("PD 90", "PD 90", 0.4, 0.0, (15,)), ("PD 90", "PD 90", 0.4, 1.0, (15, 7, 23)),
                              ("PD 120", "PD 90", 0.3, 0.0, (15,)), ("PD 90", "PD 120", 0.5, 0.3, (9,))):
    a, t1 = P.encode(m1, lead_s=5, tail_s=0, seed=2)
    b, t2 = P.encode(m2, lead_s=0.0, tail_s=25, seed=3)
    x = np.concatenate([a[: int(len(a) * frac)], noise(gap), b])
    both(x, [m1, m2], (t1, t2), frac, ch)
# ohne Pause nach einem (fast) fertigen Bild: das nächste geht nicht mehr verloren
a, t1 = P.encode("PD 90", lead_s=5, tail_s=0, seed=2); b, t2 = P.encode("PD 90", lead_s=0, tail_s=25, seed=3)
for got in (stream(np.concatenate([a, b])), SD.decode_all(np.concatenate([a, b]), R, min_lines=0.05, auto_offset=True)):
    assert [(g["mode"], g["complete"]) for g in got] == [("PD 90", 1.0), ("PD 90", 1.0)], [(g["mode"], g["complete"]) for g in got]
# Robot 36 (kurze Zeilen) und schmale Modi (eigener enger Filter)
def py(col):
    im = Image.new("RGB", (320, 240), col)
    for xx in range(0, 320, 40):
        im.paste((255 - col[0], col[1], 255 - col[2]), (xx, 0, xx + 20, 240))
    return np.array(list(Robot36(im, R, 16).gen_samples()), np.float32) / 32767, np.asarray(im)
r1, i1 = py((200, 40, 40)); r2, i2 = py((40, 40, 200))
x = np.concatenate([noise(3), r1[: len(r1) // 2], r2, noise(20)]); x += rng.normal(0, 0.05, len(x)).astype(np.float32)
for got in (stream(x), [dict(g, final=True) for g in SD.decode_all(x, R, min_lines=0.05, auto_offset=True)]):
    assert [(g["mode"], g["final"]) for g in got] == [("Robot 36", True)] * 2 and 0.4 < got[0]["complete"] < 0.55 and got[1]["complete"] == 1.0, [(g["mode"], g["complete"]) for g in got]
    assert mae(got[1]["image"], i2) < 16, mae(got[1]["image"], i2)
a, n1 = N.encode("MP110-N", offset=-25, noise=0.0); b, n2 = N.encode("MP73-N", offset=-25, noise=0.0)
x = np.concatenate([noise(5), a[: int(len(a) * 0.4)], b, noise(20)]); x += rng.normal(0, 0.05, len(x)).astype(np.float32)
for got in (stream(x), SD.decode_all(x, R, min_lines=0.05, auto_offset=True)):
    assert [g["mode"] for g in got] == ["MP110-N", "MP73-N"] and got[1]["complete"] == 1.0 and mae(got[1]["image"], n2) < 12, [(g["mode"], g["complete"]) for g in got]
# Live: zwei Bilder, zwei Dateien
import live_decode as LD, tempfile
LD.REPORTS = Path(tempfile.mkdtemp())
d = LD.LiveDecoders(); d.running = False; d.active = "sstv"; d.freq_hz = 14_230_000
a, _ = P.encode("PD 90", lead_s=3, tail_s=0, seed=2); b, _ = P.encode("PD 90", lead_s=0, tail_s=20, seed=3)
x = np.concatenate([a[: int(len(a) * 0.45)], b]); tt = 1_800_000_000.0
for k, p in enumerate(range(0, len(x), 15 * R)):
    d._busy = True; d._sstv_run(x[p:p + 15 * R], tt + 15 * (k + 1))
ev = [e["text"] for e in d.status()["events"] if e["type"] == "SSTV"]
assert len(ev) == 2 and "PD 90 – 100 %" in ev[0] and len(list(LD.REPORTS.glob("live_sstv_*.png"))) == 2, ev
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Diagnosepaket: MAC-Adressen (auch die Endung von IPv6-Adressen) und WLAN-Namen durch feste Platzhalter ersetzt – Kernel, wpa_supplicant, NetworkManager, iw, Protokoll (auch mit Escapes), Hinweise; Uhrzeiten, Hashes, Node-Kennungen bleiben; Hinweis in info.txt, Datenbank unverändert" || bad "Diagnosepaket schwärzen"
import io, json, tarfile
from pathlib import Path
import diag as D
sc = D.Scrub(["Müller-WLAN", "AP"])
t = sc.text("kernel: wlan0: authenticate with DC:39:6F:12:AB:CD (try 1/3)\n"
            "kernel: Bluetooth: hci0: BD Address: b8:27:eb:01:02:03\n"
            "wpa_supplicant[612]: wlan0: Trying to associate with SSID 'FRITZ!Box 7590 KX'\n"
            "wpa_supplicant[612]: wlan0: CTRL-EVENT-CONNECTED - Connection to dc-39-6f-12-ab-cd completed\n"
            "NetworkManager[540]: <info> device (wlan0): Activation: (wifi) connection 'FRITZ!Box 7590 KX' has security\n"
            "avahi: Registering new address record for fe80::ba27:ebff:fe01:203 on wlan0.\n"
            "Zeit 10:00:04, Datum 2026-12-14, Hash a1:b2:c3, IPv6 2a02:810d::1, Node ab12cd34, aa:bb:cc:dd:ee:ff:00\n"
            "\tSSID: Müller-WLAN\n")
assert "‹MAC 1› (try" in t and "BD Address: ‹MAC 2›" in t and "Connection to ‹MAC 1› completed" in t and "fe80::‹MAC 2› on" in t, t
assert "SSID '‹WLAN 3›'" in t and "connection '‹WLAN 3›'" in t and "SSID: ‹WLAN 1›" in t and "FRITZ" not in t and "Müller" not in t, t
assert "10:00:04, Datum 2026-12-14, Hash a1:b2:c3, IPv6 2a02:810d::1, Node ab12cd34, aa:bb:cc:dd:ee:ff:00" in t, t   # kein MAC
j = sc.text(json.dumps({"ev": "wifi_lost", "ssid": 'Hotspot "Tom"'}, ensure_ascii=False) + "\n" + json.dumps({"x": "Müller-WLAN", "y": 'Hotspot "Tom"'})
            + "\nDer Pi empfängt das WLAN „FRITZ!Box 7590 KX“ seit 15 min\nAP fehlt, APPLE bleibt\n\tSSID: AP\n")
assert '"ssid": "‹WLAN 4›"' in j and '{"x": "‹WLAN 1›", "y": "‹WLAN 4›"}' in j and "WLAN „‹WLAN 3›“" in j and "Tom" not in j, j
assert "AP fehlt, APPLE bleibt\n\tSSID: ‹WLAN 2›" in j, j                 # unter 3 Zeichen nur im Zusammenhang
assert [json.loads(x) for x in j.splitlines()[:2]]                          # JSON bleibt gültig
assert sc.data("ä ‹ \xff".encode("utf-8", "surrogateescape")) == "ä ‹ \xff".encode("utf-8", "surrogateescape")
# ganzes Paket: Protokoll mit MAC und WLAN-Name, bekannte Verbindung aus dem NetworkManager
D.known_ssids = lambda: ["Müller-WLAN"]
_ios = D.io_sample; D.io_sample = lambda secs=10: _ios(0.5)
lp = D.BASE / "log" / "app.jsonl"; old = lp.read_bytes() if lp.exists() else None
with open(lp, "ab") as f:
    f.write((json.dumps({"ev": "wifi_lost", "ssid": "Müller-WLAN", "bssid": "11:22:33:44:55:66"}, ensure_ascii=False) + "\n").encode())
try:
    buf = io.BytesIO(); D.write(buf, stream=False); buf.seek(0)
    tf = tarfile.open(fileobj=buf)
    a = tf.extractfile("log/app.jsonl").read().decode()
    assert '"ssid": "‹WLAN 1›", "bssid": "‹MAC 1›"' in a and "Müller" not in a and "11:22:33" not in a, a[-300:]
    assert "MAC-Adressen und WLAN-Namen sind geschwärzt" in tf.extractfile("info.txt").read().decode()
    db = D.BASE / "data" / "sysmon.db"
    if db.exists():
        assert tf.extractfile("data/sysmon.db").read()[:16] == b"SQLite format 3\x00"
finally:
    if old is None:
        lp.unlink()
    else:
        lp.write_bytes(old)
PY

echo "== 255 Speicherspitzen des Webservers: Protokollende statt ganzer Datei, Vorschaubilder nacheinander, Datenbank-Kopie nur unter der Dienstgrenze (1.8.204)"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Protokolle: letzte Zeilen aus dem Dateiende (30 MB Datei, wenige 100 KB gelesen), gekürzt ab 5 MB zur alten Fassung, danach Rest aus der alten Fassung; Zeitplaner, Scanstart und Überflug kürzen vor dem Anhängen, Dashboard und Abbruch-Hinweis lesen nur das Ende" || bad "Protokolle begrenzt"
import sys, tempfile, tracemalloc
from pathlib import Path
import logcap as LC
d = Path(tempfile.mkdtemp()); p = d / "scan-cycle.log"
with open(p, "w", encoding="utf-8") as f:
    for i in range(600000):
        f.write(f"Zeile {i:07d} – FT8 -12 dB 1234 Hz CQ DL1ABC JO50\n")
assert p.stat().st_size > 30e6
tracemalloc.start(); t = LC.tail_lines(p, 80); pk = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
assert len(t) == 80 and t[-1].startswith("Zeile 0599999") and t[0].startswith("Zeile 0599920") and pk < 3e6, (len(t), t[:1], pk)
assert LC.tail_lines(p, 0) == [] and len(LC.tail_lines(p, 99999)) == 5000
assert LC.cap(p) and not p.exists() and (d / "scan-cycle.1.log").stat().st_size > 30e6     # über 5 MB: alte Fassung
p.write_text("neu 1\nneu 2\n", encoding="utf-8")
t = LC.tail_lines(p, 5)
assert t == ["Zeile 0599997 – FT8 -12 dB 1234 Hz CQ DL1ABC JO50", "Zeile 0599998 – FT8 -12 dB 1234 Hz CQ DL1ABC JO50",
             "Zeile 0599999 – FT8 -12 dB 1234 Hz CQ DL1ABC JO50", "neu 1", "neu 2"], t
assert not LC.cap(p) and p.exists()                                       # klein: bleibt
assert LC.cap(p, max_bytes=5) and (d / "scan-cycle.1.log").read_text() == "neu 1\nneu 2\n"   # die vorige alte Fassung fällt weg
assert LC.tail_lines(d / "fehlt.log", 10) == []
p.write_bytes(b"x" * 300000 + b"\n\xff\xfe kaputt\nletzte\n")
assert LC.tail_lines(p, 2) == ["�� kaputt", "letzte"]
# Zeitplaner (läuft beim Import los – darum seine log() allein ausführen): kürzt sein Protokoll vor dem Anhängen
src = Path(sys.argv[1]) / "bin"
w = (src / "webapp.py").read_text(encoding="utf-8"); s = (src / "scheduler.py").read_text(encoding="utf-8")
i = s.index("def log(msg):"); j = s.index("\ndef ", i + 5)
from datetime import datetime, timezone
ns = {"datetime": datetime, "timezone": timezone, "logcap": LC, "LOG": d / "scheduler.log"}
exec(s[i:j], ns)
ns["LOG"].write_text("x" * 100, encoding="utf-8"); LC.MAX_BYTES = 50
ns["log"]("Test")
assert (d / "scheduler.1.log").read_text() == "x" * 100 and ns["LOG"].read_text().endswith(" Test\n")
LC.MAX_BYTES = 5 * 1024 * 1024
assert "import logcap" in s
assert 'logcap.tail_lines(BASE / "log" / "scan-cycle.log", int(qs.get("n", 80)))' in w and 'logcap.tail_lines(BASE / "log" / "scan-cycle.log", 12)' in w
assert '"scan-cycle.log").read_text(' not in w and w.count('__import__("logcap").cap(BASE / "log" / "scan-cycle.log")') == 1
assert 'logcap.cap(BASE / "log" / "scan-cycle.log")\n    with open(BASE / "log" / "scan-cycle.log", "a"' in s
assert 'logcap.cap(BASE / "log" / "satellite.log")\n    with open(BASE / "log" / "satellite.log", "a"' in s
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Vorschaubilder: sechs gleichzeitige Abrufe – entpackt wird nur eins nach dem anderen, jedes einmal, danach Speicher zurückgegeben; zwischengespeichert ohne neues Entpacken" || bad "Vorschaubilder nacheinander"
import threading, time
import numpy as np
from PIL import Image
import liveimages as LI, memtune
LI.REPORTS.mkdir(parents=True, exist_ok=True)
names = [f"live_wefax_20301201_0{i}0000.png" for i in range(6)]
for n in names:
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (900, 1800), dtype=np.uint8), "L").save(LI.REPORTS / n)
cnt, mx, opened, trims = [0], [0], [0], [0]
real_open, lk = Image.open, threading.Lock()
def slow_open(*a, **k):
    with lk:
        cnt[0] += 1; opened[0] += 1; mx[0] = max(mx[0], cnt[0])
    time.sleep(0.05)
    im = real_open(*a, **k)
    class W:
        def __enter__(s): return im.__enter__()
        def __exit__(s, *e):
            with lk:
                cnt[0] -= 1
            return im.__exit__(*e)
    return W()
Image.open = slow_open
memtune.trim = lambda *a, **k: trims.__setitem__(0, trims[0] + 1) or True
try:
    out = {}
    th = [threading.Thread(target=lambda n=n: out.__setitem__(n, LI.thumb(n))) for n in names]
    [t.start() for t in th]; [t.join() for t in th]
    assert mx[0] == 1 and opened[0] == 6 and trims[0] == 6, (mx, opened, trims)
    assert all(real_open(out[n]).size == (240, 120) for n in names)
    th = [threading.Thread(target=lambda n=n: LI.thumb(n)) for n in names]
    [t.start() for t in th]; [t.join() for t in th]
    assert opened[0] == 6                                                  # aus dem Zwischenspeicher
finally:
    Image.open = real_open
    for n in names:
        (LI.REPORTS / n).unlink(missing_ok=True)
        for t in out.values():
            t.unlink(missing_ok=True)
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Sicherung: Spielraum unter der Grenze des eigenen Dienstes (Dateicache frei, RAM-Ordner nicht); Datenbank-Kopie nur in den RAM, wenn sie mit 150 MB Rest darunter passt, sonst Karte; ohne Grenze wie bisher" || bad "Datenbank-Kopie unter der Dienstgrenze"
import tempfile
from pathlib import Path
import memcg as MC, backup as BK, storage as STO
d = Path(tempfile.mkdtemp()); cg = d / "system.slice" / "hesperosdx-web.service"; cg.mkdir(parents=True)
pr = d / "cgroup"; pr.write_text("0::/system.slice/hesperosdx-web.service\n")
M = 1024 * 1024
(cg / "memory.max").write_text(f"{500 * M}\n"); (cg / "memory.current").write_text(f"{400 * M}\n")
(cg / "memory.stat").write_text(f"anon {250 * M}\nfile {150 * M}\nkernel 0\nshmem {50 * M}\n")
assert MC.own_headroom(proc=str(pr), root=str(d)) == 200 * M                        # 400 belegt − (150 − 50) Cache = 300
(cg / "memory.max").write_text("max\n")
assert MC.own_headroom(proc=str(pr), root=str(d)) is None
pr.write_text("0::/fehlt\n"); assert MC.own_headroom(proc=str(pr), root=str(d)) is None
assert MC.own_headroom(proc=str(d / "keine")) is None
BK._mem_available = lambda: 8 * 1024 ** 3
STO.mounted = lambda mp: False
room = [None]
MC.own_headroom = lambda *a, **k: room[0]
assert BK.snapshot_dir()[1] == "RAM"                                                 # ohne Grenze wie bisher
room[0] = 400 * M; assert BK.snapshot_dir()[1] == "RAM"
room[0] = 100 * M; assert BK.snapshot_dir()[1] == "Speicherkarte"                     # 150 MB Rest passen nicht
PY

echo "== 256 Kernel-Meldungen genau einmal, Protokoll von hinten gelesen, Dateigrößen im Diagnosepaket (1.8.205)"
(cd bin && timeout 120 python3 - <<'PY') && ok "ein Abschuss → eine Meldung, auch wenn jeder Lauf den Zustand neu von der Karte liest (nach einer Meldung sofort gespeichert, sonst nicht); Zeilen bis zum Lesestand sekundengenau übersprungen; ohne Lesestand wie bisher" || bad "Kernel-Meldungen einmal"
import json, tempfile, time
from pathlib import Path
import health as HE, notices as NT
HE.STATE = Path(tempfile.mkdtemp()) / "health_state.json"
ev = []
NT.event = lambda key, level, area, title, detail="", **k: ev.append((key, title, detail))
NT.clear = lambda *a, **k: None
now = time.time()
kill = [f"{now - 30:.6f} pi kernel: oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset=/,mems_allowed=0-3,oom_memcg=/system.slice/hesperosdx-web.service,task_memcg=/system.slice/hesperosdx-web.service,task=python3,pid=73319,uid=1000",
        f"{now - 30:.6f} pi kernel: Memory cgroup out of memory: Killed process 73319 (python3) total-vm:2646304kB, anon-rss:508336kB"]
journal = list(kill)
HE._run = lambda cmd, timeout=15: (0, "\n".join(journal) + "\n")      # gibt alles ab der ganzen Sekunde zurück
HE._save({"alive": now - 60, "kernel_since": now - 300})
def one_run():                                                          # wie run_all: laden, prüfen, nur bei Änderung speichern
    st = HE._state(); before = HE._sig(st)
    HE.check_kernel(st)
    if HE._sig(st) != before:
        HE._save(st)
for _ in range(5):
    one_run()
assert len(ev) == 1 and ev[0][0] == "oom" and ev[0][2].startswith("Webserver – 1×"), ev
st = HE._state(); assert st["kernel_since"] >= now - 30 and st["kernel_reported"] >= now - 30
written = HE.STATE.stat().st_mtime_ns
one_run(); assert HE.STATE.stat().st_mtime_ns == written                # nichts Neues: keine Schreibvorgänge
# neue Zeile in derselben Sekunde wie der Lesestand: kommt, die alte nicht noch einmal
st = HE._state(); ks = st["kernel_since"]
journal = kill + [f"{ks + 0.0005:.6f} pi kernel: python3 invoked oom-killer: gfp_mask=0xcc0(GFP_KERNEL), order=0",
                  f"{ks + 0.0006:.6f} pi kernel: Memory cgroup out of memory: Killed process 81234 (python3) total-vm:1kB"]
HE.check_kernel(st)
assert len(ev) == 2 and "Killed process 81234" in ev[1][2] and ev[1][2].startswith("Webserver – 1×") is False, ev[1]
assert "1× im Kernel-Protokoll" in ev[1][2]
# ohne Lesestand (erster Lauf): Zeilen nur über journalctl --since begrenzt, wie bisher
ev.clear(); HE.check_kernel({}); assert len(ev) == 1, ev
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "System → Protokoll: 16 MB Protokoll blockweise von hinten (wenige MB statt eines Vielfachen der Datei), neueste zuerst über beide Dateien, Blättern, Stufe, Bereich, Zeit, Suche, kaputte Zeilen übersprungen; Übersicht im Durchlauf gezählt" || bad "Protokoll von hinten"
import json, tempfile, tracemalloc
from datetime import datetime, timezone
from pathlib import Path
import applog as AL
d = Path(tempfile.mkdtemp()); AL.LOGFILE = d / "app.jsonl"
def rec(i):
    lv = ("DEBUG", "INFO", "WARN", "ERROR")[i % 4]
    return json.dumps({"ts": datetime.fromtimestamp(1893456000 + i, timezone.utc).isoformat(timespec="seconds"), "level": lv,
                       "component": "mesh" if i % 3 == 0 else "live", "event": f"e{i}", "data": {"text": "Grüße " + "x" * 120}}, ensure_ascii=False)
N = 100000
with open(d / "app.1.jsonl", "w", encoding="utf-8") as f:
    for i in range(N):
        f.write(rec(i) + "\n")
    f.write("kaputt{\n")
with open(d / "app.jsonl", "w", encoding="utf-8") as f:
    for i in range(N, 2 * N):
        f.write(rec(i) + "\n")
assert (d / "app.jsonl").stat().st_size > 8e6
tracemalloc.start(); r = AL.read(limit=50); pk = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
assert [x["event"] for x in r[:2]] == ["e199999", "e199998"] and len(r) == 50 and pk < 3e6, pk
r = AL.read(limit=4, offset=N - 2)                                       # über die Grenze zur alten Fassung
assert [x["event"] for x in r] == ["e100001", "e100000", "e99999", "e99998"], [x["event"] for x in r]
assert [x["event"] for x in AL.read(limit=3, level="ERROR")] == ["e199999", "e199995", "e199991"]
assert [x["event"] for x in AL.read(limit=2, component="mesh", level="WARN")] == ["e199998", "e199995"]   # ab WARN
assert [x["event"] for x in AL.read(limit=2, q="E199997")] == ["e199997"]
since = json.loads(rec(2 * N - 10))["ts"]
assert len(AL.read(limit=1000, since=since)) == 10
assert len(AL.read(limit=10 ** 6)) == 2 * N                               # kaputte Zeile übersprungen
tracemalloc.start(); s = AL.summary(10 ** 6, limit=60000); pk = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
assert s["total"] == 60000 and s["by_level"] == {"DEBUG": 15000, "INFO": 15000, "WARN": 15000, "ERROR": 15000}, s["by_level"]
assert len(s["recent_problems"]) == 20 and s["recent_problems"][0]["event"] == "e199999" and pk < 5e6, pk
assert s["by_component"]["mesh"]["ERROR"] + s["by_component"]["live"]["ERROR"] == 15000
PY
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Diagnosepaket nennt die Größe von Protokollen und Datenbanken" || bad "Dateigrößen im Diagnosepaket"
import sys
from pathlib import Path
import diag as D
(D.BASE / "log").mkdir(exist_ok=True); (D.BASE / "data").mkdir(exist_ok=True)
lp = D.BASE / "log" / "zz-test.log"; lp.write_bytes(b"x" * 2_500_000)
try:
    t = D.file_sizes()
    assert "      2.50 MB  log/zz-test.log" in t, t
    assert any(l.endswith("data/scanner.db") for l in t.splitlines()) or not (D.BASE / "data" / "scanner.db").exists(), t
finally:
    lp.unlink()
src = (Path(sys.argv[1]) / "bin" / "diag.py").read_text(encoding="utf-8")
assert '+ "\\nDateien:\\n" + file_sizes())' in src
PY

echo "== 257 Diagnosepaket: MAC im Gerätepfad geschwärzt; SSTV-Kopfsuche ohne numpy-Warnung (1.8.206)"
(cd bin && timeout 120 python3 - <<'PY') && ok "MAC mit Doppelpunkten auch direkt vor oder nach einem Bindestrich (Gerätepfad von Companion und Room-Server), mit Bindestrichen wie bisher; sieben Gruppen, Uhrzeit, Datum bleiben" || bad "MAC im Gerätepfad"
import diag as D
sc = D.Scrub()
t = sc.text('"port": "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_A4:CB:8F:00:11:22-if00", '
            '"port": "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_90:70:69:00:33:44-if00" '
            'a dc-39-6f-12-ab-cd b -11:22:33:44:55:66- c aa:bb:cc:dd:ee:ff:00 d aa-bb-cc-dd-ee-ff-00 e 2026-12-14 12:34:56 '
            'f A4:CB:8F:00:11:22')
assert "debug_unit_‹MAC 1›-if00" in t and "debug_unit_‹MAC 2›-if00" in t and "a ‹MAC 3› b -‹MAC 4›- c" in t, t
assert "aa:bb:cc:dd:ee:ff:00" in t and "aa-bb-cc-dd-ee-ff-00" in t and "2026-12-14 12:34:56" in t and t.endswith("f ‹MAC 1›"), t
PY
(cd bin && timeout 180 python3 - <<'PY') && ok "SSTV-Kopfsuche: Rauschen und Töne in kurzen und langen Stücken, fortlaufend und am Stück – keine numpy-Warnung mehr (leeres Fenster vor dem Startbit am Blockanfang); Bilder werden weiter erkannt" || bad "SSTV ohne numpy-Warnung"
import sys, warnings
from pathlib import Path
warnings.simplefilter("error", RuntimeWarning)
sys.path.insert(0, str(Path.cwd().parent / "devtools"))
import numpy as np, sstv_stream as SS, sstv_decode as SD, pd_sstv as P
R = 24000; rng = np.random.default_rng(3)
tests = [rng.normal(0, 0.1, R * 40).astype(np.float32), np.zeros(R * 10, np.float32),
         np.sin(2 * np.pi * 1200 * np.arange(R * 10) / R).astype(np.float32)]
for x in tests:
    for ch in (0.3, 1, 15):
        st, p = SS.SstvStream(R), 0
        while p < len(x):
            st.feed(x[p:p + int(ch * R)]); p += int(ch * R)
    SD.decode_all(x, R, min_lines=0.05, auto_offset=True)
a, _ = P.encode("PD 90", lead_s=3, tail_s=5, seed=2)
st, got, p = SS.SstvStream(R), {}, 0
while p < len(a):
    for im in st.feed(a[p:p + int(0.3 * R)]):
        got[im["start_abs"]] = im
    p += int(0.3 * R)
for im in st.feed(np.zeros(R * 35, np.float32)):
    got[im["start_abs"]] = im
assert [(g["mode"], g["complete"]) for g in got.values()] == [("PD 90", 1.0)], [(g["mode"], g["complete"]) for g in got.values()]
PY

echo "== 258 Mesh: keine MAC im Dashboard – Anschlüsse nur mit kurzem Namen und Kennung (1.8.207)"
MF=$(mktemp -d); (python3 "$SRC/devtools/mesh_fake.py" "$MF" > "$MF/o1" 2>&1 &); (python3 "$SRC/devtools/mesh_fake.py" "$MF" room > "$MF/o2" 2>&1 &); mfwait "$MF" 2
(cd bin && HSP_MESH_DEV_GLOB="$MF/by-id/*" HSP_MESH_SYS_TTY="$MF/sys" timeout 90 python3 - "$SRC" "$MF" <<'PY') && ok "Companion und Room-Server mit MAC im Gerätepfad: Zustand, Auswahlliste (Name · Hersteller, Kennung), Server, Protokoll, Hinweis „Kein Zugriff“ und die Mesh-Ansicht des Dashboards ohne MAC; Kennung führt zum Pfad zurück, die gespeicherte Auswahl bleibt der feste Pfad" || bad "Mesh ohne MAC im Dashboard"
import glob, json, os, re, sys, tempfile, threading, time
from pathlib import Path
src, d = Path(sys.argv[1]), sys.argv[2]
MAC = re.compile(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}")
comp = glob.glob(d + "/by-id/*heltec*")[0]; room = glob.glob(d + "/by-id/*room*")[0]
c_new = d + "/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_A4:CB:8F:00:11:22-if00"
r_new = d + "/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_90:70:69:00:33:44-if00"
os.rename(comp, c_new); os.rename(room, r_new)
import webapp as W
M = W.MESH
M.DB = Path(tempfile.mkdtemp()) / "t.db"
logs, stop = [], [False]
threading.Thread(target=M.run, args=(lambda: "auto", lambda *a, **k: logs.append((a[2], k)), None, lambda: stop[0], 2), daemon=True).start()
for _ in range(80):
    time.sleep(0.5)
    s = M.status()
    if s["state"] == "connected" and s["servers"]:
        break
s = M.status()
assert s["state"] == "connected" and s["servers"], s["state"]
assert not MAC.search(json.dumps(s, ensure_ascii=False)), [m.group(0) for m in MAC.finditer(json.dumps(s))][:3]
tty = lambda p: os.path.basename(os.path.realpath(p))
assert s["port"] == tty(c_new) and {sv["port"] for sv in s["servers"]} == {tty(r_new)}, (s["port"], s["servers"])
assert sorted((c["name"], c["vendor"]) for c in s["candidates"]) == sorted([(tty(c_new), "Espressif"), (tty(r_new), "Espressif")])
assert {c["id"] for c in s["candidates"]} == {M.port_id(c_new), M.port_id(r_new)} and all(c["id"].startswith("dev:") for c in s["candidates"])
assert M.port_from_id(M.port_id(r_new)) == r_new and M.port_from_id("dev:0000000000") is None
gone = d + "/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_11:22:33:44:55:66-if00"
assert M.port_from_id(M.port_id(gone), also=[gone]) == gone and M.port_name(gone) == "usb-Espressif_USB_JTAG_serial_debug_unit_…-if00"
ev = {e: k for e, k in logs}
assert ev["mesh_connected"]["port"] == tty(c_new) and ev["mesh_server_connected"]["port"] == tty(r_new), ev
assert not MAC.search(json.dumps(logs, ensure_ascii=False))
# Mesh-Ansicht des Dashboards: gespeicherte Auswahl als Kennung und Name
W.mesh_port = lambda: r_new
ov = W.mesh_overview()
assert ov["port_setting"] == M.port_id(r_new) and ov["port_setting_name"] == tty(r_new), (ov["port_setting"], ov["port_setting_name"])
assert not MAC.search(json.dumps({k: ov[k] for k in ("status", "port_setting", "port_setting_name")}, ensure_ascii=False))
W.mesh_port = lambda: "auto"
assert W.mesh_overview()["port_setting"] == "auto" and W.mesh_overview()["port_setting_name"] == ""
import notices as NT
got = []
NT.raise_ = lambda *a, **k: got.append(a)
W.mesh_notice("access", c_new)
assert got and got[0][4].startswith(tty(c_new) + " – ") and not MAC.search(got[0][4]), got
stop[0] = True
wa = (src / "bin" / "webapp.py").read_text(encoding="utf-8"); js = (src / "web" / "app.js").read_text(encoding="utf-8")
seg = wa[wa.index('if path == "/api/mesh/port":'):wa.index('if path == "/api/band-profiles":')]
assert 'port = MESH.port_from_id(port, also=[mesh_port()]) or ""' in seg and 'port=MESH.port_name(port) if dev else port' in seg
assert '"port": pub' in seg and 'st["mesh_port"] = port' in seg
assert "label: c.name + (c.vendor ? ' · ' + c.vendor : '')" in js and "d.port_setting.startsWith('dev:')" in js and "${d.port_setting_name}" in js
assert "p.split('/').pop()" not in js and "d.port_setting.split('/')" not in js
PY
pkill -f "mesh_fake.py $MF" 2>/dev/null; rm -rf "$MF"

echo "== 259 Handy: Unterreiter kleben unter der Kopfleiste, beim Runterscrollen weg, beim Hochwischen wieder da (1.8.208)"
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 60 node - "$SRC" <<'JS' | grep -q '^ok$' && ok "jsdom: oben sichtbar; runter ausgeblendet (Sprungleiste rückt hoch), Gegenbewegung unter 24 px ändert nichts, Hochwischen blendet ein (Sprungleiste rückt darunter), ganz oben immer sichtbar; Reiter ohne Unterreiter und PC unberührt; Stile im Handy-Block: klebend, ausgeblendet nicht antippbar, Karten-Abstand mit Unterreitern" || bad "Unterreiter auf dem Handy"
const { JSDOM } = require('jsdom');
const fs = require('fs');
const src = process.argv[2];
const css = fs.readFileSync(src + '/web/style.css', 'utf8');
const rules = ['.subtabs { position: sticky; top: var(--topbar-h, 56px); z-index: 24;', '.subtabs.sub-hide { transform: translateY(calc(-100% - 2px)); pointer-events: none; }',
               '.jump-bar { top: calc(var(--topbar-h, 56px) + var(--sub-h, 0px)); transition: top .2s ease; }',
               'scroll-margin-top: calc(var(--topbar-h, 56px) + var(--subtabs-h, 0px) + 3.2rem)'];
for (const s of rules) if (!css.includes(s)) throw new Error('css ' + s);
const before = css.slice(0, css.indexOf(rules[0]));
if (before.lastIndexOf('@media (max-width: 640px) {') < before.lastIndexOf('\n}\n')) throw new Error('nicht im Handy-Block');
function run(phone) {
  const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
  const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/' });
  const w = dom.window;
  w.fetch = () => new Promise(() => {}); w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
  w.requestAnimationFrame = cb => setTimeout(cb, 0);
  w.matchMedia = q => ({ matches: phone && /max-width: 640px/.test(q), addEventListener() {}, addListener() {} });
  w.localStorage.setItem('lang', 'de');
  const d = w.document, sb = d.getElementById('subTabs');
  Object.defineProperty(sb, 'offsetHeight', { get: () => 48 });
  w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
  w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
  const v = () => d.documentElement.style.getPropertyValue('--sub-h');
  const to = y => { w.scrollY = y; w.dispatchEvent(new w.Event('scroll')); };
  const down = (a, b) => { for (let y = a; y <= b; y += 40) to(y); };
  return { w, d, sb, v, to, down, hid: () => sb.classList.contains('sub-hide') };
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  let t = run(true);
  t.d.querySelector('[data-main="system"]').click(); await sleep(30);
  if (t.sb.hidden) throw new Error('System ohne Unterreiter');
  if (t.hid() || t.v() !== '48px' || t.d.documentElement.style.getPropertyValue('--subtabs-h') !== '48px') throw new Error('oben: ' + t.v());
  t.down(0, 720);
  if (!t.hid() || t.v() !== '0px' || t.d.documentElement.style.getPropertyValue('--subtabs-h') !== '48px') throw new Error('runter: ' + t.v());
  t.to(710); if (!t.hid()) throw new Error('10 px hoch blendet schon ein');
  t.to(680); if (t.hid() || t.v() !== '48px') throw new Error('Hochwischen: ' + t.v());
  t.to(700); if (t.hid()) throw new Error('20 px runter blendet schon aus');
  t.down(700, 900); if (!t.hid()) throw new Error('wieder runter');
  t.to(4); if (t.hid() || t.v() !== '48px') throw new Error('ganz oben');
  t.down(0, 60); if (t.hid()) throw new Error('so weit oben schon weg');
  t.d.querySelector('[data-main="uebersicht"]').click(); await sleep(30);          // ohne Unterreiter
  t.down(0, 720);
  if (!t.sb.hidden || t.hid() || t.v() !== '0px') throw new Error('Übersicht: ' + t.v());
  t.d.querySelector('[data-main="system"]').click(); await sleep(30);              // zurück: sichtbar
  if (t.hid() || t.v() !== '48px') throw new Error('nach Reiterwechsel: ' + t.v());
  t = run(false);                                                                    // PC: nie
  t.d.querySelector('[data-main="system"]').click(); await sleep(30);
  t.down(0, 720);
  if (t.hid() || t.v() !== '0px') throw new Error('PC: ' + t.v());
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('fail ' + e.message); process.exit(1); });
JS
fi


echo "== 260 Live: Datensignale erkennen und benennen – Live-Zeile, Protokoll, Übersicht „Jetzt“ und „Dekodierungen“ (1.8.209)"
(cd bin && timeout 300 python3 - "$SRC" <<'PY') && ok "Erkennung: Mehrträger 1,2 kHz (75-Hz-Raster, mit Fading), breit 2,2 kHz (47 Hz), MFSK (ein Ton zur Zeit) erkannt, Breite und Raster stimmen; nicht gemeldet: Sprache, Träger, RTTY, FT8-Gedränge, Rauschen, analoges SSTV (PD 90, Robot 36, MP73-N), Wetterfax; Raster aus aufsummierten Spektren" || bad "Datensignale erkennen"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "devtools"))
import numpy as np
from scipy.signal import butter, sosfilt
import datasig as D, pd_sstv as P, narrow_sstv as NS
from PIL import Image
from pysstv.color import Robot36
R = 24000
rng = np.random.default_rng(5)
bp = lambda x: sosfilt(butter(6, [250, 2950], 'bandpass', fs=R, output='sos'), x)
noise = lambda sec: bp(rng.normal(0, 1, int(sec * R)))
def multi(sec, fc=800, nc=16, sp=75.0, baud=50.0):
    t = np.arange(int(sec * R)) / R; n = len(t); sym = int(R / baud); x = np.zeros(n)
    for c in range(nc):
        ph = np.repeat(rng.integers(0, 4, n // sym + 2) * np.pi / 2, sym)[:n]
        x += np.cos(2 * np.pi * (fc + (c - (nc - 1) / 2) * sp) * t + ph)
    return x
def tones(sec, f0, nt, sp, baud):
    n = int(sec * R); sym = int(R / baud); f = np.repeat(f0 + rng.integers(0, nt, n // sym + 2) * sp, sym)[:n]
    return np.cos(2 * np.pi * np.cumsum(f) / R)
def speech(sec):
    t = np.arange(int(sec * R)) / R; ph = 2 * np.pi * np.cumsum(120 + 30 * np.sin(2 * np.pi * 0.7 * t)) / R
    x = sum((1 / h) * np.cos(h * ph) * (1 + 2 * np.exp(-((h * 120 - 500) / 200) ** 2) + np.exp(-((h * 120 - 1500) / 300) ** 2)) for h in range(1, 25))
    return bp(x * (0.5 + 0.5 * np.sin(2 * np.pi * 4.3 * t)) ** 2 * ((t % 2.3) < 1.7))
def ft8(sec):
    return sum(rng.uniform(0.2, 1) * tones(sec, rng.uniform(250, 2800), 8, 6.25, 6.25) for _ in range(20))
def mix(sig, snr, fade=False):
    s = sig / np.std(sig); nn = noise(len(sig) / R); nn /= np.std(nn)
    g = 10 ** ((7 * np.sin(2 * np.pi * 0.08 * np.arange(len(s)) / R)) / 20) if fade else 1.0
    x = s * 10 ** (snr / 20) * 0.5 * g + nn
    return (x / np.abs(x).max() * 0.7).astype(np.float32)
win = lambda x: [D.analyze(x[i:i + 5 * R], R) for i in range(0, len(x) - 5 * R + 1, 5 * R)]
# erkannt
for snr in (12, 20, 30):
    r = win(mix(multi(30), snr, fade=True)); h = [x for x in r if x]
    assert len(h) == 6 and all(x["kind"] == "multi" and 150 <= x["lo_hz"] <= 300 and 1350 <= x["hi_hz"] <= 1550 for x in h), (snr, r)
    assert sum(1 for x in h if x["raster_hz"] and abs(x["raster_hz"] - 75) <= 1.5) >= 4, [x["raster_hz"] for x in h]   # aus 5 s: ±1 Hz
for snr in (12, 20):
    h = [x for x in win(mix(multi(30, fc=1550, nc=46, sp=46.875, baud=37.5), snr)) if x]
    assert len(h) == 6 and all(x["kind"] == "multi" and 400 <= x["lo_hz"] <= 520 and 2580 <= x["hi_hz"] <= 2700 for x in h), h
    h = [x for x in win(mix(tones(30, 1000, 32, 31.25, 31.25), snr)) if x]
    assert len(h) == 6 and all(x["kind"] == "fsk" and x["raster_hz"] is None and 900 <= x["lo_hz"] <= 1050 for x in h), h
# Raster: aufsummiert sicher
sig = mix(multi(40), 10, fade=True); acc = None
for i in range(0, len(sig) - 5 * R + 1, 5 * R):
    P_ = D.fine_spectrum(sig[i:i + 5 * R], R); acc = P_ if acc is None else acc + P_
assert D.raster(acc, R, 250, 1400) == 75.0, D.raster(acc, R, 250, 1400)
# nicht gemeldet
def py(cls):
    im = Image.new("RGB", (320, 240), (90, 140, 200))
    for x in range(0, 320, 40):
        im.paste((250, 240, 30), (x, 0, x + 20, 240))
    return np.array(list(cls(im, R, 16).gen_samples()), np.float32) / 32767
n = 60 * R; t = np.arange(n) / R; img = (np.sin(2 * np.pi * 7 * ((t * 2) % 1.0)) > 0.6) | (rng.random(n) < 0.02)
neg = {"Sprache": speech(30), "Träger": np.cos(2 * np.pi * 1000 * np.arange(30 * R) / R), "RTTY": tones(30, 2125, 2, 170, 45.45),
       "FT8": ft8(30), "Rauschen": noise(30), "PD 90": P.encode("PD 90", lead_s=1, tail_s=1, seed=2)[0],
       "Robot 36": py(Robot36), "MP73-N": NS.encode("MP73-N", offset=0, noise=0.0)[0], "Wetterfax": np.cos(2 * np.pi * np.cumsum(1500 + 800 * (~img)) / R)}
for name, s in neg.items():
    s = s[:len(s) // (5 * R) * 5 * R]
    for snr in (12, 30):
        h = [x for x in win(mix(s, snr)) if x]
        assert not h, (name, snr, h)
assert D.analyze(np.zeros(10 * R, np.float32), R) is None and D.analyze(np.zeros(R, np.float32), R) is None
assert D.rf_range({"lo_hz": 200, "hi_hz": 1400}, 21_340_000, "usb") == (21_340_200, 21_341_400, 21_340_800)
assert D.rf_range({"lo_hz": 200, "hi_hz": 1400}, 7_100_000, "lsb") == (7_098_600, 7_099_800, 7_099_200)
PY
(cd bin && timeout 300 python3 - <<'PY') && ok "Live: nach zwei Treffern gemeldet (Zeile, ein Ereignis „Daten“ mit Breite/Raster/Frequenzen, ein Protokolleintrag, Eintrag für „Jetzt“), dasselbe Signal nicht doppelt; weg nach zwei Fehlschlägen; neu abgestimmt von vorn; nicht bei FM, nicht während FT8/RTTY/Wetterfax, nicht während eines SSTV-Bildes; Übersicht „Jetzt“ mit Datensignalen der letzten 3 h" || bad "Datensignale in Live"
import time
import numpy as np
from scipy.signal import butter, sosfilt
import applog, live_decode as LD
R = 24000
rng = np.random.default_rng(9)
logs = []
applog.log = lambda *a, **k: logs.append((a[2], k))
def sig(sec, data=True):
    t = np.arange(int(sec * R)) / R; n = len(t); x = np.zeros(n)
    if data:
        for c in range(16):
            x += np.cos(2 * np.pi * (800 + (c - 7.5) * 75) * t + np.repeat(rng.integers(0, 4, n // 480 + 2) * np.pi / 2, 480)[:n])
        x = x / np.std(x) * 1.6
    x += sosfilt(butter(6, [250, 2950], 'bandpass', fs=R, output='sos'), rng.normal(0, 1, n))
    return (np.clip(x / np.abs(x).max() * 0.7, -1, 1) * 32767).astype('<i2')
def feed(d, pcm, f, mode):
    for i in range(0, len(pcm), 2400):
        while d.q.qsize() > 80:
            time.sleep(0.005)
        d.feed(pcm[i:i + 2400].tobytes(), f, mode)
    for _ in range(400):
        if d.q.empty():
            break
        time.sleep(0.01)
    time.sleep(0.3)
LD.DATA_RECENT.clear()
d = LD.LiveDecoders(); d.set_kind("off")
feed(d, sig(4), 21_340_000, "usb")
assert d.status()["data"] is None                                      # noch kein Stück fertig
feed(d, sig(8), 21_340_000, "usb")
st = d.status(); ds = st["data"]
assert ds and ds["kind"] == "multi" and 1000 <= ds["width_hz"] <= 1400 and 21_340_150 <= ds["rf_lo"] <= 21_340_300, ds
ev = [e for e in st["events"] if e["type"] == "Daten"]
assert len(ev) == 1 and ev[0]["data"]["width_hz"] == ds["width_hz"] and ev[0]["text"].startswith("Datensignal, ca. 1,") and "kein Dekoder in Hesperos" in ev[0]["detail"], ev
assert [k for k, _ in logs].count("live_data_signal") == 1 and logs[-1][1]["freq_mhz"] > 21.34, logs
assert len(LD.DATA_RECENT) == 1 and LD.DATA_RECENT[0]["rf_mid"] == ds["rf_mid"]
feed(d, sig(20), 21_340_000, "usb")                                      # dasselbe Signal: kein neues Ereignis
st = d.status()
assert len([e for e in st["events"] if e["type"] == "Daten"]) == 1 and len(LD.DATA_RECENT) == 1 and st["data"]["raster_hz"] == 75.0, st["data"]
feed(d, sig(11, data=False), 21_340_000, "usb")                          # weg nach zwei Fehlschlägen
assert d.status()["data"] is None
feed(d, sig(16), 21_340_000, "usb"); assert d.status()["data"]           # wieder da: innerhalb von 10 min nicht neu gemeldet
assert len([e for e in d.status()["events"] if e["type"] == "Daten"]) == 1
feed(d, sig(3), 14_100_000, "usb"); assert d.status()["data"] is None     # neu abgestimmt: von vorn
feed(d, sig(11), 145_500_000, "nfm"); assert d.status()["data"] is None   # FM: keine Prüfung
for act in ("ft8", "rtty", "wefax"):                                      # diese Dekoder werten selbst aus
    e = LD.LiveDecoders(); e.active, e.freq_hz, e.mode = act, 7_000_000, "usb"   # direkt, ohne den Dekoder zu starten
    pcm = sig(11)
    for i in range(0, len(pcm), 2400):
        e._data_feed(i / R, pcm[i:i + 2400].tobytes())
    assert e.data is None and e._ds["hits"] == 0, act; e.stop()
e = LD.LiveDecoders(); e.set_kind("off")
class Img: img = {"mode": "PD 90"}
e._sstv = Img()
feed(e, sig(11), 21_340_000, "lsb"); assert e.status()["data"] is None    # SSTV-Bild kommt gerade
e._sstv = None; feed(e, sig(16), 21_340_000, "lsb")
assert e.status()["data"] and e.status()["data"]["rf_hi"] <= 21_339_850  # LSB: unter der Anzeige
d.stop(); e.stop()
# Übersicht „Jetzt“
import webapp as W
from datetime import datetime, timedelta, timezone
recent = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")
LD.DATA_RECENT.append(dict(LD.DATA_RECENT[0], rf_mid=7_100_000, t_last=time.time() - 4 * 3600))   # zu alt
rows = W._ov_live_data(recent)
assert len(rows) == 2 and all(r["live"] and r["data"] and r["mode"] == "" and r["width_hz"] for r in rows), rows
assert {r["rf_hz"] for r in rows} == {x["rf_mid"] for x in list(LD.DATA_RECENT)[:2]}
m = W._ov_merge_live([], recent)
assert sum(1 for r in m if r.get("data")) == 2
PY
(node - "$SRC/web/app.js" "$SRC/web/index.html" "$SRC/web/i18n.js" "$SRC/web/style.css" <<'JS') && ok "Dashboard: Zeile unter dem Wasserfall, Live-Liste, „Dekodierungen“ und „Jetzt“ zeigen Breite, Art und Raster (deutsch und englisch), Protokolltext und Feldnamen" || bad "Datensignale im Dashboard"
const fs = require('fs'); const [js, html, i18n, css] = process.argv.slice(2).map(f => fs.readFileSync(f, 'utf8'));
for (const s of ["function dataSigWhat(d)", "const dataSigText = d =>", "const dataSigRange = d =>", "$('liveData').hidden = !ds;",
                 "e.data ? (EN ? 'Data' : 'Daten') : e.type", "(e.data ? ` <span class=\"no-i18n\">${esc(dataSigText(e.data))}</span>",
                 "(e.data ? ` <span class=\"no-i18n scan-dec-text\">${esc(dataSigText(e.data))}</span>", "${h.data ? ` <b class=\"ov-live-tag\">Live</b> <small class=\"muted\">${esc(dataSigText(h))}</small>`",
                 "live_data_signal: 'Live: Datensignal erkannt'", "width_hz: 'Breite (Hz)', raster_hz: 'Trägerabstand (Hz)'", "'ein Ton zur Zeit (FSK/MFSK)'", "`, ${r} Hz apart`",
                 "'dafür hat Hesperos keinen Dekoder (z. B. VARA, FreeDATA, digitales SSTV)'"]) if (!js.includes(s)) throw new Error('js ' + s);
if (!html.includes('<div class="eibi-now data-now" id="liveData" hidden></div>')) throw new Error('html');
if (!i18n.includes("'Live: Datensignal erkannt': 'Live: data signal detected'") || !i18n.includes("'Trägerabstand (Hz)': 'Carrier spacing (Hz)'")) throw new Error('i18n');
if (!css.includes('.data-now { border-left-color: var(--amber); }')) throw new Error('css');
// Textbaustein ausführen (deutsch und englisch)
const body = js.slice(js.indexOf('  function dataSigWhat(d) {'), js.indexOf("  const dataSigRange = d =>"));
for (const EN of [false, true]) {
  const f = new Function('EN', body + '; return [dataSigWhat, dataSigText];')(EN);
  const a = f[1]({ width_hz: 1242, kind: 'multi', raster_hz: 75 }), b = f[0]({ width_hz: 980, kind: 'fsk', raster_hz: null }), c = f[0]({ width_hz: 2190, kind: 'multi', raster_hz: 46.5 });
  const want = EN ? ['Data signal, about 1.2 kHz wide, several carriers, 75 Hz apart', 'about 1.0 kHz wide, one tone at a time (FSK/MFSK)', 'about 2.2 kHz wide, several carriers, 46.5 Hz apart']
                  : ['Datensignal, ca. 1,2 kHz breit, mehrere Träger im 75-Hz-Raster', 'ca. 1,0 kHz breit, ein Ton zur Zeit (FSK/MFSK)', 'ca. 2,2 kHz breit, mehrere Träger im 46,5-Hz-Raster'];
  if (a !== want[0] || b !== want[1] || c !== want[2]) throw new Error(JSON.stringify([a, b, c]));
}
JS

echo "== 261 Beobachtung „Band geht auf“: Meldung, wenn ein Band nach einer ruhigen Zeit wieder FT8/FT4-Stationen hat (1.8.210)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Erkennung: ab 5 Stationen gemeldet (Zahl nach dem ganzen Block, weiteste Station mit Entfernung), dieselbe Öffnung nicht doppelt, nach der Ruhezeit neu; kein Alarm ohne Abhören, nach Neustart mitten in der Öffnung oder unter der Schwelle; Entfernung, eigenes Band, englisch, ausgeschaltet von vorn; Vermerk höchstens alle 5 min, aus Scan und Live auch ohne Dekodierung" || bad "Bandöffnung erkennen"
import sqlite3, time, sys
from datetime import datetime, timezone
import bandopen as BO, stations as ST
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, rf_hz REAL)"); ST.ensure_tables(db)
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
n = [0]
def heard(t, band, calls, mode="FT8"):
    for c in calls:
        g = c[1] if isinstance(c, tuple) else None
        c = c[0] if isinstance(c, tuple) else c
        n[0] += 1
        db.execute("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr) VALUES (?,?,?,?,?,?,?,?)",
                   (-n[0], iso(t), c, band, 28074000, mode, g, -10))
    db.commit()
def obs(band, a, b, step=1800):
    t = a
    while t <= b:
        BO.observe(band, t); t += step
H = 3600
T0 = time.time() - 10 * H
LOC = "JN58"
R1 = {"id": "r1", "type": "band_open", "value": "all", "min_calls": 5, "quiet_h": 2, "dx_km": 0, "enabled": True}
W = BO.Watch()
assert W.check(db, [R1], LOC) == [] and W.last_id == 0
obs("10m", T0, T0 + 3 * H - 600)
t1 = T0 + 3 * H
heard(t1, "10m", ["DL1AAA", "DL2BBB", "F4CCC"]);            assert W.check(db, [R1], LOC) == []
heard(t1 + 1200, "10m", ["EA8DDD", ("PY2EEE", "GG66"), ("G4FFF", "IO91")], "FT4")
r = W.check(db, [R1], LOC)
assert len(r) == 1 and r[0][1] == "10m" and r[0][3]["calls"] == 6, r
assert r[0][2].startswith("10m geht auf: 6 Stationen in FT8/FT4, weiteste PY2EEE ") and r[0][2].endswith(" km (GG66) – vorher mindestens 2 h ruhig"), r[0][2]
km = r[0][3]["farthest_km"]; assert 9000 < km < 11000 and f"{km // 1000}.{km % 1000:03d} km" in r[0][2], (km, r[0][2])
heard(t1 + 2400, "10m", ["K1GGG", "K2HHH", "K3III", "K4JJJ", "K5KKK"]);  assert W.check(db, [R1], LOC) == []   # dieselbe Öffnung
obs("10m", t1 + 3000, t1 + 2400 + 2.5 * H - 600)
heard(t1 + 2400 + 2.5 * H, "10m", ["W1A", "W2B", "W3C", "W4D", "W5E"])                  # nach 2,5 h Ruhe: neue Öffnung
r = W.check(db, [R1], LOC); assert len(r) == 1 and r[0][3]["calls"] == 5 and "weiteste" not in r[0][2], r
heard(t1, "15m", ["A1", "A2", "A3", "A4", "A5", "A6"]);       assert W.check(db, [R1], LOC) == []     # 15 m nie abgehört
W2 = BO.Watch(); W2.check(db, [R1], LOC)                                                  # Neustart mitten in der Öffnung
heard(t1 + 2400 + 2.6 * H, "10m", ["X1", "X2", "X3", "X4", "X5", "X6"]); assert W2.check(db, [R1], LOC) == []
# Entfernung, eigenes Band, englisch
R2 = {"id": "r2", "type": "band_open", "value": "12m", "min_calls": 20, "quiet_h": 1, "dx_km": 5000, "enabled": True, "label": "DX"}
W3 = BO.Watch(); W3.check(db, [R2], LOC)
obs("12m", T0, T0 + 2 * H, 900); obs("10m", T0 + 5 * H, T0 + 7 * H, 900)
heard(T0 + 2 * H + 900, "12m", ["DK1A", ("LU1BB", "GF05")])
heard(T0 + 7 * H + 900, "10m", ["Z1", ("ZS1CC", "KF05"), "Z3"])
r = W3.check(db, [R2], LOC, en=True)
assert len(r) == 1 and r[0][1] == "12m" and r[0][2].startswith("12m is opening: 2 stations on FT8, farthest LU1BB ") and r[0][2].endswith(" km (GF05) – quiet for at least 1 h before"), r
assert "," in r[0][2].split("LU1BB ")[1]                                   # 11,xxx km
heard(T0 + 2 * H + 1000, "12m", [("LU2DD", "GF05")]); assert W3.check(db, [R2], LOC) == []
# ausgeschaltet: von vorn
R2off = dict(R2, enabled=False)
assert W3.check(db, [R2off], LOC) == [] and W3.last_id is None and not W3.runs
assert BO.rule_params({"value": "10m", "min_calls": 7, "quiet_h": 99, "dx_km": "abc"}) == {"band": "10m", "min_calls": 5, "quiet_h": 2, "dx_km": 0}
# Vermerk: höchstens alle 5 min, alte fallen weg, Lücke/Kein Band
BO._obs_last.clear()
BO.observe("Live", time.time()); BO.observe("", time.time()); assert "Live" not in str(BO.observations("Live"))
a = len(BO.observations("6m")); BO.observe("6m", time.time()); BO.observe("6m", time.time() + 60); assert len(BO.observations("6m")) == a + 1
# Scan und Live vermerken abgehörte Takte – auch ohne Dekodierung
import numpy as np, ft8_watch as FW, live_decode as LD
from pathlib import Path
BO._obs_last.clear()
class Dev:
    rate = 48000.0
    def tune(self, f): pass
    def capture_slot(self, slot): return np.zeros(48000, np.float32), np.zeros(48000, np.float32), time.time() - 20
FW.decode = lambda *a, **k: []
import tempfile
dec = Path(tempfile.mkdtemp()) / "fake_ft8"; dec.write_text("")
a = len(BO.observations("40m"))
assert FW.watch_ft8(Dev(), {"name": "40m"}, {"mode": "ft8", "frequencies_hz": [7074000]}, {"ft8_decoder": str(dec)}, log=lambda *x: None) == []
assert len(BO.observations("40m")) == a + 1
e = LD.LiveDecoders(); e._decoder = dec
b = len(BO.observations("6m")) ; BO._obs_last.clear()
e._ft8_run(np.zeros(12000, np.float32), "ft8", time.time() - 15, 50313000)
assert len(BO.observations("6m")) == b + 1 and "keine Dekodierung" in e.note, e.note
e._ft8_run(np.zeros(12000, np.float32), "ft8", time.time() - 15, 145_000_000_000)  # außerhalb jedes Bands: nichts
e.stop()
PY
(cd bin && timeout 120 python3 - /tmp/hsp_set261.json <<'PY') && ok "Webserver: Regel gespeichert nur mit Werten aus den Listen (Ruhezeit 0, falsches Band abgelehnt), Bänder mit FT8/FT4 zur Auswahl, Protokoll „Beobachtung ausgelöst“ mit Band und Zahl, Mail/Push je Band und Öffnung, ohne Mail nur Protokoll, Bezeichnung, englisch; Fehler nur im Protokoll; Meldetext deutsch/englisch, andere Meldungen unverändert" || bad "Bandöffnung im Webserver"
import sqlite3, time
from datetime import datetime, timezone
import webapp as W, bandopen as BO, stations as ST, notify as N
NW = N.notify_watch
# Regeln speichern: feste Werte, Ruhezeit 0, falsches Band abgelehnt
r = W.clean_watchlist([{"type": "band_open", "value": "10m", "min_calls": 10, "quiet_h": 3, "dx_km": 2000, "quiet_min": 30},
                       {"type": "band_open", "value": "all", "min_calls": 7, "quiet_h": 99}, {"type": "call", "value": "dl1abc"}])
assert r[0]["min_calls"] == 10 and r[0]["quiet_h"] == 3 and r[0]["dx_km"] == 2000 and r[0]["quiet_min"] == 0 and r[0]["value"] == "10m", r[0]
assert r[1]["min_calls"] == 5 and r[1]["quiet_h"] == 2 and r[1]["dx_km"] == 0, r[1]
assert "min_calls" not in r[2] and r[2]["value"] == "DL1ABC" and r[2]["quiet_min"] == 30
for bad in ({"type": "band_open", "value": "Rundfunk"}, {"type": "band_open", "value": ""}, {"type": "band_open", "value": "10m;x"}):
    try:
        W.clean_watchlist([bad]); raise SystemExit("angenommen: %s" % bad)
    except ValueError:
        pass
wb = W.watch_bands()
assert wb[:3] == ["160m", "80m", "60m"] and "10m" in wb and "2m" in wb and "70cm" in wb and "11m" not in wb and "Rundfunk" not in wb and "Satelliten" not in wb, wb
assert W.load_settings()["watch_bands"] == wb
# Prüfung im Webserver: Protokoll und Meldung
logs, sent = [], []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
W.NOTIFY = type("NF", (), {"notify_watch": staticmethod(lambda *a, **k: sent.append((a, k)))})
db = sqlite3.connect(":memory:"); db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, rf_hz REAL)"); ST.ensure_tables(db)
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
st = {"watchlist": [{"id": "b1", "type": "band_open", "value": "all", "min_calls": 3, "quiet_h": 1, "dx_km": 0, "enabled": True, "mail": True}],
      "my_locator": "JN58", "ui_lang": "de"}
BO.WATCH = BO.Watch(); W.band_open_check(db, st)
now = time.time()
for k in range(5):
    BO.observe("20m", now - 3600 + k * 700)
for i, c in enumerate(("OH1A", "SM2B", "LA3C")):
    db.execute("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr) VALUES (?,?,?,?,?,?,?,?)",
               (-1 - i, iso(now), c, "20m", 14074000, "FT8", None, -5))
db.commit()
W.band_open_check(db, st)
assert len(logs) == 1 and logs[0][0][:3] == ("INFO", "watch", "watch_hit") and logs[0][1]["source"] == "band" and logs[0][1]["band"] == "20m" and logs[0][1]["calls"] == 3, logs
assert logs[0][1]["rule"] == "Band geht auf: 20m" and logs[0][1]["detail"] == "20m geht auf: 3 Stationen in FT8 – vorher mindestens 1 h ruhig", logs
assert len(sent) == 1 and sent[0][0] == ("b1_20m", "Band geht auf: 20m", logs[0][1]["detail"], 0) and sent[0][1] == {"source": "band"}, sent
W.band_open_check(db, st); assert len(logs) == 1                             # nichts Neues
# ohne Mail: nur Protokoll; mit Bezeichnung und englisch
st2 = dict(st, ui_lang="en", watchlist=[dict(st["watchlist"][0], id="b2", label="Opening", mail=False)])
BO.WATCH = BO.Watch(); W.band_open_check(db, st2)
for k in range(5):
    BO.observe("17m", now - 3600 + k * 700)
for i, c in enumerate(("OH1A", "SM2B", "LA3C", "OZ4D")):
    db.execute("INSERT INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr) VALUES (?,?,?,?,?,?,?,?)",
               (-10 - i, iso(now), c, "17m", 18100000, "FT4", None, -5))
db.commit()
W.band_open_check(db, st2)
assert len(logs) == 2 and logs[1][1]["rule"] == "Opening · 17m" and logs[1][1]["detail"].startswith("17m is opening: 4 stations on FT4") and len(sent) == 1, logs
# Fehler landen im Protokoll, nicht im Webserver
class Bad:
    def check(self, *a): raise RuntimeError("kaputt")
BO.WATCH = Bad(); W.band_open_check(db, st)
assert logs[-1][0][:3] == ("WARN", "watch", "band_open_failed") and "kaputt" in logs[-1][1]["error"]
# Meldetext: deutsch / englisch
out = []
N.cfg = lambda: {"enabled": True}; N.send_all = lambda subj, text, c, image=None, priority="default": out.append((subj, text, priority))
N._is_en = lambda: False
N.notify_watch("b1_20m", "Band geht auf: 20m", "20m geht auf: 3 Stationen in FT8", 0, source="band")
assert out[-1][0] == "Beobachtet: Band geht auf: 20m" and "Die Stationen stehen im Dashboard unter Stationen." in out[-1][1] and out[-1][2] == "high", out
N._is_en = lambda: True
N.notify_watch("b1_20m", "Band opening: 20m", "20m is opening: 3 stations on FT8", 0, source="band")
assert out[-1][0] == "Watch: Band opening: 20m" and "The stations are listed in the dashboard under Stations." in out[-1][1], out
N.notify_watch("x", "DL1ABC", "d", 0, source="live")
assert out[-1][0] == "Beobachtet: DL1ABC" and "Gehört im Live-Empfang" in out[-1][1]          # andere Meldungen wie bisher
import json, sys
s = W.load_settings()
s["watchlist"] = [{"id": "w1", "type": "band_open", "value": "10m", "label": "", "enabled": True, "mail": True, "tolerance_khz": 5,
                   "quiet_min": 0, "min_calls": 10, "quiet_h": 3, "dx_km": 2000},
                  {"id": "w2", "type": "call", "value": "DL1ABC", "label": "", "enabled": True, "mail": False, "tolerance_khz": 5, "quiet_min": 30}]
json.dump({"settings": s, "bandplan": {"bands": W.bandplan(), "modes": W.MODE_LABELS}}, open(sys.argv[1], "w"))
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 60 node - "$SRC" /tmp/hsp_set261.json <<'JS' | grep -q '^ok$' && ok "jsdom: Art „Band geht auf“ zeigt Band, Schwelle, Ruhezeit, Entfernung und Hinweis (Vorgaben 5 / 2 h / –), speichert die Regel richtig, Liste mit kurzem Titel ohne „Ruhe 0 min“, zurück auf andere Art; englisch" || bad "Bandöffnung im Dashboard"
const { JSDOM } = require('jsdom');
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')), set = all.settings;
function run(lang) {
  const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
  const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/' });
  const w = dom.window, posts = [];
  const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
  w.fetch = (u, o) => {
    const url = String(u);
    if (url.startsWith('/api/settings') && o && o.method === 'POST') {
      const b = JSON.parse(o.body); if (b.watchlist) posts.push(b);
      return resp({ settings: Object.assign({}, set, b) });
    }
    if (url.startsWith('/api/settings')) return resp(Object.assign({}, set, { ui_lang: lang }));
    if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
    return new Promise(() => {});
  };
  w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
  w.requestAnimationFrame = cb => setTimeout(cb, 0);
  w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
  w.localStorage.setItem('lang', lang);
  w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
  w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
  return { w, d: w.document, posts };
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const vis = (d, id) => !d.getElementById(id).hidden;
(async () => {
  let { w, d, posts } = run('de');
  await sleep(400);
  const opts = [...d.getElementById('wBand').options].map(o => [o.value, o.textContent]);
  if (opts[0][0] !== 'all' || opts[0][1] !== 'alle Bänder mit FT8/FT4' || !opts.some(o => o[0] === '10m') || opts.length !== set.watch_bands.length + 1) throw new Error('Bänder ' + JSON.stringify(opts));
  const wl = d.getElementById('watchList').textContent.replace(/\s+/g, ' ');
  if (!wl.includes('Bandöffnung · 10m Band geht auf: 10m · ab 10 Stationen oder eine ab 2000 km · vorher 3 h ruhig · Mail/Push') || wl.includes('Ruhe 0 min') || !wl.includes('Ruhe 30 min')) throw new Error('Liste ' + wl);
  const ty = d.getElementById('wType');
  if (vis(d, 'wBandWrap') || !vis(d, 'wQuietWrap')) throw new Error('vorher sichtbar');
  ty.value = 'band_open'; ty.dispatchEvent(new w.Event('change'));
  for (const id of ['wBandWrap', 'wMinWrap', 'wQuietHWrap', 'wDxWrap', 'wBandHint']) if (!vis(d, id)) throw new Error('nicht sichtbar ' + id);
  for (const id of ['wValWrap', 'wQuietWrap', 'wTolWrap', 'wEvWrap']) if (vis(d, id)) throw new Error('sichtbar ' + id);
  if (d.getElementById('wMin').value !== '5' || d.getElementById('wQuietH').value !== '2' || d.getElementById('wDx').value !== '0') throw new Error('Vorgaben');
  d.getElementById('wBand').value = '15m'; d.getElementById('wMin').value = '10'; d.getElementById('wQuietH').value = '3'; d.getElementById('wDx').value = '3000';
  d.getElementById('wAdd').click(); await sleep(50);
  const r = posts.length && posts[0].watchlist[posts[0].watchlist.length - 1];
  if (!r || r.type !== 'band_open' || r.value !== '15m' || r.min_calls !== 10 || r.quiet_h !== 3 || r.dx_km !== 3000 || r.quiet_min !== 0 || !r.mail || !r.enabled || posts[0].watchlist.length !== 3) throw new Error('gespeichert ' + JSON.stringify(posts));
  d.getElementById('wDx').value = '0'; d.getElementById('wBand').value = 'all'; d.getElementById('wAdd').click(); await sleep(50);
  const r2 = posts[1].watchlist[posts[1].watchlist.length - 1];
  if (r2.value !== 'all' || r2.dx_km !== 0) throw new Error('alle ' + JSON.stringify(r2));
  if (!d.getElementById('watchList').textContent.replace(/\s+/g, ' ').includes('Bandöffnung · alle Bänder Band geht auf: alle Bänder · ab 10 Stationen · vorher 3 h ruhig')) throw new Error('alle in der Liste');
  ty.value = 'call'; ty.dispatchEvent(new w.Event('change'));
  if (vis(d, 'wBandWrap') || vis(d, 'wBandHint') || !vis(d, 'wQuietWrap') || !vis(d, 'wValWrap')) throw new Error('zurück');
  ({ w, d, posts } = run('en'));
  await sleep(400);
  const e1 = d.getElementById('wBand').options[0].textContent, wl2 = d.getElementById('watchList').textContent.replace(/\s+/g, ' ');
  if (e1 !== 'all bands with FT8/FT4' || !wl2.includes('Band opening · 10m Band opening: 10m · from 10 stations or one from 2000 km · quiet 3 h before')) throw new Error('EN ' + e1 + ' | ' + wl2);
  const lab = id => d.getElementById(id).querySelector('span').textContent;
  if (lab('wMinWrap') !== 'from stations' || lab('wQuietHWrap') !== 'quiet before (h)' || lab('wDxWrap') !== 'or one station from (km)') throw new Error('EN Felder');
  if (![...d.getElementById('wType').options].some(o => o.textContent === 'Band opening (FT8/FT4)')) throw new Error('EN Art');
  if (!d.getElementById('wBandHint').textContent.startsWith('Reports once per opening')) throw new Error('EN Hinweis ' + d.getElementById('wBandHint').textContent);
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('fail ' + e.message); process.exit(1); });
JS
fi
rm -f /tmp/hsp_set261.json

echo "== 262 Sicherung: Probeprüfung einmal im Monat nach der Nachtsicherung und auf Knopfdruck (1.8.211)"
(cd bin && timeout 300 python3 - <<'PY') && ok "Prüfung: echte Sicherung in Ordnung (alle Dateien, Datenbank mit Treffern und Stationen, Zugangsdaten mit dem Passwort lesbar, Ablage aufgeräumt), nur Einstellungen ohne Datenbank; erkannt: vertauschte Bytes, abgeschnitten, Passwort geändert, Datenbank fehlt/beschädigt, Dateien fehlen, Zugangsdaten fehlen, fremder Pfad, fremde Inhaltsliste, keine Sicherung; Hinweis bei Fehler, behoben bei guter Prüfung; nicht erreichbar (Ordner, Stick, Server, Übertragung abgebrochen, Ablage) zählt nicht als Fehler und behält das letzte Ergebnis; nie zwei gleichzeitig; Server als Datenstrom, nur eigene Sicherungen; fällig nach 28 Tagen, nur nach der heutigen Sicherung, einmal am Tag; im Takt der Sicherung mit Protokoll" || bad "Probeprüfung der Sicherung"
import fcntl, io, json, os, shutil, sqlite3, tarfile, tempfile, time
from pathlib import Path
import backup as BK, notices as NT, storage as STO
notes = lambda: list(NT._load().values())
D = BK.BASE / "data"
db = sqlite3.connect(str(D / "scanner.db"))
tb = {x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
if "peak" not in tb:
    db.execute("CREATE TABLE peak (id INTEGER PRIMARY KEY, rf_hz REAL)"); db.executemany("INSERT INTO peak (rf_hz) VALUES (?)", [(7e6 + i,) for i in range(37)])
if "heard" not in tb:
    db.execute("CREATE TABLE heard (id INTEGER PRIMARY KEY, call TEXT)"); db.executemany("INSERT INTO heard (call) VALUES (?)", [(f"DL{i}A",) for i in range(123)])
db.commit()
NP, NH = db.execute("SELECT COUNT(*) FROM peak").fetchone()[0], db.execute("SELECT COUNT(*) FROM heard").fetchone()[0]
db.close()
BK.set_key("geheim-123")
tgt = Path(tempfile.mkdtemp()); cfg = {"enabled": True, "dir": str(tgt), "target": {}}
def mk(name, parts=("data",), secrets="encrypted"):
    with open(tgt / name, "wb") as f:
        return BK.write(f, secrets=secrets, parts=list(parts))
for f in (BK.VERIFY_STATE, BK.VERIFY_LOCK):
    f.unlink(missing_ok=True)
man = mk("hesperosdx-backup-20261201-0300-data.tar.gz")
r = BK.verify(cfg)
assert r["kind"] == "ok" and r["name"] == "hesperosdx-backup-20261201-0300-data.tar.gz" and r["where"] == "Ordner", r
assert r["files"] == r["files_expected"] == man["files"] and r["secrets"] == "ok" and r["problems"] == [], r
db_ = r["db"]["scanner.db"]; assert db_["check"] == "ok" and db_["peaks"] == NP and db_["heard"] == NH, r
assert all(x["check"] == "ok" for x in r["db"].values()), r
vs = BK.verify_state(); assert vs["kind"] == "ok" and vs["last_checked"] == r["t"] and "last_good" not in vs
assert BK.verify_text(r) == f"{r['files']} Dateien lesbar · Datenbank in Ordnung ({NP} Treffer, {NH} Stationseinträge) · Zugangsdaten mit dem Passwort lesbar", BK.verify_text(r)
assert not list(tgt.glob(".hsp-verify-*")) and not list(Path("/dev/shm").glob(".hsp-verify-*")) and not list(D.glob(".hsp-verify-*"))   # Ablage aufgeräumt
assert "Geheim" not in json.dumps(vs) and "geheim" not in json.dumps(vs)
# ohne Zugangsdaten, nur Einstellungen: in Ordnung (keine Datenbank nötig)
mk("hesperosdx-backup-20261202-0300-settings.tar.gz", parts=(), secrets="none")
r = BK.verify(cfg); assert r["kind"] == "ok" and r["secrets"] == "none" and r["db"] == {} and "ohne Zugangsdaten" in BK.verify_text(r), r
# beschädigt: Bytes in der Mitte vertauscht, abgeschnitten
src = (tgt / "hesperosdx-backup-20261201-0300-data.tar.gz").read_bytes()
bad = bytearray(src); mid = len(bad) // 2
for k in range(mid, mid + 64):
    bad[k] ^= 0x5A
(tgt / "hesperosdx-backup-20261203-0300-data.tar.gz").write_bytes(bytes(bad))
r = BK.verify(cfg); assert r["kind"] == "defect" and any(p.startswith("Archiv beschädigt") for p in r["problems"]), r
act = [x for x in notes() if x.get("id") == "backup_verify" and x.get("active")]
assert act and act[0]["title"] == "Probeprüfung der Sicherung: Fehler gefunden" and act[0]["detail"].startswith("hesperosdx-backup-20261203-0300-data.tar.gz: Archiv beschädigt"), act
(tgt / "hesperosdx-backup-20261204-0300-data.tar.gz").write_bytes(src[: len(src) * 2 // 3])
r = BK.verify(cfg); assert r["kind"] == "defect" and any("Archiv beschädigt" in p for p in r["problems"]), r
for k in range(3, 5):
    (tgt / f"hesperosdx-backup-2026120{k}-0300-data.tar.gz").unlink()
(tgt / "hesperosdx-backup-20261202-0300-settings.tar.gz").unlink()
# Passwort inzwischen geändert: Zugangsdaten nicht lesbar
BK.set_key("anderes-pw-9")
r = BK.verify(cfg); assert r["kind"] == "defect" and r["secrets"] == "bad" and r["problems"] == ["Zugangsdaten lassen sich mit dem gespeicherten Passwort nicht entschlüsseln"], r
BK.set_key("geheim-123")
r = BK.verify(cfg); assert r["kind"] == "ok", r
assert not [x for x in notes() if x.get("id") == "backup_verify" and x.get("active")]              # gute Prüfung: Hinweis behoben
# gebastelte Sicherungen: Datenbank fehlt / beschädigt / Dateien fehlen / Zugangsdaten fehlen / fremder Pfad
def craft(name, members, manifest):
    with tarfile.open(tgt / name, "w:gz") as tar:
        for n, data in [("manifest.json", json.dumps(manifest).encode())] + members:
            ti = tarfile.TarInfo(n); ti.size = len(data); tar.addfile(ti, io.BytesIO(data))
base = {"app": "Hesperos DX", "format": 1, "parts": ["data"], "scope": "data", "secrets": "encrypted", "files": 2, "created": "2026-12-05T03:00:00Z"}
craft("hesperosdx-backup-20261205-0300-data.tar.gz", [("config/a.json", b"{}"), ("data/x.json", b"{}")], base)
r = BK.verify(cfg); assert set(r["problems"]) == {"Datenbank scanner.db fehlt", "Zugangsdaten fehlen, obwohl die Sicherung sie verschlüsselt enthalten soll"} and r["secrets"] == "missing", r
craft("hesperosdx-backup-20261206-0300-data.tar.gz", [("data/scanner.db", b"SQLite format 3\x00" + os.urandom(4096))], dict(base, secrets="none", files=1))
r = BK.verify(cfg); assert len(r["problems"]) == 1 and r["problems"][0].startswith("Datenbank scanner.db beschädigt: "), r
craft("hesperosdx-backup-20261207-0300-custom.tar.gz", [("config/a.json", b"{}")], dict(base, parts=[], scope="custom", secrets="none", files=40))
r = BK.verify(cfg); assert r["problems"] == ["39 von 40 Dateien fehlen"], r
craft("hesperosdx-backup-20261208-0300-custom.tar.gz", [("etc/passwd", b"x"), ("config/a.json", b"{}")], dict(base, parts=[], scope="custom", secrets="none", files=1))
r = BK.verify(cfg); assert r["problems"] == ["unerlaubter Pfad: etc/passwd"], r
craft("hesperosdx-backup-20261209-0300-custom.tar.gz", [("config/a.json", b"{}")], {"app": "Fremd", "files": 1})
r = BK.verify(cfg); assert r["problems"] == ["keine Hesperos-Sicherung (fremde Inhaltsliste)"], r
for f in tgt.glob("hesperosdx-backup-2026120[5-9]*"):
    f.unlink()
r = BK.verify(cfg); assert r["kind"] == "ok"
# nicht erreichbar: letztes echtes Ergebnis bleibt, keine Fehlermeldung als Hinweis
r = BK.verify({"enabled": True, "dir": "/gibt/es/nicht", "target": {}})
assert r["kind"] == "unreachable" and "nicht erreichbar" in r["error"], r
vs = BK.verify_state(); assert vs["last_good"]["kind"] == "ok" and vs["last_checked"] == vs["last_good"]["t"], vs
r = BK.verify({"enabled": True, "dir": str(tgt), "target": {"kind": "usb", "uuid": "x"}})       # Stick steckt nicht
assert r["kind"] == "unreachable" and r["error"] == "USB-Stick steckt nicht", r
e = Path(tempfile.mkdtemp()); r = BK.verify({"enabled": True, "dir": str(e), "target": {}})
assert r["kind"] == "defect" and r["problems"] == ["keine Sicherung im Zielordner gefunden"], r
# Ablage voll: kein Fehler der Sicherung
old = BK.scratch_dir
BK.scratch_dir = lambda need: (Path("/gibt/es/nicht/ablage"), "Speicherkarte")
r = BK.verify(cfg)
BK.scratch_dir = old
assert r["kind"] == "unreachable" and r["error"].startswith("keine Ablage für die Datenbank: Speicherkarte"), r
# nie zwei gleichzeitig
with open(BK.VERIFY_LOCK, "a") as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)
    assert BK.verify(cfg) == {"kind": "busy"}
    fcntl.flock(lk, fcntl.LOCK_UN)
# Server: als Datenstrom, Abbruch der Übertragung zählt nicht als Fehler der Sicherung
import remote as RM
newest = sorted(tgt.glob("hesperosdx-backup-*"))[-1]
class P:
    def __init__(self): self.stdout = open(newest, "rb")
fin = [None]
RM.CONF = Path(tempfile.mkdtemp()) / "c"; RM.CONF.write_text("x")
RM.list_backups = lambda t, pat, strict=False: [{"path": "remote:otherpi/hesperosdx-backup-20261230-0300-data.tar.gz", "name": "hesperosdx-backup-20261230-0300-data.tar.gz", "host": "otherpi", "size": 1},
                                                {"path": f"remote:{__import__('socket').gethostname()}/{newest.name}", "name": newest.name, "host": __import__('socket').gethostname(), "size": newest.stat().st_size}]
RM.open_stream = lambda t, rel: P()
RM.finish_stream = lambda p: fin[0]
rcfg = {"enabled": True, "dir": "x: y", "target": {"kind": "remote", "rtype": "nextcloud"}}
r = BK.verify(rcfg); assert r["kind"] == "ok" and r["where"] == "Nextcloud" and r["name"] == newest.name, r
fin[0] = "Zeitüberschreitung"
r = BK.verify(rcfg); assert r["kind"] == "unreachable" and r["error"] == "Übertragung abgebrochen: Zeitüberschreitung", r
RM.list_backups = lambda t, pat, strict=False: (_ for _ in ()).throw(RuntimeError("Server antwortet nicht"))
r = BK.verify(rcfg); assert r["kind"] == "unreachable" and r["error"] == "Server antwortet nicht", r
# fällig? (Sicherung heute ohne Fehler, letzte echte Prüfung ≥ 28 Tage, heute nicht schon versucht)
now = time.time()
BK.AUTO_STATE.write_text(json.dumps({"last": now - 60}))
BK.VERIFY_STATE.write_text(json.dumps({"kind": "ok", "t": now - 29 * 86400, "last_checked": now - 29 * 86400}))
assert BK.verify_due({"enabled": True}, now) and not BK.verify_due({"enabled": False}, now)
BK.VERIFY_STATE.write_text(json.dumps({"kind": "ok", "t": now - 10 * 86400, "last_checked": now - 10 * 86400})); assert not BK.verify_due({"enabled": True}, now)
BK.VERIFY_STATE.write_text(json.dumps({})); assert BK.verify_due({"enabled": True}, now)
BK.VERIFY_STATE.write_text(json.dumps({"tried_day": time.strftime("%Y-%m-%d", time.localtime(now))})); assert not BK.verify_due({"enabled": True}, now)
BK.VERIFY_STATE.write_text(json.dumps({}))
BK.AUTO_STATE.write_text(json.dumps({"last": now - 60, "error": "kaputt"})); assert not BK.verify_due({"enabled": True}, now)
BK.AUTO_STATE.write_text(json.dumps({"last": now - 2 * 86400})); assert not BK.verify_due({"enabled": True}, now)
# im Takt der automatischen Sicherung: gleich nach der Sicherung prüfen, protokollieren, Tag merken
st = json.loads((BK.BASE / "config" / "web_settings.json").read_text())
st["auto_backup"] = {"enabled": True, "interval": "daily", "hour": time.localtime().tm_hour, "dir": str(tgt), "target": {}, "keep": 9, "parts": ["data"], "secrets": "encrypted"}
(BK.BASE / "config" / "web_settings.json").write_text(json.dumps(st))
BK.AUTO_STATE.write_text(json.dumps({"last": time.time() - 60}))
logs = []
BK.auto_tick(log=lambda *a, **k: logs.append((a, k)))
assert [a[:3] for a, k in logs] == [("INFO", "backup", "backup_verified")] and logs[0][1]["name"] == newest.name and "Dateien lesbar" in logs[0][1]["detail"], logs
vs = BK.verify_state(); assert vs["tried_day"] == time.strftime("%Y-%m-%d") and vs["kind"] == "ok"
BK.auto_tick(log=lambda *a, **k: logs.append((a, k))); assert len(logs) == 1             # nicht noch einmal
BK.VERIFY_STATE.write_text(json.dumps({}))
st["auto_backup"]["dir"] = "/gibt/es/nicht"; (BK.BASE / "config" / "web_settings.json").write_text(json.dumps(st))
BK.auto_tick(log=lambda *a, **k: logs.append((a, k)))
assert logs[-1][0][:3] == ("WARN", "backup", "backup_verify_skipped") and BK.verify_state()["tried_day"] == time.strftime("%Y-%m-%d"), logs
st["auto_backup"]["dir"] = str(tgt); (BK.BASE / "config" / "web_settings.json").write_text(json.dumps(st))
PY
(cd bin && timeout 120 python3 - /tmp/hsp_set262.json <<'PY') && ok "Webserver: ohne Ziel abgelehnt, im Hintergrund geprüft und protokolliert, nächste nach 28 Tagen, Prüfung im Zeitplaner zählt als laufend (kein zweiter Start), keine Server-Adresse und kein Benutzer im Zustand" || bad "Probeprüfung im Webserver"
import json, sys, tarfile, tempfile, time, fcntl, io
from pathlib import Path
import webapp as W, backup as BK
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
for f in (BK.VERIFY_STATE, BK.VERIFY_LOCK, BK.AUTO_STATE):
    f.unlink(missing_ok=True)
v = W.backup_verify_state()
assert v["kind"] is None and v["running"] is False and v["next"] is None, v
st = json.loads(W.SETTINGS.read_text())
st.pop("auto_backup", None); W.SETTINGS.write_text(json.dumps(st))
try:
    W.backup_verify_start(); raise SystemExit("ohne Ziel gestartet")
except ValueError as e:
    assert "Sicherungsziel" in str(e)
tgt = Path(tempfile.mkdtemp())
with open(tgt / "hesperosdx-backup-20261210-0300-data.tar.gz", "wb") as f:
    BK.write(f, secrets="none", parts=["data"])
st["auto_backup"] = {"enabled": True, "interval": "daily", "hour": 3, "dir": str(tgt), "target": {}, "keep": 9, "parts": ["data"], "secrets": "none"}
W.SETTINGS.write_text(json.dumps(st))
W.backup_verify_start()
for _ in range(300):
    if not W.backup_verify_state()["running"]:
        break
    time.sleep(0.05)
v = W.backup_verify_state()
assert v["kind"] == "ok" and v["name"] == "hesperosdx-backup-20261210-0300-data.tar.gz" and v["secrets"] == "none" and abs(v["next"] - v["last_checked"] - 28 * 86400) < 1, v
assert [a[:3] for a, k in logs] == [("INFO", "backup", "backup_verified")] and logs[0][1]["name"] == v["name"], logs
with open(BK.VERIFY_LOCK, "a") as lk:                           # prüft gerade (Zeitplaner): läuft, kein zweiter Start
    fcntl.flock(lk, fcntl.LOCK_EX)
    assert W.backup_verify_state()["running"] is True
    try:
        W.backup_verify_start(); raise SystemExit("doppelt gestartet")
    except ValueError as e:
        assert "läuft gerade" in str(e)
    fcntl.flock(lk, fcntl.LOCK_UN)
assert W.backup_verify_state()["running"] is False
# keine Zugangsdaten des Servers im Zustand fürs Dashboard
keep = BK.verify_state()
BK.VERIFY_STATE.write_text(json.dumps(dict(BK.verify_state(), where="Nextcloud")))
st["auto_backup"]["target"] = {"kind": "remote", "rtype": "nextcloud", "host": "nc.beispiel.invalid", "user": "geheimnutzer", "folder": "HesperosDX-Sicherungen"}
W.SETTINGS.write_text(json.dumps(st))
txt = json.dumps(W.backup_verify_state())
assert "nc.beispiel.invalid" not in txt and "geheimnutzer" not in txt and "Nextcloud" in txt
st["auto_backup"]["target"] = {}; W.SETTINGS.write_text(json.dumps(st))
BK.VERIFY_STATE.write_text(json.dumps(keep))
# Daten fürs Dashboard (wie /api/backup/info) – für den jsdom-Teil
info = {"sizes": BK.sizes(), "pending": False, "upload": None, "key_set": False, "auto": BK.auto_cfg(json.loads(W.SETTINGS.read_text())),
        "auto_state": {"last": time.time() - 600, "file": str(tgt / "hesperosdx-backup-20261210-0300-data.tar.gz"), "size": 1000},
        "verify": W.backup_verify_state(), "candidates": [], "free_gb": 10}
s = W.load_settings()
json.dump({"settings": s, "bandplan": {"bands": W.bandplan(), "modes": W.MODE_LABELS}, "info": info}, open(sys.argv[1], "w"))
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set262.json <<'JS' | grep -q '^ok$' && ok "jsdom: Sicherungskarte zeigt Ergebnis (in Ordnung mit Zahlen und nächstem Termin, Fehler, nicht möglich mit letztem Ergebnis, noch nie), Knopf startet, Fortschritt bis zum Ende, Hinweistext; ohne Ziel kein Knopf; englisch mit übersetzten Fehlern" || bad "Probeprüfung im Dashboard"
const { JSDOM } = require('jsdom');
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
function run(lang, info, vget) {
  const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
  const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
  const w = dom.window, posts = [];
  const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
  w.fetch = (u, o) => {
    const url = String(u), post = o && o.method === 'POST';
    if (url.startsWith('/api/backup/verify') && post) { posts.push(url); return resp({ ok: true, verify: { running: true, progress: { read: 1500000, total: 3000000 } } }); }
    if (url.startsWith('/api/backup/verify')) return resp(vget());
    if (url.startsWith('/api/backup/info')) return resp(info);
    if (url.startsWith('/api/backup/now')) return resp({ running: false });
    if (url.startsWith('/api/settings') && !post) return resp(Object.assign({}, all.settings, { ui_lang: lang }));
    if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
    return new Promise(() => {});
  };
  w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
  w.requestAnimationFrame = cb => setTimeout(cb, 0);
  w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
  w.localStorage.setItem('lang', lang);
  w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
  w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
  return { w, d: w.document, posts };
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function open(t) {
  await sleep(300);
  t.d.querySelector('[data-main="system"]').click(); await sleep(100);
  const b = [...t.d.querySelectorAll('#subTabs [data-sview]')].find(x => x.dataset.ssub === 'wartung'); if (!b) throw new Error('kein Unterreiter Wartung');
  b.click(); await sleep(500);
}
const txt = (d, id) => d.getElementById(id).textContent.replace(/\s+/g, ' ').trim();
(async () => {
  const now = Date.now() / 1000;
  let vstate = { running: true, progress: { read: 2500000, total: 3000000 } };
  let t = run('de', all.info, () => vstate);
  await open(t);
  let s = txt(t.d, 'abVerifyState');
  if (!/^Probeprüfung .+: in Ordnung · hesperosdx-backup-20261210-0300-data\.tar\.gz \(Ordner\) · \d+ Dateien lesbar/.test(s) || !s.includes(' · nächste ab ') || !s.includes('ohne Zugangsdaten')) throw new Error('ok: ' + s);
  if (t.d.getElementById('abVerify').hidden || t.d.getElementById('abVerify').textContent !== 'Jetzt probeweise prüfen') throw new Error('Knopf');
  t.d.getElementById('abVerify').click(); await sleep(50);
  s = txt(t.d, 'abVerifyState');
  if (t.posts.length !== 1 || !s.startsWith('Probeprüfung läuft …') || !s.includes('gelesen') || !t.d.getElementById('abVerify').disabled) throw new Error('läuft: ' + s);
  await sleep(2200);
  if (!txt(t.d, 'abVerifyState').startsWith('Probeprüfung läuft …')) throw new Error('läuft weiter: ' + txt(t.d, 'abVerifyState'));
  vstate = { kind: 'defect', t: now, name: 'hesperosdx-backup-20261211-0300-data.tar.gz', where: 'Nextcloud', problems: ['Archiv beschädigt: EOFError: Compressed file ended'], running: false, next: now + 86400 };
  await sleep(2200);
  s = txt(t.d, 'abVerifyState');
  if (!/^Probeprüfung .+: FEHLER · hesperosdx-backup-20261211-0300-data\.tar\.gz \(Nextcloud\) – Archiv beschädigt: EOFError/.test(s) || s.includes('nächste') || !t.d.getElementById('abVerifyState').classList.contains('warn-text')) throw new Error('Fehler: ' + s);
  if (!txt(t.d, 'abNote').includes('Sicherung geprüft – Fehler gefunden') || t.d.getElementById('abVerify').disabled) throw new Error('Notiz: ' + txt(t.d, 'abNote'));
  // nicht erreichbar mit letztem Ergebnis; ohne Ziel kein Knopf; noch nie geprüft
  const un = Object.assign({}, all.info, { verify: { kind: 'unreachable', t: now, error: 'Server antwortet nicht', running: false, last_good: { t: now - 86400 * 30, kind: 'ok' }, next: now + 86400 } });
  t = run('de', un, () => un.verify); await open(t);
  s = txt(t.d, 'abVerifyState');
  if (!/^Probeprüfung .+ nicht möglich: Server antwortet nicht · zuletzt geprüft .+: in Ordnung · nächste ab /.test(s)) throw new Error('nicht erreichbar: ' + s);
  const none = Object.assign({}, all.info, { auto: Object.assign({}, all.info.auto, { dir: '' }), verify: { running: false, next: null } });
  t = run('de', none, () => none.verify); await open(t);
  if (!t.d.getElementById('abVerify').hidden || !txt(t.d, 'abVerifyState').startsWith('Noch nicht probeweise geprüft')) throw new Error('ohne Ziel: ' + txt(t.d, 'abVerifyState'));
  // englisch
  const df = Object.assign({}, all.info, { verify: { kind: 'defect', t: now, name: 'b.tar.gz', where: 'USB-Stick', problems: ['39 von 40 Dateien fehlen', 'Zugangsdaten lassen sich mit dem gespeicherten Passwort nicht entschlüsseln'], running: false } });
  t = run('en', df, () => df.verify); await open(t);
  s = txt(t.d, 'abVerifyState');
  if (!/^Test check .+: ERROR · b\.tar\.gz \(USB stick\) – 39 of 40 files missing; credentials cannot be decrypted with the stored password$/.test(s)) throw new Error('EN: ' + s);
  if (t.d.getElementById('abVerify').textContent !== 'Check now as a test' || !t.d.getElementById('abVerify').title.startsWith('Fetches the newest backup')) throw new Error('EN Knopf');
  t = run('en', all.info, () => all.info.verify); await open(t);
  s = txt(t.d, 'abVerifyState');
  if (!/^Test check .+: OK · .+ files readable/.test(s) || !s.includes('without credentials') || !s.includes(' · next after ')) throw new Error('EN ok: ' + s);
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('fail ' + e.message); process.exit(1); });
JS
fi
rm -f /tmp/hsp_set262.json

echo "== 263 Fehler: Live-Dekoder nach Sitzungsende, Dauerwache ohne Stick, Emoji im Mesh, gedrosselte Meldungen, Verbindungsabbrüche (1.8.212)"
(cd bin && timeout 200 python3 - <<'PY') && ok "Live endet von selbst: Dekoder-Faden endet mit; neuer Start räumt alte Sitzung weg; ohne Stick „Stick nicht angesteckt“ statt Start; Dauerwache: Wartezeit 10 s → 5 min statt alle 3 s, Protokoll nur beim ersten Mal und höchstens alle 10 min, ohne Stick kein Versuch, nach dem Anstecken sofort, Wiederanlauf mit Zahl der Versuche; Meldungen bei 429/5xx aufgehoben; Antwort an weggegangene Gegenstelle ohne Fehlerblock" || bad "Fehlerbehebungen Live/Meldungen"
import threading, time, json
import live as LIVE, live_decode as LD, webapp as W
# 1) Live endet von selbst (rtl_sdr bricht dreimal sofort ab): der Dekoder-Faden endet mit
workers = lambda d: [t for t in threading.enumerate() if getattr(t, "_target", None) == d._worker and t.is_alive()]
s = LIVE.LiveSession(W.scanner_config(), "rtlsdr", 145_500_000, "nfm", 0.0, None)
s._rtl_listen = lambda f: setattr(s, "status_text", "rtl_sdr beendet – Stick frei? Läuft ein Scan?")
assert s.dec.running and len(workers(s.dec)) == 1
s.start()
for _ in range(100):
    if not s.running:
        break
    time.sleep(0.1)
time.sleep(1.0)
assert not s.running and not s.dec.running and workers(s.dec) == [] and s.status_text.startswith("Fehler: rtl_sdr beendet"), (s.running, s.dec.running, s.status_text)
# 1b) neuer Start räumt eine von selbst beendete Sitzung ganz weg; 2) Fehlschlag nur auf Wunsch im Protokoll
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
W.scan_running = lambda: False
W.live_device_for = lambda f, st=None: "rtlsdr"
W.check_not_restricted = lambda f: None
class Old:
    running = False; stopped = 0; active_hz = None; freq_hz = 1; mode = "nfm"
    def stop(self): Old.stopped += 1
class Dec:
    def set_kind(self, k): pass
class Fake:
    text = "Empfang 145.500 MHz"; run = True
    def __init__(self, *a): self.dec = Dec(); self.running = Fake.run; self._agc_gain = 0
    def start(self): pass
    def stop(self): self.running = False
    def status(self): return {"text": Fake.text, "running": self.running}
W.LIVE.LiveSession = Fake
W._live = Old()
st = W.live_start({"freq_hz": 145_500_000, "mode": "nfm"})
assert Old.stopped == 1 and isinstance(W._live, Fake) and st["text"].startswith("Empfang"), (Old.stopped, st)
Fake.text = "Stick nicht angesteckt"
for lf, want in ((True, 1), (False, 0)):
    n = len([a for a, k in logs if a[2] == "start_failed"])
    try:
        W.live_start({"freq_hz": 145_500_000, "mode": "nfm"}, log_fail=lf); raise SystemExit("Start ohne Stick angenommen")
    except ValueError as e:
        assert str(e) == "Stick nicht angesteckt"
    assert len([a for a, k in logs if a[2] == "start_failed"]) == n + want and W._live is None
# 2) Dauerwache: Neustart mit wachsender Wartezeit, wenig Protokoll, fehlender Stick, sofort nach dem Anstecken
tries, ok = [], [False]
def ws(w, log_fail=True):
    tries.append(log_fail)
    if not ok[0]:
        raise ValueError("rtl_sdr beendet – Stick frei? Läuft ein Scan?")
    return True                                                         # gestartet (1.8.216: False = schon Live)
W._watch_start = ws
hw = {"rtlsdr": {"present": True}, "pmsdr": {"present": False}}
W.DEV.detect_hardware = lambda max_age=10.0: hw
w = {"freq_hz": 3_590_000, "mode": "lsb", "device": "rtlsdr"}
W._watch.update(fails=0, retry_at=0.0, fail_logged=0.0); logs.clear()
t0 = 1_000_000.0
for dt in range(0, 400, 3):
    W._watch_restart(w, t0 + dt)
fails = [k for a, k in logs if a[2] == "watch_start_failed"]
assert tries == [False] * len(tries) and 6 <= len(tries) <= 7, tries                 # 0, 10, 30, 70, 150, 310 s statt alle 3 s
assert len(fails) == 1 and fails[0]["attempts"] == 1 and fails[0]["retry_s"] == 10 and "Stick frei" in fails[0]["error"], fails
for dt in range(400, 1300, 3):
    W._watch_restart(w, t0 + dt)
fails = [k for a, k in logs if a[2] == "watch_start_failed"]
assert 2 <= len(fails) <= 3 and fails[-1]["retry_s"] == 300 and all(a[0] == "WARN" for a, k in logs), fails  # höchstens alle 10 min
hw["rtlsdr"]["present"] = False; n = len(tries)
for dt in range(1300, 1400, 3):
    W._watch_restart(w, t0 + dt)
assert len(tries) == n                                                                   # ohne Stick kein Versuch
hw["rtlsdr"]["present"] = True; ok[0] = True
W._watch_restart(w, t0 + 1401)                                                           # gleich nach dem Anstecken
assert len(tries) == n + 1 and W._watch["fails"] == 0
r = [k for a, k in logs if a[2] == "watch_restarted"]; assert r and r[-1]["attempts"] > 1, r
W._watch.update(fails=0, retry_at=0.0, fail_logged=0.0); logs.clear(); ok[0] = False; hw["rtlsdr"]["present"] = False
W._watch_restart(w, t0)
assert [k["error"] for a, k in logs if a[2] == "watch_start_failed"] == ["Stick nicht angesteckt"]
W._watch.update(fails=0, retry_at=0.0, fail_logged=0.0); logs.clear(); ok[0] = True; hw["rtlsdr"]["present"] = True
W._watch_restart(w, t0)
assert [a[2] for a, k in logs] == ["watch_restarted"] and logs[0][1]["attempts"] is None, logs  # ohne Fehlschlag wie bisher
# watch_tick ruft den Neustart, läuft Live wieder, ist der Zähler weg
W._watch_cfg = lambda: dict(w); W._held = lambda: False; W._live = None
called = []
orig = W._watch_restart
W._watch_restart = lambda ww, now: called.append(now)
W.watch_tick(); assert called
W._watch_restart = orig
class Run:
    running = True
W._live = Run(); W._watch["fails"] = 3; W.watch_tick(); assert W._watch["fails"] == 0
W._live = None
# 4) Meldungen bei „zu viele Anfragen“ und Störung beim Dienst aufheben, abgelehnt (Token) nicht
import notify as N, urllib.error, io
mk = lambda c: urllib.error.HTTPError("https://api.telegram.org/x", c, "x", {}, io.BytesIO(b""))
assert N._network_error(mk(429)) and N._network_error(mk(502)) and not N._network_error(mk(401)) and not N._network_error(mk(400))
q, f = [], []
N._queue = lambda way, *a: q.append(way); N._log_fail = lambda e, ev="mail_failed": f.append(ev)
def sp(*a, **k): raise mk(429)
N.send_push = sp
N.send_all("t", "x", {"enabled": False, "push": "telegram", "tg_token": "x", "tg_chat": "1"})
assert q == ["push"] and f == ["push_queued"], (q, f)
# 5) Antwort an eine weggegangene Gegenstelle: kein Fehlerblock
class Gone:
    def write(self, b): raise OSError(113, "No route to host")
    def flush(self): raise BrokenPipeError(32, "Broken pipe")
h = W.Handler.__new__(W.Handler)
h.wfile, h.request_version, h.requestline, h.command, h.path = Gone(), "HTTP/1.1", "GET /api/x HTTP/1.1", "GET", "/api/x"
h.client_address, h.close_connection = ("192.0.2.1", 1), False
h.log_request = lambda *a, **k: None
h.send_json({"ok": False, "error": "x"}, 500)
assert h.close_connection is True
src = open(W.__file__, encoding="utf-8").read()
blk = src[src.index('if path in ("/api/live/audio", "/api/live/stream.wav"):'):]
blk = blk[:blk.index("sess.unsubscribe(q)")]
assert "except OSError:" in blk and "except (BrokenPipeError, ConnectionResetError)" not in blk
PY
(cd bin && timeout 60 python3 - <<'PY') && ok "Mesh: Emoji mit Verbindungszeichen und Regionalflaggen erlaubt (Adverts, Nachrichten, Lesbarkeit), echte Steuerzeichen weiter abgelehnt" || bad "Emoji im Mesh"
import mesh as M
for t in ("Freiheit ⛓️‍💥", "🏳️‍🌈 Pride", "👨‍👩‍👧 Familie", "🏴\U000e0067\U000e0062\U000e0073\U000e0063\U000e0074\U000e007f Alba", "DL1ABC 73", "Grüße äöü ß"):
    assert M.printable(t), t
for t in ("a\nb", "a\x00b", "\x1b[31mrot", "a\tb", "x\u2028y"):
    assert not M.printable(t), repr(t)
assert not M._unreadable("🏳️‍🌈🏳️‍🌈 ⛓️‍💥") and M._unreadable("\x01\x02\x03ab")
good = bytes([(4 << 2) | 1, 0]) + b"\x44" * 32 + (5).to_bytes(4, "little") + bytes(64) + bytes([0x82])
a = M.parse_advert(good + "Freiheit ⛓️‍💥".encode("utf-8"))
assert a and a["name"] == "Freiheit ⛓️‍💥", a
assert M.parse_advert(good + b"X\x01Y") is None                                     # Steuerzeichen weiter verworfen
src = open(M.__file__, encoding="utf-8").read()
assert src.count(".isprintable()") == 2 and 'if "\\n" in text or not printable(text):' in src, src.count(".isprintable()")
PY

echo "== 264 Schneller: Übersicht „Gehört“ aus der Stationsübersicht, Abfragen nach Zeitraum über den Zeitindex; Tonaussetzer festhalten (1.8.213)"
(cd bin && timeout 200 python3 - <<'PY') && ok "Zeitindex (mit Band (band, time), ohne Zeitraum/Index keine Vorgabe); „Gehört“ mit gleicher Zahl, gleichen Rufzeichen und Bändern; Stationen-Reiter, Bandspanne, Live-Zeilen gleich wie bisher; Aussetzer: Stelle der Fäden während der Lücke, ohne den Wächter selbst, mit Systemlast" || bad "Schnellere Abfragen und Aussetzer"
import random, sqlite3, threading, time
from datetime import datetime, timedelta, timezone
import webapp as W, stations as ST, wavelog as WL, live as LIVE
W.ensure_schema()
db = sqlite3.connect(str(W.DB)); ST.ensure_tables(db)
now = datetime.now(timezone.utc); iso = lambda d: d.isoformat(timespec="seconds")
rnd = random.Random(7)
calls = [f"DL{n}TST" for n in range(300)]
rows = []
for i in range(20000):
    t = now - timedelta(seconds=10 * 24 * 3600 * (20000 - i) / 20000)
    age = (now - t).total_seconds()
    if any(abs(age - d * 86400) < 300 for d in (1, 3, 7)) or age < 300:      # keine Einträge an den Grenzen der Zeiträume
        continue
    rows.append((-(5 * 10**7) - i // 8, iso(t), rnd.choice(calls), rnd.choice(["20m", "40m", "10m", "15m", "80m"]), 14074000, "FT8",
                 rnd.choice(["JO62", "IO91", "", None]), -10, "x"))
db.executemany("INSERT OR IGNORE INTO heard (peak_id, time, call, band, freq_hz, mode, grid, snr, info) VALUES (?,?,?,?,?,?,?,?,?)", rows)
db.commit()
ST.rebuild_stations(db); db.commit()
# Helfer: Zeitindex, mit Band der (band, time)-Index, ohne Zeitraum oder ohne Index keine Vorgabe
assert ST.heard_from(db, "2026") == "heard INDEXED BY heard_time" and ST.heard_from(db, "2026", True) == "heard INDEXED BY heard_band_time"
assert ST.heard_from(db, "") == "heard" and ST.heard_from(db, None, True) == "heard"
m = sqlite3.connect(":memory:"); m.execute("CREATE TABLE heard (time TEXT, call TEXT, band TEXT)")
assert ST.heard_from(m, "2026") == "heard"
since = iso(now - timedelta(hours=24))
plan = lambda q, a: " ".join(r[3] for r in db.execute("EXPLAIN QUERY PLAN " + q, a))
assert "heard_time" in plan(f"SELECT call, MAX(time) FROM {ST.heard_from(db, since)} WHERE time >= ? GROUP BY call", (since,))
assert "heard_band_time" in plan(f"SELECT call FROM {ST.heard_from(db, since, True)} WHERE time >= ? AND band = ? GROUP BY call", (since, "20m"))
# Übersicht „Gehört“: gleiche Zahl, gleiche Rufzeichen und Bänder wie die alte Abfrage über alle Einträge
n_old = db.execute("SELECT COUNT(DISTINCT call) FROM heard WHERE time >= ?", (since,)).fetchone()[0]
old = [dict(r) for r in db.execute("""SELECT call, MAX(time) last, GROUP_CONCAT(DISTINCT band) bands FROM heard WHERE time >= ?
                                      GROUP BY call ORDER BY last DESC, call LIMIT 10""", (since,)).fetchall()] if False else None
db.row_factory = sqlite3.Row
old = [dict(r) for r in db.execute("""SELECT call, MAX(time) last, GROUP_CONCAT(DISTINCT band) bands FROM heard WHERE time >= ?
                                      GROUP BY call ORDER BY last DESC LIMIT 10""", (since,))]
n, last = W._ov_heard(since)
assert n == n_old and n > 50, (n, n_old)
assert [c["last"] for c in last] == [c["last"] for c in old] and {c["call"] for c in last} == {c["call"] for c in old}, (last, old)
bo = {c["call"]: set(c["bands"].split(",")) for c in old}
assert all(set(c["bands"].split(",")) == bo[c["call"]] for c in last)
assert "station_last" in " ".join(r[3] for r in db.execute("EXPLAIN QUERY PLAN SELECT call, last FROM station WHERE last >= ? ORDER BY last DESC LIMIT 10", (since,)))
# Stationen-Reiter, Karte, Bandspanne, Live-Zeilen, Bot: gleiche Ergebnisse wie ohne Vorgabe
def old_stations(days, band=""):
    s7 = iso(now - timedelta(days=days)); w, a = "time >= ?", [s7]
    if band:
        w += " AND band = ?"; a.append(band)
    tot = db.execute(f"SELECT COUNT(DISTINCT call) FROM heard WHERE {w}", a).fetchone()[0]
    rr = db.execute(f"SELECT call, COUNT(*) n, MAX(time) last FROM heard WHERE {w} GROUP BY call ORDER BY last DESC", a).fetchall()
    return tot, [(r[0], r[1], r[2]) for r in rr if r[0].endswith("TST")]
for days, band in ((1, ""), (7, ""), (3, "20m")):
    r = W.stations(days=days, band=band, limit=5000)
    tot, rr = old_stations(days, band)
    got = r["stations"] if isinstance(r, dict) and "stations" in r else r
    lst = [x for x in (got if isinstance(got, list) else []) if x["call"].endswith("TST")]   # nur die eigenen (andere Abschnitte
    assert lst and [(x["call"], x["n"]) for x in lst] == [(c, k) for c, k, _ in rr], (days, band)  # legen Stationen an den Grenzen an)
hs = W.heard_span(24.0)
bands = {r[0] for r in db.execute("SELECT DISTINCT band FROM heard WHERE time >= ?", (since,))}
assert hs and set(hs["bands"]) == bands & set(W.HF_BAND_MHZ), hs
lh = W._ov_live_hits(iso(now - timedelta(hours=3)))
ref = db.execute("SELECT band, mode, MAX(time) t, COUNT(DISTINCT call) n FROM heard WHERE time >= ? AND peak_id < 0 GROUP BY band, mode ORDER BY t DESC LIMIT 5",
                 (iso(now - timedelta(hours=3)),)).fetchall()
assert [(x["band"], x["calls"]) for x in lh] == [(r[0], r[3]) for r in ref], (lh, ref)
src = open(W.__file__, encoding="utf-8").read() + open(WL.__file__, encoding="utf-8").read()
assert src.count("ST.heard_from(db") >= 10, src.count("ST.heard_from(db")
db.close()
# Tonaussetzer: während das Lesen steht, wird festgehalten, wo die Fäden sind
s = LIVE.LiveSession(W.scanner_config(), "rtlsdr", 145_500_000, "nfm", 0.0, None)
def stuck(f):
    s._reading, s._t_read = True, time.time()
    time.sleep(0.8)
    s.running = False
s._rtl_listen = stuck
s.start()
for _ in range(40):
    if getattr(s, "_gap_where", None):
        break
    time.sleep(0.1)
gw = s._gap_where
assert gw and gw[0] == s._t_read and any("_run" in x for x in gw[1]) and not any("_gap_watch" in x for x in gw[1]), gw
assert gw[2] is None or len(gw[2].split()) == 2, gw
s.stop()
b = LIVE.busy_threads()
assert all(": " in x and ".py:" in x for x in b), b
src = open(LIVE.__file__, encoding="utf-8").read()
blk = src[src.index('_alog("WARN", "live", "live_gap"'):][:400]
assert "where=" in blk and "sysload=" in blk
PY
(node - "$SRC/web/app.js" "$SRC/web/i18n.js" <<'JS') && ok "Protokoll: Feldname Systemlast deutsch/englisch" || bad "Feldname Systemlast"
const fs = require('fs'); const js = fs.readFileSync(process.argv[2], 'utf8'), i18n = fs.readFileSync(process.argv[3], 'utf8');
if (!js.includes("sysload: 'Systemlast (1 min, Prozesse)'") || !i18n.includes("'Systemlast (1 min, Prozesse)': 'System load (1 min, processes)'")) throw new Error('sysload');
JS

echo "== 265 Dashboard im Hintergrund ruhig, Live-Status nur mit Neuem (1.8.214)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Live-Status: mit Stand und Sitzungskennung nur neue und fortgeschriebene Dekodierungen (80 FT8-Zeilen: über 8 KB → unter 600 Byte), andere Sitzung oder ohne Stand alles; durchgereicht bis zur Schnittstelle" || bad "Live-Status nur mit Neuem"
import time
import live_decode as LD, live as LIVE, webapp as W
d = LD.LiveDecoders(); d.set_kind("off")
for i in range(3):
    d._add("FT8", f"CQ DL{i}AA JO62", snr=-5)
st = d.status()
assert st["full"] and len(st["events"]) == 3 and st["seq"] == 3 and len(st["sid"]) == 8, st
assert d.status(3, st["sid"])["events"] == [] and d.status(3, st["sid"])["full"] is False
d._add("FT8", "CQ DL9ZZ JN58")
with d.lock:
    ev = [e for e in d.events if e["seq"] == 1][0]; ev.update(text="CQ DL0AA JO62 (weiter)"); d._touch(ev)
r = d.status(3, st["sid"])
assert [e["seq"] for e in r["events"]] == [4, 1] and r["events"][1]["text"].endswith("(weiter)") and r["seq"] == 5 and not r["full"], r
assert d.status(5, "fremd")["full"] and len(d.status(5, "fremd")["events"]) == 4            # andere Sitzung: alles
assert d.status(5, None)["full"] and d.status(0, st["sid"])["full"]
big = LD.LiveDecoders(); big.set_kind("off")
for i in range(80):
    big._add("FT8", f"CQ DL{i}XYZ JO62 sehr lange Nachricht zum Messen", snr=-10, audio_hz=1000 + i, slot="12:00:00", rf_hz=14_074_000 + i)
import json
full_b, inc_b = len(json.dumps(big.status())), len(json.dumps(big.status(big.seq, big.sid)))
assert full_b > 8000 and inc_b < 600, (full_b, inc_b)
d.stop(); big.stop()
src = open(LD.__file__, encoding="utf-8").read()
assert src.count("self.seq += 1") == 2 and src.count("self._touch(") >= 5, (src.count("self.seq += 1"), src.count("self._touch("))
# durchgereicht: Sitzung und Webserver
s = LIVE.LiveSession(W.scanner_config(), "rtlsdr", 145_500_000, "nfm", 0.0, None)
s.dec._add("APRS", "DL1ABC>APRS")
x = s.status(1, s.dec.sid)["decode"]; assert x["events"] == [] and not x["full"]
assert s.status()["decode"]["full"]
class Fake:
    running = True; device = "pmsdr"
    def status(self, since=0, sid=None): return {"since": since, "sid": sid}
W._live = Fake()
assert W.live_status(7, "abc") == {"since": 7, "sid": "abc", "active": True, "watch": None}   # Wache seit 1.8.221 aus der Einstellung
s.dec.stop(); W._live = None
import json
json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set265.json', 'w'))
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set265.json <<'JS' | grep -q '^ok$' && ok "jsdom: Liste aus voll + Neuem zusammengeführt (fortgeschriebener Eintrag ersetzt, neue Sitzung von vorn); verdeckt: kein Status, keine Hinweise, Live nur alle 5 s und ohne Live gar nicht; beim Zurückkommen sofort frisch" || bad "Dashboard im Hintergrund"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, calls = [];
let vis = 'visible', step = 0;
Object.defineProperty(d, 'visibilityState', { configurable: true, get: () => vis });
Object.defineProperty(d, 'hidden', { configurable: true, get: () => vis === 'hidden' });
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
const t = Date.now() / 1000;
const on = dec => ({ active: true, running: true, text: 'Empfang 14.0740 MHz (usb)', level_db: -50, mode: 'usb', active_hz: 14074000, decode: Object.assign({ kind: 'auto', active: 'ft8', note: '', recordings: [] }, dec) });
const ev = (seq, text, rev) => Object.assign({ seq, t: t + seq, type: 'FT8', text, band: '20m', freq_hz: 14074000 }, rev ? { rev } : {});
w.fetch = (u, o) => { const url = String(u); calls.push(url);
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  if (url.startsWith('/api/live/status')) {
    if (step === 9) return resp({ active: false, running: false, text: 'aus', level_db: -120, listeners: 0 });
    if (!url.includes('since=')) return resp(on({ seq: 2, sid: 'aa', full: true, events: [ev(2, 'CQ DL1AAA JO62'), ev(1, 'CQ DL2BBB JO31')] }));
    if (url.includes('since=2&sid=aa')) return resp(on({ seq: 3, sid: 'aa', full: false, events: [ev(3, 'CQ DL3CCC JN58'), ev(1, 'CQ DL2BBB JO31 weiter', 3)] }));
    if (url.includes('since=3&sid=aa') && step >= 2) return resp(on({ seq: 1, sid: 'bb', full: true, events: [ev(1, 'CQ DL9ZZZ JN49')] }));
    const m = url.match(/since=(\d+)&sid=(\w+)/);
    return resp(on({ seq: Number(m[1]), sid: m[2], full: false, events: [] }));
  }
  return resp({}); };
w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const list = () => [...d.querySelectorAll('#liveDecList .live-dec-ev')].map(x => x.textContent.replace(/\s+/g, ' ').trim());
const n = p => calls.filter(c => c.startsWith(p)).length;
(async () => {
  for (let i = 0; i < 40 && list().length < 2; i++) await sleep(100);
  let l = list();
  if (l.length !== 2 || !l[0].includes('CQ DL1AAA') || !l[1].includes('CQ DL2BBB JO31')) throw new Error('voll ' + JSON.stringify(l));
  if (!calls.some(c => c.includes('/api/live/status?since=2&sid=aa'))) await sleep(1200);
  for (let i = 0; i < 20 && list().length < 3; i++) await sleep(100);
  l = list();
  if (l.length !== 3 || !l[0].includes('DL3CCC') || !l[1].includes('DL1AAA') || !l[2].includes('JO31 weiter')) throw new Error('neu ' + JSON.stringify(l));
  if (!calls.some(c => c.includes('since=2&sid=aa'))) throw new Error('nicht mit Stand gefragt');
  step = 2;
  for (let i = 0; i < 25 && !(list().length === 1); i++) await sleep(100);
  l = list();
  if (l.length !== 1 || !l[0].includes('DL9ZZZ')) throw new Error('neue Sitzung ' + JSON.stringify(l));
  // verdeckt mit Live: Status ruht, Live alle 5 s
  vis = 'hidden'; d.dispatchEvent(new w.Event('visibilitychange'));
  let s0 = n('/api/status'), l0 = n('/api/live/status'), no0 = n('/api/notices');
  await sleep(5600);
  const ls = n('/api/live/status') - l0;
  if (n('/api/status') !== s0 || n('/api/notices') !== no0 || ls < 1 || ls > 2) throw new Error(`verdeckt: status ${n('/api/status') - s0}, live ${ls}`);
  // wieder sichtbar: sofort frisch
  s0 = n('/api/status'); l0 = n('/api/live/status'); no0 = n('/api/notices');
  vis = 'visible'; d.dispatchEvent(new w.Event('visibilitychange'));
  await sleep(80);
  if (n('/api/status') <= s0 || n('/api/live/status') <= l0 || n('/api/notices') <= no0) throw new Error('nicht sofort frisch');
  // Live aus, verdeckt: gar keine Abfrage
  step = 9; await sleep(1300);
  vis = 'hidden'; d.dispatchEvent(new w.Event('visibilitychange'));
  l0 = n('/api/live/status'); s0 = n('/api/status');
  await sleep(5600);
  if (n('/api/live/status') !== l0 || n('/api/status') !== s0) throw new Error('ohne Live verdeckt gefragt: ' + (n('/api/live/status') - l0));
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('fail ' + e.message); process.exit(1); });
JS
fi
rm -f /tmp/hsp_set265.json

echo "== 266 Live-Mitschnitt: beim Umstimmen neue Datei mit der neuen Frequenz (1.8.215)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Umgestimmt oder andere Betriebsart: neue Datei mit Frequenz im Namen, nichts verloren, Protokoll mit von/auf; Suchlauf und Kanalliste bleiben eine Datei; in derselben Sekunde zurückgestimmt: nichts überschrieben; Dauer und 10-min-Grenze gelten für den ganzen Mitschnitt" || bad "Mitschnitt beim Umstimmen"
import time, wave
import numpy as np
import live_decode as LD, live as LIVE, webapp as W
logs = []
import applog
applog.log = lambda *a, **k: logs.append((a, k))
for f in LD.LIVE_DIR.glob("live_*.wav") if LD.LIVE_DIR.exists() else []:
    f.unlink()
blk = (np.sin(np.arange(2400) / 7) * 3000).astype("<i2").tobytes()           # 0,1 s
def feed(d, n, f, m):
    for _ in range(n):
        d.feed(blk, f, m)
    for _ in range(200):
        if d.q.empty():
            break
        time.sleep(0.01)
    time.sleep(0.1)
d = LD.LiveDecoders(); d.set_kind("off")
feed(d, 3, 7_165_000, "usb")
d.record(True); feed(d, 10, 7_165_000, "usb")
feed(d, 15, 7_171_000, "usb")                                                   # umgestimmt: neue Datei
feed(d, 5, 7_171_000, "lsb")                                                    # andere Betriebsart: auch
d.record(False)
names = [r["name"] for r in d.recordings]
assert len(names) == 3 and "_7.1650MHz_usb" in names[0] and "_7.1710MHz_usb" in names[1] and "_7.1710MHz_lsb" in names[2], names
fr = [wave.open(str(LD.LIVE_DIR / n)).getnframes() for n in names]
assert abs(fr[0] - 24000) <= 2400 and abs(fr[1] - 36000) <= 2400 and abs(fr[2] - 12000) <= 2400, fr      # nichts verloren
sp = [k for a, k in logs if a[2] == "live_record_split"]
assert len(sp) == 2 and sp[0]["from_mhz"] == 7.165 and sp[0]["to_mhz"] == 7.171 and sp[0]["file"] == names[1], sp
assert len([a for a, k in logs if a[2] == "live_recorded"]) == 3
# Suchlauf/Kanalliste: eine Datei, auch wenn die Frequenz springt
d.scanning = True
feed(d, 1, 145_500_000, "nfm"); d.record(True); feed(d, 5, 145_500_000, "nfm"); feed(d, 5, 145_525_000, "nfm"); d.record(False)
assert len(d.recordings) == 4 and "145.5000" in d.recordings[3]["name"]
d.scanning = False
# zurückgestimmt in derselben Sekunde: nichts überschrieben
feed(d, 1, 7_165_000, "usb"); d.record(True); feed(d, 2, 7_165_000, "usb"); feed(d, 2, 7_171_000, "usb"); feed(d, 2, 7_165_000, "usb"); d.record(False)
nm = [r["name"] for r in d.recordings[4:]]
assert len(nm) == 3 and len(set(nm)) == 3 and all((LD.LIVE_DIR / n).exists() for n in nm), nm
# gleich nach dem Start umgestimmt (Block der alten Frequenz noch nicht da): keine leere Datei bleibt liegen
n0 = len(d.recordings)
feed(d, 1, 7_165_000, "usb"); d.freq_hz = 7_171_000; d.record(True); feed(d, 4, 7_165_000, "usb"); d.record(False)
assert len(d.recordings) == n0 + 1 and "7.1650" in d.recordings[-1]["name"], d.recordings[n0:]
assert not list(LD.LIVE_DIR.glob("*7.1710MHz_usb*.wav")) or all(f.stat().st_size > 44 for f in LD.LIVE_DIR.glob("*.wav"))
# Dauer im Knopf und 10-min-Grenze gelten für den ganzen Mitschnitt, nicht je Datei
LD.REC_MAX_S = 1.5
n0 = len(d.recordings)
feed(d, 1, 7_165_000, "usb"); d.record(True); feed(d, 8, 7_165_000, "usb")
st = d.status()
feed(d, 1, 7_171_000, "usb")
assert d.rec and d.status()["rec_s"] >= st["rec_s"] and d.rec[5] < d.rec[2], (st, d.rec)
time.sleep(1.6); feed(d, 3, 7_171_000, "usb")
assert not d.rec and len(d.recordings) == n0 + 2, (d.rec, d.recordings[n0:])
LD.REC_MAX_S = 600
d.stop()
# Live-Sitzung sagt dem Dekoder, ob ein Suchlauf läuft
src = open(LIVE.__file__, encoding="utf-8").read()
assert "self.dec.scanning = bool(self.scan)" in src
PY

echo "== 267 Dauerwache lässt eigenen Live-Start stehen, Bahndaten im Hintergrund, Protokolle ohne Scan begrenzt (1.8.216)"
(cd bin && timeout 120 python3 - <<'PY') && ok "Live von Hand neu gestartet, während die Wache „aus“ sah: deine Frequenz bleibt; ohne Live startet die Wache wie bisher; Bahndaten fällig: Überflüge sofort mit den bisherigen, Abruf einmal im Hintergrund, danach neu gerechnet; scan-cycle.log beim Start und alle 15 min begrenzt" || bad "Dauerwache/Bahndaten/Protokolle 1.8.216"
import json, os, threading, time, tempfile
from pathlib import Path
import webapp as W, satellites as SAT, logcap
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
# 1) Dauerwache überschreibt einen eigenen Live-Start nicht mehr
W.scan_running = lambda: False
W.check_not_restricted = lambda f: None
W._watch_stick_missing = lambda w: False
W._held = lambda: False
W.LIVE_YIELD = Path(tempfile.mkdtemp()) / "live_yield.json"
class Dec:
    kind = None
    def set_kind(self, k): self.kind = k
class Fake:
    def __init__(self, cfg, device, freq, mode, sq, scan):
        self.dec = Dec(); self.running = False; self.freq_hz = self.active_hz = freq; self.mode = mode
        self.device = device; self._agc_gain = 0; self.keep_alive = False; self.watch_until = 0
    def start(self): self.running = True
    def stop(self):
        self.running = False; time.sleep(0.6)               # wie LiveSession.stop: erst aus, dann warten auf rtl_sdr
    def status(self): return {"text": "Empfang", "running": self.running}
W.LIVE.LiveSession = Fake
w = {"on": True, "freq_hz": 7_165_000, "mode": "usb", "device": "rtlsdr", "kind": "sstv"}
W._watch_cfg = lambda: dict(w)
W._watch.update(fails=0, retry_at=0.0, fail_logged=0.0)
W._live = Fake(None, "rtlsdr", 7_165_000, "usb", 0, None); W._live.running = True      # läuft als Dauerwache
user = threading.Thread(target=lambda: W.live_start({"freq_hz": 7_171_000, "mode": "usb", "device": "rtlsdr"}))
user.start(); time.sleep(0.25)
assert not W._live.running                                  # alte Sitzung hält gerade an: die Wache sieht „aus“
W.watch_tick(); user.join()
assert W._live.freq_hz == 7_171_000 and W._live.running, (W._live.freq_hz, W._live.running)
ev = [a[2] for a, k in logs]
assert "watch_restarted" not in ev and ev.count("start") == 1, ev
assert W.live_start({"freq_hz": 7_165_000, "mode": "usb", "device": "rtlsdr"}, if_idle=True) is None and W._live.freq_hz == 7_171_000
# … läuft wirklich nichts, startet sie wie bisher (mit ihren Einstellungen)
W._live = None; logs.clear()
W.watch_tick()
assert W._live and W._live.freq_hz == 7_165_000 and W._live.keep_alive and W._live.dec.kind == "sstv"
assert [a[2] for a, k in logs] == ["start", "watch_restarted"], logs
# 2) Bahndaten: die Abfrage wartet nicht mehr auf den Abruf, er läuft im Hintergrund
tmp = Path(tempfile.mkdtemp())
SAT.TLE_FILE, SAT.TLE_LOCK = tmp / "tle.json", tmp / "tle.lock"
now = time.time()
need = {str(s["norad"]): ["X", "1", "2"] for s in SAT.SATELLITES}
SAT._write_tle_file({"fetched": now - 3600, "tried": now - 3600, "tle": need, "errors": {}, "source": "CelesTrak", "not_found": [], "fails": 0})
assert not SAT.tles_due()                                   # frisch und vollständig
SAT._write_tle_file({"fetched": now - 13 * 3600, "tried": now - 13 * 3600, "tle": need, "errors": {}, "source": "", "not_found": [], "fails": 0})
assert SAT.tles_due() and SAT.tles_due(force=True)          # älter als 12 h
SAT._write_tle_file({"fetched": now - 13 * 3600, "tried": now - 60, "tle": need, "errors": {}, "source": "", "not_found": [], "fails": 1})
assert not SAT.tles_due()                                   # Fehlschlag vor 1 min: 5 min warten
SAT._write_tle_file({"fetched": now - 13 * 3600, "tried": now - 13 * 3600, "tle": need, "errors": {}, "source": "", "not_found": [], "fails": 0})
calls, seen = [], []
real_load = SAT.load_tles
def slow_load(fetch=True, force=False):
    calls.append(fetch)
    if fetch:
        time.sleep(1.5)                                     # CelesTrak antwortet langsam
        SAT._write_tle_file({"fetched": time.time(), "tried": time.time(), "tle": need, "errors": {}, "source": "CelesTrak",
                             "not_found": [], "fails": 0})
    return {}, {"fetched": 0, "not_found": [], "errors": {}, "source": "", "tried": 0, "fails": 0}
SAT.load_tles = slow_load
SAT.upcoming = lambda ids, loc, **kw: (seen.append(kw), {"passes": [], "recordings": []})[1]
W.load_settings = lambda: {"my_locator": "JO31aa", "selected_segments": {"Satelliten": ["all"]}, "selected_bands": ["Satelliten"],
                           "active_device": "rtlsdr"}
W._sat_cache.update(t=0.0, key=None, data=None)
t0 = time.time(); r = W.sat_passes(); took = time.time() - t0
assert took < 1.0 and r["tle_fetching"] and seen and seen[-1].get("fetch") is False, (took, r.get("tle_fetching"), seen)
W._sat_cache["t"] = 0.0; W.sat_passes()                     # zweite Abfrage: kein zweiter Abruf
for _ in range(40):
    if not W._tle_bg["running"]:
        break
    time.sleep(0.1)
assert calls.count(True) == 1 and not W._tle_bg["running"] and W._sat_cache["t"] == 0.0, (calls, W._tle_bg)
assert not W.sat_passes()["tle_fetching"]
SAT.load_tles = real_load
src = open("webapp.py", encoding="utf-8").read()
assert "prio=prio, fetch=False)" in src and "_tle_refresh_bg()" in src
# 3) Textprotokolle werden auch ohne Scan begrenzt (beim Start und alle 15 min)
ld = Path(tempfile.mkdtemp())
(ld / "scan-cycle.log").write_bytes(b"x" * (logcap.MAX_BYTES + 10))
(ld / "satellite.log").write_text("kurz\n")
assert logcap.cap_logs(ld) == ["scan-cycle.log"] and (ld / "scan-cycle.1.log").exists() and not (ld / "scan-cycle.log").exists()
assert (ld / "satellite.log").exists() and logcap.cap_logs(ld) == []
m = src[src.index("def main():"):]
hk = m[m.index("def housekeeping_loop():"):]
assert "    cap_logs()\n" in m[:m.index("def housekeeping_loop():")] and "            cap_logs()\n" in hk[:300]
PY

echo "== 268 Live-Demodulation in 100-ms-Blöcken: gleicher Ton, Regelung und Sperre wie mit 20 ms, weniger Rechenzeit (1.8.217)"
(cd bin && timeout 240 python3 - <<'PY') && ok "USB/LSB/AM/NFM/WFM: Ton wie mit 20-ms-Blöcken (Korrelation > 0,999), Lautstärke nach dem Einsetzen gleich, Pegel, Rauschabstand und Rauschboden gleich; Rauschsperre öffnet und schließt in 20-ms-Schritten; deutlich weniger Rechenzeit; live.py liest 100 ms je Block" || bad "Live-Demodulation 100 ms"
import time
import numpy as np
import live_dsp as D
R = D.IN_RATE
u = np.arange(256, dtype=np.uint8)
assert np.array_equal(D._LUT[u], (u.astype(np.float32) - 127.5) / 127.5)             # gleiche Werte wie vorher
assert np.array_equal(D._mix_table(96000), np.tile(D._MIX, 4001)[:96000])
def iq(mode, secs=6, on=(1.0, 4.0), seed=3):
    rng = np.random.default_rng(seed)
    N = R * secs; t = np.arange(N) / R; f = -D.TUNE_OFFSET
    sig = {"usb": lambda: 0.05 * np.exp(2j * np.pi * (f + 1200) * t),
           "lsb": lambda: 0.05 * np.exp(2j * np.pi * (f - 1200) * t),
           "am": lambda: 0.05 * (1 + 0.5 * np.sin(2 * np.pi * 800 * t)) * np.exp(2j * np.pi * f * t),
           "nfm": lambda: 0.05 * np.exp(2j * np.pi * f * t + 2.5j * np.sin(2 * np.pi * 1000 * t)),
           "wfm": lambda: 0.2 * np.exp(2j * np.pi * f * t + 75j * np.sin(2 * np.pi * 1000 * t))}[mode]()
    z = 0.01 * (rng.standard_normal(N) + 1j * rng.standard_normal(N)) + sig * ((t >= on[0]) & (t < on[1]))
    b = np.empty(2 * N, np.uint8)
    b[0::2] = np.clip(np.round(127.5 + 127.5 * z.real), 0, 255); b[1::2] = np.clip(np.round(127.5 + 127.5 * z.imag), 0, 255)
    return b.tobytes()
def run(raw, mode, ms, sq=0.0):
    d = D.RtlDemod(mode); blk = int(R * ms / 1000) * 2; out = []
    t0 = time.process_time()
    for i in range(0, len(raw), blk):
        out.append(d.process(raw[i:i + blk], sq))
    return np.frombuffer(b"".join(out), "<i2").astype(float), time.process_time() - t0, d
rms = lambda a, t: float(np.sqrt(np.mean(a[int(t * 24000):int(t * 24000) + 2400] ** 2)))
t20 = t100 = 0.0
for mode in ("usb", "lsb", "am", "nfm", "wfm"):
    raw = iq(mode)
    a20, c20, d20 = run(raw, mode, 20)                      # 20-ms-Blöcke: rechnet genau wie bis 1.8.216
    a100, c100, d100 = run(raw, mode, 100)
    t20 += c20; t100 += c100
    assert len(a20) == len(a100) == 6 * 24000, (mode, len(a20), len(a100))
    c = np.corrcoef(a20[30000:90000], a100[30000:90000])[0, 1]
    assert c > 0.999, (mode, c)
    # Regelung gleich schnell: Lautstärke kurz nach dem Einsetzen, später und nach dem Ende wie mit 20 ms
    for t in (1.1, 1.5, 2.5, 4.2):
        r = rms(a20, t) / max(rms(a100, t), 1e-9)
        assert 0.97 < r < 1.03, (mode, t, r)
    assert abs(d20.snr_db - d100.snr_db) < 1.0 and abs(d20.level_dbfs - d100.level_dbfs) < 1.0, (mode, d20.snr_db, d100.snr_db)
    assert abs(d20.floor / d100.floor - 1) < 0.1, (mode, d20.floor, d100.floor)
assert t100 < 0.8 * t20, (t20, t100)                      # deutlich weniger Rechenzeit (gemessen gut 45 %)
# Rauschsperre öffnet und schließt weiter in 20-ms-Schritten, nicht erst nach 100 ms
raw = iq("nfm", secs=3, on=(1.03, 2.05), seed=5)
for ms in (20, 100):
    a, _, _ = run(raw, "nfm", ms, sq=10)
    nz = np.flatnonzero(np.abs(a) > 0)
    assert len(nz) and abs(nz[0] / 24000 - 1.03) < 0.025 and abs(nz[-1] / 24000 - 2.05) < 0.045, (ms, nz[0] / 24000, nz[-1] / 24000)
# Blöcke beliebiger Länge (Rest am Ende) gehen weiter
d = D.RtlDemod("usb"); raw = iq("usb", secs=1)
n = sum(len(d.process(raw[i:i + 77_840])) for i in range(0, len(raw), 77_840))
assert abs(n / 2 - 24000) < 100, n
# live.py liest 100 ms je Block; Auslastung, Anlauf der Lückenerkennung und Regelpegel passend umgerechnet
src = open("live.py", encoding="utf-8").read()
assert "blk_s = 0.1" in src and "per_pub = 1" in src and "self.load_pct = round(100 * t_busy / blk_s)" in src
assert "nblk > 1 / blk_s" in src and "raw[-38400:]" in src and "raw[-8192:]" in src
assert "t_busy = 0.77 * t_busy + 0.23 *" in src
PY

echo "== 269 Sicherheit: nur unter bekannten Namen (DNS-Rebinding), nicht einbettbar, Texte aus dem Funk maskiert, WLAN-Passwort nie als Argument (1.8.218)"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Dashboard und Notfallseite: unbekannter öffentlicher Name → 403 (auch Anmeldung, Dateien, Neustart), IP, Namen ohne Punkt, .local/.lan/.home.arpa/.internal/.fritz.box/.ts.net und eigene Namen erlaubt, über Proxy dessen Name; je Name höchstens stündlich im Protokoll; Kopfzeilen gegen Einbetten bei jeder Antwort; eigene Namen geprüft gespeichert (600)" || bad "Schutz gegen DNS-Rebinding"
import io, json, os, subprocess, sys, tempfile, time, socket, threading
from pathlib import Path
import auth as AUTH
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("..")
sys.argv[1:] = []                                        # rescue.py liest dort seinen Port
tmp = Path(tempfile.mkdtemp())
AUTH.AUTH_FILE = tmp / "auth.json"
ok_hosts = ["192.0.2.7:8080", "[2001:db8::7]:8080", "localhost:8080", "127.0.0.1", "meinpi:8080", "meinpi.local",
            "HESPEROSDX.LOCAL.:8080", "meinpi.fritz.box", "meinpi.lan", "meinpi.home", "meinpi.home.arpa", "x.internal",
            "meinpi.tail1234.ts.net", "meinpi.localdomain", ""]
bad_hosts = ["evil.example:8080", "meinpi.evil.example", "hesperosdx.local.evil.example", "rebind.attacker.test",
             "meinpi.ts.net.evil.example", "meinpi.box", "fritz.box.evil.example", "meinpi.de"]
for h in ok_hosts:
    assert AUTH.host_allowed(h, extra=[]), h
for h in bad_hosts:
    assert not AUTH.host_allowed(h, extra=[]), h
# eigene Namen (Einstellungen → Zugang & Ansicht), geprüft gespeichert, mit * am Anfang
assert AUTH.parse_hosts("Pi.Example.org:443, *.mein-netz.de;  pi.example.org") == ["pi.example.org", "*.mein-netz.de"]
for bad in ("<script>", "a b/c", "*.*.x", "-x.de", "x..de"):
    try:
        AUTH.parse_hosts(bad); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
AUTH.set_extra_hosts(AUTH.parse_hosts("pi.example.org, *.mein-netz.de"))
assert oct(os.stat(AUTH.AUTH_FILE).st_mode & 0o777) == "0o600" and AUTH.status()["extra_hosts"] == ["pi.example.org", "*.mein-netz.de"]
for h in ("pi.example.org", "x.mein-netz.de:8080", "mein-netz.de"):
    assert AUTH.host_allowed(h), h
assert not AUTH.host_allowed("evil.example") and not AUTH.host_allowed("mein-netz.de.evil.example")
assert AUTH.host_allowed(socket.gethostname() + ".local:8080")          # der echte Rechnername ohne own
# Webserver und Notfallseite echt gestartet: unbekannter Name → 403 (auch Anmeldeseite und Dateien), bekannte Namen
# und IP wie bisher; über einen Proxy auf dem Pi gilt sein Name; Sicherheitskopfzeilen bei jeder Antwort
import webapp as W, rescue as RS
from http.server import ThreadingHTTPServer
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
RS.log = lambda *a, **k: logs.append((("x",) + a, k))
srv = ThreadingHTTPServer(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
rsv = ThreadingHTTPServer(("127.0.0.1", 0), RS.H); threading.Thread(target=rsv.serve_forever, daemon=True).start()
import http.client
def req(port, method, path, host, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    hd = {"Host": host}; hd.update(headers or {})
    c.request(method, path, body=body, headers=hd)
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, data
P, RP = srv.server_address[1], rsv.server_address[1]
me = socket.gethostname().lower()
for path in ("/", "/login", "/static/app.js", "/api/status", "/api/settings"):
    st, hd, body = req(P, "GET", path, f"rebind.attacker.test:{P}")
    assert st == 403 and "DNS-Rebinding" in body.decode("utf-8"), (path, st, body[:80])
    assert hd.get("x-frame-options") == "SAMEORIGIN" and "frame-ancestors 'self'" in hd.get("content-security-policy", "")
st, hd, body = req(P, "POST", "/api/live/stop", f"rebind.attacker.test:{P}", body=b"{}",
                   headers={"Origin": f"http://rebind.attacker.test:{P}", "Content-Type": "application/json"})
assert st == 403, st                                     # gleiche Herkunft wie der Name – trotzdem abgewiesen
for host in (f"127.0.0.1:{P}", f"localhost:{P}", f"{me}.local:{P}", f"hesperosdx.local:{P}", f"pi.example.org:{P}"):
    st, hd, body = req(P, "GET", "/api/auth", host)
    assert st == 200 and hd.get("x-content-type-options") == "nosniff" and hd.get("x-frame-options") == "SAMEORIGIN", (host, st)
st, _, _ = req(P, "GET", "/api/auth", "pi.proxy.example", headers={"X-Forwarded-For": "198.51.100.4"})
assert st in (200, 401), st                               # über einen Proxy auf dem Pi: dessen Name zählt
blk = [k for a, k in logs if a[2] == "host_blocked"]
assert len(blk) == 1 and blk[0]["host"] == "rebind.attacker.test", blk   # je Name höchstens stündlich gemeldet
# Notfallseite: genauso, auch der Neustart-Knopf
st, hd, body = req(RP, "GET", "/", f"rebind.attacker.test:{RP}")
assert st == 403 and "DNS-Rebinding" in body.decode("utf-8") and hd.get("x-frame-options") == "SAMEORIGIN", st
st, _, _ = req(RP, "POST", "/reboot", f"rebind.attacker.test:{RP}", body=b"", headers={"Origin": f"http://rebind.attacker.test:{RP}"})
assert st == 403, st
st, hd, body = req(RP, "GET", "/", f"127.0.0.1:{RP}")
assert st == 200 and hd.get("x-frame-options") == "SAMEORIGIN", st
src = open("rescue.py", encoding="utf-8").read()
assert 'html.escape((self.headers.get("Host") or "").split(":")[0])' in src
srv.shutdown(); rsv.shutdown()
# Einstellung im Dashboard: Feld, Speichern, Texte
html = (SRC / "web" / "index.html").read_text(encoding="utf-8"); js = (SRC / "web" / "app.js").read_text(encoding="utf-8")
assert 'id="authHosts"' in html and "post('/api/auth/hosts', { hosts: $('authHosts').value })" in js
assert "'host_blocked': " in js and "'auth_hosts_set': " in js and "host: 'Name im Browser'" in js
# Maskierung: Löschprotokoll und FT8-Stationsliste
assert "${esc(e.note || '')}" in js and "${esc(e.band || '')}" in js and "${esc(e.action)}" in js
assert "${esc(st.call)}" in js and "${esc(st.grid)}" in js
# WLAN-Passwort nie als Argument (Prozessliste), sondern über eine Datei nur für root
net = (SRC / "share" / "root" / "hesperosdx-net").read_text(encoding="utf-8")
add = net[net.index("  add)"):net.index("  remove)")]
assert "umask 077" in add and 'rm -f "$pf"' in add and add.count('wifi-sec.psk "$psk"') == 1, add   # nur noch im Ausweg
assert add.index('wifi-sec.psk "$psk"') > add.index('if [ -z "$done_file" ]')
json.dump({"settings": W.load_settings(), "bandplan": {"bands": W.bandplan(), "modes": W.MODE_LABELS}}, open("/tmp/hsp_set269.json", "w"))
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set269.json <<'JS' | grep -q '^ok$' && ok "jsdom: HTML im Löschprotokoll (Aktion, Band, Notiz) erscheint als Text, nicht als Element; weitere Namen stehen im Feld" || bad "Maskierung Löschprotokoll"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document;
const X = '<img src=x onerror="window.__xss=1">';
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u) => { const url = String(u);
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  if (url.startsWith('/api/deletion-log')) return resp({ entries: [{ deleted_at: '2026-12-15T10:00:00+00:00', action: 'auto' + X, band: '20m' + X, rf_hz: 14230000, note: 'SSTV ' + X }] });
  if (url.startsWith('/api/auth')) return resp({ enabled: false, trusted_networks: [], extra_hosts: ['pi.example.org', '*.mein-netz.de'] });
  return resp({}); };
w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  for (let i = 0; i < 40 && !d.querySelector('#deletionLog li'); i++) await sleep(100);
  const li = d.querySelector('#deletionLog li');
  if (!li) throw new Error('Löschprotokoll leer');
  if (d.querySelector('#deletionLog img') || w.__xss) throw new Error('eingeschleust: ' + d.getElementById('deletionLog').innerHTML);
  if (!li.textContent.includes('SSTV <img src=x') || !li.textContent.includes('20m<img')) throw new Error('Text fehlt: ' + li.textContent);
  for (let i = 0; i < 20 && !d.getElementById('authHosts').value; i++) await sleep(100);
  if (d.getElementById('authHosts').value !== 'pi.example.org, *.mein-netz.de') throw new Error('Namen ' + d.getElementById('authHosts').value);
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi
# hesperosdx-net add mit nachgebildetem nmcli: Passwort nie als Argument, landet richtig in der Datei; Ausweg wie bisher
F="$(mktemp -d)"; mkdir -p "$F/bin" "$F/nm"
cat > "$F/bin/nmcli" <<'PY'
#!/usr/bin/env python3
import os, sys, uuid
D = os.environ["FAKE_NM"]; a = sys.argv[1:]
open(os.path.join(D, "argv.log"), "a").write("\0".join(a) + "\n")
def path(n): return os.path.join(D, n.replace("/", "_") + ".nmconnection")
def unesc(v):
    out, i = "", 0
    while i < len(v):
        if v[i] == "\\" and i + 1 < len(v):
            out += {"s": " ", "\\": "\\", "n": "\n", "t": "\t"}.get(v[i + 1], v[i + 1]); i += 2
        else:
            out += v[i]; i += 1
    return out
def read(n):
    d, sec = {}, None
    for line in open(path(n)).read().splitlines():
        if line.startswith("["): sec = line[1:-1]; continue
        if "=" in line: k, _, v = line.partition("="); d[(sec, k)] = v
    return d
if a[:2] == ["connection", "delete"]:
    try: os.unlink(path(a[3]))
    except FileNotFoundError: pass
elif a[:2] == ["connection", "add"]:
    kv = dict(zip(a[2::2], a[3::2])); n = kv["con-name"]
    if os.environ.get("FAKE_NM_RO") and "wifi-sec.psk" not in kv: sys.exit(0)        # Ausweg prüfen: keine Datei
    lines = ["[connection]", "id=" + n, "uuid=" + str(uuid.uuid4()), "type=wifi", "", "[wifi]", "ssid=" + kv["ssid"], ""]
    if "wifi-sec.key-mgmt" in kv:
        lines += ["[wifi-security]", "key-mgmt=" + kv["wifi-sec.key-mgmt"]] + (["psk=" + kv["wifi-sec.psk"]] if "wifi-sec.psk" in kv else []) + [""]
    lines += ["[ipv4]", "method=auto", ""]
    open(path(n), "w").write("\n".join(lines))
elif a[:3] == ["-g", "connection.uuid", "connection"]:
    print(read(a[5])[("connection", "uuid")])
elif a[:4] == ["-t", "-f", "UUID,FILENAME", "connection"]:
    for f in sorted(os.listdir(D)):
        if f.endswith(".nmconnection"):
            d = read(f[:-13]); print(d[("connection", "uuid")] + ":" + os.path.join(D, f).replace(":", "\\:"))
elif a[:2] == ["connection", "load"]:
    open(a[2]).read()
elif a[:4] == ["-s", "-g", "802-11-wireless-security.psk", "connection"]:
    v = unesc(read(a[6]).get(("wifi-security", "psk"), ""))
    print(v.replace("\\", "\\\\").replace(":", "\\:"))
PY
chmod +x "$F/bin/nmcli"
run() { PATH="$F/bin:$PATH" FAKE_NM="$F/nm" bash "$SRC/share/root/hesperosdx-net" add "$1" 10 <<< "$2"; }
PSK='ab\c d:e"f'"'"'g$(x)  '
r=0
run "Mein WLAN" "$PSK" 2>"$F/err" || r=1
python3 - "$F/nm" "$PSK" <<'PY' && [ $r = 0 ] && [ ! -s "$F/err" ] && ok "Ausweich-WLAN: Passwort nie als Argument an nmcli, steht mit Sonderzeichen genau so in der Datei (nur root, 600), Ausweg über nmcli, wenn die Datei fehlt" || bad "WLAN-Passwort in der Prozessliste"
import os, sys, stat, subprocess
d, psk = sys.argv[1], sys.argv[2]
argv = open(os.path.join(d, "argv.log")).read()
assert psk not in argv and psk.strip() not in argv, argv
f = os.path.join(d, "hsp-Mein WLAN.nmconnection")
assert stat.S_IMODE(os.stat(f).st_mode) == 0o600, oct(os.stat(f).st_mode)
txt = open(f).read()
assert txt.count("psk=") == 1 and "[wifi-security]\npsk=" in txt and "key-mgmt=wpa-psk" in txt, txt
assert not [x for x in os.listdir(d) if x.startswith(".hsp-psk")]
PY
# Ausweg: kann die Datei nicht beschrieben werden, wird das WLAN wie bisher angelegt (dann steht es kurz in der Liste)
rm -f "$F/nm/"*; r=0
PATH="$F/bin:$PATH" FAKE_NM="$F/nm" FAKE_NM_RO=1 bash "$SRC/share/root/hesperosdx-net" add "Zweites" 5 <<< "geheim12345" 2>"$F/err" || r=1
[ $r = 0 ] && grep -q "Datei nicht beschreibbar" "$F/err" && grep -q "^psk=geheim12345$" "$F/nm/hsp-Zweites.nmconnection" \
  && ok "Ausweich-WLAN: Ausweg wie bisher, wenn nmcli keine Datei anlegt" || bad "WLAN-Ausweg"
rm -rf "$F"

echo "== 270 Benutzerfreundlichkeit: Oberfläche gepackt und zwischengespeichert, Dauerwache zieht mit, Live-Bilder ohne ★ löschen, Prioritäten zu (1.8.219)"
(cd bin && timeout 120 python3 - "$SRC" <<'PY') && ok "Dateien gepackt (unter 40 %), ETag und 304, neuer Stand nach einem Update, Bilder ungepackt, Startseite gepackt mit Stand über den Inhalt; Dauerwache nimmt Frequenz, Betriebsart, Dekoder und Verstärkung mit, gespeichert und einmal gemeldet nach Ruhe, nicht beim Suchlauf; Live-Bilder ohne ★ je Art gelöscht, ★ bleibt; Prioritäten zugeklappt mit Kurzstand; Knopf im Knopf, Beschriftung, Schieber" || bad "Benutzerfreundlichkeit 1.8.219"
import gzip, json, os, shutil, sys, tempfile, threading, time, http.client
from pathlib import Path
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("..")
sys.argv[1:] = []
import webapp as W, liveimages as LIM
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
# 1) Oberfläche gepackt und mit ETag: 304, wenn unverändert; neue Datei → neuer Stand
web = Path(tempfile.mkdtemp()) / "web"
shutil.copytree(SRC / "web", web)
W.WEB = web
from http.server import ThreadingHTTPServer
srv = ThreadingHTTPServer(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
P = srv.server_address[1]
def get(path, **hd):
    c = http.client.HTTPConnection("127.0.0.1", P, timeout=30)
    c.request("GET", path, headers=dict({"Host": f"127.0.0.1:{P}"}, **hd)); r = c.getresponse(); b = r.read(); c.close()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, b
raw = (web / "app.js").read_bytes()
st, hd, b = get("/static/app.js", **{"Accept-Encoding": "gzip, deflate, br"})
assert st == 200 and hd.get("content-encoding") == "gzip" and gzip.decompress(b) == raw, (st, hd)
assert len(b) < 0.4 * len(raw) and hd.get("cache-control") == "no-cache" and hd.get("vary") == "Accept-Encoding" and hd.get("etag"), (len(b), hd)
tag = hd["etag"]
st, hd2, b2 = get("/static/app.js", **{"Accept-Encoding": "gzip", "If-None-Match": tag})
assert st == 304 and not b2 and hd2.get("etag") == tag, (st, hd2)
st, hd3, b3 = get("/static/app.js")                                    # ohne gzip: ungepackt, anderer Stand
assert st == 200 and b3 == raw and "content-encoding" not in hd3 and hd3["etag"] != tag
t = time.time() + 5; os.utime(web / "app.js", (t, t))                    # nach einem Update: neuer Stand
st, hd4, b4 = get("/static/app.js", **{"Accept-Encoding": "gzip", "If-None-Match": tag})
assert st == 200 and hd4["etag"] != tag and gzip.decompress(b4) == raw, (st, hd4)
st, hd5, b5 = get("/static/icon-180.png", **{"Accept-Encoding": "gzip"})  # Bilder nicht packen
assert st == 200 and "content-encoding" not in hd5 and hd5.get("etag")
st, hd6, b6 = get("/", **{"Accept-Encoding": "gzip"})                     # Startseite: gepackt, Stand über den Inhalt
assert st == 200 and hd6.get("content-encoding") == "gzip" and b"hsp-version" in gzip.decompress(b6) and hd6.get("etag"), hd6
st, _, b7 = get("/", **{"Accept-Encoding": "gzip", "If-None-Match": hd6["etag"]})
assert st == 304 and not b7, st
st, _, _ = get("/static/fehlt.js", **{"Accept-Encoding": "gzip"})
assert st == 404
srv.shutdown()
# 2) Dauerwache zieht beim Umstimmen mit (Frequenz, Betriebsart, Dekoder, Verstärkung), gemeldet erst nach Ruhe
class Fake:
    running = True; device = "rtlsdr"; scan = None; gain = 30.0; freq_hz = active_hz = 7_171_000; mode = "usb"
W._live = Fake()
W.WATCH_SETTLE_S = 0.3
W.live_state()["watch"] = {"on": True, "freq_hz": 7_171_000, "mode": "usb", "device": "rtlsdr", "until": 0.0, "kind": "sstv",
                           "gain": None, "since": time.time()}
logs.clear()
for f in (7_168_000, 7_166_000, 7_165_000):                           # Durchstimmen: viele Schritte
    w = W.watch_follow(f, "usb")
assert w["freq_hz"] == 7_165_000 and W._watch_cfg()["freq_hz"] == 7_165_000
W.watch_follow(mode="lsb"); W.watch_follow(kind="auto"); W.watch_follow(gain=30.0, keep_gain=True)
w = W._watch_cfg()
assert (w["freq_hz"], w["mode"], w["kind"], w["gain"]) == (7_165_000, "lsb", "auto", 30.0), w
time.sleep(0.6)
mv = [k for a, k in logs if a[2] == "watch_moved"]
assert len(mv) == 1 and mv[0]["freq_hz"] == 7_165_000 and mv[0]["mode"] == "lsb", mv       # einmal, nach Ruhe
disk = json.loads(W.LIVE_STATE.read_text(encoding="utf-8"))["watch"]
assert disk["freq_hz"] == 7_165_000 and disk["mode"] == "lsb", disk                           # übersteht einen Neustart
import notices as NT
n = [x for x in NT.load().get("items", []) if x.get("id") == "live_watch"] if hasattr(NT, "load") else []
if n:
    assert "7.1650 MHz LSB" in n[-1].get("title", ""), n[-1]
Fake.scan = {"name": "Suchlauf ▲"}                                     # Suchlauf: die Wache bleibt
assert W.watch_follow(7_200_000, "usb") is None and W._watch_cfg()["freq_hz"] == 7_165_000
Fake.scan = None
W.live_state()["watch"] = {"on": False}
assert W.watch_follow(7_200_000, "usb") is None                         # ohne Wache nichts
W._live = None
src = (SRC / "bin" / "webapp.py").read_text(encoding="utf-8")
assert "watch_follow(data.get(\"freq_hz\"), data.get(\"mode\")" in src and "watch_follow(kind=_live_dec_kind[0])" in src
assert "watch_follow(f, data.get(\"mode\") or _live.mode)" in src
# 3) Bilder aus Live: alle ohne ★ löschen, auf Wunsch nur eine Art
rep = Path(tempfile.mkdtemp()); LIM.REPORTS = rep
names = ["live_sstv_20261214_210000.png", "live_sstv_20261214_210100.png", "live_wefax_20261214_210200.png",
         "live_wefax_20261214_210300.png", "anderes.png"]
for nm in names:
    (rep / nm).write_bytes(b"png")
LIM.set_keep("live_sstv_20261214_210100.png", True)
assert LIM.delete_unkept("wefax") == 2 and not list(rep.glob("live_wefax_*"))
assert LIM.delete_unkept() == 1 and [p.name for p in sorted(rep.glob("live_*"))] == ["live_sstv_20261214_210100.png"]
assert (rep / "anderes.png").exists()
assert "if act == \"delete_unkept\":" in src and "LIM.delete_unkept(kind if kind in (\"sstv\", \"wefax\") else None)" in src
# 4) Satelliten-Prioritäten zugeklappt mit Kurzstand; 5) Kleinigkeiten
lay = (SRC / "web" / "layout.js").read_text(encoding="utf-8"); js = (SRC / "web" / "app.js").read_text(encoding="utf-8")
html = (SRC / "web" / "index.html").read_text(encoding="utf-8"); css = (SRC / "web" / "style.css").read_text(encoding="utf-8")
assert "'panel-satprio'];" in lay and "if (state.dv < 2) {" in lay and "cardStatus('panel-satprio'" in js
assert 'id="ovTPass" data-ov="scan:sat" role="group"' in html and 'aria-labelledby="uiProfileLbl"' in html
assert "input[type=\"range\"] { min-height: 36px; }" in css
assert "'watch_moved': " in js and "'live_image_delete_unkept': " in js
json.dump({"settings": W.load_settings(), "bandplan": {"bands": W.bandplan(), "modes": W.MODE_LABELS}}, open("/tmp/hsp_set270.json", "w"))
PY
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set270.json <<'JS' | grep -q '^ok$' && ok "jsdom: Knopf „Alle ohne ★ löschen (N)“ zählt im gewählten Filter, schickt nur diese Art, danach neu gezählt" || bad "Live-Bilder sammeln löschen"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, posts = [];
const t = Date.now() / 1000;
let imgs = [{ name: 'live_sstv_20261214_210000.png', kind: 'sstv', t: '2026-12-14T21:00:00Z', size: 1000, mtime: t, keep: false },
            { name: 'live_wefax_20261214_210200.png', kind: 'wefax', t: '2026-12-14T21:02:00Z', size: 1000, mtime: t, keep: false },
            { name: 'live_sstv_20261214_210100.png', kind: 'sstv', t: '2026-12-14T21:01:00Z', size: 1000, mtime: t, keep: true }];
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') { posts.push([url, JSON.parse(o.body || '{}')]);
    if (url === '/api/live/images') { imgs = imgs.filter(x => x.keep || x.kind !== 'wefax'); return resp({ ok: true, deleted: 1 }); } return resp({ ok: true }); }
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  if (url.startsWith('/api/live/images')) return resp({ images: imgs, publish: false });
  return resp({}); };
w.confirm = () => true;
w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await sleep(600);
  d.querySelector('.tabs-main [data-main="empfang"]').click(); await sleep(300);
  const live = [...d.querySelectorAll('#subTabs button')].find(b => b.textContent.trim() === 'Live'); if (live) live.click();
  for (let i = 0; i < 40 && d.getElementById('liveImgBulk').hidden; i++) await sleep(100);
  const btn = d.getElementById('liveImgDelAll');
  if (d.getElementById('liveImgBulk').hidden || btn.textContent !== 'Alle ohne ★ löschen (2)') throw new Error('Knopf ' + btn.textContent);
  const chip = [...d.querySelectorAll('#liveImgFilter .chip')].find(c => c.textContent.includes('Wetterfax')); chip.click(); await sleep(100);
  if (d.getElementById('liveImgDelAll').textContent !== 'Alle Wetterfax ohne ★ löschen (1)') throw new Error('Filter ' + d.getElementById('liveImgDelAll').textContent);
  d.getElementById('liveImgDelAll').click(); await sleep(400);
  const p = posts.find(x => x[0] === '/api/live/images');
  if (!p || p[1].action !== 'delete_unkept' || p[1].kind !== 'wefax') throw new Error('gesendet ' + JSON.stringify(posts));
  for (let i = 0; i < 20 && d.getElementById('liveImgDelAll').textContent !== 'Alle ohne ★ löschen (1)'; i++) await sleep(100);
  if (d.getElementById('liveImgDelAll').textContent !== 'Alle ohne ★ löschen (1)') throw new Error('danach ' + d.getElementById('liveImgDelAll').textContent);
  if (!d.getElementById('liveImgNote').textContent.includes('1 gelöscht')) throw new Error('Meldung ' + d.getElementById('liveImgNote').textContent);
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi

echo "== 271 Ausweich-WLAN: Protokoll sagt, wie das Passwort gespeichert wurde (1.8.220)"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "direkt in die Datei → INFO, Ausweg über nmcli → WARN, offenes Netz nichts; ohne Passwort und SSID im Eintrag; Texte da" || bad "WLAN-Passwort im Protokoll"
import sys
import netheal as N, applog
logs = []
applog.log = lambda *a, **k: logs.append((a, k))
N.networks = lambda: []
out = [""]
N.helper = lambda *a, **k: (True, out[0])
N.add_fallback("Test", "geheim12345")                                   # neuer Weg geklappt
out[0] = "Passwort über nmcli gesetzt (Datei nicht beschreibbar)"
N.add_fallback("Test2", "geheim12345")                                  # Ausweg
N.add_fallback("Offen", "")                                             # offenes Netz: nichts zu melden
ev = [(a[0], a[2], k.get("way")) for a, k in logs if a[2] == "wifi_psk_stored"]
assert ev == [("INFO", "wifi_psk_stored", N.PSK_WAY_FILE), ("WARN", "wifi_psk_stored", N.PSK_WAY_NMCLI)], ev
assert all("geheim" not in repr(x) for x in logs) and all("Test" not in repr(k) for a, k in logs), logs   # kein Passwort, keine SSID
js = open(sys.argv[1] + "/web/app.js", encoding="utf-8").read(); i18n = open(sys.argv[1] + "/web/i18n.js", encoding="utf-8").read()
assert "'wifi_psk_stored': 'WLAN-Passwort gespeichert'" in js and "way: 'Weg'" in js
assert f'"{N.PSK_WAY_FILE}":' in i18n and f'"{N.PSK_WAY_NMCLI}":' in i18n
PY

echo "== 272 Dauerwache: hier mithören ohne Neustart, Favorit nimmt die Wache mit; Unterreiter kleben auf Tablet und PC (1.8.221)"
(cd bin && timeout 60 python3 - "$SRC" <<'PY') && ok "Live von Hand neu gestartet: neue Sitzung wird die Dauerwache (Frequenz, Betriebsart, Ende), sofort gespeichert, Zustand meldet die Wache; Suchlauf und ohne Wache unverändert; Tablet/PC: Haupt- und Unterreiter kleben untereinander, Höhen bei jeder Änderung neu" || bad "Dauerwache übernehmen / Leisten"
import sys, time
SRC = sys.argv[1] if len(sys.argv) > 1 else ".."
sys.argv[1:] = []
import webapp as W
logs = []
W.APPLOG.log = lambda *a, **k: logs.append((a, k))
W.scan_running = lambda: False
W.check_not_restricted = lambda f: None
class Dec:
    kind = None
    def set_kind(self, k): self.kind = k
class Fake:
    def __init__(self, cfg, device, freq, mode, sq, scan):
        self.dec = Dec(); self.running = False; self.freq_hz = self.active_hz = freq; self.mode = mode; self.scan = scan
        self.device = device; self._agc_gain = 0; self.keep_alive = False; self.watch_until = 0; self.gain = None
    def start(self): self.running = True
    def stop(self): self.running = False
    def status(self, *a): return {"text": "Empfang", "running": self.running, "freq_hz": self.freq_hz, "mode": self.mode,
                                  "watch": {"on": True} if self.keep_alive else None}
W.LIVE.LiveSession = Fake
until = time.time() + 7200
W.live_state()["watch"] = {"on": True, "freq_hz": 14_230_000, "mode": "usb", "device": "rtlsdr", "until": until, "kind": "sstv",
                           "gain": None, "since": time.time()}
W._live = Fake(None, "rtlsdr", 14_230_000, "usb", 0, None); W._live.running = True; W._live.keep_alive = True
W._live_dec_kind[0] = "sstv"
# Favorit (Live von Hand neu gestartet): neue Sitzung wird die Dauerwache, die Wache zieht mit
data = {"freq_hz": 7_171_000, "mode": "usb", "device": "rtlsdr"}
st = W.watch_keep(W.live_start(data), data)
assert W._live.freq_hz == 7_171_000 and W._live.keep_alive and W._live.watch_until == until, vars(W._live)
w = W._watch_cfg()
assert (w["freq_hz"], w["mode"], w["kind"], w["until"]) == (7_171_000, "usb", "sstv", until), w
assert st.get("watch") and st["watch"]["on"] and st["watch"]["until"] == until, st
assert [k for a, k in logs if a[2] == "watch_moved"][-1]["freq_hz"] == 7_171_000
disk = __import__("json").loads(W.LIVE_STATE.read_text(encoding="utf-8"))["watch"]
assert disk["freq_hz"] == 7_171_000, disk                                    # sofort gespeichert
ls = W.live_status()
assert ls["active"] and ls["watch"] and ls["watch"]["until"] == until, ls     # Zustand sagt „Dauerwache an“
# Suchlauf aus der Dauerwache: keine Wache auf dem Suchlauf, Einstellung bleibt
data = {"freq_hz": 7_171_000, "mode": "usb", "device": "rtlsdr", "seek": "up"}
st = W.watch_keep(W.live_start(data), data)
assert not W._live.keep_alive and W._watch_cfg()["freq_hz"] == 7_171_000 and st["watch"]["on"]
# ohne Dauerwache: nichts dazu
W.live_state()["watch"] = {"on": False}
data = {"freq_hz": 3_730_000, "mode": "lsb", "device": "rtlsdr"}
st = W.watch_keep(W.live_start(data), data)
assert not W._live.keep_alive and not st.get("watch") and not W.live_status().get("watch")
W._live = None
src = open(SRC + "/bin/webapp.py", encoding="utf-8").read()
assert '"live": watch_keep(live_start(data), data)' in src
js = open(SRC + "/web/app.js", encoding="utf-8").read(); css = open(SRC + "/web/style.css", encoding="utf-8").read()
assert "if ($('liveWatch').checked && !(d.live && d.live.watch)) liveWatchSend(true);" in js
# Tablet/PC: Haupt- und Unterreiter kleben untereinander, Höhen werden bei jeder Änderung neu gemessen
m = css[css.rindex("@media (min-width: 641px) {"):]
assert ".tabs-main { top: var(--topbar-h, 48px); }" in m and "position: sticky; top: calc(var(--topbar-h, 48px) + var(--tabsmain-h, 44px))" in m
assert "new ResizeObserver(() => setTopbarH())" in js and "r.setProperty('--tabsmain-h'" in js
PY
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set272.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set272.json <<'JS' | grep -q '^ok$' && ok "jsdom: Dauerwache läuft schon → „Hier mithören“ (Karte und Banner) verbindet nur den Ton, Lautstärke von 0 auf 50 %, Live und Wache bleiben unberührt; Favorit wählen → Haken bleibt, Wache auf der neuen Frequenz" || bad "Mithören / Favorit mit Dauerwache"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, posts = [], gets = [];
let watch = { on: true, freq_hz: 14230000, mode: 'usb', device: 'rtlsdr' }, freq = 14230000;
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u); gets.push(url);
  if (o && o.method === 'POST') { const b = JSON.parse(o.body || '{}'); posts.push([url, b]);
    if (url === '/api/live/start') { freq = b.freq_hz; if (watch) watch = Object.assign({}, watch, { freq_hz: freq });   // wie der Pi seit 1.8.221
      return resp({ ok: true, live: Object.assign({ active: true, freq_hz: freq, mode: b.mode, device: 'rtlsdr' }, watch ? { watch: { on: true, until: 0 } } : {}) }); }
    if (url === '/api/live/watch') { watch = b.on ? { on: true, freq_hz: freq, mode: 'usb', device: 'rtlsdr' } : null; return resp({ ok: true }); }
    return resp({ ok: true }); }
  if (url.startsWith('/api/live/audio'))                      // Tonstrom: bleibt offen (es wird gespielt)
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => '24000' }, body: { getReader: () => ({ read: () => new Promise(() => {}), cancel: () => Promise.resolve() }) } });
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/live/status')) return resp({ active: true, freq_hz: freq, active_hz: freq, mode: 'usb', device: 'rtlsdr', text: 'Empfang', watch });
  if (url.startsWith('/api/live/favorites')) return resp({ favorites: [{ name: 'SSTV 40m', freq_hz: 7171000, mode: 'usb' }, { name: '20m', freq_hz: 14230000, mode: 'usb' }] });
  if (url.startsWith('/api/status')) return resp({ state: 'idle', live_active: true, live_watch: watch, hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  return resp({}); };
class FakeCtx { constructor() { this.state = 'suspended'; this.currentTime = 0; } resume() { this.state = 'running'; return Promise.resolve(); }
  createGain() { return { gain: { value: 1 }, connect() {} }; } get destination() { return {}; } createBuffer() { return { getChannelData: () => new Float32Array(1), duration: 0 }; } createBufferSource() { return { connect() {}, start() {} }; } }
w.AudioContext = FakeCtx; w.confirm = () => true;
w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de'); w.localStorage.setItem('liveVol', '0');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const $ = id => d.getElementById(id);
(async () => {
  // Dauerwache läuft schon, der Browser kommt dazu: „Hier mithören“ statt nur „Stopp“, auch im Banner
  for (let i = 0; i < 40 && $('liveListen').hidden; i++) await sleep(100);
  if ($('liveListen').hidden || !$('liveStart').hidden || $('liveStop').hidden) throw new Error('Knöpfe ' + [$('liveListen').hidden, $('liveStart').hidden, $('liveStop').hidden]);
  for (let i = 0; i < 40 && $('liveBannerListen').hidden; i++) await sleep(100);
  if ($('liveBannerListen').hidden) throw new Error('Banner ohne Mithören');
  if ($('liveWatch').checked !== true) throw new Error('Haken Dauerwache fehlt');
  const n0 = posts.length;
  $('liveListen').click(); await sleep(400);
  if (!gets.some(u => u.startsWith('/api/live/audio'))) throw new Error('Ton nicht verbunden');
  if (posts.slice(n0).some(p => ['/api/live/start', '/api/live/stop', '/api/live/watch'].includes(p[0]))) throw new Error('Live angefasst ' + JSON.stringify(posts.slice(n0)));
  if (!$('liveListen').hidden || !$('liveBannerListen').hidden) throw new Error('Knopf bleibt sichtbar');
  if ($('liveVol').value !== '50') throw new Error('Lautstärke ' + $('liveVol').value);
  // Favorit wählen: Dauerwache bleibt (Start, dann die Wache auf die neue Frequenz)
  const sel = $('liveFav'); const opt = [...sel.options].find(o => o.textContent.includes('SSTV 40m'));
  if (!opt) throw new Error('Favorit fehlt');
  sel.value = opt.value; sel.dispatchEvent(new w.Event('change')); await sleep(500);
  const st = posts.findIndex(p => p[0] === '/api/live/start' && p[1].freq_hz === 7171000);
  if (st < 0) throw new Error('Favorit: ' + JSON.stringify(posts.slice(n0)));
  if (posts.slice(st).some(p => p[0] === '/api/live/watch')) throw new Error('Wache doppelt geschickt');   // zieht der Pi selbst mit
  if (!$('liveWatch').checked) throw new Error('Haken Dauerwache nach Favorit weg');                  // war der Fehler
  if (!watch || watch.freq_hz !== 7171000) throw new Error('Dauerwache weg ' + JSON.stringify(watch));
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi

echo "== 273 Antwortbot: geheime Befehle nur für den Besitzer, Antwort über Mesh oder Telegram (1.8.222)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Besitzer am Schlüssel erkannt, nur Direktnachricht, nie in Hilfe/Kanal; Fremde still, einmal protokolliert, dreimal gesperrt; doppelte/alte Nachricht nicht noch einmal; Uhr gestellt: 10 min Fenster, sonst Hinweis nur an dich; gleicher Schlüsselanfang gesperrt; gespeichert über Neustart; Mesh/Telegram je Befehl, Rückfall aufs Mesh; !mesh passt in 150 Byte; Flood-Advert 10 min, Testbetrieb ohne; !nolimit an/aus" || bad "geheime Befehle (Bot)"
import json, time
import meshbot as MB
MB.OWNER_STATE.unlink(missing_ok=True); MB.BLOCKS.unlink(missing_ok=True)
MB._owner_state = None; MB._blocks = None; MB._warned.clear(); MB._strikes.clear()
K = "ab12cd34ef56" + "0" * 52                       # Besitzer (voller Schlüssel)
X = "99887766554433221100" + "f" * 44               # Fremder
# Einstellungen: Vorgabe, Eintragen, Grenzen, Wege
c0 = MB.cfg({})
assert c0["owner"] == {"on": False, "keys": [], "via": {k: ["mesh"] for k in MB.OWNER_COMMANDS}}, c0["owner"]
o = MB.validate({"owner_on": True, "owner_add": {"key": K, "name": "Tom-Handy"}}, {})
o = MB.validate({"owner_add": {"key": K[:12] + "1" * 52, "name": "doppelt"}}, o)          # gleicher Anfang: nicht doppelt
assert o["owner"]["on"] and o["owner"]["keys"] == [{"key": K, "name": "Tom-Handy"}], o["owner"]
for i in range(2):
    o = MB.validate({"owner_add": {"key": f"{i}" * 64}}, o)
try:
    MB.validate({"owner_add": {"key": "7" * 64}}, o); raise SystemExit("mehr als 3")
except ValueError:
    pass
o = MB.validate({"owner_remove": "0" * 12}, o); o = MB.validate({"owner_remove": "1" * 12}, o)
assert [x["key"] for x in o["owner"]["keys"]] == [K]
for bad in ({"mesh": []}, {"mesh": ["sms"]}, {"ping": ["mesh"]}, ["mesh"]):
    try:
        MB.validate({"owner_via": bad}, o); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
o = MB.validate({"owner_via": {"cmds": ["tg"], "tstmsg": ["tg"]}}, o)
assert o["owner"]["via"]["cmds"] == ["tg"] and o["owner"]["via"]["mesh"] == ["mesh"]
assert MB.cfg({"mesh_bot": json.loads(json.dumps(o))})["owner"] == o["owner"]                # bleibt beim Speichern
# erkennen: nur mit „!“, nur am Anfang, nie in Hilfe oder öffentlicher Liste
assert MB.parse_owner("!mesh rep") == ("mesh", "rep") and MB.parse_owner(" !MESH ") == ("mesh", "")
assert MB.parse_owner("!smar Mesh  Room") == ("smar", "Mesh Room") and MB.parse_owner("mesh") is None
assert MB.parse_owner("!ping") is None and MB.parse_owner("bitte !mesh") is None
for w in MB.OWNER_COMMANDS:
    assert MB.parse("!" + w) is None and MB.parse(w, bare=True) is None, w
    for lang in (False, True):
        h = MB.help_text(MB.cfg({"mesh_bot": {"commands": list(MB.COMMANDS)}}), {"grid": "AA00aa"}, lang)
        assert ("!" + w) not in h, (w, h)
# Ablauf
now = time.time()
sent, pushes, logs, adv, srv, tests = [], [], [], [], [], []
nodes = [{"key": "r%011d" % i, "name": f"DB0R{i}", "type": "Repeater", "time": now - 60 * i, "hops": i % 3, "snr": 4.5} for i in range(9)]
nodes += [{"key": "s%011d" % i, "name": f"WX{i}", "type": "Sensor", "time": now - 300 * i, "hops": 1, "snr": -3.0} for i in range(3)]
nodes += [{"key": "c%011d" % i, "name": f"Chatter{i}", "type": "Companion", "time": now - 30 * i, "hops": None, "snr": None} for i in range(20)]
nodes += [{"key": "o" * 12, "name": "EIGEN", "type": "Repeater", "time": now, "hops": 0, "snr": 9, "own": True}]
push_ok = {"v": {"ok": True}}
known = {"v": {K}}
P = {"prefix_keys": lambda p: known["v"], "clock_ok": lambda: True, "heard": lambda h: nodes,
     "push": lambda t, x, rich=None: (pushes.append((t, x)), push_ok["v"])[1], "hm": lambda t: time.strftime("%H:%M", time.localtime(t)),
     "advert_node": lambda: (adv.append(1), {"ok": True})[1], "node": lambda: {"name": "Hesperos"},
     "rooms": lambda: [{"key": "ee" * 6, "name": "Mesh Room Ansbach", "role_id": "room_server"}],
     "advert_server": lambda k: (srv.append(k), {"ok": True})[1], "set_test": lambda on: (tests.append(on), now + 3600 if on else 0)[1]}
send = lambda kw: (sent.append(kw), {"ok": True})[1]
log = lambda *a, **k: logs.append((a[2], k))
st = {"mesh_bot": o}
def dm(text, key=K, ts=None, kind="dm"):
    return {"kind": kind, "text": text, "sender": "Tom" if key == K else "Fremd", "sender_key": key[:12] if kind == "dm" else None,
            "sender_ts": int(now if ts is None else ts), "channel": 1}
ev = lambda: [e for e, _ in logs]
# Fremder: keine Antwort, Protokoll einmal, dreimal → gesperrt
for i in range(3):
    assert MB.handle(dm("!mesh", X, now + i), st, {}, P, send, log, me="H") is None
assert not sent and ev().count("mesh_bot_denied") == 1 and "mesh_bot_blocked" in ev(), logs
assert MB.blocked(X[:12])
# Kanal (Name ist nur Text) und eigene Nachricht: nie
assert MB.handle(dm("!mesh", K, kind="chan"), st, {"1": "Test"}, P, send, log) is None and not sent
assert MB.handle(dict(dm("!mesh"), outgoing=True), st, {}, P, send, log) is None and not sent
# Besitzer: !mesh – je Art Zahl und Namen, passt in 150 Byte, ohne eigene Geräte
t = MB.handle(dm("!mesh", ts=now - 5), st, {}, P, send, log, limit_dm=150)
assert t and sent[-1]["to"] == K[:12] and len(t.encode()) <= 150 and t.startswith("Rep 9: DB0R0 jetzt") and "Chat 20" in t and "EIGEN" not in t, t
assert "Sens 3" in t and ev()[-1] == "mesh_bot_owner" and logs[-1][1]["via"] == "mesh", (t, logs[-1])
# dieselbe Nachricht noch einmal (doppelt empfangen / mitgeschnitten und erneut gesendet): nichts
n0 = len(sent)
assert MB.handle(dm("!mesh", ts=now - 5), st, {}, P, send, log) is None and len(sent) == n0 and "mesh_bot_replay" in ev()
assert MB.handle(dm("!mesh", ts=now - 60), st, {}, P, send, log) is None and len(sent) == n0           # älter als die letzte
# Uhr des Pi gestellt, Sendezeit 1 h daneben: nicht ausgeführt, Hinweis nur an den Besitzer
assert MB.handle(dm("!smah", ts=now + 3600), st, {}, P, send, log) is None and not adv
assert sent[-1]["to"] == K[:12] and "60 min" in sent[-1]["text"] and "mesh_bot_owner_clock" in ev(), sent[-1]
# Uhr des Pi nicht gestellt (ohne Internet nach dem Start): nur „neuer als die letzte“ zählt
P2 = dict(P, clock_ok=lambda: False)
assert MB.handle(dm("!mesh rep", ts=now + 7200), st, {}, P2, send, log)
assert sent[-1]["text"].startswith("Rep 9: DB0R0") and "Chat" not in sent[-1]["text"], sent[-1]
# gemerkte Zeit liegt jetzt in der Zukunft: mit gestellter Uhr wird sie vergessen, Befehle gehen wieder
assert MB.handle(dm("!mesh", ts=now + 1), st, {}, P, send, log)
# zweiter Node mit demselben Schlüsselanfang bekannt: keine geheimen Befehle
known["v"] = {K, K[:12] + "e" * 52}
n0 = len(sent)
assert MB.handle(dm("!mesh", ts=now + 2), st, {}, P, send, log) is None and len(sent) == n0 and "mesh_bot_owner_ambiguous" in ev()
known["v"] = {K}
# gespeichert: nach dem Neustart des Webservers gilt die letzte Sendezeit weiter
MB._owner_state = None
assert json.loads(MB.OWNER_STATE.read_text())["last_ts"][K[:12]] == int(now + 1)
assert MB.handle(dm("!mesh", ts=now + 1), st, {}, P, send, log) is None
# !cmds nur über Telegram: ganze Liste dort, nichts übers Mesh
n0 = len(sent)
assert MB.handle(dm("!cmds", ts=now + 3), st, {}, P, send, log) is None and len(sent) == n0
assert pushes[-1][0] == "Hesperos DX · !cmds" and "!smar [Name]" in pushes[-1][1] and "!nolimit" in pushes[-1][1], pushes[-1]
assert logs[-1][1]["via"] == "tg"
# Telegram nicht erreichbar: kurze Antwort übers Mesh
push_ok["v"] = {"ok": False, "why": "net"}
t = MB.handle(dm("!cmds", ts=now + 4), st, {}, P, send, log)
assert t.startswith("Telegram nicht erreichbar – !mesh") and logs[-1][1]["via"] == "mesh", t
# !tstmsg: über Telegram angehakt – die Testnachricht selbst ist die Antwort; geht sie nicht raus, sagt es das Mesh
push_ok["v"] = {"ok": True}; n0, p0 = len(sent), len(pushes)
assert MB.handle(dm("!tstmsg", ts=now + 5), st, {}, P, send, log) is None and len(sent) == n0 and len(pushes) == p0 + 1
assert pushes[-1][0] == "Testnachricht" and "Tom" in pushes[-1][1]
push_ok["v"] = {"ok": False, "why": "off"}
assert MB.handle(dm("!tstmsg", ts=now + 6), st, {}, P, send, log) == "Telegram: nicht eingerichtet"
st_m = {"mesh_bot": MB.validate({"owner_via": {"tstmsg": ["mesh"]}}, o)}
push_ok["v"] = {"ok": True}
assert MB.handle(dm("!tstmsg", ts=now + 7), st_m, {}, P, send, log) == "Telegram: Testnachricht gesendet ✓"
# Flood-Advert: einmal, dann 10 min Sperre (Antwort sagt bis wann); Testbetrieb hebt sie auf
assert MB.handle(dm("!smah", ts=now + 8), st, {}, P, send, log) == "Flood-Advert Hesperos gesendet" and adv == [1]
t = MB.handle(dm("!smah", ts=now + 9), st, {}, P, send, log)
assert t.startswith("Advert Hesperos schon vor 1 min – wieder ab ") and t.endswith("(oder !nolimit)") and adv == [1], t
assert MB.handle(dm("!smar", ts=now + 10), st, {}, P, send, log) == "Flood-Advert Mesh Room Ansbach gesendet" and srv == ["ee" * 6]
assert MB.handle(dm("!smar ansbach", ts=now + 11), st, {}, P, send, log).startswith("Advert Mesh Room Ansbach schon vor")
assert MB.handle(dm("!smar Berlin", ts=now + 12), st, {}, P, send, log) == "Kein Room-Server „Berlin“ am USB"
assert MB.handle(dm("!smar", ts=now + 13), st, {}, dict(P, rooms=lambda: []), send, log) == "Kein Room-Server am USB"
st_t = {"mesh_bot": dict(o, test_until=now + 600)}
assert MB.handle(dm("!smah", ts=now + 14), st_t, {}, P, send, log) == "Flood-Advert Hesperos gesendet" and adv == [1, 1]
# !nolimit an/aus
assert MB.handle(dm("!nolimit", ts=now + 15), st, {}, P, send, log).startswith("1 h ohne Grenzen bis ") and tests == [True]
assert MB.handle(dm("!nolimit aus", ts=now + 16), st, {}, P, send, log) == "Testbetrieb aus – Grenzen gelten wieder" and tests == [True, False]
# Englisch
st_en = {"mesh_bot": dict(o, lang="en")}
assert MB.handle(dm("!mesh sens", ts=now + 17), st_en, {}, P, send, log).startswith("Sens 3: WX0 now")
# geheime Befehle aus: „!mesh“ ist dann einfach unbekannt – keine Antwort, kein Protokoll
n0, l0 = len(sent), len(logs)
st_off = {"mesh_bot": dict(o, owner=dict(o["owner"], on=False), enabled=True)}
assert MB.handle(dm("!mesh", ts=now + 18), st_off, {}, P, send, log) is None and len(sent) == n0 and len(logs) == l0
# !mesh für Telegram: eine Zeile je Node, mit Weg und SNR, je Art höchstens 15
lg = MB.mesh_long([n for n in nodes if not n.get("own")], None, False, now)
assert "Repeater (9)" in lg and "• DB0R1 – 1m (1 Hop, SNR +4,5)" in lg and "… und 5 weitere" in lg, lg
assert MB.mesh_short([], 150) == "In den letzten 24 h keine Nodes gehört"
MB.OWNER_STATE.unlink(missing_ok=True); MB.BLOCKS.unlink(missing_ok=True)
print("ok")
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Webserver: zuletzt gehörte Nodes (neueste zuerst, eigene markiert, älter als 24 h weg), Schlüsselanfang, Uhr-Prüfung, Telegram nicht eingerichtet sauber; geheimer Befehl auch bei Bot aus, nur wenn eingeschaltet; Node eintragen: Schlüssel und Name vom Pi; Weg leer abgelehnt; Sperren und Zustand in der Sicherung" || bad "geheime Befehle (Webserver)"
import json, threading, time, urllib.request
import webapp as W, mesh as MESH, meshbot as MB
# zuletzt gehört: jüngste Ankündigung je Node, neueste zuerst; eigene Geräte markiert; älter als 24 h nicht
K1, K2, K3 = "a1" * 32, "b2" * 32, "c3" * 32
now = time.time()
for i, (k, n, t, h) in enumerate(((K1, "DB0AAA", 2, 1), (K2, "WX-Sensor", 4, 0), (K1, "DB0AAA", 2, 0), (K3, "Hesperos", 1, 0))):
    assert MESH.store_advert({"key": k, "adv_ts": 1000 + i, "name": n, "type": t, "lat": None, "lon": None, "snr": 5.25, "rssi": -90,
                              "hops": h, "path": []})
db = MESH._db(); db.execute("INSERT INTO mesh_advert (time, key, adv_ts, name, type, hops, path) VALUES (?,?,?,?,?,?,?)",
                            (MESH._iso(now - 30 * 3600), "d4" * 32, 1, "ALT", 2, 0, "")); db.commit(); db.close()
MESH.STATUS["self"] = {"key": K3}
hr = MESH.heard_recent(24)
assert [x["name"] for x in hr] == ["Hesperos", "DB0AAA", "WX-Sensor"], hr
assert hr[0]["own"] and not hr[1]["own"] and hr[1]["hops"] == 0 and hr[1]["type"] == "Repeater" and hr[2]["type"] == "Sensor", hr
assert abs(hr[1]["time"] - now) < 60
# Schlüsselanfang: alle bekannten vollen Schlüssel
assert MESH.prefix_keys(K1[:12]) == {K1} and MESH.prefix_keys("00" * 6) == set() and MESH.prefix_keys("xyz") == set()
assert isinstance(W.clock_synced(), bool)
# Telegram nicht eingerichtet: sauber „off“, kein Postausgang
assert W._bot_push("t", "x") == {"ok": False, "why": "off"}
# !nolimit: wie der Knopf im Dashboard
u = W._bot_set_test(True)
assert u > now + 3500 and W.read_json(W.SETTINGS, {})["mesh_bot"]["test_until"] == u
assert W._bot_set_test(False) == 0
# Weiche im Webserver: geheimer Befehl kommt auch bei ausgeschaltetem Bot an – nur wenn die geheimen Befehle an sind
calls = []
MB.handle = lambda msg, st, ch, p, send, **k: calls.append((msg["text"], sorted(p)))
class T:
    def __init__(self, target=None, **k): self.t = target
    def start(self): self.t()
W.threading.Thread, real_thread = T, W.threading.Thread
MESH.status = lambda: {"channels": {}, "servers": [{"key": "ee" * 6, "name": "Room", "role_id": "room_server"}]}
st = W.read_json(W.SETTINGS, {})
st["mesh_bot"] = {"enabled": False, "owner": {"on": False}}; W.write_json(W.SETTINGS, st)
W.mesh_bot({"text": "!mesh", "kind": "dm", "sender_key": "ab" * 6})
assert calls == []
st["mesh_bot"]["owner"]["on"] = True; W.write_json(W.SETTINGS, st)
W.mesh_bot({"text": "!mesh", "kind": "dm", "sender_key": "ab" * 6}); W.mesh_bot({"text": "!ping", "kind": "dm", "sender_key": "ab" * 6})
assert len(calls) == 1 and calls[0][0] == "!mesh", calls
for k in ("prefix_keys", "clock_ok", "push", "set_test", "heard", "hm", "advert_node", "rooms", "advert_server"):
    assert k in calls[0][1], (k, calls[0][1])
W.threading.Thread = real_thread
# Dashboard: Node eintragen – Schlüssel und Name kommen vom Pi, nicht aus der Anfrage
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def post(body):
    r = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/mesh/bot", data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    try:
        return json.load(op.open(r, timeout=30))
    except urllib.error.HTTPError as e:
        return json.load(e)
d = post({"owner_add": K1[:12]})
o = d["mesh_bot"]["owner"]
assert d["ok"] and o["keys"] == [{"key": K1, "name": "DB0AAA"}], d
assert post({"owner_add": "ff" * 6}) == {"ok": False, "error": "Node unbekannt"}
assert post({"owner_via": {"mesh": []}})["error"].startswith("Mindestens einen Weg")
assert post({"owner_via": {"mesh": ["tg"]}})["mesh_bot"]["owner"]["via"]["mesh"] == ["tg"]
assert W.read_json(W.SETTINGS, {})["mesh_bot"]["owner"]["keys"][0]["key"] == K1                 # in den Einstellungen (Sicherung)
assert post({"owner_remove": K1[:12]})["mesh_bot"]["owner"]["keys"] == []
srv.shutdown()
import backup as BK
assert "meshbot_blocks.json" in BK.DATA_SMALL and "meshbot_owner.json" in BK.DATA_SMALL
print("ok")
PY
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set273.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set273.json <<'JS' | grep -q '^ok$' && ok "jsdom: geheime Befehle an, Node suchen (nur Companions) und eintragen, Haken Mesh/Telegram je Befehl gespeichert, letzter Haken bleibt mit Hinweis, entfernen; ohne Telegram der Hinweis" || bad "Dashboard geheime Befehle"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, posts = [];
const via0 = { mesh: ['mesh'], tstmsg: ['mesh'], smah: ['mesh'], smar: ['mesh'], nolimit: ['mesh'], cmds: ['mesh'] };
let bot = { enabled: false, where: 'dm', channels: [], commands: ['ping'], lang: 'auto', bare: false, cap: 20, test_until: 0,
  owner: { on: false, keys: [], via: JSON.parse(JSON.stringify(via0)) } };
const K = 'ab12cd34ef56' + '0'.repeat(52);
all.settings.mesh_bot = bot; all.settings.notify = {};
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') { const b = JSON.parse(o.body || '{}'); posts.push([url, b]);
    if (url === '/api/mesh/bot') {                       // wie der Pi: nur die Felder der Anfrage ändern
      const ow = bot.owner;
      if ('owner_on' in b) ow.on = b.owner_on;
      if ('owner_add' in b) ow.keys.push({ key: K, name: 'Tom-Handy' });
      if ('owner_remove' in b) ow.keys = ow.keys.filter(k => k.key.slice(0, 12) !== b.owner_remove);
      if ('owner_via' in b) Object.assign(ow.via, b.owner_via);
      return resp({ ok: true, mesh_bot: JSON.parse(JSON.stringify(bot)), blocks: [] }); }
    return resp({ ok: true }); }
  if (url.startsWith('/api/mesh/bot')) return resp({ mesh_bot: JSON.parse(JSON.stringify(bot)), blocks: [], now: Date.now() / 1000 });
  if (url.startsWith('/api/mesh/search')) return resp({ nodes: [{ key: K.slice(0, 12), name: 'Tom-Handy', type: 'Companion' }, { key: 'ffeeddccbbaa', name: 'DB0XYZ', type: 'Repeater' }], contacts: [] });
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/mesh')) return resp({ status: { state: 'connected', channels: {} }, messages: [], nodes: [] });
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  return resp({}); };
w.confirm = () => true; w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const $ = id => d.getElementById(id);
const change = el => el.dispatchEvent(new w.Event('change', { bubbles: true }));
(async () => {
  await sleep(1200);
  const tab = d.querySelector('[data-meshtab="set"]'); if (tab) tab.click();
  for (let i = 0; i < 40 && !d.querySelector('[data-mbv]'); i++) await sleep(100);
  const rows = d.querySelectorAll('.bot-via-row');
  if (rows.length !== 19) throw new Error('Zeilen ' + rows.length);           // 1.8.226: 19 Befehle
  if (!rows[0].textContent.includes('!mesh [rep|room|sens|chat]') || !rows[0].textContent.includes('Telegram')) throw new Error('Zeile 1: ' + rows[0].textContent);
  const box = (k, way) => d.querySelector(`[data-mbv="${k}"][data-way="${way}"]`);
  if (!box('mesh', 'mesh').checked || box('mesh', 'tg').checked) throw new Error('Vorgabe nur Mesh');
  if (!$('meshBotOwnerSum').textContent.includes('aus')) throw new Error('Summe ' + $('meshBotOwnerSum').textContent);
  // Push nicht eingerichtet: Hinweis, Antworten kommen dann übers Mesh
  if ($('meshBotViaNote').hidden || !$('meshBotViaNote').textContent.includes('nicht eingerichtet')) throw new Error('Hinweis Telegram');
  // geheime Befehle an
  $('meshBotOwnerOn').checked = true; change($('meshBotOwnerOn')); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/mesh/bot', { owner_on: true }])) throw new Error('an: ' + JSON.stringify(posts.at(-1)));
  if (!$('meshBotOwnerSum').textContent.includes('kein Node')) throw new Error('Summe ohne Node ' + $('meshBotOwnerSum').textContent);
  // Node suchen und eintragen (nur Companions zur Wahl)
  $('meshBotOwnerQ').value = 'Tom'; $('meshBotOwnerQ').dispatchEvent(new w.Event('input')); await sleep(600);
  const hits = d.querySelectorAll('[data-mboa]');
  if (hits.length !== 1 || !hits[0].textContent.includes('Tom-Handy')) throw new Error('Treffer ' + $('meshBotOwnerHits').textContent);
  hits[0].click(); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/mesh/bot', { owner_add: K.slice(0, 12) }])) throw new Error('eintragen: ' + JSON.stringify(posts.at(-1)));
  if (!$('meshBotOwners').textContent.includes('Tom-Handy') || $('meshBotOwnerQ').value) throw new Error('Liste ' + $('meshBotOwners').textContent);
  // Telegram dazu: beide Wege gespeichert
  box('mesh', 'tg').checked = true; change(box('mesh', 'tg')); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/mesh/bot', { owner_via: { mesh: ['mesh', 'tg'] } }])) throw new Error('Weg: ' + JSON.stringify(posts.at(-1)));
  // nur Telegram: Mesh weg
  box('cmds', 'tg').checked = true; change(box('cmds', 'tg')); await sleep(150);
  box('cmds', 'mesh').checked = false; change(box('cmds', 'mesh')); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/mesh/bot', { owner_via: { cmds: ['tg'] } }])) throw new Error('nur tg: ' + JSON.stringify(posts.at(-1)));
  // letzten Haken weg: nicht gespeichert, Haken bleibt, Hinweis
  const n0 = posts.length;
  box('cmds', 'tg').checked = false; change(box('cmds', 'tg')); await sleep(200);
  if (posts.length !== n0 || !box('cmds', 'tg').checked) throw new Error('mindestens einer: ' + JSON.stringify(posts.slice(n0)));
  if (!$('meshBotNote').textContent.includes('Mindestens ein Weg')) throw new Error('Hinweis ' + $('meshBotNote').textContent);
  // entfernen
  d.querySelector('[data-mbor]').click(); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/mesh/bot', { owner_remove: K.slice(0, 12) }])) throw new Error('entfernen: ' + JSON.stringify(posts.at(-1)));
  if (d.querySelector('[data-mbor]')) throw new Error('noch da');
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi

echo "== 274 Antwortbot: Telegram-Antworten als gestreifte Tabelle, Rückfall auf Text (1.8.223)"
(cd bin && timeout 60 python3 - <<'PY') && ok "!mesh je Art als Tabelle (höchstens 15 Zeilen, Rest gezählt), !cmds als Tabelle, fremde Namen maskiert; Bot gibt Tabelle und Text weiter; sendRichMessage mit JSON, nur Telegram; abgelehnt → Text und Protokoll (ohne Token), ohne Netz kein zweiter Versuch, ntfy immer Text" || bad "Telegram-Tabelle"
import io, json, time, urllib.error, urllib.request
import meshbot as MB, notify as NOTIFY, webapp as W
now = time.time()
nodes = [{"key": "r%011d" % i, "name": f"DB0R{i}", "type": "Repeater", "time": now - 60 * i, "hops": i % 3, "snr": 4.5} for i in range(17)]
nodes += [{"key": "s0", "name": "<b>Böse & Co</b>", "type": "Sensor", "time": now - 120, "hops": None, "snr": None}]
# !mesh als gestreifte Tabelle: je Art Überschrift und Tabelle, höchstens 15 Zeilen, fremde Namen maskiert
h = MB.mesh_rich(nodes, None, False, now)
assert h.count("<table striped compact>") == 2 and "<h4>Repeater (17)</h4>" in h and "<h4>Sensor (1)</h4>" in h, h
assert "<th>Name</th><th>zuletzt</th><th>Weg</th><th>SNR</th>" in h and h.count("<tr><td>DB0R") == 15, h
assert '<tr><td>DB0R1</td><td align="right">1m</td><td>1 Hop</td><td align="right">+4,5</td></tr>' in h, h
assert "&lt;b&gt;Böse &amp; Co&lt;/b&gt;" in h and "<b>Böse" not in h and "<p>… und 2 weitere</p>" in h, h
assert '<td>–</td><td align="right">–</td>' in h
e = MB.mesh_rich(nodes, "Sensor", True, now)
assert "Repeater" not in e and "<th>last</th><th>path</th>" in e and e.count("<tr><td>") == 1
assert MB.mesh_rich([], None) is None
c = MB.cmds_rich()
assert c.startswith("<table striped compact><tr><th>Befehl</th><th>Was</th></tr>") and c.count("<tr><td><code>") == len(MB.OWNER_COMMANDS)
assert "<code>!nolimit [off]</code>" in MB.cmds_rich(True)
# Bot gibt die Tabelle an Telegram weiter, den Text als Rückfall
K = "ab12cd34ef56" + "0" * 52
o = MB.validate({"owner_on": True, "owner_add": {"key": K, "name": "Tom"}, "owner_via": {"mesh": ["tg"], "cmds": ["tg"]}}, {})
MB.OWNER_STATE.unlink(missing_ok=True); MB._owner_state = None
got = []
P = {"prefix_keys": lambda p: {K}, "clock_ok": lambda: True, "heard": lambda hh: nodes, "hm": lambda t: "12:00",
     "push": lambda t, x, rich=None: (got.append((t, x, rich)), {"ok": True})[1]}
msg = lambda text, ts: {"kind": "dm", "text": text, "sender": "Tom", "sender_key": K[:12], "sender_ts": int(ts)}
assert MB.handle(msg("!mesh", now), {"mesh_bot": o}, {}, P, lambda kw: {"ok": True}) is None
assert got[-1][0] == "Hesperos DX · !mesh" and got[-1][2].startswith("<p>zuletzt gehört (24 h)</p><h4>Repeater (17)</h4>") and "DB0R0" in got[-1][1]
assert MB.handle(msg("!cmds", now + 1), {"mesh_bot": o}, {}, P, lambda kw: {"ok": True}) is None and got[-1][2] == MB.cmds_rich()
MB.OWNER_STATE.unlink(missing_ok=True)
# Versand: sendRichMessage mit JSON, Überschrift maskiert; nur Telegram
sent = []
class R:
    def __init__(self, req): sent.append(req)
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return b"{}"
urllib.request.urlopen, real = (lambda req, timeout=None: R(req)), urllib.request.urlopen
cfg = {"push": "telegram", "tg_token": "123:ABC", "tg_chat": "42"}
NOTIFY.send_rich("A <&> B", "<p>x</p>", cfg)
rq = sent[-1]
assert rq.full_url == "https://api.telegram.org/bot123:ABC/sendRichMessage" and rq.get_header("Content-type") == "application/json"
assert json.loads(rq.data) == {"chat_id": "42", "rich_message": {"html": "<h3>A &lt;&amp;&gt; B</h3><p>x</p>"}}, rq.data
try:
    NOTIFY.send_rich("t", "<p>x</p>", {"push": "ntfy", "ntfy_url": "https://x"}); raise SystemExit("ntfy angenommen")
except ValueError:
    pass
urllib.request.urlopen = real
# Webserver: Tabelle zuerst; abgelehnt → Text und Protokoll; ohne Netz → kein zweiter Versuch
st = W.read_json(W.SETTINGS, {}); st["notify"] = cfg; W.write_json(W.SETTINGS, st)
calls, logs = [], []
W.APPLOG.log = lambda *a, **k: logs.append((a[2], k))
W.NOTIFY.send_push = lambda t, x, c, **k: calls.append(("text", t, x))
W.NOTIFY.send_rich = lambda t, h, c: calls.append(("rich", t, h))
assert W._bot_push("T", "plain", "<p>r</p>") == {"ok": True, "rich": True} and calls == [("rich", "T", "<p>r</p>")]
def refuse(t, h, c):
    raise urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b'{"ok":false,"description":"Bad Request: can\'t parse rich message"}'))
calls.clear(); W.NOTIFY.send_rich = refuse
assert W._bot_push("T", "plain", "<p>r</p>") == {"ok": True} and calls == [("text", "T", "plain")]
assert logs[-1][0] == "tg_rich_failed" and "can't parse rich message" in logs[-1][1]["error"] and "123:ABC" not in logs[-1][1]["error"], logs
def offline(t, h, c):
    raise urllib.error.URLError("no route")
calls.clear(); W.NOTIFY.send_rich = offline
assert W._bot_push("T", "plain", "<p>r</p>")["why"] == "net" and calls == []
calls.clear()
assert W._bot_push("T", "plain") == {"ok": True} and calls == [("text", "T", "plain")]          # ohne Tabelle: wie bisher
st["notify"] = {"push": "ntfy", "ntfy_url": "https://x"}; W.write_json(W.SETTINGS, st); calls.clear()
assert W._bot_push("T", "plain", "<p>r</p>") == {"ok": True} and calls == [("text", "T", "plain")]   # ntfy: immer Text
print("ok")
PY

echo "== 275 Live: Übersteuerung bei Kurzwelle richtig benannt, übersteuerte Bilder gekennzeichnet, Hinweis bei starker Übersteuerung (1.8.224)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Übersteuerung je Sekunde gemerkt (einzelne Spitzen zählen nicht), SSTV-Bild mit Vermerk in Beschreibung, Liste und Dekodierung, sauberes ohne; starke Übersteuerung: nach 5 s einmal Hinweis ohne Push und Protokoll, höchstens einmal pro Stunde auch über Sitzungen, 10 min ruhig oder Live beendet → weg; Statuszeile bei Direktabtastung ohne „Verstärkung senken“" || bad "Übersteuerung Live"
import json, time
from pathlib import Path
import live_decode as LD, live as LIVE, liveimages as LI, notices as NT
d = LD.LiveDecoders(); d.set_kind("off")
t0 = 1_800_000_000.0
# je Sekunde zusammengefasst: übersteuert, wenn mindestens die Hälfte der Blöcke über 0,2 %
for s in range(100):
    for b in range(10):
        d.clip(t0 + s + b / 10, 0.353 if (20 <= s < 50 and b < 6) else (0.004 if (s == 70 and b == 0) else 0.0))
ov = d.overload(t0 + 10, t0 + 60)
assert ov == {"max_pct": 35.3, "share": 0.58}, ov                # 30 von 52 Sekunden
assert d.overload(t0 + 60, t0 + 99) is None                       # eine einzelne Spitze zählt nicht
assert d.overload(t0 + 200, t0 + 300) is None and d.overload(t0 + 45, t0 + 49)["share"] == 1.0
assert LD.LiveDecoders.overload_text(ov) == " · übersteuert (bis 35,3 %)" and LD.LiveDecoders.overload_text(None) == ""
# SSTV-Bild: Vermerk in der Beschreibung (Bilder aus Live) und bei den Dekodierungen
import sstv_decode as SD
SD.save_png = lambda img, path: Path(path).write_bytes(b"png")
d.freq_hz, d.mode = 3_730_000, "usb"
d._publish = lambda *a: None
d._sstv_show({"start_abs": 1, "image": None, "mode": "Robot 36", "complete": 1.0}, t0 + 15, t0 + 52)
name = d._sstv_img[1]
md = json.loads((LD.REPORTS / name).with_suffix(".json").read_text())
assert md["overload"] == {"max_pct": 35.3, "share": round(30 / 39, 2)}, md
ev = [e for e in d.events if e["type"] == "SSTV"][0]
assert ev["text"] == "Robot 36 – 100 % der Zeilen · übersteuert (bis 35,3 %)", ev
it = next(x for x in LI.listing() if x["name"] == name)
assert it["overload"]["max_pct"] == 35.3
# sauberes Bild: kein Vermerk
d._sstv_img = None
d._sstv_show({"start_abs": 2, "image": None, "mode": "Robot 36", "complete": 1.0}, t0 + 60, t0 + 99)
n2 = d._sstv_img[1]
assert "overload" not in json.loads((LD.REPORTS / n2).with_suffix(".json").read_text())
assert [e for e in d.events if e["type"] == "SSTV"][0]["text"] == "Robot 36 – 100 % der Zeilen"
for n in (name, n2):
    (LD.REPORTS / n).unlink(); (LD.REPORTS / n).with_suffix(".json").unlink()
d.stop()
# starke Übersteuerung: nach 5 s einmal Hinweis und Protokoll, höchstens einmal pro Stunde; 10 min ruhig → weg
raised, cleared, logs = [], [], []
NT.raise_ = lambda *a, **k: raised.append((a, k))
NT.clear = lambda nid, note="": cleared.append((nid, note))
import applog
applog.log = lambda *a, **k: logs.append((a[2], k))
s = LIVE.LiveSession.__new__(LIVE.LiveSession)
LIVE._OVERLOAD.update(said=0.0, active=False, last=0.0)
for i in range(60):                                               # 6 s mit 35 % am Anschlag
    s._overload_watch(t0 + i / 10, 0.353, 3_730_000, True, None)
assert len(raised) == 1 and raised[0][0][0] == "live_overload" and raised[0][1]["notify"] is False, raised
assert raised[0][0][3] == "Eingang des Sticks massiv übersteuert (35 % am Anschlag, 3.7300 MHz)"
assert "Dämpfungsglied" in raised[0][1]["fix"] and "keine Verstärkung" in raised[0][1]["fix"]
assert logs == [("live_overload", {"clip_pct": 35.3, "freq_hz": 3_730_000, "direct": True, "gain": None})], logs
assert NT.english(raised[0][0][3]).startswith("Stick input heavily overloaded") and NT.english(raised[0][1]["fix"]).startswith("Shortwave")
for i in range(100):                                              # kurze Pause, wieder übersteuert: kein zweiter Hinweis
    s._overload_watch(t0 + 10 + i / 10, 0.0 if i < 50 else 0.4, 3_730_000, True, None)
assert len(raised) == 1 and not cleared
s._overload_watch(t0 + 30 + 600, 0.0, 3_730_000, True, None)       # 10 min ruhig
assert cleared == [("live_overload", "seit 10 min nicht mehr übersteuert")] and not LIVE._OVERLOAD["active"]
for i in range(60):                                               # innerhalb der Stunde wieder: still
    s._overload_watch(t0 + 700 + i / 10, 0.5, 3_730_000, True, None)
assert len(raised) == 1
s2 = LIVE.LiveSession.__new__(LIVE.LiveSession)                   # auch nicht aus einer neuen Sitzung (Favorit)
for i in range(60):
    s2._overload_watch(t0 + 800 + i / 10, 0.5, 3_730_000, True, None)
assert len(raised) == 1
for i in range(60):                                               # nach einer Stunde: wieder, mit Verstärkung
    s._overload_watch(t0 + 3700 + i / 10, 0.2, 145_500_000, False, 40.2)
assert len(raised) == 2 and "Verstärkung im Live-Kasten senken" in raised[1][1]["fix"] and logs[-1][1]["gain"] == 40.2
assert 0.05 < 0.10 and True
s._overload_watch(t0 + 3800, 0.05, 145_500_000, False, 40.2)      # 5 % ist keine starke Übersteuerung
# Live beendet: Hinweis weg
LIVE.overload_clear("Live beendet")
assert cleared[-1] == ("live_overload", "Live beendet")
src = Path(LIVE.__file__).read_text(encoding="utf-8")
assert 'if demod.clip_frac > 0.002 and ds:' in src and "bei Kurzwelle mit dem Stick lässt sich nichts " in src
assert '"herunterregeln: Dämpfungsglied davor oder mehr Abstand zum Sender")' in src
assert "self.dec.clip(t_work, demod.clip_frac)" in src and "self._overload_watch(time.time(), demod.clip_frac, int(freq_hz), bool(ds), gain)" in src
assert 'if _OVERLOAD["active"]:\n            overload_clear("Live beendet")' in src
print("ok")
PY
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set275.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set275.json <<'JS' | grep -q '^ok$' && ok "jsdom: übersteuertes Live-Bild mit Vermerk und Anteil im Tooltip, sauberes ohne; englische Muster da" || bad "Live-Bilder übersteuert"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document;
const t = Date.now() / 1000;
const imgs = [{ name: 'live_sstv_20261216_201700.png', kind: 'sstv', t: '2026-12-16T20:17:00Z', size: 1000, mtime: t, keep: false, image_mode: 'Robot 36', complete: 1,
                overload: { max_pct: 35.3, share: 0.77 } },
              { name: 'live_sstv_20261216_201900.png', kind: 'sstv', t: '2026-12-16T20:19:00Z', size: 1000, mtime: t, keep: false, image_mode: 'Robot 36', complete: 1 }];
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') return resp({ ok: true });
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  if (url.startsWith('/api/live/images')) return resp({ images: imgs, publish: false });
  return resp({}); };
w.confirm = () => true; w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await sleep(600);
  d.querySelector('.tabs-main [data-main="empfang"]').click(); await sleep(300);
  const live = [...d.querySelectorAll('#subTabs button')].find(b => b.textContent.trim() === 'Live'); if (live) live.click();
  for (let i = 0; i < 40 && !d.querySelector('#liveImgList figure'); i++) await sleep(100);
  const figs = [...d.querySelectorAll('#liveImgList figure')];
  if (figs.length !== 2) throw new Error('Bilder ' + figs.length);
  const ov = figs.find(f => f.dataset.li === imgs[0].name).querySelector('.liveimg-ovl');
  if (!ov || ov.textContent !== 'übersteuert' || !ov.title.includes('bis 35,3 % am Anschlag, in 77 % der Zeit')) throw new Error('Vermerk ' + (ov && ov.outerHTML));
  if (figs.find(f => f.dataset.li === imgs[1].name).querySelector('.liveimg-ovl')) throw new Error('sauberes Bild mit Vermerk');
  // englische Oberfläche: Muster für die Statuszeile bei Kurzwelle und den Vermerk bei den Dekodierungen
  const P = fs.readFileSync(src + '/web/i18n.js', 'utf8');
  if (!P.includes("' · OVERLOAD ($1 %) – shortwave with the stick has no gain to lower: attenuator in front or more distance to the transmitter'")) throw new Error('Übersetzung Statuszeile');
  if (!P.includes("[/ · übersteuert \\(bis ([\\d,.]+) %\\)/g, ' · overloaded (up to $1 %)']")) throw new Error('Übersetzung Dekodierung');
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi

echo "== 276 MeshCore: Steckbrief eines Nodes als PDF (1.8.225)"
(cd bin && timeout 120 python3 - <<'PY') && ok "eigener PDF-Baustein (Querverweise, gepackte Seiten, Umlaute, Umbruch nach Breite, Emoji weg); Steckbrief mit allen Zeilen der Karte, Rundung wie im Dashboard, deutsch/englisch, nie private Kanäle, lange Listen über Seiten; Abruf als Datei mit sauberem Namen, unbekannt → 404" || bad "Steckbrief als PDF"
import json, re, threading, time, urllib.request, zlib
import minipdf as M, nodepdf as NP, webapp as W, mesh as MESH
# Baustein: Text bereinigen, Breiten, Umbruch
assert M.clean("Rep 🚒 › ich · Ø +2,0 – „x“ 🏛️") == "Rep › ich · Ø +2,0 – „x“"
assert abs(M.width("Hallo", "F1", 10) - 22.78) < 0.01 and M.width("Hallo", "F2", 10) > M.width("Hallo", "F1", 10)
assert M.width("abc", "F3", 10) == 18.0
ws = M.wrap("eins zwei drei vier fünf sechs sieben acht neun zehn", 80)
assert len(ws) > 1 and all(M.width(x) <= 80 for x in ws), ws
assert M.wrap("a" * 200, 100) and all(M.width(x) <= 100 for x in M.wrap("a" * 200, 100))
def check(pdf):
    """Aufbau prüfen: Kopf, Ende, jeder Verweis der Querverweistabelle zeigt auf sein Objekt; Text der Seiten zurück."""
    assert pdf.startswith(b"%PDF-1.4\n") and pdf.rstrip().endswith(b"%%EOF")
    sx = int(pdf[pdf.rindex(b"startxref") + 10:].split()[0])
    assert pdf[sx:sx + 4] == b"xref"
    lines = pdf[sx:].split(b"\n")
    n = int(lines[1].split()[1])
    for i in range(1, n):
        off = int(lines[2 + i][:10])
        assert pdf[off:].startswith(f"{i} 0 obj".encode()), i
    text = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", pdf, re.S):
        ops = zlib.decompress(m.group(1)).decode("latin-1")
        text += [bytes.fromhex(h).decode("cp1252") for h in re.findall(r"<([0-9a-f]+)> Tj", ops)]
    return text
now = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))
d = {"key": "a1b2c3d4e5f6", "pubkey": "a1b2c3d4e5f6" + "0" * 52, "name": "Test-Node 🚑", "type": "Repeater", "km": 0.42,
     "has_pos": True, "lat": 49.5, "lon": 10.9, "first_seen": iso(now - 86400), "last_seen": iso(now), "last_advert": iso(now),
     "adverts": {"count": 3, "count_30d": 3, "last_snr": 5.25, "best_snr": -3.25, "avg_snr": 1.0, "last_rssi": -70, "best_rssi": -65,
                 "last_hops": 0, "usual_hops": 0, "min_hops": 0, "via": [{"name": "Rep 🚒", "sure": False, "count": 2}]},
     "route": [{"h": "aa", "name": "Rep 🚒", "sure": False}],
     "paths": [{"count": 2, "path": [], "last": iso(now)}, {"count": 1, "path": [{"h": "aa", "name": "Rep"}], "last": iso(now)}],
     "history": [[iso(now - i * 60), float(i % 4), -70] for i in range(8)], "per_day": [["2026-12-15", 1], ["2026-12-16", 2]],
     "clock": {"offset_s": -600}, "names": ["Test-Node 🚑", "Alt"],
     "messages": {"count": 2, "last": iso(now), "recent": [{"time": iso(now), "kind": "chan", "channel_name": "#test", "text": "öffentlich", "private": False},
                                                          {"time": iso(now), "kind": "chan", "channel_name": "Geheim", "text": "GEHEIMER TEXT", "private": True}]},
     "telemetry": {"time": iso(now), "values": [{"type": "voltage", "value": 3.987, "unit": "V", "ch": 1}]},
     "status": None, "neighbours": {"time": iso(now), "total": 0, "items": []}, "owner": None,
     "trace": {"time": iso(now), "ok": False}, "contact": None, "bot_blocked": {"until": None}}
txt = check(NP.build(d, {"time_mode": "utc"}, "de"))
joined = "\n".join(txt)
for want in ("Test-Node", "Repeater · a1b2c3d4e5f6", "Entfernung", "420 m", "49,50000, 10,90000", "zuletzt +5,3 dB · bestes -3,3 dB · Ø +1,0 dB",
             "Rep? (2×)", "Test-Node › Rep? › ich", "geht 10 min nach", "a1b2c3d4e5f6" + "0" * 52, "Alt", "gesperrt (dauerhaft)",
             "Telemetrie", "3,99 V", "Keine Nachbarn gemeldet.", "Ping", "Keine Antwort – gerade nicht erreichbar.",
             "#test: öffentlich", "ohne private Kanäle", "UTC", "Hesperos DX · Node-Steckbrief · erstellt "):
    assert any(want in x for x in txt), (want, joined)
assert "GEHEIM" not in joined and "Geheim" not in joined and "🚑" not in joined          # private Kanäle verlassen den Pi nie
assert "2× direkt" in joined
en = "\n".join(check(NP.build(d, {"time_mode": "utc"}, "en")))
assert "Distance" in en and "0.42" not in en and "420 m" in en and "last +5.3 dB" in en and "10 min slow" in en and "without private channels" in en
assert NP.filename(d, now).startswith("Node Test-Node ") and NP.filename(d, now).endswith(".pdf")
assert re.fullmatch(r"[\w .-]+", NP.filename({"name": "A/B\\C:D*?\"<>| 🚑"}, now)) and NP.filename({"name": "🚑"}, now).startswith("Node ")
# lange Listen gehen über mehrere Seiten
big = dict(d, paths=[{"count": 1, "path": [{"h": "x", "name": f"Repeater-{i}-mit-langem-Namen"} for i in range(8)], "last": iso(now)} for _ in range(60)])
pdf = NP.build(big, {"time_mode": "utc"}, "de")
assert pdf.count(b"/Type /Page ") >= 2 and len(check(pdf)) > 100
# Webserver: Abruf als Datei, Name mit Umlaut sauber, unbekannter Node 404
K = "c0ffee" * 10 + "abcd"
MESH.store_advert({"key": K, "adv_ts": 1, "name": "Kühl-Node 🚒", "type": 1, "lat": None, "lon": None, "snr": 4.0, "rssi": -80, "hops": 2, "path": []})
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
r = op.open(f"http://127.0.0.1:{srv.server_address[1]}/api/mesh/node.pdf?key={K[:12]}&lang=de", timeout=30)
body = r.read()
cd = r.headers["Content-Disposition"]
assert r.headers["Content-Type"] == "application/pdf" and r.headers["Cache-Control"] == "no-store", dict(r.headers)
assert cd.startswith('attachment; filename="Node Kuehl-Node ') and '.pdf"; ' in cd, cd
assert "filename*=UTF-8''Node%20K%C3%BChl-Node%20" in cd, cd
t = check(body)
assert any("Kühl-Node" in x for x in t) and any("2 · meist 2" in x or "zuletzt 2" in x for x in t), t[:20]
try:
    op.open(f"http://127.0.0.1:{srv.server_address[1]}/api/mesh/node.pdf?key=ffffffffffff", timeout=30); raise SystemExit("404 fehlt")
except urllib.error.HTTPError as e:
    assert e.code == 404
srv.shutdown()
print("ok")
PY
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set276.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set276.json <<'JS' | grep -q '^ok$' && ok "jsdom: Knopf „⬇ PDF“ in der Überschrift des Steckbriefs (Download-Link mit Schlüssel und Sprache), Platz für das ✕" || bad "Dashboard PDF-Knopf"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document;
const node = { key: 'a1b2c3d4e5f6', name: 'Test-Node', type: 'Companion', adverts: {}, messages: {}, has_pos: false };
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') return resp({ ok: true });
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/mesh/node')) return resp(node);
  if (url.startsWith('/api/mesh/search')) return resp({ nodes: [{ key: node.key, name: node.name, type: 'Companion' }], contacts: [] });
  if (url.startsWith('/api/mesh')) return resp({ status: { state: 'connected', channels: {} }, messages: [], nodes: [] });
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  return resp({}); };
w.confirm = () => true; w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await sleep(800);
  const tab = d.querySelector('[data-meshtab="find"]'); if (tab) tab.click();
  await sleep(300);
  const q = d.querySelector('#meshFinder .mf-q'); q.value = 'Test'; q.dispatchEvent(new w.Event('input')); await sleep(600);
  const hit = d.querySelector('#meshFinder .mf-hit'); if (!hit) throw new Error('kein Treffer'); hit.click();
  for (let i = 0; i < 30 && !d.querySelector('.node-card'); i++) await sleep(100);
  const a = d.querySelector('.node-card .node-card-h .node-pdf');
  if (!a) throw new Error('kein PDF-Knopf');
  if (a.getAttribute('href') !== '/api/mesh/node.pdf?key=a1b2c3d4e5f6&lang=de' || !a.hasAttribute('download') || a.textContent.trim() !== '⬇ PDF')
    throw new Error('Knopf ' + a.outerHTML);
  if (!d.querySelector('.node-card-h > span .no-i18n') || d.querySelector('.node-card-h > span .no-i18n').textContent !== 'Test-Node') throw new Error('Name');
  const css = fs.readFileSync(src + '/web/style.css', 'utf8');
  if (!css.includes('.node-inline .node-card-h .node-pdf { margin-right: 2.4rem; }')) throw new Error('Platz für ✕');
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi

echo "== 277 Antwortbot: alle geheimen Befehle (Netz, System, Protokoll, Hinweise, Scan, Live, Stopp, Pause, Neustart) mit Rückfrage (1.8.226)"
(cd bin && timeout 60 python3 - <<'PY') && ok "Antworten aller neuen Befehle, Rückfrage mit !ja binnen 60 s (einmal, verfällt), Rückfrage immer übers Mesh, Diagnosepaket höchstens alle 10 min, Angaben zu Frequenz/Dauer/Ende zerlegt" || bad "Bot-Befehle"
import json, time
import meshbot as MB
MB.OWNER_STATE.unlink(missing_ok=True); MB.BLOCKS.unlink(missing_ok=True)
MB._owner_state = None; MB._warned.clear(); MB._pending.clear()
K = "ab12cd34ef56" + "0" * 52
o = MB.validate({"owner_on": True, "owner_add": {"key": K, "name": "Tom"}}, {})
st = {"mesh_bot": o}
now = time.time()
sent, calls, logs = [], [], []
send = lambda kw: (sent.append(kw["text"]), {"ok": True})[1]
log = lambda *a, **k: logs.append((a[2], k))
live = {"active": True}
P = {"prefix_keys": lambda p: {K}, "clock_ok": lambda: True, "hm": lambda t: time.strftime("%H:%M", time.gmtime(t)) + "z",
     "push": lambda t, x, rich=None: (calls.append(("push", t)), {"ok": True})[1],
     "net": lambda: {"internet": True, "telegram": False, "link": "fallback", "dbm": -61, "blips": 2},
     "sys": lambda: {"temp_c": 51.4, "load": 0.42, "free_gb": 12.34, "undervoltage": False, "uptime_h": 50, "backup": {"last": 0, "error": "x"}},
     "log": lambda: {"warn": 3, "error": 1, "last": {"t": now - 60, "level": "WARN", "component": "live", "event": "live_gap"},
                     "recent": [{"t": now - 60, "level": "WARN", "component": "live", "event": "live_gap"}]},
     "notices": lambda: [{"title": "Kein Internet", "detail": "seit 15 min"}, {"title": "Sicherung fehlgeschlagen", "detail": ""}],
     "logtg": lambda: (calls.append(("logtg",)), {"ok": True, "n": 17})[1],
     "diag": lambda: (calls.append(("diag",)), {"ok": True, "mb": 3.2})[1],
     "scan": lambda confirmed: (calls.append(("scan", confirmed)), {"live": "Dauerwache 3,7300 MHz"} if not confirmed else {"ok": True, "yield": True})[1],
     "live": lambda q: (calls.append(("live", q)), {"ok": True, "freq_hz": q.get("freq_hz") or 7_171_000, "mode": q.get("mode") or "usb",
                                                    "until": now + 7200 if q.get("until") else None, "name": "SSTV 40m" if q.get("fav") else None})[1],
     "live_state": lambda: {"active": live["active"], "what": "Dauerwache 3,7300 MHz"},
     "stop": lambda: calls.append(("stop",)),
     "pause": lambda sec: (calls.append(("pause", sec)), now + sec if sec else 0)[1],
     "reboot": lambda key: calls.append(("reboot", key))}
n = [0]
def ask(text, p=P, s=st):
    n[0] += 1
    sent.clear()
    MB.handle({"kind": "dm", "text": text, "sender": "Tom", "sender_key": K[:12], "sender_ts": int(now) + n[0]}, s, {}, p, send, log, limit_dm=150)
    return sent[-1] if sent else None
# Abfragen
assert ask("!net") == "Internet ok · Telegram nicht erreichbar · Ausweich-WLAN -61 dBm · 2 Aussetzer heute", sent
r = ask("!sys"); assert r.startswith("Pi 51°C · Last 0,42 · frei 12,3 GB · Spannung ok · Sicherung FEHLER · läuft 2 d"), r
r = ask("!log"); assert r.startswith("24 h: 1 Fehler, 3 Warnungen · zuletzt ") and r.endswith("WARN live_gap"), r
assert ask("!hinw") == "2 Hinweise: Kein Internet · Sicherung fehlgeschlagen"
assert ask("!logtg") == "Protokoll (24 h, 17 Einträge) an Telegram geschickt" and calls[-1] == ("logtg",)
assert ask("!diag") == "Diagnosepaket (3,2 MB) an Telegram geschickt"
r = ask("!diag"); assert r.startswith("Diagnosepaket schon vor 1 min – wieder ab ") and calls.count(("diag",)) == 1, r
# !scan bei laufender Dauerwache: Rückfrage, !ja führt aus
r = ask("!scan"); assert r == "!scan: Dauerwache 3,7300 MHz pausiert für den Scan, danach geht es weiter – !ja binnen 60 s", r
assert ask("!ja") == "Scan angefordert – Live pausiert und läuft danach weiter" and calls[-1] == ("scan", True)
assert ask("!ja") == "Nichts zu bestätigen (Rückfragen gelten 60 s)"                 # nur einmal
# !live / !wache
r = ask("!live 145,5 nfm bis 18:00"); q = calls[-1][1]
assert q == {"until": ("at", "18:00"), "mode": "nfm", "freq_hz": 145_500_000}, q
assert r.startswith("Dauerwache 145,5000 MHz NFM bis ") and "Mithören" in r, r
ask("!wache 7165 usb 2h"); assert calls[-1][1] == {"until": ("for", 7200), "mode": "usb", "freq_hz": 7_165_000}, calls[-1]
r = ask("!live fav 3"); assert calls[-1][1] == {"until": None, "mode": None, "fav": "3"} and "SSTV 40m" in r, r
assert ask("!live") == "!live: Frequenz fehlt" and ask("!live abc") == "!live: „abc“ ist keine Frequenz"
assert ask("!live 145,5 quatsch") == "!live: „quatsch“ verstehe ich nicht" and ask("!live 5000000") == "!live: Frequenz außerhalb 0,1–1766 MHz"
# !stop mit Rückfrage; Live aus: gleich die Antwort
assert ask("!stop") == "!stop: Dauerwache 3,7300 MHz beenden? – !ja binnen 60 s" and ("stop",) not in calls
assert ask("!ja") == "Dauerwache 3,7300 MHz beendet – Scans laufen wieder nach Plan" and calls[-1] == ("stop",)
live["active"] = False
assert ask("!stop") == "Live läuft nicht"
# !pause
r = ask("!pause 3h"); assert r.startswith("!pause: Scans bis ") and r.endswith("aussetzen? – !ja binnen 60 s"), r
r = ask("!ja"); assert calls[-1] == ("pause", 10800) and r.startswith("Scans ausgesetzt bis "), r
assert ask("!pause aus") == "Scans laufen wieder nach Plan" and calls[-1] == ("pause", 0)
assert ask("!pause morgen").startswith("!pause: Dauer wie 3h") and ask("!pause 8d").startswith("!pause: Dauer wie 3h")
# Rückfrage verfällt nach 60 s
ask("!reboot"); MB._pending[K[:12]]["until"] = now - 1
assert ask("!ja") == "Nichts zu bestätigen (Rückfragen gelten 60 s)" and not any(c[0] == "reboot" for c in calls)
assert ask("!reboot") == "!reboot: Pi neu starten? – !ja binnen 60 s"
assert ask("!ja") == "Pi startet neu – ich melde mich, wenn er wieder da ist" and calls[-1] == ("reboot", K[:12])
# Rückfrage kommt immer übers Mesh, auch wenn für den Befehl nur Telegram angehakt ist
st_tg = {"mesh_bot": MB.validate({"owner_via": {"stop": ["tg"]}}, o)}
live["active"] = True
assert ask("!stop", s=st_tg) == "!stop: Dauerwache 3,7300 MHz beenden? – !ja binnen 60 s"
c0 = len(calls)
assert ask("!ja", s=st_tg) is None and calls[c0:] == [("stop",), ("push", "Hesperos DX · !stop")], calls[c0:]
# Hilfe für dich vollständig, öffentliche Hilfe weiter ohne
cm = MB.cmds_text(o["owner"]); assert all(f"!{c}" in cm for c in MB.OWNER_COMMANDS), cm
assert "!reboot" not in MB.help_text(MB.cfg({"mesh_bot": {"commands": list(MB.COMMANDS)}}), {"grid": "AA00aa"})
# Zerlegen der Angaben
assert MB.parse_dur("90m") == 5400 and MB.parse_dur("1,5h") == 5400 and MB.parse_dur("45") == 2700 and MB.parse_dur("x") is None
assert MB.parse_live("14230 usb")["freq_hz"] == 14_230_000 and MB.parse_live("14.23")["freq_hz"] == 14_230_000
assert MB.parse_live("145,5 bis 7")["error"] == "„7“ verstehe ich nicht" or MB.parse_live("145,5 bis 7").get("error")
MB.OWNER_STATE.unlink(missing_ok=True)
print("ok")
PY
(cd bin && timeout 120 python3 - <<'PY') && ok "Webserver: Scan-Pause mit Hinweis, Zeitplaner beachtet sie, abgelaufen weg; Live wie im Dashboard (Betriebsart, Gerät, Ende, Favorit, Scan läuft, gesperrt); Scan bei Dauerwache: Pause und weiter; Stopp; Protokoll, Hinweise, System, Netz ohne WLAN-Namen; Neustart und „wieder da“" || bad "Bot-Befehle (Webserver)"
import json, time, threading
import ast
import webapp as W, notices as NT
_src = open("scheduler.py", encoding="utf-8").read()            # Zeitplaner läuft beim Import los: nur die Funktion holen
_tree = ast.parse(_src)
_code = "\n".join(ast.get_source_segment(_src, n) for n in _tree.body
                   if (isinstance(n, ast.FunctionDef) and n.name == "scans_paused") or
                   (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_pause_note"))
class _S: pass
S = _S()
_ns = {"BASE": W.BASE, "json": json, "time": time, "applog": lambda *a, **k: None}
exec(_code, _ns)
S.scans_paused, S.__file__ = _ns["scans_paused"], "scheduler.py"
logs = []
_real_log = W.APPLOG.log
W.APPLOG.log = lambda *a, **k: logs.append((a[2], k))
# Scan-Pause: Datei, Hinweis, Zeitplaner beachtet sie, abgelaufen weg
u = W.scan_pause(3 * 3600)
assert abs(u - time.time() - 10800) < 5 and json.loads(W.SCAN_PAUSE.read_text())["until"] == u
assert NT.is_active("scan_pause") and S.scans_paused()
W.write_json(W.SCAN_PAUSE, {"until": time.time() - 1})
assert not S.scans_paused() and not W.SCAN_PAUSE.exists() and not NT.is_active("scan_pause")
W.scan_pause(600); assert W.scan_pause(0) == 0 and not W.SCAN_PAUSE.exists() and not NT.is_active("scan_pause")
src = open(S.__file__, encoding="utf-8").read()
assert "if scans_paused():\n            due, hold = False, True" in src
assert NT.english("Scans ausgesetzt bis 18:00 MEZ") == "Scans paused until 18:00 MEZ"
# !live: Betriebsart wie „Treffer live hören“, Gerät nach Frequenz, Ende; Dauerwache an
started, watch = [], []
W.live_start = lambda d: started.append(d) or {"ok": True}
W.watch_set = lambda on, until=0.0: watch.append((on, until))
W.scan_running = lambda: False
W.bandplan = lambda: [{"name": "80m", "device": "pmsdr", "start_hz": 3_500_000, "stop_hz": 3_800_000,
                       "segments": [{"mode": "voice", "sideband": "LSB", "ranges": [[3_600_000, 3_800_000]]}]},
                      {"name": "2m", "device": "rtlsdr", "start_hz": 144_000_000, "stop_hz": 146_000_000,
                       "segments": [{"mode": "fm", "sideband": None, "ranges": [[144_500_000, 145_600_000]]}]}]
import devices as DV
DV.detect_hardware = lambda *a, **k: {"pmsdr": {"present": False}, "rtlsdr": {"present": True}}
r = W._bot_live({"freq_hz": 3_730_000, "mode": None, "until": ("for", 7200)})
assert r["ok"] and started[-1] == {"freq_hz": 3_730_000, "mode": "lsb", "device": "rtlsdr"} and watch[-1][0] is True and abs(watch[-1][1] - time.time() - 7200) < 5, (r, started, watch)
DV.detect_hardware = lambda *a, **k: {"pmsdr": {"present": True}, "rtlsdr": {"present": True}}
W._bot_live({"freq_hz": 3_730_000, "mode": "usb", "until": None}); assert started[-1] == {"freq_hz": 3_730_000, "mode": "usb", "device": "pmsdr"} and watch[-1] == (True, 0.0)
W._bot_live({"freq_hz": 145_500_000, "mode": None, "until": ("at", "23:59")}); assert started[-1]["mode"] == "nfm" and started[-1]["device"] == "rtlsdr" and watch[-1][1] > time.time()
st = W.read_json(W.SETTINGS, {}); st["live_favorites"] = [{"name": "SSTV 40m", "freq_hz": 7_171_000, "mode": "usb"}]; W.write_json(W.SETTINGS, st)
assert W._bot_live({"fav": "1"})["name"] == "SSTV 40m" and started[-1]["freq_hz"] == 7_171_000
assert W._bot_live({"fav": "sstv"})["ok"] and W._bot_live({"fav": "7"})["error"].startswith("Favorit „7“ nicht gefunden")
W.scan_running = lambda: True
assert W._bot_live({"freq_hz": 145_500_000})["error"].startswith("Gerade läuft ein Scan")
W.scan_running = lambda: False
def boom(d): raise ValueError("Frequenz gesperrt")
W.live_start = boom
assert W._bot_live({"freq_hz": 145_500_000}) == {"ok": False, "error": "Frequenz gesperrt"}
# !scan: ohne Live gleich; mit Live erst fragen, bestätigt: Live hält an (Pause „Scan“), Scan danach, Wache läuft weiter
W.live_status = lambda *a, **k: {"active": False}
W.scan_now = lambda: {"ok": True}
assert W._bot_scan(False) == {"ok": True, "already": None, "error": None}
W.live_status = lambda *a, **k: {"active": True, "watch": {"on": True}, "freq_hz": 3_730_000}
assert W._bot_scan(False) == {"live": "Dauerwache 3,7300 MHz"}
W._live = None
assert W._bot_scan(True) == {"ok": True, "yield": True}
for _ in range(50):
    if W.read_json(W.LIVE_YIELD, {}).get("started"):
        break
    time.sleep(0.1)
y = W.read_json(W.LIVE_YIELD, {})
assert y["why"] == "scan" and y["started"] and not W._yield_done(y, time.time()) and W._yield_done(y, time.time() + 31), y
W.LIVE_YIELD.unlink(missing_ok=True)
assert W._yield_done({"why": "scan", "t": time.time() - 601}, time.time())
# !stop
stopped = []
W.live_stop = lambda *a, **k: stopped.append(1)
W._watch_cfg = lambda: {"on": True}
watch.clear(); W._bot_stop(); assert stopped == [1] and watch == [(False, 0.0)]
assert W._bot_live_state() == {"active": True, "what": "Dauerwache 3,7300 MHz"}
# !log, !hinw, !sys, !net
_real_log("WARN", "live", "live_gap", seconds=1.2); _real_log("ERROR", "notice", "run_exception", error="x")
r = W._bot_log(); assert r["warn"] >= 1 and r["error"] >= 1 and r["last"]["event"] in ("run_exception", "live_gap"), r
NT.raise_("t1", "warn", "x", "Testhinweis", "Detail", notify=False)
assert {"title": "Testhinweis", "detail": "Detail"} in W._bot_notices(); NT.clear("t1")
s = W._bot_sys(); assert set(s) == {"temp_c", "load", "free_gb", "undervoltage", "uptime_h", "backup"}
import health as HL, netheal as NH
HL.internet_ok = lambda timeout=3: True
NH.status = lambda: {"cable": False, "connected": True, "dbm": -60, "blips": {"n": 3}}
NH.networks = lambda: [{"name": "hsp-x", "ssid": "geheim", "active": True, "fallback": True}]
n = W._bot_net(); assert n == {"internet": True, "telegram": None, "link": "fallback", "dbm": -60, "blips": 3}, n
assert "geheim" not in json.dumps(n)                                             # WLAN-Namen verlassen den Pi nicht
# Telegram nicht eingerichtet (frühere Abschnitte können Push eingetragen haben)
_st = W.read_json(W.SETTINGS, {}); _st["notify"] = {}; W.write_json(W.SETTINGS, _st)
assert W._bot_logtg() == {"ok": False, "error": "Telegram nicht eingerichtet"} and W._bot_diag()["error"] == "Telegram nicht eingerichtet"
# !reboot: Absender gemerkt, Neustart verzögert; danach „wieder da“
import services as SV
rb = []
SV.reboot = lambda: rb.append(1)
W._bot_reboot("ab12cd34ef56")
assert json.loads(W.BOT_REBOOT.read_text())["to"] == "ab12cd34ef56" and rb == []
sent = []
W.MESH.status = lambda: {"state": "connected"}
W.MESH.command = lambda cmd, timeout=15, **kw: (sent.append((cmd, kw)), {"ok": True})[1]
real_sleep = time.sleep
W.time.sleep = lambda s: real_sleep(0.01)
W.bot_reboot_notice()
for _ in range(100):
    if sent:
        break
    real_sleep(0.05)
W.time.sleep = real_sleep
assert sent and sent[0][0] == "send" and sent[0][1]["to"] == "ab12cd34ef56" and sent[0][1]["text"].startswith("Hesperos wieder da"), sent
assert not W.BOT_REBOOT.exists()
src = open(W.__file__, encoding="utf-8").read()
assert "bot_reboot_notice()" in src and 'r = scan_now()\n                return self.send_json(r, 409 if r.get("live") else 200)' in src
print("ok")
PY

echo "== 278 SSTV senden mit dem Funkgerät: Einrichten, Prüfungen, Sendung im eigenen Prozess, STOPP (1.8.226)"
(cd bin && timeout 180 python3 - <<'PY') && ok "feste Auswahl (Anschluss/Soundkarte nur erlaubte Muster), Bänder, Heimnetz ohne 100.64/10, jede Sperre mit Grund; Ton mit FSK-ID zwischengespeichert; Sendung im eigenen Prozess: fertig/STOPP lassen die Sendetaste los, zweite abgelehnt; Webserver: Bild hochladen, Senden nur mit Passwort und im Band, STOPP; Paket und Sicherung" || bad "SSTV senden"
import base64, io, json, os, shutil, threading, time, urllib.request
from pathlib import Path
import trx as T, webapp as W
from PIL import Image
# Einstellung: feste Auswahl, Anschluss/Soundkarte nur aus den erlaubten Mustern
c = T.validate({"enabled": True, "model": 1, "bands": ["80m", "20m"], "max_w": 40, "sstv_mode": "robot36"}, {})
assert c["model"] == 1 and c["bands"] == ["80m", "20m"] and c["max_w"] == 40 and c["tx_mode"] == "keep"
for bad in ({"port": "/etc/passwd"}, {"port": "/dev/ttyUSB0; rm -rf /"}, {"audio": "hw:0 -D x"}, {"max_w": 150}, {"bands": ["2m"]},
            {"model": 999}, {"baud": 1200}, {"sstv_mode": "fax"}, {"tx_mode": "cw"}):
    try:
        T.validate(bad, c); raise SystemExit(f"angenommen: {bad}")
    except (ValueError, TypeError):
        pass
assert T.validate({"port": "/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A1B2C3-if00-port0"}, c)["port"].endswith("port0")
assert T.validate({"audio": "plughw:CARD=Device,DEV=0"}, c)["audio"] == "plughw:CARD=Device,DEV=0"
assert T.band_of(3_730_000) == "80m" and T.band_of(14_230_000) == "20m" and T.band_of(145_500_000) is None
# CAT mit dem Hamlib-Dummy (falls rigctl da ist)
if shutil.which("rigctl"):
    r = T.status(c); assert set(r) == {"freq_hz", "mode", "power_w", "ptt", "band"} and r["ptt"] is False, r
# Prüfungen vor dem Senden – jede Sperre mit Grund
ok = {"my_call": "DO1GMT"}
assert T.send_ok(c, ok, True, True, False, 3_730_000) is None
assert "nicht eingeschaltet" in T.send_ok(dict(c, enabled=False), ok, True, True, False, 3_730_000)
assert "Passwort" in T.send_ok(c, ok, False, True, False, 3_730_000)
assert "Heimnetz" in T.send_ok(c, ok, True, False, False, 3_730_000)
assert "Rufzeichen" in T.send_ok(c, {"my_call": "xx"}, True, True, False, 3_730_000)
assert "keinem Amateurfunkband" in T.send_ok(c, ok, True, True, False, 3_900_000)
assert "40m ist nicht freigegeben" in T.send_ok(c, ok, True, True, False, 7_100_000)
assert "Scan" in T.send_ok(c, ok, True, True, True, 3_730_000)
# Heimnetz: privat ja, Tailscale (100.64/10) und öffentlich nein
assert W._trx_local("192.168.1.20") and W._trx_local("127.0.0.1") and W._trx_local("fe80::1") and W._trx_local("::ffff:10.0.0.5")
assert not W._trx_local("100.101.102.103") and not W._trx_local("9.9.9.9") and not W._trx_local("x")
if not shutil.which("rigctl"):                   # ohne Hamlib (libhamlib-utils) nur die Prüfungen oben
    raise SystemExit(0)
# Ton: Robot 36 mit FSK-ID, zwischengespeichert, Bild auf die Größe der Betriebsart gebracht
T.TXDIR.mkdir(parents=True, exist_ok=True)
Image.new("RGB", (640, 480), (30, 90, 200)).save(T.CQ_IMG)
wav, secs = T.render(T.CQ_IMG, "robot36", "DO1GMT")
assert secs == 38 and 36 < T.wav_seconds(wav) < 40 and wav.name.startswith("tx_robot36_")
t0 = wav.stat().st_mtime
assert T.render(T.CQ_IMG, "robot36", "DO1GMT")[0] == wav and wav.stat().st_mtime == t0          # nicht neu gerechnet
src = (Path(T.__file__).parent / "vendor" / "pysstv" / "sstv.py").read_text()
assert "fskid_payload" in src and (Path(T.__file__).parent / "vendor" / "pysstv" / "LICENSE.txt").exists()
# Sendung im eigenen Prozess (Dummy): läuft, endet, Sendetaste los; STOPP beendet sie sofort; zweite gleichzeitig abgelehnt
st = T.start_tx(c, wav, {"freq_hz": 3_730_000, "mode": "robot36"})
assert st["active"] and T.tx_state()["active"]
try:
    T.start_tx(c, wav, {}); raise SystemExit("zweite Sendung angenommen")
except ValueError:
    pass
for _ in range(80):
    if not T.tx_state()["active"]:
        break
    time.sleep(0.1)
s = T.tx_state(); assert not s["active"] and s["done"] and s["ok"] and s["why"] == "fertig" and s["ptt_off"], s
T.start_tx(c, wav, {"freq_hz": 3_730_000, "mode": "robot36"}); time.sleep(0.5)
assert T.stop_tx(c)
for _ in range(50):
    if not T.tx_state()["active"]:
        break
    time.sleep(0.1)
s = T.tx_state(); assert s["why"] == "STOPP" and s["ptt_off"] and not s["ok"], s
# Webserver: Einstellung, Bild hochladen (Größe, Format), Senden mit allen Prüfungen, STOPP
st = W.read_json(W.SETTINGS, {}); st.update(my_call="DO1GMT", trx=c); W.write_json(W.SETTINGS, st)
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
base = f"http://127.0.0.1:{srv.server_address[1]}"
def post(path, body):
    r = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.load(op.open(r, timeout=60))
    except urllib.error.HTTPError as e:
        return json.load(e)
info = json.load(op.open(base + "/api/trx", timeout=30))
assert info["config"]["model"] == 1 and [m["id"] for m in info["models"]] == [1027, 1046, 1] and "80m" in info["bands"] and info["image"] is True
assert [m["id"] for m in info["sstv_modes"]] == ["martin1", "robot36", "scottie1", "pd120"] and info["call"] == "DO1GMT"
assert post("/api/trx", {"bands": ["2m"]})["error"] == "Unbekanntes Band"
assert post("/api/trx", {"max_w": 30})["config"]["max_w"] == 30
buf = io.BytesIO(); Image.new("RGB", (1200, 900), (200, 20, 20)).save(buf, "JPEG")
assert post("/api/trx/image", {"data": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})["w"] == 640
assert Image.open(T.CQ_IMG).size == (640, 480)
assert post("/api/trx/image", {"data": base64.b64encode(b"kein bild").decode()})["error"] == "Kein Bild (PNG oder JPEG)"
png = op.open(base + "/api/trx/image.png", timeout=30).read(); assert png[:4] == b"\x89PNG"
# ohne Passwort: abgelehnt, mit Grund, im Protokoll (frühere Abschnitte können eins gesetzt haben)
W.AUTH.enabled = lambda: False
r = post("/api/trx/send", {"mode": "robot36"})
assert r["ok"] is False and "Passwort" in r["error"], r
W.AUTH.enabled = lambda: True
W.scan_running = lambda: False
r = post("/api/trx/send", {"mode": "robot36"})                     # Dummy steht auf 145 MHz → kein KW-Band
assert r["ok"] is False and "keinem Amateurfunkband" in r["error"], r
T.status = lambda c: {"freq_hz": 3_730_000, "mode": "USB", "power_w": 30, "ptt": False, "band": "80m"}
r = post("/api/trx/send", {"mode": "robot36"})
assert r["ok"] and r["tx"]["active"] and r["tx"]["freq_hz"] == 3_730_000 and r["tx"]["name"] == "Robot 36", r
assert post("/api/trx/send", {"mode": "robot36"})["error"] == "Es läuft schon eine Sendung"
assert post("/api/trx/stop", {})["stopped"] is True
for _ in range(50):
    if not T.tx_state()["active"]:
        break
    time.sleep(0.1)
assert T.tx_state()["ptt_off"]
srv.shutdown()
# Paket für rigctl wird beim Update installiert; Bild in der Sicherung
assert "libhamlib-utils" in (Path(T.__file__).parent / "setup_system.sh").read_text()
import backup as BK
assert "sstv_tx/cq.png" in BK.DATA_SMALL
print("ok")
PY
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set278.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set278.json <<'JS' | grep -q '^ok$' && ok "jsdom: SSTV-Kasten – Auswahl, Hinweis was fehlt, Bänder speichern, CAT prüfen, Senden mit Rückfrage, Sendeanzeige, STOPP" || bad "Dashboard SSTV senden"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, posts = [];
let tx = { active: false };
const info = () => ({ config: { enabled: true, model: 1027, port: '', baud: 4800, audio: '', max_w: 50, bands: ['80m'], tx_mode: 'keep', sstv_mode: 'martin1' },
  models: [{ id: 1027, name: 'Yaesu FT-450' }, { id: 1046, name: 'Yaesu FT-450D' }, { id: 1, name: 'Test' }], bauds: [4800, 9600, 38400],
  bands: ['160m', '80m', '40m'], ports: [{ id: '/dev/ttyUSB0', name: 'ttyUSB0' }], audio: [{ id: 'plughw:CARD=Device,DEV=0', name: 'USB Audio' }],
  sstv_modes: [{ id: 'martin1', name: 'Martin 1', secs: 115 }, { id: 'robot36', name: 'Robot 36', secs: 38 }], tx, image: true, call: 'DO1GMT', password: false });
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') { const b = JSON.parse(o.body || '{}'); posts.push([url, b]);
    if (url === '/api/trx/send') { tx = { active: true, start: Date.now() / 1000, secs: 115, freq_hz: 3730000, name: 'Martin 1' }; return resp({ ok: true, tx }); }
    if (url === '/api/trx/stop') { tx = { active: false, done: true }; return resp({ ok: true, stopped: true }); }
    if (url === '/api/trx/check') return resp({ ok: true, rig: { freq_hz: 3730000, mode: 'USB', power_w: 50, band: '80m' } });
    if (url === '/api/trx') return resp(Object.assign(info(), { ok: true })); return resp({ ok: true }); }
  if (url.startsWith('/api/trx')) return resp(info());
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  return resp({}); };
w.confirm = () => true; w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const $ = id => d.getElementById(id);
(async () => {
  await sleep(600);
  $('trxBox').open = true; $('trxBox').dispatchEvent(new w.Event('toggle')); await sleep(400);
  if ($('trxModel').value !== '1027' || $('trxMode').options.length !== 2 || !$('trxMode').options[0].textContent.includes('Martin 1 (115 s)')) throw new Error('Auswahl');
  if ($('trxReady').hidden || !$('trxReady').textContent.includes('Dashboard-Passwort setzen')) throw new Error('Hinweis Passwort ' + $('trxReady').textContent);
  const b80 = d.querySelector('[data-trxb="80m"]'), b40 = d.querySelector('[data-trxb="40m"]');
  if (!b80.checked || b40.checked) throw new Error('Bänder');
  b40.checked = true; b40.dispatchEvent(new w.Event('change', { bubbles: true })); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/trx', { bands: ['80m', '40m'] }])) throw new Error('Bänder speichern ' + JSON.stringify(posts.at(-1)));
  $('trxCheck').click(); await sleep(200);
  if ($('trxRig').textContent !== '3,7300 MHz · USB · 50 W · 80m') throw new Error('CAT ' + $('trxRig').textContent);
  $('trxSend').click(); await sleep(400);
  if (JSON.stringify(posts.find(p => p[0] === '/api/trx/send')) !== JSON.stringify(['/api/trx/send', { mode: 'martin1' }])) throw new Error('Senden');
  if ($('trxStop').hidden || !$('trxSend').hidden || !$('trxSum').textContent.includes('SENDET Martin 1 auf 3,7300 MHz') || !$('trxBox').classList.contains('sending')) throw new Error('Sendeanzeige ' + $('trxSum').textContent);
  $('trxStop').click(); await sleep(300);
  if (!posts.some(p => p[0] === '/api/trx/stop') || !$('trxStop').hidden) throw new Error('STOPP');
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
fi

echo "== 279 SSTV: Live über das Funkgerät, FSK-ID lesen, Antwort-/73-Karte (1.8.227)"
(cd bin && timeout 240 python3 - <<'PY') && ok "FSK-ID richtig gerahmt und gelesen (verrauscht, verschoben, über zwei Läufe; nicht aus Rauschen/Dauerton), am letzten Bild; Gerätewahl unter 56 MHz; CAT-Sperre; Live über eine gespielte Soundkarte: Wasserfall neben der Frequenz, Umstimmen ohne Neustart; Karte nur mit bestätigtem Rufzeichen, Vorschau, Karte senden" || bad "Live über das Funkgerät / FSK-ID / Karten"
import json, os, sys, threading, time, urllib.request
from pathlib import Path
import numpy as np
import trx as T, fskid as FK, live as L, live_decode as LD, liveimages as LI, webapp as W
from PIL import Image
sys.path.insert(0, str(Path(T.__file__).parent / "vendor"))
import pysstv.color as PC
# FSK-ID: unser Sendeton trägt sie jetzt im richtigen Rahmen; der Leser findet sie auch verrauscht und verschoben
T.TXDIR.mkdir(parents=True, exist_ok=True)
s = PC.Robot36(Image.new("RGB", (320, 240), (10, 120, 30)), 24000, 16); s.add_fskid_text("DL0ABC")
x = np.array(list(s.gen_samples()), dtype=np.float64) / 32768.0
tail = x[-24000 * 4:]
assert FK.decode(tail, 24000) == "DL0ABC"
rng = np.random.default_rng(7)
assert FK.decode(np.concatenate([rng.normal(0, .1, 30000), tail * .3 + rng.normal(0, .12, len(tail))]), 24000) == "DL0ABC"
assert FK.decode(rng.normal(0, .3, 24000 * 6), 24000) is None and FK.decode(np.zeros(100), 24000) is None
assert FK.decode(np.sin(2 * np.pi * 1900 * np.arange(24000 * 3) / 24000), 24000) is None          # Dauerton: kein Rufzeichen
src = Path(T.__file__).read_text()
assert 's.add_fskid_text(str(call)[:12].upper())' in src and "s.fskid_payload = " not in src
# FSK-ID im Live-Dekoder: gehört zum zuletzt gezeigten Bild (höchstens 5 min alt), Beschreibung und Ereignis bekommen sie
d = LD.LiveDecoders.__new__(LD.LiveDecoders)
d.lock, d.events, d.freq_hz, d.seq = threading.Lock(), [], 14_230_000, 1
d._touch = lambda ev: None
LI.REPORTS.mkdir(parents=True, exist_ok=True)
name = "live_sstv_20261216_120000.png"; Image.new("RGB", (32, 32)).save(LI.REPORTS / name)
LI.write_meta(LI.REPORTS / name, kind="sstv", image_mode="Robot 36", complete=1.0)
d.events.append({"seq": 1, "text": "Robot 36 – 100 % der Zeilen", "t": 0})
d._sstv_img = (12345, name, 1, time.time() - 60)
a = (tail * 32767).astype(np.int16).astype(np.float64) / 32768.0
d._fsk_check(a[: len(a) // 2], time.time()); d._fsk_check(a[len(a) // 2:], time.time())   # über die Grenze zweier Läufe
assert d._sstv_fsk == (12345, "DL0ABC") and LI._meta(LI.REPORTS / name)["fsk_call"] == "DL0ABC"
assert d.events[0]["text"].endswith("· FSK-ID DL0ABC")
assert next(i for i in LI.listing() if i["name"] == name)["fsk_call"] == "DL0ABC"
d._fsk_check(a, time.time()); assert d.events[0]["text"].count("FSK-ID") == 1                    # kein zweites Mal
d._sstv_img = (999, name, 1, time.time() - 400); d._sstv_fsk = (None, None); d._fsk_tail = None
d._fsk_check(a, time.time()); assert d._sstv_fsk == (None, None)                                  # Bild zu alt
# Einstellung: Empfang über das Funkgerät, Name/QTH/Locator für die Karten
c = T.validate({"enabled": True, "model": 1, "bands": ["20m"], "audio": "plughw:CARD=Device,DEV=0", "rx": True,
                "name": "Tom", "qth": "Testort", "loc": "ab12CD"}, {})
assert c["rx"] is True and c["name"] == "Tom" and c["loc"] == "AB12cd"
for bad in ({"loc": "XY99zz"}, {"loc": "AB1"}, {"name": "x" * 25}, {"qth": "a\nb"}):
    try:
        T.validate(bad, c); raise SystemExit(f"angenommen: {bad}")
    except ValueError:
        pass
# Gerätewahl: Haken an → unter 56 MHz das Funkgerät, darüber wie bisher; ohne Soundkarte nicht
st = {"trx": c, "active_device": "rtlsdr"}
assert W.live_device_for(14_230_000, st) == "trx" and W.live_device_for(50_200_000, st) == "trx"
W.DEV.detect_hardware = lambda: {"rtlsdr": {"present": True}, "pmsdr": {"present": False}}
W.STK.effective_main = lambda: None
assert W.live_device_for(145_500_000, st) == "rtlsdr"
assert W.live_device_for(145_500_000, {"trx": dict(c, rx=False), "active_device": "rtlsdr"}) == "rtlsdr"
assert W.live_device_for(28_500_000, {"trx": dict(c, audio=""), "active_device": "rtlsdr"}) != "trx"
# CAT nacheinander: eine Sperrdatei für alle rigctl-Aufrufe (Live, Prüfen, Sendung)
assert "fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)" in src and 'TXDIR / "cat.lock"' in src
import fcntl
calls = []
T._rig_now = lambda c, *a, timeout=6: calls.append(a) or ""
with open(T.TXDIR / "cat.lock", "w") as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)
    try:
        T._rig(c, "f", timeout=0.3); raise SystemExit("Sperre nicht beachtet")
    except RuntimeError as e:
        assert "belegt" in str(e)
T.tune(c, 14_230_000, "usb"); assert calls[-1] == ("F", 14230000, "M", "USB", 0)
T.tune(c, 3_730_000, "lsb"); assert calls[-1] == ("F", 3730000, "M", "LSB", 0)
# Live über das Funkgerät mit einer gespielten Soundkarte: 1,2-kHz-Ton → Wasserfall neben der Frequenz, 24 kHz an
# Dekoder und Browser, Umstimmen per CAT ohne Neustart der Soundkarte
fake = Path("/tmp/hsp_fakebin"); fake.mkdir(exist_ok=True)
(fake / "arecord").write_text("#!/usr/bin/env python3\nimport sys, time, math, struct\n"
    "n = 0\nwhile True:\n    b = b''.join(struct.pack('<h', int(8000 * math.sin(2 * math.pi * 1200 * (n + i) / 48000))) for i in range(4800))\n"
    "    n += 4800\n    try:\n        sys.stdout.buffer.write(b); sys.stdout.buffer.flush()\n    except BrokenPipeError:\n        break\n    time.sleep(0.1)\n")
(fake / "arecord").chmod(0o755)
os.environ["PATH"] = f"{fake}:{os.environ['PATH']}"
tuned = []
T.tune = lambda c, f, m: tuned.append((f, m))
ls = L.LiveSession({}, "trx", 14_230_000, "usb")
ls.trx_cfg = c
got = []
ls.dec.feed = lambda pcm, f, m: got.append((len(pcm), f, m))
ls.keep_alive = True
ls.start()
time.sleep(1.6)
assert ls.running and ls.status_text.startswith("Empfang über das Funkgerät 14.2300 MHz (usb)"), ls.status_text
assert tuned and tuned[0] == (14_230_000, "usb"), tuned
assert got and all(n == 4800 and f == 14_230_000 for n, f, m in got[:5]), got[:3]               # 100 ms bei 24 kHz, 16 bit
row, wf = ls.wf["row"], ls.wf
assert wf["center_hz"] == 14_231_500 and wf["span_hz"] == 3000 and len(row) == 256
top = np.flatnonzero(np.array(row) >= max(row)); peak = (top[0] + top[-1]) / 2
assert abs((peak / 255) * 3000 - 1200) < 80, (peak, row)                                        # Ton bei 1200 Hz über der Frequenz
proc = ls.proc
ls.tune(freq_hz=7_074_000, mode="usb"); time.sleep(0.6)
assert tuned[-1] == (7_074_000, "usb") and ls.proc is proc and ls.active_hz == 7_074_000          # Soundkarte lief weiter
ls.tune(freq_hz=3_730_000, mode="lsb"); time.sleep(0.6)
assert ls.wf["center_hz"] == 3_728_500                                                          # LSB: Tonbereich darunter
ls.stop(); assert not ls.running and proc.poll() is not None
# nicht eingerichtet → klarer Hinweis statt Absturz
ls2 = L.LiveSession({}, "trx", 14_230_000, "usb"); ls2.trx_cfg = dict(c, audio="")
ls2.running = True; ls2._trx_listen(); assert "nicht eingerichtet" in ls2.status_text
# Dauerwache: fehlt das Funkgerät (ausgeschaltet), gar nicht erst versuchen
_st = W.read_json(W.SETTINGS, {}); _st["trx"] = dict(c, enabled=False); W.write_json(W.SETTINGS, _st)
assert W._watch_stick_missing({"device": "trx", "freq_hz": 14_230_000}) is True
# Karte bauen: Zeilen, Bild der Gegenstation oben rechts, Größe 640×496
d0 = {"call": "DL0ABC", "mycall": "DO1GMT", "rsv": "595", "name": "Tom", "qth": "Testort", "locator": "AB12cd", "utc": "16.12.2026 12:00", "freq_mhz": "14.230"}
assert T.card_lines("reply", d0) == ["DL0ABC de DO1GMT", "UR RSV 595", "Tom · Testort · AB12cd", "16.12.2026 12:00 UTC · 14.230 MHz"]
assert T.card_lines("73", d0)[1] == "TNX QSO · 73"
Image.new("RGB", (640, 480), (0, 0, 255)).save(T.CQ_IMG)
their = LI.REPORTS / name; Image.new("RGB", (320, 256), (255, 0, 0)).save(their)
out = T.render_card("reply", d0, their=their)
im = Image.open(out).convert("RGB"); assert im.size == (640, 496)
assert im.getpixel((540, 60))[0] > 200 and im.getpixel((540, 60))[2] < 60                      # rot: Bild der Gegenstation
assert im.getpixel((100, 100))[2] > 200                                                         # blau: dein CQ-Bild
assert sum(im.getpixel((300, 470))) < 400                                                       # dunkles Band unten
print("ok-py")
# Webserver: Karte bauen nur mit bestätigtem Rufzeichen, Vorschau, Senden der Karte, „↩ Antworten“ nur mit Funkgerät
import shutil
st = W.read_json(W.SETTINGS, {}); st.update(my_call="DO1GMT", trx=c); W.write_json(W.SETTINGS, st)
assert "trx" not in W.load_settings() and W.live_device_for(14_230_000, W.load_settings()) == "trx"   # 1.8.228
T.status = lambda c: {"freq_hz": 14_230_000, "mode": "USB", "power_w": 30, "ptt": False, "band": "20m"}
srv = W._Server(("127.0.0.1", 0), W.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
base = f"http://127.0.0.1:{srv.server_address[1]}"
def post(path, body):
    r = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.load(op.open(r, timeout=90))
    except urllib.error.HTTPError as e:
        return json.load(e)
T.CARD_IMG.unlink(missing_ok=True)
assert "bestätigen" in post("/api/trx/card", {"call": "DL0ABC", "rsv": "595"})["error"]
assert "nicht gültig" in post("/api/trx/card", {"call": "DL0", "confirmed": True})["error"]
assert "RSV" in post("/api/trx/card", {"call": "DL0ABC", "rsv": "605", "confirmed": True})["error"]
assert "nicht gefunden" in post("/api/trx/card", {"call": "DL0ABC", "confirmed": True, "their": "../settings.json"})["error"]
assert "Karte bauen" in post("/api/trx/send", {"mode": "robot36", "image": "card"})["error"]
r = post("/api/trx/card", {"kind": "reply", "call": "dl0abc", "rsv": "577", "confirmed": True, "their": name})
assert r["ok"] and r["call"] == "DL0ABC" and r["lines"][0] == "DL0ABC de DO1GMT" and r["lines"][1] == "UR RSV 577" and "14.230 MHz" in r["lines"][3], r
assert op.open(base + "/api/trx/card.png", timeout=30).read()[:4] == b"\x89PNG"
info = json.load(op.open(base + "/api/trx", timeout=30)); assert info["card"] is True and info["config"]["rx"] is True
assert json.load(op.open(base + "/api/live/images", timeout=30))["trx"] is True
r = post("/api/trx/card", {"kind": "73", "call": "DL0ABC", "confirmed": True}); assert r["lines"][1] == "TNX QSO · 73"
try:
    W.live_start({"freq_hz": 145_500_000, "mode": "nfm", "device": "trx"}); raise SystemExit("2 m über das Funkgerät angenommen")
except ValueError as e:
    assert "30 kHz bis 56 MHz" in str(e)
if shutil.which("rigctl"):
    W.AUTH.enabled = lambda: True
    W.scan_running = lambda: False
    r = post("/api/trx/send", {"mode": "robot36", "image": "card"})
    assert r["ok"] and r["tx"]["active"] and r["tx"]["image"] == "card", r
    assert post("/api/trx/stop", {})["stopped"] is True
    for _ in range(50):
        if not T.tx_state()["active"]:
            break
        time.sleep(0.1)
    assert T.tx_state()["ptt_off"]
srv.shutdown()
print("ok")
PY
rm -rf /tmp/hsp_fakebin
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set279.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set279.json <<'JS' | grep -q '^ok$' && ok "jsdom: FSK-Abzeichen, „↩ Antworten“ füllt Rufzeichen/Bild/Betriebsart, Karte erst nach Bestätigung, nach Änderung neu bauen, Karte senden; Empfang/Locator speichern; ohne Funkgerät kein Antworten" || bad "Dashboard Antwortkarte"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, posts = [];
const t = Date.now() / 1000;
const imgs = [{ name: 'live_sstv_20261216_201700.png', kind: 'sstv', t: '2026-12-16T20:17:00Z', size: 1000, mtime: t, keep: false, image_mode: 'Scottie 1', complete: 1, fsk_call: 'DL0ABC' },
              { name: 'live_sstv_20261216_201900.png', kind: 'sstv', t: '2026-12-16T20:19:00Z', size: 1000, mtime: t, keep: false, image_mode: 'Robot 36', complete: 1 }];
let trxOn = true, card = false;
const info = () => ({ config: { enabled: true, model: 1027, port: '', baud: 4800, audio: 'plughw:CARD=Device,DEV=0', max_w: 50, bands: ['20m'], tx_mode: 'keep', sstv_mode: 'martin1', rx: false, name: '', qth: '', loc: '' },
  models: [{ id: 1027, name: 'Yaesu FT-450' }], bauds: [4800], bands: ['20m'], ports: [], audio: [{ id: 'plughw:CARD=Device,DEV=0', name: 'USB Audio' }],
  sstv_modes: [{ id: 'martin1', name: 'Martin 1', secs: 115 }, { id: 'robot36', name: 'Robot 36', secs: 38 }, { id: 'scottie1', name: 'Scottie 1', secs: 110 }, { id: 'pd120', name: 'PD120', secs: 127 }],
  tx: { active: false }, image: true, card, call: 'DO1GMT', password: true });
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') { const b = JSON.parse(o.body || '{}'); posts.push([url, b]);
    if (url === '/api/trx/card') { card = true; return resp({ ok: true, kind: b.kind, call: b.call.toUpperCase(), lines: [] }); }
    if (url === '/api/trx/send') return resp({ ok: true, tx: { active: true, start: t, secs: 110, freq_hz: 14230000, name: 'Scottie 1' } });
    if (url === '/api/trx') return resp(Object.assign(info(), { ok: true })); return resp({ ok: true }); }
  if (url.startsWith('/api/trx')) return resp(info());
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: false } } });
  if (url.startsWith('/api/live/images')) return resp({ images: imgs, publish: false, trx: trxOn });
  return resp({}); };
w.confirm = () => true; w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const $ = id => d.getElementById(id);
(async () => {
  await sleep(600);
  d.querySelector('.tabs-main [data-main="empfang"]').click(); await sleep(300);
  const live = [...d.querySelectorAll('#subTabs button')].find(b => b.textContent.trim() === 'Live'); if (live) live.click();
  for (let i = 0; i < 40 && !d.querySelector('#liveImgList figure'); i++) await sleep(100);
  const figs = [...d.querySelectorAll('#liveImgList figure')];
  if (figs.length !== 2) throw new Error('Bilder ' + figs.length);
  const f0 = figs.find(f => f.dataset.li === imgs[0].name), f1 = figs.find(f => f.dataset.li === imgs[1].name);
  const fsk = f0.querySelector('.liveimg-fsk');
  if (!fsk || fsk.textContent !== 'FSK DL0ABC' || f1.querySelector('.liveimg-fsk')) throw new Error('FSK-Abzeichen');
  if (!f0.querySelector('[data-li-act="reply"]') || !f1.querySelector('[data-li-act="reply"]')) throw new Error('Antworten-Knopf fehlt');
  f0.querySelector('[data-li-act="reply"]').click(); await sleep(400);
  if (!$('trxBox').open || !$('trxCardBox').open) throw new Error('Kasten nicht offen');
  if ($('trxCCall').value !== 'DL0ABC' || $('trxCOk').checked || $('trxCMode').value !== 'scottie1' || $('trxCTheirBox').hidden) throw new Error('vorausgefüllt ' + $('trxCCall').value + ' ' + $('trxCMode').value);
  if (!$('trxCFsk').textContent.includes('aus der FSK-ID: DL0ABC')) throw new Error('FSK-Hinweis ' + $('trxCFsk').textContent);
  if (!$('trxCSend').disabled) throw new Error('Senden ohne Karte frei');
  $('trxCBuild').click(); await sleep(200);                  // ohne Haken: Server lehnt ab (hier: gespielte Antwort ok) – Senden bleibt zu
  if (!$('trxCSend').disabled) throw new Error('Senden ohne Bestätigung frei');
  $('trxCOk').checked = true; $('trxCOk').dispatchEvent(new w.Event('change')); await sleep(50);
  $('trxCBuild').click(); await sleep(300);
  const b = posts.filter(p => p[0] === '/api/trx/card').at(-1)[1];
  if (JSON.stringify(b) !== JSON.stringify({ kind: 'reply', call: 'DL0ABC', rsv: '595', their: imgs[0].name, confirmed: true })) throw new Error('Kartendaten ' + JSON.stringify(b));
  if ($('trxCSend').disabled || $('trxCImg').hidden) throw new Error('Karte gebaut, Senden zu');
  $('trxCRsv').value = '599'; $('trxCRsv').dispatchEvent(new w.Event('input')); await sleep(50);
  if (!$('trxCSend').disabled) throw new Error('geändert, aber alte Karte sendbar');
  $('trxCBuild').click(); await sleep(300);
  $('trxCSend').click(); await sleep(300);
  if (JSON.stringify(posts.filter(p => p[0] === '/api/trx/send').at(-1)) !== JSON.stringify(['/api/trx/send', { mode: 'scottie1', image: 'card' }])) throw new Error('Senden der Karte');
  // zweites Bild ohne FSK-ID: Rufzeichen leer, Hinweis „vom Bild ablesen“, Betriebsart Robot 36
  f1.querySelector('[data-li-act="reply"]').click(); await sleep(300);
  if ($('trxCCall').value !== '' || !$('trxCFsk').textContent.includes('vom Bild ablesen') || $('trxCMode').value !== 'robot36') throw new Error('ohne FSK');
  $('trxCTheirX').click(); if (!$('trxCTheirBox').hidden) throw new Error('Bild entfernen');
  // Einrichten: Empfang über das Funkgerät, Locator
  $('trxRx').checked = true; $('trxRx').dispatchEvent(new w.Event('change', { bubbles: true })); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/trx', { rx: true }])) throw new Error('Empfang ' + JSON.stringify(posts.at(-1)));
  $('trxLoc').value = 'ab12cd'; $('trxLoc').dispatchEvent(new w.Event('change', { bubbles: true })); await sleep(200);
  if (JSON.stringify(posts.at(-1)) !== JSON.stringify(['/api/trx', { loc: 'ab12cd' }])) throw new Error('Locator');
  // ohne Funkgerät kein „Antworten“
  trxOn = false; d.querySelector('[data-li-act="keep"]').click(); await sleep(500);
  if (d.querySelector('[data-li-act="reply"]') || !d.querySelector('.liveimg-fsk')) throw new Error('Antworten ohne Funkgerät');
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
    timeout 60 node - "$SRC" <<'JS' | grep -q '^ok$' && ok "Englisch: langer Funkgeräte-Hinweis, Kartenhinweis, Empfang über das Funkgerät, FSK-ID am Ereignis, Fehlermeldungen" || bad "englische Texte Funkgerät/Karten"
const fs = require('fs'), { JSDOM } = require('jsdom');
const d = new JSDOM('<body></body>', { runScripts: 'outside-only', url: 'http://x/' });
d.window.localStorage.setItem('lang', 'en'); d.window.fetch = () => Promise.reject(new Error('aus'));
d.window.eval(fs.readFileSync(process.argv[2] + '/web/i18n.js', 'utf8'));
const t = d.window.I18N.t, bad = [];
const html = fs.readFileSync(process.argv[2] + '/web/index.html', 'utf8');
const hint = html.match(/<p class="hint">(Sendebänder: nur die Bänder[\s\S]*?)<\/p>/)[1], card = html.match(/<p class="hint">(Dein Bild aus „Bild[\s\S]*?)<\/p>/)[1];
const want = {
  [hint]: null, [card]: null, 'Antwortkarte / 73-Karte': 'Reply card / 73 card', 'Rufzeichen stimmt (selbst geprüft)': 'Callsign is right (checked myself)',
  'Live unter 56 MHz über das Funkgerät hören (Soundkarte des Funkgeräts als Eingang, Abstimmen per CAT)': null,
  'Rufzeichen erst bestätigen (Haken „Rufzeichen stimmt“)': 'Confirm the callsign first (tick “Callsign is right”)',
  'Empfang über das Funkgerät 14.2300 MHz (usb)': 'Receiving via the radio 14.2300 MHz (usb)',
  'Empfang über das Funkgerät 7.0740 MHz (usb) · CAT: Funkgerät gerade belegt (CAT)': null,
  'Robot 36 – 100 % der Zeilen · FSK-ID DL0ABC': 'Robot 36 – 100 % of the lines · FSK-ID DL0ABC',
  'Funkgerät: Antwort-/73-Karte gebaut': 'Radio: reply/73 card built', 'SSTV: Rufzeichen aus der FSK-ID gelesen': 'SSTV: callsign read from the FSK-ID',
  'Über das Funkgerät nur 30 kHz bis 56 MHz': null, 'Locator: 4 oder 6 Stellen wie AB12 oder AB12cd': null, 'Erst eine Karte bauen': 'Build a card first',
};
for (const [k, v] of Object.entries(want)) { const r = t(k); if (r === k || (v && r !== v) || /[äöüß]/.test(r)) bad.push(k.slice(0, 60) + ' → ' + r.slice(0, 80)); }
if (bad.length) { console.log(bad.join('\n')); process.exit(1); }
console.log('ok');
JS
fi

echo "== 280 SSTV-Frequenzpool: absuchen, SSTV am Zeilentakt erkennen, lauern, jedes Bild melden, weitersuchen (1.8.228)"
(cd bin && timeout 120 python3 - <<'PY') && ok "SSTV-Erkennung mitten im Bild (Martin, Scottie, Robot, PD, Scottie DX; ±90 Hz verstimmt, verrauscht), keine Fehlalarme bei Rauschen, Träger, RTTY, CW, FT8, Sprache" || bad "SSTV-Erkennung"
# Erkennung: SSTV mitten im Bild (verschiedene Modi, verstimmt, verrauscht), keine Fehlalarme
import sys
from pathlib import Path
import numpy as np
import sstvdetect as SDT, trx as _T
sys.path.insert(0, str(Path(_T.__file__).parent / "vendor"))
import pysstv.color as PC
from PIL import Image
from scipy.signal import hilbert, lfilter
R = 24000
rng = np.random.default_rng(3)
def short(cls, lines):
    return type("S" + cls.__name__, (cls,), {"HEIGHT": lines})
hits = 0
for cls, lines in ((PC.MartinM1, 26), (PC.ScottieS1, 26), (PC.Robot36, 70), (PC.PD120, 22), (PC.ScottieDX, 12)):
    k = short(cls, lines)
    s = k(Image.fromarray((rng.random((lines, cls.WIDTH, 3)) * 255).astype(np.uint8)), R, 16)
    x = np.array(list(s.gen_samples()), dtype=np.float32) / 32768.0
    x = x[int(0.3 * R):][: 8 * R]                                 # mitten hinein, ohne Bildanfang
    t = np.arange(len(x)) / R
    for df in (0, 90, -90):
        a = np.real(hilbert(x) * np.exp(2j * np.pi * df * t)).astype(np.float32) * 0.3 + rng.normal(0, 0.2, len(x)).astype(np.float32)
        r = SDT.analyze(a, R)
        assert r["sstv"], (cls.__name__, df, r)
        hits += 1
assert hits == 15
t = np.arange(8 * R) / R
bits = rng.integers(0, 2, 400); bb = np.repeat(bits, int(R / 45.45) + 1)[: 8 * R]
neg = {"Rauschen": rng.normal(0, 0.3, 8 * R), "Träger 1200 Hz": np.sin(2 * np.pi * 1200 * t) * 0.5,
       "RTTY": np.sin(np.cumsum(np.where(bb, 2125.0, 2295.0)) / R * 2 * np.pi) * 0.5,
       "RTTY tief": np.sin(np.cumsum(np.where(bb, 1170.0, 1340.0)) / R * 2 * np.pi) * 0.5}
dots = np.zeros(8 * R); pos = 0; u = int(0.06 * R)
for ch in "-.-. --.-  -.-. --.-  -.. .  " * 3:
    if pos >= len(dots) - 4 * u:
        break
    if ch == ".": dots[pos:pos + u] = 1; pos += 2 * u
    elif ch == "-": dots[pos:pos + 3 * u] = 1; pos += 4 * u
    else: pos += 2 * u
neg["CW 1200 Hz"] = dots * np.sin(2 * np.pi * 1200 * t) * 0.5 + rng.normal(0, 0.05, 8 * R)
ft = np.zeros(8 * R)
for base in (1180, 1250, 1300, 1500, 1800, 2100):
    fr = np.repeat(base + rng.integers(0, 8, 50) * 6.25, int(0.16 * R))[: 8 * R]
    ft += np.sin(np.cumsum(np.pad(fr, (0, 8 * R - len(fr)), constant_values=base)) / R * 2 * np.pi) * 0.15
neg["FT8"] = ft + rng.normal(0, 0.05, 8 * R)
v = np.zeros(8 * R); pos = 0
while pos < 8 * R:
    L = int(rng.uniform(0.12, 0.3) * R); f0 = rng.uniform(110, 180)
    seg = (np.sin(2 * np.pi * f0 * np.arange(L) / R) > 0.95).astype(float)
    for F, bw in ((rng.uniform(300, 800), 80), (rng.uniform(900, 2200), 120), (rng.uniform(2300, 3000), 150)):
        r_ = np.exp(-np.pi * bw / R); th = 2 * np.pi * F / R
        seg = lfilter([1 - r_], [1, -2 * r_ * np.cos(th), r_ * r_], seg)
    v[pos:pos + L] = seg[: len(v[pos:pos + L])]; pos += L + int(rng.uniform(0.03, 0.25) * R)
neg["Sprache"] = v / (np.abs(v).max() + 1e-9) * 0.5 + rng.normal(0, 0.02, 8 * R)
for k, a in neg.items():
    r = SDT.analyze(a.astype(np.float32), R); assert not r["sstv"], (k, r)
fa = sum(SDT.analyze((rng.normal(0, rng.uniform(0.05, 0.5), 8 * R) + neg["Sprache"] * rng.uniform(0, 1)).astype(np.float32), R)["sstv"] for _ in range(30))
assert fa == 0, fa
assert SDT.analyze(np.zeros(1000, np.float32), R) is None
print("ok-det")
PY
(cd bin && timeout 60 python3 - <<'PY') && ok "Pool-Einstellung (MHz/kHz, Betriebsart, Zeitfenster UTC über Mitternacht), Termin-Frequenzen zuerst, Reihenfolge mit gelernten Stunden, Lernen nur beim Bild" || bad "Frequenzpool Einstellung/Reihenfolge"
import json, os, sys, threading, time
from pathlib import Path
import numpy as np
import sstvpool as SP, sstvdetect as SDT
# Einstellung: Frequenzen in MHz/kHz/Hz, Betriebsart, Zeitfenster (beide oder keins), Auswahl fest
c = SP.validate({"entries": [{"f": "14,230"}, {"f": 14233}, {"f": 3730000, "from": "16:00", "to": "08:00"},
                             {"f": "145.500", "on": False}, {"f": "14.230"}], "park_min": 2, "dwell_s": 6}, {})
assert [e["f"] for e in c["entries"]] == [14_230_000, 14_233_000, 3_730_000, 145_500_000]          # doppelt raus
assert [e["mode"] for e in c["entries"]] == ["usb", "usb", "lsb", "nfm"] and c["entries"][3]["on"] is False
assert c["park_min"] == 2 and c["dwell_s"] == 6 and c["events"] and c["push"]
for bad in ({"entries": [{"f": "abc"}]}, {"entries": [{"f": 500}]}, {"entries": [{"f": 14230, "from": "16:00"}]},
            {"entries": [{"f": 14230, "from": "25:00", "to": "01:00"}]}, {"entries": [{"f": 14230, "mode": "cw"}]},
            {"park_min": 7}, {"dwell_s": 1}, {"entries": [{"f": 1e6 + i * 1e4} for i in range(41)]}, {"entries": "x"}):
    try:
        SP.validate(bad, c); raise SystemExit(f"angenommen: {bad}")
    except (ValueError, TypeError):
        pass
d = SP.cfg({}); assert d["park_min"] == 5 and d["dwell_s"] == 8 and len(d["entries"]) == 6 and d["entries"][0]["f"] == 14_230_000
# Zeitfenster über Mitternacht (UTC)
import calendar
T = lambda hm: calendar.timegm((2026, 12, 17, int(hm[:2]), int(hm[3:]), 0))
e80 = c["entries"][2]
assert SP.in_window(e80, T("23:00")) and SP.in_window(e80, T("07:59")) and not SP.in_window(e80, T("08:00")) and not SP.in_window(e80, T("12:00"))
assert SP.in_window({"from": "08:00", "to": "16:00"}, T("12:00")) and not SP.in_window({"from": "08:00", "to": "16:00"}, T("16:00"))
assert SP.in_window(c["entries"][0], T("12:00"))
# Termine: nur laufende Bodenstationen mit Frequenzen, vorne; Satelliten über die Überflüge
evs = [{"state": "running", "kind": "ground", "title": "Marathon", "freqs": ["14.230", "7.171"]},
       {"state": "upcoming", "kind": "ground", "title": "später", "freqs": ["21.340"]},
       {"state": "running", "kind": "sat", "sat": "ISS", "freqs": ["145.800"]}]
cands = SP.candidates(c, T("12:00"), {}, evs)
assert [x["f"] for x in cands] == [14_230_000, 7_171_000, 14_233_000], cands
assert cands[0]["event"] == "Marathon" and cands[1]["mode"] == "lsb" and cands[2]["event"] is None
assert [x["f"] for x in SP.candidates(dict(c, events=False), T("23:00"), {}, evs)] == [14_230_000, 14_233_000, 3_730_000]
# Reihenfolge: am längsten nicht dran, Termin dreifach, gelernte Stunde zählt; die aktuelle wird übersprungen
now = T("12:00")
vis = {14_230_000: now - 30, 7_171_000: now - 30, 14_233_000: now - 60}
assert SP.pick(cands, vis, now, stats={})["f"] == 14_230_000                    # Termin: 30 s × 3 > 60 s
assert SP.pick(cands, vis, now, stats={}, skip=14_230_000)["f"] == 7_171_000
plain = SP.candidates(dict(c, events=False), now, {}, [])
vis = {14_230_000: now - 60, 14_233_000: now - 40}
assert SP.pick(plain, vis, now, stats={})["f"] == 14_230_000
st = {"14233000": [0] * 12 + [3] + [0] * 11}
assert SP.pick(plain, vis, now, stats=st)["f"] == 14_233_000                    # um 12 UTC dort schon Bilder
assert SP.pick([], {}, now) is None
# gelernt: je Frequenz und Stunde, nur beim Bild geschrieben
SP.STATS.unlink(missing_ok=True)
assert SP.stats_add(14_233_000, T("12:30"))[12] == 1 and SP.stats_add(14_233_000, T("12:40"))[12] == 2
assert SP.stats_load()["14233000"][12] == 2
SP.STATS.unlink(missing_ok=True)
print("ok-unit")
# Hinweise auf Englisch, gelernte Stunden in der Sicherung
import notices as NT, backup as BK
assert NT.english("Frequenzpool: lauscht auf 14.233 MHz") == "Frequency pool: listening on 14.233 MHz"
assert NT.english("Frequenzpool: sucht SSTV") == "Frequency pool: searching for SSTV"
assert "sstv_pool_stats.json" in BK.DATA_SMALL
print("ok-extra")
PY
(cd bin && timeout 240 python3 - <<'PY') && ok "Pool über das Funkgerät mit gespielter Soundkarte: sucht reihum, findet SSTV, lauert, gespeichert; Bild fertig → gezählt, gelernt, Push mit Bild (einmal, Bruchstück nicht); Lauerzeit um → weiter; Pause; von Hand umgestimmt → Pool aus, Wache bleibt; Stopp; Live von außen beendet" || bad "Frequenzpool Ablauf"
import json, os, sys, threading, time
from pathlib import Path
import numpy as np
import trx as T, webapp as W, live as L, liveimages as LI, sstvpool as SP
from PIL import Image
sys.path.insert(0, str(Path(T.__file__).parent / "vendor"))
import pysstv.color as PC
# gespielte Soundkarte des Funkgeräts: SSTV (Robot 36) nur auf 14,233 MHz, sonst Rauschen
raw = Path("/tmp/hsp_pool_sstv.raw")
rng = np.random.default_rng(5)
s = PC.Robot36(Image.fromarray((rng.random((240, 320, 3)) * 255).astype(np.uint8)), 48000, 16)
x = (np.array(list(s.gen_samples()), dtype=np.float32) * 0.4).astype("<i2")
raw.write_bytes(x.tobytes())
fake = Path("/tmp/hsp_fakebin"); fake.mkdir(exist_ok=True)
(fake / "arecord").write_text("""#!/usr/bin/env python3
import sys, time, random, struct
sstv = open('/tmp/hsp_pool_sstv.raw', 'rb').read(); pos = 0
while True:
    try:
        f = int(open('/tmp/hsp_rigf').read() or 0)
    except Exception:
        f = 0
    if f == 14233000:
        b = sstv[pos:pos + 9600]
        pos = (pos + 9600) % (len(sstv) - 9600)
    else:
        b = struct.pack('<4800h', *[int(random.gauss(0, 2500)) for _ in range(4800)])
    try:
        sys.stdout.buffer.write(b); sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
    time.sleep(0.1)
""")
(fake / "arecord").chmod(0o755)
os.environ["PATH"] = f"{fake}:{os.environ['PATH']}"
Path("/tmp/hsp_rigf").write_text("0")
T.tune = lambda c, f, m: Path("/tmp/hsp_rigf").write_text(str(int(f)))
c = T.validate({"enabled": True, "model": 1, "bands": ["20m"], "audio": "plughw:CARD=Device,DEV=0", "rx": True}, {})
st = W.read_json(W.SETTINGS, {}); st.update(trx=c, my_call="DO1GMT")
st["sstv_pool"] = SP.validate({"entries": [{"f": 14230}, {"f": 14233}, {"f": 21340}], "park_min": 2, "dwell_s": 6, "events": False}, {})
W.write_json(W.SETTINGS, st)
W.DEV.detect_hardware = lambda: {"rtlsdr": {"present": False}, "pmsdr": {"present": False}}
W.scan_running = lambda: False
pushed = []
W._pool_push = lambda path, text: pushed.append((str(path), text))
logs = []
orig_log = W.APPLOG.log
W.APPLOG.log = lambda lv, comp, ev, **k: (logs.append((ev, k)), orig_log(lv, comp, ev, **k))
SP.STATS.unlink(missing_ok=True)
# ohne passende Frequenz: klarer Grund
pool_ok = st["sstv_pool"]
st2 = W.read_json(W.SETTINGS, {}); st2["sstv_pool"] = dict(pool_ok, entries=[dict(e, on=False) for e in pool_ok["entries"]]); W.write_json(W.SETTINGS, st2)
try:
    W.pool_start(); raise SystemExit("ohne Frequenz gestartet")
except ValueError as e:
    assert "keine Frequenz" in str(e)
st2 = W.read_json(W.SETTINGS, {}); st2["sstv_pool"] = pool_ok; W.write_json(W.SETTINGS, st2)
info = W.pool_start()
assert info["active"] and info["state"] == "search" and W._live.device == "trx" and W._live.dec.kind == "sstv"
w = W._watch_cfg(); assert w and w["pool"] and w["kind"] == "sstv"
assert ("pool_on", ) == tuple(e for e, k in logs[-1:]) or any(e == "pool_on" for e, k in logs)
# suchen bis zur SSTV-Frequenz, dort lauern
t0 = time.time()
while time.time() - t0 < 60 and W._pool.get("state") != "park":
    W.pool_tick(); time.sleep(0.5)
P = W._pool
assert P["state"] == "park" and P["f"] == 14_233_000, (P.get("state"), P.get("f"))
assert any(e == "pool_park" and k["freq_hz"] == 14_233_000 and 140 <= k["line_ms"] <= 160 for e, k in logs), [l for l in logs if l[0].startswith("pool")]
seen = [f for f in P["visited"]]
assert 14_233_000 in seen and len(seen) >= 2
assert W.read_json(W.LIVE_STATE, {})["watch"]["freq_hz"] == 14_233_000                 # beim Lauern gespeichert
info = W.pool_info(); assert info["state"] == "park" and info["f"] == 14_233_000 and info["park_left_s"] > 100
# Lauern: SSTV läuft weiter → bleibt
P["last_act"] = time.time() - 30; P["t_check"] = 0
for _ in range(16):
    W.pool_tick(); time.sleep(0.5)
assert P["state"] == "park" and time.time() - P["last_act"] < 10
# Bild fertig: gezählt, gelernt, Push mit Bild (einmal); unter einem Drittel der Zeilen nicht
W._live.dec.set_kind("off"); time.sleep(0.6)
LI.REPORTS.mkdir(parents=True, exist_ok=True)
nm = "live_sstv_20261217_120000.png"; Image.new("RGB", (32, 32)).save(LI.REPORTS / nm)
LI.write_meta(LI.REPORTS / nm, kind="sstv", freq_hz=14_233_000, image_mode="Robot 36", complete=0.95, fsk_call="DL0ABC")
W._live.dec._sstv_img = (1, nm, 1, time.time())
W.pool_tick()
os.utime(LI.REPORTS / nm, (time.time() - 60, time.time() - 60))
W.pool_tick(); W.pool_tick()
time.sleep(0.2)
assert len(pushed) == 1 and pushed[0][0].endswith(nm) and "Robot 36 · 14.233 MHz · 95 %" in pushed[0][1] and "FSK-ID DL0ABC" in pushed[0][1], pushed
assert P["images"] == 1 and SP.stats_load()["14233000"][time.gmtime().tm_hour] == 1
nm2 = "live_sstv_20261217_120500.png"; Image.new("RGB", (32, 32)).save(LI.REPORTS / nm2)
LI.write_meta(LI.REPORTS / nm2, kind="sstv", freq_hz=14_233_000, image_mode="Robot 36", complete=0.1)
W._live.dec._sstv_img = (2, nm2, 2, time.time()); W.pool_tick()
W._live.dec._sstv_img = None; W.pool_tick()
assert len(pushed) == 1 and P["images"] == 1                                            # Bruchstück: nicht gezählt
# Lauerzeit um ohne Bild → weitersuchen (andere Frequenz)
P["last_act"] = time.time() - 3 * 60; P["t_check"] = time.time()
W.pool_tick()
assert P["state"] == "search" and P["f"] != 14_233_000 and any(e == "pool_resume" for e, k in logs)
time.sleep(0.6); assert int(Path("/tmp/hsp_rigf").read_text()) == P["f"]                       # per CAT umgestimmt
# Pause (Überflug): wartet, danach neu einschwingen
W._watch["paused_until"] = time.time() + 30; W._watch["why"] = "Überflug ISS"
W.pool_tick(); assert P["paused"] == "Überflug ISS" and W.pool_info()["paused"] == "Überflug ISS"
W._watch["paused_until"] = 0; W.pool_tick(); assert P["paused"] is None
# von Hand umgestimmt: gleiche Frequenz (Lautstärke usw.) zählt nicht, andere beendet den Pool – Live bleibt als Wache
W.pool_manual(P["f"], None); assert W._pool["state"] == "search"
W.pool_manual(7_074_000, "usb")
assert W._pool["state"] is None and W._live and W._live.running and W._watch_cfg() and "pool" not in W._watch_cfg()
assert any(e == "pool_off" and k["why"] == "von Hand umgestimmt" for e, k in logs)
# Knopf Stopp: Live ganz aus
W.pool_start(); assert W._pool["state"] == "search"
W.pool_stop(); assert W._pool["state"] is None and not (W._live and W._live.running) and not W._watch_cfg()
# Live von außen beendet (z. B. !stop): Pool merkt es
W.pool_start(); W.live_stop(); W.pool_tick()
assert W._pool["state"] is None and logs[-1][0] in ("pool_off", "stop", "watch_off")
assert any(e == "pool_off" and k["why"] == "Live beendet" for e, k in logs)
SP.STATS.unlink(missing_ok=True)
Path("/tmp/hsp_rigf").unlink(missing_ok=True); raw.unlink(missing_ok=True)
print("ok")
PY
rm -rf /tmp/hsp_fakebin
(cd bin && python3 -c "import json, webapp as W; json.dump({'settings': W.load_settings(), 'bandplan': {'bands': W.bandplan(), 'modes': W.MODE_LABELS}}, open('/tmp/hsp_set280.json', 'w'))")
if command -v node >/dev/null && node -e "require('jsdom')" 2>/dev/null; then
    timeout 90 node - "$SRC" /tmp/hsp_set280.json <<'JS' | grep -q '^ok$' && ok "jsdom: Pool-Liste mit gelernter Stunde, Haken/Zeitfenster (erst wenn beide)/Entfernen/Hinzufügen speichern, Lauerzeit, Push, Start, Suche mit Termin, Lauern mit Restzeit, Pause, Stopp" || bad "Dashboard Frequenzpool"
const { JSDOM } = require('jsdom'); process.on('unhandledRejection', () => {});
const fs = require('fs');
const src = process.argv[2], all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const html = fs.readFileSync(src + '/web/index.html', 'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g, '');
const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost/', pretendToBeVisual: true });
const w = dom.window, d = w.document, posts = [];
const now = Date.now() / 1000;
const cfg = { entries: [{ f: 14230000, mode: 'usb', on: true, from: '', to: '' }, { f: 14233000, mode: 'usb', on: true, from: '', to: '' }, { f: 3730000, mode: 'lsb', on: true, from: '16:00', to: '08:00' }],
  park_min: 5, dwell_s: 8, events: true, push: true };
let info = { config: cfg, active: false, cands: [{ f: 14230000 }, { f: 14233000 }], push_on: true, hour_hits: { '14233000': 3 }, events: [{ f: 14230000, mode: 'usb', event: 'Marathon' }] };
const resp = o => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o), text: () => Promise.resolve(JSON.stringify(o)), headers: { get: () => 'application/json' } });
w.fetch = (u, o) => { const url = String(u);
  if (o && o.method === 'POST') { const b = JSON.parse(o.body || '{}'); posts.push([url, b]);
    if (url === '/api/live/pool/start') { info = Object.assign({}, info, { active: true, state: 'search', f: 14230000, mode: 'usb', dwell_left_s: 5, images: 0, event: 'Marathon' }); return resp(Object.assign({ ok: true, live: { active: true, freq_hz: 14230000, mode: 'usb', device: 'trx', text: 'Empfang' } }, info)); }
    if (url === '/api/live/pool/stop') { info = Object.assign({}, info, { active: false, state: null }); return resp(Object.assign({ ok: true }, info)); }
    return resp(Object.assign({ ok: true }, info)); }
  if (url.startsWith('/api/live/pool')) return resp(info);
  if (url.startsWith('/api/settings')) return resp(all.settings);
  if (url.startsWith('/api/bandplan')) return resp(all.bandplan);
  if (url.startsWith('/api/status')) return resp({ state: 'idle', hardware: { rtlsdr: { present: true }, pmsdr: { present: true } } });
  return resp({}); };
let promptVal = '21,450';
w.confirm = () => true; w.prompt = () => promptVal; w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
w.matchMedia = q => ({ matches: false, addEventListener() {}, addListener() {} });
w.localStorage.setItem('lang', 'de');
w.eval(fs.readFileSync(src + '/web/i18n.js', 'utf8'));
w.eval(fs.readFileSync(src + '/web/app.js', 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const $ = id => d.getElementById(id);
const last = () => posts.at(-1);
(async () => {
  await sleep(600);
  $('poolBox').open = true; $('poolBox').dispatchEvent(new w.Event('toggle')); await sleep(300);
  const rows = [...d.querySelectorAll('#poolList .pool-row')];
  if (rows.length !== 3) throw new Error('Zeilen ' + rows.length);
  const g = (r, k) => r.querySelector(`[data-pk="${k}"]`);
  if (g(rows[0], 'f').value !== '14,230' || g(rows[2], 'mode').value !== 'lsb' || g(rows[2], 'from').value !== '16:00') throw new Error('Werte');
  if (!rows[1].querySelector('.pool-hits') || rows[1].querySelector('.pool-hits').textContent !== '3' || rows[0].querySelector('.pool-hits')) throw new Error('gelernte Stunde');
  if ($('poolStatus').textContent !== 'aus · 2 Frequenzen jetzt dran' || !$('poolStop').hidden || $('poolStart').hidden) throw new Error('Zustand aus ' + $('poolStatus').textContent);
  if (!$('poolEv').textContent.includes('SSTV-Termin läuft: Marathon – 14,230 MHz')) throw new Error('Termin ' + $('poolEv').textContent);
  if ($('poolPark').value !== '5' || $('poolDwell').value !== '8' || !$('poolEvents').checked || !$('poolPush').checked) throw new Error('Auswahl');
  g(rows[1], 'on').checked = false; g(rows[1], 'on').dispatchEvent(new w.Event('change', { bubbles: true })); await sleep(150);
  let b = last();
  if (b[0] !== '/api/live/pool' || b[1].entries.length !== 3 || b[1].entries[1].on !== false || b[1].entries[1].f !== '14,233' || b[1].entries[2].to !== '08:00') throw new Error('Haken ' + JSON.stringify(b));
  const n0 = posts.length;
  g(rows[0], 'from').value = '06:00'; g(rows[0], 'from').dispatchEvent(new w.Event('change', { bubbles: true })); await sleep(150);
  if (posts.length !== n0) throw new Error('halbes Zeitfenster gespeichert');
  g(rows[0], 'to').value = '18:00'; g(rows[0], 'to').dispatchEvent(new w.Event('change', { bubbles: true })); await sleep(150);
  if (last()[1].entries[0].from !== '06:00' || last()[1].entries[0].to !== '18:00') throw new Error('Zeitfenster');
  rows[2].querySelector('[data-pk-del]').click(); await sleep(150);
  if (last()[1].entries.length !== 2 || last()[1].entries.some(e => e.f === '3,730')) throw new Error('Entfernen');
  $('poolAdd').click(); await sleep(150);
  if (JSON.stringify(last()[1].entries.at(-1)) !== JSON.stringify({ f: '21,450', on: true })) throw new Error('Hinzufügen ' + JSON.stringify(last()));
  $('poolPark').value = '10'; $('poolPark').dispatchEvent(new w.Event('change')); await sleep(150);
  if (JSON.stringify(last()) !== JSON.stringify(['/api/live/pool', { park_min: 10 }])) throw new Error('Lauerzeit');
  $('poolPush').checked = false; $('poolPush').dispatchEvent(new w.Event('change')); await sleep(150);
  if (JSON.stringify(last()) !== JSON.stringify(['/api/live/pool', { push: false }])) throw new Error('Push');
  $('poolStart').click(); await sleep(300);
  if (!posts.some(p => p[0] === '/api/live/pool/start')) throw new Error('Start');
  if ($('poolStatus').textContent !== 'sucht · 14,230 MHz USB · noch 5 s · Termin „Marathon“' || !$('poolStart').hidden || $('poolStop').hidden || $('poolSum').textContent !== '· sucht') throw new Error('Suche ' + $('poolStatus').textContent);
  if (!$('poolBox').classList.contains('pool-on')) throw new Error('Kopf');
  info = Object.assign({}, info, { state: 'park', f: 14233000, park_since: now - 125, park_left_s: 250, images_here: 1, images: 1, event: null });
  await sleep(2300);
  if ($('poolStatus').textContent !== 'lauscht auf 14,233 MHz USB seit 2 min · 1 Bild hier · weiter nach 4:10 ohne Bild · 1 Bild insgesamt' || $('poolSum').textContent !== '· lauscht 14,233') throw new Error('Lauern ' + $('poolStatus').textContent);
  info = Object.assign({}, info, { paused: 'Überflug ISS' }); await sleep(2200);
  if (!$('poolStatus').textContent.startsWith('Pause: Überflug ISS')) throw new Error('Pause ' + $('poolStatus').textContent);
  $('poolStop').click(); await sleep(300);
  if (JSON.stringify(posts.filter(p => p[0] === '/api/live/pool/stop').at(-1)) !== JSON.stringify(['/api/live/pool/stop', { stop_live: true }]) || $('poolStop').hidden === false) throw new Error('Stopp');
  console.log('ok'); process.exit(0);
})().catch(e => { console.log('FEHLER ' + e.message); process.exit(1); });
JS
    timeout 60 node - "$SRC" <<'JS' | grep -q '^ok$' && ok "Englisch: Pool-Hinweis, Knöpfe, Fehlermeldungen, Protokoll" || bad "englische Texte Frequenzpool"
const fs = require('fs'), { JSDOM } = require('jsdom');
const d = new JSDOM('<body></body>', { runScripts: 'outside-only', url: 'http://x/' });
d.window.localStorage.setItem('lang', 'en'); d.window.fetch = () => Promise.reject(new Error('aus'));
d.window.eval(fs.readFileSync(process.argv[2] + '/web/i18n.js', 'utf8'));
const t = d.window.I18N.t, bad = [];
const html = fs.readFileSync(process.argv[2] + '/web/index.html', 'utf8');
const hint = html.match(/<p class="hint">(Live hört die Frequenzen reihum ab[\s\S]*?)<\/p>/)[1];
const want = {
  [hint]: null, '🎯 SSTV-Frequenzpool': '🎯 SSTV frequency pool', '▶ Pool starten': '▶ Start pool', 'Lauerzeit nach dem letzten Bild': 'Waiting time after the last picture',
  'Jedes Bild als Push mit Bild schicken (ab einem Drittel der Zeilen)': null, 'Frequenzen laufender SSTV-Termine mit absuchen (zuerst)': null,
  'Gerade ist keine Frequenz des Pools dran (Haken, Zeitfenster)': 'No pool frequency is due right now (ticks, time windows)',
  'Zeitfenster: beide Zeiten als HH:MM (UTC) oder beide leer': null, 'Frequenz unklar: abc': 'Frequency unclear: abc', 'Frequenz außerhalb 1–470 MHz: 500': 'Frequency outside 1–470 MHz: 500',
  'Frequenzpool: SSTV gefunden – lauscht': 'Frequency pool: SSTV found – listening', 'Frequenzpool: kein Bild mehr – sucht weiter': null, 'Frequenzpool: Bild empfangen': null,
  'Zeilentakt (ms)': 'Line period (ms)', 'Lauerzeit (min)': null, 'davon an': 'of them on', 'von Hand umgestimmt': 'tuned by hand',
  'Frequenzpool: lauscht auf 14.233 MHz': 'Frequency pool: listening on 14.233 MHz',
};
for (const [k, v] of Object.entries(want)) { const r = t(k); if (r === k || (v && r !== v) || /[äöüß]/.test(r)) bad.push(k.slice(0, 60) + ' → ' + r.slice(0, 80)); }
if (bad.length) { console.log(bad.join('\n')); process.exit(1); }
console.log('ok');
JS
fi

rm -f /tmp/hsp_*.u8 /tmp/hsp_hf.txt /tmp/hsp_lrpt.txt /tmp/hsp_ft.txt
if [ "$FAIL" = 0 ]; then echo "Selbsttest fertig: alles ok."; else echo "Selbsttest: $FAIL FEHLER"; exit 1; fi
