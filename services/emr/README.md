# emr

Clinical Records (EMR): encounters, vitals, notes with amendment history, allergies, lab orders,
prescriptions and summary drafts. Opens an encounter on PatientCheckedIn.

## Run
- With the platform: `docker compose up -d --build emr` (from the repository root)
- Image: `docker build -f services/emr/Dockerfile -t emr .`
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
| POST | `/v1/encounters` | encounters |
| GET | `/v1/encounters` | encounters |
| GET | `/v1/encounters/{eid}` | encounters |
| POST | `/v1/encounters/{eid}/vitals` | encounters |
| GET | `/v1/patients/{pid}/vitals` | encounters |
| POST | `/v1/encounters/{eid}/notes` | encounters |
| GET | `/v1/patients/{pid}/allergies` | allergies |
| POST | `/v1/patients/{pid}/allergies` | allergies |
| POST | `/v1/encounters/{eid}/orders` | orders |
| POST | `/v1/prescriptions` | prescriptions |
| GET | `/v1/prescriptions/{rx}` | prescriptions |
| POST | `/v1/encounters/{eid}/close` | encounters |
| POST | `/v1/encounters/{eid}/summary` | summaries |
