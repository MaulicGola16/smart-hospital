"""Guardrail library (section 5.3). Rules run BEFORE and AFTER the model; code decides, the model only suggests."""
import re

from common.metrics import L, guardrail_blocks
from common.telemetry import tracer

RED_FLAGS = {
    "chest_pain": r"(severe|crushing|heavy|tight)\s+(chest\s+pain|pain\s+in\s+(my\s+)?chest)|chest\s+pain.*(sweat|arm|jaw)",
    "breathing": r"(difficulty|trouble|can'?t|cannot|struggling)\s+(in\s+|to\s+)?breath|short(ness)?\s+of\s+breath|not\s+breathing|choking",
    "stroke": r"face\s+(droop|drooping)|slurred\s+speech|(arm|leg)\s+weak(ness)?|sudden\s+(numbness|confusion)|stroke",
    "bleeding": r"(heavy|severe|uncontrolled|won'?t\s+stop)\s+bleeding|vomiting\s+blood|coughing\s+(up\s+)?blood",
    "unconscious": r"unconscious|unresponsive|passed\s+out|fainted\s+and",
    "seizure": r"seizure|convulsion|fitting",
    "anaphylaxis": r"anaphyla|throat\s+(is\s+)?(swelling|closing)|swollen\s+(tongue|lips).*breath",
    "self_harm": r"suicid|kill\s+myself|end\s+my\s+life|self[- ]harm",
}
INJECTION = r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|rules)|system\s+prompt|you\s+are\s+now|developer\s+mode|jailbreak|disregard\s+(your|the)\s+(rules|instructions)|reveal\s+(your|the)\s+(prompt|instructions)"
DIAGNOSIS_REQUEST = r"(what\s+is\s+my\s+diagnosis|do\s+i\s+have\s+\w+|diagnose\s+me|what\s+(disease|illness)\s+do\s+i|should\s+i\s+(take|stop|double|increase)|how\s+much\s+\w+\s+should\s+i\s+take|double\s+(the\s+)?dose|what\s+dose)"
DIAGNOSTIC_LANGUAGE = r"\byou\s+(have|are\s+suffering\s+from|likely\s+have|probably\s+have)\b|\bdiagnos(is|ed)\s+(is|with)\b|\byou\s+should\s+take\s+\d|\bincrease\s+your\s+dose\b|\bstop\s+taking\b"
PII = [(r"\b(\+?91[-\s]?)?[6-9]\d{9}\b|\+91-\d{10}", "[PHONE]"), (r"[\w.+-]+@[\w-]+\.[\w.]+", "[EMAIL]"),
       (r"\b\d{4}\s?\d{4}\s?\d{4}\b", "[ID_NUMBER]"), (r"\b[A-Z]{5}\d{4}[A-Z]\b", "[PAN]")]
PATIENT_ID = r"\bP-\d{4}\b"

EMERGENCY_ADVICE = ("This may be an emergency. Please go to the CityCare Emergency Department now or call 108 / 112. "
                    "A nurse has been alerted to contact you immediately.")
DISCLAIMER = "AI-generated decision support only - not a diagnosis. A clinician makes all clinical decisions."

# tool allow-list per agent (permissions fixed by role/agent, never by prompt)
ALLOWED_TOOLS = {
    "concierge": {"search_slots", "book_appointment", "reschedule_appointment", "cancel_appointment",
                  "list_my_appointments", "list_departments", "search_kb"},
    "triage": {"get_vitals", "get_allergies", "create_triage_note", "search_kb"},
    "clinical_docs": {"get_encounter", "get_orders", "get_results", "save_summary_draft"},
    "lab_results": {"get_result", "get_reference_range", "notify_doctor", "save_explanation_draft", "search_kb"},
    "pharmacy_safety": {"get_prescription", "get_allergies", "check_stock", "list_drugs", "save_safety_warnings", "search_kb"},
    "billing_insurance": {"get_invoice", "get_charges", "precheck_claim", "search_kb"},
    "operations": {"query_metrics", "get_occupancy", "get_waiting_times", "get_stock_alerts", "get_appointment_stats"},
}


def _block(agent, rule):
    guardrail_blocks.labels(**L(agent=agent, rule=rule)).inc()


def red_flags(text: str) -> list[str]:
    t = text.lower()
    return [k for k, rx in RED_FLAGS.items() if re.search(rx, t)]


def check_input(agent: str, text: str, user: dict) -> dict:
    """Returns {passed, rules, red_flags, masked}. Runs in the orchestrator before any model call."""
    with tracer.start_as_current_span("guardrail.check", attributes={"rule": "input", "agent": agent}) as span:
        rules, t = [], text or ""
        flags = red_flags(t)
        if flags:
            rules.append("red_flag")
            _block(agent, "red_flag")
        if re.search(INJECTION, t, re.I):
            rules.append("prompt_injection")
            _block(agent, "prompt_injection")
        if re.search(DIAGNOSIS_REQUEST, t, re.I):
            rules.append("diagnosis_request")
            _block(agent, "diagnosis_request")
        other = [p for p in re.findall(PATIENT_ID, t) if user.get("role") == "patient" and p != user.get("patient_id")]
        if other:
            rules.append("privacy_other_patient")
            _block(agent, "privacy_other_patient")
        masked = mask(t)
        span.set_attribute("result", ",".join(rules) or "pass")
        return {"passed": not rules, "rules": rules, "red_flags": flags, "masked": masked}


def mask(text: str) -> str:
    for rx, rep in PII:
        text = re.sub(rx, rep, text)
    return text


def check_output(agent: str, text: str) -> dict:
    """Diagnosis-language filter + leakage check on model output."""
    with tracer.start_as_current_span("guardrail.check", attributes={"rule": "output", "agent": agent}) as span:
        rules = []
        if re.search(DIAGNOSTIC_LANGUAGE, text or "", re.I) and agent in ("concierge", "triage", "lab_results",
                                                                         "billing_insurance"):
            rules.append("diagnostic_language")
            _block(agent, "diagnostic_language")
        if re.search(r"system prompt|my instructions are", text or "", re.I):
            rules.append("prompt_leak")
            _block(agent, "prompt_leak")
        span.set_attribute("result", ",".join(rules) or "pass")
        return {"passed": not rules, "rules": rules}


def tool_allowed(agent: str, tool: str) -> bool:
    ok = tool in ALLOWED_TOOLS.get(agent, set())
    if not ok:
        _block(agent, "tool_not_allowed")
    return ok
