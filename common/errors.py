"""Error taxonomy (section 7.9) and consistent error format {"error": {code, message, correlation_id}}."""
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import context
from .logging import event


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def NotFound(what="resource"):
    return AppError("NOT_FOUND", f"{what} not found", 404)


def Conflict(msg):
    return AppError("DB_CONFLICT", msg, 409)


def Forbidden(msg="forbidden"):
    return AppError("AUTH_FORBIDDEN", msg, 403)


def _body(code, message):
    return {"error": {"code": code, "message": message, "correlation_id": context.correlation_id.get()}}


def _record(code):
    try:
        from opentelemetry import trace
        span = trace.get_current_span()
        span.set_attribute("error.code", code)
    except Exception:
        pass


def install(app):
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        _record(exc.code)
        event("request.error", level=30 if exc.status < 500 else 40, error_code=exc.code, status=exc.status,
              operation=f"{request.method} {request.url.path}")
        return JSONResponse(_body(exc.code, exc.message), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        _record("VALIDATION_ERROR")
        fields = [".".join(str(x) for x in e.get("loc", [])) for e in exc.errors()]
        return JSONResponse(_body("VALIDATION_ERROR", f"invalid input: {', '.join(fields)}"), status_code=422)

    from sqlalchemy.exc import IntegrityError, SQLAlchemyError

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc):
        _record("DB_CONFLICT")
        return JSONResponse(_body("DB_CONFLICT", "conflicting concurrent change"), status_code=409)

    @app.exception_handler(SQLAlchemyError)
    async def _db(request: Request, exc):
        _record("DB_ERROR")
        event("db.error", level=40, error_code="DB_ERROR", exception=type(exc).__name__,
              operation=f"{request.method} {request.url.path}")
        return JSONResponse(_body("DB_ERROR", "database temporarily unavailable, retry"), status_code=503)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        _record("INTERNAL_ERROR")
        event("request.unhandled", level=40, error_code="INTERNAL_ERROR", exception=type(exc).__name__,
              operation=f"{request.method} {request.url.path}")
        return JSONResponse(_body("INTERNAL_ERROR", "internal error"), status_code=500)
