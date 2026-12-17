"""Billing and Insurance: builds charges from events, itemised invoices, payments, mock insurer claim pre-check.
Publishes InvoiceGenerated and PaymentReceived."""
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Column, DateTime, Float, Integer, String

from common import db
from common.app import create_app, run
from common.auth import check_patient_scope, current_user, deny, record_restricted_access, require_role
from common.errors import AppError, NotFound
from common.events import on, publish
from common.metrics import L, invoices, saga
from common.pseudo import patient_ref

CONSULT_FEE = {"CARDIOLOGY": 900, "DERMATOLOGY": 700, "GENERAL-MEDICINE": 500, "ORTHOPAEDICS": 800,
               "PAEDIATRICS": 600, "ENT": 600}
LAB_PRICE = {"CBC": 350, "HB": 150, "K": 250, "GLU": 120, "TROP": 1200, "CREAT": 300, "PLT": 200}
BED_PER_DAY = {"general": 2500, "icu": 12000, "maternity": 4000, "paediatric": 3000}
REQUIRED_DOCS = {"opd": ["id_proof", "policy_card", "prescription"],
                 "ipd": ["id_proof", "policy_card", "discharge_summary", "lab_reports", "pre_authorisation"]}


class Charge(db.Base):
    __tablename__ = "charges"
    id = Column(Integer, primary_key=True, autoincrement=True)
    patient_id = Column(String(16), index=True)
    source_event = Column(String(40))
    code = Column(String(40))
    description = Column(String(120))
    qty = Column(Integer, default=1)
    unit_price = Column(Float)
    kind = Column(String(8), default="opd")
    invoice_id = Column(String(16), nullable=True)
    created_at = Column(DateTime(timezone=True), default=db.now)


class Invoice(db.Base):
    __tablename__ = "invoices"
    invoice_id = Column(String(16), primary_key=True)
    patient_id = Column(String(16), index=True)
    type = Column(String(8))
    items = Column(JSON)
    total = Column(Float)
    paid = Column(Float, default=0)
    status = Column(String(16), default="issued")
    created_at = Column(DateTime(timezone=True), default=db.now)


app = create_app("billing-service")


def add_charge(s, env, code, desc, price, qty=1, kind="opd"):
    s.add(Charge(patient_id=env["data"].get("patient_id"), source_event=env["event_id"], code=code, description=desc,
                 qty=qty, unit_price=price, kind=kind))


@on("AppointmentBooked")
def on_booked(s, env):
    dept = (env["data"].get("department") or "general-medicine").upper()
    add_charge(s, env, f"CONSULT-{dept}", f"Consultation - {dept.title()}", CONSULT_FEE.get(dept, 500))


@on("LabResultReady")
def on_lab(s, env):
    for t in env["data"].get("tests", []):
        add_charge(s, env, f"LAB-{t}", f"Lab test {t}", LAB_PRICE.get(t, 200))


@on("MedicationDispensed")
def on_meds(s, env):
    for it in env["data"].get("items", []):
        add_charge(s, env, it["drug_id"], f"Medicine {it['drug_id']}", it.get("unit_price", 5), it.get("qty", 1))


@on("PatientAdmitted")
def on_admit(s, env):
    saga.labels(**L(step="charges_recorded")).inc()


@on("PatientDischarged")
def on_discharge(s, env):
    d = env["data"]
    if d.get("status") == "admission_cancelled":
        return  # compensation: no stay charges for a cancelled admission
    ward = d.get("ward", "general")
    add_charge(s, env, f"BED-{ward.upper()}", f"Bed - {ward} ward", BED_PER_DAY.get(ward, 2500),
               max(1, int(d.get("days", 1))), kind="ipd")


@on("EncounterClosed")
def on_closed(s, env):
    pass  # consultation already charged on booking; kept for walk-ins without appointment


def inv_out(i: Invoice):
    return {"invoice_id": i.invoice_id, "patient_id": i.patient_id, "patient_ref": patient_ref(i.patient_id),
            "type": i.type, "items": i.items, "total": i.total, "paid": i.paid, "balance": round(i.total - i.paid, 2),
            "status": i.status, "created_at": i.created_at}


@app.get("/v1/charges", tags=["billing"])
def charges(patient_id: str, s=Depends(db.get_db), u=Depends(require_role("billing_officer", "administrator", "patient", "service"))):
    check_patient_scope(u, patient_id, "GET /v1/charges")
    return [{"id": c.id, "code": c.code, "description": c.description, "qty": c.qty, "unit_price": c.unit_price,
             "amount": c.qty * c.unit_price, "kind": c.kind, "invoiced": c.invoice_id}
            for c in s.query(Charge).filter(Charge.patient_id == patient_id).order_by(Charge.id)]


class InvoiceIn(BaseModel):
    patient_id: str
    type: str = Field(default="opd", pattern="^(opd|ipd)$")


@app.post("/v1/invoices", status_code=201, tags=["billing"])
def create_invoice(body: InvoiceIn, s=Depends(db.get_db), u=Depends(require_role("billing_officer", "administrator", "service"))):
    open_ = s.query(Charge).filter(Charge.patient_id == body.patient_id, Charge.invoice_id.is_(None)).all()
    if not open_:
        raise AppError("VALIDATION_ERROR", "no uninvoiced charges for this patient", 409)
    inv = Invoice(invoice_id=db.new_id("INV"), patient_id=body.patient_id, type=body.type)
    items = [{"code": c.code, "description": c.description, "qty": c.qty, "unit_price": c.unit_price,
              "amount": round(c.qty * c.unit_price, 2)} for c in open_]
    inv.items, inv.total = items, round(sum(x["amount"] for x in items), 2)
    for c in open_:
        c.invoice_id = inv.invoice_id
    s.add(inv)
    publish(s, "InvoiceGenerated", {"invoice_id": inv.invoice_id, "amount": inv.total, "type": inv.type,
                                    "patient_id": inv.patient_id}, inv.patient_id)
    s.commit()
    invoices.labels(**L(type=body.type)).inc()
    if body.type == "ipd":
        saga.labels(**L(step="invoiced")).inc()
    record_restricted_access(u, "invoice.create", body.patient_id)
    return inv_out(inv)


@app.get("/v1/invoices", tags=["billing"])
def list_invoices(patient_id: str | None = None, s=Depends(db.get_db), u=Depends(current_user)):
    if u.role == "patient":
        patient_id = u.patient_id
    elif u.role not in ("billing_officer", "administrator", "service"):
        deny(u, "GET /v1/invoices")
    q = s.query(Invoice)
    if patient_id:
        q = q.filter(Invoice.patient_id == patient_id)
    return [inv_out(i) for i in q.order_by(Invoice.created_at.desc()).limit(50)]


@app.get("/v1/invoices/{iid}", tags=["billing"])
def get_invoice(iid: str, s=Depends(db.get_db), u=Depends(current_user)):
    i = s.get(Invoice, iid)
    if not i:
        raise NotFound("invoice")
    check_patient_scope(u, i.patient_id, "GET /v1/invoices/{id}")
    if u.role not in ("patient", "billing_officer", "administrator", "service"):
        deny(u, "GET /v1/invoices/{id}")
    return inv_out(i)


class PaymentIn(BaseModel):
    invoice_id: str
    amount: float = Field(gt=0)


@app.post("/v1/payments", tags=["billing"])
def pay(body: PaymentIn, s=Depends(db.get_db), u=Depends(require_role("billing_officer", "patient"))):
    i = s.get(Invoice, body.invoice_id)
    if not i:
        raise NotFound("invoice")
    check_patient_scope(u, i.patient_id, "POST /v1/payments")
    i.paid = round(i.paid + body.amount, 2)
    i.status = "paid" if i.paid >= i.total else "part_paid"
    publish(s, "PaymentReceived", {"invoice_id": i.invoice_id, "amount": body.amount, "patient_id": i.patient_id},
            i.patient_id)
    s.commit()
    return inv_out(i)


class ClaimIn(BaseModel):
    invoice_id: str
    documents: list[str] = []


def precheck(inv: Invoice, documents: list[str]):
    findings = []
    for d in REQUIRED_DOCS[inv.type]:
        if d not in documents:
            findings.append({"type": "missing_document", "item": d, "source": "tariff-and-claims.md#required-documents"})
    for it in inv.items:
        if not it["code"] or it["amount"] <= 0:
            findings.append({"type": "coding_issue", "item": it["code"], "source": "tariff-and-claims.md#coding-rules"})
    if inv.type == "ipd" and inv.total > 50000 and "pre_authorisation" not in documents:
        findings.append({"type": "pre_auth_required", "item": "pre_authorisation",
                         "source": "insurance-policy.md#pre-authorisation"})
    return findings


@app.post("/v1/claims/precheck", tags=["claims"])
def claim_precheck(body: ClaimIn, s=Depends(db.get_db), u=Depends(require_role("billing_officer", "service"))):
    """Mock insurer rules. Findings list missing items before submission."""
    i = s.get(Invoice, body.invoice_id)
    if not i:
        raise NotFound("invoice")
    f = precheck(i, body.documents)
    return {"invoice_id": i.invoice_id, "ok": not f, "findings": f, "insurer": "MockInsure (synthetic)"}


if __name__ == "__main__":
    run("app.main:app")
