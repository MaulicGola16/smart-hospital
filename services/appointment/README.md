# appointment

Appointment service: free-slot search, booking (no double booking), reschedule, cancel, check-in,
no-show and waiting list. Publishes AppointmentBooked/Rescheduled/Cancelled and PatientCheckedIn via the outbox.

## Run
- With the platform: `docker compose up -d --build appointment` (from the repository root)
- Image: `docker build -f services/appointment/Dockerfile -t appointment .`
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
| GET | `/v1/appointments/available` | appointments |
| POST | `/v1/appointments` | appointments |
| GET | `/v1/appointments` | appointments |
| PUT | `/v1/appointments/{aid}` | appointments |
| POST | `/v1/appointments/{aid}/cancel` | appointments |
| POST | `/v1/appointments/{aid}/checkin` | appointments |
| POST | `/v1/appointments/{aid}/noshow` | appointments |
| POST | `/v1/waitlist` | waiting list |
| GET | `/v1/waitlist` | waiting list |
| GET | `/v1/appointments/stats` | operations |
