#!/usr/bin/env python3
"""
Systemwerte für den Reiter „System“ – nur aus /proc und /sys gelesen, ohne Zusatzpakete.

  * live():    Prozessor (gesamt, je Kern, Takt), Arbeitsspeicher und Swap, Temperatur, Last,
               was Hesperos DX gerade tut, eigene Prozesse mit RAM/CPU, Netzwerk. Für die 5-s-Anzeige:
               startet keine Prozesse (anders als housekeeping.system_status, die bleibt bei 60 s).
  * Sampler:   läuft im Scheduler (Schleife alle 10 s) und schreibt einmal pro Minute eine Zeile nach
               data/sysmon.db: CPU-Mittel und -Spitze, freier Arbeitsspeicher, Swap, Temperatur,
               Drosselung, Tätigkeit (Leerlauf/Scan/Live/Überflug). Aufbewahrt werden 7 Tage.
  * history(): Verlauf für die Kurven, auf höchstens ~720 Punkte zusammengefasst.

Eigene Datenbankdatei, damit die minütliche Zeile nie mit den Schreibzugriffen eines Scans auf
scanner.db um die Sperre konkurriert.
"""
import os
import platform
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DB = BASE / "data" / "sysmon.db"
SCAN_LOCK = BASE / "data" / "scan.lock"
LIVE_LOCK = BASE / "data" / "live.lock"
SAT_PID = BASE / "data" / "sat_pass.pid"
KEEP_S = 7 * 86400
DAILY_KEEP_S = 2 * 365 * 86400   # Schreiblast je Tag (1.8.192)
FLUSH_S = 600                   # Messpunkte im RAM sammeln, alle 10 min gesammelt in die Datenbank (schont die Karte)
COLS = ("t", "cpu", "cpu_peak", "mem_avail", "swap", "temp", "throttled", "act", "top_name", "top_mb", "wr_mb",
        "wifi_dbm", "wr_by")


def _pending_file():
    import rundir
    return rundir.path("sysmon_pending.jsonl")


def _pending():
    """Noch nicht in die Datenbank geschriebene Messpunkte (RAM) – für den Verlauf im Dashboard mitgelesen."""
    import json
    out = []
    try:
        with open(_pending_file(), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(tuple(json.loads(line)))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def flush(db=None, now=None):
    """Gesammelte Messpunkte in die Datenbank (eine Schreibrunde statt einer je Minute)."""
    rows = _pending()
    if not rows:
        return 0
    own = db is None
    db = db or _db()
    try:
        good = [r for r in rows if len(r) == len(COLS)]
        have = {t for (t,) in db.execute("SELECT t FROM samples WHERE t >= ?", (min((r[0] for r in good), default=0),))}
        db.executemany("INSERT OR REPLACE INTO samples (" + ", ".join(COLS) + ") VALUES (" + ",".join("?" * len(COLS)) + ")", good)
        per_day = {}                                                    # je Tag dazuzählen (schon gespeicherte nicht doppelt)
        iw = COLS.index("wr_mb")
        for r in good:
            if r[0] not in have and r[iw] is not None:
                d = time.strftime("%Y-%m-%d", time.localtime(r[0]))
                per_day[d] = per_day.get(d, 0.0) + float(r[iw])
        db.executemany("INSERT INTO daily (day, wr_mb) VALUES (?, ?) ON CONFLICT(day) DO UPDATE SET wr_mb = wr_mb + excluded.wr_mb",
                       list(per_day.items()))
        db.execute("DELETE FROM samples WHERE t < ?", (int((now or time.time()) - KEEP_S),))
        db.execute("DELETE FROM daily WHERE day < ?", (time.strftime("%Y-%m-%d", time.localtime((now or time.time()) - DAILY_KEEP_S)),))
        db.commit()
    finally:
        if own:
            db.close()
    try:
        _pending_file().unlink()
    except OSError:
        pass
    return len(rows)
ACT = {0: "idle", 1: "scan", 2: "live", 3: "sat"}
CLK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
# Hilfsprogramme, die Hesperos DX startet (Prozessname = erstes Wort der Befehlszeile)
HELPERS = {"rtl_sdr", "rtl_fm", "rtl_power", "rtl_tcp", "rtl_433", "arecord", "aplay", "sox", "multimon-ng",
           "jt9", "wsprd", "ffmpeg", "csdr", "satdump", "direwolf", "redsea", "pmsdr-control", "pmsdr_ctl"}
LABELS = {"webapp.py": "Weboberfläche", "scheduler.py": "Zeitplaner", "scanner.py": "Scan", "run_cycle.sh": "Scan-Ablauf",
          "sat_pass.py": "Überflug", "live.py": "Live", "sstv_watch.py": "SSTV-Wache", "ft8_watch.py": "FT8-Wache",
          "channel_watch.py": "Kanalwache", "notify.py": "Benachrichtigung", "pskreporter.py": "PSK Reporter"}


# ---------------------------------------------------------------- Einzelwerte
def _read(path):
    try:
        return Path(path).read_text().strip()
    except Exception:
        return None


def cpu_times():
    """[(busy, total)] – Index 0 gesamt, danach je Kern."""
    out = []
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            if not line.startswith("cpu"):
                break
            v = [int(x) for x in line.split()[1:]]
            idle = v[3] + (v[4] if len(v) > 4 else 0)                 # idle + iowait
            total = sum(v[:8])                                          # guest steckt schon in user
            out.append((total - idle, total))
    except Exception:
        pass
    return out


def cpu_usage(prev, cur):
    """Prozent je Eintrag aus zwei cpu_times()-Messungen."""
    res = []
    for (b0, t0), (b1, t1) in zip(prev, cur):
        dt = t1 - t0
        res.append(round(100.0 * (b1 - b0) / dt, 1) if dt > 0 else 0.0)
    return res


def cpu_freq():
    cur, mx = [], []
    for d in sorted(Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq")):
        c, m = _read(d / "scaling_cur_freq"), _read(d / "cpuinfo_max_freq")
        if c and c.isdigit():
            cur.append(int(c) // 1000)
        if m and m.isdigit():
            mx.append(int(m) // 1000)
    return (max(cur) if cur else None), (max(mx) if mx else None)


def meminfo():
    """MB: total, used (Programme), cache, free, available, swap_total, swap_used."""
    m = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            m[k] = int(v.split()[0]) * 1024
    except Exception:
        return None
    mb = lambda x: round(x / 1048576)
    cache = m.get("Buffers", 0) + m.get("Cached", 0) + m.get("SReclaimable", 0) - m.get("Shmem", 0)
    used = m["MemTotal"] - m.get("MemFree", 0) - cache
    return {"total": mb(m["MemTotal"]), "used": mb(max(0, used)), "cache": mb(max(0, cache)), "free": mb(m.get("MemFree", 0)),
            "available": mb(m.get("MemAvailable", m.get("MemFree", 0))),
            "swap_total": mb(m.get("SwapTotal", 0)), "swap_used": mb(m.get("SwapTotal", 0) - m.get("SwapFree", 0))}


def cpu_temp():
    t = _read("/sys/class/thermal/thermal_zone0/temp")
    return round(int(t) / 1000, 1) if t and t.lstrip("-").isdigit() else None


def throttled_now():
    """True/False aus vcgencmd (nur Pi), None wenn nicht abfragbar. Startet einen Prozess – nur minütlich."""
    if not shutil.which("vcgencmd"):
        return None
    try:
        r = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=3)
        return bool(int(r.stdout.strip().split("=")[1], 16) & 0xF)
    except Exception:
        return None


def _lock_held(path):
    """Hält irgendein Prozess eine flock-Sperre auf path? Aus /proc/locks gelesen, ohne die Sperre selbst
    anzufassen – ein kurzes Probe-flock könnte sonst genau den Start eines Scans (flock -n) vereiteln."""
    try:
        ino = os.stat(path).st_ino
    except OSError:
        return False
    try:
        for line in Path("/proc/locks").read_text().splitlines():
            p = line.split()
            if len(p) > 5 and p[1] == "FLOCK" and p[5].rsplit(":", 1)[-1] == str(ino):
                return True
    except Exception:
        pass
    return False


def _alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(") ", 1)[1][0] not in "ZX"
    except Exception:
        return False


def activity():
    """3 Überflug, 2 Live, 1 Scan, 0 Leerlauf (die Satellitenaufnahme hält dieselbe Sperre wie der Scan)."""
    try:
        if _alive(int(SAT_PID.read_text())):
            return 3
    except Exception:
        pass
    try:
        if LIVE_LOCK.exists() and time.time() - LIVE_LOCK.stat().st_mtime < 120:
            return 2
    except OSError:
        pass
    return 1 if _lock_held(SCAN_LOCK) else 0


_OTHER_TOP = [None, 0.0]       # größter fremder Prozess beim letzten _proc_list(): [Name, MB]


def _proc_list():
    """{pid: (name, label, rss_mb, jiffies, swap_mb)} für Hesperos-Prozesse, dazu RSS aller übrigen in MB.
    swap_mb (1.8.198): der ausgelagerte Teil – ohne ihn sah der Webserver mit 300 MB harmlos aus, war aber 1,1 GB groß."""
    import memtune
    own, other = {}, 0
    _OTHER_TOP[0], _OTHER_TOP[1] = None, 0.0
    base = str(BASE)
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            raw = Path(f"/proc/{d}/cmdline").read_bytes()
            if not raw:
                continue                                                # Kernel-Thread
            args = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
            st = Path(f"/proc/{d}/stat").read_text()
            f = st.rsplit(") ", 1)[1].split()
            jiff = int(f[11]) + int(f[12])
            rss = int(Path(f"/proc/{d}/statm").read_text().split()[1]) * PAGE / 1048576
        except Exception:
            continue
        exe = os.path.basename(args[0])
        if exe == "flock":                                              # Wrapper, winzig – das Kind zählt
            continue
        # eigenes Skript: ein Argument (ohne Leerzeichen, also kein „bash -c '…'“) ist eine .py/.sh-Datei
        # im Hesperos-Verzeichnis, absolut oder relativ zum Arbeitsverzeichnis des Prozesses
        script = None
        for a in args[:3]:
            if a.endswith((".py", ".sh")) and not any(c.isspace() for c in a):
                try:
                    full = a if a.startswith("/") else os.path.join(os.readlink(f"/proc/{d}/cwd"), a)
                except OSError:
                    continue
                if os.path.normpath(full).startswith(base + "/"):
                    script = os.path.basename(a)
                    break
        mine = exe in HELPERS or script is not None
        if mine:
            name = script or exe
            label = LABELS.get(name) or ("Auswertung" if name.startswith(("analyze_", "decode_")) else "")
            own[int(d)] = (name, label, rss, jiff, memtune.usage(d)[1])
        else:
            other += rss
            if rss > _OTHER_TOP[1]:
                _OTHER_TOP[0], _OTHER_TOP[1] = exe, rss
    return own, round(other)


def top_process():
    """Größter Prozess gerade (Name, MB) – Hesperos-Skripte mit Skriptnamen, andere mit Programmnamen."""
    own, _ = _proc_list()
    best = max(own.values(), key=lambda v: v[2], default=None)
    cands = [(best[0], best[2])] if best else []
    if _OTHER_TOP[0]:
        cands.append((_OTHER_TOP[0], _OTHER_TOP[1]))
    return max(cands, key=lambda c: c[1], default=(None, 0.0))


def network():
    """Eigene IP (Weg ins Netz, ohne ein Paket zu senden), WLAN-Pegel falls vorhanden."""
    ip = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))                                     # TEST-NET, verbindungslos
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    wlan = None
    d = wifi_dbm(full=True)
    if d:
        wlan = d
    w = None if wlan else _read("/proc/net/wireless")
    if w:
        for line in w.splitlines()[2:]:
            p = line.split()
            if len(p) >= 4:
                try:
                    wlan = {"iface": p[0].rstrip(":"), "dbm": int(float(p[3].rstrip(".")))}
                except ValueError:
                    pass
                break
    return {"ip": ip, "hostname": socket.gethostname(), "wlan": wlan, **net_details()}


_NETD = {"t": 0.0, "d": {}}


def net_details():
    """Schnittstellen (MAC, IPv4, Kabel-Geschwindigkeit), WLAN (Netz, Frequenz/Band, Kanal, Datenrate), Router und
    Namensserver – für System → Raspberry Pi. Höchstens alle 30 s neu gelesen (iw ist ein eigener Prozess)."""
    if time.time() - _NETD["t"] < 30:
        return _NETD["d"]
    ifs = []
    try:
        names = sorted(n for n in os.listdir("/sys/class/net") if n.startswith(("eth", "en", "wl", "usb")))
    except OSError:
        names = []
    addrs = {}
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            p = line.split()
            if len(p) > 3:
                addrs.setdefault(p[1], []).append(p[3])
    except Exception:
        pass
    for n in names:
        base = f"/sys/class/net/{n}"
        # keine MAC-Adressen (auch nicht die des Routers) – sie gehören nicht aufs Dashboard (1.8.136)
        d = {"name": n,
             "up": (_read(f"{base}/operstate") or "").strip() == "up", "ipv4": addrs.get(n, []),
             "wifi": os.path.isdir(f"{base}/wireless")}
        if not d["wifi"]:
            sp = (_read(f"{base}/speed") or "").strip()
            d["speed_mbit"] = int(sp) if sp.lstrip("-").isdigit() and int(sp) > 0 else None
        else:
            try:
                out = subprocess.run(["iw", "dev", n, "link"], capture_output=True, text=True, timeout=5).stdout
                g = lambda rx: (re.search(rx, out) or [None, None])[1]
                fr = g(r"freq: (\d+(?:\.\d+)?)")
                d.update(ssid=g(r"SSID: (.+)"), freq_mhz=round(float(fr)) if fr else None,
                         tx=g(r"tx bitrate: ([\d.]+ MBit/s)"), rx=g(r"rx bitrate: ([\d.]+ MBit/s)"),
                         signal_dbm=int(g(r"signal: (-?\d+)")) if g(r"signal: (-?\d+)") else None)
                f = d.get("freq_mhz")
                if f:
                    d["band"] = "2,4 GHz" if f < 3000 else "5 GHz" if f < 5950 else "6 GHz"
                    d["channel"] = (f - 2407) // 5 if 2412 <= f <= 2472 else 14 if f == 2484 else (f - 5000) // 5 if f < 5950 else (f - 5950) // 5
            except Exception:
                pass
        ifs.append(d)
    gw = None
    try:
        for line in (_read("/proc/net/route") or "").splitlines()[1:]:
            p = line.split()
            if len(p) > 2 and p[1] == "00000000":
                gw = socket.inet_ntoa(int(p[2], 16).to_bytes(4, "little"))
                break
    except Exception:
        pass
    dns = re.findall(r"^nameserver\s+(\S+)", _read("/etc/resolv.conf") or "", re.M)
    _NETD.update(t=time.time(), d={"ifaces": ifs, "gateway": gw, "dns": dns[:3]})
    return _NETD["d"]


_STATIC = {}


def pi_info():
    """Modell, Betriebssystem, Kernel, Python – ändert sich nicht, einmal gelesen."""
    if not _STATIC:
        model = _read("/proc/device-tree/model")
        osr = _read("/etc/os-release") or ""
        m = re.search(r'^PRETTY_NAME="?([^"\n]+)', osr, re.M)
        _STATIC.update(model=(model or "").rstrip("\0") or platform.machine(), os=m.group(1) if m else platform.system(),
                       kernel=platform.release(), python=platform.python_version(), cores=os.cpu_count())
    return dict(_STATIC)


# ---------------------------------------------------------------- Live-Anzeige (Webserver)
_live = {"t": 0.0, "cpu": None, "procs": {}}
_live_lock = threading.Lock()


def live():
    with _live_lock:
        now, cur = time.time(), cpu_times()
        if not _live["cpu"] or now - _live["t"] > 30:                   # erste Abfrage: kurz messen
            _live.update(t=now, cpu=cur, procs={p: v[3] for p, v in _proc_list()[0].items()})
            time.sleep(0.4)
            now, cur = time.time(), cpu_times()
        usage = cpu_usage(_live["cpu"], cur)
        own, other = _proc_list()
        dt = max(0.1, now - _live["t"])
        ncpu = max(1, len(cur) - 1)
        procs = []
        for pid, (name, label, rss, jiff, swap) in own.items():
            prev = _live["procs"].get(pid)
            cpu = None if prev is None else round(100.0 * (jiff - prev) / CLK / dt / ncpu, 1)
            procs.append({"pid": pid, "name": name, "label": label, "rss_mb": round(rss, 1), "swap_mb": round(swap, 1), "cpu": cpu})
        procs.sort(key=lambda p: -p["rss_mb"])
        _live.update(t=now, cpu=cur, procs={p: v[3] for p, v in own.items()})
    fcur, fmax = cpu_freq()
    try:
        load = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        load = None
    up = _read("/proc/uptime")
    sw = swap_info()
    mem = meminfo() or {}
    if sw:                                                             # zram: komprimiert im RAM, nicht auf der Karte
        mem["swap_zram_only"] = all(x["zram"] for x in sw)
    return {"t": now, "cpu": {"total": usage[0] if usage else None, "cores": usage[1:], "freq_mhz": fcur, "freq_max_mhz": fmax},
            "load": load, "temp_c": cpu_temp(), "mem": mem, "activity": ACT[activity()],
            "procs": procs, "other_rss_mb": other, "net": network(), "pi": pi_info(),
            "uptime_h": round(float(up.split()[0]) / 3600, 1) if up else None, "time_sync": time_sync()}


_ts_cache = {"t": 0.0, "v": None}


def time_sync():
    """Uhr synchron (NTP)? Höchstens alle 15 s gefragt – die Status-Karte zieht damit nach, sobald sich das ändert
    (1.8.76: vorher blieb „nein“ bis zum nächsten Minutentakt stehen)."""
    if time.time() - _ts_cache["t"] < 15:
        return _ts_cache["v"]
    v = None
    try:                                                  # direkt beim Kernel statt timedatectl (1.8.167)
        import ntpsync
        v = ntpsync.synced()
    except Exception:
        pass
    _ts_cache.update(t=time.time(), v=v)
    return v


# ---------------------------------------------------------------- Speicherkarte / Schreiblast
def root_disk():
    """Gerät, auf dem / liegt (z. B. mmcblk0 = SD-Karte, sda = USB-SSD) – über /sys, ohne Zusatzpakete."""
    try:
        st = os.stat("/")
        path = os.path.realpath(f"/sys/dev/block/{os.major(st.st_dev)}:{os.minor(st.st_dev)}")
        part, parent = os.path.basename(path), os.path.basename(os.path.dirname(path))
        return parent if os.path.exists(f"/sys/block/{parent}") else part
    except Exception:
        return None


def disk_written_mb(disk):
    """Seit dem Start auf das Gerät geschriebene MB (/proc/diskstats, Feld „Sektoren geschrieben“)."""
    if not disk:
        return None
    try:
        for line in Path("/proc/diskstats").read_text().splitlines():
            f = line.split()
            if len(f) > 9 and f[2] == disk:
                return int(f[9]) * 512 / 1048576
    except Exception:
        pass
    return None


def swap_info():
    """[{name, type, size_mb, used_mb, zram}] aus /proc/swaps."""
    out = []
    try:
        for line in Path("/proc/swaps").read_text().splitlines()[1:]:
            f = line.split()
            if len(f) >= 4:
                out.append({"name": f[0], "type": f[1], "size_mb": round(int(f[2]) / 1024),
                            "used_mb": round(int(f[3]) / 1024), "zram": "/zram" in f[0]})
    except Exception:
        pass
    return out


def storage_info(now=None):
    """Systemlaufwerk, Swap-Arten und Schreiblast (24 h / 7 Tage aus dem Verlauf)."""
    disk = root_disk()
    kind = ("SD-Karte" if disk and disk.startswith("mmcblk") else "NVMe-SSD" if disk and disk.startswith("nvme")
            else "USB-Laufwerk" if disk and disk.startswith("sd") else "unbekannt")
    now = now or time.time()
    w24 = w7 = None
    by = {}
    if DB.exists():
        db = _db()
        try:
            w24 = db.execute("SELECT SUM(wr_mb) FROM samples WHERE t >= ?", (int(now - 86400),)).fetchone()[0]
            w7 = db.execute("SELECT SUM(wr_mb), MIN(t) FROM samples WHERE t >= ? AND wr_mb IS NOT NULL",
                            (int(now - 7 * 86400),)).fetchone()
            by = {}
            for (txt,) in db.execute("SELECT wr_by FROM samples WHERE t >= ? AND wr_by IS NOT NULL", (int(now - 86400),)):
                for part in txt.split(", "):
                    n, _, v = part.rpartition(" ")
                    try:
                        by[n] = by.get(n, 0.0) + float(v)
                    except ValueError:
                        pass
        finally:
            db.close()
    life = {}
    if DB.exists():
        db = _db()
        try:
            r = db.execute("SELECT SUM(wr_mb), MIN(day), COUNT(*) FROM daily").fetchone()
            life = {"total_mb": round(r[0]) if r[0] is not None else None, "since": r[1], "days": r[2],
                    "last30": [[d, round(v or 0)] for d, v in db.execute("SELECT day, wr_mb FROM daily ORDER BY day DESC LIMIT 30")][::-1]}
        finally:
            db.close()
    sw = swap_info()
    return {"disk": disk, "kind": kind, "swap": sw, "card": card_info(disk), "life": life,
            "swap_on_disk": any(not s["zram"] for s in sw),
            "written_24h_mb": round(w24) if w24 is not None else None,
            "written_7d_mb": round(w7[0]) if w7 and w7[0] is not None else None,
            "written_since": w7[1] if w7 else None,
            # wer am meisten geschrieben hat (eigene Programme, 24 h) – der Rest ist System, Protokoll, Dateisystem
            "writers_24h": [[k, round(v)] for k, v in sorted(by.items(), key=lambda x: -x[1])[:3]]}


def card_info(disk=None):
    """Speicherkarte (1.8.192): Name, Hersteller-Nr., Herstellungsdatum, Größe aus /sys – ohne root. Verschleiß nur,
    wenn die Karte ihn meldet (eMMC: life_time, pre_eol_info; normale SD-Karten melden ihn nicht). Dazu die Fehler,
    die das Dateisystem (ext4) seit dem Anlegen gezählt hat."""
    disk = disk or root_disk()
    out = {}
    if not disk or not disk.startswith("mmcblk"):
        return out
    dev = Path("/sys/block") / disk / "device"
    for k in ("name", "manfid", "oemid", "date", "type"):
        v = _read(dev / k)
        if v:
            out[k] = v.strip()
    try:
        out["size_gb"] = round(int(_read(Path("/sys/block") / disk / "size") or 0) * 512 / 1e9, 1)
    except ValueError:
        pass
    lt = _read(dev / "life_time")                                 # eMMC: zwei Werte 0x01–0x0B (je 10 % verbraucht)
    if lt:
        try:
            a, b_ = (int(x, 16) for x in lt.split()[:2])
            out["life_pct"] = min(100, max(a, b_) * 10)
        except ValueError:
            pass
    pe = _read(dev / "pre_eol_info")                              # eMMC: 1 normal, 2 Warnung, 3 dringend
    if pe:
        try:
            out["pre_eol"] = int(pe.strip(), 16)
        except ValueError:
            pass
    out["fs_errors"] = fs_errors()
    return out


def fs_errors():
    """Fehlerzähler des ext4-Dateisystems unter / (/sys/fs/ext4/<Partition>/errors_count) oder None."""
    try:
        st = os.stat("/")
        part = os.path.basename(os.path.realpath(f"/sys/dev/block/{os.major(st.st_dev)}:{os.minor(st.st_dev)}"))
        v = _read(Path("/sys/fs/ext4") / part / "errors_count")
        return int(v) if v is not None and v.strip().isdigit() else None
    except Exception:
        return None


def wifi_dbm(full=False):
    """Empfangsstärke des WLANs in dBm (aus /proc/net/wireless) oder None – nur wenn verbunden."""
    w = _read("/proc/net/wireless")
    for line in (w or "").splitlines()[2:]:
        p = line.split()
        if len(p) >= 4:
            try:
                v = int(float(p[3].rstrip(".")))
            except ValueError:
                return None
            if v == 0 or v < -110:
                return None
            return {"iface": p[0].rstrip(":"), "dbm": v} if full else v
    return None


# ---------------------------------------------------------------- Verlauf
def _db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=5)
    db.execute("CREATE TABLE IF NOT EXISTS samples (t INTEGER PRIMARY KEY, cpu REAL, cpu_peak REAL, mem_avail INTEGER, "
               "swap INTEGER, temp REAL, throttled INTEGER, act INTEGER)")
    cols = {r[1] for r in db.execute("PRAGMA table_info(samples)")}
    if "top_name" not in cols:                                          # ab 1.7.15: größter Prozess je Minute
        db.execute("ALTER TABLE samples ADD COLUMN top_name TEXT")
        db.execute("ALTER TABLE samples ADD COLUMN top_mb INTEGER")
    if "wr_mb" not in cols:                                             # ab 1.7.20: auf das Systemlaufwerk geschrieben
        db.execute("ALTER TABLE samples ADD COLUMN wr_mb REAL")
    if "wifi_dbm" not in cols:                                          # ab 1.7.93: WLAN-Empfangsstärke
        db.execute("ALTER TABLE samples ADD COLUMN wifi_dbm INTEGER")
    if "wr_by" not in cols:                                             # ab 1.8.02: wer hat geschrieben
        db.execute("ALTER TABLE samples ADD COLUMN wr_by TEXT")
    # ab 1.8.192: geschrieben je Tag, zwei Jahre lang (eine Zeile je Tag) – für die Summe über die Lebenszeit der Karte
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='daily'").fetchone():
        db.execute("CREATE TABLE daily (day TEXT PRIMARY KEY, wr_mb REAL)")
        db.execute("""INSERT INTO daily (day, wr_mb) SELECT date(t, 'unixepoch', 'localtime'), SUM(wr_mb) FROM samples
                      WHERE wr_mb IS NOT NULL GROUP BY 1""")                # was die 7 Tage Verlauf schon wissen
        db.commit()
    return db


def _short(cmd):
    """„/usr/bin/python3 /home/x/HesperosDX/bin/scanner.py --x“ -> „scanner.py“, „rtl_sdr -f …“ -> „rtl_sdr“."""
    parts = cmd.split(b"\0")
    for a in parts[1:3]:
        if a.endswith(b".py"):
            return os.path.basename(a).decode(errors="replace")
    return os.path.basename(parts[0]).decode(errors="replace")[:24] or "?"


def own_writes():
    """{pid: (Kurzname, write_bytes, ppid)} der eigenen Prozesse (fremde sind ohne root nicht lesbar)."""
    out, uid = {}, os.getuid()
    for d in os.scandir("/proc"):
        if not d.name.isdigit():
            continue
        try:
            if d.stat().st_uid != uid:
                continue
            with open(f"/proc/{d.name}/io", "rb") as f:
                wb = int(next(x for x in f.read().splitlines() if x.startswith(b"write_bytes")).split()[1])
            with open(f"/proc/{d.name}/cmdline", "rb") as f:
                cmd = f.read()
            with open(f"/proc/{d.name}/stat", "rb") as f:
                ppid = f.read().rsplit(b")", 1)[1].split()[1].decode()
            if cmd:
                out[d.name] = (_short(cmd), wb, ppid)
        except (OSError, StopIteration, ValueError):
            continue
    return out


class Sampler:
    """Im Scheduler bei jedem Schleifendurchlauf tick() aufrufen (alle ~10 s); schreibt einmal pro Minute."""

    def __init__(self, period=60):
        self.period = period
        self.disk = root_disk()
        self.wr0 = disk_written_mb(self.disk)
        self.reset(time.time())
        self.pruned = 0.0

    def _written(self):
        """In dieser Minute auf das Systemlaufwerk geschriebene MB (Zähler läuft seit dem Start)."""
        cur = disk_written_mb(self.disk)
        if cur is None:
            return None
        prev, self.wr0 = self.wr0, cur
        if prev is None:
            return None
        return round(cur - prev if cur >= prev else cur, 2)          # kleiner: Neustart, Zähler von vorn

    def wby_add(self, prev, w):
        """Zuwachs je Programm. Linux rechnet einem Prozess, sobald ein Kindprozess endet, dessen ganze Schreibmenge
        noch einmal zu (Planer → run_cycle.sh → Scanner): so stand derselbe Scan dreimal im Verlauf. Deshalb vom
        Zuwachs des Elternprozesses abziehen, was seine beendeten Kinder schon gezählt hatten; der Rest – was ein
        Kind in seinen letzten Sekunden noch schrieb – zählt beim Kind (1.8.143)."""
        gone = {pid: v for pid, v in prev.items() if pid not in w or w[pid][0] != v[0]}
        for pid, v in w.items():
            name, wb = v[0], v[1]
            if pid not in prev or prev[pid][0] != name:
                continue
            d = wb - prev[pid][1]
            kids = [g for g in gone.values() if len(g) > 2 and g[2] == pid]
            if kids:
                d -= sum(g[1] for g in kids)
                if d > 0 and len(kids) == 1:                           # Rest gehört zum beendeten Kind
                    self.wby[kids[0][0]] = self.wby.get(kids[0][0], 0) + d
                    continue
            if d > 0:
                self.wby[name] = self.wby.get(name, 0) + d

    def reset(self, now):
        self.t0, self.cpu0 = now, cpu_times()
        self.last = self.cpu0
        self.peak, self.act = 0.0, 0
        self.top = (None, 0.0)                                          # größter Prozess in dieser Minute
        self.wby = {}                                                   # geschriebene Bytes je Programm

    def tick(self, now=None):
        now = now or time.time()
        cur = cpu_times()
        u = cpu_usage(self.last, cur)
        if u:
            self.peak = max(self.peak, u[0])
        self.last = cur
        self.act = max(self.act, activity())
        try:                                                            # wer schreibt? (Zuwachs je Prozess)
            w = own_writes()
            prev = getattr(self, "wprev", {})
            self.wby_add(prev, w)
            self.wprev = w
        except Exception:
            pass
        try:                                                            # bei jedem Durchlauf (~10 s) nachsehen
            tp = top_process()
            if tp[0] and tp[1] > self.top[1]:
                self.top = tp
        except Exception:
            pass
        if now - self.t0 < self.period:
            return None
        if now - self.t0 > 5 * self.period:                             # Schleife hing oder Uhr sprang
            self.reset(now)
            return None
        avg = cpu_usage(self.cpu0, cur)
        mem = meminfo() or {}
        thr = throttled_now()
        row = (int(now // 60 * 60), avg[0] if avg else None, self.peak, mem.get("available"), mem.get("swap_used"),
               cpu_temp(), None if thr is None else int(thr), self.act,
               self.top[0], int(round(self.top[1])) if self.top[0] else None, self._written(), wifi_dbm(),
               ", ".join(f"{k} {v / 1e6:.1f}" for k, v in sorted(self.wby.items(), key=lambda x: -x[1])[:4] if v >= 50_000) or None)
        import json
        try:                                                            # erst in den RAM, gesammelt in die Datenbank
            with open(_pending_file(), "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass
        if now - self.pruned >= FLUSH_S:
            try:
                flush(now=now)
            except sqlite3.Error:
                pass
            self.pruned = now
        self.reset(now)
        return row


def history(hours=24, now=None):
    hours = max(1, min(int(hours), KEEP_S // 3600))
    now = now or time.time()
    b = max(60, -(-hours * 3600 // 720) // 60 * 60)                    # Rastergröße, auf Minuten gerundet
    since = int(now - hours * 3600)
    pend = [r for r in _pending() if len(r) == len(COLS) and r[0] >= since]
    if not DB.exists() and not pend:
        return {"bucket_s": b, "from": since, "to": int(now), "points": []}
    db = sqlite3.connect(":memory:") if not DB.exists() else _db()
    if pend:                                                            # noch im RAM: für diese Abfrage dazunehmen
        db.execute("CREATE TEMP TABLE pend AS SELECT * FROM main.samples WHERE 0") if DB.exists() else \
            db.execute("CREATE TEMP TABLE pend (" + ", ".join(COLS) + ")")
        db.executemany("INSERT INTO pend (" + ", ".join(COLS) + ") VALUES (" + ",".join("?" * len(COLS)) + ")", pend)
        src = "(SELECT * FROM main.samples UNION ALL SELECT * FROM pend)" if DB.exists() else "pend"
    else:
        src = "samples"
    try:
        rows = db.execute("SELECT (t / ?) * ? AS tb, ROUND(AVG(cpu), 1), ROUND(MAX(cpu_peak), 1), MIN(mem_avail), MAX(swap), "
                          "MAX(temp), MAX(throttled), MAX(act), MIN(wifi_dbm), ROUND(SUM(wr_mb) * 3600.0 / ?, 1) FROM " + src
                          + " WHERE t >= ? GROUP BY tb ORDER BY tb",
                          (b, b, b, since)).fetchall()
        total = db.execute("SELECT COUNT(*), MIN(t) FROM " + src).fetchone()
        # größter Prozess je Raster: der Eintrag mit dem meisten Speicher
        tops = {}
        for tb, name, mb in db.execute("SELECT (t / ?) * ?, top_name, top_mb FROM " + src + " WHERE t >= ? AND top_mb IS NOT NULL",
                                       (b, b, since)):
            if mb > tops.get(tb, (None, -1))[1]:
                tops[tb] = (name, mb)
    finally:
        db.close()
    keys = ("t", "cpu", "cpu_peak", "mem_avail", "swap", "temp", "throttled", "act", "wifi_dbm", "wr_mbh")   # wr_mbh: MB je Stunde
    pts = []
    for r in rows:
        p = dict(zip(keys, r))
        if r[0] in tops:
            p["top_name"], p["top_mb"] = tops[r[0]]
        pts.append(p)
    return {"bucket_s": b, "from": since, "to": int(now), "oldest": total[1], "samples": total[0], "points": pts}


if __name__ == "__main__":
    import json
    print(json.dumps(live(), indent=1, ensure_ascii=False))
