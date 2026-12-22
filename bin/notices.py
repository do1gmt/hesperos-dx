#!/usr/bin/env python3
"""Hinweise für den Benutzer – an einer Stelle gesammelt (data/notices.json), im Dashboard oben als Zähler
und unter System → Hinweise mit Abhilfe, im Protokoll und – je nach Einstellung – per Mail/Push.

Zwei Arten:
  Zustand  (raise_/clear): besteht, solange die Ursache besteht – z. B. „Haupt-Stick fehlt“,
           „Dateisystem nur lesbar“. Wird gemeldet, wenn er neu auftritt, und als behoben vermerkt.
  Ereignis (event):        einmalig – z. B. „System neu gestartet“, „Stick gewechselt“, „Kartenfehler“.
           Bleibt sichtbar, bis er quittiert wird.

Jeder Hinweis: id, level (error|warn|info), area (Bereich), title, detail, fix (was tun), cmd (Befehl zum
Kopieren), first/last, count, active, acked, kind (state|event), key (Ereignisart für Benachrichtigungen).
"""
import fcntl
import json
import time
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "data" / "notices.json"
LOCK = BASE / "data" / "notices.lock"
KEEP_S = 7 * 86400                     # behobene/quittierte Hinweise so lange aufheben
AREAS = {"hardware": "Stick/Hardware", "storage": "Speicherkarte", "system": "System",
         "software": "Software", "satellite": "Satelliten", "scan": "Scan"}
LOG_LEVEL = {"error": "ERROR", "warn": "WARN", "info": "INFO"}


@contextmanager
def _locked():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d):
    tmp = FILE.with_suffix(".tmp")
    # kompakt (1.8.177): ohne Einrückung gut ein Drittel kleiner – die Datei wird bei jedem Hinweis ganz neu geschrieben
    tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(FILE)


def _log(rec, event):
    try:
        from applog import log
        log(LOG_LEVEL.get(rec["level"], "INFO"), "notice", event, id=rec["id"], area=rec["area"],
            title=rec["title"], detail=(rec.get("detail") or "")[:300])
    except Exception:
        pass


def _notify(rec):
    try:
        import notify as N
        N.notify_notice(rec)
    except Exception:
        pass


def raise_(nid, level, area, title, detail="", fix="", cmd="", key=None, notify=True):
    """Zustand setzen (oder auffrischen). Gemeldet wird nur beim Auftreten, nicht bei jeder Wiederholung."""
    now = time.time()
    with _locked():
        d = _load()
        r = d.get(nid)
        new = r is None or not r.get("active")
        if not new and (r.get("level"), r.get("area"), r.get("title"), r.get("detail"), r.get("fix"), r.get("cmd")) \
                == (level, area, title, detail, fix, cmd) and now - float(r.get("last") or 0) < 3600:
            return r                     # unverändert: nicht jede Minute auf die Speicherkarte schreiben
        if r is None:
            r = {"id": nid, "first": now, "count": 0, "kind": "state"}
        r.update(level=level, area=area, title=title, detail=detail, fix=fix, cmd=cmd, key=key or nid,
                 last=now, active=True, acked=False if new else r.get("acked", False),
                 en={"title": english(title), "detail": english(detail), "fix": english(fix)})
        if new:
            r["first"], r["count"] = now, r.get("count", 0) + 1
            r.pop("resolved", None)
        d[nid] = r
        _save(d)
    if new:
        _log(r, "notice_raised")
        if notify:
            _notify(r)
    return r


def clear(nid, note=""):
    """Zustand ist behoben."""
    with _locked():
        d = _load()
        r = d.get(nid)
        if not r or not r.get("active"):
            return
        r.update(active=False, resolved=time.time(), resolved_note=note)
        _save(d)
    try:
        from applog import log
        log("INFO", "notice", "notice_resolved", id=nid, title=r["title"], note=note or None)
    except Exception:
        pass


def event(key, level, area, title, detail="", fix="", cmd="", notify=True):
    """Einmaliges Ereignis – sichtbar bis zum Quittieren."""
    now = time.time()
    r = {"id": f"{key}_{int(now * 1000)}", "kind": "event", "key": key, "level": level, "area": area,
         "title": title, "detail": detail, "fix": fix, "cmd": cmd, "first": now, "last": now, "count": 1,
         "active": True, "acked": False,
         "en": {"title": english(title), "detail": english(detail), "fix": english(fix)}}
    with _locked():
        d = _load()
        d[r["id"]] = r
        _save(d)
    _log(r, "notice_event")
    if notify:
        _notify(r)
    return r


def ack(nid=None):
    """Quittieren: ein Hinweis oder (nid=None) alle. Zustände bleiben aktiv, bis die Ursache weg ist."""
    with _locked():
        d = _load()
        for k, r in d.items():
            if (nid is None or k == nid) and (not r.get("acked") or r.get("active") and r.get("kind") == "event"):
                r["acked"] = True
                if r.get("kind") == "event":
                    r["active"] = False
                    r["resolved"] = time.time()
        # 1.8.177: nur noch offene anfassen – vorher setzte „alle quittieren“ den Erledigt-Zeitpunkt auch bei längst
        # erledigten Ereignissen neu, so wurde keines je 7 Tage alt und die Datei wuchs immer weiter
        _save(d)


def listing():
    """Für das Dashboard: aktive zuerst (Fehler vor Warnungen), dann behobene der letzten 7 Tage."""
    now = time.time()
    with _locked():
        d = _load()
        # Ereignisse zählen ab ihrem Auftreten (1.8.177 – ihr Erledigt-Zeitpunkt wurde früher beim Quittieren immer
        # wieder neu gesetzt; so werden auch die alten aufgeräumt), Zustände ab dem Beheben
        old = [k for k, r in d.items() if not r.get("active")
               and now - (r.get("last", now) if r.get("kind") == "event" else r.get("resolved", r.get("last", now))) > KEEP_S]
        for k in old:
            d.pop(k)
        if old:
            _save(d)
    order = {"error": 0, "warn": 1, "info": 2}
    items = sorted(d.values(), key=lambda r: (not r.get("active"), r.get("acked", False),
                                              order.get(r.get("level"), 3), -r.get("last", 0)))
    unseen = [r for r in items if r.get("active") and not r.get("acked")]
    return {"items": items, "open": len(unseen),
            "worst": min((order.get(r["level"], 3) for r in unseen), default=None), "areas": AREAS}


def is_active(nid):
    return bool(_load().get(nid, {}).get("active"))


def active_title(nid):
    """Titel eines offenen Hinweises oder None (1.8.271)."""
    r = _load().get(nid) or {}
    return r.get("title") if r.get("active") else None


# ---------------------------------------------------------------- Englische Fassung der Hinweise
# Die Prüfungen schreiben deutsch; für die englische Oberfläche wird beim Anlegen eine englische Fassung
# daneben gelegt (r["en"]). Erst ganze Sätze, dann Muster mit Werten. Was nicht passt, bleibt deutsch.
import re as _re

EN_EXACT = {
    # 1.8.228
    "Frequenzpool: sucht SSTV": "Frequency pool: searching for SSTV",
    "Live hört die Frequenzen des Pools reihum ab und bleibt, wo SSTV läuft. Scans ruhen solange; Satellitenüberflüge unterbrechen kurz, danach geht es weiter.":
        "Live listens to the pool frequencies in turn and stays where SSTV is on. Scans pause meanwhile; satellite passes interrupt briefly, then it carries on.",
    "Beenden: Live → Frequenzpool → Stopp (oder Live → Stopp).": "To end: Live → Frequency pool → Stop (or Live → Stop).",
    # 1.8.231
    "Begleiteter Automatikbetrieb: Hesperos ruft CQ und antwortet nach deiner Bestätigung. Du musst an der Station sein; ohne Klick hört der Watchdog auf zu senden.":
        "Attended automatic mode: Hesperos calls CQ and replies after your confirmation. You must be at the station; without a click the watchdog stops transmitting.",
    "Stoppen: Live → SSTV senden → Automatikbetrieb → Stopp (oder ■ STOPP).": "To stop: Live → Send SSTV → Automatic mode → Stop (or ■ STOP).",
    # 1.8.229
    "Live hört die Frequenzen des Pools über das Funkgerät reihum ab und bleibt, wo SSTV läuft. Scans laufen weiter; die Hintergrund-Suche mit PMSDR und Stick hält dafür kurz an.":
        "Live listens to the pool frequencies in turn through the radio and stays where SSTV is on. Scans go on; the background search with PMSDR and stick pauses for them briefly.",
    "Live läuft über das Funkgerät ohne Browser weiter (nur die Dekoder). Scans und Satellitenüberflüge laufen nebenher weiter. Umstimmen nimmt die Dauerwache mit.":
        "Live keeps running through the radio without a browser (decoders only). Scans and satellite passes go on alongside. Retuning takes the watch along.",
    # 1.8.226
    "Per MeshCore-Befehl !pause. Überflüge, Live und die Dauerwache laufen weiter.":
        "By MeshCore command !pause. Passes, Live and the continuous watch go on.",
    "Früher weiter: !pause aus – oder diese Datei löschen: data/scan_pause.json":
        "Resume earlier: !pause aus – or delete this file: data/scan_pause.json",
    # 1.8.235
    "Live startet den Empfang alle 30 s neu. Solange wird nichts dekodiert, und der Frequenzpool steht.":
        "Live restarts reception every 30 s. Meanwhile nothing is decoded and the frequency pool stands still.",
    "Meist hängt der Stick am USB: direkt am Pi statt am Hub anstecken, kurzes Kabel mit Ferrit, Netzteil prüfen. Hilft das nicht, den Stick einmal kurz abziehen.":
        "Usually the stick is stuck on USB: plug it into the Pi directly instead of the hub, short cable with ferrite, check "
        "the power supply. If that does not help, unplug the stick briefly.",
    "Kabel und Hub prüfen, das Gerät einmal kurz abziehen.": "Check cable and hub, unplug the device briefly.",
    # 1.8.224
    "Meist steht ein eigener Sender zu nah. Die Verzerrung entsteht schon im Wandler – Software kann sie nicht mehr entfernen. Ein so starkes Signal kann den Eingang des Sticks beschädigen.":
        "Usually an own transmitter is too close. The distortion arises in the converter already – software cannot remove it any more. A signal this strong can damage the stick's input.",
    "Kurzwelle mit dem Stick (Direktabtastung) hat keine Verstärkung zum Senken: ein Dämpfungsglied (20–30 dB) zwischen Antenne und Stick, beim eigenen Senden die Antenne trennen oder eine Empfangsantenne weiter weg vom Sender.":
        "Shortwave with the stick (direct sampling) has no gain to lower: an attenuator (20–30 dB) between antenna and stick, disconnect the antenna while transmitting yourself, or a receive antenna further away from the transmitter.",
    "Verstärkung im Live-Kasten senken oder auf „automatisch“ stellen; beim eigenen Senden die Antenne trennen oder ein Dämpfungsglied (20–30 dB) davor.":
        "Lower the gain in the Live box or set it to “automatic”; disconnect the antenna while transmitting yourself or put an attenuator (20–30 dB) in front.",
    # 1.8.211
    "Probeprüfung der Sicherung: Fehler gefunden": "Backup test check: error found",
    "System → Sicherung → „Jetzt sichern“, danach „Jetzt probeweise prüfen“. Bleibt der Fehler: Sicherungsziel prüfen (Stick am PC prüfen, anderes Ziel wählen).":
        "System → Backup → “Back up now”, then “Check now as a test”. If the error stays: check the backup target (check the stick on a PC, choose another target).",
    # 1.8.86
    "Wavelog seit über einem Tag nicht erreichbar": "Wavelog not reachable for more than a day",
    "Adresse und Schlüssel unter Einstellungen → Dienste & Teilen → Logbuch (Wavelog) prüfen – läuft das Wavelog, und erreicht der Pi es im Netz?":
        "Check address and key under Settings → Services & sharing → Logbook (Wavelog) – is the Wavelog running, and can the Pi reach it on the network?",
    "Wavelog wieder erreichbar": "Wavelog reachable again",
    # 1.8.45
    "Kein Zugriff auf den Mesh-Node": "No access to the mesh node",
    "Benutzer in die Gruppe dialout aufnehmen und den Pi neu starten:": "Add the user to the group dialout and restart the Pi:",
    # 1.8.41
    "System → Systemupdates: „Jetzt neu starten“.": "System → System updates: “Restart now”.",
    "Scan → Bänder & Betriebsarten: „Satelliten“ einschalten.": "Scan → Bands & modes: switch on “Satellites”.",
    "Keine Zugriffsrechte auf den Stick": "No access rights to the stick",
    "Die udev-Regel fehlt: im Dashboard unter System „Jetzt aktualisieren“ bzw. per SSH bin/update.sh ausführen, danach den Stick einmal ab- und wieder anstecken.":
        "The udev rule is missing: run “Update now” under System in the dashboard or bin/update.sh via SSH, then unplug the stick once and plug it in again.",
    "Prüfung auf neue Versionen klappt nicht": "Checking for new versions does not work",
    "Internet und Uhrzeit des Pi prüfen; System → Version · Update → „Auf neue Version prüfen“. Klappt es weiter nicht, auf dem Pi von Hand aktualisieren:":
        "Check the Pi's internet and clock; System → Version · Update → “Check for new version”. If it still fails, update by hand on the Pi:",
    "Lese-/Schreibfehler am USB-Datenträger": "Read/write errors on the USB drive",
    "Die Speicherkarte ist nicht betroffen. Stick bzw. Festplatte abziehen und wieder anstecken – Hesperos DX hängt ihn selbst neu ein. Tritt es öfter auf: über einen aktiven USB-Hub anschließen, am PC prüfen oder einen anderen Stick nehmen.":
        "The SD card is not affected. Unplug the stick or disk and plug it in again – Hesperos DX mounts it again by itself. If it happens more often: connect it via a powered USB hub, check it on a PC or use another stick.",
    "Nichts zu tun, solange es einzelne sind. Bei vielen: Pi oder Router umstellen, anderen WLAN-Kanal im Router wählen oder ein Netzwerkkabel.":
        "Nothing to do as long as there are only a few. If there are many: move the Pi or the router, choose another Wi-Fi channel in the router, or use a network cable.",
    "Hesperos DX holt sie von selbst, sobald das Internet da ist. Sofort: Scan → Satelliten → „Bahndaten jetzt holen“, oder auf dem Pi:":
        "Hesperos DX fetches them by itself as soon as the internet is there. Right now: Scan → Satellites → “Fetch orbital elements now”, or on the Pi:",
    "Unter Scan → Satelliten → Auswahl abwählen, oder neue Bahndaten holen („Bahndaten jetzt holen“) – vielleicht hat der Satellit eine neue Nummer.":
        "Deselect it under Scan → Satellites → selection, or fetch new orbital elements (“Fetch orbital elements now”) – the satellite may have a new number.",
    "Dashboard → „Weiterlaufen lassen“ (oben). Abschalten: Einstellungen → Station → „Nach Stromausfall oder Absturz“.":
        "Dashboard → “Release” (top). To switch it off: Settings → Station → “After a power cut or crash”.",
    "Satellit verglüht": "satellite decayed", "Bahnelemente unbrauchbar": "orbital elements unusable",
    "Satellit unterhalb der Erdoberfläche": "satellite below the earth's surface",
    "Pi oder Router umstellen, einen WLAN-Repeater näher an den Pi bringen, oder ein Netzwerkkabel.":
        "Move the Pi or the router, bring a Wi-Fi repeater closer to the Pi, or use a network cable.",
    "Systemupdate fehlgeschlagen": "System update failed",
    "System → Systemupdates: Ablauf ansehen und erneut versuchen.": "System → System updates: look at the log and try again.",
    "System → Systemupdates: „System aktualisieren“ – startet, sobald kein Scan läuft.": "System → System updates: “Update system” – starts as soon as no scan is running.",
    "Raspberry Pi OS hat Aktualisierungen.": "Raspberry Pi OS has updates.",
    "Raspberry Pi OS hat Aktualisierungen – auch für Kernel/Firmware (danach Neustart).": "Raspberry Pi OS has updates – also for kernel/firmware (restart afterwards).",
    "Sicherungen ohne Zugangsdaten im Klartext": "Backups without credentials in plain text",
    "Die automatische Sicherung nimmt Mail-Passwort, Tokens und Zugangsschutz nicht mehr im Klartext mit.":
        "The automatic backup no longer includes mail password, tokens and access protection in plain text.",
    "Wer sie trotzdem in der Sicherung haben will: System → Sicherung → „Zugangsdaten verschlüsselt“ mit eigenem Passwort (auf eigenes Risiko).":
        "If you still want them in the backup: System → Backup → “credentials encrypted” with a password of your own (at your own risk).",
    "Dashboard ohne Passwort": "Dashboard without password",
    "Jeder in deinem Netz kann Einstellungen ändern, WLAN eintragen, Updates starten und den Pi neu starten.":
        "Anyone in your network can change settings, add Wi-Fi networks, start updates and restart the Pi.",
    "Einstellungen → Zugangsschutz: Passwort setzen. Ist das so gewollt (abgeschottetes Netz), den Hinweis quittieren – er kommt dann nicht wieder.":
        "Settings → Access protection: set a password. If this is intended (isolated network), acknowledge the notice – it will not come back.",
    "System neu gestartet": "System restarted", "System neu gestartet (geplant)": "System restarted (planned)", "Sticks lassen sich nicht abfragen": "Sticks cannot be queried",
    "Haupt-Stick fehlt": "Main stick missing", "Stick mit Allerwelts-Seriennummer": "Stick with a generic serial number",
    "Neuer Stick wartet auf Zuordnung": "New stick waiting for a role", "Kernel-Protokoll nicht lesbar": "Kernel log not readable",
    "Dateisystem nur noch lesbar": "File system is read-only", "Hohe Schreiblast auf der SD-Karte": "High write load on the SD card",
    "Arbeitsspeicher und zram voll": "Memory and zram full", "Keine Zugriffsrechte auf den Stick": "No access rights to the stick", "Name hesperosdx.local schon vergeben": "Name hesperosdx.local already taken", "Neue Adresse im Netz: hesperosdx.local": "New address in the network: hesperosdx.local", "WLAN-Stromsparen ist an": "Wi-Fi power saving is on", "Unterspannung jetzt": "Undervoltage now", "Pi gedrosselt": "Pi throttled",
    "Uhr nicht synchron": "Clock not synchronised", "Bahndaten veraltet": "Orbital elements outdated",
    "Kurzwelle braucht einen anderen Treiber": "HF needs a different driver", "Kurzwelle braucht einen neueren Treiber": "HF needs a newer driver", "Treiber ohne Direktabtastung": "Driver without direct sampling",
    "Hängender Überflug beendet": "Hanging pass ended", "Speicherkarte meldet Fehler": "SD card reports errors",
    "Dateisystem meldet Fehler": "File system reports errors", "Lese-/Schreibfehler auf einem Laufwerk": "Read/write errors on a drive",
    "Speicher voll – der Kernel hat einen Prozess beendet": "Out of memory – the kernel ended a process",
    "Speichergrenze eines Dienstes erreicht – Prozess beendet": "A service reached its memory limit – process ended",
    "Der Dienst startet von selbst neu, der Rest des Pi lief weiter. Kommt das öfter vor: im Systemverlauf nachsehen, welcher Prozess wächst, und die Diagnose schicken.":
        "The service restarts by itself, the rest of the Pi kept running. If it happens more often: look in the system history which process grows, and send the diagnostics.",
    "Unterspannung erkannt": "Undervoltage detected", "Automatische Sicherung fehlgeschlagen": "Automatic backup failed",
    "Programm rtl_sdr fehlt – ohne geht kein RTL-Empfang": "Program rtl_sdr missing – no RTL reception without it",
    "multimon-ng fehlt – APRS und POCSAG werden nicht dekodiert": "multimon-ng missing – APRS and POCSAG are not decoded",
    "Fehler der Speicherkarte und Speichermangel werden darum nicht erkannt.": "SD card errors and out-of-memory are therefore not detected.",
    "Das System-Laufwerk wurde schreibgeschützt eingehängt – meist nach Fehlern der Speicherkarte. Aufnahmen, Datenbank und Einstellungen können nicht mehr gespeichert werden.":
        "The system drive was mounted read-only – usually after SD card errors. Recordings, database and settings can no longer be saved.",
    "Die Versorgung des Pi reicht gerade nicht – Sticks und Speicherkarte können ausfallen.": "The Pi's power supply is not sufficient right now – sticks and SD card may fail.",
    "Takt gesenkt (Unterspannung oder Hitze).": "Clock reduced (undervoltage or heat).", "Ab 80 °C drosselt der Pi.": "From 80 °C the Pi throttles.",
    "Satellitenzeiten und Doppler werden ungenau, FT8 dekodiert schlechter.": "Satellite times and Doppler become inaccurate, FT8 decodes worse.",
    "Ohne Absicht neu gestartet? Netzteil und Unterspannung prüfen (System → Zustand).": "Restarted unintentionally? Check power supply and undervoltage (System → Status).",
    "Unter System → Geräte festlegen: Haupt-Stick, Reserve oder ignorieren.": "Set under System → Devices: main stick, spare or ignore.",
    "Stick gewechselt? Unter System → Geräte den angesteckten zum Haupt-Stick machen.": "Stick changed? Make the connected one the main stick under System → Devices.",
    "Stick anstecken oder USB-Verbindung prüfen.": "Plug in the stick or check the USB connection.",
    "Unter System → Geräte „Seriennummer schreiben“ (vorher andere Sticks abziehen).": "System → Devices “Write serial number” (unplug other sticks first).",
    "Unter System → Geräte eine Rolle wählen.": "Choose a role under System → Devices.",
    "Benutzer in die Gruppe adm aufnehmen und neu anmelden:": "Add the user to the adm group and log in again:",
    "Sicherung herunterladen (System → Sicherung) und die Karte bald tauschen – Fehler kündigen oft einen Ausfall an. Auf eine SSD umziehen: README „SD card or SSD“.":
        "Download a backup (System → Backup) and replace the card soon – errors often announce a failure. Moving to an SSD: README “SD card or SSD”.",
    "Im Systemverlauf den größten Prozess zu dieser Zeit ansehen; Webserver neu starten gibt Speicher frei.": "Look at the largest process at that time in the system history; restarting the web server frees memory.",
    "Offizielles Netzteil 5,1 V/3 A verwenden, USB-Geräte über einen aktiven Hub versorgen.": "Use the official 5.1 V/3 A power supply, power USB devices via an active hub.",
    "Sicherung herunterladen, Pi neu starten; tritt es wieder auf, Karte tauschen.": "Download a backup, restart the Pi; if it happens again, replace the card.",
    "System → Aufräumen: alte Treffer löschen.": "System → Clean-up: delete old hits.",
    "Auf eine SSD umziehen (README „SD card or SSD“) oder Aufnahmen seltener behalten.": "Move to an SSD (README “SD card or SSD”) or keep fewer recordings.",
    "Im Systemverlauf den größten Prozess ansehen; Webserver neu starten gibt Speicher frei.": "Look at the largest process in the system history; restarting the web server frees memory.",
    "Offizielles Netzteil 5,1 V/3 A, kurzes dickes Kabel; USB-Geräte über einen aktiven Hub.": "Official 5.1 V/3 A power supply, short thick cable; USB devices via an active hub.",
    "Kühlung und Netzteil prüfen.": "Check cooling and power supply.", "Kühlkörper oder Lüfter, Gehäuse belüften.": "Heatsink or fan, ventilate the case.",
    "Internetverbindung prüfen; Zeitsynchronisation einschalten:": "Check the internet connection; switch on time synchronisation:",
    "Im Protokoll kurz vor der Uhrzeit nach Fehlern sehen.": "Look for errors in the log shortly before that time.",
    "Installieren:": "Install:", "Internetverbindung prüfen; von Hand holen:": "Check the internet connection; fetch manually:",
    "Treiber selbst übersetzen (README) – bis dahin nur ab 24 MHz.": "Build the driver yourself (README) – until then only from 24 MHz.",
    "Einmal den Treiber des RTL-SDR-Blog bauen (dauert auf dem Pi einige Minuten, danach Stick ab- und wieder anstecken):":
        "Build the RTL-SDR Blog driver once (takes a few minutes on the Pi, then unplug and replug the stick):",
    "Paket rtl-sdr aktualisieren:": "Update the rtl-sdr package:",
    "Kommt das öfter vor: USB-Kabel/Netzteil prüfen, Stick an einen USB-2-Port.": "If this happens often: check USB cable/power supply, stick on a USB 2 port.",
    "USB-Stick einstecken bzw. Netzwerkfreigabe einhängen, Zielordner unter System → Sicherung prüfen.": "Plug in the USB stick or mount the network share, check the target folder under System → Backup.",
    "Router, WLAN bzw. Netzwerkkabel prüfen.": "Check the router, Wi-Fi or network cable.",
}
EN_RX = [
    (r"^(.+): der installierte rtl-sdr-Treiber kennt den eingebauten Aufwärtsmischer nicht – ohne ihn stimmt der Stick auch oberhalb von 24 MHz ungenau ab\.$",
     r"\1: the installed rtl-sdr driver does not know the built-in upconverter – without it the stick also tunes inaccurately above 24 MHz."),   # 1.8.273
    (r"^Wavelog nicht erreichbar \((.+)\)$", r"Wavelog not reachable (\1)"),    # 1.8.86
    (r"^Wavelog antwortet mit (\d+)$", r"Wavelog answers with \1"),
    (r"^(.+) – Hesperos DX darf die serielle Schnittstelle nicht öffnen\.$", r"\1 – Hesperos DX may not open the serial port."),
    # 1.8.41: Neustart, SSTV-Termine, Stickwechsel, Update-Prüfung, USB-Datenträger, WLAN
    (r"^(Neuer Kernel (\S+) ist installiert, es läuft noch (\S+)\.|Das Systemupdate hat Kernel, Firmware oder Systembibliotheken erneuert\."
     r"|Die Speicherverwaltung für die Dienste ist eingetragen \(Startzeile des Kernels\) – die Speichergrenzen von Webserver "
     r"und Zeitplaner wirken erst nach dem Neustart\.) "
     r"(Er startet heute Nacht um (\d\d):00 Uhr von selbst neu, wenn nichts läuft\.|Ein automatischer Neustart ist dafür nicht vorgesehen\.)$",
     lambda m: (f"New kernel {m[2]} is installed, {m[3]} is still running." if m[2] else
                "Memory control for the services is entered (kernel command line) – the memory limits of the web server and "
                "the scheduler take effect only after the restart." if m[1].startswith("Die Speicher") else
                "The system update renewed the kernel, firmware or system libraries.") + " "
               + (f"It restarts by itself tonight at {m[5]}:00 if nothing is running." if m[5] else "No automatic restart is planned for this.")),
    (r"^(?:(.+?) · )?bis ((?:Mo|Di|Mi|Do|Fr|Sa|So) \d\d\.\d\d\.(?: \d\d:\d\d UTC(?: \(\d\d:\d\d Ortszeit\))?)?)\.?( Achtung: „Satelliten“ ist bei Bänder & Betriebsarten aus – Hesperos DX nimmt so nichts auf\.)?$",
     lambda m: f"{m[1] + ' · ' if m[1] else ''}until {_en_when(m[2]).rstrip('.')}.{_EN_SAT_OFF if m[3] else ''}"),
    (r"^Beginn ((?:Mo|Di|Mi|Do|Fr|Sa|So) \d\d\.\d\d\.(?: \d\d:\d\d UTC(?: \(\d\d:\d\d Ortszeit\))?)?)(?: · (.+?))?\.( Achtung: „Satelliten“ ist bei Bänder & Betriebsarten aus – Hesperos DX nimmt so nichts auf\.)?$",
     lambda m: f"Starts {_en_when(m[1])}{' · ' + m[2] if m[2] else ''}.{_EN_SAT_OFF if m[3] else ''}"),
    (r"^Anderer Stick wird benutzt: (.+)$", r"Another stick is used: \1"),
    (r"^Der Haupt-Stick (.+?) \(Seriennummer (\S+)\) steckt nicht – Scan, Satelliten und Live laufen solange mit (.+?) \(Seriennummer (\S+), mit dessen Verstärkung, ppm und Kurzwellen-Einstellung\)\. Steckt der Haupt-Stick wieder, wird er wieder benutzt\.$",
     lambda m: f"The main stick {m[1]} (serial number {_en_none(m[2])}) is not plugged in – scan, satellites and Live run with {m[3]} meanwhile "
               f"(serial number {_en_none(m[4])}, with its gain, ppm and shortwave setting). When the main stick is back, it is used again."),
    (r"^(Der angesteckte Stick|Die Reserve) soll dauerhaft Haupt-Stick sein\? Unter System → Geräte als Haupt-Stick festlegen\.$",
     lambda m: f"Keep {'the connected stick' if m[1] == 'Der angesteckte Stick' else 'the spare'} as main stick? Set it as main stick under System → Devices."),
    (r"^(.+) – Hesperos DX darf ihn nicht öffnen, Scans und Live schlagen fehl \(„usb_open error -3“\)\.$",
     lambda m: m[1].replace("ohne Seriennummer", "no serial number") + " – Hesperos DX may not open it, scans and Live fail (“usb_open error -3”)."),
    (r"^Seit (.+?) erreicht der Pi GitHub nicht \((.*)\)\. (?:Zuletzt geklappt: (.+?)\. )?Installiert ist (\S+) – neuere Versionen kämen so nie an\.$",
     lambda m: f"Since {m[1]} the Pi cannot reach GitHub ({m[2]}). " + (f"Last success: {m[3]}. " if m[3] else "")
               + f"Installed is {m[4]} – newer versions would never arrive this way."),
    (r"^(\d+)× im Kernel-Protokoll, zuletzt: (.+)$", r"\1× in the kernel log, last: \2"),
    (r"^(Webserver|Zeitplaner \(Scans, Überflüge, Auswertung\)|Notfall-Seite|Name im Netz|[\w., -]+) – (\d+)× im Kernel-Protokoll, zuletzt: (.+)$",
     lambda m: f"{ {'Webserver': 'Web server', 'Zeitplaner (Scans, Überflüge, Auswertung)': 'Scheduler (scans, passes, analysis)', 'Notfall-Seite': 'Rescue page', 'Name im Netz': 'Name in the network'}.get(m[1], m[1])} – {m[2]}× in the kernel log, last: {m[3]}"),
    (r"^Der Pi empfängt das WLAN „(.*)“ seit 15 min nur mit etwa (-?\d+) dBm – unter (-?\d+) dBm reißt die Verbindung leicht ab\.$",
     r"The Pi has been receiving the Wi-Fi “\1” for 15 min at only about \2 dBm – below \3 dBm the connection drops easily."),
    (r"^SSTV läuft jetzt: (.+)$", r"SSTV running now: \1"), (r"^SSTV in (\d+) min: (.+)$", r"SSTV in \1 min: \2"),
    (r"^Neustart nötig$", "Restart needed"),
    (r"^Stick angesteckt: (.+)$", r"Stick plugged in: \1"), (r"^Stick abgezogen: (.+)$", r"Stick removed: \1"), (r"^Stick wieder angesteckt: (.+)$", r"Stick plugged in again: \1"),
    (r"^Seriennummer (\S+), nach (\d+) min wieder da, an (.+)\.$", r"Serial number \1, back after \2 min, on \3."),
    (r"^Speicher fast voll \((\d+) %\)$", r"Storage almost full (\1 %)"), (r"^Pi heiß \((\d+) °C\)$", r"Pi hot (\1 °C)"),
    (r"^Systemupdates verfügbar: (\d+) Pakete$", r"System updates available: \1 packages"),
    (r"^Update eingespielt: (.+)$", r"Update installed: \1"), (r"^Webserver wurde neu gestartet$", "Web server was restarted"),
    (r"^Zeitplaner wurde neu gestartet$", "Scheduler was restarted"), (r"^Neuer SDR-Stick: (.+)$", r"New SDR stick: \1"),
    (r"^SDR erkannt: (.+)$", r"SDR detected: \1"), (r"^Python-Paket (\S+) fehlt$", r"Python package \1 missing"),
    (r"^FT8-Dekoder fehlt \((.+)\) – FT8/FT4 werden nicht dekodiert$", r"FT8 decoder missing (\1) – FT8/FT4 are not decoded"),
    (r"^Der Pi wurde neu gestartet \(vor (\d+) min\), zuletzt erreichbar (.+?)\.(?: Vorher lief er ([\d.]+) (h|Tage)\.)?"
     r"( Neustart aus (?:dem|der) (Dashboard|Notfallseite)\.| Neustart nach einem (Systemupdate)\.| Er wurde ordnungsgemäß heruntergefahren\.| Er wurde aus dem Dashboard heruntergefahren und wieder eingeschaltet\.| Er wurde über die Notfallseite heruntergefahren und wieder eingeschaltet\.| Er wurde nicht heruntergefahren – Strom weg oder abgestürzt\.)?"
     r"( Mögliche Ursachen \(Stromschwankungen, Kartenfehler\) stehen im Protokoll\.)?$",
     lambda m: f"The Pi was restarted ({m.group(1)} min ago), last reachable {m.group(2).replace('unbekannt', 'unknown')}."
               + (f" Before that it ran {m.group(3)} {'h' if m.group(4) == 'h' else 'days'}." if m.group(3) else "")
               + ({"Dashboard": " Restarted from the dashboard.", "Notfallseite": " Restarted from the rescue page."}.get(m.group(6), "") if m.group(6)
                  else " Restarted after a system update." if m.group(7)
                  else " It was shut down from the rescue page and switched on again." if m.group(5) and "Notfallseite heruntergefahren" in m.group(5)
                  else " It was shut down from the dashboard and switched on again." if m.group(5) and "wieder eingeschaltet" in m.group(5)
                  else " It was shut down properly." if m.group(5) and "ordnungsgemäß" in m.group(5)
                  else " It was not shut down – power lost or crashed." if m.group(5) else "")
               + (" Possible causes (power fluctuations, card errors) are in the log." if m.group(8) else "")),
    (r"^(.+), Seriennummer (.+?), an (.+?)( – noch ohne Rolle, wird nicht benutzt\.)?$",
     lambda m: f"{m.group(1)}, serial number {m.group(2).replace('ohne', 'none')}, on {m.group(3)}"
               + (" – no role yet, not used." if m.group(4) else "")),
    (r"^Seriennummer (.+?)( – das war der Haupt-Stick\.)?$",
     lambda m: f"Serial number {m.group(1).replace('ohne', 'none')}" + (" – that was the main stick." if m.group(2) else "")),
    (r"^(.+) \(Seriennummer (.+?)\) steckt nicht\. Scan, Satelliten und Live auf VHF/UHF ruhen\.(?: Angesteckt ist: (.+)\.)?$",
     lambda m: f"{m.group(1)} (serial number {m.group(2)}) is not plugged in. Scans, satellites and Live on VHF/UHF are paused."
               + (f" Connected: {m.group(3)}." if m.group(3) else "")),
    (r"^(.+) hat die Seriennummer (.+)\. Mit einem zweiten Stick kann Hesperos DX die beiden nicht sicher auseinanderhalten\.$",
     r"\1 has the serial number \2. With a second stick Hesperos DX cannot reliably tell them apart."),
    (r"^(\d+)× im Kernel-Protokoll, zuletzt: (.+)$", r"\1× in the kernel log, last: \2"),
    (r"^Noch ([\d.]+) GB frei\.$", r"\1 GB free."),
    (r"^([\d.]+) GB in 24 h geschrieben – das verkürzt die Lebensdauer der Karte\.$", r"\1 GB written in 24 h – this shortens the card's life."),
    (r"^(\d+) von (\d+) MB zram belegt – als Nächstes muss der Kernel einen Prozess beenden\.$", r"\1 of \2 MB zram used – next the kernel has to end a process."),
    (r"^Der Dienst (\S+) hat sich beendet und wurde von systemd neu gestartet \((\d+)×\)\.$", r"The service \1 exited and was restarted by systemd (\2×)."),
    (r"^Zuletzt geholt (.+) – Überflugzeiten werden ungenau\.$", r"Last fetched \1 – pass times become inaccurate."),
    (r"^Zuletzt geholt (.+) – Überflugzeiten werden ungenau\. Nächster Versuch (.+)\.$", r"Last fetched \1 – pass times become inaccurate. Next attempt \2."),
    (r"^Keine Bahnrechnung für (.+)$", r"No orbit calculation for \1"),
    (r"^Nach Stromausfall angehalten$", "Stopped after a power cut"),
    (r"^Der Pi lief ohne Herunterfahren neu an \(Strom weg oder abgestürzt(?:, zuletzt erreichbar (.+?))?\)\. Scan im Takt, Zeitpläne, Überflüge und Dauerwache ruhen, bis du sie freigibst\. Von Hand starten geht weiter\.$",
     r"The Pi started again without shutting down (power cut or crash). Scheduled scans, schedules, passes and the continuous watch rest until you release them. Starting by hand still works."),
    (r"^Für (.+?) passen die Bahndaten nicht mehr \((.+)\)\. Er wird bei der Planung übersprungen, alle anderen Satelliten laufen normal weiter\.$",
     r"The orbital elements of \1 no longer work (\2). It is skipped when planning, all other satellites carry on as usual."),
    (r"^(.+) könnte Kurzwelle, der installierte Treiber aber nicht\.$", r"\1 could do HF, but the installed driver cannot."),
    (r"^Eine Satellitenaufnahme lief (\d+) min über ihr Ende hinaus \(Stick lieferte keine Daten mehr\) und wurde beendet, damit Scans und Überflüge weiterlaufen\.$",
     r"A satellite recording ran \1 min past its end (the stick delivered no more data) and was ended so that scans and passes continue."),
    (r"^(.+) \(Seriennummer (.+)\) steckt am Pi\. Hesperos DX benutzt ihn erst, wenn du unter System → Geräte festlegst, was er sein soll \(Haupt-Stick, Reserve oder ignorieren\)\.$",
     r"\1 (serial number \2) is connected to the Pi. Hesperos DX only uses it once you set under System → Devices what it should be (main stick, spare or ignore)."),
    (r"^(.+) \(Seriennummer (.+)\) steckt am Pi\. Hesperos DX unterstützt dieses Gerät nicht und benutzt es nicht\.$",
     r"\1 (serial number \2) is connected to the Pi. Hesperos DX does not support this device and does not use it."),
    (r"^Zielordner (.+) gibt es nicht \(USB-Stick nicht eingesteckt oder Freigabe nicht eingehängt\?\)$", r"Target folder \1 does not exist (USB stick not plugged in or share not mounted?)"),
    (r"^Zielordner (.+) ist nicht beschreibbar$", r"Target folder \1 is not writable"),
    (r"^(.+) liegt auf demselben Laufwerk wie Hesperos DX – eine Sicherung dort hilft bei einem Kartenausfall nicht$", r"\1 is on the same drive as Hesperos DX – a backup there does not help if the card fails"),
    (r"^kein Zielordner eingetragen$", "no target folder set"),
    (r"^Kein Internet seit (.+)$", r"No internet since \1"),
    (r"^Neues Netzwerk: (.+)$", r"New network: \1"),
    (r"^WLAN war (\d+) min weg – wieder da$", r"Wi-Fi was gone for \1 min – back again"),
    (r"^(\d+) kurze WLAN-Aussetzer am (\S+)$", r"\1 short Wi-Fi dropouts on \2"),
    (r"^Der Router antwortete jeweils kurz nicht \(unter 2 Minuten\), die Verbindung kam von selbst zurück\. Erster (.+?), letzter (.+?)\.$",
     r"Each time the router did not answer for a short while (under 2 minutes), the connection came back by itself. First \1, last \2."),
    (r"^Wiederhergestellt: (.+)\. Verbunden mit „(.*)“\.$", r"Restored: \1. Connected to “\2”."),
    (r"^WLAN-Verbindung weg$", r"Wi-Fi connection lost"),
    (r"^WLAN-Empfang schwach \((-?\d+) dBm\)$", r"Weak Wi-Fi reception (\1 dBm)"),
    (r"^Reserve-Stick springt ein: (.+)$", r"Spare stick steps in: \1"),
    (r"^Der Haupt-Stick (.+?) \(Seriennummer (\S+)\) steckt nicht – Scan, Satelliten und Live laufen solange mit der Reserve \(Seriennummer (\S+), mit deren Verstärkung, ppm, Antenne und Kurzwellen-Einstellung\)\. Steckt der Haupt-Stick wieder, wird er wieder benutzt\.$",
     r"The main stick \1 (serial number \2) is not plugged in – scan, satellites and Live run with the spare meanwhile (serial number \3, with its gain, ppm, antenna and shortwave setting). When the main stick is back, it is used again."),
    (r"^Soll die Reserve dauerhaft Haupt-Stick sein: unter System → Geräte als Haupt-Stick festlegen\.$",
     r"To keep the spare as main stick: set it as main stick under System → Devices."),
    (r"^Nach dem Einspielen: (.+?) als Haupt-Stick übernommen$", r"After the restore: \1 taken as main stick"),
    (r"^Die Sicherung kannte (.+?) als Haupt-Stick, der hier nicht steckt\. Angesteckt ist nur (.+?) – er ist jetzt Haupt-Stick, (.+?) bleibt mit seinen Einstellungen als Reserve eingetragen\.$",
     r"The backup knew \1 as main stick, which is not plugged in here. Only \2 is plugged in – it is the main stick now, \3 stays registered as spare with its settings."),
    (r"^Neue Version (\S+) verfügbar$", r"New version \1 available"),
    (r"^Installiert ist (\S+)\. Die Änderungen stehen im CHANGELOG auf GitHub\.$", r"Installed is \1. The changes are listed in the CHANGELOG on GitHub."),
    (r"^System → Version · Update → „Jetzt aktualisieren“ \(wartet, bis kein Scan und kein Überflug läuft\)$",
     r"System → Version · Update → “Update now” (waits until no scan and no pass is running)"),
    (r"^(.+) – Hesperos DX darf ihn nicht öffnen, Scans und Live schlagen fehl \(„usb_open error -3“\)\.$",
     r"\1 – Hesperos DX may not open it, scans and Live fail (“usb_open error -3”)."),
    (r"^Die udev-Regel fehlt: im Dashboard unter System „Jetzt aktualisieren“ bzw\. per SSH bin/update\.sh ausführen, danach den Stick einmal ab- und wieder anstecken\.$",
     r"The udev rule is missing: “Update now” under System in the dashboard or bin/update.sh by SSH, then unplug the stick and plug it in again."),
    (r"^Das Dashboard ist jetzt unter (\S+) erreichbar \(vorher hamscanpi\.local\)\. Lesezeichen bitte anpassen; die IP-Adresse gilt weiter\.$",
     r"The dashboard is now at \1 (was hamscanpi.local). Please update bookmarks; the IP address still works."),
    (r"^Ein anderes Gerät im Netz meldet sich schon als hesperosdx\.local \(zweiter Hesperos DX\?\)\. Dieser Pi bleibt unter (\S+) und seiner IP-Adresse erreichbar\.$",
     r"Another device in the network already uses hesperosdx.local (a second Hesperos DX?). This Pi stays reachable at \1 and its IP address."),
    (r"^Der Pi hängt über WLAN \((\S+)\) am Netz, und der WLAN-Chip schläft zwischen den Paketen\..*$",
     r"The Pi is connected via Wi-Fi (\1) and the Wi-Fi chip sleeps between packets. Answers then arrive bundled, seconds late – Live stutters and “Server not reachable” keeps appearing at the top."),
    (r"^Das Update schaltet es aus; sofort per Hand: (.+?) – oder den Pi per Netzwerkkabel anschließen\.$",
     r"The update switches it off; right away by hand: \1 – or connect the Pi by network cable."), (r"^Neue IP-Adresse: (.+)$", r"New IP address: \1"),
    (r"^Dashboard: (\S+) · (\S+) · Notfall-Seite: (\S+) \(über (\S+), Gateway (\S+)\)\.$",
     r"Dashboard: \1 · \2 · rescue page: \3 (via \4, gateway \5)."),
    (r"^Anderes Netz – Standort gewechselt\? Locator (.+?) unter Einstellungen → Station anpassen, sonst .*$",
     r"Different network – moved? Adjust locator \1 under Settings → Station, otherwise pass times, distances and the spots sent to PSK Reporter are wrong."),
    (r"^Hängender Scan beendet$", "Hanging scan ended"),
    (r"^Der Scan gab (\d+) min kein Lebenszeichen \((.*)\) und wurde (beendet|nicht vollständig beendet); der nächste startet planmäßig\.$",
     lambda m: f"The scan gave no sign of life for {m.group(1)} min ({m.group(2)}) and was "
               f"{'ended' if m.group(3) == 'beendet' else 'not fully ended'}; the next one starts as planned."),
    (r"^Kommt das öfter vor: Diagnose herunterladen \(System → Dienste\) und mitschicken\.$",
     "If this happens often: download the diagnostics (System → Services) and send them along."),
    (r"^Notfall-Seite wurde neu gestartet$", "Rescue page was restarted"),
    (r"^Scans ausgesetzt bis (.+)$", lambda m: f"Scans paused until {m.group(1)}"),
    (r"^Frequenzpool: lauscht auf ([\d.]+) MHz$", lambda m: f"Frequency pool: listening on {m.group(1)} MHz"),
    (r"^SSTV-Automatik läuft auf ([\d.]+) MHz$", lambda m: f"SSTV automatic mode running on {m.group(1)} MHz"),
    (r"^(Stick|PMSDR|Soundkarte des Funkgeräts) liefert keine Daten \(([\d.]+) MHz\)$",
     lambda m: f"{ {'Stick': 'The stick', 'PMSDR': 'The PMSDR'}.get(m.group(1), 'The radio’s sound card')} delivers no data ({m.group(2)} MHz)"),
    (r"^Eingang des Sticks massiv übersteuert \((\d+) % am Anschlag, ([\d.]+) MHz\)$",
     lambda m: f"Stick input heavily overloaded ({m.group(1)} % at the limit, {m.group(2)} MHz)"),
    (r"^Dauerwache ([\d.]+) MHz (\S+)( bis (.+))?$", lambda m: f"Continuous watch {m.group(1)} MHz {m.group(2)}" + (f" until {m.group(4)}" if m.group(4) else "")),
    (r"^Live läuft ohne Browser weiter .*$", "Live keeps running without a browser (decoders only). Scans pause meanwhile; satellite passes "
     "interrupt the watch briefly, then it continues on the same frequency."),
    (r"^Beenden: Live → Stopp oder den Haken „Dauerwache“ entfernen\.$", "To end: Live → Stop or untick “Continuous watch”."),
    (r"^Scan, Live, Satelliten und Dekoder laufen weiter\. Es fehlen: .*$",
     "Scans, Live, satellites and decoders keep running. Missing: PSK Reporter (the spots of the last hour are reported "
     "later), mail/push (sent later), new orbital elements and time synchronisation."),
]


_EN_SAT_OFF = " Note: “Satellites” is off under Bands & modes – Hesperos DX records nothing this way."
_EN_WD = {"Mo": "Mon", "Di": "Tue", "Mi": "Wed", "Do": "Thu", "Fr": "Fri", "Sa": "Sat", "So": "Sun"}


def _en_when(s):
    """„Do 26.11. 18:00 UTC (19:00 Ortszeit)“ → „Thu 26.11. 18:00 UTC (19:00 local time)“"""
    s = _re.sub(r"^(Mo|Di|Mi|Do|Fr|Sa|So) ", lambda m: _EN_WD[m[1]] + " ", s)
    return s.replace(" Ortszeit)", " local time)")


def _en_none(s):
    return "none" if s == "ohne" else s


def english(text):
    if not text:
        return text
    t = EN_EXACT.get(text)
    if t:
        return t
    for rx, rep in EN_RX:
        if _re.match(rx, text):
            return _re.sub(rx, rep, text)
    return text
