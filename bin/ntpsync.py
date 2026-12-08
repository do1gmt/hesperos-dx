#!/usr/bin/env python3
"""Ist die Uhr synchron (NTP)? – direkt beim Kernel gefragt (adjtimex), ohne `timedatectl` (1.8.167).

`timedatectl show` weckte jedes Mal über D-Bus den Dienst systemd-timedated: rund 60-mal pro Stunde drei Zeilen im
Systemprotokoll und ein Dienststart. adjtimex ist ein reiner Lesezugriff (modes = 0) und gilt für jeden Zeitdienst
(systemd-timesyncd, chrony, ntpd): der Kernel meldet TIME_ERROR (5), solange die Uhr nicht synchron ist.
"""
import ctypes
import ctypes.util

TIME_ERROR = 5
_libc = None


def synced():
    """True/False, None wenn es sich nicht feststellen lässt (dann lieber keine Warnung)."""
    global _libc
    try:
        if _libc is None:
            _libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        buf = ctypes.create_string_buffer(512)          # struct timex (208 Bytes auf 64 Bit) – modes = 0: nur lesen
        r = _libc.adjtimex(buf)
        if r < 0:
            return None
        return r != TIME_ERROR
    except Exception:
        return None


if __name__ == "__main__":
    print(synced())
