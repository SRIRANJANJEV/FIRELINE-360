"""Structured logging with request context.

LOG_FORMAT=json emits one JSON object per line (timestamp, level, logger, message, request_id, user_id and any
`extra` fields). Default 'text' keeps the readable format for local development. Secrets are never logged: the
FIRMS client redacts its key, and request logs contain method, path (no query string), status and timing only.
"""
from __future__ import annotations

import contextvars
import json
import logging
import time

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
user_id_var: contextvars.ContextVar[int | None] = contextvars.ContextVar("user_id", default=None)


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        record.user_id = user_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "request_id", "user_id", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
               "level": record.levelname, "logger": record.name, "msg": record.getMessage(),
               "request_id": getattr(record, "request_id", None), "user_id": getattr(record, "user_id", None)}
        out.update({k: v for k, v in vars(record).items() if k not in self.RESERVED and not k.startswith("_")})
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def configure_logging(fmt: str = "text", level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for h in list(root.handlers):
        root.removeHandler(h)
    h = logging.StreamHandler()
    h.addFilter(ContextFilter())
    h.setFormatter(JsonFormatter() if fmt == "json" else
                   logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s"))
    root.addHandler(h)
    # uvicorn installs its own plain-text handlers before the app is imported. Route its server logs through the handler
    # above (so LOG_FORMAT=json yields only JSON lines) and drop uvicorn's access log: RequestContextMiddleware already
    # logs every request with request/user IDs and WITHOUT query strings, which uvicorn's access log would include.
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        for x in list(lg.handlers):
            lg.removeHandler(x)
        lg.propagate = True
    access = logging.getLogger("uvicorn.access")
    for x in list(access.handlers):
        access.removeHandler(x)
    access.propagate = False
    access.disabled = True
