"""Innovation Intelligence engine: problem discovery, idea generation, expansion, and finder."""

from __future__ import annotations

import hashlib

from universal_innovation_tool.connectors.registry import extract_keywords
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import SourceType
from universal_innovation_tool.innovation.models import (
    ExpandedIdea,
    IdeaCategory,
    IdeaConcept,
    ProblemDiscoveryResult,
    ProblemFinding,
)
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import ResearchDomain


def _idea_id(name: str) -> str:
    return hashlib.sha256(name.lower().encode("utf-8")).hexdigest()[:10]


def _topic_label(problem_or_topic: str) -> str:
    """Create a complete, readable topic label without mid-word truncation."""
    keywords = extract_keywords(problem_or_topic, max_keywords=5)
    if keywords:
        acronyms = {"ai", "api", "cli", "iot", "mcp", "ui"}
        return " ".join(w.upper() if w in acronyms else w.capitalize() for w in keywords)
    return " ".join(problem_or_topic.strip().split())


_CATEGORY_MECHANISMS: dict[IdeaCategory, list[tuple[str, str, str, str]]] = {
    IdeaCategory.WEB_TOOL: [
        (
            "Interactive Browser Workspace",
            "Browser-based zero-install workspace running core processing client-side",
            "Low",
            "Zero onboarding friction and near-zero server compute cost",
        ),
        (
            "Automated Pipeline & Webhook Hub",
            "Lightweight web automation connecting existing tools via webhooks and presets",
            "Medium",
            "Saves recurring manual handoffs without replacing existing tools",
        ),
        (
            "Focused Micro-Utility",
            "Single-purpose web tool solving one high-frequency bottleneck in under 30 seconds",
            "Low",
            "Fastest time-to-value and clear word-of-mouth sharing",
        ),
        (
            "Collaborative Review Portal",
            "Shareable web workspace for async feedback, comparisons, and exports",
            "Medium",
            "Built-in viral sharing loop via exported links",
        ),
    ],
    IdeaCategory.SAAS: [
        (
            "Workflow Copilot",
            "Guided SaaS automating repetitive triage, reporting, and follow-up",
            "Medium",
            "Reduces weekly operational overhead for small teams",
        ),
        (
            "Local-First Synced Suite",
            "Offline-capable workspace with optional encrypted cloud sync",
            "Medium",
            "Strong privacy posture and zero vendor lock-in",
        ),
        (
            "Lightweight Analytics & Alerting",
            "Turn scattered operational signals into actionable weekly digests",
            "Medium",
            "Low setup burden compared to enterprise BI suites",
        ),
        (
            "API-First Integration Layer",
            "Developer-friendly SaaS with clean REST/webhook primitives",
            "Medium",
            "Embeds directly into existing engineering pipelines",
        ),
    ],
}

_DEFAULT_MECHANISMS: list[tuple[str, str, str, str]] = [
    (
        "Focused Micro-Product",
        "Solve the highest-frequency bottleneck with minimal setup and clear output",
        "Low",
        "Ships fast on a solo budget with minimal maintenance",
    ),
    (
        "Local-First Companion",
        "Keep user data local with deterministic exports and optional sync",
        "Medium",
        "Appeals to privacy-conscious users with low hosting overhead",
    ),
    (
        "Automated Workflow Assistant",
        "Eliminate repetitive manual steps using structured templates and rules",
        "Medium",
        "Measurable time savings per session",
    ),
    (
        "Open-Core Extensible Platform",
        "Free core utility paired with paid pro templates, team sync, or support",
        "Medium",
        "Community adoption lowers customer acquisition cost",
    ),
]


class InnovationEngine:
    """Discovers customer problems and structures grounded innovation opportunities."""

    def __init__(self, research_engine: UniversalResearchEngine) -> None:
        self._research = research_engine

    async def discover_problems(
        self,
        topic: str,
        *,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> ProblemDiscoveryResult:
        """Discover public problems, complaints, and unmet needs from discussions and repos."""
        cleaned = topic.strip()
        if not cleaned and not urls:
            raise ToolError(
                ErrorCode.INVALID_INPUT, "Provide a topic or at least one URL."
            )

        query = f"{cleaned} problem OR limitation OR alternative" if cleaned else ""
        brief = await self._research.research(
            query,
            domain=ResearchDomain.MARKET,
            urls=urls,
            limit_per_source=limit_per_source,
        )

        problems: list[ProblemFinding] = []
        for src in brief.sources:
            if src.source_type == SourceType.HACKER_NEWS:
                pts = int(src.metadata.get("points", 0) or 0)
                comments = int(src.metadata.get("num_comments", 0) or 0)
                severity = "High" if comments >= 30 or pts >= 100 else "Medium"
                problems.append(
                    ProblemFinding(
                        problem=f"Community pain point discussed in: '{src.title}'",
                        affected_users=f"Practitioners discussing {cleaned or 'this domain'}",
                        severity_signal=f"{pts} HN points, {comments} comments ({severity})",
                        source_title=src.title,
                        source_url=src.final_url,
                        evidence_excerpt=src.excerpt[:300],
                    )
                )
            elif src.source_type == SourceType.GITHUB_REPO:
                issues = int(src.metadata.get("open_issues", 0) or 0)
                repo_name = src.metadata.get("full_name", src.title)
                problems.append(
                    ProblemFinding(
                        problem=f"Existing OSS solution '{repo_name}' has {issues} open issues",
                        affected_users="Developers and technical users",
                        severity_signal=f"{issues} open issues, {src.metadata.get('stars', 0)} stars",
                        source_title=src.title,
                        source_url=src.final_url,
                        evidence_excerpt=src.excerpt[:300],
                    )
                )
            else:
                problems.append(
                    ProblemFinding(
                        problem=f"Product/market context from '{src.title}'",
                        affected_users=f"Users of {src.domain or 'target site'}",
                        severity_signal="Direct source inspection",
                        source_title=src.title,
                        source_url=src.final_url,
                        evidence_excerpt=src.excerpt[:300],
                    )
                )

        return ProblemDiscoveryResult(
            topic=cleaned or (urls[0] if urls else ""),
            problems=problems,
            evidence=brief.evidence,
            sources=brief.sources,
            warnings=brief.warnings,
        )

    def generate_ideas(
        self,
        problem_or_topic: str,
        *,
        category: IdeaCategory = IdeaCategory.SAAS,
        count: int = 3,
        target_audience: str = "",
        evidence_urls: list[str] | None = None,
        research_gaps: list[str] | None = None,
        validation_experiments: list[str] | None = None,
    ) -> list[IdeaConcept]:
        """Generate diverse, non-truncated idea hypotheses for client-model synthesis."""
        cleaned = " ".join(problem_or_topic.strip().split())
        if not cleaned:
            raise ToolError(ErrorCode.INVALID_INPUT, "problem_or_topic must not be empty.")

        n = max(1, min(count, 6))
        urls = evidence_urls or []
        gaps = [g.strip() for g in (research_gaps or []) if g.strip()][:5]
        experiments = [e.strip() for e in (validation_experiments or []) if e.strip()] or [
            f"Conduct 5–10 problem-validation interviews with target users experiencing '{cleaned}'.",
            "Run a low-cost landing page or clickable prototype test to measure signup/pricing intent.",
            "Benchmark 2–3 existing alternatives on setup time and missing workflow steps.",
        ]
        audience = target_audience.strip() or f"Teams and individuals dealing with {cleaned}"
        label = _topic_label(cleaned)
        mechanisms = _CATEGORY_MECHANISMS.get(category, _DEFAULT_MECHANISMS)

        ideas: list[IdeaConcept] = []
        for idx in range(n):
            mech_name, mech_desc, complexity, diff = mechanisms[idx % len(mechanisms)]
            full_name = f"{label}: {mech_name}"
            ideas.append(
                IdeaConcept(
                    idea_id=_idea_id(f"{full_name}-{category.value}-{idx}"),
                    name=full_name,
                    category=category,
                    description=f"{mech_desc} — targeting '{cleaned}' ({category.value}).",
                    problem_solved=cleaned,
                    target_audience=audience,
                    unique_value_proposition=f"{mech_name} tailored for {audience}: {diff}.",
                    differentiation=diff,
                    features=[
                        f"{mech_name} core MVP workflow",
                        "Structured import/export (JSON & Markdown)",
                        "Clear error diagnostics and usage limits",
                    ],
                    monetization=["Free starter tier", "Pro monthly subscription or one-time license"],
                    technical_complexity=complexity,
                    risks=[
                        "Unvalidated willingness-to-pay",
                        "Potential overlap with existing free tools",
                    ],
                    evidence_urls=urls,
                    research_gaps_addressed=gaps,
                    validation_experiments=experiments,
                    hypothesis_status="Generated hypothesis (requires validation against market evidence)",
                    provisional_notes=(
                        []
                        if urls
                        else ["Provisional hypothesis: attach retrieved evidence URLs before scoring."]
                    ),
                )
            )
        return ideas

    def expand_idea(
        self,
        idea_name: str,
        description: str,
        *,
        category: IdeaCategory = IdeaCategory.SAAS,
        target_users: list[str] | None = None,
    ) -> ExpandedIdea:
        """Expand an idea into product concept, MVP scope, architecture, GTM, and risks."""
        if not idea_name.strip() or not description.strip():
            raise ToolError(
                ErrorCode.INVALID_INPUT, "idea_name and description must not be empty."
            )

        users = target_users or ["Early-adopter practitioners experiencing the core pain point"]
        return ExpandedIdea(
            idea_id=_idea_id(idea_name),
            name=idea_name.strip(),
            product_concept=description.strip(),
            target_users=users,
            feature_roadmap=[
                "v0.1: Core single-player workflow & data export",
                "v0.2: Integrations and automation hooks",
                "v1.0: Team collaboration, billing, and observability",
            ],
            mvp_scope=[
                "Single primary user workflow",
                "Strict input validation and safe error handling",
                "Lightweight onboarding guide",
            ],
            differentiation="Focused execution on the validated bottleneck rather than bloated suites.",
            architecture=[
                "Modular core domain logic",
                "Typed API/MCP interface",
                "Local-first or lightweight relational storage",
            ],
            monetization=["Starter free tier or trial", "Paid Pro/Team subscription"],
            go_to_market=[
                "Direct outreach to users active in discovered community threads",
                "Technical documentation & transparent benchmarks",
            ],
            risks=[
                "Low switching motivation if current workaround is good enough",
                "Distribution cost exceeding early ARPU",
            ],
        )

    async def find_innovations(
        self,
        topic: str,
        *,
        urls: list[str] | None = None,
        category: IdeaCategory = IdeaCategory.SAAS,
        limit_per_source: int = 5,
    ) -> dict[str, object]:
        """Combine problem discovery, trend signals, and idea generation into opportunities."""
        problems = await self.discover_problems(
            topic, urls=urls, limit_per_source=limit_per_source
        )
        trends = await self._research.discover_trends(
            topic, limit_per_source=limit_per_source
        )
        evidence_urls = [s.final_url for s in problems.sources[:5]]
        research_gaps = [p.problem for p in problems.problems[:3]] + trends.emerging_opportunities[:2]
        ideas = self.generate_ideas(
            topic,
            category=category,
            count=3,
            evidence_urls=evidence_urls,
            research_gaps=research_gaps,
        )
        return {
            "topic": topic,
            "problems_found": len(problems.problems),
            "trend_signals_found": len(trends.signals),
            "research_gaps": research_gaps,
            "problems": [p.model_dump() for p in problems.problems[:5]],
            "top_trends": [t.model_dump() for t in trends.signals[:5]],
            "candidate_ideas": [i.model_dump() for i in ideas],
            "validation_experiments": ideas[0].validation_experiments if ideas else [],
            "warnings": list(dict.fromkeys(problems.warnings + trends.warnings)),
        }
