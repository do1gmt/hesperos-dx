#!/usr/bin/env python3
"""Welcher Empfänger hört welche Frequenz? Eine Regel für Scan, Live und Bakenrunde (1.8.277).

Bis 1.8.276 entschied jeder Teil für sich: der Scan nahm immer nur ein Gerät, Live die PMSDR unter 30 MHz, die Bakenrunde
den Stick schon ab 24 MHz – auch wenn an ihm eine Scannerantenne hing.

Die Regel:
1. Nur ein Gerät, das die Frequenz kann, ist da → dieses, egal mit welcher Antenne.
2. PMSDR und Stick können beide → das Gerät, dessen Antenne laut Profil für die Frequenz gedacht ist.
3. Passt beides oder nichts (oder ist nichts angegeben) → unter 30 MHz die PMSDR, darüber der Stick.
(Das Funkgerät kommt davor, wo es eigens angehakt ist: Live über das Funkgerät, Bakenrunde darf es nutzen.)

Welche Antenne wo hängt, steht in data/antennas.json (System → Geräte → Antennen). Hesperos kann es nicht messen. Am
Stick gilt ohne eigene Angabe die Antenne aus dem Scan-Kasten bzw. aus Live, an der PMSDR eine Kurzwellenantenne; „keine“
heißt: an der PMSDR hängt nichts, sie wird für Scan, Live und Baken ausgelassen."""
SPLIT_HZ = 30_000_000                   # darunter Kurzwelle
PM_MIN, PM_MAX = 100_000, 55_000_000    # PMSDR
RTL_MIN, RTL_MAX = 24_000_000, 1_766_000_000   # Stick über den Tuner
RTL_HF_MAX = 28_800_000                 # Stick per Direktabtastung bzw. Aufwärtsmischer
NAMES = {"pmsdr": "PMSDR", "rtlsdr": "Stick"}


def can(dev, freq_hz, rtl_hf=False):
    """Kann dieses Gerät die Frequenz überhaupt (ohne Antenne)?"""
    f = float(freq_hz)
    if dev == "pmsdr":
        return PM_MIN <= f <= PM_MAX
    return RTL_MIN <= f <= RTL_MAX or bool(rtl_hf and f <= RTL_HF_MAX)


def fits(dev, freq_hz, use="scan", d=None):
    """Passt die Antenne an diesem Gerät zur Frequenz? True/False, None = nicht bekannt."""
    import antennas as AN
    if dev == "pmsdr" and AN.at("pmsdr", d) is None:
        return freq_hz < SPLIT_HZ                       # nichts angegeben: eine Kurzwellenantenne
    try:
        p = AN.resolve(use, freq_hz, d, device=dev)["profile"]
    except Exception:
        return None
    return AN.covers(p, freq_hz) if p else None


def prefer(freq_hz, use="scan", d=None):
    """Beide Geräte können die Frequenz: Welches nimmt man? → "pmsdr" oder "rtlsdr"."""
    rank = {True: 2, None: 1, False: 0}
    a, b = rank[fits("pmsdr", freq_hz, use, d)], rank[fits("rtlsdr", freq_hz, use, d)]
    if a != b:
        return "pmsdr" if a > b else "rtlsdr"
    return "pmsdr" if freq_hz < SPLIT_HZ else "rtlsdr"


def pmsdr_usable(hw, d=None):
    """Steckt die PMSDR, und hängt eine Antenne dran (nicht „keine“)?"""
    import antennas as AN
    return bool((hw.get("pmsdr") or {}).get("present")) and AN.at("pmsdr", d) != "none"


def pick(freq_hz, hw=None, rtl_hf=None, use="scan", d=None):
    """Empfänger für diese Frequenz: "pmsdr", "rtlsdr" oder None (keiner da, der sie kann)."""
    import devices as DEV
    hw = hw if hw is not None else DEV.detect_hardware()
    stick = bool((hw.get("rtlsdr") or {}).get("present"))
    if stick and rtl_hf is None:
        rtl_hf = freq_hz < RTL_MIN and DEV.hf_via_rtl()
    ok = [x for x, there in (("pmsdr", pmsdr_usable(hw, d)), ("rtlsdr", stick)) if there and can(x, freq_hz, rtl_hf)]
    return prefer(freq_hz, use, d) if len(ok) == 2 else (ok[0] if ok else None)


def summary(hw=None, d=None):
    """Für die Anzeige: wer hört Kurzwelle, wer den Rest, welche Antenne hängt wo, und passt sie?
    → {"hf": Gerät|None, "vhf": Gerät|None, "ant": {Gerät: Name}, "hf_ok": True/False/None, "vhf_ok": …}"""
    import antennas as AN
    import devices as DEV
    hw = hw if hw is not None else DEV.detect_hardware()
    hf, vhf = pick(14_100_000, hw, d=d), pick(145_000_000, hw, d=d)
    ant = {}
    for dev, f in (("pmsdr", 14_100_000), ("rtlsdr", 14_100_000 if hf == "rtlsdr" and vhf != "rtlsdr" else 145_000_000)):
        try:
            p = AN.resolve("scan", f, d, device=dev)["profile"]
        except Exception:
            p = None
        ant[dev] = p["name"] if p else ""
    return {"hf": hf, "vhf": vhf, "ant": ant, "hf_ok": fits(hf, 14_100_000, d=d) if hf else None,
            "vhf_ok": fits(vhf, 145_000_000, d=d) if vhf else None}
