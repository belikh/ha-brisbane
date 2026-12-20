"""Constants for the Brisbane City Council integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "brisbane"
MANUFACTURER = "Brisbane City Council"
MODEL = "Brisbane Open Data"

# Config & options keys
CONF_ZONE = "zone"
CONF_ADDRESS = "address"
CONF_RADIUS_KM = "radius_km"
CONF_BUSHFIRE_RADIUS_KM = "bushfire_radius_km"
CONF_EMERGENCY_INTERVAL_MIN = "emergency_interval_min"
CONF_COAST_INTERVAL_MIN = "coast_interval_min"
CONF_COMMUNITY_INTERVAL_HOURS = "community_interval_hours"
CONF_SCAN_INTERVAL = "scan_interval_hours"

# Defaults
DEFAULT_ZONE = "zone.home"
DEFAULT_RADIUS_KM = 5.0
DEFAULT_BUSHFIRE_RADIUS_KM = 25.0
DEFAULT_EMERGENCY_INTERVAL = timedelta(minutes=10)
DEFAULT_COAST_INTERVAL = timedelta(minutes=30)
DEFAULT_COMMUNITY_INTERVAL = timedelta(hours=6)
DEFAULT_DAM_REFRESH_INTERVAL = timedelta(hours=6)
DEFAULT_SCAN_INTERVAL = DEFAULT_COMMUNITY_INTERVAL

MIN_SCAN_INTERVAL_HOURS = 1
MAX_SCAN_INTERVAL_HOURS = 48
MIN_EMERGENCY_INTERVAL_MIN = 5
MAX_EMERGENCY_INTERVAL_MIN = 60
MIN_COAST_INTERVAL_MIN = 15
MAX_COAST_INTERVAL_MIN = 180

# HTTP client tuning
HTTP_TIMEOUT_SECONDS = 15
MAX_CONCURRENT_REQUESTS = 6
HTTP_MAX_RETRIES = 2
HTTP_RETRY_BASE_DELAY = 0.5
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 502, 503, 504})

# Device group keys
DEVICE_WASTE = "waste"
DEVICE_EMERGENCY = "emergency"
DEVICE_FLOOD = "flood"
DEVICE_COAST = "coast"
DEVICE_COMMUNITY = "community"
DEVICE_PROPERTY = "property"
DEVICE_HOLIDAYS = "holidays"

# Brisbane City Council Huwise Explore v2.1 API (public, token-free, CC BY 4.0)
BCC_API_BASE = "https://data.brisbane.qld.gov.au/api/explore/v2.1/catalog/datasets"


def _bcc_records_url(dataset_id: str) -> str:
    """Return the Huwise Explore v2.1 records endpoint for *dataset_id*."""
    return f"{BCC_API_BASE}/{dataset_id}/records"


# Waste & kerbside large item collection
DATASET_BIN_CALENDAR = "bin-collection-calendar"
DATASET_LARGE_ITEM_SCHEDULE = "kerbside-large-item-collection-schedule"
DATASET_WASTE_FACILITIES = "waste-transfer-stations"
URL_BIN_CALENDAR = _bcc_records_url(DATASET_BIN_CALENDAR)
URL_LARGE_ITEM_SCHEDULE = _bcc_records_url(DATASET_LARGE_ITEM_SCHEDULE)
URL_WASTE_FACILITIES = _bcc_records_url(DATASET_WASTE_FACILITIES)

# Live rainfall & stream height telemetry
DATASET_TELEMETRY_METADATA = "telemetry-sensors-rainfall-and-stream-heights-metadata"
DATASET_TELEMETRY_OBS = "telemetry-sensors-rainfall-and-stream-heights-observations"
URL_TELEMETRY_METADATA = _bcc_records_url(DATASET_TELEMETRY_METADATA)
URL_TELEMETRY_OBS = _bcc_records_url(DATASET_TELEMETRY_OBS)

# Planned temporary road occupancies (active works; contact field omitted for privacy)
DATASET_ROAD_OCCUPANCIES = "planned-temporary-road-occupancies"
URL_ROAD_OCCUPANCIES = _bcc_records_url(DATASET_ROAD_OCCUPANCIES)

# Council events
DATASET_EVENTS = "brisbane-city-council-events"
URL_EVENTS = _bcc_records_url(DATASET_EVENTS)

# Recreational waterway enterococci monitoring
DATASET_ENTEROCOCCI = "waterway-health-recreational-enterococci-monitoring-results"
URL_ENTEROCOCCI = _bcc_records_url(DATASET_ENTEROCOCCI)

# Local amenities & spatial boundaries
DATASET_LIBRARIES = "libraries-information-location"
DATASET_SWIMMING_POOLS = "swimming-pools"
DATASET_DOG_PARKS = "park-dog-off-leash-areas"
DATASET_FERRY_TERMINALS = "ferry-terminals"
DATASET_WARDS = "ward-boundaries"
DATASET_SUBURBS = "suburb-boundaries"
URL_LIBRARIES = _bcc_records_url(DATASET_LIBRARIES)
URL_SWIMMING_POOLS = _bcc_records_url(DATASET_SWIMMING_POOLS)
URL_DOG_PARKS = _bcc_records_url(DATASET_DOG_PARKS)
URL_FERRY_TERMINALS = _bcc_records_url(DATASET_FERRY_TERMINALS)
URL_WARDS = _bcc_records_url(DATASET_WARDS)
URL_SUBURBS = _bcc_records_url(DATASET_SUBURBS)

# QFD live bushfire warnings (public, token-free GeoJSON)
URL_QFD_BUSHFIRE = (
    "https://publiccontent-gis-psba-qld-gov-au.s3.amazonaws.com/"
    "content/Feeds/BushfireCurrentIncidents/bushfireAlert.json"
)

# QLDTraffic public ArcGIS FeatureServer mirror (token-free, no API key required)
URL_QLD_TRAFFIC_BASE = (
    "https://services-ap1.arcgis.com/152ojN3Ts9H3cdtl/arcgis/rest/services/"
    "QLD_Traffic_Road_Condition_Information_View/FeatureServer"
)
QLD_TRAFFIC_LAYERS: tuple[int, ...] = (0, 1, 2)

# QLD DESI coastal storm tides & wave buoys (public, token-free CSV, CC BY 4.0)
URL_STORM_TIDES_CSV = (
    "https://apps.des.qld.gov.au/data-sets/storm-tides/stdtide-7dayopdata.csv"
)
URL_WAVE_BUOYS_CSV = "https://apps.des.qld.gov.au/data-sets/waves/wave-7dayopdata.csv"

STORM_TIDE_SITES: tuple[str, ...] = (
    "whyteislandnx",
    "birkdale",
    "rabybay",
    "bananabank",
    "scarborough",
    "tangalooma",
)
WAVE_BUOY_SITES: tuple[str, ...] = (
    "brisbane mk4",
    "north moreton bay",
    "woorim",
    "gold coast mk4",
)
STORM_TIDE_SENTINEL = -99.0
WAVE_BUOY_SENTINEL = -99.9

# Seqwater dam levels (public HTML)
URL_SEQWATER_DAMS = "https://www.seqwater.com.au/dam-levels"
SEQWATER_TARGET_DAMS: dict[str, str] = {
    "wivenhoe": "Wivenhoe",
    "somerset": "Somerset",
    "north_pine": "North Pine",
    "leslie_harrison": "Leslie Harrison",
    "enoggera": "Enoggera",
    "gold_creek": "Gold Creek",
    "lake_manchester": "Lake Manchester",
}

# QLD public & school holidays
URL_NAGER_HOLIDAYS = "https://date.nager.at/api/v3/PublicHolidays/{year}/AU"
URL_QLD_SCHOOL_HOLIDAYS_ICS = (
    "https://education.qld.gov.au/about/Documents/qld-school-holidays.ics"
)
QLD_COUNTY_CODE = "AU-QLD"

# Enterococci health-risk thresholds from BCC metadata CSV (CFU/100 mL)
ENTEROCOCCI_LOW_MAX = 40.0
ENTEROCOCCI_MODERATE_MAX = 200.0
ENTEROCOCCI_HIGH_MAX = 500.0

# Lookahead windows
EVENT_LOOKAHEAD_DAYS = 7
EVENT_CALENDAR_LOOKAHEAD_DAYS = 60
LARGE_ITEM_SOON_DAYS = 7
