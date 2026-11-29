"""Consistent error types and structured error payloads for universal_innovation_tool."""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Standardized error codes across all MCP tools and connectors."""

    INVALID_INPUT = "invalid_input"
    UNSUPPORTED_SOURCE = "unsupported_source"
    CONNECTION_FAILURE = "connection_failure"
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    TIMEOUT = "timeout"
    PARSING_FAILURE = "parsing_failure"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    STORAGE_ERROR = "storage_error"
    PERMISSION_DENIED = "permission_denied"
    INTERNAL_ERROR = "internal_error"


class ToolError(Exception):
    """Domain error with a standardized code and safe diagnostic details."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        """Serialize the error into a safe, client-friendly dictionary."""
        return {
            "ok": False,
            "error": {
                "code": self.code.value,
                "message": self.message,
                "details": self.details,
            },
        }
