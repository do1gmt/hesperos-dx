#!/usr/bin/env python3
"""Speicherverwaltung für die Dienste (1.8.201): die Speichergrenzen der Dienste (MemoryMax/MemorySwapMax) wirken nur,
wenn der Kernel seine Speicherverwaltung für Prozessgruppen (cgroup „memory“) an hat.

Raspberry Pi OS schaltet sie beim Start ab: die Firmware setzt cgroup_disable=memory in die Startzeile des Kernels
(aus dem Gerätebaum, nicht aus cmdline.txt). Ein Ausreißer – am 14.12.2026 der Webserver mit 1,1 GB – ließ dann den
ganzen Pi auslagern, bis der Kernel den größten Prozess beendete. Abhilfe der Raspberry-Pi-Entwickler: am Ende von
cmdline.txt cgroup_enable=memory anhängen – das spätere Wort gewinnt; wirkt nach dem nächsten Neustart.

    sudo python3 bin/memcg.py enable        (beim Update aus setup_system.sh) – Ausgabe: changed | already | active |
                                            not_needed | refused: <grund>
    python3 bin/memcg.py mark-reboot        Neustart vormerken (nachts von selbst, Hinweis im Dashboard)
    python3 bin/memcg.py status             für Anzeige und Diagnose

Vorsichtig, weil eine kaputte cmdline.txt den Pi nicht mehr starten lässt: nur eine einzige Zeile mit root= wird
angefasst, das Wort nur hinten angehängt, vorher eine Kopie cmdline.txt.hesperosdx-bak (die erste bleibt), geschrieben
über eine neue Datei, die dann die alte ersetzt, und danach noch einmal gelesen und verglichen.
"""
import json
import os
import sys
import time
from pathlib import Path

TOKEN = "cgroup_enable=memory"
CMDLINES = ("/boot/firmware/cmdline.txt", "/boot/cmdline.txt")
PROC_CMDLINE = "/proc/cmdline"
CONTROLLERS = "/sys/fs/cgroup/cgroup.controllers"
BACKUP_SUFFIX = ".hesperosdx-bak"
SERVICES = ("hesperosdx-web", "hesperosdx-scheduler")


def _read(p):
    try:
        return Path(p).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def cmdline_path(paths=CMDLINES):
    return next((p for p in paths if os.path.isfile(p)), None)


def active(controllers=CONTROLLERS):
    """Speicherverwaltung jetzt an? (cgroup v2: „memory“ unter den Controllern der Wurzel)"""
    return "memory" in (_read(controllers) or "").split()


def status(paths=CMDLINES, proc=PROC_CMDLINE, controllers=CONTROLLERS):
    """dict(active, disabled_by_boot, in_cmdline, pending, path) – pending: eingetragen, wirkt nach dem Neustart."""
    p = cmdline_path(paths)
    txt = _read(p) if p else None
    on = active(controllers)
    in_cmd = bool(txt) and TOKEN in txt.split()
    booted = (_read(proc) or "").split()
    ignored = TOKEN in booted and not on                      # schon damit gestartet und trotzdem aus: Kernel kann es nicht
    return {"active": on, "disabled_by_boot": "cgroup_disable=memory" in booted, "in_cmdline": in_cmd,
            "pending": in_cmd and not on and not ignored, "ignored": ignored, "path": p}


def enable(paths=CMDLINES, proc=PROC_CMDLINE, controllers=CONTROLLERS):
    """cmdline.txt ergänzen, wenn nötig. Rückgabe: changed | already | active | not_needed | refused: <grund>."""
    if active(controllers):
        return "active"
    booted = (_read(proc) or "").split()
    if "cgroup_disable=memory" not in booted:
        return "not_needed"                                   # kein Raspberry Pi OS bzw. anders abgeschaltet
    if TOKEN in booted:                                       # damit gestartet, trotzdem aus: kein Neustart mehr vormerken
        return "refused: der Kernel übergeht cgroup_enable=memory"
    p = cmdline_path(paths)
    if not p:
        return "refused: keine cmdline.txt gefunden"
    raw = _read(p)
    if raw is None:
        return "refused: cmdline.txt nicht lesbar"
    lines = [l for l in raw.splitlines() if l.strip()]
    if len(lines) != 1:
        return f"refused: cmdline.txt hat {len(lines)} Zeilen statt einer"
    line = lines[0]
    if "root=" not in line:
        return "refused: cmdline.txt ohne root= – unbekannter Aufbau"
    if TOKEN in line.split():
        return "already"
    new = line.rstrip() + " " + TOKEN + ("\n" if raw.endswith("\n") else "")
    bak = p + BACKUP_SUFFIX
    try:
        if not os.path.exists(bak):                           # die erste, unveränderte Fassung bleibt liegen
            with open(bak, "w", encoding="utf-8") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
        tmp = p + ".hesperosdx-new"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        try:
            fd = os.open(os.path.dirname(p) or ".", os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)
        except OSError:
            pass
    except OSError as e:
        return f"refused: {e}"
    if _read(p) != new:                                       # zur Sicherheit: was steht jetzt drin?
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(raw)
        except OSError:
            pass
        return "refused: Inhalt nach dem Schreiben anders – alte Fassung zurückgeschrieben"
    return "changed"


def mark_reboot():
    """Neustart vormerken: Hinweis „Neustart nötig“, nachts zur eingestellten Stunde von selbst (bin/sysupdate.py)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sysupdate as SU
    cur = SU.reboot_pending()
    if cur and cur.get("since", 0) >= SU.boot_time():
        return False                                          # schon einer vorgemerkt – der genügt
    SU._write(SU.REBOOT, {"since": time.time(), "reason": "Speichergrenze"})
    return True


def service_usage(units=SERVICES, root="/sys/fs/cgroup/system.slice"):
    """Je Dienst: Speicher, Auslagerung, Grenzen, Abschüsse (für Diagnose). Leer, wenn die Verwaltung aus ist."""
    out = {}
    for u in units:
        d = Path(root) / f"{u}.service"
        if not d.is_dir():
            continue
        r = {}
        for k in ("memory.current", "memory.swap.current", "memory.max", "memory.swap.max", "memory.peak"):
            v = _read(d / k)
            if v is not None:
                v = v.strip()
                r[k] = v if v == "max" else round(int(v) / 1048576, 1) if v.isdigit() else v
        ev = _read(d / "memory.events") or ""
        for line in ev.splitlines():
            k, _, v = line.partition(" ")
            if k in ("oom", "oom_kill", "max") and v.strip().isdigit():
                r["events." + k] = int(v)
        out[u] = r
    return out


def own_headroom(proc="/proc/self/cgroup", root="/sys/fs/cgroup"):
    """Wie viel der eigene Dienst unter seiner Speichergrenze noch belegen kann, in Bytes (1.8.204) – Dateicache, den
    der Kernel zurückholen kann, zählt als frei, Dateien im RAM-Ordner (tmpfs, „shmem“) nicht: die bleiben, bis sie
    gelöscht sind, und zählen zur Grenze des Dienstes, der sie schreibt. None: keine Grenze oder Verwaltung aus."""
    try:
        with open(proc, encoding="ascii") as f:
            rel = next(line.split("::", 1)[1].strip() for line in f if line.startswith("0::"))
    except (OSError, StopIteration, ValueError):
        return None
    d = Path(root) / rel.lstrip("/")
    mx, cur = (_read(d / "memory.max") or "").strip(), (_read(d / "memory.current") or "").strip()
    if not mx.isdigit() or not cur.isdigit():
        return None
    st = {}
    for line in (_read(d / "memory.stat") or "").splitlines():
        k, _, v = line.partition(" ")
        if v.strip().isdigit():
            st[k] = int(v)
    used = int(cur) - max(0, st.get("file", 0) - st.get("shmem", 0))
    return max(0, int(mx) - used)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "enable":
        print(enable())
    elif cmd == "mark-reboot":
        print("marked" if mark_reboot() else "already")
    else:
        print(json.dumps(dict(status(), services=service_usage()), ensure_ascii=False))
