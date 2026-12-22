#!/usr/bin/env python3
"""
SSTV auf Kurzwelle (PMSDR oder Stick per Direktabtastung) und – seit 1.8.151 – auf 6 m, 2 m und 70 cm (Stick als
schmales 48-kHz-Fenster, FM oder SSB am Signal erkannt): kurz hineinhören, bei SSTV lange aufnehmen und dekodieren.

  1. 12 kHz neben die Dialfrequenz abstimmen (Gleichanteil der PMSDR weit weg, wie bei FT8).
  2. Probe von wenigen Sekunden: Liegt im SSTV-Tonbereich (1,1–2,4 kHz über bzw. unter der
     Dialfrequenz) deutlich mehr Leistung als im Rauschen daneben, ist dort etwas los.
  3. Dann bis zu sstv_record_seconds (Standard 120 s) aufnehmen – ein Bild in Scottie 1 oder
     Martin 1 dauert knapp zwei Minuten. Seitenband nach Bandplan (80/40 m LSB, sonst USB).
  4. Dekodieren mit sstv_decode: Verstimmung der Gegenstation wird über den Synchronton
     ausgeglichen; hat die Aufnahme mitten im Bild begonnen, wird der Rest ohne Kopf dekodiert.
     Nur wenn ein Bild herauskommt, entsteht ein Treffer.
"""
import json
import math
import time
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi, resample_poly

BASE = Path(__file__).resolve().parent.parent
REPORTS = BASE / "reports"
AUDIO_RATE = 24000


def ssb_audio(i, q, rate, conjugate, shift_hz, side="USB", bw=3000.0, out_rate=AUDIO_RATE, chunk_s=5.0):
    """I/Q -> Audio eines Seitenbandes, blockweise (wenig Speicher auch bei 2 min Aufnahme).
    shift_hz = Dialfrequenz relativ zur Fenstermitte."""
    n_tot = len(i)
    sgn = 1.0 if side == "USB" else -1.0
    sos = butter(8, bw / 2 + 100, fs=rate, output="sos")
    zr = sosfilt_zi(sos) * 0.0
    zi_ = sosfilt_zi(sos) * 0.0
    f_mix = shift_hz + sgn * bw / 2                      # Mitte des Seitenbandes -> 0 Hz
    step = int(rate * chunk_s)
    g = math.gcd(out_rate, int(rate))
    up, down = out_rate // g, int(rate) // g
    out = []
    mi, mq = float(np.mean(i[: min(n_tot, rate)])), float(np.mean(q[: min(n_tot, rate)]))
    for a in range(0, n_tot, step):
        b = min(n_tot, a + step)
        ii, qq = np.asarray(i[a:b]) - mi, np.asarray(q[a:b]) - mq
        z = (ii - 1j * qq) if conjugate else (ii + 1j * qq)
        n = np.arange(a, b)
        y = z * np.exp(-2j * np.pi * f_mix * n / rate)
        yr, zr = sosfilt(sos, y.real, zi=zr)
        yi, zi_ = sosfilt(sos, y.imag, zi=zi_)
        w = np.exp(2j * np.pi * sgn * (bw / 2) * n / rate)  # zurück: Dialfrequenz bei 0 Hz
        audio = np.real((yr + 1j * yi) * w)
        out.append(resample_poly(audio, up, down).astype(np.float32))
    a = np.concatenate(out) if out else np.zeros(0, np.float32)
    a -= a.mean() if len(a) else 0
    pk = float(np.max(np.abs(a))) if len(a) else 0.0
    return a / pk * 0.8 if pk > 0 else a


def fm_audio(i, q, rate, conjugate, shift_hz, out_rate=AUDIO_RATE, chunk_s=5.0, bw=7000.0):
    """I/Q -> Audio eines FM-Senders auf shift_hz (1.8.151, SSTV auf 2 m/70 cm meist in FM): mischen, auf ±bw
    begrenzen, Frequenzdiskriminator, Tiefpass 3,5 kHz, auf out_rate. Blockweise mit Übertrag (wenig Speicher)."""
    n_tot = len(i)
    sos = butter(6, bw, fs=rate, output="sos")
    zr, zi_ = sosfilt_zi(sos) * 0.0, sosfilt_zi(sos) * 0.0
    sos_a = butter(6, 3500.0, fs=rate, output="sos")
    za = sosfilt_zi(sos_a) * 0.0
    step = int(rate * chunk_s)
    g = math.gcd(out_rate, int(rate))
    up, down = out_rate // g, int(rate) // g
    out, last = [], None
    mi, mq = float(np.mean(i[: min(n_tot, rate)])), float(np.mean(q[: min(n_tot, rate)]))
    for a in range(0, n_tot, step):
        b = min(n_tot, a + step)
        ii, qq = np.asarray(i[a:b]) - mi, np.asarray(q[a:b]) - mq
        z = (ii - 1j * qq) if conjugate else (ii + 1j * qq)
        z = z * np.exp(-2j * np.pi * shift_hz * np.arange(a, b) / rate)
        yr, zr = sosfilt(sos, z.real, zi=zr)
        yi, zi_ = sosfilt(sos, z.imag, zi=zi_)
        y = yr + 1j * yi
        prev = np.concatenate([[last if last is not None else y[0]], y[:-1]])
        last = y[-1]
        d = np.angle(y * np.conj(prev)) * rate / (2 * np.pi)          # Momentanfrequenz in Hz
        d, za = sosfilt(sos_a, d, zi=za)
        out.append(resample_poly(d, up, down).astype(np.float32))
    a = np.concatenate(out) if out else np.zeros(0, np.float32)
    a -= a.mean() if len(a) else 0
    pk = float(np.max(np.abs(a))) if len(a) else 0.0
    return a / pk * 0.8 if pk > 0 else a


def usb_offset(i, q, rate, conjugate, shift_hz, span=(-1500, 5000)):
    """Grobe Verstimmung einer SSB-SSTV-Station auf UKW (Hz, 1.8.151): Schwerpunkt der Leistung über dem Rauschen um
    die Frequenz gegen die Norm (~1900 Hz). Ein Stick ohne Korrektur liegt bei 144 MHz schnell 1–2 kHz daneben – mehr,
    als der Dekoder selbst ausgleicht (±180 Hz). 0, wenn nichts Klares da ist."""
    z = (i - 1j * q) if conjugate else (i + 1j * q)
    z = z - z.mean()
    nf = 4096
    m = len(z) // nf
    if m < 4:
        return 0.0
    m = min(m, 400)                                       # ~34 s reichen, spart Rechenzeit
    P = np.mean(np.abs(np.fft.fft(z[: m * nf].reshape(m, nf) * np.hanning(nf), axis=1)) ** 2, axis=0)
    f = np.fft.fftfreq(nf, 1.0 / rate) - shift_hz
    band = (f > span[0]) & (f < span[1])
    noise = (np.abs(f) > 12000) & (np.abs(f) < 20000)
    if not band.any() or not noise.any():
        return 0.0
    ex = np.clip(P[band] - 2 * np.median(P[noise]), 0, None)
    if ex.sum() <= 0:
        return 0.0
    off = float(np.sum(f[band] * ex) / ex.sum()) - 1900.0
    return off if abs(off) <= 3000 else 0.0


def sstv_activity(i, q, rate, conjugate, shift_hz, side, noise=(4000, 8000), tones=(1100, 2400)):
    """(dB) Leistung im SSTV-Tonbereich gegen das Rauschen neben der Dialfrequenz (Kurzwelle 4–8 kHz; UKW 12–20 kHz,
    weil ein FM-Sender bis ±6 kHz breit ist)."""
    z = (i - 1j * q) if conjugate else (i + 1j * q)
    z = z - z.mean()
    nf = 4096
    m = len(z) // nf
    if m < 4:
        return 0.0
    P = np.mean(np.abs(np.fft.fft(z[: m * nf].reshape(m, nf) * np.hanning(nf), axis=1)) ** 2, axis=0)
    f = np.fft.fftfreq(nf, 1.0 / rate) - shift_hz         # relativ zur Dialfrequenz
    sgn = 1.0 if side == "USB" else -1.0
    inband = (sgn * f > tones[0]) & (sgn * f < tones[1])
    noise = (np.abs(f) > noise[0]) & (np.abs(f) < noise[1])
    if not inband.any() or not noise.any():
        return 0.0
    return float(10 * np.log10(np.mean(P[inband]) / (np.median(P[noise]) + 1e-20) + 1e-12))


def _publish(png, img, band, seg, dial, side, rf, lvl, dev, cfg, t_img):
    """Kurzwellen-SSTV-Bild mit Angaben zum Hochladen vormerken (Einstellungen → Webseite (WordPress))."""
    try:
        import publish as PUB
        if not PUB.cfg().get("enabled"):
            return
        direct = bool(getattr(getattr(dev, "rtl", None), "ds_flags", None))       # 12/11/10 m und Blog V4: Tuner (1.8.280)
        kind = {"PmsdrDevice": "PMSDR (Kurzwelle)", "RtlHfDevice": "RTL-SDR (Direktabtastung)" if direct else "RTL-SDR",
                "RtlNarrowDevice": "RTL-SDR"}.get(type(dev).__name__, type(dev).__name__)
        ant = (cfg.get("antennas") or {}).get("pmsdr" if "PMSDR" in kind else "rtlsdr")
        rows = [["Band", band.get("name")], ["Einstellung", f"{dial / 1e6:.4f} MHz {side}"],
                ["Bildmitte (1900 Hz)", f"{rf / 1e6:.4f} MHz"], ["Pegel beim Erkennen", f"{lvl:.1f} dB"],
                ["Empfänger", kind], ["Abtastrate", f"{getattr(dev, 'rate', 0) / 1000:.0f} kS/s"],
                ["Frequenzkorrektur", f"{float(cfg.get('frequency_correction_ppm', 0.0)):g} ppm"], ["Antenne", ant]]
        meta = PUB.build(f"{'Kurzwelle' if dial < 30e6 else 'UKW'} {band.get('name')}", t_img, img,
                         [{"title": "Empfang", "rows": [r for r in rows if r[1]]}],
                         {"kind": "hf" if dial < 30e6 else "vhf", "band": band.get("name"), "freq_hz": round(rf)})
        PUB.enqueue(png, meta)
    except Exception:
        pass


GROUP_HZ = 8000      # SSTV-Frequenzen, die so nah beieinander liegen, teilen sich ein Empfangsfenster (1.8.147)


def groups(freqs, width=GROUP_HZ):
    """Frequenzen eines SSTV-Abschnitts in Gruppen, die ein 48-kHz-Fenster gemeinsam abdeckt (aufsteigend)."""
    out = []
    for f in sorted(float(x) for x in freqs):
        if out and f - out[-1][0] <= width:
            out[-1].append(f)
        else:
            out.append([f])
    return out


def watch_sstv(dev, band, seg, cfg, log=print):
    """Alle Frequenzen eines SSTV-Abschnitts prüfen (1.8.147 – vorher nur die erste): je Gruppe naher Frequenzen
    eine kurze Probe, bei Aktivität lange aufnehmen und jede aktive Frequenz dekodieren. Rückgabe Trefferliste."""
    hits = []
    for g in groups(seg.get("frequencies_hz") or []):
        hits += _watch_group(dev, band, seg, cfg, g, log)
    return hits


def _watch_group(dev, band, seg, cfg, dials, log=print):
    import sstv_decode as SD
    from devices import RECDIR, recording_name, wav_write_iq

    offset = float(cfg.get("digital_tune_offset_hz", 12000.0))
    center = int(round(dials[0] + offset))               # Gleichanteil 12 kHz über der untersten Frequenz
    ppm = float(cfg.get("frequency_correction_ppm", 0.0))
    conj = bool(cfg.get("iq_conjugate", False))
    probe_s = float(cfg.get("sstv_probe_seconds", 4.0))
    rec_s = float(seg.get("record_seconds") or cfg.get("sstv_record_seconds", 120.0))   # 30 m schmal: MP140-N dauert 140 s
    thr = float(cfg.get("sstv_threshold_db", 6.0))
    auto = seg.get("demod") == "auto"                    # UKW (1.8.151): FM oder SSB – am Signal erkannt
    side_of = lambda d: seg.get("sideband") or ("LSB" if d < 10e6 else "USB")
    shift_of = lambda d: d - center * (1.0 + ppm * 1e-6)
    nz = (12000, 20000) if auto else (4000, 8000)
    tn = (300, 4500) if auto else (1100, 2400)            # UKW: Stick kann 1–2 kHz daneben liegen

    dev.tune(center)
    i, q = dev.capture(probe_s)
    active = []
    for dial in dials:
        lvl = sstv_activity(i, q, dev.rate, conj, shift_of(dial), side_of(dial) if not auto else "USB", nz, tn)
        how = side_of(dial)
        if auto:
            # FM-Sender liegen symmetrisch um die Frequenz, SSB (USB) nur darüber
            lo = sstv_activity(i, q, dev.rate, conj, shift_of(dial), "LSB", nz, tn)
            how = "FM" if lo >= thr and lvl >= thr else "USB"
            lvl = max(lvl, lo)
        if lvl < thr:
            log(f"   SSTV {dial/1e6:.3f} MHz {'FM/USB' if auto else how}: ruhig ({lvl:.1f} dB)")
        else:
            active.append((dial, lvl, how))
    if not active:
        return []
    log("   SSTV " + ", ".join(f"{d/1e6:.3f} MHz {h} ({lv:.1f} dB)" for d, lv, h in active) + f": Signal – nehme {rec_s:.0f} s auf …")
    t_start = time.time()
    i2, q2 = dev.capture(rec_s)
    i = np.concatenate([i, i2]); q = np.concatenate([q, q2])
    del i2, q2
    hits = []
    for dial, lvl, how in active:                         # eine Aufnahme, jede aktive Frequenz für sich dekodiert
        shift = shift_of(dial)
        imgs, side = [], how
        # UKW: zuerst wie erkannt, ohne Bild die andere Art (FM ↔ USB); Kurzwelle: nur das Seitenband des Bandplans
        for side in ((how, "USB" if how == "FM" else "FM") if auto else (how,)):
            uo = usb_offset(i, q, dev.rate, conj, shift) if auto and side == "USB" else 0.0   # UKW-SSB grob nachstimmen
            audio = fm_audio(i, q, dev.rate, conj, shift) if side == "FM" else ssb_audio(i, q, dev.rate, conj, shift + uo, side)
            imgs = SD.decode_all(audio, AUDIO_RATE, min_lines=0.2, auto_offset=True, headless=True)
            del audio
            if imgs:
                break
        if not imgs:
            log(f"   SSTV {dial/1e6:.3f} MHz: kein Bild dekodiert")
            continue
        RECDIR.mkdir(parents=True, exist_ok=True)
        REPORTS.mkdir(parents=True, exist_ok=True)
        for k, img in enumerate(imgs):
            mid = 2172.0 if img["mode"].endswith("-N") else 1900.0   # Bildmitte (schmale Modi: 2044–2300 Hz)
            rf = dial if side == "FM" else dial + uo + (mid if side == "USB" else -mid)
            path = RECDIR / (Path(recording_name(band["name"], rf)).stem + f"_sstv{k}.wav")
            # I/Q nur um das Bild herum speichern (Abhören/Download wie gewohnt)
            a0 = int(max(0, img["start_s"] - 2) * dev.rate)
            mode = next(m for m in SD.MODES.values() if m["name"] == img["mode"])
            dur = SD.line_ms(mode) / 1000.0 * mode["height"] / mode.get("lines_per", 1) * img["complete"]
            a1 = int(min(len(i), (img["start_s"] + dur + 2) * dev.rate))
            wav_write_iq(path, i[a0:a1], q[a0:a1], dev.rate)
            SD.save_png(img["image"], REPORTS / f"{path.stem}_sstv.png")
            detail = (f"{img['mode']}, {img['complete']*100:.0f} % der Zeilen"
                      + (", ohne Kopf (Aufnahme begann mitten im Bild)" if img.get("headless") else "")
                      + (f", Gegenstation {img['offset_hz']:+d} Hz verstimmt" if img.get("offset_hz") else ""))
            data = {"band": band["name"], "frequency_hz": rf,
                    "decoders": [{"type": "SSTV", "confidence": 100, "validated": True,
                                  "text": f"SSTV {detail}", "detail": f"Dial {dial/1e6:.3f} MHz {side}"}]}
            (REPORTS / f"{path.stem}_decode.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                                              encoding="utf-8")
            log(f"   SSTV {dial/1e6:.3f} MHz{' FM' if side == 'FM' else ''}: Bild {img['mode']} ({detail})")
            _publish(REPORTS / f"{path.stem}_sstv.png", img, band, seg, dial, side, rf, lvl, dev, cfg,
                     t_start - probe_s + img["start_s"])
            hits.append({"rf_hz": float(rf), "offset_hz": float(rf - center * (1.0 + ppm * 1e-6)),
                         "level_db": lvl, "snr_db": lvl, "recording_path": str(path),
                         "rec_center_hz": float(center), "segment_id": seg.get("id"), "mode": "sstv",
                         "sideband": side, "note": f"SSTV {img['mode']}", "audio": "ton"})
    return hits
