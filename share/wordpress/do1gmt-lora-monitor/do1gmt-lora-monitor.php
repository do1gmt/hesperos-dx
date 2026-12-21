<?php
/**
 * Plugin Name: DO1GMT LoRa Monitor
 * Description: MQTT-Importer (WP-Cron) für den DO1GMT LoRa/Meshtastic-Node mit Frontend-Anzeige – dazu direkte Lieferung der MeshCore-Nodes von Hesperos DX (REST).
 * Version: 0.10.3
 * Author: DO1GMT
 * Requires PHP: 8.0
 */

defined('ABSPATH') || exit;

define('D1LM_VERSION', '0.10.3');
define('D1LM_FILE', __FILE__);
define('D1LM_DIR', plugin_dir_path(__FILE__));

require_once D1LM_DIR . 'includes/Plugin.php';
require_once D1LM_DIR . 'includes/Cron.php';
require_once D1LM_DIR . 'includes/Installer.php';
require_once D1LM_DIR . 'includes/MqttClient.php';
require_once D1LM_DIR . 'includes/Importer.php';
require_once D1LM_DIR . 'includes/Rest.php';
require_once D1LM_DIR . 'includes/Admin.php';
require_once D1LM_DIR . 'includes/Frontend.php';

// Cron-Intervall früh registrieren, damit wp_schedule_event() es immer kennt
// (auch im Aktivierungs-Request, vor plugins_loaded).
add_filter('cron_schedules', ['Do1Gmt\\LoraMonitor\\Cron', 'add_schedule']);

register_activation_hook(__FILE__, ['Do1Gmt\\LoraMonitor\\Installer', 'activate']);
register_deactivation_hook(__FILE__, ['Do1Gmt\\LoraMonitor\\Installer', 'deactivate']);

add_action('plugins_loaded', function () {
    if (class_exists('Do1Gmt\\Core\\Registry')) {
        \Do1Gmt\Core\Registry::register([
            'slug'       => 'lora-monitor',
            'name'       => 'DO1GMT LoRa Monitor',
            'version'    => D1LM_VERSION,
            'author'     => 'DO1GMT',
            'core'       => '>=0.1.3',
            'namespace'  => 'Do1Gmt\\LoraMonitor',
            'admin_menu' => true,
            'frontend'   => true,
            'rest'       => true,
            'shortcodes' => [
                'do1gmt_lora_monitor',
                'do1gmt_lora_messages',
                'do1gmt_lora_stats',
                'do1gmt_lora_node',
            ],
            'file'       => plugin_basename(__FILE__),
            'status'     => 'ok',
            'source'     => 'registered',
        ]);
    }

    Do1Gmt\LoraMonitor\Plugin::instance()->boot();
}, 20);
