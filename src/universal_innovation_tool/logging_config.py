"""Stderr-only logging configuration with secret redaction."""

from __future__ import annotations

import logging
import re
import sys

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(api[_-]?key\s*[=:]\s*)([^\s,;'\"]+)", re.IGNORECASE),
    re.compile(r"(bearer\s+)([A-Za-z0-9\-._~+/]+=*)", re.IGNORECASE),
    re.compile(r"(token\s*[=:]\s*)([^\s,;'\"]+)", re.IGNORECASE),
    re.compile(r"(password\s*[=:]\s*)([^\s,;'\"]+)", re.IGNORECASE),
    re.compile(r"(secret\s*[=:]\s*)([^\s,;'\"]+)", re.IGNORECASE),
)


def redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Redact common credential patterns and explicit secret strings from text."""
    result = text
    for secret in extra_secrets:
        if secret and len(secret) >= 4:
            result = result.replace(secret, "***REDACTED***")
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(r"\1***REDACTED***", result)
    return result


class SecretRedactingFilter(logging.Filter):
    """Logging filter that redacts secrets before records are emitted."""

    def __init__(self, extra_secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._extra_secrets = extra_secrets

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg, self._extra_secrets)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(arg, self._extra_secrets) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v, self._extra_secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging(
    level: str = "INFO",
    extra_secrets: tuple[str, ...] = (),
) -> logging.Logger:
    """Configure package logger to write exclusively to stderr (preserving stdout for MCP)."""
    logger = logging.getLogger("universal_innovation_tool")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    # Replace existing handlers so repeated calls stay clean.
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(logger.level)
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    handler.addFilter(SecretRedactingFilter(extra_secrets=extra_secrets))
    logger.addHandler(handler)
    return logger
