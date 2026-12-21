#!/usr/bin/env python3
"""Sicherung und Wiederherstellung von Hesperos DX – Einstellungen, Datenbestände, Aufnahmen.

Umfang
  settings  config/ (ohne Vorlagen), Geräteregister, Satelliten-Statistik und -Ergebnisse, kleine Zustände
  data      + Datenbanken (Treffer, Stationen, UKW-Sender, Störlinien, Systemverlauf) und die SSTV-Bilder (ab 1.8.80)
  all       + recordings/ und reports/ (Ton, I/Q, Wasserfälle, SSTV-Bilder – kann groß sein)

Die Datenbanken werden über die Sicherungsfunktion von SQLite kopiert: stimmig, auch wenn gerade
geschrieben wird. Kurzlebiges (Sperren, PIDs, Status, Pegel) kommt nicht hinein.

Zugangsdaten (Mail-Passwort, Telegram-/ntfy-Token, Anwendungspasswort der Webseite, Zugangsschutz
config/auth.json) stehen seit 1.8.22 nie im Klartext in einer Sicherung. Auf Wunsch kommen sie verschlüsselt
mit (secrets.enc, AES-256 mit einem eigenen Passwort über openssl, PBKDF2) – auf eigenes Risiko: wer Datei und
Passwort hat, hat die Zugangsdaten. Das Passwort liegt nur auf dem Pi (config/.backup_key, nur für den Benutzer
lesbar), nie in einer Sicherung. Beim Einspielen ohne (richtiges) Passwort bleiben die Zugangsdaten des Pi erhalten.

Kommandozeile
  python3 bin/backup.py create [--scope settings|data|all | --parts data,images,protected,recordings,spectra]
                                [--secrets none|encrypted] [-o datei.tar.gz]
  python3 bin/backup.py info datei.tar.gz
  python3 bin/backup.py restore datei.tar.gz [--yes] [--password]
Beim Wiederherstellen wird gewartet, bis kein Scan und kein Überflug läuft (Stick-Sperre); der bisherige
Stand von config/ und data/ wird vorher nach restore-previous/<zeit>/ gelegt. Danach die Dienste neu
starten: sudo systemctl restart hesperosdx-scheduler hesperosdx-web (im Dashboard geschieht das selbst).
"""
import argparse
import fcntl
import subprocess
import io
import json
import os
import shutil
import socket
import sqlite3
import sys
import tarfile
import tempfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FORMAT = 1
SCOPES = ("settings", "data", "all")
SECRET_KEYS = ("smtp_pass", "tg_token", "ntfy_token")
DATA_SMALL = ("sticks.json", "sat_stats.json", "sat_results.json", "fm_gain.json", "pskreporter_state.json", "live_state.json", "antennas.json",
              "notify_state.json", "tle.json", "ui_prefs.json", "live_keep.json", "live_calls.json",
              "meshbot_blocks.json", "meshbot_owner.json",        # Antwortbot: Sperren, geheime Befehle (1.8.222)
              "sstv_tx/cq.png",                                   # Bild zum Senden (1.8.226)
              "sstv_tx/bg_reply.png", "sstv_tx/bg_73.png",         # Hintergründe der Karten (1.8.230)
              "sstv_qso.adi", "sstv_qso.json",                    # Logbuch des Automatikbetriebs (1.8.231)
              "sstv_pool_stats.json")                             # Frequenzpool: gelernte Stunden (1.8.228)
DATABASES = ("scanner.db", "sysmon.db", "beacons.db")                 # Baken-Monitor (1.8.242)
# Bausteine einer Sicherung (1.8.85: Häkchen statt drei Stufen). Einstellungen sind immer dabei.
PARTS = ("data", "images", "protected", "recordings", "spectra")
DEFAULT_PARTS = ("data", "images", "protected")
SCOPE_PARTS = {"settings": (), "data": DEFAULT_PARTS, "all": PARTS}      # frühere Stufen → Bausteine
DATA_USER = ("sstv_events.json", "publish_log.json")                       # selbst Eingetragenes, Upload-Liste
SKIP_SUFFIX = (".lock", ".pid", ".tmp", ".trigger")
ALLOWED_TOP = ("config/", "data/", "recordings/", "reports/")
UPLOAD = BASE / "data" / "restore_upload.tar.gz"
KEY_FILE = BASE / "config" / ".backup_key"          # Passwort für verschlüsselte Zugangsdaten (nie in Sicherungen)
RESTORE_SECRETS = BASE / "data" / ".restore_secrets.json"   # entschlüsselt fürs Einspielen, danach gelöscht
MAGIC = b"HSPSECRETS1\n"
SECRET_MODES = ("none", "encrypted")
PENDING = BASE / "data" / "restore.pending"


def _version():
    try:
        return (BASE / "VERSION").read_text().strip()
    except OSError:
        return "?"


def _settings():
    try:
        return json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _config_files(secrets=False):
    """[(arcname, Pfad oder Bytes)] aus config/ – ohne Vorlagen und immer ohne Zugangsdaten im Klartext
    (secrets wird nicht mehr ausgewertet; Zugangsdaten kommen nur verschlüsselt als secrets.enc mit)."""
    out = []
    for p in sorted((BASE / "config").glob("*")):
        if not p.is_file() or p.name.endswith((".default.json", ".example.json")) or p.name.startswith("."):
            continue
        if p.name == "auth.json":
            continue
        if p.name == "web_settings.json":
            d = json.loads(p.read_text(encoding="utf-8"))
            n = d.get("notify") or {}
            for k in SECRET_KEYS:
                n.pop(k, None)
            d["notify"] = n
            if isinstance(d.get("publish"), dict):          # Anwendungspasswort der Webseite
                d["publish"].pop("app_password", None)
            if isinstance(d.get("afutools"), dict):         # Schlüssel für afu.tools (1.8.63)
                d["afutools"].pop("api_key", None)
                d["afutools"].pop("los_locator", None)       # genauer Standort nur im verschlüsselten Teil (1.8.71)
            if isinstance(d.get("wavelog"), dict):          # Schlüssel fürs Wavelog-Logbuch (1.8.86)
                d["wavelog"].pop("api_key", None)
            if isinstance(d.get("hat"), dict):              # eigene Koordinaten des HAT: genauer Standort (1.8.234)
                d["hat"].pop("own_lat", None)
                d["hat"].pop("own_lon", None)
            out.append((f"config/{p.name}", json.dumps(d, indent=2, ensure_ascii=False).encode("utf-8")))
            continue
        out.append((f"config/{p.name}", p))
    return out


# ---------------------------------------------------------------- verschlüsselte Zugangsdaten
def key_set():
    try:
        return len(KEY_FILE.read_text(encoding="utf-8").strip()) >= 8
    except OSError:
        return False


def set_key(password):
    password = str(password or "")
    if len(password) < 8:
        raise ValueError("Passwort für die Zugangsdaten: mindestens 8 Zeichen")
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(password)
    os.chmod(KEY_FILE, 0o600)


def clear_key():
    KEY_FILE.unlink(missing_ok=True)


def _openssl(data, password, decrypt=False):
    exe = shutil.which("openssl")
    if not exe:
        raise ValueError("openssl fehlt – sudo apt install openssl")
    cmd = [exe, "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-md", "sha256", "-salt", "-pass", "env:HSP_BKPW"]
    if decrypt:
        cmd.append("-d")
    r = subprocess.run(cmd, input=data, capture_output=True, timeout=60, env=dict(os.environ, HSP_BKPW=password))
    if r.returncode != 0:
        raise ValueError("Passwort falsch oder Datei beschädigt" if decrypt else
                         "Verschlüsseln fehlgeschlagen: " + r.stderr.decode("utf-8", "replace")[-200:])
    return r.stdout


def current_secrets():
    """Zugangsdaten, die gerade auf dem Pi gelten: {"notify": {...}, "publish": {...}, "auth": "<auth.json>"}."""
    st = _settings()
    n = {k: v for k, v in (st.get("notify") or {}).items() if k in SECRET_KEYS and v}
    pub = st.get("publish") if isinstance(st.get("publish"), dict) else {}
    out = {"notify": n, "publish": {"app_password": pub["app_password"]} if pub.get("app_password") else {}}
    aft = st.get("afutools") if isinstance(st.get("afutools"), dict) else {}
    if aft.get("api_key") or aft.get("los_locator"):
        out["afutools"] = {k: aft[k] for k in ("api_key", "los_locator") if aft.get(k)}
    wl = st.get("wavelog") if isinstance(st.get("wavelog"), dict) else {}
    if wl.get("api_key"):
        out["wavelog"] = {"api_key": wl["api_key"]}
    hat = st.get("hat") if isinstance(st.get("hat"), dict) else {}
    if hat.get("own_lat") is not None and hat.get("own_lon") is not None:
        out["hat"] = {"own_lat": hat["own_lat"], "own_lon": hat["own_lon"]}
    try:
        out["auth"] = (BASE / "config" / "auth.json").read_text(encoding="utf-8")
    except OSError:
        pass
    return out


def encrypt_secrets(password):
    return _openssl(MAGIC + json.dumps(current_secrets(), ensure_ascii=False).encode("utf-8"), password)


def decrypt_secrets(blob, password):
    data = _openssl(blob, password, decrypt=True)
    if not data.startswith(MAGIC):
        raise ValueError("Passwort falsch oder Datei beschädigt")
    return json.loads(data[len(MAGIC):].decode("utf-8"))


def read_secrets(path, password):
    """Verschlüsselte Zugangsdaten aus einer Sicherung lesen (ValueError bei falschem Passwort)."""
    with tarfile.open(path, "r:gz") as tar:
        try:
            m = tar.extractfile("secrets.enc")
        except KeyError:
            m = None
        if not m:
            raise ValueError("Diese Sicherung enthält keine verschlüsselten Zugangsdaten")
        return decrypt_secrets(m.read(), str(password or ""))


def apply_secrets(sec, only_missing=False):
    """Zugangsdaten in die Einstellungen (und auth.json) schreiben; only_missing: nur leere Felder füllen."""
    p = BASE / "config" / "web_settings.json"
    try:
        st = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(st.get("notify"), dict):
        st["notify"] = {}
    n = st["notify"]
    changed = False
    for k, v in ((sec or {}).get("notify") or {}).items():
        if k in SECRET_KEYS and v and not (only_missing and n.get(k)):
            n[k] = v
            changed = True
    ap = ((sec or {}).get("publish") or {}).get("app_password")
    if ap:
        pub = st.setdefault("publish", {})
        if isinstance(pub, dict) and not (only_missing and pub.get("app_password")):
            pub["app_password"] = ap
            changed = True
    for key in ("api_key", "los_locator"):
        ak = ((sec or {}).get("afutools") or {}).get(key)
        if ak:
            aft = st.setdefault("afutools", {})
            if isinstance(aft, dict) and not (only_missing and aft.get(key)):
                aft[key] = ak
                changed = True
    wk = ((sec or {}).get("wavelog") or {}).get("api_key")
    if wk:
        wl = st.setdefault("wavelog", {})
        if isinstance(wl, dict) and not (only_missing and wl.get("api_key")):
            wl["api_key"] = wk
            changed = True
    hs = (sec or {}).get("hat") or {}
    if hs.get("own_lat") is not None and hs.get("own_lon") is not None:
        hat = st.setdefault("hat", {})
        if isinstance(hat, dict) and not (only_missing and hat.get("own_lat") is not None):
            hat["own_lat"], hat["own_lon"] = hs["own_lat"], hs["own_lon"]
            changed = True
    if changed:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    auth = (sec or {}).get("auth")
    ap_ = BASE / "config" / "auth.json"
    if auth and not (only_missing and ap_.exists()):
        tmp = ap_.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(auth)
        os.replace(tmp, ap_)


def secrets_mode(v):
    """Gespeicherte/übergebene Angabe vereinheitlichen: „encrypted“ oder „none“ (alte true/false → none)."""
    return "encrypted" if v == "encrypted" else "none"


def _walk(top):
    root = BASE / top
    if not root.is_dir():
        return []
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for f in fn:
            if f.startswith(".") or f.endswith(SKIP_SUFFIX):
                continue
            p = Path(dp) / f
            out.append((p.relative_to(BASE).as_posix(), p))
    return sorted(out)


def parts_of(scope=None, parts=None):
    """Bausteine aus einer Liste (Häkchen) oder einer früheren Stufe (settings/data/all), in fester Reihenfolge."""
    if parts is not None:
        if isinstance(parts, str):
            parts = [x for x in parts.split(",") if x]
        bad = [x for x in parts if x not in PARTS]
        if bad:
            raise ValueError(f"Baustein unbekannt: {', '.join(bad)} – möglich: {', '.join(PARTS)}")
        return tuple(x for x in PARTS if x in parts)
    if scope not in SCOPES:
        raise ValueError(f"Umfang: {', '.join(SCOPES)}")
    return SCOPE_PARTS[scope]


def label(parts):
    """Kurzname für Dateiname und Liste: settings, data, all oder custom."""
    parts = tuple(parts)
    return next((k for k, v in SCOPE_PARTS.items() if v == parts), "custom")


def _eibi_own():
    """Selbst hochgeladene EiBi-Datei mitsichern (eine heruntergeladene holt der Pi wieder)."""
    try:
        st = json.loads((BASE / "data" / "eibi" / "state.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    return _walk("data/eibi") if st.get("source") == "upload" else []


def _protected_stems():
    """Namensstämme der Aufnahmen von ★-geschützten Treffern (Ton, I/Q und was dazugehört)."""
    db = BASE / "data" / "scanner.db"
    if not db.exists():
        return set()
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
        try:
            rows = c.execute("SELECT recording_path FROM peak WHERE COALESCE(protected,0)=1 AND recording_path IS NOT NULL").fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return set()
    return {Path(r[0]).stem for r in rows if r[0]}


def _classify():
    """Alle Dateien unter recordings/ und reports/ je Baustein: {part: [(arcname, Pfad)]}.
    data: Dekodierungen und SSTV-Bilder (fürs Hörer-Log); images: alle übrigen Bilder außer Spektren (Live,
    Satelliten, Wasserfälle); protected: Aufnahmen der ★-Treffer und Live-Mitschnitte; spectra: Spektrumbilder und
    was sonst in reports/ liegt; recordings: alle übrigen Aufnahmen."""
    out = {k: [] for k in PARTS}
    stems = _protected_stems()
    for arc, p in _walk("reports"):
        n = p.name
        if n.endswith(("_decode.json", "_sstv.png")):
            out["data"].append((arc, p))
        elif n.endswith(".png") and "_spectrum" not in n:
            out["images"].append((arc, p))
        else:
            out["spectra"].append((arc, p))
    for arc, p in _walk("recordings"):
        if arc.startswith("recordings/live/") or any(p.name.startswith(st) for st in stems):
            out["protected"].append((arc, p))
        else:
            out["recordings"].append((arc, p))
    return out


def _data_files():
    return [(f"data/{f}", BASE / "data" / f) for f in DATA_USER if (BASE / "data" / f).exists()] + _eibi_own()


def sizes():
    """Ungefähre Größe in Bytes: Einstellungen (immer) und je Baustein; dazu die früheren Stufen."""
    size = lambda lst: sum(p.stat().st_size for _, p in lst if isinstance(p, Path) and p.exists())
    s = size(_config_files(True)) + sum((BASE / "data" / f).stat().st_size for f in DATA_SMALL if (BASE / "data" / f).exists())
    cl = _classify()
    out = {"settings": s, "parts": {k: size(v) for k, v in cl.items()}}
    out["parts"]["data"] += sum((BASE / "data" / f).stat().st_size for f in DATABASES if (BASE / "data" / f).exists()) + size(_data_files())
    out["data"] = s + sum(out["parts"][k] for k in DEFAULT_PARTS)
    out["all"] = s + sum(out["parts"].values())
    return out


def _db_snapshot(name, tmpdir):
    """Stimmige Kopie einer SQLite-Datenbank über die Sicherungsfunktion (auch während geschrieben wird)."""
    src = BASE / "data" / name
    if not src.exists():
        return None
    dst = Path(tmpdir) / name
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    b = sqlite3.connect(dst)
    try:
        a.backup(b)
        if name == "scanner.db":
            strip_private(b)
    finally:
        b.close()
        a.close()
    return dst


def strip_private(db):
    """Nachrichten privater MeshCore-Kanäle kommen in keine Sicherung (1.8.124) – gelöscht in der Kopie, mit
    secure_delete überschrieben (sonst stünde der Text noch in freien Seiten der Datei)."""
    try:
        if "private" not in {r[1] for r in db.execute("PRAGMA table_info(mesh_msg)")}:
            return
        db.execute("PRAGMA secure_delete = ON")
        db.execute("DELETE FROM mesh_msg WHERE private = 1")
        db.commit()
    except sqlite3.Error:
        pass


def _mem_available():
    try:
        for line in open("/proc/meminfo", encoding="ascii"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return 0


CG_RESERVE = 150 * 1024 * 1024   # so viel muss unter der Grenze des Dienstes neben den Kopien frei bleiben (1.8.204)


def snapshot_dir(parts=None):
    """Wohin die Kopien der Datenbanken für die Sicherung kommen (1.8.188) – bisher immer auf die Speicherkarte
    (data/), bei jeder Sicherung so groß wie die Datenbanken. Jetzt:
      1. Arbeitsspeicher (/dev/shm), wenn die Kopien höchstens 40 % des freien Speichers brauchen und der RAM-Ordner
         Platz hat (dann bleibt genug für den Rest) – seit 1.8.204 auch nur, wenn sie unter die Speichergrenze des
         eigenen Dienstes passen und noch CG_RESERVE übrig bleibt: Dateien im RAM-Ordner zählen zu dieser Grenze
         (Zeitplaner 750 MB, Webserver 500 MB), sonst lagert der Dienst aus oder wird mitten in der Sicherung beendet,
      2. sonst der Sicherungs-Stick, wenn er eingehängt ist und Platz hat,
      3. sonst wie bisher die Speicherkarte.
    Rückgabe (Ordner, Kurzname für das Protokoll)."""
    need = 0
    if parts is None or "data" in parts:
        for name in DATABASES:
            for suf in ("", "-wal"):
                try:
                    need += (BASE / "data" / (name + suf)).stat().st_size
                except OSError:
                    pass
    return scratch_dir(int(need * 1.1) + 8 * 1024 * 1024)


def scratch_dir(need):
    """Ablage für need Bytes, die nur kurz gebraucht werden (Datenbank-Kopien der Sicherung, Datenbank der
    Probeprüfung): RAM, sonst Sicherungs-Stick, sonst Karte – Regeln siehe snapshot_dir. Rückgabe (Ordner, Kurzname)."""
    shm = Path("/dev/shm")
    try:
        import memcg
        room = memcg.own_headroom()                     # None: keine Grenze (Speicherverwaltung aus)
    except Exception:
        room = None
    try:
        if shm.is_dir() and os.access(shm, os.W_OK) and need <= 0.4 * _mem_available() \
                and shutil.disk_usage(shm).free >= need + 64 * 1024 * 1024 \
                and (room is None or need + CG_RESERVE <= room):
            return shm, "RAM"
    except OSError:
        pass
    try:
        import storage as STO
        if STO.mounted(STO.USB_MP):
            d = Path(STO.USB_MP) / ".hesperosdx-tmp"
            d.mkdir(exist_ok=True)
            if shutil.disk_usage(d).free >= need + 64 * 1024 * 1024:
                return d, "USB-Stick"
    except Exception:
        pass
    return BASE / "data", "Speicherkarte"


# Fortschritt des laufenden Sicherungslaufs (1.8.118) – fürs Dashboard („Jetzt sichern“), nur im Arbeitsspeicher.
# phase: pack (Dateien packen) · upload (Server/Cloud: hochladen) · done. raw_*: Rohdaten (vor dem Packen),
# out: geschriebene Bytes (gepackt), sent/total/rate/eta: Hochladen laut rclone.
PROGRESS = {}


def progress_reset(phase="pack"):
    PROGRESS.clear()
    PROGRESS.update(phase=phase, t0=time.time(), raw_done=0, raw_total=0, files_done=0, files_total=0, out=0)


def write(fileobj, scope="data", secrets="none", stream=False, parts=None):
    """Sicherung als tar.gz in fileobj schreiben (stream=True: ohne Zurückspulen, für die direkte Ausgabe).
    parts: Bausteine (PARTS), sonst aus der früheren Stufe scope. secrets: „none“ oder „encrypted“."""
    parts = parts_of(scope, parts)
    scope = label(parts)
    mode = secrets_mode(secrets)
    enc = None
    if mode == "encrypted":
        if not key_set():
            raise ValueError("Für verschlüsselte Zugangsdaten zuerst ein Passwort festlegen (System → Sicherung)")
        enc = encrypt_secrets(KEY_FILE.read_text(encoding="utf-8").strip())
    st = _settings()
    files = _config_files()
    files += [(f"data/{f}", BASE / "data" / f) for f in DATA_SMALL if (BASE / "data" / f).exists()]
    snap_dir, PROGRESS["snap_where"] = snapshot_dir(parts)
    with tempfile.TemporaryDirectory(dir=snap_dir) as td:
        if "data" in parts:
            for name in DATABASES:
                snap = _db_snapshot(name, td)
                if snap:
                    files.append((f"data/{name}", snap))
            files += _data_files()
        cl = _classify()
        for k in parts:
            files += cl[k]
        manifest = {"format": FORMAT, "app": "Hesperos DX", "version": _version(),
                    "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": socket.gethostname(),
                    "call": st.get("my_call", ""), "locator": st.get("my_locator", ""), "scope": scope, "parts": list(parts),
                    "secrets": mode, "files": len(files)}
        def _size(src):
            try:
                return len(src) if isinstance(src, (bytes, bytearray)) else Path(src).stat().st_size
            except OSError:
                return 0
        PROGRESS.update(raw_total=sum(_size(src) for _, src in files), files_total=len(files), raw_done=0, files_done=0)
        with tarfile.open(fileobj=fileobj, mode="w|gz" if stream else "w:gz") as tar:
            data = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
            ti = tarfile.TarInfo("manifest.json")
            ti.size, ti.mtime = len(data), int(time.time())
            tar.addfile(ti, io.BytesIO(data))
            if enc:
                ti = tarfile.TarInfo("secrets.enc")
                ti.size, ti.mtime = len(enc), int(time.time())
                tar.addfile(ti, io.BytesIO(enc))
            for arc, src in files:
                if isinstance(src, (bytes, bytearray)):
                    ti = tarfile.TarInfo(arc)
                    ti.size, ti.mtime = len(src), int(time.time())
                    tar.addfile(ti, io.BytesIO(src))
                else:
                    try:
                        tar.add(str(src), arcname=arc, recursive=False)
                    except FileNotFoundError:
                        if str(src).startswith(str(td)):         # Datenbank-Kopie weg (RAM-Ordner geleert?): abbrechen
                            raise RuntimeError("Datenbank-Kopie für die Sicherung verschwunden – Sicherung abgebrochen")
                        pass                                   # zwischendurch gelöscht (Aufräumen)
                PROGRESS["raw_done"] = PROGRESS.get("raw_done", 0) + _size(src)
                PROGRESS["files_done"] = PROGRESS.get("files_done", 0) + 1
    return manifest


def filename(scope):
    return f"hesperosdx-backup-{time.strftime('%Y%m%d-%H%M')}-{scope}.tar.gz"


def info(path):
    """Inhaltsliste einer Sicherung prüfen und zurückgeben (wirft ValueError bei fremden Dateien)."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            m = tar.extractfile("manifest.json")
            man = json.loads(m.read().decode("utf-8")) if m else None
            names = tar.getnames()
    except (tarfile.TarError, KeyError, OSError, json.JSONDecodeError) as e:
        raise ValueError(f"keine Hesperos-Sicherung ({type(e).__name__})")
    if not man or man.get("app") not in ("HamScanPi", "Hesperos DX"):
        raise ValueError("keine Hesperos-Sicherung (Inhaltsliste fehlt)")
    man["size"] = Path(path).stat().st_size
    man["has_db"] = any(n in ("data/scanner.db", "data/sysmon.db") for n in names)
    man["has_recordings"] = any(n.startswith(("recordings/", "reports/")) for n in names)
    man["secrets_enc"] = "secrets.enc" in names
    # Zugangsdaten: verschlüsselt, im Klartext (Sicherungen bis 1.8.21) oder keine
    man["secrets"] = "encrypted" if man["secrets_enc"] else ("plain" if man.get("secrets") is True else "none")
    return man


def _safe_members(tar):
    for m in tar.getmembers():
        n = m.name
        if n in ("manifest.json", "secrets.enc"):
            continue
        if n.startswith("/") or ".." in Path(n).parts or not n.startswith(ALLOWED_TOP):
            raise ValueError(f"unerlaubter Pfad in der Sicherung: {n}")
        if not (m.isfile() or m.isdir()):
            raise ValueError(f"unerlaubter Eintrag in der Sicherung: {n}")
        yield m


def restore(path, wait=True, log=print, secrets=None):
    """Sicherung einspielen: unter der Stick-Sperre (kein Scan, kein Überflug), bisherigen Stand von config/
    und data/ nach restore-previous/<zeit>/ legen, dann auspacken. Aufnahmen werden ergänzt, nicht gelöscht.
    secrets: entschlüsselte Zugangsdaten aus der Sicherung (read_secrets) – ohne sie bleiben die des Pi erhalten."""
    man = info(path)
    keep = current_secrets()
    lock = open(BASE / "data" / "scan.lock", "a")
    if wait:
        log("warte, bis kein Scan und kein Überflug läuft …")
        fcntl.flock(lock, fcntl.LOCK_EX)
    else:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Scan oder Überflug läuft – später noch einmal")
    try:
        aside = BASE / "restore-previous" / time.strftime("%Y%m%d-%H%M%S")
        aside.mkdir(parents=True, exist_ok=True)
        for top in ("config", "data"):
            src = BASE / top
            if src.is_dir():
                shutil.copytree(src, aside / top, ignore=shutil.ignore_patterns(
                    "*.lock", "*.pid", "restore_upload.tar.gz", "tmp*"), dirs_exist_ok=True)
        log(f"bisheriger Stand gesichert: {aside.relative_to(BASE)}")
        n = 0
        with tarfile.open(path, "r:gz") as tar:
            for m in _safe_members(tar):
                dst = BASE / m.name
                if m.isdir():
                    dst.mkdir(parents=True, exist_ok=True)
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name(f".{dst.name}.restore")
                with tar.extractfile(m) as f, open(tmp, "wb") as out:
                    shutil.copyfileobj(f, out, 1 << 20)
                os.utime(tmp, (m.mtime, m.mtime))
                if dst.suffix == ".db":                      # alte WAL-/SHM-Dateien gehören nicht zur neuen Datenbank
                    for ext in ("-wal", "-shm"):
                        Path(str(dst) + ext).unlink(missing_ok=True)
                os.replace(tmp, dst)
                n += 1
        if secrets:
            apply_secrets(secrets)
            log("Zugangsdaten aus der Sicherung übernommen (entschlüsselt)")
        apply_secrets(keep, only_missing=True)               # was die Sicherung nicht hat, behält der Pi
        log(f"{n} Dateien eingespielt (Sicherung vom {man['created']}, Version {man['version']}, Umfang {man['scope']})")
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    try:                                                     # Konfiguration auf den aktuellen Stand bringen
        import subprocess
        subprocess.run([sys.executable, str(BASE / "bin" / "migrate_config.py")], cwd=BASE, timeout=120,
                       capture_output=True)
    except Exception:
        pass
    return man


def apply_pending(log=print):
    """Für den Scheduler: eine im Dashboard bestätigte Wiederherstellung ausführen (wenn der Stick frei ist).
    Rückgabe True, wenn eingespielt wurde (der Aufrufer startet dann neu)."""
    if not PENDING.exists():
        return False
    try:
        sec = json.loads(RESTORE_SECRETS.read_text(encoding="utf-8")) if RESTORE_SECRETS.exists() else None
    except (OSError, ValueError):
        sec = None
    try:
        restore(UPLOAD, wait=False, log=log, secrets=sec)
    except RuntimeError:
        return False                                         # Stick belegt: nächste Runde
    PENDING.unlink(missing_ok=True)
    UPLOAD.unlink(missing_ok=True)
    RESTORE_SECRETS.unlink(missing_ok=True)
    return True


def prepare_secrets(password):
    """Beim Bestätigen im Dashboard: Zugangsdaten der hochgeladenen Sicherung mit dem Passwort entschlüsseln
    (prüft es gleich) und bis zum Einspielen nur für den Benutzer lesbar ablegen. Ohne Passwort: nichts."""
    RESTORE_SECRETS.unlink(missing_ok=True)
    if not password:
        return False
    sec = read_secrets(UPLOAD, password)
    fd = os.open(RESTORE_SECRETS, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(sec, f)
    return True


# ---------------------------------------------------------------- automatische Sicherung
AUTO_STATE = BASE / "data" / "backup_state.json"


def auto_cfg(settings=None):
    if settings is None:
        try:
            settings = json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
        except Exception:
            settings = {}
    c = dict(settings.get("auto_backup") or {})
    c.setdefault("enabled", False)
    c.setdefault("interval", "daily")                 # daily | weekly (sonntags)
    c.setdefault("hour", 3)
    c.setdefault("dir", "")
    c.setdefault("scope", "data")
    try:                                                # Bausteine (1.8.85); früher nur die Stufe
        c["parts"] = list(parts_of(c.get("scope"), c.get("parts")))
    except ValueError:
        c["parts"] = list(DEFAULT_PARTS)
    c["secrets"] = secrets_mode(c.get("secrets"))       # seit 1.8.22: none | encrypted (nie mehr Klartext)
    c.setdefault("keep", 7)
    c.setdefault("target", {})
    t = c.get("target") or {}
    if t.get("kind") in ("usb", "nas"):                 # gewähltes Ziel (System → Sicherung): Ordner ergibt sich daraus
        import storage as STO
        c["dir"] = str(STO.host_dir(STO.USB_MP if t["kind"] == "usb" else STO.NAS_MP))
    elif t.get("kind") == "remote":
        import remote as RM
        c["dir"] = f"{t.get('host')}: {RM.host_dir(t)}"
    return c


def auto_state():
    try:
        return json.loads(AUTO_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def candidates():
    """Mögliche Ziele: eingehängte USB-Sticks/Laufwerke unter /media und /mnt (beschreibbar)."""
    out = []
    for root in (Path("/media"), Path("/mnt")):
        try:
            for p in sorted(root.rglob("*")):
                if len(p.relative_to(root).parts) > 2 or not p.is_dir():
                    continue
                if os.path.ismount(p) and os.access(p, os.W_OK):
                    du = shutil.disk_usage(p)
                    out.append({"dir": str(p), "free_gb": round(du.free / 1e9, 1)})
        except (OSError, ValueError):
            continue
    return out


def _probe(p):
    """Ordner anlegen und eine kleine Datei schreiben und löschen. Rückgabe Fehlertext oder None."""
    try:
        p.mkdir(parents=True, exist_ok=True)
        f = p / ".hesperos-probe"
        f.write_bytes(b"ok")
        f.unlink()
        return None
    except OSError as e:
        import errno
        if e.errno == errno.EIO:
            return "Ein-/Ausgabefehler"
        if e.errno == errno.EROFS:
            return "nur noch lesbar – das Dateisystem hat Fehler gemeldet"
        if e.errno == errno.ENOSPC:
            return "voll"
        return e.strerror or str(e)


def check_dir(d, target=None):
    """Ziel prüfen: vorhanden, eingehängt (nicht die SD-Karte selbst), beschreibbar. Rückgabe Fehlertext oder None."""
    if not d:
        return "kein Sicherungsziel gewählt"
    p = Path(d)
    t = target or {}
    if t.get("kind") == "remote":                       # Server (1.8.94): Verbindung prüft run_auto selbst
        return None
    if t.get("kind") in ("usb", "nas"):
        import storage as STO
        mp = STO.USB_MP if t["kind"] == "usb" else STO.NAS_MP
        if not STO.mounted(mp):
            st = STO.read_state()
            if t["kind"] == "usb":
                return (f"USB-Stick „{t.get('label') or t.get('uuid')}“ ist ausgeworfen – abziehen und wieder anstecken"
                        if st.get("ejected") else f"USB-Stick „{t.get('label') or t.get('uuid')}“ steckt nicht"
                        + (f" ({st['usb_error']})" if st.get("usb_error") else ""))
            return f"Netzwerkfreigabe {t.get('share')} nicht erreichbar" + (f" ({st['nas_error']})" if st.get("nas_error") else "")
        err = _probe(p)
        if err and t["kind"] == "usb" and t.get("uuid"):
            # Ein-/Ausgabefehler: meist war der Stick kurz vom USB getrennt und die alte Einhängung ist tot –
            # einmal aus- und wieder einhängen, dann noch einmal versuchen
            import applog
            ok, out = STO.remount_usb(t["uuid"], applog.log, f"Sicherung: {err}")
            err = _probe(p) if ok else f"neu einhängen fehlgeschlagen: {STO._fail(out)}"
            if err:
                return (f"USB-Stick „{t.get('label') or t.get('uuid')}“ lässt sich nicht beschreiben ({err}). Abziehen und "
                        "wieder anstecken; hilft das nicht, den Stick am PC prüfen (Dateisystem reparieren) oder einen "
                        "anderen nehmen. Setzt er sich öfter zurück: über einen aktiven USB-Hub anschließen.")
        elif err:
            return f"Ordner {d} lässt sich nicht anlegen oder beschreiben ({err})"
        return None
    if not p.is_dir():
        return f"Zielordner {d} gibt es nicht (USB-Stick nicht eingesteckt oder Freigabe nicht eingehängt?)"
    if not os.access(p, os.W_OK):
        return f"Zielordner {d} ist nicht beschreibbar"
    try:
        if os.stat(p).st_dev == os.stat(BASE).st_dev:
            return f"{d} liegt auf demselben Laufwerk wie Hesperos DX – eine Sicherung dort hilft bei einem Kartenausfall nicht"
    except OSError:
        pass
    return None


def run_auto(cfg=None, log=print):
    """Sicherung in den Zielordner schreiben (erst .part, dann umbenennen), alte über „keep“ hinaus löschen."""
    cfg = cfg or auto_cfg()
    progress_reset()
    if (cfg.get("target") or {}).get("kind") in ("usb", "nas"):
        try:
            import storage as STO
            STO.ensure_now()
        except Exception:
            pass
    try:
        parts = parts_of(cfg.get("scope") if cfg.get("scope") in SCOPES else "data", cfg.get("parts"))
    except ValueError:
        parts = DEFAULT_PARTS
    if (cfg.get("target") or {}).get("kind") == "remote":
        return _run_remote(cfg, parts, log)
    err = check_dir(cfg.get("dir"), cfg.get("target"))
    if err:
        raise RuntimeError(err)
    d = Path(cfg["dir"])
    out = d / filename(label(parts))
    tmp = out.with_suffix(".part")
    with open(tmp, "wb") as f:
        man = write(f, secrets=secrets_mode(cfg.get("secrets")), parts=parts)
    os.replace(tmp, out)
    st = {"last": time.time(), "file": str(out), "size": out.stat().st_size, "files": man["files"], "error": None}
    keep = max(1, int(cfg.get("keep", 7)))
    # nach dem Namen (Datum und Uhrzeit stehen darin) – die gerade geschriebene Datei bleibt immer
    import storage as STO                             # alte (hamscanpi-backup-…) und neue Namen zusammen, nach Datum
    others = sorted((p for p in d.iterdir() if p != out and STO.BACKUP_RE.match(p.name)),
                    key=lambda p: STO.backup_stamp(p.name), reverse=True)
    old = others[max(0, keep - 1):]
    for p in old:
        try:
            p.unlink()
        except OSError:
            pass
    AUTO_STATE.write_text(json.dumps(st), encoding="utf-8")
    log(f"Sicherung: {out} ({out.stat().st_size / 1e6:.1f} MB, {man['files']} Dateien, {len(old)} alte gelöscht, "
        f"Datenbank-Kopie: {PROGRESS.get('snap_where') or '–'})")
    return st


def _spool_stick(cfg, log=print):
    """Zwischenspeicher für Nextcloud auf dem Sicherungs-Stick statt auf der Speicherkarte (1.8.183): Ist als Ziel
    Server/Cloud gewählt, wurde der Stick bisher nie eingehängt – der Zwischenspeicher landete deshalb auf der Karte.
    Jetzt wird der früher gewählte Stick (gemerkt unter „saved“) eingehängt, wenn er steckt und nicht ausgeworfen
    wurde. Rückgabe True, wenn er dafür eingehängt wurde (dann danach wieder aushängen)."""
    import storage as STO
    u = (((cfg.get("saved") or {}).get("usb")) or {}).get("uuid")
    if not u or STO.mounted(STO.USB_MP) or not STO._present(u) or STO.read_state().get("ejected"):
        return False
    ok, out = STO.helper("mount-usb", u)
    if not ok:
        log(f"Sicherung: Stick für den Zwischenspeicher ließ sich nicht einhängen – nehme die Speicherkarte ({out[-120:]})")
    return bool(ok)


def _run_remote(cfg, parts, log):
    """Server/Cloud (1.8.94): direkt hochladen – nichts auf der Speicherkarte –, dann alte über „keep“ hinaus löschen."""
    import remote as RM
    import storage as STO
    t = cfg["target"]
    if not RM.CONF.exists():
        raise RuntimeError("Server-Zugang fehlt – unter System → Sicherung neu eintragen")
    name = filename(label(parts))
    need = 0
    if t.get("rtype") in RM.SPOOLING:                  # Zwischenspeicher nötig: Größe vorher schätzen (unkomprimiert)
        sz = sizes()
        need = sz["settings"] + sum(sz["parts"].get(k, 0) for k in parts)
    mounted_here = _spool_stick(cfg, log) if t.get("rtype") in RM.SPOOLING else False
    try:
        size, man = RM.upload(lambda f: write(f, secrets=secrets_mode(cfg.get("secrets")), stream=True, parts=parts), name, t,
                              need=need, progress=PROGRESS, log=log)
    finally:
        if mounted_here:                                # nur wieder aushängen, was diese Sicherung eingehängt hat
            STO.helper("umount-usb")
    keep = max(1, int(cfg.get("keep", 7)))
    gone = RM.prune(t, STO.BACKUP_RE, keep, STO.backup_stamp, name)
    where = f"{RM.TYPES[t['rtype']][0].split(' ')[0]} {t.get('host')}"
    st = {"last": time.time(), "file": f"{where}: {RM.host_dir(t)}/{name}", "size": size, "files": man["files"], "error": None}
    AUTO_STATE.write_text(json.dumps(st), encoding="utf-8")
    log(f"Sicherung: {RM.TYPES[t['rtype']][0].split(' ')[0]} {name} ({size / 1e6:.1f} MB, {man['files']} Dateien, "
        f"{gone} alte gelöscht, Datenbank-Kopie: {PROGRESS.get('snap_where') or '–'}"
        f"{', als Datenstrom' if PROGRESS.get('mode') == 'stream' else ', mit Zwischenspeicher' if PROGRESS.get('mode') == 'spool' else ''})")   # ohne Adresse
    return st


def reset_error():
    """Alte Fehlermeldung vergessen (Sicherung ausgeschaltet, anderes Ziel gewählt): Hinweis und rote Zeile weg."""
    st = auto_state()
    if st.get("error") or st.get("tried_day"):
        st.pop("error", None); st.pop("tried_day", None)
        try:
            AUTO_STATE.write_text(json.dumps(st), encoding="utf-8")
        except OSError:
            pass
    try:
        import notices as NT
        NT.clear("auto_backup", "Einstellung geändert")
    except Exception:
        pass


def migrate_plain_secrets():
    """Bis 1.8.21 kamen die Zugangsdaten im Klartext in die automatische Sicherung („secrets“: true). Seit 1.8.22
    gibt es das nicht mehr: einmal auf „ohne“ umstellen und Bescheid sagen (verschlüsselt geht es auf Wunsch)."""
    import settings_io as SIO
    p = BASE / "config" / "web_settings.json"

    def fix(st):
        ab = st.get("auto_backup")
        if not isinstance(ab, dict) or ab.get("secrets") is not True:
            return False
        ab["secrets"] = "none"
        return True
    if not p.exists() or not SIO.update(p, fix):
        return False
    import notices as NT
    NT.event("backup_secrets", "info", "storage", "Sicherungen ohne Zugangsdaten im Klartext",
             "Die automatische Sicherung nimmt Mail-Passwort, Tokens und Zugangsschutz nicht mehr im Klartext mit.",
             fix="Wer sie trotzdem in der Sicherung haben will: System → Sicherung → „Zugangsdaten verschlüsselt“ "
                 "mit eigenem Passwort (auf eigenes Risiko).", notify=False)
    return True


# ------------------------------------------------------------------ Probeprüfung (1.8.211)
#
# Einmal im Monat, kurz nach der Nachtsicherung, wird die neueste eigene Sicherung vom Ziel zurückgeholt und geprüft –
# eingespielt wird nichts. Vom Server als Datenstrom (rclone cat), vom Stick/der Freigabe direkt gelesen; nur die
# Datenbanken kommen kurz in eine Ablage (scratch_dir: RAM, Stick oder Karte) und werden gleich wieder gelöscht.
# Geprüft: jede Datei lesbar (gzip-Prüfsumme bis zum Ende), erlaubte Pfade, Inhaltsliste, Zahl der Dateien,
# Datenbanken (SQLite quick_check, Zahl der Treffer und Stationseinträge), verschlüsselte Zugangsdaten mit dem
# gespeicherten Passwort lesbar (nur im Speicher entschlüsselt, Inhalt verworfen – nie angezeigt, nie protokolliert).
# Ergebnis: data/backup_verify.json; „unreachable“ (Ziel nicht erreichbar) ist kein Fehler der Sicherung.
VERIFY_STATE = BASE / "data" / "backup_verify.json"
VERIFY_LOCK = BASE / "data" / "backup_verify.lock"
VERIFY_EVERY_S = 28 * 86400
VERIFY_PROGRESS = {}


def verify_state():
    try:
        return json.loads(VERIFY_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


class _Count:
    """Gelesene Bytes zählen (Fortschritt im Dashboard)."""

    def __init__(self, f):
        self.f, self.n = f, 0

    def read(self, n=-1):
        b = self.f.read(n)
        self.n += len(b)
        VERIFY_PROGRESS["read"] = self.n
        return b


def newest_backup(cfg):
    """Neueste eigene Sicherung am eingestellten Ziel. Rückgabe dict(name, size, where, path | rel, remote)."""
    import storage as STO
    t = cfg.get("target") or {}
    host = socket.gethostname() or "hesperosdx"
    if t.get("kind") == "remote":
        import remote as RM
        if not RM.CONF.exists():
            raise ConnectionError("Server-Zugang fehlt – unter System → Sicherung neu eintragen")
        try:
            own = [x for x in RM.list_backups(t, STO.BACKUP_RE, strict=True) if x["host"] == host]
        except RuntimeError as e:
            raise ConnectionError(str(e))
        if not own:
            raise LookupError("keine Sicherung dieses Pi auf dem Server gefunden")
        x = max(own, key=lambda x: STO.backup_stamp(x["name"]))
        return {"name": x["name"], "size": x.get("size"), "rel": x["path"], "remote": True,
                "where": RM.TYPES.get(t.get("rtype"), ("Server",))[0].split(" ")[0]}
    if t.get("kind") in ("usb", "nas"):
        try:
            STO.ensure_now()
        except Exception:
            pass
        if not STO.mounted(STO.USB_MP if t["kind"] == "usb" else STO.NAS_MP):
            raise ConnectionError("USB-Stick steckt nicht" if t["kind"] == "usb" else "Netzwerkfreigabe nicht erreichbar")
    d = Path(cfg.get("dir") or "")
    if not cfg.get("dir") or not d.is_dir():
        raise ConnectionError(f"Zielordner {cfg.get('dir') or '–'} nicht erreichbar")
    files = [f for f in d.iterdir() if STO.BACKUP_RE.match(f.name) and f.is_file()]
    if not files:
        raise LookupError("keine Sicherung im Zielordner gefunden")
    f = max(files, key=lambda f: STO.backup_stamp(f.name))
    return {"name": f.name, "size": f.stat().st_size, "path": str(f), "remote": False,
            "where": {"usb": "USB-Stick", "nas": "Freigabe"}.get(t.get("kind"), "Ordner")}


def _check_db(path, name):
    out = {"mb": round(path.stat().st_size / 1e6, 1)}
    con = sqlite3.connect(str(path), timeout=5)
    try:
        r = con.execute("PRAGMA quick_check").fetchall()
        out["check"] = "ok" if r and r[0][0] == "ok" and len(r) == 1 else "; ".join(str(x[0]) for x in r[:3])[:200]
        tables = {x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for tb, key in (("peak", "peaks"), ("heard", "heard")):
            if tb in tables:
                out[key] = con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0]
    except sqlite3.Error as e:
        out["check"] = f"{type(e).__name__}: {e}"[:200]
    finally:
        con.close()
    return out


def verify_stream(f):
    """Sicherung aus dem Datenstrom f (tar.gz) prüfen. Rückgabe (Ergebnis, Probleme). Beschädigung → Probleme."""
    import gzip
    import zlib
    res = {"files": 0, "manifest": None, "db": {}, "secrets": "none", "scratch": None}
    problems = []
    blob = None
    cnt = _Count(f)
    gz = gzip.GzipFile(fileobj=cnt, mode="rb")
    try:
        with tarfile.open(fileobj=gz, mode="r|") as tar:
            first = True
            for m in tar:
                n = m.name
                if first and n != "manifest.json":
                    problems.append("Inhaltsliste fehlt am Anfang")
                first = False
                if n not in ("manifest.json", "secrets.enc") and (n.startswith("/") or ".." in Path(n).parts
                                                                   or not n.startswith(ALLOWED_TOP)):
                    problems.append(f"unerlaubter Pfad: {n[:80]}")
                    continue
                if not (m.isfile() or m.isdir()):
                    problems.append(f"unerlaubter Eintrag: {n[:80]}")
                    continue
                if m.isdir():
                    continue
                fo = tar.extractfile(m)
                if n == "manifest.json":
                    try:
                        res["manifest"] = json.loads(fo.read(1 << 20).decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        problems.append("Inhaltsliste unlesbar")
                    continue
                if n == "secrets.enc":
                    blob = fo.read(1 << 20)
                    continue
                res["files"] += 1
                if n in tuple(f"data/{x}" for x in DATABASES):
                    d, where = scratch_dir(int(m.size * 1.1) + 8 * 1024 * 1024)
                    res["scratch"] = where
                    try:
                        tdo = tempfile.TemporaryDirectory(dir=d, prefix=".hsp-verify-")
                    except OSError as e:
                        raise ScratchError(f"{where}: {e.strerror or e}")
                    with tdo as td:
                        dst = Path(td) / Path(n).name
                        try:
                            out = open(dst, "wb")
                        except OSError as e:
                            raise ScratchError(f"{where}: {e.strerror or e}")
                        with out:
                            while True:
                                chunk = fo.read(1 << 20)     # Lesefehler = Archiv beschädigt, Schreibfehler = Ablage
                                if not chunk:
                                    break
                                try:
                                    out.write(chunk)
                                except OSError as e:
                                    raise ScratchError(f"{where}: {e.strerror or e}")
                        res["db"][Path(n).name] = _check_db(dst, Path(n).name)
                    continue
                while fo.read(1 << 20):                   # lesen = prüfen (gzip-Prüfsumme am Ende)
                    pass
        while gz.read(1 << 20):                           # bis zum Ende des gzip-Stroms: dort steht die Prüfsumme
            pass
    except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
        problems.append(f"Archiv beschädigt: {type(e).__name__}: {e}"[:200])
    res["bytes"] = cnt.n
    man = res["manifest"]
    if not man:
        problems.append("keine Hesperos-Sicherung (Inhaltsliste fehlt)")
    else:
        if man.get("app") not in ("HamScanPi", "Hesperos DX"):
            problems.append("keine Hesperos-Sicherung (fremde Inhaltsliste)")
        want = int(man.get("files") or 0)
        res["files_expected"] = want
        miss = want - res["files"]
        if miss > max(3, want // 50):                     # einzelne Dateien können beim Packen gerade gelöscht werden
            problems.append(f"{miss} von {want} Dateien fehlen")
        if "data" in (man.get("parts") or []) or man.get("scope") in ("data", "all"):
            for name in DATABASES:
                if name not in res["db"] and name == "scanner.db":
                    problems.append(f"Datenbank {name} fehlt")
        if man.get("secrets") == "encrypted" or blob is not None:
            if blob is None:
                res["secrets"] = "missing"
                problems.append("Zugangsdaten fehlen, obwohl die Sicherung sie verschlüsselt enthalten soll")
            elif not key_set():
                res["secrets"] = "no_key"
            else:
                try:
                    sec = decrypt_secrets(blob, KEY_FILE.read_text(encoding="utf-8").strip())
                    res["secrets"] = "ok" if isinstance(sec, dict) else "bad"
                    del sec
                except Exception:
                    res["secrets"] = "bad"
                if res["secrets"] == "bad":
                    problems.append("Zugangsdaten lassen sich mit dem gespeicherten Passwort nicht entschlüsseln")
    for name, x in res["db"].items():
        if x.get("check") != "ok":
            problems.append(f"Datenbank {name} beschädigt: {x.get('check')}")
    return res, problems


class ScratchError(Exception):
    """Ablage für die Datenbank der Probeprüfung voll oder nicht beschreibbar – kein Fehler der Sicherung."""


def verify(cfg=None):
    """Probeprüfung der neuesten Sicherung (nie zwei gleichzeitig). Ergebnis in VERIFY_STATE und als Rückgabe:
    kind ok | defect (Sicherung fehlerhaft) | unreachable (Ziel nicht erreichbar, nichts geprüft) | busy."""
    cfg = cfg or auto_cfg()
    VERIFY_LOCK.parent.mkdir(parents=True, exist_ok=True)
    lk = open(VERIFY_LOCK, "a")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lk.close()
        return {"kind": "busy"}
    t0 = time.time()
    VERIFY_PROGRESS.clear()
    VERIFY_PROGRESS.update(running=True, t0=t0, read=0, total=None, name=None)
    out = {"t": t0, "kind": "unreachable"}
    try:
        try:
            nb = newest_backup(cfg)
        except LookupError as e:                              # Ziel erreichbar, aber keine Sicherung darin
            out.update(kind="defect", problems=[str(e)])
            return out
        except (ConnectionError, OSError) as e:
            out.update(error=str(e)[:300])
            return out
        VERIFY_PROGRESS.update(total=nb.get("size"), name=nb["name"])
        out.update(name=nb["name"], size=nb.get("size"), where=nb["where"])
        err = None
        try:
            if nb["remote"]:
                import remote as RM
                proc = RM.open_stream(cfg.get("target") or {}, nb["rel"])
                try:
                    res, problems = verify_stream(proc.stdout)
                    if problems:                              # Rest lesen: sonst bricht rclone ab und es sähe aus wie Netz
                        try:
                            while proc.stdout.read(1 << 20):
                                pass
                        except Exception:
                            pass
                finally:
                    err = RM.finish_stream(proc)
            else:
                with open(nb["path"], "rb") as f:
                    res, problems = verify_stream(f)
        except ScratchError as e:
            out.update(error=f"keine Ablage für die Datenbank: {e}"[:300])
            return out
        except (RuntimeError, ValueError, OSError) as e:      # rclone fehlt, Datei nicht lesbar …
            out.update(error=str(e)[:300])
            return out
        if err:                                               # Übertragung abgebrochen: über die Sicherung sagt das nichts
            out.update(error=f"Übertragung abgebrochen: {err}"[:300])
            return out
        man = res.get("manifest") or {}
        out.update(kind="defect" if problems else "ok", problems=problems[:8], files=res["files"],
                   files_expected=res.get("files_expected"), db=res["db"], secrets=res["secrets"],
                   created=man.get("created"), version=man.get("version"), scratch=res.get("scratch"),
                   bytes=res.get("bytes"))
        return out
    finally:
        out["took_s"] = round(time.time() - t0)
        VERIFY_PROGRESS.update(running=False)
        if out.get("kind") != "busy":
            prev = verify_state()
            for k in ("tried_day", "last_checked", "last_good"):
                if k in prev:
                    out.setdefault(k, prev[k])
            if out["kind"] in ("ok", "defect"):
                out["last_checked"] = out["t"]
                out.pop("last_good", None)
            elif prev.get("kind") in ("ok", "defect"):        # nicht erreichbar: letztes echtes Ergebnis merken
                out["last_good"] = {"t": prev.get("t"), "kind": prev["kind"], "name": prev.get("name"), "text": verify_text(prev)}
            try:
                VERIFY_STATE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            _verify_notice(out)
        try:
            fcntl.flock(lk, fcntl.LOCK_UN)
        finally:
            lk.close()


def verify_text(r):
    """Kurzer Text zum Ergebnis (Protokoll, Hinweis, Dashboard)."""
    if r.get("kind") == "ok":
        db = (r.get("db") or {}).get("scanner.db") or {}
        parts = [f"{r.get('files')} Dateien lesbar"]
        if db:
            parts.append("Datenbank in Ordnung" + (f" ({db['peaks']} Treffer, {db.get('heard', 0)} Stationseinträge)"
                                                   if "peaks" in db else ""))
        parts.append({"ok": "Zugangsdaten mit dem Passwort lesbar", "no_key": "Zugangsdaten verschlüsselt (Passwort fehlt auf dem Pi)",
                      "none": "ohne Zugangsdaten"}.get(r.get("secrets"), ""))
        return " · ".join(x for x in parts if x)
    if r.get("kind") == "defect":
        return "; ".join(r.get("problems") or []) or "fehlerhaft"
    return r.get("error") or "nicht geprüft"


def _verify_notice(r):
    """Fehler der Sicherung als Hinweis (mit Meldung); behoben bei der nächsten guten Prüfung."""
    try:
        import notices as NT
        if r["kind"] == "ok":
            NT.clear("backup_verify", f"Probeprüfung {r.get('name')} in Ordnung")
        elif r["kind"] == "defect":
            NT.raise_("backup_verify", "warn", "storage", "Probeprüfung der Sicherung: Fehler gefunden",
                      f"{r.get('name') or ''}: {verify_text(r)}".lstrip(": ")[:400],
                      fix="System → Sicherung → „Jetzt sichern“, danach „Jetzt probeweise prüfen“. Bleibt der Fehler: "
                          "Sicherungsziel prüfen (Stick am PC prüfen, anderes Ziel wählen).", key="storage")
    except Exception:
        pass


def verify_log(r, log):
    """Ergebnis ins Protokoll: in Ordnung (INFO), Fehler (WARN), nicht möglich (WARN)."""
    ev = {"ok": ("INFO", "backup_verified"), "defect": ("WARN", "backup_verify_failed")}.get(r.get("kind"), ("WARN", "backup_verify_skipped"))
    log(ev[0], "backup", ev[1], name=r.get("name"), files=r.get("files"), detail=verify_text(r)[:300],
        took_s=r.get("took_s"))


def verify_due(cfg=None, now=None):
    """Monatliche Probeprüfung fällig? Automatische Sicherung an, heute schon gesichert (ohne Fehler), letzte echte
    Prüfung ≥ 28 Tage her oder nie, heute nicht schon versucht."""
    cfg = cfg or auto_cfg()
    now = time.time() if now is None else now
    if not cfg.get("enabled"):
        return False
    st, vs = auto_state(), verify_state()
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    if not st.get("last") or time.strftime("%Y-%m-%d", time.localtime(st["last"])) != today or st.get("error"):
        return False
    if vs.get("tried_day") == today:
        return False
    last = vs.get("last_checked")
    return not last or now - float(last) >= VERIFY_EVERY_S


def verify_auto(cfg, log=None):
    """Vom Takt der automatischen Sicherung: prüfen, protokollieren, den Tag merken (nicht erreichbar → morgen neu)."""
    r = verify(cfg)
    if r.get("kind") == "busy":
        return r
    vs = verify_state()
    vs["tried_day"] = time.strftime("%Y-%m-%d")
    try:
        VERIFY_STATE.write_text(json.dumps(vs, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    if log:
        verify_log(r, log)
    return r


def auto_tick(log=None):
    """Vom Scheduler einmal je Minute: fällig? (zur eingestellten Stunde, täglich bzw. sonntags, einmal)"""
    migrate_plain_secrets()
    cfg = auto_cfg()
    if not cfg.get("enabled"):
        if auto_state().get("error"):
            reset_error()                                      # ausgeschaltet: alter Fehler zählt nicht mehr
        return
    lt = time.localtime()
    if lt.tm_hour != int(cfg.get("hour", 3)) or (cfg.get("interval") == "weekly" and lt.tm_wday != 6):
        return
    st = auto_state()
    if st.get("last") and time.strftime("%Y-%m-%d", time.localtime(st["last"])) == time.strftime("%Y-%m-%d", lt):
        if verify_due(cfg):                                    # einmal im Monat kurz nach der Sicherung (1.8.211)
            verify_auto(cfg, log)
        return
    if st.get("tried_day") == time.strftime("%Y-%m-%d", lt) and st.get("error"):
        return                                                 # heute schon gescheitert: nicht jede Minute neu
    import notices as NT
    try:
        res = run_auto(cfg, log=(lambda m: log("INFO", "backup", "auto_backup", detail=m)) if log else print)
        NT.clear("auto_backup", f"Sicherung {Path(res['file']).name}")
    except Exception as e:
        st.update(error=str(e), tried_day=time.strftime("%Y-%m-%d", lt))
        AUTO_STATE.write_text(json.dumps(st), encoding="utf-8")
        NT.raise_("auto_backup", "warn", "storage", "Automatische Sicherung fehlgeschlagen", str(e),
                  fix="USB-Stick einstecken bzw. Netzwerkfreigabe oder Server prüfen (System → Sicherung → Wohin sichern).",
                  key="storage")


def main():
    ap = argparse.ArgumentParser(description="Hesperos DX sichern und wiederherstellen")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="Sicherung erstellen")
    c.add_argument("--scope", choices=SCOPES, default="data")
    c.add_argument("--parts", help="Bausteine statt --scope, mit Komma: " + ",".join(PARTS))
    c.add_argument("--secrets", choices=SECRET_MODES, default="none",
                   help="Zugangsdaten verschlüsselt mitsichern (Passwort unter System → Sicherung festlegen)")
    c.add_argument("--no-secrets", action="store_true", help=argparse.SUPPRESS)       # bis 1.8.21
    c.add_argument("-o", "--output")
    i = sub.add_parser("info", help="Inhalt einer Sicherung anzeigen")
    i.add_argument("file")
    r = sub.add_parser("restore", help="Sicherung einspielen")
    r.add_argument("file")
    r.add_argument("--yes", action="store_true", help="ohne Rückfrage")
    r.add_argument("--password", action="store_true", help="nach dem Passwort der verschlüsselten Zugangsdaten fragen")
    a = ap.parse_args()
    if a.cmd == "create":
        parts = parts_of(a.scope, a.parts)
        out = Path(a.output or filename(label(parts)))
        with open(out, "wb") as f:
            man = write(f, secrets="none" if a.no_secrets else a.secrets, parts=parts)
        print(f"{out}  ({out.stat().st_size / 1e6:.1f} MB, {man['files']} Dateien, Bausteine {', '.join(parts) or 'nur Einstellungen'}, "
              f"{'Zugangsdaten verschlüsselt' if man['secrets'] == 'encrypted' else 'ohne Zugangsdaten'})")
    elif a.cmd == "info":
        print(json.dumps(info(a.file), indent=2, ensure_ascii=False))
    else:
        man = info(a.file)
        print(f"Sicherung vom {man['created']} · Version {man['version']} · {man.get('call') or '–'} "
              f"{man.get('locator') or ''} · Umfang {man['scope']} · {man['files']} Dateien")
        if not a.yes and input("Einspielen? Der bisherige Stand wird zur Seite gelegt. [j/N] ").strip().lower() not in ("j", "ja", "y", "yes"):
            sys.exit("abgebrochen")
        sec = None
        if a.password and man.get("secrets_enc"):
            import getpass
            sec = read_secrets(a.file, getpass.getpass("Passwort der Zugangsdaten: "))
        restore(a.file, secrets=sec)
        print("Fertig. Dienste neu starten: sudo systemctl restart hesperosdx-scheduler hesperosdx-web")


if __name__ == "__main__":
    main()
