/* Hesperos DX – Dashboard ohne Seiten-Reload.
   Alles kommt per JSON-API, Karten werden im DOM aktualisiert statt neu gebaut,
   laufende Audio-Wiedergabe und offene Details bleiben erhalten. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  // Anzeige-Auswahl merken (1.8.121): jedes Feld mit data-keep="name" behält seinen Wert – im Browser und über das
  // Ansicht-Profil auf dem Pi (Schlüssel „f.name“, siehe prefs.js). Felder, deren Auswahl erst später gefüllt wird
  // (Bänder, Kanäle, Sprachen), bekommen den gemerkten Wert, sobald es ihn gibt – dann einmal „change“ zum Neuladen.
  document.querySelectorAll('[data-keep]').forEach(el => {
    const key = 'f.' + el.dataset.keep;
    let want = null; try { want = localStorage.getItem(key); } catch (e) { /* ohne Speicher */ }
    const apply = fire => {
      if (want == null) return;
      if (el.type === 'checkbox') { el.checked = want === '1'; want = null; return; }
      if (![...(el.options || [])].some(o => o.value === want)) return;   // noch nicht da
      const changed = el.value !== want;
      el.value = want; want = null;
      if (fire && changed) el.dispatchEvent(new Event('change', { bubbles: true }));
    };
    apply(false);
    if (want != null) { const mo = new MutationObserver(() => { apply(true); if (want == null) mo.disconnect(); }); mo.observe(el, { childList: true }); }
    el.addEventListener('change', () => { want = null;
      const so = el.selectedOptions && el.selectedOptions[0];
      if (so && so.dataset.nokeep) { try { localStorage.removeItem(key); } catch (e) { /* egal */ } return; }   // privater Kanal (1.8.124)
      try { localStorage.setItem(key, el.type === 'checkbox' ? (el.checked ? '1' : '0') : el.value); } catch (e) { /* egal */ } });
  });
  // Kurzzustand einer Karte (1.8.38): zugeklappt steht er in der Überschrift; braucht sie Aufmerksamkeit, bekommt sie
  // einen roten Rand – auch zugeklappt (z. B. SSTV-Termin läuft, Neustart nötig, WLAN weg)
  const cardStatus = (id, text, attn) => {
    const p = document.getElementById(id); if (!p) return;
    const h = p.querySelector(':scope > h2'); if (!h) return;
    let s = h.querySelector(':scope > .card-status');
    if (!s) { s = document.createElement('small'); s.className = 'card-status no-i18n'; h.appendChild(s); }
    s.textContent = text ? '· ' + text : '';
    p.classList.toggle('attn', !!attn);
  };
  const cleanupState = { auto: 0, disk: null };        // Kurzzustand „Aufräumen“ (Einstellung + Speicherkarte)
  // Jeder Knopf, der einen Auftrag an den Pi schickt, zeigt nach 0,3 s eine Sanduhr, bis die Antwort da ist (1.8.95)
  let lastBtn = null;
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('button, .btn'); if (b) lastBtn = { el: b, t: Date.now() }; }, true);
  const api = async (path, opts) => {
    const btn = opts && opts.method && opts.method !== 'GET' && lastBtn && Date.now() - lastBtn.t < 400 ? lastBtn.el : null;
    const bt = btn && setTimeout(() => { btn.classList.add('busy'); btn.setAttribute('aria-busy', 'true'); }, 300);
    try { return await api0(path, opts); }
    finally { if (btn) { clearTimeout(bt); if (btn.getAttribute('aria-busy')) { btn.classList.remove('busy'); btn.removeAttribute('aria-busy'); } } }
  };
  const api0 = async (path, opts) => {
    const r = await fetch(path, Object.assign({ cache: 'no-store' }, opts || {}));
    const data = await r.json().catch(() => ({}));
    if (r.status === 401 && data.login) { location.href = '/login'; throw new Error('Anmeldung nötig'); }
    if (!r.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + r.status));
    return data;
  };
  const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

  // ---------- Zeitangaben: UTC oder Ortszeit des Pi (Einstellungen → Station → Zeitangaben) ----------
  // Alle Zeiten laufen über tfmt(): eine Stelle, eine Regel, immer mit Kennung (UTC bzw. MEZ/MESZ …).
  // Die Uhr oben rechts zeigt immer beides.
  const pad = n => String(n).padStart(2, '0');
  const EN = (window.I18N && I18N.lang === 'en');
  const DS = EN ? '.' : ',';                               // Dezimalzeichen: Englisch Punkt, Deutsch Komma
  const WD = EN ? ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'] : ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'];
  const WDM = EN ? ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] : ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];     // Mo = 0
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const TZ = { mode: 'utc', zone: 'UTC' };
  function parseT(s) { if (!s) return null; const d = new Date(s); return isNaN(d) ? null : d; }
  function toDate(x) {
    if (x == null || x === '') return null;
    if (x instanceof Date) return isNaN(x) ? null : x;
    if (typeof x === 'number') return new Date(x < 1e12 ? x * 1000 : x);        // Sekunden oder Millisekunden
    return parseT(x);
  }
  const _dtf = {};
  function tparts(d, zone = TZ.zone) {
    const k = zone || '-';
    let f = _dtf[k];
    if (!f) {
      try { f = new Intl.DateTimeFormat('en-GB', { timeZone: zone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', weekday: 'short' }); }
      catch (e) { f = new Intl.DateTimeFormat('en-GB', { hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', weekday: 'short' }); }
      _dtf[k] = f;
    }
    const o = {}; for (const p of f.formatToParts(d)) o[p.type] = p.value;
    return { Y: +o.year, M: +o.month, D: +o.day, h: +o.hour % 24, m: +o.minute, s: +o.second, wd: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(o.weekday) };
  }
  function tzLabel(d = new Date()) { return TZ.mode === 'utc' ? 'UTC' : zoneAt(d, TZ.zone); }
  // tfmt(x, {date: 'auto' (heute/Datum) | true | false, sec, year, label: false = ohne Kennung})
  // Grund einer Live-Pause (Satellit oder „Zeitplan „Name““) in der Sprache des Dashboards
  const whyText = w => EN ? String(w || '').replace(/^Zeitplan „(.*)“$/, 'schedule “$1”') : String(w || '');
  function tfmt(x, o = {}) {
    const d = toDate(x); if (!d) return '–';
    const p = tparts(d), date = o.date === undefined ? 'auto' : o.date;
    let t = `${pad(p.h)}:${pad(p.m)}` + (o.sec ? ':' + pad(p.s) : '');
    if (date) {
      const n = tparts(new Date()), same = p.Y === n.Y && p.M === n.M && p.D === n.D;
      // Englisch: „Sat 24 Oct“ statt „24/10“ – in den USA stünde 05/10 sonst für den 10. Mai
      const ds = EN ? `${WDM[p.wd]} ${p.D} ${MON[p.M - 1]}${o.year ? ' ' + p.Y : ''}` : `${WDM[p.wd]} ${pad(p.D)}.${pad(p.M)}.${o.year ? p.Y : ''}`;
      t = (date === 'auto' && same ? (EN ? 'today ' : 'heute ') : ds + ' ') + t;
    }
    return o.label === false ? t : `${t} ${tzLabel(d)}`;
  }
  // Uhrzeit „HHMM“/„HH:MM“ in UTC (EiBi-Sendepläne) in die eingestellte Zeit, für heute
  function utcHM(v) {
    const m = String(v || '').match(/^(\d{1,2}):?(\d{2})$/); if (!m) return v || '';
    const d = new Date(); d.setUTCHours(+m[1] % 24, +m[2], 0, 0);
    return tfmt(d, { date: false, label: false });
  }
  // Zeitpläne: jeder Eintrag hat seine Zeitzone (utc/local – wie beim Anlegen eingestellt); angezeigt wird er in der
  // gerade eingestellten Zeit. Umgerechnet über das nächste Vorkommen (Sommer-/Winterzeit stimmt dann).
  function zoneOffsetMs(zone, d) { const p = tparts(d, zone); return Date.UTC(p.Y, p.M - 1, p.D, p.h, p.m, p.s) - Math.floor(d.getTime() / 1000) * 1000; }
  function wallToDate(zone, Y, M, D, h, m) {
    const g = Date.UTC(Y, M - 1, D, h, m);
    const t1 = g - zoneOffsetMs(zone, new Date(g));
    return new Date(g - zoneOffsetMs(zone, new Date(t1)));
  }
  function schedShown(r) {
    const src = r.tz === 'utc' ? 'utc' : 'local';
    if (src === TZ.mode || !r.days || !r.days.length) return { days: r.days, from: r.from, to: r.to };
    const piZone = (settings && settings.pi_tzname) || undefined;
    const sz = src === 'utc' ? 'UTC' : piZone, dz = TZ.mode === 'utc' ? 'UTC' : piZone;
    const now = new Date(), n = tparts(now, sz);
    const conv = hhmm => {
      const [h, m] = hhmm.split(':').map(Number);
      const ahead = (r.days[0] - n.wd + 7) % 7;                 // nächster Tag mit diesem Eintrag
      const base = new Date(Date.UTC(n.Y, n.M - 1, n.D + ahead));
      const d = wallToDate(sz, base.getUTCFullYear(), base.getUTCMonth() + 1, base.getUTCDate(), h, m);
      const p = tparts(d, dz);
      return { hm: `${pad(p.h)}:${pad(p.m)}`, shift: (p.wd - r.days[0] + 8) % 7 - 1 };     // -1, 0 oder +1 Tag
    };
    const f = conv(r.from), t = conv(r.to);
    return { days: r.days.map(x => (x + f.shift + 7) % 7).sort((a, b) => a - b), from: f.hm, to: t.hm };
  }
  // Stunden, die der Pi in seiner Ortszeit nimmt (automatische Sicherung, Neustart nach Systemupdates): zeigt das
  // Dashboard die Zeiten in UTC, steht die UTC-Stunde dahinter – sonst passte „um 3 Uhr“ nicht zu „Letzte
  // Sicherung 02:05 UTC“ (1.8.147)
  function piHourHints() {
    document.querySelectorAll('[data-pihour]').forEach(el => {
      const inp = $(el.dataset.pihour), h = Number(inp && inp.value);
      if (!inp || inp.value === '' || !(h >= 0 && h <= 23) || TZ.mode !== 'utc') { el.textContent = ''; return; }
      const piZone = (settings && settings.pi_tzname) || undefined, n = tparts(new Date(), piZone);
      const p = tparts(wallToDate(piZone, n.Y, n.M, n.D, h, 0), 'UTC');
      el.textContent = `= ${pad(p.h)}:${pad(p.m)} UTC`;
    });
  }
  function tday(x) { const d = toDate(x); return d ? WDM[tparts(d).wd] : ''; }
  function tdate(x) { const d = toDate(x); if (!d) return '–'; const p = tparts(d); return EN ? `${p.D} ${MON[p.M - 1]} ${p.Y}` : `${pad(p.D)}.${pad(p.M)}.${p.Y}`; }
  function tzApply(s) {
    TZ.mode = s && s.time_mode === 'local' ? 'local' : 'utc';
    TZ.zone = TZ.mode === 'utc' ? 'UTC' : ((s && s.pi_tzname) || undefined);       // unbekannt: Zeitzone des Browsers
    document.querySelectorAll('.tzl').forEach(e => { e.textContent = tzLabel(); });
    const ut = document.getElementById('uiTime'); if (ut) ut.value = TZ.mode;
  }
  function fmtTime(s, withDate = true) { return tfmt(s, { date: withDate ? 'auto' : false, sec: true }); }
  function fmtRel(s) {
    const d = parseT(s); if (!d) return '';
    const diff = Math.round((d - Date.now()) / 1000);
    const a = Math.abs(diff);
    const txt = a < 60 ? `${a} s` : a < 3600 ? `${Math.round(a / 60)} min` : a < 86400 ? `${(a / 3600).toFixed(1)} h` : `${Math.round(a / 86400)} ${EN ? 'days' : 'Tage'}`;
    return diff < 0 ? (EN ? `${txt} ago` : `vor ${txt}`) : `in ${txt}`;
  }
  function fmtDur(sec) { if (sec == null) return '–'; sec = Math.round(sec); return sec < 90 ? `${sec} s` : `${Math.floor(sec / 60)} min ${pad(sec % 60)} s`; }
  function fmtMHz(hz) { return (hz / 1e6).toFixed(4); }
  // Datensignal aus Live (1.8.209): Breite, Art, Trägerabstand – im Dashboard gebaut, damit es auch englisch dasteht
  function dataSigWhat(d) {
    const w = (d.width_hz / 1000).toFixed(1).replace('.', EN ? '.' : ',');
    const r = d.raster_hz ? String(d.raster_hz).replace('.', EN ? '.' : ',') : '';
    const how = d.kind === 'fsk' ? (EN ? 'one tone at a time (FSK/MFSK)' : 'ein Ton zur Zeit (FSK/MFSK)')
      : (EN ? 'several carriers' + (r ? `, ${r} Hz apart` : '') : 'mehrere Träger' + (r ? ` im ${r}-Hz-Raster` : ''));
    return EN ? `about ${w} kHz wide, ${how}` : `ca. ${w} kHz breit, ${how}`;
  }
  const dataSigText = d => (EN ? 'Data signal, ' : 'Datensignal, ') + dataSigWhat(d);
  const dataSigRange = d => `${fmtMHz(d.rf_lo).replace('.', EN ? '.' : ',')}–${fmtMHz(d.rf_hi).replace('.', EN ? '.' : ',')} MHz`;
  // Kürzel der Ortszeit (MESZ, MEZ, CEST …) – überall dort, wo Ortszeit statt UTC steht
  // Das Kürzel gilt für den jeweiligen Zeitpunkt: in der Nacht der Zeitumstellung stehen MESZ und MEZ nebeneinander
  function zoneAt(d, zone) {
    // Kürzel in der Sprache des Browsers: so heißt es in New York „EDT“, in Tokio „JST“, in Sydney „AEDT“
    // (mit fester Sprache gäbe es dort nur „GMT-4“ usw.); in Deutschland bleibt es „MESZ“/„MEZ“
    for (const lang of [navigator.language, EN ? 'en-GB' : 'de']) {      // ungültige Sprachkennung → Rückfall
      try { const z = new Intl.DateTimeFormat(lang, { timeZoneName: 'short', timeZone: zone }).formatToParts(d).find(p => p.type === 'timeZoneName')?.value; if (z) return z; }
      catch (e) { }
    }
    return EN ? 'local' : 'Ortszeit';
  }
  let ZONE = zoneAt(new Date());
  function refreshZone() {                       // jede Minute: Seite kann über die Umstellung hinweg offen sein
    const z = zoneAt(new Date());
    if (z !== ZONE || !$('clockZone').dataset.set) {
      ZONE = z; $('clockZone').textContent = z; $('clockZone').dataset.set = '1';
      try { if (satData) renderSatPasses(); } catch (e) { }   // beim ersten Aufruf gibt es satData noch nicht
    }
  }
  refreshZone(); setInterval(refreshZone, 60000);
  setInterval(() => { const d = new Date(); $('clock').textContent = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`; $('clockLocal').textContent = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; }, 1000);

  let toastTimer;
  // Einblendung unten: grün = gespeichert/erledigt (✓), rot = Fehler (bleibt, bis man sie antippt), sonst neutral
  function toast(msg, ms = 2500, err = null) {
    const t = $('toast'); if (err === null) err = /^(Fehler|Error)\b|fehlgeschlagen|failed/i.test(msg);
    t.textContent = msg; t.classList.toggle('err', !!err); t.classList.toggle('ok', !err && /^✓/.test(msg));
    t.classList.add('show'); clearTimeout(toastTimer);
    if (!err) toastTimer = setTimeout(() => t.classList.remove('show'), ms);
  }
  // Wegklicken (1.8.186): schon beim Drücken irgendwo auf die Meldung – nicht erst beim Loslassen (ein „click“ fiel aus,
  // wenn sich die Meldung dazwischen erneuerte oder der Finger ein Stück rutschte)
  const toastOff = e => { if (e) e.preventDefault(); clearTimeout(toastTimer); $('toast').classList.remove('show'); };
  $('toast').addEventListener('pointerdown', toastOff);
  $('toast').addEventListener('click', toastOff);
  // Rückmeldung zu Einstellungen: steht am Bereich UND oben als Einblendung (immer im Blick, auch wenn der Bereich
  // gerade außer Sicht ist). Das zuletzt geänderte Feld wird kurz grün (gespeichert) oder bleibt rot (Fehler).
  let lastChg = null;
  document.addEventListener('change', e => { lastChg = { el: e.target, t: Date.now() }; }, true);
  document.addEventListener('input', e => { const f = e.target.closest && e.target.closest('.save-err'); if (f) f.classList.remove('save-err'); }, true);
  // ---------- Uhrzeit-Auswahl (1.8.144) ----------
  // Statt des Browser-Zeitfelds (über die ganze Breite, Auswahl nur ganz rechts, danach noch irgendwohin klicken)
  // zwei kleine Auswahllisten: Stunde und Minute (5-Minuten-Schritte). Gilt für jedes input[type=time]; das Feld
  // bleibt (versteckt) erhalten, .value liest und setzt „HH:MM“ wie bisher, jede Auswahl löst sofort „change“ aus.
  // Datumsfelder (1.8.156): ein Klick ins Feld öffnet gleich den Kalender, nicht erst der kleine Knopf rechts
  document.addEventListener('click', e => {
    const t = e.target;
    if (t && t.matches && t.matches('input[type="date"]') && !t.disabled && typeof t.showPicker === 'function') { try { t.showPicker(); } catch (x) { /* Browser lässt es nicht zu */ } }
  });
  function timePick(inp) {
    if (inp.dataset.tp) return;
    inp.dataset.tp = '1';
    const optional = !inp.hasAttribute('value');                 // ohne Vorgabe darf es leer bleiben („––“)
    const box = document.createElement('span'); box.className = 'tp';
    const h = document.createElement('select'), m = document.createElement('select');
    h.className = m.className = 'tp-sel'; h.setAttribute('aria-label', (inp.getAttribute('aria-label') || '') + ' Stunde'); m.setAttribute('aria-label', (inp.getAttribute('aria-label') || '') + ' Minute');
    const pad = n => String(n).padStart(2, '0');
    h.innerHTML = (optional ? '<option value="">––</option>' : '') + Array.from({ length: 24 }, (_, i) => `<option>${pad(i)}</option>`).join('');
    const mins = () => (optional ? '<option value="">––</option>' : '') + Array.from({ length: 12 }, (_, i) => `<option>${pad(i * 5)}</option>`).join('');
    m.innerHTML = mins();
    const colon = document.createElement('span'); colon.textContent = ':'; colon.className = 'tp-colon';
    const desc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    const show = v => {
      const mt = /^(\d{1,2}):(\d{2})/.exec(v || '');
      if (!mt) { h.value = optional ? '' : '00'; m.value = optional ? '' : '00'; return; }
      h.value = pad(Number(mt[1]));
      if (![...m.options].some(o => o.value === mt[2])) { m.innerHTML = mins(); m.insertAdjacentHTML('beforeend', `<option>${mt[2]}</option>`); }
      m.value = mt[2];
    };
    Object.defineProperty(inp, 'value', {
      configurable: true,
      get() { return desc.get.call(inp); },
      set(v) { desc.set.call(inp, v); show(v); },
    });
    const pick = () => {
      if (h.value === '' && m.value === '') desc.set.call(inp, '');
      else { if (h.value === '') h.value = '00'; if (m.value === '') m.value = '00'; desc.set.call(inp, `${h.value}:${m.value}`); }
      inp.dispatchEvent(new Event('input', { bubbles: true })); inp.dispatchEvent(new Event('change', { bubbles: true }));
    };
    h.addEventListener('change', pick); m.addEventListener('change', pick);
    const v0 = inp.getAttribute('value') || desc.get.call(inp);
    inp.type = 'hidden';
    inp.parentNode.insertBefore(box, inp);
    box.append(h, colon, m, inp);
    show(v0); desc.set.call(inp, v0 || '');
  }
  document.querySelectorAll('input[type="time"]').forEach(timePick);

  // ---------- Warten sichtbar machen (1.8.141) ----------
  // Jeder Text, der auf „ …“ endet (auch mit Laufzeit dahinter) – „die übrigen Satelliten werden neu berechnet …“,
  // „hole …“, „Verbinde …“ –, bekommt das drehende VFO-Rad dahinter, solange er so dasteht. Allgemein für alle
  // Stellen, auch künftige: wer wartet, sieht, dass sich etwas tut. Nicht in Knöpfen, Auswahllisten, Meldungen
  // (eigene Sanduhr) und dort, wo „…“ nur abkürzt (Klasse no-wait).
  const WAIT_RE = /\s…(\s*[\d:]+)?$/;
  const WAIT_SKIP = 'button, option, select, label, summary, textarea, a, .save-note, .toast, .no-wait, #toast';
  function waitCheck(el) {
    if (!el || el.nodeType !== 1) return;
    const t = (el.textContent || '').trim();
    const on = t.length > 2 && t.length < 220 && WAIT_RE.test(t) && !el.closest(WAIT_SKIP);
    if (on !== el.classList.contains('wait')) el.classList.toggle('wait', on);
  }
  function waitScan(root) {
    if (!root) return;
    if (root.nodeType === 3) { waitCheck(root.parentElement); return; }
    if (root.nodeType !== 1) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) if (n.data.indexOf('…') >= 0) waitCheck(n.parentElement);
    root.querySelectorAll('.wait').forEach(waitCheck);                 // Text ersetzt: Rad wieder weg
    if (root.classList && root.classList.contains('wait')) waitCheck(root);
  }
  waitScan(document.body);
  new MutationObserver(ms => {
    for (const m of ms) {
      if (m.type === 'characterData') { waitCheck(m.target.parentElement); continue; }
      waitCheck(m.target);
      m.addedNodes.forEach(waitScan);
      // Inhalt gewachsen: Vorfahren mit Rad neu prüfen (sonst drehte es unter einem fertig geladenen Kasten weiter, 1.8.160)
      for (let e = m.target.parentElement; e && e !== document.body; e = e.parentElement) if (e.classList.contains('wait')) waitCheck(e);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true });

  // Text in die Zwischenablage (1.8.164): navigator.clipboard gibt es nur über https oder localhost – das Dashboard
  // läuft im Heimnetz über http, dort klappte Kopieren nie. Dann über ein unsichtbares Textfeld (execCommand).
  async function copyText(t) {
    try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(t); return true; } } catch (e) { /* weiter unten */ }
    const ta = document.createElement('textarea'); ta.value = t; ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0'; document.body.appendChild(ta); ta.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove(); return ok;
  }
  function note(el, msg, err) {
    el.textContent = msg; el.classList.toggle('err', !!err);
    // „… läuft“ (endet auf …, auch mit Laufzeit dahinter): bleibt stehen und dreht, bis das Ergebnis kommt (1.8.95)
    const busy = !err && /…(\s*[\d:]+)?(\s+–.*)?$/.test(msg || '');
    el.classList.toggle('busy', busy);
    if (!msg) return;
    if (!err && !busy) setTimeout(() => { if (el.textContent === msg) el.textContent = ''; }, 4000);
    if (err || /^✓/.test(msg)) {
      toast(msg, 2800, !!err);
      // 1.8.230: markiert wird das Feld, um das es in der Meldung geht („Bezeichnung: …“ oder „…„Bezeichnung““), sonst
      // das zuletzt geänderte – aber nicht, wenn danach ein Knopf gedrückt wurde (dann gehört die Meldung zum Knopf)
      const byLabel = err ? errField(el, msg) : null;
      const viaBtn = lastBtn && lastChg && lastBtn.t > lastChg.t;
      const f = byLabel || (!(err && viaBtn) && lastChg && Date.now() - lastChg.t < 6000 && lastChg.el.closest && lastChg.el.closest('.field, .check, td, .stick-card, label'));
      if (f) {
        f.classList.remove('flash-ok', 'save-err'); void f.offsetWidth; f.classList.add(err ? 'save-err' : 'flash-ok'); if (!err) setTimeout(() => f.classList.remove('flash-ok'), 1500);
        if (byLabel) {
          for (let x = f.parentElement; x; x = x.parentElement) if (x.tagName === 'DETAILS' && !x.open) x.open = true;
          if (f.scrollIntoView) f.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
          setTimeout(() => f.classList.remove('save-err'), 6000);
        }
      }
    }
  }
  function errField(el, msg) {
    const m = String(msg || '').replace(/^(Fehler|Error):\s*/, '');
    const norm = t => String(t || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const pre = (m.match(/^([^:]{2,60}):/) || [])[1];
    const quoted = [...m.matchAll(/[„“"]([^„“"”]{3,80})[“"”]/g)].map(x => x[1]);
    const c = el && el.closest ? el : null;                      // nächster Bereich zuerst, dann weiter außen (1.8.231)
    const outer = (c && c.closest('details.fav-manage, .panel')) || document;   // nie über den eigenen Bereich hinaus
    const near = c && c.closest('details');
    for (const scope of [near && near !== outer && outer.contains(near) ? near : null, outer]) {
      if (!scope) continue;
      const spans = [...scope.querySelectorAll('.field > span, label.check > span')];
      let hit = pre && spans.find(x => norm(x.textContent) === norm(pre));
      if (!hit) for (const q of quoted) { hit = spans.find(x => norm(x.textContent).startsWith(norm(q))); if (hit) break; }
      if (hit) return hit.closest('.field, .check, label');
    }
    return null;
  }
  // Automatisch speichern: eine Änderung (Auswahl, Haken, Feld verlassen) speichert den ganzen Bereich nach kurzer Pause
  function autoSave(root, fn, skip) {
    let t; root.addEventListener('change', e => { if (skip && skip(e.target)) return; clearTimeout(t); t = setTimeout(fn, 400); });
  }

  // ---------- Speichern beim Tippen (1.8.32) ----------
  // Text- und Zahlenfelder unter Scan, System und Einstellungen melden 2 s nach der letzten Eingabe von selbst
  // „geändert“ – jede Karte speichert dann wie bisher bei „change“. Nicht: Passwörter, Suchfelder, Live/Treffer/
  // Stationen/Protokoll (Filter wirken dort schon beim Tippen), Felder mit data-autosave="blur" (Stationsname: ändert
  // den Namen im Netz) und halbe Eingaben (ungültige Zahl, außerhalb des Bereichs). Das „change“ des Browsers beim
  // Verlassen kommt danach nicht noch einmal. Baut eine Karte sich nach dem Speichern neu, bekommt das neue Feld den
  // Fokus zurück – mit allem, was inzwischen weitergetippt wurde.
  const TYPE_DELAY_MS = 2000;
  const TYPE_KINDS = new Set(['text', 'number', 'email', 'url', 'tel']);
  function typeSaveField(el) {
    if (!el || !el.closest) return false;
    const tag = el.tagName;
    if (!(tag === 'TEXTAREA' || (tag === 'INPUT' && TYPE_KINDS.has(el.type)))) return false;
    if (el.readOnly || el.disabled || el.closest('[data-autosave="blur"]') || el.dataset.autosave === 'blur') return false;
    return !!el.closest('[data-view="settings"], [data-view="system"], [data-view="scan"]');
  }
  function fieldSelector(el) {                       // dasselbe Feld nach dem Neuzeichnen wiederfinden
    if (el.id) return '#' + CSS.escape(el.id);
    const attr = ['data-f', 'data-k', 'data-follow', 'name'].find(a => el.hasAttribute(a));
    if (!attr) return null;
    const own = `[${attr}="${CSS.escape(el.getAttribute(attr))}"]`;
    const box = el.closest('[data-key], [data-i]');
    if (!box) return own;
    const ba = box.hasAttribute('data-key') ? 'data-key' : 'data-i';
    return `[${ba}="${CSS.escape(box.getAttribute(ba))}"] ${own}`;
  }
  // Wird das Feld, in dem getippt wird, durch Neuzeichnen ersetzt (nach dem Speichern oder bei einer Aktualisierung),
  // bekommt das neue sofort den Fokus – noch bevor der nächste Tastendruck kommt –, mit dem bisher Getippten
  let typing = null;                                  // {el, sel}
  new MutationObserver(() => {
    if (!typing || document.contains(typing.el)) return;
    const old = typing.el, neu = typing.sel && document.querySelector(typing.sel);
    const act = document.activeElement;
    if (!neu || (act && act !== document.body && act !== old)) { typing = null; return; }
    if (neu.value !== old.value || old._hspTimer) {    // weitergetippt oder noch nicht gespeichert
      clearTimeout(old._hspTimer); old._hspTimer = null;
      neu.value = old.value;
      neu._hspSaved = old._hspSaved;
      neu.dispatchEvent(new Event('input', { bubbles: true }));   // Rest wird wie gewohnt nach 2 s gespeichert
    } else neu._hspSaved = old._hspSaved;
    typing = { el: neu, sel: typing.sel };
    neu.focus();
    try { const l = neu.value.length; neu.setSelectionRange(l, l); } catch (e) { /* Zahlenfelder */ }
  }).observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener('focusin', e => {
    const el = e.target;
    if (!typeSaveField(el)) return;
    if (!typing || typing.el !== el) el._hspSaved = el.value;
    typing = { el, sel: fieldSelector(el) };
  });
  document.addEventListener('focusout', e => {
    const el = e.target;
    setTimeout(() => { if (typing && typing.el === el && document.contains(el) && document.activeElement !== el) typing = null; }, 0);
  });
  document.addEventListener('input', e => {
    const el = e.target;
    if (!typeSaveField(el)) return;
    clearTimeout(el._hspTimer);
    el._hspTimer = setTimeout(() => {
      el._hspTimer = null;
      if (!document.contains(el) || el.value === el._hspSaved) return;
      if (el.validity && !el.validity.valid) return;   // halbe Eingabe („-“, „14,“, zu groß): nicht speichern
      el._hspSaved = el.value;
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }, TYPE_DELAY_MS);
  }, true);
  window.addEventListener('change', e => {              // vor allen anderen: doppeltes „change“ beim Verlassen schlucken
    const el = e.target;
    if (!e.isTrusted || !typeSaveField(el)) return;
    clearTimeout(el._hspTimer); el._hspTimer = null;
    if (el.value === el._hspSaved) { e.stopImmediatePropagation(); return; }
    el._hspSaved = el.value;
  }, true);
  // ---------- Ende Speichern beim Tippen ----------

  // ---------- Zustand ----------
  let bandplan = [];          // [{name, segments:[...]}]
  let modes = {};
  let lastStatus = null;
  let settings = null;        // {scan_interval_minutes, selected_bands, selected_segments}
  let lastState = null;
  const filter = { band: localStorage.getItem('f.band') || 'all', mode: localStorage.getItem('f.mode') || 'all', sort: localStorage.getItem('f.sort') || 'time', q: '', protected: false, audio: localStorage.getItem('f.audio') === '1', interf: localStorage.getItem('f.interf') === '1' };
  const open = new Set();     // geöffnete Trefferkarten
  const cards = new Map();    // id -> element

  // ---------- Bandplan + Einstellungen ----------
  async function loadBandplan() {
    const d = await api('/api/bandplan');
    bandplan = d.bands; modes = d.modes;
    const fm = $('filterMode');
    fm.innerHTML = '<option value="all">Alle</option>' + Object.entries(modes).filter(([k]) => k && k !== 'unknown').map(([k, v]) => `<option value="${k}">${v}</option>`).join('') + '<option value="unknown">Unbekannt</option>';
    fm.value = filter.mode;
    renderFilterBands({});
  }

  async function loadSettings() {
    if (pending.length || saveTimer) return;                 // ungespeicherte Klicks nicht vom alten Stand überschreiben
    settings = await api('/api/settings');
    tzApply(settings);
    setTimeout(() => { try { renderCountry(); } catch (e) { } try { applyLiveState(); } catch (e) { } loadLiveFavs(); }, 0);
    const iv = $('interval');
    iv.innerHTML = settings.allowed_intervals.map(m => `<option value="${m}">${intervalLabel(m)}</option>`).join('');
    iv.value = settings.scan_interval_minutes;
    for (const [dev, id] of [['pmsdr', 'rasterPmsdr'], ['rtlsdr', 'rasterRtlsdr']]) {
      const sel = $(id); sel.innerHTML = Object.entries(settings.rasters || { normal: 'normal' }).map(([k, v]) => `<option value="${k}">${v}</option>`).join('');
      sel.value = (settings.scan_raster || {})[dev] || 'normal';
    }
    $('cleanupAuto').value = String(settings.cleanup_auto_days || 0);
    $('cleanupKeepSstv').checked = settings.cleanup_keep_sstv !== false;
    cleanupState.auto = settings.cleanup_auto_days || 0; cleanupStatus();
    document.querySelectorAll('[data-follow]').forEach(el => { const v = (settings.follow || {})[el.dataset.follow]; el.value = v == null ? '' : v; });
    // Verstärkung für Satelliten: Stufen des R820T/R860 (rtl_sdr nimmt sonst die nächstgelegene)
    const sg = $('satGain');
    sg.innerHTML = '<option value="">wie Haupt-Stick</option>' +
      [19.7, 25.4, 29.7, 33.8, 37.2, 40.2, 42.1, 43.9, 49.6].map(g => `<option value="${g}">${String(g).replace('.', DS)} dB</option>`).join('');
    sg.value = settings.sat_gain == null ? '' : String(settings.sat_gain);
    $('satBeamPrefer').checked = settings.sat_beam_prefer !== false;
    $('satHorizon').value = String(settings.sat_horizon ?? 0); $('satMinEl').value = String(settings.sat_min_el ?? 10);
    loadEstimate();
    $('myLocator').value = settings.my_locator || '';
    $('myCall').value = settings.my_call || '';
    if (document.activeElement !== $('stationName')) $('stationName').value = settings.station_name && !['Hesperos DX', 'HamScanPi'].includes(settings.station_name) ? settings.station_name : '';
    $('stationNameHint').textContent = (EN ? 'In the network: ' : 'Im Netz: ') + `http://${settings.station_hostname || 'hesperosdx'}.local:${location.port || 80}`;
    $('pskOn').checked = !!settings.pskreporter;
    renderSchedules();
    renderWatch();
    renderOwn();
    renderAft();
    renderWl();
    $('stWlBox').hidden = !((settings.wavelog || {}).summary || {}).qsos;
    $('panel-logbook').hidden = $('stWlBox').hidden;                 // Gehört → Logbuch nur mit QSOs (1.8.89)
    $('panel-prop').hidden = $('stWlBox').hidden;                    // Ausbreitung (1.8.90)
    $('panel-awards').hidden = $('stWlBox').hidden;                  // Diplome & Contests (1.8.92)
    const o833 = $('liveStep').querySelector('option[value="8333"]');     // 8,33-kHz-Raster gibt es nur im Flugfunk
    if (o833) o833.hidden = o833.disabled = !settings.allow_restricted;
    renderDeviceSwitch();
    try { renderAntProfiles(); } catch (e) { /* Antennen noch nicht geladen */ }   // Profilwahl passend zum Gerät
    renderBands();
    fillNotify();
  }

  let saveTimer;
  // Jede Änderung geht als Einzelschritt an den Server (nicht die ganze Liste): war eine zweite
  // Browserseite mit altem Stand offen, schrieb sie früher ihre alte Auswahl zurück
  const pending = [];
  // Speichern der Reihe nach (nie zwei Stapel gleichzeitig). Die Antwort des Pi wird nur übernommen, wenn danach
  // nichts mehr angeklickt wurde – sonst setzte sie schnell nacheinander angeklickte Satelliten/Abschnitte für ein
  // paar Sekunden zurück, und ein erneuter Klick kippte sie in die falsche Richtung.
  let saveChain = Promise.resolve();
  function scheduleSave(what, change) {
    if (change) pending.push(change);
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => { saveTimer = null; saveChain = saveChain.then(() => flushSave(what)); }, 400);
  }
  async function flushSave(what) {
    {
      const todo = pending.splice(0);
      try {
        let d;
        for (const ch of todo) d = await post('/api/settings', ch);
        if (!todo.length) d = await post('/api/settings', { scan_interval_minutes: Number($('interval').value) });
        if (!pending.length && !saveTimer) { settings = Object.assign(settings, d.settings); renderBands(); }
        loadEstimate();
        note(what === 'scan' ? $('scanSaveNote') : $('bandSaveNote'), '✓ gespeichert');
      } catch (e) { note(what === 'scan' ? $('scanSaveNote') : $('bandSaveNote'), 'Fehler: ' + e.message, true); }
    }
  }
  $('interval').addEventListener('change', () => { scheduleSave('scan'); setTimeout(loadEstimate, 600); });
  function intervalLabel(m) { return m === 0 ? 'aus' : m < 60 ? `alle ${m} min` : m === 60 ? 'jede Stunde' : `alle ${m / 60} Stunden`; }
  // Dauer eines Scans mit der aktuellen Auswahl (aus den letzten Läufen gemessen) gegen das Intervall prüfen
  let estimate = null;
  async function loadEstimate() {
    try { estimate = await api('/api/scan-estimate'); } catch (e) { return; }
    const iv = $('interval'), sec = estimate.seconds || 0, cur = Number(iv.value);
    for (const o of iv.options) {
      const m = Number(o.value), tooShort = m > 0 && sec > m * 60;
      o.textContent = intervalLabel(m) + (tooShort ? (EN ? ' – scan takes longer' : ' – Scan dauert länger') : '');
      o.disabled = tooShort && m !== cur;
    }
    const hint = $('intervalHint');
    // „aus“ betrifft nur die Bandscans – Überflüge laufen über das Band „Satelliten“ weiter (sah aus wie ein Scan)
    const satOn = cur === 0 && (settings.selected_bands || []).includes('Satelliten');
    const satTxt = satOn ? EN ? 'Automatic scan off. Satellite passes are still recorded – to stop them, switch off the band “Satellites” under “Bands & modes”. ' : 'Automatischer Scan aus. Satelliten-Überflüge werden trotzdem aufgenommen – zum Abschalten unter „Bänder & Betriebsarten“ das Band „Satelliten“ ausschalten. ' : '';
    const sel = settings.selected_bands || [];                       // nur „Satelliten“: der Scan hat nichts zu tun (1.8.285)
    if (cur > 0 && sel.length === 1 && sel[0] === 'Satelliten' && !settings.schedule_active) {
      hint.textContent = EN ? 'Only “Satellites” selected – no scan needed, passes are recorded on their own. As soon as you select another band, the scans run again.'
        : 'Nur „Satelliten“ gewählt – kein Scan nötig, Überflüge nimmt Hesperos von selbst auf. Sobald du ein weiteres Band anhakst, laufen die Scans wieder.';
      hint.classList.remove('warn-text'); return;
    }
    if (!estimate.parts || !estimate.parts.length) { hint.textContent = satTxt; hint.classList.remove('warn-text'); return; }
    const min = Math.ceil(sec / 60);
    const minOk = settings.allowed_intervals.find(m => m > 0 && m * 60 >= sec);
    const det = estimate.parts.map(p => `${p.band} ${p.tunes}× ≈ ${fmtDur(p.seconds)}${p.measured ? '' : ' (geschätzt)'}`).join(', ');
    let txt = `Ein Scan mit dieser Auswahl dauert etwa ${fmtDur(sec)} (${det}, Vor-/Nachlauf ≈ ${fmtDur(estimate.overhead)}).`;
    if (cur > 0 && sec > cur * 60) txt += EN ? ' ⚠ Longer than the interval – the scans then run back to back with a 30 s pause, the stick is hardly ever free.' : ` ⚠ Länger als das Intervall – die Scans laufen dann mit 30 s Pause hintereinander, der Stick ist fast nie frei.`;
    else if (minOk) txt += EN ? ` Shortest sensible interval: ${I18N.t(intervalLabel(minOk)).replace('every hour', '1 hour').replace('every ', '')}.` : ` Kürzestes sinnvolles Intervall: ${intervalLabel(minOk).replace('alle ', '')}.`;
    hint.textContent = satTxt + txt;
    hint.classList.toggle('warn-text', cur > 0 && sec > cur * 60);
  }
  for (const [dev, id] of [['pmsdr', 'rasterPmsdr'], ['rtlsdr', 'rasterRtlsdr']]) {
    $(id).addEventListener('change', async () => {
      try { const d = await post('/api/settings', { scan_raster: { [dev]: $(id).value } }); settings.scan_raster = d.settings.scan_raster; note($('rasterNote'), '✓ gespeichert – gilt ab dem nächsten Scan'); loadEstimate(); }
      catch (e) { note($('rasterNote'), 'Fehler: ' + e.message, true); }
    });
  }
  // Zurück zur Seite (anderer Tab, Handy aus dem Standby): aktuellen Stand holen
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') loadSettings().catch(() => {}); });

  function showVersion() {
    if (!settings || !settings.version) return;
    const own = settings.station_name && !['Hesperos DX', 'HamScanPi'].includes(settings.station_name) ? settings.station_name : '';
    $('appVer').textContent = 'v' + settings.version + (own ? ' · ' + own : '');
    $('appVer').title = 'Hesperos DX ' + settings.version + (own ? ' – ' + own : '');
  }
  function renderDeviceSwitch() {
    showVersion();
    const root = $('deviceSwitch'); root.innerHTML = '';
    const names = settings.devices || { pmsdr: 'PMSDR', rtlsdr: 'RTL-SDR' };
    const rc = settings && settings.rtl_caps;
    const fmtF = h => h >= 1e9 ? (h / 1e9).toFixed(2).replace(/0$/, '').replace('.', DS) + ' GHz' : h >= 1e6 ? Math.round(h / 1e6) + ' MHz' : Math.round(h / 1e3) + ' kHz';
    const sub = { pmsdr: 'Kurzwelle 160 m – 10 m', rtlsdr: rc ? `${rc.hf_ok ? 'KW/' : ''}VHF/UHF ${fmtF(rc.hf_ok ? rc.min_hz : Math.max(rc.min_hz, 24e6))} – ${fmtF(rc.max_hz)}` : 'VHF/UHF 24 MHz – 1,7 GHz' };
    const hw = settings.hardware || { pmsdr: { present: true }, rtlsdr: { present: true } };
    const short = id => names[id].split(' (')[0];
    const auto = settings.active_device_choice === 'auto', rx = settings.receivers || {};
    // 1.8.277: „Automatisch“ – jedes Band mit dem Gerät, an dem die passende Antenne hängt
    const rxAnt = id => (rx.ant && rx.ant[id]) ? (EN ? ` with ${rx.ant[id]}` : ` mit ${rx.ant[id]}`) : '';
    {
      const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'radio');
      b.className = auto ? 'on' : ''; b.setAttribute('aria-checked', auto); b.dataset.dev = 'auto';
      b.innerHTML = `<b>${EN ? 'Automatic' : 'Automatisch'}</b>${rx.hf && rx.vhf && rx.hf !== rx.vhf ? (EN ? `shortwave: ${esc(short(rx.hf))} · above: ${esc(short(rx.vhf))}` : `Kurzwelle: ${esc(short(rx.hf))} · darüber: ${esc(short(rx.vhf))}`) : (EN ? 'by frequency and antenna' : 'nach Frequenz und Antenne')}`;
      b.addEventListener('click', async () => {
        if (auto) return;
        try { const d = await post('/api/settings', { active_device: 'auto' }); settings = Object.assign(settings, d.settings); note($('scanSaveNote'), EN ? '✓ automatic – each band with the matching receiver' : '✓ automatisch – jedes Band mit dem passenden Empfänger'); }
        catch (e) { note($('scanSaveNote'), 'Fehler: ' + e.message, true); }
        renderDeviceSwitch(); renderBands(); renderSchedules();
      });
      root.appendChild(b);
    }
    for (const id of ['pmsdr', 'rtlsdr']) {
      const present = hw[id] && hw[id].present;
      const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'radio');
      const on = !auto && settings.active_device === id; b.dataset.dev = id;
      b.className = (on ? 'on' : '') + (present ? '' : ' absent'); b.setAttribute('aria-checked', on);
      b.disabled = !present;
      let state = present ? sub[id] : 'nicht angeschlossen';
      if (!present && id === 'pmsdr' && hw.pmsdr && (hw.pmsdr.usb || hw.pmsdr.audio))
        state = hw.pmsdr.usb ? 'Soundkarte (Aureon oder UCA202) fehlt' : 'PMSDR-Platine fehlt';
      if (present && id === 'pmsdr' && hw.pmsdr.control && !['active', 'unbekannt'].includes(hw.pmsdr.control))
        state = `<span class="warn-text">${hw.pmsdr.control === 'fehlt' ? 'steckt – Steuerprogramm fehlt (Update einspielen)' : `steckt – Steuerung läuft nicht (${esc(hw.pmsdr.control)})`}</span>`;
      b.innerHTML = `<b>${esc(short(id))}${id === 'rtlsdr' && settings.rtl_serial ? ` <small class="stick-sn no-i18n">SN ${esc(settings.rtl_serial)}</small>` : ''}</b>${state}`;
      b.addEventListener('click', async () => {
        if (on || !present) return;
        try { const d = await post('/api/settings', { active_device: id }); settings = Object.assign(settings, d.settings); note($('scanSaveNote'), (EN ? '✓ Device switched – connect the antenna to the ' + short(id) : '✓ Gerät umgestellt – Antenne am ' + short(id) + ' anschließen')); }
        catch (e) { note($('scanSaveNote'), 'Fehler: ' + e.message, true); }
        renderDeviceSwitch(); renderBands(); renderSchedules();
      });
      root.appendChild(b);
    }
    const act = settings.active_device, choice = settings.active_device_choice || act;
    const ant = (settings.antennas || {})[act];
    const rtlHf = act === 'rtlsdr' && settings.rtl_caps && settings.rtl_caps.hf_ok;
    let hint = EN ? `${ant ? ant + ' on the ' + short(act) + '. ' : ''}${rtlHf ? 'Scanning the VHF/UHF bands and shortwave (160–15 m by direct sampling, 12–10 m via the tuner – shortwave antenna needed).' : `Scanning only the ${act === 'rtlsdr' ? 'VHF/UHF bands' : 'shortwave bands'}.`}` : `${ant ? ant + ' am ' + short(act) + '. ' : ''}${rtlHf ? 'Gescannt werden die VHF/UHF-Bänder und Kurzwelle (160–15 m per Direktabtastung, 12–10 m über den Tuner – Kurzwellenantenne nötig).' : `Gescannt werden nur die ${act === 'rtlsdr' ? 'VHF/UHF-Bänder' : 'Kurzwellenbänder'}.`}`;
    if (choice === 'auto') hint = rx.hf && rx.vhf && rx.hf !== rx.vhf
      ? (EN ? `Below 30 MHz: ${short(rx.hf)}${rxAnt(rx.hf)}. Above: ${short(rx.vhf)}${rxAnt(rx.vhf)}. Which antenna is on which receiver: System → Devices → Antennas.`
        : `Unter 30 MHz: ${short(rx.hf)}${rxAnt(rx.hf)}. Darüber: ${short(rx.vhf)}${rxAnt(rx.vhf)}. Welche Antenne wo hängt: System → Geräte → Antennen.`)
      : hw[act] ? (EN ? `Everything with the ${short(act)}${rxAnt(act)} – the only receiver plugged in.` : `Alles mit ${short(act)}${rxAnt(act)} – der einzige angesteckte Empfänger.`) : '';
    else if (choice !== act) hint = `${short(choice)} nicht angeschlossen – automatisch ${short(act)}. ` + hint;
    if (!hw.pmsdr?.present && !hw.rtlsdr?.present) hint = `Kein Empfänger angeschlossen – ${devName('rtlsdr')} oder ${devName('pmsdr')} anstecken.`;
    $('deviceHint').textContent = hint;
  }
  let lastHw = '';
  async function hardwareChanged(hw) {
    const key = JSON.stringify(hw || {});
    if (!lastHw) { lastHw = key; return; }
    if (key === lastHw) return;
    lastHw = key;
    try { await loadSettings(); } catch (e) { return; }
    renderDeviceSwitch(); renderBands();
    toast('Geräte geändert: ' + ['rtlsdr', 'pmsdr'].map(id => `${devName(id)} ${hw[id]?.present ? 'da' : 'weg'}`).join(' · '));
  }
  $('pskOn').addEventListener('change', async e => {
    try { const d = await post('/api/settings', { pskreporter: e.target.checked }); settings.pskreporter = d.settings.pskreporter; note($('stationNote'), e.target.checked ? '✓ PSK Reporter an – erste Spots nach etwa 5 min' : '✓ PSK Reporter aus'); }
    catch (x) { e.target.checked = false; note($('stationNote'), 'Fehler: ' + x.message, true); }
  });
  $('stationName').addEventListener('change', async () => {
    note($('stationNote'), EN ? 'saving …' : 'speichere …');
    try {
      const d = await post('/api/settings', { station_name: $('stationName').value });
      Object.assign(settings, d.settings);
      $('stationNameHint').textContent = (EN ? 'In the network: ' : 'Im Netz: ') + `http://${d.settings.station_hostname}.local:${location.port || 80}`;
      document.title = ['Hesperos DX', 'HamScanPi'].includes(d.settings.station_name) ? 'Hesperos DX · Ham Radio Watch' : d.settings.station_name + ' · Hesperos DX';
      showVersion();
      if (d.settings.hostname_error) note($('stationNote'), (EN ? 'Name saved, host name not changed: ' : 'Name gespeichert, Rechnername nicht geändert: ') + d.settings.hostname_error, true);
      else note($('stationNote'), (EN ? '✓ saved – in the network now: ' : '✓ gespeichert – im Netz jetzt: ') + d.settings.station_hostname + '.local');
    } catch (e) { note($('stationNote'), 'Fehler: ' + e.message, true); }
  });
  $('myCall').addEventListener('change', async () => {
    try { const d = await post('/api/settings', { my_call: $('myCall').value }); settings.my_call = d.settings.my_call; note($('stationNote'), '✓ Rufzeichen gespeichert'); }
    catch (e) { note($('stationNote'), 'Fehler: ' + e.message, true); }
  });
  $('myLocator').addEventListener('change', async () => {
    try { const d = await post('/api/settings', { my_locator: $('myLocator').value }); settings.my_locator = d.settings.my_locator; note($('stationNote'), '✓ Locator gespeichert'); cards.forEach(el => { if (el.classList.contains('open')) fillBody(el, el.__hit); }); }
    catch (e) { note($('stationNote'), 'Fehler: ' + e.message, true); }
  });

  function devName(id) { return ((settings && settings.devices && settings.devices[id]) || { pmsdr: 'PMSDR', rtlsdr: 'RTL-SDR' }[id]).split(' (')[0]; }
  function chip(label, on, cls = '') { const b = document.createElement('button'); b.type = 'button'; b.className = 'chip ' + cls + (on ? ' on' : ''); b.innerHTML = label; b.setAttribute('aria-pressed', on ? 'true' : 'false'); return b; }

  const isMore = b => b.legal === 'jedermann' || b.legal === 'restricted';
  // Band beim gewählten Gerät wählbar? Kurzwelle auch beim Stick, wenn er sie per Direktabtastung kann
  const bandOk = (b, active) => active === 'auto' || (b.device || 'pmsdr') === active
    || (active === 'rtlsdr' && settings.rtl_caps && settings.rtl_caps.hf_ok && (b.device || 'pmsdr') === 'pmsdr' && b.start_hz < 28.8e6);
  function renderBands() {
    try { antHints(); } catch (e) { /* Antennen noch nicht geladen */ }
    const root = $('bandChips'); root.innerHTML = '';
    const moreRoot = $('moreBandChips'); moreRoot.innerHTML = '';
    const active = settings.active_device || 'pmsdr';
    for (const b of bandplan) {
      if (!bandOk(b, active)) continue;
      const on = settings.selected_bands.includes(b.name);
      const c = chip(b.legal === 'restricted' ? `${b.name} ⚠` : b.name, on, b.legal === 'restricted' ? 'chip-restricted' : '');
      if (b.legal === 'restricted') c.title = 'Eingeschränkt: Mithören in vielen Ländern verboten (z. B. Deutschland, § 5 TDDDG) – nur einschalten, wo es erlaubt ist.';
      c.addEventListener('click', () => {
        if (on) settings.selected_bands = settings.selected_bands.filter(x => x !== b.name);
        else settings.selected_bands = bandplan.map(x => x.name).filter(n => n === b.name || settings.selected_bands.includes(n));
        renderBands(); scheduleSave('bands', { toggle_band: { name: b.name, on: !on } }); setTimeout(loadSatPasses, 1500); setTimeout(loadEibiScan, 1500);
      });
      (isMore(b) ? moreRoot : root).appendChild(c);
    }
    $('moreBands').hidden = !moreRoot.childElementCount;
    const seg = $('segmentList'); seg.innerHTML = '';
    const moreSeg = $('moreSegmentList'); moreSeg.innerHTML = '';
    for (const b of bandplan) {
      if (!bandOk(b, active)) continue;
      if (!settings.selected_bands.includes(b.name)) continue;
      const chosen = settings.selected_segments[b.name] || ['all'];
      const all = chosen.includes('all');
      const card = document.createElement('div'); card.className = 'segment-card';
      const legal = { telemetrie: 'Gerätetelemetrie (ISM) – nur eigene Geräte auswerten' }[b.legal];
      card.innerHTML = `<div class="seg-title"><span>${b.name}</span><small>${fmtMHz(b.start_hz)} – ${fmtMHz(b.stop_hz)} MHz</small></div>${legal ? `<p class="hint legal-hint">${legal}</p>` : ''}`;
      const chips = document.createElement('div'); chips.className = 'chips';
      const cAll = chip('Gesamtes Band', all, 'chip-seg');
      cAll.addEventListener('click', () => { settings.selected_segments[b.name] = ['all']; renderBands(); scheduleSave('bands', { band_segments: { band: b.name, ids: ['all'] } }); });
      chips.appendChild(cAll);
      for (const s of b.segments) {
        const on = !all && chosen.includes(s.id);
        const c = chip(s.label, on, 'chip-seg');
        c.title = s.mode_label + (s.note ? ' – ' + s.note : '');
        c.addEventListener('click', () => {
          let list = all ? [] : chosen.filter(x => x !== 'all');
          list = on ? list.filter(x => x !== s.id) : [...list, s.id];
          // den letzten Abschnitt abwählen hieße „ganzes Band“ (bei Satelliten: plötzlich alle an) – nicht still tun
          if (!list.length) { toast(EN ? 'At least one entry stays selected – to switch the whole band off, untick it above' : 'Mindestens einer bleibt gewählt – zum Ausschalten das Band oben abwählen', 4000, false); return; }
          settings.selected_segments[b.name] = list;
          renderBands(); scheduleSave('bands', { toggle_segment: { band: b.name, id: s.id, on: !on } });
        });
        chips.appendChild(c);
      }
      card.appendChild(chips); (isMore(b) ? moreSeg : seg).appendChild(card);
    }
    if (!seg.childElementCount && !moreSeg.childElementCount) seg.innerHTML = '<p class="hint">Kein Band für dieses Gerät gewählt – der Scanner hätte nichts zu tun.</p>';
    renderBandProfiles();
  }

  // ---------- Profile in „Bänder & Betriebsarten“ (1.8.145) ----------
  // Es gilt das Profil, das genau der aktuellen Auswahl entspricht; nach einer Änderung von Hand „eigene Auswahl“.
  const bpNorm = (bands, segs) => JSON.stringify([...bands].sort().map(b => [b, [...((segs || {})[b] || ['all'])].sort()]));
  function bpActive() {
    const bp = settings.band_profiles || { profiles: [] };
    const cur = bpNorm(settings.selected_bands || [], settings.selected_segments || {});
    return (bp.profiles.find(p => bpNorm(p.bands, p.segments) === cur) || {}).name || '';
  }
  function renderBandProfiles() {
    const bp = settings.band_profiles || { profiles: [] }, act = bpActive(), sel = $('bpSel');
    sel.innerHTML = `<option value="">${EN ? '– own selection –' : '– eigene Auswahl –'}</option>`
      + bp.profiles.map(p => `<option value="${esc(p.name)}">${esc(p.name)}</option>`).join('');
    sel.value = act;
    sel.dataset.cur = act;
    $('bpDel').hidden = !act;
  }
  async function bpPost(action, name, okMsg) {
    try {
      const r = await post('/api/band-profiles', { action, name });
      settings = Object.assign(settings, r.settings);
      renderBands(); note($('bandSaveNote'), okMsg);
      setTimeout(loadSatPasses, 1500); setTimeout(loadEibiScan, 1500);
    } catch (e) { note($('bandSaveNote'), (EN ? 'Error: ' : 'Fehler: ') + e.message, true); renderBandProfiles(); }
  }
  $('bpSel').addEventListener('change', () => {
    const name = $('bpSel').value;
    if (!name) { renderBandProfiles(); return; }                      // „eigene Auswahl“ ergibt sich von selbst
    if (!$('bpSel').dataset.cur && !confirm(EN ? `Switch to profile “${name}”? Your own selection is replaced (save it as a profile first if you want to keep it).`
      : `Profil „${name}“ einstellen? Deine eigene Auswahl wird ersetzt (vorher als Profil speichern, wenn du sie behalten willst).`)) { renderBandProfiles(); return; }
    bpPost('apply', name, EN ? `✓ Profile “${name}” set` : `✓ Profil „${name}“ eingestellt`);
  });
  $('bpDel').addEventListener('click', () => {
    const name = $('bpSel').value; if (!name) return;
    if (!confirm(EN ? `Delete profile “${name}”? The current selection stays.` : `Profil „${name}“ löschen? Die aktuelle Auswahl bleibt.`)) return;
    bpPost('delete', name, EN ? '✓ Profile deleted' : '✓ Profil gelöscht');
  });
  $('bpSave').addEventListener('click', () => {
    const name = $('bpName').value.trim(); if (!name) { note($('bandSaveNote'), EN ? 'Enter a name first' : 'Erst einen Namen eingeben', true); return; }
    const bp = settings.band_profiles || { profiles: [] };
    if (bp.profiles.some(p => p.name === name) && !confirm(EN ? `Overwrite profile “${name}” with the current selection?` : `Profil „${name}“ mit der aktuellen Auswahl überschreiben?`)) return;
    bpPost('save', name, EN ? `✓ Saved as profile “${name}”` : `✓ Als Profil „${name}“ gespeichert`).then(() => { $('bpName').value = ''; $('bpNew').open = false; });
  });

  // ---------- Status ----------
  function humanState(s) {
    const st = s.state, ph = s.phase;
    if (st === 'queued') return 'Scan angefordert';
    if (st === 'running') return { prepare: 'Scan startet', scan: 'Bänder werden abgesucht', analyze: 'Aufnahmen werden ausgewertet', fm: 'FM/VHF-Aufnahmen', decode: 'Signale werden dekodiert', ft8decode: 'FT8 wird dekodiert', report: 'Abschluss' }[ph] || 'Scan läuft';
    if (st === 'done') return 'Scan abgeschlossen';
    if (st === 'error') return 'Fehler beim Scan';
    if (st === 'cancelled') return 'Scan abgebrochen';
    return 'Bereit';
  }
  // ---------- Flugbahn: Himmelsansicht und Karte (Ebene von rechts) ----------
  // Die Bahn rechnet der Pi einmal beim Öffnen (~120 Punkte, wenige ms); den Punkt bewegt der Browser
  // jede Sekunde selbst zwischen den Bahnpunkten weiter.
  const trk = { d: null, timer: null, map: null, sat: null, foot: null, hz: null, view: 'sky' };
  const C_KM_S = 299792.458, R_EARTH = 6371.0;
  const COMPASS = ['N', 'NNO', 'NO', 'ONO', 'O', 'OSO', 'SO', 'SSO', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
  const compass = az => { const c = COMPASS[Math.round(az / 22.5) % 16]; return I18N.lang === 'en' ? c.replace(/O/g, 'E') : c; };
  const hm = t => tfmt(t, { date: false });
  const mmss = s => { s = Math.max(0, Math.round(s)); return s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s % 3600 / 60)).padStart(2, '0')} h` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`; };
  function trkAt(t) {                                   // zwischen zwei Bahnpunkten linear (Azimut/Länge über 360° hinweg)
    const P = trk.d.points; if (!P.length || t < P[0].t || t > P[P.length - 1].t) return null;
    let i = Math.min(P.length - 2, Math.max(0, Math.floor((t - P[0].t) / (P[1].t - P[0].t))));
    const a = P[i], b = P[i + 1], f = (t - a.t) / (b.t - a.t);
    const ang = (x, y) => { let d = y - x; if (d > 180) d -= 360; if (d < -180) d += 360; return (x + d * f + 360) % 360; };
    const lon = (x, y) => { let d = y - x; if (d > 180) d -= 360; if (d < -180) d += 360; return ((x + d * f + 540) % 360) - 180; };
    return { el: a.el + (b.el - a.el) * f, az: ang(a.az, b.az), km: a.km + (b.km - a.km) * f, rr: a.rr + (b.rr - a.rr) * f,
             lat: a.lat + (b.lat - a.lat) * f, lon: lon(a.lon, b.lon), alt: a.alt + (b.alt - a.alt) * f };
  }
  const CX = 170, CY = 170, RR = 140;
  const skyXY = (el, az) => { const r = (90 - Math.max(0, el)) / 90 * RR, a = az * Math.PI / 180; return [CX + r * Math.sin(a), CY - r * Math.cos(a)]; };
  function beamPath(b) {                                 // Keule der Richtantenne als Ringsektor
    const e1 = Math.max(0, (b.el || 0) - b.bw / 2), e2 = Math.min(90, (b.el || 0) + b.bw / 2);
    const ro = (90 - e1) / 90 * RR, ri = (90 - e2) / 90 * RR, a1 = b.az - b.bw / 2, a2 = b.az + b.bw / 2;
    if (b.bw >= 359) return `M ${CX - ro} ${CY} a ${ro} ${ro} 0 1 0 ${2 * ro} 0 a ${ro} ${ro} 0 1 0 ${-2 * ro} 0`;
    const P = (r, a) => [CX + r * Math.sin(a * Math.PI / 180), CY - r * Math.cos(a * Math.PI / 180)].map(v => v.toFixed(1)).join(' ');
    const large = a2 - a1 > 180 ? 1 : 0;
    return `M ${P(ro, a1)} A ${ro} ${ro} 0 ${large} 1 ${P(ro, a2)} L ${P(ri, a2)} ${ri > 0.5 ? `A ${ri} ${ri} 0 ${large} 0 ${P(ri, a1)}` : ''} Z`;
  }
  function skySVG() {
    const d = trk.d, vis = d.points.filter(p => p.el >= 0);
    let g = `<svg class="track-sky" viewBox="0 0 340 340" role="img" aria-label="Himmelsansicht">`;
    if (d.beam && trk.hz && !((d.beam.fmin && trk.hz / 1e6 < d.beam.fmin) || (d.beam.fmax && trk.hz / 1e6 > d.beam.fmax)))
      g += `<path class="beam" d="${beamPath(d.beam)}"><title>Keule der Antenne${d.beam.name ? ' (' + esc(d.beam.name) + ')' : ''}</title></path>`;
    for (const e of [0, 30, 60]) g += `<circle class="ring" cx="${CX}" cy="${CY}" r="${(90 - e) / 90 * RR}"/>`;
    g += `<line class="axis" x1="${CX - RR}" y1="${CY}" x2="${CX + RR}" y2="${CY}"/><line class="axis" x1="${CX}" y1="${CY - RR}" x2="${CX}" y2="${CY + RR}"/>`;
    g += `<text class="lab" x="${CX + 3}" y="${CY - RR / 3 * 2 - 3}">30°</text><text class="lab" x="${CX + 3}" y="${CY - RR / 3 - 3}">60°</text>`;
    g += `<text class="card" x="${CX}" y="${CY - RR - 8}" text-anchor="middle">N</text><text class="card no-i18n" x="${CX + RR + 9}" y="${CY + 4}" text-anchor="middle">${I18N.lang === 'en' ? 'E' : 'O'}</text>`
       + `<text class="card" x="${CX}" y="${CY + RR + 19}" text-anchor="middle">S</text><text class="card" x="${CX - RR - 9}" y="${CY + 4}" text-anchor="middle">W</text>`;
    if (vis.length > 1) {
      g += `<polyline class="path" points="${vis.map(p => skyXY(p.el, p.az).map(v => v.toFixed(1)).join(',')).join(' ')}"/>`;
      const top = vis.reduce((m, p) => p.el > m.el ? p : m, vis[0]);
      // Beschriftung neben den Punkt; am oberen Rand darunter, damit sie nicht in „N“ läuft
      const lab = (p, txt, anchor) => { const [x, y] = skyXY(p.el, p.az); const ty = y < CY - RR + 25 ? y + 15 : y - 5; return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.5" fill="var(--teal)"/><text class="tm" x="${(x + (anchor === 'end' ? -6 : 6)).toFixed(1)}" y="${ty.toFixed(1)}" text-anchor="${anchor}">${txt}</text>`; };
      const side = p => skyXY(p.el, p.az)[0] > CX ? 'end' : 'start';
      g += lab(vis[0], 'Aufgang ' + hm(vis[0].t), side(vis[0])) + lab(top, `${Math.round(top.el)}° ${hm(top.t)}`, 'start') + lab(vis[vis.length - 1], 'Untergang ' + hm(vis[vis.length - 1].t), side(vis[vis.length - 1]));
    }
    g += `<circle id="trackDot" class="dot" r="7" cx="-20" cy="-20"/></svg>`;
    $('trackSky').innerHTML = g;
  }
  // nächster geplanter Überflug wie in der Kachel oben (laufend oder kommend, nicht übersprungen)
  function trkNextSpec() {
    const now = Date.now() / 1000;
    const p = (satData?.passes || []).find(x => x.los > now && x.status !== 'skipped' && x.status !== 'joined');
    return p ? `${p.norad}|${p.aos}|${p.los}|${p.center_hz || ''}|${p.name}` : null;
  }
  function trkLive() {
    const d = trk.d, now = Date.now() / 1000, p = trkAt(now), tiles = [];
    // Folgen: eine Minute nach dem Untergang zum nächsten Überflug wechseln
    if ($('trackFollow').checked && now > d.los + 60 && !trk.switching) {
      const nx = trkNextSpec();
      if (nx && nx !== trk.spec) { trk.switching = true; openTrack(nx, true).finally(() => { trk.switching = false; }); return; }
    }
    const tile = (v, l) => tiles.push(`<div class="stat"><b>${v}</b><span>${l}</span></div>`);
    if (now < d.aos) { tile(mmss(d.aos - now), 'bis Aufgang ' + hm(d.aos)); const a = trkAt(d.aos); if (a) tile(`${Math.round(a.az)}° ${compass(a.az)}`, 'geht auf in Richtung'); }
    else if (now <= d.los) tile(mmss(d.los - now), 'bis Untergang ' + hm(d.los));
    else tile('vorbei', 'Untergang ' + hm(d.los));
    if (p) {
      tile(`${p.el.toFixed(0)}°`, 'Höhe'); tile(`${Math.round(p.az)}° ${compass(p.az)}`, 'Richtung');
      tile(`${Math.round(p.km).toLocaleString(I18N.locale)} km`, 'Entfernung');
      if (trk.hz) { const df = -trk.hz * p.rr / C_KM_S; tile(`${df >= 0 ? '+' : '−'}${Math.abs(df / 1000).toFixed(1).replace('.', DS)} kHz`, `Doppler · ${((trk.hz + df) / 1e6).toFixed(4)} MHz`); }
    }
    $('trackLive').innerHTML = tiles.join('');
    const dot = $('trackDot');
    if (dot) {
      if (p) { const [x, y] = skyXY(p.el, p.az); dot.setAttribute('cx', x.toFixed(1)); dot.setAttribute('cy', y.toFixed(1)); dot.classList.toggle('below', p.el < 0); }
      else { dot.setAttribute('cx', -20); dot.setAttribute('cy', -20); }
    }
    if (trk.map && p) {
      trk.sat.setLatLng([p.lat, p.lon]);
      trk.foot.setLatLng([p.lat, p.lon]).setRadius(R_EARTH * Math.acos(R_EARTH / (R_EARTH + p.alt)) * 1000);
    }
  }
  async function trkMap() {
    if (trk.map) { setTimeout(() => trk.map.invalidateSize(), 50); return; }
    try { await loadLeaflet(); } catch (e) { $('trackMapNote').textContent = 'Karte nicht verfügbar – der Browser erreicht cdnjs.cloudflare.com bzw. OpenStreetMap nicht.'; return; }
    const d = trk.d;
    trk.map = L.map('trackLeaflet', { worldCopyJump: true });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 10, attribution: '© OpenStreetMap' }).addTo(trk.map);
    const segs = [[]];                                      // Spur an der Datumsgrenze teilen
    d.points.forEach((p, i) => { if (i && Math.abs(p.lon - d.points[i - 1].lon) > 180) segs.push([]); segs[segs.length - 1].push([p.lat, p.lon]); });
    const line = L.polyline(segs, { color: '#2dd4bf', weight: 3 }).addTo(trk.map);
    const vis = d.points.filter(p => p.el >= 0);
    if (vis.length > 1) L.polyline(vis.map(p => [p.lat, p.lon]), { color: '#f5b942', weight: 5, opacity: .9 }).addTo(trk.map).bindTooltip('über deinem Horizont');
    L.circleMarker([d.qth.lat, d.qth.lon], { radius: 6, color: '#38bdf8', fillOpacity: 1 }).addTo(trk.map).bindTooltip(d.qth.locator || 'QTH');
    trk.foot = L.circle([d.qth.lat, d.qth.lon], { radius: 1, color: '#f5b942', weight: 1, fillOpacity: .06 }).addTo(trk.map);
    trk.sat = L.circleMarker([d.qth.lat, d.qth.lon], { radius: 7, color: '#000', weight: 1, fillColor: '#f5b942', fillOpacity: 1 }).addTo(trk.map).bindTooltip(d.name);
    trk.map.fitBounds(line.getBounds().extend([d.qth.lat, d.qth.lon]), { padding: [20, 20] });
    trkLive();
  }
  function trkView(v) {
    trk.view = v;
    document.querySelectorAll('#trackPanel [data-tv]').forEach(b => b.classList.toggle('on', b.dataset.tv === v));
    $('trackSky').hidden = v !== 'sky'; $('trackMap').hidden = v !== 'map';
    if (v === 'map') trkMap();
  }
  async function openTrack(spec, follow) {
    const [norad, aos, los, hz, ...nm] = spec.split('|');
    trk.spec = spec;
    if (follow !== undefined) $('trackFollow').checked = !!follow;
    trk.hz = Number(hz) || null;
    $('trackTitle').textContent = nm.join('|') || 'Satellit';
    $('trackSub').textContent = `${hm(Number(aos))}–${hm(Number(los))}${trk.hz ? ' · ' + (trk.hz / 1e6).toFixed(3) + ' MHz' : ''}`;
    $('trackSky').innerHTML = '<p class="hint">Bahn wird berechnet …</p>'; $('trackLive').innerHTML = '';
    $('trackPanel').hidden = false;
    try { trk.d = await api(`/api/sat/track?norad=${norad}&aos=${aos}&los=${los}`); }
    catch (e) { $('trackSky').innerHTML = `<p class="hint warn-text">${esc(e.message)}</p>`; return; }
    if (trk.map) { trk.map.remove(); trk.map = null; }
    skySVG(); trkView(trk.view); trkLive();
    clearInterval(trk.timer); trk.timer = setInterval(trkLive, 1000);
  }
  function closeTrack() { $('trackPanel').hidden = true; clearInterval(trk.timer); trk.timer = null; }
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-track]'); if (!b || !b.dataset.track) return;
    // aus der Kachel oben: immer dem nächsten Überflug folgen; aus der Liste: bei diesem bleiben
    e.preventDefault(); e.stopPropagation(); openTrack(b.dataset.track, b.id === 'ssNextTrack');
  });
  $('trackClose').addEventListener('click', closeTrack);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('trackPanel').hidden) closeTrack(); });
  document.querySelectorAll('#trackPanel [data-tv]').forEach(b => b.addEventListener('click', () => trkView(b.dataset.tv)));

  // Richtantenne: welcher Teil des Überflugs läuft durch die Keule (satellites.beam_window)
  function beamTxt(p) {
    const b = p.beam; if (!b) return '';
    if (!b.band) return '<br><span class="bad">Antenne: falsches Band</span>';
    if (!b.secs || b.secs < 60) return '<br><span>nicht im Strahl</span>';
    const hm = t => tfmt(t, { date: false, label: false });
    return `<br><span class="ok">im Strahl ${hm(b.start)}–${hm(b.end)} ${tzLabel(toDate(b.start))}, bis ${Math.round(b.max_el)}°</span>`;
  }
  // Pegelanzeige: dB über dem Rauschen (kein S-Meter – der RTL-Stick ist nicht in dBm kalibriert).
  // Balken 0–40 dB mit Skala, Zahl, Spitzenmarke (höchster Wert der letzten 10 s) und Verlauf.
  const METER_MAX = 40;
  function meterHTML(items, stale) {
    const pct = v => Math.max(0, Math.min(100, v / METER_MAX * 100));
    return items.map(it => {
      const h = (it.hist || []).filter(v => v != null), db = Number(it.db) || 0;
      const peak = h.length ? Math.max(...h.slice(-10)) : db;
      const cls = db >= 10 ? 'm-good' : db >= 3 ? 'm-mid' : 'm-low';
      let spark = '<svg class="meter-spark" viewBox="0 0 200 30" aria-hidden="true"></svg>';   // Platz immer reservieren
      if (h.length > 1) {
        const n = h.length, pts = h.map((v, k) => `${(k / (n - 1) * 200).toFixed(1)},${(30 - Math.max(0, Math.min(METER_MAX, v)) / METER_MAX * 30).toFixed(1)}`).join(' ');
        spark = `<svg class="meter-spark" viewBox="0 0 200 30" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}"/></svg>`;
      }
      return `<div class="meter-row${stale ? ' stale' : ''}"><div class="meter-head"><span class="meter-label">${esc(it.label || '')}</span><b class="meter-val ${cls}">${db.toFixed(0)} dB</b></div>
        <div class="meter-bar"><div class="meter-fill ${cls}" style="width:${pct(db)}%"></div><div class="meter-peak" style="left:${pct(peak)}%"></div></div>
        <div class="meter-scale"><span>0</span><span>10</span><span>20</span><span>30</span><span>40 dB</span></div>${spark}</div>`;
    }).join('');
  }
  // Nach einem Update läuft im offenen Browser sonst noch das alte Programm (die Kopfzeile zeigt schon die neue
  // Version, Anzeigen und Übersetzungen sind aber alt) – deshalb neu laden, sobald der Server eine andere Version hat
  const PAGE_VER = (document.querySelector('meta[name="hsp-version"]') || {}).content || '';
  let reloadPending = false;
  function checkVersion(v) {
    if (!v || !PAGE_VER || v === PAGE_VER || reloadPending) return;
    if (sessionStorage.getItem('hsp-reloaded-for') === v) return;          // nie in einer Schleife neu laden
    const busy = document.activeElement && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if (busy) return;                                                        // nicht mitten in einer Eingabe
    reloadPending = true; sessionStorage.setItem('hsp-reloaded-for', v);
    toast(EN ? `New version ${v} – reloading the page` : `Neue Version ${v} – die Seite wird neu geladen`, 3000);
    setTimeout(() => location.reload(), 2500);
  }
  // Dekodierungen aus dem Scan (1.8.169): nur lesen, was die Auswertung der Scans gefunden hat – alle 20 s, solange
  // die Karte offen und sichtbar ist; während eines Scans ein Hinweis mit dem VFO-Rad (Einträge kommen verzögert)
  let scanDecSig = '';
  // ein Eintrag je Dekodierung – im Block unter Scan und in der Kachel auf der Übersicht (1.8.181)
  const scanDecHtml = it => it.length ? it.map(e => `<div class="live-dec-ev scan-dec-ev" data-peak="${e.peak_id}" role="button" tabindex="0"><small class="muted">${esc(tfmt(e.time, { date: 'auto' }))}</small>`
      + ` <span class="badge badge-band px" title="${fmtMHz(e.freq_hz)} MHz">${esc(e.band || fmtMHz(e.freq_hz) + ' MHz')}</span> <b class="px">${esc(e.type || '')}</b>`
      + ` <span class="no-i18n scan-dec-text">${esc(e.text)}</span>${e.detail ? ` <small class="muted">${esc(e.detail)}</small>` : ''}`
      + (e.img ? `<br><img class="live-sstv" src="${esc(e.img)}" alt="SSTV-Bild" loading="lazy">` : '') + '</div>').join('')
      : `<div class="muted">${EN ? 'Nothing decoded in the last 24 h.' : 'In den letzten 24 h nichts dekodiert.'}</div>`;
  // Übersicht, Kachel „Nächste Überflüge“ (1.8.181): Reiter „Dekodierungen“ (Standard) – was die Scans dekodiert haben,
  // während eines Scans alle 15 s frisch, sonst alle 60 s; „Nächste Überflüge“ für die Satelliten. Gewählter Reiter
  // bleibt gemerkt. Abgefragt wird nur, solange die Übersicht sichtbar und der Reiter offen ist.
  let ovTab = (() => { try { return localStorage.getItem('ov.passtab') === 'pass' ? 'pass' : 'dec'; } catch (e) { return 'dec'; } })();
  let ovDecSig = null, ovDecTimer = null, ovTabInit = false;      // null: erste Antwort immer zeichnen
  function ovTabSet(t) {
    ovTab = t; try { localStorage.setItem('ov.passtab', t); } catch (e) { /* ohne Speicher */ }
    document.querySelectorAll('#ovTPass [data-ovtab]').forEach(b => { const on = b.dataset.ovtab === t; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); });
    $('ovPassBox').hidden = t !== 'pass'; $('ovDecBox').hidden = t !== 'dec';
    const tile = $('ovTPass');
    tile.dataset.ov = t === 'dec' ? 'scan:scan:panel-scandec' : 'scan:sat';
    tile.title = t === 'dec' ? (EN ? 'To Reception → Scan' : 'Zu Empfang → Scan') : (EN ? 'To Reception → Satellites' : 'Zu Empfang → Satelliten');
    if (t === 'dec') ovDecLoad();
  }
  // eine Live-Dekodierung in der Übersicht (1.8.196): wie im Live-Reiter, mit Kennzeichen „Live“ – Klick führt zu Live
  const liveDecRow = e => `<div class="live-dec-ev ov-dec-live" data-ovlive="1" role="button" tabindex="0"><small class="muted">${esc(tfmt(new Date(e.t * 1000).toISOString(), { date: 'auto' }))}</small>`
    + (e.band || e.freq_hz ? ` <span class="badge badge-band px" title="${e.freq_hz ? fmtMHz(e.freq_hz) + ' MHz' : ''}">${esc(e.band || fmtMHz(e.freq_hz) + ' MHz')}</span>` : '')
    + ` <b class="px">${esc(e.data ? (EN ? 'Data' : 'Daten') : e.type || '')}</b> <b class="ov-live-tag">Live</b>`
    + (e.snr != null ? ` <small class="muted">${e.snr > 0 ? '+' : ''}${e.snr} dB</small>` : '')
    + (e.data ? ` <span class="no-i18n scan-dec-text">${esc(dataSigText(e.data))}</span> <small class="muted no-i18n">${esc(dataSigRange(e.data))}</small>`
      : ` <span class="no-i18n scan-dec-text">${esc(e.text || '')}</span>${e.detail ? ` <small class="muted">${esc(e.detail)}</small>` : ''}`)
    + (e.img ? `<br><img class="live-sstv" src="${esc(e.img)}" alt="SSTV-Bild" loading="lazy">` : '') + '</div>';
  let liveOn = false;
  async function ovDecLoad() {
    clearTimeout(ovDecTimer); ovDecTimer = null;
    if (curView !== 'overview' || ovTab !== 'dec') return;
    const busy = lastStatus && (lastStatus.state === 'running' || lastStatus.state === 'queued');
    let passOn = false;
    if (!document.hidden) {
      try { passOn = ovPassLive((await api('/api/sat/live')).live); } catch (e) { /* ältere Version oder nichts */ }
      // 1.8.196: dazu, was Live gerade dekodiert (auch Dauerwache) – nach Zeit mit den Scan-Dekodierungen gemischt
      const [d, lv] = await Promise.all([api('/api/scan/decodes').catch(() => null), api('/api/live/status').catch(() => null)]);
      liveOn = !!(lv && lv.active);
      const lev = liveOn && lv.decode ? (lv.decode.events || []) : [];
      if (d || lev.length) {
        const it = [...((d && d.items) || []).map(x => ({ x, ts: Date.parse(x.time) || 0 })), ...lev.map(x => ({ x, ts: (x.t || 0) * 1000, live: true }))]
          .sort((a, b) => b.ts - a.ts).slice(0, 12), w = $('ovDecWait');
        w.hidden = !busy;
        if (busy) w.textContent = EN ? 'Scan running – new decodes appear as soon as a window has been analysed …' : 'Scan läuft – neue Dekodierungen erscheinen, sobald ein Fenster ausgewertet ist …';
        const sig = it.map(e => e.live ? 'L' + e.x.seq : e.x.peak_id + e.x.type).join(',');
        if (sig !== ovDecSig) {
          ovDecSig = sig;
          $('ovDecList').innerHTML = it.length ? it.map(e => e.live ? liveDecRow(e.x) : scanDecHtml([e.x])).join('') : scanDecHtml([]);
        }
      }
    }
    ovDecTimer = setTimeout(ovDecLoad, passOn ? 8000 : busy || liveOn ? 15000 : 60000);
  }
  // Satelliten-Überflug (1.8.185): was schon während des Überflugs dekodiert wurde – APRS-Pakete sofort, SSTV als
  // wachsende Vorschau. Steht oben in „Dekodierungen“, bis eine Stunde nach dem Überflug. Rückgabe: läuft gerade.
  let ovPassSig = '';
  function ovPassLive(L) {
    const box = $('ovPassLive');
    if (!L || !L.sat) { box.hidden = true; ovPassSig = ''; return false; }
    const ims = Object.entries(L.images || {}), ev = L.events || [];
    const sig = [L.active, L.seq, ev.length, ims.map(([, x]) => x.t).join()].join('|');
    box.hidden = false;
    if (sig === ovPassSig) return !!L.active;
    ovPassSig = sig;
    const when = L.active ? (EN ? 'pass running – decoding live' : 'Überflug läuft – wird live dekodiert')
      : (EN ? `pass ended ${tfmt(new Date(L.ended * 1000).toISOString(), { date: false })} – the full evaluation follows` : `Überflug vorbei ${tfmt(new Date(L.ended * 1000).toISOString(), { date: false })} – die gründliche Auswertung folgt`);
    box.innerHTML = `<div class="ovpl-head"><b class="no-i18n">🛰 ${esc(L.sat)}</b> <small class="${L.active ? 'teal' : 'muted'}">${esc(when)}</small></div>`
      + ims.map(([, x]) => `<div class="ovpl-img"><img src="/api/sat/live/img?f=${encodeURIComponent(x.file)}&v=${Math.round(x.t)}" alt="SSTV" loading="lazy">`
        + `<small class="muted no-i18n">SSTV ${esc(x.mode || '')} · ${Math.round((x.complete || 0) * 100)} % ${EN ? 'of the lines' : 'der Zeilen'} · ${esc(x.label || '')}</small></div>`).join('')
      + (ev.length ? `<div class="live-dec-list ovpl-ev">${ev.slice(0, 12).map(e => `<div class="live-dec-ev"><small class="muted">${esc(tfmt(new Date(e.t * 1000).toISOString(), { date: false }))}</small> <b class="px">${esc(e.type)}</b> <span class="no-i18n">${esc(e.text)}</span></div>`).join('')}</div>`
        : (!ims.length ? `<div class="muted">${EN ? 'Nothing decoded yet.' : 'Noch nichts dekodiert.'}</div>` : ''));
    return !!L.active;
  }
  async function loadScanDecodes() {
    let d; try { d = await api('/api/scan/decodes'); } catch (e) { return; }
    const it = d.items || [], busy = lastStatus && (lastStatus.state === 'running' || lastStatus.state === 'queued');
    const w = $('scanDecWait'); w.hidden = !busy;
    if (busy) w.textContent = EN ? 'Scan running – new decodes appear after each window has been analysed …' : 'Scan läuft – neue Dekodierungen erscheinen, sobald ein Fenster ausgewertet ist …';
    $('scanDecCount').textContent = it.length ? String(it.length) : '';
    const sig = it.map(x => x.peak_id + x.type).join(',');
    if (sig === scanDecSig) return; scanDecSig = sig;
    $('scanDecList').innerHTML = scanDecHtml(it);
    cardStatus('panel-scandec', it.length ? (EN ? `${it.length} in 24 h` : `${it.length} in 24 h`) : (EN ? 'none' : 'keine'));
  }
  const scanDecTick = () => { const v = document.querySelector('.view[data-view="scan"]'); if (v && !v.hidden && !document.hidden && panelOpen('panel-scandec')) loadScanDecodes(); };
  setInterval(scanDecTick, 20000);
  setTimeout(scanDecTick, 1500);
  document.addEventListener('layoutchange', () => setTimeout(scanDecTick, 50));                 // aufgeklappt
  document.addEventListener('click', e => { if (e.target.closest && e.target.closest('[data-main], #subTabs [data-sview]')) setTimeout(scanDecTick, 300); });
  $('scanDecList').addEventListener('click', e => { const x = e.target.closest('[data-peak]'); if (!x) return;   // zum Treffer
    filter.id = x.dataset.peak; $('hits').innerHTML = ''; showView('hits'); loadHits(); });
  async function pollStatus() {
    if (document.visibilityState === 'hidden') return;           // verdeckt: ruhen (1.8.214), beim Zurückkommen sofort
    let s;
    try { s = await api('/api/status'); } catch (e) { setPill('Server nicht erreichbar', 'error'); return; }
    checkVersion(s.version);
    if (s.hardware && settings) hardwareChanged(s.hardware);
    const busy = s.state === 'running' || s.state === 'queued';
    const lw = s.live_watch;
    if (lw && !busy) {
      const end = lw.until ? ' · bis ' + tfmt(lw.until, { date: false }) : '';
      setPill(lw.paused_for ? `Dauerwache pausiert (${whyText(lw.paused_for)})` : `Dauerwache ${(lw.freq_hz / 1e6).toFixed(3)} ${String(lw.mode || '').toUpperCase()}${end}`, 'running');
    } else if (s.live_active && !busy) { setPill('Live-Empfang', 'running'); }
    // ein Fehler von vor über einer Stunde ist Vergangenheit: neutral „Bereit“, der Grund steht klein darunter
    const stale = s.state === 'error' && s.updated_at && Date.now() - new Date(s.updated_at).getTime() > 3600e3;
    if (stale) s = Object.assign({}, s, { state: 'idle', message: `Letzter Scan fehlgeschlagen (${fmtRel(s.updated_at)}): ${s.message || ''}` });
    $('scanTitle').textContent = humanState(s);
    $('scanMsg').textContent = s.message || '';
    $('scanMsg').classList.toggle('muted', !!stale);
    $('progressBar').style.width = (busy ? s.progress : (s.state === 'done' ? 100 : 0)) + '%';
    // Pegelanzeige bleibt immer stehen (kein Ein- und Ausblenden, das Layout springt sonst):
    // ohne Messung leerer Balken, ältere Werte (zwischen Fenstern/Bändern) abgeblendet
    const sm = $('scanMeter'), mi = busy && s.meter && s.meter.items && s.meter.items.length ? s.meter.items : null;
    sm.innerHTML = mi ? meterHTML(mi, (s.meter.age_s || 0) > 10)
      : meterHTML([{ label: busy ? 'Pegel – noch keine Messung' : 'Pegel – kein Scan aktiv', db: 0, hist: [] }], true);
    if (!((s.live_active || s.live_watch) && !busy)) setPill(busy ? `${humanState(s)} ${s.progress}%` : humanState(s), s.state === 'error' ? 'error' : busy ? 'running' : (s.state === 'done' ? 'done' : ''));
    const btn = $('scanNow'); btn.disabled = busy; btn.textContent = busy ? 'Scan läuft …' : 'Jetzt scannen';
    lastStatus = s;
    meshBoardTick(s.mesh_board || {});
    const pend = (s.hardware && s.hardware.rtlsdr && s.hardware.rtlsdr.pending) || 0;
    const tsys = tabBtn('system');
    if (tsys) { const n = tsys.querySelector('.n'); if (pend && !n) tsys.insertAdjacentHTML('beforeend', '<span class="n">!</span>'); if (!pend && n) n.remove(); }
    if (pend && !window._stickToast) { window._stickToast = true; toast('Neuer SDR-Stick erkannt – unter System → Geräte festlegen, was er sein soll.', 8000); }
    if (!pend) window._stickToast = false;
    $('scanStop').hidden = !(s.state === 'running');
    $('scanStop').textContent = s.phase === 'satellite' ? 'Aufnahme abbrechen' : 'Scan abbrechen';
    const nextPast = s.next_scan_at && new Date(s.next_scan_at) < Date.now();
    const pp = s.scan_postponed;
    $('nextRun').textContent = s.scan_interval_minutes === 0 ? 'aus' : busy ? 'läuft gerade'
      : s.scan_not_needed ? (EN ? 'not needed – satellites only' : 'nicht nötig – nur Satelliten')      // 1.8.285
      : pp && nextPast ? `${EN ? 'after pass' : 'nach Überflug'} ${pp.name} (${tfmt(pp.until, { date: false })})`
      : (s.next_scan_at ? (nextPast ? 'fällig – startet gleich' : `${fmtTime(s.next_scan_at, false)} · ${fmtRel(s.next_scan_at)}`) : '–');
    liveBanner(s, busy);
    holdBanner(s);
    if (s.hold && !busy && !s.live_active && !s.live_watch) setPill(EN ? 'Stopped (power cut)' : 'Angehalten (Stromausfall)', 'error');
    ovStatus();
    // nur bei einem Fehler, der gerade passiert (nicht beim Öffnen der Seite für einen alten Lauf)
    if (s.state === 'error' && lastState && lastState !== 'error') { toast('Scan fehlgeschlagen: ' + (s.message || ''), 8000); const tb = tabBtn('logs'); if (tb && !tb.querySelector('.n')) tb.insertAdjacentHTML('beforeend', '<span class="n">!</span>'); }
    if (lastState && lastState !== s.state && (s.state === 'done' || s.state === 'error' || s.state === 'cancelled')) { refreshData(); if (s.state === 'done') toast('Scan abgeschlossen – Treffer aktualisiert'); }
    if (busy && s.phase !== 'scan' && lastState === 'running') { /* Zwischenstände während der Auswertung */ }
    lastState = s.state;
  }
  // Zu einer Karte springen, ohne dass sie unter der klebenden Kopfzeile und den Reitern verschwindet
  // (scrollIntoView setzte die Karte ganz nach oben – der Anfang lag dann unter der Kopfzeile)
  function scrollToPanel(el) {
    if (!el) return;
    const pv = el.closest('section.view');
    if (pv && (pv.hidden || el.classList.contains('sub-off'))) { showView(pv.dataset.view, el.dataset.sub || null); setTimeout(() => scrollToPanel(el), 60); return; }
    const sticky = [...document.querySelectorAll('.topbar, .tabs-main, .subtabs')]
      .filter(x => getComputedStyle(x).position === 'sticky' && x.offsetParent !== null)
      .reduce((h, x) => Math.max(h, x.getBoundingClientRect().bottom), 0);
    const y = window.scrollY + el.getBoundingClientRect().top - sticky - 10;
    window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  }
  // Live belegt den Empfänger: Scans ruhen. Das steht auf jedem Reiter, damit es beim Herumprobieren nicht untergeht.
  function liveBanner(s, busy) {
    const lw = s.live_watch, lp = s.live_paused, on = !!(s.live_active || lw || lp);
    $('liveBanner').hidden = !on || busy;
    if (!on || busy) { $('scanNow').title = ''; live.srvActive = false; liveListenUI(); return; }
    const what = lw ? `${EN ? 'Continuous watch' : 'Dauerwache'} ${(lw.freq_hz / 1e6).toFixed(4)} MHz ${String(lw.mode || '').toUpperCase()}${lw.until ? (EN ? ' until ' : ' bis ') + tfmt(lw.until, { date: false }) : ''}${lw.paused_for ? (EN ? ' (paused: ' : ' (pausiert: ') + whyText(lw.paused_for) + ')' : ''}` : lp ? `${EN ? 'Live' : 'Live'} ${(lp.freq_hz / 1e6).toFixed(4)} MHz ${String(lp.mode || '').toUpperCase()} ${EN ? '(paused: ' : '(pausiert: '}${whyText(lp.why)}${EN ? ', continues afterwards)' : ', geht danach weiter)'}` : (EN ? 'Live reception running' : 'Live-Empfang läuft');
    $('liveBannerText').textContent = lp && !lw && !s.live_active ? what : EN ? `${what} – scans pause until Live is stopped. Satellite passes and the start of a schedule interrupt briefly.` : `${what} – Scans ruhen, bis Live beendet ist. Satellitenüberflüge und der Beginn eines Zeitplans unterbrechen kurz.`;
    $('liveBannerGo').hidden = curView === 'live';
    live.srvActive = !!(s.live_active || lw) && !lp;           // auf dem Pi läuft etwas zum Mithören (1.8.221)
    liveListenUI();
    $('scanNow').title = 'Live-Empfang läuft – erst Live beenden';
    if (s.scan_interval_minutes !== 0 && !s.scan_not_needed) $('nextRun').textContent = 'nach Live-Empfang';
  }
  $('liveBannerGo').addEventListener('click', () => showView('live'));
  // nach Stromausfall angehalten (bin/powerhold.py, 1.8.78): Leiste oben auf jedem Reiter
  function holdBanner(s) {
    const h = s.hold;
    $('holdBanner').hidden = !h;
    if (h) $('holdBannerText').textContent = EN
      ? `Stopped after a power cut or crash (${tfmt(h.since, { date: true })}) – no automatic scans, schedules, passes or watch until you release.`
      : `Nach Stromausfall oder Absturz angehalten (${tfmt(h.since, { date: true })}) – kein Scan im Takt, keine Zeitpläne, Überflüge oder Dauerwache, bis du freigibst.`;
    if (s.after_power_loss && document.activeElement !== $('afterPowerLoss')) $('afterPowerLoss').value = s.after_power_loss;
  }
  $('holdRelease').addEventListener('click', async () => {
    try { await post('/api/hold', { release: true }); $('holdBanner').hidden = true; toast(EN ? '✓ released – everything runs to plan again' : '✓ freigegeben – alles läuft wieder nach Plan'); }
    catch (e) { toast((EN ? 'Error: ' : 'Fehler: ') + e.message); }
  });
  $('afterPowerLoss').addEventListener('change', async e => {
    try { await post('/api/hold', { mode: e.target.value }); toast(EN ? '✓ saved' : '✓ gespeichert'); }
    catch (err) { toast((EN ? 'Error: ' : 'Fehler: ') + err.message); }
  });
  $('liveBannerStop').addEventListener('click', async () => {
    if (!confirm(EN ? 'Stop Live reception (and the continuous watch)? Scans then run to plan again.' : 'Live-Empfang beenden (auch die Dauerwache)? Danach laufen die Scans wieder nach Plan.')) return;
    await liveStop(); toast('Live beendet – Scans laufen wieder nach Plan'); pollStatus();
  });
  function setPill(text, cls) { const p = $('statusPill'); p.className = 'status-pill ' + (cls || ''); $('statusPillText').textContent = text; requestAnimationFrame(() => headFit()); }   // erst nach der Übersetzung messen
  // Handy (1.8.288): große Systemschrift → „Ber…“. Passt der Status nicht, wird der Schriftzug kleiner (hd1) oder fällt weg (hd2)
  let headKey = '';
  function headFit() {
    const bar = document.querySelector('.topbar'), t = $('statusPillText'); if (!bar || !t) return;
    const key = [t.textContent, innerWidth, $('noticePill').hidden, $('updatePill').hidden].join('|');
    if (key === headKey) return;
    headKey = key; bar.classList.remove('hd1', 'hd2');
    if (innerWidth > 640) return;
    for (const c of ['hd1', 'hd2']) { if (t.scrollWidth <= t.clientWidth + 1) break; bar.classList.add(c); }
  }
  // Manche Android-Browser (z. B. DuckDuckGo) melden Ränder für Status- und Navigationsleiste, zeichnen die Seite aber gar
  // nicht darunter: oben und unten blieb leerer Platz. Passt die Seite samt oberem Rand auf den Schirm, ist er falsch.
  function insetFit() {
    if (!/Android/i.test(navigator.userAgent) || /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || '')) return;
    const h = document.documentElement; h.classList.remove('no-inset');
    const p = document.createElement('div'); p.style.cssText = 'position:fixed;visibility:hidden;height:env(safe-area-inset-top,0px)';
    document.body.appendChild(p); const top = p.offsetHeight; p.remove();
    h.classList.toggle('no-inset', top > 0 && innerHeight + top <= screen.height + 2);
  }
  insetFit(); addEventListener('resize', () => { insetFit(); headFit(); });
  document.addEventListener('fullscreenchange', () => setTimeout(insetFit, 300));
  $('scanStop').addEventListener('click', async () => {
    const sat = lastStatus && lastStatus.phase === 'satellite';
    if (!confirm(sat ? 'Satellitenaufnahme abbrechen? Bisher Aufgenommenes wird noch ausgewertet.' : 'Laufenden Scan abbrechen?')) return;
    try { await post('/api/scan-stop'); toast(sat ? 'Aufnahme wird abgebrochen …' : 'Scan wird abgebrochen …'); } catch (e) { toast('Fehler: ' + e.message); }
  });
  $('scanNow').addEventListener('click', async () => {
    if (!settings.selected_bands.length) { note($('scanSaveNote'), 'Mindestens ein Band auswählen', true); return; }
    clearTimeout(saveTimer);
    try {
      await post('/api/settings', { selected_bands: settings.selected_bands, selected_segments: settings.selected_segments, scan_interval_minutes: Number($('interval').value) });
      const r = await post('/api/scan-now');
      if (r.nothing) { note($('scanSaveNote'), I18N.t(r.note)); return; }          // nur „Satelliten“ gewählt: Hinweis, kein Fehler (1.8.285)
      note($('scanSaveNote'), r.already_running ? 'Scan läuft bereits' : (r.fallback ? '✓ Scan direkt gestartet (Scheduler-Dienst läuft nicht!)' : '✓ Scan angefordert'));
      pollStatus();
    } catch (e) { note($('scanSaveNote'), 'Fehler: ' + e.message, true); }
  });

  // ---------- Daten: Statistik, Verlauf, Treffer ----------
  async function refreshData() { await Promise.allSettled([loadStats(), loadRuns(), loadHits(), loadDeletionLog(), loadLog(), loadScanSummary()]); }

  async function loadStats() {
    const s = await api('/api/stats');
    $('statTotal').textContent = s.hits_total;
    $('statNew').textContent = s.hits_new;
    const th = tabBtn('hits'); if (th) { const keep = th.querySelector('.board-n'); th.innerHTML = (EN ? 'Heard' : 'Gehört') + (s.hits_new ? `<span class="n" title="${EN ? 'new in the last run – tap to show only these' : 'neu im letzten Lauf – antippen zeigt nur diese'}">${s.hits_new}</span>` : ''); if (keep) th.appendChild(keep); }
    $('statLastHits').textContent = s.last_run ? s.last_run.peaks : '–';
    $('statRejected').textContent = s.last_run ? s.last_run.rejected : '–';
    if (s.last_run) {
      $('lastRun').textContent = `${fmtTime(s.last_run.started_at)} · ${fmtRel(s.last_run.started_at)}`;
      $('lastDuration').textContent = fmtDur(s.last_run.duration_s);
    }
    renderFilterBands(s.per_band || {});
  }
  function renderFilterBands(counts) {
    const root = $('filterBands'); root.innerHTML = '';
    const mk = (name, label) => { const c = chip(`${label}${counts[name] != null ? ` <span class="n">${counts[name]}</span>` : ''}`, filter.band === name); c.addEventListener('click', () => { filter.band = name; localStorage.setItem('f.band', name); renderFilterBands(counts); loadHits(); }); root.appendChild(c); };
    mk('all', 'Alle');
    bandplan.filter(b => !isMore(b)).forEach(b => mk(b.name, b.name));
    const more = bandplan.filter(isMore);
    if (!more.length) return;
    if (showMoreFilter || more.some(b => b.name === filter.band)) more.forEach(b => mk(b.name, b.name));
    else { const c = chip('…', false, 'chip-more'); c.title = 'weitere'; c.addEventListener('click', () => { showMoreFilter = true; renderFilterBands(counts); }); root.appendChild(c); }
  }
  let showMoreFilter = false;
  const runsPage = { offset: 0, per: Number(localStorage.getItem('runs.per') || 25), total: 0 };
  async function loadRuns() {
    $('runsPerPage').value = String(runsPage.per);
    const d = await api(`/api/runs?limit=${runsPage.per}&offset=${runsPage.offset}`);
    runsPage.total = d.total;
    const dev = { pmsdr: devName('pmsdr'), rtlsdr: devName('rtlsdr') };
    $('runsTable').querySelector('tbody').innerHTML = d.runs.map(r => {
      const st = { success: 'ok', failed: 'Fehler', running: 'läuft', aborted: 'abgebrochen', cancelled: 'abgebrochen' }[r.status] || r.status;
      const hpb = r.hits_per_band || {};
      const bands = (r.bands || []).map(b => hpb[b] ? `${esc(b)} <span class="n">${hpb[b]}</span>` : esc(b)).join(', ') || '<span class="muted">–</span>';
      const why = r.reason ? `<div class="run-why">${esc(r.reason)}</div>` : '';
      const cont = (r.contests || []).length ? `<div class="run-contest" title="${EN ? 'contest calendar (afu.tools)' : 'Contest-Kalender (afu.tools)'}">🏁 Contest: ${esc(r.contests.join(', '))}</div>` : '';
      return `<tr title="Lauf ${r.id}"><td>${fmtTime(r.started_at)}<br><small class="muted">${r.finished_at ? 'bis ' + fmtTime(r.finished_at, false) : ''}</small></td>
        <td>${r.device ? `<small class="muted">${r.device.split(',').map(x => dev[x] || x).join(' + ')}</small><br>` : ''}${bands}${cont}</td>
        <td class="${r.status === 'success' ? 'ok' : r.status === 'running' ? '' : r.status === 'cancelled' ? 'muted' : 'bad'}">${st}${why}</td>
        <td>${r.peaks ?? ''}${r.rejected ? ` <small class="muted">/ ${r.rejected}</small>` : ''}</td><td>${r.tunes ?? ''}</td><td>${fmtDur(r.duration_s)}</td></tr>`;
    }).join('') || '<tr><td colspan="6">noch kein Lauf</td></tr>';
    if (runsPage.offset === 0) {                         // Kurzzustand: der letzte Lauf
      const r0 = d.runs[0];
      const st0 = r0 && ({ success: EN ? 'ok' : 'ok', failed: EN ? 'error' : 'Fehler', running: EN ? 'running' : 'läuft', aborted: EN ? 'aborted' : 'abgebrochen', cancelled: EN ? 'cancelled' : 'abgebrochen' }[r0.status] || r0.status);
      cardStatus('panel-runs', r0 ? (EN ? `last run ${fmtTime(r0.started_at)} · ${st0}` : `letzter Lauf ${fmtTime(r0.started_at)} · ${st0}`) : (EN ? 'no run yet' : 'noch kein Lauf'), !!r0 && r0.status === 'failed');
    }
    const a = d.total ? runsPage.offset + 1 : 0, b = Math.min(d.total, runsPage.offset + runsPage.per);
    $('runsPos').textContent = `${a}–${b} von ${d.total}`;
    $('runsPrev').disabled = runsPage.offset === 0; $('runsNext').disabled = b >= d.total;
  }
  $('runsPerPage').addEventListener('change', e => { runsPage.per = Number(e.target.value); runsPage.offset = 0; localStorage.setItem('runs.per', runsPage.per); loadRuns(); });
  $('runsPrev').addEventListener('click', () => { runsPage.offset = Math.max(0, runsPage.offset - runsPage.per); loadRuns(); });
  $('runsNext').addEventListener('click', () => { runsPage.offset += runsPage.per; loadRuns(); });
  async function loadDeletionLog() {
    const d = await api('/api/deletion-log');
    // 1.8.218: maskiert – die Notiz kann dekodierten Text aus dem Funk enthalten
    $('deletionLog').innerHTML = d.entries.slice(0, 50).map(e => `<li>${fmtTime(e.deleted_at)} · ${esc(e.action)} · ${esc(e.band || '')} ${e.rf_hz ? fmtMHz(e.rf_hz) + ' MHz' : ''} ${esc(e.note || '')}</li>`).join('') || '<li>leer</li>';
  }
  async function loadLog() { try { const d = await api('/api/log?n=80'); $('scanLog').textContent = d.lines.join('\n'); } catch (e) { } }

  // ---------- Treffer ----------
  let hitsTimer;
  // Treffer seitenweise (1.8.31): „pro Seite“ steht im Ansicht-Profil auf dem Pi (hits.per), die Filter (f.*) ebenso;
  // ändert sich ein Filter, geht es auf Seite 1 zurück
  const hitsPage = { offset: 0, per: [5, 10, 25, 50, 100, 200].includes(Number(localStorage.getItem('hits.per'))) ? Number(localStorage.getItem('hits.per')) : 50, sig: '', total: 0 };
  async function loadHits() {
    const qs = new URLSearchParams({ band: filter.band, mode: filter.mode, sort: filter.sort, q: filter.q, protected: filter.protected ? '1' : '0', audio: filter.audio ? '1' : '0', interference: filter.interf ? '1' : '0' });
    if (filter.id) qs.set('id', filter.id);
    if (filter.last) qs.set('last', '1');
    const sig = qs.toString();
    if (sig !== hitsPage.sig) { hitsPage.sig = sig; hitsPage.offset = 0; }
    qs.set('limit', String(filter.id ? 1 : hitsPage.per)); qs.set('offset', String(filter.id ? 0 : hitsPage.offset));
    const d = await api('/api/hits?' + qs);
    hitsPage.total = d.total || 0;
    if (!filter.id && hitsPage.offset > 0 && hitsPage.offset >= hitsPage.total) {   // Seite leer (gelöscht, weniger Treffer)
      hitsPage.offset = Math.max(0, Math.floor((hitsPage.total - 1) / hitsPage.per) * hitsPage.per);
      return loadHits();
    }
    const root = $('hits');
    root.querySelectorAll('.hits-day').forEach(x => x.remove());      // Tagesüberschriften neu setzen (s. u.)
    const seen = new Set();
    let anchor = null;
    for (const h of d.hits) {
      seen.add(h.id);
      let el = cards.get(h.id);
      if (!el) { el = buildCard(h); cards.set(h.id, el); } else updateCard(el, h);
      // in richtiger Reihenfolge einsortieren, ohne alles neu zu bauen
      if (anchor ? el.previousElementSibling !== anchor : root.firstElementChild !== el) root.insertBefore(el, anchor ? anchor.nextElementSibling : root.firstElementChild);
      anchor = el;
    }
    for (const [id, el] of cards) if (!seen.has(id)) { el.remove(); cards.delete(id); open.delete(id); }
    // nach Zeit sortiert: Überschrift je Tag (Heute, Gestern, Fr 13.11.2026) – trennt die Liste in Abschnitte
    if ((filter.sort || 'time') === 'time' && d.hits.length > 1 && !filter.id) {
      const key = t => { const p = tparts(toDate(t)); return `${p.Y}-${p.M}-${p.D}`; };
      const n = {}; d.hits.forEach(h => { const k = key(h.time); n[k] = (n[k] || 0) + 1; });
      const today = key(new Date()), yest = key(new Date(Date.now() - 864e5));
      let last = null;
      for (const h of d.hits) {
        const k = key(h.time); if (k === last) continue; last = k;
        const div = document.createElement('div'); div.className = 'hits-day';
        div.innerHTML = `<span>${k === today ? (EN ? 'Today' : 'Heute') : k === yest ? (EN ? 'Yesterday' : 'Gestern') : tday(h.time) + ' ' + tdate(h.time)}</span><small>${n[k]} ${EN ? (n[k] === 1 ? 'hit' : 'hits') : 'Treffer'}</small>`;
        root.insertBefore(div, cards.get(h.id));
      }
    }
    const hA = hitsPage.total ? hitsPage.offset + 1 : 0, hB = hitsPage.offset + d.hits.length;
    const pos = hitsPage.total > hitsPage.per ? (EN ? `${hA}–${hB} of ${hitsPage.total}` : `${hA}–${hB} von ${hitsPage.total}`) : '';
    $('hitCount').textContent = pos ? (EN ? `${pos} hits` : `${pos} Treffern`) : (EN ? `${hitsPage.total} ${hitsPage.total === 1 ? 'hit' : 'hits'}` : `${hitsPage.total} Treffer`);
    $('hitsPos').textContent = pos;
    document.querySelectorAll('[data-hits-pager]').forEach(pg => {
      // oben nur ◀ ▶, wenn es mehr als eine Seite gibt; unten zusätzlich „pro Seite“, sobald mehr als 25 Treffer da sind
      const bottom = !!pg.querySelector('#hitsPerPage');
      pg.hidden = !!filter.id || (bottom ? hitsPage.total <= 25 : hitsPage.total <= hitsPage.per);
      pg.querySelector('[data-hp=prev]').disabled = hitsPage.offset === 0;
      pg.querySelector('[data-hp=next]').disabled = hB >= hitsPage.total;
    });
    if (filter.id) {                                  // nur ein Treffer (aus der Stationsübersicht): Rückweg anbieten
      $('hitCount').innerHTML = `${EN ? 'Hit' : 'Treffer'} #${filter.id} <button type="button" class="btn btn-small" id="hitIdClear">alle Treffer zeigen</button>`;
      $('hitIdClear').addEventListener('click', () => { filter.id = null; root.innerHTML = ''; loadHits(); });
      const c = root.querySelector('.hit'); if (c && !c.classList.contains('open')) c.querySelector('.hit-head, summary')?.click();
    }
    if (filter.last && !filter.id) {                  // nur der letzte Lauf: Zeitraum nennen, Rückweg anbieten
      const L = d.last_run, hm = t => t ? tfmt(t, { date: false, label: false }) : '…';
      $('hitCount').innerHTML = `${pos || hitsPage.total} ${EN ? 'hits of the last run' : 'Treffer im letzten Lauf'}${L ? ` (${hm(L.from)}–${hm(L.to)} ${tzLabel()})` : ''} <button type="button" class="btn btn-small" id="hitLastClear">${EN ? 'show all hits' : 'alle Treffer zeigen'}</button>`;
      $('hitLastClear').addEventListener('click', () => setLastFilter(false));
    }
    $('statNew').closest('.stat').classList.toggle('active', !!filter.last);
    $('hitsEmpty').hidden = d.hits.length > 0;
  }
  $('hitsPerPage').value = String(hitsPage.per);
  $('hitsPerPage').addEventListener('change', e => { hitsPage.per = Number(e.target.value); hitsPage.offset = 0; localStorage.setItem('hits.per', String(hitsPage.per)); loadHits(); });
  document.querySelectorAll('[data-hits-pager] [data-hp]').forEach(b => b.addEventListener('click', async () => {
    hitsPage.offset = b.dataset.hp === 'prev' ? Math.max(0, hitsPage.offset - hitsPage.per) : hitsPage.offset + hitsPage.per;
    await loadHits();
    if (b.closest('.hits-pager')) $('panel-hits-2').scrollIntoView({ block: 'start', behavior: 'smooth' });   // unten geblättert: nach oben
  }));
  function setLastFilter(on) { filter.last = on; $('hits').innerHTML = ''; cards.clear(); loadHits(); }
  $('statNew').closest('.stat').addEventListener('click', () => setLastFilter(!filter.last));

  function badges(h) {
    return `<span class="badge badge-band">${h.band}</span>${h.device === 'rtlsdr' ? `<span class="badge badge-device">${esc(devName('rtlsdr'))}</span>` : ''}<span class="badge badge-mode px ${h.mode}">${esc(I18N.t(h.mode_label || ''))}${h.sideband ? ' ' + h.sideband : ''}</span>${h.audio === 'ton' ? '<span class="badge badge-audio">🔊 Ton</span>' : h.audio === 'traeger' ? '<span class="badge badge-quiet">nur Träger</span>' : ''}${h.is_new ? '<span class="badge badge-new">neu</span>' : ''}${h.protected ? '<span class="badge badge-prot">★ geschützt</span>' : ''}${h.watch ? `<span class="badge badge-watch px" title="Beobachtungsliste">🔔 ${esc(h.watch)}</span>` : ''}${(h.decodes || []).filter(d => d.ps).map(d => `<span class="badge badge-rds px" title="RDS-Sendername">📻 ${esc(d.ps)}</span>`).join('')}${h.interference ? '<span class="badge badge-interf" title="Gelernte Störlinie – siehe Stationen → Störlinien">⚡ Störlinie</span>' : ''}${h.repeater ? `<span class="badge badge-watch px no-i18n" title="Relais (afu.tools)">📡 ${esc(h.repeater.call)}</span>` : ''}${h.xota ? xoBadge(h.xota, true) : ''}${h.rare ? `<span class="badge dx-stufe dx-${esc(h.rare.stufe)} no-i18n" title="${esc((EN ? 'currently spotted as rare (afu.tools): ' : 'gerade selten gespottet (afu.tools): ') + (h.rare.entitaet || ''))}">🔥 ${esc(h.rare.call)}</span>` : ''}`;
  }
  function buildCard(h) {
    const el = document.createElement('article'); el.className = 'hit'; el.dataset.id = h.id;
    el.innerHTML = `
      <div class="hit-head" role="button" tabindex="0" aria-expanded="false">
        <div class="hit-main">
          <div class="hit-freq">${fmtMHz(h.rf_hz)} <small>MHz</small></div>
          <div class="hit-badges"></div>
          <div class="hit-sub"></div>
        </div>
        <span class="hit-toggle" aria-hidden="true">›</span>
      </div>
      <div class="hit-body"></div>`;
    const head = el.querySelector('.hit-head');
    const toggle = () => { const o = !el.classList.contains('open'); el.classList.toggle('open', o); head.setAttribute('aria-expanded', o); if (o) { open.add(h.id); if (!el.querySelector('.hit-body').childElementCount) fillBody(el, h); } else open.delete(h.id); };
    head.addEventListener('click', toggle);
    head.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    updateCard(el, h);
    return el;
  }
  const DIGITAL = ['ft8', 'ft4', 'wspr', 'cw', 'rtty', 'aprs', 'pocsag', 'data', 'digital', 'sstv', 'dv', 'navtex', 'wefax', 'apt', 'lrpt', 'packet'];
  const VOICE = ['voice', 'relais', 'fm', 'am', 'wfm', 'ssb'];
  function updateCard(el, h) {
    el.__hit = h;
    // Farbstreifen links nach Art: Satellit, Digitalbetrieb, Sprache (neu/geschützt haben Vorrang)
    el.dataset.kind = h.band === 'Satelliten' ? 'sat' : DIGITAL.includes(h.mode) ? 'digital' : VOICE.includes(h.mode) ? 'voice' : 'other';
    el.classList.toggle('is-new', h.is_new);
    el.classList.toggle('is-protected', h.protected);
    el.querySelector('.hit-freq').innerHTML = `${fmtMHz(h.rf_hz)} <small>MHz</small>`;
    el.querySelector('.hit-badges').innerHTML = badges(h);
    const dec = decodeSummary(h);
    el.querySelector('.hit-sub').innerHTML = `${h.snr_db.toFixed(0)} dB SNR · ${esc(fmtTime(h.time))}${h.antenna ? ` · <span title="Antenne">📡 ${esc(h.antenna)}</span>` : ''}${h.note ? ' · ' + esc(h.note) : ''}${dec ? `<span class="px"> · ${esc(dec)}</span>` : ''}`;
    // Detailbereich nur neu füllen, wenn offen und nichts spielt
    const body = el.querySelector('.hit-body');
    if (el.classList.contains('open') && body.childElementCount && !anyPlaying(body) && document.activeElement?.closest?.('.hit-body') !== body) {
      if (JSON.stringify(body.__data) !== JSON.stringify(h)) fillBody(el, h);
    }
  }
  function anyPlaying(root) { return [...root.querySelectorAll('audio')].some(a => !a.paused); }

  function player(title, src, extra = '') {
    return `<div class="player"><div class="player-title"><span>${title}</span>${extra}</div><audio controls preload="none" src="${src}"></audio></div>`;
  }
  // Satellit in der Trefferkarte: Kanal, Überflug, Lage beim Treffer (beim Aufklappen vom Pi berechnet)
  const SATINFO = new Map();
  function satInfoHtml(d) {
    return (d.sections || []).map(sec => `<section class="kv-sec"><h4>${esc(sec.title)}</h4><dl class="kv">${sec.rows.map(r =>
      `<dt>${esc(r[0])}</dt><dd>${esc(r[1])}</dd>`).join('')}</dl></section>`).join('');
  }
  // SSTV-Bild auf die eigene Webseite: Zustand aus Warteschlange/Protokoll, Knopf zum Nachreichen
  function pubCell(p) {
    const btn = (t) => `<button type="button" class="btn btn-small" data-act="pub" title="Mit allen Angaben zu Empfang und Station auf die eigene WordPress-Seite (Einstellungen → Webseite (WordPress)). Schon hochgeladene Bilder erscheinen dort nicht doppelt.">${t}</button>`;
    const s = p && p.state;
    if (s === 'veröffentlicht') return ` <span class="pub-st ok">✓ Auf der Webseite${p.link ? ` · <a href="${esc(p.link)}" target="_blank" rel="noopener">ansehen</a>` : ''}</span>`;
    if (s === 'Entwurf') return ` <span class="pub-st ok">✓ Als Entwurf auf der Webseite${p.edit ? ` · <a href="${esc(p.edit)}" target="_blank" rel="noopener">in WordPress freigeben</a>` : ''}</span>`;
    if (s === 'wartet') return p.error ? ` ${btn('↑ Erneut versuchen')} <span class="pub-st err" title="${esc(p.error)}">${EN ? 'Upload stuck:' : 'Upload hängt:'} ${esc(p.error)}</span>`
      : ` <span class="pub-st">⏳ Wird in der nächsten Minute hochgeladen</span>`;
    const why = { 'zu unvollständig': 'automatisch nicht hochgeladen (zu unvollständig)', 'aufgegeben': 'Upload aufgegeben', 'Bild fehlt': 'Bild fehlte beim Upload' }[s];
    return ` ${btn('↑ Auf Webseite')}${why ? ` <span class="pub-st">${why}</span>` : ''}`;
  }
  function fillBody(el, h) {
    const body = el.querySelector('.hit-body'); body.__data = h;
    const f = h.files || {};
    let html = '';
    if (f.sstv) {
      // Download mit sprechendem Namen: hesperosdx_<Band>_<MHz>_<UTC>.png
      const stamp = (h.time || '').replace(/[-:]/g, '').slice(0, 15).replace('T', '_');
      const fname = `hesperosdx_${h.band}_${fmtMHz(h.rf_hz)}MHz_${stamp}Z.png`.replace(/[^A-Za-z0-9_.-]/g, '_');
      html += `<img class="sstv-img" src="${f.sstv}" alt="SSTV-Bild" loading="lazy">
        <div class="actions sstv-dl"><a class="btn btn-small" href="${f.sstv}" download="${fname}">↓ Bild herunterladen (PNG)</a>${pubCell(h.pub)}</div>`;
      if (h.mode === 'sstv') html += `<div class="sstv-call-row"><label class="field"><span>${EN ? 'Callsign on the image (listeners log)' : 'Rufzeichen auf dem Bild (Hörer-Log)'}</span>`
        + `<input type="text" class="sstv-call no-i18n" list="sstvCalls-${h.id}" maxlength="15" autocomplete="off" autocapitalize="characters" spellcheck="false" value="${esc(h.sstv_call || '')}"></label>`
        + `<datalist id="sstvCalls-${h.id}"></datalist><button type="button" class="btn btn-small" data-act="sstvcall">${EN ? 'Take over' : 'Übernehmen'}</button>`
        + `${h.sstv_call ? `<small class="ok">✓ ${EN ? 'in the listeners log, protected' : 'im Hörer-Log, geschützt'}</small>` : ''}</div>`;
    }
    // Spektrum zunächst verdeckt: erst hören und überlegen, dann aufdecken (Übungsgelände zum Signale lernen).
    // Das Bild wird erst beim Aufdecken geladen; Abhören und Abstimmen funktionieren auch verdeckt.
    if (f.iq || f.spectrum) {
      html += `<div class="spec-toggle px"><button type="button" class="btn btn-small" data-act="spec">Spektrum zeigen</button><button type="button" class="info-btn" data-info="Spektrum: Pegel über der Frequenz rund um den Treffer, gemittelt über die Aufnahme. Der gelbe Strich ist die aktuelle Abstimmung, die Fläche daneben das, was der Demodulator durchlässt. Antippen stimmt dorthin ab, das Mausrad stimmt fein.">ⓘ</button></div><div class="spec-hide" hidden>`;
      if (f.iq) html += `<div class="spec-box"><img class="spec-img" data-src="/api/spectrum?peak_id=${h.id}&lang=${I18N.lang}&v=${encodeURIComponent(h.rec || '')}" alt="Spektrum um ${fmtMHz(h.rf_hz)} MHz" onerror="this.parentElement.remove()" title="Antippen: dorthin abstimmen · Mausrad: feinstimmen"><div class="wf-pass spec-pass" hidden></div><div class="wf-mark spec-mark" hidden></div></div>`;
      else html += `<img data-src="${f.spectrum}" alt="Spektrum um ${fmtMHz(h.rf_hz)} MHz">`;
      html += `</div>`;
    }
    if (h.offset_hz) html += `<p class="hint px"><b>Relais</b>: Ausgabe ${fmtMHz(h.rf_hz)} MHz, Eingabe ${fmtMHz(h.rf_hz + h.offset_hz)} MHz (Ablage ${(h.offset_hz / 1e6).toFixed(1)} MHz)</p>`;
    if (h.repeater) { const r = h.repeater;                // Relais auf dieser Ausgabe (afu.tools, 1.8.63)
      html += `<p class="hint px"><b>${EN ? 'Repeater' : 'Relais'} <span class="no-i18n">${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.call)}</a>` : esc(r.call)}</span></b>`
        + `${r.qth ? ` · <span class="no-i18n">${esc(r.qth)}</span>` : ''}${r.km != null ? ` · ${String(r.km).replace('.', DS)} km` : ''}${r.mode ? ` · ${esc(r.mode)}` : ''}${r.tone_hz ? ` · ${EN ? 'tone' : 'Ton'} ${String(r.tone_hz).replace('.', DS)} Hz` : ''}`
        + `${r.los ? `<br>${EN ? 'Line of sight' : 'Sichtlinie'}: ${losChip(r.los, `data-hlos="${esc(r.call)}" data-hz="${r.out_hz}"`)} <span class="los-hprof"></span>` : ''}`
        + `<br><small class="muted src-note">${aftSrc(((settings || {}).afutools || {}).attribution)}</small></p>`; }
    if (h.segment_note) html += `<p class="hint px">${esc(h.segment_note)}</p>`;
    const sat = h.band === 'Satelliten';
    html += `<div class="practice-bar"><button type="button" class="btn btn-small" data-act="reveal">Auflösen</button> <span class="hint">Übungsmodus: erst hören, dann auflösen</span></div>`;
    html += `<p class="hint px">${sat ? `SNR ${h.snr_db.toFixed(0)} dB · Doppler-korrigiert aufgenommen` : `SNR ${(h.snr_db != null ? h.snr_db : h.level_db - h.noise_db).toFixed(0)} dB`} · ${h.segment_id ? 'Segment ' + h.segment_id : 'kein Segment'}${h.carrier_delta_hz ? ` · Trägerkorrektur ${h.carrier_delta_hz > 0 ? '+' : ''}${h.carrier_delta_hz.toFixed(0)} Hz` : ''}</p>`;
    // Audio: FM zuerst, sonst SSB je nach Betriebsart
    if (f.fm && !f.iq) html += player('FM', f.fm);   // sonst übernimmt „Empfang“ (abstimmbar)
    if (f.iq) {
      const digital = ['ft8', 'ft4', 'wspr', 'rtty', 'digital'].includes(h.mode);
      const vhf = h.device === 'rtlsdr';
      let dmod = 'ssb';
      if (h.mode === 'am') dmod = 'am';
      else if (h.mode === 'wfm') dmod = 'wfm';
      else if (['fm', 'relais', 'dv', 'aprs', 'pocsag', 'data'].includes(h.mode) || (['sat', 'sstv'].includes(h.mode) && !h.sideband)) dmod = 'nfm';   // SSTV auf Kurzwelle: SSB
      const side = h.sideband || (digital ? 'USB' : (h.rf_hz < 10e6 ? 'LSB' : 'USB'));
      const hints = { ssb: digital ? 'Digitalmodi werden wie am Funkgerät in USB abgehört. Liegt der Ton außerhalb von 300–3000 Hz, die Abstimmung verschieben.' : 'Klingt die Stimme zu hoch/tief („Donald Duck“), die Abstimmung verschieben – grob mit ±500/±100, fein mit ±10 Hz. Bei doppeltem Signal das Seitenband wechseln.',
        am: 'AM (Flugfunk, CB). Rauscht es nur, ±5 kHz probieren – der Treffer sitzt nicht immer auf der Kanalmitte.',
        nfm: 'Schmales FM (Relais, Simplex, PMR, Pager, Digitalfunk als Rohton). Bei Digitalfunk hörst du nur das Rauschen des Signals – das ist normal.',
        wfm: 'Breites FM (UKW-Rundfunk), Mono.' };
      html += `<div class="player player-ssb" data-side="${side}" data-off="0" data-dmod="${dmod}">
        <div class="player-title"><span>Empfang <b class="side">${dmod === 'ssb' ? side : dmod.toUpperCase()}</b></span>
          <span><select class="dmod" aria-label="Demodulator">
            <option value="ssb-USB">SSB USB</option><option value="ssb-LSB">SSB LSB</option><option value="am">AM</option><option value="nfm">FM schmal</option><option value="wfm">FM breit</option>
          </select> <select class="nr" aria-label="Rauschminderung" title="Rauschminderung (wie DNR am Transceiver)">
            <option value="0">ohne DNR</option><option value="1">DNR mittel</option><option value="2">DNR stark</option>
          </select><button type="button" class="info-btn" data-info="Demodulator: wie das Signal hörbar gemacht wird. SSB USB/LSB für Sprache auf Kurzwelle (unter 10 MHz meist LSB, darüber USB) und für Digitalmodi (immer USB). AM für Flugfunk und CB. FM schmal für Relais, Simplex, PMR und Pager. FM breit für UKW-Rundfunk. Falsch gewählt klingt es verzerrt, als Pfeifen oder nur als Rauschen.">ⓘ</button><button type="button" class="info-btn" data-info="DNR (digitale Rauschminderung) wie am Transceiver: „mittel“ nimmt hörbar Rauschen weg, „stark“ macht Sprache dumpfer und kann schwache Signale mit wegfiltern. Zum Lernen und für Digitalmodi besser „ohne DNR“.">ⓘ</button></span></div>
        <audio controls preload="none"></audio>
        <div class="tune"><span class="hint">Abstimmung:</span>
          ${vhf ? '<button type="button" class="btn btn-small" data-tune="-12500">−12.5k</button>' : ''}<button type="button" class="btn btn-small" data-tune="-500">−500</button><button type="button" class="btn btn-small" data-tune="-100">−100</button><button type="button" class="btn btn-small" data-tune="-10">−10</button>
          <span class="val">0 Hz</span>
          <button type="button" class="btn btn-small" data-tune="10">+10</button><button type="button" class="btn btn-small" data-tune="100">+100</button><button type="button" class="btn btn-small" data-tune="500">+500</button>${vhf ? '<button type="button" class="btn btn-small" data-tune="12500">+12.5k</button>' : ''}
          <button type="button" class="btn btn-small" data-tune="0">0</button>
          <button type="button" class="info-btn" data-info="Abstimmung: verschiebt die Empfangsfrequenz gegenüber dem Treffer – grob ±500 und ±100 Hz, fein ±10 Hz, auf UKW auch ±12,5 kHz (ein Kanal). Bei SSB ändert sich dabei die Tonhöhe: richtig ist es, wenn die Stimme natürlich klingt; bei Digitalmodi sollte der Ton zwischen 300 und 3000 Hz liegen. „0“ setzt zurück.">ⓘ</button>
        </div>
        <p class="hint dmod-hint px">${hints[dmod]}</p>
        <a class="btn btn-small audio-dl" href="#" download>↓ Audio so speichern, wie es gerade klingt</a><button type="button" class="info-btn" data-info="Lädt genau das herunter, was du gerade hörst – mit Demodulator, Abstimmung und DNR – als WAV-Datei, z. B. zum Weitergeben oder für fldigi/WSJT-X.">ⓘ</button>
      </div>`;
      body.__hints = hints;
    } else if (f.usb || f.lsb) {
      if (f.usb) html += player('USB (fertige Datei)', f.usb);
      if (f.lsb) html += player('LSB (fertige Datei)', f.lsb);
    }
    if (h.decodes.length) html += `<div class="px">${renderDecodes(h)}</div>`;
    if (sat) html += `<div class="sat-info px">${SATINFO.has(h.id) ? satInfoHtml(SATINFO.get(h.id)) : '<p class="hint">Angaben zum Satelliten werden geladen …</p>'}</div>`;
    else if (!h.decodes.length && ['ft8', 'ft4', 'cw', 'rtty', 'digital', 'wspr', 'aprs', 'pocsag'].includes(h.mode)) html += EN ? `<p class="hint px">Nothing decoded yet${h.mode === 'wspr' ? ' – there is no WSPR decoder on the Pi' : ' (runs after the scan, or the signal was too short/too weak)'}.</p>` : `<p class="hint px">Noch nichts dekodiert${h.mode === 'wspr' ? ' – für WSPR gibt es keinen Dekoder auf dem Pi' : ' (läuft nach dem Scan, oder das Signal war zu kurz/zu schwach)'}.</p>`;
    html += `<div class="note-row"><input type="text" class="note" placeholder="Notiz / Rufzeichen" value="${esc(h.note)}" maxlength="200"><button type="button" class="btn btn-small" data-act="note">Speichern</button></div>`;
    html += `<div class="hit-actions">
      <button type="button" class="btn btn-small btn-live" data-act="live">▶ Jetzt live hören</button>
      <button type="button" class="btn btn-small" data-act="protect">${h.protected ? '☆ Schutz aufheben' : '★ Behalten'}</button>
      ${f.iq ? `<a class="btn btn-small" href="${f.iq}" title="Rohdaten, Stereo I/Q – für SDR-Software, nicht zum Anhören">↓ I/Q-Rohdaten (für SDR-Software)</a>` : ''}
      ${f.usb ? `<a class="btn btn-small" href="${f.usb}" download>↓ USB</a>` : ''}${f.lsb ? `<a class="btn btn-small" href="${f.lsb}" download>↓ LSB</a>` : ''}
      <button type="button" class="btn btn-small btn-danger" data-act="delete">Löschen</button><button type="button" class="info-btn" data-info="Jetzt live hören: stimmt den Reiter Live auf diese Frequenz ab. Behalten: schützt den Treffer vor dem automatischen Löschen. I/Q-Rohdaten: die Originalaufnahme für SDR-Software wie SDR++, SDR# oder GQRX – dort kannst du selbst demodulieren. USB/LSB: fertig demodulierte Dateien aus dem Scan.">ⓘ</button></div>`;
    body.innerHTML = html;
    if (sat && !SATINFO.has(h.id)) {
      api('/api/hit/sat?peak_id=' + h.id).then(d => {
        SATINFO.set(h.id, d); const box = body.querySelector('.sat-info'); if (box) box.innerHTML = satInfoHtml(d);
      }).catch(() => { const box = body.querySelector('.sat-info'); if (box) box.innerHTML = ''; });
    }
    const ssb = body.querySelector('.player-ssb');
    if (ssb) {
      const audio = ssb.querySelector('audio');
      const sel = ssb.querySelector('.dmod');
      sel.value = ssb.dataset.dmod === 'ssb' ? 'ssb-' + ssb.dataset.side : ssb.dataset.dmod;
      // Abstimmstrich über dem Spektrum (wie im Live-Wasserfall): zeigt, was gerade zu hören ist
      const box = body.querySelector('.spec-box');
      let meta = null;
      const passOf = () => { const dm = ssb.dataset.dmod; return dm === 'ssb' ? (ssb.dataset.side === 'USB' ? [200, 2800] : [-2800, -200]) : dm === 'am' ? [-4500, 4500] : dm === 'wfm' ? [-100000, 100000] : [-6250, 6250]; };
      const drawMark = () => {
        if (!box || !meta) return;
        const fr = h.rf_hz + Number(ssb.dataset.off), span = meta.f_hi_hz - meta.f_lo_hz;
        const X = v => (meta.left + (v - meta.f_lo_hz) / span * (meta.right - meta.left)) * 100;
        const mk = box.querySelector('.spec-mark'), ps = box.querySelector('.spec-pass'), [a, b] = passOf();
        const inside = fr >= meta.f_lo_hz && fr <= meta.f_hi_hz;
        mk.hidden = ps.hidden = !inside;
        if (!inside) return;
        for (const el of [mk, ps]) { el.style.top = meta.top * 100 + '%'; el.style.bottom = meta.bottom < 1 ? (100 - meta.bottom * 100) + '%' : '0'; }
        mk.style.left = X(fr) + '%'; mk.dataset.f = (fr / 1e6).toFixed(5);
        const pa = Math.max(meta.left * 100, X(fr + a)), pb = Math.min(meta.right * 100, X(fr + b));
        ps.style.left = pa + '%'; ps.style.width = Math.max(0.3, pb - pa) + '%';
      };
      if (box) {
        api(`/api/spectrum-meta?peak_id=${h.id}&lang=${I18N.lang}`).then(m => { meta = m; drawMark(); }).catch(() => { });
        const img = box.querySelector('.spec-img');
        const freqAt = e => { const r = img.getBoundingClientRect(), x = (e.clientX - r.left) / r.width; return meta.f_lo_hz + (x - meta.left) / (meta.right - meta.left) * (meta.f_hi_hz - meta.f_lo_hz); };
        const setOff = v => { ssb.dataset.off = Math.max(-100000, Math.min(100000, Math.round(v / 10) * 10)); ssb.querySelector('.val').textContent = (Number(ssb.dataset.off) > 0 ? '+' : '') + ssb.dataset.off + ' Hz'; drawMark(); clearTimeout(ssb.__t); ssb.__t = setTimeout(apply, 350); };
        img.addEventListener('click', e => {             // auf ein Signal tippen: Sprache mittig ins Feld
          if (!meta) return;
          let f0 = freqAt(e); const dm = ssb.dataset.dmod;
          if (dm === 'ssb') f0 += ssb.dataset.side === 'LSB' ? 1400 : -1400;
          setOff(f0 - h.rf_hz);
        });
        img.addEventListener('wheel', e => { if (!meta) return; e.preventDefault(); setOff(Number(ssb.dataset.off) + (e.deltaY < 0 ? 1 : -1) * (e.shiftKey ? 100 : 10)); }, { passive: false });
      }
      const apply = () => { drawMark(); const side = ssb.dataset.side, off = Number(ssb.dataset.off), dm = ssb.dataset.dmod; ssb.querySelector('.side').textContent = dm === 'ssb' ? side : dm.toUpperCase(); ssb.querySelector('.val').textContent = (off > 0 ? '+' : '') + off + ' Hz'; ssb.querySelector('.dmod-hint').textContent = body.__hints[dm]; const wasPlaying = !audio.paused; const nr = ssb.querySelector('.nr').value; const url = `/api/demod?peak_id=${h.id}&mode=${dm}&side=${side}&offset_hz=${off}&nr=${nr}`; audio.src = url; ssb.querySelector('.audio-dl').href = url + '&download=1'; if (wasPlaying) audio.play().catch(() => { }); };
      const nrSel = ssb.querySelector('.nr');
      nrSel.value = localStorage.getItem('dnr') || '0';          // zuletzt gewählte DNR-Stufe
      nrSel.addEventListener('change', () => { localStorage.setItem('dnr', nrSel.value); apply(); });
      apply();
      sel.addEventListener('change', () => { const v = sel.value; if (v.startsWith('ssb-')) { ssb.dataset.dmod = 'ssb'; ssb.dataset.side = v.slice(4); } else ssb.dataset.dmod = v; apply(); });
      ssb.querySelectorAll('[data-tune]').forEach(b => b.addEventListener('click', () => { const v = Number(b.dataset.tune); ssb.dataset.off = v === 0 ? 0 : Math.max(-100000, Math.min(100000, Number(ssb.dataset.off) + v)); ssb.querySelector('.val').textContent = (Number(ssb.dataset.off) > 0 ? '+' : '') + ssb.dataset.off + ' Hz'; drawMark(); clearTimeout(ssb.__t); ssb.__t = setTimeout(apply, 350); }));
    }
    body.querySelector('[data-act=reveal]').addEventListener('click', () => {
      el.classList.add('revealed');
      const sb = body.querySelector('[data-act=spec]'), wrap = body.querySelector('.spec-hide');
      if (sb && wrap && wrap.hidden) sb.click();                       // Auflösen zeigt auch das Spektrum
    });
    const specBtn = body.querySelector('[data-act=spec]');
    if (specBtn) specBtn.addEventListener('click', () => {
      const wrap = body.querySelector('.spec-hide');
      wrap.hidden = !wrap.hidden;
      wrap.querySelectorAll('img[data-src]').forEach(im => { im.src = im.dataset.src; im.removeAttribute('data-src'); });
      specBtn.textContent = wrap.hidden ? 'Spektrum zeigen' : 'Spektrum verbergen';
    });
    body.querySelector('[data-act=live]').addEventListener('click', () => window.__liveFromHit(h));
    body.querySelector('[data-act=pub]')?.addEventListener('click', async (ev) => {
      const b = ev.currentTarget; b.disabled = true;
      try {
        const r = await post('/api/publish/hit', { peak_id: h.id });
        h.pub = r.pub; b.closest('.sstv-dl').innerHTML = b.closest('.sstv-dl').firstElementChild.outerHTML + pubCell(h.pub);
        toast('✓ Bild vorgemerkt – geht in der nächsten Minute auf die Webseite');
      } catch (e) { b.disabled = false; toast('Nicht hochgeladen: ' + e.message, 6000, true); }
    });
    const sc = body.querySelector('[data-act=sstvcall]');
    if (sc) {
      const inp = body.querySelector('.sstv-call');
      // Vorschläge (früher eingetragen, um diese Zeit auf dem Band gehört) erst beim Antippen holen
      inp.addEventListener('focus', async () => {
        const dl = body.querySelector('datalist'); if (dl.dataset.done) return; dl.dataset.done = '1';
        try { const r = await api(`/api/sstv-call/suggest?peak_id=${h.id}`); dl.innerHTML = (r.calls || []).map(c => `<option value="${esc(c)}">`).join(''); } catch (e) { /* ohne Vorschläge */ }
      });
      sc.addEventListener('click', async () => {
        try { const r = await post('/api/sstv-call', { peak_id: h.id, call: inp.value });
          toast(r.call ? (EN ? `✓ ${r.call} – in the listeners log, protected` : `✓ ${r.call} – im Hörer-Log, geschützt`) : (EN ? '✓ callsign removed' : '✓ Rufzeichen entfernt'));
          h.sstv_call = r.call; inp.value = r.call;
          if (r.call) { h.protected = true; const pb = body.querySelector('[data-act=protect]'); if (pb) pb.textContent = EN ? '☆ Remove protection' : '☆ Schutz aufheben'; }
          const row = body.querySelector('.sstv-call-row'); row.querySelector('small.ok')?.remove();
          if (r.call) row.insertAdjacentHTML('beforeend', `<small class="ok">✓ ${EN ? 'in the listeners log, protected' : 'im Hörer-Log, geschützt'}</small>`);
          loadHits(); }
        catch (err) { toast((EN ? 'Error: ' : 'Fehler: ') + err.message); }
      });
      inp.addEventListener('keydown', e => { if (e.key === 'Enter') sc.click(); });
    }
    body.querySelector('[data-act=protect]').addEventListener('click', async () => { try { await post('/api/protect-hit', { peak_id: h.id, protected: !h.protected }); toast(h.protected ? 'Schutz aufgehoben' : 'Treffer wird behalten'); loadHits(); loadStats(); } catch (e) { toast('Fehler: ' + e.message); } });
    body.querySelector('[data-act=delete]').addEventListener('click', async () => { if (!confirm(`Treffer ${fmtMHz(h.rf_hz)} MHz löschen?`)) return; try { await post('/api/delete-hit', { peak_id: h.id }); toast('Gelöscht'); loadHits(); loadStats(); loadDeletionLog(); } catch (e) { toast('Fehler: ' + e.message); } });
    body.querySelector('[data-act=note]').addEventListener('click', async () => { try { await post('/api/note', { peak_id: h.id, note: body.querySelector('.note').value }); toast('Notiz gespeichert'); loadHits(); } catch (e) { toast('Fehler: ' + e.message); } });
  }
  // ---------- Deutung von FT8/FT4-Nachrichten ----------
  const CALL_RX = /^(?:[A-Z0-9]{1,3}\/)?[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z](?:\/[A-Z0-9]{1,4})?$/;
  const GRID_RX = /^[A-R]{2}[0-9]{2}(?:[A-X]{2})?$/;
  const isCall = t => CALL_RX.test(t) && !/^(CQ|DE|QRZ|RR73|RRR|73|DX|POTA|SOTA|TEST|NA|EU|AS|AF|OC|SA)$/.test(t);
  function gridToLatLon(g) {
    g = g.toUpperCase(); if (!/^[A-R]{2}[0-9]{2}/.test(g)) return null;
    let lon = (g.charCodeAt(0) - 65) * 20 - 180, lat = (g.charCodeAt(1) - 65) * 10 - 90;
    lon += (+g[2]) * 2; lat += (+g[3]);
    if (g.length >= 6) { lon += (g.charCodeAt(4) - 65) * (2 / 24) + 1 / 24; lat += (g.charCodeAt(5) - 65) * (1 / 24) + 1 / 48; }
    else { lon += 1; lat += .5; }
    return { lat, lon };
  }
  function distBearing(a, b) {
    const R = 6371, r = Math.PI / 180, dLat = (b.lat - a.lat) * r, dLon = (b.lon - a.lon) * r;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLon / 2) ** 2;
    const d = 2 * R * Math.asin(Math.sqrt(h));
    const y = Math.sin(dLon) * Math.cos(b.lat * r), x = Math.cos(a.lat * r) * Math.sin(b.lat * r) - Math.sin(a.lat * r) * Math.cos(b.lat * r) * Math.cos(dLon);
    return { km: Math.round(d), deg: Math.round((Math.atan2(y, x) * 180 / Math.PI + 360) % 360) };
  }
  // ft8_lib meldet Nachrichten, die es empfangen, aber nicht auspacken kann, als „Error [n] while unpacking!“
  // (Fehlercodes aus ft8_lib/ft8/message.h). Typ 5: Nachrichtenart, die ft8_lib nicht kennt –
  // DXpedition (Fox/Hound), EU-VHF-Contest, ARRL Field Day, Contest-Kurzform, RTTY Roundup.
  const UNPACK_WHY = EN ? {
    1: 'first callsign not readable (sent only as a hash)',
    2: 'second callsign not readable (sent only as a hash)',
    3: 'callsign suffix not readable',
    4: 'locator or report not readable',
    5: 'message type the decoder cannot unpack – e.g. DXpedition (Fox/Hound) or contest format',
  } : {
    1: 'erstes Rufzeichen nicht lesbar (nur als Kurzcode übertragen)',
    2: 'zweites Rufzeichen nicht lesbar (nur als Kurzcode übertragen)',
    3: 'Rufzeichenzusatz nicht lesbar',
    4: 'Locator bzw. Rapport nicht lesbar',
    5: 'Nachrichtenart, die der Dekoder nicht auspacken kann – z. B. DXpedition (Fox/Hound) oder Contest-Format',
  };
  // Deutungen der FT8-Nachrichten in der Sprache der Oberfläche (direkt erzeugt statt nachträglich übersetzt)
  const FT8W = EN ? { unread: 'received but not readable: ', decErr: 'decoder error', from: 'from', in: 'in', calls: 'calls',
                      done: 'QSO finished', answers: 'answers', gives: 'gives', report: 'report', confirmed: ' (confirmed)' }
                  : { unread: 'empfangen, aber nicht lesbar: ', decErr: 'Dekoder-Fehler', from: 'von', in: 'aus', calls: 'ruft',
                      done: 'QSO abgeschlossen', answers: 'antwortet', gives: 'gibt', report: 'Rapport', confirmed: ' (bestätigt)' };
  function interpret(text) {
    const ue = /^ERROR \[(\d+)\] WHILE UNPACKING!?$/.exec(text.trim().toUpperCase());
    if (ue) return { text, kind: 'undecodable', calls: [], grid: null, unpack: +ue[1],
                     desc: FT8W.unread + (UNPACK_WHY[+ue[1]] || `${FT8W.decErr} ${ue[1]}`) };
    const t = text.trim().toUpperCase().replace(/\s+/g, ' ').split(' ');
    const out = { text, kind: 'other', calls: [], grid: null, desc: '' };
    if (t[0] === 'CQ') {
      let i = 1; let tag = '';
      while (i < t.length && !isCall(t[i])) tag += (tag ? ' ' : '') + t[i++];
      const call = t[i]; const grid = t[i + 1] && GRID_RX.test(t[i + 1]) && t[i + 1] !== 'RR73' ? t[i + 1] : null;
      if (call) { out.kind = 'cq'; out.calls = [call]; out.grid = grid; out.desc = `CQ${tag ? ' ' + tag : ''} ${FT8W.from} ${call}${grid ? ` ${FT8W.in} ` + grid : ''}`; }
      return out;
    }
    if (t.length >= 2 && isCall(t[0]) && isCall(t[1])) {
      const [to, from] = t; const rest = t.slice(2).join(' ');
      out.calls = [from, to];
      if (!rest) { out.kind = 'call'; out.desc = `${from} ${FT8W.calls} ${to}`; }
      else if (/^(RR73|RRR|73)$/.test(rest)) { out.kind = 'end'; out.desc = `${from} → ${to}: ${rest} – ${FT8W.done}`; }
      else if (GRID_RX.test(rest)) { out.kind = 'answer'; out.grid = rest; out.desc = `${from} (${rest}) ${FT8W.answers} ${to}`; }
      else if (/^R?[+-]\d{1,2}$/.test(rest)) { out.kind = 'report'; out.desc = `${from} ${FT8W.gives} ${to} ${FT8W.report} ${rest.replace('R', '')}${rest.startsWith('R') ? FT8W.confirmed : ''}`; }
      else { out.desc = `${from} → ${to}: ${rest}`; }
      return out;
    }
    out.desc = text; return out;
  }
  function decodeSummary(h) {
    const parts = [];
    for (const d of h.decodes) {
      if ((d.type === 'FT8' || d.type === 'FT4') && d.messages?.length) {
        const calls = new Set(); let cq = 0;
        d.messages.forEach(m => { const i = interpret(m.text); i.calls.forEach(c => calls.add(c)); if (i.kind === 'cq') cq++; });
        parts.push(`${d.type}: ${d.messages.length} Nachr., ${calls.size} Stationen${cq ? `, ${cq}× CQ` : ''}`);
      } else if (d.type === 'RDS' && d.rds) parts.push(`RDS: ${rdsShort(d.rds)}`);
      else if (d.plausible && d.text) parts.push(`${d.type}: ${d.text.slice(0, 40)}`);
    }
    return parts.join(' · ');
  }
  function renderDecodes(h) {
    const me = settings?.my_locator ? gridToLatLon(settings.my_locator) : null;
    let html = '';
    for (const d of h.decodes) {
      if ((d.type === 'FT8' || d.type === 'FT4') && d.messages?.length) {
        const stations = new Map();
        const rows = d.messages.map(m => {
          const i = interpret(m.text);
          i.calls.forEach((c, k) => { const st = stations.get(c) || { call: c, grid: null, n: 0 }; st.n++; if (k === 0 && i.grid) st.grid = i.grid; stations.set(c, st); });
          const msg = i.kind === 'undecodable' ? `<span class="muted">— ${esc(i.desc)}</span>` : `<span class="mono">${esc(m.text)}</span>`;
          return `<tr><td>${m.snr > 0 ? '+' : ''}${Math.round(m.snr)}</td><td>${m.audio_hz}</td><td>${msg}</td></tr>`;
        });
        html += `<div class="decode-block"><div class="decode-title"><b>${d.type}</b> · ${d.messages.length} Nachrichten${d.detail ? ' · ' + esc(d.detail) : ''}</div>
          <div class="table-wrap"><table class="table"><thead><tr><th>SNR dB</th><th>Hz</th><th>Nachricht</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
        const list = [...stations.values()].sort((a, b) => b.n - a.n).map(st => {
          let extra = st.grid ? ` <span class="muted">${esc(st.grid)}` : '';
          if (st.grid && me) { const p = gridToLatLon(st.grid); if (p) { const db = distBearing(me, p); extra += ` · ${db.km} km · ${db.deg}°`; } }
          return `<span class="station">${esc(st.call)}${extra ? extra + '</span>' : ''}</span>`;
        });
        html += `<div class="stations">${list.join('')}</div>${!me ? '<p class="hint">Locator unter „Bänder &amp; Betriebsarten“ eintragen, dann stehen hier Entfernung und Richtung.</p>' : ''}</div>`;
      } else if (d.type === 'RDS' && d.rds) {
        const r = d.rds, ok = r.blocks ? Math.round(100 * r.blocks_ok / r.blocks) : 0;
        html += `<div class="decode-block rds-box"><div class="decode-title"><b>RDS</b> · <span>${r.groups} Gruppen, ${ok} % fehlerfrei</span> · ${(h.rf_hz / 1e6).toFixed(1)} MHz</div>${rdsBody(r)}</div>`;
      } else {
        html += `<div class="decode-block ${d.plausible ? '' : 'implausible'}"><div class="decode-title"><b>${d.type}</b> · ${d.confidence}%${d.detail ? ' · ' + esc(d.detail) : ''}${d.plausible ? '' : ' · vermutlich Rauschen'}</div>${d.text ? `<div class="mono pre">${esc(d.text)}</div>` : ''}</div>`;
      }
    }
    return html;
  }
  function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

  // Filter
  $('filterMode').addEventListener('change', e => { filter.mode = e.target.value; localStorage.setItem('f.mode', filter.mode); loadHits(); });
  $('sort').value = filter.sort;
  $('sort').addEventListener('change', e => { filter.sort = e.target.value; localStorage.setItem('f.sort', filter.sort); loadHits(); });
  $('search').addEventListener('input', e => { filter.q = e.target.value.trim(); clearTimeout(hitsTimer); hitsTimer = setTimeout(loadHits, 300); });
  $('filterProtected').addEventListener('change', e => { filter.protected = e.target.checked; loadHits(); });
  $('filterAudio').checked = filter.audio;
  // Übungsmodus: Lösung (Betriebsart, Dekodierungen, Bandplan, Spektrum) verdeckt bis „Auflösen“
  const practice = $('practiceMode');
  practice.checked = localStorage.getItem('practice') === '1';
  document.body.classList.toggle('practice', practice.checked);
  practice.addEventListener('change', () => {
    localStorage.setItem('practice', practice.checked ? '1' : '0');
    document.body.classList.toggle('practice', practice.checked);
    document.querySelectorAll('.hit.revealed').forEach(x => x.classList.remove('revealed'));
  });
  // Info-Knöpfe (ⓘ): kurze Erklärung als Blase, Klick daneben oder Esc schließt
  let infoPop = null;
  const closeInfo = () => { if (infoPop) { infoPop.remove(); infoPop = null; } };
  document.addEventListener('click', e => {
    const b = e.target.closest('.info-btn');
    if (!b) { if (infoPop && !e.target.closest('.info-pop')) closeInfo(); return; }
    e.preventDefault(); e.stopPropagation();
    const same = infoPop && infoPop.__btn === b;
    closeInfo();
    if (same) return;
    infoPop = document.createElement('div'); infoPop.className = 'info-pop'; infoPop.__btn = b;
    infoPop.textContent = I18N.t ? I18N.t(b.dataset.info) : b.dataset.info;
    document.body.appendChild(infoPop);
    infoPop.__t = Date.now(); placeInfo(b);
  }, true);
  // Im sichtbaren Bereich halten (1.8.57): unter dem Knopf, wenn es passt, sonst darüber, sonst oben mit eigenem
  // Rollbalken – nie unter die Reiterleiste am unteren Rand (Handy) und nie über den Bildschirmrand hinaus
  function placeInfo(b) {
    const vv = window.visualViewport, vw = vv ? vv.width : window.innerWidth, vh = vv ? vv.height : window.innerHeight;
    let bottom = vh - 8;
    const nav = document.querySelector('.tabs-main'), nr = nav && nav.getBoundingClientRect();
    if (nr && nr.height && nr.top > vh / 2) bottom = Math.min(bottom, nr.top - 6);   // Reiter unten (Handy)
    let top0 = 8;
    const hd = document.querySelector('.topbar, header'), hr = hd && getComputedStyle(hd).position.match(/fixed|sticky/) && hd.getBoundingClientRect();
    if (hr && hr.bottom > 0 && hr.bottom < vh / 3) top0 = hr.bottom + 6;
    const r = b.getBoundingClientRect(), w = Math.min(360, vw - 16);
    infoPop.style.position = 'fixed'; infoPop.style.width = w + 'px'; infoPop.style.maxHeight = (bottom - top0) + 'px'; infoPop.style.overflowY = 'auto';
    infoPop.style.left = Math.max(8, Math.min(vw - w - 8, r.left + r.width / 2 - w / 2)) + 'px';
    const h = infoPop.offsetHeight;
    infoPop.style.top = (r.bottom + 6 + h <= bottom ? r.bottom + 6 : r.top - 6 - h >= top0 ? r.top - 6 - h : top0) + 'px';
  }
  window.addEventListener('scroll', () => { if (infoPop && Date.now() - infoPop.__t > 500) closeInfo(); }, { passive: true });   // ausrollendes Scrollen nach dem Antippen nicht
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeInfo(); });
  window.addEventListener('resize', closeInfo);
  $('filterInterf').checked = filter.interf;
  $('filterInterf').addEventListener('change', e => { filter.interf = e.target.checked; localStorage.setItem('f.interf', filter.interf ? '1' : '0'); loadHits(); });
  $('filterAudio').addEventListener('change', e => { filter.audio = e.target.checked; localStorage.setItem('f.audio', filter.audio ? '1' : '0'); loadHits(); });

  // Aufräumen
  // Aufräumen (1.8.40): ein Weg – älter als N Tage oder alle ungeschützten; läuft im Hintergrund, dazu Wartemusik
  const cleanupWhat = () => { const v = Number($('cleanupDays').value); return v ? (EN ? `older than ${v} days` : `älter als ${v} ${v === 1 ? 'Tag' : 'Tage'}`) : (EN ? 'all, whatever their age' : 'alle, egal wie alt'); };
  $('cleanupPreview').addEventListener('click', async () => {
    try { const d = await api('/api/delete-preview?days=' + $('cleanupDays').value); note($('cleanupNote'), EN ? `${d.delete} unprotected hits would be deleted (${cleanupWhat()}), ${d.protected} protected stay` : `${d.delete} ungeschützte Treffer würden gelöscht (${cleanupWhat()}), ${d.protected} geschützte bleiben`); }
    catch (e) { note($('cleanupNote'), 'Fehler: ' + e.message, true); }
  });
  const CF_JOKES = EN
    ? ['Returning bits to the noise floor …', 'Disposing of the QSL pile …', 'The recycle bin is calling CQ …', 'QRL? – clearing the frequency …',
       'Desoldering old recordings …', 'Bringing the SWR of the database down …', 'Airing the logbook …', 'Taking down the dipole …',
       'Signal dropping below S1 …', 'Quick QSY to nowhere …', 'Feeding the dummy load …', 'Rewinding the waterfall …']
    : ['Bits werden ins Rauschen zurückgegeben …', 'QSL-Stapel wird entsorgt …', 'Der Papierkorb ruft CQ …', 'QRL? – Frequenz wird freigeräumt …',
       'Alte Aufnahmen werden entlötet …', 'Stehwellenverhältnis der Datenbank wird gesenkt …', 'Logbuch wird gelüftet …', 'Dipol wird eingeholt …',
       'Signal fällt unter S1 …', 'Kurz QSY ins Nirgendwo …', 'Kunstantenne wird gefüttert …', 'Wasserfall wird zurückgespult …'];
  const MORSE_QRT = '−−·−  ·−·  −';                       // QRT – Sendebetrieb eingestellt
  let cfTimer = null, cfJoke = 0;
  function cleanupFun(on) {
    $('cleanupFun').hidden = !on;
    clearInterval(cfTimer); cfTimer = null;
    $('panel-cleanup').classList.toggle('cleaning', on);
    if (!on) return;
    cfJoke = Math.floor(Math.random() * CF_JOKES.length);
    const tick = () => { $('cleanupJoke').textContent = CF_JOKES[cfJoke++ % CF_JOKES.length];
      const m = $('cleanupMorse'); m.textContent = MORSE_QRT.slice(0, (cfJoke % (MORSE_QRT.length + 1))); };
    tick(); cfTimer = setInterval(tick, 2200);
  }
  async function cleanupPoll(t0) {
    let st; try { st = await api('/api/cleanup/status'); } catch (e) { setTimeout(() => cleanupPoll(t0), 2000); return; }
    const pct = st.total ? Math.round(100 * st.done / st.total) : 100;
    $('cleanupBar').style.width = pct + '%';
    $('cleanupProg').textContent = `${st.done.toLocaleString(EN ? 'en' : 'de')} / ${st.total.toLocaleString(EN ? 'en' : 'de')}`;
    if (st.running || Date.now() - t0 < 2500) { setTimeout(() => cleanupPoll(t0), 600); return; }   // kurz zeigen, auch wenn's schnell ging
    cleanupFun(false);
    const n = (st.deleted || 0).toLocaleString(EN ? 'en' : 'de');
    note($('cleanupNote'), st.error ? (EN ? `Stopped: ${st.error} – ${n} deleted` : `Abgebrochen: ${st.error} – ${n} gelöscht`)
      : (EN ? `QRT – ${n} hits deleted, ${st.kept} protected stay. 73!` : `QRT – ${n} Treffer gelöscht, ${st.kept} geschützte bleiben. 73!`), !!st.error);
    refreshData();
  }
  $('cleanupOld').addEventListener('click', async () => {
    if (!confirm(EN ? `Delete unprotected hits ${cleanupWhat()} together with their recordings? Protected hits (★) stay.` : `Ungeschützte Treffer ${cleanupWhat()} samt Aufnahmen löschen? Geschützte (★) bleiben.`)) return;
    try {
      const d = await post('/api/cleanup/run', { days: Number($('cleanupDays').value) });
      note($('cleanupNote'), ''); $('cleanupBar').style.width = '0%'; $('cleanupProg').textContent = `0 / ${d.total}`;
      cleanupFun(true); cleanupPoll(Date.now());
    } catch (e) { note($('cleanupNote'), 'Fehler: ' + e.message, true); }
  });
  (async () => { try { const st = await api('/api/cleanup/status'); if (st.running) { cleanupFun(true); cleanupPoll(Date.now()); } } catch (e) { } })();   // nach Neuladen weiter zeigen

  // ---------- Live-Empfang ----------
  const live = { ctx: null, reader: null, nextT: 0, active: false, rate: 24000 };
  let liveTouched = 0;                 // nach eigener Abstimmung nicht sofort vom Status überschreiben
  // Frequenz-Eingabe (1.8.197): ohne Einheit unter 1800 = MHz (wie bisher), 1800–99999 = kHz („7165“, „14230“),
  // ab 100000 = Hz; mit Einheit (Hz, k/kHz, M/MHz, G/GHz) wie angegeben. Vorher wurde „7165“ zu 7165 MHz.
  function freqHz(text) {
    const m = String(text || '').replace(/\s+/g, '').replace(',', '.').match(/^(\d+(?:\.\d*)?|\.\d+)([kmg]?)(hz)?$/i);
    if (!m) return NaN;
    const v = parseFloat(m[1]), u = m[2].toLowerCase();
    if (u) return Math.round(v * { k: 1e3, m: 1e6, g: 1e9 }[u]);
    if (m[3]) return Math.round(v);
    return Math.round(v < 1800 ? v * 1e6 : v < 100000 ? v * 1e3 : v);
  }
  const lf = () => freqHz($('liveFreq').value);
  // Frequenz fürs Eingabefeld: 4 Stellen, bei SSB oder krummen Kanälen (PMR446 446.00625) 5 – sonst 50 Hz daneben
  const mhzField = (hz, ssb) => { const v = (hz / 1e6).toFixed(5); return ssb || !v.endsWith('0') ? v : v.slice(0, -1); };
  function liveSetUI(st) {
    const on = !!st.active;
    live.active = on;
    $('panel-live').classList.toggle('on', on);
    $('liveStart').hidden = on; $('liveStop').hidden = !on;
    const seeking = on && /^Suchlauf/.test(st.scan || '');
    $('liveSeekStop').hidden = !seeking;
    $('panel-live').classList.toggle('seeking', seeking);
    $('liveText').textContent = st.text || (on ? 'läuft' : 'aus');
    if (!on && st.paused) { $('liveText').textContent = (EN ? 'paused for ' : 'pausiert für ') + whyText(st.paused.why) + (EN ? ' – continues by itself' : ' – geht danach von selbst weiter'); live.resumeAudio = true; }
    if (on && live.resumeAudio) { live.resumeAudio = false; liveAudio().catch(() => { }); }   // nach der Pause: Ton wieder verbinden
    $('liveText').classList.toggle('warn', on && ((st.clip_pct || 0) > 0.2 || !!st.stall));
    $('wfWrap').classList.toggle('wf-stalled', on && !!st.stall);     // Empfänger liefert nichts: Wasserfall steht (1.8.235)
    if (on && st.active_hz && Date.now() - liveTouched > 2000 && !document.activeElement?.isSameNode($('liveFreq'))) $('liveFreq').value = mhzField(st.active_hz, st.device !== 'rtlsdr');
    if (on) eibiNow();                                     // EiBi: nur neu fragen, wenn sich die Frequenz geändert hat
    if (on && st.scan && st.active_hz) $('liveText').textContent = st.text;
    if (on && st.mode && Date.now() - liveTouched > 2000 && document.activeElement !== $('liveMode') && $('liveMode').value !== st.mode) $('liveMode').value = st.mode;
    const lvl = Math.max(0, Math.min(100, (Number(st.level_db ?? -120) + 60) * 2));
    $('liveLevel').style.width = (on ? lvl : 0) + '%';
    $('liveLevelVal').textContent = on && st.level_db != null && st.level_db > -119 ? `${Math.round(st.level_db)} dBFS` : '–';
    // mit eigener Demodulation gibt es den echten Abstand zum Rauschen: dann die volle Pegelanzeige
    const hasSnr = on && st.snr_db != null;
    if (hasSnr) {
      if (live.meterF !== st.active_hz) { live.meterHist = []; live.meterF = st.active_hz; }   // neue Frequenz: Verlauf neu
      live.meterHist = (live.meterHist || []).concat([Number(st.snr_db)]).slice(-180);
      $('liveMeter').innerHTML = meterHTML([{ label: st.active_hz ? (st.active_hz / 1e6).toFixed(4) + ' MHz' : '', db: st.snr_db, hist: live.meterHist }]);
    }
    $('liveMeter').hidden = !hasSnr;
    $('liveSmeterWrap').hidden = hasSnr;
    $('liveDirectNote').hidden = !(on && st.direct);
    // Direktabtastung: Verstärkung wirkt nicht – ausgegraut statt ausgeblendet, damit nichts verspringt (1.8.197)
    const direct = !!(on && st.direct);
    $('liveGain').hidden = direct; $('liveGainHf').hidden = !direct;   // gleich groß, gewählter Wert bleibt erhalten
    $('liveGainField').title = direct ? (EN ? 'Shortwave with the stick (direct sampling): the tuner is bypassed, the gain has no effect here.' : 'Kurzwelle mit dem Stick (Direktabtastung): der Tuner ist umgangen, die Verstärkung wirkt hier nicht.') : '';
    svLiveLine(st);
    renderRds(on ? st.rds : null);
    try { favStarUpdate(); } catch (e) { }
    renderLiveDec(on ? st.decode : null);
    if (on && document.activeElement !== $('liveWatch')) $('liveWatch').checked = !!st.watch;
    if (on && st.watch && st.watch.until && !$('liveWatchUntil').parentElement.contains(document.activeElement)) {
      $('liveWatchUntil').value = tfmt(st.watch.until, { date: false, label: false });     // in der eingestellten Zeit
    }
    liveListenUI();
  }
  // ---------- FT8-Ansicht (Empfang → FT8, 1.8.294) ----------
  // Schritt 1: nur Empfang. Der Pi dekodiert, die Seite holt jede Sekunde nur das Neue (Meldungen und Wasserfallzeilen).
  const ft8 = { sid: null, seq: 0, wf: 0, rows: [], slots: [], st: null, proto: null, busy: false, n: 0, lastSlot: null, sig: '' };
  const FT8_S = { ft8: 15, ft4: 7.5 }, FT8_DEV = { trx: EN => EN ? 'radio' : 'Funkgerät', rtlsdr: () => 'Stick', pmsdr: () => 'PMSDR' };
  const ft8Utc = t => new Date(t * 1000).toISOString().slice(11, 19);
  let ft8Show = 'all'; try { ft8Show = localStorage.getItem('f.ft8show') || 'all'; } catch (e) { }
  const FT8_FILTER = { all: ['Alle', 'All', () => true], cq: ['Nur CQ', 'CQ only', r => r.cq],
    neu: ['Neu fürs Logbuch', 'New for the logbook', r => r.wl && (r.wl.new || (r.cq && !r.wl.worked_call))], me: ['An mich', 'To me', r => r.me] };
  function ft8Chips() {
    const s = ft8.st || {}, bands = s.bands || [], p = s.on ? s.proto : (ft8.proto || (s.last && s.last.proto) || 'ft8');
    ft8.proto = p;
    const h1 = ['ft8', 'ft4'].map(x => `<button type="button" class="chip${x === p ? ' on' : ''}" data-ft8p="${x}" aria-pressed="${x === p}">${x.toUpperCase()}</button>`).join('');
    const h2 = bands.map(([b, f8, f4, dev]) => { const f = p === 'ft8' ? f8 : f4, on = s.on && s.band === b, off = !f || !dev;
      const tip = !f ? (EN ? `no ${p.toUpperCase()} frequency on this band` : `keine ${p.toUpperCase()}-Frequenz auf diesem Band`) : !dev ? (EN ? 'no receiver for this band' : 'kein Empfänger für dieses Band')
        : `${(f / 1e6).toFixed(3).replace('.', DS)} MHz · ${FT8_DEV[dev] ? FT8_DEV[dev](EN) : dev}`;
      return `<button type="button" class="chip${on ? ' on' : ''}" data-ft8b="${esc(b)}" aria-pressed="${on}" title="${esc(tip)}"${off ? ' disabled' : ''}>${esc(b)}</button>`; }).join('');
    if ($('ft8Proto').dataset.h !== h1) { $('ft8Proto').innerHTML = h1; $('ft8Proto').dataset.h = h1; }
    if ($('ft8Bands').dataset.h !== h2) { $('ft8Bands').innerHTML = h2; $('ft8Bands').dataset.h = h2; }
    const n = k => ft8.rows.filter(FT8_FILTER[k][2]).length, wl = ft8.rows.some(r => r.wl);
    const h3 = Object.entries(FT8_FILTER).filter(([k]) => (k !== 'neu' || wl || ft8Show === k) && (k !== 'me' || s.me))
      .map(([k, v]) => `<button type="button" class="chip${ft8Show === k ? ' on' : ''}" data-ft8f="${k}" aria-pressed="${ft8Show === k}">${EN ? v[1] : v[0]} <small>${n(k)}</small></button>`).join('');
    if ($('ft8Filter').dataset.h !== h3) { $('ft8Filter').innerHTML = h3; $('ft8Filter').dataset.h = h3; }
  }
  function ft8Row(r) {
    const DIR = EN ? ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'] : ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'];
    let t = esc(r.text);
    if (r.call) { const c = esc(r.call); t = t.replace(c, `<button type="button" class="linklike" data-stcall="${c}">${c}</button>`); }
    const more = [r.land ? esc(r.land) : '', r.km != null ? `${Math.round(r.km).toLocaleString(EN ? 'en' : 'de')} km ${DIR[Math.round(r.deg / 45) % 8]}` : '', `${r.hz} Hz`, `DT ${r.dt > 0 ? '+' : ''}${String(r.dt.toFixed(1)).replace('.', DS)}`].filter(Boolean).join(' · ');
    return `<div class="ft8-row${r.cq ? ' cq' : ''}${r.me ? ' me' : ''}"><span class="ft8-snr mono-num">${r.snr > 0 ? '+' : ''}${r.snr}</span><span class="ft8-msg no-i18n">${t}</span>`
      + `<span class="ft8-bad">${r.x ? `<span class="badge ft8-x" title="${EN ? 'only found by the second decoder' : 'nur vom zweiten Dekoder gefunden'}">+</span>` : ''}${wlBadge(r.wl)}</span><small class="ft8-more muted">${more}</small></div>`;
  }
  function ft8List() {
    const f = (FT8_FILTER[ft8Show] || FT8_FILTER.all)[2], by = new Map();
    ft8.rows.forEach(r => { if (f(r)) { if (!by.has(r.t)) by.set(r.t, []); by.get(r.t).push(r); } });
    const slots = ft8.slots.slice().sort((a, b) => b.t - a.t);
    $('ft8List').innerHTML = slots.map(s => { const rs = (by.get(s.t) || []).sort((a, b) => a.hz - b.hz), all = s.n + (s.n2 || 0);
      if (!rs.length && ft8Show !== 'all') return '';
      return `<div class="ft8-slothead"><b class="mono-num">${ft8Utc(s.t)}</b> <span class="muted">${!all ? (EN ? 'nothing decoded' : 'nichts dekodiert') : all === 1 ? (EN ? '1 message' : '1 Meldung') : `${all} ${EN ? 'messages' : 'Meldungen'}`}${s.n2 ? ` (${EN ? 'second decoder' : 'zweiter Dekoder'} +${s.n2})` : ''}</span></div>${rs.map(ft8Row).join('')}`;
    }).join('') || `<p class="hint">${!slots.length ? (EN ? 'Waiting for the first full slot …' : 'Wartet auf den ersten vollen Takt …') : (EN ? 'Nothing matching in the last slots.' : 'In den letzten Takten nichts Passendes.')}</p>`;
  }
  function ft8Wf(rows, slotS) {
    const c = $('ft8Wf'), ctx = c.getContext('2d'); if (!ctx) return;
    for (const [, t, b] of rows) {
      const raw = atob(b), n = raw.length;
      ctx.drawImage(c, 0, 0, c.width, c.height - 1, 0, 1, c.width, c.height - 1);
      const k = Math.floor(t / slotS), line = ft8.lastSlot != null && k !== ft8.lastSlot; ft8.lastSlot = k;
      const img = ctx.createImageData(c.width, 1);
      for (let x = 0; x < c.width; x++) { const p = line ? [90, 210, 130] : wfPal[raw.charCodeAt(Math.floor(x * n / c.width))]; img.data.set([p[0], p[1], p[2], 255], x * 4); }
      ctx.putImageData(img, 0, 0);
      if (line) { ctx.fillStyle = 'rgba(200,255,215,.9)'; ctx.font = '10px monospace'; ctx.fillText(ft8Utc(k * slotS), 3, 11); }
    }
  }
  function ft8Line() {
    const s = ft8.st || {}, lv = s.live, f = lv ? `${(lv.freq_hz / 1e6).toFixed(4).replace('.', DS)} MHz` : '';
    $('ft8Dot').parentElement.classList.toggle('on', !!s.on); $('ft8Stop').hidden = !s.on; $('ft8Body').hidden = !s.on;
    const cat = lv && /CAT: (.+)$/.exec(lv.text || '');
    $('ft8Text').textContent = s.on ? `${s.proto.toUpperCase()} · ${s.band} · ${f} · ${FT8_DEV[lv.device] ? FT8_DEV[lv.device](EN) : lv.device}${cat ? ' · CAT: ' + cat[1] : ''}${lv.stall ? (EN ? ' · receiver delivers no data' : ' · Empfänger liefert keine Daten') : ''}`
      : s.paused ? (EN ? 'Paused for ' : 'Pausiert für ') + whyText(s.paused.why) + (EN ? ' – continues by itself' : ' – geht von selbst weiter')
        : lv ? (EN ? `Off – Live is listening on ${f}. Pick a band to switch over.` : `Aus – Live hört gerade ${f}. Band antippen, um umzuschalten.`) : (EN ? 'Off – pick a band to start.' : 'Aus – zum Starten ein Band antippen.');
    if (!s.on) return;
    const c = s.clock || {}, j = s.jt9 || {}, last = (s.slots || [])[(s.slots || []).length - 1] || {}, sec = x => String(x.toFixed(1)).replace('.', DS);
    const cl = (c.state === 'ok' ? '✓ ' : c.state ? '⚠ ' : '') + (EN ? 'Clock: ' : 'Uhr: ') + (c.synced === false ? (EN ? 'not synchronised' : 'nicht abgeglichen') : c.synced ? (EN ? 'synchronised' : 'abgeglichen') : (EN ? 'unknown' : 'unbekannt'))
      + (c.dt != null ? (EN ? `, stations are ${sec(Math.abs(c.dt))} s ${c.dt < 0 ? 'early' : 'late'} on average` : `, Stationen im Mittel ${sec(Math.abs(c.dt))} s zu ${c.dt < 0 ? 'früh' : 'spät'}`) : '')
      + (c.state === 'bad' ? (EN ? ' – most likely your clock is off' : ' – wahrscheinlich geht deine Uhr falsch') : '');
    const jt = !j.available ? (EN ? 'Second decoder not installed (package wsjtx) – weak stations are missing.' : 'Zweiter Dekoder nicht installiert (Paket wsjtx) – schwache Stationen fehlen.')
      : j.pause_s ? (EN ? 'Second decoder paused – the Pi is too busy.' : 'Zweiter Dekoder pausiert – der Pi ist zu beschäftigt.')
        : (EN ? 'Second decoder' : 'Zweiter Dekoder') + (j.last_s != null ? `: ${sec(j.last_s)} s` : '') + ` (${j.level === 1 ? (EN ? 'fast' : 'schnell') : (EN ? 'thorough' : 'gründlich')})`;
    const clip = lv.clip_pct > 0.2 ? (EN ? ' · ⚠ input overloaded' : ' · ⚠ Eingang übersteuert') : '';
    $('ft8Info').textContent = `${cl} · ${last.took != null ? `${EN ? 'Decoder' : 'Dekoder'}: ${sec(last.took)} s · ` : ''}${jt}${clip}`;
  }
  function ft8Apply(d) {
    ft8.st = d;
    if (d.on) {
      if (d.full) { ft8.rows = []; ft8.lastSlot = null; $('ft8Body').hidden = false; const c = $('ft8Wf'), x = c.getContext('2d'); c.width = Math.max(300, Math.min(1400, c.clientWidth || 512)); if (x) { x.fillStyle = '#071018'; x.fillRect(0, 0, c.width, c.height); } }
      const fresh = d.full || d.seq !== ft8.seq;
      ft8.sid = d.sid; ft8.seq = d.seq; ft8.wf = d.wf_seq; ft8.slots = d.slots || [];
      if (d.rows.length) ft8.rows = ft8.rows.concat(d.rows);
      const t0 = ft8.slots.length ? ft8.slots[0].t : 0; ft8.rows = ft8.rows.filter(r => r.t >= t0);
      if (d.wf.length) ft8Wf(d.wf, FT8_S[d.proto]);
      if (fresh) ft8List();
    } else { ft8.sid = null; ft8.seq = ft8.wf = 0; ft8.rows = []; ft8.slots = []; }
    ft8Chips(); ft8Line();
  }
  async function ft8Poll(now) {
    if (ft8.busy || (!now && (!panelOpen('panel-ft8') || !pageShown()))) return;
    if (!now && !(ft8.st && ft8.st.on) && ++ft8.n % 5) return;
    ft8.busy = true;
    try { ft8Apply(await api(`/api/ft8/status?since=${ft8.seq}&wf=${ft8.wf}${ft8.sid ? '&sid=' + ft8.sid : ''}`)); } catch (e) { } finally { ft8.busy = false; }
  }
  async function ft8Start(band, proto, stop) {
    $('ft8Text').textContent = EN ? 'starting …' : 'startet …';
    try { ft8.sid = null; ft8Apply(await post('/api/ft8/start', { band, proto, stop_scan: !!stop })); }
    catch (e) {
      if (!stop && /läuft ein Scan/.test(e.message) && confirm(EN ? 'A scan or a satellite recording is running. Cancel it and listen to FT8?' : 'Gerade läuft ein Scan oder eine Satellitenaufnahme. Abbrechen und FT8 hören?')) return ft8Start(band, proto, true);
      toast('FT8: ' + I18N.t(e.message), 6000); ft8Poll(true);
    }
  }
  $('panel-ft8').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.ft8b) ft8Start(b.dataset.ft8b, ft8.proto || 'ft8');
    else if (b.dataset.ft8p) { ft8.proto = b.dataset.ft8p; const s = ft8.st || {}, x = s.on && (s.bands || []).find(y => y[0] === s.band);
      if (s.on && s.proto !== ft8.proto && x && (ft8.proto === 'ft8' ? x[1] : x[2])) ft8Start(s.band, ft8.proto); else if (!s.on) ft8Chips();
      else if (s.proto !== ft8.proto) toast(EN ? `No ${ft8.proto.toUpperCase()} frequency on ${s.band}` : `Auf ${s.band} gibt es keine ${ft8.proto.toUpperCase()}-Frequenz`); }
    else if (b.dataset.ft8f) { ft8Show = b.dataset.ft8f; try { localStorage.setItem('f.ft8show', ft8Show); } catch (x) { } ft8Chips(); ft8List(); }
  });
  $('ft8Stop').addEventListener('click', async () => { await liveStop(); ft8Poll(true); });
  setInterval(() => ft8Poll(false), 1000);
  setInterval(() => { if (!(ft8.st && ft8.st.on) || !panelOpen('panel-ft8')) return; const T = FT8_S[ft8.st.proto]; $('ft8SlotBar').style.width = `${(Date.now() / 1000 % T) / T * 100}%`; }, 250);
  // Live-Zeile oben unter Empfang → SSTV (1.8.253): was Live gerade tut, Pegel, Stopp – zum Senden und für den Pool
  // nicht zwischen Live und SSTV wechseln müssen
  function svLiveLine(st) {
    const on = !!st.active;
    $('panel-sstvlive').classList.toggle('on', on);
    const f = st.active_hz ? `${(st.active_hz / 1e6).toFixed(4).replace('.', DS)} MHz` : '';
    $('svLiveText').textContent = on ? `Live: ${[st.text && st.text !== 'läuft' ? I18N.t(st.text) : '', f, String(st.mode || '').toUpperCase()].filter(Boolean).join(' · ')}`
      : st.paused ? (EN ? 'Live paused for ' : 'Live pausiert für ') + whyText(st.paused.why) : (EN ? 'Live off' : 'Live aus');
    const lv = on && st.level_db != null && st.level_db > -119;
    $('svLiveLvlWrap').hidden = !lv;
    if (lv) { $('svLiveLvl').style.width = Math.max(0, Math.min(100, (Number(st.level_db) + 60) * 2)) + '%'; $('svLiveLvlVal').textContent = st.snr_db != null ? `${Math.round(st.snr_db)} dB SNR` : `${Math.round(st.level_db)} dBFS`; }
    $('svLiveStop').hidden = !on;
  }
  $('svLiveStop').addEventListener('click', liveStop);
  $('svLiveGo').addEventListener('click', () => showView('live'));
  // „Hier mithören“ (1.8.221): lief Live schon (Dauerwache, anderes Gerät), zeigte das Dashboard nur „Stopp“ – zum Ton
  // kam man nur über Stopp + Hören, und das beendete die Dauerwache. Ein Tipp verbindet jetzt nur den Ton; Browser
  // spielen Ton erst nach einem Tipp ab, darum geht es nicht von allein.
  function liveListening() {
    const el = $('liveAudio');
    return !!(live.playing || live.connecting) || (!el.hidden && !!el.getAttribute('src') && !el.paused);
  }
  function liveListenUI() {
    const show = !!(live.active || live.srvActive) && !liveListening();
    $('liveListen').hidden = !(show && live.active);
    $('liveBannerListen').hidden = !show;
  }
  async function liveListen() {
    liveEnsureCtx();                                           // synchron im Tipp, sonst bleibt der Browser stumm
    if (Number($('liveVol').value) === 0) {                    // stand auf 0 %: wer „mithören“ tippt, will etwas hören
      $('liveVol').value = 50; $('liveVol').dispatchEvent(new Event('input'));
      toast(EN ? 'Volume was at 0 % – now 50 %' : 'Lautstärke stand auf 0 % – jetzt 50 %');
    }
    await liveAudio();
  }
  function liveEnsureCtx() {
    // muss synchron im Klick passieren, sonst bleibt der Browser stumm
    if ($('liveFallback').checked) return;
    try {
      if (!live.ctx) live.ctx = new (window.AudioContext || window.webkitAudioContext)();
      if (live.ctx.state === 'suspended') live.ctx.resume();
    } catch (e) { $('liveFallback').checked = true; }
  }
  async function liveStart(body) {
    liveEnsureCtx();
    $('liveText').textContent = 'starte …';
    try {
      const d = await post('/api/live/start', body);
      liveSetUI(Object.assign({ active: true }, d.live));
      if (d.live && d.live.retuned) { liveRetuned(d.live.retuned); body = Object.assign({}, body, { freq_hz: d.live.retuned.to }); }
      // Dauerwache: zieht der Pi seit 1.8.221 selbst mit (Antwort mit „watch“) – nur einschalten, wenn sie noch aus war
      if ($('liveWatch').checked && !(d.live && d.live.watch)) liveWatchSend(true);
      if (!body.preset && !body.seek) liveRemember(body.freq_hz, body.mode);
      await liveAudio();
    } catch (e) {
      // Stick belegt: anbieten, den Scan bzw. die Satellitenaufnahme dafür abzubrechen
      if (!body.stop_scan && /läuft ein Scan/.test(e.message) && confirm('Gerade läuft ein Scan oder eine Satellitenaufnahme. Abbrechen und live hören?')) {
        $('liveText').textContent = 'Scan wird abgebrochen …';
        return liveStart(Object.assign({}, body, { stop_scan: true }));
      }
      $('liveText').textContent = 'Fehler: ' + e.message; toast('Live: ' + e.message, 6000); liveSetUI({ active: false }); $('liveText').textContent = 'Fehler: ' + e.message;
    }
  }
  async function liveAudio() {
    live.connecting = true; liveListenUI();
    try { await liveAudioConnect(); } finally { live.connecting = false; liveListenUI(); }
  }
  async function liveAudioConnect() {
    const el = $('liveAudio');
    if ($('liveFallback').checked) {
      el.hidden = false; el.src = '/api/live/stream.wav?t=' + Date.now();
      el.volume = Math.min(1, liveVolume());
      el.play().catch(e => { $('liveText').textContent = 'Player: ' + e.message; });
      return;
    }
    el.hidden = true; el.removeAttribute('src');
    if (!live.ctx) liveEnsureCtx();
    if (live.ctx && live.ctx.state === 'suspended') { try { await live.ctx.resume(); } catch (e) { } }
    if (!live.ctx || live.ctx.state !== 'running') { $('liveText').textContent = 'Browser lässt kein Audio zu – „einfacher Player“ anhaken und nochmal Hören drücken'; return; }
    if (live.reader) { try { await live.reader.cancel(); } catch (e) { } }
    const r = await fetch('/api/live/audio', { cache: 'no-store' });
    if (!r.ok) { $('liveText').textContent = 'Audio-Strom nicht verfügbar (' + r.status + ')'; return; }
    live.rate = Number(r.headers.get('X-Audio-Rate') || 24000);
    const rd = live.reader = r.body.getReader(); live.nextT = 0;
    live.playing = true;
    let carry = new Uint8Array(0);
    (async () => {
      while (true) {
        const { value, done } = await rd.read();
        if (done) break;
        let buf = new Uint8Array(carry.length + value.length); buf.set(carry); buf.set(value, carry.length);
        const n = Math.floor(buf.length / 2);
        const pcm = new Int16Array(buf.buffer, 0, n);
        carry = buf.slice(n * 2);
        if (!n) continue;
        const ab = live.ctx.createBuffer(1, n, live.rate); const ch = ab.getChannelData(0);
        for (let i = 0; i < n; i++) ch[i] = pcm[i] / 32768;
        const src = live.ctx.createBufferSource(); src.buffer = ab; src.connect(liveGainNode());
        const now = live.ctx.currentTime;
        // Vorlauf passt sich an: nach einem Aussetzer größer (bis 0,8 s), bei ruhigem Lauf langsam wieder kleiner
        live.lead = live.lead || 0.2;
        if (live.nextT < now + 0.05) { live.lead = Math.min(0.8, live.lead + 0.15); live.nextT = now + live.lead; live.calm = 0; }
        else if (++live.calm > 500) { live.lead = Math.max(0.2, live.lead - 0.05); live.calm = 0; }
        if (live.nextT > now + live.lead + 0.5) continue;       // zu weit voraus (Uhren laufen auseinander): Stück auslassen
        src.start(live.nextT); live.nextT += ab.duration;
      }
    })().catch(() => { }).finally(() => { if (live.reader === rd) { live.playing = false; liveListenUI(); } });
  }
  async function liveStop() {
    live.resumeAudio = false;
    try { await post('/api/live/stop'); } catch (e) { }
    if (live.reader) { try { await live.reader.cancel(); } catch (e) { } live.reader = null; }
    live.playing = false;
    const el = $('liveAudio'); el.pause(); el.removeAttribute('src'); el.hidden = true;
    liveSetUI({ active: false });
  }
  $('liveStart').addEventListener('click', () => liveStart({ freq_hz: lf(), mode: $('liveMode').value, squelch_db: Number($('liveSquelch').value), gain: $('liveGain').value }));
  $('liveStop').addEventListener('click', liveStop);
  $('liveListen').addEventListener('click', liveListen);
  $('liveBannerListen').addEventListener('click', liveListen);
  ['playing', 'pause', 'ended', 'error', 'emptied'].forEach(ev => $('liveAudio').addEventListener(ev, liveListenUI));
  // ausstehendes Nachstimmen (Feld verlassen) verwerfen – es würde den Suchlauf sofort wieder beenden
  const liveSeek = dir => (clearTimeout(tuneTimer), liveStart({ seek: dir, freq_hz: lf(), mode: $('liveMode').value, step_hz: Number($('liveStep').value), squelch_db: Number($('liveSquelch').value), gain: $('liveGain').value }));
  $('liveSeekUp').addEventListener('click', () => liveSeek('up'));
  $('liveSeekDown').addEventListener('click', () => liveSeek('down'));
  $('liveSeekStop').addEventListener('click', async () => {        // anhalten: auf der jetzigen Station bleiben
    try {
      const d = await post('/api/live/tune', { freq_hz: lf(), mode: $('liveMode').value, squelch_db: Number($('liveSquelch').value) });
      liveSetUI(Object.assign({ active: true }, d.live));
    } catch (e) { toast(e.message); }
  });
  let tuneTimer;
  // ---------- Wasserfall ----------
  const wfPal = (() => { const p = []; for (let i = 0; i < 256; i++) { const t = i / 255;
    const r = Math.round(255 * Math.min(1, Math.max(0, (t - .55) * 3))), g = Math.round(255 * Math.min(1, Math.max(0, t < .5 ? t * 1.6 : 1.3 - (t - .5) * .8))),
          b = Math.round(255 * Math.min(1, Math.max(0, t < .35 ? .25 + t * 2 : 1 - (t - .35) * 2.2))); p.push([r, g, b]); } return p; })();
  let wfSeq = 0, wfInfo = null, wfBusy = false;
  async function pollWaterfall() {
    if (wfBusy || !live.active || $('wfWrap').parentElement.closest('[hidden]') || document.visibilityState !== 'visible') return;
    wfBusy = true;
    try {
      const w = await api('/api/live/waterfall');
      if (w.row && w.row.length && w.seq !== wfSeq) {
        wfSeq = w.seq; wfInfo = w; $('wfWrap').hidden = false;
        const c = $('wf'), ctx = c.getContext('2d');
        ctx.drawImage(c, 0, 0, c.width, c.height - 1, 0, 1, c.width, c.height - 1);      // nach unten schieben
        const img = ctx.createImageData(c.width, 1), n = w.row.length;
        for (let x = 0; x < c.width; x++) { const v = w.row[Math.floor(x * n / c.width)], p = wfPal[v]; img.data.set([p[0], p[1], p[2], 255], x * 4); }
        ctx.putImageData(img, 0, 0);
        wfMarker(Date.now() - liveTouched < 1500 ? lf() : (w.active_hz || lf()));
        const k = v => (v / 1e6).toFixed(w.span_hz < 100000 ? 4 : 3);
        $('wfLo').textContent = k(w.center_hz - w.span_hz / 2); $('wfMid').textContent = k(w.center_hz); $('wfHi').textContent = k(w.center_hz + w.span_hz / 2);
      }
    } catch (e) { } finally { wfBusy = false; }
  }
  setInterval(pollWaterfall, 150);
  // Durchlassbereich je Demodulator relativ zur Abstimmfrequenz (Hz): wo das Signal liegen muss
  function passband() {
    const m = $('liveMode').value;
    return m === 'usb' ? [200, 2800] : m === 'lsb' ? [-2800, -200] : m === 'am' ? [-4500, 4500] : m === 'wfm' ? [-100000, 100000] : [-6250, 6250];
  }
  // Orientierung im Wasserfall: Strich auf der Abstimmfrequenz, Feld = was man gerade hört
  function wfMarker(f) {
    if (!wfInfo || !wfInfo.span_hz) return;
    const lo = wfInfo.center_hz - wfInfo.span_hz / 2, pos = v => (v - lo) / wfInfo.span_hz * 100;
    const [a, b] = passband(), x = pos(f);
    const show = x >= 0 && x <= 100;
    $('wfMark').hidden = $('wfPass').hidden = !show;
    if (!show) return;
    $('wfMark').style.left = x + '%';
    $('wfMark').dataset.f = (f / 1e6).toFixed(4);
    const pa = Math.max(0, pos(f + a)), pb = Math.min(100, pos(f + b));
    $('wfPass').style.left = pa + '%'; $('wfPass').style.width = Math.max(0.4, pb - pa) + '%';
  }
  function wfFreqAt(e) {
    const r = $('wf').getBoundingClientRect(), x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    return { f: wfInfo.center_hz - wfInfo.span_hz / 2 + x * wfInfo.span_hz, x };
  }
  $('wf').addEventListener('click', e => {                 // auf ein Signal tippen: so abstimmen, dass es im Feld liegt
    if (!wfInfo || !wfInfo.span_hz) return;
    const m = $('liveMode').value, ssb = ['usb', 'lsb'].includes(m);
    let { f } = wfFreqAt(e);
    if (ssb) f += m === 'lsb' ? 1400 : -1400;              // Sprache liegt neben dem Träger: Mitte der Sprache antippen
    const step = ssb ? 50 : m === 'wfm' ? 100000 : 12500;
    f = Math.round(f / step) * step;
    $('liveFreq').value = (f / 1e6).toFixed(ssb ? 5 : 4); wfMarker(f); liveRetune();
  });
  $('wf').addEventListener('mousemove', e => {
    if (!wfInfo || !wfInfo.span_hz) return;
    const { f, x } = wfFreqAt(e), h = $('wfHover');
    h.hidden = false; h.textContent = (f / 1e6).toFixed(4); h.style.left = (x * 100) + '%';
  });
  $('wf').addEventListener('mouseleave', () => { $('wfHover').hidden = true; });
  $('wf').addEventListener('wheel', e => {                 // Mausrad: feinstimmen
    if (!live.active) return;
    e.preventDefault();
    const m = $('liveMode').value, ssb = ['usb', 'lsb'].includes(m);
    const st = ssb ? (e.shiftKey ? 1000 : 50) : m === 'wfm' ? 100000 : Number($('liveStep').value) || 12500;
    const f = Math.round((lf() + (e.deltaY < 0 ? st : -st)) / st) * st;
    $('liveFreq').value = (f / 1e6).toFixed(ssb ? 5 : 4); wfMarker(f); liveRetune();
  }, { passive: false });
  let stateTimer = null;
  // RTTY/NAVTEX/Wetterfax auf der Mittenfrequenz (1.8.157): der Pi stellt 1,5 bzw. 1,9 kHz tiefer – hier anzeigen
  function liveRetuned(r) {
    if (!r) return;
    $('liveFreq').value = mhzField(r.to, true); wfMarker(r.to);
    const k = { rtty: 'RTTY', navtex: 'NAVTEX', wefax: EN ? 'Weather fax' : 'Wetterfax' }[r.kind] || r.kind, off = dn((r.from - r.to) / 1000, 1);
    toast(EN ? `${k}: tuned to ${dn(r.to / 1e6, 4)} MHz – the listed frequency is the centre of the signal, in USB the dial is ${off} kHz lower.`
      : `${k}: auf ${dn(r.to / 1e6, 4)} MHz gestellt – die angegebene Frequenz ist die Mitte der Aussendung, in USB liegt die Einstellung ${off} kHz darunter.`, 9000);
  }
  const liveRetune = direct => { liveTouched = Date.now(); direct = direct === true;
    if (!live.active) {                                    // auch ohne Empfang merken (für jeden Browser)
      clearTimeout(stateTimer);
      stateTimer = setTimeout(() => { const f = lf(); if (f > 0) post('/api/live/state', { freq_hz: f, mode: $('liveMode').value }).catch(() => { }); }, 1500);
      return;
    } clearTimeout(tuneTimer); tuneTimer = setTimeout(() => post('/api/live/tune', { freq_hz: lf(), mode: $('liveMode').value, squelch_db: Number($('liveSquelch').value), gain: $('liveGain').value, direct })
      .then(d => { liveRetuned(d.retuned); liveRememberLater(lf(), $('liveMode').value); }).catch(e => toast(e.message)), 80); };
  // „Zuletzt gehört“ erst nach 5 s auf derselben Frequenz (kein Eintrag für jeden Zwischenschritt)
  let rememberTimer = null;
  function liveRememberLater(f, m) { clearTimeout(rememberTimer); rememberTimer = setTimeout(() => { if (live.active && Math.abs(lf() - f) < 100 && $('liveMode').value === m) liveRemember(f, m); }, 5000); }
  document.querySelectorAll('[data-livestep]').forEach(b => b.addEventListener('click', () => {
    const v = Number($('liveStep').value);          // gewähltes Raster gilt (beim Wechsel auf UKW/SSB wird es vorbelegt)
    const s = v === 8333 ? 25000 / 3 : v, dir = Number(b.dataset.livestep);
    const f = Math.round((Math.round(lf() / s) + dir) * s);       // auf das Raster einrasten
    $('liveFreq').value = (f / 1e6).toFixed(v % 1000 ? 5 : 4); liveRetune();
  }));
  // in kHz, Hz oder mit Einheit eingetippt: im Feld als MHz zeigen, bevor die anderen den Wert lesen (1.8.197)
  $('liveFreq').addEventListener('change', () => {
    const t = $('liveFreq').value, f = freqHz(t);
    if (f > 0 && f !== Math.round(parseFloat(t.replace(',', '.')) * 1e6)) $('liveFreq').value = mhzField(f, ['usb', 'lsb'].includes($('liveMode').value));
  });
  $('liveFreq').addEventListener('change', () => liveRetune(true));   // eingetippt: RTTY usw. auf der Mitte richtig stellen
  $('liveStep').addEventListener('change', () => post('/api/live/state', { step_hz: Number($('liveStep').value) }).catch(() => { }));
  function ssbUi() {
    const ssb = ['usb', 'lsb'].includes($('liveMode').value);
    $('liveSsbHint').hidden = !ssb;
    if (ssb && Number($('liveStep').value) >= 5000) $('liveStep').value = '1000';      // SSB: 1-kHz-Schritte vorbelegen
    if ($('liveMode').value === 'wfm' && liveModeChanged) $('liveStep').value = '100000';   // UKW: 100-kHz-Raster vorbelegen
    if (wfInfo) wfMarker(lf());
  }
  let liveModeChanged = false;
  $('liveMode').addEventListener('change', () => { liveModeChanged = true; ssbUi(); liveModeChanged = false; liveRetune(); });
  ssbUi();
  $('liveSquelch').addEventListener('change', liveRetune);
  $('liveGain').addEventListener('change', () => { try { localStorage.setItem('liveGain', $('liveGain').value); } catch (e) { } liveRetune(); });
  try { const g = localStorage.getItem('liveGain'); if (g !== null && [...$('liveGain').options].some(o => o.value === g)) $('liveGain').value = g; } catch (e) { }
  // Lautstärke (0–150 %, über 100 % lauter als die Sendung), je Browser gemerkt
  function liveVolume() { return Number($('liveVol').value) / 100; }
  function liveGainNode() {
    if (!live.gain || live.gain.context !== live.ctx) { live.gain = live.ctx.createGain(); live.gain.connect(live.ctx.destination); }
    live.gain.gain.value = liveVolume();
    return live.gain;
  }
  function setVol() {
    $('liveVolTxt').textContent = $('liveVol').value + ' %';
    if (live.gain) live.gain.gain.value = liveVolume();
    $('liveAudio').volume = Math.min(1, liveVolume());
    try { localStorage.setItem('liveVol', $('liveVol').value); } catch (e) { }
  }
  try { const v = localStorage.getItem('liveVol'); if (v !== null) $('liveVol').value = v; } catch (e) { }
  $('liveVol').addEventListener('input', setVol); setVol();
  $('liveFallback').addEventListener('change', () => { if (live.active) { liveEnsureCtx(); liveAudio(); } });

  // 1.8.214: Der Pi schickt nur noch die seit der letzten Abfrage neuen oder fortgeschriebenen Dekodierungen (vorher
  // jede Sekunde alle letzten 60, bei FT8 10–15 KB) – die Liste führt das Dashboard selbst, je Live-Sitzung (sid).
  function liveDecMerge(d) {
    const m = live.decm || (live.decm = { sid: null, seq: 0, ev: [] });
    if (!d) { m.sid = null; m.seq = 0; m.ev = []; return d; }
    if (d.full || d.sid !== m.sid) m.ev = [];
    m.sid = d.sid; m.seq = d.seq;
    for (const e of d.events || []) { const i = m.ev.findIndex(x => x.seq === e.seq); if (i >= 0) m.ev[i] = e; else m.ev.push(e); }
    m.ev.sort((a, b) => b.seq - a.seq); if (m.ev.length > 60) m.ev.length = 60;
    return Object.assign({}, d, { events: m.ev.slice() });
  }
  // Seite verdeckt (Hintergrund-Tab, Handy gesperrt): ohne Live gar nicht fragen, mit Live (Ton im Hintergrund) alle 5 s –
  // das genügt, um den Ton nach einer Pause für einen Überflug wieder zu verbinden (1.8.214)
  const pageShown = () => document.visibilityState !== 'hidden';
  async function pollLive() {
    if (!pageShown()) { if (!(live.active || live.resumeAudio)) return; live.awayN = (live.awayN || 0) + 1; if (live.awayN % 5) return; }
    const m = live.decm;
    try {
      const st = await api('/api/live/status' + (m && m.sid ? `?since=${m.seq}&sid=${encodeURIComponent(m.sid)}` : ''));
      st.decode = liveDecMerge(st.decode || null);
      if (st.active || live.active || st.paused || live.resumeAudio) liveSetUI(st);
    } catch (e) { }
  }
  document.addEventListener('visibilitychange', () => {   // wieder sichtbar: gleich frisch statt erst nach dem nächsten Takt
    if (!pageShown()) return;
    live.awayN = 0; pollLive(); pollStatus(); loadNotices(); loadSatPasses();
  });
  // Treffer direkt live hören
  window.__liveFromHit = (h) => {
    const m = h.mode === 'am' ? 'am' : h.mode === 'wfm' ? 'wfm' : (h.sideband ? h.sideband.toLowerCase() : (['fm', 'relais', 'dv', 'aprs', 'pocsag', 'data', 'sat'].includes(h.mode) ? 'nfm' : (h.rf_hz < 10e6 ? 'lsb' : 'usb')));
    const f = h.rf_hz + (h.carrier_delta_hz || 0);
    $('liveFreq').value = (f / 1e6).toFixed(h.device === 'rtlsdr' ? 4 : 5); $('liveMode').value = m;
    showView('live');
    liveStart({ freq_hz: Math.round(f), mode: m, squelch_db: 0, device: h.device });
  };

  // ---------- Protokoll ----------
  const EVENT_TEXT = {
    // 1.8.237
    'live_usb_reset': 'Live: Stick am USB zurückgesetzt',
    // 1.8.240
    'mesh_usb_parked': 'Mesh: USB-Companion ruht (Bot über den HAT)', 'mesh_identity_new': 'Mesh: Node hat einen neuen Schlüssel',
    'lora_bot': 'Bot: Weg geändert (HAT oder USB-Node)', 'hat_clone_started': 'Bot: Übernehmen vom USB-Node gestartet',
    'hat_clone': 'Bot vom USB-Node auf den HAT übernommen', 'hat_clone_failed': 'Bot: Übernehmen fehlgeschlagen',
    // 1.8.241
    'hat_room_clone_started': 'Room-Server: Umzug vom USB auf den HAT gestartet', 'hat_room_clone': 'Room-Server vom USB auf den HAT übernommen',
    'hat_room_clone_failed': 'Room-Server: Übernehmen fehlgeschlagen', 'hat_room_password': 'Room-Server auf dem HAT: Admin-Passwort geändert',
    'hat_room_login': 'Room-Server auf dem HAT: Bot angemeldet',
    'sstv_image_keep': 'SSTV-Bild: behalten (★)', 'sstv_image_unkeep': 'SSTV-Bild: nicht mehr behalten',
    'sstv_call_queued': 'Webseite: Rufzeichen zum Nachtragen vorgemerkt', 'sstv_call_sent': 'Webseite: Rufzeichen nachgetragen',
    'sstv_call_dropped': 'Webseite: Rufzeichen verworfen (Bild nicht auf der Seite)', 'sstv_call_failed': 'Webseite: Rufzeichen nicht nachgetragen',
    'sstv_call_queue_failed': 'Webseite: Rufzeichen nicht vorgemerkt',
    'hat_room_advert': 'Room-Server auf dem HAT: Advert',
    'hat_room_posted': 'Room-Server auf dem HAT: Beitrag als Server geschrieben', 'hat_room_deleted': 'Room-Server auf dem HAT: Beiträge gelöscht',
    'hat_room_set': 'Room-Server auf dem HAT: Einstellungen geändert',
    // 1.8.293
    'lora_regions': 'openHop: Regionen des Repeaters geändert',
    'ft8_start': 'FT8-Ansicht gestartet', 'jt9_installed': 'Zweiter FT8-Dekoder installiert (jt9 aus wsjtx)', 'jt9_missing': 'Zweiter FT8-Dekoder ließ sich nicht installieren – ft8_lib läuft weiter',
    // 1.8.242
    'beacon_back': 'Baken: laut Liste außer Betrieb, sendet aber wieder', 'antenna_attached': 'Antenne am Empfänger eingetragen', 'device_auto_set': 'Scan: Gerätewahl auf „automatisch“ gestellt', 'device_auto_failed': 'Scan: Gerätewahl nicht umgestellt', 'beacon_round_started': 'Baken: Runde gestartet', 'beacon_round_done': 'Baken: Runde fertig', 'beacon_round_failed': 'Baken: Runde fehlgeschlagen', 'beacon_overload': 'Baken: Messung verworfen – Stick übersteuert (Direktabtastung)', 'beacon_band_rejected': 'Baken: Band verworfen – Bake außer Betrieb „gehört“ (Störung auf dem Band)', 'beacon_tune_failed': 'Baken: Funkgerät hat nicht umgestimmt – Band verworfen', 'beacon_purged': 'Baken: Messungen der Direktabtastung gelöscht', 'beacon_purged_old': 'Baken: alte NCDXF-Messungen gelöscht (vor der Erkennung am Morse-Rufzeichen)', 'beacon_purge_failed': 'Baken: Aufräumen alter Messungen fehlgeschlagen',
    'beacon_round_skipped': 'Baken: Runde ausgelassen', 'beacon_round_stopped': 'Baken: Runde von Hand abgebrochen', 'beacon_settings': 'Baken: Einstellung geändert',
    'beacon_sent': 'Baken: CSV verschickt', 'beacon_turn_failed': 'Baken: Reihenfolge der Bänder nicht gespeichert', 'beacon_loop_failed': 'Baken: Fehler im Zeitplan',
    'beacon_round_paused': 'Baken: Runde pausiert (Vorrang)', 'beacon_round_resumed': 'Baken: Runde geht weiter', 'beacon_item_failed': 'Baken: eine Bake ausgelassen (Empfänger)',
    'beacon_nearby': 'Baken: Baken im Umkreis eingetragen', 'beacon_hf': 'Baken: Kurzwellenbake an- oder abgewählt', 'beacon_paste': 'Baken: Liste eingefügt',
    'beacon_pi4_status': 'PI4-Bake meldet einen Zustand', 'beacon_web_sent': 'Baken: Monat auf die Webseite geschickt', 'beacon_web_failed': 'Baken: Webseite nicht erreicht',
    // 1.8.239
    'lora_advert': 'openHop: Advert', 'lora_tick_failed': 'openHop: Advert nach dem Start fehlgeschlagen',
    // 1.8.236
    'lora_install_started': 'openHop: Installation gestartet', 'lora_set': 'openHop: Einstellungen geändert', 'lora_started': 'openHop gestartet', 'lora_stopped': 'openHop gestoppt',
    // 1.8.235
    'live_stall': 'Live: Empfänger liefert keine Daten – neu gestartet', 'live_stall_end': 'Live: Empfänger liefert wieder Daten', 'watch_hung': 'Dauerwache hing – neu gestartet',
    // 1.8.234
    'hat_set': 'HAT: Einstellungen geändert', 'hat_setup_started': 'HAT: Einrichten gestartet', 'hat_probe': 'HAT geprüft (nur lesend)',
    // 1.8.80
    'sstv_call_set': 'SSTV-Bild: Rufzeichen eingetragen', 'sstv_adif_downloaded': 'SSTV-Hörer-Log heruntergeladen', 'cleanup_keep_sstv_set': 'Aufräumen: SSTV-Bilder behalten eingestellt',
    // 1.8.78
    'held_after_power_loss': 'Nach Stromausfall angehalten', 'hold_released': 'Freigegeben – läuft wieder nach Plan',
    'scheduler.held': 'Zeitplaner wartet auf Freigabe', 'hold_ended': 'Zeitplaner läuft wieder', 'powerhold_failed': 'Anhalten nach Stromausfall: Fehler',
    'after_power_loss_set': 'Verhalten nach Stromausfall eingestellt',
    // 1.8.75
    'satellite_invalid': 'Satellit ohne Bahnrechnung (verglüht?) – übersprungen', 'tle_fetch_now': 'Bahndaten von Hand geholt', 'tle_refresh_failed': 'Bahndaten im Hintergrund nicht geholt', 'logs_capped': 'Protokolle gekürzt (alte Fassung .1 behalten)',
    // 1.8.73: WLAN (vorher ohne Beschreibung)
    'wifi.wifi_lost': 'WLAN weg (Router antwortet nicht)', 'wifi.wifi_restored': 'WLAN wieder da', 'wifi.wifi_heal': 'WLAN: Reparaturschritt',
    'wifi.wifi_blip': 'WLAN: kurzer Aussetzer (keine Meldung)', 'wifi.wifi_ping_quiet': 'WLAN: Router antwortet nicht auf Ping, aber auf Verbindungen – kein Ausfall', 'wifi.wifi_blips_summary': 'WLAN: kurze Aussetzer des Tages',
    'webapp.mem_jump': 'Webserver: Speicher kurz stark gestiegen (zur Fehlersuche)',
    'webapp.sat_prio_reset': 'Satelliten-Priorität auf Grundeinstellung, Statistik gelöscht',
    'mesh.wp_map_failed': 'MeshCore-Karte an die Webseite: Fehler', 'mesh.wp_map_sent': 'MeshCore-Karte an die Webseite geschickt',
    'mesh.wp_mesh_failed': 'MeshCore an die Webseite: Fehler', 'mesh.wp_mesh_sent': 'MeshCore an die Webseite geschickt', 'webapp.wp_mesh_set': 'MeshCore an die Webseite eingestellt', 'webapp.wp_mesh_test_ok': 'MeshCore an die Webseite: Verbindung geprüft',
    'webapp.overview_slow': 'Übersicht langsam berechnet (Teile mit Zeit)', 'webapp.overview_failed': 'Übersicht: Fehler beim Berechnen', 'webapp.overview_stuck': 'Übersicht: Berechnung hing, neu gestartet', 'mesh_radio_changed': 'Mesh: Funkprofil gewechselt (Node startet neu)', 'mesh_board_deleted': 'Mesh: Beiträge am schwarzen Brett gelöscht (nur auf dem Pi)', 'mesh_radio_ok': 'Mesh: nach dem Funkwechsel wird das Mesh gehört', 'mesh_radio_deaf': 'Mesh: nach dem Funkwechsel 10 min nichts gehört',
    'webapp.backup_deleted': 'Sicherung gelöscht',
    'wifi.wifi_back_to_main': 'WLAN: zurück zum Haupt-WLAN',
    // 1.8.53
    'own_frequencies_set': 'Eigene Frequenzen geändert',
    // 1.8.42: Ereignisse ohne Beschreibung (sonst stand im Protokoll der Rohname)
    'mesh_connected': 'Mesh: verbunden', 'mesh_lost': 'Mesh: Verbindung weg', 'mesh_no_access': 'Mesh: kein Zugriff auf den Node', 'mesh_no_answer': 'Mesh: Gerät antwortet nicht', 'mesh_stopped': 'Mesh: beendet', 'mesh_msg': 'Mesh-Nachricht', 'mesh_open_failed': 'Mesh: Gerät ließ sich nicht öffnen', 'mesh_start_failed': 'Mesh ließ sich nicht starten', 'mesh_port_set': 'Mesh: Anschluss gewählt', 'mesh_alert_failed': 'Mesh-Warnung ließ sich nicht melden', 'mesh_set': 'Mesh-Node eingestellt', 'mesh_set_failed': 'Mesh-Node ließ sich nicht einstellen', 'mesh_private_added': 'Mesh: privater Kanal eingetragen', 'mesh_secret_shown': 'Mesh: Schlüssel eines privaten Kanals angezeigt', 'mesh_secret_denied': 'Mesh: Schlüssel nicht angezeigt (Passwort falsch)', 'mesh_clock_set': 'Mesh: Uhr des Nodes gestellt', 'mesh_sent': 'Mesh: Nachricht gesendet', 'afutools_set': 'afu.tools: Einstellung geändert', 'afutools_repeaters': 'afu.tools: Relais abgerufen', 'afutools_failed': 'afu.tools: Abruf fehlgeschlagen', 'afutools_qth': 'afu.tools: Locator nachgefragt', 'afutools_wx': 'afu.tools: Funkwetter abgerufen', 'afutools_cal': 'afu.tools: Contest- und DX-Kalender abgerufen', 'afutools_spots': 'afu.tools: seltene DX-Spots abgerufen', 'afutools_los': 'afu.tools: Sichtlinie zu Relais berechnet', 'mesh_advert_sent': 'Mesh: Advert versendet', 'mesh_clock_failed': 'Mesh: Uhr ließ sich nicht stellen', 'mesh_server_connected': 'Mesh: Repeater/Room-Server verbunden', 'mesh_room_login': 'Mesh: am Room-Server angemeldet', 'mesh_room_login_failed': 'Mesh: Anmeldung am Room-Server abgelehnt', 'mesh_server_set': 'Mesh: Server eingestellt', 'mesh_server_set_failed': 'Mesh: Server ließ sich nicht einstellen',
    'analysis_skipped': 'Auswertung übersprungen', 'auto_backup': 'Automatische Sicherung', 'backup_verified': 'Sicherung probeweise geprüft: in Ordnung', 'backup_verify_failed': 'Probeprüfung der Sicherung: Fehler', 'backup_verify_skipped': 'Probeprüfung der Sicherung nicht möglich', 'backup_now': 'Sicherung von Hand', 'backup_now_failed': 'Sicherung von Hand fehlgeschlagen', 'mesh_bot_reply': 'Antwortbot hat geantwortet', 'mesh_bot_skipped': 'Antwortbot: Ruhezeit', 'mesh_bot_failed': 'Antwortbot: Fehler', 'mesh_bot_set': 'Antwortbot eingestellt', 'mesh_bot_blocked': 'Antwortbot: Absender gesperrt', 'mesh_contact_added': 'Mesh: Kontakt gemerkt', 'mesh_contact_removed': 'Mesh: Kontakt entfernt', 'mesh_contact_node': 'Mesh: Kontakt am Node gespeichert', 'mesh_telemetry': 'Mesh: Telemetrie abgefragt', 'mesh_status': 'Mesh: Status abgefragt', 'mesh_neighbours': 'Mesh: Nachbarn abgefragt', 'mesh_owner': 'Mesh: Eigentümerinfos abgefragt', 'mesh_scope_set': 'Mesh: Region (Scope) gesetzt', 'mesh_regions_scan': 'Mesh: Regionen der Repeater gesucht', 'mesh_all': 'Mesh: alles abgefragt', 'mesh_trace': 'Mesh: Ping (Trace)', 'live_retuned': 'Live: Frequenz für den Dekoder richtig gestellt', 'mesh_bot_unblocked': 'Antwortbot: Absender freigeschaltet', 'mesh_bot_owner': 'Antwortbot: geheimer Befehl', 'mesh_bot_owner_set': 'Antwortbot: geheime Befehle eingestellt', 'mesh_bot_denied': 'Antwortbot: geheimer Befehl von Fremdem – keine Antwort', 'mesh_bot_owner_clock': 'Antwortbot: geheimer Befehl nicht ausgeführt – Sendezeit passt nicht zur Uhr', 'mesh_bot_owner_ambiguous': 'Antwortbot: Schlüsselanfang doppelt – geheime Befehle gesperrt', 'mesh_bot_replay': 'Antwortbot: Nachricht schon gehabt – nicht noch einmal ausgeführt', 'tg_rich_failed': 'Telegram: Tabelle abgelehnt – als Text geschickt', 'live_overload': 'Live: Eingang massiv übersteuert', 'mesh_node_pdf': 'Mesh: Steckbrief als PDF geladen', 'scan_pause': 'Scans ausgesetzt / wieder nach Plan', 'scans_paused': 'Scans ausgesetzt (Zeitplaner)', 'scans_resumed': 'Scans wieder nach Plan', 'scan_requested': 'Scan angefordert', 'live_by_bot': 'Live per Antwortbot gestartet', 'live_stopped_by_bot': 'Live per Antwortbot beendet', 'mesh_bot_back': 'Antwortbot: nach Neustart gemeldet', 'diagnose_sent': 'Diagnosepaket verschickt', 'trx_tx_start': 'Funkgerät: Sendung beginnt', 'trx_tx_end': 'Funkgerät: Sendung zu Ende', 'trx_tx_stop': 'Funkgerät: STOPP', 'trx_tx_refused': 'Funkgerät: Senden abgelehnt', 'trx_ptt_stuck': 'Funkgerät: Sendetaste nicht sicher los!', 'trx_ptt_check_failed': 'Funkgerät: beim Start nicht erreichbar', 'trx_set': 'Funkgerät eingerichtet', 'trx_checked': 'Funkgerät: Verbindung geprüft', 'trx_baud_search': 'Funkgerät: Geschwindigkeit gesucht', 'pmsdr_set': 'PMSDR eingestellt', 'trx_image_set': 'Funkgerät: Bild zum Senden gespeichert', 'trx_card': 'Funkgerät: Antwort-/73-Karte gebaut', 'auto_on': 'SSTV-Automatik gestartet', 'auto_off': 'SSTV-Automatik beendet', 'auto_set': 'SSTV-Automatik eingestellt', 'auto_busy': 'SSTV-Automatik: Frequenz belegt – wartet', 'auto_reply': 'SSTV-Automatik: Antwort empfangen', 'auto_confirmed': 'SSTV-Automatik: Rufzeichen bestätigt', 'auto_ignored': 'SSTV-Automatik: Antwort ignoriert', 'auto_confirm_timeout': 'SSTV-Automatik: nicht bestätigt – weiter mit CQ', 'auto_repeat': 'SSTV-Automatik: Antwort wiederholt', 'auto_qso_failed': 'SSTV-Automatik: keine Karte der Gegenstation', 'auto_qso': 'SSTV-Automatik: QSO ins Logbuch', 'auto_push_failed': 'SSTV-Automatik: Push fehlgeschlagen', 'auto_failed': 'SSTV-Automatik: Fehler', 'pool_on': 'Frequenzpool gestartet', 'pool_off': 'Frequenzpool beendet', 'pool_park': 'Frequenzpool: SSTV gefunden – lauscht', 'pool_resume': 'Frequenzpool: kein Bild mehr – sucht weiter', 'pool_image': 'Frequenzpool: Bild empfangen', 'pool_set': 'Frequenzpool eingestellt', 'pool_push_failed': 'Frequenzpool: Push fehlgeschlagen', 'pool_failed': 'Frequenzpool: Fehler', 'pool_bg_on': 'Frequenzpool: Hintergrund-Suche läuft', 'pool_bg_off': 'Frequenzpool: Hintergrund-Suche aus', 'pool_bg_failed': 'Frequenzpool: Hintergrund-Suche – Gerät nicht verfügbar', 'live_tcp_failed': 'Live: Stick über rtl_tcp nicht möglich – weiter mit rtl_sdr', 'bg_yield': 'Zeitplaner bittet die Hintergrund-Suche um die Geräte', 'sstv_fskid': 'SSTV: Rufzeichen aus der FSK-ID gelesen', 'mesh_bot_test': 'Antwortbot: Testbetrieb', 'mesh_port_back': 'Mesh: Gerät hat sich am USB neu gemeldet – neuer Versuch', 'wifi_adapter_set': 'WLAN-Adapter gewählt', 'wifi_adapter_use': 'WLAN-Adapter verbindet', 'wifi_adapter_parked': 'WLAN-Adapter geparkt', 'wifi_adapter_released': 'WLAN-Adapter freigegeben', 'wifi_adapter_fallback': 'WLAN-Adapter: der andere übernimmt', 'wifi_adapter_failed': 'WLAN-Adapter: Fehler', 'xota_spots': 'POTA/SOTA-Spots geholt', 'xota_failed': 'POTA/SOTA: Fehler', 'tropo_fetched': 'Tropo: Vorhersage geholt', 'tropo_failed': 'Tropo: Abruf fehlgeschlagen', 'tropo_set': 'Tropo: ein- oder ausgeschaltet', 'xota_set': 'Parks & Gipfel eingestellt', 'afutools_xota': 'afu.tools: Parks & Gipfel geholt', 'decode_skipped': 'Dekodieren übersprungen', 'stick_main_auto': 'Stick automatisch Haupt-Stick', 'stick_new': 'Neuer Stick erkannt', 'stick_serial_written': 'Seriennummer geschrieben', 'stick_unsupported': 'Gerät nicht unterstützt', 'check_failed': 'Prüfung fehlgeschlagen', 'internet_back': 'Internet wieder da', 'network_changed': 'Netz gewechselt', 'live_gap': 'Live: Lücke im Empfang', live_data_signal: 'Live: Datensignal erkannt', band_open_failed: 'Bandöffnung: Fehler', 'live_heard_failed': 'Live: Gehörte nicht gespeichert', 'live_recorded': 'Live: Aufnahme gespeichert', 'live.start_failed': 'Live ließ sich nicht starten', 'watch_loop_failed': 'Dauerwache: Fehler', 'watch_off': 'Dauerwache aus', 'watch_on': 'Dauerwache an', 'watch_restarted': 'Dauerwache neu gestartet', 'live_record_split': 'Live: umgestimmt – Mitschnitt geht in einer neuen Datei weiter', 'watch_start_failed': 'Dauerwache: Start fehlgeschlagen – neuer Versuch folgt', 'outbox_sent': 'Nachgeholte Nachrichten verschickt', 'push_sent': 'Meldung aufs Handy verschickt', 'push_failed': 'Meldung aufs Handy fehlgeschlagen', 'push_queued': 'Meldung aufs Handy: kein Netz, wird nachgeholt', 'test_mail_sent': 'Test-Mail verschickt', 'test_push_sent': 'Test-Push verschickt', 'sstv_upload_failed': 'SSTV-Bild: Upload fehlgeschlagen', 'sstv_uploaded': 'SSTV-Bild hochgeladen', 'rds_decoded': 'RDS dekodiert', 'rds_failed': 'RDS: Fehler', 'rundir_recreated': 'Arbeitsordner neu angelegt', 'pass_stick_restart': 'Überflug: Stick neu gestartet', 'publish_prepare_failed': 'Überflug: Webseiten-Upload nicht vorbereitet', 'waterfall_failed': 'Wasserfall ließ sich nicht erzeugen', 'band_summary_failed': 'Bandübersicht: Fehler', 'fm_watch_failed': 'UKW-Beobachtung: Fehler', 'pmsdr_fifo_reconnect': 'PMSDR: Datenstrom neu verbunden', 'pmsdr_input_set': 'PMSDR: Eingang umgestellt', 'rtl_orphans_killed': 'Verwaiste RTL-Prozesse beendet', 'run_exception': 'Scan: unerwarteter Fehler', 'scan_yielded': 'Scan gibt den Stick frei', 'health_failed': 'Selbstprüfung: Fehler', 'publish_failed': 'Webseiten-Upload: Fehler', 'restore_done': 'Sicherung eingespielt', 'restore_failed': 'Einspielen fehlgeschlagen', 'restore_stick_adopt_failed': 'Einspielen: Stick nicht übernommen', 'restore_stick_adopted': 'Einspielen: Stick übernommen', 'satellite_arming': 'Satelliten werden scharfgeschaltet', 'satellite_watchdog': 'Überflug hängt – beendet', 'scan_yield_requested': 'Scan soll den Stick freigeben', 'settings_unreadable': 'Einstellungen nicht lesbar', 'sticks_failed': 'Sticks: Fehler', 'sysmon_failed': 'Systemwerte: Fehler', 'reboot_requested': 'Neustart angefordert', 'shutdown_requested': 'Herunterfahren angefordert', 'restart_requested': 'Dienst-Neustart angefordert', 'dir_move_failed': 'Programmordner nicht umgezogen', 'dir_move_skipped': 'Programmordner-Umzug ausgelassen', 'dir_moved': 'Programmordner umgezogen', 'hostname_change_failed': 'Rechnername nicht geändert', 'hostname_changed': 'Rechnername geändert', 'hostname_notice_failed': 'Rechnername: Hinweis fehlgeschlagen', 'services_rename_failed': 'Dienste nicht umbenannt', 'services_renamed': 'Dienste umbenannt', 'backup_dir_move_failed': 'Sicherungsordner nicht umgezogen', 'backup_dir_rename_failed': 'Sicherungsordner nicht umbenannt', 'backup_dir_renamed': 'Sicherungsordner umbenannt', 'update_failed': 'Update fehlgeschlagen', 'auto_backup_set': 'Automatische Sicherung eingestellt', 'backup_downloaded': 'Sicherung heruntergeladen', 'backup_from_target': 'Sicherung vom Ziel eingespielt', 'backup_target_nas': 'Sicherungsziel: Netzwerkfreigabe', 'backup_target_nas_removed': 'Netzwerkfreigabe entfernt', 'backup_target_usb': 'Sicherungsziel: USB-Stick', 'backup_target_remote': 'Sicherungsziel: Server/Cloud', 'backup_target_remote_ok': 'Server/Cloud: Verbindung geprüft', 'backup_target_remote_failed': 'Server/Cloud: Verbindung fehlgeschlagen', 'backup_target_remote_removed': 'Server/Cloud-Ziel entfernt', 'backup_uploaded': 'Sicherung hochgeladen', 'backup_usb_ejected': 'USB-Stick ausgeworfen', 'diagnose_downloaded': 'Diagnose heruntergeladen', 'eibi_refresh_failed': 'EiBi: Herunterladen fehlgeschlagen', 'eibi_uploaded': 'EiBi-Liste hochgeladen', 'follow_updated': 'Satelliten-Nachführung eingestellt', 'hf_device_updated': 'Kurzwellengerät eingestellt', 'interference_changed': 'Störlinie geändert', 'live_favorites_saved': 'Live-Favoriten gespeichert', 'location_confirmed': 'Standort bestätigt', 'publish_set': 'Webseiten-Upload eingestellt', 'restore_requested': 'Einspielen angefordert', 'satellites_armed_now': 'Satelliten sofort scharf', 'satellites_arming': 'Satelliten in 1 Minute scharf', 'scan_stop_requested': 'Scan-Abbruch angefordert', 'scheduler_dead_fallback': 'Zeitplaner antwortet nicht – Scan direkt gestartet', 'sstv_event_added': 'SSTV-Termin eingetragen', 'sstv_event_deleted': 'SSTV-Termin gelöscht', 'sstv_events_failed': 'SSTV-Termine: Abruf fehlgeschlagen', 'sstv_manual_queued': 'SSTV-Bild für die Webseite vorgemerkt', 'stick_updated': 'Stick-Einstellungen gespeichert', 'time_mode_set': 'Zeitangaben umgestellt', 'ui_prefs_failed': 'Ansicht-Profil: Fehler', 'update_started': 'Update gestartet', 'watchdog_ping_failed': 'Webserver: Selbstprüfung ohne Antwort', 'webapp_stall': 'Dashboard hing kurz', 'webapp_stall_probe_failed': 'Dashboard-Hänger: Prüfung fehlgeschlagen', 'wifi_fallback_added': 'Ersatz-WLAN eingetragen', 'wifi_psk_stored': 'WLAN-Passwort gespeichert', 'wifi_fallback_removed': 'Ersatz-WLAN entfernt', 'wsjtx_udp_set': 'Weitergabe im Netz (WSJT-X) eingestellt',
    'notice_raised': 'Hinweis gemeldet', 'notice_resolved': 'Hinweis behoben', 'notice_event': 'Ereignis gemeldet', 'update_done': 'Update fertig', 'rescue.start': 'Notfallseite gestartet', 'sysupdate_checked': 'Systemupdates geprüft', 'sysupgrade_requested': 'Systemupdate angefordert', 'sysupgrade_started': 'Systemupdate gestartet', 'sysupgrade_done': 'Systemupdate fertig', 'sysupgrade_failed': 'Systemupdate fehlgeschlagen', 'sysupgrade_waiting': 'Systemupdate wartet auf eine freie Minute', 'sysupgrade_cancelled': 'Systemupdate nicht mehr angefordert', 'sysupgrade_start_failed': 'Systemupdate ließ sich nicht starten', 'reboot_after_update': 'Neustart nach Systemupdate', 'reboot_postponed': 'Neustart verschoben', 'reboot_done': 'Neustart nach Systemupdate erledigt', 'sysupdate_settings': 'Systemupdates eingestellt', 'sysupdate_failed': 'Systemupdates: Fehler', 'foreign_request_blocked': 'Anfrage einer fremden Webseite abgewiesen', 'live_image_delete_unkept': 'Live-Bilder ohne ★ gelöscht', 'watch_moved': 'Dauerwache zieht mit', 'host_blocked': 'Aufruf unter unbekanntem Namen abgewiesen (DNS-Rebinding)', 'auth_hosts_set': 'Weitere Namen fürs Dashboard gespeichert', 'backup_key_set': 'Passwort der Zugangsdaten gesetzt', 'backup_key_cleared': 'Passwort der Zugangsdaten gelöscht', 'live_image_keep': 'Bild aus Live behalten (★)', 'live_image_unkeep': 'Bild aus Live nicht mehr behalten', 'live_image_delete': 'Bild aus Live gelöscht', 'live_image_publish': 'Bild aus Live für die Webseite vorgemerkt', 'ui_prefs_replaced': 'Ansicht-Profil übernommen', 'ui_prefs_copied': 'Ansicht-Profil kopiert', 'backup_dir_moved': 'Sicherungsordner umgezogen', 'writewatch_failed': 'Schreib-Zählung: Fehler', 'db_keeper_failed': 'Ruhende Datenbank-Verbindung: Fehler', 'wavelog_set': 'Wavelog eingestellt', 'wavelog_test_ok': 'Wavelog-Verbindung geprüft', 'wavelog_test_failed': 'Wavelog-Verbindung fehlgeschlagen', 'wavelog_fetched': 'Wavelog: neue QSOs abgeholt', 'wavelog_full': 'Wavelog: Logbuch neu abgeholt', 'wavelog_failed': 'Wavelog: Abruf fehlgeschlagen', 'wavelog_entities': 'Wavelog: Länder neu zugeordnet', 'cty_updated': 'Länderdatei aktualisiert', 'cty_failed': 'Länderdatei: Abruf fehlgeschlagen', 'sat_other_failed': 'Überflüge der übrigen Satelliten: Fehler', 'live_yield': 'Live hält kurz an', 'live_resumed': 'Live läuft weiter', 'auth_none': 'Dashboard ohne Passwort', 'live_thumb_failed': 'Vorschaubild ließ sich nicht erzeugen',
    run_start: 'Scan gestartet', run_done: 'Scan fertig', run_failed: 'Scan fehlgeschlagen', run_cancelled: 'Scan abgebrochen',
    run_interrupted: 'Scan unterbrochen', schedule_start: 'Zeitplan beginnt', schedule_end: 'Zeitplan endet', schedule_live_yield: 'Zeitplan: Live hält kurz an', schedule_kick_skipped: 'Zeitplan: Scan zu Beginn ausgelassen',
    satellite_live_yield: 'Überflug: Live hält kurz an', live_yield: 'Live angehalten', live_resumed: 'Live läuft weiter', watch_yield: 'Dauerwache angehalten', watch_resumed: 'Dauerwache läuft weiter',
    scan_start: 'Scan wird gestartet', scan_postponed: 'Scan verschoben', scan_not_needed: 'Kein Scan nötig',
    eibi_download_failed: 'EiBi: Sendeplan nicht geholt', sstv_events_fetched: 'SSTV-Termine geholt', sstv_events_source_failed: 'SSTV-Termine: Quelle nicht erreichbar',
    beacon_pi4_status: 'Baken: Zustandsmeldung per PI4', ft8_watch_failed: 'FT8-Mithören fehlgeschlagen', scan_stopped: 'Scan beendet',
    trigger_ignored: 'Scan-Anforderung ignoriert', band_start: 'Band wird abgesucht', band_skipped: 'Band übersprungen',
    device_opened: 'Empfänger geöffnet', device_open_failed: 'Empfänger lässt sich nicht öffnen', hit: 'Treffer',
    rtl_no_data: 'RTL-SDR liefert keine Daten', rtl_recovered: 'RTL-SDR läuft wieder', band_profile_saved: 'Profil (Bänder & Betriebsarten) gespeichert', band_profile_applied: 'Profil (Bänder & Betriebsarten) eingestellt', band_profile_deleted: 'Profil (Bänder & Betriebsarten) gelöscht', recording_finalize_failed: 'Treffer-Aufnahme nicht verkleinert (unverändert gespeichert)', rtl_usb_reset: 'RTL-SDR per USB neu angemeldet',
    scan_hung: 'Scan hängt', ft8_watch_failed: 'FT8/FT4-Wache fehlgeschlagen', sstv_watch_failed: 'SSTV-Wache fehlgeschlagen',
    satellite_start: 'Überflug: Aufnahme startet', satellite_skipped: 'Überflug übersprungen', satellite_retry: 'Überflug: Start wiederholt', satellite_problem: 'Satelliten: Problem', satellite_paused: 'Satelliten pausiert (PMSDR gewählt)', band_scanned: 'Band abgehört', 'live.start': 'Live-Empfang gestartet', 'live.stop': 'Live-Empfang beendet', 'live.tune': 'Live-Empfang abgestimmt', api_error: 'Fehler bei einer Anfrage', stopped_for_live: 'Für Live-Empfang abgebrochen', pass_cancelled: 'Überflug abgebrochen (Benutzer)', satellite_stop_requested: 'Abbruch der Satellitenaufnahme angefordert', pskreporter_sent: 'An PSK Reporter gemeldet', pskreporter_failed: 'PSK Reporter: Fehler', watch_hit: 'Beobachtung ausgelöst', watch_failed: 'Beobachtungsliste: Fehler', live_alert_failed: 'Rufzeichen-Alarm (Live): Fehler', antenna_changed: 'Antenne gewechselt', stick_single_used: 'Einziger Stick wird benutzt', sstv_alert: 'SSTV-Termin gemeldet', cleanup_done: 'Aufgeräumt', cleanup_failed: 'Aufräumen abgebrochen', sstv_alert_failed: 'SSTV-Meldung: Fehler', sstv_alert_setting: 'SSTV-Vorwarnung eingestellt', stick_merged: 'Doppelter Stick-Eintrag zusammengeführt', scan_waits_for_pass: 'Scan wartet auf den Überflug', scan_request_cancelled: 'Angeforderter Scan verworfen', scan_request_dropped: 'Wartender Scan verworfen', trigger_expired: 'Scan-Anforderung verfallen', scan_request_stale: 'Angeforderter Scan nicht gestartet', scan_start_rejected: 'Scan nicht gestartet (belegt)', stick_busy: 'Stick belegt – Scan nicht gestartet', already_running: 'Scanlauf läuft schon', antenna_profiles_saved: 'Antennen-Profile gespeichert', auto_cleanup: 'Automatisch aufgeräumt', sat_raw_deleted: 'Rohdaten eines Überflugs gelöscht', disk_full: 'Speicherkarte fast voll', disk_low: 'Speicherkarte wird voll', disk_ok: 'Speicherplatz wieder ok', pass_aborted: 'Überflug abgebrochen', scan_skipped_disk_full: 'Scan ausgelassen (Speicher voll)', housekeeping_failed: 'Haushalt fehlgeschlagen',
    satellite_failed: 'Satelliten: Fehler', satellite_warning: 'Satelliten: Hinweis', pass_start: 'Überflug: Aufnahme läuft',
    pass_done: 'Überflug fertig', pass_failed: 'Überflug fehlgeschlagen', pass_eval_failed: 'Überflug: Auswertung fehlgeschlagen',
    pass_recording_problem: 'Überflug: Aufnahme gestört', loop_exception: 'Scheduler: Fehler in der Schleife',
    channel_watch_failed: 'Kanalbeobachtung fehlgeschlagen', voice_watch_failed: 'Sprachbeobachtung fehlgeschlagen',
    live_start: 'Live-Empfang gestartet', login: 'Anmeldung', login_failed: 'Anmeldung fehlgeschlagen', login_blocked: 'Anmeldung gesperrt', password_set: 'Passwort gesetzt', auth_disabled: 'Zugangsschutz ausgeschaltet', run_summary: 'Scan-Zusammenfassung', phase_start: 'Auswertung', decode_done: 'Dekodierung fertig', live_stop: 'Live-Empfang beendet', notify_sent: 'Mail verschickt', notify_failed: 'Mail fehlgeschlagen',
    lora_start_new: 'openHop: startet jetzt mit weniger Schreiben auf die Karte', lora_start_old: 'openHop: neues Startskript lief nicht, alter Start gilt weiter',
    // 1.8.286: standen bisher mit ihrem Kurznamen im Protokoll
    eibi_readme_failed: 'EiBi: Erklärungen nicht geholt', eibi_updated: 'EiBi: Sendeplan geholt', auto_cleanup_failed: 'Automatisches Aufräumen fehlgeschlagen', pass_interrupted: 'Überflug unterbrochen', mdns_alias: 'Name im Heimnetz angemeldet', mdns_alias_failed: 'Name im Heimnetz nicht angemeldet', pskreporter_offline: 'PSK Reporter nicht erreichbar', pskreporter_resumed: 'PSK Reporter wieder erreichbar', run_yielded: 'Scan für einen Überflug beendet', scan_yielded_for_pass: 'Scan macht einem Überflug Platz', step_failed: 'Auswertungsschritt fehlgeschlagen', repo_url_changed: 'Update-Adresse geändert', repo_url_kept: 'Update-Adresse nicht geändert', usb_remounted: 'USB-Stick neu eingehängt', usb_gone_unmounted: 'USB-Stick abgezogen', usb_mounted: 'USB-Stick eingehängt', nas_mounted: 'Netzwerkfreigabe eingehängt', wifi_scan: 'WLAN: Netze gesucht', station_renamed: 'Stationsname geändert', wsjtx_udp_failed: 'WSJT-X-Ausgabe: Ziel nicht erreichbar', wsjtx_udp_resumed: 'WSJT-X-Ausgabe: Ziel wieder erreichbar', sysupgrade_error: 'Systemupdates fehlgeschlagen',
  };
  const KEY_TEXT = { dist: 'Entfernung', title: 'Überschrift', path_reset: 'alten Weg vergessen', regions: 'Regionen', grade: 'Stufe jetzt (0 normal bis 3 stark)', gradient: 'Gefälle N/km', best: 'höchste Stufe 48 h', times: 'wie oft', packets: 'Pakete', saved: 'gespeichert', nodes: 'Nodes', later: 'danach dran', per_round: 'Bänder je Runde', rx_path: 'Weg im Stick (direct = Direktabtastung, tuner = mit Verstärkung)', tunes: 'Abstimmungen', foreign: 'fremde Signale', best: 'am ähnlichsten', cw: 'CW-Kennung (Ähnlichkeit, ✓ = erkannt)', tx: 'Senden erlaubt', rx: 'Live über das Funkgerät', beacon_use: 'Bakenrunde darf es nutzen', peak_db: 'Spitze (dBFS)', level_error: 'Soundkarte', conj: 'I/Q getauscht', ppm: 'Frequenzkorrektur (ppm)', baud: 'Geschwindigkeit (Bd)', code: 'Meldung', chars: 'Zeichen', all: 'alle', changed: 'geändert', loc_prec: 'Locator auf der Webseite (Stellen)', kb: 'KB', found: 'gefunden', added: 'eingetragen', full: 'kein Platz mehr', dup: 'schon da', errors: 'nicht verstanden', beacons: 'Baken aus dem Pool', skipped: 'ausgelassen', stopped: 'abgebrochen', ncdxf: 'NCDXF-Baken', radius_km: 'Umkreis (km)', heard: 'gehört', slots: 'Messungen', interval_h: 'Abstand in Stunden', month: 'Monat', months: 'Monate', enabled: 'eingeschaltet', identity: 'Identität', usb: 'USB-Node', key_state: 'Schlüssel', private: 'davon privat', contacts: 'Kontakte', failed: 'nicht angenommen', usb_error: 'USB-Node meldet', resume: 'fortgesetzt', hat: 'über den HAT', step: 'Schritt', guest: 'Gast-Passwort gesetzt', read_only: 'nur lesen ohne Passwort', login: 'Bot angemeldet als', repeater: 'Repeater', role: 'Rolle', cs: 'Chip-Auswahl', gpio_chip: 'GPIO-Baustein', sync_ce0: 'Antwort über CE0', sync_gpio21: 'Antwort über GPIO21', lora: 'openHop', ok: 'geklappt', node: 'Gerät', resets: 'USB-Resets', attempt: 'Versuch', changes: 'Änderungen', chip: 'Chip', spi_error: 'SPI-Fehler', fix: 'GPS-Fix', sats: 'Satelliten', line_ms: 'Zeilentakt (ms)', cqs: 'CQ-Rufe', qsos: 'QSOs', fsk: 'FSK-ID', base_db: 'ruhiger Pegel (dB)', level_db: 'Pegel (dB)', sstv: 'SSTV erkannt', repeat: 'Wiederholung', repeats: 'Wiederholungen', cq_gap: 'CQ-Pause (s)', watchdog: 'Watchdog (min)', confirm_s: 'Bestätigen binnen (s)', auto: 'Automatik', tx_db: 'Sendepegel (dB)', rx_pct: 'Empfangspegel (%)', by: 'gefunden von', n_on: 'davon an', score: 'Sicherheit', event_title: 'Termin', images: 'Bilder', minutes: 'Minuten', park_min: 'Lauerzeit (min)', dwell_s: 'Hörzeit (s)', complete: 'vollständig', why: 'Grund', events: 'Termine', push: 'Push', call: 'Rufzeichen', rsv: 'RSV', image: 'Bild', secs: 'Dauer (s)', max_w: 'Leistung (W)', ptt_off: 'Sendetaste los', tx_mode: 'Betriebsart beim Senden', model: 'Funkgerät', running: 'lief', kb: 'Größe (KB)', ask: 'Rückfrage', mb: 'Größe (MB)', clip_pct: 'am Anschlag (%)', direct: 'Direktabtastung', cmd: 'Befehl', sender: 'Absender', via: 'Antwort über', skew_min: 'Abweichung (min)', names: 'Nodes', way: 'Weg', n: 'Anzahl', host: 'Name im Browser', path: 'Pfad', from_mhz: 'von (MHz)', to_mhz: 'auf (MHz)', sysload: 'Systemlast (1 min, Prozesse)', attempts: 'Versuche', retry_s: 'nächster Versuch in s', files: 'Dateien', took_s: 'Dauer s', calls: 'Stationen', farthest_km: 'weiteste (km)', width_hz: 'Breite (Hz)', raster_hz: 'Trägerabstand (Hz)', snr_db: 'Abstand zum Rauschen (dB)', mode: 'Betriebsart', kind: 'Art', port: 'Anschluss', rss_mb: 'im RAM (MB)', swap_mb: 'ausgelagert (MB)', from_mb: 'vorher zusammen (MB)', schedule: 'Zeitplan', name: 'Name', bands: 'Bänder', until: 'bis', run_id: 'Lauf', peaks: 'Treffer', rejected: 'verworfen', duration_s: 'Dauer s', band: 'Band', sat: 'Satellit', error: 'Fehler',
    reason: 'Grund', hits: 'Treffer', channels: 'Kanäle', max_el: 'max. Höhe°', freq_hz: 'Frequenz', rf_hz: 'Frequenz', device: 'Gerät',
    problem: 'Problem', interval_min: 'Intervall min', rule: 'Regel', detail: 'Was', coverage: 'abgehört (MHz)', windows: 'Fenstermitten (MHz)', segments: 'Segmente', channels_n: 'Kanäle', digital: 'Digital (MHz)', freq_mhz: 'Frequenzen (MHz)', seconds_band: 'Dauer s', seconds: 'Sekunden', stack: 'Stelle', target: 'für', old: 'vorher', new: 'jetzt', where: 'Stand', silent_min: 'still seit min', tune_hz: 'Mitte', until: 'bis', per_channel: 'je Kanal', plan: 'Plan' };
  function fmtVal(k, v) {
    if (v == null) return '';
    if ((k.endsWith('_hz') || k === 'rf_hz') && typeof v === 'number') return (v / 1e6).toFixed(4) + ' MHz';
    if (Array.isArray(v)) return v.join(', ');
    if (typeof v === 'object') return Object.entries(v).map(([a, b]) => `${a}: ${typeof b === 'object' ? JSON.stringify(b) : b}`).join(', ');
    return String(v);
  }
  // gespeichert wird der deutsche Text – Meldungen auf Englisch übersetzen, Namen und Rufzeichen nicht (1.8.279)
  const LOG_TR = ['error', 'reason', 'problem', 'why', 'hint', 'old', 'new'];
  const logVal = (k, v) => EN && LOG_TR.includes(k) ? I18N.t(fmtVal(k, v)) : fmtVal(k, v);
  const logPage = { offset: 0 };
  // „pro Seite“ im Ansicht-Profil merken (log.per), wie bei Treffern und Stationen (1.8.49)
  { const v = localStorage.getItem('log.per'); if (['5', '10', '25', '50', '100', '250', '500'].includes(v)) $('logPerPage').value = v; }
  $('logPerPage').addEventListener('change', e => localStorage.setItem('log.per', e.target.value));
  async function loadLogs() {
    try {
      const per = Number($('logPerPage').value);
      const sum = await api('/api/logs/summary?hours=24');
      $('logSummary').innerHTML = ['ERROR', 'WARN', 'INFO', 'DEBUG'].map(l => `<span class="lvl ${l}">${l} ${sum.by_level[l] || 0}</span>`).join('') + `<span class="lvl">24 h · ${sum.total} Einträge</span>`;
      const qs = new URLSearchParams({ level: $('logLevel').value, component: $('logComponent').value, q: $('logQuery').value, limit: per, offset: logPage.offset });
      const d = await api('/api/logs?' + qs);
      // gleiche, direkt aufeinanderfolgende Meldungen zusammenfassen (z. B. 36× derselbe Fehler)
      const rows = [];
      for (const r of d.entries) {
        const sig = r.level + r.component + r.event + JSON.stringify(r.data || {});
        const last = rows[rows.length - 1];
        if ($('logGroup').checked && last && last.sig === sig) { last.n++; last.first = r.ts; continue; }
        rows.push({ r, sig, n: 1, first: r.ts });
      }
      $('logList').innerHTML = rows.map(({ r, n, first }) => {
        const data = r.data || {};
        const mainKeys = r.event === 'band_scanned' ? ['band', 'coverage', 'hits'] : r.event === 'pass_start' ? ['sat', 'freq_mhz'] : r.event === 'watch_hit' ? ['rule', 'detail'] : ['error', 'reason', 'problem', 'sat', 'band', 'hits', 'peaks'];
        const evName = EVENT_TEXT[`${r.component}.${r.event}`] || EVENT_TEXT[r.event] || r.event;
        const main = mainKeys.filter(k => data[k] != null).map(k => `${KEY_TEXT[k] || k}: ${esc(logVal(k, data[k]))}`).join(' · ');
        const all = Object.entries(data).map(([k, v]) => `<tr><td>${esc(KEY_TEXT[k] || k)}</td><td class="mono">${esc(logVal(k, v))}</td></tr>`).join('');
        // Uhrzeit; ältere Tage mit Datum darunter (passt in die schmale Spalte)
        const full = tfmt(r.ts, { sec: true, label: false }).replace(/^(heute|today) /, '');
        const mt = full.match(/^(.*\S)\s+(\d\d:\d\d:\d\d)$/);
        const when = mt ? `${mt[2]}<br><small class="muted">${esc(mt[1].replace(/^\S+\s+/, ''))}</small>` : full;
        const span = n > 1 ? `<span class="rep">${n}× seit ${tfmt(first, { sec: true, label: false }).replace(/^(heute|today) /, '')}</span>` : '';
        return `<li class="${r.level}"><span>${when}</span><span class="lv">${r.level}</span><span>${esc(r.component)}</span><div class="lmain"><details><summary><b>${esc(evName)}</b> ${span} <span class="d">${main}</span></summary>
          <table class="table log-detail"><tr><td>Ereignis</td><td class="mono">${esc(r.event)}</td></tr>${all}<tr><td>Zeit</td><td class="mono">${esc(tfmt(r.ts, { date: true, year: true, sec: true }))} · ${esc(r.ts)}</td></tr></table></details></div></li>`;
      }).join('') || '<li>keine Einträge</li>';
      $('logPos').textContent = d.entries.length ? `Einträge ${logPage.offset + 1}–${logPage.offset + d.entries.length}` : '';
      $('logPrev').disabled = logPage.offset === 0; $('logNext').disabled = !d.has_more;
    } catch (e) { }
  }
  $('logPrev').addEventListener('click', () => { logPage.offset = Math.max(0, logPage.offset - Number($('logPerPage').value)); loadLogs(); });
  $('logNext').addEventListener('click', () => { logPage.offset += Number($('logPerPage').value); loadLogs(); });
  ['logPerPage', 'logGroup'].forEach(id => $(id).addEventListener('change', () => { logPage.offset = 0; loadLogs(); }));
  $('logReload').addEventListener('click', loadLogs);
  ['logLevel', 'logComponent'].forEach(id => $(id).addEventListener('change', () => { logPage.offset = 0; loadLogs(); }));
  $('logQuery').addEventListener('input', () => { clearTimeout(hitsTimer); hitsTimer = setTimeout(() => { logPage.offset = 0; loadLogs(); }, 300); });


  // ---------- Benachrichtigungen ----------
  function fillNotify() {
    const n = settings?.notify || {}; const f = $('notifyForm');
    for (const el of f.elements) { if (!el.name) continue; if (el.type === 'checkbox') el.checked = !!n[el.name]; else if (n[el.name] !== undefined) el.value = n[el.name]; }
    const nr = n.notices || {}, lv = nr.levels || ['error', 'warn'], ar = nr.areas || ['hardware', 'storage', 'system', 'software', 'satellite', 'scan'], ev = nr.events || {};
    f.querySelectorAll('[data-nl]').forEach(el => el.checked = lv.includes(el.dataset.nl));
    f.querySelectorAll('[data-na]').forEach(el => el.checked = ar.includes(el.dataset.na));
    f.querySelectorAll('[data-ne]').forEach(el => el.checked = ev[el.dataset.ne] !== false);
    f.querySelector('[data-nd]').value = nr.digest_min || 0;
    const ls = n.log_send || {};
    f.querySelectorAll('[data-ll]').forEach(el => el.checked = (ls.levels || ['ERROR', 'WARN']).includes(el.dataset.ll));
    f.querySelector('[data-ld]').checked = !!ls.daily; f.querySelector('[data-lh]').value = ls.hour ?? 7;
    pushFields();
  }
  function pushFields() {
    const t = $('pushType').value;
    document.querySelectorAll('.push-ntfy').forEach(e => e.hidden = t !== 'ntfy');
    document.querySelectorAll('.push-tg').forEach(e => e.hidden = t !== 'telegram');
    $('pushTest').hidden = !t;
  }
  $('pushType').addEventListener('change', pushFields);
  $('tgFind').addEventListener('click', async () => {
    const tok = document.querySelector('[name=tg_token]').value.trim();
    note($('notifyNote'), 'frage Telegram …');
    try {
      const d = await post('/api/telegram-chats', { token: tok });
      if (!d.chats.length) { note($('notifyNote'), 'Noch keine Nachricht an den Bot gefunden – schreib deinem Bot in Telegram etwas (z. B. „hallo“) und drück dann noch einmal auf „Chat-ID ermitteln“.', true); return; }
      const c = d.chats.find(x => x.type === 'private') || d.chats[0];
      $('tgChat').value = c.id;
      note($('notifyNote'), `✓ Chat-ID ${c.id}${c.name ? ' (' + c.name + ')' : ''} eingetragen und gespeichert – jetzt „Test-Push senden“.`);
      $('notifyForm').requestSubmit();
    } catch (err) { note($('notifyNote'), 'Fehler: ' + err.message, true); }
  });
  $('pushTest').addEventListener('click', async () => { note($('notifyNote'), 'sende …'); try { await post('/api/push-test'); note($('notifyNote'), '✓ Test-Push verschickt – kommt er an?'); } catch (err) { note($('notifyNote'), 'Fehler: ' + err.message + ' (vorher speichern)', true); } });
  $('notifyForm').addEventListener('submit', async e => {
    e.preventDefault(); const f = $('notifyForm'); const n = {};
    for (const el of f.elements) { if (!el.name) continue; n[el.name] = el.type === 'checkbox' ? el.checked : el.value; }
    const pick = sel => [...f.querySelectorAll(sel)].filter(el => el.checked);
    n.notices = { levels: pick('[data-nl]').map(el => el.dataset.nl), areas: pick('[data-na]').map(el => el.dataset.na),
                  events: Object.fromEntries([...f.querySelectorAll('[data-ne]')].map(el => [el.dataset.ne, el.checked])),
                  digest_min: Number(f.querySelector('[data-nd]').value || 0) };
    n.log_send = { levels: pick('[data-ll]').map(el => el.dataset.ll), daily: f.querySelector('[data-ld]').checked, hour: Number(f.querySelector('[data-lh]').value || 7) };
    try { const d = await post('/api/settings', { notify: n }); settings.notify = d.settings.notify; if (!f.contains(document.activeElement) || e.submitter) fillNotify(); note($('notifyNote'), '✓ gespeichert'); } catch (err) { note($('notifyNote'), 'Fehler: ' + err.message, true); }
  });
  autoSave($('notifyForm'), () => $('notifyForm').requestSubmit());
  $('logSendNow').addEventListener('click', async () => {
    const levels = [...$('notifyForm').querySelectorAll('[data-ll]')].filter(el => el.checked).map(el => el.dataset.ll);
    note($('notifyNote'), 'sende Protokoll …');
    try { const d = await post('/api/notify/send-log', { levels, hours: 24 }); note($('notifyNote'), `✓ Protokoll verschickt (${d.lines} Einträge)`); }
    catch (err) { note($('notifyNote'), 'Fehler: ' + err.message + ' (vorher speichern)', true); }
  });
  // ---------- Hinweise (System → Hinweise, Zähler oben) ----------
  const NOTICE_ICON = { error: '⛔', warn: '⚠', info: 'ℹ' };
  let noticeData = null;
  function renderNotices() {
    const d = noticeData; if (!d) return;
    const pill = $('noticePill');
    pill.hidden = !d.open; $('noticeCount').textContent = d.open;
    pill.classList.toggle('bad', d.worst === 0);
    const showOld = $('noticeShowOld').checked;
    // quittierte Hinweise verschwinden (Haken „behobene und quittierte zeigen“ holt sie zurück); kommt der Fehler
    // neu, erscheinen sie wieder
    const items = d.items.filter(r => showOld || (r.active && !r.acked));
    const tm = x => tfmt(x, { date: true });
    $('noticeSummary').textContent = d.open ? `${d.open} offen` : 'alles in Ordnung';
    $('panel-notices').hidden = !d.open && !showOld;     // nur, wenn eine Meldung da ist (1.8.38)
    $('panel-notices').classList.toggle('attn', d.worst === 0);
    const ackable = d.items.filter(r => r.active && !r.acked).length;   // nichts offen: Knopf ausgegraut
    $('noticeAckAll').disabled = !ackable;
    $('noticeAckAll').title = ackable ? '' : 'Nichts zu quittieren';
    const en = I18N.lang === 'en';
    $('noticeList').innerHTML = items.length ? items.map(r => { const T = en && r.en ? r.en : r; return `<div class="notice ${r.level}${r.active ? '' : ' done'}${r.acked ? ' acked' : ''}">
      <div class="notice-head"><span>${NOTICE_ICON[r.level] || ''}</span><b class="${en && r.en ? 'no-i18n' : ''}">${esc(T.title)}</b>
        <small class="muted">${esc((d.areas || {})[r.area] || r.area)} · ${r.kind === 'event' ? tm(r.first) : (EN ? 'since ' : 'seit ') + tm(r.first)}${r.count > 1 ? ` · ${r.count}×` : ''}${r.active ? '' : (EN ? ' · resolved ' : ' · behoben ') + tm(r.resolved || r.last)}</small>
        ${r.active && !r.acked ? `<button type="button" class="btn btn-small" data-ack="${esc(r.id)}">Quittieren</button>` : ''}</div>
      ${T.detail ? `<div class="notice-detail${en && r.en ? ' no-i18n' : ''}">${esc(T.detail)}</div>` : ''}
      ${T.fix ? `<div class="notice-fix${en && r.en ? ' no-i18n' : ''}">→ ${esc(T.fix)}</div>` : ''}
      ${r.cmd ? `<div class="notice-cmd"><code>${esc(r.cmd)}</code> <button type="button" class="btn btn-small" data-copy="${esc(r.cmd)}">Kopieren</button></div>` : ''}
    </div>`; }).join('') : '<div class="muted">Keine Hinweise – alles in Ordnung.</div>';
  }
  async function loadNotices() { try { noticeData = await api('/api/notices'); renderNotices(); } catch (e) { /* nächste Runde */ } }
  $('noticeList').addEventListener('click', async e => {
    const a = e.target.closest('[data-ack]'), c = e.target.closest('[data-copy]');
    if (a) { try { await post('/api/notices/ack', { id: a.dataset.ack }); loadNotices(); } catch (err) { toast(err.message); } }
    if (c) { toast(await copyText(c.dataset.copy) ? 'kopiert' : 'Kopieren nicht möglich – Befehl markieren und kopieren'); }
  });
  $('noticeAckAll').addEventListener('click', async () => { try { await post('/api/notices/ack', {}); loadNotices(); } catch (err) { toast(err.message); } });
  $('noticeShowOld').addEventListener('change', renderNotices);
  $('noticePill').addEventListener('click', () => { showView('system'); setTimeout(() => scrollToPanel($('panel-notices')), 100); });
  loadNotices(); setInterval(() => { if (document.visibilityState !== 'hidden') loadNotices(); }, 30000);
  $('notifyTest').addEventListener('click', async () => { note($('notifyNote'), 'sende …'); try { await post('/api/notify-test'); note($('notifyNote'), '✓ Testmail verschickt'); } catch (err) { note($('notifyNote'), 'Fehler: ' + err.message, true); } });

  // ---------- Bereiche (Tabs) ----------
  function fillStationBands() {
    const sel = $('stBand'); if (sel.options.length > 1) return;
    // nur Bänder, in denen Rufzeichen vorkommen können (FT8/FT4, APRS, CW, RTTY, Digital; Satelliten wegen
    // ISS-APRS) – Rundfunk, PMR446, ISM usw. haben keine; die UKW-Sender stehen weiter unten
    const CALL_MODES = ['ft8', 'ft4', 'aprs', 'cw', 'rtty', 'digital'];
    (bandplan || []).filter(b => b.name === 'Satelliten' || (b.legal === 'amateur' && (b.segments || []).some(sg => CALL_MODES.includes(sg.mode))))
      .forEach(b => { const o = document.createElement('option'); o.value = b.name; o.textContent = b.name; sel.appendChild(o); });
  }
  // ---------- Handy: Sprungleiste zu den Karten des Reiters und „nach oben“ ----------
  function buildJump(view) {
    if (!view) return;
    const old = view.querySelector(':scope > .jump-bar'); if (old) old.remove();
    // in der Reihenfolge, in der die Karten auf dem Bildschirm stehen (auf dem Handy ordnet CSS sie um)
    const panels = [...view.querySelectorAll('.panel')].filter(p => !p.hidden && p.offsetParent !== null && p.querySelector('h2'))
      .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
    if (panels.length < 3) return;                          // bei wenigen Karten lohnt sich keine Leiste
    const nav = document.createElement('nav'); nav.className = 'jump-bar'; nav.setAttribute('aria-label', EN ? 'Jump to' : 'Springen zu');
    panels.forEach((p, i) => {
      if (!p.id) p.id = `p-${view.dataset.view}-${i}`;
      const h = p.querySelector('h2').cloneNode(true); h.querySelectorAll('small, button, .muted').forEach(x => x.remove());
      const label = h.textContent.replace(/\s+/g, ' ').replace(/[·–:-]\s*$/, '').trim();
      if (!label) return;
      const b = document.createElement('button'); b.type = 'button'; b.className = 'jump-chip'; b.textContent = label; b.dataset.target = p.id;
      b.addEventListener('click', () => {
        if (p.tagName === 'DETAILS') p.open = true;
        p.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      nav.appendChild(b);
    });
    view.prepend(nav);
  }
  function jumpCurrent() { buildJump(document.querySelector('section.view:not([hidden])')); }
  document.addEventListener('layoutchange', () => jumpCurrent());          // Karte verschoben/eingeklappt (layout.js)
  // Ansicht-Profil (web/prefs.js): automatisch / PC / Handy, vom anderen übernehmen, zurücksetzen
  if (window.HSPPrefs) {
    const PN = p => p === 'handy' ? (EN ? 'Phone' : 'Handy') : 'PC';
    const other = HSPPrefs.profile === 'pc' ? 'handy' : 'pc';
    $('uiProfile').value = HSPPrefs.choice;
    $('uiProfile').options[0].textContent = (EN ? 'automatic – now: ' : 'automatisch – jetzt: ') + PN(HSPPrefs.auto);
    $('uiProfileCopy').textContent = (EN ? 'Take over from ' : 'Von ') + PN(other) + (EN ? '' : ' übernehmen');
    $('uiProfileBox').querySelector('span').textContent = (EN ? 'View profile: ' : 'Ansicht-Profil: ') + PN(HSPPrefs.profile);
    $('uiProfile').addEventListener('change', e => HSPPrefs.choose(e.target.value));
    $('uiProfileCopy').addEventListener('click', () => {
      if (confirm(EN ? `Replace the settings of profile ${PN(HSPPrefs.profile)} with those of ${PN(other)}?` : `Einstellungen des Profils ${PN(HSPPrefs.profile)} durch die von ${PN(other)} ersetzen?`)) HSPPrefs.copyFrom(other);
    });
    $('uiProfileReset').addEventListener('click', () => {
      if (confirm(EN ? `Reset profile ${PN(HSPPrefs.profile)} (layout, design, filters, Live volume)? The language stays.` : `Profil ${PN(HSPPrefs.profile)} zurücksetzen (Anordnung, Design, Filter, Live-Lautstärke)? Die Sprache bleibt.`)) HSPPrefs.reset();
    });
  } else $('uiProfileBox').hidden = true;
  $('layoutReset').addEventListener('click', () => {
    if (!window.HSPLayout) return;
    if (confirm(EN ? 'Restore the original order of all cards in this view profile?' : 'Ursprüngliche Anordnung aller Karten in diesem Ansicht-Profil wiederherstellen?')) HSPLayout.reset();
  });
  const topBtn = document.createElement('button');
  topBtn.type = 'button'; topBtn.className = 'to-top'; topBtn.textContent = '↑'; topBtn.title = EN ? 'to the top' : 'nach oben'; topBtn.hidden = true;
  topBtn.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
  document.body.appendChild(topBtn);
  let jumpT = null;
  window.addEventListener('scroll', () => {
    topBtn.hidden = window.scrollY < 700;
    clearTimeout(jumpT); jumpT = setTimeout(() => {          // die Karte, in der man gerade ist, in der Leiste markieren
      const bar = document.querySelector('section.view:not([hidden]) > .jump-bar'); if (!bar || !bar.offsetParent) return;
      const lim = bar.getBoundingClientRect().bottom + 20;
      let cur = null, best = -Infinity;                     // die Karte, deren Anfang zuletzt oben vorbeigezogen ist
      bar.querySelectorAll('.jump-chip').forEach(c => { const p = document.getElementById(c.dataset.target); const t = p ? p.getBoundingClientRect().top : Infinity; if (t <= lim && t > best) { best = t; cur = c; } });
      bar.querySelectorAll('.jump-chip').forEach(c => c.classList.toggle('on', c === cur));
      if (cur) bar.scrollTo({ left: cur.offsetLeft - bar.clientWidth / 2 + cur.clientWidth / 2, behavior: 'smooth' });
    }, 120);
  }, { passive: true });
  // Höhen der Leisten (1.8.221: auch Hauptreiter und Unterreiter, für Tablet und PC) – neu gemessen, sobald sich eine
  // Leiste ändert (z. B. erscheint die Dauerwache-Anzeige und der Kopf wird zweizeilig), nicht nur bei neuer Fenstergröße
  const setTopbarH = () => {
    const H = sel => { const e = document.querySelector(sel); return e && !e.hidden ? e.offsetHeight : 0; }, r = document.documentElement.style;
    r.setProperty('--topbar-h', (H('.topbar') || 56) + 'px');
    r.setProperty('--tabsmain-h', H('.tabs-main') + 'px');
    r.setProperty('--subbar-h', H('#subTabs') + 'px');
  };
  setTopbarH(); window.addEventListener('resize', setTopbarH);
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(() => setTopbarH());
    ['.topbar', '.tabs-main', '#subTabs'].forEach(sel => { const e = document.querySelector(sel); if (e) ro.observe(e); });
  }
  // Handy (1.8.208): Unterreiter kleben unter der Kopfleiste und blenden sich beim Runterscrollen aus, beim Hochwischen
  // (und ganz oben) wieder ein. Erst nach 24 px in einer Richtung, damit sie beim schnellen Wischen nicht zappeln.
  const subBar = $('subTabs'), phoneQ = matchMedia('(max-width: 640px)');
  let subY = window.scrollY, subAcc = 0, subHidden = false;
  const subH = () => (!subBar.hidden && phoneQ.matches) ? subBar.offsetHeight : 0;
  function subSet(hide) {
    const h = subH();
    subHidden = !!hide && h > 0;
    subBar.classList.toggle('sub-hide', subHidden);
    document.documentElement.style.setProperty('--subtabs-h', h + 'px');
    document.documentElement.style.setProperty('--sub-h', (subHidden ? 0 : h) + 'px');
  }
  window.addEventListener('scroll', () => {
    const y = Math.max(0, window.scrollY), d = y - subY; subY = y;
    if (!phoneQ.matches || subBar.hidden || !d) return;
    if (y < 8) { subAcc = 0; if (subHidden) subSet(false); return; }
    subAcc = (Math.sign(d) === Math.sign(subAcc) ? subAcc : 0) + d;
    if (subAcc > 24 && !subHidden && y > subBar.offsetHeight + 60) subSet(true);
    else if (subAcc < -24 && subHidden) subSet(false);
  }, { passive: true });
  window.addEventListener('resize', () => subSet(subHidden));
  if (phoneQ.addEventListener) phoneQ.addEventListener('change', () => subSet(false));
  setTimeout(jumpCurrent, 1500);                             // nach dem ersten Laden (Karten und Übersetzung stehen)

  // Reiter nach Aufgaben mit Unterreitern (1.8.81): die bisherigen Ansichten bleiben die Behälter der Karten,
  // ein Unterreiter blendet die Karten seiner Gruppe ein (data-sub an der Karte). Wahl je Reiter im Ansicht-Profil.
  // ---------- Übersicht (Startreiter, 1.8.82) ----------
  // Das Wichtigste auf einen Blick; jede Kachel führt zu ihrem Bereich. Daten aus /api/overview (auf dem Pi 15 s
  // zwischengespeichert) – geholt nur, solange die Übersicht offen und die Seite sichtbar ist.
  let ovTimer = 0;
  const ovRel = t => { const m = Math.round((t - Date.now() / 1000) / 60); return m <= 0 ? (EN ? 'now' : 'jetzt') : m < 60 ? `in ${m} min` : `in ${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')} h`; };
  function ovStatus() {
    if (curView !== 'overview') return;
    const pill = $('statusPill');
    $('ovState').textContent = $('statusPillText').textContent;
    $('ovState').className = 'ov-big ' + ((pill.className.match(/\b(running|error|live|done|idle)\b/) || [''])[0]);
    $('ovNext').textContent = $('nextRun').textContent;
  }
  async function loadOverview() {
    clearTimeout(ovTimer);
    if (curView !== 'overview') return;
    if (!document.hidden) {
      loadOvSys();                        // Pi-Werte parallel, nicht erst nach der Übersicht (1.8.119)
      let d; try { d = await api('/api/overview'); } catch (e) { d = null; }
      if (d && curView === 'overview') { renderOverview(d); $('ovGrid').classList.remove('ov-loading'); }
      if (!ovTabInit) { ovTabInit = true; ovTabSet(ovTab); } else if (ovTab === 'dec' && !ovDecTimer) ovDecLoad();
    }
    ovStatus();
    ovTimer = setTimeout(loadOverview, 30000);
  }
  function renderOverview(d) {
    // nächste Überflüge (1.8.95): die nächsten 3 aller Amateurfunk-Satelliten – gewählte (werden aufgenommen) farbig
    const now = Date.now() / 1000, sat = d.sat, ps = (sat && sat.next) || [];
    const hm = t => tfmt(new Date(t * 1000).toISOString(), { date: false });
    // wie die Überflugliste unter Empfang → Satelliten (1.8.131): Name und Frequenz · Zeit und „in …“ · Höhe, Richtung,
    // Entfernung · Aufnahme
    const DSn = v => Number(v).toFixed(3).replace('.', DS);
    $('ovPassList').innerHTML = ps.length ? ps.map(n => {
      const live = n.aos <= now, rec = n.planned && !sat.preview;
      const when = live ? (rec ? (EN ? 'recording now' : 'wird gerade aufgenommen') : (EN ? 'in the sky now' : 'gerade am Himmel')) : ovRel(n.aos);
      return `<div class="ov-pass${live ? ' ov-pass-now' : ''}${n.planned ? ' ov-pass-sel' : ''}">`
        + `<div class="ovp-sat"><b class="no-i18n">${esc(n.name)}</b><small class="no-i18n">${(n.mhz || []).map(DSn).join(' + ')}${(n.mhz || []).length ? ' MHz' : ''}</small></div>`
        + `<div class="ovp-time"><span>${esc(tfmt(new Date(n.aos * 1000).toISOString(), { date: 'auto', label: false }))}–${esc(hm(n.los))}</span><small class="${live ? 'teal' : ''}">${esc(when)}</small></div>`
        + `<div class="ovp-el"><span>${Math.round(n.max_el)}°</span><small>${n.aos_az != null ? `${n.aos_az}°→${n.los_az}°` : ''}${n.min_km ? ` · ↓ ${Number(n.min_km).toLocaleString(I18N.locale)} km` : ''}</small></div>`
        // nur noch „wird aufgenommen“ – die beiden anderen Angaben brachten nichts und kosteten Platz (1.8.160)
        + `<div class="ovp-rec">${rec ? `<span class="ok">${EN ? 'recorded' : 'wird aufgenommen'}</span>` : ''}</div></div>`;
    }).join('') + (sat.pending ? `<span class="ov-sub">${EN ? 'updating the other satellites …' : 'die übrigen Satelliten werden neu berechnet …'}</span>` : '')
      : `<span class="ov-sub">${!sat ? 'Satelliten nicht verfügbar' : sat.pending ? 'wird berechnet …' : 'kein Überflug geplant'}</span>`;
    $('ovPassNote').hidden = !(sat && sat.preview && ps.some(n => n.planned));
    // Ausbreitung (1.8.113): MUF und foF2 von afu.tools, dazu gemessen – auf welchen Kurzwellenbändern in 1 h etwas dekodiert wurde
    const pr = d.prop, num = v => Number(v).toLocaleString(I18N.locale, { maximumFractionDigits: 1 });
    const pp = [];
    if (pr && pr.muf != null) pp.push(`<span title="${EN ? 'Maximum usable frequency for paths from Germany (afu.tools' + (pr.muf_measured ? ', measured)' : ', model)') : 'Höchste brauchbare Frequenz für Verbindungen aus DL (afu.tools' + (pr.muf_measured ? ', gemessen)' : ', Modell)')}"><b>MUF</b> ${num(pr.muf)} MHz</span>`);
    if (pr && pr.fof2 != null) pp.push(`<span title="${EN ? 'Critical frequency straight up – below it NVIS works (afu.tools)' : 'Grenzfrequenz senkrecht nach oben – darunter geht NVIS (afu.tools)'}"><b>foF2</b> ${num(pr.fof2)} MHz</span>`);
    if (pr && pr.heard) pp.push(`<span title="${EN ? `Shortwave bands with decoded stations in the last hour (${pr.heard.bands.join(', ')}; ${pr.heard.calls} callsigns) – measured, depends on which bands were scanned. Not a calculated LUF.` : `Kurzwellenbänder mit dekodierten Stationen in der letzten Stunde (${pr.heard.bands.join(', ')}; ${pr.heard.calls} Rufzeichen) – gemessen, hängt davon ab, welche Bänder abgehört wurden. Keine berechnete LUF.`}"><b>${EN ? 'heard (1 h)' : 'gehört (1 h)'}</b> ${esc(pr.heard.low === pr.heard.high ? pr.heard.low : pr.heard.low + '–' + pr.heard.high)}</span>`);
    $('ovProp').innerHTML = pp.join('<span class="muted"> · </span>');
    $('ovProp').hidden = !pp.length;
    // neueste Treffer (im Feld „Jetzt“)
    const hs = d.hits || [];
    // 1.8.194: auch Live-Dekodierungen (je Band und Betriebsart eine Zeile mit Zahl der Rufzeichen) – Klick führt zu Live
    $('ovHitList').innerHTML = hs.length ? hs.map(h => `<button type="button" class="ov-row${h.live ? ' ov-row-live' : ''}" ${h.live ? 'data-ovlive="1"' : `data-hit="${h.id}"`}>`
      + `<span class="mono">${(h.rf_hz / 1e6).toFixed(3).replace('.', DS)} MHz</span><span>${esc(h.band || '')}${h.mode && h.mode !== 'unknown' ? ' · ' + esc(I18N.t((modes && modes[h.mode]) || h.mode.toUpperCase())) : ''}${h.protected ? ' ★' : ''}`
      + `${h.data ? ` <b class="ov-live-tag">Live</b> <small class="muted">${esc(dataSigText(h))}</small>`
        : h.live ? ` <b class="ov-live-tag">Live</b> <small class="muted">${h.calls} ${EN ? (h.calls === 1 ? 'callsign' : 'callsigns') : 'Rufzeichen'}</small>` : ''}</span>`
      + `<span class="muted">${esc(fmtRel(h.time))}</span></button>`).join('') : `<div class="hint">${EN ? 'No hits in the last 3 h.' : 'In den letzten 3 h keine Treffer.'}</div>`;
    // Stand der Übersicht (1.8.127): älter als 1 min = der Pi rechnet gerade nicht nach – sichtbar machen
    $('ovAge').hidden = !(d.age > 60);
    $('ovAge').textContent = d.age > 60 ? (EN ? `as of ${Math.round(d.age / 60)} min ago` : `Stand vor ${Math.round(d.age / 60)} min`) : '';
    // gehörte Stationen: links Rufzeichen mit Band, rechts MeshCore-Nodes
    const he = d.heard;
    $('ovCalls').textContent = he ? he.calls : '–';
    $('ovCallList').innerHTML = he && he.last.length ? he.last.map(c => `<div class="ov-line"><span class="no-i18n">${esc(c.call)}</span>`
      + `<span class="no-i18n">${esc((c.bands || '').split(',').filter(Boolean).join(' · '))}${c.xota ? ` · ${c.xota.prog === 'SOTA' ? '⛰' : '🏞'} ${esc(c.xota.ref)}` : ''}</span><span class="muted">${esc(fmtRel(c.last))}</span></div>`).join('')
      : '<span class="hint">In den letzten 24 h keine Rufzeichen dekodiert.</span>';
    const m = d.mesh;
    $('ovMesh').hidden = !m;
    if (m) {
      $('ovMeshMsgs').textContent = m.state === 'connected' ? m.nodes : '–';
      $('ovMeshLbl').textContent = m.state === 'connected' ? `Nodes bekannt · ${m.messages} Nachrichten in 24 h` : 'Node steckt, aber keine Verbindung';
      $('ovMeshList').innerHTML = (m.last || []).map(n => `<div class="ov-line"><span class="no-i18n">${esc(n.name || '?')}</span>`
        + `<span>${esc(n.type || '')}</span><span class="muted">${n.last_seen ? esc(fmtRel(n.last_seen)) : ''}</span></div>`).join('');
    }
    // fürs Logbuch neu (Wavelog, 1.8.88) – nur mit verbundenem Logbuch
    const lg = d.logbook;
    $('ovLog').hidden = !lg;
    if (lg) {
      $('ovLogN').textContent = lg.entities + lg.bands ? (EN ? `${lg.entities} entities · ${lg.bands} bands` : `${lg.entities} Länder · ${lg.bands} Bänder`) : '✓';
      $('ovLogN').className = 'ov-big ' + (lg.entities ? 'warn' : lg.bands ? 'teal' : 'ok');
      $('ovLogLbl').textContent = lg.entities + lg.bands ? (EN ? 'heard in 24 h, not yet in your logbook' : 'in 24 h gehört, noch nicht im Logbuch') : (EN ? 'nothing new heard in 24 h' : 'in 24 h nichts Neues gehört');
      // gleiche Zeilen wie „Gehörte Stationen“ daneben – die Kachel füllt sich genauso (1.8.144)
      $('ovLogList').innerHTML = lg.items.map(x => `<div class="ov-line"><span class="no-i18n">${esc(x.call)}</span><span>${esc(x.name)}</span>`
        + `<span class="muted">${x.new === 'entity' ? (EN ? 'new entity' : 'neues Land') : (EN ? 'new on ' : 'neu auf ') + esc(x.bands.join(', '))}</span></div>`).join('');
    }
    // Hinweise
    const nt = d.notices;
    const lv = nt && nt.active ? (nt.top.some(x => x.level === 'error') ? 'bad' : nt.top.some(x => x.level === 'warn') ? 'warn' : '') : 'ok';
    $('ovNotes').textContent = nt ? (nt.active ? nt.active : '✓') : '–';
    $('ovNotes').className = 'ov-big ' + lv;
    $('ovNotesLbl').textContent = !nt ? '' : nt.active ? (nt.open ? `offen · ${nt.open} ungelesen` : 'offen') : 'Alles in Ordnung';
    $('ovNoteList').innerHTML = nt && nt.top.length ? nt.top.map(x => `<li class="${x.level === 'error' ? 'bad' : x.level === 'warn' ? 'warn' : ''}">${esc(EN && x.en ? x.en : x.title)}</li>`).join('') : '';
  }
  $('ovGrid').addEventListener('click', e => {
    const tb = e.target.closest('[data-ovtab]');
    if (tb) { e.stopPropagation(); ovTabSet(tb.dataset.ovtab); return; }       // Reiter der Kachel: nicht weiterspringen
    const pk = e.target.closest('#ovDecList [data-peak]');
    if (pk) { filter.id = pk.dataset.peak; $('hits').innerHTML = ''; showView('hits'); loadHits(); return; }   // zum Treffer
    if (e.target.closest('[data-ovlive]')) { showView('live'); return; }
    const h = e.target.closest('[data-hit]');
    if (h) { $('stDetail').hidden = true; filter.id = h.dataset.hit; $('hits').innerHTML = ''; showView('hits'); loadHits(); return; }
    const t = e.target.closest('[data-ov]'); if (!t) return;
    const [v, s, card] = t.dataset.ov.split(':');
    if (t.dataset.wl && !$('stWlBox').hidden) { $('stWl').value = t.dataset.wl; stPage.offset = 0; }   // Logbuch-Filter mitnehmen
    showView(v, s || undefined);
    if (card) setTimeout(() => scrollToPanel($(card)), 100);
  });
  setInterval(() => { if (curView === 'overview' && !document.hidden) loadOvSys(); }, 10000);   // Pi-Werte öfter als der Rest
  $('ovGrid').addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-ov][role="button"]')) { e.preventDefault(); e.target.click(); } });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && curView === 'overview') loadOverview(); });

  // ---------- Karten laden erst, wenn sie offen sind (1.8.83) ----------
  // Eine Karte ist offen: ihr Reiter ist sichtbar, sie ist nicht eingeklappt, gehört zum gewählten Unterreiter und
  // die Seite ist im Vordergrund. Zugeklappte Karten holen nichts vom Pi; beim Aufklappen (layoutchange) oder
  // Wechsel des Unterreiters lädt die Karte nach. Karten, deren Daten erst entscheiden, ob sie überhaupt erscheinen
  // (MeshCore, WLAN, Update, Funkwetter, Kalender), laden wie bisher immer.
  const panelShown = id => { const p = $(id); if (!p || document.hidden) return false; const v = p.closest('section.view');
    return !!v && !v.hidden && !p.hidden && !p.classList.contains('sub-off'); };
  const panelOpen = id => panelShown(id) && !$(id).classList.contains('folded');
  const LAZY = [
    [['panel-now', 'panel-pi', 'panel-procs'], () => loadSysLive()], [['panel-hist'], () => loadHistory()],
    [['panel-system'], () => loadSystem()], [['panel-sticks'], () => loadSticks()], [['panel-hat'], () => loadHat(), 1], [['panel-backup'], () => loadBackup()], [['panel-xota'], () => loadXota()],
    [['panel-psk'], () => loadPsk(), 1], [['panel-services'], () => loadServices()], [['panel-sysupd'], () => loadSysupd(), 1],
    [['panel-stations-1'], () => { fillStationBands(); loadStations(); }], [['panel-stations-4'], () => loadActivity()],
    [['panel-stations-3'], () => loadFm()], [['panel-stations-2'], () => loadInterf()],
    [['panel-logbook'], () => loadLogbook()], [['panel-prop'], () => loadProp()], [['panel-awards'], () => loadAwards()], [['panel-sat'], () => loadSatPasses()], [['panel-eibi'], () => eibiList(), 1], [['panel-liveimg'], () => loadLiveImgs(), 1],
    [['panel-eibiscan'], () => loadEibiScan(), 1], [['panel-beacons', 'panel-bcnlist'], () => loadBeacons(), 1],
    [['panel-sstvimg'], () => loadSstvImgs(), 1], [['panel-sstvlog'], () => loadSstvLog(), 1],
    [['panel-ft8'], () => ft8Poll(true), 1], [['panel-sstvpool'], () => poolLoad(), 1], [['panel-sstvtrx'], () => { trxLoad(); autoLoad(); }, 1], [['panel-trxdev'], () => trxLoad(), 1]
  ];   // 1 = Kopfzeile zeigt eine Zusammenfassung: einmal je Öffnen des Reiters laden, auch zugeklappt
  let lazyDone = new Set();
  function lazyRun(again) {
    LAZY.forEach(([ids, fn, head], i) => {
      if (!again && lazyDone.has(i)) return;
      if (!ids.some(panelOpen) && !(head && !lazyDone.has(i) && ids.some(panelShown))) return;
      lazyDone.add(i);
      try { const r = fn(); if (r && r.catch) r.catch(() => {}); } catch (e) { /* nächste Runde */ }
    });
  }
  document.addEventListener('layoutchange', () => { lazyRun(); try { applySub(curView, curSub); } catch (e) { /* noch beim Start */ } });
  const NAV = {
    empfang: [{ view: 'scan', sub: 'scan', de: 'Scan', en: 'Scan' }, { view: 'live', de: 'Live', en: 'Live' },
              { view: 'scan', sub: 'ft8', de: 'FT8', en: 'FT8' },                    // FT8-Ansicht, Schritt 1: Empfang (1.8.294)
              { view: 'scan', sub: 'sstv', de: 'SSTV', en: 'SSTV' },                 // SSTV an einem Ort (1.8.251)
              { view: 'scan', sub: 'sat', de: 'Satelliten', en: 'Satellites' }, { view: 'scan', sub: 'termine', de: 'Funkwetter & Contests', en: 'Radio weather & contests' },
              { view: 'scan', sub: 'baken', de: 'Baken', en: 'Beacons' }, { view: 'mesh', de: 'MeshCore', en: 'MeshCore' }],
    gehoert: [{ view: 'hits', de: 'Treffer', en: 'Hits' }, { view: 'stations', sub: 'stationen', de: 'Stationen', en: 'Stations' },
              { view: 'stations', sub: 'logbuch', de: 'Logbuch', en: 'Logbook' },
              { view: 'stations', sub: 'rundfunk', de: 'Rundfunk & Störungen', en: 'Broadcast & interference' }],
    system: [{ view: 'system', sub: 'zustand', de: 'Zustand', en: 'State' }, { view: 'system', sub: 'geraete', de: 'Geräte & Netz', en: 'Devices & network' },
             { view: 'system', sub: 'wartung', de: 'Wartung', en: 'Maintenance' }, { view: 'logs', de: 'Protokoll', en: 'Log' }],
    settings: [{ view: 'settings', sub: 'station', de: 'Station', en: 'Station' }, { view: 'settings', sub: 'melden', de: 'Melden', en: 'Alerts' },
               { view: 'settings', sub: 'dienste', de: 'Dienste & Teilen', en: 'Services & sharing' }, { view: 'settings', sub: 'zugang', de: 'Zugang & Ansicht', en: 'Access & view' }],
    uebersicht: []
  };
  const VIEW_MAIN = { overview: 'uebersicht', scan: 'empfang', live: 'empfang', mesh: 'empfang', hits: 'gehoert', stations: 'gehoert', system: 'system', logs: 'system', settings: 'settings' };
  const tabBtn = view => document.querySelector(`.tabs-main [data-main="${VIEW_MAIN[view] || view}"]`);
  let curView = 'scan', curSub = null;
  const subMem = () => { try { return JSON.parse(localStorage.getItem('nav.sub') || '{}') || {}; } catch (e) { return {}; } };
  // letzte Unterseite je Hauptreiter (1.8.233): bleibt über das Neuladen erhalten, nur in diesem Browser – „Empfang“
  // führt nach dem Neuladen wieder dorthin, wo man zuletzt war (z. B. Live), nicht auf „Scan“
  const navLast = () => { try { return JSON.parse(localStorage.getItem('nav.main') || '{}') || {}; } catch (e) { return {}; } };
  const subsOf = view => [...new Set([...document.querySelectorAll(`section.view[data-view="${view}"] .panel[data-sub]`)].map(p => p.dataset.sub))];
  function applySub(view, sub) {
    const v = document.querySelector(`section.view[data-view="${view}"]`); if (!v) return;
    v.querySelectorAll('.panel[data-sub]').forEach(p => p.classList.toggle('sub-off', !!sub && p.dataset.sub !== sub));
    // eine Spalte ohne sichtbare Karte nimmt keinen Platz weg
    v.querySelectorAll(':scope > .two-col').forEach(tc => {
      const cols = [...tc.querySelectorAll(':scope > .col')];
      // sichtbar = im gewählten Unterreiter und nicht ausgeblendet (z. B. Funkwetter/Kalender ohne afu.tools) – 1.8.87
      const empty = cols.map(c => ![...c.querySelectorAll(':scope > .panel')].some(p => !p.classList.contains('sub-off') && !p.hidden));
      cols.forEach((c, i) => c.classList.toggle('col-empty', empty[i]));
      tc.classList.toggle('one-col', empty.some(Boolean) || tc.classList.contains('lay-full'));
      tc.classList.toggle('blk-empty', empty.every(Boolean));          // Abschnitt ohne sichtbare Karte (1.8.91)
    });
  }
  // Handy: der gewählte Unterreiter ist ganz zu sehen (1.8.282) – nur wenn sich die Leiste geändert hat, nicht beim Wischen
  let subHtml = '';
  function subInView(bar) {
    const a = bar.querySelector('.chip.on'); if (!a) return;
    const r = a.getBoundingClientRect(), b = bar.getBoundingClientRect();
    if (r.right > b.right - 12) bar.scrollLeft += r.right - b.right + 28;
    else if (r.left < b.left + 12) bar.scrollLeft -= b.left - r.left + 28;
  }
  // ohne sichtbare Karte (z. B. MeshCore ohne Node) bleibt der Unterreiter weg
  const navEmpty = s => { const ps = [...document.querySelectorAll(`section.view[data-view="${s.view}"] .panel${s.sub ? `[data-sub="${s.sub}"]` : ''}`)];
    return ps.length > 0 && ps.every(p => p.hidden); };
  // … und Einstellungen → Zugang & Ansicht sagt, welcher fehlt, warum, und führt zur passenden Einstellung (1.8.284)
  let hidHtml = '';
  function renderHiddenTabs() {
    const w = (settings && settings.wavelog) || {}, L = [];
    const add = (view, sub, ready, txt, id, btn) => {
      const m = Object.keys(NAV).find(k => NAV[k].some(e => e.view === view && (e.sub || null) === sub)), e = NAV[m].find(x => x.view === view && (x.sub || null) === sub);
      if (ready && navEmpty(e)) L.push(`<div class="hid-tab"><p><b>${esc(I18N.t(tabBtn(view).firstChild.textContent.trim()))} → ${esc(EN ? e.en : e.de)}</b><br><small class="muted">${txt}</small></p>`
        + `<button type="button" class="btn btn-small" data-gopanel="${id}">${btn}</button></div>`); };
    add('stations', 'logbuch', !!(settings && settings.wavelog), w.url && w.has_key ? (EN ? 'Wavelog is set up, but no QSOs have been fetched yet.' : 'Wavelog ist eingetragen, aber es sind noch keine QSOs geholt.')
      : (EN ? 'Needs your Wavelog: address and a read-only key.' : 'Braucht dein Wavelog: Adresse und einen Schlüssel „nur lesen“.'), 'panel-wavelog', EN ? 'To Wavelog' : 'Zu Wavelog');
    add('mesh', null, !!$('panel-mesh').dataset.known, EN ? 'Needs a MeshCore device: a node or room server on USB, or a LoRa HAT.' : 'Braucht ein MeshCore-Gerät: Node oder Room-Server am USB oder einen LoRa-HAT.', 'panel-hat', EN ? 'To the HAT' : 'Zum HAT');
    const h = L.join(''); if (h === hidHtml) return;
    hidHtml = h; $('uiHidden').innerHTML = h; $('uiHiddenBox').hidden = !h;
  }
  const goPanel = id => { const p = $(id); setJump({ view: p.closest('section.view').dataset.view, sub: p.dataset.sub || null, panel: p, el: p }); };
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-gopanel]'); if (b) goPanel(b.dataset.gopanel); });
  function renderSubTabs() {
    const main = VIEW_MAIN[curView], list = NAV[main] || [], bar = $('subTabs');
    bar.hidden = !list.length;
    setTimeout(() => { if (typeof subSet === 'function') subSet(false); }, 0);   // nach dem Zeichnen: sichtbar, Höhe neu (1.8.208)
    renderHiddenTabs();
    const html = list.map(s => {
      if (navEmpty(s)) return '';
      const on = s.view === curView && (s.sub || null) === (curSub || null);
      return `<button type="button" class="chip${on ? ' on' : ''}" data-sview="${s.view}" data-ssub="${s.sub || ''}" aria-pressed="${on}">${esc(EN ? s.en : s.de)}</button>`;
    }).join('');
    const changed = html !== subHtml; subHtml = html;
    bar.innerHTML = html;
    if (changed) setTimeout(() => subInView(bar), 0);
  }
  // Unterreiter neu zeichnen, sobald eine Karte erscheint oder verschwindet (1.8.108): MeshCore, Logbuch usw. werden
  // erst nach dem Laden ihrer Daten sichtbar – vorher tauchte ihr Unterreiter erst beim nächsten Klick auf.
  { let t = null;
    const mo = new MutationObserver(() => { clearTimeout(t); t = setTimeout(renderSubTabs, 50); });
    document.querySelectorAll('section.view .panel[data-sub]').forEach(p => mo.observe(p, { attributes: true, attributeFilter: ['hidden'] })); }
  // ---------- Einstellungen durchsuchen (1.8.84) ----------
  // Sucht in den Beschriftungen (und ihren Erklärungen) aller Einstellungen – auch der, die bei Empfang und System
  // stehen. Ein Treffer öffnet Reiter, Unterreiter und Karte, klappt sie auf und hebt die Einstellung kurz hervor.
  const SET_VIEWS = ['settings', 'scan', 'system'];
  const setNorm = t => String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ß/g, 'ss');
  function setIndex() {
    const out = [];
    SET_VIEWS.forEach(v => document.querySelectorAll(`section.view[data-view="${v}"] .panel:not([hidden])`).forEach(p => {
      const card = (p.querySelector('h2') ? p.querySelector('h2').firstChild.textContent : '').trim();
      p.querySelectorAll('label.field > span:first-child, div.field > span:first-child, label.check, h3, details > summary').forEach(el => {
        const box = el.closest('label, .field, details, h3') || el;
        // in der Karte ausgeblendet (z. B. nur mit Gerät oder je nach Auswahl): nicht anbieten – die Auswahl findet die Optionen
        for (let n = box; n && n !== p; n = n.parentElement) if (n.hidden || getComputedStyle(n).display === 'none') return;
        const tEl = el.matches('summary') ? (el.querySelector('.b-title, .z-title') || el) : el;      // Kopf: Titel ohne Symbol und Hinweis (1.8.233)
        const txt = tEl.textContent.replace(/\s+/g, ' ').trim();
        if (!txt || txt.length > 140) return;
        out.push({ el: box, txt, card, view: v, sub: p.dataset.sub || null, panel: p, name: setNorm(txt),
                   opts: setNorm([...box.querySelectorAll('option')].map(o => o.textContent).join(' ')),
                   hay: setNorm(txt + ' ' + (tEl !== el ? el.textContent : '') + ' ' + card + ' ' + (box.title || '') + ' ' + (el.title || '') + ' ' + [...box.querySelectorAll('option')].map(o => o.textContent).join(' ')) });
      });
      if (card) out.push({ el: p, txt: card, card: '', view: v, sub: p.dataset.sub || null, panel: p, name: setNorm(card), opts: '', hay: setNorm(card), isCard: true });
    }));
    return out;
  }
  let setHits = [];
  function setSearch() {
    const q = setNorm($('setSearch').value).split(/\s+/).filter(Boolean), box = $('setResults');
    if (!q.length || q.join('').length < 2) { box.hidden = true; box.innerHTML = ''; setHits = []; return; }
    const where = x => { const m = NAV[VIEW_MAIN[x.view]] || [], s = m.find(e => e.view === x.view && (e.sub || null) === x.sub);
      const main = { settings: EN ? 'Settings' : 'Einstellungen', scan: EN ? 'Reception' : 'Empfang', system: 'System' }[x.view];
      return [main, s ? (EN ? s.en : s.de) : null].filter(Boolean).join(' › '); };
    // Reihenfolge: Wort in der Beschriftung, dann in den Auswahlmöglichkeiten, dann nur in Erklärung oder Kartenname
    const rank = x => q.every(w => x.name.includes(w)) ? (x.isCard ? 4 : 3) : q.every(w => (x.name + ' ' + x.opts).includes(w)) ? 2 : 1;
    setHits = setIndex().filter(x => q.every(w => x.hay.includes(w))).map(x => (x.rank = rank(x), x))
      .sort((a, b) => b.rank - a.rank).slice(0, 15);
    box.hidden = false;
    box.innerHTML = setHits.length ? setHits.map((x, i) => `<button type="button" class="set-hit" data-sethit="${i}"><b>${esc(x.txt)}</b>`
      + `<small class="muted">${esc(where(x))}${x.card && !x.isCard ? ' › ' + esc(x.card) : ''}</small></button>`).join('')
      : `<p class="hint">${EN ? 'Nothing found – try another word.' : 'Nichts gefunden – ein anderes Wort probieren.'}</p>`;
  }
  function setJump(x) {
    const p = x.panel;
    showView(x.view, x.sub || undefined);
    if (p.classList.contains('folded')) { const f = p.querySelector('.pt-fold'); if (f) f.click(); }
    const d = x.el.closest('details'); if (d && !d.open) d.open = true;
    setTimeout(() => {
      scrollToPanel(x.el);
      x.el.classList.add('set-flash'); setTimeout(() => x.el.classList.remove('set-flash'), 2200);
      const inp = x.el.matches('label') ? x.el.querySelector('input:not([type=checkbox]), select, textarea') : null;
      if (inp && !matchMedia('(pointer: coarse)').matches) inp.focus({ preventScroll: true });
    }, 120);
  }
  $('setSearch').addEventListener('input', setSearch);
  $('setSearch').addEventListener('keydown', e => {
    if (e.key === 'Enter' && setHits.length) { e.preventDefault(); setJump(setHits[0]); }
    if (e.key === 'Escape') { $('setSearch').value = ''; setSearch(); }
  });
  $('setResults').addEventListener('click', e => { const b = e.target.closest('[data-sethit]'); if (b) setJump(setHits[Number(b.dataset.sethit)]); });

  $('subTabs').addEventListener('click', e => { const b = e.target.closest('[data-sview]'); if (b) showView(b.dataset.sview, b.dataset.ssub || null); });
  setInterval(() => {
    renderSubTabs(); applySub(curView, curSub);
    // MeshCore-Karte noch verborgen: jede Minute nachsehen, ob ein Node da ist – sonst fehlte der Unterreiter,
    // wenn die Seite auf einem anderen Weg nach „Gehört“ kam (1.8.111)
    if ($('panel-mesh').hidden && $('panel-meshsrv').hidden && Date.now() - meshLoadedAt > 60000) loadMesh();
  }, 10000);
  setTimeout(() => { if (!meshLoadedAt) loadMesh(); }, 1500);   // Karten, die erst ihre Daten ein-/ausblenden
  function showView(name, sub, fromHist) {
    if (!VIEW_MAIN[name]) name = 'overview';
    const subs = subsOf(name), mem = subMem();
    if (sub === undefined) sub = mem[name];
    if (subs.length) { if (!subs.includes(sub)) sub = subs[0]; } else sub = null;
    curView = name; curSub = sub;
    if (sub) { mem[name] = sub; localStorage.setItem('nav.sub', JSON.stringify(mem)); }
    lazyDone = new Set(); setTimeout(() => lazyRun(), 0);            // nur offene Karten (1.8.83)
    if (name === 'live') setTimeout(() => { eibiNow(true); }, 0);
    if (VIEW_MAIN[name] === 'empfang') setTimeout(() => { loadMesh(); }, 0);   // entscheidet, ob MeshCore erscheint (unter Empfang ab 1.8.137)
    document.querySelectorAll('.view').forEach(v => v.hidden = v.dataset.view !== name);
    applySub(name, sub);
    const main = VIEW_MAIN[name];
    document.querySelectorAll('.tabs-main button').forEach(b => b.classList.toggle('on', b.dataset.main === main));
    const tb = tabBtn(name); if (tb) tb.dataset.view = name;      // Reiter öffnet beim nächsten Antippen wieder hier
    { const nl = navLast(); if (nl[main] !== name) { nl[main] = name; try { localStorage.setItem('nav.main', JSON.stringify(nl)); } catch (e) { /* egal */ } } }
    renderSubTabs();
    localStorage.setItem('view', name);
    try { sessionStorage.setItem('view', name); } catch (e) { /* egal */ }
    window.scrollTo({ top: 0 });
    setTimeout(jumpCurrent, 400);
    if (name === 'overview') setTimeout(loadOverview, 0); else clearTimeout(ovTimer);
    if (name === 'logs') loadLogs();
    if (name === 'hits') loadHits();
    if (name === 'scan') setTimeout(() => { loadRadioWx(); loadTropo(); loadCalendar(); }, 0);
    if (name === 'system') setTimeout(() => { loadAntennas(); loadUpdate(); loadWifi(); }, 0);
    histPush(name, sub, fromHist);
  }
  // Zurück-Pfeil des Browsers (1.8.158): jeder Wechsel von Reiter/Unterreiter steht im Verlauf – „Zurück“ führt zur
  // vorigen Ansicht in Hesperos statt aus der Seite heraus. Ganz am Anfang liegt ein zusätzlicher Eintrag: das erste
  // „Zurück“ dort bleibt in Hesperos und sagt, dass ein weiteres die Seite verlässt.
  let histKey = null, histReady = false;
  function histPush(name, sub, fromHist) {
    const key = name + '|' + (sub || '');
    if (fromHist || key === histKey) { histKey = key; return; }
    const st = { hsp: 1, view: name, sub: sub || null };
    try {
      if (!histReady) { history.replaceState(Object.assign({ base: 1 }, st), ''); history.pushState(st, ''); histReady = true; }
      else history.pushState(st, '');
    } catch (e) { /* Verlauf nicht nutzbar – dann wie bisher */ }
    histKey = key;
  }
  window.addEventListener('popstate', e => {
    const s = e.state; if (!s || !s.hsp) return;
    if (s.base) toast(EN ? 'Press back once more to leave Hesperos DX.' : 'Noch einmal „Zurück“ verlässt Hesperos DX.', 4000);
    showView(s.view, s.sub, true);
  });
  document.querySelectorAll('.tabs-main button').forEach(b => b.addEventListener('click', e => {
    // die Zahl am Reiter „Gehört“ (neu im letzten Lauf) antippen: nur diese Treffer zeigen
    if (b.dataset.main === 'gehoert' && e.target.closest('.n:not(.board-n)') && typeof setLastFilter === 'function') { showView('hits'); setLastFilter(true); return; }
    if (b.dataset.main === VIEW_MAIN[curView]) return;
    // gemerkte Unterseite gerade ohne sichtbare Karte (z. B. MeshCore ohne Node): die erste des Reiters
    let v = b.dataset.view;
    const ps = [...document.querySelectorAll(`section.view[data-view="${v}"] .panel`)];
    if (ps.length && ps.every(p => p.hidden) && (NAV[b.dataset.main] || []).length) v = NAV[b.dataset.main][0].view;
    showView(v);
  }));
  // gemerkte Unterseiten in die Hauptreiter (nach dem Neuladen)
  { const nl = navLast(); document.querySelectorAll('.tabs-main button').forEach(b => { const v = nl[b.dataset.main]; if (v && VIEW_MAIN[v] === b.dataset.main) b.dataset.view = v; }); }
  // Start: in einem neu geöffneten Browser-Tab die Übersicht; beim Neuladen (auch nach einem Update) bleibt die Ansicht
  showView((() => { try { return sessionStorage.getItem('view'); } catch (e) { return null; } })() || 'overview');
  // Logo oben links: zurück zur Startseite (Übersicht), ohne die Seite neu zu laden
  $('brandHome').addEventListener('click', e => {
    if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;   // Mittelklick/Strg: neuer Tab wie gewohnt
    e.preventDefault(); showView('overview');
  });
  // Aufklapp-Bereiche (1.8.233) merken sich pro Browser, ob sie offen oder zu sind – auch über das Neuladen hinweg
  const detMem = () => { try { return JSON.parse(localStorage.getItem('det.open') || '{}') || {}; } catch (e) { return {}; } };
  document.querySelectorAll('details.bereich[id], details.zusatz[id]').forEach(d => {
    const m = detMem(); if (Object.prototype.hasOwnProperty.call(m, d.id)) d.open = !!m[d.id];
    d.addEventListener('toggle', () => {
      const m = detMem(); if (m[d.id] === d.open) return;
      m[d.id] = d.open; try { localStorage.setItem('det.open', JSON.stringify(m)); } catch (e) { /* egal */ }
    });
  });
  // ---------- Live-Favoriten (auf dem Pi: Einstellungen „live_favorites“) ----------
  let liveFavs = [];
  async function loadLiveFavs() { try { liveFavs = (await api('/api/live/favorites')).favorites || []; } catch (e) { return; } renderLiveFavs(); }
  async function saveLiveFavs(what) {
    try { liveFavs = (await post('/api/live/favorites', { favorites: liveFavs, what })).favorites || []; }
    catch (e) { toast(e.message); loadLiveFavs(); return; }
    renderLiveFavs();
  }
  const favIndexNow = () => { const f = lf(), m = $('liveMode').value; return liveFavs.findIndex(x => Math.abs(x.freq_hz - f) < 50 && x.mode === m); };
  function favStarUpdate() {
    const on = favIndexNow() >= 0, b = $('liveFavStar');
    b.textContent = on ? '★' : '☆'; b.classList.toggle('on', on);
    b.title = on ? (EN ? 'Favourite – tap to remove' : 'Favorit – antippen zum Entfernen') : (EN ? 'Save as favourite' : 'Als Favorit speichern');
    b.setAttribute('aria-label', b.title);
    // gewählter Favorit bleibt in der Auswahl stehen, solange man auf seiner Frequenz ist (1.8.158)
    const i = favIndexNow(); if (document.activeElement !== $('liveFav')) $('liveFav').value = i >= 0 ? String(i) : '';
  }
  function renderLiveFavs() {
    const sel = $('liveFav'), groups = new Map();
    liveFavs.forEach((x, i) => { const b = freqInfo(x.freq_hz).band || (EN ? 'other' : 'sonstige'); if (!groups.has(b)) groups.set(b, []); groups.get(b).push([x, i]); });
    sel.innerHTML = `<option value="">${liveFavs.length ? (EN ? '– choose a favourite –' : '– Favorit wählen –') : (EN ? '– no favourites yet (☆ next to the frequency) –' : '– noch keine Favoriten (☆ neben der Frequenz) –')}</option>`
      + [...groups].map(([b, l]) => `<optgroup label="${esc(b)}">${l.map(([x, i]) => `<option value="${i}">${esc(x.name)} · ${favMHz(x)} ${x.mode.toUpperCase()}</option>`).join('')}</optgroup>`).join('');
    sel.value = '';
    $('liveFavCount').textContent = liveFavs.length ? (EN ? `${liveFavs.length} ${liveFavs.length === 1 ? 'favourite' : 'favourites'}` : `${liveFavs.length} ${liveFavs.length === 1 ? 'Favorit' : 'Favoriten'}`) : '';
    if ($('liveFavList').contains(document.activeElement) && document.activeElement.tagName === 'INPUT') { favStarUpdate(); return; }   // nicht mitten im Tippen
    $('liveFavList').innerHTML = liveFavs.length ? liveFavs.map((x, i) => `<div class="fav-item"><input type="text" maxlength="60" value="${esc(x.name)}" data-favname="${i}" aria-label="${EN ? 'Name' : 'Name'}">`
      + `<small class="muted no-i18n">${favMHz(x)} MHz · ${x.mode.toUpperCase()}${x.dec && x.dec !== 'auto' ? ' · ' + esc(x.dec) : ''}</small>`
      + `<button type="button" class="btn btn-small" data-favup="${i}" ${i ? '' : 'disabled'} title="${EN ? 'Move up' : 'Nach oben'}">↑</button>`
      + `<button type="button" class="btn btn-small btn-danger" data-favdel="${i}" title="${EN ? 'Delete' : 'Löschen'}">✕</button></div>`).join('')
      : `<p class="muted">${EN ? 'No favourites yet – tune in and tap ☆ next to the frequency.' : 'Noch keine Favoriten – abstimmen und ☆ neben der Frequenz antippen.'}</p>`;
    favStarUpdate();
  }
  const favMHz = x => mhzField(x.freq_hz, ['usb', 'lsb'].includes(x.mode));
  async function favDefaultName(f, m) {
    const h = liveHist.find(x => Math.abs(x.f - f) < 100 && x.m === m && x.name);
    // Vorschlag vom Pi: „Betriebsart Bezeichnung Frequenz“, z. B. „RTTY DWD Pinneberg 7.646 MHz“
    try { const d = await api(`/api/live/favname?freq_hz=${f}&mode=${m}&dec=${encodeURIComponent($('liveDecKind').value)}&rds=${encodeURIComponent(h ? h.name : '')}`); if (d.name) return d.name; } catch (e) { }
    if (h) return h.name;
    const fi = freqInfo(f), mhz = (f / 1e6).toFixed(['usb', 'lsb'].includes(m) ? 5 : 4);
    // fester Kanal (z. B. „APRS 144.800“): dessen Name ohne Klammerzusatz – sonst Band und Frequenz
    if (fi.seg && (fi.seg.frequencies_hz || []).some(x => Math.abs(x - f) <= 1000)) return fi.seg.label.replace(/\s*\(.*$/, '').slice(0, 60);
    return `${fi.band ? fi.band + ' ' : ''}${mhz}`;
  }
  $('liveFavStar').addEventListener('click', async () => {
    const i = favIndexNow();
    if (i >= 0) {
      if (!confirm((EN ? 'Remove favourite “' : 'Favorit „') + liveFavs[i].name + (EN ? '”?' : '“ entfernen?'))) return;
      liveFavs.splice(i, 1); saveLiveFavs('remove'); return;
    }
    const f = lf(); if (!(f > 0)) { toast(EN ? 'Enter a frequency first' : 'Erst eine Frequenz eintragen'); return; }
    const m = $('liveMode').value;
    const name = await favDefaultName(f, m);
    if (favIndexNow() >= 0) return;                                  // inzwischen schon gespeichert (Doppelklick)
    liveFavs.push({ name, freq_hz: f, mode: m, step_hz: Number($('liveStep').value) || 0, dec: $('liveDecKind').value });
    saveLiveFavs('add').then(() => { $('liveFavManage').open = true; const el = $('liveFavList').querySelector(`[data-favname="${liveFavs.length - 1}"]`); if (el) { el.focus(); el.select(); } });
    toast(EN ? '★ saved – change the name below if you like' : '★ gespeichert – Name darunter nach Wunsch ändern');
  });
  $('liveFav').addEventListener('change', async e => {
    const x = liveFavs[Number(e.target.value)]; if (!x) return;
    e.target.blur();                                           // bleibt stehen (1.8.158); favStarUpdate gleicht ab
    $('liveMode').value = x.mode;
    $('liveFreq').value = favMHz(x);
    if (x.step_hz && [...$('liveStep').options].some(o => Number(o.value) === x.step_hz)) $('liveStep').value = String(x.step_hz);
    if (x.dec && [...$('liveDecKind').options].some(o => o.value === x.dec) && $('liveDecKind').value !== x.dec) {
      $('liveDecKind').value = x.dec;
      try { await post('/api/live/decoder', { kind: x.dec }); } catch (err) { toast(err.message); }
    }
    liveTouched = Date.now();
    await liveStart({ freq_hz: x.freq_hz, mode: x.mode, squelch_db: Number($('liveSquelch').value), gain: $('liveGain').value });
    favStarUpdate();
  });
  $('liveFavList').addEventListener('click', e => {
    const up = e.target.closest('[data-favup]'), del = e.target.closest('[data-favdel]');
    if (up) { const i = Number(up.dataset.favup); if (i > 0) { [liveFavs[i - 1], liveFavs[i]] = [liveFavs[i], liveFavs[i - 1]]; saveLiveFavs('order'); } }
    if (del) { const i = Number(del.dataset.favdel); if (confirm((EN ? 'Delete favourite “' : 'Favorit „') + liveFavs[i].name + (EN ? '”?' : '“ löschen?'))) { liveFavs.splice(i, 1); saveLiveFavs('remove'); } }
  });
  $('liveFavList').addEventListener('change', e => {
    const n = e.target.closest('[data-favname]'); if (!n) return;
    const i = Number(n.dataset.favname), v = n.value.trim().slice(0, 60);
    if (v && liveFavs[i] && liveFavs[i].name !== v) { liveFavs[i].name = v; saveLiveFavs('rename'); }
  });
  ['input', 'change'].forEach(ev => { $('liveFreq').addEventListener(ev, favStarUpdate); $('liveMode').addEventListener(ev, favStarUpdate); });

  const liveHist = [];                 // [{f, m, name}] – name: Sendername aus RDS
  function liveRemember(f, m, name) {
    f = Math.round(f / 100) * 100;
    const old = liveHist.findIndex(x => x.f === f && x.m === m);
    if (old >= 0) { name = name || liveHist[old].name; liveHist.splice(old, 1); }
    liveHist.unshift({ f, m, name: name || '', t: Math.round(Date.now() / 1000) }); liveHist.splice(LIVE_HIST_MAX); renderLiveHist();
    post('/api/live/state', { history: liveHist }).catch(() => { });     // „Zuletzt gehört“ auf dem Pi
  }
  // Letzte Live-Einstellung vom Pi übernehmen (gilt für jeden Browser), einmal beim ersten Laden
  let liveStateApplied = false;
  function applyLiveState() {
    const ls = settings && settings.live_state;
    if (liveStateApplied || !ls) return;
    liveStateApplied = true;
    if (live.active) return;                               // läuft schon: die Statusabfrage zeigt die Frequenz
    if (ls.mode && [...$('liveMode').options].some(o => o.value === ls.mode)) $('liveMode').value = ls.mode;
    if (ls.freq_hz) $('liveFreq').value = mhzField(ls.freq_hz, ['usb', 'lsb'].includes(ls.mode));
    if (ls.step_hz && [...$('liveStep').options].some(o => Number(o.value) === ls.step_hz)) $('liveStep').value = String(ls.step_hz);
    if (Array.isArray(ls.history) && !liveHist.length) { liveHist.push(...ls.history); renderLiveHist(); }
  }
  const LIVE_HIST_MAX = 30;
  // Band und Betriebsart (Bandplan-Segment) zu einer Frequenz – für „Zuletzt gehört“
  function freqInfo(f) {
    let band = null, seg = null, segW = Infinity;
    for (const b of bandplan || []) {
      if (b.name === 'Satelliten' || f < b.start_hz || f > b.stop_hz) continue;
      band = band || b.name;
      for (const sg of b.segments || []) {
        if ((sg.frequencies_hz || []).some(x => Math.abs(x - f) <= 3000)) { if (segW > 0) { seg = sg; segW = 0; } continue; }
        for (const [a, z] of sg.ranges || []) if (f >= Math.min(a, z) && f <= Math.max(a, z) && Math.abs(z - a) < segW) { seg = sg; segW = Math.abs(z - a); }
      }
    }
    if (!band) { const sat = (bandplan || []).find(b => b.name === 'Satelliten' && f >= b.start_hz && f <= b.stop_hz); if (sat) band = sat.name; }
    return { band, seg };
  }
  function renderLiveHist() {
    const ago = t => { if (!t) return ''; const m = Math.round((Date.now() / 1000 - t) / 60);
      return m < 60 ? `vor ${m} min` : m < 1440 ? `vor ${Math.round(m / 60)} h` : `vor ${Math.round(m / 1440)} d`; };
    cardStatus('panel-live-1', liveHist.length ? (EN ? `last ${(liveHist[0].f / 1e6).toFixed(4)} MHz` : `zuletzt ${(liveHist[0].f / 1e6).toFixed(4).replace('.', DS)} MHz`) : '');
    $('liveHistory').innerHTML = liveHist.map((x, i) => { const fi = freqInfo(x.f);
      const segTxt = fi.seg ? (modes && modes[fi.seg.mode]) || fi.seg.mode : '';
      return `<li class="live-hist-row"><button type="button" class="linklike" data-hi="${i}" title="${esc(fi.seg ? fi.seg.label : '')}">`
        + `<b class="mono-num">${(x.f / 1e6).toFixed(4)}</b> MHz`
        + `${fi.band ? ` <span class="badge badge-band">${esc(fi.band)}</span>` : ''}`
        + ` <span class="badge">${x.m.toUpperCase()}</span>${segTxt ? ` <span class="badge badge-mode px ${esc(fi.seg.mode)}">${esc(segTxt)}</span>` : ''}`
        + `${x.name ? ' <b>' + esc(x.name) + '</b>' : ''}</button> <small class="muted">${ago(x.t)}</small></li>`; }).join('')
      || '<li class="muted">noch nichts</li>';
    $('liveHistory').querySelectorAll('[data-hi]').forEach(el => el.addEventListener('click', () => {
      const x = liveHist[Number(el.dataset.hi)]; $('liveFreq').value = mhzField(x.f); $('liveMode').value = x.m;
      liveStart({ freq_hz: x.f, mode: x.m, squelch_db: Number($('liveSquelch').value) });
    }));
  }
  // RDS-Anzeige (UKW, „FM breit“)
  // RDS-Inhalt (Live-Kasten und Trefferkarte): einzelne Zeilen, damit die Übersetzung greift
  function rdsBody(r, withPs = true) {
    const rp = r.rtplus || {};
    const rows = [
      ['Programmart', r.pty ? r.pty_name + (r.ptyn ? ` (${r.ptyn})` : '') : null],
      ['Jetzt', rp.artist || rp.title ? [rp.artist, rp.title].filter(Boolean).join(' – ') : null],
      ['Radiotext', r.rt],
      ['Verkehrsfunk', r.tp ? (r.ta ? 'TP · Durchsage läuft' : 'TP') : 'nein'],
      ['Uhrzeit Sender', r.ct ? `${r.ct.local} (UTC${r.ct.local_offset_min >= 0 ? '+' : ''}${r.ct.local_offset_min / 60})` : null],
      ['Alternativfrequenzen', r.af && r.af.length ? r.af.map(f => f.toFixed(1)).join(' · ') + ' MHz' : null],
      ['Kennung', `PI ${r.pi}${r.call ? ' · ' + r.call : ''}${r.ecc ? ' · ECC ' + r.ecc : ''}${r.ms ? ' · ' + r.ms : ''}`],
      ['Datendienste', r.oda && r.oda.length ? r.oda.join(', ') : null],
      ['Empfang', `${r.groups} Gruppen, ${r.blocks ? Math.round(100 * r.blocks_ok / r.blocks) : 0} % fehlerfrei`],
    ].filter(x => x[1]);
    const t = r.tmc || {};
    const tmcHead = t.encrypted ? 'verschlüsselt – nicht lesbar' : t.ltn ? `Ortstabelle ${t.ltn}${t.ltn === 1 ? ' (Deutschland)' : ''}${t.scope ? ' · ' + t.scope : ''}` : null;
    const msgs = (t.messages || []).slice(0, 20);
    return (withPs ? `<div class="rds-ps">${esc((r.ps || (r.ps_partial ? r.ps_partial : '…')).trim() || '…')}</div>` : '') +
      rows.map(([k, v]) => `<div class="kv"><span class="k">${k}</span><span class="v">${esc(String(v))}</span></div>`).join('') +
      (tmcHead || msgs.length ? `<div class="tmc"><div class="kv"><span class="k">Verkehrsmeldungen (TMC)</span><span class="v">${esc(tmcHead || '')}${msgs.length ? ` · ${msgs.length} Meldung${msgs.length > 1 ? 'en' : ''}` : ''}</span></div>
        ${msgs.length ? '<ul class="tmc-list">' + msgs.map(m => `<li class="no-i18n">🚧 ${esc((EN && m.text_en) || m.text || ('Ereignis ' + m.event + ', Ort ' + m.location))}</li>`).join('') + '</ul>' : ''}</div>` : '');
  }
  function rdsShort(r) {                     // Kurzfassung für die Kopfzeile der Trefferkarte (schon übersetzt)
    const tr = x => (window.I18N ? I18N.t(x) : x);
    const rp = r.rtplus || {};
    const ps = (r.ps || r.ps_partial || '').trim();
    return [ps ? `„${ps}“` : null, r.call ? r.call : null, r.pi ? `PI ${r.pi}` : null, r.pty ? tr(r.pty_name) : null,
            rp.artist || rp.title ? [rp.artist, rp.title].filter(Boolean).join(' – ') : (r.rt_complete ? r.rt : null)]
      .filter(Boolean).join(' · ');
  }
  // RDS-Anzeige (UKW, „FM breit“)
  // ---------- Live-Dekoder (FT8/FT4, APRS/Packet, POCSAG) und Mitschnitt ----------
  let liveDecSeq = -1;
  async function liveWatchSend(on) {
    try { await post('/api/live/watch', { on, until: $('liveWatchUntil').value }); toast(on ? 'Dauerwache an – Live läuft ohne Browser weiter' : 'Dauerwache aus'); }
    catch (e) { $('liveWatch').checked = false; toast(e.message); }
  }
  $('liveWatch').addEventListener('change', e => { if (live.active || !e.target.checked) liveWatchSend(e.target.checked); });
  $('liveWatchUntil').addEventListener('change', () => { if ($('liveWatch').checked && live.active) liveWatchSend(true); });
  function renderLiveDec(d) {
    $('liveRec').disabled = !d;
    // Datensignal auf der Frequenz (1.8.209): unter der Empfangszeile, solange es da ist
    const ds = d && d.data;
    $('liveData').hidden = !ds;
    if (ds) $('liveData').innerHTML = `<b>${EN ? 'Data signal' : 'Datensignal'}:</b> <span class="no-i18n">${esc(dataSigWhat(ds))} · ${esc(dataSigRange(ds))}`
      + ` · ${Math.round(ds.snr_db)} dB ${EN ? 'above noise' : 'über dem Rauschen'}</span> – <span class="muted">${EN ? 'Hesperos has no decoder for it (e.g. VARA, FreeDATA, digital SSTV)' : 'dafür hat Hesperos keinen Dekoder (z. B. VARA, FreeDATA, digitales SSTV)'}</span>`;
    if (!d) { $('liveDecNote').textContent = ''; return; }
    if (document.activeElement !== $('liveDecKind')) $('liveDecKind').value = d.kind;
    const act = { ft8: 'FT8', ft4: 'FT4', packet: 'APRS/Packet', pocsag: 'POCSAG', cw: 'CW', rtty: 'RTTY', sstv: 'SSTV', navtex: 'NAVTEX', wefax: EN ? 'Weather fax' : 'Wetterfax' }[d.active];
    $('liveDecNote').textContent = d.note || (act ? act + ' läuft' : (d.kind === 'auto' ? 'kein Dekoder für diese Frequenz/Betriebsart' : ''));
    $('liveRec').textContent = d.recording ? `■ Mitschnitt beenden (${d.rec_s} s)` : '● Mitschneiden';
    $('liveRec').classList.toggle('btn-danger', !!d.recording);
    $('liveRecList').innerHTML = (d.recordings || []).length ? 'Mitschnitte: ' + d.recordings.map(r =>
      `<a href="/api/live/recording/${encodeURIComponent(r.name)}" download>${esc(r.name)}</a> <small class="muted">(${r.seconds} s)</small>`).join(' · ') : '';
    if (d.seq === liveDecSeq) return;
    liveDecSeq = d.seq;
    const tm = t => tfmt(t, { date: false, sec: true });
    $('liveDecCount').textContent = (d.events || []).length ? `${d.events.length}` : '';
    if (!(d.events || []).length) return;
    $('liveDecList').innerHTML = (d.events || []).slice(0, 60).map(e => `<div class="live-dec-ev"><small class="muted">${tm(e.t)}</small>`
      + (e.band || e.freq_hz ? ` <span class="badge badge-band px" title="${e.freq_hz ? fmtMHz(e.freq_hz) + ' MHz' : ''}">${esc(e.band || fmtMHz(e.freq_hz) + ' MHz')}</span>` : '')
      + ` <b class="px">${esc(e.data ? (EN ? 'Data' : 'Daten') : e.type)}</b>`
      + (e.snr != null ? ` <small class="muted">${e.snr > 0 ? '+' : ''}${e.snr} dB · ${e.audio_hz} Hz</small>` : '')
      + (e.data ? ` <span class="no-i18n">${esc(dataSigText(e.data))}</span> <small class="muted no-i18n">${esc(dataSigRange(e.data))} · ${EN ? 'no decoder in Hesperos' : 'kein Dekoder in Hesperos'}</small>`
        : ` <span class="no-i18n">${esc(e.text)}</span>${e.detail ? ` <small class="muted">${esc(e.detail)}</small>` : ''}`)
      + (e.img ? `<br><a href="${esc(e.img)}" target="_blank" rel="noopener"><img class="live-sstv" src="${esc(e.img)}" alt="SSTV-Bild"></a>` : '') + `</div>`).join('');
  }
  $('liveDecKind').addEventListener('change', async e => { try { await post('/api/live/decoder', { kind: e.target.value }); } catch (err) { toast(err.message); } });
  $('liveRec').addEventListener('click', async () => {
    const on = !$('liveRec').classList.contains('btn-danger');
    try { const d = await post('/api/live/record', { on }); renderLiveDec(d.decode); } catch (err) { toast(err.message); }
  });
  function renderRds(r) {
    const box = $('liveRds');
    if (!r || !r.groups) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = rdsBody(r);
    if (r.ps && r.ps.trim() && live.active) {
      const h = liveHist[0];
      if (h && Math.abs(h.f - r.freq_hz) < 1000) { if (h.name !== r.ps.trim()) { h.name = r.ps.trim(); renderLiveHist(); } }
      else liveRemember(r.freq_hz, 'wfm', r.ps.trim());       // z. B. per Suchlauf gefunden: mit Namen merken
    }
  }


  // ---------- Satelliten ----------
  let satData = null;
  // Funkwetter (afu.tools, 1.8.68): nur wenn unter Einstellungen → afu.tools eingeschaltet (nicht verwechseln mit
  // loadWx = WSJT-X-Weitergabe)
  const WXQ = { gut: ['good', 'wx-good'], mittel: ['fair', 'wx-fair'], schlecht: ['poor', 'wx-poor'], zu: ['closed', 'wx-closed'] };
  // Aurora kommt auch als Text („hohe Breiten“): unbekannte Wörter so zeigen, wie sie kommen – vorher verschwand die ganze UKW-Zeile (1.8.290)
  const WXT = { 'hohe Breiten': 'high latitudes', 'mittlere Breiten': 'mid latitudes', offen: 'open', 'möglich': 'possible', unbekannt: 'unknown' };
  const wxCell = v => { if (!v) return '–'; const q = WXQ[v] || [WXT[v] || v, v === 'unbekannt' ? 'wx-closed' : 'wx-fair'];
    return `<span class="wx-q ${q[1]}">${esc(EN ? q[0] : v)}</span>`; };
  // Lagetext des Funkwetters kommt von afu.tools auf Deutsch: bekannte Satzteile übersetzen; bleibt etwas
  // Deutsches übrig, auf Englisch weglassen (die Zahlen und die Tabelle darunter sagen dasselbe)
  function lageEN(s) {
    const R = [[/Stark gestörtes Magnetfeld/g, 'Strongly disturbed magnetic field'], [/Leicht gestörtes Magnetfeld/g, 'Slightly disturbed magnetic field'],
               [/Gestörtes Magnetfeld/g, 'Disturbed magnetic field'], [/Unruhiges Magnetfeld/g, 'Unsettled magnetic field'],
               [/Ruhiges Magnetfeld/g, 'Quiet magnetic field'], [/Geomagnetischer Sturm/g, 'Geomagnetic storm'], [/Solarflux/g, 'solar flux'],
               [/Tagsüber gehen (\d+) bis (\d+) m gut/g, 'by day $1 to $2 m are good'], [/Tagsüber geht (\d+) m gut/g, 'by day $1 m is good'],
               [/nachts (\d+) bis (\d+) m/g, 'at night $1 to $2 m'], [/nachts (\d+) m/g, 'at night $1 m'],
               [/Aurora in hohen? Breiten möglich/g, 'Aurora possible at high latitudes'], [/Aurora in mittleren? Breiten möglich/g, 'Aurora possible at mid latitudes']];
    let r = String(s);
    for (const [re, rep] of R) r = r.replace(re, rep);
    r = r.replace(/(^|\. )([a-z])/g, (m, a, b) => a + b.toUpperCase());
    return /[äöüßÄÖÜ]|\b(und|gehen|geht|nachts|tagsüber|Tagsüber|gut|schlecht|kaum|offen|zu|bei|mit|ist|sind)\b/.test(r) ? '' : r;
  }

  // Warum gerade kein Funkwetter da ist – mit dem Knopf, der hilft (1.8.284)
  let wxWait = null;
  function wxNone(d) {
    if (!settings) return;                                          // Einstellungen noch nicht geladen: gleich noch einmal
    const a = settings.afutools || {}, fs = a.features || {}, go = t => `<button type="button" class="btn" data-gopanel="panel-afutools">${t}</button>`;
    let txt, btn = '';
    if (!a.has_key) {
      txt = (EN ? 'Radio weather, contests and DX activities come from afu.tools. Hesperos needs a key for that – it is free: '
        : 'Funkwetter, Contests und DX-Aktivitäten kommen von afu.tools. Dafür braucht Hesperos einen Schlüssel – er ist kostenlos: ')
        + '<a href="https://afu.tools/api" target="_blank" rel="noopener">afu.tools/api</a>.';
      btn = go(EN ? 'Enter the key' : 'Schlüssel eintragen');
    } else if (!d.on) {
      txt = fs.cal ? (EN ? 'The radio weather is switched off.' : 'Das Funkwetter ist ausgeschaltet.') : (EN ? 'Radio weather and the contest calendar are switched off.' : 'Funkwetter und Contest-Kalender sind ausgeschaltet.');
      btn = `<button type="button" class="btn btn-primary" data-wxon="wx">${EN ? 'Switch on radio weather' : 'Funkwetter einschalten'}</button>`
        + (fs.cal ? '' : ` <button type="button" class="btn" data-wxon="wx,cal">${EN ? 'Switch on both' : 'Beides einschalten'}</button>`);
    } else {
      txt = d.error ? `${EN ? 'The radio weather could not be fetched' : 'Das Funkwetter ließ sich nicht holen'}: <span class="warn-text">${esc(I18N.t(d.error))}</span>. ${EN ? 'Hesperos keeps trying.' : 'Hesperos versucht es von selbst weiter.'}`
        : (EN ? 'The radio weather is being fetched …' : 'Das Funkwetter wird gerade geholt …');
      if (d.error) btn = go(EN ? 'To the afu.tools settings' : 'Zu den afu.tools-Einstellungen');
      clearTimeout(wxWait); wxWait = setTimeout(() => { if (!document.hidden && curView === 'scan') { loadRadioWx(); loadCalendar(); } }, d.error ? 60000 : 5000);   // gleich nachsehen statt erst in 5 min
    }
    if ($('rwNoneText').innerHTML !== txt) $('rwNoneText').innerHTML = txt;
    if ($('rwNoneBtns').dataset.h !== btn) { $('rwNoneBtns').innerHTML = btn; $('rwNoneBtns').dataset.h = btn; }
  }
  $('rwNoneBtns').addEventListener('click', async e => {
    const b = e.target.closest('[data-wxon]'); if (!b) return;
    try { const d = await post('/api/afutools', { features: Object.fromEntries(b.dataset.wxon.split(',').map(k => [k, true])) }); settings = d.settings; renderAft(); loadRadioWx();
      [2000, 6000, 15000].forEach(ms => setTimeout(() => { loadCalendar(); if (!$('rwNone').hidden) loadRadioWx(); }, ms)); }   // der Kalender kommt aus einem eigenen Abruf
    catch (err) { note($('rwNoneNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true); }
  });

  async function loadRadioWx() {
    let d; try { d = await api('/api/afutools/wx'); } catch (e) { return; }
    renderVhf(d);
    // Funkwetter braucht man immer (1.8.284): Karte und Unterreiter bleiben da; fehlt etwas, steht statt des Blocks, was zu tun ist
    const none = !d.on || !d.head;
    $('rwBody').hidden = none; $('rwNone').hidden = !none;
    if (none) { $('rwTag').textContent = ''; wxNone(d); return; }
    clearTimeout(wxWait); wxWait = null; $('rwNoneNote').textContent = '';
    const h = d.head, n = v => v == null ? '–' : String(v).replace('.', DS);
    const kp = h.kp != null ? (Math.round(h.kp * 10) / 10) : null;
    $('rwTag').textContent = `· ${EN ? 'as of' : 'Stand'} ${fmtTime(d.generated || d.fetched)}`;
    $('rwHead').innerHTML = [
      [n(h.sfi), EN ? 'solar flux' : 'Solarflux'], [n(h.ssn), EN ? 'sunspots' : 'Sonnenflecken'],
      [`${n(kp)} <small>${esc(EN ? h.magnetfeld_en : h.magnetfeld)}</small>`, 'Kp'], [n(h.a), 'A'],
      [`${n(h.muf_dl)} MHz`, `MUF DL${h.muf_gemessen ? (EN ? ' (measured)' : ' (gemessen)') : ''}`],
      [esc(h.xray || '–'), EN ? 'X-ray' : 'Röntgen'], [esc(h.rauschen || '–'), EN ? 'noise' : 'Rauschen'],
      [h.tag_dl ? (EN ? 'day' : 'Tag') : (EN ? 'night' : 'Nacht'), EN ? 'in DL' : 'in DL']]
      .map(([v, l]) => `<div class="stat"><b>${v}</b><span>${l}</span></div>`).join('');
    $('rwLage').textContent = d.lage ? (EN ? lageEN(d.lage) : d.lage) : '';
    const o = d.open || {}, m = o.matrix || {};
    $('rwOpenAge').textContent = o.stand ? `(${EN ? 'last' : 'letzte'} ${o.minuten} min, ${o.sender} ${EN ? 'senders' : 'Sender'})` : '';
    const rows = (d.bands || []).map(b => b.band);
    Object.keys(m).forEach(b => { if (!rows.includes(b)) rows.push(b); });
    const order = o.baender && o.baender.length ? o.baender : rows;
    rows.sort((x, y) => order.indexOf(x) - order.indexOf(y));
    $('rwBands').innerHTML = rows.map(band => {
      const b = (d.bands || []).find(x => x.band === band) || {}, cs = m[band] || {};
      const conts = (o.kontinente || Object.keys(cs)).filter(c => cs[c]).map(c => `<span class="wx-cont" title="${cs[c].empf} ${EN ? 'receivers' : 'Empfänger'}${cs[c].snr != null ? ', SNR ' + cs[c].snr + ' dB' : ''}">${c} <small>${cs[c].empf}</small></span>`).join(' ');
      return `<tr><td><b>${esc(band)}</b></td><td>${wxCell(b.jetzt)}</td><td>${wxCell(b.tag)}</td><td>${wxCell(b.nacht)}</td><td>${conts || '<span class="muted">–</span>'}</td></tr>`;
    }).join('');
    $('rwSrc').innerHTML = aftSrc(d.attribution);
  }
  // Sporadic-E und Aurora als eigene Karte (1.8.291): Stufe von afu.tools, daneben der Messwert mit der Schwelle je Band
  const ES_MIN = { '6m': 10, '4m': 14, '2m': 29 };               // foEs in MHz, ab der das Band über Sporadic-E öffnet (afu.tools)
  function renderVhf(d) {
    const es = Object.entries((d && d.es) || {}), on = !!(d && d.on && d.head && (es.length || d.aurora));
    $('panel-vhf').hidden = !on; if (!on) return;
    const h = d.head, n = v => String(Math.round(v * 10) / 10).replace('.', DS), f = h.foes_dl;
    const bar = (x, max) => x == null ? '' : `<span class="vh-bar" aria-hidden="true"><i style="width:${Math.max(2, Math.min(100, Math.round(100 * x / max)))}%"></i></span>`;
    const row = (name, cell, b, txt) => `<div class="vh-row"><b>${name}</b>${wxCell(cell)}${b || '<span></span>'}<small class="muted">${txt}</small></div>`;
    $('vhTag').textContent = `· ${EN ? 'as of' : 'Stand'} ${fmtTime(d.generated || d.fetched)}`;
    $('vhEs').innerHTML = es.map(([b, v]) => row(esc(b), v, ES_MIN[b] ? bar(f, ES_MIN[b]) : '', ES_MIN[b] ? (EN ? `opens from ${ES_MIN[b]} MHz` : `offen ab ${ES_MIN[b]} MHz`) : '')).join('');
    $('vhEsNote').textContent = (f == null ? '' : EN ? `Sporadic E measured over Germany (foEs): ${n(f)} MHz. ` : `Sporadic-E gemessen über Deutschland (foEs): ${n(f)} MHz. `)
      + (EN ? 'The rating uses the highest value in Europe within the last hour.' : 'Die Bewertung nimmt den höchsten Wert in Europa aus der letzten Stunde.');
    const p = h.aurora_nord != null ? h.aurora_nord : h.aurora_eu;
    $('vhAu').innerHTML = row('Aurora', d.aurora, bar(p, 100), [h.kp != null ? `Kp ${n(h.kp)}` : '', p != null ? `${EN ? 'northern Europe' : 'Nordeuropa'} ${Math.round(p)} %` : ''].filter(Boolean).join(' · '));
    $('vhSrc').innerHTML = aftSrc(d.attribution);
  }
  // Tropo (1.8.291): Überreichweiten aus Wetterdaten geschätzt (Open-Meteo), eigener Schalter in der Karte
  const TR_G = EN ? ['normal', 'slightly raised', 'raised', 'strong'] : ['normal', 'leicht erhöht', 'erhöht', 'stark'];
  let trWait = null;
  async function loadTropo() {
    let d; try { d = await api('/api/tropo'); } catch (e) { return; }
    renderTropo(d);
  }
  function renderTropo(d) {
    clearTimeout(trWait); trWait = null;
    $('trOff').hidden = !!d.on; $('trBody').hidden = !d.on; $('trTag').textContent = '';
    if (!d.on) return;
    const hs = d.hours || [], H = 3600, chip = s => `<span class="wx-q tr-c${s}">${TR_G[s]}</span>`;
    const lay = x => EN ? `layer at ${x.von}–${x.bis} m above ground, ${String(x.g).replace('-', '−')} N/km` : `Schicht in ${x.von}–${x.bis} m über Grund, ${String(x.g).replace('-', '−')} N/km`;
    const err = d.error ? `<span class="warn-text">${EN ? 'Last attempt failed: ' : 'Letzter Abruf fehlgeschlagen: '}${esc(I18N.t(d.error))}</span>` : '';
    if (d.fetched_ts) $('trTag').textContent = `· ${d.square} · ${EN ? 'as of' : 'Stand'} ${tfmt(d.fetched_ts)}`;
    $('trNow').innerHTML = !d.square ? (EN ? 'Enter your locator first (Settings → Station).' : 'Erst den eigenen Locator eintragen (Einstellungen → Station).')
      : d.now ? `<b>${EN ? 'Now' : 'Jetzt'}</b> ${chip(d.now.s)} <small class="muted">${lay(d.now)} (${EN ? 'normal: about −40' : 'normal: um −40'})</small>${err ? '<br>' + err : ''}`
      : err || (d.fetched_ts ? (EN ? 'The forecast is out of date.' : 'Die Vorhersage ist abgelaufen.') : (EN ? 'The weather data are being fetched …' : 'Die Wetterdaten werden gerade geholt …'));
    const bars = $('trBars'), any = hs.length > 0;
    bars.hidden = $('trAxis').hidden = $('trPeriods').hidden = !any;
    if (any) {
      bars.innerHTML = hs.map(x => `<i class="tr-b${x.s}" title="${tfmt(x.t, { date: true })}: ${TR_G[x.s]}, ${lay(x)}"></i>`).join('');
      bars.setAttribute('aria-label', EN ? 'Tropo per hour, next 48 hours' : 'Tropo je Stunde, nächste 48 Stunden');
      const N = hs.length, step = 12; let ax = '';
      hs.forEach((x, i) => { const p = tparts(toDate(x.t)); if (p.h % step === 0 && i < N - 2) ax += `<span style="left:${(100 * i / N).toFixed(2)}%">${p.h ? pad(p.h) + ':00' : WDM[p.wd]}</span>`; });
      $('trAxis').innerHTML = ax;
      const span = p => { const a = tfmt(p.from, { label: false }), b = tfmt(p.to, { label: false }), da = a.slice(0, -5), db = b.slice(0, -5); return `${a} – ${da === db ? b.slice(-5) : b}`; };
      $('trPeriods').innerHTML = (d.periods || []).length ? d.periods.slice(0, 6).map(p => `<div class="tr-row"><span class="mono-num">${span(p)}</span>${chip(p.s)}<small class="muted">${lay(p)}</small></div>`).join('')
        : `<p class="hint">${EN ? 'No raised range in sight for the next 48 hours.' : 'In den nächsten 48 Stunden ist nichts Besonderes in Sicht.'}</p>`;
    }
    $('trSrc').innerHTML = (EN ? 'Sources: ' : 'Quellen: ') + '<a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a> (CC BY 4.0), DWD ICON; '
      + (EN ? 'rating by Hesperos' : 'Bewertung von Hesperos') + ` · ${EN ? 'to compare' : 'zum Vergleich'}: <a href="https://www.dxinfocentre.com/tropo_nwe.html" target="_blank" rel="noopener">${EN ? 'Hepburn map' : 'Hepburn-Karte'}</a>`;
    if (d.square && !d.fetched_ts && !d.error) trWait = setTimeout(() => { if (!document.hidden) loadTropo(); }, 4000);   // gerade eingeschaltet
  }
  const trSet = async on => {
    try { const r = await post('/api/tropo', { enabled: on }); $('trNote').textContent = ''; renderTropo(r.tropo); }
    catch (err) { note($('trNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true); }
  };
  $('trOn').addEventListener('click', () => trSet(true)); $('trOffBtn').addEventListener('click', () => trSet(false));
  setInterval(() => { if (!document.hidden && document.querySelector('section.view[data-view="scan"]:not([hidden])')) { loadRadioWx(); loadTropo(); } }, 5 * 60000);

  // Contest- und DX-Kalender (afu.tools, 1.8.69): nur wenn eingeschaltet
  const STUFE = { haeufig: ['häufig', 'common'], ungewoehnlich: ['ungewöhnlich', 'unusual'], selten: ['selten', 'rare'], sehr_selten: ['sehr selten', 'very rare'] };
  const stufeTag = x => x && x.stufe && x.stufe !== 'haeufig' ? `<span class="badge dx-stufe dx-${x.stufe}" title="${esc(x.stufe_grund || '')}">${EN ? STUFE[x.stufe][1] : STUFE[x.stufe][0]}</span>` : '';
  const calTime = t => tfmt(new Date(t * 1000).toISOString(), { date: true });
  const calDay = t => { const p = tparts(new Date(t * 1000)); return EN ? `${p.D} ${MON[p.M - 1]}` : `${pad(p.D)}.${pad(p.M)}.`; };
  let calDxAll = false;
  async function loadCalendar() {
    let d; try { d = await api('/api/afutools/calendar'); } catch (e) { return; }
    $('panel-cal').hidden = !d.on || !d.fetched;
    if ($('panel-cal').hidden) return;
    const run = (d.contests || []).filter(x => x.running);
    $('calTag').textContent = run.length ? `· ${EN ? 'running' : 'läuft'}: ${run.map(x => x.name).join(', ')}` : '';
    // als Liste (nicht als Tabelle): bricht am Handy sauber um
    $('calContests').innerHTML = (d.contests || []).map(x => `<div class="cal-row${x.running ? ' cal-now' : ''}"><span class="cal-when mono-num">${x.running ? `<b>${EN ? 'now' : 'jetzt'}</b> · ${EN ? 'until' : 'bis'} ${calTime(x.end)}` : calTime(x.start)}</span>`
      + `<span class="cal-what"><b class="no-i18n">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>` : esc(x.name)}</b> <small class="muted">${esc(x.mode)}</small></span>`
      + `<small class="cal-extra">${esc((x.bands || []).join(' '))}</small></div>`).join('') || `<p class="muted">${EN ? 'No contest in the next 7 days.' : 'Kein Contest in den nächsten 7 Tagen.'}</p>`;
    const dx = d.dx || [], show = calDxAll ? dx : dx.slice(0, 12);
    $('calDx').innerHTML = show.map(x => `<div class="cal-row${x.running ? ' cal-now' : ''}"><span class="cal-when"><b class="no-i18n">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.call)}</a>` : esc(x.call)}</b> ${stufeTag(x)}</span>`
      + `<span class="cal-what no-i18n">${esc(x.entity || '')}${x.iota ? ` <small class="muted">${esc(x.iota)}</small>` : ''} <small class="muted">${esc(x.cont || '')}</small></span>`
      + `<small class="cal-extra mono-num">${x.running ? (EN ? 'until ' : 'bis ') + calDay(x.end) : calDay(x.start) + ' – ' + calDay(x.end)}${x.unsicher ? ' ?' : ''}</small></div>`).join('')
      || `<p class="muted">${EN ? 'No DX activity announced.' : 'Keine DX-Aktivität angekündigt.'}</p>`;
    $('calDxMore').hidden = dx.length <= 12;
    $('calDxMore').textContent = calDxAll ? (EN ? 'fewer' : 'weniger') : (EN ? `all ${dx.length}` : `alle ${dx.length}`);
    $('calNote').textContent = [d.note_dx].filter(Boolean).map(t => I18N.t(t)).join(' ');
    $('calSrc').innerHTML = aftSrc(d.attribution);
  }
  $('calDxMore').addEventListener('click', () => { calDxAll = !calDxAll; loadCalendar(); });

  let satOtherWait = 0;
  // ---------------------------------------------------------------- Baken-Monitor (1.8.242, Pool 1.8.243)
  // NCDXF-Matrix Baken × Bänder und Tabelle der Pool-Baken (Mittel der Tagesmittel in dB über dem Rauschen); Antippen
  // öffnet darunter alles zu einer Bake: Entfernung und Richtung, je Band Mittel, bestes, wie oft gehört, zuletzt gehört,
  // Stundenprofil (UTC), Tagesmittel, letzte Messungen, dazu CSV und „ans Postfach“. Der Pool wird wie der SSTV-Pool
  // gepflegt: Zeilen mit Haken, Rufzeichen, Frequenz, Locator, Hörzeit, Zeitfenster; dazu Umkreis und eingefügte Liste.
  let bcn = null, bcnOpen = null, bcnPoll = null, bcnRowsKey = '', bcnTabKey = '';
  // 1.8.244: Listen (Bakenpool, SSTV-Pool) nach dem Speichern sofort neu zeichnen und den Fokus ins gleiche Feld der
  // gleichen Zeile zurücklegen. Vorher blieb die Liste stehen, solange etwas darin den Fokus hatte – auch der gerade
  // gedrückte ✕-Knopf –, und der nächste Klick schickte die alte Liste samt gelöschter Zeile wieder zurück.
  function redrawKeepFocus(box, rowAttr, fieldAttr, draw) {
    const ae = document.activeElement;
    let sel = null;
    if (ae && ae !== box && box.contains(ae)) {
      const row = ae.closest(`[${rowAttr}]`);
      const f = ae.getAttribute(fieldAttr) != null ? `[${fieldAttr}="${ae.getAttribute(fieldAttr)}"]` : ae.hasAttribute(fieldAttr + '-del') ? `[${fieldAttr}-del]` : null;
      if (row && f) sel = `[${rowAttr}="${row.getAttribute(rowAttr)}"] ${f}`;
    }
    draw();
    const el = sel && box.querySelector(sel);
    if (el) el.focus({ preventScroll: true });
  }
  const bcnDb = v => v == null ? '–' : `${String(v.toFixed(1)).replace('.', DS)}`;
  const bcnCls = c => !c || !c.heard ? 'bcn-0' : c.mean >= 20 ? 'bcn-4' : c.mean >= 15 ? 'bcn-3' : c.mean >= 10 ? 'bcn-2' : 'bcn-1';
  const bcnBand = b => String(b || '').replace(/^(\d+)(c?m)$/, '$1 $2');
  const bcnMhz = f => (f / 1e6).toFixed(6).replace(/0{1,3}$/, '').replace('.', DS);   // 1.8.305: halbe kHz nicht wegrunden – das Feld wird wieder eingelesen
  const bcnMonLabel = m => `${EN ? MON[Number(m.slice(5)) - 1] : m.slice(5)}${EN ? ' ' : '/'}${m.slice(0, 4)}`;
  const bcnDev = dv => dv === 'rtlsdr' ? (EN ? 'stick' : 'Stick') : dv === 'trx' ? (EN ? 'radio' : 'Funkgerät') : dv === 'pmsdr' ? 'PMSDR' : dv;
  const bcnErr = e => (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message);
  async function loadBeacons(month, force) {
    clearTimeout(bcnPoll);
    try {
      const m = month || ($('bcnMonth').value || '');
      bcn = await api('/api/beacons' + (m ? '?month=' + encodeURIComponent(m) : ''));
      renderBeacons(force);
      bcnLoadKnown();
    } catch (e) { /* nächste Runde */ }
    if (bcn && bcn.state && bcn.state.running && (panelShown('panel-beacons') || panelShown('panel-bcnlist'))) bcnPoll = setTimeout(() => loadBeacons(), 5000);
    else bcnPoll = setTimeout(bcnIdleTick, 60000);                // auch ohne laufende Runde frisch halten (1.8.287): sonst blieb der Plan stehen
  }
  function bcnIdleTick() {
    clearTimeout(bcnPoll);
    if (document.hidden) { bcnPoll = setTimeout(bcnIdleTick, 60000); return; }   // Tab im Hintergrund: später wieder nachsehen
    if (!panelShown('panel-beacons') && !panelShown('panel-bcnlist')) return;   // beim nächsten Öffnen lädt die Karte ohnehin
    loadBeacons();
  }
  function bcnStateText(d) {
    const s = d.state || {}, c = d.cfg || {};
    if (s.running) {
      if (s.t0 && Date.now() / 1000 < s.t0) return (EN ? `Round starts at ${tfmt(s.t0, { date: false })}` : `Runde beginnt um ${tfmt(s.t0, { date: false })}`);
      const dev = s.dev ? (EN ? ` · with the ${bcnDev(s.dev)}` : ` · mit ${s.dev === 'pmsdr' ? 'der' : 'dem'} ${bcnDev(s.dev)}`) : '';
      if (s.paused) return (EN ? `Round paused: ${I18N.t(s.paused)} – it carries on afterwards · ${s.done || 0} of ${s.total || 0}` : `Runde pausiert: ${s.paused} – geht danach weiter · ${s.done || 0} von ${s.total || 0}`) + dev;
      if (s.wait_until && Date.now() / 1000 < s.wait_until) return (EN ? `Round running: waiting for the start of the next band (${tfmt(s.wait_until, { date: false })}) · ${s.done || 0} of ${s.total || 0}` : `Runde läuft: wartet auf den Beginn des nächsten Bands (${tfmt(s.wait_until, { date: false })}) · ${s.done || 0} von ${s.total || 0}`) + dev;
      return (EN ? `Round running: ${s.band ? bcnBand(s.band) : '…'}${s.call ? ' · ' + s.call : ''} · ${s.done || 0} of ${s.total || 0} · until ${tfmt(s.end, { date: false })}`
        : `Runde läuft: ${s.band ? bcnBand(s.band) : '…'}${s.call ? ' · ' + s.call : ''} · ${s.done || 0} von ${s.total || 0} · bis ${tfmt(s.end, { date: false })}`) + dev;
    }
    const parts = [];
    if (c.enabled && s.next) parts.push(EN ? `next round ${tfmt(s.next)}` : `nächste Runde ${tfmt(s.next)}`);
    else if (!c.enabled) parts.push(EN ? 'round is off' : 'Bakenrunde ist aus');
    const l = s.last;
    if (l) parts.push((EN ? `last round ${tfmt(l.t0)}: ${l.heard} of ${l.slots} heard` : `letzte Runde ${tfmt(l.t0)}: ${l.heard} von ${l.slots} gehört`)
      + (l.top && l.top.length ? (EN ? ' – strongest ' : ' – am stärksten ') + l.top.map(x => `${x.call} ${bcnBand(x.band)} ${bcnDb(x.snr)} dB`).join(', ') : '')
      + (l.stopped ? (EN ? ' (stopped)' : ' (abgebrochen)') : ''));
    if (s.error) parts.push((EN ? 'error: ' : 'Fehler: ') + I18N.t(s.error));
    return parts.join(' · ');
  }
  // Bänder reihum (1.8.281): wie oft kommt jedes Band dran, und welches danach?
  function bcnPerText(d) {
    const c = d.cfg || {}, p = d.plan || {}, later = p.later || [], n = (p.ncdxf || []).length + later.length;
    if (!later.length) return n > 2 ? (EN ? 'Every round measures all bands; the receiver is busy for that long.' : 'Jede Runde misst alle Bänder; so lange ist der Empfänger belegt.') : '';
    const h = String(Math.round(c.interval_h * n / c.per_round * 10) / 10).replace('.', DS);
    // wann war jedes Band zuletzt dran (1.8.287)? Reihenfolge wie die Bänder, älter als ein Tag mit Datum
    const seen = p.seen || {}, all = (p.ncdxf || []).map(x => x.band).concat(later), order = (d.bands || []).map(b => b.name).filter(b => all.includes(b));
    const last = order.map(b => `${bcnBand(b)} ${seen[b] ? tfmt(seen[b], { date: Date.now() / 1000 - seen[b] > 86400 }) : (EN ? 'not yet' : 'noch nie')}`).join(', ');
    return (EN ? `Taking turns: each band about every ${h} h.` : `Reihum: jedes Band etwa alle ${h} h.`) + (last ? (EN ? ` Last measured: ${last}.` : ` Zuletzt gemessen: ${last}.`) : '');
  }
  function bcnPlanText(d) {
    const p = d.plan; if (!p) return '';
    const out = [];
    if (p.n) {
      const what = [];
      const byDev = {};
      // 1.8.267: Kurzwelle mit dem Stick (Direktabtastung) eigens genannt
      (p.ncdxf || []).forEach(x => { const k = x.direct ? 'rtlsdr_ds' : x.dev; (byDev[k] = byDev[k] || []).push(bcnBand(x.band)); });
      Object.entries(byDev).forEach(([dv, bs]) => what.push(`NCDXF ${bs.join(', ')} (${dv === 'rtlsdr_ds' ? (EN ? 'stick, direct sampling' : 'Stick, Direktabtastung') : bcnDev(dv)})`));
      if (p.pool) what.push((EN ? `${p.pool} ${p.pool === 1 ? 'beacon' : 'beacons'} from the pool` : `${p.pool} ${p.pool === 1 ? 'Bake' : 'Baken'} aus dem Pool`)
        + (p.pi4 ? (EN ? ` (${p.pi4} with PI4, one whole minute each)` : ` (${p.pi4} mit PI4, je eine ganze Minute)`) : ''));
      const run = d.state && d.state.running, on = d.cfg && d.cfg.enabled;                    // 1.8.287: sagen, welche Runde gemeint ist
      out.push((run ? (EN ? 'This round: ' : 'Diese Runde: ') : on ? (EN ? 'Next round: ' : 'Nächste Runde: ') : (EN ? 'A round now: ' : 'Eine Runde jetzt: ')) + what.join(EN ? ' and ' : ' und ') + (EN ? ` · about ${Math.max(1, Math.round(p.est_s / 60))} min` : ` · etwa ${Math.max(1, Math.round(p.est_s / 60))} min`));
      if ((p.later || []).length) out.push((EN ? 'then ' : 'danach ') + p.later.map(bcnBand).join(', '));
    } else out.push(EN ? 'There is nothing to listen to right now.' : 'Gerade wäre nichts zu hören.');
    const by = {};
    (p.skipped || []).forEach(x => (by[x.why] = by[x.why] || []).push(x.what.replace(/^NCDXF (\d+c?m)$/, (m, b) => 'NCDXF ' + bcnBand(b))));
    const sk = Object.entries(by).map(([why, w]) => `${w.join(', ')} – ${I18N.t(why)}`);
    if (sk.length) out.push((EN ? 'Not included: ' : 'Nicht dabei: ') + sk.join('; '));
    // 1.8.277: Antenne am Empfänger passt nicht zu den Bändern (z. B. Scannerantenne auf Kurzwelle)
    (p.ant || []).forEach(x => out.push(EN ? `⚠ ${x.ant || 'the antenna'} on the ${bcnDev(x.dev)} is not made for ${x.bands.map(bcnBand).join(', ')} – little will be heard there` : `⚠ ${x.ant || 'die Antenne'} ${x.dev === 'pmsdr' ? 'an der' : 'am'} ${bcnDev(x.dev)} ist für ${x.bands.map(bcnBand).join(', ')} nicht gedacht – dort kommt wenig an`));
    return out.join(' · ');
  }
  // Stick laut PI4-Baken (1.8.254): Die Baken hängen meist an GPS – ihre Trägerablage ist der Restfehler des Sticks.
  // Nur Anzeige; ab 0,75 ppm mit dem Wert, den die Korrektur dann bekäme (neu = jetzt − Ablage, rtl_sdr nimmt ganze ppm).
  function bcnPpmText(x, set) {
    const v = (x.ppm > 0 ? '+' : '') + String(x.ppm.toFixed(1)).replace('.', DS);
    const base = EN ? `Stick according to the PI4 beacons (${x.days} days, ${x.n} measurements, ${x.beacons} ${x.beacons === 1 ? 'beacon' : 'beacons'}): ${v} ppm off`
      : `Stick laut PI4-Baken (${x.days} Tage, ${x.n} Messungen, ${x.beacons} ${x.beacons === 1 ? 'Bake' : 'Baken'}): ${v} ppm daneben`;
    if (Math.abs(x.ppm) < 0.75) return base + (EN ? ' – fine.' : ' – passt.');
    const nv = set != null ? Math.round(set - x.ppm) : null;
    return base + (EN ? ` – frequency correction ${nv != null ? `from ${set} to ${nv} ppm` : 'adjust'} (System → Devices & network → Devices → stick → Advanced).`
      : ` – Frequenzkorrektur ${nv != null ? `von ${set} auf ${nv} ppm` : 'anpassen'} (System → Geräte & Netz → Geräte → Stick → Erweitert).`);
  }
  // Bakenliste der IARU für die Vorschläge beim Rufzeichen (1.8.245): einmal geholt
  let bcnKnown = null;
  const bcnStatus = st => ({ M: EN ? 'maintenance' : 'Wartung', P: EN ? 'planned' : 'geplant', T: EN ? 'temporarily off' : 'vorübergehend aus',
    X: EN ? 'off the air' : 'außer Betrieb', '?': EN ? 'status unknown' : 'Status unbekannt' })[st] || '';
  const bcnOptVal = b => `${b.call} ${bcnMhz(b.f)}`;
  async function bcnLoadKnown() {
    if (bcnKnown) return;
    try {
      bcnKnown = (await api('/api/beacons/known')).beacons || [];
      $('bcnKnownList').innerHTML = bcnKnown.map(b => `<option value="${esc(bcnOptVal(b))}" label="${esc([bcnBand(b.band), b.loc, b.qth, b.status !== 'O' ? bcnStatus(b.status) : ''].filter(Boolean).join(' · '))}"></option>`).join('');
    } catch (e) { bcnKnown = null; }
  }
  // Pool-Zeile (1.8.247): feste Spalten wie eine Tabelle – Haken, Rufzeichen, MHz, Locator, Hörzeit, 🕒, ✕; darunter
  // klein Band · Entfernung · Ort. Das Zeitfenster steht hinter 🕒 (zeigt es an, wenn gesetzt); die Uhrzeitfelder
  // bleiben im Dokument (versteckt), damit Speichern und Prüfen gleich bleiben. Aufgeklappte Fenster überstehen das
  // Neuzeichnen nach dem Speichern (bcnWinOpen, je Zeile).
  const bcnWinOpen = new Set();
  const bcnWinTxt = e => e.from && e.to ? `🕒<span class="bcn-wintime"> ${e.from}–${e.to}</span>` : '🕒';
  function bcnRowHtml(e, i, dw) {
    const open = bcnWinOpen.has(String(i));
    const meta = [e.band ? `<b class="bcn-bandl">${bcnBand(e.band)}</b>` : '', e.km != null ? `<span class="bcn-kml">${e.km.toLocaleString(EN ? 'en' : 'de')} km</span>` : '',
      e.qth ? `<span class="bcn-qth no-i18n">${esc(e.qth)}</span>` : ''].filter(Boolean).join(' · ');
    return `<div class="pool-row bcn-prow" data-bi="${i}"${i === 'new' ? ' data-qth=""' : ''}>`
      + `<label class="check" title="${EN ? 'listen to this beacon' : 'diese Bake abhören'}"><input type="checkbox" data-bk="on"${e.on ? ' checked' : ''}></label>`
      + `<input type="text" data-bk="call" class="bcn-call no-i18n" value="${esc(e.call || '')}" maxlength="24" spellcheck="false" autocapitalize="characters" autocomplete="off" list="bcnKnownList" placeholder="${EN ? 'call sign' : 'Rufzeichen'}" aria-label="${EN ? 'call sign' : 'Rufzeichen'}">`
      + `<input type="text" data-bk="f" class="pool-f no-i18n" value="${e.f ? bcnMhz(e.f) : ''}" inputmode="decimal" placeholder="MHz" aria-label="${EN ? 'frequency (MHz)' : 'Frequenz (MHz)'}">`
      + `<input type="text" data-bk="loc" class="bcn-loc no-i18n" value="${esc(e.loc || '')}" maxlength="6" placeholder="Locator" spellcheck="false" aria-label="Locator">`
      + `<select data-bk="dwell" aria-label="${EN ? 'listening time' : 'Hörzeit'}" title="${EN ? 'If something is heard, Hesperos goes on listening up to 75 s and looks for the CW ident. PI4: the beacon is heard for one whole minute from the full minute – level in the carrier part, exact carrier offset, search for its PI4 tone sequence' : 'Ist etwas zu hören, hört Hesperos bis 75 s weiter und sucht die CW-Kennung. PI4: die Bake wird eine ganze Minute ab der vollen Minute gehört – Pegel im Trägerteil, genaue Ablage des Trägers, Suche nach ihrer PI4-Tonfolge'}">${dw.map(x => `<option value="${x}"${x === e.dwell && e.mgm !== 'PI4' ? ' selected' : ''}>${x} s</option>`).join('')}<option value="pi4"${e.mgm === 'PI4' ? ' selected' : ''}>PI4</option></select>`
      + `<button type="button" class="btn btn-small bcn-winbtn${e.from && e.to ? ' on' : ''}" data-bk-win aria-expanded="${open}" title="${EN ? 'Time window (UTC): listen only between these times' : 'Zeitfenster (UTC): nur in dieser Zeit abhören'}">${bcnWinTxt(e)}</button>`
      + `<button type="button" class="btn btn-small bcn-del" data-bk-del title="${EN ? 'remove' : 'entfernen'}">✕</button>`
      + `<span class="bcn-meta muted">${meta}</span>`
      + `<span class="pool-win bcn-win"${open ? '' : ' hidden'}><span class="muted">${EN ? 'only between' : 'nur von'}</span><input type="time" data-bk="from" value="${esc(e.from || '')}" aria-label="${EN ? 'from (UTC)' : 'von (UTC)'}">–<input type="time" data-bk="to" value="${esc(e.to || '')}" aria-label="${EN ? 'to (UTC)' : 'bis (UTC)'}"><span class="muted">UTC</span></span>`
      + `<span class="bcn-choice"></span></div>`;
  }
  // Kopfzeile über den Spalten (einmal statt „MHz“/„UTC“ in jeder Zeile)
  const bcnHeadHtml = () => `<div class="bcn-phead muted" aria-hidden="true"><span class="ph-call">${EN ? 'Call sign' : 'Rufzeichen'}</span><span class="ph-f">MHz</span>`
    + `<span class="ph-loc">Locator</span><span class="ph-dw">${EN ? 'Listen' : 'Hörzeit'}</span><span class="ph-meta">${EN ? 'Band · distance · place' : 'Band · Entfernung · Ort'}</span></div>`;
  // Kurzwellenbaken zum Anhaken (1.8.305): die Liste kommt beim Aufklappen, der Haken folgt dem Pool
  // 1.8.307: nach Ländern (alphabetisch in der Sprache der Oberfläche), darin nach Rufzeichen, dann Frequenz
  let bcnHf = null;
  const bcnLand = c => { try { return new Intl.DisplayNames([EN ? 'en' : 'de'], { type: 'region' }).of(c) || c; } catch (e) { return c || (EN ? 'other' : 'sonstige'); } };
  const bcnHfDraw = () => {
    if (!bcnHf || !bcn) return;
    const have = new Set((bcn.pool || []).map(e => `${e.call}|${e.band}`)), cmp = (x, y) => x.localeCompare(y, EN ? 'en' : 'de');
    const lands = [...new Set(bcnHf.map(b => b.land || ''))].map(c => [c, bcnLand(c)]).sort((x, y) => cmp(x[1], y[1]));
    const num = x => x.toLocaleString(EN ? 'en' : 'de'), mon = s => s ? `${s.slice(5)}/${s.slice(0, 4)}` : '–';
    $('bcnHfSum').textContent = EN ? `${bcnHf.filter(b => have.has(`${b.call}|${b.band}`)).length} of ${bcnHf.length} chosen` : `${bcnHf.filter(b => have.has(`${b.call}|${b.band}`)).length} von ${bcnHf.length} gewählt`;
    $('bcnHfList').innerHTML = lands.map(([c, name]) => `<h4 class="bcn-hfb no-i18n">${esc(name)}</h4>` + bcnHf.filter(b => (b.land || '') === c).sort((x, y) => cmp(x.call, y.call) || x.f - y.f).map(b =>
      `<label class="check check-long bcn-hf"><input type="checkbox" data-hf="${esc(b.call)}" data-band="${esc(b.band)}"${have.has(`${b.call}|${b.band}`) ? ' checked' : ''}> <span><b class="no-i18n">${esc(b.call)}</b> · ${bcnBand(b.band)} · <span class="mono-num">${bcnMhz(b.f)}</span> MHz`
      + `<br><small class="muted"><span class="no-i18n">${esc(b.qth)}</span>${b.km != null ? ` · ${num(b.km)} km` : ''}${b.w ? ` · ${num(b.w)} W` : ''}${b.mgm ? ` · ${esc(b.mgm)}` : ''}${b.from ? ` · ${b.from}–${b.to} UTC` : ''} · ${EN ? 'confirmed' : 'bestätigt'} ${mon(b.seen)}</small></span></label>`).join('')).join('');
  };
  function bcnPoolRows(d) {
    const ents = d.pool || [], dw = d.dwells || [20, 30, 60, 90];
    $('bcnPool').innerHTML = ents.length ? bcnHeadHtml() + ents.map((e, i) => bcnRowHtml(e, i, dw)).join('')
      : `<div class="muted bcn-empty">${EN ? 'No beacons yet – add one, paste a list or add the beacons nearby.' : 'Noch keine Bake – eine eintragen, eine Liste einfügen oder die Baken im Umkreis eintragen.'}</div>`;
    if ($('bcnHfBox') && $('bcnHfBox').open) bcnHfDraw();
  }
  // Zurzeit stärker/schwächer als in den sieben Tagen davor (1.8.298), wie auf der Webseite
  const bcnTrTxt = t => t.now == null ? (EN ? 'not heard at the moment, usually it is' : 'zurzeit nicht zu hören, sonst meist')
    : EN ? `now ${bcnDb(t.now)} dB, the seven days before ${bcnDb(t.ref)} dB` : `zurzeit ${bcnDb(t.now)} dB, sieben Tage davor ${bcnDb(t.ref)} dB`;
  const bcnArrow = t => t.dir > 0 ? '↑' : t.dir < 0 ? '↓' : '→';
  const bcnTrend = t => t ? `<span class="bcn-tr${t.dir ? '' : ' same'}" title="${bcnTrTxt(t)}">${bcnArrow(t)}</span>` : '';
  // Rufzeichen erkannt (1.8.299), wie auf der Webseite: „CW ✓“/„PI4 ✓“, sonst graues „CW“/„PI4“ (gehört, aber nicht belegt)
  const bcnId = x => !x ? '' : [['PI4', x.pi4], ['CW', x.cw]].filter(k => k[1]).map(([k, [f, n]]) => ` <span class="bcn-id${f ? ' ok' : ''}" title="${f
    ? (EN ? `Call sign decoded in ${f} of ${n} measurements` : `Rufzeichen in ${f} von ${n} Messungen erkannt`) : (EN ? `Call sign not decoded yet (${n} measurement${n === 1 ? '' : 's'})` : `Rufzeichen noch nicht erkannt (${n} Messung${n === 1 ? '' : 'en'})`)}">${k}${f ? ' ✓' : ''}</span>`).join('');
  function bcnCell(x) {
    if (!x || !x.n) return '<td class="bcn-cell bcn-0">–</td>';
    return `<td class="bcn-cell ${bcnCls(x)}"><b>${x.heard ? bcnDb(x.mean) : '·'}${bcnTrend(x.trend)}</b><small>${x.heard}/${x.n}</small></td>`;
  }
  function renderBeacons(force) {
    const d = bcn; if (!d) return;
    const c = d.cfg || {}, s = d.state || {};
    if (document.activeElement !== $('bcnOn')) $('bcnOn').checked = !!c.enabled;
    if (document.activeElement !== $('bcnIv')) $('bcnIv').value = String(c.interval_h || 2);
    $('bcnNcdxf').checked = c.ncdxf !== false;
    $('bcnBands').hidden = $('bcnPerRow').hidden = c.ncdxf === false;
    if (document.activeElement !== $('bcnPer')) $('bcnPer').value = String(c.per_round != null ? c.per_round : 2);
    $('bcnPerHint').textContent = bcnPerText(d);
    $('bcnBands').innerHTML = d.bands.map(b => `<button type="button" class="chip${(c.bands || []).includes(b.name) ? ' on' : ''}" data-bb="${b.name}" aria-pressed="${(c.bands || []).includes(b.name)}">${bcnBand(b.name)} <small>${String((b.hz / 1e6).toFixed(3)).replace('.', DS)}</small></button>`).join('');
    const rk = JSON.stringify([d.pool || [], d.dwells || []]);
    if (force) { bcnRowsKey = rk; redrawKeepFocus($('bcnPool'), 'data-bi', 'data-bk', () => bcnPoolRows(d)); }   // nach dem Speichern immer
    else if (rk !== bcnRowsKey && !$('bcnPool').querySelector('[data-bi="new"]') && !(document.activeElement && document.activeElement.closest && document.activeElement.closest('#bcnPool'))) { bcnRowsKey = rk; bcnPoolRows(d); }
    const np = (d.pool || []).length, on = (d.pool || []).filter(e => e.on).length;
    $('bcnClear').hidden = !np;
    $('bcnPoolSum').textContent = np ? (EN ? `· ${on} of ${np} on (max. ${d.max_entries || 40})` : `· ${on} von ${np} an (höchstens ${d.max_entries || 40})`) : '';
    if (document.activeElement !== $('bcnRadius')) {
      $('bcnRadius').innerHTML = (d.radii || [200]).map(r => `<option value="${r}"${r === c.radius_km ? ' selected' : ''}>${r} km</option>`).join('');
    }
    $('bcnNear').title = d.has_loc === false ? (EN ? 'Enter your own locator first (Settings → Station)' : 'Erst den eigenen Locator eintragen (Einstellungen → Station)')
      : (EN ? `From the IARU Region 1 beacon list (${d.list_n || 0} operational), computed on the Pi` : `Aus der Bakenliste der IARU Region 1 (${d.list_n || 0} in Betrieb), gerechnet auf dem Pi`);
    $('bcnPlan').textContent = bcnPlanText(d);
    // 1.8.272: Funkgerät fehlt und seine Bänder bleiben draußen → wie man es anschließt und einstellt
    $('bcnTrxHint').hidden = !(d.trx_why && /^Funkgerät nicht /.test(d.trx_why) && ((d.plan && d.plan.skipped) || []).some(x => /^NCDXF/.test(x.what)));
    $('bcnState').textContent = bcnStateText(d);
    $('bcnPpm').hidden = !d.pi4_ppm;
    if (d.pi4_ppm) $('bcnPpm').textContent = bcnPpmText(d.pi4_ppm, d.ppm_set);
    $('bcnRun').hidden = !!s.running; $('bcnStop').hidden = !s.running;
    $('bcnSum').textContent = s.running ? (s.paused ? (EN ? '· paused' : '· pausiert') : (EN ? '· running' : '· läuft')) : c.enabled ? (EN ? `· every ${c.interval_h} h` : `· alle ${c.interval_h} h`) : '';
    const months = d.months && d.months.length ? d.months : [d.month];
    if (!months.includes(d.month)) months.unshift(d.month);
    $('bcnMonth').innerHTML = months.map(m => `<option value="${m}"${m === d.month ? ' selected' : ''}>${bcnMonLabel(m)}</option>`).join('');
    $('bcnCsv').href = '/api/beacons.csv?month=' + d.month;
    $('bcnCsvDays').href = `/api/beacons.csv?month=${d.month}&days=1${EN ? '&en=1' : ''}`;
    const wb = d.web || {};
    $('bcnWeb').hidden = !wb.on; $('bcnWebState').hidden = !(wb.on && wb.last) && !(wb.want && !wb.on);
    $('bcnWebState').classList.toggle('warn-text', !!(wb.want && !wb.on) || !!(wb.on && wb.last && !wb.last.ok));   // 1.8.250: nicht geschickt = Warnung
    if (wb.want && !wb.on) {                                   // Haken an, aber Zugang unvollständig (1.8.248): sagen, was fehlt
      const lbl = { url: EN ? 'address' : 'Adresse', user: EN ? 'user' : 'Benutzer', app_password: EN ? 'application password' : 'Anwendungspasswort' };
      const miss = (wb.missing || []).map(k => lbl[k] || k).join(', ');
      $('bcnWebState').textContent = EN ? `Beacons to the website: ${miss || 'access'} missing (Settings → Services & sharing → Website (WordPress))`
        : `Baken auf die Webseite: es fehlt ${miss || 'der Zugang'} (Einstellungen → Dienste & Teilen → Webseite (WordPress))`;
    } else if (wb.on && wb.last) {
      const l = wb.last, mo = bcnMonLabel(l.month);
      $('bcnWebState').textContent = l.ok ? (EN ? `Website: ${mo} sent ${tfmt(l.t)}` : `Webseite: ${mo} geschickt ${tfmt(l.t)}`)
        : (EN ? `Website: ${mo} not sent (${String(l.error || '').replace(/^(HTTP \d+: )?(.*)$/, (x, a, b) => (a || '') + I18N.t(b))}) – again after the next round` : `Webseite: ${mo} nicht geschickt (${l.error || ''}) – nach der nächsten Runde wieder`);
    }
    // NCDXF-Matrix
    const bands = d.bands.map(b => b.name), mx = d.matrix || {};
    const ncData = d.beacons.some(b => mx[b.call]);
    $('bcnNcWrap').hidden = c.ncdxf === false && !ncData;
    // Tabellen nur neu zeichnen, wenn sich ihr Inhalt ändert (1.8.246): während einer Runde fragt die Seite alle 5 s
    // nach – vorher wurden dabei jedes Mal beide Tabellen neu gebaut, offene Details zeigten kurz „lade …“ und die
    // Seite hüpfte. Jetzt ändern sich dann nur Statuszeile und Kopf; neue Messwerte bauen die Tabellen neu, offene
    // Details behalten dabei ihren Inhalt und werden im Hintergrund aufgefrischt.
    const tabKey = JSON.stringify([d.month, mx, d.beacons, d.pool, bands, c.ncdxf, bcnOpen, EN]);
    const redraw = !!force || tabKey !== bcnTabKey;
    const oldDet = redraw && bcnOpen ? [...$('panel-bcnlist').querySelectorAll('tr.bcn-detail')].find(r => r.dataset.bcd === bcnOpen) : null;
    const keep = oldDet && !oldDet.querySelector('.bcn-loading') ? oldDet.firstElementChild.innerHTML : '';
    bcnTabKey = tabKey;
    const head = `<thead><tr><th>${EN ? 'Beacon' : 'Bake'}</th>${bands.map(b => `<th>${bcnBand(b)}</th>`).join('')}</tr></thead>`;
    const detRow = (call, n) => bcnOpen === call ? `<tr class="bcn-detail" data-bcd="${call}"><td colspan="${n}">${keep || `<p class="muted bcn-loading">${EN ? 'loading …' : 'lade …'}</p>`}</td></tr>` : '';
    const rows = d.beacons.map(b => {
      const m = mx[b.call] || {};
      return `<tr class="bcn-row${b.off ? ' off' : ''}" data-bc="${b.call}"><td><b class="no-i18n">${b.call}</b><small class="no-i18n">${esc(b.place)} · ${esc(EN ? b.country_en : b.country)}${b.off ? (EN ? ' · off the air' : ' · außer Betrieb') : ''}</small></td>${bands.map(bd => bcnCell(m[bd])).join('')}</tr>`
        + detRow(b.call, bands.length + 1);
    }).join('');
    if (redraw) $('bcnMatrix').innerHTML = head + '<tbody>' + rows + '</tbody>';
    // Pool-Baken (und Baken mit Messungen in diesem Monat, die nicht mehr im Pool stehen)
    const nc = new Set(d.beacons.map(b => b.call)), seen = new Set(), prow = [];
    (d.pool || []).forEach(e => { const k = e.call + '|' + e.band; if (!seen.has(k)) { seen.add(k); prow.push(Object.assign({ inPool: true }, e)); } });
    Object.entries(mx).forEach(([call, bs]) => { if (nc.has(call)) return; Object.keys(bs).forEach(band => { const k = call + '|' + band; if (!seen.has(k)) { seen.add(k); prow.push({ call, band, inPool: false }); } }); });
    prow.sort((a, b) => (a.f || 0) - (b.f || 0) || a.call.localeCompare(b.call));
    $('bcnPoolWrap').hidden = !prow.length;
    const opened = new Set();
    if (redraw) $('bcnPoolTab').innerHTML = prow.length ? `<thead><tr><th>${EN ? 'Pool beacon' : 'Bake aus dem Pool'}</th><th>${EN ? 'Band' : 'Band'}</th><th>${EN ? 'Month' : 'Monat'}</th></tr></thead><tbody>`
      + prow.map(e => {
        const first = !opened.has(e.call); opened.add(e.call);
        const sub = [e.qth, e.km != null ? `${e.km.toLocaleString(EN ? 'en' : 'de')} km` : '', e.inPool ? '' : (EN ? 'no longer in the pool' : 'nicht mehr im Pool')].filter(Boolean).join(' · ');
        return `<tr class="bcn-row${e.inPool ? '' : ' off'}" data-bc="${e.call}"><td><b class="no-i18n">${e.call}</b>${bcnId((mx[e.call] || {})[e.band])}${sub ? `<small class="no-i18n">${esc(sub)}</small>` : ''}</td><td>${bcnBand(e.band)}${e.f ? `<small class="no-i18n">${bcnMhz(e.f)}</small>` : ''}</td>${bcnCell((mx[e.call] || {})[e.band])}</tr>`
          + (first ? detRow(e.call, 3) : '');
      }).join('') + '</tbody>' : '';
    // Kopfzeile der Bakenliste (1.8.246, eigene Karte): Monat und wie viele der gezeigten Baken gehört wurden –
    // steht auch bei zugeklappter Karte da
    const shown = new Set([...($('bcnNcWrap').hidden ? [] : d.beacons.map(b => b.call)), ...prow.map(e => e.call)]);
    const heard = [...shown].filter(k => Object.values(mx[k] || {}).some(x => x && x.heard)).length;
    $('bcnListSum').textContent = `· ${bcnMonLabel(d.month)}` + (shown.size ? (EN ? ` · ${heard} of ${shown.size} heard` : ` · ${heard} von ${shown.size} gehört`) : '');
    if (bcnOpen && redraw) bcnDetail(bcnOpen);
  }
  async function bcnDetail(call) {
    const tr = [...$('panel-bcnlist').querySelectorAll('tr.bcn-detail')].find(r => r.dataset.bcd === call), td = tr && tr.firstElementChild;
    if (!td || !bcn) return;
    let x;
    try { x = await api(`/api/beacons/detail?call=${encodeURIComponent(call)}&month=${bcn.month}`); } catch (e) { td.innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
    const b = bcn.beacons.find(y => y.call === call), pe = (bcn.pool || []).filter(y => y.call === call);
    let head;
    if (b) head = `<b class="no-i18n">${call}</b> – <span class="no-i18n">${esc(b.place || '')}</span>, ${esc(EN ? b.country_en : b.country)} · Locator <span class="no-i18n">${b.loc}</span>`
      + (b.km != null ? ` · ${b.km.toLocaleString(EN ? 'en' : 'de')} km · ${EN ? 'bearing' : 'Richtung'} ${b.az}°` : '')
      + (b.off ? (EN ? ' · off the air according to NCDXF' : ' · laut NCDXF außer Betrieb') : '');
    else {
      const e = pe[0] || {};
      head = `<b class="no-i18n">${call}</b>` + (e.qth ? ` – <span class="no-i18n">${esc(e.qth)}</span>` : '') + (e.loc ? ` · Locator <span class="no-i18n">${esc(e.loc)}</span>` : '')
        + (e.km != null ? ` · ${e.km.toLocaleString(EN ? 'en' : 'de')} km · ${EN ? 'bearing' : 'Richtung'} ${e.az}°` : '')
        + (pe.length ? ' · ' + pe.map(y => `${bcnMhz(y.f)} MHz`).join(', ') : (EN ? ' · no longer in the pool' : ' · nicht mehr im Pool'));
    }
    const bandHtml = Object.entries(x.bands || {}).map(([band, v]) => {
      const days = v.days || [], hd = days.reduce((a, y) => a + (y.heard || 0), 0), n = days.reduce((a, y) => a + (y.n || 0), 0);
      const means = days.filter(y => y.mean != null).map(y => y.mean), best = (bcn.matrix[call] || {})[band] || {};
      const avg = means.length ? means.reduce((a, y) => a + y, 0) / means.length : null;
      const hours = Array.from({ length: 24 }, (_, h) => {
        const o = (v.hours || {})[h];
        const a = o && o.heard ? Math.min(1, 0.15 + (o.mean || 0) / 30) : 0;
        return `<span title="${pad(h)} UTC: ${o ? (o.heard ? bcnDb(o.mean) + ' dB, ' : '') + `${o.heard}/${o.n}` : '–'}"${a ? ` style="background:rgba(46,160,67,${a.toFixed(2)})"` : ''}></span>`;
      }).join('');
      // Letzte 24 Stunden (1.8.298): je Stunde ein Balken, rechts die laufende
      let h24Html = '';
      if (x.h24_end && (v.h24 || []).length) {
        const end = Math.floor(x.h24_end / 3600) * 3600, by = new Map(v.h24.map(y => [y[0], y])), vals = v.h24.filter(y => y[1] != null).map(y => y[1]), top = Math.max(10, ...vals);
        const hb = Array.from({ length: 24 }, (_, i) => { const t = end - (23 - i) * 3600, y = by.get(t), dt = new Date(t * 1000).toISOString();
          return `<span class="bcn-day${y ? ' on' : ''}" title="${dt.slice(0, 10)} ${dt.slice(11, 13)} UTC: ${y ? `${y[1] != null ? bcnDb(y[1]) + ' dB · ' : ''}${y[2]}/${y[3]}` : (EN ? 'no measurement' : 'keine Messung')}">`
            + (y ? `<i style="height:${y[1] != null ? Math.max(3, Math.round(y[1] / top * 46)) : 1}px${y[1] == null ? ';opacity:.25' : ''}"></i>` : '') + `<small>${Number(dt.slice(11, 13))}</small></span>`; }).join('');
        const lo = Math.min(...vals), hi = Math.max(...vals), tr = best.trend;
        h24Html = `<div class="hint">${EN ? 'Last 24 hours (UTC)' : 'Letzte 24 Stunden (UTC)'}${vals.length ? ` · ${vals.length > 1 ? `${bcnDb(lo)} ${EN ? 'to' : 'bis'} ${bcnDb(hi)}` : bcnDb(lo)} dB` : (EN ? ' · not heard' : ' · nicht gehört')}</div>`
          + `<div class="bcn-days-w"><div class="bcn-days bcn-h24">${hb}</div></div>` + (tr ? `<div class="hint">${bcnArrow(tr)} ${bcnTrTxt(tr)}</div>` : '');
      }
      const maxm = Math.max(30, ...means);
      // Tagesmittel auf der Monatsachse (1.8.296, wie auf der Webseite): jeder Balken über seinem Tag, Tage ohne Messung leer
      const ym = days.length ? days[0].day.slice(0, 7) : '', dayN = ym ? new Date(Date.UTC(+ym.slice(0, 4), +ym.slice(5, 7), 0)).getUTCDate() : 0, byDay = new Map(days.map(y => [y.day, y]));
      const bars = Array.from({ length: dayN }, (_, i) => { const d = `${ym}-${pad(i + 1)}`, y = byDay.get(d);
        return `<span class="bcn-day${y ? ' on' : ''}" title="${d}: ${y ? `${y.mean != null ? bcnDb(y.mean) + ' dB · ' : ''}${y.heard}/${y.n}` : (EN ? 'no measurement' : 'keine Messung')}">`
          + (y ? `<i style="height:${y.mean != null ? Math.max(3, Math.round(y.mean / maxm * 34)) : 1}px${y.mean == null ? ';opacity:.25' : ''}"></i>` : '') + `<small>${i + 1}</small></span>`; }).join('');
      const last = v.last_heard ? (EN ? `last heard ${tfmt(v.last_heard.t)} (${bcnDb(v.last_heard.snr)} dB)` : `zuletzt gehört ${tfmt(v.last_heard.t)} (${bcnDb(v.last_heard.snr)} dB)`) : (EN ? 'not heard yet' : 'noch nicht gehört');
      const kind = r => r.keyed == null || b || r.mgm === 'PI4' ? '' : r.keyed ? (EN ? ' keyed' : ' getastet') : (EN ? ' carrier' : ' Träger');
      const hz1 = h => `${h > 0 ? '+' : ''}${String((Math.round(h * 10) / 10).toFixed(1)).replace('.', DS)} Hz`;
      const off = r => r.mgm === 'PI4' ? (r.heard && r.off_hz != null ? ' ' + hz1(r.off_hz) : '') : (r.dev === 'rtlsdr' || r.dev === 'pmsdr') && r.heard && r.tone ? ` ${r.tone > 0 ? '+' : ''}${Math.round(r.tone)} Hz` : '';
      const p4st = c => `⚠ ${PI4ST[c] ? (EN ? PI4ST[c][1] : PI4ST[c][0]) : esc(c)}`;   // 1.8.257: Zustandsmeldung
      const p4 = r => r.mgm !== 'PI4' ? '' : r.pi4 != null ? ` · PI4 ${bcnDb(r.pi4)} dB${r.pi4_msg === 'loc' ? (EN ? ' (locator)' : ' (Locator)') : ''}`
        : r.pi4_msg ? ` · PI4 ${p4st(r.pi4_msg)}` : ' · PI4 –';
      const recent = (v.recent || []).slice(0, 6).map(r => `${tfmt(r.t, { date: false })} ${r.heard ? bcnDb(r.snr) + ' dB' + kind(r) + off(r) + (r.cw ? ' CW ✓' : '') : '–'}${p4(r)}`).join(' · ');
      const pi = v.pi4, piLine = pi ? `<div class="hint">${EN ? `PI4 (tone sequence of ${esc(call)} found): ${pi.found} of ${pi.n}` : `PI4 (Tonfolge von ${esc(call)} gefunden): ${pi.found} von ${pi.n}`}`
        + (pi.loc ? (EN ? ` (${pi.loc} of them by the locator)` : ` (davon ${pi.loc} über den Locator)`) : '')
        + (pi.best != null ? (EN ? ` · best ${bcnDb(pi.best)} dB` : ` · bestes ${bcnDb(pi.best)} dB`) : '')
        + (pi.last ? (EN ? ` · last ${tfmt(pi.last.t)}` : ` · zuletzt ${tfmt(pi.last.t)}`) : '') + (EN ? ' · dB in 2.5 kHz like WSJT' : ' · dB in 2,5 kHz wie bei WSJT') + '</div>'
        + ((pi.status || []).length ? `<div class="hint warn-text">${EN ? 'PI4: the beacon reports ' : 'PI4: Bake meldet '}${pi.status.map(x => `${p4st(x.code)} (/ ${esc(x.code)}) ${tfmt(x.t)}`).join(' · ')}</div>` : '') : '';
      const cw = v.cw, cwLine = cw ? `<div class="hint">${EN ? `CW: call sign ${esc(call)} decoded in ${cw.found} of ${cw.n} heard measurements` : `CW: Rufzeichen ${esc(call)} in ${cw.found} von ${cw.n} gehörten Messungen erkannt`}`
        + (cw.wpm ? (EN ? ` · ${cw.wpm} wpm` : ` · ${cw.wpm} WpM`) : '') + (cw.last ? (EN ? ` · last ${tfmt(cw.last)}` : ` · zuletzt ${tfmt(cw.last)}`) : '') + '</div>' : '';
      return `<div class="bcn-band"><b>${bcnBand(band)}</b> · ${avg != null ? (EN ? `mean ${bcnDb(avg)} dB` : `Mittel ${bcnDb(avg)} dB`) : (EN ? 'no mean' : 'kein Mittel')}`
        + (best.best != null ? (EN ? ` · best ${bcnDb(best.best)} dB` : ` · bestes ${bcnDb(best.best)} dB`) : '')
        + (EN ? ` · heard ${hd} of ${n}` : ` · gehört ${hd} von ${n}`) + ` · ${last}`
        + h24Html + `<div class="hint">${EN ? 'Hours (UTC) 0 … 23, mean of the month' : 'Stunden (UTC) 0 … 23, Mittel des Monats'}</div><div class="bcn-hours">${hours}</div>`
        + (days.length ? `<div class="hint">${EN ? 'Daily means' : 'Tagesmittel'}</div><div class="bcn-days-w"><div class="bcn-days" style="grid-template-columns:repeat(${dayN},minmax(0,1fr))">${bars}</div></div>` : '')
        + cwLine + piLine + (recent ? `<div class="hint">${EN ? 'Latest: ' : 'Zuletzt: '}${recent}</div>` : '') + '</div>';
    }).join('') || `<p class="muted">${EN ? 'No measurements in this month yet.' : 'In diesem Monat noch keine Messungen.'}</p>`;
    td.innerHTML = `<div class="bcn-dhead"><div>${head}</div><button type="button" class="btn btn-small" data-bcclose title="${EN ? 'close the details' : 'Details schließen'}">${EN ? '▲ collapse' : '▲ zuklappen'}</button></div>${bandHtml}<div class="actions"><a class="btn btn-small" href="/api/beacons.csv?month=${bcn.month}&call=${encodeURIComponent(call)}" download>↓ CSV</a>`
      + `<button type="button" class="btn btn-small" data-bcsend="${call}">✉ ${EN ? 'to the mailbox' : 'ans Postfach'}</button></div>`;
  }
  const bcnSave = async (body, msg) => {
    try { bcn = await post('/api/beacons', Object.assign({ action: 'settings' }, body)); renderBeacons(true); note($('bcnNote'), msg || (EN ? '✓ saved' : '✓ gespeichert')); }
    catch (e) { note($('bcnNote'), bcnErr(e), true); bcnRowsKey = ''; loadBeacons(); }
  };
  $('bcnOn').addEventListener('change', e => bcnSave({ enabled: e.target.checked }));
  $('bcnIv').addEventListener('change', e => bcnSave({ interval_h: Number(e.target.value) }));
  $('bcnPer').addEventListener('change', e => bcnSave({ per_round: Number(e.target.value) }));
  $('bcnNcdxf').addEventListener('change', e => bcnSave({ ncdxf: e.target.checked }));
  $('bcnRadius').addEventListener('change', e => bcnSave({ radius_km: Number(e.target.value) }));
  $('bcnBands').addEventListener('click', e => {
    const b = e.target.closest('[data-bb]'); if (!b || !bcn) return;
    const cur = new Set(bcn.cfg.bands); cur.has(b.dataset.bb) ? cur.delete(b.dataset.bb) : cur.add(b.dataset.bb);
    if (!cur.size) { note($('bcnNote'), EN ? 'At least one band' : 'Mindestens ein Band', true); return; }
    bcnSave({ bands: bcn.bands.map(x => x.name).filter(x => cur.has(x)) });
  });
  const bcnRowOk = r => r.dataset.bi !== 'new' || (r.querySelector('[data-bk="call"]').value.trim() && r.querySelector('[data-bk="f"]').value.trim());
  const bcnCollect = () => [...document.querySelectorAll('#bcnPool .bcn-prow')].filter(bcnRowOk).map(r => {
    const g = k => r.querySelector(`[data-bk="${k}"]`), old = r.dataset.bi === 'new' ? {} : (bcn.pool || [])[Number(r.dataset.bi)] || {};
    const pi4 = g('dwell').value === 'pi4';                  // PI4 (1.8.254): Betriebsart statt Hörzeit – immer eine Minute
    return { on: g('on').checked, call: g('call').value.trim().toUpperCase(), f: g('f').value.trim(), loc: g('loc').value.trim(),
      dwell: pi4 ? 60 : Number(g('dwell').value), mgm: pi4 ? 'PI4' : '', from: g('from').value, to: g('to').value, qth: r.dataset.qth != null ? r.dataset.qth : old.qth || '' };
  });
  // Rufzeichen eingegeben (1.8.245): Frequenz, Locator, Ort und Hörzeit aus der Bakenliste der IARU
  const bcnHz = v => { const x = parseFloat(String(v).replace(',', '.')); return !x ? 0 : x <= 1766.5 ? x * 1e6 : x < 2e6 ? x * 1e3 : x; };
  function bcnApply(r, b, keepF) {
    const g = k => r.querySelector(`[data-bk="${k}"]`);
    g('call').value = b.call;
    if (!keepF || !g('f').value.trim()) g('f').value = bcnMhz(b.f);
    g('loc').value = b.loc || '';
    if (b.mgm === 'PI4') g('dwell').value = 'pi4';
    else if ([...g('dwell').options].some(o => Number(o.value) === b.dwell)) g('dwell').value = String(b.dwell);
    r.dataset.qth = b.qth || '';
    r.querySelector('.bcn-choice').innerHTML = '';
  }
  function bcnCallChanged(r) {                               // → true: speichern; false: erst Band oder Frequenz
    const inp = r.querySelector('[data-bk="call"]'), fIn = r.querySelector('[data-bk="f"]'), isNew = r.dataset.bi === 'new';
    const call = inp.value.trim().toUpperCase(); inp.value = call;
    const old = isNew ? null : (bcn.pool || [])[Number(r.dataset.bi)];
    if (!call || (old && old.call === call)) return true;
    const cand = (bcnKnown || []).filter(b => b.call.split('/')[0] === call.split('/')[0]);
    if (!cand.length) {
      if (!fIn.value.trim()) { note($('bcnNote'), EN ? `${call} is not in the beacon list – please add the frequency` : `${call} steht nicht in der Bakenliste – bitte die Frequenz dazu`, true); return false; }
      return true;
    }
    const typed = isNew ? bcnHz(fIn.value) : 0, cur = old ? old.f : typed;
    const op = cand.filter(b => b.status === 'O');
    const pick = cand.length === 1 ? cand[0] : (cur && cand.find(b => Math.abs(b.f - cur) / b.f < 0.05)) || (op.length === 1 ? op[0] : null);
    if (pick) { bcnApply(r, pick, isNew); return true; }
    r.querySelector('.bcn-choice').innerHTML = cand.map(b => `<button type="button" class="btn btn-small" data-bpick="${b.f}" title="${esc(bcnMhz(b.f) + ' MHz' + (b.status !== 'O' ? ' · ' + bcnStatus(b.status) : ''))}">${bcnBand(b.band)}${b.status !== 'O' ? '*' : ''}</button>`).join('');
    note($('bcnNote'), EN ? `${call} is on several bands – pick one in the row` : `${call} steht auf mehreren Bändern – in der Zeile eins wählen`);
    return false;
  }
  $('bcnPool').addEventListener('input', e => {             // Vorschlag gewählt: „Rufzeichen MHz“
    if (e.target.dataset.bk !== 'call' || !bcnKnown) return;
    const b = bcnKnown.find(x => bcnOptVal(x) === e.target.value.trim());
    if (!b) return;
    const r = e.target.closest('.bcn-prow');
    bcnApply(r, b, false);
    bcnSave({ entries: bcnCollect() }, EN ? `✓ ${b.call} ${bcnMhz(b.f)} MHz` : `✓ ${b.call} ${bcnMhz(b.f)} MHz`);
  });
  $('bcnPool').addEventListener('change', e => {
    const r = e.target.closest('.bcn-prow'); if (!r) return;
    const k = e.target.dataset.bk;
    if (k === 'from' || k === 'to') {                         // Zeitfenster: erst speichern, wenn beide da oder beide leer
      const a = r.querySelector('[data-bk="from"]').value, b = r.querySelector('[data-bk="to"]').value;
      if (!a !== !b) return;
    }
    if (k === 'call' && bcnKnown && bcnKnown.some(x => bcnOptVal(x) === e.target.value.trim())) return;   // schon über „input“
    if (k === 'call' && !bcnCallChanged(r)) return;
    if (!bcnRowOk(r)) return;                                 // neue Zeile: erst mit Rufzeichen und Frequenz
    bcnSave({ entries: bcnCollect() });
  });
  $('bcnPool').addEventListener('click', e => {
    const pk = e.target.closest('[data-bpick]');
    if (pk) {                                                 // Band gewählt
      const r = pk.closest('.bcn-prow'), call = r.querySelector('[data-bk="call"]').value.trim().toUpperCase();
      const b = (bcnKnown || []).find(x => x.call.split('/')[0] === call.split('/')[0] && x.f === Number(pk.dataset.bpick));
      if (b) { bcnApply(r, b, false); bcnSave({ entries: bcnCollect() }); }
      return;
    }
    const wb = e.target.closest('[data-bk-win]');
    if (wb) {                                                 // Zeitfenster auf/zu (1.8.247)
      const r = wb.closest('.bcn-prow'), box = r.querySelector('.bcn-win'), open = box.hidden;
      box.hidden = !open; wb.setAttribute('aria-expanded', String(open));
      if (open) { bcnWinOpen.add(r.dataset.bi); r.querySelector('[data-bk="from"]').focus(); } else bcnWinOpen.delete(r.dataset.bi);
      return;
    }
    if (!e.target.closest('[data-bk-del]')) return;
    bcnWinOpen.clear();
    const r = e.target.closest('.bcn-prow');
    if (r.dataset.bi === 'new') { r.remove(); if (!$('bcnPool').querySelector('.bcn-prow')) bcnPoolRows(bcn); return; }
    const all = bcnCollect(); all.splice([...document.querySelectorAll('#bcnPool .bcn-prow')].filter(bcnRowOk).indexOf(r), 1);
    bcnSave({ entries: all }, EN ? '✓ removed' : '✓ entfernt');
  });
  const bcnAddText = r => {
    const parts = [];
    if (r.found != null) parts.push(EN ? `${r.found} operational within ${r.radius} km` : `${r.found} in Betrieb im Umkreis von ${r.radius} km`);
    parts.push(EN ? `${r.added} added` : `${r.added} eingetragen`);
    if (r.dup) parts.push(EN ? `${r.dup} already there` : `${r.dup} schon da`);
    if (r.full) parts.push(EN ? `no room for ${r.full} (max. ${bcn.max_entries || 40})` : `kein Platz für ${r.full} (höchstens ${bcn.max_entries || 40})`);
    const er = (r.errors || []).map(x => (EN ? `line ${x.line}: ` : `Zeile ${x.line}: `) + I18N.t(x.why));
    if (r.n_errors > er.length) er.push('…');
    return (r.added ? '✓ ' : '') + parts.join(' · ') + (er.length ? ' · ' + er.join('; ') : '');
  };
  const bcnPost = async (body, radius) => {
    try {
      const r = await post('/api/beacons', body); bcn = r; renderBeacons(true);
      note($('bcnNote'), bcnAddText(Object.assign({ radius }, r)), !r.added && (r.n_errors || r.found === 0));
      return r;
    } catch (e) { note($('bcnNote'), bcnErr(e), true); return null; }
  };
  $('bcnClear').addEventListener('click', () => {
    const n = ((bcn && bcn.pool) || []).length; if (!n) return;
    if (!confirm(EN ? `Remove all ${n} beacons from the pool? The measurements stay.` : `Alle ${n} Baken aus dem Pool löschen? Die Messungen bleiben.`)) return;
    bcnWinOpen.clear();
    bcnSave({ entries: [] }, EN ? '✓ pool cleared' : '✓ Pool geleert');
  });
  $('bcnAdd').addEventListener('click', () => {             // neue Zeile oben, Cursor im Rufzeichen (1.8.245)
    if (!bcn) return;
    let r = $('bcnPool').querySelector('[data-bi="new"]');
    if (!r) {
      const ph = $('bcnPool').querySelector('.bcn-empty'); if (ph) ph.remove();
      if (!$('bcnPool').querySelector('.bcn-phead')) $('bcnPool').insertAdjacentHTML('afterbegin', bcnHeadHtml());
      $('bcnPool').querySelector('.bcn-phead').insertAdjacentHTML('afterend', bcnRowHtml({ on: true, dwell: 30 }, 'new', bcn.dwells || [20, 30, 60, 90]));
      r = $('bcnPool').querySelector('[data-bi="new"]');
    }
    bcnLoadKnown();
    r.querySelector('[data-bk="call"]').focus();
  });
  $('bcnHfBox').addEventListener('toggle', async () => {
    if (!$('bcnHfBox').open) return;
    if (!bcnHf) { try { bcnHf = (await api('/api/beacons/hf')).beacons || []; } catch (e) { note($('bcnNote'), bcnErr(e), true); return; } }
    bcnHfDraw();
  });
  $('bcnHfList').addEventListener('change', async e => {
    const c = e.target; if (!c.dataset.hf) return;
    c.disabled = true;
    try {
      bcn = await post('/api/beacons', { action: 'hf', call: c.dataset.hf, band: c.dataset.band, on: c.checked }); renderBeacons(true);
      note($('bcnNote'), c.checked ? (EN ? `✓ ${c.dataset.hf} is in the pool` : `✓ ${c.dataset.hf} ist im Pool`) : (EN ? `✓ ${c.dataset.hf} removed from the pool` : `✓ ${c.dataset.hf} aus dem Pool genommen`));
    } catch (x) { note($('bcnNote'), bcnErr(x), true); }
    bcnHfDraw();
  });
  $('bcnNear').addEventListener('click', () => { const r = Number($('bcnRadius').value); bcnPost({ action: 'nearby', radius_km: r }, r); });
  $('bcnPasteGo').addEventListener('click', async () => {
    const t = $('bcnPaste').value; if (!t.trim()) return;
    const r = await bcnPost({ action: 'paste', text: t });
    if (r && r.added && !r.n_errors) $('bcnPaste').value = '';
  });
  $('bcnMonth').addEventListener('change', e => { bcnOpen = null; loadBeacons(e.target.value); });
  $('bcnRun').addEventListener('click', async () => {
    try { bcn = await post('/api/beacons', { action: 'run' }); renderBeacons(); note($('bcnNote'), EN ? `✓ round starts at ${tfmt(bcn.state.t0, { date: false })}` : `✓ Runde beginnt um ${tfmt(bcn.state.t0, { date: false })}`); loadBeacons(); }
    catch (e) { note($('bcnNote'), bcnErr(e), true); }
  });
  $('bcnStop').addEventListener('click', async () => {
    try { bcn = await post('/api/beacons', { action: 'stop' }); renderBeacons(); note($('bcnNote'), EN ? 'Round is stopping' : 'Runde wird abgebrochen'); setTimeout(() => loadBeacons(), 2000); }
    catch (e) { note($('bcnNote'), bcnErr(e), true); }
  });
  const bcnSend = async call => {
    try { await post('/api/beacons', { action: 'send', month: bcn.month, call: call || '' }); note($('bcnListNote'), EN ? '✓ sent' : '✓ verschickt'); }
    catch (e) { note($('bcnListNote'), bcnErr(e), true); }
  };
  $('bcnSend').addEventListener('click', () => bcnSend(''));
  $('bcnWeb').addEventListener('click', async () => {             // Monat jetzt auf die Webseite (1.8.246)
    note($('bcnListNote'), EN ? 'sending …' : 'schicke …');
    try { bcn = await post('/api/beacons', { action: 'web', month: bcn.month }); renderBeacons(); note($('bcnListNote'), EN ? '✓ on the website' : '✓ auf der Webseite'); }
    catch (e) { note($('bcnListNote'), bcnErr(e), true); loadBeacons(); }
  });
  // Bake auf- oder zuklappen (1.8.246: „▲ zuklappen“ in den Details). Die Zeile der Bake bleibt dabei an ihrer Stelle
  // auf dem Bildschirm – sonst rutschte sie nach langen Details aus dem Bild, wenn die Seite kürzer wurde.
  function bcnToggle(call) {
    const row = tab => tab.querySelector(`tr.bcn-row[data-bc="${call}"]`);
    const tab = [$('bcnMatrix'), $('bcnPoolTab')].find(t => row(t)), r0 = tab && row(tab), top0 = r0 ? r0.getBoundingClientRect().top : null;
    bcnOpen = bcnOpen === call ? null : call;
    renderBeacons();
    const r1 = tab && row(tab);
    if (r1 && top0 != null) { const dy = r1.getBoundingClientRect().top - top0; if (Math.abs(dy) > 1) window.scrollBy(0, dy); }
  }
  const bcnTabClick = e => {
    const sb = e.target.closest('[data-bcsend]'); if (sb) { bcnSend(sb.dataset.bcsend); return; }
    const cl = e.target.closest('[data-bcclose]'); if (cl) { bcnToggle(cl.closest('tr.bcn-detail').dataset.bcd); return; }
    if (e.target.closest('.bcn-detail')) return;
    const r = e.target.closest('[data-bc]'); if (!r) return;
    bcnToggle(r.dataset.bc);
  };
  $('bcnMatrix').addEventListener('click', bcnTabClick);
  $('bcnPoolTab').addEventListener('click', bcnTabClick);
  async function loadSatPasses() {
    const root = $('satPasses'); if (!root) return;
    // die übrigen Satelliten nur, wenn die Überflugliste offen ist und sie gewünscht sind (rechnet der Pi im Hintergrund)
    const oth = $('satOthers').checked && panelOpen('panel-sat');
    try { satData = await api('/api/sat/passes' + (oth ? '?others=1' : '')); } catch (e) { return; }
    if (oth && satData.others_pending && satOtherWait < 5) { satOtherWait++; setTimeout(loadSatPasses, 4000); } else satOtherWait = 0;
    renderSatPasses();
    if ($('ssNext')) renderNextPass();
    if (!document.activeElement || !document.activeElement.dataset || !document.activeElement.dataset.satprio) renderSatPrio();
  }
  // Bedenkzeit nach dem Einschalten/Ändern der Satelliten (der Scheduler startet 60 s lang keinen Überflug)
  let satArmUntil = 0, satArmTimer = null;
  function satArmTick() {
    const left = Math.round(satArmUntil - Date.now() / 1000);
    $('satArm').hidden = !(left > 0 && satData && satData.enabled);
    if (left > 0) {
      $('satArmText').textContent = `Satelliten aktiv in 0:${String(left).padStart(2, '0')} – Auswahl jetzt anpassen, bis dahin wird kein Scan unterbrochen.`;
      if (!satArmTimer) satArmTimer = setInterval(satArmTick, 1000);
    } else if (satArmTimer) { clearInterval(satArmTimer); satArmTimer = null; }
  }
  $('satArmNow').addEventListener('click', async () => { try { await post('/api/sat/arm', {}); satArmUntil = 0; satArmTick(); } catch (e) { toast(e.message); } });
  // Überflugliste: eigenes Einklappen links (alt) entfernt – es gilt das Einklappen rechts wie bei allen Karten.
  // War die Liste eingeklappt, die Karte einmal einklappen (Layout, je Ansicht-Profil).
  try { if (localStorage.getItem('satCollapsed') === '1') { localStorage.removeItem('satCollapsed');
    setTimeout(() => { const p = $('panel-sat'); if (p && !p.classList.contains('folded')) { const b = p.querySelector('.pt-fold'); if (b) b.click(); } }, 500); } } catch (e) { }
  function renderSatPasses() {
    const d = satData; if (!d) return; const root = $('satPasses');
    satArmUntil = d.arm_until || 0; satArmTick();
    const hint = $('satHint');
    const now = Date.now() / 1000;
    const future = (d.passes || []).filter(p => p.los > now);
    $('satPreviewTag').textContent = d.preview ? '· nur Vorschau' : '';
    if (d.preview) hint.textContent = (d.chip
      ? 'Nur Vorschau – gewählt ist die PMSDR (Kurzwelle); aufgenommen wird mit dem RTL-SDR, wenn er gewählt ist.'
      : 'Nur Vorschau – es wird nicht aufgenommen. Zum Aufnehmen unter „Bänder & Betriebsarten“ das Band „Satelliten“ einschalten (Doppler-Korrektur, SSTV und APRS werden dekodiert).')
      + (future.length ? '' : ' In den nächsten 24 h kein Überflug über 10° Höhe (oder kein Locator eingetragen).');
    else {
      const parts = [];
      if (d.problem) parts.push('⚠ ' + d.problem);
      if (!d.nesdr) parts.push('⚠ ' + devName('rtlsdr') + ' nicht angeschlossen – Überflüge werden nur angezeigt.');
      (d.warnings || []).forEach(w => parts.push('⚠ ' + w));
      if (!parts.length) parts.push(future.length ? 'Aufnahme startet 15 s vor dem Aufgang. Überschneiden sich Überflüge, entscheidet die Punktzahl (Priorität, Höhe, Wartezeit, Aktivität – einstellbar unter „Satelliten-Prioritäten“). Passen die Frequenzen in ein Empfangsfenster, werden die Satelliten gemeinsam aufgenommen.' : 'In den nächsten 24 h kein Überflug über 10° Höhe.');
      hint.textContent = parts.join(' ');
    }
    const t = x => tfmt(x, { date: false, label: false });
    const day = x => tday(x);
    const showPast = $('satShowPast').checked, cnt = $('satCount').value, n = cnt === 'all' ? Infinity : Number(cnt) || 5;
    // ausgewählte Satelliten farbig, die übrigen (nur zum Anschauen) dazwischen (1.8.83)
    // übrige Satelliten mit Priorität 0 („nie“) gar nicht erst zeigen – spart Platz (1.8.144); in der Prioritäten-
    // Tabelle bleiben sie, dort lassen sie sich wieder einschalten
    const oth = $('satOthers').checked ? (d.others || []).filter(p => !p.never) : [];
    let list = [...(d.passes || []), ...oth].sort((a, b) => a.aos - b.aos).filter(p => showPast || p.los > now);
    // Anzahl je Richtung: die nächsten n und mit „vergangene zeigen“ die jüngsten n vergangenen (nicht die ältesten)
    list = [...list.filter(p => p.los <= now).slice(-n), ...list.filter(p => p.los > now).slice(0, n)];
    const MHz = id => { const s = (d.satellites || []).find(x => x.id === id); return s && s.center_hz ? (s.center_hz / 1e6).toFixed(3) : id; };
    root.innerHTML = list.map(p => {
      const live = p.aos <= now && p.los > now, past = p.los <= now;
      const ch = p.channels.map(c => MHz(c)).join(' + ');
      const dropped = (p.dropped || []).length ? `<br><small class="muted">nicht gleichzeitig: ${p.dropped.map(MHz).join(', ')}</small>` : '';
      let plan = '';
      if (p.other && p.never) plan = `<span class="muted">${EN ? 'never (priority 0)' : 'nie (Priorität 0)'}</span>`;
      else if (p.other) plan = '<span class="muted">nicht ausgewählt</span>';
      else if (d.preview && !p.result) plan = `<span class="muted">${past ? 'nicht aufgenommen' : 'Vorschau – keine Aufnahme'}</span>`
        + (p.below ? `<br><small class="muted">${esc(p.reason)}</small>` : '');
      else if (p.status === 'joined' && !p.result) plan = `<span class="ok">gemeinsam</span><br><small class="muted">${esc(p.reason)}</small>`;
      else if (p.result) {
        const r = p.result, cls = { done: 'ok', running: 'run', error: 'bad', skipped: 'bad', missed: 'muted', cancelled: 'muted' }[r.state] || '';
        // Signal: höchster Kanalpegel über dem Rauschen – zeigt, ob der Satellit überhaupt zu hören war
        const sig = Object.values(r.signal || {}).filter(x => x && x.max_db != null);
        const smax = sig.length ? Math.max(...sig.map(x => x.max_db)) : null, s6 = sig.reduce((a, x) => a + (x.above6_s || 0), 0);
        const onlyProbe = sig.length && sig.every(x => x.probe);   // Meteor: Bewertung steht in der LRPT-Zeile
        const sigTxt = smax == null || onlyProbe ? '' : smax < 6 ? `<br><small class="bad">kein Signal (SNR höchstens ${smax.toFixed(0)} dB)</small>`
          : `<br><small class="muted">SNR bis ${smax.toFixed(0)} dB, ${s6} s über 6 dB</small>`;
        // je Kanal: Einordnung der stärksten Linie und Wasserfallbild
        const multi = Object.keys(r.signal || {}).length > 1;
        const lineTxt = Object.entries(r.signal || {}).map(([cid, x]) => {
          const L = x && x.line, pre = multi ? `${esc(cid)}: ` : '';
          let lt = '';
          if (L && L.kind === 'satellite') lt = `<small class="ok">${pre}Satellit gehört${L.beacon ? ' (Bake)' : ''} – Linie steht fest bei ${(L.offset_hz / 1000).toFixed(1)} kHz</small>`;
          else if (L && L.kind === 'local') lt = `<small class="warn">${pre}örtliche Störung bei ${L.rf_mhz.toFixed(4)} MHz (wandert gegen den Doppler)</small>`;
          else if (L) lt = `<small class="muted">${pre}Linie nicht eindeutig zuzuordnen</small>`;
          if (x && x.probe) {   // Prüfsatellit: Pegel auf jeder möglichen LRPT-Frequenz
            // Stufen aus der geglätteten Leistungskurve (sat_pass.py lrpt_rating): schwach / gut / stark
            const lv = (f) => (x.probe[f] && x.probe[f].lrpt) || {};
            const fq = Object.entries(x.probe).filter(([, v]) => v && v.max_db != null)
              .map(([f, v]) => `${f.replace('.', DS)} MHz ${((v.lrpt && v.lrpt.peak_db != null) ? v.lrpt.peak_db : v.max_db).toFixed(0)} dB`).join(' · ');
            const best = lv(x.freq_mhz), level = best.level || (x.above6_s >= 30 ? 'gut' : null);
            const cls = level === 'stark' || level === 'gut' ? 'ok' : level === 'schwach' ? 'run' : 'muted';
            const what = level ? `LRPT ${level} empfangen auf ${esc(String(x.freq_mhz).replace('.', DS))} MHz${best.secs ? ` (${Math.round(best.secs / 60)} min über 1,5 dB)` : ''}` : 'kein LRPT';
            lt = `<small class="${cls}">${pre}${what}${fq ? ' · ' + esc(fq) : ''}</small>`;
          }
          const wf = x && x.waterfall ? ` <a href="/files/${encodeURIComponent(x.waterfall)}" class="lightbox" data-title="${esc(p.name)} · ${t(p.aos)}"><small>📊 Wasserfall${multi ? ' ' + esc(cid) : ''}</small></a>` : '';
          return lt || wf ? `<br>${lt}${wf}` : '';
        }).join('');
        const rig = (r.antenna || r.gain != null) && r.state !== 'running'
          ? `<br><small class="muted">${[r.antenna ? 'Antenne ' + esc(r.antenna) : '', r.gain != null && r.gain !== '' ? String(r.gain).replace('.', DS) + ' dB' : ''].filter(Boolean).join(' · ')}</small>` : '';
        plan = `<span class="${cls}"><span>${esc(r.text)}</span>${r.state === 'done' ? ` · <span>${r.hits || 0} Treffer</span>` : ''}</span>${r.error ? `<br><small class="muted">${esc(r.error)}</small>` : ''}${sigTxt}${lineTxt}${rig}`;
      } else if (p.status === 'skipped' && p.below) plan = `<span class="muted">${EN ? 'too low' : 'zu niedrig'}</span><br><small class="muted">${esc(p.reason)}</small>`;
      else if (p.status === 'skipped') plan = `<span class="bad">übersprungen</span><br><small class="muted">${esc(p.reason)}</small>`;
      else if (p.status === 'partial') plan = `<span class="part">${t(p.rec_start)}–${t(p.rec_end)} ${tzLabel(toDate(p.rec_start))}</span><br><small class="muted">${esc(p.reason)}</small>`;
      else plan = p.prio <= 2 ? '<span class="muted">wenn Stick frei</span>' : '<span class="ok">voll</span>';
      const when = past ? `vor ${fmtSpan(now - p.los)}` : live ? 'läuft gerade' : 'in ' + fmtSpan(p.aos - now);
      if (p.score != null && !p.below && !p.other) {
        const parts = Object.entries(p.score_parts || {}).filter(([, v]) => v).map(([k, v]) => `${k} ${v > 0 ? '+' : ''}${v}`).join(', ');
        plan += `<br><small class="muted score" title="${esc(parts)}">${Math.round(p.score)} P${(p.why || []).length ? ' · ' + esc(p.why.join(' · ')) : ''}</small>`;
      }
      return `<tr class="${p.other ? 'sat-other' : 'sat-sel'}${p.never ? ' sat-never' : ''}${live ? ' sat-now' : ''}${past || p.below ? ' sat-past' : ''}"${p.other ? '' : ' title="ausgewählt – wird aufgenommen"'}>
        <td><b>${esc(p.name)}</b> <button type="button" class="track-btn" data-track="${p.norad}|${p.aos}|${p.los}|${p.center_hz || ''}|${esc(p.name)}" title="Flugbahn ansehen" aria-label="Flugbahn ansehen">🛰</button><br><small>${ch} MHz</small>${dropped}</td>
        <td>${day(p.aos)} ${t(p.aos)}–${t(p.los)}<span class="${tzLabel(toDate(p.aos)) === tzLabel() ? 'tz-m' : 'tz-diff'}"> ${tzLabel(toDate(p.aos))}</span><br><small class="muted">${when}</small></td>
        <td>${Math.round(p.max_el)}°<br><small class="muted">${p.aos_az ?? ''}°→${p.los_az ?? ''}°${p.min_km ? `<br><span title="kürzeste Entfernung (am höchsten Punkt)">↓ ${Number(p.min_km).toLocaleString(I18N.locale)} km</span>` : ''}${beamTxt(p)}</small></td><td>${plan}</td></tr>`;
    }).join('') || '<tr><td colspan="4" class="muted">keine Überflüge</td></tr>';
    if ($('satOthers').checked && d.others_pending && !(d.others || []).length) root.insertAdjacentHTML('beforeend', '<tr><td colspan="4" class="muted">rechne die übrigen Satelliten …</td></tr>');
    // Stand der Bahndaten mit Knopf „jetzt holen“ (1.8.75)
    const T = d.tle || {}, foot = [];
    if (T.fetched) foot.push(EN ? `Orbital elements from ${esc(tfmt(T.fetched, { date: true }))}${T.source ? ' (' + esc(T.source) + ')' : ''}`
      : `Bahndaten vom ${esc(tfmt(T.fetched, { date: true }))}${T.source ? ' (' + esc(T.source) + ')' : ''}`);
    else foot.push(EN ? 'No orbital elements yet' : 'Noch keine Bahndaten');
    if (T.fails && T.next_try) foot.push(EN ? `fetching failed ${T.fails}× – next attempt ${esc(tfmt(T.next_try, { date: false }))}` : `Abruf ${T.fails}× fehlgeschlagen – nächster Versuch ${esc(tfmt(T.next_try, { date: false }))}`);
    const R = d.tle_result, fresh = R && Date.now() / 1000 - R.t < 120;
    const errs = Object.entries(T.errors || {});
    if (errs.length && !(fresh && !R.ok)) foot.push((EN ? 'last attempt: ' : 'letzter Abruf: ') + esc(errs.map(([k, v]) => `${k}: ${v}`).join('; ')));
    const res = d.tle_fetching ? (EN ? 'fetching …' : 'hole …') : fresh ? (R.ok ? `✓ ${R.count} ${EN ? 'satellites' : 'Satelliten'}` : `✗ ${esc(R.errors || (EN ? 'nothing received' : 'nichts bekommen'))}`) : '';
    $('satFoot').innerHTML = foot.join(' · ') + ` <button type="button" class="btn btn-small" id="satTleFetch"${d.tle_fetching ? ' disabled' : ''}>${EN ? 'Fetch orbital elements now' : 'Bahndaten jetzt holen'}</button>`
      + (res ? ` <span class="${fresh && !R.ok ? 'bad' : 'muted'}">${res}</span>` : '');
    if (d.tle_fetching) setTimeout(loadSatPasses, 3000);
  }
  $('satFoot').addEventListener('click', async e => {
    if (!e.target.closest('#satTleFetch')) return;
    e.target.disabled = true;
    try { await post('/api/sat/tle-fetch', {}); } catch (err) { toast((EN ? 'Error: ' : 'Fehler: ') + err.message); }
    setTimeout(loadSatPasses, 1500);
  });
  // Kurzstand im Titel (1.8.219): die Karte ist zugeklappt – sie war auf dem Handy über 3 m lang und wird selten geändert
  function satPrioSummary() {
    if (!satData || !satData.satellites) return;
    const sp = (settings && settings.sat_prio) || {}, all = satData.satellites;
    const eff = x => { const c = sp[x.id]; return c === undefined || c === '' ? x.prio : c; };
    const rec = all.filter(x => eff(x) === 'pin' || Number(eff(x)) > 0).length, pin = all.filter(x => sp[x.id] === 'pin').length;
    cardStatus('panel-satprio', EN ? `${rec} of ${all.length} recorded${pin ? ` · ${pin} pinned` : ''}`
                                    : `${rec} von ${all.length} aufnehmen${pin ? ` · ${pin} angeheftet` : ''}`);
  }
  function renderSatPrio() {
    const root = $('satPrio'); if (!root || !satData || !satData.satellites) return;
    const sp = (settings && settings.sat_prio) || {}, stats = satData.stats || {};
    const ago = t => { if (!t) return '–'; const d = (Date.now() / 1000 - t) / 86400; return d < 1 ? 'heute' : d < 2 ? 'gestern' : `vor ${Math.floor(d)} Tagen`; };
    root.innerHTML = satData.satellites.map(x => {
      const st = stats[String(x.norad)] || {};
      const cur = sp[x.id] ?? '';
      const opts = [`<option value="">Standard (${x.prio})</option>`, '<option value="0">0 – nie</option>']
        .concat([1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => `<option value="${n}">${n}</option>`), ['<option value="pin">immer zuerst</option>']).join('');
      const never = (cur === '' ? x.prio : cur) === 0 || String(cur) === '0';     // „nie“: Zeile grau (1.8.133)
      return `<tr class="${never ? 'prio-never' : ''}"><td>${esc(x.label)}</td><td><select data-satprio="${x.id}">${opts}</select></td>
        <td><small>${ago(st.last)}${st.passes_14d ? ` · ${st.passes_14d}× aufgenommen, ${st.hits_14d} Treffer` : ''}</small></td></tr>`;
    }).join('');
    satPrioSummary();
    root.querySelectorAll('[data-satprio]').forEach(sel => {
      sel.value = String(sp[sel.dataset.satprio] ?? '');
      sel.addEventListener('change', async () => {
        sel.closest('tr').classList.toggle('prio-never', sel.value === '0');
        try { const d = await post('/api/settings', { sat_prio: { [sel.dataset.satprio]: sel.value } }); settings.sat_prio = d.settings.sat_prio; satPrioSummary(); note($('satPrioNote'), '✓ gespeichert – der Plan wird neu berechnet'); setTimeout(loadSatPasses, 800); }
        catch (e) { note($('satPrioNote'), 'Fehler: ' + e.message, true); }
      });
    });
  }
  $('satPrioReset').addEventListener('click', async () => {
    if (!confirm(EN ? 'Reset all priorities to default and delete the collected statistics? The rating starts from scratch.'
                    : 'Alle Prioritäten auf Standard zurücksetzen und die gesammelte Statistik löschen? Die Bewertung fängt von vorn an.')) return;
    try {
      const d = await post('/api/sat/prio-reset', {});
      settings.sat_prio = d.settings.sat_prio; settings.sat_beam_prefer = d.settings.sat_beam_prefer;
      $('satBeamPrefer').checked = !!settings.sat_beam_prefer;
      note($('satPrioNote'), EN ? '✓ reset – statistics deleted, the plan is recalculated' : '✓ zurückgesetzt – Statistik gelöscht, der Plan wird neu berechnet');
      setTimeout(loadSatPasses, 800);
    } catch (e) { note($('satPrioNote'), 'Fehler: ' + e.message, true); }
  });
  $('satBeamPrefer').addEventListener('change', async e => {
    try { const d = await post('/api/settings', { sat_beam_prefer: e.target.checked }); settings.sat_beam_prefer = d.settings.sat_beam_prefer; note($('satPrioNote'), '✓ gespeichert – der Plan wird neu berechnet'); setTimeout(loadSatPasses, 800); }
    catch (ex) { note($('satPrioNote'), 'Fehler: ' + ex.message, true); }
  });
  [['satHorizon', 'sat_horizon'], ['satMinEl', 'sat_min_el']].forEach(([id, key]) => $(id).addEventListener('change', async e => {
    try { const d = await post('/api/settings', { [key]: Number(e.target.value) }); settings[key] = d.settings[key]; note($('satPrioNote'), '✓ gespeichert – der Plan wird neu berechnet'); setTimeout(loadSatPasses, 800); }
    catch (ex) { note($('satPrioNote'), 'Fehler: ' + ex.message, true); }
  }));
  $('satGain').addEventListener('change', async e => {
    try { const d = await post('/api/settings', { sat_gain: e.target.value }); settings.sat_gain = d.settings.sat_gain; note($('satPrioNote'), '✓ gespeichert – gilt ab dem nächsten Überflug'); }
    catch (ex) { note($('satPrioNote'), 'Fehler: ' + ex.message, true); }
  });
  // Anzahl der Überflüge (1.8.83) – „alle 24 h“ von früher wird übernommen; die übrigen Satelliten standardmäßig an
  { let c = localStorage.getItem('sat.count'); if (!c) c = localStorage.getItem('satShowAll') === '1' ? 'all' : '5';
    $('satCount').value = [...$('satCount').options].some(o => o.value === c) ? c : '5';
    $('satCount').addEventListener('change', e => { localStorage.setItem('sat.count', e.target.value); renderSatPasses(); });
    $('satOthers').checked = localStorage.getItem('sat.others') !== '0';
    $('satOthers').addEventListener('change', e => { localStorage.setItem('sat.others', e.target.checked ? '1' : '0'); if (e.target.checked) loadSatPasses(); else renderSatPasses(); }); }
  ['satShowPast'].forEach(id => { $(id).checked = localStorage.getItem(id) === '1'; $(id).addEventListener('change', e => { localStorage.setItem(id, e.target.checked ? '1' : '0'); renderSatPasses(); }); });
  function fmtSpan(s) { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60); return h ? `${h} h ${m} min` : `${m} min`; }

  // ---------- Kennzahlen auf der Scan-Seite ----------
  async function loadScanSummary() {
    let d; try { d = await api('/api/scan-summary'); } catch (e) { return; }
    $('ssHits').textContent = d.hits;
    $('ssRuns').textContent = d.runs;
    $('ssRunsLbl').innerHTML = d.runs_failed ? `Scans 24 h · <span class="bad">${d.runs_failed} Fehler</span>` : 'Scans 24 h';
    $('ssBusy').textContent = d.scan_minutes >= 90 ? `${(d.scan_minutes / 60).toFixed(1).replace('.', DS)} h` : `${d.scan_minutes} min`;
    $('ssSat').textContent = d.sat_passes;
    $('ssSatLbl').textContent = d.sat_hits ? `Überflüge 24 h · ${d.sat_hits} Treffer` : 'Überflüge 24 h';
    $('ssSstv').textContent = d.sstv;
    renderNextPass();
  }
  function renderNextPass() {
    const now = Date.now() / 1000;
    const p = (satData?.passes || []).find(x => x.los > now && x.status !== 'skipped' && x.status !== 'joined');
    const card = $('ssNextWrap');
    card.hidden = !(satData && (satData.passes || []).length);
    $('ssNextTrack').hidden = !p;
    if (p) $('ssNextTrack').dataset.track = `${p.norad}|${p.aos}|${p.los}|${p.center_hz || ''}|${p.name}`;
    if (!p) { $('ssNext').textContent = '–'; $('ssNextLbl').textContent = 'kein Überflug geplant'; return; }
    const live = p.aos <= now;
    const dt = Math.max(0, Math.round((p.aos - now) / 60));
    // Vorschau (Satelliten nicht aktiv): „am Himmel“ in neutraler Farbe – „läuft“ nur, wenn aufgenommen wird
    const preview = !!(satData && satData.preview);
    card.classList.toggle('stat-preview', preview);
    $('ssNext').textContent = live ? (preview ? 'am Himmel' : 'läuft') : dt < 60 ? `in ${dt} min` : `in ${Math.floor(dt / 60)}:${String(dt % 60).padStart(2, '0')} h`;
    $('ssNextLbl').textContent = `Überflug ${p.name.split(' (')[0]} · ${Math.round(p.max_el)}°${p.min_km ? ` · ↓ ${Number(p.min_km).toLocaleString(I18N.locale)} km` : ''}`;
  }
  $('bcnTrxGo').addEventListener('click', () => { showView('system', 'geraete'); setTimeout(() => scrollToPanel($('panel-trxdev')), 100); });   // 1.8.272, seit 1.8.275 System → Geräte
  document.querySelectorAll('#scanStats [data-go]').forEach(b => b.addEventListener('click', () => {
    const go = b.dataset.go;
    if (go === 'sat') { scrollToPanel($('panel-sat')); return; }
    if (go === 'sstv') {                     // 1.8.251: alle SSTV-Bilder der letzten 24 h, auch die aus Live (die zählen mit)
      sv.src = 'all'; sv.days = 1; sv.keep = false; svSave(); svSyncForm(); showView('scan', 'sstv'); loadSstvImgs(); return;
    }
    showView('hits'); loadHits();
  }));

  // ---------- SSTV-Termine (bin/sstv_events.py): angekündigt, eigene Einträge, eigener Empfang ----------
  function seDay(sec) { const p = tparts(new Date(sec * 1000), 'UTC'); return EN ? `${WDM[p.wd]} ${p.D} ${MON[p.M - 1]}` : `${WDM[p.wd]} ${pad(p.D)}.${pad(p.M)}.`; }
  // Eingabe in der eingestellten Zeit (UTC oder Ortszeit des Pi) → UTC für den Pi. Nur ein Datum bleibt ein UTC-Tag.
  function seToUtc(v) {
    const m = String(v || '').trim().match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?$/);
    if (!m || !m[4] || TZ.mode === 'utc') return String(v || '').trim();
    const d = wallToDate(TZ.zone, +m[1], +m[2], +m[3], +m[4], +m[5]);
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  }
  async function loadSstvEvents() {
    let d; try { d = await api('/api/sstv-events'); } catch (e) { return; }
    const evs = d.events || [], run = evs.filter(e => e.state === 'running');
    $('seSum').textContent = run.length ? (EN ? '· running now' : '· läuft gerade') : evs.some(e => e.state === 'upcoming') ? (EN ? '· announced' : '· angekündigt') : '';
    const nxt = evs.filter(e => e.state === 'upcoming').sort((a, b) => a.start - b.start)[0];
    const nm = e => e.name || e.sat || e.title;
    cardStatus('panel-sstvev', run.length ? (EN ? `now: ${nm(run[0])} until ${tfmt(run[0].end, { date: true })}` : `jetzt: ${nm(run[0])} bis ${tfmt(run[0].end, { date: true })}`)
      : nxt ? (EN ? `next: ${nm(nxt)} ${nxt.dates_only ? seDay(nxt.start) : tfmt(nxt.start, { date: true })}` : `nächster: ${nm(nxt)} ${nxt.dates_only ? seDay(nxt.start) : tfmt(nxt.start, { date: true })}`)
      : (EN ? 'none announced' : 'keiner angekündigt'), run.length > 0);
    const srcName = { libre: 'Libre Space', amsatuk: 'AMSAT-UK', manual: EN ? 'own entry' : 'eigener Eintrag' };
    $('seList').innerHTML = evs.length ? evs.map(e => {
      const st = e.state === 'running' ? `<span class="se-badge running">${EN ? 'running' : 'läuft'}</span>`
        : e.state === 'upcoming' ? `<span class="se-badge upcoming">${fmtRel(new Date(e.start * 1000))}</span>`
        : `<span class="se-badge">${EN ? 'ended' : 'vorbei'}</span>`;
      const when = e.dates_only ? `${seDay(e.start)} – ${seDay(e.end)} <small class="muted">(${EN ? 'times not announced yet' : 'Uhrzeiten noch offen'})</small>`
        : `${tfmt(e.start, { date: true })} – ${tfmt(e.end, { date: true })}`;
      const fq = e.freqs && e.freqs.length ? e.freqs : (e.freq ? [e.freq] : []);
      const det = [fq.length ? (fq.length > 6 ? fq.slice(0, 6).join(', ') + ` +${fq.length - 6}` : fq.join(', ')) + ' MHz' : '', e.mode === 'verschiedene' && EN ? 'various modes' : e.mode].filter(Boolean).join(' · ');
      const links = (e.links || []).map((l, i) => `<a href="${esc(l)}" target="_blank" rel="noopener">${EN ? 'announcement' : 'Ankündigung'}${e.links.length > 1 ? ' ' + (i + 1) : ''} ↗</a>`).join('');
      const adq = new URLSearchParams({ start: String(Math.floor(e.start)), end: String(Math.ceil(e.end)), name: nm(e) });
      if (e.kind === 'ground' && fq.length) adq.set('freqs', fq.join(','));
      if (e.kind !== 'ground' && e.sat) adq.set('sat', '1');
      const adif = e.state !== 'upcoming' ? `<a class="btn btn-small" href="/api/sstv.adi?${adq}" download title="${EN ? 'Listeners log (ADIF) of the SSTV images with callsign in this period – e.g. for the certificate' : 'Hörer-Log (ADIF) der SSTV-Bilder mit Rufzeichen in diesem Zeitraum – z. B. für die Urkunde'}">↓ ADIF</a>` : '';
      const del = (e.sources || []).includes('manual') && e.manual_index != null ? ` <button type="button" class="btn btn-small btn-danger" data-sedel="${e.manual_index}" title="${EN ? 'Delete own entry' : 'Eigenen Eintrag löschen'}">✕</button>` : '';
      return `<div class="se-ev ${e.state}">${st}<span class="se-when"><b class="no-i18n">${esc(nm(e))}</b>${e.sat && e.title && !/SSTV.*\d{4}-\d{2}-\d{2}|^\s*ISS Slow Scan/i.test(e.title) ? ` <small class="muted no-i18n">${esc(e.title)}</small>` : ''}${e.kind === 'ground' ? ` <small class="muted">${EN ? 'ground stations' : 'Bodenstationen'}</small>` : ''}<br>${when}${det ? ` · <span class="no-i18n">${esc(det)}</span>` : ''}</span>`
        + `<span class="se-links">${links}${adif}${e.received ? `<small class="se-ok">✓ ${e.received} ${EN ? 'images received' : 'Bilder empfangen'}</small>` : ''}<small class="muted">${(e.sources || []).map(s => srcName[s] || s).join(', ')}</small>${del}</span></div>`;
    }).join('') : `<p class="muted">${EN ? 'No SSTV event announced at the moment.' : 'Gerade ist kein SSTV-Termin angekündigt.'}</p>`;
    const rx = d.received || [];
    $('seRx').innerHTML = rx.length ? `<p class="hint se-rx"><b>${EN ? 'Received here in the last 48 h' : 'Hier empfangen in den letzten 48 h'}:</b> ${rx.map(r => `${esc(r.label)} – ${r.n} ${EN ? (r.n === 1 ? 'image' : 'images') : (r.n === 1 ? 'Bild' : 'Bilder')}, ${EN ? 'last' : 'zuletzt'} ${fmtRel(r.last)}`).join(' · ')}</p>` : '';
    const s = d.status || {};
    $('seFoot').innerHTML = (EN ? 'Sources: ' : 'Quellen: ') + (s.sources || []).map(x => `<a href="${esc(x.url.replace(/\.rss$|feed\/$/, ''))}" target="_blank" rel="noopener">${esc(x.name)}</a> ${x.error ? `<span class="warn" title="${esc(x.error)}">✗ ${EN ? 'not reachable' : 'nicht erreichbar'}</span>` : x.ok_at ? `✓ ${tfmt(x.ok_at, { date: true })}` : '–'}`).join(' · ')
      + (EN ? '. There is no official list – dates come from announcements and can change at short notice (crew duties).' : '. Eine offizielle Liste gibt es nicht – die Termine stammen aus Ankündigungen und können sich kurzfristig ändern (Dienste der Besatzung).');
    $('seFetch').checked = d.fetch_on !== false;
    if (d.choices) { seChoices = d.choices; seForm(false); }
    if (document.activeElement !== $('seAlert') && d.alert_before != null) $('seAlert').value = String(d.alert_before);
  }
  $('seAlert').addEventListener('change', async e => {
    try { await post('/api/sstv-events', { alert_before: Number(e.target.value) }); note($('seNote'), EN ? '✓ saved' : '✓ gespeichert'); }
    catch (err) { note($('seNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  $('seList').addEventListener('click', async e => {
    const b = e.target.closest('[data-sedel]'); if (!b) return;
    try { await post('/api/sstv-events', { delete: Number(b.dataset.sedel) }); loadSstvEvents(); } catch (err) { toast(err.message); }
  });
  // Eintragen (1.8.79): Art, Satellit und Betriebsart zum Auswählen, Datum/Uhrzeit mit Auswahlfeldern, Frequenzen
  // zum Antippen – eintippen nur, wo es nicht anders geht (Bezeichnung, eine andere Frequenz, Link)
  let seChoices = null, seKind = 'sat', seSel = new Set(), seExtra = [], seFormInit = false;
  function seForm(reset) {
    const c = seChoices; if (!c) return;
    if (!seFormInit || reset) {
      seFormInit = true;
      $('seSat').innerHTML = c.sats.map(s => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join('')
        + `<option value="__other">${EN ? 'other satellite …' : 'anderer Satellit …'}</option>`;
      $('seMode').innerHTML = `<option value="">${EN ? '– unknown –' : '– unbekannt –'}</option>`
        + c.modes.map(m => `<option value="${esc(m)}">${esc(m === 'verschiedene' ? (EN ? 'various' : 'verschiedene') : m)}</option>`).join('');
      const today = new Date().toISOString().slice(0, 10);
      $('seFromD').value = today; $('seToD').value = today; $('seFromT').value = ''; $('seToT').value = '';
      ['seTitle', 'seLink', 'seSatOther', 'seFreqOther'].forEach(id => { $(id).value = ''; });
      seExtra = []; seSel = new Set(seKind === 'sat' ? (c.sats[0] || { freqs: [] }).freqs : []);
    }
    document.querySelectorAll('#seKind [data-sekind]').forEach(b => { const on = b.dataset.sekind === seKind; b.classList.toggle('on', on); b.setAttribute('aria-checked', on ? 'true' : 'false'); });
    document.querySelectorAll('.se-add [data-seonly]').forEach(el => { el.hidden = el.dataset.seonly !== seKind; });
    $('seSatOtherBox').hidden = !(seKind === 'sat' && $('seSat').value === '__other');
    const sat = c.sats.find(s => s.name === $('seSat').value);
    const base = seKind === 'sat' ? (sat ? sat.freqs : []) : c.ground;
    const mpn = seKind === 'ground' ? c.ground_mpn : [];
    const all = [...base, ...mpn, ...seExtra.filter(f => !base.includes(f) && !mpn.includes(f))];
    $('seFreqs').innerHTML = all.map(f => `<button type="button" class="chip${seSel.has(f) ? ' on' : ''}" data-sefreq="${f}" aria-pressed="${seSel.has(f)}">${f.replace('.', DS)}${mpn.includes(f) ? ' <span class="n">MP-N</span>' : ''}</button>`).join('')
      || `<span class="muted">${EN ? 'no preset – add one below' : 'keine Vorgabe – unten eine dazunehmen'}</span>`;
  }
  $('seKind').addEventListener('click', e => {
    const b = e.target.closest('[data-sekind]'); if (!b || b.dataset.sekind === seKind) return;
    seKind = b.dataset.sekind;
    const sat = seChoices && seChoices.sats.find(s => s.name === $('seSat').value);
    seSel = new Set(seKind === 'sat' && sat ? sat.freqs : []);
    seForm(false);
  });
  $('seSat').addEventListener('change', () => {
    const sat = seChoices && seChoices.sats.find(s => s.name === $('seSat').value);
    seSel = new Set(sat ? sat.freqs : []); seForm(false);
  });
  $('seFreqs').addEventListener('click', e => {
    const b = e.target.closest('[data-sefreq]'); if (!b) return;
    const f = b.dataset.sefreq; if (seSel.has(f)) seSel.delete(f); else seSel.add(f);
    seForm(false);
  });
  $('seFreqAdd').addEventListener('click', () => {
    let v = parseFloat(String($('seFreqOther').value).replace(',', '.'));
    if (!(v > 0)) { note($('seNote'), EN ? 'Frequency in MHz, e.g. 14.230' : 'Frequenz in MHz, z. B. 14,230', true); return; }
    if (v > 1000) v /= 1000;                                 // in kHz eingegeben
    const f = v.toFixed(3);
    if (!seExtra.includes(f)) seExtra.push(f);
    seSel.add(f); $('seFreqOther').value = ''; seForm(false);
  });
  $('seAdd').addEventListener('click', async () => {
    const dt = (d, t) => d ? seToUtc(t ? `${d} ${t}` : d) : '';
    const sat = $('seSat').value === '__other' ? $('seSatOther').value : $('seSat').value;
    try {
      await post('/api/sstv-events', { add: { kind: seKind, sat: seKind === 'sat' ? sat : '', title: $('seTitle').value,
        from: dt($('seFromD').value, $('seFromT').value), to: dt($('seToD').value, $('seToT').value),
        freqs: [...seSel], mode: $('seMode').value, link: $('seLink').value } });
      seForm(true);
      note($('seNote'), EN ? '✓ entered' : '✓ eingetragen'); loadSstvEvents();
    } catch (err) { note($('seNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  $('seRefresh').addEventListener('click', async () => {
    note($('seNote'), EN ? 'fetching …' : 'hole …');
    try { await post('/api/sstv-events', { refresh: true }); note($('seNote'), EN ? '✓ fetched' : '✓ geholt'); loadSstvEvents(); } catch (err) { note($('seNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  $('seFetch').addEventListener('change', async e => { try { await post('/api/sstv-events', { fetch_on: e.target.checked }); } catch (err) { toast(err.message); } });
  loadSstvEvents(); setInterval(loadSstvEvents, 600000);

  // ---------- Systemupdates (bin/sysupdate.py) ----------
  let suTimer = null;
  for (let h = 0; h < 24; h++) $('suHour').insertAdjacentHTML('beforeend', `<option value="${h}">${String(h).padStart(2, '0')}:00</option>`);
  async function loadSysupd() {
    let d; try { d = await api('/api/sysupdate'); } catch (e) { return; }
    const st = d.state || {}, rs = d.run || {}, pk = st.packages || [];
    const run = ['queued', 'running'].includes(rs.state);
    $('suSum').textContent = d.reboot_pending ? (EN ? '· restart needed' : '· Neustart nötig')
      : d.checking ? (EN ? '· checking …' : '· prüfe …') : st.checked ? (pk.length ? (EN ? `· ${pk.length} updates` : `· ${pk.length} Updates`) : (EN ? '· up to date' : '· aktuell')) : '';
    $('suSum').classList.toggle('warn-text', !!d.reboot_pending);
    cardStatus('panel-sysupd', '', !!d.reboot_pending || (rs.state === 'failed' && !run && !d.requested));
    // steht ein Kernel-/Firmware-Update an: schon vor dem Einspielen deutlich sagen (1.8.37)
    $('suKernel').hidden = !(pk.length && st.reboot_likely) || !!d.reboot_pending;
    $('suKernel').textContent = EN ? 'Includes kernel/firmware – the Pi needs a restart afterwards.' : 'Enthält Kernel/Firmware – danach braucht der Pi einen Neustart.';
    $('suChecked').textContent = !d.helper ? (EN ? 'Needs one Hesperos update (System → Update) – afterwards system updates work here.' : 'Braucht einmal ein Hesperos-Update (System → Update) – danach gehen Systemupdates hier.')
      : st.checked ? (EN ? 'Last checked: ' : 'Zuletzt geprüft: ') + tfmt(st.checked, { date: true }) + (st.error ? (EN ? ` – failed (${st.error})` : ` – fehlgeschlagen (${st.error})`) : '')
      : (EN ? 'Not checked yet.' : 'Noch nicht geprüft.');
    $('suListBox').hidden = !pk.length;
    $('suListSum').textContent = (EN ? 'Pending packages' : 'Anstehende Pakete') + ` (${pk.length})`;
    $('suList').innerHTML = pk.slice(0, 300).map(x => `<tr><td class="no-i18n">${esc(x.pkg)}</td><td class="muted no-i18n">${esc(x.old || (EN ? 'new' : 'neu'))}</td><td class="no-i18n">→ ${esc(x.new)}</td></tr>`).join('');
    // nichts anstehend (geprüft, ohne Fehler): Knopf aus – erst „Jetzt prüfen“ holt den neuen Stand (1.8.57)
    const nothing = !!st.checked && !st.error && !pk.length && !run && !d.requested;
    $('suRun').disabled = !d.helper || run || d.requested || nothing || !!d.checking;
    $('suRun').textContent = run ? (EN ? 'Update running …' : 'Update läuft …') : d.requested ? (EN ? 'Waiting for a free moment …' : 'Wartet auf eine freie Minute …')
      : nothing ? (EN ? 'Nothing to update' : 'Nichts zu aktualisieren') : (EN ? 'Update system' : 'System aktualisieren');
    $('suRun').title = nothing ? (EN ? 'Up to date at the last check – "Check now" looks again.' : 'Beim letzten Prüfen aktuell – „Jetzt prüfen“ sieht erneut nach.') : '';
    $('suCheck').disabled = !d.helper || d.checking || run;
    $('suCancel').hidden = !d.requested || run;
    const STEP = { Platz: EN ? 'checking free space' : 'Platz prüfen', Reparatur: EN ? 'repairing' : 'Reparatur', Paketlisten: EN ? 'fetching package lists' : 'Paketlisten holen',
                   Installieren: EN ? 'installing' : 'installieren', Aufräumen: EN ? 'cleaning up' : 'aufräumen' };
    let status = '';
    if (d.requested) status = EN ? 'Starts as soon as no scan is running and no pass is due in the next 20 minutes.' : 'Startet, sobald kein Scan läuft und kein Überflug in den nächsten 20 Minuten ansteht.';
    else if (run) status = (EN ? 'Running' : 'Läuft') + (rs.step ? ` · ${STEP[rs.step] || rs.step}` : '') + (rs.total ? ` · ${rs.total} ${EN ? 'packages' : 'Pakete'}` : '') + (EN ? ' – new scans pause meanwhile.' : ' – neue Scans ruhen solange.');
    else if (rs.state === 'done') status = `✓ ${EN ? 'Updated' : 'Aktualisiert'} ${tfmt(rs.finished || rs.t, { date: true })} · ${rs.packages || 0} ${EN ? 'packages' : 'Pakete'}`;
    else if (rs.state === 'failed') status = `${EN ? 'Failed' : 'Fehlgeschlagen'} ${tfmt(rs.finished || rs.t, { date: true })}: ${rs.error || ''}`;
    $('suStatus').textContent = status; $('suStatus').className = rs.state === 'failed' && !run && !d.requested ? 'warn-text' : '';
    $('suLog').hidden = !d.log || !(run || rs.state === 'failed'); $('suLog').textContent = d.log || ''; $('suLog').scrollTop = $('suLog').scrollHeight;
    const rb = d.reboot_pending, c = d.cfg || {};
    $('suReboot').hidden = !rb;
    if (rb && rb.reason === 'Kernel') $('suRebootText').textContent = EN
      ? `Restart needed: new kernel ${rb.kernel} is installed, still running ${rb.running}. No automatic restart for this – use "Restart now".`
      : `Neustart nötig: neuer Kernel ${rb.kernel} ist installiert, es läuft noch ${rb.running}. Dafür gibt es keinen automatischen Neustart – „Jetzt neu starten“.`;
    else if (rb) $('suRebootText').textContent = c.reboot_auto
      ? (EN ? `Restart needed after the update – tonight at ${String(c.reboot_hour).padStart(2, '0')}:00 (Pi local time) when nothing is running.` : `Neustart nach dem Update nötig – heute Nacht um ${String(c.reboot_hour).padStart(2, '0')}:00 Uhr (Ortszeit des Pi), wenn nichts läuft.`)
      : (EN ? 'Restart needed after the update – automatic restart is off.' : 'Neustart nach dem Update nötig – der automatische Neustart ist aus.');
    if (document.activeElement !== $('suAuto')) $('suAuto').checked = c.reboot_auto !== false;
    if (document.activeElement !== $('suHour')) $('suHour').value = String(c.reboot_hour ?? 4);
    piHourHints();
    clearTimeout(suTimer);
    if (run || d.requested || d.checking) suTimer = setTimeout(loadSysupd, 4000);
    else if (rs.state === 'done' && !rb && Date.now() / 1000 - (rs.finished || 0) < 120) suTimer = setTimeout(loadSysupd, 10000);   // gerade fertig: Ergebnis nachladen
  }
  ['input', 'change'].forEach(ev => document.addEventListener(ev, e => { if (e.target.id === 'abHour' || e.target.id === 'suHour') piHourHints(); }));
  async function suPost(body, msg) {
    try { await post('/api/sysupdate', body); if (msg) note($('suNote'), msg); setTimeout(loadSysupd, 800); }
    catch (e) { note($('suNote'), (EN ? 'Error: ' : 'Fehler: ') + e.message, true); }
  }
  $('suRun').addEventListener('click', () => {
    if (!confirm(EN ? 'Update Raspberry Pi OS now? It starts as soon as no scan is running and can take a few minutes up to an hour.' : 'Raspberry Pi OS jetzt aktualisieren? Es startet, sobald kein Scan läuft, und kann einige Minuten bis eine Stunde dauern.')) return;
    suPost({ action: 'upgrade' }, EN ? '✓ requested' : '✓ angefordert');
  });
  $('suCheck').addEventListener('click', () => suPost({ action: 'check' }, EN ? 'checking … (can take a minute)' : 'prüfe … (kann eine Minute dauern)'));
  $('suCancel').addEventListener('click', () => suPost({ action: 'cancel' }, EN ? 'no longer waiting' : 'wartet nicht mehr'));
  $('suRebootNow').addEventListener('click', () => { if (confirm(EN ? 'Restart the Pi now? Scans and passes are interrupted.' : 'Pi jetzt neu starten? Scans und Überflüge werden unterbrochen.')) suPost({ action: 'reboot_now' }, EN ? 'restarting …' : 'startet neu …'); });
  $('suAuto').addEventListener('change', () => suPost({ action: 'settings', reboot_auto: $('suAuto').checked }, EN ? '✓ saved' : '✓ gespeichert'));
  $('suHour').addEventListener('change', () => suPost({ action: 'settings', reboot_hour: Number($('suHour').value) }, EN ? '✓ saved' : '✓ gespeichert'));

  // ---------- Bilder aus Live (bin/liveimages.py) ----------
  let liveImgs = [], liveImgPub = false, liveImgSel = 'all', liveImgTrx = false;
  const LIK = { all: EN ? 'All' : 'Alle', sstv: 'SSTV', wefax: EN ? 'Weather fax' : 'Wetterfax', keep: '★' };
  async function loadLiveImgs() {
    let d; try { d = await api('/api/live/images'); } catch (e) { return; }
    liveImgs = d.images || []; liveImgPub = !!d.publish; liveImgTrx = !!d.trx;
    renderLiveImgs();
  }
  function renderLiveImgs() {
    const box = $('liveImgFilter'); box.innerHTML = '';
    const n = k => k === 'all' ? liveImgs.length : k === 'keep' ? liveImgs.filter(x => x.keep).length : liveImgs.filter(x => x.kind === k).length;
    Object.keys(LIK).forEach(k => { if (k !== 'all' && !n(k)) return; const c = chip(`${LIK[k]} <span class="n">${n(k)}</span>`, liveImgSel === k); c.addEventListener('click', () => { liveImgSel = k; renderLiveImgs(); }); box.appendChild(c); });
    $('liveImgFilter').hidden = !liveImgs.length;
    $('liveImgCount').textContent = liveImgs.length ? `(${liveImgs.length})` : '';
    const list = liveImgs.filter(x => liveImgSel === 'all' || (liveImgSel === 'keep' ? x.keep : x.kind === liveImgSel));
    // alle ohne ★ auf einmal (1.8.219) – im gewählten Filter; vorher nur einzeln mit Rückfrage je Bild
    const unkept = list.filter(x => !x.keep).length;
    $('liveImgBulk').hidden = !unkept;
    $('liveImgDelAll').textContent = liveImgSel === 'all' ? (EN ? `Delete all without ★ (${unkept})` : `Alle ohne ★ löschen (${unkept})`)
      : (EN ? `Delete all ${LIK[liveImgSel]} without ★ (${unkept})` : `Alle ${LIK[liveImgSel]} ohne ★ löschen (${unkept})`);
    if (!list.length) { $('liveImgList').innerHTML = `<div class="muted">${EN ? 'No images yet – SSTV and weather fax from Live end up here.' : 'Noch keine Bilder – SSTV und Wetterfax aus Live landen hier.'}</div>`; return; }
    $('liveImgList').innerHTML = list.map(x => {
      const v = Math.round(x.mtime), what = x.kind === 'sstv' ? `SSTV${x.image_mode ? ' · ' + esc(x.image_mode) : ''}${x.complete != null ? ` · ${Math.round(x.complete * 100)} %` : ''}`
        : `${EN ? 'Weather fax' : 'Wetterfax'}${x.lines ? ` · ${Math.floor(x.lines / 120)} min` : ''}`;
      const f = x.freq_hz ? ` · ${+(x.freq_hz / 1e6).toFixed(5)} MHz` : '';
      const exp = x.keep ? (EN ? 'kept' : 'behalten') : x.expires ? `${EN ? 'deleted' : 'gelöscht'} ${tfmt(x.expires, { date: true, label: false })}` : '';
      return `<figure class="liveimg${x.keep ? ' kept' : ''}" data-li="${esc(x.name)}">
        <a href="/files/${esc(x.name)}?v=${v}" target="_blank" rel="noopener"><img loading="lazy" src="/api/live/thumb?name=${encodeURIComponent(x.name)}&v=${v}" alt="" onerror="this.replaceWith(Object.assign(document.createElement('span'), { className: 'liveimg-noprev', textContent: '${EN ? 'no preview – tap for the image' : 'keine Vorschau – antippen für das Bild'}' }))"></a>
        <figcaption><b>${what}</b>${x.fsk_call ? ` <span class="liveimg-fsk no-i18n" title="${EN ? 'callsign from the FSK-ID after the image – please check' : 'Rufzeichen aus der FSK-ID nach dem Bild – bitte prüfen'}">FSK ${esc(x.fsk_call)}</span>` : ''}${x.overload ? ` <span class="liveimg-ovl" title="${esc(EN ? `received while the stick input was overloaded – up to ${x.overload.max_pct} % at the limit, in ${Math.round(x.overload.share * 100)} % of the time` : `empfangen, während der Eingang des Sticks übersteuert war – bis ${String(x.overload.max_pct).replace('.', DS)} % am Anschlag, in ${Math.round(x.overload.share * 100)} % der Zeit`)}">${EN ? 'overloaded' : 'übersteuert'}</span>` : ''}<br><small>${esc(tfmt(x.t, { date: true }))}${f}</small><br><small>${esc(exp)} · ${fmtSize(x.size)}</small></figcaption>
        ${x.kind === 'sstv' && liveImgPub ? `<span class="pub-st-wrap">${pubCell(x.pub)}</span>` : ''}
        ${x.kind === 'sstv' ? svCallRow('l' + x.name, x.call, x.fsk_call) : ''}
        <div class="actions">
          <button type="button" class="btn btn-small" data-li-act="${x.keep ? 'unkeep' : 'keep'}" title="${x.keep ? (EN ? 'no longer keep (deleted after 30 days)' : 'nicht mehr behalten (nach 30 Tagen gelöscht)') : (EN ? 'keep permanently' : 'dauerhaft behalten')}">${x.keep ? '★' : '☆'}</button>
          ${x.kind === 'sstv' && liveImgTrx ? `<button type="button" class="btn btn-small" data-li-act="reply" title="${EN ? 'reply with a card via the radio' : 'mit einer Karte über das Funkgerät antworten'}">↩ ${EN ? 'Reply' : 'Antworten'}</button>` : ''}
          <a class="btn btn-small" href="/files/${esc(x.name)}?dl=1" download title="${EN ? 'download' : 'herunterladen'}">↓</a>
          <button type="button" class="btn btn-small btn-danger" data-li-act="delete" title="${EN ? 'delete' : 'löschen'}">✕</button>
        </div></figure>`;
    }).join('');
  }
  svCallWire($('liveImgList'), $('liveImgNote'), () => loadLiveImgs());
  $('liveImgList').addEventListener('click', async e => {
    const fig = e.target.closest('[data-li]'); if (!fig) return;
    const b = e.target.closest('[data-li-act], [data-act="pub"]'); if (!b) return;
    const act = b.dataset.liAct || 'publish', name = fig.dataset.li;
    if (act === 'reply') { const x = liveImgs.find(y => y.name === name); if (x) trxReply(x); return; }
    if (act === 'delete' && !confirm(EN ? 'Delete this image?' : 'Dieses Bild löschen?')) return;
    b.disabled = true;
    try {
      await post('/api/live/images', { action: act, name });
      note($('liveImgNote'), { keep: EN ? '★ kept permanently' : '★ wird dauerhaft behalten', unkeep: EN ? 'no longer kept – deleted after 30 days' : 'nicht mehr behalten – nach 30 Tagen gelöscht',
        delete: EN ? 'deleted' : 'gelöscht', publish: EN ? '↑ queued for the website' : '↑ für die Webseite vorgemerkt' }[act]);
      loadLiveImgs();
    } catch (err) { note($('liveImgNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); b.disabled = false; }
  });
  $('liveImgDelAll').addEventListener('click', async () => {
    const kind = ['sstv', 'wefax'].includes(liveImgSel) ? liveImgSel : '';
    const n = liveImgs.filter(x => !x.keep && (!kind || x.kind === kind)).length;
    if (!n || !confirm(EN ? `Delete ${n} image(s) without ★? Images with ★ stay.` : `${n} Bild(er) ohne ★ löschen? Bilder mit ★ bleiben.`)) return;
    try {
      const r = await post('/api/live/images', { action: 'delete_unkept', kind });
      note($('liveImgNote'), EN ? `✓ ${r.deleted} deleted` : `✓ ${r.deleted} gelöscht`);
      if (liveImgSel !== 'keep') liveImgSel = 'all';
      loadLiveImgs();
    } catch (err) { note($('liveImgNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  setInterval(() => { if (panelOpen('panel-liveimg') && !(document.activeElement && document.activeElement.classList.contains('sv-call-in'))) loadLiveImgs(); }, 30000);

  // ---------- SSTV-Bilder aus Scan, Satellit und Live (bin/sstvgallery.py, 1.8.251) ----------
  // Rufzeichen fürs Hörer-Log: dieselbe Zeile in der SSTV-Karte und unter „Bilder aus Live“. Vorschläge (FSK-ID,
  // früher eingetragen, um die Zeit gehört) erst beim Antippen.
  function svCallRow(key, call, fsk) {
    return `<div class="sv-call-row" data-svkey="${esc(key)}"><label class="field"><span>${EN ? 'Callsign (listeners log)' : 'Rufzeichen (Hörer-Log)'}</span>`
      + `<input type="text" class="sv-call-in no-i18n" list="svdl-${esc(key).replace(/[^\w-]/g, '_')}" maxlength="15" autocomplete="off" autocapitalize="characters" spellcheck="false" value="${esc(call || '')}" placeholder="${esc(fsk ? 'FSK ' + fsk : (EN ? 'e.g. DL0ABC' : 'z. B. DL0ABC'))}"></label>`
      + `<datalist id="svdl-${esc(key).replace(/[^\w-]/g, '_')}"></datalist><button type="button" class="btn btn-small" data-svcall="set">${EN ? 'Save' : 'Übernehmen'}</button>`
      + `${call ? `<button type="button" class="btn btn-small" data-svcall="del" title="${EN ? 'remove the callsign' : 'Rufzeichen entfernen'}">✕</button><small class="ok">✓ ${EN ? 'in the listeners log' : 'im Hörer-Log'}</small>` : ''}</div>`;
  }
  function svCallWire(root, noteEl, reload) {
    root.addEventListener('focusin', async e => {
      const inp = e.target.closest('.sv-call-in'); if (!inp) return;
      const dl = inp.closest('.sv-call-row').querySelector('datalist'); if (dl.dataset.done) return; dl.dataset.done = '1';
      try { const r = await api('/api/sstv/suggest?key=' + encodeURIComponent(inp.closest('[data-svkey]').dataset.svkey)); dl.innerHTML = (r.calls || []).map(c => `<option value="${esc(c)}">`).join(''); } catch (err) { /* ohne Vorschläge */ }
    });
    const save = async (row, del) => {
      const inp = row.querySelector('.sv-call-in'), call = del ? '' : inp.value.trim();
      if (!del && !call) { inp.focus(); return; }
      try {
        const r = await post('/api/sstv/image', { key: row.dataset.svkey, action: 'call', call });
        note(noteEl, r.call ? (EN ? `✓ ${r.call} – in the listeners log, image kept` : `✓ ${r.call} – im Hörer-Log, Bild wird behalten`) : (EN ? '✓ callsign removed' : '✓ Rufzeichen entfernt'));
        reload(); if (panelShown('panel-sstvlog')) loadSstvLog();
      } catch (err) { note(noteEl, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true); }
    };
    root.addEventListener('click', e => { const b = e.target.closest('[data-svcall]'); if (b) { e.stopPropagation(); save(b.closest('.sv-call-row'), b.dataset.svcall === 'del'); } });
    root.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.classList.contains('sv-call-in')) { e.preventDefault(); save(e.target.closest('.sv-call-row'), false); } });
  }
  const sv = { src: 'all', days: 30, keep: false, items: [], total: 0, counts: {}, open: null, pub: false, trx: false, sig: '' };
  const SVSRC = { all: EN ? 'All' : 'Alle', sat: EN ? 'Satellite' : 'Satellit', scan: 'Scan', live: 'Live' };
  try { const m = JSON.parse(localStorage.getItem('f.sstv') || '{}'); if (SVSRC[m.src]) sv.src = m.src; if ([0, 1, 7, 30].includes(m.days)) sv.days = m.days; sv.keep = !!m.keep; } catch (e) { /* Vorgabe */ }
  function svSave() { try { localStorage.setItem('f.sstv', JSON.stringify({ src: sv.src, days: sv.days, keep: sv.keep })); } catch (e) { /* egal */ } }
  function svSyncForm() { $('svDays').value = String(sv.days); $('svKeep').checked = sv.keep; }
  svSyncForm();
  async function loadSstvImgs(more, quiet) {
    const n = more ? sv.items.length : quiet ? Math.min(96, Math.max(24, sv.items.length)) : 24;
    const q = new URLSearchParams({ src: sv.src, days: String(sv.days), keep: sv.keep ? '1' : '', offset: String(more ? sv.items.length : 0), limit: String(more ? 24 : n) });
    let d; try { d = await api('/api/sstv/images?' + q); } catch (e) { if (!quiet) note($('svNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); return; }
    const items = more ? sv.items.concat(d.items) : d.items;
    const sig = JSON.stringify([items, d.total, d.counts, d.publish, d.trx]);
    if (quiet && sig === sv.sig) return;                                  // nichts Neues: nicht neu zeichnen (kein Springen)
    Object.assign(sv, { items, total: d.total, counts: d.counts || {}, pub: !!d.publish, trx: !!d.trx, sig });
    renderSstvImgs();
  }
  const svWhere = x => x.src === 'sat' ? (x.sat || (EN ? 'Satellite' : 'Satellit')) : x.src === 'live' ? 'Live' : `Scan ${x.band || ''}`.trim();
  const svWhat = x => `SSTV${x.mode ? ' · ' + esc(x.mode) : ''}${x.complete != null ? ` · ${Math.round(x.complete * 100)} %` : ''}`;
  function renderSstvImgs() {
    const box = $('svSrc'); box.innerHTML = '';
    Object.keys(SVSRC).forEach(k => {
      const n = sv.counts[k] || 0; if (k !== 'all' && !n && sv.src !== k) return;
      const c = chip(`${SVSRC[k]} <span class="n">${n}</span>`, sv.src === k);
      c.addEventListener('click', () => { sv.src = k; sv.open = null; svSave(); loadSstvImgs(); }); box.appendChild(c);
    });
    $('svSum').textContent = sv.counts.all ? `(${sv.counts.all})` : '';
    if (!sv.items.length) {
      $('svGrid').innerHTML = `<div class="muted">${sv.keep ? (EN ? 'No images with ★ in this period.' : 'Keine Bilder mit ★ in diesem Zeitraum.') : (EN ? 'No SSTV images in this period yet.' : 'Noch keine SSTV-Bilder in diesem Zeitraum.')}</div>`;
      $('svMoreRow').hidden = true; return;
    }
    const keepFocus = document.activeElement && $('svGrid').contains(document.activeElement) && document.activeElement.classList.contains('sv-call-in') ? document.activeElement.value : null;
    $('svGrid').innerHTML = sv.items.map(x => {
      const on = sv.open === x.key;
      return `<figure class="liveimg sv-tile${x.keep ? ' kept' : ''}${on ? ' sv-on' : ''}" data-sv="${esc(x.key)}" tabindex="0" role="button" aria-expanded="${on}">
        <span class="sv-thumb"><img loading="lazy" src="${esc(x.thumb)}" alt="" onerror="this.replaceWith(Object.assign(document.createElement('span'), { className: 'liveimg-noprev', textContent: '${EN ? 'no preview' : 'keine Vorschau'}' }))"></span>
        <figcaption><b>${svWhat(x)}</b>${x.keep ? ' <span class="sv-star" title="' + (EN ? 'kept' : 'behalten') + '">★</span>' : ''}<br><small>${esc(svWhere(x))} · ${esc(tfmt(x.t, { date: true }))}</small>${x.call ? `<br><span class="sv-callb no-i18n">${esc(x.call)}</span>` : x.fsk_call ? `<br><span class="liveimg-fsk no-i18n" title="${EN ? 'callsign from the FSK-ID – please check' : 'Rufzeichen aus der FSK-ID – bitte prüfen'}">FSK ${esc(x.fsk_call)}</span>` : ''}</figcaption>
      </figure>${on ? svDetail(x) : ''}`;
    }).join('');
    if (keepFocus != null) { const i = $('svGrid').querySelector('.sv-call-in'); if (i) { i.value = keepFocus; i.focus(); } }
    $('svMoreRow').hidden = sv.items.length >= sv.total;
    $('svMore').textContent = (EN ? 'Load more' : 'Weitere laden') + ` (${sv.total - sv.items.length})`;
  }
  function svDetail(x) {
    const f = x.freq_hz ? `${(x.freq_hz / 1e6).toFixed(4).replace('.', DS)} MHz` : '';
    const rows = [[EN ? 'Received' : 'Empfangen', tfmt(x.t, { date: true, year: true, sec: true })], [EN ? 'Source' : 'Quelle', svWhere(x)],
      [EN ? 'Frequency' : 'Frequenz', f], [EN ? 'Mode' : 'Betriebsart', x.mode || ''],
      [EN ? 'Complete' : 'Vollständig', x.complete != null ? `${Math.round(x.complete * 100)} %` : ''],
      [EN ? 'Signal' : 'Signal', x.snr != null ? `${String(Math.round(x.snr * 10) / 10).replace('.', DS)} dB ${EN ? 'above noise' : 'über dem Rauschen'}` : ''],
      [EN ? 'Note' : 'Hinweis', x.overload ? (EN ? 'received while the stick input was overloaded' : 'empfangen, während der Eingang des Sticks übersteuert war') : '']].filter(r => r[1]);
    return `<div class="sv-detail" data-svd="${esc(x.key)}">
      <a class="sv-big" href="${esc(x.img)}" target="_blank" rel="noopener" title="${EN ? 'open in full size' : 'in voller Größe öffnen'}"><img src="${esc(x.img)}" alt="${esc(svWhat(x).replace(/<[^>]+>/g, ''))}"></a>
      <div class="sv-info"><dl>${rows.map(r => `<dt>${esc(r[0])}</dt><dd>${esc(r[1])}</dd>`).join('')}</dl>
        ${svCallRow(x.key, x.call, x.fsk_call)}
        ${sv.pub ? `<div class="sv-pub">${pubCell(x.pub)}</div>` : ''}
        <div class="actions">
          <button type="button" class="btn btn-small" data-svact="${x.keep ? 'unkeep' : 'keep'}">${x.keep ? (EN ? '★ kept' : '★ behalten') : (EN ? '☆ keep' : '☆ behalten')}</button>
          <a class="btn btn-small" href="/files/${esc(x.file)}?dl=1" download>↓ ${EN ? 'Download' : 'Herunterladen'}</a>
          ${x.peak_id ? `<button type="button" class="btn btn-small" data-svact="hit">${EN ? '→ Hit' : '→ Treffer'}</button>` : ''}
          ${x.src === 'live' && sv.trx ? `<button type="button" class="btn btn-small" data-svact="reply">↩ ${EN ? 'Reply' : 'Antworten'}</button>` : ''}
          <button type="button" class="btn btn-small" data-svact="close">▲ ${EN ? 'close' : 'zuklappen'}</button>
        </div></div></div>`;
  }
  $('svGrid').addEventListener('click', async e => {
    if (e.target.closest('.sv-call-row')) return;
    const act = e.target.closest('[data-svact], [data-act="pub"]');
    if (act) {
      const key = act.closest('[data-svd]').dataset.svd, x = sv.items.find(y => y.key === key); if (!x) return;
      const a = act.dataset.svact || 'publish';
      if (a === 'close') { sv.open = null; renderSstvImgs(); return; }
      if (a === 'hit') { filter.id = String(x.peak_id); $('hits').innerHTML = ''; showView('hits'); loadHits(); return; }
      if (a === 'reply') { trxReply({ name: x.file, t: x.t, fsk_call: x.fsk_call, image_mode: x.mode }); return; }
      act.disabled = true;
      try {
        if (a === 'publish' && x.peak_id) await post('/api/publish/hit', { peak_id: x.peak_id });
        else await post('/api/sstv/image', { key, action: a });
        note($('svNote'), { keep: EN ? '★ kept' : '★ wird behalten', unkeep: EN ? 'no longer kept' : 'nicht mehr behalten', publish: EN ? '↑ queued for the website' : '↑ für die Webseite vorgemerkt' }[a]);
        loadSstvImgs(false, false);
      } catch (err) { note($('svNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true); act.disabled = false; }
      return;
    }
    const t = e.target.closest('[data-sv]'); if (!t) return;
    sv.open = sv.open === t.dataset.sv ? null : t.dataset.sv; renderSstvImgs();
    const d = $('svGrid').querySelector('.sv-detail'); if (d && d.scrollIntoView) d.scrollIntoView({ block: 'nearest' });
  });
  $('svGrid').addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-sv]')) { e.preventDefault(); e.target.click(); } });
  svCallWire($('svGrid'), $('svNote'), () => loadSstvImgs(false, false));
  $('svDays').addEventListener('change', () => { sv.days = Number($('svDays').value); sv.open = null; svSave(); loadSstvImgs(); });
  $('svKeep').addEventListener('change', () => { sv.keep = $('svKeep').checked; sv.open = null; svSave(); loadSstvImgs(); });
  $('svMore').addEventListener('click', () => loadSstvImgs(true));
  setInterval(() => { if (panelOpen('panel-sstvimg') && !(document.activeElement && document.activeElement.classList.contains('sv-call-in'))) loadSstvImgs(false, true); }, 60000);

  // Hörer-Log: je Rufzeichen Zahl der Bilder und zuletzt; ADIF für denselben Zeitraum
  function svDay(y, m, d) { return Math.floor((TZ.mode === 'utc' ? Date.UTC(y, m - 1, d) : wallToDate(TZ.zone, y, m, d, 0, 0).getTime()) / 1000); }
  function svLogRange() {
    const per = $('svLogPer').value, now = Math.floor(Date.now() / 1000), p = tparts(new Date());
    if (per === 'today') return [svDay(p.Y, p.M, p.D), now];
    if (per === 'year') return [svDay(p.Y, 1, 1), now];
    if (per === 'all') return [0, now];
    if (per === 'range') {
      const a = String($('svLogFrom').value || '').split('-').map(Number), b = String($('svLogTo').value || '').split('-').map(Number);
      const s = a.length === 3 ? svDay(a[0], a[1], a[2]) : 0;
      const e = b.length === 3 ? svDay(b[0], b[1], b[2] + 1) - 1 : now;
      return [s, Math.max(s, e)];
    }
    return [now - Number(per) * 86400, now];
  }
  try { const v = localStorage.getItem('f.sstvlog'); if (v && [...$('svLogPer').options].some(o => o.value === v)) $('svLogPer').value = v; else $('svLogPer').value = '30'; } catch (e) { $('svLogPer').value = '30'; }
  async function loadSstvLog() {
    const rng = $('svLogPer').value === 'range';
    $('svLogFromF').hidden = $('svLogToF').hidden = !rng;
    const [s, e] = svLogRange();
    let d; try { d = await api(`/api/sstv/log?start=${s}&end=${e}`); } catch (err) { return; }
    const SRC = { sat: EN ? 'satellite' : 'Satellit', scan: 'Scan', live: 'Live' };
    $('svLogBody').innerHTML = (d.calls || []).map(c => `<tr><td class="no-i18n"><b>${esc(c.call)}</b></td><td class="mono-num">${c.n}</td><td class="mono-num">${esc(tfmt(c.last, { date: true, label: false }))}</td><td>${esc(c.src.map(x => SRC[x] || x).join(', '))}</td></tr>`).join('')
      || `<tr><td colspan="4" class="muted">${EN ? 'No images with a callsign in this period – enter callsigns on the SSTV images.' : 'Keine Bilder mit Rufzeichen in diesem Zeitraum – Rufzeichen trägst du an den SSTV-Bildern ein.'}</td></tr>`;
    $('svLogSum').textContent = d.total ? (EN ? `${d.calls.length} callsigns · ${d.total} images` : `${d.calls.length} Rufzeichen · ${d.total} Bilder`) : '';
    $('svLogAdif').href = `/api/sstv.adi?start=${s}&end=${e}&name=${EN ? 'listeners-log' : 'hoerer-log'}`;
    $('svLogAdif').classList.toggle('disabled', !d.total);
    $('svLogAdif').setAttribute('aria-disabled', d.total ? 'false' : 'true');
    $('svLogAdif').textContent = `↓ ADIF${d.total ? ` (${d.total})` : ''}`;
  }
  $('svLogPer').addEventListener('change', () => { try { localStorage.setItem('f.sstvlog', $('svLogPer').value); } catch (e) { /* egal */ } loadSstvLog(); });
  $('svLogFrom').addEventListener('change', loadSstvLog); $('svLogTo').addEventListener('change', loadSstvLog);
  $('svLogAdif').addEventListener('click', e => { if ($('svLogAdif').classList.contains('disabled')) e.preventDefault(); });

  // ---------- Zeitpläne ----------
  const DAYS = EN ? ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] : ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
  const scSel = { days: new Set([0, 1, 2, 3, 4, 5, 6]) };
  // Profil je Zeitplan (1.8.149): Auswahl aus „Bänder & Betriebsarten“; alte Einträge ohne Profil zeigen ihre Bänder
  const schedProfs = () => ((settings && settings.band_profiles && settings.band_profiles.profiles) || []).map(p => p.name);
  function schedProfOpts(r) {
    const names = schedProfs(), cur = r ? r.profile || '' : '';
    return (r && !cur ? `<option value="" selected>${esc((EN ? 'own bands: ' : 'eigene Bänder: ') + (r.bands || []).join(', '))}</option>` : '')
      + (r && cur && !names.includes(cur) ? `<option value="${esc(cur)}" selected>${esc(cur)}</option>` : '')
      + names.map(n => `<option value="${esc(n)}"${n === cur ? ' selected' : ''}>${esc(n)}</option>`).join('');
  }
  // „läuft gerade“ / „nächstes Mal …“ / „ausgeschaltet“ und der letzte Lauf unter diesem Zeitplan
  function schedState(r, ss, on) {
    const parts = [];
    if (on) parts.push(EN ? 'running now' : 'läuft gerade');
    else if (!r.enabled) parts.push(EN ? 'switched off' : 'ausgeschaltet');
    else if (ss.expired) parts.push(EN ? 'period over' : 'Zeitraum vorbei');
    else if (ss.next) parts.push((EN ? 'next ' : 'nächstes Mal ') + tfmt(ss.next, { date: true, label: false }));
    if (settings.scan_interval_minutes === 0 && r.enabled) parts.push(EN ? 'automatic scan is off – the schedule does not scan' : 'automatischer Scan ist aus – der Zeitplan scannt nicht');
    const l = ss.last;
    if (l) {
      const res = l.status === 'success' ? `${l.peaks} ${EN ? 'hits' : 'Treffer'}` : l.status === 'running' ? (EN ? 'running' : 'läuft')
        : l.status === 'cancelled' ? (EN ? 'cancelled' : 'abgebrochen') : (EN ? 'failed' : 'fehlgeschlagen');
      parts.push(`${EN ? 'last' : 'zuletzt'} ${tfmt(l.started_at, { date: true, label: false })} · ${res}`);
    } else if (r.enabled) parts.push(EN ? 'not run yet' : 'noch nicht gelaufen');
    return esc(parts.join(' · '));
  }
  // Zeitraum (1.8.150): „14.12.–31.12.2026“, „ab 14.12.2026“, „bis 31.12.2026“ – in der Zeit des Eintrags (UTC/Ortszeit)
  function schedRange(r) {
    const f = d => { const [y, m, dd] = d.split('-'); return EN ? `${y}-${m}-${dd}` : `${dd}.${m}.${y}`; };
    const z = r.tz === 'utc' ? ' UTC' : '';
    if (r.date_from && r.date_to) return ` · ${f(r.date_from)}–${f(r.date_to)}${z}`;
    if (r.date_from) return ` · ${EN ? 'from' : 'ab'} ${f(r.date_from)}${z}`;
    if (r.date_to) return ` · ${EN ? 'until' : 'bis'} ${f(r.date_to)}${z}`;
    return '';
  }
  // Details eines Zeitplans (1.8.157): was er einstellt – Profil mit Bändern und Betriebsarten, Antenne, Zeiten
  const schedOpen = new Set();
  function schedDetail(r, sh, days) {
    const p = ((settings.band_profiles && settings.band_profiles.profiles) || []).find(x => x.name === r.profile);
    const bands = p ? p.bands : (r.bands || []), seg = p ? (p.segments || {}) : null;
    const segTxt = b => {
      const ids = seg ? (seg[b] || ['all']) : ['all'];
      if (ids.includes('all')) return seg ? (EN ? 'all modes' : 'alle Betriebsarten') : (EN ? 'modes as in the normal selection' : 'Betriebsarten wie in der normalen Auswahl');
      const bp = (bandplan || []).find(x => x.name === b);
      return ids.map(id => { const sg = bp && (bp.segments || []).find(x => x.id === id); return sg ? sg.label : id; }).join(', ');
    };
    const ant = !r.antenna ? (EN ? 'as in the scan card' : 'wie im Scan-Kasten') : r.antenna === 'auto' ? (EN ? 'automatic' : 'automatisch') : r.antenna;
    const row = (k, v) => `<div class="sk-k">${k}</div><div class="sk-v">${v}</div>`;   // Raster statt Tabelle (in der Zeitplan-Tabelle)
    return `<div class="sched-kv">
      ${row(EN ? 'Profile' : 'Profil', r.profile ? esc(r.profile) + (p ? '' : ` <span class="badge badge-off">${EN ? 'missing' : 'fehlt'}</span>`) : (EN ? '– (own bands)' : '– (eigene Bänder)'))}
      ${bands.map(b => row(esc(b), esc(segTxt(b)))).join('')}
      ${row(EN ? 'Antenna' : 'Antenne', esc(ant))}
      ${row(EN ? 'When' : 'Wann', `${esc(days)} · ${sh.from}–${sh.to} ${tzLabel()}`)}
      ${row(EN ? 'Period' : 'Zeitraum', schedRange(r).replace(/^ · /, '') || (EN ? 'no limit' : 'unbegrenzt'))}
      ${row(EN ? 'Created in' : 'Angelegt in', r.tz === 'utc' ? 'UTC' : (EN ? "the Pi's local time" : 'Ortszeit des Pi'))}
    </div>`;
  }
  $('schedList').addEventListener('toggle', e => { const d = e.target.closest && e.target.closest('[data-sdet]'); if (!d) return;
    if (d.open) schedOpen.add(d.dataset.sdet); else schedOpen.delete(d.dataset.sdet); }, true);
  function renderSchedules() {
    if (!settings) return;
    const act = settings.schedule_active;
    $('schedActiveNote').hidden = !act;
    if (act) { const sh = schedShown({ days: [tparts(new Date(), act.tz === 'utc' ? 'UTC' : (settings.pi_tzname || undefined)).wd], from: act.to, to: act.to, tz: act.tz });
      $('schedActiveNote').textContent = `Zeitplan „${act.name}“ aktiv bis ${sh.to} ${tzLabel()} – gescannt wird gerade: ${act.profile ? (EN ? `profile “${act.profile}”` : `Profil „${act.profile}“`) + ` (${act.bands.join(', ')})` : act.bands.join(', ')}`; }
    $('schedHint').dataset.pi = `${settings.pi_time} ${settings.pi_tz}`;
    const list = settings.schedules || [];
    $('schedList').innerHTML = list.length ? `<table class="table watch-table"><tbody>${list.map((r, i) => {
      const sh = schedShown(r);
      const days = sh.days.length === 7 ? 'täglich' : sh.days.map(d => DAYS[d]).join(' ');
      const ss = (settings.schedule_status || []).find(x => x.id === r.id) || {};
      const bad = ss.supported === false, on = !bad && act && (act.id ? act.id === r.id : act.name === r.name);
      return `<tr class="${on ? 'sched-now' : ''}${bad ? ' sched-bad' : ''}"><td><label class="check"><input type="checkbox" data-si="${i}" ${r.enabled ? 'checked' : ''}> <b class="no-i18n">${esc(r.name)}</b>${on ? ' <span class="badge badge-new">aktiv</span>' : ''}${bad ? ` <span class="badge badge-off">${EN ? 'inactive' : 'inaktiv'}</span>` : ''}</label>
        <small class="muted">${esc(days)} · ${sh.from}–${sh.to} ${tzLabel()}${schedRange(r)} · ${esc(r.bands.join(', '))}</small>
        <label class="sched-ant"><span class="muted">${EN ? 'Profile' : 'Profil'}</span> <select data-sprof="${i}">${schedProfOpts(r)}</select></label>
        ${(antData && antData.profiles || []).length ? `<label class="sched-ant"><span class="muted">${EN ? 'Antenna' : 'Antenne'}</span> <select data-sant="${i}">${schedAntOpts(r.antenna)}</select></label>` : ''}
        ${bad ? `<div class="sched-why">${EN ? 'The current SDR stick does not support these bands – the schedule does not apply.' : 'Der aktuelle SDR-Stick unterstützt diese Bänder nicht – der Zeitplan greift nicht.'}</div>` : `<small class="muted sched-st">${schedState(r, ss, on)}</small>`}
        <details class="sched-det" data-sdet="${esc(r.id || r.name)}"${schedOpen.has(r.id || r.name) ? ' open' : ''}><summary class="btn btn-small">${EN ? 'Details' : 'Details'}</summary>${schedDetail(r, sh, days)}</details></td>
        <td class="sched-ops"><button type="button" class="btn btn-small" data-smove="${i}" data-dir="-1"${i ? '' : ' disabled'} title="${EN ? 'up – takes precedence when schedules overlap' : 'nach oben – hat Vorrang, wenn sich Zeitpläne überschneiden'}" aria-label="${EN ? 'up' : 'nach oben'}">↑</button><button type="button" class="btn btn-small" data-smove="${i}" data-dir="1"${i < list.length - 1 ? '' : ' disabled'} title="${EN ? 'down' : 'nach unten'}" aria-label="${EN ? 'down' : 'nach unten'}">↓</button><button type="button" class="btn btn-small btn-danger" data-sdel="${i}">✕</button></td></tr>`; }).join('')}</tbody></table>
        ${list.length > 1 ? `<p class="hint">${EN ? 'If schedules overlap, the one higher up applies – change the order with ↑/↓.' : 'Überschneiden sich Zeitpläne, gilt der weiter oben stehende – die Reihenfolge änderst du mit ↑/↓.'}</p>` : ''}
        <p class="hint">${EN ? `Times in ${TZ.mode === 'utc' ? 'UTC' : "the Pi's local time"} (now ${esc(tfmt(new Date(), { date: false }))}) – switch under Settings → Station → Times.` : `Uhrzeiten in ${TZ.mode === 'utc' ? 'UTC' : 'der Ortszeit des Pi'} (jetzt ${esc(tfmt(new Date(), { date: false }))}) – umschalten unter Einstellungen → Station → Zeitangaben.`}</p>` : '<p class="muted">Noch kein Zeitplan.</p>';
    $('schedList').querySelectorAll('[data-si]').forEach(cb => cb.addEventListener('change', () => { const l = [...settings.schedules]; l[cb.dataset.si] = { ...l[cb.dataset.si], enabled: cb.checked }; saveSchedules(l); }));
    $('schedList').querySelectorAll('[data-sprof]').forEach(sel => sel.addEventListener('change', () => { if (!sel.value) return; const l = [...settings.schedules]; l[sel.dataset.sprof] = { ...l[sel.dataset.sprof], profile: sel.value }; saveSchedules(l, '✓ Profil des Zeitplans gespeichert'); }));
    $('schedList').querySelectorAll('[data-sant]').forEach(sel => sel.addEventListener('change', () => { const l = [...settings.schedules]; l[sel.dataset.sant] = { ...l[sel.dataset.sant], antenna: sel.value }; saveSchedules(l, '✓ Antenne des Zeitplans gespeichert').then(() => loadAntennas()); }));
    if (!$('scAnt').matches(':focus')) { const v = $('scAnt').value; $('scAnt').innerHTML = schedAntOpts(v); $('scAnt').closest('.field').hidden = !(antData && antData.profiles || []).length; }
    $('schedList').querySelectorAll('[data-sdel]').forEach(b => b.addEventListener('click', () => { const l = [...settings.schedules]; l.splice(Number(b.dataset.sdel), 1); saveSchedules(l); }));
    // Reihenfolge (1.8.163): oben = Vorrang bei Überschneidungen (scan_plan.active_schedule nimmt den ersten gültigen)
    $('schedList').querySelectorAll('[data-smove]').forEach(b => b.addEventListener('click', () => {
      const i = Number(b.dataset.smove), j = i + Number(b.dataset.dir), l = [...settings.schedules];
      if (j < 0 || j >= l.length) return;
      [l[i], l[j]] = [l[j], l[i]]; saveSchedules(l, EN ? '✓ order saved' : '✓ Reihenfolge gespeichert');
    }));
    $('scDays').innerHTML = ''; DAYS.forEach((d, i) => { const c = chip(d, scSel.days.has(i)); c.addEventListener('click', () => { scSel.days.has(i) ? scSel.days.delete(i) : scSel.days.add(i); renderSchedules(); }); $('scDays').appendChild(c); });
    {                                                   // Kurzzustand: aktiv / nächster / greift nicht
      const stl = settings.schedule_status || [];
      const nx = stl.filter(x => x.next).sort((a, b) => a.next - b.next)[0], nxs = nx && list.find(r => r.id === nx.id);
      const bad = list.some(r => r.enabled && (stl.find(x => x.id === r.id) || {}).supported === false);
      cardStatus('panel-sched', act ? (EN ? `active: ${act.name}` : `aktiv: ${act.name}`)
        : nxs ? (EN ? `next: ${nxs.name} ${tfmt(nx.next, { date: true })}` : `nächster: ${nxs.name} ${tfmt(nx.next, { date: true })}`)
        : list.length ? (EN ? `${list.length} schedules` : `${list.length} Zeitpläne`) : (EN ? 'none' : 'keiner'), bad);
    }
    if (!$('scProf').matches(':focus')) { const v = $('scProf').value; $('scProf').innerHTML = schedProfOpts(null); if (schedProfs().includes(v)) $('scProf').value = v; }
    const noProf = !schedProfs().length; $('scProfHint').hidden = !noProf; $('scAdd').disabled = noProf;
  }
  // Antenne je Zeitplan (1.8.35): "" = wie im Scan-Kasten, "auto" = nach Band, sonst ein Profil
  function schedAntOpts(cur) {
    const p = (antData && antData.profiles) || [];
    return `<option value="">${EN ? 'as in the scan box' : 'wie im Scan-Kasten'}</option><option value="auto"${cur === 'auto' ? ' selected' : ''}>${EN ? 'automatic by band' : 'automatisch nach Band'}</option>`
      + p.map(x => `<option value="${esc(x.id)}"${cur === x.id ? ' selected' : ''}>${esc(x.name)}</option>`).join('');
  }
  async function saveSchedules(list, okText) {
    try { const d = await post('/api/settings', { schedules: list }); settings = Object.assign(settings, d.settings); renderSchedules(); loadEstimate(); note($('schedNote'), okText || '✓ gespeichert'); return true; }
    catch (e) { note($('schedNote'), 'Fehler: ' + e.message, true); return false; }
  }
  setInterval(async () => {                               // aktiver Zeitplan wechselt mit der Uhr
    if (document.visibilityState === 'hidden') return;
    try { const d = await api('/api/settings'); Object.assign(settings, { schedule_active: d.schedule_active, pi_time: d.pi_time, pi_tz: d.pi_tz }); renderSchedules(); loadAntennas(); } catch (e) { }
  }, 60000);
  $('scAdd').addEventListener('click', async () => {
    const sc = { name: $('scName').value.trim(), from: $('scFrom').value, to: $('scTo').value, days: [...scSel.days], profile: $('scProf').value, enabled: true, date_from: $('scDateFrom').value, date_to: $('scDateTo').value, antenna: $('scAnt').value,
                 tz: TZ.mode };                                   // eingegeben in der gerade eingestellten Zeit
    if (await saveSchedules([...(settings.schedules || []), sc], '✓ Zeitplan gespeichert')) { $('scName').value = ''; $('scDateFrom').value = ''; $('scDateTo').value = ''; renderSchedules(); }
  });

  // ---------- Gehörte Stationen ----------
  // Gehörte Stationen seitenweise: „pro Seite“ im Ansicht-Profil (stations.per), Vorgabe 25 (1.8.48)
  const stPage = { offset: 0, per: [5, 10, 25, 50, 100, 250].includes(Number(localStorage.getItem('stations.per'))) ? Number(localStorage.getItem('stations.per')) : 25 };
  $('stPerPage').value = String(stPage.per);
  $('stPerPage').addEventListener('change', e => { stPage.per = Number(e.target.value); stPage.offset = 0; localStorage.setItem('stations.per', String(stPage.per)); loadStations(); });
  function stParams() { const o = { q: $('stQuery').value.trim(), band: $('stBand').value, hours: $('stDays').value };
    if (!$('stWlBox').hidden && $('stWl').value) o.wl = $('stWl').value;              // Logbuch-Filter (1.8.88)
    return new URLSearchParams(o); }
  // Stand gegen das Wavelog-Logbuch (1.8.88): neues Land, neues Band, Rufzeichen schon gearbeitet, Land bestätigt
  // POTA/SOTA: Station funkt gerade aus einem Park bzw. von einem Gipfel (1.8.102)
  function xoBadge(x, withCall) {
    if (!x) return '';
    const tip = `${x.prog} ${x.ref}${x.name ? ' – ' + x.name : ''}${x.khz ? ' · ' + x.khz + ' kHz' : ''}${x.mode ? ' ' + x.mode : ''}`;
    return ` <span class="badge badge-xota no-i18n" title="${esc((EN ? 'activating now: ' : 'gerade aktiv: ') + tip)}">${x.prog === 'SOTA' ? '⛰' : '🏞'} ${withCall && x.call ? esc(x.call) + ' ' : ''}${esc(x.prog)} ${esc(x.ref)}</span>`;
  }
  function wlBadge(w) {
    if (!w) return '';
    const tip = `${w.name} (${w.entity})`;
    if (w.new === 'entity') return ` <span class="badge wl-new" title="${esc((EN ? 'not in your logbook yet: ' : 'noch nicht im Logbuch: ') + tip)}">★ ${EN ? 'new entity' : 'neues Land'}</span>`;
    if (w.new === 'band') return ` <span class="badge wl-band" title="${esc((EN ? 'worked, but not on ' : 'gearbeitet, aber nicht auf ') + w.bands.join(', ') + ' – ' + tip)}">${EN ? 'new on' : 'neu auf'} ${esc(w.bands.join(', '))}</span>`;
    return w.worked_call ? ` <span class="badge wl-done" title="${esc((EN ? 'this callsign is in your logbook' : 'dieses Rufzeichen steht im Logbuch') + ' – ' + tip + (w.confirmed ? '' : (EN ? ' · entity not confirmed yet' : ' · Land noch nicht bestätigt')))}">✓ QSO</span>` : '';
  }
  async function loadStations() {
    let d; try { d = await api(`/api/stations?${stParams()}&limit=${stPage.per}&offset=${stPage.offset}`); } catch (e) { return; }
    const dir = b => b == null ? '' : ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'][Math.round(b / 45) % 8];
    $('stTable').innerHTML = d.stations.map(r => `<tr>
        <td><button type="button" class="linklike" data-stcall="${esc(r.call)}" title="Alle Daten zu dieser Station"><b>${esc(r.call)}</b></button> <a href="https://www.qrz.com/db/${encodeURIComponent(r.call.split('-')[0])}" target="_blank" rel="noopener" title="QRZ.com" class="muted">↗</a>${r.rare ? ` <span class="badge dx-stufe dx-${esc(r.rare.stufe)}" title="${esc((EN ? 'spotted as rare (afu.tools): ' : 'gerade selten gespottet (afu.tools): ') + (r.rare.entitaet || '') + (r.rare.band ? ' · ' + r.rare.band + ' ' + (r.rare.modus || '') : '') + (r.rare.stufe_grund ? ' – ' + r.rare.stufe_grund : ''))}">🔥 ${EN ? 'rare' : 'selten'}</span>` : ''}${r.dx ? ` <span class="badge dx-stufe dx-${esc(r.dx.stufe || 'haeufig')}" title="${esc((EN ? 'DX activity (afu.tools calendar): ' : 'DX-Aktivität (afu.tools-Kalender): ') + (r.dx.entity || '') + (r.dx.stufe_grund ? ' – ' + r.dx.stufe_grund : ''))}">DX ${esc(r.dx.entity || '')}</span>` : ''}${xoBadge(r.xota)}${wlBadge(r.wl)}</td>
        <td>${r.grid ? esc(r.grid) : r.grid_ext ? `<span class="ext-loc" title="${esc(extTip(r.grid_ext))}">≈ ${esc(r.grid_ext.loc)}</span>` : '–'}</td>
        <td>${r.distance_km != null ? `${r.grid_ext ? '≈ ' : ''}${r.distance_km} km <small class="muted">${r.bearing}° ${dir(r.bearing)}</small>` : '–'}</td>
        <td>${esc((r.bands || '').split(',').join(', '))}</td><td>${esc((r.modes || '').split(',').join(', '))}</td>
        <td>${fmtTime(r.last)}</td><td>${r.n}</td><td>${r.best_snr != null ? Math.round(r.best_snr) + ' dB' : '–'}</td></tr>`).join('')
      || (($('stQuery').value.trim() || $('stBand').value)
        ? '<tr><td colspan="8" class="muted">Keine Stationen für diese Auswahl – Rufzeichen, Band oder Zeitraum ändern.</td></tr>'
        : '<tr><td colspan="8" class="muted">Noch keine Stationen gehört – Rufzeichen kommen aus FT8/FT4, APRS, CW und RTTY.</td></tr>');
    const a = d.total ? stPage.offset + 1 : 0, b = Math.min(d.total, stPage.offset + stPage.per);
    $('stPos').textContent = `${a}–${b} von ${d.total}`;
    $('stPrev').disabled = stPage.offset === 0; $('stNext').disabled = b >= d.total;
    $('stAdif').href = `/api/stations.adi?${stParams()}`;
    $('stExtSrc').hidden = !d.qth_sources;
    if (d.qth_sources) $('stExtSrc').innerHTML = `≈ ${EN ? 'Locator not sent by the station itself – from afu.tools.' : 'Locator nicht von der Station selbst gesendet – von afu.tools.'} ${aftSrc(d.qth_sources)}`;
    stLast = d;
    if ($('mapBox').open) drawMap();
  }
  // ---------- Gehört → Logbuch (Wavelog, 1.8.89) ----------
  // Kennzahlen, je Band Länder und Felder, Karte der Locator-Felder (bestätigt/gearbeitet/nur gehört) und die QSOs
  // mit fehlenden Angaben – nur lesen; ergänzt wird in Wavelog.
  const lb = { missing: '', offset: 0, per: Number(localStorage.getItem('logbook.per')) || 25, data: null, map: null, layer: null };
  async function loadLogbook() {
    const q = new URLSearchParams({ band: $('lbBand').value, missing: lb.missing, limit: lb.per, offset: lb.offset });
    let d; try { d = await api('/api/logbook?' + q); } catch (e) { return; }
    if (!d.active) return;
    lb.data = d;
    const S = d.summary || {}, fmt = n => Number(n || 0).toLocaleString(I18N.locale);
    $('lbQsos').textContent = fmt(S.qsos); $('lbEnt').textContent = fmt(S.entities); $('lbEntC').textContent = fmt(S.confirmed);
    $('lbGrid').textContent = fmt(S.grids); $('lbGridC').textContent = fmt(S.grids_confirmed); $('lbCalls').textContent = fmt(S.calls);
    $('lbSum').textContent = S.last_qso ? (EN ? '· latest QSO ' : '· letztes QSO ') + tfmt(S.last_qso, { date: true }) : '';
    $('lbBands').innerHTML = d.per_band.map(b => `<tr><td><b>${esc(b.band)}</b></td><td>${fmt(b.qsos)}</td><td>${fmt(b.entities)}</td><td>${fmt(b.confirmed)}</td><td>${fmt(b.grids)}</td></tr>`).join('')
      || `<tr><td colspan="5" class="muted">${EN ? 'No QSOs yet.' : 'Noch keine QSOs.'}</td></tr>`;
    const cur = $('lbBand').value, opts = '<option value="">' + (EN ? 'all' : 'alle') + '</option>' + d.bands.map(b => `<option>${esc(b)}</option>`).join('');
    if ($('lbBand').dataset.h !== opts) { $('lbBand').innerHTML = opts; $('lbBand').dataset.h = opts; $('lbBand').value = d.bands.includes(cur) ? cur : ''; }
    const L_ = d.missing_labels || {}, C_ = d.missing_counts || {};
    const lab = { grid: EN ? 'without locator' : 'ohne Locator', unconfirmed: EN ? 'unconfirmed (neither LoTW nor card)' : 'unbestätigt (weder LoTW noch Karte)', entity: EN ? 'entity unknown' : 'Land nicht zuzuordnen' };
    $('lbMissing').innerHTML = Object.keys(L_).map(k => `<button type="button" class="chip${lb.missing === k ? ' on' : ''}" role="radio" aria-checked="${lb.missing === k}" data-lbm="${k}">${esc(lab[k] || L_[k])} <small>${fmt(C_[k])}</small></button>`).join('');
    $('lbMissBox').hidden = !lb.missing;
    if (lb.missing) {
      $('lbItems').innerHTML = d.items.map(x => `<tr><td><b class="no-i18n">${esc(x.call)}</b>${x.country ? ` <small class="muted">${esc(x.country)}</small>` : ''}</td><td>${fmtTime(x.time)}</td>`
        + `<td>${esc(x.band)}</td><td>${esc(x.mode)}</td><td>${esc(x.grid || '–')}</td><td>${x.lotw === 'Y' ? 'LoTW' : x.qsl === 'Y' ? (EN ? 'card' : 'Karte') : '–'}</td></tr>`).join('')
        || `<tr><td colspan="6" class="muted">${EN ? 'Nothing missing.' : 'Nichts fehlt.'}</td></tr>`;
      const a = d.total ? lb.offset + 1 : 0, b = Math.min(d.total, lb.offset + lb.per);
      $('lbPos').textContent = `${a}–${b} ${EN ? 'of' : 'von'} ${d.total}`;
      $('lbPrev').disabled = lb.offset === 0; $('lbNext').disabled = b >= d.total;
    }
    cardStatus('panel-logbook', `${fmt(S.qsos)} QSOs · ${fmt(S.entities)} ${EN ? 'entities' : 'Länder'}`);
    if ($('lbMapBox').open) drawLbMap();
  }
  async function drawLbMap() {
    const d = lb.data; if (!d) return;
    try { await loadLeaflet(); } catch (e) { $('lbMap').textContent = EN ? 'Map not available – the browser cannot reach cdnjs.cloudflare.com or OpenStreetMap.' : 'Karte nicht verfügbar – der Browser erreicht cdnjs.cloudflare.com bzw. OpenStreetMap nicht.'; return; }
    if (!lb.map) {
      lb.map = L.map('lbMap', { worldCopyJump: true, zoomSnap: 0.25, zoomDelta: 0.5 }).setView([50, 10], 3);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 10, attribution: '© OpenStreetMap' }).addTo(lb.map);
    }
    if (lb.layer) lb.layer.remove();
    lb.layer = L.layerGroup().addTo(lb.map);
    const rend = L.canvas({ padding: 0.3 }), W_ = { conf: EN ? 'confirmed' : 'bestätigt', worked: EN ? 'worked' : 'gearbeitet' };
    const cell = (g, color, op, tip) => { const lon0 = (g.charCodeAt(0) - 65) * 20 - 180 + Number(g[2]) * 2, lat0 = (g.charCodeAt(1) - 65) * 10 - 90 + Number(g[3]);
      L.rectangle([[lat0, lon0], [lat0 + 1, lon0 + 2]], { color, weight: 1, fillColor: color, fillOpacity: op, renderer: rend }).bindTooltip(tip, { sticky: true }).addTo(lb.layer); };
    for (const [g, st] of Object.entries(d.grids)) cell(g, st === 'conf' ? '#22c55e' : '#2dd4bf', st === 'conf' ? .6 : .35, `<b>${g}</b> · ${W_[st]}`);
    for (const [g, n] of Object.entries(d.heard_grids || {})) cell(g, '#f5b942', .35, `<b>${g}</b> · ${EN ? 'heard, not worked' : 'gehört, nicht gearbeitet'} · ${n} ${EN ? (n === 1 ? 'station' : 'stations') : (n === 1 ? 'Station' : 'Stationen')}`);
    setTimeout(() => lb.map.invalidateSize(), 50);
  }
  $('lbMapBox').addEventListener('toggle', () => { if ($('lbMapBox').open) drawLbMap(); });
  $('lbBand').addEventListener('change', () => { lb.offset = 0; loadLogbook(); });
  $('lbMissing').addEventListener('click', e => { const b = e.target.closest('[data-lbm]'); if (!b) return; lb.missing = lb.missing === b.dataset.lbm ? '' : b.dataset.lbm; lb.offset = 0; loadLogbook(); });
  $('lbPer').value = String(lb.per);
  $('lbPer').addEventListener('change', () => { lb.per = Number($('lbPer').value); localStorage.setItem('logbook.per', String(lb.per)); lb.offset = 0; loadLogbook(); });
  $('lbPrev').addEventListener('click', () => { lb.offset = Math.max(0, lb.offset - lb.per); loadLogbook(); });
  $('lbNext').addEventListener('click', () => { lb.offset += lb.per; loadLogbook(); });
  // ---------- Ausbreitung laut Logbuch und Gehörtem (1.8.90) ----------
  const CONT = { EU: ['Europa', 'Europe'], NA: ['Nordamerika', 'North America'], SA: ['Südamerika', 'South America'], AF: ['Afrika', 'Africa'],
                 AS: ['Asien', 'Asia'], OC: ['Ozeanien', 'Oceania'], AN: ['Antarktis', 'Antarctica'] };
  async function loadProp() {
    const bands = (lb.data && lb.data.bands) || [];
    if (!bands.length) { if (!lb.data) { await loadLogbook(); if ((lb.data || {}).bands) return loadProp(); } return; }
    const saved = localStorage.getItem('prop.band'), cur = $('prBand').value || saved;
    const opts = bands.map(b => `<option>${esc(b)}</option>`).join('');
    if ($('prBand').dataset.h !== opts) { $('prBand').innerHTML = opts; $('prBand').dataset.h = opts; }
    $('prBand').value = bands.includes(cur) ? cur : (bands.includes('20m') ? '20m' : bands[0]);
    let d; try { d = await api(`/api/logbook/propagation?band=${encodeURIComponent($('prBand').value)}&days=${$('prDays').value}`); } catch (e) { return; }
    if (!d.active) return;
    const H = [...Array(24).keys()], now = d.now_hour;
    const table = (m, tipWord) => { const max = Math.max(1, ...Object.values(m).flat());
      const rows = Object.keys(CONT).filter(c => m[c].some(Boolean)).map(c => `<tr><th title="${esc(CONT[c][EN ? 1 : 0])}">${c}</th>${H.map(h => { const v = m[c][h];
          return v ? `<td class="${h === now ? 'now' : ''}" style="--a:${(0.15 + 0.85 * Math.log(1 + v) / Math.log(1 + max)).toFixed(2)}" title="${esc(CONT[c][EN ? 1 : 0])} · ${String(h).padStart(2, '0')}: ${v} ${tipWord}">${v}</td>`
            : `<td class="h0${h === now ? ' now' : ''}"></td>`; }).join('')}</tr>`).join('');
      return rows ? `<tr><th></th>${H.map(h => `<th class="${h === now ? 'now' : ''}">${String(h).padStart(2, '0')}</th>`).join('')}</tr>` + rows
        : ''; };
    const none = `<p class="muted">${EN ? 'Nothing yet on this band.' : 'Auf diesem Band noch nichts.'}</p>`;
    const tq = table(d.qso, 'QSOs'), th = table(d.heard, EN ? 'callsigns' : 'Rufzeichen');
    $('prQso').innerHTML = tq; $('prQso').parentElement.querySelector('p.muted')?.remove(); if (!tq) $('prQso').insertAdjacentHTML('beforebegin', none);
    $('prHeard').innerHTML = th; $('prHeard').parentElement.querySelector('p.muted')?.remove(); if (!th) $('prHeard').insertAdjacentHTML('beforebegin', none);
    const names = l => l.slice(0, 4).map(c => CONT[c][EN ? 1 : 0]).join(', ');
    const hh = String(now).padStart(2, '0');
    $('prNow').innerHTML = `<b>${EN ? 'Now' : 'Jetzt'} (${hh} ${d.local ? (EN ? 'local' : 'Ortszeit') : 'UTC'}) ${esc(d.band)}:</b> `
      + (d.now_qso.length ? (EN ? 'your QSOs at this hour went to ' : 'deine QSOs um diese Stunde gingen nach ') + esc(names(d.now_qso)) : (EN ? 'no QSOs of yours at this hour' : 'um diese Stunde noch keine QSOs'))
      + ' · ' + (d.now_heard.length ? (EN ? 'Hesperos heard ' : 'Hesperos hörte ') + esc(names(d.now_heard)) : (EN ? 'Hesperos heard nothing at this hour' : 'Hesperos hörte um diese Stunde nichts'));
    $('prSum').textContent = `· ${esc(d.band)}`;
    cardStatus('panel-prop', d.band);
  }
  // Liste neu zeichnen, ohne aufgeklappte Teile (<details data-k>) wieder zuzuklappen (1.8.111)
  function keepOpenHTML(el, html) {
    const open = new Set([...el.querySelectorAll('details[data-k][open]')].map(x => x.dataset.k));
    el.innerHTML = html;
    if (open.size) el.querySelectorAll('details[data-k]').forEach(x => { if (open.has(x.dataset.k)) x.open = true; });
  }
  // ---------- Diplome und Contests laut Logbuch (1.8.92) ----------
  const AW_WHAT = { dxcc: ['Länder', 'entities'], '5bdxcc': ['Länder je Band (80/40/20/15/10 m)', 'entities per band (80/40/20/15/10 m)'], waz: ['CQ-Zonen', 'CQ zones'],
                    wac: ['Kontinente', 'continents'], was: ['US-Staaten', 'US states'] };
  async function loadAwards() {
    let d; try { d = await api('/api/logbook/awards'); } catch (e) { return; }
    if (!d.active) return;
    const fmt = n => Number(n || 0).toLocaleString(I18N.locale);
    keepOpenHTML($('awList'), d.awards.map(a => {
      const what = AW_WHAT[a.id] ? AW_WHAT[a.id][EN ? 1 : 0] : (EN ? 'grid squares' : 'Locator-Felder');
      const pw = Math.min(100, 100 * a.worked / a.target), pc = Math.min(100, 100 * a.confirmed / a.target);
      const heard = (a.heard || []).length ? `<div class="aw-heard"><span class="muted">${EN ? 'heard now:' : 'gerade gehört:'}</span>${a.heard.map(h => `<span class="badge wl-new" title="${esc(h.calls.join(', '))}">${esc(h.label)}</span>`).join('')}</div>` : '';
      const miss = a.missing && a.missing.length && a.missing.length <= 60 ? `<details data-k="${esc(a.id)}-miss"><summary>${EN ? 'missing' : 'fehlt'} (${a.missing.length})</summary><span class="mono no-i18n">${esc(a.missing.join(' · '))}</span></details>` : '';
      const unc = (a.unconfirmed || []).length ? `<details data-k="${esc(a.id)}-unc"><summary>${EN ? 'worked, not confirmed' : 'gearbeitet, nicht bestätigt'} (${a.worked - a.confirmed})</summary><span class="mono no-i18n">${esc(a.unconfirmed.join(' · '))}${a.worked - a.confirmed > a.unconfirmed.length ? ' …' : ''}</span></details>` : '';
      const bands = a.bands ? `<table class="aw-bands"><tr><th></th>${a.bands.map(b => `<th>${esc(b.band)}</th>`).join('')}</tr>`
        + `<tr><td>${EN ? 'worked' : 'gearbeitet'}</td>${a.bands.map(b => `<td>${b.worked}</td>`).join('')}</tr><tr><td>${EN ? 'confirmed' : 'bestätigt'}</td>${a.bands.map(b => `<td>${b.confirmed}</td>`).join('')}</tr></table>` : '';
      return `<div class="aw-row${a.done ? ' done' : ''}"><div class="aw-head"><span><b class="no-i18n">${esc(a.name)}</b> <small class="muted">${esc(what)}</small></span>`
        + `<span class="aw-num">${fmt(a.confirmed)} / ${fmt(a.target)} ${EN ? 'confirmed' : 'bestätigt'} · ${fmt(a.worked)} ${EN ? 'worked' : 'gearbeitet'}</span></div>`
        + `<div class="aw-bar" title="${Math.round(pc)} %"><i class="w" style="width:${pw}%"></i><i class="c" style="width:${pc}%"></i></div>${heard}${bands}${miss}${unc}</div>`;
    }).join('') || `<p class="muted">${EN ? 'No QSOs yet.' : 'Noch keine QSOs.'}</p>`);
    const c = d.contests || {};
    $('awContests').innerHTML = !c.on ? `<p class="hint">${EN ? 'Switch on the contest and DX calendar under Settings → Services & sharing → afu.tools to see contests on your bands here.' : 'Den Contest- und DX-Kalender unter Einstellungen → Dienste & Teilen → afu.tools einschalten – dann stehen hier die Contests auf deinen Bändern.'}</p>`
      : (c.contests.length ? c.contests.map(x => `<div class="cal-row${x.running ? ' cal-now' : ''}"><span class="cal-when mono-num">${x.running ? `<b>${EN ? 'now' : 'jetzt'}</b> · ${EN ? 'until' : 'bis'} ${calTime(x.end)}` : calTime(x.start)}</span>`
        + `<span class="cal-what"><b class="no-i18n">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>` : esc(x.name)}</b> <small class="muted">${esc(x.mode || '')}</small></span>`
        + `<small class="cal-extra">${esc((x.bands || []).join(' '))}</small></div>`).join('') : `<p class="muted">${EN ? 'No contest on your bands in the next 7 days.' : 'In den nächsten 7 Tagen kein Contest auf deinen Bändern.'}</p>`)
        + (c.on && c.attribution ? `<p class="hint src-note">${aftSrc(c.attribution)}</p>` : '');
    const near = d.awards.find(a => !a.done);
    $('awSum').textContent = near ? `· ${near.name} ${near.confirmed}/${near.target}` : '';
    cardStatus('panel-awards', near ? `${near.name} ${near.confirmed}/${near.target}` : '');
  }
  $('prBand').addEventListener('change', () => { localStorage.setItem('prop.band', $('prBand').value); loadProp(); });
  $('prDays').addEventListener('change', loadProp);
  // Locator von afu.tools (1.8.64): Herkunft und Alter für den Hinweis
  function extTip(e) { return EN ? `Location reported by ${e.src}, ${e.age_days} days old (afu.tools) – the station did not send a locator itself.`
    : `Standort laut ${e.src}, ${e.age_days} Tage alt (afu.tools) – die Station hat selbst keinen Locator gesendet.`; }
  // ---------- Karte (Leaflet + OpenStreetMap, wird erst beim Aufklappen geladen) ----------
  let stLast = null, map = null, mapLayer = null, leafletLoading = null;
  function loadLeaflet() {
    if (window.L) return Promise.resolve();
    if (leafletLoading) return leafletLoading;
    leafletLoading = new Promise((res, rej) => {
      const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css'; document.head.appendChild(css);
      const js = document.createElement('script'); js.src = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js'; js.onload = res; js.onerror = rej; document.head.appendChild(js);
    });
    return leafletLoading;
  }
  let mapKey = null;
  async function drawMap(force) {
    // Blättern in der Liste ändert die Karte nicht (sie zeigt alle Stationen): nur bei neuen Filtern neu laden
    if (!force && map && mapKey === stParams()) return;
    mapKey = stParams();
    try { await loadLeaflet(); } catch (e) { $('mapNote').textContent = 'Karte nicht verfügbar – der Browser erreicht cdnjs.cloudflare.com bzw. OpenStreetMap nicht.'; return; }
    if (!map) {
      // feinere Zoomstufen: Mausrad und Gesten in Viertelstufen, +/− in halben Stufen
      map = L.map('stMap', { worldCopyJump: true, zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 160, wheelDebounceTime: 30 }).setView([50, 10], 3);
      // Größe am unteren Rand ziehbar: Karte bei jeder Größenänderung neu einpassen, Höhe merken
      try { const h = localStorage.getItem('mapH'); if (h) $('stMap').style.height = h; } catch (e) { }
      if (window.ResizeObserver) new ResizeObserver(() => { map.invalidateSize(); try { localStorage.setItem('mapH', $('stMap').style.height || ''); } catch (e) { } }).observe($('stMap'));
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 15, attribution: '© OpenStreetMap' }).addTo(map);
      mapLayer = L.layerGroup().addTo(map);
    }
    mapLayer.clearLayers();
    // alle Stationen mit Locator (nicht nur die aktuelle Tabellenseite) – Zeichnen auf einer Leinwand, damit
    // auch Tausende Punkte flüssig bleiben; Linien und feste Beschriftungen nur bei überschaubarer Zahl
    let d; try { d = await api(`/api/stations/map?${stParams()}`); } catch (e) { $('mapNote').textContent = 'Karte: ' + e.message; return; }
    const pts = [], P = d.points || [];
    const color = m => /FT8|FT4/.test(m || '') ? '#38bdf8' : /APRS/.test(m || '') ? '#f5b942' : '#2dd4bf';
    // Füllfarbe nach SNR: blau (schwach, ≤ −20 dB) → grün → gelb → rot (stark, ≥ +10 dB)
    const snrColor = v => { if (v == null) return '#94a3b8'; const t = Math.max(0, Math.min(1, (v + 20) / 30));
      const stops = [[59, 130, 246], [34, 197, 94], [234, 179, 8], [239, 68, 68]], x = t * 3, i = Math.min(2, Math.floor(x)), f = x - i;
      const c = stops[i].map((a, k) => Math.round(a + (stops[i + 1][k] - a) * f)); return `rgb(${c.join(',')})`; };
    const mode = mapMode();
    const rad = Math.PI / 180;
    const dist = (a, b) => { const p1 = a[0] * rad, p2 = b[0] * rad, dl = (b[1] - a[1]) * rad;
      return Math.round(6371 * Math.acos(Math.max(-1, Math.min(1, Math.sin(p1) * Math.sin(p2) + Math.cos(p1) * Math.cos(p2) * Math.cos(dl))))); };
    const snrTxt = v => v == null ? '' : `${v > 0 ? '+' : ''}${Math.round(v)} dB`;
    const rend = L.canvas({ padding: 0.3 });
    const tip = { direction: 'top', offset: [0, -6], sticky: false, className: 'map-tip no-i18n' };   // Zusatzinfos nur beim Überfahren/Antippen
    const EN = I18N.lang === 'en', W = { st: EN ? 'station' : 'Station', sts: EN ? 'stations' : 'Stationen', best: EN ? 'best SNR' : 'bestes SNR', last: EN ? 'last' : 'zuletzt' };
    if (d.home) { L.circleMarker(d.home, { radius: 7, color: '#ffffff', fillColor: '#ef4444', fillOpacity: 1, weight: 2, renderer: rend }).bindTooltip('QTH', tip).addTo(mapLayer); pts.push(d.home); }
    if (mode === 'mesh') {
      // MeshCore-Nodes mit Position (aus der Mesh-Karte): Farbe nach Art, beim Überfahren Name, Art, Entfernung, zuletzt
      let m; try { m = await api('/api/mesh?limit=1&nlimit=1000'); } catch (e) { $('mapNote').textContent = 'Karte: ' + e.message; return; }
      const MC = { Companion: '#2dd4bf', Repeater: '#f5b942', Room: '#a78bfa', Sensor: '#94a3b8' };
      const withPos = m.nodes.filter(n => n.lat != null && n.lon != null);
      for (const n of withPos) {
        const p = [n.lat, n.lon]; pts.push(p);
        L.circleMarker(p, { radius: 6, color: '#0f172a', fillColor: MC[n.type] || '#94a3b8', fillOpacity: .95, weight: 1.5, renderer: rend })
          .bindTooltip(`<b>${esc(n.name || n.key)}</b> · ${esc(meshType(n.type))}${d.home ? ` · ${dist(d.home, p)} km` : ''}<br><small>${W.last} ${fmtTime(n.last_seen)}</small>`, tip)
          .on('click', () => { meshMapFocus = { key: n.key }; drawMap(true); })                   // Node wählen (1.8.155)
          .addTo(mapLayer);
      }
      let note = EN ? `${withPos.length} of ${m.nodes.length} MeshCore nodes on the map – only nodes that announce a position. Click a node to select it.`
        : `${withPos.length} von ${m.nodes.length} MeshCore-Nodes auf der Karte – nur Nodes, die eine Position ankündigen. Klick auf einen Node wählt ihn aus.`;
      // Ausgewählter Node (1.8.155): hervorgehoben, auf Wunsch mit Funkroute(n) aus den letzten Adverts
      let fn = meshMapFocus && withPos.find(n => n.key === meshMapFocus.key);
      if (meshMapFocus && !fn) {                                  // nur aus Adverts bekannt (1.8.156): Position von dort
        try { const x = await api(`/api/mesh/route?key=${encodeURIComponent(meshMapFocus.key)}&n=1`); if (x.node && x.node.lat != null) fn = x.node; } catch (e) { /* bleibt ohne */ }
      }
      $('mapMeshFocus').hidden = !fn;
      if (fn) {
        const fp = [fn.lat, fn.lon];
        $('mapMeshName').textContent = fn.name || fn.key;
        L.circleMarker(fp, { radius: 11, color: '#ffffff', fillColor: MC[fn.type] || '#94a3b8', fillOpacity: 1, weight: 3, renderer: rend })
          .bindTooltip(`<b>${esc(fn.name || fn.key)}</b>`, Object.assign({}, tip, { permanent: true })).addTo(mapLayer);
        if ($('mapRoute').checked) {
          let r; try { r = await api(`/api/mesh/route?key=${encodeURIComponent(fn.key)}&n=${$('mapRouteN').value}`); } catch (e) { r = { routes: [] }; }
          const { rp, lines } = drawMeshRoutes(mapLayer, fp, d.home, r.routes || [], rend, tip);
          note = !(r.routes || []).length ? (EN ? 'No route stored for this node yet (its adverts came directly or without a path).' : 'Für diesen Node ist noch kein Weg gespeichert (Adverts kamen direkt oder ohne Weg).')
            : (EN ? 'Route of the last advert: ' : 'Weg des letzten Adverts: ') + `${fn.name || fn.key} → ${lines[0] || ''} → QTH`
              + (EN ? ' · dashed = uncertain (several repeaters share the short key) or position unknown.' : ' · gestrichelt = unsicher (mehrere Repeater teilen sich den Kurzschlüssel) oder Position unbekannt.');
          setTimeout(() => map.invalidateSize(), 50);
          map.fitBounds(rp, { padding: [30, 30], maxZoom: 12 });
        } else { setTimeout(() => map.invalidateSize(), 50); map.setView(fp, 11); }
        $('mapNote').textContent = note;
        return;
      }
      $('mapNote').textContent = note;
      setTimeout(() => map.invalidateSize(), 50);
      if (pts.length > 1) map.fitBounds(pts, { padding: [20, 20], maxZoom: 10 });
      return;
    }
    if (mode === 'xota') {
      // Parks & Gipfel (1.8.102): in der Nähe (afu.tools) klein, gerade aktiviert (POTA mit Position) groß mit Rand
      let x; try { x = await api('/api/xota'); } catch (e) { $('mapNote').textContent = 'Karte: ' + e.message; return; }
      const col = t => /SOTA/.test(t) ? '#b45309' : '#22c55e';
      for (const r of x.refs || []) {
        const p = [r.lat, r.lon]; pts.push(p);
        L.circleMarker(p, { radius: 5, color: '#0f172a', fillColor: col(r.type), fillOpacity: .8, weight: 1, renderer: rend })
          .bindTooltip(`<b>${esc(r.type)} ${esc(r.ref)}</b> ${esc(r.name || '')}${r.km != null ? ` · ${String(r.km).replace('.', DS)} km` : ''}`, tip).addTo(mapLayer);
      }
      for (const a of x.spots || []) {
        const p = [a.lat, a.lon];
        L.circleMarker(p, { radius: 9, color: '#ffffff', fillColor: col(a.prog), fillOpacity: 1, weight: 2.5, renderer: rend })
          .bindTooltip(`<b>${esc(a.call)}</b> · ${esc(a.prog)} ${esc(a.ref)}<br>${esc(a.name || '')}<br>${a.khz ? esc(a.khz) + ' kHz ' : ''}${esc(a.mode || '')} · ${W.last} ${fmtTime(new Date(a.t * 1000).toISOString())}`, tip)
          .on('click', () => openStation(a.call)).addTo(mapLayer);
      }
      $('mapNote').innerHTML = esc(EN ? `${(x.refs || []).length} parks and summits nearby (afu.tools) · ${(x.spots || []).length} activations running now (POTA with position).`
        : `${(x.refs || []).length} Parks und Gipfel in der Nähe (afu.tools) · ${(x.spots || []).length} laufende Aktivierungen (POTA mit Position).`) + (x.attribution ? ' ' + aftSrc(x.attribution) : '');
      setTimeout(() => map.invalidateSize(), 50);
      if (pts.length > 1) map.fitBounds(pts, { padding: [20, 20], maxZoom: 9 });
      return;
    }
    if (mode === 'grid') {
      // Locator-Felder (4-stellig, 2° × 1°): Farbe nach Zahl der Stationen, beim Überfahren Feld, Anzahl, Rufzeichen
      const cells = new Map();
      for (const [call, lat, lon, grid, snr, modes, bands, last] of P) {
        const g = (grid || '').toUpperCase().slice(0, 4);
        if (!/^[A-R]{2}\d{2}$/.test(g)) continue;
        const c = cells.get(g) || { calls: [], best: null, last: '' };
        c.calls.push(call); if (snr != null && (c.best == null || snr > c.best)) c.best = snr; if ((last || '') > c.last) c.last = last;
        cells.set(g, c);
      }
      const maxN = Math.max(1, ...[...cells.values()].map(c => c.calls.length));
      for (const [g, c] of cells) {
        const lon0 = (g.charCodeAt(0) - 65) * 20 - 180 + Number(g[2]) * 2, lat0 = (g.charCodeAt(1) - 65) * 10 - 90 + Number(g[3]);
        const b = [[lat0, lon0], [lat0 + 1, lon0 + 2]]; pts.push(b[0], b[1]);
        const t = Math.log(1 + c.calls.length) / Math.log(1 + maxN);
        L.rectangle(b, { color: '#2dd4bf', weight: 1, fillColor: '#2dd4bf', fillOpacity: 0.15 + 0.6 * t, renderer: rend })
          .bindTooltip(`<b>${g}</b> · ${c.calls.length} ${c.calls.length === 1 ? W.st : W.sts}${c.best != null ? ` · ${W.best} ${snrTxt(c.best)}` : ''}`
            + `${d.home ? ` · ${dist(d.home, [lat0 + .5, lon0 + 1])} km` : ''}<br>${esc(c.calls.slice(0, 12).join(', '))}${c.calls.length > 12 ? ' …' : ''}<br><small>${W.last} ${fmtTime(c.last)}</small>`, tip)
          .addTo(mapLayer);
      }
    } else {
      // Rufzeichen: ein Punkt je Station, Farbe nach SNR, Rand nach Betriebsart; Details nur beim Überfahren
      const color = m => /FT8|FT4/.test(m || '') ? '#38bdf8' : /APRS/.test(m || '') ? '#f5b942' : '#2dd4bf';
      const snrColor = v => { if (v == null) return '#94a3b8'; const t = Math.max(0, Math.min(1, (v + 20) / 30));
        const stops = [[59, 130, 246], [34, 197, 94], [234, 179, 8], [239, 68, 68]], x = t * 3, i = Math.min(2, Math.floor(x)), f = x - i;
        const c = stops[i].map((a, k) => Math.round(a + (stops[i + 1][k] - a) * f)); return `rgb(${c.join(',')})`; };
      const many = P.length > 300;
      for (const [call, lat, lon, grid, snr, modes, bands, last, ext] of P) {
        const p = [lat, lon]; pts.push(p);
        if (d.home && P.length <= 150) L.polyline([d.home, p], { color: color(modes), weight: 1, opacity: .3, renderer: rend, dashArray: ext ? '3 5' : null }).addTo(mapLayer);
        // Standort von afu.tools (ext = „PSK Reporter · 8“): blasser, gestrichelter Rand
        L.circleMarker(p, { radius: many ? 4 : 6, color: color(modes), fillColor: snrColor(snr), fillOpacity: ext ? .4 : .9, weight: many ? 1 : 2, dashArray: ext ? '2 3' : null, renderer: rend })
          .on('click', () => openStation(call))
          .bindTooltip(`<b>${esc(call)}</b> ${ext ? '≈ ' : ''}${esc(grid || '')}${snr != null ? ` · SNR ${snrTxt(snr)}` : ''}${d.home ? ` · ${ext ? '≈ ' : ''}${dist(d.home, p)} km` : ''}<br>${esc((modes || '').replace(/,/g, ', '))} · ${esc((bands || '').replace(/,/g, ', '))}<br><small>${W.last} ${fmtTime(last)}</small>`
            + (ext ? `<br><small>${esc(extTip({ src: ext.split(' · ')[0], age_days: ext.split(' · ')[1] }))}</small>` : ''), tip)
          .addTo(mapLayer);
      }
    }
    $('mapNote').innerHTML = esc(`${P.length} von ${d.total_stations} Stationen auf der Karte (Zeitraum, Band und Suche wie oben) – nur Stationen, deren Locator bekannt ist (FT8 sendet ihn meist nur beim CQ-Ruf, APRS mit Position). Details beim Überfahren mit der Maus bzw. Antippen.`)
      + (d.ext ? ` ${EN ? `${d.ext} of them (pale, dashed) with a location from afu.tools.` : `Davon ${d.ext} (blass, gestrichelt) mit Standort von afu.tools.`} ${aftSrc(d.qth_sources)}` : '');
    setTimeout(() => map.invalidateSize(), 50);
    if (pts.length > 1) map.fitBounds(pts, { padding: [20, 20], maxZoom: 7 });
  }
  $('mapBox').addEventListener('toggle', () => { if ($('mapBox').open) drawMap(true); });
  // Darstellung der Karte: Rufzeichen-Punkte oder Locator-Felder (je Browser gemerkt)
  function mapMode(set) {
    let m = 'calls'; try { m = localStorage.getItem('mapMode') || 'calls'; } catch (e) { }
    if (set) { m = set; try { localStorage.setItem('mapMode', m); } catch (e) { } }
    document.querySelectorAll('[data-mm]').forEach(b => b.classList.toggle('on', b.dataset.mm === m));
    $('mapLegendCalls').hidden = m !== 'calls'; $('mapLegendGrid').hidden = m !== 'grid'; $('mapLegendMesh').hidden = m !== 'mesh'; $('mapLegendXota').hidden = m !== 'xota';
    return m;
  }
  document.querySelectorAll('[data-mm]').forEach(b => b.addEventListener('click', () => { mapMode(b.dataset.mm); if ($('mapBox').open) drawMap(true); }));
  // Funkwege zeichnen (1.8.155, ab 1.8.158 gemeinsam für die Stationskarte und die Karte im Steckbrief):
  // Absender → Repeater mit Position → QTH; Lücken und unsichere Sprünge gestrichelt. Rückgabe: Punkte, Wegtext
  function drawMeshRoutes(layer, fp, home, routes, rend, tip) {
    const rp = [fp], lines = [];
    routes.forEach((rt, ri) => {
      const seq = [{ ll: fp, sure: true }].concat(rt.path.map(hp => hp.lat != null ? { ll: [hp.lat, hp.lon], sure: hp.sure, hp } : { gap: true, hp }));
      if (home) seq.push({ ll: home, sure: true });
      let last = null, gap = false;
      for (const q of seq) {
        if (q.gap) { gap = true; continue; }
        if (last) L.polyline([last.ll, q.ll], { color: ri ? '#f97316' : '#ef4444', weight: ri ? 2.5 : 4, opacity: ri ? .55 : .9,
          dashArray: gap || !q.sure || !last.sure ? '6 7' : null, renderer: rend }).addTo(layer);
        if (q.hp) { L.circleMarker(q.ll, { radius: 7, color: '#ef4444', fillColor: '#ffffff', fillOpacity: 1, weight: 2.5, renderer: rend })
          .bindTooltip(`<b>${esc(q.hp.name || q.hp.h)}</b> (${esc(q.hp.h)})${q.sure ? '' : `<br><small>${EN ? 'uncertain – also possible: ' : 'unsicher – möglich wären auch: '}${esc((q.hp.alt || []).join(', ') || '?')}</small>`}`, tip).addTo(layer); rp.push(q.ll); }
        last = q; gap = false;
      }
      if (ri === 0) lines.push(rt.path.map(hp => hp.lat != null ? (hp.name || hp.h) + (hp.sure ? '' : '?') : `${hp.h} (${EN ? 'position unknown' : 'Position unbekannt'})`).join(' → '));
    });
    if (home) rp.push(home);
    return { rp, lines };
  }
  // Karte im Steckbrief (1.8.158): statt zur Stationskarte zu springen – man bleibt im MeshCore-Block
  async function nodeMap(box, key, routeN) {
    try { await loadLeaflet(); } catch (e) { box.innerHTML = `<p class="muted">${EN ? 'Map not available – the browser cannot reach the map service.' : 'Karte nicht verfügbar – der Browser erreicht den Kartendienst nicht.'}</p>`; return; }
    let r; try { r = await api(`/api/mesh/route?key=${encodeURIComponent(key)}&n=${routeN || 1}`); } catch (e) { r = {}; }
    const n = r.node;
    if (!n || n.lat == null) { box.innerHTML = `<p class="muted">${EN ? 'No position known for this node.' : 'Für diesen Node ist keine Position bekannt.'}</p>`; return; }
    if (box._map) { box._map.remove(); box._map = null; }
    box.innerHTML = '<div class="node-map-canvas"></div><p class="hint node-map-note"></p>';
    const m = L.map(box.querySelector('.node-map-canvas'), { zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 160 });
    box._map = m;
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '© OpenStreetMap' }).addTo(m);
    const rend = L.canvas({ padding: 0.3 }), tip = { direction: 'top', offset: [0, -6], className: 'map-tip no-i18n' }, layer = L.layerGroup().addTo(m);
    const fp = [n.lat, n.lon];
    if (r.qth) L.circleMarker(r.qth, { radius: 7, color: '#ffffff', fillColor: '#ef4444', fillOpacity: 1, weight: 2, renderer: rend }).bindTooltip('QTH', tip).addTo(layer);
    L.circleMarker(fp, { radius: 10, color: '#ffffff', fillColor: '#2dd4bf', fillOpacity: 1, weight: 3, renderer: rend })
      .bindTooltip(`<b>${esc(n.name || n.key)}</b>`, Object.assign({}, tip, { permanent: true })).addTo(layer);
    const note = box.querySelector('.node-map-note');
    if (routeN) {
      const { rp, lines } = drawMeshRoutes(layer, fp, r.qth, r.routes || [], rend, tip);
      note.textContent = !(r.routes || []).length ? (EN ? 'No route stored for this node yet (its adverts came directly or without a path).' : 'Für diesen Node ist noch kein Weg gespeichert (Adverts kamen direkt oder ohne Weg).')
        : (EN ? 'Route of the last advert: ' : 'Weg des letzten Adverts: ') + `${n.name || n.key} → ${lines[0] || ''} → QTH`
          + (EN ? ' · dashed = uncertain or position unknown.' : ' · gestrichelt = unsicher oder Position unbekannt.');
      setTimeout(() => { m.invalidateSize(); m.fitBounds(rp, { padding: [25, 25], maxZoom: 13 }); }, 60);
    } else {
      const qs = { node: EN ? 'position of your node' : 'Position deines Nodes', server: EN ? 'position of your room server' : 'Position deines Room-Servers', grid: EN ? 'centre of the locator square – set a position on the node for more accuracy' : 'Mitte des Locator-Felds – für mehr Genauigkeit am Node eine Position einstellen' }[r.qth_src] || '';
      note.textContent = r.qth ? (EN ? `Red: your QTH (${qs}).` : `Rot: dein QTH (${qs}).`) : '';
      setTimeout(() => { m.invalidateSize(); if (r.qth) m.fitBounds([fp, r.qth], { padding: [25, 25], maxZoom: 13 }); else m.setView(fp, 12); }, 60);
    }
  }
  // MeshCore-Node auf der Stationskarte (1.8.155): per Klick auf den Punkt ausgewählt
  let meshMapFocus = null;
  ['mapRoute', 'mapRouteN'].forEach(id => $(id).addEventListener('change', () => drawMap(true)));
  $('mapMeshClear').addEventListener('click', () => { meshMapFocus = null; drawMap(true); });
  mapMode();

  // ---------- Übersicht einer Station (alle gesammelten Daten) ----------
  async function openStation(call, offset) {
    call = String(call || '').trim().toUpperCase(); if (!call) return;
    let d; try { d = await api(`/api/station?call=${encodeURIComponent(call)}&limit=200&offset=${offset || 0}`); } catch (e) { toast(e.message); return; }
    $('stdCall').textContent = d.call;
    $('stdQrz').href = `https://www.qrz.com/db/${encodeURIComponent(d.call.split('-')[0])}`;
    const snr = v => v == null ? '–' : `${v > 0 ? '+' : ''}${Math.round(v)} dB`;
    const dir = b => b == null ? '' : ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'][Math.round(b / 45) % 8];
    if (!d.found) {
      $('stdBody').innerHTML = `<p class="muted">Kein Eintrag für ${esc(d.call)}.</p>` + (d.similar.length ? `<p>Ähnlich: ${d.similar.map(c => `<button type="button" class="linklike" data-stcall="${esc(c)}">${esc(c)}</button>`).join(', ')}</p>` : '');
    } else {
      const S = d.summary;
      const gridRows = d.grids.map(g => `<tr${g.grid.slice(0, 4) === (S.grid || '').slice(0, 4) ? ' class="sel"' : ''}><td class="no-i18n"><b>${esc(g.grid)}</b></td><td class="mono-num">${g.n}×</td>`
        + `<td>${g.distance_km != null ? `${g.distance_km} km ${g.bearing}° ${dir(g.bearing)}` : '–'}</td><td>${fmtTime(g.first)} – ${fmtTime(g.last)}</td>`
        + `<td class="no-i18n mono">${esc((g.example || '').replace(/^Live: /, ''))}</td></tr>`).join('');
      const per = d.per_band.map(x => `<span class="badge badge-band">${esc(x.band || '?')}</span> ${esc(x.mode || '')} ${x.n}× · ${snr(x.best_snr)}`).join(' &nbsp; ');
      const recs = d.receptions.map(r => `<tr><td class="mono-num">${fmtTime(r.time)}</td><td>${esc(r.band || '')}</td>`
        + `<td class="mono-num">${r.freq_hz ? (r.freq_hz / 1e6).toFixed(4) : ''}</td><td>${esc(r.mode || '')}</td><td class="mono-num">${snr(r.snr)}</td>`
        + `<td class="no-i18n">${esc(r.grid || '')}</td><td class="no-i18n mono">${esc((r.info || '').replace(/^Live: /, ''))}</td><td>${esc(r.antenna || '')}</td>`
        + `<td>${r.source === 'live' ? 'Live' : r.peak_id ? `<button type="button" class="linklike" data-hitid="${r.peak_id}">Treffer</button>` : 'Scan'}</td></tr>`).join('');
      const a = d.total ? d.offset + 1 : 0, b = Math.min(d.total, d.offset + d.limit);
      $('stdBody').innerHTML = `
        <div class="kv-grid">
          <div><b>${d.total}</b><span>Empfänge</span></div>
          <div><b>${fmtTime(S.first)}</b><span>zuerst gehört</span></div>
          <div><b>${fmtTime(S.last)}</b><span>zuletzt gehört</span></div>
          <div><b>${snr(S.best_snr)}</b><span>bestes SNR</span></div>
          <div><b class="no-i18n"${S.grid_ext && !S.grid ? ` title="${esc(extTip(S.grid_ext))}"` : ''}>${S.grid ? esc(S.grid) : S.grid_ext ? '≈ ' + esc(S.grid_ext.loc) : '–'}</b><span>Standort auf der Karte${S.distance_km != null ? ` · ${S.grid_ext && !S.grid ? '≈ ' : ''}${S.distance_km} km ${S.bearing}°` : ''}${S.grid_ext && !S.grid ? `<br>${esc(extTip(S.grid_ext))} ${aftSrc(d.qth_sources)}` : ''}</span></div>
        </div>
        <h3>Gesendete Locatoren</h3>
        ${d.grids.length ? `<div class="table-wrap"><table class="table"><thead><tr><th>Locator</th><th>Anzahl</th><th>Entfernung</th><th>Zeitraum</th><th>Beispiel</th></tr></thead><tbody>${gridRows}</tbody></table></div>
          <p class="hint">Auf der Karte steht die Station im am häufigsten gesendeten Feld (markiert). Weichen einzelne Locatoren ab, war die Station unterwegs (/P, /M) – oder es war ein Dekodierfehler; die Beispielnachricht zeigt, woher der Locator stammt.</p>`
          : '<p class="muted">Diese Station hat keinen Locator gesendet (FT8 meist nur beim CQ-Ruf) – darum nicht auf der Karte.</p>'}
        <h3>Bänder und Betriebsarten</h3><p>${per || '–'}</p>
        <h3>Alle Empfänge <small class="muted">${a}–${b} / ${d.total}</small></h3>
        <div class="table-wrap"><table class="table st-recs"><thead><tr><th>Zeit (${tzLabel()})</th><th>Band</th><th>MHz</th><th>Art</th><th>SNR</th><th>Locator</th><th>Nachricht</th><th>Antenne</th><th>Quelle</th></tr></thead><tbody>${recs}</tbody></table></div>
        <div class="actions"><button type="button" class="btn" id="stdPrev" ${d.offset ? '' : 'disabled'}>◀ neuer</button><button type="button" class="btn" id="stdNext" ${b >= d.total ? 'disabled' : ''}>älter ▶</button></div>`;
      $('stdPrev').addEventListener('click', () => openStation(d.call, Math.max(0, d.offset - d.limit)));
      $('stdNext').addEventListener('click', () => openStation(d.call, d.offset + d.limit));
    }
    $('stDetail').hidden = false;
  }
  $('stdClose').addEventListener('click', () => { $('stDetail').hidden = true; });
  $('stDetail').addEventListener('click', e => { if (e.target === $('stDetail')) $('stDetail').hidden = true; });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('stDetail').hidden) $('stDetail').hidden = true; });
  document.addEventListener('click', e => {
    const c = e.target.closest('[data-stcall]'); if (c) { e.preventDefault(); openStation(c.dataset.stcall); return; }
    const h = e.target.closest('[data-hitid]');
    if (h) { $('stDetail').hidden = true; filter.id = h.dataset.hitid; $('hits').innerHTML = ''; showView('hits'); loadHits(); }
  });
  $('stOpen').addEventListener('keydown', e => { if (e.key === 'Enter') openStation(e.target.value); });
  $('stOpen').addEventListener('change', e => { if ([...$('stOpenList').options].some(o => o.value === e.target.value.toUpperCase())) openStation(e.target.value); });
  let stOpenT = null;
  $('stOpen').addEventListener('input', e => {
    clearTimeout(stOpenT); const v = e.target.value.trim(); if (v.length < 2) return;
    stOpenT = setTimeout(async () => { try { const d = await api(`/api/stations?q=${encodeURIComponent(v)}&hours=0&limit=15&offset=0`);
      $('stOpenList').innerHTML = d.stations.map(r => `<option value="${esc(r.call)}">${esc(r.grid || '')} · ${r.n}×</option>`).join(''); } catch (err) { } }, 250);
  });

  // ---------- Bildanzeige im Fenster (Wasserfall, SSTV …) ----------
  function openLightbox(src, title) {
    let lb = $('lightbox');
    if (!lb) {
      lb = document.createElement('div'); lb.id = 'lightbox'; lb.className = 'lightbox-bg';
      lb.innerHTML = '<div class="lightbox-box"><div class="lightbox-head"><span class="lightbox-title"></span><a class="lightbox-open" target="_blank" rel="noopener">↗ Original</a><button type="button" class="lightbox-close" aria-label="Schließen">✕</button></div><img alt=""></div>';
      document.body.appendChild(lb);
      lb.addEventListener('click', e => { if (e.target === lb || e.target.classList.contains('lightbox-close')) lb.hidden = true; });
      document.addEventListener('keydown', e => { if (e.key === 'Escape') lb.hidden = true; });
    }
    lb.querySelector('img').src = src; lb.querySelector('.lightbox-open').href = src;
    lb.querySelector('.lightbox-title').textContent = title || '';
    lb.hidden = false;
  }
  document.addEventListener('click', e => {
    const a = e.target.closest('a.lightbox');
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;           // Strg-Klick: wie bisher neuer Tab
    e.preventDefault(); openLightbox(a.getAttribute('href'), a.dataset.title);
  });

  // ---------- Störlinien ----------
  async function loadInterf() {
    let d; try { d = await api('/api/interference'); } catch (e) { return; }
    $('interfTable').innerHTML = d.lines.map(r => `<tr class="${r.ignored ? 'muted' : ''}">
        <td>${esc(r.band)}</td><td class="mono-num">${(r.rf_hz / 1e6).toFixed(4)}</td><td>${r.source === 'scan' ? 'Scans' : esc(r.source)}</td>
        <td>${fmtTime(r.first)}</td><td>${fmtTime(r.last)}</td><td>${r.n}</td>
        <td><button type="button" class="btn btn-small" data-interf="${r.id}" data-ign="${r.ignored ? 0 : 1}">${r.ignored ? 'doch Störung' : 'keine Störung'}</button></td></tr>`).join('')
      || '<tr><td colspan="7" class="muted">Noch keine Störlinien erkannt.</td></tr>';
    $('interfHidden').textContent = d.hidden_hits ? `${d.hidden_hits} Treffer als Störlinie ausgeblendet – unter Treffer mit „Störlinien“ einblenden.` : '';
    $('interfTable').querySelectorAll('[data-interf]').forEach(b => b.addEventListener('click', async () => {
      try { await post('/api/interference', { id: Number(b.dataset.interf), ignored: b.dataset.ign === '1' }); loadInterf(); } catch (e) { toast(e.message); }
    }));
  }

  // ---------- UKW-Senderliste (RDS) ----------
  async function loadFm() {
    let d; try { d = await api('/api/fmstations'); } catch (e) { return; }
    $('fmTable').innerHTML = d.stations.map(r => `<tr>
        <td class="mono-num">${(r.freq_khz / 1000).toFixed(1)}</td><td><b class="rds-name">${esc(r.ps || '–')}</b></td><td>${esc(r.pi || '')}${r.ecc ? ` <small class="muted">${esc(r.ecc)}</small>` : ''}</td>
        <td>${esc(r.pty || '')}</td><td class="wrap">${esc(r.now_playing || r.rt || '')}</td><td>${r.last_snr != null ? Math.round(r.last_snr) + ' dB' : '–'}${r.best_snr != null && r.best_snr > (r.last_snr ?? -99) + 0.5 ? ` <small class="muted">(max ${Math.round(r.best_snr)})</small>` : ''}</td><td>${fmtTime(r.last)}</td><td>${r.n}</td></tr>`).join('')
      || '<tr><td colspan="8" class="muted">Noch keine UKW-Sender – Band „Rundfunk“ unter Scan einschalten.</td></tr>';
  }

  // ---------- Mesh (MeshCore-Node am USB, bin/mesh.py) ----------
  const meshType = t => EN ? t : ({ Companion: 'Companion', Repeater: 'Repeater', Room: 'Raum', Sensor: 'Sensor' }[t] || t);
  const meshRole = r => EN ? ({ 'Room-Server': 'Room server' }[r] || r) : r;
  // Nachrichten seitenweise wie die Nodes (1.8.56), „pro Seite“ im Ansicht-Profil (meshmsgs.per), Vorgabe 25
  const meshPage = { offset: 0, per: [5, 10, 25, 50, 100, 250].includes(Number(localStorage.getItem('meshmsgs.per'))) ? Number(localStorage.getItem('meshmsgs.per')) : 25, rows: [], total: 0 };
  $('meshMsgsPer').value = String(meshPage.per);
  $('meshMsgsPer').addEventListener('change', e => { meshPage.per = Number(e.target.value); meshPage.offset = 0; localStorage.setItem('meshmsgs.per', e.target.value); loadMesh(); });
  $('meshMsgsPrev').addEventListener('click', () => { meshPage.offset = Math.max(0, meshPage.offset - meshPage.per); loadMesh(); });
  $('meshMsgsNext').addEventListener('click', () => { meshPage.offset += meshPage.per; loadMesh(); });
  // gehörte Nodes seitenweise, „pro Seite“ im Ansicht-Profil (meshnodes.per), Vorgabe 25
  const meshNodesPage = { offset: 0, per: [5, 10, 25, 50, 100, 250].includes(Number(localStorage.getItem('meshnodes.per'))) ? Number(localStorage.getItem('meshnodes.per')) : 25 };
  $('meshNodesPer').value = String(meshNodesPage.per);
  $('meshNodesPer').addEventListener('change', e => { meshNodesPage.per = Number(e.target.value); meshNodesPage.offset = 0; localStorage.setItem('meshnodes.per', e.target.value); loadMesh(); });
  $('meshNodesPrev').addEventListener('click', () => { meshNodesPage.offset = Math.max(0, meshNodesPage.offset - meshNodesPage.per); loadMesh(); });
  $('meshNodesNext').addEventListener('click', () => { meshNodesPage.offset += meshNodesPage.per; loadMesh(); });
  // empfangene Adverts seitenweise (1.8.58), „pro Seite“ im Ansicht-Profil (meshadv.per)
  // Nachrichten, gehörte Nodes und Adverts in einem Block mit Umschalter (1.8.74) – Wahl im Ansicht-Profil (mesh.tab)
  // ⚙ Einstellungen als eigener Reiter (1.8.126): Node, Kanäle, Bot, Webseite, Anschluss – getrennt vom Inhalt
  // ✎ Senden als eigener Reiter (1.8.150): der Schreibkasten über den Reitern ließ die Liste beim Umschalten springen
  function meshTab(tab) {
    if (!['msgs', 'send', 'nodes', 'adv', 'reach', 'find', 'contacts', 'set'].includes(tab)) tab = 'msgs';
    if (tab === 'send' && $('meshTabSendBtn').hidden) tab = 'msgs';          // Schreiben nur mit verbundenem Node (1.8.150)
    $('panel-mesh').classList.toggle('mesh-set-mode', tab === 'set');
    if (tab === 'set') setTimeout(() => { wpMeshLoad(); meshBotLoad(); meshScopeLoad(); }, 0);
    if (tab === 'contacts') setTimeout(() => meshContactsLoad(), 0);
    if (tab === 'reach') setTimeout(() => meshReachLoad(), 0);
    if (tab === 'find') setTimeout(() => { const q = document.querySelector('#meshFinder .mf-q'); if (q && q.offsetParent) q.focus(); }, 0);   // gleich tippen (1.8.161)
    document.querySelectorAll('#meshTabs [data-meshtab]').forEach(b => { const on = b.dataset.meshtab === tab; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    document.querySelectorAll('#panel-mesh [data-meshpane]').forEach(p => { p.hidden = p.dataset.meshpane !== tab; });
    return tab;
  }
  meshTab(localStorage.getItem('mesh.tab'));
  // Aufklappen eines MeshCore-Blocks beginnt immer beim ersten Reiter (1.8.156)
  [['panel-mesh', () => localStorage.setItem('mesh.tab', meshTab('msgs'))],
   ['panel-meshsrv', () => document.querySelectorAll('#panel-meshsrv .mesh-server').forEach(el => { if (el._svReset) el._svReset(); })]]
    .forEach(([id, first]) => {
      const p = $(id); if (!p) return;
      let was = p.classList.contains('folded');
      new MutationObserver(() => { const now = p.classList.contains('folded'); if (was && !now) first(); was = now; })
        .observe(p, { attributes: true, attributeFilter: ['class'] });
    });
  // ---------- Node-Suche und Steckbrief (1.8.154) ----------
  // Suche nach Name oder Schlüsselanfang; Steckbrief mit allem, was der Pi über einen Node weiß; eigene Kontaktliste
  // und „am Node speichern“. Gleiche Suche im Companion- und im Room-Server-Block. Namen in den Listen: Mouseover
  // zeigt eine Kurzinfo, Klick (auf dem Handy Antippen) öffnet den Steckbrief.
  const nodeInfoCache = new Map();
  async function nodeInfo(key) {
    const c = nodeInfoCache.get(key);
    if (c && Date.now() - c.t < 120000) return c.d;
    const d = await api('/api/mesh/node?key=' + encodeURIComponent(key));
    nodeInfoCache.set(key, { t: Date.now(), d }); return d;
  }
  async function nodeKeyByName(name) {
    const d = await api('/api/mesh/search?q=' + encodeURIComponent(name));
    const ns = d.nodes || [], lc = String(name).toLowerCase();   // nur genau dieser Name – nie „der erste Treffer“ (1.8.159)
    const hit = ns.find(n => n.name === name) || ns.find(n => String(n.name).toLowerCase() === lc);
    return hit ? hit.key : null;
  }
  const meshTypeT = t => meshType(t);
  function nodeShort(d) {
    const a = d.adverts || {};
    return [meshTypeT(d.type), d.km != null ? meshDistT(d.km) : '', d.last_seen ? (EN ? 'last heard ' : 'zuletzt gehört ') + tfmt(d.last_seen, { date: true }) : '',
      a.last_snr != null ? `SNR ${meshSnr(a.last_snr)}` : ''].filter(Boolean).join(' · ');
  }
  // Telemetrie (1.8.157): auf Knopfdruck vom Node abgefragt, die letzte Antwort bleibt gespeichert
  const TELEM = { voltage: ['Spannung', 'Voltage'], temperature: ['Temperatur', 'Temperature'], humidity: ['Luftfeuchte', 'Humidity'],
    pressure: ['Luftdruck', 'Pressure'], illuminance: ['Helligkeit', 'Light'], percentage: ['Anteil', 'Percentage'], current: ['Strom', 'Current'],
    power: ['Leistung', 'Power'], energy: ['Energie', 'Energy'], altitude: ['Höhe', 'Altitude'], analog_in: ['Analogwert', 'Analog value'],
    digital_in: ['Digitaleingang', 'Digital input'], presence: ['Anwesenheit', 'Presence'], concentration: ['Konzentration', 'Concentration'],
    distance: ['Entfernung', 'Distance'], direction: ['Richtung', 'Direction'], frequency: ['Frequenz', 'Frequency'], switch: ['Schalter', 'Switch'],
    gps: ['GPS-Position', 'GPS position'] };
  // 1.8.179: mehrere Temperaturen auf demselben Kanal – MeshCore hängt die Temperatur im Prozessor-Chip immer als
  // letzte an (nach den Sensoren des Geräts, z. B. dem Fühler im T1000-E); die davor kommen von Sensoren
  function tempWhich(vals, i) {
    const v = vals[i];
    if (v.type !== 'temperature') return '';
    const same = vals.map((x, j) => j).filter(j => vals[j].type === 'temperature' && vals[j].ch === v.ch);
    if (same.length < 2) return '';
    return ` <small class="muted">(${i === same[same.length - 1] ? (EN ? 'chip' : 'Chip') : (EN ? 'sensor' : 'Sensor')})</small>`;
  }
  function nodeTelem(t) {
    if (!t || !(t.values || []).length) return `<p class="muted node-telem">${EN ? 'Telemetry: not requested yet' : 'Telemetrie: noch nicht abgefragt'}</p>`;
    const val = v => v.type === 'gps' ? (v.value && v.lat != null ? `${dn(v.lat, 5)}, ${dn(v.lon, 5)}` : v.value ? (EN ? 'present' : 'vorhanden') : (EN ? 'no fix' : 'kein Fix'))
      : `${dn(v.value, v.unit === 'V' ? 2 : null)}${v.unit ? ' ' + v.unit : ''}`;
    return `<div class="node-telem"><h5 class="node-sec-h">📡 ${EN ? 'Telemetry' : 'Telemetrie'} <span class="node-sec-t">${tfmt(t.time, { date: true, year: true })}</span></h5>
      <table class="kv"><tbody>${t.values.map((v, i) => `<tr><th>${esc((TELEM[v.type] || [v.type, v.type])[EN ? 1 : 0])}${tempWhich(t.values, i)}${v.ch > 1 ? ` <small class="muted">(${EN ? 'ch.' : 'Kanal'} ${v.ch})</small>` : ''}</th><td>${esc(val(v))}</td></tr>`).join('')}</tbody></table></div>`;
  }
  // Kennwortfeld unter „Telemetrie abfragen“ (1.8.162): erscheint, sobald eine Abfrage ohne Anmeldung nichts brachte –
  // viele Repeater geben Telemetrie nur angemeldeten Nutzern. Das Kennwort bleibt nur im Feld (nicht gespeichert).
  // Seit 1.8.163 merkt sich der Pi, welcher Node ein Kennwort will (telem_login): dann steht das Feld gleich da.
  const telemPw = new Set();                                   // Schlüssel, bei denen das Feld offen ist
  const telemPwBox = (k, need) => telemPw.has(k) || need ? `<span class="node-telem-pw"><input type="password" class="nt-pw" maxlength="15" autocomplete="off"
      placeholder="${EN ? 'password of the node' : 'Kennwort des Nodes'}" aria-label="${EN ? 'password of the node' : 'Kennwort des Nodes'}">
      <button type="button" class="btn btn-small" data-nc="telempw">${EN ? 'Log in and request again' : 'Anmelden und erneut abfragen'}</button></span>` : '';
  // 1.8.165: Status und Nachbarn eines Repeaters (Abfrage im Steckbrief, letztes Ergebnis gemerkt)
  const dur = s => s == null ? '–' : s < 3600 ? `${Math.round(s / 60)} min` : s < 172800 ? `${dn(s / 3600, 1)} h` : `${Math.round(s / 86400)} ${EN ? 'days' : 'Tage'}`;
  const num = v => v == null ? '–' : Number(v).toLocaleString(I18N.locale);
  function nodeStatus(st) {
    if (!st) return '<div class="node-status"></div>';
    const r = (k, v) => `<tr><th>${k}</th><td>${v}</td></tr>`;
    return `<div class="node-status"><h5 class="node-sec-h">📊 Status <span class="node-sec-t">${tfmt(st.time, { date: true, year: true })}</span></h5><table class="kv"><tbody>
      ${r(EN ? 'Battery' : 'Akku', st.battery_mv ? `${dn(st.battery_mv / 1000, 2)} V` : '–')}
      ${r(EN ? 'Running for' : 'Läuft seit', dur(st.uptime_s))}
      ${r(EN ? 'Noise floor' : 'Grundrauschen', `${st.noise_floor} dBm`)}
      ${r(EN ? 'Last received' : 'Zuletzt empfangen', `RSSI ${st.last_rssi} dBm · SNR ${dn(st.last_snr, 1)} dB`)}
      ${r(EN ? 'Packets received' : 'Pakete empfangen', `${num(st.recv)} (Flood ${num(st.recv_flood)} · ${EN ? 'direct' : 'direkt'} ${num(st.recv_direct)})`)}
      ${r(EN ? 'Packets sent' : 'Pakete gesendet', `${num(st.sent)} (Flood ${num(st.sent_flood)} · ${EN ? 'direct' : 'direkt'} ${num(st.sent_direct)})`)}
      ${r(EN ? 'Duplicates' : 'Doppelte', `Flood ${num(st.dup_flood)} · ${EN ? 'direct' : 'direkt'} ${num(st.dup_direct)}`)}
      ${r(EN ? 'Airtime' : 'Sendezeit', dur(st.airtime_s) + (st.uptime_s ? ` (${dn(st.airtime_s / st.uptime_s * 100, 1)} %)` : ''))}
      ${st.rx_airtime_s != null ? r(EN ? 'Receive time' : 'Empfangszeit', dur(st.rx_airtime_s)) : ''}
      ${r(EN ? 'Send queue' : 'Warteschlange', `${st.tx_queue}${st.queue_full ? ` · ${EN ? 'full' : 'voll'} ${num(st.queue_full)}×` : ''}`)}
      </tbody></table></div>`;
  }
  function nodeTrace(t) {                                   // „Ping“ per Trace (1.8.167)
    if (!t) return '<div class="node-trace"></div>';
    if (!t.ok) return `<div class="node-trace"><h5 class="node-sec-h">📶 Ping <span class="node-sec-t">${tfmt(t.time, { date: true, year: true })}</span></h5><p class="warn-text">${t.kind === 'discover'
      ? (EN ? 'No answer – not reachable just now, or the node gives its telemetry to nobody (then it never answers a ping).' : 'Keine Antwort – gerade nicht erreichbar, oder der Node gibt seine Telemetrie an niemanden heraus (dann antwortet er nie auf einen Ping).')
      : (EN ? 'No answer – not reachable over the known path just now.' : 'Keine Antwort – über den bekannten Weg gerade nicht erreichbar.')}</p></div>`;
    const hop = h => `${h.name ? `<b>${esc(h.name)}</b>` : `<span class="mono-num">${esc(h.h)}</span>`}${h.snr != null ? ` <small class="muted">${dn(h.snr, 1)} dB</small>` : ''}`;
    if (t.kind === 'discover') {                                // Companion: Wegsuche (1.8.173) – Weg hin und zurück
      const way = w => (w || []).length ? w.map(hop).join(' › ') : (EN ? 'direct' : 'direkt');
      return `<div class="node-trace"><h5 class="node-sec-h">📶 Ping <span class="node-sec-t">${tfmt(t.time, { date: true, year: true })}</span></h5>
        <p><span class="ok-text">✓ ${EN ? 'reachable' : 'erreichbar'}</span> · ${EN ? 'round trip' : 'hin und zurück'} ${dn(t.rtt_s, 1)} s</p>
        <table class="kv"><tbody><tr><th>${EN ? 'There' : 'Hin'}</th><td class="no-i18n">${way(t.out)}</td></tr><tr><th>${EN ? 'Back' : 'Zurück'}</th><td class="no-i18n">${way(t.back)}</td></tr></tbody></table></div>`;
    }
    return `<div class="node-trace"><h5 class="node-sec-h">📶 Ping <span class="node-sec-t">${tfmt(t.time, { date: true, year: true })}</span></h5>
      <p><span class="ok-text">✓ ${EN ? 'reachable' : 'erreichbar'}</span> · ${EN ? 'round trip' : 'hin und zurück'} ${dn(t.rtt_s, 1)} s</p>
      <p class="no-i18n">${(t.path || []).map(hop).join(' › ')} › ${EN ? 'me' : 'ich'}${t.final_snr != null ? ` <small class="muted">${dn(t.final_snr, 1)} dB</small>` : ''}</p></div>`;
  }
  function nodeNb(nb) {
    if (!nb) return '<div class="node-nb"></div>';
    const it = nb.items || [];
    return `<div class="node-nb"><h5 class="node-sec-h">🕸 ${EN ? 'Neighbours' : 'Nachbarn'} <span class="node-sec-t">${it.length}${nb.total > it.length ? ` ${EN ? 'of' : 'von'} ${nb.total}` : ''} · ${tfmt(nb.time, { date: true, year: true })}</span></h5>
      ${it.length ? `<table class="kv"><tbody>${it.map(x => `<tr><th class="no-i18n">${x.name ? `<b>${esc(x.name)}</b>` : `<span class="mono-num">${esc(x.key)}</span>`}</th>
        <td>SNR ${dn(x.snr, 1)} dB · ${EN ? 'heard' : 'gehört vor'} ${dur(x.ago_s)}${EN ? ' ago' : ''}</td></tr>`).join('')}</tbody></table>` : `<p class="muted">${EN ? 'No neighbours reported.' : 'Keine Nachbarn gemeldet.'}</p>`}</div>`;
  }
  // 1.8.172: Eigentümerinformationen (Firmware, Name, Text des Eigentümers) – nur für Angemeldete, auch Gäste
  function nodeOwner(o) {
    if (!o) return '<div class="node-owner"></div>';
    const r = (k, v) => v ? `<tr><th>${k}</th><td>${v}</td></tr>` : '';
    return `<div class="node-owner"><h5 class="node-sec-h">👤 ${EN ? 'Owner info' : 'Eigentümerinformationen'} <span class="node-sec-t">${tfmt(o.time, { date: true, year: true })}</span></h5><table class="kv"><tbody>
      ${r(EN ? 'Owner' : 'Eigentümer', o.owner ? `<span class="no-i18n node-owner-t">${esc(o.owner)}</span>` : `<span class="muted">${EN ? 'nothing entered' : 'nichts eingetragen'}</span>`)}
      ${r('Firmware', o.firmware ? `<span class="no-i18n">${esc(o.firmware)}</span>` : '')}
      ${r(EN ? 'Name on the node' : 'Name am Node', o.name ? `<span class="no-i18n">${esc(o.name)}</span>` : '')}
      </tbody></table></div>`;
  }
  // „Alles abfragen“ (1.8.184): nacheinander wie von Hand – Status, Nachbarn, Telemetrie, Eigentümer, je 4 s Pause
  // dazwischen (der Node und das Mesh brauchen etwas Luft; alles in einem Auftrag ging meist schief). Jeder Schritt
  // steht mit seinem Ergebnis in einer Liste unter den Knöpfen – was geklappt hat, was nicht und warum.
  // Scheitert die Anmeldung, wird abgebrochen (die übrigen Schritte brächten ohnehin nichts).
  const ASK_STEPS = ['status', 'neighbours', 'telemetry', 'owner'];
  const ASK_T = { telemetry: ['Telemetrie', 'Telemetry'], status: ['Status', 'Status'], neighbours: ['Nachbarn', 'Neighbours'], owner: ['Eigentümer', 'Owner'] };
  async function nodeAskAll(box, cur, password, msg, pwIn) {
    let pg = box.querySelector('.node-allprog');
    if (!pg) { pg = document.createElement('ul'); pg.className = 'node-allprog'; (box.querySelector('.node-actions') || msg).after(pg); }
    const rows = ASK_STEPS.map(q => ({ q, st: 'wait', txt: '' }));
    const draw = () => { pg.innerHTML = rows.map((r, i) => `<li class="${r.st}">${r.st === 'ok' ? '✓' : r.st === 'err' ? '✗' : r.st === 'run' ? '⏳' : r.st === 'skip' ? '–' : '·'} ${i + 1}/${rows.length} ${esc(ASK_T[r.q][EN ? 1 : 0])}${r.txt ? ` <small class="muted">${esc(r.txt)}</small>` : ''}</li>`).join(''); };
    note(msg, EN ? 'requesting step by step …' : 'frage Schritt für Schritt ab …');
    let pw = password, okN = 0;
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      if (i) { r.st = 'wait'; r.txt = EN ? 'short pause …' : 'kurze Pause …'; draw(); await new Promise(z => setTimeout(z, 4000)); }
      if (box._key !== cur) return;                                 // anderer Node geöffnet: aufhören
      r.st = 'run'; r.txt = EN ? 'asking …' : 'frage an …'; draw();
      try {
        const res = await post('/api/mesh/' + r.q, { key: cur, password: pw });
        if (pw && res.login === 'ok') { box._pw = { key: cur, pw, role: res.role || 'guest' }; if (pwIn) pwIn.value = ''; pwState(box); }
        r.st = 'ok'; r.txt = r.q === 'neighbours' ? `${(res.neighbours || []).length} ${EN ? 'found' : 'gefunden'}` : r.q === 'telemetry' ? `${(res.values || []).length} ${EN ? 'values' : 'Werte'}` : ''; okN++;
        nodeInfoCache.delete(cur); const nd = await nodeInfo(cur);
        const part = { telemetry: ['.node-telem', nodeTelem(nd.telemetry)], status: ['.node-status', nodeStatus(nd.status)], neighbours: ['.node-nb', nodeNb(nd.neighbours)], owner: ['.node-owner', nodeOwner(nd.owner)] }[r.q];
        const t = box.querySelector(part[0]); if (t) t.outerHTML = part[1];
      } catch (err) {
        r.st = 'err'; r.txt = I18N.t(err.message);
        if (/Kennwort|Anmeldung/.test(err.message)) {   // Anmeldung gescheitert: Rest überspringen
          if (box._pw && box._pw.key === cur && /Kennwort abgelehnt/.test(err.message)) box._pw = null;
          rows.slice(i + 1).forEach(x => { x.st = 'skip'; x.txt = EN ? 'skipped – login failed' : 'ausgelassen – Anmeldung fehlgeschlagen'; });
          draw(); telemPw.add(cur); pwState(box);
          note(msg, EN ? 'Stopped: the login did not work.' : 'Abgebrochen: die Anmeldung hat nicht geklappt.', true); return;
        }
      }
      draw();
    }
    note(msg, okN === rows.length ? (EN ? '✓ everything received' : '✓ alles empfangen') : (EN ? `${okN} of ${rows.length} received – see the list` : `${okN} von ${rows.length} empfangen – siehe Liste`), okN < rows.length);
  }
  // Anmeldung im Steckbrief (1.8.172): das Kennwort bleibt nur im Browser, solange diese Karte offen ist (box._pw),
  // damit Status, Nachbarn, Telemetrie und Eigentümer ohne neue Eingabe gehen. Auf dem Pi wird es nie gespeichert.
  const ROLE_T = { guest: ['Gast', 'guest'], read_only: ['Gast (nur lesen)', 'guest (read only)'], read_write: ['lesen und schreiben', 'read and write'], admin: ['Admin', 'admin'] };
  function pwState(box) {
    const li = box._pw && box._pw.key === box._key ? box._pw : null, grp = box.querySelector('.telem-grp');
    if (!grp) return;
    const old = grp.querySelector('.node-telem-pw, .node-login'); if (old) old.remove();
    if (li) grp.querySelector('.telem-btns').insertAdjacentHTML('afterend', `<span class="node-login">🔓 ${EN ? 'logged in as' : 'angemeldet als'} <b>${esc((ROLE_T[li.role] || ROLE_T.guest)[EN ? 1 : 0])}</b>
      <button type="button" class="btn btn-small" data-nc="logout">${EN ? 'Forget password' : 'Kennwort vergessen'}</button></span>`);
    else if (telemPw.has(box._key) || box._needPw) grp.querySelector('.telem-btns').insertAdjacentHTML('afterend', telemPwBox(box._key, true));
  }
  // 1.8.164: Uhr des Nodes, Verlauf (SNR-Kurve, Adverts je Tag) und alle Wege der letzten 30 Tage
  function nodeClock(c) {
    if (!c) return '';
    const o = c.offset_s, a = Math.abs(o);
    if (a > 365 * 86400) return EN ? 'not set (shows a date years off)' : 'nicht gestellt (zeigt ein Datum Jahre daneben)';
    if (a < 90) return EN ? 'correct (±1 min)' : 'stimmt (±1 min)';
    const v = a < 5400 ? `${Math.round(a / 60)} min` : a < 172800 ? `${dn(a / 3600, 1)} h` : `${Math.round(a / 86400)} ${EN ? 'days' : 'Tage'}`;
    return o > 0 ? (EN ? `${v} fast` : `geht ${v} vor`) : (EN ? `${v} slow` : `geht ${v} nach`);
  }
  function nodeHist(d) {
    const h = (d.history || []).filter(x => x[1] != null), pd = d.per_day || [];
    if (!h.length && !pd.some(x => x[1])) return '';
    const W = 220, H = 40;
    let spark = '';
    if (h.length > 1) {
      const v = h.map(x => x[1]), lo = Math.min(...v, -15), hi = Math.max(...v, 10), sx = W / (h.length - 1);
      const y = s => (H - 3 - (s - lo) / (hi - lo) * (H - 6)).toFixed(1);
      const pts = v.map((s, i) => `${(i * sx).toFixed(1)},${y(s)}`).join(' ');
      spark = `<svg class="node-spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="SNR"><title>SNR ${EN ? 'of the last' : 'der letzten'} ${h.length} Adverts: ${dn(Math.min(...v), 1)} … ${dn(Math.max(...v), 1)} dB</title>`
        + `<line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" class="spark-zero"/><polyline points="${pts}" class="spark-line"/></svg>`;
    }
    const mx = Math.max(1, ...pd.map(x => x[1])), bw = W / Math.max(1, pd.length);
    const bars = pd.length ? `<svg class="node-bars" viewBox="0 0 ${W} 24" width="${W}" height="24" role="img" aria-label="${EN ? 'adverts per day' : 'Adverts je Tag'}">`
      + pd.map((x, i) => `<rect x="${(i * bw + 1).toFixed(1)}" y="${(24 - Math.max(x[1] ? 2 : 0, x[1] / mx * 22)).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${Math.max(x[1] ? 2 : 0, x[1] / mx * 22).toFixed(1)}"><title>${esc(x[0])}: ${x[1]}</title></rect>`).join('') + '</svg>' : '';
    return `<div class="node-hist">${spark ? `<div><small class="muted">SNR (${h.length} Adverts)</small>${spark}</div>` : ''}${bars ? `<div><small class="muted">${EN ? 'Adverts per day (14 days)' : 'Adverts je Tag (14 Tage)'}</small>${bars}</div>` : ''}</div>`;
  }
  function nodePaths(d) {
    const ps = d.paths || [];
    if (ps.length < 2) return '';
    const hop = h => h.name ? `${esc(h.name)}${h.sure ? '' : '?'}` : esc(h.h);
    return `<div class="node-paths">${ps.map(p => `<div><span class="mono-num">${p.count}×</span> <span class="no-i18n">${p.path.length ? p.path.map(hop).join(' › ') : (EN ? 'direct' : 'direkt')}</span> <small class="muted">${EN ? 'last' : 'zuletzt'} ${tfmt(p.last, { date: true })}</small></div>`).join('')}</div>`;
  }
  function nodeCard(d) {
    const a = d.adverts || {}, m = d.messages || {}, c = d.contact;
    const row = (k, v) => v === '' || v == null ? '' : `<tr><th>${k}</th><td>${v}</td></tr>`;
    const via = (a.via || []).map(v => `${esc(v.name)}${v.sure === false ? '?' : ''} (${v.count}×)`).join(', ');
    // Weg des letzten Adverts (1.8.160): vom Node zum Pi, je Sprung der Name (? = Kürzel passt zu mehreren, geschätzt)
    const route = (d.route || []).length ? [esc(d.name), ...d.route.map(h => h.name ? `${esc(h.name)}${h.sure ? '' : '?'}` : `${esc(h.h)} <small class="muted">(${EN ? 'unknown' : 'unbekannt'})</small>`), EN ? 'me' : 'ich'].join(' › ') : '';
    return `<div class="node-card"><h4 class="sub node-card-h"><span><span class="no-i18n">${esc(d.name)}</span> <small class="muted">${esc(meshTypeT(d.type))} · <span class="mono-num">${esc(d.key)}</span></small></span>
      <a class="btn btn-small node-pdf" href="/api/mesh/node.pdf?key=${encodeURIComponent(d.key)}&lang=${EN ? 'en' : 'de'}" download title="${EN ? 'This profile as a PDF file' : 'Diesen Steckbrief als PDF-Datei'}">⬇ PDF</a></h4>
      <table class="kv"><tbody>
      ${row(EN ? 'Distance' : 'Entfernung', d.km != null ? meshDistT(d.km) : (!d.has_pos ? (EN ? 'announces no position' : 'kündigt keine Position an') : ''))}
      ${row(EN ? 'Position' : 'Position', d.has_pos ? `<span class="mono-num">${dn(d.lat, 5)}, ${dn(d.lon, 5)}</span>` : '')}
      ${row(EN ? 'First / last heard' : 'Zuerst / zuletzt gehört', `${tfmt(d.first_seen, { date: true, year: true })} / ${tfmt(d.last_seen, { date: true, year: true })}`)}
      ${row(EN ? 'Last advert sent' : 'Letztes Advert gesendet', d.last_advert ? tfmt(d.last_advert, { date: true, year: true }) : '')}
      ${row('Adverts', a.count ? `${a.count} (${EN ? '30 days' : '30 Tage'}: ${a.count_30d})` : '0')}
      ${row('SNR', a.count ? `${EN ? 'last' : 'zuletzt'} ${meshSnr(a.last_snr)} · ${EN ? 'best' : 'bestes'} ${meshSnr(a.best_snr)} · Ø ${meshSnr(a.avg_snr)}` : '')}
      ${row('RSSI', a.last_rssi != null ? `${EN ? 'last' : 'zuletzt'} ${a.last_rssi} dBm · ${EN ? 'best' : 'bestes'} ${a.best_rssi} dBm` : '')}
      ${row(EN ? 'Hops' : 'Sprünge', a.count ? `${EN ? 'last' : 'zuletzt'} ${a.last_hops ?? '–'} · ${EN ? 'usually' : 'meist'} ${a.usual_hops ?? '–'} · ${EN ? 'fewest' : 'kürzester'} ${a.min_hops ?? '–'}` : '')}
      ${row(EN ? 'Heard via' : 'Kommt meist über', via ? `<span class="no-i18n">${via}</span>` : '')}
      ${row('Route', route ? `<span class="no-i18n">${route}</span>` : '')}
      ${row(EN ? 'Paths (30 days)' : 'Wege (30 Tage)', nodePaths(d))}
      ${row(EN ? 'Signal history' : 'Verlauf', nodeHist(d))}
      ${row(EN ? "Node's clock" : 'Uhr des Nodes', nodeClock(d.clock))}
      ${row('Public Key', d.pubkey ? `<span class="mono-num node-pubkey no-i18n" data-full="${esc(d.pubkey)}" title="${esc(d.pubkey)}">${esc(d.pubkey.slice(0, 15))}…</span> <button type="button" class="btn btn-small" data-nc="copykey">${EN ? 'Copy' : 'Kopieren'}</button>` : '')}
      ${row(EN ? 'Other names' : 'Frühere Namen', (d.names || []).filter(n => n !== d.name).map(esc).join(', '))}
      ${row(EN ? 'Messages from him' : 'Nachrichten von ihm', m.count ? `${m.count} · ${EN ? 'last' : 'zuletzt'} ${tfmt(m.last, { date: true })}` : '0')}
      ${row(EN ? 'Answer bot' : 'Antwortbot', d.bot_blocked ? (EN ? 'blocked' : 'gesperrt') + (d.bot_blocked.until ? ` ${EN ? 'until' : 'bis'} ${tfmt(d.bot_blocked.until, { date: true })}` : ` (${EN ? 'permanently' : 'dauerhaft'})`) : '')}
      </tbody></table>
      ${nodeTelem(d.telemetry)}
      ${nodeStatus(d.status)}
      ${nodeNb(d.neighbours)}
      ${nodeOwner(d.owner)}
      ${nodeTrace(d.trace)}
      ${(m.recent || []).length ? `<div class="node-msgs">${m.recent.map(x => `<div><span class="muted mono-num">${tfmt(x.time, { date: true })}</span> <span class="muted">${esc(x.kind === 'dm' ? (EN ? 'direct' : 'direkt') : x.channel_name || '')}</span> <span class="no-i18n">${esc(x.text)}</span></div>`).join('')}</div>` : ''}
      <div class="mesh-set-row node-actions">
        <button type="button" class="btn btn-small${c ? '' : ' btn-primary'}" data-nc="${c ? 'remove' : 'add'}">${c ? (EN ? '★ Remove from my contacts' : '★ Aus meinen Kontakten entfernen') : (EN ? '☆ Add to my contacts' : '☆ Zu meinen Kontakten')}</button>
        ${meshCanSend ? `<button type="button" class="btn btn-small" data-nc="node">${EN ? 'Save as contact on the node' : 'Als Kontakt am Node speichern'}</button>` : ''}
        ${meshCanSend && d.type === 'Companion' ? `<button type="button" class="btn btn-small" data-nc="dm">✉ ${EN ? 'Direct message' : 'Direktnachricht'}</button>` : ''}
        ${meshCanSend ? `<span class="telem-grp"><span class="telem-btns"><button type="button" class="btn btn-small" data-nc="telem" data-q="telemetry">📡 ${EN ? 'Request telemetry' : 'Telemetrie abfragen'}</button>${d.type !== 'Companion' ? `<button type="button" class="btn btn-small" data-nc="telem" data-q="status">📊 ${EN ? 'Status' : 'Status abfragen'}</button><button type="button" class="btn btn-small" data-nc="telem" data-q="neighbours">🕸 ${EN ? 'Neighbours' : 'Nachbarn abfragen'}</button><button type="button" class="btn btn-small" data-nc="telem" data-q="owner">👤 ${EN ? 'Owner' : 'Eigentümer'}</button><button type="button" class="btn btn-small" data-nc="telem" data-q="all">⬇ ${EN ? 'Request everything' : 'Alles abfragen'}</button>` : ''}<button type="button" class="btn btn-small" data-nc="ping">📶 Ping</button></span>${telemPwBox(d.key, d.telem_login)}</span>` : ''}
        ${d.has_pos ? `<button type="button" class="btn btn-small" data-nc="map">🗺 ${EN ? 'Map' : 'Karte'}</button>` : ''}
        ${d.watched ? `<span class="muted">${EN ? '✓ on the watchlist' : '✓ in der Beobachtungsliste'}</span>` : `<button type="button" class="btn btn-small" data-nc="watch">${EN ? 'Report when he is heard' : 'Melden, wenn er sich meldet'}</button>`}
      </div>
      ${c ? `<label class="field"><span>${EN ? 'Note' : 'Notiz'}</span><input type="text" class="node-note" maxlength="120" value="${esc(c.note || '')}" autocomplete="off"></label>` : ''}
      <div class="save-note node-msg" aria-live="polite"></div>
      <div class="node-mapwrap" hidden><div class="mesh-set-row node-map-ctl"><label class="check"><input type="checkbox" class="nm-route"> <span>${EN ? 'Show radio route' : 'Funkroute zeigen'}</span></label>
        <select class="nm-n" aria-label="${EN ? 'Which routes' : 'Welche Routen'}"><option value="1">${EN ? 'last advert' : 'letztes Advert'}</option><option value="5">${EN ? 'last 5 adverts' : 'letzte 5 Adverts'}</option></select>
        <button type="button" class="btn btn-small" data-nc="mapclose">✕ ${EN ? 'Close map' : 'Karte schließen'}</button></div><div class="node-map"></div></div></div>`;
  }
  // ★ Kontakte als eigener Reiter (1.8.158): eigene Liste mit Notiz; Klick öffnet den Steckbrief direkt unter dem
  // Kontakt (1.8.160), noch einmal klicken schließt ihn. Beim Neuaufbau der Liste wandert er mit.
  const meshContactCard = $('meshContactCard');
  let meshContactOpen = null;
  const meshContactKeys = new Set();                              // 1.8.262: wer in meinen Kontakten steht
  function contactCardPlace() {
    const b = meshContactOpen && [...$('meshContacts').querySelectorAll('.mesh-contact')].find(x => x.dataset.key === meshContactOpen);
    if (b) b.after(meshContactCard); else if (meshContactOpen) $('meshContacts').after(meshContactCard);   // entfernt: bleibt unter der Liste
  }
  async function meshContactsLoad() {
    let d; try { d = await api('/api/mesh/search?q='); } catch (e) { return; }
    const cs = d.contacts || [];
    meshContactKeys.clear(); cs.forEach(c => meshContactKeys.add(c.key));
    $('meshTabContacts').textContent = cs.length || '';
    $('meshContacts').innerHTML = cs.length ? `<div class="mesh-contacts">${cs.map(c => `<button type="button" class="mesh-contact${c.key === meshContactOpen ? ' active' : ''}" data-key="${esc(c.key)}" aria-expanded="${c.key === meshContactOpen}">
        <b class="no-i18n">★ ${esc(c.name)}</b>${c.note ? ` <span class="muted no-i18n">${esc(c.note)}</span>` : ''}</button>`).join('')}</div>`
      : `<p class="muted">${EN ? 'No contacts yet – search a node under “🔍 Search” and use “☆ Add to my contacts”.' : 'Noch keine Kontakte – unter „🔍 Suche“ einen Node suchen und „☆ Zu meinen Kontakten“ wählen.'}</p>`;
    contactCardPlace();
  }
  $('meshContacts').addEventListener('click', e => {
    const b = e.target.closest('.mesh-contact'); if (!b) return;
    $('meshContacts').querySelectorAll('.mesh-contact').forEach(x => { x.classList.remove('active'); x.setAttribute('aria-expanded', 'false'); });
    if (meshContactOpen === b.dataset.key) {                       // noch einmal: zu
      meshContactOpen = null; meshContactCard.innerHTML = ''; $('meshContacts').after(meshContactCard); return;
    }
    meshContactOpen = b.dataset.key; b.classList.add('active'); b.setAttribute('aria-expanded', 'true');
    contactCardPlace();
    nodePanel(meshContactCard, b.dataset.key, meshContactsLoad);
  });
  // Steckbrief eines Nodes in einem Kasten (1.8.159): unter „🔍 Suche“ und aufgeklappt unter dem angeklickten Namen.
  // Telemetrie und Notiz ändern nur ihren Teil – kein Neuaufbau des Kastens (die Karte bleibt offen).
  async function nodePanel(box, key, onChange) {
    if (box._key !== key) { box._pw = null; box._needPw = false; }      // anderer Node: Kennwort vergessen (1.8.172)
    // derselbe Node neu (z. B. nach „Zu meinen Kontakten“): alte Karte stehen lassen, bis die neue da ist, und die
    // Bildlaufposition halten – vorher schrumpfte die Karte kurz auf „lade …“ und die Seite sprang hoch (1.8.179)
    const again = box._key === key && box.querySelector('.node-card'), y = window.scrollY;
    box._key = key;
    if (!again) box.innerHTML = `<p class="muted wait">${EN ? 'loading …' : 'lade …'}</p>`;
    try { nodeInfoCache.delete(key); const d = await nodeInfo(key); if (box._key === key) { box.innerHTML = nodeCard(d); box._needPw = !!d.telem_login; pwState(box); if (again) window.scrollTo(0, y); } }
    catch (e) {                                                    // 1.8.262: unbekannt, aber in meinen Kontakten → entfernen geht
      box.innerHTML = `<div class="node-card"><p class="muted">${EN ? 'Node unknown – not heard for a long time.' : 'Node unbekannt – lange nicht gehört.'}</p>`
        + (meshContactKeys.has(key) ? `<div class="mesh-set-row node-actions"><button type="button" class="btn btn-small" data-nc="remove">${EN ? '★ Remove from my contacts' : '★ Aus meinen Kontakten entfernen'}</button></div>` : '')
        + '<div class="save-note node-msg" aria-live="polite"></div></div>';
    }
    box._onChange = onChange;
    if (box.dataset.bound) return;
    box.dataset.bound = '1';
    box.addEventListener('change', async e => {
      const cur = box._key;
      if (e.target.matches('.nm-route, .nm-n')) {                  // Funkroute in der Karte im Steckbrief
        const w = box.querySelector('.node-mapwrap');
        nodeMap(w.querySelector('.node-map'), cur, w.querySelector('.nm-route').checked ? Number(w.querySelector('.nm-n').value) : 0); return;
      }
      if (!e.target.classList.contains('node-note')) return;
      try { await post('/api/mesh/contacts', { action: 'note', key: cur, note: e.target.value }); note(box.querySelector('.node-msg'), EN ? '✓ note saved' : '✓ Notiz gespeichert'); }
      catch (err) { note(box.querySelector('.node-msg'), 'Fehler: ' + I18N.t(err.message), true); }
    });
    box.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.classList.contains('nt-pw')) { e.preventDefault(); const b = box.querySelector('[data-nc="telempw"]'); if (b) b.click(); } });
    box.addEventListener('click', async e => {
      const b = e.target.closest('[data-nc]'), cur = box._key; if (!b || !cur) return;
      const msg = box.querySelector('.node-msg'), d = nodeInfoCache.get(cur) && nodeInfoCache.get(cur).d;
      try {
        if (b.dataset.nc === 'dm') { meshStartDm(cur, d ? d.name : cur); return; }
        if (b.dataset.nc === 'copykey') { const k = box.querySelector('.node-pubkey'), ok = !!(k && await copyText(k.dataset.full)); note(msg, ok ? (EN ? '✓ key copied' : '✓ Schlüssel kopiert') : (EN ? 'Copying not possible – select the key and copy it' : 'Kopieren nicht möglich – Schlüssel markieren und kopieren'), !ok); return; }
        if (b.dataset.nc === 'map' || b.dataset.nc === 'mapclose') {
          const w = box.querySelector('.node-mapwrap'); w.hidden = b.dataset.nc === 'mapclose';
          if (!w.hidden) { await nodeMap(w.querySelector('.node-map'), cur, w.querySelector('.nm-route').checked ? Number(w.querySelector('.nm-n').value) : 0); w.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
          return;
        }
        if (b.dataset.nc === 'ping') {                           // Erreichbarkeit per Trace (1.8.167)
          b.disabled = true; msg.classList.add('wait'); note(msg, EN ? 'ping running – up to 1 min …' : 'Ping läuft – bis zu 1 min …');
          try {
            const r = await post('/api/mesh/trace', { key: cur });
            nodeInfoCache.delete(cur); const nd = await nodeInfo(cur);
            const t = box.querySelector('.node-trace'); if (t) t.outerHTML = nodeTrace(nd.trace);
            note(msg, r.reached ? (EN ? `✓ reachable – ${dn(r.rtt_s, 1)} s` : `✓ erreichbar – ${dn(r.rtt_s, 1)} s`) : (EN ? 'No answer' : 'Keine Antwort'), !r.reached);
          } catch (err) { note(msg, I18N.t(err.message), true); }
          finally { b.disabled = false; msg.classList.remove('wait'); }
          return;
        }
        if (b.dataset.nc === 'logout') { box._pw = null; box._needPw = true; pwState(box); note(msg, EN ? '✓ password forgotten' : '✓ Kennwort vergessen'); return; }
        if (b.dataset.nc === 'telem' || b.dataset.nc === 'telempw') {   // Telemetrie/Status/Nachbarn/Eigentümer: nur den Teil auffrischen
          const q = b.dataset.nc === 'telempw' ? (box._lastQ || 'telemetry') : b.dataset.q || 'telemetry'; box._lastQ = q;
          const pwIn = box.querySelector('.nt-pw'), kept = box._pw && box._pw.key === cur ? box._pw.pw : '';
          const password = (pwIn && pwIn.value) || kept;
          if (b.dataset.nc === 'telempw' && !password) { pwIn.focus(); note(msg, EN ? 'Enter the password first.' : 'Erst das Kennwort eingeben.', true); return; }
          const btns = [...box.querySelectorAll('[data-nc="telem"], [data-nc="telempw"], [data-nc="logout"]')]; btns.forEach(x => { x.disabled = true; }); msg.classList.add('wait');
          if (q === 'all') {                                     // 1.8.184: Schritt für Schritt mit Pause und Anzeige
            try { await nodeAskAll(box, cur, password, msg, pwIn); }
            finally { box.querySelectorAll('[data-nc="telem"], [data-nc="telempw"], [data-nc="logout"]').forEach(x => { x.disabled = false; }); msg.classList.remove('wait'); }
            return;
          }
          note(msg, q === 'all' ? (EN ? 'asking status, neighbours, telemetry and owner one after the other – up to 5 min …' : 'frage Status, Nachbarn, Telemetrie und Eigentümer nacheinander ab – bis zu 5 min …')
            : password && !kept ? (EN ? 'logging in, then asking – up to 2 min …' : 'melde an, dann Abfrage – bis zu 2 min …')
            : q === 'neighbours' ? (EN ? 'asking the node – up to 2 min …' : 'frage den Node an – bis zu 2 min …') : (EN ? 'asking the node – up to 40 s …' : 'frage den Node an – bis zu 40 s …'));
          try {
            const r = await post('/api/mesh/' + q, { key: cur, password });
            if (password && r.login === 'ok') { box._pw = { key: cur, pw: password, role: r.role || 'guest' }; }
            nodeInfoCache.delete(cur); const nd = await nodeInfo(cur);
            const parts = { telemetry: ['.node-telem', nodeTelem(nd.telemetry)], status: ['.node-status', nodeStatus(nd.status)], neighbours: ['.node-nb', nodeNb(nd.neighbours)], owner: ['.node-owner', nodeOwner(nd.owner)] };
            for (const k of q === 'all' ? Object.keys(parts) : [q]) { const t = box.querySelector(parts[k][0]); if (t) t.outerHTML = parts[k][1]; }
            if (pwIn) pwIn.value = '';
            pwState(box);
            const T = { telemetry: EN ? 'telemetry' : 'Telemetrie', status: 'Status', neighbours: EN ? 'neighbours' : 'Nachbarn', owner: EN ? 'owner info' : 'Eigentümerinfos' };
            if (q === 'all') {
              const got = Object.entries(r.parts || {}).filter(([, x]) => x.ok).map(([k]) => T[k]), miss = Object.entries(r.parts || {}).filter(([, x]) => !x.ok).map(([k]) => T[k]);
              note(msg, `✓ ${got.join(', ')}${miss.length ? ` · ${EN ? 'no answer' : 'keine Antwort'}: ${miss.join(', ')}` : ''}`, !!miss.length);
            } else note(msg, { telemetry: EN ? '✓ telemetry received' : '✓ Telemetrie empfangen', status: EN ? '✓ status received' : '✓ Status empfangen', neighbours: EN ? '✓ neighbours received' : '✓ Nachbarn empfangen', owner: EN ? '✓ owner info received' : '✓ Eigentümerinfos empfangen' }[q]);
          } catch (err) {
            note(msg, I18N.t(err.message), true);
            if (kept && /Kennwort abgelehnt|Anmeldung/.test(err.message)) box._pw = null;       // gemerktes Kennwort passt nicht mehr
            if (!box._pw || box._pw.key !== cur) { telemPw.add(cur); pwState(box); const f = box.querySelector('.nt-pw'); if (f) f.focus(); }
          } finally { box.querySelectorAll('[data-nc="telem"], [data-nc="telempw"], [data-nc="logout"]').forEach(x => { x.disabled = false; }); msg.classList.remove('wait'); }
          return;
        }
        if (b.dataset.nc === 'watch') {
          const list2 = [...(settings.watchlist || []), { type: 'mesh_node', value: d.name }];
          const r = await post('/api/settings', { watchlist: list2 }); settings.watchlist = r.settings.watchlist;
          if (typeof renderWatch === 'function') renderWatch();
          b.outerHTML = `<span class="muted">${EN ? '✓ on the watchlist' : '✓ in der Beobachtungsliste'}</span>`;
          note(msg, EN ? '✓ added to the watchlist' : '✓ in die Beobachtungsliste eingetragen'); return;
        }
        if (b.dataset.nc === 'node') {
          note(msg, EN ? 'saving on the node …' : 'wird am Node gespeichert …'); b.disabled = true;
          const r = await post('/api/mesh/contacts', { action: 'node', key: cur });
          note(msg, r.already ? (EN ? '✓ already a contact on the node' : '✓ ist schon Kontakt am Node') : (EN ? '✓ saved as contact on the node' : '✓ als Kontakt am Node gespeichert')); b.disabled = false; return;
        }
        await post('/api/mesh/contacts', { action: b.dataset.nc, key: cur });
        if (b.dataset.nc === 'remove') meshContactKeys.delete(cur); else meshContactKeys.add(cur);
        await nodePanel(box, cur, box._onChange); if (box._onChange) box._onChange();
        if (typeof meshContactsLoad === 'function') meshContactsLoad();
        note(box.querySelector('.node-msg'), b.dataset.nc === 'add' ? (EN ? '✓ added to my contacts' : '✓ zu meinen Kontakten hinzugefügt') : (EN ? '✓ removed' : '✓ entfernt'));
      } catch (err) { b.disabled = false; note(msg, 'Fehler: ' + I18N.t(err.message), true); }
    });
  }
  function mountFinder(host, opt = {}) {
    if (!host || host.dataset.mounted) return;
    host.dataset.mounted = '1';
    host.innerHTML = `<div class="mesh-set-row"><label class="field mesh-text"><span>${EN ? 'Find a node (name or start of the key)' : 'Node suchen (Name oder Anfang des Schlüssels)'}</span>
      <input type="search" class="mf-q" maxlength="32" autocomplete="off" placeholder="${EN ? 'e.g. DB0' : 'z. B. DB0'}"></label></div>
      <div class="mf-list"></div><div class="mf-card"></div>`;
    const q = host.querySelector('.mf-q'), list = host.querySelector('.mf-list'), card = host.querySelector('.mf-card');
    let timer = null;
    const item = n => `<button type="button" class="chip mf-hit" data-key="${esc(n.key)}">${n.contact ? '★ ' : ''}<span class="no-i18n">${esc(n.name)}</span> <span class="n">${esc(meshTypeT(n.type))}</span></button>`;
    async function search() {
      const v = q.value.trim();
      let d; try { d = await api('/api/mesh/search?q=' + encodeURIComponent(v)); } catch (e) { return; }
      if (v.length < 2 && opt.noContacts) {
        list.innerHTML = `<p class="muted">${EN ? 'Type at least 2 characters of the name or key.' : 'Mindestens 2 Zeichen des Namens oder Schlüssels eingeben.'}</p>`; return;
      }
      if (v.length < 2) {
        const cs = d.contacts || [];
        list.innerHTML = `<h4 class="sub">${EN ? 'My contacts' : 'Meine Kontakte'} <small class="muted">· ${cs.length}</small></h4>`
          + (cs.length ? `<div class="chips">${cs.map(c => `<button type="button" class="chip mf-hit" data-key="${esc(c.key)}" title="${esc(c.note || '')}">★ <span class="no-i18n">${esc(c.name)}</span></button>`).join('')}</div>`
            : `<p class="muted">${EN ? 'No contacts yet – search a node and use “☆ Add to my contacts”.' : 'Noch keine Kontakte – einen Node suchen und „☆ Zu meinen Kontakten“ wählen.'}</p>`);
        return;
      }
      const ns = d.nodes || [];
      list.innerHTML = ns.length ? `<div class="chips">${ns.map(item).join('')}</div>` : `<p class="muted">${EN ? 'No node found.' : 'Kein Node gefunden.'}</p>`;
    }
    const open = key => nodePanel(card, key, search);
    host._open = open;
    // neue Suche: den Steckbrief der vorigen wegnehmen (sonst stand bei „Kein Node gefunden.“ noch der alte da, 1.8.160)
    q.addEventListener('input', () => { clearTimeout(timer); card.innerHTML = ''; card._key = null; timer = setTimeout(search, 350); });
    list.addEventListener('click', e => { const b = e.target.closest('.mf-hit'); if (b) open(b.dataset.key); });
    search();
  }
  mountFinder($('meshFinder'), { noContacts: true });
  // Namen in den Listen: Kurzinfo beim Darüberfahren (nur mit Maus), Klick/Antippen öffnet den Steckbrief
  const meshTip = document.createElement('div'); meshTip.className = 'mesh-tip'; meshTip.hidden = true; document.body.appendChild(meshTip);
  let tipTimer = null, tipFor = null;
  async function nodeKeyOf(el) { return el.dataset.nk || (el.dataset.nn ? (el.dataset.nk = await nodeKeyByName(el.dataset.nn) || '') : ''); }
  document.addEventListener('mouseover', e => {
    const el = e.target.closest && e.target.closest('.mesh-nn'); if (!el || !matchMedia('(pointer: fine)').matches) return;
    clearTimeout(tipTimer); tipFor = el;
    tipTimer = setTimeout(async () => {
      try { const k = await nodeKeyOf(el); if (!k || tipFor !== el) return; const d = await nodeInfo(k); if (tipFor !== el) return;
        const r = el.getBoundingClientRect();
        meshTip.textContent = nodeShort(d) + (EN ? ' · click for details' : ' · Klick für alles'); meshTip.hidden = false;
        meshTip.style.left = Math.max(4, Math.min(window.innerWidth - meshTip.offsetWidth - 4, r.left + window.scrollX)) + 'px';
        meshTip.style.top = (r.bottom + window.scrollY + 4) + 'px';
      } catch (err) { /* Node unbekannt: keine Kurzinfo */ }
    }, 350);
  });
  document.addEventListener('mouseout', e => { const el = e.target.closest && e.target.closest('.mesh-nn'); if (el) { tipFor = null; clearTimeout(tipTimer); meshTip.hidden = true; } });
  // Klick auf einen Namen (1.8.159): der Steckbrief klappt direkt unter der Zeile auf, kein Sprung in die Suche.
  // Noch einmal klicken schließt ihn. Baut sich die Tabelle neu auf (alle paar Sekunden), wandert er mit.
  let meshInline = null;                                       // { row, key, nk, nn }
  function inlineClose() { if (meshInline) { meshInline.row.remove(); meshInline = null; } }
  // Neuaufbau einer Liste mit offenem Steckbrief (1.8.162): nicht die ganze Tabelle ersetzen (dabei verschwand der
  // Steckbrief kurz, die Seite wurde kürzer und hüpfte hoch), sondern Zeile für Zeile nur die geänderten tauschen.
  // Der Steckbrief bleibt dabei die ganze Zeit stehen; gilt für alle Listen, auch künftige (gilt je Tabelle ab dem
  // ersten Aufklappen dort). Ist die Zeile des Nodes nicht mehr da (anders geblättert), schließt er sich.
  const IH = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML');
  function inlineAnchor(root) {
    const sels = [];
    if (meshInline.nk) sels.push(`.mesh-nn[data-nk="${CSS.escape(meshInline.nk)}"]`);
    if (meshInline.nn) sels.push(`.mesh-nn[data-nn="${CSS.escape(meshInline.nn)}"]`);
    return sels.length ? root.querySelector(sels.join(', ')) : null;
  }
  function guardRows(tb) {
    if (tb._rowsGuard) return; tb._rowsGuard = true;
    Object.defineProperty(tb, 'innerHTML', {
      configurable: true,
      get() { return IH.get.call(tb); },
      set(v) {
        if (!meshInline || meshInline.tb !== tb || !meshInline.row.isConnected) { IH.set.call(tb, v); return; }
        const y = window.scrollY, tpl = document.createElement('tbody'); IH.set.call(tpl, v);
        const old = [...tb.children].filter(r => r !== meshInline.row), neu = [...tpl.children];
        for (let i = 0; i < neu.length; i++) {
          if (i < old.length) { if (old[i].outerHTML !== neu[i].outerHTML) old[i].replaceWith(neu[i]); }
          else tb.appendChild(neu[i]);
        }
        old.slice(neu.length).forEach(r => r.remove());
        // Zeile des Nodes suchen – über Schlüssel oder Namen (Namen aus Nachrichten tragen den Schlüssel erst nach der
        // Namensprüfung). Ist sie nicht mehr da (anders sortiert, andere Seite), bleibt der Steckbrief an seiner Stelle
        // offen – zu geht er nur mit ✕, erneutem Klick oder Reiterwechsel (1.8.163)
        const a = inlineAnchor(tb), tr = a && a.closest('tr');
        if (tr) { if (meshInline.row.previousElementSibling !== tr) tr.after(meshInline.row); }
        else if (!meshInline.row.isConnected) { const at = tb.children[Math.min(meshInline.idx || 0, tb.children.length - 1)]; if (at) at.after(meshInline.row); else tb.appendChild(meshInline.row); }
        if (Math.abs(window.scrollY - y) > 1) window.scrollTo(window.scrollX, y);
      }
    });
  }
  document.addEventListener('click', async e => {
    const el = e.target.closest && e.target.closest('.mesh-nn'); if (!el) return;
    if (!el.closest('.mesh-server') && !el.closest('#panel-mesh')) return;
    meshTip.hidden = true;
    const tr = el.closest('tr'); if (!tr) return;
    const k = await nodeKeyOf(el);
    if (!k) { el.classList.remove('mesh-nn'); return; }         // nichts über ihn bekannt: nicht anklickbar
    const same = meshInline && meshInline.key === k && meshInline.row.previousElementSibling === tr;
    inlineClose();
    if (same) return;
    const row = document.createElement('tr'); row.className = 'node-inline';
    const cols = [...tr.children].reduce((n, c) => n + (c.colSpan || 1), 0);
    row.innerHTML = `<td colspan="${cols}"><button type="button" class="btn btn-small node-inline-x" aria-label="${EN ? 'close' : 'schließen'}">✕</button><div class="node-inline-box"></div></td>`;
    tr.after(row);
    row.querySelector('.node-inline-x').addEventListener('click', inlineClose);
    meshInline = { row, key: k, nk: el.dataset.nk || '', nn: el.dataset.nn || el.textContent.trim(), tb: tr.parentElement, idx: [...tr.parentElement.children].indexOf(tr) };
    guardRows(tr.parentElement);
    await nodePanel(row.querySelector('.node-inline-box'), k);
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  });
  // Namen ohne Daten (nur aus Nachrichten bekannt, nie ein Advert) nicht anklickbar machen; Ergebnis je Name merken
  const meshNameKey = new Map();                               // Name -> Schlüssel oder '' (unbekannt), 10 min
  let meshNameBusy = false;
  async function meshNameCheck() {
    if (meshNameBusy) return; meshNameBusy = true;
    try {
      for (const el of document.querySelectorAll('.mesh-nn[data-nn]:not([data-nk])')) {
        const n = el.dataset.nn, c = meshNameKey.get(n);
        let k = c && Date.now() - c.t < 600000 ? c.k : null;
        if (k == null) { try { k = await nodeKeyByName(n) || ''; } catch (err) { continue; } meshNameKey.set(n, { k, t: Date.now() }); }
        document.querySelectorAll('.mesh-nn[data-nn]:not([data-nk])').forEach(x => {
          if (x.dataset.nn !== n) return;
          if (k) x.dataset.nk = k; else { x.classList.remove('mesh-nn'); x.classList.add('mesh-nn-none'); }
        });
      }
    } finally { meshNameBusy = false; }
  }
  // Tabellen werden neu aufgebaut: aufgeklappten Steckbrief wieder unter dieselbe Zeile hängen, Namen prüfen
  // Die Liste wird alle 15 s neu aufgebaut. Den aufgeklappten Steckbrief sofort (noch vor dem nächsten Zeichnen)
  // wieder unter dieselbe Zeile hängen und die Bildlaufposition halten – sonst „hüpfte“ die Seite hoch (1.8.161).
  let meshMoQueued = false, meshLastY = window.scrollY;
  window.addEventListener('scroll', () => { meshLastY = window.scrollY; }, { passive: true });
  new MutationObserver(() => {
    if (meshInline && !meshInline.row.isConnected) {
      const tb = meshInline.tb, y = meshLastY;
      const el = tb && tb.isConnected ? inlineAnchor(tb) : null;
      if (el && el.closest('tr')) {
        el.closest('tr').after(meshInline.row);
        if (Math.abs(window.scrollY - y) > 1) window.scrollTo(window.scrollX, y);
      } else if (tb && tb.isConnected) {                         // Zeile weg: an der alten Stelle offen lassen
        const at = tb.children[Math.min(meshInline.idx || 0, tb.children.length - 1)];
        if (at) at.after(meshInline.row); else tb.appendChild(meshInline.row);
        if (Math.abs(window.scrollY - y) > 1) window.scrollTo(window.scrollX, y);
      } else meshInline = null;
    }
    if (meshMoQueued) return; meshMoQueued = true;
    requestAnimationFrame(() => {
      meshMoQueued = false;
      if (document.querySelector('.mesh-nn[data-nn]:not([data-nk])')) meshNameCheck();
    });
  }).observe(document.body, { childList: true, subtree: true });
  // Reiter gewechselt (Companion- oder Room-Server-Block): offene Steckbriefe schließen (1.8.161)
  document.addEventListener('click', e => {
    if (!e.target.closest || !e.target.closest('[data-meshtab], [data-svtab]')) return;
    inlineClose();
    if (meshContactOpen) { meshContactOpen = null; meshContactCard.innerHTML = ''; $('meshContacts').after(meshContactCard); }
  });

  $('meshTabs').addEventListener('click', e => { const b = e.target.closest('[data-meshtab]'); if (b) localStorage.setItem('mesh.tab', meshTab(b.dataset.meshtab)); });
  const meshAdvPage = { offset: 0, per: [5, 10, 25, 50, 100, 250].includes(Number(localStorage.getItem('meshadv.per'))) ? Number(localStorage.getItem('meshadv.per')) : 25 };
  $('meshAdvPer').value = String(meshAdvPage.per);
  $('meshAdvPer').addEventListener('change', e => { meshAdvPage.per = Number(e.target.value); meshAdvPage.offset = 0; localStorage.setItem('meshadv.per', e.target.value); loadMesh(); });
  $('meshAdvPrev').addEventListener('click', () => { meshAdvPage.offset = Math.max(0, meshAdvPage.offset - meshAdvPage.per); loadMesh(); });
  $('meshAdvNext').addEventListener('click', () => { meshAdvPage.offset += meshAdvPage.per; loadMesh(); });
  const meshWay = (hops, via) => hops == null ? '–' : !hops ? (EN ? 'direct' : 'direkt')
    : `${hops} ${EN ? (hops === 1 ? 'hop' : 'hops') : (hops === 1 ? 'Hop' : 'Hops')}${via && via.length ? ` <small class="muted no-i18n">${EN ? 'via' : 'über'} ${via.map(esc).join(' › ')}</small>` : ''}`;
  const meshSnr = v => v == null ? '–' : `${v > 0 ? '+' : ''}${Number(v).toFixed(1).replace('.', DS)} dB`;
  // Zahlen im MeshCore-Bereich einheitlich mit dem Dezimalzeichen der Sprache (1.8.157): 869,618 MHz · 62,5 kHz
  const dn = (v, d) => v == null || v === '' ? '' : (d == null ? String(+v) : Number(v).toFixed(d)).replace('.', DS);
  // Abweichung der Node-Uhr lesbar: −300 → „5 min nach“ / „5 min slow“
  const meshDrift = d => { const a = Math.abs(d), v = a >= 7200 ? `${Math.round(a / 3600)} h` : a >= 120 ? `${Math.round(a / 60)} min` : `${a} s`;
    return EN ? `${v} ${d < 0 ? 'slow' : 'fast'}` : `${v} ${d < 0 ? 'nach' : 'vor'}`; };
  let meshPortTouched = 0;
  // Repeater/Room-Server am USB: je Gerät ein Kasten, einmal aufgebaut (Eingaben bleiben beim Aktualisieren stehen)
  const upT = v => v >= 86400 ? `${Math.floor(v / 86400)} d` : v >= 3600 ? `${Math.floor(v / 3600)} h` : `${Math.floor(v / 60)} min`;
  let lastMeshServers = [];
  function renderMeshServers(servers, st, board) {
    lastMeshServers = servers;
    const box = $('meshServers');
    box.querySelectorAll('.mesh-server:not(.hat-room)').forEach(el => { if (!servers.some(x => x.key === el.dataset.key)) el.remove(); });
    for (const x of servers) {
      let el = box.querySelector(`.mesh-server[data-key="${CSS.escape(x.key || x.port)}"]`);
      const room = x.role_id === 'room_server';
      if (!el) {
        el = document.createElement('div'); el.className = 'mesh-server'; el.dataset.key = x.key || x.port;
        // Room-Server: Reiter „Schwarzes Brett | ⚙ Einstellungen“ (1.8.126, je Gerät gemerkt); Repeater: nur Einstellungen
        el.innerHTML = `<b class="sv-title"></b><div class="hint sv-info"></div><div class="hint sv-stats"></div>
          ${room ? `<div class="chips mesh-tabs sv-tabs" role="tablist"><button type="button" class="chip" role="tab" data-svtab="board">${EN ? 'Notice board' : 'Schwarzes Brett'}</button><button type="button" class="chip" role="tab" data-svtab="find">🔍 ${EN ? 'Search' : 'Suche'}</button><button type="button" class="chip chip-set" role="tab" data-svtab="set">⚙ ${EN ? 'Settings' : 'Einstellungen'}</button></div>`
            : `<h4 class="sub">⚙ ${EN ? 'Settings' : 'Einstellungen'}</h4>`}
          <div class="mesh-setup mesh-settings" data-svpane="set">
            <h4 class="sub">${EN ? 'General' : 'Allgemein'}</h4>
            <div class="mesh-set-row"><label class="field"><span>Name</span><input type="text" class="sv-name" maxlength="31" autocomplete="off"></label><button type="button" class="btn" data-sv="name">${EN ? 'Save name' : 'Name speichern'}</button></div>
            <div class="mesh-set-row"><span class="hint sv-pos"></span><button type="button" class="btn" data-sv="pos-map">${EN ? 'Choose on the map' : 'Auf der Karte wählen'}</button><button type="button" class="btn" data-sv="pos-loc">${EN ? 'From the locator (approximate)' : 'Aus dem Locator (ungefähr)'}</button><button type="button" class="btn" data-sv="pos-none">${EN ? 'No position' : 'Keine Position'}</button></div>
            <div class="sv-mapbox" hidden><div class="sv-map"></div>
              <div class="mesh-set-row"><label class="field"><span>${EN ? 'Sent in the advert' : 'Im Advert gesendet'}</span><select class="sv-prec"><option value="exact">${EN ? 'exact' : 'genau'}</option><option value="1km" selected>${EN ? 'rounded to about 1 km' : 'auf etwa 1 km gerundet'}</option><option value="10km">${EN ? 'rounded to about 10 km' : 'auf etwa 10 km gerundet'}</option></select></label>
              <button type="button" class="btn btn-primary" data-sv="pos-set" disabled>${EN ? 'Take position' : 'Position übernehmen'}</button><button type="button" class="btn" data-sv="pos-cancel">${EN ? 'Cancel' : 'Abbrechen'}</button></div>
              <p class="hint">${EN ? 'Click where the node stands. The position goes out in every advert and is public – round it if the exact place is nobody’s business.' : 'Dorthin klicken, wo der Node steht. Die Position geht mit jedem Advert hinaus und ist öffentlich – runden, wenn der genaue Ort niemanden etwas angeht.'}</p></div>
            <div class="mesh-set-row"><label class="field"><span>${EN ? 'Owner info' : 'Angaben zum Betreiber'}</span><textarea class="sv-owner" rows="2" maxlength="119"></textarea></label><button type="button" class="btn" data-sv="owner">${EN ? 'Save' : 'Speichern'}</button></div>
            <h4 class="sub">${EN ? 'Radio' : 'Funk'}</h4>
            <p class="hint sv-radio"></p>
            <div class="mesh-set-row"><label class="field"><span>${EN ? 'Radio profile (all nodes of a mesh need the same)' : 'Funkprofil (alle Nodes eines Netzes brauchen dasselbe)'}</span><select class="sv-prof">
              <option value="eu_narrow">EU/UK ${EN ? 'narrow' : 'schmal'} · 869,618 MHz · 62,5 kHz · SF8 · CR8</option>
              <option value="eu_old">EU ${EN ? 'old' : 'alt'} · 869,525 MHz · 250 kHz · SF11 · CR5</option>
              <option value="" disabled>${EN ? 'set differently (display only)' : 'anders eingestellt (nur Anzeige)'}</option></select></label></div>
            <p class="hint sv-radio-check"></p>
            <div class="sv-scopebox" hidden><h4 class="sub">${EN ? 'Region (scope)' : 'Region (Scope)'}</h4>
              <div class="mesh-set-row"><label class="field"><span>${EN ? 'Default region for the server’s own flood packets' : 'Standard-Region für die eigenen Flood-Pakete des Servers'}</span><select class="sv-scope"></select></label></div>
              <p class="hint">${EN ? 'Choice from the regions the repeaters nearby pass on – search them in the companion settings (“🔍 Search the mesh for regions”).' : 'Auswahl aus den Regionen, die die Repeater in der Nähe weiterleiten – gesucht wird in den Companion-Einstellungen („🔍 Mesh nach Regionen absuchen“).'}</p></div>
            <h4 class="sub">${EN ? 'Behaviour' : 'Verhalten'}</h4>
            <div class="sv-beh"></div>
            <details class="sv-advbox zusatz"><summary><span class="z-ico" aria-hidden="true">⚙</span><span class="z-title">${EN ? 'Advanced' : 'Erweitert'}</span><span class="z-hint">${EN ? 'further settings of the node' : 'weitere Einstellungen des Nodes'}</span></summary><div class="z-body"><div class="sv-adv"></div></div></details>
            ${room ? `<h4 class="sub">${EN ? 'Access' : 'Zugang'}</h4><div class="mesh-set-row"><label class="field"><span>${EN ? 'Guest password (to read and write)' : 'Gast-Passwort (lesen und schreiben)'}</span><input type="password" class="sv-pw" maxlength="15" autocomplete="new-password"></label><button type="button" class="btn" data-sv="pw">${EN ? 'Set' : 'Setzen'}</button></div>
            <label class="check"><input type="checkbox" class="sv-ro"> ${EN ? 'others without password may read (read-only guests)' : 'ohne Passwort nur lesen erlaubt (Gäste)'}</label>` : ''}
            <h4 class="sub">${EN ? 'Maintenance' : 'Wartung'}</h4>
            <div class="actions"><button type="button" class="btn btn-primary" data-sv="advert">${EN ? 'Send advert' : 'Advert versenden'}</button><button type="button" class="btn" data-sv="acl">${EN ? 'Access list' : 'Zugriffsliste'}</button><button type="button" class="btn" data-sv="clear_stats">${EN ? 'Reset statistics' : 'Statistik zurücksetzen'}</button><button type="button" class="btn btn-danger" data-sv="reboot">${EN ? 'Restart' : 'Neu starten'}</button></div>
            <p class="hint sv-adv-hint"></p>
            <div class="sv-acl"></div>
          </div>
          ${room ? `<div data-svpane="find"><div class="mesh-finder"></div></div>` : ''}
          ${room ? `<div data-svpane="board"><div class="sv-boardhead"><p class="hint sv-login"></p><button type="button" class="btn btn-small sv-edit" aria-pressed="false">🧹 ${EN ? 'Tidy up' : 'Aufräumen'}</button></div>
          <div class="table-wrap"><table class="table mesh-board"><thead><tr><th class="sv-selcol"><input type="checkbox" class="sv-selall" title="${EN ? 'select all' : 'alle auswählen'}" aria-label="${EN ? 'select all' : 'alle auswählen'}"></th><th>${EN ? 'Time' : 'Zeit'} (<span class="tzl">UTC</span>)</th><th>${EN ? 'Author' : 'Von'}</th><th>${EN ? 'Post' : 'Beitrag'}</th></tr></thead><tbody class="sv-board"></tbody></table></div>
          <div class="actions sv-delrow"><button type="button" class="btn btn-danger" data-sv="del-sel" disabled>${EN ? 'Delete selected' : 'Ausgewählte löschen'}</button><button type="button" class="btn btn-danger" data-sv="del-all">${EN ? 'Delete all' : 'Alle löschen'}</button>
            <span class="hint">${EN ? 'Deletes only from the Pi’s list – on the room server and with the members the posts stay (MeshCore cannot delete them there).' : 'Löscht nur aus der Liste des Pi – auf dem Room-Server und bei den Mitgliedern bleiben die Beiträge (dort kann MeshCore nicht löschen).'}</span></div>
          <label class="check"><input type="checkbox" class="sv-notify"> ${EN ? 'Report new posts by mail / push / Telegram' : 'Neue Beiträge per Mail / Push / Telegram melden'}</label>
          <div class="mesh-set-row"><label class="field"><span>${EN ? 'Post as the server' : 'Beitrag als Server schreiben'}</span><input type="text" class="sv-post" maxlength="140" autocomplete="off"></label>
            <button type="button" class="btn" data-sv="post">${EN ? 'Post' : 'Posten'}</button></div></div>` : ''}
          <div class="save-note sv-note" aria-live="polite"></div>`;
        box.appendChild(el);
        if (room) {
          const tkey = 'f.mesh.srvtab.' + el.dataset.key;
          const svTab = el._svTab = t => { t = ['set', 'find'].includes(t) ? t : 'board';
            el.querySelectorAll('[data-svtab]').forEach(b => { const on = b.dataset.svtab === t; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
            el.querySelectorAll('[data-svpane]').forEach(p => { p.hidden = p.dataset.svpane !== t; });
            if (t === 'find') setTimeout(() => { const q = el.querySelector('.mf-q'); if (q && q.offsetParent) q.focus(); }, 0);
            return t; };
          let t0 = null; try { t0 = localStorage.getItem(tkey); } catch (e) { /* ohne Speicher */ }
          svTab(t0); mountFinder(el.querySelector('.mesh-finder'));
          el._svReset = () => { svTab('board'); try { localStorage.setItem(tkey, 'board'); } catch (x) { /* egal */ } };
          el.querySelector('.sv-tabs').addEventListener('click', e => { const b = e.target.closest('[data-svtab]'); if (!b) return;
            const t = svTab(b.dataset.svtab); try { localStorage.setItem(tkey, t); } catch (x) { /* egal */ } });
        }
        el.querySelectorAll('[data-sv]').forEach(b => b.addEventListener('click', () => meshServerAction(el, b.dataset.sv)));
        el.querySelector('.sv-ro') && el.querySelector('.sv-ro').addEventListener('change', e => meshServerAction(el, 'ro', e.target.checked));
        el.querySelector('.sv-prof').addEventListener('change', e => meshServerAction(el, 'profile', e.target.value));
        el.querySelector('.sv-scope').addEventListener('change', e => meshServerAction(el, 'scope', e.target.value));
        el.addEventListener('change', e => { const sel = e.target.closest('[data-svset]'); if (sel) meshServerAction(el, 'set', { key: sel.dataset.svset, value: sel.value }); });
        el.querySelector('.sv-notify') && el.querySelector('.sv-notify').addEventListener('change', e => boardNotify(e.target.checked, el.querySelector('.sv-note')));
        if (room) {                                        // Auswahl zum Löschen (1.8.130), übersteht das Neuzeichnen
          el._sel = new Set();
          const upd = () => { const b = el.querySelector('[data-sv="del-sel"]'); b.disabled = !el._sel.size;
            b.textContent = (EN ? 'Delete selected' : 'Ausgewählte löschen') + (el._sel.size ? ` (${el._sel.size})` : ''); };
          el._selUpd = upd;
          el.querySelector('.sv-board').addEventListener('change', e => { const c = e.target.closest('[data-pid]'); if (!c) return;
            if (c.checked) el._sel.add(Number(c.dataset.pid)); else el._sel.delete(Number(c.dataset.pid));
            c.closest('tr').classList.toggle('row-sel', c.checked); upd(); });
          // Aufräumen (1.8.131): Häkchen und Löschknöpfe erst nach „Aufräumen“; im Modus wählt ein Klick die ganze Zeile
          el.querySelector('.sv-board').addEventListener('click', e => {
            if (!el.classList.contains('sv-editing') || e.target.closest('input, a, button')) return;
            const c = e.target.closest('tr') && e.target.closest('tr').querySelector('[data-pid]'); if (!c) return;
            c.checked = !c.checked; c.dispatchEvent(new Event('change', { bubbles: true })); });
          el.querySelector('.sv-edit').addEventListener('click', () => {
            const on = !el.classList.contains('sv-editing');
            el.classList.toggle('sv-editing', on);
            const b = el.querySelector('.sv-edit'); b.setAttribute('aria-pressed', on ? 'true' : 'false');
            b.textContent = on ? (EN ? '✓ Done' : '✓ Fertig') : `🧹 ${EN ? 'Tidy up' : 'Aufräumen'}`;
            if (!on) { el._sel.clear(); el.querySelectorAll('.sv-board [data-pid]').forEach(c => { c.checked = false; c.closest('tr').classList.remove('row-sel'); });
              el.querySelector('.sv-selall').checked = false; upd(); } });
          el.querySelector('.sv-selall').addEventListener('change', e => { el.querySelectorAll('.sv-board [data-pid]').forEach(c => {
            c.checked = e.target.checked; c.closest('tr').classList.toggle('row-sel', c.checked);
            if (c.checked) el._sel.add(Number(c.dataset.pid)); else el._sel.delete(Number(c.dataset.pid)); }); upd(); });
        }
      }
      const t = x.stats || {}, c = x.clock || {};
      const radioS = x.freq_mhz ? `${dn(x.freq_mhz, 3)} MHz · SF${x.sf} · ${dn(x.bw_khz)} kHz · CR ${x.cr}${x.tx_power != null ? ` · ${x.tx_power} dBm` : ''}` : '';
      const clk = c.drift_s == null ? '' : c.set ? (EN ? `clock set (was ${meshDrift(c.drift_s)})` : `Uhr gestellt (ging ${meshDrift(c.drift_s)})`)
        : c.ahead ? (EN ? `clock ${meshDrift(c.drift_s)} – the firmware cannot set it back` : `Uhr geht ${meshDrift(c.drift_s)} – zurückstellen lässt die Firmware nicht zu`)
        : (EN ? 'clock right' : 'Uhr stimmt');
      const st2 = [t.battery_mv ? `${(t.battery_mv / 1000).toFixed(2).replace('.', DS)} V` : '', t.uptime_secs != null ? (EN ? 'up ' : 'läuft seit ') + upT(t.uptime_secs) : '',
        t.noise_floor != null ? (EN ? 'noise ' : 'Rauschen ') + t.noise_floor + ' dBm' : '',
        t.tx_air_secs != null ? (EN ? `airtime TX ${t.tx_air_secs} s / RX ${t.rx_air_secs} s` : `Sendezeit ${t.tx_air_secs} s / Empfang ${t.rx_air_secs} s`) : '',
        t.recv != null ? (EN ? `packets received ${t.recv}, sent ${t.sent}${t.recv_errors ? `, errors ${t.recv_errors}` : ''}` : `Pakete empfangen ${t.recv}, gesendet ${t.sent}${t.recv_errors ? `, Fehler ${t.recv_errors}` : ''}`) : ''].filter(Boolean).join(' · ');
      el.querySelector('.sv-title').innerHTML = `${esc(meshRole(x.role))} ${EN ? 'on USB' : 'am USB'}: <span class="no-i18n">${esc(x.name || '?')}</span>`;
      el.querySelector('.sv-info').textContent = [x.key ? 'ID ' + x.key : '', x.version, x.board, radioS].filter(Boolean).join(' · ');   // ID: Anfang des öffentlichen Schlüssels (1.8.113)
      el.querySelector('.sv-stats').textContent = [st2, clk].filter(Boolean).join(' · ');
      const nm = el.querySelector('.sv-name'); if (document.activeElement !== nm) nm.value = x.name || '';
      const ow = el.querySelector('.sv-owner'); if (document.activeElement !== ow) ow.value = x.owner_info || '';
      el.querySelector('.sv-pos').textContent = x.lat != null ? `Position: ${dn(x.lat, 3)} / ${dn(x.lon, 3)}` : (EN ? 'Position: none' : 'Position: keine');
      svRenderSettings(el, x);
      svScopeRender(el, x);
      if (!room) continue;
      el.querySelector('.sv-pw').placeholder = x.guest_password_set ? (EN ? 'set – empty = no password' : 'gesetzt – leer = kein Passwort') : (EN ? 'none set' : 'keins gesetzt');
      el.querySelector('.sv-ro').checked = !!x.read_only;
      el.querySelector('.sv-notify').checked = boardRules().some(r => r.enabled !== false);
      // Anmeldung des Companion am Server (damit die Beiträge hierher kommen)
      const r = (st.rooms || []).find(q => q.key === x.key) || {};
      el.querySelector('.sv-login').textContent = st.state !== 'connected'
        ? (EN ? 'No companion on USB – posts reach the Pi only through a companion node that is logged in to the server.' : 'Kein Companion am USB – Beiträge kommen nur über einen Companion-Node, der am Server angemeldet ist.')
        : r.logged_in ? (EN ? `The Pi's companion is logged in (${r.admin ? 'admin' : 'member'}) – new posts arrive within seconds.` : `Der Companion des Pi ist angemeldet (${r.admin ? 'Admin' : 'Mitglied'}) – neue Beiträge kommen in Sekunden.`)
        : r.pending ? (EN ? 'Logging in …' : 'Melde an …')
        : r.no_contact ? (EN ? 'The companion does not know this server yet – the server sent an advert, logging in again shortly.' : 'Der Companion kennt diesen Server noch nicht – der Server hat sich angekündigt, gleich neuer Versuch.')
        : r.failed ? (EN ? 'Login failed – guest password?' : 'Anmeldung abgelehnt – Gast-Passwort?') : (EN ? 'Not logged in yet.' : 'Noch nicht angemeldet.');
      const posts = board.filter(m => m.channel_name === x.name || !servers.some(y => y.name === m.channel_name));
      const hl = boardHl && Date.now() < boardHl.until ? boardHl.seen : Infinity;
      el._sel.forEach(id => { if (!posts.some(m => m.id === id)) el._sel.delete(id); });
      el._selUpd();
      el.querySelector('.sv-delrow').hidden = !posts.length;
      el.querySelector('.sv-selall').checked = posts.length > 0 && posts.every(m => el._sel.has(m.id));
      el.querySelector('.sv-edit').hidden = !posts.length;
      if (!posts.length) el.classList.remove('sv-editing');
      el.querySelector('.sv-board').innerHTML = posts.map(m => `<tr class="${m.id > hl ? 'row-new' : ''}${el._sel.has(m.id) ? ' row-sel' : ''}"><td class="sv-selcol"><input type="checkbox" data-pid="${m.id}"${el._sel.has(m.id) ? ' checked' : ''} aria-label="${EN ? 'select' : 'auswählen'}"></td><td class="mono-num">${fmtTime(m.time)}</td><td>${m.sender ? `<b class="no-i18n mesh-nn" data-nn="${esc(m.sender)}">${esc(m.sender)}</b>` : '<b>?</b>'}</td><td class="wrap no-i18n">${esc(m.text)}</td></tr>`).join('')
        || `<tr><td colspan="4" class="muted">${EN ? 'No posts yet.' : 'Noch keine Beiträge.'}</td></tr>`;
    }
  }
  // Schwarzes Brett (1.8.54): neuer Beitrag → Einblendung, Karte und Reiter hervorgehoben, auch zugeklappt oder auf
  // einem anderen Reiter. Gelesen ist er, sobald die Karte offen im Blick ist; der Stand gilt je Browser.
  let boardHl = null, boardLast = null;
  const boardVisible = () => { const v = document.querySelector('.view[data-view="mesh"]'), p = $('panel-meshsrv');
    return v && !v.hidden && !p.hidden && !p.classList.contains('folded') && document.visibilityState === 'visible'; };
  function meshBoardTick(b) {
    const id = Number(b.id || 0); if (!id) return;
    let seen = Number(localStorage.getItem('meshboard.seen') || 0);
    if (!seen) { seen = id; try { localStorage.setItem('meshboard.seen', String(id)); } catch (e) { /* privat */ } }   // erster Besuch: Altes ist nicht neu
    if (boardLast !== null && id > boardLast) {
      toast(`📌 ${EN ? 'New post on the notice board' : 'Neuer Beitrag am schwarzen Brett'} ${b.board || ''}: ${b.sender || '?'}: ${b.text || ''}`, 10000, false);
    }
    boardLast = id;
    const unread = id > seen;
    if (unread && boardVisible()) {                       // offen im Blick: als gelesen merken, neue Zeilen 2 min markiert
      boardHl = { seen, until: Date.now() + 120000 };
      try { localStorage.setItem('meshboard.seen', String(id)); } catch (e) { /* privat */ }
      loadMesh();
    }
    const p = $('panel-meshsrv'), h = p.querySelector(':scope > h2'), show = unread && !p.hidden && !boardVisible();   // ohne Room-Server am USB keine Karte
    p.classList.toggle('board-new', show);
    let bd = h.querySelector('.board-badge');
    if (show && !bd) { bd = document.createElement('span'); bd.className = 'board-badge no-i18n'; h.insertBefore(bd, h.querySelector('.card-status')); }
    if (bd) { if (show) bd.textContent = `● ${EN ? 'new' : 'neu'}: ${b.sender || '?'}`; else bd.remove(); }
    const tb = tabBtn('mesh');                                // Reiter „Empfang“ (MeshCore ab 1.8.137 dort)
    if (tb) { let n = tb.querySelector('.n.board-n'); if (show && !n) tb.insertAdjacentHTML('beforeend', `<span class="n board-n" title="${EN ? 'new post on the notice board' : 'neuer Beitrag am schwarzen Brett'}">📌</span>`); else if (!show && n) n.remove(); }
    document.title = (show ? '📌 ' : '') + document.title.replace(/^📌 /, '');
  }
  const boardRules = () => ((settings && settings.watchlist) || []).filter(r => r.type === 'event' && r.value === 'mesh_room');
  async function boardNotify(on, n) {                     // Häkchen an der Karte = Regel in der Beobachtungsliste
    const rest = ((settings && settings.watchlist) || []).filter(r => !(r.type === 'event' && r.value === 'mesh_room'));
    const own = boardRules();
    const list = on ? rest.concat(own.length ? own.map(r => ({ ...r, enabled: true, mail: true }))
      : [{ type: 'event', value: 'mesh_room', label: EN ? 'Notice board' : 'Schwarzes Brett', quiet_min: 0, mail: true, enabled: true }])
      : rest.concat(own.map(r => ({ ...r, enabled: false })));
    try {
      const d = await post('/api/settings', { watchlist: list }); settings.watchlist = d.settings.watchlist; renderWatch();
      note(n, on ? (EN ? '✓ new posts are reported (Settings → Watchlist, channels under Notifications)' : '✓ neue Beiträge werden gemeldet (Einstellungen → Beobachtungsliste, Wege unter Benachrichtigungen)')
        : (EN ? '✓ no longer reported' : '✓ wird nicht mehr gemeldet'));
    } catch (e) { note(n, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
  }

  const TEL = { 0: ['niemandem', 'nobody'], 1: ['nur freigegebenen Kontakten', 'permitted contacts only'], 2: ['allen', 'everyone'] };
  const ME_SET = [
    ['manual_add', 'beh', ['Neue Kontakte', 'New contacts'], { 0: ['automatisch übernehmen', 'add automatically'], 1: ['nur von Hand', 'manually only'] }],
    ['adv_loc', 'beh', ['Position im Advert', 'Position in the advert'], { 0: ['nicht senden', 'do not send'], 1: ['mitsenden', 'send'] }],
    ['telem_base', 'beh', ['Gerätewerte auf Anfrage (Akku …)', 'Device values on request (battery …)'], TEL],
    ['telem_loc', 'beh', ['Position auf Anfrage', 'Position on request'], TEL],
    ['telem_env', 'beh', ['Umweltsensoren auf Anfrage', 'Environment sensors on request'], TEL],
    ['multi_acks', 'adv', ['Empfangsbestätigung doppelt senden', 'Send acknowledgements twice'], { 0: ['aus (Vorgabe)', 'off (default)'], 1: ['an', 'on'] }],
    // Kennung im Weg (1.8.165): der Companion meldet den Wert nicht zurück – gezeigt wird der zuletzt hier gesetzte
    ['path_hash', 'beh', ['Kennung im Weg (eigene Nachrichten)', 'ID size in the path (own messages)'], { '': ['– unbekannt (z. B. in der App gesetzt) –', '– unknown (e.g. set in the app) –'], 0: ['1 Byte – bis 64 Sprünge (Vorgabe)', '1 byte – up to 64 hops (default)'], 1: ['2 Byte – bis 32 Sprünge', '2 bytes – up to 32 hops'], 2: ['3 Byte – bis 21 Sprünge', '3 bytes – up to 21 hops'] }, true],
  ];
  function meshRenderSettings(st) {
    const me = st.self || {}, L = a => (EN && a[1]) || a[0];
    for (const [grp, box] of [['beh', $('meshBeh')], ['adv', $('meshAdv')]]) {
      const rows = ME_SET.filter(r => r[1] === grp && (me[r[0]] != null || r[4]));
      if (box.dataset.keys !== rows.map(r => r[0]).join(',')) {
        box.dataset.keys = rows.map(r => r[0]).join(',');
        box.innerHTML = rows.map(([k, , lbl, opts]) => `<label class="field sv-set"><span>${esc(L(lbl))}</span><select data-meset="${k}">`
          + Object.entries(opts).map(([v, t]) => `<option value="${v}">${esc(L(t))}</option>`).join('') + '</select></label>').join('');
      }
      box.querySelectorAll('select[data-meset]').forEach(sel => { if (document.activeElement !== sel) sel.value = sel.dataset.meset === 'path_hash' ? (st.path_hash == null ? '' : String(st.path_hash)) : String(me[sel.dataset.meset]); });
      if (grp === 'adv') $('meshAdvBox').hidden = !rows.length;
    }
    if (document.activeElement !== $('meshProf')) $('meshProf').value = me.profile || '';
    const rc = st.radio_check, rcEl = $('meshRadioCheck');
    rcEl.className = 'hint' + (rc && rc.state === 'deaf' ? ' warn-text' : '');
    rcEl.textContent = !rc ? '' : rc.state === 'pending' ? (EN ? 'After the radio change: waiting for the first packets (up to 10 min) …' : 'Nach dem Funkwechsel: warte auf die ersten Pakete (bis zu 10 min) …')
      : rc.state === 'ok' ? (EN ? '✓ After the radio change the node hears the mesh.' : '✓ Nach dem Funkwechsel hört der Node das Mesh.')
      : (EN ? '⚠ After the radio change the node heard nothing for 10 minutes – the other nodes probably use the other profile. Switch back?' : '⚠ Nach dem Funkwechsel hat der Node 10 Minuten lang nichts gehört – die anderen Nodes haben wohl das andere Profil. Zurückstellen?');
  }
  // Reichweite des Companions (1.8.193): Nodes, die direkt (ohne Repeater) gehört wurden – Karte mit Farbe nach dem
  // besten SNR, Tabelle nach Entfernung. Zeitraum fest wählbar (1/7/30 Tage), gemerkt.
  const SNR_COL = s => s == null ? '#94a3b8' : s >= 5 ? '#22c55e' : s >= 0 ? '#a3e635' : s >= -5 ? '#f59e0b' : '#ef4444';
  let meshReachMapObj = null;
  async function meshReachLoad() {
    const sel = $('meshReachDays');
    let d; try { d = await api('/api/mesh/reach?days=' + sel.value); } catch (e) { $('meshReachSum').textContent = I18N.t(e.message); return; }
    const ns = (d.nodes || []).filter(x => !x.own).sort((a, b) => (b.km ?? -1) - (a.km ?? -1));
    const wp = ns.filter(x => x.km != null), far = wp[0], snrs = ns.map(x => x.snr_best).filter(x => x != null).sort((a, b) => a - b);
    const med = snrs.length ? snrs[snrs.length >> 1] : null;
    $('meshReachSum').innerHTML = ns.length
      ? (EN ? `<b>${ns.length}</b> nodes heard directly (of ${d.heard} heard at all)${far ? ` · farthest <b class="no-i18n">${esc(far.name)}</b> ${meshDistT(far.km)}` : ''}${med != null ? ` · median of the best SNR ${dn(med, 1)} dB` : ''}`
        : `<b>${ns.length}</b> Nodes direkt gehört (von ${d.heard} überhaupt gehörten)${far ? ` · am weitesten <b class="no-i18n">${esc(far.name)}</b> ${meshDistT(far.km)}` : ''}${med != null ? ` · Median des besten SNR ${dn(med, 1)} dB` : ''}`)
      : (EN ? 'No node heard directly in this period.' : 'In diesem Zeitraum kein Node direkt gehört.');
    $('meshReachList').innerHTML = ns.map(x => `<tr><td><b class="mesh-nn no-i18n" data-nk="${esc(x.key)}">${esc(x.name)}</b></td><td>${esc(meshTypeT(x.type))}</td>`
      + `<td class="mono-num">${x.km != null ? meshDistT(x.km) : '–'}</td><td class="mono-num"><span class="snr-dot" style="background:${SNR_COL(x.snr_best)}"></span>${x.snr_best != null ? dn(x.snr_best, 1) + ' dB' : '–'}</td>`
      + `<td class="mono-num">${x.snr_avg != null ? dn(x.snr_avg, 1) + ' dB' : '–'}</td><td class="mono-num">${x.rssi_best != null ? x.rssi_best + ' dBm' : '–'}</td>`
      + `<td class="mono-num">${x.count}</td><td>${esc(tfmt(x.last, { date: true }))}</td></tr>`).join('')
      || `<tr><td colspan="8" class="muted">–</td></tr>`;
    const box = $('meshReachMap');
    if (!wp.length) { box.hidden = true; $('meshReachLegend').textContent = ''; return; }
    box.hidden = false;
    try { await loadLeaflet(); } catch (e) { box.classList.add('no-map'); box.innerHTML = `<p class="muted">${EN ? 'Map not available – the browser cannot reach the map service.' : 'Karte nicht verfügbar – der Browser erreicht den Kartendienst nicht.'}</p>`; return; }
    box.classList.remove('no-map');
    if (meshReachMapObj) { meshReachMapObj.remove(); meshReachMapObj = null; }
    box.innerHTML = '';
    const m = meshReachMapObj = L.map(box, { zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 160 });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '© OpenStreetMap' }).addTo(m);
    const rend = L.canvas({ padding: 0.3 }), tip = { direction: 'top', offset: [0, -6], className: 'map-tip no-i18n' }, pts = [];
    if (d.home) { L.circleMarker(d.home, { radius: 7, color: '#ffffff', fillColor: '#ef4444', fillOpacity: 1, weight: 2, renderer: rend }).bindTooltip('QTH', tip).addTo(m); pts.push(d.home); }
    for (const x of wp) {
      const p = [x.lat, x.lon]; pts.push(p);
      if (d.home) L.polyline([d.home, p], { color: SNR_COL(x.snr_best), weight: 1.5, opacity: .55, renderer: rend }).addTo(m);
      L.circleMarker(p, { radius: 6, color: '#ffffff', fillColor: SNR_COL(x.snr_best), fillOpacity: 1, weight: 1.5, renderer: rend })
        .bindTooltip(`<b>${esc(x.name)}</b> · ${meshDistT(x.km)} · SNR ${x.snr_best != null ? dn(x.snr_best, 1) : '–'} dB`, tip).addTo(m);
    }
    setTimeout(() => { m.invalidateSize(); m.fitBounds(pts, { padding: [25, 25], maxZoom: 13 }); }, 60);
    $('meshReachLegend').textContent = EN ? 'Colour = best SNR: green ≥ 5 dB · light green 0–5 · orange −5–0 · red below −5 (close to the limit). Red dot: your QTH.'
      : 'Farbe = bestes SNR: grün ab 5 dB · hellgrün 0–5 · orange −5 bis 0 · rot unter −5 (nahe an der Grenze). Roter Punkt: dein QTH.';
  }
  $('meshReachDays').addEventListener('change', meshReachLoad);
  // Region (Scope) des Companions (1.8.186): feste Auswahl aus den Regionen, die die Repeater in der Nähe weiterleiten –
  // gefunden mit „Mesh nach Regionen absuchen“ (die nächsten Repeater werden nacheinander gefragt). Gilt für alles,
  // was der Companion per Flood sendet; einen eigenen Scope nur für den Antwortbot kennt die Firmware nicht.
  const SCOPE_ROWS = 12;                                  // Regionsliste: so viele zuletzt gefragte Repeater (1.8.260)
  let meshScopeTimer = null, meshScopeSig = '';
  async function meshScopeLoad() {
    clearTimeout(meshScopeTimer);
    let d; try { d = await api('/api/mesh/scope'); } catch (e) { return; }
    const sel = $('meshScope'), sc = d.scan || {}, regs = d.regions || {};
    const sig = JSON.stringify([d.current, d.supported, Object.keys(regs), Object.values(regs).map(x => x.length)]);
    if (sig !== meshScopeSig && document.activeElement !== sel) {
      meshScopeSig = sig;
      const opts = [['', EN ? 'no region – send without a tag' : 'keine Region – ohne Markierung senden']]
        .concat(Object.entries(regs).map(([r, rp]) => [r, `${r} – ${rp.length} Repeater (${rp.slice(0, 3).join(', ')}${rp.length > 3 ? ' …' : ''})`]));
      if (d.current && !regs[d.current]) opts.push([d.current, `${d.current} – ${EN ? 'set now, not found nearby' : 'eingestellt, in der Nähe nicht gefunden'}`]);
      sel.innerHTML = opts.map(([v, t]) => `<option value="${esc(v)}" class="no-i18n">${esc(t)}</option>`).join('');
      sel.value = d.current || '';
    }
    sel.disabled = !d.supported;
    $('meshScopeScan').disabled = !!sc.running || !d.supported;
    const h = $('meshScopeHint');
    h.textContent = !d.supported ? (I18N.t(d.error || '') || (EN ? 'No node connected.' : 'Kein Node verbunden.'))
      : sc.running ? (EN ? `asking repeater ${sc.done + 1} of ${sc.total}: ${sc.current} …` : `frage Repeater ${sc.done + 1} von ${sc.total}: ${sc.current} …`)
      : (d.asked || []).length ? (EN ? `${(d.asked || []).filter(x => x.answered).length} of ${(d.asked || []).length} repeaters answered (last 14 days). Repeaters with a region filter only pass on packets of their regions.`
        : `${(d.asked || []).filter(x => x.answered).length} von ${(d.asked || []).length} Repeatern haben geantwortet (letzte 14 Tage). Repeater mit Regionsfilter leiten nur Pakete ihrer Regionen weiter.`)
      : (EN ? 'Not searched yet – the nearest repeaters (up to 3 hops) are asked one after the other, about 20 s each.' : 'Noch nicht gesucht – die nächsten Repeater (bis 3 Sprünge) werden nacheinander gefragt, je etwa 20 s.');
    // 1.8.260: nur die zuletzt gefragten Repeater, neueste zuerst – die Liste wuchs sonst mit jeder Suche (14 Tage)
    const asked = [...(d.asked || [])].sort((x, y) => String(y.time || '').localeCompare(String(x.time || ''))), shown = asked.slice(0, SCOPE_ROWS);
    $('meshScopeList').innerHTML = shown.length ? `<table class="kv mesh-scope-tab"><tbody>${shown.map(x => `<tr><th class="no-i18n">${esc(x.name)}</th><td>${!x.answered ? `<span class="muted">${EN ? 'no answer' : 'keine Antwort'}</span>`
      : (x.regions || []).length ? `<span class="no-i18n">${esc(x.regions.join(', '))}</span>${x.unscoped ? ` <small class="muted">${EN ? '+ without region' : '+ auch ohne Region'}</small>` : ''}`
      // 1.8.292: Repeater ohne eigene Regionen – vorher stand dort nur „– + auch ohne Region“
      : x.unscoped ? (EN ? 'no region – only packets without a region' : 'keine Region – nur Pakete ohne Region') : '–'}${x.answered && x.missed ? `<br><small class="muted">${EN ? `answer of ${fmtTime(x.time)}, none since` : `Antwort vom ${fmtTime(x.time)}, seitdem keine`}</small>` : ''}</td></tr>`).join('')}</tbody></table>`
      + (asked.length > shown.length ? `<p class="hint">${EN ? `${asked.length - shown.length} older queries not shown` : `${asked.length - shown.length} ältere Abfragen ausgeblendet`}</p>` : '') : '';
    if (sc.running) meshScopeTimer = setTimeout(meshScopeLoad, 4000);
  }
  $('meshScope').addEventListener('change', async e => {
    const v = e.target.value;
    try { await post('/api/mesh/scope', { name: v }); toast(v ? (EN ? `✓ region ${v} set in the node` : `✓ Region ${v} im Node gesetzt`) : (EN ? '✓ no region – the node sends without a tag' : '✓ keine Region – der Node sendet ohne Markierung')); meshScopeSig = ''; }
    catch (err) { toast(I18N.t(err.message)); }
    meshScopeLoad();
  });
  // 1.8.230: sofort sichtbar, dass die Suche läuft – Text mit „ …“ bekommt das VFO-Rad, der Knopf ist gesperrt; die
  // Antwort des Pi enthält schon den Stand, die erste Abfrage folgt nach 1,5 s
  const meshScopeRunning = sc => { $('meshScopeHint').textContent = sc && sc.total ? (EN ? `asking repeater ${sc.done + 1} of ${sc.total}: ${sc.current || '…'} …` : `frage Repeater ${sc.done + 1} von ${sc.total}: ${sc.current || '…'} …`)
    : (EN ? 'Search starting – the nearest repeaters are asked one after the other …' : 'Suche startet – die nächsten Repeater werden nacheinander gefragt …'); };
  $('meshScopeScan').addEventListener('click', async () => {
    $('meshScopeScan').disabled = true; meshScopeRunning(null);
    let r;
    try { r = await post('/api/mesh/regions/scan', {}); } catch (err) { $('meshScopeHint').textContent = I18N.t(err.message); $('meshScopeScan').disabled = false; return; }
    meshScopeRunning(r.scan);
    clearTimeout(meshScopeTimer); meshScopeTimer = setTimeout(meshScopeLoad, 1500);
  });
  // Einstellungen von Repeater/Room-Server (1.8.129): feste Auswahl, sofort gespeichert; was die Firmware nicht kennt, fehlt
  const SV_SET = [
    ['advert.interval', 'beh', ['Advert an die Nachbarn', 'Advert to neighbours'], { 0: ['aus', 'off'], 60: ['jede Stunde', 'every hour'], 120: ['alle 2 h', 'every 2 h'], 180: ['alle 3 h', 'every 3 h'], 240: ['alle 4 h', 'every 4 h'] }],
    ['flood.advert.interval', 'beh', ['Advert übers ganze Mesh', 'Advert across the mesh'], { 0: ['aus', 'off'], 3: ['alle 3 h', 'every 3 h'], 6: ['alle 6 h', 'every 6 h'], 12: ['alle 12 h', 'every 12 h'], 24: ['einmal am Tag', 'once a day'], 47: ['alle 47 h (Vorgabe)', 'every 47 h (default)'], 72: ['alle 3 Tage', 'every 3 days'], 168: ['einmal pro Woche', 'once a week'] }],
    ['flood.max', 'adv', ['Weitergeben höchstens bis Hop', 'Pass on up to hop'], { 8: ['8'], 16: ['16'], 32: ['32'], 64: ['64 (Vorgabe)', '64 (default)'] }],
    ['path.hash.mode', 'adv', ['Kennung im Advert', 'ID size in adverts'], { 0: ['1 Byte (Vorgabe)', '1 byte (default)'], 1: ['2 Byte', '2 bytes'], 2: ['3 Byte', '3 bytes'] }],
    ['loop.detect', 'adv', ['Schleifen erkennen', 'Detect loops'], { off: ['aus (Vorgabe)', 'off (default)'], minimal: ['wenig', 'minimal'], moderate: ['mittel', 'moderate'], strict: ['streng', 'strict'] }],
    ['txdelay', 'adv', ['Verzögerung beim Weitersenden', 'Delay when relaying'], { 0: ['keine', 'none'], 0.3: ['0,3'], 0.5: ['0,5 (Vorgabe)', '0.5 (default)'], 1: ['1'], 1.5: ['1,5'], 2: ['2'] }],
    ['direct.txdelay', 'adv', ['Verzögerung bei Direktnachrichten', 'Delay for direct traffic'], { 0: ['keine', 'none'], 0.2: ['0,2'], 0.3: ['0,3'], 0.5: ['0,5'], 1: ['1'], 2: ['2'] }],
    ['rxdelay', 'adv', ['Empfangsverzögerung (Versuch)', 'Receive delay (experimental)'], { 0: ['aus (Vorgabe)', 'off (default)'], 3: ['3'], 5: ['5'], 10: ['10'], 20: ['20'] }],
    ['agc.reset.interval', 'adv', ['Verstärkungsregelung zurücksetzen', 'Reset gain control'], { 0: ['aus (Vorgabe)', 'off (default)'], 120: ['alle 2 min', 'every 2 min'], 300: ['alle 5 min', 'every 5 min'], 500: ['alle 8 min', 'every 8 min'], 1000: ['alle 17 min', 'every 17 min'] }],
  ];
  function svRenderSettings(el, x) {
    const cfg = x.cfg || {}, L = a => (EN && a[1]) || a[0];
    for (const grp of ['beh', 'adv']) {
      const box = el.querySelector('.sv-' + grp), rows = SV_SET.filter(r => r[1] === grp && cfg[r[0]] != null);
      if (box.dataset.keys !== rows.map(r => r[0]).join(',')) {
        box.dataset.keys = rows.map(r => r[0]).join(',');
        box.innerHTML = rows.map(([k, , lbl, opts]) => `<label class="field sv-set"><span>${esc(L(lbl))}</span><select data-svset="${k}">`
          + Object.entries(opts).map(([v, t]) => `<option value="${v}">${esc(L(t))}</option>`).join('') + '</select></label>').join('');
      }
      box.querySelectorAll('select[data-svset]').forEach(sel => {
        if (document.activeElement === sel) return;
        const v = cfg[sel.dataset.svset];
        if (![...sel.options].some(o => o.value === v)) sel.insertAdjacentHTML('beforeend', `<option value="${esc(v)}" disabled>${esc(v)} (${EN ? 'set on the node' : 'am Node eingestellt'})</option>`);
        sel.value = v;
      });
      if (grp === 'adv') el.querySelector('.sv-advbox').hidden = !rows.length;
    }
    // Funk: nur anzeigen; wechseln nur zwischen den beiden Profilen
    const rep = cfg.repeat == null ? '' : (cfg.repeat === 'on' ? (EN ? 'relays packets of other nodes (repeater function): on' : 'leitet Pakete anderer Nodes weiter (Repeater-Funktion): an')
      : (EN ? 'relays packets of other nodes: off' : 'leitet Pakete anderer Nodes weiter: aus'));
    const duty = cfg.dutycycle != null ? (EN ? `airtime share ${cfg.dutycycle} %` : `Sendeanteil ${cfg.dutycycle} %`) : cfg.af != null ? `airtime factor ${cfg.af}` : '';
    el.querySelector('.sv-radio').textContent = [x.freq_mhz ? `${dn(x.freq_mhz, 3)} MHz · ${dn(x.bw_khz)} kHz · SF${x.sf} · CR${x.cr}` : '',
      x.tx_power != null ? `${x.tx_power} dBm` : '', duty, rep].filter(Boolean).join(' · ');
    const ps = el.querySelector('.sv-prof');
    if (document.activeElement !== ps) ps.value = x.profile || '';
    const rc = x.radio_check, rcEl = el.querySelector('.sv-radio-check');
    rcEl.className = 'hint sv-radio-check' + (rc && rc.state === 'deaf' ? ' warn-text' : '');
    rcEl.textContent = !rc ? '' : rc.state === 'pending' ? (EN ? 'After the radio change: waiting for the first packets (up to 10 min) …' : 'Nach dem Funkwechsel: warte auf die ersten Pakete (bis zu 10 min) …')
      : rc.state === 'ok' ? (EN ? '✓ After the radio change the node hears the mesh.' : '✓ Nach dem Funkwechsel hört der Node das Mesh.')
      : (EN ? '⚠ After the radio change the node heard nothing for 10 minutes – the other nodes probably use the other profile. Switch back?' : '⚠ Nach dem Funkwechsel hat der Node 10 Minuten lang nichts gehört – die anderen Nodes haben wohl das andere Profil. Zurückstellen?');
    const fi = cfg['flood.advert.interval'];
    el.querySelector('.sv-adv-hint').textContent = EN
      ? `“Send advert” goes across the whole mesh and costs airtime on every repeater – only needed after a change (name, position)${fi && fi !== '0' ? `; otherwise the node announces itself every ${fi} h by itself` : ''}.`
      : `„Advert versenden“ geht übers ganze Mesh und kostet bei jedem Repeater Sendezeit – nur nach einer Änderung nötig (Name, Position)${fi && fi !== '0' ? `, sonst meldet sich der Node alle ${fi} h von selbst` : ''}.`;
  }
  // Standard-Region des Room-Servers (1.8.186): nur wenn seine Firmware „region default“ kennt (x.scope vorhanden).
  // Auswahl aus den gefundenen Regionen (Suche in den Companion-Einstellungen), dazu „keine“ und der aktuelle Wert.
  let meshRegionsCache = { t: 0, regs: {} };
  async function svScopeRender(el, x) {
    const box = el.querySelector('.sv-scopebox');
    box.hidden = x.scope == null;
    if (x.scope == null) return;
    if (Date.now() - meshRegionsCache.t > 60000) {
      meshRegionsCache.t = Date.now();
      try { meshRegionsCache.regs = (await api('/api/mesh/regions')).regions || {}; } catch (e) { /* bleibt leer */ }
    }
    const sel = el.querySelector('.sv-scope'), regs = meshRegionsCache.regs;
    const opts = [['', EN ? 'no region' : 'keine Region']].concat(Object.entries(regs).map(([r, rp]) => [r, `${r} – ${rp.length} Repeater`]));
    if (x.scope && !regs[x.scope]) opts.push([x.scope, `${x.scope} – ${EN ? 'set now' : 'eingestellt'}`]);
    const sig = JSON.stringify(opts);
    if (sel.dataset.sig !== sig && document.activeElement !== sel) { sel.dataset.sig = sig; sel.innerHTML = opts.map(([v, t]) => `<option value="${esc(v)}" class="no-i18n">${esc(t)}</option>`).join(''); }
    if (document.activeElement !== sel) sel.value = x.scope || '';
  }
  // Position auf der Karte wählen (1.8.129): Klick setzt die Markierung, Genauigkeit wählbar
  // Karte zum Wählen der Position (Room-Server 1.8.129, Companion 1.8.132): Klick setzt die Markierung
  async function mapPick(holder, box, mapEl, lat, lon, setBtn, n) {
    box.hidden = false;
    try { await loadLeaflet(); } catch (e) { box.hidden = true; note(n, EN ? 'The map needs internet (map tiles) – not reachable.' : 'Die Karte braucht Internet (Kartenkacheln) – nicht erreichbar.', true); return; }
    if (!holder._map) {
      const has = lat != null && (lat || lon), c = has ? [lat, lon] : [51, 10];
      holder._map = L.map(mapEl).setView(c, has ? 12 : 6);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '© OpenStreetMap' }).addTo(holder._map);
      if (has) holder._mark = L.marker(c).addTo(holder._map);
      holder._map.on('click', e => { holder._pick = e.latlng; if (holder._mark) holder._mark.setLatLng(e.latlng); else holder._mark = L.marker(e.latlng).addTo(holder._map);
        setBtn.disabled = false; });
    }
    setTimeout(() => holder._map.invalidateSize(), 50);
  }
  function svMapOpen(el) {
    const st = (lastMeshServers || []).find(s => (s.key || s.port) === el.dataset.key) || {};
    mapPick(el, el.querySelector('.sv-mapbox'), el.querySelector('.sv-map'), st.lat, st.lon, el.querySelector('[data-sv="pos-set"]'), el.querySelector('.sv-note'));
  }
  // ---------- Room-Server auf dem HAT (1.8.249) ----------
  // Eigene Karte wie die eines Room-Servers am USB: Brett (was der Room-Server in openHop gespeichert hat, dazu die
  // älteren Beiträge vom USB-Room aus der Liste des Pi), als Server posten, löschen auf dem Server, melden; Einstellungen
  // gehen in die openHop-Konfiguration (openHop startet neu). Das Brett kommt über den Helfer – nur bei offenem Reiter,
  // höchstens alle 30 s.
  let hatRoom = { el: null, data: null, t: 0, busy: false, sel: new Set(), edit: false };
  const hrAdv = [0, 1, 2, 3, 6, 12, 24, 48, 72, 168], hrDir = [0, 1, 2, 3, 4, 6, 8, 12, 24];
  const hrH = h => h ? `${h} h` : (EN ? 'off' : 'aus');
  function renderHatRoom(hr) {
    const box = $('meshServers');
    if (!hr) { if (hatRoom.el) { hatRoom.el.remove(); hatRoom.el = null; } return; }
    let el = hatRoom.el;
    if (!el) {
      el = hatRoom.el = document.createElement('div'); el.className = 'mesh-server hat-room'; el.dataset.key = 'hat';
      el.innerHTML = `<b class="sv-title"></b><div class="hint sv-info hr-info"></div>
        <div class="chips mesh-tabs sv-tabs" role="tablist"><button type="button" class="chip" role="tab" data-hrtab="board">${EN ? 'Notice board' : 'Schwarzes Brett'}</button><button type="button" class="chip" role="tab" data-hrtab="members">${EN ? 'Members' : 'Mitglieder'}</button><button type="button" class="chip" role="tab" data-hrtab="set">⚙ ${EN ? 'Settings' : 'Einstellungen'}</button></div>
        <div data-hrpane="board">
          <div class="sv-boardhead"><p class="hint hr-login"></p><button type="button" class="btn btn-small" data-hr="relogin">${EN ? 'Log the bot in again' : 'Bot neu anmelden'}</button><button type="button" class="btn btn-small sv-edit hr-edit" aria-pressed="false">🧹 ${EN ? 'Tidy up' : 'Aufräumen'}</button></div>
          <div class="mesh-set-row hr-loginbox" hidden><label class="field"><span>${EN ? 'Admin password of the room' : 'Admin-Passwort des Rooms'}</span><input type="password" class="hr-lpw" maxlength="15" autocomplete="new-password" spellcheck="false"></label><button type="button" class="btn" data-hr="login">${EN ? 'Log in' : 'Anmelden'}</button></div>
          <div class="table-wrap"><table class="table mesh-board hr-board"><thead><tr><th class="sv-selcol"><input type="checkbox" class="hr-selall" aria-label="${EN ? 'select all' : 'alle auswählen'}"></th><th>${EN ? 'Time' : 'Zeit'} (<span class="tzl">UTC</span>)</th><th>${EN ? 'Author' : 'Von'}</th><th>${EN ? 'Post' : 'Beitrag'}</th></tr></thead><tbody></tbody></table></div>
          <div class="actions sv-delrow hr-delrow"><button type="button" class="btn btn-danger" data-hr="del-sel" disabled>${EN ? 'Delete selected' : 'Ausgewählte löschen'}</button><button type="button" class="btn btn-danger" data-hr="del-all">${EN ? 'Delete all' : 'Alle löschen'}</button>
            <span class="hint">${EN ? 'Deletes on the room server (and older posts from the Pi’s list) – members who already have a post keep it.' : 'Löscht auf dem Room-Server (und ältere Beiträge aus der Liste des Pi) – wer einen Beitrag schon hat, behält ihn.'}</span></div>
          <label class="check"><input type="checkbox" class="hr-notify"> ${EN ? 'Report new posts by mail / push / Telegram' : 'Neue Beiträge per Mail / Push / Telegram melden'}</label>
          <div class="mesh-set-row"><label class="field"><span>${EN ? 'Post as the server (goes to all members)' : 'Beitrag als Server schreiben (geht an alle Mitglieder)'}</span><input type="text" class="hr-post" maxlength="151" autocomplete="off"></label><button type="button" class="btn" data-hr="post">${EN ? 'Post' : 'Posten'}</button></div>
          <p class="hint hr-txhint"></p>
        </div>
        <div data-hrpane="members" hidden>
          <p class="hint hr-minfo"></p>
          <div class="table-wrap"><table class="table hr-members"><thead><tr><th>${EN ? 'Member' : 'Mitglied'}</th><th>${EN ? 'Role' : 'Rolle'}</th><th>${EN ? 'Last login' : 'Zuletzt angemeldet'}</th><th>${EN ? 'Last active' : 'Zuletzt aktiv'}</th></tr></thead><tbody></tbody></table></div>
          <p class="hint">${EN ? 'Only shown here – who may log in is managed in the user administration of the room server.' : 'Nur zum Ansehen – wer sich anmelden darf, verwaltest du in der Benutzerverwaltung des Room-Servers.'}</p>
        </div>
        <div data-hrpane="set" hidden>
          <p class="hint warn-text">${EN ? 'Saving restarts openHop – repeater and room are unreachable for about half a minute.' : 'Speichern startet openHop neu – Repeater und Room sind dann etwa eine halbe Minute nicht erreichbar.'}</p>
          <h4 class="sub">${EN ? 'General' : 'Allgemein'}</h4>
          <div class="mesh-set-row"><label class="field"><span>Name</span><input type="text" class="hr-name" maxlength="31" autocomplete="off"></label><button type="button" class="btn" data-hr="name">${EN ? 'Save name' : 'Name speichern'}</button></div>
          <h4 class="sub">${EN ? 'Access' : 'Zugang'}</h4>
          <div class="mesh-set-row"><label class="field"><span>${EN ? 'Guest password (to read and write)' : 'Gast-Passwort (lesen und schreiben)'}</span><input type="password" class="hr-gpw" maxlength="15" autocomplete="new-password" spellcheck="false"></label><button type="button" class="btn" data-hr="guest">${EN ? 'Set' : 'Setzen'}</button><button type="button" class="btn" data-hr="guest-del">${EN ? 'Remove' : 'Entfernen'}</button></div>
          <p class="hint hr-gstate"></p>
          <label class="check"><input type="checkbox" class="hr-ro"> ${EN ? 'others without password may read (read-only guests)' : 'ohne Passwort nur lesen erlaubt (Gäste)'}</label>
          <div class="mesh-set-row"><label class="field"><span>${EN ? 'New admin password' : 'Neues Admin-Passwort'}</span><input type="password" class="hr-apw" maxlength="15" autocomplete="new-password" spellcheck="false"></label><button type="button" class="btn" data-hr="admin">${EN ? 'Change' : 'Ändern'}</button></div>
          <h4 class="sub">Adverts</h4>
          <div class="mesh-set-row"><label class="field"><span>${EN ? 'Advert to the whole mesh (flood) every' : 'Advert übers ganze Netz (Flood) alle'}</span><select class="hr-adv">${hrAdv.map(h => `<option value="${h}">${hrH(h)}</option>`).join('')}</select></label>
            <label class="field"><span>${EN ? 'Advert to direct neighbours every' : 'Advert an direkte Nachbarn alle'}</span><select class="hr-dir">${hrDir.map(h => `<option value="${h}">${hrH(h)}</option>`).join('')}</select></label></div>
          <div class="mesh-set-row"><button type="button" class="btn" data-hr="advert">${EN ? 'Send advert now' : 'Advert jetzt senden'}</button><span class="hint hr-advhint"></span></div>
          <p class="hint">${EN ? 'Position and “send position in the advert”: System → Devices & network → HAT (shared by repeater and room).' : 'Position und „Position im Advert senden“: System → Geräte & Netz → HAT (gilt für Repeater und Room).'}</p>
        </div>
        <div class="save-note sv-note hr-note" aria-live="polite"></div>`;
      box.prepend(el);
      const tkey = 'f.mesh.srvtab.hat';
      const tab = t => { t = t === 'set' || t === 'members' ? t : 'board';       // Mitglieder: 1.8.259
        el.querySelectorAll('[data-hrtab]').forEach(b => { const on = b.dataset.hrtab === t; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
        el.querySelectorAll('[data-hrpane]').forEach(p => { p.hidden = p.dataset.hrpane !== t; }); return t; };
      let t0 = null; try { t0 = localStorage.getItem(tkey); } catch (e) { /* ohne Speicher */ }
      tab(t0);
      el.querySelector('.sv-tabs').addEventListener('click', e => { const b = e.target.closest('[data-hrtab]'); if (!b) return;
        const t = tab(b.dataset.hrtab); try { localStorage.setItem(tkey, t); } catch (x) { /* egal */ } hatRoomLoad(true); });
      el._svReset = () => { tab('board'); try { localStorage.setItem(tkey, 'board'); } catch (x) { /* egal */ } };
      el.addEventListener('click', e => { const b = e.target.closest('[data-hr]'); if (b) hatRoomAction(b.dataset.hr); });
      el.querySelector('.hr-edit').addEventListener('click', () => { hatRoom.edit = !hatRoom.edit; if (!hatRoom.edit) hatRoom.sel.clear(); hatRoomDraw(); });
      el.querySelector('.hr-board').addEventListener('change', e => {
        if (e.target.classList.contains('hr-selall')) { const all = [...el.querySelectorAll('.hr-board tbody [data-hrsel]')];
          all.forEach(c => { c.checked = e.target.checked; if (c.checked) hatRoom.sel.add(c.dataset.hrsel); else hatRoom.sel.delete(c.dataset.hrsel); }); }
        else if (e.target.dataset.hrsel) { if (e.target.checked) hatRoom.sel.add(e.target.dataset.hrsel); else hatRoom.sel.delete(e.target.dataset.hrsel); }
        el.querySelectorAll('.hr-board tbody [data-hrsel]').forEach(c => c.closest('tr').classList.toggle('row-sel', c.checked));
        hatRoomSelUpd(); });
      el.querySelector('.hr-board').addEventListener('click', e => {        // beim Aufräumen: Klick auf die Zeile = Häkchen
        if (!hatRoom.edit || e.target.closest('input, a, button')) return;
        const c = e.target.closest('tr') && e.target.closest('tr').querySelector('[data-hrsel]'); if (!c) return;
        c.checked = !c.checked; c.dispatchEvent(new Event('change', { bubbles: true })); });
      el.querySelector('.hr-ro').addEventListener('change', e => hatRoomAction('ro', e.target.checked));
      el.querySelector('.hr-adv').addEventListener('change', e => hatRoomAction('adv', e.target.value));
      el.querySelector('.hr-dir').addEventListener('change', e => hatRoomAction('dir', e.target.value));
      el.querySelector('.hr-notify').addEventListener('change', e => boardNotify(e.target.checked, el.querySelector('.hr-note')));
      el.querySelector('.hr-post').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); hatRoomAction('post'); } });
    }
    hatRoom.card = hr;
    el.querySelector('.sv-title').textContent = (EN ? 'Room server on the HAT · ' : 'Room-Server auf dem HAT · ') + (hr.name || 'Room');
    const li = hr.login || {};
    el.querySelector('.hr-login').textContent = li.logged_in ? (li.admin ? (EN ? 'Bot logged in as admin – new posts are also reported.' : 'Bot als Admin angemeldet – neue Beiträge werden auch gemeldet.') : (EN ? 'Bot logged in (not as admin).' : 'Bot angemeldet (nicht als Admin).'))
      : li.pending ? (EN ? 'Bot is logging in …' : 'Bot meldet sich an …') : li.failed ? (EN ? 'Bot login refused – log in again with the admin password.' : 'Anmeldung des Bots abgelehnt – mit dem Admin-Passwort neu anmelden.')
      : (EN ? 'Bot not logged in – posts are shown anyway, but not reported.' : 'Bot nicht angemeldet – das Brett steht trotzdem da, neue Beiträge werden aber nicht gemeldet.');
    el.querySelector('[data-hr="relogin"]').hidden = !!(li.logged_in && li.admin);
    if (document.activeElement !== el.querySelector('.hr-notify')) el.querySelector('.hr-notify').checked = boardRules().some(r => r.enabled);
    hatRoomLoad(false);
  }
  async function hatRoomLoad(force) {
    const el = hatRoom.el; if (!el || hatRoom.busy) return;
    if (!force && Date.now() - hatRoom.t < 30000) return;
    if (!panelOpen('panel-meshsrv')) return;
    hatRoom.busy = true; hatRoom.t = Date.now();
    try { hatRoom.data = await api('/api/hat/room'); hatRoomDraw(); } catch (e) { note(el.querySelector('.hr-note'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
    finally { hatRoom.busy = false; }
    if (!el.querySelector('[data-hrpane="members"]').hidden) hatRoomMembers();   // Mitglieder nur bei offenem Reiter
  }
  // Mitglieder (1.8.259): nur ansehen – Zugriffsliste und Abgleich des Bretts aus openHop, der eigene Bot markiert
  const hrRole = r => ({ admin: 'Admin', read_write: EN ? 'read and write' : 'lesen und schreiben', read_only: EN ? 'read only' : 'nur lesen', guest: EN ? 'guest' : 'Gast' })[r] || '–';
  async function hatRoomMembers() {
    const el = hatRoom.el; if (!el) return;
    let d; try { d = await api('/api/hat/room/members'); } catch (e) { d = { ok: false, error: e.message, members: [] }; }
    const ms = d.members || [];
    el.querySelector('.hr-minfo').textContent = !d.ok ? (EN ? 'Members not readable: ' : 'Mitglieder nicht lesbar: ') + I18N.t(d.error || '?')
      : (EN ? `${ms.length} members · ${ms.filter(m => m.active).length} active` : `${ms.length} Mitglieder · ${ms.filter(m => m.active).length} aktiv`)
        + (d.store_error ? (EN ? ' · openHop could not read its stored list – entries may be missing' : ' · openHop konnte seine gespeicherte Liste nicht lesen – es können Einträge fehlen') : '');
    el.querySelector('.hr-members tbody').innerHTML = ms.map(m => {
      const sub = [m.bot ? (EN ? 'this Pi (bot)' : 'dieser Pi (Bot)') : '', m.type, m.unsynced ? (EN ? `${m.unsynced} post${m.unsynced === 1 ? '' : 's'} still open` : `noch ${m.unsynced} ${m.unsynced === 1 ? 'Beitrag' : 'Beiträge'} offen`) : '',
        m.failures ? (EN ? `${m.failures} delivery failure${m.failures === 1 ? '' : 's'}` : `${m.failures} Zustellfehler`) : ''].filter(Boolean).join(' · ');
      return `<tr class="${m.login || m.active ? '' : 'hr-old'}${m.bot ? ' hr-bot' : ''}"><td><b class="no-i18n">${esc(m.name || (EN ? 'unknown' : 'unbekannt'))}</b> <small class="muted mono no-i18n">${esc(m.prefix)}</small>${sub ? `<br><small class="muted">${esc(sub)}</small>` : ''}</td>`
        + `<td data-l="${EN ? 'Role' : 'Rolle'}">${esc(hrRole(m.role))}</td><td class="mono-num" data-l="${EN ? 'Last login' : 'Zuletzt angemeldet'}">${m.login ? fmtTime(m.login) : (EN ? 'never' : 'nie')}</td><td class="mono-num" data-l="${EN ? 'Last active' : 'Zuletzt aktiv'}">${m.active ? fmtTime(m.active) : '–'}</td></tr>`;
    }).join('') || `<tr><td colspan="4" class="muted">${d.ok ? (EN ? 'No members yet.' : 'Noch keine Mitglieder.') : '–'}</td></tr>`;
  }
  function hatRoomDraw() {
    const el = hatRoom.el, d = hatRoom.data; if (!el || !d) return;
    const s = d.stats || {}, c = d.cfg || {};
    el.querySelector('.hr-info').textContent = !d.active ? (EN ? 'openHop is not running' : 'openHop läuft nicht')
      : !d.ok ? (EN ? 'Board not readable: ' : 'Brett nicht lesbar: ') + I18N.t(d.error || '?')
      : (EN ? `runs in openHop · ${s.total_messages ?? 0} posts · ${s.total_clients ?? 0} members, ${s.active_clients ?? 0} active` : `läuft in openHop · ${s.total_messages ?? 0} Beiträge · ${s.total_clients ?? 0} Mitglieder, ${s.active_clients ?? 0} aktiv`);
    const rows = (d.posts || []).map(p => ({ k: 's' + p.id, t: p.t, who: p.author || p.prefix || '?', text: p.text, srv: p.server, old: false }))
      .concat((d.old || []).map(p => ({ k: 'o' + p.id, t: p.t, who: p.author || '?', text: p.text, old: true })))
      .sort((a, b) => b.t - a.t);
    // neu seit dem letzten Blick (je Browser gemerkt): hervorgehoben, bis die Seite neu geladen wird
    const newest = Math.max(0, ...(d.posts || []).map(p => p.t || 0));
    if (hatRoom.hl == null) { let s = null; try { s = localStorage.getItem('f.mesh.hatroom.seen'); } catch (e) { /* ohne Speicher */ } hatRoom.hl = s == null ? Infinity : Number(s) || 0; }
    if (newest) try { localStorage.setItem('f.mesh.hatroom.seen', String(newest)); } catch (e) { /* egal */ }
    [...hatRoom.sel].forEach(k => { if (!rows.some(r => r.k === k)) hatRoom.sel.delete(k); });
    if (!rows.length) hatRoom.edit = false;
    el.classList.toggle('sv-editing', hatRoom.edit);
    el.querySelector('.hr-edit').setAttribute('aria-pressed', String(hatRoom.edit));
    el.querySelector('.hr-edit').hidden = !rows.length;
    el.querySelector('.hr-delrow').hidden = !rows.length;
    el.querySelector('.hr-selall').checked = rows.length > 0 && rows.every(r => hatRoom.sel.has(r.k));
    el.querySelector('.hr-board tbody').innerHTML = rows.map(r => `<tr class="${!r.old && r.t > hatRoom.hl ? 'row-new' : ''}${r.old ? ' hr-old' : ''}${hatRoom.sel.has(r.k) ? ' row-sel' : ''}"><td class="sv-selcol"><input type="checkbox" data-hrsel="${r.k}"${hatRoom.sel.has(r.k) ? ' checked' : ''} aria-label="${EN ? 'select' : 'auswählen'}"></td>`
      + `<td class="mono-num">${fmtTime(r.t)}</td><td>${r.srv ? `<b>${EN ? 'server' : 'Server'}</b>` : `<b class="no-i18n">${esc(r.who)}</b>`}</td><td class="wrap no-i18n">${esc(r.text)}${r.old ? ` <small class="muted hr-oldtag">${EN ? '(from the USB room, only in the Pi’s list)' : '(vom USB-Room, nur in der Liste des Pi)'}</small>` : ''}</td></tr>`).join('')
      || `<tr><td colspan="4" class="muted">${EN ? 'No posts yet.' : 'Noch keine Beiträge.'}</td></tr>`;
    hatRoomSelUpd();
    el.querySelector('.hr-txhint').textContent = d.tx ? '' : (EN ? 'Posting needs “Allow transmitting” in the HAT card (System → Devices & network).' : 'Posten geht erst mit „Senden erlauben“ in der HAT-Karte (System → Geräte & Netz).');
    el.querySelector('[data-hr="post"]').disabled = !d.tx;
    if (document.activeElement !== el.querySelector('.hr-name')) el.querySelector('.hr-name').value = c.name || d.name || '';
    el.querySelector('.hr-ro').checked = !!c.read_only;
    el.querySelector('.hr-gstate').textContent = c.guest ? (EN ? 'A guest password is set (never shown).' : 'Ein Gast-Passwort ist gesetzt (wird nie angezeigt).') : (EN ? 'No guest password – only the admin and, if allowed, read-only guests.' : 'Kein Gast-Passwort – nur der Admin und, wenn erlaubt, Gäste zum Lesen.');
    el.querySelector('[data-hr="guest-del"]').hidden = !c.guest;
    const setSel = (cls, v, list) => { const x = el.querySelector(cls); if (document.activeElement === x) return; const n = Number(v || 0);
      if (!list.includes(n)) x.insertAdjacentHTML('beforeend', `<option value="${n}">${hrH(n)}</option>`); x.value = String(n); };
    const canAdv = !!(d.active && d.tx);                    // 1.8.302: Advert sofort, ohne Neustart
    el.querySelector('[data-hr="advert"]').disabled = !canAdv;
    el.querySelector('.hr-advhint').textContent = !d.active ? (EN ? 'openHop is not running.' : 'openHop läuft nicht.')
      : !d.tx ? (EN ? 'Transmitting is off – tick “Allow transmitting” in the HAT card first.' : 'Senden ist aus – erst in der HAT-Karte „Senden erlauben“ anhaken.')
      : (EN ? 'Across the whole mesh, at most every 10 min, no restart.' : 'Übers ganze Netz, höchstens alle 10 min, ohne Neustart.');
    setSel('.hr-adv', c.advert_h, hrAdv); setSel('.hr-dir', c.direct_h, hrDir);
  }
  function hatRoomSelUpd() {
    const el = hatRoom.el; if (!el) return;
    const b = el.querySelector('[data-hr="del-sel"]'); b.disabled = !hatRoom.sel.size;
    b.textContent = (EN ? 'Delete selected' : 'Ausgewählte löschen') + (hatRoom.sel.size ? ` (${hatRoom.sel.size})` : '');
  }
  async function hatRoomAction(what, val) {
    const el = hatRoom.el, n = el.querySelector('.hr-note');
    const go = async (body, ok, restart) => {
      if (restart && !confirm(EN ? 'Save? openHop restarts – repeater and room are unreachable for about half a minute.' : 'Speichern? openHop startet neu – Repeater und Room sind etwa eine halbe Minute nicht erreichbar.')) { hatRoomDraw(); return null; }
      note(n, EN ? 'one moment …' : 'einen Moment …');
      try { const r = await post('/api/hat', body); if (r.board) { hatRoom.data = r.board; hatRoom.t = Date.now(); hatRoomDraw(); } note(n, ok);
        if (restart) setTimeout(() => hatRoomLoad(true), 20000);      // openHop startet neu – danach das Brett noch einmal holen
        return r; }
      catch (e) { note(n, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); hatRoomDraw(); return null; } };
    const pw = cls => { const x = el.querySelector(cls), v = x.value; if (!v) { note(n, EN ? 'Enter the password first' : 'Erst das Passwort eintragen', true); x.focus(); } return v; };
    if (what === 'post') { const x = el.querySelector('.hr-post'), t = x.value.trim(); if (!t) { x.focus(); return; }
      if (await go({ action: 'lora_room_post', text: t }, EN ? '✓ posted as the server' : '✓ als Server gepostet')) x.value = ''; return; }
    if (what === 'del-sel' || what === 'del-all') {
      const all = what === 'del-all', ks = [...hatRoom.sel];
      if (!confirm(all ? (EN ? 'Delete all posts on the room server (and the older ones in the Pi’s list)? Members who already have them keep them.' : 'Alle Beiträge auf dem Room-Server (und die älteren in der Liste des Pi) löschen? Wer sie schon hat, behält sie.')
        : (EN ? `Delete ${ks.length} posts?` : `${ks.length} Beiträge löschen?`))) return;
      const r = await go(all ? { action: 'lora_room_clear' } : { action: 'lora_room_delete', ids: ks.filter(k => k[0] === 's').map(k => k.slice(1)), old_ids: ks.filter(k => k[0] === 'o').map(k => k.slice(1)) },
        EN ? '✓ deleted' : '✓ gelöscht');
      if (r) { hatRoom.sel.clear(); hatRoomSelUpd(); } return; }
    if (what === 'advert') { const b = el.querySelector('[data-hr="advert"]'); b.disabled = true; await go({ action: 'lora_room_advert' }, EN ? '✓ advert sent' : '✓ Advert gesendet'); hatRoomDraw(); return; }
    if (what === 'relogin') { const b = el.querySelector('.hr-loginbox'); b.hidden = !b.hidden; if (!b.hidden) el.querySelector('.hr-lpw').focus(); return; }
    if (what === 'login') { const v = pw('.hr-lpw'); if (!v) return;
      try { await post('/api/hat', { action: 'lora_room_login', password: v }); el.querySelector('.hr-lpw').value = ''; el.querySelector('.hr-loginbox').hidden = true; note(n, EN ? '✓ bot logged in' : '✓ Bot angemeldet'); loadMesh(); }
      catch (e) { note(n, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); } return; }
    if (what === 'admin') { const v = pw('.hr-apw'); if (!v) return;
      if (!confirm(EN ? 'Change the admin password of the room on the HAT? openHop restarts.' : 'Admin-Passwort des Rooms auf dem HAT ändern? openHop startet dabei neu.')) return;
      try { await post('/api/hat', { action: 'lora_room_password', password: v }); el.querySelector('.hr-apw').value = ''; note(n, EN ? '✓ admin password changed' : '✓ Admin-Passwort geändert'); }
      catch (e) { note(n, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); } return; }
    if (what === 'name') { const v = el.querySelector('.hr-name').value.trim(); if (!v) return;
      await go({ action: 'lora_room_set', name: v }, EN ? '✓ name saved' : '✓ Name gespeichert', true); return; }
    if (what === 'guest') { const v = pw('.hr-gpw'); if (!v) return;
      if (await go({ action: 'lora_room_set', guest_password: v }, EN ? '✓ guest password set' : '✓ Gast-Passwort gesetzt', true)) el.querySelector('.hr-gpw').value = ''; return; }
    if (what === 'guest-del') { await go({ action: 'lora_room_set', guest_remove: true }, EN ? '✓ guest password removed' : '✓ Gast-Passwort entfernt', true); return; }
    if (what === 'ro') { await go({ action: 'lora_room_set', read_only: !!val }, EN ? '✓ saved' : '✓ gespeichert', true); return; }
    if (what === 'adv' || what === 'dir') { await go({ action: 'lora_room_set', [what === 'adv' ? 'advert_h' : 'direct_h']: Number(val) }, EN ? '✓ saved' : '✓ gespeichert', true); }
  }
  async function meshServerAction(el, what, val) {
    const key = el.dataset.key, n = el.querySelector('.sv-note');
    const body = { key, ...({ name: { cmd: 'name', name: el.querySelector('.sv-name').value.trim() }, 'pos-loc': { cmd: 'position', where: 'locator' },
      'pos-none': { cmd: 'position', where: 'none' }, owner: { cmd: 'owner_info', text: el.querySelector('.sv-owner').value },
      pw: { cmd: 'guest_password', password: (el.querySelector('.sv-pw') || {}).value || '' }, ro: { cmd: 'read_only', on: !!val },
      advert: { cmd: 'advert' }, acl: { cmd: 'acl' }, reboot: { cmd: 'reboot' }, clear_stats: { cmd: 'clear_stats' },
      set: { cmd: 'set', key_name: (val || {}).key, value: (val || {}).value }, profile: { cmd: 'radio_profile', profile: val }, scope: { cmd: 'scope', name: val || '' },
      'pos-set': { cmd: 'position', where: 'map', lat: (el._pick || {}).lat, lon: (el._pick || {}).lng, precision: (el.querySelector('.sv-prec') || {}).value },
      post: { cmd: 'post', text: ((el.querySelector('.sv-post') || {}).value || '').trim() } }[what]) };
    if (what === 'pos-map') { svMapOpen(el); return; }
    if (what === 'del-sel' || what === 'del-all') {        // schwarzes Brett: aus der Liste des Pi löschen (1.8.130)
      const nm = ((lastMeshServers || []).find(s => (s.key || s.port) === el.dataset.key) || {}).name || '';
      const cnt = what === 'del-sel' ? el._sel.size : el.querySelectorAll('.sv-board [data-pid]').length;
      if (!confirm(EN ? `Delete ${what === 'del-all' ? 'all ' : ''}${cnt} posts from the Pi's list? On the room server and with the members they stay.`
        : `${what === 'del-all' ? 'Alle ' : ''}${cnt} Beiträge aus der Liste des Pi löschen? Auf dem Room-Server und bei den Mitgliedern bleiben sie.`)) return;
      try {
        const r = await post('/api/mesh/board/delete', what === 'del-sel' ? { ids: [...el._sel] } : { board: nm });
        el._sel.clear(); note(n, EN ? `✓ ${r.deleted} deleted` : `✓ ${r.deleted} gelöscht`);
      } catch (e) { note(n, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
      loadMesh(); return;
    }
    if (what === 'pos-cancel') { el.querySelector('.sv-mapbox').hidden = true; return; }
    if (what === 'profile') {
      const lbl = el.querySelector('.sv-prof').selectedOptions[0].textContent;
      if (!confirm(EN ? `Switch the radio to ${lbl}? The node restarts. If the other nodes of your mesh use a different profile, it hears nobody afterwards – Hesperos checks this for 10 minutes.`
        : `Funk auf ${lbl} umstellen? Der Node startet neu. Haben die anderen Nodes deines Netzes ein anderes Profil, hört er danach niemanden mehr – Hesperos prüft das 10 Minuten lang.`)) { loadMesh(); return; }
    }
    if (what === 'reboot' && !confirm(EN ? 'Restart the server now? It is back in a few seconds.' : 'Server jetzt neu starten? Er ist in ein paar Sekunden wieder da.')) return;
    if (what === 'pw' && !body.password && !confirm(EN ? 'Remove the guest password? Then everyone can log in and write.' : 'Gast-Passwort entfernen? Dann kann sich jeder anmelden und schreiben.')) return;
    note(n, EN ? 'sending to the server …' : 'an den Server …');
    try {
      const r = await post('/api/mesh/server', body);
      if (what === 'acl') {
        el.querySelector('.sv-acl').innerHTML = `<table class="table mesh-nodes"><thead><tr><th>${EN ? 'Node' : 'Node'}</th><th>${EN ? 'Rights' : 'Rechte'}</th></tr></thead><tbody>`
          + (r.acl.map(a => `<tr><td><b class="no-i18n">${esc(a.me ? (EN ? 'this Pi (companion)' : 'dieser Pi (Companion)') : a.name || a.key)}</b></td><td>${esc(a.perm)}</td></tr>`).join('')
             || `<tr><td colspan="2" class="muted">${EN ? 'nobody' : 'niemand'}</td></tr>`) + '</tbody></table>';
        n.textContent = '';
      } else {
        note(n, '✓ ' + (what === 'post' ? (EN ? 'posted – appears with the members in a few seconds' : 'gepostet – erscheint bei den Mitgliedern in ein paar Sekunden') : what === 'reboot' ? (EN ? 'restarting' : 'startet neu')
          : what === 'profile' ? (EN ? 'saved – the node restarts, checking reception for 10 minutes' : 'gespeichert – der Node startet neu, Empfang wird 10 Minuten lang geprüft') : (EN ? 'done' : 'erledigt')));
        if (what === 'pos-set') el.querySelector('.sv-mapbox').hidden = true;
        if (what === 'post') el.querySelector('.sv-post').value = '';
        if (what === 'pw') el.querySelector('.sv-pw').value = '';
      }
    } catch (e) { note(n, (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
    loadMesh();
  }
  // ---------- Parks & Gipfel (POTA/SOTA, 1.8.102) ----------
  async function loadXota() {
    let d; try { d = await api('/api/xota'); } catch (e) { return; }
    const s = d.status || {}, c = (settings || {}).xota || s;
    if (!document.activeElement.closest?.('#panel-xota')) {
      $('xoOn').checked = !!c.enabled; $('xoPota').checked = c.pota !== false; $('xoSota').checked = c.sota !== false;
      $('xoNotify').checked = ((settings || {}).watchlist || []).some(r => r.type === 'event' && r.value === 'xota_heard' && r.enabled !== false);
    }
    $('xoSrc').hidden = !c.enabled;
    $('mapXotaChip').hidden = !(c.enabled || (d.refs || []).length);
    const cnt = s.counts || {}, err = s.errors || {};
    $('xoSum').textContent = c.enabled ? `· ${s.active || 0} ${EN ? 'active' : 'aktiv'}` : (EN ? '· off' : '· aus');
    $('xoState').innerHTML = !c.enabled ? '' : (s.fetched ? (EN ? 'Last fetched ' : 'Zuletzt geholt ') + fmtRel(s.fetched) : (EN ? 'Not fetched yet.' : 'Noch nicht geholt.'))
      + Object.entries(cnt).map(([k, v]) => ` · ${k} ${v}`).join('')
      + Object.entries(err).map(([k, v]) => ` <span class="warn-text">${esc(k)}: ${esc(I18N.t(v))}</span>`).join('');
  }
  async function xoSave() {
    try { const d = await post('/api/xota', { enabled: $('xoOn').checked, pota: $('xoPota').checked, sota: $('xoSota').checked });
          settings.xota = { enabled: d.xota.enabled, pota: d.xota.pota, sota: d.xota.sota };
          note($('xoNote'), d.xota.enabled ? (EN ? '✓ saved – fetching starts in a few seconds' : '✓ gespeichert – das Holen beginnt in ein paar Sekunden') : (EN ? '✓ switched off' : '✓ ausgeschaltet'));
          setTimeout(loadXota, 8000); loadXota(); }
    catch (e) { note($('xoNote'), 'Fehler: ' + e.message, true); }
  }
  ['xoOn', 'xoPota', 'xoSota'].forEach(id => $(id).addEventListener('change', xoSave));
  setTimeout(loadXota, 3000);                                   // Karten-Chip „Parks & Gipfel“ ein-/ausblenden
  $('xoNotify').addEventListener('change', async e => {        // Häkchen = Regel „Ereignis: POTA/SOTA-Aktivierung gehört“
    const on = e.target.checked, rest = (settings.watchlist || []).filter(r => !(r.type === 'event' && r.value === 'xota_heard'));
    const own = (settings.watchlist || []).filter(r => r.type === 'event' && r.value === 'xota_heard');
    const list = on ? rest.concat(own.length ? own.map(r => ({ ...r, enabled: true, mail: true })) : [{ type: 'event', value: 'xota_heard', label: EN ? 'POTA/SOTA activation' : 'POTA/SOTA-Aktivierung', quiet_min: 30, mail: true, enabled: true }])
      : rest.concat(own.map(r => ({ ...r, enabled: false })));
    try { const d = await post('/api/settings', { watchlist: list }); settings.watchlist = d.settings.watchlist; renderWatch();
      note($('xoNote'), on ? (EN ? '✓ activations heard are reported (watchlist, 30 min quiet time)' : '✓ gehörte Aktivierungen werden gemeldet (Beobachtungsliste, 30 min Ruhezeit)') : (EN ? '✓ no longer reported' : '✓ wird nicht mehr gemeldet')); }
    catch (err) { note($('xoNote'), 'Fehler: ' + err.message, true); }
  });
  // ---------------- SSTV senden mit dem Funkgerät (1.8.226): einrichten, Bild, CAT prüfen, senden, STOPP
  let trxInfo = null, trxTimer = null;
  let trxLvlMoved = false;                                  // Regler während des Pegeltests verstellt (1.8.232)
  const trxOpt = (sel, items, cur) => { $(sel).innerHTML = items.map(x => `<option value="${esc(String(x.id))}">${esc(x.name)}</option>`).join(''); if (cur != null) $(sel).value = String(cur); };
  function trxRender(d) {
    trxInfo = d; const c = d.config, tx = d.tx || {};
    if (!document.activeElement || !document.activeElement.closest || !document.activeElement.closest('#trxSetup, #trxDevBox')) {
      $('trxOn').checked = !!c.enabled; $('trxTx').checked = c.tx !== false && !!(c.tx || c.enabled); $('trxBcn').checked = c.beacons !== false;
      trxOpt('trxModel', d.models.map(m => ({ id: m.id, name: (m.id === 1 ? I18N.t(m.name) : m.name) + (m.tested ? '' : (EN ? ' (not tried)' : ' (nicht erprobt)')) })), c.model);
      trxOpt('trxPort', [{ id: '', name: EN ? '– choose –' : '– wählen –' }, ...d.ports.concat(c.port && !d.ports.some(p => p.id === c.port) ? [{ id: c.port, name: c.port + (EN ? ' (not plugged in)' : ' (nicht gesteckt)') }] : [])], c.port);
      trxOpt('trxBaud', d.bauds.map(b => ({ id: b, name: b + ' Bd' })), c.baud);
      trxOpt('trxAudio', [{ id: '', name: EN ? '– choose –' : '– wählen –' }, ...d.audio], c.audio);
      $('trxMaxW').value = c.max_w; $('trxTxMode').value = c.tx_mode;
      $('trxRx').checked = !!c.rx; $('trxName').value = c.name || ''; $('trxQth').value = c.qth || ''; $('trxLoc').value = c.loc || '';
      $('trxBands').innerHTML = d.bands.map(b => `<label class="check"><input type="checkbox" data-trxb="${b}"${c.bands.includes(b) ? ' checked' : ''}> <span>${b}</span></label>`).join('');
    }
    trxDevRender(d);
    // Pegel (1.8.230): Sendepegel in dB (im Programm gerechnet), Empfangspegel über den Aufnahme-Regler der Soundkarte
    const mx = d.mixer || {};
    if (document.activeElement !== $('trxTxDb')) { $('trxTxDb').min = d.tx_db_min != null ? d.tx_db_min : -50; $('trxTxDb').value = c.tx_db; }
    $('trxTxDbV').textContent = `${String($('trxTxDb').value).replace('-', '−')} dB`;
    $('trxRxBox').hidden = !mx.capture;
    if (mx.capture && document.activeElement !== $('trxRxPct')) $('trxRxPct').value = c.rx_pct != null ? c.rx_pct : (mx.capture_pct != null ? mx.capture_pct : 50);
    $('trxRxPctV').textContent = mx.capture ? `${$('trxRxPct').value} %` : '';
    const pk = d.rx_peak_db;
    $('trxPeak').textContent = pk != null
      ? (EN ? `Input now: ${String(pk).replace('-', '−')} dBFS` : `Eingang jetzt: ${String(pk).replace('-', '−').replace('.', DS)} dBFS`) + (pk > -3 ? (EN ? ' – too loud, turn the receive level down' : ' – zu laut, Empfangspegel senken') : pk < -40 ? (EN ? ' – very quiet' : ' – sehr leise') : '')
      : c.enabled && c.audio ? (mx.capture ? (EN ? 'The input level shows here while Live listens through the radio.' : 'Der Eingangspegel steht hier, solange Live über das Funkgerät hört.')
        : (EN ? 'This sound card has no receive control that Hesperos can set – the receive level stays as it is.' : 'Diese Soundkarte hat keinen Aufnahme-Regler, den Hesperos setzen kann – der Empfangspegel bleibt, wie er ist.')) : '';
    $('trxPeak').classList.toggle('warn-text', pk != null && pk > -3);
    if (document.activeElement !== $('trxMode')) trxOpt('trxMode', d.sstv_modes.map(m => ({ id: m.id, name: `${m.name} (${m.secs} s)` })), c.sstv_mode);
    if (document.activeElement !== $('trxCMode')) trxOpt('trxCMode', d.sstv_modes.map(m => ({ id: m.id, name: `${m.name} (${m.secs} s)` })), $('trxCMode').value || c.sstv_mode);
    if (d.card && !$('trxCImg').src) { $('trxCImg').src = '/api/trx/card.png?v=' + Date.now(); $('trxCImg').hidden = false; $('trxCNoImg').hidden = true; }
    if (typeof trxBgShow === 'function') trxBgShow();
    const miss = [!d.password && (EN ? 'set a dashboard password' : 'Dashboard-Passwort setzen'), !d.call && (EN ? 'enter your callsign (Settings → Station)' : 'Rufzeichen eintragen (Einstellungen → Station)'),
      !c.enabled && (EN ? 'set up the radio (System → Devices)' : 'Funkgerät einrichten (System → Geräte)'), c.enabled && c.tx === false && (EN ? 'tick “Allow transmitting” below' : 'unten „Senden erlauben“ anhaken'), !c.bands.length && (EN ? 'tick your transmit bands' : 'Sendebänder ankreuzen')].filter(Boolean);
    $('trxReady').hidden = !miss.length; $('trxReady').textContent = miss.length ? (EN ? 'Before sending: ' : 'Vor dem Senden: ') + miss.join(' · ') : '';
    $('trxImg').hidden = !d.image; $('trxNoImg').hidden = !!d.image;
    if (d.image && !$('trxImg').src) $('trxImg').src = '/api/trx/image.png?v=' + Date.now();
    const on = !!tx.active;
    $('trxBox').classList.toggle('sending', on);
    $('trxSend').hidden = on; $('trxStop').hidden = !on; $('trxProg').hidden = !on; $('trxCSend').hidden = on;
    // Pegeltest (1.8.232): Knopf ↔ Stoppen, Restzeit, Hinweis auf die ALC; neuer Reglerwert gilt beim nächsten Test
    const testing = on && tx.image === 'test';
    $('trxTest').hidden = on; $('trxTestStop').hidden = !on;
    $('trxTestState').textContent = testing
      ? (EN ? `Test tone running – ${Math.max(0, Math.ceil((tx.secs || 0) - (Date.now() / 1000 - tx.start)))} s left: watch the ALC on the radio now` : `Testton läuft – noch ${Math.max(0, Math.ceil((tx.secs || 0) - (Date.now() / 1000 - tx.start)))} s: jetzt auf die ALC am Funkgerät schauen`)
        + (trxLvlMoved ? (EN ? ' · the new level applies to the next test' : ' · der neue Pegel gilt beim nächsten Test') : '')
      : on ? (EN ? 'transmitting …' : 'sendet …')
      : (EN ? 'Tone at the set transmit level – watch the ALC meanwhile; the slider applies to the next test.' : 'Ton im eingestellten Sendepegel – dabei auf die ALC schauen; der Regler gilt ab dem nächsten Test.');
    $('trxTestState').classList.toggle('warn-text', testing);
    $('trxSum').textContent = on ? (EN ? `· TRANSMITTING ${I18N.t(tx.name || '')} on ${(tx.freq_hz / 1e6).toFixed(4)} MHz` : `· SENDET ${tx.name || ''} auf ${(tx.freq_hz / 1e6).toFixed(4).replace('.', DS)} MHz`)
      : c.enabled ? (EN ? '· set up' : '· eingerichtet') : '';
    if (on) { const p = Math.min(100, (Date.now() / 1000 - tx.start) / (tx.secs || 1) * 100); $('trxBar').style.width = p.toFixed(0) + '%'; }
    else if (tx.done && tx.end && tx.image === 'test' && Date.now() / 1000 - tx.end < 20 && !$('trxTestNote').dataset.shown) {
      $('trxTestNote').dataset.shown = '1';
      note($('trxTestNote'), tx.ok ? (EN ? '✓ test finished – ALC barely moving? Then it fits; otherwise move the slider and test again.' : '✓ Test zu Ende – ALC kaum bewegt? Dann passt es; sonst Regler verstellen und noch einmal testen.')
        : (EN ? 'Ended: ' : 'Beendet: ') + I18N.t(tx.why || ''), !tx.ok);
    }
    else if (tx.done && tx.end && tx.image !== 'test' && Date.now() / 1000 - tx.end < 20 && !$('trxNote').dataset.shown) {
      $('trxNote').dataset.shown = '1';
      note($('trxNote'), tx.ok ? (EN ? '✓ sent' : '✓ gesendet') : (EN ? 'Ended: ' : 'Beendet: ') + I18N.t(tx.why || ''), !tx.ok);
    }
    clearTimeout(trxTimer);
    if (on || panelOpen('panel-sstvtrx') || panelOpen('panel-trxdev'))
      trxTimer = setTimeout(trxLoad, on ? 1000 : (pk != null && ($('trxSetup').open || panelOpen('panel-trxdev')) ? 2000 : 15000));
  }
  async function trxLoad() { try { trxRender(await api('/api/trx')); } catch (e) { } }
  // Karte „Funkgerät“ unter System → Geräte (1.8.275): Zustand, Hinweise, Vorschlag für die Soundkarte
  function trxDevRender(d) {
    const c = d.config, m = (d.models || []).find(x => x.id === c.model);
    const name = m ? (m.id === 1 ? I18N.t(m.name) : m.name) : String(c.model);
    const state = !c.enabled ? (EN ? 'not set up' : 'nicht eingerichtet') : d.conn ? I18N.t(d.conn) : (EN ? 'connected' : 'angeschlossen');
    const bad = !c.enabled || !!d.conn;
    $('trxConn').innerHTML = `<b class="no-i18n">${esc(name)}</b> · <span class="${bad ? 'warn-text' : 'ok-text'}">${esc(state)}</span>`;
    $('trxDevState').textContent = (EN ? 'Radio: ' : 'Funkgerät: ') + name + ' · ' + state + (EN ? ' – connection, sound card and receive level under System → Devices.' : ' – Anschluss, Soundkarte und Empfangspegel unter System → Geräte.');
    $('trxModelNote').hidden = !m || m.tested;
    $('trxModelNote').textContent = EN ? 'Tried with Hesperos: Yaesu FT-450/FT-450D. Other radios go through Hamlib – tuning and receiving should work; try transmitting into a dummy load first.'
      : 'Mit Hesperos erprobt: Yaesu FT-450/FT-450D. Andere Funkgeräte gehen über Hamlib – Abstimmen und Empfang sollten laufen; Senden zuerst in die Dummy Load ausprobieren.';
    const sg = d.audio_suggest;
    $('trxAudioSug').hidden = !sg;
    if (sg) { $('trxAudioSugTxt').textContent = EN ? `Suggestion: ${sg.name} – it is in the same USB cable as the CAT port.` : `Vorschlag: ${sg.name} – steckt im selben USB-Kabel wie der CAT-Anschluss.`; $('trxAudioSugUse').dataset.id = sg.id; }
    $('trxBaudFind').disabled = c.model === 1 || !c.port;
    $('trxDevCheck').disabled = c.model !== 1 && !c.port;
    cardStatus('panel-trxdev', state, bad && c.enabled);
  }
  const trxMhz = f => (f / 1e6).toFixed(4).replace('.', DS);
  $('trxDevCheck').addEventListener('click', async () => {
    $('trxDevRig').textContent = EN ? 'asking the radio and listening to the sound card …' : 'frage das Funkgerät und höre an der Soundkarte …';
    try {
      const r = await post('/api/trx/check', { level: true }), g = r.rig || {}, lv = r.level;
      const cat = g.error ? (EN ? 'CAT: ' : 'CAT: ') + I18N.t(g.error) : `CAT ✓ ${trxMhz(g.freq_hz)} MHz · ${g.mode}${g.power_w != null ? ` · ${g.power_w} W` : ''}`;
      const db = v => String(v).replace('-', '−').replace('.', DS);
      const snd = !lv ? (EN ? 'no sound card chosen' : 'keine Soundkarte gewählt') : lv.error ? (EN ? 'sound card: ' : 'Soundkarte: ') + I18N.t(lv.error)
        : (EN ? `sound card ✓ peak ${db(lv.peak_db)} dBFS, mean ${db(lv.rms_db)} dBFS` : `Soundkarte ✓ Spitze ${db(lv.peak_db)} dBFS, Mittel ${db(lv.rms_db)} dBFS`)
          + (lv.peak_db > -3 ? (EN ? ' – too loud, turn the receive level down' : ' – zu laut, Empfangspegel senken') : lv.rms_db < -70 ? (EN ? ' – almost nothing arrives (cable, DATA port, receive level?)' : ' – kommt kaum etwas an (Kabel, DATA-Buchse, Empfangspegel?)') : '');
      $('trxDevRig').textContent = cat + ' · ' + snd;
      $('trxDevRig').classList.toggle('warn-text', !!(g.error || (lv && lv.error)));
    } catch (err) { $('trxDevRig').textContent = 'Fehler: ' + I18N.t(err.message); $('trxDevRig').classList.add('warn-text'); }
  });
  $('trxBaudFind').addEventListener('click', async () => {
    $('trxDevRig').textContent = EN ? 'trying the speeds one after the other …' : 'probiere die Geschwindigkeiten nacheinander …';
    try { const d = await post('/api/trx/baud', {}); trxRender(d);
      $('trxDevRig').textContent = EN ? `✓ found: ${d.found} Bd (the radio reports ${trxMhz(d.freq_hz)} MHz)` : `✓ gefunden: ${d.found} Bd (das Funkgerät meldet ${trxMhz(d.freq_hz)} MHz)`;
      $('trxDevRig').classList.remove('warn-text'); }
    catch (err) { $('trxDevRig').textContent = 'Fehler: ' + I18N.t(err.message); $('trxDevRig').classList.add('warn-text'); }
  });
  $('trxAudioSugUse').addEventListener('click', async () => {
    try { trxRender(await post('/api/trx', { audio: $('trxAudioSugUse').dataset.id })); note($('trxDevNote'), EN ? '✓ sound card taken over' : '✓ Soundkarte übernommen'); }
    catch (err) { note($('trxDevNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  $('trxDevGo').addEventListener('click', () => { showView('system', 'geraete'); setTimeout(() => scrollToPanel($('panel-trxdev')), 100); });
  $('trxBox').addEventListener('toggle', () => { if ($('trxBox').open) trxLoad(); });
  $('trxTxDb').addEventListener('input', () => { $('trxTxDbV').textContent = `${String($('trxTxDb').value).replace('-', '−')} dB`;
    if (trxInfo && trxInfo.tx && trxInfo.tx.active && trxInfo.tx.image === 'test') trxLvlMoved = true; });
  // Pegeltest (1.8.232): einmal je Seitenaufruf bestätigen, dann direkt – der Pi prüft jedes Mal alles wie beim Senden
  let trxTestOk = false;
  $('trxTest').addEventListener('click', async () => {
    const c = trxInfo && trxInfo.config;
    if (!trxTestOk && !confirm(EN ? `Level test: 10 s tone (1900 Hz) at at most ${c ? c.max_w : '?'} W on the frequency set on the radio, at the end your callsign as FSK ID. Best into the dummy load – watch the ALC on the radio meanwhile. Start?`
      : `Pegeltest: 10 s Ton (1900 Hz) mit höchstens ${c ? c.max_w : '?'} W auf der Frequenz, die am Funkgerät eingestellt ist, am Ende dein Rufzeichen als FSK-ID. Am besten in die Dummy Load – dabei auf die ALC am Funkgerät schauen. Los?`)) return;
    trxTestOk = true; trxLvlMoved = false; delete $('trxTestNote').dataset.shown;
    try { await post('/api/trx/test', {}); trxLoad(); }
    catch (err) { note($('trxTestNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  $('trxTestStop').addEventListener('click', async () => { try { await post('/api/trx/stop', {}); note($('trxTestNote'), EN ? 'stopped – PTT released' : 'gestoppt – Sendetaste los'); trxLoad(); } catch (e) { } });
  $('trxRxPct').addEventListener('input', () => { $('trxRxPctV').textContent = `${$('trxRxPct').value} %`; });
  $('trxSetup').addEventListener('toggle', () => { if ($('trxSetup').open) trxLoad(); });
  async function trxChange(e, noteEl) {
    const t = e.target; let body;
    if (t.id === 'trxOn') body = { enabled: t.checked };
    else if (t.id === 'trxTx') body = { tx: t.checked };
    else if (t.id === 'trxBcn') body = { beacons: t.checked };
    else if (t.id === 'trxModel') body = { model: Number(t.value) };
    else if (t.id === 'trxPort') body = { port: t.value };
    else if (t.id === 'trxBaud') body = { baud: Number(t.value) };
    else if (t.id === 'trxAudio') body = { audio: t.value };
    else if (t.id === 'trxMaxW') body = { max_w: Number(t.value) };
    else if (t.id === 'trxTxMode') body = { tx_mode: t.value };
    else if (t.id === 'trxRx') body = { rx: t.checked };
    else if (t.id === 'trxName') body = { name: t.value };
    else if (t.id === 'trxQth') body = { qth: t.value };
    else if (t.id === 'trxLoc') body = { loc: t.value };
    else if (t.id === 'trxTxDb') body = { tx_db: Number(t.value) };
    else if (t.id === 'trxRxPct') body = { rx_pct: Number(t.value) };
    else if (t.dataset.trxb) body = { bands: [...document.querySelectorAll('[data-trxb]')].filter(x => x.checked).map(x => x.dataset.trxb) };
    else return;
    try { trxRender(await post('/api/trx', body)); note(noteEl, EN ? '✓ saved' : '✓ gespeichert'); }
    catch (err) { note(noteEl, 'Fehler: ' + I18N.t(err.message), true); trxLoad(); }
  }
  $('trxSetup').addEventListener('change', e => trxChange(e, $('trxNote')));
  $('trxDevBox').addEventListener('change', e => trxChange(e, $('trxDevNote')));
  $('trxMode').addEventListener('change', async () => { try { await post('/api/trx', { sstv_mode: $('trxMode').value }); } catch (e) { } });
  $('trxFile').addEventListener('change', () => {
    const f = $('trxFile').files[0]; if (!f) return;
    if (f.size > 5 * 1024 * 1024) { note($('trxNote'), EN ? 'Image too large (at most 5 MB)' : 'Bild zu groß (höchstens 5 MB)', true); return; }
    const rd = new FileReader();
    rd.onload = async () => {
      try { await post('/api/trx/image', { data: rd.result }); $('trxImg').src = '/api/trx/image.png?v=' + Date.now(); $('trxImg').hidden = false; $('trxNoImg').hidden = true; note($('trxNote'), EN ? '✓ image saved' : '✓ Bild gespeichert'); }
      catch (err) { note($('trxNote'), 'Fehler: ' + I18N.t(err.message), true); }
    };
    rd.readAsDataURL(f);
  });
  $('trxCheck').addEventListener('click', async () => {
    $('trxRig').textContent = EN ? 'asking the radio …' : 'frage das Funkgerät …';
    try { const r = (await post('/api/trx/check', {})).rig;
      $('trxRig').textContent = `${(r.freq_hz / 1e6).toFixed(4).replace('.', DS)} MHz · ${r.mode}${r.power_w != null ? ` · ${r.power_w} W` : ''}${r.band ? ` · ${r.band}` : (EN ? ' · outside the bands' : ' · außerhalb der Bänder')}`; }
    catch (err) { $('trxRig').textContent = 'Fehler: ' + I18N.t(err.message); }
  });
  $('trxSend').addEventListener('click', async () => {
    const c = trxInfo && trxInfo.config, m = $('trxMode').selectedOptions[0];
    if (!confirm(EN ? `Transmit now: ${m ? m.textContent : ''} at at most ${c ? c.max_w : '?'} W on the frequency set on the radio. Antenna or dummy load connected, and you are at the station?`
      : `Jetzt senden: ${m ? m.textContent : ''} mit höchstens ${c ? c.max_w : '?'} W auf der Frequenz, die am Funkgerät eingestellt ist. Antenne oder Dummy Load dran, und du bist an der Station?`)) return;
    delete $('trxNote').dataset.shown;
    try { await post('/api/trx/send', { mode: $('trxMode').value }); note($('trxNote'), EN ? 'transmitting …' : 'sendet …'); trxLoad(); }
    catch (err) { note($('trxNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  $('trxStop').addEventListener('click', async () => { try { await post('/api/trx/stop', {}); note($('trxNote'), EN ? 'stopped – PTT released' : 'gestoppt – Sendetaste los'); trxLoad(); } catch (e) { } });
  // Antwort- und 73-Karte (1.8.227): Rufzeichen aus der FSK-ID vorschlagen, bestätigen lassen, bauen, senden
  let trxTheir = '', trxBuilt = '';
  const trxCardKey = () => [$('trxCKind').value, $('trxCCall').value.trim().toUpperCase(), $('trxCRsv').value.trim(), trxTheir].join('|');
  const trxCardSync = () => { $('trxCSend').disabled = !trxBuilt || trxBuilt !== trxCardKey() || !$('trxCOk').checked; };
  function trxSstvId(name) {                        // „Martin 1“, „Robot 36“, „Scottie 1“, „PD120“ → Betriebsart zum Senden
    const k = String(name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
    return ({ martin1: 'martin1', robot36: 'robot36', scottie1: 'scottie1', pd120: 'pd120' })[k] || '';
  }
  async function trxReply(x) {                      // aus „Bilder aus Live“: alles für die Antwort eintragen
    showView('scan', 'sstv');                       // seit 1.8.253 eigene Karte unter Empfang → SSTV
    $('trxBox').open = true; $('trxCardBox').open = true;
    await trxLoad();                                // erst die Auswahl (Betriebsarten) füllen
    trxTheir = x.name; $('trxCTheir').src = '/files/' + encodeURIComponent(x.name); $('trxCTheirName').textContent = tfmt(x.t, { date: true });
    $('trxCTheirBox').hidden = false;
    $('trxCCall').value = x.fsk_call || ''; $('trxCOk').checked = false; $('trxCKind').value = 'reply';
    $('trxCFsk').textContent = x.fsk_call ? (EN ? `Callsign from the FSK-ID: ${x.fsk_call} – please check against the image` : `Rufzeichen aus der FSK-ID: ${x.fsk_call} – bitte mit dem Bild vergleichen`)
      : (EN ? 'No FSK-ID received – read the callsign from the image' : 'Keine FSK-ID empfangen – Rufzeichen vom Bild ablesen');
    const m = trxSstvId(x.image_mode); if (m) $('trxCMode').value = m;
    trxBuilt = ''; trxCardSync();
    $('trxCardBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  // eigener Hintergrund je Karte (1.8.230) – sonst das CQ-Bild
  let trxBgV = Date.now();
  function trxBgShow() {
    const k = $('trxCKind').value, has = !!(trxInfo && trxInfo.card_bg && trxInfo.card_bg[k]);
    const nm = k === '73' ? (EN ? '73 card' : '73-Karte') : (EN ? 'reply card' : 'Antwortkarte');
    $('trxBgTxt').textContent = has ? (EN ? `Background of the ${nm}: own picture` : `Hintergrund der ${nm}: eigenes Bild`) : (EN ? `Background of the ${nm}: your CQ image` : `Hintergrund der ${nm}: dein CQ-Bild`);
    $('trxBgDel').hidden = !has; $('trxBgImg').hidden = !has;
    if (has) $('trxBgImg').src = `/api/trx/bg.png?kind=${k}&v=${trxBgV}`;
  }
  $('trxCKind').addEventListener('change', trxBgShow);
  $('trxBgFile').addEventListener('change', () => {
    const f = $('trxBgFile').files[0], k = $('trxCKind').value; if (!f) return;
    if (f.size > 5 * 1024 * 1024) { note($('trxNote'), EN ? 'Image too large (at most 5 MB)' : 'Bild zu groß (höchstens 5 MB)', true); return; }
    const rd = new FileReader();
    rd.onload = async () => {
      try { await post('/api/trx/image', { which: k, data: rd.result }); trxBgV = Date.now(); if (trxInfo) trxInfo.card_bg = Object.assign({}, trxInfo.card_bg, { [k]: true });
        trxBgShow(); trxBuilt = ''; trxCardSync(); note($('trxNote'), EN ? '✓ background saved – build the card again' : '✓ Hintergrund gespeichert – Karte neu bauen'); }
      catch (err) { note($('trxNote'), 'Fehler: ' + I18N.t(err.message), true); }
      $('trxBgFile').value = '';
    };
    rd.readAsDataURL(f);
  });
  $('trxBgDel').addEventListener('click', async () => {
    const k = $('trxCKind').value;
    try { await post('/api/trx/image', { which: k, remove: true }); if (trxInfo) trxInfo.card_bg = Object.assign({}, trxInfo.card_bg, { [k]: false });
      trxBgShow(); trxBuilt = ''; trxCardSync(); note($('trxNote'), EN ? '✓ back to the CQ image – build the card again' : '✓ wieder das CQ-Bild – Karte neu bauen'); }
    catch (err) { note($('trxNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  ['trxCKind', 'trxCCall', 'trxCRsv', 'trxCOk'].forEach(id => $(id).addEventListener('input', trxCardSync));
  $('trxCOk').addEventListener('change', trxCardSync);
  $('trxCTheirX').addEventListener('click', () => { trxTheir = ''; $('trxCTheirBox').hidden = true; trxCardSync(); });
  $('trxCBuild').addEventListener('click', async () => {
    try {
      const r = await post('/api/trx/card', { kind: $('trxCKind').value, call: $('trxCCall').value, rsv: $('trxCRsv').value, their: trxTheir, confirmed: $('trxCOk').checked });
      $('trxCImg').src = '/api/trx/card.png?v=' + Date.now(); $('trxCImg').hidden = false; $('trxCNoImg').hidden = true;
      $('trxCCall').value = r.call; trxBuilt = trxCardKey(); trxCardSync();
      note($('trxNote'), EN ? '✓ card built – check the preview' : '✓ Karte gebaut – Vorschau ansehen');
    } catch (err) { note($('trxNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  $('trxCSend').addEventListener('click', async () => {
    const c = trxInfo && trxInfo.config, m = $('trxCMode').selectedOptions[0];
    if (!confirm(EN ? `Transmit the card to ${$('trxCCall').value}: ${m ? m.textContent : ''} at at most ${c ? c.max_w : '?'} W on the frequency set on the radio. Antenna or dummy load connected, and you are at the station?`
      : `Karte an ${$('trxCCall').value} senden: ${m ? m.textContent : ''} mit höchstens ${c ? c.max_w : '?'} W auf der Frequenz, die am Funkgerät eingestellt ist. Antenne oder Dummy Load dran, und du bist an der Station?`)) return;
    delete $('trxNote').dataset.shown;
    try { await post('/api/trx/send', { mode: $('trxCMode').value, image: 'card' }); note($('trxNote'), EN ? 'transmitting the card …' : 'sendet die Karte …'); trxLoad(); }
    catch (err) { note($('trxNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  // ---------------- SSTV-Frequenzpool (1.8.228): Liste, Lauerzeit, starten/beenden, Zustand
  let poolInfo = null, poolTimer = null, poolRowsKey = '';
  const poolMhz = f => (f / 1e6).toFixed(3).replace('.', DS);
  const poolMode = m => ({ usb: 'USB', lsb: 'LSB', nfm: 'FM', am: 'AM' })[m] || m;
  const poolMin = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
  const poolPics = n => EN ? `${n} ${n === 1 ? 'picture' : 'pictures'}` : `${n} ${n === 1 ? 'Bild' : 'Bilder'}`;
  function poolRows(c, hits, txOk) {
    $('poolList').innerHTML = c.entries.map((e, i) => `<div class="pool-row" data-pi="${i}">
      <label class="check" title="${EN ? 'search this frequency' : 'diese Frequenz absuchen'}"><input type="checkbox" data-pk="on"${e.on ? ' checked' : ''}></label>
      <input type="text" data-pk="f" class="pool-f no-i18n" value="${poolMhz(e.f)}" inputmode="decimal" aria-label="${EN ? 'frequency (MHz)' : 'Frequenz (MHz)'}"> <span class="muted">MHz</span>
      <select data-pk="mode" aria-label="${EN ? 'mode' : 'Betriebsart'}">${['usb', 'lsb', 'nfm', 'am'].map(m => `<option value="${m}"${m === e.mode ? ' selected' : ''}>${poolMode(m)}</option>`).join('')}</select>
      <span class="pool-win"><input type="time" data-pk="from" value="${esc(e.from || '')}" aria-label="${EN ? 'from (UTC)' : 'von (UTC)'}">–<input type="time" data-pk="to" value="${esc(e.to || '')}" aria-label="${EN ? 'to (UTC)' : 'bis (UTC)'}"> <span class="muted">UTC</span></span>
      ${hits[String(e.f)] ? `<span class="badge pool-hits" title="${EN ? 'pictures received at this hour (UTC)' : 'Bilder zu dieser Stunde (UTC) bisher'}">${hits[String(e.f)]}</span>` : ''}
      ${txOk && txOk[String(e.f)] === false ? `<span class="badge pool-rx" title="${EN ? 'outside your transmit bands – only listened to here, never transmitted' : 'außerhalb deiner Sendebänder – hier wird nur gehört, nie gesendet'}">${EN ? 'listen only' : 'nur hören'}</span>` : ''}
      <button type="button" class="btn btn-small" data-pk-del title="${EN ? 'remove' : 'entfernen'}">✕</button></div>`).join('')
      || `<div class="muted">${EN ? 'No frequencies yet – add one.' : 'Noch keine Frequenz – eine hinzufügen.'}</div>`;
  }
  function poolRender(d, force) {
    poolInfo = d; const c = d.config;
    const rk = JSON.stringify([c.entries, d.hour_hits || {}, d.tx_ok || null]);   // nur neu zeichnen, wenn sich etwas geändert hat
    if (force) { poolRowsKey = rk; redrawKeepFocus($('poolList'), 'data-pi', 'data-pk', () => poolRows(c, d.hour_hits || {}, d.tx_ok)); }   // nach dem Speichern immer (1.8.244)
    else if (rk !== poolRowsKey && !(document.activeElement && document.activeElement.closest && document.activeElement.closest('#poolList'))) { poolRowsKey = rk; poolRows(c, d.hour_hits || {}, d.tx_ok); }
    if (document.activeElement !== $('poolPark')) { $('poolPark').innerHTML = [2, 3, 5, 10, 15, 30].map(m => `<option value="${m}">${m} min</option>`).join(''); $('poolPark').value = c.park_min; }
    if (document.activeElement !== $('poolDwell')) { $('poolDwell').innerHTML = [6, 8, 10, 15].map(m => `<option value="${m}">${m} s</option>`).join(''); $('poolDwell').value = c.dwell_s; }
    $('poolEvents').checked = !!c.events; $('poolPush').checked = !!c.push; $('poolBgOn').checked = c.bg !== false;
    $('poolEv').textContent = (d.events || []).length ? (EN ? 'SSTV event running: ' : 'SSTV-Termin läuft: ') + [...new Set(d.events.map(e => e.event))].map(t => `${t} – ${d.events.filter(e => e.event === t).map(e => poolMhz(e.f)).join(' / ')} MHz`).join(' · ') : '';
    const on = !!d.active; let st, sum = '';
    if (!on) st = (EN ? `off · ${d.cands.length} frequencies due now` : `aus · ${d.cands.length} Frequenzen jetzt dran`) + (c.push && !d.push_on ? (EN ? ' · push not set up (Settings → Notifications)' : ' · Push nicht eingerichtet (Einstellungen → Benachrichtigungen)') : '');
    else if (d.paused) { st = (EN ? 'Pause: ' : 'Pause: ') + I18N.t(d.paused); sum = EN ? '· paused' : '· Pause'; }
    else if (d.state === 'park') {
      st = EN ? `listening on ${poolMhz(d.f)} MHz ${poolMode(d.mode)} for ${Math.round((Date.now() / 1000 - d.park_since) / 60)} min · ${poolPics(d.images_here)} here · moves on after ${poolMin(d.park_left_s)} without a picture`
        : `lauscht auf ${poolMhz(d.f)} MHz ${poolMode(d.mode)} seit ${Math.round((Date.now() / 1000 - d.park_since) / 60)} min · ${poolPics(d.images_here)} hier · weiter nach ${poolMin(d.park_left_s)} ohne Bild`;
      sum = (EN ? '· listening ' : '· lauscht ') + poolMhz(d.f);
    } else {
      st = d.note ? I18N.t(d.note) : (EN ? `searching · ${poolMhz(d.f)} MHz ${poolMode(d.mode)} · ${d.dwell_left_s} s` : `sucht · ${poolMhz(d.f)} MHz ${poolMode(d.mode)} · noch ${d.dwell_left_s} s`);
      sum = EN ? '· searching' : '· sucht';
    }
    if (on && d.event && d.state !== 'park') st += ` · ${EN ? 'event' : 'Termin'} „${d.event}“`;
    if (on && d.images) st += ` · ${poolPics(d.images)} ${EN ? 'in total' : 'insgesamt'}`;
    if (on && d.by && d.state === 'park') st += EN ? ` · found by ${devName(d.by)}` : ` · gefunden von ${devName(d.by)}`;
    if (on && d.device === 'trx' && !d.paused) st += EN ? ' · via the radio' : ' · über das Funkgerät';
    $('poolStatus').textContent = st; $('poolSum').textContent = sum;
    const bgName = dv => devName(dv);
    $('poolBg').textContent = !on ? '' : d.bg_paused ? (EN ? `Background search paused: ${I18N.t(d.bg_paused)}` : `Hintergrund-Suche pausiert: ${d.bg_paused}`)
      : (d.bg || []).map(b => b.state === 'park'
        ? (EN ? `${bgName(b.device)} listening on ${poolMhz(b.f)} MHz (${poolPics(b.images_here)}, moves on after ${poolMin(b.park_left_s)})` : `${bgName(b.device)} lauscht auf ${poolMhz(b.f)} MHz (${poolPics(b.images_here)}, weiter nach ${poolMin(b.park_left_s)})`)
        : (EN ? `${bgName(b.device)} searching ${poolMhz(b.f)} MHz` : `${bgName(b.device)} sucht ${poolMhz(b.f)} MHz`)).join(' · ').replace(/^(.)/, m => (EN ? 'Background: ' : 'Hintergrund: ') + m);
    $('poolBox').classList.toggle('pool-on', on);
    $('poolStart').hidden = on; $('poolStop').hidden = !on;
    clearTimeout(poolTimer);
    if (on || panelOpen('panel-sstvpool')) poolTimer = setTimeout(poolLoad, on ? 2000 : 15000);   // eigene Karte unter SSTV (1.8.253): nur offen fragen
  }
  async function poolLoad() { try { poolRender(await api('/api/live/pool')); } catch (e) { } }
  $('poolBox').addEventListener('toggle', () => { if ($('poolBox').open) poolLoad(); });
  const poolCollect = () => [...document.querySelectorAll('#poolList .pool-row')].map(r => {
    const g = k => r.querySelector(`[data-pk="${k}"]`);
    return { on: g('on').checked, f: g('f').value.trim(), mode: g('mode').value, from: g('from').value, to: g('to').value };
  });
  async function poolSave(body, msg) {
    try { poolRender(await post('/api/live/pool', body), true); note($('poolNote'), msg || (EN ? '✓ saved' : '✓ gespeichert')); }
    catch (err) { note($('poolNote'), 'Fehler: ' + I18N.t(err.message), true); poolLoad(); }
  }
  $('poolList').addEventListener('change', e => {
    const r = e.target.closest('.pool-row'); if (!r) return;
    if (e.target.dataset.pk === 'from' || e.target.dataset.pk === 'to') {        // Zeitfenster: erst speichern, wenn beide da oder beide leer
      const a = r.querySelector('[data-pk="from"]').value, b = r.querySelector('[data-pk="to"]').value;
      if (!a !== !b) return;
    }
    poolSave({ entries: poolCollect() });
  });
  $('poolList').addEventListener('click', e => {
    if (!e.target.closest('[data-pk-del]')) return;
    const r = e.target.closest('.pool-row'), all = poolCollect(); all.splice(Number(r.dataset.pi), 1);
    poolSave({ entries: all }, EN ? '✓ removed' : '✓ entfernt');
  });
  $('poolAdd').addEventListener('click', () => {
    const f = prompt(EN ? 'Frequency in MHz (e.g. 14.230) or kHz' : 'Frequenz in MHz (z. B. 14,230) oder kHz'); if (!f) return;
    poolSave({ entries: poolCollect().concat([{ f: f.trim(), on: true }]) }, EN ? '✓ added' : '✓ hinzugefügt');
  });
  $('poolPark').addEventListener('change', () => poolSave({ park_min: Number($('poolPark').value) }));
  $('poolDwell').addEventListener('change', () => poolSave({ dwell_s: Number($('poolDwell').value) }));
  $('poolEvents').addEventListener('change', () => poolSave({ events: $('poolEvents').checked }));
  $('poolPush').addEventListener('change', () => poolSave({ push: $('poolPush').checked }));
  $('poolBgOn').addEventListener('change', () => poolSave({ bg: $('poolBgOn').checked }));
  $('poolStart').addEventListener('click', async () => {
    liveEnsureCtx();
    try { const d = await post('/api/live/pool/start', {}); poolRender(d); if (d.live) liveSetUI(Object.assign({ active: true }, d.live)); note($('poolNote'), EN ? '✓ pool started' : '✓ Pool läuft'); }
    catch (err) { note($('poolNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  $('poolStop').addEventListener('click', async () => {
    try { poolRender(await post('/api/live/pool/stop', { stop_live: true })); liveSetUI({ active: false }); note($('poolNote'), EN ? 'pool ended – Live off' : 'Pool beendet – Live aus'); }
    catch (err) { note($('poolNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  // ---------------- SSTV-Automatikbetrieb (1.8.231): starten/stoppen, „Bin da“, Antwort bestätigen, Logbuch
  let autoInfo = null, autoTimer = null, autoTheir = '';
  const autoMs = s => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.round(Math.max(0, s) % 60)).padStart(2, '0')}`;
  const autoMode = id => ({ martin1: 'Martin 1', robot36: 'Robot 36', scottie1: 'Scottie 1', pd120: 'PD 120' })[id] || id || '';
  function autoText(d) {
    const call = d.call || '', mode = autoMode(d.state === 'cq' ? d.cq_mode : d.tx_mode);
    const tl = d.tx && d.tx.start ? Math.max(0, (d.tx.secs || 0) - (Date.now() / 1000 - d.tx.start)) : null;
    const rep = d.repeat ? (EN ? ` (repeat ${d.repeat} of ${d.config.repeats})` : ` (Wiederholung ${d.repeat} von ${d.config.repeats})`) : '';
    const T = {
      lbt: EN ? 'listening before the CQ (10 s)' : 'hört vor dem CQ hinein (10 s)',
      cq: (EN ? `transmitting CQ (${mode})` : `sendet CQ (${mode})`) + (tl != null ? (EN ? ` – ${autoMs(tl)} left` : ` – noch ${autoMs(tl)}`) : ''),
      listen: EN ? `waiting for a reply – ${d.left_s} s left` : `wartet auf eine Antwort – noch ${d.left_s} s`,
      rx: EN ? 'receiving a picture …' : 'empfängt ein Bild …',
      confirm: EN ? `Reply! Confirm the callsign – ${d.left_s} s left` : `Antwort! Rufzeichen bestätigen – noch ${d.left_s} s`,
      reply_tx: (EN ? `transmitting the reply card to ${call} (${mode})` : `sendet die Antwortkarte an ${call} (${mode})`) + rep,
      reply_wait: EN ? 'reply card waits for the scan to end' : 'Antwortkarte wartet auf das Ende des Scans',
      wait_card: (EN ? `waiting for the card from ${call} – ${autoMs(d.left_s)} left` : `wartet auf die Karte von ${call} – noch ${autoMs(d.left_s)}`) + rep,
      rx_card: EN ? `receiving the card from ${call} …` : `empfängt die Karte von ${call} …`,
      tx73: EN ? `transmitting 73 to ${call}` : `sendet 73 an ${call}`,
    };
    return (T[d.state] || d.state) + (d.note ? ' · ' + I18N.t(d.note) : '');
  }
  function autoRender(d) {
    autoInfo = d; const c = d.config, on = !!d.active;
    const sel = (id, arr, unit, cur) => { if (document.activeElement !== $(id)) { $(id).innerHTML = arr.map(v => `<option value="${v}">${v}${unit}</option>`).join(''); $(id).value = cur; } };
    sel('trxAutoGap', [15, 30, 45, 60, 90], ' s', c.cq_gap); sel('trxAutoWdSel', [5, 10, 15, 30], ' min', c.watchdog);
    sel('trxAutoConf', [60, 90, 120, 180], ' s', c.confirm_s); sel('trxAutoRep', [0, 1, 2, 3], '', c.repeats);
    $('trxAutoState').textContent = on ? `${(d.freq_hz / 1e6).toFixed(3).replace('.', DS)} MHz · ${autoText(d)}`
      : (EN ? 'off' : 'aus') + (d.last && d.last.why ? (EN ? ` · last ended: ${I18N.t(d.last.why)}` : ` · zuletzt beendet: ${d.last.why}`) : '');
    $('trxAutoWd').textContent = on ? (EN ? `Watchdog: ${autoMs(d.watchdog_left_s)} left – “I'm here” resets it · ${d.cqs} CQ · ${d.qsos_session} QSO`
      : `Watchdog: noch ${autoMs(d.watchdog_left_s)} – „Bin da“ setzt zurück · ${d.cqs} CQ · ${d.qsos_session} QSO`) : '';
    $('trxAutoWd').classList.toggle('warn-text', on && d.watchdog_left_s < 60);
    $('trxAutoSum').textContent = on ? (EN ? '· running' : '· läuft') + (d.state === 'confirm' ? (EN ? ' – confirm!' : ' – bestätigen!') : '') : '';
    $('trxAutoBox').classList.toggle('auto-on', on); $('trxAutoBox').classList.toggle('auto-ask', on && d.state === 'confirm');
    $('trxAutoStart').hidden = on; $('trxAutoStop').hidden = !on; $('trxAutoHere').hidden = !on;
    const ask = on && d.state === 'confirm';
    $('trxAutoConfirm').hidden = !ask;
    if (ask) {
      if (autoTheir !== d.their) {                             // neue Antwort: Bild, Vorschlag aus der FSK-ID, Fokus
        autoTheir = d.their; $('trxAutoImg').src = '/files/' + encodeURIComponent(d.their);
        $('trxAutoCall').value = d.fsk || ''; $('trxAutoRsv').value = d.rsv || '595';
        $('trxAutoBox').open = true; $('trxBox').open = true;
        setTimeout(() => { try { $('trxAutoCall').focus(); } catch (e) { } }, 50);
      } else if (d.fsk && !$('trxAutoCall').value && document.activeElement !== $('trxAutoCall')) $('trxAutoCall').value = d.fsk;
      $('trxAutoFsk').textContent = (d.fsk ? (EN ? `Callsign from the FSK-ID: ${d.fsk} – please check against the picture` : `Rufzeichen aus der FSK-ID: ${d.fsk} – bitte mit dem Bild vergleichen`)
        : (EN ? 'No FSK-ID – read the callsign from the picture' : 'Keine FSK-ID – Rufzeichen vom Bild ablesen')) + ` · ${d.their_mode || ''}`;
    } else autoTheir = '';
    const q = d.qsos || [];
    $('trxAutoQsos').innerHTML = q.length ? `<div class="table-wrap"><table class="table auto-qsos"><thead><tr><th>UTC</th><th>${EN ? 'Callsign' : 'Rufzeichen'}</th><th>Band</th><th>${EN ? 'Mode' : 'Betriebsart'}</th><th>RSV</th></tr></thead><tbody>`
      + q.slice(0, 10).map(x => `<tr><td class="no-i18n">${esc(new Date(x.t_on * 1000).toISOString().slice(5, 16).replace('T', ' '))}</td><td class="no-i18n"><b>${esc(x.call)}</b>${x.fsk && x.fsk !== x.call ? ` <small class="muted">FSK ${esc(x.fsk)}</small>` : ''}</td><td>${esc(x.band || '')}</td><td>${esc(x.mode || '')}</td><td>${esc(x.rsv || '')}</td></tr>`).join('')
      + `</tbody></table></div>` : '';
    if (d.adif) $('trxAutoQsos').insertAdjacentHTML('beforeend', `<a class="btn btn-small" href="/api/trx/qso.adi" download>⬇ ${EN ? 'Logbook (ADIF)' : 'Logbuch (ADIF)'}</a>`);
    clearTimeout(autoTimer);
    if (on || $('trxAutoBox').open) autoTimer = setTimeout(autoLoad, on ? 1000 : 15000);
  }
  async function autoLoad() { try { autoRender(await api('/api/trx/auto')); } catch (e) { } }
  $('trxAutoBox').addEventListener('toggle', () => { if ($('trxAutoBox').open) autoLoad(); });
  $('trxBox').addEventListener('toggle', () => { if ($('trxBox').open) autoLoad(); });
  const autoPost = async (path, body, okMsg) => {
    try { autoRender(await post(path, body || {})); if (okMsg) note($('trxAutoNote'), okMsg); }
    catch (err) { note($('trxAutoNote'), 'Fehler: ' + I18N.t(err.message), true); autoLoad(); }
  };
  $('trxAutoStart').addEventListener('click', () => {
    const c = trxInfo && trxInfo.config;
    if (!confirm(EN ? `Start the attended automatic mode: CQ with your CQ image at at most ${c ? c.max_w : '?'} W on the frequency set on the radio, replies only after your confirmation. Antenna connected, and you stay at the station?`
      : `Begleiteten Automatikbetrieb starten: CQ mit deinem CQ-Bild und höchstens ${c ? c.max_w : '?'} W auf der Frequenz, die am Funkgerät eingestellt ist, Antworten nur nach deiner Bestätigung. Antenne dran, und du bleibst an der Station?`)) return;
    autoPost('/api/trx/auto/start', {}, EN ? '✓ automatic mode running' : '✓ Automatik läuft');
  });
  $('trxAutoStop').addEventListener('click', () => autoPost('/api/trx/auto/stop', {}, EN ? 'automatic mode stopped' : 'Automatik gestoppt'));
  $('trxAutoHere').addEventListener('click', () => autoPost('/api/trx/auto/here', {}, EN ? '✓ watchdog reset' : '✓ Watchdog zurückgesetzt'));
  $('trxAutoOk').addEventListener('click', () => autoPost('/api/trx/auto/confirm', { call: $('trxAutoCall').value, rsv: $('trxAutoRsv').value }, EN ? '✓ confirmed – reply card goes out' : '✓ bestätigt – Antwortkarte geht raus'));
  $('trxAutoCall').addEventListener('keydown', e => { if (e.key === 'Enter') $('trxAutoOk').click(); });
  $('trxAutoIgnore').addEventListener('click', () => autoPost('/api/trx/auto/confirm', { ignore: true }, EN ? 'ignored – back to CQ' : 'ignoriert – weiter mit CQ'));
  [['trxAutoGap', 'cq_gap'], ['trxAutoWdSel', 'watchdog'], ['trxAutoConf', 'confirm_s'], ['trxAutoRep', 'repeats']].forEach(([id, k]) =>
    $(id).addEventListener('change', () => autoPost('/api/trx/auto', { [k]: Number($(id).value) }, EN ? '✓ saved' : '✓ gespeichert')));
  // ---------- Antwortbot (1.8.100): Einstellungen speichern sich sofort ----------
  // 1.8.197: Der Kasten zeigt immer die gespeicherten Werte – auch ohne Companion (vorher blieb er dann leer, und
  // ein Klick speicherte das leere Formular über die echten Einstellungen). Gespeichert wird erst, wenn er gefüllt
  // ist, und nur das geänderte Feld.
  let meshBotReady = false;
  // 1.8.200: auf „Direktnachrichten und gewählte Kanäle“ umgestellt, aber noch kein Kanal angekreuzt – bis dahin
  // nichts gespeichert; die Auswahl bleibt trotzdem stehen (vorher sprang sie beim nächsten Auffrischen zurück)
  let meshBotPending = null;
  function renderMeshBot(st) {
    const c = settings && settings.mesh_bot;
    if (!c) return;                                    // Einstellungen noch nicht da: nichts zeigen, nichts speichern
    const linked = !!(st && st.state === 'connected');
    $('meshBotNoNode').hidden = linked || !st;
    if (document.activeElement && document.activeElement.closest && document.activeElement.closest('#meshBotBox') && meshBotReady) return;
    $('meshBotOn').checked = !!c.enabled; $('meshBotBare').checked = !!c.bare; $('meshBotCap').value = String(c.cap || 20); $('meshBotWhere').value = meshBotPending || c.where || 'dm'; $('meshBotLang').value = c.lang || 'auto';
    // Kanäle des Nodes zum Ankreuzen (1.8.112: mehrere), Public nie; die gespeicherten bleiben auch ohne Node stehen
    const isPub = n => String(n || '').replace(/^#/, '').trim().toLowerCase() === 'public';
    const chans = Object.values((linked && st.channels) || {}).filter(n => n && !isPub(n));
    const mine = c.channels || [];
    const opts = [...new Set([...chans, ...mine.filter(n => !chans.includes(n))])];
    const h = opts.join('|');
    if ($('meshBotChans').dataset.h !== h) {
      $('meshBotChans').innerHTML = opts.length ? opts.map(n => `<label class="check"><input type="checkbox" data-mbch="${esc(n)}"> <span class="no-i18n">${esc(n)}</span></label>`).join('')
        : `<p class="muted">${EN ? 'The node has no channel besides Public.' : 'Der Node hat außer Public keinen Kanal.'}</p>`;
      $('meshBotChans').dataset.h = h;
    }
    document.querySelectorAll('[data-mbch]').forEach(x => { x.checked = mine.includes(x.dataset.mbch); });
    $('meshBotChanWrap').hidden = $('meshBotWhere').value !== 'dm_channel';
    document.querySelectorAll('[data-mbc]').forEach(x => { x.checked = (c.commands || []).includes(x.dataset.mbc); });
    meshBotOwnerRender(c);
    meshBotSum(c);
    meshBotReady = true;
  }
  // geheime Befehle nur für dich (1.8.222): eingetragene Nodes und je Befehl der Antwortweg (Mesh, Telegram, beides)
  const OWNER_ROWS = [
    ['mesh', '!mesh [rep|room|sens|chat]', 'zuletzt gehörte Nodes (24 h) – übers Mesh so viele, wie in eine Nachricht passen, über Telegram als gestreifte Tabelle bis 15 je Art mit Weg und SNR', 'nodes heard last (24 h) – via mesh as many as fit into one message, via Telegram as a striped table, up to 15 per kind with path and SNR'],
    ['tstmsg', '!tstmsg', 'Testnachricht über Telegram – übers Mesh kommt, ob sie rausging (ein Test, ob der Pi Internet hat)', 'test message via Telegram – the mesh answer says whether it went out (a check whether the Pi has internet)'],
    ['smah', '!smah', 'Flood-Advert des Hesperos-Nodes (höchstens alle 10 min)', 'flood advert of the Hesperos node (at most every 10 min)'],
    ['smar', '!smar [Name]', 'Flood-Advert des Room-Servers auf dem HAT oder am USB (höchstens alle 10 min)', 'flood advert of the room server on the HAT or on USB (at most every 10 min)'],
    ['nolimit', '!nolimit [aus]', '1 h ohne Grenzen (Testbetrieb) – mit „aus“ wieder beenden', '1 h without limits (test mode) – “off” ends it'],
    ['cmds', '!cmds', 'Liste dieser Befehle (über Telegram als Tabelle)', 'list of these commands (via Telegram as a table)'],
    ['net', '!net', 'Internet, Telegram, WLAN (normal oder Ausweich, ohne Namen)', 'internet, Telegram, Wi-Fi (normal or fallback, no names)'],
    ['sys', '!sys', 'Temperatur, Last, freier Speicher, Spannung, letzte Sicherung', 'temperature, load, free storage, voltage, last backup'],
    ['log', '!log', 'Fehler und Warnungen der letzten 24 h, die letzte Meldung (Telegram: die letzten 10)', 'errors and warnings of the last 24 h, the last one (Telegram: the last 10)'],
    ['hinw', '!hinw', 'offene Hinweise (Telegram: mit Text)', 'open notices (Telegram: with text)'],
    ['logtg', '!logtg', 'Protokoll der letzten 24 h als Datei an Telegram', 'log of the last 24 h as a file to Telegram'],
    ['diag', '!diag', 'Diagnosepaket an Telegram (höchstens alle 10 min)', 'diagnostic package to Telegram (at most every 10 min)'],
    ['scan', '!scan', 'Scan jetzt – läuft Live oder die Dauerwache: Rückfrage, danach geht sie weiter', 'scan now – Live or continuous watch running: asks first, it carries on afterwards'],
    ['live', '!live <MHz> [Betriebsart] [bis HH:MM|2h] · !live fav <Nr|Name>', 'Live als Dauerwache starten – Betriebsart sonst aus dem Bandplan', 'start Live as continuous watch – mode else from the band plan'],
    ['wache', '!wache <MHz> [Betriebsart] [bis HH:MM|2h]', 'wie !live', 'like !live'],
    ['stop', '!stop', 'Live bzw. Dauerwache beenden (Rückfrage)', 'stop Live or the continuous watch (asks first)'],
    ['pause', '!pause <3h|90m> · !pause aus', 'Scans im Takt aussetzen (Rückfrage), Überflüge und Live laufen weiter', 'pause the scans (asks first), passes and Live go on'],
    ['reboot', '!reboot', 'Pi neu starten (Rückfrage) – danach meldet er sich „wieder da“', 'restart the Pi (asks first) – then it reports “back again”'],
    ['ja', '!ja', 'Rückfrage bestätigen (binnen 60 s; Rückfragen kommen immer übers Mesh)', 'confirm a question (within 60 s; questions always come via the mesh)'],
  ];
  function meshBotOwnerRender(c) {
    const o = c.owner || { on: false, keys: [], via: {} };
    $('meshBotOwnerOn').checked = !!o.on;
    const ks = o.keys || [];
    $('meshBotOwners').innerHTML = ks.length ? ks.map(k => `<div class="bot-block"><b class="no-i18n">${esc(k.name || k.key.slice(0, 8))}</b>
      <span class="muted no-i18n">${esc(k.key.slice(0, 12))}…</span>
      <button type="button" class="btn btn-small" data-mbor="${esc(k.key.slice(0, 12))}">${EN ? 'Remove' : 'Entfernen'}</button></div>`).join('')
      : `<p class="muted">${EN ? 'No node entered yet – search yours below (e.g. your phone).' : 'Noch kein Node eingetragen – unten deinen suchen (z. B. das Handy).'}</p>`;
    const push = (settings && settings.notify && settings.notify.push) || '';
    const tg = push === 'ntfy' ? 'Push (ntfy)' : 'Telegram';
    const h = push + '|' + EN;
    if ($('meshBotVia').dataset.h !== h) {
      $('meshBotVia').innerHTML = OWNER_ROWS.map(([k, u, de, en]) => `<div class="bot-via-row"><span class="bot-via-cmd"><b class="no-i18n">${esc(EN ? u.replace('[aus]', '[off]') : u)}</b> – ${esc(EN ? en : de)}</span>
        <span class="bot-via-ways"><label class="check"><input type="checkbox" data-mbv="${k}" data-way="mesh"> <span>Mesh</span></label>
        <label class="check"><input type="checkbox" data-mbv="${k}" data-way="tg"> <span class="no-i18n">${esc(tg)}</span></label></span></div>`).join('');
      $('meshBotVia').dataset.h = h;
    }
    document.querySelectorAll('[data-mbv]').forEach(x => { x.checked = ((o.via || {})[x.dataset.mbv] || ['mesh']).includes(x.dataset.way); });
    $('meshBotViaNote').textContent = push ? '' : (EN ? 'Telegram is not set up (Notifications) – answers then come via the mesh.' : 'Telegram ist nicht eingerichtet (Benachrichtigungen) – Antworten kommen dann übers Mesh.');
    $('meshBotViaNote').hidden = !!push;
    $('meshBotOwnerSum').textContent = !o.on ? (EN ? '· off' : '· aus') : ks.length ? `· ${EN ? 'on' : 'an'} · ${ks.length} Node${ks.length > 1 ? 's' : ''}` : (EN ? '· on – no node entered' : '· an – kein Node eingetragen');
  }
  function meshBotSum(c) {
    $('meshBotSum').textContent = !c.enabled ? (EN ? '· off' : '· aus')
      : $('meshBotNoNode').hidden ? (EN ? '· on' : '· an') : (EN ? '· on – waiting for the companion' : '· an – wartet auf den Companion');
  }
  async function meshBotSave(e) {
    $('meshBotChanWrap').hidden = $('meshBotWhere').value !== 'dm_channel';
    if (!meshBotReady) return;                         // noch nicht gefüllt: nie die Vorlage speichern
    const t = (e && e.target) || {}, ds = t.dataset || {};
    const ticked = sel => [...document.querySelectorAll(sel)].filter(x => x.checked);
    let body;
    if (t.id === 'meshBotOn') body = { enabled: t.checked };
    else if (t.id === 'meshBotBare') body = { bare: t.checked };
    else if (t.id === 'meshBotCap') body = { cap: Number(t.value) };
    else if (t.id === 'meshBotLang') body = { lang: t.value };
    else if (t.id === 'meshBotWhere' || ds.mbch != null)   // Ort und Kanäle gehören zusammen; „nur DMs“ behält die Kanäle
      body = $('meshBotWhere').value === 'dm_channel' ? { where: 'dm_channel', channels: ticked('[data-mbch]').map(x => x.dataset.mbch) } : { where: 'dm' };
    else if (ds.mbc != null) body = { commands: ticked('[data-mbc]').map(x => x.dataset.mbc) };
    else if (t.id === 'meshBotOwnerOn') body = { owner_on: t.checked };
    else if (ds.mbv != null) {                          // Antwortweg je Befehl – mindestens einer (1.8.222)
      const ways = ticked(`[data-mbv="${ds.mbv}"]`).map(x => x.dataset.way);
      if (!ways.length) {
        t.checked = true;
        note($('meshBotNote'), EN ? 'At least one way: mesh or Telegram.' : 'Mindestens ein Weg: Mesh oder Telegram.', true);
        return;
      }
      body = { owner_via: { [ds.mbv]: ways } };
    }
    else return;
    if (body.where === 'dm_channel' && !body.channels.length) {       // Zwischenschritt, kein Fehler (1.8.200)
      meshBotPending = 'dm_channel';
      note($('meshBotNote'), EN ? 'Now tick at least one channel – it is saved with the first tick.' : 'Jetzt mindestens einen Kanal ankreuzen – gespeichert wird mit dem ersten Haken.');
      return;
    }
    try { const d = await post('/api/mesh/bot', body); settings.mesh_bot = d.mesh_bot; if ('where' in body) meshBotPending = null; meshBotLive(d); note($('meshBotNote'), EN ? '✓ saved' : '✓ gespeichert');
          meshBotSum(d.mesh_bot); meshBotOwnerRender(d.mesh_bot); }
    catch (err) { note($('meshBotNote'), 'Fehler: ' + err.message, true); }
  }
  $('meshBotBox').addEventListener('change', meshBotSave);
  let meshBotOwnerTimer = null;
  async function meshBotOwnerSearch() {
    const v = $('meshBotOwnerQ').value.trim();
    if (v.length < 2) { $('meshBotOwnerHits').innerHTML = ''; return; }
    let d; try { d = await api('/api/mesh/search?q=' + encodeURIComponent(v)); } catch (e) { return; }
    const ns = (d.nodes || []).filter(n => n.type === 'Companion' || !n.type);   // Direktnachrichten schreiben nur Companions
    $('meshBotOwnerHits').innerHTML = ns.length ? ns.map(n => `<button type="button" class="chip" data-mboa="${esc(n.key)}">＋ <span class="no-i18n">${esc(n.name)}</span> <span class="n">${esc(meshType(n.type))}</span></button>`).join('')
      : `<p class="muted">${EN ? 'No companion found.' : 'Kein Companion gefunden.'}</p>`;
  }
  $('meshBotOwnerQ').addEventListener('input', () => { clearTimeout(meshBotOwnerTimer); meshBotOwnerTimer = setTimeout(meshBotOwnerSearch, 350); });
  $('meshBotOwnerWrap').addEventListener('click', async e => {
    const add = e.target.closest('[data-mboa]'), rm = e.target.closest('[data-mbor]');
    if (!add && !rm) return;
    if (rm && !confirm(EN ? 'Remove this node? It can then no longer use the secret commands.' : 'Diesen Node entfernen? Er kann die geheimen Befehle dann nicht mehr nutzen.')) return;
    try {
      const d = await post('/api/mesh/bot', add ? { owner_add: add.dataset.mboa } : { owner_remove: rm.dataset.mbor });
      settings.mesh_bot = d.mesh_bot; meshBotOwnerRender(d.mesh_bot);
      if (add) { $('meshBotOwnerQ').value = ''; $('meshBotOwnerHits').innerHTML = ''; }
      note($('meshBotNote'), add ? (EN ? '✓ entered' : '✓ eingetragen') : (EN ? '✓ removed' : '✓ entfernt'));
    } catch (err) { note($('meshBotNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  // Testbetrieb und gesperrte Absender (1.8.152) – eigener Abruf, unabhängig vom Fokus im Kasten
  const BLOCK_LVL = EN ? ['1 h', '3 h', '6 h', '12 h', '24 h', '1 week', 'permanent'] : ['1 h', '3 h', '6 h', '12 h', '24 h', '1 Woche', 'dauerhaft'];
  let meshBotTestOn = false;
  function meshBotLive(d) {
    if (!d) return;
    const c = d.mesh_bot || {}, now = d.now || Date.now() / 1000;
    meshBotTestOn = (c.test_until || 0) > now;
    $('meshBotTest').textContent = meshBotTestOn ? (EN ? 'End test mode' : 'Testbetrieb beenden') : (EN ? 'Test mode 1 h (no limits)' : 'Testbetrieb 1 h (ohne Grenzen)');
    $('meshBotTest').classList.toggle('btn-primary', meshBotTestOn);
    $('meshBotTestNote').textContent = meshBotTestOn ? (EN ? `limits off until ${tfmt(c.test_until, { date: false })}` : `Grenzen aus bis ${tfmt(c.test_until, { date: false })}`) : '';
    const bl = d.blocks || [];
    $('meshBotBlockSum').textContent = bl.length ? `· ${bl.length}` : '';
    $('meshBotBlocks').innerHTML = bl.length ? bl.map(b => `<div class="bot-block"><b class="no-i18n">${esc(b.name)}</b>
      <span class="muted">${esc(BLOCK_LVL[Math.min(b.level, 7) - 1] || '')} · ${b.until ? (EN ? 'until ' : 'bis ') + esc(tfmt(b.until, { date: true })) : (EN ? 'until released' : 'bis zur Freigabe')}</span>
      <button type="button" class="btn btn-small" data-mbub="${esc(b.key)}">${EN ? 'Release' : 'Freischalten'}</button></div>`).join('')
      : `<p class="muted">${EN ? 'Nobody is blocked.' : 'Niemand gesperrt.'}</p>`;
  }
  async function meshBotLoad() {
    try { const d = await api('/api/mesh/bot'); if (settings && d.mesh_bot) { settings.mesh_bot = d.mesh_bot; renderMeshBot(meshLast && meshLast.status); } meshBotLive(d); }
    catch (e) { /* nächstes Mal */ }
  }
  $('meshBotTest').addEventListener('click', async () => {
    try { const d = await post('/api/mesh/bot', { test: !meshBotTestOn }); settings.mesh_bot = d.mesh_bot; meshBotLive(Object.assign({ now: Date.now() / 1000 }, d));
          note($('meshBotNote'), meshBotTestOn ? (EN ? '✓ test mode for 1 hour – no limits' : '✓ Testbetrieb für 1 Stunde – ohne Grenzen') : (EN ? '✓ test mode ended' : '✓ Testbetrieb beendet')); }
    catch (e) { note($('meshBotNote'), 'Fehler: ' + e.message, true); }
  });
  $('meshBotBlocks').addEventListener('click', async e => {
    const b = e.target.closest('[data-mbub]'); if (!b) return;
    try { const d = await post('/api/mesh/bot', { unblock: b.dataset.mbub }); meshBotLive(Object.assign({ now: Date.now() / 1000, mesh_bot: settings.mesh_bot }, d));
          note($('meshBotNote'), EN ? '✓ released' : '✓ freigeschaltet'); }
    catch (err) { note($('meshBotNote'), 'Fehler: ' + I18N.t(err.message), true); }
  });
  setInterval(() => { if ($('panel-mesh').classList.contains('mesh-set-mode') && panelOpen('panel-mesh')) meshBotLoad(); }, 60000);
  // ---------- MeshCore an die Webseite (1.8.115) ----------
  let wpMeshReady = false;                             // 1.8.197: nie die leere Vorlage speichern
  function wpMeshRender(d) {
    if (!d) return;
    wpMeshReady = true;
    const c = d.config || {}, s = d.state || {};
    if (!(document.activeElement && document.activeElement.closest && document.activeElement.closest('#wpMeshBox .check-list, #wpMeshOn, #wpMeshEvery'))) {
      $('wpMeshOn').checked = !!c.enabled;
      document.querySelectorAll('[data-wpm]').forEach(x => { x.checked = (c.what || []).includes(x.dataset.wpm); });
      if (c.stats_every) $('wpMeshEvery').value = String(c.stats_every);
    }
    $('wpMeshEvery').disabled = !(c.what || []).includes('servers');   // aus = Häkchen „Gerätewerte“ weg
    $('wpMeshSum').textContent = c.enabled ? (EN ? '· on' : '· an') : (EN ? '· off' : '· aus');
    const tt = t => t ? tfmt(t, { date: false, sec: true }) : '–';
    $('wpMeshState').innerHTML = !d.site
      ? `<span class="warn-text">${EN ? 'Website access missing – enter address, user and application password under Settings → Services & sharing → Website (WordPress).' : 'Zugang zur Webseite fehlt – unter Einstellungen → Dienste & Teilen → Webseite (WordPress) Adresse, Benutzer und Anwendungspasswort eintragen.'}</span>`
      : !c.enabled ? '' : (s.error ? `<span class="warn-text">${EN ? 'Last attempt failed' : 'Letzter Versuch fehlgeschlagen'}: ${esc(s.error)}</span> · ` : '')
        + (EN ? `last delivery ${tt(s.last_ok)} · ${s.sent_total || 0} sent since start · ${s.pending || 0} waiting` : `zuletzt geliefert ${tt(s.last_ok)} · ${s.sent_total || 0} seit dem Start geschickt · ${s.pending || 0} warten`)
        + (s.dropped ? (EN ? ` · ${s.dropped} dropped (older than 1 h)` : ` · ${s.dropped} verworfen (älter als 1 h)`) : '')
        + ((c.what || []).includes('map') ? '<br>' + (s.map && s.map.error ? `<span class="warn-text">${EN ? 'Map' : 'Karte'}: ${esc(s.map.error)}</span>`
          : (EN ? `Map: last sent ${tt(s.map && s.map.last_ok)} · ${(s.map && s.map.nodes) || 0} nodes with position (every 15 min)`
                : `Karte: zuletzt ${tt(s.map && s.map.last_ok)} · ${(s.map && s.map.nodes) || 0} Nodes mit Position (alle 15 min)`)) : '');
  }
  async function wpMeshLoad() { try { wpMeshRender(await api('/api/mesh/wp')); } catch (e) { /* nächstes Mal */ } }
  async function wpMeshSave() {
    if (!wpMeshReady) return;
    const body = { enabled: $('wpMeshOn').checked, what: [...document.querySelectorAll('[data-wpm]:checked')].map(x => x.dataset.wpm), stats_every: Number($('wpMeshEvery').value) };
    try { const d = await post('/api/mesh/wp', body); wpMeshRender(d); note($('wpMeshNote'), EN ? '✓ saved' : '✓ gespeichert'); }
    catch (e) { note($('wpMeshNote'), 'Fehler: ' + e.message, true); }
  }
  $('wpMeshBox').addEventListener('change', wpMeshSave);
  $('wpMeshTest').addEventListener('click', async () => {
    note($('wpMeshNote'), EN ? 'checking …' : 'prüfe …');
    try {
      const d = await post('/api/mesh/wp', { test: true }), r = d.results || {};
      const NAME = { lora: 'LoRa Monitor', map: 'Mesh Map' };
      const parts = Object.entries(r).map(([k, v]) => v.ok ? `✓ ${NAME[k]} ${v.version || ''}`.trim() : `✗ ${NAME[k]}: ${v.error}`);
      note($('wpMeshNote'), parts.join(' · '), Object.values(r).some(v => !v.ok));
      wpMeshLoad();
    } catch (e) { note($('wpMeshNote'), 'Fehler: ' + e.message, true); }
  });
  let meshLoadedAt = 0;
  async function loadMesh() {
    meshLoadedAt = Date.now();
    let d; try { d = await api(`/api/mesh?limit=${meshPage.per}&offset=${meshPage.offset}&chan=${encodeURIComponent($('meshChan').value)}&nlimit=${meshNodesPage.per}&noffset=${meshNodesPage.offset}&alimit=${meshAdvPage.per}&aoffset=${meshAdvPage.offset}`); } catch (e) { return; }
    const st = d.status, me = st.self || {}, dev = st.device || {};
    // ohne Node und ohne Daten bleibt die Karte weg (nicht jeder Pi hat einen)
    const servers = st.servers || [];
    // zwei Geräte, zwei Karten: Companion-Node (Nachrichten, Nodes, Einstellungen) und Room-Server/Repeater am USB
    const hr = d.hat_room || null;                                  // Room-Server auf dem HAT (1.8.249)
    $('panel-meshsrv').hidden = !servers.length && !hr;
    if (servers.length || hr) {
      const roles = [...new Set(servers.map(x => x.role_id).concat(hr ? ['room_server'] : []))];
      $('meshSrvTitle').textContent = roles.length === 1 && roles[0] === 'room_server' ? 'MeshCore Room-Server' : roles.length === 1 && roles[0] === 'repeater' ? 'MeshCore-Repeater' : (EN ? 'MeshCore servers' : 'MeshCore-Server');
      cardStatus('panel-meshsrv', servers.map(x => x.name || '?').concat(hr ? [(hr.name || 'Room') + (EN ? ' (HAT)' : ' (HAT)')] : []).join(', ') + (EN ? ' connected' : ' verbunden'));
    }
    $('meshSrvHint').hidden = !servers.length;                      // Hinweis gilt den Geräten am USB
    renderHatRoom(hr);
    const any = st.state === 'connected' || d.total > 0 || d.nodes_total > 0 || d.port_setting !== 'auto' || st.error;
    $('panel-mesh').dataset.known = '1';                            // erst jetzt steht fest, ob ein Gerät da ist (1.8.284)
    $('panel-mesh').hidden = !any; $('mapMeshChip').hidden = !d.nodes_total;
    // Repeater/Room-Server am USB (Text-Konsole): Zustand, Funk, Statistik, Uhr, schwarzes Brett, Verwaltung –
    // auch ohne Companion (sonst blieb die Karte leer, 1.8.54)
    renderMeshServers(servers, st, d.board || []);
    if (!any) return;
    if ($('panel-mesh').classList.contains('mesh-set-mode')) wpMeshLoad();
    const rx = st.last_rx;
    const radio = me.freq_mhz ? `${dn(me.freq_mhz, 3)} MHz · SF${me.sf} · ${dn(me.bw_khz)} kHz` : '';
    const pk = `${st.packets_hour} ${EN ? (st.packets_hour === 1 ? 'packet' : 'packets') : (st.packets_hour === 1 ? 'Paket' : 'Pakete')} ${EN ? 'in the last hour' : 'in der letzten Stunde'}`
      + (rx ? ` (${EN ? 'last' : 'letztes'} ${fmtRel(rx.time)}: SNR ${dn(rx.snr)} dB, RSSI ${rx.rssi} dBm)` : '');
    const S = {
      connected: (EN ? 'Connected: ' : 'Verbunden: ') + [me.name, me.key ? 'ID ' + String(me.key).slice(0, 12) : '', [dev.model, dev.version].filter(Boolean).join(' '), radio,
        st.via === 'hat' ? (EN ? 'on the HAT' : 'über den HAT') : ''].filter(Boolean).join(' · ') + ' · ' + pk
        + ((st.parked || []).length ? ' · ' + (EN ? `${st.parked.join(', ')} on USB is resting (the bot runs on the HAT)` : `${st.parked.join(', ')} am USB ruht (der Bot läuft über den HAT)`) : ''),
      connecting: EN ? 'Connecting …' : 'Verbinde …',
      searching: st.hat ? (EN ? 'Waiting for the companion on the HAT (openHop) – is openHop running? (HAT card)' : 'Warte auf den Companion auf dem HAT (openHop) – läuft openHop? (Karte HAT)')
        : servers.length ? (EN ? 'No companion node on USB – messages and heard nodes come only through a node with "Companion Radio (USB)" firmware.' : 'Kein Companion-Node am USB – Nachrichten und gehörte Nodes kommen nur über einen Node mit der Firmware „Companion Radio (USB)“.')
        : st.error ? (EN ? `Connection lost (${st.error}) – searching again …` : `Verbindung weg (${st.error}) – suche erneut …`)
        : (EN ? 'No MeshCore node found on USB – plug in a node with "Companion Radio (USB)" firmware.' : 'Kein MeshCore-Node am USB gefunden – Node mit der Firmware „Companion Radio (USB)“ anstecken.'),
      error: st.error === 'no_access' ? (EN ? `No access to ${st.port} – see notices (group dialout).` : `Kein Zugriff auf ${st.port} – siehe Hinweise (Gruppe dialout).`) : String(st.error || ''),
      off: EN ? 'Switched off.' : 'Ausgeschaltet.',
    };
    $('meshState').textContent = S[st.state] || st.state;
    // gesteckt, aber stumm (1.8.197): sagen, was hilft – nicht „kein Node am USB“, wenn einer steckt
    const silent = st.state === 'searching' ? (st.silent || []) : [];
    if (silent.length) $('meshState').textContent = (EN ? `${silent.join(', ')} on USB does not answer – press the reset button on the node or unplug it briefly; Hesperos then tries again at once (otherwise every 15 min).`
      : `${silent.join(', ')} am USB antwortet nicht – Reset-Knopf am Node drücken oder kurz abziehen; Hesperos versucht es dann sofort wieder (sonst alle 15 min).`)
      + (servers.length ? (EN ? ' Messages and heard nodes come only through a companion node.' : ' Nachrichten und gehörte Nodes kommen nur über einen Companion-Node.') : '');
    // „Node am USB“ fest auf ein Gerät: weitere gesteckte Geräte bleiben unbenutzt – deutlich sagen, wie es anders geht
    if (d.port_setting.startsWith('dev:') && (st.unused || []).length)
      $('meshState').textContent += ' ' + (EN ? `– ${st.unused.length} more device(s) on USB not used, because "Node on USB" below is fixed to ${d.port_setting_name}. Choose "detect automatically" to use all of them.`
        : `– ${st.unused.length} weitere(s) Gerät(e) am USB bleibt unbenutzt, weil unten „Node am USB“ fest auf ${d.port_setting_name} steht. „automatisch erkennen“ wählen, dann werden alle benutzt.`);
    // Statistik des Nodes (falls die Firmware sie kennt) an die Zustandszeile hängen
    const sx = st.stats || {};
    if (st.state === 'connected' && sx.uptime_s != null) {
      const up = sx.uptime_s >= 86400 ? `${Math.floor(sx.uptime_s / 86400)} d` : sx.uptime_s >= 3600 ? `${Math.floor(sx.uptime_s / 3600)} h` : `${Math.floor(sx.uptime_s / 60)} min`;
      $('meshState').textContent += ' · ' + [sx.battery_mv ? `${(sx.battery_mv / 1000).toFixed(2).replace('.', DS)} V` : '',
        (EN ? 'up ' : 'läuft seit ') + up, sx.noise_floor != null ? (EN ? 'noise ' : 'Rauschen ') + sx.noise_floor + ' dBm' : '',
        sx.tx_air_s != null ? (EN ? `airtime TX ${sx.tx_air_s} s / RX ${sx.rx_air_s} s` : `Sendezeit ${sx.tx_air_s} s / Empfang ${sx.rx_air_s} s`) : ''].filter(Boolean).join(' · ');
    }
    // Konfiguration Node
    const on = st.state === 'connected';
    $('meshSetup').hidden = !on;
    meshLast = d; meshCanSend = on; $('meshCompose').hidden = !on; if (on) meshTargets(st);   // Schreiben (1.8.60)
    renderMeshBot(st);                                 // auch ohne Companion: gespeicherte Werte zeigen (1.8.197)
    if ($('meshTabSendBtn').hidden === on) { $('meshTabSendBtn').hidden = !on; meshTab(localStorage.getItem('mesh.tab')); }
    if (on) {
      const ck = st.clock || {};
      $('meshRadio').textContent = (EN ? 'Radio: ' : 'Funk: ') + [radio, me.sf ? `CR ${me.cr}` : '', me.tx_power != null ? `${me.tx_power} dBm (max ${me.max_tx_power})` : ''].filter(Boolean).join(' · ')
        + (ck.drift_s != null ? ' · ' + (EN ? 'clock: ' : 'Uhr: ') + (ck.set ? (EN ? `set (was ${meshDrift(ck.drift_s)})` : `gestellt (ging ${meshDrift(ck.drift_s)})`)
          : Math.abs(ck.drift_s) <= 10 ? (EN ? 'right' : 'stimmt') : (EN ? `${meshDrift(ck.drift_s)} – could not be set` : `geht ${meshDrift(ck.drift_s)} – ließ sich nicht stellen`)) : '');
      if (document.activeElement !== $('meshName')) $('meshName').value = me.name || '';
      $('meshPosText').textContent = me.lat || me.lon ? `Position: ${dn(me.lat, 3)} / ${dn(me.lon, 3)}`
        : (EN ? 'Position: none' : 'Position: keine');
      meshRenderSettings(Object.assign({}, st, { path_hash: d.path_hash }));
      const priv = st.private || [];
      $('meshChannels').innerHTML = Object.entries(st.channels || {}).map(([i, n]) => `<span class="mesh-chan${priv.includes(i) ? ' mesh-chan-priv' : ''}"><b class="no-i18n">${priv.includes(i) ? '🔒 ' : ''}${esc(n)}</b>`
        + (priv.includes(i) ? `<button type="button" class="btn btn-small" data-mkey="${i}" title="${EN ? 'show the key to share it' : 'Schlüssel zum Teilen anzeigen'}">${EN ? 'key' : 'Schlüssel'}</button>` : '')
        + (i === '0' ? '' : `<button type="button" class="btn btn-small btn-danger" data-mch="${i}" title="${EN ? 'remove' : 'entfernen'}">✕</button>`) + '</span>').join('')
        || `<span class="muted">${EN ? 'none' : 'keine'}</span>`;
      meshPrivState(d.protected, st.private_hidden || 0);
      $('meshChannels').querySelectorAll('[data-mkey]').forEach(b => b.addEventListener('click', () => meshKeyAsk(b.dataset.mkey)));
      $('meshChannels').querySelectorAll('[data-mch]').forEach(b => b.addEventListener('click', () => {
        const n = (st.channels || {})[b.dataset.mch];
        if (confirm(EN ? `Remove channel ${n} from the node?` : `Kanal ${n} aus dem Node entfernen?`)) meshCmd({ cmd: 'channel_delete', index: Number(b.dataset.mch) });
      }));
    }
    $('meshState').classList.toggle('warn-text', st.state === 'error');
    cardStatus('panel-mesh', st.state === 'connected' ? (EN ? `connected · ${st.packets_hour} packets/h · ${d.total} messages` : `verbunden · ${st.packets_hour} Pakete/h · ${d.total} Nachrichten`)
      : st.state === 'off' ? (EN ? 'off' : 'aus') : (EN ? 'no node' : 'kein Node'), st.state === 'error');
    // Kanäle zur Auswahl
    const chSel = $('meshChan'), cur = chSel.value, names = Object.values(st.channels || {});
    const want = ['', ...names, 'dm'];
    if ([...chSel.options].map(o => o.value).join('|') !== want.join('|')) {
      const privN = (st.private || []).map(i => (st.channels || {})[i]);
      chSel.innerHTML = `<option value="">${EN ? 'all' : 'alle'}</option>` + names.map(n => `<option${privN.includes(n) ? ' data-nokeep="1"' : ''}>${esc(n)}</option>`).join('')
        + `<option value="dm">${EN ? 'direct messages' : 'Direktnachrichten'}</option>`;
      chSel.value = want.includes(cur) ? cur : '';
    }
    meshPage.rows = d.messages; meshPage.total = d.total; meshHome = d.home;
    renderMeshMsgs();
    // Knoten
    const km = meshKm;
    $('meshNodes').innerHTML = d.nodes.map(n => `<tr><td><b class="no-i18n mesh-nn" data-nk="${esc(n.key)}">${esc(n.name || n.key)}</b>${on && n.type === 'Companion' ? ` <button type="button" class="btn btn-small mesh-reply" data-dm="${esc(n.key)}" data-name="${esc(n.name || n.key)}" title="${EN ? 'direct message' : 'Direktnachricht'}">✉</button>` : ''}</td><td>${esc(meshType(n.type))}</td><td class="mono-num">${km(n)}</td>`
      + `<td class="mono-num">${n.last_advert ? fmtTime(n.last_advert) : '–'}</td><td class="mono-num">${fmtTime(n.last_seen)}</td>`
      + (n.adverts ? `<td class="mono-num">${n.adverts.count}</td><td class="mono-num">${meshSnr(n.adverts.best_snr)} / ${meshSnr(n.adverts.last_snr)}</td><td>${meshWay(n.adverts.hops, n.adverts.via)}</td>`
        : '<td class="muted">–</td><td class="muted">–</td><td class="muted">–</td>') + '</tr>').join('')
      || `<tr><td colspan="8" class="muted">${EN ? 'No nodes heard yet.' : 'Noch keine Nodes gehört.'}</td></tr>`;
    // empfangene Adverts
    $('meshAdverts').innerHTML = (d.adverts || []).map(a => `<tr><td class="mono-num">${fmtTime(a.time)}</td><td><b class="no-i18n mesh-nn" data-nk="${esc(a.key)}">${esc(a.name)}</b></td><td>${esc(meshType(a.type))}</td>`
      + `<td class="mono-num">${meshSnr(a.snr)}</td><td class="mono-num">${a.rssi != null ? a.rssi + ' dBm' : '–'}</td><td>${meshWay(a.hops, a.via)}</td><td class="mono-num">${km(a)}</td></tr>`).join('')
      || `<tr><td colspan="7" class="muted">${EN ? 'No adverts received yet – they appear as soon as the node reports received packets.' : 'Noch keine Adverts empfangen – sie erscheinen, sobald der Node empfangene Pakete meldet.'}</td></tr>`;
    $('meshTabMsgs').textContent = d.total || ''; $('meshTabNodes').textContent = d.nodes_total || ''; $('meshTabAdv').textContent = d.adverts_total || '';
    { const t = d.adverts_total || 0, a = t ? meshAdvPage.offset + 1 : 0, b = Math.min(t, meshAdvPage.offset + meshAdvPage.per);
      $('meshAdvPos').textContent = EN ? `${a}–${b} of ${t}` : `${a}–${b} von ${t}`;
      $('meshAdvPrev').disabled = meshAdvPage.offset === 0; $('meshAdvNext').disabled = b >= t; }
    { const a = d.nodes_total ? meshNodesPage.offset + 1 : 0, b = Math.min(d.nodes_total, meshNodesPage.offset + meshNodesPage.per);
      $('meshNodesPos').textContent = EN ? `${a}–${b} of ${d.nodes_total}` : `${a}–${b} von ${d.nodes_total}`;
      $('meshNodesPrev').disabled = meshNodesPage.offset === 0; $('meshNodesNext').disabled = b >= d.nodes_total; }
    // Anschluss
    const ps = $('meshPort');
    if (Date.now() - meshPortTouched > 5000) {
      // 1.8.207: Kennung und kurzer Name statt des Pfads unter /dev/serial/by-id (der enthält die MAC)
      const devs = (st.candidates || []).map(c => ({ id: c.id, label: c.name + (c.vendor ? ' · ' + c.vendor : '') }));
      if (d.port_setting.startsWith('dev:') && !devs.some(c => c.id === d.port_setting))
        devs.push({ id: d.port_setting, label: d.port_setting_name + (EN ? ' (not plugged in)' : ' (nicht gesteckt)') });
      const sig = devs.map(c => c.id + '=' + c.label).join('|');
      if (ps.dataset.sig !== sig || ps.options.length !== devs.length + 2) {
        ps.dataset.sig = sig;
        ps.innerHTML = `<option value="auto">${EN ? 'detect automatically (all devices)' : 'automatisch erkennen (alle Geräte)'}</option><option value="off">${EN ? 'off' : 'aus'}</option>`
          + devs.map(c => `<option value="${esc(c.id)}" class="no-i18n">${esc(c.label)}</option>`).join('');
      }
      ps.value = d.port_setting;
    }
  }
  // Kanal als farbiges Schild (1.8.57): jeder Kanal behält seine Farbe (aus dem Namen errechnet), Direktnachrichten eigene
  const chanHue = n => { let h = 0; for (const c of String(n)) h = (h * 31 + c.codePointAt(0)) % 360; return h; };
  function chanTag(m) {
    const n = m.kind === 'dm' ? (EN ? 'direct' : 'direkt') : (m.channel_name || ('#' + m.channel));
    const h = m.kind === 'dm' ? 280 : chanHue(m.channel_name || m.channel);
    return `<span class="chan-tag no-i18n" style="--ch:${h}">${m.private ? '🔒 ' : ''}${esc(n)}</span>`;
  }
  // Von-Spalte: eigene Nachrichten (1.8.60) mit Empfänger und Bestätigung
  function meshFrom(m) {
    if (!m.outgoing) return m.key ? `<b class="no-i18n mesh-nn" data-nk="${esc(m.key)}">${esc(m.sender || '?')}</b>`
      : m.sender ? `<b class="no-i18n mesh-nn" data-nn="${esc(m.sender)}">${esc(m.sender)}</b>` : '<b>?</b>';
    const me = `<b class="no-i18n">${esc(((meshLast.status || {}).self || {}).name || (EN ? 'me' : 'ich'))}</b>`;
    if (m.kind !== 'dm') return me;
    const age = (Date.now() - new Date(m.time).getTime()) / 1000;
    const st = m.delivered ? `<span class="ok-text" title="${EN ? 'confirmed by the recipient' : 'vom Empfänger bestätigt'}">✓✓</span>`
      : age < 120 ? `<span class="muted" title="${EN ? 'waiting for confirmation' : 'wartet auf Bestätigung'}">…</span>`
      : `<span class="warn-text" title="${EN ? 'no confirmation – the recipient may not have got it' : 'keine Bestätigung – vielleicht nicht angekommen'}">✗</span>`;
    return `${me} → <b class="no-i18n">${esc(m.sender || '?')}</b> ${st}`;
  }
  // Entfernung zum eigenen Standort (Companion-Position bzw. Locator, wie in /api/mesh „home“) – Nodes, Adverts,
  // Nachrichten (1.8.171)
  let meshHome = null;
  // Entfernung (1.8.178, 1.8.183): unter 1 km in m, sonst km mit einer Nachkommastelle
  function meshDistT(km) {
    if (km == null || isNaN(km)) return '–';
    return km < 1 ? `${Math.round(km * 1000)} m` : `${Number(km).toFixed(1).replace('.', DS)} km`;
  }
  function meshKm(n) {
    const home = meshHome, rad = Math.PI / 180;
    if (!home || !n || n.lat == null) return '–';
    const p1 = home[0] * rad, p2 = n.lat * rad, dl = (n.lon - home[1]) * rad;
    return meshDistT(6371 * Math.acos(Math.max(-1, Math.min(1, Math.sin(p1) * Math.sin(p2) + Math.cos(p1) * Math.cos(p2) * Math.cos(dl)))));
  }
  function renderMeshMsgs() {
    const rows = meshPage.rows, total = meshPage.total;
    $('meshMsgs').innerHTML = rows.map(m => `<tr class="${m.kind === 'dm' ? 'mesh-dm' : ''}${m.outgoing ? ' mesh-out' : ''}" style="--ch:${m.kind === 'dm' ? 280 : chanHue(m.channel_name || m.channel)}"><td class="mono-num">${fmtTime(m.time)}</td>`
      + `<td>${chanTag(m)}</td><td>${meshFrom(m)}</td>`
      + `<td class="wrap no-i18n">${chanTag(m).replace('chan-tag', 'chan-tag chan-m')}${m.unreadable ? `<i class="muted" title="${esc(m.text)}">${EN ? '(not readable – probably another key or binary data)' : '(nicht lesbar – vermutlich anderer Schlüssel oder Binärdaten)'}</i>` : esc(m.text)}`
      + `${!m.outgoing && !m.unreadable && meshCanSend ? ` <button type="button" class="btn btn-small mesh-reply" data-reply="${m.id}" title="${EN ? 'reply' : 'antworten'}">↩</button>` : ''}</td>`
      + `<td class="mono-num">${meshSnr(m.snr)}</td><td class="mono-num">${m.hops ?? '–'}</td><td class="mono-num">${m.outgoing ? '' : meshKm(m)}</td></tr>`).join('')
      || `<tr><td colspan="7" class="muted">${EN ? 'No messages yet.' : 'Noch keine Nachrichten.'}</td></tr>`;
    const a = total ? meshPage.offset + 1 : 0, b = Math.min(total, meshPage.offset + meshPage.per);
    $('meshPos').textContent = EN ? `${a}–${b} of ${total} messages` : `${a}–${b} von ${total} Nachrichten`;
    $('meshMsgsPrev').disabled = meshPage.offset === 0; $('meshMsgsNext').disabled = b >= total;
  }
  $('meshChan').addEventListener('change', () => { meshPage.offset = 0; loadMesh(); });
  // Schreiben (1.8.60): Ziel = Kanal oder Direktnachricht an einen Node; ↩ an jeder Nachricht, ✉ an jedem Companion
  let meshCanSend = false, meshDm = null, meshLast = {};
  function meshTargets(st) {
    const sel = $('meshTo'), cur = sel.value;
    const ch = Object.entries(st.channels || {}).map(([i, n]) => `<option value="c${i}">${(st.private || []).includes(i) ? '🔒 ' : ''}${EN ? 'Channel' : 'Kanal'} ${esc(n)}</option>`).join('');
    const dm = meshDm ? `<option value="d${meshDm.key}">${EN ? 'Direct to' : 'Direkt an'} ${esc(meshDm.name)}</option>` : '';
    const html = ch + dm;
    if (sel.innerHTML !== html) { sel.innerHTML = html; if ([...sel.options].some(o => o.value === cur)) sel.value = cur; }
    meshLen();
  }
  function meshLen() {
    const t = $('meshText').value, me = ((meshLast.status || {}).self || {}).name || '';
    const max = $('meshTo').value.startsWith('d') ? 150 : 150 - new TextEncoder().encode(me).length - 2;
    const n = new TextEncoder().encode(t).length;
    $('meshLen').textContent = `${n}/${max}`; $('meshLen').classList.toggle('warn-text', n > max);
    $('meshSend').disabled = !t.trim() || n > max || !$('meshTo').value;
  }
  $('meshText').addEventListener('input', meshLen); $('meshTo').addEventListener('change', meshLen);
  $('meshText').addEventListener('keydown', e => { if (e.key === 'Enter' && !$('meshSend').disabled) { e.preventDefault(); $('meshSend').click(); } });
  $('meshSend').addEventListener('click', async () => {
    const to = $('meshTo').value, body = { cmd: 'send', text: $('meshText').value.trim() };
    if (to.startsWith('d')) body.to = to.slice(1); else body.channel = Number(to.slice(1));
    $('meshSend').disabled = true; note($('meshSendNote'), EN ? 'sending …' : 'wird gesendet …');
    try { const r = await post('/api/mesh/cmd', body); $('meshText').value = '';
      note($('meshSendNote'), body.to ? (EN ? '✓ sent – ✓✓ appears when the recipient confirms' : '✓ gesendet – ✓✓ erscheint, sobald der Empfänger bestätigt') : (EN ? '✓ sent' : '✓ gesendet'));
      meshPage.offset = 0; loadMesh(); }
    catch (e) { note($('meshSendNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
    meshLen();
  });
  $('meshAdvert').addEventListener('click', async () => {
    const flood = $('meshAdvertHow').value === '1';
    note($('meshSendNote'), EN ? 'sending advert …' : 'Advert wird versendet …');
    try { await post('/api/mesh/cmd', { cmd: 'advert', flood }); note($('meshSendNote'), flood ? (EN ? '✓ advert sent across the mesh' : '✓ Advert übers Mesh versendet') : (EN ? '✓ advert sent to direct neighbours' : '✓ Advert an die direkten Nachbarn versendet')); }
    catch (e) { note($('meshSendNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
  });
  function meshStartDm(key, name) {
    meshDm = { key, name }; meshTargets((meshLast.status || {})); $('meshTo').value = 'd' + key; meshLen();
    localStorage.setItem('mesh.tab', meshTab('send')); $('meshText').focus();
  }
  $('meshMsgs').addEventListener('click', e => {
    const b = e.target.closest('[data-reply]'); if (!b) return;
    const m = meshPage.rows.find(x => String(x.id) === b.dataset.reply); if (!m) return;
    if (m.kind === 'dm' && m.key) { meshStartDm(m.key, m.sender); return; }
    const idx = Object.entries((meshLast.status || {}).channels || {}).find(([, n]) => n === m.channel_name);
    if (idx) $('meshTo').value = 'c' + idx[0];
    $('meshText').value = `@[${m.sender}] `; meshLen();
    localStorage.setItem('mesh.tab', meshTab('send')); $('meshText').focus();
  });
  $('meshNodes').addEventListener('click', e => { const b = e.target.closest('[data-dm]'); if (b) meshStartDm(b.dataset.dm, b.dataset.name); });
  async function meshCmd(body, okText) {
    note($('meshSetNote'), EN ? 'sending to the node …' : 'an den Node …');
    try { await post('/api/mesh/cmd', body); note($('meshSetNote'), okText || (EN ? '✓ done' : '✓ erledigt')); }
    catch (e) { note($('meshSetNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
    loadMesh();
  }
  $('meshNameSave').addEventListener('click', () => meshCmd({ cmd: 'name', name: $('meshName').value.trim() }, EN ? '✓ name saved in the node' : '✓ Name im Node gespeichert'));
  $('meshPosLoc').addEventListener('click', () => meshCmd({ cmd: 'position', where: 'locator' }, EN ? '✓ position set (approximate)' : '✓ Position gesetzt (ungefähr)'));
  $('meshPosNone').addEventListener('click', () => meshCmd({ cmd: 'position', where: 'none' }, EN ? '✓ position removed' : '✓ Position entfernt'));
  // Companion-Einstellungen (1.8.132): Karte, Funkprofil, Verhalten, Neustart
  const meshHold = {};
  $('meshPosMap').addEventListener('click', () => { const me = ((meshLast || {}).status || {}).self || {};
    mapPick(meshHold, $('meshMapBox'), $('meshMap'), me.lat, me.lon, $('meshPosSet'), $('meshSetNote')); });
  $('meshPosCancel').addEventListener('click', () => { $('meshMapBox').hidden = true; });
  $('meshPosSet').addEventListener('click', async () => {
    if (!meshHold._pick) return;
    await meshCmd({ cmd: 'position', where: 'map', lat: meshHold._pick.lat, lon: meshHold._pick.lng, precision: $('meshPrec').value }, EN ? '✓ position set' : '✓ Position gesetzt');
    $('meshMapBox').hidden = true;
  });
  $('meshProf').addEventListener('change', async e => {
    const lbl = e.target.selectedOptions[0].textContent;
    if (!confirm(EN ? `Switch the radio to ${lbl}? The node restarts. If the other nodes of your mesh use a different profile, it hears nobody afterwards – Hesperos checks this for 10 minutes.`
      : `Funk auf ${lbl} umstellen? Der Node startet neu. Haben die anderen Nodes deines Netzes ein anderes Profil, hört er danach niemanden mehr – Hesperos prüft das 10 Minuten lang.`)) { loadMesh(); return; }
    await meshCmd({ cmd: 'radio_profile', profile: e.target.value }, EN ? '✓ saved – the node restarts, checking reception for 10 minutes' : '✓ gespeichert – der Node startet neu, Empfang wird 10 Minuten lang geprüft');
  });
  $('meshReboot').addEventListener('click', () => { if (confirm(EN ? 'Restart the node now? It is back in a few seconds.' : 'Node jetzt neu starten? Er ist in ein paar Sekunden wieder da.'))
    meshCmd({ cmd: 'reboot' }, EN ? '✓ restarting' : '✓ startet neu'); });
  $('meshSetup').addEventListener('change', e => { const sel = e.target.closest('[data-meset]'); if (!sel) return;
    if (sel.dataset.meset === 'path_hash') { if (sel.value !== '') meshCmd({ cmd: 'path_hash', mode: Number(sel.value) }, EN ? '✓ saved in the node – all repeaters on the way need firmware 1.14 or newer' : '✓ im Node gespeichert – alle Repeater auf dem Weg brauchen Firmware ab 1.14'); return; }
    meshCmd({ cmd: 'other', setting: sel.dataset.meset, value: Number(sel.value) }, EN ? '✓ saved in the node' : '✓ im Node gespeichert'); });
  // Kanäle: öffentlich (#), privat anlegen oder beitreten (1.8.124). Schlüssel nie im Browser-Speicher, Feld wird geleert.
  function meshPrivState(prot, hidden) {
    const sel = $('meshChanMode');
    [...sel.options].forEach(o => { if (o.value !== 'public') o.disabled = !prot; });
    if (!prot && sel.value !== 'public') { sel.value = 'public'; meshChanMode(); }
    const h = $('meshPrivHint');
    h.hidden = prot && !hidden;
    h.textContent = !prot ? (EN ? 'Private channels need a dashboard password (System → Access)' : 'Private Kanäle nur mit Passwort fürs Dashboard (System → Zugang)')
      + (hidden ? (EN ? ` – ${hidden} private channel(s) on the node are hidden.` : ` – ${hidden} private Kanäle im Node sind ausgeblendet.`) : '') : '';
  }
  function meshChanMode() {
    const m = $('meshChanMode').value;
    $('meshChanKeyBox').hidden = m !== 'join';
    $('meshChanNew').placeholder = m === 'public' ? '#franken' : (EN ? 'name without #' : 'Name ohne #');
    $('meshChanAdd').textContent = m === 'new' ? (EN ? 'Create' : 'Anlegen') : m === 'join' ? (EN ? 'Join' : 'Beitreten') : (EN ? 'Add' : 'Hinzufügen');
  }
  $('meshChanMode').addEventListener('change', meshChanMode);
  $('meshChanAdd').addEventListener('click', async () => {
    const mode = $('meshChanMode').value;
    note($('meshSetNote'), EN ? 'sending to the node …' : 'an den Node …');
    try {
      const r = await post('/api/mesh/cmd', { cmd: 'channel_add', mode, name: $('meshChanNew').value.trim(), secret: mode === 'join' ? $('meshChanKey').value : '' });
      $('meshChanNew').value = ''; $('meshChanKey').value = '';
      note($('meshSetNote'), mode === 'new' ? (EN ? '✓ private channel created – show the key to share it' : '✓ privater Kanal angelegt – zum Teilen den Schlüssel anzeigen')
        : mode === 'join' ? (EN ? '✓ joined the private channel' : '✓ privatem Kanal beigetreten') : (EN ? '✓ channel added' : '✓ Kanal hinzugefügt'));
      if (mode === 'new' && r.index != null) meshKeyAsk(String(r.index));
    } catch (e) { $('meshChanKey').value = ''; note($('meshSetNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
    loadMesh();
  });
  // Schlüssel eines privaten Kanals zum Teilen: nur nach erneuter Passworteingabe, nach 2 min wieder weg
  let meshKeyIdx = null, meshKeyTimer = null;
  function meshKeyHide() {
    clearTimeout(meshKeyTimer); $('meshKeyOut').hidden = true; $('meshKeyAsk').hidden = true;
    $('meshKeyHex').textContent = ''; $('meshKeyLink').textContent = ''; $('meshKeyPass').value = ''; meshKeyIdx = null;
  }
  function meshKeyAsk(i) { meshKeyHide(); meshKeyIdx = i; $('meshKeyAsk').hidden = false; $('meshKeyPass').focus(); }
  $('meshKeyCancel').addEventListener('click', meshKeyHide);
  $('meshKeyHide').addEventListener('click', meshKeyHide);
  $('meshKeyPass').addEventListener('keydown', e => { if (e.key === 'Enter') $('meshKeyShow').click(); });
  $('meshKeyShow').addEventListener('click', async () => {
    try {
      const r = await post('/api/mesh/cmd', { cmd: 'channel_secret', index: Number(meshKeyIdx), password: $('meshKeyPass').value });
      $('meshKeyPass').value = ''; $('meshKeyAsk').hidden = true;
      $('meshKeyName').textContent = '🔒 ' + r.name; $('meshKeyHex').textContent = r.secret;
      $('meshKeyLink').textContent = `meshcore://channel/add?name=${encodeURIComponent(r.name)}&secret=${r.secret}`;
      $('meshKeyOut').hidden = false;
      meshKeyTimer = setTimeout(meshKeyHide, 120000);
    } catch (e) { $('meshKeyPass').value = ''; note($('meshSetNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
  });
  $('meshKeyCopy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('meshKeyLink').textContent); note($('meshSetNote'), EN ? '✓ link copied' : '✓ Link kopiert'); }
    catch (e) { const r = document.createRange(); r.selectNodeContents($('meshKeyLink')); const sl = getSelection(); sl.removeAllRanges(); sl.addRange(r); }
  });
  $('meshPort').addEventListener('change', async () => {
    meshPortTouched = Date.now();
    try { await post('/api/mesh/port', { port: $('meshPort').value }); note($('meshNote'), EN ? '✓ saved – takes effect within 30 s' : '✓ gespeichert – wirkt innerhalb von 30 s'); }
    catch (e) { note($('meshNote'), (EN ? 'Error: ' : 'Fehler: ') + e.message, true); }
  });
  setInterval(() => { const v = document.querySelector('.view[data-view="mesh"]'); if (v && !v.hidden && (!$('panel-mesh').classList.contains('folded') || !$('panel-meshsrv').hidden && !$('panel-meshsrv').classList.contains('folded'))) loadMesh(); }, 15000);   // „live“: neue Beiträge am Brett in Sekunden   // geblättert: nicht zurückspringen

  // ---------- Aktivität ----------
  async function loadActivity() {
    let d; try { d = await api('/api/activity?days=' + $('actDays').value); } catch (e) { return; }
    const H = [...Array(24).keys()];
    const cell = v => { if (!v || !v.tunes) return '<td class="h0"></td>';
      const rate = v.hits / v.tunes; return `<td style="--a:${Math.min(1, rate * 4).toFixed(2)}" title="${v.hits} Treffer / ${v.tunes} Abstimmungen">${v.hits ? v.hits : ''}</td>`; };
    const head = `<tr><th></th>${H.map(h => `<th>${String(h).padStart(2, '0')}</th>`).join('')}</tr>`;
    $('actBands').innerHTML = d.bands.length ? head + d.bands.map(b => `<tr><th>${esc(b.band)}</th>${H.map(h => cell(b.hours[h])).join('')}</tr>`).join('')
      : '<tr><td class="muted">Noch keine Daten.</td></tr>';
    const WD = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
    $('actWeek').innerHTML = head + WD.map((w, i) => `<tr><th>${w}</th>${H.map(h => cell((d.week[i] || {})[h])).join('')}</tr>`).join('');
  }
  $('actDays').addEventListener('change', loadActivity);
  let stTimer = null;
  $('stQuery').addEventListener('input', () => { clearTimeout(stTimer); stTimer = setTimeout(() => { stPage.offset = 0; loadStations(); }, 300); });
  ['stBand', 'stDays', 'stWl'].forEach(id => $(id).addEventListener('change', () => { stPage.offset = 0; loadStations(); }));
  $('stPrev').addEventListener('click', () => { stPage.offset = Math.max(0, stPage.offset - stPage.per); loadStations(); });
  $('stNext').addEventListener('click', () => { stPage.offset += stPage.per; loadStations(); });

  // ---------- Beobachtungsliste ----------
  const W_TYPES = { freq: 'Frequenz', call: 'Rufzeichen', dx: 'Entfernung ab', event: 'Ereignis', traffic: 'Verkehr', mesh_node: 'Mesh-Node', mesh_text: 'Mesh-Stichwort', band_open: 'Band geht auf' };
  // Bandöffnung (1.8.210): Band, Schwelle, Ruhezeit und Entfernung als kurzer Text
  const bandOpenWhat = r => {
    const b = r.value === 'all' ? (EN ? 'all bands' : 'alle Bänder') : r.value, km = Number(r.dx_km) || 0;
    return EN ? `${b} · from ${r.min_calls} stations${km ? ` or one from ${km} km` : ''} · quiet ${r.quiet_h} h before`
              : `${b} · ab ${r.min_calls} Stationen${km ? ` oder eine ab ${km} km` : ''} · vorher ${r.quiet_h} h ruhig`;
  };
  // Eigene Frequenzen (1.8.53): erscheinen als ★-Knopf im passenden Band unter Bänder & Betriebsarten
  function renderOwn() {
    const list = settings.own_frequencies || [], modes = settings.own_modes || {};
    if ($('ownMode').options.length !== Object.keys(modes).length)
      $('ownMode').innerHTML = Object.entries(modes).map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('');
    $('ownList').innerHTML = list.length ? `<table class="table watch-table"><tbody>${list.map((f, i) => `<tr><td>★ <b class="no-i18n">${esc(f.name)}</b>
        <small class="muted">${(f.freq_hz / 1e6).toFixed(4).replace('.', DS)} MHz · ${esc(I18N.t(modes[f.mode] || f.mode))} · `
      + (f.band ? `${EN ? 'band' : 'Band'} ${esc(f.band)}` : `<span class="warn-text">${EN ? 'in no band – not scanned' : 'in keinem Band – wird nicht gescannt'}</span>`)
      + `</small></td><td><button type="button" class="btn btn-small btn-danger" data-own="${i}" title="${EN ? 'remove' : 'entfernen'}">✕</button></td></tr>`).join('')}</tbody></table>`
      : `<p class="muted">${EN ? 'None yet.' : 'Noch keine.'}</p>`;
    $('ownList').querySelectorAll('[data-own]').forEach(b => b.addEventListener('click', () => {
      const l = list.filter((_, i) => i !== Number(b.dataset.own));
      saveOwn(l, EN ? '✓ removed' : '✓ entfernt');
    }));
  }
  async function saveOwn(items, okText) {
    try {
      const d = await post('/api/own-frequencies', { items });
      settings = d.settings; renderOwn(); note($('ownNote'), okText);
      await loadBandplan(); renderBands();             // Bandplan neu holen – sonst erschien der ★-Knopf erst nach dem Neuladen der Seite
      return true;
    } catch (e) { note($('ownNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); return false; }
  }
  $('ownAdd').addEventListener('click', async () => {
    const items = (settings.own_frequencies || []).concat([{ name: $('ownName').value.trim(), mhz: $('ownMhz').value.trim(), mode: $('ownMode').value }]);
    if (await saveOwn(items, EN ? '✓ added – switch it on under Scan → Bands & modes' : '✓ hinzugefügt – unter Scan → Bänder & Betriebsarten einschalten')) { $('ownName').value = ''; $('ownMhz').value = ''; }
  });

  // afu.tools (1.8.63): Schlüssel, Umkreis, Stand; Relais in der Nähe unter „Eigene Frequenzen“
  // Pflicht-Nennung der Quellen (aus `quellenangabe` der Antwort). Kurz (1.8.67): jeder Name nur bis zur ersten
  // Klammer bzw. zum ersten Komma, gleiche Namen einmal – der volle Wortlaut steht im Tooltip, jeder Link bleibt.
  const srcShort = n => String(n).split(/ \(|, /)[0].replace(/^MQTT-Strom des PSK Reporter$/, 'PSK Reporter MQTT').trim() || n;
  function aftSrc(att) {
    if (!att) return '';
    const m = new Map();
    for (const x of att.sources || []) {
      const k = srcShort(x.name), e = m.get(k);
      if (e) e.full.push(x.name); else m.set(k, { url: x.url, full: [x.name] });
    }
    const l = [...m].map(([k, e]) => { const t = esc(e.full.join(' · '));
      return e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener" title="${t}">${esc(k)}</a>` : `<span title="${t}">${esc(k)}</span>`; });
    return l.length ? `${EN ? 'Sources' : 'Quellen'}: ${l.join(' · ')}` : esc(att.text);
  }
  function renderAft() {
    const a = settings.afutools || {}, radii = a.radii && a.radii.length ? a.radii : [10, 25, 50, 100, 200];   // nie leer (1.8.65)
    if ($('aftKm').options.length !== radii.length) $('aftKm').innerHTML = radii.map(k => `<option value="${k}">${k} km</option>`).join('');
    if (document.activeElement !== $('aftKm')) $('aftKm').value = String(a.km || 50);
    $('aftKey').placeholder = a.has_key ? (EN ? 'set – leave empty to keep' : 'gesetzt – leer lassen = unverändert') : 'afu_…';
    $('aftClear').hidden = !a.has_key; $('aftRefresh').hidden = !a.has_key;
    $('aftState').innerHTML = !a.has_key ? (EN ? 'No key – nothing is fetched from afu.tools.' : 'Kein Schlüssel – von afu.tools wird nichts geholt.')
      : !a.locator ? (EN ? 'Enter your locator (Settings → Station) – the repeaters are searched around it.' : 'Trag deinen Locator ein (Einstellungen → Station) – um ihn herum wird gesucht.')
      : (a.fetched ? (EN ? `${a.count} repeaters within ${a.km_cached} km of ${esc(a.near)}, as of ${fmtTime(a.fetched)}.` : `${a.count} Relais im Umkreis von ${a.km_cached} km um ${esc(a.near)}, Stand ${fmtTime(a.fetched)}.`) : (EN ? 'Not fetched yet.' : 'Noch nicht abgerufen.'))
        + (a.error ? ` <span class="warn-text">${EN ? 'Last attempt failed: ' : 'Letzter Abruf fehlgeschlagen: '}${esc(I18N.t(a.error))}</span>` : '');
    // was geholt wird – einzeln abschaltbar (1.8.67), damit nur erscheint, was du willst
    const fl = a.feature_labels || {}, fs = a.features || {};
    $('aftFeatures').hidden = !a.has_key;
    const fh = `<p class="hint">${EN ? 'What Hesperos fetches from afu.tools:' : 'Was Hesperos von afu.tools holt:'}</p>` + Object.keys(fl).map(k => `<label class="check"><input type="checkbox" data-aft="${k}"${fs[k] ? ' checked' : ''}> <span>${esc(I18N.t(fl[k]))}</span></label>`).join('');
    if ($('aftFeatures').dataset.h !== fh) { $('aftFeatures').innerHTML = fh; $('aftFeatures').dataset.h = fh;
      $('aftFeatures').querySelectorAll('[data-aft]').forEach(x => x.addEventListener('change', async () => { await aftPost({ features: { [x.dataset.aft]: x.checked } }, x.checked ? (EN ? '✓ switched on' : '✓ eingeschaltet') : (EN ? '✓ switched off' : '✓ ausgeschaltet')); setTimeout(() => { loadRadioWx(); loadCalendar(); }, 5000); })); }
    $('ownRepBox').hidden = !(a.has_key && a.count && fs.repeaters);
    $('aftSpotsRow').hidden = !(a.has_key && fs.spots);          // seltene DX-Spots (1.8.70)
    if (document.activeElement !== $('aftSpotsMin')) $('aftSpotsMin').value = a.spots_min || 'selten';
    $('aftSpotsNotify').checked = ((settings.watchlist) || []).some(r => r.type === 'event' && r.value === 'dx_rare' && r.enabled !== false);
    $('aftLosRow').hidden = !(a.has_key && fs.los);              // Sichtlinie (1.8.71)
    $('aftLosLoc').placeholder = a.los_precise ? (EN ? 'set – leave empty to keep' : 'gesetzt – leer lassen = unverändert') : (EN ? 'e.g. JN59AB12' : 'z. B. JN59AB12');
    $('aftLosClear').hidden = !a.los_precise;
    if (document.activeElement !== $('aftLosH')) $('aftLosH').value = String(a.los_height != null ? a.los_height : 10);
    if (!$('ownRepBox').hidden) loadOwnRep();
  }
  // ---------- Logbuch (Wavelog), 1.8.86 ----------
  // Adresse beim Verlassen des Feldes, Schlüssel beim Verlassen/Enter (nie zurück ans Dashboard), Standorte als Häkchen
  // aus „Verbindung prüfen“, Abruf als Auswahl. Was gearbeitet ist, nutzen die nächsten Schritte (gehört/nicht gearbeitet).
  function renderWl() {
    const w = settings.wavelog || {}, s = w.summary || {}, sl = w.station_list || [];
    if (document.activeElement !== $('wlUrl')) $('wlUrl').value = w.url || '';
    $('wlKey').placeholder = w.has_key ? (EN ? 'set – leave empty to keep' : 'gesetzt – leer lassen = unverändert') : (EN ? 'from Wavelog → API' : 'aus Wavelog → API');
    $('wlClear').hidden = !w.has_key;
    $('wlStationsBox').hidden = !(w.has_key && sl.length);
    const sh = sl.map(x => `<label class="check"><input type="checkbox" data-wls="${x.id}"${(w.stations || []).includes(x.id) ? ' checked' : ''}> <span>${esc(x.name || ('#' + x.id))}`
      + ` <small class="muted no-i18n">${esc([x.call, x.grid].filter(Boolean).join(' · '))}</small>${x.active ? ` <small class="muted">${EN ? '(active)' : '(aktiv)'}</small>` : ''}</span></label>`).join('');
    if ($('wlStations').dataset.h !== sh) { $('wlStations').innerHTML = sh; $('wlStations').dataset.h = sh; }
    if (document.activeElement !== $('wlInterval')) $('wlInterval').value = String(w.interval ?? 60);
    const wr = (settings.watchlist || []).find(r => r.type === 'event' && ['wl_new_entity', 'wl_new_band'].includes(r.value) && r.enabled !== false);
    if (document.activeElement !== $('wlNotify')) $('wlNotify').value = wr ? wr.value : '';
    const sumTxt = s.qsos != null ? (EN ? `${s.qsos.toLocaleString(I18N.locale)} QSOs · ${s.entities} entities worked, ${s.confirmed} confirmed`
      : `${s.qsos.toLocaleString(I18N.locale)} QSOs · ${s.entities} Länder gearbeitet, ${s.confirmed} bestätigt`) : '';
    $('wlSum').textContent = sumTxt ? '· ' + sumTxt : '';
    const parts = [];
    if (!w.url || !w.has_key) parts.push(EN ? 'Enter the address and a read-only key, then “Check connection”.' : 'Adresse und einen Schlüssel „nur lesen“ eintragen, dann „Verbindung prüfen“.');
    else if (!sl.length) parts.push(EN ? 'Press “Check connection” – then choose your station locations.' : '„Verbindung prüfen“ drücken – danach die Stationsstandorte wählen.');
    else if (!(w.stations || []).length) parts.push(EN ? 'Tick at least one station location.' : 'Mindestens einen Stationsstandort ankreuzen.');
    else {
      if (w.fetching) parts.push(EN ? 'fetching …' : 'hole …');
      else if (w.last) parts.push((EN ? 'Last fetched ' : 'Zuletzt abgeholt ') + fmtRel(new Date(w.last * 1000)) + (w.version ? ` · Wavelog ${esc(w.version)}` : ''));
      else parts.push(EN ? 'Not fetched yet.' : 'Noch nicht abgeholt.');
      if (s.last_qso) parts.push((EN ? 'latest QSO ' : 'letztes QSO ') + esc(tfmt(s.last_qso, { date: true })));
    }
    if (w.has_key && w.api === 'v2') {                       // API v2 (1.8.97): Schlüssel mit Ablaufdatum
      const soon = w.expires && w.expires * 1000 - Date.now() < 14 * 864e5;
      parts.push(`<span class="${soon ? 'warn-text' : ''}">${EN ? 'API v2 key' : 'Schlüssel API v2'} – ${w.expires ? (EN ? 'valid until ' : 'gültig bis ') + esc(tfmt(w.expires, { date: true, year: true })) : (EN ? 'does not expire' : 'läuft nicht ab')}</span>`);
    }
    $('wlState').innerHTML = parts.join(' · ') + (w.error ? ` <span class="warn-text">${EN ? 'Last attempt failed: ' : 'Letzter Abruf fehlgeschlagen: '}${esc(I18N.t(w.error))}</span>` : '');
    const c = w.cty || {};
    $('wlCty').innerHTML = !w.has_key ? '' : c.have ? (EN ? `Country file CTY.DAT by AD1C (<a href="https://www.country-files.com" target="_blank" rel="noopener">country-files.com</a>)${c.version ? ', ' + esc(c.version) : ''} · ${c.entities} entities`
        : `Länderdatei CTY.DAT von AD1C (<a href="https://www.country-files.com" target="_blank" rel="noopener">country-files.com</a>)${c.version ? ', ' + esc(c.version) : ''} · ${c.entities} Gebiete`)
      : (c.error ? (EN ? 'Country file not loaded yet: ' : 'Länderdatei noch nicht geladen: ') + esc(c.error) : (EN ? 'The country file is loaded with the next fetch.' : 'Die Länderdatei wird mit dem nächsten Abruf geladen.'));
    cardStatus('panel-wavelog', sumTxt || (w.has_key ? '' : (EN ? 'not connected' : 'nicht verbunden')), !!w.error);
    if (w.fetching) setTimeout(() => api('/api/settings').then(x => { settings = x; renderWl(); }).catch(() => {}), 3000);
  }
  async function wlPost(body, okText) {
    try { const d = await post('/api/wavelog', body); settings.wavelog = d.wavelog;
      if (body.api_key && $('wlKey').value.trim() === body.api_key) $('wlKey').value = '';   // nur den gerade gespeicherten Schlüssel leeren
      renderWl(); if (okText) note($('wlNote'), okText); return d; }
    catch (e) { note($('wlNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); return null; }
  }
  $('wlUrl').addEventListener('change', () => wlPost({ url: $('wlUrl').value.trim() }, EN ? '✓ saved' : '✓ gespeichert'));
  $('wlKey').addEventListener('change', () => { if ($('wlKey').value.trim()) wlPost({ api_key: $('wlKey').value.trim() }, EN ? '✓ key saved – now “Check connection”' : '✓ Schlüssel gespeichert – jetzt „Verbindung prüfen“'); });
  $('wlKey').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('wlKey').blur(); } });
  $('wlTest').addEventListener('click', async () => {
    const b = { action: 'test' };
    if ($('wlUrl').value.trim()) b.url = $('wlUrl').value.trim();
    if ($('wlKey').value.trim()) { await wlPost({ url: $('wlUrl').value.trim(), api_key: $('wlKey').value.trim() }); }
    note($('wlNote'), EN ? 'asking Wavelog …' : 'frage Wavelog …');
    const d = await wlPost(b);
    if (d && d.test) note($('wlNote'), EN ? `✓ connected – Wavelog ${d.test.version || '?'}, ${d.test.stations.length} station locations` : `✓ verbunden – Wavelog ${d.test.version || '?'}, ${d.test.stations.length} Stationsstandorte`);
    else if (d) note($('wlNote'), '');
  });
  $('wlStations').addEventListener('change', () => wlPost({ stations: [...$('wlStations').querySelectorAll('[data-wls]:checked')].map(x => Number(x.dataset.wls)) },
    EN ? '✓ saved – fetching starts in a few seconds' : '✓ gespeichert – das Abholen beginnt in ein paar Sekunden'));
  $('wlInterval').addEventListener('change', () => wlPost({ interval: Number($('wlInterval').value) }, EN ? '✓ saved' : '✓ gespeichert'));
  $('wlNotify').addEventListener('change', async e => {        // Auswahl = Regel „Ereignis: neues Land (oder Band)“ in der Beobachtungsliste
    const v = e.target.value, isWl = r => r.type === 'event' && ['wl_new_entity', 'wl_new_band'].includes(r.value);
    const rest = (settings.watchlist || []).filter(r => !isWl(r)), own = (settings.watchlist || []).filter(isWl);
    const list = v ? rest.concat([{ ...(own[0] || { quiet_min: 30 }), type: 'event', value: v, label: v === 'wl_new_entity' ? (EN ? 'New entity' : 'Neues Land') : (EN ? 'New entity or band' : 'Neues Land oder Band'), mail: true, enabled: true }])
      : rest.concat(own.map(r => ({ ...r, enabled: false })));
    try { const d = await post('/api/settings', { watchlist: list }); settings.watchlist = d.settings.watchlist; renderWatch();
      note($('wlNote'), v ? (EN ? '✓ reported (watchlist, 30 min quiet time)' : '✓ wird gemeldet (Beobachtungsliste, 30 min Ruhezeit)') : (EN ? '✓ no longer reported' : '✓ wird nicht mehr gemeldet')); }
    catch (err) { note($('wlNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true); }
  });
  $('wlFetch').addEventListener('click', () => wlPost({ action: 'fetch' }, EN ? 'fetching …' : 'hole …'));
  $('wlFull').addEventListener('click', () => wlPost({ action: 'fetch', full: true }, EN ? 'fetching everything …' : 'hole alles neu …'));
  $('wlClear').addEventListener('click', () => { if (confirm(EN ? 'Remove the Wavelog key? The fetched QSOs are deleted from the Pi (your Wavelog stays untouched).' : 'Wavelog-Schlüssel entfernen? Die abgeholten QSOs werden vom Pi gelöscht (dein Wavelog bleibt unberührt).')) wlPost({ clear_key: true }, EN ? '✓ key removed' : '✓ Schlüssel entfernt'); });
  async function aftPost(body, okText) {
    try { const d = await post('/api/afutools', body); settings = d.settings; $('aftKey').value = ''; renderAft(); note($('aftNote'), okText);
      setTimeout(() => api('/api/settings').then(x => { settings = x; renderAft(); }).catch(() => {}), 6000); }
    catch (e) { note($('aftNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); }
  }
  // wie überall: gespeichert wird beim Ändern (Schlüssel beim Verlassen des Feldes oder mit Enter)
  const aftSave = () => { const b = { refresh: true }; if (Number($('aftKm').value)) b.km = Number($('aftKm').value);
    if ($('aftKey').value.trim()) b.api_key = $('aftKey').value.trim();
    aftPost(b, EN ? '✓ saved – the repeaters are fetched in a few seconds' : '✓ gespeichert – die Relais werden in ein paar Sekunden geholt'); };
  $('aftKm').addEventListener('change', aftSave);
  $('aftKey').addEventListener('change', () => { if ($('aftKey').value.trim()) aftSave(); });
  $('aftKey').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('aftKey').blur(); } });
  $('aftSpotsMin').addEventListener('change', () => aftPost({ spots_min: $('aftSpotsMin').value }, EN ? '✓ saved' : '✓ gespeichert'));
  $('aftSpotsNotify').addEventListener('change', async e => {     // Häkchen = Regel „Ereignis: seltene DX-Station“
    const on = e.target.checked, rest = (settings.watchlist || []).filter(r => !(r.type === 'event' && r.value === 'dx_rare'));
    const own = (settings.watchlist || []).filter(r => r.type === 'event' && r.value === 'dx_rare');
    const list = on ? rest.concat(own.length ? own.map(r => ({ ...r, enabled: true, mail: true })) : [{ type: 'event', value: 'dx_rare', label: EN ? 'Rare DX' : 'Seltene DX-Station', quiet_min: 30, mail: true, enabled: true }])
      : rest.concat(own.map(r => ({ ...r, enabled: false })));
    try { const d = await post('/api/settings', { watchlist: list }); settings.watchlist = d.settings.watchlist; renderWatch();
      note($('aftNote'), on ? (EN ? '✓ rare DX stations are reported (watchlist, 30 min quiet time per rule)' : '✓ seltene DX-Stationen werden gemeldet (Beobachtungsliste, 30 min Ruhezeit)') : (EN ? '✓ no longer reported' : '✓ wird nicht mehr gemeldet')); }
    catch (err) { note($('aftNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true); }
  });
  $('aftLosLoc').addEventListener('change', () => { const v = $('aftLosLoc').value.trim(); if (!v) return;   // nie zurückgeschrieben
    aftPost({ los_locator: v }, EN ? '✓ saved – the line of sight is recalculated over the next hour' : '✓ gespeichert – die Sichtlinie wird in der nächsten Stunde neu berechnet').then(() => { $('aftLosLoc').value = ''; }); });
  $('aftLosLoc').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('aftLosLoc').blur(); } });
  $('aftLosH').addEventListener('change', () => aftPost({ los_height: $('aftLosH').value }, EN ? '✓ saved – the line of sight is recalculated over the next hour' : '✓ gespeichert – die Sichtlinie wird in der nächsten Stunde neu berechnet'));
  $('aftLosClear').addEventListener('click', () => aftPost({ los_locator: '' }, EN ? '✓ precise location removed' : '✓ genauer Standort entfernt'));
  $('aftClear').addEventListener('click', () => { if (confirm(EN ? 'Remove the afu.tools key? The stored repeaters are deleted too.' : 'afu.tools-Schlüssel entfernen? Die gespeicherten Relais werden mit gelöscht.'))
    aftPost({ clear_key: true }, EN ? '✓ key removed' : '✓ Schlüssel entfernt'); });
  $('aftRefresh').addEventListener('click', async () => { note($('aftNote'), EN ? 'fetching …' : 'wird abgerufen …');
    try { const d = await post('/api/afutools/refresh', {}); settings = d.settings; renderAft(); note($('aftNote'), d.ok ? (EN ? '✓ fetched' : '✓ abgerufen') : (EN ? 'Error: ' : 'Fehler: ') + I18N.t(d.error || ''), !d.ok); }
    catch (e) { note($('aftNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(e.message), true); } });
  document.addEventListener('click', e => {               // Sichtlinie an der Trefferkarte: Geländeschnitt auf/zu
    const b = e.target.closest('[data-hlos]'); if (!b) return;
    const box = b.parentElement.querySelector('.los-hprof') || b.nextElementSibling;
    if (box.innerHTML) { box.innerHTML = ''; box.classList.remove('los-prof'); return; }
    box.classList.add('los-prof'); box.textContent = '…'; losProfile(box, b.dataset.hlos, Number(b.dataset.hz));
  });
  const ownRep = { list: [], offset: 0, per: 25 };
  // Sichtlinie zum Relais (afu.tools, 1.8.71): Kurzurteil als Knopf, Geländeschnitt als kleines Profil
  const LOS_UI = { frei: ['👁', 'frei', 'clear', 'los-frei'], verdeckt: ['⛰', 'verdeckt', 'blocked', 'los-zu'] };
  function losChip(x, attrs) {
    if (!x) return `<span class="muted" title="${EN ? 'not checked yet' : 'noch nicht geprüft'}">…</span>`;
    if (x.outside) return `<span class="muted" title="${EN ? 'outside Germany – no terrain model' : 'außerhalb Deutschlands – kein Höhenmodell'}">–</span>`;
    if (x.error) return `<span class="muted" title="${EN ? 'query failed, tried again later' : 'Abfrage fehlgeschlagen, später neu'}">?</span>`;
    const u = LOS_UI[x.urteil] || ['◐', x.urteil || '?', x.urteil || '?', 'los-knapp'];
    const tip = (x.text || '') + (x.engster && x.engster.luft != null ? ` · ${EN ? 'tightest point' : 'engster Punkt'} ${String(x.engster.km).replace('.', DS)} km, ${x.engster.luft >= 0 ? (EN ? 'clearance' : 'Luft') : (EN ? 'terrain above the line by' : 'Gelände über der Linie um')} ${String(Math.abs(Math.round(x.engster.luft)))} m` : '');
    return `<button type="button" class="btn btn-small los-chip ${u[3]}" ${attrs || ''} title="${esc(tip)}">${u[0]}<span class="los-lab"> ${EN ? u[2] : u[1]}</span></button>`;
  }
  async function losProfile(el, call, hz) {
    let d; try { d = await api(`/api/afutools/los?call=${encodeURIComponent(call)}&out_hz=${hz}`); } catch (e) { el.textContent = EN ? 'not available' : 'nicht verfügbar'; return; }
    const x = d.los;
    if (!x || !x.profil || !x.profil.length) { el.textContent = EN ? 'No terrain profile yet.' : 'Noch kein Geländeschnitt.'; return; }
    const P = x.profil.filter(p => p[0] != null && p[1] != null), W = 600, H = 170, pl = 38, pr = 8, pt = 10, pb = 22;
    const kmax = P[P.length - 1][0] || 1;
    const lo = Math.min(...P.map(p => Math.min(p[1], p[2] - (p[3] || 0)))), hi = Math.max(...P.map(p => Math.max(p[1], p[2])));
    const span = Math.max(20, hi - lo), y0 = lo - span * .05, y1 = hi + span * .08;
    const X = km => pl + (W - pl - pr) * km / kmax, Y = h => pt + (H - pt - pb) * (1 - (h - y0) / (y1 - y0));
    const terr = `M${X(0)},${Y(y0)} ` + P.map(p => `L${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(' ') + ` L${X(kmax)},${Y(y0)} Z`;
    const los = `M${X(P[0][0])},${Y(P[0][2])} L${X(kmax)},${Y(P[P.length - 1][2])}`;
    const fz = P.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)},${Y(p[2] - (p[3] || 0)).toFixed(1)}`).join(' ');
    const hit = P.filter(p => p[1] > p[2]).map(p => `<circle cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1]).toFixed(1)}" r="2.2" class="los-hit"/>`).join('');
    const tick = v => `<text x="${pl - 4}" y="${Y(v) + 3}" text-anchor="end">${Math.round(v)}</text><line x1="${pl}" x2="${W - pr}" y1="${Y(v)}" y2="${Y(v)}" class="los-grid"/>`;
    const st = Math.pow(10, Math.floor(Math.log10(span))) * (span / Math.pow(10, Math.floor(Math.log10(span))) > 5 ? 2 : 1);
    let ticks = ''; for (let v = Math.ceil(y0 / st) * st; v <= y1; v += st) ticks += tick(v);
    el.innerHTML = `<svg class="los-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${EN ? 'terrain profile' : 'Geländeschnitt'}">${ticks}`
      + `<path d="${terr}" class="los-terr"/><path d="${fz}" class="los-fz"/><path d="${los}" class="los-line"/>${hit}`
      + `<text x="${pl}" y="${H - 6}">${EN ? 'you' : 'du'} (${Math.round(x.h_start || 0)} m + ${String(x.h_von).replace('.', DS)} m)</text>`
      + `<text x="${W - pr}" y="${H - 6}" text-anchor="end" class="no-i18n">${esc(call)} (${Math.round(x.h_ziel || 0)} m + ${x.h_nach} m) · ${String(x.km).replace('.', DS)} km</text></svg>`
      + `<p class="hint">${losChip(x)} ${esc(x.text || '')}${x.mehr_m > 0 && x.urteil !== 'frei' ? ` ${EN ? 'Needed extra height' : 'Nötige Zusatzhöhe'}: ${Math.round(x.mehr_m) > 2000 ? (EN ? 'out of reach' : 'nicht erreichbar') : Math.round(x.mehr_m) + ' m'}.` : ''}</p>`
      + `<p class="hint los-legend"><span class="los-k los-k-line"></span>${EN ? 'line of sight' : 'Sichtlinie'} <span class="los-k los-k-fz"></span>${EN ? 'lower edge of the 1st Fresnel zone' : 'Unterkante 1. Fresnelzone'} <span class="los-k los-k-hit"></span>${EN ? 'terrain in the way' : 'Gelände im Weg'} · ${x.mhz ? String(x.mhz).replace('.', DS) + ' MHz' : ''}</p>`
      + `<small class="src-note muted">${aftSrc(d.attribution)}${x.vermerk ? ' · ' + esc(x.vermerk) : ''}${x.stand ? ' (' + esc(x.stand) + ')' : ''}</small>`;
  }
  const REP_MODE = m => /^FM$/i.test(m) ? 'fm' : /DMR|D-?STAR|C4FM|YSF|FUSION|M17|NXDN|TETRA|DV/i.test(m) ? 'dv' : null;
  async function loadOwnRep() {
    let d; try { d = await api('/api/afutools/repeaters'); } catch (e) { return; }
    ownRep.list = d.repeaters || [];
    const bands = [...new Set(ownRep.list.map(r => r.band).filter(Boolean))], cur = $('ownRepBand').value;
    $('ownRepBand').innerHTML = `<option value="">${EN ? 'all' : 'alle'}</option>` + bands.map(b => `<option>${esc(b)}</option>`).join('');
    if (bands.includes(cur)) $('ownRepBand').value = cur;
    $('ownRepMeta').textContent = d.fetched ? `· ${d.km} km · ${EN ? 'as of' : 'Stand'} ${fmtTime(d.fetched)}` : '';
    $('ownRepNote').textContent = d.tone_note ? I18N.t(d.tone_note) : '';
    ownRep.los = d.los || null;                              // Sichtlinie (1.8.71)
    document.querySelectorAll('.los-col').forEach(x => { x.hidden = !ownRep.los; });
    $('ownRepLos').hidden = !ownRep.los;
    if (ownRep.los) $('ownRepLos').innerHTML = (EN ? `Line of sight: ${ownRep.los.done} of ${ownRep.los.total} repeaters checked` : `Sichtlinie: ${ownRep.los.done} von ${ownRep.los.total} Relais geprüft`)
      + (ownRep.los.done < ownRep.los.total ? (EN ? ' (15 per quarter hour)' : ' (15 je Viertelstunde)') : '')
      + ` · ${EN ? 'your antenna' : 'deine Antenne'} ${String(ownRep.los.height).replace('.', DS)} m, ${EN ? 'repeater' : 'Relais'} ${ownRep.los.rep_height} m${ownRep.los.precise ? '' : (EN ? ' · from the centre of your locator square' : ' · ab der Mitte deines Locator-Felds')}. `
      + (EN ? 'Tap the symbol for the terrain profile.' : 'Symbol antippen für den Geländeschnitt.')
      + (ownRep.los.attribution ? `<br><small class="src-note">${aftSrc(ownRep.los.attribution)} · © GeoBasis-DE / BKG</small>` : '');
    $('ownRepSrc').innerHTML = aftSrc(d.attribution);
    renderOwnRep();
  }
  function renderOwnRep() {
    const b = $('ownRepBand').value, l = ownRep.list.filter(r => !b || r.band === b), total = l.length;
    if (ownRep.offset >= total) ownRep.offset = 0;
    $('ownRepList').innerHTML = l.slice(ownRep.offset, ownRep.offset + ownRep.per).map((r, i) => {
      const m = REP_MODE(r.mode), can = m && r.in_band && !r.own;
      return `<tr><td><b class="no-i18n">${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.call)}</a>` : esc(r.call)}</b><small class="muted rep-m no-i18n">${esc(r.qth || '')}${r.km != null ? ' · ' + String(r.km).replace('.', DS) + ' km' : ''}${r.tone_hz ? ' · ' + String(r.tone_hz).replace('.', DS) + ' Hz' : ''}</small></td><td class="no-i18n">${esc(r.qth || '–')}</td>`
        + `<td class="mono-num">${(r.out_hz / 1e6).toFixed(4).replace('.', DS)}</td><td>${esc(r.mode)}</td><td class="mono-num">${r.tone_hz ? String(r.tone_hz).replace('.', DS) + ' Hz' : '–'}</td>`
        + `<td class="mono-num">${r.km != null ? String(r.km).replace('.', DS) + ' km' : '–'}</td>`
        + (ownRep.los ? `<td>${losChip(r.los, `data-los="${ownRep.offset + i}"`)}</td>` : '')
        + `<td>${r.own ? `<span class="muted">★ ${EN ? 'added' : 'übernommen'}</span>` : can ? `<button type="button" class="btn btn-small" data-rep="${ownRep.offset + i}">★ ${EN ? 'add' : 'übernehmen'}</button>`
          : `<span class="muted" title="${!r.in_band ? (EN ? 'outside the band plan' : 'außerhalb des Bandplans') : (EN ? 'mode cannot be scanned' : 'Betriebsart nicht scanbar')}">–</span>`}</td></tr>`;
    }).join('') || `<tr><td colspan="7" class="muted">${EN ? 'No repeaters.' : 'Keine Relais.'}</td></tr>`;
    const a = total ? ownRep.offset + 1 : 0, z = Math.min(total, ownRep.offset + ownRep.per);
    $('ownRepPos').textContent = EN ? `${a}–${z} of ${total}` : `${a}–${z} von ${total}`;
    $('ownRepPrev').disabled = ownRep.offset === 0; $('ownRepNext').disabled = z >= total;
    $('ownRepList').querySelectorAll('[data-los]').forEach(btn => btn.addEventListener('click', () => {   // Geländeschnitt aufklappen
      const tr = btn.closest('tr'), nx = tr.nextElementSibling;
      if (nx && nx.classList.contains('los-row')) { nx.remove(); return; }
      const r = l[Number(btn.dataset.los)], row = document.createElement('tr'); row.className = 'los-row';
      row.innerHTML = `<td colspan="8"><div class="los-prof">…</div></td>`; tr.after(row);
      losProfile(row.querySelector('.los-prof'), r.call, r.out_hz);
    }));
    $('ownRepList').querySelectorAll('[data-rep]').forEach(btn => btn.addEventListener('click', async () => {
      const r = l[Number(btn.dataset.rep)];
      const name = `${r.call} ${r.qth || ''}`.trim().slice(0, 24);
      const items = (settings.own_frequencies || []).concat([{ name, mhz: (r.out_hz / 1e6).toFixed(4), mode: REP_MODE(r.mode) }]);
      if (await saveOwn(items, EN ? `✓ ${r.call} added – switch it on under Scan → Bands & modes` : `✓ ${r.call} übernommen – unter Scan → Bänder & Betriebsarten einschalten`)) loadOwnRep();
    }));
  }
  $('ownRepBand').addEventListener('change', () => { ownRep.offset = 0; renderOwnRep(); });
  $('ownRepPrev').addEventListener('click', () => { ownRep.offset = Math.max(0, ownRep.offset - ownRep.per); renderOwnRep(); });
  $('ownRepNext').addEventListener('click', () => { ownRep.offset += ownRep.per; renderOwnRep(); });

  function renderWatch() {
    const list = (settings && settings.watchlist) || [], ev = (settings && settings.watch_events) || {};
    if (!$('wEvent').options.length) $('wEvent').innerHTML = Object.entries(ev).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('');
    const wb = (settings && settings.watch_bands) || [];
    if ($('wBand').options.length !== wb.length + 1)
      $('wBand').innerHTML = `<option value="all">${EN ? 'all bands with FT8/FT4' : 'alle Bänder mit FT8/FT4'}</option>` + wb.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join('');
    $('watchList').innerHTML = list.length ? `<table class="table watch-table"><tbody>${list.map((r, i) => {
      const what = r.type === 'event' ? (ev[r.value] || r.value) : r.type === 'freq' ? `${r.value} MHz ±${r.tolerance_khz} kHz` : r.type === 'dx' ? `≥ ${r.value} km` : r.type === 'band_open' ? bandOpenWhat(r) : r.value;
      const title = r.label || (r.type === 'band_open' ? (EN ? 'Band opening · ' : 'Bandöffnung · ') + (r.value === 'all' ? (EN ? 'all bands' : 'alle Bänder') : r.value) : what);
      return `<tr><td><label class="check"><input type="checkbox" data-wi="${i}" ${r.enabled ? 'checked' : ''}> <b>${esc(title)}</b></label>
        <small class="muted">${esc(r.type === 'band_open' && EN ? 'Band opening' : W_TYPES[r.type] || r.type)}: ${esc(what)}${r.mail ? ' · Mail/Push' : ''}${r.type === 'band_open' ? '' : ` · Ruhe ${r.quiet_min} min`}</small></td>
        <td><button type="button" class="btn btn-small btn-danger" data-wdel="${i}">✕</button></td></tr>`; }).join('')}</tbody></table>`
      : '<p class="muted">Noch keine Beobachtungen.</p>';
    $('watchList').querySelectorAll('[data-wi]').forEach(cb => cb.addEventListener('change', () => { const l = [...settings.watchlist]; l[cb.dataset.wi] = { ...l[cb.dataset.wi], enabled: cb.checked }; saveWatch(l); }));
    $('watchList').querySelectorAll('[data-wdel]').forEach(b => b.addEventListener('click', () => { const l = [...settings.watchlist]; l.splice(Number(b.dataset.wdel), 1); saveWatch(l); }));
  }
  async function saveWatch(list, okText) {
    try { const d = await post('/api/settings', { watchlist: list }); settings.watchlist = d.settings.watchlist; renderWatch(); note($('watchNote'), okText || '✓ gespeichert'); return true; }
    catch (e) { note($('watchNote'), 'Fehler: ' + e.message, true); return false; }
  }
  function wTypeChanged() {
    const t = $('wType').value;
    const bo = t === 'band_open';
    $('wEvWrap').hidden = t !== 'event'; $('wValWrap').hidden = t === 'event' || bo; $('wTolWrap').hidden = t !== 'freq';
    ['wBandWrap', 'wMinWrap', 'wQuietHWrap', 'wDxWrap', 'wBandHint'].forEach(id => { $(id).hidden = !bo; });
    $('wQuietWrap').hidden = bo;
    $('wValue').placeholder = { freq: '439.400', call: 'DL1ABC oder DL*', dx: '2000', traffic: 'A9 oder Nürnberg', mesh_node: 'DB0FRK* oder Tom*', mesh_text: 'z. B. QRV' }[t] || '';
  }
  $('wType').addEventListener('change', wTypeChanged); wTypeChanged();
  $('wAdd').addEventListener('click', async () => {
    const t = $('wType').value;
    const rule = { type: t, value: t === 'event' ? $('wEvent').value : $('wValue').value.trim(), label: $('wLabel').value.trim(),
                   tolerance_khz: Number($('wTol').value) || 5, quiet_min: Number($('wQuiet').value) || 0, mail: $('wMail').checked, enabled: true };
    if (t === 'band_open') Object.assign(rule, { value: $('wBand').value || 'all', min_calls: Number($('wMin').value) || 5,
                                                 quiet_h: Number($('wQuietH').value) || 2, dx_km: Number($('wDx').value) || 0, quiet_min: 0 });
    if (await saveWatch([...(settings.watchlist || []), rule], '✓ Beobachtung hinzugefügt')) { $('wValue').value = ''; $('wLabel').value = ''; }
  });

  // ---------- System: Zustand (alle 60 s, startet auf dem Pi einige Prozesse) ----------
  function cleanupStatus() {
    const a = cleanupState.auto, dk = cleanupState.disk;
    const t = (a ? (EN ? `automatic: older than ${a} days` : `automatisch: älter als ${a} Tage`) : (EN ? 'automatic off' : 'automatisch aus'))
      + (dk ? (EN ? ` · ${Math.round(dk.used_pct)} % used` : ` · ${Math.round(dk.used_pct)} % belegt`) : '');
    cardStatus('panel-cleanup', t, !!dk && dk.used_pct >= 85);
  }
  let sysTimeSync = null;
  async function loadSystem() {
    let s; try { s = await api('/api/system'); } catch (e) { $('sysStamp').textContent = EN ? 'no connection – values may be old' : 'keine Verbindung – Werte evtl. alt'; return; }
    sysTimeSync = s.time_sync;
    $('sysStamp').textContent = (EN ? 'As of ' : 'Stand ') + tfmt(Date.now() / 1000, { date: false, sec: true }) + (EN ? ' · updates every 30 s' : ' · aktualisiert sich alle 30 s');
    const tiles = [], warn = [];
    const tile = (val, label, cls = '') => tiles.push(`<div class="stat ${cls}"><b>${val}</b><span>${label}</span></div>`);
    const d = s.disk; const dcls = d.used_pct >= 95 ? 'bad' : d.used_pct >= 85 ? 'warn' : '';
    cleanupState.disk = d; cleanupStatus();
    tile(`${d.free_gb} GB`, `frei von ${d.total_gb} GB (${d.used_pct} % belegt)`, dcls);
    if (dcls) warn.push(d.used_pct >= 95 ? 'Speicherkarte fast voll – keine neuen Scans und Überflüge, bis wieder Platz ist.' : 'Speicherkarte wird voll – alte Treffer aufräumen oder automatisch löschen lassen.');
    tile(`${s.recordings.gb} GB`, `Aufnahmen (${s.recordings.files} Dateien)`);
    if (s.sat_raw.files) { tile(`${s.sat_raw.files}`, `abgebrochene Überflüge (${s.sat_raw.mb} MB)`, 'warn'); warn.push('Abgebrochene Überflüge liegen noch als Rohdaten vor – retten per SSH: cd ~/HesperosDX && python3 bin/sat_recover.py (sonst nach 48 h gelöscht)'); }
    if (s.throttled) {
      const t = s.throttled; const now = t.now, ever = t.since_boot;
      tile(now ? 'gedrosselt' : ever ? 'war gedrosselt' : 'nein', 'Drosselung / Unterspannung', now ? 'bad' : ever ? 'warn' : '');
      if (t.undervoltage) warn.push('Unterspannung erkannt – Netzteil prüfen (der RTL-Stick zieht zusätzlich Strom).');
    }
    if (s.time_sync != null) { tile(s.time_sync ? 'ja' : 'nein', 'Uhr synchron (NTP)', s.time_sync ? '' : 'bad'); if (!s.time_sync) warn.push('Die Uhr des Pi ist nicht synchron – Satellitenzeiten und Doppler werden ungenau.'); }
    // Speichergrenzen der Dienste (1.8.201): wirken nur mit der Speicherverwaltung des Kernels – Raspberry Pi OS schaltet sie ab
    const ml = s.memlimit;
    if (ml && (ml.active || ml.disabled_by_boot || ml.in_cmdline)) {
      tile(ml.active ? (EN ? 'on' : 'aktiv') : ml.pending ? (EN ? 'after restart' : 'nach Neustart') : (EN ? 'off' : 'aus'),
           EN ? 'Memory limits of the services' : 'Speichergrenzen der Dienste', ml.active ? '' : 'warn');
      if (ml.ignored) warn.push(EN ? 'The kernel ignores cgroup_enable=memory – the services’ memory limits have no effect. Please send the diagnostics.' : 'Der Kernel übergeht cgroup_enable=memory – die Speichergrenzen der Dienste wirken nicht. Bitte die Diagnose schicken.');
      else if (!ml.active && !ml.pending) warn.push(EN ? 'The kernel’s memory control is off – the services’ memory limits have no effect; the next update enters it.' : 'Die Speicherverwaltung des Kernels ist aus – die Speichergrenzen der Dienste wirken nicht; das nächste Update trägt sie ein.');
    }
    const svc = s.services || {};
    // die PMSDR-Steuerung steht unter System → Dienste (mit „Neu starten“), nicht hier
    for (const [u, st] of Object.entries(svc)) { if (u === 'pmsdr-control') continue; tile(st === 'active' ? 'läuft' : st, u, st === 'active' ? '' : 'warn'); }
    // Systemlaufwerk: Schreiblast (verschleißt SD-Karten) und wo der Swap liegt
    const sto = s.storage;
    if (sto && sto.disk) {
      const gb = mb => mb == null ? '–' : mb >= 1024 ? (mb / 1024).toFixed(1).replace('.', DS) + ' GB' : Math.round(mb) + ' MB';
      const days = sto.written_since ? Math.max(1, Math.min(7, (Date.now() / 1000 - sto.written_since) / 86400)) : null;
      const perDay = sto.written_7d_mb != null && days ? sto.written_7d_mb / days : null;
      const sd = sto.kind === 'SD-Karte';
      const wr = (sto.writers_24h || []).filter(x => x[1] >= 1).map(x => `${esc(x[0])} ${gb(x[1])}`).join(' · ');
      tile(gb(sto.written_24h_mb), `geschrieben in 24 h · ${sto.kind}${perDay != null && days >= 2 ? ` (Ø ${gb(perDay)}/Tag)` : ''}${wr ? `<br><small>${EN ? 'of which' : 'davon'}: ${wr}</small>` : ''}`,
           sd && sto.written_24h_mb > 20480 ? 'warn' : '');
      // 1.8.192: Summe über die Lebenszeit der Karte (je Tag gemerkt, zwei Jahre), letzte 30 Tage als Balken
      const lf = sto.life || {};
      if (lf.total_mb != null && lf.days) {
        const l30 = lf.last30 || [], mx = Math.max(1, ...l30.map(x => x[1])), bw = 120 / Math.max(1, l30.length);
        const bars = l30.length > 1 ? `<svg class="sys-bars" viewBox="0 0 120 22" width="120" height="22" role="img" aria-label="${EN ? 'written per day' : 'geschrieben je Tag'}">`
          + l30.map((x, i) => `<rect x="${(i * bw + .5).toFixed(1)}" y="${(22 - Math.max(1, x[1] / mx * 21)).toFixed(1)}" width="${Math.max(1, bw - 1).toFixed(1)}" height="${Math.max(1, x[1] / mx * 21).toFixed(1)}"><title>${esc(x[0])}: ${gb(x[1])}</title></rect>`).join('') + '</svg>' : '';
        const cap = sto.card && sto.card.size_gb ? lf.total_mb / 1024 / sto.card.size_gb : null;
        tile(gb(lf.total_mb), `${EN ? 'written since' : 'geschrieben seit'} ${esc(EN ? lf.since : lf.since.split('-').reverse().join('.'))} (${lf.days} ${EN ? 'days' : 'Tage'}, Ø ${gb(lf.total_mb / lf.days)}/${EN ? 'day' : 'Tag'})${cap != null && cap >= 0.1 ? `<br><small>${EN ? 'that is' : 'das ist'} ${cap.toFixed(1).replace('.', DS)} × ${EN ? 'the card size' : 'die Kartengröße'}</small>` : ''}${bars ? '<br>' + bars : ''}`, '');
      }
      // Speicherkarte: Typ, Datum, Fehler des Dateisystems, Verschleiß (wenn sie ihn meldet)
      const cd = sto.card || {};
      if (cd.name || cd.size_gb) {
        const wear = cd.life_pct != null ? `${cd.life_pct} % ${EN ? 'used' : 'verbraucht'}` : cd.pre_eol ? `${EN ? 'reserve' : 'Reserve'}: ${['', EN ? 'normal' : 'normal', EN ? 'low' : 'knapp', EN ? 'used up' : 'aufgebraucht'][cd.pre_eol] || cd.pre_eol}` : '';
        const bad = (cd.pre_eol || 0) >= 2 || (cd.life_pct || 0) >= 80;
        tile(`${esc(cd.name || '?')}${cd.size_gb ? ` · ${String(cd.size_gb).replace('.', DS)} GB` : ''}`,
          `${EN ? 'memory card' : 'Speicherkarte'}${cd.date ? ` · ${EN ? 'made' : 'hergestellt'} ${esc(cd.date)}` : ''}${cd.fs_errors != null ? ` · ${EN ? 'file system errors' : 'Fehler im Dateisystem'}: ${cd.fs_errors}` : ''}${wear ? `<br><small>${esc(wear)}</small>` : `<br><small>${EN ? 'the card reports no wear level (normal for SD cards)' : 'Verschleiß meldet die Karte nicht (bei SD-Karten üblich)'}</small>`}`,
          bad ? 'bad' : cd.fs_errors ? 'warn' : '');
        if (bad) warn.push(EN ? 'The memory card reports wear – download a backup and replace the card.' : 'Die Speicherkarte meldet Verschleiß – Sicherung herunterladen und die Karte tauschen.');
      }
      const swOn = (sto.swap || []).filter(x => !x.zram).map(x => x.name);
      const swZ = (sto.swap || []).some(x => x.zram);
      tile(swZ && swOn.length ? 'zram + Datei' : swZ ? 'zram' : swOn.length ? (sd ? 'SD-Karte' : 'Laufwerk') : 'keiner', swZ && swOn.length ? 'Swap: zuerst im RAM, Datei nur als Reserve' : 'Swap liegt in', sd && swOn.length && !swZ ? 'warn' : '');
      if (sd && swOn.length && !swZ) warn.push('Der Swap liegt auf der SD-Karte – jedes Auslagern schreibt auf die Karte und verschleißt sie. zram (komprimierter Swap im Arbeitsspeicher) schont sie; Anleitung im README unter „SD card or SSD“.');
    }
    const v = s.version || {};
    tile(`${v.version}${v.commit ? ' <small class="muted">' + v.commit + '</small>' : ''}`, v.newer ? `Version – neu: ${v.latest}` : 'Version', v.newer ? 'warn' : '');
    if (v.newer) warn.push(`Neue Version ${v.latest} verfügbar – „Jetzt aktualisieren“ oder auf dem Pi: bin/update.sh`);
    loadUpdate();
    $('sysGrid').innerHTML = tiles.join('');
    $('sysNote').innerHTML = warn.map(w => `<span>${esc(w)}</span>`).join(' ');
    $('sysNote').classList.toggle('warn-text', warn.length > 0);
  }
  // ---------- WLAN: Zustand, Ausweich-WLANs, Ausfälle (bin/netheal.py) ----------
  async function loadWifi() {
    let d; try { d = await api('/api/wifi'); } catch (e) { return; }
    $('panel-wifi').hidden = !d.iface;
    if (!d.iface) return;
    const bars = v => v == null ? '' : v >= -55 ? '▂▄▆█' : v >= -65 ? '▂▄▆' : v >= -75 ? '▂▄' : '▂';
    $('wifiNow').textContent = d.cable ? (EN ? '· network cable in use' : '· Netzwerkkabel aktiv')
      : d.connected ? `· ${d.ssid || '?'} · ${d.dbm ?? '?'} dBm ${bars(d.dbm)}` : (EN ? '· not connected' : '· nicht verbunden');
    cardStatus('panel-wifi', '', !d.cable && (!d.connected || (d.dbm != null && d.dbm < -80)));
    // WLAN-Adapter (1.8.101): intern / USB-Stick, welcher benutzt wird
    const ads = d.adapters || [];
    $('wifiAdapters').innerHTML = ads.map(a => `<div class="sto-drive"><span><b>${a.usb ? (EN ? 'USB Wi-Fi stick' : 'WLAN-Stick (USB)') : (EN ? 'internal Wi-Fi' : 'internes WLAN')}</b>`
      + ` <small class="muted no-i18n">${esc(a.iface)}${a.model ? ' · ' + esc(a.model) : ''}${a.driver ? ' · ' + esc(a.driver) : ''}</small></span> `
      + (a.connected ? `<span class="ok no-i18n">${esc(a.ssid || '?')} · ${a.dbm ?? '?'} dBm ${bars(a.dbm)}</span>` : `<span class="muted">${EN ? 'not connected' : 'nicht verbunden'}</span>`) + '</div>').join('');
    if (document.activeElement !== $('wifiAdapterMode')) $('wifiAdapterMode').value = d.adapter_mode || 'both';
    $('wifiAdapterMode').closest('label').hidden = ads.length < 2 && (d.adapter_mode || 'both') === 'both';
    const nets = d.networks || [];
    $('wifiNets').innerHTML = nets.map(n => `<tr><td class="no-i18n"><b>${esc(n.ssid || n.name)}</b>${n.active ? ` <span class="ok">${EN ? 'connected' : 'verbunden'}</span>` : ''}</td>`
      + `<td>${n.fallback ? (EN ? 'fallback' : 'Ausweich') : (EN ? 'main Wi-Fi' : 'Haupt-WLAN')}</td>`
      + `<td>${n.fallback ? `<button type="button" class="btn btn-small btn-danger" data-wifirm="${esc(n.name)}">${EN ? 'Remove' : 'Entfernen'}</button>` : ''}</td></tr>`).join('')
      || `<tr><td colspan="3" class="muted">${d.helper ? '–' : (EN ? 'Not available yet – install the update once.' : 'Noch nicht verfügbar – einmal das Update einspielen.')}</td></tr>`;
    const fmt = t => tfmt(t, { date: true });
    const bl = d.blips ? `<div class="muted">${EN ? `Short dropouts today: ${d.blips.n} (last ${tfmt(d.blips.last, { date: false })}) – under 2 min, not reported` : `Kurze Aussetzer heute: ${d.blips.n} (zuletzt ${tfmt(d.blips.last, { date: false })}) – unter 2 min, ohne Meldung`}</div>` : '';
    // gespeichert wird der deutsche Text – auf Englisch übersetzen (1.8.111)
    const FIX_EN = { 'von selbst wieder verbunden': 'reconnected by itself', 'neu verbunden': 'reconnected',
                     'WLAN aus- und wieder eingeschaltet': 'Wi-Fi switched off and on', 'Netzwerkdienst neu gestartet': 'network service restarted',
                     'WLAN-Treiber neu geladen': 'Wi-Fi driver reloaded' };
    const fixTxt = t => EN ? (FIX_EN[t] || t) : t;
    $('wifiLog').innerHTML = ((d.log || []).length ? (d.log || []).map(x => `<div>${fmt(x.from)} · ${x.minutes} min · ${esc(fixTxt(x.fixed_by))}</div>`).join('')
      : (EN ? 'No outage recorded.' : 'Kein Ausfall aufgezeichnet.')) + bl;
  }
  $('wifiAdapterMode').addEventListener('change', async () => {
    try { await post('/api/wifi/adapter', { mode: $('wifiAdapterMode').value });
          note($('wifiAdapterNote'), EN ? '✓ saved – switches within a minute' : '✓ gespeichert – wird innerhalb einer Minute umgestellt'); setTimeout(loadWifi, 70000); }
    catch (e) { note($('wifiAdapterNote'), 'Fehler: ' + e.message, true); }
  });
  $('wifiNets').addEventListener('click', async e => {
    const b = e.target.closest('[data-wifirm]'); if (!b) return;
    if (!confirm((EN ? 'Remove fallback Wi-Fi ' : 'Ausweich-WLAN entfernen: ') + b.dataset.wifirm.replace(/^hsp-/, '') + '?')) return;
    try { await post('/api/wifi/remove', { name: b.dataset.wifirm }); note($('wifiNote'), EN ? '✓ removed' : '✓ entfernt'); loadWifi(); }
    catch (ex) { note($('wifiNote'), 'Fehler: ' + ex.message, true); }
  });
  $('wifiAdd').addEventListener('click', async () => {
    note($('wifiNote'), EN ? 'adding …' : 'lege an …');
    try { await post('/api/wifi/add', { ssid: $('wifiSsid').value.trim(), psk: $('wifiPsk').value }); $('wifiPsk').value = ''; note($('wifiNote'), EN ? '✓ added' : '✓ angelegt'); loadWifi(); }
    catch (ex) { note($('wifiNote'), 'Fehler: ' + ex.message, true); }
  });
  $('wifiScan').addEventListener('click', async () => {
    note($('wifiNote'), EN ? 'searching …' : 'suche …');
    const box = $('wifiSeenList'); box.hidden = true;
    try { const d = await api('/api/wifi/scan'); const vis = d.visible || [];
      $('wifiSeen').innerHTML = vis.map(v => `<option value="${esc(v.ssid)}">${v.signal ?? ''} %</option>`).join('');
      // sichtbare Liste zum Antippen – die Vorschlagsliste am Eingabefeld zeigen Firefox und viele Handys erst beim Tippen
      box.innerHTML = vis.map(v => `<button type="button" data-ssid="${esc(v.ssid)}" data-open="${v.security ? '' : '1'}"><span><b class="no-i18n">${esc(v.ssid)}</b>${v.known ? ` <small>· ${EN ? 'known' : 'bekannt'}</small>` : ''}</span>`
        + `<small>${v.signal ?? '?'} % · ${v.security ? esc(v.security) : (EN ? 'open' : 'offen')}</small></button>`).join('');
      box.hidden = !vis.length;
      if (d.error) note($('wifiNote'), (EN ? 'Search failed: ' : 'Suche fehlgeschlagen: ') + d.error, true);
      else note($('wifiNote'), vis.length ? (EN ? `${vis.length} networks found – tap one` : `${vis.length} Netze gefunden – eines antippen`) : (EN ? 'no networks in range' : 'keine Netze in Reichweite'));
    } catch (ex) { note($('wifiNote'), 'Fehler: ' + ex.message, true); }
  });
  $('wifiSeenList').addEventListener('click', e => {
    const b = e.target.closest('[data-ssid]'); if (!b) return;
    $('wifiSsid').value = b.dataset.ssid;
    $('wifiSeenList').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
    if (b.dataset.open) { $('wifiPsk').value = ''; note($('wifiNote'), EN ? 'Open network – no password needed, press “Add”' : 'Offenes Netz – kein Passwort nötig, „Hinzufügen“ drücken'); }
    else { $('wifiPsk').focus(); note($('wifiNote'), EN ? 'Enter the password, then “Add”' : 'Passwort eingeben, dann „Hinzufügen“'); }
  });

  // ---------- Update per git (bin/update.sh über den Dienst hesperosdx-update) ----------
  let updTimer = null;
  // Neue Version auffällig zeigen (1.8.34): Knopf im Seitenkopf auf jeder Seite, großer Kasten in der Update-Karte
  function showNewVersion(latest, cur) {
    $('updatePill').hidden = !latest;
    $('updatePillVer').textContent = latest || '';
    $('updatePill').title = latest ? (EN ? `New version ${latest} available – go to the update` : `Neue Version ${latest} verfügbar – zum Update`) : '';
    $('updBanner').hidden = !latest;
    $('updBannerTitle').textContent = latest ? (EN ? `⬆ New version ${latest} available` : `⬆ Neue Version ${latest} verfügbar`) : '';
    $('updBannerSub').textContent = latest ? (EN ? `Installed: ${cur} – "Update now" below fetches it.` : `Installiert ist ${cur} – „Jetzt aktualisieren“ darunter holt sie.`) : '';
  }
  $('updatePill').addEventListener('click', () => { showView('system'); setTimeout(() => scrollToPanel($('panel-update')), 100); });
  setTimeout(() => loadUpdate(), 4000);                                 // auch ohne den Reiter System: Knopf im Kopf
  setInterval(() => { if (document.visibilityState === 'visible') loadUpdate(); }, 30 * 60 * 1000);
  async function loadUpdate(check) {
    let d; try { d = await api('/api/update' + (check ? '?check=1' : '')); } catch (e) { return; }
    $('panel-update').hidden = !d.git;
    const newer = !!d.newer;
    $('updVer').textContent = d.version || '–';
    $('updNew').textContent = newer ? (EN ? `· new: ${d.latest}` : `· neu: ${d.latest}`) : (d.latest ? (EN ? '· up to date' : '· aktuell') : '');
    showNewVersion(newer && !d.running ? d.latest : null, d.version);
    // neueste Version ist schon da: Knopf sperren – nicht, wenn die Prüfung gerade schiefging (Stand dann unsicher)
    const upToDate = !!d.latest && !newer && !d.check_error;
    $('updRun').disabled = d.running || !d.unit || upToDate;
    $('updRun').textContent = d.running ? (EN ? 'Update running …' : 'Update läuft …') : newer ? (EN ? `Update now to ${d.latest}` : `Jetzt aktualisieren auf ${d.latest}`)
      : upToDate ? (EN ? 'Up to date' : 'Aktuell') : (EN ? 'Update now' : 'Jetzt aktualisieren');
    const when = d.checked ? tfmt(d.checked, { date: true, year: true }) : null;
    $('updChecked').textContent = when ? (EN ? `Last checked: ${when}` : `Zuletzt geprüft: ${when}`) + (d.check_error ? (EN ? ` – failed (${d.check_error})` : ` – fehlgeschlagen (${d.check_error})`) : '')
      : (EN ? 'Not checked yet.' : 'Noch nicht geprüft.');
    if (!document.activeElement || document.activeElement.id !== 'updDays') $('updDays').value = String(d.check_days ?? 1);
    const hint = $('updHint'); if (hint.dataset.base == null) hint.dataset.base = hint.textContent;
    hint.textContent = !d.unit ? (EN ? 'Run bin/update.sh once by SSH – afterwards updates work from here.' : 'Einmal per SSH bin/update.sh ausführen – danach geht das Update hier.')
      : d.check_error && d.fail_since ? (EN ? `GitHub has not been reachable since ${tfmt(d.fail_since, { date: true })} – updating is still possible, it fetches by git.` : `GitHub ist seit ${tfmt(d.fail_since, { date: true })} nicht erreichbar – aktualisieren geht trotzdem, es holt per git.`) : hint.dataset.base;
    $('updLog').hidden = !d.log; $('updLog').textContent = d.log || '';
    $('updLog').scrollTop = $('updLog').scrollHeight;
    clearTimeout(updTimer);
    if (d.running) updTimer = setTimeout(() => loadUpdate(), 3000);
    return d;
  }
  $('updRun').addEventListener('click', async () => {
    if (!confirm(EN ? 'Update now? The dashboard restarts afterwards.' : 'Jetzt aktualisieren? Das Dashboard startet danach neu.')) return;
    try { await post('/api/update', {}); toast(EN ? 'Update started' : 'Update gestartet'); setTimeout(() => loadUpdate(), 1500); }
    catch (e) { toast(e.message, 6000); }
  });
  $('updCheck').addEventListener('click', async () => {
    note($('updNote'), EN ? 'checking …' : 'prüfe …');
    const d = await loadUpdate(true);
    if (!d) return note($('updNote'), EN ? 'Check failed' : 'Prüfung fehlgeschlagen', true);
    if (d.check_error) note($('updNote'), (EN ? 'GitHub not reachable: ' : 'GitHub nicht erreichbar: ') + d.check_error, true);
    else if (d.newer) note($('updNote'), '');                         // steht groß im Kasten darüber
    else note($('updNote'), EN ? `No newer version – ${d.version} is up to date` : `Keine neuere Version – ${d.version} ist aktuell`);
  });
  $('updDays').addEventListener('change', async () => {
    try { await post('/api/update/settings', { check_days: Number($('updDays').value) }); note($('updNote'), EN ? '✓ saved' : '✓ gespeichert'); }
    catch (e) { note($('updNote'), 'Fehler: ' + e.message, true); }
  });

  // ---------- Antennen-Profile (bin/antennas.py) ----------
  var antData = { profiles: [], current: {} };   // var: Zeitpläne lesen sie schon beim ersten Zeichnen
  const antRange = p => (p.fmin != null && p.fmax != null) ? `${String(p.fmin).replace('.', DS)}–${String(p.fmax).replace('.', DS)}` : '';
  function renderAntProfiles() {
    $('antCount').textContent = antData.profiles.length ? (EN ? `${antData.profiles.length} ${antData.profiles.length === 1 ? 'profile' : 'profiles'}` : `${antData.profiles.length} ${antData.profiles.length === 1 ? 'Profil' : 'Profile'}`) : '';
    $('antRows').innerHTML = antData.profiles.map((p, i) => `<tr data-i="${i}">
      <td data-l="Name"><input type="text" data-k="name" value="${esc(p.name)}" maxlength="60"></td>
      <td data-l="${EN ? 'valid for (MHz)' : 'gilt für (MHz)'}"><input type="text" data-k="range" value="${esc(antRange(p))}" placeholder="z. B. 137–150"></td>
      <td data-l="${EN ? 'Direction (°)' : 'Richtung (°)'}"><input type="number" data-k="az" value="${p.az ?? ''}" min="0" max="360" placeholder="rund"></td>
      <td data-l="${EN ? 'Beamwidth (°)' : 'Öffnung (°)'}"><input type="number" data-k="bw" value="${p.bw ?? ''}" min="10" max="360"></td>
      <td data-l="${EN ? 'Elevation (°)' : 'Erhebung (°)'}"><input type="number" data-k="el" value="${p.el ?? ''}" min="0" max="90"></td>
      <td><button type="button" class="btn btn-small btn-danger" data-del="${i}" title="Profil löschen">✕</button></td></tr>`).join('')
      || '<tr><td colspan="6" class="muted">Noch keine Antenne angelegt.</td></tr>';
    const opts = (sel, cur) => { sel.innerHTML = `<option value="auto">${EN ? 'automatic by band' : 'automatisch nach Band'}</option>`
      + antData.profiles.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.fmin != null ? ' · ' + antRange(p) + ' MHz' : ''}${p.az != null ? ' · ' + p.az + '°' : ''}</option>`).join('');
      sel.value = antData.profiles.some(p => p.id === cur) ? cur : 'auto'; };
    // 1.8.277: am Empfänger fest eingetragene Antenne gilt überall – die Auswahl im Scan-Kasten und in Live zeigt sie
    const at = antData.at || {}, act = (settings && settings.active_device) || 'rtlsdr';
    opts($('antQuick'), (act === 'pmsdr' ? (at.pmsdr !== 'none' && at.pmsdr) : at.rtlsdr) || antData.current.scan);
    opts($('liveAnt'), at.rtlsdr || antData.current.live);
    $('antQuick').closest('.ant-quick').querySelector('span').textContent = act === 'auto' ? (EN ? 'Antenna on the stick' : 'Antenne am Stick') : (EN ? 'Antenna' : 'Antenne');
    const list = antData.profiles.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.fmin != null ? ' · ' + antRange(p) + ' MHz' : ''}</option>`).join('');
    $('antAt').hidden = !antData.profiles.length;
    if (document.activeElement !== $('antAtStick')) { $('antAtStick').innerHTML = `<option value="">${EN ? 'as chosen in the scan box and Live' : 'wie im Scan-Kasten und in Live gewählt'}</option>` + list; $('antAtStick').value = at.rtlsdr || ''; }
    if (document.activeElement !== $('antAtPmsdr')) { $('antAtPmsdr').innerHTML = `<option value="">${EN ? 'a shortwave antenna (default)' : 'eine Kurzwellenantenne (Vorgabe)'}</option><option value="none">${EN ? 'none – do not use the PMSDR' : 'keine – PMSDR nicht benutzen'}</option>` + list; $('antAtPmsdr').value = at.pmsdr || ''; }
    const rx = antData.receivers || {}, nm = id => id === 'pmsdr' ? 'PMSDR' : (EN ? 'the stick' : 'der Stick');
    const bad = (id, ok) => ok === false && rx.ant && rx.ant[id] ? (EN ? ` (${rx.ant[id]} is not made for that)` : ` (${rx.ant[id]} ist dafür nicht gedacht)`) : '';
    $('antAtHint').hidden = !(rx.hf || rx.vhf);
    $('antAtHint').textContent = (rx.hf || rx.vhf) ? (EN ? 'Now listening – ' : 'Es hört gerade – ') + [
      (EN ? 'below 30 MHz: ' : 'unter 30 MHz: ') + (rx.hf ? nm(rx.hf) + bad(rx.hf, rx.hf_ok) : (EN ? 'nobody' : 'niemand')),
      (EN ? 'above: ' : 'darüber: ') + (rx.vhf ? nm(rx.vhf) + bad(rx.vhf, rx.vhf_ok) : (EN ? 'nobody' : 'niemand'))].join(' · ') + (EN ? '. The same for scan, Live and beacons.' : '. Gilt gleich für Scan, Live und Baken.') : '';
    $('antQuick').closest('.ant-quick').hidden = !antData.profiles.length;
    $('liveAnt').closest('.field').hidden = !antData.profiles.length;
    antHints();
  }
  // Frequenzbereich der Antenne ist nur ein Hinweis: außerhalb wird trotzdem gescannt bzw. gehört (1.8.33)
  const antById = id => antData.profiles.find(p => p.id === id);
  const antCovers = (p, lo, hi) => p.fmin == null || p.fmax == null || (lo >= p.fmin * 1e6 && hi <= p.fmax * 1e6);
  function antHints() {
    const sch = antData.schedule;                    // gilt gerade ein Zeitplan mit eigener Antenne?
    const at = antData.at || {}, act = (settings && settings.active_device) || 'rtlsdr';
    const scanSel = sch ? sch.antenna : (act === 'pmsdr' ? (at.pmsdr !== 'none' && at.pmsdr) : at.rtlsdr) || antData.current.scan;
    $('antSched').hidden = !sch;
    $('antSched').textContent = sch ? (EN ? `Schedule "${sch.name}" applies now – antenna: ${sch.antenna === 'auto' ? 'automatic by band' : (antById(sch.antenna) || {}).name || sch.antenna}. The choice here applies again afterwards.`
      : `Zeitplan „${sch.name}“ gilt gerade – Antenne: ${sch.antenna === 'auto' ? 'automatisch nach Band' : (antById(sch.antenna) || {}).name || sch.antenna}. Die Wahl hier gilt danach wieder.`) : '';
    const sp = antById(scanSel), sel = (settings && settings.schedule_active && settings.schedule_active.bands) || (settings && settings.selected_bands) || [];
    const out = sp ? bandplan.filter(b => sel.includes(b.name) && b.name !== 'EiBi' && !(act === 'auto' && (b.device || 'pmsdr') === 'pmsdr' && (settings.receivers || {}).hf === 'pmsdr') && b.start_hz != null && !antCovers(sp, b.start_hz, b.stop_hz)).map(b => b.name) : [];
    $('antHint').textContent = out.length ? (EN ? `${sp.name} is not made for ${out.map(x => I18N.t(x)).join(', ')} – scanned anyway.` : `${sp.name} ist nicht für ${out.join(', ')} gedacht – wird trotzdem gescannt.`) : '';
    $('antHint').hidden = !out.length;
    const lp = antById(at.rtlsdr || antData.current.live), f = freqHz($('liveFreq').value);
    const lpm = f > 0 && f < 30e6 && (settings && settings.receivers || {}).hf === 'pmsdr';   // Kurzwelle hört die PMSDR mit ihrer eigenen Antenne
    const lout = lp && f > 0 && !lpm && !antCovers(lp, f, f);
    $('liveAntHint').textContent = lout ? (EN ? `${lp.name} is not made for this frequency (${antRange(lp)} MHz) – listening anyway.` : `${lp.name} ist nicht für diese Frequenz gedacht (${antRange(lp)} MHz) – es wird trotzdem gehört.`) : '';
    $('liveAntHint').hidden = !lout;
  }
  async function loadAntennas() { try { antData = await api('/api/antennas'); renderAntProfiles(); renderSchedules(); } catch (e) { } }
  function antRowsData() {
    return [...$('antRows').querySelectorAll('tr[data-i]')].map(tr => {
      const g = k => tr.querySelector(`[data-k="${k}"]`).value.trim(), r = g('range');
      const m = r.split(/\s*[-–—]\s*|\s+bis\s+/).filter(Boolean).map(x => x.replace(',', '.'));
      return { id: antData.profiles[Number(tr.dataset.i)].id, name: g('name'), az: g('az'), bw: g('bw'), el: g('el'),
               fmin: m.length === 2 ? m[0] : '', fmax: m.length === 2 ? m[1] : '' };
    });
  }
  $('antAdd').addEventListener('click', () => { antData.profiles = antRowsData().concat([{ id: '', name: '' }]); renderAntProfiles(); });
  $('antRows').addEventListener('click', e => { const b = e.target.closest('[data-del]'); if (!b) return;
    const rows = antRowsData(); rows.splice(Number(b.dataset.del), 1); antData.profiles = rows; renderAntProfiles(); antSaveNow(); });
  autoSave($('antRows'), () => { if (antRowsData().every(r => r.name)) antSaveNow(); });
  $('antSave').addEventListener('click', () => antSaveNow());
  async function antSaveNow() {
    try { antData = await post('/api/antennas', { profiles: antRowsData() }); renderAntProfiles(); note($('antNote'), '✓ gespeichert');
          loadSticks(); loadSettings(); }
    catch (err) { note($('antNote'), 'Fehler: ' + err.message, true); }
  }
  async function antSelect(target, id) {
    if (!id) return;
    try {
      if (target === 'scan' && settings && settings.active_device === 'pmsdr' && (antData.at || {}).pmsdr && id !== 'auto') { await antAttach('pmsdr', id); return; }
      const d = await post('/api/antennas/select', { target, id });
      antData.current = d.current; antData.at = d.at || antData.at; renderAntProfiles();
      const what = target === 'live' ? 'Live' : 'Scan';
      toast(id === 'auto' ? `✓ ${what}: ${EN ? 'antenna automatic by band' : 'Antenne automatisch nach Band'}` : `✓ ${what}: ${EN ? 'antenna' : 'Antenne'} ${d.profile.name}`);
      loadSettings(); if (target === 'scan') loadSatPasses();
    } catch (err) { toast('Fehler: ' + err.message); }
  }
  // Antenne gehört zum Vorgang (Scan / Live), nicht mehr zum Stick (1.8.33)
  async function antAttach(device, id) {
    try { antData = await post('/api/antennas/attach', { device, id }); if (document.activeElement) document.activeElement.blur(); renderAntProfiles(); note($('antNote'), EN ? '✓ saved' : '✓ gespeichert'); loadSettings(); loadSatPasses(); }
    catch (err) { note($('antNote'), 'Fehler: ' + I18N.t(err.message), true); loadAntennas(); }
  }
  $('antAtStick').addEventListener('change', e => antAttach('rtlsdr', e.target.value));
  $('antAtPmsdr').addEventListener('change', e => antAttach('pmsdr', e.target.value));
  $('antQuick').addEventListener('change', e => antSelect('scan', e.target.value));
  $('liveAnt').addEventListener('change', e => antSelect('live', e.target.value));
  $('liveFreq').addEventListener('input', () => antHints());
  $('liveFreq').addEventListener('change', () => antHints());
  loadAntennas();

  // PI4-Zustandsmeldungen (1.8.257, wie bin/pi4.py STATUS)
  const PI4ST = { UNLOCK: ['etwas nicht eingerastet', 'something unlocked'], VCOULK: ['VCO nicht eingerastet', 'VCO unlocked'],
    GPSERR: ['GPS-Fehler', 'GPS error'], ERROR: ['Bake meldet Fehler', 'beacon in error'], PROTEC: ['Schutzmodus', 'protected mode'],
    INTRUD: ['Eindringen am Standort', 'intrusion at the site'] };

  // ---------- System: Dienste (bin/services.py) ----------
  async function loadServices() {
    let d; try { d = await api('/api/services'); } catch (e) { return; }
    $('svcRescue').href = `${location.protocol}//${location.hostname}:${(Number(location.port) || 80) + 1}/`;
    $('svcList').innerHTML = d.units.filter(u => u.loaded).map(u => `<tr><td><b>${esc(u.label)}</b> <small class="muted no-i18n">${esc(u.unit)}</small></td>`
      + `<td class="${u.active === 'active' ? 'ok' : 'warn-text'}">${esc(u.active === 'active' ? 'läuft' : (u.active || '?'))}</td>`
      + `<td class="mono-num">${u.memory_mb != null ? u.memory_mb + ' MB' : '–'}</td><td class="mono-num">${u.restarts != null ? u.restarts + '×' : '–'}</td>`
      + `<td><button type="button" class="btn btn-small" data-svc="${esc(u.unit)}" ${d.sudo ? '' : 'disabled'}>Neu starten</button></td></tr>`).join('')
      || '<tr><td colspan="5" class="muted">–</td></tr>';
    const M = d.mdns || {}, port = location.port || 80;
    $('svcMdns').innerHTML = M.mode === 'alias' || M.mode === 'hostname'
      ? `${EN ? 'In the network also reachable as' : 'Im Netz auch erreichbar unter'} <a href="http://${esc(M.name)}:${port}/" class="no-i18n">http://${esc(M.name)}:${port}</a>${EN ? ' (not on every Android phone – use the IP address there)' : ' (nicht auf jedem Android-Handy – dort die IP-Adresse nehmen)'}`
      : M.mode === 'conflict' ? (EN ? `hesperosdx.local is already used by another device – this Pi: http://${esc(M.host)}.local:${port}` : `hesperosdx.local ist schon von einem anderen Gerät belegt – dieser Pi: http://${esc(M.host)}.local:${port}`)
      : M.mode === 'missing' ? (EN ? 'Name in the network: avahi-utils missing – install the update again.' : 'Name im Netz: avahi-utils fehlt – Update noch einmal einspielen.') : '';
    $('svcReboot').disabled = !d.sudo;
    $('svcPoweroff').disabled = !d.poweroff;                    // 1.8.256: erst nach dem Update in der sudo-Regel
    if (!d.sudo) note($('svcNote'), 'Neu starten ist noch nicht freigegeben – das Update legt die nötige sudo-Regel an.', true);
    else if (!d.poweroff) note($('svcNote'), EN ? 'Shutting down is not allowed yet – the update adds the sudo rule it needs.' : 'Herunterfahren ist noch nicht freigegeben – das Update legt die nötige sudo-Regel an.', true);
  }
  $('svcList').addEventListener('click', async e => {
    const b = e.target.closest('[data-svc]'); if (!b) return;
    const label = b.closest('tr').querySelector('b').textContent;
    if (!confirm(`${label} neu starten?` + (b.dataset.svc === 'hesperosdx-scheduler' ? ' Ein laufender Scan oder Überflug wird dabei abgebrochen.' : ''))) return;
    try { await post('/api/services/restart', { unit: b.dataset.svc }); note($('svcNote'), `✓ ${label} wird neu gestartet`);
          if (b.dataset.svc === 'hesperosdx-web') setTimeout(() => location.reload(), 8000); else setTimeout(loadServices, 5000); }
    catch (err) { note($('svcNote'), 'Fehler: ' + err.message, true); }
  });
  // Diagnose: der Pi braucht bis ~20 s zum Zusammenstellen – Rückmeldung geben, doppeltes Antippen abfangen
  let diagAt = 0;
  $('svcDiag').addEventListener('click', e => {
    if (Date.now() - diagAt < 25000) { e.preventDefault(); toast(EN ? 'Diagnostics package is being prepared …' : 'Diagnosepaket wird schon erstellt …', 3000, false); return; }
    diagAt = Date.now();
    const msg = EN ? 'Preparing diagnostics package (up to 20 s) – the download starts by itself' : 'Diagnosepaket wird erstellt (bis 20 s) – der Download startet von selbst';
    toast(msg, 8000, false);
    // zusätzlich direkt am Knopf (am Handy legt sich die Download-Abfrage des Browsers über die Einblendung)
    $('svcDiagNote').textContent = msg;
    setTimeout(() => { $('svcDiagNote').textContent = EN ? 'If no download appeared: tap again, or use the rescue page (port 8081).' : 'Kein Download gekommen? Nochmal antippen – oder über die Notfall-Seite (Port 8081).'; }, 25000);
    setTimeout(() => { $('svcDiagNote').textContent = ''; }, 60000);
  });
  $('svcReboot').addEventListener('click', async () => {
    if (!confirm('Den Raspberry Pi wirklich neu starten? Laufende Scans und Aufnahmen werden abgebrochen. In etwa einer Minute ist er wieder da.')) return;
    try { await post('/api/services/restart', { unit: 'reboot' }); note($('svcNote'), 'Der Pi startet neu – die Seite lädt in 90 s neu'); setTimeout(() => location.reload(), 90000); }
    catch (err) { note($('svcNote'), 'Fehler: ' + err.message, true); }
  });

  // Herunterfahren (1.8.256): mit Rückfrage; danach ist der Pi aus der Ferne nicht mehr erreichbar
  $('svcPoweroff').addEventListener('click', async () => {
    if (!confirm(EN ? 'Really shut down the Raspberry Pi? Running scans and recordings are stopped. Afterwards it is off and cannot be reached remotely – it only comes back on at the Pi itself (unplug the power supply briefly and plug it back in, or the power button on a Pi 5).'
                    : 'Den Raspberry Pi wirklich herunterfahren? Laufende Scans und Aufnahmen werden abgebrochen. Danach ist er aus und aus der Ferne nicht mehr erreichbar – wieder an geht er nur am Pi selbst (Netzteil kurz ziehen und wieder einstecken bzw. Einschaltknopf beim Pi 5).')) return;
    try {
      await post('/api/services/restart', { unit: 'poweroff' });
      $('svcPoweroff').disabled = $('svcReboot').disabled = true;
      note($('svcNote'), EN ? 'The Pi is shutting down – when the green LED stops blinking (about 30 s), the power can be unplugged.' : 'Der Pi fährt herunter – wenn die grüne LED nicht mehr blinkt (etwa 30 s), kann der Strom weg.');
    } catch (err) { note($('svcNote'), 'Fehler: ' + err.message, true); }      // Text vom Pi: i18n übersetzt
  });

  // ---------- Standort nach einem Netzwechsel bestätigen (health.py schreibt data/location_check.json) ----------
  async function checkLocation() {
    if (!$('locCheck').hidden) return;
    let d; try { d = await api('/api/location-check'); } catch (e) { return; }
    if (!d.pending) return;
    const since = d.since ? tfmt(d.since, { date: true }) : '';
    $('locText').textContent = EN
      ? `Since ${since} Hesperos DX has been in a different network (${d.ip}${d.old_ip ? ` instead of ${d.old_ip}` : ''}). Was the Pi moved? Is the locator ${d.locator || '(none)'} still right?`
      : `Hesperos DX hängt seit ${since} in einem anderen Netz (${d.ip}${d.old_ip ? ` statt ${d.old_ip}` : ''}). Wurde der Pi woanders hingestellt? Stimmt der Locator ${d.locator || '(keiner)'} noch?`;
    $('locInput').value = d.locator || ''; $('locNote').textContent = '';
    $('locCheck').hidden = false; $('locInput').focus();
  }
  async function answerLocation(action) {
    try {
      const d = await post('/api/location-check', { action, locator: $('locInput').value.trim() });
      $('locCheck').hidden = true;
      if (action === 'save') { settings.my_locator = d.locator; toast((EN ? 'Locator saved: ' : 'Locator gespeichert: ') + d.locator); loadSettings && loadSettings(); }
    } catch (e) { note($('locNote'), 'Fehler: ' + e.message, true); }
  }
  $('locSame').addEventListener('click', () => answerLocation('ok'));
  $('locSave').addEventListener('click', () => answerLocation('save'));
  $('locInput').addEventListener('keydown', e => { if (e.key === 'Enter') answerLocation('save'); });
  setTimeout(checkLocation, 1500); setInterval(() => { if (document.visibilityState !== 'hidden') checkLocation(); }, 60000);

  // ---------- EiBi im Scan (Chip „EiBi“, Karte „Kurzwellen-Rundfunk im Scan“) ----------
  async function loadEibiScan() {
    let d; try { d = await api('/api/eibi/scan'); } catch (e) { return; }
    const c = d.cfg || {};
    if (!document.activeElement || !document.activeElement.closest('#panel-eibiscan')) {
      $('esMax').value = String(c.max_windows || 20); $('esDb').value = c.heard_db ?? 15; $('esEu').checked = !!c.europe_only;
    }
    $('esSum').textContent = d.enabled ? (EN ? '· on' : '· an') : (EN ? '· preview' : '· Vorschau');
    $('esHint').textContent = !d.status.count ? (EN ? 'EiBi schedule not loaded yet (Live → Shortwave → Manage list).' : 'EiBi-Sendeplan noch nicht geladen (Live → Kurzwelle → „Liste verwalten“).')
      : d.enabled ? (EN ? `Next scan checks ${d.targets} broadcasts in ${d.windows} windows (carrier level each) – after the bands.` : `Der nächste Scan prüft ${d.targets} Sendungen in ${d.windows} Fenstern (Trägerpegel je Sendung) – nach den Bändern.`)
      : (EN ? `Preview: ${d.targets} broadcasts in ${d.windows} windows would be checked now. Switch on the chip “EiBi” under Bands & modes (the meter bands are its segments).` : `Vorschau: jetzt würden ${d.targets} Sendungen in ${d.windows} Fenstern geprüft. Chip „EiBi“ unter Bänder & Betriebsarten einschalten (die Meterbänder sind seine Segmente).`);
    const snr = v => v == null ? '–' : `${Math.round(v)} dB`;
    $('esList').innerHTML = d.last.length ? d.last.slice(0, 150).map(x => `<tr class="eibi-row${x.heard ? '' : ' muted'}" data-khz="${x.khz}" title="${EN ? 'tap: Live in AM' : 'antippen: Live in AM'}">`
      + `<td class="mono-num"><b>${x.khz}</b></td><td class="no-i18n">${esc(x.station)} <small class="muted">${esc(x.lang || '')}</small></td>`
      + `<td>${esc(x.site || x.itu || '')}${x.distance_km != null ? ` <small class="muted">${Math.round(x.distance_km).toLocaleString(I18N.locale)} km</small>` : ''}</td>`
      + `<td class="mono-num">${snr(x.snr_db)}</td><td>${x.heard ? '✓' : ''}</td></tr>`).join('')
      : `<tr><td colspan="5" class="muted">${EN ? 'No scan with EiBi yet.' : 'Noch kein Scan mit EiBi.'}</td></tr>`;
    // „letzte 24 h:“ nur mit Inhalt – sonst endete die Zeile mit einem leeren Doppelpunkt
    const hist = (d.hist || []).map(h => `${h.band || '?'} ${h.heard}/${h.n}`).join(' · ');
    $('esHist').textContent = d.last_time ? (EN ? `Last check ${fmtTime(d.last_time)}` : `Zuletzt geprüft ${fmtTime(d.last_time)}`)
      + (hist ? (EN ? ' · last 24 h: ' : ' · letzte 24 h: ') + hist : (EN ? ' · nothing in the last 24 h' : ' · in den letzten 24 h nichts')) : '';
  }
  async function saveEibiScan() {
    try { await post('/api/eibi/scan', { max_windows: Number($('esMax').value), heard_db: Number($('esDb').value), europe_only: $('esEu').checked }); loadEibiScan(); loadEstimate && loadEstimate(); }
    catch (e) { toast(e.message); }
  }
  ['esMax', 'esDb', 'esEu'].forEach(id => $(id).addEventListener('change', saveEibiScan));
  $('esList').addEventListener('click', e => {
    const r = e.target.closest('[data-khz]'); if (!r) return;
    const f = Math.round(Number(r.dataset.khz) * 1000);
    showView('live'); $('liveFreq').value = (f / 1e6).toFixed(4); $('liveMode').value = 'am';
    liveStart({ freq_hz: f, mode: 'am', squelch_db: Number($('liveSquelch').value) });
  });
  setInterval(() => { if (panelOpen('panel-eibiscan')) loadEibiScan(); }, 60000);

  // ---------- EiBi: was sendet hier, was ist jetzt auf Sendung (bin/eibi.py) ----------
  let eibiKhz = null, eibiT = null;
  function eibiSite(x) { return x.site_name ? `${x.site_name}${x.site_country && x.site_country !== x.country ? ', ' + x.site_country : ''}${x.distance_km != null ? ` · ${x.distance_km.toLocaleString(I18N.locale)} km` : ''}` : (x.site_country || ''); }
  async function eibiNow(force) {
    const f = lf(), on = live.active || true;
    if (!f || f >= 30e6) { $('liveEibi').hidden = true; eibiKhz = null; return; }
    const khz = Math.round(f / 100) / 10;
    if (!force && khz === eibiKhz) return;
    eibiKhz = khz;
    let d; try { d = await api(`/api/eibi/now?khz=${khz}&tol=5`); } catch (e) { return; }
    if (!d.status.count) { $('liveEibi').hidden = false; $('liveEibi').innerHTML = '<span class="muted">EiBi-Sendeplan noch nicht geladen (Kurzwelle → „Liste verwalten“).</span>'; return; }
    if (!d.items.length) { $('liveEibi').hidden = false; $('liveEibi').innerHTML = `<span class="muted">EiBi: auf ${khz.toLocaleString(I18N.locale)} kHz (±5) laut Plan gerade nichts.</span>`; return; }
    const top = d.items[0], rest = d.items.slice(1, 6);
    $('liveEibi').hidden = false;
    $('liveEibi').innerHTML = `<b>EiBi ${top.khz} kHz:</b> <b class="no-i18n">${esc(top.station)}</b> · ${(top.lang_name || top.lang) ? esc(top.lang_name || top.lang) + ' ' : ''}→ ${esc(top.target_name || top.target)} · <span class="muted">${esc(eibiSite(top))} · ${EN ? 'until' : 'bis'} ${utcHM(top.until)} ${tzLabel()}${top.unsure ? (EN ? ' · irregular' : ' · unregelmäßig') : ''}</span>`
      + (rest.length ? `<div class="muted eibi-alt">${EN ? 'also' : 'auch'}: ${rest.map(x => `${x.khz} <span class="no-i18n">${esc(x.station)}</span> (${esc(x.lang_name || x.lang || '')})`).join(' · ')}</div>` : '');
  }
  setInterval(() => { if (document.visibilityState !== 'hidden' && (!$('liveEibi').hidden || lf() < 30e6)) eibiNow(true); }, 60000);
  $('liveFreq').addEventListener('input', () => { clearTimeout(eibiT); eibiT = setTimeout(() => eibiNow(), 600); });

  let eibiTimer = null, eibiSeq = 0;
  async function eibiList() {
    const p = new URLSearchParams({ band: $('eibiBand').value, lang: $('eibiLang').value, country: $('eibiCountry').value, q: $('eibiQ').value.trim() });
    const my = ++eibiSeq;                              // nur die Antwort auf die jüngste Anfrage zeigen
    let d; try { d = await api(`/api/eibi/list?${p}`); } catch (e) { return; }
    if (my !== eibiSeq) return;                        // eine spätere Anfrage (Tippen, anderer Filter) ist schon unterwegs
    const fill = (sel, items, all) => { const v = sel.value; sel.innerHTML = `<option value="">${all}</option>` + items.map(([c, n]) => `<option value="${esc(c)}">${esc(n)}</option>`).join(''); sel.value = v; };
    if ($('eibiBand').options.length <= 1) $('eibiBand').innerHTML = '<option value="">alle Rundfunkbänder</option>' + d.bands.map(b => `<option>${b}</option>`).join('');
    fill($('eibiLang'), d.langs, EN ? 'all' : 'alle');          // Auswahl bleibt erhalten (alle laufenden Sprachen/Länder)
    fill($('eibiCountry'), d.countries, EN ? 'all' : 'alle');
    $('eibiCount').textContent = d.items.length ? `· ${d.items.length}` : '';
    $('eibiList').innerHTML = d.items.slice(0, 400).map(x => `<tr class="eibi-row" data-khz="${x.khz}" title="antippen: Live in AM auf ${x.khz} kHz">`
      + `<td class="mono-num"><b>${x.khz}</b></td><td class="no-i18n">${esc(x.station)}${x.unsure ? ` <small class="muted">(${EN ? 'irregular' : 'unregelmäßig'})</small>` : ''}</td>`
      + `<td>${esc(x.lang_name || x.lang || '')}</td><td>${esc(x.target_name || x.target || '')}</td><td>${esc(eibiSite(x))}</td><td class="mono-num">${utcHM(x.until)}</td></tr>`).join('')
      || `<tr><td colspan="6" class="muted">${d.status.count ? 'Gerade nichts für diese Auswahl.' : 'EiBi-Sendeplan noch nicht geladen – „Liste verwalten“ → „Jetzt neu holen“.'}</td></tr>`;
    const S = d.status;
    $('eibiStatus').textContent = S.count ? `Saison ${String(S.season || '').toUpperCase()} · ${S.count} Einträge · ${S.sites} Senderstandorte · geholt ${S.fetched ? tdate(S.fetched) : '–'}`
      + (S.season && S.current_season && S.season !== S.current_season ? ` · noch Liste der vorigen Saison (${S.current_season.toUpperCase()} noch nicht erschienen)` : '')
      + (S.error ? ` · letzter Versuch fehlgeschlagen` : '') : (S.error ? `Noch keine Liste – Herunterladen fehlgeschlagen: ${S.error}` : '');
  }
  ['eibiBand', 'eibiLang', 'eibiCountry'].forEach(id => $(id).addEventListener('change', eibiList));
  $('eibiQ').addEventListener('input', () => { clearTimeout(eibiTimer); eibiTimer = setTimeout(eibiList, 300); });
  $('eibiList').addEventListener('click', e => {
    const r = e.target.closest('[data-khz]'); if (!r) return;
    const f = Math.round(Number(r.dataset.khz) * 1000);
    $('liveFreq').value = (f / 1e6).toFixed(4); $('liveMode').value = 'am';
    liveStart({ freq_hz: f, mode: 'am', squelch_db: Number($('liveSquelch').value) });
    eibiNow(true);
  });
  $('eibiRefresh').addEventListener('click', async () => {
    note($('eibiNote'), 'hole …');
    try { const d = await post('/api/eibi/refresh', {}); note($('eibiNote'), d.ok ? `✓ ${d.status.count} Einträge` : 'Fehler: ' + (d.status.error || '?'), !d.ok); eibiList(); eibiNow(true); }
    catch (err) { note($('eibiNote'), 'Fehler: ' + err.message, true); }
  });
  async function eibiUpload(file, readme) {
    try {
      const r = await fetch(`/api/eibi/upload${readme ? '?readme=1' : ''}`, { method: 'POST', body: file, credentials: 'same-origin' });
      const d = await r.json(); if (!r.ok || d.error) throw new Error(d.error || r.status);
      note($('eibiNote'), `✓ ${d.count} Einträge`); eibiList(); eibiNow(true);
    } catch (err) { note($('eibiNote'), 'Fehler: ' + err.message, true); }
  }
  $('eibiFile').addEventListener('change', e => e.target.files[0] && eibiUpload(e.target.files[0], false));
  $('eibiReadme').addEventListener('change', e => e.target.files[0] && eibiUpload(e.target.files[0], true));
  setInterval(() => { if (panelOpen('panel-eibi')) eibiList(); }, 60000);

  // ---------- Netzwerk-Ausgabe im WSJT-X-Protokoll (bin/wsjtx_udp.py) ----------
  async function loadWx() {
    let d; try { d = await api('/api/wsjtx-udp'); } catch (e) { return; }
    const c = d.config || {}, st = d.state || {};
    if (!document.activeElement || !document.activeElement.closest('#wxBox')) {
      $('wxOn').checked = !!c.enabled; $('wxTargets').value = c.targets || ''; $('wxIdent').value = c.ident || settings.station_name || 'Hesperos DX';
      $('wxPerBand').checked = c.per_band !== false;
    }
    $('wxPerBandEx').textContent = `(${EN ? 'e.g.' : 'z. B.'} „${$('wxIdent').value || 'Hesperos DX'} 20m“)`;
    $('wxSum').textContent = c.enabled ? (EN ? `on · ${c.targets}` : `an · ${c.targets}`) : (EN ? 'off' : 'aus');
    const ago = t => t ? tfmt(t, { date: false, sec: true }) : '–';
    const bad = Object.entries(st.targets || {}).filter(([k, v]) => v.error).map(([k, v]) => `${k}: ${v.error}`);
    $('wxState').textContent = c.enabled ? `Gesendet: ${st.sent || 0} Pakete · zuletzt ${ago(st.last_ok)}${st.pending ? ` · wartend ${st.pending}` : ''}${st.dropped ? ` · verworfen ${st.dropped}` : ''}`
      + (bad.length ? ` · nicht erreichbar: ${bad.join('; ')}` : '') : '';
  }
  let wxTestShown = 0;
  async function saveWx(test) {
    try {
      const d = await post('/api/wsjtx-udp', { enabled: $('wxOn').checked, targets: $('wxTargets').value, ident: $('wxIdent').value, per_band: $('wxPerBand').checked, test: !!test });
      const asTxt = r => r.ident ? ` ${EN ? 'as' : 'als'} „${r.ident}“ ${EN ? 'on' : 'auf'} ${(r.dial / 1e6).toFixed(3)} MHz ${r.mode}` : '';
      if (!test && Date.now() - wxTestShown < 6000) { loadWx(); return; }   // Testergebnis nicht gleich überschreiben
      if (test) wxTestShown = Date.now();
      note($('wxNote'), test && d.test ? d.test.map(r => r.ok ? `✓ ${r.target}${asTxt(r)}` : `✗ ${r.target}: ${r.error}`).join(' · ') : '✓ gespeichert', !!(d.test && d.test.some(r => !r.ok)));
      loadWx();
    } catch (e) { note($('wxNote'), 'Fehler: ' + e.message, true); }
  }
  $('wxSave').addEventListener('click', () => saveWx(false));
  autoSave($('wxBox'), () => saveWx(false));
  $('wxTest').addEventListener('click', () => saveWx(true));
  $('wxBox').addEventListener('toggle', () => { if ($('wxBox').open) loadWx(); });
  loadWx();

  // ---------- System: zuletzt an PSK Reporter gemeldet ----------
  async function loadPsk() {
    let d; try { d = await api('/api/pskreporter'); } catch (e) { return; }
    // Maus über dem Locator: Entfernung und Richtung vom eigenen Locator (1.8.111)
    const me = settings?.my_locator ? gridToLatLon(settings.my_locator) : null;
    const pskDistTitle = g => { const p = me && g ? gridToLatLon(g) : null; if (!p) return '';
      const db = distBearing(me, p); return ` title="${db.km.toLocaleString(I18N.locale)} km · ${db.deg}°" style="cursor:help;text-decoration:underline dotted"`; };
    const L = d.last, utc = t => tfmt(t, { date: false, sec: true, label: false });
    const sinceTxt = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 60 ? `vor ${m} min` : `vor ${Math.round(m / 60)} h`; };
    $('pskWhen').textContent = L ? `· ${tfmt(L.t, { date: true })} (${sinceTxt(L.t)}) · ${L.spots} Spots` : '';
    $('pskList').innerHTML = L && L.list && L.list.length ? L.list.slice(0, 15).map(x => `<tr><td><b class="no-i18n">${esc(x.call)}</b></td>`
      + `<td class="mono-num">${(x.freq_hz / 1e6).toFixed(6)}</td><td>${esc(x.band || '')}</td><td>${esc(x.mode)}</td>`
      + `<td class="mono-num">${x.snr != null ? (x.snr > 0 ? '+' : '') + Math.round(x.snr) + ' dB' : '–'}</td><td class="no-i18n"${pskDistTitle(x.grid)}>${esc(x.grid || '')}</td>`
      + `<td class="mono-num">${utc(x.t)}</td><td>${esc(x.antenna || '')}</td></tr>`).join('')
      : '<tr><td colspan="8" class="muted">Noch nichts gemeldet.</td></tr>';
    cardStatus('panel-psk', !d.enabled ? (EN ? 'off' : 'aus') : L ? '' : (EN ? 'nothing sent yet' : 'noch nichts gemeldet'),
      !!d.enabled && (!d.ready || !!d.offline_since));
    const parts = [];
    if (!d.enabled) parts.push('Melden ist aus – Einstellungen → Station → „FT8/FT4-Spots an PSK Reporter melden“.');
    else if (!d.ready) parts.push('Rufzeichen und Locator fehlen (Einstellungen → Station).');
    if (d.offline_since) parts.push(`Kein Internet seit ${tfmt(d.offline_since, { date: false })} – die Spots werden nachgemeldet.`);
    const N = d.now || {};
    if (N.receiver || N.locator)                            // was gemeldet wird: immer aus den Einstellungen
      parts.push(`Empfänger ${N.receiver || '–'} · ${N.locator || '–'} · ${N.software || ''} (Einstellungen → Station).`);
    if (L) {
      const when = L.t ? tfmt(L.t, { date: true }) : '';
      const diff = [L.receiver !== N.receiver && L.receiver, L.locator !== N.locator && L.locator, L.software !== N.software && L.software].filter(Boolean);
      parts.push(`Letzte Meldung ${when}: ${L.packets} Paket(e)${diff.length ? ` – damals noch mit ${diff.join(' · ')}` : ''}. Je Rufzeichen, Band und Art ein Spot pro Meldung, höchstens alle 5 Minuten. Gezeigt die neuesten 15.`);
    }
    $('pskHint').textContent = parts.map(p => I18N.t(p)).join(' ');   // Teile einzeln übersetzen – zusammen passt kein Eintrag
  }
  setInterval(() => { if (panelOpen('panel-psk')) loadPsk(); }, 60000);

  // ---------- System: Sicherung (bin/backup.py) ----------
  const fmtSize = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace('.', DS) + ' GB' : b >= 1e6 ? (b / 1e6).toFixed(1).replace('.', DS) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB';
  // Bausteine als Häkchen (1.8.85) – Einstellungen sind immer dabei
  const BK_PARTS = { data: ['Datenbestände', 'data'], images: ['Bilder', 'images'], protected: ['★-Treffer', '★ hits'], recordings: ['Aufnahmen', 'recordings'], spectra: ['Spektren', 'spectra'] };
  const bkParts = attr => [...document.querySelectorAll(`[${attr}]`)].filter(x => x.checked).map(x => x.getAttribute(attr));
  const bkPartsText = (parts, scope) => !parts ? ({ settings: 'Einstellungen', data: 'Einstellungen + Datenbestände', all: 'Einstellungen + Datenbestände + Aufnahmen' }[scope] || scope || '')
    : [EN ? 'Settings' : 'Einstellungen', ...parts.map(k => (BK_PARTS[k] || [k])[EN ? 1 : 0])].join(' + ');
  function bkLink() {
    const parts = bkParts('data-bp');
    try { localStorage.setItem('bk.parts', parts.join(',') || '-'); } catch (e) { /* egal */ }
    $('bkDownload').href = `/api/backup/download?parts=${parts.join(',')}&secrets=${$('bkSecrets').value}`;
  }
  // Drehrad am Download-Knopf, bis der Browser die Datei bekommt (1.8.123): Kennung in die Adresse, der Pi setzt
  // mit den ersten Daten das Cookie hsp_dl=<Kennung> – dann ist der Download gestartet.
  $('bkDownload').addEventListener('click', () => {
    const a = $('bkDownload'), tok = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    a.href = a.href.replace(/&dl=[a-z0-9]*/, '') + '&dl=' + tok;
    const t0 = Date.now(), bt = setTimeout(() => { a.classList.add('busy'); a.setAttribute('aria-busy', 'true'); }, 300);
    const iv = setInterval(() => {
      if (!document.cookie.includes('hsp_dl=' + tok) && Date.now() - t0 < 120000) return;
      clearInterval(iv); clearTimeout(bt); a.classList.remove('busy'); a.removeAttribute('aria-busy');
      document.cookie = 'hsp_dl=; Path=/; Max-Age=0; SameSite=Strict';
    }, 250);
  });
  try { const v = localStorage.getItem('bk.parts'); if (v) { const on = v === '-' ? [] : v.split(','); document.querySelectorAll('[data-bp]').forEach(x => { x.checked = on.includes(x.dataset.bp); }); } } catch (e) { /* egal */ }
  function bkShowUpload(m) {
    $('bkUploaded').hidden = !m;
    if (!m) return;
    const scope = bkPartsText(m.parts, m.scope);
    $('bkInfo').innerHTML = `<b>Sicherung vom ${esc(tfmt(m.created, { date: true, year: true }))}</b> · Version ${esc(m.version)} · ${esc(m.call || '–')} ${esc(m.locator || '')}<br>`
      + `<small class="muted"><span class="no-i18n">${esc(scope)}</span> · ${m.files} Dateien · ${fmtSize(m.size)} · ${{ encrypted: 'Zugangsdaten verschlüsselt', plain: 'Zugangsdaten im Klartext (alte Sicherung)', none: 'ohne Zugangsdaten' }[m.secrets] || 'ohne Zugangsdaten'} · Rechner ${esc(m.host || '?')}</small>`;
    $('bkPassBox').hidden = !m.secrets_enc; $('bkPass').value = '';
  }
  function renderAutoBackup(d) {
    const c = d.auto || {}, st = d.auto_state || {};
    if (document.activeElement && document.activeElement.closest && document.activeElement.closest('#panel-backup .filter-grid, #abDir')) return;
    $('abOn').checked = !!c.enabled; $('abInterval').value = c.interval || 'daily'; $('abHour').value = c.hour ?? 3; piHourHints();
    const ap = c.parts || ({ settings: [], all: Object.keys(BK_PARTS) }[c.scope] || ['data', 'images', 'protected']);
    document.querySelectorAll('[data-abp]').forEach(x => { x.checked = ap.includes(x.dataset.abp); });
    bkSums();
    $('abKeep').value = c.keep || 7; $('abDir').value = c.dir || ''; $('abSecrets').value = c.secrets === 'encrypted' ? 'encrypted' : 'none';
    if ('key_set' in d) bkKey(d.key_set);
    if (c.dir && !(c.target || {}).kind) $('abDir').closest('details').open = true;   // bisher eigener Ordner eingetragen
    $('abDirs').innerHTML = (d.candidates || []).map(x => `<option value="${esc(x.dir)}">${esc(x.dir)} – ${x.free_gb} GB frei</option>`).join('');
    cardStatus('panel-backup', st.last ? (EN ? `last backup ${fmtRel(new Date(st.last * 1000))}` : `letzte Sicherung ${fmtRel(new Date(st.last * 1000))}`)
      : c.enabled ? (EN ? 'no backup yet' : 'noch keine Sicherung') : (EN ? 'automatic backup off' : 'automatische Sicherung aus'), !!st.error);
    $('abState').textContent = st.last ? `Letzte Sicherung: ${tfmt(st.last, { date: true, year: true })} · ${esc(String(st.file || '').split('/').pop())} · ${fmtSize(st.size || 0)}`
      + (st.error ? ` · zuletzt fehlgeschlagen: ${st.error}` : '') : (st.error ? 'Fehlgeschlagen: ' + st.error : '');
    if ('verify' in d) bkVerifyShow(d.verify, c);
  }
  // Probeprüfung (1.8.211): Ergebnis der letzten Prüfung, läuft gerade, nächste fällig
  const BKV_EN = [[/^(\d+) von (\d+) Dateien fehlen$/, '$1 of $2 files missing'], [/^Datenbank (\S+) fehlt$/, 'database $1 missing'],
    [/^Datenbank (\S+) beschädigt: (.*)$/, 'database $1 damaged: $2'], [/^Archiv beschädigt: (.*)$/, 'archive damaged: $1'],
    [/^Zugangsdaten lassen sich mit dem gespeicherten Passwort nicht entschlüsseln$/, 'credentials cannot be decrypted with the stored password'],
    [/^Zugangsdaten fehlen, obwohl die Sicherung sie verschlüsselt enthalten soll$/, 'credentials missing although the backup should contain them encrypted'],
    [/^keine Sicherung dieses Pi auf dem Server gefunden$/, 'no backup of this Pi found on the server'], [/^keine Sicherung im Zielordner gefunden$/, 'no backup found in the target folder'],
    [/^Inhaltsliste fehlt am Anfang$/, 'manifest missing at the start'], [/^keine Hesperos-Sicherung \((.*)\)$/, 'not a Hesperos backup ($1)']];
  const bkvProblem = t => { if (!EN) return t; for (const [re, rep] of BKV_EN) if (re.test(t)) return t.replace(re, rep); return t; };
  function bkVerifyText(v) {
    if (v.kind === 'ok') {
      const db = (v.db || {})['scanner.db'];
      const parts = [EN ? `${v.files} files readable` : `${v.files} Dateien lesbar`];
      if (db) parts.push((EN ? 'database OK' : 'Datenbank in Ordnung') + (db.peaks != null ? (EN ? ` (${db.peaks.toLocaleString('en')} hits, ${(db.heard || 0).toLocaleString('en')} station entries)`
        : ` (${db.peaks.toLocaleString('de')} Treffer, ${(db.heard || 0).toLocaleString('de')} Stationseinträge)`) : ''));
      parts.push({ ok: EN ? 'credentials readable with the password' : 'Zugangsdaten mit dem Passwort lesbar',
                   no_key: EN ? 'credentials encrypted (password not on the Pi)' : 'Zugangsdaten verschlüsselt (Passwort fehlt auf dem Pi)',
                   none: EN ? 'without credentials' : 'ohne Zugangsdaten' }[v.secrets] || '');
      return parts.filter(Boolean).join(' · ');
    }
    if (v.kind === 'defect') return (v.problems || []).map(bkvProblem).join('; ');
    return v.error || '';
  }
  let bkVerifyTimer = null, bkVerifyWatch = false;
  function bkVerifyShow(v, c) {
    clearTimeout(bkVerifyTimer); bkVerifyTimer = null;
    const el = $('abVerifyState'), btn = $('abVerify');
    const has = !!((c || {}).dir);
    btn.hidden = !has;
    if (!v) { el.textContent = ''; return; }
    btn.disabled = !!v.running; btn.classList.toggle('busy', !!v.running);
    el.classList.toggle('warn-text', v.kind === 'defect' && !v.running);
    if (v.running) {
      const p = v.progress || {};
      el.textContent = (EN ? 'Test check running …' : 'Probeprüfung läuft …') + (p.read ? (EN ? ` ${fmtSize(p.read)}${p.total ? ' of ' + fmtSize(p.total) : ''} read` : ` ${fmtSize(p.read)}${p.total ? ' von ' + fmtSize(p.total) : ''} gelesen`) : '');
      bkVerifyTimer = setTimeout(async () => { try { bkVerifyShow(await api('/api/backup/verify'), c); } catch (e) { bkVerifyShow(v, c); } }, 2000);
      return;
    }
    const when = v.t ? tfmt(v.t, { date: true, year: true }) : '';
    const next = v.next && (c || {}).enabled ? (EN ? ` · next after ${tfmt(v.next, { date: true, year: true })}` : ` · nächste ab ${tfmt(v.next, { date: true, year: true })}`) : '';
    const wh = EN ? ({ Ordner: 'folder', 'USB-Stick': 'USB stick', Freigabe: 'network share' }[v.where] || v.where) : v.where;
    const src = v.name ? ` · ${v.name}${wh ? ' (' + wh + ')' : ''}` : '';
    if (!v.kind) el.textContent = EN ? 'Not test-checked yet – happens once a month after the night backup, or now with “Check now as a test”.'
      : 'Noch nicht probeweise geprüft – das geschieht einmal im Monat nach der Nachtsicherung oder jetzt mit „Jetzt probeweise prüfen“.';
    else if (v.kind === 'ok') el.textContent = (EN ? `Test check ${when}: OK` : `Probeprüfung ${when}: in Ordnung`) + src + ' · ' + bkVerifyText(v) + next;
    else if (v.kind === 'defect') el.textContent = (EN ? `Test check ${when}: ERROR` : `Probeprüfung ${when}: FEHLER`) + src + ' – ' + bkVerifyText(v);
    else el.textContent = (EN ? `Test check ${when} not possible: ` : `Probeprüfung ${when} nicht möglich: `) + bkVerifyText(v)
      + (v.last_good ? (EN ? ` · last checked ${tfmt(v.last_good.t, { date: true, year: true })}: ${v.last_good.kind === 'ok' ? 'OK' : 'ERROR'}` : ` · zuletzt geprüft ${tfmt(v.last_good.t, { date: true, year: true })}: ${v.last_good.kind === 'ok' ? 'in Ordnung' : 'FEHLER'}`) : '') + next;
    if (bkVerifyWatch) {
      bkVerifyWatch = false;
      note($('abNote'), v.kind === 'ok' ? (EN ? '✓ backup checked – OK' : '✓ Sicherung geprüft – in Ordnung') : v.kind === 'defect' ? (EN ? 'Backup checked – error found' : 'Sicherung geprüft – Fehler gefunden')
        : (EN ? 'Test check not possible' : 'Probeprüfung nicht möglich'), v.kind !== 'ok');
    }
  }
  $('abVerify').addEventListener('click', async () => {
    $('abVerify').disabled = true; $('abVerify').classList.add('busy');
    try { const d = await post('/api/backup/verify', {}); bkVerifyWatch = true; bkVerifyShow(d.verify, { dir: true, enabled: $('abOn').checked }); }
    catch (e) { $('abVerify').disabled = false; $('abVerify').classList.remove('busy'); note($('abNote'), (EN ? 'Error: ' : 'Fehler: ') + e.message, true); }
  });
  async function abPost(extra) {
    const body = Object.assign({ enabled: $('abOn').checked, interval: $('abInterval').value, hour: Number($('abHour').value), parts: bkParts('data-abp'),
                                 keep: Number($('abKeep').value), secrets: $('abSecrets').value }, extra || {});
    if ($('abDir').closest('details').open) body.dir = $('abDir').value.trim();   // eigener Ordner nur, wenn aufgeklappt
    const d = await post('/api/backup/auto', body);
    renderAutoBackup(Object.assign({}, d, { candidates: [...$('abDirs').options].map(o => ({ dir: o.value, free_gb: '' })) }));
    return d;
  }
  autoSave($('panel-backup'), () => $('abSave').click(), el => !el.closest('#abOn, #abInterval, #abHour, #abParts, #abKeep, #abDir'));
  // Zugangsdaten: nie im Klartext – auf Wunsch verschlüsselt mit eigenem Passwort (nur auf dem Pi)
  let bkKeySet = false;
  function bkKey(set) {
    bkKeySet = !!set;
    $('abKey').placeholder = set ? (EN ? '•••••••• saved – enter a new one to change' : '•••••••• gespeichert – neu eintragen zum Ändern') : (EN ? 'at least 8 characters' : 'mindestens 8 Zeichen');
    $('abKeyClear').hidden = !set;
    $('abKeyBox').hidden = $('abSecrets').value !== 'encrypted' && !set;
    const o = $('bkSecrets').querySelector('option[value=encrypted]');
    o.disabled = !set; o.textContent = set ? (EN ? 'include encrypted' : 'verschlüsselt mitsichern') : (EN ? 'include encrypted (set a password first)' : 'verschlüsselt mitsichern (erst Passwort festlegen)');
    if (!set && $('bkSecrets').value === 'encrypted') { $('bkSecrets').value = 'none'; bkLink(); }
  }
  $('abSecrets').addEventListener('change', async () => {
    if ($('abSecrets').value === 'encrypted' && !bkKeySet) { $('abKeyBox').hidden = false; $('abKey').focus(); note($('abNote'), 'Erst ein Passwort für die Zugangsdaten festlegen'); return; }
    $('abKeyBox').hidden = $('abSecrets').value !== 'encrypted' && !bkKeySet;
    try { await abPost(); note($('abNote'), '✓ gespeichert'); } catch (e) { note($('abNote'), 'Fehler: ' + e.message, true); }
  });
  $('abKeySave').addEventListener('click', async () => {
    const pw = $('abKey').value;
    if (pw.length < 8) { note($('abNote'), 'Fehler: mindestens 8 Zeichen', true); return; }
    try { const d = await abPost({ secrets_password: pw }); $('abKey').value = ''; bkKey(d.key_set); note($('abNote'), '✓ Passwort gespeichert – die nächste Sicherung enthält die Zugangsdaten verschlüsselt'); }
    catch (e) { note($('abNote'), 'Fehler: ' + e.message, true); }
  });
  $('abKeyClear').addEventListener('click', async () => {
    if (!confirm('Passwort löschen? Sicherungen enthalten danach keine Zugangsdaten mehr.')) return;
    try { const d = await abPost({ secrets: 'none', secrets_password_clear: true }); bkKey(d.key_set); note($('abNote'), '✓ gelöscht'); }
    catch (e) { note($('abNote'), 'Fehler: ' + e.message, true); }
  });
  $('abSave').addEventListener('click', async () => { try { await abPost(); note($('abNote'), '✓ gespeichert'); } catch (e) { note($('abNote'), 'Fehler: ' + e.message, true); } });
  // „Jetzt sichern“ läuft auf dem Pi im Hintergrund (1.8.95); hier: Knopf mit Sanduhr, Laufzeit, dann das Ergebnis
  let bkNowTimer = null;
  const bkMs = sec => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
  // Abfrage mit Zeitlimit (1.8.111): hing eine Anfrage (Pi lagerte aus), blieb die Uhr stehen und es kam nie ein Ergebnis
  let bkNowT0 = 0;
  function bkPoll(ms) {
    clearTimeout(bkNowTimer);
    bkNowTimer = setTimeout(async () => {
      const ac = new AbortController(), kill = setTimeout(() => ac.abort(), 10000);
      let n = null;
      try { n = await api('/api/backup/now', { signal: ac.signal }); } catch (e) { /* gleich noch einmal */ }
      clearTimeout(kill);
      if (n) bkNowShow(n);
      else { bkNowTick(); bkPoll(3000); }
    }, ms);
  }
  let bkProg = null;
  // Fortschritt (1.8.118): packen (Rohdaten gelesen / gesamt), dann bei Server/Cloud hochladen (laut rclone)
  function bkProgText(p) {
    if (!p || !p.phase) return EN ? ' – may take a few minutes' : ' – kann einige Minuten dauern';
    const pct = (a, b) => b ? Math.min(100, Math.round(100 * a / b)) : null;
    const eta = s => s == null ? '' : s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : s >= 60 ? `${Math.round(s / 60)} min` : `${s} s`;
    if (p.phase === 'pack') {
      const q = pct(p.raw_done || 0, p.raw_total);
      return (EN ? ' · packing ' : ' · packe ') + `${fmtSize(p.raw_done || 0)} ${EN ? 'of' : 'von'} ${fmtSize(p.raw_total || 0)}` + (q != null ? ` (${q} %)` : '')
        + (p.out ? (EN ? ` · packed ${fmtSize(p.out)}` : ` · gepackt ${fmtSize(p.out)}`) : '');
    }
    if (p.phase === 'upload') {
      if (!p.total) return EN ? ` · upload starts (${fmtSize(p.out || 0)}) …` : ` · Hochladen beginnt (${fmtSize(p.out || 0)}) …`;
      return (EN ? ' · uploading ' : ' · lade hoch ') + `${fmtSize(p.sent || 0)} ${EN ? 'of' : 'von'} ${fmtSize(p.total)} (${p.pct ?? pct(p.sent, p.total)} %)`
        + (p.rate ? ` · ${fmtSize(p.rate)}/s` : '') + (p.eta != null ? (EN ? ` · ${eta(p.eta)} left` : ` · noch ${eta(p.eta)}`) : '');
    }
    if (p.phase === 'finish') return EN ? ' · finishing on the server …' : ' · auf dem Server fertigstellen …';
    return '';
  }
  function bkNowTick() {                 // Laufzeit im Browser weiterzählen, auch wenn der Pi gerade nicht antwortet
    const sec = bkNowT0 ? Math.max(0, Math.round((Date.now() - bkNowT0) / 1000)) : 0;
    note($('abNote'), (EN ? 'backing up … ' : 'sichere … ') + bkMs(sec) + bkProgText(bkProg));
  }
  function bkNowShow(n) {
    clearTimeout(bkNowTimer); bkNowTimer = null;
    if (!n) return;
    $('abNow').disabled = !!n.running; $('abNow').classList.toggle('busy', !!n.running);
    if (n.running) {
      bkNowT0 = Date.now() - 1000 * (n.elapsed || 0);
      bkProg = n.progress || null;
      bkNowTick();
      bkPoll(1500);
    } else if (bkNowWatch) {
      bkNowWatch = false; bkNowT0 = 0; bkProg = null;
      if (n.error) note($('abNote'), 'Fehler: ' + n.error, true);
      else if (n.result) note($('abNote'), `✓ gesichert: ${n.result.file} (${fmtSize(n.result.size || 0)})`);
      loadBackup();
    }
  }
  let bkNowWatch = false;
  $('abNow').addEventListener('click', async () => {
    $('abNow').disabled = true; $('abNow').classList.add('busy');
    note($('abNote'), EN ? 'backing up … 0:00' : 'sichere … 0:00');
    try { const d = await abPost({ run_now: true }); bkNowWatch = true; bkNowShow(d.now); }
    catch (e) { $('abNow').disabled = false; $('abNow').classList.remove('busy'); note($('abNote'), 'Fehler: ' + e.message, true); }
  });
  let bkWaiting = null, bkSizes = null;
  function bkSums() {                     // Summe der angehakten Bausteine (Einstellungen sind immer dabei)
    if (!bkSizes) return;
    document.querySelectorAll('[data-bsum]').forEach(el => {
      const attr = el.dataset.bsum;
      const sum = (bkSizes.settings || 0) + [...document.querySelectorAll(`[${attr}]:checked`)].reduce((a, x) => a + ((bkSizes.parts || {})[x.getAttribute(attr)] || 0), 0);
      el.textContent = (EN ? 'Together about ' : 'Zusammen etwa ') + fmtSize(sum) + (EN ? ' (before packing; recordings hardly get smaller)' : ' (vor dem Packen; Aufnahmen werden kaum kleiner)');
    });
  }
  document.addEventListener('change', e => { if (e.target.matches && e.target.matches('[data-bp], [data-abp]')) bkSums(); });
  async function loadBackup() {
    let d; try { d = await api('/api/backup/info'); } catch (e) { return; }
    const sz = d.sizes || {};
    { const el = document.querySelector('[data-bs=settings]'); if (el && sz.settings != null) el.textContent = '≈ ' + fmtSize(sz.settings); }
    // Größe an jedem Häkchen – bei „Jetzt sichern“ und bei der automatischen Sicherung (1.8.119), dazu die Summe
    for (const [k, v] of Object.entries(sz.parts || {})) document.querySelectorAll(`[data-bsp=${k}]`).forEach(el => { el.textContent = v ? '≈ ' + fmtSize(v) : (EN ? '(empty)' : '(leer)'); });
    bkSizes = sz; bkSums();
    bkShowUpload(d.upload);
    renderAutoBackup(d);
    loadStorage();
    if (!bkNowTimer) api('/api/backup/now').then(n => { if (n.running) { bkNowWatch = true; bkNowShow(n); } }).catch(() => {});   // läuft schon (andere Seite)
    if (d.pending) note($('bkNote'), 'Wird eingespielt, sobald kein Scan und kein Überflug läuft …');
    if (bkWaiting && !d.pending && !d.upload) { clearInterval(bkWaiting); bkWaiting = null; note($('bkNote'), '✓ eingespielt – die Seite lädt neu'); setTimeout(() => location.reload(), 4000); }
  }
  // ---------- Sicherungsziel: USB-Stick/-Festplatte oder Netzwerkfreigabe ----------
  let stoData = null;
  async function loadStorage() {
    // die Liste der gespeicherten Sicherungen braucht etwas (Stick/Freigabe/Server): drehender VFO-Knopf (1.8.158)
    $('stoLoading').hidden = false;
    try { stoData = await api('/api/storage'); } catch (e) { $('stoLoading').hidden = true; return; }
    $('stoLoading').hidden = true;
    renderStorage();
  }
  function renderStorage() {
    const d = stoData; if (!d) return;
    const t = d.target || {}, u = d.usb || {}, n = d.nas || {};
    let tgt;
    if (t.kind === 'remote') tgt = '';
    else if (!d.helper) tgt = '<span class="warn-text">Für USB-Stick und Netzwerkfreigabe einmal „Jetzt aktualisieren“ (System → Update) – danach geht es hier.</span>';
    else if (t.kind === 'usb') tgt = u.mounted ? `✓ Sicherungen gehen auf den USB-Stick <b>${esc(t.label || '')}</b> · ${u.free_gb ?? '?'} GB frei · Ordner <code>${esc(u.dir)}</code>`
      : u.ejected ? `USB-Stick <b>${esc(t.label || '')}</b> ist ausgeworfen – kann abgezogen werden. Wieder angesteckt, wird er von selbst eingehängt.`
      : `<span class="warn-text">USB-Stick <b>${esc(t.label || '')}</b> steckt nicht${u.error ? ' (' + esc(u.error) + ')' : ''} – beim Anstecken wird er von selbst eingehängt.</span>`;
    else if (t.kind === 'nas') tgt = n.mounted ? `✓ Sicherungen gehen auf die Netzwerkfreigabe <b>${esc(t.share)}</b> · ${n.free_gb ?? '?'} GB frei`
      : `<span class="warn-text">Netzwerkfreigabe <b>${esc(t.share)}</b> nicht erreichbar${n.error ? ' (' + esc(n.error) + ')' : ''} – wird alle 10 min neu versucht.</span>`;
    if (t.kind === 'remote') {
      const r = d.remote || {}, rn = ((r.types || {})[t.rtype] || {}).name || t.rtype;
      tgt = !r.rclone ? '<span class="warn-text">rclone fehlt – einmal „Jetzt aktualisieren“ (System → Update), das installiert es.</span>'
        : r.error ? `<span class="warn-text">${esc(rn)} <b class="no-i18n">${esc(t.host)}</b> zuletzt nicht erreichbar (${esc(r.error)}).</span>`
        : `✓ Sicherungen gehen per ${esc(rn)} auf <b class="no-i18n">${esc(t.host)}</b> · Ordner <code class="no-i18n">${esc(r.dir || '')}</code>`;
    }
    else tgt = 'Noch kein Ziel gewählt.';
    $('stoTarget').innerHTML = tgt;
    // Sicherung geht nicht auf einen USB-Stick: deutlich zeigen, wohin (1.8.111); aktives Ziel grün umrandet
    $('stoTarget').classList.toggle('sto-elsewhere', t.kind === 'nas' || t.kind === 'remote');
    $('stoNasBox').classList.toggle('sto-active', t.kind === 'nas' && !!n.mounted);
    $('stoRemBox').classList.toggle('sto-active', t.kind === 'remote' && !!(d.remote || {}).rclone && !(d.remote || {}).error);
    remRender(d);
    const drv = d.drives || [];
    $('stoDrives').innerHTML = !d.helper ? '' : drv.length ? drv.map(x => {
      const mine = t.kind === 'usb' && t.uuid === x.uuid;
      const name = esc(x.label || x.model || 'Datenträger');
      let act;
      if (mine && u.mounted) act = `<span class="badge badge-prot">IN BENUTZUNG</span> <button class="btn btn-small" type="button" data-sto="eject">Auswerfen</button>`;
      else if (mine && u.ejected) act = '<span class="muted">ausgeworfen – kann abgezogen werden</span>';
      else if (!x.supported) act = `<span class="muted">${esc(x.fs_name)} wird nicht unterstützt</span>`;
      else if (x.mounted_at && !mine) act = `<span class="muted">eingehängt unter ${esc(x.mounted_at)}</span>`;
      else act = `<button class="btn btn-small" type="button" data-sto="usb" data-uuid="${esc(x.uuid)}">Für Sicherungen verwenden</button>`;
      const fill = x.free_gb != null ? ` · ${x.free_gb} GB ${EN ? 'free' : 'frei'}${x.used_pct != null ? ` (${x.used_pct} % ${EN ? 'used' : 'belegt'})` : ''}` : '';
      const state = x.readonly ? ` · <span class="warn-text">${EN ? 'read-only – check the file system' : 'nur lesbar – Dateisystem prüfen'}</span>`
        : x.mounted_at || (mine && u.mounted) ? ` · <span class="ok-text">${EN ? 'OK' : 'in Ordnung'}</span>` : '';
      return `<div class="sto-drive${mine && u.mounted ? ' sto-active' : ''}"><span><b class="no-i18n">${name}</b> <small class="muted">${esc(x.fs_name)} · ${x.size_gb} GB${fill}${state}</small></span> ${act}</div>`;
    }).join('') : '<p class="hint">Kein USB-Stick und keine USB-Festplatte erkannt – einstecken, die Liste aktualisiert sich von selbst.</p>';
    $('stoNasSum').textContent = t.kind === 'nas' ? (n.mounted ? (EN ? 'connected' : 'verbunden') : (EN ? 'not reachable' : 'nicht erreichbar')) : '';
    { const nt = t.kind === 'nas' ? t : ((d.saved || {}).nas || {});        // auch nicht aktiv: zuletzt benutzte Freigabe
      if (nt.share && !document.activeElement.closest?.('#stoNasBox')) { $('nasShare').value = nt.share || ''; $('nasUser').value = nt.user || ''; }
      $('nasForget').hidden = !(t.kind === 'nas' || nt.share);
      if (t.kind !== 'nas' && nt.share) $('stoNasSum').textContent = EN ? 'saved, not in use' : 'gespeichert, nicht in Benutzung'; }
    const bks = d.backups || [];
    $('stoBackupsWrap').hidden = !bks.length;
    $('stoBackups').innerHTML = bks.slice(0, 30).map(b => `<tr><td class="no-i18n">${esc(tfmt(b.mtime, { date: true, year: true }))}</td>
      <td>${esc(b.where)}${b.host && b.host !== d.host ? ` · <span class="no-i18n">${esc(b.host)}</span>` : ''}</td><td>${{ settings: 'Einstellungen', data: '+ Daten', all: '+ Aufnahmen', custom: 'Auswahl' }[b.scope] || ''}</td>
      <td>${fmtSize(b.size)}</td><td><button class="btn btn-small" type="button" data-sto-restore="${esc(b.path)}">Prüfen …</button> <button class="btn btn-small btn-danger" type="button" data-sto-delete="${esc(b.path)}" data-name="${esc(b.name || '')}" title="${EN ? 'Delete this backup' : 'Diese Sicherung löschen'}">${EN ? 'Delete' : 'Löschen'}</button></td></tr>`).join('');
  }
  $('stoDrives').addEventListener('click', async e => {
    const b = e.target.closest('[data-sto]'); if (!b) return;
    b.disabled = true;
    try {
      if (b.dataset.sto === 'usb') { note($('stoNote'), 'hänge ein …'); stoData = await post('/api/storage/usb', { uuid: b.dataset.uuid }); note($('stoNote'), '✓ USB-Stick wird für Sicherungen verwendet'); }
      else { stoData = await post('/api/storage/eject'); note($('stoNote'), '✓ ausgeworfen – der Stick kann jetzt abgezogen werden'); }
      renderStorage();
      loadBackup();
    } catch (err) { note($('stoNote'), 'Fehler: ' + err.message, true); b.disabled = false; }
  });
  $('nasUse').addEventListener('click', async () => {
    note($('stoNote'), 'verbinde …'); $('nasUse').disabled = true;
    try {
      stoData = await post('/api/storage/nas', { share: $('nasShare').value, user: $('nasUser').value, password: $('nasPass').value });
      $('nasPass').value = ''; renderStorage(); note($('stoNote'), '✓ Netzwerkfreigabe wird für Sicherungen verwendet'); loadBackup();
    } catch (err) { note($('stoNote'), 'Fehler: ' + err.message, true); }
    $('nasUse').disabled = false;
  });
  $('nasForget').addEventListener('click', async () => {
    if (!confirm('Netzwerkfreigabe trennen und die gespeicherten Zugangsdaten löschen?')) return;
    try { stoData = await post('/api/storage/nas/forget'); renderStorage(); note($('stoNote'), '✓ getrennt'); loadBackup(); }
    catch (err) { note($('stoNote'), 'Fehler: ' + err.message, true); }
  });
  // ---------- Server / Cloud (1.8.94): FTP, FTPS, SFTP, Nextcloud – Passwort geht nur hin, nie zurück ----------
  const REM_PORTS = { ftp: [21, 2121], ftps: [21, 990, 2121], sftp: [22, 2222], nextcloud: [443, 80, 8080, 8443] };
  function remPorts(type, cur) {
    const list = REM_PORTS[type] || [21];
    const opts = cur && !list.includes(+cur) ? [...list, +cur] : list;
    $('remPort').innerHTML = opts.map(p => `<option value="${p}">${p}${p === list[0] ? ' (Standard)' : ''}</option>`).join('');
    $('remPort').value = String(cur && opts.includes(+cur) ? cur : list[0]);
    $('remInsecureRow').hidden = !['ftps', 'nextcloud'].includes(type);
    $('remUser').placeholder = type === 'ftp' ? 'leer = anonymous' : '';
  }
  function remRender(d) {
    const t0 = d.target || {}, mine = t0.kind === 'remote', r = d.remote || {};
    // nicht aktiv: die zuletzt benutzten Server-Angaben stehen trotzdem im Formular (1.8.121)
    const t = mine ? t0 : ((d.saved || {}).remote || {});
    $('stoRemSum').textContent = mine ? (r.error ? (EN ? 'not reachable' : 'nicht erreichbar') : (EN ? 'in use' : 'in Benutzung')) : (t.host ? (EN ? 'saved, not in use' : 'gespeichert, nicht in Benutzung') : '');
    $('remForget').hidden = !(mine || t.host); $('remTest').hidden = !mine;
    if (t.rtype && !document.activeElement.closest?.('#stoRemBox')) {
      $('remType').value = t.rtype; remPorts(t.rtype, t.port);
      $('remHost').value = t.host || ''; $('remUser').value = t.user || ''; $('remFolder').value = t.folder || '';
      $('remInsecure').checked = !!t.insecure;
      $('remPass').placeholder = r.password ? (EN ? '•••••• stored – leave empty to keep' : '•••••• gespeichert – leer lassen zum Behalten') : '';
    }
  }
  remPorts($('remType').value);
  $('remType').addEventListener('change', () => remPorts($('remType').value));
  const remBody = () => ({ rtype: $('remType').value, host: $('remHost').value, port: +$('remPort').value, user: $('remUser').value,
                          password: $('remPass').value, folder: $('remFolder').value, insecure: $('remInsecure').checked });
  async function remSend(url, busy, ok) {
    note($('stoNote'), busy); $('remUse').disabled = $('remTest').disabled = true;
    try { stoData = await post(url, remBody()); $('remPass').value = ''; renderStorage(); note($('stoNote'), ok); loadBackup(); }
    catch (err) { note($('stoNote'), 'Fehler: ' + err.message, true); }
    $('remUse').disabled = $('remTest').disabled = false;
  }
  $('remUse').addEventListener('click', () => remSend('/api/storage/remote', 'verbinde und schreibe eine Testdatei …', '✓ Server wird für Sicherungen verwendet'));
  $('remTest').addEventListener('click', () => remSend('/api/storage/remote/test', 'prüfe …', '✓ Verbindung geht – Testdatei geschrieben und wieder gelöscht'));
  $('remForget').addEventListener('click', async () => {
    if (!confirm('Server als Sicherungsziel entfernen und die gespeicherten Zugangsdaten löschen? Die Sicherungen auf dem Server bleiben.')) return;
    try { stoData = await post('/api/storage/remote/forget'); renderStorage(); note($('stoNote'), '✓ entfernt'); loadBackup(); }
    catch (err) { note($('stoNote'), 'Fehler: ' + err.message, true); }
  });
  $('stoBackups').addEventListener('click', async e => {
    const del = e.target.closest('[data-sto-delete]');
    if (del) {                            // einzelne Sicherung löschen (1.8.119), z. B. wenn der Stick voll ist
      if (!confirm((EN ? 'Really delete this backup?\n' : 'Diese Sicherung wirklich löschen?\n') + del.dataset.name)) return;
      del.disabled = true; note($('bkNote'), EN ? 'deleting …' : 'lösche …');
      try { stoData = await post('/api/storage/delete', { path: del.dataset.stoDelete }); renderStorage(); loadBackup(); note($('bkNote'), (EN ? '✓ deleted: ' : '✓ gelöscht: ') + del.dataset.name); }
      catch (err) { del.disabled = false; note($('bkNote'), 'Fehler: ' + err.message, true); }
      return;
    }
    const b = e.target.closest('[data-sto-restore]'); if (!b) return;
    note($('bkNote'), b.dataset.stoRestore.startsWith('remote:') ? 'hole die Sicherung vom Server …' : 'lese die Sicherung …');
    try { const d = await post('/api/storage/restore', { path: b.dataset.stoRestore }); bkShowUpload(d.upload); note($('bkNote'), '✓ geprüft – unten „Einspielen“ drücken, wenn es die richtige ist');
          $('bkUploaded').scrollIntoView({ behavior: 'smooth', block: 'center' }); }
    catch (err) { note($('bkNote'), 'Fehler: ' + err.message, true); }
  });
  setInterval(() => { if (panelOpen('panel-backup')) loadStorage(); }, 15000);
  document.querySelectorAll('[data-bp]').forEach(r => r.addEventListener('change', bkLink));
  $('bkSecrets').addEventListener('change', bkLink);   // Auswahl (none/encrypted)
  bkLink();
  $('bkUpload').addEventListener('click', () => {
    const f = $('bkFile').files[0];
    if (!f) { note($('bkNote'), 'Erst eine Sicherungsdatei wählen', true); return; }
    const xhr = new XMLHttpRequest();                    // XHR statt fetch: Fortschritt beim Hochladen großer Dateien
    xhr.open('POST', '/api/backup/upload');
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = e => { if (e.lengthComputable) note($('bkNote'), `Hochladen … ${Math.round(e.loaded / e.total * 100)} %`); };
    xhr.onload = () => {
      let d = {}; try { d = JSON.parse(xhr.responseText); } catch (e) { }
      if (xhr.status >= 200 && xhr.status < 300 && d.ok) { note($('bkNote'), '✓ Datei geprüft – Inhalt unten'); bkShowUpload(d.upload); }
      else note($('bkNote'), 'Fehler: ' + (d.error || xhr.status), true);
    };
    xhr.onerror = () => note($('bkNote'), 'Fehler beim Hochladen', true);
    xhr.send(f);
  });
  $('bkRestore').addEventListener('click', async () => {
    if (!confirm('Diese Sicherung einspielen? Einstellungen und Datenbestände werden ersetzt (der bisherige Stand wird zur Seite gelegt). Danach starten die Dienste neu.')) return;
    try { await post('/api/backup/restore', { password: $('bkPass').value }); $('bkPass').value = ''; note($('bkNote'), 'Wird eingespielt, sobald kein Scan und kein Überflug läuft …'); clearInterval(bkWaiting); bkWaiting = setInterval(loadBackup, 3000); }
    catch (e) { note($('bkNote'), 'Fehler: ' + e.message, true); }
  });
  $('bkDiscard').addEventListener('click', async () => {
    try { await post('/api/backup/restore', { cancel: true }); bkShowUpload(null); note($('bkNote'), 'verworfen'); } catch (e) { note($('bkNote'), 'Fehler: ' + e.message, true); }
  });

  const sysVisible = () => document.visibilityState === 'visible' && !$('panel-system').closest('[hidden]');
  loadSystem(); setInterval(() => { if (panelOpen('panel-system')) loadSystem(); }, 30000);   // aktualisiert sich selbst (1.8.118: Knopf weg)
  // Seite wieder sichtbar (Handy aus der Tasche, Tab gewechselt) oder Netz zurück: sofort neu laden statt bis zum
  // nächsten Takt alte Werte zu zeigen – Browser bremsen Takte im Hintergrund stark (1.8.76)
  let backT = 0;
  const comeBack = () => {
    if (document.visibilityState !== 'visible' || Date.now() - backT < 3000) return;
    backT = Date.now();
    loadNotices();
    lazyRun(true);                                   // alle offenen Karten frisch
    document.dispatchEvent(new CustomEvent('hsp:back'));
  };
  document.addEventListener('visibilitychange', comeBack);
  window.addEventListener('online', comeBack);
  window.addEventListener('focus', comeBack);

  // ---------- System: Jetzt (alle 5 s, liest nur /proc und /sys) ----------
  const ACT_TEXT = { idle: 'Leerlauf', scan: 'Scan läuft', live: 'Live-Empfang', sat: 'Überflug wird aufgenommen' };
  let sysMemTotal = null;
  const lvl = (v, w, b) => v == null ? '' : v >= b ? 'bad' : v >= w ? 'warn' : '';
  const fmtUp = h => h >= 48 ? `${Math.round(h / 24)} Tage` : `${h} h`;
  // Kacheln „Jetzt“ und „Hesperos DX“ – auch auf der Übersicht (1.8.95)
  function sysNowTiles(s) {
    const tiles = [], warn = [];
    const tile = (val, label, cls = '') => tiles.push(`<div class="stat ${cls}"><b>${val}</b><span>${label}</span></div>`);
    const c = s.cpu || {}, m = s.mem || {};
    if (c.total != null) tile(`${Math.round(c.total)} %`, 'Prozessor gesamt', lvl(c.total, 70, 90));
    if (s.temp_c != null) tile(`${s.temp_c.toFixed(1)} °C`, 'CPU-Temperatur', lvl(s.temp_c, 70, 80));
    if (c.freq_mhz) tile(`${c.freq_mhz} MHz`, c.freq_max_mhz ? `Takt (höchstens ${c.freq_max_mhz} MHz)` : 'Takt');
    if (s.load) tile(s.load[0].toFixed(2), `Last 1 min (5 min ${s.load[1].toFixed(2)} · 15 min ${s.load[2].toFixed(2)}, ${s.pi.cores} Kerne)`, lvl(s.load[0] / (s.pi.cores || 1), 1, 2));
    if (m.total) {
      sysMemTotal = m.total;
      tile(`${m.available} MB`, `Arbeitsspeicher verfügbar von ${m.total} MB`, m.available < 120 ? 'bad' : m.available < 200 ? 'warn' : '');
      tile(m.swap_total ? `${m.swap_used} MB` : 'aus', m.swap_total ? `Swap belegt von ${m.swap_total} MB` : 'Swap',
           m.swap_zram_only ? lvl(m.swap_used, 0.5 * m.swap_total, 0.8 * m.swap_total) : lvl(m.swap_used, 100, 300));   // zram: Auslagern ruhender Seiten ist normal
      if (m.available < 200) warn.push('Wenig freier Arbeitsspeicher – Überflüge und Scans können sich verzögern.');
      const zramTight = m.swap_zram_only && (m.available < 200 || (m.swap_total && m.swap_used > 0.8 * m.swap_total));
      if (m.swap_zram_only ? zramTight : m.swap_used >= 100) warn.push(m.swap_zram_only
        ? 'Arbeitsspeicher knapp – der Pi komprimiert ausgelagerte Daten im RAM (zram; schont die Speicherkarte, kostet etwas Rechenzeit). Ist zram voll, muss der Kernel einen Prozess beenden – in der Prozessliste steht, wer den Speicher belegt.'
        : 'Der Pi lagert auf die Speicherkarte aus (Swap) – das bremst alles. In der Prozessliste steht, wer den Speicher belegt.');
    }
    if (s.temp_c >= 80) warn.push('CPU sehr heiß – ab etwa 80 °C drosselt der Pi den Takt.');
    return { html: tiles.join(''), warn };
  }
  async function sysActTiles(s, onlyPlugged) {     // onlyPlugged: Übersicht – nicht Angestecktes weglassen (1.8.104)
    let hw = (lastStatus && lastStatus.hardware) || null;
    if (!hw) { try { hw = (await api('/api/status')).hardware || null; } catch (e) { /* kommt mit der nächsten Anzeige */ } }
    const at = [];
    if (!(onlyPlugged && s.activity === 'idle'))     // Übersicht: „Leerlauf“ sagt nichts – nur zeigen, wenn etwas läuft (1.8.110)
      at.push(`<div class="stat ${s.activity === 'idle' ? '' : 'act-on'}"><b>${ACT_TEXT[s.activity] || s.activity}</b><span>gerade</span></div>`);
    if (s.backup && s.backup.running) {               // laufende Sicherung mit Fortschritt (1.8.118)
      const p = s.backup.progress || {}, pc = (a, b) => b ? Math.min(100, Math.round(100 * a / b)) : null;
      const q = p.phase === 'upload' ? (p.total ? (p.pct ?? pc(p.sent, p.total)) : null) : pc(p.raw_done || 0, p.raw_total);
      const what = p.phase === 'upload' ? (EN ? 'uploading' : 'lädt hoch') : p.phase === 'finish' ? (EN ? 'finishing' : 'stellt fertig') : (EN ? 'packing' : 'packt');
      at.push(`<div class="stat act-on" title="${EN ? 'Details: System → Maintenance → Backup' : 'Einzelheiten: System → Wartung → Sicherung'}"><b>${EN ? 'Backup' : 'Sicherung'} ${q != null ? q + ' %' : '…'}</b><span>${what} · ${bkMs(s.backup.elapsed || 0)}</span></div>`);
    }
    if (hw) {
      // angesteckt = grün, nicht angesteckt = grau – ein Zustand, kein Fehler (1.8.66: nie mehr rot/gelb)
      if (hw.rtlsdr.present || !onlyPlugged)
        at.push(`<div class="stat ${hw.rtlsdr.present ? 'plugged' : 'idle'}"><b>${hw.rtlsdr.present ? 'steckt' : 'nicht angesteckt'}</b><span>Haupt-Stick${hw.rtlsdr.label ? ': <span class="no-i18n">' + esc(hw.rtlsdr.label) + '</span>' : ''}</span></div>`);
      if (hw.pmsdr.present || hw.pmsdr.usb || !onlyPlugged)       // PMSDR ohne Soundkarte bleibt (das ist ein Problem)
        at.push(`<div class="stat ${hw.pmsdr.present ? 'plugged' : hw.pmsdr.usb ? 'warn' : 'idle'}"><b>${hw.pmsdr.present ? 'steckt' : hw.pmsdr.usb ? 'ohne Soundkarte' : 'nicht angesteckt'}</b><span>PMSDR (Kurzwelle)</span></div>`);
    }
    return at.join('');
  }
  async function loadOvSys() {
    let s; try { s = await api('/api/system/live'); } catch (e) { $('ovSysAge').textContent = '· keine Verbindung'; return; }
    if (curView !== 'overview') return;
    const nt = sysNowTiles(s);
    $('ovSysAge').textContent = '';                 // die Uhr steht oben – hier keine zweite (1.8.105)
    $('ovSysNow').innerHTML = nt.html + await sysActTiles(s, true);   // eine Reihe: Werte und Geräte
  }
  async function loadSysLive() {
    let s; try { s = await api('/api/system/live'); } catch (e) { $('sysLiveAge').textContent = '· keine Verbindung'; return; }
    if (s.time_sync != null && sysTimeSync != null && s.time_sync !== sysTimeSync) loadSystem();   // z. B. NTP gerade synchron
    $('sysLiveAge').textContent = '· ' + tfmt(s.t, { date: false, sec: true });
    const c = s.cpu || {}, m = s.mem || {};
    const { html, warn } = sysNowTiles(s);
    $('sysNow').innerHTML = html;
    $('sysCores').innerHTML = (c.cores || []).map((v, i) => `<div class="corebar"><span>${i + 1}</span><div class="bar"><i class="${lvl(v, 70, 90)}" style="width:${Math.min(100, v)}%"></i></div><b>${Math.round(v)} %</b></div>`).join('');
    if (m.total) {
      const pct = x => (100 * x / m.total).toFixed(1);
      $('sysMemBar').innerHTML = `<i class="m-used" style="width:${pct(m.used)}%"></i><i class="m-cache" style="width:${pct(m.cache)}%"></i>`;
      $('sysMemLegend').innerHTML = `<span><i class="m-used"></i>Programme ${m.used} MB</span><span><i class="m-cache"></i>Zwischenspeicher ${m.cache} MB</span><span><i class="m-free"></i>frei ${m.free} MB</span>`;
    }
    $('sysNowNote').innerHTML = warn.map(w => `<span>${esc(w)}</span>`).join(' ');
    $('sysNowNote').classList.toggle('warn-text', warn.length > 0);
    // Hesperos DX
    $('sysActivity').innerHTML = await sysActTiles(s);
    const procs = s.procs || [];
    const ownSum = procs.reduce((a, p) => a + p.rss_mb, 0), swapSum = procs.reduce((a, p) => a + (p.swap_mb || 0), 0);
    // ausgelagert (1.8.198): ohne diese Zeile sah der Webserver mit 300 MB harmlos aus, war aber 1,1 GB groß
    const swapTxt = mb => mb >= 5 ? `<br><small class="muted">+ ${mb.toFixed(0)} MB ${EN ? 'swapped out' : 'ausgelagert'}</small>` : '';
    $('sysProcs').innerHTML = procs.map(p => `<tr><td>${p.label ? esc(p.label) + ' <small class="muted no-i18n">' + esc(p.name) + '</small>' : '<span class="no-i18n">' + esc(p.name) + '</span>'}</td><td class="num ${lvl(p.rss_mb + (p.swap_mb || 0), 250, 450)}">${p.rss_mb.toFixed(0)} MB${swapTxt(p.swap_mb || 0)}</td><td class="num">${p.cpu == null ? '–' : p.cpu.toFixed(1) + ' %'}</td></tr>`).join('')
      + `<tr class="muted"><td>Hesperos DX zusammen</td><td class="num">${ownSum.toFixed(0)} MB${swapTxt(swapSum)}</td><td></td></tr><tr class="muted"><td>übrige Prozesse</td><td class="num">${s.other_rss_mb} MB</td><td></td></tr>`;
    // Pi
    const pi = s.pi || {}, n = s.net || {};
    // Adresse zum Anklicken (für alle, die die schöne .local-Adresse übersehen haben), Netz-Einzelheiten mit MAC
    const port = location.port ? ':' + location.port : '';
    const lnk = h => `<a href="http://${esc(h)}${port}/">http://${esc(h)}${port}</a>`;
    const kv = [['Modell', pi.model], ['System', pi.os], ['Kernel', pi.kernel], ['Python', pi.python], ['Rechnername', n.hostname],
      n.hostname ? ['Im Netz', { html: lnk(n.hostname + '.local') + (n.ip ? ' · ' + lnk(n.ip) : '') }] : null,
      ['IP-Adresse', n.ip], ['Router', n.gateway], n.dns && n.dns.length ? ['Namensserver', n.dns.join(', ')] : null];
    for (const f of n.ifaces || []) {
      if (f.wifi) {
        const det = f.ssid ? [`„${f.ssid}“`, f.band && f.channel ? `${EN ? String(f.band).replace(',', '.') : f.band}, ${EN ? 'channel' : 'Kanal'} ${f.channel}` : f.band, f.signal_dbm != null ? `${f.signal_dbm} dBm` : null,
                              f.tx ? `${f.tx.replace(' MBit/s', '')} MBit/s` : null].filter(Boolean).join(' · ') : (EN ? 'not connected' : 'nicht verbunden');
        kv.push([`WLAN (${f.name})`, det]);
      } else {
        kv.push([`Kabel (${f.name})`, f.ipv4 && f.ipv4.length ? `${EN ? 'connected' : 'verbunden'}${f.speed_mbit ? ' · ' + f.speed_mbit + ' MBit/s' : ''}` : (EN ? 'not connected' : 'nicht verbunden')]);
      }
    }
    kv.push(['läuft seit', s.uptime_h != null ? fmtUp(s.uptime_h) : null]);
    $('sysPi').innerHTML = kv.filter(x => x && x[1] != null).map(([k, v]) => `<dt>${k}</dt><dd class="no-i18n">${v && v.html ? v.html : esc(v)}</dd>`).join('');
  }

  // ---------- System: Geräte (SDR-Sticks) ----------
  const ROLE_TEXT = { main: 'Haupt-Stick', spare: 'Reserve', ignore: 'ignoriert', '': 'neu – noch nicht festgelegt' };
  let sticksEditing = false, sticksDirty = false, sticksLast = '';
  function fmtSeen(t) { return tfmt(t, { date: true }); }
  let sticksData = { sticks: [] };
  // PMSDR unter System → Geräte (1.8.275): Platine, Soundkarte, Steuerung; I/Q tauschen, Frequenzkorrektur
  function pmsdrRender(p) {
    if (!p) return;
    const ok = v => v ? '✓' : '✗';
    const ctl = p.control === 'active' ? (EN ? 'running' : 'läuft') : p.control === 'fehlt' ? (EN ? 'program missing (install the update)' : 'Programm fehlt (Update einspielen)') : (EN ? 'not running' : 'läuft nicht');
    $('pmsdrState').textContent = p.present && p.control === 'active' ? (EN ? 'ready' : 'bereit') : !p.usb && !p.audio ? (EN ? 'not plugged in' : 'nicht angesteckt') : (EN ? 'incomplete' : 'unvollständig');
    $('pmsdrParts').innerHTML = [`${ok(p.usb)} ${EN ? 'board (USB)' : 'Platine (USB)'}`,
      `${ok(p.audio)} ${EN ? 'sound card' : 'Soundkarte'}${p.card ? ` <span class="no-i18n">${esc(p.card)}</span>` : (EN ? ' (Aureon or UCA202 with line input)' : ' (Aureon oder UCA202 mit Line-Eingang)')}`,
      p.usb ? `${ok(p.control === 'active')} ${EN ? 'control' : 'Steuerung'}: ${ctl}` : ''].filter(Boolean).join(' · ');
    if (document.activeElement !== $('pmsdrConj')) $('pmsdrConj').checked = !!p.conj;
    if (document.activeElement !== $('pmsdrPpm')) $('pmsdrPpm').value = p.ppm;
  }
  async function pmsdrSave(body) {
    try { const d = await post('/api/pmsdr', body); pmsdrRender(d.pmsdr); note($('pmsdrNote'), EN ? '✓ saved – applies to the next scan, Live start and beacon round' : '✓ gespeichert – gilt ab dem nächsten Scan, Live-Start und der nächsten Bakenrunde'); }
    catch (err) { note($('pmsdrNote'), 'Fehler: ' + I18N.t(err.message), true); }
  }
  $('pmsdrConj').addEventListener('change', () => pmsdrSave({ conj: $('pmsdrConj').checked }));
  $('pmsdrPpm').addEventListener('change', () => pmsdrSave({ ppm: $('pmsdrPpm').value }));
  function renderSticks(d) {
    pmsdrRender(d.pmsdr);
    const js = JSON.stringify(d);
    if (js === sticksLast) return;                         // nichts geändert: nicht neu zeichnen (kein Flackern)
    sticksLast = js;
    sticksData = d;
    const list = d.sticks || [];
    $('sticksNew').hidden = !d.pending;
    $('sticksNew').textContent = d.pending ? 'Neuer Stick erkannt – bitte festlegen, was er sein soll. Bis dahin benutzt Hesperos DX ihn nicht.' : '';
    {                                                   // Kurzzustand: welcher Stick arbeitet
      const used = list.find(x => x.in_use);
      const mainMissing = list.some(x => x.role === 'main') && !d.main_present;
      cardStatus('panel-sticks', used ? (EN ? `${used.label} in use` : `${used.label} wird benutzt`)
        : list.some(x => x.kind === 'rtl') ? (EN ? 'no stick in use' : 'kein Stick in Benutzung') : (EN ? 'no SDR stick' : 'kein SDR-Stick'),
        d.pending > 0 || (mainMissing && !used));
    }
    if (!list.length) { $('sticksList').innerHTML = '<div class="muted">Kein SDR-Stick angesteckt.</div>'; return; }
    // mehrere RTL-Sticks im Spiel (angesteckt oder eingetragen)? Dann ist die Rolle wichtig, sonst nicht (1.8.36)
    const manySticks = d.rtl_present > 1 || list.filter(x => x.kind === 'rtl' && x.role !== 'ignore').length > 1 && !list.some(x => x.single);
    $('sticksList').innerHTML = list.map(r => {
      const role = r.role || '';
      const badge = r.kind === 'other' ? '<span class="badge">nicht unterstützt</span>'
        : (r.single && role === '' ? '' : `<span class="badge ${role === 'main' ? 'b-main' : role === '' ? 'b-new' : ''}">${ROLE_TEXT[role]}</span>`)
          + (r.in_use && role === 'spare' ? ` <span class="badge b-main">${EN ? 'STEPPING IN' : 'SPRINGT EIN'}</span>` : '')
          + (r.single && role !== 'main' && role !== 'spare' ? ` <span class="badge b-main">${EN ? 'IN USE (ONLY STICK)' : 'WIRD BENUTZT (EINZIGER STICK)'}</span>` : '');
      const where = r.present ? `steckt · Port ${esc(r.port || '?')}` : `zuletzt gesehen ${fmtSeen(r.last_seen)}`;
      const cp = r.caps, fmtR = h => h >= 1e9 ? (h / 1e9).toFixed(2).replace('.', DS) + ' GHz' : h >= 1e6 ? Math.round(h / 1e6) + ' MHz' : Math.round(h / 1e3) + ' kHz';
      const capTxt = cp ? `${fmtR(cp.hf_ok ? cp.min_hz : Math.max(cp.min_hz, 24e6))} – ${fmtR(cp.max_hz)}${cp.hf_ok ? (cp.hf === 'upconverter' ? ' · Kurzwelle über den eingebauten Aufwärtsmischer' : ' · Kurzwelle per Direktabtastung') : cp.hf ? ' · Kurzwelle möglich, aber: ' + esc(cp.hf_why) : ''}` : null;
      const info = [`Seriennummer <span class="no-i18n">${esc(r.serial || '–')}</span>`, r.kind === 'rtl' ? `Tuner <span class="no-i18n">${esc(r.tuner || '?')}</span>` : null, capTxt].filter(Boolean).join(' · ');
      const warn = [];
      if (r.duplicate) warn.push('Dieser Stick lässt sich nicht sicher über seine Seriennummer ansprechen (gleiche Nummer wie ein anderer Stick, oder eine Nummer wie 00000001, die rtl_sdr als Gerätenummer liest). Hesperos DX nimmt dann die USB-Reihenfolge – die kann sich ändern. Eigene Seriennummer schreiben (dafür die anderen Sticks abziehen).');
      else if (r.generic && r.present && d.rtl_present > 1) warn.push('Seriennummer ab Werk (bei vielen Sticks gleich). Solange nur ein solcher Stick steckt, kein Problem – sonst eigene Nummer schreiben.');
      if (r.v4) warn.push('RTL-SDR Blog V4/V4L: braucht den neueren rtl-sdr-Treiber (sudo bash bin/build_rtlsdr_blog.sh), sonst stimmt er falsch ab.');
      if (r.note) warn.push(r.note + ' – dieser Eintrag kann vergessen werden.');
      let body = '';
      if (r.kind === 'rtl') {
        body = `<div class="stick-form" data-key="${esc(r.key)}" data-role="${esc(role)}">
          ${manySticks ? `<label class="field" title="Rolle: Haupt-Stick = wird für Scan, Satelliten und Live benutzt. Reserve = springt ein, wenn der Haupt-Stick fehlt (nur wenn genau eine Reserve steckt), sonst unbenutzt. Ignoriert = Hesperos DX fasst ihn nie an."><span>Rolle</span><select data-f="role">${['', 'main', 'spare', 'ignore'].map(v => `<option value="${v}"${v === role ? ' selected' : ''}>${v === '' ? '– festlegen –' : ROLE_TEXT[v]}</option>`).join('')}</select></label>` : ''}
          <label class="field" title="Kann dieser Stick Kurzwelle empfangen (unter 24 MHz per Direktabtastung)? „automatisch (nach Modell)“: entschieden wird nach der Modellbezeichnung, die im Stick gespeichert ist – die stimmt nicht immer: ältere Sticks melden sich als neuere, No-Name-Sticks tragen beliebige Namen. „an“: Kurzwelle per Direktabtastung, auch wenn das Modell es nicht angibt – dafür muss eine Kurzwellenantenne am Stick hängen, die Verstärkung ist dann nicht einstellbar. „aus“: nur 24 MHz bis 1,7 GHz; Kurzwelle dann nur mit einem anderen Empfänger (z. B. PMSDR)."><span>Kurzwelle <button type="button" class="info-btn" data-info="Kann dieser Stick Kurzwelle empfangen (unter 24 MHz per Direktabtastung)? „automatisch (nach Modell)“: entschieden wird nach der Modellbezeichnung, die im Stick gespeichert ist – die stimmt nicht immer: ältere Sticks melden sich als neuere, No-Name-Sticks tragen beliebige Namen. „an“: Kurzwelle per Direktabtastung, auch wenn das Modell es nicht angibt – dafür muss eine Kurzwellenantenne am Stick hängen, die Verstärkung ist dann nicht einstellbar. „aus“: nur 24 MHz bis 1,7 GHz; Kurzwelle dann nur mit einem anderen Empfänger (z. B. PMSDR).">ⓘ</button></span><select data-f="hf_mode">${[['auto', EN ? 'automatic (by model)' : 'automatisch (nach Modell)'], ['on', EN ? 'on (direct sampling)' : 'an (Direktabtastung)'], ['off', EN ? 'off (from 24 MHz)' : 'aus (erst ab 24 MHz)']].map(([v, l]) => `<option value="${v}"${(r.hf_mode || 'auto') === v ? ' selected' : ''}>${l}</option>`).join('')}</select></label>
          <details class="stick-more zusatz"${r.ppm != null || r.gain != null ? ' open' : ''}><summary><span class="z-ico" aria-hidden="true">⚙</span><span class="z-title">${EN ? 'Advanced' : 'Erweitert'}</span><span class="z-hint">${EN ? 'frequency correction (ppm), gain' : 'Frequenzkorrektur (ppm), Verstärkung'}</span></summary><div class="z-body"><div class="stick-more-grid">
          ${manySticks ? '' : `<label class="field" title="Rolle: Haupt-Stick = wird für Scan, Satelliten und Live benutzt. Reserve = springt ein, wenn der Haupt-Stick fehlt (nur wenn genau eine Reserve steckt), sonst unbenutzt. Ignoriert = Hesperos DX fasst ihn nie an."><span>Rolle</span><select data-f="role">${['', 'main', 'spare', 'ignore'].map(v => `<option value="${v}"${v === role ? ' selected' : ''}>${v === '' ? '– festlegen –' : ROLE_TEXT[v]}</option>`).join('')}</select></label>`}
          <label class="field" title="Frequenzkorrektur des Sticks in ppm (Quarzfehler). Leer = Wert aus dem Bandplan. Sticks mit TCXO wie der NESDR SMArt brauchen meist 0."><span>ppm</span><input data-f="ppm" type="number" step="1" min="-200" max="200" placeholder="–" value="${r.ppm ?? ''}"></label>
          <label class="field" title="Verstärkung in dB für Scan und Live. Leer = Wert aus dem Bandplan. Zu hoch übersteuert bei starken Ortssendern, zu niedrig verliert schwache Signale. Für Satelliten gibt es eine eigene Einstellung."><span>Verstärkung (dB)</span><input data-f="gain" type="number" step="0.1" min="0" max="60" placeholder="–" value="${r.gain ?? ''}"></label>
          </div></div></details>
          <div class="stick-actions"><button class="btn" data-a="save" hidden>Speichern</button>${(r.generic || r.duplicate) && r.present && d.eeprom ? '<button class="btn" data-a="serial">Seriennummer schreiben</button>' : ''}${r.present ? '' : '<button class="btn btn-danger" data-a="forget">Vergessen</button>'}<span class="save-note stick-note" aria-live="polite"></span></div>
        </div>`;
      } else if (!r.present) {
        body = `<div class="stick-actions" data-key="${esc(r.key)}"><button class="btn btn-danger" data-a="forget">Vergessen</button></div>`;
      } else {
        body = '<p class="hint">Erkannt, aber Hesperos DX kann mit diesem Gerät nicht empfangen. Es wird nicht benutzt.</p>';
      }
      const absentBadge = !r.present && r.kind === 'rtl' ? ` <span class="badge b-absent">${EN ? 'NOT PLUGGED IN' : 'STECKT NICHT'}</span>` : '';
      return `<div class="stick-card${r.present ? '' : ' absent'}${role === '' && r.kind === 'rtl' && r.present && !r.in_use ? ' pending' : ''}">
        <div class="stick-head"><b class="no-i18n">${esc(r.label)}</b>${absentBadge}${r.serial ? ` <span class="stick-sn no-i18n" title="${EN ? 'serial number – tells two sticks of the same model apart' : 'Seriennummer – unterscheidet zwei Sticks gleicher Bauart'}">SN ${esc(r.serial)}</span>` : ''}${badge}</div>
        <div class="stick-sub">${where} · ${info}</div>
        ${warn.map(w => `<p class="hint warn-text">${esc(w)}</p>`).join('')}${body}</div>`;
    }).join('');
    try { renderAntProfiles(); } catch (e) { /* Profile noch nicht geladen */ }
    $('sticksList').querySelectorAll('[data-a]').forEach(b => b.addEventListener('click', () => stickAction(b)));
    $('sticksList').querySelectorAll('input, select').forEach(el => {
      el.addEventListener('focus', () => { sticksEditing = true; });
      el.addEventListener('input', () => { if (!sticksDirty) sticksDirty = Date.now(); });
      // jede Änderung speichert die Karte gleich (Profilwahl speichert ohnehin sofort)
      el.addEventListener('change', () => { sticksDirty = sticksDirty || Date.now();
        clearTimeout(el.closest('[data-key]')._t); const b = el.closest('[data-key]').querySelector('[data-a="save"]');
        if (b) el.closest('[data-key]')._t = setTimeout(() => stickAction(b), 400); });
      el.addEventListener('blur', () => { setTimeout(() => { sticksEditing = !!document.activeElement.closest?.('#sticksList input, #sticksList select'); }, 0); });
    });
  }
  autoSave(document, () => $('followSave').click(), el => !el.matches || !el.matches('[data-follow]'));
  $('followSave').addEventListener('click', async () => {
    const body = {}; document.querySelectorAll('[data-follow]').forEach(el => { body[el.dataset.follow] = el.value.trim(); });
    try { const d = await post('/api/follow', body); settings.follow = d.follow; note($('followNote'), '✓ gespeichert – gilt ab dem nächsten Scan'); }
    catch (e) { note($('followNote'), 'Fehler: ' + e.message, true); }
  });
  async function stickAction(b) {
    const box = b.closest('[data-key]'), key = box.dataset.key, a = b.dataset.a;
    try {
      let d;
      if (a === 'save') {
        const f = {}; box.querySelectorAll('[data-f]').forEach(el => { f[el.dataset.f] = el.value; });
        const wasMain = (box.dataset.role || '') === 'main';
        if (f.role === 'main' && !wasMain) {
          // steckt dieser Stick gar nicht? Dann ausdrücklich darauf hinweisen (Verwechslung mit dem angesteckten)
          const plugged = (sticksData.sticks || []).filter(x => x.present && x.kind === 'rtl' && x.key !== key);
          const me = (sticksData.sticks || []).find(x => x.key === key) || {};
          const msg = !me.present
            ? (EN ? `This stick is NOT plugged in (last seen ${fmtSeen(me.last_seen)}).` : `Dieser Stick steckt NICHT (zuletzt gesehen ${fmtSeen(me.last_seen)}).`)
              + (plugged.length ? (EN ? ` Plugged in is: ${plugged.map(x => x.label + (x.serial ? ' SN ' + x.serial : '')).join(', ')} – it would no longer be used.` : ` Angesteckt ist: ${plugged.map(x => x.label + (x.serial ? ' SN ' + x.serial : '')).join(', ')} – der würde dann nicht mehr benutzt.`) : '')
              + (EN ? '\n\nMake it the main stick anyway?' : '\n\nTrotzdem zum Haupt-Stick machen?')
            : (EN ? 'Use this stick as main stick? The previous main stick becomes spare. Scans, passes and Live then run on this stick.' : 'Diesen Stick als Haupt-Stick benutzen? Der bisherige Haupt-Stick wird Reserve. Scans, Überflüge und Live laufen dann über diesen Stick.');
          if (!confirm(msg)) { sticksEditing = false; sticksDirty = false; sticksLast = ''; loadSticks(); return; }
        }
        d = await post('/api/sticks/update', Object.assign({ key }, f));
        note($('sticksNote'), '✓ gespeichert');
      } else if (a === 'forget') {
        if (!confirm('Diesen Eintrag vergessen? Rolle, ppm und Notiz gehen verloren.')) return;
        d = await post('/api/sticks/forget', { key });
        note($('sticksNote'), '✓ vergessen');
      } else if (a === 'serial') {
        const sn = prompt('Neue Seriennummer (4–16 Zeichen, Buchstaben, Ziffern, - und _).\nAlle anderen RTL-Sticks vorher abziehen. Danach den Stick ab- und wieder anstecken.', 'HSP' + String(Date.now()).slice(-5));
        if (!sn) return;
        d = await post('/api/sticks/serial', { key, serial: sn });
        alert(`Seriennummer ${d.serial} geschrieben. Jetzt den Stick ab- und wieder anstecken – erst danach meldet er sich mit der neuen Nummer.`);
      }
      sticksEditing = false; sticksDirty = false; sticksLast = ''; renderSticks(d); pollStatus();
      // Rückmeldung direkt an der Karte (die Sammelzeile unter der Liste war oft außer Sicht) und kurz
      // grün umranden; Anzeige im Scan-Kasten (Antenne, Gerätename, Bereich) gleich mit auffrischen
      const card = document.querySelector(`#sticksList [data-key="${CSS.escape(key)}"]`);
      if (card) {
        const n = card.querySelector('.stick-note'); if (n) note(n, a === 'save' ? '✓ gespeichert' : '✓ erledigt');
        const c = card.closest('.stick-card') || card; c.classList.add('flash-ok'); setTimeout(() => c.classList.remove('flash-ok'), 1500);
      }
      try { await loadSettings(); } catch (e) { /* Anzeige beim nächsten Laden */ }
    } catch (e) {
      note($('sticksNote'), e.message, true);
      const n = box.querySelector('.stick-note'); if (n) note(n, 'Fehler: ' + e.message, true);
    }
  }
  // ---------- HAT an der Stiftleiste (1.8.234): einrichten, nur lesend prüfen, GPS-Standort ----------
  // Der Pi gibt nie die genaue Position heraus, nur den 6-stelligen Locator (GPS oder eigene Koordinaten).
  let hatPoll = null, hatLast = null;
  function hatLine(ok, label, text) {
    const li = document.createElement('li');
    li.className = ok === true ? 'hc-ok' : ok === false ? 'hc-bad' : 'hc-pending';   // nicht „wait“: das ist die Sanduhr der Knöpfe
    const i = document.createElement('span'); i.className = 'hc-ico'; i.setAttribute('aria-hidden', 'true');
    i.textContent = ok === true ? '✓' : ok === false ? '✕' : '…';
    const b = document.createElement('b'); b.textContent = label;
    const t = document.createElement('span'); t.textContent = text;
    li.append(i, b, t);
    return li;
  }
  function renderHat(d) {
    hatLast = d;
    const c = d.cfg || {}, b = d.boot || {}, run = d.run || {};
    const sel = $('hatModel');
    if (sel.options.length < 2) (d.models || []).forEach(m => sel.add(new Option(EN ? m.en : m.de, m.id)));
    if (document.activeElement !== sel) sel.value = c.model || '';
    $('hatEeprom').hidden = !d.eeprom;
    $('hatEeprom').textContent = d.eeprom ? (EN ? `HAT memory reports: ${d.eeprom}` : `HAT-Speicher meldet: ${d.eeprom}`) : '';
    const busy = run.state === 'queued' || run.state === 'running';
    const model = sel.value;
    $('hatSetup').disabled = !model || busy;
    $('hatSetup').textContent = busy ? (EN ? 'Setting up …' : 'Wird eingerichtet …') : (b.configured && b.spi ? (EN ? 'Set up again' : 'Erneut einrichten') : (EN ? 'Set up' : 'Einrichten'));
    $('hatProbe').hidden = !c.model || !b.spi;
    $('hatReboot').hidden = !d.reboot_pending;
    $('hatLog').hidden = !(run.state === 'failed' && d.log);
    $('hatLog').textContent = run.state === 'failed' ? (d.log || '') : '';
    const ul = $('hatChecks'); ul.textContent = '';
    if (c.model) {
      const step = { boot: EN ? 'boot files' : 'Startdateien', packages: EN ? 'installing gpsd and chrony' : 'gpsd und chrony installieren', gps: EN ? 'GPS and clock' : 'GPS und Uhr' }[run.step] || '';
      if (busy) ul.append(hatLine(null, EN ? 'Setup' : 'Einrichten', step ? (EN ? `running: ${step}` : `läuft: ${step}`) : (EN ? 'running' : 'läuft')));
      else if (run.state === 'failed') ul.append(hatLine(false, EN ? 'Setup' : 'Einrichten', run.error || (EN ? 'failed' : 'fehlgeschlagen')));
      const pins = b.spi && b.uart && !b.console_on_serial;
      ul.append(hatLine(pins ? true : (b.configured ? null : false), EN ? 'Pin header' : 'Stiftleiste',
        pins ? (EN ? 'SPI and serial port on' : 'SPI und serielle Schnittstelle an')
          : b.configured ? (EN ? 'set up – takes effect after the restart' : 'eingerichtet – gilt nach dem Neustart')
          : (EN ? 'SPI or serial port off – press “Set up”' : 'SPI oder serielle Schnittstelle aus – „Einrichten“ drücken')));
      const pr = d.probe, lo = d.lora || {};
      const howOf = x => x && x.cs ? ' · ' + (x.cs === 'gpio21' ? (EN ? 'chip select GPIO21' : 'Chip-Auswahl GPIO21') : (EN ? 'chip select CE0' : 'Chip-Auswahl CE0'))
        + (x.tcxo ? `, TCXO ${String(x.tcxo).replace('.', DS)} V` : '') : '';
      const how = pr && pr.ok ? howOf(pr) : '';
      if (b.spi && lo.active) ul.append(hatLine(true, EN ? 'LoRa chip' : 'LoRa-Chip', (EN ? 'in use by openHop' : 'in Benutzung durch openHop') + howOf(d.chip)));
      else if (b.spi) ul.append(hatLine(pr ? pr.ok : null, EN ? 'LoRa chip' : 'LoRa-Chip',
        !pr ? (EN ? 'not checked yet' : 'noch nicht geprüft') : pr.ok ? (EN ? `${pr.chip} responds (nothing sent)${how}` : `${pr.chip} antwortet (nichts gesendet)${how}`) : (pr.error || (EN ? 'no answer' : 'keine Antwort'))));
      const g = d.gps;
      if (g !== null && g !== undefined && (b.uart || g.data)) {
        let gt, gok;
        if (!g.data) { gok = false; gt = g.source === 'gpsd' ? (EN ? 'gpsd runs but gets no data – GPS antenna, STANDBY switch on the HAT off?' : 'gpsd läuft, bekommt aber keine Daten – GPS-Antenne dran, STANDBY-Schalter am HAT aus?') : (EN ? 'no data on the serial port' : 'keine Daten an der seriellen Schnittstelle'); }
        else if (g.fix) { gok = true; gt = (EN ? `fix (${g.fix}D)` : `Fix (${g.fix}D)`) + (g.used != null ? (EN ? ` · ${g.used} satellites` : ` · ${g.used} Satelliten`) : '') + (g.loc ? ` · ${g.loc}` : ''); }
        else { gok = null; gt = (EN ? 'no fix yet' : 'noch kein Fix') + (g.seen != null ? (EN ? ` · ${g.seen} satellites in view` : ` · ${g.seen} Satelliten in Sicht`) : '') + (EN ? ' – the first fix can take a few minutes, the antenna needs a view of the sky' : ' – der erste Fix kann einige Minuten dauern, die Antenne braucht freien Himmel'); }
        ul.append(hatLine(gok, 'GPS', gt));
      }
      const k = d.clock;
      if (k && k.chrony !== false && (b.uart || k.gps !== 'none')) {
        const ct = { selected: EN ? 'time from GPS' : 'Zeit vom GPS', combined: EN ? 'GPS and internet time together' : 'GPS und Internetzeit zusammen',
          standby: k.other_selected ? (EN ? 'GPS ready, internet time leads' : 'GPS bereit, Internetzeit führt') : (EN ? 'GPS ready' : 'GPS bereit'),
          unreachable: EN ? 'GPS time not usable yet (no fix)' : 'GPS-Zeit noch nicht nutzbar (kein Fix)', falseticker: EN ? 'GPS time differs too much – internet time is used' : 'GPS-Zeit weicht zu stark ab – Internetzeit wird benutzt',
          jitter: EN ? 'GPS time unsteady' : 'GPS-Zeit unruhig', none: EN ? 'not set up yet' : 'noch nicht eingerichtet' }[k.gps] || k.gps;
        ul.append(hatLine(['selected', 'combined', 'standby'].includes(k.gps) ? true : k.gps === 'none' ? false : null, EN ? 'Clock' : 'Uhr', ct));
      }
    }
    ul.hidden = !ul.children.length;
    renderLora(d);
    const hasGps = !!(c.model && ((d.models || []).find(m => m.id === c.model) || {}).gps);
    $('hatPosBox').hidden = !hasGps;
    if (hasGps) {
      if (document.activeElement !== $('hatPosGps')) $('hatPosGps').checked = c.pos_src !== 'own';
      if (document.activeElement !== $('hatAdvPos')) $('hatAdvPos').checked = !!c.advert_pos;
      $('hatOwnClear').hidden = !c.has_own;
      $('hatOwn').placeholder = c.has_own ? (EN ? `saved: ${(d.pos || {}).own_loc || ''}` : `gespeichert: ${(d.pos || {}).own_loc || ''}`) : (EN ? '48.1234, 11.5678 or locator' : '48.1234, 11.5678 oder Locator');
      const p = d.pos || {};
      $('hatPosState').textContent = {
        gps: EN ? `In use: GPS (${p.loc}).` : `In Benutzung: GPS (${p.loc}).`,
        own_fallback: EN ? `In use: your own coordinates (${p.loc}) until the GPS has a fix.` : `In Benutzung: eigene Koordinaten (${p.loc}), bis das GPS einen Fix hat.`,
        own: EN ? `In use: your own coordinates (${p.loc}).` : `In Benutzung: eigene Koordinaten (${p.loc}).`,
        none: c.pos_src === 'own' ? (EN ? 'No coordinates yet – enter them above.' : 'Noch keine Koordinaten – oben eintragen.') : (EN ? 'No position yet: the GPS has no fix and there are no own coordinates.' : 'Noch keine Position: das GPS hat keinen Fix, eigene Koordinaten fehlen.'),
      }[p.src] || '';
    }
    let cs = '', attn = false;
    if (!c.model) cs = EN ? 'none' : 'keiner';
    else if (busy) cs = EN ? 'setting up' : 'wird eingerichtet';
    else if (run.state === 'failed') { cs = EN ? 'setup failed' : 'Einrichten fehlgeschlagen'; attn = true; }
    else if (d.reboot_pending) { cs = EN ? 'restart needed' : 'Neustart nötig'; attn = true; }
    else if (!b.spi) cs = EN ? 'not set up' : 'nicht eingerichtet';
    else if (d.lora && d.lora.active && d.lora.error_line) { cs = EN ? 'openHop: radio error' : 'openHop: Funkfehler'; attn = true; }
    else if (d.lora && d.lora.active) cs = [d.lora.config && d.lora.config.mode === 'forward' ? (EN ? 'repeater on air' : 'Repeater sendet') : (EN ? 'repeater listening only' : 'Repeater hört nur'),
      d.gps && d.gps.fix ? (EN ? 'GPS fix' : 'GPS-Fix') : d.gps ? (EN ? 'GPS without fix' : 'GPS ohne Fix') : ''].filter(Boolean).join(' · ');
    else if (d.probe && !d.probe.ok) { cs = EN ? 'LoRa chip not answering' : 'LoRa-Chip antwortet nicht'; attn = true; }
    else cs = [d.probe && d.probe.ok ? d.probe.chip : '', d.gps && d.gps.fix ? (EN ? 'GPS fix' : 'GPS-Fix') : d.gps ? (EN ? 'GPS without fix' : 'GPS ohne Fix') : ''].filter(Boolean).join(' · ');
    cardStatus('panel-hat', cs, attn);
    clearTimeout(hatPoll);
    const lbusy = ['queued', 'running'].includes(((d.lora || {}).install || {}).state) || ((d.bot || {}).clone || {}).state === 'running'
      || ((d.bot || {}).room_clone || {}).state === 'running';
    if (busy || lbusy) hatPoll = setTimeout(loadHat, 3000);
  }
  // openHop (1.8.236): installieren, Zustand, Name, Senden erlauben – Schlüssel und Passwörter sieht das Dashboard nie
  const mhz = v => (v / 1e6).toFixed(3).replace('.', DS), khz = v => String(v / 1000).replace('.', DS);
  function renderLora(d) {
    const c = d.cfg || {}, b = d.boot || {}, lo = d.lora, box = $('hatLoraBox');
    box.hidden = !(c.model && b.spi && lo);
    if (box.hidden) return;
    const inst = lo.install || {}, busy = ['queued', 'running'].includes(inst.state), conf = lo.config || {};
    $('hatLoraInstall').hidden = !!lo.installed && !busy && inst.state !== 'failed';
    $('hatLoraInstall').disabled = busy;
    $('hatLoraInstall').textContent = busy ? (EN ? 'Installing …' : 'Wird installiert …') : inst.state === 'failed' ? (EN ? 'Try again' : 'Noch einmal versuchen') : (EN ? 'Install openHop' : 'openHop installieren');
    $('hatLoraStart').hidden = !lo.installed || lo.active || busy;
    $('hatLoraStop').hidden = !lo.installed || !lo.active || busy;
    $('hatLoraLog').hidden = !(inst.state === 'failed' && lo.install_log);
    $('hatLoraLog').textContent = inst.state === 'failed' ? (lo.install_log || '') : '';
    const ul = $('hatLoraChecks'); ul.textContent = '';
    const step = { packages: EN ? 'packages' : 'Pakete', openhop: EN ? 'downloading and installing openHop (a few minutes)' : 'openHop laden und installieren (einige Minuten)', service: EN ? 'service' : 'Dienst' }[inst.step] || '';
    if (busy) ul.append(hatLine(null, EN ? 'Install' : 'Installieren', step ? (EN ? `running: ${step}` : `läuft: ${step}`) : (EN ? 'running' : 'läuft')));
    else if (inst.state === 'failed') ul.append(hatLine(false, EN ? 'Install' : 'Installieren', inst.error || (EN ? 'failed' : 'fehlgeschlagen')));
    if (lo.installed && !busy) {
      const n = v => String(v).replace('.', DS);
      const svc = lo.active ? [EN ? 'running' : 'läuft', lo.rss_mb != null ? `${EN ? 'RAM' : 'Speicher'} ${n(Math.round(lo.rss_mb))} MB` : '',
        lo.write_mb_h != null ? (EN ? `writes ${n(lo.write_mb_h)} MB/h` : `schreibt ${n(lo.write_mb_h)} MB/h`) : ''].filter(Boolean).join(' · ') : (EN ? 'stopped' : 'gestoppt');
      ul.append(hatLine(lo.active ? true : false, EN ? 'Service' : 'Dienst', svc));
      if (lo.active) {
        const st = lo.stats;
        let rt, rok;
        if (lo.error_line) { rok = false; rt = lo.error_line; }
        else if (!st) { rok = null; rt = EN ? 'starting …' : 'startet …'; }
        else {
          // 1.8.239: openHop zählt Pakete nur seit seinem Start (jeder Neustart fängt bei 0 an) – das steht jetzt dabei
          const up = st.uptime_seconds != null ? st.uptime_seconds : lo.uptime_s;
          const dur = v => v < 3600 ? `${Math.max(1, Math.round(v / 60))} min` : v < 172800 ? `${Math.round(v / 3600)} h` : (EN ? `${Math.round(v / 86400)} days` : `${Math.round(v / 86400)} Tagen`);
          rok = true;
          rt = (EN ? `receives · ${st.rx_count || 0} packets` : `empfängt · ${st.rx_count || 0} Pakete`)
            + (up != null ? (EN ? ` since the start ${dur(up)} ago` : ` seit dem Start vor ${dur(up)}`) : '')
            + (st.neighbors ? (EN ? ` · ${st.neighbors} neighbours` : ` · ${st.neighbors} Nachbarn`) : '')
            + (st.noise_floor_dbm != null ? (EN ? ` · noise ${Math.round(st.noise_floor_dbm)} dBm` : ` · Rauschen ${Math.round(st.noise_floor_dbm)} dBm`) : '')
            + (st.crc_error_count ? (EN ? ` · ${st.crc_error_count} CRC errors` : ` · ${st.crc_error_count} CRC-Fehler`) : '');
        }
        ul.append(hatLine(rok, EN ? 'Radio' : 'Funk', rt));
      }
      const adv = d.lora_advert || {}, agoMin = t => Math.max(1, Math.round((Date.now() / 1000 - t) / 60));
      const advText = conf.mode !== 'forward' ? '' : adv.t_try && adv.ok === false && (!adv.t || adv.t_try > adv.t)
        ? (EN ? ` · advert failed: ${adv.error || '?'}` : ` · Advert fehlgeschlagen: ${adv.error || '?'}`)
        : adv.t ? (EN ? ` · advert ${agoMin(adv.t) < 120 ? agoMin(adv.t) + ' min' : Math.round(agoMin(adv.t) / 60) + ' h'} ago` : ` · Advert vor ${agoMin(adv.t) < 120 ? agoMin(adv.t) + ' min' : Math.round(agoMin(adv.t) / 60) + ' h'}`)
        : (EN ? ' · no advert yet' : ' · noch kein Advert');
      if (conf.freq_hz) ul.append(hatLine(conf.mode === 'forward' ? true : null, EN ? 'Transmit' : 'Senden',
        (conf.mode === 'forward' ? (EN ? `allowed · ${conf.tx_dbm} dBm` : `erlaubt · ${conf.tx_dbm} dBm`) + advText : (EN ? 'off – receive only' : 'aus – nur Empfang'))
        + ` · ${mhz(conf.freq_hz)} MHz · ${khz(conf.bw_hz)} kHz · SF${conf.sf} · CR${conf.cr}`));
      if (d.bot) ul.append(botLine(d.bot, lo));
      if (d.bot) { const rl = roomLine(d.bot, conf); if (rl) ul.append(rl); }
    }
    ul.hidden = !ul.children.length;
    $('hatLoraSet').hidden = !lo.installed || busy;
    if (document.activeElement !== $('hatLoraName')) $('hatLoraName').value = conf.name || '';
    if (document.activeElement !== $('hatLoraTx')) $('hatLoraTx').checked = conf.mode === 'forward';
    $('hatLoraTx').disabled = !d.chip && conf.mode !== 'forward';
    // Sendeleistung (1.8.301): feste Auswahl; ein anderer Wert in openHop steht als eigener Eintrag dabei
    const pw = $('hatLoraPwr'), cur = conf.tx_dbm, list = [22, 20, 17, 14, 10, 5];
    if (document.activeElement !== pw && !pw.disabled) {
      if (cur != null && !list.includes(cur)) list.unshift(cur);
      pw.innerHTML = list.map(v => `<option value="${v}">${v} dBm · ${String(v >= 10 ? Math.round(10 ** (v / 10)) : Math.round(10 ** (v / 10) * 10) / 10).replace('.', DS)} mW${v === 22 ? (EN ? ' (maximum of the HAT)' : ' (Maximum des HAT)') : ''}</option>`).join('');
      if (cur != null) pw.value = String(cur);
    }
    $('hatLoraAdvert').hidden = !(lo.active && conf.mode === 'forward');
    hatRegLoad(!!lo.installed && !busy && !!lo.active);
    // Bot über den HAT (1.8.240): Schalter und „Vom USB-Node übernehmen“ – nur, solange der Companion-Node am USB verbunden ist
    const bot = d.bot || {}, cl = bot.clone || {}, bm = bot.mesh || {};
    $('hatBotBox').hidden = !lo.installed || busy || !d.bot;
    if (document.activeElement !== $('hatLoraBot')) $('hatLoraBot').checked = !!bot.bot;
    $('hatLoraBot').disabled = cl.state === 'running';
    $('hatLoraClone').hidden = cl.state === 'running' || !(cl.resume || (!bot.cloned && bm.connected && bm.via === 'usb'));
    $('hatLoraClone').textContent = cl.resume ? (EN ? 'Continue taking over' : 'Übernehmen fortsetzen') : (EN ? 'Take over from the USB node' : 'Vom USB-Node übernehmen');
    // Room-Server auf dem HAT (1.8.241): übernehmen (Bot über den HAT verbunden, genau ein Room am USB), Passwort ändern, neu anmelden
    const rc = bot.room_clone || {}, onHat = !!(bot.room || conf.room), here = bm.connected && bm.via === 'hat', li = bm.room_login || {};
    $('hatRoomBox').hidden = !lo.installed || busy || !d.bot || !(onHat || (bm.usb_rooms || []).length);
    $('hatRoomClone').hidden = onHat || rc.state === 'running' || !(bot.bot && here && (bm.usb_rooms || []).length === 1);
    $('hatRoomPwSet').hidden = !conf.room || rc.state === 'running';
    $('hatRoomLogin').hidden = !bot.room || rc.state === 'running' || !here || (li.logged_in && li.admin);
    // nach dem Umzug (1.8.249): Brett und Einstellungen in der eigenen Karte unter Empfang → MeshCore, hier nur ein Hinweis
    const moved = !!bot.room && rc.state !== 'running' && rc.state !== 'failed';
    $('hatRoomMoved').hidden = !moved; $('hatRoomTake').hidden = moved;
  }
  // Zeile „Room“ (1.8.241): wo der Room-Server läuft, Fortschritt und Ergebnis des Übernehmens, Anmeldung des Bots
  function roomLine(bot, conf) {
    const rc = bot.room_clone || {}, bm = bot.mesh || {}, li = bm.room_login || {}, room = conf.room;
    const stepT = { read: EN ? 'reading the room server on USB' : 'Room-Server am USB lesen', config: EN ? 'handing it to openHop' : 'an openHop geben',
      usb: EN ? 'new key for the room server on USB' : 'neuer Schlüssel für den Room-Server am USB', start: EN ? 'starting openHop' : 'openHop starten',
      wait: EN ? 'waiting for the companion on the HAT' : 'auf den Companion auf dem HAT warten', login: EN ? 'bot logs in as admin' : 'Bot meldet sich als Admin an' }[rc.step] || '';
    if (rc.state === 'running') return hatLine(null, 'Room', (EN ? 'taking over: ' : 'Übernehmen: ') + stepT);
    if (rc.state === 'failed') return hatLine(false, 'Room', (EN ? 'taking over failed: ' : 'Übernehmen fehlgeschlagen: ') + (rc.error || '?'));
    if (!room) {
      const u = bm.usb_rooms || [];
      if (!u.length) return null;
      return hatLine(null, 'Room', (EN ? `still on USB: ${u.map(x => x.name || x.key).join(', ')}` : `noch am USB: ${u.map(x => x.name || x.key).join(', ')}`)
        + (bot.bot ? '' : (EN ? ' – first let the bot run on the HAT' : ' – erst den Bot über den HAT laufen lassen')));
    }
    let t = (EN ? 'runs on the HAT' : 'läuft auf dem HAT') + (room.name ? ` · ${room.name}` : '')
      + (room.read_only ? (EN ? ' · read-only without password' : ' · nur lesen ohne Passwort') : '');
    const ok = li.logged_in && li.admin;
    t += ' · ' + (ok ? (EN ? 'bot logged in as admin' : 'Bot als Admin angemeldet') : li.logged_in ? (EN ? 'bot logged in (not admin)' : 'Bot angemeldet (nicht als Admin)')
      : li.pending ? (EN ? 'bot logging in …' : 'Bot meldet sich an …') : li.failed ? (EN ? 'bot login refused – "Log the bot in again" with the admin password' : 'Anmeldung des Bots abgelehnt – „Bot neu anmelden“ mit dem Admin-Passwort')
      : (EN ? 'bot not logged in yet' : 'Bot noch nicht angemeldet'));
    const r = rc.state === 'done' ? (rc.result || {}) : null;
    if (r) t += ' · ' + (EN ? `taken over: identity ${r.identity === 'übernommen' ? 'kept' : 'new'}` : `übernommen: Identität ${r.identity}`)
      + (r.usb_error ? (EN ? ` (the room server on USB kept its key: ${r.usb_error})` : ` (der Room-Server am USB behielt seinen Schlüssel: ${r.usb_error})`) : '')
      + (r.repeater ? (EN ? ' · the repeater got a new identity (same ID byte as the room)' : ' · der Repeater bekam eine neue Identität (gleiche Kennung wie der Room)') : '')
      + (rc.login_error ? (EN ? ` · login: ${rc.login_error}` : ` · Anmeldung: ${rc.login_error}`) : '');
    return hatLine(ok ? true : li.failed ? false : null, 'Room', t);
  }
  // Zeile „Bot“ in der HAT-Karte (1.8.240): über welchen Weg, Fortschritt und Ergebnis des Übernehmens – nur Zahlen, keine Namen
  function botLine(bot, lo) {
    const cl = bot.clone || {}, bm = bot.mesh || {};
    const stepT = { read: EN ? 'reading the USB node' : 'USB-Node lesen', config: EN ? 'handing it to openHop' : 'an openHop geben',
      usb: EN ? 'new key for the USB node' : 'neuer Schlüssel für den USB-Node', switch: EN ? 'switching the bot to the HAT' : 'Bot auf den HAT umstellen',
      wait: EN ? 'waiting for the companion on the HAT' : 'auf den Companion auf dem HAT warten', write: EN ? 'writing channels and contacts' : 'Kanäle und Kontakte schreiben' }[cl.step] || '';
    if (cl.state === 'running') return hatLine(null, 'Bot', (EN ? 'taking over: ' : 'Übernehmen: ') + stepT);
    if (cl.state === 'failed') return hatLine(false, 'Bot', (EN ? 'taking over failed: ' : 'Übernehmen fehlgeschlagen: ') + (cl.error || '?')
      + (cl.resume ? (EN ? ' – "Continue taking over" tries the rest again' : ' – „Übernehmen fortsetzen“ versucht den Rest noch einmal') : ''));
    const here = bm.connected && bm.via === 'hat';
    let t = !bot.bot ? (EN ? 'runs on the USB node' : 'läuft über den USB-Node')
      : here ? (EN ? 'runs on the HAT · connected' : 'läuft über den HAT · verbunden')
      : lo.active ? (EN ? 'runs on the HAT · connecting …' : 'läuft über den HAT · verbindet …') : (EN ? 'runs on the HAT · openHop is stopped' : 'läuft über den HAT · openHop ist gestoppt');
    const r = cl.state === 'done' ? (cl.result || {}) : null;
    if (r) t += ' · ' + (EN ? `taken over: identity ${r.identity === 'übernommen' ? 'kept' : 'new'}, ${r.channels} channels${r.private ? ` (${r.private} private)` : ''}, ${r.contacts} contacts`
      : `übernommen: Identität ${r.identity}, ${r.channels} Kanäle${r.private ? ` (${r.private} privat)` : ''}, ${r.contacts} Kontakte`)
      + (r.failed ? (EN ? `, ${r.failed} not accepted` : `, ${r.failed} nicht angenommen`) : '')
      + (r.usb_error ? (EN ? ` · the USB node kept its key (${r.usb_error}), so the HAT got a new one` : ` · der USB-Node behielt seinen Schlüssel (${r.usb_error}), darum bekam der HAT einen neuen`) : '');
    if (bot.bot && (bm.parked || []).length) t += ' · ' + (EN ? `${bm.parked.join(', ')} on USB is resting – you can unplug it` : `${bm.parked.join(', ')} am USB ruht – kannst du abziehen`);
    return hatLine(bot.bot ? (here ? true : null) : null, 'Bot', t);
  }
  const loraPost = async (body, ok) => {
    try { const r = await post('/api/hat', body); if (r.hat) renderHat(r.hat); if (ok) note($('hatLoraNote'), ok); return r; }
    catch (err) { note($('hatLoraNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); return null; }
  };
  // Regionen des Repeaters (1.8.293): Haken setzen gilt sofort, ohne Neustart von openHop
  let hatRegAt = 0, hatRegBusy = false;
  function hatRegDraw(d) {
    const on = new Set(d.regions || []), found = d.found || {}, box = $('hatRegList');
    const all = [...new Set([...on, ...Object.keys(found), ...(d.own ? [d.own] : [])])].sort((a, b) => (found[b] || []).length - (found[a] || []).length || a.localeCompare(b));
    box.innerHTML = all.map(r => { const rp = found[r] || [];
      return `<label class="check"><input type="checkbox" value="${esc(r)}"${on.has(r) ? ' checked' : ''}> <span><b class="no-i18n">${esc(r)}</b> <small class="muted">${rp.length
        ? `${rp.length} ${EN ? (rp.length === 1 ? 'repeater' : 'repeaters') : 'Repeater'} (<span class="no-i18n">${esc(rp.slice(0, 3).join(', '))}${rp.length > 3 ? ' …' : ''}</span>)` : r === d.own ? (EN ? 'your companion sends with it – not found nearby' : 'damit sendet dein Companion – in der Nähe nicht gefunden') : (EN ? 'not found nearby' : 'in der Nähe nicht gefunden')}</small></span></label>`; }).join('');
    const no = d.unscoped === false ? (EN ? 'Packets without a region are not passed on.' : 'Pakete ohne Region leitet er nicht weiter.') : (EN ? 'Packets without a region are passed on as well.' : 'Pakete ohne Region leitet er auch weiter.');
    $('hatRegState').textContent = (!all.length ? (EN ? 'No regions found yet – start the search under Reception → MeshCore → ⚙ Settings → Region (scope). ' : 'Noch keine Regionen gefunden – die Suche startest du unter Empfang → MeshCore → ⚙ Einstellungen → Region (Scope). ')
      : !on.size ? (EN ? 'No region ticked: packets with a region are dropped. ' : 'Keine Region angehakt: Pakete mit Region verwirft er. ') : '') + no;
  }
  async function hatRegLoad(show) {
    $('hatRegBox').hidden = !show;
    if (!show) { hatRegAt = 0; return; }
    if (hatRegBusy || Date.now() - hatRegAt < 30000) return;
    hatRegAt = Date.now();
    try { const d = await api('/api/hat/regions'); if (!hatRegBusy) hatRegDraw(d); }
    catch (err) { $('hatRegState').textContent = (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message); }
  }
  $('hatRegList').addEventListener('change', async () => {
    const boxes = [...$('hatRegList').querySelectorAll('input')], regions = boxes.filter(x => x.checked).map(x => x.value);
    hatRegBusy = true; boxes.forEach(x => { x.disabled = true; });          // ein Auftrag nach dem anderen
    try { hatRegDraw(await post('/api/hat', { action: 'lora_regions', regions })); note($('hatLoraNote'), EN ? '✓ saved – takes effect within a minute' : '✓ gespeichert – gilt spätestens in einer Minute'); }
    catch (err) {
      note($('hatLoraNote'), (EN ? 'Error: ' : 'Fehler: ') + I18N.t(err.message), true);
      try { hatRegDraw(await api('/api/hat/regions')); } catch (e) { boxes.forEach(x => { x.disabled = false; x.checked = x.defaultChecked; }); }
    }
    hatRegBusy = false;
  });
  $('hatLoraInstall').addEventListener('click', () => {
    if (!confirm(EN ? 'Install openHop? Hesperos DX downloads a fixed version (about 50 MB, a few minutes) and sets it up as its own service. It starts receive-only – nothing is transmitted.'
      : 'openHop installieren? Hesperos DX lädt eine feste Version (etwa 50 MB, einige Minuten) und richtet sie als eigenen Dienst ein. Sie startet nur mit Empfang – gesendet wird nichts.')) return;
    loraPost({ action: 'lora_install' }, EN ? 'Installation started' : 'Installation gestartet');
  });
  $('hatLoraStart').addEventListener('click', () => loraPost({ action: 'lora_start' }, EN ? '✓ started' : '✓ gestartet'));
  $('hatLoraAdvert').addEventListener('click', () => loraPost({ action: 'lora_advert' }, EN ? '✓ advert sent' : '✓ Advert gesendet'));
  $('hatLoraStop').addEventListener('click', () => loraPost({ action: 'lora_stop' }, EN ? '✓ stopped' : '✓ gestoppt'));
  $('hatLoraName').addEventListener('change', e => loraPost({ action: 'lora_set', name: e.target.value.trim() }, EN ? '✓ saved' : '✓ gespeichert'));
  $('hatLoraName').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); } });
  $('hatLoraTx').addEventListener('change', async e => {
    const on = e.target.checked;
    if (on && !confirm(EN ? 'Allow transmitting? The HAT then repeats packets and sends its own adverts on 868 MHz. Is the antenna connected? Without an antenna the transmitter can be damaged.'
      : 'Senden erlauben? Der HAT leitet dann Pakete weiter und schickt eigene Adverts auf 868 MHz. Ist die Antenne angeschlossen? Ohne Antenne kann der Sender Schaden nehmen.')) { e.target.checked = false; return; }
    const r = await loraPost({ action: 'lora_set', tx: on }, on ? (EN ? '✓ transmitting allowed' : '✓ Senden erlaubt') : (EN ? '✓ receive only' : '✓ nur noch Empfang'));
    if (!r) e.target.checked = !on;
  });
  $('hatLoraPwr').addEventListener('change', async e => {
    const el = e.target, v = Number(el.value); el.blur(); el.disabled = true;
    const r = await loraPost({ action: 'lora_set', tx_dbm: v }, EN ? `✓ ${v} dBm – openHop restarts` : `✓ ${v} dBm – openHop startet neu`);
    el.disabled = false; if (r && r.hat) renderHat(r.hat); else loadHat();
  });
  $('hatLoraBot').addEventListener('change', async e => {
    const on = e.target.checked;
    if (!confirm(on ? (EN ? 'Let the bot run on the HAT? Messages and the reply bot then go through the companion of openHop; a companion node on USB rests. Without "Take over from the USB node" first, the bot on the HAT has its own identity, its own channels and no contacts.'
      : 'Bot über den HAT laufen lassen? Nachrichten und Antwortbot gehen dann über den Companion von openHop; ein Companion-Node am USB ruht. Ohne vorheriges „Vom USB-Node übernehmen“ hat der Bot auf dem HAT eine eigene Identität, eigene Kanäle und keine Kontakte.')
      : (EN ? 'Let the bot run on the USB node again? After taking over, the USB node has a new identity – your contacts do not know it.'
        : 'Bot wieder über den USB-Node laufen lassen? Nach dem Übernehmen hat der USB-Node eine neue Identität – deine Kontakte kennen ihn nicht.'))) { e.target.checked = !on; return; }
    const r = await loraPost({ action: 'lora_bot', on }, on ? (EN ? '✓ bot runs on the HAT' : '✓ Bot läuft über den HAT') : (EN ? '✓ bot runs on the USB node' : '✓ Bot läuft über den USB-Node'));
    if (!r) e.target.checked = !on;
  });
  $('hatLoraClone').addEventListener('click', () => {
    const resume = $('hatLoraClone').textContent !== (EN ? 'Take over from the USB node' : 'Vom USB-Node übernehmen');
    if (!resume && !confirm(EN ? 'Take over from the USB node? Hesperos DX copies identity, channels (private ones too, with their keys) and contacts from the USB node into the companion on the HAT and lets the bot run on the HAT. The USB node then gets a new random key and rests – do not use it as the bot any more, reflash it later. openHop restarts on the way. This cannot be undone.'
      : 'Vom USB-Node übernehmen? Hesperos DX holt Identität, Kanäle (auch private, samt Schlüssel) und Kontakte vom USB-Node in den Companion auf dem HAT und lässt den Bot über den HAT laufen. Der USB-Node bekommt danach einen neuen Zufallsschlüssel und ruht – nicht mehr als Bot verwenden, später neu flashen. openHop startet dabei neu. Das lässt sich nicht rückgängig machen.')) return;
    loraPost({ action: 'lora_clone' }, EN ? 'Taking over started' : 'Übernehmen gestartet');
  });
  const roomPw = () => { const v = $('hatRoomPw').value; if (!v) { note($('hatLoraNote'), EN ? 'Enter the admin password of the room first' : 'Erst das Admin-Passwort des Rooms eintragen', true); $('hatRoomPw').focus(); } return v; };
  $('hatRoomClone').addEventListener('click', async () => {
    const pw = roomPw(); if (!pw) return;
    if (!confirm(EN ? 'Move the room server from USB to the HAT? Identity, name, position, guest password, read-only and advert intervals go into openHop; the old posts stay on the USB device. The room server on USB then gets a new random key and restarts – unplug it afterwards. openHop restarts on the way. This cannot be undone.'
      : 'Room-Server vom USB auf den HAT umziehen? Identität, Name, Position, Gast-Passwort, „nur lesen“ und Advert-Abstände kommen in openHop; die alten Beiträge bleiben auf dem USB-Gerät. Der Room-Server am USB bekommt danach einen neuen Zufallsschlüssel und startet neu – danach abziehen. openHop startet dabei neu. Das lässt sich nicht rückgängig machen.')) return;
    const r = await loraPost({ action: 'lora_room_clone', password: pw }, EN ? 'Taking over started' : 'Übernehmen gestartet');
    if (r) $('hatRoomPw').value = '';
  });
  $('hatRoomPwSet').addEventListener('click', async () => {
    const pw = roomPw(); if (!pw) return;
    if (!confirm(EN ? 'Change the admin password of the room on the HAT? openHop restarts.' : 'Admin-Passwort des Rooms auf dem HAT ändern? openHop startet dabei neu.')) return;
    const r = await loraPost({ action: 'lora_room_password', password: pw }, EN ? '✓ admin password changed' : '✓ Admin-Passwort geändert');
    if (r) $('hatRoomPw').value = '';
  });
  $('hatRoomLogin').addEventListener('click', async () => {
    const pw = roomPw(); if (!pw) return;
    const r = await loraPost({ action: 'lora_room_login', password: pw }, EN ? '✓ bot logged in' : '✓ Bot angemeldet');
    if (r) $('hatRoomPw').value = '';
  });
  async function loadHat() {
    try { renderHat(await api('/api/hat')); } catch (e) { /* nächste Runde */ }
  }
  setInterval(() => { if (panelOpen('panel-hat')) loadHat(); }, 30000);
  $('hatModel').addEventListener('change', async () => {
    try { const r = await post('/api/hat', { action: 'settings', model: $('hatModel').value }); renderHat(r.hat); }
    catch (err) { note($('hatNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  $('hatSetup').addEventListener('click', async () => {
    const m = $('hatModel').value; if (!m) return;
    if (!confirm(EN ? 'Set up the HAT? Hesperos DX switches on SPI and the serial port, takes the login console off the serial port and installs gpsd and chrony (GPS time). Nothing is transmitted. Afterwards the Pi needs one restart.'
      : 'Den HAT einrichten? Hesperos DX schaltet SPI und die serielle Schnittstelle ein, nimmt die Anmeldekonsole von der Schnittstelle und installiert gpsd und chrony (Uhrzeit vom GPS). Gesendet wird nichts. Danach braucht der Pi einen Neustart.')) return;
    try { await post('/api/hat', { action: 'setup', model: m }); note($('hatNote'), EN ? 'Setup started – this takes a minute or two' : 'Einrichten gestartet – dauert ein, zwei Minuten'); loadHat(); }
    catch (err) { note($('hatNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  $('hatProbe').addEventListener('click', async () => {
    try {
      const r = await post('/api/hat', { action: 'probe' }); renderHat(r.hat);
      note($('hatNote'), r.lora === 'applied' ? (EN ? '✓ checked (nothing sent) – openHop restarted with the result' : '✓ geprüft (nichts gesendet) – openHop mit dem Ergebnis neu gestartet')
        : (EN ? '✓ checked (nothing sent)' : '✓ geprüft (nichts gesendet)'));
    }
    catch (err) { note($('hatNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  $('hatRebootBtn').addEventListener('click', async () => {
    if (!confirm(EN ? 'Restart the Raspberry Pi now? Running scans and recordings are stopped. It is back in about a minute.' : 'Den Raspberry Pi jetzt neu starten? Laufende Scans und Aufnahmen werden abgebrochen. In etwa einer Minute ist er wieder da.')) return;
    try { await post('/api/hat', { action: 'reboot' }); note($('hatNote'), EN ? 'The Pi is restarting – the page reloads in 90 s' : 'Der Pi startet neu – die Seite lädt in 90 s neu'); setTimeout(() => location.reload(), 90000); }
    catch (err) { note($('hatNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); }
  });
  const hatSet = async (body, ok) => {
    try { const r = await post('/api/hat', Object.assign({ action: 'settings' }, body)); renderHat(r.hat); note($('hatPosNote'), ok); return true; }
    catch (err) { note($('hatPosNote'), (EN ? 'Error: ' : 'Fehler: ') + err.message, true); return false; }
  };
  $('hatPosGps').addEventListener('change', e => hatSet({ pos_src: e.target.checked ? 'gps' : 'own' }, EN ? '✓ saved' : '✓ gespeichert'));
  $('hatAdvPos').addEventListener('change', e => hatSet({ advert_pos: e.target.checked }, e.target.checked ? (EN ? '✓ position will be sent in the advert' : '✓ Position wird im Advert gesendet') : (EN ? '✓ no position in the advert' : '✓ keine Position im Advert')));
  // gespeichert beim Verlassen des Felds oder mit Enter (wie überall, kein Speichern-Knopf); danach ist das Feld leer
  $('hatOwn').addEventListener('change', async () => {
    const v = $('hatOwn').value.trim(); if (!v) return;
    if (await hatSet({ own_pos: v }, EN ? '✓ own coordinates saved' : '✓ eigene Koordinaten gespeichert')) $('hatOwn').value = '';
  });
  $('hatOwn').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('hatOwn').blur(); } });
  $('hatOwnClear').addEventListener('click', () => hatSet({ own_pos: '' }, EN ? '✓ own coordinates removed' : '✓ eigene Koordinaten entfernt'));

  async function loadSticks() {
    if (sticksDirty && Date.now() - sticksDirty > 600000) sticksDirty = false;   // nach 10 min verworfen
    if (sticksEditing || sticksDirty) return;        // keine (ungespeicherte) Eingabe überschreiben
    try { renderSticks(await api('/api/sticks')); } catch (e) { /* nächste Runde */ }
  }
  setInterval(() => { if (panelOpen('panel-sticks')) loadSticks(); }, 15000);

  // ---------- System: Verlauf ----------
  let histHours = Number(localStorage.getItem('histHours') || 24), histData = null;
  const ACT_CLS = { 1: 'scan', 2: 'live', 3: 'sat' }, ACT_NAME = { 0: 'Leerlauf', 1: 'Scan', 2: 'Live', 3: 'Überflug' };
  async function loadHistory() {
    try { histData = await api('/api/system/history?hours=' + histHours); } catch (e) { return; }
    renderHistory();
  }
  function histTime(t) {
    const d = new Date(t * 1000);
    return histHours > 24 ? `${tday(d)} ${tfmt(d, { date: false, label: false })}` : tfmt(d, { date: false, label: false });
  }
  function renderHistory() {
    const box = $('histCharts'), h = histData;
    if (!h) return;
    if (!h.points.length) { box.innerHTML = '<div class="muted">Noch keine Messpunkte – der Zeitplaner schreibt den ersten eine Minute nach seinem Start (nach dem Update also gleich).</div>'; $('histRead').textContent = ''; return; }
    const W = Math.max(280, box.clientWidth || 600), L = 40, R = 8, CH = 74, BAND = 6, GAP = 2.5 * h.bucket_s;
    const x = t => L + (W - L - R) * (t - h.from) / Math.max(1, h.to - h.from);
    const pts = h.points;
    const memTop = Math.max(sysMemTotal || 0, ...pts.map(p => p.mem_avail || 0), ...pts.map(p => p.swap || 0), 100);
    const temps = pts.map(p => p.temp).filter(v => v != null);
    const tLo = Math.min(40, ...temps.map(v => Math.floor(v / 5) * 5)), tHi = Math.max(80, ...temps.map(v => Math.ceil(v / 5) * 5));
    const chart = (title, lo, hi, unit, series, ticks) => {
      const y = v => BAND + 4 + (CH - 8) * (1 - (v - lo) / (hi - lo));
      let g = '';
      for (const tv of ticks) g += `<line x1="${L}" x2="${W - R}" y1="${y(tv)}" y2="${y(tv)}" class="grid"/><text x="${L - 4}" y="${y(tv) + 3}" class="ax" text-anchor="end">${tv}${unit}</text>`;
      // Tätigkeit und Drosselung als Band oben
      const bw = Math.max(1, (W - L - R) * h.bucket_s / Math.max(1, h.to - h.from));
      for (const p of pts) {
        if (p.act) g += `<rect x="${x(p.t)}" y="0" width="${bw + 0.5}" height="${BAND}" class="act-${ACT_CLS[p.act]}"/>`;
        if (p.throttled) g += `<rect x="${x(p.t)}" y="${CH + BAND - 3}" width="${bw + 0.5}" height="3" class="act-thr"/>`;
      }
      for (const sr of series) {
        let d = '', prev = null;
        for (const p of pts) {
          const v = p[sr.key]; if (v == null) { prev = null; continue; }
          d += (prev == null || p.t - prev > GAP ? 'M' : 'L') + x(p.t).toFixed(1) + ',' + y(Math.max(lo, Math.min(hi, v))).toFixed(1);
          prev = p.t;
        }
        g += `<path d="${d}" class="${sr.cls}"/>`;
      }
      return `<div class="hchart"><div class="htitle">${title}</div><svg width="${W}" height="${CH + BAND}" viewBox="0 0 ${W} ${CH + BAND}">${g}<line class="cursor" x1="-10" x2="-10" y1="0" y2="${CH + BAND}"/></svg></div>`;
    };
    const memStep = memTop > 600 ? 400 : 200;
    const memTicks = []; for (let v = 0; v <= memTop; v += memStep) memTicks.push(v);
    let html = chart('Prozessor (Mittel je Minute, dünn: Spitze)', 0, 100, '%', [{ key: 'cpu_peak', cls: 'l-peak' }, { key: 'cpu', cls: 'l-cpu' }], [0, 50, 100])
      + chart('Arbeitsspeicher verfügbar · Swap belegt (MB)', 0, memTop, '', [{ key: 'mem_avail', cls: 'l-mem' }, { key: 'swap', cls: 'l-swap' }], memTicks)
      + chart('CPU-Temperatur', tLo, tHi, '°', [{ key: 'temp', cls: 'l-temp' }], [tLo, Math.round((tLo + tHi) / 2), tHi]);
    if (pts.some(p => p.wr_mbh != null)) {                 // Schreiblast aufs Systemlaufwerk (1.8.192), MB je Stunde
      const wTop = Math.max(50, ...pts.map(p => p.wr_mbh || 0));
      const wHi = wTop <= 50 ? 50 : wTop <= 100 ? 100 : wTop <= 250 ? 250 : wTop <= 500 ? 500 : Math.ceil(wTop / 500) * 500;
      html += chart(EN ? 'Written to the system drive (MB per hour)' : 'Aufs Systemlaufwerk geschrieben (MB je Stunde)', 0, wHi, '', [{ key: 'wr_mbh', cls: 'l-wr' }], [0, wHi / 2, wHi]);
    }
    if (pts.some(p => p.wifi_dbm != null))                  // nur wenn der Pi über WLAN hängt
      html += chart('WLAN-Empfang (dBm, schwächster Wert)', -90, -30, '', [{ key: 'wifi_dbm', cls: 'l-wifi' }], [-90, -75, -60, -45, -30]);
    // Zeitachse
    const n = Math.max(2, Math.min(7, Math.floor((W - L) / 80)));
    let ax = '';
    for (let i = 0; i < n; i++) { const t = h.from + (h.to - h.from) * i / (n - 1); ax += `<text x="${x(t)}" y="11" class="ax" text-anchor="${i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}">${histTime(t)}</text>`; }
    html += `<svg class="haxis" width="${W}" height="14">${ax}</svg>`;
    box.innerHTML = html;
    const pick = ev => {
      const r = box.getBoundingClientRect(), px = ev.clientX - r.left;
      if (px < L || px > W - R) return;
      const t = h.from + (px - L) / (W - L - R) * (h.to - h.from);
      let best = pts[0]; for (const p of pts) if (Math.abs(p.t - t) < Math.abs(best.t - t)) best = p;
      if (Math.abs(best.t - t) > GAP) { $('histRead').textContent = histTime(t) + ' · keine Daten'; return; }
      box.querySelectorAll('.cursor').forEach(l => { l.setAttribute('x1', x(best.t)); l.setAttribute('x2', x(best.t)); });
      const f = (v, u, k = 0) => v == null ? '–' : v.toFixed(k) + u;
      $('histRead').textContent = `${histTime(best.t)} · CPU ${f(best.cpu, ' %')} (Spitze ${f(best.cpu_peak, ' %')}) · verfügbar ${f(best.mem_avail, ' MB')} · Swap ${f(best.swap, ' MB')} · ${f(best.temp, ' °C', 1)}${best.wr_mbh != null ? ` · ${EN ? 'written' : 'geschrieben'} ${f(best.wr_mbh, ' MB/h')}` : ''}${best.wifi_dbm != null ? ` · WLAN ${best.wifi_dbm} dBm` : ''} · ${ACT_NAME[best.act || 0]}${best.throttled ? ' · gedrosselt' : ''}${best.top_name ? ` · größter Prozess ${best.top_name} ${best.top_mb} MB` : ''}`;
    };
    box.onpointermove = pick; box.onpointerdown = pick;
    const maxSwap = Math.max(...pts.map(p => p.swap || 0));
    $('histNote').textContent = (maxSwap >= 100 ? `Swap bis ${maxSwap} MB in diesem Zeitraum – zu Zeiten mit viel Swap können Aufnahmen Lücken haben. ` : '')
      + 'Der Zeitplaner schreibt einmal pro Minute einen Messpunkt (7 Tage aufbewahrt). Antippen oder mit der Maus zeigen die Werte zu einem Zeitpunkt.';
  }
  document.querySelectorAll('#histRange .chip').forEach(b => {
    b.classList.toggle('on', Number(b.dataset.h) === histHours);
    b.addEventListener('click', () => {
      histHours = Number(b.dataset.h); localStorage.setItem('histHours', histHours);
      document.querySelectorAll('#histRange .chip').forEach(x => x.classList.toggle('on', x === b));
      loadHistory();
    });
  });
  let histResize = null;
  window.addEventListener('resize', () => { clearTimeout(histResize); histResize = setTimeout(() => { if (sysVisible()) renderHistory(); }, 200); });
  setInterval(() => { if (['panel-now', 'panel-pi', 'panel-procs'].some(panelOpen)) loadSysLive(); }, 5000);
  setInterval(() => { if (panelOpen('panel-hist')) loadHistory(); }, 60000);
  $('cleanupKeepSstv').addEventListener('change', async e => {
    try { await post('/api/cleanup/keep-sstv', { on: e.target.checked }); settings.cleanup_keep_sstv = e.target.checked; toast(EN ? '✓ saved' : '✓ gespeichert'); }
    catch (err) { toast((EN ? 'Error: ' : 'Fehler: ') + err.message); }
  });
  $('cleanupAuto').addEventListener('change', async e => {
    try { const d = await post('/api/settings', { cleanup_auto_days: Number(e.target.value) }); settings.cleanup_auto_days = d.settings.cleanup_auto_days;
          note($('cleanupNote'), Number(e.target.value) ? '✓ gespeichert – wird alle 15 min geprüft, geschützte Treffer (★) bleiben' : '✓ automatisches Löschen aus'); }
    catch (x) { note($('cleanupNote'), 'Fehler: ' + x.message, true); }
  });

  // ---------- Zugangsschutz ----------
  async function loadAuth() {
    let a; try { a = await api('/api/auth'); } catch (e) { return; }
    let txt = a.enabled ? 'Zugangsschutz aktiv' : 'Kein Passwort gesetzt – das Dashboard ist für jeden im Netz offen.';
    if (a.enabled && a.trusted_here) txt += ' · dieses Gerät ist in einem freigegebenen Netz';
    else if (a.enabled && a.logged_in) txt += ' · angemeldet';
    $('authState').textContent = txt;
    $('authState').classList.toggle('warn-text', !a.enabled);
    $('authCurWrap').hidden = !a.enabled;
    $('authOff').hidden = !a.enabled;
    $('authLogout').hidden = !(a.enabled && a.logged_in);
    $('authSave').textContent = a.enabled ? 'Passwort ändern' : 'Passwort setzen';
    $('authTrusted').value = (a.trusted_networks || []).join(', ');
    if (document.activeElement !== $('authHosts')) $('authHosts').value = (a.extra_hosts || []).join(', ');
  }
  $('authSave').addEventListener('click', async () => {
    if ($('authNew').value !== $('authNew2').value) { note($('authNote'), 'Die neuen Passwörter stimmen nicht überein', true); return; }
    try {
      await post('/api/auth/password', { current: $('authCur').value, new: $('authNew').value });
      ['authCur', 'authNew', 'authNew2'].forEach(id => $(id).value = '');
      note($('authNote'), '✓ Passwort gespeichert – andere Geräte müssen sich neu anmelden'); loadAuth();
    } catch (e) { note($('authNote'), 'Fehler: ' + e.message, true); }
  });
  $('authOff').addEventListener('click', async () => {
    if (!confirm('Zugangsschutz wirklich ausschalten?')) return;
    try { await post('/api/auth/off', { current: $('authCur').value }); $('authCur').value = ''; note($('authNote'), '✓ Zugangsschutz ausgeschaltet'); loadAuth(); }
    catch (e) { note($('authNote'), 'Fehler: ' + e.message, true); }
  });
  $('authLogout').addEventListener('click', async () => { try { await post('/api/logout'); } catch (e) { } location.href = '/login'; });
  $('authTrusted').addEventListener('change', () => $('authTrustedSave').click());
  $('authHosts').addEventListener('change', async () => {     // weitere Namen (Schutz gegen DNS-Rebinding, 1.8.218)
    try { await post('/api/auth/hosts', { hosts: $('authHosts').value }); note($('authNote'), '✓ Namen gespeichert'); loadAuth(); }
    catch (e) { note($('authNote'), 'Fehler: ' + e.message, true); }
  });
  $('authTrustedSave').addEventListener('click', async () => {
    try { await post('/api/auth/trusted', { networks: $('authTrusted').value }); note($('authNote'), '✓ Netze gespeichert'); loadAuth(); }
    catch (e) { note($('authNote'), 'Fehler: ' + e.message, true); }
  });
  loadAuth();

  // ---------- Webseite: SSTV-Bilder hochladen (bin/publish.py, WordPress-Plugin) ----------
  async function loadPublish() {
    let d; try { d = await api('/api/publish'); } catch (e) { return; }
    const c = d.cfg || {};
    if (!document.activeElement.closest?.('#panel-publish')) {
      $('pubOn').checked = !!c.enabled; $('pubUrl').value = c.url || ''; $('pubUser').value = c.user || ''; $('pubBcn').checked = !!c.beacons;
      $('pubSite').value = c.site || ''; $('pubLoc').value = String(c.loc_prec || 0);
      $('pubStatus').value = c.status || 'draft'; $('pubMin').value = c.min_complete ?? 60;
      $('pubPw').placeholder = c.has_password ? (EN ? '•••• saved – leave empty = unchanged' : '•••• gespeichert – leer lassen = unverändert') : 'xxxx xxxx xxxx xxxx xxxx xxxx';
    }
    // Kurzstand (1.8.248): SSTV und Baken getrennt
    const sumParts = [c.enabled ? (EN ? (c.status === 'publish' ? 'SSTV on, public' : 'SSTV on, as draft') : (c.status === 'publish' ? 'SSTV an, sofort öffentlich' : 'SSTV an, als Entwurf')) : '',
      c.beacons ? (EN ? 'beacons on' : 'Baken an') : ''].filter(Boolean);
    $('pubSum').textContent = '· ' + (sumParts.join(' · ') || (EN ? 'off' : 'aus'));
    $('pubTest').hidden = !c.enabled;                          // Testbild nur mit SSTV-Bildern
    $('pubSite').placeholder = EN ? 'e.g. club house, Springfield' : 'z. B. Vereinsheim, Fürth';
    const tm = t => tfmt(t, { date: true });
    const q = (d.queue || []).map(e => `<div>⏳ ${esc(e.source || e.key)} – ${e.error ? 'neuer Versuch in ' + Math.ceil(e.waiting_s / 60) + ' min (' + esc(e.error) + ')' : e.waiting_s ? 'wartet noch ' + e.waiting_s + ' s (Bild wächst)' : 'geht gleich raus'}</div>`);
    const l = (d.log || []).map(e => `<div>${e.state === 'Entwurf' || e.state === 'veröffentlicht' ? '✓' : '·'} ${tm(e.t)} ${esc(e.sat || e.key)} – ${esc(e.state)}${e.link ? ` · <a href="${esc(e.link)}" target="_blank" rel="noopener">ansehen</a>` : ''}${e.edit ? ` · <a href="${esc(e.edit)}" target="_blank" rel="noopener">freigeben</a>` : ''}${e.error ? ' (' + esc(e.error) + ')' : ''}</div>`);
    $('pubLog').innerHTML = q.concat(l).join('') || 'Noch nichts hochgeladen.';
  }
  async function savePublish() {
    const body = { enabled: $('pubOn').checked, url: $('pubUrl').value.trim(), user: $('pubUser').value.trim(),
                   status: $('pubStatus').value, min_complete: Number($('pubMin').value || 60), beacons: $('pubBcn').checked,
                   site: $('pubSite').value.trim(), loc_prec: Number($('pubLoc').value || 0) };
    if ($('pubPw').value.trim()) body.app_password = $('pubPw').value.trim();
    try { await post('/api/publish', body); $('pubPw').value = ''; note($('pubNote'), '✓ gespeichert'); loadPublish(); }
    catch (e) { note($('pubNote'), 'Fehler: ' + e.message, true); }
  }
  autoSave($('panel-publish'), savePublish, el => !el.closest('#pubOn, #pubUrl, #pubUser, #pubPw, #pubStatus, #pubMin, #pubBcn, #pubSite, #pubLoc'));
  $('pubPing').addEventListener('click', async () => {
    note($('pubNote'), 'frage die Seite …');
    // 1.8.248: geprüft wird, was angehakt ist – SSTV-Galerie, Baken-Plugin oder beides (ohne Haken: beides)
    try { const d = await post('/api/publish/test', { what: 'ping' }), ch = d.checks || { sstv: Object.assign({ ok: true }, d.result || {}) };
          const name = k => k === 'sstv' ? (EN ? 'SSTV gallery' : 'SSTV-Galerie') : (EN ? 'Beacons plugin' : 'Baken-Plugin');
          const line = (k, r) => r.ok ? `✓ ${name(k)}: ${EN ? 'connected to' : 'verbunden mit'} ${r.site || (EN ? 'the site' : 'der Seite')} ${EN ? 'as' : 'als'} ${r.user || '?'} – Plugin ${r.version || '?'}`
            + (k === 'sstv' && !r.can_publish ? (EN ? ' (may only create drafts)' : ' (darf nur Entwürfe anlegen)') : '')
            : `✗ ${name(k)}: ${String(r.error || '').replace(/^(HTTP \d+: )?(.*)$/, (x, a, b) => (a || '') + I18N.t(b))}`;
          note($('pubNote'), Object.entries(ch).map(([k, r]) => line(k, r)).join(' · '), Object.values(ch).some(r => !r.ok)); }
    catch (e) { note($('pubNote'), 'Fehler: ' + e.message, true); }
  });
  $('pubTest').addEventListener('click', async () => {
    note($('pubNote'), 'sende Testbild …');
    try { const d = await post('/api/publish/test', { what: 'image' }); const r = d.result || {};
          note($('pubNote'), '✓ Testbild als Entwurf angelegt – in WordPress unter „SSTV-Bilder“ zu sehen'); loadPublish();
          if (r.edit) $('pubLog').insertAdjacentHTML('afterbegin', `<div>✓ Testbild · <a href="${esc(r.edit)}" target="_blank" rel="noopener">in WordPress öffnen</a></div>`); }
    catch (e) { note($('pubNote'), 'Fehler: ' + e.message, true); }
  });
  loadPublish(); setInterval(() => { if (panelOpen('panel-publish')) loadPublish(); }, 30000);

  // ---------- Sprache ----------
  // Land / Bandplan (IARU-Region): Bänder, Relais, APRS, Jedermannfunk nach dem Bandplan des Landes
  function renderCountry() {
    const sel = $('country'); if (!settings || !settings.countries) return;
    sel.innerHTML = settings.countries.map(c => `<option value="${c.code}">${esc(c.name)} (IARU Region ${c.region})</option>`).join('');
    sel.value = settings.country || 'DE';
    if (sel.value === 'US' && $('liveFreq').value === '145.500' && !(settings.live_state || {}).freq_hz) $('liveFreq').value = '146.520';   // US-Anruffrequenz
    const sug = settings.country_suggest;
    $('countryHint').textContent = sug && sug !== sel.value
      ? `Dein Locator liegt vermutlich in: ${(settings.countries.find(c => c.code === sug) || {}).name || sug}.`
      : (sel.value === 'US' ? 'US-Bandplan nach ARRL: 1.25 m, 33 cm, FRS/GMRS, MURS, NOAA Weather Radio, APRS 144.390, Relais mit US-Ablagen.'
         : (((settings.countries.find(c => c.code === sel.value) || {}).note) || ''));
  }
  $('country').addEventListener('change', async e => {
    try {
      await post('/api/settings', { country: e.target.value });
      await loadSettings(); await loadBandplan(); renderBands(); loadSatPasses(); loadRadioWx(); loadCalendar();
      note($('stationNote'), '✓ Bandplan gewechselt – Bänder neu wählen, gilt ab dem nächsten Scan');
    } catch (err) { note($('stationNote'), 'Fehler: ' + err.message, true); }
  });
  $('uiLang').value = I18N.lang;
  $('uiLang').addEventListener('change', e => I18N.set(e.target.value));
  // Zeitangaben (für alle: Dashboard, Hinweise, Mail, Telegram, Webseite): UTC oder Ortszeit des Pi
  $('uiTime').addEventListener('change', async e => {
    try { await post('/api/settings', { time_mode: e.target.value }); toast('✓ Zeitangaben: ' + (e.target.value === 'utc' ? 'UTC' : (EN ? 'local time' : 'Ortszeit'))); setTimeout(() => location.reload(), 900); }
    catch (err) { toast('Fehler: ' + err.message); }
  });
  // Design (je Browser): Auswahl unter Station und Knopf ◐ oben rechts
  if (window.HSPTheme) {
    const T = window.HSPTheme, tsel = $('uiTheme');
    tsel.innerHTML = T.list.map(([k, v]) => `<option value="${k}">${v}</option>`).join('');
    tsel.value = T.get();
    tsel.addEventListener('change', e => { T.set(e.target.value); toast('✓ Design: ' + T.label(T.get()) + ' (nur dieser Browser)'); });
    $('themeBtn').addEventListener('click', () => { T.set(T.next()); tsel.value = T.get(); toast('Design: ' + T.label(T.get())); });
  } else { $('themeBtn').hidden = true; }
  // Vollbild fürs ganze Dashboard (1.8.190) – z. B. für einen Monitor an der Wand. Nur wo der Browser es kann
  // (iPhone-Safari kennt es nicht: Knopf bleibt weg). Esc oder der Knopf beendet es.
  (() => {
    const b = $('fsBtn'), de = document.documentElement;
    const req = de.requestFullscreen || de.webkitRequestFullscreen, cur = () => document.fullscreenElement || document.webkitFullscreenElement;
    const exit = document.exitFullscreen || document.webkitExitFullscreen;
    if (!req || !(document.fullscreenEnabled || document.webkitFullscreenEnabled)) return;
    b.hidden = false;
    const upd = () => { const on = !!cur(); b.classList.toggle('fs-active', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.title = on ? (EN ? 'Leave full screen (Esc)' : 'Vollbild beenden (Esc)') : (EN ? 'Full screen' : 'Vollbild'); };
    b.addEventListener('click', () => { try { const r = cur() ? exit.call(document) : req.call(de); if (r && r.catch) r.catch(() => toast(EN ? 'Full screen not possible here' : 'Vollbild hier nicht möglich')); } catch (e) { toast(EN ? 'Full screen not possible here' : 'Vollbild hier nicht möglich'); } });
    document.addEventListener('fullscreenchange', upd); document.addEventListener('webkitfullscreenchange', upd); upd();
  })();

  // ---------- Start ----------
  (async () => {
    // Einstellungen laden. Startet der Pi gerade neu (Update, Neustart), kommt „Failed to fetch“: dann ruhig
    // weiter versuchen, bis er wieder antwortet – statt einer roten Fehlermeldung und einer leeren Einstellungsseite.
    const loadInitial = async () => { await loadBandplan(); await loadSettings(); };
    try { await loadInitial(); } catch (e) {
      if (!(e instanceof TypeError)) toast((EN ? 'Settings could not be loaded: ' : 'Einstellungen nicht ladbar: ') + e.message, 6000, true);
      else {
        toast(EN ? 'Pi not reachable right now (restarting?) – settings load as soon as it answers' : 'Pi gerade nicht erreichbar (startet neu?) – Einstellungen kommen, sobald er antwortet', 5000, false);
        (async () => {
          for (let i = 1; i <= 60; i++) {
            await new Promise(r => setTimeout(r, Math.min(10000, 2000 * i)));
            try { await loadInitial(); toast(EN ? '✓ Pi reachable again – settings loaded' : '✓ Pi wieder erreichbar – Einstellungen geladen'); refreshData(); return; }
            catch (e2) { if (!(e2 instanceof TypeError)) { toast((EN ? 'Settings could not be loaded: ' : 'Einstellungen nicht ladbar: ') + e2.message, 6000, true); return; } }
          }
        })();
      }
    }
    await pollStatus();
    await refreshData();

    setInterval(pollLive, 1000);
    setInterval(pollStatus, 2000);
    loadSatPasses(); setInterval(() => { if (pageShown()) loadSatPasses(); }, 30000);
    document.addEventListener('hsp:back', () => loadSatPasses());
    loadTropo(); loadRadioWx();                          // Funkwetter (afu.tools), alle 5 min bei offenem Scan-Reiter
    loadCalendar(); setInterval(() => { if (!document.hidden) loadCalendar(); }, 15 * 60000);
    loadEibiScan();
    loadScanSummary(); setInterval(() => { if (document.visibilityState === 'visible') loadScanSummary(); }, 30000);
    setInterval(renderNextPass, 15000);
    // Trefferliste nur bei offenem Reiter nachladen (1.8.38) – der Zähler am Reiter kommt aus loadStats
    setInterval(() => { if (document.visibilityState === 'visible') { loadStats(); if (!document.querySelector('section.view[data-view="hits"][hidden]')) loadHits(); } }, 20000);
    setInterval(() => { if (document.visibilityState === 'visible') { loadRuns(); loadLog(); } }, 60000);
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { pollStatus(); refreshData(); } });
  })();
})();
