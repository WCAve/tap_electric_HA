"""Constants for the Tap Electric integration."""
from __future__ import annotations

DOMAIN = "tap_electric"

# The identifiers below are public, app-level values (shipped in the Tap client),
# not personal secrets. The only account-specific value is the access token the
# user provides at setup, which is never stored in this repository. (GitHub secret
# scanning flags Google API keys by pattern, so its alert here is a false positive.)
FIREBASE_API_KEY = "AIzaSyDsIZ5gM2iTOtP1KVcgKN8-FYjOBoobUis"
TOKEN_URL = "https://securetoken.googleapis.com/v1/token"
API_BASE = "https://tap-electric-app-api.azurewebsites.net/api"
GATEWAY_KEY = "5l^01Wmxs5ux"
APP_VERSION = "1.175.0"
TENANT_ID = "tap"
USER_AGENT = "Dart/3.12 (dart:io)"

CONF_REFRESH_TOKEN = "refresh_token"
CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 60  # seconds
CONF_IDLE_SCAN_INTERVAL = "idle_scan_interval"
DEFAULT_IDLE_SCAN_INTERVAL = 300  # seconds (slower polling when not charging)
CONF_NOTIFY_ENABLED = "notify_enabled"
CONF_NOTIFY_TARGETS = "notify_targets"
CONF_NOTIFY_ENERGY_STEP = "notify_energy_step"
DEFAULT_NOTIFY_ENERGY_STEP = 0.5  # kWh added before the live notification re-sends
CONF_NOTIFY_CLICK_ACTION = "notify_click_action"  # Lovelace path opened on tap
CONF_LOCATIONS = "locations"  # location ids whose free sockets are followed
# Those of them where sockets reported out of service are counted as free.
CONF_COUNT_OUT_OF_SERVICE = "count_out_of_service"
LOCATION_SCAN_INTERVAL = 60  # seconds
CONF_PRECOND_SETTLE_MIN = "precond_settle_minutes"
DEFAULT_PRECOND_SETTLE_MIN = 15  # minutes of no power after a charge = "settled"
CONF_PRECOND_MIN_POWER = "precond_min_power"
DEFAULT_PRECOND_MIN_POWER = 0.1  # kW; draw above this counts as "pulling power"
