<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

final class Admin {
    public static function boot(): void {
        add_action('admin_menu', [self::class, 'menu']);
    }

    public static function menu(): void {
        add_options_page('DO1GMT LoRa Monitor', 'DO1GMT LoRa Monitor', 'manage_options', 'd1lm', [self::class, 'page']);
    }

    public static function page(): void {
        if (!current_user_can('manage_options')) return;
        $notice = '';

        if ($_SERVER['REQUEST_METHOD'] === 'POST' && check_admin_referer('d1lm_save')) {
            if (isset($_POST['restore_defaults'])) {
                // Passwort erhalten, Rest auf Defaults.
                $cur = Plugin::options();
                $def = Plugin::defaults();
                $def['password'] = $cur['password'];
                update_option(Plugin::option_key(), $def, false);
                Cron::reschedule();
                $notice = 'Defaults wiederhergestellt.';
            } elseif (isset($_POST['save'])) {
                Plugin::update_options(wp_unslash($_POST['d1lm'] ?? []));
                $notice = 'Gespeichert.';
            } elseif (isset($_POST['clear_debug'])) {
                global $wpdb;
                $wpdb->query("TRUNCATE TABLE {$wpdb->prefix}d1lm_debug");
                $notice = 'Debug-Rohdaten geleert.';
            } elseif (isset($_POST['test'])) {
                Plugin::update_options(wp_unslash($_POST['d1lm'] ?? []));
                $r = Importer::run(true, 'admin');
                $notice = 'MQTT-Test: ' . ($r['ok'] ? 'OK, ' : 'FEHLER, ') . $r['message'];
            }
        }

        $o = Plugin::options();
        ?>
        <div class="wrap">
            <h1>DO1GMT LoRa Monitor</h1>
            <?php if ($notice): ?><div class="notice notice-info"><p><strong><?php echo esc_html($notice); ?></strong></p></div><?php endif; ?>
            <p>Core-registriertes Plugin. Namespace: <code>Do1Gmt\LoraMonitor</code> Version <code><?php echo esc_html(D1LM_VERSION); ?></code> Node-Filter: <code><?php echo esc_html($o['node_id']); ?></code></p>

            <h2>Diagnose</h2>
            <table class="widefat striped" style="max-width:760px">
                <tr><td>PHP-Version</td><td><?php echo esc_html(PHP_VERSION); ?></td></tr>
                <tr><td>OpenSSL Extension</td><td><?php echo extension_loaded('openssl') ? '<span style="color:green">OK</span>' : '<span style="color:red">fehlt</span>'; ?></td></tr>
                <tr><td>Sockets/Streams</td><td><?php echo function_exists('stream_socket_client') ? '<span style="color:green">stream_socket_client OK</span>' : '<span style="color:red">fehlt</span>'; ?></td></tr>
                <tr><td>allow_url_fopen</td><td><?php echo esc_html(ini_get('allow_url_fopen') ? 'aktiv' : 'aus'); ?></td></tr>
                <tr><td>WP-Cron</td><td><?php echo self::cron_status_html(); ?></td></tr>
                <tr><td>Hesperos DX (direkt)</td><td><?php
                    $pl = Rest::last();
                    echo $pl ? esc_html(sprintf('letzte Lieferung %s UTC von %s: %d Pakete, %d gespeichert',
                        gmdate('Y-m-d H:i', (int)$pl['t']), $pl['source'], (int)$pl['n'], (int)$pl['saved']))
                             : 'noch keine Lieferung – in Hesperos DX unter Gehört → MeshCore → „An die Webseite senden“ einschalten';
                ?></td></tr>
            </table>

            <form method="post">
                <?php wp_nonce_field('d1lm_save'); ?>
                <table class="form-table" role="presentation">
                    <tr><th><label>Node-IDs</label></th><td>
                        <textarea class="large-text code" rows="3" name="d1lm[node_id]" placeholder="!15cccafc&#10;!a0a85988&#10;..."><?php echo esc_textarea((string)($o['node_id'] ?? '')); ?></textarea>
                        <p class="description">Eine oder mehrere Nodes – je Zeile oder mit Komma getrennt (z. B. <code>!15cccafc, !a0a85988</code>). Hex oder Dezimal.</p>
                    </td></tr>
                    <?php self::field('MQTT Host', 'host', $o); self::field('MQTT Port', 'port', $o, 'number'); ?>
                    <tr><th>TLS aktiv</th><td><label><input type="checkbox" name="d1lm[tls]" value="1" <?php checked($o['tls']); ?>> TLS/SSL benutzen</label></td></tr>
                    <?php self::field('MQTT Benutzer', 'username', $o); self::password_field($o); ?>
                    <tr><th><label>Topic(s)</label></th><td>
                        <textarea class="large-text code" rows="3" name="d1lm[topic]" placeholder="msh/EU_868/2/json/+/!15cccafc&#10;msh/EU_868/2/json/+/!360feb8f"><?php echo esc_textarea((string)($o['topic'] ?? '')); ?></textarea>
                        <p class="description">Ein Topic pro Zeile. Für mehrere Gateway-Nodes je ein enges Topic (<code>…/+/!nodeid</code>) – oder breit <code>msh/EU_868/2/json/#</code> und über den Match-Modus filtern.</p>
                    </td></tr>

                    <tr><th><label>Match-Modus</label></th><td>
                        <select name="d1lm[match_mode]">
                            <option value="gateway" <?php selected($o['match_mode'], 'gateway'); ?>>Absender ODER Gateway (alles, was der Node sieht/sendet)</option>
                            <option value="gateway_only" <?php selected($o['match_mode'], 'gateway_only'); ?>>Nur Gateway (nur über den Node weitergeleitete Pakete)</option>
                            <option value="self" <?php selected($o['match_mode'], 'self'); ?>>Nur Absender (nur eigene Sendungen des Nodes)</option>
                        </select>
                        <p class="description">Bestimmt, welche Pakete als „zum Node gehörig" gespeichert werden.</p>
                    </td></tr>

                    <?php
                    self::field('Refresh-Cache Sekunden', 'cache_seconds', $o, 'number');
                    self::field('Cron-Intervall Sekunden', 'cron_seconds', $o, 'number');
                    self::field('Live-Aktualisierung Sekunden (0 = aus)', 'live_seconds', $o, 'number');
                    self::field('MQTT Lesezeit Sekunden', 'read_seconds', $o, 'number');
                    self::field('Max. Pakete je Abruf', 'max_packets', $o, 'number');
                    self::field('Aufbewahrung Pakete (0 = unbegrenzt)', 'retention_packets', $o, 'number');
                    ?>

                    <tr><th>Frontend-Autofetch</th><td><label><input type="checkbox" name="d1lm[frontend_autofetch]" value="1" <?php checked($o['frontend_autofetch']); ?>> Beim Seitenaufruf einen nicht-blockierenden Abruf anstoßen (falls Cache abgelaufen)</label></td></tr>
                    <tr><th>JSON-Pakete speichern</th><td><label><input type="checkbox" name="d1lm[skip_json]" value="1" <?php checked($o['skip_json']); ?>> JSON-/unbekannte Pakete <strong>nicht</strong> speichern (spart Aufbewahrung für typisierte Pakete)</label></td></tr>
                    <tr><th>Debugger aktiv</th><td><label><input type="checkbox" name="d1lm[debug_enabled]" value="1" <?php checked($o['debug_enabled']); ?>> MQTT-Rohdaten und Match-Analyse speichern</label></td></tr>
                    <?php self::field('Debug Pakete je Abruf', 'debug_max_rows', $o, 'number'); ?>
                    <tr><th>Deinstallation</th><td><label><input type="checkbox" name="d1lm[delete_data_on_uninstall]" value="1" <?php checked($o['delete_data_on_uninstall']); ?>> Beim Löschen des Plugins Tabellen und Optionen entfernen</label></td></tr>
                </table>
                <p>
                    <button class="button button-primary" name="save" value="1">Speichern</button>
                    <button class="button" name="restore_defaults" value="1">Defaults wiederherstellen</button>
                    <button class="button" name="test" value="1">MQTT jetzt testen</button>
                    <button class="button" name="clear_debug" value="1">Debug leeren</button>
                </p>
            </form>

            <?php self::logs(); self::debug(); self::packets(); ?>

            <h2>Shortcodes</h2>
            <p><code>[do1gmt_lora_monitor]</code> <code>[do1gmt_lora_messages]</code> <code>[do1gmt_lora_stats]</code> <code>[do1gmt_lora_node]</code></p>
        </div>
        <?php
    }

    private static function field(string $label, string $key, array $o, string $type = 'text'): void {
        printf(
            '<tr><th><label>%s</label></th><td><input class="regular-text" type="%s" name="d1lm[%s]" value="%s"></td></tr>',
            esc_html($label), esc_attr($type), esc_attr($key), esc_attr((string)($o[$key] ?? ''))
        );
    }

    private static function password_field(array $o): void {
        // Bewusst KEIN value: Passwort steht nie im HTML. Leer lassen = unverändert.
        printf(
            '<tr><th><label>%s</label></th><td><input class="regular-text" type="password" name="d1lm[password]" value="" autocomplete="new-password" placeholder="%s"></td></tr>',
            esc_html('MQTT Passwort'),
            esc_attr($o['password'] !== '' ? '•••••••• (gesetzt – leer lassen = unverändert)' : 'nicht gesetzt')
        );
    }

    private static function cron_status_html(): string {
        $disabled = (defined('DISABLE_WP_CRON') && DISABLE_WP_CRON);
        $next = wp_next_scheduled(Cron::HOOK);
        $parts = [];
        if ($disabled) {
            $parts[] = '<span style="color:#a00">DISABLE_WP_CRON aktiv – Abruf braucht einen System-Cron auf wp-cron.php</span>';
        } else {
            $parts[] = '<span style="color:green">aktiv</span>';
        }
        if ($next) {
            $parts[] = 'nächster Lauf: ' . esc_html(wp_date('Y-m-d H:i:s', $next));
        } else {
            $parts[] = '<span style="color:#a00">kein Job geplant</span>';
        }
        return implode(' · ', $parts);
    }

    private static function logs(): void {
        global $wpdb;
        $rows = $wpdb->get_results("SELECT * FROM {$wpdb->prefix}d1lm_logs ORDER BY id DESC LIMIT 8");
        echo '<h2>Letzte Logs</h2><table class="widefat striped"><thead><tr><th>Zeit (UTC)</th><th>Level</th><th>Meldung</th></tr></thead><tbody>';
        foreach ($rows as $r) echo '<tr><td>' . esc_html($r->created_at) . '</td><td>' . esc_html($r->level) . '</td><td>' . esc_html($r->message) . '</td></tr>';
        if (!$rows) echo '<tr><td colspan="3">Noch keine Logs.</td></tr>';
        echo '</tbody></table>';
    }

    private static function debug(): void {
        $o = Plugin::options();
        global $wpdb;

        echo '<h2>MQTT Debugger</h2>';
        echo '<p>Status: ' . (!empty($o['debug_enabled']) ? '<strong style="color:green">aktiv</strong>' : '<strong>aus</strong>') . ' · Node-Filter: <code>' . esc_html($o['node_id']) . '</code> · Modus: <code>' . esc_html($o['match_mode']) . '</code></p>';
        if (empty($o['debug_enabled'])) {
            echo '<p>Debugger ist ausgeschaltet. Es werden keine neuen Rohpakete gespeichert.</p>';
            return;
        }

        $limit = max(1, min(200, (int)($o['debug_max_rows'] ?? 25)));
        $rows = $wpdb->get_results($wpdb->prepare("SELECT * FROM {$wpdb->prefix}d1lm_debug ORDER BY id DESC LIMIT %d", $limit));
        echo '<p>Letzte MQTT-Rohpakete inkl. Match-Analyse. „Node?" wird nur grün, wenn from/gateway tatsächlich der konfigurierten Node entspricht.</p>';
        echo '<table class="widefat striped"><thead><tr><th>Zeit (UTC)</th><th>Node?</th><th>Topic</th><th>Analyse / Payload</th></tr></thead><tbody>';
        foreach ($rows as $r) {
            echo '<tr>';
            echo '<td>' . esc_html($r->created_at) . '</td>';
            echo '<td>' . ($r->contains_node ? '<strong style="color:green">ja</strong>' : '<strong style="color:#a00">nein</strong>') . '</td>';
            echo '<td><code>' . esc_html($r->topic) . '</code></td>';
            echo '<td><textarea readonly style="width:100%;height:150px;font-family:monospace">' . esc_textarea($r->payload_preview) . '</textarea></td>';
            echo '</tr>';
        }
        if (!$rows) echo '<tr><td colspan="4">Noch keine Debug-Daten. Erst „MQTT jetzt testen" drücken.</td></tr>';
        echo '</tbody></table>';
    }

    private static function packets(): void {
        global $wpdb;
        $rows = $wpdb->get_results("SELECT * FROM {$wpdb->prefix}d1lm_packets ORDER BY id DESC LIMIT 10");
        echo '<h2>Letzte Pakete</h2><table class="widefat striped"><thead><tr><th>Zeit (UTC)</th><th>Topic</th><th>Typ</th><th>Von</th><th>Quelle</th><th>Text</th><th>RSSI</th><th>SNR</th></tr></thead><tbody>';
        foreach ($rows as $r) {
            echo '<tr><td>' . esc_html($r->received_at) . '</td><td>' . esc_html($r->topic) . '</td><td>' . esc_html($r->packet_type) . '</td><td>' . esc_html($r->from_id) . '</td><td>' . esc_html($r->match_role) . '</td><td>' . esc_html(mb_substr((string)$r->text_content, 0, 120)) . '</td><td>' . esc_html($r->rssi) . '</td><td>' . esc_html($r->snr) . '</td></tr>';
        }
        if (!$rows) echo '<tr><td colspan="8">Noch keine Pakete gespeichert.</td></tr>';
        echo '</tbody></table>';
    }
}
