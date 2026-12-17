# Query Pack - PromQL and LogQL (section 7.10 translated from Kusto)

Run PromQL in Grafana **Explore -> Prometheus** (or http://localhost:9090/graph); LogQL in **Explore -> Loki**. Traces: **Explore -> Jaeger** or http://localhost:16686.

## Reference queries (section 7.10)

### 1. Failure rate per service (timechart, 15m bins)
```promql
sum by (service) (increase(http_requests_total{status=~"5.."}[15m]))
/
sum by (service) (increase(http_requests_total[15m]))
```

### 2. p95 latency by operation (top 15)
```promql
topk(15,
  histogram_quantile(0.95,
    sum by (service, method, route, le) (rate(http_request_duration_seconds_bucket[6h]))))
```
Calls per operation in the same window: `sum by (service, method, route) (increase(http_requests_total[6h]))`

### 3. Follow one business flow across services (correlation id)
```logql
{service=~".+"} |= "c-8841" | json | line_format "{{.ts}} {{.service}} {{.level}} {{.event}} {{.operation}} {{.status}} trace={{.trace_id}}"
```
Sort ascending in the panel options. Copy `trace_id` into Jaeger to see the trace.

### 4. Agent runs, blocks and approvals (per hour, by agent)
```promql
sum by (agent) (increase(sh_agent_runs_total[1h]))
sum by (agent) (increase(sh_agent_guardrail_blocks_total[1h]))
sum by (agent, outcome) (increase(sh_agent_approvals_total[1h]))
```

### 5. Forbidden access attempts by role (last 24h)
```promql
sort_desc(sum by (role, service) (increase(sh_access_denied_total[24h])))
```
Log view:
```logql
sum by (user_role) (count_over_time({service=~".+"} |= "access.denied" | json [24h]))
```

### 6. Service Bus dead-letter messages (max per 5m, per subscription)
```promql
max by (subscription) (max_over_time(sh_servicebus_dead_letter_messages[5m]))
```

## Additional queries

### 7. Slowest endpoints right now (p95, 5m)
```promql
topk(10, histogram_quantile(0.95, sum by (service, route, le) (rate(http_request_duration_seconds_bucket[5m]))))
```

### 8. Admission saga progress (how many admissions reached each step today)
```promql
sum by (step) (increase(sh_admissions_saga_total[24h]))
```
Stuck admissions = `admitted - discharged`:
```promql
sum(increase(sh_admissions_saga_total{step="admitted"}[24h])) - sum(increase(sh_admissions_saga_total{step="discharged"}[24h]))
```

### 9. Approvals waiting for a human
```promql
sum by (agent) (sh_agent_approvals_pending)
histogram_quantile(0.95, sum by (agent, le) (rate(sh_agent_approval_wait_seconds_bucket[1h])))
```

### 10. Outbox backlog per service
```promql
sort_desc(sh_outbox_pending)
```

### 11. Guardrail blocks today by rule
```promql
sort_desc(sum by (agent, rule) (increase(sh_agent_guardrail_blocks_total[24h])))
```

### 12. Find errors by error_code (LogQL)
```logql
sum by (service, error_code) (count_over_time({level=~"ERROR|CRITICAL"} | json | error_code != "" [1h]))
```
Drill into one code:
```logql
{service=~".+"} | json | error_code="DEP_TIMEOUT" | line_format "{{.service}} {{.operation}} {{.trace_id}}"
```

### 13. Publish vs consume gap (events lost or stuck)
```promql
sum by (event_type) (increase(sh_events_published_total[1h])) - sum by (event_type) (increase(sh_events_consumed_total[1h]))
```

### 14. Lab turnaround p95 by test group
```promql
histogram_quantile(0.95, sum by (test_group, le) (rate(sh_lab_turnaround_seconds_bucket[1h])))
```

### 15. LLM 429 rate and daily cost
```promql
sum(rate(sh_llm_errors_total{code="429"}[10m])) / sum(rate(sh_llm_requests_total[10m]))
sum by (agent) (increase(sh_llm_cost_usd_total[24h]))
```

### 16. Restarts in the last 15 minutes
```promql
changes(process_start_time_seconds[15m]) > 0
```

### 17. Audit trail for one pseudonymous patient (no PII)
```logql
{audit="true"} | json | patient_ref="p_7f3a91" | line_format "{{.ts}} {{.user_role}} {{.operation}} {{.status}}"
```

### 18. Slow requests from logs (> 800 ms)
```logql
{service="appointment"} | json | duration_ms > 800
```

### 19. Currently firing alerts
```promql
ALERTS{alertstate="firing"}
```
