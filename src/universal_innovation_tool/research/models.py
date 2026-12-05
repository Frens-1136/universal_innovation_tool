"""Structured data models for Universal Research & Market Intelligence."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

from universal_innovation_tool.evidence import ConfidenceAssessment, EvidenceItem, SourceRecord
from universal_innovation_tool.evidence import ResearchDepth as ResearchDepth


class ResearchDomain(StrEnum):
    """Supported research domains."""

    GENERAL = "general"
    WEBSITE = "website"
    WEB_APP = "web_app"
    ANDROID_APP = "android_app"
    IOS_APP = "ios_app"
    GAME = "game"
    DESKTOP_SOFTWARE = "desktop_software"
    SAAS = "saas"
    AI_TOOL = "ai_tool"
    PHYSICAL_PRODUCT = "physical_product"
    ELECTRONICS = "electronics"
    HARDWARE = "hardware"
    BUSINESS_MODEL = "business_model"
    STARTUP = "startup"
    INDUSTRY = "industry"
    MARKET = "market"
    TECHNOLOGY = "technology"
    OPEN_SOURCE = "open_source"
    FRAMEWORK = "framework"
    DIGITAL_SERVICE = "digital_service"
    ADVERTISING = "advertising"


class RetrievalFailure(BaseModel):
    """Structured diagnostic record for a failed or blocked source retrieval."""

    url: str
    status_code: int | None = None
    error_code: str = ""
    reason: str = ""


class ResearchDiagnostics(BaseModel):
    """Source quality, HTTP status, and retrieval diagnostics for a research run."""

    http_statuses: dict[str, int | str] = Field(default_factory=dict)
    retrieval_failures: list[RetrievalFailure] = Field(default_factory=list)
    successful_sources: int = 0
    rejected_sources: int = 0
    first_party_sources: int = 0
    third_party_sources: int = 0
    historical_sources: int = 0
    discovery_methods_used: list[str] = Field(default_factory=list)


class ResearchBrief(BaseModel):
    """Comprehensive research output separating verified evidence from assumptions."""

    subject: str
    domain: ResearchDomain
    depth: ResearchDepth = ResearchDepth.STANDARD
    research_questions: list[str] = Field(default_factory=list)
    overview: str
    features: list[str] = Field(default_factory=list)
    target_audience: list[str] = Field(default_factory=list)
    problems_addressed: list[str] = Field(default_factory=list)
    existing_solutions: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    market_positioning: str = ""
    pricing: list[str] = Field(default_factory=list)
    monetization: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    customer_feedback: list[str] = Field(default_factory=list)
    demand_signals: list[str] = Field(default_factory=list)
    technical_requirements: list[str] = Field(default_factory=list)
    development_complexity: str = "Unknown (requires technical scoping)"
    improvement_opportunities: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    reasonable_inferences: list[str] = Field(default_factory=list)
    assumptions_and_estimates: list[str] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    first_party_evidence: list[EvidenceItem] = Field(default_factory=list)
    third_party_evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    confidence_indicator: str = "medium"
    confidence_assessment: ConfidenceAssessment | None = None
    contradictions: list[str] = Field(default_factory=list)
    diagnostics: ResearchDiagnostics = Field(default_factory=ResearchDiagnostics)


class CompetitorProfile(BaseModel):
    """Profile of a discovered or analyzed competitor."""

    name: str
    url: str | None = None
    source_type: str
    competitor_type: str = "product_or_repo"
    relevance_score: float = 0.0
    summary: str
    traction_signals: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class CompetitorComparisonRow(BaseModel):
    """Structured row in a competitor comparison matrix."""

    name: str
    url: str | None = None
    competitor_type: str
    relevance_score: float = 0.0
    traction_summary: str = ""
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class CompetitorAnalysisResult(BaseModel):
    """Structured competitor landscape analysis."""

    subject: str
    competitors: list[CompetitorProfile] = Field(default_factory=list)
    market_discussions: list[CompetitorProfile] = Field(default_factory=list)
    comparison_matrix: list[CompetitorComparisonRow] = Field(default_factory=list)
    feature_gaps: list[str] = Field(default_factory=list)
    positioning_gaps: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    assumptions_and_estimates: list[str] = Field(default_factory=list)
    source_quality_note: str = ""
    evidence: list[EvidenceItem] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BusinessModelAnalysis(BaseModel):
    """Structured business model analysis separating confirmed, possible, and unknown aspects."""

    subject: str
    confirmed_models: list[str] = Field(default_factory=list)
    possible_models: list[str] = Field(default_factory=list)
    unknown_aspects: list[str] = Field(default_factory=list)
    pricing_evidence: list[str] = Field(default_factory=list)
    confidence_indicator: str = "low"
    evidence: list[EvidenceItem] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class MarketAnalysisResult(BaseModel):
    """Structured market intelligence output."""

    market_or_industry: str
    summary: str
    demand_signals: list[str] = Field(default_factory=list)
    existing_players: list[str] = Field(default_factory=list)
    monetization_models: list[str] = Field(default_factory=list)
    market_gaps: list[str] = Field(default_factory=list)
    entry_barriers: list[str] = Field(default_factory=list)
    estimate_methodology: str = ""
    limitations: list[str] = Field(default_factory=list)
    confidence_indicator: str = "low"
    evidence: list[EvidenceItem] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TrendSignal(BaseModel):
    """Observed public trend signal with provenance."""

    topic: str
    signal_summary: str
    source_title: str
    source_url: str
    published_at: str | None = None
    engagement_metric: str = ""


class TrendDiscoveryResult(BaseModel):
    """Aggregated public trend signals."""

    topic: str
    signals: list[TrendSignal] = Field(default_factory=list)
    emerging_opportunities: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ComparativeSubjectEntry(BaseModel):
    """Uniform comparison profile for one subject in a comparative research run."""

    subject: str
    domain: ResearchDomain
    confidence_indicator: str
    sources_count: int = 0
    first_party_sources: int = 0
    third_party_sources: int = 0
    features: list[str] = Field(default_factory=list)
    pricing: list[str] = Field(default_factory=list)
    monetization: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)


class ComparativeResearchResult(BaseModel):
    """Side-by-side comparative research across multiple subjects using uniform criteria."""

    subjects: list[str]
    domain: ResearchDomain
    criteria: list[str] = Field(default_factory=list)
    entries: list[ComparativeSubjectEntry] = Field(default_factory=list)
    meaningful_differences: list[str] = Field(default_factory=list)
    missing_information_summary: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
