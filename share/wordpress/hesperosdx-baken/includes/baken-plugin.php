<?php
/**
 * Hesperos DX Baken – Empfang (REST), Speicher (ein Eintrag je Station und Monat), Kurzcode, CSV, Einstellungen.
 */

if (!defined('ABSPATH')) {
    exit;
}

/* ------------------------------------------------------------------ Sprache, Einstellungen */

function hsp_bcn_en()
{
    $l = function_exists('determine_locale') ? determine_locale() : get_locale();
    return strpos((string) $l, 'de') !== 0;
}

/** Text in der Sprache der Seite (Deutsch, sonst Englisch). */
function hsp_bcn_t($de, $en)
{
    return hsp_bcn_en() ? $en : $de;
}

function hsp_bcn_defaults()
{
    return array('tables' => 'alle', 'h24' => 1, 'hours' => 1, 'days' => 1, 'css' => 1, 'custom_css' => '', 'station' => '');
}

function hsp_bcn_opts()
{
    $o = get_option('hsp_bcn_opts', array());
    return wp_parse_args(is_array($o) ? $o : array(), hsp_bcn_defaults());
}

/* ------------------------------------------------------------------ Rechte */

/** Wer Baken schicken darf: eigene Rolle „Baken-Melder“, die SSTV-Melder der Galerie (gleicher Zugang am Pi) und
 *  Administratoren. Wird beim Laden angelegt – auch wenn die Galerie erst später dazukommt. */
function hsp_bcn_roles()
{
    $want = '2';
    $sstv = get_role('hsp_sstv_melder');
    if (get_option('hsp_bcn_roles') === $want && (!$sstv || $sstv->has_cap('hsp_bcn_send'))) {
        return;
    }
    if (!get_role('hsp_bcn_melder')) {
        add_role('hsp_bcn_melder', 'Baken-Melder', array('read' => true, 'hsp_bcn_send' => true));
    }
    foreach (array('administrator', 'hsp_sstv_melder') as $r) {
        $role = get_role($r);
        if ($role) {
            $role->add_cap('hsp_bcn_send');
        }
    }
    update_option('hsp_bcn_roles', $want);
}
add_action('init', 'hsp_bcn_roles', 5);

function hsp_bcn_can_send()
{
    return current_user_can('hsp_bcn_send') || current_user_can('manage_options');
}

/* ------------------------------------------------------------------ Speicher: ein Eintrag je Station und Monat */

add_action('init', function () {
    register_post_type('hsp_bcn_month', array(
        'labels'       => array('name' => hsp_bcn_t('Baken-Monate', 'Beacon months'), 'singular_name' => hsp_bcn_t('Baken-Monat', 'Beacon month')),
        'public'       => false,
        'show_ui'      => true,
        'show_in_menu' => true,
        'menu_icon'    => 'dashicons-chart-area',
        'supports'     => array('title'),
        'capabilities' => array('create_posts' => 'do_not_allow'),
        'map_meta_cap' => true,
    ));
});

function hsp_bcn_station_key($s)
{
    $k = strtolower(preg_replace('/[^A-Za-z0-9]+/', '-', (string) $s));
    return trim($k, '-') ?: 'station';
}

/** Gespeicherten Monat finden: Post-ID oder 0. */
function hsp_bcn_find($station_key, $month)
{
    $ids = get_posts(array('post_type' => 'hsp_bcn_month', 'post_status' => 'any', 'fields' => 'ids', 'posts_per_page' => 1,
                           'meta_query' => array(array('key' => '_hsp_bcn_key', 'value' => $station_key . '|' . $month))));
    return $ids ? (int) $ids[0] : 0;
}

/** Alle gespeicherten Monate: [{id, station, station_key, month, updated}], neueste zuerst. */
function hsp_bcn_index()
{
    $out = array();
    $ids = get_posts(array('post_type' => 'hsp_bcn_month', 'post_status' => 'any', 'fields' => 'ids', 'posts_per_page' => 500));
    foreach ($ids as $id) {
        $out[] = array('id' => (int) $id, 'station' => (string) get_post_meta($id, '_hsp_bcn_station', true),
                       'station_key' => (string) get_post_meta($id, '_hsp_bcn_station_key', true),
                       'call' => (string) get_post_meta($id, '_hsp_bcn_call', true),
                       'month' => (string) get_post_meta($id, '_hsp_bcn_month', true),
                       'updated' => (int) get_post_meta($id, '_hsp_bcn_updated', true));
    }
    usort($out, function ($a, $b) {
        return strcmp($b['month'], $a['month']) ?: $b['updated'] - $a['updated'];
    });
    return $out;
}

/** Stationen mit Daten: Schlüssel → Name, neuester Monat, ältester Monat, Post-ID des neuesten Monats. */
function hsp_bcn_stations($idx = null)
{
    $idx = $idx === null ? hsp_bcn_index() : $idx;
    $out = array();
    foreach ($idx as $e) {
        $k = $e['station_key'];
        if (!isset($out[$k])) {
            $out[$k] = array('key' => $k, 'name' => $e['station'], 'id' => $e['id'], 'month' => $e['month'], 'first' => $e['month'], 'updated' => $e['updated']);
        } else {
            $out[$k]['first'] = min($out[$k]['first'], $e['month']);
            $out[$k]['updated'] = max($out[$k]['updated'], $e['updated']);
        }
    }
    return $out;
}

function hsp_bcn_load($id)
{
    $d = json_decode((string) get_post_meta($id, '_hsp_bcn_data', true), true);
    return is_array($d) ? $d : null;
}

/* ------------------------------------------------------------------ Angaben säubern */

function hsp_bcn_num($v, $nullable = true)
{
    if ($v === null || $v === '') {
        return $nullable ? null : 0;
    }
    return is_numeric($v) ? round(0 + $v, 1) : ($nullable ? null : 0);
}

function hsp_bcn_txt($v, $len = 60)
{
    return is_scalar($v) ? mb_substr(sanitize_text_field((string) $v), 0, $len) : '';
}

function hsp_bcn_band_ok($b)
{
    return is_string($b) && preg_match('/^\d{1,4}(c?m| MHz)$/', $b);
}

/** Steckbrief der Station (1.2.0): Name, Rufzeichen, Ortsbeschreibung, Locator (so genau, wie der Pi ihn schickt –
 *  dort einstellbar, Vorgabe: keiner), Empfänger, Bänder, letzte Messung, erster Tag mit Daten. */
function hsp_bcn_clean_station($st)
{
    $loc = isset($st['loc']) ? (string) $st['loc'] : '';
    $bands = array();
    foreach (array_slice(isset($st['bands']) && is_array($st['bands']) ? $st['bands'] : array(), 0, 24) as $b) {
        if (hsp_bcn_band_ok($b)) {
            $bands[] = $b;
        }
    }
    $rx = array_values(array_intersect(array('rtlsdr', 'pmsdr', 'trx'), isset($st['receivers']) && is_array($st['receivers']) ? $st['receivers'] : array()));
    $first = isset($st['first_day']) ? (string) $st['first_day'] : '';
    return array('call' => hsp_bcn_txt(isset($st['call']) ? $st['call'] : '', 16), 'name' => hsp_bcn_txt(isset($st['name']) ? $st['name'] : '', 60),
                 'site' => hsp_bcn_txt(isset($st['site']) ? $st['site'] : '', 80),
                 'loc' => preg_match('/^[A-Ra-r]{2}\d{2}([A-Xa-x]{2})?$/', $loc) ? strtoupper(substr($loc, 0, 2)) . substr($loc, 2, 2) . strtolower(substr($loc, 4)) : '',
                 'receivers' => $rx, 'bands' => $bands, 'last' => !empty($st['last']) ? absint($st['last']) : null,
                 'first_day' => preg_match('/^20\d\d-\d\d-\d\d$/', $first) ? $first : '');
}

/** PI4 einer Bake auf einem Band (1.3.0): Minuten mit PI4, davon Rufzeichen erkannt (Tonfolge gefunden), bester
 *  PI4-Wert in dB (2,5 kHz), wann zuletzt erkannt. Ohne Minuten: null. */
function hsp_bcn_clean_pi4($p)
{
    if (!is_array($p) || empty($p['n'])) {
        return null;
    }
    $n = min(absint($p['n']), 50000);
    $found = min(absint(isset($p['found']) ? $p['found'] : 0), $n);
    $out = array('n' => $n, 'found' => $found, 'best' => $found ? hsp_bcn_num(isset($p['best']) ? $p['best'] : null) : null,
                 'last' => $found && !empty($p['last']) ? absint($p['last']) : null);
    $st = array();                                             // 1.4.0: Zustandsmeldungen (nur bekannte Codes)
    foreach (array_slice(isset($p['status']) && is_array($p['status']) ? $p['status'] : array(), 0, 20) as $x) {
        if (is_array($x) && isset($x['code'], $x['t']) && is_string($x['code']) && isset(hsp_bcn_pi4_states()[$x['code']]) && absint($x['t'])) {
            $st[] = array('t' => absint($x['t']), 'code' => $x['code']);
            if (count($st) >= 5) {
                break;
            }
        }
    }
    if ($st) {
        $out['status'] = $st;
    }
    return $out;
}

/** Alarm- und Zustandsmeldungen einer PI4-Bake (1.4.0, wie bin/pi4.py STATUS in Hesperos DX): Code → (deutsch, englisch). */
function hsp_bcn_pi4_states()
{
    return array('UNLOCK' => array('etwas nicht eingerastet', 'something unlocked'), 'VCOULK' => array('VCO nicht eingerastet', 'VCO unlocked'),
                 'GPSERR' => array('GPS-Fehler', 'GPS error'), 'ERROR' => array('Bake meldet Fehler', 'beacon in error'),
                 'PROTEC' => array('Schutzmodus', 'protected mode'), 'INTRUD' => array('Eindringen am Standort', 'intrusion at the site'));
}

/** Text einer Zustandsmeldung: „GPS-Fehler (/ GPSERR)“. */
function hsp_bcn_pi4_state_text($code)
{
    $s = hsp_bcn_pi4_states();
    return (isset($s[$code]) ? hsp_bcn_t($s[$code][0], $s[$code][1]) : $code) . ' (/ ' . $code . ')';
}

/** „1 Minute“, „5 Minuten“ (1.3.0). */
function hsp_bcn_minutes($n)
{
    return $n . ' ' . ($n == 1 ? hsp_bcn_t('Minute', 'minute') : hsp_bcn_t('Minuten', 'minutes'));
}

/** PI4-Zeichen hinter dem Rufzeichen (1.3.0): „PI4 ✓“, wenn das Rufzeichen im Monat erkannt wurde, sonst „PI4“ (grau)
 *  bei PI4-Baken; '' bei anderen Baken. */
function hsp_bcn_pi4_badge($b, $p4)
{
    if ($p4 && $p4['found']) {
        $tip = sprintf(hsp_bcn_t('PI4: Rufzeichen in %1$d von %2$d Minuten erkannt', 'PI4: call sign decoded in %1$d of %2$d minutes'), $p4['found'], $p4['n']);
        return ' <span class="hsp-bcn-pi4 hsp-bcn-pi4-ok" title="' . esc_attr($tip) . '">PI4 ✓</span>';
    }
    if ($p4 || (isset($b['mgm']) && $b['mgm'] === 'PI4')) {
        $tip = $p4 ? sprintf(hsp_bcn_t('PI4: Rufzeichen noch nicht erkannt (%s gehört)', 'PI4: call sign not decoded yet (%s listened)'), hsp_bcn_minutes($p4['n']))
                   : hsp_bcn_t('PI4-Bake – in diesem Monat noch nicht in PI4 gehört', 'PI4 beacon – not listened to in PI4 this month yet');
        return ' <span class="hsp-bcn-pi4" title="' . esc_attr($tip) . '">PI4</span>';
    }
    return '';
}

/** ⚠ hinter dem Rufzeichen (1.4.0): die Bake hat im Monat in PI4 einen Zustand gemeldet (neuester im Hinweis). */
function hsp_bcn_pi4_warn($p4)
{
    if (!$p4 || empty($p4['status'])) {
        return '';
    }
    $x = $p4['status'][0];
    $tip = sprintf(hsp_bcn_t('PI4: Bake meldet %1$s – %2$s UTC', 'PI4: beacon reports %1$s – %2$s UTC'), hsp_bcn_pi4_state_text($x['code']), gmdate('Y-m-d H:i', $x['t']));
    return ' <span class="hsp-bcn-pi4 hsp-bcn-pi4-warn" title="' . esc_attr($tip) . '">⚠</span>';
}

/** Lieferung des Pi prüfen und auf bekannte Felder kürzen. Rückgabe: Daten oder WP_Error. */
/** CW-Kennung (1.7.0): gehörte Messungen, in denen sie gesucht wurde, davon erkannt, zuletzt, Tempo. */
function hsp_bcn_clean_cw($p)
{
    if (!is_array($p) || empty($p['n'])) {
        return null;
    }
    $n = min(absint($p['n']), 50000);
    $found = min(absint(isset($p['found']) ? $p['found'] : 0), $n);
    return array('n' => $n, 'found' => $found, 'last' => $found && !empty($p['last']) ? absint($p['last']) : null,
                 'wpm' => $found && !empty($p['wpm']) ? min(absint($p['wpm']), 60) : null);
}

/** „CW ✓“ hinter dem Rufzeichen (1.7.0), wenn die CW-Kennung im Monat erkannt wurde – sonst graues „CW“: gehört, aber
 *  das Rufzeichen ist nicht belegt. */
function hsp_bcn_cw_badge($cw)
{
    if (!$cw) {
        return '';
    }
    $ok = $cw['found'] > 0;
    $tip = $ok ? sprintf(hsp_bcn_t('CW: Rufzeichen in %1$d von %2$d gehörten Messungen erkannt', 'CW: call sign decoded in %1$d of %2$d heard measurements'), $cw['found'], $cw['n'])
        : hsp_bcn_t('CW: Signal gehört, Rufzeichen nicht erkannt – kann auch eine Störung sein', 'CW: signal heard, call sign not decoded – may also be interference');
    return ' <span class="hsp-bcn-pi4' . ($ok ? ' hsp-bcn-pi4-ok' : '') . '" title="' . esc_attr($tip) . '">CW' . ($ok ? ' ✓' : '') . '</span>';
}

/** Zurzeit stärker/schwächer als in den sieben Tagen davor (1.6.0): {dir: 1/0/−1, now, ref} oder null. */
function hsp_bcn_clean_trend($t)
{
    if (!is_array($t) || !isset($t['dir']) || !in_array($t['dir'], array(-1, 0, 1), true)) {
        return null;
    }
    return array('dir' => $t['dir'], 'now' => hsp_bcn_num(isset($t['now']) ? $t['now'] : null), 'ref' => hsp_bcn_num(isset($t['ref']) ? $t['ref'] : null));
}

/** Pfeil neben dem Monatswert (1.6.0) – nur, solange der Pi noch schickt (Stand höchstens einen Tag alt). */
function hsp_bcn_trend($c, $generated)
{
    if (empty($c['trend']) || time() - $generated > 86400) {
        return '';
    }
    $t = $c['trend'];
    $k = $t['dir'] > 0 ? 'up' : ($t['dir'] < 0 ? 'down' : 'same');
    $txt = $t['now'] === null ? hsp_bcn_t('zurzeit nicht zu hören, sonst meist', 'not heard at the moment, usually it is')
        : sprintf(hsp_bcn_t('zurzeit %1$s dB, sieben Tage davor %2$s dB', 'now %1$s dB, the seven days before %2$s dB'), hsp_bcn_db($t['now']), hsp_bcn_db($t['ref']));
    return '<span class="hsp-bcn-tr hsp-bcn-tr-' . $k . '" title="' . esc_attr($txt) . '" aria-label="' . esc_attr($txt) . '">'
        . array('up' => '↑', 'down' => '↓', 'same' => '→')[$k] . '</span>';
}

function hsp_bcn_clean($in)
{
    if (!is_array($in)) {
        return new WP_Error('hsp_bcn_format', 'Format', array('status' => 400));
    }
    $month = isset($in['month']) ? (string) $in['month'] : '';
    if (!preg_match('/^20\d\d-(0[1-9]|1[0-2])$/', $month)) {
        return new WP_Error('hsp_bcn_month', 'Monat (JJJJ-MM)', array('status' => 400));
    }
    $st = isset($in['station']) && is_array($in['station']) ? $in['station'] : array();
    $out = array('v' => 1, 'month' => $month, 'generated' => isset($in['generated']) ? absint($in['generated']) : time(),
                 'version' => hsp_bcn_txt(isset($in['version']) ? $in['version'] : '', 20),
                 'station' => hsp_bcn_clean_station($st),
                 'ncdxf_bands' => array(), 'beacons' => array(), 'cells' => array(), 'details' => array());
    foreach ((isset($in['ncdxf_bands']) && is_array($in['ncdxf_bands']) ? $in['ncdxf_bands'] : array()) as $b) {
        if (hsp_bcn_band_ok($b)) {
            $out['ncdxf_bands'][] = $b;
        }
    }
    $calls = array();
    foreach (array_slice(isset($in['beacons']) && is_array($in['beacons']) ? $in['beacons'] : array(), 0, 150) as $b) {
        if (!is_array($b) || empty($b['call']) || !preg_match('#^[A-Z0-9/]{3,16}$#', (string) $b['call'])) {
            continue;
        }
        $x = array('call' => (string) $b['call'], 'kind' => (isset($b['kind']) && $b['kind'] === 'ncdxf') ? 'ncdxf' : 'pool');
        foreach (array('place', 'country', 'country_en', 'qth') as $k) {
            if (!empty($b[$k])) {
                $x[$k] = hsp_bcn_txt($b[$k]);
            }
        }
        if (!empty($b['loc']) && preg_match('/^[A-R]{2}\d{2}([a-xA-X]{2})?$/', (string) $b['loc'])) {
            $x['loc'] = (string) $b['loc'];
        }
        if (isset($b['band']) && hsp_bcn_band_ok($b['band'])) {
            $x['band'] = $b['band'];
        }
        if (!empty($b['f']) && is_numeric($b['f'])) {
            $x['f'] = (int) $b['f'];
        }
        $x['off'] = !empty($b['off']);
        $x['gone'] = !empty($b['gone']);
        if (isset($b['mgm']) && $b['mgm'] === 'PI4') {         // 1.3.0: PI4-Bake
            $x['mgm'] = 'PI4';
        }
        $out['beacons'][] = $x;
        $calls[$x['call']] = true;
    }
    foreach ((isset($in['cells']) && is_array($in['cells']) ? $in['cells'] : array()) as $call => $bands) {
        if (!isset($calls[$call]) || !is_array($bands)) {
            continue;
        }
        foreach ($bands as $band => $c) {
            if (!hsp_bcn_band_ok($band) || !is_array($c)) {
                continue;
            }
            $out['cells'][$call][$band] = array('mean' => hsp_bcn_num(isset($c['mean']) ? $c['mean'] : null), 'best' => hsp_bcn_num(isset($c['best']) ? $c['best'] : null),
                                                'heard' => absint(isset($c['heard']) ? $c['heard'] : 0), 'n' => absint(isset($c['n']) ? $c['n'] : 0),
                                                'days' => absint(isset($c['days']) ? $c['days'] : 0));
            $tr = hsp_bcn_clean_trend(isset($c['trend']) ? $c['trend'] : null);
            if ($tr) {
                $out['cells'][$call][$band]['trend'] = $tr;
            }
        }
    }
    foreach ((isset($in['details']) && is_array($in['details']) ? $in['details'] : array()) as $call => $bands) {
        if (!isset($calls[$call]) || !is_array($bands)) {
            continue;
        }
        foreach ($bands as $band => $v) {
            if (!hsp_bcn_band_ok($band) || !is_array($v)) {
                continue;
            }
            $days = array();
            foreach (array_slice(isset($v['days']) && is_array($v['days']) ? $v['days'] : array(), 0, 31) as $d) {
                if (is_array($d) && isset($d['day']) && preg_match('/^20\d\d-\d\d-\d\d$/', (string) $d['day'])) {
                    $days[] = array('day' => (string) $d['day'], 'mean' => hsp_bcn_num(isset($d['mean']) ? $d['mean'] : null),
                                    'heard' => absint(isset($d['heard']) ? $d['heard'] : 0), 'n' => absint(isset($d['n']) ? $d['n'] : 0));
                }
            }
            $hours = array();
            foreach ((isset($v['hours']) && is_array($v['hours']) ? $v['hours'] : array()) as $h => $o) {
                if (is_numeric($h) && $h >= 0 && $h < 24 && is_array($o)) {
                    $hours[(string) (int) $h] = array('mean' => hsp_bcn_num(isset($o['mean']) ? $o['mean'] : null),
                                                     'heard' => absint(isset($o['heard']) ? $o['heard'] : 0), 'n' => absint(isset($o['n']) ? $o['n'] : 0));
                }
            }
            $last = null;
            if (isset($v['last_heard']) && is_array($v['last_heard']) && isset($v['last_heard']['t'])) {
                $last = array('t' => absint($v['last_heard']['t']), 'snr' => hsp_bcn_num(isset($v['last_heard']['snr']) ? $v['last_heard']['snr'] : null));
            }
            $out['details'][$call][$band] = array('days' => $days, 'hours' => $hours, 'last_heard' => $last);
            $h24 = array();                                    // 1.6.0: letzte 24 Stunden, je Stunde [Beginn, Mittel, gehört, Messungen]
            foreach (array_slice(isset($v['h24']) && is_array($v['h24']) ? $v['h24'] : array(), 0, 24) as $x) {
                if (is_array($x) && count($x) === 4 && isset($x[0], $x[2], $x[3]) && absint($x[0])) {
                    $h24[] = array(absint($x[0]), hsp_bcn_num($x[1]), absint($x[2]), absint($x[3]));
                }
            }
            if ($h24) {
                $out['details'][$call][$band]['h24'] = $h24;
            }
            $cw = hsp_bcn_clean_cw(isset($v['cw']) ? $v['cw'] : null);
            if ($cw) {
                $out['details'][$call][$band]['cw'] = $cw;
            }
            $p4 = hsp_bcn_clean_pi4(isset($v['pi4']) ? $v['pi4'] : null);
            if ($p4) {
                $out['details'][$call][$band]['pi4'] = $p4;
            }
        }
    }
    return $out;
}

/* ------------------------------------------------------------------ Schnittstelle für Hesperos DX */

add_action('rest_api_init', function () {
    register_rest_route(HSP_BCN_NS, '/ping', array(
        'methods'             => 'GET',
        'permission_callback' => 'hsp_bcn_can_send',
        'callback'            => function () {
            $u = wp_get_current_user();
            return array('ok' => true, 'version' => HSP_BCN_VERSION, 'site' => get_bloginfo('name'), 'user' => $u ? $u->user_login : '');
        },
    ));
    register_rest_route(HSP_BCN_NS, '/month', array(
        array('methods' => 'POST', 'permission_callback' => 'hsp_bcn_can_send', 'callback' => 'hsp_bcn_receive'),
        array('methods' => 'GET', 'permission_callback' => '__return_true', 'callback' => 'hsp_bcn_month_rest'),
    ));
});

/* ------------------------------------------------------------------ Zwischenspeicher (1.2.1) */
// Die Seite mit dem Kurzcode ändert sich mit jeder Runde des Pi (meist stündlich). Cache-Plugins (WP-Optimize,
// WP Super Cache, LiteSpeed, WP Rocket …) lieferten sonst stundenlang einen alten Stand aus. Deshalb: diese Seiten
// nicht zwischenspeichern, und nach jeder Lieferung ihren Zwischenspeicher leeren – für Caches, die das Zeichen
// „nicht speichern“ nicht beachten (etwa beim Hoster).

/** Diese Anfrage nicht zwischenspeichern (DONOTCACHEPAGE beachten die meisten Cache-Plugins, LiteSpeed eine Aktion). */
function hsp_bcn_nocache()
{
    if (!defined('DONOTCACHEPAGE')) {
        define('DONOTCACHEPAGE', true);
    }
    do_action('litespeed_control_set_nocache', 'Hesperos DX Baken');
}

add_action('template_redirect', function () {
    if (!is_singular()) {
        return;
    }
    $p = get_queried_object();
    if ($p instanceof WP_Post && has_shortcode((string) $p->post_content, 'hesperos_baken')) {
        hsp_bcn_nocache();
        if (!headers_sent()) {
            nocache_headers();
        }
    }
}, 1);

/** Veröffentlichte Seiten und Beiträge mit dem Kurzcode: Post-IDs. */
function hsp_bcn_pages()
{
    $ids = get_posts(array('post_type' => 'any', 'post_status' => 'publish', 'fields' => 'ids', 'posts_per_page' => 20,
                           's' => 'hesperos_baken', 'no_found_rows' => true, 'suppress_filters' => true));
    return array_values(array_filter(array_map('intval', $ids), function ($id) {
        return has_shortcode((string) get_post_field('post_content', $id), 'hesperos_baken');
    }));
}

/** Zwischenspeicher der Seiten mit dem Kurzcode leeren – je Cache-Plugin, soweit vorhanden. → Post-IDs. */
function hsp_bcn_purge()
{
    $ids = hsp_bcn_pages();
    foreach ($ids as $id) {
        clean_post_cache($id);
        if (class_exists('WPO_Page_Cache') && method_exists('WPO_Page_Cache', 'delete_single_post_cache')) {
            WPO_Page_Cache::delete_single_post_cache($id);                       // WP-Optimize
        }
        if (function_exists('wp_cache_post_change')) {
            wp_cache_post_change($id);                                           // WP Super Cache
        }
        if (function_exists('w3tc_flush_post')) {
            w3tc_flush_post($id);                                                // W3 Total Cache
        }
        if (function_exists('rocket_clean_post')) {
            rocket_clean_post($id);                                              // WP Rocket
        }
        if (function_exists('wpfc_clear_post_cache_by_id')) {
            wpfc_clear_post_cache_by_id($id);                                    // WP Fastest Cache
        }
        if (function_exists('sg_cachepress_purge_cache')) {
            sg_cachepress_purge_cache(get_permalink($id));                       // SiteGround Optimizer
        }
        do_action('litespeed_purge_post', $id);                                  // LiteSpeed Cache
        do_action('cache_enabler_clear_page_cache_by_post', $id);                // Cache Enabler
        do_action('wphb_clear_page_cache', $id);                                 // Hummingbird
    }
    do_action('hsp_bcn_purge', $ids);                                           // für andere Caches
    return $ids;
}

/** Ein Monat von einem Pi: anlegen oder ersetzen (gleiche Station, gleicher Monat). */
function hsp_bcn_receive($req)
{
    $raw = method_exists($req, 'get_body') ? (string) $req->get_body() : '';
    if (strlen($raw) > 1024 * 1024) {
        return new WP_Error('hsp_bcn_size', 'zu groß (höchstens 1 MB)', array('status' => 413));
    }
    $d = hsp_bcn_clean($req->get_json_params());
    if (is_wp_error($d)) {
        return $d;
    }
    $name = $d['station']['name'] ?: ($d['station']['call'] ?: 'Hesperos DX');
    // Schlüssel je Pi (1.2.0): der Stationsname – vorher das Rufzeichen, da überschrieben sich zwei Pis mit demselben
    // Rufzeichen gegenseitig. Monate unter dem alten Schlüssel mit demselben Stationsnamen ziehen einmal mit um.
    $key = hsp_bcn_station_key($name);
    $old = hsp_bcn_station_key($d['station']['call'] ?: $name);
    if ($old !== $key) {
        $move = get_posts(array('post_type' => 'hsp_bcn_month', 'post_status' => 'any', 'fields' => 'ids', 'posts_per_page' => 200,
                                'meta_query' => array(array('key' => '_hsp_bcn_station_key', 'value' => $old), array('key' => '_hsp_bcn_station', 'value' => $name))));
        foreach ($move as $mid) {
            update_post_meta($mid, '_hsp_bcn_station_key', $key);
            update_post_meta($mid, '_hsp_bcn_key', $key . '|' . get_post_meta($mid, '_hsp_bcn_month', true));
        }
    }
    $id = hsp_bcn_find($key, $d['month']);
    $post = array('post_type' => 'hsp_bcn_month', 'post_status' => 'publish', 'post_title' => $name . ' · ' . $d['month']);
    if ($id) {
        $post['ID'] = $id;
        wp_update_post($post);
    } else {
        $id = wp_insert_post($post, true);
        if (is_wp_error($id)) {
            return $id;
        }
    }
    update_post_meta($id, '_hsp_bcn_key', $key . '|' . $d['month']);
    update_post_meta($id, '_hsp_bcn_station', $name);
    update_post_meta($id, '_hsp_bcn_station_key', $key);
    update_post_meta($id, '_hsp_bcn_call', $d['station']['call']);
    update_post_meta($id, '_hsp_bcn_month', $d['month']);
    update_post_meta($id, '_hsp_bcn_updated', time());
    update_post_meta($id, '_hsp_bcn_data', wp_slash(wp_json_encode($d)));
    $u = wp_get_current_user();
    update_post_meta($id, '_hsp_bcn_user', $u ? $u->user_login : '');
    $pages = 0;
    try {                                                      // 1.2.1: neuer Stand gleich auf der Seite
        $pages = count(hsp_bcn_purge());
    } catch (Throwable $e) {                                   // ein Cache-Plugin klemmt: der Monat ist trotzdem gespeichert
        $pages = -1;
    }
    return array('ok' => true, 'id' => (int) $id, 'month' => $d['month'], 'beacons' => count($d['beacons']), 'pages' => $pages);
}

/** Station und Monat für die Anzeige wählen (Angabe, sonst die neueste Lieferung). */
function hsp_bcn_pick($station = '', $month = '')
{
    $idx = hsp_bcn_index();
    if (!$idx) {
        return array(null, array(), array());
    }
    $key = $idx[0]['station_key'];
    if ($station !== '') {                                     // Schlüssel bzw. Stationsname, sonst das Rufzeichen
        $want = hsp_bcn_station_key($station);
        $key = $want;
        foreach ($idx as $e) {
            if ($e['station_key'] === $want) {
                break;
            }
            if ($e['call'] !== '' && hsp_bcn_station_key($e['call']) === $want) {
                $key = $e['station_key'];
                break;
            }
        }
    }
    $mine = array_values(array_filter($idx, function ($e) use ($key) {
        return $e['station_key'] === $key;
    }));
    if (!$mine) {
        return array(null, array(), array());
    }
    $hit = $mine[0];
    foreach ($mine as $e) {
        if ($e['month'] === $month) {
            $hit = $e;
        }
    }
    $months = array_values(array_unique(array_map(function ($e) {
        return $e['month'];
    }, $mine)));
    rsort($months);
    return array($hit, $months, $idx);
}

function hsp_bcn_month_rest($req)
{
    list($hit, $months) = hsp_bcn_pick(hsp_bcn_txt($req->get_param('station'), 40), (string) $req->get_param('month'));
    if (!$hit) {
        return new WP_Error('hsp_bcn_none', hsp_bcn_t('Noch keine Bakendaten', 'No beacon data yet'), array('status' => 404));
    }
    return array('months' => $months, 'data' => apply_filters('hsp_bcn_data', hsp_bcn_load($hit['id'])));
}

/* ------------------------------------------------------------------ CSV (Monat als Datei) */

function hsp_bcn_csv($d)
{
    $rows = array(array('tag_utc', 'bake', 'band', 'mittel_db', 'gehoert', 'messungen'));
    foreach ($d['details'] as $call => $bands) {
        foreach ($bands as $band => $v) {
            foreach ($v['days'] as $x) {
                $rows[] = array($x['day'], $call, $band, $x['mean'] === null ? '' : number_format((float) $x['mean'], 1, '.', ''), $x['heard'], $x['n']);
            }
        }
    }
    usort($rows, function ($a, $b) {
        return $a[0] === 'tag_utc' ? -1 : ($b[0] === 'tag_utc' ? 1 : strcmp($a[0] . $a[1] . $a[2], $b[0] . $b[1] . $b[2]));
    });
    $rows[] = array();
    $rows[] = array('monat', 'bake', 'band', 'mittel_db', 'bester_db', 'gehoert', 'messungen', 'tage', 'pi4_minuten', 'pi4_erkannt', 'pi4_bester_db', 'pi4_zustand', 'cw_geprueft', 'cw_erkannt');
    foreach ($d['cells'] as $call => $bands) {
        foreach ($bands as $band => $c) {
            $p4 = isset($d['details'][$call][$band]['pi4']) ? $d['details'][$call][$band]['pi4'] : null;   // 1.3.0
            $cw = isset($d['details'][$call][$band]['cw']) ? $d['details'][$call][$band]['cw'] : null;      // 1.7.0
            $rows[] = array($d['month'], $call, $band, $c['mean'] === null ? '' : number_format((float) $c['mean'], 1, '.', ''),
                            $c['best'] === null ? '' : number_format((float) $c['best'], 1, '.', ''), $c['heard'], $c['n'], $c['days'],
                            $p4 ? $p4['n'] : '', $p4 ? $p4['found'] : '', $p4 && $p4['best'] !== null ? number_format((float) $p4['best'], 0, '.', '') : '',
                            $p4 && !empty($p4['status']) ? $p4['status'][0]['code'] : '', $cw ? $cw['n'] : '', $cw ? $cw['found'] : '');                     // 1.4.0: neuester Zustand
        }
    }
    return implode("\n", array_map(function ($r) {
        return implode(';', array_map(function ($v) {
            return str_replace(array(';', "\n", "\r"), ' ', (string) $v);
        }, $r));
    }, $rows)) . "\n";
}

/** Tagestabelle (1.6.0): Baken untereinander, Tage nach rechts, darin das Tagesmittel in dB. Leer = nicht gemessen,
 *  „-“ = gemessen, aber nicht gehört. Deutsch mit Komma – aus 13.1 macht ein deutsches Excel sonst den 13. Januar. */
function hsp_bcn_csv_days($d)
{
    $n = (int) gmdate('t', strtotime($d['month'] . '-15 UTC'));
    $num = function ($v) {
        return $v === null ? '-' : number_format((float) $v, 1, hsp_bcn_en() ? '.' : ',', '');
    };
    $rows = array();
    foreach ($d['details'] as $call => $bands) {
        foreach ($bands as $band => $v) {
            $day = array();
            foreach ($v['days'] as $x) {
                $day[(int) substr($x['day'], 8, 2)] = $x['mean'];
            }
            if (!$day) {
                continue;
            }
            $r = array($call, $band);
            for ($i = 1; $i <= $n; $i++) {
                $r[] = array_key_exists($i, $day) ? $num($day[$i]) : '';
            }
            $m = array_filter($day, function ($y) { return $y !== null; });
            $r[] = $num($m ? array_sum($m) / count($m) : null);
            $rows[] = $r;
        }
    }
    usort($rows, function ($a, $b) {
        return hsp_bcn_band_sort($a[1], $b[1]) ?: strcmp($a[0], $b[0]);
    });
    array_unshift($rows, array_merge(hsp_bcn_en() ? array('beacon', 'band') : array('bake', 'band'), range(1, $n), array(hsp_bcn_t('mittel', 'mean'))));
    return implode("\n", array_map(function ($r) { return implode(';', $r); }, $rows)) . "\n";
}

add_action('init', function () {
    if (empty($_GET['hsp_bcn_csv'])) {
        return;
    }
    list($hit) = hsp_bcn_pick(hsp_bcn_txt(wp_unslash(isset($_GET['station']) ? $_GET['station'] : ''), 40),
                              preg_replace('/[^0-9-]/', '', (string) (isset($_GET['monat']) ? $_GET['monat'] : '')));
    $d = $hit ? hsp_bcn_load($hit['id']) : null;
    if (!$d) {
        status_header(404);
        exit;
    }
    $table = $_GET['hsp_bcn_csv'] === 'tage';                  // 1.6.0: Baken × Tage
    $name = ($table ? 'baken_tage_' : 'baken_') . hsp_bcn_station_key($d['station']['call'] ?: $d['station']['name']) . '_' . $d['month'] . '.csv';
    nocache_headers();
    header('Content-Type: text/csv; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $name . '"');
    echo $table ? hsp_bcn_csv_days($d) : hsp_bcn_csv($d);   // phpcs:ignore WordPress.Security.EscapeOutput – CSV, kein HTML
    exit;
}, 20);

/* ------------------------------------------------------------------ Anzeige */

function hsp_bcn_band_label($b)
{
    return preg_replace('/^(\d+)(c?m)$/', '$1 $2', (string) $b);
}

/** Frequenz in MHz ohne Rundung auf ganze kHz (1.8.0): 28,285 – aber 3,5945. */
function hsp_bcn_mhz($f)
{
    $s = preg_replace('/0{1,3}$/', '', number_format($f / 1e6, 6, '.', ''));
    return hsp_bcn_en() ? $s : str_replace('.', ',', $s);
}

/** Mitte eines Locators (4 oder 6 Stellen) als array(Breite, Länge) oder null. */
function hsp_bcn_loc_ll($l)
{
    if (!is_string($l) || !preg_match('/^[A-R]{2}\d{2}([A-X]{2})?$/i', $l)) {
        return null;
    }
    $l = strtoupper($l);
    $lon = (ord($l[0]) - 65) * 20 - 180 + (int) $l[2] * 2;
    $lat = (ord($l[1]) - 65) * 10 - 90 + (int) $l[3];
    return strlen($l) === 6 ? array($lat + (ord($l[5]) - 65 + 0.5) / 24, $lon + (ord($l[4]) - 65 + 0.5) / 12) : array($lat + 0.5, $lon + 1);
}

/** Ungefähre Entfernung (1.8.0), z. B. „ca. 340 km“, oder ''. Gerechnet wird hier, nur aus dem Locator, der ohnehin im Steckbrief
 *  der Station steht – der Pi schickt keine Entfernung, und ohne veröffentlichten Locator steht auch keine da. Gerundet auf
 *  10 km (unter 100 km auf 5), bei einem nur 4-stelligen Locator auf 50 km. */
function hsp_bcn_km($own, $bake)
{
    $a = hsp_bcn_loc_ll($own);
    $b = hsp_bcn_loc_ll($bake);
    if (!$a || !$b) {
        return '';
    }
    $s = pow(sin(deg2rad($b[0] - $a[0]) / 2), 2) + cos(deg2rad($a[0])) * cos(deg2rad($b[0])) * pow(sin(deg2rad($b[1] - $a[1]) / 2), 2);
    $km = 12742 * asin(min(1, sqrt($s)));
    $rough = strlen($own) < 6 || strlen($bake) < 6;
    $step = $rough ? 50 : ($km < 100 ? 5 : 10);
    $min = $rough ? 100 : 10;
    $nb = "\xc2\xa0";                                     // geschütztes Leerzeichen: „ca. 340 km“ bricht nicht um
    if ($km < $min) {
        return hsp_bcn_t('unter', 'under') . $nb . $min . $nb . 'km';
    }
    return hsp_bcn_t('ca.', 'approx.') . $nb . number_format(round($km / $step) * $step, 0, '', hsp_bcn_en() ? ',' : '.') . $nb . 'km';
}

function hsp_bcn_db($v)
{
    return $v === null ? '–' : number_format((float) $v, 1, hsp_bcn_en() ? '.' : ',', '');
}

function hsp_bcn_cls($c)
{
    if (!$c || empty($c['heard']) || $c['mean'] === null) {
        return 'hsp-bcn-0';
    }
    return $c['mean'] >= 20 ? 'hsp-bcn-4' : ($c['mean'] >= 15 ? 'hsp-bcn-3' : ($c['mean'] >= 10 ? 'hsp-bcn-2' : 'hsp-bcn-1'));
}

function hsp_bcn_band_sort($a, $b)
{
    $v = function ($x) {
        if (preg_match('/^(\d+)cm$/', $x, $m)) {
            return 30000.0 / $m[1];
        }
        if (preg_match('/^(\d+)m$/', $x, $m)) {
            return 300.0 / $m[1];
        }
        return preg_match('/^(\d+) MHz$/', $x, $m) ? (float) $m[1] : 1e9;
    };
    return $v($a) <=> $v($b);
}

/** Werte für die Vorlage: NCDXF-Zeilen (Bake × Bänder) und Pool-Zeilen (Bake, Band). */
function hsp_bcn_view($d, $tables)
{
    $nc = array();
    $pool = array();
    foreach ($d['beacons'] as $b) {
        if ($b['kind'] === 'ncdxf') {
            $nc[] = $b;
        } else {
            $pool[] = $b;
        }
    }
    $has_nc = false;
    foreach ($nc as $b) {
        if (!empty($d['cells'][$b['call']])) {
            $has_nc = true;
        }
    }
    usort($pool, function ($a, $b) {
        return (isset($a['f']) ? $a['f'] : 0) <=> (isset($b['f']) ? $b['f'] : 0) ?: strcmp($a['call'], $b['call']);
    });
    return array('ncdxf' => ($tables !== 'pool' && ($nc && ($has_nc || $d['ncdxf_bands']))) ? $nc : array(),
                 'pool' => $tables !== 'ncdxf' ? $pool : array(), 'bands' => $d['ncdxf_bands']);
}

add_shortcode('hesperos_baken', function ($atts) {
    hsp_bcn_nocache();                                         // 1.2.1: auch im Widget oder in einer Vorlage
    $o = hsp_bcn_opts();
    $a = shortcode_atts(array('baken' => $o['tables'], 'monat' => '', 'station' => ''), $atts, 'hesperos_baken');
    $tables = in_array($a['baken'], array('alle', 'ncdxf', 'pool'), true) ? $a['baken'] : 'alle';
    $month = isset($_GET['hsp_bcn_monat']) ? preg_replace('/[^0-9-]/', '', (string) $_GET['hsp_bcn_monat']) : $a['monat'];
    // Station (1.2.0): fest im Kurzcode – sonst die angetippte (Adresse), sonst die Vorgabe aus Einstellungen → Baken,
    // sonst die, die zuletzt geschickt hat. 1.5.0: mehrere Pis ohne feste Station → alle nebeneinander (Vorgabe zuerst).
    $fixed = hsp_bcn_txt($a['station'], 40);
    $stations = hsp_bcn_stations();
    $station = $fixed;
    if ($station === '' && isset($_GET['hsp_bcn_station'])) {
        $want = hsp_bcn_station_key(wp_unslash((string) $_GET['hsp_bcn_station']));
        $station = isset($stations[$want]) ? $want : '';
    }
    if ($station === '' && $o['station'] !== '' && isset($stations[$o['station']])) {
        $station = $o['station'];
    }
    if (!empty($o['css'])) {                                   // auch für den Hinweis „noch keine Daten“ (1.1.0)
        wp_enqueue_style('hsp-bcn', HSP_BCN_URL . 'assets/baken.css', array(), HSP_BCN_VERSION);
        if (trim((string) $o['custom_css']) !== '') {
            wp_add_inline_style('hsp-bcn', wp_strip_all_tags((string) $o['custom_css']));
        }
    }
    // 1.5.0: mehrere Pis und keine feste Station → alle Stationen nebeneinander, ohne Umschalten über die Steckbriefe
    if ($fixed === '' && count($stations) > 1) {
        return hsp_bcn_render_all($stations, $tables, $month, $o);
    }
    list($hit, $months) = hsp_bcn_pick($station, $month);
    $d = $hit ? apply_filters('hsp_bcn_data', hsp_bcn_load($hit['id'])) : null;
    if (!$d) {
        return '<div class="hsp-bcn hsp-bcn-empty">' . esc_html(hsp_bcn_t('Noch keine Bakendaten – sie kommen nach der nächsten Bakenrunde von Hesperos DX.',
                                                                           'No beacon data yet – it arrives after the next beacon round of Hesperos DX.')) . '</div>';
    }
    wp_enqueue_script('hsp-bcn', HSP_BCN_URL . 'assets/baken.js', array(), HSP_BCN_VERSION, true);
    return hsp_bcn_render_one($hit, $months, $d, $tables, $o, '');
});

/** Eine Station mit der Vorlage zeigen. $anchor: Sprungziel bei mehreren Stationen (1.5.0), $note: Satz statt Tabellen. */
function hsp_bcn_render_one($hit, $months, $d, $tables, $o, $anchor, $note = '')
{
    $cur = $hit ? hsp_bcn_station_key((string) get_post_meta($hit['id'], '_hsp_bcn_station_key', true)) : '';
    $ctx = array('d' => $d, 'view' => hsp_bcn_view($d, $tables), 'months' => $months, 'month' => $d['month'], 'opts' => $o,
                 'en' => hsp_bcn_en(), 'station' => $cur, 'cards' => array(), 'anchor' => $anchor, 'note' => $note,
                 'csv' => add_query_arg(array('hsp_bcn_csv' => 1, 'monat' => $d['month'], 'station' => $cur), home_url('/')));
    $tpl = locate_template('hesperosdx-baken/baken.php');
    ob_start();
    include $tpl ? $tpl : HSP_BCN_DIR . 'templates/baken.php';
    return ob_get_clean();
}

/** Alle Stationen (1.5.0): oben die Steckbriefe als Sprungmarken, darunter je Station ihre Tabellen nebeneinander (auf dem
 *  Handy untereinander). Reihenfolge fest: die Vorgabe-Station aus Einstellungen → Baken zuerst, dann nach Name – so
 *  springen die Spalten nicht, je nachdem welcher Pi zuletzt geschickt hat. Gewählter Monat gilt für alle; hat eine
 *  Station darin nichts gemessen, steht das in ihrer Spalte. */
function hsp_bcn_render_all($stations, $tables, $month, $o)
{
    $keys = array_keys($stations);
    usort($keys, function ($a, $b) use ($stations, $o) {
        if ($o['station'] !== '' && ($a === $o['station']) !== ($b === $o['station'])) {
            return $a === $o['station'] ? -1 : 1;
        }
        return strcasecmp($stations[$a]['name'], $stations[$b]['name']) ?: strcmp($a, $b);
    });
    $cards = array();
    $cols = array();
    foreach ($keys as $k) {
        $s = $stations[$k];
        list($hit, $months) = hsp_bcn_pick($k, $month);
        $d = $hit ? apply_filters('hsp_bcn_data', hsp_bcn_load($hit['id'])) : null;
        if (!$d) {
            continue;
        }
        $anchor = 'hsp-bcn-st-' . $k;
        $note = ($month !== '' && $hit['month'] !== $month)
            ? sprintf(hsp_bcn_t('Im %s hat diese Station nichts gemessen – gezeigt wird ihr letzter Monat.',
                                'This station measured nothing in %s – showing its latest month.'), date_i18n('F Y', strtotime($month . '-15')))
            : '';
        $cards[] = array('key' => $k, 'on' => false, 'st' => isset($d['station']) ? $d['station'] : array('name' => $s['name']),
                         'first' => $s['first'], 'updated' => $s['updated'], 'url' => '#' . $anchor);
        $cols[] = hsp_bcn_render_one($hit, $months, $d, $tables, $o, $anchor, $note);
    }
    if (!$cols) {
        return '<div class="hsp-bcn hsp-bcn-empty">' . esc_html(hsp_bcn_t('Noch keine Bakendaten – sie kommen nach der nächsten Bakenrunde von Hesperos DX.',
                                                                           'No beacon data yet – it arrives after the next beacon round of Hesperos DX.')) . '</div>';
    }
    wp_enqueue_script('hsp-bcn', HSP_BCN_URL . 'assets/baken.js', array(), HSP_BCN_VERSION, true);
    $rx_label = function ($r) {
        return $r === 'rtlsdr' ? hsp_bcn_t('Stick (RTL-SDR)', 'stick (RTL-SDR)') : ($r === 'pmsdr' ? 'PMSDR' : hsp_bcn_t('Funkgerät', 'radio'));
    };
    ob_start();
    echo '<div class="hsp-bcn hsp-bcn-multi">';
    $stpl = locate_template('hesperosdx-baken/stations.php');
    include $stpl ? $stpl : HSP_BCN_DIR . 'templates/stations.php';
    echo '<div class="hsp-bcn-side">' . implode('', $cols) . '</div></div>';   // phpcs:ignore – Vorlagen maskieren selbst
    return ob_get_clean();
}

/** Daten für die Details (Antippen einer Bake) – nur was die Anzeige braucht, sicher in <script type="application/json">. */
function hsp_bcn_json_for_js($ctx)
{
    $d = $ctx['d'];
    $o = $ctx['opts'];
    $info = array();
    foreach ($d['beacons'] as $b) {
        $f = isset($info[$b['call']]['mhz']) ? $info[$b['call']]['mhz'] : array();      // eine Bake, mehrere Bänder: alle Frequenzen
        if (!empty($b['f'])) {
            $f[] = hsp_bcn_mhz($b['f']);
        }
        $b['mhz'] = $f;
        unset($b['km']);
        $km = hsp_bcn_km(isset($d['station']['loc']) ? $d['station']['loc'] : '', isset($b['loc']) ? $b['loc'] : '');
        if ($km !== '') {
            $b['km'] = $km;
        }
        $info[$b['call']] = $b;
    }
    return wp_json_encode(array(
        'en'      => $ctx['en'],
        'hours'   => !empty($o['hours']),
        'days'    => !empty($o['days']),
        'h24'     => !empty($o['h24']),
        'gen'     => (int) $d['generated'],
        'info'    => $info,
        'cells'   => $d['cells'],
        'details' => $d['details'],
        'tz'      => 'UTC',
    ), JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT);
}

/* ------------------------------------------------------------------ Einstellungen → Baken */

add_action('admin_menu', function () {
    add_options_page(hsp_bcn_t('Baken', 'Beacons'), hsp_bcn_t('Baken', 'Beacons'), 'manage_options', 'hsp-bcn', 'hsp_bcn_settings_page');
});

add_action('admin_init', function () {
    register_setting('hsp_bcn', 'hsp_bcn_opts', array('sanitize_callback' => function ($in) {
        $in = is_array($in) ? $in : array();
        return array(
            'tables'     => in_array(isset($in['tables']) ? $in['tables'] : '', array('alle', 'ncdxf', 'pool'), true) ? $in['tables'] : 'alle',
            'h24'        => empty($in['h24']) ? 0 : 1,
            'hours'      => empty($in['hours']) ? 0 : 1,
            'days'       => empty($in['days']) ? 0 : 1,
            'css'        => empty($in['css']) ? 0 : 1,
            'custom_css' => wp_strip_all_tags((string) (isset($in['custom_css']) ? $in['custom_css'] : '')),
            'station'    => !empty($in['station']) ? hsp_bcn_station_key(wp_unslash((string) $in['station'])) : '',
        );
    }));
});

/** Zugang für einen Pi (1.2.0): Benutzer mit der Rolle „Baken-Melder“ und Anwendungspasswort anlegen (einmal angezeigt) –
 *  für einen Pi, der nur Baken schickt. Wie bei der SSTV-Galerie. */
add_action('admin_post_hsp_bcn_pi_user', function () {
    if (!current_user_can('create_users') || !check_admin_referer('hsp_bcn_pi_user')) {
        wp_die(esc_html(hsp_bcn_t('Keine Berechtigung', 'Not allowed')));
    }
    $login = sanitize_user(wp_unslash(isset($_POST['login']) ? $_POST['login'] : ''), true);
    $back = admin_url('options-general.php?page=hsp-bcn#pis');
    $msg = 'hsp_bcn_pi_msg_' . get_current_user_id();
    if ($login === '' || username_exists($login)) {
        set_transient($msg, array('err' => $login === '' ? hsp_bcn_t('Bitte einen Namen eingeben.', 'Please enter a name.') : hsp_bcn_t('Diesen Benutzer gibt es schon.', 'This user exists already.')), 300);
        wp_safe_redirect($back);
        exit;
    }
    $host = wp_parse_url(home_url(), PHP_URL_HOST);
    $uid = wp_insert_user(array('user_login' => $login, 'user_pass' => wp_generate_password(32, true, true),
                                'user_email' => $login . '@hesperosdx.invalid', 'display_name' => $login,
                                'role' => 'hsp_bcn_melder', 'description' => 'Hesperos DX – sendet Baken (' . $host . ')'));
    if (is_wp_error($uid)) {
        set_transient($msg, array('err' => $uid->get_error_message()), 300);
        wp_safe_redirect($back);
        exit;
    }
    $pw = class_exists('WP_Application_Passwords') ? WP_Application_Passwords::create_new_application_password($uid, array('name' => 'Hesperos DX')) : null;
    if (!$pw || is_wp_error($pw)) {
        set_transient($msg, array('err' => sprintf(hsp_bcn_t('Benutzer angelegt, aber kein Anwendungspasswort möglich (WordPress-Seite ohne https?) – unter Benutzer → %s von Hand erzeugen.',
                                                             'User created, but no application password possible (site without https?) – create one by hand under Users → %s.'), $login)), 300);
    } else {
        set_transient($msg, array('login' => $login, 'pw' => $pw[0]), 300);
    }
    wp_safe_redirect($back);
    exit;
});

function hsp_bcn_settings_page()
{
    $o = hsp_bcn_opts();
    $idx = hsp_bcn_index();
    $stations = hsp_bcn_stations($idx);
    ?>
    <div class="wrap">
      <h1><?php echo esc_html(hsp_bcn_t('Hesperos DX Baken', 'Hesperos DX Beacons')); ?></h1>
      <p><?php echo esc_html(hsp_bcn_t('Kurzcode für eine Seite: [hesperos_baken] – Angaben: baken="alle|ncdxf|pool", monat="2026-12", station="DO1GMT".',
                                       'Shortcode for a page: [hesperos_baken] – options: baken="alle|ncdxf|pool", monat="2026-12", station="DO1GMT".')); ?></p>
      <p><?php echo esc_html(hsp_bcn_t('In Hesperos DX: Einstellungen → Dienste & Teilen → Webseite (WordPress) → Zugang eintragen und „Baken auf die Webseite“ anhaken.',
                                       'In Hesperos DX: Settings → Services & sharing → Website (WordPress) → enter the access and tick “Beacons to the website”.')); ?></p>
      <form method="post" action="options.php">
        <?php settings_fields('hsp_bcn'); ?>
        <table class="form-table">
          <tr><th><?php echo esc_html(hsp_bcn_t('Tabellen', 'Tables')); ?></th><td><select name="hsp_bcn_opts[tables]">
            <?php foreach (array('alle' => hsp_bcn_t('NCDXF und Pool', 'NCDXF and pool'), 'ncdxf' => 'NCDXF', 'pool' => hsp_bcn_t('nur Pool', 'pool only')) as $k => $l) : ?>
              <option value="<?php echo esc_attr($k); ?>" <?php selected($o['tables'], $k); ?>><?php echo esc_html($l); ?></option>
            <?php endforeach; ?></select></td></tr>
          <tr><th><?php echo esc_html(hsp_bcn_t('Erste Station', 'First station')); ?></th><td><select name="hsp_bcn_opts[station]">
            <option value=""><?php echo esc_html(hsp_bcn_t('keine – alle nach Name', 'none – all by name')); ?></option>
            <?php foreach ($stations as $k => $s) : ?>
              <option value="<?php echo esc_attr($k); ?>" <?php selected($o['station'], $k); ?>><?php echo esc_html($s['name']); ?></option>
            <?php endforeach; ?></select>
            <p class="description"><?php echo esc_html(hsp_bcn_t('Schicken mehrere Pis, zeigt die Seite alle Stationen nebeneinander – diese zuerst, die anderen nach Name; oben je Pi ein Steckbrief, der zur Station springt (nicht bei station="…" im Kurzcode).',
                                                                'If several Pis send, the page shows all stations side by side – this one first, the others by name; above, a profile per Pi that jumps to its station (not with station="…" in the shortcode).')); ?></p></td></tr>
          <tr><th><?php echo esc_html(hsp_bcn_t('Details', 'Details')); ?></th><td>
            <label><input type="checkbox" name="hsp_bcn_opts[h24]" value="1" <?php checked($o['h24'], 1); ?>> <?php echo esc_html(hsp_bcn_t('Letzte 24 Stunden', 'Last 24 hours')); ?></label><br>
            <label><input type="checkbox" name="hsp_bcn_opts[hours]" value="1" <?php checked($o['hours'], 1); ?>> <?php echo esc_html(hsp_bcn_t('Stundenprofil (UTC)', 'Hour profile (UTC)')); ?></label><br>
            <label><input type="checkbox" name="hsp_bcn_opts[days]" value="1" <?php checked($o['days'], 1); ?>> <?php echo esc_html(hsp_bcn_t('Tagesmittel', 'Daily means')); ?></label></td></tr>
          <tr><th><?php echo esc_html(hsp_bcn_t('Aussehen', 'Look')); ?></th><td>
            <label><input type="checkbox" name="hsp_bcn_opts[css]" value="1" <?php checked($o['css'], 1); ?>> <?php echo esc_html(hsp_bcn_t('Plugin-CSS benutzen (aus: nur das Theme)', 'Use the plugin CSS (off: theme only)')); ?></label>
            <p><textarea name="hsp_bcn_opts[custom_css]" rows="5" cols="60" placeholder=".hsp-bcn { --hsp-bcn-4: #0a7d2c; }"><?php echo esc_textarea($o['custom_css']); ?></textarea></p></td></tr>
        </table>
        <?php submit_button(); ?>
      </form>
      <h2 id="pis"><?php echo esc_html(hsp_bcn_t('Zugang für die Pis', 'Access for the Pis')); ?></h2>
      <p><?php echo esc_html(hsp_bcn_t('Jeder Pi braucht einen Benutzer mit Anwendungspasswort. Schickt ein Pi auch SSTV-Bilder, reicht sein Benutzer der SSTV-Galerie (Rolle SSTV-Melder). Für einen Pi, der nur Baken schickt: hier einen Benutzer mit der Rolle Baken-Melder anlegen – der darf nur Baken schicken. Sperren: unter Benutzer das Anwendungspasswort widerrufen.',
                                       'Every Pi needs a user with an application password. If a Pi sends SSTV images too, its SSTV gallery user (role SSTV reporter) is enough. For a Pi that only sends beacons: create a user with the role beacon reporter here – it may only send beacons. To block: revoke the application password under Users.')); ?></p>
      <?php $m = get_transient('hsp_bcn_pi_msg_' . get_current_user_id()); delete_transient('hsp_bcn_pi_msg_' . get_current_user_id()); ?>
      <?php if (!empty($m['pw'])) : ?>
        <div class="notice notice-success"><p><b><?php echo esc_html(sprintf(hsp_bcn_t('Benutzer %s angelegt.', 'User %s created.'), $m['login'])); ?></b>
          <?php echo esc_html(hsp_bcn_t('In Hesperos DX unter Einstellungen → Webseite (WordPress) eintragen – das Passwort erscheint nur jetzt:', 'Enter it in Hesperos DX under Settings → Website (WordPress) – the password is shown only now:')); ?></p>
          <p><?php echo esc_html(hsp_bcn_t('Benutzer', 'User')); ?>: <code><?php echo esc_html($m['login']); ?></code> · <?php echo esc_html(hsp_bcn_t('Anwendungspasswort', 'Application password')); ?>: <code style="font-size:1.1em"><?php echo esc_html($m['pw']); ?></code></p></div>
      <?php elseif (!empty($m['err'])) : ?>
        <div class="notice notice-error"><p><?php echo esc_html($m['err']); ?></p></div>
      <?php endif; ?>
      <?php $mel = get_users(array('role' => 'hsp_bcn_melder', 'fields' => array('ID', 'user_login'))); if ($mel) : ?>
        <p><?php echo esc_html(hsp_bcn_t('Vorhandene Baken-Melder:', 'Existing beacon reporters:')); ?> <?php echo implode(', ', array_map(function ($u) { return '<a href="' . esc_url(get_edit_user_link($u->ID)) . '">' . esc_html($u->user_login) . '</a>'; }, $mel)); // phpcs:ignore – maskiert ?></p>
      <?php endif; ?>
      <?php if (current_user_can('create_users')) : ?>
        <form method="post" action="<?php echo esc_url(admin_url('admin-post.php')); ?>">
          <input type="hidden" name="action" value="hsp_bcn_pi_user"><?php wp_nonce_field('hsp_bcn_pi_user'); ?>
          <p><label><?php echo esc_html(hsp_bcn_t('Name für den Pi', 'Name for the Pi')); ?> <input type="text" name="login" placeholder="<?php echo esc_attr(hsp_bcn_t('z. B. pi-verein', 'e.g. pi-club')); ?>" class="regular-text" required></label>
          <?php submit_button(hsp_bcn_t('Baken-Melder mit Anwendungspasswort anlegen', 'Create beacon reporter with application password'), 'secondary', 'submit', false); ?></p>
        </form>
      <?php endif; ?>
      <h2><?php echo esc_html(hsp_bcn_t('Eingegangen', 'Received')); ?></h2>
      <?php if (!$idx) : ?>
        <p><?php echo esc_html(hsp_bcn_t('Noch nichts – nach der nächsten Bakenrunde von Hesperos DX.', 'Nothing yet – after the next beacon round of Hesperos DX.')); ?></p>
      <?php else : ?>
        <ul><?php foreach (array_slice($idx, 0, 24) as $e) : ?>
          <li><?php echo esc_html($e['station'] . ' · ' . $e['month'] . ' · ' . date_i18n('Y-m-d H:i', $e['updated'])); ?></li>
        <?php endforeach; ?></ul>
      <?php endif; ?>
      <p><a href="<?php echo esc_url(HSP_BCN_HOME); ?>">Hesperos DX</a> · <?php echo esc_html(HSP_BCN_VERSION); ?></p>
    </div>
    <?php
}
