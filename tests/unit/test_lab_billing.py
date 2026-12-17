"""Reference-range flagging and claim pre-check rules."""
import importlib.util
import os
import sys

os.environ["DATABASE_URL"] = "sqlite:///./unit_lab.db"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


lab = load("services/lab/app/main.py", "lab_main")


def test_flags():
    assert lab.flag("K", 4.2) == "normal"
    assert lab.flag("K", 5.6) == "abnormal"
    assert lab.flag("K", 7.1) == "critical"
    assert lab.flag("GLU", 30) == "critical"
    assert lab.flag("TROP", 0.9) == "critical"


def test_claim_precheck():
    billing = load("services/billing/app/main.py", "billing_main")
    inv = billing.Invoice(invoice_id="INV-1", patient_id="P-1", type="ipd",
                          items=[{"code": "BED-GENERAL", "amount": 2500}], total=2500)
    f = billing.precheck(inv, ["id_proof"])
    missing = {x["item"] for x in f}
    assert {"policy_card", "discharge_summary", "lab_reports", "pre_authorisation"} <= missing
    assert billing.precheck(inv, billing.REQUIRED_DOCS["ipd"]) == []
