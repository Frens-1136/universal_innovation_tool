"""Evidence verification and source provenance models."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class VerificationStatus(StrEnum):
    """Explicit verification status for every claim or finding."""

    VERIFIED = "Verified"
    SUPPORTED = "Supported"
    UNVERIFIED = "Unverified"
    CONFLICTING = "Conflicting"
    ESTIMATED = "Estimated"
    ASSUMPTION = "Assumption"


class SourceType(StrEnum):
    """Normalized source categories for research provenance."""

    USER_URL = "user_url"
    OFFICIAL_DOCS = "official_docs"
    WEBSITE = "website"
    GITHUB_REPO = "github_repo"
    RSS_FEED = "rss_feed"
    HACKER_NEWS = "hacker_news"
    COMMUNITY = "community"
    DATASET = "dataset"
    SEARCH_RESULT = "search_result"
    INTERNAL_ANALYSIS = "internal_analysis"


class SourceRecord(BaseModel):
    """Metadata and extracted content summary for a retrieved public source."""

    source_id: str
    url: str
    final_url: str
    title: str
    source_type: SourceType
    status_code: int | None = None
    content_type: str = ""
    published_at: str | None = None
    retrieved_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    excerpt: str = ""
    text_length: int = 0
    domain: str = ""
    metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)


class EvidenceItem(BaseModel):
    """A single claim paired with verifiable source provenance."""

    claim: str
    source_title: str
    source_url: str | None = None
    source_type: SourceType
    published_at: str | None = None
    retrieved_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    evidence_excerpt: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED


def make_evidence_from_source(
    claim: str,
    source: SourceRecord,
    *,
    excerpt: str | None = None,
    confidence: float = 0.75,
    status: VerificationStatus = VerificationStatus.SUPPORTED,
) -> EvidenceItem:
    """Create an EvidenceItem strictly grounded in a retrieved SourceRecord."""
    snippet = (excerpt if excerpt is not None else source.excerpt)[:400].strip()
    return EvidenceItem(
        claim=claim,
        source_title=source.title or source.domain or source.url,
        source_url=source.final_url or source.url,
        source_type=source.source_type,
        published_at=source.published_at,
        retrieved_at=source.retrieved_at,
        evidence_excerpt=snippet,
        confidence=confidence,
        verification_status=status,
    )
