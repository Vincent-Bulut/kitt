"""Logging, request tracing and last-resort error handling.

- Logs are single-line key=value records (logfmt), easy to grep and to ingest.
- Every request gets an id (X-Request-ID, taken from the client if provided)
  that is logged with the request and returned in error responses.
- Unhandled exceptions are logged with their traceback; the client only gets
  a generic message and the request id, never internal details.
"""

import logging
import os
import time
import uuid
from contextvars import ContextVar

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

#: Path of the liveness probe called every 30 s by the Docker healthcheck: logged only on failure.
HEALTH_PATH = "/health"

#: Id of the request being served, injected into every log record (``-`` outside requests).
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

log = logging.getLogger("backend.api")


class _RequestIdFilter(logging.Filter):
    """Add the current :data:`request_id_var` to each record as ``record.request_id``."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class _DowngradeLibraryErrors(logging.Filter):
    """Log third-party data-provider errors as WARNING.

    yfinance logs every unknown or delisted ticker at ERROR ("possibly delisted", "Quote not
    found"). The application already handles these (they are returned in the response `errors`),
    so they are data-quality warnings, not incidents: ERROR stays reserved for application failures.
    """

    LOGGERS = ("yfinance",)

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno == logging.ERROR and record.name.split(".")[0] in self.LOGGERS:
            record.levelno, record.levelname = logging.WARNING, "WARNING"
        return True


def configure_logging() -> None:
    """Replace the root logging handlers with a single logfmt handler on stderr.

    Records look like::

        ts=2026-01-05 10:12:00,123 level=INFO logger=backend.api request_id=3f2a9c1d0b7e msg=method=GET path="/admin/portfolios" status=200 duration_ms=12

    The level comes from the ``LOG_LEVEL`` environment variable (default ``INFO``).
    yfinance errors about unknown tickers are downgraded to WARNING
    (see :class:`_DowngradeLibraryErrors`). Called once, when :mod:`backend.api.main` is imported.
    """
    handler = logging.StreamHandler()
    handler.addFilter(_DowngradeLibraryErrors())
    handler.addFilter(_RequestIdFilter())
    handler.setFormatter(
        logging.Formatter(
            "ts=%(asctime)s level=%(levelname)s logger=%(name)s request_id=%(request_id)s msg=%(message)s"
        )
    )
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())


def install(app: FastAPI) -> None:
    """Install the request-logging middleware and the catch-all exception handler.

    * Middleware: reuses the client's ``X-Request-ID`` header or generates a 12-hex-digit
      id, stores it in :data:`request_id_var`, logs one line per request (method, path,
      status, duration; successful :data:`HEALTH_PATH` probes are not logged) and echoes the id in the ``X-Request-ID`` response header.
    * Exception handler: any exception not turned into an HTTP response is logged with
      its traceback and answered with ``500 {"detail": "Internal server error",
      "request_id": ...}`` — the exception text never reaches the client.

    Args:
        app: The FastAPI application.
    """
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id  # still readable by the exception handler below
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            duration_ms = (time.perf_counter() - start) * 1000
            if request.url.path != HEALTH_PATH or status >= 400:
                log.info(
                    'method=%s path="%s" status=%s duration_ms=%.0f',
                    request.method, request.url.path, status, duration_ms,
                )
            request_id_var.reset(token)

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        # Runs outside the middleware (ServerErrorMiddleware), after the context var was reset
        request_id = getattr(request.state, "request_id", "-")
        token = request_id_var.set(request_id)
        try:
            log.error('unhandled error on %s "%s"', request.method, request.url.path, exc_info=exc)
        finally:
            request_id_var.reset(token)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": request_id},
            headers={"X-Request-ID": request_id},
        )
