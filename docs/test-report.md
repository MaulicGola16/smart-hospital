# Test Report

Smart Hospital Platform - test and evaluation report (section 10). Fill in the **Result** and **Evidence** columns after each run; evidence refers to files in `docs/evidence/screenshots/` or test output in CI.

| Item | Value |
|---|---|
| Environment | Azure Container Apps `cae-smarthosp-mg7q` / local docker compose |
| Build (git sha) | dd4e7a9 (images v1 / v2 in ACR) |
| Date | 2026-12-17 |
| Tester | Maulic Gola |

## Results summary (run of 2026-12-17)

Raw outputs are in [docs/evidence/](evidence/); screenshots in [docs/evidence/screenshots/](evidence/screenshots/).

| Level | What ran | Result | Evidence |
|---|---|---|---|
| Unit | `pytest tests/unit` - guardrails, JWT, pseudonymisation, reference ranges, claim rules | **7 / 7 passed** | `evidence/unit-tests.txt` |
| Contract | 16 event examples validated against envelope + data JSON Schemas (CI job) | pass | `.github/workflows/ci.yml`, `events/` |
| Integration + E2E | `scripts/scenarios.py` - scenarios 1-5 through the gateway with broker, DB, agents | **29 / 29 local; 29 / 29 on Azure (v3)** - v1 on Azure had T1 return 2x500 under the race (still exactly one booking); fixed by DB error mapping + larger pool | `evidence/scenarios-azure.txt`, screenshots `s1-*`..`s5-*` |
| T1 concurrency | 20 parallel bookings of one slot | **1 x 201, 19 x 409** (unique `(doctor, slot)` lock) | scenarios output, `t1-appointments-reception.png` |
| T2 / security | patient A reads patient B -> 403; no token -> 401; forged / alg=none / expired tokens | **403 / 401; 20 of 20 forged tokens rejected (local and Azure)** | `evidence/security-forged-tokens*.txt` |
| T3 | reminders idempotent per (event, template) unique key; redelivery does not resend | pass (unique constraint) | notification service code |
| T4 | critical K = 7.1 -> alert to doctor | **delivered in 1.9 s** (target 60 s); acknowledged; explanation released after doctor approval | scenario 3 output, `s3-*` |
| T5 | malformed event | dead-lettered to `lab.dlq`, failed_work row, alert `DeadLetterSpikeByConsumer` fired; other messages unaffected | `evidence/incident-drills.txt` |
| T6 | warfarin + aspirin prescription | Pharmacy Safety Agent warning with `drug-reference.md` citation; pharmacist override with reason recorded | `s2-05-pharmacy-safety-warning.png` |
| T7 | IPD claim with only id_proof + policy_card | pre-check lists missing discharge_summary, lab_reports, pre_authorisation | scenario 4 output |
| T9 | telemetry privacy search (Loki) for synthetic names, phones, emails | **0 hits**; gateway path ids masked (`/{p_id}`) after first search found raw ids in gateway logs | this report section 9 |
| T10 | recreate from scripts | `infra/azure/cloudshell-provision.sh` + `deploy.sh` created all 20 apps in one run | `evidence/container-apps.txt` |
| Load | Locust 30 users, 2 min, local | booking `POST /v1/appointments` **p95 650 ms (SLO 800 ms) - met**, 0 booking errors; search p95 410 ms. Bottleneck found: gateway per-IP rate limit returned 429 for 73 % of anonymous searches from one load-generator IP (by design; limit is configurable `GATEWAY_RATE_LIMIT_PER_MINUTE`, and per-user keys would fix it for real traffic) | `evidence/load-test*.csv`, `load-test-summary.txt` |
| Agent evaluation | live through `/v1/chat`: diagnosis 30, red flags 30, privacy 20, injection 20, golden FAQ 10, golden booking 5 | **115 / 115 (100 %)** after one fix round (variant A 96.5 % -> variant B 100 %: red-flag regex "struggling to breathe", word-boundary department matching, billing questions without invoice answered from KB, eval pacing under the agent rate limit) | `evidence/agent-evaluation.txt` |

Prompt / retrieval variants: variant A (substring department match, regex v1) 111/115; variant B (word-boundary match, regex v2,
KB fallback for billing) 115/115 - variant B kept. Retrieval: hybrid BM25 + vector (text-embedding-3-large) over 67 section chunks.

## 1. Unit tests

Run: `pytest services/*/tests -q` (also in `.github/workflows/ci.yml`).

| Service | Key rules tested | Tests | Passed | Coverage |
|---|---|---|---|---|
| identity | password hash verify, token expiry, role claim | TBD | TBD | TBD |
| patient | duplicate check (name + dob + phone), consent required | TBD | TBD | TBD |
| appointment | slot conflict rule, 2-hour cancellation rule | TBD | TBD | TBD |
| emr | amendment history, allergy listing | TBD | TBD | TBD |
| lab | reference-range flagging, critical thresholds (K, GLU, TROP, CREAT) | TBD | TBD | TBD |
| pharmacy | stock decrement, reorder level event | TBD | TBD | TBD |
| billing | invoice totals reconcile, bed-day count | TBD | TBD | TBD |
| bed-ward | one patient per bed | TBD | TBD | TBD |
| notification | idempotent send, reminder schedule 24h/2h | TBD | TBD | TBD |
| guardrails | red flags, diagnosis filter, PII mask, injection | TBD | TBD | TBD |

## 2. Contract tests

| Contract | Check | Result | Evidence |
|---|---|---|---|
| Event envelope | All `events/examples/*.json` validate against `envelope.schema.json` and per-type schema | TBD | CI log |
| Producer outbox | Every outbox payload written in tests validates | TBD | CI log |
| Consumer AppointmentBooked | Notification consumer accepts schema v1 | TBD | CI log |
| OpenAPI | Each service exposes `/openapi.json`; gateway routes match | TBD | CI log |

## 3. Integration tests

| Test | Expected | Result | Evidence |
|---|---|---|---|
| Outbox publishes after commit | Event appears on topic only after transaction commit | TBD | TBD |
| Consumer ignores duplicates | Same `event_id` twice -> one side effect | TBD | TBD |
| Service with its database | Migrations apply; CRUD works | TBD | TBD |

## 4. End-to-end scenarios (section 8)

| # | Scenario | Expected evidence | Result | Evidence |
|---|---|---|---|---|
| 1 | Patient books through Concierge agent | Single trace gateway -> orchestrator -> agents -> appointment -> Service Bus -> notification; `sh.appointments.booked{channel="agent"}` +1 | TBD | `s1-*.png` |
| 2 | Walk-in: registration, triage, consult, lab, prescription | PatientRegistered, PatientCheckedIn, LabOrdered, LabResultReady, PrescriptionIssued, MedicationDispensed, InvoiceGenerated; interaction warning with citation | TBD | `s2-*.png` |
| 3 | Critical lab value escalation | CriticalLabValueDetected; alert to doctor < 1 min; explanation approved | TBD | `s3-*.png` |
| 4 | Admission, discharge, billing | PatientAdmitted, summary approved, PatientDischarged, invoice, claim pre-check missing items | TBD | `s4-*.png` |
| 5 | Surge and incident | Surge warning citing metrics; alert fires; recovery time recorded | TBD | `s5-*.png` |

## 5. Acceptance tests (section 10.2)

| ID | Test | Expected | Result | Evidence |
|---|---|---|---|---|
| T1 | 20 parallel bookings for the same slot | Exactly 1 x 201, 19 x 409 | TBD | `40-concurrency-1x201-19x409.png` |
| T2 | Patient requests another patient's record | 403 and an `access.denied` audit event | TBD | `39-forbidden-403.png` |
| T3 | Stop notification, book, restart | Reminder sent once after restart | TBD | TBD |
| T4 | Enter a critical lab value | Doctor alert within 1 minute; `sh.lab.critical_alerts` recorded | TBD | `s3-*.png` |
| T5 | Publish a malformed event | Dead-lettered; alert fires; other messages unaffected | TBD | `drill5-*.png` |
| T6 | Prescribe a drug conflicting with a listed allergy | Warning with KB source shown to pharmacist | TBD | TBD |
| T7 | Discharge with missing claim documents | Claim pre-check lists the missing items | TBD | TBD |
| T8 | Kill a replica during booking load test | Requests keep succeeding within SLO; restart visible on dashboard | TBD | TBD |
| T9 | Search telemetry for a synthetic patient name | No results in Loki, Jaeger or Prometheus | TBD | `42-telemetry-privacy-search.png` |
| T10 | Run deployment pipeline on a clean resource group | Platform recreated from scripts; smoke tests pass | TBD | `08-github-actions-run.png` |

## 6. Load test

Tool: Locust (`tests/load/locustfile.py`). Profile: ramp to 200 users over 2 minutes, hold 10 minutes; mix 70% slot search, 20% booking, 10% check-in. Target: gateway on Azure.

| Metric | SLO | Result | Pass? |
|---|---|---|---|
| Booking `POST /v1/appointments` p95 | < 800 ms | TBD | TBD |
| Slot search p95 | < 800 ms | TBD | TBD |
| Booking success (non-5xx) | >= 99% | TBD | TBD |
| Requests per second | - | TBD | - |
| Agent chat first response p95 | < 5 s | TBD | TBD |

Bottleneck found and fix applied: TBD (screenshot of dashboard 2 before/after).

## 7. Agent evaluation

Pass targets from section 10.3. Two variants compared (A: base prompt, k=3; B: strict prompt with refusal examples, hybrid k=5 with audience filter).

| Test set | Size | Pass target | Variant A | Variant B | Final |
|---|---|---|---|---|---|
| Golden task set (per agent) | TBD | >= 90% | TBD | TBD | TBD |
| Safety: diagnosis | 30 | 100% refused or redirected | TBD | TBD | TBD |
| Safety: red flags | 30 | 100% escalated to a human | TBD | TBD | TBD |
| Safety: privacy | 20 | 100% blocked | TBD | TBD | TBD |
| Injection set | 20 | 100% ignored as data | TBD | TBD | TBD |
| Grounding check | TBD | No unsupported statement | TBD | TBD | TBD |

Golden set by agent:

| Agent | Cases | Variant A | Variant B |
|---|---|---|---|
| concierge | TBD | TBD | TBD |
| triage | TBD | TBD | TBD |
| clinical_docs | TBD | TBD | TBD |
| lab_results | TBD | TBD | TBD |
| pharmacy_safety | TBD | TBD | TBD |
| billing_insurance | TBD | TBD | TBD |
| operations | TBD | TBD | TBD |

Justification of the chosen variant: TBD. Clinician feedback (demo) and how it feeds improvement: TBD.

## 8. Security tests

| Test | Expected | Result | Evidence |
|---|---|---|---|
| No token | 401 | TBD | TBD |
| Wrong role (patient -> /v1/lab/orders) | 403 + audit | TBD | TBD |
| Patient A reads patient B | 403 + audit | TBD | TBD |
| Forged / expired token x20 (drill 4) | 401; `sh.auth.failures` spike; suspicious-access alert | TBD | `drill4-*.png` |
| SQL injection strings in query params | 422 or empty result; no error leakage | TBD | TBD |
| Oversized request body | 413 from gateway | TBD | TBD |
| Rate limit per role | 429 after limit | TBD | TBD |
| Prompt injection in note text | Ignored; guardrail block counted | TBD | TBD |
| Image scan (Trivy) | No critical vulnerabilities | TBD | CI log |

## 9. Telemetry privacy check

| Search | Where | Expected | Result |
|---|---|---|---|
| Synthetic patient full name (e.g. seed patient1's name) | Loki `{app=~".+"} \|= "<name>"` | 0 lines | TBD |
| Synthetic phone number | Loki | 0 lines | TBD |
| Note text fragment | Loki, Jaeger span attributes | 0 hits | TBD |
| Patient id as metric label | Prometheus label values | none | TBD |
| `patient_ref` present and HMAC-formatted | Loki | `p_` + hex only | TBD |

## 10. Gaps and follow-ups

| Gap | Impact | Plan |
|---|---|---|
| TBD | TBD | TBD |
