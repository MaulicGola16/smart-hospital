# identity

Identity and Access service: sign-in, short-lived JWTs with role claim, roles, sign-in audit.

## Run
- With the platform: `docker compose up -d --build identity` (from the repository root)
- Image: `docker build -f services/identity/Dockerfile -t identity .`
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
| POST | `/v1/auth/login` | auth |
| POST | `/v1/auth/service-token` | auth |
| GET | `/v1/auth/me` | auth |
| GET | `/v1/roles` | auth |
| GET | `/v1/users` | auth |
| POST | `/v1/users/{username}/disable` | auth |
