# Evidence - Milestone 3 submission

All screenshots are in [screenshots/](screenshots/) (checklist and naming: [screenshots/README.md](screenshots/README.md)).
Raw test and environment outputs are in this folder. Mapping to the submission checklist (section 12.1):

| # | Checklist item | Evidence |
|---|---|---|
| 1 | Source repository with README, per-service README, Appendix A structure | https://github.com/MaulicGola16/smart-hospital - [README](../../README.md), `services/*/README.md`, `agents/README.md`; [git-log.txt](git-log.txt), [repository-files.txt](repository-files.txt) |
| 2 | Container images in ACR, infrastructure scripts, CI/CD pipeline | [acr-images.txt](acr-images.txt), [container-apps.txt](container-apps.txt), [azure-resources.txt](azure-resources.txt); `infra/azure/*.sh`; `.github/workflows/ci.yml`, `deploy.yml`; `08-github-actions-run.png`, portal screenshots `01`-`07` |
| 3 | OpenAPI documents for all services, event catalogue with schemas | `services/*/openapi.json`, `agents/openapi.json`, `agents/orchestrator/openapi.json`; [events/](../../events/) (envelope + 16 schemas + examples); `04-broker-queues.png`, `36-a2a-agent-card.png`, `37-mcp-tools-list.png` |
| 4 | Synthetic data scripts and knowledge-base source list | seed data in each service's startup (fixed synthetic personas, patients, doctors, slots, drugs, beds); [data/kb/SOURCES.md](../../data/kb/SOURCES.md); AI Search index `hospital-kb` (67 chunks) |
| 5 | Agent design note: tools, autonomy, guardrails, evaluation | [docs/agent-design.md](../agent-design.md); [agent-evaluation.txt](agent-evaluation.txt) - **115/115**; screenshots `33`-`38`, `s1-01`, `s2-02`, `s3-02`, `s4-02` |
| 6 | Monitoring pack: instrumented services, 6 dashboards, query pack, alert rules, runbook, error catalogue, dashboard screenshots with live data | [monitoring/](../../monitoring/); screenshots `20`-`25` (six dashboards, live data), `26`-`32` (targets, alert rules, Alertmanager, Grafana alerting, action-group webhook, Loki by correlation id, Jaeger service graph), `42` (telemetry privacy search); [alertmanager-webhook-received.txt](alertmanager-webhook-received.txt) |
| 7 | Incident-drill report (5 scenarios) + post-incident review | [incident-drill-report.md](incident-drill-report.md), raw log [incident-drills.txt](incident-drills.txt); screenshots `drill1-*` .. `drill5-*` |
| 8 | Test report (unit to agent evaluation, load vs SLOs) | [test-report.md](test-report.md); [unit-tests.txt](unit-tests.txt), [scenarios-azure.txt](scenarios-azure.txt), [security-forged-tokens.txt](security-forged-tokens.txt), [security-forged-tokens-azure.txt](security-forged-tokens-azure.txt), [load-test-summary.txt](load-test-summary.txt), `load-test_*.csv` |
| 9 | Demo (screenshots instead of live demo) covering the five scenarios | [docs/demo-script.md](../demo-script.md) + screenshots `s1-*` .. `s5-*`, `39-forbidden-403.png`, `40-concurrency-1x201-19x409.png`, `41-dlq-message.png` |

Deployed endpoints (Azure Container Apps, RG `Azure`):
- Web UI: https://web-ui.calmcliff-91adc636.westus.azurecontainerapps.io
- Gateway: https://gateway.calmcliff-91adc636.westus.azurecontainerapps.io/v1/health/all
- Grafana: https://grafana.calmcliff-91adc636.westus.azurecontainerapps.io (admin password in Key Vault `grafana-admin-password`)
