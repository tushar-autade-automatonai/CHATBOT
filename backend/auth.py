"""Application users and roles: Viewer (read only), Editor (single/bulk edits within limits, undo own changes),
Administrator (large bulk edits, NIN edits, undo anyone's change, override "changed since" conflicts).

Users live in gis_audit.app_user (create them with `venv/bin/python -m tools.users`). Login returns an HMAC-signed
token; requests without a valid token are treated as an anonymous Viewer."""
import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Header, HTTPException

from . import config

ROLES = ("viewer", "editor", "admin")
RANK = {r: i for i, r in enumerate(ROLES)}
ANON = {"username": "anonymous", "display_name": "Anonymous viewer", "role": "viewer", "authenticated": False}
LOCAL = {"username": "local", "display_name": "Local user", "role": "admin", "authenticated": True, "auth_disabled": True}


def hash_password(pw: str, iterations: int = 260000) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, hx = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it))
        return hmac.compare_digest(dk.hex(), hx)
    except (ValueError, AttributeError):
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(user: dict) -> str:
    if not config.APP_SECRET:
        raise HTTPException(503, "Login is not configured (APP_SECRET missing in .env).")
    body = _b64(json.dumps({"u": user["username"], "r": user["role"], "n": user.get("display_name") or user["username"],
                            "exp": int(time.time() + config.TOKEN_HOURS * 3600)}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(config.APP_SECRET.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str | None):
    if not token or not config.APP_SECRET or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    good = _b64(hmac.new(config.APP_SECRET.encode(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, good):
        return None
    try:
        d = json.loads(_unb64(body))
    except ValueError:
        return None
    if d.get("exp", 0) < time.time() or d.get("r") not in ROLES:
        return None
    return {"username": d["u"], "display_name": d.get("n") or d["u"], "role": d["r"], "authenticated": True}


def _live_role(username: str):
    """Role as stored now (a deactivated or demoted user loses rights before the token expires)."""
    from . import writedb
    try:
        rows = writedb.records("SELECT role, is_active FROM gis_audit.app_user WHERE username = :u", {"u": username})
    except Exception:
        return None
    return rows[0]["role"] if rows and rows[0]["is_active"] else None


def current_user(authorization: str | None = Header(default=None)):
    """FastAPI dependency. Always returns a user; anonymous callers are viewers."""
    if config.AUTH_DISABLED:
        return dict(LOCAL)
    if not authorization or not authorization.lower().startswith("bearer "):
        return dict(ANON)
    u = read_token(authorization[7:].strip())
    if not u:
        return dict(ANON)
    role = _live_role(u["username"])
    if not role:
        return dict(ANON)
    u["role"] = role
    return u


def allowed(user: dict, need: str) -> bool:
    return RANK.get(user.get("role"), 0) >= RANK[need]


def require(user: dict, need: str):
    if not allowed(user, need):
        raise HTTPException(403, f"This action needs the {'Administrator' if need == 'admin' else need.title()} role "
                                 f"(you are signed in as {user.get('role', 'viewer')}).")


def login(username: str, password: str):
    from . import writedb
    rows = writedb.records("SELECT username, display_name, role, password_hash, is_active FROM gis_audit.app_user WHERE username = :u",
                           {"u": (username or "").strip().lower()})
    if not rows or not rows[0]["is_active"] or not check_password(password or "", rows[0]["password_hash"]):
        time.sleep(0.4)            # blunt online guessing
        raise HTTPException(401, "Wrong user name or password.")
    u = rows[0]
    user = {"username": u["username"], "display_name": u["display_name"] or u["username"], "role": u["role"]}
    return {"token": make_token(user), "user": {**user, "authenticated": True}}
