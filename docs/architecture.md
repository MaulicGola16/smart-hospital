# Architecture

Smart Hospital Platform for the fictional CityCare Multi-Specialty Hospital. Synthetic data only.

## 1. Overview

- **Clients** (patients, staff) use the `web-ui` single-page app or any API client. All API traffic enters through the custom FastAPI **gateway** - the only service with external ingress besides `web-ui` and `grafana`.
- **Ten Python 3.11 FastAPI microservices**, each with its own PostgreSQL database: identity, patient, doctor-staff, appointment, emr, lab, pharmacy, billing, bed-ward, notification.
- **Events** flow through one Azure Service Bus topic `hospital-events` with one filtered subscription per consumer.
- **Agent layer**: `orchestrator` (LangGraph) calls the `agents` service over A2A; agents use service capabilities only through the MCP server, retrieve guidance from Azure AI Search and reason with Azure OpenAI.
- **Observability**: OpenTelemetry traces to Jaeger, metrics to Prometheus, JSON logs to Loki, dashboards in Grafana, alerts via Alertmanager.

## 2. Architecture diagram

```mermaid
flowchart LR
  subgraph Clients
    P[Patient browser]
    S[Staff browser / API client]
  end

  subgraph ACA["Azure Container Apps environment cae-smarthosp-mg7q"]
    UI["web-ui (external)"]
    GW["gateway (external)<br/>JWT, per-role rate limit,<br/>size limit, correlation id"]

    subgraph SVC["Business services (internal ingress)"]
      ID[identity]
      PAT[patient]
      DOC[doctor-staff]
      APP[appointment]
      EMR[emr]
      LAB[lab]
      PHA[pharmacy]
      BIL[billing]
      BED[bed-ward]
      NOT[notification]
    end

    subgraph AI["Agent layer (internal ingress)"]
      ORC["orchestrator<br/>LangGraph + approval queue"]
      AG["agents<br/>7 agents, A2A endpoints"]
      MCP["MCP server /mcp<br/>(FastMCP, curated tools)"]
    end

    subgraph OBS["Observability"]
      PROM[Prometheus]
      AM[Alertmanager]
      GRAF["Grafana (external)<br/>6 dashboards"]
      JAE[Jaeger]
      LOKI[Loki]
      BB[blackbox exporter]
    end
  end

  SB[("Service Bus sb-smarthosp-mg7q<br/>topic hospital-events<br/>7 subscriptions + DLQ")]
  PG[("PostgreSQL Flexible Server<br/>pg-smarthosp-mg7q<br/>1 database per service")]
  SRCH[("AI Search srch-smarthosp-mg7q<br/>index hospital-kb")]
  AOAI["Azure OpenAI<br/>gpt-4.1-mini<br/>text-embedding-3-small"]
  KV[("Key Vault kv-smarthosp-mg7q")]
  ST[("Storage stsmarthospmg7q<br/>invoice documents")]
  ACR[("ACR acrsmarthospmg7q")]

  P --> UI
  S --> UI
  UI --> GW
  S --> GW
  GW --> ID & PAT & DOC & APP & EMR & LAB & PHA & BIL & BED & NOT
  GW --> ORC
  ORC -- A2A --> AG
  AG -- MCP --> MCP
  MCP -- REST with caller token --> APP & PAT & DOC & EMR & LAB & PHA & BIL & BED
  AG --> SRCH
  AG --> AOAI
  SVC -- outbox relay --> SB
  SB -- filtered subscriptions --> SVC
  SB -- agents subscription --> AG
  SVC --> PG
  ORC --> PG
  BIL --> ST
  SVC -. secrets via managed identity .-> KV
  ACR -. images .-> ACA
  SVC & AI -. OTLP traces .-> JAE
  PROM -. scrape /metrics .-> SVC & AI
  BB -. probe /health .-> GW
  SVC & AI -. JSON logs .-> LOKI
  PROM --> AM
  AM -- webhook --> NOT
  GRAF --> PROM & LOKI & JAE
```

## 3. Azure resources

| Resource | Name | Purpose |
|---|---|---|
| Container Registry | `acrsmarthospmg7q` | Images built with `az acr build`, tagged with the git sha |
| Container Apps environment | `cae-smarthosp-mg7q` | Hosts all services, agents and the observability stack |
| PostgreSQL Flexible Server | `pg-smarthosp-mg7q` | One database per service (identity, patient, doctor_staff, appointment, emr, lab, pharmacy, billing, bed_ward, notification, orchestrator) |
| Service Bus namespace | `sb-smarthosp-mg7q` | Topic `hospital-events`, 7 subscriptions, DLQ |
| Azure AI Search | `srch-smarthosp-mg7q` | Index `hospital-kb` (RAG) |
| Azure OpenAI | (project resource) | Deployments `gpt-4.1-mini` (chat) and `text-embedding-3-small` |
| Key Vault | `kv-smarthosp-mg7q` | DB URLs, JWT signing key, HMAC key, OpenAI and Search keys |
| Storage account | `stsmarthospmg7q` | Invoice documents (private container `invoices`) |
| Managed identity | `id-smarthosp-mg7q` | AcrPull, Key Vault Secrets User, Azure Service Bus Data Owner |

Provisioning: `infra/azure/provision.sh`; deployment: `infra/azure/deploy.sh` and `.github/workflows/deploy.yml`.

## 4. Communication patterns (section 3.4)

| Pattern | When to use | Example in this platform |
|---|---|---|
| Synchronous REST through the gateway | The user waits for the answer | `GET /v1/appointments/slots?department=dermatology&date=...`; `POST /v1/appointments` |
| Service-to-service REST (internal) | A service needs an immediate answer from another | Appointment calls doctor-staff to validate a doctor's slot; billing reads tariff codes |
| Asynchronous event (publish/subscribe) | Something happened and others may react | LabResultReady updates EMR, notifies the doctor and adds a billing charge |
| Outbox pattern | Publish an event reliably after a database change | Appointment row and AppointmentBooked outbox row saved in one transaction; relay publishes |
| Saga (choreography) | A business process spans services without distributed transactions | PatientAdmitted -> charges accumulate -> PatientDischarged -> InvoiceGenerated (compensation: `admission_cancelled`) |
| MCP tool call | An agent reads or changes data through a governed interface | Concierge agent calls `search_slots` and `book_appointment(confirmed=true)` |
| A2A task | One agent delegates to another | Orchestrator sends a CriticalLabValueDetected task to the lab_results agent |

## 5. Role-based access matrix (section 6.2)

R = read, W = write, O = own records only, A = approve, - = no access. Enforced in each service (`require_role` + patient-scope check), not only at the gateway.

| Role | Patient | Appointments | EMR | Lab | Pharmacy | Billing | Beds | Telemetry |
|---|---|---|---|---|---|---|---|---|
| Patient | R/W (O) | R/W (O) | R summary (O) | R released (O) | - | R (O) | - | - |
| Receptionist | R/W | R/W | - | - | - | - | R | - |
| Doctor | R | R | R/W/A | R, order | R, prescribe | - | R | - |
| Nurse | R | R | R/W (vitals) | R | R | - | R/W | - |
| Lab technician | R minimal | - | - | R/W | - | - | - | - |
| Pharmacist | R minimal | - | R prescriptions | - | R/W/A | - | - | - |
| Billing officer | R minimal | R | - | - | - | R/W/A | - | - |
| Administrator | R | R | - | - | R | R | R/W | R aggregates |
| SRE | - | - | - | - | - | - | - | R (no patient content) |

Seed users (synthetic): `patient1`, `patient2`, `reception1`, `doctor1`, `nurse1`, `labtech1`, `pharm1`, `billing1`, `admin1`, `sre1`.

## 6. Data classification (section 6.1)

| Class | Examples | Where stored | Handling |
|---|---|---|---|
| Restricted (PHI) | Diagnoses, notes, lab results, prescriptions, allergies | emr, lab, pharmacy databases | Role and patient-scope checks, TLS and encryption at rest, audit on every read/write, never in logs, metrics or events (events carry ids/refs) |
| Confidential (PII) | Name, phone, address, date of birth, insurance id | patient database (identity holds usernames) | Need-to-know access, masked in UI (insurance id last 4), pseudonymised as HMAC `patient_ref` in events and telemetry, masked before any model call |
| Internal | Appointment counts, stock levels, system metrics | Prometheus, service databases | Authenticated staff access; Grafana behind login |
| Public | Department list, visiting hours, FAQs | `data/kb`, AI Search | Open to patients and agents |

## 7. Request path example (Scenario 1)

```mermaid
sequenceDiagram
  participant U as Patient (web-ui)
  participant G as gateway
  participant O as orchestrator
  participant A as agents (concierge)
  participant M as MCP server
  participant AP as appointment
  participant SB as Service Bus
  participant N as notification
  U->>G: POST /v1/chat (JWT)
  G->>O: forward + x-correlation-id + traceparent
  O->>O: input_guard (red flags, injection, role)
  O->>A: A2A task (concierge)
  A->>M: search_slots(dermatology, tomorrow)
  M->>AP: GET /v1/slots (caller token)
  A-->>U: proposes two slots
  U->>G: "Book the 10:30"
  G->>O: confirm
  O->>A: A2A task
  A->>M: book_appointment(slot, confirmed=true)
  M->>AP: POST /v1/appointments
  AP->>AP: insert appointment + outbox (1 tx)
  AP-->>SB: AppointmentBooked (relay)
  SB-->>N: notification subscription
  N->>N: schedule 24h and 2h reminders
```
