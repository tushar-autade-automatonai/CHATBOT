"""
Validate LLM-/user-generated SQL before it touches the database.

Layers of defence (any one of them would stop a write):
  1. this validator: exactly one SELECT/WITH statement, table whitelist, function blacklist
  2. the read-only DB role (no INSERT/UPDATE/DELETE privileges)
  3. READ ONLY transactions + statement_timeout enforced on the connection
  4. a hard row limit wrapped around every query
"""
import re
import sqlglot
from sqlglot import exp

from . import config

ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Subquery)
FORBIDDEN_NODES = tuple(
    getattr(exp, n) for n in (
        "Insert", "Update", "Delete", "Drop", "Alter", "Create", "Command", "Set", "Copy", "Grant",
        "Merge", "TruncateTable", "Use", "Into", "Lock", "Transaction", "Commit", "Rollback", "Pragma",
    ) if hasattr(exp, n)
)
BAD_FUNCS = re.compile(
    r"^(pg_|lo_|dblink|set_config|current_setting|txid_|query_to_xml|table_to_xml|database_to_xml|"
    r"xpath|ts_debug|version|inet_|brin_|gin_|file_|copy_|st_asgeojson_all)", re.I)
SAFE_PG = {"pg_typeof"}


class SQLRejected(ValueError):
    pass


def allowed_tables(known_tables):
    return {t for t in known_tables if t not in config.BLOCKED_TABLES}


def validate(sql: str, known_tables) -> tuple[str, list[str]]:
    """Return (clean_sql, tables_used) or raise SQLRejected with a human-readable reason."""
    if not sql or not sql.strip():
        raise SQLRejected("Empty query.")
    if len(sql) > 8000:
        raise SQLRejected("Query is too long.")
    try:
        stmts = sqlglot.parse(sql, read="postgres")
    except Exception as e:  # sqlglot.errors.ParseError and friends
        raise SQLRejected(f"Could not parse the SQL: {str(e)[:160]}")
    stmts = [s for s in stmts if s is not None]
    if len(stmts) != 1:
        raise SQLRejected("Only a single SQL statement is allowed.")
    tree = stmts[0]
    if not isinstance(tree, ALLOWED_ROOTS):
        raise SQLRejected("Only SELECT queries are allowed.")
    for node in tree.walk():
        n = node[0] if isinstance(node, tuple) else node
        if isinstance(n, FORBIDDEN_NODES):
            raise SQLRejected(f"{type(n).__name__.upper()} operations are not allowed (read-only access).")
        if isinstance(n, exp.Anonymous) and BAD_FUNCS.match(str(n.name)) and str(n.name).lower() not in SAFE_PG:
            raise SQLRejected(f"Function {n.name}() is not allowed.")
        if isinstance(n, (exp.Func,)) and not isinstance(n, exp.Anonymous):
            nm = getattr(n, "sql_name", lambda: "")()
            if nm and BAD_FUNCS.match(nm):
                raise SQLRejected(f"Function {nm}() is not allowed.")

    ok = allowed_tables(known_tables)
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    used = []
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.db and t.db.lower() not in ("public",):
            raise SQLRejected(f"Schema '{t.db}' is not accessible.")
        if name in ctes and not t.db:
            continue
        if name in config.BLOCKED_TABLES:
            raise SQLRejected(f"Table '{name}' contains sensitive data and cannot be queried.")
        if name not in ok:
            raise SQLRejected(f"Unknown or inaccessible table '{name}'.")
        if name not in used:
            used.append(name)
    clean = tree.sql(dialect="postgres")
    return clean, used


def with_limit(clean_sql: str, limit: int) -> str:
    return f"SELECT * FROM ({clean_sql}) AS _q LIMIT {int(limit)}"
