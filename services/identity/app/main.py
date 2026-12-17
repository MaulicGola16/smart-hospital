"""Identity and Access service: sign-in, short-lived JWTs with role claim, roles, sign-in audit."""
import bcrypt
from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import Boolean, Column, String

from common import db
from common.app import create_app, run
from common.auth import ROLES, current_user, issue_token, require_role
from common.config import JWT_TTL_MIN, env
from common.errors import AppError
from common.logging import event
from common.metrics import L, auth_failures, logins


class UserRow(db.Base):
    __tablename__ = "users"
    username = Column(String(64), primary_key=True)
    password_hash = Column(String(100))
    role = Column(String(32))
    display_name = Column(String(64))
    patient_id = Column(String(32), nullable=True)
    doctor_id = Column(String(32), nullable=True)
    active = Column(Boolean, default=True)


SEED = [("patient1", "patient", "Patient One", "P-1001", None), ("patient2", "patient", "Patient Two", "P-1002", None),
        ("reception1", "receptionist", "Reception Desk", None, None), ("doctor1", "doctor", "Dr. Derm (D-1)", None, "D-1"),
        ("nurse1", "nurse", "Nurse Station", None, None), ("labtech1", "lab_technician", "Lab Tech", None, None),
        ("pharm1", "pharmacist", "Pharmacist", None, None), ("billing1", "billing_officer", "Billing Officer", None, None),
        ("admin1", "administrator", "Hospital Admin", None, None), ("sre1", "sre", "On-call SRE", None, None)]

app = create_app("identity-service", consume=False)


@app.on_event("startup")
def seed():
    pw = bcrypt.hashpw(env("SEED_PASSWORD", "Passw0rd!").encode(), bcrypt.gensalt(rounds=6)).decode()
    with db.SessionLocal() as s:
        for u, role, name, pid, did in SEED:
            if not s.get(UserRow, u):
                s.add(UserRow(username=u, password_hash=pw, role=role, display_name=name, patient_id=pid, doctor_id=did))
        s.commit()


class Login(BaseModel):
    username: str
    password: str


@app.post("/v1/auth/login", tags=["auth"])
def login(body: Login, s=Depends(db.get_db)):
    u = s.get(UserRow, body.username)
    if not u or not u.active or not bcrypt.checkpw(body.password.encode(), u.password_hash.encode()):
        logins.labels(**L(outcome="failed")).inc()
        auth_failures.labels(**L(reason="bad_password")).inc()
        event("auth.login_failed", level=30, status=401, audit=True)
        raise AppError("AUTH_INVALID", "invalid username or password", 401)
    claims = {k: v for k, v in {"patient_id": u.patient_id, "doctor_id": u.doctor_id}.items() if v}
    token = issue_token(u.username, u.role, **claims)
    logins.labels(**L(outcome="ok")).inc()
    event("auth.login", audit=True, user_role=u.role, status=200)
    return {"access_token": token, "token_type": "bearer", "expires_in": JWT_TTL_MIN * 60, "role": u.role,
            "user_id": u.username, "display_name": u.display_name, **claims}


@app.post("/v1/auth/service-token", tags=["auth"])
def service_token(u=Depends(require_role("administrator"))):
    return {"access_token": issue_token("svc", "service", ttl_min=60)}


@app.get("/v1/auth/me", tags=["auth"])
def me(u=Depends(current_user)):
    return dict(u)


@app.get("/v1/roles", tags=["auth"])
def roles():
    return ROLES


@app.get("/v1/users", tags=["auth"])
def users(s=Depends(db.get_db), u=Depends(require_role("administrator"))):
    return [{"username": r.username, "role": r.role, "active": r.active} for r in s.query(UserRow)]


@app.post("/v1/users/{username}/disable", tags=["auth"])
def disable(username: str, s=Depends(db.get_db), u=Depends(require_role("administrator"))):
    r = s.get(UserRow, username)
    if not r:
        raise AppError("NOT_FOUND", "user not found", 404)
    r.active = False
    s.commit()
    event("user.disabled", audit=True)
    return {"username": username, "active": False}


if __name__ == "__main__":
    run("app.main:app")
