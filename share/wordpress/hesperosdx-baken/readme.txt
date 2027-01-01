=== Hesperos DX Baken ===
Requires at least: 5.6
Requires PHP: 7.4
Stable tag: 1.8.0
License: GPL-3.0-or-later

Empfängt die Bakenmessungen von Hesperos DX und zeigt sie als Monatsmatrix.

== Einrichten ==
1. Plugins → Installieren → Plugin hochladen → hesperosdx-baken.zip → aktivieren.
   (Herunterladen in Hesperos DX: Einstellungen → Webseite (WordPress) → „Baken auf die Webseite“ → herunterladen.)
2. Zugang: derselbe Benutzer wie für die SSTV-Galerie (Rolle SSTV-Melder darf auch Baken schicken) – oder für einen
   Pi, der nur Baken schickt, unter Einstellungen → Baken → „Zugang für die Pis“ einen Baken-Melder anlegen.
3. In Hesperos DX: Einstellungen → Webseite (WordPress): Adresse, Benutzer, Anwendungspasswort, Haken „Baken auf die
   Webseite“; für den Steckbrief Ortsbeschreibung und Locator (keiner, 4- oder 6-stellig).
   Nach jeder Bakenrunde schickt der Pi den laufenden Monat (beim Monatswechsel auch den letzten). Sofort: Seite
   Baken → „↑ Monat auf die Webseite“.
4. Eine Seite anlegen mit dem Kurzcode [hesperos_baken].

== Anzeige ==
* Matrix der NCDXF/IARU-Baken × Bänder und Tabelle der weiteren Baken (Bakenpool): Mittel der Tagesmittel in dB über
  dem Rauschen, darunter wie oft gehört, Farbe nach Stärke. Monat wählen, „↓ Monat als CSV“, „↓ Tagestabelle“ (Baken untereinander,
  Tage nach rechts). Pfeil (1.6.0): zurzeit stärker (↑), schwächer (↓) oder wie in den sieben Tagen davor (→).
* Eine Bake antippen: je Band Mittel, bestes, wie oft gehört, zuletzt gehört, letzte 24 Stunden, Stundenprofil (UTC), Tagesmittel.
  Nochmal antippen oder „▲ zuklappen“ klappt zu.
* PI4-Baken (1.3.0): hinter dem Rufzeichen „PI4 ✓“, wenn der Pi das Rufzeichen im Monat in der PI4-Aussendung erkannt
  hat (nicht nur den Träger gehört), sonst ein graues „PI4“. In den Details: in wie vielen Minuten erkannt, bester
  PI4-Wert, zuletzt erkannt; in der CSV die Spalten pi4_minuten, pi4_erkannt, pi4_bester_db.
* CW-Kennung (1.7.0): „CW ✓“ hinter dem Rufzeichen, wenn der Pi es im Monat in Morse erkannt hat, graues „CW“ = Signal
  gehört, Rufzeichen nicht erkannt.
* PI4-Zustand (1.4.0): ⚠ hinter dem Rufzeichen, wenn die Bake im Monat in PI4 einen Zustand gemeldet hat
  (etwas nicht eingerastet, VCO nicht eingerastet, GPS-Fehler, Fehler, Schutzmodus, Eindringen am Standort); antippen
  zeigt Meldung und Zeit, die CSV hat die Spalte pi4_zustand (neueste Meldung).
* Mehrere Pis: über der Matrix je Pi ein Steckbrief (Name, Ort, Locator, Empfänger, Bänder, letzte Messung) – antippen
  wählt die Station; welche zuerst erscheint: Einstellungen → Baken → „Station auf der Seite“.
* Kurzcode-Angaben: baken="alle|ncdxf|pool", monat="2026-12", station="Stationsname oder Rufzeichen" (feste Station,
  dann ohne Steckbriefe).
* Sprache: Deutsch auf deutschen Seiten, sonst Englisch.

== Anpassen ==
* Einstellungen → Baken: Tabellen, letzte 24 Stunden, Stundenprofil und Tagesmittel, Plugin-CSS aus, eigenes CSS.
* Aussehen: Farben, Kästen und Breite kommen vom Theme, wenn es die üblichen Variablen setzt (--accent bzw. --green,
  --ink, --muted, --panel, --line, --radius, --shadow, --max). Eigene Werte: .hsp-bcn { --hsp-bcn-accent, --hsp-bcn-max,
  --hsp-bcn-col (Breite der Band-Spalten), --hsp-bcn-1 … --hsp-bcn-4 (Stärke), --hsp-bcn-card, --hsp-bcn-line,
  --hsp-bcn-radius, --hsp-bcn-shadow, --hsp-bcn-bar }
* Vorlage: templates/baken.php ins Theme kopieren nach <theme>/hesperosdx-baken/baken.php.
* Filter hsp_bcn_data: Monatsdaten vor der Ausgabe ändern.

== Datenschutz ==
Der Pi schickt Rufzeichen, Ort, Locator und Frequenz der Baken, die Messwerte, Stationsname und Rufzeichen und für den
Steckbrief die eingetragene Ortsbeschreibung, Empfänger, Bänder und Zeiten, bei PI4-Baken, wie oft das Rufzeichen
erkannt wurde und welche Zustände sie gemeldet hat (Code und Zeit). Den eigenen Locator nur, wenn am Pi
eingestellt (Vorgabe: keiner; 4- oder 6-stellig). Nie: Entfernung oder Richtung zu den Baken, IP- oder Zugangsdaten.
Die ungefähre Entfernung auf der Seite (1.8.0) rechnet das Plugin aus diesem veröffentlichten Locator, gerundet auf 10 km (4-stellig:
50 km); ohne Locator steht keine da. Je Station und Monat ein Eintrag (Menü „Baken-Monate“, dort auch löschen).

== English ==
Receives the beacon measurements of Hesperos DX and shows them as a monthly matrix: the NCDXF/IARU beacons × bands and
the other beacons of the pool (mean of the daily means in dB above the noise, how often heard); tapping a beacon shows
per band mean, best value, how often heard, last heard, the last 24 hours, the hour profile (UTC) and the daily means. PI4 beacons
(1.3.0) show "PI4 ✓" when the call sign was decoded from the PI4 transmission this month, otherwise a grey "PI4";
the details say in how many minutes, the best PI4 value and when last decoded; since 1.4.0 a ⚠ marks a beacon that
reported a state in PI4 (GPS error, VCO unlocked …), tapping shows it with the time. Shortcode
[hesperos_baken] with baken="alle|ncdxf|pool", monat="YYYY-MM", station="…". The Pi sends no distance or bearing to
the beacons and not its own locator. Access: the SSTV gallery user (role SSTV reporter) or a user with the role
"Baken-Melder", each with an application password; in Hesperos DX: Settings → Website (WordPress) → "Beacons to the website".

== Changelog ==
= 1.8.0 =
* Ungefähre Entfernung bei jeder Bake (in der Tabelle und im aufgeklappten Kasten), wenn die Station ihren Locator zeigt.
* Frequenzen nicht mehr auf ganze kHz gerundet (3,5945 statt 3,595 MHz); steht eine Bake auf mehreren Bändern, zeigt der
  Kasten alle Frequenzen.
* Approximate distance for every beacon (if the station shows its locator) and frequencies no longer rounded to whole kHz;
  a beacon on several bands shows all its frequencies.

= 1.7.0 =
* CW-Kennung (ab Hesperos DX 1.8.299): „CW ✓“ hinter dem Rufzeichen einer Bake, wenn der Pi ihr Rufzeichen im Monat in
  Morse erkannt hat. Graues „CW“ = Signal gehört, Rufzeichen nicht erkannt – das kann auch eine Störung sein. In den
  Details: in wie vielen gehörten Messungen erkannt, Tempo, zuletzt; CSV mit cw_geprueft und cw_erkannt.
* CW ident (from Hesperos DX 1.8.299): "CW ✓" after the call sign when the Pi decoded it in Morse this month; grey "CW" =
  signal heard, call sign not decoded (may be interference); details and CSV (cw_geprueft, cw_erkannt).

= 1.6.0 =
* Letzte 24 Stunden (ab Hesperos DX 1.8.298): in den Details einer Bake je Stunde ein Balken bis zum Stand der Seite,
  dazu der Wert von jetzt gegen die sieben Tage davor. In den Tabellen zeigt ein Pfeil, ob die Bake zurzeit mindestens
  3 dB stärker (↑) oder schwächer (↓) ist oder wie sonst (→). Abschaltbar unter Einstellungen → Baken.
* „↓ Tagestabelle“: CSV mit den Baken untereinander und den Tagen nach rechts, darin das Tagesmittel in dB (leer = nicht
  gemessen, „-“ = nicht gehört; auf deutschen Seiten mit Komma).
* Das Stundenprofil heißt jetzt deutlich „Mittel des Monats“.
* Last 24 hours (from Hesperos DX 1.8.298): one bar per hour in the details and the current level against the seven days
  before; an arrow in the tables when a beacon is at least 3 dB stronger or weaker at the moment. "↓ Day table": CSV with
  the beacons as rows and the days as columns.

= 1.5.3 =
* Tagesmittel: Die Tageszahlen stoßen bei größerer Schrift am Handy nicht mehr in die Balken.
* Daily means: with larger text on a phone the day numbers no longer run into the bars.

= 1.5.2 =
* Tagesmittel mit Monatsachse: unter den Balken stehen die Tage 1 bis 31 (je nach Monat 28 bis 31), jeder Balken über
  seinem Tag. Tage ohne Messung bleiben leer. Am Handy stehen die Zahlen versetzt in zwei Zeilen.
* Daily means on a month axis: days 1 to 31 below the bars, every bar above its day, days without a measurement stay
  empty; staggered in two lines on a phone.

= 1.5.1 =
* Empfänger PMSDR im Steckbrief (Hesperos DX 1.8.274).
* Receiver PMSDR in the station card (Hesperos DX 1.8.274).

= 1.5.0 =
* Mehrere Pis (Hesperos DX 1.8.269): alle Stationen stehen gleich nebeneinander (auf dem Handy untereinander), jede mit
  ihren Tabellen, ihrem Stand und ihrem CSV-Knopf – kein Umschalten mehr über die Steckbriefe. Die Steckbriefe oben
  springen zur Station. Feste Reihenfolge: Vorgabe-Station zuerst, dann nach Name. Der gewählte Monat gilt für alle; hat
  eine Station darin nichts gemessen, steht das in ihrer Spalte. Kurzcode mit station="…" zeigt weiter nur diese.
  Neue Vorlage templates/stations.php für die Steckbriefe.
* Several Pis: all stations side by side (stacked on a phone), each with its tables, timestamp and CSV button – no more
  switching via the station cards, which now jump to the station. The chosen month applies to all.

= 1.4.0 =
* PI4-Zustand (Hesperos DX 1.8.258): ⚠ hinter dem Rufzeichen einer Bake, die im Monat in PI4 einen Zustand gemeldet hat
  (/ UNLOCK, / VCOULK, / GPSERR, / ERROR, / PROTEC, / INTRUD), mit Erklärung unter den Tabellen; in den Details
  Meldung und Zeit (bis zu 5); CSV mit pi4_zustand. Unbekannte Codes werden verworfen.
* PI4 state (Hesperos DX 1.8.258): ⚠ after the call sign of a beacon that reported a state in PI4 this month, with a
  note below the tables; the details show message and time (up to 5); CSV with pi4_zustand.

= 1.3.0 =
* PI4-Baken (Hesperos DX 1.8.255): „PI4 ✓“ hinter dem Rufzeichen, wenn das Rufzeichen im Monat in der PI4-Aussendung
  erkannt wurde, sonst graues „PI4“; Erklärung unter den Tabellen; in den Details erkannt in x von y Minuten, bester
  PI4-Wert und zuletzt erkannt; CSV mit pi4_minuten, pi4_erkannt, pi4_bester_db. Ältere Pis schicken kein PI4 – dann
  bleibt alles wie bisher.
* PI4 beacons (Hesperos DX 1.8.255): "PI4 ✓" after the call sign when the call sign was decoded from the PI4
  transmission this month, otherwise a grey "PI4"; a note below the tables; details with decoded in x of y minutes,
  best PI4 value and last decoded; CSV with pi4_minuten, pi4_erkannt, pi4_bester_db.

= 1.2.1 =
* Neue Messungen gleich auf der Seite: Cache-Plugins (z. B. WP-Optimize) lieferten die Seite mit dem Kurzcode bis zu
  einem Tag alt aus. Diese Seiten werden jetzt nicht mehr zwischengespeichert und nach jeder Lieferung des Pi geleert
  (WP-Optimize, WP Super Cache, W3 Total Cache, WP Rocket, WP Fastest Cache, SiteGround, LiteSpeed, Cache Enabler,
  Hummingbird; andere über die Aktion hsp_bcn_purge).
* New measurements show at once: caching plugins (e.g. WP-Optimize) served the page with the shortcode up to a day
  old. Those pages are no longer cached and are purged after every delivery from the Pi.

= 1.2.0 =
* Mehrere Pis: je Pi ein Steckbrief über der Matrix (Name, Rufzeichen, Ortsbeschreibung, Locator so genau wie am Pi
  eingestellt, Empfänger, Bänder, letzte Messung, Daten seit) – antippen wählt die Station. Einstellungen → Baken →
  „Station auf der Seite“ legt fest, welche zuerst erscheint.
* Zugang für die Pis: Benutzer mit der Rolle Baken-Melder und Anwendungspasswort anlegen (für einen Pi, der nur Baken
  schickt).
* Je Pi ein eigener Eintrag (Stationsname statt Rufzeichen) – zwei Pis mit demselben Rufzeichen überschreiben sich
  nicht mehr; vorhandene Monate ziehen mit um.
* Several Pis: a profile per Pi above the matrix (name, call, place description, locator as precise as set on the Pi,
  receivers, bands, last measurement, data since) – tap to choose the station; Settings → Beacons → "Station on the
  page" sets the first one. Access for the Pis: create a beacon reporter with an application password. One entry per
  Pi (station name instead of call), existing months move along.

= 1.1.0 =
* Aufgeräumt: Breite wie der Inhaltsbereich des Themes (auch ohne Inhaltsrahmen), Kopfleiste mit Station, Stand,
  Monatswahl und CSV-Knopf, NCDXF und weitere Baken in zwei Kästen (nebeneinander, wenn Platz ist), kompakte
  Tabellen mit gleich breiten Band-Spalten, Farben aus dem Theme (--accent bzw. --green), Hinweis ohne Daten gestaltet.
* Tidied up: width of the theme's content area (also without a content frame), header bar with station, time,
  month selector and CSV button, NCDXF and more beacons in two boxes (side by side when there is room), compact
  tables with equal band columns, colours from the theme (--accent or --green), styled notice without data.

= 1.0.0 =
* Erste Fassung (Hesperos DX 1.8.246).
