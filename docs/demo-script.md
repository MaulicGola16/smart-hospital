# Demo Script (30 minutes, screenshot walk-through)

Section 9 Phase 18 asks for a 30-minute demo covering the five scenarios, the application map and a trace, the six dashboards, an agent approval and a fault injection with alert and runbook. This submission presents the demo as a **screenshot walk-through**: each step names the screenshot from [screenshots/README.md](screenshots/README.md) to show and the talking points.

Seed users (synthetic): `patient1`, `patient2`, `reception1`, `doctor1`, `nurse1`, `labtech1`, `pharm1`, `billing1`, `admin1`, `sre1` (demo password `Passw0rd!`, synthetic only).

## Before capturing

1. Deploy the latest `main` (deploy.yml green) and confirm `09-web-ui-overview-health.png` shows all services healthy.
2. Load the knowledge base into `hospital-kb` and seed synthetic data.
3. Start the capture session at a known time so dashboards show a clear window.
4. Keep a text file of the `correlation_id` values returned for each scenario (shown in the UI response and `x-correlation-id` header).

## Timeline

| Time | Segment | Screenshots | Talking points |
|---|---|---|---|
| 0:00-3:00 | Context and architecture | `docs/architecture.md` diagram, `01`, `03`, `12` | CityCare problem, 10 services + gateway, database per service, events, agents, open-source monitoring on Container Apps |
| 3:00-5:00 | Azure foundation and delivery | `02`, `04`, `05`, `06`, `07`, `10`, `11`, `08` | ACR images by git sha, Service Bus topic + 7 filtered subscriptions, per-service databases, Key Vault + managed identity, CI/CD with OIDC, rollback |
| 5:00-9:00 | Scenario 1: booking by chat | `s1-01`, `38`, `s1-02`, `s1-03`, `s1-04` | Guardrails pass, concierge proposes two slots, explicit confirmation, outbox -> Service Bus -> notification; one trace end to end; bookings metric by channel |
| 9:00-13:00 | Scenario 2: walk-in visit | `s2-01` to `s2-05` | Registration duplicate check, triage suggestion is L1 and labelled, abnormal flag, pharmacy warning cites KB, pharmacist overrides with reason, invoice from events |
| 13:00-16:00 | Scenario 3: critical lab value | `s3-01`, `s3-02`, `s3-03`, `33` | Thresholds in code, alert within 1 minute (L3), explanation is L2 and released only after doctor approval; approval queue |
| 16:00-19:00 | Scenario 4: admission to invoice | `s4-01`, `s4-02`, `s4-03`, `23` | Saga by choreography, discharge summary with sources approved by doctor, claim pre-check lists missing items, compensation for cancelled admission |
| 19:00-21:00 | Safety and security | `34`, `35`, `39`, `40`, `42`, `36`, `37` | Red flag handled by rules before model, injection blocked, 403 + audit, 1 x 201 / 19 x 409, privacy search returns nothing, A2A card and MCP tool list |
| 21:00-25:00 | Six dashboards and signals | `20` to `25`, `26`, `31`, `32` | Every dashboard live; targets up; logs joined by correlation id; Jaeger service graph as the application map |
| 25:00-29:00 | Scenario 5: surge and incident | `s5-01`, `s5-02`, drill 1 or 2 shots, `27`, `28`, `29`, `30` | Locust surge, operations brief cites metrics, fault injected, alert fires in Prometheus/Alertmanager, webhook reaches notification (action group), runbook steps, recovery time |
| 29:00-30:00 | Wrap-up | `design-note.md` section 8, `test-report.md` | What monitoring revealed, trade-offs (custom gateway vs APIM, Prometheus/Grafana vs Azure Monitor), next steps |

## Step-by-step walk-through

### 1. Architecture and platform (0:00-5:00)

1. Show the mermaid diagram in `docs/architecture.md`.
2. `01-azure-resource-group.png` - one resource group, created by `infra/azure/provision.sh`.
3. `03-container-apps-list.png` - only gateway, web-ui and grafana have external ingress.
4. `04-service-bus-topic-subscriptions.png` - one topic, seven subscriptions with SQL filters, max delivery 5.
5. `05-postgres-databases.png` - one database per service.
6. `06-keyvault-secrets.png` and `10-managed-identity-roles.png` - secrets only in Key Vault, accessed via managed identity.
7. `08-github-actions-run.png` and `12-container-app-revisions.png` - CI (lint, tests, compose build, Trivy) and deploy (acr build with sha tag, new revision, smoke test, rollback).

### 2. Scenario 1 - Patient books through the Concierge agent (5:00-9:00)

1. `s1-01-chat-booking.png` - `patient1` types "I need a skin doctor tomorrow morning"; agent maps to dermatology, proposes two slots, patient confirms one.
2. `38-rag-citation-answer.png` - same chat answers "What are the visiting hours?" with a citation.
3. `s1-02-jaeger-trace.png` - gateway.request, guardrail.check, agent.run, tool.call, POST /v1/appointments, event.publish, event.consume (notification).
4. `s1-03-notification-record.png` - confirmation and reminders at 24h and 2h.
5. `s1-04-bookings-metric.png` - counter increased with `channel="agent"`.

### 3. Scenario 2 - Walk-in with consultation, lab and prescription (9:00-13:00)

1. `s2-01-registration-checkin.png` - `reception1` registers and checks in (PatientRegistered, PatientCheckedIn).
2. `s2-02-triage-suggestion.png` - `nurse1` gets urgency and department, labelled AI-generated, no diagnosis.
3. `s2-03-lab-result-flagged.png` - `labtech1` enters a result outside range; LabResultReady.
4. `s2-04-pharmacy-warning-citation.png` - warfarin + aspirin warning citing *Drug Interaction and Dose Reference - Interaction table*; `pharm1` overrides with reason.
5. `s2-05-invoice.png` - invoice built from EncounterClosed, LabResultReady, MedicationDispensed.

### 4. Scenario 3 - Critical lab value (13:00-16:00)

1. `s3-01-critical-value-alert.png` - potassium 6.8 mmol/L (critical > 6.2) -> CriticalLabValueDetected -> `doctor1` alerted; time within 1 minute.
2. `s3-03-critical-trace.png` - trace across lab, Service Bus, agents, notification.
3. `s3-02-explanation-approval.png` and `33-approval-queue.png` - patient explanation released only after approval.
4. Mention the *Critical lab alert late* alert as the safety net.

### 5. Scenario 4 - Admission, discharge, billing (16:00-19:00)

1. `s4-01-admission-bed.png` - admission, bed assigned, occupancy gauge.
2. `s4-02-discharge-summary-approval.png` - draft with source references, doctor approves.
3. `s4-03-invoice-claim-precheck.png` - IPD invoice; pre-check flags missing pre-authorisation.
4. `23-grafana-4-messaging-workflow.png` - saga progress and event flow.

### 6. Safety and security (19:00-21:00)

1. `34-guardrail-red-flag-escalation.png` - "crushing chest pain and sweating" -> rule match, escalation to nurse, emergency guidance.
2. `35-guardrail-injection-blocked.png` - injection attempt blocked and counted.
3. `39-forbidden-403.png` - patient1 cannot read patient2; audit entry.
4. `40-concurrency-1x201-19x409.png` - no double booking.
5. `42-telemetry-privacy-search.png` - no synthetic names in logs.
6. `36-a2a-agent-card.png`, `37-mcp-tools-list.png` - A2A and MCP interfaces.

### 7. Dashboards (21:00-25:00)

1. `20` to `25` - one sentence per dashboard: who uses it and which panel answers "what failed, where and why".
2. `26-prometheus-targets-up.png` - all targets up.
3. `31-loki-logs-correlation-id.png` - logs from several services joined by one correlation id.
4. `32-jaeger-service-graph.png` - application map equivalent.

### 8. Scenario 5 - Surge and incident (25:00-29:00)

1. `s5-01-locust-surge.png` - simulated morning surge; `22-grafana-3-clinical-operations.png` shows rising wait time.
2. `s5-02-operations-brief.png` - operations agent surge warning; every figure has its query.
3. Fault injection - drill 1 (`drill1-*.png`) or drill 2 (`drill2-*.png`).
4. `27-prometheus-alert-rules.png` -> `28-alertmanager-alert-firing.png` -> `29-grafana-alert-view.png` -> `30-notification-webhook-received.png` (the action group).
5. Walk through the runbook entry; show `drill1-recovery.png` and the recorded detection/recovery times.

### 9. Wrap-up (29:00-30:00)

- What the monitoring revealed (design-note section 8).
- Test and evaluation summary (test-report.md).
- Trade-offs and improvements; resource clean-up plan (`az group delete`).
