"""Phase 3 regression tests for search queries, filtering, error handling, ideas, and reports."""

from __future__ import annotations

import anyio
import httpx
import pytest

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.registry import (
    ConnectorRegistry,
    build_search_queries,
    deduplicate_sources,
)
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import SourceRecord, SourceType
from universal_innovation_tool.http_client import SafeHttpClient
from universal_innovation_tool.innovation.engine import InnovationEngine
from universal_innovation_tool.innovation.models import IdeaCategory
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import ResearchDomain
from universal_innovation_tool.server import create_server


def test_build_search_queries_removes_stop_words_and_no_suffix() -> None:
    queries = build_search_queries(
        "Latest trends in AI-powered productivity tools and opportunities for small developers"
    )
    assert len(queries) >= 2
    assert all("website product" not in q for q in queries)
    assert "ai-powered" in queries[0] or "productivity" in queries[0]


def test_multi_word_fallback_and_irrelevant_filtering() -> None:
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q") or request.url.params.get("query") or ""
        seen_queries.append(q)
        if request.url.host == "api.github.com":
            # Only return results on the broader 3-keyword fallback
            if len(q.split()) <= 3:
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "html_url": "https://github.com/dev/ai-notes",
                                "full_name": "dev/ai-notes",
                                "description": "Productivity tool for small developers",
                                "stargazers_count": 120,
                                "forks_count": 10,
                                "open_issues_count": 2,
                                "language": "Python",
                            },
                            {
                                "html_url": "https://github.com/random/unrelated-recipe",
                                "full_name": "random/unrelated-recipe",
                                "description": "Cooking recipes collection",
                                "stargazers_count": 500,
                                "forks_count": 20,
                                "open_issues_count": 0,
                                "language": "Markdown",
                            },
                        ]
                    },
                )
            return httpx.Response(200, json={"items": []})
        if request.url.host == "hn.algolia.com":
            return httpx.Response(200, json={"hits": []})
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        brief = await engine.research(
            "AI productivity tools small developers",
            domain=ResearchDomain.WEBSITE,
        )
        # Fallback succeeded and irrelevant cooking repo was filtered out
        assert len(brief.sources) == 1
        assert brief.sources[0].metadata["full_name"] == "dev/ai-notes"
        assert all("website product" not in sq for sq in seen_queries)

    anyio.run(_run)


def test_deduplicate_sources_removes_trailing_slash_duplicates() -> None:
    s1 = SourceRecord(
        source_id="a1",
        url="https://example.com/tool",
        final_url="https://example.com/tool/",
        title="Tool",
        source_type=SourceType.USER_URL,
    )
    s2 = SourceRecord(
        source_id="a2",
        url="https://example.com/tool",
        final_url="https://example.com/tool",
        title="Tool Duplicate",
        source_type=SourceType.USER_URL,
    )
    deduped = deduplicate_sources([s1, s2])
    assert len(deduped) == 1


def test_competitor_analyzer_separates_products_and_discussions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "html_url": "https://github.com/org/research-ai",
                            "full_name": "org/research-ai",
                            "description": "AI research assistant platform",
                            "stargazers_count": 200,
                            "forks_count": 15,
                            "open_issues_count": 4,
                            "language": "Python",
                        }
                    ]
                },
            )
        if request.url.host == "hn.algolia.com":
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "555",
                            "title": "Ask HN: Best AI research platform?",
                            "points": 50,
                            "num_comments": 22,
                        }
                    ]
                },
            )
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        comp = await engine.analyze_competitors("AI research platform")
        assert len(comp.competitors) == 1
        assert comp.competitors[0].competitor_type == "product_or_repo"
        assert len(comp.market_discussions) == 1
        assert comp.market_discussions[0].competitor_type == "community_discussion"

    anyio.run(_run)


def test_http_errors_429_timeout_and_connect_error() -> None:
    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)

    def handle_429(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    def handle_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def handle_conn(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async def _run() -> None:
        c429 = SafeHttpClient(cfg, transport=httpx.MockTransport(handle_429), resolve_dns=False)
        with pytest.raises(ToolError) as e1:
            await c429.fetch_text("https://example.com/a")
        assert e1.value.code == ErrorCode.RATE_LIMIT_EXCEEDED

        cto = SafeHttpClient(cfg, transport=httpx.MockTransport(handle_timeout), resolve_dns=False)
        with pytest.raises(ToolError) as e2:
            await cto.fetch_text("https://example.com/b")
        assert e2.value.code == ErrorCode.TIMEOUT

        cconn = SafeHttpClient(cfg, transport=httpx.MockTransport(handle_conn), resolve_dns=False)
        with pytest.raises(ToolError) as e3:
            await cconn.fetch_text("https://example.com/c")
        assert e3.value.code == ErrorCode.CONNECTION_FAILURE

    anyio.run(_run)


def test_missing_optional_search_api_key_warns_cleanly() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [], "hits": []})

    cfg = AppConfig(
        respect_robots_txt=False,
        optional_search_provider="tavily",
        optional_search_api_key="",
    )
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    reg = ConnectorRegistry(cfg, http_client=client)

    async def _run() -> None:
        res = await reg.search_public_sources("developer tools")
        assert any("without an API key" in w for w in res.warnings)

    anyio.run(_run)


def test_idea_generator_uses_complete_names_and_differentiation() -> None:
    cfg = AppConfig(respect_robots_txt=False)
    engine = InnovationEngine(UniversalResearchEngine(ConnectorRegistry(cfg)))
    ideas = engine.generate_ideas(
        "Useful AI-powered web tools that a solo developer can build with a limited budget",
        category=IdeaCategory.WEB_TOOL,
        count=3,
    )
    assert len(ideas) == 3
    names = [i.name for i in ideas]
    assert len(set(names)) == 3
    assert all("solo  —" not in n for n in names)
    assert all(i.differentiation for i in ideas)
    assert all("Generated hypothesis" in i.hypothesis_status for i in ideas)


def test_report_without_saving_and_streamable_http_app(tmp_path: object) -> None:
    from pathlib import Path

    cfg = AppConfig(storage_path=Path(str(tmp_path)) / "test.db", log_level="WARNING")
    server = create_server(cfg)
    # Verify streamable_http_app builds cleanly alongside stdio
    http_app = server.streamable_http_app()
    assert http_app is not None

    async def _run() -> None:
        res = await server.call_tool(
            "generate_research_report",
            {
                "title": "QA Verification Report",
                "executive_summary": "Verified report structure.",
                "research_objective": "Confirm no disk write when save_locally=False.",
                "confidence_indicator": "medium",
                "verified_facts": ["Fact 1"],
                "assumptions": ["Assumption 1"],
                "missing_evidence": ["Pricing data"],
                "save_locally": False,
            },
        )
        assert not res.is_error

    anyio.run(_run)
