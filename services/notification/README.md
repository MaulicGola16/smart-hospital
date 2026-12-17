# notification

Notification service: templates, reminders (24h and 2h before a visit), mock SMS/email providers,
delivery status with retry, idempotent per (event, template). Also the Alertmanager webhook receiver
("action group") and the broker-queue metrics exporter.

## Run
- With the platform: `docker compose up -d --build notification` (from the repository root)
- Image: `docker build -f services/notification/Dockerfile -t notification .`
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
| GET | `/v1/notifications` | notifications |
| POST | `/v1/notifications` | notifications |
| GET | `/v1/notifications/{nid}` | notifications |
| POST | `/v1/notifications/{nid}/resend` | notifications |
| POST | `/v1/alerts/webhook` | alerts |
| GET | `/v1/alerts` | alerts |
