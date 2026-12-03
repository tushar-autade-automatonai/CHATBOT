"""Thin Claude tool-use loop (Anthropic SDK, Messages API). Credentials come from the environment, never the browser."""
import json
import logging
import anthropic

from . import config

log = logging.getLogger("msedcl.llm")
_client = None
MAX_ITERS = 8


def client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()          # ANTHROPIC_API_KEY / auth token / `ant auth login` profile
    return _client


def run_agent(system: str, tools: list, messages: list, exec_tool, max_tokens: int = 4096) -> str:
    """Loop: model -> tool_use blocks -> tool_results (ALL in one user message) -> model ... until end_turn."""
    msgs = [dict(m) for m in messages]
    for _ in range(MAX_ITERS):
        resp = client().messages.create(
            model=config.LLM_MODEL,
            max_tokens=max_tokens,
            # large, stable prefix (schema + rules) -> cache it
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            tools=tools,
            messages=msgs,
            output_config={"effort": "medium"},
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError("model refused")
        msgs.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            if resp.stop_reason == "max_tokens" and not text:
                raise RuntimeError("response truncated")
            return text
        results = []
        for b in resp.content:
            if b.type != "tool_use":
                continue
            try:
                res = exec_tool(b.name, b.input if isinstance(b.input, dict) else json.loads(b.input))
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(res, default=str, ensure_ascii=False)[:24000]})
            except Exception as e:      # tool failure is reported to the model, not swallowed
                results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                                "content": f"Tool error: {str(getattr(e, 'orig', e)).splitlines()[0][:300]}"})
        msgs.append({"role": "user", "content": results})
    raise RuntimeError("tool loop limit reached")
