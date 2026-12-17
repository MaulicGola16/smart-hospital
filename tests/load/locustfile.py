"""Load test (Phase 17): booking search + booking + check-in against the gateway.
Run: locust -f tests/load/locustfile.py --host http://localhost:8080 -u 50 -r 10 -t 3m --headless --csv tests/load/result"""
import random
from datetime import date, timedelta

from locust import HttpUser, between, task

DEPTS = ["dermatology", "cardiology", "general-medicine", "orthopaedics", "paediatrics", "ent"]


class Receptionist(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        r = self.client.post("/v1/auth/login", json={"username": "reception1", "password": "Passw0rd!"})
        self.h = {"authorization": "Bearer " + r.json()["access_token"]}

    @task(5)
    def search(self):
        d = (date.today() + timedelta(days=random.randint(1, 6))).isoformat()
        self.client.get(f"/v1/appointments/available?department={random.choice(DEPTS)}&date={d}",
                        name="/v1/appointments/available")

    @task(2)
    def book(self):
        d = (date.today() + timedelta(days=random.randint(1, 6))).isoformat()
        slots = self.client.get(f"/v1/appointments/available?department={random.choice(DEPTS)}&date={d}",
                                name="/v1/appointments/available").json()
        if slots:
            s = random.choice(slots)
            with self.client.post("/v1/appointments", json={"patient_id": f"P-{random.randint(1001, 1020)}",
                                                            "slot_id": s["slot_id"]}, headers=self.h,
                                  name="POST /v1/appointments", catch_response=True) as r:
                if r.status_code in (201, 409):
                    r.success()
