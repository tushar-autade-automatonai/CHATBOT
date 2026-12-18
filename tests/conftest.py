"""Run the suite against a COPY of the database whenever one exists (default msedcl_poles_test), so tests that write
(edits, undo/redo) can never touch production data. Create the copy once with:

    sudo -u postgres createdb -p 5434 -T msedcl_poles_v1 msedcl_poles_test
    TARGET_DB=msedcl_poles_test tools/apply_migrations.sh

Read-only tests also run against production when no copy exists; write tests are then skipped."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
TEST_DB = os.getenv("TEST_DB_NAME", "msedcl_poles_test")


def _db_exists(name):
    try:
        import psycopg2
        psycopg2.connect(host=os.getenv("DB_HOST", "localhost"), port=os.getenv("DB_PORT", "5432"), dbname=name,
                         user=os.getenv("RO_USER"), password=os.getenv("RO_PASSWORD"), connect_timeout=3).close()
        return True
    except Exception:
        return False


if _db_exists(TEST_DB):
    os.environ["DB_NAME"] = TEST_DB
    os.environ["MSEDCL_WRITE_TESTS"] = "1"
