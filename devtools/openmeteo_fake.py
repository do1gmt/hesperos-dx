#!/usr/bin/env python3
"""Nachgestelltes Open-Meteo für Selbsttest und Oberfläche: openmeteo_fake.py <Port> [Protokoll] [Fehlercode]
Nachts (18–6 Uhr UTC) liegt eine Inversion, morgens am stärksten; 1000 hPa liegt unter dem Boden und fehlt (null)."""
import json
import math
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

Z = {1000: 180, 975: 390, 950: 610, 925: 830, 900: 1060, 850: 1530, 800: 2020}


def answer(q, now=None):
    n = int(q["forecast_hours"][0]); t0 = int((now or time.time()) // 3600 * 3600); el = 240.0
    names = q["hourly"][0].split(","); h = {"time": [t0 + 3600 * i for i in range(n)]}
    h.update({k: [] for k in names})
    for t in h["time"]:
        hr = t % 86400 / 3600; inv = max(0.0, math.cos((hr - 3) / 9 * math.pi / 2)) if (hr >= 18 or hr <= 12) else 0.0
        if hr >= 18:
            inv = (hr - 18) / 12
        for k in names:
            if k == "temperature_2m": v = 9.0 - 3 * inv
            elif k == "relative_humidity_2m": v = 85 + 10 * inv
            elif k == "surface_pressure": v = 992.0
            else:
                kind, lv = k.rsplit("_", 1); lv = int(lv[:-3]); z = Z[lv]
                above = z > 500
                if lv == 1000 and "geopotential" not in kind: v = None
                elif kind == "geopotential_height": v = float(z)
                elif kind == "temperature": v = 9.0 - (z - el) * .0065 + (7 * inv if above else 0)
                else: v = 82 - (55 * inv if above else 0)
            h[k].append(None if v is None else round(v, 1))
    return {"latitude": float(q["latitude"][0]), "longitude": float(q["longitude"][0]), "elevation": el, "utc_offset_seconds": 0, "hourly": h}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        if len(sys.argv) > 2 and sys.argv[2]:
            with open(sys.argv[2], "a") as f:
                f.write(self.path + "\n")
        code = int(sys.argv[3]) if len(sys.argv) > 3 else 200
        d = answer(q) if code == 200 else {"error": True, "reason": "Daily API request limit exceeded. Please try again tomorrow."}
        b = json.dumps(d).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
