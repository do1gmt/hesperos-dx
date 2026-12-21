<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

/**
 * Direkte Lieferung von Hesperos DX (ab 0.10.0) – ohne MQTT-Server.
 *
 * Hesperos DX schickt, was seine MeshCore-Nodes (Companion, Room-Server, Repeater) senden und empfangen, einmal
 * pro Minute gebündelt hierher. Die Pakete haben dasselbe JSON-Format wie die Meshtastic-MQTT-Bridge (from, to,
 * type, payload, rxRssi, rxSnr) und gehen durch denselben Importer wie der MQTT-Abruf: Node-Filter, Match-Modus,
 * Node-Register, Debugger und Aufbewahrung gelten unverändert.
 *
 *   GET  /wp-json/do1gmt-lora/v1/ping    – Verbindung prüfen
 *   POST /wp-json/do1gmt-lora/v1/ingest  – {"source": "...", "packets": [{"topic", "payload", "time"}]}
 *
 * Anmeldung: WordPress-Anwendungspasswort (Basic Auth). Erlaubt sind: die eigene Fähigkeit „d1lm_ingest“, die
 * Rolle „SSTV-Melder“ der Hesperos-DX-SSTV-Galerie (Fähigkeit „hsp_sstv_send“ – derselbe Benutzer, mit dem
 * Hesperos DX schon Bilder liefert, ab 0.10.1) oder „publish_posts“. Höchstens 200 Pakete je Lieferung, je Paket
 * höchstens 8 KB.
 */
final class Rest {
    public const NS = 'do1gmt-lora/v1';
    public const MAX_PACKETS = 200;
    public const MAX_PAYLOAD = 8192;
    private const LAST = 'd1lm_push_last';

    public static function boot(): void {
        add_action('rest_api_init', [self::class, 'routes']);
    }

    public static function can(): bool {
        return current_user_can('d1lm_ingest') || current_user_can('hsp_sstv_send') || current_user_can('publish_posts');
    }

    public static function routes(): void {
        register_rest_route(self::NS, '/ping', [
            'methods'             => 'GET',
            'callback'            => fn() => ['ok' => true, 'plugin' => 'do1gmt-lora-monitor', 'version' => D1LM_VERSION],
            'permission_callback' => [self::class, 'can'],
        ]);
        register_rest_route(self::NS, '/ingest', [
            'methods'             => 'POST',
            'callback'            => [self::class, 'ingest'],
            'permission_callback' => [self::class, 'can'],
        ]);
    }

    public static function ingest(\WP_REST_Request $req) {
        $body = $req->get_json_params();
        $list = is_array($body) ? ($body['packets'] ?? null) : null;
        if (!is_array($list)) {
            return new \WP_Error('d1lm_bad', 'packets fehlt', ['status' => 400]);
        }
        if (count($list) > self::MAX_PACKETS) {
            return new \WP_Error('d1lm_bad', 'höchstens ' . self::MAX_PACKETS . ' Pakete je Lieferung', ['status' => 413]);
        }
        $messages = [];
        $skipped = 0;
        foreach ($list as $p) {
            $topic   = is_array($p) ? (string)($p['topic'] ?? '') : '';
            $payload = is_array($p) ? ($p['payload'] ?? null) : null;
            $json    = is_array($payload) ? wp_json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) : null;
            if ($topic === '' || strlen($topic) > 255 || !$json || strlen($json) > self::MAX_PAYLOAD) {
                $skipped++;
                continue;
            }
            $t = isset($p['time']) && is_numeric($p['time']) ? (int)$p['time'] : 0;
            // Empfangszeit übernehmen, wenn sie plausibel ist (nicht in der Zukunft, höchstens 2 Tage alt)
            $at = ($t > time() - 2 * 86400 && $t <= time() + 300) ? gmdate('Y-m-d H:i:s', $t) : null;
            $messages[] = ['topic' => $topic, 'payload' => $json, 'received_at' => $at];
        }
        [$saved, $debug] = $messages ? Importer::process($messages) : [0, 0];
        $source = mb_substr(sanitize_text_field((string)($body['source'] ?? 'Hesperos DX')), 0, 60);
        update_option(self::LAST, ['t' => time(), 'n' => count($messages), 'saved' => $saved, 'source' => $source], false);
        Plugin::log('info', sprintf('Lieferung von %s: %d Pakete, %d für Node gespeichert, %d übersprungen.',
            $source, count($messages), $saved, $skipped));
        return ['ok' => true, 'received' => count($messages), 'saved' => $saved, 'skipped' => $skipped];
    }

    /** Für die Diagnose im Backend. */
    public static function last(): ?array {
        $l = get_option(self::LAST);
        return is_array($l) ? $l : null;
    }
}
