# DO1GMT LoRa Monitor

## 0.10.3
- Geheime Befehle des Hesperos-Antwortbots (`!mesh`, `!sys`, `!reboot` …) erscheinen nicht mehr auf der Seite. Sie wirken nur als Direktnachricht; in einem öffentlichen Kanal getippt, kamen sie als Textpaket an. Solche Pakete werden nicht mehr gespeichert (auch mit Absender davor, z. B. „DO1GMT: !mesh“), bereits gespeicherte zeigen Paketliste, Live-Aktualisierung und Statistikleiste nicht mehr an und zählen sie nicht mit. Gelöscht wird dabei nichts. Normale Befehle wie `!ping` bleiben sichtbar. Die Diagnose im Backend zeigt weiterhin alles.
- Das Plugin liegt jetzt im Repository von Hesperos DX (`share/wordpress/do1gmt-lora-monitor`) und läuft im Selbsttest mit.

## 0.10.2
- Fix: Nach dem Neuladen standen bei allen Nodes „0 Pakete“ ohne Namen, obwohl Daten gespeichert waren. Ein Seiten-Cache hat eine alte Fassung der Seite ausgeliefert. Angemeldete Benutzer bekommen meist keine Cache-Fassung, deshalb fiel es nur manchmal auf.
  - Seiten mit einem LoRa-Shortcode werden jetzt nicht mehr zwischengespeichert. Das wirkt bei WP Super Cache, W3 Total Cache, WP Rocket und LiteSpeed (DONOTCACHEPAGE, nocache-Kopfzeilen).
  - Zusätzlich holt die Seite gleich nach dem Laden einmal frische Daten.
- Die Live-Aktualisierung braucht keinen Nonce mehr. Sie ist öffentlich und nur lesend. In einer zwischengespeicherten Seite lief der Nonce nach 12–24 Stunden ab, und die Aktualisierung schlug danach still fehl.

## 0.10.1
- Fix: Lieferung von Hesperos DX wurde mit HTTP 403 abgewiesen, wenn der Benutzer die Rolle „SSTV-Melder“ der Hesperos-DX-SSTV-Galerie hat. Diese Rolle darf absichtlich keine Beiträge veröffentlichen, die Annahme verlangte aber genau das. Jetzt reicht die Fähigkeit „hsp_sstv_send“ dieser Rolle. Erlaubt sind also: „d1lm_ingest“, „hsp_sstv_send“ oder „publish_posts“.

## 0.10.0
- Neu: direkte Lieferung von Hesperos DX ohne MQTT-Server. REST-Endpunkte `GET /wp-json/do1gmt-lora/v1/ping` und `POST /wp-json/do1gmt-lora/v1/ingest` (Anmeldung per Anwendungspasswort, Recht „publish_posts“, „hsp_sstv_send“ (ab 0.10.1) oder „d1lm_ingest“; höchstens 200 Pakete je Lieferung, je Paket 8 KB).
- Hesperos DX schickt die Pakete seiner MeshCore-Geräte (Companion, Room-Server, Repeater) im JSON-Format der Meshtastic-MQTT-Bridge. Sie laufen durch denselben Importer wie der MQTT-Abruf, also gelten Node-Filter, Match-Modus, Node-Register, Debugger und Aufbewahrung unverändert. Die MeshCore-IDs (12 Zeichen) als Node-IDs eintragen.
- Nachgereichte Pakete behalten ihre echte Empfangszeit (höchstens 2 Tage alt).
- Diagnose im Backend: Zeile „Hesperos DX (direkt)“ mit der letzten Lieferung.
- Intern: die Auswertschleife steckt jetzt in `Importer::process()` und wird von MQTT-Abruf und REST gemeinsam genutzt.

## 0.9.3
- Frontend zeigt jetzt ausschließlich die im Filter konfigurierten Nodes. Nodes, die nicht (mehr) im Node-Filter stehen, werden ausgeblendet – auch wenn noch Altdaten von ihnen in der Datenbank liegen (die Daten bleiben erhalten). Damit lässt sich eine Node „deaktivieren", indem man sie aus dem Node-Filter nimmt.
- Statleiste (Pakete/Text/Position/Telemetrie/Letztes) und die Textliste rechnen/zeigen ebenfalls nur noch die konfigurierten Nodes.

## 0.9.2
- Neue Import-Option „JSON-/unbekannte Pakete nicht speichern": überspringt beim Import die Pakettypen json und raw, sodass die Aufbewahrung den typisierten Paketen (Text, Position, Telemetrie, …) vorbehalten bleibt. Standard: aus (Verhalten unverändert).

## 0.9.1
- Mehrere Topics abonnierbar: Topic-Feld nimmt jetzt mehrere Topics (ein Topic pro Zeile). So lassen sich mehrere Gateway-Nodes je mit eigenem engen Topic (…/+/!nodeid) erfassen, ohne den ganzen Firehose zu ziehen.
- Typ-Filter im Frontend: Pakettypen (Text, Position, Telemetrie, Nodeinfo, Neighborinfo, JSON) einzeln ein-/ausblendbar (z. B. JSON ausblenden). Auswahl wird pro Gerät gespeichert; greift in allen Node-Blöcken und in der Pagination.
- Core-Config behält zusätzlich das Primär-Topic (Kompatibilität) und speichert die volle Topic-Liste unter lora.mqtt_topics.

## 0.9.0
- Mehrere Nodes überwachbar: Node-ID-Feld nimmt jetzt mehrere IDs (je Zeile oder kommagetrennt, Hex oder Dezimal). Das Matching prüft gegen alle.
- Frontend: Node-Umschalter (Standard „Alle"); jede Node erscheint in einem eigenen, optisch getrennten Block mit Name/ID und Paketzähler.
- Pagination je Block: 50 Nachrichten pro Seite mit Seitenumschaltung (‹ 1 2 3 … ›). Auswahl/Spalten bleiben erhalten; die Live-Aktualisierung pausiert, solange man auf einer höheren Seite blättert.
- Pakete werden der auslösenden eigenen Node zugeordnet (Owner) und danach gruppiert. Core-Config behält zusätzlich die Primär-Node (Kompatibilität) und speichert die volle Liste unter lora.node_ids.

## 0.8.9
- Live-Indikator unter der Statleiste: zeigt „Auto-Aktualisierung alle N s" bzw. „zuletzt aktualisiert HH:MM:SS" (oder „… fehlgeschlagen", falls der AJAX-Aufruf z. B. durch Cache/Security blockiert wird) – damit sichtbar ist, dass der Hintergrund-Refresh läuft.
- Intervall der Live-Aktualisierung einstellbar (neues Feld „Live-Aktualisierung Sekunden", 0 = aus). Die AJAX-Aktualisierung selbst gibt es seit 0.8.6.

## 0.8.8
- Neuer Match-Modus „Nur Gateway": speichert ausschließlich Pakete, die der Node als Gateway weitergeleitet hat (Absender = Node wird ignoriert). Ideal für eine reine Empfangs-/Gateway-Node.

## 0.8.7
- Zeit-Popover: doppelte Jahresangabe entfernt (Datum enthält das Jahr bereits); zeigt jetzt Uhrzeit, Datum, KW.

## 0.8.6
- Info-Popover wird nicht mehr vom Footer/Seitenrand verdeckt: Positionierung jetzt per fixed-Koordinaten (entkommt overflow:hidden des Seiten-Templates), klappt bei Platzmangel nach oben und bleibt horizontal im Bild – auch mobil.
- Hintergrund-Aktualisierung per AJAX: die Listen laden sich alle 30 s selbst nach, ohne Seiten-Reload. Wird pausiert, solange ein Popover offen ist; Spaltenauswahl bleibt erhalten. Reiner Lesezugriff (der MQTT-Abruf bleibt im Cron).

## 0.8.5
- Info-Popover (Node-Details) verbreitert; Bezeichnungen wie „Hardware"/„Zuletzt" und lange Werte (z. B. „TLora V2.1-1.6 (3)") brechen nicht mehr mitten im Wort.
- Obere Statleiste etwas markanter (größere Werte, sanfter Cremeton, feiner Schatten); „Letztes Paket" ausgeschrieben.
- MQTT-Statuszeile wird voll ausgeschrieben (nicht mehr abgeschnitten), nutzt die volle Breite.

## 0.8.4
- Zeit-Spalte menschenlesbar: „13:35 Uhr So. 28. Juni"; Popover zeigt volle Uhrzeit mit Sekunden, Datum, Jahr und Kalenderwoche.
- Oberer Bereich neu im Satelliten-Stil: kompakte Statleiste (Pills) statt großer Kacheln + Spalten-Auswahl.
- Spalten frei wählbar (Pill-Checkboxen + „Alle"/„Minimal"). Auswahl wird pro Gerät gespeichert (localStorage); am Handy ist standardmäßig die Minimalansicht (Zeit, Text, Von) aktiv.
- Hardware-Nummer wird im Info-Popover als Modellname aufgeschlüsselt (Meshtastic HardwareModel-Enum, z. B. „T-Deck (50)", „Heltec V3 (43)").

## 0.8.3
- Spalte „Quelle": Gateway wird mit Namen angezeigt (Lang → Kurz → !hex), technische Details im Popover – analog zur Spalte „Von".
- Popover-Positionierung gegen Ränder abgesichert: klappt automatisch nach oben (statt unter den Footer) bzw. nach links, mobiltauglich (Breite auf 86vw begrenzt). Kleines, eigenständiges JS per Event-Delegation.

## 0.8.2
- Spalte „Von": Anzeige-Priorität Langname → Kurzname → !hex → dezimal; längere Namen brechen sauber um (Spaltenbreite begrenzt).
- neighborinfo zeigt nur noch eine kurze Info („Nachbarschaftsdaten · N Nachbarn"); die Roh-JSON erscheint im Popover beim Mouseover.
- Rollen-ID wird als Klartext angezeigt (z. B. „Client (0)", „Router (2)") – in der „Von"-Detailansicht und in Nodeinfo-Zeilen.
- Popover ohne Hover-Lücke (kein Wegspringen mehr).

## 0.8.1
- neighborinfo-Pakete werden lesbar zusammengefasst (Nachbarzahl + IDs/SNR) statt als roher JSON-Dump.
- Tabellen-Layout robust: lange Inhalte brechen um und werden begrenzt, Zeitstempel bleibt einzeilig – kein Ausbrechen der Tabelle mehr.

## 0.8.0
- Node-Register: Lang-/Kurzname, Hardware, Rolle und „zuletzt gesehen" werden aus eingehenden Nodeinfo-Paketen mitgeschrieben (neue Tabelle d1lm_nodes, auf 5000 Einträge begrenzt).
- Spalte „Von" zeigt jetzt den Node-Namen (Fallback !hex). Die technischen Daten (ID hex+dezimal, Hardware, Rolle, zuletzt gesehen) erscheinen in einem Popover per Hover/Tap.
- Öffentlicher Helfer Importer::canonical() für einheitliche !hex-Normalisierung (auch alter, dezimal gespeicherter IDs).

## 0.7.4
- Cron-Bug behoben: Das Intervall `d1lm_interval` wurde wegen Reihenfolge (Scheduling vor Filter-Registrierung) nicht erkannt, dadurch wurde kein wiederkehrender Job angelegt („kein Job geplant"). Der `cron_schedules`-Filter wird jetzt top-level registriert; Job wird bei Aktivierung und Upgrade zuverlässig geplant.

## 0.7.3
- Frontend-Breite an das Theme angeglichen: Plugin-Sektionen laufen nicht mehr full-bleed, sondern nutzen die Theme-Inhaltsbreite (min(var(--max,1180px), 100% - 48px)) und sind zentriert wie die übrigen Seiten.

## 0.7.2
- Frontend-Optik an das Theme angeglichen: Karten, KPIs, Tabellen und Badges nutzen jetzt die Theme-Variablen (--panel/--line/--green/--ink/--muted/--radius/--shadow) wie das Mesh-Map-Plugin. Identische Karten-Optik wie die Mesh-Seite, inkl. Farbschema-Wechsel.

## 0.7.1
- Telemetrie-Auswertung erweitert: device- und environment-Metrics (Temp, Feuchte, Druck, Gas/IAQ, Lux, Strom, Wind, Uptime …) mit Einheiten; unbekannte Messwerte werden generisch angehängt, statt verworfen.
- Telemetrie-Pakete werden auch dann als solche erkannt, wenn nur Umweltsensorwerte ohne `type` vorliegen.

## 0.7.0
- Abruf in WP-Cron verlagert (konfigurierbares Intervall); Frontend rendert nur noch aus der DB und blockiert nicht mehr auf dem MQTT-Socket.
- Import-Lock gegen parallele Abrufe (Cron/Admin/Frontend).
- Node-Matching neu: exakter Vergleich des numerischen Node-Werts statt Substring-Suche; keine Falsch-Positive mehr durch Teilstrings.
- Verlustfreie Speicherung: echter Absender (`from_id`), Empfänger (`to_id`) und Gateway (`gateway_id`) plus `match_role`. Neue Match-Modi `gateway`/`self`.
- Frontend-Überschriften beschreiben den tatsächlichen Inhalt; neue Spalte „Quelle" (gesendet/via Node).
- Zeitstempel konsistent in UTC gespeichert, Anzeige in Seiten-Zeitzone (Zeitzonen-Bug behoben).
- Tabellen-Retention: Pakete (konfigurierbar) und Logs (500) werden begrenzt.
- Passwort wird nicht mehr ins HTML-Formular geschrieben; leeres Feld lässt es unverändert.
- `uninstall.php`: optionales Entfernen von Tabellen/Optionen, Cron wird immer abgemeldet.

## 0.6.5
- Positionspakete im Frontend verlinken auf OpenStreetMap.
- Monitor-Shortcode rendert keinen eigenen Seiten-/Hero-Header.

## 0.6.4
- Frontend bereinigt: keine doppelten Status-/Node-Blöcke beim Monitor-Shortcode.
- Kompakterer Header; Textparser zeigt `payload.text` als Klartext.
- LoRa-Nachrichten zeigen nur Textpakete; Position/Telemetrie/Nodeinfo mit Kurztexten.

## 0.6.1
- MQTT-Debugger und Node-Match-Analyse.
