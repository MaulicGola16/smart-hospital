# gateway

API gateway: the only external entry point. Routes /v1/* to services, validates JWTs (services re-validate),
per-role rate limiting, request-size limit, correlation ids, gateway.request span, /v1/health/all.

## Run
- With the platform: `docker compose up -d --build gateway` (from the repository root)
- Image: `docker build -f services/gateway/Dockerfile -t gateway .`
- Health: `GET /health` (liveness), `GET /ready` (database), metrics: `GET /metrics` (Prometheus)
- OpenAPI: [`openapi.json`](openapi.json) (also served at `/docs` inside the container network)

## Configuration
`SERVICE_NAME`, `DATABASE_URL` (own database), `RABBITMQ_URL`, `SERVICEBUS_SUBSCRIPTION` (consumers), `JWT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `LOKI_URL` - see the root README configuration reference.

## API
| Method | Path | Tag |
|---|---|---|
| GET | `/health` |  |
| GET | `/ready` |  |
| GET | `/v1/health/all` |  |
| DELETE | `/v1/{rest}` |  |
| GET | `/v1/{rest}` |  |
| PUT | `/v1/{rest}` |  |
| PATCH | `/v1/{rest}` |  |
| POST | `/v1/{rest}` |  |
