#!/usr/bin/env python3
"""Diagnose-Paket: alles, was zur Fehlersuche nach einem Hänger hilft, in einer tar.gz-Datei – ohne
Zugangsdaten (Mail-Passwort, Tokens, Zugangsschutz werden weggelassen), MAC-Adressen und WLAN-Namen geschwärzt.

  Protokoll (log/app.jsonl, letzte 5 MB), Satelliten-Protokoll, Kernel- und Dienst-Journal der letzten 2 Tage,
  Systemverlauf (sysmon.db), Hinweise, Zustand der Prüfungen, Einstellungen ohne Geheimnisse, Version,
  Speicher/Platten/Prozesse in diesem Moment.
Nur Standardbibliothek – läuft auch aus der Notfall-Seite, wenn der Webserver hängt.
   python3 bin/diag.py [datei.tar.gz]
"""
import io
import re
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "bin"))


def _run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr.strip() else "")
    except Exception as e:
        return f"{cmd}: {type(e).__name__}: {e}\n"


def _tail(path, max_bytes):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - max_bytes))
            return f.read()
    except OSError:
        return b""


def _proc_writes():
    """{pid: (Name, geschriebene Bytes)} – lesbar sind nur die eigenen Prozesse (ohne root)."""
    out = {}
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            wb = int(next(x for x in (d / "io").read_text().splitlines() if x.startswith("write_bytes")).split()[1])
            cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").replace(b"\n", b" ").decode(errors="replace").strip()[:90]
            out[d.name] = (cmd or d.name, wb)
        except Exception:
            continue
    return out


def io_sample(secs=10):
    """Wer schreibt auf die Speicherkarte? Gesamt (diskstats) und je eigenem Prozess über secs Sekunden,
    dazu wo /tmp und /dev/shm liegen (RAM oder Karte) und die Einhängeoptionen der Systempartition."""
    import sysmon as SM
    disk = SM.root_disk()
    w0, p0 = SM.disk_written_mb(disk) if disk else None, _proc_writes()
    time.sleep(secs)
    w1, p1 = SM.disk_written_mb(disk) if disk else None, _proc_writes()
    lines = [f"Systemlaufwerk {disk}: in {secs} s {((w1 or 0) - (w0 or 0)):.2f} MB geschrieben"
             f" (≈ {((w1 or 0) - (w0 or 0)) * 8640 / secs / 1024:.1f} GB/Tag bei gleicher Last)", "",
             "Eigene Prozesse (Bytes in dieser Zeit · insgesamt seit Start):"]
    rows = sorted(((p1[k][1] - p0.get(k, (0, 0))[1], p1[k][1], p1[k][0]) for k in p1), reverse=True)
    for dlt, tot, cmd in rows[:15]:
        lines.append(f"{dlt / 1024:10.0f} KB  {tot / 1048576:9.1f} MB  {cmd}")
    tmp = (_run(["findmnt", "-n", "-o", "FSTYPE,SIZE", "--target", "/tmp"]).strip().splitlines() or [""])[0]
    lines += ["", "Systempartition: " + _run(["findmnt", "-n", "-o", "FSTYPE,OPTIONS", "/"]).strip(),
              "/tmp: " + (tmp or "?") + (" (Arbeitsspeicher)" if tmp.startswith("tmpfs") else " (Speicherkarte)"),
              "/dev/shm: " + (_run(["findmnt", "-n", "-o", "FSTYPE,SIZE", "--target", "/dev/shm"]).strip().splitlines() or ["?"])[0],
              "dirty_writeback_centisecs: " + _run(["cat", "/proc/sys/vm/dirty_writeback_centisecs"]).strip()]
    return "\n".join(lines) + "\n"


def journal_top():
    """Wer schreibt wie viel ins Systemprotokoll (letzte Stunde, je Dienst) – über den Root-Helfer, weil der Benutzer
    nicht jedes Protokoll lesen darf (1.8.162). Inhalte nur als Muster von systemd/sudo/logind/cron."""
    helper = "/usr/local/sbin/hesperosdx-sys"
    if not os.path.exists(helper):
        return "Root-Helfer fehlt – einmal „Jetzt aktualisieren“ (System → Update), dann geht es.\n"
    try:
        r = subprocess.run(["sudo", "-n", helper, "journaltop"], capture_output=True, text=True, timeout=90)
    except Exception as e:
        return f"{type(e).__name__}: {e}\n"
    if r.returncode != 0:
        return ("Root-Helfer: " + (r.stderr or r.stdout or "verweigert").strip()[:300]
                + "\n(Ein älterer Helfer kennt „journaltop“ noch nicht – nach dem nächsten Update geht es.)\n")
    return r.stdout


def io_all(secs=20):
    """Schreiblast aller Prozesse, auch der des Systems (journald, NetworkManager …), über den Root-Helfer
    hesperosdx-sys iowho (1.8.159). Nur Programmname und PID, keine Befehlszeilen."""
    helper = "/usr/local/sbin/hesperosdx-sys"
    if not os.path.exists(helper):
        return "Root-Helfer fehlt – einmal „Jetzt aktualisieren“ (System → Update), dann geht es.\n"
    try:
        r = subprocess.run(["sudo", "-n", helper, "iowho", str(secs)], capture_output=True, text=True, timeout=secs + 30)
    except Exception as e:
        return f"{type(e).__name__}: {e}\n"
    if r.returncode != 0:
        return ("Root-Helfer: " + (r.stderr or r.stdout or "verweigert").strip()[:300]
                + "\n(Ein älterer Helfer kennt „iowho“ noch nicht – nach dem nächsten Update geht es.)\n")
    return r.stdout


def mem_report():
    """Was hält der Webserver im Speicher? (diag läuft im Webserver selbst.) Speicherbereiche nach Herkunft
    (Bibliotheken wie numpy/scipy, Heap), große geladene Module, häufigste Python-Objekte."""
    import gc
    out = []
    try:
        out.append(Path("/proc/self/status").read_text())
    except OSError:
        pass
    agg = {}
    try:
        cur = None
        for line in Path("/proc/self/smaps").read_text().splitlines():
            parts = line.split()
            if parts and "-" in parts[0] and len(parts) >= 5:
                cur = parts[5] if len(parts) >= 6 else "[anonym]"
                if "/site-packages/" in cur or "/dist-packages/" in cur:
                    cur = "…/" + cur.split("-packages/", 1)[1].split("/", 1)[0] + " (Paket)"
            elif parts and parts[0] in ("Rss:", "Swap:") and cur:
                a = agg.setdefault(cur, [0, 0])
                a[0 if parts[0] == "Rss:" else 1] += int(parts[1])
    except OSError:
        pass
    out.append("Speicher nach Herkunft (KB im RAM · KB ausgelagert):")
    for k, (rss, sw) in sorted(agg.items(), key=lambda kv: -(kv[1][0] + kv[1][1]))[:40]:
        out.append(f"{rss:9d} {sw:9d}  {k}")
    big = sorted({m.split(".")[0] for m in list(sys.modules)})
    out.append("\nGeladene Pakete: " + ", ".join(big))
    try:
        cnt = {}
        for o in gc.get_objects():
            t = type(o).__name__
            cnt[t] = cnt.get(t, 0) + 1
        out.append("\nHäufigste Python-Objekte: " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items(), key=lambda kv: -kv[1])[:20]))
    except Exception:
        pass
    return "\n".join(out) + "\n"


def git_info():
    """Stand der Installation und Herkunft der Updates – Zugangsdaten in der Adresse werden entfernt."""
    g = ["git", "-C", str(BASE)]
    url = re.sub(r"//[^/@\s]+@", "//", _run(g + ["remote", "get-url", "origin"]).strip())
    return "\n".join([f"Ursprung: {url or '?'}",
                      "Zweig: " + _run(g + ["rev-parse", "--abbrev-ref", "HEAD"]).strip(),
                      "Stand: " + _run(g + ["log", "-1", "--format=%h %cI %s"]).strip(),
                      "Geänderte Dateien:", _run(g + ["status", "--short"])[:4000]]) + "\n"


def pmsdr_info(freqs=(3_573_000, 7_074_000, 14_074_000), secs=1.5):
    """Kurzwelle mit der PMSDR: Steuerprogramm, Soundkarte, Mischpult und ein kurzer Empfangstest auf den FT8-
    Frequenzen (Pegel, Übersteuerung, I/Q-Gleichlauf, stärkste Signale). Nur wenn die PMSDR frei ist."""
    out = []
    try:
        import devices as DEV
        cfg = json.loads((BASE / "config" / "scanner.json").read_text(encoding="utf-8"))
    except Exception as e:
        return f"Einstellungen nicht lesbar: {e}\n"
    if not cfg.get("alsa_name"):
        return "keine PMSDR eingerichtet (scanner.json ohne alsa_name)\n"
    out += ["== Steuerprogramm", _run(["systemctl", "status", "--no-pager", "-l", "pmsdr-control"])[:3000],
            _run(["journalctl", "-u", "pmsdr-control", "-n", "60", "--no-pager", "-o", "short-iso"])[-6000:],
            "== USB", _run(["lsusb"]), "== Soundkarten", _run(["arecord", "-l"])]
    try:
        card, dev = DEV.PmsdrDevice._find_alsa(cfg["alsa_name"], int(cfg.get("alsa_device", 0)))
        out += [f"== Mischpult Karte {card}", _run(["amixer", "-c", str(card), "contents"])[:6000]]
    except Exception as e:
        out.append(f"Soundkarte: {e}")
        return "\n".join(out) + "\n"
    try:
        was = DEV.capture_input(card, cfg.get("alsa_capture_source", "Line"))
        if was:
            out.append(f"== Aufnahme-Eingang stand auf „{was}“ – auf Line umgestellt (die PMSDR liefert Line-Pegel)")
    except Exception:
        pass
    # Empfangstest – nicht, während Scan, Überflug oder Live die PMSDR benutzen
    import fcntl
    live = BASE / "data" / "live.lock"
    if live.exists() and time.time() - live.stat().st_mtime < 120:
        out.append("== Empfangstest: übersprungen – Live läuft")
        return "\n".join(out) + "\n"
    lk = open(BASE / "data" / "scan.lock", "a")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lk.close()
        out.append("== Empfangstest: übersprungen – Scan oder Überflug läuft")
        return "\n".join(out) + "\n"
    try:
        import numpy as np
        d = DEV.PmsdrDevice(cfg)
        out.append(f"== Empfangstest ({secs} s je Frequenz, {d.rate} Hz, I/Q {'getauscht' if cfg.get('iq_conjugate') else 'normal'})")
        for f in freqs:
            try:
                c = f - 10000                                  # FT8-Bereich 10 kHz neben der Mitte (Gleichspannung)
                d.tune(c)
                i, q = d.capture(secs)
                raw_peak = max(np.max(np.abs(i)), np.max(np.abs(q)))
                rms_i, rms_q = float(np.sqrt(np.mean(i * i))), float(np.sqrt(np.mean(q * q)))
                corr = float(np.corrcoef(i, q)[0, 1]) if rms_i > 0 and rms_q > 0 else float("nan")
                z = i + (-1j if cfg.get("iq_conjugate") else 1j) * q
                n = 8192
                win = np.hanning(n)
                spec = np.zeros(n)
                for k in range(0, len(z) - n, n // 2):
                    spec += np.abs(np.fft.fftshift(np.fft.fft(z[k:k + n] * win))) ** 2
                db = 10 * np.log10(spec + 1e-20)
                fr = np.fft.fftshift(np.fft.fftfreq(n, 1 / d.rate))
                floor = float(np.median(db))
                top = sorted(((db[k] - floor, fr[k]) for k in range(1, n - 1)
                              if db[k] >= db[k - 1] and db[k] >= db[k + 1] and abs(fr[k]) > 300), reverse=True)[:5]
                db_fs = lambda x: 20 * np.log10(x + 1e-12)
                out.append(f"{f / 1e6:.3f} MHz: Pegel I {db_fs(rms_i):.1f} dBFS, Q {db_fs(rms_q):.1f} dBFS, Spitze {db_fs(raw_peak):.1f} dBFS"
                           f"{' – ÜBERSTEUERT' if raw_peak > 0.95 else ''}{' – fast kein Signal von der Soundkarte' if max(rms_i, rms_q) < 1e-4 else ''}; "
                           f"I/Q-Verhältnis {db_fs(rms_i) - db_fs(rms_q):+.1f} dB, Korrelation {corr:+.2f}; "
                           "stärkste Signale: " + ", ".join(f"{(c + o) / 1e6:.4f} MHz +{s:.0f} dB" for s, o in top))
            except Exception as e:
                out.append(f"{f / 1e6:.3f} MHz: {type(e).__name__}: {e}")
        try:
            os.close(d.fifo_fd)
        except Exception:
            pass
    except Exception as e:
        out.append(f"Empfangstest nicht möglich: {type(e).__name__}: {e}")
    finally:
        try:
            fcntl.flock(lk, fcntl.LOCK_UN)
        finally:
            lk.close()
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ Schwärzen (1.8.203)
# Das Paket verlässt den Pi. Kernel-Protokoll und Systemprotokoll (WLAN-Treiber, Bluetooth, NetworkManager) nennen
# MAC-Adressen und WLAN-Namen – im Paket stehen dafür Platzhalter, je Adresse bzw. Name immer derselbe (‹MAC 1›,
# ‹WLAN 1› …), damit man sie beim Lesen noch auseinanderhalten kann. Ebenso die aus der MAC gebildete Endung von
# IPv6-Adressen (EUI-64, „…ff:fe…“). Die WLAN-Namen kommen aus den bekannten Verbindungen des NetworkManagers, der
# aktuellen Verbindung und den Stellen, an denen ein Protokoll „SSID …“ bzw. "ssid": "…" schreibt.
# 1.8.206: je Trennzeichen eigene Grenzen – vorher galt ein Bindestrich neben einer MAC mit Doppelpunkten als Teil
# einer längeren Zeichenkette, und die Seriennummer im Gerätepfad von MeshCore-Companion und Room-Server
# (/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_<MAC>-if00) blieb stehen.
_MAC = re.compile(r"(?<![0-9A-Fa-f:])[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}(?![0-9A-Fa-f:])"
                  r"|(?<![0-9A-Fa-f-])[0-9A-Fa-f]{2}(?:-[0-9A-Fa-f]{2}){5}(?![0-9A-Fa-f-])")
_EUI = re.compile(r"(?i)(?<![0-9a-f])([0-9a-f]{1,4}):([0-9a-f]{0,2})ff:fe([0-9a-f]{2}):([0-9a-f]{1,4})(?![0-9a-f])")
_SSID_AT = [(re.compile(r"(\bSSID: )(\S[^\n]*?)(\s*$)", re.M), False),                # iw dev … link
            (re.compile(r"""(?i)(\bSSID[ =:]*')([^'\n]+)(')"""), False),                   # wpa_supplicant, NetworkManager
            (re.compile(r'(?i)("ssid"\s*:\s*")((?:[^"\\\n]|\\.)+)(")'), True),             # Protokoll, JSON
            (re.compile(r"(WLAN „)([^“\n]+)(“)"), False)]                                    # Hinweise


class Scrub:
    def __init__(self, ssids=()):
        self.mac, self.ssid, self.n_ssid = {}, {}, 0
        for x in ssids:
            self._ssid(x)

    def _ssid(self, x, js=False):
        """Platzhalter für einen WLAN-Namen (js: so, wie er in JSON steht – mit Escapes)."""
        if js:
            try:
                x = json.loads('"' + x + '"')
            except ValueError:
                pass
        x = str(x or "").strip()
        if x.startswith("‹WLAN"):
            return x
        if x and x not in self.ssid:
            self.n_ssid += 1
            self.ssid[x] = f"‹WLAN {self.n_ssid}›"
            for j in (json.dumps(x)[1:-1], json.dumps(x, ensure_ascii=False)[1:-1]):   # so steht er in JSON
                self.ssid.setdefault(j, self.ssid[x])
        return self.ssid.get(x, x)

    def _mac(self, m):
        k = m.lower().replace("-", ":")
        if k not in self.mac:
            self.mac[k] = f"‹MAC {len(self.mac) + 1}›"
        return self.mac[k]

    def _eui(self, m):
        try:
            g1, g2, g3, g4 = (int(x or "0", 16) for x in m.groups())
            mac = [(g1 >> 8) ^ 0x02, g1 & 0xFF, g2, g3, g4 >> 8, g4 & 0xFF]   # U/L-Bit zurück: dieselbe MAC
            return self._mac(":".join(f"{b:02x}" for b in mac))
        except ValueError:
            return m.group(0)

    def text(self, t):
        t = _MAC.sub(lambda m: self._mac(m.group(0)), t)
        if "ff:fe" in t or "FF:FE" in t:                 # die Muster nur, wo sie vorkommen können (Pi schonen)
            t = _EUI.sub(self._eui, t)
        if "ssid" in t or "SSID" in t or "Ssid" in t or "WLAN „" in t:
            for rx, js in _SSID_AT:
                t = rx.sub(lambda m: m.group(1) + self._ssid(m.group(2), js) + m.group(3), t)
        names = sorted((x for x in self.ssid if len(x) >= 3 and x in t), key=len, reverse=True)
        if names:                                        # dieselben Namen auch an jeder anderen Stelle
            rx = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, names)) + r")(?!\w)")
            t = rx.sub(lambda m: self.ssid[m.group(0)], t)
        return t

    def data(self, b):
        return self.text(b.decode("utf-8", errors="surrogateescape")).encode("utf-8", errors="surrogateescape")


def known_ssids():
    """WLAN-Namen, die auf diesem Pi vorkommen können: bekannte Verbindungen und die aktuelle."""
    out = []
    try:
        import netheal as NH
        out += [n.get("ssid") for n in NH.networks()]
        for d in Path("/sys/class/net").iterdir():
            if (d / "wireless").is_dir():
                out.append(NH.link(d.name).get("ssid"))
    except Exception:
        pass
    return [x for x in out if x]


def file_sizes():
    """Größe der Protokolle und Datenbanken (1.8.205) – z. B. ob log/scan-cycle.log schon gekürzt wurde, wie groß die
    Kopie der Datenbanken für die Sicherung wird."""
    out = []
    for pat in ("log/*", "data/*.db", "data/*.db-wal"):
        for p in sorted(BASE.glob(pat)):
            try:
                if p.is_file():
                    out.append(f"{p.stat().st_size / 1e6:10.2f} MB  {p.relative_to(BASE)}")
            except OSError:
                pass
    return "\n".join(out) + "\n"


def filename():
    """Mit dem Namen des Pi im Netz (z. B. hesperos-diagnose-do1gmt-devpi-20261117-1355.tar.gz): bei mehreren Stationen
    ist sofort klar, von welchem Pi das Paket stammt."""
    import re, socket
    host = re.sub(r"[^A-Za-z0-9-]+", "-", (socket.gethostname() or "").split(".")[0]).strip("-")[:40]
    return f"hesperos-diagnose-{host + '-' if host else ''}{time.strftime('%Y%m%d-%H%M')}.tar.gz"


def mesh_own(settings, runner=None):
    """mesh_own.json (1.8.308): was der HAT in den letzten 48 h von den eigenen Nodes (geheime Befehle des Antwortbots) gehört und
    an sie geschickt hat – Zeit, Art, Region, Signal, Weg –, dazu, welcher Repeater welche Region weiterleitet. Ohne Inhalte,
    Positionen und fremde Nachrichten. None ohne HAT-Helfer."""
    import hat as HAT
    import mesh as MESH
    import meshbot as MB
    if runner is None and not HAT.helper_ok():
        return None
    own = {x["key"]: x["name"] or x["key"][:8] for x in MB.owner_cfg((settings.get("mesh_bot") or {}).get("owner"))["keys"]}
    st = MESH.STATUS.get("self") or {}
    me = {st["key"]: st.get("name") or "Companion"} if st.get("key") else {}
    summ = MESH.region_summary()
    fmt = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else None
    out = {"nodes": list(own.values()), "repeaters": [{k: a.get(k) for k in ("name", "time", "answered", "regions", "unscoped", "missed")} for a in summ["asked"]]}
    if not own:
        return dict(out, hint="Kein eigener Node eingetragen (Antwortbot → geheime Befehle)")
    d = HAT.packets_api(own, me, list(dict.fromkeys(list(summ["regions"]) + list(MESH.REGION_NAMES))), runner=runner)
    home = None
    try:                                                 # nur zum Auflösen gleicher Kürzel, steht nicht im Paket
        import satellites as SAT
        home = SAT.locator_to_latlon(settings["my_locator"]) if settings.get("my_locator") else None
    except Exception:
        pass
    for r in d.get("rows") or []:
        r["t"] = fmt(r.get("t"))
        r["region"] = {"": "ohne Region", None: "unbekannte Region"}.get(r.get("region"), r.get("region"))
        r["path"] = " → ".join(f"{h} {n}" if n != h else h for h, n in zip(r.get("path") or [], MESH.path_names([h.lower() for h in r.get("path") or []], home)))
    d["last"] = fmt(d.get("last"))
    return dict(out, **d)


def write(fileobj, stream=True, scrub=None):
    sc = scrub or Scrub(known_ssids())

    def add(name, data):
        if isinstance(data, str):
            data = data.encode("utf-8", errors="replace")
        if not name.endswith(".db"):                     # Text: MAC-Adressen und WLAN-Namen schwärzen (1.8.203)
            data = sc.data(data)
        ti = tarfile.TarInfo(name)
        ti.size, ti.mtime = len(data), int(time.time())
        tar.addfile(ti, io.BytesIO(data))

    with tarfile.open(fileobj=fileobj, mode="w|gz" if stream else "w:gz") as tar:
        try:
            ver = (BASE / "VERSION").read_text().strip()
        except OSError:
            ver = "?"
        add("info.txt", f"Hesperos DX {ver}\nerstellt {time.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
            "MAC-Adressen und WLAN-Namen sind geschwärzt (‹MAC 1›, ‹WLAN 1› … – je Adresse bzw. Name immer derselbe)\n\n"
            + _run(["uptime"]) + "\n" + _run(["free", "-m"]) + "\n" + _run(["df", "-h", str(BASE)])
            + "\n" + _run(["swapon", "--show"]) + "\n" + _run(["vcgencmd", "get_throttled"])
            + "\n" + _run(["vcgencmd", "measure_temp"]) + "\n" + _run(["python3", str(BASE / "bin" / "lockinfo.py")]) + "\n" + _run(["journalctl", "--list-boots", "--no-pager"])[-3000:]
            + "\n" + _run(["ps", "aux", "--sort=-rss"])[:20000]
            + "\nDateien:\n" + file_sizes())
        ioa = {}                                                                      # alle Prozesse (1.8.159), gleichzeitig
        th = threading.Thread(target=lambda: ioa.update(t=io_all(10)), daemon=True)   # mit der eigenen Messung: +0 s
        th.start()
        add("io.txt", io_sample())                                                    # Schreiblast
        th.join(45)
        add("io_all.txt", ioa.get("t") or "keine Antwort vom Root-Helfer\n")
        add("journal_top.txt", journal_top())                                         # Systemprotokoll je Dienst (1.8.162)
        try:                                                                          # Datenbank-Schreibzähler (1.8.168)
            import dbwatch
            add("db_writes.txt", dbwatch.report())
        except Exception as e:
            add("db_writes.txt", f"{type(e).__name__}: {e}\n")
        try:                                                                          # Bytes je Faden des Webservers (1.8.183)
            import threadio
            add("io_threads.txt", threadio.report())
        except Exception as e:
            add("io_threads.txt", f"{type(e).__name__}: {e}\n")
        try:                                                                          # Ansicht-Einstellungen: was ändert sich?
            import uiprefs
            add("ui_prefs_changes.txt", uiprefs.changes_report())
        except Exception as e:
            add("ui_prefs_changes.txt", f"{type(e).__name__}: {e}\n")
        try:                                                                          # je Datei, seit Start des Webservers
            import writewatch
            add("io_files.txt", writewatch.report())
        except Exception as e:
            add("io_files.txt", f"{type(e).__name__}: {e}")
        try:                                                                          # Speichergrenzen der Dienste (1.8.201)
            import memcg
            add("memcg.json", json.dumps(dict(memcg.status(), services=memcg.service_usage()), ensure_ascii=False, indent=1))
        except Exception as e:
            add("memcg.json", json.dumps({"error": str(e)}))
        add("webapp_mem.txt", mem_report())                                           # Speicher des Webservers
        try:
            import applog
            applog.flush_routine(force=True)                                          # Gesammeltes mit hinein (1.8.281)
        except Exception:
            pass
        add("log/app.jsonl", _tail(BASE / "log" / "app.jsonl", 5_000_000))
        add("log/satellite.log", _tail(BASE / "log" / "satellite.log", 1_000_000))
        add("log/scan-cycle.log", _tail(BASE / "log" / "scan-cycle.log", 1_000_000))       # Ausgabe der Scanläufe
        add("log/scheduler.log", _tail(BASE / "log" / "scheduler.log", 500_000))
        add("log/webapp_stall.txt", _tail(BASE / "log" / "webapp_stall.txt", 1_000_000))   # Aussetzer des Dashboards
        add("log/scanner_stall.txt", _tail(BASE / "log" / "scanner_stall.txt", 500_000))   # hängende Scans (1.8.29)
        # letzte Minuten vor dem vorigen Start (nur mit dauerhaftem Systemprotokoll): warum hat er neu gestartet?
        add("journal/previous-boot-tail.txt", _run(["journalctl", "-b", "-1", "-n", "300", "--no-pager", "-o", "short-iso"]).encode())
        add("journal/kernel.txt", _run(["journalctl", "-k", "--since", "-2d", "--no-pager", "-o", "short-iso"], 60)[-3_000_000:])
        # Dienste heißen seit 1.8.15 hesperosdx-*; die Meldungen von davor stehen im Systemprotokoll unter hamscanpi-*
        for u in ("hesperosdx-web", "hesperosdx-scheduler", "hesperosdx-rescue", "hesperosdx-update",
                  "hamscanpi-web", "hamscanpi-scheduler", "hamscanpi-rescue"):
            txt = _run(["journalctl", "-u", u, "--since", "-2d", "--no-pager", "-o", "short-iso"], 60)[-2_000_000:]
            if u.startswith("hesperosdx") or "-- No entries --" not in str(txt)[:200]:
                add(f"journal/{u}.txt", txt)
        add("systemd/status.txt", _run(["systemctl", "status", "--no-pager", "-l", "hesperosdx-web", "hesperosdx-scheduler",
                                         "hesperosdx-rescue", "hesperosdx-mdns"]))
        add("git.txt", git_info())                                                    # woher kommen Updates?
        add("pmsdr.txt", pmsdr_info())                                                # Kurzwelle: Soundkarte, Empfangstest
        try:                                                                          # HAT an der Stiftleiste (1.8.234)
            import hat as HAT
            add("hat.json", json.dumps(HAT.diag_info(json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))),
                                       ensure_ascii=False, indent=1))
        except Exception as e:
            add("hat.json", json.dumps({"error": f"{type(e).__name__}: {e}"}))
        try:                                                                          # Pakete der eigenen Nodes (1.8.308)
            own = mesh_own(json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8")))
            if own is not None:
                add("mesh_own.json", json.dumps(own, ensure_ascii=False, indent=1))
        except Exception as e:
            add("mesh_own.json", json.dumps({"error": f"{type(e).__name__}: {e}"}))
        for name in ("notices.json", "health_state.json", "live_state.json", "sticks.json", "pskreporter_state.json",
                     "runtime_status.json", "sat_stats.json", "update_check.json"):
            p = BASE / "data" / name
            if name == "runtime_status.json":              # liegt ab 1.8.135 im RAM-Ordner
                import rundir
                p = rundir.status_file()
            if p.exists():
                add(f"data/{name}", p.read_bytes())
        src = BASE / "data" / "sysmon.db"
        if src.exists():                                   # Systemverlauf stimmig kopieren
            with tempfile.TemporaryDirectory() as td:
                dst = Path(td) / "sysmon.db"
                a = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=20)
                b = sqlite3.connect(dst)
                try:
                    a.backup(b)
                finally:
                    b.close()
                    a.close()
                add("data/sysmon.db", dst.read_bytes())
        try:                                               # Einstellungen ohne Zugangsdaten
            import backup as BK
            for arc, p in BK._config_files(False):
                b = p if isinstance(p, (bytes, bytearray)) else Path(p).read_bytes()
                if arc.endswith("web_settings.json"):        # Kanalnamen des Antwortbots nicht ins Paket (1.8.124)
                    d = json.loads(b)
                    if isinstance(d.get("mesh_bot"), dict) and d["mesh_bot"].get("channels"):
                        d["mesh_bot"]["channels"] = f"{len(d['mesh_bot']['channels'])} Kanäle"
                    t = d.get("trx")
                    if isinstance(t, dict):                  # Kartenangaben (Name, QTH, Locator) nicht ins Paket (1.8.227)
                        for k in ("name", "qth", "loc"):
                            if t.get(k):
                                t[k] = "gesetzt"
                    b = json.dumps(d, indent=2, ensure_ascii=False).encode("utf-8")
                add(arc, b)
        except Exception as e:
            add("config/FEHLER.txt", f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else filename())
    with open(out, "wb") as f:
        write(f, stream=False)
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB)")


# ------------------------------------------------------------------ Herunterladen
# Handy-Browser holen eine Datei oft zweimal (Vorschau, dann der Download-Manager) oder brechen ab und versuchen es
# neu. Früher baute jeder Abruf das Paket neu (je ~15 s, Stromsparen der Karte egal) und brach mit „Broken pipe“ ab.
# Jetzt: einmal im RAM-Ordner bauen, 2 min für Wiederholungen bereithalten, mit Länge ausliefern (Fortschritt).
_LOCK = threading.Lock()
_LAST = {"path": None, "t": 0.0, "name": None}


def prepared(max_age=120):
    with _LOCK:
        p = _LAST["path"]
        if p and p.exists() and time.time() - _LAST["t"] < max_age:
            return p, _LAST["name"]
        import rundir
        d = rundir.ensure()
        if p:
            p.unlink(missing_ok=True)
        name, p = filename(), d / f"diagnose-{os.getpid()}.tar.gz"
        tmp = p.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            write(f, stream=False)
        os.replace(tmp, p)
        _LAST.update(path=p, t=time.time(), name=name)
        return p, name


def send(handler):
    """An einen http.server-Handler ausliefern. Rückgabe True = ganz angekommen, False = Browser hat abgebrochen."""
    p, name = prepared()
    handler.send_response(200)
    handler.send_header("Content-Type", "application/gzip")
    handler.send_header("Content-Disposition", f'attachment; filename="{name}"')
    handler.send_header("Content-Length", str(p.stat().st_size))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True
    try:
        with open(p, "rb") as f:
            while True:
                b = f.read(65536)
                if not b:
                    return True
                handler.wfile.write(b)
    except (BrokenPipeError, ConnectionResetError, TimeoutError):
        return False
