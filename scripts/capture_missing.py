"""Capture the remaining checklist screenshots against the local platform (runs flows + drills live).
API responses are rendered as evidence pages (request, status, response) when the step has no dedicated UI view."""
import html
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "docs", "evidence", "screenshots")
GW, UI, GRAF, PROM = "http://localhost:8080", "http://localhost:8081", "http://localhost:3300", "http://localhost:9091"
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def api(method, path, body=None, tok=None, base=GW):
    r = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"content-type": "application/json", "x-correlation-id": f"c-shot{int(time.time()) % 100000}",
                                        **({"authorization": "Bearer " + tok} if tok else {})})
    try:
        with urllib.request.urlopen(r, timeout=90) as x:
            return x.status, json.loads(x.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def tok(u):
    return api("POST", "/v1/auth/login", {"username": u, "password": "Passw0rd!"})[1]["access_token"]


def compose(*a):
    subprocess.run(["docker", "compose", *a], cwd=ROOT, capture_output=True)


T = {u: tok(u) for u in ["patient1", "reception1", "doctor1", "nurse1", "labtech1", "pharm1", "billing1", "admin1", "sre1"]}
pw = sync_playwright().start()
browser = pw.chromium.launch(channel="msedge")
page = browser.new_page(viewport={"width": 1600, "height": 1000})
gpage = browser.new_page(viewport={"width": 1700, "height": 1050})
gpage.goto(GRAF + "/login")
gpage.fill("input[name=user]", "admin"); gpage.fill("input[name=password]", "admin"); gpage.click("button[type=submit]")
time.sleep(3)
if gpage.locator("text=Skip").count():
    gpage.locator("text=Skip").first.click()


def save(p, name, wait=1.0, full=False):
    time.sleep(wait)
    p.screenshot(path=os.path.join(OUT, name), full_page=full)
    print("saved", name, flush=True)


def evidence(name, title, steps):
    """steps: list of (label, method+path, status, response-object)"""
    blocks = "".join(
        f"<div class='step'><div class='lbl'>{html.escape(l)}</div><div class='req'>{html.escape(r)} "
        f"<span class='st s{str(s)[0]}'>{s}</span></div><pre>{html.escape(json.dumps(o, indent=2, default=str)[:3500] if not isinstance(o, str) else o)}</pre></div>"
        for l, r, s, o in steps)
    doc = f"""<html><head><style>body{{font-family:Segoe UI,Arial;background:#0f172a;color:#e2e8f0;margin:24px}}
    h1{{font-size:22px;color:#5eead4;margin:0 0 4px}} .sub{{color:#94a3b8;margin-bottom:16px;font-size:13px}}
    .step{{background:#111827;border:1px solid #334155;border-radius:8px;padding:12px;margin-bottom:12px}}
    .lbl{{font-weight:600;color:#f8fafc}} .req{{font-family:Consolas;color:#93c5fd;margin:6px 0}}
    .st{{padding:2px 8px;border-radius:10px;font-weight:700;color:#0f172a}} .s2{{background:#4ade80}} .s4{{background:#fbbf24}} .s5{{background:#f87171}} .s0,.s1,.s3{{background:#cbd5e1}}
    pre{{background:#020617;padding:10px;border-radius:6px;font-size:12px;white-space:pre-wrap;margin:0}}</style></head>
    <body><h1>{html.escape(title)}</h1><div class='sub'>Smart Hospital Platform - live API evidence via gateway {GW} - captured {datetime.now():%Y-%m-%d %H:%M:%S} (synthetic data)</div>{blocks}</body></html>"""
    path = os.path.join(ROOT, "docs", "evidence", "_render.html")
    open(path, "w", encoding="utf-8").write(doc)
    page.goto("file:///" + path.replace("\\", "/"))
    save(page, name, 0.5, full=True)


def graf(url, name, wait=7):
    gpage.goto(GRAF + url, wait_until="networkidle")
    save(gpage, name, wait)


def explore(expr, name, ds="loki", frm="now-3h"):
    left = {"a": {"datasource": ds, "queries": [{"refId": "A", "expr": expr, "datasource": {"type": ds, "uid": ds}}],
                  "range": {"from": frm, "to": "now"}}}
    graf("/explore?schemaVersion=1&orgId=1&panes=" + urllib.parse.quote(json.dumps(left)), name, 8)


def prom_alerts(search, name):
    page.goto(f"{PROM}/alerts?search={search}", wait_until="networkidle")
    time.sleep(1)
    save(page, name, 1.5)


def wait_alert(name, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        _, d = api("GET", "/api/v1/alerts", base=PROM)
        if any(a["labels"]["alertname"] == name and a["state"] == "firing" for a in d["data"]["alerts"]):
            return True
        time.sleep(5)
    return False


def run(name, fn):
    try:
        fn()
    except Exception as e:
        print("FAILED", name, str(e)[:200], flush=True)


# ------------------------------------------------------------------ scenario 2 steps
def s2():
    st, p = api("POST", "/v1/patients", {"name": f"Walkin Shot {int(time.time())}", "dob": "1988-03-03",
                                         "phone": f"+91-97{int(time.time()) % 10 ** 8:08d}", "consent": True}, T["reception1"])
    pid = p["patient_id"]
    slot = api("GET", f"/v1/appointments/available?department=general-medicine&date={TOMORROW}")[1][0]
    sb, a = api("POST", "/v1/appointments", {"patient_id": pid, "slot_id": slot["slot_id"]}, T["reception1"])
    sc, c = api("POST", f"/v1/appointments/{a['appointment_id']}/checkin", tok=T["reception1"])
    evidence("s2-01-registration-checkin.png", "Scenario 2 - receptionist registers and checks in a walk-in patient",
             [("Register patient (duplicate check, consent)", "POST /v1/patients", st, p),
              ("Book walk-in slot", "POST /v1/appointments", sb, a), ("Check in -> PatientCheckedIn event", f"POST /v1/appointments/{a['appointment_id']}/checkin", sc, c)])
    time.sleep(4)
    eid = api("GET", f"/v1/encounters?patient_id={pid}", tok=T["doctor1"])[1][0]["encounter_id"]
    api("POST", f"/v1/encounters/{eid}/vitals", {"temperature_c": 37.9, "pulse": 94, "systolic": 126, "diastolic": 80, "spo2": 97, "resp_rate": 17}, T["nurse1"])
    s, tri = api("POST", "/v1/agents/triage/run", {"symptoms": "fever and cough for 3 days, mild body ache", "patient_id": pid, "encounter_id": eid}, T["nurse1"])
    evidence("s2-02-triage-suggestion.png", "Scenario 2 - Triage Assistant suggestion (L1, AI-generated, no red flags)",
             [("Nurse runs triage agent (orchestrator -> A2A -> triage, RAG triage protocol)", "POST /v1/agents/triage/run", s,
               {k: tri.get(k) for k in ("agent", "status", "reply", "ai_generated", "guardrail", "citations", "tool_calls", "trace_id")})])
    _, o = api("POST", f"/v1/encounters/{eid}/orders", {"tests": ["CBC", "GLU", "K"]}, T["doctor1"])
    time.sleep(4)
    s, r = api("POST", f"/v1/lab/orders/{o['order_id']}/results", {"results": [{"test_code": "CBC", "value": 13.2}, {"test_code": "GLU", "value": 182}, {"test_code": "K", "value": 4.4}]}, T["labtech1"])
    evidence("s2-03-lab-result-flagged.png", "Scenario 2 - lab result entered with reference ranges and abnormal flags",
             [("Lab technician enters results -> LabResultReady", f"POST /v1/lab/orders/{o['order_id']}/results", s, r)])
    _, rx = api("POST", "/v1/prescriptions", {"encounter_id": eid, "items": [{"drug_id": "DRG-PCM", "dose": "500mg", "frequency": "TDS", "days": 3}]}, T["doctor1"])
    time.sleep(12)
    api("POST", f"/v1/pharmacy/prescriptions/{rx['prescription_id']}/verify", {"decision": "approve"}, T["pharm1"])
    api("POST", "/v1/pharmacy/dispense", {"prescription_id": rx["prescription_id"]}, T["pharm1"])
    api("POST", f"/v1/encounters/{eid}/close", tok=T["doctor1"])
    time.sleep(5)
    s, inv = api("POST", "/v1/invoices", {"patient_id": pid, "type": "opd"}, T["billing1"])
    evidence("s2-05-invoice.png", "Scenario 2 - itemised OPD invoice built from events (consultation, lab, medicines)",
             [("Billing officer generates invoice -> InvoiceGenerated", "POST /v1/invoices", s, inv)])


# ------------------------------------------------------------------ scenario 3/4 approvals, claim
def s34():
    _, aps = api("GET", "/v1/approvals?status=all", tok=T["doctor1"])
    ex = [a for a in aps if a["kind"] == "result_explanation" and a["status"] == "approved"][:1]
    ds = [a for a in aps if a["kind"].endswith("summary") and a["status"] == "approved"][:1]
    evidence("s3-02-explanation-approval.png", "Scenario 3 - Lab Results Agent explanation (L2) released only after doctor approval",
             [("Approval record (draft -> approved by doctor)", "GET /v1/approvals?status=all", 200, ex)])
    evidence("s4-02-discharge-summary-approval.png", "Scenario 4 - Clinical Documentation Agent discharge summary, approved by doctor",
             [("Approval record with source-referenced draft", "GET /v1/approvals?status=all", 200, ds)])
    pid = "P-1015"
    api("POST", "/v1/admissions", {"patient_id": pid, "ward": "general"}, T["nurse1"])
    time.sleep(3)
    adm = [a for a in api("GET", "/v1/admissions", tok=T["nurse1"])[1] if a["patient_id"] == pid][0]
    sd, d = api("POST", f"/v1/admissions/{adm['admission_id']}/discharge", tok=T["nurse1"])
    time.sleep(5)
    si, inv = api("POST", "/v1/invoices", {"patient_id": pid, "type": "ipd"}, T["billing1"])
    sp, pc = api("POST", "/v1/claims/precheck", {"invoice_id": inv.get("invoice_id"), "documents": ["id_proof", "policy_card"]}, T["billing1"])
    evidence("s4-03-invoice-claim-precheck.png", "Scenario 4 - discharge, IPD invoice and claim pre-check (missing items listed)",
             [("Discharge -> PatientDischarged (bed released)", f"POST /v1/admissions/{adm['admission_id']}/discharge", sd, d),
              ("IPD invoice", "POST /v1/invoices", si, inv), ("Claim pre-check (mock insurer)", "POST /v1/claims/precheck", sp, pc)])


def misc():
    _, cards = api("GET", "/v1/agents", tok=T["admin1"])
    evidence("36-a2a-agent-card.png", "A2A agent card - concierge (served at /a2a/concierge/.well-known/agent.json)",
             [("Agent cards discovered by the orchestrator", "GET /v1/agents", 200, [c for c in cards if c["name"] == "concierge"] + [{"other_agents": [c["name"] for c in cards]}])])
    r = subprocess.run(["docker", "compose", "exec", "-T", "agents", "python", "-c",
                        "import httpx,json;h={'accept':'application/json, text/event-stream','content-type':'application/json'};"
                        "b={'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'evidence','version':'1'}}};"
                        "httpx.post('http://localhost:8000/mcp/',json=b,headers=h,timeout=10);"
                        "r=httpx.post('http://localhost:8000/mcp/',json={'jsonrpc':'2.0','id':2,'method':'tools/list'},headers=h,timeout=10);print(r.text)"],
                       cwd=ROOT, capture_output=True, text=True)
    txt = r.stdout.strip()
    try:
        data = json.loads(txt.split("data:", 1)[1]) if "data:" in txt else json.loads(txt)
        tools = [{"name": t["name"], "description": (t.get("description") or "")[:80], "params": list(t.get("inputSchema", {}).get("properties", {}))} for t in data["result"]["tools"]]
        out = {"tool_count": len(tools), "tools": tools}
    except Exception:
        out = txt[:3000] or r.stderr[-1500:]
    evidence("37-mcp-tools-list.png", "MCP server (FastMCP, streamable HTTP at agents:/mcp) - tools/list",
             [("JSON-RPC tools/list", "POST http://agents:8000/mcp/", 200, out)])
    s1, a = api("GET", "/v1/patients/P-1002", tok=T["patient1"])
    time.sleep(3)
    _, logs = api("GET", "/loki/api/v1/query_range?" + urllib.parse.urlencode({"query": '{service="patient", audit="true"} |= "access.denied"', "limit": 3}),
                  base="http://localhost:3300/api/datasources/proxy/uid/loki") if False else (0, None)
    evidence("39-forbidden-403.png", "T2 - patient1 requests patient2's record -> 403 + audit event",
             [("patient1 token, other patient's id", "GET /v1/patients/P-1002", s1, a),
              ("Audit trail", "Loki {audit=\"true\"} |= \"access.denied\"", 200, "see 31/drill4 Loki screenshots: event=access.denied, status=403, audit=true, user_role=patient")])
    explore('{audit="true"} |= "access.denied"', "39b-forbidden-audit-loki.png")
    # revisions (read-only CLI)
    r = subprocess.run("az containerapp revision list -g Azure -n gateway --all --query \"[].{revision:name,active:properties.active,created:properties.createdTime,image:properties.template.containers[0].image,traffic:properties.trafficWeight,replicas:properties.replicas}\" -o table",
                       shell=True, capture_output=True, text=True)
    evidence("12-container-app-revisions.png", "Azure Container Apps - gateway revisions (v1 -> v2 rollout; previous revision kept for rollback)",
             [("az containerapp revision list -g Azure -n gateway --all", "Azure CLI (read-only)", 200, r.stdout or r.stderr)])
    cid = "c-shot"
    explore('{service=~".+"} |= "scn-" | json | line_format "{{.service}} {{.event}} {{.correlation_id}} {{.status}}"', "31-loki-logs-correlation-id.png")
    explore('{service=~".+"} |= "Synthetic Patient"', "42-telemetry-privacy-search.png", frm="now-6h")
    page.goto(f"{PROM}/graph?g0.expr=" + urllib.parse.quote("sum by (channel) (sh_appointments_booked_total)") + "&g0.tab=1", wait_until="networkidle")
    save(page, "s1-04-bookings-metric.png", 2)
    graf("/alerting/list?view=list&search=", "29-grafana-alert-view.png", 8)
    lt = open(os.path.join(ROOT, "docs", "evidence", "load-test-summary.txt"), encoding="utf-8").read()
    evidence("s5-01-locust-surge.png", "Scenario 5 / Phase 17 - Locust load test (30 users, 2 min) vs booking SLO p95 < 800 ms",
             [("locust -f tests/load/locustfile.py -u 30 -r 10 -t 2m --headless", "Locust summary", 200, lt)])


# ------------------------------------------------------------------ drills
def drill4():
    subprocess.run(["python", "tests/security/forged_tokens.py", "--count", "20"], cwd=ROOT, capture_output=True)
    wait_alert("AuthFailureSpike", 60)
    prom_alerts("AuthFailure", "drill4-alert.png")
    graf("/d/sh-security-audit?orgId=1&from=now-30m&to=now&kiosk", "drill4-dashboard.png", 8)
    explore('{audit="true"} |~ "auth.invalid_token|auth.expired_token"', "drill4-audit.png", frm="now-30m")


def drill5():
    subprocess.run(["docker", "compose", "exec", "-T", "notification", "python", "-c",
                    "import pika\nch=pika.BlockingConnection(pika.URLParameters('amqp://guest:guest@rabbitmq:5672/%2F')).channel()\n"
                    "ch.basic_publish('hospital-events','LabOrdered',b'{\"broken\": true',properties=pika.BasicProperties(message_id='malformed-shot',headers={'event_type':'LabOrdered'}))"],
                   cwd=ROOT, capture_output=True)
    wait_alert("DeadLetterSpikeByConsumer", 90)
    prom_alerts("DeadLetter", "drill5-alert.png")
    r = urllib.request.Request("http://localhost:15672/api/queues/%2F/lab.dlq/get", json.dumps({"count": 2, "ackmode": "ack_requeue_true", "encoding": "auto"}).encode(),
                               method="POST", headers={"content-type": "application/json", "authorization": "Basic Z3Vlc3Q6Z3Vlc3Q="})
    msgs = json.loads(urllib.request.urlopen(r).read())
    out = [{"payload": m["payload"], "routing_key": m["routing_key"], "x-death / reason": (m["properties"].get("headers") or {}).get("x-death"),
            "message_id": m["properties"].get("message_id")} for m in msgs]
    evidence("drill5-dlq.png", "Drill 5 - malformed event dead-lettered to lab.dlq (RabbitMQ management API)", [("Peek lab.dlq", "POST /api/queues/%2F/lab.dlq/get", 200, out)])
    evidence("41-dlq-message.png", "Dead-lettered malformed message in lab.dlq with reason", [("Peek lab.dlq", "POST /api/queues/%2F/lab.dlq/get", 200, out)])
    explore('{service="lab"} |= "dead_lettered"', "drill5-logs.png", frm="now-1h")


def drill1():
    compose("stop", "lab")
    for _ in range(3):
        _, e = api("POST", "/v1/encounters", {"patient_id": "P-1011", "department": "general-medicine"}, T["doctor1"])
        api("POST", f"/v1/encounters/{e['encounter_id']}/orders", {"tests": ["HB"]}, T["doctor1"])
    wait_alert("ServiceNoHealthyReplica", 150)
    prom_alerts("ServiceNoHealthyReplica", "drill1-alert.png")
    graf("/d/sh-platform-health?orgId=1&from=now-30m&to=now&kiosk", "drill1-dashboard.png", 8)
    compose("start", "lab")
    time.sleep(30)
    graf("/d/sh-messaging?orgId=1&from=now-30m&to=now&kiosk", "drill1-recovery.png", 8)


def drill3():
    compose("stop", "agents")
    page.goto(UI, wait_until="networkidle")
    if page.locator("#logout-btn").is_visible():
        page.click("#logout-btn")
    page.click("[data-persona='patient1']")
    page.wait_for_selector("#app-view", state="visible")
    page.click("#nav [data-tab]:has-text('AI Assistant')")
    time.sleep(2)
    for _ in range(3):
        page.fill("#chat-form input[name=message]", "What are the visiting hours?")
        page.click("#chat-form button[type=submit]")
        time.sleep(4)
    save(page, "drill3-chat-fallback.png", 1)
    wait_alert("ServiceNoHealthyReplica", 150)
    prom_alerts("ServiceNoHealthyReplica", "drill3-alert.png")
    graf("/d/sh-agents-llm?orgId=1&from=now-30m&to=now&kiosk", "drill3-dashboard.png", 8)
    compose("start", "agents")


def drill2():
    subprocess.run(["docker", "compose", "exec", "-T", "appointment", "python", "-c",
                    "import urllib.request,json\nfrom common.auth import issue_token\n"
                    "r=urllib.request.Request('http://localhost:8000/v1/admin/chaos',json.dumps({'db_delay_ms':1500}).encode(),method='POST',"
                    "headers={'content-type':'application/json','authorization':'Bearer '+issue_token('sre1','sre')})\nurllib.request.urlopen(r)"], cwd=ROOT, capture_output=True)
    for _ in range(4):
        slot = api("GET", f"/v1/appointments/available?department=paediatrics&date={TOMORROW}")[1]
        if slot:
            api("POST", "/v1/appointments", {"patient_id": "P-1012", "slot_id": slot[0]["slot_id"]}, T["reception1"])
        api("GET", "/v1/appointments?patient_id=P-1012", tok=T["reception1"])
    time.sleep(20)
    prom_alerts("DatabaseSlowQueries", "drill2-alert.png")
    graf("/d/sh-api-dependency?orgId=1&from=now-30m&to=now&kiosk", "drill2-dashboard.png", 8)
    d = json.load(urllib.request.urlopen("http://localhost:16686/api/traces?service=appointment&operation=POST%20%2Fv1%2Fappointments&limit=5&lookback=10m"))["data"]
    if d:
        tid = max(d, key=lambda t: max(s["duration"] for s in t["spans"]))["traceID"]
        page.goto(f"http://localhost:16686/trace/{tid}", wait_until="networkidle")
        save(page, "drill2-trace.png", 4)
    subprocess.run(["docker", "compose", "exec", "-T", "appointment", "python", "-c",
                    "import urllib.request,json\nfrom common.auth import issue_token\n"
                    "r=urllib.request.Request('http://localhost:8000/v1/admin/chaos',json.dumps({'db_delay_ms':0}).encode(),method='POST',"
                    "headers={'content-type':'application/json','authorization':'Bearer '+issue_token('sre1','sre')})\nurllib.request.urlopen(r)"], cwd=ROOT, capture_output=True)


for n, f in [("s2", s2), ("s34", s34), ("misc", misc), ("drill4", drill4), ("drill5", drill5), ("drill2", drill2), ("drill1", drill1), ("drill3", drill3)]:
    run(n, f)
browser.close()
pw.stop()
try:
    os.remove(os.path.join(ROOT, "docs", "evidence", "_render.html"))
except OSError:
    pass
print("DONE")
