# Product Backlog

Backlog derived from section 2 of the case study. Status values: `To do`, `In progress`, `Done`, `Partial` (with note). Update the status column before submission.

## Epics

| Epic | Scope | Stories |
|---|---|---|
| E1 Identity and access | Sign-in, roles, gateway | IAM-1 |
| E2 Patient and scheduling | Patient, doctor-staff, appointment | PAT-1, PAT-2, DOC-1, APP-1, APP-2, APP-3 |
| E3 Clinical | EMR, lab, pharmacy | EMR-1, EMR-2, LAB-1, PHA-1 |
| E4 Billing, beds, notifications | Billing, bed-ward, notification | BIL-1, BIL-2, BED-1, NOT-1 |
| E5 AI agents | Orchestrator, 7 agents, MCP, RAG, guardrails | AG-1 to AG-7 |
| E6 Platform | Events, containers, Azure, CI/CD | PLT-1 to PLT-4 |
| E7 Observability | Telemetry, dashboards, alerts, drills | OBS-1 to OBS-4 |

## User stories - services (section 2.1)

| ID | User story | Acceptance criteria | Service | Status |
|---|---|---|---|---|
| PAT-1 | As a receptionist, I register a patient with demographics and consent | Unique patient id; duplicate check on name, date of birth and phone; consent recorded; PatientRegistered published | patient | To do |
| PAT-2 | As a patient, I view and update my contact details | Only the patient and authorised staff can read or change; every change audited | patient | To do |
| DOC-1 | As an administrator, I manage doctors, departments and weekly availability | Slots can be created, blocked and queried by department and date | doctor-staff | To do |
| APP-1 | As a patient, I book an appointment with a doctor or department | Only free slots bookable; no double booking under concurrent requests (T1); confirmation sent | appointment | To do |
| APP-2 | As a patient or receptionist, I reschedule or cancel | Slot released; waiting-list patient offered the slot; events published | appointment | To do |
| APP-3 | As a receptionist, I check a patient in | Check-in time stored; PatientCheckedIn opens an encounter | appointment, emr | To do |
| EMR-1 | As a doctor, I record an encounter with complaints, vitals, diagnosis and plan | Notes saved with author and time; amendments keep history; allergies shown prominently | emr | To do |
| EMR-2 | As a doctor, I order lab tests and issue prescriptions | LabOrdered and PrescriptionIssued published; orders visible to lab and pharmacy | emr | To do |
| LAB-1 | As a lab technician, I enter results with reference ranges | Out-of-range values flagged; critical values raise CriticalLabValueDetected within one minute | lab | To do |
| PHA-1 | As a pharmacist, I verify and dispense prescriptions | Stock reduced on dispense; low-stock alert at reorder level; dispense recorded | pharmacy | To do |
| BIL-1 | As a billing officer, I generate an itemised invoice from consultation, tests, medicines and stay | Charges collected from events; totals reconcile; document stored | billing | To do |
| BIL-2 | As a billing officer, I pre-check an insurance claim | Missing documents and coding issues listed before submission | billing | To do |
| BED-1 | As a nurse, I admit, transfer and discharge patients and track bed status | One patient per bed; occupancy updated; PatientAdmitted and PatientDischarged published | bed-ward | To do |
| NOT-1 | As a patient, I receive reminders and updates by SMS or email (mock) | Reminders 24h and 2h before; failures retried; delivery status stored | notification | To do |
| IAM-1 | As any user, I sign in and receive only the permissions of my role | Token-based access; forbidden calls return 403 and are audited | identity, gateway | To do |

## User stories - agents (section 2.2)

| ID | User story | Acceptance criteria | Agent | Status |
|---|---|---|---|---|
| AG-1 | As a patient, I book or reschedule by chatting in plain language | Agent confirms details, books through appointment tools, reports the confirmed slot; no booking without patient confirmation | concierge | To do |
| AG-2 | As a nurse, I get a triage suggestion from symptom intake | Suggested urgency and department with reasons; red flags trigger immediate human escalation and emergency advice; no diagnosis | triage | To do |
| AG-3 | As a doctor, I get a draft encounter and discharge summary | Draft uses only recorded data; doctor edits and approves before save | clinical_docs | To do |
| AG-4 | As a doctor, I am alerted to abnormal and critical lab results | Critical alert within one minute; patient explanation released only after doctor approval | lab_results | To do |
| AG-5 | As a pharmacist, I see interaction, allergy and dose warnings | Warnings cite the KB source; pharmacist approves or overrides with a reason | pharmacy_safety | To do |
| AG-6 | As a billing officer, I get claim pre-checks and plain-language bill explanations | Findings list missing items; explanation matches invoice data exactly | billing_insurance | To do |
| AG-7 | As an administrator, I get a daily operations brief and surge warnings | Brief covers occupancy, waits, no-show risk and stock; every figure traces to a metric or query | operations | To do |

## Platform and observability stories

| ID | Story | Acceptance criteria | Status |
|---|---|---|---|
| PLT-1 | Events via Service Bus with outbox, idempotency and DLQ | Topic + 7 filtered subscriptions; malformed event dead-lettered; no duplicate effects | To do |
| PLT-2 | Containerise and run locally | `docker compose up` starts all services; scenarios pass locally | To do |
| PLT-3 | Deploy to Azure from scripts | `infra/azure/provision.sh` and `deploy.sh` recreate the platform in a new resource group | To do |
| PLT-4 | CI/CD pipeline | ci.yml (lint, tests, compose build, Trivy) and deploy.yml (OIDC, acr build, new revision, smoke test, rollback) green | To do |
| OBS-1 | Instrumentation | Traces in Jaeger, metrics in Prometheus, JSON logs in Loki with correlation id; no PII | To do |
| OBS-2 | Six Grafana dashboards | All six show live data after scenarios | To do |
| OBS-3 | Alerts, SLOs, runbook | Alert rules of section 7.7 in Prometheus; Alertmanager webhook to notification; runbook per alert | To do |
| OBS-4 | Incident drill | Five drills run with detection, diagnosis and recovery times; one post-incident review | To do |

## Definition of Done

A story is Done when:

1. Code merged to `main` through a pull request with review.
2. Unit tests written and passing in CI; contract tests updated for changed APIs or events.
3. `/health` and `/ready` endpoints work; versioned `/v1` API with OpenAPI docs.
4. JWT validation and role/patient-scope checks enforced in the service; 403 audited.
5. Telemetry: traces, `sh.*` metrics where relevant, JSON logs with `correlation_id`; no personal data in telemetry.
6. Events go through the outbox; consumers are idempotent.
7. Container builds (non-root, pinned dependencies) and passes the Trivy scan.
8. Service README updated (run instructions, config keys).
9. Deployed to Azure Container Apps and smoke-tested through the gateway.
10. For agent stories: golden and safety test cases added and passing at target.

## Ownership table

| Area | Owner | Backup |
|---|---|---|
| identity, gateway | TBD | TBD |
| patient, doctor-staff, appointment | TBD | TBD |
| emr, lab, pharmacy | TBD | TBD |
| billing, bed-ward, notification | TBD | TBD |
| orchestrator, agents, MCP, RAG, guardrails | TBD | TBD |
| Azure infrastructure, CI/CD | TBD | TBD |
| Observability (Prometheus, Grafana, Jaeger, Loki, alerts, runbook) | TBD | TBD |
| web-ui | TBD | TBD |
| Documentation, test report, screenshots | TBD | TBD |
