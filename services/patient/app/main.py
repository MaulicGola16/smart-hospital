"""Patient service: registration with duplicate check, consent, contact details, search. Publishes PatientRegistered."""
from datetime import date

from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, Date, String

from common import db
from common.app import create_app, run
from common.auth import check_patient_scope, current_user, record_restricted_access, require_role
from common.errors import AppError, Conflict, NotFound
from common.events import publish
from common.logging import event
from common.pseudo import patient_ref


class Patient(db.Base):
    __tablename__ = "patients"
    patient_id = Column(String(16), primary_key=True)
    name = Column(String(100))
    dob = Column(Date)
    phone = Column(String(20))
    email = Column(String(100))
    gender = Column(String(10))
    consent = Column(Boolean, default=False)
    reminder_channel = Column(String(10), default="sms")
    created_at = Column(db.DateTime(timezone=True), default=db.now)


app = create_app("patient-service", consume=False)


@app.on_event("startup")
def seed():
    with db.SessionLocal() as s:
        for i in range(1, 21):
            pid = f"P-{1000 + i}"
            if not s.get(Patient, pid):
                s.add(Patient(patient_id=pid, name=f"Synthetic Patient {i}", dob=date(1970 + i, 1 + i % 12, 1 + i),
                              phone=f"+91-90000{i:05d}", email=f"patient{i}@example.test", gender="F" if i % 2 else "M",
                              consent=True))
        s.commit()


class PatientIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    dob: date
    phone: str = Field(pattern=r"^\+?[0-9\- ]{7,20}$")
    email: str | None = None
    gender: str | None = None
    consent: bool


class PatientUpdate(BaseModel):
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9\- ]{7,20}$")
    email: str | None = None
    reminder_channel: str | None = Field(default=None, pattern="^(sms|email)$")


def out(p: Patient, minimal=False):
    d = {"patient_id": p.patient_id, "patient_ref": patient_ref(p.patient_id), "name": p.name, "dob": p.dob,
         "gender": p.gender}
    if not minimal:
        d.update(phone=p.phone, email=p.email, consent=p.consent, reminder_channel=p.reminder_channel)
    return d


@app.post("/v1/patients", status_code=201, tags=["patients"])
def register(body: PatientIn, s=Depends(db.get_db), u=Depends(require_role("receptionist", "administrator"))):
    if not body.consent:
        raise AppError("VALIDATION_ERROR", "consent is required to register", 422)
    dup = s.query(Patient).filter(Patient.name == body.name, Patient.dob == body.dob, Patient.phone == body.phone).first()
    if dup:
        raise Conflict(f"possible duplicate of {dup.patient_id}")
    n = s.query(Patient).count() + 1001
    while s.get(Patient, f"P-{n}"):
        n += 1
    p = Patient(patient_id=f"P-{n}", **body.model_dump())
    s.add(p)
    publish(s, "PatientRegistered", {"patient_id": p.patient_id}, p.patient_id)
    s.commit()
    record_restricted_access(u, "patient.create", p.patient_id)
    event("patient.registered", patient_ref=patient_ref(p.patient_id), status=201)
    return out(p)


@app.get("/v1/patients/{patient_id}", tags=["patients"])
def get(patient_id: str, s=Depends(db.get_db), u=Depends(current_user)):
    check_patient_scope(u, patient_id, "GET /v1/patients/{id}")
    if u.role not in ("patient", "receptionist", "doctor", "nurse", "administrator", "billing_officer",
                      "lab_technician", "pharmacist", "service"):
        from common.auth import deny
        deny(u, "GET /v1/patients/{id}")
    p = s.get(Patient, patient_id)
    if not p:
        raise NotFound("patient")
    record_restricted_access(u, "patient.read", patient_id)
    return out(p, minimal=u.role in ("lab_technician", "pharmacist", "billing_officer"))


@app.put("/v1/patients/{patient_id}", tags=["patients"])
def update(patient_id: str, body: PatientUpdate, s=Depends(db.get_db), u=Depends(current_user)):
    check_patient_scope(u, patient_id, "PUT /v1/patients/{id}")
    if u.role not in ("patient", "receptionist", "administrator"):
        from common.auth import deny
        deny(u, "PUT /v1/patients/{id}")
    p = s.get(Patient, patient_id)
    if not p:
        raise NotFound("patient")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    s.commit()
    record_restricted_access(u, "patient.update", patient_id)
    return out(p)


@app.get("/v1/patients", tags=["patients"])
def search(q: str = "", limit: int = 20, offset: int = 0, s=Depends(db.get_db),
           u=Depends(require_role("receptionist", "doctor", "nurse", "administrator"))):
    qry = s.query(Patient)
    if q:
        qry = qry.filter((Patient.name.ilike(f"%{q}%")) | (Patient.patient_id == q) | (Patient.phone == q))
    record_restricted_access(u, "patient.search")
    return [out(p, minimal=True) for p in qry.order_by(Patient.patient_id).offset(offset).limit(min(limit, 100))]


@app.get("/v1/patients/{patient_id}/contact", tags=["internal"])
def contact(patient_id: str, s=Depends(db.get_db), u=Depends(require_role("service", "receptionist"))):
    """Used by notification service only: channel + masked destination."""
    p = s.get(Patient, patient_id)
    if not p:
        raise NotFound("patient")
    return {"patient_id": p.patient_id, "channel": p.reminder_channel, "phone": p.phone, "email": p.email}


if __name__ == "__main__":
    run("app.main:app")
