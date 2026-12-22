#!/usr/bin/env python3
"""Regelmäßige Prüfungen (vom Scheduler einmal je Minute) – Ergebnis sind Hinweise (notices.py).

  Neustart des Systems   Boot-Kennung geändert -> Ereignis „System neu gestartet“ (mit Laufzeit davor)
  Sticks                 angesteckt / abgezogen / gewechselt (Seriennummer), Haupt-Stick fehlt
  Speicherkarte          Kernel-Meldungen (mmc, EXT4-fs error, I/O error), Dateisystem nur lesbar,
                         Platz knapp, ungewöhnlich hohe Schreiblast auf einer SD-Karte
  Strom / Wärme          Unterspannung, Drosselung (vcgencmd), Temperatur
  System                 Prozess vom Kernel beendet (Speicher voll), Uhr nicht synchron, Dienst neu gestartet
  Software               Dekoder/Programme fehlen, Bahndaten veraltet
Das Kernel-Protokoll liest `journalctl -k` (Benutzer in der Gruppe adm); geht das nicht, wird das
einmal als Hinweis gemeldet und die übrigen Prüfungen laufen weiter.
   python3 bin/health.py        einmal alle Prüfungen ausführen und das Ergebnis zeigen
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "bin"))
import notices as NT  # noqa: E402

STATE = BASE / "data" / "health_state.json"
KERNEL_PATTERNS = [
    (re.compile(r"mmc\d.*(error|timeout|CRC)|mmcblk\d.*error", re.I), "storage", "error", "Speicherkarte meldet Fehler"),
    (re.compile(r"EXT4-fs error|EXT4-fs warning.*error|Remounting filesystem read-only", re.I), "storage", "error",
     "Dateisystem meldet Fehler"),
    (re.compile(r"(Buffer )?I/O error.*(dev|sector)|blk_update_request: I/O error|(FAT|exFAT)-fs \(\w+\): .*(error|failed|read-only)", re.I),
     "storage", "error", "Lese-/Schreibfehler auf einem Laufwerk"),
    # 1.8.201: Speichergrenze eines Dienstes (cgroup) – nur dieser Dienst ist betroffen, der Pi läuft weiter
    (re.compile(r"Memory cgroup out of memory|CONSTRAINT_MEMCG", re.I), "system", "warn",
     "Speichergrenze eines Dienstes erreicht – Prozess beendet"),
    (re.compile(r"Out of memory: Kill|oom-kill:|Killed process \d+", re.I), "system", "error",
     "Speicher voll – der Kernel hat einen Prozess beendet"),
    (re.compile(r"Under-?voltage detected", re.I), "system", "warn", "Unterspannung erkannt"),
]


def _state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(st):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE)


def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except Exception as e:
        return -1, str(e)


# ---------------------------------------------------------------- Neustart
def reboot_cause(prev_boot, last_alive, data=None, consume=True):
    """Warum lief der Pi neu an? („planned“, via) aus dem Dashboard/der Notfallseite, („clean“, None) sauber
    heruntergefahren (Befehl, Update), („unclean“, None) ohne Herunterfahren – Strom weg oder Absturz, (None, None)
    unbekannt (erster Start mit dieser Version)."""
    data = data or BASE / "data"
    try:
        pr = json.loads((data / "planned_reboot.json").read_text())
        if consume:                                   # powerhold fragt vorher nach, ohne den Vermerk zu verbrauchen
            (data / "planned_reboot.json").unlink(missing_ok=True)
        if not last_alive or pr.get("t", 0) >= last_alive - 900:
            return "planned", pr.get("via") or "Dashboard"
    except (OSError, ValueError):
        pass
    try:
        cs = json.loads((data / "clean_stop.json").read_text())
    except (OSError, ValueError):
        return None, None
    if cs.get("boot") == prev_boot and (not last_alive or cs.get("t", 0) >= last_alive - 180):
        return "clean", None
    return "unclean", None


def check_reboot(st):
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        up = float(Path("/proc/uptime").read_text().split()[0])
    except OSError:
        return
    prev = st.get("boot_id")
    if prev and prev != boot:
        import timefmt as TF
        last = st.get("alive")
        dur = ""
        if last and st.get("boot_time"):
            h = (last - st["boot_time"]) / 3600
            dur = f" Vorher lief er {h:.1f} h." if h < 72 else f" Vorher lief er {h / 24:.1f} Tage."
        cause, via = reboot_cause(prev, last)
        if cause == "planned" and str(via).startswith("Herunterfahren"):      # 1.8.256: Knopf „Pi herunterfahren“
            why = (" Er wurde über die Notfallseite heruntergefahren und wieder eingeschaltet." if via.endswith("Notfallseite")
                   else " Er wurde aus dem Dashboard heruntergefahren und wieder eingeschaltet.")
        elif cause == "planned":
            why = " Neustart nach einem Systemupdate." if via == "Systemupdate" else \
                f" Neustart aus {'der Notfallseite' if via == 'Notfallseite' else 'dem Dashboard'}."
        else:
            why = {"clean": " Er wurde ordnungsgemäß heruntergefahren.",
                   "unclean": " Er wurde nicht heruntergefahren – Strom weg oder abgestürzt."}.get(cause, "")
        # nur der Hinweis (keine Anleitung): mögliche Ursachen wie Stromschwankungen oder Kartenfehler stehen im Protokoll
        log_hint = "" if cause == "planned" else " Mögliche Ursachen (Stromschwankungen, Kartenfehler) stehen im Protokoll."
        NT.event("reboot", "info", "system", "System neu gestartet" + (" (geplant)" if cause == "planned" else ""),
                 f"Der Pi wurde neu gestartet (vor {up / 60:.0f} min), zuletzt erreichbar "
                 f"{TF.fmt(last) if last else 'unbekannt'}.{dur}{why}{log_hint}")
    st["boot_id"] = boot
    st["boot_time"] = time.time() - up
    st["alive"] = time.time()


# ---------------------------------------------------------------- Sticks
def check_sticks(st):
    try:
        import sticks as STK
        ov = STK.overview()
    except Exception as e:
        NT.raise_("sticks_scan", "warn", "hardware", "Sticks lassen sich nicht abfragen", f"{type(e).__name__}: {e}")
        return
    NT.clear("sticks_scan")
    now_present = {r["key"]: r for r in ov["sticks"] if r.get("present") and r.get("kind") == "rtl"}
    before = set(st.get("sticks_present") or [])
    if "sticks_present" in st:
        gone = st.setdefault("sticks_removed", {})
        for k in now_present.keys() - before:
            r = now_present[k]
            back = gone.pop(k, None)
            if back:                                      # derselbe Stick ist wieder da: „abgezogen“ erledigt sich
                try:
                    NT.ack(back["id"])
                except Exception:
                    pass
                mins = max(1, round((time.time() - back["t"]) / 60))
                NT.event("stick", "info", "hardware", f"Stick wieder angesteckt: {r['label']}",
                         f"Seriennummer {r.get('serial') or 'ohne'}, nach {mins} min wieder da, an {r.get('port') or '?'}.")
                continue
            NT.event("stick", "info", "hardware", f"Stick angesteckt: {r['label']}",
                     f"{r['label']}, Seriennummer {r.get('serial') or 'ohne'}, an {r.get('port') or '?'}"
                     + ("" if r.get("role") else (" – einziger Stick, wird benutzt." if r.get("in_use") else " – noch ohne Rolle, wird nicht benutzt.")),
                     fix="" if r.get("role") or r.get("in_use") else "Unter System → Geräte festlegen: Haupt-Stick, Reserve oder ignorieren.")
        for k in before - now_present.keys():
            reg = next((r for r in ov["sticks"] if r["key"] == k), {})
            ev = NT.event("stick", "warn" if reg.get("role") == "main" else "info", "hardware",
                          f"Stick abgezogen: {reg.get('label', k)}",
                          f"Seriennummer {reg.get('serial') or 'ohne'}" + (" – das war der Haupt-Stick." if reg.get("role") == "main" else ""))
            gone[k] = {"t": time.time(), "id": ev["id"]}
    st["sticks_present"] = sorted(now_present)
    # Zugriffsrechte: darf Hesperos DX die angesteckten Sticks öffnen? (sonst „usb_open error -3“)
    denied = [r for r in now_present.values() if r.get("node") and os.path.exists(r["node"])
              and not os.access(r["node"], os.R_OK | os.W_OK)]
    if denied:
        NT.raise_("stick_access", "error", "hardware", "Keine Zugriffsrechte auf den Stick",
                  ", ".join(f"{r['label']} ({r.get('serial') or 'ohne Seriennummer'}, {r['node']})" for r in denied)
                  + " – Hesperos DX darf ihn nicht öffnen, Scans und Live schlagen fehl („usb_open error -3“).",
                  fix="Die udev-Regel fehlt: im Dashboard unter System „Jetzt aktualisieren“ bzw. per SSH bin/update.sh "
                      "ausführen, danach den Stick einmal ab- und wieder anstecken.",
                  cmd="cd ~/HesperosDX && bin/update.sh")
    else:
        NT.clear("stick_access")
    main = next((r for r in ov["sticks"] if r.get("role") == "main"), None)
    fo = ov.get("failover")
    if main and not main.get("present") and fo:
        # Reserve springt ein: weiterarbeiten, nur Bescheid geben
        NT.clear("stick_main_missing")
        what = "Der angesteckte Stick" if fo.get("single") else "Die Reserve"
        NT.raise_("stick_failover", "info", "hardware",
                  (f"Anderer Stick wird benutzt: {fo['label']} {fo.get('serial') or ''}" if fo.get("single")
                   else f"Reserve-Stick springt ein: {fo['label']} {fo.get('serial') or ''}").strip(),
                  f"Der Haupt-Stick {main['label']} (Seriennummer {main.get('serial') or 'ohne'}) steckt nicht – Scan, "
                  f"Satelliten und Live laufen solange mit {fo['label']} (Seriennummer {fo.get('serial') or 'ohne'}, mit "
                  "dessen Verstärkung, ppm und Kurzwellen-Einstellung). Steckt der Haupt-Stick wieder, wird er "
                  "wieder benutzt.",
                  fix=f"{what} soll dauerhaft Haupt-Stick sein? Unter System → Geräte als Haupt-Stick festlegen.",
                  key="stick")
    else:
        NT.clear("stick_failover")
    if main and not main.get("present") and not fo:
        others = [r for r in now_present.values() if r["key"] != main["key"]]
        NT.raise_("stick_main_missing", "warn", "hardware", "Haupt-Stick fehlt",
                  f"{main['label']} (Seriennummer {main.get('serial') or 'ohne'}) steckt nicht. Scan, Satelliten "
                  "und Live auf VHF/UHF ruhen." + (f" Angesteckt ist: {', '.join(r['label'] + ' ' + (r.get('serial') or '') for r in others)}." if others else ""),
                  fix=("Stick gewechselt? Unter System → Geräte den angesteckten zum Haupt-Stick machen." if others
                       else "Stick anstecken oder USB-Verbindung prüfen."), key="stick")
    else:
        NT.clear("stick_main_missing")
    if main and main.get("present") and main.get("generic"):
        NT.raise_("stick_generic_serial", "info", "hardware", "Stick mit Allerwelts-Seriennummer",
                  f"{main['label']} hat die Seriennummer {main.get('serial')}. Mit einem zweiten Stick kann Hesperos DX "
                  "die beiden nicht sicher auseinanderhalten.",
                  fix="Unter System → Geräte „Seriennummer schreiben“ (vorher andere Sticks abziehen).", notify=False)
    else:
        NT.clear("stick_generic_serial")
    pend = [r for r in now_present.values() if r.get("role") is None and not r.get("in_use")]   # der einzige Stick läuft schon
    if pend:
        NT.raise_("stick_pending", "info", "hardware", "Neuer Stick wartet auf Zuordnung",
                  ", ".join(f"{r['label']} ({r.get('serial') or 'ohne'})" for r in pend),
                  fix="Unter System → Geräte eine Rolle wählen.", notify=False)
    else:
        NT.clear("stick_pending")


# ---------------------------------------------------------------- Kernel-Protokoll
_DISK_RX = re.compile(r"\b(sd[a-z]+|mmcblk\d+|nvme\d+n\d+)(?:p?\d+)?\b")


def _disk_of(line):
    """Laufwerk (sda, mmcblk0, nvme0n1), das eine Kernelmeldung nennt – ohne Partitionsnummer."""
    m = _DISK_RX.search(line)
    return m.group(1) if m else None


def _root_disk():
    try:
        import storage as STO
        return STO._root_disk()
    except Exception:
        return None


def check_kernel(st):
    """Neue Kernel-Meldungen seit dem letzten Lesestand (kernel_since) auswerten.
    1.8.205: jede Meldung genau einmal – der Lesestand kam zur Schonung der Karte nur alle 10 min in die Zustandsdatei,
    jeder Lauf (jede Minute) las ihn neu von dort und meldete dieselbe Zeile wieder (ein Abschuss → bis zu zehn
    Telegram-Nachrichten). Jetzt wird sofort gespeichert, wenn etwas gemeldet wurde (kernel_reported), und Zeilen bis
    zum Lesestand fallen sekundengenau weg (journalctl --since nimmt nur ganze Sekunden)."""
    known = st.get("kernel_since")
    since = known or (time.time() - 600)
    t0 = time.time()
    code, out = _run(["journalctl", "-k", "--no-pager", "-o", "short-unix", "--since", f"@{int(since)}"], timeout=15)
    if code != 0:
        NT.raise_("kernel_log", "info", "software", "Kernel-Protokoll nicht lesbar",
                  "Fehler der Speicherkarte und Speichermangel werden darum nicht erkannt.",
                  fix="Benutzer in die Gruppe adm aufnehmen und neu anmelden:", cmd=f"sudo usermod -aG adm {os.environ.get('USER', 'gmt')}",
                  notify=False)
        return
    NT.clear("kernel_log")
    seen, newest = {}, max(since, t0)
    for line in out.splitlines():
        try:
            ts = float(line.split(" ", 1)[0])
        except ValueError:
            ts = None
        if ts is not None:
            if known and ts <= known:                       # schon im letzten Lauf gelesen
                continue
            newest = max(newest, ts)
        for rx, area, level, title in KERNEL_PATTERNS:
            if rx.search(line):
                seen.setdefault(title, (area, level, []))[2].append(line.split(" ", 2)[-1][:200])
                break
    # Lese-/Schreibfehler eines anderen Laufwerks als dem System (USB-Stick für Sicherungen, USB-Festplatte) sind kein
    # Grund, die Speicherkarte zu tauschen: eigener Hinweis mit eigenem Rat
    t = "Lese-/Schreibfehler auf einem Laufwerk"
    if t in seen:
        rootd = _root_disk()
        other = [l for l in seen[t][2] if _disk_of(l) and _disk_of(l) != rootd]
        mine = [l for l in seen[t][2] if l not in other]
        if other:
            NT.event("usb_disk_io", "warn", "storage", "Lese-/Schreibfehler am USB-Datenträger",
                     f"{len(other)}× im Kernel-Protokoll, zuletzt: {other[-1]}",
                     fix="Die Speicherkarte ist nicht betroffen. Stick bzw. Festplatte abziehen und wieder anstecken – "
                         "Hesperos DX hängt ihn selbst neu ein. Tritt es öfter auf: über einen aktiven USB-Hub "
                         "anschließen, am PC prüfen oder einen anderen Stick nehmen.")
        if mine:
            seen[t] = (seen[t][0], seen[t][1], mine)
        else:
            del seen[t]
    for title, (area, level, lines) in seen.items():
        key = "storage" if area == "storage" else ("power" if "spannung" in title else None)
        fix = {"storage": "Sicherung herunterladen (System → Sicherung) und die Karte bald tauschen – "
                          "Fehler kündigen oft einen Ausfall an. Auf eine SSD umziehen: README „SD card or SSD“.",
               "system": ""}.get(area, "")
        if "Prozess beendet" in title:
            fix = "Im Systemverlauf den größten Prozess zu dieser Zeit ansehen; Webserver neu starten gibt Speicher frei."
        if "Speichergrenze" in title:
            fix = ("Der Dienst startet von selbst neu, der Rest des Pi lief weiter. Kommt das öfter vor: im Systemverlauf "
                   "nachsehen, welcher Prozess wächst, und die Diagnose schicken.")
        n = len(lines)
        if "Prozess beendet" in title:                  # je Abschuss mehrere Zeilen – gezählt werden die Abschüsse
            n = sum(1 for l in lines if re.search(r"Killed process \d+", l)) or n
        detail = f"{n}× im Kernel-Protokoll, zuletzt: {lines[-1]}"
        if "Speichergrenze" in title:
            svc = sorted({m.group(1) for l in lines for m in [re.search(r"task_memcg=/system\.slice/([\w.-]+)\.service", l)] if m})
            if svc:                                         # welcher Dienst – steht in der oom-kill-Zeile
                names = {"hesperosdx-web": "Webserver", "hesperosdx-scheduler": "Zeitplaner (Scans, Überflüge, Auswertung)",
                         "hesperosdx-rescue": "Notfall-Seite", "hesperosdx-mdns": "Name im Netz"}
                last = [l for l in lines if "Killed process" in l] or lines
                detail = f"{', '.join(names.get(x, x) for x in svc)} – {n}× im Kernel-Protokoll, zuletzt: {last[-1]}"
        if "Unterspannung" in title:
            fix = "Offizielles Netzteil 5,1 V/3 A verwenden, USB-Geräte über einen aktiven Hub versorgen."
        NT.event(key or ("oom" if "Prozess" in title else area), level, area, title, detail, fix=fix)
    st["kernel_since"] = newest
    if seen:                                                # gemeldet: Lesestand gleich speichern (zählt für _sig)
        st["kernel_reported"] = round(newest, 3)


# ---------------------------------------------------------------- Speicher, Strom, Uhr, Dienste
def check_card(st, card):
    """Gesundheit der Speicherkarte (1.8.192), zusätzlich zu den Kernel-Meldungen (check_kernel):
      * Fehlerzähler des Dateisystems (ext4) – steigt er, hat das Dateisystem Fehler bemerkt;
      * Verschleiß, wenn die Karte ihn meldet (eMMC: pre_eol_info 2/3, life_time ab 80 %)."""
    fe = card.get("fs_errors")
    if fe is not None:
        old = st.get("fs_errors_seen")
        if old is None:
            st["fs_errors_seen"] = fe                         # erster Blick: alte Fehler nur merken, nicht melden
        elif fe > old:
            NT.raise_("fs_errors", "warn", "storage", "Dateisystem meldet Fehler",
                      f"Das Dateisystem der Speicherkarte hat {fe - old} neue Fehler gezählt (insgesamt {fe}) – oft das "
                      "erste Zeichen einer müden Karte.",
                      fix="Sicherung prüfen bzw. jetzt sichern (System → Sicherung) und eine Ersatzkarte bereitlegen.", key="storage")
            st["fs_errors_seen"] = fe
    pe, lp = card.get("pre_eol"), card.get("life_pct")
    if (pe and pe >= 2) or (lp is not None and lp >= 80):
        NT.raise_("card_wear", "error" if (pe or 0) >= 3 or (lp or 0) >= 100 else "warn", "storage", "Speicherkarte verschlissen",
                  "Die Karte meldet " + ", ".join(x for x in (f"{lp} % ihrer Lebensdauer verbraucht" if lp is not None else "",
                                                               {2: "Reserve fast aufgebraucht", 3: "Reserve aufgebraucht"}.get(pe, "")) if x) + ".",
                  fix="Sicherung herunterladen und die Karte tauschen (oder auf eine SSD umziehen).", key="storage")
    elif pe is not None or lp is not None:
        NT.clear("card_wear")


def check_storage(st):
    ro = False
    try:
        for line in Path("/proc/mounts").read_text().splitlines():
            f = line.split()
            if len(f) > 3 and f[1] == "/" and "ro" in f[3].split(","):
                ro = True
    except OSError:
        pass
    if ro:
        NT.raise_("fs_readonly", "error", "storage", "Dateisystem nur noch lesbar",
                  "Das System-Laufwerk wurde schreibgeschützt eingehängt – meist nach Fehlern der Speicherkarte. "
                  "Aufnahmen, Datenbank und Einstellungen können nicht mehr gespeichert werden.",
                  fix="Sicherung herunterladen, Pi neu starten; tritt es wieder auf, Karte tauschen.", key="storage")
    else:
        NT.clear("fs_readonly")
    du = shutil.disk_usage(str(BASE))
    pct = 100 * (du.total - du.free) / du.total
    if pct >= 90:
        NT.raise_("disk_full", "error" if pct >= 97 else "warn", "storage", f"Speicher fast voll ({pct:.0f} %)",
                  f"Noch {du.free / 1e9:.1f} GB frei.", fix="System → Aufräumen: alte Treffer löschen.", key="storage")
    elif pct < 88:
        NT.clear("disk_full")
    try:
        import sysmon as SM
        sto = SM.storage_info()
        w = sto.get("written_24h_mb")
        if sto.get("kind") == "SD-Karte" and w and w > 20480:
            NT.raise_("sd_write_load", "warn", "storage", "Hohe Schreiblast auf der SD-Karte",
                      f"{w / 1024:.1f} GB in 24 h geschrieben – das verkürzt die Lebensdauer der Karte.",
                      fix="Auf eine SSD umziehen (README „SD card or SSD“) oder Aufnahmen seltener behalten.")
        elif w is not None and w < 15360:
            NT.clear("sd_write_load")
        check_card(st, sto.get("card") or {})
        swaps = sto.get("swap") or []
        if swaps and all(s["zram"] for s in swaps):
            tot = sum(s["size_mb"] for s in swaps)
            used = sum(s["used_mb"] for s in swaps)
            if tot and used >= 0.95 * tot:
                NT.raise_("zram_full", "warn", "system", "Arbeitsspeicher und zram voll",
                          f"{used} von {tot} MB zram belegt – als Nächstes muss der Kernel einen Prozess beenden.",
                          fix="Im Systemverlauf den größten Prozess ansehen; Webserver neu starten gibt Speicher frei.",
                          cmd="sudo systemctl restart hesperosdx-web")
            elif not tot or used < 0.8 * tot:
                NT.clear("zram_full")
    except Exception:
        pass


def check_power(st):
    code, out = _run(["vcgencmd", "get_throttled"], timeout=5)
    if code == 0 and "=" in out:
        try:
            v = int(out.strip().split("=")[1], 16)
        except ValueError:
            v = 0
        if v & 0x1:
            NT.raise_("undervoltage", "error", "system", "Unterspannung jetzt",
                      "Die Versorgung des Pi reicht gerade nicht – Sticks und Speicherkarte können ausfallen.",
                      fix="Offizielles Netzteil 5,1 V/3 A, kurzes dickes Kabel; USB-Geräte über einen aktiven Hub.",
                      key="power")
        else:
            NT.clear("undervoltage")
        if v & 0x4 or v & 0x8:
            NT.raise_("throttled", "warn", "system", "Pi gedrosselt", "Takt gesenkt (Unterspannung oder Hitze).",
                      fix="Kühlung und Netzteil prüfen.", key="power")
        else:
            NT.clear("throttled")
    try:
        import sysmon as SM
        t = SM.cpu_temp()
        if t and t >= 78:
            NT.raise_("hot", "warn", "system", f"Pi heiß ({t:.0f} °C)", "Ab 80 °C drosselt der Pi.",
                      fix="Kühlkörper oder Lüfter, Gehäuse belüften.", key="power")
        elif t and t < 72:
            NT.clear("hot")
    except Exception:
        pass


def check_clock(st):
    import ntpsync                                       # direkt beim Kernel statt timedatectl (1.8.167)
    if ntpsync.synced() is False:
        st.setdefault("ntp_bad_since", time.time())
        if time.time() - st["ntp_bad_since"] > 900:
            NT.raise_("ntp", "warn", "system", "Uhr nicht synchron",
                      "Satellitenzeiten und Doppler werden ungenau, FT8 dekodiert schlechter.",
                      fix="Internetverbindung prüfen; Zeitsynchronisation einschalten:", cmd="sudo timedatectl set-ntp true")
    else:
        st.pop("ntp_bad_since", None)
        NT.clear("ntp")


def check_services(st):
    for unit, name in (("hesperosdx-web", "Webserver"), ("hesperosdx-scheduler", "Zeitplaner"), ("hesperosdx-rescue", "Notfall-Seite")):
        code, out = _run(["systemctl", "show", unit, "-p", "NRestarts", "--value"], timeout=5)
        if code != 0 or not out.strip().isdigit():
            continue
        n = int(out.strip())
        prev = st.get(f"nrestarts_{unit}")
        if prev is not None and n > prev:
            NT.event("service", "warn", "system", f"{name} wurde neu gestartet",
                     f"Der Dienst {unit} hat sich beendet und wurde von systemd neu gestartet ({n - prev}×).",
                     fix="Im Protokoll kurz vor der Uhrzeit nach Fehlern sehen.")
        st[f"nrestarts_{unit}"] = n


def check_software(st):
    if (st.get("sw_checked") or 0) > time.time() - 3600:
        return                                                 # stündlich reicht
    st["sw_checked"] = time.time()
    missing = []
    if not shutil.which("rtl_sdr"):
        missing.append(("rtl-sdr", "Programm rtl_sdr fehlt – ohne geht kein RTL-Empfang", "sudo apt install -y rtl-sdr"))
    if not shutil.which("multimon-ng"):
        missing.append(("multimon-ng", "multimon-ng fehlt – APRS und POCSAG werden nicht dekodiert",
                        "sudo apt install -y multimon-ng"))
    try:
        cfgd = json.loads((BASE / "config" / "scanner.json").read_text(encoding="utf-8"))
    except Exception:
        cfgd = {}
    dec = Path(cfgd.get("ft8_decoder", str(Path.home() / "ft8_lib" / "decode_ft8"))).expanduser()
    if not dec.exists():
        missing.append(("ft8_lib", f"FT8-Dekoder fehlt ({dec}) – FT8/FT4 werden nicht dekodiert",
                        "cd ~ && git clone https://github.com/kgoba/ft8_lib && cd ft8_lib && make"))
    for mod, pkg in (("sgp4", "python3-sgp4"), ("scipy", "python3-scipy"), ("PIL", "python3-pil"), ("soundfile", "python3-soundfile")):
        try:
            __import__(mod)
        except ImportError:
            missing.append((mod, f"Python-Paket {mod} fehlt", f"sudo apt install -y {pkg}"))
    have = set()
    for nid, title, cmd in missing:
        have.add(nid)
        NT.raise_(f"sw_{nid}", "warn", "software", title, "", fix="Installieren:", cmd=cmd)
    for nid in ("rtl-sdr", "multimon-ng", "ft8_lib", "sgp4", "scipy", "PIL", "soundfile"):
        if nid not in have:
            NT.clear(f"sw_{nid}")
    try:
        # nach dem echten Abrufzeitpunkt (1.8.75 – vorher das Dateidatum, das auch ein fehlgeschlagener Versuch
        # erneuert: dann verschwand die Warnung, obwohl die Daten alt blieben) und nur, wenn Satelliten aufgenommen werden
        import satellites as SAT
        ts = SAT.tle_status()
        try:
            sat_on = "Satelliten" in (json.loads((BASE / "config" / "web_settings.json").read_text()).get("selected_bands") or [])
        except Exception:
            sat_on = True
        if sat_on and ts["fetched"] and time.time() - ts["fetched"] > 3 * 86400:
            tf = __import__('timefmt')
            nxt = f" Nächster Versuch {tf.hm(ts['next_try'])}." if ts.get("next_try") and ts["next_try"] > time.time() else ""
            NT.raise_("tle_old", "warn", "satellite", "Bahndaten veraltet",
                      f"Zuletzt geholt {tf.fmt(ts['fetched'])} – Überflugzeiten werden ungenau.{nxt}",
                      fix="Hesperos DX holt sie von selbst, sobald das Internet da ist. Sofort: Scan → Satelliten → "
                          "„Bahndaten jetzt holen“, oder auf dem Pi:",
                      cmd="cd ~/HesperosDX && python3 bin/satellites.py fetch")
        else:
            NT.clear("tle_old")
    except Exception:
        pass
    try:                                                       # Treiber und Kurzwelle des Haupt-Sticks
        import sdrcaps as SC
        import sticks as STK
        main = STK.effective_main()
        c = SC.caps(main) if main else None
        if c and c["hf"] == "upconverter" and not SC.hf_ok(main)[0]:
            # 1.8.273: RTL-SDR Blog V4/V4L – der Treiber des Pakets kennt den Stick (noch) nicht; einmal neu bauen
            NT.raise_("hf_driver", "info", "hardware", "Kurzwelle braucht einen neueren Treiber",
                      f"{c['model']}: der installierte rtl-sdr-Treiber kennt den eingebauten Aufwärtsmischer nicht – "
                      "ohne ihn stimmt der Stick auch oberhalb von 24 MHz ungenau ab.",
                      fix="Einmal den Treiber des RTL-SDR-Blog bauen (dauert auf dem Pi einige Minuten, danach Stick ab- "
                          "und wieder anstecken):", cmd="cd ~/HesperosDX && sudo bash bin/build_rtlsdr_blog.sh", notify=False)
        elif c and c["hf"] and c["hf"] != "upconverter" and not SC.tool_flags().get("rtl_sdr"):
            NT.raise_("hf_driver", "info", "hardware", "Treiber ohne Direktabtastung",
                      f"{c['model']} könnte Kurzwelle, der installierte Treiber aber nicht.",
                      fix="Paket rtl-sdr aktualisieren:", cmd="sudo apt update && sudo apt install -y rtl-sdr", notify=False)
        else:
            NT.clear("hf_driver")
    except Exception:
        pass


def internet_ok(timeout=3.0):
    """Erreicht der Pi das Internet? TCP-Verbindung zu öffentlichen Diensten (DNS/HTTPS) – eine genügt."""
    import socket
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443)):
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def check_internet(st):
    """Kein Internet: nach 15 min ein Hinweis (verschwindet von selbst); Ende des Ausfalls im Protokoll.
    Ohne Netz laufen Scan, Live, Satelliten und Dekoder weiter – es fehlen PSK Reporter, Mail/Push (werden
    nachgeschickt), Bahndaten und die Zeitsynchronisation."""
    if internet_ok():
        since = st.pop("offline_since", None)
        if since:
            NT.clear("internet")
            try:
                from applog import log
                log("INFO", "health", "internet_back", offline_min=round((time.time() - since) / 60))
            except Exception:
                pass
        return
    st.setdefault("offline_since", time.time())
    if time.time() - st["offline_since"] >= 900:
        NT.raise_("internet", "warn", "system",
                  f"Kein Internet seit {__import__('timefmt').hm(st['offline_since'])}",
                  "Scan, Live, Satelliten und Dekoder laufen weiter. Es fehlen: PSK Reporter (die Spots der letzten Stunde "
                  "werden nachgemeldet), Mail/Push (werden nachgeschickt), neue Bahndaten und die Zeitsynchronisation.",
                  fix="Router, WLAN bzw. Netzwerkkabel prüfen.", notify=False)


def net_state():
    """Aktuelle Verbindung: Schnittstelle, IPv4-Adresse, Gateway und dessen Hardware-Adresse (kennzeichnet das Netz –
    zwei Netze mit gleichem Adressbereich, etwa 192.168.178.x, unterscheiden sich an der Gateway-MAC)."""
    import re
    import subprocess as sp
    out = {"iface": None, "ip": None, "gw": None, "gwmac": None}
    try:
        r = sp.run(["ip", "-4", "route", "show", "default"], capture_output=True, text=True, timeout=5).stdout
        m = re.search(r"default via (\S+) dev (\S+)", r)
        if m:
            out["gw"], out["iface"] = m.group(1), m.group(2)
        a = sp.run(["ip", "-4", "-o", "addr", "show"] + (["dev", out["iface"]] if out["iface"] else []),
                   capture_output=True, text=True, timeout=5).stdout
        ips = [x for x in re.findall(r"inet (\d+\.\d+\.\d+\.\d+)/", a) if not x.startswith("127.")]
        out["ip"] = ips[0] if ips else None
        if out["gw"]:
            n = sp.run(["ip", "neigh", "show", out["gw"]], capture_output=True, text=True, timeout=5).stdout
            m = re.search(r"lladdr (\S+)", n)
            out["gwmac"] = m.group(1).lower() if m else None
    except Exception:
        pass
    return out


def _web_port():
    try:
        import re
        p = Path("/etc/systemd/system/hesperosdx-web.service")
        txt = (p if p.exists() else Path("/etc/systemd/system/hamscanpi-web.service")).read_text()
        m = re.search(r"webapp\.py\s+(\d+)", txt)
        return int(m.group(1)) if m else 8080
    except Exception:
        return 8080


def check_network(st):
    """Neue IP-Adresse oder anderes Netz (Pi mitgenommen, anderer Router): Hinweis mit der neuen Adresse – per
    Mail/Push, ohne Internet nachgeschickt, sobald es da ist. In einem anderen Netz zusätzlich die Frage, ob der
    Locator noch stimmt. Erst nach zwei gleichen Prüfungen hintereinander (kein Fehlalarm beim Neuverbinden)."""
    cur = net_state()
    if not cur["ip"]:
        return
    seen = st.get("net")
    if seen is None:                                         # erster Lauf: nur merken
        st["net"] = cur
        return
    same_net = (cur["gw"], cur["gwmac"]) == (seen.get("gw"), seen.get("gwmac")) or not cur["gwmac"] and cur["gw"] == seen.get("gw")
    if cur["ip"] == seen.get("ip") and same_net:
        st.pop("net_pending", None)
        return
    pend = st.get("net_pending")
    if pend != cur:                                          # erst beim zweiten gleichen Stand melden
        st["net_pending"] = cur
        return
    st.pop("net_pending", None)
    st["net"] = cur
    import socket
    port = _web_port()
    host = socket.gethostname()
    url = f"http://{cur['ip']}:{port}"
    try:                                                  # Name im Netz (hesperosdx.local oder der Rechnername)
        mname = json.loads((BASE / "data" / "mdns_state.json").read_text(encoding="utf-8")).get("name") or f"{host}.local"
    except Exception:
        mname = f"{host}.local"
    detail = (f"Dashboard: {url} · http://{mname}:{port} · Notfall-Seite: http://{cur['ip']}:{port + 1} "
              f"(über {cur['iface']}, Gateway {cur['gw']}).")
    fix = ""
    if not same_net:
        try:
            import json as _j
            loc = _j.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8")).get("my_locator", "")
        except Exception:
            loc = ""
        fix = (f"Anderes Netz – Standort gewechselt? Locator {loc or '(keiner)'} unter Einstellungen → Station anpassen, "
               f"sonst stimmen Überflugzeiten, Entfernungen und die Spots an PSK Reporter nicht.")
    if not same_net:                                     # das Dashboard fragt beim nächsten Aufruf nach dem Standort
        try:
            (BASE / "data" / "location_check.json").write_text(json.dumps(
                {"since": time.time(), "ip": cur["ip"], "old_ip": seen.get("ip"), "gw": cur["gw"], "iface": cur["iface"]}),
                encoding="utf-8")
        except OSError:
            pass
    NT.event("network", "info", "system", f"{'Neues Netzwerk' if not same_net else 'Neue IP-Adresse'}: {cur['ip']}",
             detail, fix=fix)
    try:
        from applog import log
        log("INFO", "health", "network_changed", ip=cur["ip"], iface=cur["iface"], gateway=cur["gw"],
            new_network=not same_net, old_ip=seen.get("ip"))
    except Exception:
        pass


def check_wifi_powersave(st):
    """Läuft der Pi über WLAN und schläft der WLAN-Chip zwischen den Paketen (Stromsparen), kommen Antworten gebündelt
    mit Sekunden Verspätung: Live ruckelt, das Dashboard meldet „Server nicht erreichbar“. Hinweis mit Abhilfe."""
    import subprocess as sp
    cur = st.get("net") or {}
    iface = cur.get("iface") or ""
    if not iface.startswith("wl"):
        NT.clear("wifi_powersave")
        return
    try:
        out = sp.run(["iw", "dev", iface, "get", "power_save"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return
    if "on" in out.lower().split(":")[-1]:
        NT.raise_("wifi_powersave", "warn", "system", "WLAN-Stromsparen ist an",
                  f"Der Pi hängt über WLAN ({iface}) am Netz, und der WLAN-Chip schläft zwischen den Paketen. Antworten "
                  "kommen dann gebündelt mit Sekunden Verspätung – Live ruckelt, oben steht immer wieder „Server nicht "
                  "erreichbar“.",
                  fix="Das Update schaltet es aus; sofort per Hand: sudo iw dev wlan0 set power_save off – "
                      "oder den Pi per Netzwerkkabel anschließen.",
                  cmd=f"sudo iw dev {iface} set power_save off")
    elif "off" in out.lower():
        NT.clear("wifi_powersave")


UPDATE_DAYS = (0, 1, 3, 7, 14, 30)


def update_days(settings=None):
    """Wie oft automatisch auf eine neue Version prüfen (Tage; 0 = nie). Vorgabe: täglich."""
    if settings is None:
        try:
            settings = json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
        except Exception:
            settings = {}
    try:
        d = int(settings.get("update_check_days", 1))
    except (TypeError, ValueError):
        d = 1
    return d if d in UPDATE_DAYS else 1


_upd = {"th": None}


def check_update(st):
    """Alle N Tage (Einstellung im System-Reiter) bei GitHub nachsehen; gibt es eine neuere Version, steht ein Hinweis
    da (und je nach Benachrichtigungen eine Mail/Push „Neue Version verfügbar“) – bis sie eingespielt ist.
    Die Abfrage läuft in einem eigenen Faden (bis ~35 s ohne Netz – die Hauptschleife darf keinen Überflug verpassen);
    entschieden wird nach dem zuletzt gespeicherten Stand. Klappt die Prüfung seit 3 Tagen nicht, steht ein Hinweis da:
    sonst bliebe ein Pi still auf einer alten Version (so geschehen)."""
    days = update_days()
    try:
        import housekeeping as HK
        cur = (BASE / "VERSION").read_text().strip()
    except Exception:
        return
    if days > 0 and not (_upd["th"] and _upd["th"].is_alive()):
        import threading

        def run():
            try:
                HK.update_check(max_age=days * 86400)
            except Exception:
                pass
        _upd["th"] = threading.Thread(target=run, name="update-check", daemon=True)
        _upd["th"].start()
    c = HK.update_check(cached_only=True)
    latest = c.get("latest")
    if latest and HK._vtuple(latest) > HK._vtuple(cur):
        if st.get("update_notified") != latest:                 # neue Version seit dem letzten Hinweis: neu melden
            NT.clear("update_available")
            st["update_notified"] = latest
        NT.raise_("update_available", "info", "software", f"Neue Version {latest} verfügbar",
                  f"Installiert ist {cur}. Die Änderungen stehen im CHANGELOG auf GitHub.",
                  fix="System → Version · Update → „Jetzt aktualisieren“ (wartet, bis kein Scan und kein Überflug läuft)",
                  key="update_available", notify=c.get("seen_by_hand") != latest)   # von Hand gefunden: keine Mail/Push
    elif latest:
        NT.clear("update_available")
    fs = c.get("fail_since")
    if days > 0 and c.get("error") and fs and time.time() - fs > 3 * 86400:
        import timefmt as TF
        ok = c.get("ok_at")
        NT.raise_("update_check_failed", "warn", "software", "Prüfung auf neue Versionen klappt nicht",
                  f"Seit {TF.fmt(fs)} erreicht der Pi GitHub nicht ({c['error'][:160]}). "
                  + (f"Zuletzt geklappt: {TF.fmt(ok)}. " if ok else "") + f"Installiert ist {cur} – neuere Versionen kämen so nie an.",
                  fix="Internet und Uhrzeit des Pi prüfen; System → Version · Update → „Auf neue Version prüfen“. Klappt es weiter nicht, "
                      "auf dem Pi von Hand aktualisieren:", cmd=f"cd {BASE} && bin/update.sh", key="update_check_failed")
    else:
        NT.clear("update_check_failed")


def check_wifi(st):
    """WLAN repariert sich selbst, Ausweich-WLANs, schwacher Empfang (bin/netheal.py)."""
    import netheal
    netheal.check(st, nt=NT)


def check_backup_target(st):
    """Gewählten USB-Stick nach dem Wiederanstecken einhängen, Netzwerkfreigabe nach einem Ausfall (bin/storage.py)."""
    import storage
    from applog import log
    storage.ensure(log=lambda lv, src, ev, **d: log(lv, src, ev, **d))


def check_auth(st):
    """Dashboard ohne Passwort: deutlicher Hinweis (seit 1.8.111 gelb statt blau – ging zwischen den anderen unter),
    ohne Benachrichtigung. Quittiert bleibt er still (gewolltes offenes Netz)."""
    import auth as AUTH
    if AUTH.enabled():
        NT.clear("auth_none", "Passwort gesetzt")
        return
    NT.raise_("auth_none", "warn", "system", "Dashboard ohne Passwort",
              "Jeder in deinem Netz kann Einstellungen ändern, WLAN eintragen, Updates starten und den Pi neu starten.",
              fix="Einstellungen → Zugangsschutz: Passwort setzen. Ist das so gewollt (abgeschottetes Netz), "
                  "den Hinweis quittieren – er kommt dann nicht wieder.", notify=False)


CHECKS = (check_reboot, check_auth, check_wifi, check_backup_target, check_internet, check_network, check_wifi_powersave, check_update, check_sticks, check_kernel, check_storage, check_power, check_clock, check_services,
          check_software)


ALIVE_SAVE_S = 600          # Lebenszeichen höchstens alle 10 min auf die Karte (sonst jede Minute geschrieben)


def _sig(st):
    """Zustand ohne die laufend wechselnden Werte – ändert er sich, wird gleich geschrieben. Lebenszeichen, Lesestand
    des Kernelprotokolls und die WLAN-Pegelreihe ändern sich jede Minute; sie kommen mit dem Lebenszeichen alle
    10 min auf die Karte (1.8.28 – vorher machten sie jede Minute einen Schreibvorgang)."""
    d = {k: v for k, v in st.items() if k not in ("alive", "boot_time", "kernel_since")}
    if isinstance(d.get("wifi"), dict):
        d["wifi"] = {k: v for k, v in d["wifi"].items() if k != "dbm"}
    return json.dumps(d, sort_keys=True, default=str)


def run_all():
    st = _state()
    before, alive_before = _sig(st), float(st.get("alive") or 0)
    for fn in CHECKS:
        try:
            fn(st)
        except Exception as e:
            try:
                from applog import log
                log("WARN", "health", "check_failed", check=fn.__name__, error=f"{type(e).__name__}: {e}")
            except Exception:
                pass
    st["alive"] = time.time()
    if _sig(st) != before or st["alive"] - alive_before >= ALIVE_SAVE_S:
        _save(st)
    try:
        import notify as N
        if not st.get("offline_since"):
            N.flush_outbox()                                   # ohne Internet aufgehobene Nachrichten
        N.flush_digest()
        N.log_send_due()
    except Exception:
        pass
    _backup_tick()


# Automatische Sicherung in einem eigenen Faden (1.8.191): sie dauert mit Hochladen leicht über 5 Minuten – lief sie
# im Takt des Zeitplaners mit, meldete der sich so lange nicht bei systemd, und dessen Wachhund (5 min) beendete ihn
# mitten in der Sicherung (9.12.: Neustart des Zeitplaners, Sicherung lief danach noch einmal).
_BK_THREAD = [None]


def _backup_tick():
    t = _BK_THREAD[0]
    if t is not None and t.is_alive():
        return                                                 # läuft noch

    def run():
        try:
            import backup as BK
            from applog import log as _log
            BK.auto_tick(log=_log)
        except Exception:
            pass
    import threading
    _BK_THREAD[0] = threading.Thread(target=run, daemon=True, name="autobackup")
    _BK_THREAD[0].start()


if __name__ == "__main__":
    run_all()
    print(json.dumps(NT.listing(), ensure_ascii=False, indent=1)[:4000])
