"""Constants for the Modern Milkman integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "modern_milkman"
VERSION = "1.1.1"
PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.BUTTON,
]

DEFAULT_BASE_URL = "https://themodernmilkman.co.uk/api"
MANUFACTURER = "The Modern Milkman"
MODEL = "Milkround"
CONFIGURATION_URL = "https://themodernmilkman.co.uk/orders"

CONF_BASE_URL = "base_url"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_EXTERNAL_CALENDAR = "external_calendar"
CONF_CALENDAR_WEEKS = "calendar_weeks"
CONF_HISTORY_DAYS = "history_days"
CONF_CUTOFF_FALLBACK_TIME = "cutoff_fallback_time"

DEFAULT_SCAN_INTERVAL = 3600
MIN_SCAN_INTERVAL = 300
MAX_SCAN_INTERVAL = 86400

DEFAULT_CALENDAR_WEEKS = 8
MIN_CALENDAR_WEEKS = 1
MAX_CALENDAR_WEEKS = 26

DEFAULT_HISTORY_DAYS = 30
MIN_HISTORY_DAYS = 0
MAX_HISTORY_DAYS = 180

DEFAULT_CUTOFF_TIME = "20:00"
DEFAULT_TIMEOUT = 30

PAUSE_REASON_SKIP = 5
PAUSE_REASON_HOLIDAY = 10

CARD_URL_BASE = "/modern_milkman/frontend"
CARD_FILENAME = "modern-milkman-card.js"

SERVICE_REFRESH_DATA = "refresh_data"
SERVICE_SKIP_DELIVERY = "skip_delivery"
SERVICE_PAUSE_HOLIDAY = "pause_holiday"
SERVICE_RESUME_DAY = "resume_day"
SERVICE_RESUME_ITEMS = "resume_items"
SERVICE_ADD_ITEM = "add_item"
SERVICE_UPDATE_QUANTITY = "update_quantity"

# Verified production weekday bitmask encoding (matches 1 << date.weekday())
DAY_BITMASK: dict[str, int] = {
    "Monday": 1,
    "Tuesday": 2,
    "Wednesday": 4,
    "Thursday": 8,
    "Friday": 16,
    "Saturday": 32,
    "Sunday": 64,
}
BITMASK_TO_DAY: dict[int, str] = {v: k for k, v in DAY_BITMASK.items()}
