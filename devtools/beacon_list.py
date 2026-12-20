#!/usr/bin/env python3
"""Bakenliste für Hesperos (share/beacons/iaru_r1.csv) aus der Bakendatenbank der IARU Region 1 bauen (1.8.243).

Quelle: https://github.com/IARU-R1-C5/beacons – „beacons.xls“ (neue Tabelle, noch klein) und
„historical_data/IARU-R1-official-beacons-as-of-2024.xls“ (vollständige Liste, Stand 2024). Die neue Tabelle gilt vor
der alten (gleiches Rufzeichen auf demselben Band). Übernommen werden nur Baken im Bereich des Sticks (24 MHz bis
1,766 GHz) und nur, was Hesperos braucht: Rufzeichen, Frequenz, Locator, Ort, Betriebsstatus, Tastart, Digitalbetrieb.
Keine Namen, keine Mail-Adressen der Betreuer.

Aufruf (auf dem Entwicklungsrechner, braucht xlrd):  python3 devtools/beacon_list.py <Ordner des Repositorys beacons>
"""
import csv
import math
import re
import sys
from pathlib import Path

import xlrd

LO, HI = 24_000, 1_766_000                     # kHz
OUT = Path(__file__).resolve().parent.parent / "share" / "beacons" / "iaru_r1.csv"
STATUS_NEW = {"operational": "O", "maintenance": "M", "proposed": "P", "unknown": "?", "non operational": "X"}
STATUS_OLD = {"O": "O", "M": "M", "P": "P", "X": "X", "T": "T", "U": "?", "QRT": "X", "OFF AIR": "X", "TEMP QRT": "T",
              "PLANNED": "P", "IN COORDINATION": "P", "UNDER CONSTRUCTION": "P", "IM BAU": "P", "N": "X"}
LOC_RE = re.compile(r"^([A-R]{2})([0-9]{2})([A-X]{2})?", re.I)
CALL_RE = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,4}[A-Z](/[A-Z0-9]{1,4})?$")


def fix_text(s):
    s = re.sub(r"[\r\n\\]+", " ", str(s or "")).strip()
    try:
        t = s.encode("cp1250").decode("utf-8")           # doppelt kodiert („BjĂ¸rnĂ¸ya“ → „Bjørnøya“)
        if t != s:
            s = t
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    s = re.sub(r"Â(?=\s|$)", "", s.replace("\xa0", " "))           # Reste geschützter Leerzeichen
    return re.sub(r"\s+", " ", s.replace(";", ",")).strip()[:40]


def loc_norm(s):
    m = LOC_RE.match(str(s or "").strip())
    if not m:
        return ""
    return m.group(1).upper() + m.group(2) + (m.group(3).lower() if m.group(3) else "")


def latlon_loc(lat, lon):
    lon, lat = float(lon) + 180, float(lat) + 90
    a = chr(65 + int(lon // 20)) + chr(65 + int(lat // 10))
    b = str(int(lon % 20 // 2)) + str(int(lat % 10))
    c = chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24))
    return a + b + c


def band_key(khz):
    return int(khz // 1000) if khz < 1000_000 else int(khz // 10_000)


def mgm_norm(s):
    s = fix_text(s).upper()
    return "" if s in ("", "N", "-", "NO", "NONE") else s[:16]


def rows_new(path):
    b = xlrd.open_workbook(str(path))
    sh = b.sheets()[0]
    hdr = [str(sh.cell_value(0, c)).strip().lower() for c in range(sh.ncols)]
    for r in range(1, sh.nrows):
        d = dict(zip(hdr, [sh.cell_value(r, c) for c in range(sh.ncols)]))
        try:
            khz = float(d.get("frequency") or 0)
        except ValueError:
            continue
        loc = loc_norm(d.get("locator"))
        if not loc and str(d.get("lat")).strip() and str(d.get("lon")).strip():
            try:
                loc = latlon_loc(float(d["lat"]), float(d["lon"]))
            except ValueError:
                loc = ""
        yield {"call": str(d.get("beacon") or "").strip().upper(), "khz": khz, "loc": loc, "qth": fix_text(d.get("location")),
               "status": STATUS_NEW.get(str(d.get("status") or "").strip().lower(), "?"),
               "keying": fix_text(d.get("keying"))[:12], "mgm": mgm_norm(d.get("mgm")), "src": "2026"}


def rows_old(path):
    b = xlrd.open_workbook(str(path))
    sh = b.sheets()[0]
    for r in range(1, sh.nrows):
        v = [sh.cell_value(r, c) for c in range(sh.ncols)]
        try:
            khz = float(v[1])
        except (ValueError, IndexError):
            continue
        st = re.sub(r"[\r\n\\]+", "", str(v[14])).strip().upper()
        yield {"call": str(v[0]).strip().upper(), "khz": khz, "loc": loc_norm(v[2]), "qth": fix_text(v[3]),
               "status": STATUS_OLD.get(st, "?"), "keying": fix_text(v[11])[:12], "mgm": mgm_norm(v[12]), "src": "2024"}


def main(repo):
    repo = Path(repo)
    seen, out = set(), []
    for src in (rows_new(repo / "beacons.xls"), rows_old(repo / "historical_data" / "IARU-R1-official-beacons-as-of-2024.xls")):
        for x in src:
            base = x["call"].split("/")[0]
            if not (LO <= x["khz"] <= HI) or not x["loc"] or not CALL_RE.match(x["call"]):
                continue
            key = (base, band_key(x["khz"]))
            if key in seen:
                continue
            seen.add(key)
            out.append(x)
    out.sort(key=lambda x: (x["khz"], x["call"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        fh.write("# Baken der IARU Region 1 im Bereich des Sticks (24 MHz bis 1,766 GHz) – Quelle: "
                 "github.com/IARU-R1-C5/beacons (beacons.xls und Liste Stand 2024); gebaut mit devtools/beacon_list.py\n")
        fh.write("# status: O = in Betrieb, M = Wartung, P = geplant, T = vorübergehend aus, X = außer Betrieb, ? = unbekannt\n")
        w = csv.writer(fh, delimiter=";", lineterminator="\n")
        w.writerow(["call", "khz", "loc", "qth", "status", "keying", "mgm", "src"])
        for x in out:
            khz = f"{x['khz']:.1f}".rstrip("0").rstrip(".")
            w.writerow([x["call"], khz, x["loc"], x["qth"], x["status"], x["keying"], x["mgm"], x["src"]])
    print(f"{len(out)} Baken → {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
