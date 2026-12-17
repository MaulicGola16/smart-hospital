"""Event envelope, transactional outbox relay and idempotent Service Bus consumer (sections 4.3 and Phase 8)."""
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timezone

from opentelemetry import trace

from . import context
from .config import SERVICE_NAME, env
from .db import FailedWork, Outbox, ProcessedEvent, SessionLocal, now
from .logging import event as log_event
from .metrics import L, events_consumed, events_dead, events_dupes, events_latency, events_published, outbox_pending
from .pseudo import patient_ref
from .telemetry import context_from_traceparent, current_traceparent, tracer

BROKER = env("BROKER", "rabbitmq" if env("RABBITMQ_URL") else ("servicebus" if env("SERVICEBUS_CONNECTION_STRING") else "memory"))
SB_CS = env("SERVICEBUS_CONNECTION_STRING")
RABBIT_URL = env("RABBITMQ_URL")
EXCHANGE = env("EVENT_EXCHANGE", "hospital-events")
TOPIC = env("SERVICEBUS_TOPIC", "hospital-events")
SUBSCRIPTION = env("SERVICEBUS_SUBSCRIPTION")
REQUIRED = ("event_id", "event_type", "event_version", "occurred_at", "producer", "correlation_id", "data")
_handlers: dict = {}
_local_bus: list = []   # in-process bus when Service Bus is not configured (unit tests)


def envelope(event_type: str, data: dict, patient_id: str | None = None, version: int = 1) -> dict:
    return {"event_id": uuid.uuid4().hex, "event_type": event_type, "event_version": version,
            "occurred_at": datetime.now(timezone.utc).isoformat(), "producer": SERVICE_NAME,
            "correlation_id": context.correlation_id.get(), "traceparent": current_traceparent(),
            "patient_ref": patient_ref(patient_id), "data": data}


def publish(session, event_type: str, data: dict, patient_id: str | None = None):
    """Write the event to the outbox in the SAME transaction as the business change (caller commits)."""
    env_ = envelope(event_type, data, patient_id)
    session.add(Outbox(event_id=env_["event_id"], event_type=event_type, payload=env_))
    return env_


def on(*event_types):
    def deco(fn):
        for t in event_types:
            _handlers[t] = fn
        return fn
    return deco


# ---------------------------------------------------------------- relay
def _sender():
    from azure.servicebus import ServiceBusClient
    client = ServiceBusClient.from_connection_string(SB_CS)
    return client, client.get_topic_sender(TOPIC)


def relay_once(sender=None) -> int:
    with SessionLocal() as s:
        rows = s.query(Outbox).filter(Outbox.status == "pending").order_by(Outbox.created_at).limit(50).all()
        for row in rows:
            ctx = context_from_traceparent(row.payload.get("traceparent"))
            with tracer.start_as_current_span("event.publish", context=ctx,
                                              attributes={"event_type": row.event_type, "event_id": row.event_id}):
                try:
                    if isinstance(sender, _RabbitSender):
                        sender.send_messages({"event_type": row.event_type, "event_id": row.event_id,
                                              "body": json.dumps(row.payload)})
                    elif sender is not None:
                        from azure.servicebus import ServiceBusMessage
                        sender.send_messages(ServiceBusMessage(
                            json.dumps(row.payload), message_id=row.event_id, content_type="application/json",
                            correlation_id=row.payload.get("correlation_id"),
                            application_properties={"event_type": row.event_type, "producer": SERVICE_NAME}))
                    else:
                        _local_bus.append(row.payload)
                    row.status, row.sent_at = "sent", now()
                    events_published.labels(**L(event_type=row.event_type)).inc()
                except Exception as e:  # EVENT_PUBLISH_FAILED - retried next cycle
                    row.attempts += 1
                    if isinstance(sender, _RabbitSender):
                        s.commit()
                        raise  # broken connection: the relay loop reconnects
                    log_event("event.publish_failed", level=logging.ERROR, error_code="EVENT_PUBLISH_FAILED",
                              event_type=row.event_type, exception=type(e).__name__)
        s.commit()
        outbox_pending.labels(**L()).set(s.query(Outbox).filter(Outbox.status == "pending").count())
        return len(rows)


class _RabbitSender:
    """Adapter so relay_once can publish to a RabbitMQ topic exchange (routing key = event_type)."""
    def __init__(self):
        import pika
        self.conn = pika.BlockingConnection(pika.URLParameters(RABBIT_URL))
        self.ch = self.conn.channel()
        self.ch.exchange_declare(EXCHANGE, "topic", durable=True)
        self.ch.confirm_delivery()

    def send_messages(self, msg):
        import pika
        self.ch.basic_publish(EXCHANGE, msg["event_type"], msg["body"], properties=pika.BasicProperties(
            message_id=msg["event_id"], content_type="application/json", delivery_mode=2,
            timestamp=int(time.time()), headers={"event_type": msg["event_type"], "producer": SERVICE_NAME}),
            mandatory=False)


def _relay_loop():
    sender = None
    while True:
        try:
            if sender is None and BROKER == "servicebus":
                _, sender = _sender()
            elif sender is None and BROKER == "rabbitmq":
                sender = _RabbitSender()
            relay_once(sender)
            if isinstance(sender, _RabbitSender):
                sender.conn.process_data_events(time_limit=0)   # keep AMQP heartbeats alive
        except Exception as e:
            log_event("outbox.relay_error", level=logging.ERROR, error_code="EVENT_PUBLISH_FAILED", exception=type(e).__name__)
            sender = None
            time.sleep(5)
        time.sleep(1)


# ---------------------------------------------------------------- consumer
def handle_envelope(env_: dict, delivery_count: int = 1) -> str:
    """Returns 'ok' | 'duplicate' | 'ignored'. Raises on handler failure (message will be retried)."""
    et = env_["event_type"]
    fn = _handlers.get(et)
    if fn is None:
        return "ignored"
    with SessionLocal() as s:
        if s.get(ProcessedEvent, env_["event_id"]):
            events_dupes.labels(**L(event_type=et)).inc()
            return "duplicate"
    ctx = context_from_traceparent(env_.get("traceparent"))
    token = context.correlation_id.set(env_.get("correlation_id") or "-")
    try:
        with tracer.start_as_current_span("event.consume", context=ctx, kind=trace.SpanKind.CONSUMER,
                                          attributes={"event_type": et, "event_id": env_["event_id"],
                                                      "delivery_count": delivery_count}):
            with SessionLocal() as s:
                fn(s, env_)
                s.add(ProcessedEvent(event_id=env_["event_id"], event_type=et))
                s.commit()
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(env_["occurred_at"])).total_seconds()
            events_latency.labels(**L(event_type=et)).observe(max(age, 0))
        except Exception:
            pass
        events_consumed.labels(**L(event_type=et)).inc()
        log_event("event.consumed", event_type=et, event_id=env_["event_id"], patient_ref=env_.get("patient_ref"))
        return "ok"
    finally:
        context.correlation_id.reset(token)


def validate(env_) -> str | None:
    if not isinstance(env_, dict):
        return "envelope is not an object"
    missing = [k for k in REQUIRED if k not in env_]
    if missing:
        return "missing fields: " + ",".join(missing)
    if not isinstance(env_.get("data"), dict):
        return "data must be an object"
    return None


def _dead_letter(receiver, msg, et, reason, body):
    receiver.dead_letter_message(msg, reason="EVENT_DEAD_LETTER", error_description=reason[:200])
    events_dead.labels(**L(event_type=et)).inc()
    log_event("event.dead_lettered", level=logging.ERROR, error_code="EVENT_DEAD_LETTER", event_type=et)
    with SessionLocal() as s:
        s.add(FailedWork(kind="dead_letter", ref=str(msg.message_id), error_code="EVENT_DEAD_LETTER",
                         detail=reason[:500], payload={"body": body[:2000]}))
        s.commit()


def _consume_loop():
    from azure.servicebus import ServiceBusClient
    while True:
        try:
            with ServiceBusClient.from_connection_string(SB_CS) as client:
                with client.get_subscription_receiver(TOPIC, SUBSCRIPTION, max_wait_time=5) as receiver:
                    while True:
                        for msg in receiver.receive_messages(max_message_count=20, max_wait_time=5):
                            body = b"".join(msg.body).decode("utf-8", "replace") if not isinstance(msg.body, (bytes, str)) else (msg.body.decode() if isinstance(msg.body, bytes) else msg.body)
                            et = str((msg.application_properties or {}).get(b"event_type", (msg.application_properties or {}).get("event_type", b"unknown")))
                            et = et[2:-1] if et.startswith("b'") else et
                            try:
                                env_ = json.loads(body)
                            except Exception:
                                _dead_letter(receiver, msg, et, "invalid JSON", body)
                                continue
                            err = validate(env_)
                            if err:
                                _dead_letter(receiver, msg, et, err, body)
                                continue
                            try:
                                handle_envelope(env_, msg.delivery_count or 1)
                                receiver.complete_message(msg)
                            except Exception as e:
                                log_event("event.handler_failed", level=logging.ERROR, error_code="EVENT_HANDLER_FAILED",
                                          event_type=et, exception=type(e).__name__)
                                if (msg.delivery_count or 0) >= 4:
                                    _dead_letter(receiver, msg, et, f"handler failed: {type(e).__name__}", body)
                                else:
                                    receiver.abandon_message(msg)  # retried with redelivery
        except Exception as e:
            log_event("event.consumer_error", level=logging.ERROR, error_code="DEP_UNAVAILABLE", exception=type(e).__name__)
            time.sleep(5)


def declare_topology(ch, subscription: str):
    """Quorum queue per subscription with a delivery limit and a dead-letter queue (mirrors Service Bus)."""
    from .subscriptions import SUBSCRIPTIONS
    ch.exchange_declare(EXCHANGE, "topic", durable=True)
    ch.exchange_declare(EXCHANGE + ".dlx", "direct", durable=True)
    ch.queue_declare(subscription + ".dlq", durable=True)
    ch.queue_bind(subscription + ".dlq", EXCHANGE + ".dlx", routing_key=subscription)
    ch.queue_declare(subscription, durable=True, arguments={
        "x-queue-type": "quorum", "x-delivery-limit": 5,
        "x-dead-letter-exchange": EXCHANGE + ".dlx", "x-dead-letter-routing-key": subscription})
    for et in SUBSCRIPTIONS.get(subscription, []) + ["Malformed"]:
        ch.queue_bind(subscription, EXCHANGE, routing_key=et)


class _RabbitMsgShim:
    def __init__(self, tag, props, delivery_count):
        self.message_id, self.delivery_count, self.tag = props.message_id, delivery_count, tag


def _rabbit_consume_loop():
    import pika
    while True:
        try:
            conn = pika.BlockingConnection(pika.URLParameters(RABBIT_URL))
            ch = conn.channel()
            declare_topology(ch, SUBSCRIPTION)
            ch.basic_qos(prefetch_count=20)

            def dead_letter(method, props, et, reason, body):
                ch.basic_reject(method.delivery_tag, requeue=False)   # routed to <subscription>.dlq
                events_dead.labels(**L(event_type=et)).inc()
                log_event("event.dead_lettered", level=logging.ERROR, error_code="EVENT_DEAD_LETTER", event_type=et)
                with SessionLocal() as s:
                    s.add(FailedWork(kind="dead_letter", ref=str(props.message_id), error_code="EVENT_DEAD_LETTER",
                                     detail=reason[:500], payload={"body": body[:2000]}))
                    s.commit()

            def on_msg(chx, method, props, body_b):
                body = body_b.decode("utf-8", "replace")
                et = (props.headers or {}).get("event_type") or method.routing_key
                count = int((props.headers or {}).get("x-delivery-count", 0)) + 1
                try:
                    env_ = json.loads(body)
                except Exception:
                    return dead_letter(method, props, et, "invalid JSON", body)
                err = validate(env_)
                if err:
                    return dead_letter(method, props, et, err, body)
                try:
                    handle_envelope(env_, count)
                    ch.basic_ack(method.delivery_tag)
                except Exception as e:
                    log_event("event.handler_failed", level=logging.ERROR, error_code="EVENT_HANDLER_FAILED",
                              event_type=et, exception=type(e).__name__)
                    time.sleep(1)
                    ch.basic_nack(method.delivery_tag, requeue=True)  # quorum queue dead-letters after 5 deliveries

            ch.basic_consume(SUBSCRIPTION, on_msg)
            ch.start_consuming()
        except Exception as e:
            log_event("event.consumer_error", level=logging.ERROR, error_code="DEP_UNAVAILABLE", exception=type(e).__name__)
            time.sleep(5)


def _rabbit_replay(max_count: int) -> dict:
    import pika
    conn = pika.BlockingConnection(pika.URLParameters(RABBIT_URL))
    ch = conn.channel()
    replayed = dropped = 0
    for _ in range(max_count):
        method, props, body = ch.basic_get(SUBSCRIPTION + ".dlq")
        if method is None:
            break
        try:
            env_ = json.loads(body)
            if validate(env_):
                raise ValueError
            ch.basic_publish(EXCHANGE, env_["event_type"], body, properties=pika.BasicProperties(
                message_id=env_["event_id"], delivery_mode=2, headers={"event_type": env_["event_type"]}))
            replayed += 1
        except Exception:
            dropped += 1
        ch.basic_ack(method.delivery_tag)
    conn.close()
    return {"replayed": replayed, "discarded_invalid": dropped}


def replay_dead_letters(max_count: int = 50) -> dict:
    if BROKER == "rabbitmq":
        return _rabbit_replay(max_count)
    """Re-drive valid dead-lettered messages back to the topic; malformed ones stay in failed_work."""
    from azure.servicebus import ServiceBusClient, ServiceBusMessage, ServiceBusSubQueue
    replayed = dropped = 0
    with ServiceBusClient.from_connection_string(SB_CS) as client:
        with client.get_subscription_receiver(TOPIC, SUBSCRIPTION, sub_queue=ServiceBusSubQueue.DEAD_LETTER,
                                              max_wait_time=3) as dlq, client.get_topic_sender(TOPIC) as sender:
            for msg in dlq.receive_messages(max_message_count=max_count, max_wait_time=3):
                body = str(msg)
                try:
                    env_ = json.loads(body)
                    if validate(env_):
                        raise ValueError
                    sender.send_messages(ServiceBusMessage(body, message_id=env_["event_id"] + "-r",
                                                           application_properties={"event_type": env_["event_type"]}))
                    replayed += 1
                except Exception:
                    dropped += 1
                dlq.complete_message(msg)
    return {"replayed": replayed, "discarded_invalid": dropped}


def start_background(consume: bool = True, relay: bool = True):
    if relay:
        threading.Thread(target=_relay_loop, daemon=True, name="outbox-relay").start()
    if consume and SUBSCRIPTION and _handlers:
        if BROKER == "rabbitmq":
            threading.Thread(target=_rabbit_consume_loop, daemon=True, name="rabbit-consumer").start()
        elif BROKER == "servicebus":
            threading.Thread(target=_consume_loop, daemon=True, name="sb-consumer").start()


def dispatch_local():
    """memory broker (tests): deliver everything published so far to this process's handlers."""
    while _local_bus:
        env_ = _local_bus.pop(0)
        handle_envelope(env_)
