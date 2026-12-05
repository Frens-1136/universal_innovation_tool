"""Base connector interfaces and result containers."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod

from pydantic import BaseModel, Field

from universal_innovation_tool.evidence import EvidenceItem, SourceRecord


def make_source_id(url: str) -> str:
    """Create a deterministic short identifier for a source URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


class ConnectorResult(BaseModel):
    """Standardized output returned by any research connector."""

    connector_name: str
    query_or_target: str
    sources: list[SourceRecord] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    failures: list[dict[str, str | int | None]] = Field(default_factory=list)
    http_statuses: dict[str, int | str] = Field(default_factory=dict)


class ResearchConnector(ABC):
    """Abstract base class for all public research connectors."""

    name: str

    @abstractmethod
    async def fetch(self, query_or_target: str, *, limit: int = 5) -> ConnectorResult:
        """Retrieve public sources and grounded evidence items for a query or URL."""
