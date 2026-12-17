# Error Catalogue (error taxonomy, section 7.9)

Every error response body and every ERROR log line carries one `error_code` from this table:

```json
{"error": {"code": "DEP_TIMEOUT", "message": "Lab service did not respond in time", "correlation_id": "c-8841", "trace_id": "8f2c...e91"}}
```

Error messages never contain personal data (names, phone numbers, ids, lab values).

| Error code | Example cause | HTTP status | Retry? | Alert? | Where it shows (metric / log / trace) |
|---|---|---|---|---|---|
| `DEP_TIMEOUT` | Downstream service slow | 504 | Yes, exponential backoff, circuit breaker | If sustained -> `HighFailureRate`, `DependencyCircuitOpen` | `sh_dependency_failures_total{target}`, `sh_circuit_breaker_open`, 5xx in `http_requests_total`; Loki `\| json \| error_code="DEP_TIMEOUT"`; Jaeger span `http.client` with error |
| `DEP_UNAVAILABLE` | Downstream service down / circuit open | 503 | Yes, backoff, circuit breaker | If sustained -> `HighFailureRate`, `DependencyCircuitOpen`, `ServiceNoHealthyReplica` | same as above, `up{service}` = 0 |
| `DB_ERROR` | Connection failure, pool exhausted | 503 | Connection: yes (backoff) | If sustained -> `DatabasePressure`, `HighFailureRate` | `sh_db_pool_in_use / sh_db_pool_size`, `sh_db_query_seconds`; Jaeger `db.query` error |
| `DB_CONFLICT` | Concurrent booking of the same slot | 409 | No - return 409, client picks another slot | No | `http_requests_total{status="409"}`; Loki `error_code="DB_CONFLICT"` |
| `EVENT_PUBLISH_FAILED` | Service Bus unavailable | (async, request still 2xx - event kept in outbox) | Yes, outbox relay retries | Yes -> `OutboxBacklog` | `sh_outbox_pending`; Loki `error_code="EVENT_PUBLISH_FAILED"`; Jaeger `event.publish` error |
| `EVENT_DEAD_LETTER` | Poison / malformed message, max delivery count exceeded | (async) | Yes (delivery retries), then dead-letter; replay after fix | Yes -> `DeadLetterMessages`, `DeadLetterSpikeByConsumer` | `sh_events_dead_lettered_total`, `sh_servicebus_dead_letter_messages`; Jaeger `event.consume` with `delivery_count` |
| `AUTH_INVALID` | Missing, bad, forged or expired token | 401 | No | On spike -> `AuthFailureSpike` (security) | `sh_auth_failures_total{reason}`, `sh_logins_total{outcome}`; Loki `{audit="true"}` |
| `AUTH_FORBIDDEN` | Role lacks permission (RBAC) | 403 | No | On spike -> `SuspiciousAccess` | `sh_access_denied_total{role}`, `http_requests_total{status="403"}`; audit log `access.denied` |
| `VALIDATION_ERROR` | Invalid input / schema violation | 422 (400) | No | No | `http_requests_total{status="422"}`; Loki `error_code="VALIDATION_ERROR"` |
| `NOT_FOUND` | Unknown patient_ref / appointment / order | 404 | No | No | `http_requests_total{status="404"}` |
| `LLM_RATE_LIMIT` | Azure OpenAI 429 | 503 to caller (friendly fallback in chat) | Yes, backoff with `retry-after` | If sustained -> `LLMThrottling` | `sh_llm_errors_total{code="429"}`; Jaeger `llm.call` error |
| `LLM_TIMEOUT` | Azure OpenAI slow response | 504 (friendly fallback) | Yes, backoff (max 2) | If sustained -> `AgentFailures` | `sh_llm_errors_total{code="timeout"}`, `sh_llm_latency_seconds` |
| `GUARDRAIL_BLOCKED` | Safety rule stopped an output or action (e.g. diagnosis, dosage change without approval, PII in output) | 200 with safe refusal (or 422 for actions) | No | On spike -> `GuardrailSpike` | `sh_agent_guardrail_blocks_total{agent,rule}`, `sh_agent_runs_total{status="blocked"}`; Jaeger `guardrail.check` |
| `APPROVAL_EXPIRED` | Human did not approve in time | 408 / 409 on the pending action | Escalate (re-request approval from another clinician) | If sustained (pending approvals grow) | `sh_agent_approvals_total{outcome="expired"}`, `sh_agent_approvals_pending`, `sh_agent_approval_wait_seconds` |
| `CONFIG_ERROR` | Missing configuration or secret, wrong deployment name | 500 | No | Yes (critical) -> `AgentFailures`, `ContainerInstability` | Loki `level="CRITICAL"`, `error_code="CONFIG_ERROR"`; `sh_llm_errors_total{code="error"}` |

## Cost controls

- **Per-request token limit**: `MAX_TOKENS_PER_REQUEST` env var on `agents` (max_tokens on each call).
- **Daily token budget per agent**: `DAILY_TOKEN_BUDGET=200000`; agents refuse non-critical work above it; alerts `TokenBudget80Percent`, `TokenBudgetExceeded`, `CostBudgetExceeded` (USD 5/day).
- **Azure budget**: Cost Management budget on the resource group with 80% and 100% notifications (monthly).
- Cost is tracked on Grafana dashboard **05 - Agents and LLM**; review Loki ingestion volume weekly (Grafana -> Explore -> Loki -> volume).
