#!/usr/bin/env python3
"""Nach Stromausfall oder Absturz erst einmal alles anhalten (1.8.78).

Lief der Pi ohne Herunterfahren neu an (health.reboot_cause → „unclean“: Strom weg oder abgestürzt), startet Hesperos
DX nichts von selbst: kein Scan im Takt, kein Zeitplan, keine Überflug-Aufnahme, keine Dauerwache – bis jemand im
Dashboard „Weiterlaufen lassen“ drückt. Ein Neustart über die Knöpfe (Dashboard, Notfallseite, Systemupdate) oder ein
sauberes Herunterfahren läuft wie bisher weiter. Von Hand gestartete Scans und Live gehen immer (dann ist ja jemand da).

Einstellung „after_power_loss“: „hold“ (Vorgabe) oder „run“ (weiterlaufen wie früher).
Zustand: data/hold.json {since, boot, cause}; entschieden wird einmal je Systemstart (data/hold_checked.json), egal ob
der Zeitplaner oder der Webserver zuerst fragt.
"""
import fcntl
import json
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
HOLD = BASE / "data" / "hold.json"
CHECKED = BASE / "data" / "hold_checked.json"
LOCK = BASE / "data" / "hold.lock"
SETTINGS = BASE / "config" / "web_settings.json"
HEALTH = BASE / "data" / "health_state.json"


def _boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return None


def _read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(p)


def mode(settings=None):
    s = settings if settings is not None else _read(SETTINGS)
    return "run" if s.get("after_power_loss") == "run" else "hold"


def active():
    """Angehalten? {since, cause} oder None."""
    d = _read(HOLD)
    return d if d.get("since") else None


def decide_at_boot(log=None, notice=None, boot=None, cause_fn=None):
    """Einmal je Systemstart: nach einem unsauberen Neustart anhalten. Rückgabe: angehalten (bool)."""
    boot = boot or _boot_id()
    if not boot:
        return bool(active())
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if _read(CHECKED).get("boot") == boot:
            return bool(active())
        hs = _read(HEALTH)
        prev, last = hs.get("boot_id"), hs.get("alive")
        cause = None
        if prev and prev != boot:
            if cause_fn is None:
                import health
                cause_fn = health.reboot_cause
            try:
                cause = cause_fn(prev, last, consume=False)[0]
            except Exception:
                cause = None
        _write(CHECKED, {"boot": boot, "cause": cause, "t": time.time()})
        if cause is None:                                    # kein Neustart (nur Dienst neu) oder unbekannt
            return bool(active())
        if cause == "unclean" and mode() == "hold":
            _write(HOLD, {"since": time.time(), "boot": boot, "cause": cause})
            _say(log, notice, True, last)
            return True
        if active():                                          # gewollter Neustart: ein altes Anhalten erledigt sich
            HOLD.unlink(missing_ok=True)
            _clear(notice)
        return False


def _say(log, notice, held, last):
    if log:
        log("WARN", "powerhold", "held_after_power_loss", last_alive=last)
    try:
        nt = notice
        if nt is None:
            import notices as nt
        import timefmt as TF
        nt.raise_("power_hold", "warn", "system", "Nach Stromausfall angehalten",
                  "Der Pi lief ohne Herunterfahren neu an (Strom weg oder abgestürzt"
                  + (f", zuletzt erreichbar {TF.fmt(last)}" if last else "") + "). Scan im Takt, Zeitpläne, "
                  "Überflüge und Dauerwache ruhen, bis du sie freigibst. Von Hand starten geht weiter.",
                  fix="Dashboard → „Weiterlaufen lassen“ (oben). Abschalten: Einstellungen → Station → „Nach "
                      "Stromausfall oder Absturz“.")
    except Exception:
        pass


def _clear(notice):
    try:
        nt = notice
        if nt is None:
            import notices as nt
        nt.clear("power_hold", "freigegeben")
    except Exception:
        pass


def release(by="Dashboard", log=None, notice=None):
    """„Weiterlaufen lassen“. Rückgabe: war angehalten."""
    was = bool(active())
    HOLD.unlink(missing_ok=True)
    _clear(notice)
    if was and log:
        log("INFO", "powerhold", "hold_released", by=by)
    return was


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "release":
        print("freigegeben" if release("Kommandozeile") else "war nicht angehalten")
    else:
        print(json.dumps(active() or {"held": False}))
