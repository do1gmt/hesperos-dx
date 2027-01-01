<?php
/**
 * Vorlage der Baken-Anzeige. Zum Anpassen ins Theme kopieren nach  <theme>/hesperosdx-baken/baken.php
 * Zur Verfügung: $ctx = array('d' => Monatsdaten, 'view' => array('ncdxf' => [...], 'pool' => [...], 'bands' => [...]),
 *                             'months' => [...], 'month' => 'JJJJ-MM', 'opts' => Einstellungen, 'en' => bool, 'csv' => URL,
 *                             'station' => Schlüssel der gezeigten Station, 'anchor' => Sprungziel (1.5.0, bei mehreren Pis),
 *                             'note' => Hinweis statt Daten im gewählten Monat (1.5.0))
 * Die Steckbriefe mehrerer Pis stehen seit 1.5.0 in templates/stations.php (einmal über allen Stationen).
 */
if (!defined('ABSPATH')) {
    exit;
}
$d = $ctx['d'];
$own = isset($d['station']['loc']) ? $d['station']['loc'] : '';       // 1.8.0: für die ungefähre Entfernung, steht schon im Steckbrief
$v = $ctx['view'];
$trend_any = false;                                            // 1.6.0: Pfeil in der Tabelle → Erklärung unten
$cell = function ($c) use ($d, &$trend_any) {
    if (!$c || empty($c['n'])) {
        return '<td class="hsp-bcn-cell hsp-bcn-0">–</td>';
    }
    $tr = hsp_bcn_trend($c, $d['generated']);
    $trend_any = $trend_any || $tr !== '';
    return '<td class="hsp-bcn-cell ' . esc_attr(hsp_bcn_cls($c)) . '"><b>' . esc_html(!empty($c['heard']) ? hsp_bcn_db($c['mean']) : '·') . $tr
         . '</b><small>' . esc_html($c['heard'] . '/' . $c['n']) . '</small></td>';
};
$station = $d['station']['name'] ?: $d['station']['call'];
$pi4_any = false;                                              // 1.3.0: PI4-Bake in der Tabelle → Erklärung unten
$cw_any = false;                                               // 1.7.0: CW-Kennung → Erklärung unten
$pi4_warn = false;                                             // 1.4.0: Zustandsmeldung → Erklärung zu ⚠
?>
<div class="hsp-bcn"<?php if (!empty($ctx['anchor'])) : ?> id="<?php echo esc_attr($ctx['anchor']); ?>"<?php endif; ?> data-month="<?php echo esc_attr($ctx['month']); ?>">
  <div class="hsp-bcn-head">
    <div class="hsp-bcn-title">
      <span class="hsp-bcn-station"><?php echo esc_html($station); ?></span>
      <span class="hsp-bcn-asof"><?php echo esc_html(hsp_bcn_t('Stand', 'As of')) . ' ' . esc_html(gmdate('Y-m-d H:i', $d['generated'])) . ' UTC'; ?></span>
    </div>
    <div class="hsp-bcn-tools">
      <?php if (count($ctx['months']) > 1) : ?>
        <form class="hsp-bcn-monthform" method="get">
          <?php foreach ($_GET as $k => $val) : if ($k === 'hsp_bcn_monat' || !is_scalar($val)) { continue; } ?>
            <input type="hidden" name="<?php echo esc_attr($k); ?>" value="<?php echo esc_attr(wp_unslash($val)); ?>">
          <?php endforeach; ?>
          <label><span class="hsp-bcn-sr"><?php echo esc_html(hsp_bcn_t('Monat', 'Month')); ?></span>
            <select name="hsp_bcn_monat" class="hsp-bcn-month">
              <?php foreach ($ctx['months'] as $m) : ?>
                <option value="<?php echo esc_attr($m); ?>" <?php selected($m, $ctx['month']); ?>><?php echo esc_html(date_i18n('F Y', strtotime($m . '-15'))); ?></option>
              <?php endforeach; ?>
            </select></label>
          <noscript><button type="submit" class="hsp-bcn-btn"><?php echo esc_html(hsp_bcn_t('zeigen', 'show')); ?></button></noscript>
        </form>
      <?php else : ?>
        <span class="hsp-bcn-monthname"><?php echo esc_html(date_i18n('F Y', strtotime($ctx['month'] . '-15'))); ?></span>
      <?php endif; ?>
      <a class="hsp-bcn-csv hsp-bcn-btn" href="<?php echo esc_url($ctx['csv']); ?>" download><?php echo esc_html(hsp_bcn_t('↓ Monat als CSV', '↓ Month as CSV')); ?></a>
      <a class="hsp-bcn-csv hsp-bcn-btn" href="<?php echo esc_url(add_query_arg('hsp_bcn_csv', 'tage', $ctx['csv'])); ?>" title="<?php echo esc_attr(hsp_bcn_t('Baken untereinander, Tage nach rechts – für Excel und LibreOffice', 'Beacons as rows, days as columns – for Excel and LibreOffice')); ?>" download><?php echo esc_html(hsp_bcn_t('↓ Tagestabelle', '↓ Day table')); ?></a>
    </div>
  </div>

  <?php if (!empty($ctx['note'])) : ?><p class="hsp-bcn-note"><?php echo esc_html($ctx['note']); ?></p><?php endif; ?>
  <div class="hsp-bcn-cards<?php echo $v['ncdxf'] && $v['pool'] ? ' hsp-bcn-two' : ''; ?>">
  <?php if ($v['ncdxf']) : $t_nc = hsp_bcn_t('Internationales Bakennetz NCDXF/IARU', 'International Beacon Project NCDXF/IARU'); ?>
    <section class="hsp-bcn-card">
      <h3 class="hsp-bcn-h"><?php echo esc_html($t_nc); ?> <small><?php echo esc_html(sprintf(hsp_bcn_t('%1$d Baken · %2$d Bänder', '%1$d beacons · %2$d bands'), count($v['ncdxf']), count($v['bands']))); ?></small></h3>
      <div class="hsp-bcn-wrap"><table class="hsp-bcn-matrix" aria-label="<?php echo esc_attr($t_nc); ?>">
        <thead><tr><th scope="col"><?php echo esc_html(hsp_bcn_t('Bake', 'Beacon')); ?></th>
          <?php foreach ($v['bands'] as $b) : ?><th scope="col" class="hsp-bcn-bandcol"><?php echo esc_html(hsp_bcn_band_label($b)); ?></th><?php endforeach; ?></tr></thead>
        <tbody>
        <?php foreach ($v['ncdxf'] as $b) : $c = isset($d['cells'][$b['call']]) ? $d['cells'][$b['call']] : array(); ?>
          <tr class="hsp-bcn-row<?php echo $b['off'] ? ' hsp-bcn-off' : ''; ?>" data-call="<?php echo esc_attr($b['call']); ?>" tabindex="0" aria-expanded="false">
            <th scope="row"><b><?php echo esc_html($b['call']); ?></b><small><?php echo esc_html(trim((isset($b['place']) ? $b['place'] : '') . ' · ' . ($ctx['en'] ? (isset($b['country_en']) ? $b['country_en'] : '') : (isset($b['country']) ? $b['country'] : '')), ' ·')
                . ($b['off'] ? hsp_bcn_t(' · außer Betrieb', ' · off the air') : '')); ?></small><?php if (($km = hsp_bcn_km($own, isset($b['loc']) ? $b['loc'] : '')) !== '') : ?><small class="hsp-bcn-km"><?php echo esc_html($km); ?></small><?php endif; ?></th>
            <?php foreach ($v['bands'] as $band) { echo $cell(isset($c[$band]) ? $c[$band] : null); } // phpcs:ignore – oben maskiert ?>
          </tr>
        <?php endforeach; ?>
        </tbody>
      </table></div>
    </section>
  <?php endif; ?>

  <?php if ($v['pool']) : $t_pool = hsp_bcn_t('Weitere Baken', 'More beacons'); ?>
    <section class="hsp-bcn-card">
      <h3 class="hsp-bcn-h"><?php echo esc_html($t_pool); ?> <small><?php echo esc_html(sprintf(hsp_bcn_t('%d Baken', '%d beacons'), count(array_unique(array_column($v['pool'], 'call'))))); ?></small></h3>
      <div class="hsp-bcn-wrap"><table class="hsp-bcn-matrix hsp-bcn-pool" aria-label="<?php echo esc_attr($t_pool); ?>">
        <thead><tr><th scope="col"><?php echo esc_html(hsp_bcn_t('Bake', 'Beacon')); ?></th><th scope="col" class="hsp-bcn-bandcol"><?php echo esc_html(hsp_bcn_t('Band', 'Band')); ?></th>
          <th scope="col" class="hsp-bcn-bandcol"><?php echo esc_html(hsp_bcn_t('Monat', 'Month')); ?></th></tr></thead>
        <tbody>
        <?php foreach ($v['pool'] as $b) : $band = isset($b['band']) ? $b['band'] : ''; $c = isset($d['cells'][$b['call']][$band]) ? $d['cells'][$b['call']][$band] : null;
              $p4 = isset($d['details'][$b['call']][$band]['pi4']) ? $d['details'][$b['call']][$band]['pi4'] : null; $cw = isset($d['details'][$b['call']][$band]['cw']) ? $d['details'][$b['call']][$band]['cw'] : null; $cw_any = $cw_any || $cw; $pi4_any = $pi4_any || $p4 || (isset($b['mgm']) && $b['mgm'] === 'PI4'); $pi4_warn = $pi4_warn || ($p4 && !empty($p4['status'])); ?>
          <tr class="hsp-bcn-row<?php echo $b['gone'] ? ' hsp-bcn-off' : ''; ?>" data-call="<?php echo esc_attr($b['call']); ?>" tabindex="0" aria-expanded="false">
            <th scope="row"><b><?php echo esc_html($b['call']); ?></b><?php echo hsp_bcn_pi4_badge($b, $p4) . hsp_bcn_cw_badge($cw) . hsp_bcn_pi4_warn($p4); // phpcs:ignore – in den Funktionen maskiert ?><?php if (!empty($b['qth']) || !empty($b['loc'])) : ?><small><?php echo esc_html(trim((isset($b['qth']) ? $b['qth'] : '') . (!empty($b['loc']) ? ' · ' . $b['loc'] : '') . (($km = hsp_bcn_km($own, isset($b['loc']) ? $b['loc'] : '')) !== '' ? ' · ' . $km : ''), ' ·')); ?></small><?php endif; ?></th>
            <td class="hsp-bcn-band-td"><?php echo esc_html(hsp_bcn_band_label($band)); ?><?php if (!empty($b['f'])) : ?><small><?php echo esc_html(hsp_bcn_mhz($b['f'])); ?></small><?php endif; ?></td>
            <?php echo $cell($c); // phpcs:ignore – oben maskiert ?>
          </tr>
        <?php endforeach; ?>
        </tbody>
      </table></div>
    </section>
  <?php endif; ?>
  </div>

  <p class="hsp-bcn-legend"><span class="hsp-bcn-scale" aria-hidden="true"><span class="hsp-bcn-1">&lt; 10</span><span class="hsp-bcn-2">10–15</span><span class="hsp-bcn-3">15–20</span><span class="hsp-bcn-4">≥ 20 dB</span></span>
    <?php echo esc_html(hsp_bcn_t('Zahl = Mittel der Tagesmittel in dB über dem Rauschen (nur gehörte Messungen), darunter wie oft gehört. Eine Bake antippen zeigt mehr.',
                                  'Number = mean of the daily means in dB above the noise (heard measurements only), below it how often heard. Tap a beacon for more.')); ?>
    <?php if ($trend_any) : ?><span class="hsp-bcn-pi4-note"><span class="hsp-bcn-tr hsp-bcn-tr-up">↑</span> <span class="hsp-bcn-tr hsp-bcn-tr-down">↓</span> <?php echo esc_html(hsp_bcn_t('= zurzeit mindestens 3 dB stärker oder schwächer als in den sieben Tagen davor, → wie sonst.',
                                  '= at the moment at least 3 dB stronger or weaker than in the seven days before, → as usual.')); ?></span><?php endif; ?>
    <?php if ($pi4_any) : ?><span class="hsp-bcn-pi4-note"><span class="hsp-bcn-pi4 hsp-bcn-pi4-ok">PI4 ✓</span> <?php echo esc_html(hsp_bcn_t('= Rufzeichen in der PI4-Aussendung erkannt, nicht nur der Träger gehört.',
                                  '= call sign decoded in the PI4 transmission, not just the carrier heard.')); ?></span><?php endif; ?>
    <?php if ($cw_any) : ?><span class="hsp-bcn-pi4-note"><span class="hsp-bcn-pi4 hsp-bcn-pi4-ok">CW ✓</span> <?php echo esc_html(hsp_bcn_t('= Rufzeichen in der CW-Kennung erkannt, es war also wirklich die Bake. Graues CW = Signal gehört, Rufzeichen nicht erkannt; das kann auch eine Störung sein.',
                                  '= call sign decoded in the CW ident, so it really was the beacon. Grey CW = signal heard, call sign not decoded; it may also be interference.')); ?></span><?php endif; ?>
    <?php if ($pi4_warn) : ?><span class="hsp-bcn-pi4-note"><span class="hsp-bcn-pi4 hsp-bcn-pi4-warn">⚠</span> <?php echo esc_html(hsp_bcn_t('= Bake meldet in PI4 einen Zustand (z. B. GPS-Fehler) – antippen zeigt ihn.',
                                  '= the beacon reports a state in PI4 (e.g. GPS error) – tap it to see it.')); ?></span><?php endif; ?></p>
  <script type="application/json" class="hsp-bcn-data"><?php echo hsp_bcn_json_for_js($ctx); // phpcs:ignore – JSON mit maskierten Zeichen ?></script>
</div>
