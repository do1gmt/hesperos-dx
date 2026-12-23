#!/usr/bin/env python3

import json
import os
import sqlite3
import subprocess
import threading
import time
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from applog import log as applog
import rundir as _RD                                       # Dateien im RAM (Lebenszeichen)
import logcap                                              # Protokolle begrenzen (1.8.204)
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SETTINGS = BASE / "config" / "web_settings.json"
TRIGGER = BASE / "data" / "scan_now.trigger"
DB = BASE / "data" / "scanner.db"
LOCK = BASE / "data" / "scan.lock"
LOG = BASE / "log" / "scheduler.log"

DEFAULT_INTERVAL = 30


def log(msg):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    logcap.cap(LOG)                                       # ab 5 MB alte Fassung (1.8.204: wuchs bisher unbegrenzt)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{ts} {msg}\n")


def interval_minutes():
    try:
        with open(SETTINGS, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        value = int(cfg.get("scan_interval_minutes", DEFAULT_INTERVAL))
        if value <= 0:
            return 0          # automatischer Scan ausgeschaltet
        return max(2, min(value, 1440))
    except FileNotFoundError:
        return DEFAULT_INTERVAL                       # frische Installation
    except Exception as e:
        # Datei kurz nicht lesbar (z. B. gerade beim Start): lieber nicht scannen als gegen „aus“ scannen
        if not _sat_note.get("interval_err"):
            applog("WARN", "scheduler", "settings_unreadable", error=f"{type(e).__name__}: {e}")
        _sat_note["interval_err"] = True
        return 0


_sat_note = {}


def live_watch_on():
    """Läuft Live als Dauerwache (ohne Browser)? Dann wird der Stick für Überflüge freigegeben statt sie auszulassen."""
    try:
        return bool((json.loads((BASE / "data" / "live_state.json").read_text(encoding="utf-8")).get("watch") or {}).get("on"))
    except Exception:
        return False


def live_active_now():
    lk = BASE / "data" / "live.lock"
    return lk.exists() and (time.time() - lk.stat().st_mtime) < 120


BG_YIELD = BASE / "data" / "bg_yield.json"


def beacon_active():
    """Hat die Bakenrunde gerade den Stick (Webserver, data/beacon_stick.lock, 1.8.243)? Dann warten Scans; Überflüge
    und der Scan zu Beginn eines Zeitplans bitten wie bei Live über live_yield.json – die Runde gibt ihn sofort her."""
    lk = BASE / "data" / "beacon_stick.lock"
    try:
        return time.time() - lk.stat().st_mtime < 60
    except OSError:
        return False


def bg_active():
    """Sucht der Frequenzpool gerade im Hintergrund mit PMSDR oder Stick (Webserver, 1.8.229)?"""
    for lk in (BASE / "data").glob("bg_*.lock"):
        try:
            if time.time() - lk.stat().st_mtime < 60:
                return True
        except OSError:
            pass
    return False


def bg_release(why):
    """Die Hintergrund-Suche um PMSDR und Stick bitten. True = frei (oder sie gibt nach 60 s nicht her – dann trotzdem);
    False = Bitte steht, in 10 s erneut fragen."""
    if not bg_active():
        return True
    try:
        y = json.loads(BG_YIELD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        y = None
    age = time.time() - float((y or {}).get("t", 0))
    if not y or age > 300:                               # keine oder eine alte, liegengebliebene Bitte: neu bitten
        BG_YIELD.write_text(json.dumps({"why": why, "t": time.time()}), encoding="utf-8")
        applog("INFO", "scheduler", "bg_yield", why=why)
        return False
    return age > 60


def last_scan_time():
    """(Start, Ende) des letzten abgeschlossenen Laufs."""
    try:
        db = sqlite3.connect(DB)
        row = db.execute("""
            SELECT started_at, COALESCE(finished_at, started_at)
            FROM run
            WHERE status IN ('success','failed')
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()
        db.close()
        if not row or not row[0]:
            return None
        return datetime.fromisoformat(row[0]), datetime.fromisoformat(row[1])
    except Exception:
        return None


MIN_PAUSE_S = 30          # zwischen zwei Scans bleibt der Stick mindestens so lange frei


def scan_running():
    result = subprocess.run(
        [
            "/usr/bin/flock",
            "-n",
            str(LOCK),
            "/usr/bin/true"
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    # flock bekommt die Sperre nicht:
    # also läuft tatsächlich gerade ein Scan.
    return result.returncode != 0


SCAN_HANG_S = 600
SCANNER_STALL = BASE / "log" / "scanner_stall.txt"


def _scanner_pids():
    out = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            args = (d / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if any(a.endswith(b"/bin/scanner.py") and a.startswith(str(BASE).encode()) for a in args[:3]):
            out.append(int(d.name))
    return out


def scanner_stack(wait=2.0):
    """Hängender Scan: den Scanner per SIGUSR1 schreiben lassen, wo jeder Faden steht (log/scanner_stall.txt),
    und die innersten Zeilen des Hauptfadens für das Protokoll zurückgeben – z. B. „read_exact devices.py:52 ←
    capture_slot …“. Vor dem Signal eine Kopfzeile mit Zeit (die Datei kommt ins Diagnose-Paket). 1.8.29"""
    import signal as _sig
    pids = _scanner_pids()
    if not pids:
        return None
    try:
        SCANNER_STALL.parent.mkdir(parents=True, exist_ok=True)
        with open(SCANNER_STALL, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {datetime.now(timezone.utc).isoformat(timespec='seconds')} Scan hängt – Abbild des "
                     f"Scanners (PID {', '.join(map(str, pids))})\n")
        start = SCANNER_STALL.stat().st_size
        for pid in pids:
            os.kill(pid, _sig.SIGUSR1)
        t0, last, txt = time.time(), -1, ""
        while time.time() - t0 < wait:                       # warten, bis das Abbild vollständig ist
            time.sleep(0.25)
            size = SCANNER_STALL.stat().st_size
            if size > start and size == last:
                break
            last = size
        with open(SCANNER_STALL, "rb") as fh:
            fh.seek(start)
            txt = fh.read().decode("utf-8", "replace")
        return stack_summary(txt)
    except Exception as e:
        return f"kein Abbild: {type(e).__name__}: {e}"


def stack_summary(txt, n=4):
    """Aus einem faulthandler-Abbild die innersten n Aufrufe des Hauptfadens: „funktion datei:zeile ← …“."""
    blocks = [b for b in txt.split("\n\n") if "most recent call first" in b]
    if not blocks:
        return None
    main = next((b for b in blocks if b.lstrip().startswith("Current thread")), None) or \
        next((b for b in blocks if "line" in b and "main" in b.splitlines()[-1]), blocks[-1])
    frames = []
    for line in main.splitlines()[1:]:
        line = line.strip()
        if line.startswith("File "):                     # File "/x/bin/devices.py", line 52 in read_exact
            try:
                path = line.split('"')[1]
                rest = line.split('"', 2)[2]
                ln = rest.split("line", 1)[1].split()[0]
                fn = rest.rsplit(" in ", 1)[1]
                frames.append(f"{fn} {os.path.basename(path)}:{ln}")
            except Exception:
                continue
    return " ← ".join(frames[:n]) if frames else None


_SCAN_SEEN = [None]                                  # seit wann der Wächter den laufenden Scan sieht


def scan_watchdog():
    """Hängender Scan: der Scanner meldet sich je Fenster/Schritt (data/scanner.heartbeat). Kam 10 min kein
    Lebenszeichen, obwohl er den Stick hält, wird der Lauf beendet (sauber, sonst mit Gewalt) – mit Hinweis, wo
    er stand. Gilt nur für die Scan-Phase (Überflüge haben ihren eigenen Wächter, die Auswertung braucht den
    Stick nicht)."""
    if not (cycle_running() and scan_running()) or sat_pass_active():
        _SCAN_SEEN[0] = None
        return
    if _SCAN_SEEN[0] is None:
        _SCAN_SEEN[0] = time.time()
    hb = _RD.path("scanner.heartbeat")
    try:
        # gezählt ab dem letzten Lebenszeichen – frühestens ab dem Start dieses Laufs: das Lebenszeichen des vorigen
        # Laufs (nach einem Neustart des Zeitplaners auch viel älter) galt sonst schon Sekunden nach dem Start als
        # „16 min still“, und der neue Scan wurde beendet, bevor er überhaupt angefangen hatte (1.8.53)
        age = time.time() - max(hb.stat().st_mtime, _SCAN_SEEN[0])
    except OSError:
        return
    if age < SCAN_HANG_S:
        return
    try:
        st = json.loads((_RD.status_file()).read_text(encoding="utf-8"))
        where = st.get("message") or st.get("phase")
    except Exception:
        where = None
    stack = scanner_stack()
    applog("ERROR", "scheduler", "scan_hung", silent_min=round(age / 60), where=where, stack=stack)
    ok = stop_running_scan("Scan hing")
    try:
        import notices as NT
        NT.event("scan_hang", "warn", "scan", "Hängender Scan beendet",
                 f"Der Scan gab {round(age / 60)} min kein Lebenszeichen ({where or 'unbekannt'}) und wurde "
                 f"{'beendet' if ok else 'nicht vollständig beendet'}; der nächste startet planmäßig.",
                 fix="Kommt das öfter vor: Diagnose herunterladen (System → Dienste) und mitschicken.")
    except Exception:
        pass


def sat_arm_wait():
    """Sekunden Bedenkzeit, die noch bleiben: nach dem Einschalten des Chips „Satelliten“ oder einer Änderung der
    Auswahl/Prioritäten startet 60 s lang kein Überflug (der Webserver schreibt data/sat_arm.json) – man kann in
    Ruhe durchklicken, ohne dass ein laufender Scan abgebrochen wird."""
    try:
        until = float(json.loads((BASE / "data" / "sat_arm.json").read_text(encoding="utf-8")).get("until", 0))
    except Exception:
        return 0.0
    return max(0.0, until - time.time())


def cycle_running():
    """Läuft ein Scanlauf (Scannen oder Auswertung)? cycle.lock hält run_cycle.sh die ganze Zeit."""
    r = subprocess.run(["/usr/bin/flock", "-n", str(BASE / "data" / "cycle.lock"), "/usr/bin/true"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode != 0


def _status_back(msg):
    """Angeforderten Scan, der nicht startet, nicht als „Scan angefordert 0 %“ stehen lassen."""
    try:
        p = _RD.ensure() / _RD.STATUS
        st = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        if st.get("state") == "queued":
            p.write_text(json.dumps({"state": "error", "phase": "error", "progress": 0, "message": msg, "run_id": None,
                                     "started_at": None, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                                    ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


_manual = {"since": None, "why": None, "shown": 0.0}     # angeforderter Scan, der auf einen Überflug wartet
MANUAL_WAIT_MAX_S = 3600


def manual_blocked():
    """Warum ein angeforderter Scan gerade nicht starten kann – ein Überflug hält den Stick oder beginnt gleich
    (Rangfolge: Überflug vor Scan) – oder None."""
    if sat_pass_active():
        p = pass_within(0)
        return f"Überflug {p['name']} läuft" if p and p.get("name") else "Überflug läuft"
    p = pass_within(90)
    if p:
        return f"Überflug {p.get('name') or ''} beginnt gleich".replace("  ", " ")
    if beacon_active():
        return "Bakenrunde läuft"
    return None


def _status_waiting(msg):
    """Angeforderten Scan als „angefordert“ mit Grund stehen lassen (Zeitstempel frisch, sonst gälte er nach 3 min
    als „nicht gestartet“) – höchstens einmal pro Minute geschrieben."""
    if time.time() - _manual["shown"] < 60:
        return
    _manual["shown"] = time.time()
    try:
        p = _RD.ensure() / _RD.STATUS
        st = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        if st.get("state") in ("queued", None, "idle", "done", "error", "cancelled"):
            p.write_text(json.dumps({"state": "queued", "phase": "waiting", "progress": 0, "message": msg, "run_id": None,
                                     "started_at": None, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                                    ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def manual_tick():
    """Angeforderter Scan (1.8.34): läuft gerade ein Überflug oder beginnt er gleich, wartet der Scan und startet danach
    von selbst – vorher startete run_cycle.sh, fand den Stick belegt und gab still auf; nach 3 min stand dann nur
    „Angeforderter Scan ist nicht gestartet“. Wartet er länger als eine Stunde, verfällt er."""
    cancel = BASE / "data" / "scan_cancel.trigger"
    if cancel.exists():                                  # im Dashboard verworfen (nur eine neuere Anforderung zählt)
        try:
            t = cancel.stat().st_mtime
            cancel.unlink()
        except OSError:
            t = 0
        if _manual["since"] and t >= _manual["since"] - 1:
            applog("INFO", "scheduler", "scan_request_dropped", reason=_manual["why"] or "")
            _manual.update(since=None, why=None, shown=0.0)
            return
    if not _manual["since"]:
        return
    why = manual_blocked()
    if why and time.time() - _manual["since"] > MANUAL_WAIT_MAX_S:
        applog("WARN", "scheduler", "trigger_expired", reason=why, age_min=round((time.time() - _manual["since"]) / 60))
        _manual.update(since=None, why=None, shown=0.0)
        _status_back(f"Angeforderter Scan verfallen – {why} seit über einer Stunde. Bitte erneut starten.")
        return
    if why:
        if not _manual["why"]:
            applog("INFO", "scheduler", "scan_waits_for_pass", reason=why)
            _manual["shown"] = 0.0
        _manual["why"] = why
        _status_waiting(f"Wartet: {why} – der Scan startet danach von selbst.")
        return
    waited = _manual["why"]
    _manual.update(since=None, why=None, shown=0.0)
    if live_active_now():
        applog("WARN", "scheduler", "trigger_ignored", reason="live")
        _status_back("Scan nicht gestartet – Live-Empfang läuft (Live hat Vorrang vor einem Scan). Live beenden, dann erneut starten.")
        return
    if not bg_release("Scan"):                           # Hintergrund-Suche gibt die Geräte her (1.8.229)
        _manual.update(since=time.time() - 1, why=waited)
        _status_waiting("Wartet: die Hintergrund-Suche des Frequenzpools gibt PMSDR und Stick frei.")
        return
    applog("INFO", "scheduler", "scan_start", reason="trigger" if not waited else "trigger_after_pass")
    _sc = schedule_now()
    run_scan(_sc.get("id") if _sc else None)


def run_scan(schedule=None):
    """Scanlauf starten; schedule = Kennung des gerade gültigen Zeitplans (landet in der Tabelle run)."""
    if cycle_running() or scan_running():
        # Wer hält die Sperre? Läuft wirklich ein Scan, ist alles in Ordnung; sonst steht im Protokoll, welcher
        # Prozess sie festhält (früher blieb die Anzeige stumm auf „Scan angefordert 0 %“ stehen)
        try:
            import lockinfo as LI
            which = "cycle" if cycle_running() else "scan"
            holder = LI.describe(LI.LOCKS[which])
        except Exception:
            which, holder = "?", "?"
        log(f"Scan bereits aktiv - Start verworfen ({which}.lock: {holder})")
        applog("WARN", "scheduler", "scan_start_rejected", lock=which, holder=holder)
        _status_back(f"Scan nicht gestartet – Empfänger bzw. Scanlauf belegt ({which}.lock: {holder})")
        return

    log("Scan gestartet")

    # run_cycle.sh nimmt die Sperren selbst: cycle.lock für den ganzen Lauf, scan.lock (Stick) nur beim Scannen
    cmd = [str(BASE / "bin" / "run_cycle.sh")]

    env = dict(os.environ)
    env.pop("HSP_SCHEDULE", None)
    if schedule:
        env["HSP_SCHEDULE"] = str(schedule)
    logcap.cap(BASE / "log" / "scan-cycle.log")
    with open(BASE / "log" / "scan-cycle.log", "a", encoding="utf-8") as out:
        subprocess.Popen(
            cmd,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env
        )
    return True


# ---------------------------------------------------------------- Systemupdates
_su = {"check_t": 0.0, "note": None}


def pass_within(sec):
    """Überflug, der läuft oder in sec Sekunden beginnt (oder None)."""
    now = time.time()
    try:
        for p in next_passes():
            if p["rec_end"] > now and p["rec_start"] - now < sec:
                return p
    except Exception:
        pass
    return None


_sstv = {"t": 0.0}


def sstv_alert_tick(every=60):
    """SSTV-Termine: Vorwarnung und Beginn melden (sstv_events.alert_tick) – einmal pro Minute."""
    if time.time() - _sstv["t"] < every:
        return
    _sstv["t"] = time.time()
    try:
        import sstv_events as SE
        SE.alert_tick(log=applog)
    except Exception as e:
        applog("WARN", "scheduler", "sstv_alert_failed", error=f"{type(e).__name__}: {e}")


def sysupdate_tick(live):
    """Rückgabe: läuft gerade ein Systemupdate?"""
    try:
        import sysupdate as SU
    except Exception:
        return False
    try:
        SU.follow(applog)
        if SU.check_due() and time.time() - _su["check_t"] > 600:
            _su["check_t"] = time.time()
            threading.Thread(target=SU.check, kwargs={"log": applog}, daemon=True).start()
        running = SU.running()
        busy = scan_running() or cycle_running() or sat_pass_active()
        if SU.requested() and not running:
            p = None if busy else pass_within(1200)
            if not busy and not p:
                running = SU.start(applog)
            elif _su["note"] != "wait":
                _su["note"] = "wait"
                applog("INFO", "sysupdate", "sysupgrade_waiting",
                       reason=f"Überflug {p['name']}" if p else "Scan oder Überflug läuft")
        if SU.reboot_due() and not running:
            p = pass_within(1200)
            browser_live = live and not live_watch_on()
            if not (busy or p or browser_live):
                applog("WARN", "sysupdate", "reboot_after_update")
                import services as SV
                SV.reboot(applog, via="Systemupdate")
            elif _su["note"] != "reboot_wait":
                _su["note"] = "reboot_wait"
                applog("INFO", "sysupdate", "reboot_postponed",
                       reason="Live im Browser" if browser_live else f"Überflug {p['name']}" if p else "Scan oder Überflug läuft")
        return running
    except Exception as e:
        if _su["note"] != "err":
            _su["note"] = "err"
            applog("WARN", "sysupdate", "sysupdate_failed", error=f"{type(e).__name__}: {e}")
        return False


# ---------------------------------------------------------------- Zeitpläne
# Beginn und Ende eines Zeitfensters stehen im Protokoll; zu Beginn startet gleich ein Scan („kick“) – vor Live
# (Live hält kurz an und läuft danach auf derselben Frequenz weiter), nach einem Überflug. Weitere Scans im
# Fenster folgen dem normalen Takt und warten, solange Live läuft. Zustand im RAM: übersteht einen Neustart
# des Zeitplaners (kein zweiter Scan im selben Fenster), ein Neustart des Pi stößt im Fenster erneut einen an.
_sched = {"id": None, "name": None, "kick": False, "loaded": False, "yield_t": 0.0}


def _sched_file():
    return _RD.path("schedule_state.json")


def schedule_now():
    """Gerade gültiger Zeitplan (mit dem Gerät, das wirklich steckt) oder None."""
    try:
        st = json.loads(SETTINGS.read_text(encoding="utf-8"))
        from devices import detect_hardware, device_choice, resolve_device
        import scan_plan as SP
        d = dict(st)
        # Hardware höchstens jede Minute neu erkennen (startet sonst alle 10 s Prozesse)
        d["active_device"] = resolve_device(device_choice(st), detect_hardware(max_age=60))
        return SP.active_schedule(d)
    except Exception:
        return None


_idle = {"on": False}


def scan_not_needed(sched):
    """Ist – laut Zeitplan oder Auswahl – nur „Satelliten“ gewählt? Dann startet kein Scan: Überflüge nimmt der
    Zeitplaner ohnehin von selbst auf, der Lauf suchte auf 0 Frequenzen (1.8.285). Steht beim Wechsel einmal im Protokoll."""
    try:
        from scan_plan import only_sats
        bands = sched.get("bands") if sched else json.loads(SETTINGS.read_text(encoding="utf-8")).get("selected_bands")
        on = only_sats(bands)
    except Exception:
        return False
    if on and not _idle["on"]:
        applog("INFO", "scheduler", "scan_not_needed", reason="nur Satelliten gewählt")
        (BASE / "data" / "scan_postponed.json").unlink(missing_ok=True)
    _idle["on"] = on
    return on


def schedule_tick(sc):
    """Fensterwechsel erkennen und protokollieren; zu Beginn eines Fensters einen Scan vormerken."""
    if not _sched["loaded"]:
        _sched["loaded"] = True
        try:
            old = json.loads(_sched_file().read_text(encoding="utf-8"))
            _sched.update(id=old.get("id"), name=old.get("name"), kick=bool(old.get("kick")))
        except Exception:
            pass
    sid = sc.get("id") if sc else None
    if sid == _sched["id"]:
        return
    if _sched["id"]:
        applog("INFO", "scheduler", "schedule_end", name=_sched["name"])
    if sc:
        applog("INFO", "scheduler", "schedule_start", name=sc.get("name"), bands=sc.get("bands"), until=sc.get("to"),
               tz=sc.get("tz", "local"))
    _sched.update(id=sid, name=sc.get("name") if sc else None, kick=bool(sc), yield_t=0.0)
    _sched_save()


def _sched_save():
    try:
        _sched_file().write_text(json.dumps({"id": _sched["id"], "name": _sched["name"], "kick": _sched["kick"]}),
                                 encoding="utf-8")
    except OSError:
        pass


def schedule_live_yield():
    """Live für den ersten Scan im Zeitfenster um den Stick bitten. True = Bitte steht (in 10 s erneut prüfen)."""
    yf = BASE / "data" / "live_yield.json"
    try:
        mine = yf.exists() and json.loads(yf.read_text(encoding="utf-8")).get("why") == "beacon"   # Bakenrunde: geht vor (1.8.243)
    except (OSError, ValueError):
        mine = False
    if not yf.exists() or mine:
        yf.write_text(json.dumps({"why": "schedule", "name": _sched["name"], "t": time.time()}), encoding="utf-8")
        _sched["yield_t"] = time.time()
        applog("INFO", "scheduler", "schedule_live_yield", name=_sched["name"])
    elif _sched["yield_t"] and time.time() - _sched["yield_t"] > 120:
        # Live gibt den Stick nicht frei (Webserver hängt?): diesen Fensterbeginn auslassen statt ewig zu warten
        applog("WARN", "scheduler", "schedule_kick_skipped", name=_sched["name"], reason="Live gab den Stick nicht frei")
        yf.unlink(missing_ok=True)
        _sched.update(kick=False, yield_t=0.0)
        _sched_save()
        return False
    return True


def schedule_scan_started():
    """Der Scan zum Fensterbeginn läuft: Live darf nach dessen Ende weitermachen."""
    yf = BASE / "data" / "live_yield.json"
    try:
        y = json.loads(yf.read_text(encoding="utf-8"))
        if y.get("why") == "schedule":
            y["started"] = time.time()
            yf.write_text(json.dumps(y), encoding="utf-8")
    except (OSError, ValueError):
        pass
    _sched.update(kick=False, yield_t=0.0)
    _sched_save()


# ---------------------------------------------------------------- Satelliten
SAT_PID = BASE / "data" / "sat_pass.pid"
_sat = {"checked": 0.0, "key": None, "passes": [], "started": set(), "postponed": None, "problem": None, "procs": [],
        "pending": {}, "blocked": {}}


def selected_satellites():
    try:
        st = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return [], ""
    _sat["prio"] = st.get("sat_prio") or {}
    try:
        from scan_plan import effective_settings
        st = effective_settings(st)                 # aktiver Zeitplan bestimmt auch die Satelliten
    except Exception:
        pass
    if "Satelliten" not in (st.get("selected_bands") or []):
        return [], st.get("my_locator", "")
    # Das gewählte Gerät steht für die angeschlossene Antenne: Satelliten nur, wenn es der
    # RTL-SDR ist (auch wenn der Stick steckt, hängt bei gewählter PMSDR die KW-Antenne dran)
    try:
        from devices import detect_hardware, device_choice, resolve_device
        if resolve_device(device_choice(st), detect_hardware()) == "pmsdr":   # „automatisch“: der Stick ist mit dabei
            if _sat.get("device_note") != "pmsdr":
                applog("INFO", "scheduler", "satellite_paused", reason="PMSDR gewählt – Antenne am Stick nicht angeschlossen")
            _sat["device_note"] = "pmsdr"
            return [], st.get("my_locator", "")
    except Exception:
        pass
    _sat["device_note"] = "rtlsdr"
    seg = (st.get("selected_segments") or {}).get("Satelliten") or ["all"]
    import satellites as SAT
    ids = [s["id"] for s in SAT.SATELLITES] if "all" in seg else [x for x in seg if x in SAT.BY_ID]
    return ids, st.get("my_locator", "")


def _alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(") ", 1)[1][0] not in "ZX"      # Zombie zählt nicht
    except Exception:
        return False


def sat_pass_active():
    try:
        return _alive(int(SAT_PID.read_text()))
    except Exception:
        return False


def restore_if_pending():
    """Im Dashboard bestätigte Wiederherstellung einspielen, sobald der Stick frei ist; danach Webserver und
    Scheduler neu starten (systemd startet beide wieder: Restart=always), damit alles mit dem neuen Stand läuft."""
    try:
        import backup as BK
        if not BK.PENDING.exists():
            return
        lines = []
        if not BK.apply_pending(log=lines.append):
            return
        applog("WARN", "scheduler", "restore_done", detail=" · ".join(lines)[:400])
        try:                                     # Sicherung von einem anderen Pi: den angesteckten Stick übernehmen
            import sticks as STK
            import notices as NT
            ad = STK.adopt_after_restore()
            if ad:
                new, old = ad
                lab_new = f"{new.get('product') or 'Stick'} {new.get('serial') or ''}".strip()
                lab_old = f"{(old or {}).get('product') or 'Stick'} {(old or {}).get('serial') or ''}".strip()
                NT.event("stick", "info", "hardware", f"Nach dem Einspielen: {lab_new} als Haupt-Stick übernommen",
                         f"Die Sicherung kannte {lab_old} als Haupt-Stick, der hier nicht steckt. Angesteckt ist nur "
                         f"{lab_new} – er ist jetzt Haupt-Stick, {lab_old} bleibt mit seinen Einstellungen als Reserve eingetragen.")
                applog("INFO", "scheduler", "restore_stick_adopted", new=new.get("serial"), old=(old or {}).get("serial"))
        except Exception as e:
            applog("WARN", "scheduler", "restore_stick_adopt_failed", error=f"{type(e).__name__}: {e}")
    except Exception as e:
        applog("ERROR", "scheduler", "restore_failed", error=f"{type(e).__name__}: {e}")
        try:
            BK.PENDING.unlink(missing_ok=True)
        except Exception:
            pass
        return
    import signal as _sig
    for d in Path("/proc").iterdir():                        # Webserver beenden – systemd startet ihn neu
        if d.name.isdigit():
            try:
                if any(a.endswith("webapp.py") for a in (d / "cmdline").read_bytes().decode(errors="replace").split("\0")):
                    os.kill(int(d.name), _sig.SIGTERM)
            except Exception:
                pass
    os._exit(0)                                              # Scheduler neu (systemd)


_health = {"t": 0.0}


def health_tick():
    """Einmal je Minute: Gesundheitsprüfungen (Neustart, Sticks, Speicherkarte, Strom, Dienste, Software)."""
    if time.time() - _health["t"] < 60:
        return
    _health["t"] = time.time()
    try:
        import health
        health.run_all()
    except Exception as e:
        applog("WARN", "scheduler", "health_failed", error=f"{type(e).__name__}: {e}")
    publish_tick()


_pub = {"th": None}


def publish_tick():
    """SSTV-Bilder auf die Webseite (bin/publish.py) – in einem eigenen Faden: ein langsamer Upload darf die
    Hauptschleife (Überflüge, Wächter) nie aufhalten."""
    th = _pub["th"]
    if th is not None and th.is_alive():
        return
    import threading

    def run():
        try:
            import publish
            publish.tick(log=applog)
        except Exception as e:
            applog("WARN", "scheduler", "publish_failed", error=f"{type(e).__name__}: {e}")
    _pub["th"] = threading.Thread(target=run, name="publish", daemon=True)
    _pub["th"].start()


WATCHDOG_S = 600              # Überflug-Prozess so lange nach dem geplanten Ende noch da -> beenden


def sat_watchdog():
    """Ein Überflug-Prozess, der lange nach seinem geplanten Ende noch läuft (Stick hängt, rtl_sdr liefert
    nichts), hält sonst den Stick für alle folgenden Überflüge und Scans fest – so geschehen mit der ISS in
    der Nacht zum 26.10. (sieben Stunden). Erst SIGTERM an die ganze Prozessgruppe (flock, sat_pass.py,
    rtl_sdr – die Auswertung nach dem Abkoppeln läuft in einer eigenen Sitzung und bleibt unberührt),
    nach 15 s SIGKILL."""
    try:
        pid = int(SAT_PID.read_text())
    except Exception:
        return
    if not _alive(pid):
        return
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")
        until = float(args[args.index("--until") + 1])
    except Exception:
        return
    over = time.time() - until
    if over < WATCHDOG_S:
        return
    import signal as _sig
    w = _sat.setdefault("watchdog", {})
    if pid not in w:
        w[pid] = time.time()
        applog("ERROR", "scheduler", "satellite_watchdog", pid=pid, over_min=round(over / 60),
               action="SIGTERM", hint="Überflug-Prozess lief weit über das geplante Ende – Stick hing")
        try:
            import notices as NT
            NT.event("watchdog", "warn", "satellite", "Hängender Überflug beendet",
                     f"Eine Satellitenaufnahme lief {round(over / 60)} min über ihr Ende hinaus (Stick lieferte "
                     "keine Daten mehr) und wurde beendet, damit Scans und Überflüge weiterlaufen.",
                     fix="Kommt das öfter vor: USB-Kabel/Netzteil prüfen, Stick an einen USB-2-Port.")
        except Exception:
            pass
        try:
            os.killpg(pid, _sig.SIGTERM)
        except OSError:
            pass
    elif time.time() - w[pid] > 15:
        applog("ERROR", "scheduler", "satellite_watchdog", pid=pid, action="SIGKILL")
        try:
            os.killpg(pid, _sig.SIGKILL)
        except OSError:
            pass
        w[pid] = time.time() + 3600                          # nicht jede Runde erneut


def next_passes():
    """Plan alle 10 min neu rechnen – sofort, wenn sich Auswahl oder Locator ändern."""
    ids, loc = selected_satellites()
    key = (tuple(ids), loc, json.dumps(_sat.get("prio") or {}, sort_keys=True), _sat.get("device_note"))
    if time.time() - _sat["checked"] < 600 and key == _sat["key"]:
        return _sat["passes"]
    _sat["checked"], _sat["key"] = time.time(), key
    if not ids:
        _sat["passes"] = []
        return []
    try:
        import satellites as SAT
        from devices import detect_hardware
        # past_s: laufende Überflüge behalten ihre echte Aufgangszeit (und damit ihren Schlüssel),
        # auch wenn der Plan mitten im Überflug neu gerechnet wird
        res = SAT.upcoming(ids, loc, hours=8, past_s=1800, prio=_sat.get("prio"))
        # geplant wird je Aufnahme (eine Aufnahme kann mehrere Satelliten mitschneiden)
        _sat["passes"] = [dict(key=r["key"], keys=r["keys"], name=r["name"], channels=r["channels"],
                               rec_start=r["start"], rec_end=r["end"], prio=r["prio"], max_el=r["max_el"],
                               status="shared" if len(r["keys"]) > 1 else "single")
                          for r in res.get("recordings", [])]
        prob = res.get("problem")
        if prob and prob != _sat["problem"]:
            applog("WARN", "scheduler", "satellite_problem", problem=prob)
        _sat["problem"] = prob
        # Satelliten ohne mögliche Bahnrechnung (meist verglüht): übersprungen, ein Hinweis statt Fehler im Plan
        inv = res.get("invalid") or []
        names = ", ".join(sorted(x["name"] for x in inv))
        try:
            import notices as NT
            if inv:
                NT.raise_("sat_invalid", "warn", "satellite", f"Keine Bahnrechnung für {names}",
                          f"Für {names} passen die Bahndaten nicht mehr ({', '.join(sorted({x['text'] for x in inv}))}). "
                          "Er wird bei der Planung übersprungen, alle anderen Satelliten laufen normal weiter.",
                          fix="Unter Scan → Satelliten → Auswahl abwählen, oder neue Bahndaten holen („Bahndaten jetzt "
                              "holen“) – vielleicht hat der Satellit eine neue Nummer.", notify=False)
            else:
                NT.clear("sat_invalid")
        except Exception:
            pass
        if names and names != _sat.get("invalid"):
            applog("WARN", "scheduler", "satellite_invalid", satellites=names, codes=[x["code"] for x in inv])
        _sat["invalid"] = names
        if not detect_hardware()["rtlsdr"]["present"]:
            if _sat["problem"] != "nesdr":
                applog("WARN", "scheduler", "satellite_problem", problem="RTL-SDR nicht angeschlossen – keine Aufnahme")
            _sat["problem"] = "nesdr"
            _sat["passes"] = []
    except Exception as e:
        import traceback
        applog("WARN", "scheduler", "satellite_failed", error=f"{type(e).__name__}: {e}",
               where=traceback.format_exc().strip().splitlines()[-3:])
        _sat["passes"] = []
    return _sat["passes"]


def typical_scan_seconds():
    """Wie lange dauert der nächste Scan? Damit kein wichtiger Überflug einen Scan abbrechen muss, vorsichtig
    geschätzt: das Längste aus (a) dem längsten der letzten 5 Läufe (+15 %, das Weiter-Aufnehmen schwankt) und
    (b) der Schätzung des Dashboards für die aktuelle Bandauswahl (data/scan_estimate.json, nur bei neuer Dauer oder einmal am Tag geschrieben).
    Früher: Median der letzten 5 – nach einem Wechsel auf lange Kurzwellen-Scans viel zu kurz."""
    best = 120.0
    try:
        db = sqlite3.connect(DB, timeout=5)
        rows = [r[0] for r in db.execute("SELECT duration_s FROM run WHERE status='success' AND duration_s > 0 "
                                         "ORDER BY id DESC LIMIT 5")]
        db.close()
        if rows:
            best = max(best, max(rows) * 1.15)
    except Exception:
        pass
    try:
        est = json.loads((BASE / "data" / "scan_estimate.json").read_text(encoding="utf-8"))
        if time.time() - float(est.get("t", 0)) < 7 * 86400 and est.get("seconds"):
            best = max(best, float(est["seconds"]) * 1.2)
    except Exception:
        pass
    return best


def scan_starving(interval):
    """Kam seit langem kein Scan mehr dran (viele Bildsatelliten hintereinander)? Dann scannen,
    auch wenn ein Bildsatellit kurz danach kommt – er wird dann eben übersprungen."""
    last = last_scan_time()
    if last is None:
        return True
    limit = max(30 * 60, 3 * max(interval, 1) * 60)
    return (datetime.now(timezone.utc) - last[0]).total_seconds() > limit


def stop_running_scan(reason):
    """Stick für einen Überflug freimachen. Erst freundlich: data/scan_yield – der Scanner prüft das zwischen den
    Schritten und in langen Aufnahmen und beendet sich binnen 1–2 s, das bisher Gefundene wird noch ausgewertet
    (ohne Stick). Erst wenn er nach 20 s noch nicht frei ist: SIGTERM an die ganze Prozessgruppe des Laufs,
    dann SIGKILL, dann übrig gebliebene rtl_sdr aufräumen."""
    import os
    import signal
    yf = BASE / "data" / "scan_yield"
    yf.write_text(reason, encoding="utf-8")
    applog("INFO", "scheduler", "scan_yield_requested", reason=reason)
    t0 = time.time()
    try:
        for _ in range(40):
            if not scan_running():
                applog("INFO", "scheduler", "scan_yielded", reason=reason, seconds=round(time.time() - t0, 1))
                return True
            time.sleep(0.5)
        pid = None
        try:
            pid = int((BASE / "data" / "scan.pid").read_text())
        except Exception:
            pass
        for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
            if pid:
                try:
                    os.killpg(os.getpgid(pid), sig)          # run_cycle läuft in eigener Sitzung (start_new_session)
                except (ProcessLookupError, PermissionError, OSError):
                    pass
            for _ in range(wait * 2):
                if not scan_running():
                    break
                time.sleep(0.5)
            if not scan_running():
                break
        try:
            import devices as DV
            n = len(DV.kill_orphan_rtl() or [])
        except Exception:
            n = 0
        applog("WARN", "scheduler", "scan_stopped", reason=reason, forced=True, orphans=n,
               seconds=round(time.time() - t0, 1))
        return not scan_running()
    finally:
        yf.unlink(missing_ok=True)


def start_sat_pass(p):
    """True, wenn der Überflug erledigt ist (gestartet oder endgültig übersprungen);
    False = Stick noch belegt, im nächsten Durchlauf (10 s) erneut versuchen."""
    import satellites as SAT
    if p["key"] in _sat["started"]:
        return True
    if live_active_now() or beacon_active():
        # Live (im Browser oder als Dauerwache) oder die Bakenrunde (1.8.243): um den Stick bitten – der Webserver hält Live an und macht nach
        # dem Überflug auf derselben Frequenz weiter. Rangfolge: Überflug > Zeitplan > Live > normaler Scan
        yf = BASE / "data" / "live_yield.json"
        try:
            y = json.loads(yf.read_text(encoding="utf-8")) if yf.exists() else {}
        except (OSError, ValueError):
            y = {}
        if y.get("sat") != p["name"]:
            # bis zum Ende der Aufnahme (rec_end) – die Planeinträge haben kein „los“; das führte während einer
            # Dauerwache zu „KeyError: 'los'“ alle 10 s und der Überflug wurde nicht aufgenommen (1.8.109)
            until = float(p.get("rec_end") or p.get("los") or time.time() + 900) + 30
            yf.write_text(json.dumps({"why": "sat", "until": until, "sat": p["name"]}), encoding="utf-8")
            applog("INFO", "scheduler", "satellite_live_yield", sat=p["name"])
            _sat.setdefault("yield_t", {})[p["key"]] = time.time()
        elif time.time() - _sat.get("yield_t", {}).get(p["key"], time.time()) > 120:
            _sat["started"].add(p["key"])                    # Live gibt den Stick nicht frei: auslassen
            yf.unlink(missing_ok=True)
            applog("WARN", "scheduler", "satellite_skipped", sat=p["name"], reason="Live gab den Stick nicht frei")
            for k in p.get("keys", [p["key"]]):
                SAT.write_result(k, state="skipped", error="Live gab den Stick nicht frei")
            return True
        return False                                         # in 10 s erneut – dann ist der Stick frei
    if sat_pass_active():
        return False
    if not bg_release("Überflug " + str(p.get("name") or "")):   # Hintergrund-Suche gibt den Stick her (1.8.229)
        return False
    try:
        import housekeeping as HK
        if HK.disk_full():
            _sat["started"].add(p["key"])
            applog("WARN", "scheduler", "satellite_skipped", sat=p["name"], reason="Speicherkarte fast voll")
            for k in p.get("keys", [p["key"]]):
                SAT.write_result(k, state="skipped", error="Speicherkarte fast voll")
            return True
    except ImportError:
        pass
    if scan_running():
        if p["prio"] <= SAT.OPPORTUNISTIC_PRIO:
            return False                # Bildsatelliten: nur bei freiem Stick, Scan nicht abbrechen
        now = time.time()
        if now > p["rec_start"] + 0.5 * (p["rec_end"] - p["rec_start"]):
            # schon über die Hälfte vorbei: den laufenden Scan nicht für einen Rest opfern
            _sat["started"].add(p["key"])
            applog("INFO", "scheduler", "satellite_skipped", sat=p["name"], reason="Scan lief, Überflug schon zur Hälfte vorbei")
            for k in p.get("keys", [p["key"]]):
                SAT.write_result(k, state="skipped", error="Scan lief, Überflug schon zur Hälfte vorbei")
            return True
        stop_running_scan(f"Überflug {p['name']}")
    if scan_running():
        return False
    _sat["started"].add(p["key"])
    applog("INFO", "scheduler", "satellite_start", sat=p["name"], channels=p["channels"], max_el=p["max_el"],
           plan=p["status"])
    # -w statt -n: die Sperre ist manchmal nur einen Augenblick belegt (Statusabfrage des Dashboards,
    # vorheriger Überflug gibt den Stick gerade frei) – dann warten statt den Überflug still zu verlieren
    cmd = ["/usr/bin/flock", "-w", "30", str(LOCK), "python3", str(BASE / "bin" / "sat_pass.py"),
           "--sats", ",".join(p["channels"]), "--until", str(p["rec_end"]),
           # „--keys=…“ statt „--keys …“: Satelliten ohne NORAD-Nummer (noch nicht katalogisiert, z. B. HC1PX = -2)
           # haben Schlüssel mit Minus am Anfang – getrennt geschrieben hielt argparse das für eine Option und die
           # Aufnahme startete nie („expected one argument“)
           "--keys=" + ",".join(p.get("keys", [p["key"]]))]
    logcap.cap(BASE / "log" / "satellite.log")
    with open(BASE / "log" / "satellite.log", "a", encoding="utf-8") as out:
        pr = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    SAT_PID.write_text(str(pr.pid))
    _sat["procs"] = [x for x in _sat["procs"] if x.poll() is None] + [pr]   # beendete abholen
    _sat["pending"][p["key"]] = (pr, time.time(), p)
    return True


def check_started_passes():
    """Ist ein gestarteter Überflug gleich wieder beendet, ohne aufzunehmen (Sperre nicht bekommen,
    Stick belegt)? Dann erneut versuchen, solange das Fenster offen ist – sonst mit Grund vermerken."""
    import satellites as SAT
    for key, (pr, t, p) in list(_sat["pending"].items()):
        rc = pr.poll()
        res = (SAT.read_results() or {}).get(key) or {}
        if res.get("state") in ("running", "evaluating", "done", "error", "cancelled"):
            del _sat["pending"][key]                    # läuft bzw. lief – in Ordnung
            continue
        if rc is None:
            continue
        del _sat["pending"][key]
        if time.time() < p["rec_end"] - 60:
            _sat["started"].discard(key)                # noch Zeit: im nächsten Durchlauf neu starten
            applog("WARN", "scheduler", "satellite_retry", sat=p["name"], rc=rc)
        else:
            for k in p.get("keys", [key]):
                SAT.write_result(k, state="skipped", error="Stick war belegt – Aufnahme konnte nicht starten")


for _d in ("data", "log", "recordings", "reports"):              # frische Installation
    (BASE / _d).mkdir(parents=True, exist_ok=True)
_cfg = BASE / "config" / "scanner.json"                          # lokale Kopie des Bandplans anlegen
if not _cfg.exists() and (BASE / "config" / "scanner.default.json").exists():
    import shutil
    shutil.copy(BASE / "config" / "scanner.default.json", _cfg)
log("Scheduler gestartet")
try:
    import sysmon as SYSMON                                       # Verlauf für den Reiter „System“
    _sysmon = SYSMON.Sampler()
except Exception:
    _sysmon = None

# systemd-Wächter: jede Runde (alle 10 s) „lebt“ melden – hängt die Schleife länger als WatchdogSec (5 min),
# startet systemd den Zeitplaner neu (Hinweis „Zeitplaner wurde neu gestartet“)
try:
    import sdnotify as _sdn
    _sdn.notify("READY=1")
except Exception:
    _sdn = None


def _stopped(signum, frame):
    """Sauber beendet (Herunterfahren, Neustart, Update): vermerken – nach dem nächsten Start unterscheidet die
    Neustart-Meldung so zwischen „heruntergefahren“ und „Strom weg oder abgestürzt“."""
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        (BASE / "data" / "clean_stop.json").write_text(json.dumps({"t": time.time(), "boot": boot}))
    except OSError:
        pass
    sys.exit(0)


try:
    import signal as _signal
    _signal.signal(_signal.SIGTERM, _stopped)
except Exception:
    pass
# nach Stromausfall/Absturz: erst einmal nichts von selbst starten (bin/powerhold.py, 1.8.78)
try:
    import powerhold as PH
    PH.decide_at_boot(applog)
except Exception as _e:
    PH = None
    applog("WARN", "scheduler", "powerhold_failed", error=f"{type(_e).__name__}: {_e}")
_held_note = [None]


_pause_note = [None]


def scans_paused():
    """Scans im Takt ausgesetzt (Antwortbot !pause, data/scan_pause.json, 1.8.226)? Abgelaufen: Datei und Hinweis weg."""
    pf = BASE / "data" / "scan_pause.json"
    p = False
    if pf.exists():
        try:
            p = float(json.loads(pf.read_text(encoding="utf-8")).get("until") or 0) > time.time()
        except Exception:
            p = False
        if not p:
            pf.unlink(missing_ok=True)
            try:
                import notices as NT
                NT.clear("scan_pause", "Pause abgelaufen")
            except Exception:
                pass
    if p != _pause_note[0]:
        if _pause_note[0] is not None or p:
            applog("INFO", "scheduler", "scans_paused" if p else "scans_resumed")
        _pause_note[0] = p
    return p


def held():
    """Angehalten bis zur Freigabe? Einmal protokollieren, wenn sich das ändert."""
    try:
        h = bool(PH and PH.active())
    except Exception:
        h = False
    if h != _held_note[0]:
        if _held_note[0] is not None or h:
            applog("INFO", "scheduler", "held" if h else "hold_ended")
        _held_note[0] = h
    return h


try:                                                            # Datenbank-Schreibzähler (1.8.168, Diagnose)
    import dbwatch as _DBW
    _DBW.install("scheduler")
except Exception:
    _DBW = None
_dbw_saved = [time.time()]
try:                                                            # freien Speicher zurückgeben (1.8.198, siehe memtune)
    import memtune as _MT
except Exception:
    _MT = None
while True:
    if _sdn:
        _sdn.notify("WATCHDOG=1")
    if _MT:
        _MT.trim(min_gap_s=60)
    if _DBW and time.time() - _dbw_saved[0] >= 600:
        _dbw_saved[0] = time.time()
        _DBW.save_ram("scheduler")
    try:
        try:
            _RD.touch(_RD.path("scheduler.heartbeat"))          # im RAM: schont die Speicherkarte
        except OSError:
            pass                                                # nie die ganze Runde (Überflüge, Scans) verlieren
        if _sysmon:
            try:
                _sysmon.tick()
            except Exception as exc:                              # Verlauf darf den Zeitplaner nie stören
                if not _sat.get("sysmon_err"):
                    applog("WARN", "scheduler", "sysmon_failed", error=f"{type(exc).__name__}: {exc}")
                _sat["sysmon_err"] = True
        # SDR-Sticks: neue erkennen und melden (alle 30 s), Tuner-Typ im Leerlauf abfragen
        if time.time() - _sat.get("sticks_t", 0) > 30:
            _sat["sticks_t"] = time.time()
            try:
                import sticks as STK
                STK.sync()
                if not sat_pass_active() and not live_active_now() and not scan_running() and not beacon_active():
                    STK.probe_tuners()
            except Exception as exc:
                if not _sat.get("sticks_err"):
                    applog("WARN", "scheduler", "sticks_failed", error=f"{type(exc).__name__}: {exc}")
                _sat["sticks_err"] = True

        # Angefordert, aber kein Lauf gestartet (z. B. run_cycle.sh gleich wieder beendet): nach 3 min zurücksetzen
        try:
            _rs = json.loads((_RD.status_file()).read_text(encoding="utf-8"))
            if _rs.get("state") == "queued" and not TRIGGER.exists() and not cycle_running():
                _age = (datetime.now(timezone.utc) - datetime.fromisoformat(_rs.get("updated_at"))).total_seconds()
                if _age > 180:
                    applog("WARN", "scheduler", "scan_request_stale", age_s=round(_age))
                    _status_back("Angeforderter Scan ist nicht gestartet – bitte erneut starten (Details im Protokoll)")
        except Exception:
            pass

        # manueller Scan (eine Anforderung, die vor einem Neustart liegen blieb, verfällt nach 10 min)
        if TRIGGER.exists():
            try:
                _age = time.time() - TRIGGER.stat().st_mtime
                TRIGGER.unlink()
            except FileNotFoundError:
                _age = 0
            if _age > 600:
                applog("INFO", "scheduler", "trigger_expired", age_min=round(_age / 60))
                continue_trigger = False
            else:
                continue_trigger = True
        else:
            continue_trigger = False
        if continue_trigger:
            if live_active_now():
                applog("WARN", "scheduler", "trigger_ignored", reason="live")
                _status_back("Scan nicht gestartet – Live-Empfang läuft (Live hat Vorrang vor einem Scan). "
                             "Live beenden, dann erneut starten.")
            else:
                _manual["since"] = time.time()
        manual_tick()

        # automatischer Scan: „alle N min“ von Start zu Start; dauert ein Scan länger,
        # folgt der nächste nach MIN_PAUSE_S
        last = last_scan_time()
        interval = interval_minutes()
        sched = schedule_now()
        schedule_tick(sched)
        due = False
        if interval == 0:
            due = False
        elif last is None:
            due = True
        else:
            started, finished = last
            now = datetime.now(timezone.utc)
            due = ((now - started).total_seconds() >= interval * 60
                   and (now - finished).total_seconds() >= MIN_PAUSE_S)

        if due and scan_not_needed(sched):
            due = False                                  # nur „Satelliten“ gewählt: der Scan liefe leer (1.8.285)
        hold = held()
        if hold:
            due = False                                  # nach Stromausfall angehalten: kein Scan im Takt
        if scans_paused():
            due, hold = False, True                      # per !pause ausgesetzt (1.8.226): auch kein Scan zu Zeitplan-Beginn
        # Satellitenüberflug (Vorrang vor dem Scan). Wer bei Überschneidungen wann aufnimmt,
        # steht schon im Plan (satellites.make_plan).
        check_started_passes()
        sat_watchdog()
        scan_watchdog()
        restore_if_pending()
        health_tick()
        for key, (bp, why) in list(_sat["blocked"].items()):       # Fenster vorbei, nie gestartet
            if key in _sat["started"]:
                del _sat["blocked"][key]
            elif time.time() >= bp["rec_end"] - 60:
                del _sat["blocked"][key]
                _sat["started"].add(key)
                import satellites as SAT
                applog("WARN", "scheduler", "satellite_skipped", sat=bp["name"], reason=why)
                for k in bp.get("keys", [key]):
                    SAT.write_result(k, state="skipped", error=why)
        now_t = time.time()
        soon = None
        import satellites as SAT
        scan_s = typical_scan_seconds() + 30          # ein Scan, der jetzt startet, wäre bis dann fertig
        starving = scan_starving(interval)
        for p in ([] if hold else next_passes()):        # angehalten: keine Überflüge
            if p["key"] in _sat["started"]:
                continue
            if p["rec_start"] <= now_t < p["rec_end"] - 60:
                arm = sat_arm_wait()
                if arm > 0:
                    # Bedenkzeit nach dem Einschalten/Ändern der Satelliten: noch nichts unterbrechen
                    if _sat.get("arm_note") != p["key"]:
                        _sat["arm_note"] = p["key"]
                        applog("INFO", "scheduler", "satellite_arming", sat=p["name"], wait_s=round(arm))
                    _sat["blocked"][p["key"]] = (p, "Bedenkzeit nach Änderung der Satellitenauswahl")
                    break
                if not start_sat_pass(p):
                    # Stick noch belegt: Grund merken, damit „nicht aufgenommen“ nicht unerklärt bleibt
                    why = ("vorheriger Überflug nahm noch auf" if sat_pass_active()
                           else "Scan lief (Bildsatelliten nur bei freiem Stick)" if p["prio"] <= SAT.OPPORTUNISTIC_PRIO
                           else "Stick belegt")
                    _sat["blocked"][p["key"]] = (p, why)
                break
            if now_t < p["rec_start"]:
                wait = p["rec_start"] - now_t
                if p["prio"] > SAT.OPPORTUNISTIC_PRIO:
                    # wichtige Überflüge: keinen Scan mehr starten, der nicht vorher fertig wird
                    if wait < max(300, scan_s):
                        soon = p
                    break
                # Bildsatelliten (nur bei freiem Stick): ebenso, außer es kam schon lange kein Scan mehr dran
                if wait < scan_s and not starving:
                    soon = p
                    break
        if due and soon:
            try:
                (BASE / "data" / "scan_postponed.json").write_text(json.dumps(
                    {"name": soon["name"], "until": soon["rec_end"], "start": soon["rec_start"]}))
            except OSError:
                pass
            if _sat["postponed"] != soon["key"]:
                _sat["postponed"] = soon["key"]
                applog("INFO", "scheduler", "scan_postponed", reason=f"Überflug {soon['name']} in "
                       f"{max(0, int((soon['rec_start'] - now_t) // 60))} min")
            due = False
        if due and sat_pass_active():
            due = False
        # Speicherkarte fast voll (housekeeping im Webserver): keine neuen Scans
        try:
            import housekeeping as HK
            if due and HK.disk_full():
                if not _sat.get("disk_note"):
                    applog("ERROR", "scheduler", "scan_skipped_disk_full")
                _sat["disk_note"] = True
                due = False
            elif not HK.disk_full():
                _sat["disk_note"] = False
        except Exception:
            pass

        live_lock = BASE / "data" / "live.lock"
        live = live_lock.exists() and (time.time() - live_lock.stat().st_mtime) < 120
        trx_lock = BASE / "data" / "live_trx.lock"                # Live über das Funkgerät: Scans laufen weiter (1.8.229)
        live_trx = trx_lock.exists() and (time.time() - trx_lock.stat().st_mtime) < 120
        beacon = beacon_active()                                  # Bakenrunde mit dem Stick (1.8.243): Scans warten
        # Systemupdates (bin/sysupdate.py): wöchentlich prüfen, auf Wunsch einspielen, wenn frei; nachts neu starten
        su_running = sysupdate_tick(live or live_trx or beacon)
        sstv_alert_tick()
        if su_running:
            due = False                                  # während des Updates keine neuen Scans (Überflüge laufen)
        # Beginn eines Zeitfensters: gleich scannen (nicht erst im normalen Takt), notfalls Live kurz anhalten.
        # Ein Überflug, der bald kommt oder läuft, geht vor (soon/sat_pass_active oben); automatischer Scan aus: nie
        kick = bool(_sched["kick"] and sched and interval and not su_running and not hold)
        if kick and scan_not_needed(sched):               # Zeitplan nur mit Satelliten: nichts zu scannen, Live läuft weiter
            kick = False
            _sched.update(kick=False, yield_t=0.0)
            _sched_save()
        if kick and not soon and not sat_pass_active() and not scan_running() and not cycle_running():
            try:
                import housekeeping as HK
                full = HK.disk_full()
            except Exception:
                full = False
            if not full:
                if live or beacon:
                    schedule_live_yield()                    # Live/Bakenrunde hält an – nächste Runde ist der Stick frei
                elif bg_release("Zeitplan"):                 # Hintergrund-Suche gibt die Geräte her (1.8.229)
                    (BASE / "data" / "scan_postponed.json").unlink(missing_ok=True)
                    applog("INFO", "scheduler", "scan_start", reason="schedule", schedule=_sched["name"])
                    if run_scan(sched.get("id")):
                        schedule_scan_started()
                    due = False
        if due and not scan_running() and not cycle_running() and not live and not beacon and bg_release("Scan"):
            (BASE / "data" / "scan_postponed.json").unlink(missing_ok=True)
            applog("INFO", "scheduler", "scan_start", reason="interval", interval_min=interval)
            run_scan(sched.get("id") if sched else None)

        time.sleep(10)

    except Exception as exc:
        import traceback
        applog("ERROR", "scheduler", "loop_exception", error=f"{type(exc).__name__}: {exc}",
               where=traceback.format_exc().strip().splitlines()[-2:])
        time.sleep(10)
