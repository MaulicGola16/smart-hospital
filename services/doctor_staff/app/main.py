"""Doctor and Staff service: departments, doctors, weekly availability and slot generation."""
from datetime import date, datetime, timedelta

from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import Boolean, Column, DateTime, Integer, String

from common import db
from common.app import create_app, run
from common.auth import current_user, require_role
from common.errors import NotFound
from common.events import on

DEPARTMENTS = [("cardiology", "Cardiology"), ("dermatology", "Dermatology"), ("general-medicine", "General Medicine"),
               ("orthopaedics", "Orthopaedics"), ("paediatrics", "Paediatrics"), ("ent", "ENT")]


class Department(db.Base):
    __tablename__ = "departments"
    id = Column(String(32), primary_key=True)
    name = Column(String(64))


class Doctor(db.Base):
    __tablename__ = "doctors"
    doctor_id = Column(String(16), primary_key=True)
    name = Column(String(64))
    department = Column(String(32), index=True)
    fee = Column(Integer, default=500)


class Slot(db.Base):
    __tablename__ = "slots"
    slot_id = Column(String(40), primary_key=True)
    doctor_id = Column(String(16), index=True)
    department = Column(String(32), index=True)
    start = Column(DateTime, index=True)
    minutes = Column(Integer, default=15)
    blocked = Column(Boolean, default=False)


app = create_app("doctor-staff-service", consume=True)


def gen_slots(s, doctor: Doctor, day: date, start_h=9, end_h=13, minutes=15):
    t = datetime.combine(day, datetime.min.time()) + timedelta(hours=start_h)
    end = datetime.combine(day, datetime.min.time()) + timedelta(hours=end_h)
    n = 0
    while t < end:
        sid = f"S-{doctor.doctor_id}-{t:%Y%m%d%H%M}"
        if not s.get(Slot, sid):
            s.add(Slot(slot_id=sid, doctor_id=doctor.doctor_id, department=doctor.department, start=t, minutes=minutes))
            n += 1
        t += timedelta(minutes=minutes)
    return n


@app.on_event("startup")
def seed():
    with db.SessionLocal() as s:
        for i, (did, name) in enumerate(DEPARTMENTS):
            if not s.get(Department, did):
                s.add(Department(id=did, name=name))
            for k in range(2):
                docid = f"D-{i * 2 + k + 1}"
                if not s.get(Doctor, docid):
                    s.add(Doctor(doctor_id=docid, name=f"Dr. {name} {k + 1}", department=did, fee=500 + 100 * i))
        s.commit()
        for d in s.query(Doctor):
            for off in range(0, 8):
                gen_slots(s, d, date.today() + timedelta(days=off))
        s.commit()


def slot_out(x: Slot, doctors: dict):
    return {"slot_id": x.slot_id, "doctor_id": x.doctor_id, "doctor_name": doctors.get(x.doctor_id, ""),
            "department": x.department, "start": x.start.isoformat(timespec="minutes"), "minutes": x.minutes,
            "blocked": x.blocked}


@app.get("/v1/departments", tags=["doctors"])
def departments(s=Depends(db.get_db)):
    return [{"id": d.id, "name": d.name} for d in s.query(Department).order_by(Department.name)]


@app.get("/v1/doctors", tags=["doctors"])
def doctors(department: str | None = None, s=Depends(db.get_db)):
    q = s.query(Doctor)
    if department:
        q = q.filter(Doctor.department == department)
    return [{"doctor_id": d.doctor_id, "name": d.name, "department": d.department, "fee": d.fee} for d in q]


@app.get("/v1/doctors/{doctor_id}", tags=["doctors"])
def doctor(doctor_id: str, s=Depends(db.get_db)):
    d = s.get(Doctor, doctor_id)
    if not d:
        raise NotFound("doctor")
    return {"doctor_id": d.doctor_id, "name": d.name, "department": d.department, "fee": d.fee}


@app.get("/v1/slots", tags=["slots"])
def slots(department: str | None = None, date_: str | None = None, doctor_id: str | None = None, date: str | None = None,
          s=Depends(db.get_db)):
    day = date or date_
    q = s.query(Slot).filter(Slot.blocked.is_(False))
    if department:
        q = q.filter(Slot.department == department)
    if doctor_id:
        q = q.filter(Slot.doctor_id == doctor_id)
    if day:
        d0 = datetime.fromisoformat(day)
        q = q.filter(Slot.start >= d0, Slot.start < d0 + timedelta(days=1))
    names = {d.doctor_id: d.name for d in s.query(Doctor)}
    return [slot_out(x, names) for x in q.order_by(Slot.start).limit(200)]


@app.get("/v1/doctors/{doctor_id}/slots", tags=["slots"])
def doctor_slots(doctor_id: str, date: str | None = None, s=Depends(db.get_db)):
    return slots(doctor_id=doctor_id, date=date, s=s)


@app.get("/v1/slots/{slot_id}", tags=["slots"])
def slot(slot_id: str, s=Depends(db.get_db)):
    x = s.get(Slot, slot_id)
    if not x:
        raise NotFound("slot")
    return slot_out(x, {d.doctor_id: d.name for d in s.query(Doctor)})


class SlotGen(BaseModel):
    doctor_id: str
    date: date
    start_hour: int = 9
    end_hour: int = 13
    minutes: int = 15


@app.post("/v1/slots", status_code=201, tags=["slots"])
def create_slots(body: SlotGen, s=Depends(db.get_db), u=Depends(require_role("administrator", "receptionist"))):
    d = s.get(Doctor, body.doctor_id)
    if not d:
        raise NotFound("doctor")
    n = gen_slots(s, d, body.date, body.start_hour, body.end_hour, body.minutes)
    s.commit()
    return {"created": n}


@app.post("/v1/slots/{slot_id}/block", tags=["slots"])
def block(slot_id: str, s=Depends(db.get_db), u=Depends(require_role("administrator", "receptionist"))):
    x = s.get(Slot, slot_id)
    if not x:
        raise NotFound("slot")
    x.blocked = True
    s.commit()
    return {"slot_id": slot_id, "blocked": True}


@on("PatientCheckedIn")
def checked_in(s, env):
    pass  # doctor's worklist is derived from appointment service; event consumed for queue display


if __name__ == "__main__":
    run("app.main:app")
