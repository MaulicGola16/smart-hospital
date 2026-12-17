# CityCare web-ui

Single-page operations console for the CityCare Smart Hospital Platform (training system - synthetic data only).
Plain HTML + CSS + vanilla JS, no build step, no CDN dependencies. Served by `nginx-unprivileged` on port **8080**;
`/api/*` is reverse-proxied to the API gateway (`GATEWAY_URL`).

| File | Purpose |
|------|---------|
| `index.html` | Shell: safety banner, login, sidebar, API log panel |
| `app.js` | `api()` helper (Bearer token, `x-correlation-id`, error toasts, API log) + one render function per tab |
| `styles.css` | Light theme, teal/blue accent |
| `nginx.conf` | envsubst template -> `/etc/nginx/templates/default.conf.template` |
| `Dockerfile` | `nginxinc/nginx-unprivileged:1.27-alpine`, non-root, healthcheck on `/healthz` |

## Run

```bash
docker build -t citycare/web-ui .
docker run -p 8080:8080 -e GATEWAY_URL=http://gateway:8000 citycare/web-ui   # Azure: GATEWAY_URL=http://gateway
```

Open http://localhost:8080 and use a quick-login persona (password `Passw0rd!`):
patient1, patient2, reception1, doctor1, nurse1, labtech1, pharm1, billing1, admin1, sre1.

## Tabs

Overview (health + Grafana/Prometheus/Jaeger/Alertmanager links), Patients, Appointments (incl. 20-way concurrency test),
Clinical, Lab, Pharmacy, Beds & Admissions, Billing, AI Assistant (chat + agent runner), Approvals (human-in-the-loop),
Notifications & Alerts, Operations (daily brief with figure->query traceability).
Tabs are filtered by role; admin sees all, and the "All tabs (demo)" toggle shows everything.

Observability URLs are constants at the top of `app.js` (`CONFIG`). Every API call is shown in the bottom
API log with status, latency, correlation id and `x-trace-id`.
