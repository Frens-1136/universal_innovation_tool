"""Pydantic models for Innovation Intelligence, Scoring, Critique, Cost/Risk, and Roadmaps."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

from universal_innovation_tool.evidence import EvidenceItem, SourceRecord


class IdeaCategory(StrEnum):
    """Supported innovation categories."""

    SAAS = "saas"
    AI_SOFTWARE = "ai_software"
    MOBILE_APP = "mobile_app"
    WEB_TOOL = "web_tool"
    GAME = "game"
    DEVELOPER_TOOL = "developer_tool"
    CONSUMER_PRODUCT = "consumer_product"
    ELECTRONICS = "electronics"
    AUTOMATION = "automation"
    EDUCATION = "education"
    PRODUCTIVITY = "productivity"
    MARKETPLACE = "marketplace"
    DIGITAL_SERVICE = "digital_service"


class ProblemFinding(BaseModel):
    """Customer or market problem backed by public evidence."""

    problem: str
    affected_users: str
    severity_signal: str
    source_title: str
    source_url: str | None = None
    evidence_excerpt: str = ""


class ProblemDiscoveryResult(BaseModel):
    """Aggregated problem discovery output."""

    topic: str
    problems: list[ProblemFinding] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class IdeaConcept(BaseModel):
    """Structured product/business idea candidate."""

    idea_id: str
    name: str
    category: IdeaCategory
    description: str
    problem_solved: str
    target_audience: str
    unique_value_proposition: str
    differentiation: str = ""
    features: list[str] = Field(default_factory=list)
    monetization: list[str] = Field(default_factory=list)
    technical_complexity: str
    risks: list[str] = Field(default_factory=list)
    evidence_urls: list[str] = Field(default_factory=list)
    research_gaps_addressed: list[str] = Field(default_factory=list)
    validation_experiments: list[str] = Field(default_factory=list)
    hypothesis_status: str = "Generated hypothesis (requires validation against market evidence)"
    provisional_notes: list[str] = Field(default_factory=list)


class ExpandedIdea(BaseModel):
    """Detailed expansion of a single idea concept."""

    idea_id: str
    name: str
    product_concept: str
    target_users: list[str]
    feature_roadmap: list[str]
    mvp_scope: list[str]
    differentiation: str
    architecture: list[str]
    monetization: list[str]
    go_to_market: list[str]
    risks: list[str]


class DimensionScore(BaseModel):
    """Individual weighted evaluation dimension."""

    dimension: str
    weight: float = Field(ge=0.0, le=1.0)
    score: float = Field(ge=0.0, le=10.0)
    weighted_contribution: float
    explanation: str
    provisional: bool = False


class WeightedEvaluationResult(BaseModel):
    """Complete weighted evaluation for an idea."""

    idea_name: str
    total_score_out_of_10: float
    total_score_percent: float
    provisional: bool
    dimensions: list[DimensionScore]
    summary: str
    scoring_methodology: str = ""


class CritiqueResult(BaseModel):
    """Self-critic adversarial evaluation of an idea."""

    idea_name: str
    verdict: str
    critical_weaknesses: list[str]
    evidence_against: list[str]
    unvalidated_assumptions: list[str]
    failure_scenarios: list[str]
    required_experiments: list[str]
    rejection_conditions: list[str]
    critical_questions_answered: dict[str, str]


class FeasibilityResult(BaseModel):
    """Technical and operational feasibility assessment."""

    idea_name: str
    technical_feasibility: str
    required_skills: list[str]
    infrastructure: list[str]
    development_complexity: str
    maintenance_burden: str
    scalability_notes: str
    legal_constraints: list[str]
    assumptions: list[str]


class CostBand(BaseModel):
    """Low / Expected / High non-quotation cost estimate."""

    category: str
    low_usd: int = Field(ge=0)
    expected_usd: int = Field(ge=0)
    high_usd: int = Field(ge=0)
    assumptions: str


class CostEstimateResult(BaseModel):
    """Structured cost estimation (explicitly not a vendor quotation)."""

    idea_name: str
    disclaimer: str
    mvp_development: CostBand
    monthly_hosting_and_api: CostBand
    monthly_operational: CostBand
    total_initial_range_usd: tuple[int, int, int]
    assumptions: list[str]


class RiskItem(BaseModel):
    """Categorized risk entry."""

    category: str
    risk: str
    severity: str
    mitigation: str


class RiskAnalysisResult(BaseModel):
    """Multi-category risk assessment."""

    idea_name: str
    risks: list[RiskItem]
    overall_risk_level: str


class IdeaComparisonRow(BaseModel):
    """Single row in an idea comparison matrix."""

    idea_name: str
    weighted_score: float
    provisional: bool
    feasibility_level: str
    expected_mvp_cost_usd: int
    overall_risk: str
    major_weakness: str


class IdeaComparisonResult(BaseModel):
    """Side-by-side comparison matrix for candidate ideas."""

    candidates: list[IdeaComparisonRow]
    notes: list[str] = Field(default_factory=list)


class FinalSelectionResult(BaseModel):
    """Final selection of 1 leading idea and up to 3 backups (or refusal if evidence lacks)."""

    winner_selected: bool
    leading_idea: IdeaComparisonRow | None = None
    backup_ideas: list[IdeaComparisonRow] = Field(default_factory=list)
    reasons_for_selection: list[str] = Field(default_factory=list)
    comparison_matrix: list[IdeaComparisonRow] = Field(default_factory=list)
    major_weaknesses: list[str] = Field(default_factory=list)
    insufficient_evidence_reason: str | None = None


class RoadmapPhase(BaseModel):
    """Milestone phase in a development roadmap."""

    phase: str
    duration_estimate: str
    objectives: list[str]
    deliverables: list[str]


class RoadmapResult(BaseModel):
    """Realistic MVP-to-post-launch development roadmap."""

    idea_name: str
    research_validation: list[str]
    mvp_scope: list[str]
    architecture: list[str]
    required_skills: list[str]
    phases: list[RoadmapPhase]
    testing_strategy: list[str]
    launch_preparation: list[str]
    monetization_implementation: list[str]
    post_launch_improvements: list[str]
