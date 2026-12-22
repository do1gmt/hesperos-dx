<?php
/**
 * Steckbriefe aller Stationen (1.5.0) – einmal über den Stationen, jede Karte springt zu ihrer Station auf derselben
 * Seite. Zum Anpassen ins Theme kopieren nach  <theme>/hesperosdx-baken/stations.php
 * Zur Verfügung: $cards = [{key, st (Steckbrief), first, updated, url (#Sprungziel)}], $rx_label($empfänger).
 */
if (!defined('ABSPATH')) {
    exit;
}
?>
    <nav class="hsp-bcn-stations" aria-label="<?php echo esc_attr(hsp_bcn_t('Stationen', 'Stations')); ?>">
      <?php foreach ($cards as $c) : $s = $c['st']; $last = !empty($s['last']) ? $s['last'] : $c['updated']; ?>
        <a class="hsp-bcn-st" href="<?php echo esc_attr($c['url']); ?>">
          <span class="hsp-bcn-st-name"><?php echo esc_html(!empty($s['name']) ? $s['name'] : (isset($s['call']) ? $s['call'] : '')); ?><?php if (!empty($s['call']) && !empty($s['name'])) : ?> <small><?php echo esc_html($s['call']); ?></small><?php endif; ?></span>
          <?php if (!empty($s['site'])) : ?><span class="hsp-bcn-st-site"><?php echo esc_html($s['site']); ?></span><?php endif; ?>
          <?php if (!empty($s['loc'])) : ?><span class="hsp-bcn-st-row">Locator <?php echo esc_html($s['loc']); ?></span><?php endif; ?>
          <?php if (!empty($s['receivers']) || !empty($s['bands'])) : ?><span class="hsp-bcn-st-row"><?php echo esc_html(implode(' · ', array_filter(array(
              implode(', ', array_map($rx_label, isset($s['receivers']) ? $s['receivers'] : array())),
              implode(', ', array_map('hsp_bcn_band_label', isset($s['bands']) ? $s['bands'] : array())))))); ?></span><?php endif; ?>
          <span class="hsp-bcn-st-row hsp-bcn-st-muted"><?php echo esc_html(($last ? hsp_bcn_t('letzte Messung ', 'last measurement ') . gmdate('Y-m-d H:i', $last) . ' UTC · ' : '')
              . hsp_bcn_t('Daten seit ', 'data since ') . date_i18n('F Y', strtotime($c['first'] . '-15'))); ?></span>
        </a>
      <?php endforeach; ?>
    </nav>
