#!/usr/bin/env python3
"""Begleiteter SSTV-Automatikbetrieb (1.8.231) – was ohne laufenden Empfang geht: Einstellung, Betriebsart der
Gegenstation, Pegel fürs Hineinhören, Logbuch als ADIF.

Ablauf (der Webserver führt ihn aus, webapp.auto_tick): vor jedem CQ 10 s hineinhören, CQ senden, 30 s auf eine
Antwort warten; kommt ein Bild, bestätigt der Funker im Dashboard Rufzeichen und RSV (90 s), dann geht die Antwortkarte
in der Betriebsart der Gegenstation raus, Hesperos wartet auf deren Karte (bis 2 Wiederholungen), sendet 73 und trägt
das QSO ein. Ohne Klick des Funkers hört der Watchdog nach 10 min auf zu senden (wie bei WSJT-X) – der Funker ist an
der Station (begleiteter Automatikbetrieb; Klasse E: kein Remote-Betrieb, ein unbesetzter Automatikbetrieb bräuchte ein
eigenes Rufzeichen)."""
import json
import math
import os
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
ADI = BASE / "data" / "sstv_qso.adi"
QSO_JSON = BASE / "data" / "sstv_qso.json"
CHOICES = {"cq_gap": (15, 30, 45, 60, 90), "watchdog": (5, 10, 15, 30), "confirm_s": (60, 90, 120, 180),
           "repeats": (0, 1, 2, 3)}
DEFAULTS = {"cq_gap": 30, "watchdog": 10, "confirm_s": 90, "repeats": 2}
LBT_S = 10                       # vor dem CQ hineinhören
CARD_WAIT_S = 150                # auf die Karte der Gegenstation warten (nach unserer Antwort)
BUSY_MARGIN_DB = 10              # so viel über dem ruhigen Pegel gilt die Frequenz als belegt
TX_MODES = {"martin1": "Martin 1", "robot36": "Robot 36", "scottie1": "Scottie 1", "pd120": "PD 120"}


def cfg(settings):
    a = (settings or {}).get("sstv_auto") or {}
    return {k: (a.get(k) if a.get(k) in CHOICES[k] else DEFAULTS[k]) for k in DEFAULTS}


def validate(data, old):
    c = cfg({"sstv_auto": old or {}})
    for k, ch in CHOICES.items():
        if k in data:
            try:
                v = int(data[k])
            except (TypeError, ValueError):
                v = None
            if v not in ch:
                raise ValueError(f"{LABELS[k]}: {', '.join(map(str, ch))}")
            c[k] = v
    return c


LABELS = {"cq_gap": "CQ-Pause (s)", "watchdog": "Watchdog (min)", "confirm_s": "Bestätigen binnen (s)",
          "repeats": "Wiederholungen"}


def mode_id(image_mode):
    """„Martin 1“, „Robot 36“, „Scottie 1“, „PD 120“/„PD120“ → Betriebsart zum Senden, sonst None."""
    k = re.sub(r"[^a-z0-9]", "", str(image_mode or "").lower())
    return {"martin1": "martin1", "robot36": "robot36", "scottie1": "scottie1", "pd120": "pd120"}.get(k)


def level_db(x):
    """Mittlerer Pegel (dBFS) eines Tonstücks (float, ±1)."""
    import numpy as np
    x = np.asarray(x, dtype=np.float64)
    if not len(x):
        return None
    return round(20 * math.log10(max(float(np.sqrt(np.mean(x * x))), 1e-6)), 1)


# ---------------- Logbuch (ADIF)
def _f(name, value):
    v = "".join(ch for ch in str(value) if 32 <= ord(ch) < 127)            # ADIF: nur ASCII
    return f"<{name}:{len(v)}>{v} " if v else ""


def adif_header(version=""):
    return ("Hesperos SSTV log\n" + _f("ADIF_VER", "3.1.4") + _f("PROGRAMID", "Hesperos")
            + _f("PROGRAMVERSION", version) + _f("CREATED_TIMESTAMP", time.strftime("%Y%m%d %H%M%S", time.gmtime())) + "<EOH>\n")


def adif_record(q):
    on, off = time.gmtime(q["t_on"]), time.gmtime(q["t_off"])
    return ("".join([_f("CALL", q["call"]), _f("QSO_DATE", time.strftime("%Y%m%d", on)), _f("TIME_ON", time.strftime("%H%M%S", on)),
                     _f("QSO_DATE_OFF", time.strftime("%Y%m%d", off)), _f("TIME_OFF", time.strftime("%H%M%S", off)),
                     _f("BAND", q.get("band") or ""), _f("FREQ", f"{q['freq_hz'] / 1e6:.6f}"), _f("MODE", "SSTV"),
                     _f("RST_SENT", q.get("rsv") or ""), _f("STATION_CALLSIGN", q.get("mycall") or ""),
                     _f("MY_GRIDSQUARE", q.get("my_loc") or ""), _f("COMMENT", q.get("comment") or "")]) + "<EOR>\n")


def append_qso(q, version=""):
    """QSO ins ADIF und in die Liste fürs Dashboard (die letzten 500)."""
    ADI.parent.mkdir(parents=True, exist_ok=True)
    new = not ADI.exists()
    with open(ADI, "a", encoding="ascii") as fh:
        if new:
            fh.write(adif_header(version))
        fh.write(adif_record(q))
    lst = qso_list(500)
    lst.insert(0, {k: q.get(k) for k in ("call", "t_on", "t_off", "band", "freq_hz", "rsv", "mode", "fsk")})
    tmp = QSO_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(lst[:500], ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, QSO_JSON)


def qso_list(n=20):
    try:
        d = json.loads(QSO_JSON.read_text(encoding="utf-8"))
        return d[:n] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []
