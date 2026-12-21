<?php
// Wird von WordPress beim Löschen des Plugins ausgeführt.
defined('WP_UNINSTALL_PLUGIN') || exit;

$opts = get_option('d1lm_options', []);
$delete = is_array($opts) && !empty($opts['delete_data_on_uninstall']);

// Geplanten Cron-Job in jedem Fall entfernen.
$ts = wp_next_scheduled('d1lm_cron_import');
while ($ts) {
    wp_unschedule_event($ts, 'd1lm_cron_import');
    $ts = wp_next_scheduled('d1lm_cron_import');
}

if (!$delete) {
    return; // Daten bewusst behalten.
}

global $wpdb;
foreach (['d1lm_packets', 'd1lm_debug', 'd1lm_logs', 'd1lm_nodes'] as $t) {
    $wpdb->query("DROP TABLE IF EXISTS {$wpdb->prefix}{$t}");
}

delete_option('d1lm_options');
delete_option('d1lm_version');
delete_transient('d1lm_last_import');
delete_transient('d1lm_import_lock');
