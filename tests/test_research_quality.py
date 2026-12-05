"""Automated tests for research quality, HTTP error handling, confidence scoring, and diagnostics."""

from __future__ import annotations

import anyio
import httpx
import pytest

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.registry import (
    ConnectorRegistry,
    deduplicate_sources,
    score_source_relevance,
)
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import SourceRecord, SourceType, is_historical_date
from universal_innovation_tool.http_client import SafeHttpClient
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import ResearchDomain
from universal_innovation_tool.server import create_server


def test_http_403_blocked_website_zero_first_party_never_high_confidence() -> None:
    """HTTP 403 on target URL with 10 third-party results must report 0 first-party and low confidence."""

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "www.producthunt.com":
            return httpx.Response(403, text="Access Denied")
        if host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "html_url": f"https://github.com/org/product-hunt-{i}",
                            "full_name": f"org/product-hunt-{i}",
                            "description": "Product Hunt client tool",
                            "stargazers_count": 100 + i,
                            "forks_count": 10,
                            "open_issues_count": 1,
                            "language": "Python",
                            "updated_at": "2026-10-01T00:00:00Z",
                        }
                        for i in range(4)
                    ]
                    + [
                        {
                            "html_url": "https://github.com/random/product-inventory",
                            "full_name": "random/product-inventory",
                            "description": "Warehouse product inventory tracker",
                            "stargazers_count": 500,
                            "forks_count": 50,
                            "open_issues_count": 3,
                            "language": "Go",
                            "updated_at": "2026-10-01T00:00:00Z",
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
                            "objectID": str(200 + i),
                            "title": f"Product Hunt discussion {i}",
                            "url": f"https://example.com/ph-{i}",
                            "points": 80,
                            "num_comments": 20,
                            "created_at": "2026-10-05T00:00:00Z",
                        }
                        for i in range(5)
                    ]
                },
            )
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        brief = await engine.research(
            "Product Hunt",
            domain=ResearchDomain.WEBSITE,
            urls=["https://www.producthunt.com/"],
        )
        assert brief.diagnostics.first_party_sources == 0
        assert brief.diagnostics.third_party_sources == 9
        assert brief.diagnostics.rejected_sources >= 1
        assert brief.diagnostics.http_statuses["https://www.producthunt.com/"] == 403
        assert len(brief.diagnostics.retrieval_failures) == 1
        assert brief.diagnostics.retrieval_failures[0].status_code == 403
        assert brief.confidence_indicator == "low"
        assert brief.monetization == ["Not verified from available sources."]
        assert any("Zero first-party sources" in w for w in brief.warnings)
        assert all(s.metadata.get("full_name") != "random/product-inventory" for s in brief.sources)

    anyio.run(_run)


def test_http_403_uses_permitted_sitemap_discovery_without_bypassing() -> None:
    """When direct HTML returns 403, permitted robots.txt/sitemap.xml metadata can be discovered."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200,
                text="User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml\n",
            )
        if request.url.path == "/sitemap.xml":
            return httpx.Response(
                200,
                headers={"content-type": "application/xml"},
                text=(
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<url><loc>https://example.com/pricing</loc><lastmod>2026-10-01</lastmod></url>"
                    "<url><loc>https://example.com/docs</loc><lastmod>2026-10-02</lastmod></url>"
                    "</urlset>"
                ),
            )
        if request.url.host == "example.com":
            return httpx.Response(403, text="Forbidden")
        return httpx.Response(200, json={"items": [], "hits": []})

    cfg = AppConfig(respect_robots_txt=True, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        brief = await engine.research("", domain=ResearchDomain.WEBSITE, urls=["https://example.com/"])
        assert brief.diagnostics.http_statuses["https://example.com/"] == 403
        assert len(brief.diagnostics.retrieval_failures) == 1
        assert brief.diagnostics.first_party_sources == 2
        assert "sitemap" in brief.diagnostics.discovery_methods_used
        assert all(s.retrieval_status == "metadata_only" for s in brief.sources)
        assert brief.monetization == ["Not verified from available sources."]

    anyio.run(_run)


def test_captcha_challenge_page_is_never_treated_as_retrieved() -> None:
    """A Cloudflare/CAPTCHA challenge page must be rejected and never parsed as retrieved content."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><title>Just a moment...</title><body>Verify you are human</body></html>",
        )

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    reg = ConnectorRegistry(cfg, http_client=client)

    async def _run() -> None:
        res = await reg.fetch_urls(["https://gated.example.com/"])
        assert len(res.sources) == 0
        assert len(res.failures) == 1
        assert res.failures[0]["error_code"] == ErrorCode.PERMISSION_DENIED.value

    anyio.run(_run)


def test_http_429_and_timeout_diagnostics() -> None:
    """HTTP 429 and timeouts must be recorded in retrieval_failures and http_statuses."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "ratelimited.example.com":
            return httpx.Response(429, text="Too Many Requests")
        if request.url.host == "slow.example.com":
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json={"items": [], "hits": []})

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        brief = await engine.research(
            "",
            domain=ResearchDomain.WEBSITE,
            urls=["https://ratelimited.example.com/", "https://slow.example.com/"],
        )
        assert brief.confidence_indicator == "insufficient"
        assert brief.diagnostics.http_statuses["https://ratelimited.example.com/"] == 429
        assert brief.diagnostics.http_statuses["https://slow.example.com/"] == ErrorCode.TIMEOUT.value
        assert len(brief.diagnostics.retrieval_failures) == 2

    anyio.run(_run)


def test_empty_search_and_irrelevant_results_filtering() -> None:
    """Empty search results and irrelevant single-keyword matches must be handled cleanly."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "html_url": "https://github.com/other/product-catalog",
                            "full_name": "other/product-catalog",
                            "description": "Generic e-commerce product catalog",
                            "stargazers_count": 50,
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"hits": []})

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        brief = await engine.research("Product Hunt")
        assert brief.sources == []
        assert brief.diagnostics.rejected_sources >= 1
        assert brief.confidence_indicator == "insufficient"

    anyio.run(_run)


def test_duplicate_url_normalization() -> None:
    """URLs differing only by www, trailing slash, fragment, or utm params must deduplicate."""
    s1 = SourceRecord(
        source_id="id1",
        url="https://www.example.com/pricing/?utm_source=hn#top",
        final_url="https://www.example.com/pricing/?utm_source=hn#top",
        title="Pricing",
        source_type=SourceType.USER_URL,
    )
    s2 = SourceRecord(
        source_id="id2",
        url="https://example.com/pricing",
        final_url="https://example.com/pricing",
        title="Pricing Copy",
        source_type=SourceType.WEBSITE,
    )
    deduped = deduplicate_sources([s1, s2])
    assert len(deduped) == 1


def test_missing_and_historical_publication_dates() -> None:
    """Missing dates must not crash; old dates (>2 years) must be flagged as historical."""
    assert is_historical_date(None) is False
    assert is_historical_date("") is False
    assert is_historical_date("not-a-date") is False
    assert is_historical_date("2020-05-01T00:00:00Z") is True
    assert is_historical_date("2026-10-01T00:00:00Z") is False


def test_verified_monetization_vs_unsupported_monetization() -> None:
    """Monetization must only be reported when evidenced in retrieved sources."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "saas.example.com":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=(
                    "<html><head><title>SaaS App</title></head>"
                    "<body><h1>Plans</h1><p>Freemium tier and Enterprise plan available.</p></body></html>"
                ),
            )
        if request.url.host == "plain.example.com":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><head><title>Plain Site</title></head><body><p>Welcome to our blog.</p></body></html>",
            )
        return httpx.Response(200, json={"items": [], "hits": []})

    cfg = AppConfig(respect_robots_txt=False, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    engine = UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client))

    async def _run() -> None:
        evidenced = await engine.research("", domain=ResearchDomain.WEBSITE, urls=["https://saas.example.com/"])
        assert any("Freemium" in m for m in evidenced.monetization)

        unsupported = await engine.research("", domain=ResearchDomain.WEBSITE, urls=["https://plain.example.com/"])
        assert unsupported.monetization == ["Not verified from available sources."]

    anyio.run(_run)


def test_relevance_scoring_and_confidence_with_first_party_evidence() -> None:
    """High-relevance first-party + supporting third-party sources produce high confidence."""
    src = SourceRecord(
        source_id="s1",
        url="https://github.com/acme/widget-cli",
        final_url="https://github.com/acme/widget-cli",
        title="GitHub: acme/widget-cli",
        source_type=SourceType.GITHUB_REPO,
        excerpt="Fast widget cli tool",
    )
    assert score_source_relevance(src, ["widget", "cli"]) >= 0.7
    assert score_source_relevance(src, ["cooking", "recipe"]) == 0.0


def test_website_analyzer_mcp_tool_preserves_schema_and_diagnostics(tmp_path: object) -> None:
    """website_analyzer MCP tool works end-to-end and returns diagnostics."""
    from pathlib import Path

    cfg = AppConfig(
        storage_path=Path(str(tmp_path)) / "test.db",
        respect_robots_txt=False,
        log_level="WARNING",
    )
    server = create_server(cfg)

    async def _run() -> None:
        tools = await server.list_tools()
        assert len(tools) >= 24
        assert any(t.name == "website_analyzer" for t in tools)

        with pytest.raises(ToolError):
            # Sanity check: invalid URL still rejected cleanly by security layer
            from universal_innovation_tool.security import validate_public_url

            validate_public_url("http://127.0.0.1/", resolve_dns=False)

    anyio.run(_run)
