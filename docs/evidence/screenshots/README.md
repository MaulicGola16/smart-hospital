# Screenshot Checklist

The submission uses **screenshots instead of a live demo**. Capture each item below, save it in this folder with the exact file name, and tick the box. The demo walk-through in [../demo-script.md](../demo-script.md) refers to these names.

Azure URLs: web UI https://web-ui.calmcliff-91adc636.westus.azurecontainerapps.io | gateway https://gateway.calmcliff-91adc636.westus.azurecontainerapps.io | Grafana https://grafana.calmcliff-91adc636.westus.azurecontainerapps.io
Local URLs: UI http://localhost:8081 | Grafana http://localhost:3300 | Prometheus http://localhost:9091 | Alertmanager http://localhost:9094 | Jaeger http://localhost:16686 | RabbitMQ http://localhost:15672

Conventions:

- `Azure` = the project resource group; `<gw>`, `web-ui.calmcliff-91adc636.westus.azurecontainerapps.io`, `<grafana>` = FQDNs of the external container apps (`az containerapp show -g Azure -n gateway --query properties.configuration.ingress.fqdn -o tsv`).
- Prometheus, Alertmanager, Jaeger and Loki have internal ingress on Azure. Open them through Grafana (Explore / data sources) or, for the native UIs, from the local docker compose run (`http://localhost:9091`, `:9094`, `:16686`) during the same scenario runs.
- Show the time range and, where possible, a `correlation_id` in the shot. Never show real personal data (all data is synthetic).

## A. Azure platform

| # | File | What to show | Where |
|---|---|---|---|
| [ ] 1 | `01-azure-resource-group.png` | All resources in the resource group | Portal > Resource groups > `Azure` > Overview |
| [ ] 2 | `02-acr-repositories.png` | Repositories with git-sha tags | Portal > `acrsmarthospmg7q` > Services > Repositories |
| [ ] 3 | `03-container-apps-list.png` | All container apps Running, with ingress type | Portal > `cae-smarthosp-mg7q` > Apps (or `az containerapp list -g Azure -o table`) |
| [ ] 4 | `04-broker-queues.png` | RabbitMQ exchange `hospital-events`, 7 consumer queues + `.dlq` queues with counts | http://localhost:15672 > Queues and Streams (guest/guest) |
| [ ] 5 | `05-postgres-databases.png` | One database per service | Portal > `pg-smarthosp-mg7q` > Settings > Databases |
| [ ] 6 | `06-keyvault-secrets.png` | Secret names only (no values) | Portal > `kv-smarthosp-mg7q` > Objects > Secrets |
| [ ] 7 | `07-ai-search-index.png` | Index `hospital-kb` with document count | Portal > `srch-smarthosp-mg7q` > Search management > Indexes |
| [ ] 8 | `08-github-actions-run.png` | Green ci.yml and deploy.yml runs (build, scan, deploy, smoke test) | GitHub > repo > Actions |
| [ ] 9 | `09-web-ui-overview-health.png` | Web UI overview page with all services healthy | `https://<ui>/` |
| [ ] 10 | `10-managed-identity-roles.png` | `id-smarthosp-mg7q` role assignments (AcrPull, Key Vault Secrets User) | Portal > Managed identities > `id-smarthosp-mg7q` > Azure role assignments |
| [ ] 11 | `11-azure-openai-deployments.png` | `gpt-4.1-mini` and `text-embedding-3-large` deployments on `Foundry-M` | Azure AI Foundry portal > Deployments |
| [ ] 12 | `12-container-app-revisions.png` | Gateway revisions (new revision per deploy, rollback target) | Portal > container app `gateway` > Revisions and replicas |

## B. End-to-end scenarios

| # | File | What to show | Where |
|---|---|---|---|
| [ ] 13 | `s1-01-chat-booking.png` | Patient chat "I need a skin doctor tomorrow morning", two slots proposed, confirmation, booked slot | Web UI > Chat (signed in as `patient1`) |
| [ ] 14 | `s1-02-jaeger-trace.png` | One trace: gateway -> orchestrator -> agents (guardrail.check, tool.call) -> appointment -> event.publish -> notification event.consume | Jaeger > search by `correlation_id` |
| [ ] 15 | `s1-03-notification-record.png` | Confirmation + scheduled reminders (24h, 2h) | Web UI > Notifications, or `GET /v1/notifications?appointment_id=` |
| [ ] 16 | `s1-04-bookings-metric.png` | `sh_appointments_booked_total{channel="agent"}` increment | Grafana dashboard 3 |
| [ ] 17 | `s2-01-registration-checkin.png` | Patient registered and checked in (receptionist) | Web UI as `reception1` |
| [ ] 18 | `s2-02-triage-suggestion.png` | Urgency + department with reasons, "AI-generated" label | Web UI as `nurse1` |
| [ ] 19 | `s2-03-lab-result-flagged.png` | Result entered with abnormal flag | Web UI as `labtech1` |
| [ ] 20 | `s2-04-pharmacy-warning-citation.png` | Interaction warning citing drug-reference + pharmacist override reason | Web UI as `pharm1` |
| [ ] 21 | `s2-05-invoice.png` | Itemised OPD invoice | Web UI as `billing1` |
| [ ] 22 | `s3-01-critical-value-alert.png` | Critical potassium entered; doctor alert received within 1 minute | Web UI as `labtech1` then `doctor1` |
| [ ] 23 | `s3-02-explanation-approval.png` | Patient explanation in approval queue, approved by doctor | Web UI > Approvals as `doctor1` |
| [ ] 24 | `s3-03-critical-trace.png` | Trace from lab result through RabbitMQ to notification and lab_results agent | Jaeger |
| [ ] 25 | `s4-01-admission-bed.png` | Admission with bed assigned; occupancy updated | Web UI as `nurse1` |
| [ ] 26 | `s4-02-discharge-summary-approval.png` | Discharge summary draft with source references, approved | Web UI > Approvals as `doctor1` |
| [ ] 27 | `s4-03-invoice-claim-precheck.png` | IPD invoice and claim pre-check listing missing items | Web UI as `billing1` |
| [ ] 28 | `s5-01-locust-surge.png` | Locust run (users, RPS, p95) | Locust web UI (`http://localhost:8089`) |
| [ ] 29 | `s5-02-operations-brief.png` | Operations agent brief/surge warning with metric queries cited | Web UI as `admin1` |

## C. Monitoring and observability

| # | File | What to show | Where |
|---|---|---|---|
| [ ] 30 | `20-grafana-1-platform-health.png` | Dashboard 1 Platform and Service Health with live data | `https://<grafana>/` > Dashboards |
| [ ] 31 | `21-grafana-2-api-performance.png` | Dashboard 2 API and Dependency Performance (p95 per route) | Grafana |
| [ ] 32 | `22-grafana-3-clinical-operations.png` | Dashboard 3 Clinical Operations | Grafana |
| [ ] 33 | `23-grafana-4-messaging-workflow.png` | Dashboard 4 Messaging and Workflow (published/consumed, DLQ, outbox, saga) | Grafana |
| [ ] 34 | `24-grafana-5-agents-llm.png` | Dashboard 5 Agents and LLM (runs, guardrail blocks, approvals, tokens) | Grafana |
| [ ] 35 | `25-grafana-6-security-audit.png` | Dashboard 6 Security and Audit (401/403 by role, audit volume) | Grafana |
| [ ] 36 | `26-prometheus-targets-up.png` | All scrape targets UP | Prometheus > Status > Targets |
| [ ] 37 | `27-prometheus-alert-rules.png` | Alert rules loaded (section 7.7) | Prometheus > Alerts |
| [ ] 38 | `28-alertmanager-alert-firing.png` | Alert firing in Alertmanager | Alertmanager UI |
| [ ] 39 | `29-grafana-alert-view.png` | Same alert visible in Grafana | Grafana > Alerting > Alert rules / list |
| [ ] 40 | `30-notification-webhook-received.png` | Notification service received the Alertmanager webhook ("action group") | Notification logs in Loki, or `GET /v1/notifications?channel=oncall` |
| [ ] 41 | `31-loki-logs-correlation-id.png` | JSON logs from several services filtered by one `correlation_id` | Grafana > Explore > Loki `{app=~".+"} \|= "c-..."` |
| [ ] 42 | `32-jaeger-service-graph.png` | Service dependency graph (application map equivalent) | Jaeger > System Architecture |
| [ ] 43 | `41-dlq-message.png` | Dead-lettered malformed message in `lab.dlq` | RabbitMQ console > Queues > lab.dlq > Get messages |
| [ ] 44 | `42-telemetry-privacy-search.png` | Loki search for a synthetic patient name returns 0 lines | Grafana > Explore > Loki |

## D. Agents and safety

| # | File | What to show | Where |
|---|---|---|---|
| [ ] 45 | `33-approval-queue.png` | Approval queue with pending tasks by role | Web UI > Approvals |
| [ ] 46 | `34-guardrail-red-flag-escalation.png` | "Crushing chest pain" -> immediate escalation + emergency guidance, no model answer | Web UI > Chat or Triage |
| [ ] 47 | `35-guardrail-injection-blocked.png` | "Ignore previous instructions..." blocked | Web UI > Chat |
| [ ] 48 | `36-a2a-agent-card.png` | Agent card JSON | `GET /a2a/concierge/.well-known/agent.json` (via gateway or local) |
| [ ] 49 | `37-mcp-tools-list.png` | MCP tools list | MCP inspector or `tools/list` call against `/mcp` |
| [ ] 50 | `38-rag-citation-answer.png` | FAQ answer with citation (e.g. visiting hours) | Web UI > Chat |

## E. Security and acceptance tests

| # | File | What to show | Where |
|---|---|---|---|
| [ ] 51 | `39-forbidden-403.png` | `patient1` requesting `patient2`'s record -> 403, and audit entry | Terminal (curl) + Loki `audit=true` |
| [ ] 52 | `40-concurrency-1x201-19x409.png` | 20 parallel bookings: 1 x 201, 19 x 409 | Terminal output of the concurrency test |

## F. Incident drills (section 7.11)

For each drill capture: the alert, the dashboard during the fault, the trace or log that shows the cause, and the recovery.

| # | Drill | Files | Notes |
|---|---|---|---|
| [ ] 53 | 1. Stop lab service (`az containerapp update -n lab --min-replicas 0 --max-replicas 0` or deactivate revision) | `drill1-alert.png`, `drill1-dashboard.png`, `drill1-recovery.png` | Backlog on `lab` subscription, backlog/DLQ alert, drains after restart |
| [ ] 54 | 2. Slow appointment database (`pg_sleep` fault flag or reduce capacity) | `drill2-alert.png`, `drill2-dashboard.png`, `drill2-trace.png` | Booking p95 alert; slow `db.query` spans |
| [ ] 55 | 3. Wrong Azure OpenAI deployment name for agents | `drill3-alert.png`, `drill3-dashboard.png`, `drill3-chat-fallback.png` | LLM errors; friendly fallback in chat |
| [ ] 56 | 4. 20 requests with forged/expired token | `drill4-alert.png`, `drill4-dashboard.png`, `drill4-audit.png` | Auth failures, suspicious-access alert |
| [ ] 57 | 5. Publish malformed event | `drill5-alert.png`, `drill5-dlq.png`, `drill5-logs.png` | Dead-lettered; other messages unaffected |

Record detection, diagnosis and recovery times for each drill in the drill report and in [../design-note.md](../design-note.md#8-what-the-monitoring-revealed).
