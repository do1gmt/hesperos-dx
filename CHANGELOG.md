# Changelog

## 1.8.308 – 2027-01-01

- **Diagnostic package: packets of your own mesh nodes** (`mesh_own.json`, openHop on the HAT): what the HAT heard in the last 48
  hours from the nodes entered for the secret commands and what it sent to them, with time, kind, flood or fixed route, region,
  signal and path, and which repeater forwards which region. No contents, keys, positions or traffic of other nodes.
- **Log: sent push messages.** Every message that Telegram or ntfy accepted is now in the log with its title (never the text);
  until now only failures were. Failures have a readable name in the dashboard. Self-test 355.

## 1.8.307 – 2027-01-01

- **Beacons → Choose shortwave beacons:** the list is now grouped by country, alphabetically in the language of the dashboard, with
  the call signs in alphabetical order inside each country; the band stands in the line. Self-test 353 extended.

## 1.8.306 – 2027-01-01

- **WordPress plugin Hesperos DX Baken 1.8.0:** approximate distance for every beacon, in the tables and in the opened box. The
  plugin computes it from the locator the station shows on the website anyway, rounded to 10 km (50 km for a 4-digit locator); the
  Pi still sends neither distance nor bearing, and without a published locator none is shown.
- Plugin: frequencies are no longer rounded to whole kHz (3.5945 instead of 3.595 MHz), and a beacon on several bands shows all
  its frequencies. The plugin has to be uploaded again. Self-test 354.

## 1.8.305 – 2027-01-01

- **Beacons: choose shortwave beacons by ticking them** (Reception → Beacons → *Choose shortwave beacons*). 26 single beacons in
  Europe on 80, 40, 30 and 10 m – among them DK0WCY on 30 m and, close to southern Germany, DB0MFI, DL0IGI and DK0TEN on 10 m – with
  distance, power and the month in which they were last confirmed. A tick puts a beacon into the pool with frequency, locator,
  listening time and, where known, its time window; removing the tick takes it out again, measurements stay.
- Left out on purpose: beacons that transmit only for seconds every few minutes (HB9AW on 60 m), that were not confirmed in 2026,
  or whose neighbour is less than the search window away. Log: `beacon_hf`. Self-test 353.
- Fixed: the beacon pool rounded frequencies to whole kHz and stored them that way with the next change – a beacon on 144.4125 MHz
  was then listened to 500 Hz beside its frequency. Half kHz are kept now.

## 1.8.304 – 2027-01-01

- MeshCore: *last advert sent* follows every advert at once. For contacts of the companion it came from the contact list, which is
  only compared every 10 minutes, so *last heard* could be newer than the last advert.
- Fixed: false warning `watchdog_ping_failed` at every start of the web server – it checked itself before it was listening. A
  server that still does not answer after a minute is reported as before.
- `!log` answers with plain text instead of the short event names (the same texts as in the event log of the dashboard, German or
  English), e.g. *Warnung: Mesh: Verbindung weg*. Self-test 352.

## 1.8.303 – 2026-12-31

- Fixed: `!ping` and `!status` said *direct (no repeater)* for direct messages that came over a fixed route through repeaters.
  On a fixed route every repeater removes itself from the path, so the list is always empty at the Pi and the number of
  repeaters is unknown. The answer now says *fixed route*; *direct (no repeater)* remains for messages sent across the mesh
  (flood) that arrived without a repeater. Self-test 351.

## 1.8.302 – 2026-12-31

- **`!smar` now also reaches the room server on the HAT.** The command only looked for room servers on USB and answered "no room
  server on USB" after the move to the HAT. The one on the HAT comes first, `!smar name` picks another one.
- **Room server on the HAT: button *Send advert now*** (tab ⚙ Settings, *Adverts*) – a flood advert at once, without a restart of
  openHop. Command and button share the 10-minute lock.
- If it does not work, the answer says why: openHop not running, transmitting not allowed, or no room server at all.
- Log: `hat_room_advert`. Self-test 350.

## 1.8.301 – 2026-12-31

- **HAT: transmit power can be chosen** (System → Devices → HAT, *Transmit power*: 22, 20, 17, 14, 10 or 5 dBm). It applies to
  everything the HAT sends – repeater, bot and room server – and openHop restarts for it. An update does not change the value.
- **Fixed: HAT 12 dB too quiet after taking over from a node with a power amplifier.** A Heltec V4 reports 10 dBm and puts out
  about 22; the HAT has no amplifier and really sent 10. The gain is now counted for Heltec V4, Tracker V2, T096 and Station
  G2/G3. If you took over from one of these before, set the power once by hand.
- **Fixed: replies to a node that has moved got lost.** Direct messages kept going over the stored path. If the node's last
  message came across the mesh (flood), or the last message to it was not confirmed, the old path is now forgotten and the next
  message goes by flood. The log shows it as `path_reset`.
- Room server on the HAT: the member list names the bot and nodes known to Hesperos instead of *unknown*, and is no longer cut
  off on the phone.
- Region search: a repeater that does not answer this time keeps its last answer (up to 14 days, with its date). The HAT card
  always offers the region your companion sends with. Self-test 349.

## 1.8.300 – 2026-12-31

- **MeshCore watchlist: the notification now contains everything the node sent in its advert** – name, type, the node's time and
  how far its clock is off, position with locator, distance, direction and a map link, extra fields, public key – and how it
  arrived: time, SNR and RSSI, path with the names of the repeaters, sent across the mesh or to neighbours only, and the region
  (scope) by name if it is known. German or English like the dashboard; mail, Telegram and ntfy. The log keeps the one short line
  without position and key. If the node's raw packet is not available, the message stays one line as before.
- Fixed: no notification came when a watched node that is not in the companion's contacts had moved since its last advert.
- Every new advert of a known node can notify now, not only one per 10 minutes – the quiet time of the rule alone decides.
- The message names the right place in the dashboard (*Reception → MeshCore*). Self-test 348.

## 1.8.299 – 2026-12-30

- **Beacons: CW ident as proof (`CW ✓`).** Until now every signal of 6 dB or more on the frequency counted as the beacon if it does
  not send PI4. Now Hesperos goes on listening for up to 75 s when something is heard there and looks for the Morse pattern of the
  expected call sign – speed 6 to 30 wpm unknown, also with `/B` and with FSK keying. In simulations reliable from about 10 dB, no
  false hit in 660 disturbed recordings (noise, carrier, pulses, voice, FSK, CW contacts, other beacons); almost identical call
  signs are told apart by a counter-check. Not confirmed on the air yet.
- Dashboard and website (plugin 1.7.0): **CW ✓** after the call sign when it was decoded this month, a grey **CW** when a signal was
  heard but not the call sign – that may also be interference. The value itself stays. Details with how often decoded, speed and
  when last; the beacon list in the dashboard now also shows **PI4 ✓**. Earlier measurements have no mark, they were not checked.
- If a stronger foreign tone is next to the beacon, the level is now taken from the tone that carries the ident.
- CSV: new columns `cw_kennung;cw_wpm` (dashboard) and `cw_geprueft;cw_erkannt` (website). The log of a round lists how similar the
  idents were (`cw`). A round takes 45 s longer per heard CW beacon. Beacons that send only WSPR, FT8 or OPERA are not checked.
- Install the new plugin ZIP in WordPress. Self-test 347.

## 1.8.298 – 2026-12-30

- **Beacons, last 24 hours:** the details of a beacon show one bar per hour up to now, with the range and the current level against
  the seven days before – in the dashboard and on the website (plugin 1.6.0). In the tables an arrow shows whether a beacon is at
  least 3 dB stronger (↑) or weaker (↓) at the moment, or as usual (→): the last three measurements of twelve hours against the
  seven days before. A beacon that is hardly ever heard gets ↑ only with two of the three measurements, as a single one may be
  interference. The hour profile now says that it is the mean of the month.
- **Day table:** a second CSV button *↓ Day table* in the dashboard and on the website – beacons as rows, days 1 to 31 as columns,
  the daily mean in dB (empty = not measured, `-` = not heard; decimal comma in German).
- Install the new plugin ZIP in WordPress (dashboard: Settings → Website). Self-test 346.

## 1.8.297 – 2026-12-29

- **Beacons, daily means:** on phones with larger text the day numbers ran into the bars, on the website (plugin 1.5.3) and in the
  dashboard. Their height now follows the text size.

## 1.8.296 – 2026-12-29

- **Beacon details in the dashboard:** the daily means stand on the same month axis as on the website (1.8.295) – days 1 to 28…31, every
  bar above its day, days without a measurement empty, on a phone the numbers in two staggered lines.

## 1.8.295 – 2026-12-29

- **Beacons on the website (plugin 1.5.2):** the daily means of a beacon now stand on a month axis – days 1 to 31 below the bars (28 to
  31 depending on the month), every bar above its day. Until now the measured days were simply lined up from the left. Days without a
  measurement stay empty; on a phone the numbers are staggered in two lines so that all of them can be read. Install the new plugin
  ZIP in WordPress (dashboard: Settings → Website).
- Self-test 345.

## 1.8.294 – 2026-12-27

- **FT8/FT4 page** (Reception → FT8), step 1: reception only, nothing is transmitted. Pick FT8 or FT4 and a band – Hesperos tunes the
  radio or the stick to USB on the right frequency and shows after every slot who was heard: SNR, message, country, distance and
  direction, audio offset and time offset, CQ calls highlighted, *new entity / new on band* with Wavelog, filters *All / CQ only /
  New for the logbook / To me*. Waterfall 0–3000 Hz with the start of each slot. The page says whether the clock is synchronised and
  how far off the stations are on average. No sound is needed: it keeps running while the page is open and 15 min after that.
  Scans wait meanwhile, a satellite pass interrupts and the page continues afterwards.
- **Second decoder:** on this page *jt9* from the package `wsjtx` runs after ft8_lib and adds what it finds in addition (38 real
  recordings: 694 → 1015 messages). It measures how long the Pi takes and picks the faster or the more thorough level, or pauses.
  The update installs the package (not on Pis that only record satellites, not with less than 1 GB free); without it everything
  works with ft8_lib as before.
- **Fixed: Live lost about every second FT8/FT4 slot.** The audio arrives in blocks with slightly varying timing; as soon as a slot
  was even one sample longer than 15 s, ft8_lib returned nothing. This also affected the continuous watch, the stations list and
  PSK Reporter. Scans were not affected.
- The time offset of ft8_lib is now given as in WSJT-X (it was 0.66 s too high, also in the network output); the SNR is measured
  over exactly the transmission.
- Log: `ft8_start`, `jt9_installed`, `jt9_missing`. Self-test 344.

## 1.8.293 – 2026-12-26

- **Repeater on the HAT: choose the regions it passes on** (System → Devices & network → HAT, *Regions the repeater passes on*).
  Without any region openHop drops every flood packet that carries one, and Hesperos never set any – the repeater only passed
  on packets without a region. Tick them from the regions the repeaters nearby pass on (found by the search under Reception →
  MeshCore → ⚙ Settings → *Region (scope)*). It applies within a minute, openHop does not restart. Packets without a region are
  passed on as before; the repeater's own adverts still go out without a region. Nothing is ticked by itself. Log: `lora_regions`.
- openHop writes "last used" to its database for every packet of a ticked region and rebuilds its region table each time; the
  start script now lets that through once per hour and region. openHop restarts once with this update.
- If openHop does not run with a changed start script, the old script comes back too, not only the old service file.
- Self-test 343; 339 extended.

## 1.8.292 – 2026-12-26

- **MeshCore region list on the phone:** the table under *Region (scope)* ran out of the card on the right and made the whole
  page wider than the screen, so everything could be pushed sideways. It now stays in the card and wraps.
- A repeater without a region of its own is shown in plain words, *no region – only packets without a region*, instead of
  "– + without region".
- Self-test 314 extended.

## 1.8.291 – 2026-12-23

- **New card *Sporadic E & aurora*** (Reception → Radio weather & contests) instead of the small line in the radio weather:
  per band 6, 4 and 2 m the rating with a bar showing how close the measured value (foEs over Germany) is to the opening
  threshold (10, 14, 29 MHz); aurora with Kp and the northern lights over northern Europe. From afu.tools, no extra request.
- **New card *Tropo*:** extended range on 2 m, 70 cm and 23 cm for now and the next 48 hours, with the periods and the height
  of the layer. afu.tools has nothing on this, so Hesperos works it out itself: temperature and humidity at several heights
  from Open-Meteo (DWD ICON model, free, no key), from them the refractivity (ITU-R P.453) and its steepest gradient in the
  lowest 2 km. Grades: slightly raised from −79 N/km, raised from −110, strong (duct) from −157; normal is about −40. It is an
  estimate, not a measurement. Off by default, switched on in the card; only the grid square (4 characters) is sent. Fetched
  every 3 hours. Log: `tropo_set`, `tropo_fetched`, `tropo_failed`.
- Self-test 342; 126 adjusted.

## 1.8.290 – 2026-12-23

- **Radio weather: the line with sporadic E and aurora disappeared, together with the sources, as soon as aurora was
  possible.** afu.tools then sends a text such as "hohe Breiten" (high latitudes) instead of good/fair/poor/closed, and the
  card stopped there. Unknown words are now shown as they come; the same for sporadic E, where they were dropped before.
- English: the sentence about the conditions no longer disappears when it mentions aurora.
- Self-test 341.

## 1.8.289 – 2026-12-23

- Examples in the documentation and the data of the self-test use a neutral location (Munich) throughout. Nothing changes in the
  program itself.

## 1.8.288 – 2026-12-23

- **Phone header with a large system font:** the status was still cut off ("Rea…") when Android enlarges the text. If it does
  not fit, first version and lettering shrink, then the lettering goes; the logo stays and the status is readable in full.
- **Empty strips above and below the page** in browsers that report room for the status and navigation bar but do not draw
  the page behind them (seen with DuckDuckGo): Hesperos recognises this by the screen size and leaves the strips out.
- **Phone and tablet, order of the cards:** *Decodes from the scan* stood above the scan card and *Satellite priorities*
  above the passes. Now: scan, decodes, bands … and passes first, priorities after them.
- Jump bar on the phone in the font of the page; start and end time in the SSTV pool no longer cut off with AM/PM; the hint
  about passes names the right place for the priorities; English: *Kind of card* (was *Map*), *Satellites* in the antenna hint.
- **Documentation:** new pictures of scan, SSTV, beacons, devices, stations, one station in detail, settings and phone.
  Distances from the station are covered in all of them, in the older MeshCore pictures too – several distances to known
  places give the location away. New paragraph on the openHop start.
- Self-test 340; 116 and 135 adjusted.

## 1.8.287 – 2026-12-23

- **openHop on the HAT writes about half as much to the SD card.** Measured with its own database code: of roughly 39 MB per
  hour, 14 came from a network traffic counter booked every 10 s (not used by Hesperos, no switch in openHop) and 5 from the
  noise value stored every 30 s. Hesperos now starts openHop through a small script that leaves the counter off and stores the
  noise value every 5 minutes; the displayed value comes from memory and stays as fresh as before. openHop itself is not
  changed; if a later version no longer fits, it starts normally without the saving. The update switches over with one
  restart of openHop and goes back to the old start if the service does not stay up.
- **Beacons page:** refreshes itself every minute while open (before only during a round, so the plan could be stale). The
  plan says *This round* or *Next round* and what comes after; for each band the time of the last measurement is shown.
- Self-test 339; 295 and 334 adjusted.

## 1.8.286 – 2026-12-23

All pages were checked at eight sizes from 360 to 1180 px (phone and tablet, upright and sideways) with filled cards.

- **Header never wider than the screen.** Up to 640 px this was solved long ago; between 641 and about 850 px (tablet
  upright, phone sideways) version and station name pushed the page wider than the screen, by up to 260 px with an update
  or notice counter showing. Now version and name shorten first at every width, and the status stays readable (on phones
  it often read only "R…").
- **Overview on the phone:** the card *Decodes / Next passes* took only half the width.
- **Tables on tablets and phones:** the button *no interference* was behind the edge; times and descriptions wrap now.
  The antenna list becomes one labelled block per antenna in narrow cards, so the name can be read while typing.
- **Card handles** no longer cover band filters, the *Live* button or the next pass; tick boxes stay beside their text;
  the state of fold-out sections is always at the right edge; callsigns in *Heard stations* look like links, not like
  plain browser buttons.
- **Touch:** larger targets for ⓘ, 🛰, reply, the jump bar, log lines and file fields (only on touch screens).
- **Log:** 27 events that showed only their short name (`pass_interrupted`, `station_renamed`, `eibi_updated` …) have a
  readable text now; the self-test finds such gaps. Opened entries use the full width on the phone.
- Self-test 338; 101 stricter.

## 1.8.285 – 2026-12-23

- **No empty scans with only *Satellites* selected.** Passes are recorded by the scheduler on its own; the band scan still
  started at every interval, searched 0 frequencies and finished after about 15 s. Now it does not start; *Next scan* says
  *not needed – satellites only*, the interval hint and *Scan now* (also `!scan`) explain why. A schedule with only
  *Satellites* no longer interrupts Live for an empty scan. Selecting another band starts the scans again right away.
- **Fixed: false warning "pass interrupted".** After a recording a separate process does the evaluation; the
  clean-up (every 15 min) still looked for the recording process and, if it ran in these seconds, logged the pass as interrupted although it
  finished normally. The evaluation now registers its own process; really interrupted recordings are reported as before.
- Self-test 337.

## 1.8.284 – 2026-12-23

- **Radio weather is always there.** Without an afu.tools key, or with the radio weather switched off, the whole tab *Reception
  → Radio weather & contests* was missing without a word. Now tab and card stay; in place of the empty block the card says
  what is missing – no key, switched off, fetch failed, being fetched – with the matching button (enter the key, switch on
  right there). After switching on the data appear by themselves.
- **Hidden tabs are explained:** *Settings → Access & view → Operation & view → Hidden tabs* lists sub-tabs that are not shown (*Logbook* without
  Wavelog QSOs, *MeshCore* without a device), says why and leads to the matching setting. They still appear by themselves.
- Fixed: the *Parks & summits* card stopped with an error if its data arrived before the settings (slow start of the page).
- Self-test 336; 126 adjusted.

## 1.8.283 – 2026-12-23

- **Fewer writes to the SD card: beacons page.** Every request opened and closed the beacon database, and SQLite created
  and deleted its companion files each time – about 0.1 MB written per request although it only reads, every 5 s while a
  round runs and the page is open. The web server now keeps one resting connection open, as for the main database since
  1.8.28; measured: nothing written any more. Backups and restores are not affected.
- **openHop on the HAT is asked only after a start.** To send an advert shortly after openHop starts, the web server asked
  the root helper every minute, all day: 1440 calls with three lines each in the system journal. Now it looks at the
  running time of the service itself (without root) and calls the helper only in the first half hour after a start and
  only until the advert is out. The advert behaves as before.
- Self-test 335; 291 adjusted.

## 1.8.282 – 2026-12-23

- **Reception → *Events* is now called *Radio weather & contests*** (German *Funkwetter & Contests*). The SSTV events moved
  to *SSTV* in 1.8.251; what is left are radio weather, contests and DX activities, and the old name did not say so.
  Place and content are unchanged.
- **Phone:** the selected sub-tab is scrolled fully into view; before, one at the edge of the bar stayed half hidden.

## 1.8.281 – 2026-12-23

- **Beacon round: the NCDXF bands take turns.** All five bands in one go kept the stick busy for 16 minutes per round. New
  setting *Bands per round* (default 2, a good 6 minutes; 1, 3 or all at once): the bands that have waited longest come
  first and each one gets its turn equally often. The page shows how often each band is measured and which come next.
  After a stopped round a band counts only if at least half of it was measured; your own beacons are measured in every
  round as before. The order is kept in `data/beacon_turn.json`.
- ***Run a round now* starts on the next 10-second slot** instead of waiting for the 3-minute step (up to 3 minutes).
- **Log without routine noise:** "sent to the website" (MeshCore, map) and "DX spots fetched" were about 40 % of all
  entries. The first one after a start or an error is still written, then one line per hour with how often and the sums.
  The log and the diagnostic package (last 5 MB) reach further back.
- Self-test 334; 294 adjusted.

## 1.8.280 – 2026-12-22

- **Scan with the stick: 12, 11 and 10 m through the tuner.** The scan sent the whole block from 160 to 10 m through
  direct sampling. That ends at 28.8 MHz, so the upper half of 10 m – FM simplex, repeaters, satellites at 29 MHz – was
  missing, and there was no gain. Now direct sampling is used only below 24 MHz (as in Live and the beacon round); above,
  the tuner receives with the stick's gain setting. 10 m is scanned up to 29.7 MHz and takes about twice as long; choose
  segments under *Bands & modes* to shorten it. 160–15 m, the PMSDR and the Blog V4/V4L are unchanged.
- **FM on shortwave is one hit per channel** (CB, 10 m – stick and PMSDR): one FM transmission shows many peaks, each
  became a hit of its own. They are now combined and moved to the channel (frequency from the band plan or 10-kHz steps).
- **Fix:** the log entry *band search started* showed 7 tunings for every band; now the real number, and for the stick
  the way (`direct` or `tuner`).
- Website: an SSTV image from 10 m no longer says *direct sampling*.
- Self-test 333; 20 and 111 adjusted.

## 1.8.279 – 2026-12-22

- **Fix: SSTV frequency pool skipped shortwave when the PMSDR was plugged in but set to *none* (no antenna).** The pool
  waited for the PMSDR, which stays out in that case, and silently left out all frequencies below 24 MHz. Now a PMSDR
  without antenna counts as not plugged in here too, and the stick takes over shortwave when the common receiver rule
  says so (not next to a radio that Live is using). A new antenna assignment applies to the pool at once.
- **Fix: error messages stayed German in the English dashboard.** With "Error:" in front, 157 messages that had a
  translation were not looked up; another 142 had none. Both done; reasons and errors in the log are translated too,
  callsigns and names are not.
- **Beacon database:** a newly created one is marked as clean, so the one-time clean-up of 1.8.278 can never touch good
  measurements in it, for example after restoring a backup to a new card.
- Self-test 332 (also checks that every fixed error message has an English text); 331 adjusted.

## 1.8.278 – 2026-12-22

- **Old NCDXF measurements are deleted once.** Everything measured before 1.8.277 counted any signal that went on and off
  as the beacon; real beacons and ghosts cannot be told apart in it. The update removes these measurements and their
  daily means shortly after the start and sends the affected months to the website again. Measurements since 1.8.277 and
  all beacons of your own list stay. An older backup restored later is cleaned up as well.
- Logged: `beacon_purged_old` with number and months.
- Self-test 331.

## 1.8.277 – 2026-12-22

- **NCDXF beacons are recognised by their Morse callsign.** Until now *any* signal that went on and off in the window
  counted as the beacon whose turn it was – FT8, RTTY, someone else's CW, a power supply. That is why the round "heard"
  beacons that are off the air, with the stick just as with the radio. Now the round looks for the exact pattern of the
  expected beacon (callsign with 54 ms per dot, pause, first long dash, starting with the 10-s slot) and compares it
  with the other callsigns. In simulations 0 of 4000 foreign signals passed (the old measurement counted 71–100 % of
  the keyed ones); weak beacons are found about as often as before with fading and more often without (6 dB: 99 % instead
  of 41 %). Tested with simulated signals only.
- **The stick measures 20, 17 and 15 m again.** It was shut out in 1.8.270 because of those ghost beacons; the fault was
  the measurement, not the stick. A band is no longer discarded because a beacon listed as off the air was "heard":
  recognised by its callsign means it is back, and the log says so.
- **One rule for scan, Live and beacons – which receiver listens where.** One receiver connected: it does everything it
  can, whatever antenna is on it. PMSDR and stick: the one whose antenna is made for the frequency; without that
  information the PMSDR below 30 MHz and the stick above. The radio comes first below 30 MHz where it is ticked. So
  12 and 10 m go with the shortwave antenna too (before: always the stick).
- **Antenna per receiver** under *System → Devices → Antennas*: set once which antenna is on the stick and which on the
  PMSDR – or *none*, then the PMSDR is left out. The line below says who listens to what and whether the antenna fits.
  Names on hits, decodes, passes and beacons follow it. The beacon plan warns when the antenna is not made for a band.
- **Scan: device *Automatic*** (new default, set once by the update): with PMSDR and stick, one run scans both, each band
  with the matching receiver; with only one of them nothing changes. A fixed choice is still possible.
- Logged: `beacon_round_done` now with the four best matches (similarity, time offset) and the number of foreign signals;
  `beacon_back`, `antenna_attached`, `device_auto_set`.
- Pool beacons (your own list) are measured as before: any signal from 6 dB, except PI4 beacons, which are decoded.
- Tool `devtools/beacon_pattern_test.py`. Self-tests 329 and 330; 294, 295, 319, 322, 324, 326 and 327 adjusted.

## 1.8.276 – 2026-12-22

- **Fix: PMSDR not found when its sound card was still set as the radio's.** The UCA202 stood as sound card in the radio
  setup (with *Test without a radio* and *set up* off); the rule "the radio's card is never the PMSDR's" then hid it and
  the PMSDR counted as not plugged in. Now only a radio that is set up and real (not the Hamlib dummy) holds its card.
- **Fix: the beacon round used the Hamlib dummy as radio** (and a radio that is not set up): the dummy cannot tune, so
  the part ended with "Radio does not follow: reports 145.0000 MHz". Now the round takes the radio only when *Radio set
  up* is ticked and it is a real model; otherwise 20/17/15 m go to the PMSDR (reason in the plan). The note under the
  beacon plan names the *Radio set up* tick.
- Self-tests 294, 295, 327 and 328 adjusted.

## 1.8.275 – 2026-12-22

- **Radio set up under System → Devices.** New card *Radio* under *System → Devices & network*: *Radio set up*, model,
  CAT port, speed, sound card and receive level moved here from *Send SSTV* – Live and the beacon round use them too.
  The card shows the state (*connected* or the reason). *Send SSTV* keeps everything about transmitting and shows a
  line with the radio's state and a button to the card; the note under the beacon plan leads there as well.
- **Allow transmitting is a tick of its own** in *Send SSTV* (before one tick "set up – allow transmitting" did both).
  An existing setting keeps transmitting allowed.
- **Check connection:** asks the radio via CAT (frequency, mode, power) and listens 1 s to its sound card (peak and mean
  in dBFS, note when too loud or almost silent). **Find speed:** tries the speeds and saves the first one that works.
- **All Hamlib radios** to choose from (list from `rigctl -l`, cached per Hamlib version); FT-450/FT-450D first, the
  others marked *not tried*. Speeds now 4800–115200 Bd.
- **CAT port by name** (e.g. "Silicon Labs CP2102 (ttyUSB0)"), stored as its fixed path under `/dev/serial/by-id` – it
  stays right after replugging.
- **Sound card suggested** when it sits in the same USB cable as the CAT port (radios with built-in USB audio such as
  IC-7300, IC-705, FTDX10); a USB hub with further devices does not count.
- **Beacon round may use the radio** – new tick; off, 20/17/15 m go to the PMSDR (or a stick with upconverter).
- **PMSDR area under System → Devices:** board, sound card (Aureon/UCA202) and control program at a glance, *USB and LSB
  swapped* (swap I/Q) and frequency correction (ppm) without editing `config/scanner.json`.
- Logged: `trx_checked`, `trx_baud_search`, `pmsdr_set`; `trx_set` now with transmit, beacon and Live ticks and speed.
- Self-test 328; 245, 278, 282, 283, 284, 285, 295, 307 and 324 adjusted.

## 1.8.274 – 2026-12-22

- **Beacon round with the PMSDR.** When no radio is ready, the PMSDR now measures below 24 MHz – 20, 17 and 15 m of
  the NCDXF network and pool beacons (without a stick up to 55 MHz). It is a real shortwave receiver with band filters,
  so the round runs on the SDRs alone: stick for 12/10 m and VHF/UHF, PMSDR for shortwave, no radio needed. Priority
  below 24 MHz: radio, PMSDR, stick with upconverter. Order of a round: stick, PMSDR, radio. Live, the continuous watch
  and the background search on the PMSDR pause for its part (satellite passes do not interrupt it); overload of its
  sound card discards the affected measurements. Plan and status show *(PMSDR)*, reasons when it is missing ("PMSDR
  not plugged in", "PMSDR sound card missing", "PMSDR control is not running"). CSV column *empfaenger* "PMSDR".
- **Behringer UCA202/UCA222 as the PMSDR's sound card** (stereo line input, PCM2902) besides the TerraTec Aureon –
  found without settings. The same chip in a radio ("USB Audio CODEC") is never taken: the card set up for the radio
  is skipped. Texts about a missing card name both.
- **Website plugin 1.5.1:** the PMSDR appears as receiver in the station card.
- Docs: PMSDR cabling (stereo line input, no microphone input), beacon receivers in the README.
- Self-test 327.

## 1.8.273 – 2026-12-22

- **RTL-SDR Blog V4 and V4L supported.** Both have a built-in upconverter for shortwave. Hesperos DX recognises the
  V4 (tuner R828D) and the new V4L (product "Blog V4L"; its R828S tuner reports itself as R820T) and no longer uses
  direct sampling for them: no mirror signals around 14.4 MHz, and the normal gain setting applies on shortwave too –
  in Live, the HF scan with the stick and the beacon round. With such a stick the beacon round measures 20/17/15 m
  with the stick as well (*(Stick)* in the plan) when no radio is ready; the radio keeps priority. Direct sampling
  (NESDR SMArt v5, Blog V3) stays off for beacons.
- **Driver check and build script.** The `rtl-sdr` package of Raspberry Pi OS does not know these sticks yet. Hesperos
  DX checks whether the loaded driver knows them (identifier in the library, cached per library state) and shows the
  notice *HF needs a newer driver* with the command `sudo bash bin/build_rtlsdr_blog.sh`: it builds the RTL-SDR Blog
  driver once into `/usr/local`, loads it in front of the package's library and keeps the package (`--remove` goes
  back). The stick list under *System → Devices* shows "shortwave via the built-in upconverter" or the missing
  driver; the old warning about the V4 only appears while the driver is missing.
- **Fix:** with such a stick the notice *Driver without direct sampling* could appear although it does not need it.
- **README: hardware recommendation** (*Which stick?*): Blog V4/V4L vs. direct-sampling sticks, driver note, second
  stick for VHF/UHF, the radio as the most accurate beacon receiver.
- Self-test 326.

## 1.8.272 – 2026-12-22

- **Beacons: note on connecting the radio.** When 20, 17 and 15 m are left out because the radio is not connected or
  not set up, a note under the round plan says how to connect it (CAT cable and sound card, then model, CAT port and
  sound card under Reception → SSTV → *Send SSTV (radio)*; *Allow transmitting* is not needed) and what to set on the
  radio (AGC off or slow, squelch off, preamp as needed; Hesperos sets USB 700 Hz below the beacon), with a button that
  goes there. German and English.
- **Fix: radio kept DATA mode switched off.** Every retune sent "USB" along with the frequency, so a radio in DATA
  (Hamlib PKTUSB) dropped out of it – in the beacon round and in Live through the radio. Now the mode is read first; if
  the sideband already fits (USB or DATA-USB, LSB or DATA-LSB, FM …), only the frequency is set. Restoring the radio
  after the round puts DATA back too.
- **Fix: beacon round measured on the wrong frequency when the radio did not retune.** Retuning ran in a thread of the
  round and an error vanished there. Now the first band is tuned beforehand and read back – if the radio does not
  follow, its part ends with the reason ("Radio does not follow: reports … instead of …"); every band is read back,
  a band without the right frequency is discarded and logged (`beacon_tune_failed`).
- Self-tests 324 and 325; 279 and 294 adjusted.

## 1.8.271 – 2026-12-22

- **Fix: notice "Stick delivers no data" stayed for days.** Only the Live session that raised it could clear it; when
  the pool was restarted meanwhile (new session), nobody did – the notice from 19 December stood until today although
  the stick has delivered data all the time since. Now any session of the same receiver clears an open notice once it
  has had 30 s of data in a row (once per session; another receiver does not clear it).
- Self-test 323.

## 1.8.270 – 2026-12-22

- **Beacon round: shortwave with the stick switched off again.** The direct sampling of 1.8.267 "heard" beacons that are
  off the air (4U1UN, VE8AT, VR2B, 5Z4B up to 30 dB) – mirror images around 14.4 MHz and overload, with no filter in
  front of the converter. Below 24 MHz only the radio again. The stick's measurements below 24 MHz are deleted once
  after the update (daily means recomputed, website sent again; log `beacon_purged`).
- **Plausibility check:** if a measurement "hears" a beacon that NCDXF lists as off the air, the whole band of that
  pass is discarded and logged (`beacon_band_rejected`) – on the stick and on the radio.
- **Website:** pool beacons switched off on the Pi and never heard in the month are no longer sent (nor never-heard
  beacons that left the pool), so a Pi does not show a table of "0/24".
- Self-test 322; 298 and 319 adjusted.

## 1.8.269 – 2026-12-22

- **Beacon plugin 1.5.0: all stations side by side.** With several Pis the beacon page showed one station at a time –
  the one that sent last – and the others only after tapping their profile at the top (so the shortwave beacons of
  one Pi only appeared after a click). Now every station is shown at once, side by side (stacked on a phone), each with
  its own tables, timestamp and CSV button; the profiles jump to their station. Fixed order: the default station from
  *Settings → Beacons → First station*, then by name. The chosen month applies to all; a station without measurements
  in it says so. `station="…"` in the shortcode still shows only that one. New template `templates/stations.php`.
  Update the plugin in WordPress (ZIP from the dashboard as before).
- Self-test 321 (page script with two stations, files); 298 adjusted to the new page.

## 1.8.268 – 2026-12-22

- **Fix: beacon round took nearly twice as long as shown.** After each band the stick waited for the next full 3-minute
  step of the NCDXF network, so every further band cost almost 3 minutes extra (five bands: about 30 min instead of the
  15 shown). Every 3-minute window starting on any 10-second slot contains all 18 beacons once, so further bands – and
  the radio's part after the stick – now start on the next slot. The estimate in the plan matches again.
- **Fix: afu.tools parks & summits** asked for 1000 references; afu.tools allows at most 500 (its reason, now in the log
  since 1.8.266: "limit: Input should be less than or equal to 500"). Now 500.
- Self-test 320 (slots, start of the second band, estimate, limit=500); 295 adjusted to the new estimate.

## 1.8.267 – 2026-12-22

- **Beacon round: shortwave with the stick.** Without a radio ready, a stick that can do shortwave by direct sampling
  now takes 20, 17 and 15 m of the NCDXF network and pool beacons below 24 MHz (before they were simply left out). The
  radio keeps priority when it is connected. rtl_sdr runs with the driver's direct-sampling switch and without gain.
- **Overload:** in direct sampling every raw block counts the samples at the limit of the converter; a measurement with
  more than 2 % at the limit during its window is discarded and logged (`beacon_overload`), not stored with a wrong value.
- The round plan names it ("NCDXF 20 m, 17 m, 15 m (stick, direct sampling)"), and the text at the tick box says when
  the stick takes over.
- Self-test 319 (who hears what, direct-sampling switches, overload per window, plan text, German and English).

## 1.8.266 – 2026-12-22

- **Fix: afu.tools asked again every 15 minutes after an error.** Parks & summits and repeaters only waited before the
  next try when there was an earlier successful fetch with the same locator and radius; without one, every pass asked
  again (seen with a 422 for parks & summits). The last try now counts with its own locator and radius.
- **afu.tools errors with a reason:** the log shows the reason from afu.tools' answer (`error`, `message` or `detail`),
  not only the code. A 422 (request not acceptable) waits a day or until locator/radius change; other errors an hour.
- Self-test 318 (reasons, pacing for parks & summits and repeaters, 422 against other errors, success clears the error).

## 1.8.265 – 2026-12-22

- **Fix: beacon round with a radio that is not connected.** The round only checked that CAT port and sound card were
  set up, not that they are there; with the radio unplugged every round failed after the stick part with "sound card of
  the radio delivers nothing" (every hour, warning in the log). Now the bands below 24 MHz are left out with "Radio not
  connected (CAT port or sound card missing)", shown in the plan like any other reason.
- Self-test 295 extended (port missing, sound card missing, model without CAT, plan without the radio's bands).

## 1.8.264 – 2026-12-21

- **Stick through rtl_tcp for the frequency pool and the background search:** the stick is opened once by `rtl_tcp`
  and retuned by a short command instead of stopping and starting `rtl_sdr` for every frequency – no gap from the
  restart, no opening and closing on USB every few seconds, fewer hanging sticks. 0.6 s after each switch are skipped
  (old samples in the buffer). The automatic gain sets its steps by command too. `rtl_tcp` listens on 127.0.0.1 only.
  Crossing 24 MHz (direct sampling), FM broadcast, a seek and tuning by hand still restart. Without `rtl_tcp` or if it
  cannot open the stick: `rtl_sdr` as before, log `live_tcp_failed`.
- Self-test 317 with a stand-in `devtools/fakebin/rtl_tcp` that speaks the protocol.

## 1.8.263 – 2026-12-21

- **Documentation: new screenshots.** Replaced: scan, Live, hits, log, satellites, system, stations (now with the
  MeshCore map), MeshCore companion (adverts) and SSTV (the whole SSTV page). New: overview, radio weather and contests,
  beacons, logbook with propagation and awards, broadcast and interference lines, devices and network with the HAT,
  maintenance with the backup, and the website pages LoRa Monitor, Mesh Map and beacons (in `docs/wordpress.md`).
  Network names, addresses, the backup server and the exact locator are blacked out; every picture under 400 KB.

## 1.8.262 – 2026-12-21

- **Fix: a contact could not be removed** when the Pi no longer knew its node (not heard for a long time): the card
  only said "Node unknown" and the request was refused. Now the card says "Node unknown – not heard for a long time"
  and still offers *★ Remove from my contacts*; changing the note works too. Adding a contact still needs a known node.
- **Fix: the period of the 📡 Range tab** (24 hours, 7 or 30 days) was not remembered; now it is, in the browser and
  in the view profile on the Pi like the other choices.
- Self-test 316 (route with an unknown node, card and button in German and English, period kept after reload).

## 1.8.261 – 2026-12-21

- **WordPress plugin "DO1GMT LoRa Monitor" now in the repository** (`share/wordpress/do1gmt-lora-monitor`) and in the
  self-test. **Version 0.10.3:** text packets with one of the answer bot's secret commands (`!mesh`, `!sys` …, also
  with the sender in front like `DO1GMT: !mesh`) are not stored any more, from the Pi or over MQTT, and the ones already
  stored are no longer shown in the packet list, the live update and the stats bar, nor counted. Nothing is deleted;
  the backend diagnostics still show everything. `!ping` and other normal text stay visible.
- Self-test 315 (command list the same as the bot's, recognition, importer, the queries of the page and the SQL
  pattern).

## 1.8.260 – 2026-12-21

- **Secret commands off the website:** a channel message that is one of the answer bot's secret commands (`!mesh`,
  `!sys`, `!reboot` …), sent or received, no longer goes to the LoRa Monitor. They only work as direct messages anyway
  (those never go to the website), but typed into a public channel they showed up there. `!ping` and other normal
  commands are unchanged.
- **Region list shorter:** under *Region (scope)* only the 12 repeaters asked last are listed, newest first, with
  *x older queries not shown* below; the region choice still uses all answers of the last 14 days.
- Self-test 314.

## 1.8.259 – 2026-12-21

- **Room server on the HAT: tab *Members*** (between *Notice board* and *⚙ Settings*, only to look at). It lists every
  node in the room's access list and board sync from openHop: name (or *unknown*), key prefix, role, last login, last
  activity, open posts and delivery failures; the Pi's own bot is marked *this Pi (bot)*, nodes that never logged in
  are greyed out, and the tab says how many are active. The root helper (`lora-room members`) hands out only the key
  prefix, never the full key or a password; the list is read only while the tab is open. Managing members stays in the
  room server's user administration.
- Self-test 313.

## 1.8.258 – 2026-12-21

- **PI4 state on the website (beacons plugin 1.4.0):** the Pi sends the state messages of a PI4 beacon (code and time,
  up to 5, newest first). The plugin shows **⚠** after the call sign of such a beacon (tooltip with message and time),
  a note below the tables, the messages in the details and the newest one in the CSV column `pi4_zustand`; unknown
  codes are dropped. Older plugins ignore the field.
- **Shut down Pi on the rescue page** too, next to *Restart Pi*, with the same confirmation; refused while the radio
  is transmitting, locked without the sudo rule. After switching on, the notice says it was shut down from the rescue
  page (from the dashboard as before).
- Self-test 312; 309 and 310 follow the new CSV column and the start notice.

## 1.8.257 – 2026-12-21

- **PI4: locator and state messages.** Besides the call sign the Pi now also searches for the beacon's locator from
  the pool (` /JO55WM`) – a find counts as decoded (*PI4 ✓*, also on the website), the details say how many came from
  the locator – and for the six alarm and state messages of the OZ2M specification (`/_UNLOCK`, `/_VCOULK`, `/_GPSERR`,
  `/_ERROR_`, `/_PROTEC`, `/_INTRUD`; `_` = space). A state message counts as heard, not as decoded, and is shown in the
  details with ⚠ and the time, logged as `beacon_pi4_status` (no notification) and written to the new CSV column
  `pi4_nachricht`. Same search method as for the call sign (no blind decoding); in 60 noise minutes, with a call sign
  below the limit, a foreign locator or a strong foreign beacon nothing is reported. Measured values and the QMessage
  are not searched for.
- Database: column `pi4_msg` (added by itself).
- Self-test 311; 294, 295 and 308 follow the new CSV column, 308 also checks the locator count and the state line in
  the details.

## 1.8.256 – 2026-12-21

- **MeshCore commands without waiting:** a command from the dashboard (sending, reading, settings) now reaches the node
  at once. Before, the reading thread looked for new commands only between its 1-second waits for data from the node,
  so every click waited up to a second (about 0.6 s on average). A wake-up pipe now wakes the thread when a command
  arrives; only the main loop waits on it, requests that wait for the node's answer are unchanged.
- **Shut down Pi** under *System → State → Services*, next to *Restart Pi*, with a confirmation: the Pi switches off
  and only comes back on at the Pi itself (power supply out and in, or the power button of a Pi 5). Refused while the
  radio is transmitting or the SSTV automatic mode runs. The next start counts as planned – no hold as after a power
  cut – and the notice says the Pi was shut down from the dashboard. The sudo rule gets `systemctl poweroff` (set up by
  the update; until then the button stays locked with a hint). Log `shutdown_requested`.
- Self-test 310.

## 1.8.255 – 2026-12-21

- **PI4 result on the website (beacons plugin 1.3.0):** the Pi now sends for PI4 beacons the mode and per band how
  often the call sign was decoded (PI4 minutes, decoded, best PI4 value, last decoded – no time or carrier offset).
  The plugin shows **PI4 ✓** after the call sign in the pool table when the call sign was decoded that month,
  otherwise a grey **PI4**, with a note below the tables; the details say *decoded in x of y minutes*, the best value
  and when, and the month CSV gets `pi4_minuten`, `pi4_erkannt`, `pi4_bester_db`. Older plugins ignore the new fields.
- Self-test 309; 298 and 304 accept the new CSV columns and a newer plugin version; 135 sets a phone-width screen
  itself (newer jsdom versions know `matchMedia` and report 1024 px, so the phone test ran as on a PC); 283 opens Reception → SSTV before it expects the focus in the
  confirm field (newer jsdom, like a browser, does not focus into a hidden page).

## 1.8.254 – 2026-12-21

- **PI4 beacons in the beacon pool:** *PI4* is a choice in the listening-time column (beacons the IARU list marks as PI4
  get it by themselves, also existing entries). The round hears such a beacon for one whole minute from the full minute
  (another beacon fills the wait if it fits), measures the level only in the CW and carrier part, the carrier offset to a
  fraction of a hertz, and searches the PI4 part for the tone sequence of the beacon's call sign (new `bin/pi4.py`,
  built after the OZ2M specification and checked against its OZ7IGY example; finds the beacon down to about −25 dB in
  2.5 kHz, never in noise, for a wrong call sign or strong foreign PI4 signals). Heard: carrier 6 dB above the noise or
  tone sequence found. Details: PI4 line (found x of y, best, last) and per measurement PI4 level and exact offset.
  Database and CSV get PI4 level, time offset and carrier offset.
- **Stick according to the PI4 beacons:** median carrier offset of the last 7 days in ppm on the Beacons card, with the
  frequency correction it would take (display only).
- Self-test 308; 294, 295 and 297 follow the new fields.

## 1.8.253 – 2026-12-21

- **SSTV frequency pool and Send SSTV (radio) moved under Reception → SSTV** as their own cards (below the SSTV
  images); *Live listening* is shorter and says where they went. On top of the SSTV page a narrow **Live line** shows
  what Live is doing (frequency, mode, level/SNR) with ■ Stop and → Live, so transmitting or watching the pool needs no
  switching. Both cards load when opened and only ask the Pi while open (or while sending / while the pool runs).
  *↩ Reply* on a Live image opens the reply card under SSTV.
- Self-test 307; 282 opens the SSTV page first.

## 1.8.252 – 2026-12-21

- **Callsign of the other station on the website (SSTV gallery 1.6.0):** the callsign entered for the listeners log
  goes along with every upload as its own field (always the current one). If the image is already on the site when
  the callsign is entered, changed or removed, the Pi sends it afterwards through the new interface `/call`
  (`data/publish_calls.json`; an older gallery keeps it waiting and is retried every 6 h, an image deleted on the site
  drops it). The gallery shows it large and separately **below the image** (default), **above** or not at all
  (*Settings → SSTV gallery → Arrangement*), on the thumbnail and in the lightbox; it can also be edited in WordPress
  and appears in the list of SSTV images.
- Self-test 306 (Pi with a simulated gallery, plugin 1.6.0 with a simulated WordPress, gallery display in jsdom);
  the APRS check in 235 waits up to 5 s for the packet under load.

## 1.8.251 – 2026-12-21

- **New sub tab Reception → SSTV** (after Live): card *SSTV images* with all pictures from scans, satellite passes
  and Live (filter by source with counts, period, ★; 24 per page; tap for details with frequency, mode,
  completeness, signal, callsign, ★, website, download, → hit, ↩ reply), *SSTV events* (moved from *Events*) and the
  new *Listeners log* (callsigns per period with *↓ ADIF*). *SSTV images 24 h* in the scan card leads here.
- **Callsigns for Live images** too: in the details and on the tiles under *Images from Live*, with suggestions
  (FSK-ID first, earlier calls, stations heard on the band around that time); kept with ★, in the listeners log and
  every ADIF (also the ADIF of an SSTV event); `data/live_calls.json` is part of every backup.
- Thumbnails of hit images like those of Live images (RAM, one at a time).
- Self-test 305; 139 and 141 follow the new sub tab.

## 1.8.250 – 2026-12-21

- **Beacons on the website always current (plugin Hesperos DX Baken 1.2.1):** a page cache (here WP-Optimize) served
  the beacon page with the state of the evening before although the Pi kept sending every hour. Pages with the
  shortcode are no longer cached (`DONOTCACHEPAGE`, LiteSpeed no-cache, no-cache headers), and after every delivery the
  plugin purges exactly those pages in WP-Optimize, WP Super Cache, W3 Total Cache, WP Rocket, WP Fastest Cache,
  SiteGround, LiteSpeed, Cache Enabler and Hummingbird (others via the action `hsp_bcn_purge`). A cache plugin that
  fails does not lose the month.
- Beacon list on the Pi: *not sent* is shown as a warning; the reason is translated in English (also *HTTP 403: …*,
  timeout, not reachable).
- Self-test 304 (plugin with a simulated WordPress and cache plugins, beacon list in German and English).

## 1.8.249 – 2026-12-20

- **Room server on the HAT with its own card** under Reception → MeshCore (*Room server on the HAT · name*), like the
  card of a room server on USB and also without one: tab *Notice board* with the posts kept by the room server in
  openHop (time, author, text, new ones highlighted, own posts as *Server*), members and active ones, and the older
  posts of the USB room from the Pi's list (greyed out). *Post as the server* (goes to all members, needs *Allow
  transmitting*), *🧹 Tidy up* deletes on the room server itself and in the Pi's list, *Report new posts*, login line
  with *Log the bot in again*. Tab *⚙ Settings*: name, guest password (set/remove, never shown), read-only guests,
  advert intervals (flood and direct), new admin password – into the openHop configuration, openHop restarts (asked
  first). The HAT card only points to the new card after the move.
- Root helper: `lora-room board|post|delete|clear` talks to openHop's local API (members only by key prefix, no
  passwords, nothing in the log); `lora-status` also reports the direct advert interval of the room.
- Self-test 303 (helper with a simulated openHop, routes, card in German and English); 293 checks the HAT card hint.

## 1.8.248 – 2026-12-20

- **A Pi that only sends beacons:** the settings card *SSTV export* is now **Website (WordPress)** with three parts –
  *Access* (address, user, application password), *SSTV images* and *Beacons* – each ticked on its own. Fix: the beacon
  list used to hide *↑ Month to the website* without a word when the access was incomplete; it now says what is
  missing. *Check connection* tests what is ticked (gallery, beacons plugin or both, without ticks both) and says per
  plugin whether this user may send – a beacon-only user no longer gets a misleading gallery error. *Send test image*
  only shows with SSTV images ticked. The placeholder of the site address no longer shows a real site.
- **Station profile for the website:** *Place for the profile* (free text) and *Locator on the website* (none by
  default, 4 or 6 characters); the month sent to the plugin carries the profile – place, locator as chosen,
  receivers (stick, radio) and bands of the month, last measurement, first day. Still never distance or bearing.
- **Plugin Hesperos DX Baken 1.2.0:** several Pis – one entry per Pi (station name instead of call, so two Pis with the
  same call no longer overwrite each other; existing months move along), a profile card per Pi above the matrix to
  switch between them, *Station on the page* in Settings → Beacons, `station="…"` also by call; *Access for the
  Pis* creates a beacon reporter with an application password.
- Plugin Hesperos DX SSTV-Galerie 1.5.1: only the card name in its hints (no update needed).
- Self-test 302 (Pi side, routes and dashboard for 1.8.248); 298 checks plugin 1.2.0 (several Pis, profiles, station
  choice, moving old months).

## 1.8.247 – 2026-12-20

- **Beacon pool like a table:** a header line (call sign · MHz · locator · listening time) once at the top, fixed
  columns that line up for all beacons, compact fields on a PC (finger-sized on a phone), band · distance · place in
  small type below each row, no more *MHz*/*UTC* in every row. The time window sits behind *🕒* (shows it when set)
  and opens the two time fields; an opened window stays open after saving. At full width band, distance and place
  move into the row; on a phone locator, listening time and *🕒* take a second line.
- **Website plugin Hesperos DX Baken 1.1.0, tidied up:** width of the theme's content area (also when the shortcode
  sits outside a content frame), header bar with station, time, month selector and CSV button, NCDXF matrix and the
  other beacons in two boxes with a heading and count (side by side on a PC), compact tables with equal band columns,
  colours, boxes and strength steps from the theme variables (`--accent`/`--green`, `--panel`, `--line`, `--radius`,
  `--shadow`), robust against theme styles for tables, buttons and selects, styled notice without data (now with CSS),
  keyboard outline only with the keyboard. Download in the dashboard as before; update by uploading the new ZIP.
- Self-test 301 (beacon pool as a table, styles of pool and plugin 1.1.0); 298 checks the new plugin layout too.

## 1.8.246 – 2026-12-20

- **Beacons on your website:** new WordPress plugin **Hesperos DX Baken** (shortcode `[hesperos_baken]`): monthly
  matrix of the NCDXF/IARU beacons and the pool beacons, tap a beacon for hour profile, daily means and last heard,
  month selector, CSV. Layout-neutral (theme fonts and colours, CSS variables, plugin CSS can be switched off),
  German or English by the site language.
- Settings → SSTV export: *Beacons to the website* – after every beacon round the Pi sends the current month (on a
  new month also the last one), same access as the gallery; *↑ Month to the website* on the Beacons page. No
  distance or bearing to the beacons, no own locator.
- Beacons page: the beacon list (month, CSV, mailbox, website, matrix and pool table) is a card of its own, *Beacon
  list*, next to the card *Beacons* (round, bands, pool) – on a PC side by side, on a phone one below the other; its
  header shows the month and how many beacons were heard. CSV and mailbox buttons no longer stretch to the height of
  the month selector.
- Fix: with a card arrangement of your own, a page whose other column only holds cards of other sub-pages (e.g.
  *Beacons*) showed its card at half width after loading and jumped to full width up to 10 s later; empty columns now
  close right after loading.
- Fix: the beacons page no longer jumps while a round runs – the poll every 5 s now only updates the status line, the
  tables are redrawn only when new values come in, and open details keep their content instead of showing
  “loading …”. The details have *▲ collapse* at the top; after closing, the beacon stays where it was on the screen.
- Self-test 298 (plugin in PHP with a simulated WordPress, its script in jsdom, the Pi side with a simulated site),
  299 (the two beacon cards, the arrangement right after loading) and 300 (no jumping during a round, collapsing).

## 1.8.245 – 2026-12-20

- **Beacon pool: type the call sign, the rest comes from the beacon list.** *+ Beacon* adds an empty row with the cursor
  in the call sign; the field suggests the beacons of the IARU Region 1 list (one suggestion per band, with locator,
  place and status). A call sign on one band (or on one band in operation) fills in frequency, locator, place and
  listening time; several bands show a button per band; a call sign not in the list needs the frequency. Changing the
  call sign of a row to another listed beacon takes over its frequency and locator.
- *Paste a list*: a call sign alone is enough if the list has it on one band.
- Self-test 297.

## 1.8.244 – 2026-12-20

- **Deleting in the beacon pool and the SSTV pool works again:** after ✕ (and after any other change) the list is
  redrawn at once, without reloading the page, and the focus stays at the same place. Before, the list stayed as it
  was while the pressed button had the focus, and the next click sent the deleted entry back.
- **Remove all** in the beacon pool (asks first; the measurements stay).
- Self-test 296 (taps a button with focus, like a browser does).

## 1.8.243 – 2026-12-20

- **Beacon pool** (*Reception → Beacons*): up to 40 beacons of your own, kept like the SSTV pool (tick, call sign,
  frequency, locator, listening time, time window). *Add the beacons nearby* takes the operational beacons of the
  IARU Region 1 list within 50–500 km of your locator (computed on the Pi, the list ships with Hesperos);
  *Paste a list* takes one beacon per line and completes it from the list. Beacons with a digital mode get 60 s.
- **Stick as beacon receiver:** from 24 MHz up the round listens with the RTL-SDR stick (I/Q, beacon searched in a
  window of at least ±300 Hz or 2 ppm), below that with the radio. NCDXF 12/10 m now run on the stick, 20/17/15 m on
  the radio. Scans wait while the round has the stick; satellite passes and schedule scans come first, the round
  pauses and carries on afterwards. Live on the round's receiver pauses and carries on.
- **Radio without *allow transmitting*:** listening to beacons needs only CAT port and sound card.
- Page: plan of the next round with what is left out and why, table of the pool beacons, details with keyed/carrier
  and offset; CSV with offset, keyed and receiver; the NCDXF network can be switched off.
- Self-test 295.

## 1.8.242 – 2026-12-20

- **Beacon monitor** (*Reception → Beacons*): every 1/2/3/4 hours a round through the radio hears the 18 NCDXF/IARU
  beacons on 20/17/15/12/10 m (3 minutes per band, by the fixed schedule), measures the strength above the noise with
  the tone searched in a window around the nominal pitch (the radio is never exactly on frequency) and keeps daily and
  monthly means. Matrix beacons × bands per month, details per beacon (distance, bearing, hour profile, daily means,
  latest measurements), CSV and *to the mailbox*. Live on the radio pauses for the round and carries on afterwards.
- Self-test 294.

## 1.8.241 – 2026-12-19

- **Room server on the HAT:** *Take over the room server from USB* moves identity, name, position, guest password,
  read-only and advert intervals of the room server on USB into openHop; you set a new admin password. The bot logs in
  once as admin and afterwards every 6 h without a password. The room server on USB then gets a new random key and
  restarts. The old posts stay on the USB device. If room and repeater would share the one-byte ID, the repeater gets a
  new identity. *Change admin password* and *Log the bot in again* in the HAT card.
- **Requests through the HAT** (status, telemetry, neighbours, login …) wait up to 15 s like sending – openHop answers
  only after transmitting.
- Self-test 293.

## 1.8.240 – 2026-12-19

- **Bot on the HAT:** Hesperos talks to the companion of openHop over TCP (127.0.0.1:5000) when *Bot on the HAT* is
  ticked – messages, heard nodes and the answer bot then run through the HAT. A companion node on USB rests; repeaters
  and room servers on USB stay. Sending waits for openHop to transmit (up to 15 s); radio profiles from the mesh card
  go to openHop.
- **Take over from the USB node:** identity (if the firmware hands out the key), channels with their keys, contacts
  with their paths, name, position, behaviour, region and path ID size go into the companion on the HAT; the USB node
  then gets a new random key (if its firmware refuses, the HAT gets a new one). Keys only via stdin to the root helper,
  counts only in the log; *Continue taking over* after a broken write.
- Self-test 292.

## 1.8.239 – 2026-12-19

- **HAT repeater visible at once:** openHop sends its first own advert only 10 h after its start (every restart begins
  anew). Hesperos now sends one after a start with transmitting allowed – at most once per hour – and *Send advert*
  does it by hand (at most every 5 min). The *Transmit* line shows the last advert or why it failed.
- **Radio line:** packets counted *since the start* (openHop begins at 0 on every restart), neighbours, noise and CRC
  errors – the noise was never shown before because openHop calls the field `noise_floor_dbm`.
- Self-test 291.

## 1.8.238 – 2026-12-19

- **Chip check on the Pi 5:** the check crashed with “Invalid argument” – it switched off the chip select of the SPI
  driver for the GPIO21 attempt, which the Pi 5 cannot do. Now it drives GPIO21 itself (like openHop), keeps the
  answers via CE0 and GPIO21 in the result and reports errors readably. It also finds the gpiochip of the pin header.
- **Check with openHop running:** *Check* stops openHop briefly, checks, hands chip select, TCXO and gpiochip to openHop
  and starts it again – so openHop gets the right pins with one press. Still nothing is transmitted.
- Self-test 290.

## 1.8.237 – 2026-12-19

- **Stick hangs on USB:** if restarting rtl_sdr does not bring data back, Live resets the main stick on USB from the
  second attempt in a row – like unplugging it – at most every 10 min. Log `live_usb_reset`; `live_stall_end` counts
  the resets. With several sticks and no known main stick nothing is reset.
- **Frequency pool waits** while the receiver delivers no data (pause “Receiver delivers no data”) instead of
  switching on – every switch restarted rtl_sdr at once (106 attempts in an hour instead of one every 30 s).
- Self-test 289.

## 1.8.236 – 2026-12-19

- **Repeater on the HAT (openHop):** *Install openHop* in the HAT card installs a fixed version (core 1.1.4, repeater
  pinned to one commit, all packages pinned) as its own service with its own user. Web interface, API and companion
  listen on 127.0.0.1 only; passwords and identities are random, created by the root helper and never shown.
- **Receive-only until you allow it:** openHop starts in `no_tx`; *Allow transmitting* (with a question about the
  antenna) switches it to forwarding. Airtime limited per sub-band.
- Radio settings from the USB node (otherwise EU narrow), at most 22 dBm; repeater name editable; position in the
  advert only with *Send position in the advert*.
- Card: service, RAM, write rate, received packets, neighbours, noise, radio settings; start/stop.
- **Chip check** also finds the chip select (CE0 or GPIO21) and whether a TCXO is needed – still without
  transmitting.
- **Security fix:** the root helpers for system updates and the HAT now change to `/` and start Python isolated – before,
  a Python module placed in the folder of the caller could have been loaded with root rights.
- Self-test 288.

## 1.8.235 – 2026-12-19

- **Watch against stuck reception:** when the stick stops delivering data while rtl_sdr keeps running, Live used to
  wait for it – up to hours, without decoding, with a frozen waterfall and a frequency pool that did not switch on.
  Now Live restarts the receiver's program after 5 s without data; from the third attempt in a row with 30 s between
  attempts and the notice *The stick delivers no data* (retuning ends the wait at once). 30 s of data again end it.
  The same for the PMSDR and the radio's sound card. The status line under the waterfall says what is happening and
  the waterfall is greyed out meanwhile.
- **Second net:** a continuous watch whose Live has passed nothing to the decoders for 60 s is restarted.
- Log: `live_stall`, `live_stall_end`, `watch_hung`.
- **Fix:** ending the frequency pool showed the error “c.entries” – the answer now carries the whole pool state.
- Self-test 287.

## 1.8.234 – 2026-12-18

- **HAT on the pin header** (*System → Devices*): choose the board – first the *Waveshare SX1262 LoRaWAN/GNSS HAT
  (868 MHz, GPS)* – and press *Set up*. Hesperos DX switches on SPI and the serial port, takes the login console off the
  serial port (config.txt and cmdline.txt are backed up first), installs gpsd and chrony, then asks for one restart
  (button with confirmation). Nothing is transmitted.
- **Read-only check** afterwards: pin header, LoRa chip (*SX1262 responds* – one register is read over SPI), GPS (fix,
  satellites, 6-character locator) and clock (time from GPS, or GPS ready while internet time leads).
- **GPS via gpsd:** the whole Pi takes its time from the GPS when there is no internet. *Location from GPS* (default) or
  your own coordinates (decimal degrees or a locator); without a fix the own coordinates step in. *Send position in the
  advert* for repeater and room server on the HAT, off by default – it takes effect once they run on the HAT (next
  versions).
- The exact position stays on the Pi: the dashboard only shows the 6-character locator, it never goes into the log or
  the diagnostics package, and into the backup only in the encrypted part.
- Self-test 286.

## 1.8.233 – 2026-12-18

- **Each browser remembers where you were:** every main tab returns to the sub-page used last, also after reloading
  (Reception → Live stays Live); fold-out sections stay open or closed as left. Kept per browser instead of the view
  profile, so two PCs no longer overwrite each other.
- **Fold-out sections in two kinds:** sections as full-width headings with state and arrow, extra options as a quiet
  line with a hint and a box of their own – network share, server/cloud, WSJT-X, antennas, Advanced, schedules,
  events, favourites, maps, logs and more. The SSTV blocks follow once the SSTV page is decided.
- The warning colour now shows wherever muted text warns (message length, system updates, radio section).
- Documentation picture of the radio part of the Live card.
- Self-test 285.

## 1.8.232 – 2026-12-17

- **Level test** under *Send SSTV (radio) → Set up*: *🔊 Test level (10 s tone)* sends a steady 1900 Hz tone at the set
  transmit level, then your callsign as FSK ID – to set the ALC into the dummy load without sending a whole picture.
  Checked like any transmission; seconds left, *■ Stop*, result next to the button.
- The warning colour now shows in the radio section (automatic-mode watchdog, “too loud” input, running test).
- Self-test 284.

## 1.8.231 – 2026-12-17

- **Attended SSTV automatic mode** (like WSJT-X): *🤖 Automatic mode (attended)* in *Send SSTV (radio)* – listen before
  talk, CQ with your CQ image, wait for a reply, you confirm callsign (suggested from the FSK ID) and RSV, reply card in
  the other station's mode with repeats, their card → 73 → QSO in the logbook (ADIF, download in the box). CQ gap 30 s,
  confirm within 90 s, 2 repeats, watchdog 10 min (*👋 I'm here*). Stops with its button, ■ STOP, tuning Live, changing
  the frequency on the radio, `!stop`/`!live` or a restart. Home network and dashboard password only; Telegram push for
  replies and finished QSOs. While it runs, sending by hand and the frequency pool are locked.
- An error message now looks for the field it names in the nearest section first.
- Self-test 283.

## 1.8.230 – 2026-12-17

- **Transmit and receive level for the radio:** sliders under *Set up* – transmit level in dB (applied to the audio,
  default −30 dB), receive level via the sound card's capture control (automatic gain switched off), input peak in dBFS
  while Live listens through the radio. No `alsamixer` needed.
- Frequency pool sorted by frequency; frequencies outside the transmit bands marked *listen only*.
- MeshCore region search shows at once that it is running; the region query no longer waits behind a repeater query.
- Own background picture for the reply card and the 73 card (otherwise the CQ image).
- **Fix:** an error message marked the field changed last (e.g. *Transmit in*) instead of the field it was about – now
  the field named in the message is marked and its section opened. The transmit lock now names the tick to set;
  password hints point to Settings → Access & view.
- **Fix:** Martin 2 and Scottie 2 pictures (160 pixels per line) were saved narrow and tall – now stored as 320×256;
  the overview no longer stretches decoded pictures.
- Self-test 282.

## 1.8.229 – 2026-12-17

- **Receivers occupied one by one:** Live through the radio no longer holds the stick or the PMSDR – scans, *Scan now*
  and satellite passes run alongside, also during a continuous watch through the radio.
- **Background search for the frequency pool:** the PMSDR (shortwave) and the stick (from 24 MHz, also 2 m/70 cm) search
  the rest of the pool while Live listens. A shortwave find goes to the radio if it is free, otherwise the device waits
  there itself and decodes (pictures pushed as before). No frequency twice. Scans and passes come first: the scheduler
  asks for the devices, the background search pauses and carries on afterwards. Tick *Background search* (on by default).
- Self-test 281.

## 1.8.228 – 2026-12-17

- **SSTV frequency pool:** *🎯 SSTV frequency pool* in the Live card – a list of frequencies with mode and an optional
  UTC time window, prefilled with common SSTV frequencies. *▶ Start pool* listens to them in turn, recognises SSTV by
  its line rhythm (also in the middle of a picture; voice, CW, FT8, RTTY do not count), stays where SSTV is on until no
  picture has come for the waiting time (default 5 min) and then searches on. Frequencies of running SSTV events come
  first; frequencies with pictures at this hour come up more often (learned). Every picture as a push with the image.
  Runs as a continuous watch (passes pause it, carries on after a restart); tuning by hand ends it.
- Live decoder: a picture is no longer continued with the audio of a frequency several kHz away after retuning.
- **Fix (1.8.227):** *Listen to Live through the radio* never took effect when Live was started from the dashboard –
  the setting was read from the wrong place.
- Self-test 280.

## 1.8.227 – 2026-12-16

- **Live through the radio:** tick *Listen to Live below 56 MHz through the radio* under *📻 Send SSTV (radio) → Set up*
  and Live uses the radio for 30 kHz–56 MHz – tuned via CAT, audio from its USB sound card to the decoders and the
  browser, waterfall of the audio range next to the dial frequency. CAT commands one after the other (lock file).
  Pauses while transmitting; the continuous watch works through the radio too.
- **FSK ID read:** the callsign the other station sends digitally after its SSTV picture appears at the event and at the
  picture (*FSK N0CALL*); log `sstv_fskid`.
- **Fix:** our own FSK ID (1.8.226) was sent without the proper frame and could not be read by other programs.
- **Reply and 73 cards:** built from your CQ image with callsign, RSV, name/QTH/locator, date/time UTC, frequency and a
  small copy of the other station's picture; *↩ Reply* under *Images from Live* fills everything in. The callsign must
  be confirmed; *▶ Transmit card* only for the card as built. Log `trx_card`.
- English text for the long hint under *Set up*. Card details left out of diagnostic packages.
- Self-test 279.

## 1.8.226 – 2026-12-16

- Answer bot, secret commands – the full set: `!net`, `!sys`, `!log`, `!hinw`, `!logtg`, `!diag` (at most every 10 min),
  `!scan` (with Live/continuous watch running it asks first; Live then pauses like for a schedule and carries on
  afterwards), `!live <MHz> [mode] [bis HH:MM|2h]` / `!live fav <no.|name>` / `!wache` (Live as continuous watch, mode
  and receiver as in the dashboard, restricted ranges apply), `!stop`, `!pause <3h|90m>` / `!pause aus` (scans paused,
  notice in the dashboard, the scheduler obeys it) and `!reboot` (afterwards "Hesperos wieder da" by direct message).
  Everything that ends or restarts something asks first: `!ja` within 60 s. Answer via mesh/Telegram per command as
  before; questions always via the mesh.
- "Scan now" is one function for dashboard and bot.
- **Send SSTV with your radio (first block):** *📻 Send SSTV (radio)* in the Live card – CAT via Hamlib (Yaesu FT-450/
  FT-450D or a test without radio), USB sound card, power, mode when transmitting, transmit bands of your licence class;
  upload an image, choose Martin 1 / Robot 36 / Scottie 1 / PD120, check CAT, transmit with FSK ID, ■ STOP. Only with a
  dashboard password, from the home network, with callsign, inside a ticked band, without a scan. The transmission runs
  in its own process with a hard maximum; STOP, the maximum and a crash of the web server release the PTT, it is
  checked afterwards and released at start too. Live on the stick pauses while transmitting. New package
  `libhamlib-utils` (installed by the update); pysstv (MIT) now bundled for transmitting.
- Self-test 277, 278.

## 1.8.225 – 2026-12-16

- MeshCore node profile as **PDF**: *⬇ PDF* in the heading of the card (search, contacts, node list) downloads
  `Node <name> <date>.pdf`. Built on the Pi on demand with a small own PDF writer (`bin/minipdf.py`, standard fonts,
  no extra packages, a few KB): everything the card shows including both history charts, the full public key, stored
  telemetry, status, neighbours, owner, ping, the latest messages (never from private channels) and your note; dashboard
  language and time setting. Emoji in names and the map are left out. Log `mesh_node_pdf`.
- Self-test 276.

## 1.8.224 – 2026-12-16

- Live on shortwave with the stick (direct sampling): the overload warning said "reduce gain", although there is no
  gain in this mode. Now: *bei Kurzwelle mit dem Stick lässt sich nichts herunterregeln: Dämpfungsglied davor oder mehr
  Abstand zum Sender*. Seen while receiving the own SSTV transmission on 80 m with 35 % of the values at the limit.
- Images from Live: SSTV pictures and weather fax charts received while the input was overloaded (in at least 10 % of
  their seconds) are marked *overloaded* in *Images from Live* (peak share on hover) and in the decodes line.
- Heavy overload (more than 10 % at the limit for more than 5 s): one notice in the dashboard – usually an own
  transmitter too close, a signal that strong can damage the stick – with what helps (attenuator, disconnect while
  transmitting, gain); at most once an hour, no push, log `live_overload`; gone after 10 min without heavy overload or
  when Live stops.
- Self-test 275.

## 1.8.223 – 2026-12-16

- Answer bot, secret commands: answers via Telegram come as a **striped table** (rows alternately light and dark) –
  `!mesh` one table per kind (name, last heard, path, SNR), `!cmds` command and meaning. Uses Telegram's rich messages
  (`sendRichMessage`, Bot API 10.1); node names from other devices are escaped. If Telegram refuses the table, the
  same answer goes out as plain text as before and the log says why (`tg_rich_failed`); no internet: no second try,
  short answer via the mesh. ntfy stays plain text.
- Self-test 274.

## 1.8.222 – 2026-12-16

- Answer bot: **secret commands just for you** – `!mesh [rep|room|sens|chat]` (nodes heard in 24 h, as many as fit),
  `!tstmsg` (test message via Telegram, the answer says whether it went out), `!smah` (flood advert of the Hesperos
  node), `!smar [name]` (flood advert of the room server on USB), `!nolimit [aus]` (test mode 1 h without limits on or
  off) and `!cmds` (the list). Only by direct message from a node you enter in the dashboard (recognised by its key,
  not its name; up to 3), also when the answer bot is off; never in the help, no answer to anyone else (logged once an
  hour, three tries in 10 min block the sender). Protection against a recorded message sent again: the send time must
  be newer than the last one accepted and, with the Pi's clock set, at most 10 min off it (otherwise the bot tells you
  your clock is wrong). Two known nodes with the same key start: no secret commands.
- Per command the answer goes via *Mesh*, *Telegram* or both (at least one); via Telegram without the 150-byte limit
  (`!mesh` up to 15 nodes per kind with path and SNR). If Telegram cannot go out, a short answer comes via the mesh.
- Flood adverts at most every 10 min per node (the answer says from when again), test mode lifts it.
- Backup: the answer bot's blocks (`meshbot_blocks.json`, missing so far) and the state of the secret commands
  (`meshbot_owner.json`).
- Self-test 273.

## 1.8.221 – 2026-12-16

- Listen in without restarting: when Live already runs (continuous watch, another device), the dashboard only offered
  "Stop" – the only way to sound was Stop + Listen, which ended the continuous watch. Now *🔊 Listen here* (Live card)
  and *🔊 Listen* (yellow banner) connect just the audio; Live and the watch keep running. Browsers only play sound
  after a tap, so it cannot start by itself. If the volume is at 0 %, the tap sets it to 50 %.
- Choosing a favourite keeps the continuous watch: a Live start by hand (favourite, Listen, other receiver) while the
  watch is on now makes the new session the watch and moves it along (frequency, mode, receiver, gain; saved at once,
  notice renamed, `watch_moved`). Before, the new session ran without "keep running", its answer said "no watch", the
  dashboard took the tick away, and on the Pi the watch stayed on the old frequency and came back there once the
  browser was closed. Live status now reports the watch from its setting, not from the session. A seek or channel
  list is left out.
- Tablet and PC: the sub-tabs (Scan, Live, Satellites …) stay below the main tabs while scrolling; before, they slid
  half under the main tabs after about 40 px (photo from the iPad) – only phones had this fixed (1.8.208). The main
  tabs now stick where the header really ends (before a fixed 48 px, the header is 51 px or more), and the heights are
  measured again whenever a bar changes (e.g. the header becomes two lines), not only on resize. Cards jumped to do not
  land under the bars.
- Self-test 272.

## 1.8.220 – 2026-12-16

- Fallback Wi-Fi: the log now says how the password was stored – "Wi-Fi password stored · straight into the file
  (never in the process list)" (INFO), or as a warning "via nmcli (briefly visible in the process list)" when the
  way of 1.8.218 was not possible. Before, the note of the helper script was dropped when adding worked, so it showed
  nowhere. No password or network name in the entry.
- Self-test 43 (satellite horizon) compares passes by time instead of by key and says what is missing; it failed
  once depending on the time of day.
- Self-test 271.

## 1.8.219 – 2026-12-15

- Dashboard opens faster: its files go out compressed (app.js 638 → 197 KB, all together 1.12 → 0.34 MB) and with an
  ETag – the browser keeps them and only asks whether they changed (`Cache-Control: no-cache`; after an update the
  new files come at once). Before, every opening sent 1.2 MB uncompressed and uncached. Measured at 4 Mbit/s and
  80 ms (phone/VPN on the road): 2.6 s every time before, now 1.1 s the first time and 0.4 s after that. The Pi packs
  each file once per version.
- The continuous watch follows tuning: frequency, mode, decoder and gain changed while it is on move it along; it is
  saved, the notice renamed and `watch_moved` logged once nothing has changed for 10 s. Before, it kept the values
  from switching it on and jumped back after a pass, an update or a stick restart – in the log it was switched off and
  on again 35 times in four days to move it. A seek or channel list does not move it; changing to the other receiver
  takes it along too.
- Images from Live: *Delete all without ★ (N)* for the chosen filter (all, SSTV, weather fax), one question. Before
  only one by one, each with a question (28 images in two minutes on the dev Pi).
- Satellite priorities start folded once (on a phone the card was 3.3 m long and is rarely changed); the title shows
  "N of M recorded · K pinned".
- Small things: the next-pass tile on the overview is no button with buttons inside any more, the view-profile
  selection has a label for screen readers, sliders have a 36 px touch area on touch screens (16 px before).
- Self-test 270.

## 1.8.218 – 2026-12-15

- Protection against DNS rebinding: a foreign website could point its own name at the address of the Pi; the
  browser then treats it as the dashboard itself, and the check against foreign websites did not help – without a
  password, or from a network without login, it could read and operate everything. The dashboard and the rescue page
  now only answer under names no stranger can control: any IP address, `localhost`, names without a dot and names
  ending in `.local`, `.lan`, `.home`, `.home.arpa`, `.internal`, `.localdomain`, `.fritz.box` or `.ts.net`
  (Tailscale). Other names get 403 with an explanation (log `host_blocked`, once an hour per name); a domain of your
  own goes into the new field *Settings → Access & view → Further names for the dashboard*. Requests through a proxy
  on the Pi keep the name the proxy serves.
- Not shown inside foreign pages: `X-Frame-Options: SAMEORIGIN`, `Content-Security-Policy: frame-ancestors 'self'`
  and `X-Content-Type-Options: nosniff` on every answer of the dashboard and the rescue page (before, a foreign page
  could have laid the dashboard invisibly over its own and let you click its buttons).
- Escaped: action, band and note in the deletion log (a note can contain decoded text from the air), callsign and
  locator in the FT8 station list, the host name on the rescue page.
- Fallback Wi-Fi: the password is no longer passed to `nmcli` as an argument (it was visible in the process list for
  a moment); the connection is created without it, the password is written into NetworkManager's file (root only)
  with shell built-ins, reloaded and checked. If that is not possible, it is set as before.
- Self-test 269.

## 1.8.217 – 2026-12-15

- Live needs about half the computing time: the stick data (960 kS/s) is now demodulated in 100 ms blocks instead of
  20 ms. The audio went to the browser every 100 ms anyway, so nothing comes later; but the demodulation ran 50 times
  a second with about 30 single steps each, and the noise floor was estimated with 400 FFTs a second. Measured with the
  real code: USB 7.7 → 3.8 %, NFM 6.9 → 3.6 %, WFM 6.6 → 3.5 % of a core (on the Pi the continuous watch took about
  16 % of a core). Level meter, squelch and automatic volume still work in 20 ms steps inside the block, with the
  same time constants, so the audio is the same (correlation > 0.999, same volume after a signal starts); the
  "computer busy" display, the dropout detection and the gain control are converted to the longer block. Also the
  8-bit samples are converted with a table and read as complex values directly, and the waterfall and the gain
  control only look at the part of the block they need.
- Self-test 268.

## 1.8.216 – 2026-12-15

- Continuous watch no longer overrides a Live start of your own: starting Live by hand stops the old session for
  about a second; if the watch looked just then, it started Live again on its own frequency afterwards and your choice
  was gone (seen three times in the log, e.g. 7.171 MHz chosen, 7.165 MHz one second later). The watch now checks
  again before starting and leaves a running Live alone.
- Orbital elements are fetched in the background: every 12 h they are renewed, and if the overview or the pass list
  noticed it first, the page waited for CelesTrak – about 21 s, three times in five days, and every other satellite
  query waited with it. The passes are now computed with the existing elements at once (the pass list shows
  "fetching …") and again as soon as the new ones are in.
- Text logs are also trimmed when no scan runs: `log/scan-cycle.log` was only cut to 5 MB before the next scan, so
  with the continuous watch on for days it grew to 69 MB. Now also when the web server starts and every 15 minutes
  (scan-cycle, satellite and scheduler log; the old version stays as `.1`).
- Self-test 267.

## 1.8.215 – 2026-12-15

- Live recording: tuning to another frequency or mode during a recording now closes the file and continues in a new
  one named after the new frequency (e.g. `…_7.1650MHz_usb.wav`, then `…_7.1710MHz_usb.wav`). Before, the first file
  ran on and kept the start frequency in its name although the rest came from elsewhere. Nothing is lost between the
  files; the log notes "retuned – recording continues in a new file" with from/to. The time on the button and the
  10-minute limit count for the whole recording, not per file. A seek or channel list stays one file.
- Self-test 266.

## 1.8.214 – 2026-12-15

- Dashboard in the background (tab not visible, phone locked): it no longer asks the Pi for the status every 2 s,
  for notices, passes, location check and schedules – together about 5,000 requests an hour per open tab. Live is
  asked only every 5 s while Live runs (enough to reconnect the audio after a pause for a pass) and not at all
  without Live; the Live audio itself keeps playing. When the page becomes visible again, everything is fetched at
  once.
- Live status: the Pi now sends only the decodes that are new or were continued (RTTY text, growing SSTV picture,
  weather fax) since the dashboard last asked, instead of the last 60 every second – with FT8 about 10–15 KB per
  second and tab, now usually below 1 KB. The dashboard keeps the list itself; a new Live session starts it afresh.
  Noticeable via VPN or mobile data.
- Self-test 265.

## 1.8.213 – 2026-12-15

- Overview *Heard (24 h)*: number of callsigns and the last ten now come from the per-callsign summary (kept up to
  date when stations are entered) instead of grouping all entries of 24 hours – on the Pi 1.5–3.7 s every two
  minutes while the overview was open, now a few milliseconds (test database with 1 million entries: 3.5 s → 2 ms),
  same result.
- Queries on heard stations by time span (Live rows under *Now*, heard band span, *Stations* tab with a time span,
  map, Wavelog comparison, activity, answer bot): SQLite used the callsign index and read the whole table; now it
  reads only the time span (with a band: the band/time index). Same results; 24 h about 30×, 7 days 5×, 30 days 2×
  faster.
- Live audio dropouts: while reading from the stick stalls for more than 0.25 s, Hesperos notes where each thread of
  the web server is at that moment and the system load; the log entry "live_gap" carries it (fields *Stand* and
  *System load*). If the reading thread itself waits for the stick, the stick delivered nothing; if it is elsewhere or
  another thread is busy, it is the web server – the next diagnostics package will show which.
- Self-test 264.

## 1.8.212 – 2026-12-15

- Live: when a Live session ended by itself – no listener for 90 s (browser closed), rtl_sdr stopped, stick pulled –
  its decoder thread kept running with all its buffers, and every further Live start could add another one. Over
  days the web server grew towards its memory limit (two decoders side by side and 467 MB on 14.12., before the
  memory kill that evening). The decoders now stop with the session, and a new start always clears the old one.
- Continuous watch without the stick: a new attempt every 3–4 s, each with an error and a warning in the log (70 pairs
  in two minutes on 12.12. and 14.12.). Now the wait grows from 10 s to 5 min; with the receiver not plugged in there
  is no attempt at all, and as soon as it is back the watch restarts at once. Logged: the first failure, then at most
  every 10 minutes, and the restart with the number of attempts. Live says "Stick not plugged in" instead of
  "rtl_sdr ended – is the stick free? Is a scan running?" when the stick is missing.
- MeshCore: emoji built from several characters (⛓️‍💥, 🏳️‍🌈, family emoji, regional flags) contain an invisible joiner
  that the check took for a control character: adverts of such nodes were dropped (missing in the list, map and
  range, the answer bot said "no advert"), and messages to or from them were refused ("only one line without control
  characters" – e.g. the bot's reply to "Freiheit ⛓️‍💥" on 12.12.). These characters are allowed now; real control
  characters are still refused.
- Messages: "too many requests" (HTTP 429, Telegram on 14.12.) or a fault at the service (5xx) dropped the message;
  it is now kept and sent a minute later, like without internet.
- Web server: a connection that broke off in an unusual way (e.g. "no route to host" when the phone leaves the
  Wi-Fi during Live audio) left a long error block in the system journal; it now just ends.
- Self-test 263.

## 1.8.211 – 2026-12-15

- Backup: test check once a month. Shortly after the night backup the newest backup of this Pi is fetched back from
  its target and checked – nothing is restored. From a server/cloud (Nextcloud, FTP, SFTP) it is read as a stream,
  nothing goes onto the SD card; from a USB stick or network share it is read directly. Checked: every file readable
  (gzip checksum to the very end), only allowed paths, the manifest and the number of files, the databases (SQLite
  quick check, number of hits and station entries) and – if included – that the encrypted credentials can be
  decrypted with the password stored on the Pi (only in memory, the content is discarded, never shown or logged).
  Only the databases are unpacked briefly (RAM if it fits under the service's memory limit, otherwise the backup stick,
  otherwise the SD card) and deleted right away. The result is shown in the backup card (*Test check …: OK · file ·
  1234 files readable · database OK (… hits, … station entries) · next after …*) and in *System → Log*. An error in
  the backup raises a notice (and a message, if set up), a good check clears it. If the target cannot be reached
  (server down, stick not plugged in) that is not an error of the backup: it is tried again the next day and the
  last real result stays visible. Button *Check now as a test* in the backup card.
- Self-test 262.

## 1.8.210 – 2026-12-15

- Watchlist: new rule *Band opening (FT8/FT4)*. It reports once when FT8/FT4 stations can be heard on a band again
  after a quiet time – from the scan and from Live, e.g. *"10m is opening: 14 stations on FT8, farthest PY2ABC
  9,800 km (GG66) – quiet for at least 2 h before"* (in the language of the dashboard). Choose a band or all bands
  with FT8/FT4, from how many stations (3/5/10/20, default 5), how long the band must have been quiet before
  (1–6 h, default 2 h) and optionally *or one station from* 1000–8000 km. Quiet only counts if the band was actually
  listened to in both halves of that time: every FT8/FT4 slot of the scan and of Live – with or without decodes – is
  noted per band (at most every 5 min, in RAM only). A band that was simply not scanned (scan paused, Live on another
  band) gives no report. The next report for the band comes only after another quiet time. In *System → Log* as
  "Watch triggered" with band, number of stations and farthest distance; by mail/push if set for the rule. The check
  is a database query once a minute on the new stations only.
- Self-test 261.

## 1.8.209 – 2026-12-15

- Live: data signals are detected and named. In USB/LSB Live checks the last 5 s for a block of signal that is at
  least 300 Hz wide, has a flat top and steep edges and stays on (fading allowed) – the typical shape of digital
  modes such as VARA, FreeDATA or digital SSTV, for which Hesperos has no decoder. After two such windows a line
  appears under the waterfall, e.g. *Data signal: about 1.2 kHz wide, several carriers, 75 Hz apart ·
  21.3402–21.3415 MHz · 12 dB above the noise – Hesperos has no decoder for it*; it goes away after two windows
  without it. Signals with one tone at a time are named *FSK/MFSK*. Each signal gets one entry in the decoder list
  and in *System → Log* ("Live: data signal detected", with width, carrier spacing, distance to the noise and mode);
  the same signal (±200 Hz, similar width) is reported again only after 10 minutes. The overview shows it under
  *Now* and *Decodes* as well. Not checked while FT8/FT4, RTTY or weather fax decode in Live, while an SSTV picture
  is coming in, and in FM/AM. Limits: signals wider than about 2.3 kHz do not fit into the passband and are not
  reported; one-tone signals lying entirely within 1.35–2.45 kHz are treated as analogue picture (SSTV, fax) and
  not reported; the mode itself is not identified.
- Self-test 260.

## 1.8.208 – 2026-12-15

- Phone: the sub-tabs (e.g. *System → State / Devices & network / Maintenance / Log*) slid half under the top bar after
  scrolling only a few pixels, and a tap on them landed in the top bar – nothing happened; further down they were gone
  until one scrolled all the way back. Now they stick under the top bar, hide when scrolling down and come back when
  swiping up (and always at the very top); only after 24 px in one direction, so they do not flicker on a quick
  swipe. The jump bar to the cards moves along, and a card one jumps to is not covered. PC unchanged.
- Self-test 259.

## 1.8.207 – 2026-12-15

- MeshCore: no MAC address in the dashboard any more. The fixed path of a USB device (`/dev/serial/by-id/…`)
  contains the MAC of ESP32 boards (Heltec, T-Beam …) as serial number, and it appeared in the selection *Node on
  USB*, in *System → Log* (connect, disconnect, no answer, open failed, port chosen, device back on USB) and in the
  notice *No access to the mesh node*. Now only the short name is shown and logged (e.g. `ttyACM0`), in the selection
  with the maker (`ttyACM0 · Espressif`); the dashboard chooses by an ID, the stored setting stays the fixed path, so a
  fixed choice keeps working after a reboot. A chosen device that is not plugged in is listed as such.
- Self-test 258.

## 1.8.206 – 2026-12-15

- Diagnostics: a MAC address with colons right before or after a hyphen was not replaced – so the serial number in
  the device path of the MeshCore companion and the room server (`/dev/serial/by-id/usb-Espressif_…_unit_<MAC>-if00`)
  stayed in the application log of the package. Colon and hyphen notation now have their own boundaries.
- SSTV header search: at the start of a block the window before a possible start bit could be empty – numpy wrote
  "Mean of empty slice" to the system log from time to time during Live (or, a little before, took almost the whole
  block as window). Such a spot is skipped now; pictures are found as before.
- Self-test 257.

## 1.8.205 – 2026-12-14

- Kernel notices (memory limit, card errors, undervoltage) were reported again every minute – one kill of the web
  server sent up to ten Telegram messages. The read position in the kernel log is written to the state file only
  every 10 minutes (to spare the card), and every check read the old position from there. Now the state is saved at
  once when something was reported (otherwise still every 10 minutes), and lines up to the read position are skipped
  to the exact time (`journalctl --since` only takes whole seconds).
- *System → Log* reads the application log from the end in blocks instead of loading both files (up to 2 × 8 MB, as a
  list of lines a multiple of that in the web server) each time; the 24-hour summary counts while reading instead of
  keeping all entries. Same results.
- Diagnostics: `info.txt` lists the sizes of the log files and databases.
- Self-test 256.

## 1.8.204 – 2026-12-14

- Memory peaks of the web server: with the memory limits active since 1.8.201 the diagnostics showed it at its 500 MB
  limit 3061 times, with 145 MB swapped – and each time shortly afterwards the Live audio had gaps. Two causes:
  - `log/scan-cycle.log` (output of the scan runs) was never shortened, and for the last 80 lines in the dashboard
    the web server read the whole file – about 85 MB more each time. Now only the end of the file is read (a few
    100 KB), and the scan, pass and scheduler logs become `<name>.1.log` at 5 MB (one old version is kept; the
    dashboard takes the rest of the lines from it right after shortening).
  - *Images from Live*: when the card was opened the first time, all thumbnails were made at once (the browser asks
    for several at the same time), each weather fax chart fully unpacked for it. Now one after the other, and the
    freed memory is handed back after each.
- Backup: the database copy goes to RAM only if it also fits under the memory limit of the service doing the backup
  (scheduler 750 MB, web server 500 MB) with 150 MB to spare – files in the RAM folder count towards that limit, so a
  large copy could make the service swap or be ended in the middle of the backup. Otherwise the USB stick or the memory card is used as before.
- Self-test 255.

## 1.8.203 – 2026-12-14

- SSTV, Live and the evaluation of scan recordings: if the other station aborted a picture and started a new one at
  once – or the next picture followed without a pause, even after a complete one – the new picture was lost: the
  next header was only searched behind the end of the running picture, and the old picture often took the new one's
  lines as garbage (95 % instead of 30 %). Now the header is also searched while a picture is running (in Live only
  in the new audio, so hardly any extra computing); the old picture ends before the new header and the new one is
  decoded completely. Tested with PD 90/120, Robot 36, Martin 1 → Scottie 1 and the narrow modes.
- Diagnostics: MAC addresses (also the part of IPv6 addresses formed from them) and Wi-Fi names are replaced in every
  text file of the package – the kernel and system log name them (Wi-Fi driver, Bluetooth, wpa_supplicant,
  NetworkManager). Each address or name keeps the same placeholder (`‹MAC 1›`, `‹WLAN 1›` …), so they can still be
  told apart; Wi-Fi names come from the known NetworkManager connections, the current connection and the places where
  a log writes them. `info.txt` says so.
- Self-test 254.

## 1.8.202 – 2026-12-14

- MeshCore, *Answer bot*, `!status`: the answer said little more than the next scan and the next satellite pass. Now
  it tells what the Pi is doing right now – Live or continuous watch with frequency, mode and running decoder
  (`Dauerwache 14,230 USB, SSTV`), the scan with band and tuning step (`Scan 2m (3/18)`, later `Scan: Auswertung`),
  or the pass being recorded with satellite, end and SSTV channel (`Überflug ISS bis 14:31z, SSTV`), otherwise
  `Bereit` –, what came of it today since local midnight (SSTV pictures from scans, passes and Live, scan hits
  without passes, different callsigns heard; zeros are left out), the next scan (only while neither a scan nor Live
  is running), the next pass and the Pi's temperature; the hops of the request come last. When idle, what comes next
  is listed before today's numbers. If the 150 bytes of a message are not enough (in channels minus the node name),
  whole parts are dropped from the end instead of cutting the last one in half. English answers likewise. Telegram
  is unchanged.
- Self-test 253.

## 1.8.201 – 2026-12-14

- Memory limits of the services now really apply on Raspberry Pi OS: the firmware switches the kernel's memory control
  for process groups off (`cgroup_disable=memory`), so `MemoryMax` had no effect – on 14.12. the web server grew to
  1.1 GB and the whole Pi swapped until the kernel killed it. The update now appends `cgroup_enable=memory` to
  `/boot/firmware/cmdline.txt` (the later word wins) – only if the control is off, only to the single line with
  `root=`, with a copy `cmdline.txt.hesperosdx-bak` of the first version, written via a new file and read back; a
  second update changes nothing. It takes effect after the next reboot, which is noted (*Restart needed*, with the
  reason) and done at night by itself. If the kernel still ignores the word after a reboot, no further reboot is
  requested and *System* says so.
- Web server and scheduler also get a swap limit (250 MB; rescue page 60 MB, name in the network 30 MB): with only a
  RAM limit a service would keep swapping at its limit and the Pi would fill up anyway.
- *System → Status*: tile *Memory limits of the services* (on / after restart / off). A kill at a service's limit gets
  its own notice naming the service (*A service reached its memory limit – process ended*, warning instead of error –
  the service restarts and the rest of the Pi keeps running); kernel notices count kills instead of log lines (one
  kill used to show as "2×"). The diagnostics contain `memcg.json` with memory, swap, limits and kills per service.
- Self-test 252.

## 1.8.200 – 2026-12-14

- MeshCore, *Answer bot*: switching *Where to answer* to *direct messages and chosen channels* without a channel ticked
  showed a red error, and the next refresh switched the choice back to *direct messages only* and hid the channel list.
  Now a hint says to tick at least one channel – it is saved with the first tick, together with the choice – and the
  choice stays until then.
- SSTV, narrow MMSSTV modes (MP73-N, MP110-N, MP140-N, MC110-N …) in scans and the satellite preview: the detuning
  estimate of the wide modes (from their 1200 Hz sync tones) was also applied to the narrow modes, which have no such
  tone – on a recording with much noise around the picture it came from the noise (up to 118 Hz off) and spoiled the
  picture or hid it entirely (MP73-N was not found at all). Now the narrow modes take only the detuning measured from
  their own N-VIS header, and the picture details on the website show that value. Measured with 20 s of noise before
  and after: mean pixel error 6–9 instead of 19–100. Wide modes are unchanged.
- Self-test 251.

## 1.8.199 – 2026-12-14

- SSTV in Live is decoded continuously: every 15 s only the new audio is turned into tone frequencies, the picture
  header is searched in the last 60 s (again only when the estimated detuning changed), and a running picture is
  decoded from its own time span until its time is over, a new header comes or nothing new arrived for 30 s. Before,
  the last 150 s were analysed completely every 15 s. Measured on 20 test signals (all wide modes, narrow modes,
  detuned, noisy, two pictures in a row): the same pictures as when the whole recording is decoded at once, at half
  to a fifth of the computing time (10 minutes of continuous SSTV: 7.7 instead of 35 s), about half the working
  memory per run, and pictures longer than 150 s (PD 160/180/240/290, Scottie DX) are now complete – before
  they stopped growing once their header had left the 150 s buffer (PD 290 at 50 %). Narrow modes get their own narrow
  filter from the picture start and are no longer disturbed by a detuning estimated from noise.
- The same picture is recognised by its start in the audio, not by the clock – an update after a gap (decoder
  lagged) no longer starts a second entry.
- SSTV picture decoding (all SSTV decoding: scans, satellites, Live) works line by line instead of over the whole
  picture at once: pixel-identical results on all test signals, the memory peak of a PD 160 picture drops from about
  105 to 13 MB (PD 290: from about 250 to 120 MB for the whole analysis).
- Self-test 250 (with a fast generator for the wide PD modes, `devtools/pd_sstv.py`).

## 1.8.198 – 2026-12-14

- Memory: during a continuous watch with the SSTV decoder the web server grew to 1.1 GB within about an hour (only
  265 MB of it in RAM, 880 MB swapped out) until the kernel killed it; the Pi swapped heavily before. Cause: glibc
  keeps freed memory in the allocation areas of the threads, and the web server starts a new thread for every
  request and every decoder run – the decoders take several MB every few seconds, so freed but unreturned memory
  piled up and was swapped out. Now every Live decoder run (SSTV, NAVTEX, CW/RTTY, FT8/FT4) hands freed memory back
  afterwards (`malloc_trim`), the web server and the scheduler also once a minute. Measured with the SSTV decoder and
  many short-lived threads: the process stays at about 180 MB instead of growing past 500 MB within 5 minutes; the
  cost is about 5 % more computing time per decoder run.
- Memory jumps in the log now count the swapped-out part (fields *in RAM*, *swapped out*, *total before*);
  *System → Hesperos DX* shows "+ … MB swapped out" per process and in the total. Before, a web server of 300 MB in
  RAM looked harmless while it was 1.1 GB in total.
- Documentation: the memory limits of the services have no effect on Raspberry Pi OS (memory controller switched off
  in the kernel command line).
- Self-test 249.

## 1.8.197 – 2026-12-14

- MeshCore, *Answer bot*: without a connected companion the card showed an empty form (bot off, no channels, no
  commands, 10 answers per hour), and because settings save themselves, one click on *on* saved that empty form over
  the real settings – channels, commands and limit were lost and the bot would have answered nothing but `help`. The
  card now always shows the saved settings, with the note *No companion connected* and *on – waiting for the
  companion* in the heading; it saves nothing before it is filled, and then only the field that was changed
  (*direct messages only* keeps the ticked channels for later). *Send to the website* likewise saves only after its
  settings have loaded.
- MeshCore, USB: a device that does not answer (neither companion nor text console) used to be tried again only after
  15 minutes or after being unplugged for longer than the 10-second search – a reset button press or a quick re-plug
  went unnoticed. Now a device that reappears on USB is tried again at once (logged as *Mesh: device reappeared on USB –
  trying again*), and the status line says which device does not answer and what helps, instead of *No companion
  node on USB*. Only the device name (e.g. `ttyACM0`) is shown, never the MAC.
- Live: on shortwave with the stick (direct sampling) the gain field no longer disappears – it stays in place, greyed
  out as *n/a (HF)* with an explanation; the chosen gain is kept for VHF/UHF.
- Live, frequency field: whole numbers from 1800 are read as kHz (`7165` → 7.165 MHz, `14230` → 14.230 MHz), from
  100000 as Hz; a unit (`kHz`, `MHz`, `GHz`, `Hz`) is honoured; the field then shows MHz. Before, `7165` was sent as
  7165 MHz. The web server refuses frequencies outside 0.1–2000 MHz before it stops or retunes a running Live.
- Self-test 247–248; sections 166, 202 and 204 check the new save lines of the answer bot; section 97 no longer
  depends on when the simulated browser finishes loading the page (failed now and then).

## 1.8.196 – 2026-12-09

- Overview, tile *Decodes*: now also shows what Live decodes (continuous watch too), marked *Live*, mixed with the
  scan decodes by time (newest 12); refreshed every 15 s while Live runs; a click on a Live line opens Live. Live
  decodes are kept in memory only, so after Live stops the tile shows the scan decodes again.
- Self-test about 30 % faster (about 7 instead of 10 minutes here): the diagnostics test no longer waits for
  `systemctl`/`journalctl` (20 s each) and takes a short write-load sample, the scheduler's waits in the forced-stop
  test run ten times faster, the simulated MeshCore node is awaited instead of a fixed second, the ISS recording of
  section 2 is reused. Nothing changed in the program itself.
- Self-test 246.

## 1.8.195 – 2026-12-09

- MeshCore answer bot, `!ping` in a channel: if several nodes share the sender's name (for example a re-flashed
  T1000-E with a new key), the distance is now taken to the node heard last instead of being left out silently. If no
  advert under the name was heard, the answer says *km ? (no advert from you)*. The log of each answer now shows
  whether a distance was given or why not (no position, no advert, error).
- Self-test 245.

## 1.8.194 – 2026-12-09

- Overview, tile *Now*: the latest hits now include what Live decodes (continuous watch too), not only scan hits –
  one line per band and mode with the number of callsigns, marked *Live*, mixed with the scan hits by time; a click
  opens Live.
- Self-test 244.

## 1.8.193 – 2026-12-09

- MeshCore: new tab *📡 Range* – the nodes your companion heard directly (adverts with 0 hops) in the last 24 h, 7 or
  30 days: map with lines from your QTH coloured by the best SNR, table by distance (best/mean SNR, best RSSI, adverts,
  last heard), summary (how many of all nodes heard, the farthest, median SNR). Own room server left out.
- Self-test 243.

## 1.8.192 – 2026-12-09

- Write load: the system history gets a curve "written to the system drive (MB per hour)". The amount written is
  kept per day for two years (`daily` in `data/sysmon.db`, one row a day); *System → State* shows the total since
  recording began, the average per day, the last 30 days as bars and the total as a multiple of the card size.
- Memory card health: a tile with name, size and date of manufacture of the card, the error counter of the ext4 file
  system and – where the card reports it (eMMC) – its wear. Notices when the file system counts new errors (old ones
  are only remembered) and when the card reports wear (eMMC pre-EOL warning or 80 % lifetime used). Card errors in the
  kernel log were already reported.
- Self-test 242.

## 1.8.191 – 2026-12-09

- Automatic backup in a thread of its own: it ran in the scheduler's loop, and with the upload taking over 5 minutes
  systemd's watchdog killed the scheduler in the middle of it (9 Dec: scheduler restarted, backup made again).
- Nextcloud stream: if the server refuses it once, this target stays with the temporary file (before: a new try every
  7 days, each time making the backup twice). Another target gets a new try. Your server refused it on 9 Dec
  ("problem writing to the storage on the server side").
- Evaluating new hits wrote and committed its bookmark every minute even with nothing new – now only when there is
  something (about 45 SD writes per hour less).
- Self-test 241.

## 1.8.190 – 2026-12-09

- Full screen button at the top right (next to the design button): the whole dashboard in full screen, e.g. for a
  monitor on the wall; Esc or the button ends it. Hidden where the browser has no full screen (iPhone Safari).
- Self-test 240.

## 1.8.189 – 2026-12-08

- Backup to Nextcloud as a stream, without the temporary file: rclone talks to the same address as ownCloud WebDAV
  (`--webdav-vendor owncloud`), which needs no size in advance. If the server refuses the stream, the backup is made
  again at once with the temporary file as before, and streaming is not tried again for 7 days. The log line says
  which way it went ("als Datenstrom" / "mit Zwischenspeicher").
- Self-test 239.

## 1.8.188 – 2026-12-08

- Backup: the consistent copy of the databases (needed for every backup, and private MeshCore messages are removed
  from it) no longer goes onto the SD card each time. It goes into RAM (`/dev/shm`) if it needs at most 40 % of the
  free memory, otherwise onto the backup USB stick if mounted, only then onto the SD card. The log line of the backup
  says where ("Datenbank-Kopie: RAM"). If the copy disappears during the backup, the backup stops with an error
  instead of silently leaving the database out.
- Self-test 238.

## 1.8.187 – 2026-12-08

- Room server on USB: *Region (scope)* in its settings – its default region for its own flood packets (console
  `region default`), chosen from the regions found by the search in the companion settings, or *no region*. Only
  shown if the firmware knows the command; the region table itself is not touched.
- Self-test 237.

## 1.8.186 – 2026-12-08

- MeshCore companion settings: *Region (scope)* – the region the node tags its own flood packets with (messages,
  answer bot, adverts), chosen from the regions the repeaters nearby pass on. *🔍 Search the mesh for regions* asks
  up to 15 nearby repeaters one after the other (anonymous request, direct over the path of their last advert) and
  lists each region with its repeaters. Set with command 63 (key = SHA-256 of `#name`), read with command 64.
- Red messages at the top: a press anywhere on the message confirms it (already on pressing, not only on releasing;
  text cannot be selected by accident).
- Self-test 236.

## 1.8.185 – 2026-12-08

- Satellite passes decoded while they run: APRS packets appear at once (multimon-ng runs along, as in Live), SSTV as a
  preview that grows every 30 s (decoded in a separate low-priority process, so the recording never waits). Shown on
  the overview in the tile *Next passes*, tab *Decodes*, at the top – until an hour after the pass. Everything stays in
  the RAM folder (`pass_live.json`, preview images) – nothing on the SD card. The full evaluation after the pass (hits,
  images, website) stays as before and gives the final result.
- `sstv_decode.py --preview WAV PNG` for that preview.
- Overview, tab *Decodes*: an empty list now shows "Nothing decoded in the last 24 h." instead of a dash.
- Self-test 235.

## 1.8.184 – 2026-12-08

- MeshCore node card, *⬇ Request everything*: asked step by step like by hand – status, neighbours, telemetry, owner
  with a 4 s pause in between – instead of one long job that mostly ended in an error without saying how far it got.
  A list below the buttons shows each step: asking, received (with the number of neighbours or values), or the
  reason why not. If the login fails, the remaining steps are skipped and marked.
- Self-test 234.

## 1.8.183 – 2026-12-08

- Backup to Nextcloud: the temporary file rclone needs goes onto the backup USB stick again. With Server / Cloud as
  target the stick was never mounted, so the whole backup (about 270 MB every night) went onto the SD card. Now the
  stick chosen earlier is mounted for the backup and unmounted afterwards – unless it is not plugged in or was ejected.
- Diagnostics: `io_threads.txt` – bytes written per thread of the web server (from `/proc/self/task/*/io`, sampled
  every 30 s, ended threads kept under their name), so a large write load can be traced to Live, MeshCore,
  housekeeping or browser requests.
- MeshCore distances (dashboard and `!ping`): below 1 km in metres as before, from 1 km on with one decimal
  (e.g. 22.2 km) instead of three.
- Self-test 233.

## 1.8.182 – 2026-12-08

- Answer bot: `!ping` gives the distance to the metre too – below 1 km in metres, otherwise km with three decimals
  (like the dashboard since 1.8.178).
- Self-test 232.

## 1.8.181 – 2026-12-08

- Overview: the tile *Next passes* gets two tabs – *Decodes* (default: what the scans decoded, the same entries as
  *Decodes from the scan* under Scan, newest first, every 15 s while a scan runs, otherwise every minute; a click opens
  the hit) and *Next passes* (as before). The chosen tab is remembered; the tile leads to the card that fits the tab.
- Screenshots of the scan page and the room server from 1.8.180 shrunk with `devtools/shrink_screenshots.sh`
  (452 → 136 KB and 120 → 37 KB; the scan page was over the 400 KB limit).
- Self-test 231.

## 1.8.180 – 2026-12-08

- README: new screenshots of the scan page and of the MeshCore room server.

## 1.8.179 – 2026-12-08

- MeshCore telemetry: if a node sends more than one temperature on the same channel, they are labelled – the last one
  is the temperature inside the processor chip (MeshCore always adds it last), the ones before come from sensors of
  the device (e.g. the NTC in the T1000-E): *Temperature (sensor)* and *Temperature (chip)*.
- MeshCore node card: *☆ Add to my contacts* (and the other contact buttons) no longer makes the page jump up – the card
  stays as it is until the new one is loaded, and the scroll position is kept.
- Self-test 230.

## 1.8.178 – 2026-12-08

- MeshCore distances to the metre in the dashboard (lists, node card, mouse-over): below 1 km in metres, otherwise
  km with three decimals. The `!ping` answer keeps whole km (short message).
- Self-test 229.

## 1.8.177 – 2026-12-08

- Notices: *acknowledge all* set the "resolved" time anew on every event, even long-resolved ones, so an event could
  stay longer than 7 days. Now only open notices are touched, events age from when they happened, and old ones are
  cleaned up on the next listing.
- `data/notices.json` written compact (no indentation, about 15 % smaller) – it is rewritten whole on every notice.
- MeshCore lists (heard nodes, adverts, messages): distance from the same own position as in the node card and in
  `!ping` – the companion node's position, else a room server on the Pi, else the locator. Before, the lists used
  the locator centre only, so the same node could show 3 km in the list and 0 km in its card.
- Self-test 228.

## 1.8.176 – 2026-12-08

- MeshCore node card: the section *Owner info* gets the same highlighted box as telemetry, status, neighbours and ping.
- Self-test 227.

## 1.8.175 – 2026-12-08

- README: screenshot of the MeshCore node card (repeater with telemetry, status, owner info and ping).

## 1.8.174 – 2026-12-08

- Answer bot: `!ping` in a channel now gives the distance too. Channel messages carry only the sender's name, so the
  node is looked up by its name – only if exactly one node has that name; with several of the same name the distance
  is left out rather than guessed.
- Self-test 226.

## 1.8.173 – 2026-12-08

- MeshCore: *📶 Ping* also for companions (and every other node type). Companions forward nothing, so a trace never
  comes back from them; instead Hesperos uses MeshCore's path discovery (command 52): the node answers itself and
  reports the path there and back, shown in the node card with the round trip time. A node that gives its telemetry
  to nobody does not answer – the card says so.
- Self-test 225.

## 1.8.172 – 2026-12-08

- MeshCore node card: owner info of repeaters and room servers (owner's text, firmware, name on the node; binary
  request type 7, for logged-in users incl. guests) as its own section with the button *👤 Owner*.
- *⬇ Request everything*: status, neighbours, telemetry and owner one after the other with one login.
- One login for all requests: the password stays only in the browser while the card is open (never on the Pi);
  the Pi remembers the login for 15 min in memory and asks without logging in again, logs in once more when the node
  stops answering. The card shows "logged in as guest/admin" with *Forget password*.
- Self-test 224.

## 1.8.171 – 2026-12-08

- MeshCore: messages show the distance of the sender (new column), and adverts without a position of their own take
  the known position of the node – so the distance is there in both lists. Based on the node list or, if needed, the
  node's last advert with a position; for channel messages via the sender's name.
- README, hardware: power supply (at least 3 A, better 5 A), active USB hub, data cables, Pi 5 as recommendation,
  MeshCore node and SSD.
- Self-test 223.

## 1.8.170 – 2026-12-08

- FM/AM audio on demand: the scan analysis no longer writes an FM/AM audio file for every VHF/UHF hit and every
  10 m/11 m FM hit in advance. The hit card has always computed the sound from the I/Q recording when you listen
  ("Reception", tunable), and the recording stays as long as the hit – the extra file only cost SD writes and space.
  APRS/POCSAG are still decoded, in memory. Existing audio files stay until their hit is deleted.
- Self-test 222.

## 1.8.169 – 2026-12-08

- MeshCore: a node that moved showed its old place on the maps although its new advert had been received. The
  position from an advert now goes straight into the node list (maps, node card, distance) – until now it only got
  there through the companion's contact list. An older contact list or a late copy of an older advert no longer
  sets the old position back.
- Scan: new card **"Decodes from the scan"** – watch what the scans decode, much like the decoder list in Live: the
  plausible decoder results of the hits of the last 24 h (FT8/FT4, CW, RTTY, packet, POCSAG, SSTV with picture …),
  newest first, refreshed every 20 s while the card is open. It only reads results that exist anyway (no stick, no
  extra computing); while a scan runs a hint with the turning VFO knob says that entries arrive after each window
  has been analysed. A click opens the hit.
- Self-tests 220, 221.

## 1.8.168 – 2026-12-08

- Diagnostics, step 1 of bundling database writes: `db_writes.txt` counts the writing SQL commands and commits per
  database, table and place in the program – for the web server and the scheduler, per hour, only counters, no
  contents. Each commit is a write to the SD card; this shows what is worth bundling (the database log file was
  written up to 10 000 times an hour).
- Diagnostics: `ui_prefs_changes.txt` shows which view settings change how often (`ui_prefs.json` was rewritten
  up to 120 times an hour).
- Self-test 219.

## 1.8.167 – 2026-12-08

- MeshCore node card of a repeater or room server: **📶 Ping** – is it reachable right now? A MeshCore trace runs
  along the path of its last advert to the node and back; the card shows reachable or not, the round trip time and
  the SNR at every hop with the repeater names. Companions cannot be pinged this way (they do not relay).
- Fewer journal entries: whether the clock is synchronised is now asked directly from the kernel (adjtimex) instead
  of `timedatectl`, which started the systemd-timedated service via D-Bus about 60 times an hour, each time with
  three lines in the system journal.
- Self-test 218.

## 1.8.166 – 2026-12-08

- MeshCore: messages the companion hands over after (re)connecting – queued while the Pi or the node was away, older
  than 2 minutes – no longer trigger the answer bot or watchlist notifications. After a restart the bot answered old
  commands all at once. They still appear in the message list.
- Node card: telemetry, status and neighbours are set off as sections with a heading and the time of the request.
- Node card: the public key shows only its first 15 characters (the whole key on mouse-over); "Copy" still copies
  the whole key.
- Self-test 217.

## 1.8.165 – 2026-12-08

- MeshCore node card of a repeater or room server: two new buttons.
  - **Status:** battery, running time, noise floor, last RSSI/SNR, packets received and sent (flood/direct),
    duplicates, airtime (with share of the running time), receive time and send queue.
  - **Neighbours:** which repeaters it hears directly, with SNR and how long ago (up to 40, fetched page by page).
  - The last result of each is kept and shown when the card opens. If a node does not answer without a password,
    the password field appears; "Log in and request again" repeats the last request with it.
- Companion settings, "Behaviour": **ID size in the path** – 1, 2 or 3 bytes for your own messages (companion
  command 61, firmware 1.14 or newer; all repeaters on the way need 1.14 or newer). The companion does not report
  the value back, so the dashboard shows the one last set here ("unknown" until then).
- Paths with 2- or 3-byte IDs are read and resolved to repeater names like 1-byte ones (checked).
- Log: `mesh_status` and `mesh_neighbours` (with result and, after a login, its outcome).
- Self-test 216.

## 1.8.164 – 2026-12-08

- MeshCore node card, new lines:
  - **Paths (30 days):** every different path its adverts took, with how often and when last (repeater names
    resolved like the route; "?" = best guess).
  - **Signal history:** a small SNR curve of the last adverts (up to 60 in 30 days) and adverts per day (14 days).
  - **Node's clock:** how far its clock is off compared with the Pi (from the time stamp in its adverts); "not set"
    when it shows a date years off.
  - **Public key:** the whole key with a copy button.
- Copy buttons now also work when the dashboard is opened over plain http in the home network (the browser only
  allows the clipboard over https; a fallback is used).
- Self-test 215.

## 1.8.163 – 2026-12-08

- Schedules: ↑/↓ at every schedule changes the order. When schedules overlap, the one higher up applies (as
  before – now you can choose which one); a hint below the list says so.
- Schedules: the names you give them are no longer translated in the English dashboard ("Nacht" stayed "Nacht").
- MeshCore: the Pi remembers which node wants a password for telemetry (only yes/no – never the password): its
  card shows the password field right away. If a request without password works again, it is forgotten.
- MeshCore: an open node card closed by itself when the list refreshed and its row could not be found again (a
  name only known from messages, or the node moved in the list). It now stays open – found by key or name, and
  otherwise left where it was; it closes only with ✕, a second click on the name or a tab switch.
- Node card: the node's coordinates are shown (new line "Position"), and a GPS fix in its telemetry shows its
  coordinates instead of "present (not shown)" – the node broadcasts them itself and the map in the card shows the
  point anyway.
- Self-test 214.

## 1.8.162 – 2026-12-08

- Diagnostics: `journal_top.txt` shows who writes how much into the system journal – lines and KB per program and
  service in the last hour, plus the journal size – through the root helper (new command `hesperosdx-sys
  journaltop`, read-only). Message texts appear only as patterns from systemd, sudo, logind and cron, with numbers
  and IDs masked; nothing from other programs.
- MeshCore: when a list refreshes while a node card is open in it, only the changed rows are swapped – the card
  stays where it is the whole time, so the page no longer jumps. If its row is gone (another page), the card closes.
  Works for every list with clickable names.
- Answer bot in a channel: the answer starts with `@[sender] ` – the same mention the MeshCore apps use for
  "reply", so the sender sees it highlighted. The "pong Name" at the start of the signal report is dropped there,
  which leaves more room for the report. Direct messages stay as before.
- Node card, telemetry: the "default password" tick is gone (`hello` is only a default on room servers). Instead,
  when a request brings nothing, a password field with "Log in and request" appears below the button (Enter works
  too). The password is only used for that login – never stored or logged.
- Telemetry login is more patient (at least 20 s, up to 60 s for the answer), and if it went out over a stored
  route without an answer, the route is reset and the login sent once more as flood – a stale route was the likely
  reason why a login with the right password got no answer while the phone app succeeded.
- Self-test 213.

## 1.8.161 – 2026-12-08

- "Check for a new version" by hand no longer sends a mail/push when it finds one – whoever clicks is looking at
  it. The notice in the dashboard still appears. The automatic (unattended) check reports as before.
- MeshCore: with a node card open below a row (e.g. with its map), the page no longer jumps up when the list
  refreshes (every 15 s); the card is put back at once and the scroll position kept.
- MeshCore: switching tabs in the companion or room server block closes an open node card.
- MeshCore: opening the "🔍 Search" tab puts the cursor into the search field.
- Node card: the tick for the default password sits directly below "Request telemetry" and names the password
  (`hello`, the MeshCore default guest password). "No answer to the login" now says what it usually means: the
  default password does not apply on that node (repeaters usually do not answer a wrong password at all).
- Self-test 212.

## 1.8.160 – 2026-12-08

- Overview, next passes: "not selected" and "preview only" are gone – only "recorded" is still shown; the other two
  said nothing useful and took space. The line below the list (preview) stays.
- MeshCore ★ Contacts: the node card opens directly below the clicked contact (not below the whole list); clicking
  it again closes it.
- Node card on phones: the details table used the full width of the card again (long lines were cut off on the
  right), and the turning VFO knob no longer stays behind under a card that has finished loading.
- Node card: if a telemetry request brings nothing, a tick "Request telemetry with the default password" appears
  next to the button. With it, Hesperos first logs in to the node with the MeshCore default guest password
  (`hello`) – many repeaters only give telemetry to logged-in users – and then asks. Login only works for contacts
  of the companion node, so a node that is not a contact is added for the login and removed again afterwards. If the
  node has its own password, the card says so.
- The map in the node card places your QTH at the position your own companion node announces (or a room server on
  the Pi); the centre of the locator square was several km off. The locator is only used if no position is set,
  and the note below the map says which one it is.
- Node card: "Heard via" showed only the short key (e.g. "F6") when it fits several repeaters; now the name of the
  matching repeater nearest to the Pi is shown (it is the last hop), marked with "?" when it is a best guess. A new
  line "Route" shows the whole path of the last advert from the node to the Pi with the repeater names.
- Search tab: typing a new search removes the card of the previous one (with "No node found." the old card stayed).
- Self-test 211.

## 1.8.159 – 2026-12-08

- Live RTTY decodes continuously: tone pair and baud rate are measured once, then a decoder with memory runs on
  instead of re-decoding an 8-second chunk every 8 s (characters at the chunk edges were lost and one report fell
  apart into many entries). A transmission flows into one entry; after a pause in the signal (or a minute without
  new characters) a new entry begins. Noise gives no text salad.
- Diagnostics: `io_all.txt` lists the SD writes of all processes on the Pi (not only Hesperos DX) – in 10 seconds
  and since each process started – through the root helper (new command `hesperosdx-sys iowho`, read-only, only
  program name and PID). This should show who writes the remaining ~1.4 GB per day.
- MeshCore: a click on a node name opens its card right below the row in the same list instead of jumping to the
  search tab; click again or ✕ closes it, and it stays in place while the list refreshes. The contacts tab shows the
  card below the list.
- MeshCore: names only known from messages (nothing else known about the node) are no longer clickable. Looking up a
  name now only accepts that exact name – before, the first search hit was taken, so a click could open a
  different node.
- Requesting telemetry only refreshes the telemetry part of the card – the card no longer rebuilds (and an open
  map stays open).
- Self-test 210.

## 1.8.158 – 2026-12-08

- Browser back button: every change of tab and sub-tab is in the browser history, so "Back" returns to the previous
  view in Hesperos instead of leaving the page (also the back gesture on phones). At the start an extra entry keeps
  the first "Back" in Hesperos with the hint that one more leaves the page.
- MeshCore: "★ Contacts" is its own tab (with the note of each contact); a click opens the node card under
  "🔍 Search". The search tab itself no longer lists the contacts.
- Node card: "🗺 Map" opens a map inside the card – node, QTH and optionally the radio route (last or last 5 adverts) –
  instead of jumping to Heard → Stations, which was confusing.
- Underlined names in messages that the Pi only knows from messages (no advert received) did nothing on a click; now
  the search opens with the name and says so.
- Live: a chosen favourite stays shown in the favourites field while Live is on its frequency, so it is clear what is
  on air there; tuning away clears it.
- Backups: while the list of stored backups is being read (USB stick, share, server), a larger turning VFO knob shows
  that something is happening.
- Self-test 209.

## 1.8.157 – 2026-12-08

- MeshCore node card: "📡 Request telemetry" asks the node through the companion (MeshCore telemetry request; Cayenne
  LPP answer). Values such as voltage, temperature, humidity, pressure or light are shown with the time and the last
  answer is kept (up to 20 per node, only on request). A GPS position in the telemetry is shown as "present" only. If
  the node does not answer, the card says that it may allow telemetry only for logged-in users.
- Node card: "announces no position" although the node shares a fixed position – the contact record had 0/0 or none;
  the position now also comes from the node's adverts (card, distance, map, radio route, `!ping`).
- MeshCore figures with one decimal sign: German "869,618 MHz · 62,5 kHz", "SNR 12,25 dB", positions as
  "49,301 / 10,586" (before dots and commas were mixed).
- Schedules: a "Details" button per schedule shows what it sets – profile, every band with its modes, antenna, days
  and times, period and the time zone it was created in.
- Live: RTTY, NAVTEX and weather fax tuned to the listed centre frequency (±700 Hz, USB) are retuned to the right dial
  frequency – RTTY/NAVTEX 1.5 kHz, weather fax 1.9 kHz lower (e.g. DWD RTTY 7646 → 7644.5 kHz) – with a hint. This
  applies to typed frequencies, Live start and favourites (saved favourites are corrected on update); tuning step by
  step through the centre is not changed.
- Self-test 208.

## 1.8.156 – 2026-12-08

- MeshCore search: a click on a name in *Adverts* showed "Node unknown" for nodes that are not in the companion's
  contact list (only heard as adverts). Search, node card, distance, "Show on map" and the radio route now also know
  these nodes (from their adverts); repeaters known only from adverts are used for the radio route too.
- Node card: "first / last heard" and "last advert" with the year.
- Unfolding a MeshCore block (companion or room server) always starts with its first tab.
- Date fields (schedule period, Termine): a click anywhere in the field opens the calendar.
- Weather fax sharper: full width of 1809 pixels per line (IOC 576; before reduced to 1200) and a wider filter
  (1000 Hz instead of 600 Hz) – fine lines and figures on the charts stay readable.
- Self-test 207.

## 1.8.155 – 2026-12-08

- MeshCore node card: "🗺 Show on map" (for nodes that announce a position) opens Heard → Stations → map in the
  mesh view, selects the node and zooms to it. On the map a click on a node selects it too.
- Radio route on the map (optional, "Show radio route"): the path of the last advert – or the last 5 – from the node
  via the repeaters to the QTH. The path only holds the start of each repeater's key (usually one byte), so several
  repeaters can match: the route is resolved backwards from the Pi, taking the matching repeater that fits
  geographically; such hops are dashed and their tooltip names the other candidates. Repeaters without a position
  leave a dashed gap and are named in the line below the map.
- Room server notice board: author names open the node card in the room server's own search (and show the short
  info on mouse-over), like the other lists.
- GitHub self-test may run 40 minutes instead of 20 (it already took 15½).
- Self-test 206.

## 1.8.154 – 2026-12-08

- MeshCore: new tab "🔍 Search" in the companion block and in the room server block. Search a node by part of its
  name or the start of its key; the card shows everything the Pi knows about it: type, distance (from the companion
  position, else room server, else locator – coordinates are not shown), first and last heard, last advert, adverts
  (all and last 30 days), SNR and RSSI (last, best, average), hops (last, usual, fewest), the repeater it usually
  comes through, earlier names, messages from it (count and the last five), and whether the answer bot has blocked
  it. Buttons: "☆ Add to my contacts" (own list in Hesperos with a note, up to 200, nothing used on the node), "Save
  as contact on the node" (MeshCore contact on the companion – only sent if it is not there yet), "✉ Direct
  message", "Report when he is heard" (watchlist). With an empty search field the tab lists my contacts.
- Node names in the lists (messages, heard nodes, adverts) show a short info on mouse-over (type, km, last heard,
  SNR); a click – on the phone a tap – opens the card.
- Self-test 205.

## 1.8.153 – 2026-12-07

- Answer bot `!ping`: no repeater chain any more, only the number of hops – with 9 hops the chain filled the
  message and the device cut off the rest. The distance to the sender now comes right after SNR and RSSI
  ("37 km entfernt", or "km ? (deine Position fehlt)"), then hops, the Pi's locator, the time received; "Flood" comes
  last, so it is the first to go when space is short.
- Self-test 157 adjusted.

## 1.8.152 – 2026-12-07

- Answer bot limits, as a protection for the mesh:
  - per sender and command at most 5 answers per hour (still at least a minute apart; before: one per minute
    without an hourly limit);
  - all answers together at most 10/20/30/60 per hour, chosen under *Answers per hour* (default 20; before: 10 in
    10 minutes);
  - *Test mode 1 h* lifts both limits for an hour and then switches back by itself (blocks stay);
  - anyone asking over their limit three times within 10 minutes is blocked automatically: first 1 h, then 3 h,
    6 h, 12 h, 24 h, 1 week, then permanently; 30 days without a block reset the level. *Blocked senders* lists them
    with *Release*. Blocks survive a restart (`data/meshbot_blocks.json`, written only when a block changes). Blocked
    senders are ignored silently; blocking, releasing and test mode are logged. Senders from private channels are
    stored without their name.
- Self-test 204.

## 1.8.151 – 2026-12-07

- SSTV watch on 6 m, 2 m and 70 cm with the RTL-SDR stick: new SSTV segments 50.300, 144.500 and 433.700 MHz (the
  VHF/UHF frequencies of the RDRC New Year's SSTV Marathon; the update adds them to an existing band plan). The
  stick records only a narrow 48 kHz window like shortwave via the stick (≈ 90 MB in memory for 2 minutes instead of
  about 2 GB), with its own gain instead of direct sampling. The marathon does not say FM or SSB, so the watch tells
  them apart by the signal (FM is symmetric around the frequency, SSB only above it) and tries the other one if no
  image comes out. SSB stations are tuned coarsely first, because a stick without correction is often 1–2 kHz off
  at 144 MHz. If only SSTV is selected in a band, the wide windows of that band are skipped.
- MeshCore: the tab "✎ Write" is now called "✎ Send".
- Answer bot: "Understand commands without !" (1.8.150) did not work – the web server only passed messages starting
  with ! to the bot. Fixed.
- Answer bot `!ping`: the distance is measured from the position set on the companion node, else from a room
  server at the Pi, else from the locator (before: always the locator). If the sender's node announces no position,
  the answer says so ("km ? (deine Position fehlt)"). The time received is the Pi's local time (e.g. "21:40 MEZ").
  Only the distance is sent, never the position itself.
- Self-test 203.

## 1.8.150 – 2026-12-07

- Schedules with a period: optional "valid from" and "valid until" dates (in the time of the schedule, UTC or Pi
  local time). A window across midnight belongs to the day it starts, so "until 31 Dec" includes the night into
  1 Jan. The next start is shown even weeks ahead; after the last day the list says "period over". Made for events
  such as the RDRC New Year's SSTV Marathon (14–31 Dec): the schedule switches itself on and off.
- MeshCore companion: writing and sending adverts moved into their own tab "✎ Write" (shown while the node is
  connected). Before, the writing box sat above the tabs, so the lists jumped when switching. "Reply" and
  "direct message" open the tab.
- MeshCore answer bot: new switch "Understand commands without !" (off by default). Then "ping", "Status?" or
  "wetter" alone are answered like "!ping" – only if the message is the command word alone, so a sentence such as
  "ping me later" gets no answer. The switch is logged with the other bot settings.
- Self-test 202.

## 1.8.149 – 2026-12-07

- Schedules choose a profile from *Bands & modes* instead of single bands. While a schedule applies, its profile
  sets the bands **and** the modes (before only the bands – e.g. SSTV only by day was not possible). Changing the
  profile changes the schedule with it; the profile of each schedule can be switched in the list. A profile that
  a schedule uses cannot be deleted (the message names the schedule). Without any profile, the add form explains
  where to create one and the save button stays disabled.
- Update: existing schedules get a profile – an existing one with exactly these bands and modes, otherwise a new
  one named after the schedule, with the modes of the current selection, so nothing changes in what is scanned.
- Self-test 201.

## 1.8.148 – 2026-12-07

- MeshCore: the tab rows of the companion and the room server cards have a coloured background now, and the
  active tab is filled with the accent colour, so it is clear where the tabs are and which one is open.
- Self-test 200.

## 1.8.147 – 2026-12-07

- SSTV watch on all frequencies of an SSTV segment (before: only the first). Frequencies within 8 kHz share one
  receive window: one short probe, and if a frequency is active, one long recording from which every active
  frequency is decoded on its own.
- Band plan with the frequencies of the RDRC New Year's SSTV Marathon (14–31 Dec 2026): 3.730/3.733, 7.165/7.171,
  10.132/10.144 (narrow), 14.227/14.230/14.233/14.235, 21.337/21.340; new SSTV segments on 17 m (18.117) and 12 m
  (24.927) for the narrow MP-N modes. The update adds missing frequencies to the SSTV segments of an existing
  `config/scanner.json`; frequencies added by hand stay. (6 m, 2 m and 70 cm SSTV are not watched yet – that needs
  the RTL-SDR path.)
- Backup and system update: the hour is the Pi's local time, while the dashboard shows times in UTC – so "at 3" did
  not match "Last backup 02:05 UTC". When times are shown in UTC, the UTC hour now stands below the field
  ("= 02:00 UTC"); the backup hour is labelled "Pi local time" like the restart hour.
- Self-test 199.

## 1.8.146 – 2026-12-07

- Fix: after an update the dashboard could stay as bare text ("Verbinde …", no colours, nothing works). The new
  `VERSION` file is on the card while the old web server still runs; the page saw the new number, reloaded after
  2.5 s and hit the web server in the middle of its restart – the page came, stylesheet and scripts did not. More
  likely on a fast Pi (Pi 5). Now the status reports the version the running web server started with, so the page
  only reloads once the new server answers. In addition, if the stylesheet or a script does not arrive, the page
  reloads itself after 3 s (at most 5 times in a row).
- Self-test 198.

## 1.8.145 – 2026-12-07

Profiles in *Bands & modes*, step 1 of 2:
- A selection of bands and modes can be saved under a name (*Save selection as a profile*, e.g. "HF day", "HF night",
  "SSTV marathon") and set again with one choice from the list *Profile*. *Delete profile* removes it; the current
  selection stays.
- No second place for bands: a profile is not stored as "active". The profile that matches the current selection
  exactly is shown; after a change by hand the list says *own selection*. Switching from an own selection to a
  profile asks first, because the own selection is replaced.
- Logged as `band_profile_saved`, `band_profile_applied`, `band_profile_deleted`.
- Step 2 (next): schedules choose a profile instead of their own band chips; existing schedules are converted.
- Self-test 197.

## 1.8.144 – 2026-12-07

- Time entry: every time field (schedules, SSTV events, end of the Live continuous watch) is now two small lists,
  hour : minute in 5-minute steps, instead of the browser's time field (as wide as the card, picker only at the far
  right, and after the minute another click somewhere). Every choice is taken at once. A time with other minutes
  (e.g. 18:47 from before) stays selectable; fields without a default can be left empty ("––").
- Satellite passes: satellites with priority 0 ("never") are no longer shown in the pass list at all (before:
  greyed out), to save space. They stay in *Satellite priorities*, where they can be switched on again.
- Overview, *New for the logbook*: up to 10 entries in the same rows as *Stations heard* next to it, so the tile is
  filled (before: 5).
- Self-test 196.

## 1.8.143 – 2026-12-07

- The evaluations after a scan (`analyze_recordings`, `analyze_fm`, `analyze_vhf`, `decode_recordings`, `decode_rds`)
  only take new hits. Before, each went through every hit in the database after every scan – thousands by now –
  and checked its files. Each now remembers up to which hit number it is done (`meta`, keys `done.*`); the first
  run takes all as before. Deleting hits lowers the marks, because SQLite then hands out those numbers again.
  `analyze_vhf` still looks at the last 3 days again (APRS/POCSAG check when multimon-ng arrives later).
- Stick register: the comparison with the plugged-in sticks only takes the lock file when something changes.
  Dashboard, scheduler and Live called it about once a second, each time with the lock.
- System history: the writes of a finished program are no longer counted again at the program that started it
  (Linux adds them to the parent when the child ends). The split "of which: …" no longer shows the same scan three
  times (scanner, run_cycle.sh/bash, scheduler). Older entries in the history keep the old values for 24 h / 7 days.
- Self-test 194, 195.

## 1.8.142 – 2026-12-07

One source for every hit: the I/Q recording. Spectrum and audio are made from it when you look or listen.
- The evaluation after a scan no longer stores USB/LSB audio files and spectrum images for hits that have an I/Q
  recording. The dashboard already computed both from the recording (tuneable spectrum, listening with any
  sideband and offset); the stored files were only used as a fall-back. On the card this saves two audio files and
  one image per hit.
- The decoders find DTMF and the dominant tone from audio computed in memory instead of reading the USB/LSB files.
- The tuneable spectrum the dashboard draws on demand is cached in the RAM folder (`/dev/shm`, `spec/`, the last
  300) instead of `reports/`; the old cached copies in `reports/` (`*_spectrum3*`) are removed by the clean-up.
- Only FT8/FT4 hits (no I/Q recording since 1.8.139) still get a stored spectrum image, now at 900 × 450 pixels
  instead of 1400 × 700 – enough to see everything, about half the size.
- Older hits keep their stored files.
- Self-test 193.

## 1.8.141 – 2026-12-07

- Waiting is visible everywhere: every text that ends in " …" while data are on their way – "updating the other
  satellites …", "calculating the other satellites …", "fetching …", "checking …", "Connecting …", "waiting for the
  first packets …" – gets the turning VFO knob behind it for as long as it stands there. This works for every such
  place, also future ones; not in buttons, lists, messages with their own hourglass, or where "…" only shortens a
  text (class `no-wait`).
- Self-test 192.

## 1.8.140 – 2026-12-07

Fewer SD card writes, scan recordings (step 2 of 2):
- Hits of narrow modes (CW, SSB voice, beacon, digital, WSPR, SSTV, carrier) keep only a 12 kHz slice around the
  hit (±6 kHz) instead of the 48 kHz window – a quarter of the size. That is exactly what the spectrum image, the
  decoders and listening use anyway; only the tuneable spectrum at the hit now shows ±6 kHz instead of ±24 kHz.
- Every hit recording is made in the RAM folder first (`/dev/shm`, `stage/`) and only the finished version goes to
  `recordings/` before the hit is saved. The slice is computed so that every reader (dashboard, evaluation,
  decoders) finds the hit at the same place as before – including the I/Q conjugation and ppm correction of
  `config/scanner.json`; the sideband stays the right way round.
- Wide modes (FM, AM, satellites, FM broadcast, unknown) are kept as before. Older recordings stay as they are.
- Recordings left in the RAM folder (scan cancelled) are deleted after 2 hours.
- Self-test 191.

## 1.8.139 – 2026-12-07

Fewer SD card writes, scan recordings (step 1 of 2):
- FT8/FT4 hits keep no I/Q recording any more. The cycle the FT8/FT4 watch decoded goes to the RAM folder
  (`/dev/shm`, `hits/`) instead of `recordings/`; the evaluation makes the spectrum image from it and then deletes
  it. No USB/LSB audio is made for FT8/FT4 either. The hit shows the messages and the spectrum image, without
  listening (also not in practice mode). On the test Pi each cycle wrote about 3 MB to the card.
- WSPR and all other modes keep their recording as before. Older FT8/FT4 hits keep theirs until the clean-up.
- Raw data left in the RAM folder (scan cancelled before the evaluation) are deleted after 2 hours.
- The evaluation no longer prints "FEHLT" for FT8/FT4 hits whose raw data are gone on purpose.
- Self-test 190.

## 1.8.138 – 2026-12-07

- English dashboard: the first tab of the MeshCore companion card is called *Messages* (was *News*). The RDS
  programme type "Nachrichten" stays *News*. For such words a place can now carry its own translation (`data-en`),
  which comes before the general one.
- Self-test 189.

## 1.8.137 – 2026-12-07

- MeshCore moved to *Reception*: the cards *MeshCore room server* and *MeshCore node (companion)* now have a view of
  their own, *Reception → MeshCore* (before: *Heard → MeshCore*). The overview tile, the 📌 mark for a new
  notice-board post (now on the *Reception* tab) and the live refresh follow. The map of the nodes stays under
  *Heard → Stations* ("Mesh"). A saved card order of the old place does not carry over – the room server is on top.
- Self-test 188.

## 1.8.136 – 2026-12-07

Fewer SD card writes, step 3 (database):
- Callsigns heard in Live are collected and written to the station list once a minute in one go, instead of once
  per FT8 cycle (240 writes an hour during a continuous watch). Watchlist alerts still come at once; only the
  *Stations heard* list shows a new callsign up to a minute later. When the web server stops (restart, update) the
  collected callsigns are written first.
- `scanner.db` connections of the frequent writers (web server, Live, MeshCore, scan, satellite pass, evaluation)
  use `synchronous=NORMAL`: in WAL mode the card is only forced to write (fsync) at a checkpoint, not at every
  change. The database stays intact on a power cut; at most the last few seconds are lost.

Fixes:
- *System → State → Raspberry Pi* no longer shows MAC addresses (Wi-Fi, cable, router access point) – they are not
  even read any more.
- English dashboard: the hints of the Wavelog and afu.tools cards, the mode badge of hits ("Carrier" instead of
  "Dauerträger"), "connected/not connected" of the cable and Wi-Fi in *Raspberry Pi*, and the radio-weather summary
  from afu.tools (known phrases translated; if an unknown German phrase is left, the line is hidden in English –
  the numbers and the table say the same). In general, translations of text in front of a link or bold text no
  longer fail because of a space at the edge.
- Self-test 187.

## 1.8.135 – 2026-12-07

Fewer SD card writes, step 2:
- The progress of scans and satellite passes (`runtime_status.json`) now lives in the RAM folder (`/dev/shm`, see
  `bin/rundir.py`) instead of `data/`. On a test Pi it was rewritten about 280 times an hour during a pass. Every
  writer (scan run, pass, scheduler, web server) recreates the folder if logind emptied it. The old copy on the card
  is removed when the web server starts; the diagnostics package takes the file from the RAM folder.
- The scan-duration estimate (`data/scan_estimate.json`, used by the scheduler so that no pass has to break off a
  scan) stays on the card – it should survive a restart – but is only written when the duration changes, or once a
  day to keep it valid.
- Not moved, on purpose: the lock files (`scan.lock`, `cycle.lock`, …) are only opened for locking and not written,
  and the health state is already saved at most every 10 minutes unless something changes.
- Self-test 186.

## 1.8.134 – 2026-12-07

Fewer SD card writes, step 1:
- The web server no longer writes every successful request to the system journal, only errors (status 400 and up).
  The dashboard's polling alone was about 2,400 journal lines an hour on a test Pi.
- The view profile (`data/ui_prefs.json`) is only rewritten when a value really changed, and the browser no longer
  sends values the Pi already has.
- Wi-Fi self-repair: once the connected network is known as the main Wi-Fi, the list of saved connections is only
  fetched again when the network changes – before, it ran every minute through `sudo` (three journal lines each,
  about 1,400 calls a day).
- Self-test 185.

## 1.8.133 – 2026-12-07

- Satellites with priority 0 ("never") on all their channels: greyed out and struck through in the pass list with
  "never (priority 0)", and no longer shown under *Next passes* on the overview. In *Satellite priorities* the rows
  set to "never" are greyed as soon as you choose it. Any satellite setting refreshes the overview's passes at once.
- `.gitignore`: helper and key files in `config/` (`.backup_key` – the password of the encrypted credentials –,
  `.web_settings.lock`) are never offered for a commit and no longer show up as "changed files" in the diagnostic
  package.
- Self-test 184.

## 1.8.132 – 2026-12-06

- MeshCore settings, step 2 for the companion: the *⚙ Settings* tab of the MeshCore card now has the sections
  *General, Radio, Behaviour (with Advanced), Channels, Maintenance*, like the room server.
  - Position from a map click, exact or rounded to about 1 or 10 km.
  - Radio values only shown. The radio can be switched between the two fixed profiles, only with a dashboard
    password and a confirmation. The node restarts, and Hesperos checks for 10 minutes that it hears packets.
  - Behaviour from fixed choices: new contacts automatically or by hand only, position in the advert, who may ask
    for device values, position and environment sensors. Advanced: send acknowledgements twice. One setting is
    changed at a time, the others are kept, and the node's answer is checked.
  - Restart under *Maintenance*.
  - The command formats follow the official MeshCore Python library (meshcore_py).
- The reception check after a radio change is shared by companion and room server.
- Fix: the map under *Stations → Map* covered the callsign detail window. Maps now form their own layer, so their
  internal layers stay below windows and menus.
- Test node (`devtools/mesh_fake.py`) answers the new companion commands.
- Self-test 183 (178 adjusted).

## 1.8.131 – 2026-12-06

- Overview *Next passes* now looks like the pass list under *Reception → Satellites*: satellite with frequency, time
  window with "in …" / "in the sky now", elevation with direction and distance, and whether it is recorded.
- Fix the tile showing sometimes all satellites and sometimes only the selected ones, sometimes with other times.
  After a change (horizon, minimum elevation, selection, priorities) the other satellites are recalculated in the
  background. Until 1.8.130 their list was empty meanwhile, and the overview kept that half state for 2 minutes. Now
  the previous calculation stays visible until the new one is ready (without satellites selected meanwhile), and
  the overview asks again after 15 s while it runs.
- Notice board: the tick boxes and delete buttons only appear after *🧹 Tidy up* (button above the list, *✓ Done*
  ends it and clears the selection). In this mode a click anywhere on a row selects it, and selected rows are
  highlighted in red.
- Self-test 182.

## 1.8.130 – 2026-12-06

- Notice board: tick posts and delete them, or delete all at once (with confirmation). They are removed from the Pi's
  list only – on the room server and with the members they stay, MeshCore offers no way to delete there. A
  fingerprint of each deleted post (no text) keeps it from being added again when the server resends it.
- Device tabs (companion and room server) look like a proper tab bar: a line underneath, the active tab underlined,
  *⚙ Settings* right next to the others, scrollable sideways on a phone instead of wrapping.
- Self-test 181.

## 1.8.129 – 2026-12-06

- Fix: the MeshCore tile vanished from the overview in 1.8.128. The 24-hour limit it needs was moved into the part
  that is only recomputed every 2 minutes, so every quick refresh failed for MeshCore.
- MeshCore settings, step 2 for room servers and repeaters on USB: the settings tab now has the sections *General,
  Radio, Behaviour (with Advanced), Access, Maintenance*.
  - Position chosen on a map, sent exact or rounded to about 1 or 10 km.
  - Radio values are only shown; the radio can be switched between two fixed profiles (EU/UK narrow, EU old), only
    with a dashboard password and a confirmation. After the restart Hesperos checks for 10 minutes whether the node
    hears anything and says so clearly if not.
  - Advert intervals (neighbours, whole mesh) and advanced routing values from fixed choices, written at once and read
    back. Settings unknown to the firmware stay hidden.
  - Reset statistics; a note under *Send advert* that it goes across the whole mesh and when the node announces
    itself anyway.
- Test node (`devtools/mesh_fake.py`, room mode) answers the new settings.
- Self-test 180 (178 and 179 adjusted).

## 1.8.128 – 2026-12-06

- Overview much lighter on the Pi. The heavy parts took 5–7 s on a Raspberry Pi with 1 GB, mostly heard stations of the last 24 h and
  "new for the logbook". Recomputed every 15 s while the dashboard was open, that was about half a CPU core and made
  the continuous watch stutter (`live_gap`). Those parts, together with passes and propagation, are now recomputed
  every 2 minutes. Hits, MeshCore and notices still refresh every 15 s.
- Self-tests 172 and 179 adjusted.

## 1.8.127 – 2026-12-06

- Fix overview frozen on an old state (stations and MeshCore "1 h ago", passes still "in the sky" long after they
  ended). If one background calculation hung, no new one started. Now a calculation running longer than 90 s
  counts as hung: it is logged with the part it hung in (`overview_stuck`, at most hourly) and replaced. An error
  in MUF/foF2 no longer stops the whole overview. If the shown state is older than a minute, the overview says
  "as of … min ago".
- *Now* on the overview lists only hits from the last 3 hours (during a continuous watch it showed 13 h old ones).
- Phone: the header could get wider than the screen (version, notice counter, status text), so the browser shrank
  the whole page and the bottom bar lost its last button. Version and status text are now cut short instead, and
  the bottom bar always fits. On the overview, heard stations and MeshCore nodes stand one below the other, one
  line per entry.
- Self-test 179 (172 adjusted).

## 1.8.126 – 2026-12-06

- MeshCore: all settings now live in their own tab instead of between the messages. This is step 1 of the settings
  rework; no new functions yet.
  - The companion card gets a tab *⚙ Settings* next to *Messages · Heard nodes · Adverts*. It holds connection
    (node on USB), node (name, position, channels), answer bot and *Send to the website*. These are sections now,
    not fold-outs. While the tab is open, the write box is hidden.
  - A room server card gets the tabs *Notice board | ⚙ Settings*. A repeater shows its settings directly.
  - The chosen tab is remembered in the view profile (per device for room servers).
- Self-test 178.

## 1.8.125 – 2026-12-06

- Fix Nextcloud backup failing at the very end with "\".part\" is a forbidden file type … 400 Bad Request". The upload
  used the temporary name `….part`, which Nextcloud refuses. It is now `….uploading`, renamed when complete. The
  error now reads "The server rejects this file name" instead of "Connection failed".
- Fix the Nextcloud progress showing about twice the real size (e.g. "1.4 GB" for a backup of about 0.8 GB ticked).
  When rclone has to keep the backup in a temporary file, it counts the bytes going into the file and the bytes
  going up together. The display now shows the packed size as the total and only the upload as progress.
- Device values (telemetry) sent to the website: choose *at most every 15 min, once an hour, every 3/6/12 hours,
  once a day, once a week or once a month*. The default is now once an hour (fixed 15 min before); untick
  *Device values* to stop them. The last send per device is kept across restarts (`data/wpmesh_stats.json`, written
  only when values are sent).
- Self-test 177.

## 1.8.124 – 2026-12-06

- New: private MeshCore channels.
  - Under *Node configuration → Add channel* you can now create a private channel (random 128-bit key written into
    the node) or join one (key as 32 hex characters or the MeshCore app's `meshcore://channel/add?…` link).
  - A channel counts as private when its key is neither the one of *Public* nor derived from its name, so a
    private channel called "#…" is still private.
  - To share the key, enter the dashboard password again; key and link are then shown for 2 minutes. The key itself
    stays only in the node.
- Private channel messages never leave the Pi:
  - not sent to the website, even if the channel name starts with "#";
  - no watchlist mail or push;
  - removed from every backup copy, overwritten with `secure_delete`;
  - logged as "private" only, without name, sender or text;
  - the answer bot's channel names are left out of the diagnostic package;
  - not remembered as the chosen filter in the view profile.
- Without a dashboard password, private channels cannot be created or joined. Existing ones are hidden (count
  only) and cannot be written to.
- Messages are marked private in the database (new column `mesh_msg.private`), older ones too as soon as the channel
  is recognised.
- Test node (`devtools/mesh_fake.py`) now keeps real channel keys.
- Self-test 176.

## 1.8.123 – 2026-12-06

- *Download backup* now shows the turning knob on the button until the download really starts. The Pi sends the
  response headers only together with the first 64 KB of data, after the database copy and file list are ready.
  The browser therefore reports the download at that moment, not after a silent pause. A short-lived cookie
  (`hsp_dl`, no secret) tells the page that the file has arrived.
- Self-test 175.

## 1.8.122 – 2026-12-06

- Fix Nextcloud backup refusing to start ("SD card: not writable (Is a directory)", before: "only 0.0 GB free"):
  rclone leaves its temporary store as a *folder* after an interrupted run, and the clean-up could only delete files,
  so the whole SD card was skipped. Leftover folders and files are now removed before and after each upload.
- Self-test 174.

## 1.8.121 – 2026-12-06

- Fix backup target: choosing the USB stick deleted the server/cloud details (Nextcloud address, user, folder), and
  choosing anything else forgot the network share credentials. Now each kind keeps its last details. They stay in the
  form marked "saved, not in use", and the share is only unmounted. Switching back to the same server needs no new
  password, because the stored one is kept. Only *Disconnect* or *Remove* deletes anything.
- Fix Nextcloud temporary store: each place (backup stick, SD card) is checked on its own, so a full or hanging
  stick no longer spoils the choice. The message now names every place it checked with its free space or error.
  Before it said "only 0.0 GB free" even with a nearly empty SD card.
- Fix view choices not remembered: the period under *Propagation* (and the same for stations, logbook band, activity,
  log level and component, EiBi filters and MeshCore channel) was reset on every reload. Each such field now keeps its
  value in the view profile on the Pi, so another browser gets it too.
- Self-test 173.

## 1.8.120 – 2026-12-06

- The loading indicator is now a VFO knob: a knurled rim, a knob face with a highlight and a finger dimple. It turns
  back and forth like tuning. It is used for the hourglass in buttons, for running messages ("backing up …") and in
  the overview tiles. It is pure CSS in the colour of the theme, and slower when reduced motion is set.

## 1.8.119 – 2026-12-06

- Overview faster: it answers at once from a copy that is renewed in the background (once after the start, then
  every 15 s while someone looks at it). Before, the first call waited for all queries, which took up to 10 s on the
  Pi before anything moved.
  - The Pi values load in parallel instead of afterwards.
  - Each tile shows a spinner until the first data arrive.
  - New log event `overview_slow` records the time per part when computing takes longer than 3 s.
- Backups: single backups on the USB stick, the network share or the server can be deleted (*Delete* with
  confirmation, log event `backup_deleted`). Only backup files below the targets are accepted. This helps when the
  stick is full.
- Backup: the size is shown at every tick of the automatic backup as well, with the total of the ticked parts
  under both lists. Long tick labels no longer wrap below the box.
- Self-tests 171, 172.

## 1.8.118 – 2026-12-06

- *Back up now* shows its progress, next to the elapsed time:
  - while packing, the raw data read so far of the total (with %) and the packed size;
  - for a server/cloud backup the upload as rclone reports it (sent of total, %, speed, time left), read from
    rclone's statistics every 5 s;
  - "finishing on the server" at the end.

  A running backup is also a tile ("Backup 52 % · uploading · 31:20") in the Hesperos DX card under System → State
  and on the overview. Before, an upload of several GB to Nextcloud looked like a hang (25 min without a sign of
  life).
- System → State → Status: the "reload" button is gone. The card already updates itself every 30 s, and the time
  stamp now says so.
- Self-test 170.

## 1.8.117 – 2026-12-06

- MeshCore → website, new choice *Map*: every 15 min Hesperos DX sends the heard nodes that announce a position to
  the WordPress plugin "DO1GMT Mesh Map" 6.0.0 (`/wp-json/do1gmt-mesh/v1/nodes`). Each node goes with its full
  public key, type, hops and SNR of the last advert and the time last heard (last 30 days). The own node is
  included if it announces a position. Existing settings get *Map* added and it can be unticked.
  - New `mesh.map_nodes()`.
  - New log events `wp_map_sent` and `wp_map_failed`.
  - The status in the card has a line for the map.
- *Check connection* checks both plugins (LoRa Monitor and Mesh Map, as far as chosen), shows the result for each
  and sends the map right away. 404 and 409 say which plugin is missing or which source is switched off.
- Self-test 169.

## 1.8.116 – 2026-12-06

- Fix *Send to the website* (1.8.115): the once-a-minute run used the station name without loading its module. It
  failed every minute before sending, so packets only piled up ("0 sent · 26 waiting"), and the error went only to
  the log, not into the card. Sending works now. An error in this run now shows in the card and is logged once
  instead of every minute.
- *Send to the website*: the hint for HTTP 403 now says what to do (LoRa Monitor 0.10.1 or later accepts the role
  "SSTV-Melder").
- Self-test 168 runs the real minute loop of the web server.

## 1.8.115 – 2026-12-06

- MeshCore → website: new *Send to the website* in the MeshCore card. Hesperos DX sends what its MeshCore devices
  (companion, room server, repeater) send and receive to the WordPress plugin "DO1GMT LoRa Monitor" (0.10.0 or later,
  new REST endpoint `/wp-json/do1gmt-lora/v1/ingest`), without an MQTT server. What goes out is chosen from a fixed
  set: own transmissions, public channels, adverts (nodeinfo + position), device values every 15 min. Direct
  messages, private channels and notice board posts never go out.
  - The format is that of the Meshtastic MQTT bridge, so the plugin's importer, node filter and display work
    unchanged. IDs are the first 12 characters of the public key.
  - Packets are collected in RAM and sent once a minute in batches of up to 200. Without internet they wait up to
    1 h. The website access is the one from the SSTV export, and the password is never logged.
  - New mesh events (advert, sent, advert_sent, self_stats, server_stats) and new log events (`wp_mesh_set`,
    `wp_mesh_test_ok`, `wp_mesh_failed`, `wp_mesh_sent`).
- Self-test 167.

## 1.8.114 – 2026-12-06

- Answer bot: new setting *Language of the answers* (like the dashboard / German / English). Before, it always
  used the dashboard language.
- Answer bot `!ping`: the time in transit is the Pi's clock minus the sender's timestamp, so a clock that is off
  produced nonsense such as "47 s in transit" on a direct link. It is now shown only when plausible (at most 5 s
  direct, plus 5 s per hop) and is left out otherwise.
- Self-test 166.

## 1.8.113 – 2026-12-06

- Overview → *Now*: a propagation line shows MUF and foF2 (critical frequency straight up, the limit for NVIS) from
  afu.tools when radio weather is on. Next to it, *heard (1 h)* gives the lowest and highest shortwave band on which
  stations were decoded in the last hour. That span is measured and depends on which bands were scanned. It is not a
  calculated LUF, and the tooltip says so.
- Answer bot `!wx`: adds foF2 and "heard 80m–15m" after the MUF.
- MeshCore: the node ID (start of the public key) is shown in the companion's status line and in each room
  server/repeater box.
- Self-test 165.

## 1.8.112 – 2026-12-06

- Satellite priority: new button *Default settings*. It sets every priority back to default, removes "always first",
  switches "prefer passes in the beam" back on and deletes the collected statistics (recordings, hits, waiting time,
  channels without signal), so the rating starts from scratch. A notice under the button says this and that the
  rating needs a few days to become meaningful again. Selection, horizon, minimum elevation and gain stay. New log
  event `sat_prio_reset`.
- MeshCore answer bot: answers in several channels you tick (up to 8) instead of one. It always replies in the
  channel where it was asked. Public is not offered and is never answered, by name or at slot 0. The old single
  channel is taken over.
- Self-test 164.

## 1.8.111 – 2026-12-06

- Fix backup to Nextcloud: rclone cannot stream to WebDAV and kept the whole backup in `/tmp` – in RAM on the Pi.
  After about 400 MB it failed with "no space left", the Pi swapped hard, and the message wrongly blamed the server.
  The temporary file now goes onto the mounted backup USB stick, or else onto the SD card. If there is not enough room, the backup stops
  before it starts with a clear message. A full temporary store is reported as such, not as "no space on the server".
- Fix "Back up now": the time stopped (e.g. at 0:58) and no result appeared when one status request hung. Requests
  now have a 10 s limit and are retried, and the clock keeps running in the browser.
- Backup target: when backups do not go to a USB stick (network share, server/cloud), the target line is highlighted.
  The active target (stick, share, server) has a green frame. Each drive shows free space, how full it is and its state
  ("OK", or "read-only – check the file system").
- MeshCore sub-tab missing: the MeshCore data are now loaded once when the page opens and every minute while the card
  is still hidden. Before, the sub-tab only appeared when the page came to "Heard" by one particular route.
- Answer bot: `help` is one short message without "Hesperos" and without the node name (the app shows the sender
  already); `!status` starts with the state and the number of hops the request took.
- Logbook → Awards: an opened "missing" / "worked, not confirmed" list no longer folds up by itself on the next refresh.
- "Dashboard without password" is a yellow warning now (was a blue info that got lost among the others).
- MeshCore: "Send advert" buttons stand out; the message, node and advert tables have alternating row shades.
- Wi-Fi "Recent outages": the entries are translated in the English dashboard.
- PSK Reporter – last report: hovering over a locator shows distance and bearing from your locator.
- WSJT-X test packet after a restart: the last reported frequency lives in RAM and was gone, so the test went to
  20 m and OpenHamClock cleared its list. It now uses the band of the last FT8 hit in the database.
- Self-test 163.

## 1.8.110 – 2026-12-06

- Wi-Fi: a check no longer counts as "no answer" just because the router ignores pings. When the pings get no reply,
  Hesperos DX also tries a connection to the router (DNS, web interface); any reply, even a refusal, means the Wi-Fi
  works. A diagnostic package showed 58 "Wi-Fi lost" at −50 dBm, each one "back by itself" a minute later. New log
  event `wifi_ping_quiet` (at most once an hour, without addresses). Self-test 161.
- Web server memory: files (recordings, backups, images) are sent in pieces of 256 KB instead of being read whole
  into memory first. New log event `mem_jump`: when the web server's memory rises by more than 80 MB within 30 s,
  it notes once which request and which place in the program were running (at most every 10 min, read every 2 s
  from a small system file). Self-test 162.
- Overview: the "Idle" tile is left out – it only shows while a scan, Live or a pass is running. The Pi page keeps it.

## 1.8.109 – 2026-12-06

- Fix (found in a diagnostic package): during a *continuous watch* (Live without browser) a satellite pass that was
  due made the scheduler fail every 10 s with „KeyError: 'los'“ for the length of the pass – the pass was not
  recorded and the rest of that scheduler round (health check, scans) was skipped. Live is now asked to free the
  stick until the end of the recording, as intended. Self-test section 160.

## 1.8.108 – 2026-12-06

- Fix: the section *MeshCore* (and others that show up only with their data, e.g. *Logbook*) appeared under *Heard*
  only after clicking another section. The node is now asked as soon as *Heard* opens – also from *Hits* – and the
  section buttons are redrawn as soon as a card appears or disappears.

## 1.8.107 – 2026-12-06

- Overview: *Notices* moved to the very top, as one flat row (count, state, the open notices side by side); then the
  *Raspberry Pi*, *Now* and *Next passes*, *Stations heard* next to *New for the logbook*.

## 1.8.106 – 2026-12-06

- Overview, *Stations heard*: callsigns and MeshCore nodes are clearly two groups now – more space between them and
  a vertical dividing line; on phones each entry (name, then band/type and time) stays together as a block.

## 1.8.105 – 2026-12-06

- Overview: the time is shown only once, in the header – „as of …“ next to the title and the time in the
  *Raspberry Pi* tile are gone (a connection problem still shows there).

## 1.8.104 – 2026-12-06

- Overview, *Raspberry Pi* tile: receivers that are not plugged in are left out (a PMSDR without its sound card
  still shows, that is a problem). *System → State → Hesperos DX* keeps showing every receiver.

## 1.8.103 – 2026-12-06

- **MeshCore answer bot – `!ping` as a full signal report:** SNR and RSSI of the received packet, the number of hops
  with the names of the repeaters in between (where the short key is unique), flood or direct route, time in transit
  (from the sender's time stamp) and time received – e.g. `pong DL1ABC · SNR +6,5 dB · RSSI -98 dBm · 2 Sprünge über
  Rpt Hesselberg>KATIT R3 · Flood · 3 s unterwegs · empfangen 21:40z`. Signal and path come from the node's packet
  log (kept in memory for the last text packets only); before, hops were missing for direct messages.
- `!ping` also carries the Pi's locator from *Settings → Station* (6 characters) and the distance, if the sender's
  node has announced a position – so the other side sees how far it got.
- **Help:** `help`, `hilfe`, `info` or `?` alone (with or without `!`) answers with a short info – node name,
  locator, radio data (frequency, SF, bandwidth, CR, TX power), what `!ping` returns and the other commands; if it
  does not fit, as two messages (everything else stays one message).
- Self-test section 157 extended.

## 1.8.102 – 2026-12-05

- **Parks & summits (POTA/SOTA):** new card under *Settings → Services & sharing*. When switched on, running
  activations are fetched every 10 minutes from POTA and SOTA (no key); a heard station that is activating gets a
  🏞/⛰ badge with reference and name at stations, hits and on the overview, and the watchlist can report it
  (*POTA/SOTA activation heard*). One service may fail without the other; spots live in `/dev/shm`, not on the card.
- **afu.tools:** new part *POTA parks and SOTA summits nearby* (`/api/v1/spots`, once a day); map view *Parks &
  summits* under *Heard → Stations* with the references nearby and the running POTA activations.
- **Fix – overview showed only ISS passes:** passes of selected satellites that overlap a higher-priority one are
  skipped for recording, and the overview left them out – with many satellites selected only the ISS remained. They
  are listed again (grey = not recorded); weather satellites stay out.
- Overview: the *Raspberry Pi* tile is now at the top (PC, tablet and phone).
- New `bin/xota.py`; `GET/POST /api/xota`; fake services in `devtools/afutools_fake.py`. Self-test section 159.

## 1.8.101 – 2026-12-05

- **USB Wi-Fi stick with a choice of adapter:** the Wi-Fi card under *System → Devices & network* lists the internal
  Wi-Fi and a USB stick (model, driver, network, signal) and offers *both* (as before), *prefer the Wi-Fi stick*
  (internal without stick) or *internal Wi-Fi* (stick not used). Applied by the minute check: the other adapter is
  parked only once the chosen one is on the network and the router answers; after 3 min without network the
  other one takes over again (notice), with a new attempt every 5 min; an unplugged stick releases everything.
  Passwords stay in NetworkManager, no MAC address on the dashboard.
- The Wi-Fi repair works on the adapter in use; reloading the internal driver is skipped for a USB stick.
- Root helper `hesperosdx-net`: `use`, `park`, `release`; `POST /api/wifi/adapter`. Self-test section 158.

## 1.8.100 – 2026-12-05

- **MeshCore answer bot:** the companion node can answer commands – `!ping`/`!test` (pong with SNR and hops),
  `!status`, `!sat`/`!pass` (next 3 passes of all amateur satellites), `!wetter`/`!wx` (afu.tools radio weather),
  `!dx` (DX heard in 24 h, new for the logbook first) and `!hilfe`/`!help`. Set up under *Heard → MeshCore →
  Answer bot*: on/off, each command on/off, where to answer – direct messages only, or direct messages and one
  chosen channel. Respectful of the network: one answer per sender and command per minute, 10 in 10 minutes,
  answers fit into one message. Runs in its own thread, never blocks reading the node. Logged as
  *Answer bot replied / quiet time / error*.
- New `bin/meshbot.py`; `POST /api/mesh/bot`. Self-test section 157.

## 1.8.99 – 2026-12-05

- **Easy installer `get.sh`:** one command on a fresh Pi
  (`curl -fsSL https://raw.githubusercontent.com/do1gmt/hesperos-dx/main/get.sh -o get.sh && bash get.sh`).
  It checks system, 64 bit, memory, free space (at least 2 GB), internet and whether a stick is plugged in, and
  stops with a plain explanation when something is missing. Questions only as numbers to choose from: language,
  update Raspberry Pi OS first (recommended), port (8080/8090/8000/8888, ports in use are marked and refused).
  Installs git when missing, fetches Hesperos DX and runs `./install.sh`; if it is already installed: bring it up to
  date or set the system up again. Without questions: `--yes`.
- **`install.sh`:** releases a stick that the old TV driver still holds (no re-plugging needed), and at the end checks
  that the dashboard really answers on its port – „Done – Hesperos DX is running“ with the address, or a clear note
  where to look.
- README: installation rewritten around `get.sh`; self-test section 156.

## 1.8.98 – 2026-12-05

- **Settings no longer overwrite each other:** every change of `config/web_settings.json` goes through the new
  `bin/settings_io.py`. A change is written under a lock that also holds between processes (web server and
  scheduler, file `config/.web_settings.lock`), and only what that request changed since it read the settings is
  taken over – down into nested sections. Two fields saved at the same moment (e.g. address and key of the logbook,
  or a card's autosave while another card saves) both arrive; a key deleted stays deleted. Saving without a change
  no longer rewrites the file (fewer SD writes).
- Web server (`read_json`/`write_json` for the settings), Wavelog and the backup migration use it.
- Self-test section 155.

## 1.8.97 – 2026-12-05

- **Wavelog API v2:** a key starting with `wl2_` (Wavelog 3.1 or later) is detected automatically and used with the
  v2 API – Bearer header, token check (rights *qso:read* and *station:read*, expiry), station locations from
  `/api/v2/station`, QSOs as ADIF from `/api/v2/qso` page by page from the last ID. Other keys keep using v1.
  Clear messages for a missing right, an expired, an invalid key and rate limiting. The logbook card shows until
  when the key is valid; a notice two weeks before it expires, gone again with a new key.
- Fix: typing the key while the address was still being saved could empty the key field again („enter address and
  key first“). Two saves of the logbook settings at the same time no longer overwrite each other.
- `devtools/wavelog_fake.py` speaks API v2 too. Self-test section 154.

## 1.8.96 – 2026-12-05

- **Overview without half-empty tiles (PC):** fixed arrangement in six columns – *Now* and *Next passes* side by
  side at the same width, *Stations heard* (callsigns and MeshCore nodes) next to *Notices* with *New for the
  logbook* below it, the *Raspberry Pi* across the full width with all its blocks in one row. Pass rows show the
  maximum elevation, start–end and length and fill the tile. Medium widths stack the tiles one below the other,
  phones keep their layout. Up to 10 callsigns and nodes, up to 5 open notices.

## 1.8.95 – 2026-12-05

- **Overview rebuilt:** *Now* and *Latest hits* are one tile; *Next passes* lists the next 3 passes of all amateur
  satellites (selected = recorded in colour, the others grey; weather satellites left out); *Last 24 h* is gone;
  *Stations heard* has two columns – callsigns with their bands, and the MeshCore nodes (the separate MeshCore tile
  is gone); the *Raspberry Pi* tile shows the *Now* and *Hesperos DX* blocks from *System → State* (refreshed every
  10 s while the overview is open).
- **Visible feedback for everything that takes time:** a button that sends a job to the Pi shows an hourglass after
  0.3 s until the answer arrives; progress lines ending in „…“ no longer vanish after 4 s but keep a spinner until
  the result replaces them.
- **Back up now** runs in the background (`GET /api/backup/now` for its state): button with hourglass, elapsed time,
  then the result or the error – before, the page stood still for 1–2 minutes. Never two at once.
- Fix (1.8.94): *Back up now* and switching on the automatic backup with a server/cloud target were refused
  („target folder does not exist“). The log entry for the backup settings no longer carries the server address.
- Self-test section 153 (140 adapted).

## 1.8.94 – 2026-12-05

- **Backup to a server or cloud:** new target *Server / Cloud* under *System → Backup → Where to back up* –
  FTP, FTPS, SFTP or Nextcloud, through `rclone` (now part of the package list, installed by the update). Type and
  port are chosen from a list; *Check and use* writes and deletes a test file before the target is taken, a failed
  check keeps the previous target. Backups are streamed directly to the server (first `.part`, then renamed),
  nothing touches the SD card; *keep N* also cleans up on the server; backups on the server (also of other
  stations in the same folder) appear in the list and can be checked and restored.
- Only the credentials are protected: the password lives obscured in `config/.remote_backup.conf` (mode 600), not
  in the settings, the log, the dashboard or backups. Log entries carry only the type and a short reason, no
  address or user.
- New `bin/remote.py`; `POST /api/storage/remote`, `/api/storage/remote/test`, `/api/storage/remote/forget`.
  Self-test section 152.

## 1.8.93 – 2026-12-05

- **Narrow SSTV modes (MMSSTV):** the decoder reads MP73-N, MP110-N, MP140-N, MC110-N, MC140-N and MC180-N –
  video 2044–2300 Hz, sync 1900 Hz, recognised by their own N-VIS header (24 bits of 22 ms; the two fixed groups and
  the XOR check keep noise out). A mistuned station is corrected from the header tones; with the audio at hand
  (shortwave, Live) the picture is read again through a narrow 1800–2400 Hz filter, which cuts the noise in the
  narrow video band by about two thirds. Satellite passes and the normal modes are unchanged.
- **30 m: SSTV 10.132 (narrow)** as a new segment (USB, recorded 150 s so MP140-N fits); `bin/migrate_config.py` now
  adds new default segments to existing band plans in general. The image frequency of a narrow hit is the middle
  of its video band (dial + 2172 Hz).
- `devtools/narrow_sstv.py` generates the narrow modes for tests. Self-test section 151.

## 1.8.92 – 2026-12-05

- **Awards & contests (part D, step 5):** new card *Heard → Logbook → Awards & contests*: DXCC, 5BDXCC, WAZ, WAC,
  WAS and VUCC (6 m / 2 m / 70 cm) from the Wavelog logbook – confirmed (LoTW or card) and worked against the target
  as a bar, missing items and worked-but-unconfirmed ones to unfold, closest to completion first. CQ zone and
  continent come from the QSO, otherwise from the country file. **Heard now**: what you still need and Hesperos
  heard in the last 24 h. Contests of the next 7 days on the bands you work (afu.tools calendar, if switched on).
- `GET /api/logbook/awards`. Self-test section 150.

## 1.8.91 – 2026-12-05

- **Cards in full or half width (PC):** a new button ⤢ next to the fold arrow of every card in the two-column area.
  ⤢ = full width: the card spans the page, cards above it (in its column, and higher ones in the other) stay above,
  everything below moves down. ⤡ = half width again: the card goes back to its column and the sections join up.
  Half-width cards keep the column you drag them to – nothing is rearranged automatically; empty columns show up
  as drop zones while dragging. Sections, widths and columns are stored in the view profile (`layout.v1`: `lay`,
  `full`, `home`); the existing layout is taken over unchanged.
- Narrow windows (below 960 px) and the phone keep one block as before, each card in its column; ⤢ is hidden there.
  Resizing switches between the two by itself.
- Self-test section 149.

## 1.8.90 – 2026-12-05

- **Propagation (part D, step 4):** new card *Heard → Logbook → Propagation*: for a chosen band two heat maps per
  continent and hour – your QSOs from the logbook (continent from the QSO, otherwise from the country file) and the
  callsigns Hesperos heard (each callsign once per hour, 7/30/90 days). The current hour is marked; a line says
  where your QSOs went at this hour and which continents Hesperos hears. Hours follow the time setting (UTC/local).
  Cached 10 minutes, loads only while open.
- `GET /api/logbook/propagation?band=&days=`. Self-test section 148.

## 1.8.89 – 2026-12-05

- **Logbook overview (part D, step 3):** new section *Heard → Logbook* (shown with QSOs from Wavelog): QSOs,
  entities and grid squares worked/confirmed, a table per band, a band filter, a map of the 4-character grid squares
  (confirmed, worked, heard in the last 30 days but not worked) and the missing details – QSOs without locator,
  unconfirmed or without entity – as a paged list (5–100 per page). Loads only while the card is open.
- `GET /api/logbook?band=&missing=&limit=&offset=`. Self-test section 147.

## 1.8.88 – 2026-12-05

- **Heard but not worked (part D, step 2):** heard callsigns are compared with the Wavelog logbook through the same
  country file. *Heard → Stations* shows **★ new entity**, **new on <band>** (entity worked, not on this band) and
  **✓ QSO** (callsign in the logbook; tooltip: entity confirmed or not); APRS SSIDs and /P are ignored, non-amateur
  bands (satellites, broadcast) only count for the entity. New filter *Logbook*: new entities or bands · new
  entities only · callsigns never worked (paging stays right).
- *Overview*: tile **New for the logbook** – entities and bands heard in 24 h that are missing, with the latest
  callsigns; tap = the filtered station list.
- Watchlist events **New entity heard** and **New entity or band heard** (scan and Live), switchable right in the
  Wavelog card (*Report by mail / push / Telegram*).
- Only active with QSOs in the logbook; the worked index is cached and rebuilt when the QSOs or the country file
  change.
- Self-test section 146.

## 1.8.87 – 2026-12-05

- **Fix – empty column in a section:** a column whose cards are all hidden (e.g. *Radio weather* and *Contests & DX*
  without afu.tools under *Reception → Events*) counted as filled, so the other cards stayed squeezed into one half
  and could not be moved over. Hidden cards no longer count: the remaining column takes the full width, and the
  check runs again whenever a card appears or disappears or the layout changes.
- While a card is dragged (PC), an empty column shows up as a dashed drop zone, so cards can be moved there.
- Self-test section 145.

## 1.8.86 – 2026-12-05

- **Logbook from Wavelog (part D, step 1):** new card *Settings → Services & sharing → Logbook (Wavelog)*. Address and
  a read-only API key, *Check connection* (Wavelog version and station locations as ticks; without `https://` it
  falls back to http by itself), then the QSOs of the ticked locations are fetched – only new ones every 15 min /
  hourly / every 3 h / daily, everything again once a night (confirmations, corrections, deleted QSOs). Stored in
  the table `wl_qso`; the card title shows QSOs, entities worked and confirmed. Nothing is ever written to Wavelog.
- **Country file CTY.DAT** (AD1C, country-files.com) for callsign → DXCC entity: fetched once a month while the
  logbook is connected (`data/cty.dat`), exact calls, prefixes, `/P`, `EA8/DL…`, `…/EA8`, `/MM` without entity,
  WAE/CQ-only entities counted for their DXCC country. The same assignment will be used for heard stations.
- The Wavelog key is handled like the afu.tools key: never in the dashboard, never in the log, only encrypted in a
  backup; the address is not logged. Not reachable for more than a day → notice (clears itself).
- `devtools/wavelog_fake.py`: a stand-in Wavelog (and country file) for tests. Self-test section 144.

## 1.8.85 – 2026-12-05

- **Backup with ticks instead of three levels:** settings are always included; ticks add *Data*, *Images*, *★ hits*
  (on by default), *Recordings* and *Spectra* (off), each with its current size. The same ticks for the automatic
  backup; the former level is taken over (*+ data* → the three default ticks, *+ recordings* → all). Old backups
  restore as before.
- **More in the data part:** besides the databases now also the decodes of every hit (`*_decode.json` – the text of
  FT8/APRS/RTTY …), the SSTV events you entered yourself, the list of images sent to your website (no double upload
  after a restore) and an EiBi file you uploaded yourself. Images from Live and satellite images (LRPT, waterfalls)
  and the audio/I/Q of ★-protected hits plus the Live recordings were only in *+ recordings* before – now each has
  its own tick.
- Download link `/api/backup/download?parts=data,images,protected` (`scope=` still works), CLI `--parts`; a backup
  with an own selection is named `…-custom.tar.gz` and listed as *selection*.
- Self-test section 143.

## 1.8.84 – 2026-12-05

- **New structure, step 4 – settings in groups, with search:** *Settings* gets four sections like the other tabs:
  *Station* (station, own frequencies, frequency raster), *Alerts* (watchlist, notifications), *Services & sharing*
  (afu.tools, SSTV export) and *Access & view* (access protection and the new card *Operation & view* with language,
  after a power cut, times, design, card layout and view profile – taken out of the *Station* card).
- **Search field** on top of *Settings*: finds every setting by its label, its explanation (tooltip) or its choices
  – also the settings under *Reception* (bands, schedules, satellite priorities, keep recording) and *System*
  (devices, cleanup, backup …). From two letters on, up to 15 results with where they are; *Enter* takes the first.
  A result opens tab, section and card (unfolds it, opens a folded box), scrolls to the setting and highlights it.
  Fields hidden by a choice (e.g. Telegram token while ntfy is chosen) are not offered – the choice itself is.
  Accents and ß are ignored, works in English and German.
- Jumping to a card also leaves room for the section bar.
- Self-test section 142.

## 1.8.83 – 2026-12-05

- **New structure, step 3 – folded cards load when opened:** a card only asks the Pi for its data while it is open
  (its tab and section shown, not folded, page visible). Unfolding a card or switching the section loads it; the
  regular refreshes (system live values every 5 s, history, status, sticks, PSK Reporter, storage, Live images,
  EiBi lists, publishing) run only for open cards. Cards whose title line shows a summary (system updates, PSK
  Reporter, EiBi, Live images) load once when their tab opens, even folded. Cards whose data decide whether they
  appear at all (MeshCore, Wi-Fi, update, radio weather, calendar) load as before. Coming back to the page reloads
  all open cards.
- **Pass list shorter and complete:** choose how many passes to show – 2, 3, 5 (default), 7, 10, 15, 25 or all of
  the next 24 h (the old "all 24 h" setting is taken over); with "show past" the same number of past passes. Selected
  satellites are marked in colour (teal bar and name). New *also satellites not selected* (on by default): the
  passes of all other satellites appear in between, greyed out, "not selected", never in the recording plan.
  They are computed in a background thread only while the pass list is open (`/api/sat/passes?others=1`), valid
  for 20 minutes; the next pass on Overview and on the scan page still counts selected satellites only.
- The logo's tooltip says *Overview*.
- Self-test section 141.

## 1.8.82 – 2026-12-05

- **New structure, step 2 – start tab *Overview*:** the most important things at a glance, as tiles: *Now* (scan
  state and next scan), *Next pass*, *Last 24 h* (hits, passes, SSTV images, scans and failures), *Notices* (open,
  the first three), *Latest hits* (five, tap one to open it), *Stations heard* (callsigns in 24 h, the latest five),
  *MeshCore* (only with a node) and *Raspberry Pi* (temperature, load, RAM, free space). Every tile leads to its tab
  and section. A newly opened browser tab starts on *Overview*; a reload (also after an update) keeps the current
  view. The logo now leads to *Overview*.
- New `GET /api/overview`: only existing light queries, cached 15 s on the Pi; the dashboard asks every 30 s and only
  while *Overview* is open and the page is visible.
- Self-test section 140.

## 1.8.81 – 2026-12-05

- **New structure, step 1 – tabs by task with sections:** four tabs instead of seven, each with a row of section
  buttons below it: *Reception* (Scan · Live · Satellites · Events), *Heard* (Hits · Stations · MeshCore ·
  Broadcast & interference), *System* (State · Devices & network · Maintenance · Log) and *Settings*. Every card
  keeps its place within its section; *Satellite priorities* and *Keep recording* moved from Settings to
  *Reception → Satellites*, *Log* is a section of *System*. A section without a visible card (MeshCore without a
  node) is left out, an empty column gives its width to the other. The last section per tab is kept in the view
  profile (`nav.sub`); jumping to a card (notice pill, links) opens its tab and section. Badges (new hits, notice
  board, new stick, failed scan) sit on the tab that holds them.
- Self-test section 139.

## 1.8.80 – 2026-12-05

- **SSTV for the listeners log:** SSTV hit cards get a field *Callsign on the image* (suggestions: earlier entries and
  stations heard on that band ±3 h); entering a callsign protects the hit. *↓ ADIF* at every running or ended SSTV
  event downloads the images with callsign of that period as an SWL log (CALL, date, time, band, frequency, MODE SSTV,
  SWL Y, the image mode as comment; ground-station events only their frequencies ±5 kHz) – e.g. for the certificate
  of the NY SSTV Marathon. Logged as `sstv_call_set`, `sstv_adif_downloaded`.
- **SSTV images no longer disappear when cleaning up:** new option *Keep SSTV images when cleaning up* (on by
  default) for the automatic and the one-off cleanup. Before, an automatic cleanup after 7 days also took the images
  of an event still running.
- **Backups: SSTV images are now part of *+ data*** (before only of *+ recordings*); audio and I/Q stay with
  *+ recordings*. The size shown for *+ data* includes them.
- Self-test section 138.

## 1.8.79 – 2026-12-05

- **SSTV events for ground stations** (e.g. *NY SSTV Marathon*, 14–31 Dec, all HF/VHF SSTV frequencies): *Add an event
  yourself* now asks first *Satellite* or *Ground stations (HF/VHF)*. Ground stations need a title instead of a
  satellite and take **several frequencies**; images received on one of them (±5 kHz) during the event count as own
  reception. Ground-station events are never merged with other events; their messages name the title and the
  frequencies and leave out the "Satellites is switched off" warning.
- **Picking instead of typing:** satellite from a list (its SSTV frequencies preselected, *other satellite …* for
  the rest), date and time with the browser's pickers (empty time = whole day), mode from a list (incl. MP-73N,
  MP-110N, MP-140N, *various*), frequencies as buttons (usual SSTV frequencies and the MP-N ones); only the title,
  an unusual frequency and the link are typed. Frequencies may be given in kHz or MHz.
- Self-test section 137.

## 1.8.78 – 2026-12-05

- **After a power cut or crash everything waits for you:** when the Pi started again without shutting down, no
  scheduled scan, no schedule, no satellite pass and no continuous watch starts by itself until *Release* is pressed
  in the red bar at the top of every page (status shows *Stopped (power cut)*; notice *Stopped after a power cut*,
  sent like other warnings). Scans and Live started by hand still work. Restarts with the buttons (dashboard, rescue
  page, system update) and clean shutdowns carry on as before. New setting *Settings → Station → After a power cut or
  crash*: *stop until I release* (default) or *carry on right away*. Decided once per system start
  (`bin/powerhold.py`, state `data/hold.json`); logged as `held_after_power_loss`, `hold_released`.
- Self-test section 136.

## 1.8.77 – 2026-12-05

- **Phone: moving cards on the *Scan* page did nothing** – the card turned green but stayed put. On phones that page
  dissolves its two columns into one list whose order comes from the style sheet, so moving the card in the page
  had no visible effect. There the order is now set directly (drag and ↑/↓), kept in the view profile
  (`scan-flat`) and restored after reloading; on a PC (two columns) nothing changes.
- **Messages always at the top** – the pop-up feedback ("✓ saved", errors) now appears at the top on PCs too, where
  the system notices are (before: bottom on PCs, top on phones).
- Self-test section 135.

## 1.8.76 – 2026-12-05

- **Status card stayed on old values** (e.g. *Clock synchronised: no* long after NTP had synchronised): the card was
  reloaded only once a minute, and browsers slow such timers down a lot in the background. Now the clock state comes
  along with the 5-second system values (asked at most every 15 s) and the card reloads as soon as it changes; the
  card shows *As of hh:mm:ss* and has a *↻ reload* button; it reloads every 30 s (before 60 s).
- **Coming back to the page** (phone out of the pocket, tab switched, network back): notices, the System page and the
  satellite list reload right away instead of showing old values until the next tick.
- Self-test section 134.

## 1.8.75 – 2026-12-05

- **Orbital elements – "outdated" notice told the wrong story:** it went by the file date, which every *failed*
  attempt renewed – the notice disappeared while the data stayed old, and "last fetched" showed the time of the
  failure. It now uses the real fetch time, says when the next attempt comes, and only appears when satellites are
  switched on.
- **Faster retry:** after a failed fetch the next attempt comes after 5, 10, then every 30 minutes (before: always
  30 minutes – after switching on, the first attempt often ran before the network was up).
- **Button *Fetch orbital elements now*** below the pass list (*Scan → Satellites*), runs in the background, shows the
  result; the pass list is recalculated with the new data. Logged as `tle_fetch_now`.
- **A decayed satellite no longer breaks the plan:** SGP4 error 6 (or another propagation error) for one satellite
  skips just that one – warning in the pass list and notice *No orbit calculation for …* (`satellite_invalid`);
  before, the whole satellite plan failed (`satellite_failed`) for every satellite.
- Self-test section 133.

## 1.8.74 – 2026-12-05

- **MeshCore: one block instead of three** – messages, heard nodes and received adverts sit in one block with a
  switch (*Messages · Heard nodes · Adverts*, each with its count); only the chosen list is shown, the choice is kept
  in the view profile (`mesh.tab`). Each list keeps its own page size and page.
- **5 and 10 per page** in every page size selection (hits, scan history, stations, MeshCore messages, nodes and
  adverts, log); 25 stays the default where it was.
- Publishing: `hesperos-publish.sh` ends with a separator line (blank line above and below), also when it aborts.
- Self-test section 132.

## 1.8.73 – 2026-12-05

- **Wi-Fi: short dropouts no longer flood Telegram.** An outage now needs two checks in a row without an answer from
  the router (about a minute); before, a single missed check already counted and every one came back as "Wi-Fi was
  gone for 1 min – back again" – about 50 messages in one night with a good signal (−55 dBm), the link never dropped.
  A single missed check is now a **short dropout**: counted, logged as `wifi_blip`, shown as "Short dropouts today"
  in *System → Wi-Fi*, never sent; after midnight the number of the previous day appears once as a silent notice
  (`wifi_blips_summary`). Real outages, the repair steps and their message stay as they were.
- Log: the Wi-Fi events (lost, back, repair step, dropout, back to the main Wi-Fi) now have a description (DE/EN).
- Self-test section 131.

## 1.8.72 – 2026-12-05

- **WSJT-X output: own id per band** (*Settings → Station → Share on the network*, on by default): decodes are sent
  as "*name* 20m", "*name* 40m" … with a heartbeat for every id used in the last 15 minutes. OpenHamClock clears its
  whole decode list as soon as an id changes band – with the scan hopping between bands the list kept emptying.
  Logged with `wsjtx_udp_set` (new field `per_band`).
- **Test packet stayed only 2 seconds in OpenHamClock:** it always reported 14.074 MHz; when the last real decodes
  were on another band, OpenHamClock saw a band change and cleared everything including the test. The test packet now
  uses the dial frequency and mode last reported (kept in the RAM folder, `wsjtx_last.json`) and its band id; the
  result line shows id and frequency.
- Checkbox with a long label in the WSJT-X box wraps next to the box on phones.
- Publishing: `TRAILER=… devtools/build_publish.sh` appends lines (e.g. co-author) to the end of the commit message.
- Self-test section 130.

## 1.8.71 – 2026-11-26

- **afu.tools, step 6 – line of sight to repeaters** (switched off by default; *Settings → afu.tools*): every
  repeater site and band within the radius is checked once against the DGM200 elevation model (BKG, Germany only):
  👁 clear, ◐ tight (Fresnel zone cut) or ▲ blocked, shown as a new column *Sight* in *Repeaters nearby* and on hit
  cards of a repeater output; tapping the symbol opens a terrain profile with line of sight, Fresnel zone and the
  points in the way. 15 queries per quarter hour, results kept until the own location, antenna height or repeater
  changes. New settings: own antenna height (default 10 m) and an optional precise location (8-character locator)
  that is never shown, never logged and kept out of the simple backup (encrypted credentials only). Logged as
  `afutools_los`; sources incl. "© GeoBasis-DE / BKG" shown below list and profile.
- Self-test section 129.

## 1.8.70 – 2026-11-25

- **afu.tools, step 5 – rare DX spots** (switched off by default; *Settings → afu.tools*): every 10 minutes the
  spots of the last hour rated *unusual*, *rare* or *very rare* are fetched and kept for two hours. A heard callsign
  among them (also with /P or an SSID) gets a 🔥 badge in *Stations* and on the hit card; threshold selectable
  (default *rare*). New watchlist event *Rare DX station heard*, switchable right in the afu.tools card (*report by
  mail / push / Telegram*), checked on scan hits and in Live. Logged as `afutools_spots`.
- afu.tools switches on phones: long texts wrap next to the checkbox instead of below it.
- Self-test section 128.

## 1.8.69 – 2026-11-25

- **afu.tools, step 4 – contest and DX calendar** (switched off by default; *Settings → afu.tools*): card *Contests &
  DX* on the *Scan* page with contests running now and in the next 7 days and DX activities running now or within
  14 days, rare ones first (rarity with reason in the tooltip; common long-running special callsigns left out). The
  scan history shows "🏁 Contest: …" for runs during a contest on one of their bands; *Stations* marks heard
  callsigns that are an announced DX activity (also with /P or an SSID) with a *DX …* badge. Fetched once a day;
  past contests stay 14 days for the scan history. Laid out as a list so it wraps cleanly on phones.
- Self-test section 127.

## 1.8.68 – 2026-11-25

- **afu.tools, step 3 – radio weather** (switched off by default; *Settings → afu.tools*): a card *Radio weather* on
  the *Scan* page – solar flux, sunspots, Kp with the field state, A, MUF over DL, X-ray, noise, day/night; the
  short assessment; per band now/day/night (good · fair · poor · closed) and the measured openings from DL per
  continent with the number of receivers (RBN/PSK Reporter, last 30 min); sporadic E and aurora. Fetched every 30
  minutes, at once when switched on; sources below the card. Phones: compact tiles, now + measured only.
- Self-test section 126; section 43 (satellite horizon) uses all satellites, so it no longer fails at times of
  day without a pass above 20° among the first twelve.

## 1.8.67 – 2026-11-25

- **afu.tools parts can be switched off one by one** (*Settings → afu.tools*, below the key): repeaters and
  locations of heard stations. Switched off, nothing is fetched and nothing is shown for that part. Parts added
  later start switched off, so the dashboard does not get crowded. Each switch is logged.
- **Sources in short form:** "Sources: afu.tools · PSK Reporter · PSK Reporter MQTT · Reverse Beacon Network ·
  Natural Earth · Protomaps" instead of the full wording – each name up to its first bracket or comma, the same
  name once; the full wording is in the tooltip and every link stays.
- Self-test section 125.

## 1.8.66 – 2026-11-25

- **Fold-out areas look like buttons.** *Map*, *Antennas*, *Network share*, *Add schedule*, *Manage favourites*,
  *Advanced* and the other `details` toggles had no frame and looked like a word lying around. They now have a
  frame, a background and an arrow ▸/▾ (turns when open) and react to the mouse – everywhere at once, one rule in
  the style sheet; cards and log lines are unchanged.
- **System → Hesperos DX:** a stick that is plugged in is green, one that is not plugged in is grey with a dashed
  frame – no longer yellow/red as if something were broken. Only "PMSDR on USB without sound card" stays yellow.
- **Station detail** shows the location from afu.tools too ("≈ locator", distance, source and age).
- Documentation: screenshot of the station detail, afu.tools in the feature list.
- Self-test section 124.

## 1.8.65 – 2026-11-25

- **Fix: afu.tools key not saved the first time** ("Error: Radius: 10, 25, 50, 100, 200 km"). When the page was
  loaded before the Pi had restarted after the update, the radius list was empty, the empty radius was sent along
  and refused – and with it the key. The list now always has its five radii, an empty radius means "unchanged", and
  the key is saved regardless. Self-test section 122 checks it.

## 1.8.64 – 2026-11-25

- **afu.tools, step 2 – locators for heard stations that do not send one.** With the afu.tools key the Pi asks
  `/qth` (PSK Reporter / Reverse Beacon Network, never the callsign register) for stations of the last 30 days
  without a locator: at most one request per 15 minutes for up to 100 callsigns, found ones again after 7 days,
  unknown ones after 2 days (table `afu_qth`). *Stations* shows `≈ locator` and `≈ distance` with source and age in
  the tooltip, the map shows them as pale dashed points; the sources are named below the list and the map. A locator
  the station sends itself always wins; *Remove key* deletes these locators as well. Logged as *afu.tools: locators
  looked up*.
- Test helpers: `devtools/afutools_fixture_qth.json` (sources as in a real answer, made-up callsigns).
- Self-test section 123.

## 1.8.63 – 2026-11-25

- **afu.tools, step 1 – repeaters.** New card *Settings → afu.tools*: API key (free, from an afu.tools account)
  and radius. Once a day the Pi fetches the repeaters around the own locator from afu.tools (sources repeatermap.de
  and FM-FunkNetz) and caches them. Hits on a repeater output get a 📡 badge and a line with callsign, site,
  distance, mode and tone; *Own frequencies* gets *Repeaters nearby* with ★ *add*. The sources each answer names
  are shown wherever the data appears, as afu.tools requires.
- The key is never shown, never logged, not in the simple backup (only in the encrypted credentials) and is removed
  together with the cached data. Logged: *afu.tools: setting changed / repeaters fetched / fetch failed*.
- Test helpers: `devtools/afutools_fake.py` and `devtools/afutools_fixture.json` (part of a real answer).
- Self-test section 122.

## 1.8.62 – 2026-11-25

- MeshCore room server / repeater on USB, same as the companion: *Administration* (*Verwalten*) is now called
  *Room server configuration* (*Konfiguration Room-Server*, or *Konfiguration Repeater*) and sits as a button
  right below the server's status lines instead of under the notice board. *Send advert* is called *Advert
  versenden* in German, like on the companion card.
- The result of an action (posted, saved, error) now shows below the card even when the configuration is folded.
- Text areas (e.g. *Owner info*) look like the other input fields (font, colours, frame).
- Self-test section 110 checks name and place.

## 1.8.61 – 2026-11-25

- MeshCore: the button *Announce now* (*Jetzt ankündigen*) is now called *Send advert* (*Advert versenden*); the log
  event reads *Mesh: advert sent*.

## 1.8.60 – 2026-11-25

- **MeshCore: writing from the dashboard.** The companion card has an input above the message list: choose a
  channel (or a direct message) and send. ↩ next to a message answers – in the channel with `@[name]`, or directly
  to the sender of a direct message; ✉ next to a heard companion starts a direct message. Own messages appear in the
  list (tinted, "me → recipient" for direct ones) with ✓✓ once the recipient confirms, ✗ after 2 minutes without a
  confirmation. Length counter (150 bytes; channel messages minus the node name). Refused sends say why (recipient
  not in the node's contacts, too long, unknown channel). Logged as *Mesh: message sent*.
- **Announce now:** sends the node's advert to the direct neighbours or across the mesh (via repeaters); logged as
  *Mesh: node announced*.
- **Unreadable messages** (another key, binary data) are shown as *(not readable)* instead of garbled characters;
  the raw text is in the tooltip.
- Database: `mesh_msg` gets the columns `outgoing`, `ack`, `delivered` (added automatically).
- Self-test section 121; the simulated node accepts messages, confirms direct ones and announces.

## 1.8.59 – 2026-11-25

- **MeshCore: "Node settings" is now "Node configuration" (*Konfiguration Node*)** and sits as a button right below
  the status line of the companion card – before it was folded away at the very bottom, under the message, node and
  advert lists, and hard to find.
- SNR in the message list with one decimal and the decimal comma in German, like the node and advert lists.
- Documentation: screenshots of the MeshCore companion and room server cards (README, section *Mesh*).
- Self-test section 107 checks the new place and name.

## 1.8.58 – 2026-11-25

- **MeshCore adverts evaluated:** the companion reports every received packet with SNR and RSSI; so far they
  were only counted. Adverts among them are now read – name, type, position, signal and path (direct or via which
  repeaters; a repeater's short code is shown by name when it is unique among the known repeaters). New list
  *Received adverts* on the *MeshCore node (companion)* card, 25/50/100/250 per page (view profile). The same advert
  arriving over another path is stored once; adverts are kept for 30 days (daily clean-up with the messages).
  Packets that do not parse cleanly (wrong length, unknown type, unreadable name) are dropped.
- **Heard nodes** show the number of adverts of the last 30 days, best / last SNR and the path of the last advert.
- Phones: the node and advert lists show fewer columns (name, adverts, SNR, path) so nothing is cut off.
- Self-test section 120; section 104 counts the adverts of the simulated node.

## 1.8.57 – 2026-11-25

- **Fix: info boxes (ⓘ) outside the visible area on phones.** The box always opened below its button – near the
  bottom of the screen it ended under the tab bar or below the screen edge. It now stays on screen: below the
  button if it fits, otherwise above it, otherwise at the top with its own scroll bar; never under the tab bar or
  the top bar. Scrolling the page closes it.
- **System updates:** *Update system* is greyed out and reads *Nothing to update* when the last check found
  nothing (and did not fail); *Check now* looks again.
- **MeshCore channels in colour:** in the message list every channel gets its own light colour (a tag in the
  channel column and a stripe at the start of the row), direct messages their own; the colour follows from the
  channel name, so it stays the same. On phones, where the channel column is hidden, the tag stands before the text.
- Self-test section 119.

## 1.8.56 – 2026-11-25

- **MeshCore messages page by page like the heard nodes:** the message list of the *MeshCore node (companion)*
  card showed the newest 100 messages with "older ▶". It now has *per page* 25 (default), 50, 100 or 250 with
  ◀ ▶, kept in the view profile like the other lists. The channel choice filters on the Pi, so every page is
  full and the count is right for the chosen channel.
- Self-test section 118.

## 1.8.55 – 2026-11-25

- **Fix: own frequencies did not show up under Bands & modes.** The dashboard loaded the band plan only once when
  the page opened, so a newly added own frequency got its ★ button only after reloading the page. Adding or
  removing one now reloads the band plan at once. Self-test section 113 checks it.
- Publishing: a `&` in the commit text was replaced by a line of the script (`set -e`); the text is now inserted
  as it is, including quotes, `$` and backslashes.

## 1.8.54 – 2026-11-25

- **Notice board: new posts are noticed even with the card folded.** The board was only refreshed while its card
  was open on the *Stations* tab, so a new post went unnoticed. Now the dashboard learns of a new post with the
  regular status query (every 2 s, the Pi keeps the latest post in memory – no extra database reads) and shows it
  everywhere: a notice with author and text, a coloured frame and "● new: author" on the card (also folded), a 📌
  on the *Stations* tab and in the browser tab title. It counts as read once the card is open in view
  (remembered per browser); the new rows stay marked for 2 minutes.
- **Mail/push/Telegram for the board in one click:** *Report new posts by mail / push / Telegram* on the room
  server card switches the watchlist rule *Mesh: new post on the notice board* on or off – without quiet time, so
  every post is reported.
- **Fix: watchlist quiet time 0 became 30 minutes** when saved; 0 now means "report every time".
- **Fix: room server card empty without a companion on USB** – the card appeared with its title only.
- Self-test section 117.

## 1.8.53 – 2026-11-25

- **Own frequencies** (*Settings → Own frequencies*): name, frequency in MHz and mode, up to 50 entries. Each one
  appears under *Scan → Bands & modes* in the band it lies in as its own ★ button (e.g. *★ Verein 145.55*) and,
  when switched on, is tuned to directly – e.g. to scan the club frequency regularly. Frequencies outside every
  band of the band plan or in a blocked range are refused; changes are logged (*Own frequencies changed*).
- **APRS outside the APRS frequency:** packets were only decoded on hits classified as APRS (e.g. 144.800). Now
  every FM hit (FM, repeater, satellite, data, digital voice) is checked for AFSK1200 – e.g. the ISS digipeater on
  145.825 or APRS on a satellite with Doppler. Hits of the last 3 days are checked once afterwards.
- **Fix: false "scan hung" right after a restart of the scheduler.** The watchdog counted from the heartbeat of the
  previous run (16 min old) and stopped the new scan 10 s after its start. It now counts from the start of the
  current run at the earliest.
- **Phone: diagnostics notice visible.** The notice appeared at the bottom of the screen, hidden by the tabs and
  the browser's download prompt; on phones it now appears at the top, stays 8 s, and a note next to the button
  says what happens (and after 25 s what to do if no download came). The rescue page (port 8081) shows a note too
  and no longer reloads itself while the package is being built.
- **Satellite passes:** the card used its own fold tick on the left; it now has the usual fold button on the right
  like every other card (a folded state is taken over once).
- Self-test sections 113–116.

## 1.8.52 – 2026-11-25

- **German wording for MeshCore:** "Knoten" replaced by **"Node"**, as the German MeshCore community says (Node
  am USB, Gehörte Nodes, Node einstellen, Mesh-Node in the watchlist, notices and mails). English unchanged.
- **Shortwave choice of an RTL stick** (System → Devices): the options say what they do – *automatic (by model)*,
  *on (direct sampling)*, *off (from 24 MHz)* – instead of "yes/no"; the explanation follows.
- **Two devices, two cards:** the companion node (*MeshCore node (companion)*: messages, heard nodes, node
  settings) and a room server/repeater on USB (*MeshCore room server* / *repeater*: state, notice board,
  administration) are separate cards now, each foldable and movable. README explains the special case that the
  notice board needs both devices on the Pi.
- **Heard nodes page by page:** 25 (default), 50, 100 or 250 per page, kept in the view profile like the other
  lists; the API pages too (the card no longer loads all nodes every 15 s).
- Self-test section 112.

## 1.8.51 – 2026-11-24

- **Fix: companion not used while the room server works.** With *Node on USB* fixed to one device (chosen earlier
  when only one node was plugged in), any other node on USB was silently ignored – the card said "no companion on
  USB" although one was plugged in. Now the card says how many devices are plugged in but unused and that
  *detect automatically (all devices)* uses all of them; the option is named that way.
- A device that did not answer is tried again after 15 minutes, not only after unplugging it (e.g. both boards
  still booting after a restart of the Pi).
- **System → Devices → shortwave choice of an RTL stick:** the German explanation was unclear (what "yes" does
  was missing, and "shortwave stays with the PMSDR" assumed a PMSDR). Rewritten for all three choices, and now also
  as an ⓘ button – the tooltip alone did not work on phones.
- Self-test section 111.

## 1.8.50 – 2026-11-24

- **Notice board of your room server, live:** with a companion and the room server both on USB, the Pi logs the
  companion in to the room server (guest password read from the server's console – never shown or logged; again
  after a server restart and every 6 h; if the companion does not know the server yet, the server sends an advert
  first). Posts pushed by the server are recognised (signed text with the author's key prefix), stored with author
  and shown in the server's box under *Notice board*; the card refreshes every 15 s. *Post as the server* writes into
  the room (`room.post`, newer firmware; older firmware is told so).
- **Alerts:** new watchlist event *Mesh: new post on the notice board (room server)* – mail, push or Telegram like
  every watchlist rule; *Mesh keyword* and *Mesh node (name)* also cover posts.
- **Room server administration** (box → *Administration*, over the USB console): name, position (approximate from
  the locator or none), owner info, guest password (set or remove, never displayed – only "set"/"none"),
  "read-only guests", send advert, access list (with "this Pi (companion)"), restart. Repeaters get the same
  administration without the room parts. Log `mesh_room_login`, `mesh_room_login_failed`, `mesh_server_set` (without
  values – passwords never go into the log).
- The main message list no longer repeats the board posts; direct messages are now de-duplicated like channel
  messages.
- Self-test section 110 (simulated companion logs in to the simulated room server and receives a post).

## 1.8.49 – 2026-11-24

- **Repeater or room server on USB:** these MeshCore firmwares speak a text console instead of the companion
  protocol, so the Pi did not find them ("device does not answer"). Now every USB node gets its own connection:
  the companion as before, plus any number of repeaters/room servers. For those the Mesh card shows role, name,
  firmware, board, radio settings (incl. TX power, position), battery, uptime, noise floor, airtime, packets
  received/sent/errors (every minute), and the Pi sets their clock when it is more than 90 s slow (checked at
  connect and hourly – without a clock chip they lose the time on every restart; setting it back is not allowed
  by the firmware and is shown instead). Log `mesh_server_connected`.
- Probing a room server no longer disturbs the state of a connected companion.
- **Log:** the choice "per page" is kept (view profile, `log.per`), like for hits and stations.
- Self-test section 109; the simulated node can also act as a room server (`devtools/mesh_fake.py <dir> room`).

## 1.8.48 – 2026-11-24

- **Mesh (MeshCore), step 3 – node settings** (Stations → Mesh → *Node settings*), sent to the node over the same
  USB connection and effective at once:
  - **name** of the node,
  - **position**: approximately from your locator (centre of the 6-character square, about 5 × 2.5 km – not your
    house) or none,
  - **public #channels**: add (`#franken` – the key comes from the name, as in the MeshCore apps) and remove;
    *Public* stays. The Pi then reads those channels too.
- **Clock:** the Pi compares the node's clock when connecting and daily and sets it if it is more than 10 s off
  (the Pi has NTP; MeshCore nodes have no clock of their own after a restart). Shown as "clock: set (was 5 min
  slow)".
- **Node statistics** in the status line: battery voltage, uptime, noise floor, airtime TX/RX (firmware with
  `GET_STATS`; older firmware: just not shown). Radio settings incl. TX power are shown, not changed.
- Commands go through the connection's reading thread one at a time; log `mesh_set`, `mesh_set_failed`,
  `mesh_clock_set`, `mesh_clock_failed`. English UI.
- **Heard stations page by page with a choice:** 25 (default, was 100), 50, 100 or 250 per page; the choice is kept
  in the view profile (PC/phone) like for the hits.
- Self-test sections 107 (simulated node extended accordingly) and 108.

## 1.8.47 – 2026-11-24

- **Mesh (MeshCore), step 2 – alerts:** new watchlist rules *Mesh node (name)* (a node announces itself or writes
  in a channel; `*` as wildcard, case does not matter), *Mesh keyword* (a word in a channel or direct message) and
  the event *Mesh: direct message to my node*. They report at once – log (`watch_hit`, source `mesh`) and, if
  allowed for the rule, mail/push ("Via the mesh node – Stations → Mesh (MeshCore)") – at most once per rule and
  node/sender within the quiet time.
- Direct messages show the sender's name from the node list instead of the key prefix.
- When the node is plugged in, the first sync of its contact list does not report nodes it has known for long –
  only nodes whose announcement is fresh (last 15 minutes).
- Self-test section 106.

## 1.8.46 – 2026-11-24

- **Fix: switching the language back did not work.** The language is part of the view profile (PC/phone) on the
  Pi. The change was sent only while the page was already reloading – the reloaded page often still got the old
  profile and stayed in the old language. Now the profile is saved on the Pi first, then the page reloads. The same
  for "Reset layout" and choosing the view profile.
- Self-test section 105.

## 1.8.45 – 2026-11-24

- **Mesh (MeshCore), step 1 – listen only:** a MeshCore node with the "Companion Radio (USB)" firmware (e.g.
  Heltec V3/V4, RAK) on the Pi's USB is found by itself and read over the companion protocol (`bin/mesh.py`,
  standard library only, a thread in the web server – no extra service, no extra packages). New card
  *Stations → Mesh (MeshCore)*: state with node name, model, firmware, frequency/SF/bandwidth and packets of the
  last hour (SNR/RSSI of the last one); messages of the node's channels and direct messages to it (channel filter,
  SNR, hops, page by page); heard nodes with type, distance, last advert and last heard; choice of the port
  (automatic, off, or a fixed device). Map on *Stations* with a new mode *Mesh* for nodes with a position.
- Only USB serial devices of LoRa board makers (Espressif, Silicon Labs, WCH, Adafruit/RAK, Seeed, Nordic) are
  tried; a device that does not answer is only tried again after it was unplugged. Nothing is sent to the mesh and
  no setting of the node is changed.
- Writes only new messages and changed nodes (scanner.db `mesh_msg`, `mesh_node`); packet counting stays in memory;
  messages older than 90 days are removed daily. The card stays hidden on Pis without a node.
- Notice "No access to the mesh node" with the fix (`usermod -aG dialout`); log: `mesh_connected`, `mesh_lost`,
  `mesh_no_access`, `mesh_no_answer`, `mesh_msg` (debug), `mesh_port_set`. English UI.
- `devtools/mesh_fake.py`: a simulated node (pty) for the self-test and for trying the card without hardware.
- Self-test section 104.

## 1.8.44 – 2026-11-24

- **Guide "Access from anywhere"** ([docs/remote-access.md](docs/remote-access.md)): Tailscale on the Pi or
  WireGuard on the router (FRITZ!Box), step by step – why not to open a port, key expiry, which address to use
  through the tunnel, mobile data for Live (~170 MB per hour), a checklist. Linked from the README and from
  *Settings → Access protection*.
- **Security: a proxy on the Pi no longer counts as the Pi itself.** Requests through nginx, Caddy or
  `tailscale serve`/`funnel` on the Pi arrive from 127.0.0.1, and the Pi itself never has to log in – so such a
  proxy opened the dashboard (and the rescue page) without password. Now requests from localhost that carry proxy
  headers (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `X-Forwarded-Host`, `Tailscale-User-Login`) use the address
  the proxy reports (the last one in the list) for login, "networks without login" and the lockout; without a
  usable address they are never trusted. The origin check accepts the proxy's `X-Forwarded-Host`, so the dashboard
  works under the proxy's HTTPS name. Scripts on the Pi (no proxy headers) still need no login.
- Self-test section 103.

## 1.8.43 – 2026-11-24

- **Fix:** a hit card with FT8/FT4 (or CW, RTTY, APRS …) decodes also said "Nothing decoded yet (runs after the
  scan …)" below the decodes. The hint now only appears when there really is nothing decoded.
- EiBi in the scan: the line "Last check … · last 24 h:" no longer ends with an empty colon – without checks in the
  last 24 hours it says so.
- Self-test section 102.

## 1.8.42 – 2026-11-24

- **Every log event has a description:** about 100 events only showed their raw name in the log (e.g.
  `live_gap`, `scan_stop_requested`, `backup_now`, `stick_new`, `webapp_stall`) – now each has a readable text in
  German and English. The raw data of an entry stays as recorded; only the description follows the language
  setting.
- **English numbers with a decimal point:** sizes, durations and frequencies (e.g. "3.0 GB written in 24 h",
  "1.8 MB", "8.6 h", "1.77 GHz") no longer use the German decimal comma in the English dashboard.
- Wi-Fi details on the Raspberry Pi card: "channel" and "2.4 GHz" in English; notices: "since …" / "resolved …".
- **New screenshots** for README: scan, hits, stations, map, live, log, system, settings (version 1.8.39, English
  UI; IP and MAC addresses, Wi-Fi name and Telegram chat ID blacked out).
- Self-test section 101.

## 1.8.41 – 2026-11-24

- **English gaps closed:** a pass over all cards in the English dashboard found texts that were still German –
  tooltips of the antenna choice (Scan and Live), the credentials and network share fields, the time zone, the
  backup restore hint, "Take over from the other profile", the scan interval hints (scan takes longer, longer than
  the interval, shortest sensible interval, automatic scan off), the device hint, "after pass …", "Hit #…",
  "Nothing decoded yet …", the active schedule note (now also with the time zone label), cancelled passes, USB stick
  state (ejected, not plugged in), cable/Wi-Fi state, shortwave capability of a stick, swap note, the "moved to a
  different network" question, the website upload log and the PSK Reporter hint (now translated part by part).
- **New notices in English:** restart needed (new kernel / system update, with or without the night-time restart),
  SSTV event alerts (with English weekdays and "local time"), another stick used while the main stick is missing,
  no access rights to the stick, version check cannot reach GitHub, read/write errors on a USB drive, weak Wi-Fi.
- The log keeps its data as recorded (German texts of notices stay in the log details).
- Self-test section 100.

## 1.8.40 – 2026-11-24

- **Cleanup in one way instead of three:** *Delete once* – unprotected hits older than 1, 3, 7, 14, 30, 60, 90 days
  or **all, whatever their age** – with *Check* (how many, how many protected stay) and *Delete*; *Delete
  automatically* (daily) clearly separated below. The separate button "Delete all unprotected hits" is gone (it is
  the choice "all" now). Protected hits (★) always stay.
- **Deleting runs in the background with progress** (`/api/cleanup/run`, `/api/cleanup/status`) – before it was one
  long request, with thousands of hits minutes without feedback. Reloading the page keeps showing the progress.
- **Waiting music:** an antenna whose waves fade away, changing ham-radio sayings ("Returning bits to the noise
  floor …", "The recycle bin is calling CQ …", "Taking down the dipole …"), QRT in Morse and a progress bar –
  finally "QRT – 1,234 hits deleted, 5 protected stay. 73!". Respects "reduce motion".
- Log: `cleanup_done`, `cleanup_failed`.
- Self-test section 99.

## 1.8.39 – 2026-11-24

- **SSTV events alert by messenger:** before an event (choose in the SSTV events card: only at the start, 15 min,
  30 min – default –, 1 h or 2 h before) and when it starts, once per event, as mail/push with high priority
  ("📡 SSTV in 30 min: ISS – start Thu 26.11. 18:00 UTC · ARISS SSTV · 145.800 MHz · PD120", "📡 SSTV running now:
  ISS"). Events announced without times only report at the start of the day. If "Satellites" is off in *Bands &
  modes*, the message says that nothing would be recorded and how to switch it on.
- New event kind *SSTV event* under *Settings → Notifications → Always report* – always sent at once, never
  collected into a digest. While an event runs the folded card keeps its red frame (1.8.38).
- Log: `sstv_alert`, `sstv_alert_setting`, `sstv_alert_failed`.
- Self-test section 98.

## 1.8.38 – 2026-11-24

- **Tidier pages, following Tom's way of working:** rarely used cards start folded – SSTV events, schedules, both
  EiBi lists, scan history, recently heard, PSK Reporter, Wi-Fi, cleanup, devices, system updates, backup. Applied
  once per view profile (cards you folded yourself stay folded); afterwards your own unfolding is kept, and *Reset
  arrangement* restores this default.
- **Short state in the title of a folded card** (e.g. "SSTV events · now: ISS until …", "Schedules · next: Night
  Mon 22:00", "Scan history · last run 10:51 · ok", "Devices · NESDR SMArt v5 in use", "Cleanup · automatic: older
  than 30 days · 41 % used", "Backup · last backup 3 days ago").
- **Red frame when a card needs attention** – also folded: SSTV event running, schedule that cannot apply, last scan
  run failed, PSK Reporter offline, Wi-Fi lost or very weak, card ≥ 85 % full, new stick waiting or main stick
  missing, restart needed / system update failed, backup failed.
- *Notices* only appears when there is an open notice.
- The hit list is only reloaded while the Hits tab is open (the count at the tab stays up to date).
- Self-test section 97 (with jsdom).

## 1.8.37 – 2026-11-24

- **Fix: "Restart needed" after a system update only appeared after pressing "Check now".** The card stopped
  polling the moment the update was done, but the restart wish was noted by the scheduler a few seconds later.
  Now the dashboard reads it directly from the result of the update, and the card loads once more shortly after.
- **Restart needed – visible early and everywhere:** red frame in the system updates card, "· restart needed" in its
  title, and a notice ⚠ "Restart needed" in the header until the Pi has restarted. Before installing, a pending
  kernel/firmware update is now said clearly ("the Pi needs a restart afterwards") instead of a small addition.
- **Newer kernel detected:** if a newer kernel of the same type is installed than the one running (also after
  `apt` via SSH), "restart needed" appears with both versions. Display only – the nightly automatic restart still
  follows the result of a dashboard update, so a wrong detection can never restart the Pi every night.
- Self-test section 96.

## 1.8.36 – 2026-11-24

- **Swapping sticks without settings** (step 3 of 3). If only one RTL stick is plugged in and it is not set to
  *ignore*, it is used – even brand new and without a role. Before, a swapped or newly plugged stick was only used
  after giving it a role in the stick card, and until then nothing scanned. Order: main stick > exactly one spare >
  the only plugged-in stick. With several sticks the roles decide as before; a new second stick never steps in.
  The stick card shows "in use (only stick)", the notice says "Other stick in use: …" instead of "New stick waits for
  assignment" / "Main stick missing"; log `stick_single_used`.
- **No more duplicate sticks:** if the serial number is not read once (right after plugging in), the stick is now
  recognised by its USB port instead of getting a second entry `port:…`; existing duplicates are merged the next
  time the serial number is read (log `stick_merged`) – the entry with the serial number keeps its settings.
- **Slimmer stick card:** name, serial number, state and shortwave; the role (with a single stick), ppm and gain
  moved under *Advanced* (open when a value is set). Texts no longer say a new stick is never used.
- Self-test: section 50 for the new behaviour, new section 95.

## 1.8.35 – 2026-11-24

- **Antenna per schedule** (step 2 of 3). Every schedule can bring its own antenna: *as in the scan box* (default –
  nothing changes for existing schedules), *automatic by band* or a fixed profile. Chosen when adding a schedule or
  directly in the schedule list. While the schedule applies, scans and satellite passes (including the beam
  planning) use that antenna; the scan box says "Schedule … applies now – antenna: …" and checks the antenna range
  against the bands of the schedule. Afterwards the choice in the scan box applies again; Live is never changed.
- Self-test section 94.

## 1.8.34 – 2026-11-24

- **Fix: "Scan now" ended as "Scan failed: scan requested, scheduler running, but run_cycle.sh did not start".**
  When a satellite pass was running or just beginning, the scan run found the stick taken and gave up silently;
  after 3 minutes the dashboard could only report a generic failure. Now a requested scan **waits for the pass and
  starts by itself afterwards** (order of precedence: pass before scan); the scan box says why it waits
  (`scan_waits_for_pass`), after an hour of waiting the request expires.
- *Stop* on a waiting request drops only the request (`scan_request_cancelled`) – before, the same button would
  have cancelled the satellite recording.
- If Live is running, a requested scan reports at once that Live has priority (was: stuck at "requested"); if the
  scan run itself finds the stick or the run lock taken, the reason appears in the scan box.
- **New version at a glance:** a highlighted "⬆ 1.8.xx" button in the header of every page (leads to the update
  card) and a large box "New version … available – installed is …" in the update card (was a small grey note).
  On phones the small version number next to the logo makes room for it.
- Device card: the antenna hint now says where antennas are chosen (scan box and Live, since 1.8.33).
- Log: readable names for the scan request events.
- Self-test section 93.

## 1.8.33 – 2026-11-24

- **Antennas belong to what you do, not to the stick** (step 1 of 3). Choose the antenna in the scan box (also used
  for satellite passes) and – new – separately in Live: a fixed profile or **"automatic by band"** (the profile whose
  frequency range fits, the narrowest first; if none fits, the profile without a range; with a single antenna that
  one). Stored in `data/antennas.json` (`use`), saved immediately, logged as `antenna_changed`.
- **The frequency range is only a hint, never a block:** scanning and listening outside of it go on; the scan box
  names the selected bands the antenna is not made for, Live says so for the tuned frequency.
- Scan windows (per window, so "automatic" follows the frequency), satellite passes and their beam planning, Live
  stations, PSK Reporter spots and pictures from Live now all take the antenna from this choice.
- The antenna fields (antenna, direction, beamwidth, elevation, range, profile) are gone from the stick card; the
  previous choice at the main stick or HF receiver is taken over once. The stick entries themselves stay untouched.
- Profiles may carry an antenna-switch output (`switch_port`) – no effect yet, prepared for a switch controlled by the Pi.
- Self-test: sections 16 and 32 for the new model, new section 92.

## 1.8.32 – 2026-11-24

- **Saving while typing:** text and number fields under Scan, System and Settings now save 2 seconds after the
  last keystroke instead of only when you leave the field. One shared mechanism for all cards (the field reports
  "changed" after the pause, every card saves as before); leaving the field afterwards does not save a second time.
  - not saved: incomplete or invalid numbers (just "-", out of range), password and search fields, fields under
    Live, Hits, Stations and Log (their filters already react while typing);
  - only when leaving the field, as before: the station name (renames the Pi in the network and the backup
    folder) and the networks without password (a half-typed `192.168.1.0/2` must never be allowed, not even briefly);
  - if a card redraws itself after saving (stick list, antenna profiles) or during a refresh, the cursor stays in
    the field and nothing typed meanwhile is lost.
- Self-test section 91 (jsdom).

## 1.8.31 – 2026-11-24

- **Hits page by page** instead of one endless list (up to 400 cards at once – heavy on the Pi and the phone):
  *Per page* 25 / 50 / 100 / 200 below the list, ◀ ▶ above and below, "51–100 of 734 hits". Any change of a filter,
  the sort order or the search goes back to page 1; paging at the bottom scrolls back up to the filters.
- The page size is stored on the Pi in the view profile (PC / phone, like the filters), so every browser keeps it.
- `/api/hits` takes `offset` and returns `total`.
- Self-test section 90.

## 1.8.30 – 2026-11-24

- **Callsign alert also for Live, at once.** Watchlist rules "callsign" (`DL1ABC`, `DL*`) and "distance from"
  were only checked against scan hits, once a minute and only after the scan had finished. Now every callsign
  newly heard in Live (FT8, FT4, APRS …, also the unattended watch) is checked immediately and reported by mail/push
  ("heard in Live – see Stations"). A station that calls every slot appears in the log at most once per rule within
  the quiet time; the notification limit per rule stays as before.
- Alert text with everything at a glance: callsign · band, frequency, mode · SNR · locator and distance – for
  scan hits as well.
- Log: `live_alert_failed` ("Callsign alert (Live): error").
- Self-test section 89.

## 1.8.29 – 2026-11-24

- **Fix: scans hung for hours on short wave with the RTL stick.** On the dev Pi, from about 01 to 08 UTC every scan
  stood still at "80m scans 0/x" for 10 minutes until the watchdog ended it – 149 times since 21 Nov, on 24 Nov
  every run for 6 hours until a reboot. CPU was idle meanwhile and the request to free the stick was not heard:
  the FT8 slot recording read from `rtl_sdr` without any time limit, so a stick that stopped delivering data
  blocked the scan, and nothing reset the stick. Now every read in the FT8/FT4 slot recording (RTL and PMSDR)
  gives up after 6 s without data; for the RTL stick on short wave (slot and long recordings such as SSTV) the
  stick is then re-registered on USB (like unplugging) and the step tried once more (`rtl_no_data`,
  `rtl_usb_reset`, `rtl_recovered` in the log). If it still delivers nothing the step fails within seconds with a
  clear message instead of blocking the scan for 10 minutes.
- Long recordings now report a sign of life while they run (SSTV up to 120 s).
- **Hung scan: where was it?** Before ending a hung scan the scheduler has the scanner write a dump of all its
  threads to `log/scanner_stall.txt` (faulthandler on SIGUSR1, included in the diagnostics); the innermost calls
  are in the log entry "Scan hung" (field *Location*).
- Log: readable names for "Scan hung", "RTL-SDR re-registered on USB", "FT8/FT4 watch failed", "SSTV watch failed".
- Self-test section 88.

## 1.8.28 – 2026-11-24

- **Less SD card wear in idle.** The diagnostics of the dev Pi showed ~1.7 MB/min written to the card while idle,
  although the files themselves changed by only ~0.7 MB per hour – the rest was file system journal for files
  created, deleted or rewritten many times a minute. Now:
  - `data/sdr_tools.json` (driver spelling for direct sampling) is written only when it changes – it was rewritten
    with every dashboard query (~6,500 times per hour);
  - the web server keeps one idle connection to `data/scanner.db`, so `scanner.db-wal` and `-shm` stay in place
    instead of being created and deleted with every short query (~2,000 times per hour); it holds no read lock and
    switches to the new file after a backup was restored (`db_keeper_failed` in the log if it cannot open it);
  - the stall watch keeps `log/webapp_stall.txt` open and writes only on a real stall (was: write and remove a
    marker line every 10 s); old marker lines are removed once at start;
  - health state: the kernel log position and the Wi-Fi level series alone no longer trigger a write each minute
    (saved with the 10-minute alive stamp); mDNS state only when it changes (was every 30 s);
  - WSJT-X output state in the RAM folder (was every 10 s on the card); scan progress only when it changes,
    at least once a minute (was every 2 s).
- Self-test section 87 checks all of this.

## 1.8.27 – 2026-11-17

- **Fix: SSTV events "Fetch now", "Add" and delete failed** with "cannot access local variable 'data'" (since
  1.8.13 – the request was read only further down). Self-test section 86 checks every early command route for this.
- **New screenshots** for the README (scan, system, settings, log, stations) – current version with schedules,
  the new service names and the English UI; personal data (Telegram chat ID) removed, all shrunk with pngquant.
- **Log:** readable names for the newer events (system updates, notices, restart after an update, refused
  requests from foreign websites, credentials password, images from Live, view profiles, backup folder move …)
  instead of internal names such as `sysupgrade_done`.
- **English dashboard:** SSTV export hint fully translated (was half German), "Digital (narrow/wide)",
  "PMSDR control", "of which" in the SD card tile, the placeholder of the website application password.
- **Images from Live:** no alt text in the empty thumbnail frame while loading; if a thumbnail cannot be made the
  frame says so ("no preview – tap for the image") and the reason is logged once (`live_thumb_failed`).
- Self-test: section 63 waits until its test process is visible (was flaky).

## 1.8.26 – 2026-11-17

- Self-test section 83 (documentation) now flags every old name `hamscanpi` outside the notes on the renaming –
  also bare ones such as a clone into `hamscanpi` (README and docs are already free of them).

## 1.8.25 – 2026-11-17

- **System updates for Raspberry Pi OS from the dashboard** (*System → System updates*), no SSH needed:
  - checked once a week (and with *Check now*): pending packages listed (old → new), a quiet notice
    "System updates available: N packages" (no mail/push);
  - installed only on request (*Update system*): starts as soon as no scan runs and no pass is due within 20 min,
    runs as its own systemd job – free-space check, dpkg repair, `full-upgrade` non-interactive keeping your
    configuration files, `autoremove`, `clean`; progress and log in the card; new scans pause meanwhile;
  - restart at night after kernel/firmware/libc/systemd updates at a chosen hour (default 04:00), only when no
    scan or pass runs or is due and nobody listens to Live in the browser – otherwise the next night; can be
    switched off, *Restart now* always works. The restart notice says "Restarted after a system update".
- New root helper `/usr/local/sbin/hesperosdx-sys` (in the sudo rule), set up by the update.
- Self-test section 85.

## 1.8.24 – 2026-11-17

- **Images from Live:** new card in the Live tab with the SSTV pictures and weather fax charts decoded in Live
  (before, they were only in the decode list while Live ran and then hard to find). Thumbnails (240 px, made on
  demand in RAM – not on the SD card), tap for full size, ↓ download, ✕ delete, filter SSTV / weather fax / ★;
  each picture shows mode, completeness, frequency and when it will be deleted.
- **★ keeps a picture** beyond the 30-day cleanup (`data/live_keep.json`, part of every backup).
- **SSTV to the website by hand** ("↑ To website", same as on hit cards) when the SSTV export is set up.
- The Live decoders write a small description next to each picture (`live_*.json`: frequency, demodulator, SSTV
  mode, completeness); the cleanup removes it together with the picture. New `GET/POST /api/live/images`,
  `GET /api/live/thumb`, `/files/<name>?dl=1` downloads.
- Self-test section 84.

## 1.8.23 – 2026-11-17

- Documentation: the udev rules are named `20-hesperosdx-rtlsdr.rules` and `90-hesperosdx-pmsdr.rules` since
  1.8.15 (README, docs/pmsdr.md still named the old files).
- Backups now say "Hesperos DX" in their manifest (was still "HamScanPi"; both are read).
- Self-test section 83 checks the documentation: no old service, folder or file names outside the notes on the
  renaming, every program it names exists.

## 1.8.22 – 2026-11-17

- **Security: commands from other websites are refused.** The dashboard did not check where a command came from –
  a website opened in the same browser could have sent commands to the Pi (settings, Wi-Fi, restart, update),
  without a password or from a trusted network even without login. Now every POST with a foreign `Origin` (or
  `Sec-Fetch-Site: cross-site`) is answered with 403 and logged (`foreign_request_blocked`); scripts and `curl`
  keep working.
- **Notice "Dashboard without password"** (info, no mail/push). Acknowledged it stays quiet; it disappears once a
  password is set.
- **Credentials never in plain text in backups.** Default: without credentials; on request encrypted
  (`secrets.enc`, AES-256/PBKDF2 via openssl) with a password of your own – at your own risk. The password is
  kept only on the Pi (`config/.backup_key`, 600) and in no backup. Restore asks for it; without it the
  credentials currently on the Pi are kept (before, restoring a backup without credentials emptied them). An
  automatic backup set to "include credentials" (plain text) is switched to "without" once, with a notice.
  `backup.py create --secrets none|encrypted`, `restore --password`. Setup installs `openssl`.
- **Fewer SD card writes:** system history collected in RAM and written every 10 minutes (one write instead of
  ten; the history in the dashboard shows both), the health check's "alive" stamp saved every 10 minutes (state
  changes at once), unchanged notices no longer rewritten every minute.
- **Diagnostics:** `io_files.txt` – which file is written how often (inotify, since the web server started) –
  and `webapp_mem.txt` – what the web server holds in memory.
- Self-test section 82.

## 1.8.21 – 2026-11-17

- **Dashboard settings on the Pi, per view profile (PC / phone).** Card layout and folded cards, design, language,
  hit filters, last open tab, Live volume and gain, map and history view, satellite list options were kept only
  in the browser – every browser (and `hesperosdx.local` vs. the IP address) started from scratch. Now they are
  stored on the Pi in `data/ui_prefs.json` and are part of every backup (no credentials in it). The Pi sends them
  with the page (no flicker, no extra request); the browser sends changes collected every 2 s (new
  `web/prefs.js`, `POST /api/ui-prefs`).
- Profile chosen automatically – phone when the screen is used by touch and its shorter side is at most 600 CSS
  pixels (a phone stays a phone in landscape, a tablet counts as PC) – or fixed under *Settings → Station → View
  profile*; there also "take over from PC/phone" and "reset profile" (the language stays).
- An empty profile takes over the settings of the first browser that opens it, so your present layout stays.
- The language now belongs to the profile as well; the Pi-wide language (notifications) is still set when you
  switch it.
- Self-test section 81.

## 1.8.20 – 2026-11-17

- **Schedules you can follow:** each entry shows "running now", "next Thu 22:00" or "switched off" and its last
  run ("last Tue 22:00 · 4 hits"). Every scan remembers the schedule it ran under (new column `run.schedule`).
- **Schedule the selected SDR stick cannot receive** (e.g. 70 cm while the PMSDR is selected): framed in red with
  the note "The current SDR stick does not support these bands" and marked inactive – it does not apply (as
  before, but now visible). Your on/off tick stays, so it works again after switching the device.
- **Scan right at the beginning of a schedule window** instead of waiting for the next regular scan (with
  "every 60 min" a 30-minute window could be missed completely). A pass coming up or running goes first; with
  the automatic scan switched off schedules do not scan (shown in the list). Log `schedule_start` /
  `schedule_end`.
- **Order of precedence: satellite pass > schedule > Live > normal scan.** Live in the browser now pauses for a
  satellite pass and for the first scan of a schedule window and continues afterwards on the same frequency –
  the browser reconnects the audio by itself; Live card and banner show "paused for …". Before, a pass was
  skipped while Live ran in the browser (only the continuous watch paused). Further scans inside the window wait
  while Live runs. If Live does not free the stick within 2 minutes, the pass/start scan is skipped and logged.
- Schedule list: weekdays and hint in English in the English dashboard.
- Fix: a message still named the old service `pmsdr-scheduler.service`.
- Self-test section 80.

## 1.8.19 – 2026-11-17

- **Live favourites: better name suggestion** – mode, name and frequency, e.g. "RTTY DWD Pinneberg 7.646 MHz",
  "NAVTEX international 518 kHz", "FM PMR446 Kanal 2 446.01875 MHz", "WFM SWR3 98.4 MHz", "FT8 14.074 MHz".
  Mode: the chosen or automatically detected decoder, otherwise the demodulator. Name, in this order: the
  utility station on fixed weather/NAVTEX frequencies (DWD Pinneberg, Northwood), the RDS name, the fixed channel
  from the band plan (with channel number, without frequency remains), the station on air according to EiBi
  (shortwave), otherwise the band. Frequency without needless zeros. Names may now have 60 characters (was 40);
  on the phone the name field takes the full width. New `GET /api/live/favname`.
- Fix: frequencies on odd channels (e.g. PMR446 446.00625 MHz) were rounded to 4 decimals in the Live field after
  choosing a favourite or from "Recently heard" – Live then ran 50 Hz off and the ★ was not shown.
- Self-test section 79.

## 1.8.18 – 2026-11-17

- **Renaming on the Pi, step D (last step) – backups.** Folder on USB stick / network share
  `HamScanPi-Sicherungen` → `HesperosDX-Sicherungen`, files `hamscanpi-backup-…` → `hesperosdx-backup-…`.
  Once the target is mounted, this Pi moves its own folder (its host name) into the new folder – merged without
  overwriting; folders of other Pis stay where they are and move with their own update; an empty old folder is
  removed. Old files and folders are still listed, sorted by date together with the new ones, and can be restored;
  "keep the last N" counts both names. Renaming the station also takes a folder still lying in the old place along.
  Log `backup_dir_moved`.
- Fix: moving a backup folder whose name only differed in upper/lower case from a folder in another place was
  treated as a pure rename.
- Self-test section 78.

## 1.8.17 – 2026-11-17

- **Renaming on the Pi, step C – program folder `~/hamscanpi` → `~/HesperosDX`.** The update moves the folder and
  at once leaves a link (symlink) at the old place, so everything that still knows the old path keeps working:
  the processes running during the update, own scripts and crontabs, SSH habits. Absolute paths stored in the
  databases (`data/*.db`, e.g. recordings and pictures of hits) and in `data/*.json`, `config/*.json` are rewritten
  to the new place (file permissions kept). The services are set up with the new path and restarted. If the target
  already exists the folder stays where it is (notice in the log). Log `dir_moved` (with the number of rewritten
  paths). New installations clone into `~/HesperosDX`.
- Hints and commands name `~/HesperosDX`; RAM folder `/dev/shm/hesperosdx-…`, log file sent by mail/Telegram
  `hesperosdx-log-….txt`.
- Self-test section 77.

## 1.8.16 – 2026-11-17

- **Renaming on the Pi, step B – name in the network:** a Pi without a station name of its own is now
  `hesperosdx.local` (was `hamscanpi.local`): on the update its host name changes from `hamscanpi` to `hesperosdx`,
  without a transition. The new address is shown in the update log and as a notice ("New address in the network:
  hesperosdx.local"); the IP address keeps working; its backup folder on the USB stick/share moves along.
  With a station name of its own nothing changes (the name in the network comes from it, e.g. "DO1GMT-DevPi" →
  `do1gmt-devpi.local`). A Pi with another host name of its own announces `hesperosdx.local` in addition, as before
  with the old name. New installations get `hesperosdx`. Log `hostname_changed`.
- Download names: `hesperosdx_<band>_<MHz>_<time>.png` (spectrum), `hesperosdx_swl_<date>.adi` (ADIF export).
- Self-test section 76.

## 1.8.15 – 2026-11-17

- **Renaming on the Pi, step A – services and system files are now called `hesperosdx-*`** (technical name
  HesperosDX): `hesperosdx-web`, `-scheduler`, `-rescue`, `-mdns`, `-update`; helpers `/usr/local/sbin/hesperosdx-net`
  and `-store`; sudo rule `/etc/sudoers.d/hesperosdx`; `/mnt/hesperosdx-usb`, `/mnt/hesperosdx-nas`; NAS credentials
  in `/etc/hesperosdx/` (still readable by root only); journal, login and Wi-Fi settings and the udev rules under the
  new name. The update switches safely (`bin/migrate_services.sh`): stop the old services, start the new ones, check
  that all run and the dashboard answers – only then remove the old services, sudo rule and helpers. If the new ones
  do not come up, the old ones keep running (notice and log `services_rename_failed`). The update itself still runs
  in the old update service; that one goes with the next update. The USB stick or share is mounted at the new place
  within a minute. Diagnostics also contain the journal of the old services (last 2 days).
- **WordPress plugin 1.5.0 in the folder `hesperosdx-sstv-galerie`** – for WordPress a new plugin: deactivate and
  delete the old one (1.4, `hamscanpi-sstv-galerie`), upload and activate the new one; pictures, settings, SSTV
  reporters and application passwords stay. While the old one is still active the new one stays idle and shows a
  notice (the plugin code is now loaded from `includes/` so the two cannot clash). Theme template under
  `<theme>/hesperosdx-sstv/galerie.php` (the old folder still works). Tested in WordPress 6.8.
- Self-test section 75.

## 1.8.14 – 2026-11-17

- **Live favourites:** a "Favourites" drop-down above the frequency (grouped by band). Choosing one tunes Live there
  with demodulator, tuning step and decoder (and starts Live if it is not running). ☆ next to the frequency saves
  the current setting (★ = already a favourite, tap again to remove); the suggested name is the RDS station, the
  channel name or band and frequency. "Manage favourites": rename, order, delete. Stored on the Pi (settings
  `live_favorites`, up to 100) – the same on PC and phone, included in every backup. Log `live_favorites_saved`.
- **Live decoder choice fixed:** choosing CW, RTTY, SSTV, NAVTEX or weather fax by hand silently fell back to
  "automatic" (the server only knew FT8/FT4, packet and POCSAG). Now every decoder in the list can be chosen.
- Self-test section 74.

## 1.8.13 – 2026-11-17

- **New card "SSTV events"** below the satellite passes: when the ISS (and other satellites) send pictures.
  There is no official machine-readable list, so once a day two public sources are read (`bin/sstv_events.py`):
  the Libre Space forum (topics "ISS SSTV Event - from … to …", reliable dates) and AMSAT-UK ("scheduled to begin
  on … 15:10 UTC and will end on … 17:45 UTC", exact times). The same event from both is merged: times from the
  more exact source, links to every announcement kept, frequency and mode when they are mentioned. Shown: running,
  upcoming (in N days), ended (for 3 more days). Each event shows how many pictures were received here during it.
- **Own entries** (satellite, start and end as date or date and time – in the time set under Settings → Station, frequency, mode, link), e.g. for
  campaigns of other satellites; deletable.
- **"Received here in the last 48 h"**: SSTV pictures per satellite channel – shows what is sending right now, also
  without an announcement.
- If a source is unreachable its last events stay; the card shows each source with its last fetch or the error.
  Fetching once a day can be switched off; "Fetch now" fetches at once. Log `sstv_events_fetched`,
  `sstv_events_source_failed`.
- Publishing file: changed text files now go in as a patch (only the changed lines), only binary files whole –
  e.g. this version 88 KB instead of 468 KB.
- Self-test section 73.

## 1.8.12 – 2026-11-17

- **Publishing file with only the changes:** `hesperos-publish.sh` used to carry the whole project (about 9 MB) every
  time. Now it carries only what changed since the version on GitHub – usually a few KB. Before publishing it checks
  that GitHub is still exactly at that version (otherwise it stops and says which version is missing) and after
  applying the changes it compares the result with a checksum of the intended state; if anything differs nothing is
  published. `FULL=1 bash devtools/build_publish.sh` still builds a complete file.
- **Smaller screenshots:** the documentation images were shrunk from 4.3 to 1.8 MB without visible difference
  (`devtools/shrink_screenshots.sh`, pngquant). git keeps every version of an image for good – on GitHub and in the
  copy on every Pi – so new ones go in shrunk; the self-test warns about images over 400 KB.
- Self-test section 72.

## 1.8.11 – 2026-11-17

- **Renaming the station takes its backup folder along:** the backups on the USB stick or network share are kept in
  a folder per Pi name; renaming the station (and with it the Pi's network name) started a new folder each time.
  Now the old folder is renamed – or, if the new name already has one, its files are moved in (nothing is
  overwritten). If the stick is not plugged in or the share is unreachable at that moment, it is done as soon as
  it is back, several renamings in their order. Log `backup_dir_renamed`.
- Publishing: the publishing file copied the new files with their old time stamps; a changed file with the same size
  and the same second as in the working copy was taken as unchanged by git and not published. Now copied with
  fresh time stamps (found by self-test section 67, which failed now and then).
- Self-test section 71.

## 1.8.10 – 2026-11-17

- **New logo:** the evening star (Hesperos) sending – a star with radio waves on both sides. The old antenna mast
  was read as an "A". Header, browser tab (favicon), login page, home-screen icons and README.
- **USB stick pulled out without "Eject" and plugged in again** (e.g. renamed on the PC): it came back under a new
  device name (sda → sdb) while the old mount stayed – every backup ended in "Input/output error". Now the dead
  mount is released when the stick is gone, a stick that comes back under a new name is remounted (helper
  `remount-usb`, log `usb_remounted`, `usb_gone_unmounted`), and a backup that hits a read/write error remounts
  once and tries again; if it still fails the message says what to do.
- **Read errors on a USB drive no longer advise replacing the SD card:** kernel errors of another drive than the
  system disk (also FAT messages like "Directory bread failed", which were not recognised at all) raise their own
  notice "Read/write error on the USB drive".
- **Wi-Fi search shows the networks:** "Search networks in range" put the results only into the suggestions of the
  name field, which Firefox and many phones show only while typing – it looked as if nothing was found. Now a list
  to tap (name, signal, security, "known"); tapping fills the name and jumps to the password (open networks: no
  password needed). A failed search shows its reason instead of "no networks found"; logged as `wifi_scan`.
- **Diagnostics file name contains the Pi's network name:** `hesperos-diagnose-<name>-<date>-<time>.tar.gz`.
- **WordPress plugin 1.4.3:** links to the GitHub repository `do1gmt/hesperos-dx` – in the plugin list, on its
  settings page and in the line "Received with Hesperos DX · Ham Radio Watch" below the gallery.
- Self-test sections 69 and 70.

## 1.8.09 – 2026-11-17

- **Live is visible on every tab:** while Live reception or the continuous watch runs, a notice under the header
  says so – scans pause until Live is stopped – with "To Live" and "Stop Live". The scan card shows "Next scan:
  after Live reception" instead of "due – starts soon".
- **Live: the level bar has a label and a value** ("Audio level", dBFS; tooltip: it is the loudness of the audio,
  not the signal strength).
- **Card layout:** a card dragged into the other column stayed there only until the page was reloaded, then it
  jumped back (the order was restored with too few places). Dragging sideways alone did nothing either – now the
  card goes before or after the card under the finger.
- **"Acknowledge all"** is greyed out when there is nothing to acknowledge.
- **FT8/FT4 decodes:** the "Meaning" column is gone (message only); unreadable messages keep their reason.
- **Share on the network (WSJT-X):** the box stays open; the switch is called "Send to the network". The test
  packet sends the free text `HESPEROS TEST` instead of "CQ <own callsign>" – OpenHamClock took that for your own
  transmission and removed it after about 2 s.
- **"Website" card renamed to "SSTV export"** (also in hints and docs). WordPress plugin 1.4.2: only this text in
  its set-up page – updating it is optional.
- Docs: new screenshots (scan, live with weather fax, stations and map, log, system, settings, satellite
  priorities) with the name Hesperos DX; no addresses, network names or chat ids in them.

## 1.8.08 – 2026-11-17

- **GitHub repository renamed to `do1gmt/hesperos-dx`** (step 1 of the renaming beyond what is seen). GitHub
  forwards the old address, so Pis on 1.8.07 and older still find this update. With this update the set-up
  switches the Pi's working copy to the new address by itself – only if the address is a plain GitHub address
  of a repository called `hamscanpi` and the same account really has `hesperos-dx` (a copy under the old name
  at another account stays as it is; addresses with credentials are never touched). Logged as
  `update repo_url_changed` / `repo_url_kept`.
- **Publishing file is now `hesperos-publish.sh`**, working copy folder `hesperos-dx` next to it. An old working
  copy `hamscanpi` there is taken over once (renamed, address switched) instead of cloned again; a Pi
  installation (with `data/` or settings) is never moved. The old migration file is now `hesperos-migrate.sh`,
  the self-unpacking update file `hesperos-update.sh`.
- New addresses in the update check fallback, the satellite data request id, README (install now clones into
  `~/hamscanpi`, the folder name on the Pi stays) and the self-test badge.
- Still unchanged on the Pi for now: folder `~/hamscanpi`, services `hamscanpi-*`, `hamscanpi.local`, backup
  folder and plugin folder – that is the next step.
- Self-test section 67.

## 1.8.07 – 2026-11-15

- **New name: Hesperos DX · Ham Radio Watch** (formerly HamScanPi). Hesperos, the evening star, rises when the
  night and the passes begin; DX and "Ham Radio Watch" say worldwide what it is. Changed everywhere it is seen:
  dashboard header (with the subtitle, hidden on phones), browser tab, login and rescue page, notices, mail and
  push, diagnostics, the data sent to the website, PSK Reporter software name, WSJT-X id, ADIF program id, setup
  and update messages, README and docs.
- **Kept on purpose (nothing breaks on installed Pis):** GitHub repository `do1gmt/hamscanpi`, folder
  `~/hamscanpi`, services `hamscanpi-*`, address `hamscanpi.local`, backup folder `HamScanPi-Sicherungen` and
  the backup format id (older versions can still restore new backups), plugin folder `hamscanpi-sstv-galerie`
  and its REST namespace. A station name left at the old default "HamScanPi" counts as the default, as does the
  old WSJT-X id; the default host name stays `hamscanpi`.
- **WordPress plugin 1.4.1:** now "Hesperos DX SSTV-Galerie" (replaces the old plugin in place); optional line
  "Empfangen mit Hesperos DX · Ham Radio Watch" below the gallery.

## 1.8.06 – 2026-11-15

- **Readable error messages** by mail/Telegram/ntfy (`bin/errtext.py`): what happened, whether HamScanPi handles it
  itself, and "What to do" only when something is needed – instead of "scheduler / loop_exception" and a raw data
  record. Unknown events as "name: value" lines without long program output; the technical name stays at the end
  for searching the log.
- **Live decodes show the band** (e.g. "40m FT8 …"; frequency outside a band: MHz).
- **WordPress plugin 1.4.0 – one access per Pi:** role "SSTV-Melder" (may only send images); Settings →
  SSTV gallery → *Access for the Pis* creates a user with an application password per Pi. The image list shows
  "Sent by" (station name of the Pi and user) with a filter, the log names the station, shortcode `station="…"`
  shows only one Pi's images. Older images get their station from the data sent with them. The approve link
  reaches HamScanPi also for images sent by an SSTV-Melder; links point to the unfiltered gallery page.
- Self-test section 66.

## 1.8.05 – 2026-11-14

- **Fix: PMSDR heard nothing** – the sound card recorded from *Mic* instead of *Line* (after re-plugging, e.g.
  into a hub, ALSA often falls back to the default). The diagnostics showed −89 dBFS on all bands. HamScanPi now
  sets the capture input of the PMSDR sound card to Line when it opens it (once per card, logged as
  `pmsdr_input_set`; `alsa_capture_source` in scanner.json, empty = leave alone). The diagnostics report a
  corrected input.
- **Fix: Live sent 437 MHz to the PMSDR** ("FreqProgSi570: error in calculation") when tuning from short wave to a
  UHF frequency: Live now restarts with the right receiver; the PMSDR refuses frequencies above 60 MHz.
- **Interrupted passes are no error any more:** a pass ended by a reboot or a stopped recording process is marked
  "interrupted" right away (pid and boot id are recorded) and logged as a warning `pass_interrupted` – instead of
  an error `pass_aborted` by Telegram two hours later. The recovery hint only appears when raw data exist.
- **PMSDR control under System → Services** (with *Restart*; sudo rule extended) instead of a tile under Status.
- **Fix: "Notices" card stuck at the bottom of System** – restoring the saved card order appended cards at the end
  of the tab (below the columns); now only the cards' own places are reassigned.
- **Fix: quick clicks on satellites/segments were undone for a few seconds** (and a click then flipped the wrong
  way): saves run one after another and the Pi's answer is applied only when nothing was clicked meanwhile;
  deselecting the last entry no longer silently means "whole band" (all satellites on) – it says to untick the band.
- Self-test section 65.

## 1.8.04 – 2026-11-14

- **Diagnostics package: `pmsdr.txt`** – control program (status and log), USB devices, sound cards, the sound
  card's mixer, and a short reception test on 3.573/7.074/14.074 MHz (level per I and Q in dBFS, clipping, I/Q
  balance and correlation, strongest signals). Runs only while the PMSDR is free (no scan, pass or Live).
- **WordPress plugin 1.3.1:** the gallery is never wider than the theme's content area (`--max` or the wide size
  from theme.json), also when the shortcode is placed outside a content container, and keeps a margin on phones;
  *Largest width* adjustable.
- Self-test section 64.

## 1.8.03 – 2026-11-14

- **Fix: false "aborted passes still lie as raw data" warning during every pass.** The raw file of the pass that
  is running right now was counted too; `sat_recover.py` then found nothing (or, during a pass, would have
  evaluated and deleted the file of the running pass). Files whose `sat_pass.py` is still alive, or that were
  written to in the last 2 minutes, no longer count (`housekeeping.sat_raw_orphans`, used by the warning and by
  `sat_recover.py`). The hint names the full command.
- **Who writes to the card:** the system history now notes per minute which own programs wrote how much
  (`samples.wr_by`, e.g. `scanner.py 12.3, webapp.py 0.4`); System → Status shows the top writers of the last
  24 h under "written in 24 h". The next diagnostics package says exactly where the card load comes from.
- Self-test section 63.

## 1.8.02 – 2026-11-14

- **Fix: scheduler loop failed with `FileNotFoundError … /dev/shm/hamscanpi-…/scheduler.heartbeat`.** systemd-logind
  (`RemoveIPC=yes`, the default) empties everything a user owns in `/dev/shm` when that user's last login ends –
  e.g. logging out of SSH or the end of a login session during an update. The RAM folder (scheduler heartbeat,
  level meter) was gone and every loop round failed. Now the folder is recreated when needed (`rundir.touch()` /
  `ensure()`, logged once as `rundir_recreated`), the heartbeat can no longer abort the loop, and the setup sets
  `RemoveIPC=no` (`/etc/systemd/logind.conf.d/hamscanpi.conf`, effective after the next reboot).
- **Diagnostics download on phones:** the package is built once in the RAM folder and kept for 2 minutes, served
  with its length (progress bar); repeated or aborted downloads (phone browsers fetch twice) no longer rebuild it or
  end with "Broken pipe" tracebacks. The dashboard says it is being prepared and catches double taps.
- **Dashboard opened while the Pi restarts** (update, reboot): instead of a red "Settings could not be loaded:
  Failed to fetch" and an empty settings page it says the Pi is not reachable right now and loads the settings as
  soon as it answers.
- Self-test section 62.

## 1.8.01 – 2026-11-14

- **Hit cards clearly separated:** day headings in the list (Today, Yesterday, Fri 13.11.2026 with the number of
  hits) when sorted by time, a coloured stripe by kind (satellite violet, digital blue, voice green; new and kept
  still take precedence), shadow per card, the open card framed and its head highlighted.
- **Satellite details in the hit card** (computed by the Pi when the card is opened, `GET /api/hit/sat`): satellite,
  NORAD number, channel, kind (FM/linear/probe), nominal frequency, note; pass with AOS, TCA and LOS (time,
  direction, elevation), Doppler, elevation/direction/range/motion at the hit and age of the orbital data. Shares
  the rows with the website upload (`publish.sat_rows`, now also says when there was no pass at that time).
- **Reboot message without "What to do":** says whether the restart was planned (dashboard or rescue page), a
  proper shutdown, or not shut down (power lost or crash – the scheduler now notes a clean stop in
  `data/clean_stop.json`); for unplanned restarts only the hint that possible causes are in the log.
- **Update check no longer fails silently** (one Pi stayed on 1.7.91 for days): if GitHub's raw file is not
  reachable the version tags are read via git (the same way the update fetches); after a failure it retries hourly
  instead of daily; a check time in the future (clock ahead) no longer blocks checking; the last known version is
  kept; after 3 days without success a notice says so (with `bin/update.sh` as way out). The check runs in its own
  thread so a slow network never delays a pass. "Update now" is no longer locked while the check fails.
- **Fix:** the update card never showed the update log, the progress while running or the SSH hint (a `return`
  came too early).
- Diagnose package: `data/update_check.json` and `git.txt` (origin without credentials, branch, commit, changed
  files). Self-test section 61.

## 1.8.00 – 2026-11-14

- **SSTV image to the website by hand:** button *↑ Auf Webseite* in every SSTV hit card – also when automatic
  upload is off or the image was below the minimum completeness. Details from the database (satellite with pass
  geometry from the orbital data when they fit the day of the image, frequency, signal, antenna, station; no Pi
  values from now). Same key as the automatic upload, so never twice on the site. The card shows the state
  (queued, on the website · view, draft · approve in WordPress, error · try again). Endpoint `POST /api/publish/hit`,
  logged as `sstv_manual_queued`. Satellite rows shared with the automatic upload (`publish.sat_rows`,
  `satellites.pass_geometry`/`compass`); upload log keeps 300 entries.
- **WordPress plugin 1.3.0:** *Weitere Bilder laden* only appears when there really are more images (the CSS
  display rule overrode `hidden`, so it also showed with 0 or 1 image); further images load by themselves when the
  visitor reaches the end, the button stays as fallback with the remaining count. Settings → **Anordnung**: order
  (newest/oldest first), grouping (day, source, pass, none), date/time zone (as in HamScanPi, UTC, site), filter
  buttons (by count, alphabetical, hidden), hand-sent images as automatic or always draft. Per image: receive time,
  source and *hervorheben* (featured row on top). Post date never in the future (a Pi clock running slightly ahead
  turned *publish* into a scheduled post).
- Self-test section 60.

## 1.7.99 – 2026-11-14

- **Times: UTC or local time** (Settings → Station → Times, default UTC): one central formatting in the dashboard
  (`tfmt`) – about 30 places that showed the browser's local time without a label now follow the setting; every
  time carries its label (UTC, MEZ/MESZ, CET/CEST …), table headers too; the clock top right shows both. On the Pi
  (`bin/timefmt.py`): notices, mail and Telegram ("since 15:20 MEZ", "late, originally …"), the activity by hour
  and weekday (Stations), the end of the permanent watch (entered and shown in the chosen time), the update window
  and the details sent to the website. Uses the Pi's time zone (also when the browser is elsewhere).
- **Schedules** keep their own time zone (`tz`: entries made so far = local time; new ones in the chosen time) and
  are evaluated in it – a weekly net at 19:00 local stays at 19:00 over the change to summer time; the dashboard
  shows every entry converted (including day shifts over midnight). EiBi times are converted too.
- **WordPress plugin 1.2.0:** the gallery groups days and shows times in the time zone HamScanPi uses (sent with
  every image), label next to every time.
- Logged: `time_mode_set`. Self-test section 59 (dashboard functions run in Node, Pi side with TZ=Europe/Berlin).

## 1.7.98 – 2026-11-14

- **WordPress plugin 1.1.0:** the gallery takes the theme's colours, corners and shadows by itself when the theme
  sets the usual CSS variables (`--green`/`--accent`, `--panel`, `--line`, `--radius`, `--ink`, `--muted`,
  `--shadow`); themes that style every `<button>` no longer change chips and cards. *Create gallery page*
  (settings page): page with the same page header as the theme's other pages (`page-hero`: eyebrow, title,
  intro) and the gallery below, page template selectable. **Log** of the last 100 receptions (time UTC, result,
  source, user, reason when rejected). Phone: two images side by side. Tested with the DO1GMT theme.

## 1.7.97 – 2026-11-14

- **SSTV images on your own website (WordPress):** every SSTV image (satellite, HF, Live) with ≥ 60 % of the
  lines goes to a WordPress site with all details – satellite and pass (AOS/TCA/LOS with direction, elevation,
  distance and Doppler at the image, frequency, TLE age), reception (signal, receiver, gain, ppm, antenna),
  station (call, locator, station name) and the Pi during reception (temperature, load, memory, undervoltage);
  all times UTC. Settings → Website: address, user, application password (never shown, not in backups without
  credentials), draft or publish immediately, minimum completeness; "Check connection", "Send test image",
  recent uploads with links. Queue with retry when offline (up to 1 h apart, given up after 14 days), Live
  images wait until they stopped growing for 90 s, fixed id per image (a retry never creates a duplicate).
  Upload in its own thread of the scheduler. Never sent: IP/MAC addresses, Wi-Fi, credentials.
- **WordPress plugin "HamScanPi SSTV-Galerie"** (`share/wordpress/`, download in the dashboard): own content type
  with drafts to approve, sources per satellite, info box in the editor; shortcode `[sstv_galerie]` – grouped
  by day (UTC), filter per source, statistics, lazy loading, "load more"; lightbox with cross-fade, arrow
  keys, swipe, info panel, deep link `#sstv-ID`. Adaptable: settings page (colours, corners, thumbnail size,
  fade time, own CSS, plugin CSS off), CSS variables, template override in the theme, filters. `docs/wordpress.md`.
- Self-test section 58 (fake WordPress), the plugin was tested against a real WordPress.

## 1.7.96 – 2026-11-14

- Fix: opening the dashboard showed a red pop-up "Scan failed …" for a scan that failed hours ago (since 1.7.95
  error pop-ups stay until tapped, so it stuck on every page load). The pop-up now only appears when a scan fails
  while the page is open. A scan error older than one hour no longer keeps the status red: "Ready", with the
  reason of the last failed scan in small print below.

## 1.7.95 – 2026-11-14

- **Cards can be moved and folded** – handle ⠿ top right of every card: drag with mouse or finger (the page
  scrolls along at the edge), or focus it and use ↑/↓; ▾ folds a card. Stored per browser (phone and PC
  separately), *Settings → Station → Reset layout*. Runs in the browser only – no load on the Pi.
- **Less writing to the SD card:** satellite passes wrote 24 kHz I/Q and audio as 32-bit float per FM channel
  (≈ 17 MB/min – on the test Pi 85 % of 6 GB/day); now 16-bit (half; the stick delivers 8 bits, nothing is
  lost). Old `.raw/.aud` files are still read (`sat_recover.py`, clean-up). The level meter (every second) and
  the heartbeats (every 10 s) moved to RAM (`/dev/shm`). The diagnostics contain `io.txt` (writes in 10 s per
  process, where `/tmp` lives).
- Fix: notice **"Automatic backup failed"** could not be acknowledged and the red line stayed – both now go away
  when the automatic backup is switched off or another target is chosen. Acknowledged notices disappear from the
  list (the tick box shows them again); if the problem comes back, they reappear.
- Fix: choosing the **antenna in the scan box** went to the stick ("no main stick") when the settings were not
  loaded yet – it now always goes to the receiver that actually scans.
- **Scan although "off":** the scheduler no longer assumes "every 30 min" when the settings file is momentarily
  unreadable (scans nothing and logs it); a scan request left over from before a restart expires after 10 min.
  With "off" and the band *Satellites* on, the scan box says that passes are still recorded.
- "Main stick missing" looked like an alarm – now a neutral "not plugged in"; yellow only when no receiver is
  plugged in at all. The "NOT PLUGGED IN" badge is grey.
- **Pop-ups** at the bottom are bigger: green with ✓ for saved, red for errors (they stay until tapped).
  **Card headings** bigger, full text colour, coloured bar on the left.
- **System → Raspberry Pi:** address as a link (`http://<host>.local:<port>` and the IP), router, DNS servers,
  per interface the MAC address; Wi-Fi with network, 2.4/5 GHz and channel, signal, link speed and access point;
  cable with speed.
- Colour themes **Ocean, Forest, Valve, Aubergine** (besides Automatic, Dark, Light, High contrast, Night).
- `favicon.ico` for browsers without SVG icons.
- Self-test section 57.

## 1.7.94 – 2026-11-14

- Fix: **PMSDR control program still missing after 1.7.93** on the 64-bit Pi OS: the bundled `./configure`
  (config.guess from 2009) does not know aarch64 and stopped with "unable to guess system type" – on x86 it
  worked, so the self-test did not notice. The set-up now compiles directly with gcc (the command documented in
  `pmsdr.c`); on failure it prints the last compiler lines. The self-test also compiles for aarch64.
- **Settings save by themselves** – no more *Save* buttons: a change (selection, tick box, leaving a field) saves
  the whole area after a short pause. Antennas, sticks (the main-stick question stays), keep recording, automatic
  backup, WSJT-X network, notifications, trusted networks. The confirmation now appears at the bottom of the screen
  too (green, errors red and longer) and the changed field flashes – also where the note under the area was out
  of sight (satellites). Errors stay until the next change.
- **Themes** (per browser, button top right or Settings → Station → Theme): Automatic (follows the device),
  Dark, Light, High contrast (black/white, strong lines – for old or pale screens), Night (red, keeps the eyes
  dark-adapted). All colours are now variables.
- The *HF receiver* block under System → Devices is gone; the PMSDR antenna is chosen in the scan box like for
  the stick.
- **Backup to USB stick and network share** in the dashboard (System → Backup → Where to back up): list of
  plugged-in drives, *Use for backups* (mounted by UUID, mounted again after re-plugging or a reboot), *Eject*;
  NAS/FRITZ!Box/Windows share with address, user and password (password only in `/etc/hamscanpi/nas.cred`, root
  only), re-mounted every 10 min after a dropout; backups in `HamScanPi-Sicherungen/<host>/`; backups on the
  target (also of other Pis) can be restored from the list. Root actions through
  `/usr/local/sbin/hamscanpi-store` (sudo rule for exactly this file, never formats). New packages cifs-utils,
  ntfs-3g.
- Self-test sections 55–56.

## 1.7.93 – 2026-11-14

- Fix: **System → Status** (was "Zustand") stayed empty since 1.7.76 – a local import in the update request hid a
  module, `/api/system` answered with an error. The card shows storage, recordings, throttling, clock, services and
  write load again. New self-test section 51 calls every dashboard request once.
- Fix: *Check automatically* in the update card showed "daily" after a reload although "weekly" was saved (and used).
- **PMSDR on a fresh Pi:** the set-up builds the control program from the bundled source (`share/pmsdr`, GPL-3,
  SHA-256 checked) with one correction – `size_t` for `getline()`: GCC 14 (Debian 13) rejects the original, older
  compilers built it with a memory overwrite on 64-bit. The service creates the command FIFO before it starts (the
  program does not; `/tmp` is empty after every boot) and no longer passes `-u` (a UDP port option, not the FIFO);
  hotplug as before. Messages say what is wrong: "control program missing – install the update" vs "control not
  running – unplug and plug in again". Build packages libusb-1.0-0-dev, libreadline-dev.
- **Wi-Fi repairs itself** (`bin/netheal.py`, every minute): router not answering → reconnect (2 min), Wi-Fi off/on
  (5 min), restart NetworkManager (9 min), reload the Wi-Fi driver brcmfmac (14 min), then again every 30 min; no
  reboot. Notice while it is down, event "Wi-Fi was N min gone – back again" with what helped, history in
  `data/wifi_log.json`. Left alone with a network cable.
- **Fallback Wi-Fis** (System → Wi-Fi): add/remove networks such as a phone hotspot (below the main Wi-Fi in
  priority; switching back to the main Wi-Fi every 10 min when it is in range); networks in range can be searched.
  Passwords stay with NetworkManager (root only).
- **Wi-Fi signal** in the system history (new chart, dBm) and a notice when it is weak (median < −75 dBm for 15 min).
- **Name of this station** (Settings → Station, default "HamScanPi"): mail subject and sender name, push title,
  browser tab and header, WSJT-X/OpenHamClock id, PSK Reporter antenna info – and the host name in the network
  ("HamScanPi-AFGN" → hamscanpi-afgn.local, /etc/hosts and avahi updated). With an own name the extra
  hamscanpi.local is not published (two Pis would fight over it).
- Root actions (network, host name) go through `/usr/local/sbin/hamscanpi-net`: installed by the set-up, owned by
  root, sudo rule for exactly this file, every command checks its input.
- Self-test sections 51–54; the GitHub workflow builds the PMSDR program with GCC 14's strict rules.

## 1.7.92 – 2026-11-06

- **The page reloads itself after an update:** an open browser kept running the old program (the header already
  showed the new version, but displays and translations were old – e.g. the PSK Reporter line); the server now
  reports its version, and when it differs from the page's, the page reloads (not while you are typing, never in
  a loop).
- English UI: "(Anruf 145.500)" in band segments → "(calling 145.500)", band name "Wettersat" → "Weather sat" in
  scan history and log, "no suitable receiver connected – skipped: …", "cancelled by the user after … s".
- New screenshots for the README (scan, hits, stations, map, live, log, system, settings – English UI).

## 1.7.91 – 2026-11-06

- Phone jump bar: the chips follow the order of the cards on the screen (on phones CSS rearranges them – e.g. on
  the scan tab "Bands & modes" comes before "Satellite passes"), and the highlighted chip is the card you are
  actually in (before it could show "Schedules" while you were in the pass list).

## 1.7.90 – 2026-11-06

- System → Devices: sticks that are not plugged in carry a badge **"NOT PLUGGED IN"** next to the name; making such
  a stick the main stick asks first and names the stick that is actually plugged in ("Plugged in is: … – it would
  no longer be used"). Avoids picking a stale entry (e.g. one that came with a backup from another Pi).
- Publishing: GitHub releases are created with the repository given explicitly, missing ones are added, the
  newest is marked "Latest" (the box on the project page stayed at an older version), and if something fails the
  reason from `gh` is shown instead of only "not created".

## 1.7.89 – 2026-11-06

- **Spare stick steps in:** if the main stick is missing and exactly one stick with the role "spare" is plugged in,
  scans, satellites and Live use it (with its own gain, ppm, antenna, shortwave setting) instead of standing still;
  notice "Spare stick steps in: …" instead of "Main stick missing", badge "STEPPING IN" under System → Devices.
  When the main stick is back it is used again. New, unassigned sticks never step in. All parts that looked up
  "the main stick" now use the stick actually in use (`sticks.effective_main`).
- **Restoring a backup from another Pi:** if the backup's main stick is not plugged in but exactly one other stick
  is, that one becomes the main stick automatically (the old one stays registered as spare with its settings);
  notice "After the restore: … taken as main stick".
- Self-test section 50; section 12 adapted (missing main stick with a spare now continues). README: spare stick.

## 1.7.88 – 2026-11-06

- Fix: passes of satellites without a NORAD number yet (HC1PX, SakhaCube – internal numbers −2/−1) were never
  recorded: their pass keys start with a minus, and `sat_pass.py --keys -2_…` was read as an unknown option
  ("expected one argument"); the scheduler retried every 10 s until the pass was over. The keys are now passed
  as `--keys=…`. Self-test section 49.
- Publishing: the commit subject is short ("1.7.88: …", without "HamScanPi") so GitHub's file list shows what
  changed; the details from the changelog are in the commit body.

## 1.7.87 – 2026-11-06

- System → PSK Reporter: the line under the spots now starts with the receiver from the settings ("Receiver DO1GMT ·
  JN59JG · HamScanPi 1.7.87 (Settings → Station)") – that is what is reported; the last report follows with its
  time and, if different, "then still with JN58TD · …". Before, only the values of the last report were shown, which
  looked like a fixed locator as long as no new report had gone out.

## 1.7.86 – 2026-11-06

- **Version · Update card:** the button is locked and says "Up to date" when the newest version is installed;
  "Check for a new version" answers "No newer version – 1.7.86 is up to date" (or "New version … available",
  or "GitHub not reachable"); the date of the last check is shown.
- **Automatic check** every N days, set in the card ("Check automatically": never / daily / every 3 days /
  weekly / every 14 days / monthly; default daily) – done by the scheduler, no browser needed. A newer version
  gives the notice "New version … available" (once per version, until it is installed) and, depending on the
  notification settings, mail/push – new event type "New version available" under Notifications.
- The System tab no longer asks GitHub by itself on every visit (only the scheduler and the check button do).
- Self-test section 48.

## 1.7.85 – 2026-11-06

- System: the update has its own card **"Version 1.7.85 · Update"** (with "· new: …" or "· up to date") instead of
  sitting under "Status" – also as its own chip in the phone jump bar.

## 1.7.84 – 2026-11-06

- **Satellites: channel choice by chance of a signal.** When not all channels of a satellite fit into one receive
  window, the group with the highest priority × chance wins (before: priority only – for the ISS three mostly
  silent 70 cm channels won against the APRS digipeater on 145.825). The chance starts from experience values
  (Meteor 0.95, linear beacons 0.8, ISS APRS 2 m 0.7, FM repeaters 0.35, SSTV 0.15) and learns from every
  recording: per channel "signal heard yes/no" over 30 days (`data/sat_stats.json`, key `channels`). A heard SSTV
  event turns the ISS choice to 70 cm again.
- **Local carriers in satellite waterfalls** are now recognised from 3.5 dB (was 6 dB, at least 30 s) – a fixed
  carrier shows up as a mirrored Doppler curve; it is remembered as an interference line and does not count as a
  satellite signal.
- Self-test section 47. README: channel choice.

## 1.7.83 – 2026-11-06

- **Phone: jump bar** at the top of every tab (below the header, stays in place while scrolling): one chip per card
  of the tab (e.g. System: Notices, Now, Services, Devices, … Backup) – tap to jump there; the chip of the card you
  are in is highlighted. Plus a round **↑** button (bottom right) back to the top. Desktop unchanged.

## 1.7.82 – 2026-11-06

- **Shortwave per stick by hand** (System → Devices → "Shortwave": automatic / yes / no): until now HamScanPi went
  only by the model name stored in the stick, which is not always right (an older Nooelec reporting itself as
  "NESDR SMArt v5", cheap sticks with any name). "No" limits the stick to 24 MHz – 1.7 GHz – shortwave bands are not
  scanned with it, Live offers nothing below 24 MHz, the scan box says "VHF/UHF"; "yes" enables direct sampling
  for a stick without a known name. Stored per serial number. Self-test section 46.
- The serial number next to the stick name no longer wraps.

## 1.7.81 – 2026-11-06

- Publishing: `hamscanpi-publish.sh` also creates the **GitHub release** (box "Releases" on the project page, notes
  from the changelog) when the GitHub CLI `gh` is installed and logged in – and adds releases for earlier versions
  that only exist as tags (since publishing moved from the Pi to the PC the box stayed at 1.7.73). Running it again
  for a version already on GitHub only adds missing releases.

## 1.7.80 – 2026-11-06

- Update from the dashboard: the output no longer shows terminal colour codes ("[1m", "[32m✓[0m") – the set-up
  writes plain text when it is not running in a terminal, and the dashboard strips any codes left.
- The update stops the scheduler right before `git pull` (the set-up starts it again at the end), so no scan can
  start between the check for a free window and the restart and be cut off ("scan cancelled").

## 1.7.79 – 2026-11-06

- System → PSK Reporter: the line under the spots says "Last reported as <call> · <locator> · <version>" (it showed
  the values of the last report, which looked like a wrong locator after a change) and, if call, locator or
  version have changed since, "From the next report on: …".

## 1.7.78 – 2026-11-06

- Fix: the update stopped with "local changes to versioned files" although nothing had been changed – 18 program
  files were in the repository without the executable bit, the set-up makes them executable, and git counted
  that as a change. The files are executable in the repository now, and `bin/update.sh` / the set-up switch
  git's file-mode tracking off for the installation (`core.fileMode false`). Self-test section 45 extended.

## 1.7.77 – 2026-11-06

- Fix: the scan progress counted the satellite band ("80m scans 0/18" with 13 windows to scan) – satellite
  passes are recorded by the scheduler, not by the scan run, so they are no longer counted; the progress now
  reaches 100 %.
- Fix: at the start of a run the level meter showed the last value of the previous run (e.g. "70cm · strongest
  signal …" while 80 m was being scanned) – only values of the running run are shown now.
- The **version** is shown next to the name at the top of every page; the scan box shows the **serial number**
  of the main stick.

## 1.7.76 – 2026-11-06

- **Updates from GitHub, also from the dashboard:** System → Status → **"Update now"** (service `hamscanpi-update`):
  waits until no scan and no satellite pass is running, `git pull`, set-up, restart; the output appears in the
  dashboard and in `log/update.log`. `bin/update.sh` does the same by SSH (`--now` without waiting); it copies
  itself before `git pull` so the running script is never half old, half new.
- **One set-up script for everything** (`bin/setup_system.sh`, run by the installer and by every update): packages,
  DVB-T blacklist, **udev rule for RTL-SDR sticks** (fresh Raspberry Pi OS: `rtl_sdr` failed with
  `usb_open error -3` – no access for a service without a desktop login), configuration (`bin/migrate_config.py`
  now also removes bands that no longer exist, e.g. LPD), ft8_lib, the services web/scheduler/rescue/mdns/update,
  sudo rule (now also for starting the update), persistent journal, Wi-Fi power saving off, PMSDR service.
  Before, an update by git only pulled and restarted two services – new services, rules and packages were missing.
- **Installer:** asks once for the language (Deutsch / English, default from the system language; `--lang de`
  asks nothing) – its messages and the dashboard are set to it; `--port 8090` for another port.
- **No access to the stick** now gives a clear notice "No access rights to the stick" (checked every minute) and
  the scan error says so, instead of "RTL-SDR delivers no data".
- System → Devices shows the **serial number** next to the stick name (two sticks of the same model).
- **Publishing (maintainers):** `hamscanpi-publish.sh` (built with `devtools/build_publish.sh`) runs on a PC with
  git and a GitHub SSH key: working copy next to it, new files, check for personal files, commit, tag, push.
- Self-test section 45. README: installation (language, udev rule, update service), updates, publishing.

## 1.7.75 – 2026-11-06

- **Installer without questions:** ft8_lib is always built (FT8/FT4 exists on shortwave, 6 m, 2 m and 70 cm – the
  old question said "shortwave only"; a failed build only gives a warning); no password prompt (set it in the
  dashboard, the installer reminds you); the PMSDR service is set up automatically when its program exists.
  Also installs build tools and `iw`. Final message: re-plug the stick, both addresses, the next steps.
- **Self test needs nothing extra:** pysstv (MIT, pure Python, only generates SSTV test signals) is bundled in
  `devtools/vendor/` – no pip on Raspberry Pi OS (where pip refuses system installs). GitHub workflow no longer
  installs it.
- **Documentation:** quick start at the top of the README; Installation rewritten – requirements (Pi, Raspberry Pi
  OS Lite 64 bit, sudo user, network), `apt update/full-upgrade`, **installing git first** (not in the Lite image),
  everything the installer installs and changes, re-plugging the stick, first steps in the dashboard, self test,
  updates. Intro mentions shortwave with direct-sampling sticks. docs/testing.md updated.

## 1.7.74 – 2026-11-05

- **Satellites: horizon and minimum elevation** (Settings → Satellite priorities), both general settings:
  *Horizon (minimum elevation all around)* 0–30° – only the part of a pass above it is recorded (pre-roll before
  it), passes that never rise more than 1° above it are dropped; *Only passes reaching at least …* 10–60° – lower
  passes stay in the list greyed out ("too low", also in the preview) and are not recorded. Defaults 0° / 10° =
  as before. Applies to planning, the pass list, the update's wait for a free window and the "in the sky" tile.
- **Location check after a network change:** when HamScanPi is in a different network (other gateway), the
  dashboard asks on every visit until answered whether the locator is still right ("Still right" / "Save").
- **`hamscanpi.local`:** new service `hamscanpi-mdns` announces the name with the current IPv4 address via avahi
  (`avahi-publish -a`) unless the host name already is "hamscanpi"; follows address changes; a name collision
  (second HamScanPi) gives a notice. The update installs avahi-daemon/avahi-utils if missing; System → Services
  shows the address; the new-network notice links to it.
- **Stick plugged in again:** the earlier "Stick removed" notice of the same stick is acknowledged automatically,
  one notice "Stick plugged in again: … back after N min" remains.
- **Band LPD removed** – it is a segment of the 70 cm band (same 69 channels). The update removes it from
  `scanner.json`, the band selection and schedules; old hits keep their band name.
- GitHub workflow: matplotlib installed (self-test section 42 needs it – the only failing section there).
- Self-test sections 43, 44. README: horizon/minimum elevation, hamscanpi.local, location check.

## 1.7.73 – 2026-11-03

- **"Server not reachable" and stuttering Live over Wi-Fi:** the diagnostics showed the server answering its own
  checks every 10 s without delay while the browser's requests arrived in bursts every few seconds – the Pi's Wi-Fi
  chip was in power-save mode (kernel: "power save enabled") and slept between packets. The update now switches
  Wi-Fi power saving off: right away (`iw dev wlan0 set power_save off`) and permanently
  (`/etc/NetworkManager/conf.d/hamscanpi-wifi.conf`, `wifi.powersave = 2`).
- New notice "Wi-Fi power saving is on" when the Pi is connected via Wi-Fi with power saving on (checked every
  minute), with the command to switch it off.
- Self-test section 39 extended.

## 1.7.72 – 2026-11-03

- Live: the memory clean-up of 1.7.70 (gc + `malloc_trim` every 5 min) no longer runs while Live or the
  continuous watch is on – both briefly hold up all threads of the web server and could cause a short dropout.
- Live with the stick: stutter is made visible – computing time per 20-ms block (shown as "computer busy (… %)"
  from 80 %) and gaps when reading from the stick (≥ 0.3 s without data: "N× gap (up to … s)" in the status line,
  `live_gap` in the log at most once a minute with load and frequency).

## 1.7.71 – 2026-11-03

- English UI: hints containing bold text or links (e.g. the SSB hint in Live) stayed half German – translations
  with HTML are now split into their text pieces automatically, so every hint of this kind is translated.
- EiBi: "Sprache"/"Sender" in the EiBi card and the EiBi scan card appeared as "Voice"/"Station" (same German word
  as the voice segments and FM stations) – now "Language" and "Transmitter"; "(irregular)" translated; several
  languages of one broadcast are spelled out ("D,E" → "German, English"); no lone arrow when a broadcast has no
  language (fax, RTTY).

## 1.7.70 – 2026-11-03

- **Memory:** the analysis after a scan (`analyze_recordings.py`) needed 450–620 MB again and again (system history):
  the spectrum picture was computed from the first 5 s at the full recording rate – with stick recordings up to
  millions of points in double precision, plus a curve with millions of points. It now uses the 12-kHz baseband
  (hit at 0 Hz) that is computed anyway, keeps only ±6 kHz and draws ~6000 points. `iqload` reads at most 256 k
  samples per block (2 s at 1 MS/s were 50–100 MB blocks). Measured with a 1-MS/s recording: 679 → 154 MB
  (127 MB of it Python/matplotlib itself).
- The web server returns freed memory to the system (gc + `malloc_trim`) every 5 min and 5 s after Live stops;
  after Live it used to stay at 250+ MB.
- Self-test section 42.

## 1.7.69 – 2026-11-03

- **Dashboard stalls are recorded:** the web server asks itself every 10 s; before that `faulthandler` is armed
  (it runs in its own C thread, independent of the Python lock). If there is no answer for 15 s, the current stack of
  every thread is written to `log/webapp_stall.txt` and `webapp_stall` is logged (with seconds) – so the next
  "Server not reachable" shows what the server was doing. Shorter delays (> 5 s) are logged too.
- **System journal kept across reboots** (update installs `/etc/systemd/journald.conf.d/hamscanpi.conf`:
  persistent, at most 64 MB, written every 5 min): after a sudden reboot the reason (power, crash, watchdog) can
  be seen. The diagnostics package contains the last 300 lines before the previous boot, the list of boots and
  `webapp_stall.txt`.
- Self-test section 41.

## 1.7.68 – 2026-11-03

- Fix: EiBi card in Live – filters and search could appear not to work: answers to earlier requests (e.g. the
  minute refresh without the search text, or the full list while typing) arrived after the filtered one and
  overwrote it. Only the answer to the latest request is shown now.
- The list of broadcasts on air is computed once per minute; filters and search then run over it (fast on the Pi
  even with ~9000 EiBi entries).
- Search also finds country, language, transmitter site, target area and frequency ("6070", "607"); several
  words must all match ("rohrbach gloria"). Language and country lists always show all languages/countries on air.
- Self-test section 35 extended.

## 1.7.67 – 2026-11-03

- Live: the "Decodes" card is at the top of the right column again, the EiBi card "Shortwave – on air now" below it
  (since 1.7.59 the EiBi card had pushed the decodes down).

## 1.7.66 – 2026-11-03

- Documentation: README feature list brought up to date (NAVTEX, weather fax, weather RTTY, EiBi in Live and in the
  scan, WSJT-X output, station map with locator squares and fine zoom, last-run filter, new-network notice, antenna
  profiles – where to edit them, blocked scan requests and lock holders, diagnostics contents);
  `docs/testing.md` lists all self-test sections by area.

## 1.7.65 – 2026-11-03

- **Hits of the last run only:** tapping "new in last run" (hits page) or the number on the "Hits" tab now filters
  the list to the hits of the last completed scan run (its time window, without satellite passes); the line above
  the list names the window ("3 hits in the last run (18:20–18:29)") with "show all hits" to go back. Before the
  number was only a counter and the list always showed everything, including hits from hours ago.
  `/api/hits?last=1`, the response carries the window of the last run.
- "New in last run" counts like the list (without learned interference lines).
- Self-test section 37 extended.

## 1.7.64 – 2026-11-03

- Fix: a requested scan that does not start no longer hangs as "Scan requested 0 %". If the scheduler finds the
  run or receiver lock taken, it logs `scan_start_rejected` with the process holding it (new `bin/lockinfo.py`,
  via /proc) and shows "Scan not started – … (PID …)" instead; `run_cycle.sh` logs `already_running` /
  `stick_busy` with the holder as well. A request still queued after 3 min without a run is reset
  (`scan_request_stale`), and "Scan now" can be pressed again after 2 min.
- Fix: saving the EiBi scan options (max. windows, threshold, Europe only) failed ("cannot access local variable
  'data'").
- Diagnose package: lock holders, `log/scan-cycle.log` and `log/scheduler.log` included.
- Self-test section 40.

## 1.7.63 – 2026-11-03

- **New network / new IP address:** checked every minute (default route, IPv4 address, gateway and its hardware
  address); a change confirmed by two checks in a row gives a notice "New IP address: …" (same network) or
  "New network: …" (different gateway) with the dashboard link, `<hostname>.local` and the rescue page – sent by
  mail/push as the new event type "New network / new IP address" (on by default, switchable under Notifications;
  without internet it is sent later). In a different network the notice asks whether the locator still fits.
  Logged as `network_changed`. Self-test section 39. README: taking the Pi elsewhere.

## 1.7.62 – 2026-11-03

- **EiBi in the scan, like "Satellites":** new chip "EiBi" under Bands & modes, its segments are the broadcast meter
  bands. When on, each scan (after the bands) checks the broadcasts on air now according to EiBi: grouped into
  windows (≤ 30 kHz apart, centre shifted off any carrier), 3 s each, carrier level of every broadcast against the
  noise floor (spectrum without DC removal), heard from 15 dB. Results in their own log `eibi_log` (not hits), scan
  rows for the progress and the scan history. Planned by `scan_plan.py` (counts in the duration estimate), run by
  `scanner.py` (`eibi_scan`), works with the PMSDR or the stick via direct sampling.
- Card **"Shortwave broadcasting in the scan"** in the scan tab (after satellite passes; on phones as well): what the
  next scan will check (or a preview while the chip is off), options (max. windows, threshold, only Europe/global
  targets), the last check per broadcast (station, language, transmitter with distance, SNR, ✓ heard), heard/checked
  per band in the last 24 h; tapping a row tunes Live in AM.
- Self-test section 38. README: EiBi in the scan.

## 1.7.61 – 2026-11-03

- Fix: **"new in last run"** (counter on the hits page and the "new" badge) now really refers to the last
  completed scan run – also when it found nothing, was interrupted for a satellite pass or failed – and only to
  hits inside that run's time window, without satellite passes. Before it took the last *successful* run and
  counted everything since its start, so after interrupted/failed runs (or while every run was falsely "failed"
  in 1.7.48–1.7.50) it showed the hits of an older run that had found something. "Hits last scan" uses the same
  run. Self-test section 37.

## 1.7.60 – 2026-11-03

- **NAVTEX in Live** (`bin/navtex.py`): SITOR-B, 100 Bd, 170 Hz shift; character table CCIR 476 (ITU-R M.476),
  frame, bit order and polarity found automatically, FEC (every character twice, copy 5 places later) – a damaged
  first transmission is replaced by its copy; noise between messages is suppressed. Every 10 s the last 60 s are
  decoded (running text, updated in place); complete messages `ZCZC B1B2B3B4 … NNNN` appear separately with station,
  subject (weather forecast, navigational warning, SAR …) and number.
- **Weather fax in Live** (`bin/wefax.py`): HF fax 120 lpm / IOC 576 (1500 Hz black … 2300 Hz white), continuous
  decoding; start tone (300 Hz) begins a new chart, phasing lines fix the horizontal position, stop tone (450 Hz)
  ends it; without start it draws anyway. The chart grows in the decode list (saved every 10 s as
  `reports/live_wefax_*.png`, deleted after 30 days).
- **Weather RTTY:** the RTTY tone-pair search also accepts 400–500 Hz and 800–900 Hz shifts (DWD 50 Bd / 450 Hz),
  in Live and for scan hits.
- **Automatic decoder by frequency** for utility stations: NAVTEX 490/518/4209.5 kHz, weather fax DWD
  3855/7880/13882.5 kHz and Northwood, DWD RTTY 147.3/4583/7646/10100.8/11039/14467.3 kHz (±2.5 kHz, USB).
- Self-test section 36 (synthetic NAVTEX with destroyed characters, fax with phasing at two offsets, DWD RTTY,
  noise-only must give nothing). README: utility decoders.

## 1.7.59 – 2026-11-03

- **EiBi shortwave schedule in Live** (`bin/eibi.py`):
  - Below the frequency (below 30 MHz): what EiBi lists on air right now within ±5 kHz – station, language,
    target area, transmitter site with distance, end time; most likely first (exact frequency, target Europe,
    nearest transmitter), further candidates below. Updated when the frequency changes and every minute.
  - Card **"Shortwave – on air now"**: everything scheduled now in the broadcast bands 120 m … 11 m, filter by
    band, language, country, station; tapping a row tunes Live to it in AM.
  - Rules: times across midnight (day of the start counts), days of week (`Mo-Fr`, `1245`, `SaSu`, `Tu,Fr`),
    single dates (`15Sep`), entries valid only between two dates (persistence 6), inactive entries skipped;
    irregular/special days marked "irregular". Transmitter sites (`k`, `/D-k`, `/D`, country default) with
    coordinates from README.TXT; target areas composed from prefix + area (CEu = Central Europe).
  - Download: `sked-<current season>.csv`, else `sked-latest.csv`, else the previous season, plus README.TXT;
    at season change and every 14 days (checked daily); failures never touch the existing list, logged once
    (`eibi_download_failed`); manual upload of CSV and README; "Fetch now".
- Self-test section 35 (fixtures in `devtools/fixtures/`). README: EiBi.

## 1.7.58 – 2026-11-03

- **Share decodes on the network like WSJT-X** (`bin/wsjtx_udp.py`; Settings → Station → "Share on the network
  (WSJT-X protocol)"): every FT8/FT4 decode from scans and Live goes out as UDP packets in the WSJT-X "UDP Server"
  format (schema 2: heartbeat every 15 s, status with dial frequency and own call/locator before each cycle,
  one decode per message with time, SNR, DT, offset, mode and text) to one or more targets (`host:port`, multicast
  possible) – for OpenHamClock, GridTracker, JTAlert & co. Configurable id, "Save and send test packet" with a
  result per target, counters and errors shown.
- **Without network:** sending happens in a background thread with a queue (scan and Live never wait); host names
  are resolved with a 3 s limit and cached; an unreachable target is logged once and "resumed" when it works again;
  decodes of the last 2 minutes are kept and sent afterwards, older ones dropped.
- Self-test section 34 (packets read back field by field with an independent reader `devtools/wsjtx_read.py`,
  reception over UDP, outage and catch-up). README: share decodes.

## 1.7.57 – 2026-11-03

- Fix: choosing an HF antenna profile (e.g. Sigma HF-360, 0.1–30 MHz) for the stick failed with "Frequency from
  (MHz) between 1 and 6000" – the stick's antenna range started at 1 MHz, the profiles at 0.01 MHz. Both now
  accept 0.01–6000 MHz (the stick receives from 100 kHz via direct sampling). Self-test section 32 extended.

## 1.7.56 – 2026-11-03

- Station map: finer zoom – the +/− buttons zoom in half steps, mouse wheel and pinch in quarter steps (before:
  whole steps only); maximum zoom raised from 12 to 15.

## 1.7.55 – 2026-11-03

- **Station position from the most frequently sent locator.** Before, the "largest" (and since 1.7.49 the newest)
  locator won – a single deviating locator (portable operation, a decoding error, or a message where the grid
  belonged to someone else) moved a station far away (HB9MZI near Heidelberg). Now the 4-character square sent
  most often wins, within it the most precise locator; counts per locator are kept in the summary (`station.grids`),
  rebuilt once after the update.
- **Open station:** search field "Open station" (with suggestions), a click on a callsign in the list or on a
  point on the map opens everything collected for that callsign: receptions, first/last heard, best SNR, position
  used on the map; every locator sent with count, distance, period and an example message (so you can see where a
  locator came from); bands and modes; every single reception (newest first, 200 per page) with message, antenna
  and source (Live or a link that opens the hit). QRZ.com link.
- Hits list can show a single hit (`/api/hits?id=…`, with "show all hits").
- README: stations. Self-test section 31 extended.

## 1.7.54 – 2026-11-03

- **Translations checked systematically:** all tabs were opened in the English interface with test data (FT8, CW,
  RTTY, APRS, SSTV hits, stations, devices, settings), everything expanded, and every visible text, tooltip and
  placeholder checked for German leftovers; in addition all German strings in the dashboard code and the band
  plan labels were run through the translation.
  - FT8 meanings are now produced in the interface language ("QSO finished", "answers", "gives … report …
    (confirmed)", "calls", undecodable messages).
  - Decoder lines ("5 messages · 3 FT8 messages · cycle … UTC"), APRS "via", SSTV "% of the lines",
    band-plan labels (beacons, satellites, satellite downlink, ISM 433/868, digital voice / data, CW/SSB narrow,
    probe satellites), device capabilities (HF via direct sampling / driver without direct sampling), scan box
    hint, serial-number message, watch-list error, track panel, backup placeholder, clock tile, "no signal" note.
- New `devtools/i18n_check.py`: the same check as a tool (Playwright).

## 1.7.53 – 2026-11-03

- Live → **Recently heard** keeps the last **30** frequencies (was 8, stored on the Pi) and shows for each the
  band, the demodulator, the band-plan mode of that frequency (FT8, APRS, FM, repeater, SSTV, …; full segment
  name on mouse-over), the RDS station name if any and how long ago it was heard; scrolls inside the card.

## 1.7.52 – 2026-11-03

- **Station map:** switch between **callsigns** (one point per station, colour = SNR, border = mode) and
  **locator squares** (4-character squares, 2° × 1°, shaded by number of stations). Details (callsign, locator,
  SNR, distance, modes, bands, last heard – or for a square: stations, best SNR, callsigns) only on mouse-over or
  tap; no more labels next to the points.
- **Finer periods** for list, map and ADIF export: 30 min, 1 h, 6 h, 12 h, 24 h, 1 week, 1 month, 6 months,
  1 year, all (new parameter `hours`; `days` still works). The map follows period, band and search.
- README: station map. Self-test section 31 extended.

## 1.7.51 – 2026-11-03

- **Fix: every scan was marked "Scan failed (Scan beendet)" since 1.7.48.** The last line of `run_cycle.sh` was
  `[ "$CANCELLED" -eq 1 ] && exit 3`; without an interruption that test is false, so the script ended with exit
  code 1 and each successful run counted as failed (hits were saved, but status "error", error notifications,
  error counter). Now explicitly `exit 3` when interrupted for a pass, otherwise `exit 0`.
- Self-test section 33 runs `run_cycle.sh` with a stand-in scanner and checks the exit code for both cases.

## 1.7.50 – 2026-11-03

- **Antenna profiles** (`bin/antennas.py`, System → Devices → Antennas): each antenna once with name, frequency
  range and – for directional antennas – direction, beamwidth, elevation; the first profiles are created from
  the existing entries (sticks, PMSDR). Choosing a profile – in the scan box ("Antenna ▾"), at the main stick or
  at the HF receiver – is saved immediately ("✓ Antenna … – applies right away"), fills the stick's antenna
  fields (used by pass planning and hits) and is logged (`antenna_changed`). Saving edited profiles updates the
  receivers using them; editing a stick's fields by hand turns its profile off. Included in the backup.
- **Pass tile in preview** (satellites not recorded): "in the sky" in a neutral colour instead of a green
  "running".
- **Phone layout of the scan page:** scan, then bands & modes and schedules, then satellite passes and history.
- **Scan history shows the receiver actually used:** HF runs via the stick (direct sampling) appeared as
  "PMSDR"; the device is now stored per scan window (`scan.device`).
- README: antenna profiles. Self-test section 32.

## 1.7.49 – 2026-11-03

- **Station map shows all stations with a locator**, not only the 100 of the current list page (that was why it
  looked like far fewer than the 1,100+ stations). New `/api/stations/map` (compact, all matching the filters),
  drawn on a canvas so thousands of points stay smooth; above 300 points without connecting lines and fixed
  labels; paging the list no longer reloads/re-zooms the map. The note says how many of how many stations are
  shown and why stations without a locator are missing.
- **Summary per callsign** (`station` table): kept up to date on every new reception (scan and Live), built once
  from `heard` on first use. List without period/band filter reads it directly; with filters the full record is
  used with new indexes (band, time). Nothing is deleted – `heard` stays the complete record. Measured with
  300,000 receptions of 20,000 callsigns: list 0.01 s, map 0.07 s, filtered 0.2 s (PC).
- New README screenshot of the scan page. README: stations. Self-test section 31.

## 1.7.48 – 2026-11-03

- **Mixed HF/satellite operation, clean hand-over of the stick.**
  - **Scan and analysis separated:** `run_cycle.sh` holds the stick lock (`scan.lock`) only while the scanner
    runs and a new `cycle.lock` for the whole run; the analysis no longer blocks passes (before, a pass waited
    until all recordings were analysed).
  - **Yield instead of kill:** when a pass needs the stick, the scheduler writes `data/scan_yield`; the scanner
    checks it between windows, while following a QSO or packets, while keep-recording HF and in long HF captures
    and stops within 1–2 s, keeping what it already recorded (exit code 3, run "interrupted for a satellite pass",
    analysis still runs). Only after 20 s: SIGTERM/SIGKILL to the run's process group, then leftover `rtl_sdr`
    are killed (before: SIGTERM to the shell only – child processes and `rtl_sdr` could keep the stick).
  - **Planning:** the expected scan duration is now the longest of the last 5 runs (+15 %) or the dashboard's
    estimate for the current band selection (+20 %), not the median – long HF scans no longer collide with
    passes. A pass that is already more than half over does not interrupt a running scan.
  - **Scan watchdog:** no sign of life from the scanner (`data/scanner.heartbeat`, per window/step) for
    10 minutes while it holds the stick → the run is ended, notice "Hanging scan ended" with where it stood.
  - **60 s grace period** after switching on "Satellites" or changing the satellite selection/priorities: no pass
    starts (countdown and "now" button in the pass list) – browsing no longer throws out a running scan.
  - Logged: `scan_yield_requested`, `scan_yielded`, `scan_stopped` (forced), `scan_yielded_for_pass`,
    `run_yielded`, `scan_hung`, `satellites_arming`, `satellite_arming`, `satellite_skipped` (half over).
- README: scans and passes share the stick. Self-test section 30.

## 1.7.47 – 2026-11-03

- **Self-healing:** systemd watchdog for the web server (checks itself every 30 s with a request to itself;
  restarted after 3 min without an answer) and the scheduler (reports every loop, 10 s; restarted after 5 min).
  Memory limits per service (`MemoryMax`: web 500 MB, scheduler incl. scans/passes/analysis 750 MB with
  `OOMPolicy=continue`) – an outlier only hits its own service. Restarts appear as notices.
- **System → Services:** state, memory and restarts of web server, scheduler and rescue page; restart buttons,
  "Restart Pi", "Download diagnostics", link to the rescue page.
- **Rescue page** (`bin/rescue.py`, own service `hamscanpi-rescue`, port 8081): standard library only, keeps
  answering when the dashboard hangs – services, memory, latest log lines, restart services/Pi, diagnostics.
  Same password and trusted networks as the dashboard (the login works for both).
- **Diagnostics** (`bin/diag.py`): logs, satellite log, kernel and service journal of the last 2 days, system
  history, notices, check state, settings without credentials, memory/disks/processes – one tar.gz.
- Restarting needs root: install and update create `/etc/sudoers.d/hamscanpi` (checked with `visudo`), allowing
  exactly `systemctl --no-block restart hamscanpi-web|hamscanpi-scheduler|hamscanpi-rescue` and
  `systemctl reboot`. Requests are logged (`restart_requested`, `reboot_requested`, with IP).
- README: "When something hangs". Self-test section 29.

## 1.7.46 – 2026-11-03

- **Cause of the hangs in mixed HF/satellite operation fixed: memory during the analysis.** The system history
  showed `analyze_recordings.py` with 476 MB and only 128 MB free before the hang (and an out-of-memory kill on
  29.10.). The analysis loaded every recording completely in double precision and kept 6–8 copies – harmless for
  the former 10 s recordings, but 400–500 MB for the 90–120 s shortwave recordings since keep-recording (1.7.28)
  and HF via the stick. The Pi then swapped until the dashboard stopped answering.
  New `bin/iqload.py`: recordings are read in 2 s pieces, mixed to the hit frequency (continuous phase) and
  reduced to 12 kHz right away, in single precision; the spectrum image reads only the first 5 s. Used by
  `analyze_recordings.py` (USB/LSB audio, now a complex band-pass at 12 kHz), `decode_recordings.py` (FT8 check,
  CW, RTTY at 12 kHz), `analyze_vhf.py` and `analyze_fm.py` (mixing only). Measured on a 120 s recording:
  837 MB → about 210 MB peak, of which ~100 MB are the Python libraries themselves.
- A recording that cannot be analysed (out of memory or error) is skipped and logged (`analysis_skipped`,
  `decode_skipped`/`decode_failed`) instead of stopping the whole analysis; it is not retried on every scan.
- README: memory note. Self-test section 28 (120 s recording: correct SSB tone, memory bound).

## 1.7.45 – 2026-10-30

- The ⚠ notice counter (and the pass tile) jumped too far: the target card ended up under the sticky header
  and tabs. Jumps now stop just below them.

## 1.7.44 – 2026-10-30

- **System → PSK Reporter – last report:** below the Raspberry Pi card, the newest 15 spots of the last report
  (callsign, frequency, band, mode, SNR, locator, time heard in UTC, antenna), when it was sent, how many spots
  and packets, receiver/locator/software; notes if reporting is off, callsign/locator are missing or the internet
  is down. The last report is kept in `data/pskreporter_state.json`.

## 1.7.43 – 2026-10-30

- **Continuous watch (Live without a browser).** New tick box "Continuous watch" with optional end time in Live:
  reception keeps running with the decoders only when no browser is listening (before: Live ended 90 s after
  the last listener) – e.g. FT8 on 14.074 all night to PSK Reporter, or APRS on 144.800. Stored on the Pi
  (`data/live_state.json`): restarted automatically after a web server restart, ended at the end time or with
  Stop. **Satellite passes** no longer get skipped: the scheduler asks for the stick (`data/live_yield.json`),
  the watch pauses, the pass is recorded, then the watch continues on the same frequency. Scans pause while the
  watch runs. Header shows "Continuous watch 14.074 USB · until 07:00" (or "paused (ISS)"); a notice is shown
  while it runs.
- README: new Live screenshot (10 m FT8 via the stick with live decodes).
- Self-test section 27.

## 1.7.42 – 2026-10-30

- **Live no longer stutters after starting.** The automatic gain (stick) went up one step per second – and every
  change restarts `rtl_sdr`, an audible gap; with overload it stepped down and crept up again, which could take up
  to two minutes. Now it jumps in one step to where the peaks reach about 40 % of the range, changes at most every
  10 s, and starts at the gain it last settled on for that 10 MHz range (stored on the Pi). Also: the automatic
  decoder choice read the band plan for every 20 ms audio block (now only when frequency/mode change; band plan
  reading cached), and the browser's playback lead grows after a dropout (up to 0.8 s) and shrinks again.
- **PSK Reporter:** one spot per callsign, band and mode per report (the best SNR, with the locator from any
  cycle) – a CQ caller heard every 30 s in Live is no longer reported repeatedly; the antenna of the receiver
  that actually heard it (stored per heard station, scan and Live; separate receiver records per antenna);
  software reported with version ("HamScanPi 1.7.42").

## 1.7.41 – 2026-10-30

- **Without internet:**
  - **Mail/Push** messages are kept when the network is missing (not when a setting is wrong, e.g. a rejected
    token) and sent later, marked "(late, originally 14:32)"; up to 50 messages, at most 3 days old.
  - **PSK Reporter:** after a network error the next attempt is 5 minutes later (before: every minute, with a
    warning each time); warned once per outage, "resumed" logged when it works again; the spots of the last hour
    are reported afterwards. Also fixed: with an empty station list at the first run, reporting never started.
  - Notice **"No internet since …"** after 15 minutes (checked every minute by TCP to public DNS/HTTPS servers),
    gone by itself when the connection is back; the outage length is logged.
- Self-test section 26.

## 1.7.40 – 2026-10-30

- **RBDS** for the US and Canada: North American programme types (Rock, Top 40, Country, …) instead of the
  European RDS list, and the station call sign from the PI code (e.g. WABC) in Live and the FM station list.
- **More countries:** Austria (no Freenet, no 4 m), Switzerland (no Freenet, 4 m since 2023), United Kingdom
  (RSGB: 4 m 70.0–70.5 MHz, UK 60 m allocations, 70 cm repeater ranges with 1.6/7.6/9 MHz shifts, CB 27/81) and
  Canada (like the US; 70 cm 430–450 MHz, FRS without GMRS repeaters, no MURS; 60 m band + 4 channels). Profiles
  can now also patch single segments. The locator suggests the country (also AT, CH, GB). Sources and notes in
  each profile; national details marked where only derived – corrections welcome.
- **Automatic backup** (System → Backup): daily or weekly at a chosen hour to a USB stick or a mounted network
  share, keeping the last N files (by name, the new file is never pruned); "Back up now"; target on the SD card
  itself refused; failure becomes a notice ("Automatic backup failed"), cleared on the next success. Mount example
  for an SMB share in the card.
- **Notices in English:** every notice also gets an English title, text and advice (shown in the English
  interface, used for mail/push when the interface is English).
- Self-test section 25.

## 1.7.39 – 2026-10-30

- **Live remembers the last frequency on the Pi** – for every browser and device: frequency, demodulator, tuning
  step and "Recently heard" are stored in `data/live_state.json` (on start, tuning, stop and when changed without
  reception; written at most every 10 s and at the latest 10 s after the last change, to spare the SD card).
  Opening Live anywhere shows the last settings. Included in the backup.

## 1.7.38 – 2026-10-30

- Live: the decodes moved into their own card "Decodes" in the right column (on phones below the controls and
  the waterfall), scrolling inside the card. The tuning buttons, decoder choice and record button stay in place –
  before, the growing list sat between the controls and the listen/seek buttons and pushed them down.

## 1.7.37 – 2026-10-30

- **Live decodes to the station list and PSK Reporter.** FT8/FT4 senders (with locator) and APRS senders with
  position from Live are written to the station list (`heard`, marked "Live:"); FT8/FT4 spots go to PSK Reporter
  with the next report (at most every 5 minutes, as before) when reporting is switched on.
- **CW and RTTY in Live** as running text: every 8 s the last section goes through the decoders of the hit
  analysis (CW: strongest tone 300–1200 Hz, cut at a word gap so no character is split; RTTY: tone pair in the
  passband, only the part with signal). Noise-only sections no longer produce "??H??".
- **SSTV in Live:** while the 1100–2400 Hz band is busy, the audio of the last 150 s is decoded every 15 s – the
  picture grows in the list (one entry per picture, updated in place); images in `reports/live_sstv_*.png`,
  deleted after 30 days like the recordings.
- Automatic decoder choice extended: CW and narrow digital segments (RTTY) in USB/LSB, SSTV frequencies.
- **RTTY baud rate from the signal** (also for scan hits): the bit lengths decide between 45.45, 50 and 75 Bd –
  before, the rate with the most printable characters won, which often picked 75 Bd for a 45.45 Bd signal.
- `decode_recordings.py` can be imported (main part in `main()`).
- Self-test section 24: CW and RTTY from a live stream, growing SSTV picture, live stations in `heard`.

## 1.7.36 – 2026-10-30

- **Decoders in Live** (`bin/live_decode.py`): the demodulated audio that the browser hears also goes to
  decoders – *FT8/FT4* (audio collected on the UTC cycle, ft8_lib after every cycle; listen in USB on the dial
  frequency), *APRS/packet* and *POCSAG* (multimon-ng running continuously, APRS mode with the "⟲" mark for
  repeated packets). New row under the Live controls: decoder *automatic* (by the band-plan segment of the
  frequency: FT8/FT4 in USB, APRS and POCSAG in FM) or fixed, and a live list of the decodes (time, type, SNR and
  audio offset for FT8, text). The decoders run in their own threads only while Live is on; the audio to the
  browser never waits for them.
- **Record in Live:** "● Record" saves the audio as WAV under `recordings/live/` (at most 10 min), with a download
  link; deleted automatically after 30 days.
- Self-test section 23: APRS packets decoded from a live audio stream, FT8 cycle cut on the UTC boundary.

## 1.7.35 – 2026-10-30

- **ISS APRS on 437.825 MHz (RS0ISS, Zvezda).** According to the ARISS status page (October 2026) the Columbus
  radio (NA1SS) runs the voice repeater (145.990 up / 437.800 down) and APRS is active on the Zvezda radio
  RS0ISS on 437.825 MHz. New channel `iss_aprs70` with Doppler correction and APRS decoding like 145.825; the
  145.825 channel stays for when NA1SS returns to packet. Whoever had 145.825 selected gets 437.825 added on
  update. VIZARD-meteo (SSTV) shares 437.825 – both are recorded together when they overlap.
- **Digipeated or heard directly?** multimon-ng now runs in APRS mode (`-A`, TNC2 output, falls back on older
  versions): a digipeater marked with "*" really retransmitted the packet. Packets repeated by a satellite
  digipeater (ARISS, RS0ISS, NA1SS, PCSAT, …) end in "⟲ RS0ISS (satellite)"; ground stations heard directly
  have no mark. The pass summary counts the packets repeated by the satellite.
- Self-test section 22.

## 1.7.34 – 2026-10-30

- **Band plan by country / IARU region** (Settings → Station → Country / band plan). New `bin/bandplan.py`
  lays a country profile from `bandplans/<country>.json` over `config/scanner.json` when reading (remove /
  replace / add bands, change legal status) – the file itself stays unchanged, own band overrides are kept.
  All parts that read bands use it (scanner, scan plan, dashboard, segment guard, analysis and decoders).
  Germany (Region 1) is the default and exactly as before.
- **USA (Region 2)**, checked against the ARRL band plan: 160/80/60/40 m with US edges and segments (60 m:
  4 channels + 5351.5–5366.5 kHz segment), CB 40 channels, 6 m 50–54 MHz with repeaters −500 kHz, 2 m 144–148
  MHz (APRS 144.390, simplex 146.40–146.58/147.42–147.57, call 146.520, repeater outputs with −600 / +600 kHz),
  **1.25 m**, 70 cm 420–450 MHz (simplex 446.000, repeaters +5/−5 MHz, satellites 435–438), **33 cm**, 23 cm
  repeaters (−12 MHz) and simplex 1294.5, **FRS/GMRS**, **MURS**, **NOAA Weather Radio**, **ISM 915**, FM
  broadcast 87.9–107.9 MHz, airband as a normal band. Freenet, PMR446, LPD433, ISM 868 and 4 m are not offered.
  The locator suggests the country; Live starts on 146.520 in the US.
- System → Now: with zram the memory warning only appears when memory is really short (under 200 MB available or
  zram over 80 % full); the swap tile is coloured by zram fill level. Swapping idle pages into zram is normal.
- Self-test section 21: Germany unchanged, US bands, APRS/simplex/repeater classification, scan plan.

## 1.7.33 – 2026-10-30

- README screenshot of the scan page: header corrected (status and clocks on the right – the screenshot was
  taken before the header fix of 1.7.31).

## 1.7.32 – 2026-10-30

- **Shortwave scans with the stick.** If the main stick can do HF via direct sampling (e.g. NESDR SMArt v5) and
  the RTL-SDR is selected, the HF bands (160–10 m, up to 28.8 MHz) can be chosen as well. They run through the
  new device `rtlhf`: the stick records at 240 kS/s in direct sampling (60 kHz off-centre), HamScanPi computes
  the same 48 kHz windows as with the PMSDR (also in the PMSDR's I/Q orientation) – so voice, FT8/FT4 (cycle
  start on the UTC boundary), CW/RTTY with keep-recording and SSTV detection work unchanged. Long recordings
  (SSTV up to 120 s) are reduced second by second instead of holding ~300 MB raw data; a stalled stick ends the
  recording with an error after 6 s. The scan box says "VHF/UHF and HF up to 28.8 MHz (direct sampling – HF
  antenna needed)"; schedules can use the HF bands too.
- Translations: "Main stick:", "… days" (uptime), the antenna note under Devices.
- README: shortwave without a PMSDR; new screenshot of the system page; new settings screenshot.
- Self-test section 20: window position, length and cycle timing with a simulated stick, HF bands in the plan.

## 1.7.31 – 2026-10-30

- Header: without open notices the status pill and the clocks jumped to the left next to the logo (CSS rule for
  the notice counter also applied while it was hidden).
- Translations: notification settings ("Collect every … min", "Levels:", "at … o’clock (last 24 h as a file)"),
  "HF/VHF/UHF" in the device box, "Probe satellite" in the satellite list.
- New README screenshots: scan page (pass preview, distance, HF-capable stick) and settings (notices and log
  sending).

## 1.7.30 – 2026-10-30

- **Saving a stick now shows it.** "✓ saved" appears right next to the button of that stick (the common note
  line below the list was often out of view) and the card is briefly outlined green; the scan box (antenna,
  device name, range) is refreshed at the same time instead of only after reloading the page.

## 1.7.29 – 2026-10-30

- **Satellite passes independent of the band chip.** The pass list is always computed for the selected
  satellites; the chip "Satellites" only decides about recording. Without it the list shows "preview only" and
  "preview – not recorded". The box can be collapsed (▾/▸, remembered per browser); the pass tile and 🛰 work
  without the chip.
- **Notices** (counter at the top, System → Notices): every problem with what happened, since when, what to do
  and a command to copy; acknowledge single or all; resolved ones stay visible for 7 days. Checked every minute
  (`bin/health.py`): system restart (boot id), stick plugged in / removed / changed, main stick missing, stick
  without role, SD card and file system errors from the kernel log, read-only file system, storage almost full,
  high write load, zram full, process killed by the kernel, undervoltage, throttling, heat, clock not
  synchronised, service restarted, missing software (rtl_sdr, multimon-ng, ft8_lib, Python packages), outdated
  orbital elements, driver without direct sampling. The pass watchdog and updates also report as notices.
- **Notifications by level, area and event** (Settings → Notifications): levels error/warning/info, areas,
  "always report" for stick changes, restart, SD card, power/heat and updates; collect into one message every
  X minutes (errors always immediately); **send the log** (ERROR/WARN/INFO/DEBUG) daily at a chosen hour or now,
  as a file by mail or Telegram/ntfy.
- **Stick capabilities** (`bin/sdrcaps.py`): range by tuner and model, HF via direct sampling (NESDR SMArt v5,
  RTL-SDR Blog V3) or upconverter (Blog V4, needs the Blog driver); shown in System → Devices and the scan box.
  The direct-sampling syntax of the installed driver is read from the help text (`rtl_sdr -D` without value on
  Debian's 2.0.2, `-D 2` on other builds, `rtl_fm -E direct2`).
- **Live below 24 MHz with the stick:** direct sampling (Q branch) is switched on, gain control hidden with a
  note (tuner bypassed, HF antenna needed), lower limit 100 kHz. Device choice: HF goes to the PMSDR if present,
  otherwise to the stick if it can; otherwise a clear message.
- Self-test section 19.

## 1.7.28 – 2026-10-29

- **Stay on signals to decode more.** Until now data packets only got the short listening window plus at most
  6 s, CW/RTTY a fixed 10 s.
  - **Data packets (APRS, POCSAG):** the scan stays on the channel as long as a new packet arrives within 20 s,
    at most 60 s (continuous `rtl_sdr` stream, packet detection against the noise floor).
  - **HF CW/RTTY:** recording continues in 4 s pieces while the station still transmits (6 dB above noise in
    ±100/±300 Hz), until 6 s of silence, at most 60 s; appended to the hit recording.
  - **HF SSB voice:** at least the normal recording time, then on while someone speaks (overs alternate,
    pauses up to 6 s), at most 90 s.
  - **FT8/FT4:** after a cycle with at least 3 messages one more cycle right after (separate hit) – answers
    come along, more callsigns and QSOs.
  - VHF voice unchanged (until 4 s pause, at most 120 s).
- **Settings → Keep recording:** all limits adjustable (0 = off); stored in `config/scanner.json`.
- Self-test section 18: APRS follow with a simulated packet stream, CW continuation and limit.

## 1.7.27 – 2026-10-29

- **Backup and restore** (System → Backup, `bin/backup.py`). One file `hamscanpi-backup-<date>-<scope>.tar.gz`:
  *settings* (config, device register, satellite statistics), *+ data* (databases: hits, stations, FM
  stations, interference lines, system history – copied with SQLite's backup function, consistent while a scan
  writes) or *+ recordings* (recordings/ and reports/, streamed directly, no temporary copy on the card).
  *Include credentials* (default on) – without it mail password, tokens and access protection are left out.
  Restore: upload in the same card → contents shown (date, version, callsign, scope) → *Restore*; applied by
  the scheduler as soon as no scan or pass runs, current config/ and data/ moved to `restore-previous/<time>/`
  first, recordings added (never deleted), configuration migrated, services restarted, page reloads.
  Archives are checked (manifest, only config/, data/, recordings/, reports/, no `..` or links).
  Command line: `backup.py create|info|restore`. README: *Backup and restore*.
- Update script: new installations no longer get "NESDR SMArt v5" / "HF-360" / "Discone" as default device
  names and antennas (neutral defaults; existing entries stay).
- Self-test section 17: backup in three scopes, without credentials, restore, manipulated archive rejected.

## 1.7.26 – 2026-10-29

Checked on phone (390 px) and tablet (820 px) widths:
- 🛰 in the pass tile moved to the bottom right – on phones it covered the countdown.
- Sky view: a time label at the top edge (e.g. set near north) is placed below its point instead of running
  into the "N".
- English interface: east is "E" (was "O") in the sky view and in the direction values.

## 1.7.25 – 2026-10-29

- **Track panel follows the next pass.** Left open, it stayed on a finished pass. New option *follow the next
  pass*: one minute after set the panel switches to the next planned pass by itself (sky view, map and live
  values). On when opened from the pass tile at the top, off when opened from a row of the pass list (that pass
  stays) – can be switched in the panel.

## 1.7.24 – 2026-10-29

- **Watch a pass live** (🛰 in every row of the pass list and in the pass tile at the top): a panel slides in
  from the right with
  - **Sky view** (polar plot: centre = zenith, edge = horizon, rings at 30°/60°, N/E/S/W): the path across the
    sky with rise, highest point and set times, the satellite as a moving dot, and the **beam of a directional
    antenna** shaded (System → Devices) – so you see when it crosses your Yagi;
  - **Map** (OpenStreetMap in the browser): ground track, the part above your horizon highlighted, your
    location, the satellite live with its **footprint** (where it can be heard right now);
  - live values: countdown to rise/set, elevation, direction (with compass point), distance, **Doppler** on the
    receive frequency with the frequency to set.
  The Pi computes the track once when the panel opens (`/api/sat/track`, ~120 points, a few ms); the browser
  moves the dot every second by itself. Esc or ✕ closes the panel.
- Self-test: track computation (points, highest point matches the plan, plausible altitude, beam included).

## 1.7.23 – 2026-10-29

- **Antenna frequency range as one field** (System → Devices): "valid for (MHz)" takes `137–150`, `137-150`
  or `137,5 - 146`; empty = all frequencies. The two separate number fields rejected a typed range, so nothing
  was saved.
- Saving the main stick no longer asks "Use this stick as the main stick?" every time – only when the role
  actually changes to main stick.

## 1.7.22 – 2026-10-29

- **Shortest distance in the pass tile** at the top of the scan page ("Pass RS-44 · 72° · ↓ 1,050 km"), for the
  running and the next pass.
- **Current distance during a recording** in the scan status line ("elevation RS-44 21° (1,840 km)"), updated
  every 5 s together with the elevation.

## 1.7.21 – 2026-10-29

- README: new section **SD card or SSD** – comparison (wear, speed, power loss, power draw, USB 3 interference
  with the RTL stick), swap/zram (Raspberry Pi OS Trixie already uses zram – check with `swapon --show`), and
  **moving to an SSD** step by step (boot the whole system from the SSD, install, copy `config/`, `data/` and
  optionally `recordings/`/`reports/` from the old card).
- System → Now: with zram the memory warning no longer claims the Pi is swapping to the SD card; it explains
  that zram compresses in RAM and that a full zram makes the kernel end a process.

## 1.7.20 – 2026-10-28

- **SD card wear visible.** *System → Status* shows how much was written to the system drive in the last
  24 hours (with the daily average over up to 7 days) and whether it is an SD card, USB drive or NVMe SSD,
  plus where the swap lives (zram, file, or zram with the file as reserve). Swap on an SD card without zram
  gives a warning. The history records the MB written per minute (`/proc/diskstats`, no extra packages).
- README: new section *Protecting the SD card* – zram via `zram-tools` with the swap file kept as a
  low-priority reserve, boot from USB SSD, endurance cards.
- Self-test: storage info and write counter.

## 1.7.19 – 2026-10-28

- **System → Devices no longer overwrites unsaved input.** The device list reloaded every 15 s and only held
  back while a field had focus – entering direction, beamwidth and frequency range took longer than that and
  values were lost between fields. Now any change locks the list until *Save* (note "Change not saved yet",
  discarded after 10 min), and the list is only redrawn when the data actually changed (no flicker).
- **Tooltips** (mouse-over) on all device fields (role, ppm, gain, antenna, direction, beamwidth, elevation,
  frequency range), the HF receiver fields and the satellite gain / beam settings; also in English.

## 1.7.18 – 2026-10-28

- **Directional antennas.** System → Devices: for the main stick, direction (azimuth), beamwidth (default 70°),
  elevation (tilt) and the frequency range of the antenna can be entered (empty direction = omni). The pass
  list then shows for each pass which part runs through the beam ("in the beam 16:18–16:22, up to 18°",
  "not in the beam", "antenna: wrong band"). With *Prefer passes through the beam* (Settings → satellite
  priorities, on by default) passes with at least 1 min in the beam get up to 15 extra points, the others and
  frequencies outside the antenna range 20 points less; "always first" is not affected.
- **Antenna per hit.** Each scan window and satellite recording stores the antenna that was entered at the
  time; the hit list shows it ("📡 Yagi 4 el. 2 m, 245°"). Hits from before this version have no entry.
- Self-test: no longer produces a "Broken pipe" traceback in the funktest check (it made the GitHub run red
  because the workflow fails on any traceback); new section 16 for directional antennas.

## 1.7.17 – 2026-10-28

- **Level display no longer jumps in and out.** It disappeared whenever no fresh value was available (between
  receive windows and bands, during evaluation, outside scans), which made the scan box jump. Now it always
  stays in place: without a measurement an empty, dimmed bar ("Level – no scan running"), older values
  (up to 3 min, e.g. between bands) are shown dimmed instead of vanishing; the trend line keeps its space.

## 1.7.16 – 2026-10-28

- **Signal level display** (dB above noise – no S-meter, the RTL stick is not calibrated in dBm): bar 0–40 dB
  with scale, value, peak mark (highest value of the last 10 s) and trend line.
  - Scan box during a **satellite pass**: channel level every second with 3 minutes of history; Meteor shows
    one bar each for 137.100 and 137.900 MHz.
  - Scan box during a **band scan**: strongest signal of each receive window with its frequency, history of
    the last 60 windows.
  - **Live**: full display with own demodulation (history restarts on retuning); the simple player keeps
    the plain bar.
  The pass writes `data/meter.json` every second and removes it at the end; the scanner writes it per window.
- **Shortest distance per pass** in the satellite list (elevation column: slant range at the highest point),
  e.g. Meteor at 52° ≈ 1,000 km, at 10° ≈ 2,400 km.
- **Heard stations:** the band filter only offers bands that can contain callsigns (HF, 6 m, 2 m, 70 cm,
  satellites) – broadcast, PMR446, ISM etc. had always shown an empty list with "no stations heard yet".
  An empty result due to a filter now says so.
- Self-test: level file written and removed after the pass.

## 1.7.15 – 2026-10-28

- **Antennas configurable in the interface** (System → Devices). The antenna of the main RTL stick (its
  device entry) now applies everywhere – scan display and satellite passes; a new card *HF receiver* sets name
  and antenna of the PMSDR (stored in `config/scanner.json`). Without an own name the RTL receiver is shown
  with the name of the main stick (e.g. "Nooelec NESDR SMArt v5") instead of "RTL-SDR". A note explains that
  the antenna is only a label – with an antenna switch, update it when switching.
- **System history records the largest process per minute** (sampled every ~10 s, HamScanPi scripts by
  script name, others by program name). Tapping a point shows e.g. "largest process scanner.py 620 MB" –
  to find the cause of swap peaks like the one on 27 Oct (swap full at 905 MB for a few minutes). Existing
  history databases are extended automatically.
- New README screenshot of the scan page.
- Self-test: history row with largest process.

## 1.7.14 – 2026-10-28

- **Meteor/LRPT rated in steps.** First real reception on 27 Oct (N2-4, 60°, discone): a clearly visible
  120 kHz block on 137.900 MHz at 2–4 dB with fading – but the list said "no LRPT" and "no signal", because
  "heard" required 30 s above 6 dB. Now the power curve is smoothed over 10 s and rated: **weak** (≥ 60 s above
  1.5 dB), **good** (above 4 dB), **strong** (above 8 dB). Noise alone stays within tenths of a dB. Probe
  satellites no longer get the red "no signal" line; the list shows e.g. "LRPT weak reception on 137.900 MHz
  (5 min above 1.5 dB)", also in English.
- **Hits: spectrum only on request.** The spectrum is hidden behind "Show spectrum" and only loaded then
  (less rendering on the Pi); listening and tuning work without it.
- **Practice mode** (Hits, checkbox): mode badge, decodes, band plan notes, segment and spectrum stay hidden
  until "Reveal" – to learn signals by ear first.
- **Info buttons (ⓘ)** with short explanations next to demodulator, DNR, tuning, audio download, spectrum and
  the hit actions; tap to open, tap elsewhere or Esc to close.
- Self-test: LRPT rating (noise, weak with fading, strong).

## 1.7.13 – 2026-10-27

- **FT8 "Error [n] while unpacking!"** (output of ft8_lib for a frame received correctly but of a type it
  cannot unpack) is shown as "received but not readable" with the reason from ft8_lib's error code – type 5:
  DXpedition (Fox/Hound) or contest formats; 1–4: callsign, suffix or locator only sent as a hash.
- **Bias-T for satellite recordings and Live.** `rtlsdr.bias_t` (power for an LNA at the antenna) was only
  applied by the scanner; satellite passes and Live started `rtl_sdr`/`rtl_fm` without `-T`, which would leave
  an LNA unpowered (and attenuating).
- **Antenna and gain per pass.** The pass list and the pass log show the antenna (System → Devices, otherwise
  `antennas.rtlsdr`) and the gain used for each recording. HamScanPi cannot see the position of an antenna
  switch – the entry makes it easier to match recordings to antennas afterwards.
- **`bin/funktest.py`**: next FM satellite and Meteor passes (24 h, from 20°) with a per-minute table of
  direction, elevation and the frequency to set on a handheld (Doppler rounded to 5 kHz).
  `python3 bin/funktest.py` / `python3 bin/funktest.py <no>`.
- Self-test: funktest.py.

## 1.7.12 – 2026-10-26

- **Interface language stored on the Pi.** It used to live only in the browser (`localStorage`) and was lost
  whenever the browser deleted site data, on another address (IP vs. name) or another device – the dashboard
  then fell back to the browser language. Now it is saved in `config/web_settings.json` (`ui_lang`), delivered
  with the page and valid for every browser; a previous browser choice is taken over automatically.
- **Web server memory when listening to hits.** SSB/CW demodulation ran an FFT over the whole I/Q recording at
  full sample rate in double precision, after mixing with a full-length int64 time axis – a few 100 MB peak for
  longer HF recordings, which glibc kept in the process (web server at ~300 MB, Pi swapping ~400 MB). Now mixing
  runs in blocks in complex64, SSB/CW is reduced to 12 kHz before filtering (measured: 35 MB peak for 60 s
  instead of ~350 MB), freed memory is returned to the system after each demodulation and spectrum image,
  and the cache of played hits is limited to 40 MB.
- "SNR up to": for very short recordings the hold time is at most a quarter of the recording, so "max" can no
  longer be below the 90 % value (10 s hold for normal passes unchanged).
- GitHub self-test: installs `soundfile` (needed by the FT8 test – the cause of the red v1.7.11 run), own
  Python 3.12 via `actions/setup-python@v6`, `actions/checkout@v5`; the FT8 test now prints its error.

## 1.7.11 – 2026-10-26

- **A hanging stick no longer blocks the night.** In the night to 26 Oct the RTL stick stopped delivering
  data at the start of an ISS pass; `rtl_sdr` stayed alive, `sat_pass.py` waited on the pipe for seven hours
  and every following pass (including a Meteor at 86°) was skipped. Now:
  - the satellite recording reads with a time limit: no data for 5 s → `rtl_sdr` is stopped, the stick is
    re-registered on USB (same reset the scanner already used) and restarted; the recording continues on the
    correct time axis (Doppler) with a short gap – up to 4 times per pass, logged as `pass_stick_restart`;
  - the recording ends by the clock at the planned end even if blocks were lost;
  - scheduler watchdog: a pass process still running 10 min after its planned end is terminated
    (SIGTERM to the process group, SIGKILL after 15 s; the detached evaluation is not affected).
- **Separate gain for satellites** (Settings → Satellite priorities). "As main stick" keeps the previous
  behaviour; e.g. 40.2 dB for satellites while scans stay at 20 dB. The pass log shows the gain used.
- **"SNR up to" only counts levels held for at least 10 s.** A 2-second ground burst no longer shows as
  "SNR up to 34 dB"; the short peak is kept as `peak_db`.
- **FT8 detection without false alarms on carriers and noise.** Requires at least 5 tones, a 10–90 % tone
  span of 25–75 Hz, no single tone above 60 % of the time and tones that persist across adjacent frames
  (FT8 symbols last 0.16 s; noise peaks jump randomly). A carrier wobbling between two neighbouring bins
  (span 6 Hz) used to be reported as "FT8 98 %". The percentage now depends on level and tone variety
  (strong ~93 %, near the threshold ~75 %).
- Update window: margin before a planned pass reduced from 15 to 3 minutes (the update takes ~1 minute).
- Clicking the HamScanPi logo opens the *Scan* tab.
- Self-test section 15: stalled stick with restart, 10-s hold for "SNR up to", FT8 vs. carrier vs. noise.

## 1.7.10 – 2026-10-25

- **Updates no longer wait out the end of a pass.** If a satellite recording has at most 3 minutes left, or has
  low priority ("when the stick is free"), `hamscanpi-update.sh` ends it cleanly – the same way as *Cancel* in
  the dashboard: the recording stops in order and everything recorded so far is still evaluated (result
  "cancelled"). The update then waits only for the evaluation, which is never interrupted.
- Upcoming low-priority recordings no longer hold an update back; only full-priority passes starting within
  15 minutes do.
- While waiting, the update shows which channels are recording and how many minutes are left.
- Self-test section 14: simulated running recordings (last minutes, long remainder, low priority).

## 1.7.9 – 2026-10-25

- **Probe satellites (Meteor-M LRPT) measured properly.** Probe passes now record at 2.048 MS/s tuned to
  137.500 MHz, so **both LRPT frequencies (137.100 and 137.900 MHz)** are in view – Meteor-M switches between
  them. Each second the power in the signal core (±40 kHz) is measured on both against the free band in between.
  - The pass list shows the level per frequency and "LRPT received on …" (≥ 30 s above 6 dB) or "no LRPT".
  - New waterfall for probes: **±150 kHz per frequency**, both side by side, with dashed marks at the expected
    LRPT width (±60 kHz) and a **power-over-time curve** next to it. The ±9 kHz channel marks of FM channels no
    longer appear on probe waterfalls (they looked like signal lines).
- **Updates wait for a free window.** `hamscanpi-update.sh` no longer restarts the services in the middle of a
  satellite pass: it waits until no recording or evaluation is running and none starts within 15 minutes
  (new `bin/update_window.py`). Skip the wait with `HSP_SOFORT=1 bash hamscanpi-update.sh`.
- **Less memory for long FM passes.** The demodulated audio is written to the SD card during the recording
  instead of being kept in RAM (~110 MB per FM channel for 20 minutes), and APRS evaluation resamples in
  blocks instead of the whole pass at once (~200 MB less). Leftover `.sat_*.aud` files are cleaned up after 48 h.
- Self-test: new sections 13 (probe satellite on 137.900 with simulated LRPT) and 14 (update window).

## 1.7.8 – 2026-10-25

- **SDR sticks are recognised and told apart** (new panel *System → Devices*). HamScanPi reads manufacturer,
  product and serial number of every connected stick from `/sys` – without opening it, so also during a scan –
  and keeps a register in `data/sticks.json` (survives updates).
  - Each stick has a **role**: main stick (VHF/UHF, satellites, live), spare, or ignore; plus its own
    **ppm correction**, **gain** and an antenna note. Empty ppm/gain = values from the band plan.
  - Only the **main stick** is used, and it is opened by its **serial number** (`rtl_sdr -d <serial>`), so the
    USB port and order no longer matter. Before, every program opened "device 0".
  - The first RTL stick of an installation becomes the main stick automatically (existing setups: the NESDR).
  - **A newly connected stick is never used on its own.** It is logged, announced by mail/push (Telegram), and
    the System tab shows "!" until you choose its role. If the main stick is unplugged, HamScanPi does not fall
    back to another stick.
  - The scheduler reads each stick's tuner type once while idle (`rtl_test` under the scan lock, so a scan or
    pass always has priority).
  - Sticks with the same serial number (factory `00000001` on many cheap sticks) are flagged; with only that
    stick connected, **"Write serial number"** gives it an own one via `rtl_eeprom` (after confirmation; role and
    settings move along; effective after re-plugging).
  - RTL-SDR Blog V4 (R828D) gets a hint about the driver from rtl-sdr.com.
  - Serial numbers that `rtl_sdr -d` would read as a device number (e.g. `00000001` = octal 1) are not used as
    serial; such a stick is opened by USB order and flagged, like duplicates.
  - Other SDRs (Airspy, HackRF, SDRplay, FUNcube) are shown as "detected, not supported" instead of staying invisible.
- USB reset after a hanging stick now resets exactly the main stick.
- Mobile: notice badges on the tabs no longer widen the tab bar.
- Self-test: new section 12 (sticks, with a simulated USB tree).

## 1.7.7 – 2026-10-25

- **New tab "System"** (between Log and Settings; on phones a small chart icon). The former
  *Settings → System* panel (now "Status") and "Clean-up" moved there.
  - **Now** (refreshed every 5 s while the tab is open): CPU total and per core, clock, temperature,
    load, memory bar (programs / cache / free) and swap, with warnings for low memory, swap ≥ 100 MB and heat.
  - **HamScanPi**: what is running right now (idle / scan / live / pass), whether NESDR and PMSDR are
    connected, and HamScanPi's own processes (web interface, scheduler, scan, pass, rtl_sdr, …) with RAM
    and CPU, plus the rest of the system.
  - **Raspberry Pi**: model, OS, kernel, Python, hostname, IP, Wi-Fi level, uptime.
  - **History** (1 h / 6 h / 24 h / 7 days): CPU (average and peak), available memory and swap,
    temperature; a colour band marks scans, passes and live reception, a red mark throttling. Tap or
    hover to read the values at a point in time – e.g. to see whether the Pi was swapping during a pass.
- New `bin/sysmon.py`: reads only `/proc` and `/sys` (no extra packages, no processes started for the
  5-s view). The scheduler writes one data point per minute to its own `data/sysmon.db` (kept 7 days),
  so it never competes with a scan for the lock on `scanner.db`. Whether a scan is running is read from
  `/proc/locks` without touching the scan lock.
- Self-test: new section 11 (system values, process assignment, activity, history).

## 1.7.6 – 2026-10-25

- README: map screenshot with SNR colours.
- `devtools/build_update.sh` and `devtools/update_head.sh`: build the self-extracting update file
  `hamscanpi-update.sh` from the repository (until now this tool only existed outside the repo).

## 1.7.5 – 2026-10-24

- **Test satellites Meteor-M N2-3 and N2-4** (137.9 MHz, transmit continuously with a ~120 kHz wide LRPT
  signal that simple antennas receive): recorded like other passes, without decoding; their level is
  measured against a free part of the same receive window ("SNR up to … dB"), plus waterfall. If they
  show up, the satellite recording works from antenna to evaluation; if not, the chain itself is the
  problem. Added once to an existing individual satellite selection.
- **Memory:** spectrum and playback on hit cards read recordings as float32 and only as much as
  needed (spectrum 20 s, playback 3 min). Before, a long recording (QSO up to 120 s) was loaded
  completely in float64; the web server grew to ~700 MB, the Pi (906 MB) started swapping hard, and
  satellite passes and scans were delayed or missed.
- Hardware detection is cached for 10 s – every dashboard status request used to start several
  `systemctl is-active` processes (seen at 20–45 % CPU each on the Pi).
- Live: ◀/▶ use the selected step also with "FM wide". The 100-kHz step is now only preset when
  switching to FM wide (before it was forced, so 89.000 + 5 kHz gave 89.100).

## 1.7.4 – 2026-10-24

- Station map shows reception values: point colour by SNR (blue weak … red strong, with legend), label
  "callsign SNR" next to each point (switchable), SNR in the popup.
- README: map screenshot (FT8 evening on 80–20 m).

## 1.7.3 – 2026-10-24

- Live seek (PMSDR) in a full band (contest): the noise floor is now taken from the speech pauses and
  the quietest spots of the window. Before, the floor sat on the stations themselves, nothing reached
  the threshold, and the seek ran through the whole band and wrapped to the band start (3.500 MHz).
- Seek starts right behind the current station, computed in voice position (LSB below, USB above the
  carrier) – the next station close by is no longer skipped.
- While the window moves, the tuned frequency no longer jumps around.
- Station map larger (70 % of the window height) and resizable at its lower edge; the height is remembered.

## 1.7.2 – 2026-10-24

- Live: tuning is heard almost immediately. The audio could lag several seconds behind (the server
  buffered up to 20 s, the browser had no upper limit, and the two clocks drift apart); now at most
  ~1 s on the server and 0.6 s in the browser – excess is dropped. Retune requests go out after 80 ms
  instead of 250 ms.
- Live: button "■ Stop seek" while seeking – stays on the current station (PMSDR: without restart).

## 1.7.1 – 2026-10-24

- Fix: live shortwave stuttered on every tuning step. The dashboard sends the gain setting with every
  retune; that counted as a change and reopened the PMSDR each time (1–2 s gap, noise burst). Gain is
  ignored for the PMSDR and when unchanged – tuning within the window is now instant as intended.
- Live picks the receiver by frequency: below 30 MHz the PMSDR, from 24 MHz the stick (if connected),
  otherwise the one selected under Scan. A seek started at 7 MHz could run on the stick, which cannot go
  below 24 MHz, and jumped to 24 MHz on its own; outside the stick's range there is now a clear message.
- Live (PMSDR): when tuning leaves the window, the new window lies ahead in tuning direction, so the next
  signals are already visible.
- Live (PMSDR): the status shows when the Pi cannot keep up ("computer busy …") or when the sound card
  lost data ("… data lost").
- **Hit cards: tuning line on the spectrum** like in the live waterfall – yellow line with frequency and
  shaded field (what you hear), moves with the tuning buttons; tap on a signal to tune there (SSB: the
  middle of the voice), mouse wheel for fine tuning (10 Hz, with Shift 100 Hz).

## 1.7.0 – 2026-10-24

- **Live on shortwave (PMSDR) much faster:** tuning within the 48-kHz window only changes the offset
  in software – instant, without reopening the sound card (before: several seconds per click).
- **Seek with the PMSDR:** searches the next occupied channel in the window (SSB voice 2.4 kHz, AM, FM),
  puts the carrier from the edge of the voice (LSB/USB), holds while there is speech, moves the window
  at its edge and wraps at the band edge.
- **Waterfall orientation:** yellow line with frequency on the tuned frequency, shaded field = what you
  hear (USB right of the line, LSB left, AM/FM both sides); frequency under the mouse pointer; tap on a
  signal to tune so that it lies in the field (SSB: tap the middle of the voice); mouse wheel for fine
  tuning (SSB 50 Hz, with Shift 1 kHz).
- SSB: ◀/▶ switch to 1-kHz steps, hint "voice below 10 MHz mostly LSB, above USB".

## 1.6.4 – 2026-10-24

- Shortwave voice watch: candidates without speech pauses are rejected (level varies by less than
  9.5 dB during the dwell, `voice_min_dyn_db`). On quiet bands (15 m at night) noise near the edges of
  the receive window was taken for SSB voice; measured on real recordings: speech 11–33 dB, these false
  hits 1–8 dB.

## 1.6.3 – 2026-10-24

- Scan history: an aborted run without an end time no longer gets the hits of later runs counted
  (it now ends where the next run starts).
- English UI: FT8 summary ("18 msgs, 32 stations, 2× CQ") and carrier correction translated.
- **FT8/FT4 SNR fixed:** the decoder (ft8_lib) only prints a sync score in its SNR column, which
  showed up as +9 … +18 dB for every station – in the hit list, the station list and in the reports
  to PSK Reporter. The SNR is now measured from the recording like WSJT-X does (signal over noise in
  2500 Hz, typically −24 … +10 dB; checked against synthetic FT8 signals of known strength to ±1 dB).

## 1.6.2 – 2026-10-24

- Fix: PMSDR "sound card 'Aureon' not found" on systems with a German locale – `arecord -l` prints
  "Karte 3: …" instead of "card 3: …". arecord is now always called with `LC_ALL=C`, German output is
  recognised as well, and the sound card is also found by its USB ID.
- Clearer message when the sound card is on USB but not registered as a sound card.

## 1.6.1 – 2026-10-24

- Waterfall opens in a window inside the dashboard (title, "↗ original", close with ✕, click
  outside or Esc; Ctrl-click still opens a new tab).
- Waterfall with more contrast (16 dB range), weak lines show more clearly.

## 1.6.0 – 2026-10-24

- **Learned interference lines:** a frequency where a carrier without content (carrier only / no
  audio, no decode, not FM broadcast/APRS/FT8/…) shows up in at least 5 runs over at least 2 hours
  is learned as interference (±3 kHz). Hits there are marked "⚡ interference" and hidden in the hit
  list (checkbox "Interference lines" shows them); they create no station entries or watchlist alerts.
  Local interference detected by the satellite waterfall is added too. New list in the *Stations*
  tab with "not interference" to exclude a frequency permanently.
- **Weather satellites:** NOAA-15/18/19 were decommissioned in 2025; the band plan segment is now
  "Meteor-M LRPT 137.100 / 137.900" (also migrated in existing configs). Image decoding via SatDump
  is still to come.

## 1.5.1 – 2026-10-24

- Hit card shows only the SNR (level and noise were relative values without a fixed reference and
  only confused); spectrum axis labelled "SNR (dB)" – 0 dB is the noise floor.

## 1.5.0 – 2026-10-24

- **Waterfall per satellite pass** (Doppler-corrected, whole recording, beacon and transponder/channel
  marked): link "📊 waterfall" under the result in the pass list. A satellite signal stands as a
  straight line, a transmitter on the ground moves against the Doppler as a curve.
- **Automatic assessment** of the strongest line: "satellite heard (beacon) – line fixed at …" or
  "local interference at 145.9xx MHz (moves against the Doppler)"; needs ≥ 15 s of signal and
  ≥ 1.5 kHz of Doppler change.
- Waterfall images are deleted after 14 days.
- Hit card: "Level · noise · SNR" now consistent. The noise shown came from the scan snapshot, which
  is measured differently from the channel watch, so level minus noise gave odd values (e.g. 81 dB);
  now noise = level − SNR, and the SNR is shown explicitly.
- **SNR everywhere:** heard stations also for APRS/CW/RTTY (SNR of the hit; FT8 per message),
  FM station list (last SNR, best in brackets), watchlist alerts (mail/push/log: "· SNR 21 dB"),
  pass list ("SNR up to … dB"), live status and seek ("SNR 25 dB"), scan mail, FT8 table header.
- Simulator: NORAD 0 = transmitter on the ground (no Doppler) for tests.

## 1.4.8 – 2026-10-24

- Fix (continued): passes recorded after a plan recalculation in the middle of the pass were stored
  under a key from the recalculation time (e.g. AO-7: 13:49 instead of AOS 13:42) and still showed
  "not recorded". The scheduler now keeps passes in progress with their real AOS, and the pass list
  accepts results of the same satellite from anywhere within the pass window.

## 1.4.7 – 2026-10-24

- Fix: the pass list showed "not recorded" for passes that were recorded. Results are stored under
  the pass key (NORAD + minute of AOS); fresh orbital elements shift the AOS by a few seconds, and
  across a minute boundary the key changed, so the result was no longer found. Results are now
  matched to the same satellite within ±3 minutes.

- Signal check of linear satellites now includes their beacon (AO-73 BPSK 145.935, RS-44 CW 435.605,
  AO-7 145.9775, TO-108 145.910, MO-122 435.800; FO-29 is too far from the transponder). The beacon
  sits outside the transponder band and was not measured – AO-73 in daylight sends only its beacon,
  so "no signal" said nothing. Beacons are not counted as transponder activity.

## 1.4.6 – 2026-10-24

- Fix: a satellite pass could be lost without a trace ("not recorded"): the recording was started
  with `flock -n`, which fails if the lock is held for a moment (status check of the dashboard,
  previous pass just releasing the stick). Now it waits up to 30 s, a start that ends at once is
  retried while the pass window is open, and a pass that never got the stick is marked "skipped"
  with the reason (previous pass still recording, scan running, stick busy).
- README: new screenshots of the settings page (Telegram push, watchlist) and of satellite
  priorities with the system status.
- Hints: watchlist mentions push as well as mail; Telegram hint explains that the own bot does not
  answer and points to "Find chat ID".

## 1.4.5 – 2026-10-24

- No scan is started any more that would still be running when a satellite pass begins – now also
  for the image satellites (priority ≤ 2, recorded only when the stick is free), which were almost
  never recorded with short scan intervals. The expected scan duration is the median of the last
  runs. If no scan has run for a long time (30 min or 3 intervals), the scan goes first.
- Scan page: "Next scan" shows "after pass X (hh:mm)" while a scan is held back for a pass.
- Telegram: button "Find chat ID" next to the chat ID field – asks Telegram with the bot token for
  the chats that wrote to the bot and fills in the ID (no @userinfobot needed).

## 1.4.4 – 2026-10-24

- Signal check also for linear satellites (AO-7, AO-73, RS-44, FO-29, CAS-6, MO-122 …): strongest
  spectral line in the transponder (beacon, SSB station) above the noise, per second. Until now
  these passes showed "recorded · 0 hits" without any level, so there was no way to tell whether
  the satellite was heard at all.

## 1.4.3 – 2026-10-24

- README: screenshot of live TMC traffic messages.
- TMC: quantities, lengths and speed limits are formatted with the tables of the ECL ("delays up to
  20 minutes", "12 km", "30 km/h"); a quantity belongs to the event it follows (main or extra event);
  unfilled placeholders like "(from Q lanes)" and editorial notes in braces are removed; extra events
  repeating the main event are dropped; singular/plural in English.
- Live seek with "FM wide" stays within the FM band 87.5–108 MHz and wraps around there.
- Satellite pass list: "show past" shows the 10 most recent past passes instead of the oldest ones;
  result texts translated.

## 1.4.2 – 2026-10-24

- Fix: live seek no longer runs on after finding a station. A gain step of the automatic gain
  restarted the whole reception, and the seek then continued from the station it had just found;
  now only `rtl_sdr` is restarted with the new gain, reception, seek hold and RDS continue.
- FM station list keeps the last complete radio text instead of overwriting it with fragments.
- README: screenshot of the *Stations* tab.
- A scan stopped by the user (or for a satellite pass) is no longer reported as an error: status
  "Scan cancelled" instead of "Scan error", grey in the scan history, no error badge on the log tab,
  no "failed" mail, not counted as an error in the 24-h tile.

## 1.4.1 – 2026-10-24

- **Own automatic gain** instead of the stick's AGC, which overloads with strong local FM stations
  (seen: 53 % of the samples clipped next to a transmitter site). Live: fixed gain steps, two steps
  down on clipping, one step up when the signal is very weak; RDS is kept while it adjusts. FM scan:
  per receive window, re-recorded at once with less gain when clipping, remembered for the next scan
  (`data/fm_gain.json`).
- English UI on FM hit cards: the RDS block and the header summary are now built from the decoded
  data (programme type, radio text, AF, identification, reception, TMC) instead of German text.
- Live: "Recently heard" only after 5 s on the same frequency (no entries for every step);
  ◀/▶ use 100-kHz steps with "FM wide".

## 1.4.0 – 2026-10-24

- **TMC traffic messages** from RDS (group 8A, single- and multi-group messages with quantity,
  length, speed, extra events, supplementary info, duration, diversion): plain text with road,
  direction, "between junction X and Y" and event, using the German *Location Code List* LCL 22.0 and
  the *Event Code List* ECL 4.01 of BASt (CC BY 4.0, converted to `share/tmc/`). Encrypted TMC is
  recognised. Shown live under the RDS box (German/English), on FM hit cards, and usable in the
  watchlist ("traffic message for A9" – live and from scans, with mail/push).
- README: new scan page screenshot; screenshots of the settings page and of satellite priorities with
  the system status.
- English UI: reason for interrupted scans translated.
- RDS: an incompletely received station name is shown with gaps („__ST FM“) instead of nothing;
  the one-line summary only contains complete radio text.
- Self test on GitHub: the shared-recording step no longer depends on the time of day (the pair of
  satellites recorded together changes with the orbits; the test failed with HC1PX + QMR-KWT-2).

## 1.3.2 – 2026-10-24

- **FM broadcast scan rebuilt:** stations are found by their power per 100-kHz channel instead of
  the peak search (whose confirmation rejected most FM stations), recorded exactly on the channel
  centre and with automatic gain – so RDS can be decoded for every station. Settings:
  `fm_record_seconds` (6), `fm_threshold_db` (10), `fm_auto_gain` (true).
- Narrower receive windows for the FM band, so every station fits completely into a window.

## 1.3.1 – 2026-10-24

- Live listening: gain defaults to "automatic" (much better FM/RDS reception than the scan gain);
  the choice is remembered per browser.
- Volume slider (0–150 %), remembered per browser.
- "Recently heard" also keeps stations found by seek, with their RDS name.
- RDS: radio text is shown even when only partly received; the end-of-text marker is recognised;
  RT+ artist/title only when the referenced part of the text is complete.
- English UI: RDS reception line, music/speech and signal check translated.
- README: live screenshot with a real RDS station.

## 1.3.0 – 2026-10-24

- **RDS for FM broadcast** (own decoder, no extra program): station name (PS), PI, programme type
  (PTY/PTYN), traffic (TP/TA), music/speech, radio text, RT+ (artist/title), station clock (CT),
  alternative frequencies (AF), ECC and data services (RT+, TMC, …).
- Live listening ("FM wide"): RDS box below the S-meter after 1–3 s; "Recently heard" shows the
  station name.
- Scans of the band "Broadcast": RDS of every station on the hit card (📻 badge with the name) and a
  new list *FM stations (RDS)* in the *Stations* tab.
- Fix: "Recently heard" restarted entries with the wrong demodulator; the demodulator selection
  follows the running reception.
- Stations and watchlist are analysed after the scan has finished (APRS/RDS/FT8 are decoded at the end).
- The status no longer shows "Decoding FT8" (or RDS) when the scan has nothing to decode for it.

## 1.2.2 – 2026-10-24

- Screenshots in the README.
- Satellite analysis needs far less memory: a 20-minute pass now ~170 MB instead of ~450 MB (the
  tone analysis writes into the audio buffer, the search for images without header works in blocks).
  `sat_recover.py` was killed by the system on 19–20-minute passes on a Pi with 1 GB.
- Signal check per pass: highest channel level above noise and seconds above 6 dB – in the log,
  in `sat_recover.py` and in the pass list ("no signal" when the satellite was not heard at all).
- Live listening while a scan or satellite pass is running: the dashboard offers to stop it first.
- APRS from multimon-ng (incl. third-party packets such as repeater beacons) now appears under
  *Stations*, with position; older hits are analysed once more (without triggering the watchlist).
- English UI: remaining German status texts translated (scan progress, live reception, APRS card,
  log entries of live listening).
- Phone: hit tiles in two columns, log time no longer wraps, older log entries show the date below
  the time; "Recently heard" follows the demodulator after retuning.

## 1.2.1 – 2026-10-24

- Satellite recordings can be stopped from the dashboard (button "Stop recording"): the stick is
  released at once, what has been recorded so far is still analysed; the pass list shows "aborted".

## 1.2.0 – 2026-10-24

- **Push to your phone** via ntfy or Telegram, in addition to or instead of mail – for errors, scans
  and watchlist alerts; SSTV images are attached.
- **Band schedules:** other bands at certain times of day and weekdays (e.g. 80/40 m at night),
  incl. satellites; the active schedule is shown on the scan page. Times in the Pi's local time.
- **Map** of heard stations with a locator (OpenStreetMap, loaded on demand).
- **Activity overview:** hits per tuning by band and hour (UTC) and by weekday and hour.
- **PSK Reporter:** heard FT8/FT4 stations are reported every 5 minutes (opt-in, IPFIX over UDP).
- **Waterfall** in live listening (RTL-SDR ±100 kHz, PMSDR whole window); tap to tune.
- FT8 spots keep their exact frequency (dial + audio offset).
- **Watchlist:** get notified when the scanner hears a frequency (±tolerance), a callsign (wildcards
  like `DL*`), a station farther than N km, or an event (SSTV from the ISS, any SSTV image, APRS via
  the ISS, any satellite). Shown in the log, as 🔔 on the hit card and by mail (quiet time per rule).
- **Whole QSOs:** on FM/repeater/AM/digital-voice channels the scanner stays on a transmission until
  it ends (4 s of silence, at most 120 s, `qso_hang_seconds` / `qso_max_seconds`) and records it
  without gaps.
- **Heard stations:** new tab with all transmitting callsigns from FT8/FT4, APRS, CW and RTTY –
  locator, distance and bearing, bands, modes, last heard; links to QRZ.com.
- **ADIF export** of the heard stations as an SWL log; own callsign under *Settings → Station*.
- Mobile: the settings tab is a ⚙ icon so six tabs fit.

## 1.0.0 – 2026-10-24

First public release.

**Scanning**
- Unattended band scanning with a PMSDR (shortwave) or an RTL-SDR stick (VHF/UHF); the selected
  receiver stands for the connected antenna.
- RTL-SDR receive windows cover every channel of the selected segments; no channel sits on the
  DC spike in the window centre.
- Channel watch for FM/repeaters/PMR/APRS/pager, snapshot peak search with confirmation, SSB voice
  watch on shortwave, FT8/FT4 and shortwave SSTV with image decoding.
- Adjustable scan raster, scan interval from 2 min with a duration estimate, restricted bands
  (e.g. airband) switched off by default.

**Satellites**
- Pass prediction from CelesTrak/AMSAT orbital elements, Doppler correction per channel.
- ISS SSTV (437.550/145.800), ISS repeater, ISS APRS, FM and linear satellites, SSTV CubeSats.
- Scoring for overlapping passes (priority, elevation, waiting time, activity), up to three
  satellites recorded together, `bin/sat_recover.py` for interrupted passes.
- SSTV decoder (Robot 36/72, Martin, Scottie, PD) incl. images without VIS header; analysis of an
  11-minute pass needs about 120 MB.

**Dashboard**
- Scan, hits, live, log and settings; English and German; mobile layout.
- Access protection (password, trusted networks), system status, automatic clean-up,
  disk-space guard, update notice.
- All times in UTC except local-time columns, which are labelled with the time-zone abbreviation.

**Tools**
- `install.sh`, `bin/update.sh`, `devtools/selftest.sh` (also run on GitHub for every change).
