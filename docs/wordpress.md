# SSTV-Bilder auf die eigene Webseite (WordPress)

Hesperos DX lädt jedes SSTV-Bild – vom Satelliten, von Kurzwelle oder aus Live – mit allen Angaben auf eine
WordPress-Seite. Dort zeigt das Plugin **Hesperos DX SSTV-Galerie** die Bilder nach Tag gruppiert, mit Filter je
Satellit und einer Lightbox (Durchblättern mit Pfeiltasten oder Wischen, Überblenden, Infotafel).

## Einrichten

> **Umstieg von Plugin 1.4 (Ordner `hamscanpi-sstv-galerie`):** Für WordPress ist 1.5 ein neues Plugin. Das alte
> deaktivieren und löschen, das neue hochladen und aktivieren – Bilder, Einstellungen, SSTV-Melder und
> Anwendungspasswörter bleiben erhalten. Ist das alte noch aktiv, bleibt das neue still und zeigt einen Hinweis.

1. **Plugin holen:** Dashboard → Einstellungen → Webseite (WordPress) → „herunterladen“ (`hesperosdx-sstv-galerie.zip`).
2. **In WordPress:** Plugins → Installieren → Plugin hochladen → ZIP wählen → aktivieren.
3. **Zugang für den Pi:** WordPress → Einstellungen → SSTV-Galerie → *Zugang für die Pis* → Namen eingeben (z. B.
   `pi-afgn`) → „Benutzer mit Anwendungspasswort anlegen“. Der Benutzer bekommt die Rolle **SSTV-Melder**: er darf
   nur Bilder einsenden, keine Beiträge, Seiten oder Einstellungen. Benutzername und Anwendungspasswort erscheinen
   einmal – gleich kopieren. Mehrere Pis: je Pi einen eigenen Benutzer; in der Liste *SSTV-Bilder* steht dann unter
   „Eingesandt von“, welcher Pi (Stationsname aus Hesperos DX → Einstellungen → Station) und welcher Benutzer ein Bild
   geschickt hat, und es lässt sich danach filtern. Sperren: unter Benutzer das Anwendungspasswort widerrufen.
   (Von Hand geht es auch: Benutzer → Profil → *Anwendungspasswörter*.)
4. **In Hesperos DX:** Einstellungen → Webseite (WordPress) (bis 1.8.247 „SSTV-Export“): Adresse (`https://…`), WordPress-Benutzer, Anwendungspasswort,
   „SSTV-Bilder hochladen“ an → „Verbindung prüfen“ → „Testbild senden“.
5. **Galerie-Seite:** WordPress → Einstellungen → SSTV-Galerie → *Galerie-Seite anlegen*. Die Seite bekommt
   denselben Seitenkopf wie die übrigen Seiten des Themes (Bereich `page-hero`: kleine Überschrift, großer Titel,
   Einleitung) und darunter die Galerie; als Seitenvorlage die der übrigen Seiten wählen (beim DO1GMT-Theme
   „DO1GMT Editierbare Theme-Seite“). Danach ins Menü aufnehmen (Design → Menüs), z. B. unter „Satelliten“.
   Von Hand geht es auch: irgendeine Seite mit dem Kurzcode `[sstv_galerie]`; möglich ist
   `[sstv_galerie quelle="iss-zarya" station="Hesperos-AFGN" pro_seite="48" statistik="nein"]`
   (`station`: nur Bilder dieses Pi).
6. **Freigeben:** Neue Bilder kommen zunächst als Entwurf (Menü *SSTV-Bilder*). Das Bild prüfen,
   „Veröffentlichen“ – oder in der Liste mehrere auf einmal. Läuft alles, in Hesperos DX „sofort veröffentlichen“
   wählen.

## Was übertragen wird

Alle Zeiten in der Zeit, die in Hesperos DX unter Einstellungen → Station → *Zeitangaben* eingestellt ist (UTC oder
Ortszeit des Pi), jeweils mit Kennung (UTC, MEZ, MESZ …). Die Galerie gruppiert die Tage in derselben Zeit.

| Abschnitt | Inhalt |
|---|---|
| Bild | SSTV-Modus, Anteil der Zeilen, Empfangszeit |
| Satellit und Überflug | Name, NORAD-Nummer, Soll- und Empfangsfrequenz, Doppler, Aufgang/höchster Punkt/Untergang (Zeit, Richtung, Elevation), beim Bild Elevation, Richtung, Entfernung, Bewegung, Alter der Bahndaten |
| Empfang | Signal beim Bild, Spitze und 90-%-Wert im Überflug, Zeit über 6 dB, Bilddauer, Aufnahmezeit, Empfänger, Verstärkung, ppm, Abstimmung und Abtastrate, Antenne |
| Station | Rufzeichen, Locator, Stationsname (welcher Pi gemeldet hat), Hesperos-Version |
| Raspberry Pi beim Empfang | Modell, System, CPU-Temperatur, Last, freier Speicher, Unterspannung, Laufzeit |

Kurzwelle und Live bringen statt der Satellitenangaben Band, Frequenz, Seitenband und Pegel mit.

**Rufzeichen der Gegenstation (seit 1.8.252, Galerie 1.6.0):** Trägst du am Bild das Rufzeichen fürs Hörer-Log ein
(Empfang → SSTV oder „Bilder aus Live“), geht es als eigenes Feld mit – immer das aktuelle, auch wenn du es erst
nach dem Einreihen eingetragen hast. Liegt das Bild schon auf der Seite, wenn du es einträgst, änderst oder
entfernst, schickt der Pi das von selbst nach (Schnittstelle `/call`, mit derselben Kennung wie das Bild). Eine
ältere Galerie nimmt es nicht an – dann wartet der Pi und versucht es alle 6 Stunden wieder, bis du das Plugin
aktualisiert hast. Ist das Bild auf der Seite gelöscht, verwirft er es.
**Nie übertragen:** IP- und MAC-Adressen, WLAN, Zugangsdaten. Station und Pi-Werte lassen sich in WordPress
unter Einstellungen → SSTV-Galerie ausblenden.

Bilder unter der eingestellten Vollständigkeit (Vorgabe 60 % der Zeilen) bleiben auf dem Pi. Ohne Internet
merkt sich der Pi die Bilder und schickt sie später (Wartezeit bis 1 h, nach 14 Tagen aufgegeben). Ein
Live-Bild geht erst, wenn es 90 s nicht mehr gewachsen ist. Jedes Bild hat eine feste Kennung – ein
wiederholter Versuch legt in WordPress kein zweites an.

## Von Hand nachreichen

In jeder SSTV-Trefferkarte (Treffer → SSTV, Karte öffnen) steht neben „Bild herunterladen“ der Knopf
**↑ Auf Webseite**. Er schickt das Bild mit den Angaben aus der Datenbank: Satellit, Frequenz, Signal, Antenne,
Station; beim Satelliten mit Überflug (Aufgang, höchster Punkt, Untergang, Doppler), solange die Bahndaten zum
Tag des Bildes passen (bis 30 Tage). Pi-Werte fehlen hier bewusst – die von jetzt sagen über den Empfang nichts.

- Geht auch, wenn das automatische Hochladen aus ist und unter der Mindest-Vollständigkeit – du entscheidest.
- Gleiche Kennung wie beim automatischen Hochladen: ein Bild steht nie doppelt auf der Seite.
- Danach zeigt die Karte den Zustand: *wird in der nächsten Minute hochgeladen*, *auf der Webseite · ansehen*,
  *als Entwurf · in WordPress freigeben*, oder bei einem Fehler den Grund und *erneut versuchen*.
- In WordPress: Einstellungen → SSTV-Galerie → *Von Hand nachgereicht*: wie automatische oder immer als Entwurf.
  In der Liste der SSTV-Bilder sind sie mit „von Hand nachgereicht“ markiert.

## Anordnung in der Galerie

Einstellungen → SSTV-Galerie → **Anordnung**:

- **Reihenfolge:** neueste oder älteste zuerst.
- **Gruppieren:** nach Tag, nach Quelle (Satellit, Band), nach Überflug (Bilder einer Quelle mit weniger als
  20 min Abstand) oder gar nicht.
- **Datum und Uhrzeit in:** wie in Hesperos DX eingestellt (UTC oder Ortszeit der Station), immer UTC oder die
  Zeitzone der WordPress-Seite – immer mit Kennung.
- **Filterknöpfe je Quelle:** nach Anzahl, alphabetisch oder ausblenden.
- **Rufzeichen der Gegenstation:** groß und gesondert **unter dem Bild** (Vorgabe), **über dem Bild** oder nicht
  zeigen – am Vorschaubild und in der Großansicht. In der Liste der SSTV-Bilder steht es unter „Empfang“; ändern
  lässt es sich beim Bearbeiten des Bildes (*Einordnung in der Galerie*).

Je Bild (SSTV-Bilder → Bild bearbeiten → *Einordnung in der Galerie*): **Empfangszeit** (UTC), **Quelle** und
**hervorheben** (steht zusätzlich oben unter „★ Hervorgehoben“). Die Galerie sortiert sofort neu. Quellen
umbenennen: SSTV-Bilder → Quellen.

Weitere Bilder lädt die Galerie beim Herunterscrollen von selbst; der Knopf *Weitere Bilder laden (noch …)*
erscheint nur, wenn es wirklich noch Bilder gibt.

## Protokoll

- **WordPress:** Einstellungen → SSTV-Galerie → *Protokoll*: die letzten 100 Empfänge mit Zeit (UTC), Ergebnis
  (Entwurf, veröffentlicht, schon vorhanden, abgelehnt mit Grund), Quelle und Benutzer.
- **Hesperos DX:** Einstellungen → Webseite (WordPress) → *Zuletzt* (mit Links zum Ansehen und Freigeben), im Protokoll die
  Ereignisse `sstv_uploaded`, `sstv_upload_failed`, `sstv_manual_queued`, `publish_set`.

## Aussehen anpassen

Ohne eigene Angaben übernimmt die Galerie die Farben des Themes, wenn es die üblichen CSS-Variablen setzt
(`--green` bzw. `--accent`, `--panel`, `--line`, `--radius`, `--ink`, `--muted`, `--shadow` – das DO1GMT-Theme tut
das), sonst Schrift und Hintergrund der Seite. Die Lightbox bleibt dunkel (Bilder wirken so am besten), Akzente
in der Farbe des Themes.

- **Einstellungen → SSTV-Galerie:** Akzentfarbe, Kartenhintergrund, Schriftfarben, Ecken, Größe der
  Vorschaubilder, Überblenddauer, Bilder je Seite, eigenes CSS; Plugin-CSS ganz aus (dann gestaltet das Theme).
- **CSS-Variablen** im Theme: `.hsp-galerie { --hsp-accent: …; --hsp-card: …; --hsp-text: …; --hsp-muted: …;
  --hsp-radius: …; --hsp-thumb: …; --hsp-gap: …; --hsp-fade: …; --hsp-font: …; }`, Lightbox: `.hsp-lb { --hsp-lb-bg: …; }`.
  Leere Farben übernehmen Schrift und Hintergrund des Themes.
- **Vorlage:** `templates/galerie.php` ins Theme kopieren nach `<theme>/hesperosdx-sstv/galerie.php` (der alte Ordner `hamscanpi-sstv` gilt weiter).
- **Filter:** `hsp_sstv_item` (Daten eines Bildes vor der Ausgabe), `hsp_sstv_insert_status` (Status beim Empfang).


## Baken auf der Webseite (Plugin Hesperos DX Baken, seit 1.8.246)

![Baken auf der Webseite: Scanner-Karten, Monatstabelle je Bake mit PI4-Kennzeichen und Legende](screenshots/wp-beacons.png)

*Die Bakenseite: je Scanner eine Karte, darunter die Baken des Monats mit Band, Mittelwert und wie oft gehört; „PI4 ✓“ heißt Rufzeichen in der PI4-Aussendung erkannt.*

Das zweite Plugin **Hesperos DX Baken** (`share/wordpress/hesperosdx-baken/`) zeigt den Baken-Monitor als Monatsmatrix.

1. **Plugin holen:** Dashboard → Einstellungen → Webseite (WordPress) → Abschnitt *Baken* → „herunterladen“
   (`hesperosdx-baken.zip`), in WordPress hochladen und aktivieren.
2. **Zugang:** SSTV-Bilder und Baken sind getrennt anhakbar und nutzen denselben Zugang. Schickt der Pi auch
   SSTV-Bilder, reicht sein Galerie-Benutzer – die Rolle **SSTV-Melder** darf auch Baken schicken. Für einen Pi, der
   nur Baken schickt (z. B. im Verein): WordPress → Einstellungen → Baken → *Zugang für die Pis* → Namen eingeben →
   „Baken-Melder mit Anwendungspasswort anlegen“ (seit Plugin 1.2.0; Rolle **Baken-Melder**, darf nur Baken schicken).
   Benutzername und Anwendungspasswort erscheinen einmal – gleich kopieren.
3. **In Hesperos DX:** Einstellungen → Webseite (WordPress): *Zugang* (Adresse, Benutzer, Anwendungspasswort),
   Haken „Baken auf die Webseite“ (der Haken „SSTV-Bilder hochladen“ darf aus bleiben), für den Steckbrief
   *Standort für den Steckbrief* und *Locator auf der Webseite*. „Verbindung prüfen“ prüft, was angehakt ist, und
   sagt je Plugin, ob dieser Benutzer schicken darf. Nach jeder Bakenrunde geht der laufende Monat hinaus, beim
   Monatswechsel auch der letzte; ohne Internet bleibt der Monat vorgemerkt und geht nach der nächsten Runde mit.
   Sofort: Seite Baken → Bakenliste → „↑ Monat auf die Webseite“ (darunter steht, wann zuletzt geschickt wurde – oder,
   wenn der Haken gesetzt ist, aber am Zugang etwas fehlt, was fehlt).
4. **Seite:** irgendeine Seite mit dem Kurzcode `[hesperos_baken]`; möglich ist
   `[hesperos_baken baken="ncdxf" monat="2026-12" station="Vereins-Pi"]` (`baken`: `alle`, `ncdxf` oder `pool`;
   `station`: Stationsname oder Rufzeichen – feste Station, dann ohne Steckbriefe).

**Mehrere Pis (seit Plugin 1.2.0):** Jeder Pi hat einen eigenen Eintrag (sein Stationsname aus Hesperos DX →
Einstellungen → Station; vorher das Rufzeichen – da überschrieben sich zwei Pis mit demselben Rufzeichen, vorhandene
Monate ziehen beim nächsten Senden um). Schicken mehrere Pis, steht über der Matrix je Pi ein **Steckbrief**: Name,
Rufzeichen, Ortsbeschreibung, Locator (so genau wie am Pi gewählt), Empfänger (Stick, Funkgerät) und Bänder des
Monats, letzte Messung, Daten seit. Seit Plugin 1.5.0 stehen **alle Stationen gleich nebeneinander** (auf dem Handy
untereinander), jede mit ihren Tabellen, ihrem Stand und ihrem CSV-Knopf; der Steckbrief springt zur Station, statt
umzuschalten. Reihenfolge fest: Einstellungen → Baken → *Erste Station* zuerst, dann nach Name. Der gewählte Monat gilt
für alle; hat eine Station darin nichts gemessen, steht das in ihrer Spalte. Pool-Baken, die am Pi ausgeschaltet sind und im
Monat nie gehört wurden, schickt der Pi seit 1.8.270 nicht mehr mit (ebenso nie gehörte, die nicht mehr im Pool stehen).

**Anzeige:** Matrix der NCDXF/IARU-Baken × Bänder und Tabelle der weiteren Baken – Mittel der Tagesmittel in dB über
dem Rauschen, darunter wie oft gehört, Farbe nach Stärke; Baken, die NCDXF als außer Betrieb führt, und Baken, die
nicht mehr im Pool stehen, grau. Eine Bake antippen: Ort, Land, Locator, Frequenz, je Band Mittel, bestes, wie oft
gehört, zuletzt gehört, letzte 24 Stunden, Stundenprofil (UTC) und Tagesmittel; nochmal antippen oder „▲ zuklappen“.
Oben die Monatswahl, darunter „↓ Monat als CSV“ und „↓ Tagestabelle“. Deutsch auf deutschen Seiten, sonst Englisch.

**CW-Kennung (seit Plugin 1.7.0, Hesperos DX 1.8.299):** **CW ✓** hinter dem Rufzeichen heißt: Der Pi hat das
Rufzeichen der Bake im Monat in Morse erkannt, sie war es also wirklich. Ein graues **CW** heißt: Signal gehört,
Rufzeichen nicht erkannt – zu schwach, Kennung nicht rechtzeitig gesendet oder eine Störung. In den Details: in wie
vielen gehörten Messungen erkannt, Tempo, zuletzt; die CSV hat `cw_geprueft` und `cw_erkannt`. Messungen vor 1.8.299
sind nicht geprüft und haben kein Zeichen.

**Letzte 24 Stunden und Tagestabelle (seit Plugin 1.6.0, Hesperos DX 1.8.298):** In den Details steht je Stunde ein
Balken bis zum Stand der Seite, dazu der Wert von jetzt gegen die sieben Tage davor. In den Tabellen zeigt ein Pfeil, ob
eine Bake zurzeit mindestens 3 dB stärker (↑) oder schwächer (↓) ist, → heißt wie sonst (Mittel der letzten drei
Messungen aus zwölf Stunden). „↓ Tagestabelle“ ist eine CSV mit den Baken untereinander und den Tagen nach rechts,
darin das Tagesmittel in dB: leer = nicht gemessen, „-“ = gemessen, aber nicht gehört. Abschalten: Einstellungen →
Baken → *Letzte 24 Stunden*.

**PI4 (seit Plugin 1.3.0, Hesperos DX 1.8.255):** Hinter einer PI4-Bake steht **PI4 ✓**, wenn der Pi das Rufzeichen
im Monat in der PI4-Aussendung erkannt hat (Tonfolge gefunden, nicht nur Träger gehört), sonst ein graues **PI4**;
unter den Tabellen steht, was das Zeichen heißt. In den Details: in wie vielen PI4-Minuten erkannt, bester PI4-Wert
(dB in 2,5 kHz), zuletzt erkannt. Die CSV des Monats hat dazu `pi4_minuten`, `pi4_erkannt`, `pi4_bester_db`. Ein
älteres Plugin übergeht die neuen Angaben einfach – für das Zeichen das Plugin durch 1.3.0 ersetzen.

**PI4-Zustand (seit Plugin 1.4.0, Hesperos DX 1.8.258):** Ein **⚠** hinter dem Rufzeichen zeigt, dass die Bake im
Monat in PI4 einen Zustand gemeldet hat (etwas nicht eingerastet, VCO nicht eingerastet, GPS-Fehler, Fehler,
Schutzmodus, Eindringen am Standort). Antippen zeigt die Meldungen mit Zeit (bis zu 5), unter den Tabellen steht, was
⚠ heißt; die CSV hat `pi4_zustand` (neueste Meldung). Unbekannte Codes verwirft das Plugin.

**Was übertragen wird:** Rufzeichen, Ort, Land, Locator und Frequenz der Baken, die Monatswerte (Mittel, bestes,
gehört, Messungen, Tage), je Bake und Band Tagesmittel, Stundenprofil, zuletzt gehört, die letzten 24 Stunden und wie oft die CW-Kennung erkannt wurde, bei PI4-Baken die
Betriebsart und wie oft das Rufzeichen erkannt wurde (Minuten, erkannt, bester Wert, zuletzt – kein Zeitversatz, keine
Trägerablage) und ihre Zustandsmeldungen mit Zeit, dazu Stationsname und
Rufzeichen; für den Steckbrief die eingetragene Ortsbeschreibung, Empfänger, Bänder, letzte Messung und erster Tag des
Monats, und den eigenen Locator nur so genau wie gewählt (Vorgabe: keiner; 4-stellig ≈ 100 × 50 km, 6-stellig ≈
5 × 2,5 km). **Nie:** Entfernung oder Richtung zu den Baken (die ungefähre
Entfernung auf der Seite rechnet das Plugin ab 1.8.0 selbst aus dem veröffentlichten Locator, gerundet auf 10 km, bei 4 Stellen auf
50 km; ohne Locator steht keine da), ältere Einzelmessungen (seit 1.8.298 nur die letzten 24 Stunden, je Stunde ein Wert), IP-Adressen, Zugangsdaten. Je Station und Monat ein Eintrag
(WordPress-Menü „Baken-Monate“, dort auch löschen).

**Aussehen (seit 1.1.0):** Breite wie der Inhaltsbereich des Themes – auch wenn der Kurzcode ohne Inhaltsrahmen steht
(`--max` bzw. die weite Breite aus theme.json, am Handy mit Rand); oben eine Leiste mit Station, Stand, Monatswahl und
„↓ Monat als CSV“; NCDXF-Matrix und weitere Baken in zwei Kästen (am PC nebeneinander, die Matrix breiter), Band-Spalten
gleich breit; Farben, Kästen und Stärkestufen aus den Theme-Variablen (`--accent` bzw. `--green`, `--ink`, `--muted`,
`--panel`, `--line`, `--radius`, `--shadow`). Einstellungen → Baken (Tabellen, Stundenprofil und Tagesmittel,
Plugin-CSS aus, eigenes CSS); eigene Werte über `--hsp-bcn-accent`, `--hsp-bcn-max`, `--hsp-bcn-col` (Breite der
Band-Spalten), `--hsp-bcn-1` … `--hsp-bcn-4` (Stärke), `--hsp-bcn-card`, `--hsp-bcn-line`, `--hsp-bcn-radius`,
`--hsp-bcn-shadow`, `--hsp-bcn-bar`; Vorlage `templates/baken.php` ins Theme nach `hesperosdx-baken/baken.php`
kopieren (bei einer eigenen Vorlage aus 1.0 die neue Vorlage übernehmen); Filter `hsp_bcn_data`.

**Schnittstelle:** `POST /wp-json/hsp-bcn/v1/month` (Recht `hsp_bcn_send`, JSON eines Monats, höchstens 1 MB),
`GET /wp-json/hsp-bcn/v1/month?station=&month=` (öffentlich), `GET /wp-json/hsp-bcn/v1/ping` (Recht `hsp_bcn_send`,
Antwort mit Plugin-Version, Seite und Benutzer – „Verbindung prüfen“ in Hesperos DX), CSV über
`?hsp_bcn_csv=1&monat=JJJJ-MM&station=`, Station auf der Seite über `?hsp_bcn_station=<Schlüssel>`.

## Schnittstelle

`/wp-json/hsp-sstv/v1/ping` (GET, angemeldet), `/images` (POST multipart: `image`, `meta` JSON, `uid`, `status`, `manual`;
angemeldet, Recht „Dateien hochladen“), `/call` (POST JSON `uid`, `call` – leer entfernt; angemeldet wie `/images`;
404 `hsp_unknown`, wenn das Bild nicht auf der Seite ist; seit 1.6.0), `/gallery?page=&per_page=&quelle=` (GET,
öffentlich, nur veröffentlichte; je Bild `sstv_call`, in `opts` die Lage `call_pos`).
