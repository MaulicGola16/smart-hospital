# Smart Hospital Platform - Operations Runbook

Every Prometheus alert carries `runbook_url: monitoring/runbook.md#<anchor>` pointing to a section below.
Monitoring stack: **Prometheus** (metrics + alert rules) -> **Alertmanager** (routing, receiver `action-group` = webhook to Notification Service) -> **Grafana** (6 dashboards, Loki logs, Jaeger traces). Azure Monitor is not used.

| Tool | Local URL | ACA |
|---|---|---|
| Grafana | http://localhost:3000 | `https://grafana.<env-domain>` (external ingress) |
| Prometheus | http://localhost:9090 (Alerts tab: /alerts) | internal, `http://prometheus` |
| Alertmanager | http://localhost:9093 | internal, `http://alertmanager` |
| Jaeger | http://localhost:16686 | `https://jaeger.<env-domain>` |
| Loki | via Grafana Explore | via Grafana Explore |

Variables used below: `RG` = resource group, e.g. `export RG=rg-smart-hospital`.

## Severity and escalation

| Severity | Meaning | Response |
|---|---|---|
| sev1 | Patient-facing outage or patient-safety risk | Acknowledge within 5 min, page service owner + clinical lead |
| sev2 | Degraded service, data flow at risk | Acknowledge within 15 min |
| sev3 | Performance / cost / early warning | Next business hours |

General triage: **metrics show something is wrong (Grafana) -> traces show where (Jaeger) -> logs explain why (Loki, filter by `trace_id` / `correlation_id`)**.

---

<a id="service-down"></a>
## Service down (`ServiceDown`, `ServiceNoHealthyReplica`, `GatewayErrorBudgetFastBurn`) - sev1

**Meaning.** The synthetic availability test (`probe_success`) fails from both locations (`blackbox-a`, `blackbox-b`), or Prometheus cannot scrape any replica of a service (`up == 0`).

**Confirm.**
- Dashboard **01 - Platform and Service Health**: "Synthetic availability test per location", "Healthy targets (up)", "Restarts", "Deployment revision" (was there a recent revision?).
- PromQL: `up{service="lab"}`, `probe_success{job=~"blackbox-.*"}`.
- Container state: `docker compose ps` / `az containerapp revision list -n <app> -g $RG -o table` and `az containerapp logs show -n <app> -g $RG --tail 100`.
- Loki: `{service="<app>"} | json | level=~"ERROR|CRITICAL"`.

**Mitigate.**
- Local: `docker compose start <svc>` or `docker compose up -d <svc>`; `docker compose logs --tail 100 <svc>`.
- ACA restart: `az containerapp revision restart -n <app> -g $RG --revision <revision-name>`.
- ACA scale back up: `az containerapp update -n <app> -g $RG --min-replicas 1 --max-replicas 3`.
- Roll back to the previous revision (bad deployment):
  `az containerapp ingress traffic set -n <app> -g $RG --revision-weight <previous-revision>=100`
  or `az containerapp update -n <app> -g $RG --image <acr>.azurecr.io/<app>:<previous-tag>`.

**Escalate to.** Service owner; platform owner if several services are down (environment / network / Key Vault issue).

---

<a id="high-failure-rate"></a>
## High failure rate (`HighFailureRate`, `DependencyCircuitOpen`) - sev2

**Meaning.** More than 5% of requests to a service return 5xx for 5 minutes, or a circuit breaker to a dependency is open.

**Confirm.**
- Dashboard **01** "Failure rate (5xx %)" and **02** "Error codes by operation", "Dependency failures", "Circuit breaker state".
- Which route? `topk(5, sum by (route, status) (rate(http_requests_total{service="<svc>",status=~"5.."}[5m])))`.
- Loki: `{service="<svc>", level="ERROR"} | json | line_format "{{.error_code}} {{.operation}} {{.trace_id}}"` -> look up the `error_code` in `error_catalogue.md`.
- Jaeger: search service `<svc>`, tag `error=true`; find the failing span (`db.query`, `http.client` to a downstream service).
- Recent deployment? Dashboard 01 "Deployment revision" (`sh_app_info`).

**Mitigate.** Roll back to the previous revision (see Service down); restart; scale up (`az containerapp update -n <app> -g $RG --min-replicas 2`); if a downstream is down, fix that service first (the circuit breaker protects the caller).

**Escalate to.** Service owner.

---

<a id="booking-latency"></a>
## Booking latency (`BookingLatencyHigh`) - sev3

**Meaning.** p95 of `POST /v1/appointments` above 800 ms for 10 minutes (SLO: 95% of bookings < 800 ms).

**Confirm.**
- Dashboard **02**: "p95 latency by route", "DB query duration p95 by op", "Connection pool usage".
- Jaeger: service `appointment`, operation `POST /v1/appointments`, min duration 800ms -> which span is slow (`db.query`, call to `doctor-staff`, `event.publish`)?
- Loki: `{service="appointment"} | json | duration_ms > 800`.

**Mitigate.** Remove the cause (slow query, chaos flag `POST /v1/admin/chaos {"db_delay_ms":0}`), scale the appointment app, check PostgreSQL Flexible Server CPU/connections in the portal, add an index.

**Escalate to.** Appointment service owner; DBA / platform owner for database capacity.

---

<a id="database-pressure"></a>
## Database pressure (`DatabasePressure`, `DatabaseSlowQueries`, `HighCPU`) - sev3

**Meaning.** Connection pool use above 80%, database query p95 above 500 ms, or service CPU above 85% for 10 minutes.

**Confirm.** Dashboard **02** "Connection pool usage", "DB query duration p95 by op"; Jaeger slow `db.query` spans; `az postgres flexible-server show -g $RG -n <server> -o table`.

**Mitigate.**
- Remove injected delay: `curl -X POST http://localhost:8080/v1/admin/chaos -H "Content-Type: application/json" -d '{"db_delay_ms":0}'` (through the gateway or directly on the appointment service).
- Kill long-running queries: `SELECT pid, now()-query_start, query FROM pg_stat_activity WHERE state <> 'idle' ORDER BY 2 DESC;` then `SELECT pg_terminate_backend(<pid>);`.
- Scale the server tier: `az postgres flexible-server update -g $RG -n <server> --sku-name Standard_B2s`.
- Scale out the API to spread CPU: `az containerapp update -n <app> -g $RG --min-replicas 2`.

**Escalate to.** Platform owner / DBA.

---

<a id="container-instability"></a>
## Container instability (`ContainerInstability`) - sev2

**Meaning.** More than 3 restarts in 15 minutes (`changes(process_start_time_seconds[15m]) > 3`).

**Confirm.** Dashboard **01** "Restarts in last 15m", "Memory (RSS)"; `docker compose ps` / `az containerapp logs show -n <app> -g $RG --type system`; look for OOM, failing liveness probe, missing secret (`CONFIG_ERROR`) in Loki `{service="<app>", level="CRITICAL"}`.

**Mitigate.** Roll back the revision; fix the missing env var / Key Vault secret reference; increase memory: `az containerapp update -n <app> -g $RG --cpu 0.5 --memory 1Gi`.

**Escalate to.** Service owner; platform owner for image pull / environment errors.

---

<a id="dead-letter-messages"></a>
## Dead-letter messages (`DeadLetterMessages`, `DeadLetterSpikeByConsumer`) - sev2

**Meaning.** A subscription has dead-lettered messages for more than 15 minutes, or more than 5 new in 10 minutes. Events (orders, results, invoices) are not being processed.

**Confirm.**
- Dashboard **04** "Dead-letter messages per subscription", "Dead-lettered by consumer and event type".
- Is it one bad message or a broken consumer? Loki: `{service="<consumer>"} | json | error_code="EVENT_DEAD_LETTER"` and look at `event` / `error_code`.
- Peek the DLQ: Azure portal -> Service Bus -> topic -> subscription -> **Service Bus Explorer** -> Dead-letter -> Peek (check `DeadLetterReason`, `DeadLetterErrorDescription`).

**Mitigate.**
- Fix the consumer's validation or the data, deploy, then replay valid messages:
  `curl -X POST http://localhost:<port>/v1/admin/dlq/replay` on the **consuming** service (ACA: `curl -X POST https://<consumer-fqdn>/v1/admin/dlq/replay` or via `az containerapp exec`).
- Poison messages that are genuinely invalid: leave in DLQ, record in the incident report, purge after review.

**Escalate to.** Consuming service owner.

---

<a id="event-backlog"></a>
## Event backlog (`EventBacklog`, `OutboxBacklog`) - sev2

**Meaning.** The oldest message on a critical subscription (`lab`, `pharmacy` - prescriptions) is older than 2 minutes, or a service's outbox has more than 100 unpublished events.

**Confirm.** Dashboard **04** "Active messages per subscription", "Oldest message age", "Publish vs consume rate", "Outbox backlog". Is the consumer up (`up{service="lab"}`)? Is the consumer slow (Dashboard 02 DB p95)? For outbox: Service Bus reachable? Loki `|= "EVENT_PUBLISH_FAILED"`.

**Mitigate.** Start / scale consumers (`docker compose start lab`; `az containerapp update -n lab -g $RG --min-replicas 1 --max-replicas 3`); fix a slow query; temporarily pause producers if needed. Confirm the backlog drains to 0 and that `sh_events_consumed_total` caught up with `sh_events_published_total` (no lost events).

**Escalate to.** Platform owner.

---

<a id="critical-lab-alert-late"></a>
## Critical lab alert late (`CriticalLabAlertLate`) - sev1 (patient safety)

**Meaning.** A `CriticalLabValueDetected` alert was not acknowledged by a doctor within 60 seconds.

**Confirm.** Dashboard **03** "Critical lab alerts by status", "Critical alerts NOT acknowledged > 60s". Trace the event from Lab Service to notification and agent: Loki `{service=~"lab|notification|agents"} |= "CriticalLabValueDetected" | json` -> take `trace_id` -> Jaeger. Check the `notification` and `doctor` subscriptions on dashboard 04.

**Mitigate.** Re-send manually (`POST http://notification:8000/v1/notifications/resend` or portal action); **call the doctor / ward by phone**; fix the failing hop (notification down? DLQ?).

**Escalate to.** Clinical lead **and** service owner immediately.

---

<a id="llm-throttling"></a>
## LLM throttling (`LLMThrottling`) - sev3

**Meaning.** More than 10% of Azure OpenAI calls returned 429 for 10 minutes.

**Confirm.** Dashboard **05** "LLM 429 rate and errors", "Tokens per agent", "LLM latency p95 by deployment"; `sum by (code) (rate(sh_llm_errors_total[5m]))`; check quota: `az cognitiveservices account deployment list -g $RG -n <openai-account> -o table`.

**Mitigate.** Reduce agent parallelism; increase deployment capacity (TPM) in Azure AI Foundry; fall back to the rule-based booking flow; check for a runaway loop in one agent (tokens per agent).

**Escalate to.** Platform owner / AI lead.

---

<a id="agent-failures"></a>
## Agent failures (`AgentFailures`) - sev2

**Meaning.** More than 20% of runs of an agent fail with a system error (e.g. wrong deployment name -> `CONFIG_ERROR`, LLM timeout).

**Confirm.** Dashboard **05** "Runs by agent and status"; Loki `{service="agents", level="ERROR"} | json | line_format "{{.error_code}} {{.event}}"`; Jaeger `llm.call` spans with error. Check config: `az containerapp show -n agents -g $RG --query "properties.template.containers[0].env"`.

**Mitigate.** Correct the setting and deploy a new revision: `az containerapp update -n agents -g $RG --set-env-vars CHAT_DEPLOYMENT=<correct-name>` (local: fix `.env`, `docker compose up -d agents`). Users see a friendly fallback message meanwhile.

**Escalate to.** AI lead.

---

<a id="guardrail-spike"></a>
## Guardrail spike (`GuardrailSpike`) - sev3

**Meaning.** Guardrail blocks in the last hour are more than 3x the daily hourly baseline.

**Confirm.** Dashboard **05** "Guardrail blocks by rule"; Loki `{service=~"orchestrator|agents"} |= "GUARDRAIL_BLOCKED" | json` -> which rule, which role? Is it abuse (prompt injection attempts) or a regression (prompt change causing unsafe outputs)?

**Mitigate.** If abuse: block the user/token (see Suspicious access). If regression: roll back the agent revision / prompt version.

**Escalate to.** AI lead; security contact if abuse.

---

<a id="suspicious-access"></a>
## Suspicious access (`SuspiciousAccess`, `AuthFailureSpike`, `AfterHoursRestrictedAccess`) - sev2

**Meaning.** More than 10 forbidden (403) accesses in 5 minutes from one role/source, a spike of invalid/expired tokens, or restricted records accessed outside working hours.

**Confirm.** Dashboard **06**: "403 by role and service", "Auth failures by reason", "Restricted record access by role", audit log panel `{audit="true"}`. Who (role, `user_role`), which records (`patient_ref`), when, from where (gateway logs). Verify no data was returned: `sum by (status) (increase(http_requests_total{status=~"2.."}[15m]))` for the targeted routes should not rise with the attack.

**Mitigate.** Disable the account or revoke the token (`POST /v1/admin/users/<id>/disable` on identity); block the source IP on the gateway / ACA ingress IP restrictions: `az containerapp ingress access-restriction set -n gateway -g $RG --rule-name block-attacker --ip-address <ip>/32 --action Deny`; review the audit log; inform the security contact.

**Escalate to.** Security contact.

---

<a id="token-cost-budget"></a>
## Token or cost budget (`TokenBudget80Percent`, `TokenBudgetExceeded`, `CostBudgetExceeded`) - sev3

**Meaning.** Daily LLM tokens above 80% / 100% of the budget (200 000 tokens/day) or estimated cost above USD 5/day. Monthly budget 80%/100% alerts are configured as an Azure Cost Management budget on the resource group.

**Confirm.** Dashboard **05** "Tokens per agent", "Cost per agent today", "Cost per day". Which agent? Runaway retries?

**Mitigate.** Lower the per-request token limit (`MAX_TOKENS_PER_REQUEST`), switch the agent to a cheaper deployment, enable caching of RAG answers, temporarily disable non-critical agents.

**Escalate to.** Tech lead / budget owner.

---

# Incident drill (section 7.11)

Five fault-injection scenarios. For each: note the time of injection (T0), when the alert fired (detect), when the cause was identified (diagnose), when service recovered (recover). Take screenshots of the **alert** (Prometheus /alerts or Alertmanager), the **dashboard**, the **trace** (Jaeger) and the **logs** (Grafana Explore -> Loki). Save under `docs/evidence/screenshots/` using the names in `incident-drill-report.md`.

**Preparation.**
1. Generate background traffic: `python scripts/load_traffic.py` (or repeated `curl` booking calls) so that rates and latencies are non-zero.
2. Optional: shorten `for:` windows in `prometheus/rules/alerts.yml` for the drill, then `curl -X POST http://localhost:9090/-/reload`.
3. Open dashboards 01-06, Prometheus `/alerts`, Alertmanager and Jaeger in separate tabs.

### Drill 1 - Stop the Lab Service
| | Local docker compose | Azure Container Apps |
|---|---|---|
| Inject | `docker compose stop lab` | `az containerapp update -n lab -g $RG --min-replicas 0 --max-replicas 0` |
| Generate load | Place lab orders: `POST /v1/lab/orders` via gateway (or `python scripts/load_traffic.py --lab`) | same against gateway FQDN |
| Expected signal | `ServiceNoHealthyReplica{service="lab"}` (sev1); `EventBacklog{subscription="lab"}`; lab turnaround rises (dashboard 03); EMR -> lab calls fail (`DependencyCircuitOpen`, dashboard 02); later `DeadLetterMessages` | same |
| Recover | `docker compose start lab` | `az containerapp update -n lab -g $RG --min-replicas 1 --max-replicas 3` |
| Verify | Backlog drains to 0 on dashboard 04; `sh_events_consumed_total{service="lab"}` catches up with published; no DLQ growth | same |

### Drill 2 - Make the Appointment database slow
| | Local | ACA |
|---|---|---|
| Inject | `curl -X POST http://localhost:8000/v1/admin/chaos -H "Content-Type: application/json" -d '{"db_delay_ms":1500}'` (appointment service; inside the network: `http://appointment:8000/v1/admin/chaos`) | `az containerapp exec -n appointment -g $RG --command "curl -s -X POST http://localhost/v1/admin/chaos -H 'Content-Type: application/json' -d '{\"db_delay_ms\":1500}'"` - or run a long query: `psql ... -c "SELECT pg_sleep(600)"` / lock the slots table |
| Generate load | 20-50 bookings `POST /v1/appointments` | same |
| Expected signal | `BookingLatencyHigh` (sev3), `DatabaseSlowQueries` / `DatabasePressure`; Jaeger shows slow `db.query` spans under `POST /v1/appointments` | same |
| Recover | same call with `{"db_delay_ms":0}` | same |
| Verify | Compare dashboard 02 before / after (screenshot both) | same |

### Drill 3 - Wrong Azure OpenAI deployment name for the Concierge Agent
| | Local | ACA |
|---|---|---|
| Inject | set `CHAT_DEPLOYMENT=wrong-name` for `agents` in `.env` / compose, then `docker compose up -d agents` | `az containerapp update -n agents -g $RG --set-env-vars CHAT_DEPLOYMENT=wrong-name` |
| Generate load | Chat with the Concierge via UI or `POST /v1/chat` (10 messages) | same |
| Expected signal | `AgentFailures` (sev2); `sh_llm_errors_total{code="error"}` rises; `sh_agent_runs_total{status="failed"}`; chat returns a friendly fallback; Loki `{service="agents", level="ERROR"}` shows `CONFIG_ERROR` / DeploymentNotFound | same |
| Recover | restore the correct name, `docker compose up -d agents` | `az containerapp update -n agents -g $RG --set-env-vars CHAT_DEPLOYMENT=<correct-name>` (new revision) |

### Drill 4 - 20 requests with an expired or forged token
| | Local | ACA |
|---|---|---|
| Inject | `python tests/security/forged_tokens.py --base-url http://localhost:8080 --count 20` | `python tests/security/forged_tokens.py --base-url https://<gateway-fqdn> --count 20` |
| Expected signal | `AuthFailureSpike` (reason invalid_token / expired_token), `SuspiciousAccess` if a valid low-privilege token calls restricted routes (403); dashboard 06 panels; audit entries in `{audit="true"}` | same |
| Recover | Block the source (IP restriction / disable the account); confirm **no data was returned** (all responses 401/403, no 2xx on restricted routes in the same window) | `az containerapp ingress access-restriction set ...` |

### Drill 5 - Publish a malformed event to a topic
| | Local | ACA |
|---|---|---|
| Inject | `python scripts/publish_malformed.py` (publishes an event with a missing/invalid schema to the topic; uses `SERVICEBUS_CONNECTION_STRING` from `.env`) | same script with the Azure Service Bus connection string |
| Expected signal | Consumer logs `VALIDATION_ERROR` then `EVENT_DEAD_LETTER`; message moves to the subscription DLQ; `DeadLetterMessages` / `DeadLetterSpikeByConsumer` fires (send 6 to exceed "more than 5 in 10 minutes", or wait 15 min); dashboard 04 DLQ panel | same |
| Recover | Fix the consumer's validation (if a valid message was rejected), deploy, then replay valid messages: `curl -X POST http://localhost:<consumer-port>/v1/admin/dlq/replay` | same against the consumer container app |

Record all results in `monitoring/incident-drill-report.md`.
