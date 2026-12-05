#!/usr/bin/env python3
"""Nachgestelltes Wavelog für Tests (Selbsttest, Oberfläche): api/version, api/station_info/<key>, api/get_contacts_adif
und eine kleine Länderdatei unter /cty.dat. Schlüssel: „testkey“. Aufruf: python3 devtools/wavelog_fake.py PORT

API v2 (1.8.97): /api/v2/token, /api/v2/station, /api/v2/qso?format=adif (since_id, per_page) mit Bearer-Schlüssel
„wl2_testtoken“ (Rechte qso:read, station:read; läuft in 5 Tagen ab), „wl2_noscope“ (nur qso:read) und
„wl2_expired“ (abgelaufen). PER_PAGE_MAX kann ein Test kleiner setzen, um das Seitenweise-Holen zu prüfen.

QSOs: Station 1 hat drei (DL, Kanaren, Sizilien), Station 2 eins (USA). fetchfromid liefert nur QSOs mit größerer
ID. Mit /add?station=1&call=XYZ&lotw=Y kommt ein weiteres dazu (für Abruf „nur neue“)."""
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "testkey"
V2 = {"wl2_testtoken": ["qso:read", "station:read", "lookup:read"], "wl2_noscope": ["qso:read"]}
PER_PAGE_MAX = 5000
QSOS = [
    {"id": 10, "station": 1, "call": "DL1ABC", "qso_date": "20261201", "time_on": "101500", "band": "20m", "mode": "FT8",
     "gridsquare": "JO31", "dxcc": "230", "country": "Federal Republic of Germany", "lotw_qsl_rcvd": "Y"},
    {"id": 11, "station": 1, "call": "EA8XYZ", "qso_date": "20261202", "time_on": "1130", "band": "15m", "mode": "SSB",
     "gridsquare": "IL18", "dxcc": "29", "country": "Canary Islands", "qsl_rcvd": "N"},
    {"id": 12, "station": 1, "call": "IT9ABC", "qso_date": "20261203", "time_on": "120000", "band": "40m", "mode": "CW",
     "dxcc": "248", "country": "Italy", "comment": "Grüße"},
    {"id": 20, "station": 2, "call": "W1AW", "qso_date": "20261204", "time_on": "000100", "band": "20m", "mode": "FT8",
     "dxcc": "291", "country": "United States of America", "lotw_qsl_rcvd": "Y"},
]


def adif(rows):
    out = "Hesperos test\n<ADIF_VER:5>3.1.4\n<EOH>\n"
    for r in rows:
        for k, v in r.items():
            if k in ("id", "station"):
                continue
            out += f"<{k.upper()}:{len(v.encode('utf-8'))}>{v} "
        out += "<EOR>\n"
    return out


def cty():
    ents = [("Fed. Rep. of Germany", 14, 28, "EU", 51.0, -10.0, -1.0, "DL", "DA,DB,DC,DD,DE,DF,DG,DH,DI,DJ,DK,DL,DM,DN,DO,DP,DQ,DR,=DL0TEST(15),=VER20261201"),
            ("Canary Islands", 33, 36, "AF", 28.32, 15.85, 0.0, "EA8", "AM8,AN8,EA8,EB8,EC8,ED8,EE8,EF8,EG8,EH8"),
            ("Spain", 14, 37, "EU", 40.37, 4.88, -1.0, "EA", "AM,AN,AO,EA,EB,EC,ED,EE,EF,EG,EH"),
            ("Italy", 15, 28, "EU", 42.82, -12.58, -1.0, "I", "I"),
            ("Sicily", 15, 28, "EU", 37.5, -14.0, -1.0, "*IT9", "IT9,IW9,IZ9"),
            ("United States", 5, 8, "NA", 37.53, 91.67, 5.0, "K", "AA,K,N,W")]
    for i in range(320):                                   # genug Gebiete für die Prüfung „echte Länderdatei“
        ents.append((f"Filler {i}", 1, 1, "OC", 0, 0, 0, f"Q{i:03d}", f"Q{i:03d}"))
    return "".join(f"{n}:{cq}:{itu}:{c}:{la}:{lo}:{u}:{p}:\n    {a};\n" for n, cq, itu, c, la, lo, u, p, a in ents)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _v2(self, u):
        auth = self.headers.get("Authorization") or ""
        tok = auth[7:] if auth.startswith("Bearer ") else ""
        if tok == "wl2_expired":
            return self._json({"error": {"code": "token_expired", "message": "Token expired", "details": {}}}, 401)
        if tok not in V2:
            return self._json({"error": {"code": "invalid_token", "message": "Invalid token", "details": {}}}, 401)
        res = u.path[len("/index.php/api/v2/"):]
        q = dict(urllib.parse.parse_qsl(u.query))
        meta = {"timestamp": "2026-12-05T20:00:00Z", "resource": res, "method": "GET"}
        if res == "token":
            import time as _t
            exp = _t.strftime("%Y-%m-%d %H:%M:%S", _t.gmtime(_t.time() + 5 * 86400))
            return self._json({"data": {"id": 1, "name": "hesperos", "owner": "DL0TST", "user_id": 1, "scopes": V2[tok],
                                        "expires_at": exp}, "meta": meta})
        need = {"station": "station:read", "qso": "qso:read"}.get(res)
        if not need:
            return self._json({"error": {"code": "not_found", "message": "not found", "details": {}}}, 404)
        if need not in V2[tok]:
            return self._json({"error": {"code": "insufficient_scope", "message": f"Token is missing the required scope: {need}", "details": {}}}, 403)
        if res == "station":
            return self._json({"data": [{"id": 1, "uuid": "a", "name": "Home", "callsign": "DL0TST", "gridsquare": "JO31", "active": True},
                                        {"id": 2, "uuid": "b", "name": "Portable", "callsign": "DL0TST/P", "gridsquare": "JO40", "active": False}],
                               "meta": meta})
        sids = {int(x) for x in str(q.get("station_id") or "1,2").split(",") if x.isdigit()}
        start, per = int(q.get("since_id") or 0), min(int(q.get("per_page") or 1000), PER_PAGE_MAX)
        rows = sorted((x for x in QSOS if x["station"] in sids and x["id"] > start), key=lambda x: x["id"])[:per]
        return self._json({"data": {"exported": len(rows), "lastfetchedid": max([x["id"] for x in rows], default=start),
                                    "adif": adif(rows) if rows else None}, "meta": meta})

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path.startswith("/index.php/api/v2/"):
            return self._v2(u)
        if u.path == "/cty.dat":
            b = cty().encode("latin-1")
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if u.path.startswith("/index.php/api/station_info/"):
            if u.path.rsplit("/", 1)[1] != KEY:
                return self._json({"status": "failed", "reason": "missing api key"}, 401)
            return self._json([{"station_id": "1", "station_profile_name": "Home", "station_callsign": "DL0TST",
                                "station_gridsquare": "JO31", "station_active": "1"},
                               {"station_id": "2", "station_profile_name": "Portable", "station_callsign": "DL0TST/P",
                                "station_gridsquare": "JO40", "station_active": "0"}])
        if u.path == "/add":
            q = dict(urllib.parse.parse_qsl(u.query))
            QSOS.append({"id": max(x["id"] for x in QSOS) + 1, "station": int(q.get("station", 1)), "call": q.get("call", "G4ABC"),
                         "qso_date": "20261205", "time_on": "090000", "band": "20m", "mode": "FT8",
                         **({"lotw_qsl_rcvd": q["lotw"]} if q.get("lotw") else {})})
            return self._json({"ok": True})
        if u.path == "/confirm":                           # Bestätigung kommt nachträglich (nur „alles neu“ sieht sie)
            q = dict(urllib.parse.parse_qsl(u.query))
            for x in QSOS:
                if x["call"] == q.get("call"):
                    x["qsl_rcvd"] = "Y"
            return self._json({"ok": True})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json({"status": "failed"}, 400)
        if d.get("key") != KEY:
            return self._json({"status": "failed", "reason": "missing or invalid api key"}, 401)
        if self.path == "/index.php/api/version":
            return self._json({"status": "ok", "version": "2.1"})
        if self.path == "/index.php/api/get_contacts_adif":
            sid, start = int(d.get("station_id") or 0), int(d.get("fetchfromid") or 0)
            rows = [x for x in QSOS if x["station"] == sid and x["id"] > start]
            return self._json({"exported_qsos": len(rows), "lastfetchedid": max([x["id"] for x in rows], default=start),
                               "message": "Export successful", "adif": adif(rows)})
        self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8099), H).serve_forever()
