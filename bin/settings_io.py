#!/usr/bin/env python3
"""Einstellungen (config/web_settings.json) lesen und schreiben, ohne dass sich gleichzeitige Änderungen überschreiben
(1.8.98).

Bisher hieß Speichern überall: Datei lesen, ändern, ganze Datei schreiben. Kamen zwei Änderungen gleichzeitig – zwei
Felder kurz nacheinander verlassen, Webserver und Zeitplaner zur selben Zeit –, gewann die zuletzt geschriebene, die
andere war weg.

Jetzt:
* read() liefert die Einstellungen als Wörterbuch, das sich merkt, wie es beim Lesen aussah.
* write() schreibt unter einer Sperre (gilt für alle Prozesse, Datei config/.web_settings.lock): Es liest den aktuellen
  Stand und übernimmt nur, was dieser Aufruf seit seinem read() geändert hat – auch tief in verschachtelten Teilen.
  Was ein anderer inzwischen geändert hat, bleibt stehen.
* update(fn) für kurze Änderungen: lesen, fn ändern lassen, schreiben – alles unter der Sperre.
Ein Wörterbuch, das nicht von read() kommt, wird wie früher ganz geschrieben.
"""
import fcntl
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path

_TLOCK = threading.RLock()
_DEPTH = threading.local()
_DELETED = object()


class Settings(dict):
    """Einstellungen mit dem Stand beim Lesen (_orig, unverändert) – für das Zusammenführen beim Schreiben."""
    __slots__ = ("_orig",)


def _lockfile(path):
    return Path(path).with_name("." + Path(path).stem + ".lock")


@contextmanager
def locked(path):
    """Sperre für diese Einstellungsdatei: zwischen Threads und zwischen Prozessen. Wiedereintretend im selben Thread."""
    with _TLOCK:
        depth = getattr(_DEPTH, "n", 0)
        if depth:
            _DEPTH.n = depth + 1
            try:
                yield
            finally:
                _DEPTH.n -= 1
            return
        lf = _lockfile(path)
        try:
            fd = os.open(lf, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            fd = None                                    # Ordner schreibgeschützt: nur die Thread-Sperre
        try:
            if fd is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            _DEPTH.n = 1
            yield
        finally:
            _DEPTH.n = 0
            if fd is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)


def _load(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
        return json.loads(text), text
    except (OSError, ValueError):
        return None, None


def read(path, default=None):
    """Einstellungen lesen. Fehlt die Datei oder ist sie kaputt: default (wird nicht zusammengeführt)."""
    data, text = _load(path)
    if not isinstance(data, dict):
        return default if default is not None else {}
    out = Settings(data)
    out._orig = json.loads(text)                         # eigene Kopie: Änderungen an out bleiben außen vor
    return out


def merge(base, mine, cur):
    """Drei-Wege-Zusammenführung: was mine gegenüber base geändert hat, kommt in cur; der Rest von cur bleibt."""
    if not (isinstance(base, dict) and isinstance(mine, dict) and isinstance(cur, dict)):
        return mine
    out = dict(cur)
    for k in set(base) | set(mine):
        b, m = base.get(k, _DELETED), mine.get(k, _DELETED)
        if b == m:
            continue                                     # nicht von mir geändert: Stand der Datei gilt
        if m is _DELETED:
            out.pop(k, None)
        elif isinstance(b, dict) and isinstance(m, dict) and isinstance(cur.get(k), dict):
            out[k] = merge(b, m, cur[k])
        else:
            out[k] = m
    return out


def _write_raw(path, data):
    p = Path(path)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def write(path, data):
    """Schreiben: nur die eigenen Änderungen seit read() – gleichzeitige Änderungen anderer bleiben erhalten.
    Danach gilt der geschriebene Stand als neuer Ausgangspunkt (mehrmals schreiben geht)."""
    with locked(path):
        base = getattr(data, "_orig", None) if isinstance(data, Settings) else None
        cur, _t = _load(path)
        out = dict(data) if base is None else merge(base, dict(data), cur if isinstance(cur, dict) else {})
        if out != cur:                                   # nichts geändert: nicht schreiben (schont die Karte)
            _write_raw(path, out)
        if isinstance(data, Settings):
            data._orig = json.loads(json.dumps(out))
            if base is not None and out != dict(data):  # andere Änderungen sind dazugekommen: auch im Wörterbuch
                data.clear()
                data.update(out)
        return out


def update(path, fn):
    """Lesen, fn(einstellungen) ändern lassen, schreiben – unter der Sperre. Rückgabe: was fn zurückgibt."""
    with locked(path):
        st = read(path, {})
        res = fn(st)
        write(path, st)
        return res
