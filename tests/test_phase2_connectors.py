"""Phase 2 tests: SSRF security, rate limiting, caching, and research connectors."""

from __future__ import annotations

import anyio
import httpx
import pytest

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.github import GitHubConnector
from universal_innovation_tool.connectors.hackernews import HackerNewsConnector
from universal_innovation_tool.connectors.rss import RssConnector
from universal_innovation_tool.connectors.web import WebConnector
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import SourceType, VerificationStatus
from universal_innovation_tool.http_client import SafeHttpClient
from universal_innovation_tool.security import ensure_safe_path, validate_public_url


def test_ssrf_blocks_private_and_localhost_urls() -> None:
    blocked = [
        "http://localhost:8000/admin",
        "http://127.0.0.1/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/",
        "http://service.internal/api",
        "file:///etc/passwd",
        "http://user:pass@example.com/",
    ]
    for url in blocked:
        with pytest.raises(ToolError):
            validate_public_url(url, resolve_dns=False)

    assert validate_public_url("https://example.com/docs", resolve_dns=False) == (
        "https://example.com/docs"
    )


def test_ensure_safe_path_blocks_traversal(tmp_path: object) -> None:
    from pathlib import Path

    base = Path(str(tmp_path))
    safe = ensure_safe_path(base, Path("reports/test.md"))
    assert str(safe).startswith(str(base.resolve()))
    with pytest.raises(ToolError) as exc_info:
        ensure_safe_path(base, Path("../../outside.txt"))
    assert exc_info.value.code == ErrorCode.PERMISSION_DENIED


def test_web_connector_parses_html_and_caches() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=(
                "<html><head><title>Acme Tool</title>"
                "<meta name='description' content='Fast workflow automation'>"
                "</head><body><script>evil()</script><h1>Acme</h1>"
                "<p>Pricing starts at $19/month.</p></body></html>"
            ),
        )

    cfg = AppConfig(cache_ttl=60, rate_limit_per_second=20.0)
    client = SafeHttpClient(
        cfg, transport=httpx.MockTransport(handler), resolve_dns=False
    )
    connector = WebConnector(client)

    async def _run() -> None:
        res1 = await connector.fetch("https://example.com/product")
        res2 = await connector.fetch("https://example.com/product")
        assert len(res1.sources) == 1
        src = res1.sources[0]
        assert src.title == "Acme Tool"
        assert src.source_type == SourceType.USER_URL
        assert "evil()" not in str(src.metadata.get("body_preview", ""))
        assert res1.evidence[0].verification_status == VerificationStatus.VERIFIED
        assert len(res2.sources) == 1

    anyio.run(_run)
    # 1 robots.txt + 1 page fetch; second fetch served from cache
    assert calls == 2


def test_http_client_blocks_redirect_to_localhost() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8080/secret"})

    cfg = AppConfig(respect_robots_txt=False)
    client = SafeHttpClient(
        cfg, transport=httpx.MockTransport(handler), resolve_dns=False
    )

    async def _run() -> None:
        with pytest.raises(ToolError) as exc_info:
            await client.fetch_text("https://example.com/redirect")
        assert exc_info.value.code == ErrorCode.PERMISSION_DENIED

    anyio.run(_run)


def test_github_and_hn_and_rss_connectors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "html_url": "https://github.com/org/repo",
                            "full_name": "org/repo",
                            "description": "Open source MCP server",
                            "stargazers_count": 420,
                            "forks_count": 35,
                            "open_issues_count": 12,
                            "language": "Python",
                            "updated_at": "2026-10-01T00:00:00Z",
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
                            "objectID": "12345",
                            "title": "Ask HN: Best local MCP tools?",
                            "url": "https://news.ycombinator.com/item?id=12345",
                            "points": 88,
                            "num_comments": 41,
                            "created_at": "2026-10-02T12:00:00Z",
                        }
                    ]
                },
            )
        if request.url.path == "/feed.xml":
            return httpx.Response(
                200,
                headers={"content-type": "application/rss+xml"},
                text=(
                    "<rss version='2.0'><channel><title>News</title>"
                    "<item><title>Release 1.0</title><link>https://example.com/r1</link>"
                    "<description>Initial release</description></item>"
                    "</channel></rss>"
                ),
            )
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False)
    client = SafeHttpClient(
        cfg, transport=httpx.MockTransport(handler), resolve_dns=False
    )

    async def _run() -> None:
        gh = await GitHubConnector(client).fetch("mcp", limit=3)
        assert len(gh.sources) == 1
        assert gh.sources[0].metadata["stars"] == 420

        hn = await HackerNewsConnector(client).fetch("mcp", limit=3)
        assert len(hn.sources) == 1
        assert hn.sources[0].metadata["points"] == 88

        rss = await RssConnector(client).fetch("https://example.com/feed.xml", limit=5)
        assert len(rss.sources) == 1
        assert rss.sources[0].title == "Release 1.0"

    anyio.run(_run)
