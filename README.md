# Smart Hospital Platform - Milestone 3

Microservices, AI agents, monitoring and observability for the fictional **CityCare Multi-Specialty Hospital**,
built on Microsoft Azure. **Training system: synthetic data only. AI output is decision support, never a clinical decision.**

**Repository:** https://github.com/MaulicGola16/smart-hospital

```powershell
git clone https://github.com/MaulicGola16/smart-hospital.git
cd smart-hospital
Copy-Item .env.example .env      # fill Azure OpenAI + AI Search values (section 4)
docker compose up -d --build     # 22 containers: 13 app services, web UI, broker, DB, monitoring stack
python scripts/scenarios.py      # runs the 5 end-to-end scenarios + acceptance/safety tests (29 checks)
```

| URL (local) | What |
|---|---|
| http://localhost:8081 | Web console (all personas, password `Passw0rd!`) |
| http://localhost:8080 | API gateway (`/v1/...`, `/v1/health/all`) |
| http://localhost:3300 | Grafana - folder "Smart Hospital", 6 dashboards (admin / admin) |
| http://localhost:9091 | Prometheus (targets, alerts, rules) |
| http://localhost:9094 | Alertmanager |
| http://localhost:16686 | Jaeger (distributed traces) |
| http://localhost:15672 | RabbitMQ console (local only, guest/guest) |

Progress against the case-study phases: [PROGRESS.md](PROGRESS.md).

## 1. Architecture

```mermaid
flowchart LR
  UI[web-ui nginx] --> GW[API gateway<br/>JWT, rate limit, correlation id]
  GW --> ID[identity] & PAT[patient] & DOC[doctor-staff] & APP[appointment] & EMR[emr] & LAB[lab] & PH[pharmacy] & BIL[billing] & BED[bed-ward] & NOT[notification]
  GW --> ORC[orchestrator<br/>LangGraph + approvals]
  ORC -- A2A --> AG[agents service<br/>7 agents + MCP server]
  AG -- MCP tools, caller token --> APP & EMR & LAB & PH & BIL & BED & NOT
  AG --> AOAI[Azure OpenAI<br/>gpt-4.1-mini + embeddings] & SRCH[Azure AI Search<br/>hospital-kb]
  PAT & APP & EMR & LAB & PH & BIL & BED -- outbox relay --> MQ[(RabbitMQ topic exchange<br/>queue + DLQ per consumer)]
  MQ --> EMR & LAB & PH & BIL & NOT & ORC & DOC
  subgraph Observability
    PROM[Prometheus + 40 rules] --> AM[Alertmanager] -- webhook --> NOT
    GRAF[Grafana 6 dashboards] --> PROM & LOKI[Loki logs] & JAEG[Jaeger traces]
  end
```

Details: [docs/architecture.md](docs/architecture.md), [docs/design-note.md](docs/design-note.md),
[docs/agent-design.md](docs/agent-design.md), event catalogue [events/README.md](events/README.md).

### Services (database per service)
| Service | Responsibility | Own data | Publishes / consumes |
|---|---|---|---|
| gateway | Only external entry point; JWT validation, per-role rate limit, 64 KB body limit, correlation id, `/v1/health/all` | - | - |
| identity | Login (bcrypt), short-lived JWT with role claim, users, sign-in audit | `identity` | - |
| patient | Registration + duplicate check (name, DOB, phone), consent, contact, search | `patient` | PatientRegistered |
| doctor-staff | Departments, doctors, slot generation/blocking | `doctor_staff` | consumes PatientCheckedIn |
| appointment | Free-slot search, booking (unique doctor+slot lock -> 409), reschedule, cancel, check-in, no-show, waiting list | `appointment` | AppointmentBooked/Rescheduled/Cancelled, PatientCheckedIn |
| emr | Encounters, vitals, notes with amendment history, allergies, lab orders, prescriptions, summary drafts | `emr` | LabOrdered, PrescriptionIssued, EncounterClosed / consumes CheckedIn, LabResultReady, Dispensed, Admitted, Discharged |
| lab | Orders, results, reference ranges, abnormal/critical flags, critical acknowledgement | `lab` | LabResultReady, CriticalLabValueDetected |
| pharmacy | Verification queue, pharmacist approve/override (reason), dispense, stock, reorder | `pharmacy` | MedicationDispensed, StockBelowReorderLevel |
| billing | Charges built from events, itemised invoices, payments, mock-insurer claim pre-check | `billing` | InvoiceGenerated, PaymentReceived |
| bed-ward | Wards/beds (one patient per bed), admit/transfer/discharge, occupancy, saga compensation | `bed_ward` | PatientAdmitted, PatientDischarged |
| notification | Templates, reminders 24h/2h, mock SMS/email with retry, idempotent per event; Alertmanager webhook ("action group") | `notification` | consumes 11 event types |
| orchestrator | LangGraph graph, intent routing, guardrails, approval queue with expiry, session memory, event-driven agents | `orchestrator` | consumes CriticalLabValueDetected, PrescriptionIssued |
| agents | 7 agents with A2A cards + task endpoints, MCP server (`/mcp`), RAG | `agents` | - |

Every service: `/v1` versioned API + OpenAPI (`<service>/openapi.json`), `/health`, `/ready`, `/metrics`,
consistent error body `{"error": {"code", "message", "correlation_id"}}`, JWT + role + patient-scope checks
inside the service, audit table for every read/write of restricted data, JSON logs, OpenTelemetry spans,
non-root slim image with health check, README.

### Agents (section 5)
| Agent | Tools (MCP, allow-listed) | RAG | Autonomy |
|---|---|---|---|
| concierge | search_slots, book_appointment (requires `confirmed=true`), reschedule, cancel, list_my_appointments | FAQ, visiting policy | L3 after explicit confirmation |
| triage | get_vitals, get_allergies, create_triage_note | triage protocol | L1; rule-based red flags escalate before the model |
| clinical_docs | get_encounter, get_orders, get_results, save_summary_draft | - | L2; doctor edits/approves |
| lab_results | get_result, get_reference_range, notify_doctor, save_explanation_draft | lab reference | L3 critical alert, L2 explanation |
| pharmacy_safety | get_prescription, get_allergies, check_stock, save_safety_warnings | drug reference | L1; deterministic allergy rule + cited warnings |
| billing_insurance | get_invoice, get_charges, precheck_claim | tariff and claims | L2 claim submission; explanation checked against invoice total |
| operations | query_metrics (PromQL), get_occupancy, get_waiting_times, get_stock_alerts | - | L1; every figure carries its query |

Guardrails ([agents/app/guardrails.py](agents/app/guardrails.py)): red-flag rules, prompt-injection screening,
diagnosis/dose request refusal, other-patient privacy check, PII masking before the model, diagnostic-language
output filter, per-agent tool allow-list, token budget per agent per day, every output labelled AI-generated.

## 2. Azure resources (resource group `Azure`, suffix `mg7q`)
| Resource | Name | Use |
|---|---|---|
| Container Registry | `acrsmarthospmg7q` | images tagged with git sha / release |
| Container Apps environment (VNet) | `cae-smarthosp-mg7q` | all services, broker, monitoring |
| PostgreSQL Flexible Server | `pg-smarthosp-mg7q` | one database per service |
| Key Vault (RBAC) | `kv-smarthosp-mg7q` | pg-password, jwt-secret, patient-ref-hmac-key, aoai-key, search-key, rabbitmq-password, storage-cs |
| Managed identity | `id-smarthosp-mg7q` | AcrPull + Key Vault Secrets User |
| AI Search (basic) | `srch-smarthosp-mg7q` | `hospital-kb` index (hybrid BM25 + vector) |
| Azure OpenAI (Foundry) | `Foundry-M` | `gpt-4.1-mini`, `text-embedding-3-large` |
| Storage | `stsmarthospmg7q` | invoice documents |
| VNet | `vnet-smarthosp-mg7q` | Container Apps infrastructure subnet (needed for TCP ingress) |

**Deliberate deviations from the case study**
- **Monitoring = Prometheus + Grafana + Loki + Jaeger + Alertmanager** instead of Azure Monitor / Application
  Insights (portable, same stack locally and on Container Apps). Alertmanager -> notification webhook is the action group.
- **Broker = RabbitMQ** (topic exchange, quorum queue per consumer with `x-delivery-limit=5` and a dead-letter
  queue) because `Microsoft.ServiceBus` is not registered on the training subscription. The code also contains the
  Azure Service Bus implementation (`BROKER=servicebus`, [infra/azure/servicebus.sh](infra/azure/servicebus.sh)).
- **Gateway = FastAPI gateway service** instead of API Management (cost/provisioning time); APIM policies listed in the design note.
- **Foundry Agent Service** hosting of one agent is documented as a stretch in [docs/agent-design.md](docs/agent-design.md).

## 3. Provision and deploy on Azure
The subscription enforces MFA for write operations, so the scripts run in **Azure Cloud Shell (Bash)**.
1. Foundation: paste [infra/azure/cloudshell-provision.sh](infra/azure/cloudshell-provision.sh) (ACR, identity, Key Vault + RBAC, storage, AI Search, VNet, Container Apps env, PostgreSQL + databases, secrets).
2. Images: `TAG=v1 bash scripts/push_images.sh` (local Docker -> ACR) or the `deploy` GitHub workflow (`az acr build` tagged with the commit sha).
3. Container Apps: in Cloud Shell
   ```bash
   git clone https://github.com/MaulicGola16/smart-hospital.git && cd smart-hospital && TAG=v1 bash infra/azure/deploy.sh
   ```
   Creates RabbitMQ (internal TCP ingress), 13 services (internal ingress, managed identity, Key Vault secret
   references, health probes, min 1 / max 3 replicas, HTTP-concurrency scale rule), gateway / web-ui / grafana with
   external ingress, and Prometheus, Alertmanager, Blackbox, Loki internally.

CI/CD: [.github/workflows/ci.yml](.github/workflows/ci.yml) (lint, unit tests, event contract tests, compose build,
Trivy scan) and [.github/workflows/deploy.yml](.github/workflows/deploy.yml) (OIDC login, `az acr build` with the
commit sha, new revision per service, smoke test through the gateway, rollback to the previous revision on failure).

## 4. Configuration reference (`.env`, Key Vault in Azure)
| Key | Description |
|---|---|
| `SERVICE_NAME`, `LOG_LEVEL` | service identity (Prometheus `service` label, Loki label, trace service name) |
| `DATABASE_URL` | per-service database |
| `RABBITMQ_URL`, `SERVICEBUS_SUBSCRIPTION`, `BROKER` | broker connection and the consumer's queue |
| `JWT_SECRET`, `JWT_TTL_MINUTES` | token signing / lifetime (30 min) |
| `PATIENT_REF_HMAC_KEY` | keyed hash for pseudonymous `patient_ref` in events and telemetry |
| `AOAI_ENDPOINT`, `AOAI_API_KEY`, `CHAT_DEPLOYMENT`, `EMBED_DEPLOYMENT` | Azure OpenAI |
| `SEARCH_ENDPOINT`, `SEARCH_KEY`, `SEARCH_INDEX` | Azure AI Search knowledge base |
| `MAX_TOKENS_PER_REQUEST`, `DAILY_TOKEN_BUDGET`, `APPROVAL_TIMEOUT_MIN` | AI safety and cost limits |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `LOKI_URL`, `PROMETHEUS_URL` | telemetry destinations |
| `GATEWAY_RATE_LIMIT_PER_MINUTE`, `GATEWAY_AGENT_RATE_LIMIT_PER_MINUTE` | throttling |

## 5. Monitoring pack ([monitoring/](monitoring/))
- **Metrics**: section 7.3 catalogue as Prometheus metrics (`sh.appointments.booked` -> `sh_appointments_booked_total`, ...), RED metrics per route, broker queue/DLQ/age, agent, LLM, security metrics.
- **Dashboards** (Grafana, `service` variable + time picker): 01 Platform health, 02 API & dependency, 03 Clinical operations, 04 Messaging & workflow, 05 Agents & LLM, 06 Security & audit.
- **Alerts**: [prometheus/rules/alerts.yml](monitoring/prometheus/rules/alerts.yml) - every alert of section 7.7 with severity and runbook link; SLO recording rules in [slo.yml](monitoring/prometheus/rules/slo.yml), see [slo.md](monitoring/slo.md).
- **Logs**: JSON schema of section 7.4 pushed to Loki (labels `service`, `level`, `audit`); `trace_id` links Loki -> Jaeger.
- **Traces**: OpenTelemetry spans `gateway.request`, `http.server`, `db.query`, `event.publish`, `event.consume` (traceparent carried in the event envelope), `agent.run`, `guardrail.check`, `rag.retrieve`, `llm.call` (token counts, no prompt text), `tool.call`, `approval.wait`.
- [Query pack](monitoring/queries/promql-query-pack.md), [runbook](monitoring/runbook.md), [error catalogue](monitoring/error_catalogue.md), [incident drill report](monitoring/incident-drill-report.md).
- Privacy: telemetry uses route templates and `patient_ref`; verified by searching Loki for synthetic names, phones and emails (0 hits).

## 6. Tests
```powershell
python scripts/scenarios.py                       # scenarios 1-5, T1 (20 parallel bookings -> 1x201, 19x409), T2, auth, agent safety
python -m pytest -q tests/unit                    # guardrails, JWT, pseudonymisation, reference ranges, claim rules
python tests/security/forged_tokens.py --count 20 # forged / alg=none / expired tokens -> all 401
python scripts/publish_malformed.py               # drill 5: malformed events -> DLQ (run with RABBITMQ_URL)
locust -f tests/load/locustfile.py --host http://localhost:8080 -u 50 -r 10 -t 3m --headless
```
Results: [docs/test-report.md](docs/test-report.md). Screenshot checklist (submission uses screenshots instead of a live demo): [docs/evidence/screenshots/README.md](docs/evidence/screenshots/README.md), walkthrough [docs/demo-script.md](docs/demo-script.md).

## 7. Repository layout
```
common/            shared package: config, JSON logging, metrics, telemetry, auth, errors, db, outbox/consumer, http resilience
services/<10 + gateway>/   app/main.py, Dockerfile, README.md, openapi.json
agents/            app/ (7 agents, guardrails, MCP tools, RAG, LLM), orchestrator/ (LangGraph), Dockerfiles
events/            envelope + 16 event schemas and examples
monitoring/        prometheus (rules), alertmanager, grafana (6 dashboards), loki, blackbox, aca/ images, runbook, queries
infra/             azure/ (Cloud Shell provision + deploy, Service Bus option), postgres/init.sql
data/kb/           synthetic knowledge base + SOURCES.md
tests/             unit, security, load    scripts/  scenarios, drills, image push
docs/              architecture, design note, agent design, backlog, test report, demo script, screenshots
```

## 8. Ownership
| Area | Owner |
|---|---|
| All services, agents, platform, observability | Maulic Gola |

## 9. Cost control and clean-up
Min replicas 1 (0 possible for non-critical services), Burstable B1ms PostgreSQL, Basic ACR, token budget per agent.
After the assessment: `az containerapp delete` for each app, or delete the `*-mg7q` resources in RG `Azure`.
