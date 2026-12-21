from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.config import get_settings

REDACTED_KEYS = frozenset(
    {
        "llm_api_key",
        "api_key",
        "authorization",
        "password",
        "token",
        "secret",
        "description",
        "raw_description",
        "email",
        "cpf",
        "phone",
    }
)


def _sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in fields.items():
        if key.lower() in REDACTED_KEYS:
            sanitized[key] = "[REDACTED]"
        else:
            sanitized[key] = value
    return sanitized


def get_structured_logger(name: str = "glpi_triage_agent") -> logging.Logger:
    logger = logging.getLogger(name)
    configured_level = getattr(logging, get_settings().log_level, logging.INFO)
    if not isinstance(configured_level, int):
        configured_level = logging.INFO
    if not logger.handlers:
        # Always log to stderr so MCP stdio transport on stdout stays clean.
        handler = logging.StreamHandler(stream=sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.propagate = False
    logger.setLevel(configured_level)
    return logger


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    payload = {
        "ts": datetime.now(UTC).isoformat(),
        "event": event,
        **_sanitize_fields(fields),
    }
    logger.info(json.dumps(payload, default=str, ensure_ascii=False))
