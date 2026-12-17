"""Database per service: each service gets its own DATABASE_URL. Shared table shapes for outbox/audit."""
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, Text, create_engine, event as sa_event, text
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import env
from .metrics import L, db_pool_in_use, db_pool_size, db_query

Base = declarative_base()
CHAOS = {"db_delay_ms": 0}


def now():
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    at = Column(DateTime(timezone=True), default=now)
    actor = Column(String(64))
    role = Column(String(32))
    action = Column(String(128))
    patient_id = Column(String(32), nullable=True)
    purpose = Column(String(64))
    correlation_id = Column(String(64))


class Outbox(Base):
    __tablename__ = "outbox"
    event_id = Column(String(40), primary_key=True)
    event_type = Column(String(64), index=True)
    payload = Column(JSON)
    status = Column(String(16), default="pending", index=True)
    created_at = Column(DateTime(timezone=True), default=now)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    attempts = Column(Integer, default=0)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"
    event_id = Column(String(40), primary_key=True)
    event_type = Column(String(64))
    processed_at = Column(DateTime(timezone=True), default=now)


class FailedWork(Base):
    """Failures needing follow-up (dead-lettered events, failed notifications, expired approvals)."""
    __tablename__ = "failed_work"
    id = Column(Integer, primary_key=True, autoincrement=True)
    kind = Column(String(32))
    ref = Column(String(64))
    error_code = Column(String(40))
    detail = Column(Text)
    payload = Column(JSON, nullable=True)
    resolved = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=now)


DATABASE_URL = env("DATABASE_URL", "sqlite:///./local.db")
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
_kw = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    _kw["connect_args"] = {"check_same_thread": False}
else:
    _kw.update(pool_size=10, max_overflow=20, pool_timeout=15)
engine = create_engine(DATABASE_URL, **_kw)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@sa_event.listens_for(engine, "before_cursor_execute")
def _before(conn, cursor, statement, params, context, executemany):
    conn.info["t0"] = time.perf_counter()
    if CHAOS["db_delay_ms"] and statement.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE")):
        time.sleep(CHAOS["db_delay_ms"] / 1000)  # fault injection for drill 2


@sa_event.listens_for(engine, "after_cursor_execute")
def _after(conn, cursor, statement, params, context, executemany):
    op = statement.lstrip().split(" ", 1)[0].upper()[:8]
    db_query.labels(**L(op=op)).observe(time.perf_counter() - conn.info.get("t0", time.perf_counter()))
    try:
        db_pool_in_use.labels(**L()).set(engine.pool.checkedout())
        db_pool_size.labels(**L()).set(engine.pool.size() + 20)
    except Exception:
        pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate():
    """Scripted schema migration (idempotent). Run as a pipeline step: python -m app.main migrate"""
    for attempt in range(20):
        try:
            Base.metadata.create_all(engine)
            return
        except Exception:
            if attempt == 19:
                raise
            time.sleep(3)


def ping():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))


def record_audit(user, action, patient_id, purpose):
    from . import context
    with SessionLocal() as s:
        s.add(AuditLog(actor=user.get("sub"), role=user.get("role"), action=action, patient_id=patient_id,
                       purpose=purpose, correlation_id=context.correlation_id.get()))
        s.commit()
