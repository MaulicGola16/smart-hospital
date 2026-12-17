"""Agents service: hosts the seven agents, each with an A2A agent card and task endpoint, plus the MCP server
exposing the curated tools. Called by the orchestrator with the end user's token (identity propagation)."""
import time

from fastapi import Depends, Header, Request
from pydantic import BaseModel

from common import context
from common.app import create_app, run
from common.auth import current_user, require_role
from common.config import env
from common.errors import AppError
from common.logging import event
from common.metrics import L, agent_duration, agent_runs
from common.telemetry import tracer

from . import guardrails as G
from . import rag, tools
from .agents import AGENTS, CARDS

SELF = env("AGENTS_PUBLIC_URL", "http://agents:8000")
app = create_app("agents-service", consume=False, relay=False)


@app.on_event("startup")
def _ingest():
    import threading

    def go():
        try:
            r = rag.ingest()
            event("rag.ingested", operation=str(r))
        except Exception as e:
            event("rag.ingest_failed", level=40, error_code="DEP_UNAVAILABLE", exception=type(e).__name__)
    threading.Thread(target=go, daemon=True).start()


def card(name):
    title, desc, autonomy = CARDS[name]
    return {"name": name, "title": title, "description": desc, "autonomy": autonomy, "version": "1.0",
            "url": f"{SELF}/a2a/{name}", "protocol": "a2a-json-rpc-lite", "capabilities": {"streaming": False},
            "skills": [{"id": name, "name": title, "description": desc}],
            "tools": sorted(G.ALLOWED_TOOLS[name]), "authentication": {"schemes": ["bearer"]}}


@app.get("/a2a/agents", tags=["a2a"])
def list_cards():
    return [card(n) for n in AGENTS]


@app.get("/a2a/{agent}/.well-known/agent.json", tags=["a2a"])
def agent_card(agent: str):
    if agent not in AGENTS:
        raise AppError("NOT_FOUND", "unknown agent", 404)
    return card(agent)


class Task(BaseModel):
    input: dict
    state: dict = {}


@app.post("/a2a/{agent}/tasks", tags=["a2a"])
def run_task(agent: str, task: Task, user=Depends(current_user), authorization: str = Header(default="")):
    context.auth_header.set(authorization)
    if agent not in AGENTS:
        raise AppError("NOT_FOUND", "unknown agent", 404)
    tools.TRACE.clear()
    t0 = time.perf_counter()
    status = "ok"
    with tracer.start_as_current_span("agent.run", attributes={"agent": agent, "intent": task.input.get("intent", agent)}) as span:
        try:
            out = AGENTS[agent](task.input, dict(user), task.state)
            if out.get("status") == "escalated":
                status = "blocked"
            out.setdefault("ai_generated", True)
            out["agent"] = agent
            out["tool_calls"] = list(tools.TRACE)
            out["state"] = task.state
            return out
        except AppError as e:
            status = "blocked" if e.code == "GUARDRAIL_BLOCKED" else "failed"
            raise
        except Exception as e:
            status = "failed"
            event("agent.failed", level=40, agent=agent, error_code="AGENT_ERROR", exception=type(e).__name__)
            raise AppError("AGENT_ERROR", f"{agent} agent failed", 500)
        finally:
            span.set_attribute("status", status)
            agent_runs.labels(**L(agent=agent, status=status)).inc()
            agent_duration.labels(**L(agent=agent)).observe(time.perf_counter() - t0)


@app.post("/v1/kb/ingest", tags=["rag"])
def ingest(u=Depends(require_role("administrator"))):
    return rag.ingest()


@app.get("/v1/kb/search", tags=["rag"])
def search(q: str, u=Depends(current_user)):
    return rag.retrieve(q)


try:   # MCP server over the same curated tools (agents and external MCP clients)
    _mcp = tools.mcp_server()
    app.mount("/", _mcp.sse_app())   # mounted last: FastAPI routes keep precedence
except Exception as _e:   # pragma: no cover
    event("mcp.disabled", level=30, exception=type(_e).__name__)

if __name__ == "__main__":
    run("app.main:app")
