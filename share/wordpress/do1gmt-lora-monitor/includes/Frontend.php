<?php
namespace Do1Gmt\LoraMonitor;

defined('ABSPATH') || exit;

final class Frontend {
    private static bool $import_triggered = false;
    private static bool $monitor_rendered = false;

    public static function boot(): void {
        add_shortcode('do1gmt_lora_monitor', [self::class, 'monitor']);
        add_shortcode('do1gmt_lora_messages', [self::class, 'messages']);
        add_shortcode('do1gmt_lora_stats', [self::class, 'stats']);
        add_shortcode('do1gmt_lora_node', [self::class, 'node']);
        add_action('wp_ajax_d1lm_refresh', [self::class, 'ajax_refresh']);
        add_action('wp_ajax_nopriv_d1lm_refresh', [self::class, 'ajax_refresh']);
    }

    /**
     * Stößt – falls aktiviert – einen NICHT blockierenden Abruf an.
     * Der eigentliche MQTT-Socket läuft in WP-Cron, nicht im Page-Load.
     */
    /**
     * Seiten mit Live-Daten nicht zwischenspeichern (0.10.2): Cache-Plugins (WP Super Cache, W3 Total Cache, LiteSpeed,
     * WP Rocket …) lieferten sonst nach dem Neuladen eine alte Fassung aus – „0 Pakete“, obwohl Daten da sind.
     */
    private static function no_page_cache(): void {
        if (!defined('DONOTCACHEPAGE')) define('DONOTCACHEPAGE', true);
        if (!defined('DONOTCACHEOBJECT')) define('DONOTCACHEOBJECT', true);
        if (!headers_sent()) nocache_headers();
        do_action('litespeed_control_set_nocache', 'do1gmt-lora-monitor: Live-Daten');
    }

    private static function maybe_trigger(): void {
        self::no_page_cache();
        if (self::$import_triggered) return;
        self::$import_triggered = true;

        $o = Plugin::options();
        if (empty($o['frontend_autofetch'])) return;
        if ((int)$o['cache_seconds'] > 0) {
            $last = (int) get_transient('d1lm_last_import');
            if ($last && time() - $last < (int)$o['cache_seconds']) return;
        }
        // Einmal-Event so früh wie möglich; WP führt Cron per Loopback (nicht blockierend) aus.
        if (!wp_next_scheduled(Cron::HOOK)) {
            wp_schedule_single_event(time(), Cron::HOOK);
        }
        spawn_cron();
    }

    // ---------------------------------------------------------------------

    private static function css(): string {
        static $done = false;
        if ($done) return '';
        $done = true;
        return '<style>
            .d1lm-wrap{--d1lm-bg:var(--panel,rgba(255,240,194,.86));--d1lm-ink:var(--ink,#24190e);--d1lm-muted:var(--muted,#6e5635);--d1lm-green:var(--green,#587c12);--d1lm-line:var(--line,rgba(92,58,20,.28));--d1lm-radius:var(--radius,18px);--d1lm-shadow:var(--shadow,0 18px 55px rgba(82,45,10,.22));--d1lm-tile:rgba(255,244,207,.94);width:min(var(--max,1180px),calc(100% - 48px));margin:1.35rem auto;font-family:inherit;color:var(--d1lm-ink)}
            .d1lm-card{background:var(--d1lm-bg);border:1px solid var(--d1lm-line);border-radius:var(--d1lm-radius);box-shadow:var(--d1lm-shadow);padding:1.25rem}
            .d1lm-card + .d1lm-card{margin-top:1rem}
            .d1lm-card h3,.d1lm-card h4,.d1lm-title{margin:0 0 .2rem;color:var(--d1lm-green);line-height:1.2}
            .d1lm-title{font-size:1.2rem}
            .d1lm-head{display:flex;gap:1rem;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;margin-bottom:.85rem}
            .d1lm-sub{margin:.2rem 0 0;font-size:.92rem;color:var(--d1lm-muted)}
            .d1lm-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.7rem;margin:.85rem 0}
            .d1lm-kpi{border:1px solid var(--d1lm-line);border-radius:14px;padding:.8rem;background:var(--d1lm-tile);min-height:4.2rem}
            .d1lm-kpi b{display:block;font-size:.72rem;letter-spacing:.04em;text-transform:uppercase;color:var(--d1lm-muted);margin-bottom:.3rem}
            .d1lm-kpi span{font-size:1rem;color:var(--d1lm-ink)}
            .d1lm-table-wrap{overflow:visible;margin-top:.75rem}
            .d1lm-table{width:100%;border-collapse:collapse;font-size:.94rem}
            .d1lm-table th,.d1lm-table td{padding:.58rem .5rem;border-bottom:1px solid var(--d1lm-line);vertical-align:top;text-align:left}
            .d1lm-table th{font-weight:700;white-space:nowrap;color:var(--d1lm-ink)}
            .d1lm-table a{color:var(--d1lm-green)}
            .d1lm-table td{overflow-wrap:anywhere}
            .d1lm-c-time{white-space:nowrap}
            .d1lm-c-text{max-width:40ch}
            .d1lm-c-von{max-width:22ch}
            .d1lm-empty{padding:.85rem 0;color:var(--d1lm-muted)}
            .d1lm-type,.d1lm-src{display:inline-block;border:1px solid var(--d1lm-line);border-radius:999px;padding:.14rem .5rem;font-size:.8rem;background:rgba(255,244,207,.90);color:var(--d1lm-green);white-space:nowrap}
            .d1lm-src-self{background:rgba(88,124,18,.16)}
            .d1lm-src-gw{background:rgba(197,121,40,.16);color:var(--d1lm-ink)}
            .d1lm-muted{color:var(--d1lm-muted)}
            .d1lm-code{font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace}
            .d1lm-ph{position:relative;cursor:help;outline:none}
            .d1lm-ph.d1lm-from{border-bottom:1px dotted var(--d1lm-line)}
            .d1lm-ph-label{overflow-wrap:anywhere}
            .d1lm-pop{position:fixed;z-index:99999;display:none;min-width:280px;max-width:min(420px,92vw);padding:.6rem .75rem;background:rgba(255,239,190,.99);border:1px solid var(--d1lm-line);border-radius:12px;box-shadow:var(--d1lm-shadow);font-size:.86rem;white-space:normal}
            .d1lm-ph:hover .d1lm-pop,.d1lm-ph:focus .d1lm-pop,.d1lm-ph:focus-within .d1lm-pop{display:block}
            .d1lm-pop-row{display:flex;gap:1rem;justify-content:space-between;padding:.16rem 0}
            .d1lm-pop-k{color:var(--d1lm-muted);white-space:nowrap}
            .d1lm-pop-v{text-align:right;word-break:normal;overflow-wrap:anywhere}
            .d1lm-json{white-space:pre-wrap;word-break:break-word;max-height:240px;overflow:auto;font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;font-size:.78rem;margin:0}
            .d1lm-statbar{display:flex;flex-wrap:wrap;gap:.5rem;margin:.1rem 0 .55rem}
            .d1lm-stat{display:inline-flex;align-items:baseline;gap:.45rem;border:1px solid var(--d1lm-line);border-radius:999px;padding:.34rem .85rem;background:rgba(255,244,207,.72);box-shadow:0 1px 2px rgba(92,58,20,.06)}
            .d1lm-stat b{font-size:.66rem;letter-spacing:.05em;text-transform:uppercase;color:var(--d1lm-muted);font-weight:800}
            .d1lm-stat-v{font-size:1.02rem;font-weight:800;color:var(--d1lm-ink)}
            .d1lm-mqtt{font-size:.85rem;margin:0 0 .9rem;color:var(--d1lm-muted)}
            .d1lm-live{font-size:.78rem;margin:-.5rem 0 .9rem;color:var(--d1lm-muted);display:flex;align-items:center;gap:.4rem}
            .d1lm-livedot{width:.5rem;height:.5rem;border-radius:50%;background:var(--d1lm-green);box-shadow:0 0 0 0 rgba(88,124,18,.5);animation:d1lmpulse 2s infinite}
            @keyframes d1lmpulse{0%{box-shadow:0 0 0 0 rgba(88,124,18,.45)}70%{box-shadow:0 0 0 .4rem rgba(88,124,18,0)}100%{box-shadow:0 0 0 0 rgba(88,124,18,0)}}
            .d1lm-nodesel{display:flex;flex-wrap:wrap;align-items:center;gap:.4rem;margin-top:.2rem}
            .d1lm-nodesel-lbl{font-size:.7rem;color:var(--d1lm-muted);font-weight:800;text-transform:uppercase;letter-spacing:.05em;margin-right:.15rem}
            .d1lm-nodebtn{border:1px solid var(--d1lm-line);border-radius:10px;padding:.34rem .6rem;background:rgba(255,255,235,.5);color:var(--d1lm-ink);font-weight:700;cursor:pointer;font-size:.86rem}
            .d1lm-nodebtn.d1lm-active{background:var(--d1lm-green);color:#fff;border-color:var(--d1lm-green)}
            .d1lm-pager{display:flex;flex-wrap:wrap;gap:.3rem;align-items:center;margin-top:.7rem}
            .d1lm-pg{border:1px solid var(--d1lm-line);border-radius:8px;padding:.28rem .55rem;background:rgba(255,244,207,.68);color:var(--d1lm-green);font-weight:700;cursor:pointer;font-size:.85rem;min-width:2rem}
            .d1lm-pg:hover{background:rgba(255,244,207,.95)}
            .d1lm-pg[disabled]{opacity:.45;cursor:default}
            .d1lm-pgcur{background:var(--d1lm-green);color:#fff;border-color:var(--d1lm-green)}
            .d1lm-pgsep{color:var(--d1lm-muted);padding:0 .15rem}
            .d1lm-thide{display:none!important}
            .d1lm-cols{border:1px solid var(--d1lm-line);border-radius:14px;padding:.7rem .8rem;background:rgba(255,255,235,.4);margin-bottom:1rem}
            .d1lm-cols-title{margin:0 0 .5rem;color:var(--d1lm-green);font-weight:800;font-size:.95rem}
            .d1lm-cols-pills{display:flex;flex-wrap:wrap;gap:.35rem;margin-bottom:.55rem}
            .d1lm-cb{display:inline-flex;align-items:center;gap:.32rem;padding:.32rem .5rem;border-radius:10px;background:rgba(255,255,235,.5);border:1px solid var(--d1lm-line);cursor:pointer;font-weight:700;font-size:.88rem;color:var(--d1lm-ink);min-height:34px}
            .d1lm-cb input{width:auto;margin:0;transform:scale(.9)}
            .d1lm-cols-actions{display:flex;flex-wrap:wrap;gap:.4rem}
            .d1lm-cols-actions button{border:1px solid var(--d1lm-line);border-radius:10px;padding:.4rem .6rem;background:rgba(255,244,207,.68);color:var(--d1lm-green);font-weight:800;cursor:pointer;font-size:.86rem}
            .d1lm-cols-actions button:hover{background:rgba(255,244,207,.96)}
            .d1lm-table[data-hide~="zeit"] .d1lm-col-zeit,
            .d1lm-table[data-hide~="typ"] .d1lm-col-typ,
            .d1lm-table[data-hide~="text"] .d1lm-col-text,
            .d1lm-table[data-hide~="von"] .d1lm-col-von,
            .d1lm-table[data-hide~="quelle"] .d1lm-col-quelle,
            .d1lm-table[data-hide~="rssi"] .d1lm-col-rssi,
            .d1lm-table[data-hide~="snr"] .d1lm-col-snr{display:none}
            @media(max-width:720px){.d1lm-table-wrap{overflow-x:auto}}
        </style>'
        . self::js();
    }

    private static function js(): string {
        static $done = false;
        if ($done) return '';
        $done = true;
        return '<script>(function(){'
            . 'function place(t){var p=t.querySelector(".d1lm-pop");if(!p)return;'
            . 'var od=p.style.display,ov=p.style.visibility;p.style.display="block";p.style.visibility="hidden";'
            . 'var r=t.getBoundingClientRect(),pr=p.getBoundingClientRect(),vw=window.innerWidth,vh=window.innerHeight,m=8;'
            . 'var top=r.bottom+4;if(top+pr.height>vh-m){var up=r.top-pr.height-4;top=up>m?up:Math.max(m,vh-pr.height-m);}'
            . 'var left=r.left;if(left+pr.width>vw-m)left=vw-pr.width-m;if(left<m)left=m;'
            . 'p.style.top=top+"px";p.style.left=left+"px";p.style.display=od;p.style.visibility=ov;}'
            . 'function on(e){var t=e.target&&e.target.closest?e.target.closest(".d1lm-ph"):null;if(t)place(t);}'
            . 'document.addEventListener("pointerover",on,true);'
            . 'document.addEventListener("focusin",on,true);'
            . 'var KEY="d1lm_cols",MIN=["zeit","text","von"],ALL=["zeit","typ","text","von","quelle","rssi","snr"];'
            . 'function apply(v){var hide=ALL.filter(function(c){return v.indexOf(c)<0;}).join(" ");'
            . 'document.querySelectorAll(".d1lm-table").forEach(function(t){t.setAttribute("data-hide",hide);});'
            . 'document.querySelectorAll(".d1lm-cb input[data-col]").forEach(function(cb){cb.checked=v.indexOf(cb.getAttribute("data-col"))>=0;});}'
            . 'function load(){try{var s=localStorage.getItem(KEY);if(s)return JSON.parse(s);}catch(e){}return (window.innerWidth<=720)?MIN.slice():ALL.slice();}'
            . 'function save(v){try{localStorage.setItem(KEY,JSON.stringify(v));}catch(e){}}'
            . 'function cur(){var v=[];document.querySelectorAll(".d1lm-cb input[data-col]").forEach(function(cb){if(cb.checked)v.push(cb.getAttribute("data-col"));});return v;}'
            . 'function initCols(){if(!document.querySelector(".d1lm-cb input[data-col]"))return;apply(load());'
            . 'document.addEventListener("change",function(e){if(e.target&&e.target.matches&&e.target.matches(".d1lm-cb input[data-col]")){var v=cur();apply(v);save(v);}});'
            . 'document.addEventListener("click",function(e){var b=e.target.closest?e.target.closest("[data-cols]"):null;if(!b)return;var v=(b.getAttribute("data-cols")==="min")?MIN.slice():ALL.slice();apply(v);save(v);});}'
            . 'function busy(){try{return !!document.querySelector(".d1lm-ph:hover,.d1lm-ph:focus-within");}catch(e){return false;}}'
            . 'var PER=50;'
            . 'function pageRows(tbl){var b=tbl.querySelector("tbody");if(!b)return[];return Array.prototype.slice.call(b.children).filter(function(r){return !r.classList.contains("d1lm-emptyrow")&&!r.classList.contains("d1lm-thide");});}'
            . 'function pager(node,cur,pages){if(pages<=1)return "";var h="";function bt(p,l,d,c){return "<button type=\\"button\\" class=\\"d1lm-pg"+(c?" "+c:"")+"\\" data-pg=\\""+p+"\\" data-node=\\""+node+"\\""+(d?" disabled":"")+">"+l+"</button>";}'
            . 'h+=bt(cur-1,"‹",cur<=1,"");var s=Math.max(1,cur-2),e=Math.min(pages,cur+2);'
            . 'if(s>1){h+=bt(1,"1",false,"");if(s>2)h+="<span class=\\"d1lm-pgsep\\">…</span>";}'
            . 'for(var p=s;p<=e;p++){h+=bt(p,String(p),p===cur,p===cur?"d1lm-pgcur":"");}'
            . 'if(e<pages){if(e<pages-1)h+="<span class=\\"d1lm-pgsep\\">…</span>";h+=bt(pages,String(pages),false,"");}'
            . 'h+=bt(cur+1,"›",cur>=pages,"");return h;}'
            . 'function paginate(){document.querySelectorAll(".d1lm-table[data-node]").forEach(function(tbl){'
            . 'var node=tbl.getAttribute("data-node"),rows=pageRows(tbl),pages=Math.max(1,Math.ceil(rows.length/PER));'
            . 'var cur=parseInt(tbl.getAttribute("data-page")||"1",10);if(cur>pages)cur=pages;if(cur<1)cur=1;tbl.setAttribute("data-page",cur);'
            . 'rows.forEach(function(r,i){r.style.display=(Math.floor(i/PER)+1===cur)?"":"none";});'
            . 'var pg=document.querySelector(".d1lm-pager[data-node=\\""+node+"\\"]");if(pg)pg.innerHTML=pager(node,cur,pages);});}'
            . 'function anyPaged(){var t=document.querySelectorAll(".d1lm-table[data-node]");for(var i=0;i<t.length;i++){if((t[i].getAttribute("data-page")||"1")!=="1")return true;}return false;}'
            . 'var TKEY="d1lm_types";'
            . 'function loadTypes(){try{var s=localStorage.getItem(TKEY);if(s)return JSON.parse(s);}catch(e){}return null;}'
            . 'function curTypes(){var v=[];document.querySelectorAll(".d1lm-tb input[data-type]").forEach(function(cb){if(cb.checked)v.push(cb.getAttribute("data-type"));});return v;}'
            . 'function applyTypes(){var en=loadTypes();'
            . 'document.querySelectorAll(".d1lm-table tbody tr[data-type]").forEach(function(r){var ty=r.getAttribute("data-type");r.classList.toggle("d1lm-thide",!!(en&&en.indexOf(ty)<0));});'
            . 'document.querySelectorAll(".d1lm-tb input[data-type]").forEach(function(cb){cb.checked=(!en||en.indexOf(cb.getAttribute("data-type"))>=0);});'
            . 'paginate();}'
            . 'var NKEY="d1lm_node",selNode="all";'
            . 'function applyNode(s){selNode=s;document.querySelectorAll(".d1lm-node").forEach(function(b){b.style.display=(s==="all"||b.getAttribute("data-node")===s)?"":"none";});'
            . 'document.querySelectorAll(".d1lm-nodebtn").forEach(function(x){x.classList.toggle("d1lm-active",x.getAttribute("data-node-sel")===s);});}'
            . 'function loadNode(){try{var s=localStorage.getItem(NKEY);if(s)return s;}catch(e){}return "all";}'
            . 'function initView(){'
            . 'document.addEventListener("click",function(e){var b=e.target.closest?e.target.closest(".d1lm-pg"):null;if(!b)return;var tbl=document.querySelector(".d1lm-table[data-node=\\""+b.getAttribute("data-node")+"\\"]");if(!tbl)return;tbl.setAttribute("data-page",b.getAttribute("data-pg"));paginate();});'
            . 'document.addEventListener("click",function(e){var b=e.target.closest?e.target.closest(".d1lm-nodebtn"):null;if(!b)return;var s=b.getAttribute("data-node-sel");applyNode(s);try{localStorage.setItem(NKEY,s);}catch(x){}});'
            . 'document.addEventListener("change",function(e){if(e.target&&e.target.matches&&e.target.matches(".d1lm-tb input[data-type]")){var v=curTypes();try{localStorage.setItem(TKEY,JSON.stringify(v));}catch(x){}applyTypes();}});'
            . 'document.addEventListener("click",function(e){var b=e.target.closest?e.target.closest("[data-types]"):null;if(!b)return;var all=[];document.querySelectorAll(".d1lm-tb input[data-type]").forEach(function(cb){all.push(cb.getAttribute("data-type"));});var v=(b.getAttribute("data-types")==="none")?[]:all;try{localStorage.setItem(TKEY,JSON.stringify(v));}catch(x){}applyTypes();});'
            . 'selNode=loadNode();applyTypes();applyNode(selNode);}'
            . 'function setLive(t){var e=document.querySelector(".d1lm-livetxt");if(e)e.textContent=t;}'
            . 'function hhmmss(){var d=new Date();function p(n){return(n<10?"0":"")+n;}return p(d.getHours())+":"+p(d.getMinutes())+":"+p(d.getSeconds());}'
            . 'function initLive(){var L=window.d1lmLive;if(!L)return;var live=document.getElementById("d1lm-live");if(!live)return;'
            . 'setLive(L.interval?"Auto-Aktualisierung alle "+(L.interval/1000)+" s":"Auto-Aktualisierung aus");'
            . 'function tick(){if(busy()||anyPaged())return;fetch(L.url+"?action="+L.action+"&_="+Date.now(),{credentials:"same-origin",cache:"no-store"})'
            . '.then(function(r){return r.text();}).then(function(h){if(h&&h.indexOf("d1lm-statbar")>=0){live.innerHTML=h;apply(load());applyTypes();applyNode(selNode);setLive("zuletzt aktualisiert "+hhmmss());}else{setLive("Aktualisierung fehlgeschlagen");}}).catch(function(){setLive("Aktualisierung fehlgeschlagen");});}'
            . 'tick();if(L.interval)setInterval(tick,L.interval);}'
            . 'function init(){initCols();initView();initLive();}'
            . 'if(document.readyState!=="loading")init();else document.addEventListener("DOMContentLoaded",init);'
            . '})();</script>';
    }

    private static function rows(int $limit = 50, ?string $type = null, array $owners = []): array {
        global $wpdb;
        [$inSql, $inP] = self::in_clause($owners);
        $t = $wpdb->prefix . 'd1lm_packets';
        $sec = Plugin::secret_sql();                                // 0.10.3: geheime Befehle nicht zeigen
        if ($type !== null) {
            return $wpdb->get_results(
                $wpdb->prepare("SELECT * FROM $t WHERE packet_type = %s" . $inSql . $sec . " ORDER BY id DESC LIMIT %d", array_merge([$type], $inP, [$limit]))
            ) ?: [];
        }
        return $wpdb->get_results(
            $wpdb->prepare("SELECT * FROM $t WHERE 1=1" . $inSql . $sec . " ORDER BY id DESC LIMIT %d", array_merge($inP, [$limit]))
        ) ?: [];
    }

    private static function last_log(): ?object {
        global $wpdb;
        return $wpdb->get_row("SELECT * FROM {$wpdb->prefix}d1lm_logs ORDER BY id DESC LIMIT 1");
    }

    // ---------------------------------------------------------------------

    public static function monitor($atts = []): string {
        self::maybe_trigger();
        self::$monitor_rendered = true;
        $o = Plugin::options();

        ob_start();
        echo self::css();
        echo '<div id="d1lm-live">';
        echo self::monitor_inner($o);
        echo '</div>';
        echo self::live_config();
        return ob_get_clean();
    }

    /** Dynamischer Teil (Statleiste, Spaltenwahl, Node-Blöcke, Textliste) – für Erstausgabe und AJAX-Refresh. */
    private static function monitor_inner(array $o): string {
        // Nur konfigurierte Nodes anzeigen; Altdaten nicht mehr gelisteter Nodes bleiben in der DB, werden aber ausgeblendet.
        $configured = Importer::node_list((string)$o['node_id']);
        $owners     = $configured; // leer = keine Nodes konfiguriert -> kein Filter (alles)

        $limit  = (int)($o['retention_packets'] ?? 1000);
        if ($limit <= 0 || $limit > 1500) $limit = 1500;
        if ($limit < 50) $limit = 50;
        $groups = self::grouped_rows($limit, $owners);

        if ($configured) {
            $order = $configured;
        } else {
            $order = array_values(array_filter(array_keys($groups), static function ($k) { return $k !== '?'; }));
            if (!$order) $order = ['?'];
        }

        $count      = self::packet_count(null, $owners);
        $textCount  = self::packet_count('text', $owners);
        $posCount   = self::packet_count('position', $owners);
        $teleCount  = self::packet_count('telemetry', $owners);
        $lastHuman  = self::human_time(self::last_packet_time($owners));
        $log        = self::last_log();

        // Register-Namen für alle vorkommenden Owner laden.
        $allRows = [];
        foreach ($groups as $g) { foreach ($g as $r) $allRows[] = $r; }
        $nodes = self::node_map($allRows);

        ob_start();
        echo '<section class="d1lm-wrap d1lm-card">';
        echo self::stat_bar($count, $textCount, $posCount, $teleCount, $lastHuman, $log);
        echo self::cols_control();
        echo self::types_control();
        if (count($order) > 1) echo self::node_switcher($order, $nodes);
        echo '</section>';

        foreach ($order as $hex) {
            echo self::node_block($hex, $groups[$hex] ?? [], $nodes, count($order) > 1);
        }

        echo '<section class="d1lm-wrap d1lm-card">';
        echo '<div class="d1lm-head"><div><h3 class="d1lm-title">LoRa Nachrichten</h3><p class="d1lm-sub">'
            . esc_html(self::messages_subtitle($o['match_mode'])) . '</p></div></div>';
        echo self::message_table(self::rows(50, 'text', $owners));
        echo '</section>';
        return ob_get_clean();
    }

    /** Newest-N-Pakete (alle Typen, optional auf Owner gefiltert) nach Owner-Node (!hex) gruppiert. */
    private static function grouped_rows(int $limit, array $owners = []): array {
        $groups = [];
        foreach (self::rows($limit, null, $owners) as $r) {
            $k = Importer::canonical((string)($r->node_id ?? '')) ?: ((string)($r->node_id ?? '') ?: '?');
            $groups[$k][] = $r;
        }
        return $groups;
    }

    private static function node_label(string $hex, array $nodes): string {
        $node = $nodes[$hex] ?? null;
        $long  = $node ? (string)($node->long_name  ?? '') : '';
        $short = $node ? (string)($node->short_name ?? '') : '';
        return $long !== '' ? $long : ($short !== '' ? $short : ($hex !== '' ? $hex : '—'));
    }

    private static function node_switcher(array $order, array $nodes): string {
        $out = '<div class="d1lm-nodesel"><span class="d1lm-nodesel-lbl">Node</span>'
             . '<button type="button" data-node-sel="all" class="d1lm-nodebtn d1lm-active">Alle</button>';
        foreach ($order as $hex) {
            $out .= '<button type="button" class="d1lm-nodebtn" data-node-sel="' . esc_attr($hex) . '">'
                 . esc_html(self::node_label($hex, $nodes)) . '</button>';
        }
        $out .= '</div>';
        return $out;
    }

    private static function node_block(string $hex, array $rows, array $nodes, bool $multi): string {
        $label = self::node_label($hex, $nodes);
        $sub   = ($label !== $hex ? esc_html($hex) . ' · ' : '') . count($rows) . ' Pakete';
        $out  = '<section class="d1lm-wrap d1lm-card d1lm-node" data-node="' . esc_attr($hex) . '">';
        $out .= '<div class="d1lm-head"><div><h3 class="d1lm-title">' . esc_html($label) . '</h3>'
             . '<p class="d1lm-sub">' . $sub . '</p></div></div>';
        $out .= self::message_table($rows, $hex);
        $out .= '<div class="d1lm-pager" data-node="' . esc_attr($hex) . '"></div>';
        $out .= '</section>';
        return $out;
    }

    private static function live_config(): string {
        $o     = Plugin::options();
        $ms    = (int)($o['live_seconds'] ?? 0) * 1000;
        $url   = admin_url('admin-ajax.php');
        $nonce = wp_create_nonce('d1lm_refresh');
        return '<script>window.d1lmLive={url:' . wp_json_encode($url)
             . ',action:"d1lm_refresh",nonce:' . wp_json_encode($nonce)
             . ',interval:' . $ms . '};</script>';
    }

    /** Leichter Lese-Endpoint: liefert den dynamischen Teil als HTML (kein MQTT-Socket). */
    public static function ajax_refresh(): void {
        // Öffentlich und nur lesend – kein Nonce (0.10.2): in einer zwischengespeicherten Seite war er nach
        // 12–24 h abgelaufen, die Aktualisierung schlug dann still fehl.
        nocache_headers();
        $o = Plugin::options();
        echo self::monitor_inner($o); // phpcs:ignore WordPress.Security.EscapeOutput
        wp_die();
    }

    public static function messages($atts = []): string {
        if (self::$monitor_rendered) return '';
        self::maybe_trigger();
        $o = Plugin::options();
        ob_start();
        echo self::css();
        echo '<section class="d1lm-wrap d1lm-card">';
        echo '<div class="d1lm-head"><div><h3 class="d1lm-title">LoRa Nachrichten</h3><p class="d1lm-sub">'
            . esc_html(self::messages_subtitle($o['match_mode'])) . '</p></div></div>';
        echo self::message_table(self::rows(50, 'text'));
        echo '</section>';
        return ob_get_clean();
    }

    public static function stats($atts = []): string {
        if (self::$monitor_rendered) return '';
        self::maybe_trigger();
        $count = self::packet_count();
        $log   = self::last_log();
        ob_start();
        echo self::css();
        echo '<div class="d1lm-wrap d1lm-grid">';
        echo self::kpi('Pakete', (string)$count);
        echo self::kpi('Letzter Empfang', self::human_time(self::last_packet_time()));
        echo self::kpi('MQTT', $log ? self::short_log($log->message) : 'noch kein Abruf');
        echo '</div>';
        return ob_get_clean();
    }

    public static function node($atts = []): string {
        if (self::$monitor_rendered) return '';
        $o = Plugin::options();
        return self::css() . '<div class="d1lm-wrap d1lm-card"><b>Node</b> <span class="d1lm-code">'
            . esc_html($o['node_id']) . '</span></div>';
    }

    private static function messages_subtitle(string $matchMode): string {
        if ($matchMode === 'self') {
            return 'Textnachrichten, die der konfigurierte Node selbst gesendet hat.';
        }
        if ($matchMode === 'gateway_only') {
            return 'Textnachrichten, die der konfigurierte Node als Gateway weitergeleitet hat.';
        }
        return 'Textnachrichten, die der konfigurierte Node gesendet oder als Gateway weitergeleitet hat.';
    }

    private static function kpi(string $label, string $value): string {
        return '<div class="d1lm-kpi"><b>' . esc_html($label) . '</b><span>'
            . esc_html($value !== '' ? $value : '—') . '</span></div>';
    }

    private static function stat_bar(int $count, int $text, int $pos, int $tele, string $lastHuman, ?object $log): string {
        $chip = static function (string $label, string $value): string {
            return '<span class="d1lm-stat"><b>' . esc_html($label) . '</b><span class="d1lm-stat-v">'
                 . esc_html($value) . '</span></span>';
        };
        $out  = '<div class="d1lm-statbar">';
        $out .= $chip('Pakete', (string)$count);
        $out .= $chip('Text', (string)$text);
        $out .= $chip('Position', (string)$pos);
        $out .= $chip('Telemetrie', (string)$tele);
        $out .= $chip('Letztes Paket', $lastHuman);
        $out .= '</div>';
        $msg = $log ? preg_replace('/\s+/', ' ', (string)$log->message) : 'noch kein Abruf';
        $out .= '<p class="d1lm-mqtt">' . esc_html($msg) . '</p>';
        $out .= '<p class="d1lm-live"><span class="d1lm-livedot"></span><span class="d1lm-livetxt">Auto-Aktualisierung …</span></p>';
        return $out;
    }

    private static function columns(): array {
        return [
            'zeit'   => 'Zeit',
            'typ'    => 'Typ',
            'text'   => 'Text / Inhalt',
            'von'    => 'Von',
            'quelle' => 'Quelle',
            'rssi'   => 'RSSI',
            'snr'    => 'SNR',
        ];
    }

    private static function types(): array {
        return [
            'text'         => 'Text',
            'position'     => 'Position',
            'telemetry'    => 'Telemetrie',
            'nodeinfo'     => 'Nodeinfo',
            'neighborinfo' => 'Neighborinfo',
            'json'         => 'JSON',
        ];
    }

    /** Typ-Filter (Pills) – JS blendet client-seitig aus, Auswahl in localStorage. */
    private static function types_control(): string {
        $out  = '<div class="d1lm-cols d1lm-types"><p class="d1lm-cols-title">Typen</p><div class="d1lm-cols-pills">';
        foreach (self::types() as $key => $label) {
            $out .= '<label class="d1lm-cb d1lm-tb"><input type="checkbox" data-type="' . esc_attr($key) . '" checked> '
                 . esc_html($label) . '</label>';
        }
        $out .= '</div><div class="d1lm-cols-actions">'
             . '<button type="button" data-types="all">Alle</button>'
             . '<button type="button" data-types="none">Keine</button>'
             . '</div></div>';
        return $out;
    }

    /** Spalten-Auswahl im Satelliten-Stil (Pill-Checkboxen + Aktionen). JS steuert Anzeige + localStorage. */
    private static function cols_control(): string {
        $out  = '<div class="d1lm-cols"><p class="d1lm-cols-title">Spalten</p><div class="d1lm-cols-pills">';
        foreach (self::columns() as $key => $label) {
            $out .= '<label class="d1lm-cb"><input type="checkbox" data-col="' . esc_attr($key) . '" checked> '
                 . esc_html($label) . '</label>';
        }
        $out .= '</div><div class="d1lm-cols-actions">'
             . '<button type="button" data-cols="all">Alle</button>'
             . '<button type="button" data-cols="min">Minimal</button>'
             . '</div></div>';
        return $out;
    }

    private static function message_table(array $rows, ?string $node = null): string {
        $nodes = self::node_map($rows);
        $cols  = self::columns();
        $extra = ['zeit' => 'd1lm-c-time', 'text' => 'd1lm-c-text', 'von' => 'd1lm-c-von'];
        $nodeAttr = $node !== null ? ' data-node="' . esc_attr($node) . '"' : '';

        ob_start();
        echo '<div class="d1lm-table-wrap"><table class="d1lm-table" data-hide=""' . $nodeAttr . '><thead><tr>';
        foreach ($cols as $key => $label) {
            echo '<th class="d1lm-col-' . $key . '">' . esc_html($label) . '</th>';
        }
        echo '</tr></thead><tbody>';
        if (!$rows) {
            echo '<tr class="d1lm-emptyrow"><td colspan="' . count($cols) . '" class="d1lm-empty">Noch keine Pakete gespeichert.</td></tr>';
        } else {
            foreach ($rows as $r) {
                echo '<tr data-type="' . esc_attr((string)($r->packet_type ?? '')) . '">';
                foreach ($cols as $key => $label) {
                    $cls = 'd1lm-col-' . $key . (isset($extra[$key]) ? ' ' . $extra[$key] : '');
                    echo '<td class="' . $cls . '">' . self::cell($key, $r, $nodes) . '</td>';
                }
                echo '</tr>';
            }
        }
        echo '</tbody></table></div>';
        return ob_get_clean();
    }

    private static function cell(string $key, object $r, array $nodes): string {
        switch ($key) {
            case 'zeit':
                [$label, $pop] = self::human_datetime((string)$r->received_at);
                return self::popover(esc_html($label), $pop, 'd1lm-info');
            case 'typ':
                return '<span class="d1lm-type">' . esc_html($r->packet_type ?: '—') . '</span>';
            case 'text':
                return self::display_content($r);
            case 'von':
                return self::from_cell($r, $nodes);
            case 'quelle':
                return self::source_badge($r, $nodes);
            case 'rssi':
                return esc_html($r->rssi !== null ? (string)$r->rssi : '—');
            case 'snr':
                return esc_html($r->snr !== null ? (string)$r->snr : '—');
        }
        return '';
    }

    /** from_id UND gateway_id der Zeilen -> kanonisches !hex -> Register-Datensatz. */
    private static function node_map(array $rows): array {
        $hexes = [];
        foreach ($rows as $r) {
            foreach ([$r->from_id ?? null, $r->gateway_id ?? null] as $id) {
                if ($id) { $h = Importer::canonical((string)$id); if ($h) $hexes[$h] = true; }
            }
        }
        if (!$hexes) return [];
        global $wpdb;
        $keys = array_keys($hexes);
        $place = implode(',', array_fill(0, count($keys), '%s'));
        $sql = $wpdb->prepare("SELECT * FROM {$wpdb->prefix}d1lm_nodes WHERE node_id IN ($place)", $keys);
        $map = [];
        foreach ($wpdb->get_results($sql) ?: [] as $n) {
            $map[$n->node_id] = $n;
        }
        return $map;
    }

    private static function from_cell(object $row, array $nodes): string {
        $raw = (string)($row->from_id ?? '');
        if ($raw === '') return '<span class="d1lm-muted">—</span>';
        [$label, $pop] = self::resolve_node($raw, $nodes);
        return self::popover(esc_html($label), $pop, 'd1lm-from');
    }

    /** Liefert [Anzeige-Label, Popover-HTML] für eine Node-ID. Label: Lang → Kurz → !hex → dezimal. */
    private static function resolve_node(string $rawId, array $nodes): array {
        $hex  = Importer::canonical($rawId) ?: $rawId;
        $dec  = (strlen($hex) > 1 && $hex[0] === '!') ? (string) hexdec(substr($hex, 1)) : '';
        $node = $nodes[$hex] ?? null;
        $long  = $node ? (string)($node->long_name  ?? '') : '';
        $short = $node ? (string)($node->short_name ?? '') : '';

        $label = $long !== '' ? $long : ($short !== '' ? $short : ($hex !== '' ? $hex : $dec));

        $lines = [];
        if ($long !== '')  $lines[] = ['Name', $long];
        if ($short !== '') $lines[] = ['Kurz', $short];
        $lines[] = ['ID', $hex];
        if ($dec !== '') $lines[] = ['Dezimal', $dec];
        if ($node && ($node->hardware ?? null) !== null && $node->hardware !== '') $lines[] = ['Hardware', Importer::hardware_label($node->hardware)];
        if ($node && ($node->role ?? null) !== null && $node->role !== '')         $lines[] = ['Rolle', Importer::role_label($node->role)];
        if ($node && ($node->last_seen ?? null))  $lines[] = ['Zuletzt', self::abs_time((string)$node->last_seen)];

        $pop = '';
        foreach ($lines as [$k, $v]) {
            $pop .= '<div class="d1lm-pop-row"><span class="d1lm-pop-k">' . esc_html($k)
                 . '</span><span class="d1lm-pop-v d1lm-code">' . esc_html((string)$v) . '</span></div>';
        }
        return [$label, $pop];
    }

    /** Generischer Hover-/Tap-Popover: sichtbares Label + Detail-Div. */
    private static function popover(string $labelHtml, string $popInnerHtml, string $extraClass = ''): string {
        return '<span class="d1lm-ph ' . esc_attr($extraClass) . '" tabindex="0">'
             . '<span class="d1lm-ph-label">' . $labelHtml . '</span>'
             . '<span class="d1lm-pop" role="tooltip">' . $popInnerHtml . '</span>'
             . '</span>';
    }

    private static function source_badge(object $row, array $nodes): string {
        $role = (string)($row->match_role ?? '');
        if ($role === 'self') {
            return '<span class="d1lm-src d1lm-src-self">gesendet</span>';
        }
        if ($role === 'gateway') {
            $gw = (string)($row->gateway_id ?? '');
            if ($gw === '') return '<span class="d1lm-src d1lm-src-gw">via Node</span>';
            [$label, $pop] = self::resolve_node($gw, $nodes);
            return self::popover(
                '<span class="d1lm-src d1lm-src-gw">via ' . esc_html($label) . '</span>',
                $pop,
                'd1lm-info'
            );
        }
        return '<span class="d1lm-muted">—</span>';
    }

    private static function display_content(object $row): string {
        $text = self::display_text((string)($row->text_content ?? ''));
        $type = (string)($row->packet_type ?? '');

        if ($type === 'position') {
            $coords = self::extract_position($row, $text);
            if ($coords) {
                $label = $text !== '' ? $text : sprintf('Lat %.6f · Lon %.6f', $coords['lat'], $coords['lon']);
                $url = sprintf(
                    'https://www.openstreetmap.org/?mlat=%1$.6f&mlon=%2$.6f#map=16/%1$.6f/%2$.6f',
                    $coords['lat'], $coords['lon']
                );
                return '<a href="' . esc_url($url) . '" target="_blank" rel="noopener noreferrer">' . esc_html($label) . '</a>';
            }
        }

        if ($type === 'neighborinfo') {
            $label = $text !== '' ? $text : 'Nachbarschaftsdaten';
            $pretty = self::pretty_json((string)($row->raw_json ?: $row->raw_payload ?? ''));
            if ($pretty !== '') {
                return self::popover(esc_html($label), '<div class="d1lm-json">' . esc_html($pretty) . '</div>', 'd1lm-info');
            }
            return esc_html($label);
        }

        return esc_html($text !== '' ? $text : '—');
    }

    private static function pretty_json(string $raw): string {
        $d = json_decode($raw, true);
        if (!is_array($d)) return '';
        return (string) wp_json_encode($d, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    }

    private static function extract_position(object $row, string $text): ?array {
        $json = null;
        if (!empty($row->raw_json))    $json = json_decode((string)$row->raw_json, true);
        if (!$json && !empty($row->raw_payload)) $json = json_decode((string)$row->raw_payload, true);

        if (is_array($json)) {
            $payload = $json['payload'] ?? $json;
            if (is_array($payload)) {
                $lat = $payload['latitude'] ?? null;
                $lon = $payload['longitude'] ?? null;
                if ($lat === null && isset($payload['latitude_i']))  $lat = ((float)$payload['latitude_i']) / 10000000;
                if ($lon === null && isset($payload['longitude_i'])) $lon = ((float)$payload['longitude_i']) / 10000000;
                if (is_numeric($lat) && is_numeric($lon)) {
                    return ['lat' => (float)$lat, 'lon' => (float)$lon];
                }
            }
        }
        if (preg_match('/Lat\s+(-?\d+(?:\.\d+)?)\s*[·,]\s*Lon\s+(-?\d+(?:\.\d+)?)/i', $text, $m)) {
            return ['lat' => (float)$m[1], 'lon' => (float)$m[2]];
        }
        return null;
    }

    private static function display_text(string $text): string {
        $trim = trim($text);
        if ($trim !== '' && ($trim[0] === '{' || $trim[0] === '[')) {
            $json = json_decode($trim, true);
            if (is_array($json)) {
                if (array_key_exists('text', $json) && is_scalar($json['text'])) return (string)$json['text'];
                if (isset($json['payload']['text']) && is_scalar($json['payload']['text'])) return (string)$json['payload']['text'];
            }
        }
        return $text;
    }

    /** Baut " AND node_id IN (%s,...)" + Parameter aus einer Owner-Liste (leer = kein Filter). */
    private static function in_clause(array $owners): array {
        if (!$owners) return ['', []];
        $ph = implode(',', array_fill(0, count($owners), '%s'));
        return [" AND node_id IN ($ph)", array_values($owners)];
    }

    private static function packet_count(?string $type = null, array $owners = []): int {
        global $wpdb;
        [$inSql, $inP] = self::in_clause($owners);
        $t = $wpdb->prefix . 'd1lm_packets';
        $sec = Plugin::secret_sql();                                // 0.10.3: auch nicht mitzählen
        if ($type !== null) {
            return (int)$wpdb->get_var($wpdb->prepare("SELECT COUNT(*) FROM $t WHERE packet_type = %s" . $inSql . $sec, array_merge([$type], $inP)));
        }
        if ($inSql !== '') {
            return (int)$wpdb->get_var($wpdb->prepare("SELECT COUNT(*) FROM $t WHERE 1=1" . $inSql . $sec, $inP));
        }
        return (int)$wpdb->get_var("SELECT COUNT(*) FROM $t WHERE 1=1" . $sec);
    }

    private static function last_packet_time(array $owners = []): ?string {
        global $wpdb;
        [$inSql, $inP] = self::in_clause($owners);
        $t = $wpdb->prefix . 'd1lm_packets';
        $sec = Plugin::secret_sql();
        if ($inSql !== '') {
            return $wpdb->get_var($wpdb->prepare("SELECT MAX(received_at) FROM $t WHERE 1=1" . $inSql . $sec, $inP)) ?: null;
        }
        return $wpdb->get_var("SELECT MAX(received_at) FROM $t WHERE 1=1" . $sec) ?: null;
    }

    /** Stored = UTC -> Vergleich gegen UTC-now. */
    private static function human_time(?string $utcMysql): string {
        if (!$utcMysql) return 'nie';
        $ts = strtotime($utcMysql . ' UTC');
        if (!$ts) return $utcMysql;
        $diff = max(0, time() - $ts);
        if ($diff < 60)    return 'gerade eben';
        if ($diff < 3600)  return 'vor ' . floor($diff / 60) . ' min';
        if ($diff < 86400) return 'vor ' . floor($diff / 3600) . ' h';
        return self::abs_time($utcMysql);
    }

    /** Stored = UTC -> Ausgabe in Seiten-Zeitzone. */
    private static function abs_time(string $utcMysql): string {
        $ts = strtotime($utcMysql . ' UTC');
        if (!$ts) return $utcMysql;
        return wp_date('Y-m-d H:i:s', $ts);
    }

    /** "13:35 Uhr So. 28. Juni" + Popover mit voller Zeit, Jahr und Kalenderwoche. */
    private static function human_datetime(string $utcMysql): array {
        $ts = strtotime($utcMysql . ' UTC');
        if (!$ts) return [$utcMysql, ''];
        try {
            $dt = (new \DateTimeImmutable('@' . $ts))->setTimezone(wp_timezone());
        } catch (\Exception $e) {
            return [$utcMysql, ''];
        }
        $wd = ['So.', 'Mo.', 'Di.', 'Mi.', 'Do.', 'Fr.', 'Sa.'];          // 0=Sonntag
        $mo = ['', 'Januar', 'Februar', 'März', 'April', 'Mai', 'Juni',
               'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'];

        $label = $dt->format('H:i') . ' Uhr ' . $wd[(int)$dt->format('w')]
               . ' ' . $dt->format('j') . '. ' . $mo[(int)$dt->format('n')];

        $rows = [
            ['Uhrzeit', $dt->format('H:i:s')],
            ['Datum',   $dt->format('d.m.Y')],
            ['KW',      $dt->format('W')],
        ];
        $pop = '';
        foreach ($rows as [$k, $v]) {
            $pop .= '<div class="d1lm-pop-row"><span class="d1lm-pop-k">' . esc_html($k)
                 . '</span><span class="d1lm-pop-v d1lm-code">' . esc_html($v) . '</span></div>';
        }
        return [$label, $pop];
    }

    private static function short_log(string $message): string {
        $message = preg_replace('/\s+/', ' ', $message);
        $message = str_replace(' für Node gespeichert,', ' gespeichert,', $message);
        return mb_strlen($message) > 76 ? mb_substr($message, 0, 73) . '…' : $message;
    }
}
