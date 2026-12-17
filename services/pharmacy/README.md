# pharmacy

Pharmacy and Inventory: consumes PrescriptionIssued into a verification queue, pharmacist verify/override,
dispense with stock update, reorder-level alerts. Publishes MedicationDispensed and StockBelowReorderLevel.

## Run
- With the platform: `docker compose up -d --build pharmacy` (from the repository root)
- Image: `docker build -f services/pharmacy/Dockerfile -t pharmacy .`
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
| GET | `/v1/pharmacy/drugs` | inventory |
| GET | `/v1/pharmacy/stock` | inventory |
| GET | `/v1/pharmacy/queue` | dispensing |
| GET | `/v1/pharmacy/prescriptions/{rx}` | dispensing |
| POST | `/v1/pharmacy/prescriptions/{rx}/safety` | dispensing |
| POST | `/v1/pharmacy/prescriptions/{rx}/verify` | dispensing |
| POST | `/v1/pharmacy/dispense` | dispensing |
