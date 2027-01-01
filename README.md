<img src="web/icon.svg" width="96" alt="Hesperos DX icon" align="right">

# Hesperos DX · Ham Radio Watch

*Formerly HamScanPi.* Hesperos is the evening star – it rises when the night and the passes begin, and keeps
watch over the sky. DX: listening far and wide, worldwide.

[![selftest](https://github.com/do1gmt/hesperos-dx/actions/workflows/selftest.yml/badge.svg)](https://github.com/do1gmt/hesperos-dx/actions/workflows/selftest.yml)

**An unattended band scanner and satellite recorder for radio amateurs, running on a Raspberry Pi.**

Hesperos DX scans the amateur bands on its own, records what it hears, decodes what it can and shows
everything in a web dashboard you open on your phone or PC. When an amateur satellite passes overhead
it interrupts the scan, follows the Doppler shift and records the pass – including SSTV images from
the ISS and from CubeSats.

It works with an RTL-SDR stick – VHF/UHF and satellites, and shortwave too with sticks that have direct
sampling (e.g. Nooelec NESDR SMArt v5, RTL-SDR Blog V3) – and optionally with a PMSDR receiver (IW3AUT) for
shortwave.

**Quick start** on a fresh Raspberry Pi OS Lite: `sudo apt install -y git`, then
`git clone https://github.com/do1gmt/hesperos-dx.git HesperosDX && cd HesperosDX && ./install.sh`, re-plug the stick and open
`http://hesperosdx.local:8080/` – details under [Installation](#installation).

![Scan page: scan status with device and antenna, decodes from the scan, scan history and schedules](docs/screenshots/scan.png)

> **Status:** works daily on the author's station (Raspberry Pi, RTL-SDR, PMSDR).
> The dashboard speaks **English and German** – switch under *Settings → Access & view → Operation & view* (or search for "language"). Missing
> translations live in `web/i18n.js`; pull requests are welcome.

## What it does

**Band scanning**
- Scans the bands you select (160 m … 23 cm, plus 11 m CB, PMR446, Freenet, broadcast, weather satellites).
  Bands that may not be monitored in many countries are disabled by default – see [Legal](#legal).
  The band plan follows IARU Region 1 and lives in `config/scanner.json`.
- Every hit is stored with its I/Q recording, spectrum and audio. Listen in the browser, retune in
  10 Hz steps (SSB), switch sideband, apply noise reduction, add notes, protect hits from clean-up.
- Decoders: **FT8/FT4** (via [ft8_lib](https://github.com/kgoba/ft8_lib)), **CW**, **RTTY**,
  **APRS** and **POCSAG** (via multimon-ng), **SSTV** on shortwave (14.227–14.235, 21.337/21.340, 28.680 USB, 3.730/3.733 and 7.165/7.171 LSB,
  narrow MP-N modes on 10.132/10.144, 18.117 and 24.927 USB; every frequency of a band is watched, close ones share
  one probe) and on 6 m, 2 m and 70 cm with the RTL-SDR stick (50.300, 144.500, 433.700 – FM or SSB, told apart by the
  signal; the stick records only a narrow 48 kHz window) – including images whose start was missed and stations that
  are off-frequency.
  APRS is searched in every FM hit, not only on the APRS frequency (ISS digipeater, satellites, other countries).
- Live listening with favourites (drop-down, stored on the Pi; the name is suggested as mode, name and frequency,
  e.g. "RTTY DWD Pinneberg 7.646 MHz"), frequency in MHz – whole numbers from 1800 count as kHz (`7165` = 7.165 MHz),
  a unit `kHz`/`MHz` works too, impossible values are refused (since 1.8.197) – waterfall (tap to tune), seek function,
  signal-to-noise display and overload warning;
  live decoders also for **NAVTEX** (518/490/4209.5 kHz), **weather fax** (charts as images, e.g. DWD Pinneberg)
  and **weather RTTY** (450/850 Hz shift), chosen automatically by frequency.
- **Images from Live:** SSTV pictures and weather fax charts decoded in Live are collected in the card *Images
  from Live* (Live tab) – thumbnails (made in RAM, not on the SD card), full size on tap, download, delete, filter
  by SSTV / weather fax / ★. They are deleted after 30 days unless kept with ★ (`data/live_keep.json`, in every
  backup); SSTV pictures can be sent to your website with "↑ To website". Since 1.8.219 *Delete all without ★* clears
  the chosen filter (all, SSTV or weather fax) with one question instead of one image at a time. Since 1.8.224 an image
  received while the stick's input was overloaded (in at least 10 % of its seconds more than 0.2 % of the values at the
  limit) is marked *overloaded*, with the peak share on hover; the decode line says the same ("· übersteuert (bis
  35,3 %)") – that explains stripes and colour noise in such pictures.
- **Shortwave broadcasting with the [EiBi](http://www.eibispace.de/) schedule:** in Live the station on the tuned
  frequency and a list of everything on air now (tap to listen); as chip *EiBi* in the scan a check of every
  scheduled broadcast with carrier level – a log of what was heard per band.
- FM broadcast with RDS: station name, radio text, artist/title (RT+), clock, alternative frequencies –
  live and for every scanned station (list of FM stations).
- TMC traffic messages from RDS in plain text (road, direction, between which junctions, event,
  duration) using the German location table – live, on hit cards and as watchlist alerts ("A9").
- Profiles in *Bands & modes* (since 1.8.145): save a selection of bands and modes under a name (e.g. "HF day",
  "SSTV marathon") and set it again with one choice; the profile matching the current selection is shown.
- *Decodes from the scan* (since 1.8.169): a card under Scan that lists what the scans decoded in the last 24 h,
  newest first – just to watch, like the decoder list in Live; a click opens the hit.
- Band schedules: another profile from *Bands & modes* (bands and modes) by time of day and weekday – e.g. an
  "SSTV marathon" profile by day and "HF night" at night; changing the profile changes the schedule with it, and a
  profile in use by a schedule cannot be deleted. An optional period (valid from/until a date) switches a schedule on
  and off by itself, e.g. for a contest or the SSTV marathon. If schedules overlap, the one higher up in the list
  applies; ↑/↓ change the order. A scan starts right at the beginning of the window
  (Live pauses for it and continues on the same frequency); the list shows "running now", the next start and
  the last run with its hits. A schedule whose bands the selected SDR stick cannot receive is framed in red and
  does not apply.
- On repeaters and FM channels the scanner stays until the QSO ends and records it as a whole.
- **Own frequencies** (*Settings → Station → Own frequencies*): e.g. the club frequency or a local repeater – each appears
  under *Bands & modes* in its band as a ★ button and, when on, is tuned to directly in every scan.

**Stations and alerts**
- *Stations* tab: every transmitting callsign from FT8/FT4, APRS, CW and RTTY with locator, distance,
  bearing and last heard – exportable as an ADIF SWL log.
- Watchlist: alerts for a frequency, a callsign (`DL*`), DX beyond N km or events such as SSTV from
  the ISS – in the log, on the hit card, by mail or as push to your phone (ntfy, Telegram). **Callsign alert:**
  callsign and distance rules also check what Live decodes (FT8, FT4, APRS …) and report at once, e.g.
  "DL1ABC · 40m 7.0760 MHz FT8 · −12 dB · JO62 312 km"; a station calling every slot is reported once per quiet time.
  **Band opening** (since 1.8.210): reports once when FT8/FT4 stations are heard again on a band (or any band with
  FT8/FT4) after it was quiet for 1–6 h – from 3/5/10/20 stations or one beyond a distance, e.g. "10m is opening:
  14 stations on FT8, farthest PY2ABC 9,800 km (GG66)". Quiet only counts if the scan or Live actually listened to
  that band in both halves of the quiet time; a band that was not scanned gives no report.
- Map of heard stations (per callsign or per locator square, fine zoom), overview per station,
  activity overview by band and hour, optional reporting of FT8/FT4 spots to [PSK Reporter](https://pskreporter.info).
- FT8/FT4 decodes on the network in the **WSJT-X UDP format** – for OpenHamClock, GridTracker, JTAlert & co.
- Optional with a free [afu.tools](https://afu.tools/api) key: **repeaters** around your locator (named on hits on
  their output, one click to scan them as own frequency) and **locations of heard stations** that do not send a
  locator themselves (from PSK Reporter / RBN) – see [afu.tools](#afutools-optional).

**Satellites (RTL-SDR)**
- With only *Satellites* selected (or a schedule with nothing else) no band scans run (since 1.8.285): passes are recorded on
  their own, *Next scan* says *not needed*. Selecting another band starts the scans again right away.
- Switched on and off with the band chip *Satellites*; passes are only recorded while the RTL-SDR is the
  selected receiver – the selected receiver stands for the antenna that is connected (one antenna
  at a time, e.g. via an antenna switch). With the chip off, satellites never interrupt a scan.
- Orbital elements from CelesTrak (fallback: AMSAT), pass prediction with SGP4 from your locator. Fetched when
  older than 12 h; after a failed attempt again after 5, 10, then every 30 minutes; *Fetch orbital elements now*
  below the pass list. Since 1.8.216 the dashboard fetches them in the background and computes the passes with the
  existing elements meanwhile (before, the overview could wait about 20 s for the download). A satellite whose elements no longer propagate (usually decayed) is skipped with a notice
  instead of breaking the plan.
- **Pass list:** show the next 2, 3, 5, 7, 10, 15 or 25 passes or all of the next 24 h. Selected satellites (the
  ones that are recorded) are marked in colour; with *also satellites not selected* the other satellites' passes
  are listed in between, greyed out and never recorded – computed in the background only while the list is open.
- Recording starts 15 s before AOS; the Doppler shift is corrected every 0.1 s per channel.
- ISS: SSTV on 437.550 and 145.800 MHz, the 437.800 FM repeater, the 145.825 APRS digipeater.
- FM and linear-transponder satellites (SO-50, AO-123, AO-91, PO-101, AO-7, FO-29, RS-44, MO-122, …)
  and SSTV CubeSats (UmKA-1, VIZARD-meteo, Lobachevsky, QMR-KWT-2, SONATE-2, …).
- SSTV decoder: Robot 36/72, Martin 1/2, Scottie 1/2/DX, PD 90–290 and the narrow MMSSTV modes MP73-N, MP110-N,
  MP140-N, MC110-N, MC140-N, MC180-N (video 2044–2300 Hz, sync 1900 Hz, N-VIS header; a mistuned station is
  corrected from the header tones, the picture is read through a narrow 1800–2400 Hz filter; since 1.8.200 the
  detuning estimate of the wide modes – from their 1200 Hz sync, which the narrow modes do not have – is no longer
  applied to them: on a noisy scan recording it came from the noise and spoiled or hid narrow pictures). 30 m gets the
  segment *SSTV 10.132 (narrow)* – only the narrow modes are allowed there – recorded for 150 s so MP140-N fits;
  existing band plans get it with the update.
- SSTV events: when the ISS and other satellites send pictures – read once a day from the Libre Space forum and
  AMSAT-UK (dates, times, frequency, mode, link to the announcement), plus your own entries – for a satellite (chosen
  from the list, its frequencies preselected) or for **ground stations** on HF/VHF such as the *NY SSTV Marathon*
  (title, any number of frequencies tapped from the usual SSTV frequencies incl. the MP-N ones, or added by hand;
  date and time with pickers, empty time = whole day; images received on those frequencies ±5 kHz are counted).
  **Listeners log for SSTV:** the callsign on an image is entered in the hit card (*Callsign on the image*, with
  suggestions from earlier entries and stations heard on that band around that time) – the hit is then protected.
  *↓ ADIF* at an event (running or ended) downloads the SSTV images with callsign of that period (ground stations: on
  its frequencies) as an SWL log, e.g. for a certificate. SSTV images are kept when cleaning up (*System → Cleanup →
  Keep SSTV images*, on by default) and are part of every backup with *Data* ticked and what was received
  here in the last 48 h. **Alert to your phone:** before an event (15 min – 2 h, default 30 min, chosen in the card)
  and when it starts, once per event, by mail/push – always at once, never collected into a digest; switchable under
  *Settings → Alerts → Notifications → "SSTV event"*. If "Satellites" is off in *Bands & modes*, the message says that
  nothing would be recorded.
- **Reception → SSTV (since 1.8.251):** everything about SSTV in one place, right after *Live*.
  - *SSTV images*: all pictures from scans, satellite passes and Live together, newest first, as thumbnails (made in
    RAM one at a time, only while the card is open, 24 per page with *Load more*). Filter by source (all · satellite ·
    scan · Live, with counts), period (24 h · 7 days · 30 days · all) and *only with ★*. Tapping an image opens it
    large with time, source (satellite name, band or Live), frequency, mode, completeness and signal, the callsign
    for the listeners log (suggestions incl. the FSK-ID only when the field is tapped), ★ keep, ↑ to the website,
    ↓ download, → the hit, ↩ reply (Live, with the radio set up). The number *SSTV images 24 h* in the scan card leads
    here – it always counted the Live images, the hits list did not show them.
  - *SSTV events* moved here from *Radio weather & contests* (called *Events* before 1.8.282; since 1.8.284 that tab
    is always there – without radio weather it says what is missing and leads to the setting).
  - *Listeners log*: callsigns with number of images, last time and source for today, 7 / 30 days, this year, all or a
    chosen range, and *↓ ADIF* for exactly that period.
  - **Callsigns on Live images:** entered in the image details or directly on the tile under *Images from Live*;
    stored in `data/live_calls.json` (in every backup – the decoder rewrites the image description while a picture
    grows), the image is kept (★) like a hit with a callsign, and the call is in the listeners log and every ADIF.
- **Scheduling:** when passes overlap, a score decides (priority × 10, elevation, time since the
  satellite was last recorded, and a penalty for satellites that stayed silent for many passes).
  If the frequencies of simultaneous passes fit into one receive window, up to three satellites are
  recorded **together**, each with its own Doppler correction.
  *Default settings* in the priority card (since 1.8.112) resets every own priority and "always first", switches
  "prefer passes in the beam" back on and deletes the collected statistics (`data/sat_stats.json`: recordings,
  hits, waiting time, channels without signal) – the rating starts from scratch. Selection, horizon, minimum
  elevation and gain stay.

**Dashboard**
- Settings are saved as you change them, without a save button. Changes made at the same moment (two fields, two
  browsers, web server and scheduler) never overwrite each other: only what changed is written, under a lock
  (`bin/settings_io.py`), and an unchanged save does not rewrite the file.
- Every button that sends a job to the Pi shows an hourglass until the answer is there, and progress lines
  („checking …“) stay with a spinner until the result replaces them. Since 1.8.141 every text that waits for data
  and ends in " …" (e.g. "updating the other satellites …") has the turning VFO knob behind it. *Back up now* runs in the background and shows
  the elapsed time and the progress (since 1.8.118): while packing the raw data read so far of the total, then
  for a server/cloud backup the upload as rclone reports it (sent of total, %, speed, time left). A running
  backup also shows as a tile in the Hesperos DX card and on the overview.
- The overview answers at once from a copy that is renewed in the background (every 15 s while someone looks at it,
  and once after the start). The Pi values load in parallel, and until the first data arrive each tile shows a
  spinner. If computing takes longer than 3 s, the log gets `overview_slow` with the time per part.
- Backups on the stick, the share or the server can be deleted one by one (*Delete* next to *Check …*, with a
  confirmation). The size stands next to every tick of both backup lists, with the total of the ticked parts.
- Switching the backup target (stick, network share, server/cloud) keeps the details of the others: they stay in the
  form, marked "saved, not in use", and switching back to the same server needs no new password. Only *Disconnect* or
  *Remove* deletes credentials.
- View choices such as period, band, level, component and channel (propagation, stations, logbook, activity, log,
  EiBi, MeshCore) are remembered in the view profile on the Pi (`data-keep`, key `f.<name>`), like the other display
  settings.
- Tabs by task, each with sections as buttons below it – mobile first, no page reloads:
  *Overview* (start tab: the Pi with the *Now* and *Hesperos DX* blocks from *System → State* at the top; *Now* – what is running, the next scan, a propagation line (MUF and foF2 from afu.tools if radio weather is on, and *heard (1 h)*: the lowest and highest shortwave band with decoded stations in the last hour – measured, not a calculated LUF) and the latest hits of the last 3 hours – scan hits and, since 1.8.194, what Live is decoding, one line per band and mode with the number of callsigns, marked *Live*, a click opens Live; next to it the tile *Decodes* shows the latest decoded texts – from the scans and, since 1.8.196, from Live, marked *Live*; the next 3 passes of all
  amateur satellites, the selected ones (recorded) in colour – since 1.8.181 in the same tile behind the tab *Next passes*;
  its first tab *Decodes* shows what the scans decoded (FT8/FT4, APRS, POCSAG, CW, RTTY, SSTV …, newest first, refreshed
  every 15 s while a scan runs, a click opens the hit; the chosen tab is remembered – since 1.8.185 also what a
  satellite pass decodes while it is running: APRS packets at once, SSTV as a growing preview every 30 s, shown until an
  hour after the pass); open notices; stations heard – callsigns with their
  bands on the left, MeshCore nodes on the right; new for the logbook – every tile leads to its tab), *Reception* (Scan · Live · FT8 · SSTV · Satellites · Radio weather & contests · Beacons · MeshCore – MeshCore since 1.8.137, before under *Heard*), *Heard* (Hits · Stations · Broadcast & interference),
  *System* (State · Devices & network · Maintenance · Log) and *Settings*. The last section of every tab is kept in
  the view profile; a link to a card (e.g. from a notice) opens its tab and section.
  If a section has cards in one column only, that column takes the full width.
  The button with the four corners at the top right (since 1.8.190) switches the whole dashboard to full screen – e.g.
  for a monitor on the wall; Esc or the button again ends it. It is missing where the browser cannot do it (iPhone Safari).
  Folded cards load nothing from the Pi; a card loads when it is unfolded, and refreshes only while it is open
  (cards that show a summary in their title line load once when their tab opens).
  *Settings* has four sections – *Station*, *Alerts*, *Services & sharing*, *Access & view* – and a search field on
  top that finds every setting by its label, its explanation or its choices, also those under *Reception* and
  *System* (e.g. "horizon", "backup", "Telegram"); a result opens the tab, section and card and highlights it.
- Scan history with paging, a readable event log, scan duration estimate, adjustable scan raster,
  satellite priorities, mail and push notifications (also when the Pi gets a new IP address or network).
- Hits: "new in last run" counts the hits of the last completed run; tapping it (or the number on the *Hits*
  tab *Heard*) shows only those, "show all hits" goes back. The list is shown page by page (*Per page* 25–200 below the
  list, ◀ ▶ above and below); the page size is kept in the view profile.
- Antenna profiles, automatic backups, a rescue page and a diagnostics package for when something goes wrong.
- **New version at a glance:** when an update is available, a highlighted "⬆ 1.8.xx" button appears in the header
  of every page (it leads to *System → Update*), and the update card shows a large box with the new and the
  installed version.
- **Saving while typing:** text and number fields under Scan, System and Settings save 2 seconds after the last
  keystroke – no need to leave the field. Incomplete numbers (out of range, just a "-") are not saved; if a card
  redraws itself after saving, the cursor stays in the field. The station name (it renames the Pi in the network)
  and the networks without password are saved only when you leave the field.
- **Rarely used cards folded, with their state in the title:** SSTV events, schedules, EiBi lists, scan history,
  recently heard, PSK Reporter, Wi-Fi, cleanup, devices, system updates, backup and (since 1.8.219, once) the
  satellite priorities – over 3 m long on a phone – start folded. A folded card shows
  a short state in its title (e.g. "SSTV events · now: ISS until Thu 18:00", "Scan history · last run 10:51 · ok",
  "Devices · NESDR SMArt v5 in use") and gets a **red frame** when it needs attention (an SSTV event is running,
  the last run failed, restart needed, Wi-Fi lost, card almost full, …). *Notices* only appears when there is one.
  Unfold with ▸ – your choice is kept; *Reset arrangement* brings back this default. The hit list is only
  reloaded while the Hits tab is open. Since 1.8.214 a dashboard in the background (hidden tab, locked phone) leaves
  the Pi alone – Live is asked every 5 s only while it runs, so the audio keeps playing – and fetches everything at
  once when it is visible again; the Live decoder list is sent as "only what is new". Since 1.8.219 the files of the
  dashboard go out compressed (1.12 MB → 0.34 MB) and the browser keeps them, asking only whether they changed (after
  an update it gets the new ones at once): measured at 4 Mbit/s, as on the road, opening took 2.6 s every time, now
  1.1 s the first time and 0.4 s after that.
- **Bars stay in place:** on phones the sub-tabs hide while scrolling down and come back when swiping up (1.8.208); on
  tablets and PCs the main tabs and sub-tabs stay below the header (1.8.221) – before, the sub-tabs slid half under
  the main tabs.
- **Cards can be moved** with the grip ⠿ (drag with mouse or finger, or tap it and use ↑/↓). On a phone the *Scan*
  page shows its two columns as one list – the order there is kept separately (`scan-flat`).
- **Full or half width** (PC, from 960 px): ⤢ next to the fold arrow makes a card span the whole width – the cards
  above it stay above, everything below moves down; ⤡ makes it half width again and it returns to its column.
  Between full-width cards the half-width ones stand in two columns, each in the column you dragged it to; while
  dragging, an empty column shows up as a drop zone. In a narrow window and on the phone everything is one block as
  before (⤢ hidden), each card in its column. Widths and sections are part of the view profile.
- **View profiles on the Pi (PC and phone):** card layout and folded cards, design, language, hit filters, Live
  volume and gain, map and history view are stored on the Pi – the same in every browser and in every
  backup, separately for PC and phone. The profile is chosen automatically (phone = touch screen whose shorter
  side is at most 600 CSS pixels, so a phone stays a phone in landscape and a tablet counts as PC) or fixed under
  *Settings → Access & view → Operation & view → View profile*, where you can also take over the other profile or reset this one. An
  empty profile takes over the settings of the first browser that opens it.
- **Each browser remembers where you were** (since 1.8.233): every main tab returns to the sub-page you used last
  (*Reception* → *Live* stays *Live*), also after reloading the page, and fold-out sections stay open or closed as you
  left them. This is kept per browser, not in the view profile, so two PCs no longer overwrite each other's place; a
  newly opened browser tab starts on the overview as before. A remembered sub-page that has nothing to show right now
  (MeshCore without a node) opens the first one of that tab.
- **Two kinds of fold-out sections** (since 1.8.233): a *section* (e.g. network share, WSJT-X protocol, antennas) is a
  full-width heading with its state on the right and an arrow; open, its content hangs below it with a coloured line.
  An *extra option* (e.g. *Advanced*, *Add schedule*, *Manage favourites*, *Deletion log*) is a quieter line with a
  short hint of what is inside; open, its content sits in a box of its own. Small toggles inside lists keep their look.
- **Beacons page** (since 1.8.287): says which bands come next and when each was last measured, and refreshes itself every minute.
- **Hidden tabs** (since 1.8.284): a sub-tab without anything to show stays away (*Logbook* without Wavelog QSOs, *MeshCore*
  without a device). *Settings → Access & view → Operation & view → Hidden tabs* lists them with the reason and a button to the matching setting.
- **Sub-tabs on the phone** (since 1.8.208) stick under the top bar: they hide while you scroll down and come back
  as soon as you swipe up (and always at the very top), together with the jump bar to the cards below them.

## Screenshots

![Overview: notices, Raspberry Pi values, what runs now, decodes, stations heard, MeshCore nodes, new for the logbook](docs/screenshots/overview.png)
*Overview: open notices, the Pi at a glance, what runs right now (here the continuous watch on 20 m) with MUF and foF2,
the latest decodes, stations heard, the MeshCore nodes heard and what is new for the logbook.*

| | |
|---|---|
| ![Hits: filters by band, mode and time, hit cards](docs/screenshots/hits.png) | ![Live listening: SSTV on 20 m, waterfall, images from Live, shortwave on air now, recently heard](docs/screenshots/live.png) |
| Hits: filters by band, mode and time; every hit with spectrum, audio and decodes | Live listening: SSTV on 20 m with the HF antenna on the RTL stick (direct sampling); waterfall, EiBi entry for the frequency, the images received in Live with callsign field and the way to the website, what is on air on shortwave right now and the recently heard frequencies |
| ![Radio weather with band conditions, contests and DX activities](docs/screenshots/radio-weather.png) | ![Beacons: beacon round, NCDXF/IARU list and the own beacon pool](docs/screenshots/beacons.png) |
| Reception → Radio weather & contests: radio weather (solar flux, Kp, MUF, conditions per band day and night, openings from DL) and the coming contests and DX activities | Reception → Beacons: the beacon round with the NCDXF/IARU beacons and your own pool (here 2 m beacons, two of them PI4), the month per beacon – here OH2B opened, heard on 20 m |
| ![Satellite passes and priorities](docs/screenshots/satellites.png) | ![Readable event log](docs/screenshots/log.png) |
| Satellites: the next passes (preview only until the band is ticked) and the priorities per channel with gain, horizon and the last 14 days | Event log: levels, components, search, repeats grouped |
| ![Logbook from Wavelog with propagation and awards](docs/screenshots/logbook.png) | ![FM stations with RDS and the interference lines](docs/screenshots/broadcast.png) |
| Heard → Logbook: your Wavelog logbook per band, propagation by hour (your QSOs and what Hesperos heard) and the awards (WAC, DXCC, WAZ, WAS, 5BDXCC, VUCC) with the contests on your bands | Heard → Broadcast & interference: FM stations from the scans with PI, programme type and radio text; carriers that keep coming back marked as local interference |
| ![Settings: station, sharing decodes on the network, own frequencies](docs/screenshots/settings.png) | ![Phone: overview and satellite passes (German UI)](docs/screenshots/mobile.png) |
| Settings → Station: callsign and locator, PSK Reporter, WSJT-X UDP, band plan and own frequencies; watchlist, mail and push are under *Alerts*, website and Wavelog under *Services & sharing* | On the phone (here with the German UI): overview and the next satellite passes |

![System: live values and history, Hesperos DX processes, services, the Raspberry Pi](docs/screenshots/system.png)
System → State: live values and history (CPU, memory, temperature, writes, Wi-Fi – with scans, passes and Live
marked), the memory of the Hesperos DX processes, services with restart buttons, restart and shut down, the diagnostics
download and the Raspberry Pi with its network.

| | |
|---|---|
| ![Devices and network: radio, antennas, Wi-Fi, the HAT with openHop, the sticks, PSK Reporter](docs/screenshots/devices.png) | ![Maintenance: update, system updates, clean-up and backup](docs/screenshots/maintenance.png) |
| System → Devices & network: the radio (CAT and sound card), antennas and which receiver listens where, Wi-Fi, the last PSK Reporter report, the HAT on the pin header (LoRa, GPS, repeater and room server with openHop) and the sticks with their roles | System → Maintenance: update from GitHub, Raspberry Pi OS updates, clean-up and the backup (USB stick, network share or Nextcloud, automatically, credentials only encrypted) with restore |

(Network names, addresses, the server, the exact locator and the distances from it are covered in these pictures; *Scan*,
*Send SSTV*, *Settings*, *One station in detail* and the phone show a demo station.)

**Cleanup** (*System → Cleanup*): *Delete once* removes unprotected hits with their recordings – older than 1 to 90
days or all, whatever their age; *Check* shows how many first. Protected hits (★) always stay. Deleting runs in the
background with progress (and a little ham-radio entertainment until "QRT … 73!"); *Delete automatically* does the
same daily for hits older than the chosen age.

![Stations: map of the MeshCore nodes, the list of callsigns with distance and bearing, and the activity](docs/screenshots/stations.png)
*Stations: map (one point per callsign, locator squares or – here – the MeshCore nodes with a position) and callsigns heard via FT8/FT4, APRS, CW and RTTY with locator, distance and bearing (ADIF export); below the activity per band and hour and per weekday.*

![Map of heard stations: locator squares across Europe, North America and beyond](docs/screenshots/map.png)
*Map of heard stations over one month (FT8 scans on 80–15 m with an HF-360 vertical from JN59), here as locator squares: the more stations, the stronger the square; switch to one point per callsign above the map.*

![One station in detail: receptions, locators sent, bands and modes](docs/screenshots/station-detail.png)
*One station in detail (click a callsign): number of receptions, first and last heard, best SNR, location with distance and bearing; every locator it sent with an example message, bands and modes, and every single reception – with antenna and a link to the hit or "Live". Stations without an own locator show the location from afu.tools with "≈".*

<img src="docs/screenshots/tmc.png" width="560" alt="Live FM reception with RDS and TMC traffic messages">

*Live FM reception with RDS and TMC traffic messages in plain text (German location table of BASt).*

## Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 5 (recommended) or Pi 4 | 2 GB RAM or more; the Pi 5 has clearly more reserve for Live, satellite passes and MeshCore at the same time. A Pi 3 works for scanning, satellite recording with several channels may be too slow. |
| Power supply | a **good** supply directly at the Pi: **at least 3 A, better 5 A** (the official 27 W supply for the Pi 5). Weak or cheap supplies cause undervoltage – sticks drop out, recordings break off, the SD card can suffer. |
| Active USB hub (recommended) | a USB hub **with its own power supply** for the SDR stick, the MeshCore node and – if used – the PMSDR with its sound card. Together they draw more current than the Pi's USB ports should deliver. |
| USB cables | real **data cables**, as short as possible – a pure charging cable powers a MeshCore node but it is never found. |
| RTL-SDR stick | any RTL2832U stick (RTL-SDR Blog V3/V4/V4L, Nooelec NESDR, …) – VHF/UHF and satellites; shortwave by direct sampling or, better, by an upconverter – see *Which stick?* below |
| Antenna | a discone or a vertical works for strong passes; a turnstile or QFH is better for satellites; a separate HF antenna for shortwave |
| PMSDR (optional) | shortwave 160–10 m, needs a USB sound card for I/Q and its control program – see [docs/pmsdr.md](docs/pmsdr.md) |
| MeshCore node (optional) | e.g. Heltec V3/V4 or a RAK board with the firmware **"Companion Radio (USB)"** – messages, nodes, adverts, answer bot (see *Mesh (MeshCore)*); optionally a second board as room server or repeater on the Pi |
| LoRa HAT with GPS (optional) | e.g. the Waveshare SX1262 LoRaWAN/GNSS HAT (868 MHz) on the pin header – set up under *System → Devices → HAT on the pin header*; GPS gives the Pi its time and position (see *HAT on the pin header*) |
| SSD (optional) | instead of the SD card for long-term operation – see *SD card or SSD* |

### Which stick? (hardware recommendation)

Hesperos DX works with sticks based on the **RTL2832U** (it uses `rtl_sdr` and `rtl_tcp`). Other SDRs such as SDRplay,
Airspy or HackRF are not supported. All RTL sticks behave the same on VHF/UHF. The difference is **shortwave**:

| Stick | Shortwave | Notes |
|---|---|---|
| **RTL-SDR Blog V4** (tuner R828D) – recommended | built-in **upconverter**: no mirror signals around 14.4 MHz, gain control works on HF too | separate filtered HF/VHF/UHF inputs, 1 ppm TCXO, aluminium case, bias tee. The V4 is being phased out because the R828D tuner is no longer made; stocks remain for a while. |
| **RTL-SDR Blog V4L** (tuner R828S) – successor | same upconverter as the V4 | simpler input filter (diplexer, no notch filters): slightly more sensitive, but strong broadcast or pager transmitters nearby overload it sooner. |
| Nooelec NESDR SMArt v5, RTL-SDR Blog V3 | **direct sampling** below 24 MHz (Q branch); 12, 11 and 10 m via the tuner with gain | works for strong signals, but no gain control, strong stations mirror into other frequencies, and weak signals are lost. The beacon watch uses it on 20/17/15 m again since 1.8.277. |

**Recommendation:** an RTL-SDR Blog V4 or V4L as the main stick. A second stick you already have (e.g. a NESDR
SMArt) can stay for 2 m/70 cm or as a spare. For the NCDXF beacons on 20/17/15 m the **radio** is still the most
accurate receiver (real S-meter, proper HF filtering), if one is connected via CAT.

**Driver for the V4/V4L (needed once):** the `rtl-sdr` package of Raspberry Pi OS / Debian does not know the
upconverter of these sticks yet – without the newer driver they tune inaccurately and shortwave does not work.
Hesperos DX checks the installed driver (*System → Devices* and a notice *HF needs a newer driver*). To build the
driver of the RTL-SDR Blog project once (a few minutes on a Pi 5):

```
cd ~/HesperosDX && sudo bash bin/build_rtlsdr_blog.sh
```

It installs into `/usr/local` and is loaded in front of the package's library. The Debian package stays installed, so
updates of Hesperos DX do not undo it. Unplug and replug the stick afterwards. To go back to the package's driver:
`sudo bash bin/build_rtlsdr_blog.sh --remove`. The V4 is known to the RTL-SDR Blog driver for a long time; for the V4L
make sure the build is recent (the script always fetches the current version).

With the driver installed, Hesperos DX uses the upconverter automatically (1.8.273): no direct sampling, the normal
gain setting applies on shortwave too – also in the beacon round.

**Stations:** every heard callsign is kept (FT8/FT4, APRS, CW, RTTY – scan and Live), nothing is deleted. The full
record (`heard`, one row per reception) stays for ADIF and details; a summary per callsign (`station`) is kept up
to date on every new entry, so the list and the map stay fast with hundreds of thousands of entries (measured:
300 000 receptions of 20 000 callsigns – list 0.01 s, map 0.07 s, filtered by period and band 0.2 s on a PC). The
map shows all stations whose locator is known, independent of the list page, for the period, band and search
chosen above (periods from 30 minutes to 1 year or everything). It shows either one point per **callsign**
(colour = SNR, border = mode) or the **locator squares** (4-character, 2° × 1°, stronger = more stations);
details appear on mouse-over or tap; zoom in half steps (buttons) or quarter steps (wheel, pinch) up to level 15. A station is placed in the locator square it sent **most often** (a single
decoding error or a portable trip does not move it). **Open station** (search field, a callsign in the list or a
point on the map) shows everything collected for one callsign: receptions, first/last heard, best SNR, every
locator sent with count, period and an example message, bands and modes, and every single reception with message,
antenna and a link to the hit.

**Memory:** Hesperos DX runs on a Pi 4 with 1 GB RAM. Recordings are analysed piece by piece (mixed to the hit
frequency and reduced to 12 kHz while reading, in single precision), so even 120 s shortwave recordings need
only a few dozen MB. If a recording still cannot be analysed, it is skipped and logged instead of filling the
memory.

**EiBi in the scan:** like "Satellites", "EiBi" is a chip under *Bands & modes*; its segments are the broadcast
meter bands (120 m … 11 m). When it is on, every scan – after the normal bands – checks the broadcasts EiBi lists
as on air at that moment: they are grouped into windows (at most 30 kHz apart, never tuned exactly onto a carrier
because of the receiver's DC residue), each window is recorded for 3 s and the carrier level of every broadcast is
measured against the noise floor; from 15 dB (adjustable) it counts as heard. Results go to their own log
(`eibi_log`, not the hit list); the card *Shortwave broadcasting in the scan* shows the last check (station,
transmitter with distance, SNR, ✓) and per band how many were heard in the last 24 h – a propagation picture.
Options: max. windows per scan, threshold, only broadcasts targeting Europe/global. Tapping a row tunes Live to it
in AM. Works with the PMSDR or a stick that does shortwave (direct sampling below 24 MHz).

**Utility decoders in Live:** besides FT8/FT4, APRS, POCSAG, CW, RTTY and SSTV, Live decodes **NAVTEX**
(SITOR-B, 518/490/4209.5 kHz: CCIR 476 with the FEC repetition, complete messages `ZCZC … NNNN` with station,
subject and number appear as their own entries), **weather fax** (HF fax 120 lpm/IOC 576, e.g. DWD Pinneberg
3855/7880/13882.5 kHz; start tone, phasing and stop tone are detected, the chart grows in the list and is saved as
PNG in full width, 1809 pixels per line) and **weather RTTY** with 450/850 Hz shift (DWD 50 Bd). Since 1.8.159 RTTY is decoded **continuously**: tone pair and
baud rate (45.45/50/75 Bd) are measured once from the first seconds of signal, then a decoder with memory runs on
(no characters lost between chunks); the text of a transmission flows into one entry, a new entry starts after a
pause in the signal or after a minute without new characters. Since 1.8.199 **SSTV in Live is decoded continuously
as well**: every 15 s only the new audio is turned into tone frequencies (before, the last 150 s were analysed
completely each time – about 90 MB and several seconds of computing per run), the picture header is searched in the
last 60 s, and a running picture grows until its time is over, a new header comes or nothing new arrived for 30 s.
Pictures longer than 150 s (PD 160/180/240/290, Scottie DX) are now complete; the narrow modes get their own narrow
filter from the picture start. Since 1.8.203 the header is also searched while a picture is running (Live and the
evaluation of scan recordings): if the other station aborts a picture and starts a new one at once, or the next one
follows without a pause, the new picture is decoded too and the old one ends before its header. Noise produces no text (the share of the two tones in
the passband decides whether there is a signal, independent of volume). For weather fax,
RTTY and NAVTEX tune USB *below* the listed (centre) frequency – RTTY/NAVTEX 1.5 kHz, weather fax 1.9 kHz (e.g. DWD
RTTY 7646 kHz → 7644.5 kHz) – otherwise half of the signal lies below the dial frequency and nothing readable comes
out. Since 1.8.157 Live does this by itself when such a centre frequency is entered or chosen (with a hint). In "automatic" the decoder is chosen by frequency
(NAVTEX, DWD fax/RTTY, Northwood fax). Tune in USB, the dial about 1.9 kHz (fax) or 1.5 kHz below the listed
frequency.

**Data signals in Live** (since 1.8.209): in USB/LSB Live also looks for signals that it cannot decode – a block
at least 300 Hz wide with a flat top and steep edges that stays on (fading allowed), as VARA, FreeDATA, digital
SSTV and similar modes produce. A line under the waterfall names width, kind (several carriers with their spacing,
or one tone at a time – FSK/MFSK), the RF range and the distance to the noise; each signal gets one entry in the
decoder list, in *System → Log* and in the overview (*Now*, *Decodes*), the same one again only after 10 minutes.
Not checked while FT8/FT4, RTTY or weather fax decode, while an SSTV picture comes in, and in FM/AM. Signals wider
than about 2.3 kHz do not fit into the passband, one-tone signals entirely within 1.35–2.45 kHz count as analogue
picture, and the mode itself is not identified.

**Live recordings** are named after time, frequency and mode (`live_<UTC>_7.1650MHz_usb.wav`, at most 10 minutes
each). Since 1.8.215, tuning to another frequency or mode during a recording closes the file and continues in a new
one with the new frequency in its name, so no recording carries the wrong frequency; nothing is lost in between. The
10 minutes count for the whole recording. A seek or channel list stays one file.

**Shortwave broadcast schedule (EiBi):** in Live, below the frequency, Hesperos DX shows what the
[EiBi](http://www.eibispace.de/) schedule (Eike Bierwirth, free to use) lists **on air right now** on that
frequency (±5 kHz): station, language, target area, transmitter site with distance, until when – the most likely
one first (exact frequency, target area Europe, nearest transmitter), others below. The card **"Shortwave – on air
now"** lists everything currently scheduled in the broadcast bands (120 m … 11 m), filterable by band, language,
country and station; tapping a row tunes Live to it in AM. The schedule (`sked-<season>.csv` plus `README.TXT`
for languages, countries and transmitter sites) is fetched automatically at the season change (A = summer from
the last Sunday in March, B = winter from the last Sunday in October) and every 14 days; if the new season's list
is not published yet, the latest/previous one is used; without internet the last fetched list stays in use. Both
files can also be uploaded by hand (Live → "Manage list").

**FT8/FT4 page** (since 1.8.294, *Reception → FT8*): reception only, nothing is transmitted. Pick FT8 or FT4 and a band; bands
without a receiver are grey. It runs on top of Live (radio, PMSDR or stick – the same choice as in Live) in USB on the usual dial
frequency. After every slot the messages appear, newest slot on top: SNR, text, country, distance and direction, audio and time
offset (as in WSJT-X), CQ calls highlighted, *new entity / new on band* with Wavelog; a tap on the callsign opens its details.
Filters: *All*, *CQ only*, *New for the logbook*, *To me*. The waterfall shows 0–3000 Hz, green lines mark the start of a slot. *Clock*
says whether the Pi's clock is synchronised and how early or late the stations are on average – if all are off by the same time,
it is your clock. It needs no listener: it runs while the page is open and 15 min after that; for longer use *continuous watch* in
Live. Scans wait, a satellite pass interrupts and the page continues afterwards. Messages stay in memory (last 12 slots on the page);
the stations go to the stations list and PSK Reporter as from Live.
*Second decoder:* ft8_lib is done in a moment but misses weak stations, so `jt9` (package `wsjtx`, installed by the setup, not on Pis
that only record satellites) runs after it on this page and only new messages are added, marked **+**. On 38 recordings from a busy
20 m band ft8_lib found 694 messages, together with jt9 1015. Hesperos measures each run and uses the thorough level only if the Pi
is fast enough, otherwise the fast one; if even that takes too long, jt9 pauses for 5 min. By hand:
`sudo apt install --no-install-recommends wsjtx`.

**Share decodes on the network (WSJT-X protocol):** under *Settings → Station → Share on the network* every FT8/FT4
decode (scan and Live) is sent as UDP packets in the WSJT-X "UDP Server" format (heartbeat, status with dial
frequency, decode) – **OpenHamClock**, GridTracker, JTAlert and other programs show the stations Hesperos DX hears.
Targets: `host:port`, several separated by commas, port usually 2237; a multicast group such as `224.0.0.1:2237`
can be heard by several programs at once. For OpenHamClock on another computer set `HOST=0.0.0.0` there (and
`WSJTX_MULTICAST_ADDRESS` when using multicast). Sending runs in the background: without a network nothing waits,
an unreachable target is logged once (`wsjtx_udp_failed` / `wsjtx_udp_resumed`), decodes of the last 2 minutes
are sent afterwards, older ones are dropped (useless for a live display). Switch it on with "Send to the network";
"Send test packet" checks a target right away – it sends the free text `HESPEROS TEST` (not a CQ with your own
callsign: OpenHamClock and similar programs take that for your own transmission and hide it again) on the dial
frequency last reported (20 m if nothing was reported yet). **Own id per band** (on by default): decodes go out as
"*name* 20m", "*name* 40m" … – OpenHamClock clears its whole decode list whenever an id changes band, and the scan
hops between bands all the time; with one id per band every band keeps its decodes. Switch it off for programs
that should see a single station only.

**Which channels of a satellite are recorded:** if not all selected channels fit into one receive window (e.g.
ISS 2 m and 70 cm), Hesperos DX takes the group with the best chance of a signal – priority × chance. The chance
starts from experience (Meteor LRPT always on, linear transponder beacons almost always, the ISS APRS digipeater on
145.825 mostly, FM repeaters only when someone talks, SSTV only during announced events) and is then replaced
step by step by what was actually heard on that channel in the last 30 days. Fixed carriers on the ground show up
in the Doppler-corrected waterfall as a mirrored Doppler curve; from 3.5 dB they are recognised and remembered as
interference lines instead of counting as a satellite signal.

**Satellites – horizon and minimum elevation** (Reception → Satellites → Satellite priorities): *Horizon* is the elevation
below which terrain or buildings hide the sky, the same all around (0–30°, default 0°): only the part of a pass
above it is recorded, passes that never get above it are dropped. *Only passes reaching at least …* (10–60°,
default 10°): lower passes stay greyed out in the list ("too low") and are not recorded.

**Spare stick and restoring on other hardware:** a stick with the role *spare* steps in when the main stick is
missing (only if exactly one spare is plugged in) – with its own gain, ppm and shortwave setting; a notice
says so, and the main stick is used again as soon as it is back. **Swapping sticks needs no settings:** if only
one stick is plugged in and it is not set to *ignore*, it is used – even brand new and without a role (the stick card
says "in use (only stick)", a notice names the missing main stick). With several sticks the roles decide; a new
second stick never steps in on its own. A stick whose serial number is once not read right after plugging in is
recognised by its USB port and no longer appears twice in the list (old duplicates are merged). The stick card
shows name, serial number, state and shortwave; role (with only one stick), ppm and gain are under *Advanced*.
Restoring a backup from another Pi: if the main stick of the backup is not plugged in but exactly one other stick is,
that one becomes the main stick (the old one stays registered as spare).

**Which receiver listens where** (since 1.8.277, `bin/receivers.py`): one rule for scan, Live, continuous watch, SSTV pool,
answer bot and beacon round.

1. If only one receiver that can do the frequency is plugged in, it is used – whatever antenna it has. A stick alone does
   everything it can (shortwave by direct sampling or upconverter included).
2. If PMSDR and stick can both do it, the one whose antenna is made for the frequency according to its profile listens.
3. If that does not decide it: below 30 MHz the PMSDR, above the stick.

A radio comes before that where it is ticked (*Live through the radio*, *Beacon round may use the radio*). Which antenna is
on which receiver is entered under *System → Devices → Antennas* (*Antenna on the stick*, *Antenna on the PMSDR*); a line
there says who listens below and above 30 MHz right now. Hesperos cannot see the antenna. Without an entry the choice in
the scan box and in Live applies to the stick, and the PMSDR is assumed to have a shortwave antenna; *none* leaves the
PMSDR out. An antenna entered for the stick shows in scan box and Live, and changing it there changes the entry. In the
scan box **Automatic** follows the rule – with both receivers one run scans shortwave with the PMSDR and the rest with the
stick, one after the other; *PMSDR* or the stick can still be chosen for everything. The update to 1.8.277 sets it to
*Automatic* once.

**Antenna profiles:** under *System → Devices → Antennas* (a collapsible section at the top of the card – edit the
fields in place, "+ Antenna" adds one, ✕ deletes, then "Save") each antenna is created once (name, frequency range,
and for directional antennas direction, beamwidth, elevation – the existing entries become the first profiles).
Since 1.8.33 the antenna belongs to what you do, not to the stick: choose it in the scan box ("Antenna ▾", also
used for satellite passes) and separately in Live – a fixed profile or **"automatic by band"** (the profile whose
frequency range fits, the narrowest first; if none fits, the one without a range; with only one antenna that one).
The frequency range is only a hint: outside of it you still scan and listen, the scan box and Live just say so
(e.g. "Sigma is not made for 2m, 70cm – scanned anyway"). The choice is saved immediately and logged; hits, passes,
Live stations, PSK Reporter spots and pictures carry the antenna that was actually used, and the pass planning uses
the range and beam of the scan antenna. On the first start the previous choice (main stick or HF receiver) is taken
over. **Each schedule can bring its own antenna** (*as in the scan box* – the default –, *automatic by band* or a
profile; set when adding it or right in the schedule list): while the schedule applies, scans and passes use it and
the scan box says so; afterwards the choice in the scan box applies again. Live is never changed by a schedule.
Later, an antenna switch controlled by the Pi can select the antenna by band itself.

**Scans and satellite passes share the stick.** A scan is only started if it will be finished before the next
important pass (estimated from the longest recent scans and the estimate for the current band selection). If a
pass still needs the stick, the scanner is asked to give it up (`data/scan_yield`): it stops between two steps
or inside a long recording within a second or two, keeps what it found, and the analysis runs afterwards
without the stick – the pass is already recording meanwhile. Only if it does not respond within 20 s is the run
ended by force and leftover `rtl_sdr` processes cleaned up. A pass that is already more than half over does not
interrupt a scan. A scan without a sign of life for 10 minutes is ended and reported; before that the scanner
writes where each of its threads stands to `log/scanner_stall.txt` (part of the diagnostics), and the innermost
calls appear in the log entry "Scan hung" (field *Location*). If the RTL stick stops delivering data on short wave
(FT8 slot, long recordings), the scan notices it within 6 s, re-registers the stick on USB (like unplugging) and
tries once more; if it still delivers nothing, that step fails with a clear message instead of blocking the scan.
After switching on
"Satellites" or changing the satellite selection or priorities, no pass starts for **60 seconds** (countdown
with a "now" button in the pass list), so looking around or choosing satellites does not throw out a running
scan. **Order of precedence:** satellite pass > start of a schedule > Live > normal scan. Live – in the browser or
as continuous watch – pauses for a pass and for the first scan of a schedule window and then continues on the
same frequency (the browser reconnects the audio by itself); further scans in the window wait while Live runs.
If the continuous watch cannot start (stick pulled, rtl_sdr stops), it tries again with a growing wait (10 s up to
5 min); while the receiver is not plugged in it does not try at all and restarts as soon as it is back (since 1.8.212).
Since 1.8.216 it leaves a Live you just started by hand alone (before, it could jump back to its own frequency if it
looked in the second while Live restarted). Since 1.8.219 it follows you: tuning, another mode, decoder or gain
while it is on moves the continuous watch along (saved and noted once nothing has changed for 10 s, log
`watch_moved`); before, it kept the values from switching it on and went back there after a pass, an update or a
restart of the stick. A seek or channel list does not move it. Since 1.8.221 choosing a favourite (or any Live start
by hand) keeps the watch and moves it too, and a browser that comes along while it runs gets *🔊 Listen here* /
*🔊 Listen* (banner) to hear it without stopping anything.
A scan started with *Scan now* while a pass is running or about to begin waits and starts by itself afterwards (the
scan box says "Waiting: pass SakhaCube running – the scan starts afterwards by itself"; *Stop* drops only the waiting
request, never the pass; after an hour of waiting it expires). If Live is running, the scan box says that Live has
priority instead of showing "requested".

**After a power cut or crash everything waits:** if the Pi started again without shutting down, Hesperos DX starts
nothing by itself – no scheduled scans, no schedules, no satellite passes, no continuous watch – until you press
*Release* in the red bar at the top (a notice and, if set up, a message say so). Starting a scan or Live by hand still
works. A restart with the buttons (dashboard, rescue page, system update) or a clean shutdown carries on as before.
*Settings → Access & view → Operation & view → After a power cut or crash* switches between *stop until I release* (default) and *carry on
right away*; on the Pi: `python3 bin/powerhold.py release`.

**Wi-Fi that repairs itself:** every minute Hesperos DX checks whether the router answers. If not, it helps in
steps – reconnect after 2 min, Wi-Fi off/on after 5 min, restart the network service after 9 min, reload the Wi-Fi
driver after 14 min, then again every 30 min – and reports how long the Wi-Fi was gone and what brought it back.
It only counts as an outage when the router misses two checks in a row; a single missed check followed by an answer
is a **short dropout**: counted, logged (`wifi_blip`), shown as "short dropouts today" in the card, never sent as a
message – after midnight the number of the previous day appears once as a silent notice. A check first pings the router; many
routers throttle pings, so when the pings get no answer it also tries a connection (DNS, web interface) – a reply,
even a refusal, means the router is there and the Wi-Fi works (`wifi_ping_quiet`, logged at most once an hour).
*System → Wi-Fi* lists the known networks and takes **fallback Wi-Fis** (e.g. a phone hotspot): if the main Wi-Fi
is gone the Pi uses a fallback and switches back when the main Wi-Fi is in range again (passwords are kept by the
system's network service, readable only by root). *Search networks in range* lists the networks the Pi can see –
tap one to take its name. The system history shows the Wi-Fi signal; a weak signal
(median below −75 dBm for 15 min) gives a notice. With a network cable the Wi-Fi is left alone.

**HAT on the pin header** (since 1.8.234): most add-on boards have no ID memory, so the Pi cannot see them by itself.
Under *System → Devices → HAT on the pin header* choose the model – so far the *Waveshare SX1262 LoRaWAN/GNSS HAT
(868 MHz, GPS)* – and press *Set up*. Hesperos DX switches on SPI and the serial port in `config.txt` (a section of its
own at the end, Pi 5: `uart0`), takes the login console off the serial port in `cmdline.txt` (both files are backed up
first as `*.hesperos-vorher`), installs `gpsd` and `chrony` and asks for one restart. Nothing is transmitted. Afterwards
the card checks, read only: pin header, LoRa chip (one register over SPI – *SX1262 responds*), GPS (fix, satellites,
6-character locator) and clock. With the GPS the Pi keeps the right time without internet; with internet, internet
time leads and the GPS stands by. **Location:** *Location from GPS* (default) or your own coordinates (`48.1234,
11.5678` or a locator); without a fix your own coordinates step in. *Send position in the advert* (repeater and room
server on the HAT, once they run there) is off by default. The exact position stays on the Pi: the dashboard shows only the 6-character
locator, the log and the diagnostics package never get it, the backup only in its encrypted part. The first fix can
take a few minutes and needs the GPS antenna with a view of the sky; the *STANDBY* switch on the Waveshare board must
be off.

**Repeater on the HAT (openHop)** (since 1.8.236): with the HAT set up, the card offers *Install openHop*. Hesperos DX
installs a fixed version – openhop_core 1.1.4 from PyPI and openhop_repeater pinned to one commit (1.1.5) from GitHub,
the other packages pinned too – into `/opt/hesperosdx-lora` and runs it as its own service `hesperosdx-lora` under its
own user (groups spi and gpio, at most 256 MB RAM). Configuration in `/etc/hesperosdx-lora/config.yaml`, readable only
by that service; data in `/var/lib/hesperosdx-lora`. Hesperos passes values only: repeater name, radio settings (taken
from the USB node – otherwise EU narrow 869.618 MHz, 62.5 kHz, SF8, CR8 – at most 22 dBm), transmit yes/no and the
position for the advert (only with *Send position in the advert*). Admin and guest password, JWT secret and the
identities are created randomly by the root helper the first time and are never shown. Web interface and API listen
on 127.0.0.1 only, so does the companion port 5000 (used by *Bot on the HAT* since 1.8.240); no RRD files, no sensors, no MQTT, no
plugins; GPS and clock stay with gpsd/chrony. openHop starts **receive-only** (`no_tx`); it transmits only after
*Allow transmitting* is ticked (question about the antenna – without an antenna the transmitter can be damaged); the
airtime is limited per sub-band (869.40–869.65 MHz 10 %, otherwise 1 %). The card shows service, RAM, write rate,
received packets, neighbours and noise, and the radio settings. The chip check now also finds out whether the chip is
selected via CE0 or GPIO21 and whether its clock needs a TCXO on DIO3 – the result goes into the configuration; it
still transmits nothing (read register, standby, read/clear errors, calibrate, TCXO voltage). Since 1.8.238 the check
drives GPIO21 itself (the SPI driver of the Pi 5 cannot switch off its own chip select), also finds the gpiochip of the
pin header (Pi 5: `pinctrl-rp1`) and shows a readable message instead of a traceback; *Check* with openHop running
stops it briefly, checks, hands the result to openHop and starts it again. Since 1.8.239 the card shows the packets *since the
start* of openHop (it counts in memory only – every restart begins at 0; neighbours are kept), the noise and the CRC
errors. openHop sends its first own advert only a full interval (10 h) after its start, and every restart begins anew;
so Hesperos sends one itself within 30 min after a start with transmitting allowed (at most once per hour, log
`lora_advert`), and *Send advert* does it by hand (at most every 5 min). The *Transmit* line shows the last advert. Log: `lora_install_started`, `lora_set`, `lora_started`, `lora_stopped`.

*Fewer writes* (since 1.8.287): Hesperos starts openHop through a small script of its own, `start_openhop.py`, beside the
installation. It leaves openHop's network traffic counter off (booked every 10 s, not used here) and stores the noise value
every 5 minutes instead of every 30 s – measured 21.5 instead of 39 MB per hour; the values on the card stay fresh. openHop's
own files are not changed. If a later version no longer fits, it starts normally without the saving; to try it without, set
`HSP_LORA_PLAIN=1` for the service. The update switches over with one restart of openHop and goes back to the old start if the
service does not stay up (log `lora_start_new`, `lora_start_old`).

*Transmit power* (since 1.8.301): 22, 20, 17, 14, 10 or 5 dBm for everything the HAT sends (repeater, bot, room server); a
change restarts openHop. Without a choice the value from openHop stays. Nodes with a power amplifier report only what their
radio chip delivers (Heltec V4: 10 dBm, about 22 at the antenna) – when taking over from one, Hesperos counts the gain, because
the HAT has no amplifier. Installations that took over before 1.8.301 set the power once by hand. Log: `lora_set`.

*Regions the repeater passes on* (since 1.8.293): openHop passes on a flood packet that carries a region only if that region is
in its table – with an empty table it drops all of them and only passes on packets without a region. The HAT card lists the
regions that repeaters nearby pass on (from the search under *Region (scope)* in the companion settings, last 14 days) and the companion's own region with a
tick box each, at most 16. A repeater that does not answer a later search keeps its last answer for these 14 days. A tick goes to openHop's local API through the root helper (`lora-region`) and applies within a
minute, without a restart. Packets without a region are passed on as before, the repeater's own adverts carry no region, and
entries blocked in openHop stay as they are. The ticks are kept in openHop's own database, not in the Hesperos backup. More
packets passed on means more airtime; openHop keeps its limit. The start script writes "last used" of a region once per hour
instead of with every packet. Log: `lora_regions`.

**Bot on the HAT** (since 1.8.240): openHop brings a companion of its own (TCP on 127.0.0.1:5000, the same frames as
on USB). With *Bot on the HAT* ticked, messages, heard nodes and the answer bot run through it instead of the companion
node on USB; a companion node on USB then rests (Hesperos no longer talks to it, the card says it can be unplugged),
repeaters and room servers on USB stay as they are. The mesh card shows *on the HAT*; sending waits until openHop has
actually transmitted (its random delay, up to 5 s for floods), so Hesperos waits up to 15 s for the answer. Radio
profiles from the mesh card go to openHop (it restarts). The bot can only transmit with *Allow transmitting*.
*Take over from the USB node* (once, with a question) copies what the USB node knows into the companion on the HAT:
its identity (private key – only if the node firmware hands it out; the usual builds do), all channels on the same
slots including private ones with their keys, all contacts exactly as they are (with their path), name, position,
behaviour settings, region and the path ID size. The key goes to the root helper on stdin only and into the openHop
configuration (readable by the service only); nothing secret goes into the log, the dashboard or a backup – the log
gets counts only (`hat_clone`). Afterwards the USB node gets a new random key, so two devices never share one
identity; if its firmware refuses that, the HAT gets a new identity instead. If the firmware does not hand out the key,
the bot on the HAT keeps its own identity and the rest is still copied. If writing breaks off, *Continue taking over*
carries on without reading the USB node again. Log: `lora_bot`, `hat_clone_started`, `hat_clone`, `hat_clone_failed`,
`mesh_usb_parked`, `mesh_identity_new`. Since 1.8.241 requests to other nodes through the HAT (status, telemetry,
neighbours, login …) wait up to 15 s as well – openHop answers only after it has transmitted.

**Room server on the HAT** (since 1.8.241): with the bot running on the HAT and exactly one room server on USB, the HAT
card offers *Take over the room server from USB*. You type a new **admin password** (1–15 characters, no spaces; the
admin password of the USB room server cannot be read out). Hesperos reads the room server's private key over the
serial console (the firmware hands it out there only), its name, position, guest password, *read-only* setting and
advert intervals, and writes them as a room server into the openHop configuration (readable by the service only; key
and passwords go to the root helper on stdin and are never shown or logged). The old posts stay on the USB device –
the firmware has no command to read them out. Then the room server on USB gets a new random key and restarts (unplug
it afterwards); if its firmware refuses, the room on the HAT gets a new identity instead. openHop restarts, the bot adds
the room as a contact and logs in once with the admin password – from then on it is in the room's access list and logs
in every 6 h without a password (refused: next try after 6 h, every login is a packet on the mesh). If the room and the
repeater would get the same one-byte ID (openHop refuses to start then), the repeater gets a new identity. *Change admin
password* and *Log the bot in again* work with the same field. Not taken over: the room's default region (openHop has
one region for everything) and a separate read-only password of newer firmware. Log: `hat_room_clone_started`,
`hat_room_clone`, `hat_room_clone_failed`, `hat_room_password`, `hat_room_login`.

Since 1.8.249 the room on the HAT has **its own card under Reception → MeshCore** (*Room server on the HAT · name*, also
without any server on USB); the HAT card then only says where to find it. Tab *Notice board*: the posts the room server
itself keeps in openHop (time, author, text; new ones highlighted, the server's own posts marked *Server*), number of
members and active ones, plus the older posts from the USB room that are still in the Pi's list (greyed out – they
stay on the USB device). *Post as the server* (1–151 bytes) goes to all members – openHop sends it under the room's own
key, so it needs *Allow transmitting*. *🧹 Tidy up* deletes selected posts or all of them **on the room server**
(members who already have a post keep it) and the older ones from the Pi's list. *Report new posts* and the login line
with *Log the bot in again* work as on USB. Tab *Members* (since 1.8.259, only to look at): every node in the room's
access list or in its board sync – name (if heard, otherwise *unknown*), key prefix, role (guest, read only, read and
write, admin), last login and last activity, open posts and delivery failures, the Pi's own bot marked *this Pi (bot)*,
nodes that never logged in greyed out; read through the root helper only while the tab is open (key prefix only, never
the full key). Who may log in is managed in the room server's own user administration. Tab *⚙ Settings*: name, guest password (set or remove, never shown),
read-only guests without password, flood and direct advert intervals, new admin password – each saved into the openHop
configuration through the root helper, so openHop restarts (asked first; repeater and room are off the air for about
half a minute). *Send advert now* (since 1.8.302) sends one flood advert at once, without a restart, at most every 10 min
together with `!smar`; like the room's own adverts it carries no region (log `hat_room_advert`). Position and *Send position
in the advert* stay in the HAT card. The board is read through the root
helper from openHop's local API (127.0.0.1 only, members only by key prefix, no passwords) – only while the card is
open, at most every 30 s. Log: `hat_room_posted` (length only), `hat_room_deleted`, `hat_room_set` (names of the
changed settings, never a password).

**USB Wi-Fi stick** (since 1.8.101), e.g. one with a better antenna: *System → Devices & network → Wi-Fi* lists
the internal Wi-Fi and the stick (model, driver, network, signal – no MAC address) and offers *Which adapter to
use*: **both** (as before, NetworkManager decides), **prefer the Wi-Fi stick** (internal without stick) or **internal
Wi-Fi** (stick not used). The health check applies it every minute: only once the chosen adapter is on the network
and the router answers is the other one parked (disconnected, no auto-connect); if the chosen one does not get on
the network within 3 min, the other one is released again (with a notice) and the chosen one is tried again every
5 min; an unplugged stick releases everything. The Pi is never left without network by this setting. The IP address
may change when switching – `hesperosdx.local` follows. The saved Wi-Fi networks apply to both adapters; reloading
the internal Wi-Fi driver is skipped while the stick is in use.

**Several Hesperos-DX-Stationen:** *Settings → Station → Name of this station* (default "Hesperos DX") appears in mail (subject
and sender) and push, in the browser tab and header, as the WSJT-X/OpenHamClock id and in the PSK Reporter
antenna info – and becomes the Pi's host name in the network: "Hesperos-AFGN" → `http://hesperos-afgn.local:8080`.
Without a name of its own the Pi is `http://hesperosdx.local:8080` (until 1.8.15 `hamscanpi.local`; the update
switches without a transition and shows the new address in its log and as a notice).

**Taking the Pi elsewhere:** the dashboard (8080) and the rescue page (8081) listen on all interfaces, so in another
network it is reachable at the address it gets by DHCP – and, without a station name of its own, as
**`http://hesperosdx.local:8080`**: the service
`hesperosdx-mdns` announces that name via avahi with the current address, whatever the Pi's host name is (the host
name itself is not changed; if another device already uses the name, this Pi stays reachable as
`<hostname>.local` and a notice says so). Windows 10/11, macOS, iOS and Linux resolve `.local` names; Android
does not reliably – use the IP address there (it is in the push message). In a **different network** (other
gateway) the dashboard asks on the next visit, until answered, whether the locator is still right ("Still right" /
"Save").
When the IP address or the network changes (judged by the gateway and its hardware address, confirmed by two checks
a minute apart), Hesperos DX shows a notice "New network: <IP>" / "New IP address: <IP>" with the links and sends it
by mail/push (event "New network / new IP address", on by default; without internet it is sent as soon as there is
one). In a different network it also asks whether the locator still fits. Note: trusted networks of the access
protection do not apply in a foreign network (the password is asked), and guest networks with client isolation
can block access from other devices.

**When something hangs:** the web server checks itself every 30 s and the scheduler reports every 10 s to
systemd's watchdog – if one of them stops responding for 3 or 5 minutes, systemd restarts it (shown as a notice).
Memory limits per service (web 500 MB, scheduler with scans and analysis 750 MB) make an outlier hit only its
own service instead of the whole Pi – but only if the kernel's memory controller is on; Raspberry Pi OS switches it
off (the firmware puts `cgroup_disable=memory` into the kernel command line). Since 1.8.201 the update switches it on
by appending `cgroup_enable=memory` to `/boot/firmware/cmdline.txt` – only if it is off, only to the single line that
contains `root=`, with a copy `cmdline.txt.hesperosdx-bak` of the first version next to it; to undo, remove the word
again. It takes effect after the next reboot, which the Pi does at night by itself (notice *Restart needed*). Besides
the RAM limit the web server and the scheduler get a swap limit of 250 MB – otherwise a service would simply keep
swapping at its limit. *System → Status* shows *Memory limits of the services: on / after restart / off*; if a service
hits its limit, the notice names it (once per kill since 1.8.205 – before, the same kill could be reported every
minute for up to ten minutes), the service restarts by itself and the rest of the Pi keeps running; the
diagnostics contain `memcg.json` (memory, swap and kills per service) and, since 1.8.205, the sizes of the log files
and databases in `info.txt`. Since 1.8.198 the web
server and the scheduler hand freed memory back to the system after every Live decoder run and once a minute
(`malloc_trim`; without it memory piled up unused in the allocator of the many threads and was swapped out – the web
server once grew to 1.1 GB during a continuous watch with the SSTV decoder), and *System → Hesperos DX* shows the
swapped-out part of each process. Since 1.8.212 Live decoders also stop when a Live session ends by itself
(browser closed, stick pulled) – before, each such session left a decoder with its buffers in the web server. For
audio dropouts in Live, the log entry `live_gap` names since 1.8.213 where each thread was during the dropout and the
system load. Since 1.8.217 Live demodulates the stick data in 100 ms blocks instead of 20 ms (the audio went to the
browser every 100 ms anyway): about 45 % less computing time for Live, while level, squelch and automatic volume still
act in 20 ms steps. *System → Services* shows the services and restarts them or the Pi, and since 1.8.256
*Shut down Pi* switches the Pi off after a confirmation (refused while the radio is transmitting or the SSTV automatic
mode runs; afterwards the Pi is off and only comes back on at the Pi itself – power supply out and in, or the power
button of a Pi 5 –, the next start counts as planned, so no hold after a power cut, and the notice says it was shut
down from the dashboard; log `shutdown_requested`; since 1.8.258 also on the rescue page, there refused while the
radio is transmitting, and the notice then says "shut down from the rescue page"); if the
dashboard itself does not answer, the **rescue page** on port 8081 (`http://<pi>:8081`, a separate tiny service,
same password) does the same and shows memory and the latest log lines. Restarting needs root: the update
installs `/etc/sudoers.d/hesperosdx`, which allows exactly `systemctl --no-block restart hesperosdx-web |
hesperosdx-scheduler | hesperosdx-rescue`, `systemctl reboot` and `systemctl poweroff` plus the root helpers `hesperosdx-net` (Wi-Fi,
host name), `hesperosdx-store` (USB stick, network share), `hesperosdx-sys` (system updates) and `hesperosdx-hat`
(HAT on the pin header) in
`/usr/local/sbin` – nothing else (checked with `visudo` first; the helpers belong to root and check their input).
*Download diagnostics* (dashboard or rescue page, or `python3 bin/diag.py`) packs logs (including the output of
the scan runs and the scheduler), kernel and service messages of the last 2 days, the system history, which
processes hold the scan locks, and the settings without credentials into one file. The scan, pass and scheduler logs
(`log/scan-cycle.log`, `log/satellite.log`, `log/scheduler.log`) become `<name>.1.log` at 5 MB since 1.8.204, so
one old version is kept; since 1.8.216 this is also checked when the web server starts and every 15 minutes, not
only before the next scan. Since 1.8.203 MAC addresses
(also the part of IPv6 addresses formed from them) and Wi-Fi names are replaced in every text file of the package by
placeholders that stay the same per address or name (`‹MAC 1›`, `‹WLAN 1›` …) – the kernel and system log name them
(Wi-Fi driver, Bluetooth, NetworkManager), and the package leaves the Pi. It also contains
`io_files.txt` – which file was written how often since the web server started (counted via inotify, costs
practically nothing) – and `webapp_mem.txt`, what the web server holds in memory (by library, loaded packages,
Python objects) – and since 1.8.183 `io_threads.txt`, the bytes written per thread of the web server.
**Write load and card health** (since 1.8.192): *System → State* shows what was written to the system drive in 24 h,
the total since recording began (kept per day for two years, with the last 30 days as bars and as a multiple of the
card size) and a tile for the memory card (name, size, date of manufacture, errors counted by the ext4 file system,
and the wear level where the card reports it – eMMC does, ordinary SD cards do not). The system history has a curve
*written to the system drive (MB per hour)*. A notice comes when the file system counts new errors or the card
reports wear; card errors in the kernel log were already reported before.
To spare the SD card, the system history is collected in RAM and written to `data/sysmon.db`
every 10 minutes, the health check's "alive" stamp is saved every 10 minutes (instead of every minute), and
unchanged notices are not rewritten. Since 1.8.28 files are written only when their content changes (driver
cache `data/sdr_tools.json`, mDNS and health state, scan progress), the WSJT-X output state lives in RAM, the
stall watch writes only on a real stall, and the web server keeps one idle connection to `data/scanner.db` open,
so SQLite no longer creates and deletes `scanner.db-wal`/`-shm` with every short query (since 1.8.283 also for
`beacons.db`).
Since 1.8.134/1.8.135 the web server logs only failed requests (status 400 and up) to the journal, the view
profile and the scan-duration estimate are written only when they change, the Wi-Fi self-repair no longer lists
the saved connections every minute through `sudo`, and the progress of scans and passes (`runtime_status.json`)
lives in the RAM folder (`/dev/shm`) – it means nothing after a restart. Since 1.8.136 callsigns heard in Live
are written to the station list once a minute in one go, and the frequent writers of `scanner.db` use
`synchronous=NORMAL` (in WAL mode the card is only forced to write at a checkpoint). Since 1.8.139 FT8/FT4 hits keep
no I/Q recording: the raw data of the cycle stay in the RAM folder until the evaluation has made the spectrum image,
then they are deleted – the hit shows the decoded messages and the spectrum image, without audio. Since 1.8.140 hits
of narrow modes (CW, SSB, beacons, digital, WSPR, SSTV, carriers) keep only a 12 kHz slice around the hit (a quarter
of the former 48 kHz); every hit recording is made in the RAM folder first and written to the card once, finished.
Since 1.8.142 the I/Q recording is the only file of a hit: spectrum and audio are computed from it when you look or
listen (the spectrum is cached in RAM), the decoders work on audio in memory. Since 1.8.170 this also holds for FM/AM
hits (VHF/UHF, 10 m/11 m FM): no `_FM.wav`/`_AM.wav` is written ahead any more; APRS/POCSAG are decoded in memory.
If a requested scan cannot start because the receiver or a run is still busy, the scan box says so with the
process holding the lock (`scan_start_rejected` in the log; `python3 bin/lockinfo.py` shows it any time); a
request that has not started after 3 minutes is reset, so the dashboard never stays at "Scan requested 0 %".

**Band plan by country:** *Settings → Station → Country / band plan* selects the band plan used for scanning and
classifying hits. **Germany (IARU Region 1)** is the default and unchanged. **Austria**, **Switzerland** and the **United Kingdom** (Region 1) and **Canada** (Region 2) are
available as well (Freenet only in Germany, no 4 m in Austria, UK 4 m 70.0–70.5 MHz, UK 60 m allocations and CB
27/81, Canada like the US without MURS and with 70 cm 430–450 MHz). For the US and Canada FM broadcast uses
**RBDS** (North American programme types, station call sign from the PI code). **USA (IARU Region 2)** follows the
ARRL band plan: 160–10 m with US edges (80 m to 4.0, 40 m to 7.3 MHz), the 60 m channels and the 5351.5–5366.5 kHz
segment, 6 m to 54 MHz, 2 m to 148 MHz with APRS on 144.390, simplex 146.520 and repeaters with −600/+600 kHz,
1.25 m, 70 cm 420–450 MHz with ±5 MHz repeaters, 33 cm, 23 cm repeaters, FRS/GMRS, MURS, NOAA Weather Radio,
ISM 915 MHz, FM broadcast 87.9–107.9 MHz, and the airband as a normal band. The locator suggests a country. The
profile is a data file (`bandplans/us.json`, overlay over `config/scanner.json`, which stays unchanged); more
countries can be added the same way – pull requests welcome.

**Shortwave without a PMSDR:** sticks with direct sampling on the Q branch (Nooelec NESDR SMArt v5, RTL-SDR
Blog V3) also receive 100 kHz – 28.8 MHz. Hesperos DX recognises them (*System → Devices*: "HF via direct
sampling"), switches direct sampling on below 24 MHz (Live and scan; the driver's syntax `-D` / `-D 2` /
`-E direct2` is detected automatically), receives 12, 11 and 10 m through the tuner with the stick's gain (in the scan since
1.8.280 – before by direct sampling too, which ends at 28.8 MHz, so the upper half of 10 m with FM and satellites was missing)
and then offers the HF bands for the stick as well (FM on CB and 10 m counts as one hit per channel) – the same voice,
FT8/FT4, CW/RTTY and SSTV detection as with the PMSDR. There is no gain control in direct sampling (in Live the gain
field stays in place, greyed out as *n/a (HF)*, since 1.8.197), and an HF antenna
(long wire, dipole) has to be connected to the stick. The RTL-SDR Blog V4/V4L does not use direct sampling: it has a built-in upconverter and needs the newer driver (see *Which stick?*).
An overload here cannot be turned down: the status line says so since 1.8.224 (*attenuator in front or more distance
to the transmitter* instead of *reduce gain*) – the distortion arises in the converter, software cannot remove it.
If more than 10 % of the values stay at the limit for more than 5 s (in any band), a notice appears once
(*Stick input heavily overloaded*, at most once an hour, no push; log `live_overload`) – usually your own transmitter
is too close, and a signal that strong can damage the stick's input. It goes away after 10 minutes without heavy
overload or when Live stops.

## Installation

**You need:** a Raspberry Pi 4 or 5 (a Pi 3 works, but slowly) with **Raspberry Pi OS Lite, 64 bit** (Debian 12
"bookworm" or 13 "trixie"; a desktop is not needed), a user with sudo rights (the one created in Raspberry Pi
Imager), network (cable recommended, Wi-Fi works) and an RTL-SDR stick. Set user, password, Wi-Fi and SSH in the
Imager before writing the card, then log in by SSH.

**The easy way – one command** (since 1.8.99):
```bash
curl -fsSL https://raw.githubusercontent.com/do1gmt/hesperos-dx/main/get.sh -o get.sh && bash get.sh
```
`get.sh` first checks that everything fits – system, 64 bit, memory, at least 2 GB free, internet, whether an
RTL-SDR stick is plugged in – and stops with a plain explanation if something is missing. Then it asks only with
numbers to choose from: language, whether to update Raspberry Pi OS first (recommended on a fresh system), and the
port (8080, 8090, 8000 or 8888 – ports in use are marked). It installs git if needed, fetches Hesperos DX into
`~/HesperosDX` and runs `./install.sh`. If Hesperos DX is already there, it offers to bring it up to date or to set
the system up again (settings and data stay). Without questions: `bash get.sh --yes --lang de`.

**By hand** (same result):
```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git
git clone https://github.com/do1gmt/hesperos-dx.git HesperosDX
cd HesperosDX
./install.sh            # asks once for the language (Deutsch / English); ./install.sh --lang de asks nothing
                        # another port: ./install.sh --port 8090 (the rescue page uses port + 1)
```
The installer asks only for the language – messages and the dashboard are set to it – and takes a few minutes.
Everything it sets up on the system is in `bin/setup_system.sh`, which runs again on every update. It
- installs the Debian packages: Python with numpy, scipy, matplotlib, Pillow, soundfile, sgp4; `rtl-sdr` (programs
  and USB access for the stick – **no separate driver is needed**), `multimon-ng` (APRS, POCSAG), sqlite3,
  alsa-utils, avahi (name in the network), build tools, `iw`, cifs-utils/ntfs-3g (backup to a share or stick) and
  `rclone` (backup to a server or cloud);
- blacklists the DVB-T TV driver of the kernel that would otherwise grab the stick;
- builds **ft8_lib** for FT8/FT4 (shortwave, 6 m, 2 m, 70 cm) in `~/ft8_lib`;
- creates `config/scanner.json` and `config/web_settings.json`;
- gives the stick access rights (udev rule `/etc/udev/rules.d/20-hesperosdx-rtlsdr.rules` – without it `rtl_sdr`
  reports `usb_open error -3`);
- installs the services `hesperosdx-web` (dashboard, port 8080), `hesperosdx-scheduler` (scans, satellite passes),
  `hesperosdx-rescue` (rescue page, port 8081), `hesperosdx-mdns` (name `hesperosdx.local`) and `hesperosdx-update`
  (the update button);
- adds a sudo rule for exactly the dashboard buttons (restart services, start the update, reboot), keeps the
  system journal across reboots (max. 64 MB) and switches Wi-Fi power saving off (otherwise Live stutters over
  Wi-Fi).

For the PMSDR the set-up builds its control program from the bundled source (GPL-3) and sets up its service with
hotplug – plug in the PMSDR and it is ready (see [docs/pmsdr.md](docs/pmsdr.md)).

**The stick:** if the old TV driver holds a stick that was already plugged in, the installer releases it; only if
that fails does it ask you to re-plug the stick (or reboot). At the end it checks that the dashboard answers and
shows its address – or says that it does not answer yet and where to look.

**Open the dashboard:** `http://hesperosdx.local:8080/` or `http://<IP-of-the-Pi>:8080/` (Android phones often do
not resolve `.local` – use the IP there; `hostname -I` on the Pi shows it). Then, all in the dashboard:
- *Settings → Station*: locator, callsign, country/band plan (language: *Settings → Access & view*);
- *Settings → Access & view → Access protection*: a password (recommended – without it everyone in your network can use it);
- *System → Devices*: with a single stick nothing to do (it is used right away); with several, make one the
  **main stick** (it is recognised by its serial number);
- *Settings → Alerts → Notifications*: mail or push, if wanted;
- choose bands and satellites on the *Scan* page and start a scan.

**Check the installation** (optional): `bash devtools/selftest.sh` runs more than 150 checks against simulated signals
in a temporary copy – your installation is not touched. Everything it needs is installed or bundled.

**Updates** come from GitHub: *System → Status → "Update now"* in the dashboard, or `bin/update.sh` by SSH. Both
wait until no scan and no satellite pass is running, pull the new version (`git pull`), run `bin/setup_system.sh`
(new packages, services, rules, configuration) and restart the services; the output is shown in the dashboard and
kept in `log/update.log`. Settings, data and recordings stay. The dashboard checks GitHub once a day and shows
when a new version is out (with mail/push per the notification rules – not when you found it yourself with "Check for a new version"). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

**System updates (Raspberry Pi OS)** without SSH: *System → System updates*. Once a week Hesperos DX fetches the
package lists and shows what is pending (with a quiet notice); *Check now* does it at once. Nothing is installed
by itself – only with *Update system*. It starts as soon as no scan is running and no satellite pass is due in the
next 20 minutes, runs as its own systemd job (`hesperosdx-sysupgrade`, survives a restart of the dashboard):
free-space check, `dpkg --configure -a`, `apt-get full-upgrade` without questions (configuration files you changed
stay – `--force-confold`), `autoremove`, `clean`. New scans pause while it runs (passes keep running); progress and
the log are shown in the card (`/var/log/hesperosdx-sysupgrade.log`). If kernel, firmware, C library or systemd were
updated, the Pi restarts **at night** at the chosen hour (default 04:00 Pi local time) – only when no scan or pass
is running or due within 20 minutes and nobody listens to Live in the browser (a continuous watch resumes after the
restart by itself), otherwise the next night. The automatic restart can be switched off; *Restart now* always works.
"Restart needed" appears right after the update (red frame in the card, notice ⚠ in the header) and already before
installing when kernel or firmware are among the packages. Hesperos DX also notices a newer kernel installed in
another way (e.g. `apt` via SSH): then it says so too, but leaves the restart to you (*Restart now*).

*Updating an older installation for the first time this way* (before 1.7.76 `bin/update.sh` did not set up the
system yet): `cd ~/hamscanpi && git pull && bin/update.sh` (since 1.8.17 the folder is `~/HesperosDX`) – from then on the button works.

*Maintainers* publish a version from a PC with git and a GitHub SSH key: `bash hesperos-publish.sh` (built with
`devtools/build_publish.sh`) clones or updates a working copy next to it, brings in the new version, commits, tags
`v<version>` and pushes; nothing personal can get into the repository (checked before the commit). By default the
file carries only the changes since the version on GitHub (usually a few KB): it checks that GitHub is still at
that version, applies the changes and compares the result with a checksum of the intended state – if anything
differs nothing is published. `FULL=1` builds a file with the whole project that fits any state. Screenshots are
shrunk with `devtools/shrink_screenshots.sh` before they go in (git keeps every version of an image for good).

### Files

| Path | Content |
|---|---|
| `get.sh`, `install.sh` | installer for a fresh Pi (checks, choices, fetch) and the set-up it runs |
| `config/scanner.default.json` | default band plan and receiver settings (copied to `config/scanner.json` on first start) |
| `config/scanner.json` | your local copy – PPM correction, gain, sound card, `allow_restricted_bands`; HF receiver name and antenna are set under *System → Devices* (stored here as `device_labels`/`antennas`), the antenna of each RTL stick in its device entry |
| `config/web_settings.json` | dashboard settings, locator, mail account (**contains your SMTP password, never commit it**) |
| `config/auth.json` | dashboard password (hashed) and trusted networks – never committed |
| `data/`, `recordings/`, `reports/`, `log/` | database, I/Q recordings, images and decodes, logs |

## SD card or SSD

Hesperos DX itself runs the same on both – same paths, same behaviour. The difference is wear, speed and power.

Hesperos DX runs around the clock and writes recordings, its database, the system history and logs.
*System → Status* shows how much was written to the system drive in the last 24 hours (and the daily
average), whether it is an SD card, USB drive or NVMe SSD, and where the swap lives.

| | SD card | SSD (USB) |
|---|---|---|
| Wear from continuous writing | the weak point – a normal card lasts roughly 1–3 years of 24/7 use, *endurance* cards (dashcam grade) much longer | many times more durable |
| Speed (database, evaluation, hit list, boot) | adequate | noticeably faster |
| Power loss | often loses its file system | usually survives better |
| Power draw | none extra | extra from the Pi's USB – with RTL stick, PMSDR and sound card use the official 5.1 V/3 A supply or a powered adapter/hub; *System → Status* reports undervoltage |
| Radio interference | none | USB 3 radiates broadband noise: SSD on a blue USB 3 port with a short, well-shielded cable, RTL stick on a black USB 2 port with an extension, as far away as possible – then check the noise floor in *Live* |

A few hundred MB written per day is fine for a good card for years; several GB per day make an SSD
worthwhile.

Most of the writing comes from **satellite passes**: during a pass each FM channel writes its I/Q and audio to
the card (evaluated and deleted afterwards). Since 1.7.95 these files are 16-bit instead of 32-bit float – half
the amount – and the level meter and heartbeat files that change every second live in RAM (`/dev/shm`). Many
passes per day (every satellite enabled) still add up; switch off satellites you do not need under *Settings →
Satellites*. The diagnostics download (*System → Services*) contains `io.txt`: what was written in 10 seconds,
per Hesperos DX process, and whether `/tmp` lives in RAM or on the card. Since 1.8.159 `io_all.txt` adds the
same for **all** processes of the system (journald, NetworkManager, …) via the root helper – what they wrote in
10 seconds (measured at the same time as `io.txt`) and since they started (≈ per day); only program name and PID, no command lines. It needs the helper
from 1.8.159 (installed by the update). `journal_top.txt` (since 1.8.162) shows which programs write how much
into the system journal in the last hour – message texts only as masked patterns from systemd, sudo, logind and cron. `db_writes.txt` (since 1.8.168) counts
writing database commands and commits per table and program place (web server and scheduler, counters only).

### Swap

Raspberry Pi OS Trixie already uses **zram** (swap compressed in RAM) – nothing is swapped to the card:

```
swapon --show            # /dev/zram0 only? Then zram is active – nothing to do.
```

On older systems with a swap file on the card, install zram with the swap file kept as a low-priority reserve
(only written when zram is full):

```
sudo apt install -y zram-tools
printf 'ALGO=zstd\nPERCENT=50\nPRIORITY=100\n' | sudo tee /etc/default/zramswap
sudo systemctl restart zramswap
swapon --show            # /dev/zram0 with priority 100, the swap file below it
```

If zram is full and there is no reserve, the kernel has to end a process – the system history shows the
largest process per minute to find the cause.

### Backup and restore

*System → Backup* downloads everything important as one file. Settings (with view profiles, antennas, sticks) are
always included; ticks add the rest, each with its current size:

| Tick | Contains | Default |
|---|---|---|
| **Data** | hits, stations, MeshCore, FM stations, interference lines, system history; the decodes of every hit, SSTV images, your SSTV events, the list of images sent to your website, an EiBi file you uploaded yourself | on |
| **Images** | images from Live, satellite images (LRPT) and pass waterfalls | on |
| **★ hits** | audio and I/Q of ★-protected hits and the Live recordings | on |
| **Recordings** | all other audio and I/Q – can be large | off |
| **Spectra** | spectrum images of the hits and whatever else is in `reports/` | off |

Left out on purpose: lock and pending files, the stop after a power cut, afu.tools caches (fetched again) and the
line-of-sight result (it reveals your exact location). The automatic backup has the same ticks; the former choice
(*settings / + data / + recordings*) is taken over. The automatic backup runs in a thread of its own (since 1.8.191), so the scheduler keeps reporting to
systemd's watchdog while it uploads. The databases are copied consistently even while a scan is
writing. Since 1.8.188 that copy goes into RAM if it needs at most 40 % of the free memory, otherwise onto the backup
USB stick if it is mounted, and only then onto the SD card as before – the log line of every backup says where. Since
1.8.204 RAM is used only if the copy also fits under the memory limit of the service doing the backup (scheduler or
web server) with 150 MB to spare: files in the RAM folder count towards that limit.
**Credentials** (mail password, Telegram/ntfy token, website application password, dashboard password) are
never stored in plain text. By default they are left out; on request they go in **encrypted** (`secrets.enc`,
AES-256 via openssl with PBKDF2) with a password of your own, set under *Credentials in the backup* – at your own
risk: whoever has the file and the password has the credentials. The password is kept only on the Pi
(`config/.backup_key`, readable by the user only) and is in no backup, so keep it safe – without it everything
except the credentials can still be restored. When restoring, the card asks for it; left empty (or for a backup
without credentials) the credentials currently on the Pi are kept. Until 1.8.21 automatic backups could contain
them in plain text; that setting is switched to "without" once (with a notice). To restore, upload the file in the same card: Hesperos DX shows what is in it, restores as soon as
no scan or pass is running, moves the current settings and data to `restore-previous/<time>/` first, adds
recordings (never deletes them) and restarts its services.

**Where to back up:** under *Where to back up* in the same card, plugged-in USB sticks and USB drives are listed
(FAT32, exFAT, NTFS, ext4 – nothing is ever formatted, the system card is never offered). *Use for backups* mounts
the drive at `/mnt/hesperosdx-usb` and remembers it by its UUID: unplugged and plugged in again – also after a
reboot – it is mounted again within a minute. Pulled out without *Eject* (e.g. to rename it on the PC), the dead
mount is released and the stick is mounted afresh when it comes back – also under a new device name; a backup that
hits a read/write error remounts it once and tries again. *Eject* unmounts it cleanly; it stays out until it has
been unplugged. A **network share** (NAS, FRITZ!Box with USB storage, Windows share) is entered as
`//host/share` with user and password and mounted at `/mnt/hesperosdx-nas` (SMB 2 or newer, package cifs-utils);
if it drops out, it is mounted again every 10 min. The password is stored only in `/etc/hesperosdx/nas.cred`
(root only) – not in the settings, not in backups. Backups go to `HesperosDX-Sicherungen/<host name>/` (until 1.8.17 `HamScanPi-Sicherungen` – still read, the own folder moves over by itself) on the
target, so several Hesperos-DX-Stationen can share one stick or share. Renaming the station takes its folder along
(done later if the target is not reachable at that moment). Backups found there (also those of another Pi, e.g.
when moving to a new one) can be checked and restored directly from the list.

**Server / Cloud** (since 1.8.94): FTP, FTPS (FTP with TLS), SFTP (SSH) or Nextcloud (WebDAV), via `rclone`
(installed by the update). Choose the type, enter address, port (fixed list), user, password and folder; *Check and
use* creates the folder, writes a small test file and deletes it again – only then is the target taken. *Check
connection* repeats this test later. The backup is streamed straight to the server (`rclone rcat`, first as
`….uploading`, renamed when complete; Nextcloud forbids `.part` names) – nothing is written to the SD card. Nextcloud
(since 1.8.189) is streamed too: rclone talks to it as ownCloud WebDAV, which needs no size in advance. If the server
refuses that (some limit a single upload), the same backup is made again right away the old way, and for this target
it stays that way (since 1.8.191; another target gets a new try – `data/backup_stream.json`; the log says so). The old way: with the Nextcloud setting rclone
cannot stream to WebDAV without knowing the size and keeps the whole backup in a temporary file first. That file goes onto the
backup USB stick if there is one (since 1.8.183 also when the target is Server / Cloud: the stick chosen earlier is
mounted for the backup and unmounted afterwards, unless it was ejected), otherwise onto the SD card (`data/.rclone-spool`, deleted after the
upload) – never into `/tmp`, which lives in RAM on the Pi. If there is not enough room for the backup plus 200 MB,
the backup stops before it starts and says so. While a
backup goes through this temporary file, rclone counts the bytes twice (into the file, then up). The progress
display corrects this and shows the real size of the backup. Old backups beyond *keep* are deleted on the
server, the list on the dashboard is refreshed at most every 10 minutes, and a backup from the server is fetched
and checked with *Check …* like one from a stick. *Don't check certificate* (FTPS, Nextcloud) is for a FRITZ!Box
or an own server with a self-signed certificate; for Nextcloud an app password (Settings → Security) is
recommended. Only the credentials are protected: the password is stored obscured in `config/.remote_backup.conf`
(readable only by the Hesperos DX user), never in the settings, never in the log, never sent back to the browser
and not included in backups – after a fresh install it has to be entered once more. The backup itself is not
encrypted; plain FTP sends everything unencrypted and is meant for the home network only.

**Automatic backup:** daily or weekly at a chosen hour to the chosen target (stick, share or server), keeping the last N files. A folder
can also be entered by hand (advanced). A target on the SD card itself is refused – it would not help if the
card fails. A failed backup becomes a notice.

From the command line, e.g. after losing the card (fresh install, then):

```
python3 bin/backup.py create --parts data,images,protected   # or --scope settings|data|all, --secrets none|encrypted, -o file
python3 bin/backup.py info hesperosdx-backup-….tar.gz
python3 bin/backup.py restore hesperosdx-backup-….tar.gz   # --password: also the encrypted credentials
sudo systemctl restart hesperosdx-scheduler hesperosdx-web
```

**Test check of the backup** (since 1.8.211): once a month, shortly after the night backup, Hesperos DX fetches the
newest backup back from its target (from a server as a stream, nothing on the SD card) and checks it without
restoring anything: every file readable, manifest and number of files, databases intact (SQLite quick check, number
of hits and station entries), encrypted credentials readable with the stored password. The result appears in the
backup card and the log; an error raises a notice, an unreachable target is simply tried again the next day.
*Check now as a test* runs it at once.

### Moving to an SSD

Boot the **whole system** from the SSD (Raspberry Pi 4 and 5 can do this directly) rather than putting only
Hesperos DX on it – then logs and everything else live on the SSD too, and the services never start before
their drive is mounted.

1. Write Raspberry Pi OS to the SSD with the Raspberry Pi Imager (same user name as before, e.g. `gmt`).
2. Shut the Pi down, remove the SD card, connect the SSD to a blue USB 3 port and boot.
3. Install Hesperos DX as described under *Installation* (`install.sh`).
4. Stop the services and copy your data from the old card (in a USB card reader, here mounted at `/media/$USER/rootfs`):
   ```
   sudo systemctl stop hesperosdx-scheduler hesperosdx-web
   OLD=/media/$USER/rootfs/home/$USER/HesperosDX     # before 1.8.17: …/hamscanpi
   cp -a $OLD/config/. ~/HesperosDX/config/       # settings, band plan, passwords, Telegram
   cp -a $OLD/data/. ~/HesperosDX/data/           # database, stick register, history, satellite results
   cp -a $OLD/recordings $OLD/reports ~/HesperosDX/   # only if you want to keep the old hits
   sudo systemctl start hesperosdx-scheduler hesperosdx-web
   ```
5. Check *System → Devices* (main stick still recognised by its serial number) and *System → Status*
   (drive now "USB drive").

Keep the old card as an emergency spare – put it back in and the Pi starts as before.

## Times: UTC or local time

*Settings → Access & view → Operation & view → Times*: **UTC** (default, the radio standard) or the **local time of the Pi**. It applies
everywhere – dashboard, notices, mail, Telegram, the website – and every time carries its label (UTC, CET/MEZ,
CEST/MESZ …); the clock top right always shows both. Internally everything is stored in UTC. Schedules keep the
time zone they were entered in (a weekly net at 19:00 local time stays at 19:00 across the change to summer
time) and are shown converted. Times burnt into images (waterfalls) stay UTC and are labelled so.

## SSTV images on your website

Every SSTV image (satellite, HF, Live) can go to your own WordPress site with all details on satellite, pass,
reception, station and Pi – shown there as a gallery (grouped by day, source or pass, adjustable in WordPress)
with a lightbox. Older or rejected images can be sent by hand with *↑ Auf Webseite* in the hit card. The WordPress plugin is in
`share/wordpress/` (download it in *Settings → Services & sharing → Website (WordPress)*, called *SSTV export* before 1.8.248); set-up, what is sent and how to adapt the look:
[docs/wordpress.md](docs/wordpress.md). Since 1.8.252 (gallery 1.6.0) the **callsign of the other station** that you
enter for the listeners log is shown large below or above the image (chosen in WordPress); entered, changed or removed
after the upload, the Pi sends it afterwards.

**Beacons on your website (since 1.8.246):** a second plugin, **Hesperos DX Baken** (`share/wordpress/hesperosdx-baken/`,
download it in the same place), shows the beacon monitor as a monthly matrix: the NCDXF/IARU beacons × bands and a
table of the pool beacons, mean of the daily means in dB above the noise and how often heard, coloured by strength;
tapping a beacon opens per band mean, best value, how often heard, when last heard, the last 24 hours, the hour profile (UTC) and the
daily means (*▲ collapse* or tapping the beacon again closes them); a month selector, *↓ Month as CSV* and *↓ Day table*. Shortcode
`[hesperos_baken]` with `baken="alle|ncdxf|pool"`, `monat="YYYY-MM"`, `station="…"`. The look is taken from the
theme (since plugin 1.1.0: the width of the theme's content area even without a content frame, a header bar with
station, time, month selector and CSV button, the NCDXF matrix and the other beacons in two boxes side by side when
there is room, compact tables with equal band columns, strength colours from the theme colour `--accent`/`--green`;
CSS variables `--hsp-bcn-…`, plugin CSS can be switched off, template can be copied into the theme); German
on German sites, English otherwise. Tick *Beacons to the website* in *Website (WordPress)*: after every beacon round
the Pi sends the current month (on a new month also the last one); without internet the month stays marked and goes
along after the next round. *↑ Month to the website* in the beacon list sends at once; if the tick is set but the
access is incomplete, the beacon list says what is missing (since 1.8.248). SSTV images and beacons are ticked
separately and share the access: a Pi that sends both uses its gallery user (role SSTV reporter); a Pi that only sends
beacons gets a user with the role beacon reporter (plugin 1.2.0: *Settings → Beacons → Access for the Pis* creates it
with an application password). *Check connection* tests what is ticked – gallery, beacons plugin or both – and says
per plugin whether this user may send.

**Several Pis (since 1.8.248, plugin 1.2.0):** every Pi has its own entry (its station name). The page then shows a
profile per Pi above the matrix – name, call, the place description entered on the Pi (*Place for the profile*),
locator, receivers (stick, radio) and bands of the month, last measurement and since when there is data. Since plugin
1.5.0 (Hesperos DX 1.8.269) all stations are shown **side by side** at once (stacked on a phone), each with its tables,
timestamp and CSV button; a profile jumps to its station instead of switching. The order is fixed: *Settings → Beacons →
First station* first, then by name; the chosen month applies to all. `station="…"` in the shortcode (name or call) fixes
one station without profiles. **Locator on the website** is chosen per Pi: none (default), 4 characters
(square, about 100 × 50 km) or 6 characters (about 5 × 2.5 km) – the Pi only sends what you chose.

**Caching plugins (plugin 1.2.1, since 1.8.250):** page caches such as WP-Optimize served the beacon page up to a day
old. Pages with the shortcode are no longer cached (`DONOTCACHEPAGE`, LiteSpeed's no-cache action, no-cache headers),
and after every delivery from a Pi the plugin purges the cache of exactly those pages (WP-Optimize, WP Super Cache,
W3 Total Cache, WP Rocket, WP Fastest Cache, SiteGround Optimizer, LiteSpeed Cache, Cache Enabler, Hummingbird; any
other cache can hook into the action `hsp_bcn_purge`). The header line *As of …* shows the time of the newest data. If
a send fails, the line in the beacon list on the Pi is shown as a warning with the reason (in English too).

**PI4 on the website (plugin 1.3.0, since 1.8.255):** a PI4 beacon in the pool table gets **PI4 ✓** after its call
sign when the Pi decoded the call sign from the PI4 transmission in that month (the tone sequence was found, not just
the carrier heard), otherwise a grey **PI4**; a line below the tables explains the mark. Tapping the beacon shows per
band in how many of its PI4 minutes the call sign was decoded, the best PI4 value (dB in 2.5 kHz) and when it was last
decoded; the CSV of the month gets the columns `pi4_minuten`, `pi4_erkannt`, `pi4_bester_db`. An older plugin simply
ignores the new fields – replace it with 1.3.0 (*Settings → Website (WordPress) → download*) to see the mark.
Since 1.8.258 (plugin 1.4.0) a **⚠** after the call sign marks a beacon that reported a PI4 state message in that
month (GPS error, VCO unlocked …, see *PI4 beacons* below); tapping the beacon shows the messages with their time,
a line below the tables explains the mark, and the CSV gets `pi4_zustand` (the newest message).

**Approximate distance (plugin 1.8.0, since 1.8.306):** next to every beacon, computed by the plugin from the locator the
station shows on the website (*Settings → Website*), rounded to 10 km, or to 50 km with a 4-digit locator. The Pi sends neither
distance nor bearing; without a published locator there is none.

**CW ident on the website (plugin 1.7.0, since 1.8.299):** **CW ✓** after the call sign of a pool beacon when the Pi
decoded its call sign in Morse in that month, a grey **CW** when a signal was heard but the call sign was not decoded –
that may also be interference. Tapping shows in how many heard measurements it was decoded, the speed and when last; the
CSV gets `cw_geprueft` and `cw_erkannt`. Measurements before 1.8.299 were not checked and have no mark.

**Last 24 hours and day table (plugin 1.6.0, since 1.8.298):** the details of a beacon start with one bar per hour up to
the timestamp of the page, the range in dB and the current level against the seven days before. The tables show an arrow
when a beacon is at least 3 dB stronger (↑) or weaker (↓) at the moment, → as usual: the mean of the last (up to) three
measurements of twelve hours against the seven days before. ↓ also stands for a beacon that is usually heard and was
missed three times in a row; one that is hardly ever heard gets ↑ only with two of the three measurements, because a
single one may be interference. No arrow with too few measurements or when the Pi has not sent for a day. *↓ Day table*
is a CSV with the beacons as rows and the days 1 to 31 as columns, inside the daily mean in dB (empty = not measured,
`-` = measured but not heard, last column = mean of the days; decimal comma on German sites, so that Excel does not turn
13.1 into a date). The dashboard shows the same in the beacon list. An older plugin simply ignores the new values.

What is sent: call, place, country, locator and frequency of the beacons, the monthly values, per beacon and band the
daily means, hour profile, last heard and since 1.8.298 the hourly values of the last 24 hours, since 1.8.299 how often the CW ident was decoded, for PI4 beacons the mode and how often the call sign was decoded (minutes,
decoded, best value, last decoded – no time or carrier offset – and since 1.8.258 its state messages with their time),
plus station name and call and for the profile the place description,
receivers, bands and times, and your own locator only as precise as chosen – **never** distance or bearing to the
beacons, older single measurements, IP addresses or credentials. Log: `beacon_web_sent`, `beacon_web_failed`.

## Access protection

By default the dashboard is open to everyone who can reach it – a quiet notice "Dashboard without password" says
so once (acknowledge it if this is intended, e.g. in an isolated network). Set a password under
*Settings → Access & view → Access protection* (or during `./install.sh`). Then every device has to log in once
(session cookie, 30 days); after 5 wrong passwords an address is blocked for 5 minutes. You can
list networks that need no login, e.g. your home network `192.168.178.0/24`. The Pi itself
(localhost) never needs to log in.

Forgot the password? On the Pi: `python3 bin/auth.py set` (or `python3 bin/auth.py off`).

**Requests from other websites are refused.** The dashboard only accepts commands (save, Wi-Fi, restart, update …)
from its own page: browsers send the origin of a request along, and a request started by a foreign website –
which could otherwise remote-control the Pi through your browser, without a password or from a trusted network
even without login – is answered with 403 and logged (`foreign_request_blocked`). Scripts and `curl` send no
origin and keep working.

**Only under names of your own network (since 1.8.218).** A foreign website could point its own name at the address
of the Pi (DNS rebinding); to the browser it then *is* the same site, and the check above does not help. So the
dashboard and the rescue page only answer under names no stranger can control: any IP address, `localhost`, names
without a dot, names ending in `.local`, `.lan`, `.home`, `.home.arpa`, `.internal`, `.localdomain`, `.fritz.box` and
Tailscale's `.ts.net`. Under any other name they answer 403 with a short explanation (logged once an hour per name as
`host_blocked`). If you reach the Pi under a domain of your own (e.g. DynDNS), enter it under *Settings → Access &
view → Further names for the dashboard* (`*.example.org` for all names below it); requests through a proxy on the Pi
itself count with the name the proxy serves. Both servers also tell the browser not to show them inside foreign
pages (`X-Frame-Options`, `frame-ancestors 'self'`) and not to guess file types (`nosniff`). Adding a fallback Wi-Fi
no longer passes its password to `nmcli` as an argument (it was briefly visible in the process list); it is written
straight into NetworkManager's file, which only root can read. Since 1.8.220 the log says which way was taken (`wifi_psk_stored`: "straight
into the file", or as a warning "via nmcli" if that was not possible).

**Access from anywhere:** use a VPN (Tailscale, or WireGuard on the router such as a FRITZ!Box) instead of
opening a port – step by step in [docs/remote-access.md](docs/remote-access.md). The built-in server speaks plain
HTTP; never forward port 8080 to the Pi. Requests through a proxy on the Pi itself (nginx, Caddy, `tailscale
serve`) count as coming from the browser behind it, not from the Pi: they need the password like any other device
(the address the proxy reports is used for "networks without login" and the lockout after wrong passwords).

## Mesh (MeshCore)

![MeshCore node (companion): the tab Adverts with type, SNR, RSSI, path and distance](docs/screenshots/mesh-companion.png)
*The companion card with the tab Adverts: every advert with type, signal, the path over the repeaters and the distance.*

Plug a MeshCore node into the Pi's USB – for example a Heltec V3/V4 or a RAK board with the firmware
**"Companion Radio (USB)"** (from the MeshCore web flasher; the Bluetooth companion, repeater and room server
firmwares do not talk over USB). Hesperos DX finds it by itself (only USB serial devices of the usual LoRa board
makers are tried; GPS receivers and other serial devices are left alone; a device that does not answer is tried again
every 15 minutes – or at once when it reappears on USB after its reset button or a short unplug, since 1.8.197; the status
line then names it and says so instead of "no node on USB") and shows the card *MeshCore node (companion)* under
*Reception → MeshCore* (since 1.8.137; before under *Heard*). The positions of the nodes are on the map under
*Heard → Stations* ("Mesh"). Messages, heard nodes and received adverts share one block with a switch (*Messages · Heard nodes ·
Adverts*, each with its count; the choice is kept in the view profile). Since 1.8.256 a command from the dashboard
(sending, reading, settings) reaches the node at once – before, it waited up to a second for the reading thread's
next look (a wake-up pipe now wakes it; requests that wait for the node's answer are not affected):

- messages in the node's channels (e.g. *Public*) and direct messages to the node, with SNR and hops – page by
  page, 5, 10, 25 (default), 50, 100 or 250 per page, filtered by channel,
- the nodes it has heard (name, type, distance, last advert), page by page like the messages – with the number of
  adverts of the last 30 days, best / last SNR and the path of the last one ("direct" or "2 hops via DB0XYZ › 7F") –
  nodes with a position also on the map (*Mesh*),
- *Received adverts*: every advert the node receives, read from the node's packet log – time, name, type, SNR,
  RSSI, path (repeaters by name when their short code is unique, otherwise the code) and distance; the same advert
  arriving over another path is not stored again; kept for 30 days, page by page (needs a companion firmware that
  reports received packets; packets that do not parse cleanly are dropped),
- the radio settings of the node and how many packets it received in the last hour.
- alerts by mail/push through the watchlist (*Settings → Alerts → Watchlist*): *Mesh node (name)* – a node announces
  itself or writes in a channel (`*` as wildcard, e.g. `DB0FRK*`); *Mesh keyword* – a word in a message;
  *Event → Mesh: direct message to my node*.
  Since 1.8.300 the message for *Mesh node (name)* lists everything in the node's advert: name, type, its time and how far
  its clock is off, position with locator, distance, direction and an OpenStreetMap link, extra fields and the public key,
  then how it arrived: time, SNR/RSSI, path with repeater names (`?` = several share the short ID), flood or neighbours
  only, and the region – its name is found by comparing the packet's 16-bit code with the regions from the search, the own
  ones and the usual German names. So the position leaves the Pi through the chosen channel (Telegram, ntfy, mail); the log
  only gets the short line. How often it reports is decided by the rule's quiet time (0 = every advert).

**Writing:** above the message list you write into a channel of the node or – after ↩ on a direct message or ✉
next to a heard companion – directly to a node. Your own messages appear in the list (tinted); a direct message
gets ✓✓ when the recipient confirms it, ✗ if no confirmation came within 2 minutes. ↩ on a channel message answers
in that channel with `@[name]`. *Send advert* sends the node's advert to its direct neighbours or across the mesh
(via repeaters). The length counter allows 150 bytes (channel messages minus the node name the node puts in
front). Every send is logged. Messages that cannot be decoded (another key, binary data) are shown as
*(not readable)* instead of garbled characters.

Apart from that nothing is sent into the mesh; the node decodes, the Pi just reads a few bytes. *⚙ Settings* (its own tab next to *Messages · Heard nodes · Adverts*,
since 1.8.126 – connection, node, channels, answer bot and website, kept apart from the content) changes the node's name, its position (approximately from your locator – the centre of the 6-character square –
or none) and the public #channels it listens to; the Pi keeps the node's clock right (when connecting and daily,
if it is more than 10 s off). The radio settings stay as they are. Battery, uptime, noise floor and airtime of
the node are shown in the card's status line. Messages are kept for 90 days. The card stays hidden on a Pi without a node. If the Pi may not open the
serial port, a notice says which command fixes it (`sudo usermod -aG dialout <user>`, then restart). *Node on USB*
in the card switches detection off or picks a port. Since 1.8.207 ports appear in the dashboard, the log and notices
only by their short name and maker (e.g. `ttyACM0 · Espressif`) – the fixed path under `/dev/serial/by-id` contains
the MAC address of ESP32 boards as serial number; it is still what is stored, so a fixed choice survives a reboot.

**Companion settings** (since 1.8.132, tab *⚙ Settings* of the MeshCore card), in sections:
- *General*: name and position (locator, none, or clicked on a map – exact or rounded to about 1 or 10 km).
- *Radio*: values only shown; switch between the two profiles (EU/UK narrow, EU old) with a dashboard password and
  a confirmation. The node restarts (`CMD_REBOOT`), and Hesperos checks for 10 minutes whether its packet counter
  rises.
- *Behaviour*: new contacts (automatically or by hand only), position in the advert, and who may ask for device
  values, position and environment sensors (nobody / permitted contacts / everyone). *Advanced*: send
  acknowledgements twice. All via `CMD_SET_OTHER_PARAMS`, one setting changed, the others kept.
  *ID size in the path* (since 1.8.165): 1, 2 or 3 bytes for your own messages (command 61, firmware 1.14+; all
  repeaters on the way need 1.14+). The companion does not report it back – the value last set here is shown.
- *Region (scope)* (since 1.8.186): the region the companion tags its own flood packets with – messages, answer bot
  replies, adverts (companion firmware 1.12+; there is no separate scope for the answer bot alone). Repeaters with a
  region filter only pass on packets of their regions. Chosen from a fixed list: *🔍 Search the mesh for regions*
  asks the nearest repeaters (heard in the last 72 h, at most 3 hops, up to 15) one after the other which regions they
  pass on – an anonymous request (command 57, type 1) that only works directly, so over the path of their last advert;
  a repeater that is not a contact is added for it and removed again, an existing contact is written back exactly
  as it was. The list shows each region with its repeaters, and per repeater what it answered – since 1.8.260 only the
12 repeaters asked last, newest first, with a line saying how many older queries are not shown (the choice above still
uses all answers of the last 14 days). *No region* sends
  without a tag. Public regions only (key = SHA-256 of `#name`, as in the firmware).
  The room server on USB gets the same choice in its settings (its *default region*, console command
  `region default`; only shown if its firmware knows it) – its region table itself is left alone.
- *Channels* as before, *Maintenance*: restart.

**Notice board clean-up** (since 1.8.130): press *🧹 Tidy up* above the list, then click posts (the whole row
selects, marked red) and *Delete selected*, or *Delete all*; *✓ Done* ends it. This removes them
from the Pi's list only; the room server and the members keep them, MeshCore cannot delete there. A fingerprint of
each deleted post (no text) stops it from coming back when the server sends it again after a new login.

**Room server / repeater settings** (since 1.8.129, tab *⚙ Settings* of the card), in sections:
- *General*: name, owner info and position. Position can be clicked on a map, sent exact or rounded to about 1 km or
  10 km; it can also come from the locator or be left out. The map needs internet for the OpenStreetMap tiles.
- *Radio*: frequency, bandwidth, SF, CR, TX power, airtime share and repeater function are only shown. The radio can
  be switched between two fixed profiles (EU/UK narrow 869.618 MHz · 62.5 kHz · SF8 · CR8, EU old 869.525 MHz ·
  250 kHz · SF11 · CR5). This needs a dashboard password and a confirmation; the node restarts, and Hesperos then
  checks for 10 minutes whether it hears packets (`mesh_radio_ok` / `mesh_radio_deaf`).
- *Behaviour*: advert to neighbours and advert across the mesh, from fixed choices. *Advanced*: max flood hops, ID
  size in adverts, loop detection, relay/direct/receive delays, AGC reset. Settings the firmware does not know are
  not shown. Every change is written at once (`set …`) and read back.
- *Access* (room server): guest password and read-only guests, as before. The admin password is not handled.
- *Maintenance*: send advert (with a note that it goes across the whole mesh), access list, reset statistics, restart.
  No factory reset.

**Private channels** (since 1.8.124): under *⚙ Settings → Add channel*, choose *create private channel*
or *join private channel*. *Create* writes a random 128-bit key into the node. *Join* takes the key as
32 hex characters or as the MeshCore app's link `meshcore://channel/add?name=…&secret=…`. Private channels carry a 🔒.
Whether a channel is private is decided by its key: if the key is neither the one of *Public* nor derived from
the name, the channel is private, whatever its name.
- The key lives only in the node. The Pi never stores it.
- To share the key, click *Key* next to the channel and enter the dashboard password again. The key and the
  link are then shown for 2 minutes. Wrong passwords count towards the login lock.
- Messages in a private channel never leave the Pi:
  - nothing goes to the website (LoRa Monitor), not even your own messages;
  - the watchlist ignores them (no mail, no push);
  - they are removed from every backup copy (download, stick, share, server/cloud) with SQLite `secure_delete`;
  - the log shows only "private", without channel name, sender or text;
  - the diagnostic package omits the answer bot's channel names;
  - the view profile does not remember a private channel as the chosen filter.
- Without a dashboard password, private channels cannot be created or joined. Existing ones are hidden, with a
  count only, and cannot be written to.

**Packets of your own nodes in the diagnostic package** (since 1.8.308): with openHop on the HAT, `mesh_own.json` lists what
the HAT heard in the last 48 hours from the nodes entered for the secret commands, and what it sent to them: time, kind (advert,
message, acknowledgement …), flood or fixed route, region, signal and path with the repeater names, plus which repeater forwards
which region. This shows whether a message sent on the way arrived at all, and through whom. Never included: contents, keys,
positions and the traffic of other nodes. A message carries only one byte of its sender, so a foreign node with the same byte
writing to this station can show up, too; adverts are certain.

A MeshCore **repeater or room server** on the Pi's USB (a device of its own, also in addition to the companion) is
found as well – its firmware speaks a text console instead of the companion protocol. It gets a card of its own,
*MeshCore room server* (or *repeater*), which shows its role, name, firmware,
board, radio settings, battery, uptime, noise floor, airtime and packet counters (every minute), and the Pi sets
its clock when it is slow (these devices lose the time on every restart).

![MeshCore room server on USB: firmware, radio, statistics, the notice board with posting and the tabs Search and Settings](docs/screenshots/mesh-room.png)

**Room server: notice board and administration.** Note the special case: the notice board cannot be read over the
server's USB console – a room server only pushes its posts to nodes that are logged in to it over the air. So the
board needs **both devices on the Pi**: the room server and a companion node. If a companion is on USB too, the Pi logs it in to its own
room server (with the guest password read from the server's console – never shown, never logged; again after a
restart of the server and every 6 hours; if the companion does not know the server yet, the server sends an
advert first). The server then pushes every post to the companion – the card shows the **notice board** live
(refreshed every 15 s, new posts arrive within seconds) and *Post as the server* writes a post into the room
(firmware with `room.post`). A new post is also shown when the card is folded or another tab is open: a notice
pops up, the card gets a coloured frame with "● new: author", the *Stations* tab a 📌 and the browser tab title a
📌 – until the card is open in view (remembered per browser); new rows stay marked for 2 minutes. For alerts by
mail/push/Telegram tick *Report new posts by mail / push / Telegram* on the card – that adds the watchlist rule
*Event → Mesh: new post on the notice board* without quiet time, so every post is reported (or add *Mesh keyword*
for posts containing a word). *Room server configuration* (*Konfiguration Room-Server*, or *Repeater configuration*;
the button right below the status lines of the server) changes name, position, owner info, guest password,
"read-only guests", sends an advert (*Send advert*), shows the access list (who may read/write, "this Pi")
and restarts the server.

**Contacts** (since 1.8.158): the tab *★ Contacts* lists your own contacts with their notes. A contact the Pi no
longer knows (not heard for a long time) can still be removed from the list on its card.

**Range** (since 1.8.193): the tab *📡 Range* shows which nodes your companion heard directly – adverts without a
repeater in between – in the last 24 hours, 7 or 30 days: a map with a line from your QTH to each node coloured by
its best SNR (green from 5 dB, light green 0–5, orange −5–0, red below −5, close to the limit of about −10 dB at
SF8), and a table by distance with best and mean SNR, best RSSI, number of adverts and when last heard. Your own
room server is left out. After moving the node, pick a short period so old and new location do not mix. The
chosen period is remembered.

**Node search** (since 1.8.154): the tab *🔍 Search* in the companion and room server blocks finds a node by name or
key and shows everything the Pi knows about it (distance, position, public key, the node's clock, an SNR curve and adverts per day, all paths of the last 30 days, first/last heard, adverts, SNR/RSSI, hops, usual repeater,
earlier names, its messages, a block by the answer bot); its telemetry – and for repeaters and room servers their status (battery, uptime, packets, airtime, noise floor …) and their neighbours (since 1.8.165) – can be requested on demand; **📶 Ping** (since 1.8.167) checks with a MeshCore trace along the known path whether a repeater or room server is reachable right now, with the round trip time and the SNR at every hop (since 1.8.173 also for companions: there it uses MeshCore's path discovery – the node answers itself and reports the path there and back; a companion that gives its telemetry to nobody never answers it) – if that brings nothing, a password field appears below the button: Hesperos logs in to the node with it first and then asks (since 1.8.162; a node that is not a contact of the companion is added for the login and removed again; if the login went out over a stored route and got no answer, the route is forgotten and the login repeated as flood; the password is never stored or logged; the Pi only remembers *that* a node wants one and then shows the field right away). Since 1.8.172 **👤 Owner** shows the owner info of a repeater or room server (the owner's text, firmware version and the name set on the node – given only to logged-in users, guests included, and only by newer firmware), and **⬇ Request everything** asks status, neighbours, telemetry and owner one after the other with a single login (since 1.8.184 step by step from the browser with a 4 s pause in between, like pressing the buttons by hand; a list below the buttons shows each step – asking, received, or the reason why not; if the login fails the rest is skipped). One login is enough for all requests: the password stays only in the browser while this card is open (another node or closing the card forgets it, so does *Forget password*), the node accepts further requests for 15 minutes without a new login, and if it stops answering Hesperos logs in again once. The card shows the role of the login (*guest*, *admin* …) as the node reports it. "Heard via" names the repeater (a short key that fits several repeaters is resolved to the one nearest the Pi, marked "?"), and "Route" shows the whole path of the last advert. The map in the card shows your QTH at the position your companion node announces (or a room server on the Pi), the locator centre only if no position is set. Since 1.8.225 **⬇ PDF** in the card's heading downloads the whole profile as a PDF file (`Node <name> <date>.pdf`), built on the Pi without extra packages (own small PDF writer, standard fonts): everything the card shows – distance, position, heard, adverts, SNR, RSSI, hops, heard via, route, paths of 30 days, both history charts, the node's clock, the full public key, other names, stored telemetry, status, neighbours, owner and ping, the latest messages from him (never from private channels) and your note – in the dashboard language and the time set there; emoji in names are left out (the standard fonts lack them), the map too. It can be added to *my contacts* (a list in Hesperos with a
note), saved as a contact on the companion node, messaged directly, put on the watchlist or shown on a map inside the card –
optionally with its radio route (the path of its last or last 5 adverts via the repeaters; hops whose short key
fits several repeaters are resolved geographically and drawn dashed). Node names in the lists
show a short info on mouse-over; a click or tap opens the card right below that row (since 1.8.159 – no jump to the
search; click again or ✕ to close; it stays open while the list refreshes without the page jumping, and closes when you switch tabs). Names the Pi only knows from messages
(no advert, nothing known) are not clickable. Requesting telemetry only refreshes the telemetry part of the card.

![MeshCore node card of a repeater (German UI): distance, paths, signal history, telemetry, status, owner info and ping, with the request buttons and the password field](docs/screenshots/mesh-node-card.png)

**Answer bot** (since 1.8.100): *Answer bot* in the MeshCore card lets the node answer short commands – `!ping`
/ `!test` (a signal report: SNR and RSSI as the Pi heard it, hops with the names of the repeaters in between, the Pi's
locator from *Settings → Station* (6 characters) and the distance if the sender's node announces a position, flood
or fixed route (then without a number: repeaters remove themselves from the path, so the Pi cannot count them), time in transit (only if plausible: at most 5 s per hop and 5 s direct – more means one of the clocks is wrong, so it is left out) and time received – e.g. `pong DL1ABC · SNR +6,5 dB · RSSI -98 dBm · 2 Sprünge über
Rpt Hesselberg>KATIT R3 · Flood · 3 s unterwegs · empfangen 21:40z`), `!status` (since 1.8.202 what the Pi is doing right now – Live or continuous watch with frequency, mode and decoder,
the scan with band and progress, or the pass with satellite and end –, what came of it today (SSTV pictures, scan hits,
callsigns heard), the next scan (unless scans are paused), the next pass, the Pi's temperature and the hops of the
request; whole parts are dropped from the end if the 150 bytes are not enough, e.g. `Dauerwache 14,230 USB, SSTV ·
heute 3 Bilder, 12 Treffer, 41 Rufz. · Überflug ISS 15:12z 54° · Pi 51°C`), `!sat` /
`!pass` (next 3 passes), `!wetter` / `!wx` (radio weather from afu.tools, if switched on: SFI, Kp, A, MUF, foF2, the band span heard in the last hour, good bands), `!dx` (DX stations heard
in the last 24 h, `*` = new for the logbook) and `help` / `hilfe` / `info` / `?` (with or without `!`): one short
message with the locator, the radio data (frequency in MHz, SF, bandwidth, CR, TX power), the commands and what
`!ping` returns – without the node name, which the app already shows as the sender (e.g. `JN58td · 869,618 SF8
BW62,5 CR8 10dBm · !ping !status !sat !wetter !dx · !ping = SNR/RSSI/Weg/km`). Each command can be switched off.
*Understand commands without !* (since 1.8.150, off by default) also answers a message that is only the command word
(`ping`, `status?`), never a sentence that merely starts with it. `!ping` (since 1.8.153 with the distance right after
the signal and only the number of hops, no repeater chain) measures the distance from the position set
on the companion node (else a room server, else the locator) as great-circle distance (since 1.8.182 below 1 km in metres, otherwise km with one decimal), says when the sender announces no position
(in a channel, where only the sender's name comes along, since 1.8.174 by the name; since 1.8.195 the node heard last counts if
several share the name, and *km ? (no advert from you)* when no advert under that name was heard; the reason is in the log), and gives
the time received in the Pi's local time. It answers
direct messages only, or in addition in channels you tick (up to 8; the answer always goes into the channel where
it was asked; since 1.8.200 switching to *direct messages and chosen channels* without a channel ticked shows a hint
instead of an error and keeps the choice until the first tick, which saves both). Public is never offered and never answered – everyone reads there. Answers are in
the language chosen under *Language of the answers* (like the dashboard, German or English) with times in UTC. Limits (since 1.8.152): at most 5 answers per sender and command per hour (at least a minute
apart) and 10/20/30/60 answers per hour overall (*Answers per hour*, default 20); *Test mode 1 h* lifts both for an
hour and switches back by itself. Anyone asking over their limit three times within 10 minutes is blocked – 1 h,
3 h, 6 h, 12 h, 24 h, 1 week, then permanently; 30 days without a block reset the level. Blocked senders are listed
under *Blocked senders* with *Release*; blocks survive a restart (`data/meshbot_blocks.json`). Blocked senders are
ignored silently; the block itself is logged; own messages and notice board posts are never answered. It runs on the companion node that is
already plugged in; while no companion answers, the card still shows the saved settings with a note and the bot
waits for the node (since 1.8.197 – before, the card showed an empty form then, and one click saved it over the real
settings; now only the field you change is saved). Messages the node hands over after (re)connecting (older than 2 minutes) are not answered (since 1.8.166). In a channel the answer starts with `@[sender] ` (since 1.8.162) – the mention the MeshCore apps use for “reply” – and the signal report then leaves out “pong Name”.

![Reception → SSTV: Live line, SSTV events, Send SSTV (radio) with CQ image, reply card and attended automatic mode, the SSTV frequency pool and the listeners log](docs/screenshots/sstv-radio.png)

**Since 1.8.253 the SSTV frequency pool and Send SSTV (radio) are their own cards under Reception → SSTV** (below the
SSTV images), with a narrow **Live line** on top of that page: what Live is doing (frequency, mode, level or SNR),
■ Stop and → Live – so you do not have to switch between Live and SSTV to transmit or to watch the pool. Both cards
only ask the Pi while they are open (and while transmitting or while the pool runs); *Live listening* is shorter and
points there. *↩ Reply* on a Live image opens the reply card under SSTV.

**Radio under System → Devices** (since 1.8.275): the connection of the radio – *Radio set up*, model, CAT port, speed,
sound card and receive level – is set in its own card *Radio* under *System → Devices & network*, because Live through
the radio and the beacon round use it too. The card shows the state (*connected*, or the reason: not set up, CAT port
or sound card missing, transmitting). **Models:** the whole Hamlib list (`rigctl -l`, read once per Hamlib version and
cached); tried with Hesperos are the Yaesu FT-450/FT-450D (listed first) – others are marked *not tried* (tuning and
receiving should work, try transmitting into a dummy load first). Speeds 4800–115200 Bd. **CAT port** by name (e.g.
"Silicon Labs CP2102 (ttyUSB0)"); a `/dev/ttyUSB…` port is stored as its fixed path under `/dev/serial/by-id`, so it
stays right after replugging. **Check connection** asks the radio via CAT (frequency, mode, power) and listens 1 s to
the sound card (peak and mean in dBFS, with a note if it is too loud or almost nothing arrives); **Find speed** tries the
speeds one after the other and saves the first the radio answers to. Radios with CAT chip and sound card in one USB
cable (IC-7300, IC-705, FTDX10 …): the sound card in the same cable is **suggested** (*Take over*); a USB hub with
further devices does not count. Ticks for what the radio is used for: *Live below 56 MHz through the radio* and – new –
*Beacon round may use the radio* (off: 20/17/15 m go to the PMSDR or a stick with upconverter). **Allow transmitting**
is a tick of its own in *Send SSTV* (before, one tick "set up – allow transmitting" did both; an existing setting keeps
transmitting allowed); the card *Send SSTV* keeps power, mode, transmit bands, transmit level and the level test and shows
a line with the radio's state and a button to its card. The same card *Devices* has an area **PMSDR (shortwave)**:
board, sound card (Aureon or UCA202) and control program, *USB and LSB swapped* (`iq_conjugate`) and the frequency
correction in ppm (`frequency_correction_ppm`, both in `config/scanner.json`). Logged: `trx_checked`, `trx_baud_search`,
`pmsdr_set`.

**Send SSTV with your radio** (since 1.8.226, first block): *Send SSTV (radio)* (in the Live card until 1.8.252) connects a
transceiver via CAT (Hamlib `rigctl`, package `libhamlib-utils`, installed by the update) and a USB sound card (the Pi
has no audio input – Pi 4 only an output, Pi 5 no jack). Set up (since 1.8.275 the connection under System → Devices → Radio, see above): radio (Yaesu FT-450 = Hamlib model 1027, FT-450D
1046, or *test without radio* = Hamlib dummy), CAT port (serial devices only, the MeshCore node is left out), speed
(FT-450 default 4800), sound card; in *Send SSTV*: *Allow transmitting*, power when transmitting (5–100 W, set via CAT before each transmission; SSTV is
full duty for the whole picture, half power is wiser), mode when transmitting (as set on the radio, LSB below 10 MHz /
else USB, or DATA) and the **transmit bands** – tick only the bands of your licence class (AFuV annex 1); outside them
nothing is ever sent. Then upload an image (PNG/JPEG, up to 5 MB, scaled to the mode), choose the SSTV mode (Martin 1
default, Robot 36, Scottie 1, PD120), *Check CAT* shows frequency, mode and power of the radio, and *▶ Transmit* sends on
the frequency the radio is set to, after a confirmation. Every transmission carries your callsign digitally (FSK ID,
as MMSSTV/QSSTV). Encoding uses the bundled pysstv (MIT) and is cached per image and mode.
Safety: transmitting only if set up, with a dashboard password, from the home network (private addresses – not
100.64/10, the way Tailscale & co. come in; remote operation is not allowed for class E), with your callsign entered,
inside a ticked band, without a scan and without another transmission – otherwise the reason is shown and logged
(`trx_tx_refused`). The transmission runs in a process of its own: ■ STOP, a hard maximum (picture length + 8 s) and a
crash of the web server release the PTT in any case, it is checked afterwards (`trx_ptt_stuck` if not), and the web server
releases it at start as well. Live on the stick pauses while transmitting and carries on afterwards. As a last resort
switch on the time-out timer (TOT) in the radio. Emergency on the Pi: `python3 bin/trx.py off`. Try it with a dummy
load first.

**Receive through the radio, FSK ID, reply and 73 cards** (since 1.8.227): under *Set up*, *Listen to Live below 56 MHz
through the radio* makes Live use the radio for 30 kHz–56 MHz: the radio demodulates, Hesperos tunes it via CAT
(frequency and mode, in the background so the audio keeps running) and listens to its sound card (48 kHz mono, 24 kHz
for the decoders and the browser). The waterfall shows the audio range 0–3 kHz next to the dial frequency (below it on
LSB). No search or channel lists through the radio; above 56 MHz Live switches to the stick as before. All CAT commands
(Live, *Check CAT*, the transmission) go one after the other through a lock file. While transmitting, Live pauses.
**FSK ID:** if the other station sends its callsign digitally after the picture (MMSSTV/QSSTV), Live reads it, adds it
to the SSTV event (`· FSK-ID N0CALL`) and to the picture under *Images from Live* (badge *FSK N0CALL*, log
`sstv_fskid`). It belongs to the last picture if that is at most 5 minutes old. Our own FSK ID now uses the proper frame
(0x20 0x2A … 0x01) – before 1.8.227 other programs could not read it. **Cards:** *Reply card / 73 card* builds a card
from your CQ image: callsign of the other station, `UR RSV 595` (reply) or `TNX QSO · 73`, your name/QTH/locator
(entered under *Set up*, 4 or 6 characters), date/time UTC and the frequency from the radio (else from Live), with a small
copy of the other station's picture top right (640×496, fitted to the mode when sending). *↩ Reply* under *Images from
Live* (only with the radio set up) fills in everything: callsign from the FSK ID, picture and mode of the other station.
You always confirm the callsign yourself (*Callsign is right*); the card is built only then (`trx_card`), and *▶ Transmit
card* is enabled only for the card as built – change a field and it has to be built again. Transmitting the card goes
through the same checks as the CQ image. Name, QTH and locator are left out of diagnostic packages. Next block: the
attended automatic QSO and reading the callsign from the picture text.

**SSTV frequency pool** (since 1.8.228): *SSTV frequency pool* (in the Live card until 1.8.252) keeps a list of frequencies (MHz or
kHz, USB/LSB/FM/AM, an optional time window in UTC – across midnight works, empty = always; up to 40). Prefilled with
common SSTV frequencies (14.230, 14.233, 21.340, 28.680, 7.165 and 3.730 only 16:00–08:00 UTC). *▶ Start pool* starts
Live and listens to each frequency for the listening time (6–15 s, default 8) plus 2 s to settle. SSTV is recognised
by its line rhythm (`bin/sstvdetect.py`): short sync pulses at about 1200 Hz (±100 Hz mistuning is fine) repeating at
the line period of an SSTV mode, with the rest of the audio in the picture range – also in the middle of a picture;
noise, carriers, CW, RTTY, FT8 and voice do not trigger it. Where SSTV is on, Live stays ("listening") until no
picture has come for the waiting time (2–30 min, default 5), then it searches on. The picture Live arrives in is usually
lost (the decoder needs the start of the picture); from the next one on everything is decoded, with FSK ID and *↩ Reply*.
Order: the frequency not visited for the longest time, weighted by the pictures received there at this hour (learned
per frequency and UTC hour in `data/sstv_pool_stats.json`, written only when a picture comes, part of the backup); the
frequencies of a running SSTV event (ground stations with frequencies in the SSTV events) come first and three times as
often. Every finished picture (at least a third of the lines) is counted and, if ticked, sent as a push with the image
(Telegram/ntfy, caption with mode, frequency, completeness and FSK ID). It receives with the device Live uses for the
frequency – below 56 MHz the radio if *Listen to Live through the radio* is ticked (CAT, the sound card keeps running),
otherwise PMSDR or stick. The pool runs as a continuous watch: satellite passes and schedules pause it, after a restart
of the web server it carries on. Tuning by hand (dashboard, favourite, `!live`) ends the pool and Live stays as a normal
continuous watch; *■ End pool*, Live → Stop or `!stop` end everything. Log: `pool_on`, `pool_park`, `pool_image`,
`pool_resume`, `pool_off`.

**Beacon monitor** (since 1.8.242, beacon pool and stick since 1.8.243, *Reception → Beacons*): a *beacon round* runs
every 1, 2, 3 or 4 hours at the full hour and listens to two kinds of beacons, measures their strength above the noise
and keeps daily and monthly means.

1. **NCDXF/IARU:** the 18 beacons of the International Beacon Project take turns on 14.100, 18.110, 21.150, 24.930 and
   28.200 MHz – each beacon transmits for 10 s every 3 minutes per band (call sign at 100 W, then dashes at 100 W, 10 W,
   1 W and 0.1 W) on a fixed schedule tied to the full hour (UTC). So Hesperos knows to the second which beacon is on
   the air; 3 minutes per band hear all 18. **A beacon counts as heard only if its Morse call sign is in the received
   signal** (since 1.8.277, `bin/ncdxf.py`): the expected pattern – call sign with 54 ms per dot, word space, first
   1-second dash, exactly as the NCDXF controllers send it – is compared with the level over time of every tone in the
   search window, shifted by −0.4 … +1.0 s (propagation delay, latency of sound card and `rtl_sdr`). The similarity
   (0–1, independent of the strength) must reach 0.55 and be better than for any other beacon. Until 1.8.276 *anything*
   that went on and off in the window counted – FT8, RTTY, other CW, a noisy power supply –, so the round "heard" beacons
   that are off the air, on the stick and on the radio alike. In simulation 4000 foreign signals reached 0.51 at most, and
   weak beacons are found about as well as before, without fading better (`devtools/beacon_pattern_test.py`). From the 100-W strength
   follows down to which power step it would be audible (−10 dB per step). Switch the whole network off or choose the
   bands.
2. **Beacon pool:** up to 40 beacons of your own, kept like the SSTV pool – one row each with tick, call sign,
   frequency, locator, listening time (20/30/60/90 s, default 30 s) and an optional time window (UTC). Since 1.8.247
   the pool reads like a table: a header line (call sign · MHz · locator · listening time) once at the top, fixed
   columns that line up for all beacons, compact fields on a PC (finger-sized on a phone), band · distance · place in
   small type below each row; the time window sits behind *🕒* (which shows it when set, e.g. *🕒 06:00–09:00*) and
   opens the two time fields. At full width (⤢) band, distance and place move into the row; on a phone locator,
   listening time and *🕒* take a second line.
   *+ Beacon* adds an empty row at the top with the cursor in the call sign: while typing, the field suggests the
   beacons of the IARU Region 1 list (call sign · MHz, with band, locator, place and status – one suggestion per band).
   Picking one, or typing a call sign the list has on one band only (or on one band in operation), fills in frequency,
   locator, place and listening time and saves the row; a call sign on several bands shows a button per band, and a
   call sign that is not in the list needs the frequency (since 1.8.245). Changing the call sign of a row to another
   beacon of the list takes over its frequency and locator. *Paste a list* takes one beacon per line (frequency, call
   sign and – if known – locator, separated by spaces, tabs or semicolons, e.g. `144.486 DL0PR JO44JH`; kHz and Hz
   work too; a call sign alone is enough if the list has it on one band) and reports lines it could not read.
   *Remove all* empties the pool (after asking; the measurements stay). *Add the beacons nearby* takes every beacon of
   the IARU Region 1 list (`share/beacons/iaru_r1.csv`, built from
   [github.com/IARU-R1-C5/beacons](https://github.com/IARU-R1-C5/beacons)) that is marked as operational, lies within
   the chosen radius of your locator (50–500 km, default 200 km) and within the range of the stick – the distance is
   computed on the Pi, the locator is not sent anywhere. *Choose shortwave beacons* (since 1.8.305) opens a fixed list of
   single European beacons on 80, 40, 30 and 10 m (`share/beacons/hf.csv`, picked by hand, grouped by country and call sign since 1.8.307, each with the month of its last
   confirmation): a tick puts one into the pool, removing it takes it out (log `beacon_hf`). Beacons with another digital mode such as JT4 get 60 s
   (digital part, call sign and carrier take turns within a minute); pasted lines are completed from the list (locator,
   place, listening time). A pool beacon counts as heard from 6 dB on, keyed or carrier – both are noted.
   **CW ident (since 1.8.299):** when something is heard on the frequency of a pool beacon without PI4 (6 dB or more),
   the round goes on listening for up to 75 s and searches the recording for the Morse pattern of the call sign from the
   pool (`bin/cwid.py`): on the four strongest tones in the window, at any speed from 6 to 30 wpm, also inverted (space
   tone of an F1A beacon). This is not blind decoding; the levels over time are compared with the expected pattern
   (1 = identical), and every call sign that differs in one character, or starts the same and is longer, must fit worse.
   Simulated reliable from about 10 dB in 24 Hz, about every second time at 6 to 8 dB, never from noise, carriers,
   pulses, voice, FSK, CW contacts or other beacons. The list shows *CW ✓* when the call sign was decoded in the month, a
   grey *CW* when a signal was heard but not the call sign (weak, ident not sent in time, or interference). The value
   counts either way. Beacons that the list marks as WSPR, FT8 or OPERA only are not checked. The level comes from the
   chosen listening time, and if the ident sits on another tone than the strongest one, from there. The log entry of the
   round lists the similarity per beacon, e.g. `DB0FGB 0.96 ✓ 12 WpM, OK0EB 0.41`.
3. **PI4 beacons** (since 1.8.254): PI4 (PharusIgnis4, OZ2M) is the digital mode of the "next generation beacons". Every
   minute (UTC) such a beacon sends 146 symbols of 1/6 s in four tones from second 0 (24⅓ s; tones −117.19, +117.19,
   +351.56 and +585.94 Hz from the carrier), its CW identification from second 25 and then a carrier until 59.5 s. In the
   pool, *PI4* is a choice in the listening-time column; beacons that the IARU list marks as PI4 get it by themselves
   (also entries saved before 1.8.254, also when picked, pasted or added from nearby). The round hears a PI4 beacon for
   exactly one minute from the full minute (−0.3 … 57 s; rtl_sdr starts 1.5 s earlier) – if another pool beacon fits
   into the wait before that minute, it goes first, and PI4 beacons in a row take one minute each. The level is measured
   in the CW and carrier part only, the carrier position to a fraction of a hertz (long FFT over the carrier, parabola
   through the peak). Hesperos does not decode PI4 blindly: the pool says which beacon sits on the frequency, so the Pi
   builds the tone sequence of its call sign exactly as the specification describes (source coding base 38, convolutional
   code K = 32 r = 1/2 with 0xF2D05351/0xE4613C47, bit-reversal interleaving, 146-bit sync word; checked against the
   OZ7IGY example: source value, all 146 symbols and the packed bytes) and searches the PI4 part for it over ±2.5 s and
   the frequency window. Per symbol the energy in the expected tone counts against the tone with the same sync bit and
   the other data bit, so another PI4 message, a steady carrier or CW cancel out; it must also hold most of the energy of
   the four tones, and a much stronger PI4 transmission overlapping the tones (another beacon 1 kHz away on 70 cm) blocks
   a find. Call signs with and without /B are tried. With synthetic signals it finds the beacon reliably down to about
   −25 dB in 2.5 kHz (decoding PI4 ends at about −22 dB) and never in noise, for a wrong call sign or for strong foreign
   PI4 signals. A PI4 beacon counts as heard if the carrier is 6 dB above the noise or its tone sequence was found (then
   the carrier level is measured where the sequence was). Results per measurement: PI4 level (dB in 2.5 kHz like WSJT,
   approximate), time offset of the beacon and exact carrier offset. The search runs once per PI4 beacon and round
   (on a PC 0.1–0.3 s depending on the window, a Pi takes a few times longer).
   **Locator and state messages (since 1.8.257):** instead of its call sign a PI4 beacon may send its locator
   (` /JO55WM` – space, slash, locator) or a state message (`/ GPSERR` – the specification writes the space as `_`).
   The Pi also searches the locator from the pool (counts like the call sign: decoded, *PI4 ✓* on the website; the
   details say how many of them came from the locator) and the six alarm and state messages of the specification:
   `/_UNLOCK` (something unlocked), `/_VCOULK` (VCO unlocked), `/_GPSERR` (GPS error), `/_ERROR_` (beacon in error),
   `/_PROTEC` (protected mode), `/_INTRUD` (intrusion at the site). Such a message carries no call sign; it is taken
   for the beacon whose frequency and minute the Pi is listening to, with the same checks against foreign PI4 signals.
   It counts as heard but not as decoded, is shown in the beacon's details (⚠ with the time), goes into the log
   (`beacon_pi4_status`, no notification) and into the CSV column `pi4_nachricht` (`rufzeichen`, `locator` or the code).
   Measured values (`/_PS13V8` …) and the QMessage would need real decoding and are not searched for. Beacons send such
   messages rarely (OZ2M suggests e.g. the last minute of the hour), and the round hears a PI4 beacon for one minute,
   so a state message is only caught by chance.

**Receivers:** the round follows the same rule as scan and Live (since 1.8.277, see *Which receiver listens where*):
below 30 MHz the receiver with the shortwave antenna, above that the stick (without one the PMSDR up to 55 MHz). A radio
that is set up, connected and allowed (*Beacon round may use the radio*) comes first below 30 MHz (without stick and
PMSDR up to 56 MHz); if it is missing, the reason stands in the plan (since 1.8.265), the Hamlib dummy does not count.
A stick alone measures all five NCDXF bands, below 24 MHz by direct sampling – shut out from 1.8.270 to 1.8.276 because
beacons that are off the air seemed to be heard, which was the fault of the measurement, not of the stick. If the antenna
on the receiver is not made for a band according to its profile, the plan says so (*⚠ … on the stick is not made for
20 m – little will be heard there*). The round runs the stick part first, then the PMSDR, then the radio; Live, the
continuous watch and the background search on the PMSDR pause for its part (satellite passes do not interrupt it – they
use the stick). Overload (values at the limit of stick or sound card) discards the affected measurements. The log of a
round (`beacon_round_done`) names how many slots held another signal and the four most similar slots with their time
offset; a beacon that NCDXF lists as off the air but is recognised is logged as `beacon_back` – it counts. If the radio's bands are left out because it is not
connected or not set up, a note under the round plan says how to connect it and what to set on it (AGC off or slow,
squelch off; Hesperos sets USB 700 Hz below the beacon), with a button to its card (since 1.8.272). Retuning the radio keeps its DATA mode
(PKTUSB) when the sideband already fits, and every band is read back – a radio that does not follow ends its part with
the reason, a band without the right frequency is discarded (log `beacon_tune_failed`). The round first
does everything on the stick, then the PMSDR, then the radio. Each NCDXF band takes 3 minutes; since every 3-minute window that
starts on a 10-second slot contains all 18 beacons once, the next band starts on the next slot (since 1.8.268 – before,
every further band on the stick waited for the next full 3-minute step, which nearly doubled the round). **Bands per round**
(since 1.8.281, default 2): the NCDXF bands take turns, those that have waited longest come first, so a round with all five
bands selected keeps the receiver busy for a good 6 minutes instead of 16; 1, 3 or *all at once* can be chosen. The page
says how often each band is measured and which bands come next. The pool beacons are measured in every round. The stick records I/Q at 240 kS/s tuned 60 kHz above the beacon (its DC spike stays far
outside) and brings it down to 8 kHz with the beacon at 0 Hz; the radio is tuned 700 Hz below in USB, so the tone lies
at 700 Hz. Neither receiver is exactly on frequency, so the strongest tone is searched for in a window around the
nominal position: ±300 Hz, on the stick at least 2 ppm of the frequency (±864 Hz on 70 cm, ±2.6 kHz on 23 cm); the ppm
correction of the stick is applied by rtl_sdr. Measured is the strength above the noise next to it (dB in 24 Hz); the
details show the offset. For the radio, CAT port and sound card are enough – *allow transmitting* is not needed.
**Stick according to the PI4 beacons** (since 1.8.254): PI4 beacons are usually locked to GPS, so their carrier offset
is what is left of the stick's error after its ppm correction. With at least 3 heard PI4 measurements on the stick in
the last 7 days the Beacons card shows the median in ppm, e.g. *Stick according to the PI4 beacons (7 days,
9 measurements, 3 beacons): −1.6 ppm off – frequency correction from 2 to 4 ppm (System → Devices & network → Devices →
stick → Advanced)*; below 0.75 ppm it says *fine*. It only shows the value (new = current − offset, rtl_sdr takes whole
ppm) and changes nothing by itself.

**Sharing the receivers:** while the round has the stick (`data/beacon_stick.lock`), the scheduler starts no scan; a
requested scan (*Scan now*) waits and starts by itself afterwards. Satellite passes and the scan at the start of a
schedule come first: they ask for the stick like they ask Live (`data/live_yield.json`), the round hands it over at
once, pauses (shown with the reason) and carries on afterwards – a beacon that was interrupted is heard again, an
interrupted NCDXF band keeps what was measured. Live on the round's receiver (the SSTV pool and the continuous watch
too) pauses like for a satellite pass and carries on afterwards on the same frequency; the other receivers keep
running. The background search of the SSTV pool gives up the stick for the round. During the stick part, Live and the
background search cannot use the stick; during the radio part, Live, sending and the pool cannot use the radio.

Every measurement goes into `data/beacons.db` (kept 90 days, part of the backup; frequency, keyed/carrier and receiver
since 1.8.243), the daily mean of the heard measurements per beacon and band is kept for good. NCDXF measurements from
before the recognition by Morse call sign (1.8.277) are deleted once by 1.8.278 – real beacons and other signals cannot
be told apart in them –, also in an older backup restored later; pool beacons stay. The page shows what a
round would hear now and how long it takes, and what is left out and why (radio not set up, stick not plugged in).
Since 1.8.246 the page has two cards: *Beacons* (round, NCDXF bands, pool) and *Beacon list* (month, CSV, mailbox,
website and the two tables below; its header shows the month and how many of the listed beacons were heard). On a PC
they stand side by side, on a phone one below the other; like every card they can be moved (⠿), set to full width (⤢)
and folded (▾) – a folded beacon list fetches nothing from the Pi. The
**matrix** shows the NCDXF beacons × bands for a chosen month (mean of the daily means, below it how often heard,
coloured by strength, beacons that NCDXF lists as off the air greyed); a second table lists the pool beacons (and
beacons with measurements that are no longer in the pool). Tapping a beacon opens below it distance and bearing from
your locator, per band mean, best value, how often heard, when last heard, the last 24 hours (one bar per hour, since 1.8.298),
the hour profile of the month (UTC), the daily means and the latest measurements (pool: keyed or carrier and the offset; PI4: exact carrier offset and PI4 level or *PI4 –*,
plus a line *PI4 (tone sequence of … found): 3 of 4 · best … dB · last …*), with *↓ CSV* and *✉ to the mailbox* (mail and/or
Telegram like the log); *▲ collapse* at the top of the details or tapping the beacon again closes them, and the beacon
stays where it was on the screen. While a round runs, the page asks every 5 s but only the status line changes; the
tables are redrawn when new values come in, and open details keep their content while they refresh (since 1.8.246).
The CSV has the columns `zeit_utc;bake;band;mhz;snr_db;gehoert;stufen;ton_hz;ablage_hz;getastet;empfaenger;pi4_db;pi4_zeitversatz_s;traeger_ablage_hz`
(time, beacon, band, MHz, dB, heard, steps, tone of the radio, offset from the nominal frequency, keyed, receiver, and for
PI4 measurements the PI4 level or *–*, the time offset and the exact carrier offset; since 1.8.254), at the end
`pi4_nachricht` and since 1.8.299 `cw_kennung` (`ja`/`nein`, empty = not checked) and `cw_wpm`.
*↓ Day table* (since 1.8.298) is a second CSV: beacons as rows, days as columns, the daily mean in dB (see above).
*Run a round now* starts at once, with an NCDXF band on the next 10-second slot (since 1.8.281; before, up to 3 minutes later). Log:
`beacon_round_started`, `beacon_round_done`, `beacon_round_failed`, `beacon_round_skipped`, `beacon_round_stopped`,
`beacon_round_paused`, `beacon_round_resumed`, `beacon_item_failed`, `beacon_settings`, `beacon_nearby`,
`beacon_paste`, `beacon_sent`.

**Watch against stuck reception** (since 1.8.235): sometimes the stick stops delivering data while rtl_sdr keeps
running. Before, Live simply waited – for minutes up to hours: nothing was decoded, the waterfall stood still and the
frequency pool did not switch on (retuning waits for the next block). Now Live restarts the receiver's program (rtl_sdr;
arecord for the PMSDR and the radio) after 5 s without data. From the third attempt in a row it waits 30 s between
attempts and shows the notice *The stick delivers no data*; retuning (for example by the pool) ends the wait at once.
Once data has been flowing again for 30 s the notice goes away – since 1.8.271 also when it came from an earlier
Live session (for example before the pool was restarted); before, such a notice could stay for days. The status line under the waterfall says what is
happening, and the waterfall is greyed out meanwhile. If restarting does not help, the stick hangs on USB: from the
second attempt in a row (since 1.8.237) Live resets the main stick on USB – like unplugging it – at most every 10 min
(log `live_usb_reset`); with several sticks and no known main stick nothing is reset. While the receiver delivers no
data the frequency pool waits (*Pause: Receiver delivers no data*) instead of switching on – before, every switch
started rtl_sdr again at once. Second net: a continuous watch whose Live has passed nothing to
the decoders for 60 s is restarted. Log: `live_stall` (first attempt, then at most every 10 min), `live_stall_end`
(attempts, duration), `watch_hung`. If it happens often, the stick usually hangs on USB: plug it into the Pi directly
instead of the hub, use a short cable with a ferrite, check the power supply.

**Receivers occupied one by one, background search** (since 1.8.229): Live through the radio no longer holds a stick or
the PMSDR (it has its own lock, `data/live_trx.lock`): scheduled scans, *Scan now* and satellite passes run alongside,
Live through the radio also starts while a scan is running, and a continuous watch through the radio is not
interrupted by passes. With the pool running, the PMSDR and the stick that Live is not using **search the rest of the
pool in the background** (tick *Background search*, on by default): the PMSDR on shortwave, the stick from 24 MHz – so
also 2 m/70 cm entries. Each device runs its own session without a browser and only the SSTV recognition; no frequency
is listened to by two devices at once. If a background device finds SSTV on a frequency Live can hear and Live is
searching (or has been waiting 90 s without SSTV), Live takes it over (the radio is the better receiver; the status shows
*found by PMSDR*) and the device searches on; otherwise the device waits there itself, decodes and pushes the pictures
(for example the stick on 2 m while the radio listens on 20 m). With the background search on, Live stays on its own
device and leaves the others to it. Scans and passes come first: before a scan, a scheduled window, a requested scan or
a pass the scheduler asks for the devices (`data/bg_yield.json`, log `bg_yield`); the background search stops at once
and carries on 90 s after the scan or pass. *Scan now* releases them right away, and Live started on a device takes it
from the background search immediately. The pool card shows a line per device (searching/listening with the time left)
or *Background search paused: Scan*. Log: `pool_bg_on`, `pool_bg_off`, `pool_bg_failed`. Never transmit with a radio on
an antenna a stick is connected to – 10 W into an RTL-SDR destroys its input.

**Stick through rtl_tcp** (since 1.8.264): the pool and its background search retune the stick all the time. Before,
every switch meant stopping `rtl_sdr` and starting it again on the new frequency – a gap in which the stick delivered
nothing (taken from the listening time), the stick opened and closed on USB each time, and the restart was the moment a
stick was most likely to hang. Now the stick is opened once by `rtl_tcp` (part of the rtl-sdr package) and stays open;
Hesperos DX fetches the samples over a connection on the Pi itself and retunes with a short command. The first 0.6 s
after a switch are skipped (still the old frequency in the buffer). The automatic gain also sets its steps by command
instead of a restart. `rtl_tcp` listens on 127.0.0.1 only – nobody on the network can control the stick or listen in.
Still restarted (through `rtl_tcp` again): crossing 24 MHz (shortwave by direct sampling), FM broadcast (its own RDS
chain), a fixed gain changed by hand, a seek, and tuning by hand in Live. If `rtl_tcp` is missing or cannot open the
stick, the session carries on with `rtl_sdr` as before (log `live_tcp_failed`).

**Levels for the radio** (since 1.8.230): under *Set up* the **transmit level** (−50 to 0 dB below full scale, default
−30 dB) is applied to the SSTV audio itself – the FT-450 wants only about 60 mVpp at DATA IN, a USB sound card at full
scale gives many times that. Set it while test-transmitting into a dummy load so that the ALC meter hardly moves – since 1.8.232 with *🔊 Test level (10 s tone)* below the slider: a steady 1900 Hz tone at the set level (SSTV has a constant envelope, so it drives the radio exactly like a picture at the same level), followed by your callsign as FSK ID. It is checked like any transmission (transmitting allowed, password, home network, transmit band, no scan, no automatic mode), shows the seconds left and a *■ Stop* button, asks once per page load and logs as `trx_tx_start`/`trx_tx_end` with `image` = test and the level. The slider applies to the next test or transmission. The
**receive level** sets the capture control of the sound card (`amixer -M`, found by its capability, e.g. *Mic* on a
CM108 card) and switches the card's automatic gain off; it is applied when changed, when Live through the radio starts
and stays in the setting. While Live listens through the radio the card shows the input peak of the last 4 s in dBFS
(“too loud” above −3 dBFS). Without a capture control the receive slider is hidden. **Frequency pool:** the list is
sorted by frequency; with the radio set up, frequencies outside your ticked transmit bands are marked *listen only* –
the pool itself never transmits, and every transmission is checked against the transmit bands on the frequency the radio
reports. **MeshCore region search:** the button shows at once that the search is running (VFO wheel, button locked);
while it runs the dashboard uses the last region read from the node instead of waiting behind a repeater query. **Card backgrounds:** the reply card and the 73 card can each have their own background picture (*Choose own
background* in the card section, for the card chosen above; PNG/JPEG up to 5 MB, fitted to 640×496, part of the
backup); without one the CQ image is used as before. **Error messages** now mark the field they are about (“Label: …”
or a label in quotes) and open its section, instead of the field changed last; the transmit lock names the tick to set
(*Radio set up – allow transmitting*), and the password hints point to Settings → Access & view. Martin 2 and Scottie 2 send only 160 pixels per line; their pictures are now saved at 320×256 so they keep their
shape, and the overview shows decoded pictures without stretching them.

**Attended automatic mode** (since 1.8.231): *🤖 Automatic mode (attended)* in the *Send SSTV (radio)* section works
like WSJT-X – the station runs the sequence, you stay at the station and confirm every contact. *▶ Start automatic mode*
(home network and dashboard password only, radio set up with transmitting allowed, sound card set, CQ image uploaded)
starts Live through the radio if needed and stops the frequency pool. On the frequency the radio is set to it listens
10 s first (*listen before talk*: no CQ while SSTV is detected or the level is 10 dB above the quiet level), then
transmits your CQ image in the chosen SSTV mode (own decoder muted only while transmitting) and waits the **CQ gap**
(15–90 s, default 30 s) for a reply. A picture that arrives is shown with the callsign from its FSK ID as a suggestion;
you compare it with the picture, correct it if needed, set the RSV and press *✓ Confirm and reply* within **confirm
within** (60–180 s, default 90 s) – otherwise, or with *Ignore*, it goes back to CQ. Then the reply card goes out in the
other station's mode and the station waits about 2½ minutes for their card; without one it repeats the reply
(**repeats** 0–3, default 2). When their card arrives it transmits 73 and enters the QSO in the logbook
`data/sstv_qso.adi` (ADIF 3.1.4: call, date/time on and off, band, frequency, mode SSTV, RSV sent, own callsign and
locator, comment with the SSTV mode; download *⬇ Logbook (ADIF)*, last 10 QSOs in the box, part of the backup) – the
callsign is never confirmed over Telegram. Telegram gets a push with the picture for every reply and every finished QSO.
The **watchdog** (5–30 min, default 10 min) stops the automatic mode if you do not click anything – *👋 I'm here*,
confirming or changing a setting resets it. It also stops with *■ Stop automatic mode*, ■ STOP, tuning Live by hand,
changing the frequency on the radio (more than 500 Hz from where it started), `!stop` / `!live` from the answer bot or
when Live through the radio ends; after a restart of the Pi it is off. While it runs, sending by hand and the frequency
pool are locked. A scan or pass that needs the sticks delays the next transmission. Unattended automatic operation needs
its own callsign in Germany; this mode is meant for attended operation only. Log: `auto_on`, `auto_off`, `auto_set`,
`auto_busy`, `auto_reply`, `auto_confirmed`, `auto_ignored`, `auto_confirm_timeout`, `auto_repeat`, `auto_qso_failed`,
`auto_qso`, `auto_push_failed`, `auto_failed`.

**Secret commands just for you** (since 1.8.222): below the answer bot, *Just for you – secret commands* adds commands
that only your own node can use. They work by direct message only (in a channel the sender name is just text, anyone
could type yours), even when the answer bot above is off, are never in the help and get no answer from anyone else.
Enter your node there (search by name or start of the key; companions only, up to 3 – e.g. phone and handheld).

| Command | What it does |
|---|---|
| `!mesh` `[rep\|room\|sens\|chat]` | nodes heard in the last 24 h (adverts, plus nodes the companion counts as heard), newest first, own devices left out. Via mesh the count per kind and, in turns, the names with age as far as one message goes (`Rep 9: DB0ABC 2m, XY 9m · Sens 3: WX1 5m · Chat 20: …`); via Telegram up to 15 per kind, one line each with path and SNR. With a kind only that one. |
| `!tstmsg` | sends a test message via Telegram (or ntfy); the mesh answer says whether it went out, was refused or Telegram is not set up – which also tells you from the mesh whether the Pi has internet. |
| `!smah` | flood advert of the Hesperos companion. |
| `!smar` `[name]` | flood advert of the room server – on the HAT (through openHop, since 1.8.302, needs *Allow transmitting*) or on USB (its console command `advert`). The one on the HAT comes first; with several, part of the name picks one. |
| `!nolimit` `[aus\|off]` | switches the answer bot's test mode (1 h without limits) on – or off again, same as the button. |
| `!cmds` | the list of these commands. |
| `!net` | internet, Telegram reachable, normal or fallback Wi-Fi with signal, dropouts today – never a network name (since 1.8.226). |
| `!sys` | Pi temperature, load, free storage, undervoltage, last backup (or its error), uptime. |
| `!log` | errors and warnings of the last 24 h and the last entry; via Telegram the last 10. |
| `!hinw` | open notices; via Telegram with their text. |
| `!logtg` | the log of the last 24 h (warnings and errors) as a file to Telegram (no mail). |
| `!diag` | the diagnostic package to Telegram, at most every 10 minutes (up to 45 MB; it then lies on Telegram's servers). |
| `!scan` | scan now; if Live or the continuous watch runs, it asks first – confirmed, Live pauses like for a schedule and carries on on the same frequency afterwards. |
| `!live` `<MHz> [mode] [bis HH:MM\|2h]` · `!live fav <no.\|name>` | starts Live as continuous watch (whole numbers from 1800 are kHz); the mode else as for *listen to a hit* from the band plan, the receiver by frequency (PMSDR on shortwave if present), restricted ranges still apply; to listen use *Listen* in the dashboard. |
| `!wache` | the same as `!live`. |
| `!stop` | ends Live or the continuous watch (asks first). |
| `!pause` `<3h\|90m>` · `!pause aus` | pauses the scans (asks first; at most 7 days; passes, Live and the watch go on) – a notice in the dashboard shows it, `data/scan_pause.json`; `!pause aus` resumes. |
| `!reboot` | restarts the Pi (asks first, 8 s later, so the answer still goes out); once the companion is connected again it sends you "Hesperos wieder da". |
| `!ja` | confirms a question within 60 seconds. Questions always come via the mesh, even if the command answers via Telegram. |

Per command you tick where the answer goes – *Mesh*, *Telegram* or both, at least one. Via Telegram the 150-byte limit
does not apply, and since 1.8.223 lists (`!mesh`, `!cmds`) come as a striped table – rows alternately light and dark –
using Telegram's rich messages (`sendRichMessage`, Bot API 10.1, June 2026; node names from other devices are escaped).
If Telegram refuses the table (older interface, format error), the same answer goes out as plain text and the log says
why (`tg_rich_failed`); with ntfy it is always plain text. If Telegram cannot go out right now (no internet, not set up), a short answer comes via the mesh
instead, so a command is never swallowed; answers are not queued for later. Flood adverts go out at most every
10 minutes per node (every repeater in the mesh forwards them); test mode lifts that.

How you are recognised: by your node's key, not its name. The companion decrypts a direct message only with the key it
shares with that contact, so only whoever holds your node's private key can write as you. Two more guards:
- *Recorded and sent again:* each command's send time must be newer than the last one accepted (kept in
  `data/meshbot_owner.json`, survives restarts), and when the Pi's clock is set (NTP, checked like
  `timedatectl`'s *NTPSynchronized*) at most 10 minutes off it. If your device's clock is wrong, the bot tells you so
  – only you. Without a set clock (no internet after booting) only "newer than the last one" counts.
- *Same key start:* a direct message reports only the first 6 bytes of the sender's key; if the Pi knows two nodes
  with the same start, the secret commands do not work and the log says why.

Anyone else sending one of these commands gets no answer, as for an unknown command; the log notes it once an hour
(`mesh_bot_denied`), and three tries within 10 minutes block the sender with the answer bot's levels. Every command
run is logged (`mesh_bot_owner`: command, sender, answer via). The settings (your nodes, the ways per command) are in
the settings file and so in every backup; `data/meshbot_blocks.json` and `data/meshbot_owner.json` are in the backup
too (since 1.8.222; your node's key is public). 

**To the website** (since 1.8.115): *Send to the website* in the MeshCore card sends what the MeshCore devices
on the Pi send and receive to the WordPress plugin "DO1GMT LoRa Monitor" (version 0.10.0 or later) – directly, no
MQTT server needed. You choose what goes out, as a fixed set of choices:
- own messages in public channels (including the bot's answers) and own adverts;
- received messages in public channels (Public and the #channels);
- heard adverts (name, type, position);
- device values of companion, room server and repeater: at most every 15 min, once an hour (default), every 3,
  6 or 12 hours, once a day, once a week or once a month (*Device values at most*). Untick *Device values* to stop
  them. The time of the last delivery per device is kept in `data/wpmesh_stats.json`, so a restart does not send
  again early.
- **map** (since 1.8.117): every 15 min the heard nodes that announce a position (full public key, type, hops,
  SNR, last heard – last 30 days, plus the own node if it announces a position) to the WordPress plugin
  "DO1GMT Mesh Map" (6.0.0 or later, `POST /wp-json/do1gmt-mesh/v1/nodes`). A node that is also on the MeshCore
  world map becomes one point there.

Direct messages, private channels and notice board posts are never sent – and since 1.8.260 no channel message that is
one of the answer bot's secret commands (`!mesh`, `!sys` …, sent or received; they only work as direct messages
anyway, but typed into a public channel they would have shown up on the website). Since 1.8.261 the plugin itself
is in this repository (`share/wordpress/do1gmt-lora-monitor`, version 0.10.3): it does not store such text packets
either – also from MQTT or an older Pi – and no longer shows or counts the ones already stored (nothing is deleted;
the backend diagnostics still show everything). The packets use the JSON format of the
Meshtastic MQTT bridge (`from`, `to`, `type`, `payload`, `rxRssi`, `rxSnr`), and the topic ends in `!<ID>` of the
device on the Pi. In the plugin, enter these IDs as node IDs (match mode "gateway"). Access is the same as for the
website card *Website (WordPress)* (address, user, application password). Packets are collected in RAM and sent once a minute in batches
of up to 200. Without internet they wait up to 1 h; nothing is written to the SD card. *Check connection* tests both
plugins (as far as chosen) and sends the map right away.

| | |
|---|---|
| ![LoRa Monitor on the website: packet counts, filters and the packets of the bot node](docs/screenshots/wp-mesh-monitor.png) | ![Mesh Map on the website: MeshCore nodes on the map and as cards with distance](docs/screenshots/wp-meshmap.png) |
| The website with "DO1GMT LoRa Monitor": counts, columns and types to show, a block per node (here the bot node with adverts, positions and its answers) | The extension "DO1GMT Mesh Map": the nodes on a map, filters by age, distance, hardware and source, cards sorted by distance (the own location is blurred here) |

## Data sources

- Orbital elements: [CelesTrak](https://celestrak.org) (fallback: AMSAT).
- Callsign → DXCC entity: the country file CTY.DAT by Jim Reisert AD1C, [country-files.com](https://www.country-files.com)
  (only with the Wavelog logbook connected; fetched once a month).
- Repeaters and locators of heard stations (optional, with your own free key): [afu.tools](https://afu.tools/api),
  compiled from [repeatermap.de](https://repeatermap.de), [FM-FunkNetz](https://fm-funknetz.de),
  [PSK Reporter](https://pskreporter.info/) and the [Reverse Beacon Network](https://www.reversebeacon.net/). The
  sources each answer names are shown wherever the data appears (hit card, repeater list, stations, map).

### Logbook: Wavelog (optional)

*Settings → Services & sharing → Logbook (Wavelog)* connects your own [Wavelog](https://www.wavelog.org): enter its
address (as in the browser, e.g. `https://log.example.org`; without `https://` it tries https and then http) and an
API key that is **read only** (Wavelog: user menu → API), then *Check connection*. Wavelog's version and your station
locations appear as ticks – tick the ones that are yours. Hesperos never writes anything to the logbook.

**API v2** (since 1.8.97, Wavelog 3.1 or later): a key that starts with `wl2_` is recognised by itself and used with
the v2 API (`Authorization: Bearer`, `/api/v2/token`, `/api/v2/station`, `/api/v2/qso?format=adif` page by page from
`since_id`); any other key keeps using v1. A v2 key needs the rights *qso:read* and *station:read* – a missing right,
an expired or an invalid key is reported in plain words. The card shows until when the key is valid; two weeks
before it expires a notice appears, and it goes away once a new key is entered.

- **Fetching:** every 15 minutes, hourly (default), every 3 hours, once a day or not at all – each time only the
  QSOs since the last fetch (`api/get_contacts_adif` with `fetchfromid`, per station location). Once a night
  (02–05 local time of the Pi) everything again, so confirmations (LoTW, card, eQSL), corrections and deleted
  QSOs arrive too. *Fetch now* and *Fetch everything again* do it at once.
- The QSOs are kept in the table `wl_qso` of the database (call, time, band, mode, locator, DXCC, zones, state,
  county, IOTA/POTA/SOTA/WWFF, satellite, confirmations …); each gets its DXCC entity from the country file
  CTY.DAT (fetched once a month to `data/cty.dat`) – the same assignment the heard stations will get, so "heard
  but not worked" (next steps) matches. WAE/CQ-only entities (Sicily, Shetland …) count for their DXCC country.
- The card title shows QSOs, entities worked and confirmed (LoTW or card).
- **Heard but not worked:** every heard callsign gets its entity from the same country file and is compared with
  the logbook. *Heard → Stations* marks **★ new entity** (not in the logbook at all), **new on 40m** (entity worked,
  but not on that band) and **✓ QSO** (this callsign is in the logbook; the tooltip says whether the entity is
  confirmed). The filter *Logbook* there shows only *new entities or bands*, *new entities only* or *callsigns never
  worked*. *Overview* gets a tile *New for the logbook* (entities and bands heard in the last 24 h that are missing,
  tap = the filtered station list). *Report by mail / push / Telegram* in the card adds the watchlist event *New
  entity heard* or *New entity or band heard* (30 min quiet time; scan hits and Live). Without QSOs in the logbook
  nothing is marked – otherwise everything would be "new".
- **Heard → Logbook** (only with QSOs): QSOs, entities and grid squares worked and confirmed, a table per band
  (QSOs, entities, confirmed, grids), a band filter, a **map of the grid squares** (green confirmed, teal worked,
  amber heard by Hesperos in the last 30 days but not worked yet) and **missing details** – QSOs without locator,
  unconfirmed (neither LoTW nor card) or whose entity cannot be assigned, as a list with paging. Read only:
  complete or confirm them in Wavelog, the next fetch brings it in.
- **Propagation** (same section): for a chosen band, per continent and hour (UTC or local time, as set) your QSOs
  from the logbook (all years) and, below, the callsigns Hesperos heard in the last 7/30/90 days; the current hour
  is marked and a line says where your QSOs went at this hour and what Hesperos hears now.
- **Awards & contests** (same section): progress from the logbook for DXCC (100), 5BDXCC (80/40/20/15/10 m),
  WAZ (40 CQ zones), WAC (6 continents), WAS (50 US states, with US QSOs) and VUCC grid squares on 6 m / 2 m /
  70 cm – confirmed (LoTW or card) against the target, worked as a lighter bar, what is missing and what is worked
  but not confirmed. **Heard now** marks entities, zones and continents you still need that Hesperos heard in the
  last 24 h (tooltip: the callsigns). Closest to completion first. With the afu.tools contest calendar switched on,
  the contests of the next 7 days on the bands you work are listed below.
- Unticking a station location removes its QSOs from the Pi; *Remove key* removes the key and all fetched QSOs;
  another address = another logbook, the fetched QSOs are dropped. Your Wavelog stays untouched in every case.
- Not reachable: the card shows the reason; after more than a day a notice appears, it clears itself with the next
  successful fetch.

The key is handled like the afu.tools key: never shown in the dashboard, never logged, not written into the simple
backup (only into the encrypted credentials). The address of the Wavelog is not logged either.

### afu.tools (optional)

*Settings → Services & sharing → afu.tools*: enter the free API key from your [afu.tools](https://afu.tools) account and a radius
(10–200 km). Below the key, tick what Hesperos fetches from afu.tools – every part can be switched off on its own,
so only what you want appears (repeaters and locations are on; parts added later start switched off – radio weather and the
contest calendar can also be switched on right in *Reception → Radio weather & contests*, since 1.8.284). Once a day the Pi fetches the repeaters around your locator (one request, cached in
`data/afutools_repeaters.json`; again at once after changing key, locator or radius; after a failure at most once an
hour). Then
- a hit on a repeater output shows the repeater – callsign (linked), site, distance, mode, CTCSS tone – as a 📡 badge
  and a line in the card, with the sources;
- *Settings → Station → Own frequencies* lists *Repeaters nearby* (band filter, 25 per page): ★ *add* takes one over as an own
  frequency (FM as FM, DMR/D-Star/C4FM as digital voice; ATV and outside the band plan cannot be added).

Sources are named as afu.tools requires, in short form: "Sources: afu.tools · PSK Reporter · Reverse Beacon Network
…" – each name up to its first bracket or comma, the same name once; the full wording is in the tooltip, every link
(new window) stays.

The key is sent as `X-API-Key`, never shown in the dashboard, never logged, not written into the simple backup
(only into the encrypted credentials) and removed together with the cached repeaters by *Remove key*. Without a key
nothing is fetched and everything works as before. **Radio weather** (switch it on below the key): a card on the *Scan* page with solar flux, sunspots, Kp (with
"very quiet" … "storm"), A, MUF over DL (measured or modelled), X-ray, noise level and day/night in DL; afu.tools'
short assessment; per band *now / day / night* (good, fair, poor, closed) and – measured from RBN and PSK Reporter
over the last 30 minutes – to which continents signals from DL are being heard and by how many receivers;
Fetched every 30 minutes (two requests), sources below the card (NOAA SWPC, GFZ,
GIRO, RBN, PSK Reporter).

The card *Sporadic E & aurora* beside it (since 1.8.291, same data, no extra request) shows per band 6, 4 and 2 m the
rating and a bar: how close foEs measured over Germany is to the value from which the band opens (10, 14 and 29 MHz).
The rating itself uses the highest value in Europe within the last hour. Below that aurora with Kp and the northern lights
over northern Europe in per cent.

**Tropo** (since 1.8.291, independent of afu.tools, off by default): a card of its own with a switch. It estimates extended
range on 2 m, 70 cm and 23 cm for now and the next 48 hours. Hesperos fetches temperature, humidity and height of several
pressure levels from [Open-Meteo](https://open-meteo.com/) (DWD ICON model, free for private use, no key, CC BY 4.0) every
3 hours, works out the radio refractivity (ITU-R P.453) and looks for the steepest gradient in the lowest 2 km above ground.
About −40 N/km is normal; *slightly raised* starts at −79, *raised* at −110, *strong* at −157, where waves are trapped in a
duct. The levels are some 200 m apart, so thin layers near the ground can be missed: an estimate, not a measurement. Only the
centre of your grid square (4 characters) is sent, never the exact locator. If a fetch fails, the last forecast stays.
Log: `tropo_set`, `tropo_fetched`, `tropo_failed`.

**Contest and DX calendar** (switch it on below the key; fetched once a day): a card *Contests & DX* on the *Scan*
page – contests running now and in the next 7 days (time, name linked to the rules, modes, bands) and DX activities
running now or starting within 14 days, rare ones first with their rarity (*unusual*, *rare*, *very rare* – why, in
the tooltip); long-running special callsigns that are common are left out. The scan history notes "🏁 Contest: …"
for runs during a contest on one of their bands (explains crowded bands and many hits), and *Stations* marks a heard
callsign that is an announced DX activity with a *DX …* badge. Sources below the card (contest organisers, DARC,
ADXO, DX calendars, Club Log, LoTW, RBN …).

**Rare DX spots** (switch it on below the key; fetched every 10 minutes, one request): afu.tools' spots from the
Reverse Beacon Network of the last hour, only those rated *unusual*, *rare* or *very rare*; each callsign/band is
kept for two hours. When Hesperos hears such a callsign (also with /P or an SSID), *Stations* shows a 🔥 *rare*
badge and the hit card a 🔥 badge with the callsign (entity and reason in the tooltip). The threshold is selectable
(default *rare*); the checkbox *report by mail / push / Telegram* adds the watchlist rule *Event → Rare DX station
heard* (30 min quiet time; it fires on scan hits and in Live).

**Line of sight to repeaters** (switch it on below the key; Germany only): for every repeater site and band in
*Repeaters nearby* afu.tools checks once whether terrain blocks the path, using the federal elevation model DGM200
(© GeoBasis-DE / BKG), effective earth radius 4/3 and the first Fresnel zone. The list gets a column *Sight* –
👁 *clear*, ◐ *tight* (Fresnel zone cut), ▲ *blocked* – and a hit on a repeater output shows the same in its
repeater line; tap the symbol for a small terrain profile (terrain, line of sight, lower edge of the Fresnel zone,
points in the way). At most 15 queries per quarter hour; results are kept, because terrain does not change – asked
again only for another own location, antenna height or a moved repeater. Your antenna height above ground is
set in the card (default 10 m); repeater antenna heights are not known, 30 m is assumed. A six-character locator
is coarse for this (about 4.6 × 2.3 km), so the card takes an optional **precise location** (eight-character
locator, about 400 × 200 m). It stays on the Pi: it is never shown in the dashboard, never logged and not written
to the simple backup (only to the encrypted credentials); it is sent to afu.tools because the query needs it.

**Locators for heard stations.** Many stations (FT8 outside CQ calls, CW, RTTY) never send a locator. With a key
the Pi asks afu.tools (`/qth`) for their location as reported to PSK Reporter or the Reverse Beacon Network –
never from the callsign register: every 15 minutes at most one request for up to 100 callsigns heard in the last
30 days (APRS SSIDs and /P etc. reduced to the base callsign); found ones are asked again after 7 days, unknown ones
after 2 days. *Stations* then shows them with `≈ locator` and `≈ distance` (tooltip: source and age), the map as
pale dashed points, each with the sources. A locator the station sends itself always wins. *Remove key* deletes
these locators too.
- TMC traffic messages: *Location Code List* LCL 22.0 and *Event Code List* ECL 4.01 of the
  Bundesanstalt für Straßenwesen (BASt), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/);
  converted to `share/tmc/` (see the README there).
- Beacon list for the beacon pool: the VHF & up beacon database of the IARU Region 1 VHF beacon coordinator
  ([github.com/IARU-R1-C5/beacons](https://github.com/IARU-R1-C5/beacons), new table and the list as of 2024), reduced to
  call, frequency, locator, place, status, keying and digital mode in `share/beacons/` (see the README there; rebuilt
  with `devtools/beacon_list.py`). Nothing is fetched at run time.

### Parks & summits (POTA/SOTA, optional)

*Settings → Services & sharing → Parks & summits* (since 1.8.102): when switched on, the Pi fetches the running
activations every 10 minutes from POTA (`api.pota.app/spot/activator`) and SOTA (`api-db2.sota.org.uk`, older
`api2.sota.org.uk` as fallback) – no account, no key; both are run by volunteers, so Hesperos asks rarely. A spot
counts for 60 minutes; `/P`, `/M` and prefixes do not matter. If Hesperos hears an activating station, a 🏞 POTA /
⛰ SOTA badge with reference, name, frequency and mode appears at the station, the hit and on the overview; the
watchlist event *POTA/SOTA activation heard* (tick in the card) reports it by mail, push or Telegram. If one service
fails, the other one still counts. The spots are kept in memory (`/dev/shm`) – nothing is written to the SD card;
switching off removes them at once.

With an afu.tools key, the part *POTA parks and SOTA summits nearby* fetches the references within your radius
once a day (`/api/v1/spots`); the map under *Heard → Stations* gets the view **Parks & summits**: parks (green) and
summits (brown) nearby, and running POTA activations as large markers.

**When afu.tools refuses** (since 1.8.266): the log shows afu.tools' own reason next to the code (for example
`afu.tools antwortet mit 422: limit: …`). After an error every afu.tools part waits an hour before asking again; a 422
("request not acceptable" – asking again would not help) waits a day, or until your locator or radius changes. Before,
parks & summits and repeaters asked again every 15 minutes when there had never been a successful fetch.

## Legal

Hesperos DX only receives. Which transmissions you may listen to, record and decode depends on the
law of your country.

### Restricted bands

Bands whose reception is forbidden in many countries – such as the **airband** – are marked
`"legal": "restricted"` in the band plan. **By default they are switched off completely:** they do
not appear in the dashboard, are never scanned, live listening and the seek function skip them,
and old hits from these bands are hidden.

Only where the law of your country allows it, you can enable them in `config/scanner.json`:

```json
"allow_restricted_bands": true
```

They then appear under *more* (German UI: *weitere*), marked with ⚠. In **Germany** listening to the airband is not
allowed (§ 5 TDDDG, formerly TTDSG) – leave the setting at `false` there. You are responsible for
the bands you enable.

## Testing without hardware

`devtools/selftest.sh` checks about 40 areas against simulated signals and fake receivers – satellite passes
with Doppler, SSTV, FT8, APRS, RDS/TMC, NAVTEX, weather fax, EiBi, the scan/satellite/live sharing of the stick,
backups, notifications – in a temporary copy; your own installation is not touched. See
[docs/testing.md](docs/testing.md).

## Credits

- Pass prediction: [sgp4](https://pypi.org/project/sgp4/) · orbital elements: [CelesTrak](https://celestrak.org), [AMSAT](https://www.amsat.org)
- FT8/FT4: [ft8_lib](https://github.com/kgoba/ft8_lib) by Karlis Goba, YL3JG
- APRS/POCSAG: [multimon-ng](https://github.com/EliasOenal/multimon-ng)
- Satellite frequencies and status: AMSAT, ARISS, SatNOGS DB

## License

GNU General Public License v3.0 – see [LICENSE](LICENSE).

## About the name

Until version 1.8.06 the project was called **HamScanPi**. Since 1.8.08 the GitHub repository is
`do1gmt/hesperos-dx` (GitHub forwards the old address; installed Pis switch to the new one with their next update)
and the publishing file is `hesperos-publish.sh`. The technical name is **HesperosDX** (`hesperosdx` where Linux
wants lower case). Since 1.8.15 the services are `hesperosdx-*` (with the helpers, sudo rule, `/mnt/hesperosdx-usb`,
`-nas` and `/etc/hesperosdx/`) and the WordPress plugin folder is `hesperosdx-sstv-galerie`; the update switches
safely – the old services are only removed once the new ones run and the dashboard answers, otherwise the old ones
keep running. Since 1.8.16 the address is `hesperosdx.local` (without a station name of its own), since 1.8.17 the
program folder is `~/HesperosDX` (the old path `~/hamscanpi` stays as a link; stored paths in the database are
rewritten), since 1.8.18 backups are in `HesperosDX-Sicherungen` and named `hesperosdx-backup-…` (old files and
folders are still listed and can be restored). Station names that were left at the old default "HamScanPi" count as the default.
