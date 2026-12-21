<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

final class Plugin {
    private static ?Plugin $instance = null;

    public static function instance(): Plugin {
        if (!self::$instance) self::$instance = new Plugin();
        return self::$instance;
    }

    public function boot(): void {
        Cron::boot();
        Installer::maybe_upgrade();
        Admin::boot();
        Frontend::boot();
        Rest::boot();
    }

    public static function defaults(): array {
        return [
            'node_id'        => '!15cccafc',
            'host'           => 'mqtt.meshtastic.org',
            'port'           => 8883,
            'tls'            => 1,
            'username'       => 'meshdev',
            'password'       => 'large4cats',
            'topic'          => 'msh/EU_868/2/json/#',
            'match_mode'     => 'gateway',   // 'gateway' = Absender ODER Gateway, 'self' = nur Absender
            'cache_seconds'  => 60,
            'cron_seconds'   => 60,          // Intervall des Hintergrund-Abrufs
            'read_seconds'   => 5,
            'max_packets'    => 50,
            'retention_packets' => 1000,     // max. gespeicherte Pakete (0 = unbegrenzt)
            'frontend_autofetch' => 0,       // nicht-blockierender Trigger im Frontend
            'live_seconds'   => 30,          // Frontend-Auto-Refresh per AJAX (0 = aus)
            'debug_enabled'  => 1,
            'skip_json'      => 0,           // JSON-/unbekannte Pakete nicht speichern
            'debug_max_rows' => 25,
            'delete_data_on_uninstall' => 0, // Tabellen/Optionen bei Deinstallation entfernen
        ];
    }

    /**
     * Geheime Befehle des Hesperos-Antwortbots (0.10.3, wie meshbot.OWNER_COMMANDS in Hesperos DX). Sie wirken nur als
     * Direktnachricht; in einem öffentlichen Kanal getippt, landeten sie hier auf der Seite. Solche Textpakete werden
     * nicht gespeichert und bereits gespeicherte nicht angezeigt.
     */
    public const SECRET_CMDS = ['mesh', 'tstmsg', 'smah', 'smar', 'nolimit', 'cmds', 'net', 'sys', 'log', 'hinw', 'logtg',
                                'diag', 'scan', 'live', 'wache', 'stop', 'pause', 'reboot', 'ja'];

    /** Text ist ein geheimer Befehl: „!mesh“, „!Mesh rep“, „DO1GMT: !sys“ (Absender vorn, wie im Kanal). */
    public static function is_secret_text(?string $text): bool {
        $t = trim((string)$text);
        return $t !== '' && (bool)preg_match('/^(?:[^:]{1,40}: )?!(?:' . implode('|', self::SECRET_CMDS) . ')(?:\s|$)/iu', $t);
    }

    /** Dasselbe als Bedingung für die Abfragen der Seite (ohne Eingaben von außen – fester Text). */
    public static function secret_sql(): string {
        return " AND NOT (packet_type = 'text' AND LOWER(TRIM(COALESCE(text_content, ''))) REGEXP '^([^:]{1,40}: )?!("
            . implode('|', self::SECRET_CMDS) . ")( |$)')";
    }

    public static function option_key(): string { return 'd1lm_options'; }

    public static function options(): array {
        $saved = get_option(self::option_key(), []);
        if (!is_array($saved)) $saved = [];

        $defaults = self::defaults();

        // Core Config ist ab 0.6.0 die zentrale Quelle gemeinsamer Werte.
        // Sensible Werte (Passwort) bleiben rein lokal.
        if (class_exists('Do1Gmt\\Core\\Config')) {
            $defaults['node_id']      = (string) \Do1Gmt\Core\Config::get('lora.node_ids', \Do1Gmt\Core\Config::get('lora.node_id', $defaults['node_id']));
            $defaults['host']         = (string) \Do1Gmt\Core\Config::get('lora.mqtt_host', $defaults['host']);
            $defaults['port']         = (int) \Do1Gmt\Core\Config::get('lora.mqtt_port', $defaults['port']);
            $defaults['tls']          = \Do1Gmt\Core\Config::get('lora.mqtt_tls', (bool) $defaults['tls']) ? 1 : 0;
            $defaults['username']     = (string) \Do1Gmt\Core\Config::get('lora.mqtt_user', $defaults['username']);
            $defaults['topic']        = (string) \Do1Gmt\Core\Config::get('lora.mqtt_topics', \Do1Gmt\Core\Config::get('lora.mqtt_topic', $defaults['topic']));
            $defaults['read_seconds'] = (int) \Do1Gmt\Core\Config::get('lora.read_seconds', $defaults['read_seconds']);
            $defaults['max_packets']  = (int) \Do1Gmt\Core\Config::get('lora.max_packets', $defaults['max_packets']);
        }

        $out = array_merge($defaults, $saved);
        foreach ($defaults as $k => $v) {
            if (($out[$k] ?? null) === '' || ($out[$k] ?? null) === null) {
                if ($v !== '') $out[$k] = $v;
            }
        }
        return $out;
    }

    public static function update_options(array $input): void {
        $d = self::defaults();
        $current = get_option(self::option_key(), []);
        if (!is_array($current)) $current = [];

        $o = [];
        $o['node_id'] = sanitize_textarea_field($input['node_id'] ?? $d['node_id']);
        if ($o['node_id'] !== '' && $o['node_id'][0] !== '!') $o['node_id'] = '!' . $o['node_id'];
        $o['host'] = sanitize_text_field($input['host'] ?? $d['host']);
        $o['port'] = max(1, min(65535, (int)($input['port'] ?? $d['port'])));
        $o['tls'] = !empty($input['tls']) ? 1 : 0;
        $o['username'] = sanitize_text_field($input['username'] ?? $d['username']);

        // Passwort: leere Eingabe lässt den bestehenden Wert unverändert,
        // damit es nicht in jedem Save-Zyklus neu durch das HTML-Formular läuft.
        $submittedPw = (string)($input['password'] ?? '');
        if ($submittedPw !== '') {
            $o['password'] = $submittedPw;
        } else {
            $o['password'] = (string)($current['password'] ?? $d['password']);
        }

        $o['topic'] = sanitize_textarea_field($input['topic'] ?? $d['topic']);
        $o['match_mode'] = in_array(($input['match_mode'] ?? ''), ['gateway', 'gateway_only', 'self'], true)
            ? $input['match_mode']
            : ($current['match_mode'] ?? $d['match_mode']);
        $o['cache_seconds'] = max(0, (int)($input['cache_seconds'] ?? $d['cache_seconds']));
        $o['cron_seconds'] = max(30, min(3600, (int)($input['cron_seconds'] ?? $d['cron_seconds'])));
        $o['live_seconds'] = max(0, min(3600, (int)($input['live_seconds'] ?? $d['live_seconds'])));
        $o['read_seconds'] = max(1, min(25, (int)($input['read_seconds'] ?? $d['read_seconds'])));
        $o['max_packets'] = max(1, min(500, (int)($input['max_packets'] ?? $d['max_packets'])));
        $o['retention_packets'] = max(0, min(100000, (int)($input['retention_packets'] ?? $d['retention_packets'])));
        $o['frontend_autofetch'] = !empty($input['frontend_autofetch']) ? 1 : 0;
        $o['debug_enabled'] = !empty($input['debug_enabled']) ? 1 : 0;
        $o['skip_json'] = !empty($input['skip_json']) ? 1 : 0;
        $o['debug_max_rows'] = max(0, min(200, (int)($input['debug_max_rows'] ?? $d['debug_max_rows'])));
        $o['delete_data_on_uninstall'] = !empty($input['delete_data_on_uninstall']) ? 1 : 0;

        $changedInterval = ((int)($current['cron_seconds'] ?? 0) !== $o['cron_seconds']);

        update_option(self::option_key(), $o, false);

        if (class_exists('Do1Gmt\\Core\\Config')) {
            $ids = \Do1Gmt\LoraMonitor\Importer::node_list($o['node_id']);
            \Do1Gmt\Core\Config::set('lora.node_id', $ids[0] ?? $o['node_id']); // Primär-Node (Kompatibilität)
            \Do1Gmt\Core\Config::set('lora.node_ids', $o['node_id']);           // vollständige Liste
            \Do1Gmt\Core\Config::set('lora.mqtt_host', $o['host']);
            \Do1Gmt\Core\Config::set('lora.mqtt_port', $o['port']);
            \Do1Gmt\Core\Config::set('lora.mqtt_tls', (bool) $o['tls']);
            \Do1Gmt\Core\Config::set('lora.mqtt_user', $o['username']);
            $tops = \Do1Gmt\LoraMonitor\Importer::topic_list($o['topic']);
            \Do1Gmt\Core\Config::set('lora.mqtt_topic', $tops[0]); // Primär-Topic (Kompatibilität)
            \Do1Gmt\Core\Config::set('lora.mqtt_topics', $o['topic']); // vollständige Liste
            \Do1Gmt\Core\Config::set('lora.read_seconds', $o['read_seconds']);
            \Do1Gmt\Core\Config::set('lora.max_packets', $o['max_packets']);
        }

        // Cron-Intervall hat sich geändert -> neu planen.
        if ($changedInterval && class_exists(__NAMESPACE__ . '\\Cron')) {
            Cron::reschedule();
        }
    }

    public static function log(string $level, string $message, array $context = []): void {
        if (class_exists('Do1Gmt\\Core\\Logger')) {
            \Do1Gmt\Core\Logger::log($level, '[LoRa] ' . $message, $context);
        }

        global $wpdb;
        $table = $wpdb->prefix . 'd1lm_logs';
        $wpdb->insert($table, [
            'created_at' => current_time('mysql', true), // UTC
            'level'      => $level,
            'message'    => mb_substr($message, 0, 2000),
        ]);

        // Log-Tabelle begrenzen (neueste 500 behalten).
        $wpdb->query(
            "DELETE FROM {$table} WHERE id NOT IN (
                SELECT id FROM (SELECT id FROM {$table} ORDER BY id DESC LIMIT 500) AS keep_rows
            )"
        );
    }
}
