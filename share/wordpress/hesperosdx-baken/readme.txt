=== Hesperos DX Baken ===
Requires at least: 5.6
Requires PHP: 7.4
Stable tag: 1.1.0
License: GPL-3.0-or-later

Empfängt die Bakenmessungen von Hesperos DX und zeigt sie als Monatsmatrix.

== Einrichten ==
1. Plugins → Installieren → Plugin hochladen → hesperosdx-baken.zip → aktivieren.
   (Herunterladen in Hesperos DX: Einstellungen → SSTV-Export → „Baken auf die Webseite“ → Plugin herunterladen.)
2. Zugang: derselbe Benutzer wie für die SSTV-Galerie (Rolle SSTV-Melder darf auch Baken schicken) – oder ein eigener
   Benutzer mit der Rolle „Baken-Melder“ und einem Anwendungspasswort (Benutzer → Profil → Anwendungspasswörter).
3. In Hesperos DX: Einstellungen → SSTV-Export: Adresse, Benutzer, Anwendungspasswort, Haken „Baken auf die Webseite“.
   Nach jeder Bakenrunde schickt der Pi den laufenden Monat (beim Monatswechsel auch den letzten). Sofort: Seite
   Baken → „↑ Monat auf die Webseite“.
4. Eine Seite anlegen mit dem Kurzcode [hesperos_baken].

== Anzeige ==
* Matrix der NCDXF/IARU-Baken × Bänder und Tabelle der weiteren Baken (Bakenpool): Mittel der Tagesmittel in dB über
  dem Rauschen, darunter wie oft gehört, Farbe nach Stärke. Monat wählen, „↓ Monat als CSV“.
* Eine Bake antippen: je Band Mittel, bestes, wie oft gehört, zuletzt gehört, Stundenprofil (UTC), Tagesmittel.
  Nochmal antippen oder „▲ zuklappen“ klappt zu.
* Kurzcode-Angaben: baken="alle|ncdxf|pool", monat="2026-12", station="DO1GMT" (mehrere Pis: je Pi ein Stationsname).
* Sprache: Deutsch auf deutschen Seiten, sonst Englisch.

== Anpassen ==
* Einstellungen → Baken: Tabellen, Stundenprofil und Tagesmittel, Plugin-CSS aus, eigenes CSS.
* Aussehen: Farben, Kästen und Breite kommen vom Theme, wenn es die üblichen Variablen setzt (--accent bzw. --green,
  --ink, --muted, --panel, --line, --radius, --shadow, --max). Eigene Werte: .hsp-bcn { --hsp-bcn-accent, --hsp-bcn-max,
  --hsp-bcn-col (Breite der Band-Spalten), --hsp-bcn-1 … --hsp-bcn-4 (Stärke), --hsp-bcn-card, --hsp-bcn-line,
  --hsp-bcn-radius, --hsp-bcn-shadow, --hsp-bcn-bar }
* Vorlage: templates/baken.php ins Theme kopieren nach <theme>/hesperosdx-baken/baken.php.
* Filter hsp_bcn_data: Monatsdaten vor der Ausgabe ändern.

== Datenschutz ==
Der Pi schickt Rufzeichen, Ort, Locator und Frequenz der Baken, die Messwerte und den Stationsnamen. Keine Entfernung
oder Richtung zu den Baken (daraus ließe sich der Standort zurückrechnen), kein eigener Locator, keine IP- oder
Zugangsdaten. Je Station und Monat ein Eintrag (Menü „Baken-Monate“, dort auch löschen).

== English ==
Receives the beacon measurements of Hesperos DX and shows them as a monthly matrix: the NCDXF/IARU beacons × bands and
the other beacons of the pool (mean of the daily means in dB above the noise, how often heard); tapping a beacon shows
per band mean, best value, how often heard, last heard, the hour profile (UTC) and the daily means. Shortcode
[hesperos_baken] with baken="alle|ncdxf|pool", monat="YYYY-MM", station="…". The Pi sends no distance or bearing to
the beacons and not its own locator. Access: the SSTV gallery user (role SSTV reporter) or a user with the role
"Baken-Melder", each with an application password; in Hesperos DX: Settings → SSTV export → "Beacons to the website".

== Changelog ==
= 1.1.0 =
* Aufgeräumt: Breite wie der Inhaltsbereich des Themes (auch ohne Inhaltsrahmen), Kopfleiste mit Station, Stand,
  Monatswahl und CSV-Knopf, NCDXF und weitere Baken in zwei Kästen (nebeneinander, wenn Platz ist), kompakte
  Tabellen mit gleich breiten Band-Spalten, Farben aus dem Theme (--accent bzw. --green), Hinweis ohne Daten gestaltet.
* Tidied up: width of the theme's content area (also without a content frame), header bar with station, time,
  month selector and CSV button, NCDXF and more beacons in two boxes (side by side when there is room), compact
  tables with equal band columns, colours from the theme (--accent or --green), styled notice without data.

= 1.0.0 =
* Erste Fassung (Hesperos DX 1.8.246).
