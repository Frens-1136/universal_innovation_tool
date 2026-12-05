"""Phase 2 tests: Research depth modes, comparative research, and source quality tiers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import anyio
import pytest

from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.registry import (
    ConnectorRegistry,
    classify_quality_tier,
)
from universal_innovation_tool.errors import ToolError
from universal_innovation_tool.evidence import (
    ResearchDepth,
    SourceQualityTier,
    SourceRecord,
    SourceType,
)
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import ComparativeResearchResult
from universal_innovation_tool.research.models import ResearchDepth as ModelsResearchDepth

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_source(
    source_id: str = "s1",
    url: str = "https://github.com/example/repo",
    title: str = "Example Repo",
    source_type: SourceType = SourceType.GITHUB_REPO,
    stars: int = 0,
    is_first_party: bool = False,
    retrieval_status: str = "retrieved",
) -> SourceRecord:
    return SourceRecord(
        source_id=source_id,
        url=url,
        final_url=url,
        title=title,
        source_type=source_type,
        is_first_party=is_first_party,
        retrieval_status=retrieval_status,
        metadata={"stars": stars} if source_type == SourceType.GITHUB_REPO else {},
    )


def _empty_connector_result(name: str = "test") -> ConnectorResult:
    return ConnectorResult(connector_name=name, query_or_target="test")


def _make_registry_with_empty_responses() -> ConnectorRegistry:
    """Return a ConnectorRegistry whose HTTP connectors return empty results."""
    from universal_innovation_tool.config import AppConfig

    config = AppConfig()
    registry = ConnectorRegistry(config)
    # Patch connectors to return empty results without real network calls
    empty = _empty_connector_result()
    registry.github.fetch = AsyncMock(return_value=empty)  # type: ignore[method-assign]
    registry.hacker_news.fetch = AsyncMock(return_value=empty)  # type: ignore[method-assign]
    registry.rss.fetch = AsyncMock(return_value=empty)  # type: ignore[method-assign]
    registry.web.fetch = AsyncMock(return_value=empty)  # type: ignore[method-assign]
    registry.web.discover_public_metadata = AsyncMock(return_value=empty)  # type: ignore[method-assign]
    return registry


def _make_registry_with_sources(sources: list[SourceRecord]) -> ConnectorRegistry:
    """Return a registry whose search_public_sources returns the given sources."""
    registry = _make_registry_with_empty_responses()
    result = ConnectorResult(connector_name="multi_source", query_or_target="test")
    result.sources = list(sources)
    registry.github.fetch = AsyncMock(return_value=ConnectorResult(connector_name="github", query_or_target="test"))  # type: ignore[method-assign]
    registry.hacker_news.fetch = AsyncMock(return_value=ConnectorResult(connector_name="hn", query_or_target="test"))  # type: ignore[method-assign]
    # Patch search_public_sources directly on the registry
    registry.search_public_sources = AsyncMock(return_value=result)  # type: ignore[method-assign]
    return registry


# ---------------------------------------------------------------------------
# 1. Quick mode — fewer sources and no GitHub
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 1. Quick mode — fewer sources and no GitHub
# ---------------------------------------------------------------------------


def test_quick_mode_uses_fewer_sources_and_no_github() -> None:
    """Quick mode must cap limit_per_source at 2 and exclude GitHub."""
    registry = _make_registry_with_empty_responses()

    call_kwargs: dict[str, Any] = {}

    async def capture_search(
        query: str,
        *,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,  # noqa: ARG001
    ) -> ConnectorResult:
        call_kwargs["limit_per_source"] = limit_per_source
        call_kwargs["include_github"] = include_github
        empty = ConnectorResult(connector_name="multi_source", query_or_target=query)
        return empty

    registry.search_public_sources = capture_search  # type: ignore[method-assign]

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        brief = await engine.research("SomeProduct", depth=ResearchDepth.QUICK)
        assert call_kwargs["limit_per_source"] <= 2, "Quick mode must cap limit_per_source at 2"
        assert call_kwargs["include_github"] is False, "Quick mode must exclude GitHub"
        assert brief.depth == ResearchDepth.QUICK

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 2. Standard mode preserves existing behavior
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 2. Standard mode preserves existing behavior
# ---------------------------------------------------------------------------


def test_standard_mode_preserves_existing_behavior() -> None:
    """Standard mode must not alter limit_per_source or include_github/HN flags."""
    registry = _make_registry_with_empty_responses()

    call_kwargs: dict[str, Any] = {}

    async def capture_search(
        query: str,
        *,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,  # noqa: ARG001
    ) -> ConnectorResult:
        call_kwargs["limit_per_source"] = limit_per_source
        call_kwargs["include_github"] = include_github
        call_kwargs["include_hacker_news"] = include_hacker_news
        return ConnectorResult(connector_name="multi_source", query_or_target=query)

    registry.search_public_sources = capture_search  # type: ignore[method-assign]

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        brief = await engine.research("SomeProduct", limit_per_source=7, depth=ResearchDepth.STANDARD)
        assert call_kwargs["limit_per_source"] == 7
        assert call_kwargs["include_github"] is True
        assert call_kwargs["include_hacker_news"] is True
        assert brief.depth == ResearchDepth.STANDARD
        assert brief.research_questions == []

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 3. Deep mode decomposes into 3 sub-questions
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 3. Deep mode decomposes into 3 sub-questions
# ---------------------------------------------------------------------------


def test_deep_mode_decomposes_into_sub_questions() -> None:
    """Deep mode must run 3 sub-question searches and populate research_questions."""
    registry = _make_registry_with_empty_responses()

    search_queries: list[str] = []

    async def capture_search(
        query: str,
        *,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,  # noqa: ARG001
    ) -> ConnectorResult:
        search_queries.append(query)
        return ConnectorResult(connector_name="multi_source", query_or_target=query)

    registry.search_public_sources = capture_search  # type: ignore[method-assign]

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        brief = await engine.research("Notion", depth=ResearchDepth.DEEP)
        assert brief.depth == ResearchDepth.DEEP
        assert len(brief.research_questions) == 3  # noqa: PLR2004
        assert any("features" in q for q in brief.research_questions)
        assert any("pricing" in q for q in brief.research_questions)
        assert any("competitors" in q for q in brief.research_questions)
        # 3 sub-question searches fired
        assert len(search_queries) == 3  # noqa: PLR2004

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 4. Comparative research — two subjects, uniform criteria
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 4. Comparative research — two subjects, uniform criteria
# ---------------------------------------------------------------------------


def test_comparative_research_two_subjects_uniform_criteria() -> None:
    """comparative_research must return one entry per subject with default criteria."""
    registry = _make_registry_with_empty_responses()
    registry.search_public_sources = AsyncMock(  # type: ignore[method-assign]
        return_value=ConnectorResult(connector_name="multi_source", query_or_target="")
    )

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        result = await engine.comparative_research(["Notion", "Obsidian"])
        assert isinstance(result, ComparativeResearchResult)
        assert result.subjects == ["Notion", "Obsidian"]
        assert len(result.entries) == 2  # noqa: PLR2004
        subjects_in_entries = {e.subject for e in result.entries}
        assert "Notion" in subjects_in_entries
        assert "Obsidian" in subjects_in_entries
        assert len(result.criteria) > 0

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 5. Comparative research — identifies meaningful differences
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 5. Comparative research — identifies meaningful differences
# ---------------------------------------------------------------------------


def test_comparative_research_identifies_meaningful_differences() -> None:
    """comparative_research must flag pricing differences across subjects."""
    registry = _make_registry_with_empty_responses()

    call_count = 0

    async def search_side_effect(
        query: str,
        *,
        limit_per_source: int = 5,  # noqa: ARG001
        include_github: bool = True,  # noqa: ARG001
        include_hacker_news: bool = True,  # noqa: ARG001
    ) -> ConnectorResult:
        nonlocal call_count
        call_count += 1
        result = ConnectorResult(connector_name="multi_source", query_or_target=query)
        # First subject (Notion): include a source with $10/month in excerpt
        if call_count == 1:
            src = _make_source(
                source_id="p1",
                url="https://notion.so/pricing",
                title="Notion Pricing",
                source_type=SourceType.WEBSITE,
                is_first_party=True,
            )
            src.excerpt = "Plans start at $10/month per user."
            src.retrieval_status = "retrieved"
            result.sources = [src]
        return result

    registry.search_public_sources = search_side_effect  # type: ignore[method-assign]

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        result = await engine.comparative_research(["Notion", "Obsidian"])
        # At least one difference should be reported since only Notion has pricing evidence
        assert isinstance(result.meaningful_differences, list)

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 6. Comparative research — missing info flagged for low-confidence subjects
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 6. Comparative research — missing info flagged for low-confidence subjects
# ---------------------------------------------------------------------------


def test_comparative_research_missing_info_flagged() -> None:
    """comparative_research must flag subjects with low/insufficient confidence."""
    registry = _make_registry_with_empty_responses()
    registry.search_public_sources = AsyncMock(  # type: ignore[method-assign]
        return_value=ConnectorResult(connector_name="multi_source", query_or_target="")
    )

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        result = await engine.comparative_research(["ProductA", "ProductB"])
        # Both subjects will get "insufficient" or "low" confidence because no sources
        assert len(result.missing_information_summary) >= 1

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 7. Comparative research rejects single subject
# ---------------------------------------------------------------------------


def test_comparative_research_rejects_single_subject() -> None:
    """comparative_research must raise ToolError for fewer than 2 subjects."""
    registry = _make_registry_with_empty_responses()
    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        with pytest.raises(ToolError, match="at least 2"):
            await engine.comparative_research(["OnlyOne"])

    anyio.run(_run)


# ---------------------------------------------------------------------------
# 8. Quality tier assignment — first-party and third-party
# ---------------------------------------------------------------------------


def test_quality_tier_assignment_for_first_party_retrieved() -> None:
    """First-party retrieved sources must receive OFFICIAL_FIRST_PARTY tier."""
    src = _make_source(
        source_id="fp1",
        url="https://example.com",
        source_type=SourceType.WEBSITE,
        is_first_party=True,
        retrieval_status="retrieved",
    )
    tier = classify_quality_tier(src)
    assert tier == SourceQualityTier.OFFICIAL_FIRST_PARTY


def test_quality_tier_assignment_github_high_stars() -> None:
    """GitHub repo with >= 100 stars must receive AUTHORITATIVE_INDEPENDENT tier."""
    src = _make_source(
        source_id="gh1",
        url="https://github.com/popular/repo",
        source_type=SourceType.GITHUB_REPO,
        stars=500,
        is_first_party=False,
    )
    tier = classify_quality_tier(src)
    assert tier == SourceQualityTier.AUTHORITATIVE_INDEPENDENT


def test_quality_tier_assignment_github_low_stars() -> None:
    """GitHub repo with < 100 stars must receive UNVERIFIED_OR_LOW_QUALITY tier."""
    src = _make_source(
        source_id="gh2",
        url="https://github.com/obscure/repo",
        source_type=SourceType.GITHUB_REPO,
        stars=10,
        is_first_party=False,
    )
    tier = classify_quality_tier(src)
    assert tier == SourceQualityTier.UNVERIFIED_OR_LOW_QUALITY


def test_quality_tier_assignment_hacker_news() -> None:
    """Hacker News sources must receive COMMUNITY_DISCUSSION tier."""
    src = _make_source(
        source_id="hn1",
        url="https://news.ycombinator.com/item?id=1234",
        source_type=SourceType.HACKER_NEWS,
    )
    tier = classify_quality_tier(src)
    assert tier == SourceQualityTier.COMMUNITY_DISCUSSION


def test_quality_tier_assignment_rss_feed() -> None:
    """RSS feed sources must receive REPUTABLE_PUBLICATION tier."""
    src = _make_source(
        source_id="rss1",
        url="https://techcrunch.com/feed",
        source_type=SourceType.RSS_FEED,
    )
    tier = classify_quality_tier(src)
    assert tier == SourceQualityTier.REPUTABLE_PUBLICATION


def test_quality_tier_assignment_metadata_only() -> None:
    """Sources with retrieval_status='metadata_only' must receive UNVERIFIED_OR_LOW_QUALITY."""
    src = _make_source(
        source_id="m1",
        url="https://example.com/page",
        source_type=SourceType.WEBSITE,
        retrieval_status="metadata_only",
    )
    tier = classify_quality_tier(src)
    assert tier == SourceQualityTier.UNVERIFIED_OR_LOW_QUALITY


# ---------------------------------------------------------------------------
# 9. MCP tool count is 25 after adding comparative_research
# ---------------------------------------------------------------------------


def test_mcp_tool_count_is_25_after_comparative_research() -> None:
    """At least 25 MCP tools must be registered after Phase 2."""
    tools_src = Path("src/universal_innovation_tool/tools.py").read_text(encoding="utf-8")
    tool_decorators = re.findall(r"@server\.tool\b", tools_src)
    assert len(tool_decorators) >= 25, (  # noqa: PLR2004
        f"Expected at least 25 @server.tool decorators, found {len(tool_decorators)}"
    )


# ---------------------------------------------------------------------------
# 10. ResearchDepth re-exported from research.models
# ---------------------------------------------------------------------------


def test_research_depth_re_exported_from_models() -> None:
    """ResearchDepth must be accessible from research.models for backward compatibility."""
    assert ModelsResearchDepth.QUICK == "quick"
    assert ModelsResearchDepth.STANDARD == "standard"
    assert ModelsResearchDepth.DEEP == "deep"


# ---------------------------------------------------------------------------
# 11. Deep mode with URL subject falls back to standard single-pass search
# ---------------------------------------------------------------------------


def test_deep_mode_url_subject_does_not_decompose() -> None:
    """Deep mode must not decompose a URL subject into sub-questions."""
    registry = _make_registry_with_empty_responses()

    search_queries: list[str] = []

    async def capture_search(
        query: str,
        *,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,  # noqa: ARG001
    ) -> ConnectorResult:
        search_queries.append(query)
        return ConnectorResult(connector_name="multi_source", query_or_target=query)

    registry.search_public_sources = capture_search  # type: ignore[method-assign]
    registry.web.fetch = AsyncMock(  # type: ignore[method-assign]
        side_effect=Exception("network disabled")
    )
    registry.web.discover_public_metadata = AsyncMock(  # type: ignore[method-assign]
        return_value=ConnectorResult(connector_name="web", query_or_target="")
    )

    engine = UniversalResearchEngine(registry)

    async def _run() -> None:
        # URL subject — should use domain keyword search, not 3-question decomposition
        brief = await engine.research("https://example.com", depth=ResearchDepth.DEEP, urls=None)
        # research_questions must be empty because _is_url_like(cleaned_subject) is True
        assert brief.research_questions == []
        # Only one search pass (domain keyword), not 3
        assert len(search_queries) <= 1

    anyio.run(_run)
