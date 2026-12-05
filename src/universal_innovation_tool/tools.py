"""MCP tool, resource, and prompt registration for universal_innovation_tool."""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.registry import (
    ConnectorRegistry,
    extract_keywords,
    score_source_relevance,
)
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import SourceQualityTier, VerificationStatus
from universal_innovation_tool.innovation.engine import InnovationEngine
from universal_innovation_tool.innovation.evaluation import EvaluationEngine
from universal_innovation_tool.innovation.models import IdeaCategory, IdeaComparisonRow
from universal_innovation_tool.logging_config import redact_secrets
from universal_innovation_tool.reports import (
    ResearchReport,
    render_report_markdown,
    save_report_to_disk,
)
from universal_innovation_tool.research.engine import UniversalResearchEngine
from universal_innovation_tool.research.models import ResearchDepth, ResearchDomain
from universal_innovation_tool.storage import LocalStorage


def _safe_call_result(payload: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, **payload}


def register_all(
    server: MCPServer,
    config: AppConfig,
    *,
    registry: ConnectorRegistry | None = None,
    storage: LocalStorage | None = None,
) -> None:
    """Register all working MCP tools, resources, and prompts on the server."""
    conn_registry = registry or ConnectorRegistry(config)
    store = storage or LocalStorage(config.storage_path, enabled=config.storage_enabled)
    research_engine = UniversalResearchEngine(conn_registry)
    innovation_engine = InnovationEngine(research_engine)
    eval_engine = EvaluationEngine()

    async def _run_domain_research(
        subject: str,
        domain: ResearchDomain,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
        depth: ResearchDepth | None = None,
    ) -> dict[str, Any]:
        effective_depth = depth if depth is not None else ResearchDepth(config.default_research_depth)
        try:
            brief = await research_engine.research(
                subject,
                domain=domain,
                urls=urls,
                limit_per_source=limit_per_source,
                depth=effective_depth,
            )
            store.record_session(
                session_id=uuid.uuid4().hex[:12],
                subject=brief.subject,
                domain=brief.domain.value,
                source_count=len(brief.sources),
                confidence=brief.confidence_indicator,
            )
            return _safe_call_result({"research": brief.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            safe_msg = redact_secrets(
                str(exc),
                (config.optional_search_api_key,) if config.optional_search_api_key else (),
            )
            return ToolError(ErrorCode.INTERNAL_ERROR, safe_msg).to_dict()

    # --- Specialized Research Tools (Section 5) ---

    @server.tool(description="Perform multi-source deep research across any domain, product, or market.")
    async def deep_research(
        subject: str,
        domain: ResearchDomain = ResearchDomain.GENERAL,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        return await _run_domain_research(subject, domain, urls, limit_per_source)

    @server.tool(description="Fetch and analyze public web URLs and public community/repo sources.")
    async def web_research(
        query: str = "",
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        return await _run_domain_research(query, ResearchDomain.WEBSITE, urls, limit_per_source)

    @server.tool(description="Analyze a public website or web application from its URLs and public signals.")
    async def website_analyzer(
        url: str,
        subject: str = "",
        limit_per_source: int = 3,
    ) -> dict[str, Any]:
        return await _run_domain_research(
            subject or url, ResearchDomain.WEBSITE, [url], limit_per_source
        )

    @server.tool(description="Analyze a mobile application (Android/iOS) using public docs, URLs, and discussions.")
    async def app_analyzer(
        app_name: str,
        platform: Literal["android_app", "ios_app"] = "android_app",
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        dom = ResearchDomain.ANDROID_APP if platform == "android_app" else ResearchDomain.IOS_APP
        return await _run_domain_research(app_name, dom, urls, limit_per_source)

    @server.tool(description="Analyze a video game, indie game, or game concept using public sources.")
    async def game_analyzer(
        game_name: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        return await _run_domain_research(game_name, ResearchDomain.GAME, urls, limit_per_source)

    @server.tool(description="Analyze desktop software, SaaS, developer tools, or open-source software.")
    async def software_analyzer(
        software_name: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        return await _run_domain_research(
            software_name, ResearchDomain.DESKTOP_SOFTWARE, urls, limit_per_source
        )

    @server.tool(description="Research physical products, consumer goods, or digital products.")
    async def product_research(
        product_name: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        return await _run_domain_research(
            product_name, ResearchDomain.PHYSICAL_PRODUCT, urls, limit_per_source
        )

    @server.tool(description="Research electronics, embedded hardware, and IoT devices from public sources.")
    async def electronics_research(
        device_or_category: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        return await _run_domain_research(
            device_or_category, ResearchDomain.ELECTRONICS, urls, limit_per_source
        )

    @server.tool(description="Analyze market demand signals, existing players, monetization, and gaps.")
    async def market_analyzer(
        market_or_industry: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        try:
            res = await research_engine.analyze_market(
                market_or_industry, urls=urls, limit_per_source=limit_per_source
            )
            return _safe_call_result({"market": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Profile public competitors, traction signals, and positioning gaps.")
    async def competitor_analyzer(
        subject: str,
        competitor_urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        try:
            res = await research_engine.analyze_competitors(
                subject, competitor_urls=competitor_urls, limit_per_source=limit_per_source
            )
            return _safe_call_result({"competitors": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Discover public trend signals from Hacker News, GitHub, and optional RSS feeds.")
    async def trend_discovery(
        topic: str = "",
        rss_urls: list[str] | None = None,
        limit_per_source: int = 6,
    ) -> dict[str, Any]:
        try:
            res = await research_engine.discover_trends(
                topic, rss_urls=rss_urls, limit_per_source=limit_per_source
            )
            return _safe_call_result({"trends": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    # --- Innovation Intelligence Tools (Section 6) ---

    @server.tool(description="Discover customer problems, limitations, and unmet needs from public sources.")
    async def problem_discovery(
        topic: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        try:
            res = await innovation_engine.discover_problems(
                topic, urls=urls, limit_per_source=limit_per_source
            )
            return _safe_call_result({"problem_discovery": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Generate structured product or business idea concepts for a problem or topic.")
    def idea_generator(
        problem_or_topic: str,
        category: IdeaCategory = IdeaCategory.SAAS,
        count: int = 3,
        target_audience: str = "",
        evidence_urls: list[str] | None = None,
    ) -> dict[str, Any]:
        try:
            ideas = innovation_engine.generate_ideas(
                problem_or_topic,
                category=category,
                count=count,
                target_audience=target_audience,
                evidence_urls=evidence_urls,
            )
            return _safe_call_result({"ideas": [i.model_dump(mode="json") for i in ideas]})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Expand an idea into MVP scope, architecture, roadmap, GTM, and risks.")
    def idea_expander(
        idea_name: str,
        description: str,
        category: IdeaCategory = IdeaCategory.SAAS,
        target_users: list[str] | None = None,
    ) -> dict[str, Any]:
        try:
            expanded = innovation_engine.expand_idea(
                idea_name, description, category=category, target_users=target_users
            )
            return _safe_call_result({"expanded_idea": expanded.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Combine problem discovery, trends, and idea generation to find opportunities.")
    async def innovation_finder(
        topic: str,
        urls: list[str] | None = None,
        category: IdeaCategory = IdeaCategory.SAAS,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        try:
            res = await innovation_engine.find_innovations(
                topic, urls=urls, category=category, limit_per_source=limit_per_source
            )
            return _safe_call_result({"innovation_opportunities": res})
        except ToolError as exc:
            return exc.to_dict()

    # --- Evaluation, Critic, Feasibility, Cost, Risk, Selection, Roadmap (Sections 7-11) ---

    @server.tool(description="Score an idea using the 9-dimension weighted evaluation model (0-10).")
    def idea_evaluator(
        idea_name: str,
        scores: dict[str, float],
        explanations: dict[str, str] | None = None,
        weights: dict[str, float] | None = None,
        evidence_count: int = 0,
    ) -> dict[str, Any]:
        try:
            res = eval_engine.evaluate_idea(
                idea_name,
                scores,
                explanations=explanations,
                weights=weights,
                evidence_count=evidence_count,
            )
            payload = res.model_dump(mode="json")
            store.record_evaluation(
                eval_id=uuid.uuid4().hex[:12],
                idea_name=res.idea_name,
                weighted_score=res.total_score_out_of_10,
                provisional=res.provisional,
                payload=payload,
            )
            return _safe_call_result({"evaluation": payload})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Adversarially challenge an idea with 10 critical questions and failure scenarios.")
    def idea_critic(
        idea_name: str,
        description: str,
        existing_competitors: list[str] | None = None,
        evidence_count: int = 0,
        target_price: str = "",
    ) -> dict[str, Any]:
        try:
            res = eval_engine.critique_idea(
                idea_name,
                description,
                existing_competitors=existing_competitors,
                evidence_count=evidence_count,
                target_price=target_price,
            )
            return _safe_call_result({"critique": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Analyze technical feasibility, required skills, infrastructure, and legal constraints.")
    def feasibility_analyzer(
        idea_name: str,
        category: IdeaCategory = IdeaCategory.SAAS,
        complexity: str = "medium",
    ) -> dict[str, Any]:
        try:
            res = eval_engine.analyze_feasibility(idea_name, category, complexity=complexity)
            return _safe_call_result({"feasibility": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Estimate low, expected, and high MVP/hosting/operational costs (non-quotation).")
    def cost_estimator(
        idea_name: str,
        complexity: str = "medium",
        uses_external_paid_apis: bool = False,
    ) -> dict[str, Any]:
        try:
            res = eval_engine.estimate_costs(
                idea_name, complexity=complexity, uses_external_paid_apis=uses_external_paid_apis
            )
            return _safe_call_result({"cost_estimate": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Analyze technical, financial, market, and security risks for an idea.")
    def risk_analyzer(
        idea_name: str,
        category: IdeaCategory = IdeaCategory.SAAS,
        evidence_count: int = 0,
    ) -> dict[str, Any]:
        try:
            res = eval_engine.analyze_risks(
                idea_name, category=category, evidence_count=evidence_count
            )
            return _safe_call_result({"risk_analysis": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Compare candidate ideas side-by-side in a ranked matrix.")
    def idea_comparator(candidates: list[IdeaComparisonRow]) -> dict[str, Any]:
        try:
            res = eval_engine.compare_ideas(candidates)
            return _safe_call_result({"comparison": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(
        description="Select 1 leading idea and up to 3 backups; refuses to force a winner if evidence lacks."
    )
    def final_idea_selector(
        candidates: list[IdeaComparisonRow],
        min_score_threshold: float = 5.5,
    ) -> dict[str, Any]:
        try:
            res = eval_engine.select_final_idea(
                candidates, min_score_threshold=min_score_threshold
            )
            return _safe_call_result({"selection": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    @server.tool(description="Generate a realistic milestone roadmap from validation to post-launch.")
    def generate_roadmap(
        idea_name: str,
        category: IdeaCategory = IdeaCategory.SAAS,
        mvp_features: list[str] | None = None,
    ) -> dict[str, Any]:
        try:
            res = eval_engine.generate_roadmap(
                idea_name, category=category, mvp_features=mvp_features
            )
            return _safe_call_result({"roadmap": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()

    # --- Comparative Research Tool (Phase 2, Tool #25) ---

    @server.tool(
        description="Compare multiple products, websites, or technologies side-by-side using uniform criteria."
    )
    async def comparative_research(
        subjects: list[str],
        domain: ResearchDomain = ResearchDomain.GENERAL,
        urls_per_subject: dict[str, list[str]] | None = None,
        limit_per_source: int = 5,
        criteria: list[str] | None = None,
    ) -> dict[str, Any]:
        try:
            res = await research_engine.comparative_research(
                subjects,
                domain=domain,
                urls_per_subject=urls_per_subject,
                limit_per_source=limit_per_source,
                criteria=criteria,
            )
            return _safe_call_result({"comparison": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            safe_msg = redact_secrets(
                str(exc),
                (config.optional_search_api_key,) if config.optional_search_api_key else (),
            )
            return ToolError(ErrorCode.INTERNAL_ERROR, safe_msg).to_dict()

    # --- Phase 6 Tools (#26-#28): Business Model, Claim Verification, Source Discovery ---

    @server.tool(
        description="Analyze business model and monetization signals (confirmed vs possible vs unknown)."
    )
    async def business_model_analyzer(
        subject: str,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        try:
            res = await research_engine.analyze_business_model(
                subject, urls=urls, limit_per_source=limit_per_source
            )
            return _safe_call_result({"business_model": res.model_dump(mode="json")})
        except ToolError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            safe_msg = redact_secrets(
                str(exc),
                (config.optional_search_api_key,) if config.optional_search_api_key else (),
            )
            return ToolError(ErrorCode.INTERNAL_ERROR, safe_msg).to_dict()

    @server.tool(
        description="Verify a specific claim against retrieved public sources and detect contradictions."
    )
    async def claim_verifier(
        claim: str,
        urls: list[str] | None = None,
        subject: str = "",
        limit_per_source: int = 5,
    ) -> dict[str, Any]:
        try:
            if not claim.strip():
                raise ToolError(ErrorCode.INVALID_INPUT, "claim must not be empty.")
            brief = await research_engine.research(
                subject.strip() or claim.strip(),
                domain=ResearchDomain.GENERAL,
                urls=urls,
                limit_per_source=limit_per_source,
            )
            keywords = extract_keywords(claim)
            supporting_sources: list[dict[str, Any]] = []
            for src in brief.sources:
                rel = score_source_relevance(src, keywords)
                if src.is_first_party or rel >= 0.4:
                    supporting_sources.append(
                        {
                            "title": src.title,
                            "url": src.final_url,
                            "source_type": src.source_type.value,
                            "quality_tier": src.quality_tier.value,
                            "is_first_party": src.is_first_party,
                            "relevance_score": rel,
                            "published_at": src.published_at,
                            "excerpt": src.excerpt[:250],
                        }
                    )

            if brief.contradictions:
                status = VerificationStatus.CONFLICTING
            elif any(s["is_first_party"] for s in supporting_sources):
                status = VerificationStatus.VERIFIED
            elif supporting_sources:
                status = VerificationStatus.SUPPORTED
            else:
                status = VerificationStatus.UNVERIFIED

            return _safe_call_result(
                {
                    "verification": {
                        "claim": claim.strip(),
                        "status": status.value,
                        "confidence_indicator": brief.confidence_indicator,
                        "supporting_sources": supporting_sources,
                        "contradictions": brief.contradictions,
                        "warnings": brief.warnings,
                    }
                }
            )
        except ToolError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            safe_msg = redact_secrets(
                str(exc),
                (config.optional_search_api_key,) if config.optional_search_api_key else (),
            )
            return ToolError(ErrorCode.INTERNAL_ERROR, safe_msg).to_dict()

    @server.tool(
        description="Discover and quality-rank public sources (GitHub, Hacker News, and URLs) without synthesis."
    )
    async def source_discovery(
        topic: str = "",
        urls: list[str] | None = None,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,
    ) -> dict[str, Any]:
        try:
            if not topic.strip() and not urls:
                raise ToolError(
                    ErrorCode.INVALID_INPUT,
                    "Provide a topic or at least one URL for source discovery.",
                )
            brief = await research_engine.research(
                topic.strip() or (urls[0] if urls else ""),
                domain=ResearchDomain.GENERAL,
                urls=urls,
                limit_per_source=limit_per_source,
                include_github=include_github,
                include_hacker_news=include_hacker_news,
            )
            return _safe_call_result(
                {
                    "discovery": {
                        "topic": brief.subject,
                        "sources": [s.model_dump(mode="json") for s in brief.sources],
                        "diagnostics": brief.diagnostics.model_dump(mode="json"),
                        "warnings": brief.warnings,
                    }
                }
            )
        except ToolError as exc:
            return exc.to_dict()
        except Exception as exc:  # noqa: BLE001
            safe_msg = redact_secrets(
                str(exc),
                (config.optional_search_api_key,) if config.optional_search_api_key else (),
            )
            return ToolError(ErrorCode.INTERNAL_ERROR, safe_msg).to_dict()

    # --- Report Generation (Section 16) ---
    @server.tool(description="Generate a structured 14-section research report in Markdown or JSON.")
    def generate_research_report(
        title: str,
        executive_summary: str,
        research_objective: str,
        methodology: str = "Public multi-source retrieval and structured evidence synthesis.",
        confidence_indicator: str = "medium",
        key_findings: list[str] | None = None,
        verified_facts: list[str] | None = None,
        assumptions: list[str] | None = None,
        missing_evidence: list[str] | None = None,
        source_urls: list[str] | None = None,
        competitor_analysis: list[str] | None = None,
        market_analysis: list[str] | None = None,
        opportunities: list[str] | None = None,
        technical_feasibility: list[str] | None = None,
        cost_estimates: list[str] | None = None,
        risks: list[str] | None = None,
        recommendations: list[str] | None = None,
        limitations: list[str] | None = None,
        next_steps: list[str] | None = None,
        output_format: Literal["markdown", "json"] = "markdown",
        save_locally: bool = False,
    ) -> dict[str, Any]:
        try:
            if not title.strip() or not executive_summary.strip():
                raise ToolError(
                    ErrorCode.INVALID_INPUT,
                    "title and executive_summary must not be empty.",
                )
            from universal_innovation_tool.connectors.base import make_source_id
            from universal_innovation_tool.evidence import SourceRecord, SourceType

            src_records = [
                SourceRecord(
                    source_id=make_source_id(u),
                    url=u,
                    final_url=u,
                    title=u,
                    source_type=SourceType.USER_URL,
                )
                for u in (source_urls or [])
            ]
            report = ResearchReport(
                report_id=f"rep_{uuid.uuid4().hex[:10]}",
                title=title.strip(),
                confidence_indicator=confidence_indicator,
                executive_summary=executive_summary.strip(),
                research_objective=research_objective.strip() or title.strip(),
                methodology=methodology,
                key_findings=key_findings or [],
                verified_facts=verified_facts or [],
                assumptions=assumptions or [],
                missing_evidence=missing_evidence or [],
                sources=src_records,
                competitor_analysis=competitor_analysis or [],
                market_analysis=market_analysis or [],
                opportunities=opportunities or [],
                technical_feasibility=technical_feasibility or [],
                cost_estimates=cost_estimates or [],
                risks=risks or [],
                recommendations=recommendations or [],
                limitations=limitations or ["Based on publicly accessible sources only."],
                next_steps=next_steps or [],
            )
            saved_path: str | None = None
            if save_locally:
                reports_dir = config.storage_path.parent / "reports"
                path_obj = save_report_to_disk(report, reports_dir, output_format=output_format)
                saved_path = str(path_obj)

            store.record_report(
                report_id=report.report_id,
                title=report.title,
                output_format=output_format,
                file_path=saved_path,
                summary=report.executive_summary,
            )

            rendered = (
                render_report_markdown(report)
                if output_format == "markdown"
                else report.model_dump(mode="json")
            )
            return _safe_call_result(
                {
                    "report_id": report.report_id,
                    "format": output_format,
                    "saved_path": saved_path,
                    "report": rendered,
                }
            )
        except ToolError as exc:
            return exc.to_dict()

    # --- MCP Resources (Section 13) ---

    @server.resource(
        "reports://saved",
        name="saved_research_reports",
        description="Metadata for locally saved research reports.",
        mime_type="application/json",
    )
    def get_saved_reports() -> str:
        return json.dumps(store.list_saved_reports(), indent=2)

    @server.resource(
        "sessions://recent",
        name="research_session_metadata",
        description="Recent research session metadata.",
        mime_type="application/json",
    )
    def get_recent_sessions() -> str:
        return json.dumps(store.list_recent_sessions(), indent=2)

    @server.resource(
        "evaluations://recent",
        name="idea_evaluation_records",
        description="Recent weighted idea evaluation records.",
        mime_type="application/json",
    )
    def get_recent_evaluations() -> str:
        return json.dumps(store.list_recent_evaluations(), indent=2)

    @server.resource(
        "methodology://research",
        name="research_methodology",
        description="Research depth modes, source quality tiers, and evidence-first rules.",
        mime_type="application/json",
    )
    def get_research_methodology() -> str:
        return json.dumps(
            {
                "core_principle": "Research first. Evidence second. Analysis third. Recommendations last.",
                "depth_modes": [d.value for d in ResearchDepth],
                "source_quality_tiers": [t.value for t in SourceQualityTier],
                "verification_statuses": [v.value for v in VerificationStatus],
                "never_fabricate_unverified_claims": True,
            },
            indent=2,
        )

    @server.resource(
        "domains://supported",
        name="supported_research_domains",
        description="All supported research domains and innovation idea categories.",
        mime_type="application/json",
    )
    def get_supported_domains() -> str:
        return json.dumps(
            {
                "research_domains": [d.value for d in ResearchDomain],
                "idea_categories": [c.value for c in IdeaCategory],
            },
            indent=2,
        )

    @server.resource(
        "methodology://confidence",
        name="confidence_scoring_methodology",
        description="Explainable confidence scoring rules, caps, and contradiction penalties.",
        mime_type="application/json",
    )
    def get_confidence_methodology() -> str:
        return json.dumps(
            {
                "levels": ["insufficient", "low", "medium", "high"],
                "score_range": [0.0, 1.0],
                "rules": {
                    "zero_first_party_cap": "Score capped <= 0.59; URL/website targets capped at low/insufficient.",
                    "contradiction_penalty": "0.15 per contradiction (up to 0.30); downgrades high to medium.",
                    "historical_threshold_days": 730,
                },
            },
            indent=2,
        )

    # --- MCP Prompts (Section 13) ---

    @server.prompt(description="Universal deep research workflow prompt.")
    def universal_deep_research(topic: str) -> str:
        return (
            f"Use `deep_research` on '{topic}'. Separate verified facts from assumptions, "
            "cite all retrieved source URLs and dates, and summarize opportunities and risks."
        )

    @server.prompt(description="Competitor analysis workflow prompt.")
    def competitor_analysis(subject: str) -> str:
        return (
            f"Run `competitor_analyzer` for '{subject}', inspect public pricing and traction "
            "signals, and highlight positioning gaps."
        )

    @server.prompt(description="Market opportunity discovery prompt.")
    def market_opportunity_discovery(market: str) -> str:
        return (
            f"Run `market_analyzer` and `trend_discovery` for '{market}', then summarize "
            "validated demand signals and underserved niches."
        )

    @server.prompt(description="Innovation discovery workflow prompt.")
    def innovation_discovery(topic: str) -> str:
        return (
            f"Run `problem_discovery` and `innovation_finder` for '{topic}', then evaluate "
            "candidate ideas with `idea_evaluator` and `idea_critic`."
        )

    @server.prompt(description="Product evaluation workflow prompt.")
    def product_evaluation(product_name: str, url: str = "") -> str:
        return (
            f"Analyze '{product_name}' ({url or 'no URL provided'}) using `product_research` "
            "or `website_analyzer`, then run `competitor_analyzer`."
        )

    @server.prompt(description="Critical idea review prompt.")
    def critical_idea_review(idea_name: str, description: str) -> str:
        return (
            f"Challenge '{idea_name}' ({description}) using `idea_critic`, `risk_analyzer`, "
            "and `feasibility_analyzer`. List conditions for rejecting the idea."
        )

    @server.prompt(description="MVP roadmap creation prompt.")
    def mvp_roadmap_creation(idea_name: str) -> str:
        return (
            f"Create an actionable MVP-to-launch plan for '{idea_name}' using "
            "`idea_expander`, `cost_estimator`, and `generate_roadmap`."
        )

    @server.prompt(description="Evidence-first business model and claim verification prompt.")
    def business_model_review(subject: str, url: str = "") -> str:
        return (
            f"Analyze '{subject}' ({url or 'no URL provided'}) using `business_model_analyzer` "
            "and `claim_verifier`. Clearly separate confirmed models from possible inferences and unknowns."
        )
