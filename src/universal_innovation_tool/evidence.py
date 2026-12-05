"""Evidence verification and source provenance models."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from enum import StrEnum

from pydantic import BaseModel, Field


def parse_publication_date(value: str | None) -> datetime | None:
    """Parse common ISO 8601 or RFC 2822 publication timestamps into UTC datetimes."""
    if not value or not value.strip():
        return None
    raw = value.strip()
    try:
        iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (TypeError, ValueError):
        pass
    if len(raw) == 4 and raw.isdigit():
        try:
            return datetime(int(raw), 1, 1, tzinfo=UTC)
        except ValueError:
            return None
    return None


def is_historical_date(
    value: str | None,
    *,
    max_age_days: int = 730,
    now: datetime | None = None,
) -> bool:
    """Return True if a publication date is older than max_age_days (default 2 years)."""
    parsed = parse_publication_date(value)
    if parsed is None:
        return False
    ref = now or datetime.now(UTC)
    return (ref - parsed) > timedelta(days=max_age_days)


class ResearchDepth(StrEnum):
    """Configurable research depth modes."""

    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"


class VerificationStatus(StrEnum):
    """Explicit verification status for every claim or finding."""

    VERIFIED = "Verified"
    SUPPORTED = "Supported"
    UNVERIFIED = "Unverified"
    CONFLICTING = "Conflicting"
    ESTIMATED = "Estimated"
    ASSUMPTION = "Assumption"
    UNKNOWN = "Unknown"


class SourceQualityTier(StrEnum):
    """Five-tier source quality classification."""

    OFFICIAL_FIRST_PARTY = "official_first_party"
    AUTHORITATIVE_INDEPENDENT = "authoritative_independent"
    REPUTABLE_PUBLICATION = "reputable_publication"
    COMMUNITY_DISCUSSION = "community_discussion"
    UNVERIFIED_OR_LOW_QUALITY = "unverified_or_low_quality"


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
    retrieval_status: str = "retrieved"
    is_first_party: bool = False
    quality_tier: SourceQualityTier = SourceQualityTier.UNVERIFIED_OR_LOW_QUALITY
    relevance_score: float = Field(default=1.0, ge=0.0, le=1.0)
    is_historical: bool = False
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
    is_first_party: bool = False
    is_historical: bool = False
    contradicting_urls: list[str] = Field(default_factory=list)
    notes: str = ""


class ConfidenceAssessment(BaseModel):
    """Transparent, factor-by-factor confidence assessment for a research run."""

    level: str
    score: float = Field(ge=0.0, le=1.0)
    factors: dict[str, str | int | float | bool] = Field(default_factory=dict)
    rationale: list[str] = Field(default_factory=list)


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
        is_first_party=source.is_first_party,
        is_historical=source.is_historical,
    )


_PAID_SIGNAL_RE = re.compile(
    r"(?:\$\s*[1-9]\d*(?:[.,]\d+)?|subscription|paid plan|enterprise plan|per month|per seat)",
    re.I,
)
_FREE_SIGNAL_RE = re.compile(
    r"\b(?:100% free|completely free|free and open[- ]source|mit license|apache[- ]2\.0|no paid plan)\b",
    re.I,
)
_DISCONTINUED_RE = re.compile(
    r"\b(?:discontinued|shut down|shutdown|deprecated|archived|no longer maintained|end of life)\b",
    re.I,
)
_ACTIVE_RE = re.compile(
    r"\b(?:actively maintained|new release|launched|latest version|v\d+\.\d+|general availability)\b",
    re.I,
)


def _mark_conflicting(
    evidence: list[EvidenceItem],
    urls_a: list[str],
    urls_b: list[str],
    note: str,
) -> None:
    """Annotate matching EvidenceItems with CONFLICTING status, contradicting_urls, and notes."""
    set_a = set(urls_a)
    set_b = set(urls_b)
    for ev in evidence:
        if not ev.source_url:
            continue
        if ev.source_url in set_a:
            ev.verification_status = VerificationStatus.CONFLICTING
            for u in urls_b:
                if u not in ev.contradicting_urls:
                    ev.contradicting_urls.append(u)
            ev.notes = f"{ev.notes}; {note}".strip("; ")
        elif ev.source_url in set_b:
            ev.verification_status = VerificationStatus.CONFLICTING
            for u in urls_a:
                if u not in ev.contradicting_urls:
                    ev.contradicting_urls.append(u)
            ev.notes = f"{ev.notes}; {note}".strip("; ")


def detect_contradictions(
    evidence: list[EvidenceItem],
    sources: list[SourceRecord],
) -> list[str]:
    """Detect conflicting pricing or lifecycle signals across retrieved sources and annotate evidence."""
    contradictions: list[str] = []

    paid_urls: list[str] = []
    free_urls: list[str] = []
    discontinued_urls: list[str] = []
    active_urls: list[str] = []

    for src in sources:
        if src.retrieval_status != "retrieved":
            continue
        url = src.final_url or src.url
        blob = f"{src.title} {src.excerpt} {src.metadata.get('body_preview', '')}"
        has_paid = bool(_PAID_SIGNAL_RE.search(blob))
        has_free = bool(_FREE_SIGNAL_RE.search(blob))
        if has_paid and not has_free:
            paid_urls.append(url)
        elif has_free and not has_paid:
            free_urls.append(url)

        has_disc = bool(_DISCONTINUED_RE.search(blob))
        has_act = bool(_ACTIVE_RE.search(blob))
        if has_disc and not has_act:
            discontinued_urls.append(url)
        elif has_act and not has_disc:
            active_urls.append(url)

    if paid_urls and free_urls:
        note = (
            f"Conflicting pricing/licensing signals: paid pricing mentioned in {paid_urls[0]} "
            f"vs free/open-source-only signals in {free_urls[0]}."
        )
        contradictions.append(note)
        _mark_conflicting(evidence, paid_urls, free_urls, note)

    if discontinued_urls and active_urls:
        note = (
            f"Conflicting lifecycle status signals: discontinued/archived mentioned in "
            f"{discontinued_urls[0]} vs active maintenance/release signals in {active_urls[0]}."
        )
        contradictions.append(note)
        _mark_conflicting(evidence, discontinued_urls, active_urls, note)

    return contradictions


def assess_confidence(
    sources: list[SourceRecord],
    *,
    first_party_count: int = 0,
    urls_requested: bool = False,
    domain: str = "general",
    contradiction_count: int = 0,
) -> ConfidenceAssessment:
    """Compute an explainable, evidence-based confidence assessment with factor breakdown."""
    if not sources:
        return ConfidenceAssessment(
            level="insufficient",
            score=0.0,
            factors={
                "source_count": 0,
                "first_party_sources": 0,
                "third_party_sources": 0,
                "avg_relevance": 0.0,
                "recent_sources": 0,
                "historical_sources": 0,
                "contradiction_count": contradiction_count,
                "urls_requested": urls_requested,
                "domain": domain,
            },
            rationale=["No public sources were retrieved."],
        )

    source_count = len(sources)
    third_party_count = max(0, source_count - first_party_count)
    avg_rel = round(sum(s.relevance_score for s in sources) / source_count, 3)
    recent_count = sum(1 for s in sources if not s.is_historical)
    historical_count = source_count - recent_count

    rationale: list[str] = []

    if first_party_count == 0:
        if urls_requested or domain == "website":
            level = "insufficient" if avg_rel < 0.4 else "low"
            rationale.append(
                "Zero first-party sources retrieved for a URL/website target; confidence capped at low/insufficient."
            )
        elif avg_rel < 0.35:
            level = "insufficient"
            rationale.append(f"Average source relevance ({avg_rel}) is below 0.35 with zero first-party sources.")
        elif source_count >= 3 and avg_rel >= 0.6 and recent_count >= 2:
            level = "medium"
            rationale.append(
                "Zero first-party sources retrieved; confidence capped at medium despite strong third-party signals."
            )
        else:
            level = "low"
            rationale.append("Zero first-party sources retrieved and limited recent third-party coverage.")
    elif source_count >= 3 and avg_rel >= 0.6 and recent_count >= 1:
        level = "high"
        rationale.append(
            f"First-party evidence ({first_party_count} source(s)) corroborated by {source_count} total "
            f"sources (avg relevance {avg_rel}, {recent_count} recent)."
        )
    elif source_count >= 2 and avg_rel >= 0.4:
        level = "medium"
        rationale.append(
            f"First-party evidence present ({first_party_count} source(s)) "
            f"with moderate coverage ({source_count} sources)."
        )
    else:
        level = "low"
        rationale.append("Limited source count or low average relevance.")

    # Compute transparent numeric score in [0.0, 1.0]
    base_score = min(0.45, 0.15 * min(source_count, 3))
    rel_component = 0.30 * avg_rel
    first_party_bonus = 0.20 if first_party_count > 0 else 0.0
    recency_bonus = 0.05 if recent_count > 0 else 0.0
    score = base_score + rel_component + first_party_bonus + recency_bonus

    if first_party_count == 0:
        score = min(score, 0.59)

    if contradiction_count > 0:
        penalty = min(0.30, 0.15 * contradiction_count)
        score = max(0.0, score - penalty)
        if level == "high":
            level = "medium"
        rationale.append(
            f"Detected {contradiction_count} contradiction(s) across sources; applied confidence penalty."
        )

    if historical_count > 0 and recent_count == 0:
        rationale.append("All retrieved sources are historical (>2 years old).")

    return ConfidenceAssessment(
        level=level,
        score=round(min(1.0, max(0.0, score)), 3),
        factors={
            "source_count": source_count,
            "first_party_sources": first_party_count,
            "third_party_sources": third_party_count,
            "avg_relevance": avg_rel,
            "recent_sources": recent_count,
            "historical_sources": historical_count,
            "contradiction_count": contradiction_count,
            "urls_requested": urls_requested,
            "domain": domain,
        },
        rationale=rationale,
    )
