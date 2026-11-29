"""Universal Research Engine and Market/Competitor/Trend analyzers."""

from __future__ import annotations

import re

from universal_innovation_tool.connectors.registry import (
    ConnectorRegistry,
    deduplicate_evidence,
    deduplicate_sources,
    extract_keywords,
    score_source_relevance,
)
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import (
    EvidenceItem,
    SourceRecord,
    SourceType,
    VerificationStatus,
)
from universal_innovation_tool.research.models import (
    CompetitorAnalysisResult,
    CompetitorProfile,
    MarketAnalysisResult,
    ResearchBrief,
    ResearchDomain,
    TrendDiscoveryResult,
    TrendSignal,
)

_PRICE_RE = re.compile(
    r"(?:\$|USD|EUR|€|£)\s?\d+(?:[.,]\d+)?(?:\s*/\s*(?:month|mo|year|yr|seat))?",
    re.I,
)

_DOMAIN_HINTS: dict[ResearchDomain, dict[str, str]] = {
    ResearchDomain.WEBSITE: {
        "complexity": "Low to Medium (depends on backend integrations and auth)",
        "tech_hint": "HTTP/HTML, CDN, analytics, responsive UI, SEO metadata",
    },
    ResearchDomain.ANDROID_APP: {
        "complexity": "Medium to High (device matrix, Play Store compliance, offline sync)",
        "tech_hint": "Kotlin/Java or cross-platform (Flutter/React Native), Play Billing",
    },
    ResearchDomain.IOS_APP: {
        "complexity": "Medium to High (App Store review guidelines, iOS SDK lifecycle)",
        "tech_hint": "Swift/SwiftUI or cross-platform, StoreKit",
    },
    ResearchDomain.GAME: {
        "complexity": "High (real-time rendering, physics, audio, asset pipeline, balancing)",
        "tech_hint": "Godot/Unity/Unreal, frame-rate budgeting, input handling, store SDKs",
    },
    ResearchDomain.DESKTOP_SOFTWARE: {
        "complexity": "Medium to High (OS packaging, code signing, auto-update)",
        "tech_hint": "Native or Electron/Tauri/Qt, installers for Windows/macOS/Linux",
    },
    ResearchDomain.ELECTRONICS: {
        "complexity": "Very High (BOM sourcing, PCB, firmware, certifications FCC/CE)",
        "tech_hint": "MCU/SoC firmware, PCB CAD, enclosure manufacturing, supply chain",
    },
    ResearchDomain.HARDWARE: {
        "complexity": "Very High (industrial design, tooling, QA, logistics)",
        "tech_hint": "Embedded firmware, mechanical CAD, compliance testing",
    },
    ResearchDomain.SAAS: {
        "complexity": "Medium (multi-tenant auth, billing, reliability, support)",
        "tech_hint": "API backend, database, billing integration, observability",
    },
    ResearchDomain.AI_TOOL: {
        "complexity": "Medium (prompt/model orchestration, evaluation, latency & cost control)",
        "tech_hint": "Model provider integration, structured outputs, rate limiting",
    },
}


def _extract_pricing_mentions(sources: list[SourceRecord]) -> list[str]:
    found: list[str] = []
    for src in sources:
        blob = f"{src.excerpt} {src.metadata.get('body_preview', '')}"
        for match in _PRICE_RE.findall(blob):
            cleaned = match.strip()
            if cleaned and cleaned not in found:
                found.append(f"{cleaned} (mentioned on {src.domain or src.title})")
    return found[:8]


def _extract_features_from_sources(sources: list[SourceRecord]) -> list[str]:
    features: list[str] = []
    for src in sources:
        headings = str(src.metadata.get("headings", ""))
        for part in headings.split(" | "):
            p = part.strip()
            if 4 <= len(p) <= 100 and p not in features:
                features.append(p)
        if len(features) >= 10:
            break
    return features[:10]


def _compute_confidence(sources: list[SourceRecord]) -> str:
    if len(sources) >= 4:
        return "high"
    if len(sources) >= 2:
        return "medium"
    if len(sources) == 1:
        return "low"
    return "insufficient"


def _is_url_like(text: str) -> bool:
    lower = text.strip().lower()
    return lower.startswith(("http://", "https://"))


class UniversalResearchEngine:
    """Coordinates public connectors to produce evidence-backed research intelligence."""

    def __init__(self, registry: ConnectorRegistry) -> None:
        self._registry = registry

    async def research(
        self,
        subject: str,
        *,
        domain: ResearchDomain = ResearchDomain.GENERAL,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,
    ) -> ResearchBrief:
        """Perform structured multi-source research on any product, market, or technology."""
        cleaned_subject = subject.strip()
        if not cleaned_subject and not urls:
            raise ToolError(
                ErrorCode.INVALID_INPUT,
                "Provide a non-empty research subject or at least one URL.",
            )

        sources: list[SourceRecord] = []
        evidence: list[EvidenceItem] = []
        warnings: list[str] = []

        if urls:
            url_res = await self._registry.fetch_urls(urls)
            sources.extend(url_res.sources)
            evidence.extend(url_res.evidence)
            warnings.extend(url_res.warnings)

        # Query public search connectors with clean subject (no noisy suffix pollution),
        # and skip keyword search when subject is just a raw URL.
        if cleaned_subject and not _is_url_like(cleaned_subject):
            pub_res = await self._registry.search_public_sources(
                cleaned_subject,
                limit_per_source=limit_per_source,
                include_github=include_github,
                include_hacker_news=include_hacker_news,
            )
            keywords = extract_keywords(cleaned_subject)
            filtered_sources = [
                src
                for src in pub_res.sources
                if score_source_relevance(src, keywords) > 0.0
            ]
            # Keep original if all were filtered out so caller sees what matched, or keep empty
            kept_urls = {s.final_url for s in filtered_sources}
            sources.extend(filtered_sources)
            evidence.extend([ev for ev in pub_res.evidence if ev.source_url in kept_urls])
            warnings.extend(pub_res.warnings)

        sources = deduplicate_sources(sources)
        evidence = deduplicate_evidence(evidence)

        if not sources:
            warnings.append(
                "No public sources were retrieved. Findings below reflect missing evidence "
                "rather than verified market facts."
            )

        verified_facts = [
            ev.claim
            for ev in evidence
            if ev.verification_status
            in {VerificationStatus.VERIFIED, VerificationStatus.SUPPORTED}
        ][:12]

        features = _extract_features_from_sources(sources)
        pricing = _extract_pricing_mentions(sources)

        existing_solutions: list[str] = []
        demand_signals: list[str] = []
        customer_feedback: list[str] = []
        for src in sources:
            if src.source_type == SourceType.GITHUB_REPO:
                stars = src.metadata.get("stars", 0)
                full_name = src.metadata.get("full_name", src.title)
                existing_solutions.append(f"{full_name} ({stars} GitHub stars)")
            elif src.source_type == SourceType.HACKER_NEWS:
                pts = src.metadata.get("points", 0)
                comments = src.metadata.get("num_comments", 0)
                demand_signals.append(f"HN: '{src.title}' ({pts} pts, {comments} comments)")
                if int(comments or 0) > 0:
                    customer_feedback.append(
                        f"Active discussion ({comments} comments) on '{src.title}'"
                    )

        ctx = _DOMAIN_HINTS.get(domain, {})
        tech_reqs = [ctx["tech_hint"]] if "tech_hint" in ctx else []
        complexity = ctx.get(
            "complexity",
            "Medium (estimate pending concrete architecture and scope)",
        )

        assumptions: list[str] = [
            f"Assumption: Complexity estimated as '{complexity}' for domain '{domain.value}'.",
        ]
        if not pricing:
            assumptions.append(
                "Assumption: No explicit public pricing found in retrieved sources; "
                "monetization model requires validation."
            )
        if not customer_feedback:
            assumptions.append(
                "Assumption: Direct customer complaints/reviews were not found in retrieved "
                "public sources; user interviews or app-store review sampling recommended."
            )

        overview = (
            f"Retrieved {len(sources)} relevant public source(s) for "
            f"'{cleaned_subject or urls}' in domain '{domain.value}'."
            if sources
            else f"No public sources retrieved for '{cleaned_subject or urls}'."
        )

        return ResearchBrief(
            subject=cleaned_subject or (urls[0] if urls else ""),
            domain=domain,
            overview=overview,
            features=features,
            target_audience=[
                f"Users and buyers evaluating {cleaned_subject or 'the target domain'}"
            ],
            problems_addressed=[
                "See retrieved source excerpts and community discussions for specific pain points."
            ]
            if sources
            else [],
            existing_solutions=existing_solutions[:8],
            competitors=existing_solutions[:6],
            market_positioning=(
                "Derived from retrieved public repositories, web pages, and community threads."
                if sources
                else "Unverified (no public sources retrieved)."
            ),
            pricing=pricing,
            monetization=(
                pricing
                if pricing
                else ["Subscription / SaaS", "One-time license", "Open-core / Support"]
            ),
            strengths=[f"Verified public presence across {len(sources)} source(s)."]
            if sources
            else [],
            weaknesses=[
                "Limited public review depth without targeted user interviews or store APIs."
            ],
            customer_feedback=customer_feedback[:8],
            demand_signals=demand_signals[:8],
            technical_requirements=tech_reqs,
            development_complexity=complexity,
            improvement_opportunities=[
                "Synthesize client-side reasoning over retrieved evidence to identify "
                "underserved workflows."
            ],
            risks=[
                "Incomplete public data",
                "Incumbent competition" if existing_solutions else "Unproven market demand",
            ],
            verified_facts=verified_facts,
            assumptions_and_estimates=assumptions,
            sources=sources,
            evidence=evidence,
            warnings=list(dict.fromkeys(warnings)),
            confidence_indicator=_compute_confidence(sources),
        )

    async def analyze_competitors(
        self,
        subject: str,
        *,
        competitor_urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> CompetitorAnalysisResult:
        """Identify, relevance-filter, and profile public competitors vs. market discussions."""
        brief = await self.research(
            subject,
            domain=ResearchDomain.MARKET,
            urls=competitor_urls,
            limit_per_source=limit_per_source,
        )
        keywords = extract_keywords(subject)
        direct_competitors: list[CompetitorProfile] = []
        market_discussions: list[CompetitorProfile] = []

        for src in brief.sources:
            rel = score_source_relevance(src, keywords)
            if src.source_type != SourceType.USER_URL and rel < 0.2:
                continue

            traction: list[str] = []
            is_product = src.source_type in {SourceType.USER_URL, SourceType.GITHUB_REPO}
            if src.source_type == SourceType.GITHUB_REPO:
                traction.append(f"{src.metadata.get('stars', 0)} GitHub stars")
                traction.append(f"{src.metadata.get('forks', 0)} forks")
                if src.metadata.get("language"):
                    traction.append(f"Language: {src.metadata['language']}")
            elif src.source_type == SourceType.HACKER_NEWS:
                traction.append(f"{src.metadata.get('points', 0)} HN points")
                traction.append(f"{src.metadata.get('num_comments', 0)} comments")
                if src.title.lower().startswith(("show hn:", "launch hn:")):
                    is_product = True

            profile = CompetitorProfile(
                name=src.title,
                url=src.final_url,
                source_type=src.source_type.value,
                competitor_type="product_or_repo" if is_product else "community_discussion",
                relevance_score=rel,
                summary=src.excerpt[:250],
                traction_signals=traction,
                strengths=["Publicly accessible presence"] if src.final_url else [],
                weaknesses=(
                    ["Requires deeper pricing/UX inspection"]
                    if src.source_type != SourceType.USER_URL
                    else []
                ),
            )
            if is_product:
                direct_competitors.append(profile)
            else:
                market_discussions.append(profile)

        direct_competitors.sort(key=lambda c: c.relevance_score, reverse=True)
        market_discussions.sort(key=lambda c: c.relevance_score, reverse=True)

        gaps = (
            [
                "Inspect open issues and community threads across top competitors for unmet needs."
            ]
            if direct_competitors or market_discussions
            else ["No relevant public competitors retrieved; provide competitor URLs or broaden terms."]
        )
        quality_note = (
            f"Found {len(direct_competitors)} product/repo candidate(s) and "
            f"{len(market_discussions)} community discussion(s) after relevance filtering."
        )
        return CompetitorAnalysisResult(
            subject=subject,
            competitors=direct_competitors,
            market_discussions=market_discussions,
            positioning_gaps=gaps,
            verified_facts=brief.verified_facts,
            assumptions_and_estimates=brief.assumptions_and_estimates,
            source_quality_note=quality_note,
            evidence=brief.evidence,
            sources=brief.sources,
            warnings=brief.warnings,
        )

    async def analyze_market(
        self,
        market_or_industry: str,
        *,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> MarketAnalysisResult:
        """Analyze market demand signals, existing players, and potential gaps."""
        brief = await self.research(
            market_or_industry,
            domain=ResearchDomain.MARKET,
            urls=urls,
            limit_per_source=limit_per_source,
        )
        return MarketAnalysisResult(
            market_or_industry=market_or_industry,
            summary=brief.overview,
            demand_signals=brief.demand_signals,
            existing_players=brief.existing_solutions,
            monetization_models=brief.monetization,
            market_gaps=brief.improvement_opportunities,
            entry_barriers=brief.risks,
            evidence=brief.evidence,
            sources=brief.sources,
            warnings=brief.warnings,
        )

    async def discover_trends(
        self,
        topic: str,
        *,
        rss_urls: list[str] | None = None,
        limit_per_source: int = 6,
    ) -> TrendDiscoveryResult:
        """Discover public trend signals from Hacker News, GitHub, and optional RSS feeds."""
        cleaned = topic.strip()
        if not cleaned and not rss_urls:
            raise ToolError(
                ErrorCode.INVALID_INPUT,
                "Provide a topic or at least one RSS feed URL.",
            )

        sources: list[SourceRecord] = []
        evidence: list[EvidenceItem] = []
        warnings: list[str] = []

        if cleaned:
            pub_res = await self._registry.search_public_sources(
                cleaned, limit_per_source=limit_per_source
            )
            sources.extend(pub_res.sources)
            evidence.extend(pub_res.evidence)
            warnings.extend(pub_res.warnings)

        if rss_urls:
            for feed_url in rss_urls[:5]:
                try:
                    rss_res = await self._registry.rss.fetch(feed_url, limit=limit_per_source)
                    sources.extend(rss_res.sources)
                    evidence.extend(rss_res.evidence)
                except ToolError as exc:
                    warnings.append(f"RSS feed '{feed_url}' skipped: {exc.message}")

        sources = deduplicate_sources(sources)
        evidence = deduplicate_evidence(evidence)

        signals: list[TrendSignal] = []
        for src in sources:
            metric = ""
            if src.source_type == SourceType.HACKER_NEWS:
                pts = src.metadata.get("points", 0)
                comments = src.metadata.get("num_comments", 0)
                metric = f"{pts} pts / {comments} comments"
            elif src.source_type == SourceType.GITHUB_REPO:
                metric = f"{src.metadata.get('stars', 0)} stars"

            signals.append(
                TrendSignal(
                    topic=cleaned or "RSS Feed",
                    signal_summary=src.excerpt[:220],
                    source_title=src.title,
                    source_url=src.final_url,
                    published_at=src.published_at,
                    engagement_metric=metric,
                )
            )

        opportunities = (
            [f"Investigate high-engagement threads among {len(signals)} retrieved signals."]
            if signals
            else ["No trend signals retrieved; try broader terms or add RSS feed URLs."]
        )
        return TrendDiscoveryResult(
            topic=cleaned or "RSS",
            signals=signals,
            emerging_opportunities=opportunities,
            evidence=evidence,
            sources=sources,
            warnings=list(dict.fromkeys(warnings)),
        )
