"""Central configuration. Everything comes from environment / .env - nothing is hardcoded or sent to the browser."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "msedcl_poles")
RO_USER = os.getenv("RO_USER", "msedcl_readonly")
RO_PASSWORD = os.getenv("RO_PASSWORD", "")

STATEMENT_TIMEOUT_MS = int(os.getenv("STATEMENT_TIMEOUT_MS", "8000"))
MAX_ROWS = int(os.getenv("MAX_ROWS", "500"))

LLM_MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
LLM_ENABLED = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))

# Tables the chatbot must never read (credentials, sessions, OTPs, tokens, PII-ish logs)
BLOCKED_TABLES = {
    "auth_user", "auth_user_groups", "auth_user_user_permissions", "auth_group",
    "auth_group_permissions", "auth_permission", "authtoken_token", "login_otps",
    "django_session", "django_admin_log", "user_auth_events", "poles_apitoken",
    "notifications", "spatial_ref_sys",
}
