/* Hesperos DX – Karten verschieben und einklappen, gespeichert im Ansicht-Profil auf dem Pi (PC und Handy
 * unabhängig, web/prefs.js gleicht den Browser-Speicher mit dem Pi ab).
 * Griff ⠿ oben rechts an jeder Karte: ziehen (Maus oder Finger), oder antippen und mit ↑/↓ verschieben.
 * ▾ klappt eine Karte ein. Anordnung zurücksetzen: Einstellungen → Station → Anordnung.
 */
(function () {
  'use strict';
  var KEY = 'layout.v1';
  var EN = (document.documentElement.lang || '').indexOf('en') === 0;
  var T = function (de, en) { return (window.I18N && I18N.lang === 'en') || EN ? en : de; };
  function load() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } }
  function save(st) { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) { /* Speicher gesperrt: gilt bis zum Neuladen */ } }
  var state = load();
  state.order = state.order || {};
  state.folded = state.folded || [];
  // Breite der Karten (1.8.91): halb (zweispaltig, Spalte durch Ziehen) oder voll (⤢). Am PC (ab 960 px) besteht der
  // Kartenbereich eines Reiters aus Abschnitten: volle Karte über die ganze Breite oder zweispaltiger Block. state.lay je
  // Reiter: [{f: id} | {c: [[ids links], [ids rechts]]}]; state.home: Spalte einer Karte (für schmale Fenster/Handy).
  state.lay = state.lay || {};
  state.full = state.full || [];
  state.home = state.home || {};
  var WIDE = function () { return !!(window.matchMedia && window.matchMedia('(min-width: 960px)').matches); };
  // Vorgabe (1.8.38, nach Toms Arbeitsweise): selten gebrauchte Karten zugeklappt – ihr Kurzzustand steht dann in der
  // Überschrift, ein roter Rand zeigt, wenn sie Aufmerksamkeit brauchen. Einmal je Ansicht-Profil; was danach auf-
  // oder zugeklappt wird, bleibt. „Anordnung zurücksetzen“ stellt diese Vorgabe wieder her.
  var DEFAULT_FOLDED = ['panel-sstvev', 'panel-sched', 'panel-eibi', 'panel-eibiscan', 'panel-runs', 'panel-live-1',
                        'panel-psk', 'panel-wifi', 'panel-cleanup', 'panel-sticks', 'panel-sysupd', 'panel-backup',
                        'panel-satprio'];
  if ((state.dv || 0) < 1) {
    DEFAULT_FOLDED.forEach(function (id) { if (state.folded.indexOf(id) < 0) state.folded.push(id); });
    state.dv = 1;
    save(state);
  }
  if (state.dv < 2) {             // 1.8.219: Satelliten-Prioritäten (auf dem Handy über 3 m lang, selten geändert) einmal zu
    if (state.folded.indexOf('panel-satprio') < 0) state.folded.push('panel-satprio');
    state.dv = 2;
    save(state);
  }

  // Bereiche, in denen Karten liegen: die Spalten eines Reiters, sonst der Reiter selbst
  function containers() {
    var out = [];
    document.querySelectorAll('section.view').forEach(function (v) {
      var blocks = v.querySelectorAll(':scope > .two-col');
      var cols = blocks.length === 1 ? blocks[0].querySelectorAll(':scope > .col') : [];   // mehrere Abschnitte: state.lay
      Array.prototype.forEach.call(cols, function (c, i) { c.dataset.lkey = v.dataset.view + '-col' + i; c.dataset.lview = v.dataset.view; out.push(c); });
      v.dataset.lkey = v.dataset.view + '-root'; v.dataset.lview = v.dataset.view; out.push(v);
    });
    return out;
  }
  function panelsOf(c) { return Array.prototype.filter.call(c.children, function (x) { return x.classList && x.classList.contains('panel') && x.id; }); }
  function viewOf(el) { var v = el.closest('section.view'); return v ? v.dataset.view : ''; }

  // gespeicherte Anordnung herstellen (unbekannte Kennungen übergehen, neue Karten bleiben, wo sie sind)
  function restore() {
    var conts = containers(), byKey = {};
    conts.forEach(function (c) { byKey[c.dataset.lkey] = c; });
    Object.keys(state.order).forEach(function (k) {
      var c = byKey[k]; if (!c) return;
      var root = k.slice(-5) === '-root', want = [];
      state.order[k].forEach(function (id) {
        var p = document.getElementById(id);
        if (!p || !p.classList.contains('panel') || viewOf(p) !== c.dataset.lview) return;
        if (root ? p.parentElement !== c : !p.parentElement.classList.contains('col')) return;   // nicht zwischen Ebenen
        if (want.indexOf(p) < 0) want.push(p);
      });
      // Karten, die in der gespeicherten Anordnung fehlen (neu nach einem Update), kommen dahinter in ihrer Reihenfolge
      var cur = panelsOf(c);
      cur.forEach(function (p) { if (want.indexOf(p) < 0) want.push(p); });
      // nur die Plätze der Karten neu belegen – andere Teile des Reiters (Spalten, Sprungleiste) bleiben, wo sie sind.
      // Vorher hängte appendChild die Karten ans Ende: „Hinweise“ rutschte unter die Spalten und ließ sich nicht zurückziehen.
      var marks = cur.map(function (p) { var m = document.createComment('slot'); c.insertBefore(m, p); return m; });
      var last = null;
      marks.forEach(function (m, i) { var p = want[i]; if (p) { c.insertBefore(p, m); last = p; } m.remove(); });
      // Karten, die aus der anderen Spalte hierher gezogen wurden, haben hier noch keinen Platz: dahinter einreihen.
      // Vorher fielen sie weg und landeten nach dem Neuladen wieder in ihrer alten Spalte.
      for (var i = marks.length; i < want.length; i++) {
        if (last) last.after(want[i]); else c.appendChild(want[i]);
        last = want[i];
      }
    });
    state.folded.forEach(function (id) { var p = document.getElementById(id); if (p) p.classList.add('folded'); });
    if (WIDE()) document.querySelectorAll('section.view').forEach(function (v) { if (state.lay[v.dataset.view]) build(v, state.lay[v.dataset.view], true); });
  }

  // ---------- Abschnitte: volle und halbe Karten (1.8.91) ----------
  function blocksOf(v) { return Array.prototype.slice.call(v.querySelectorAll(':scope > .two-col')); }
  function isFull(id) { return state.full.indexOf(id) >= 0; }
  function home(id) { return state.home[id] === 1 ? 1 : 0; }
  // Abschnitte aus dem, was gerade im Dokument steht: volle Karten teilen einen zweispaltigen Block an ihrer Höhe,
  // aufeinanderfolgende zweispaltige Blöcke werden eins (eine halb gestellte Karte reiht sich so wieder ein)
  function readSegs(v) {
    var segs = [];
    function half(ci, p) { var l = segs[segs.length - 1]; if (!l || l.f) { l = { c: [[], []] }; segs.push(l); } l.c[ci].push(p.id); state.home[p.id] = ci; }
    blocksOf(v).forEach(function (b) {
      var cols = b.querySelectorAll(':scope > .col');
      if (b.classList.contains('lay-full')) {
        panelsOf(cols[0]).forEach(function (p) { if (isFull(p.id)) segs.push({ f: p.id }); else half(home(p.id), p); });
        return;
      }
      var items = [];
      Array.prototype.forEach.call(cols, function (c, ci) { panelsOf(c).forEach(function (p, i) {
        state.home[p.id] = ci;                                   // Spalte merken – auch für Karten, die gerade breit werden
        items.push({ p: p, ci: ci, i: i, top: p.getBoundingClientRect().top, vis: !!p.offsetParent }); }); });
      var fulls = items.filter(function (x) { return isFull(x.p.id); }).sort(function (a, b) { return (a.vis ? a.top : 1e9) - (b.vis ? b.top : 1e9) || a.i - b.i; });
      var rest = items.filter(function (x) { return !isFull(x.p.id); }), used = [];
      fulls.forEach(function (f) {
        rest.forEach(function (x) {
          // darüber: in derselben Spalte davor; in der anderen Spalte sichtbar höher (unsichtbare bleiben darunter)
          if (used.indexOf(x) < 0 && (x.ci === f.ci ? x.i < f.i : x.vis && f.vis && x.top < f.top)) { used.push(x); half(x.ci, x.p); }
        });
        segs.push({ f: f.p.id });
      });
      rest.forEach(function (x) { if (used.indexOf(x) < 0) half(x.ci, x.p); });
    });
    return segs.filter(function (s) { return s.f || s.c[0].length || s.c[1].length; });
  }
  function mkBlock(full) {
    var b = document.createElement('div'); b.className = 'two-col' + (full ? ' lay-full one-col' : ' lay-half');
    for (var i = 0; i < (full ? 1 : 2); i++) { var c = document.createElement('div'); c.className = 'col'; b.appendChild(c); }
    return b;
  }
  // Abschnitte herstellen (wide) – sonst ein Block wie früher, jede Karte in ihrer Spalte (schmales Fenster, Handy)
  function build(v, segs, wide) {
    var old = blocksOf(v); if (!old.length) return;
    var all = []; old.forEach(function (b) { b.querySelectorAll(':scope > .col > .panel[id]').forEach(function (p) { all.push(p); }); });
    var seen = [], out = [];
    segs.forEach(function (s) {
      if (s.f) { var p = document.getElementById(s.f); if (p && all.indexOf(p) >= 0 && seen.indexOf(p) < 0) { seen.push(p); out.push({ f: p }); } return; }
      var c = [[], []];
      s.c.forEach(function (l, ci) { l.forEach(function (id) { var q = document.getElementById(id); if (q && all.indexOf(q) >= 0 && seen.indexOf(q) < 0) { seen.push(q); c[ci].push(q); } }); });
      if (c[0].length || c[1].length) out.push({ c: c });
    });
    all.forEach(function (p) {                                  // neue Karten (nach einem Update): in ihre Spalte, hinten
      if (seen.indexOf(p) >= 0) return;
      var l = out[out.length - 1]; if (!l || l.f) { l = { c: [[], []] }; out.push(l); }
      var col = p.parentElement, ci = col && col.parentElement ? Array.prototype.indexOf.call(col.parentElement.children, col) : 0;
      l.c[ci === 1 ? 1 : 0].push(p);
    });
    var blocks = [];
    if (!wide) {
      var b = mkBlock(false), cs = b.children;
      out.forEach(function (s) { if (s.f) cs[home(s.f.id)].appendChild(s.f); else s.c.forEach(function (l, ci) { l.forEach(function (p) { cs[ci].appendChild(p); }); }); });
      blocks.push(b);
    } else {
      out.forEach(function (s) {
        var b = mkBlock(!!s.f);
        if (s.f) b.children[0].appendChild(s.f); else s.c.forEach(function (l, ci) { l.forEach(function (p) { b.children[ci].appendChild(p); }); });
        blocks.push(b);
      });
    }
    blocks.forEach(function (b) { old[0].before(b); });
    old.forEach(function (b) { b.remove(); });
    v.querySelectorAll('.panel[id]').forEach(function (p) { var w = p.querySelector(':scope > .panel-tools > .pt-wide'); if (w) wideBtn(p, w); });
  }
  function classicSegs(v) {
    var o = state.order;
    return [{ c: [o[v.dataset.view + '-col0'] || [], o[v.dataset.view + '-col1'] || []] }];
  }
  var wasWide = null;
  function relayout() {                                          // Fenster schmaler/breiter: Abschnitte oder ein Block
    var w = WIDE(); if (w === wasWide) return; wasWide = w;
    document.querySelectorAll('section.view').forEach(function (v) {
      if (!blocksOf(v).length) return;
      if (w && state.lay[v.dataset.view]) build(v, state.lay[v.dataset.view], true);
      else if (!w && blocksOf(v).length > 1) build(v, state.lay[v.dataset.view] || classicSegs(v), false);
    });
    document.dispatchEvent(new CustomEvent('layoutchange'));
  }
  function wideBtn(p, b) {
    var full = isFull(p.id);
    b.textContent = full ? '⤡' : '⤢';
    b.title = full ? T('Halbe Breite (zweispaltig)', 'Half width (two columns)') : T('Volle Breite – alles darunter rückt nach', 'Full width – everything below moves down');
    b.setAttribute('aria-label', b.title); b.setAttribute('aria-pressed', full ? 'true' : 'false');
    p.classList.toggle('lay-wide', full);
  }
  // Handy: auf manchen Reitern lösen sich die Spalten auf (.col mit display: contents) und CSS legt die Reihenfolge
  // mit „order“ fest – dort half Verschieben im Dokument nichts, die Karte blieb sichtbar stehen (bis 1.8.76).
  // Dann gilt eine eigene, flache Reihenfolge je Reiter („<reiter>-flat“ im Ansicht-Profil), gesetzt als style.order.
  function flatPanels(v) {
    if (!v) return [];
    var cols = v.querySelectorAll(':scope > .two-col > .col');
    if (!cols.length || getComputedStyle(cols[0]).display !== 'contents') return [];
    return Array.prototype.slice.call(v.querySelectorAll(':scope > .two-col > .col > .panel[id]'));
  }
  function flatOf(p) { var c = p.parentElement; return c && c.classList.contains('col') && getComputedStyle(c).display === 'contents'; }
  function visualList(v) {
    var ps = flatPanels(v);
    return ps.map(function (p, i) { return [Number(getComputedStyle(p).order) || 0, i, p]; })
      .sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }).map(function (x) { return x[2]; });
  }
  function setFlat(list) { list.forEach(function (p, i) { p.style.order = String(i + 1); }); }
  function applyFlat() {
    document.querySelectorAll('section.view').forEach(function (v) {
      var all = v.querySelectorAll(':scope > .two-col > .col > .panel[id]');
      var ps = flatPanels(v);
      if (!ps.length) { Array.prototype.forEach.call(all, function (p) { p.style.order = ''; }); return; }   // PC: Spalten
      var saved = state.order[v.dataset.view + '-flat'];
      if (!saved) return;                                           // Vorgabe aus dem CSS
      Array.prototype.forEach.call(all, function (p) { p.style.order = ''; });
      var cur = visualList(v), want = [];
      saved.forEach(function (id) { var p = document.getElementById(id); if (p && cur.indexOf(p) >= 0 && want.indexOf(p) < 0) want.push(p); });
      cur.forEach(function (p) { if (want.indexOf(p) < 0) want.push(p); });   // neue Karten dahinter
      setFlat(want);
    });
  }
  function remember() {
    // am PC: Abschnitte lesen, sauber neu aufbauen und die Spalten fürs schmale Fenster daraus ableiten
    if (WIDE()) document.querySelectorAll('section.view').forEach(function (v) {
      if (!blocksOf(v).length) return;
      var segs = readSegs(v), k = v.dataset.view;
      state.lay[k] = segs.map(function (x) { return x.f ? { f: x.f } : { c: x.c }; });
      build(v, segs, true);
      var c0 = [], c1 = [];
      segs.forEach(function (x) { if (x.f) (home(x.f) ? c1 : c0).push(x.f); else { c0.push.apply(c0, x.c[0]); c1.push.apply(c1, x.c[1]); } });
      state.order[k + '-col0'] = c0; state.order[k + '-col1'] = c1;
    });
    containers().forEach(function (c) { state.order[c.dataset.lkey] = panelsOf(c).map(function (p) { return p.id; }); });
    document.querySelectorAll('section.view').forEach(function (v) {
      var l = visualList(v); if (l.length) state.order[v.dataset.view + '-flat'] = l.map(function (p) { return p.id; });
    });
    save(state);
    document.dispatchEvent(new CustomEvent('layoutchange'));
  }

  // Griffe einsetzen
  function tools(p) {
    if (p.querySelector(':scope > .panel-tools')) return;
    var box = document.createElement('div'); box.className = 'panel-tools';
    var h2 = p.querySelector(':scope > h2');
    if (h2 && !h2.querySelector('.collapse-btn') && p.tagName !== 'DETAILS') {
      var f = document.createElement('button'); f.type = 'button'; f.className = 'pt-fold';
      f.title = T('Karte ein-/ausklappen', 'Fold/unfold card'); f.setAttribute('aria-label', f.title);
      f.textContent = p.classList.contains('folded') ? '▸' : '▾';
      f.addEventListener('click', function () {
        var on = p.classList.toggle('folded'); f.textContent = on ? '▸' : '▾';
        state.folded = state.folded.filter(function (x) { return x !== p.id; }); if (on) state.folded.push(p.id);
        save(state); document.dispatchEvent(new CustomEvent('layoutchange'));
      });
      box.appendChild(f);
    }
    if (p.parentElement && p.parentElement.classList.contains('col')) {      // nur im Kartenbereich (zwei Spalten)
      var w = document.createElement('button'); w.type = 'button'; w.className = 'pt-wide';
      wideBtn(p, w);
      w.addEventListener('click', function () {
        if (!WIDE()) return;
        if (isFull(p.id)) state.full = state.full.filter(function (x) { return x !== p.id; }); else state.full.push(p.id);
        wideBtn(p, w);
        remember();                                          // teilt bzw. fügt die Abschnitte neu zusammen
        p.classList.add('flash-ok'); setTimeout(function () { p.classList.remove('flash-ok'); }, 900);
        w.focus();
      });
      box.appendChild(w);
    }
    var g = document.createElement('button'); g.type = 'button'; g.className = 'pt-grip';
    g.title = T('Karte verschieben: ziehen – oder antippen und mit ↑/↓ bewegen', 'Move card: drag – or focus and use ↑/↓');
    g.setAttribute('aria-label', g.title); g.textContent = '⠿';
    g.addEventListener('pointerdown', function (e) { startDrag(e, p, g); });
    g.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
      e.preventDefault();
      if (flatOf(p)) {                                     // Handy mit aufgelösten Spalten: in der sichtbaren Reihenfolge
        var l = visualList(p.closest('section.view')), i = l.indexOf(p), j = i + (e.key === 'ArrowUp' ? -1 : 1);
        if (j >= 0 && j < l.length) { l.splice(i, 1); l.splice(j, 0, p); setFlat(l); g.focus(); p.scrollIntoView({ block: 'nearest' }); remember(); }
        return;
      }
      var sib = e.key === 'ArrowUp' ? prevPanel(p) : nextPanel(p);
      if (sib) { if (e.key === 'ArrowUp') sib.before(p); else sib.after(p); g.focus(); p.scrollIntoView({ block: 'nearest' }); remember(); }
    });
    box.appendChild(g);
    p.classList.add('has-tools');
    p.prepend(box);
  }
  function prevPanel(p) { var x = p.previousElementSibling; while (x && !(x.classList.contains('panel') && x.id)) x = x.previousElementSibling; return x; }
  function nextPanel(p) { var x = p.nextElementSibling; while (x && !(x.classList.contains('panel') && x.id)) x = x.nextElementSibling; return x; }

  // Ziehen: die Karte wandert im Dokument mit (kein schwebendes Abbild – geht auch am Handy flüssig)
  var drag = null;
  function startDrag(e, p, g) {
    if (e.button !== undefined && e.button !== 0) return;
    e.preventDefault();
    drag = { p: p, g: g, view: viewOf(p), root: p.parentElement.classList.contains('view'), x: e.clientX, y: e.clientY, dir: 0, moved: false, raf: 0,
             flat: flatOf(p) };
    // am Fenster lauschen, nicht am Griff: wandert die Karte im Dokument, verliert der Griff sonst die Maus
    // am Bildschirmrand stehen bleiben scrollt weiter (auch ohne Bewegung)
    drag.timer = setInterval(function () {
      if (!drag || drag.raf) return;
      var B = bounds();
      if (drag.y < B.top + 60 || drag.y > B.bottom - 60) drag.raf = requestAnimationFrame(step);
    }, 40);
    p.classList.add('dragging');
    document.body.classList.add('dragging-card');
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', endDrag);
    window.addEventListener('pointercancel', endDrag);
  }
  function onMove(e) {
    if (!drag) return;
    if (Math.abs(e.clientY - drag.y) >= 2) drag.dir = e.clientY < drag.y ? -1 : 1;
    drag.x = e.clientX; drag.y = e.clientY; drag.moved = true;
    if (!drag.raf) drag.raf = requestAnimationFrame(step);
  }
  // sichtbarer Bereich zwischen den festen Leisten (Kopf, Reiter, Sprungleiste oben; Reiter unten am Handy)
  function bounds() {
    var top = 0, bottom = window.innerHeight;
    document.querySelectorAll('.topbar, .tabs-main, section.view:not([hidden]) > .jump-bar').forEach(function (el) {
      var r = el.getBoundingClientRect(), pos = getComputedStyle(el).position;
      if (!r.height || (pos !== 'sticky' && pos !== 'fixed')) return;
      if (r.top < window.innerHeight / 2) top = Math.max(top, r.bottom); else bottom = Math.min(bottom, r.top);
    });
    return { top: top, bottom: bottom };
  }
  function step() {
    if (!drag) return;
    drag.raf = 0;
    var x = drag.x, y = drag.y, p = drag.p, B = bounds(), edge = 60;
    // am Rand: mitscrollen (je näher am Rand, desto schneller)
    if (y < B.top + edge) { window.scrollBy(0, -Math.ceil((B.top + edge - y) / 3)); drag.dir = -1; }
    else if (y > B.bottom - edge) { window.scrollBy(0, Math.ceil((y - (B.bottom - edge)) / 3)); drag.dir = 1; }
    y = Math.min(Math.max(y, B.top + 8), B.bottom - 8);   // unter den Leisten nach der Karte suchen
    p.style.visibility = 'hidden';
    var el = document.elementFromPoint(x, y);
    p.style.visibility = '';
    if (!el) return;
    var tgt = el.closest('.panel[id]');
    if (drag.flat) {                                       // Handy, aufgelöste Spalten: sichtbare Reihenfolge umstellen
      var l = visualList(p.closest('section.view')), ti = tgt ? l.indexOf(tgt) : -1, pi = l.indexOf(p);
      if (ti < 0 || tgt === p) return;
      var rr = tgt.getBoundingClientRect(), mm = Math.min(rr.height / 2, p.getBoundingClientRect().height, 120);
      if (ti < pi && drag.dir < 0 && y < rr.bottom - mm) { l.splice(pi, 1); l.splice(ti, 0, p); setFlat(l); }
      else if (ti > pi && drag.dir > 0 && y > rr.top + mm) { l.splice(pi, 1); l.splice(ti, 0, p); setFlat(l); }
      return;
    }
    if (tgt && tgt !== p && viewOf(tgt) === drag.view && tgt.parentElement.classList.contains('view') === drag.root) {
      // Schwelle höchstens eine Kartenhöhe tief: auch an sehr hohen Karten (Bänder) vorbei, ohne Hin- und Herspringen
      // Karte wandert nur in Zugrichtung (kein Hin- und Herspringen) – sobald der Finger ein Stück in die Nachbarkarte
      // hineinreicht, auch bei sehr hohen Karten wie „Bänder“
      var r = tgt.getBoundingClientRect(), m = Math.min(r.height / 2, p.getBoundingClientRect().height, 120);
      if (tgt.parentElement !== p.parentElement) {
        // in die andere Spalte: rein seitliches Ziehen hat keine Zugrichtung nach oben/unten – vor oder hinter die
        // Karte unter dem Finger, je nachdem, ob er in ihrer oberen oder unteren Hälfte steht
        if (y < r.top + r.height / 2) tgt.before(p); else tgt.after(p);
        return;
      }
      var above = tgt.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_FOLLOWING;   // Ziel steht vor der Karte
      if (above && drag.dir < 0 && y < r.bottom - m) tgt.before(p);
      else if (!above && drag.dir > 0 && y > r.top + m) tgt.after(p);
      return;
    }
    if (!drag.root) {                                      // leere Stelle in einer Spalte: ans Ende dieser Spalte
      var col = el.closest('.col');
      if (col && viewOf(col) === drag.view && col !== p.parentElement) {
        var last = panelsOf(col).pop();
        if (!last || y > last.getBoundingClientRect().bottom) col.appendChild(p);
      }
    }
  }
  function endDrag(e) {
    if (!drag) return;
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', endDrag);
    window.removeEventListener('pointercancel', endDrag);
    if (drag.raf) cancelAnimationFrame(drag.raf);
    clearInterval(drag.timer);
    drag.p.classList.remove('dragging');
    document.body.classList.remove('dragging-card');
    var p = drag.p; drag = null;
    p.classList.add('flash-ok'); setTimeout(function () { p.classList.remove('flash-ok'); }, 900);
    remember();
  }

  function init() {
    restore();
    applyFlat();
    var rz = 0;                                              // Handy quer/hoch, Fenster schmaler/breiter
    wasWide = WIDE();
    window.addEventListener('resize', function () { clearTimeout(rz); rz = setTimeout(function () { relayout(); applyFlat(); }, 200); });
    document.querySelectorAll('section.view .panel[id]').forEach(tools);
    // 1.8.246: die eigene Anordnung hat die Abschnitte eben neu gebaut – app.js gleich Bescheid geben, damit es leere
    // Spalten (Karten anderer Unterseiten) sofort zusammenschiebt. Vorher geschah das erst bei der Prüfung alle 10 s:
    // auf „Baken“ stand die Karte nach dem Neuladen halb breit und sprang dann auf volle Breite.
    document.dispatchEvent(new CustomEvent('layoutchange'));
    window.HSPLayout = {
      reset: function () {                                       // lädt die Vorgabe neu – erst nachdem das Profil auf dem Pi steht
        state = { order: {}, folded: [], lay: {}, full: [], home: {} }; save(state);
        (window.HSPPrefs && HSPPrefs.save ? HSPPrefs.save() : Promise.resolve()).then(function () { location.reload(); });
      },
      customized: function () {
        return Object.keys(state.order).length > 0 || state.full.length > 0 || state.folded.slice().sort().join() !== DEFAULT_FOLDED.slice().sort().join();
      }
    };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
