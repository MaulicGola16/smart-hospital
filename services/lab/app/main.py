"""Lab service: consumes LabOrdered, result entry with reference ranges, abnormal/critical flags.
Publishes LabResultReady and CriticalLabValueDetected (raised synchronously with result entry)."""
import threading
import time
from datetime import datetime, timezone

from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Column, DateTime, Float, Integer, String

from common import db
from common.app import create_app, run
from common.auth import record_restricted_access, require_role
from common.errors import AppError, NotFound
from common.events import on, publish
from common.logging import event
from common.metrics import L, lab_critical, lab_critical_unacked, lab_turnaround
from common.pseudo import patient_ref

# synthetic reference ranges: code -> (name, unit, low, high, critical_low, critical_high, group)
RANGES = {
    "HB": ("Haemoglobin", "g/dL", 12.0, 17.0, 7.0, 20.0, "haematology"),
    "CBC": ("WBC count", "x10^9/L", 4.0, 11.0, 2.0, 30.0, "haematology"),
    "K": ("Potassium", "mmol/L", 3.5, 5.1, 2.8, 6.2, "biochemistry"),
    "GLU": ("Glucose", "mg/dL", 70, 140, 40, 450, "biochemistry"),
    "TROP": ("Troponin I", "ng/mL", 0, 0.04, None, 0.5, "cardiac"),
    "CREAT": ("Creatinine", "mg/dL", 0.6, 1.3, None, 4.0, "biochemistry"),
    "PLT": ("Platelets", "x10^9/L", 150, 400, 50, 1000, "haematology"),
}
CRITICAL_TARGET_S = 60


class LabOrder(db.Base):
    __tablename__ = "orders"
    order_id = Column(String(16), primary_key=True)
    encounter_id = Column(String(16))
    patient_id = Column(String(16), index=True)
    ordered_by = Column(String(32))
    tests = Column(JSON)
    status = Column(String(16), default="pending")
    created_at = Column(DateTime(timezone=True), default=db.now)
    resulted_at = Column(DateTime(timezone=True), nullable=True)


class Result(db.Base):
    __tablename__ = "results"
    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(16), index=True)
    test_code = Column(String(16))
    value = Column(Float)
    flag = Column(String(10))


class Critical(db.Base):
    __tablename__ = "critical_alerts"
    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(String(16))
    patient_id = Column(String(16))
    doctor = Column(String(32))
    test_code = Column(String(16))
    value = Column(Float)
    status = Column(String(16), default="sent")   # sent, acknowledged, late
    created_at = Column(DateTime(timezone=True), default=db.now)
    acked_at = Column(DateTime(timezone=True), nullable=True)


app = create_app("lab-service")


def tz(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def flag(code, value):
    r = RANGES.get(code)
    if not r:
        return "unknown"
    _, _, lo, hi, clo, chi, _ = r
    if (clo is not None and value < clo) or (chi is not None and value > chi):
        return "critical"
    if value < lo or value > hi:
        return "abnormal"
    return "normal"


@on("LabOrdered")
def on_ordered(s, env):
    d = env["data"]
    if not s.get(LabOrder, d["order_id"]):
        s.add(LabOrder(order_id=d["order_id"], encounter_id=d.get("encounter_id"), patient_id=d.get("patient_id"),
                       ordered_by=d.get("ordered_by"), tests=d.get("tests", [])))


def order_out(o: LabOrder, s):
    return {"order_id": o.order_id, "patient_ref": patient_ref(o.patient_id), "patient_id": o.patient_id,
            "encounter_id": o.encounter_id, "tests": o.tests, "status": o.status, "created_at": o.created_at,
            "resulted_at": o.resulted_at,
            "results": [{"test_code": r.test_code, "name": RANGES.get(r.test_code, (r.test_code,))[0],
                         "value": r.value, "flag": r.flag,
                         "range": list(RANGES[r.test_code][2:4]) if r.test_code in RANGES else None}
                        for r in s.query(Result).filter(Result.order_id == o.order_id)]}


@app.get("/v1/lab/reference-ranges", tags=["lab"])
def ranges():
    return {k: {"name": v[0], "unit": v[1], "low": v[2], "high": v[3], "critical_low": v[4], "critical_high": v[5],
                "group": v[6]} for k, v in RANGES.items()}


@app.get("/v1/lab/orders", tags=["lab"])
def orders(status: str | None = None, patient_id: str | None = None, s=Depends(db.get_db),
           u=Depends(require_role("lab_technician", "doctor", "nurse", "patient"))):
    q = s.query(LabOrder)
    if u.role == "patient":
        patient_id, status = u.patient_id, "resulted"
    if status and status != "all":
        q = q.filter(LabOrder.status == status)
    if patient_id:
        q = q.filter(LabOrder.patient_id == patient_id)
    return [order_out(o, s) for o in q.order_by(LabOrder.created_at.desc()).limit(50)]


@app.get("/v1/lab/orders/{oid}", tags=["lab"])
def get_order(oid: str, s=Depends(db.get_db), u=Depends(require_role("lab_technician", "doctor", "nurse"))):
    o = s.get(LabOrder, oid)
    if not o:
        raise NotFound("lab order")
    record_restricted_access(u, "lab.read", o.patient_id)
    return order_out(o, s)


class ResultItem(BaseModel):
    test_code: str
    value: float


class ResultsIn(BaseModel):
    results: list[ResultItem] = Field(min_length=1)


@app.post("/v1/lab/orders/{oid}/results", tags=["lab"])
def enter_results(oid: str, body: ResultsIn, s=Depends(db.get_db), u=Depends(require_role("lab_technician"))):
    o = s.get(LabOrder, oid)
    if not o:
        raise NotFound("lab order")
    if o.status == "resulted":
        raise AppError("VALIDATION_ERROR", "results already entered", 409)
    flags = []
    for r in body.results:
        f = flag(r.test_code, r.value)
        flags.append(f)
        s.add(Result(order_id=oid, test_code=r.test_code, value=r.value, flag=f))
        if f == "critical":
            s.add(Critical(order_id=oid, patient_id=o.patient_id, doctor=o.ordered_by, test_code=r.test_code,
                           value=r.value))
            publish(s, "CriticalLabValueDetected", {"order_id": oid, "test": r.test_code, "value": r.value,
                                                    "patient_id": o.patient_id, "doctor": o.ordered_by},
                    o.patient_id)
            lab_critical.labels(**L(status="sent")).inc()
            event("lab.critical_detected", level=30, patient_ref=patient_ref(o.patient_id))
    o.status, o.resulted_at = "resulted", db.now()
    abnormal = any(f in ("abnormal", "critical") for f in flags)
    publish(s, "LabResultReady", {"order_id": oid, "result_ref": "LR-" + oid.split("-", 1)[-1], "abnormal": abnormal,
                                  "critical": "critical" in flags, "patient_id": o.patient_id,
                                  "tests": [r.test_code for r in body.results]}, o.patient_id)
    s.commit()
    group = RANGES.get(body.results[0].test_code, ("",) * 6 + ("other",))[6]
    lab_turnaround.labels(**L(test_group=group)).observe((tz(o.resulted_at) - tz(o.created_at)).total_seconds())
    record_restricted_access(u, "lab.result.write", o.patient_id)
    return order_out(o, s)


@app.get("/v1/lab/critical", tags=["critical"])
def criticals(s=Depends(db.get_db), u=Depends(require_role("doctor", "lab_technician", "nurse", "administrator"))):
    return [{"id": c.id, "order_id": c.order_id, "patient_ref": patient_ref(c.patient_id), "test_code": c.test_code,
             "value": c.value, "status": c.status, "created_at": c.created_at, "acked_at": c.acked_at}
            for c in s.query(Critical).order_by(Critical.id.desc()).limit(50)]


@app.post("/v1/lab/critical/{cid}/ack", tags=["critical"])
def ack(cid: int, s=Depends(db.get_db), u=Depends(require_role("doctor"))):
    c = s.get(Critical, cid)
    if not c:
        raise NotFound("critical alert")
    c.acked_at = db.now()
    late = (tz(c.acked_at) - tz(c.created_at)).total_seconds() > CRITICAL_TARGET_S
    c.status = "late" if (late or c.status == "late") else "acknowledged"
    lab_critical.labels(**L(status="acknowledged")).inc()
    s.commit()
    event("lab.critical_acknowledged", audit=True, patient_ref=patient_ref(c.patient_id))
    return {"id": c.id, "status": c.status, "acked_at": c.acked_at}


def _watch_unacked():
    def loop():
        while True:
            try:
                with db.SessionLocal() as s:
                    for c in s.query(Critical).filter(Critical.status == "sent"):
                        if (datetime.now(timezone.utc) - tz(c.created_at)).total_seconds() > CRITICAL_TARGET_S:
                            c.status = "late"
                            lab_critical.labels(**L(status="late")).inc()
                    s.commit()
                    n = s.query(Critical).filter(Critical.acked_at.is_(None), Critical.status == "late").count()
                    lab_critical_unacked.labels(**L()).set(n)
            except Exception:
                pass
            time.sleep(10)
    threading.Thread(target=loop, daemon=True).start()


app.add_event_handler("startup", _watch_unacked)

if __name__ == "__main__":
    run("app.main:app")
