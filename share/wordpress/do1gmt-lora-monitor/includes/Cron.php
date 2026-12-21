<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

/**
 * Hintergrund-Abruf per WP-Cron, damit das Frontend nie auf einen
 * blockierenden MQTT-Socket warten muss.
 */
final class Cron {
    public const HOOK     = 'd1lm_cron_import';
    public const SCHEDULE = 'd1lm_interval';

    public static function boot(): void {
        // Der cron_schedules-Filter wird top-level in der Hauptdatei registriert,
        // damit das Intervall schon vor jedem wp_schedule_event() bekannt ist
        // (auch bei Aktivierung). Hier nur noch der Event-Handler + Absicherung.
        add_action(self::HOOK, [self::class, 'run']);
        self::ensure_scheduled();
    }

    public static function add_schedule(array $schedules): array {
        $o = Plugin::options();
        $interval = max(30, (int)($o['cron_seconds'] ?? 60));
        $schedules[self::SCHEDULE] = [
            'interval' => $interval,
            'display'  => sprintf('DO1GMT LoRa (%d s)', $interval),
        ];
        return $schedules;
    }

    public static function schedule(): void {
        if (!wp_next_scheduled(self::HOOK)) {
            wp_schedule_event(time() + 60, self::SCHEDULE, self::HOOK);
        }
    }

    public static function ensure_scheduled(): void {
        self::schedule();
    }

    public static function unschedule(): void {
        $ts = wp_next_scheduled(self::HOOK);
        while ($ts) {
            wp_unschedule_event($ts, self::HOOK);
            $ts = wp_next_scheduled(self::HOOK);
        }
    }

    public static function reschedule(): void {
        self::unschedule();
        self::schedule();
    }

    public static function run(): void {
        Importer::run(true, 'cron');
    }
}
