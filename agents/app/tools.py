"""Curated MCP tools over the service APIs. Every call carries the CALLER's token, so services enforce the
caller's role and patient scope (agents never see data the user could not see). Write tools validate strictly."""
import time

import httpx

from common import context
from common.config import env
from common.errors import AppError
from common.http import call
from common.logging import event
from common.telemetry import tracer

from . import rag
from .guardrails import tool_allowed

PROM = env("PROMETHEUS_URL", "http://prometheus:9090")
TRACE: list = []   # per-run tool trace (reset by the agent runner)


def tool(fn):
    fn.is_tool = True
    return fn


def invoke(agent: str, name: str, **kw):
    if not tool_allowed(agent, name):
        raise AppError("GUARDRAIL_BLOCKED", f"tool {name} is not allowed for agent {agent}", 403)
    t0 = time.perf_counter()
    status = "ok"
    with tracer.start_as_current_span("tool.call", attributes={"tool": name, "agent": agent}) as span:
        try:
            return TOOLS[name](**kw)
        except AppError as e:
            status = e.code
            raise
        finally:
            ms = round((time.perf_counter() - t0) * 1000)
            span.set_attribute("status", status)
            span.set_attribute("duration_ms", ms)
            TRACE.append({"tool": name, "status": status, "duration_ms": ms})
            event("tool.call", tool=name, agent=agent, status=status, duration_ms=ms)


# ------------------------------------------------------------------ appointment / patient
@tool
def list_departments():
    return call("doctor-staff", "GET", "/v1/departments", auth="")


@tool
def search_slots(department: str, date: str):
    return call("appointment", "GET", "/v1/appointments/available", params={"department": department, "date": date}, auth="")


@tool
def book_appointment(patient_id: str, slot_id: str, confirmed: bool):
    if not confirmed:
        raise AppError("VALIDATION_ERROR", "patient confirmation required before booking", 422)
    return call("appointment", "POST", "/v1/appointments", json={"patient_id": patient_id, "slot_id": slot_id,
                                                                  "channel": "agent"})


@tool
def reschedule_appointment(appointment_id: str, slot_id: str, confirmed: bool):
    if not confirmed:
        raise AppError("VALIDATION_ERROR", "patient confirmation required", 422)
    return call("appointment", "PUT", f"/v1/appointments/{appointment_id}", json={"slot_id": slot_id})


@tool
def cancel_appointment(appointment_id: str, confirmed: bool):
    if not confirmed:
        raise AppError("VALIDATION_ERROR", "patient confirmation required", 422)
    return call("appointment", "POST", f"/v1/appointments/{appointment_id}/cancel")


@tool
def list_my_appointments(patient_id: str | None = None):
    return call("appointment", "GET", "/v1/appointments", params={"patient_id": patient_id} if patient_id else None)


# ------------------------------------------------------------------ clinical
@tool
def get_vitals(patient_id: str):
    return call("emr", "GET", f"/v1/patients/{patient_id}/vitals")


@tool
def get_allergies(patient_id: str):
    return call("emr", "GET", f"/v1/patients/{patient_id}/allergies")


@tool
def create_triage_note(encounter_id: str, text: str):
    return call("emr", "POST", f"/v1/encounters/{encounter_id}/notes", json={"text": "[AI triage suggestion] " + text[:2000]})


@tool
def get_encounter(encounter_id: str):
    return call("emr", "GET", f"/v1/encounters/{encounter_id}")


@tool
def get_orders(encounter_id: str):
    return call("emr", "GET", f"/v1/encounters/{encounter_id}").get("orders", [])


@tool
def get_results(order_id: str):
    return call("lab", "GET", f"/v1/lab/orders/{order_id}")


get_result = get_results


@tool
def get_reference_range(test_code: str | None = None):
    r = call("lab", "GET", "/v1/lab/reference-ranges", auth="")
    return r.get(test_code, r) if test_code else r


@tool
def save_summary_draft(encounter_id: str, text: str):
    return call("emr", "POST", f"/v1/encounters/{encounter_id}/summary", json={"text": text, "kind": "summary_draft"})


@tool
def save_explanation_draft(order_id: str, text: str):
    return {"order_id": order_id, "saved": "approval_queue"}   # held in the orchestrator approval queue


@tool
def notify_doctor(order_id: str, test: str, doctor: str | None = None):
    return call("notification", "POST", "/v1/notifications", json={
        "template": "critical_lab_alert", "channel": "pager", "recipient_role": "doctor",
        "params": {"order_id": order_id, "test": test}})


# ------------------------------------------------------------------ pharmacy / billing
@tool
def get_prescription(prescription_id: str):
    return call("pharmacy", "GET", f"/v1/pharmacy/prescriptions/{prescription_id}")


@tool
def list_drugs():
    return call("pharmacy", "GET", "/v1/pharmacy/drugs", auth="")


@tool
def check_stock():
    return call("pharmacy", "GET", "/v1/pharmacy/stock")


@tool
def save_safety_warnings(prescription_id: str, warnings: list):
    return call("pharmacy", "POST", f"/v1/pharmacy/prescriptions/{prescription_id}/safety", json={"warnings": warnings})


@tool
def get_invoice(invoice_id: str):
    return call("billing", "GET", f"/v1/invoices/{invoice_id}")


@tool
def get_charges(patient_id: str):
    return call("billing", "GET", "/v1/charges", params={"patient_id": patient_id})


@tool
def precheck_claim(invoice_id: str, documents: list | None = None):
    return call("billing", "POST", "/v1/claims/precheck", json={"invoice_id": invoice_id, "documents": documents or []})


# ------------------------------------------------------------------ operations
@tool
def query_metrics(promql: str):
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": promql}, timeout=5)
    r.raise_for_status()
    return r.json()["data"]["result"]


@tool
def get_occupancy():
    return call("bed-ward", "GET", "/v1/occupancy", auth="")


@tool
def get_waiting_times():
    return query_metrics('histogram_quantile(0.95, sum by (le, department) (rate(sh_opd_wait_seconds_bucket[1h])))')


@tool
def get_stock_alerts():
    return [d for d in call("pharmacy", "GET", "/v1/pharmacy/stock") if d.get("low")]


@tool
def get_appointment_stats():
    return call("appointment", "GET", "/v1/appointments/stats")


@tool
def search_kb(query: str, k: int = 4):
    return rag.retrieve(query, k)


TOOLS = {n: f for n, f in globals().items() if callable(f) and getattr(f, "is_tool", False)}
TOOLS["get_result"] = get_results


def mcp_server():
    """Expose the same curated tools as an MCP server (SSE transport: GET /mcp/sse, POST /mcp/messages/)."""
    from mcp.server.fastmcp import FastMCP
    m = FastMCP("smart-hospital-mcp", sse_path="/mcp/sse", message_path="/mcp/messages/")
    for name, fn in TOOLS.items():
        if name in ("get_result",):
            continue
        m.tool(name=name, description=(fn.__doc__ or name))(fn)
    return m
