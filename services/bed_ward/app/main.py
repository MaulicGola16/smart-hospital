"""Bed and Ward: wards, beds, admission, transfer, discharge (one patient per bed), occupancy.
Publishes PatientAdmitted and PatientDischarged (admission -> discharge -> invoice saga by choreography)."""
from datetime import timezone

from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, String
from sqlalchemy.exc import IntegrityError

from common import db
from common.app import create_app, run
from common.auth import record_restricted_access, require_role
from common.errors import AppError, Conflict, NotFound
from common.events import publish
from common.metrics import L, beds_occupancy, saga
from common.pseudo import patient_ref

WARDS = {"general": 12, "icu": 4, "maternity": 6, "paediatric": 6}


class Bed(db.Base):
    __tablename__ = "beds"
    bed_id = Column(String(16), primary_key=True)
    ward = Column(String(16), index=True)
    patient_id = Column(String(16), nullable=True, unique=True)   # one bed per patient, one patient per bed
    status = Column(String(16), default="free")


class Admission(db.Base):
    __tablename__ = "admissions"
    admission_id = Column(String(16), primary_key=True)
    patient_id = Column(String(16), index=True)
    bed_id = Column(String(16))
    ward = Column(String(16))
    status = Column(String(16), default="active")
    admitted_at = Column(DateTime(timezone=True), default=db.now)
    discharged_at = Column(DateTime(timezone=True), nullable=True)


app = create_app("bed-ward-service", consume=False)


def refresh_gauges(s):
    for w in WARDS:
        total = s.query(Bed).filter(Bed.ward == w).count() or 1
        occ = s.query(Bed).filter(Bed.ward == w, Bed.patient_id.isnot(None)).count()
        beds_occupancy.labels(**L(ward=w)).set(occ / total)


@app.on_event("startup")
def seed():
    with db.SessionLocal() as s:
        for w, n in WARDS.items():
            for i in range(1, n + 1):
                bid = f"{w[:3].upper()}-{i:02d}"
                if not s.get(Bed, bid):
                    s.add(Bed(bed_id=bid, ward=w))
        s.commit()
        refresh_gauges(s)


@app.get("/v1/wards", tags=["wards"])
def wards(s=Depends(db.get_db)):
    return [{"ward": w, "total": s.query(Bed).filter(Bed.ward == w).count(),
             "occupied": s.query(Bed).filter(Bed.ward == w, Bed.patient_id.isnot(None)).count()} for w in WARDS]


@app.get("/v1/beds", tags=["wards"])
def beds(ward: str | None = None, s=Depends(db.get_db), u=Depends(require_role("nurse", "administrator", "doctor", "receptionist", "service"))):
    q = s.query(Bed)
    if ward:
        q = q.filter(Bed.ward == ward)
    return [{"bed_id": b.bed_id, "ward": b.ward, "status": "occupied" if b.patient_id else "free",
             "patient_ref": patient_ref(b.patient_id)} for b in q.order_by(Bed.bed_id)]


@app.get("/v1/occupancy", tags=["wards"])
def occupancy(s=Depends(db.get_db)):
    total = s.query(Bed).count()
    occ = s.query(Bed).filter(Bed.patient_id.isnot(None)).count()
    ws = wards(s)
    return {"overall": round(occ / total, 3) if total else 0, "occupied": occ, "total": total,
            "wards": [{"ward": w["ward"], "ratio": round(w["occupied"] / w["total"], 3) if w["total"] else 0,
                       **w} for w in ws]}


def adm_out(a: Admission):
    return {"admission_id": a.admission_id, "patient_id": a.patient_id, "patient_ref": patient_ref(a.patient_id),
            "bed_id": a.bed_id, "ward": a.ward, "status": a.status, "admitted_at": a.admitted_at,
            "discharged_at": a.discharged_at}


class AdmitIn(BaseModel):
    patient_id: str
    ward: str = "general"


@app.post("/v1/admissions", status_code=201, tags=["admissions"])
def admit(body: AdmitIn, s=Depends(db.get_db), u=Depends(require_role("nurse", "administrator", "doctor"))):
    if body.ward not in WARDS:
        raise AppError("VALIDATION_ERROR", "unknown ward", 422)
    if s.query(Bed).filter(Bed.patient_id == body.patient_id).first():
        raise Conflict("patient already has a bed")
    bed = s.query(Bed).filter(Bed.ward == body.ward, Bed.patient_id.is_(None)).with_for_update().first()
    if not bed:
        raise Conflict(f"no free bed in {body.ward}")
    bed.patient_id, bed.status = body.patient_id, "occupied"
    a = Admission(admission_id=db.new_id("ADM"), patient_id=body.patient_id, bed_id=bed.bed_id, ward=body.ward)
    s.add(a)
    publish(s, "PatientAdmitted", {"admission_id": a.admission_id, "bed_id": bed.bed_id, "ward": body.ward,
                                   "patient_id": body.patient_id}, body.patient_id)
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
        raise Conflict("bed was taken concurrently, retry")
    saga.labels(**L(step="admitted")).inc()
    refresh_gauges(s)
    record_restricted_access(u, "admission.create", body.patient_id)
    return adm_out(a)


@app.get("/v1/admissions", tags=["admissions"])
def admissions(status: str = "active", s=Depends(db.get_db), u=Depends(require_role("nurse", "administrator", "doctor", "billing_officer"))):
    q = s.query(Admission)
    if status != "all":
        q = q.filter(Admission.status == status)
    return [adm_out(a) for a in q.order_by(Admission.admitted_at.desc()).limit(100)]


class TransferIn(BaseModel):
    bed_id: str


@app.post("/v1/admissions/{aid}/transfer", tags=["admissions"])
def transfer(aid: str, body: TransferIn, s=Depends(db.get_db), u=Depends(require_role("nurse", "administrator"))):
    a = s.get(Admission, aid)
    if not a or a.status != "active":
        raise NotFound("active admission")
    new = s.get(Bed, body.bed_id)
    if not new or new.patient_id:
        raise Conflict("target bed not free")
    old = s.get(Bed, a.bed_id)
    old.patient_id, old.status = None, "free"
    s.flush()
    new.patient_id, new.status = a.patient_id, "occupied"
    a.bed_id, a.ward = new.bed_id, new.ward
    s.commit()
    refresh_gauges(s)
    return adm_out(a)


def _release(s, a: Admission, status: str):
    bed = s.get(Bed, a.bed_id)
    if bed:
        bed.patient_id, bed.status = None, "free"
    a.status, a.discharged_at = status, db.now()
    start = a.admitted_at if a.admitted_at.tzinfo else a.admitted_at.replace(tzinfo=timezone.utc)
    days = max(1, (a.discharged_at - start).days + 1)
    publish(s, "PatientDischarged", {"admission_id": a.admission_id, "bed_id": a.bed_id, "ward": a.ward,
                                     "days": days, "patient_id": a.patient_id,
                                     "status": "discharged" if status == "discharged" else "admission_cancelled"},
            a.patient_id)
    s.commit()
    refresh_gauges(s)


@app.post("/v1/admissions/{aid}/discharge", tags=["admissions"])
def discharge(aid: str, s=Depends(db.get_db), u=Depends(require_role("nurse", "doctor", "administrator"))):
    a = s.get(Admission, aid)
    if not a or a.status != "active":
        raise NotFound("active admission")
    _release(s, a, "discharged")
    saga.labels(**L(step="discharged")).inc()
    record_restricted_access(u, "admission.discharge", a.patient_id)
    return adm_out(a)


@app.post("/v1/admissions/{aid}/cancel", tags=["admissions"])
def cancel(aid: str, s=Depends(db.get_db), u=Depends(require_role("nurse", "administrator"))):
    """Saga compensation: releases the bed; billing ignores stay charges for admission_cancelled."""
    a = s.get(Admission, aid)
    if not a or a.status != "active":
        raise NotFound("active admission")
    _release(s, a, "cancelled")
    return adm_out(a)


if __name__ == "__main__":
    run("app.main:app")
