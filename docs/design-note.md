# Design Note

Smart Hospital Platform - Milestone 3 capstone. Fictional CityCare hospital, synthetic data only. This note covers the decisions required by section 9 Phase 18 and section 6.3.

## 1. Service boundaries

Each service owns one business capability and its data (section 4.1).

| Service | Owns | Key APIs (all under `/v1`) | Publishes | Consumes |
|---|---|---|---|---|
| identity | users, roles, sign-in audit | `POST /auth/login`, `GET /auth/me`, `GET /roles` | - | - |
| patient | patients, consents, contacts | `POST /patients`, `GET/PUT /patients/{id}` | PatientRegistered | - |
| doctor-staff | doctors, departments, schedules, slots | `GET /doctors`, `GET /doctors/{id}/slots`, `POST /slots` | - | AppointmentBooked/Rescheduled/Cancelled |
| appointment | appointments, waiting list | `POST /appointments`, `PUT /appointments/{id}`, `POST /appointments/{id}/checkin` | AppointmentBooked/Rescheduled/Cancelled, PatientCheckedIn | - |
| emr | encounters, vitals, notes, allergies, orders, prescriptions | `POST /encounters`, `POST /encounters/{id}/orders`, `POST /prescriptions` | LabOrdered, PrescriptionIssued, EncounterClosed | PatientCheckedIn, LabResultReady, MedicationDispensed, PatientAdmitted/Discharged |
| lab | orders, results, reference ranges | `GET /lab/orders`, `POST /lab/orders/{id}/results` | LabResultReady, CriticalLabValueDetected | LabOrdered |
| pharmacy | drugs, stock, dispenses | `GET /pharmacy/queue`, `POST /dispense`, `GET /stock` | MedicationDispensed, StockBelowReorderLevel | PrescriptionIssued |
| billing | charges, invoices, payments, claims | `GET /invoices/{id}`, `POST /invoices`, `POST /claims/precheck` | InvoiceGenerated, PaymentReceived | EncounterClosed, LabResultReady, MedicationDispensed, PatientAdmitted/Discharged |
| bed-ward | wards, beds, admissions | `POST /admissions`, `PUT /beds/{id}`, `POST /admissions/{id}/discharge` | PatientAdmitted, PatientDischarged | - |
| notification | templates, notifications, delivery status | `POST /notifications`, `GET /notifications/{id}`, `POST /alerts/webhook` | - | many (see events/README.md) |

Supporting services: `gateway` (only external API ingress), `orchestrator`, `agents` (with the MCP server), `web-ui`.

Boundary rules: no cross-service joins; a service needing another service's data calls its API (for an answer now) or keeps a minimal local projection built from events (for example billing keeps admission ids and ward from PatientAdmitted).

## 2. Database per service

- One Azure Database for PostgreSQL Flexible Server (`pg-smarthosp-mg7q`) hosts a **separate database per service**, each with its own login; a service's connection string (in Key Vault) only grants access to its own database. Locally, one postgres container with the same per-service databases.
- Migrations are scripted per service and run at startup or as a pipeline step.
- Double booking is prevented by a unique constraint on `(doctor_id, slot_start)` among active appointments; a race returns **409 Conflict** (`DB_CONFLICT`). Test T1 proves 1 x 201 and 19 x 409.
- Trade-off: one server keeps cost low for the training budget; isolation is at database and login level, not server level. Production would consider separate servers for clinical data.

## 3. Event design

- One topic `hospital-events`; one subscription per consumer service with a SQL filter on `event_type`; max delivery count 5; dead-lettering on expiry and on filter evaluation errors. One topic (instead of one per domain) keeps provisioning simple while filters still give each consumer only the events it needs.
- **Envelope** (section 4.3): `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `correlation_id`, `traceparent`, `patient_ref`, `data`. Schemas in `events/`.
- **Transactional outbox**: business change and outbox row in one transaction; a relay thread publishes pending rows and marks them sent. A crash between publish and mark-sent causes a duplicate publish, which consumers tolerate.
- **Idempotent consumers**: `processed_events(event_id PK)` written in the same transaction as the side effect. Notification is idempotent per `(event_id, template)` so a reminder is never sent twice (T3).
- **Retries and DLQ**: transient errors abandon the message for redelivery; schema-invalid messages are dead-lettered immediately (T5, drill 5). DLQ count drives an alert; the runbook covers inspect, fix, replay.
- **Trace continuity**: `traceparent` in the envelope; consumers start `event.consume` as a child span, so one Jaeger trace spans producer, queue and consumer.

### Saga: admission -> discharge -> invoice (choreography)

```mermaid
sequenceDiagram
  participant BW as bed-ward
  participant BI as billing
  participant EMR as emr
  participant AG as clinical_docs agent
  participant N as notification
  BW->>BW: admit, assign bed
  BW-->>BI: PatientAdmitted (open IPD account, bed-day charges)
  BW-->>EMR: PatientAdmitted
  Note over BI: LabResultReady / MedicationDispensed add charges
  AG->>EMR: discharge summary draft (doctor approves)
  BW-->>BI: PatientDischarged(status=discharged)
  BI->>BI: close account, generate invoice, store document
  BI-->>N: InvoiceGenerated (bill explanation)
```

**Compensation - cancelled admission**: if an admission is cancelled before occupancy, bed-ward releases the bed and publishes `PatientDischarged` with `status=admission_cancelled`; billing voids accumulated charges for that `admission_id` and does not generate an invoice; EMR marks the admission record cancelled. Each step is idempotent so the compensation can be replayed safely. Saga progress is visible on Grafana dashboard 4.

## 4. Agent safety decisions

Details in [agent-design.md](agent-design.md). Key decisions:

1. **Rules before the model** - red flags (chest pain, breathing difficulty, FAST stroke signs, severe bleeding, unconsciousness, seizure, anaphylaxis, suicidal ideation) are matched deterministically in `input_guard` before any LLM call; a match escalates to a nurse and returns fixed emergency guidance.
2. **No diagnosis** - output filter rejects diagnostic language and replaces it with a safe redirect; every output is labelled AI-generated.
3. **Human approval** - prescriptions-related warnings (L1), clinical summaries and result explanations (L2) and claim submission (L2) go to the approval queue in the orchestrator database; only booking at explicit patient confirmation and critical-value alerts are L3.
4. **Least privilege for tools** - per-agent tool allow-list; MCP tools call services with the **caller's token**, so services enforce the same RBAC and patient scope; agents never touch databases.
5. **Minimise and mask** - names, phones and insurance ids are masked before prompts; prompts and responses are not logged.
6. **Prompt-injection screening** - free text is treated as data; known injection patterns are blocked and counted (`sh.agent.guardrail_blocks{rule="injection"}`).

## 5. Security controls mapped to section 6.3

| Area | Control implemented |
|---|---|
| Authentication | Identity service issues short-lived (15 min) HS256/RS256 JWTs with role claim; bcrypt password hashes; validated at the gateway **and** in each service |
| Authorisation | `require_role` dependency + patient-scope check (patients only see own records); deny by default; 403 written as `access.denied` audit event and `sh.auth.failures` metric. RBAC matrix in [architecture.md](architecture.md#5-role-based-access-matrix-section-62) |
| Network | Only gateway, web-ui and grafana have external ingress; all services, agents, Prometheus, Jaeger, Loki internal. Private endpoints for PostgreSQL/Service Bus are a documented stretch |
| Secrets | Key Vault `kv-smarthosp-mg7q`; Container Apps secrets reference Key Vault via managed identity `id-smarthosp-mg7q`; no secrets in Git, images or logs; `.env.example` only |
| Encryption | TLS on ingress and to PostgreSQL/Service Bus; encryption at rest by default on PostgreSQL and Storage |
| Audit | Append-only `audit_log` table per service holding restricted data: who (user id), role, what (resource, action), when, why (purpose), from where (client ip hash), correlation id; audit log lines carry `audit=true` and are routed to a separate Loki stream with restricted Grafana access |
| Input safety | Pydantic validation, parameterised queries (SQLAlchemy), gateway request-size limit, per-role rate limiting |
| Supply chain | Pinned requirements, slim non-root images, Trivy scan in CI |
| AI-specific | Guardrails library, tool allow-lists, model access via Key Vault-held key (managed identity as improvement), token limits per request and per day |
| Telemetry privacy | `patient_ref = "p_" + HMAC-SHA256(PATIENT_REF_HMAC_KEY, patient_id)[:12]`; no names, phones, notes, lab values or prompts in logs, spans or metric labels; verified by test T9 |
| Privacy and retention | Synthetic data only; consent stored in patient service; retention below |

## 6. Regulatory awareness

Real hospital systems must comply with the laws that apply to them, for example India's **Digital Personal Data Protection Act, 2023 (DPDP Act)**, and **HIPAA** (US) or **GDPR** (EU) where relevant. This training platform **does not claim compliance** with any of them. The controls above support typical requirements as follows:

| Requirement theme | Supporting controls |
|---|---|
| Lawful processing and consent (DPDP, GDPR) | Consent recorded at registration; long-term agent memory only with consent |
| Purpose limitation and data minimisation | Events and telemetry carry ids and HMAC refs only; prompt masking |
| Access control and audit (HIPAA Security Rule) | RBAC + patient scope, audit of every restricted read/write, 403 audit |
| Security safeguards | TLS, encryption at rest, Key Vault, managed identity, internal ingress |
| Data principal rights (access, correction, erasure) | Patient can view/update own contact details; deletion procedure below |
| Breach detection | Suspicious-access alert, auth-failure dashboard, runbook escalation |

## 7. Monitoring decision: Prometheus + Grafana instead of Azure Monitor

The case study suggests Application Insights, Log Analytics, Workbooks and Azure Monitor alerts. We **deliberately chose an open-source stack**: OpenTelemetry SDK in every service, **Prometheus** (metrics, alert rules), **Alertmanager** (routing), **Grafana** (6 dashboards), **Jaeger** (traces), **Loki** (structured JSON logs) and **blackbox exporter** (availability probes). Alertmanager's webhook to the notification service (`POST /v1/alerts/webhook`) plays the role of the Azure Monitor **action group**.

| Aspect | Prometheus/Grafana/Jaeger/Loki (chosen) | Azure Monitor / App Insights |
|---|---|---|
| Portability | Same stack in docker compose and on Container Apps; no lock-in | Azure only; local dev needs separate tooling |
| Cost | Container compute only; no per-GB ingestion charge | Pay per GB ingested and retained |
| Query language | PromQL, LogQL | KQL |
| Dashboards | Grafana dashboards as JSON in `monitoring/` (version controlled) | Workbooks as ARM/JSON templates |
| Platform metrics (replicas, restarts) | Not native; we expose app-level uptime/`up` and use `az containerapp` revision info; restart detection via `process_start_time_seconds` | Native Container Apps metrics |
| Application map | Jaeger service dependency graph | Built-in application map |
| Operations burden | We run and persist the stack ourselves (storage volumes, upgrades) | Fully managed, SLA-backed |
| Service Bus DLQ metrics | Exported by the consumers (`sh.events.dead_lettered`) and a periodic DLQ count probe | Native Service Bus metrics |

Mitigations for the gaps: SLO and availability probes via blackbox exporter; restart and replica panels from Prometheus `up` and process metrics; Azure Managed Grafana or Azure Monitor remain an upgrade path (OpenTelemetry exporters can be switched by configuration).

## 8. What the monitoring revealed

To be completed after running the scenarios, load test and the five drills. Evidence screenshots are listed in [screenshots/README.md](screenshots/README.md).

| # | Observation | Signal / dashboard | Action taken |
|---|---|---|---|
| 1 | _e.g. booking p95 rose to ___ ms at ___ users; slow `db.query` on slot search_ | Dashboard 2, Jaeger trace | _e.g. added index on (department, slot_start)_ |
| 2 | _e.g. lab subscription backlog during drill 1 drained in ___ s after restart, 0 lost events_ | Dashboard 4 | _TBD_ |
| 3 | _e.g. wrong OpenAI deployment produced LLM_ERROR spike; concierge returned friendly fallback_ | Dashboard 5 | _TBD_ |
| 4 | _e.g. 20 forged tokens triggered suspicious-access alert in ___ s_ | Dashboard 6, Alertmanager | _TBD_ |
| 5 | _e.g. malformed event dead-lettered; alert fired in ___ s_ | Dashboard 4 | _TBD_ |

Post-incident review (one drill): timeline, root cause, what monitoring caught or missed, improvements - _TBD (see monitoring/ drill report)_.

## 9. Trade-offs and improvements

| Decision | Trade-off | Improvement |
|---|---|---|
| Custom FastAPI gateway instead of Azure API Management | Full control, runs locally, no APIM cost/provisioning time; but we own rate limiting and JWT code, no developer portal | Front the gateway with APIM (Consumption tier) in production for policies, subscription keys and analytics |
| One PostgreSQL server, database per service | Low cost; shared server is a noisy-neighbour risk | Separate servers or schemas with stricter isolation for clinical data |
| One topic with SQL filters | Simple provisioning; all events share topic throughput | Topics per domain if throughput or access separation needed |
| Single `agents` service hosting 7 agents | Fewer containers, faster demo; agents scale together | Split agents into separate container apps with own identities |
| Self-hosted observability stack | Portable and cheap; we run it | Azure Managed Prometheus/Grafana for HA |
| Shared JWT secret | Simple | Asymmetric keys with JWKS endpoint, or Microsoft Entra ID |
| One managed identity for all apps | Simple RBAC setup | One identity per service with least privilege (Sender vs Receiver) |
| Polling outbox relay | Simple; small publish delay | Logical decoding/CDC or Service Bus transactions |

## 10. Retention and deletion procedure

| Data | Store | Retention (this project) |
|---|---|---|
| Clinical records (synthetic) | emr, lab, pharmacy databases | Kept for the project; real systems follow medical-records law |
| Operational logs | Loki | 30 days |
| Metrics | Prometheus | 15 days |
| Traces | Jaeger | 7 days |
| Audit events | `audit_log` tables + audit Loki stream | 1 year (restricted access) |
| Agent short-term state | LangGraph checkpoints in orchestrator DB | 24 hours after conversation ends |
| Agent long-term memory | Preferences table (consented only) | Until consent withdrawn |
| Processed event ids / outbox rows | service databases | 14 days after `sent` |
| Invoice documents | Storage `stsmarthospmg7q` | Project duration |

**Deletion (erasure) procedure** for a patient request (simulated):

1. Receptionist or admin raises a deletion request; identity verified; request audited.
2. Check legal holds (in reality, medical-records retention may override erasure; documented, not automated here).
3. Patient service deletes or anonymises PII (name, phone, address, insurance id) and withdraws consent; publishes an internal erasure task (future event `PatientErased`).
4. Other services keep only ids; agent long-term memory for the patient is deleted; LangGraph checkpoints expire.
5. Telemetry contains only HMAC refs; rotating `PATIENT_REF_HMAC_KEY` makes old refs unlinkable.
6. Deletion completion recorded in the audit log.

**End of project**: delete the resource group (`az group delete -n <rg>`) to remove all data and stop cost.
