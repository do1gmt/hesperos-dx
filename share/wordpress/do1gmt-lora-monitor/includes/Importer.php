<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

final class Importer {
    private const LOCK_KEY  = 'd1lm_import_lock';
    private const CACHE_KEY = 'd1lm_last_import';

    /**
     * @param bool   $force  Cache ignorieren (Admin-Test / Cron).
     * @param string $source Nur fürs Logging: 'cron' | 'admin' | 'frontend'.
     */
    public static function run(bool $force = false, string $source = 'manual'): array {
        $o = Plugin::options();

        if (!$force && (int)$o['cache_seconds'] > 0) {
            $last = (int) get_transient(self::CACHE_KEY);
            if ($last && time() - $last < (int)$o['cache_seconds']) {
                return ['ok' => true, 'cached' => true, 'count' => 0, 'message' => 'Cache aktiv, kein neuer MQTT-Abruf.'];
            }
        }

        // Lock gegen parallele Abrufe (Cron + Admin-Test + ggf. Frontend-Trigger).
        if (get_transient(self::LOCK_KEY)) {
            return ['ok' => false, 'count' => 0, 'message' => 'Abruf läuft bereits (Lock aktiv).'];
        }
        set_transient(self::LOCK_KEY, time(), max(30, (int)$o['read_seconds'] + 25));

        try {
            $client = new MqttClient($o['host'], (int)$o['port'], (bool)$o['tls'], $o['username'], $o['password'], 10);
            try {
                $client->connect();
                foreach (self::topic_list($o['topic']) as $t) {
                    $client->subscribe($t);
                }
                $messages = $client->readMessages((int)$o['read_seconds'], (int)$o['max_packets']);
                $client->disconnect();
            } catch (\Throwable $e) {
                try { $client->disconnect(); } catch (\Throwable $ignore) {}
                Plugin::log('error', 'MQTT Fehler (' . $source . '): ' . $e->getMessage());
                return ['ok' => false, 'message' => $e->getMessage(), 'count' => 0];
            }

            [$saved, $debugSaved] = self::process($messages, $o);
            set_transient(self::CACHE_KEY, time(), max(1, (int)$o['cache_seconds']));

            Plugin::log('info', sprintf(
                'MQTT OK (%s): %d Nachrichten gelesen, %d für Node gespeichert, %d Debug-Rohdaten abgelegt.',
                $source, count($messages), $saved, $debugSaved
            ));

            return [
                'ok'      => true,
                'count'   => $saved,
                'message' => sprintf('%d Nachrichten gelesen, %d gespeichert, %d Debug-Rohdaten.', count($messages), $saved, $debugSaved),
            ];
        } finally {
            delete_transient(self::LOCK_KEY);
        }
    }

    /**
     * Nachrichten auswerten und speichern – gemeinsam für den MQTT-Abruf und die direkte Lieferung von
     * Hesperos DX (REST, ab 0.10.0). $messages: Liste von ['topic' => string, 'payload' => string (JSON)].
     * Rückgabe: [gespeichert, Debug-Rohdaten].
     */
    public static function process(array $messages, ?array $o = null): array {
        $o = $o ?? Plugin::options();
        $saved = 0;
        $debugSaved = 0;
        $debugLimit = !empty($o['debug_enabled']) ? (int)($o['debug_max_rows'] ?? 25) : 0;

        foreach (array_values($messages) as $idx => $m) {
            $analysis = self::analyze($m['topic'], $m['payload'], $o['node_id'], $o['match_mode']);

            // Node-Register pflegen (Namen/Hardware/zuletzt gesehen) – unabhängig vom Match.
            self::harvest_node($m['payload']);

            if ($debugLimit > 0 && $idx < $debugLimit) {
                self::store_debug($m['topic'], $m['payload'], $analysis);
                $debugSaved++;
            }
            if ($analysis['matched'] && self::store_packet($m['topic'], $m['payload'], $o['node_id'], $analysis, !empty($o['skip_json']), $m['received_at'] ?? null)) {
                $saved++;
            }
        }

        self::prune_packets((int)$o['retention_packets']);
        return [$saved, $debugSaved];
    }

    // ---------------------------------------------------------------------
    // Matching
    // ---------------------------------------------------------------------

    /**
     * Bestimmt, ob/aus welchem Grund ein Paket zum konfigurierten Node gehört,
     * und liefert die aufbereiteten IDs zurück. Kein Substring-Matching mehr –
     * verglichen wird ausschließlich der numerische Node-Wert.
     */
    private static function analyze(string $topic, string $payload, string $nodeList, string $matchMode): array {
        $json = json_decode($payload, true);
        if (!is_array($json)) $json = null;

        $nodeVals = self::node_values($nodeList);

        $fromVal = ($json && isset($json['from']))   ? self::id_value((string)$json['from'], false) : null;
        $toVal   = ($json && isset($json['to']))     ? self::id_value((string)$json['to'], false)   : null;

        // Gateway = letztes Topic-Segment (!hex) oder json.sender.
        $gwVal = self::gateway_value($topic, $json);

        $isSelf = ($fromVal !== null && in_array($fromVal, $nodeVals, true));
        $isGw   = ($gwVal !== null && in_array($gwVal, $nodeVals, true));

        if ($matchMode === 'self') {
            $matched = $isSelf;
        } elseif ($matchMode === 'gateway_only') {
            $matched = $isGw;
        } else { // 'gateway' = Absender ODER Gateway
            $matched = $isSelf || $isGw;
        }

        $role = ($matchMode === 'gateway_only')
            ? ($isGw ? 'gateway' : '')
            : ($isSelf ? 'self' : ($isGw ? 'gateway' : ''));

        // Owner = die eigene Node, die den Match ausgelöst hat (für Gruppierung im Frontend).
        $ownerVal = ($role === 'self') ? $fromVal : (($role === 'gateway') ? $gwVal : null);
        $ownerHex = ($ownerVal !== null) ? self::fmt($ownerVal) : self::fmt($nodeVals[0] ?? null);

        if ($matched) {
            $reason = ($role === 'self') ? 'Absender = Node' : 'Gateway = Node';
        } elseif (empty($nodeVals)) {
            $reason = 'Keine gültige Node-ID konfiguriert.';
        } elseif ($fromVal === null && $gwVal === null) {
            $reason = 'Keine auswertbare from/gateway-ID im Paket.';
        } elseif ($matchMode === 'gateway_only' && $isSelf) {
            $reason = 'Nur Absender, kein Gateway – im Modus „nur Gateway" ignoriert.';
        } else {
            $reason = 'from/gateway gefunden, aber ungleich Node.';
        }

        return [
            'matched'   => $matched,
            'role'      => $role,
            'reason'    => $reason,
            'node'      => $ownerHex,
            'from'      => self::fmt($fromVal),
            'to'        => self::fmt($toVal),
            'gateway'   => self::fmt($gwVal),
            'from_val'  => $fromVal,
            'to_val'    => $toVal,
            'gw_val'    => $gwVal,
        ];
    }

    private static function gateway_value(string $topic, ?array $json): ?int {
        $parts = explode('/', $topic);
        $last  = trim((string) end($parts));
        if ($last !== '' && $last[0] === '!' ) {
            $v = self::id_value($last, true);
            if ($v !== null) return $v;
        }
        if (is_array($json) && isset($json['sender'])) {
            return self::id_value((string)$json['sender'], true);
        }
        // Fallback: irgendein Segment in !hex-Form.
        foreach ($parts as $p) {
            $p = trim($p);
            if ($p !== '' && $p[0] === '!') {
                $v = self::id_value($p, true);
                if ($v !== null) return $v;
            }
        }
        return null;
    }

    private static function looks_hex(string $value): bool {
        $v = strtolower(trim($value));
        $v = ltrim($v, '!');
        if ($v === '') return false;
        if (ctype_digit($v)) return false;       // reine Ziffern = dezimal
        return ctype_xdigit($v);                  // enthält a-f = hex
    }

    /**
     * Liefert den numerischen Node-Wert (uint32) oder null.
     * $isHex steuert die Interpretation reiner Ziffern: false = dezimal.
     */
    private static function id_value(string $value, bool $isHex): ?int {
        $v = strtolower(trim($value));
        $v = ltrim($v, '!');
        if ($v === '') return null;
        if ($isHex) {
            return ctype_xdigit($v) ? (int) hexdec($v) : null;
        }
        if (ctype_digit($v)) return (int) $v;
        if (ctype_xdigit($v)) return (int) hexdec($v); // Topic-Segmente sind hex
        return null;
    }

    private static function fmt(?int $val): ?string {
        return $val === null ? null : '!' . dechex($val);
    }

    /** Öffentlicher Helfer: beliebige ID-Form -> kanonisches !hex (oder null). */
    public static function canonical(string $value): ?string {
        $v = self::id_value($value, self::looks_hex($value));
        return self::fmt($v);
    }

    /** Topic-Feld (mehrzeilig/kommagetrennt) -> Liste einzelner Topics. */
    public static function topic_list(string $value): array {
        $out = [];
        foreach (preg_split('/[\r\n,;]+/', trim($value)) as $t) {
            $t = trim($t);
            if ($t !== '' && !in_array($t, $out, true)) $out[] = $t;
        }
        if (!$out) $out[] = 'msh/EU_868/2/json/#';
        return $out;
    }

    /** Liste roher Node-Eingaben -> eindeutige numerische Werte. */
    public static function node_values(string $list): array {
        $out = [];
        foreach (preg_split('/[\s,;]+/', trim($list)) as $tok) {
            if ($tok === '') continue;
            $v = self::id_value($tok, self::looks_hex($tok));
            if ($v !== null) $out[$v] = true;
        }
        return array_keys($out);
    }

    /** Liste roher Node-Eingaben -> kanonische !hex (Reihenfolge erhalten, dedupliziert). */
    public static function node_list(string $list): array {
        $out = [];
        foreach (preg_split('/[\s,;]+/', trim($list)) as $tok) {
            if ($tok === '') continue;
            $hex = self::canonical($tok);
            if ($hex && !in_array($hex, $out, true)) $out[] = $hex;
        }
        return $out;
    }

    /** Meshtastic-Rollen-Enum -> Klartext (Zahl in Klammern angehängt). */
    public static function role_label($role): string {
        if ($role === null || $role === '') return '';
        $map = [
            0 => 'Client', 1 => 'Client (stumm)', 2 => 'Router', 3 => 'Router/Client',
            4 => 'Repeater', 5 => 'Tracker', 6 => 'Sensor', 7 => 'TAK',
            8 => 'Client (versteckt)', 9 => 'Lost & Found', 10 => 'TAK-Tracker', 11 => 'Router (late)',
        ];
        if (is_numeric($role)) {
            $n = (int)$role;
            return isset($map[$n]) ? $map[$n] . ' (' . $n . ')' : 'Rolle ' . $n;
        }
        return (string)$role; // bereits Klartext aus der Bridge
    }

    /** Meshtastic-HardwareModel-Enum -> Modellname (Zahl angehängt). Unbekannt -> "HW n". */
    public static function hardware_label($hw): string {
        if ($hw === null || $hw === '') return '';
        if (!is_numeric($hw)) return (string)$hw; // bereits Klartext
        $n = (int)$hw;
        $map = [
            0=>'unbekannt',1=>'TLora V2',2=>'TLora V1',3=>'TLora V2.1-1.6',4=>'T-Beam',
            5=>'Heltec V2.0',6=>'T-Beam v0.7',7=>'T-Echo',8=>'TLora V1.1-1.3',9=>'RAK4631',
            10=>'Heltec V2.1',11=>'Heltec V1',12=>'T-Beam S3 Core',13=>'RAK11200',14=>'Nano G1',
            15=>'TLora V2.1-1.8',16=>'TLora T3-S3',17=>'Nano G1 Explorer',18=>'Nano G2 Ultra',
            19=>'LoRa Type',25=>'Station G1',26=>'RAK11310',29=>'CanaryOne',30=>'RP2040 LoRa',
            31=>'Station G2',32=>'LoRa Relay V1',37=>'Portduino',38=>'Android Sim',39=>'DIY V1',
            42=>'M5Stack',43=>'Heltec V3',44=>'Heltec WSL V3',47=>'RPi Pico',48=>'Heltec Wireless Tracker',
            49=>'Heltec Wireless Paper',50=>'T-Deck',51=>'T-Watch S3',52=>'PicoComputer S3',
            53=>'Heltec HT62',54=>'EBYTE ESP32-S3',55=>'ESP32-S3 Pico',57=>'Heltec Wireless Paper v1.0',
            58=>'Heltec Wireless Tracker v1.0',59=>'unPhone',61=>'CDEBYTE EoRa-S3',63=>'nRF52 ProMicro DIY',
            64=>'RadioMaster 900 Bandit Nano',65=>'Heltec Capsule Sensor V3',66=>'Heltec Vision Master T190',
            67=>'Heltec Vision Master E213',68=>'Heltec Vision Master E290',69=>'Heltec Mesh Node T114',
            70=>'SenseCAP Indicator',71=>'Tracker T1000-E',72=>'RAK3172',73=>'WIO-E5',
            74=>'RadioMaster 900 Bandit',77=>'M5Stack CoreBasic',78=>'M5Stack Core2',79=>'RPi Pico2',
            80=>'M5Stack CoreS3',81=>'Seeed XIAO S3',82=>'MS24SF1',83=>'TLora C6',
            255=>'privat/Custom',
        ];
        return isset($map[$n]) ? $map[$n] . ' (' . $n . ')' : 'HW ' . $n;
    }

    // ---------------------------------------------------------------------
    // Node-Register
    // ---------------------------------------------------------------------

    /** Liest from-ID und (falls vorhanden) Nodeinfo-Namen aus einem Paket und pflegt das Register. */
    private static function harvest_node(string $payload): void {
        $json = json_decode($payload, true);
        if (!is_array($json) || !isset($json['from'])) return;

        $num = self::id_value((string)$json['from'], false);
        if ($num === null) return;
        $hex = self::fmt($num);

        $long = $short = $hw = $role = '';

        $pd = $json['payload'] ?? null;
        $decoded = $json['decoded'] ?? null;
        $type = strtolower((string)($json['type'] ?? ($decoded['portnum'] ?? $decoded['type'] ?? '')));

        $src = is_array($pd) ? $pd : (is_array($decoded['user'] ?? null) ? $decoded['user'] : null);
        if (is_array($src) && ($type === 'nodeinfo' || isset($src['longname']) || isset($src['shortname']) || isset($src['long_name']) || isset($src['short_name']))) {
            $long  = (string)($src['longname']  ?? $src['long_name']  ?? '');
            $short = (string)($src['shortname'] ?? $src['short_name'] ?? '');
            if (isset($src['hardware'])) $hw = (string)$src['hardware'];
            if (isset($src['role']))     $role = (string)$src['role'];
        }

        self::learn_node($hex, $num, $long, $short, $hw, $role);
    }

    private static function learn_node(string $hex, int $num, string $long, string $short, string $hw, string $role): void {
        global $wpdb;
        $t = $wpdb->prefix . 'd1lm_nodes';
        $now = current_time('mysql', true);

        // '' wird per NULLIF zu NULL -> COALESCE überschreibt bekannte Werte nicht mit Leerwerten.
        $wpdb->query($wpdb->prepare(
            "INSERT INTO {$t} (node_id,num_id,long_name,short_name,hardware,role,last_seen,updated_at)
             VALUES (%s,%d,%s,%s,%s,%s,%s,%s)
             ON DUPLICATE KEY UPDATE
               num_id     = COALESCE(num_id, VALUES(num_id)),
               long_name  = COALESCE(NULLIF(VALUES(long_name),''),  long_name),
               short_name = COALESCE(NULLIF(VALUES(short_name),''), short_name),
               hardware   = COALESCE(NULLIF(VALUES(hardware),''),   hardware),
               role       = COALESCE(NULLIF(VALUES(role),''),       role),
               last_seen  = GREATEST(COALESCE(last_seen,'1970-01-01 00:00:00'), VALUES(last_seen)),
               updated_at = VALUES(updated_at)",
            $hex, $num,
            $long !== '' ? mb_substr($long, 0, 191) : '',
            $short !== '' ? mb_substr($short, 0, 48) : '',
            $hw, $role, $now, $now
        ));

        // Register begrenzen (neueste 5000 nach last_seen behalten).
        $wpdb->query(
            "DELETE FROM {$t} WHERE node_id NOT IN (
                SELECT node_id FROM (SELECT node_id FROM {$t} ORDER BY last_seen DESC LIMIT 5000) AS keep_rows
            )"
        );
    }

    // ---------------------------------------------------------------------
    // Speicherung
    // ---------------------------------------------------------------------

    /** $receivedAt: UTC 'Y-m-d H:i:s' – bei nachgereichten Lieferungen (Hesperos DX) die echte Empfangszeit. */
    private static function store_packet(string $topic, string $payload, string $nodeId, array $analysis, bool $skipUnknown = false, ?string $receivedAt = null): bool {
        $json   = json_decode($payload, true);
        $parsed = self::parse(is_array($json) ? $json : null, $payload);

        if ($skipUnknown && in_array($parsed['type'], ['json', 'raw'], true)) {
            return false; // unbekannte/rohe Pakete auf Wunsch nicht speichern
        }
        if ($parsed['type'] === 'text' && Plugin::is_secret_text($parsed['text'])) {
            return false; // geheimer Befehl des Hesperos-Antwortbots (0.10.3): nie auf die Seite
        }

        global $wpdb;
        $wpdb->insert($wpdb->prefix . 'd1lm_packets', [
            'received_at' => $receivedAt ?: current_time('mysql', true), // UTC
            'topic'       => mb_substr($topic, 0, 255),
            'node_id'     => $analysis['node'] ?: $nodeId, // Owner-Node (für Gruppierung)
            'gateway_id'  => $analysis['gateway'],    // tatsächliches Gateway
            'match_role'  => $analysis['role'],       // 'self' | 'gateway'
            'packet_type' => $parsed['type'],
            'from_id'     => $analysis['from'] ?: ($parsed['from'] ?: null), // echter Absender (!hex)
            'to_id'       => $analysis['to'] ?: ($parsed['to'] ?: null),
            'text_content'=> $parsed['text'],
            'rssi'        => $parsed['rssi'],
            'snr'         => $parsed['snr'],
            'raw_payload' => $payload,
            'raw_json'    => is_array($json) ? wp_json_encode($json) : null,
        ]);
        return true;
    }

    private static function store_debug(string $topic, string $payload, array $analysis): void {
        global $wpdb;

        $view = [
            'match'    => $analysis['matched'] ? 'ja' : 'nein',
            'role'     => $analysis['role'] ?: '-',
            'reason'   => $analysis['reason'],
            'node'     => $analysis['node'],
            'from'     => $analysis['from'],
            'to'       => $analysis['to'],
            'gateway'  => $analysis['gateway'],
            'payload_preview' => self::pretty_payload($payload),
        ];

        $wpdb->insert($wpdb->prefix . 'd1lm_debug', [
            'created_at'      => current_time('mysql', true), // UTC
            'topic'           => mb_substr($topic, 0, 255),
            'contains_node'   => $analysis['matched'] ? 1 : 0,
            'payload_preview' => mb_substr(
                wp_json_encode($view, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE),
                0, 4000
            ),
            'raw_payload'     => $payload,
        ]);

        // Debug klein halten (neueste 200).
        $wpdb->query(
            "DELETE FROM {$wpdb->prefix}d1lm_debug WHERE id NOT IN (
                SELECT id FROM (SELECT id FROM {$wpdb->prefix}d1lm_debug ORDER BY id DESC LIMIT 200) AS keep_rows
            )"
        );
    }

    private static function prune_packets(int $retention): void {
        if ($retention <= 0) return;
        global $wpdb;
        $wpdb->query($wpdb->prepare(
            "DELETE FROM {$wpdb->prefix}d1lm_packets WHERE id NOT IN (
                SELECT id FROM (SELECT id FROM {$wpdb->prefix}d1lm_packets ORDER BY id DESC LIMIT %d) AS keep_rows
            )",
            $retention
        ));
    }

    private static function pretty_payload(string $payload): string {
        $json = json_decode($payload, true);
        if (is_array($json)) {
            return wp_json_encode($json, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        }
        return mb_substr($payload, 0, 1000);
    }

    /**
     * Formatiert Meshtastic-Telemetrie (device_metrics / environment_metrics,
     * im JSON-Bridge flach unter payload). Bekannte Werte mit Einheit zuerst,
     * alle übrigen skalaren Werte werden generisch angehängt – nichts geht verloren.
     */
    private static function format_telemetry(array $p): string {
        $map = [
            'battery_level'       => ['Akku', ' %'],
            'voltage'             => ['Spannung', ' V'],
            'channel_utilization' => ['ChUtil', ' %'],
            'air_util_tx'         => ['AirTx', ' %'],
            'uptime_seconds'      => ['Uptime', ' s'],
            'temperature'         => ['Temp', ' °C'],
            'relative_humidity'   => ['Feuchte', ' %'],
            'barometric_pressure' => ['Druck', ' hPa'],
            'gas_resistance'      => ['Gas', ' MΩ'],
            'iaq'                 => ['IAQ', ''],
            'lux'                 => ['Lux', ' lx'],
            'white_lux'           => ['WeißLux', ' lx'],
            'uv_lux'              => ['UV', ' lx'],
            'current'             => ['Strom', ' mA'],
            'distance'            => ['Distanz', ' mm'],
            'wind_speed'          => ['Wind', ' m/s'],
            'wind_direction'      => ['Windr.', ' °'],
        ];

        $parts = [];
        $used  = [];
        foreach ($map as $key => [$label, $unit]) {
            if (isset($p[$key]) && is_scalar($p[$key])) {
                $val = is_float($p[$key]) ? rtrim(rtrim(sprintf('%.2f', $p[$key]), '0'), '.') : (string)$p[$key];
                $parts[] = $label . ' ' . $val . $unit;
                $used[$key] = true;
            }
        }
        // Unbekannte, aber vorhandene Messwerte nicht verschlucken.
        foreach ($p as $k => $v) {
            if (!isset($used[$k]) && is_scalar($v) && $v !== '' && !is_bool($v)) {
                $parts[] = $k . ' ' . $v;
            }
        }

        return $parts ? implode(' · ', $parts) : wp_json_encode($p, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    }

    // ---------------------------------------------------------------------
    // Payload-Parser (Typ + lesbarer Text)
    // ---------------------------------------------------------------------

    private static function parse(?array $json, string $payload): array {
        $out = ['type'=>null,'from'=>null,'to'=>null,'text'=>null,'rssi'=>null,'snr'=>null];

        if (!is_array($json)) {
            $out['type'] = 'raw';
            $out['text'] = mb_substr($payload, 0, 500);
            return $out;
        }

        // from/to als !hex normalisieren (Anzeige).
        $out['from'] = isset($json['from']) ? self::fmt(self::id_value((string)$json['from'], false)) : null;
        $out['to']   = isset($json['to'])   ? self::fmt(self::id_value((string)$json['to'], false))   : null;

        $out['rssi'] = isset($json['rxRssi']) ? (float)$json['rxRssi'] : (isset($json['rssi']) ? (float)$json['rssi'] : null);
        $out['snr']  = isset($json['rxSnr'])  ? (float)$json['rxSnr']  : (isset($json['snr'])  ? (float)$json['snr']  : null);

        $type        = (string)($json['type'] ?? $json['portnum'] ?? '');
        $payloadData = $json['payload'] ?? null;
        $decoded     = $json['decoded'] ?? null;

        if (is_array($decoded)) {
            $type = (string)($decoded['portnum'] ?? $decoded['type'] ?? $type);
            if ($payloadData === null && array_key_exists('payload', $decoded)) {
                $payloadData = $decoded['payload'];
            }
        }

        $type = strtolower(trim($type));
        if ($type === '' || $type === 'json') {
            if (is_array($payloadData)) {
                if (array_key_exists('text', $payloadData)) {
                    $type = 'text';
                } elseif (isset($payloadData['latitude_i']) || isset($payloadData['longitude_i']) || isset($payloadData['latitude']) || isset($payloadData['longitude'])) {
                    $type = 'position';
                } elseif (isset($payloadData['battery_level']) || isset($payloadData['voltage']) || isset($payloadData['channel_utilization']) || isset($payloadData['air_util_tx'])
                    || isset($payloadData['temperature']) || isset($payloadData['relative_humidity']) || isset($payloadData['barometric_pressure'])) {
                    $type = 'telemetry';
                } elseif (isset($payloadData['longname']) || isset($payloadData['shortname']) || isset($payloadData['hardware'])) {
                    $type = 'nodeinfo';
                } elseif (isset($payloadData['neighbors']) || isset($payloadData['neighbors_count'])) {
                    $type = 'neighborinfo';
                } else {
                    $type = 'json';
                }
            } elseif (isset($json['text'])) {
                $type = 'text';
            } else {
                $type = 'json';
            }
        }

        $out['type'] = $type;

        if ($type === 'text') {
            if (is_array($payloadData) && array_key_exists('text', $payloadData)) {
                $out['text'] = is_scalar($payloadData['text']) ? (string)$payloadData['text'] : wp_json_encode($payloadData['text']);
            } elseif (array_key_exists('text', $json)) {
                $out['text'] = is_scalar($json['text']) ? (string)$json['text'] : wp_json_encode($json['text']);
            } elseif (is_array($decoded) && array_key_exists('text', $decoded)) {
                $out['text'] = is_scalar($decoded['text']) ? (string)$decoded['text'] : wp_json_encode($decoded['text']);
            } else {
                $out['text'] = '';
            }
            return $out;
        }

        if ($type === 'position' && is_array($payloadData)) {
            $lat = $payloadData['latitude'] ?? null;
            $lon = $payloadData['longitude'] ?? null;
            if ($lat === null && isset($payloadData['latitude_i']))  $lat = ((float)$payloadData['latitude_i']) / 10000000;
            if ($lon === null && isset($payloadData['longitude_i'])) $lon = ((float)$payloadData['longitude_i']) / 10000000;
            $parts = [];
            if ($lat !== null) $parts[] = 'Lat ' . rtrim(rtrim(sprintf('%.6F', (float)$lat), '0'), '.');
            if ($lon !== null) $parts[] = 'Lon ' . rtrim(rtrim(sprintf('%.6F', (float)$lon), '0'), '.');
            if (isset($payloadData['altitude'])) $parts[] = 'Alt ' . $payloadData['altitude'] . ' m';
            $out['text'] = $parts ? implode(' · ', $parts) : wp_json_encode($payloadData);
            return $out;
        }

        if ($type === 'telemetry' && is_array($payloadData)) {
            $out['text'] = self::format_telemetry($payloadData);
            return $out;
        }

        if ($type === 'nodeinfo' && is_array($payloadData)) {
            $name = $payloadData['longname'] ?? $payloadData['shortname'] ?? $payloadData['id'] ?? null;
            $hw   = $payloadData['hardware'] ?? null;
            $role = $payloadData['role'] ?? null;
            $parts = [];
            if ($name !== null) $parts[] = (string)$name;
            if ($hw !== null && $hw !== '')   $parts[] = self::hardware_label($hw);
            if ($role !== null && $role !== '') $parts[] = self::role_label($role);
            $out['text'] = $parts ? implode(' · ', $parts) : wp_json_encode($payloadData);
            return $out;
        }

        if ($type === 'neighborinfo' && is_array($payloadData)) {
            $neighbors = is_array($payloadData['neighbors'] ?? null) ? $payloadData['neighbors'] : [];
            $cnt = $payloadData['neighbors_count'] ?? count($neighbors);
            $out['text'] = 'Nachbarschaftsdaten · ' . (string)$cnt . ' ' . ((int)$cnt === 1 ? 'Nachbar' : 'Nachbarn');
            return $out;
        }

        if (is_string($payloadData)) {
            $out['text'] = $payloadData;
        } elseif (is_array($payloadData)) {
            $out['text'] = wp_json_encode($payloadData, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        } elseif (isset($json['message']) && is_scalar($json['message'])) {
            $out['text'] = (string)$json['message'];
        } else {
            $out['text'] = mb_substr($payload, 0, 500);
        }

        return $out;
    }
}
