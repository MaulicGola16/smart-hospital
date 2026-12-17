"""Service template: every service gets health/ready/metrics, correlation ids, JSON logs, tracing, errors,
audit read endpoint, DLQ replay and a chaos switch for the incident drill."""
import sys
import time
import uuid

from fastapi import Depends, FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import context, db, errors, events
from .auth import require_role
from .config import SERVICE_NAME, VERSION
from .logging import event, setup_logging
from .metrics import L, http_duration, http_requests
from .telemetry import setup_telemetry


def create_app(title: str, consume: bool = True, relay: bool = True, extra_ready=None) -> FastAPI:
    setup_logging()
    app = FastAPI(title=title, version=VERSION,
                  description=f"{title} - Smart Hospital Platform (synthetic data only). Versioned API under /v1.")
    errors.install(app)

    @app.middleware("http")
    async def correlation_and_metrics(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or "c-" + uuid.uuid4().hex[:10]
        token = context.correlation_id.set(cid)
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            dur = time.perf_counter() - t0
            route = request.scope.get("route")
            rpath = getattr(route, "path", "unmatched")
            if rpath not in ("/metrics", "/health", "/ready"):
                http_requests.labels(**L(method=request.method, route=rpath, status=str(status))).inc()
                http_duration.labels(**L(method=request.method, route=rpath)).observe(dur)
                event("http.request", operation=f"{request.method} {rpath}", status=status,
                      duration_ms=round(dur * 1000, 1))
            try:
                response.headers["x-correlation-id"] = cid
                from .logging import _trace_id
                response.headers["x-trace-id"] = _trace_id()
            except Exception:
                pass
            context.correlation_id.reset(token)

    @app.get("/health", tags=["ops"])
    def health():
        return {"status": "ok", "service": SERVICE_NAME, "version": VERSION}

    @app.get("/ready", tags=["ops"])
    def ready():
        db.ping()
        if extra_ready:
            extra_ready()
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/v1/audit", tags=["ops"])
    def audit(limit: int = 100, s=Depends(db.get_db), u=Depends(require_role("administrator"))):
        rows = s.query(db.AuditLog).order_by(db.AuditLog.id.desc()).limit(limit).all()
        return [{"at": r.at, "actor": r.actor, "role": r.role, "action": r.action, "purpose": r.purpose,
                 "correlation_id": r.correlation_id} for r in rows]

    @app.get("/v1/admin/failed-work", tags=["ops"])
    def failed_work(s=Depends(db.get_db), u=Depends(require_role("administrator", "sre"))):
        return [{"id": r.id, "kind": r.kind, "ref": r.ref, "error_code": r.error_code, "detail": r.detail,
                 "resolved": r.resolved, "created_at": r.created_at}
                for r in s.query(db.FailedWork).order_by(db.FailedWork.id.desc()).limit(100)]

    @app.post("/v1/admin/dlq/replay", tags=["ops"])
    def replay(u=Depends(require_role("administrator", "sre"))):
        return events.replay_dead_letters()

    @app.post("/v1/admin/chaos", tags=["ops"])
    def chaos(body: dict, u=Depends(require_role("administrator", "sre"))):
        db.CHAOS["db_delay_ms"] = int(body.get("db_delay_ms", 0))
        event("chaos.set", level=30, operation="db_delay", duration_ms=db.CHAOS["db_delay_ms"])
        return db.CHAOS

    @app.on_event("startup")
    def _startup():
        db.migrate()
        events.start_background(consume=consume, relay=relay)
        event("service.started")

    setup_telemetry(app, db.engine)
    return app


def run(app_path: str):
    import uvicorn
    if len(sys.argv) > 1 and sys.argv[1] == "migrate":
        db.migrate()
        return
    uvicorn.run(sys.modules["__main__"].app, host="0.0.0.0", port=8000, log_level="warning")  # no re-import
