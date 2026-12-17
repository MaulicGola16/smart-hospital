"""Structured JSON logging (section 7.4) with optional push to Loki. Never log personal data."""
import json
import logging
import queue
import sys
import threading
import time
from datetime import datetime, timezone

import httpx

from . import context
from .config import SERVICE_NAME, env

_FIELDS = ("event", "patient_ref", "operation", "duration_ms", "status", "error_code", "audit", "user_role",
           "agent", "event_type", "event_id", "rule", "tool", "exception")


def _trace_id() -> str:
    try:
        from opentelemetry import trace
        ctx = trace.get_current_span().get_span_context()
        return format(ctx.trace_id, "032x") if ctx.trace_id else "-"
    except Exception:
        return "-"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "event": getattr(record, "event", record.getMessage()),
            "trace_id": _trace_id(),
            "correlation_id": context.correlation_id.get(),
        }
        role = context.user_role.get()
        if role != "-":
            out["user_role"] = role
        for f in _FIELDS:
            if hasattr(record, f) and f != "event":
                out[f] = getattr(record, f)
        if record.exc_info:
            out["exception"] = self.formatException(record.exc_info).splitlines()[-1][:300]
        out["audit"] = bool(out.get("audit", False))
        return json.dumps(out, default=str)


class LokiHandler(logging.Handler):
    """Batches log lines and pushes them to Loki (labels: service, level, audit)."""

    def __init__(self, url: str):
        super().__init__()
        self.url = url.rstrip("/") + "/loki/api/v1/push"
        self.q: queue.Queue = queue.Queue(maxsize=10000)
        threading.Thread(target=self._run, daemon=True).start()

    def emit(self, record):
        try:
            line = self.format(record)
            self.q.put_nowait((str(time.time_ns()), record.levelname, str(bool(getattr(record, "audit", False))).lower(), line))
        except Exception:
            pass

    def _run(self):
        client = httpx.Client(timeout=3)
        while True:
            batch = [self.q.get()]
            time.sleep(1)
            while not self.q.empty() and len(batch) < 500:
                batch.append(self.q.get_nowait())
            streams: dict = {}
            for ts, level, audit, line in batch:
                streams.setdefault((level, audit), []).append([ts, line])
            body = {"streams": [{"stream": {"service": SERVICE_NAME, "level": lv, "audit": au}, "values": v}
                                for (lv, au), v in streams.items()]}
            try:
                client.post(self.url, json=body)
            except Exception:
                pass


def setup_logging() -> logging.Logger:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(env("LOG_LEVEL", "INFO"))
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root.addHandler(h)
    loki = env("LOKI_URL")
    if loki:
        lh = LokiHandler(loki)
        lh.setFormatter(JsonFormatter())
        root.addHandler(lh)
    for noisy in ("uvicorn.access", "azure", "httpx", "httpcore", "uamqp", "opentelemetry"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return logging.getLogger(SERVICE_NAME)


log = logging.getLogger("sh")


def event(name: str, level: int = logging.INFO, **fields):
    """log.event('appointment.booked', patient_ref=..., status=201)"""
    log.log(level, name, extra={"event": name, **fields})
