"""Notification service: templates, reminders (24h and 2h before a visit), mock SMS/email providers,
delivery status with retry, idempotent per (event, template). Also the Alertmanager webhook receiver
("action group") and the broker-queue metrics exporter."""
import os
import random
import threading
import time
from datetime import datetime, timedelta

import httpx
from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy import JSON, Column, DateTime, Integer, String, UniqueConstraint

from common import db
from common.app import create_app, run
from common.auth import current_user, require_role
from common.config import env
from common.events import on
from common.logging import event
from common.metrics import sb_active, sb_dead, sb_oldest
from common.pseudo import patient_ref

TEMPLATES = {
    "appointment_confirmed": "Your CityCare appointment {appointment_id} is confirmed for {slot}.",
    "reminder_24h": "Reminder: appointment {appointment_id} tomorrow at {slot}.",
    "reminder_2h": "Reminder: appointment {appointment_id} in 2 hours ({slot}).",
    "appointment_cancelled": "Appointment {appointment_id} was cancelled.",
    "critical_lab_alert": "CRITICAL lab value on order {order_id} ({test}). Please review now.",
    "medication_ready": "Your medicines for {prescription_id} are ready.",
    "invoice_ready": "Invoice {invoice_id} is ready. Amount: {amount}.",
    "payment_received": "Payment received for invoice {invoice_id}.",
    "discharge_instructions": "You have been discharged. Instructions and bill explanation are in the portal.",
    "stock_low": "Stock for {drug_id} is below reorder level ({level}).",
    "welcome": "Welcome to CityCare.",
}
FAIL_RATE = float(env("MOCK_PROVIDER_FAIL_RATE", "0.1"))


class Notification(db.Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("source_event", "template", name="uq_event_template"),)
    id = Column(Integer, primary_key=True, autoincrement=True)
    source_event = Column(String(40))
    template = Column(String(40))
    patient_id = Column(String(16), nullable=True)
    recipient_role = Column(String(32), default="patient")
    channel = Column(String(8), default="sms")
    params = Column(JSON)
    status = Column(String(16), default="scheduled")   # scheduled, sent, failed
    attempts = Column(Integer, default=0)
    scheduled_for = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)


class AlertRecord(db.Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True, autoincrement=True)
    alertname = Column(String(80))
    severity = Column(String(10))
    status = Column(String(12))
    summary = Column(String(300))
    starts_at = Column(String(40))
    received_at = Column(DateTime(timezone=True), default=db.now)


app = create_app("notification-service")


def schedule(s, env_, template, when=None, role="patient", channel="sms", **params):
    """Idempotent: unique (source_event, template) means a redelivered event never sends twice."""
    if s.query(Notification).filter_by(source_event=env_["event_id"], template=template).first():
        return
    s.add(Notification(source_event=env_["event_id"], template=template, patient_id=env_["data"].get("patient_id"),
                       recipient_role=role, channel=channel, params=params, scheduled_for=when or datetime.utcnow()))


@on("AppointmentBooked", "AppointmentRescheduled")
def on_booked(s, e):
    d = e["data"]
    slot = datetime.fromisoformat(d["slot"])
    schedule(s, e, "appointment_confirmed", appointment_id=d["appointment_id"], slot=d["slot"])
    # demo clock: reminders are scheduled relative to the visit (UTC naive slot treated as local hospital time)
    schedule(s, e, "reminder_24h", when=max(datetime.utcnow(), slot - timedelta(hours=24)),
             appointment_id=d["appointment_id"], slot=d["slot"])
    schedule(s, e, "reminder_2h", when=max(datetime.utcnow(), slot - timedelta(hours=2)),
             appointment_id=d["appointment_id"], slot=d["slot"])


@on("AppointmentCancelled")
def on_cancel(s, e):
    s.query(Notification).filter(Notification.status == "scheduled",
                                 Notification.template.in_(["reminder_24h", "reminder_2h"])).filter(
        Notification.params["appointment_id"].as_string() == e["data"]["appointment_id"]).update(
        {"status": "cancelled"}, synchronize_session=False)
    schedule(s, e, "appointment_cancelled", appointment_id=e["data"]["appointment_id"])


@on("CriticalLabValueDetected")
def on_critical(s, e):
    schedule(s, e, "critical_lab_alert", role="doctor", channel="pager", order_id=e["data"]["order_id"],
             test=e["data"]["test"])


@on("MedicationDispensed")
def on_disp(s, e):
    schedule(s, e, "medication_ready", prescription_id=e["data"]["prescription_id"])


@on("InvoiceGenerated")
def on_inv(s, e):
    schedule(s, e, "invoice_ready", invoice_id=e["data"]["invoice_id"], amount=e["data"]["amount"])


@on("PaymentReceived")
def on_pay(s, e):
    schedule(s, e, "payment_received", invoice_id=e["data"]["invoice_id"])


@on("PatientDischarged")
def on_dis(s, e):
    schedule(s, e, "discharge_instructions")


@on("StockBelowReorderLevel")
def on_stock(s, e):
    schedule(s, e, "stock_low", role="pharmacist", channel="email", drug_id=e["data"]["drug_id"], level=e["data"]["level"])


@on("PatientCheckedIn", "PatientRegistered")
def on_misc(s, e):
    if e["event_type"] == "PatientRegistered":
        schedule(s, e, "welcome")


def _sender_loop():
    """Mock providers with transient failures; retried with backoff up to 5 attempts, then failed_work."""
    while True:
        try:
            with db.SessionLocal() as s:
                due = s.query(Notification).filter(Notification.status == "scheduled",
                                                   Notification.scheduled_for <= datetime.utcnow()).limit(50).all()
                for n in due:
                    n.attempts += 1
                    if random.random() < FAIL_RATE and n.attempts < 5:
                        n.scheduled_for = datetime.utcnow() + timedelta(seconds=2 ** n.attempts)
                        event("notification.retry", level=30, error_code="DEP_UNAVAILABLE",
                              patient_ref=patient_ref(n.patient_id))
                        continue
                    if n.attempts >= 5 and random.random() < FAIL_RATE:
                        n.status = "failed"
                        s.add(db.FailedWork(kind="notification", ref=str(n.id), error_code="DEP_UNAVAILABLE",
                                            detail="mock provider failed 5 times"))
                        continue
                    n.status, n.sent_at = "sent", datetime.utcnow()
                    event("notification.sent", patient_ref=patient_ref(n.patient_id), operation=n.template)
                s.commit()
        except Exception as e:
            event("notification.loop_error", level=40, exception=type(e).__name__)
        time.sleep(2)


def _broker_metrics_loop():
    """Queue depth / DLQ / oldest message age per subscription (RabbitMQ management API)."""
    from common.subscriptions import SUBSCRIPTIONS
    api = env("RABBITMQ_MGMT_URL", "http://rabbitmq:15672")
    auth = (env("RABBITMQ_USER", "guest"), env("RABBITMQ_PASSWORD", "guest"))
    while True:
        try:
            qs = {q["name"]: q for q in httpx.get(f"{api}/api/queues", auth=auth, timeout=5).json()}
            for sub in SUBSCRIPTIONS:
                q, dq = qs.get(sub, {}), qs.get(sub + ".dlq", {})
                sb_active.labels(subscription=sub).set(q.get("messages", 0))
                sb_dead.labels(subscription=sub).set(dq.get("messages", 0))
                age = 0
                if q.get("messages", 0):
                    hts = q.get("head_message_timestamp")
                    age = max(0, time.time() - hts) if hts else q.get("messages_ready", 0) and 0
                    if not hts:
                        # quorum queues do not expose head timestamp: peek the oldest message
                        r = httpx.post(f"{api}/api/queues/%2F/{sub}/get", auth=auth, timeout=5,
                                       json={"count": 1, "ackmode": "ack_requeue_true", "encoding": "auto"})
                        if r.status_code == 200 and r.json():
                            ts = r.json()[0].get("properties", {}).get("timestamp")
                            age = max(0, time.time() - ts) if ts else 0
                sb_oldest.labels(subscription=sub).set(age)
        except Exception:
            pass
        time.sleep(15)


@app.on_event("startup")
def _bg():
    threading.Thread(target=_sender_loop, daemon=True).start()
    if env("RABBITMQ_URL"):
        threading.Thread(target=_broker_metrics_loop, daemon=True).start()


def n_out(n: Notification):
    return {"id": n.id, "template": n.template, "channel": n.channel, "status": n.status, "attempts": n.attempts,
            "recipient_role": n.recipient_role, "patient_ref": patient_ref(n.patient_id),
            "scheduled_for": n.scheduled_for, "sent_at": n.sent_at,
            "message": TEMPLATES.get(n.template, "").format(**{**{k: "" for k in ["appointment_id", "slot"]}, **(n.params or {})})}


@app.get("/v1/notifications", tags=["notifications"])
def list_(patient_id: str | None = None, s=Depends(db.get_db), u=Depends(current_user)):
    q = s.query(Notification)
    if u.role == "patient":
        q = q.filter(Notification.patient_id == u.patient_id)
    elif u.role not in ("administrator", "receptionist", "sre", "doctor", "pharmacist", "service"):
        from common.auth import deny
        deny(u, "GET /v1/notifications")
    elif patient_id:
        q = q.filter(Notification.patient_id == patient_id)
    return [n_out(n) for n in q.order_by(Notification.id.desc()).limit(100)]


@app.get("/v1/notifications/{nid}", tags=["notifications"])
def get(nid: int, s=Depends(db.get_db), u=Depends(require_role("administrator", "sre", "receptionist"))):
    n = s.get(Notification, nid)
    return n_out(n) if n else {}


class NotifyIn(BaseModel):
    patient_id: str | None = None
    template: str
    channel: str = "sms"
    params: dict = {}
    recipient_role: str = "patient"


@app.post("/v1/notifications", status_code=201, tags=["notifications"])
def create(body: NotifyIn, s=Depends(db.get_db), u=Depends(require_role("service", "administrator", "receptionist", "doctor"))):
    n = Notification(source_event="api-" + db.new_id("N"), template=body.template, patient_id=body.patient_id,
                     channel=body.channel, params=body.params, recipient_role=body.recipient_role)
    s.add(n)
    s.commit()
    return n_out(n)


@app.post("/v1/notifications/{nid}/resend", tags=["notifications"])
def resend(nid: int, s=Depends(db.get_db), u=Depends(require_role("administrator", "sre"))):
    n = s.get(Notification, nid)
    n.status, n.scheduled_for = "scheduled", datetime.utcnow()
    s.commit()
    return n_out(n)


@app.post("/v1/alerts/webhook", tags=["alerts"], include_in_schema=True)
async def alert_webhook(request: Request, s=Depends(db.get_db)):
    """Alertmanager 'action group' receiver (internal only; protect with ALERT_WEBHOOK_TOKEN when set)."""
    token = os.getenv("ALERT_WEBHOOK_TOKEN")
    if token and request.headers.get("authorization") != f"Bearer {token}":
        return {"accepted": 0}
    body = await request.json()
    for a in body.get("alerts", []):
        s.add(AlertRecord(alertname=a["labels"].get("alertname"), severity=a["labels"].get("severity"),
                          status=a.get("status"), summary=a.get("annotations", {}).get("summary", "")[:300],
                          starts_at=a.get("startsAt")))
        event("alert.received", level=30, operation=a["labels"].get("alertname"), status=a.get("status"))
    s.commit()
    return {"accepted": len(body.get("alerts", []))}


@app.get("/v1/alerts", tags=["alerts"])
def alerts(s=Depends(db.get_db), u=Depends(require_role("administrator", "sre"))):
    return [{"alertname": a.alertname, "severity": a.severity, "status": a.status, "summary": a.summary,
             "starts_at": a.starts_at, "received_at": a.received_at}
            for a in s.query(AlertRecord).order_by(AlertRecord.id.desc()).limit(100)]


if __name__ == "__main__":
    run("app.main:app")
