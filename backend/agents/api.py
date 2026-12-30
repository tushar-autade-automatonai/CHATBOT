"""Agent directory, dashboard figures, live-progress chat and report downloads."""
import contextvars
import json
import queue
import threading

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import assistant, auth
from . import memory, orchestrator, report_agent

router = APIRouter(prefix="/api/agents")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=64)


@router.get("")
def directory():
    return {"agents": orchestrator.DIRECTORY, "active": memory.active()}


@router.get("/stats")
def stats():
    return {**memory.totals(), "total_agents": len(orchestrator.DIRECTORY), "active": memory.active(),
            "awaiting_approval": orchestrator.pending_approvals()}


@router.get("/runs")
def runs(limit: int = Query(50, ge=1, le=200)):
    return {"runs": memory.history(limit)}


@router.post("/chat")
def chat(body: ChatIn, user: dict = Depends(auth.current_user)):
    """Same answer as /api/chat, preceded by one server-sent event per agent step."""
    events: queue.Queue = queue.Queue()

    def work():
        memory.listener.set(events.put)
        try:
            events.put({"type": "answer", "data": assistant.answer(body.message, body.session_id, user)})
        except Exception:
            assistant.log.exception("agent chat failed")
            events.put({"type": "error", "detail": "Internal error while answering."})
        events.put(None)

    threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True).start()

    def stream():
        while (event := events.get()) is not None:
            yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/report/{name}")
def report(name: str):
    path = report_agent.FOLDER / name
    if not report_agent.NAME.fullmatch(name) or not path.is_file():
        raise HTTPException(404, "No such report.")
    return FileResponse(path, filename=name)
