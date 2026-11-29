"""Phase 3 & 4 tests: Universal Research Engine, Market, Competitor, and Trend analyzers."""

from __future__ import annotations

import anyio
import httpx

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.http_client import SafeHttpClient
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import ResearchDomain


def _mock_registry() -> ConnectorRegistry:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "html_url": "https://github.com/acme/note-app",
                            "full_name": "acme/note-app",
                            "description": "Local-first markdown notes",
                            "stargazers_count": 900,
                            "forks_count": 50,
                            "open_issues_count": 20,
                            "language": "Python",
                            "updated_at": "2026-10-10T00:00:00Z",
                            "license": {"spdx_id": "MIT"},
                        }
                    ]
                },
            )
        if host == "hn.algolia.com":
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "999",
                            "title": "Why local-first note apps need better sync",
                            "url": "https://example.com/sync",
                            "points": 150,
                            "num_comments": 65,
                            "created_at": "2026-10-11T00:00:00Z",
                        }
                    ]
                },
            )
        if host == "example.com" and request.url.path == "/app":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=(
                    "<html><head><title>NotePro</title></head>"
                    "<body><h1>Offline Sync</h1><h2>End-to-End Encryption</h2>"
                    "<p>Pro plan is $12/month.</p></body></html>"
                ),
            )
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    return ConnectorRegistry(cfg, http_client=client)


def test_research_engine_extracts_verified_facts_and_pricing() -> None:
    engine = UniversalResearchEngine(_mock_registry())

    async def _run() -> None:
        brief = await engine.research(
            "local-first notes",
            domain=ResearchDomain.SAAS,
            urls=["https://example.com/app"],
        )
        assert brief.confidence_indicator in {"medium", "high"}
        assert any("$12/month" in p for p in brief.pricing)
        assert "Offline Sync" in brief.features
        assert len(brief.verified_facts) >= 2
        assert len(brief.assumptions_and_estimates) >= 1

    anyio.run(_run)


def test_competitor_market_and_trend_analyzers() -> None:
    engine = UniversalResearchEngine(_mock_registry())

    async def _run() -> None:
        comp = await engine.analyze_competitors("local-first notes")
        assert len(comp.competitors) == 1
        assert len(comp.market_discussions) == 1

        mkt = await engine.analyze_market("local-first markdown notes")
        assert len(mkt.existing_players) >= 1
        assert len(mkt.demand_signals) >= 1

        trends = await engine.discover_trends("local-first notes")
        assert len(trends.signals) >= 2

    anyio.run(_run)


def test_research_engine_handles_empty_results_gracefully() -> None:
    def empty_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host in {"api.github.com", "hn.algolia.com"}:
            return httpx.Response(200, json={"items": [], "hits": []})
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(empty_handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        brief = await engine.research("xyznonexistenttopic123")
        assert brief.confidence_indicator == "insufficient"
        assert brief.verified_facts == []
        assert any("No public sources were retrieved" in w for w in brief.warnings)

    anyio.run(_run)
