"""Environment settings (fixed at start) and tracking config (editable live in the web UI)."""
import os
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


APP_NAME = env("PRING_NAME", "Pring")
DATA_DIR = Path(env("PRING_DATA_DIR", "./data"))
BACKUP_DIR = Path(env("PRING_BACKUP_DIR", str(DATA_DIR / "backups")))
APK_PATH = Path(env("PRING_APK", "/apk/pring.apk"))
PORT = int(env("PRING_LISTEN_PORT", "8420"))
# The address phones use. When empty, the address in the admin's browser is used.
PUBLIC_URL = env("PRING_PUBLIC_URL").rstrip("/")
TRUSTED_PROXIES = env("PRING_TRUSTED_PROXIES", "127.0.0.1")
TILE_URL = env("PRING_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
TILE_ATTRIBUTION = env("PRING_TILE_ATTRIBUTION", "© OpenStreetMap contributors")
# Aerial photos: "usgs" (United States, public domain) or any {z}/{x}/{y} address. Settings, Maps in the web page wins over both of these.
PHOTO_URL = env("PRING_PHOTO_URL", "") or "usgs"
TILE_CACHE_DAYS = int(env("PRING_TILE_CACHE_DAYS", "30"))

# Address search. Any Nominatim-compatible server; "off" removes the search box.
PUBLIC_GEOCODER = "https://nominatim.openstreetmap.org"
GEOCODER_URL = (env("PRING_GEOCODER_URL", "") or PUBLIC_GEOCODER).rstrip("/")
# Suggestions while typing, from any Photon server. Someone who runs their own geocoder probably doesn't want a public one asked as well.
SUGGEST_URL = (env("PRING_SUGGEST_URL", "") or ("https://photon.komoot.io" if GEOCODER_URL == PUBLIC_GEOCODER else "off")).rstrip("/")


class Config(BaseModel):
    """Phones receive changes to these immediately; no app update or restart needed."""

    model_config = {"extra": "forbid"}

    ping_interval_s: int = Field(15, ge=5, le=3600)
    # Used once a phone has stayed put for stationary_after_s. Equal to the interval = never slow down.
    stationary_interval_s: int = Field(15, ge=5, le=3600)
    stationary_after_s: int = Field(300, ge=60, le=3600)
    # A phone lying still says so this often. Moving it brings back the interval above. At most a minute, or proxies hang up.
    rest_interval_s: int = Field(60, ge=15, le=60)
    sos_interval_s: int = Field(5, ge=5, le=60)
    max_accuracy_m: int = Field(100, ge=10, le=2000)
    stay_radius_m: int = Field(75, ge=25, le=500)
    min_stay_s: int = Field(300, ge=60, le=3600)
    offline_after_s: int = Field(300, ge=60, le=86400)
    retention_days: int = Field(30, ge=1, le=3650)
    low_battery_pct: int = Field(15, ge=5, le=50)
    quiet_alert_min: int = Field(60, ge=10, le=1440)   # tell people when a phone has been silent this long
    auto_addresses: bool = True    # off: an address is looked up only when someone asks for it
    driving_reports: bool = True
    backup_hour: int = Field(3, ge=0, le=23)
    backup_keep: int = Field(14, ge=1, le=365)
    suggest_visits: int = Field(3, ge=2, le=20)  # stops at the same unnamed spot before Pring suggests making it a place
    auto_update: bool = True  # phones install new versions of the app by themselves
    quick_messages: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        ["Pick me up", "Running late", "On my way", "Call me", "Yes", "No"], max_length=12)
    units: str = Field("imperial", pattern="^(imperial|metric)$")
    emergency_number: str = Field("911", pattern=r"^[0-9+*#]{0,15}$")
