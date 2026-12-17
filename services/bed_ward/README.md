# bed-ward

Bed and Ward: wards, beds, admission, transfer, discharge (one patient per bed), occupancy.
Publishes PatientAdmitted and PatientDischarged (admission -> discharge -> invoice saga by choreography).

## Run
- With the platform: `docker compose up -d --build bed-ward` (from the repository root)
- Image: `docker build -f services/bed_ward/Dockerfile -t bed-ward .`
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
| GET | `/v1/wards` | wards |
| GET | `/v1/beds` | wards |
| GET | `/v1/occupancy` | wards |
| POST | `/v1/admissions` | admissions |
| GET | `/v1/admissions` | admissions |
| POST | `/v1/admissions/{aid}/transfer` | admissions |
| POST | `/v1/admissions/{aid}/discharge` | admissions |
| POST | `/v1/admissions/{aid}/cancel` | admissions |
