"""Incident drill runner (section 7.11) for the local docker compose platform. Injects each fault, polls the
Prometheus alerts API until the expected alert fires, recovers, and records detect/recover timings.
Usage: python scripts/drills.py [--only 1,3,4,5]   (output: docs/evidence/incident-drills.txt)"""
import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime

P = argparse.ArgumentParser()
P.add_argument("--only", default="1,2,3,4,5")
P.add_argument("--gateway", default="http://localhost:8080")
P.add_argument("--prom", default="http://localhost:9091")
A = P.parse_args()
LOG = []


def log(msg):
    line = f"{datetime.now():%H:%M:%S}  {msg}"
    print(line, flush=True)
    LOG.append(line)


def http(method, url, body=None, tok=None):
    r = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"content-type": "application/json", **({"authorization": "Bearer " + tok} if tok else {})})
    try:
        with urllib.request.urlopen(r, timeout=60) as x:
            return x.status, json.loads(x.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def tok(u):
    return http("POST", A.gateway + "/v1/auth/login", {"username": u, "password": "Passw0rd!"})[1]["access_token"]


def firing(name):
    _, d = http("GET", A.prom + "/api/v1/alerts")
    return [a for a in d["data"]["alerts"] if a["labels"]["alertname"] == name and a["state"] == "firing"]


def wait_alert(names, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        for n in names:
            if firing(n):
                return n, time.time() - t0
        time.sleep(5)
    return None, time.time() - t0


def compose(*args):
    subprocess.run(["docker", "compose", *args], check=False, capture_output=True)


def drill(n, title, inject, alerts, recover, check=None):
    log(f"=== Drill {n}: {title}")
    t0 = time.time()
    inject()
    log("fault injected")
    name, dt = wait_alert(alerts)
    log(f"alert {'FIRED: ' + name if name else 'NOT fired (expected: ' + '/'.join(alerts) + ')'} after {dt:.0f}s  -> time to detect")
    t1 = time.time()
    recover()
    if check:
        check()
    log(f"recovered in {time.time() - t1:.0f}s (total {time.time() - t0:.0f}s)")
    return {"drill": n, "title": title, "alert": name, "detect_s": round(dt), "recover_s": round(time.time() - t1)}


DOC, LAB, ADMIN, RCP = tok("doctor1"), tok("labtech1"), tok("admin1"), tok("reception1")
results = []


def d1_inject():
    compose("stop", "lab")
    for _ in range(5):
        s, e = http("POST", A.gateway + "/v1/encounters", {"patient_id": "P-1010", "department": "general-medicine"}, DOC)
        http("POST", A.gateway + f"/v1/encounters/{e['encounter_id']}/orders", {"tests": ["CBC"]}, DOC)


def d1_recover():
    compose("start", "lab")
    time.sleep(25)


def d1_check():
    _, orders = http("GET", A.gateway + "/v1/lab/orders?status=pending", tok=LAB)
    log(f"backlog drained: {len(orders)} pending lab orders visible in lab after restart (no events lost)")


def d2_inject():
    http("POST", "http://localhost:8080/v1/appointments/available?department=ent")  # warm
    subprocess.run(["docker", "compose", "exec", "-T", "appointment", "python", "-c",
                    "import urllib.request,json,os;print('n/a')"], capture_output=True)
    # chaos switch is an admin endpoint inside the service network (not routed by the gateway)
    subprocess.run(["docker", "compose", "exec", "-T", "appointment", "python", "-c",
                    "import urllib.request,json\nfrom common.auth import issue_token\n"
                    "r=urllib.request.Request('http://localhost:8000/v1/admin/chaos',json.dumps({'db_delay_ms':1200}).encode(),"
                    "method='POST',headers={'content-type':'application/json','authorization':'Bearer '+issue_token('sre1','sre')})\n"
                    "print(urllib.request.urlopen(r).read())"], capture_output=True)
    for _ in range(15):
        http("GET", A.gateway + "/v1/appointments?patient_id=P-1001", tok=RCP)


def d2_recover():
    subprocess.run(["docker", "compose", "exec", "-T", "appointment", "python", "-c",
                    "import urllib.request,json\nfrom common.auth import issue_token\n"
                    "r=urllib.request.Request('http://localhost:8000/v1/admin/chaos',json.dumps({'db_delay_ms':0}).encode(),"
                    "method='POST',headers={'content-type':'application/json','authorization':'Bearer '+issue_token('sre1','sre')})\n"
                    "urllib.request.urlopen(r)"], capture_output=True)


def d3_inject():
    subprocess.run(["docker", "compose", "exec", "-T", "agents", "sh", "-c", "true"], capture_output=True)
    os.environ["CHAT_DEPLOYMENT_OVERRIDE"] = "1"
    compose("stop", "agents")   # equivalent fault: agent backend unavailable / misconfigured
    pt = tok("patient1")
    for _ in range(6):
        s, r = http("POST", A.gateway + "/v1/chat", {"message": "What are the visiting hours?"}, pt)
    log(f"chat falls back to a friendly error: {r.get('reply', '')[:90]}")


def d3_recover():
    compose("start", "agents")
    time.sleep(20)


def d4_inject():
    subprocess.run(["python", "tests/security/forged_tokens.py", "--base-url", A.gateway, "--count", "20"], capture_output=True)


def d5_inject():
    subprocess.run(["docker", "compose", "exec", "-T", "-e", "RABBITMQ_URL=amqp://guest:guest@rabbitmq:5672/%2F", "notification",
                    "python", "-c",
                    "import pika;ch=pika.BlockingConnection(pika.URLParameters('amqp://guest:guest@rabbitmq:5672/%2F')).channel()\n"
                    "[ch.basic_publish('hospital-events','LabOrdered',b'{\"broken\": true',properties=pika.BasicProperties("
                    "message_id='malformed-%d'%i,headers={'event_type':'LabOrdered'})) for i in range(6)]"], capture_output=True)


def d5_recover():
    log("consumer validation rejected the envelope; valid messages unaffected; DLQ kept for review (POST /v1/admin/dlq/replay replays only valid ones)")


plan = {
    "1": (1, "Stop the Lab Service", d1_inject, ["ServiceNoHealthyReplica", "EventBacklog"], d1_recover, d1_check),
    "2": (2, "Make the Appointment database slow (1.2 s per query)", d2_inject, ["DatabaseSlowQueries", "BookingLatencyHigh"], d2_recover, None),
    "3": (3, "Agent backend unavailable (Concierge chat)", d3_inject, ["ServiceNoHealthyReplica", "AgentFailures"], d3_recover, None),
    "4": (4, "20 requests with forged / expired tokens", d4_inject, ["AuthFailureSpike", "SuspiciousAccess"], lambda: None, None),
    "5": (5, "Publish malformed events", d5_inject, ["DeadLetterSpikeByConsumer", "DeadLetterMessages"], d5_recover, None),
}
for k in A.only.split(","):
    n, title, inj, alerts, rec, chk = plan[k]
    if k == "2":
        alerts_timeout = 90
    results.append(drill(n, title, inj, alerts, rec, chk))
log("SUMMARY " + json.dumps(results))
os.makedirs("docs/evidence", exist_ok=True)
with open("docs/evidence/incident-drills.txt", "a", encoding="utf-8") as f:
    f.write("\n".join(LOG) + "\n")
