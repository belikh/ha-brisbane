# Brisbane City Council

Home Assistant integration for Brisbane City Council, Queensland. All feeds are public and token-free, so you need no API keys, add-ons, or MQTT broker.

## What you get

- **Waste**: per-property red, yellow, and green bin dates, bin day, this week's bins, kerbside large item put-out and collection dates, put-out-tonight alerts, and the `Waste collection` calendar.
- **Emergency**: live QFD bushfire warnings, QLDTraffic road incidents, active Brisbane planned temporary road occupancies for your suburb or ward, and dynamic map pins.
- **Flood and rain**: nearest BCC rainfall gauge (1 h and 24 h totals) and stream-height gauge with flood thresholds, margin to minor flooding, and `Local flood alert`.
- **Coast and water**: nearest QLD DESI storm-tide gauge, wave buoy, BCC recreational waterway enterococci site (`CFU/100 mL` and risk band), and 7 Seqwater dams (Wivenhoe, Somerset, North Pine, Leslie Harrison, Enoggera, Gold Creek, Lake Manchester).
- **Community**: upcoming Council events (next 7 days), `Council events` calendar, and nearest Resource Recovery Centre, library, swimming pool, off-leash dog park, and active ferry terminal.
- **Property**: Council ward and suburb resolved spatially from boundary polygons.
- **Holidays**: `QLD public holiday`, `QLD school holidays` (filtered to `School Holidays` periods), and the `QLD holidays` calendar.

## Setup

1. Install **Brisbane City Council** from HACS and restart Home Assistant.
2. Open **Settings > Devices & Services > Add integration** and select **Brisbane City Council**.
3. Pick your Home Assistant zone, radii, and optional Brisbane property ID or street address, then confirm the matched schedule.

You can adjust the zone, radii, waste property, and polling intervals anytime under **Configure** or **Reconfigure**. Full documentation is in [README.rst](https://github.com/belikh/ha-brisbane#readme).
