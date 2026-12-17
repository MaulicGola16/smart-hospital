"""API gateway: the only external entry point. Routes /v1/* to services, validates JWTs (services re-validate),
per-role rate limiting, request-size limit, correlation ids, gateway.request span, /v1/health/all."""
import asyncio
import re
import time
import uuid
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from common import context
from common.auth import decode
from common.config import VERSION, env, env_int, service_url
from common.logging import event, setup_logging
from common.metrics import L, auth_failures, http_duration, http_requests
from common.telemetry import setup_telemetry, tracer

setup_logging()
ROUTES = [  # (prefix, service) - first match wins
    ("/v1/auth", "identity"), ("/v1/roles", "identity"), ("/v1/users", "identity"),
    ("/v1/patients/{}/allergies", "emr"), ("/v1/patients/{}/vitals", "emr"),
    ("/v1/patients", "patient"),
    ("/v1/departments", "doctor-staff"), ("/v1/doctors", "doctor-staff"), ("/v1/slots", "doctor-staff"),
    ("/v1/appointments", "appointment"), ("/v1/waitlist", "appointment"),
    ("/v1/encounters", "emr"), ("/v1/prescriptions", "emr"),
    ("/v1/lab", "lab"), ("/v1/pharmacy", "pharmacy"),
    ("/v1/charges", "billing"), ("/v1/invoices", "billing"), ("/v1/payments", "billing"), ("/v1/claims", "billing"),
    ("/v1/wards", "bed-ward"), ("/v1/beds", "bed-ward"), ("/v1/admissions", "bed-ward"), ("/v1/occupancy", "bed-ward"),
    ("/v1/notifications", "notification"), ("/v1/alerts", "notification"),
    ("/v1/chat", "orchestrator"), ("/v1/agents", "orchestrator"), ("/v1/approvals", "orchestrator"),
]
PUBLIC = ("/v1/auth/login", "/v1/departments", "/v1/doctors", "/v1/appointments/available", "/v1/roles")
SERVICES = ["identity", "patient", "doctor-staff", "appointment", "emr", "lab", "pharmacy", "billing", "bed-ward",
            "notification", "orchestrator", "agents"]
RATE = env_int("GATEWAY_RATE_LIMIT_PER_MINUTE", 300)
AGENT_RATE = env_int("GATEWAY_AGENT_RATE_LIMIT_PER_MINUTE", 30)
MAX_BODY = env_int("GATEWAY_MAX_BODY_BYTES", 65536)
_hits: dict = defaultdict(deque)
_ID = re.compile(r"/(P|A|E|LO|RX|INV|ADM|APR|S)-[0-9A-Za-z-]+")


def safe(path: str) -> str:
    """Route template for telemetry: identifiers replaced, never patient ids in logs."""
    return _ID.sub(lambda m: "/{" + m.group(1).lower() + "_id}", path.split("?")[0])

app = FastAPI(title="Smart Hospital API Gateway", version=VERSION)
client = httpx.AsyncClient(timeout=float(env("GATEWAY_UPSTREAM_TIMEOUT", "60")))


def resolve(path: str):
    for prefix, svc in ROUTES:
        if "{}" in prefix:
            a, b = prefix.split("{}")
            if path.startswith(a) and path.endswith(b.rstrip("/")) and b.rstrip("/") in path:
                return svc
        elif path == prefix or path.startswith(prefix + "/") or path.startswith(prefix + "?"):
            return svc
    return None


def err(code, msg, status, cid):
    return JSONResponse({"error": {"code": code, "message": msg, "correlation_id": cid}}, status_code=status,
                        headers={"x-correlation-id": cid})


def limited(key: str, limit: int) -> bool:
    q, now = _hits[key], time.time()
    while q and q[0] < now - 60:
        q.popleft()
    q.append(now)
    return len(q) > limit


@app.get("/health")
def health():
    return {"status": "ok", "service": "gateway", "version": VERSION}


@app.get("/ready")
def ready():
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/v1/health/all")
async def health_all():
    async def one(name):
        t0 = time.perf_counter()
        try:
            r = await client.get(service_url(name) + "/ready", timeout=3)
            ok = r.status_code == 200
        except Exception:
            ok = False
        return {"name": name, "status": "UP" if ok else "DOWN", "latency_ms": round((time.perf_counter() - t0) * 1000)}
    res = await asyncio.gather(*[one(n) for n in SERVICES])
    return {"gateway": "UP", "services": res}


@app.api_route("/v1/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(rest: str, request: Request):
    path = "/v1/" + rest
    cid = request.headers.get("x-correlation-id") or "c-" + uuid.uuid4().hex[:10]
    context.correlation_id.set(cid)
    t0 = time.perf_counter()
    svc = resolve(path)
    role, status = "anonymous", 500
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "-").split(",")[0]
    with tracer.start_as_current_span("gateway.request", attributes={"route": safe(path)[:60]}) as span:
        try:
            if svc is None:
                status = 404
                return err("NOT_FOUND", "no route", 404, cid)
            body = await request.body()
            if len(body) > MAX_BODY:
                status = 413
                return err("VALIDATION_ERROR", "request too large", 413, cid)
            auth = request.headers.get("authorization", "")
            if not path.startswith(PUBLIC):
                if not auth.lower().startswith("bearer "):
                    auth_failures.labels(**L(reason="missing_token")).inc()
                    event("auth.missing_token", level=30, status=401, operation=safe(path), audit=True)
                    status = 401
                    return err("AUTH_INVALID", "missing bearer token", 401, cid)
                try:
                    role = decode(auth.split(" ", 1)[1]).get("role", "unknown")
                except Exception as e:
                    reason = "expired_token" if "xpired" in str(e) else "invalid_token"
                    auth_failures.labels(**L(reason=reason)).inc()
                    event("auth." + reason, level=30, status=401, operation=safe(path), audit=True)
                    status = 401
                    return err("AUTH_INVALID", "invalid or expired token", 401, cid)
            context.user_role.set(role)
            span.set_attribute("role", role)
            key_limit = AGENT_RATE if svc == "orchestrator" else RATE
            if limited(f"{role}:{ip}:{svc == 'orchestrator'}", key_limit):
                status = 429
                event("gateway.rate_limited", level=30, status=429, operation=safe(path))
                return err("RATE_LIMITED", "too many requests", 429, cid)
            headers = {k: v for k, v in request.headers.items()
                       if k.lower() in ("authorization", "content-type", "accept", "traceparent")}
            headers["x-correlation-id"] = cid
            try:
                r = await client.request(request.method, service_url(svc) + path, params=request.query_params,
                                         content=body, headers=headers)
            except httpx.TimeoutException:
                status = 504
                return err("DEP_TIMEOUT", f"{svc} timed out", 504, cid)
            except Exception:
                status = 503
                return err("DEP_UNAVAILABLE", f"{svc} unavailable", 503, cid)
            status = r.status_code
            out = {k: v for k, v in r.headers.items() if k.lower() in ("content-type", "x-trace-id")}
            out["x-correlation-id"] = cid
            return Response(r.content, status_code=r.status_code, headers=out)
        finally:
            span.set_attribute("status", status)
            route = "/v1/" + rest.split("/")[0] if svc else "unmatched"
            http_requests.labels(**L(method=request.method, route=route, status=str(status))).inc()
            http_duration.labels(**L(method=request.method, route=route)).observe(time.perf_counter() - t0)
            event("gateway.request", operation=f"{request.method} {safe(path)}", status=status,
                  duration_ms=round((time.perf_counter() - t0) * 1000, 1), user_role=role)


setup_telemetry(app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
