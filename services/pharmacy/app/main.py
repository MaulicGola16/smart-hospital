"""Pharmacy and Inventory: consumes PrescriptionIssued into a verification queue, pharmacist verify/override,
dispense with stock update, reorder-level alerts. Publishes MedicationDispensed and StockBelowReorderLevel."""
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Column, DateTime, Integer, String

from common import db
from common.app import create_app, run
from common.auth import record_restricted_access, require_role
from common.errors import AppError, NotFound
from common.events import on, publish
from common.logging import event
from common.metrics import L, stock_level, stock_low
from common.pseudo import patient_ref

DRUGS = [("DRG-WARF", "Warfarin 5mg", "anticoagulant", 120, 40, 12), ("DRG-ASP", "Aspirin 75mg", "antiplatelet", 300, 50, 2),
         ("DRG-IBU", "Ibuprofen 400mg", "nsaid", 200, 50, 3), ("DRG-PCM", "Paracetamol 500mg", "analgesic", 500, 100, 1),
         ("DRG-AMOX", "Amoxicillin 500mg", "antibiotic-penicillin", 150, 40, 6),
         ("DRG-MET", "Metformin 500mg", "antidiabetic", 250, 60, 2), ("DRG-LIS", "Lisinopril 10mg", "antihypertensive", 180, 40, 4),
         ("DRG-ATOR", "Atorvastatin 20mg", "statin", 160, 40, 8), ("DRG-CLAR", "Clarithromycin 500mg", "antibiotic-macrolide", 22, 20, 15),
         ("DRG-OME", "Omeprazole 20mg", "ppi", 220, 50, 3), ("DRG-INS", "Insulin glargine", "insulin", 30, 10, 450)]


class Drug(db.Base):
    __tablename__ = "drugs"
    drug_id = Column(String(16), primary_key=True)
    name = Column(String(64))
    category = Column(String(32))
    stock = Column(Integer)
    reorder_level = Column(Integer)
    unit_price = Column(Integer)


class QueueItem(db.Base):
    __tablename__ = "rx_queue"
    prescription_id = Column(String(16), primary_key=True)
    patient_id = Column(String(16))
    encounter_id = Column(String(16))
    items = Column(JSON)
    status = Column(String(16), default="pending")   # pending, verified, overridden, rejected, dispensed
    decision_reason = Column(String(300), nullable=True)
    safety = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=db.now)


class Dispense(db.Base):
    __tablename__ = "dispenses"
    id = Column(Integer, primary_key=True, autoincrement=True)
    prescription_id = Column(String(16))
    items = Column(JSON)
    by = Column(String(32))
    at = Column(DateTime(timezone=True), default=db.now)


app = create_app("pharmacy-service")


@app.on_event("startup")
def seed():
    with db.SessionLocal() as s:
        for d in DRUGS:
            if not s.get(Drug, d[0]):
                s.add(Drug(drug_id=d[0], name=d[1], category=d[2], stock=d[3], reorder_level=d[4], unit_price=d[5]))
        s.commit()
        for d in s.query(Drug):
            stock_level.labels(**L(drug=d.drug_id)).set(d.stock)


@on("PrescriptionIssued")
def on_rx(s, env):
    d = env["data"]
    if not s.get(QueueItem, d["prescription_id"]):
        s.add(QueueItem(prescription_id=d["prescription_id"], patient_id=d.get("patient_id"),
                        encounter_id=d.get("encounter_id"), items=d.get("items", [])))


def q_out(q: QueueItem):
    return {"prescription_id": q.prescription_id, "patient_id": q.patient_id, "patient_ref": patient_ref(q.patient_id),
            "encounter_id": q.encounter_id, "items": q.items, "status": q.status, "decision_reason": q.decision_reason,
            "safety": q.safety or {"warnings": []}, "created_at": q.created_at}


@app.get("/v1/pharmacy/drugs", tags=["inventory"])
def drugs(s=Depends(db.get_db)):
    return [{"drug_id": d.drug_id, "name": d.name, "category": d.category, "stock": d.stock,
             "unit_price": d.unit_price} for d in s.query(Drug).order_by(Drug.name)]


@app.get("/v1/pharmacy/stock", tags=["inventory"])
def stock(s=Depends(db.get_db), u=Depends(require_role("pharmacist", "administrator", "doctor", "service"))):
    return [{"drug_id": d.drug_id, "name": d.name, "category": d.category, "stock": d.stock,
             "reorder_level": d.reorder_level, "low": d.stock <= d.reorder_level} for d in s.query(Drug)]


@app.get("/v1/pharmacy/queue", tags=["dispensing"])
def queue(status: str = "pending", s=Depends(db.get_db), u=Depends(require_role("pharmacist", "service"))):
    q = s.query(QueueItem)
    if status != "all":
        q = q.filter(QueueItem.status.in_(["pending", "verified", "overridden"] if status == "pending" else [status]))
    return [q_out(x) for x in q.order_by(QueueItem.created_at.desc()).limit(50)]


@app.get("/v1/pharmacy/prescriptions/{rx}", tags=["dispensing"])
def get_rx(rx: str, s=Depends(db.get_db), u=Depends(require_role("pharmacist", "service", "doctor"))):
    q = s.get(QueueItem, rx)
    if not q:
        raise NotFound("prescription")
    record_restricted_access(u, "prescription.read", q.patient_id)
    return q_out(q)


class SafetyIn(BaseModel):
    warnings: list[dict]


@app.post("/v1/pharmacy/prescriptions/{rx}/safety", tags=["dispensing"])
def save_safety(rx: str, body: SafetyIn, s=Depends(db.get_db), u=Depends(require_role("service", "pharmacist"))):
    """Pharmacy Safety Agent attaches its (L1, advisory) warnings to the queue item."""
    q = s.get(QueueItem, rx)
    if not q:
        raise NotFound("prescription")
    q.safety = {"warnings": body.warnings, "ai_generated": True}
    s.commit()
    return q_out(q)


class VerifyIn(BaseModel):
    decision: str = Field(pattern="^(approve|override|reject)$")
    reason: str | None = Field(default=None, max_length=300)


@app.post("/v1/pharmacy/prescriptions/{rx}/verify", tags=["dispensing"])
def verify(rx: str, body: VerifyIn, s=Depends(db.get_db), u=Depends(require_role("pharmacist"))):
    q = s.get(QueueItem, rx)
    if not q:
        raise NotFound("prescription")
    if body.decision in ("override", "reject") and not body.reason:
        raise AppError("VALIDATION_ERROR", "a reason is required to override or reject", 422)
    q.status = {"approve": "verified", "override": "overridden", "reject": "rejected"}[body.decision]
    q.decision_reason = body.reason
    s.commit()
    record_restricted_access(u, f"prescription.{body.decision}", q.patient_id)
    return q_out(q)


class DispenseIn(BaseModel):
    prescription_id: str


@app.post("/v1/pharmacy/dispense", tags=["dispensing"])
def dispense(body: DispenseIn, s=Depends(db.get_db), u=Depends(require_role("pharmacist"))):
    q = s.get(QueueItem, body.prescription_id)
    if not q:
        raise NotFound("prescription")
    if q.status not in ("verified", "overridden"):
        raise AppError("VALIDATION_ERROR", "prescription must be verified before dispensing", 409)
    lines = []
    for it in q.items:
        d = s.get(Drug, it["drug_id"])
        if not d:
            raise AppError("VALIDATION_ERROR", f"unknown drug {it['drug_id']}", 422)
        qty = int(it.get("days", 5)) * (2 if it.get("frequency", "BD") == "BD" else 3 if it.get("frequency") == "TDS" else 1)
        if d.stock < qty:
            raise AppError("VALIDATION_ERROR", f"insufficient stock for {d.drug_id}", 409)
        d.stock -= qty
        lines.append({"drug_id": d.drug_id, "qty": qty, "unit_price": d.unit_price})
        stock_level.labels(**L(drug=d.drug_id)).set(d.stock)
        if d.stock <= d.reorder_level:
            publish(s, "StockBelowReorderLevel", {"drug_id": d.drug_id, "level": d.stock,
                                                  "reorder_level": d.reorder_level, "category": d.category})
            stock_low.labels(**L(category=d.category)).inc()
    q.status = "dispensed"
    s.add(Dispense(prescription_id=q.prescription_id, items=lines, by=u.sub))
    publish(s, "MedicationDispensed", {"prescription_id": q.prescription_id, "patient_id": q.patient_id,
                                       "items": lines}, q.patient_id)
    s.commit()
    record_restricted_access(u, "prescription.dispense", q.patient_id)
    event("pharmacy.dispensed", patient_ref=patient_ref(q.patient_id))
    return q_out(q)


if __name__ == "__main__":
    run("app.main:app")
