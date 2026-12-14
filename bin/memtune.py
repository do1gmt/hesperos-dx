#!/usr/bin/env python3
"""Freien Speicher ans System zurückgeben (1.8.198).

glibc gibt freigegebenen Speicher nicht sofort zurück, sondern behält ihn in den Speicherbereichen („Arenen“) der
Fäden. Der Webserver startet für jede Anfrage und jeden Dekoderlauf einen neuen Faden; die Dekoder (SSTV, NAVTEX,
CW/RTTY, FT8) holen sich dabei alle paar Sekunden einige MB. So sammelt sich in vielen Arenen freier, aber nicht
zurückgegebener Speicher an – ungenutzt, darum lagert ihn der Kernel aus. Auf dem Dev-Pi wuchs der Webserver
während einer Dauerwache mit SSTV-Dekoder in gut einer Stunde auf 1,1 GB (880 MB davon ausgelagert), bis der
Kernel ihn beendete. malloc_trim(0) gibt den freien Speicher aller Arenen zurück (auch ausgelagerte Seiten);
hier nachgemessen: statt stetig wachsend (über 500 MB nach 5 min) bleibt der Prozess unter 240 MB, für etwa
5 % mehr Rechenzeit je Dekoderlauf. Eine feste mmap-Schwelle hätte dasselbe geleistet, kostete aber 45 %.
"""
import ctypes
import ctypes.util
import time

_LIBC = [None]
_LAST = [0.0]


def _libc():
    if _LIBC[0] is None:
        try:
            lib = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
            lib.malloc_trim                                  # nur glibc kennt es (musl, macOS nicht)
            _LIBC[0] = lib
        except (OSError, AttributeError):
            _LIBC[0] = False
    return _LIBC[0]


def trim(min_gap_s=0.0):
    """Freien Speicher zurückgeben. min_gap_s: nicht öfter als so oft (für regelmäßige Aufrufe). True = getan."""
    lib = _libc()
    if not lib:
        return False
    now = time.monotonic()
    if min_gap_s and now - _LAST[0] < min_gap_s:
        return False
    _LAST[0] = now
    try:
        lib.malloc_trim(0)
        return True
    except Exception:
        return False


def usage(pid="self"):
    """(im RAM, ausgelagert) in MB eines Prozesses – aus /proc/<pid>/status (VmRSS, VmSwap)."""
    rss = swap = 0.0
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) / 1024
                elif line.startswith("VmSwap:"):
                    swap = int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return rss, swap
