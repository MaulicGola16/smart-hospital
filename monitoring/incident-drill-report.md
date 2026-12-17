# Incident Drill Report - Smart Hospital Platform

**Date:** `<YYYY-MM-DD>`  **Environment:** `<local docker compose | Azure Container Apps (rg-...)>`  **Participants:** `<names / roles>`
**Tools:** Prometheus + Alertmanager (alerts), Grafana (dashboards, Loki logs), Jaeger (traces). Procedure: `monitoring/runbook.md#incident-drill-section-711`.

Times are wall-clock (HH:MM:SS). Detect = alert firing time - injection time (target <= 5 min). Screenshots in `docs/evidence/screenshots/`.

## Summary

| # | Fault injected | Injected at (T0) | Alert(s) fired | Alert time | Time to detect | Diagnosed at | Time to diagnose | Recovered at | Time to recover | Screenshots |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Stop the Lab Service | `<hh:mm:ss>` | ServiceNoHealthyReplica (lab), EventBacklog (lab), DependencyCircuitOpen | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `drill1-alert.png`, `drill1-dashboard-04-backlog.png`, `drill1-dashboard-01-up.png`, `drill1-trace.png`, `drill1-recovered.png` |
| 2 | Appointment DB slow (`db_delay_ms=1500`) | `<hh:mm:ss>` | BookingLatencyHigh, DatabaseSlowQueries | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `drill2-alert.png`, `drill2-dashboard-02-before.png`, `drill2-dashboard-02-after.png`, `drill2-trace-slow-dbquery.png` |
| 3 | Wrong OpenAI deployment (`CHAT_DEPLOYMENT=wrong-name`) | `<hh:mm:ss>` | AgentFailures | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `drill3-alert.png`, `drill3-dashboard-05.png`, `drill3-chat-fallback.png`, `drill3-logs-config-error.png` |
| 4 | 20 forged / expired tokens | `<hh:mm:ss>` | AuthFailureSpike, SuspiciousAccess | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `drill4-alert.png`, `drill4-dashboard-06.png`, `drill4-audit-logs.png` |
| 5 | Malformed event published | `<hh:mm:ss>` | DeadLetterSpikeByConsumer / DeadLetterMessages | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `<hh:mm:ss>` | `<m:ss>` | `drill5-alert.png`, `drill5-dashboard-04-dlq.png`, `drill5-logs-validation.png`, `drill5-replay.png` |

Alertmanager -> Notification webhook received: `<yes/no, screenshot drillN-notification.png>`

---

## Post-incident review - Drill 1: Lab Service stopped

| Field | Value |
|---|---|
| Incident id | DRILL-01 |
| Severity | sev1 (ServiceNoHealthyReplica), sev2 (EventBacklog) |
| Start (fault injected) | `<hh:mm:ss>` - `docker compose stop lab` / `az containerapp update -n lab -g <rg> --min-replicas 0 --max-replicas 0` |
| Detected | `<hh:mm:ss>` by alert `ServiceNoHealthyReplica{service="lab"}` (time to detect `<m:ss>`) |
| Diagnosed | `<hh:mm:ss>` (time to diagnose `<m:ss>`) |
| Recovered | `<hh:mm:ss>` - `docker compose start lab` / `--min-replicas 1` (time to recover `<m:ss>`) |
| Backlog fully drained | `<hh:mm:ss>` |
| Customer impact | Lab orders accepted by EMR but not processed for `<n>` minutes; lab turnaround p95 rose to `<x>` min; no orders lost |

### Timeline
| Time | Event |
|---|---|
| `<hh:mm:ss>` | Fault injected: Lab Service stopped |
| `<hh:mm:ss>` | `up{service="lab"}` = 0 on dashboard 01 |
| `<hh:mm:ss>` | Alert `ServiceNoHealthyReplica` firing, webhook delivered to Notification Service |
| `<hh:mm:ss>` | `sh_servicebus_active_messages{subscription="lab"}` rising; oldest message age > 120 s -> `EventBacklog` firing |
| `<hh:mm:ss>` | EMR calls to lab failing (`sh_dependency_failures_total{target="lab"}`), circuit breaker open |
| `<hh:mm:ss>` | On-call opened runbook `#service-down`, confirmed container stopped (`docker compose ps`) |
| `<hh:mm:ss>` | Lab Service started |
| `<hh:mm:ss>` | Backlog drained to 0, alerts resolved (resolved notification received) |

### Detection
- What told us first: `<alert / dashboard>`.
- Was time to detect within the 5-minute drill SLO? `<yes/no>`.

### Diagnosis
- Dashboard 01 showed lab `DOWN`; dashboard 04 showed active messages growing on the `lab` subscription while `sh_events_consumed_total{service="lab"}` was flat.
- Jaeger: EMR `POST /v1/lab/orders` trace ended at `event.publish`; no `event.consume` span in lab.
- Loki: `{service="emr"} | json | error_code=~"DEP_.*"` showed `<n>` DEP_UNAVAILABLE errors.

### Recovery and verification
- Started the service; consumer processed `<n>` queued messages in `<m:ss>`.
- Verified no lost events: published (`<n>`) = consumed (`<n>`) for `LabOrderPlaced` over the incident window; DLQ count unchanged (`<n>`).

### What went well / what to improve
| Went well | To improve |
|---|---|
| `<e.g. alert fired within 1 min; runbook commands worked>` | `<e.g. add readiness probe; reduce EventBacklog for: window; auto-restart policy>` |

### Action items
| Action | Owner | Due |
|---|---|---|
| `<action>` | `<owner>` | `<date>` |
