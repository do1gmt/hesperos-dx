<?php
/**
 * Plugin Name:       Hesperos DX Baken
 * Description:       Empfängt die Bakenmessungen von Hesperos DX (NCDXF/IARU-Baken und eigener Bakenpool) und zeigt sie als Monatsmatrix – Antippen einer Bake öffnet Stundenprofil, Tagesmittel und wann zuletzt gehört; PI4-Baken mit „PI4 ✓“, wenn das Rufzeichen erkannt wurde. Kurzcode: [hesperos_baken]
 * Version:           1.8.0
 * Plugin URI:        https://github.com/do1gmt/hesperos-dx
 * Requires at least: 5.6
 * Requires PHP:      7.4
 * Author:            Hesperos DX
 * Author URI:        https://github.com/do1gmt/hesperos-dx
 * License:           GPL-3.0-or-later
 * Text Domain:       hsp-bcn
 *
 * Anpassen ohne das Plugin zu ändern:
 *  - Einstellungen → Baken: welche Tabellen, Stundenprofil und Tagesmittel in den Details, Plugin-CSS aus, eigenes CSS.
 *  - Kurzcode-Angaben: baken="alle|ncdxf|pool", monat="2026-12", station="DO1GMT".
 *  - Vorlage: templates/baken.php ins Theme kopieren nach  <theme>/hesperosdx-baken/baken.php  und dort ändern.
 *  - CSS-Variablen (--hsp-bcn-…) im Theme überschreiben, z. B.  .hsp-bcn { --hsp-bcn-4: #0a7d2c; }
 *  - Filter: hsp_bcn_data (Monatsdaten vor der Ausgabe).
 *  - Mehrere Pis: jeder schickt mit seinem Stationsnamen; Kurzcode-Angabe station="…" wählt einen aus.
 *  - Zwischenspeicher (1.2.1): Seiten mit dem Kurzcode werden nicht zwischengespeichert (DONOTCACHEPAGE, LiteSpeed,
 *    Kopfzeilen) und nach jeder Lieferung geleert (WP-Optimize, WP Super Cache, W3 Total Cache, WP Rocket,
 *    WP Fastest Cache, SiteGround, LiteSpeed, Cache Enabler, Hummingbird); andere Caches über die Aktion hsp_bcn_purge.
 *
 *  - PI4 (1.3.0): hinter PI4-Baken „PI4 ✓“ (Rufzeichen im Monat erkannt) oder grau „PI4“; Details und CSV mit den PI4-Minuten.
 *  - PI4-Zustand (1.4.0): ⚠ hinter einer Bake, die in PI4 einen Zustand gemeldet hat (GPS-Fehler, VCO nicht eingerastet …).
 *
 * Datenschutz: der Pi schickt Rufzeichen, Ort, Locator und Frequenz der Baken, die Messwerte und den Stationsnamen –
 * keine Entfernung oder Richtung zu den Baken (daraus ließe sich der Standort zurückrechnen). Die ungefähre Entfernung (1.8.0)
 * rechnet das Plugin selbst aus dem Locator, den der Pi nur schickt, wenn er dort für die Webseite freigegeben ist.
 */

if (!defined('ABSPATH')) {
    exit;
}
if (defined('HSP_BCN_VERSION')) {
    return;
}
define('HSP_BCN_VERSION', '1.8.0');
define('HSP_BCN_DIR', plugin_dir_path(__FILE__));
define('HSP_BCN_URL', plugin_dir_url(__FILE__));
define('HSP_BCN_NS', 'hsp-bcn/v1');
define('HSP_BCN_HOME', 'https://github.com/do1gmt/hesperos-dx');

require_once HSP_BCN_DIR . 'includes/baken-plugin.php';
