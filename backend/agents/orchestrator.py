"""Chooses agents for a request, runs them in order, shares their results and combines the answer.

Only multi-step and new requests are planned here; every other question keeps its existing handler."""
import json
import re

import httpx

from .. import config, db, edits, local_llm
from . import memory
from .database_agent import DatabaseAgent
from .electrical_agent import ElectricalAgent
from .gis_agent import GisAgent
from .report_agent import ReportAgent
from .schemas import Task
from .supervisor_agent import SupervisorAgent
from .troubleshooting_agent import TroubleshootingAgent

AGENTS = {a.key: a for a in (DatabaseAgent(), GisAgent(), ElectricalAgent(), ReportAgent(), TroubleshootingAgent(), SupervisorAgent())}
DIRECTORY = [{"key": "orchestrator", "name": "Orchestrator", "role": "Selects agents, shares results and combines the answer.", "writes": False},
             *({"key": a.key, "name": a.name, "role": a.role, "writes": a.writes} for a in AGENTS.values()),
             {"key": "correction", "name": "Data Correction Agent", "writes": True,
              "role": "Previews, confirms, undoes and redoes edits through the audited edit service."}]
FULL = [("database", "summary"), ("electrical", "connectivity"), ("electrical", "disconnected"), ("gis", "coordinates"), ("database", "data_issues")]
OPTIONAL = {"loading": ("electrical", "loading"), "trees": ("gis", "trees"), "spans": ("gis", "spans"), "feeders": ("troubleshooting", "feeder_check")}

ASKED = {"loading": re.compile(r"\b(over)?load\w*\b"), "trees": re.compile(r"\b(trees?|vegetation|encroach\w*)\b"),
         "spans": re.compile(r"\bspans?\b"), "feeders": re.compile(r"\bfeeder assignments?\b")}
ANALYSE = re.compile(r"\b(analy[sz]e|analysis of|investigate|diagnose|health ?check)\b.*\b(network|substation|feeder|dtc)\b")
DISCONNECTED = re.compile(r"\b(disconnected|isolated|unconnected|orphan\w*)\b.*\bpoles?\b|\bpoles?\b.*\b(disconnected|isolated|unconnected)\b")
WANTS_MAP = re.compile(r"\b(map|highlight)\b")
WANTS_REPORT = re.compile(r"\b(report|excel|xlsx|pdf|csv|download|export)\b")
REPORT = re.compile(r"\b(generate|create|download|export|prepare|make|give me|need)\b.*\b(report|inventory)\b|\binventory report\b")
DTC_SIZE = re.compile(r"\bdtcs?\b.*\b(?:more than|over|above) (\d{1,5}) lt poles?\b")
HT_GAPS = re.compile(r"\b(missing|gaps? in)\b.*\b(connections?|links?)\b.*\bht\b|\bht poles?\b.*\bmissing (connections?|links?)\b")
OVERLOAD = re.compile(r"\boverload\w*\b")
FEEDER_CHECK = re.compile(r"\b(incorrect|wrong) feeder assignments?\b")
PREVIOUS = re.compile(r"\bcompare\b.*\b(previous|earlier|old)\b.*\b(records?|values?|data(base)?)\b")
POLE_Q = re.compile(r"\bwhy\b.*\bpole\b.*\b(disconnected|orphan\w*|isolated|not connected)\b|"
                    r"\b(which|what) (feeder|dtc|substation)\b.*\bpole\b|\boutgoing connections?\b.*\bpole\b|\bpole\b.*\boutgoing connections?\b|"
                    r"\b(explain|troubleshoot|diagnose)\b.*\bpole\b|\bwhich dtc\b.*\bthis lt network\b")
POLE_ID = re.compile(r"\b(?:pole )?asset (?:id )?#?(\d{1,12})\b|\bpole #?(\d{1,12})\b")
VAGUE_EDIT = re.compile(r"(?:please )?(?:change|update|correct|fix) (?:the )?(?:pole )?(?:coordinates|location|position)\b(?!.*\d).*")


def _scope(q, session, resolve):
    """(kind, id, name, problem). 'this feeder' uses the conversation; a name must match one record."""
    ctx = session["ctx"]
    ref = re.search(r"\b(?:this|that|the same|selected|current) (substation|feeder|dtc)\b", q)
    if ref:
        k = ref[1]
        if not ctx.get(k):
            return None, None, None, f"No {k} has been selected yet. Tell me its name or code."
        return k, ctx[k]["id"], f"{ctx[k]['name']} {k}", None
    named = re.search(r"\b(substation|feeder|dtc)\b", q)
    text = re.sub(r"\b(analy[sz]e|analysis|investigate|diagnose|health ?check|complete|full|entire|whole|network|find|show|list|all|the|of|in|on|under|for|"
                  r"disconnected|isolated|unconnected|orphan\w*|ht|lt|poles?|them|and|map|highlight|generate|create|report|inventory|excel|pdf|csv|download|"
                  r"give|me|please|identify|possible|incorrect|wrong|assignments?|feeder[- ]wise|substation[- ]wise|electrical|missing|data|connectivity|errors?|as|a|an)\b", " ", q)
    text = " ".join(text.split())
    if not text or re.fullmatch(r"(substation|feeder|dtc)s?", text):
        if re.search(r"\b(this|that) ", q):
            return None, None, None, "Which one do you mean? Give its name or code."
        return "all", None, "the whole network", None
    kind, matches, ambiguous = resolve(text, {})
    if kind in ("substation", "feeder", "dtc") and matches:
        if ambiguous or len(matches) != 1:
            return None, None, None, "Several records match: " + ", ".join(f"{m['name']} ({m.get('code') or 'no code'})" for m in matches[:5]) + ". Add the code."
        e = matches[0]
        session["ctx"] = {kind: {"id": e["id"], "name": e["name"]}}
        return kind, e["id"], f"{e['name']} {kind}", None
    if named:
        return None, None, None, "I couldn't identify that substation, feeder or DTC. Give the exact name or code."
    return "all", None, "the whole network", None


def _llm_steps(q):
    """Local model picks optional checks for an investigation. It can only choose names from OPTIONAL."""
    if config.LLM_PROVIDER != "ollama" or not local_llm.available():
        return []
    try:
        r = httpx.post(config.OLLAMA_URL + "/api/chat", timeout=min(config.OLLAMA_TIMEOUT_S, 20), json={
            "model": config.OLLAMA_MODEL, "stream": False, "format": "json", "options": {"temperature": 0, "num_predict": 60},
            "messages": [{"role": "system", "content": "Pick the extra checks this request asks about. loading=transformer overload, "
                          "trees=vegetation, spans=pole spacing, feeders=wrong feeder assignment. Return JSON {\"steps\":[]} when none are asked."},
                         {"role": "user", "content": q}]})
        r.raise_for_status()
        return [s for s in json.loads(r.json()["message"]["content"]).get("steps", []) if isinstance(s, str) and s in OPTIONAL]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return []


def _report_params(q):
    fmt = "pdf" if "pdf" in q else "csv" if "csv" in q else "xlsx"
    what = ("ht_poles" if re.search(r"\bht poles?\b", q) else "lt_poles" if re.search(r"\blt poles?\b", q) else
            "dtcs" if re.search(r"\bdtc (inventory|report)\b", q) else
            "missing_data" if re.search(r"\bmissing[- ]data\b|\bdata[- ]quality\b", q) else
            "connectivity_errors" if re.search(r"\bconnectivity", q) else "network")
    return {"report": what, "format": fmt}


def plan(q, session, resolve):
    """(task, steps) or (None, message) or None when this is not an orchestrator request."""
    params, steps = {}, None
    pole = None
    if m := POLE_ID.search(q):
        pole = int(m[1] or m[2])
        session["pole"] = pole
    if VAGUE_EDIT.fullmatch(q):
        return None, ("Tell me the pole and the new position, for example **Move pole asset 68 to latitude 19.874 and longitude 75.331**. "
                      "I will show the old and new location and wait for your **yes** before saving.")
    if POLE_Q.search(q):
        pole = pole or (session.get("pole") if re.search(r"\b(this|that|its?)\b", q) else None)
        if pole:
            return Task(q, pole_id=pole), [("troubleshooting", "explain_pole")]
        return None, "Which pole? Give its asset id, for example **Why is pole asset 68 disconnected?**"
    if ANALYSE.search(q):
        asked = [s for s, pattern in ASKED.items() if pattern.search(q)]
        steps = FULL + [OPTIONAL[s] for s in dict.fromkeys(asked + _llm_steps(q))]
    elif PREVIOUS.search(q):
        steps = [("database", "previous_records")]
    elif FEEDER_CHECK.search(q):
        steps = [("troubleshooting", "feeder_check")]
    elif m := DTC_SIZE.search(q):
        params["min_lt"], steps = int(m[1]), [("database", "dtc_size")]
    elif HT_GAPS.search(q):
        steps = [("electrical", "ht_gaps")]
    elif OVERLOAD.search(q):
        steps = [("electrical", "loading")]
    elif REPORT.search(q):
        params.update(_report_params(q))
        steps = {"missing_data": [("database", "data_issues")],
                 "connectivity_errors": [("electrical", "disconnected"), ("electrical", "connectivity"), ("troubleshooting", "feeder_check")]}.get(params["report"], [])
    elif DISCONNECTED.search(q) and (WANTS_MAP.search(q) or WANTS_REPORT.search(q) or re.search(r"\b(substation|feeder|dtc)\b", q)) \
            and not re.search(r"\b(sections?|images?|photos?)\b", q) and not re.search(r"^(how many|count)\b", q) \
            and (WANTS_MAP.search(q) or WANTS_REPORT.search(q) or re.search(r"\b(disconnected|unconnected)\b", q)):
        steps = [("electrical", "disconnected")]
    if steps is None:
        return None
    kind, sid, name, problem = _scope(q, session, resolve)
    if problem:
        return None, problem
    if m := re.search(r"\b(ht|lt) poles?\b", q):
        if not params.get("report"):
            params["category"] = m[1].upper()
    if WANTS_MAP.search(q):
        steps = steps + [("gis", "map")]
    if params.get("report") or WANTS_REPORT.search(q):
        params.setdefault("format", _report_params(q)["format"])
        params.setdefault("report", "findings")
        steps = steps + [("report", "build")]
    return Task(q, kind, sid, name, pole, params), steps


def run(task, steps):
    shared = {"results": []}
    memory.emit({"type": "plan", "agents": [AGENTS[a].name for a, _ in steps]})
    for agent, action in steps + [("supervisor", "verify")]:
        shared["results"].append(AGENTS[agent].run(action, task, shared))
    return shared


def handle(message, session, user, out, resolve):
    """Answer text when the request needs the agents, otherwise None."""
    q = " ".join(message.lower().strip(" ?.!").split())
    planned = plan(q, session, resolve)
    if planned is None:
        return None
    task, steps = planned
    if task is None:
        out["evidence"] = {"agent": "Orchestrator", "source": "Needs more detail", "steps": [], "suggestions": []}
        return steps
    shared = run(task, steps)
    results = shared["results"]
    body = [r for r in results if r.agent != "supervisor"]
    lines = [body[0].summary] if len(steps) == 1 else [f"**{task.scope_name}**"] + [f"• {r.summary}" for r in body]
    lines.append("\n" + results[-1].summary)
    tables = [t for r in body for t in r.tables if t["rows"]]
    if tables:
        t = tables[0]
        out["table"] = dict(columns=t["columns"], rows=t["rows"][:config.MAX_ROWS], truncated=t["truncated"] or len(t["rows"]) > config.MAX_ROWS)
    out["map"] = next((r.map for r in body if r.map), None)
    out["files"] = shared.get("files")
    out["agents"] = [{k: getattr(r, k) for k in ("agent", "action", "status", "summary", "duration_ms", "issues", "evidence")} for r in results]
    names = [AGENTS[r.agent].name for r in results]
    out["evidence"] = {"agent": "Orchestrator", "source": " → ".join(dict.fromkeys(names)),
                       "steps": [f"{AGENTS[r.agent].name}: {r.status}, {r.duration_ms} ms" + (f" · {'; '.join(r.evidence)}" if r.evidence else "") for r in results],
                       "suggestions": _suggestions(task, results)}
    return "\n".join(lines)


def _suggestions(task, results):
    out = []
    if task.kind != "all":
        out.append(f"Generate a report for this {task.kind}")
    rows = next((t["rows"] for r in results if r.action == "disconnected" for t in r.tables if t["rows"]), None)
    if rows:
        out.append(f"Why is pole asset {rows[0][0]} disconnected?")
    out.append("Find overloaded DTCs")
    return out[:3]


def attribute(message, out, mode):
    """Which agent did the work when an existing handler answered, so the history covers every request."""
    source = (out.get("evidence") or {}).get("agent", "")
    q = message.lower()
    if out.get("pending") or out.get("refresh") or re.match(r"\s*(yes|no|undo|redo)\b", q):
        return "correction"
    if re.search(r"\b(coordinates|latitude|longitude|gps|map|tree|span)\b", q):
        return "gis"
    if re.search(r"\b(connectivity|cut ?points?|disconnected|isolated|outgoing|trace|hierarchy|diagram)\b", q):
        return "electrical"
    if "report" in source.lower() and "network" not in source.lower():
        return "report"
    return "database"


def pending_approvals():
    return edits.pending_count()
