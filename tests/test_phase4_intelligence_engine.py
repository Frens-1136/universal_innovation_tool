"""Phase 4 tests: Intelligence Engine (competitor matrix, business model analysis, market methodology)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import anyio

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.evidence import SourceRecord, SourceType
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import (
    BusinessModelAnalysis,
    CompetitorAnalysisResult,
    MarketAnalysisResult,
)


def _make_registry_with_sources(sources: list[SourceRecord]) -> ConnectorRegistry:
    cfg = AppConfig()
    registry = ConnectorRegistry(cfg)
    res = ConnectorResult(connector_name="multi_source", query_or_target="test", sources=sources)
    registry.search_public_sources = AsyncMock(return_value=res)  # type: ignore[method-assign]
    return registry


def test_competitor_analysis_populates_comparison_matrix_and_feature_gaps() -> None:
    """analyze_competitors() returns comparison_matrix rows and feature_gaps."""
    sources = [
        SourceRecord(
            source_id="gh1",
            url="https://github.com/acme/widget",
            final_url="https://github.com/acme/widget",
            title="acme/widget",
            source_type=SourceType.GITHUB_REPO,
            excerpt="Open-source widget toolkit",
            metadata={"stars": 250, "forks": 40, "language": "Python"},
        ),
        SourceRecord(
            source_id="hn1",
            url="https://news.ycombinator.com/item?id=999",
            final_url="https://news.ycombinator.com/item?id=999",
            title="Show HN: Widget Pro",
            source_type=SourceType.HACKER_NEWS,
            excerpt="Discussion of Widget Pro",
            metadata={"points": 80, "num_comments": 15},
        ),
    ]
    engine = UniversalResearchEngine(_make_registry_with_sources(sources))

    async def _run() -> None:
        result = await engine.analyze_competitors("widget")
        assert isinstance(result, CompetitorAnalysisResult)
        assert len(result.comparison_matrix) == 2  # noqa: PLR2004
        assert result.comparison_matrix[0].traction_summary != ""
        assert len(result.feature_gaps) >= 1

    anyio.run(_run)


def test_business_model_analysis_separates_confirmed_possible_and_unknown() -> None:
    """analyze_business_model() distinguishes confirmed first-party models from third-party possibilities."""
    sources = [
        SourceRecord(
            source_id="fp1",
            url="https://acme.test/pricing",
            final_url="https://acme.test/pricing",
            title="Acme Pricing",
            source_type=SourceType.USER_URL,
            is_first_party=True,
            excerpt="Starter plan $15/month, Pro subscription available.",
        ),
        SourceRecord(
            source_id="hn1",
            url="https://news.ycombinator.com/item?id=101",
            final_url="https://news.ycombinator.com/item?id=101",
            title="Acme discussion",
            source_type=SourceType.HACKER_NEWS,
            is_first_party=False,
            excerpt="Acme also explores a marketplace fee for plugins.",
        ),
    ]
    engine = UniversalResearchEngine(_make_registry_with_sources(sources))

    async def _run() -> None:
        bm = await engine.analyze_business_model("acme")
        assert isinstance(bm, BusinessModelAnalysis)
        assert len(bm.confirmed_models) >= 1
        assert any("marketplace" in p.lower() for p in bm.possible_models)
        assert any("unit economics" in u.lower() for u in bm.unknown_aspects)

    anyio.run(_run)


def test_business_model_analysis_marks_unverified_when_no_first_party_or_pricing() -> None:
    """analyze_business_model() never fabricates confirmed monetization when unverified."""
    sources = [
        SourceRecord(
            source_id="hn1",
            url="https://news.ycombinator.com/item?id=202",
            final_url="https://news.ycombinator.com/item?id=202",
            title="MysteryTool launch",
            source_type=SourceType.HACKER_NEWS,
            is_first_party=False,
            excerpt="MysteryTool uses a freemium approach according to commenters.",
        ),
    ]
    engine = UniversalResearchEngine(_make_registry_with_sources(sources))

    async def _run() -> None:
        bm = await engine.analyze_business_model("MysteryTool")
        assert bm.confirmed_models == []
        assert any("not verified" in u.lower() for u in bm.unknown_aspects)
        assert any("freemium" in p.lower() for p in bm.possible_models)

    anyio.run(_run)


def test_market_analysis_populates_methodology_limitations_and_confidence() -> None:
    """analyze_market() includes explicit estimate_methodology, limitations, and confidence_indicator."""
    sources = [
        SourceRecord(
            source_id="hn1",
            url="https://news.ycombinator.com/item?id=303",
            final_url="https://news.ycombinator.com/item?id=303",
            title="AI workflow market discussion",
            source_type=SourceType.HACKER_NEWS,
            is_historical=True,
            excerpt="Demand for AI workflow automation.",
            metadata={"points": 120, "num_comments": 45},
        ),
    ]
    engine = UniversalResearchEngine(_make_registry_with_sources(sources))

    async def _run() -> None:
        market = await engine.analyze_market("AI workflow")
        assert isinstance(market, MarketAnalysisResult)
        assert "Derived from" in market.estimate_methodology
        assert len(market.limitations) >= 2  # noqa: PLR2004
        assert any("historical" in lim.lower() for lim in market.limitations)
        assert market.confidence_indicator in {"insufficient", "low", "medium", "high"}

    anyio.run(_run)
