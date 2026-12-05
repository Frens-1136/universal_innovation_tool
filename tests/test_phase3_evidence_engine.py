"""Phase 3 tests: Evidence Engine (VerificationStatus.UNKNOWN, contradiction detection, ConfidenceAssessment)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import anyio

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.evidence import (
    ConfidenceAssessment,
    EvidenceItem,
    SourceRecord,
    SourceType,
    VerificationStatus,
    assess_confidence,
    detect_contradictions,
    make_evidence_from_source,
)
from universal_innovation_tool.research.engine import UniversalResearchEngine, _compute_confidence
from universal_innovation_tool.research.models import ResearchDomain


def _src(
    source_id: str,
    url: str,
    *,
    title: str = "Source",
    excerpt: str = "",
    source_type: SourceType = SourceType.WEBSITE,
    is_first_party: bool = False,
    relevance_score: float = 0.8,
    is_historical: bool = False,
    retrieval_status: str = "retrieved",
) -> SourceRecord:
    return SourceRecord(
        source_id=source_id,
        url=url,
        final_url=url,
        title=title,
        source_type=source_type,
        excerpt=excerpt,
        is_first_party=is_first_party,
        relevance_score=relevance_score,
        is_historical=is_historical,
        retrieval_status=retrieval_status,
    )


def test_verification_status_unknown_and_evidence_fields() -> None:
    """VerificationStatus.UNKNOWN and EvidenceItem.contradicting_urls / notes exist."""
    assert VerificationStatus.UNKNOWN == "Unknown"
    ev = EvidenceItem(
        claim="Pricing is unverified",
        source_title="Example",
        source_url="https://example.com",
        source_type=SourceType.WEBSITE,
        verification_status=VerificationStatus.UNKNOWN,
    )
    assert ev.contradicting_urls == []
    assert ev.notes == ""


def test_detect_contradictions_pricing_conflict() -> None:
    """Conflicting paid vs free/open-source signals mark EvidenceItems as CONFLICTING."""
    s1 = _src("s1", "https://example.com/pricing", excerpt="Plans start at $29 per month.")
    s2 = _src("s2", "https://github.com/org/repo", excerpt="100% free and open-source MIT license.")
    ev1 = make_evidence_from_source("Paid subscription", s1)
    ev2 = make_evidence_from_source("Free open source", s2)

    contradictions = detect_contradictions([ev1, ev2], [s1, s2])

    assert len(contradictions) == 1
    assert "Conflicting pricing/licensing" in contradictions[0]
    assert ev1.verification_status == VerificationStatus.CONFLICTING
    assert ev2.verification_status == VerificationStatus.CONFLICTING
    assert "https://github.com/org/repo" in ev1.contradicting_urls
    assert "https://example.com/pricing" in ev2.contradicting_urls
    assert ev1.notes != ""


def test_detect_contradictions_lifecycle_conflict() -> None:
    """Conflicting discontinued vs actively maintained signals are detected."""
    s1 = _src("s1", "https://news.example.com/old", excerpt="The project was discontinued and archived.")
    s2 = _src("s2", "https://example.com/blog", excerpt="Actively maintained with v2.1 launched.")
    ev1 = make_evidence_from_source("Discontinued", s1)
    ev2 = make_evidence_from_source("Active", s2)

    contradictions = detect_contradictions([ev1, ev2], [s1, s2])

    assert len(contradictions) == 1
    assert "Conflicting lifecycle status" in contradictions[0]
    assert ev1.verification_status == VerificationStatus.CONFLICTING
    assert ev2.verification_status == VerificationStatus.CONFLICTING


def test_detect_contradictions_ignores_unretrieved_sources() -> None:
    """Sources that were not retrieved must not trigger contradictions."""
    s1 = _src("s1", "https://example.com/a", excerpt="Subscription $19/month", retrieval_status="blocked_403")
    s2 = _src("s2", "https://example.com/b", excerpt="100% free", retrieval_status="retrieved")
    ev1 = make_evidence_from_source("A", s1)
    ev2 = make_evidence_from_source("B", s2)

    contradictions = detect_contradictions([ev1, ev2], [s1, s2])
    assert contradictions == []
    assert ev1.verification_status != VerificationStatus.CONFLICTING


def test_assess_confidence_empty_sources() -> None:
    """Empty sources produce insufficient confidence with score 0.0 and factor breakdown."""
    assessment = assess_confidence([], urls_requested=True, domain="website")
    assert isinstance(assessment, ConfidenceAssessment)
    assert assessment.level == "insufficient"
    assert assessment.score == 0.0
    assert assessment.factors["source_count"] == 0
    assert assessment.factors["urls_requested"] is True
    assert assessment.rationale


def test_assess_confidence_caps_without_first_party_and_matches_helper() -> None:
    """Zero first-party sources cap score <= 0.59 and match _compute_confidence."""
    sources = [
        _src("1", "https://hn.example/1", source_type=SourceType.HACKER_NEWS, relevance_score=0.8),
        _src("2", "https://hn.example/2", source_type=SourceType.HACKER_NEWS, relevance_score=0.8),
        _src("3", "https://github.com/a/b", source_type=SourceType.GITHUB_REPO, relevance_score=0.8),
    ]
    assessment = assess_confidence(sources, first_party_count=0, domain="general")
    assert assessment.level == "medium"
    assert assessment.score <= 0.59
    assert _compute_confidence(sources, first_party_count=0, domain=ResearchDomain.GENERAL) == "medium"


def test_assess_confidence_contradiction_downgrades_high_to_medium() -> None:
    """Contradictions reduce score and downgrade 'high' confidence to 'medium'."""
    sources = [
        _src("1", "https://example.com", is_first_party=True, relevance_score=0.9),
        _src("2", "https://example.com/docs", is_first_party=True, relevance_score=0.9),
        _src("3", "https://github.com/a/b", source_type=SourceType.GITHUB_REPO, relevance_score=0.8),
    ]
    clean = assess_confidence(sources, first_party_count=2, contradiction_count=0)
    conflicted = assess_confidence(sources, first_party_count=2, contradiction_count=1)

    assert clean.level == "high"
    assert conflicted.level == "medium"
    assert conflicted.score < clean.score
    assert any("contradiction" in r.lower() for r in conflicted.rationale)


def test_research_engine_populates_confidence_assessment_and_contradictions() -> None:
    """UniversalResearchEngine.research() attaches confidence_assessment and contradictions."""
    cfg = AppConfig()
    registry = ConnectorRegistry(cfg)
    s1 = _src("s1", "https://example.com/pricing", excerpt="Enterprise plan $49 per month.", is_first_party=True)
    s2 = _src(
        "s2",
        "https://github.com/example/tool",
        title="Example Tool",
        excerpt="Free and open-source MIT license tool.",
        source_type=SourceType.GITHUB_REPO,
        relevance_score=0.9,
    )
    ev1 = make_evidence_from_source("Paid pricing", s1)
    ev2 = make_evidence_from_source("Free open-source", s2)

    pub_res = ConnectorResult(
        connector_name="multi_source",
        query_or_target="example tool",
        sources=[s1, s2],
        evidence=[ev1, ev2],
    )
    registry.search_public_sources = AsyncMock(return_value=pub_res)  # type: ignore[method-assign]

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        brief = await engine.research("example tool")
        assert brief.confidence_assessment is not None
        assert brief.confidence_assessment.level == brief.confidence_indicator
        assert len(brief.contradictions) == 1
        assert brief.confidence_assessment.factors["contradiction_count"] == 1
        assert any("Conflicting pricing/licensing" in w for w in brief.warnings)

    anyio.run(_run)
