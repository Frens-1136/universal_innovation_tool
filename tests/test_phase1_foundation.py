"""Phase 1 Foundation tests: ResearchDepth, AppConfig, bounded HTTP retries, backoff, and MCP surface."""

from __future__ import annotations

from pathlib import Path

import anyio
import httpx
import pytest
from pydantic import ValidationError

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.http_client import SafeHttpClient, parse_retry_after
from universal_innovation_tool.research.models import ResearchDepth
from universal_innovation_tool.server import create_server


def test_research_depth_enum_and_config_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """AppConfig loads ResearchDepth and bounded retry defaults, and supports env overrides."""
    monkeypatch.setenv("DEFAULT_RESEARCH_DEPTH", "DEEP")
    monkeypatch.setenv("HTTP_MAX_RETRIES", "3")
    monkeypatch.setenv("HTTP_RETRY_BACKOFF_SECONDS", "0.25")
    monkeypatch.setenv("HTTP_MAX_RETRY_AFTER_SECONDS", "5.0")

    cfg = AppConfig.load(env_file=tmp_path / "nonexistent.env")
    assert cfg.default_research_depth == ResearchDepth.DEEP
    assert cfg.http_max_retries == 3
    assert cfg.http_retry_backoff_seconds == 0.25
    assert cfg.http_max_retry_after_seconds == 5.0

    default_cfg = AppConfig()
    assert default_cfg.default_research_depth == ResearchDepth.STANDARD
    assert default_cfg.http_max_retries == 2

    with pytest.raises(ValidationError):
        AppConfig(http_max_retries=99)

    with pytest.raises(ValidationError):
        AppConfig(default_research_depth="invalid_mode")  # type: ignore[arg-type]


def test_parse_retry_after_seconds_and_clamping() -> None:
    """Retry-After header parses numeric seconds and clamps to configured ceiling."""
    assert parse_retry_after(None, max_seconds=10.0) is None
    assert parse_retry_after("", max_seconds=10.0) is None
    assert parse_retry_after("not-a-date", max_seconds=10.0) is None
    assert parse_retry_after("3", max_seconds=10.0) == 3.0
    assert parse_retry_after("120", max_seconds=10.0) == 10.0
    assert parse_retry_after("-5", max_seconds=10.0) == 0.0


def test_http_retry_succeeds_after_transient_503_and_respects_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Transient 503 responses retry up to http_max_retries with exponential backoff."""
    attempts = 0
    sleep_calls: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    monkeypatch.setattr("universal_innovation_tool.http_client.asyncio.sleep", fake_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, text="Recovered")

    cfg = AppConfig(
        respect_robots_txt=False,
        rate_limit_per_second=20.0,
        http_max_retries=2,
        http_retry_backoff_seconds=0.5,
    )
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

    async def _run() -> None:
        resp = await client.fetch_text("https://example.com/transient")
        assert resp.status_code == 200
        assert resp.text == "Recovered"

    anyio.run(_run)
    assert attempts == 3
    # Exponential backoff: 0.5 * 2^0 = 0.5, 0.5 * 2^1 = 1.0 (rate limiter may also sleep ~0.05s)
    backoff_sleeps = [d for d in sleep_calls if d >= 0.4]
    assert backoff_sleeps == [0.5, 1.0]


def test_http_429_respects_retry_after_and_raises_when_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP 429 respects Retry-After header and raises RATE_LIMIT_EXCEEDED once retries exhaust."""
    attempts = 0
    sleep_calls: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    monkeypatch.setattr("universal_innovation_tool.http_client.asyncio.sleep", fake_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, headers={"Retry-After": "2"})

    cfg = AppConfig(
        respect_robots_txt=False,
        rate_limit_per_second=20.0,
        http_max_retries=2,
        http_retry_backoff_seconds=0.25,
        http_max_retry_after_seconds=5.0,
    )
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

    async def _run() -> None:
        with pytest.raises(ToolError) as exc_info:
            await client.fetch_text("https://example.com/rate-limited")
        assert exc_info.value.code == ErrorCode.RATE_LIMIT_EXCEEDED
        assert exc_info.value.details["attempts"] == 3

    anyio.run(_run)
    assert attempts == 3
    retry_after_sleeps = [d for d in sleep_calls if d >= 1.0]
    assert retry_after_sleeps == [2.0, 2.0]


def test_http_timeout_retries_and_raises_after_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeouts retry up to http_max_retries and then raise ToolError(TIMEOUT)."""
    attempts = 0
    sleep_calls: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    monkeypatch.setattr("universal_innovation_tool.http_client.asyncio.sleep", fake_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out", request=request)

    cfg = AppConfig(
        respect_robots_txt=False,
        rate_limit_per_second=20.0,
        http_max_retries=2,
        http_retry_backoff_seconds=0.1,
    )
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

    async def _run() -> None:
        with pytest.raises(ToolError) as exc_info:
            await client.fetch_text("https://example.com/slow")
        assert exc_info.value.code == ErrorCode.TIMEOUT
        assert exc_info.value.details["attempts"] == 3

    anyio.run(_run)
    assert attempts == 3
    backoff_sleeps = [d for d in sleep_calls if d >= 0.09]
    assert backoff_sleeps == pytest.approx([0.1, 0.2])


def test_permanent_http_errors_403_and_404_are_never_retried() -> None:
    """Permanent HTTP errors (403, 404) must return immediately without retrying."""
    calls: dict[str, int] = {"/forbidden": 0, "/missing": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls[request.url.path] += 1
        if request.url.path == "/forbidden":
            return httpx.Response(403, text="Forbidden")
        return httpx.Response(404, text="Not Found")

    cfg = AppConfig(
        respect_robots_txt=False,
        rate_limit_per_second=20.0,
        http_max_retries=3,
    )
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

    async def _run() -> None:
        r403 = await client.fetch_text("https://example.com/forbidden")
        assert r403.status_code == 403
        r404 = await client.fetch_text("https://example.com/missing")
        assert r404.status_code == 404

    anyio.run(_run)
    assert calls["/forbidden"] == 1
    assert calls["/missing"] == 1


def test_existing_mcp_tools_resources_and_prompts_preserved(tmp_path: Path) -> None:
    """All original 24 MCP tools, 4 resources, and 7 prompts remain preserved."""
    cfg = AppConfig(storage_path=tmp_path / "mcp.db", log_level="WARNING")
    server = create_server(cfg)

    async def _run() -> None:
        tools = await server.list_tools()
        resources = await server.list_resources()
        prompts = await server.list_prompts()
        assert len(tools) >= 24
        assert len(resources) >= 4
        assert len(prompts) >= 7

    anyio.run(_run)
