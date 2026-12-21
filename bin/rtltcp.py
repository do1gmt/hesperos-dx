"""Stick über rtl_tcp (1.8.264): rtl_tcp öffnet den Stick einmal und hält ihn offen; Hesperos DX holt die Rohdaten
über eine Verbindung auf 127.0.0.1 ab und stimmt mit einem kurzen Befehl um – ohne den Stick zu schließen und neu
zu öffnen wie bei rtl_sdr. Genutzt vom Frequenzpool und seiner Hintergrund-Suche, die ständig umstimmen.

RtlTcp verhält sich nach außen wie der Popen von rtl_sdr (stdout.read, poll, terminate, wait, kill), so bleiben
Live, die Wache gegen hängenden Empfang und der USB-Reset unverändert. Der Port lauscht nur auf 127.0.0.1 –
niemand im Netz kann den Stick steuern oder mithören.

Befehle (je 5 Byte: Kennung, 4 Byte Wert, Netzwerk-Reihenfolge) nach dem rtl_tcp-Protokoll."""
import shutil
import socket
import struct
import subprocess
import time

CMD_FREQ, CMD_RATE, CMD_GAIN_MODE, CMD_GAIN, CMD_PPM, CMD_AGC, CMD_DIRECT, CMD_BIAS = 1, 2, 3, 4, 5, 8, 9, 14
CONNECT_S = 8.0          # so lange darf rtl_tcp zum Öffnen des Sticks brauchen


def available():
    return shutil.which("rtl_tcp") is not None


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


class RtlTcp:
    """rtl_tcp als Unterprozess samt Verbindung. Wirft RuntimeError, wenn rtl_tcp den Stick nicht öffnet."""

    def __init__(self, dev, freq_hz, rate, ppm=0, gain=0, direct=False, bias_t=False, binary="rtl_tcp"):
        self.port = _free_port()
        cmd = [binary, "-a", "127.0.0.1", "-p", str(self.port), "-d", str(dev), "-s", str(int(rate)),
               "-P", str(int(ppm))]
        if not direct:
            cmd += ["-f", str(int(freq_hz))]
        if gain and not direct:
            cmd += ["-g", str(gain)]
        if bias_t:
            cmd += ["-T"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pid = self.proc.pid
        self.sock = None
        self.closed = False
        self.freq_hz, self.gain, self.direct = int(freq_hz), gain, bool(direct)
        self.tunes = 0                       # Umstimmungen ohne Neustart (Anzeige, Test)
        t_end = time.time() + CONNECT_S
        last = None
        while time.time() < t_end:
            if self.proc.poll() is not None:
                raise RuntimeError(f"rtl_tcp beendet (Code {self.proc.returncode}) – Stick belegt oder nicht da?")
            try:
                self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=1.0)
                break
            except OSError as ex:
                last = ex
                time.sleep(0.15)
        if self.sock is None:
            self.terminate()
            raise RuntimeError(f"rtl_tcp antwortet nicht ({last})")
        try:
            self.sock.settimeout(3.0)
            head = self._recv_exact(12)
        except OSError as ex:
            self.terminate()
            raise RuntimeError(f"rtl_tcp: keine Kennung ({ex})")
        if head[:4] != b"RTL0":
            self.terminate()
            raise RuntimeError("rtl_tcp: unbekannte Kennung")
        self.tuner = struct.unpack(">I", head[4:8])[0]
        self.sock.settimeout(0.5)
        if direct:                           # Kurzwelle: Q-Zweig wie „-D 2“ bei rtl_sdr, dann erst die Frequenz
            self.command(CMD_DIRECT, 2)
            self.command(CMD_FREQ, int(freq_hz))
        self.stdout = self                   # wie Popen: proc.stdout.read(n)

    # ---------------- Befehle
    def command(self, cmd, value):
        if self.sock is None or self.closed:
            raise RuntimeError("rtl_tcp: keine Verbindung")
        self.sock.sendall(struct.pack(">BI", cmd, int(value) & 0xFFFFFFFF))

    def set_freq(self, freq_hz):
        self.command(CMD_FREQ, int(freq_hz))
        self.freq_hz = int(freq_hz)
        self.tunes += 1

    def set_gain(self, gain):
        """0/None = Automatik des Sticks, sonst feste Stufe in dB."""
        if gain:
            self.command(CMD_GAIN_MODE, 1)
            self.command(CMD_GAIN, int(round(float(gain) * 10)))
        else:
            self.command(CMD_GAIN_MODE, 0)
        self.gain = gain

    # ---------------- Lesen
    def _recv_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OSError("Verbindung zu")
            buf += chunk
        return bytes(buf)

    def read(self, n):
        """Wie Popen.stdout.read(n): wartet auf n Byte; b"" bzw. der Rest, wenn rtl_tcp endet."""
        buf = bytearray()
        view = memoryview(bytearray(n))
        while len(buf) < n and not self.closed:
            try:
                k = self.sock.recv_into(view[:n - len(buf)])
            except socket.timeout:
                if self.proc.poll() is not None:
                    break
                continue
            except OSError:
                break
            if k == 0:
                break
            buf += view[:k]
        return bytes(buf)

    # ---------------- wie Popen
    def poll(self):
        rc = self.proc.poll()
        return rc if rc is not None else (0 if self.closed else None)

    @property
    def returncode(self):
        return self.proc.returncode

    def _close_sock(self):
        self.closed = True
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass

    def terminate(self):
        self._close_sock()
        try:
            self.proc.terminate()
        except Exception:
            pass

    def kill(self):
        self._close_sock()
        try:
            self.proc.kill()
        except Exception:
            pass

    def wait(self, timeout=None):
        return self.proc.wait(timeout=timeout)
