<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

final class MqttClient {
    private $stream;
    private int $packetId = 1;
    private string $clientId;

    public function __construct(
        private string $host,
        private int $port,
        private bool $tls,
        private string $username,
        private string $password,
        private int $timeout = 10
    ) {
        $this->clientId = 'd1lm_' . substr(md5(site_url() . microtime(true)), 0, 18);
    }

    public function connect(): void {
        $scheme = $this->tls ? 'ssl' : 'tcp';
        $ctx = stream_context_create([
            'ssl' => [
                'verify_peer' => true,
                'verify_peer_name' => true,
                'peer_name' => $this->host,
                'SNI_enabled' => true,
                'allow_self_signed' => false,
            ]
        ]);
        $errno = 0; $errstr = '';
        $this->stream = @stream_socket_client(
            $scheme . '://' . $this->host . ':' . $this->port,
            $errno,
            $errstr,
            $this->timeout,
            STREAM_CLIENT_CONNECT,
            $ctx
        );
        if (!$this->stream) throw new \RuntimeException("Socket-Verbindung fehlgeschlagen: $errno $errstr");
        stream_set_timeout($this->stream, $this->timeout);

        // MQTT 3.1.1 CONNECT
        $vh = $this->str('MQTT') . chr(4); // protocol name + level
        $flags = 0x02; // clean session
        $payload = $this->str($this->clientId);
        if ($this->username !== '') { $flags |= 0x80; $payload .= $this->str($this->username); }
        if ($this->password !== '') { $flags |= 0x40; $payload .= $this->str($this->password); }
        $vh .= chr($flags) . pack('n', 30);
        $this->write(chr(0x10) . $this->len(strlen($vh . $payload)) . $vh . $payload);

        $pkt = $this->readPacket();
        if ($pkt['type'] !== 2 || strlen($pkt['body']) < 2) {
            throw new \RuntimeException('MQTT CONNACK ungültig. Pakettyp=' . $pkt['type'] . ' Hex=' . bin2hex($pkt['body']));
        }
        $code = ord($pkt['body'][1]);
        if ($code !== 0) throw new \RuntimeException('MQTT CONNACK Fehlercode ' . $code);
    }

    public function subscribe(string $topic): void {
        $id = $this->packetId++;
        $payload = pack('n', $id) . $this->str($topic) . chr(0); // QoS 0
        $this->write(chr(0x82) . $this->len(strlen($payload)) . $payload);

        $deadline = time() + $this->timeout;
        while (time() <= $deadline) {
            $pkt = $this->readPacket();
            if ($pkt['type'] === 9) { // SUBACK
                if (strlen($pkt['body']) < 3) throw new \RuntimeException('MQTT SUBACK zu kurz.');
                $rid = unpack('n', substr($pkt['body'], 0, 2))[1];
                if ($rid !== $id) continue;
                $rc = ord($pkt['body'][2]);
                if ($rc === 0x80) throw new \RuntimeException('MQTT SUBACK abgelehnt.');
                return;
            }
            // PUBLISH before SUBACK is legal on some brokers; keep it queued? For this simple client ignore here.
            if ($pkt['type'] === 3) continue;
            if ($pkt['type'] === 13) continue; // pingresp
            throw new \RuntimeException('MQTT SUBACK unerwarteter Pakettyp=' . $pkt['type'] . ' Hex=' . bin2hex($pkt['body']));
        }
        throw new \RuntimeException('MQTT SUBACK Timeout.');
    }

    public function readMessages(int $seconds, int $max): array {
        $out = [];
        $end = microtime(true) + $seconds;
        while (microtime(true) < $end && count($out) < $max) {
            $left = max(1, (int)ceil($end - microtime(true)));
            stream_set_timeout($this->stream, $left);
            try { $pkt = $this->readPacket(); } catch (\RuntimeException $e) {
                if (str_contains($e->getMessage(), 'Timeout')) break;
                throw $e;
            }
            if ($pkt['type'] === 3) {
                $msg = $this->parsePublish($pkt['flags'], $pkt['body']);
                if ($msg) $out[] = $msg;
            } elseif ($pkt['type'] === 13) {
                continue;
            }
        }
        return $out;
    }

    public function disconnect(): void {
        if ($this->stream) {
            @fwrite($this->stream, chr(0xE0) . chr(0));
            @fclose($this->stream);
            $this->stream = null;
        }
    }

    private function parsePublish(int $flags, string $body): ?array {
        if (strlen($body) < 2) return null;
        $tlen = unpack('n', substr($body, 0, 2))[1];
        if (strlen($body) < 2 + $tlen) return null;
        $topic = substr($body, 2, $tlen);
        $pos = 2 + $tlen;
        $qos = ($flags >> 1) & 0x03;
        if ($qos > 0) $pos += 2;
        $payload = substr($body, $pos);
        return ['topic' => $topic, 'payload' => $payload];
    }

    private function readPacket(): array {
        $first = $this->readBytes(1);
        if ($first === '') throw new \RuntimeException('MQTT Timeout.');
        $byte1 = ord($first);
        $mult = 1; $len = 0; $loops = 0;
        do {
            $b = ord($this->readBytes(1));
            $len += ($b & 127) * $mult;
            $mult *= 128;
            $loops++;
            if ($loops > 4) throw new \RuntimeException('MQTT Remaining-Length ungültig.');
        } while (($b & 128) !== 0);
        $body = $len > 0 ? $this->readBytes($len) : '';
        return ['type' => ($byte1 >> 4), 'flags' => ($byte1 & 0x0F), 'body' => $body];
    }

    private function readBytes(int $n): string {
        $buf = '';
        while (strlen($buf) < $n) {
            $chunk = @fread($this->stream, $n - strlen($buf));
            if ($chunk === false || $chunk === '') {
                $meta = stream_get_meta_data($this->stream);
                if (!empty($meta['timed_out'])) throw new \RuntimeException('MQTT Timeout.');
                if (!empty($meta['eof'])) throw new \RuntimeException('MQTT Verbindung geschlossen.');
                usleep(20000);
                continue;
            }
            $buf .= $chunk;
        }
        return $buf;
    }

    private function write(string $data): void {
        $written = @fwrite($this->stream, $data);
        if ($written === false || $written < strlen($data)) throw new \RuntimeException('MQTT Schreibfehler.');
    }

    private function str(string $s): string { return pack('n', strlen($s)) . $s; }

    private function len(int $len): string {
        $out = '';
        do {
            $d = $len % 128;
            $len = intdiv($len, 128);
            if ($len > 0) $d |= 128;
            $out .= chr($d);
        } while ($len > 0);
        return $out;
    }
}
