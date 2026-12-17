#!/usr/bin/env bash
# ONE-TIME, needs internet. Fetches everything the assistant needs so it then runs fully offline:
#   Python wheels -> vendor/wheels, npm packages + UI build, the local LLM, the offline street map.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { set -a; . ./.env; set +a; }
echo "1/4 Python packages -> vendor/wheels"
[ -x venv/bin/python ] || python3 -m venv venv
venv/bin/pip download -q -d vendor/wheels -r requirements.txt
venv/bin/pip install -q --no-index --find-links vendor/wheels -r requirements.txt
echo "2/4 Web UI (npm packages + build)"
(cd frontend && npm ci --no-audit --no-fund && npm run build)
echo "3/4 Local language model"
if command -v ollama >/dev/null; then ollama pull "${OLLAMA_MODEL:-qwen2.5:3b}"; else echo "   Ollama not installed - see https://ollama.com/download (rule engine works without it)"; fi
echo "4/4 Offline street map"
tools/download_offline_map.sh
echo "Ready. Start with ./startup.sh - no internet needed from now on."
