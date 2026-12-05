"""Phase 5 tests: Innovation Engine gap wiring, validation experiments, and scoring methodology."""

from __future__ import annotations

from unittest.mock import AsyncMock

import anyio

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.registry import ConnectorRegistry
from universal_innovation_tool.evidence import SourceRecord, SourceType
from universal_innovation_tool.innovation.engine import InnovationEngine
from universal_innovation_tool.innovation.evaluation import DEFAULT_WEIGHTS, EvaluationEngine
from universal_innovation_tool.innovation.models import IdeaCategory
from universal_innovation_tool.research.engine import UniversalResearchEngine


def test_generate_ideas_surfaces_research_gaps_and_validation_experiments() -> None:
    """generate_ideas() populates research_gaps_addressed and validation_experiments."""
    cfg = AppConfig()
    engine = InnovationEngine(UniversalResearchEngine(ConnectorRegistry(cfg)))

    ideas = engine.generate_ideas(
        "slow CI builds",
        category=IdeaCategory.DEVELOPER_TOOL,
        count=2,
        research_gaps=["No local cache diagnostics", "High cloud runner costs"],
    )

    assert len(ideas) == 2  # noqa: PLR2004
    for idea in ideas:
        assert idea.research_gaps_addressed == [
            "No local cache diagnostics",
            "High cloud runner costs",
        ]
        assert len(idea.validation_experiments) >= 2  # noqa: PLR2004


def test_find_innovations_wires_problem_and_trend_gaps_into_ideas() -> None:
    """find_innovations() passes discovered problem/trend gaps into candidate ideas."""
    cfg = AppConfig()
    registry = ConnectorRegistry(cfg)
    sources = [
        SourceRecord(
            source_id="hn1",
            url="https://news.ycombinator.com/item?id=555",
            final_url="https://news.ycombinator.com/item?id=555",
            title="Ask HN: Why are CI pipelines still slow?",
            source_type=SourceType.HACKER_NEWS,
            excerpt="Developers complain about slow CI pipelines and opaque caching.",
            metadata={"points": 150, "num_comments": 60},
        ),
    ]
    res = ConnectorResult(connector_name="multi_source", query_or_target="ci", sources=sources)
    registry.search_public_sources = AsyncMock(return_value=res)  # type: ignore[method-assign]

    innovation_engine = InnovationEngine(UniversalResearchEngine(registry))

    async def _run() -> None:
        output = await innovation_engine.find_innovations("slow CI pipelines")
        assert isinstance(output["research_gaps"], list)
        assert len(output["research_gaps"]) >= 1
        assert isinstance(output["validation_experiments"], list)
        assert len(output["validation_experiments"]) >= 1
        candidates = output["candidate_ideas"]
        assert isinstance(candidates, list)
        assert len(candidates[0]["research_gaps_addressed"]) >= 1
        assert len(candidates[0]["validation_experiments"]) >= 1

    anyio.run(_run)


def test_evaluate_idea_surfaces_scoring_methodology() -> None:
    """evaluate_idea() populates scoring_methodology on WeightedEvaluationResult."""
    eval_engine = EvaluationEngine()
    scores = dict.fromkeys(DEFAULT_WEIGHTS, 7.5)
    result = eval_engine.evaluate_idea("TestIdea", scores, evidence_count=3)

    assert result.provisional is False
    assert "Weighted linear sum" in result.scoring_methodology
    assert "9 dimensions" in result.scoring_methodology
    assert "evidence_count == 0" in result.scoring_methodology
