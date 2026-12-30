# MSEDCL GIS Network Assistant - Quick Start

This is the **current app**: chatbot + interactive GIS map + editing with undo/redo + network analysis.
(`app.py` / `index.html` on port 5000 is the older chat-only page - not needed.)

## Run it

```bash
cd ~/Downloads/CHATBOT2
./run.sh                      # same as ./startup.sh
```

Open **http://127.0.0.1:8000** (use `NO_BROWSER=1 ./run.sh` to stop it opening a browser tab). Ctrl+C stops it.

Needs: PostgreSQL on port 5434 (database `msedcl_poles_v1`) and Ollama with `qwen2.5:3b` (`ollama serve`).

## First time only

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
cp .env.example .env          # fill in DB_* and RO_PASSWORD
tools/apply_migrations.sh     # editing / undo tables
ollama pull qwen2.5:3b
```

## Try asking

- "Show all substations"
- "Find cut points in 11KV CHETNA feeder"
- "HT poles with no outgoing connection in water works feeder in pannalalnagar substation"
- "Move pole PL123 to latitude 19.12 and longitude 73.12" (sign in first; asks for confirmation)
- "Undo my last change"

See [NETWORK_ASSISTANT.md](NETWORK_ASSISTANT.md) for everything else.
