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

# Tables the chatbot must never read (credentials, sessions, OTPs, tokens, PII-ish logs)
BLOCKED_TABLES = {
    "auth_user", "auth_user_groups", "auth_user_user_permissions", "auth_group",
    "auth_group_permissions", "auth_permission", "authtoken_token", "login_otps",
    "django_session", "django_admin_log", "user_auth_events", "poles_apitoken",
    "notifications", "spatial_ref_sys",
}
