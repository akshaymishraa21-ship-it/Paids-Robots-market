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
DEPOSIT_ADDRESS = os.environ.get("DEPOSIT_ADDRESS", "Disturborme.ton")
DEPOSIT_ADDRESS_RAW = os.environ.get("DEPOSIT_ADDRESS_RAW", "").strip()
TONCENTER_API_KEY = os.environ.get("TONCENTER_API_KEY", "").strip()
PORT = int(os.environ.get("PORT", "8082"))
DB_PATH = os.environ.get("DB_PATH", "market_stats.db")
REQUIRE_INIT_DATA = os.environ.get("REQUIRE_INIT_DATA", "true").lower() == "true"

# Prices / defaults
NEWYEAR_ANON_POST_COST_GRAM = float(os.environ.get("NEWYEAR_POST_COST_GRAM", "10.0"))
PRICE_CACHE_TTL_SECONDS = 30
