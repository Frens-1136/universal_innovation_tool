"""Phase 5 & 6 tests: Innovation intelligence, weighted scoring, self-critic, selection, roadmap."""

from __future__ import annotations

import anyio
import httpx
import pytest

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.http_client import SafeHttpClient
from universal_innovation_tool.innovation.engine import InnovationEngine
from universal_innovation_tool.innovation.evaluation import DEFAULT_WEIGHTS, EvaluationEngine
from universal_innovation_tool.innovation.models import IdeaCategory, IdeaComparisonRow
from universal_innovation_tool.research.engine import UniversalResearchEngine


def _mock_innovation_engine() -> InnovationEngine:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "hn.algolia.com":
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "101",
                            "title": "Invoice reconciliation pain for freelancers",
                            "url": "https://example.com/hn101",
                            "points": 120,
                            "num_comments": 45,
                        }
                    ]
                },
            )
        if request.url.host == "api.github.com":
            return httpx.Response(200, json={"items": []})
        return httpx.Response(404)

    cfg = AppConfig(respect_robots_txt=False)
    client = SafeHttpClient(cfg, transport=httpx.MockTransport(handler), resolve_dns=False)
    return InnovationEngine(UniversalResearchEngine(ConnectorRegistry(cfg, http_client=client)))


def test_problem_discovery_and_find_innovations() -> None:
    engine = _mock_innovation_engine()

    async def _run() -> None:
        problems = await engine.discover_problems("freelancer invoicing")
        assert len(problems.problems) >= 1
        assert "High" in problems.problems[0].severity_signal

        found = await engine.find_innovations("freelancer invoicing", category=IdeaCategory.SAAS)
        assert found["problems_found"] >= 1
        assert len(found["candidate_ideas"]) == 3  # type: ignore[arg-type]

    anyio.run(_run)


def test_weighted_scoring_and_provisional_flag() -> None:
    ev = EvaluationEngine()
    assert abs(sum(DEFAULT_WEIGHTS.values()) - 1.0) < 1e-9

    scores = {k: 8.0 for k in DEFAULT_WEIGHTS}
    res = ev.evaluate_idea("Idea A", scores, evidence_count=3)
    assert res.total_score_out_of_10 == 8.0
    assert res.total_score_percent == 80.0
    assert res.provisional is False

    prov = ev.evaluate_idea("Idea B", {"problem_severity": 9.0}, evidence_count=0)
    assert prov.provisional is True

    with pytest.raises(ToolError) as exc_info:
        ev.evaluate_idea("Bad", scores, weights={"problem_severity": 0.5})
    assert exc_info.value.code == ErrorCode.INVALID_INPUT


def test_self_critic_never_auto_approves() -> None:
    ev = EvaluationEngine()
    critique = ev.critique_idea(
        "AI Note Taker",
        "Another note taking app",
        existing_competitors=["Notion", "Obsidian", "Evernote", "Apple Notes", "Logseq"],
        evidence_count=0,
    )
    assert critique.verdict == "reject_recommended"
    assert len(critique.critical_questions_answered) == 10


def test_final_selection_and_insufficient_evidence_guard() -> None:
    ev = EvaluationEngine()
    all_provisional = [
        IdeaComparisonRow(
            idea_name="Unverified Idea",
            weighted_score=8.5,
            provisional=True,
            feasibility_level="Medium",
            expected_mvp_cost_usd=10000,
            overall_risk="High",
            major_weakness="No evidence",
        )
    ]
    refused = ev.select_final_idea(all_provisional)
    assert refused.winner_selected is False
    assert refused.insufficient_evidence_reason is not None

    candidates = [
        IdeaComparisonRow(
            idea_name="Winner",
            weighted_score=8.2,
            provisional=False,
            feasibility_level="Medium",
            expected_mvp_cost_usd=12000,
            overall_risk="Medium",
            major_weakness="Needs pilot",
        ),
        IdeaComparisonRow(
            idea_name="Backup 1",
            weighted_score=7.4,
            provisional=False,
            feasibility_level="Low",
            expected_mvp_cost_usd=4000,
            overall_risk="Low",
            major_weakness="Smaller market",
        ),
        IdeaComparisonRow(
            idea_name="Backup 2",
            weighted_score=6.8,
            provisional=False,
            feasibility_level="Medium",
            expected_mvp_cost_usd=14000,
            overall_risk="Medium",
            major_weakness="Crowded",
        ),
    ]
    selected = ev.select_final_idea(candidates)
    assert selected.winner_selected is True
    assert selected.leading_idea is not None
    assert selected.leading_idea.idea_name == "Winner"
    assert len(selected.backup_ideas) == 2


def test_cost_feasibility_risk_and_roadmap() -> None:
    ev = EvaluationEngine()
    costs = ev.estimate_costs("Test App", complexity="medium", uses_external_paid_apis=True)
    assert "ESTIMATE ONLY" in costs.disclaimer
    assert costs.mvp_development.low_usd < costs.mvp_development.expected_usd < costs.mvp_development.high_usd

    risks = ev.analyze_risks("Test App", category=IdeaCategory.SAAS, evidence_count=2)
    assert len(risks.risks) == 4

    roadmap = ev.generate_roadmap("Test App", category=IdeaCategory.SAAS)
    assert len(roadmap.phases) == 4
