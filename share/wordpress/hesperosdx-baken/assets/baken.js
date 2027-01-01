/* Hesperos DX Baken – Antippen einer Bake klappt darunter die Details auf (je Band Mittel, bestes, wie oft gehört,
   zuletzt gehört, PI4 (1.3.0), letzte 24 Stunden (1.6.0), Stundenprofil UTC, Tagesmittel); nochmal antippen oder „▲ zuklappen“ klappt sie zu, die Zeile bleibt
   im Bild. Monatswahl lädt die Seite mit dem gewählten Monat. Ohne JavaScript bleibt die Matrix lesbar.
   1.5.0: mehrere Stationen nebeneinander – jede ist ein eigener Block mit eigenen Daten. */
(function () {
  'use strict';
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; });
  }
  function init(box) {
    if (box.classList.contains('hsp-bcn-multi')) return;          // 1.5.0: Rahmen um mehrere Stationen – jede für sich
    var el = box.querySelector('script.hsp-bcn-data');
    if (!el) return;
    var D;
    try { D = JSON.parse(el.textContent); } catch (e) { return; }
    var EN = !!D.en;
    var T = function (de, en) { return EN ? en : de; };
    var num = function (v) { return v == null ? '–' : (EN ? v.toFixed(1) : v.toFixed(1).replace('.', ',')); };
    var PI4ST = { UNLOCK: ['etwas nicht eingerastet', 'something unlocked'], VCOULK: ['VCO nicht eingerastet', 'VCO unlocked'],   // 1.4.0
      GPSERR: ['GPS-Fehler', 'GPS error'], ERROR: ['Bake meldet Fehler', 'beacon in error'], PROTEC: ['Schutzmodus', 'protected mode'],
      INTRUD: ['Eindringen am Standort', 'intrusion at the site'] };
    var dbi = function (v) { return (v < 0 ? '−' : '') + Math.abs(Math.round(v)); };   // PI4-Wert: ganze dB, echtes Minus
    var band = function (b) { return String(b).replace(/^(\d+)(c?m)$/, '$1 $2'); };
    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    var when = function (t) { var d = new Date(t * 1000); return d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate()) + ' ' + pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes()) + ' UTC'; };
    var sel = box.querySelector('select.hsp-bcn-month');
    if (sel) sel.addEventListener('change', function () { sel.form.submit(); });

    function detailHtml(call, cols) {
      var b = D.info[call] || {}, det = D.details[call] || {}, cells = D.cells[call] || {};
      var head = '<b>' + esc(call) + '</b>' + (b.place || b.qth ? ' – ' + esc(b.place || b.qth) : '') + (b.kind === 'ncdxf' && (EN ? b.country_en : b.country) ? ', ' + esc(EN ? b.country_en : b.country) : '')
        + (b.loc ? ' · Locator ' + esc(b.loc) : '') + (b.km ? ' · ' + esc(b.km) : '') + (b.mhz && b.mhz.length ? ' · ' + esc(b.mhz.join(' / ')) + ' MHz' : '')
        + (b.off ? T(' · laut NCDXF außer Betrieb', ' · off the air according to NCDXF') : '') + (b.gone ? T(' · nicht mehr im Pool', ' · no longer in the pool') : '');
      var bands = Object.keys(det);
      var body = bands.map(function (bd) {
        var v = det[bd] || {}, c = cells[bd] || {}, days = v.days || [];
        var hd = 0, n = 0, means = [];
        days.forEach(function (x) { hd += x.heard || 0; n += x.n || 0; if (x.mean != null) means.push(x.mean); });
        var avg = means.length ? means.reduce(function (a, x) { return a + x; }, 0) / means.length : null;
        var last = v.last_heard ? T('zuletzt gehört ', 'last heard ') + when(v.last_heard.t) + ' (' + num(v.last_heard.snr) + ' dB)' : T('noch nicht gehört', 'not heard yet');
        var out = '<div class="hsp-bcn-band"><b>' + esc(band(bd)) + '</b> · ' + (avg != null ? T('Mittel ', 'mean ') + num(avg) + ' dB' : T('kein Mittel', 'no mean'))
          + (c.best != null ? T(' · bestes ', ' · best ') + num(c.best) + ' dB' : '') + T(' · gehört ', ' · heard ') + hd + T(' von ', ' of ') + n + ' · ' + esc(last);
        if (v.cw && v.cw.n) {                    // 1.7.0: CW-Kennung
          out += '<div class="hsp-bcn-pi4line"><span class="hsp-bcn-pi4' + (v.cw.found ? ' hsp-bcn-pi4-ok">CW ✓' : '">CW') + '</span> ' + (v.cw.found
            ? T('Rufzeichen erkannt in ', 'call sign decoded in ') + v.cw.found + T(' von ', ' of ') + v.cw.n + T(' gehörten Messungen', ' heard measurements')
              + (v.cw.wpm ? ' · ' + v.cw.wpm + T(' WpM', ' wpm') : '') + (v.cw.last ? T(' · zuletzt ', ' · last ') + when(v.cw.last) : '')
            : T('Signal gehört, Rufzeichen nicht erkannt – kann auch eine Störung sein (', 'signal heard, call sign not decoded – may also be interference (') + v.cw.n + (v.cw.n === 1 ? T(' Messung)', ' measurement)') : T(' Messungen)', ' measurements)'))) + '</div>';
        }
        if (v.pi4 && v.pi4.n) {                  // 1.3.0: PI4-Bake
          out += '<div class="hsp-bcn-pi4line">' + (v.pi4.found
            ? '<span class="hsp-bcn-pi4 hsp-bcn-pi4-ok">PI4 ✓</span> ' + T('Rufzeichen erkannt in ', 'call sign decoded in ') + v.pi4.found + T(' von ', ' of ') + v.pi4.n + T(' Minuten', ' minutes')
              + (v.pi4.best != null ? T(' · bestes ', ' · best ') + dbi(v.pi4.best) + T(' dB (2,5 kHz)', ' dB (2.5 kHz)') : '') + (v.pi4.last ? T(' · zuletzt ', ' · last ') + when(v.pi4.last) : '')
            : '<span class="hsp-bcn-pi4">PI4</span> ' + T('Rufzeichen noch nicht erkannt (', 'call sign not decoded yet (') + v.pi4.n + (v.pi4.n === 1 ? T(' Minute gehört)', ' minute listened)') : T(' Minuten gehört)', ' minutes listened)'))) + '</div>';
          if (v.pi4.status && v.pi4.status.length) {   // 1.4.0: Zustandsmeldungen
            out += '<div class="hsp-bcn-pi4line hsp-bcn-pi4-st"><span class="hsp-bcn-pi4 hsp-bcn-pi4-warn">⚠</span> ' + T('Bake meldet ', 'beacon reports ')
              + v.pi4.status.map(function (x) { var s = PI4ST[x.code]; return esc((s ? (EN ? s[1] : s[0]) : x.code) + ' (/ ' + x.code + ') · ' + when(x.t)); }).join(' · ') + '</div>';
          }
        }
        if (D.h24 && v.h24 && v.h24.length) {    // 1.6.0: die letzten 24 Stunden bis zum Stand, je Stunde ein Balken
          var end = Math.floor(D.gen / 3600) * 3600, by = {}, vals = [], hb = '', tr = c.trend;
          v.h24.forEach(function (x) { by[x[0]] = x; if (x[1] != null) vals.push(x[1]); });
          var top = Math.max.apply(null, [10].concat(vals));
          for (var i = 23; i >= 0; i--) {
            var t0 = end - i * 3600, y = by[t0], hh = new Date(t0 * 1000).getUTCHours();
            hb += '<span class="hsp-bcn-day' + (y ? ' hsp-bcn-day-on' : '') + '" title="' + when(t0) + ': '
              + (y ? (y[1] != null ? num(y[1]) + ' dB · ' : '') + y[2] + '/' + y[3] : T('keine Messung', 'no measurement')) + '">'
              + (y ? '<i style="height:' + (y[1] != null ? Math.max(3, Math.round(y[1] / top * 46)) : 1) + 'px' + (y[1] == null ? ';opacity:.25' : '') + '"></i>' : '') + '<small>' + hh + '</small></span>';
          }
          out += '<div>' + T('Letzte 24 Stunden (UTC, bis ', 'Last 24 hours (UTC, until ') + when(D.gen).replace(' UTC', '') + ')'
            + (vals.length ? ' · ' + (vals.length > 1 ? num(Math.min.apply(null, vals)) + T(' bis ', ' to ') + num(Math.max.apply(null, vals)) : num(vals[0])) + ' dB' : T(' · nicht gehört', ' · not heard'))
            + '</div><div class="hsp-bcn-days hsp-bcn-h24">' + hb + '</div>'
            + (tr ? '<div>' + (tr.dir > 0 ? '↑ ' : tr.dir < 0 ? '↓ ' : '→ ') + (tr.now == null ? T('zurzeit nicht zu hören, sonst meist', 'not heard at the moment, usually it is')
              : T('zurzeit ', 'now ') + num(tr.now) + T(' dB, sieben Tage davor ', ' dB, the seven days before ') + num(tr.ref) + ' dB') + '</div>' : '');
        }
        if (D.hours) {
          var hrs = '';
          for (var h = 0; h < 24; h++) {
            var o = (v.hours || {})[String(h)], a = o && o.heard ? Math.min(1, 0.15 + (o.mean || 0) / 30) : 0;
            hrs += '<span title="' + pad(h) + ' UTC: ' + (o ? (o.heard ? num(o.mean) + ' dB, ' : '') + o.heard + '/' + o.n : '–') + '"' + (a ? ' style="background:color-mix(in srgb, var(--hsp-bcn-accent, #2e9e43) ' + Math.round(a * 100) + '%, transparent)"' : '') + '></span>';
          }
          out += '<div>' + T('Stunden (UTC) 0 … 23, Mittel des Monats', 'Hours (UTC) 0 … 23, mean of the month') + '</div><div class="hsp-bcn-hours">' + hrs + '</div>';
        }
        if (D.days && days.length) {
          var maxm = Math.max.apply(null, [30].concat(means));
          // 1.5.2: der ganze Monat als Achse, jeder Balken über seinem Tag; Tage ohne Messung bleiben leer
          var ym = String(days[0].day).slice(0, 7), byDay = {}, len = new Date(Date.UTC(+ym.slice(0, 4), +ym.slice(5, 7), 0)).getUTCDate(), bars = '';
          days.forEach(function (x) { byDay[String(x.day)] = x; });
          for (var dn = 1; dn <= len; dn++) {
            var x = byDay[ym + '-' + pad(dn)];
            bars += '<span class="hsp-bcn-day' + (x ? ' hsp-bcn-day-on' : '') + '" title="' + esc(ym) + '-' + pad(dn) + ': '
              + (x ? (x.mean != null ? num(x.mean) + ' dB · ' : '') + x.heard + '/' + x.n : T('keine Messung', 'no measurement')) + '">'
              + (x ? '<i style="height:' + (x.mean != null ? Math.max(3, Math.round(x.mean / maxm * 34)) : 1) + 'px' + (x.mean == null ? ';opacity:.25' : '') + '"></i>' : '') + '<small>' + dn + '</small></span>';
          }
          out += '<div>' + T('Tagesmittel', 'Daily means') + '</div><div class="hsp-bcn-days" style="grid-template-columns:repeat(' + len + ',minmax(0,1fr))">' + bars + '</div>';
        }
        return out + '</div>';
      }).join('') || '<p>' + T('In diesem Monat noch keine Messungen.', 'No measurements in this month yet.') + '</p>';
      return '<tr class="hsp-bcn-detail" data-for="' + esc(call) + '"><td colspan="' + cols + '"><div class="hsp-bcn-dhead"><div>' + head + '</div>'
        + '<button type="button" class="hsp-bcn-close">' + T('▲ zuklappen', '▲ collapse') + '</button></div>' + body + '</td></tr>';
    }
    function close(tr, keep) {
      var row = tr.previousElementSibling;
      tr.parentNode.removeChild(tr);
      if (row) {
        row.setAttribute('aria-expanded', 'false');
        if (keep && row.getBoundingClientRect().top < 0 && row.scrollIntoView) row.scrollIntoView({ block: 'nearest' });   // Zeile bleibt im Bild
      }
    }
    function toggle(row) {
      var next = row.nextElementSibling;
      if (next && next.classList.contains('hsp-bcn-detail')) { close(next, false); return; }
      var open = box.querySelector('tr.hsp-bcn-detail');
      if (open) close(open, false);
      row.insertAdjacentHTML('afterend', detailHtml(row.getAttribute('data-call'), row.children.length));
      row.setAttribute('aria-expanded', 'true');
    }
    box.addEventListener('click', function (e) {
      var c = e.target.closest('.hsp-bcn-close');
      if (c) { close(c.closest('tr.hsp-bcn-detail'), true); return; }
      if (e.target.closest('tr.hsp-bcn-detail, a, button, select, input')) return;
      var row = e.target.closest('tr.hsp-bcn-row');
      if (row) toggle(row);
    });
    box.addEventListener('keydown', function (e) {
      var row = e.target.closest && e.target.closest('tr.hsp-bcn-row');
      if (row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggle(row); }
    });
  }
  function all() { Array.prototype.forEach.call(document.querySelectorAll('.hsp-bcn'), init); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', all); else all();
})();
