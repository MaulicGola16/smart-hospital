# doctor-staff

Doctor and Staff service: departments, doctors, weekly availability and slot generation.

## Run
- With the platform: `docker compose up -d --build doctor-staff` (from the repository root)
- Image: `docker build -f services/doctor_staff/Dockerfile -t doctor-staff .`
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
| GET | `/v1/departments` | doctors |
| GET | `/v1/doctors` | doctors |
| GET | `/v1/doctors/{doctor_id}` | doctors |
| GET | `/v1/slots` | slots |
| POST | `/v1/slots` | slots |
| GET | `/v1/doctors/{doctor_id}/slots` | slots |
| GET | `/v1/slots/{slot_id}` | slots |
| POST | `/v1/slots/{slot_id}/block` | slots |
