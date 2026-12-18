#!/usr/bin/env bash
# Apply the database migrations in migrations/*.sql (idempotent; additive only - no existing table is altered).
# Needs a PostgreSQL superuser once, e.g.:
#   tools/apply_migrations.sh                         # connects as postgres to $DB_HOST:$DB_PORT
#   PGADMIN_USER=postgres PGPASSWORD=... tools/apply_migrations.sh
#   TARGET_DB=msedcl_poles_test tools/apply_migrations.sh   # another database (e.g. a test copy)
# Generates EDIT_PASSWORD and APP_SECRET in .env the first time.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Missing .env"; exit 1; }
set -a; . ./.env; set +a

gen() { python3 -c 'import secrets; print(secrets.token_urlsafe(24))'; }
if [ -z "${EDIT_PASSWORD:-}" ]; then
  EDIT_PASSWORD="$(gen)"
  printf '\n# Editor role (written by tools/apply_migrations.sh) - the only credential that can change network data\nEDIT_USER=msedcl_editor\nEDIT_PASSWORD=%s\n' "$EDIT_PASSWORD" >> .env
  echo "Generated EDIT_PASSWORD in .env"
fi
if [ -z "${APP_SECRET:-}" ]; then
  printf '# Signs login tokens\nAPP_SECRET=%s\n' "$(gen)" >> .env
  echo "Generated APP_SECRET in .env"
fi

DB="${TARGET_DB:-$DB_NAME}"
for f in migrations/*.sql; do
  echo "Applying $f to $DB ..."
  PGOPTIONS="-c client_min_messages=warning" psql -h "${DB_HOST:-localhost}" -p "${DB_PORT:-5432}" -U "${PGADMIN_USER:-postgres}" -d "$DB" -q \
       -v editor_password="$EDIT_PASSWORD" -v dbname="$DB" -f "$f"
done
echo "Done. Create the first administrator with:  venv/bin/python -m tools.users add <name> --role admin"
