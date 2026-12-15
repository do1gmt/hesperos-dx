#!/usr/bin/env python3
"""Sicherung auf einen Server: FTP, FTPS, SFTP oder Nextcloud (1.8.94) – über rclone.

Die Sicherung wird direkt zum Server gestreamt (rclone rcat), nie erst auf die Speicherkarte geschrieben: erst als
„….uploading“ (bis 1.8.124 „.part“ – das lehnt Nextcloud ab), nach dem vollständigen Hochladen umbenannt – eine abgebrochene Übertragung hinterlässt keine halbe
Sicherung, die wie eine echte aussieht. Ordner auf dem Server: <Ordner>/<Name des Pi>/ – wie auf USB und Freigabe;
Sicherungen anderer Hesperos-DX-Stationen im selben Ordner erscheinen zum Einspielen mit.

Zugangsdaten: Adresse, Benutzer, Ordner stehen in den Einstellungen (auto_backup.target); das Passwort nur in
config/.remote_backup.conf (rclone-Format, Passwort verschleiert, Datei nur für den Benutzer lesbar). Diese Datei
beginnt mit einem Punkt und kommt damit in keine Sicherung und kein Diagnosepaket; das Passwort wird nie an das
Dashboard gegeben und nie protokolliert.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

BASE = Path(os.environ.get("HSP_BASE", Path(__file__).resolve().parent.parent))
CONF = BASE / "config" / ".remote_backup.conf"
REMOTE = "hsp"
SUB = "HesperosDX-Sicherungen"
TYPES = {"ftp": ("FTP", 21), "ftps": ("FTPS (FTP mit TLS)", 21), "sftp": ("SFTP (SSH)", 22), "nextcloud": ("Nextcloud", 443)}
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,252})$|^\[?[0-9A-Fa-f:]+\]?$")
_DIR = re.compile(r"^[^\x00-\x1f\\:*?\"<>|]{1,120}$")


def have():
    return bool(shutil.which("rclone"))


def _clean_host(h):
    """Rechnername oder IP, ohne Schema und Pfad (Nextcloud: auch https://cloud.example.org/pfad erlaubt)."""
    h = str(h or "").strip()
    m = re.match(r"^(?:(https?|s?ftp|ftps)://)?([^/@]+)(/.*)?$", h, re.I)
    if not m or "@" in h:
        raise ValueError("Adresse so eintragen: rechner oder IP, z. B. 192.168.178.1 oder cloud.example.org – ohne Benutzer")
    host, path = m.group(2), (m.group(3) or "").rstrip("/")
    hostname = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if not _HOST.match(hostname) or ".." in hostname:
        raise ValueError("Rechnername oder IP sieht nicht richtig aus")
    return host, path, (m.group(1) or "").lower()


def clean(data):
    """Eingaben aus dem Dashboard prüfen. Rückgabe Ziel-Dict ohne Passwort."""
    rtype = str(data.get("rtype") or "")
    if rtype not in TYPES:
        raise ValueError("Art: FTP, FTPS, SFTP oder Nextcloud")
    host, path, scheme = _clean_host(data.get("host"))
    port = int(data.get("port") or TYPES[rtype][1])
    if not 1 <= port <= 65535:
        raise ValueError("Port 1–65535")
    user = str(data.get("user") or "").strip()
    if len(user) > 120 or any(c in user for c in "\n\r\t"):
        raise ValueError("Benutzername zu lang oder mit Zeilenumbruch")
    if rtype == "nextcloud" and not user:
        raise ValueError("Nextcloud braucht den Benutzernamen")
    folder = str(data.get("folder") or SUB).strip().strip("/") or SUB
    if not _DIR.match(folder) or ".." in folder.split("/"):
        raise ValueError("Ordner ohne Sonderzeichen wie : * ? \" < > |, z. B. Sicherungen/HesperosDX")
    t = {"kind": "remote", "rtype": rtype, "host": host, "port": port, "user": user, "folder": folder,
         "insecure": bool(data.get("insecure")) and rtype in ("ftps", "nextcloud")}
    if rtype == "nextcloud":
        t["web_path"] = path                                   # Nextcloud unter https://rechner/nextcloud
        t["http"] = scheme == "http"
    return t


def _obscure(password):
    r = subprocess.run(["rclone", "obscure", "-"], input=password, capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        raise ValueError("rclone obscure fehlgeschlagen: " + r.stderr.strip()[:200])
    return r.stdout.strip()


def _conf_text(t, obscured):
    lines = [f"[{REMOTE}]"]
    if t["rtype"] in ("ftp", "ftps"):
        lines += ["type = ftp", f"host = {t['host']}", f"port = {t['port']}", f"user = {t['user'] or 'anonymous'}"]
        if t["rtype"] == "ftps":
            lines += ["explicit_tls = true"]
            if t.get("insecure"):
                lines += ["no_check_certificate = true"]
    elif t["rtype"] == "sftp":
        lines += ["type = sftp", f"host = {t['host']}", f"port = {t['port']}", f"user = {t['user']}",
                  "shell_type = none", "disable_hashcheck = true"]
    else:
        scheme = "http" if t.get("http") else "https"
        hostport = t["host"] if t["port"] in (80, 443) else f"{t['host'].rsplit(':', 1)[0]}:{t['port']}"
        lines += ["type = webdav", "vendor = nextcloud",
                  f"url = {scheme}://{hostport}{t.get('web_path', '')}/remote.php/dav/files/{t['user']}", f"user = {t['user']}"]
    if obscured:
        lines.append(f"pass = {obscured}")
    return "\n".join(lines) + "\n"


def save(t, password=None, keep_old=True):
    """Ziel und – nur bei echter Eingabe – Passwort in die rclone-Datei schreiben (0600). Ohne neues Passwort bleibt
    das gespeicherte, wenn keep_old (gleicher Server und Benutzer)."""
    old = None
    if keep_old and password in (None, "") and CONF.exists():
        m = re.search(r"^pass = (.+)$", CONF.read_text(encoding="utf-8"), re.M)
        old = m.group(1) if m else None
    ob = _obscure(password) if password else old
    CONF.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(CONF.with_suffix(".tmp"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(_conf_text(t, ob))
    os.replace(CONF.with_suffix(".tmp"), CONF)
    os.chmod(CONF, 0o600)
    return bool(ob)


def forget():
    CONF.unlink(missing_ok=True)


def has_password():
    try:
        return bool(re.search(r"^pass = .+$", CONF.read_text(encoding="utf-8"), re.M))
    except OSError:
        return False


def host_dir(t):
    return f"{t.get('folder') or SUB}/{socket.gethostname() or 'hesperosdx'}"


def _rc(args, timeout=120, input=None, stdin=None):
    """rclone aufrufen; Fehlertext ohne Passwort (das steht nie auf der Kommandozeile)."""
    if not have():
        raise RuntimeError("rclone fehlt – Update einspielen (installiert es) oder: sudo apt install rclone")
    cmd = ["rclone", "--config", str(CONF), "--contimeout", "15s", "--timeout", "60s", "--retries", "2",
           "--low-level-retries", "3", "-q"] + args
    r = subprocess.run(cmd, input=input, stdin=stdin, capture_output=True, text=stdin is None, timeout=timeout)
    if r.returncode != 0:
        err = r.stderr if isinstance(r.stderr, str) else r.stderr.decode("utf-8", "replace")
        raise RuntimeError(_why(err))
    return r.stdout


def _why(err):
    """rclone-Fehler in einen verständlichen Satz (DE); der Rest steht kurz dahinter."""
    e = err.strip().splitlines()[-1] if err.strip() else "unbekannter Fehler"
    e = re.sub(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d (?:[A-Z]+ ?: ?)?", "", e)
    if len(e) > 160:
        e = "…" + e[-160:].split(" ", 1)[-1]
    low = err.lower()
    if "rclone-spool" in low and "no space" in low:
        return f"Zwischenspeicher auf dem Pi voll ({e})"
    for pat, txt in (("forbidden file type", "Der Server lehnt diesen Dateinamen ab"),
                     ("530", "Anmeldung abgelehnt – Benutzer oder Passwort falsch"),
                     ("401", "Anmeldung abgelehnt – Benutzer oder App-Passwort falsch"),
                     ("unable to authenticate", "Anmeldung abgelehnt – Benutzer oder Passwort falsch"),
                     ("x509", "Zertifikat des Servers wird nicht anerkannt – bei FRITZ!Box/eigenem Server „Zertifikat nicht prüfen“ wählen"),
                     ("certificate", "Zertifikat des Servers wird nicht anerkannt – bei FRITZ!Box/eigenem Server „Zertifikat nicht prüfen“ wählen"),
                     ("connection refused", "Server lehnt die Verbindung ab – Adresse, Port und Art prüfen"),
                     ("no such host", "Rechnername unbekannt – Adresse prüfen"),
                     ("i/o timeout", "Server antwortet nicht – Adresse, Port und Netz prüfen"),
                     ("timeout", "Server antwortet nicht – Adresse, Port und Netz prüfen"),
                     ("no space", "Kein Platz mehr auf dem Server"),
                     ("quota", "Kein Platz mehr auf dem Server (Kontingent)"),
                     ("permission denied", "Keine Schreibrechte im Ordner auf dem Server"),
                     ("550", "Keine Schreibrechte oder Ordner nicht vorhanden (550)")):
        if pat in low:
            return f"{txt} ({e})"
    return f"Verbindung fehlgeschlagen ({e})"


def _mkdirs(d):
    """Ordner Stufe für Stufe anlegen – manche FTP-Server melden einen fehlenden Oberordner nicht so, wie rclone es
    beim Anlegen mehrerer Ebenen auf einmal erwartet."""
    parts = [p for p in d.split("/") if p]
    for i in range(1, len(parts) + 1):
        _rc(["mkdir", f"{REMOTE}:{'/'.join(parts[:i])}"], timeout=60)


def short(err):
    """Fürs Protokoll: nur der verständliche Teil, ohne die rclone-Zeile (darin stehen Adresse und Benutzer)."""
    return str(err or "").split(" (", 1)[0][:160]


def test(t):
    """Ordner anlegen, kleine Datei schreiben und wieder löschen. Rückgabe None oder Fehlertext."""
    d = host_dir(t)
    try:
        _mkdirs(d)
        _rc(["rcat", f"{REMOTE}:{d}/.hesperos-test"], input="Hesperos DX – Schreibtest, darf gelöscht werden\n", timeout=60)
        _rc(["deletefile", f"{REMOTE}:{d}/.hesperos-test"], timeout=60)
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        return str(e) if isinstance(e, RuntimeError) else "Server antwortet nicht (Zeit abgelaufen)"
    return None


# Arten, bei denen rclone die Sicherung nicht durchreichen kann (WebDAV: Größe muss vorher feststehen) und sie erst
# ganz zwischenspeichert – sonst in /tmp, das auf dem Pi im Arbeitsspeicher liegt (1.8.111: „no space left“ nach
# gut 400 MB, der Pi lagerte aus, das Dashboard hing)
SPOOLING = ("nextcloud",)
SPOOL_RESERVE = 200 * 1024 * 1024
USB_MP = Path("/mnt/hesperosdx-usb")


def _clear_spool(d):
    """Reste eines abgebrochenen Laufs löschen – rclone legt Dateien UND Ordner „rclone-spool…“ an (1.8.122)."""
    for old in d.glob("rclone-spool*"):
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old, ignore_errors=True)
        else:
            old.unlink(missing_ok=True)


PART_SUFFIX = ".uploading"


def spool_stats(st, packed):
    """rclone-Statistik beim Zwischenspeichern richtigstellen: rclone zählt Zwischenspeichern + Hochladen, also
    doppelt. Größe = gepackte Bytes, hochgeladen = Zähler minus Gepacktes (1.8.125)."""
    sent = max(0, min(packed, (st.get("sent") or 0) - packed))
    return dict(st, total=packed, sent=sent, pct=int(sent * 100 / packed) if packed else 0,
                eta=int((packed - sent) / st["rate"]) if st.get("rate") else None)


def spool_dir(need, candidates=None):
    """Ort für den Zwischenspeicher: der Sicherungs-Stick, wenn eingehängt und mit genug Platz, sonst die Speicherkarte
    (Größe der Sicherung + 200 MB Reserve). Jeder Ort wird für sich geprüft – ein voller oder hängender Stick verdirbt
    die Wahl nicht mehr (1.8.121). Alte Reste eines abgebrochenen Laufs werden gelöscht.
    Rückgabe (Pfad, None) oder (None, Fehlertext mit jedem geprüften Ort)."""
    if candidates is None:
        candidates = ([("USB-Stick", USB_MP / ".hesperosdx-spool")] if os.path.ismount(USB_MP) else []) \
            + [("Speicherkarte", BASE / "data" / ".rclone-spool")]
    else:
        candidates = [(str(c), c) for c in candidates]
    gb = lambda b: f"{b / 1e9:.1f}".replace(".", ",")
    seen = []
    for label, c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            _clear_spool(c)
            free = shutil.disk_usage(c).free
        except OSError as e:
            seen.append(f"{label}: nicht beschreibbar ({e.strerror or e})")
            continue
        if free >= need + SPOOL_RESERVE:
            return c, None
        seen.append(f"{label}: {gb(free)} GB frei")
    return None, (f"Nextcloud braucht die Sicherung erst als Datei auf dem Pi ({gb(need)} GB) – " + " · ".join(seen)
                  + " – weniger Bausteine wählen oder Platz schaffen")


_STATS = re.compile(r"([\d.]+ ?[KMGT]?i?B) / ([\d.]+ ?[KMGT]?i?B), (\d+)%, ([\d.]+ ?[KMGT]?i?B/s), ETA (\S+)")
_UNIT = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3, "TiB": 1024 ** 4,
         "KB": 1000, "MB": 1000 ** 2, "GB": 1000 ** 3, "TB": 1000 ** 4}


def _bytes(txt):
    m = re.match(r"([\d.]+) ?([KMGT]?i?B)", txt.strip())
    return int(float(m.group(1)) * _UNIT.get(m.group(2), 1)) if m else None


def _eta_s(txt):
    """rclone-ETA „1h2m3s“ / „17m10s“ / „-“ → Sekunden oder None."""
    if not txt or txt == "-":
        return None
    n = 0
    for v, u in re.findall(r"(\d+)([hms])", txt):
        n += int(v) * {"h": 3600, "m": 60, "s": 1}[u]
    return n


def parse_stats(line):
    """Eine Statistik-Zeile von rclone (--stats-one-line) → {sent, total, pct, rate, eta} oder None."""
    m = _STATS.search(line)
    if not m:
        return None
    return {"sent": _bytes(m.group(1)), "total": _bytes(m.group(2)), "pct": int(m.group(3)),
            "rate": _bytes(m.group(4).replace("/s", "")), "eta": _eta_s(m.group(5))}


# Nextcloud als Datenstrom (1.8.189): Mit „vendor = nextcloud“ will rclone die Größe vorher wissen und speichert die
# ganze Sicherung erst zwischen. Als „owncloud“ kann es dieselbe Adresse (/remote.php/dav/files/USER) ohne Größe
# beschicken (chunked transfer) – laut rclone nimmt Nextcloud das an. Manche Server begrenzen aber einen einzelnen
# Upload: Scheitert der Datenstrom, folgt sofort ein zweiter Versuch mit Zwischenspeicher wie bisher, und für dieses
# Ziel bleibt es dabei (1.8.191; gemerkt in data/backup_stream.json, ohne Adresse oder Zugangsdaten).
STREAM_STATE = BASE / "data" / "backup_stream.json"
STREAM_RETRY_S = 7 * 86400


def _target_fp(t):
    """Kennung des Ziels ohne Adresse im Klartext – ein anderes Ziel bekommt wieder einen Versuch."""
    import hashlib
    return hashlib.sha1("|".join(str(t.get(k) or "") for k in ("rtype", "host", "port", "user", "folder")).encode()).hexdigest()[:12]


def stream_allowed(t):
    """1.8.191: Hat ein Server den Datenstrom einmal abgelehnt, bleibt es für dieses Ziel beim Zwischenspeicher – ein
    neuer Versuch alle 7 Tage hätte jedes Mal die Sicherung doppelt gemacht. Anderes Ziel: neuer Versuch."""
    if t.get("rtype") not in SPOOLING:
        return False
    try:
        st = json.loads(STREAM_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if st.get("ok") is not False:
        return True
    return bool(st.get("fp")) and st["fp"] != _target_fp(t)


def _stream_note(ok, err="", t=None):
    try:
        tmp = STREAM_STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ok": ok, "time": time.time(), "error": err[:200], "fp": _target_fp(t or {})}), encoding="utf-8")
        os.replace(tmp, STREAM_STATE)
    except OSError:
        pass


def upload(write, name, t, timeout=6 * 3600, need=0, progress=None, log=None):
    """Sicherung hochladen (siehe _upload). Nextcloud: erst als Datenstrom, bei einem Fehler noch einmal mit
    Zwischenspeicher (1.8.189). Rückgabe (Größe in Bytes, Rückgabe von write); progress["mode"] = stream/spool."""
    progress = progress if progress is not None else {}
    if stream_allowed(t):
        try:
            progress["mode"] = "stream"
            r = _upload(write, name, t, timeout, need, progress, stream=True)
            _stream_note(True, t=t)
            return r
        except RuntimeError as e:
            _stream_note(False, str(e), t=t)
            if log:
                log(f"Sicherung: Nextcloud nimmt den Datenstrom nicht an ({str(e)[:120]}) – noch einmal mit Zwischenspeicher; "
                    f"für dieses Ziel ab jetzt immer mit Zwischenspeicher")
            progress.update(phase="pack", out=0, raw_done=0, files_done=0, sent=0, total=0, pct=0)
    progress["mode"] = "spool" if t.get("rtype") in SPOOLING else "direct"
    return _upload(write, name, t, timeout, need, progress, stream=False)


def _upload(write, name, t, timeout=6 * 3600, need=0, progress=None, stream=False):
    """Sicherung direkt hochladen: write(fileobj) schreibt das tar.gz in die Leitung zu rclone. Erst „.uploading“, dann
    umbenennen. need: ungefähre Größe (für den Zwischenspeicher bei Nextcloud). progress: dict, das hier während des
    Laufs ergänzt wird (out, phase „upload“, sent/total/pct/rate/eta laut rclone – 1.8.118). stream: Nextcloud ohne
    Zwischenspeicher (als ownCloud-WebDAV). Rückgabe (Größe in Bytes, Rückgabe von write)."""
    progress = progress if progress is not None else {}
    d = host_dir(t)
    env = None
    extra = []
    if t.get("rtype") in SPOOLING and stream:
        extra = ["--webdav-vendor", "owncloud"]
        # nur zur Sicherheit: sollte rclone doch zwischenspeichern, dann nie in /tmp (RAM) – sonst wie unten
        sd, _why0 = spool_dir(int(need or 0))
        env = dict(os.environ, TMPDIR=str(sd or (BASE / "data" / ".rclone-spool")))
    elif t.get("rtype") in SPOOLING:
        sd, why = spool_dir(int(need or 0))
        if not sd:
            raise RuntimeError(why)
        env = dict(os.environ, TMPDIR=str(sd))
    _mkdirs(d)
    # Zwischenname: nicht „.part“ – Nextcloud verbietet diese Endung („.part is a forbidden file type“, 400, 1.8.125)
    part = f"{REMOTE}:{d}/{name}{PART_SUFFIX}"
    # Statistik alle 5 s auf stderr (eine Zeile) – in einem eigenen Faden gelesen, sonst liefe die Leitung voll
    p = subprocess.Popen(["rclone", "--config", str(CONF), "--contimeout", "15s", "--timeout", "120s",
                          "--log-level", "NOTICE", "--stats", "5s", "--stats-one-line", "--stats-log-level", "NOTICE"]
                         + extra + ["rcat", part], stdin=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    count = [0]
    errlines = []

    def _read_err():
        for raw in iter(p.stderr.readline, b""):
            ln = raw.decode("utf-8", "replace").rstrip()
            st = parse_stats(ln)
            if st:
                if env and not stream:
                    # Zwischenspeicher (Nextcloud): rclone zählt das Schreiben in den Zwischenspeicher und das Hochladen
                    # zusammen – Gesamtgröße doppelt (1.8.125: „800 MB“ angehakt, „1,4 GB“ angezeigt). Erst nach dem Packen
                    # rechnen: Größe = gepackte Bytes, hochgeladen = rclone-Zähler minus Gepacktes.
                    if progress.get("phase") != "upload" or not count[0]:
                        continue
                    st = spool_stats(st, count[0])
                if st["total"]:                         # beim Zwischenspeichern meldet rclone noch nichts Sinnvolles
                    progress.update(st)
            elif ln and not re.search(r", ETA \S+$", ln):       # leere Statistik („0 B / 0 B, -“) nicht als Fehler
                errlines.append(ln)
                del errlines[:-40]
    reader = threading.Thread(target=_read_err, daemon=True)
    reader.start()

    class Counter:
        def write(self, b):
            count[0] += len(b)
            progress["out"] = count[0]
            p.stdin.write(b)
            return len(b)

        def flush(self):
            p.stdin.flush()

    res = None
    try:
        res = write(Counter())
    except BrokenPipeError:
        pass
    finally:
        try:
            p.stdin.close()
        except BrokenPipeError:
            pass
    progress["phase"] = "upload"                        # gepackt – jetzt (bei Nextcloud: erst jetzt) hochladen
    rc = p.wait(timeout=timeout)
    reader.join(timeout=10)
    err = "\n".join(errlines)
    if env:                                              # Zwischenspeicher: Reste und den leeren Ordner wegräumen
        sd = Path(env["TMPDIR"])
        _clear_spool(sd)
        try:
            sd.rmdir()
        except OSError:
            pass
    if rc != 0:
        try:
            _rc(["deletefile", part], timeout=60)
        except Exception:
            pass
        raise RuntimeError(_why(err))
    progress["phase"] = "finish"
    _rc(["moveto", part, f"{REMOTE}:{d}/{name}"], timeout=600)
    return count[0], res


def list_backups(t, pattern, strict=False):
    """Sicherungen auf dem Server: eigener Ordner und die anderer Stationen im selben Oberordner."""
    out = []
    try:
        raw = _rc(["lsjson", "-R", "--max-depth", "2", "--files-only", f"{REMOTE}:{t.get('folder') or SUB}"], timeout=90)
    except RuntimeError:
        if strict:
            raise
        return []
    for x in json.loads(raw or "[]"):
        name = x.get("Name", "")
        if not pattern.match(name):
            continue
        parts = x.get("Path", "").split("/")
        out.append({"path": "remote:" + x.get("Path", ""), "name": name, "size": x.get("Size", 0),
                    "mtime": _ts(x.get("ModTime")), "where": TYPES[t["rtype"]][0].split(" ")[0],
                    "host": parts[0] if len(parts) > 1 else "", "scope": pattern.match(name).group(2)})
    return out


def _ts(s):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")[:32]).timestamp()
    except ValueError:
        return 0


def prune(t, pattern, keep, stamp, current):
    """Ältere eigene Sicherungen über „behalten“ hinaus löschen (die gerade geschriebene bleibt immer)."""
    own = [x for x in list_backups(t, pattern) if x["host"] == (socket.gethostname() or "hesperosdx")]
    others = sorted((x for x in own if x["name"] != current), key=lambda x: stamp(x["name"]), reverse=True)
    old = others[max(0, keep - 1):]
    for x in old:
        try:
            _rc(["deletefile", f"{REMOTE}:{t.get('folder') or SUB}/{x['path'][len('remote:'):]}"], timeout=60)
        except RuntimeError:
            pass
    return len(old)


def download(t, rel, dest):
    """Eine Sicherung vom Server holen (zum Einspielen). rel = Pfad unterhalb des Oberordners (aus list_backups)."""
    rel = str(rel or "")
    if rel.startswith("remote:"):
        rel = rel[len("remote:"):]
    if ".." in rel.split("/") or rel.startswith("/"):
        raise ValueError("Sicherung nicht gefunden")
    _rc(["copyto", f"{REMOTE}:{t.get('folder') or SUB}/{rel}", str(dest)], timeout=3600)


def open_stream(t, rel):
    """Eine Sicherung vom Server als Datenstrom lesen (Probeprüfung, 1.8.211) – nichts auf der Karte. Rückgabe der
    laufende rclone-Prozess: aus .stdout lesen, danach finish_stream() für das Ergebnis."""
    rel = str(rel or "")
    if rel.startswith("remote:"):
        rel = rel[len("remote:"):]
    if ".." in rel.split("/") or rel.startswith("/"):
        raise ValueError("Sicherung nicht gefunden")
    if not have():
        raise RuntimeError("rclone fehlt – Update einspielen (installiert es) oder: sudo apt install rclone")
    cmd = ["rclone", "--config", str(CONF), "--contimeout", "15s", "--timeout", "60s", "--retries", "2",
           "--low-level-retries", "3", "-q", "cat", f"{REMOTE}:{t.get('folder') or SUB}/{rel}"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def finish_stream(proc, timeout=60):
    """rclone-Prozess aus open_stream beenden. Rückgabe Fehlertext (ohne Passwort) oder None."""
    try:
        proc.stdout.close()
    except Exception:
        pass
    try:
        err = proc.stderr.read().decode("utf-8", "replace")
        rc = proc.wait(timeout=timeout)
    except Exception as e:
        try:
            proc.kill()
        except Exception:
            pass
        return str(e)
    return _why(err) if rc != 0 else None


def delete(t, rel, pattern):
    """Eine Sicherung auf dem Server löschen (1.8.119) – nur Dateien mit dem Namen einer Sicherung."""
    rel = str(rel or "")
    if rel.startswith("remote:"):
        rel = rel[len("remote:"):]
    if ".." in rel.split("/") or rel.startswith("/") or not pattern.match(rel.rsplit("/", 1)[-1]):
        raise ValueError("Sicherung nicht gefunden")
    _rc(["deletefile", f"{REMOTE}:{t.get('folder') or SUB}/{rel}"], timeout=300)
    invalidate()


# ------------------------------------------------------------------ Liste fürs Dashboard (zwischengespeichert)
_cache = {"key": None, "at": 0.0, "list": [], "error": None, "busy": False}


def cached(t, pattern, max_age=600):
    """Liste aus dem Zwischenspeicher; ist sie älter als max_age, im Hintergrund neu holen (das Dashboard fragt alle
    15 s – der Server soll davon nichts merken)."""
    import threading
    import time
    key = (t.get("rtype"), t.get("host"), t.get("port"), t.get("user"), t.get("folder"))
    if _cache["key"] != key:
        _cache.update(key=key, at=0.0, list=[], error=None)
    try:                                                  # neue Sicherung (auch vom Zeitplaner): Liste gleich neu holen
        newer = (BASE / "data" / "backup_state.json").stat().st_mtime > _cache["at"]
    except OSError:
        newer = False
    if (newer or time.time() - _cache["at"] > max_age) and not _cache["busy"]:
        _cache["busy"] = True

        def run():
            try:
                _cache.update(list=list_backups(t, pattern, strict=True), error=None)
            except Exception as e:
                _cache.update(error=str(e))
            finally:
                _cache.update(at=time.time(), busy=False)
        threading.Thread(target=run, daemon=True).start()
    return list(_cache["list"]), _cache["error"]


def invalidate():
    _cache["at"] = 0.0
