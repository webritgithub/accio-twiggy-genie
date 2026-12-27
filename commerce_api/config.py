
import os
from pathlib import Path


# ==========================================
# PROJECT PATHS
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data"

RESTAURANTS_FILE = DATA_DIR / "restaurants.json"
DISHES_FILE = DATA_DIR / "dishes.json"
INTENTS_FILE = DATA_DIR / "intents.json"




# ==========================================
# LOAD ENVIRONMENT VARIABLES
# ==========================================

ENV_FILE = BASE_DIR / ".env"

if ENV_FILE.exists():
    for line in ENV_FILE.read_text().splitlines():

        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)

        os.environ.setdefault(
            key.strip(),
            value.strip().strip('"').strip("'")
        )


# ==========================================
# API CONFIGURATION
# ==========================================

APP_NAME = "Accio Twiggy Commerce API"
APP_VERSION = "1.0.0"


# ==========================================
# AUTHENTICATION CONFIGURATION
# ==========================================

AUTH_TOKEN_SECRET = os.getenv(
    "AUTH_TOKEN_SECRET",
    ""
)

MCP_API_SECRET = os.getenv(
    "MCP_API_SECRET",
    ""
)

ACCESS_TOKEN_EXPIRE_HOURS = int(
    os.getenv("ACCESS_TOKEN_EXPIRE_HOURS", "168")
)

# PostgreSQL connection string, loaded after the local environment file.
DATABASE_URL = os.getenv("DATABASE_URL", "")
