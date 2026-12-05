"""Phase 7 edge-case and integration tests for universal_innovation_tool.

Covers:
- STDIO transport: server produces valid MCP initialize response
- server.py --port / --host CLI args are accepted and forwarded to streamable-http
- Retry/backoff: max retries respected under 429 with Retry-After header and cap
- Zero sources from GitHub and HN yields confidence_indicator == "insufficient"
- comparative_research raises ToolError for >8 subjects (e.g., 9 subjects)
- claim_verifier returns "Conflicting" status when sources disagree
- source_discovery returns quality-tiered sources
- HTTP permanent errors (403, 404) are NOT retried
- MCP server integrity: 28 tools, 7 resources, 8 prompts
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import anyio
import httpx
import pytest

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import (
    EvidenceItem,
    SourceQualityTier,
    SourceRecord,
    SourceType,
    VerificationStatus,
    assess_confidence,
    detect_contradictions,
)
from universal_innovation_tool.http_client import SafeHttpClient, parse_retry_after
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.server import create_server, main

# ---------------------------------------------------------------------------
# 1. STDIO handshake: server emits valid MCP initialize response
# ---------------------------------------------------------------------------


class TestStdioTransport:
    def test_stdio_initialize_response_is_valid_json(self) -> None:
        """Running the server via STDIO and sending initialize returns valid JSON."""
        init_msg = (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                }
            )
            + "\n"
        )

        proc = subprocess.Popen(
            [sys.executable, "-m", "universal_innovation_tool"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert proc.stdin is not None
        assert proc.stdout is not None
        proc.stdin.write(init_msg.encode())
        proc.stdin.flush()

        line = b""
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            chunk = proc.stdout.readline()
            if chunk:
                line = chunk
                break
            time.sleep(0.05)

        proc.terminate()
        proc.wait(timeout=5)

        assert line, "Server produced no output on STDIO"
        response = json.loads(line.strip())
        assert response.get("jsonrpc") == "2.0"
        assert response.get("id") == 1
        result = response.get("result", {})
        assert "protocolVersion" in result
        assert "serverInfo" in result
        assert result["serverInfo"]["name"] == "universal_innovation_tool"


# ---------------------------------------------------------------------------
# 2. server.py CLI: --port and --host are accepted and forwarded
# ---------------------------------------------------------------------------


class TestServerCLIParsing:
    def test_main_forwards_host_and_port_for_streamable_http(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """main(['--transport', 'streamable-http', '--host', ..., '--port', ...]) forwards args to server.run."""
        mock_server = MagicMock()
        monkeypatch.setattr("universal_innovation_tool.server.create_server", lambda _cfg: mock_server)

        rc = main(["--transport", "streamable-http", "--host", "0.0.0.0", "--port", "9999"])
        assert rc == 0
        mock_server.run.assert_called_once_with(
            transport="streamable-http",
            host="0.0.0.0",
            port=9999,
        )

    def test_main_defaults_to_stdio_without_host_port(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """main([]) runs stdio transport without passing host/port kwargs."""
        mock_server = MagicMock()
        monkeypatch.setattr("universal_innovation_tool.server.create_server", lambda _cfg: mock_server)

        rc = main([])
        assert rc == 0
        mock_server.run.assert_called_once_with(transport="stdio")

    def test_server_help_contains_port_and_host(self) -> None:
        """Running --help lists both --port and --host flags."""
        result = subprocess.run(
            [sys.executable, "-m", "universal_innovation_tool", "--help"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        combined = result.stdout + result.stderr
        assert "--port" in combined
        assert "--host" in combined


# ---------------------------------------------------------------------------
# 3. Retry/backoff: 429 Retry-After, capping, and permanent HTTP errors
# ---------------------------------------------------------------------------


class TestRetryBehavior:
    def test_max_retries_respected_on_429_with_retry_after(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """HTTP 429 with Retry-After retries exactly http_max_retries times then raises."""
        attempts = 0
        sleep_calls: list[float] = []

        async def fake_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        monkeypatch.setattr("universal_innovation_tool.http_client.asyncio.sleep", fake_sleep)

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(429, headers={"Retry-After": "1"}, text="rate limited")

        cfg = AppConfig(
            respect_robots_txt=False,
            rate_limit_per_second=20.0,
            http_max_retries=2,
            http_retry_backoff_seconds=0.1,
            http_max_retry_after_seconds=5.0,
        )
        client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

        async def _run() -> None:
            with pytest.raises(ToolError) as exc_info:
                await client.fetch_text("https://example.com/rate-limited")
            assert exc_info.value.code == ErrorCode.RATE_LIMIT_EXCEEDED
            assert exc_info.value.details["attempts"] == 3

        anyio.run(_run)
        assert attempts == 3, f"Expected 3 total calls (1 + 2 retries), got {attempts}"
        retry_after_sleeps = [s for s in sleep_calls if s >= 0.9]
        assert len(retry_after_sleeps) == 2

    def test_permanent_errors_not_retried(self) -> None:
        """HTTP 403 and 404 are NOT retried — only 1 attempt each."""
        for status in (403, 404):
            call_count = 0

            def handler(request: httpx.Request, s: int = status) -> httpx.Response:
                nonlocal call_count
                call_count += 1
                return httpx.Response(s, text="error")

            cfg = AppConfig(
                respect_robots_txt=False,
                rate_limit_per_second=20.0,
                http_max_retries=3,
            )
            client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

            async def _run(
                expected_status: int = status,
                http_client: SafeHttpClient = client,
            ) -> None:
                resp = await http_client.fetch_text(f"https://example.com/{expected_status}")
                assert resp.status_code == expected_status

            anyio.run(_run)
            assert call_count == 1, f"HTTP {status} should not be retried, got {call_count} calls"

    def test_retry_after_capped_at_max_seconds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Retry-After header value exceeding the cap is reduced to http_max_retry_after_seconds."""
        assert parse_retry_after("600", max_seconds=2.5) == 2.5
        assert parse_retry_after("1", max_seconds=2.5) == 1.0

        sleep_calls: list[float] = []

        async def fake_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        monkeypatch.setattr("universal_innovation_tool.http_client.asyncio.sleep", fake_sleep)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, headers={"Retry-After": "120"}, text="slow down")

        cfg = AppConfig(
            respect_robots_txt=False,
            rate_limit_per_second=20.0,
            http_max_retries=1,
            http_retry_backoff_seconds=0.1,
            http_max_retry_after_seconds=0.5,
        )
        client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)

        async def _run() -> None:
            with pytest.raises(ToolError) as exc_info:
                await client.fetch_text("https://example.com/capped")
            assert exc_info.value.code == ErrorCode.RATE_LIMIT_EXCEEDED

        anyio.run(_run)
        capped_sleeps = [s for s in sleep_calls if s >= 0.4]
        assert capped_sleeps == [0.5]


# ---------------------------------------------------------------------------
# 4. Zero sources from GitHub & HN yields confidence_indicator == "insufficient"
# ---------------------------------------------------------------------------


class TestConfidenceInsufficient:
    def test_assess_confidence_empty_sources_is_insufficient(self) -> None:
        """assess_confidence with no sources returns level == 'insufficient'."""
        assessment = assess_confidence([])
        assert assessment.level == "insufficient"
        assert assessment.score == 0.0

    def test_engine_zero_sources_from_github_and_hn_gives_insufficient(self, tmp_path: Path) -> None:
        """When both GitHub and HN return 0 sources, ResearchBrief.confidence_indicator == 'insufficient'."""
        cfg = AppConfig(storage_path=tmp_path / "zero.db", log_level="WARNING")
        registry = ConnectorRegistry(cfg)
        engine = UniversalResearchEngine(registry)
        empty = ConnectorResult(connector_name="multi_source", query_or_target="obscure")

        async def _run() -> None:
            with patch.object(registry, "search_public_sources", new=AsyncMock(return_value=empty)):
                brief = await engine.research("obscure nonexistent topic xyz")
                assert brief.confidence_indicator == "insufficient"
                assert brief.confidence_assessment is not None
                assert brief.confidence_assessment.level == "insufficient"

        anyio.run(_run)


# ---------------------------------------------------------------------------
# 5. comparative_research raises ToolError for >8 subjects (and <2 subjects)
# ---------------------------------------------------------------------------


class TestComparativeResearchValidation:
    def test_nine_subjects_raises_tool_error(self, tmp_path: Path) -> None:
        """comparative_research with 9 subjects raises ToolError(INVALID_INPUT)."""
        cfg = AppConfig(storage_path=tmp_path / "comp9.db", log_level="WARNING")
        engine = UniversalResearchEngine(ConnectorRegistry(cfg))
        subjects = [f"subject_{i}" for i in range(9)]

        async def _run() -> None:
            with pytest.raises(ToolError) as exc_info:
                await engine.comparative_research(subjects)
            assert exc_info.value.code == ErrorCode.INVALID_INPUT

        anyio.run(_run)

    def test_one_subject_raises_tool_error(self, tmp_path: Path) -> None:
        """comparative_research with <2 subjects raises ToolError(INVALID_INPUT)."""
        cfg = AppConfig(storage_path=tmp_path / "comp1.db", log_level="WARNING")
        engine = UniversalResearchEngine(ConnectorRegistry(cfg))

        async def _run() -> None:
            with pytest.raises(ToolError) as exc_info:
                await engine.comparative_research(["only_one"])
            assert exc_info.value.code == ErrorCode.INVALID_INPUT

        anyio.run(_run)


# ---------------------------------------------------------------------------
# 6. claim_verifier returns "Conflicting" status when sources disagree
# ---------------------------------------------------------------------------


class TestClaimVerifier:
    def test_detect_contradictions_marks_conflicting_evidence(self) -> None:
        """Conflicting paid vs free sources mark matching EvidenceItems as CONFLICTING."""
        src_paid = SourceRecord(
            source_id="src_paid",
            url="https://paid.example.com",
            final_url="https://paid.example.com",
            title="Paid Pricing",
            source_type=SourceType.WEBSITE,
            excerpt="Enterprise plan costs $99 per month subscription.",
        )
        src_free = SourceRecord(
            source_id="src_free",
            url="https://free.example.com",
            final_url="https://free.example.com",
            title="Open Source Free",
            source_type=SourceType.GITHUB_REPO,
            excerpt="This tool is completely free and open-source under MIT license.",
        )
        evidence = [
            EvidenceItem(
                claim="Pricing info",
                source_title="Paid Pricing",
                source_url="https://paid.example.com",
                source_type=SourceType.WEBSITE,
            ),
            EvidenceItem(
                claim="Free license info",
                source_title="Open Source Free",
                source_url="https://free.example.com",
                source_type=SourceType.GITHUB_REPO,
            ),
        ]
        contradictions = detect_contradictions(evidence, [src_paid, src_free])
        assert len(contradictions) >= 1
        assert all(ev.verification_status == VerificationStatus.CONFLICTING for ev in evidence)

    def test_claim_verifier_mcp_tool_returns_conflicting_status(self, tmp_path: Path) -> None:
        """claim_verifier MCP tool returns status == 'Conflicting' when sources disagree."""
        cfg = AppConfig(storage_path=tmp_path / "claim.db", log_level="WARNING")
        server = create_server(cfg)

        src_paid = SourceRecord(
            source_id="s1",
            url="https://vendor.example.com/pricing",
            final_url="https://vendor.example.com/pricing",
            title="Vendor Pricing",
            source_type=SourceType.WEBSITE,
            is_first_party=True,
            quality_tier=SourceQualityTier.OFFICIAL_FIRST_PARTY,
            relevance_score=0.9,
            excerpt="Paid plan starts at $49 per month.",
        )
        src_free = SourceRecord(
            source_id="s2",
            url="https://github.com/vendor/tool",
            final_url="https://github.com/vendor/tool",
            title="Vendor GitHub",
            source_type=SourceType.GITHUB_REPO,
            quality_tier=SourceQualityTier.AUTHORITATIVE_INDEPENDENT,
            relevance_score=0.8,
            excerpt="Completely free and open-source under MIT license.",
        )
        fetch_res = ConnectorResult(connector_name="urls", query_or_target="urls", sources=[src_paid, src_free])
        empty_search = ConnectorResult(connector_name="multi_source", query_or_target="claim")

        async def _run() -> None:
            with (
                patch(
                    "universal_innovation_tool.connectors.registry.ConnectorRegistry.fetch_urls",
                    new=AsyncMock(return_value=fetch_res),
                ),
                patch(
                    "universal_innovation_tool.connectors.registry.ConnectorRegistry.search_public_sources",
                    new=AsyncMock(return_value=empty_search),
                ),
            ):
                res = await server.call_tool(
                    "claim_verifier",
                    {
                        "claim": "Vendor tool pricing is $49 per month",
                        "urls": ["https://vendor.example.com/pricing", "https://github.com/vendor/tool"],
                    },
                )
                assert not res.is_error
                payload = json.loads(res.content[0].text)  # type: ignore[union-attr]
                assert payload["ok"] is True
                assert payload["verification"]["status"] == "Conflicting"
                assert len(payload["verification"]["contradictions"]) >= 1

        anyio.run(_run)


# ---------------------------------------------------------------------------
# 7. source_discovery returns quality-tiered sources
# ---------------------------------------------------------------------------


class TestSourceDiscovery:
    def test_source_discovery_returns_quality_tiered_sources(self, tmp_path: Path) -> None:
        """source_discovery tool returns retrieved sources with explicit quality_tier classifications."""
        cfg = AppConfig(storage_path=tmp_path / "disc.db", log_level="WARNING")
        server = create_server(cfg)

        mock_sources = [
            SourceRecord(
                source_id="gh_1",
                url="https://github.com/example/mcp",
                final_url="https://github.com/example/mcp",
                title="example/mcp-server",
                source_type=SourceType.GITHUB_REPO,
                quality_tier=SourceQualityTier.AUTHORITATIVE_INDEPENDENT,
                relevance_score=0.85,
                excerpt="Open-source MCP server framework implementation in Python.",
            ),
            SourceRecord(
                source_id="hn_1",
                url="https://news.ycombinator.com/item?id=123",
                final_url="https://news.ycombinator.com/item?id=123",
                title="Show HN: MCP Server",
                source_type=SourceType.HACKER_NEWS,
                quality_tier=SourceQualityTier.COMMUNITY_DISCUSSION,
                relevance_score=0.7,
                excerpt="Community feedback on MCP server design.",
            ),
        ]
        search_res = ConnectorResult(
            connector_name="multi_source",
            query_or_target="MCP server framework",
            sources=mock_sources,
        )

        async def _run() -> None:
            with patch(
                "universal_innovation_tool.connectors.registry.ConnectorRegistry.search_public_sources",
                new=AsyncMock(return_value=search_res),
            ):
                res = await server.call_tool(
                    "source_discovery",
                    {"topic": "MCP server framework", "limit_per_source": 3},
                )
                assert not res.is_error
                payload = json.loads(res.content[0].text)  # type: ignore[union-attr]
                assert payload["ok"] is True
                sources = payload["discovery"]["sources"]
                assert len(sources) == 2
                tiers = {s["quality_tier"] for s in sources}
                assert tiers == {"authoritative_independent", "community_discussion"}

        anyio.run(_run)


# ---------------------------------------------------------------------------
# 8. MCP server: tool/resource/prompt counts remain at expected minimums
# ---------------------------------------------------------------------------


class TestMCPServerIntegrity:
    def test_server_counts_and_all_tools_present(self, tmp_path: Path) -> None:
        """Server exposes 28 tools (including original 24 and 4 new), 7 resources, and 8 prompts."""
        original_tools = [
            "deep_research",
            "web_research",
            "website_analyzer",
            "app_analyzer",
            "game_analyzer",
            "software_analyzer",
            "product_research",
            "electronics_research",
            "market_analyzer",
            "competitor_analyzer",
            "trend_discovery",
            "problem_discovery",
            "idea_generator",
            "idea_expander",
            "innovation_finder",
            "idea_evaluator",
            "idea_critic",
            "feasibility_analyzer",
            "cost_estimator",
            "risk_analyzer",
            "idea_comparator",
            "final_idea_selector",
            "generate_roadmap",
            "generate_research_report",
        ]
        new_tools = [
            "comparative_research",
            "business_model_analyzer",
            "claim_verifier",
            "source_discovery",
        ]
        cfg = AppConfig(storage_path=tmp_path / "integrity.db", log_level="WARNING")
        server = create_server(cfg)

        async def _run() -> None:
            tools = await server.list_tools()
            resources = await server.list_resources()
            prompts = await server.list_prompts()

            assert len(tools) >= 28
            assert len(resources) >= 7
            assert len(prompts) >= 8

            registered = {t.name for t in tools}
            assert not [n for n in original_tools if n not in registered]
            assert not [n for n in new_tools if n not in registered]

        anyio.run(_run)
