# patient

Patient service: registration with duplicate check, consent, contact details, search. Publishes PatientRegistered.

## Run
- With the platform: `docker compose up -d --build patient` (from the repository root)
- Image: `docker build -f services/patient/Dockerfile -t patient .`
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
| POST | `/v1/patients` | patients |
| GET | `/v1/patients` | patients |
| GET | `/v1/patients/{patient_id}` | patients |
| PUT | `/v1/patients/{patient_id}` | patients |
| GET | `/v1/patients/{patient_id}/contact` | internal |
