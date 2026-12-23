#!/usr/bin/env python3
"""
Systemzustand und Haushalt – läuft im Webserver alle 15 Minuten.

  * Systemzustand für den Reiter System → Zustand: Speicherkarte, Aufnahmen, Arbeitsspeicher, CPU-Temperatur
    und Drosselung, Uhrzeit-Synchronisation (wichtig für den Doppler), Dienste, Version, Update.
  * Automatisch aufräumen: ungeschützte Treffer älter als N Tage löschen (Einstellung, 0 = aus).
  * Speicherschutz: ab 85 % Belegung Warnung, ab 95 % Fehler (Mail, falls eingerichtet) und keine neuen
    Scans oder Überflüge, bis wieder Platz ist (data/disk_full).
  * Liegengebliebene Satelliten-Rohdateien (recordings/.sat_*.raw) nach 48 h löschen – vorher lassen sie
    sich mit bin/sat_recover.py noch auswerten.
  * Abgebrochene Überflüge erkennen (Aufnahme bzw. Auswertung nie fertig geworden): Fehler im Protokoll,
    damit Mail, und im Dashboard „Fehler“.
"""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DISK_FLAG = BASE / "data" / "disk_full"
UPDATE_CACHE = BASE / "data" / "update_check.json"
WARN_PCT, FULL_PCT = 85.0, 95.0
RAW_MAX_AGE_S = 48 * 3600
GONE_RECHECK_S = 3            # Aufnahmeprozess weg: so lange warten, bis die Auswertung ihre Prozessnummer eingetragen hat (1.8.285)
_state = {"disk_level": None, "dir_cache": (0.0, None)}


def version():
    v = "unbekannt"
    try:
        v = (BASE / "VERSION").read_text(encoding="utf-8").strip()
    except Exception:
        pass
    commit = ""
    try:
        r = subprocess.run(["git", "-C", str(BASE), "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=3)
        commit = r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        pass
    return v, commit


def _vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _latest_via_git():
    """Höchste Versionsmarke vX.Y.Z am Ursprung – derselbe Weg, den das Update selbst nimmt (falls die Rohdatei
    von GitHub nicht erreichbar ist, z. B. weil ein Werbefilter raw.githubusercontent.com sperrt)."""
    r = subprocess.run(["git", "-C", str(BASE), "ls-remote", "--tags", "--refs", "origin"], capture_output=True, text=True,
                       timeout=25, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"})
    tags = re.findall(r"refs/tags/v(\d+\.\d+\.\d+)\s*$", r.stdout, re.M)
    if r.returncode != 0 or not tags:
        err = (r.stderr or "").strip().splitlines()
        raise RuntimeError(err[-1][:120] if err else "keine Versionen")
    return max(tags, key=_vtuple)


def update_check(force=False, max_age=86400, cached_only=False, by_hand=False):
    """Neueste Version auf GitHub. Abgefragt wird höchstens alle max_age Sekunden (force: sofort; cached_only:
    nie, nur den letzten Stand lesen – die regelmäßige Prüfung macht der Zeitplaner nach der Einstellung).
    Ging die letzte Prüfung schief, wird stündlich neu versucht; eine Prüfzeit in der Zukunft (Uhr ging vor) zählt
    nicht. Erst die Rohdatei VERSION, sonst die Versionsmarken per git. Bei einem Fehler bleibt die zuletzt bekannte
    Version stehen, dazu error und fail_since. Rückgabe dict(latest, checked, ok_at, error, fail_since, via, url) oder {}.
    by_hand (1.8.161): „Auf neue Version prüfen“ im Dashboard – die gefundene Version wird als „selbst gesehen“
    vermerkt (seen_by_hand), dann geht für sie keine Mail/Push raus: wer klickt, sitzt davor."""
    try:
        c = json.loads(UPDATE_CACHE.read_text(encoding="utf-8"))
    except Exception:
        c = {}
    age = time.time() - c.get("checked", 0)
    if age < 0:
        age = max_age
    if cached_only or (not force and age < (min(max_age, 3600) if c.get("error") else max_age)):
        return c
    url = None
    try:
        r = subprocess.run(["git", "-C", str(BASE), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=3)
        m = re.search(r"github\.com[:/]([^/]+)/([^/.\s]+)", r.stdout)
        if m:
            url = f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/main/VERSION"
    except Exception:
        pass
    url = url or "https://raw.githubusercontent.com/do1gmt/hesperos-dx/main/VERSION"
    now = time.time()
    n = {"checked": now, "url": url}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "HesperosDX update check"})
        with urllib.request.urlopen(req, timeout=10) as r:
            v = r.read(64).decode("ascii", "replace").strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+", v):
            raise ValueError("unerwartete Antwort")
        n.update(latest=v, via="raw")
    except Exception as e:
        e1 = f"{type(e).__name__}: {e}"[:160]
        try:
            n.update(latest=_latest_via_git(), via="git")
        except Exception as e2:
            n.update(error=f"{e1} · git: {e2}"[:300], latest=c.get("latest"), fail_since=c.get("fail_since") or now)
    if by_hand and n.get("latest"):
        n["seen_by_hand"] = n["latest"]
    elif c.get("seen_by_hand") and c.get("seen_by_hand") == n.get("latest"):
        n["seen_by_hand"] = c["seen_by_hand"]                # bleibt, solange es dieselbe Version ist
    if not n.get("error"):
        n["ok_at"] = now
    elif c.get("ok_at"):
        n["ok_at"] = c["ok_at"]
    n = {k: v for k, v in n.items() if v is not None}
    UPDATE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = UPDATE_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(n), encoding="utf-8")
    os.replace(tmp, UPDATE_CACHE)
    return n


def _dir_size(path):
    t, cached = _state["dir_cache"]
    if cached is not None and time.time() - t < 300:
        return cached
    total = n = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
                n += 1
            except OSError:
                pass
    _state["dir_cache"] = (time.time(), (total, n))
    return total, n


def _read(path):
    try:
        return Path(path).read_text().strip()
    except Exception:
        return None


_RAW = re.compile(r"^\.sat_[a-z0-9_]+?_(\d+)\.(raw|r16|aud|a16)$")


def sat_raw_orphans(recdir=None, exts=("raw", "r16")):
    """Rohdateien abgebrochener Überflüge. Die Datei eines laufenden Überflugs (Kennung = Prozessnummer von
    sat_pass.py, der noch lebt) oder einer gerade laufenden Rettung zählt nicht – sonst warnte das Dashboard bei jedem
    Überflug, und sat_recover.py hätte die Aufnahme mitten im Überflug ausgewertet und gelöscht."""
    recdir = Path(recdir or BASE / "recordings")
    out = []
    for x in exts:
        for p in recdir.glob(f".sat_*.{x}"):
            m = _RAW.match(p.name)
            try:
                if m:
                    cmd = Path(f"/proc/{m.group(1)}/cmdline").read_bytes()
                    if b"sat_pass" in cmd or b"sat_recover" in cmd:
                        continue                              # gehört einem laufenden Überflug
            except OSError:
                pass
            try:
                if time.time() - p.stat().st_mtime < 120:      # wird gerade noch geschrieben
                    continue
            except OSError:
                continue
            out.append(p)
    return out


def system_status():
    st = {}
    du = shutil.disk_usage(str(BASE))
    st["disk"] = {"total_gb": round(du.total / 1e9, 1), "free_gb": round(du.free / 1e9, 1),
                  "used_pct": round(100.0 * du.used / du.total, 1)}
    size, n = _dir_size(BASE / "recordings")
    st["recordings"] = {"gb": round(size / 1e9, 2), "files": n}
    raw = sat_raw_orphans()
    st["sat_raw"] = {"files": len(raw), "mb": round(sum(p.stat().st_size for p in raw) / 1e6)}
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            mem[k] = int(v.split()[0]) * 1024
        st["memory"] = {"total_mb": round(mem["MemTotal"] / 1e6), "available_mb": round(mem["MemAvailable"] / 1e6),
                        "swap_used_mb": round((mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)) / 1e6)}
    except Exception:
        st["memory"] = None
    t = _read("/sys/class/thermal/thermal_zone0/temp")
    st["cpu_temp_c"] = round(int(t) / 1000, 1) if t and t.isdigit() else None
    st["throttled"] = None
    if shutil.which("vcgencmd"):
        try:
            r = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=3)
            val = int(r.stdout.strip().split("=")[1], 16)
            st["throttled"] = {"now": bool(val & 0xF), "since_boot": bool(val & 0xF0000),
                               "undervoltage": bool(val & 0x1 or val & 0x10000), "raw": hex(val)}
        except Exception:
            pass
    try:
        st["load"] = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        st["load"] = None
    up = _read("/proc/uptime")
    st["uptime_h"] = round(float(up.split()[0]) / 3600, 1) if up else None
    st["time_sync"] = None
    try:                                                  # direkt beim Kernel statt timedatectl (1.8.167)
        import ntpsync
        st["time_sync"] = ntpsync.synced()
    except Exception:
        pass
    services = {}
    for u in ("hesperosdx-web", "hesperosdx-scheduler", "pmsdr-control"):
        try:
            r = subprocess.run(["systemctl", "is-active", u], capture_output=True, text=True, timeout=3)
            services[u] = r.stdout.strip() or "unknown"
        except Exception:
            services[u] = "unknown"
    st["services"] = services
    v, commit = version()
    upd = update_check(cached_only=True)
    st["version"] = {"version": v, "commit": commit, "latest": upd.get("latest"),
                     "newer": bool(upd.get("latest") and _vtuple(upd["latest"]) > _vtuple(v)),
                     "check_error": upd.get("error")}
    st["disk_full"] = DISK_FLAG.exists()
    return st


def run(settings, bulk_delete, log):
    """Ein Haushaltslauf. bulk_delete(days) und log(level, event, **data) kommen vom Webserver."""
    # 1. automatisch aufräumen
    days = int(settings.get("cleanup_auto_days") or 0)
    if days > 0:
        try:
            n, kept = bulk_delete(days)
            if n:
                log("INFO", "auto_cleanup", deleted=n, kept_protected=kept, older_than_days=days)
        except Exception as e:
            log("WARN", "auto_cleanup_failed", error=f"{type(e).__name__}: {e}")
    # 2. liegengebliebene Satelliten-Rohdateien
    now = time.time()
    for p in [q for x in ("raw", "aud", "r16", "a16") for q in (BASE / "recordings").glob(f".sat_*.{x}")]:
        try:
            if now - p.stat().st_mtime > RAW_MAX_AGE_S:
                mb = round(p.stat().st_size / 1e6)
                p.unlink()
                log("WARN", "sat_raw_deleted", file=p.name, mb=mb,
                    hint="Rohaufnahme eines abgebrochenen Überflugs, älter als 48 h")
        except OSError:
            pass
    # 2b. Wasserfallbilder der Überflüge nach 14 Tagen (die Überflugliste zeigt ohnehin nur 3 Tage)
    for p in (BASE / "reports").glob("*_waterfall.png"):
        try:
            if now - p.stat().st_mtime > 14 * 86400:
                p.unlink()
        except OSError:
            pass
    # 2c. Live-Mitschnitte (Live → Mitschneiden) nach 30 Tagen; Bilder aus Live ebenso – außer den mit ★ behaltenen
    for p in (BASE / "recordings" / "live").glob("live_*.wav"):
        try:
            if now - p.stat().st_mtime > 30 * 86400:
                p.unlink()
        except OSError:
            pass
    try:
        import liveimages as LI
        LI.cleanup(now)
    except Exception:
        pass
    # 2d. Rohdaten im RAM (FT8/FT4 bis zur Auswertung, Treffer-Aufnahmen bis zum Speichern), die liegen blieben
    #     (Scan abgebrochen): nach 2 h weg (1.8.139/1.8.140)
    try:
        import rundir
        for p in [*(rundir.directory() / "hits").glob("*.wav"), *(rundir.directory() / "stage").glob("*.wav")]:
            try:
                if now - p.stat().st_mtime > 7200:
                    p.unlink()
            except OSError:
                pass
    except Exception:
        pass
    # alte Spektrumbilder (vor 1.5.1) und der frühere Zwischenspeicher der abstimmbaren Spektren auf der Karte
    # (liegt ab 1.8.142 im RAM-Ordner)
    for p in [*(BASE / "reports").glob("*_spectrum2*.png"), *(BASE / "reports").glob("*_spectrum3*.png"),
              *(BASE / "reports").glob("*_spectrum3*.json")]:
        try:
            p.unlink()
        except OSError:
            pass
    # 3. Speicherplatz
    du = shutil.disk_usage(str(BASE))
    pct = 100.0 * du.used / du.total
    level = "full" if pct >= FULL_PCT else "warn" if pct >= WARN_PCT else "ok"
    if level != _state["disk_level"]:
        if level == "full":
            log("ERROR", "disk_full", used_pct=round(pct, 1), free_gb=round(du.free / 1e9, 2),
                hint="keine neuen Scans und Überflüge, bis wieder Platz ist – unter Einstellungen → Aufräumen löschen")
        elif level == "warn":
            log("WARN", "disk_low", used_pct=round(pct, 1), free_gb=round(du.free / 1e9, 2))
        elif _state["disk_level"] in ("warn", "full"):
            log("INFO", "disk_ok", used_pct=round(pct, 1))
        _state["disk_level"] = level
    if level == "full":
        DISK_FLAG.write_text(str(round(pct, 1)))
    elif DISK_FLAG.exists():
        DISK_FLAG.unlink()
    # 4. abgebrochene Überflüge
    try:
        import satellites as SAT
        res = SAT.read_results()
        try:
            boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        except OSError:
            boot = None
        for key, r in res.items():
            if r.get("state") not in ("running", "evaluating"):
                continue
            # Prozess weg (Pi neu gestartet, Dienst neu gestartet): gleich als unterbrochen vermerken – kein
            # „Fehler“ zwei Stunden später (so kam nach einem Neustart aus dem Dashboard ein Fehler per Telegram)
            pid = r.get("pid")
            gone = (r.get("boot") and boot and r["boot"] != boot) or (pid and not Path(f"/proc/{pid}").exists())
            if gone:
                restarted = bool(r.get("boot") and boot and r["boot"] != boot)
                if not restarted:
                    # gerade in der Übergabe an die Auswertung (eigener Prozess)? Kurz warten und neu lesen (1.8.285)
                    time.sleep(GONE_RECHECK_S)
                    r2 = SAT.read_results().get(key) or {}
                    if r2.get("state") not in ("running", "evaluating") or r2.get("pid") != pid:
                        continue
                why = "Pi neu gestartet" if restarted else "Aufnahmeprozess beendet"
                SAT.write_result(key, state="cancelled", error=f"unterbrochen – {why}")
                raw = sat_raw_orphans()
                log("WARN", "pass_interrupted", key=key, channels=r.get("channels"), reason=why,
                    **({"hint": "Rohdaten lassen sich 48 h lang mit bin/sat_recover.py auswerten"} if raw else {}))
                continue
            age = now - float(r.get("updated") or r.get("started") or now)
            limit = 3600 if r.get("state") == "evaluating" else 2 * 3600
            if age > limit:
                what = "Auswertung" if r.get("state") == "evaluating" else "Aufnahme"
                SAT.write_result(key, state="error", error=f"{what} nicht beendet (Prozess abgebrochen, evtl. Speicher)")
                log("ERROR", "pass_aborted", key=key, channels=r.get("channels"), stage=what,
                    hint="Rohdaten lassen sich 48 h lang mit bin/sat_recover.py auswerten")
    except Exception as e:
        log("DEBUG", "pass_check_failed", error=str(e))


def disk_full():
    """Für den Scheduler: True, solange die Speicherkarte fast voll ist."""
    try:
        return DISK_FLAG.exists() and time.time() - DISK_FLAG.stat().st_mtime < 3600
    except OSError:
        return False
