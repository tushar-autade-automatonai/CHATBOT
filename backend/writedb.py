"""Write access, used ONLY by backend/edits.py (confirmed, audited changes) and the audit/snapshot tables.

Connects as the msedcl_editor role, which can UPDATE a whitelisted set of columns and nothing else
(see migrations/001_gis_editing.sql). Chat/LLM SQL never reaches this module: it always runs through db.py (read-only role)."""
import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from . import config
from .db import jsonable

log = logging.getLogger("msedcl.writedb")
_engine = None


class EditingUnavailable(RuntimeError):
    pass


def engine():
    global _engine
    if not config.EDITING_ENABLED:
        raise EditingUnavailable("Editing is not configured: run tools/apply_migrations.sh (creates the editor role and EDIT_PASSWORD).")
    if _engine is None:
        _engine = create_engine(
            URL.create("postgresql+psycopg2", username=config.EDIT_USER, password=config.EDIT_PASSWORD,
                       host=config.DB_HOST, port=int(config.DB_PORT), database=config.DB_NAME),
            pool_size=3, max_overflow=2, pool_pre_ping=True,
            connect_args={"options": f"-c statement_timeout={max(config.STATEMENT_TIMEOUT_MS, 15000)} -c lock_timeout=5000",
                          "application_name": "msedcl-gis-assistant-editor"},
        )
    return _engine


def begin():
    """Transaction context manager: commits on success, rolls back on any exception."""
    return engine().begin()


def records(sql: str, params: dict | None = None, conn=None):
    if conn is not None:
        res = conn.execute(text(sql), params or {})
        return [dict(zip(res.keys(), [jsonable(v) for v in r])) for r in res.fetchall()]
    with engine().connect() as c:
        res = c.execute(text(sql), params or {})
        out = [dict(zip(res.keys(), [jsonable(v) for v in r])) for r in res.fetchall()]
        c.rollback()
        return out


def execute(conn, sql: str, params: dict | None = None):
    return conn.execute(text(sql), params or {})


def ready() -> dict:
    if not config.EDITING_ENABLED:
        return {"enabled": False, "detail": "editor role not configured"}
    try:
        n = records("SELECT count(*) AS n FROM gis_audit.change_txn")[0]["n"]
        users = records("SELECT count(*) AS n FROM gis_audit.app_user WHERE is_active")[0]["n"]
        return {"enabled": True, "changes_logged": n, "users": users}
    except Exception as e:                     # migration not applied to this database
        log.warning("editing not ready: %s", str(e).splitlines()[0][:200])
        return {"enabled": False, "detail": "audit schema missing - run tools/apply_migrations.sh"}
