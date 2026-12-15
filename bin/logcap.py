#!/usr/bin/env python3
"""Textprotokolle begrenzen und ihr Ende lesen (1.8.204).

log/scan-cycle.log (Ausgabe der Scanläufe), log/satellite.log (Überflüge) und log/scheduler.log wurden nur angehängt
und nie gekürzt – auf dem Dev-Pi gut 0,4 MB Scan-Ausgabe am Tag. Das Dashboard las für die letzten 80 Zeilen jedes
Mal die ganze Datei (je Abruf rund 85 MB mehr im Webserver; mit der Speichergrenze von 500 MB lagerte er danach aus,
und im Live stockte der Ton). Jetzt:
  cap(p)         ab 5 MB wird die Datei zu <name>.1<endung> (die vorige alte Fassung fällt weg) – vor jedem Anhängen
                 aufgerufen. Ein Prozess, der gerade noch hineinschreibt, schreibt in die alte Fassung weiter.
  tail_lines(p)  die letzten n Zeilen aus dem Dateiende (höchstens ein paar 100 KB), bei Bedarf mit dem Ende der
                 alten Fassung davor.
Nur Standardbibliothek.
"""
import os
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024


TEXT_LOGS = ("scan-cycle.log", "satellite.log", "scheduler.log")


def cap_logs(log_dir):
    """Alle Textprotokolle begrenzen (1.8.216): beim Start der Weboberfläche und alle 15 min. Vorher nur vor dem
    nächsten Anhängen – läuft tagelang kein Scan (Dauerwache), blieb log/scan-cycle.log so groß (Dev-Pi: 69 MB).
    Rückgabe: die Namen der gekürzten Dateien."""
    return [n for n in TEXT_LOGS if cap(Path(log_dir) / n)]


def old_path(path):
    p = Path(path)
    return p.with_name(p.stem + ".1" + p.suffix)


def cap(path, max_bytes=None):
    """Zu groß (über max_bytes, sonst MAX_BYTES): zur alten Fassung umbenennen. Rückgabe True, wenn umbenannt."""
    p = Path(path)
    try:
        if p.stat().st_size > (max_bytes or MAX_BYTES):
            os.replace(p, old_path(p))
            return True
    except OSError:
        pass
    return False


def _tail(p, n, max_bytes):
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    if size > max_bytes and lines:
        lines = lines[1:]                                 # die erste Zeile ist angeschnitten
    return lines[-n:]


def tail_lines(path, n=80, max_bytes=None):
    """Die letzten n Zeilen (n höchstens 5000), ohne die ganze Datei zu lesen."""
    n = max(0, min(int(n), 5000))
    if not n:
        return []
    mb = max_bytes or max(256 * 1024, n * 400)
    lines = _tail(Path(path), n, mb)
    if len(lines) < n:                                    # gerade gekürzt: der Rest aus der alten Fassung
        lines = _tail(old_path(path), n - len(lines), mb) + lines
    return lines
