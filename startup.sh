#!/usr/bin/env bash
# Start the MSEDCL GIS network assistant on this machine - no internet needed once prepared.
#   ./startup.sh          backend serves the built UI on http://127.0.0.1:8000 (opens the browser)
#   ./startup.sh --dev    backend with auto-reload + Vite dev server on http://127.0.0.1:5173
# One-time preparation while online: tools/prepare_offline.sh  (see NETWORK_ASSISTANT.md)
set -euo pipefail
cd "$(dirname "$0")"
HOST="${HOST:-127.0.0.1}"; PORT="${PORT:-8000}"

[ -f .env ] || { echo "Missing .env - copy .env.example to .env and fill in the database settings."; exit 1; }
set -a; . ./.env; set +a

# ---- Python environment (installs from vendor/wheels when present, so it also works offline)
[ -x venv/bin/python ] || python3 -m venv venv
if ! venv/bin/python -c "import fastapi, uvicorn, sqlglot, httpx, openpyxl, reportlab, psycopg2, cachetools, dotenv, pmtiles, mapbox_vector_tile" 2>/dev/null; then
  if [ -d vendor/wheels ]; then venv/bin/pip install -q --no-index --find-links vendor/wheels -r requirements.txt
  else venv/bin/pip install -q -r requirements.txt; fi
fi

# ---- frontend: build when missing or older than its sources
if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html frontend/package.json -newer frontend/dist/index.html -print -quit)" ]; then
  command -v npm >/dev/null || { echo "npm not found, and frontend/dist is missing or out of date."; exit 1; }
  echo "Building the web UI..."
  (cd frontend && { [ -d node_modules ] || npm ci --no-audit --no-fund --offline || npm ci --no-audit --no-fund; } && npm run build >/dev/null)
fi

# ---- database
if command -v pg_isready >/dev/null && ! pg_isready -q -h "${DB_HOST:-localhost}" -p "${DB_PORT:-5432}"; then
  echo "WARNING: PostgreSQL is not reachable at ${DB_HOST:-localhost}:${DB_PORT:-5432} - start it with: sudo systemctl start postgresql"
fi

# ---- local language model (Ollama)
if [ "${LLM_PROVIDER:-ollama}" = "ollama" ]; then
  OURL="${OLLAMA_URL:-http://127.0.0.1:11434}"; OMODEL="${OLLAMA_MODEL:-qwen2.5:3b}"
  if ! curl -s -m 2 "$OURL/api/tags" >/dev/null && command -v ollama >/dev/null; then
    echo "Starting Ollama..."; (ollama serve >/tmp/ollama-msedcl.log 2>&1 &); sleep 3
  fi
  if curl -s -m 2 "$OURL/api/tags" | grep -q "\"$OMODEL\""; then
    (curl -s -m 180 "$OURL/api/generate" -d "{\"model\":\"$OMODEL\",\"prompt\":\"\",\"keep_alive\":\"30m\"}" >/dev/null 2>&1 &)   # preload
  else
    echo "NOTE: local model $OMODEL is not available - the rule engine still answers. Install it with: ollama pull $OMODEL"
  fi
fi

[ -f "${TILE_DIR:-data/tiles}/basemap.pmtiles" ] || echo "NOTE: no offline street map yet - run tools/download_offline_map.sh once while online (the network is drawn either way)."
[ -n "${EDIT_PASSWORD:-}" ] || echo "NOTE: editing is off (read-only). Enable audited editing once with: tools/apply_migrations.sh, then venv/bin/python -m tools.users add <name> --role admin"

if [ "${1:-}" = "--dev" ]; then
  trap 'kill 0' EXIT
  venv/bin/uvicorn backend.main:app --host "$HOST" --port "$PORT" --reload &
  cd frontend && npx vite --host 127.0.0.1
else
  echo "MSEDCL GIS assistant: http://$HOST:$PORT"
  [ "${NO_BROWSER:-0}" = "1" ] || (sleep 2; xdg-open "http://$HOST:$PORT" >/dev/null 2>&1 || true) &
  exec venv/bin/uvicorn backend.main:app --host "$HOST" --port "$PORT"
fi
