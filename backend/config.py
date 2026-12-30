"""Central configuration. Everything comes from environment / .env - nothing is hardcoded or sent to the browser."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _flag(name, default="0"):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "msedcl_poles")
RO_USER = os.getenv("RO_USER", "msedcl_readonly")
RO_PASSWORD = os.getenv("RO_PASSWORD", "")

STATEMENT_TIMEOUT_MS = int(os.getenv("STATEMENT_TIMEOUT_MS", "8000"))
MAX_ROWS = int(os.getenv("MAX_ROWS", "500"))

# ---- data quality: path of the Excel data model (default: data/data_model.xlsx, else the newest *data model*.xlsx here)
DATA_MODEL_XLSX = os.getenv("DATA_MODEL_XLSX", "").strip()

# ---- language model
# LLM_PROVIDER=ollama   (default) local model through Ollama, no internet needed; used for questions the rule engine can't route
# LLM_PROVIDER=anthropic           Claude API (cloud; needs ANTHROPIC_API_KEY and internet) - optional
# LLM_PROVIDER=none                rule engine only
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_TIMEOUT_S = float(os.getenv("OLLAMA_TIMEOUT_S", "120"))
LLM_MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
LLM_ENABLED = LLM_PROVIDER == "anthropic" and bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))

# ---- offline map tiles (see backend/tiles.py)
TILE_DIR = os.getenv("TILE_DIR", str(ROOT / "data" / "tiles"))
TILE_UPSTREAM_URL = os.getenv("TILE_UPSTREAM_URL", "").strip()   # optional raster tile server you may cache from, {z}/{x}/{y}
TILE_ONLINE_FETCH = _flag("TILE_ONLINE_FETCH", "0")      # 1 = fetch missing raster tiles from TILE_UPSTREAM_URL and keep them
TILE_USER_AGENT = os.getenv("TILE_USER_AGENT", "MSEDCL-GIS-Assistant/2.1 (local offline cache)")

# ---- editing (separate DB role with column-level UPDATE grants; see migrations/001_gis_editing.sql)
EDIT_USER = os.getenv("EDIT_USER", "msedcl_editor")
EDIT_PASSWORD = os.getenv("EDIT_PASSWORD", "")
EDITING_ENABLED = bool(EDIT_PASSWORD) and not _flag("EDITING_DISABLED", "0")
APP_SECRET = os.getenv("APP_SECRET", "")                    # signs login tokens; without it nobody can log in (read-only app)
AUTH_DISABLED = _flag("AUTH_DISABLED", "0")                  # 1 = no sign-in: every caller can edit (local single-user use)
TOKEN_HOURS = float(os.getenv("TOKEN_HOURS", "12"))
PENDING_TTL_S = int(os.getenv("PENDING_TTL_S", "900"))      # a previewed change must be confirmed within 15 minutes
BULK_LIMIT = {"editor": int(os.getenv("BULK_LIMIT_EDITOR", "200")), "admin": int(os.getenv("BULK_LIMIT_ADMIN", "5000"))}
BULK_THRESHOLD = int(os.getenv("BULK_THRESHOLD", "10"))      # from this many rows an operation counts as bulk (JSON backup file)
BACKUP_DIR = os.getenv("BACKUP_DIR", str(ROOT / "data" / "backups"))
# coordinates outside this box are rejected for non-admins and flagged as suspicious (default: Maharashtra + margin)
GPS_BBOX = tuple(float(x) for x in os.getenv("GPS_BBOX", "72.5,15.5,81.0,22.2").split(","))   # min_lon,min_lat,max_lon,max_lat
MOVE_WARN_M = float(os.getenv("MOVE_WARN_M", "500"))         # warn when a move is longer than this
MOVE_MAX_M = float(os.getenv("MOVE_MAX_M", "20000"))         # editors cannot move an asset further than this (admins can)

# ---- GIS analysis thresholds (metres, all overridable per request)
TREE_CLEARANCE_HT_M = float(os.getenv("TREE_CLEARANCE_HT_M", "3.0"))
TREE_CLEARANCE_LT_M = float(os.getenv("TREE_CLEARANCE_LT_M", "1.5"))
SPAN_MAX_HT_M = float(os.getenv("SPAN_MAX_HT_M", "150"))
SPAN_MAX_LT_M = float(os.getenv("SPAN_MAX_LT_M", "100"))
SPAN_MIN_M = float(os.getenv("SPAN_MIN_M", "3"))
DTC_POLE_MAX_M = float(os.getenv("DTC_POLE_MAX_M", "1500"))
SUBSTATION_ASSET_MAX_M = float(os.getenv("SUBSTATION_ASSET_MAX_M", "25000"))
OVERLAP_M = float(os.getenv("OVERLAP_M", "1.0"))
BUILDING_CLEARANCE_M = float(os.getenv("BUILDING_CLEARANCE_M", "2.0"))
ROAD_PROXIMITY_M = float(os.getenv("ROAD_PROXIMITY_M", "1.0"))

# Tables the chatbot must never read (credentials, sessions, OTPs, tokens, PII-ish logs)
BLOCKED_TABLES = {
    "auth_user", "auth_user_groups", "auth_user_user_permissions", "auth_group",
    "auth_group_permissions", "auth_permission", "authtoken_token", "login_otps",
    "django_session", "django_admin_log", "user_auth_events", "poles_apitoken",
    "notifications", "spatial_ref_sys",
}
