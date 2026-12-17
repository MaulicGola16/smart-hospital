"""Clinical Records (EMR): encounters, vitals, notes with amendment history, allergies, lab orders,
prescriptions and summary drafts. Opens an encounter on PatientCheckedIn."""
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Column, DateTime, Integer, String, Text

from common import db
from common.app import create_app, run
from common.auth import check_patient_scope, current_user, deny, record_restricted_access, require_role
from common.errors import AppError, NotFound
from common.events import on, publish
from common.metrics import L, opd_wait, prescriptions_issued
from common.pseudo import patient_ref

READ_ROLES = ("doctor", "nurse", "administrator", "patient", "service", "pharmacist")


class Encounter(db.Base):
    __tablename__ = "encounters"
    encounter_id = Column(String(16), primary_key=True)
    patient_id = Column(String(16), index=True)
    appointment_id = Column(String(16), nullable=True)
    department = Column(String(32), nullable=True)
    kind = Column(String(8), default="opd")
    status = Column(String(16), default="open")
    diagnosis = Column(String(200), nullable=True)
    checked_in_at = Column(DateTime(timezone=True), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=db.now)


class Vitals(db.Base):
    __tablename__ = "vitals"
    id = Column(Integer, primary_key=True, autoincrement=True)
    encounter_id = Column(String(16), index=True)
    data = Column(JSON)
    recorded_by = Column(String(32))
    at = Column(DateTime(timezone=True), default=db.now)


class Note(db.Base):
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True, autoincrement=True)
    encounter_id = Column(String(16), index=True)
    text = Column(Text)
    kind = Column(String(24), default="clinical")   # clinical | summary_draft | summary_approved
    author_role = Column(String(32))
    author = Column(String(32))
    version = Column(Integer, default=1)
    supersedes = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=db.now)


class Allergy(db.Base):
    __tablename__ = "allergies"
    id = Column(Integer, primary_key=True, autoincrement=True)
    patient_id = Column(String(16), index=True)
    substance = Column(String(64))
    reaction = Column(String(64))


class Order(db.Base):
    __tablename__ = "lab_orders"
    order_id = Column(String(16), primary_key=True)
    encounter_id = Column(String(16), index=True)
    patient_id = Column(String(16))
    tests = Column(JSON)
    status = Column(String(16), default="ordered")
    result_ref = Column(String(32), nullable=True)
    abnormal = Column(String(8), nullable=True)


class Prescription(db.Base):
    __tablename__ = "prescriptions"
    prescription_id = Column(String(16), primary_key=True)
    encounter_id = Column(String(16), index=True)
    patient_id = Column(String(16))
    items = Column(JSON)
    status = Column(String(16), default="issued")
    created_at = Column(DateTime(timezone=True), default=db.now)


app = create_app("emr-service")


@app.on_event("startup")
def seed():
    with db.SessionLocal() as s:
        if not s.query(Allergy).first():
            s.add(Allergy(patient_id="P-1001", substance="penicillin", reaction="rash"))
            s.add(Allergy(patient_id="P-1002", substance="aspirin", reaction="angioedema"))
            s.commit()


def _enc(s, eid, u, op):
    e = s.get(Encounter, eid)
    if not e:
        raise NotFound("encounter")
    check_patient_scope(u, e.patient_id, op)
    return e


def enc_out(s, e: Encounter, summary_only=False):
    notes = s.query(Note).filter(Note.encounter_id == e.encounter_id).order_by(Note.id).all()
    d = {"encounter_id": e.encounter_id, "patient_id": e.patient_id, "patient_ref": patient_ref(e.patient_id),
         "appointment_id": e.appointment_id, "department": e.department, "kind": e.kind, "status": e.status,
         "diagnosis": e.diagnosis, "created_at": e.created_at,
         "allergies": [{"substance": a.substance, "reaction": a.reaction}
                       for a in s.query(Allergy).filter(Allergy.patient_id == e.patient_id)]}
    if summary_only:
        d["summary"] = [n.text for n in notes if n.kind == "summary_approved"]
        return d
    d["vitals"] = [{"id": v.id, **(v.data or {}), "at": v.at}
                   for v in s.query(Vitals).filter(Vitals.encounter_id == e.encounter_id)]
    d["notes"] = [{"id": n.id, "text": n.text, "kind": n.kind, "author_role": n.author_role, "version": n.version,
                   "supersedes": n.supersedes, "created_at": n.created_at} for n in notes]
    d["orders"] = [{"order_id": o.order_id, "tests": o.tests, "status": o.status, "abnormal": o.abnormal}
                   for o in s.query(Order).filter(Order.encounter_id == e.encounter_id)]
    d["prescriptions"] = [{"prescription_id": p.prescription_id, "items": p.items, "status": p.status}
                          for p in s.query(Prescription).filter(Prescription.encounter_id == e.encounter_id)]
    return d


class EncIn(BaseModel):
    patient_id: str
    appointment_id: str | None = None
    department: str | None = None
    kind: str = "opd"


@app.post("/v1/encounters", status_code=201, tags=["encounters"])
def create(body: EncIn, s=Depends(db.get_db), u=Depends(require_role("doctor", "nurse"))):
    e = Encounter(encounter_id=db.new_id("E"), started_at=db.now(), **body.model_dump())
    s.add(e)
    s.commit()
    record_restricted_access(u, "encounter.create", e.patient_id)
    return enc_out(s, e)


@app.get("/v1/encounters", tags=["encounters"])
def list_(patient_id: str | None = None, status: str | None = None, s=Depends(db.get_db), u=Depends(current_user)):
    if u.role not in READ_ROLES:
        deny(u, "GET /v1/encounters")
    if u.role == "patient":
        patient_id = u.patient_id
    q = s.query(Encounter)
    if patient_id:
        q = q.filter(Encounter.patient_id == patient_id)
    if status:
        q = q.filter(Encounter.status == status)
    record_restricted_access(u, "encounter.list", patient_id)
    return [{"encounter_id": e.encounter_id, "patient_id": e.patient_id, "status": e.status, "kind": e.kind,
             "department": e.department, "created_at": e.created_at}
            for e in q.order_by(Encounter.created_at.desc()).limit(50)]


@app.get("/v1/encounters/{eid}", tags=["encounters"])
def get(eid: str, s=Depends(db.get_db), u=Depends(current_user)):
    if u.role not in READ_ROLES:
        deny(u, "GET /v1/encounters/{id}")
    e = _enc(s, eid, u, "GET /v1/encounters/{id}")
    if e.started_at is None and u.role == "doctor":
        e.started_at = db.now()
        if e.checked_in_at:
            opd_wait.labels(**L(department=e.department or "unknown")).observe(
                (e.started_at - e.checked_in_at).total_seconds())
        s.commit()
    record_restricted_access(u, "encounter.read", e.patient_id)
    return enc_out(s, e, summary_only=(u.role == "patient"))


class VitalsIn(BaseModel):
    temperature_c: float | None = Field(default=None, ge=30, le=45)
    pulse: int | None = Field(default=None, ge=20, le=250)
    systolic: int | None = Field(default=None, ge=50, le=260)
    diastolic: int | None = Field(default=None, ge=30, le=160)
    spo2: int | None = Field(default=None, ge=50, le=100)
    resp_rate: int | None = Field(default=None, ge=4, le=60)


@app.post("/v1/encounters/{eid}/vitals", status_code=201, tags=["encounters"])
def vitals(eid: str, body: VitalsIn, s=Depends(db.get_db), u=Depends(require_role("nurse", "doctor"))):
    e = _enc(s, eid, u, "vitals")
    s.add(Vitals(encounter_id=eid, data=body.model_dump(exclude_none=True), recorded_by=u.role))
    s.commit()
    record_restricted_access(u, "vitals.write", e.patient_id)
    return enc_out(s, e)


@app.get("/v1/patients/{pid}/vitals", tags=["encounters"])
def latest_vitals(pid: str, s=Depends(db.get_db), u=Depends(require_role("nurse", "doctor"))):
    eids = [e.encounter_id for e in s.query(Encounter).filter(Encounter.patient_id == pid)]
    v = s.query(Vitals).filter(Vitals.encounter_id.in_(eids)).order_by(Vitals.id.desc()).first() if eids else None
    record_restricted_access(u, "vitals.read", pid)
    return v.data if v else {}


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    amends: int | None = None
    diagnosis: str | None = None


@app.post("/v1/encounters/{eid}/notes", status_code=201, tags=["encounters"])
def note(eid: str, body: NoteIn, s=Depends(db.get_db), u=Depends(require_role("doctor", "nurse"))):
    e = _enc(s, eid, u, "notes")
    version = 1
    if body.amends:
        prev = s.get(Note, body.amends)
        version = (prev.version + 1) if prev else 1
    s.add(Note(encounter_id=eid, text=body.text, author_role=u.role, author=u.sub, version=version,
               supersedes=body.amends))
    if body.diagnosis and u.role == "doctor":
        e.diagnosis = body.diagnosis
    s.commit()
    record_restricted_access(u, "note.write", e.patient_id)
    return enc_out(s, e)


class AllergyIn(BaseModel):
    substance: str
    reaction: str = ""


@app.get("/v1/patients/{pid}/allergies", tags=["allergies"])
def allergies(pid: str, s=Depends(db.get_db), u=Depends(current_user)):
    check_patient_scope(u, pid, "allergies")
    if u.role not in READ_ROLES:
        deny(u, "allergies")
    record_restricted_access(u, "allergy.read", pid)
    return [{"substance": a.substance, "reaction": a.reaction}
            for a in s.query(Allergy).filter(Allergy.patient_id == pid)]


@app.post("/v1/patients/{pid}/allergies", status_code=201, tags=["allergies"])
def add_allergy(pid: str, body: AllergyIn, s=Depends(db.get_db), u=Depends(require_role("doctor", "nurse"))):
    s.add(Allergy(patient_id=pid, **body.model_dump()))
    s.commit()
    record_restricted_access(u, "allergy.write", pid)
    return allergies(pid, s, u)


class OrderIn(BaseModel):
    tests: list[str] = Field(min_length=1)


@app.post("/v1/encounters/{eid}/orders", status_code=201, tags=["orders"])
def order(eid: str, body: OrderIn, s=Depends(db.get_db), u=Depends(require_role("doctor"))):
    e = _enc(s, eid, u, "orders")
    o = Order(order_id=db.new_id("LO"), encounter_id=eid, patient_id=e.patient_id, tests=body.tests)
    s.add(o)
    publish(s, "LabOrdered", {"order_id": o.order_id, "encounter_id": eid, "tests": body.tests,
                              "patient_id": e.patient_id, "ordered_by": u.sub}, e.patient_id)
    s.commit()
    record_restricted_access(u, "lab.order", e.patient_id)
    return {"order_id": o.order_id, "tests": o.tests, "status": o.status}


class RxItem(BaseModel):
    drug_id: str
    dose: str
    frequency: str = "BD"
    days: int = Field(default=5, ge=1, le=90)


class RxIn(BaseModel):
    encounter_id: str
    items: list[RxItem] = Field(min_length=1)


@app.post("/v1/prescriptions", status_code=201, tags=["prescriptions"])
def prescribe(body: RxIn, s=Depends(db.get_db), u=Depends(require_role("doctor"))):
    e = _enc(s, body.encounter_id, u, "prescribe")
    p = Prescription(prescription_id=db.new_id("RX"), encounter_id=e.encounter_id, patient_id=e.patient_id,
                     items=[i.model_dump() for i in body.items])
    s.add(p)
    publish(s, "PrescriptionIssued", {"prescription_id": p.prescription_id, "encounter_id": e.encounter_id,
                                      "patient_id": e.patient_id, "items": p.items}, e.patient_id)
    s.commit()
    prescriptions_issued.labels(**L()).inc()
    record_restricted_access(u, "prescription.write", e.patient_id)
    return {"prescription_id": p.prescription_id, "items": p.items, "status": p.status}


@app.get("/v1/prescriptions/{rx}", tags=["prescriptions"])
def get_rx(rx: str, s=Depends(db.get_db), u=Depends(require_role("doctor", "pharmacist"))):
    p = s.get(Prescription, rx)
    if not p:
        raise NotFound("prescription")
    record_restricted_access(u, "prescription.read", p.patient_id)
    return {"prescription_id": p.prescription_id, "patient_id": p.patient_id, "encounter_id": p.encounter_id,
            "items": p.items, "status": p.status}


@app.post("/v1/encounters/{eid}/close", tags=["encounters"])
def close(eid: str, s=Depends(db.get_db), u=Depends(require_role("doctor"))):
    e = _enc(s, eid, u, "close")
    e.status = "closed"
    services = [{"code": "CONSULT-" + (e.department or "general-medicine").upper(), "qty": 1}]
    publish(s, "EncounterClosed", {"encounter_id": eid, "patient_id": e.patient_id, "kind": e.kind,
                                   "department": e.department, "services": services}, e.patient_id)
    s.commit()
    return enc_out(s, e)


class DraftIn(BaseModel):
    text: str
    kind: str = Field(default="summary_draft", pattern="^(summary_draft|summary_approved|explanation_approved)$")
    approved_by: str | None = None


@app.post("/v1/encounters/{eid}/summary", status_code=201, tags=["summaries"])
def save_summary(eid: str, body: DraftIn, s=Depends(db.get_db), u=Depends(require_role("doctor", "service"))):
    """Agents save drafts only; an approved summary needs a clinician approval reference."""
    e = _enc(s, eid, u, "summary")
    if body.kind != "summary_draft" and u.role == "service" and not body.approved_by:
        raise AppError("AUTH_FORBIDDEN", "approved summaries require a clinician approval reference", 403)
    s.add(Note(encounter_id=eid, text=body.text, kind=body.kind, author_role=u.role,
               author=body.approved_by or u.sub))
    s.commit()
    record_restricted_access(u, "summary." + body.kind, e.patient_id)
    return {"encounter_id": eid, "kind": body.kind}


# ---------------------------------------------------------------- events
@on("PatientCheckedIn")
def on_checkin(s, env):
    d = env["data"]
    if not s.query(Encounter).filter(Encounter.appointment_id == d.get("appointment_id")).first():
        s.add(Encounter(encounter_id=db.new_id("E"), patient_id=d.get("patient_id"),
                        appointment_id=d.get("appointment_id"), department=d.get("department"),
                        checked_in_at=db.now()))


@on("LabResultReady")
def on_result(s, env):
    o = s.get(Order, env["data"]["order_id"])
    if o:
        o.status, o.result_ref, o.abnormal = "resulted", env["data"].get("result_ref"), str(env["data"].get("abnormal"))


@on("MedicationDispensed")
def on_dispensed(s, env):
    p = s.get(Prescription, env["data"]["prescription_id"])
    if p:
        p.status = "dispensed"


@on("PatientAdmitted")
def on_admitted(s, env):
    d = env["data"]
    s.add(Encounter(encounter_id=db.new_id("E"), patient_id=d.get("patient_id"), kind="ipd",
                    department=d.get("ward"), appointment_id=d.get("admission_id"), started_at=db.now()))


@on("PatientDischarged")
def on_discharged(s, env):
    e = s.query(Encounter).filter(Encounter.appointment_id == env["data"].get("admission_id")).first()
    if e:
        e.status = "closed"


if __name__ == "__main__":
    run("app.main:app")
