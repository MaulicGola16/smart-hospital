# orchestrator

Orchestrator: LangGraph graph input_guard -> route -> agent (A2A) -> output_guard -> approval | execute -> audit.
Human approval queue with timeout/expiry, session memory, event-driven agent triggers (subscription 'agents').

## Run
- With the platform: `docker compose up -d --build orchestrator` (from the repository root)
- Image: `docker build -f agents/orchestrator.Dockerfile -t orchestrator .`
- Health: `GET /health` (liveness), `GET /ready` (database), metrics: `GET /metrics` (Prometheus)
- OpenAPI: [`openapi.json`](openapi.json) (also served at `/docs` inside the container network)

## Configuration
`SERVICE_NAME`, `DATABASE_URL` (own database), `RABBITMQ_URL`, `SERVICEBUS_SUBSCRIPTION` (consumers), `JWT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `LOKI_URL` - see the root README configuration reference.

## API
| Method | Path | Tag |
|---|---|---|
| GET | `/health` | ops |
| GET | `/ready` | ops |
| GET | `/v1/audit` | ops |
| GET | `/v1/admin/failed-work` | ops |
| POST | `/v1/admin/dlq/replay` | ops |
| POST | `/v1/admin/chaos` | ops |
| POST | `/v1/chat` | chat |
| GET | `/v1/agents` | agents |
| POST | `/v1/agents/{agent}/run` | agents |
| GET | `/v1/approvals` | approvals |
| POST | `/v1/approvals/{aid}/decision` | approvals |
