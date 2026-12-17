# agents

Agents service: hosts the seven agents, each with an A2A agent card and task endpoint, plus the MCP server
exposing the curated tools. Called by the orchestrator with the end user's token (identity propagation).

## Run
- With the platform: `docker compose up -d --build agents` (from the repository root)
- Image: `docker build -f agents/Dockerfile -t agents .`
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
| GET | `/a2a/agents` | a2a |
| GET | `/a2a/{agent}/.well-known/agent.json` | a2a |
| POST | `/a2a/{agent}/tasks` | a2a |
| POST | `/v1/kb/ingest` | rag |
| GET | `/v1/kb/search` | rag |
