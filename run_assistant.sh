#!/bin/bash
# Build the React app (first run only) and start the FastAPI backend that also serves it: http://localhost:8000
cd "$(dirname "$0")"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q -r requirements.txt
if [ ! -d frontend/dist ]; then (cd frontend && npm install --no-audit --no-fund && npm run build); fi
exec venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
