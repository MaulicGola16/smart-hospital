# lab

Lab service: consumes LabOrdered, result entry with reference ranges, abnormal/critical flags.
Publishes LabResultReady and CriticalLabValueDetected (raised synchronously with result entry).

## Run
- With the platform: `docker compose up -d --build lab` (from the repository root)
- Image: `docker build -f services/lab/Dockerfile -t lab .`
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
| GET | `/v1/lab/reference-ranges` | lab |
| GET | `/v1/lab/orders` | lab |
| GET | `/v1/lab/orders/{oid}` | lab |
| POST | `/v1/lab/orders/{oid}/results` | lab |
| GET | `/v1/lab/critical` | critical |
| POST | `/v1/lab/critical/{cid}/ack` | critical |
