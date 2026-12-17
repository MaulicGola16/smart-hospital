"""Prometheus metrics: section 7.3 catalogue (dots -> underscores, Prometheus naming)."""
from prometheus_client import Counter, Gauge, Histogram

from .config import REVISION, SERVICE_NAME, VERSION

S = ["service"]
LAT = (0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8, 1, 2, 5, 10, 30)
LONG = (1, 5, 15, 30, 60, 120, 300, 600, 1800, 3600, 7200)

http_requests = Counter("http_requests_total", "HTTP requests", S + ["method", "route", "status"])
http_duration = Histogram("http_request_duration_seconds", "HTTP latency", S + ["method", "route"], buckets=LAT)
app_info = Gauge("sh_app_info", "Deployment revision", S + ["version", "revision"])

appointments_booked = Counter("sh_appointments_booked_total", "Bookings", S + ["channel", "department"])
appointments_noshow = Counter("sh_appointments_noshow_total", "No-shows", S + ["department"])
appointments_cancelled = Counter("sh_appointments_cancelled_total", "Cancellations", S + ["department"])
opd_wait = Histogram("sh_opd_wait_seconds", "Check-in to consultation", S + ["department"], buckets=LONG)
lab_turnaround = Histogram("sh_lab_turnaround_seconds", "Order to result", S + ["test_group"], buckets=LONG)
lab_critical = Counter("sh_lab_critical_alerts_total", "Critical alerts", S + ["status"])
lab_critical_unacked = Gauge("sh_lab_critical_unacked", "Critical alerts unacknowledged past target", S)
prescriptions_issued = Counter("sh_prescriptions_issued_total", "Prescriptions", S)
stock_low = Counter("sh_pharmacy_stock_low_total", "Stock below reorder", S + ["category"])
stock_level = Gauge("sh_pharmacy_stock_level", "Stock level", S + ["drug"])
beds_occupancy = Gauge("sh_beds_occupancy_ratio", "Occupancy", S + ["ward"])
saga = Counter("sh_admissions_saga_total", "Admission saga steps", S + ["step"])
invoices = Counter("sh_invoices_generated_total", "Invoices", S + ["type"])

events_published = Counter("sh_events_published_total", "Events published", S + ["event_type"])
events_consumed = Counter("sh_events_consumed_total", "Events consumed", S + ["event_type"])
events_dead = Counter("sh_events_dead_lettered_total", "Events dead-lettered", S + ["event_type"])
events_dupes = Counter("sh_events_duplicates_total", "Duplicate events ignored", S + ["event_type"])
events_latency = Histogram("sh_events_latency_seconds", "Publish to consume", S + ["event_type"], buckets=LAT)
outbox_pending = Gauge("sh_outbox_pending", "Unsent outbox rows", S)
sb_active = Gauge("sh_servicebus_active_messages", "Active messages", ["subscription"])
sb_dead = Gauge("sh_servicebus_dead_letter_messages", "Dead-letter messages", ["subscription"])
sb_oldest = Gauge("sh_servicebus_oldest_message_age_seconds", "Oldest active message age", ["subscription"])

agent_runs = Counter("sh_agent_runs_total", "Agent runs", S + ["agent", "status"])
agent_duration = Histogram("sh_agent_duration_seconds", "Agent duration", S + ["agent"], buckets=LAT)
guardrail_blocks = Counter("sh_agent_guardrail_blocks_total", "Guardrail blocks", S + ["agent", "rule"])
approvals = Counter("sh_agent_approvals_total", "Approvals", S + ["agent", "outcome"])
approval_wait = Histogram("sh_agent_approval_wait_seconds", "Approval wait", S + ["agent"], buckets=LONG)
approvals_pending = Gauge("sh_agent_approvals_pending", "Pending approvals", S + ["agent"])
llm_tokens = Counter("sh_llm_tokens_total", "Tokens", S + ["deployment", "kind", "agent"])
llm_requests = Counter("sh_llm_requests_total", "LLM requests", S + ["agent"])
llm_errors = Counter("sh_llm_errors_total", "LLM errors", S + ["code"])
llm_cost = Counter("sh_llm_cost_usd_total", "Estimated cost USD", S + ["agent"])
llm_latency = Histogram("sh_llm_latency_seconds", "Model latency", S + ["deployment"], buckets=LAT)
rag_latency = Histogram("sh_rag_retrieve_seconds", "RAG latency", S + ["index"], buckets=LAT)
rag_empty = Counter("sh_rag_empty_total", "RAG empty results", S + ["index"])
rag_queries = Counter("sh_rag_queries_total", "RAG queries", S + ["index"])

auth_failures = Counter("sh_auth_failures_total", "Auth failures", S + ["reason"])
access_denied = Counter("sh_access_denied_total", "403 responses", S + ["role"])
audit_events = Counter("sh_audit_events_total", "Audit events", S + ["role", "action"])
restricted_access = Counter("sh_restricted_access_total", "Restricted record access", S + ["role", "after_hours"])
logins = Counter("sh_logins_total", "Logins", S + ["outcome"])

dependency_failures = Counter("sh_dependency_failures_total", "Outbound failures", S + ["target"])
circuit_open = Gauge("sh_circuit_breaker_open", "Circuit breaker open", S + ["target"])
db_query = Histogram("sh_db_query_seconds", "DB query time", S + ["op"], buckets=LAT)
db_pool_in_use = Gauge("sh_db_pool_in_use", "Connections checked out", S)
db_pool_size = Gauge("sh_db_pool_size", "Pool capacity", S)


def L(**labels):
    """Labels with the service name added."""
    return {"service": SERVICE_NAME, **labels}


app_info.labels(**L(version=VERSION, revision=REVISION)).set(1)
