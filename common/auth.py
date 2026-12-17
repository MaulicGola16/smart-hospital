"""JWT validation and role checks inside every service (defence in depth). Deny by default."""
import time
from datetime import datetime

import jwt
from fastapi import Depends, Header, Request

from . import context
from .config import JWT_AUDIENCE, JWT_ISSUER, JWT_SECRET, JWT_TTL_MIN, SERVICE_NAME
from .errors import AppError
from .logging import event
from .metrics import L, access_denied, auth_failures, audit_events, restricted_access

ROLES = ["patient", "receptionist", "doctor", "nurse", "lab_technician", "pharmacist", "billing_officer",
         "administrator", "sre", "service"]


def issue_token(sub: str, role: str, ttl_min: int = JWT_TTL_MIN, **claims) -> str:
    now = int(time.time())
    payload = {"sub": sub, "role": role, "iss": JWT_ISSUER, "aud": JWT_AUDIENCE, "iat": now,
               "exp": now + ttl_min * 60, **claims}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode(token: str) -> dict:
    return jwt.decode(token, JWT_SECRET, algorithms=["HS256"], audience=JWT_AUDIENCE, issuer=JWT_ISSUER)


class User(dict):
    @property
    def role(self): return self.get("role")
    @property
    def sub(self): return self.get("sub")
    @property
    def patient_id(self): return self.get("patient_id")


def current_user(request: Request, authorization: str | None = Header(default=None)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        auth_failures.labels(**L(reason="missing_token")).inc()
        event("auth.missing_token", level=30, operation=f"{request.method} {request.url.path}", status=401)
        raise AppError("AUTH_INVALID", "missing bearer token", 401)
    try:
        claims = decode(authorization.split(" ", 1)[1])
    except jwt.ExpiredSignatureError:
        auth_failures.labels(**L(reason="expired_token")).inc()
        event("auth.expired_token", level=30, status=401, audit=True)
        raise AppError("AUTH_INVALID", "token expired", 401)
    except jwt.PyJWTError:
        auth_failures.labels(**L(reason="invalid_token")).inc()
        event("auth.invalid_token", level=30, status=401, audit=True)
        raise AppError("AUTH_INVALID", "invalid token", 401)
    context.user_role.set(claims.get("role", "-"))
    context.auth_header.set(authorization)
    return User(claims)


def require_role(*roles: str):
    allowed = set(roles) | {"service"}

    def dep(request: Request, user: User = Depends(current_user)) -> User:
        if user.role not in allowed:
            deny(user, f"{request.method} {request.url.path}")
        return user
    return dep


def deny(user: User, operation: str, why: str = "role lacks permission"):
    access_denied.labels(**L(role=user.role or "none")).inc()
    audit_events.labels(**L(role=user.role or "none", action="access.denied")).inc()
    event("access.denied", level=30, operation=operation, status=403, audit=True, error_code="AUTH_FORBIDDEN")
    raise AppError("AUTH_FORBIDDEN", why, 403)


def check_patient_scope(user: User, patient_id: str, operation: str):
    """Patients may only touch their own records."""
    if user.role == "patient" and user.patient_id != patient_id:
        deny(user, operation, "patients may only access their own records")


def record_restricted_access(user: User, action: str, patient_id: str | None = None, purpose: str = "care"):
    """Audit every read/write of restricted (PHI) data. Persisted by the service's audit table too."""
    from .pseudo import patient_ref
    hour = datetime.now().hour
    after = "true" if hour < 7 or hour >= 21 else "false"
    restricted_access.labels(**L(role=user.role, after_hours=after)).inc()
    audit_events.labels(**L(role=user.role, action=action)).inc()
    event("audit." + action, audit=True, patient_ref=patient_ref(patient_id), operation=action)
    try:
        from .db import record_audit
        record_audit(user, action, patient_id, purpose)
    except Exception:
        pass
