"""Drill 5: publish a malformed event to the broker -> consumer dead-letters it, alert fires.
Usage: docker compose exec notification python /app/scripts_publish_malformed.py  (or run locally with RABBITMQ_URL)"""
import os
import sys

import pika

url = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/%2F")
n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
ch = pika.BlockingConnection(pika.URLParameters(url)).channel()
for i in range(n):
    ch.basic_publish("hospital-events", "LabOrdered", b'{"event_type": "LabOrdered", "broken": true',
                     properties=pika.BasicProperties(message_id=f"malformed-{i}", headers={"event_type": "LabOrdered"}))
print(f"published {n} malformed LabOrdered events")
