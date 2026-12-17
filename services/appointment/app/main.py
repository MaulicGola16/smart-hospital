"""Appointment service: free-slot search, booking (no double booking), reschedule, cancel, check-in,
no-show and waiting list. Publishes AppointmentBooked/Rescheduled/Cancelled and PatientCheckedIn via the outbox."""
from datetime import datetime

from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.exc import IntegrityError

from common import db
from common.app import create_app, run
from common.auth import check_patient_scope, current_user, deny, require_role
from common.errors import AppError, Conflict, NotFound
from common.events import publish
from common.http import call
from common.logging import event
from common.metrics import L, appointments_booked, appointments_cancelled, appointments_noshow
from common.pseudo import patient_ref

ACTIVE = "booked"


class Appointment(db.Base):
    __tablename__ = "appointments"
    appointment_id = Column(String(16), primary_key=True)
    patient_id = Column(String(16), index=True)
    doctor_id = Column(String(16))
    department = Column(String(32))
    slot_id = Column(String(40))
    slot_start = Column(DateTime)
    status = Column(String(16), default=ACTIVE)   # booked, checked_in, cancelled, no_show
    channel = Column(String(16))
    checked_in_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=db.now)


class SlotLock(db.Base):
    """Unique (doctor, slot) row = the double-booking guard. Deleted when the appointment is cancelled."""
    __tablename__ = "slot_locks"
    __table_args__ = (UniqueConstraint("doctor_id", "slot_id", name="uq_doctor_slot"),)
    id = Column(Integer, primary_key=True, autoincrement=True)
    doctor_id = Column(String(16))
    slot_id = Column(String(40))
    appointment_id = Column(String(16))


class WaitList(db.Base):
    __tablename__ = "waiting_list"
    id = Column(Integer, primary_key=True, autoincrement=True)
    patient_id = Column(String(16))
    department = Column(String(32))
    date = Column(String(10))
    status = Column(String(16), default="waiting")
    created_at = Column(DateTime(timezone=True), default=db.now)


app = create_app("appointment-service", consume=False)


def out(a: Appointment):
    return {"appointment_id": a.appointment_id, "patient_id": a.patient_id, "patient_ref": patient_ref(a.patient_id),
            "doctor_id": a.doctor_id, "department": a.department, "slot_id": a.slot_id,
            "start": a.slot_start.isoformat(timespec="minutes") if a.slot_start else None, "status": a.status,
            "channel": a.channel, "checked_in_at": a.checked_in_at}


@app.get("/v1/appointments/available", tags=["appointments"])
def available(department: str, date: str | None = None, s=Depends(db.get_db)):
    """Free slots = doctor-staff slots minus locked ones (public information)."""
    date = date or datetime.now().date().isoformat()
    slots = call("doctor-staff", "GET", "/v1/slots", params={"department": department, "date": date}, auth="")
    ids = [x["slot_id"] for x in slots]
    taken = {r.slot_id for r in s.query(SlotLock.slot_id).filter(SlotLock.slot_id.in_(ids))} if ids else set()
    now = datetime.now()
    return [x for x in slots if x["slot_id"] not in taken and datetime.fromisoformat(x["start"]) > now]


class BookIn(BaseModel):
    patient_id: str
    slot_id: str
    channel: str = "portal"


def _lock(s, slot_id, appointment_id):
    slot = call("doctor-staff", "GET", f"/v1/slots/{slot_id}", auth="")
    if slot.get("blocked"):
        raise Conflict("slot is blocked")
    try:
        s.add(SlotLock(doctor_id=slot["doctor_id"], slot_id=slot_id, appointment_id=appointment_id))
        s.flush()
    except IntegrityError:
        s.rollback()
        raise Conflict("slot already booked")
    return slot


@app.post("/v1/appointments", status_code=201, tags=["appointments"])
def book(body: BookIn, s=Depends(db.get_db), u=Depends(require_role("patient", "receptionist", "administrator"))):
    check_patient_scope(u, body.patient_id, "POST /v1/appointments")
    channel = body.channel if body.channel in ("agent", "portal", "reception") else "portal"
    if u.role == "receptionist":
        channel = "reception"
    aid = db.new_id("A")
    slot = _lock(s, body.slot_id, aid)
    a = Appointment(appointment_id=aid, patient_id=body.patient_id, doctor_id=slot["doctor_id"],
                    department=slot["department"], slot_id=body.slot_id,
                    slot_start=datetime.fromisoformat(slot["start"]), channel=channel)
    s.add(a)
    publish(s, "AppointmentBooked", {"appointment_id": aid, "doctor_id": a.doctor_id, "slot": slot["start"],
                                     "department": a.department, "channel": channel, "patient_id": a.patient_id},
            a.patient_id)
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
        raise Conflict("slot already booked")
    appointments_booked.labels(**L(channel=channel, department=a.department)).inc()
    event("appointment.booked", patient_ref=patient_ref(a.patient_id), status=201)
    return out(a)


@app.get("/v1/appointments", tags=["appointments"])
def list_(patient_id: str | None = None, doctor_id: str | None = None, status: str | None = None,
          limit: int = 50, s=Depends(db.get_db), u=Depends(current_user)):
    if u.role == "patient":
        patient_id = u.patient_id
    elif u.role not in ("receptionist", "doctor", "nurse", "administrator", "service"):
        deny(u, "GET /v1/appointments")
    q = s.query(Appointment)
    if patient_id:
        q = q.filter(Appointment.patient_id == patient_id)
    if doctor_id:
        q = q.filter(Appointment.doctor_id == doctor_id)
    if status:
        q = q.filter(Appointment.status == status)
    return [out(a) for a in q.order_by(Appointment.slot_start.desc()).limit(min(limit, 200))]


def _get(s, aid, u, op):
    a = s.get(Appointment, aid)
    if not a:
        raise NotFound("appointment")
    check_patient_scope(u, a.patient_id, op)
    return a


class Reschedule(BaseModel):
    slot_id: str


def _offer_waitlist(s, department):
    w = s.query(WaitList).filter(WaitList.department == department, WaitList.status == "waiting").first()
    if w:
        w.status = "offered"
        s.commit()
        event("waitlist.offered", patient_ref=patient_ref(w.patient_id))


@app.put("/v1/appointments/{aid}", tags=["appointments"])
def reschedule(aid: str, body: Reschedule, s=Depends(db.get_db),
               u=Depends(require_role("patient", "receptionist", "administrator"))):
    a = _get(s, aid, u, "PUT /v1/appointments/{id}")
    if a.status != ACTIVE:
        raise AppError("VALIDATION_ERROR", f"cannot reschedule a {a.status} appointment", 409)
    old = a.slot_id
    slot = _lock(s, body.slot_id, aid)
    s.query(SlotLock).filter(SlotLock.slot_id == old).delete()
    a.slot_id, a.doctor_id, a.slot_start = body.slot_id, slot["doctor_id"], datetime.fromisoformat(slot["start"])
    publish(s, "AppointmentRescheduled", {"appointment_id": aid, "doctor_id": a.doctor_id, "slot": slot["start"],
                                          "previous_slot_id": old}, a.patient_id)
    s.commit()
    _offer_waitlist(s, a.department)
    return out(a)


@app.post("/v1/appointments/{aid}/cancel", tags=["appointments"])
def cancel(aid: str, s=Depends(db.get_db), u=Depends(require_role("patient", "receptionist", "administrator"))):
    a = _get(s, aid, u, "POST /v1/appointments/{id}/cancel")
    if a.status != ACTIVE:
        raise AppError("VALIDATION_ERROR", f"appointment is {a.status}", 409)
    a.status = "cancelled"
    s.query(SlotLock).filter(SlotLock.slot_id == a.slot_id).delete()
    publish(s, "AppointmentCancelled", {"appointment_id": aid, "doctor_id": a.doctor_id, "slot_id": a.slot_id},
            a.patient_id)
    s.commit()
    appointments_cancelled.labels(**L(department=a.department)).inc()
    _offer_waitlist(s, a.department)
    return out(a)


@app.post("/v1/appointments/{aid}/checkin", tags=["appointments"])
def checkin(aid: str, s=Depends(db.get_db), u=Depends(require_role("receptionist", "nurse", "administrator"))):
    a = _get(s, aid, u, "checkin")
    if a.status != ACTIVE:
        raise AppError("VALIDATION_ERROR", f"appointment is {a.status}", 409)
    a.status, a.checked_in_at = "checked_in", db.now()
    publish(s, "PatientCheckedIn", {"appointment_id": aid, "time": a.checked_in_at.isoformat(),
                                    "doctor_id": a.doctor_id, "department": a.department,
                                    "patient_id": a.patient_id}, a.patient_id)
    s.commit()
    event("appointment.checked_in", patient_ref=patient_ref(a.patient_id))
    return out(a)


@app.post("/v1/appointments/{aid}/noshow", tags=["appointments"])
def noshow(aid: str, s=Depends(db.get_db), u=Depends(require_role("receptionist", "administrator"))):
    a = _get(s, aid, u, "noshow")
    a.status = "no_show"
    s.query(SlotLock).filter(SlotLock.slot_id == a.slot_id).delete()
    s.commit()
    appointments_noshow.labels(**L(department=a.department)).inc()
    return out(a)


class WaitIn(BaseModel):
    patient_id: str
    department: str
    date: str


@app.post("/v1/waitlist", status_code=201, tags=["waiting list"])
def join_waitlist(body: WaitIn, s=Depends(db.get_db), u=Depends(require_role("patient", "receptionist"))):
    check_patient_scope(u, body.patient_id, "POST /v1/waitlist")
    w = WaitList(**body.model_dump())
    s.add(w)
    s.commit()
    return {"id": w.id, "status": w.status}


@app.get("/v1/waitlist", tags=["waiting list"])
def waitlist(s=Depends(db.get_db), u=Depends(require_role("receptionist", "administrator"))):
    return [{"id": w.id, "patient_ref": patient_ref(w.patient_id), "department": w.department, "date": w.date,
             "status": w.status} for w in s.query(WaitList).order_by(WaitList.id.desc()).limit(100)]


@app.get("/v1/appointments/stats", tags=["operations"])
def stats(s=Depends(db.get_db), u=Depends(require_role("administrator", "service"))):
    rows = s.query(Appointment.department, Appointment.status, func.count()).group_by(
        Appointment.department, Appointment.status).all()
    return [{"department": d, "status": st, "count": c} for d, st, c in rows]


if __name__ == "__main__":
    run("app.main:app")
