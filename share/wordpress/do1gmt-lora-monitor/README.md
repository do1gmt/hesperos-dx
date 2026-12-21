# DO1GMT LoRa Monitor

Version 0.10.1

MQTT-Importer für den DO1GMT LoRa/Meshtastic-Node mit Frontend-Anzeige (Shortcodes).

## Funktion
- Abruf der Meshtastic-MQTT-JSON-Pakete im Hintergrund über **WP-Cron** (konfigurierbares Intervall). Das Frontend rendert nur aus der Datenbank und blockiert nie auf einem Socket.
- Präzises Node-Matching über den numerischen Node-Wert (kein Substring-Raten).
- Zwei Match-Modi: `gateway` (Node ist Absender oder Gateway) und `self` (nur eigene Sendungen).
- Verlustfreie Speicherung von echtem Absender (`from`), Empfänger (`to`) und Gateway.
- Positionspakete verlinken auf OpenStreetMap.
- Node-Namen (aus Nodeinfo) in der Spalte "Von"; technische Details im Popover.
- Zuschaltbarer MQTT-Debugger mit Match-Analyse.
- Automatische Begrenzung der Tabellen (Pakete-Retention, Logs, Debug).

## Hesperos DX (ohne MQTT)
Ab 0.10.0 kann Hesperos DX die Pakete seiner MeshCore-Geräte direkt schicken (REST, `POST /wp-json/do1gmt-lora/v1/ingest`). In Hesperos DX: Gehört → MeshCore → „An die Webseite senden“. Der Zugang ist derselbe wie beim SSTV-Export (WordPress-Benutzer + Anwendungspasswort). Hier im Plugin die IDs der MeshCore-Geräte als Node-IDs eintragen (die ID zeigt Hesperos DX in der MeshCore-Statuszeile), Match-Modus „gateway“. Der MQTT-Abruf kann daneben weiterlaufen.

## Shortcodes
- `[do1gmt_lora_monitor]` – KPIs + letzte Pakete + Textnachrichten
- `[do1gmt_lora_messages]` – nur Textnachrichten
- `[do1gmt_lora_stats]` – nur KPIs
- `[do1gmt_lora_node]` – konfigurierte Node-ID

## Betriebshinweise
- Ist `DISABLE_WP_CRON` gesetzt, muss ein System-Cron `wp-cron.php` aufrufen, sonst läuft kein Hintergrund-Abruf. Status steht unter Einstellungen → DO1GMT LoRa Monitor → Diagnose.
- Zeiten werden in UTC gespeichert und im Frontend in der Seiten-Zeitzone angezeigt.
- Das Passwort wird nie im HTML-Formular ausgegeben; Feld leer lassen heißt „unverändert".
