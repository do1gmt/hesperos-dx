=== Hesperos DX SSTV-Galerie ===
Requires at least: 5.6
Requires PHP: 7.4
Stable tag: 1.6.0
License: GPL-3.0-or-later

Empfängt SSTV-Bilder von Hesperos DX und zeigt sie als Galerie.

== Einrichten ==
1. Plugins → Installieren → Plugin hochladen → hesperosdx-sstv-galerie.zip → aktivieren.
   Umstieg von Version 1.4 (Ordner hamscanpi-sstv-galerie): das alte Plugin deaktivieren und löschen, dann das neue
   hochladen und aktivieren – Bilder, Einstellungen, SSTV-Melder und Anwendungspasswörter bleiben erhalten.
2. Benutzer → Profil → Anwendungspasswörter: Name „Hesperos DX“ → Passwort erzeugen (nur einmal sichtbar).
3. In Hesperos DX: Einstellungen → Webseite (WordPress): Adresse, Benutzer, Anwendungspasswort → „Verbindung prüfen“, „Testbild senden“.
4. Eine Seite anlegen (z. B. unter Satelliten) mit dem Kurzcode [sstv_galerie].
5. Neue Bilder kommen als Entwurf (SSTV-Bilder im Menü) – prüfen und veröffentlichen. Später in Hesperos DX
   „sofort veröffentlichen“ wählen.

== Anordnung ==
* Einstellungen → SSTV-Galerie → Anordnung: Reihenfolge (neueste/älteste zuerst), Gruppieren (nach Tag, Quelle,
  Überflug oder gar nicht), Datum und Uhrzeit (wie in Hesperos DX, immer UTC, Zeitzone der Seite), Filterknöpfe
  (nach Anzahl, alphabetisch, ausblenden).
* Je Bild (SSTV-Bilder → Bild bearbeiten → „Einordnung in der Galerie“): Empfangszeit (UTC), Quelle, „hervorheben“
  (steht zusätzlich oben). Die Galerie sortiert sofort neu.
* Quellen umbenennen: SSTV-Bilder → Quellen.
* Von Hand in Hesperos DX nachgereichte Bilder („Auf Webseite“ in der Trefferkarte): wie automatische oder immer
  als Entwurf.
* Weitere Bilder lädt die Galerie beim Herunterscrollen von selbst nach.
* Rufzeichen der Gegenstation (das du in Hesperos DX am Bild fürs Hörer-Log einträgst): groß und gesondert unter oder
  über dem Bild, oder ausgeblendet. Nachträglich eingetragene, geänderte oder entfernte schickt der Pi von selbst nach;
  ändern lässt es sich auch beim Bearbeiten des Bildes.

== Anpassen ==
* Einstellungen → SSTV-Galerie: Farben, Ecken, Größe der Vorschaubilder, Überblenddauer, eigenes CSS, Plugin-CSS aus.
* CSS-Variablen im Theme: .hsp-galerie { --hsp-accent: …; --hsp-card: …; --hsp-gap: …; }
* Vorlage ins Theme kopieren: <theme>/hesperosdx-sstv/galerie.php (der alte Ordner hamscanpi-sstv gilt weiter)
* Filter: hsp_sstv_item, hsp_sstv_insert_status

== Mehrere Pis ==
Je Pi einen Benutzer mit der Rolle „SSTV-Melder“ anlegen (Einstellungen → SSTV-Galerie → Zugang für die Pis) und in
Hesperos DX unter Einstellungen → Webseite (WordPress) eintragen. Jedes Bild trägt den Stationsnamen des Pi (Hesperos DX →
Einstellungen → Station); die Liste „SSTV-Bilder“ lässt sich danach filtern.

== Datenschutz ==
Übertragen werden Bild, Satelliten- und Empfangsangaben, Rufzeichen, Locator, Stationsname und Werte des
Raspberry Pi (Temperatur, Last, Speicher). Keine IP- oder MAC-Adressen, kein WLAN, keine Zugangsdaten. Station
und Pi-Werte lassen sich in den Einstellungen ausblenden.

== Änderungen ==
= 1.6.0 =
* Rufzeichen der Gegenstation als eigenes Feld: groß unter oder über dem Bild (Einstellungen → SSTV-Galerie →
  Anordnung), auch in der Großansicht, in der Liste der SSTV-Bilder und beim Bearbeiten. Neue Schnittstelle /call –
  Hesperos DX (ab 1.8.252) trägt es nach, ändert oder entfernt es, wenn das Bild schon auf der Seite ist.
= 1.5.1 =
* Hinweise nennen die Karte „Webseite (WordPress)“ (vorher „SSTV-Export“) im Dashboard – nur Text, kein Update nötig.
= 1.5.0 =
* Neuer Ordner hesperosdx-sstv-galerie (vorher hamscanpi-sstv-galerie): für WordPress ein neues Plugin – das alte deaktivieren und löschen, alles Gespeicherte bleibt. Ist das alte noch aktiv, bleibt das neue still und sagt Bescheid.
* Theme-Vorlage unter <theme>/hesperosdx-sstv/galerie.php (alter Ordner gilt weiter).
= 1.4.3 =
* Links auf Hesperos DX bei GitHub (https://github.com/do1gmt/hesperos-dx): in der Pluginliste, auf der Einstellungsseite und in der Zeile „Empfangen mit …“ unter der Galerie.
= 1.4.2 =
* Hinweise nennen die Karte „SSTV-Export“ (vorher „Webseite“) im Dashboard.
= 1.4.1 =
* Neuer Name: Hesperos DX · Ham Radio Watch (früher HamScanPi). Ordner und Schnittstelle bleiben – das Update ersetzt das alte Plugin.
* Zeile „Empfangen mit Hesperos DX · Ham Radio Watch“ unter der Galerie (abschaltbar).
= 1.4.0 =
* Rolle „SSTV-Melder“ (darf nur Bilder einsenden); unter Einstellungen → SSTV-Galerie → Zugang für die Pis je Pi einen Benutzer mit Anwendungspasswort anlegen.
* Liste der SSTV-Bilder: Spalte „Eingesandt von“ (Stationsname des Pi und Benutzer), Filter nach Station; Protokoll mit Station.
* Kurzcode station="…": nur Bilder eines Pi.
* Freigabe-Link für Hesperos DX auch bei Einsendungen eines SSTV-Melders; Links zeigen auf die Galerie ohne Filter.
= 1.3.1 =
* Galerie nie breiter als der Inhaltsbereich des Themes (auch wenn der Kurzcode außerhalb eines Inhaltsrahmens steht), am Handy mit Rand; „Größte Breite“ einstellbar.
= 1.3.0 =
* Anordnung einstellbar: Reihenfolge, Gruppierung (Tag, Quelle, Überflug, keine), Zeitzone, Filterknöpfe.
* Je Bild: Empfangszeit, Quelle und „hervorheben“ bearbeiten.
* Von Hand nachgereichte Bilder erkennbar, auf Wunsch immer als Entwurf.
* „Weitere Bilder laden“ erscheint nur noch, wenn es weitere Bilder gibt; beim Herunterscrollen wird von selbst nachgeladen.
= 1.2.0 =
* Seitenkopf wie die übrigen Seiten, Farben vom Theme, Zeiten in der Zeit der Station mit Kennung, Protokoll.
