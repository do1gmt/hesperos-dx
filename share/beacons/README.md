# Beacon list

Used by `bin/beacons.py` for the beacon pool: the button "Baken im Umkreis eintragen" (add beacons nearby) picks the
beacons from this list that are marked as operational, lie within the chosen radius of your own locator and within the
range of the RTL-SDR stick. The distance is computed on the Pi – the locator is not sent anywhere. Pasted lines are
completed from it, too (locator, place, digital mode for the listening time).

| File | Content | Source |
|---|---|---|
| `iaru_r1.csv` | IARU Region 1 VHF & up beacons from 24 MHz to 1.766 GHz: call, frequency (kHz), locator, place, status, keying, digital mode | IARU Region 1 VHF beacon coordinator, [github.com/IARU-R1-C5/beacons](https://github.com/IARU-R1-C5/beacons) – `beacons.xls` and the list as of 2024 (`historical_data`) |

Only the columns Hesperos needs were kept – no names or e-mail addresses of beacon keepers. Where the new table and the
2024 list both have a beacon (same call on the same band), the new table wins.

Status: `O` operational, `M` maintenance, `P` planned, `T` temporarily off, `X` off the air, `?` unknown.

To rebuild after an update of the database (needs the Python package `xlrd`, development machine only):

```
git clone https://github.com/IARU-R1-C5/beacons /tmp/beacons
python3 devtools/beacon_list.py /tmp/beacons
```
