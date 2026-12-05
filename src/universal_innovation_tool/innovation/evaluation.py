"""Weighted Idea Evaluation, Self-Critic, Feasibility, Cost, Risk, Selection, and Roadmap."""

from __future__ import annotations

from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.innovation.models import (
    CostBand,
    CostEstimateResult,
    CritiqueResult,
    DimensionScore,
    FeasibilityResult,
    FinalSelectionResult,
    IdeaCategory,
    IdeaComparisonResult,
    IdeaComparisonRow,
    RiskAnalysisResult,
    RiskItem,
    RoadmapPhase,
    RoadmapResult,
    WeightedEvaluationResult,
)

DEFAULT_WEIGHTS: dict[str, float] = {
    "problem_severity": 0.15,
    "demand_evidence": 0.15,
    "market_opportunity": 0.15,
    "differentiation": 0.15,
    "monetization_potential": 0.10,
    "technical_feasibility": 0.10,
    "development_cost_efficiency": 0.10,
    "competitive_position": 0.05,
    "risk_profile": 0.05,
}

_COMPLEXITY_COSTS: dict[str, tuple[int, int, int]] = {
    "low": (1500, 4000, 9000),
    "medium": (5000, 14000, 30000),
    "high": (15000, 40000, 90000),
    "very_high": (40000, 100000, 250000),
}


class EvaluationEngine:
    """Deterministic, transparent scoring, adversarial critique, and selection engine."""

    def evaluate_idea(
        self,
        idea_name: str,
        scores: dict[str, float],
        *,
        explanations: dict[str, str] | None = None,
        weights: dict[str, float] | None = None,
        evidence_count: int = 0,
    ) -> WeightedEvaluationResult:
        """Compute weighted score across the 9 standard dimensions (0-10 scale)."""
        if not idea_name.strip():
            raise ToolError(ErrorCode.INVALID_INPUT, "idea_name must not be empty.")

        active_weights = dict(weights or DEFAULT_WEIGHTS)
        weight_sum = sum(active_weights.values())
        if abs(weight_sum - 1.0) > 0.01:
            raise ToolError(
                ErrorCode.INVALID_INPUT,
                f"Evaluation weights must sum to 1.0 (got {weight_sum:.4f}).",
            )

        expl = explanations or {}
        dimensions: list[DimensionScore] = []
        total = 0.0
        any_provisional = evidence_count == 0

        for dim, weight in active_weights.items():
            raw_score = scores.get(dim)
            is_provisional = raw_score is None or (dim == "demand_evidence" and evidence_count == 0)
            score_val = float(raw_score) if raw_score is not None else 5.0
            if not (0.0 <= score_val <= 10.0):
                raise ToolError(
                    ErrorCode.INVALID_INPUT,
                    f"Score for '{dim}' must be between 0 and 10 (got {score_val}).",
                )
            if is_provisional:
                any_provisional = True
            contribution = round(score_val * weight, 4)
            total += contribution
            reason = expl.get(dim) or (
                "Provisional default (5.0) due to missing direct evidence."
                if raw_score is None
                else f"Scored {score_val:.1f}/10 with weight {weight:.0%}."
            )
            dimensions.append(
                DimensionScore(
                    dimension=dim,
                    weight=weight,
                    score=score_val,
                    weighted_contribution=contribution,
                    explanation=reason,
                    provisional=is_provisional,
                )
            )

        total_rounded = round(total, 2)
        pct = round(total_rounded * 10.0, 1)
        status_note = (
            "PROVISIONAL (insufficient supporting evidence; validate before committing resources)."
            if any_provisional
            else "Evidence-informed evaluation."
        )
        methodology = (
            f"Weighted linear sum across {len(active_weights)} dimensions (0–10 scale, weights sum to "
            f"{weight_sum:.2f}). Missing dimension scores default to 5.0 (provisional); evaluations "
            "with evidence_count == 0 are automatically marked provisional."
        )
        return WeightedEvaluationResult(
            idea_name=idea_name.strip(),
            total_score_out_of_10=total_rounded,
            total_score_percent=pct,
            provisional=any_provisional,
            dimensions=dimensions,
            summary=f"{idea_name.strip()} scored {total_rounded}/10 ({pct}%). {status_note}",
            scoring_methodology=methodology,
        )

    def critique_idea(
        self,
        idea_name: str,
        description: str,
        *,
        existing_competitors: list[str] | None = None,
        evidence_count: int = 0,
        target_price: str = "",
    ) -> CritiqueResult:
        """Adversarially challenge an idea; never auto-approves."""
        if not idea_name.strip() or not description.strip():
            raise ToolError(
                ErrorCode.INVALID_INPUT, "idea_name and description must not be empty."
            )

        competitors = existing_competitors or []
        questions = {
            "Does this already exist?": (
                f"Yes — {len(competitors)} existing solution(s) identified ({', '.join(competitors[:3])})."
                if competitors
                else "Unverified — no competitor scan provided; assume similar tools exist until proven otherwise."
            ),
            "Why would users switch?": (
                "Switching requires a 10x workflow improvement or sharp cost reduction over defaults."
            ),
            "Why would customers pay?": (
                f"Proposed pricing ({target_price}) must be validated against willingness-to-pay."
                if target_price
                else "No validated pricing or willingness-to-pay evidence provided."
            ),
            "Is the problem important enough?": (
                "Needs evidence of frequent, painful, or budget-backed user complaints."
                if evidence_count == 0
                else f"Backed by {evidence_count} retrieved public evidence item(s); verify severity."
            ),
            "Is the market overcrowded?": (
                "Moderate-to-high crowding risk given existing alternatives."
                if len(competitors) >= 3
                else "Market crowding is unverified; run competitor_analyzer before building."
            ),
            "Can it be built realistically?": (
                "Feasible only if MVP scope is tightly constrained to core value."
            ),
            "Are revenue assumptions credible?": (
                "Unvalidated until pre-orders, pilot commitments, or paid conversion tests succeed."
            ),
            "What could cause failure?": (
                "Low distribution, high customer acquisition cost, or incumbents shipping the feature."
            ),
            "What evidence contradicts the idea?": (
                "Lack of organic community demand or presence of free open-source equivalents."
            ),
            "What assumptions remain unvalidated?": (
                "Customer acquisition channel, retention after week 1, and unit economics."
            ),
        }

        weaknesses = [
            "Distribution and customer acquisition strategy is not yet proven.",
            "Unit economics and willingness-to-pay remain unvalidated.",
        ]
        if evidence_count == 0:
            weaknesses.append("Zero external evidence items attached; high risk of building for a phantom need.")
        if len(competitors) >= 3:
            weaknesses.append("Crowded competitive landscape with established incumbents.")

        verdict = (
            "reject_recommended"
            if evidence_count == 0 and len(competitors) >= 5
            else "needs_validation"
            if evidence_count < 3
            else "promising_with_caveats"
        )

        return CritiqueResult(
            idea_name=idea_name.strip(),
            verdict=verdict,
            critical_weaknesses=weaknesses,
            evidence_against=[
                "Free/open-source alternatives may satisfy 80% of the use case."
                if competitors
                else "Absence of verified demand signals in current input."
            ],
            unvalidated_assumptions=[
                "Target users experience this problem frequently enough to adopt a new tool.",
                "Acquisition cost is lower than expected customer lifetime value.",
            ],
            failure_scenarios=[
                "Users try the product once and churn due to workflow friction.",
                "Incumbent platform adds equivalent capability natively.",
                "Maintenance/support cost exceeds recurring revenue.",
            ],
            required_experiments=[
                "Interview 5-10 target users about their current workaround and budget.",
                "Run a smoke-test landing page or clickable prototype before full engineering.",
            ],
            rejection_conditions=[
                "Fewer than 20% of interviewed target users confirm the problem is top-3 priority.",
                "No viable acquisition channel with CAC below 3 months of gross margin.",
            ],
            critical_questions_answered=questions,
        )

    def analyze_feasibility(
        self,
        idea_name: str,
        category: IdeaCategory,
        *,
        complexity: str = "medium",
    ) -> FeasibilityResult:
        """Assess technical feasibility, skills, infrastructure, and legal constraints."""
        if not idea_name.strip():
            raise ToolError(ErrorCode.INVALID_INPUT, "idea_name must not be empty.")

        skills_map: dict[IdeaCategory, list[str]] = {
            IdeaCategory.ELECTRONICS: ["Embedded C/C++", "PCB Design", "Supply Chain", "Compliance"],
            IdeaCategory.GAME: ["Game Engine (Godot/Unity)", "Shader/Audio", "Game Design", "QA"],
            IdeaCategory.MOBILE_APP: ["Kotlin/Swift or Flutter", "Mobile UI", "Store Release"],
            IdeaCategory.AI_SOFTWARE: ["Python/Backend", "Prompt/Eval Engineering", "API Integration"],
        }
        skills = skills_map.get(
            category,
            ["Backend/API Engineering", "Frontend/UI or CLI", "Database Design", "DevOps"],
        )

        legal = ["Privacy policy & data protection (GDPR/CCPA if collecting user data)", "OSS license compliance"]
        if category == IdeaCategory.ELECTRONICS:
            legal.append("Hardware certifications (FCC/CE/RoHS)")

        return FeasibilityResult(
            idea_name=idea_name.strip(),
            technical_feasibility=(
                f"Feasible for a small team with scoped MVP ({complexity} complexity)."
                if complexity in {"low", "medium"}
                else f"Challenging ({complexity} complexity); requires specialized expertise and staged milestones."
            ),
            required_skills=skills,
            infrastructure=["Version control & CI", "Automated test suite", "Application hosting/storage"],
            development_complexity=complexity,
            maintenance_burden="Low-to-moderate for local-first tools; higher for multi-tenant hosted SaaS.",
            scalability_notes=(
                "Start single-region or local-first; scale stateless workers only after demand validation."
            ),
            legal_constraints=legal,
            assumptions=[
                f"Assumes standard off-the-shelf cloud/local tooling for category '{category.value}'."
            ],
        )

    def estimate_costs(
        self,
        idea_name: str,
        *,
        complexity: str = "medium",
        uses_external_paid_apis: bool = False,
    ) -> CostEstimateResult:
        """Provide low/expected/high cost bands with explicit assumptions (never quotations)."""
        if not idea_name.strip():
            raise ToolError(ErrorCode.INVALID_INPUT, "idea_name must not be empty.")

        key = complexity.lower().replace(" ", "_")
        low, exp, high = _COMPLEXITY_COSTS.get(key, _COMPLEXITY_COSTS["medium"])

        mvp_band = CostBand(
            category="MVP Development",
            low_usd=low,
            expected_usd=exp,
            high_usd=high,
            assumptions=f"Based on '{key}' complexity; assumes 1-2 builders over 4-16 weeks.",
        )
        hosting_band = CostBand(
            category="Monthly Hosting & APIs",
            low_usd=10 if not uses_external_paid_apis else 50,
            expected_usd=50 if not uses_external_paid_apis else 250,
            high_usd=250 if not uses_external_paid_apis else 1200,
            assumptions="Depends on active user volume and third-party API usage.",
        )
        ops_band = CostBand(
            category="Monthly Operational",
            low_usd=20,
            expected_usd=150,
            high_usd=600,
            assumptions="Covers domain, monitoring, backups, and basic support tooling.",
        )

        return CostEstimateResult(
            idea_name=idea_name.strip(),
            disclaimer="ESTIMATE ONLY — Not a vendor quotation. Actual costs vary by region, team, and scope.",
            mvp_development=mvp_band,
            monthly_hosting_and_api=hosting_band,
            monthly_operational=ops_band,
            total_initial_range_usd=(
                mvp_band.low_usd + hosting_band.low_usd + ops_band.low_usd,
                mvp_band.expected_usd + hosting_band.expected_usd + ops_band.expected_usd,
                mvp_band.high_usd + hosting_band.high_usd + ops_band.high_usd,
            ),
            assumptions=[
                mvp_band.assumptions,
                hosting_band.assumptions,
                ops_band.assumptions,
            ],
        )

    def analyze_risks(
        self,
        idea_name: str,
        *,
        category: IdeaCategory = IdeaCategory.SAAS,
        evidence_count: int = 0,
    ) -> RiskAnalysisResult:
        """Evaluate technical, financial, market, and security risks."""
        if not idea_name.strip():
            raise ToolError(ErrorCode.INVALID_INPUT, "idea_name must not be empty.")

        risks = [
            RiskItem(
                category="Market",
                risk="Insufficient validated customer demand before launch.",
                severity="High" if evidence_count == 0 else "Medium",
                mitigation="Conduct user discovery interviews and pre-launch smoke tests.",
            ),
            RiskItem(
                category="Technical",
                risk="Scope creep delaying MVP release and feedback loop.",
                severity="Medium",
                mitigation="Strictly cap MVP to 1-3 core workflows.",
            ),
            RiskItem(
                category="Financial",
                risk="API/infrastructure costs outpacing early revenue.",
                severity="Medium",
                mitigation="Enforce rate limits, caching, and usage caps.",
            ),
            RiskItem(
                category="Security",
                risk="Untrusted external inputs, SSRF, or secret leakage.",
                severity=(
                    "High"
                    if category in {IdeaCategory.SAAS, IdeaCategory.AI_SOFTWARE, IdeaCategory.WEB_TOOL}
                    else "Medium"
                ),
                mitigation="Validate inputs, enforce SSRF protections, redact logs, and audit dependencies.",
            ),
        ]
        overall = "High" if evidence_count == 0 else "Medium"
        return RiskAnalysisResult(
            idea_name=idea_name.strip(),
            risks=risks,
            overall_risk_level=overall,
        )

    def compare_ideas(self, rows: list[IdeaComparisonRow]) -> IdeaComparisonResult:
        """Sort and compare candidate ideas by weighted score and risk."""
        if not rows:
            raise ToolError(ErrorCode.INVALID_INPUT, "At least one idea row is required.")
        sorted_rows = sorted(
            rows,
            key=lambda r: (not r.provisional, r.weighted_score),
            reverse=True,
        )
        notes = [
            "Non-provisional (evidence-backed) ideas are ranked ahead of provisional ideas of equal score."
        ]
        return IdeaComparisonResult(candidates=sorted_rows, notes=notes)

    def select_final_idea(
        self,
        rows: list[IdeaComparisonRow],
        *,
        min_score_threshold: float = 5.5,
    ) -> FinalSelectionResult:
        """Select 1 leading idea and up to 3 backups; refuse to force a winner if evidence is insufficient."""
        if not rows:
            raise ToolError(ErrorCode.INVALID_INPUT, "At least one candidate idea is required.")

        compared = self.compare_ideas(rows).candidates
        evidence_backed = [r for r in compared if not r.provisional]

        if not evidence_backed:
            return FinalSelectionResult(
                winner_selected=False,
                comparison_matrix=compared,
                major_weaknesses=[
                    "All candidate ideas are provisional due to missing supporting evidence."
                ],
                insufficient_evidence_reason=(
                    "Cannot responsibly select a winning idea when all candidates lack verified "
                    "supporting evidence. Gather market/user evidence first."
                ),
            )

        best = evidence_backed[0]
        if best.weighted_score < min_score_threshold:
            return FinalSelectionResult(
                winner_selected=False,
                comparison_matrix=compared,
                major_weaknesses=[
                    f"Highest-scoring candidate '{best.idea_name}' scored {best.weighted_score}/10, "
                    f"below the {min_score_threshold}/10 threshold."
                ],
                insufficient_evidence_reason=(
                    "No candidate meets the minimum quality threshold for recommendation."
                ),
            )

        backups = [r for r in compared if r.idea_name != best.idea_name][:3]
        return FinalSelectionResult(
            winner_selected=True,
            leading_idea=best,
            backup_ideas=backups,
            reasons_for_selection=[
                f"Highest evidence-backed weighted score ({best.weighted_score}/10).",
                f"Feasibility: {best.feasibility_level}; Overall risk: {best.overall_risk}.",
            ],
            comparison_matrix=compared,
            major_weaknesses=[best.major_weakness] if best.major_weakness else [],
        )

    def generate_roadmap(
        self,
        idea_name: str,
        *,
        category: IdeaCategory = IdeaCategory.SAAS,
        mvp_features: list[str] | None = None,
    ) -> RoadmapResult:
        """Generate a realistic milestone roadmap from validation through post-launch."""
        if not idea_name.strip():
            raise ToolError(ErrorCode.INVALID_INPUT, "idea_name must not be empty.")

        mvp = mvp_features or [
            "Core workflow implementation",
            "Input validation and error handling",
            "Basic onboarding and documentation",
        ]
        feasibility = self.analyze_feasibility(idea_name, category)

        phases = [
            RoadmapPhase(
                phase="Phase 1: Problem & Demand Validation",
                duration_estimate="Weeks 1-2",
                objectives=["Confirm problem severity and willingness to adopt"],
                deliverables=["10 user interviews", "Validated problem brief", "Go/No-Go decision"],
            ),
            RoadmapPhase(
                phase="Phase 2: MVP Architecture & Core Build",
                duration_estimate="Weeks 3-6",
                objectives=["Build minimal end-to-end working product"],
                deliverables=mvp,
            ),
            RoadmapPhase(
                phase="Phase 3: Testing, Security & Pilot Launch",
                duration_estimate="Weeks 7-8",
                objectives=["Verify reliability, security, and real-user feedback"],
                deliverables=["Automated test suite", "Security review", "Beta pilot with 5-10 users"],
            ),
            RoadmapPhase(
                phase="Phase 4: Monetization & Public Launch",
                duration_estimate="Weeks 9-10",
                objectives=["Enable billing/licensing and public distribution"],
                deliverables=["Pricing page/checkout", "Launch documentation", "Analytics"],
            ),
        ]

        return RoadmapResult(
            idea_name=idea_name.strip(),
            research_validation=["User interviews", "Competitor pricing audit", "Smoke test"],
            mvp_scope=mvp,
            architecture=["Modular core engine", "Strict input/output schemas", "Local/cloud persistence"],
            required_skills=feasibility.required_skills,
            phases=phases,
            testing_strategy=["Unit tests", "Integration tests with fixtures", "Security/SSRF checks"],
            launch_preparation=["README & quickstart", "Error telemetry", "Feedback channel"],
            monetization_implementation=["Validate free-to-paid conversion or pilot contracts"],
            post_launch_improvements=["Iterate on top user drop-off points and retention metrics"],
        )
