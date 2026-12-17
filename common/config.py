import os


def env(name: str, default: str | None = None) -> str | None:
    v = os.getenv(name)
    return v if v not in (None, "") else default


def env_int(name: str, default: int) -> int:
    try:
        return int(env(name, str(default)))
    except ValueError:
        return default


SERVICE_NAME = env("SERVICE_NAME", "unknown-service")
VERSION = env("APP_VERSION", "1.0.0")
REVISION = env("CONTAINER_APP_REVISION", env("GIT_SHA", "local"))
JWT_SECRET = env("JWT_SECRET", "dev-only-secret-change-me-please")
JWT_ISSUER = env("JWT_ISSUER", "smarthospital-identity")
JWT_AUDIENCE = env("JWT_AUDIENCE", "smarthospital")
JWT_TTL_MIN = env_int("JWT_TTL_MINUTES", 30)
PATIENT_REF_HMAC_KEY = env("PATIENT_REF_HMAC_KEY", "dev-only-hmac-key")
HTTP_TIMEOUT = float(env("HTTP_TIMEOUT_SECONDS", "5"))
SERVICE_URL_TEMPLATE = env("SERVICE_URL_TEMPLATE", "http://{name}:8000")


def service_url(name: str) -> str:
    """Base URL of another service. Override per service with <NAME>_URL (e.g. LAB_URL)."""
    return env(name.upper().replace("-", "_") + "_URL", SERVICE_URL_TEMPLATE.format(name=name))
