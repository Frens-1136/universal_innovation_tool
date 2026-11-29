"""Phase 7 & 8 tests: SQLite storage, reports, full MCP tool/resource/prompt registration."""

from __future__ import annotations

import json
from pathlib import Path

import anyio

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.innovation.evaluation import DEFAULT_WEIGHTS
from universal_innovation_tool.reports import (
    ResearchReport,
    render_report_markdown,
    save_report_to_disk,
)
from universal_innovation_tool.server import create_server
from universal_innovation_tool.storage import SCHEMA_VERSION, LocalStorage


def test_sqlite_storage_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "research.db"
    store = LocalStorage(db_path, enabled=True)
    assert db_path.exists()

    store.record_session("sess1", "MCP tools", "saas", 3, "medium")
    store.record_report("rep1", "MCP Report", "markdown", None, "Executive summary")
    store.record_evaluation("eval1", "Idea X", 7.8, False, {"score": 7.8})
    store.set_preference("default_format", "markdown")

    assert len(store.list_recent_sessions()) == 1
    assert len(store.list_saved_reports()) == 1
    assert len(store.list_recent_evaluations()) == 1
    assert store.get_preference("default_format") == "markdown"
    assert store.prune_old_records(retention_days=30) == 0
    assert SCHEMA_VERSION == 1


def test_report_markdown_and_disk_save(tmp_path: Path) -> None:
    report = ResearchReport(
        report_id="rep_test01",
        title="Test Innovation Report",
        executive_summary="Summary of findings.",
        research_objective="Evaluate local-first tools.",
        methodology="Public sources.",
        key_findings=["Finding 1"],
    )
    md = render_report_markdown(report)
    assert "## 1. Executive Summary" in md
    assert "## 14. Next Steps" in md

    md_path = save_report_to_disk(report, tmp_path / "reports", output_format="markdown")
    json_path = save_report_to_disk(report, tmp_path / "reports", output_format="json")
    assert md_path.exists()
    assert json_path.exists()
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert parsed["report_id"] == "rep_test01"


def test_mcp_server_registers_all_tools_resources_prompts(tmp_path: Path) -> None:
    cfg = AppConfig(storage_path=tmp_path / "test.db", log_level="WARNING")
    server = create_server(cfg)

    async def _check() -> None:
        tools = await server.list_tools()
        tool_names = {t.name for t in tools}
        expected_tools = {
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
        }
        assert expected_tools.issubset(tool_names)

        resources = await server.list_resources()
        uris = {str(r.uri) for r in resources}
        assert {"config://current", "reports://saved", "sessions://recent", "evaluations://recent"}.issubset(
            uris
        )

        prompts = await server.list_prompts()
        prompt_names = {p.name for p in prompts}
        assert {
            "universal_deep_research",
            "competitor_analysis",
            "market_opportunity_discovery",
            "innovation_discovery",
            "product_evaluation",
            "critical_idea_review",
            "mvp_roadmap_creation",
        }.issubset(prompt_names)

        # Call tools through MCPServer
        eval_res = await server.call_tool(
            "idea_evaluator",
            {
                "idea_name": "Local MCP Kit",
                "scores": dict.fromkeys(DEFAULT_WEIGHTS, 7.5),
                "evidence_count": 2,
            },
        )
        assert eval_res is not None

        rep_res = await server.call_tool(
            "generate_research_report",
            {
                "title": "MCP Kit Report",
                "executive_summary": "Solid opportunity with moderate competition.",
                "research_objective": "Assess MCP developer tooling.",
                "save_locally": True,
            },
        )
        assert rep_res is not None

    anyio.run(_check)
