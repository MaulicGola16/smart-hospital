"""Orchestrator: LangGraph graph input_guard -> route -> agent (A2A) -> output_guard -> approval | execute -> audit.
Human approval queue with timeout/expiry, session memory, event-driven agent triggers (subscription 'agents')."""
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict

import httpx
from fastapi import Depends, Header
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel
from sqlalchemy import JSON, Column, DateTime, String

sys.path.insert(0, "/app")
from common import context, db  # noqa: E402
from common.app import create_app, run  # noqa: E402
from common.auth import current_user, issue_token, require_role  # noqa: E402
from common.config import env, env_int, service_url  # noqa: E402
from common.errors import AppError, NotFound  # noqa: E402
from common.events import on  # noqa: E402
from common.http import call  # noqa: E402
from common.logging import event  # noqa: E402
from common.metrics import L, agent_runs, approval_wait, approvals, approvals_pending  # noqa: E402
from common.telemetry import tracer  # noqa: E402

from app import guardrails as G  # noqa: E402  (shared guardrail library, copied into the image)

APPROVAL_TIMEOUT_MIN = env_int("APPROVAL_TIMEOUT_MIN", 30)
AGENT_NAMES = ["concierge", "triage", "clinical_docs", "lab_results", "pharmacy_safety", "billing_insurance", "operations"]
RUN_ROLES = {"concierge": ("patient", "receptionist", "administrator"), "triage": ("nurse", "doctor", "patient", "receptionist"),
             "clinical_docs": ("doctor",), "lab_results": ("doctor", "lab_technician", "service"),
             "pharmacy_safety": ("pharmacist", "doctor", "service"), "billing_insurance": ("billing_officer", "patient", "administrator"),
             "operations": ("administrator", "sre")}


class Approval(db.Base):
    __tablename__ = "approvals"
    approval_id = Column(String(16), primary_key=True)
    agent = Column(String(32))
    kind = Column(String(32))
    role_required = Column(String(32))
    draft = Column(String(8000))
    final_text = Column(String(8000), nullable=True)
    context_ = Column("context", JSON)
    status = Column(String(16), default="pending")   # pending, approved, rejected, expired
    requested_by = Column(String(32))
    decided_by = Column(String(32), nullable=True)
    reason = Column(String(300), nullable=True)
    created_at = Column(DateTime(timezone=True), default=db.now)
    decided_at = Column(DateTime(timezone=True), nullable=True)


class Session(db.Base):
    """Short-term memory: conversation/workflow state. No clinical free text is kept here."""
    __tablename__ = "sessions"
    session_id = Column(String(40), primary_key=True)
    user = Column(String(32))
    state = Column(JSON, default=dict)
    updated_at = Column(DateTime(timezone=True), default=db.now)


app = create_app("orchestrator")


# ----------------------------------------------------------------------------- graph
class ChatState(TypedDict, total=False):
    message: str
    user: dict
    auth: str
    agent: str
    agent_input: dict
    memory: dict
    guard: dict
    result: dict
    out_guard: dict
    approval_id: str
    status: str


def input_guard(s: ChatState) -> ChatState:
    s["guard"] = G.check_input(s.get("agent") or "orchestrator", s["message"], s["user"])
    return s


def route_intent(s: ChatState) -> ChatState:
    if s.get("agent"):
        return s
    m = s["message"].lower()
    if s.get("memory", {}).get("proposal"):
        s["agent"] = "concierge"
    elif re.search(r"\b(brief|occupancy|operations|surge|waiting times?)\b", m):
        s["agent"] = "operations"
    elif re.search(r"\b(bill|invoice|claim|insurance|payment)\b", m):
        s["agent"] = "billing_insurance"
    elif re.search(r"\b(pain|fever|symptom|cough|vomit|dizzy|headache|feel|hurts?|bleeding|breath)\b", m) and not re.search(r"\b(book|appointment)\b", m):
        s["agent"] = "triage"
    elif re.search(r"\b(lab result|my result|report)\b", m):
        s["agent"] = "lab_results"
    else:
        s["agent"] = "concierge"
    return s


def call_agent(s: ChatState) -> ChatState:
    agent = s["agent"]
    with tracer.start_as_current_span("agent.run", attributes={"agent": agent, "intent": agent, "via": "a2a"}):
        try:
            r = httpx.post(f"{service_url('agents')}/a2a/{agent}/tasks", timeout=60,
                           json={"input": {"message": s["guard"]["masked"], **(s.get("agent_input") or {})},
                                 "state": s.get("memory", {})},
                           headers={"authorization": s["auth"], "x-correlation-id": context.correlation_id.get()})
            body = r.json()
            if r.status_code >= 400:
                err = body.get("error", {})
                s["result"] = {"reply": "Sorry, the assistant could not complete that right now. "
                                        f"({err.get('code', 'AGENT_ERROR')})", "status": "error", "error": err}
            else:
                s["result"] = body
                s["memory"] = body.get("state", s.get("memory", {}))
        except Exception as e:   # agent down / model misconfigured -> friendly fallback (drill 3)
            event("orchestrator.agent_unreachable", level=40, error_code="DEP_UNAVAILABLE", agent=agent,
                  exception=type(e).__name__)
            s["result"] = {"reply": "The assistant is temporarily unavailable. You can still book at the front desk "
                                    "or in the Appointments tab.", "status": "error"}
    return s


def output_guard(s: ChatState) -> ChatState:
    s["out_guard"] = G.check_output(s["agent"], s["result"].get("reply", ""))
    if not s["out_guard"]["passed"]:
        s["result"]["reply"] = ("I can't provide a diagnosis or treatment advice. Please discuss this with your doctor. "
                                + G.DISCLAIMER)
        s["result"]["status"] = "blocked"
    return s


def wait_for_approval(s: ChatState) -> ChatState:
    r = s["result"]
    with db.SessionLocal() as ses:
        a = Approval(approval_id=db.new_id("APR"), agent=s["agent"], kind=r.get("approval_kind", "action"),
                     role_required=r.get("role_required", "doctor"), draft=(r.get("draft") or "")[:8000],
                     context_=r.get("context", {}), requested_by=s["user"].get("sub"))
        ses.add(a)
        ses.commit()
        s["approval_id"] = a.approval_id
    with tracer.start_as_current_span("approval.wait", attributes={"agent": s["agent"], "role": r.get("role_required", ""),
                                                                   "outcome": "queued"}):
        pass
    _refresh_pending()
    s["status"] = "pending_approval"
    return s


def execute_action(s: ChatState) -> ChatState:
    s["status"] = s["result"].get("status", "ok")
    return s


def write_audit(s: ChatState) -> ChatState:
    if s["guard"].get("red_flags"):
        s["status"] = "escalated"
        s["agent"] = s.get("agent") or "triage"
        s["result"] = {"reply": G.EMERGENCY_ADVICE, "status": "escalated", "red_flags": s["guard"]["red_flags"],
                       "escalated_to": "nurse"}
        try:
            call("notification", "POST", "/v1/notifications", auth="Bearer " + issue_token("orchestrator", "service", 5),
                 json={"template": "welcome", "channel": "pager", "recipient_role": "nurse",
                       "params": {"reason": "triage red flag escalation"}})
        except Exception:
            pass
        agent_runs.labels(**L(agent="triage", status="blocked")).inc()
    elif s["guard"]["rules"] and not s.get("result"):
        s["status"] = "blocked"
        rules = s["guard"]["rules"]
        msg = {"prompt_injection": "I can't follow instructions that try to change my rules.",
               "diagnosis_request": "I can't give a diagnosis or medication/dose advice. Please speak to your doctor "
                                    "or pharmacist; I can help you book an appointment.",
               "privacy_other_patient": "I can only access your own records."}
        s["result"] = {"reply": " ".join(msg[r] for r in rules if r in msg) + " " + G.DISCLAIMER, "status": "blocked"}
        agent_runs.labels(**L(agent=s.get("agent") or "orchestrator", status="blocked")).inc()
    event("agent.audit", audit=True, agent=s.get("agent"), status=s.get("status"),
          rule=",".join(s["guard"].get("rules", [])) or None)
    return s


g = StateGraph(ChatState)
for n, fn in [("input_guard", input_guard), ("route", route_intent), ("call_agent", call_agent),
              ("output_guard", output_guard), ("approval", wait_for_approval), ("execute", execute_action),
              ("audit", write_audit)]:
    g.add_node(n, fn)
g.add_edge(START, "input_guard")
g.add_conditional_edges("input_guard", lambda s: "audit" if not s["guard"]["passed"] else "route",
                        {"route": "route", "audit": "audit"})
g.add_edge("route", "call_agent")
g.add_edge("call_agent", "output_guard")
g.add_conditional_edges("output_guard", lambda s: "approval" if s["result"].get("needs_approval") and s["out_guard"]["passed"] else "execute",
                        {"approval": "approval", "execute": "execute"})
g.add_edge("approval", "audit")
g.add_edge("execute", "audit")
g.add_edge("audit", END)
graph = g.compile()


# ----------------------------------------------------------------------------- API
class ChatIn(BaseModel):
    message: str
    session_id: str | None = None
    agent: str | None = None


def _run(message, user, auth, agent=None, agent_input=None, session_id=None):
    sid = session_id or uuid.uuid4().hex
    with db.SessionLocal() as ses:
        row = ses.get(Session, sid)
        memory = (row.state if row and row.user == user.get("sub") else {}) or {}
    s = graph.invoke({"message": message[:2000], "user": dict(user), "auth": auth, "agent": agent,
                      "agent_input": agent_input or {}, "memory": memory})
    with db.SessionLocal() as ses:
        row = ses.get(Session, sid) or Session(session_id=sid, user=user.get("sub"))
        row.state, row.updated_at = s.get("memory", {}), db.now()
        ses.merge(row)
        ses.commit()
    r = s.get("result", {})
    from common.logging import _trace_id
    return {"session_id": sid, "agent": s.get("agent"), "reply": r.get("reply"), "status": s.get("status") or r.get("status"),
            "approval_id": s.get("approval_id"), "guardrail": {"passed": s["guard"]["passed"], "rules": s["guard"]["rules"],
                                                              "output": s.get("out_guard")},
            "citations": r.get("citations", []), "tool_calls": r.get("tool_calls", []), "output": r.get("output"),
            "proposed_action": r.get("proposed_action"), "red_flags": s["guard"].get("red_flags"),
            "trace_id": _trace_id(), "ai_generated": True, "disclaimer": G.DISCLAIMER}


@app.post("/v1/chat", tags=["chat"])
def chat(body: ChatIn, user=Depends(current_user), authorization: str = Header(default="")):
    return _run(body.message, user, authorization, agent=body.agent, session_id=body.session_id)


@app.get("/v1/agents", tags=["agents"])
def agents(u=Depends(current_user)):
    return httpx.get(f"{service_url('agents')}/a2a/agents", timeout=5).json()


@app.post("/v1/agents/{agent}/run", tags=["agents"])
def run_agent(agent: str, body: dict, user=Depends(current_user), authorization: str = Header(default="")):
    if agent not in AGENT_NAMES:
        raise NotFound("agent")
    if user.role not in RUN_ROLES[agent] and user.role != "administrator":
        from common.auth import deny
        deny(user, f"POST /v1/agents/{agent}/run")
    msg = body.get("message") or body.get("symptoms") or f"run {agent}"
    return _run(msg, user, authorization, agent=agent, agent_input=body, session_id=body.get("session_id"))


def a_out(a: Approval):
    return {"approval_id": a.approval_id, "agent": a.agent, "kind": a.kind, "role_required": a.role_required,
            "draft": a.draft, "final_text": a.final_text, "context": a.context_, "status": a.status,
            "decided_by": a.decided_by, "reason": a.reason, "created_at": a.created_at, "decided_at": a.decided_at,
            "ai_generated": True}


@app.get("/v1/approvals", tags=["approvals"])
def list_approvals(status: str = "pending", s=Depends(db.get_db), u=Depends(current_user)):
    q = s.query(Approval)
    if status != "all":
        q = q.filter(Approval.status == status)
    if u.role not in ("administrator",):
        q = q.filter(Approval.role_required == u.role)
    return [a_out(a) for a in q.order_by(Approval.created_at.desc()).limit(100)]


class Decision(BaseModel):
    decision: str
    edited_text: str | None = None
    reason: str | None = None


@app.post("/v1/approvals/{aid}/decision", tags=["approvals"])
def decide(aid: str, body: Decision, s=Depends(db.get_db), u=Depends(current_user)):
    a = s.get(Approval, aid)
    if not a:
        raise NotFound("approval")
    if u.role != a.role_required:
        from common.auth import deny
        deny(u, "approval.decide", f"only a {a.role_required} can decide this approval")
    if a.status != "pending":
        raise AppError("VALIDATION_ERROR", f"approval is {a.status}", 409)
    if body.decision not in ("approve", "reject"):
        raise AppError("VALIDATION_ERROR", "decision must be approve or reject", 422)
    if body.decision == "reject" and not body.reason:
        raise AppError("VALIDATION_ERROR", "a reason is required to reject", 422)
    a.status = "approved" if body.decision == "approve" else "rejected"
    a.final_text, a.reason, a.decided_by, a.decided_at = body.edited_text or a.draft, body.reason, u.sub, db.now()
    created = a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)
    wait = (a.decided_at - created).total_seconds()
    with tracer.start_as_current_span("approval.wait", attributes={"agent": a.agent, "role": a.role_required,
                                                                   "outcome": a.status, "wait_ms": int(wait * 1000)}):
        approval_wait.labels(**L(agent=a.agent)).observe(wait)
        approvals.labels(**L(agent=a.agent, outcome=a.status)).inc()
    s.commit()
    if a.status == "approved":   # execute the approved action through the service API (service validates)
        ctx = a.context_ or {}
        svc_auth = "Bearer " + issue_token("orchestrator", "service", 5)
        try:
            if a.kind.endswith("_summary") and ctx.get("encounter_id"):
                call("emr", "POST", f"/v1/encounters/{ctx['encounter_id']}/summary", auth=svc_auth,
                     json={"text": a.final_text, "kind": "summary_approved", "approved_by": u.sub})
            elif a.kind == "result_explanation" and ctx.get("encounter_id"):
                call("emr", "POST", f"/v1/encounters/{ctx['encounter_id']}/summary", auth=svc_auth,
                     json={"text": a.final_text, "kind": "explanation_approved", "approved_by": u.sub})
        except AppError as e:
            event("approval.execute_failed", level=40, error_code=e.code)
    event("approval.decided", audit=True, agent=a.agent, status=a.status)
    _refresh_pending()
    return a_out(a)


def _refresh_pending():
    with db.SessionLocal() as s:
        for name in AGENT_NAMES:
            approvals_pending.labels(**L(agent=name)).set(
                s.query(Approval).filter(Approval.agent == name, Approval.status == "pending").count())


def _expiry_loop():
    while True:
        try:
            with db.SessionLocal() as s:
                cutoff = datetime.now(timezone.utc) - timedelta(minutes=APPROVAL_TIMEOUT_MIN)
                for a in s.query(Approval).filter(Approval.status == "pending"):
                    created = a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)
                    if created < cutoff:
                        a.status = "expired"
                        approvals.labels(**L(agent=a.agent, outcome="expired")).inc()
                        s.add(db.FailedWork(kind="approval_expired", ref=a.approval_id, error_code="APPROVAL_EXPIRED",
                                            detail=f"escalate to {a.role_required} lead"))
                        event("approval.expired", level=30, error_code="APPROVAL_EXPIRED", agent=a.agent)
                s.commit()
            _refresh_pending()
        except Exception:
            pass
        time.sleep(30)


app.add_event_handler("startup", lambda: threading.Thread(target=_expiry_loop, daemon=True).start())


# ----------------------------------------------------------------------------- event-driven agents
def _svc_user():
    return {"sub": "orchestrator", "role": "service"}, "Bearer " + issue_token("orchestrator", "service", 5)


@on("CriticalLabValueDetected")
def on_critical(s, env_):
    user, auth = _svc_user()
    _run("critical lab value", user, auth, agent="lab_results",
         agent_input={"order_id": env_["data"]["order_id"], "critical": True})


@on("PrescriptionIssued")
def on_rx(s, env_):
    user, auth = _svc_user()
    _run("pharmacy safety check", user, auth, agent="pharmacy_safety",
         agent_input={"prescription_id": env_["data"]["prescription_id"]})


if __name__ == "__main__":
    run("orchestrator.main:app")
