#!/usr/bin/env python3
"""FT8-Ansicht (Empfang → FT8, 1.8.294) – Schritt 1: nur Empfang.

Sie sitzt auf dem Live-Empfang: Live läuft in USB auf der FT8- bzw. FT4-Frequenz des Bandes, der Dekoder von Live
(live_decode) liefert je Takt die Meldungen, hier kommen Land, Entfernung, Stand gegen das Logbuch, der Wasserfall des
Tonbands 0–3000 Hz und die Uhr dazu. Die Meldungen bleiben im Arbeitsspeicher (die Stationen speichert Live wie bisher).

Ohne Zuhörer läuft Live sonst nach 90 s aus. Die FT8-Ansicht braucht keinen Ton: solange die Seite nachfragt und noch
KEEP_S danach (Handy gesperrt) geht es weiter."""
import base64
import collections
import os
import re
import sqlite3
import statistics
import threading
import time
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
KEEP_S = 900
RATE = 24000                                   # Ton von Live
WF_N, WF_HOP, WF_BINS, WF_MAX_HZ = 8192, 9600, 512, 3000
ROWS_MAX, SLOTS_MAX, WF_MAX = 600, 40, 150
FIRST_SLOTS = 12                               # beim Öffnen: so viele Takte auf einmal
# Band: Dialfrequenz FT8 und FT4 (Region 1, wie in WSJT-X voreingestellt)
BANDS = (("160m", 1_840_000, None), ("80m", 3_573_000, 3_575_000), ("60m", 5_357_000, None), ("40m", 7_074_000, 7_047_500),
         ("30m", 10_136_000, 10_140_000), ("20m", 14_074_000, 14_080_000), ("17m", 18_100_000, 18_104_000),
         ("15m", 21_074_000, 21_140_000), ("12m", 24_915_000, 24_919_000), ("10m", 28_074_000, 28_180_000),
         ("6m", 50_313_000, 50_318_000), ("2m", 144_174_000, 144_170_000), ("70cm", 432_174_000, None))
PROTOS = ("ft8", "ft4")


def dial(band, proto):
    for b, f8, f4 in BANDS:
        if b == band:
            f = f8 if proto == "ft8" else f4
            if f:
                return f
            raise ValueError(f"Auf {band} gibt es keine {proto.upper()}-Frequenz")
    raise ValueError("Band unbekannt")


def _tokens(text):
    return [t.strip("<>") for t in str(text).upper().split()]


def is_cq(text):
    return str(text).upper().startswith("CQ ")


def base_call(c):
    p = [x for x in str(c or "").upper().split("/") if x]
    return max(p, key=len) if p else ""


class View:
    def __init__(self, band, proto, my_call="", my_loc=""):
        self.band, self.proto = band, proto
        self.my_call, self.my_loc = base_call(my_call), str(my_loc or "").strip()
        self.sid = os.urandom(4).hex()
        self.lock = threading.Lock()
        self.rows = collections.deque(maxlen=ROWS_MAX)
        self.slots = collections.deque(maxlen=SLOTS_MAX)
        self.wf = collections.deque(maxlen=WF_MAX)
        self.seq = self.wf_seq = 0
        self.seen = self.started = time.time()
        self._buf, self._n = [], 0
        self._tail = np.zeros(0, np.float32)

    # ---------------- Wasserfall
    def audio(self, t_end, x):
        self._buf.append(x)
        self._n += len(x)
        if self._n < WF_HOP:
            return
        a = np.concatenate([self._tail] + self._buf)[-WF_N:]
        self._buf, self._n, self._tail = [], 0, a
        if len(a) < WF_N or time.time() - self.seen > 30:                # niemand schaut: nicht rechnen
            return
        P = np.abs(np.fft.rfft(a * np.hanning(WF_N))) ** 2
        k = int(WF_MAX_HZ * WF_N / RATE)
        p = 10 * np.log10(P[1:k + 1] + 1e-9)
        p = p[: k - k % WF_BINS].reshape(WF_BINS, -1).max(axis=1)
        lo = float(np.percentile(p, 30))
        row = np.clip((p - lo + 2) / 36 * 255, 0, 255).astype(np.uint8)
        with self.lock:
            self.wf_seq += 1
            self.wf.append((self.wf_seq, round(t_end, 2), base64.b64encode(row.tobytes()).decode()))

    # ---------------- Meldungen
    def _annotate(self, msgs):
        import stations as ST
        senders = {}
        for call, grid, _s, text, hz in ST.ft8_senders(msgs):
            senders[(text, hz)] = (call, grid)
        calls = sorted({c for c, _ in senders.values()})
        known = {}
        if calls:                                                     # Locator aus der Stationsliste, wenn keiner mitkam
            try:
                db = sqlite3.connect(f"file:{BASE / 'data' / 'scanner.db'}?mode=ro", uri=True, timeout=2)
                try:
                    known = dict(db.execute(f"SELECT call, grid FROM station WHERE grid IS NOT NULL AND call IN ({','.join('?' * len(calls))})", calls))
                finally:
                    db.close()
            except sqlite3.Error:
                known = {}
        cdb = idx = None
        try:
            import cty as CTY
            import wavelog as WL
            cdb = CTY.load()
            idx = WL.index() if cdb and WL.active() else None
        except Exception:
            idx = None
        out = []
        for m in msgs:
            call, grid = senders.get((m["text"], m["audio_hz"]), (None, None))
            r = {"snr": round(m["snr"]), "dt": round(m["dt"], 1), "hz": int(m["audio_hz"]), "text": m["text"], "call": call,
                 "cq": is_cq(m["text"]), "me": bool(self.my_call) and self.my_call in {base_call(t) for t in _tokens(m["text"])}}
            g = grid or known.get(call)
            if g:
                r["grid"] = g[:4]
                if self.my_loc:
                    r["km"], r["deg"] = ST.distance_bearing(g, self.my_loc)
            if call and cdb:
                try:
                    e = CTY.lookup(call, cdb)
                    if e:
                        r["land"], r["ent"] = e["name"], e["prefix"]
                    if idx is not None:
                        r["wl"] = WL.status(call, [self.band], idx, cdb)
                except Exception:
                    pass
            out.append(r)
        return out

    def add(self, T, msgs, second=False, took=None):
        """Meldungen eines Takts; second: Nachschlag vom zweiten Dekoder zum selben Takt."""
        rows = self._annotate(msgs)
        with self.lock:
            s = self.slots[-1] if self.slots and self.slots[-1]["t"] == T else None
            if s is None:
                s = {"t": T, "n": 0, "n2": None, "dts": []}
                self.slots.append(s)
            for r in rows:
                self.seq += 1
                self.rows.append(dict(r, seq=self.seq, t=T, x=second))
            if second:
                s["n2"] = len(rows)
            else:
                s["n"] = len(rows)
            s["dts"] += [r["dt"] for r in rows]
            if took is not None:
                s["took2" if second else "took"] = round(took, 2)
            self.seq += 1                                               # auch ein leerer Takt ist eine Neuigkeit

    def clock(self):
        """Uhr: im Netz abgeglichen? Und im Mittel der letzten Takte: wie weit liegen die anderen Stationen daneben?
        Liegen alle gleich daneben, geht die eigene Uhr falsch (oder der Ton kommt verspätet)."""
        try:
            import ntpsync
            sync = ntpsync.synced()
        except Exception:
            sync = None
        with self.lock:
            d = [x for s in list(self.slots)[-6:] for x in s["dts"]]
        med = round(statistics.median(d), 1) if len(d) >= 5 else None
        lim = 0.6 if self.proto == "ft8" else 0.4
        state = "bad" if (med is not None and abs(med) > 2 * lim) else "warn" if (sync is False or (med is not None and abs(med) > lim)) \
            else "ok" if (sync or med is not None) else None
        return {"synced": sync, "dt": med, "n": len(d), "state": state}

    def status(self, since=0, wf_since=0, sid=None):
        self.seen = time.time()
        full = sid != self.sid
        with self.lock:
            if full:
                t0 = list(self.slots)[-FIRST_SLOTS]["t"] if len(self.slots) >= FIRST_SLOTS else 0
                rows = [r for r in self.rows if r["t"] >= t0]
            else:
                rows = [r for r in self.rows if r["seq"] > since]
            wf = [w for w in self.wf if full or w[0] > wf_since]
            slots = [{k: v for k, v in s.items() if k != "dts"} for s in list(self.slots)[-FIRST_SLOTS:]]
            seq, wseq = self.seq, self.wf_seq
        import jt9dec
        return {"band": self.band, "proto": self.proto, "sid": self.sid, "full": full, "seq": seq, "wf_seq": wseq, "rows": rows,
                "wf": wf, "wf_hz": WF_MAX_HZ, "slots": slots, "clock": self.clock(), "jt9": jt9dec.state(), "me": self.my_call or None}
