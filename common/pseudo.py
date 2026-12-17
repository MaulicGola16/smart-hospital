"""Pseudonymous patient references: keyed hash, so support staff can follow a case without identity."""
import hashlib
import hmac

from .config import PATIENT_REF_HMAC_KEY


def patient_ref(patient_id: str | None) -> str | None:
    if not patient_id:
        return None
    digest = hmac.new(PATIENT_REF_HMAC_KEY.encode(), str(patient_id).encode(), hashlib.sha256).hexdigest()
    return "p_" + digest[:10]
