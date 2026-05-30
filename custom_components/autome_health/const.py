"""Constants for the Autome Health Monitor integration."""

DOMAIN = "autome_health"

CONF_INCLUDE_DOMAINS = "include_domains"
CONF_INCLUDE_ENTITY_IDS = "include_entity_ids"
CONF_POLLING_INTERVAL = "polling_interval"
CONF_HEARTBEAT_INTERVAL = "heartbeat_interval"
CONF_FULL_SYNC_INTERVAL = "full_sync_interval"
CONF_PORTAL_URL = "portal_url"
CONF_SYNC_TOKEN = "sync_token"

DEFAULT_POLLING_INTERVAL = 300  # seconds
DEFAULT_HEARTBEAT_INTERVAL = 900  # seconds
DEFAULT_FULL_SYNC_INTERVAL = 7200  # seconds
DEFAULT_PORTAL_URL = "https://admin.automeelectronics.com"
DEFAULT_INCLUDE_DOMAINS: list[str] = [
    "alarm_control_panel",
    "binary_sensor",
    "button",
    "camera",
    "climate",
    "cover",
    "device_tracker",
    "fan",
    "humidifier",
    "light",
    "lock",
    "media_player",
    "number",
    "remote",
    "select",
    "sensor",
    "siren",
    "switch",
    "update",
    "vacuum",
    "water_heater",
]

# Health state mappings: HA state -> health status
HEALTHY_STATES = {"on", "off", "idle", "standby", "paused", "playing", "home", "not_home", "locked", "unlocked", "closed", "open", "armed_away", "armed_home", "disarmed"}
UNHEALTHY_STATES = {"unavailable", "unknown"}

HEALTH_STATUS_HEALTHY = "healthy"
HEALTH_STATUS_DEGRADED = "degraded"
HEALTH_STATUS_UNKNOWN = "unknown"
