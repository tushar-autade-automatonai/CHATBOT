"""Live agent status, progress events and the run history (data/agent_runs.jsonl)."""
import contextvars
import json
import threading
import time
from collections import Counter, deque

from .. import config

LOG = config.ROOT / "data" / "agent_runs.jsonl"
_lock = threading.Lock()
_active: Counter = Counter()
_recent: deque = deque(maxlen=200)
_loaded = False
listener = contextvars.ContextVar("agent_listener", default=None)


def emit(event: dict):
    send = listener.get()
    if send:
        send(event)


def busy(agent: str, on: bool):
    with _lock:
        _active[agent] += 1 if on else -1


def active() -> list[str]:
    with _lock:
        return [a for a, n in _active.items() if n > 0]


def _load():
    global _loaded
    if not _loaded:
        _loaded = True
        if LOG.is_file():
            with LOG.open(encoding="utf-8") as fh:
                for line in deque(fh, maxlen=_recent.maxlen):
                    try:
                        _recent.append(json.loads(line))
                    except ValueError:
                        continue


def record(run: dict):
    run = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), **run}
    with _lock:
        _load()
        _recent.append(run)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(run, ensure_ascii=False, default=str) + "\n")


def history(limit: int = 50) -> list[dict]:
    with _lock:
        _load()
        return list(_recent)[-limit:][::-1]


def totals() -> dict:
    runs = history(_recent.maxlen)
    steps = [s for r in runs for s in r.get("steps", [])]
    return {"runs": len(runs), "completed": sum(1 for s in steps if s["status"] == "ok"),
            "failed": sum(1 for s in steps if s["status"] == "failed"), "queries": sum(r.get("queries", 0) for r in runs),
            "issues": sum(r.get("issues", 0) for r in runs), "by_agent": dict(Counter(s["agent"] for s in steps))}
