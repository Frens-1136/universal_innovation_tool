"""Phase 6 tests: MCP Integration (28 tools, 7 resources, 8 prompts, and new tool execution)."""

from __future__ import annotations

import json
from pathlib import Path

import anyio

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.server import create_server


def test_mcp_server_exposes_28_tools_7_resources_8_prompts(tmp_path: Path) -> None:
    """Phase 6 preserves all 24 original tools and adds Phase 2/6 tools, resources, and prompts."""
    cfg = AppConfig(storage_path=tmp_path / "mcp_p6.db", log_level="WARNING")
    server = create_server(cfg)

    async def _run() -> None:
        tools = await server.list_tools()
        resources = await server.list_resources()
        prompts = await server.list_prompts()

        tool_names = {t.name for t in tools}
        resource_uris = {str(r.uri) for r in resources}
        prompt_names = {p.name for p in prompts}

        assert len(tools) == 28  # noqa: PLR2004
        assert {"comparative_research", "business_model_analyzer", "claim_verifier", "source_discovery"} <= tool_names
        assert "website_analyzer" in tool_names

        assert len(resources) == 7  # noqa: PLR2004
        assert {"methodology://research", "domains://supported", "methodology://confidence"} <= resource_uris

        assert len(prompts) == 8  # noqa: PLR2004
        assert "business_model_review" in prompt_names

    anyio.run(_run)


def test_phase6_resources_return_valid_json(tmp_path: Path) -> None:
    """New methodology and domain MCP resources return structured JSON payloads."""
    cfg = AppConfig(storage_path=tmp_path / "mcp_res.db", log_level="WARNING")
    server = create_server(cfg)

    async def _run() -> None:
        for uri in ("methodology://research", "domains://supported", "methodology://confidence"):
            contents = await server.read_resource(uri)
            assert len(contents) >= 1
            raw = contents[0].content
            text = raw if isinstance(raw, str) else raw.decode("utf-8")
            parsed = json.loads(text)
            assert isinstance(parsed, dict)

    anyio.run(_run)


def test_claim_verifier_and_source_discovery_reject_empty_inputs(tmp_path: Path) -> None:
    """claim_verifier and source_discovery return structured INVALID_INPUT errors on empty inputs."""
    cfg = AppConfig(storage_path=tmp_path / "mcp_val.db", log_level="WARNING")
    server = create_server(cfg)

    async def _run() -> None:
        res_claim = await server.call_tool("claim_verifier", {"claim": "   "})
        assert not res_claim.is_error
        payload_claim = json.loads(res_claim.content[0].text)  # type: ignore[union-attr]
        assert payload_claim["ok"] is False
        assert payload_claim["error"]["code"] == "invalid_input"

        res_src = await server.call_tool("source_discovery", {"topic": "   "})
        assert not res_src.is_error
        payload_src = json.loads(res_src.content[0].text)  # type: ignore[union-attr]
        assert payload_src["ok"] is False
        assert payload_src["error"]["code"] == "invalid_input"

    anyio.run(_run)
