# Testing without hardware

## Self test

```bash
devtools/selftest.sh
```

The self test copies the repository to a temporary directory (your installation is not touched), runs about
40 sections against simulated signals and fake receivers and prints `ok` or `FEHLER` per section:

| Area | Sections |
|---|---|
| Satellites | pass prediction and scheduling (1), ISS 70 cm SSTV + repeater with Doppler (2), three satellites in one recording (3), long pass memory (6), Meteor LRPT test satellite (13), directional antenna beam (16), ISS APRS on 437.825 (22) |
| Shortwave and decoders | shortwave SSTV incl. missed start (5), callsigns from decodes and ADIF (7), packet data, CW, RTTY (18), shortwave with the stick by direct sampling (20), live decoders: APRS stream, FT8 slot, CW, RTTY, SSTV (23, 24), memory of long HF recordings (28), NAVTEX with FEC, weather fax with phasing, DWD RTTY 450 Hz (36) |
| FM broadcast | RDS from a noisy FM signal (9), TMC with the German location table (10), RBDS and further countries (25) |
| Stations | station overview per callsign and map with all stations (31), PSK Reporter packets (8), WSJT-X UDP output with outage and catch-up (34), own id per band and test packet on the last band (130) |
| EiBi | schedule: season, times and days, transmitter sites, upload, offline (35); EiBi chip in the scan with carrier measurement (38) |
| Scan and receiver sharing | schedules (8), update waits for a free window (14), stick hangs / short glitches / FT8 false alarm (15), mixed operation: releasing the stick, hanging scan, arming delay (30), run exit codes (33), "new in last run" and the last-run filter (37), scan request blocked by a lock (40) |
| System | update by git: publishing and `bin/update.sh` (45, switch to the new repository name 67, Live notice on every tab, card layout across columns, test packet without own callsign 68, USB stick unplugged and back, diagnostics name 69, Wi-Fi search list 70, backup folder follows a renamed station 71, publishing only the changes 72, SSTV events 73, Live favourites 74, services renamed with fallback 75, name in the network 76, program folder moved 77, backups renamed 78, name suggestion for Live favourites 79, schedules: status, scan at the start of the window, Live pauses 80, view profiles on the Pi 81, foreign websites refused, credentials only encrypted, fewer SD writes 82, documentation without old names 83, images from Live 84, system updates 85, every command route reads its request 86, unchanged state not rewritten and SQLite side files kept 87, stuck stick on short wave: time limit, USB reset, stack of the scanner 88, callsign alert from Live 89, hits page by page 90, saving while typing 91, antenna per activity 92, requested scan waits for a pass 93, antenna per schedule 94, swapping sticks 95, restart after a system update 96, folded cards with state 97, SSTV event alert 98, cleanup in the background 99, English texts of new notices and cards 100, every log event described, decimal point in English 101, decode hint and EiBi line 102, proxy on the Pi needs login, remote access guide 103, MeshCore node on USB with a simulated node 104, language switch waits for the profile 105, mesh watchlist rules 106, mesh node configuration (button below the status line) 107, heard stations per page 108, room server on USB 109, notice board and room server configuration (button below the status lines) 110, fixed USB port vs. more devices 111, two MeshCore cards and heard nodes per page 112, own frequencies 113, no false scan hang after a scheduler restart 114, APRS in every FM hit 115, diagnostics notice on phones and satellite fold button 116, new notice board posts with the card folded 117, MeshCore messages page by page 118, info boxes on screen, update button without updates, coloured MeshCore channels 119, MeshCore adverts 120, writing, replying and announcing from the dashboard 121, afu.tools repeaters 122, afu.tools locators for heard stations 123, toggles as buttons and stick colours 124, afu.tools switches and short sources 125, radio weather 126, contest and DX calendar 127, rare DX spots 128, line of sight to repeaters 129, Wi-Fi short dropouts counted instead of reported 131, MeshCore lists in one block and 5/10 per page 132, orbital elements: notice, retry, button, decayed satellite 133, status card stays current 134, moving cards on phones where columns dissolve, messages at the top 135, stop after a power cut until released 136, SSTV events for ground stations with several frequencies 137, SSTV callsign, keep on cleanup, backup and ADIF 138, tabs by task with sections 139, start tab Overview 140, cards load when open and pass list 141, settings groups and search 142, backup with ticks 143, Wavelog logbook and country file 144, empty columns 145, heard but not worked 146, logbook overview 147, propagation 148, full/half width 149, awards and contests 150, narrow SSTV modes 151, backup to a server or cloud 152, overview rebuilt and hourglass for long jobs 153 and its fixed layout, Wavelog API v2 154, settings saved at the same time 155, installer get.sh 156, MeshCore answer bot 157, two Wi-Fi adapters 158, parks & summits 159, satellite pass during a continuous watch 160, Wi-Fi check when the router ignores pings 161, files sent in pieces and memory jumps logged with their cause 162, Nextcloud spool on disk, WSJT-X test after a restart, backup clock, folds kept open 163, answer bot in several channels but never Public, satellite priority back to default with statistics 164, propagation line and node IDs 165, answer bot language and plausible transit time 166, MeshCore to the website 167, its minute loop in the web server 168, MeshCore map to the website 169, backup progress 170, deleting single backups and sizes at every tick 171, overview from the cache 172, backup targets kept when switching and view choices remembered 173, leftover rclone spool folders cleared 174, spinner on backup download 175, private MeshCore channels 176, Nextcloud file name/progress and device-value interval 177, MeshCore settings tab 178, overview never stuck / phone header 179, room server settings 180, notice board delete and device tabs 181, next passes on the overview 182, companion settings 183, priority 0 greyed and hidden 184, fewer SD writes: access log, view profile, Wi-Fi list 185, scan progress in RAM 186, Live callsigns collected and fsync only at checkpoints 187, MeshCore under Reception 188, Messages tab 189, FT8/FT4 without I/Q recording 190, narrow recordings 191, VFO knob while waiting 192, spectrum and audio on demand 193, evaluations only new hits 194, stick lock and history without double counting 195, time lists, priority 0 hidden, logbook tile 196, band profiles 197, reload after an update 198, SSTV on all frequencies 199, coloured MeshCore tab rows 200, schedules with a profile 201, schedule period, MeshCore write tab and answer bot without ! 202, SSTV on 6 m/2 m/70 cm, answer bot without ! and !ping position 203, answer bot limits and blocking 204, !ping without repeater chain 157, MeshCore node search, contacts and mouse-over 205, node on the map and radio route 206, advert-only nodes, first tab, date picker and sharper weather fax 207, telemetry, schedule details, decimal sign and utility retuning 208, browser back, contacts tab, map in the node card 209, continuous RTTY, SD writes of all processes, node card below the row 210, next passes without "not selected", contact card below the contact, telemetry with the default password, QTH from the own node, route in the node card 211, no mail for an update found by hand, node card keeps the scroll position and closes on a tab switch 212, journal per service, bot answers with @[name] in channels, lists without jumping 213, nodes that want a password remembered, schedule order 214), system values and history (11), SDR sticks by serial number (12), backup and restore (17), notices and notification rules (19), band plan per country (21), offline notifications (26), unattended watch (27), watchdog, rescue page, diagnostics (29), antenna profiles (32), new network / IP address (39) |

Some sections need `multimon-ng` and `ft8_lib` (both set up by `install.sh`). `pysstv` (MIT licence), which generates the SSTV test signals, is bundled in `devtools/vendor/` – nothing to install.

## Tools

| File | Purpose |
|---|---|
| `devtools/make_tles.py` | valid synthetic TLEs for all catalogue satellites (epoch = now) |
| `devtools/sim_pass.py` | simulated pass as uint8 I/Q at 960 kS/s: SSTV, FM tone, APRS packets, carrier – Doppler per satellite |
| `devtools/test_hf_sstv.py` | shortwave SSTV through `sstv_watch` with a fake receiver |
| `devtools/robot72.py` | Robot 72 encoder (pysstv only has Robot 36) |
| `devtools/fakebin/rtl_sdr` | stands in for `rtl_sdr`: noise in real time, honours `-n` |
| `devtools/narrow_sstv.py MODE out.wav [offset]` | narrow MMSSTV modes (MP73-N … MC180-N) with N-VIS header and test chart, optional mistuning |
| `devtools/wavelog_fake.py PORT` | stands in for a Wavelog (`api/version`, `api/station_info`, `api/get_contacts_adif`, key `testkey`) and serves a small country file under `/cty.dat` |

Run the dashboard without hardware:

```bash
PMSDR_FAKE_HW=rtlsdr,pmsdr python3 bin/webapp.py 8090
```

`bin/sat_pass.py --sats <channels> --test FILE.u8 --start UNIXTIME` replays a recorded or simulated
pass instead of using the stick.

## Recovering an interrupted satellite pass

If the analysis of a pass is interrupted (power loss, out of memory), the raw per-channel files
`recordings/.sat_<channel>_<pid>.raw` stay behind. `python3 bin/sat_recover.py --list` shows them,
`python3 bin/sat_recover.py` analyses them like a normal pass (SSTV, APRS, voice) and deletes them.
