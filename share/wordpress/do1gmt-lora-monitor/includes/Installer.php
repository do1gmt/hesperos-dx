<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

final class Installer {
    public static function activate(): void {
        self::create_tables();
        if (!get_option(Plugin::option_key())) {
            update_option(Plugin::option_key(), Plugin::defaults(), false);
        }
        update_option('d1lm_version', D1LM_VERSION, false);
        Plugin::update_options(Plugin::options());
        Cron::schedule();
    }

    public static function deactivate(): void {
        Cron::unschedule();
    }

    public static function maybe_upgrade(): void {
        if (get_option('d1lm_version') !== D1LM_VERSION) {
            self::create_tables();
            $opts = Plugin::options();
            update_option(Plugin::option_key(), $opts, false);
            Plugin::update_options($opts);
            update_option('d1lm_version', D1LM_VERSION, false);
        }
        // Cron-Hook sicherstellen, falls der Job fehlt (z. B. nach DB-Restore).
        Cron::ensure_scheduled();
    }

    private static function create_tables(): void {
        global $wpdb;
        require_once ABSPATH . 'wp-admin/includes/upgrade.php';
        $charset = $wpdb->get_charset_collate();

        // dbDelta ergänzt bei bestehenden Tabellen fehlende Spalten additiv.
        // gateway_id + match_role kamen mit 0.7.0 dazu.
        dbDelta("CREATE TABLE {$wpdb->prefix}d1lm_packets (
            id bigint unsigned NOT NULL AUTO_INCREMENT,
            received_at datetime NOT NULL,
            topic varchar(255) NOT NULL,
            node_id varchar(32) NULL,
            gateway_id varchar(64) NULL,
            match_role varchar(16) NULL,
            packet_type varchar(80) NULL,
            from_id varchar(64) NULL,
            to_id varchar(64) NULL,
            text_content text NULL,
            rssi float NULL,
            snr float NULL,
            raw_payload longtext NOT NULL,
            raw_json longtext NULL,
            PRIMARY KEY (id),
            KEY received_at (received_at),
            KEY node_id (node_id),
            KEY gateway_id (gateway_id),
            KEY packet_type (packet_type)
        ) $charset;");

        dbDelta("CREATE TABLE {$wpdb->prefix}d1lm_debug (
            id bigint unsigned NOT NULL AUTO_INCREMENT,
            created_at datetime NOT NULL,
            topic varchar(255) NOT NULL,
            contains_node tinyint(1) NOT NULL DEFAULT 0,
            payload_preview text NULL,
            raw_payload longtext NOT NULL,
            PRIMARY KEY (id),
            KEY created_at (created_at),
            KEY contains_node (contains_node)
        ) $charset;");

        dbDelta("CREATE TABLE {$wpdb->prefix}d1lm_logs (
            id bigint unsigned NOT NULL AUTO_INCREMENT,
            created_at datetime NOT NULL,
            level varchar(20) NOT NULL,
            message text NOT NULL,
            PRIMARY KEY (id),
            KEY created_at (created_at)
        ) $charset;");

        dbDelta("CREATE TABLE {$wpdb->prefix}d1lm_nodes (
            node_id varchar(32) NOT NULL,
            num_id bigint unsigned NULL,
            long_name varchar(191) NULL,
            short_name varchar(48) NULL,
            hardware varchar(64) NULL,
            role varchar(48) NULL,
            last_seen datetime NULL,
            updated_at datetime NULL,
            PRIMARY KEY (node_id),
            KEY last_seen (last_seen)
        ) $charset;");
    }
}
