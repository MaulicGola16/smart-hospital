# billing

Billing and Insurance: builds charges from events, itemised invoices, payments, mock insurer claim pre-check.
Publishes InvoiceGenerated and PaymentReceived.

## Run
- With the platform: `docker compose up -d --build billing` (from the repository root)
- Image: `docker build -f services/billing/Dockerfile -t billing .`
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
| GET | `/v1/charges` | billing |
| POST | `/v1/invoices` | billing |
| GET | `/v1/invoices` | billing |
| GET | `/v1/invoices/{iid}` | billing |
| POST | `/v1/payments` | billing |
| POST | `/v1/claims/precheck` | claims |
