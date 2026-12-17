# Service Level Objectives (section 7.8)

SLIs are computed by Prometheus recording rules in `prometheus/rules/slo.yml` and shown as stat tiles on the Grafana dashboards. Short windows (`_rate5m`, `_rate1h`) are for live demo; long windows match the SLO.

| # | SLI | Target | Window | Recording rule | Source metric | Dashboard |
|---|---|---|---|---|---|---|
| 1 | Gateway availability (successful health checks) | 99.5% | 30 days | `sli:gateway_availability:ratio_rate30d` (+ `_rate5m`, `_rate1h`) | `probe_success` from blackbox-a and blackbox-b on `/health` | 01 Platform |
| 2 | Booking API requests faster than 800 ms | 95% | 30 days | `sli:booking_latency_good:ratio_rate30d` (+ `_rate5m`) | `http_request_duration_seconds_bucket{route="/v1/appointments",method="POST",le="0.8"}` / `_count` | 01 Platform |
| 3 | Booking requests succeeding (non-5xx) | 99% | 30 days | `sli:booking_success:ratio_rate30d` (+ `_rate5m`) | `http_requests_total{route="/v1/appointments",status!~"5.."}` | 01 Platform |
| 4 | Lab results delivered to EMR within 60 s of entry | 95% | 7 days | `sli:lab_result_delivery:ratio_rate7d` (+ `_rate5m`) | `sh_events_latency_seconds_bucket{service="emr",event_type=~lab result,le="60"}` | 04 Messaging |
| 5 | Critical lab alerts delivered to a doctor within 1 minute | 99% | 7 days | `sli:critical_alert_delivery:ratio_rate7d` (+ `_rate1h`) | `sh_lab_critical_alerts_total{status="late"}` vs `{status="sent"}` | 03 Clinical |
| 6 | Events processed without dead-lettering | 99.9% | 7 days | `sli:events_processed_ok:ratio_rate7d` (+ `_rate5m`) | `sh_events_dead_lettered_total` vs `sh_events_consumed_total` | 04 Messaging |
| 7 | Agent requests completed without system error | 97% | 7 days | `sli:agent_success:ratio_rate7d` (+ `_rate5m`) | `sh_agent_runs_total{status!="failed"}` (guardrail `blocked` counts as success) | 05 Agents |
| 8 | Time to detect a simulated incident (drill) | <= 5 minutes | per drill | measured manually: alert `activeAt` (Prometheus /alerts) minus injection time | `ALERTS{alertstate="firing"}` | `incident-drill-report.md` |

## Error budgets

| SLO | Error budget (30d / 7d) |
|---|---|
| Gateway availability 99.5% / 30d | 3 h 36 min of failed probes |
| Booking < 800 ms 95% / 30d | 5% of bookings may be slower |
| Booking success 99% / 30d | 1% of bookings may fail |
| Events without DLQ 99.9% / 7d | 1 in 1000 events |

Burn-rate alert: `GatewayErrorBudgetFastBurn` (`slo:gateway_availability:error_budget_burn1h > 14.4`, sev2).

Note: Prometheus must keep at least 30 days of data for the 30d SLIs (`--storage.tsdb.retention.time=30d`).
