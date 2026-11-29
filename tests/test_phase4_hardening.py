"""Phase 4 hardening tests: security audit, performance/concurrency, MCP reliability, storage."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anyio
import httpx
import pytest

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.http_client import SafeHttpClient
from universal_innovation_tool.security import validate_public_url
from universal_innovation_tool.server import create_server
from universal_innovation_tool.storage import LocalStorage


def test_ssrf_blocks_ipv6_and_ipv4_mapped_ipv6() -> None:
    for url in (
        "http://[::1]/admin",
        "http://[::ffff:127.0.0.1]/secret",
        "http://[::ffff:169.254.169.254]/latest/meta-data/",
        "http://[::ffff:10.0.0.1]/internal",
    ):
        with pytest.raises(ToolError) as exc_info:
            validate_public_url(url, resolve_dns=False)
        assert exc_info.value.code == ErrorCode.PERMISSION_DENIED


def test_robots_txt_disallow_and_response_size_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        if request.url.path == "/big":
            return httpx.Response(200, text="x" * 5000)
        return httpx.Response(200, text="ok")

    cfg = AppConfig(respect_robots_txt=True, max_response_bytes=1024, rate_limit_per_second=20.0)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

    async def _run() -> None:
        with pytest.raises(ToolError) as e_rob:
            await client.fetch_text("https://example.com/private/data")
        assert e_rob.value.code == ErrorCode.PERMISSION_DENIED

        with pytest.raises(ToolError) as e_big:
            await client.fetch_text("https://example.com/big")
        assert e_big.value.code == ErrorCode.PARSING_FAILURE

    anyio.run(_run)


def test_concurrent_requests_bounded_cache_and_cancellation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=f"body:{request.url.path}")

    cfg = AppConfig(
        respect_robots_txt=False,
        max_concurrent_requests=3,
        rate_limit_per_second=20.0,
        cache_ttl=60,
    )
    client = SafeHttpClient(
        cfg,
        transport=httpx.MockTransport(handler),
        resolve_dns=False,
        max_cache_entries=2,
    )

    async def _run() -> None:
        results: list[str] = []

        async def worker(idx: int) -> None:
            resp = await client.fetch_text(f"https://example.com/p{idx}")
            results.append(resp.text)

        async with anyio.create_task_group() as tg:
            for i in range(5):
                tg.start_soon(worker, i)

        assert len(results) == 5
        assert len(client._cache) <= 2  # noqa: SLF001

        with anyio.CancelScope() as scope:
            scope.cancel()
            await client.fetch_text("https://example.com/cancelled")

    anyio.run(_run)


def test_mcp_repeated_and_invalid_tool_calls(tmp_path: Path) -> None:
    cfg = AppConfig(storage_path=tmp_path / "mcp.db", log_level="WARNING")
    server = create_server(cfg)

    async def _run() -> None:
        for _ in range(3):
            res = await server.call_tool(
                "cost_estimator",
                {"idea_name": "Reliable Tool", "complexity": "low"},
            )
            assert not res.is_error

        # Invalid score (> 10) returns structured error payload safely
        bad = await server.call_tool(
            "idea_evaluator",
            {"idea_name": "Bad Score", "scores": {"problem_severity": 15.0}},
        )
        assert bad is not None
        assert "invalid_input" in str(bad.content)

    anyio.run(_run)


def test_sqlite_concurrent_writes_and_error_handling(tmp_path: Path) -> None:
    db_path = tmp_path / "concurrent.db"
    store = LocalStorage(db_path, enabled=True)

    def write_session(i: int) -> None:
        store.record_session(f"s_{i}", f"Subject {i}", "saas", i, "medium")

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write_session, range(12)))

    sessions = store.list_recent_sessions(limit=20)
    assert len(sessions) == 12

    # Unwritable path (file used as directory) raises clean ToolError(STORAGE_ERROR)
    blocker_file = tmp_path / "not_a_dir"
    blocker_file.write_text("x", encoding="utf-8")
    with pytest.raises(ToolError) as exc_info:
        LocalStorage(blocker_file / "sub.db", enabled=True)
    assert exc_info.value.code == ErrorCode.STORAGE_ERROR
