#!/usr/bin/env python3
"""WLAN, das sich selbst repariert – und Ausweich-WLANs.

Jede Minute (aus health.run_all): Hängt der Pi im WLAN, und antwortet der Router? Als Ausfall zählt es erst, wenn der
Router zwei Prüfungen hintereinander (gut 1 min) nicht antwortet. Kommt er schon bei der nächsten Prüfung wieder, war es
ein kurzer Aussetzer: gezählt, protokolliert (wifi_blip), ohne Meldung; nach Mitternacht steht die Zahl des Vortags einmal
als stiller Hinweis da (ab 1.8.73 – vorher wurde jeder Aussetzer als „WLAN war 1 min weg“ gemeldet, bei Telegram
schnell 50 Nachrichten in einer Nacht bei bestem Empfang). Bleibt die Verbindung weg, wird in Stufen nachgeholfen,
mit Pausen dazwischen:
    ab 2 min   neu verbinden
    ab 5 min   WLAN aus und wieder an
    ab 9 min   Netzwerkdienst (NetworkManager) neu starten
    ab 14 min  WLAN-Treiber neu laden (der brcmfmac des Pi hängt sich bei schwankendem Empfang gern auf)
    danach alle 30 min wieder von vorn
Ausweich-WLANs (z. B. ein Handy-Hotspot) legt das Dashboard als NetworkManager-Verbindungen „hsp-<SSID>“ mit
niedrigerer Priorität an; ist das Haupt-WLAN weg, wählt NetworkManager selbst ein anderes bekanntes Netz. Ist man
auf einem Ausweich-WLAN und das Haupt-WLAN wieder in Reichweite, wird alle 10 min zurückgewechselt.
Hängt ein Netzwerkkabel mit Verbindung dran, bleibt das WLAN unangetastet.

Zwei WLAN-Adapter (1.8.101), z. B. ein USB-WLAN-Stick mit besserer Antenne: Einstellung „wifi_adapter“ – „both“
(wie bisher, NetworkManager entscheidet), „usb“ (Stick bevorzugen, ohne Stick das interne) oder „internal“ (Stick nicht
benutzen). Jede Minute: Ist der gewünschte Adapter verbunden und antwortet der Router, wird der andere geparkt
(nicht verbunden, kein automatisches Verbinden – nur bis zum nächsten Neustart des Netzwerkdienstes, danach parkt diese
Prüfung ihn wieder). Kommt der gewünschte Adapter 3 min nicht ins Netz, wird der andere wieder freigegeben (Hinweis),
alle 5 min ein neuer Versuch. Fehlt der Stick, gilt das interne – nie ohne Netz durch eine Einstellung.

Root-Handgriffe laufen über /usr/local/sbin/hesperosdx-net (sudo-Regel nur für diese Datei).
Verlauf der Ausfälle: data/wifi_log.json (die letzten 50).
"""
import json
import re
import subprocess
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
HELPER = "/usr/local/sbin/hesperosdx-net"
LOG = BASE / "data" / "wifi_log.json"
SYS_NET = Path("/sys/class/net")
STEPS = ((2, "reconnect", "neu verbunden"), (5, "radio", "WLAN aus- und wieder eingeschaltet"),
         (9, "restart-nm", "Netzwerkdienst neu gestartet"), (14, "reload-driver", "WLAN-Treiber neu geladen"))
CYCLE_MIN = 30                    # danach wieder mit Stufe 1 beginnen
WEAK_DBM, OK_DBM = -75, -70       # schwacher Empfang: Median der letzten 15 min darunter / Entwarnung darüber
BACK_TO_MAIN_S = 600


def _run(cmd, timeout=20, input=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 99, f"{type(e).__name__}: {e}"


def helper(*args, input=None, timeout=60):
    """Root-Handgriff über die sudo-Regel. Rückgabe (ok, Ausgabe)."""
    rc, out = _run(["sudo", "-n", HELPER, *[str(a) for a in args]], timeout=timeout, input=input)
    return rc == 0, out.strip()


ADAPTER_MODES = ("both", "usb", "internal")
ADAPTER_FAIL_S = 180                # so lange darf der gewünschte Adapter brauchen, dann übernimmt wieder der andere
ADAPTER_RETRY_S = 300


def _mode(settings=None):
    if settings is None:
        try:
            settings = json.loads((BASE / "config" / "web_settings.json").read_text(encoding="utf-8"))
        except Exception:
            settings = {}
    m = settings.get("wifi_adapter")
    return m if m in ADAPTER_MODES else "both"


def _is_usb(p):
    try:
        return "/usb" in str((p / "device").resolve())
    except OSError:
        return False


def _ifaces():
    """[(Name, usb?)] aller WLAN-Schnittstellen, sortiert (intern zuerst)."""
    try:
        return sorted(((p.name, _is_usb(p)) for p in SYS_NET.iterdir() if p.name.startswith("wl")), key=lambda x: (x[1], x[0]))
    except OSError:
        return []


def _up(name):
    try:
        return (SYS_NET / name / "operstate").read_text().strip() == "up"
    except OSError:
        return False


def _order(mode=None):
    """WLAN-Schnittstellen in der gewünschten Reihenfolge: zuerst die der Einstellung, dann die übrigen."""
    ifs = _ifaces()
    mode = mode or _mode()
    if mode == "usb":
        ifs.sort(key=lambda x: (not x[1], x[0]))
    return ifs


def wifi_iface(mode=None):
    """Die WLAN-Schnittstelle, um die sich die Prüfung kümmert: die verbundene, bei mehreren die gewünschte."""
    ifs = _order(mode)
    if not ifs:
        return None
    return next((n for n, _u in ifs if _up(n)), ifs[0][0])


def _model(p):
    """Bezeichnung eines USB-Sticks (aus „product“ des USB-Geräts) bzw. „intern“; Treiber dazu."""
    drv = ""
    try:
        drv = (p / "device" / "driver").resolve().name
    except OSError:
        pass
    if not _is_usb(p):
        return "", drv
    d = (p / "device").resolve()
    for q in (d, *d.parents):
        f = q / "product"
        if f.exists():
            try:
                return f.read_text(errors="replace").strip()[:40], drv
            except OSError:
                break
    return "", drv


def adapters():
    """Fürs Dashboard: [{iface, usb, model, driver, connected, ssid, dbm}] – ohne MAC-Adresse."""
    out = []
    for name, usb in _ifaces():
        model, drv = _model(SYS_NET / name)
        out.append({"iface": name, "usb": usb, "model": model, "driver": drv, **link(name)})
    return out


def _has_ip(name):
    rc, out = _run(["ip", "-4", "-o", "addr", "show", "dev", name], timeout=5)
    return "inet " in out


def adapter_check(w, now, nt, settings=None):
    """Einstellung „wifi_adapter“ durchsetzen (einmal je Minute aus check). w: Zustand (wird verändert)."""
    mode = _mode(settings)
    a = w.setdefault("adapter", {})
    parked = a.setdefault("parked", [])
    ifs = _ifaces()
    names = [n for n, _u in ifs]
    for n in list(parked):                              # abgezogen: vergessen
        if n not in names:
            parked.remove(n)
    want = [n for n, u in ifs if (u if mode == "usb" else not u)] if mode != "both" else []
    if mode == "both" or not want or len(ifs) < 2:
        for n in list(parked):                          # nichts zu bevorzugen (oder Stick fehlt): alle frei
            ok, out = helper("release", n)
            parked.remove(n)
            _applog("INFO", "wifi_adapter_released", iface=n, ok=ok)
        a.pop("fail_since", None)
        nt.clear("wifi_adapter")
        if not parked:
            w.pop("adapter", None)
        return
    target, others = want[0], [n for n in names if n != want[0]]
    if _up(target) and _has_ip(target) and gateway_ok(target)[0]:
        for n in others:
            if n not in parked:
                ok, out = helper("park", n)
                if ok:
                    parked.append(n)
                _applog("INFO" if ok else "WARN", "wifi_adapter_parked", iface=n, using=target, ok=ok, output=None if ok else out[-200:])
        if a.pop("fail_since", None):
            nt.clear("wifi_adapter")
        return
    # gewünschter Adapter nicht im Netz: verbinden versuchen; dauert es zu lange, die anderen wieder freigeben
    a.setdefault("fail_since", now)
    if now - a.get("tried", 0) >= ADAPTER_RETRY_S:
        a["tried"] = now
        ok, out = helper("use", target, timeout=60)
        _applog("INFO" if ok else "WARN", "wifi_adapter_use", iface=target, ok=ok, output=None if ok else out[-200:])
    if parked and now - a["fail_since"] >= ADAPTER_FAIL_S:
        for n in list(parked):
            ok, out = helper("release", n)
            parked.remove(n)
            _applog("WARN", "wifi_adapter_fallback", iface=n, wanted=target, ok=ok)
        kind = "WLAN-Stick" if mode == "usb" else "Das interne WLAN"
        nt.raise_("wifi_adapter", "warn", "system", f"{kind} kommt nicht ins Netz – der andere Adapter übernimmt",
                  f"Gewünscht ist {target}, er verbindet sich seit {round((now - a['fail_since']) / 60)} min nicht. "
                  "Hesperos DX versucht es alle 5 min wieder.",
                  fix="Steckt der Stick fest (am besten an einem USB-2-Anschluss oder mit kurzem Verlängerungskabel)? "
                      "Ist das WLAN in Reichweite? Sonst unter System → Geräte & Netz → WLAN „beide“ wählen.", notify=False)


def cable_ok():
    """Netzwerkkabel mit Verbindung und Adresse (dann wird das WLAN nicht angefasst)."""
    try:
        for p in SYS_NET.iterdir():
            if p.name.startswith(("eth", "en")) and (p / "carrier").read_text().strip() == "1":
                rc, out = _run(["ip", "-4", "-o", "addr", "show", "dev", p.name], timeout=5)
                if "inet " in out:
                    return True
    except OSError:
        pass
    return False


def link(iface):
    """Verbunden? SSID und Empfangsstärke (dBm) – aus „iw dev … link“."""
    rc, out = _run(["iw", "dev", iface, "link"], timeout=5)
    if rc != 0 or "Not connected" in out or "Connected to" not in out:
        return {"connected": False, "ssid": None, "dbm": None}
    ssid = re.search(r"SSID: (.+)", out)
    sig = re.search(r"signal: (-?\d+)", out)
    return {"connected": True, "ssid": ssid.group(1).strip() if ssid else None, "dbm": int(sig.group(1)) if sig else None}


def _iface_ip(name):
    rc, out = _run(["ip", "-4", "-o", "addr", "show", "dev", name], timeout=5)
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


_quiet_t = 0.0
GW_TCP_PORTS = (53, 80, 443)        # Router: Namensdienst, Weboberfläche


def tcp_alive(host, src=None, ports=GW_TCP_PORTS, timeout=2.0):
    """Antwortet das Gerät überhaupt? Auch eine Abweisung (Port zu) ist eine Antwort – nur Schweigen zählt
    als „weg“. Viele Router bremsen Pings (ICMP), beantworten TCP aber immer."""
    import errno
    import socket
    for port in ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            if src:
                s.bind((src, 0))
            s.connect((host, port))
            return True
        except ConnectionRefusedError:
            return True
        except OSError as e:
            if e.errno == errno.ECONNREFUSED:
                return True
        finally:
            s.close()
    return False


def gateway_ok(iface):
    rc, out = _run(["ip", "-4", "route", "show", "default", "dev", iface], timeout=5)
    m = re.search(r"default via (\S+)", out)
    if not m:
        return False, None
    gw = m.group(1)
    rc, _ = _run(["ping", "-c", "1", "-W", "2", "-I", iface, gw], timeout=6)
    if rc != 0:                                     # ein verlorenes Paket ist noch kein Ausfall
        rc, _ = _run(["ping", "-c", "2", "-W", "2", "-I", iface, gw], timeout=8)
    if rc != 0:
        # Gegenprobe ohne Ping (1.8.110): Router, die Pings bremsen, lösten sonst „WLAN verloren“ aus,
        # obwohl die Verbindung stand (Diagnose: 58× „verloren“ bei −50 dBm, jedes Mal nach 1 min „von selbst“ zurück)
        try:
            if tcp_alive(gw, _iface_ip(iface)):
                global _quiet_t
                if time.time() - _quiet_t > 3600:          # höchstens einmal je Stunde ins Protokoll
                    _quiet_t = time.time()
                    _applog("INFO", "wifi_ping_quiet")
                return True, gw
        except Exception:
            pass
    return rc == 0, gw


def networks():
    """Bekannte WLAN-Verbindungen: [{name, ssid, prio, active, fallback}] – Ausweich-WLANs heißen „hsp-…“."""
    ok, out = helper("list", timeout=20)
    res = []
    if not ok:
        return res
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) < 4:
            continue
        try:
            prio = int(p[2])
        except ValueError:
            prio = 0
        res.append({"name": p[0], "ssid": p[1], "prio": prio, "active": p[3] == "yes", "fallback": p[0].startswith("hsp-")})
    return res


def scan(iface=None):
    return scan_detail(iface)[0]


def scan_detail(iface=None):
    """Sichtbare WLANs und, falls die Suche nicht ging, warum: ([{ssid, signal, security}], Fehlertext oder None)."""
    iface = iface or wifi_iface()
    if not iface:
        return [], "kein WLAN-Adapter gefunden"
    ok, out = helper("scan", iface, timeout=30)
    if not ok:
        return [], ((out or "").strip().splitlines() or ["Suche fehlgeschlagen"])[-1][:200]
    res = []
    for line in out.splitlines() if ok else []:
        p = line.split("\t")
        if len(p) >= 2 and p[0]:
            try:
                sig = int(p[1])
            except ValueError:
                sig = None
            sec = (p[2] if len(p) > 2 else "").strip()
            res.append({"ssid": p[0], "signal": sig, "security": "" if sec in ("", "--") else sec})
    res.sort(key=lambda x: -(x["signal"] or 0))
    return res, None


PSK_WAY_FILE = "direkt in die Datei (nie in der Prozessliste)"
PSK_WAY_NMCLI = "über nmcli (kurz in der Prozessliste sichtbar)"


def add_fallback(ssid, psk=""):
    """Ausweich-WLAN anlegen; Reihenfolge = Priorität (zuerst angelegtes zuerst), immer unter dem Haupt-WLAN."""
    ssid = str(ssid or "").strip()
    if not 1 <= len(ssid) <= 32:
        raise ValueError("SSID: 1–32 Zeichen")
    if psk and not 8 <= len(psk) <= 63:
        raise ValueError("WLAN-Passwort: 8–63 Zeichen (leer lassen bei offenem Netz)")
    fb = [n for n in networks() if n["fallback"] and n["ssid"] != ssid]
    prio = min([n["prio"] for n in fb], default=-9) - 1
    ok, out = helper("add", ssid, prio, input=(psk or "") + "\n")
    if not ok:
        raise ValueError("Anlegen fehlgeschlagen: " + (out.splitlines() or ["?"])[-1])
    if psk:
        # 1.8.220: festhalten, wie das Passwort hineinkam – seit 1.8.218 direkt in die Datei von NetworkManager (nie in
        # der Prozessliste), im Ausweg über nmcli (dann kurz sichtbar). Vorher wurde die Meldung des Hilfsskripts
        # beim Gelingen verworfen, man sah es nirgends.
        if "Passwort über nmcli gesetzt" in out:
            _applog("WARN", "wifi_psk_stored", way=PSK_WAY_NMCLI)
        else:
            _applog("INFO", "wifi_psk_stored", way=PSK_WAY_FILE)
    return prio


def remove_fallback(name):
    if not str(name).startswith("hsp-"):
        raise ValueError("Nur Ausweich-WLANs lassen sich hier löschen")
    ok, out = helper("remove", name)
    if not ok:
        raise ValueError("Löschen fehlgeschlagen: " + (out.splitlines() or ["?"])[-1])


def read_log():
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write_log(entry):
    d = read_log() + [entry]
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps(d[-50:]), encoding="utf-8")
    except OSError:
        pass


def _applog(level, event, **d):
    try:
        from applog import log
        log(level, "wifi", event, **d)
    except Exception:
        pass


def _blip_day(t):
    """Tag in der eingestellten Zeit (UTC oder Ortszeit des Pi) – wie überall im Dashboard."""
    try:
        return time.strftime("%Y-%m-%d", __import__("timefmt").struct(t))
    except Exception:
        return time.strftime("%Y-%m-%d", time.localtime(t))


def _blips(w, now, nt, add=False):
    """Kurze Aussetzer zählen (add) und nach dem Tageswechsel die Zahl des Vortags einmal still melden."""
    b = w.get("blips") or {}
    day = _blip_day(now)
    if b.get("day") and b["day"] != day:
        if b.get("n"):
            hm = __import__("timefmt").hm
            nt.event("wifi_blips", "info", "system", f"{b['n']} kurze WLAN-Aussetzer am {b['day']}",
                     f"Der Router antwortete jeweils kurz nicht (unter 2 Minuten), die Verbindung kam von selbst "
                     f"zurück. Erster {hm(b['first'])}, letzter {hm(b['last'])}.",
                     fix="Nichts zu tun, solange es einzelne sind. Bei vielen: Pi oder Router umstellen, anderen "
                         "WLAN-Kanal im Router wählen oder ein Netzwerkkabel.", notify=False)
            _applog("INFO", "wifi_blips_summary", day=b["day"], count=b["n"])
        b = {}
    if add:
        b = {"day": day, "n": b.get("n", 0) + 1, "first": b.get("first") or now, "last": now}
    if b != (w.get("blips") or {}):
        if b:
            w["blips"] = b
        else:
            w.pop("blips", None)


def check(st, now=None, nt=None):
    """Einmal je Minute. st: Zustand aus health (wird verändert), nt: notices-Modul."""
    now = now or time.time()
    if nt is None:
        import notices as nt
    w = st.setdefault("wifi", {})
    try:
        adapter_check(w, now, nt)                       # zwei WLAN-Adapter: den gewünschten benutzen (1.8.101)
    except Exception as e:
        _applog("WARN", "wifi_adapter_failed", error=f"{type(e).__name__}: {e}")
    iface = wifi_iface()
    if not iface or cable_ok():
        for k in [k for k in w if k != "adapter"]:
            w.pop(k, None)
        nt.clear("wifi_down"); nt.clear("wifi_weak")
        return
    _blips(w, now, nt)
    ln = link(iface)
    good = False
    if ln["connected"]:
        good, _ = gateway_ok(iface)
    # Empfangsstärke: die letzten 15 Messungen
    if ln["dbm"] is not None:
        w["dbm"] = (w.get("dbm") or [])[-14:] + [ln["dbm"]]
        med = sorted(w["dbm"])[len(w["dbm"]) // 2]
        if len(w["dbm"]) >= 15 and med < WEAK_DBM:
            nt.raise_("wifi_weak", "warn", "system", f"WLAN-Empfang schwach ({med} dBm)",
                      f"Der Pi empfängt das WLAN „{ln['ssid'] or '?'}“ seit 15 min nur mit etwa {med} dBm – unter "
                      f"{WEAK_DBM} dBm reißt die Verbindung leicht ab.",
                      fix="Pi oder Router umstellen, einen WLAN-Repeater näher an den Pi bringen, oder ein Netzwerkkabel.",
                      notify=False)
        elif med >= OK_DBM:
            nt.clear("wifi_weak")
    if good:
        if w.get("down_since"):
            mins = max(1, round((now - w["down_since"]) / 60))
            how = w.get("last_step") or "von selbst wieder verbunden"
            entry = {"from": w["down_since"], "to": now, "minutes": mins, "fixed_by": how, "ssid": ln["ssid"],
                     "steps": w.get("steps", [])}
            _write_log(entry)
            _applog("INFO", "wifi_restored", minutes=mins, fixed_by=how, ssid=ln["ssid"])
            nt.clear("wifi_down")
            nt.event("network", "info", "system", f"WLAN war {mins} min weg – wieder da",
                     f"Wiederhergestellt: {how}. Verbunden mit „{ln['ssid'] or '?'}“.")
        elif w.get("suspect"):                              # nur eine Prüfung ohne Antwort: kurzer Aussetzer
            _blips(w, now, nt, add=True)
            _applog("INFO", "wifi_blip", ssid=ln["ssid"], seconds=round(now - w["suspect"]))
        for k in ("down_since", "steps", "last_step", "cycle_t0", "suspect"):
            w.pop(k, None)
        _back_to_main(w, ln, now)
        return
    # keine Verbindung (oder Router antwortet nicht)
    if not w.get("down_since"):
        if not w.get("suspect"):                            # erste Prüfung ohne Antwort: noch kein Ausfall
            w["suspect"] = now
            return
        w["down_since"] = w.pop("suspect")                  # zweite hintereinander: Ausfall seit der ersten
        w["cycle_t0"] = w["down_since"]
        w["steps"] = []
        _applog("WARN", "wifi_lost", ssid=ln["ssid"], connected=ln["connected"])
        return
    if now - w["cycle_t0"] >= CYCLE_MIN * 60:                  # neue Runde
        w["cycle_t0"], w["steps"] = now, []
    mins = (now - w["cycle_t0"]) / 60
    for at, step, text in STEPS:
        if mins >= at and step not in w["steps"]:
            w["steps"].append(step)
            if step == "reload-driver" and _is_usb(SYS_NET / iface):
                continue                                # der Treiber des internen WLAN hilft einem USB-Stick nicht
            ok, out = helper(step, iface) if step == "reconnect" else helper(step)
            w["last_step"] = text
            _applog("WARN" if ok else "ERROR", "wifi_heal", step=step, ok=ok, output=out[-200:],
                    down_min=round((now - w["down_since"]) / 60))
            nt.raise_("wifi_down", "warn", "system", "WLAN-Verbindung weg",
                      f"Seit {__import__('timefmt').hm(w['down_since'])} keine Verbindung zum Router. "
                      f"Zuletzt versucht: {text}. Hesperos DX versucht es weiter von selbst.", notify=False)
            break


def _back_to_main(w, ln, now):
    """Auf einem Ausweich-WLAN und das Haupt-WLAN wieder in Reichweite: zurückwechseln (höchstens alle 10 min)."""
    ssid = ln.get("ssid")
    # schon als Haupt-WLAN erkannt: nicht jede Minute die Verbindungsliste holen (jeder Aufruf geht über sudo und
    # schreibt drei Zeilen ins Systemjournal – vorher gut 1.400-mal am Tag); erst wieder, wenn das WLAN wechselt
    if not ssid or w.get("main_ssid") == ssid or now - w.get("main_try", 0) < BACK_TO_MAIN_S:
        return
    nets = networks()
    cur = next((n for n in nets if n["active"]), None)
    if not cur:
        return
    if not cur["fallback"]:
        w["main_ssid"] = ssid
        return
    w.pop("main_ssid", None)
    w["main_try"] = now
    mains = sorted((n for n in nets if not n["fallback"]), key=lambda n: -n["prio"])
    visible = {x["ssid"] for x in scan()}
    for m in mains:
        if m["ssid"] in visible:
            ok, out = helper("switch", m["name"])
            _applog("INFO", "wifi_back_to_main", ssid=m["ssid"], ok=ok)
            return


def status():
    iface = wifi_iface()
    ln = link(iface) if iface else {"connected": False, "ssid": None, "dbm": None}
    return {"iface": iface, "cable": cable_ok(), **ln, "log": read_log()[-10:][::-1],
            "helper": Path(HELPER).exists(), "blips": _blips_today(), "adapters": adapters(), "adapter_mode": _mode()}


def _blips_today():
    """Kurze Aussetzer heute (aus dem Zustand der Gesundheitsprüfung) – {n, last} oder None."""
    try:
        b = (json.loads((BASE / "data" / "health_state.json").read_text(encoding="utf-8")).get("wifi") or {}).get("blips") or {}
    except Exception:
        return None
    return {"n": b["n"], "last": b.get("last")} if b.get("n") and b.get("day") == _blip_day(time.time()) else None
