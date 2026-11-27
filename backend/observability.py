"""Logs and error reports for a running server (5.87).

* ``setup_logging()``: messages from every ``careeradapt.*`` logger (and uvicorn's) go to the console and, when
  ``CAREERADAPT_LOG_DIR`` is set, to ``careeradapt.log`` in that folder (rotated at 5 MB, 10 files kept).
* ``request_id()`` / ``internal_error()``: every request gets an id, returned in ``X-Request-ID``. An unexpected error
  is logged with that id and the learner sees a short message carrying the same id, so a report can be matched to
  the log line. No request body, password, token or cookie is ever logged.
* ``SENTRY_DSN``: if set and the optional ``sentry-sdk`` package is installed, errors are also sent there. Nothing
  is sent anywhere when it is unset.
"""
from __future__ import annotations

import logging
import os
import secrets
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
LOG_FILE = "careeradapt.log"
_configured = False
logger = logging.getLogger("careeradapt.errors")


def setup_logging() -> Path | None:
    """Configure once per process. Returns the log file path when one is written."""
    global _configured
    if _configured:
        return _log_path()
    _configured = True
    level = getattr(logging, os.getenv("CAREERADAPT_LOG_LEVEL", "INFO").strip().upper(), logging.INFO)
    root = logging.getLogger("careeradapt")
    root.setLevel(level)
    formatter = logging.Formatter(FORMAT)
    if not any(isinstance(handler, logging.StreamHandler) and not isinstance(handler, RotatingFileHandler) for handler in root.handlers):
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)
    path = _log_path()
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=10, encoding="utf-8")
        handler.setFormatter(formatter)
        root.addHandler(handler)
        for name in ("uvicorn.error", "uvicorn.access"):
            logging.getLogger(name).addHandler(handler)
    _setup_sentry()
    return path


def _log_path() -> Path | None:
    folder = os.getenv("CAREERADAPT_LOG_DIR", "").strip()
    return Path(folder) / LOG_FILE if folder else None


def _setup_sentry() -> None:
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return
    try:
        import sentry_sdk  # optional; not in requirements.txt
    except ImportError:
        logging.getLogger("careeradapt.errors").warning("SENTRY_DSN is set but sentry-sdk is not installed; errors stay in the log only.")
        return
    from backend.config import APP_VERSION

    # send_default_pii=False: no cookies, headers with credentials or user IP addresses leave the server.
    sentry_sdk.init(dsn=dsn, release=f"careeradapt@{APP_VERSION}", environment=os.getenv("CAREERADAPT_ENV", "development"),
                    send_default_pii=False, traces_sample_rate=0.0)


def request_id(incoming: str | None) -> str:
    """Keep a well-formed id from a trusted proxy, otherwise make one."""
    if incoming and 8 <= len(incoming) <= 64 and all(ch.isalnum() or ch in "-_" for ch in incoming):
        return incoming
    return secrets.token_hex(8)


def log_unhandled(error: BaseException, rid: str, method: str, path: str) -> None:
    logger.error("Unhandled error request_id=%s %s %s", rid, method, path, exc_info=error)
