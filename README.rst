.. raw:: html

   <p align="right">
     <picture>
       <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/belikh/design/latest/packages/graphics/logo/jupiter-logo-dark.svg">
       <img alt="jupiter.au" src="https://raw.githubusercontent.com/belikh/design/latest/packages/graphics/logo/jupiter-logo-light.svg" width="260">
     </picture>
   </p>

   <h1>Brisbane City Council</h1>

.. meta::
   :description: Home Assistant integration for Brisbane City Council, Queensland: per-property red, yellow and green bin calendars, kerbside large item collection, rainfall and stream gauges, QFD bushfire warnings, road disruptions, DESI storm tides and wave buoys, enterococci water quality, Seqwater dams, events, local facilities, and QLD holidays.

Home Assistant integration for **Brisbane City Council**, Queensland. Every feed is public and token-free, so you need no API keys, add-ons, or MQTT broker.

`Install`_ · `Configuration`_ · `Entities`_ · `Automations`_ · `Develop`_

|

.. raw:: html

   <p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-dark.svg"><img alt="" src="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-light.svg" width="50%"></picture></p>

Install
-------

1. In HACS, add a custom repository: ``https://github.com/belikh/ha-brisbane``, type **Integration**.
2. Install **Brisbane City Council** and restart Home Assistant.
3. Open **Settings > Devices & Services > Add integration** and select **Brisbane City Council**.

|

Configuration
-------------

Setup runs as a two-step flow with native **Reconfigure** and **Options** support.

.. list-table::
   :header-rows: 1

   * - Step
     - Fields
   * - |pin-l| |pin-d| Location
     - Home Assistant zone (default ``zone.home``), local incident radius (1 to 50 km, default 5 km), bushfire warning radius (5 to 100 km, default 25 km), and an optional Brisbane property ID or street address for bin dates.
   * - |check-l| |check-d| Confirm
     - Review the matched property ID, bin day, and next red, yellow, and green bin dates. You can enter a different property or clear the field to keep suburb-level kerbside large item dates only.

You can adjust the zone, radii, waste property, and tiered polling intervals (Emergency: 10 min, Coast & Water: 30 min, Community & Waste: 6 h) under **Configure** or **Reconfigure**. Seqwater dam levels refresh every 6 hours inside the Coast & Water coordinator.

|

Entities
--------

Home Assistant groups entities into 7 service devices per config entry.

.. list-table::
   :header-rows: 1

   * - Device
     - Platforms
     - Data exposed
   * - |calendar-l| |calendar-d| Waste
     - sensor, binary_sensor, calendar
     - Next red, yellow, and green bin dates, bin day, this week's bins, kerbside large item put-out and collection dates, put-out-tonight binary sensors, and the ``Waste collection`` calendar.
   * - |alert-l| |alert-d| Emergency
     - sensor, binary_sensor, geo_location
     - Active QFD bushfire warnings, QLDTraffic road incidents, active Brisbane planned temporary road occupancies for your suburb or ward, nearby alert binary sensors, and live map pins for active fires and road incidents.
   * - |block-l| |block-d| Flood & Rain
     - sensor, binary_sensor
     - Nearest BCC rainfall gauge (1 h and 24 h totals in mm) and nearest stream-height gauge (m AHD, flood thresholds, margin to minor flooding, ``flood_status``, and ``Local flood alert``).
   * - |refresh-l| |refresh-d| Coast & Water
     - sensor
     - Nearest QLD DESI storm-tide gauge (water level, prediction, and residual), wave buoy (significant wave height and sea temperature), nearest BCC recreational waterway enterococci site (CFU/100 mL and health-risk band), and 7 Seqwater dams (Wivenhoe, Somerset, North Pine, Leslie Harrison, Enoggera, Gold Creek, Lake Manchester).
   * - |file-l| |file-d| Community
     - sensor, calendar
     - Upcoming Council event count (next 7 days), next event details, ``Council events`` calendar, and nearest Resource Recovery Centre, library, swimming pool, off-leash dog park, and active ferry terminal.
   * - |home-l| |home-d| Property
     - sensor
     - Council ward and suburb resolved spatially from ``ward-boundaries`` and ``suburb-boundaries``.
   * - |bell-l| |bell-d| Holidays
     - binary_sensor, calendar
     - ``QLD public holiday``, ``QLD school holidays``, and the combined ``QLD holidays`` calendar (Nager.Date and QLD Department of Education ICS).

.. raw:: html

   <table>
     <tr align="left"><th>Note</th></tr>
     <tr><td>

Bin dates anchor directly on Brisbane City Council's daily ``bin-collection-calendar`` dataset, including per-property kerbside large item dates; when no property is set, kerbside large item dates fall back to the suburb polygon in ``kerbside-large-item-collection-schedule``. Road incident pins use the public token-free ``QLD_Traffic_Road_Condition_Information_View`` ArcGIS mirror. The ``planned-temporary-road-occupancies`` query omits the upstream ``contact`` field so individual phone numbers are never stored or exposed. Live CBD car park counts (``brisbane-parking-stations``) are excluded because Brisbane City Council publishes a notice stating those vacant space counts are currently stuck.

.. raw:: html

   </td></tr>
   </table>

|

Automations
-----------

.. code-block:: yaml

   alias: "Brisbane Bin Night Reminder"
   trigger:
     - platform: time
       at: "18:00:00"
   condition:
     - condition: state
       entity_id: binary_sensor.brisbane_waste_put_bins_out_tonight
       state: "on"
   action:
     - action: notify.mobile_app_phone
       data:
         title: "Put the bins out tonight"
         message: "Collection tomorrow: {{ states('sensor.brisbane_waste_this_week_s_bins') }}"

.. code-block:: yaml

   alias: "Brisbane Emergency Alert"
   trigger:
     - platform: state
       entity_id:
         - binary_sensor.brisbane_emergency_bushfire_warning_nearby
         - binary_sensor.brisbane_flood_rain_local_flood_alert
       to: "on"
   action:
     - action: notify.mobile_app_phone
       data:
         title: "Brisbane Emergency Alert"
         message: "{{ trigger.to_state.attributes.friendly_name }} is active."

|

Develop
-------

.. code-block:: sh

   uv sync
   uv run ruff check .
   uv run ruff format --check .
   uv run mypy custom_components tests
   uv run pytest

The ``ci``, ``hacs``, and ``hassfest`` workflows in ``.github/workflows/`` run linting, formatting, typing, JSON and translation parity checks, tests, HACS validation, and Hassfest on GitHub.

|

.. raw:: html

   <p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-dark.svg"><img alt="" src="https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/rule/end-light.svg" width="50%"></picture></p>

Licence
-------

MIT. Unofficial; not endorsed by Brisbane City Council or the Queensland Government.
Data: Brisbane City Council Open Data (CC BY 4.0), Queensland Fire Department (QFD), QLDTraffic public ArcGIS mirror, Queensland DESI Storm Tides and Wave Buoys (CC BY 4.0), Queensland Department of Education, Seqwater, and Nager.Date.

|

.. raw:: html

   <p align="right"><sub>jupiter.au</sub></p>

.. |pin-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/pin-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |pin-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/pin-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |home-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/home-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |home-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/home-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |check-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/check-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |check-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/check-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |calendar-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/calendar-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |calendar-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/calendar-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |refresh-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/refresh-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |refresh-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/refresh-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |bell-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/bell-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |bell-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/bell-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |file-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/file-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |file-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/file-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |block-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/block-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |block-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/block-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
.. |alert-l| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/alert-light.svg#gh-light-mode-only
   :width: 20
   :alt:
.. |alert-d| image:: https://raw.githubusercontent.com/belikh/design/latest/packages/github/graphics/icon/alert-dark.svg#gh-dark-mode-only
   :width: 20
   :alt:
