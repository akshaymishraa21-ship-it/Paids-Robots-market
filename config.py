import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
OWNER_ID = int(os.environ.get("BOT_OWNER_ID", "6146191046"))
ADMIN_USERNAMES = ["disturbor"]
STARS_PER_POST = 500

# Live Render HTTPS URL (no trailing slash)
APP_URL = os.environ.get("APP_URL", "https://paids-robots-market.onrender.com").rstrip("/")
COMMUNITY_URL = os.environ.get("COMMUNITY_URL", "https://t.me/Joiwi")
CHANNEL_URL = os.environ.get("CHANNEL_URL", "https://t.me/itspaids")
DEPOSIT_ADDRESS = os.environ.get("DEPOSIT_ADDRESS", "Disturborme.ton")
DEPOSIT_ADDRESS_RAW = os.environ.get("DEPOSIT_ADDRESS_RAW", "").strip()
TONCENTER_API_KEY = os.environ.get("TONCENTER_API_KEY", "").strip()
PORT = int(os.environ.get("PORT", "8082"))

# Persistent PostgreSQL (Render DATABASE_URL) with safe SQLite fallback when unset
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
DB_PATH = os.environ.get("DB_PATH", "market_stats.db")

REQUIRE_INIT_DATA = os.environ.get("REQUIRE_INIT_DATA", "true").lower() == "true"

# MarketApp Rent API (raw token in Authorization header, NO 'Bearer ' prefix)
MARKETAPP_API_TOKEN = os.environ.get("MARKETAPP_API_TOKEN", os.environ.get("MARKETAPP_API_KEY", "")).strip()
MARKETAPP_API_BASE = os.environ.get("MARKETAPP_API_BASE", "https://api.marketapp.org").rstrip("/")
MARKETAPP_MARKUP_PCT = float(os.environ.get("MARKETAPP_MARKUP_PCT", "0.0"))

# Fragment live gifts markup
FRAGMENT_MARKUP_PCT = float(os.environ.get("FRAGMENT_MARKUP_PCT", "0.0"))

# Prices / defaults
NEWYEAR_ANON_POST_COST_GRAM = float(os.environ.get("NEWYEAR_POST_COST_GRAM", "10.0"))
PRICE_CACHE_TTL_SECONDS = 30
