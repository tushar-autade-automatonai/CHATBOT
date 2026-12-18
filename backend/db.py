"""Read-only database access: dedicated role, READ ONLY transactions, timeouts and row limits."""
import datetime as dt
import decimal
import contextvars
import logging
import re
import uuid
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from . import config

log = logging.getLogger("msedcl.db")

# Every statement run while handling a request is recorded here so the UI can show "SQL used"
_trace: contextvars.ContextVar = contextvars.ContextVar("sql_trace", default=None)


def start_trace():
    _trace.set([])


def trace_mark():
    t = _trace.get()
    return len(t) if t is not None else 0


def trace_since(mark):
    t = _trace.get()
    return list(t[mark:]) if t is not None else []


def replay(stmts):
    t = _trace.get()
    if t is not None:
        t.extend(stmts)


def get_trace():
    return list(_trace.get() or [])


def _render(sql, params):
    s = re.sub(r"\s+", " ", sql).strip()
    for k, v in sorted((params or {}).items(), key=lambda kv: -len(kv[0])):
        if v is None:
            continue
        lit = ("ARRAY" + repr(list(v))) if isinstance(v, (list, tuple)) else (f"'{v}'" if isinstance(v, str) else str(v))
        s = re.sub(rf":{re.escape(k)}\b", lit.replace("\\", "\\\\"), s)
    return s

_engine = create_engine(
    URL.create("postgresql+psycopg2", username=config.RO_USER, password=config.RO_PASSWORD or None,
               host=config.DB_HOST, port=int(config.DB_PORT), database=config.DB_NAME),
    pool_size=5, max_overflow=5, pool_pre_ping=True,
    # session-level defaults enforced by the server, not by our code
    connect_args={"options": f"-c default_transaction_read_only=on -c statement_timeout={config.STATEMENT_TIMEOUT_MS}"},
)


def jsonable(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (bytes, memoryview)):
        return "<binary>"
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v


def query(sql: str, params: dict | None = None, limit: int | None = None, timeout_ms: int | None = None, internal: bool = True, trace_as: str | None = None):
    """Run a (pre-validated) SELECT. Returns (columns, rows, truncated).
    `internal=True` (our own fixed queries) may exceed MAX_ROWS; user/LLM SQL always goes through run_user_sql with internal=False."""
    limit = min(limit or config.MAX_ROWS, 200000 if limit and limit > config.MAX_ROWS and internal else config.MAX_ROWS)
    t = _trace.get()
    if t is not None:
        t.append(trace_as or _render(sql, params))
    with _engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        if timeout_ms:
            conn.execute(text(f"SET LOCAL statement_timeout = {int(timeout_ms)}"))
        res = conn.execute(text(sql), params or {})
        cols = list(res.keys())
        rows = res.fetchmany(limit + 1)
        truncated = len(rows) > limit
        rows = [[jsonable(v) for v in r] for r in rows[:limit]]
        conn.rollback()
    return cols, rows, truncated


def records(sql: str, params: dict | None = None, limit: int | None = None):
    cols, rows, _ = query(sql, params, limit)
    return [dict(zip(cols, r)) for r in rows]


def scalar(sql: str, params: dict | None = None):
    _, rows, _ = query(sql, params, 1)
    return rows[0][0] if rows else None


def engine():
    return _engine
