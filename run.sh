#!/bin/bash
# Start the MSEDCL Network Data Assistant (backend + built React UI) at http://localhost:8000
cd "$(dirname "$0")"
[ -f .env ] || { echo "Missing .env (needs DB_HOST/DB_PORT/DB_NAME/DB_USER...). Create it first."; exit 1; }
exec ./run_assistant.sh
