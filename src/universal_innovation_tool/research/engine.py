"""Universal Research Engine and Market/Competitor/Trend analyzers."""

from __future__ import annotations

import re

from universal_innovation_tool.connectors.registry import (
    ConnectorRegistry,
    deduplicate_evidence,
    deduplicate_sources,
    extract_domain_keyword,
    extract_keywords,
    is_first_party_source,
    normalize_domain,
    score_source_relevance,
)
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import (
    ConfidenceAssessment,
    EvidenceItem,
    ResearchDepth,
    SourceRecord,
    SourceType,
    VerificationStatus,
    assess_confidence,
    detect_contradictions,
)
from universal_innovation_tool.research.models import (
    BusinessModelAnalysis,
    ComparativeResearchResult,
    ComparativeSubjectEntry,
    CompetitorAnalysisResult,
    CompetitorComparisonRow,
    CompetitorProfile,
    MarketAnalysisResult,
    ResearchBrief,
    ResearchDiagnostics,
    ResearchDomain,
    RetrievalFailure,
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
    ordered = sorted(sources, key=lambda s: not s.is_first_party)
    for src in ordered:
        blob = f"{src.excerpt} {src.metadata.get('body_preview', '')}"
        for match in _PRICE_RE.findall(blob):
            cleaned = match.strip()
            entry = f"{cleaned} (mentioned on {src.domain or src.title})"
            if cleaned and entry not in found:
                found.append(entry)
    return found[:8]


_MONETIZATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Subscription / SaaS", re.compile(r"\b(?:subscription|monthly plan|annual plan|per month|per seat)\b", re.I)),
    ("Freemium", re.compile(r"\bfreemium\b", re.I)),
    ("Advertising / Sponsored listings", re.compile(r"\b(?:advertising|ad-supported|sponsored listing)\b", re.I)),
    ("Marketplace / Transaction fee", re.compile(r"\b(?:marketplace fee|commission|transaction fee)\b", re.I)),
    ("Enterprise licensing", re.compile(r"\b(?:enterprise plan|enterprise license|custom pricing)\b", re.I)),
    ("Open-source / Free", re.compile(r"\b(?:open[- ]source|mit license|apache[- ]2\.0)\b", re.I)),
)


def _extract_verified_monetization(sources: list[SourceRecord], pricing: list[str]) -> list[str]:
    """Return only evidence-backed monetization models, never generic assumptions."""
    if pricing:
        return pricing
    found: list[str] = []
    # Prefer first-party official website/docs pages for business model facts
    first_party = [
        s
        for s in sources
        if s.is_first_party
        and s.retrieval_status == "retrieved"
        and s.source_type in {SourceType.USER_URL, SourceType.WEBSITE, SourceType.OFFICIAL_DOCS}
    ]
    for src in first_party:
        blob = f"{src.excerpt} {src.metadata.get('body_preview', '')}"
        for label, pattern in _MONETIZATION_PATTERNS:
            if pattern.search(blob):
                item = f"{label} (evidenced on {src.domain or src.title})"
                if item not in found:
                    found.append(item)
    return found if found else ["Not verified from available sources."]


def _extract_features_from_sources(sources: list[SourceRecord]) -> list[str]:
    features: list[str] = []
    ordered = sorted(sources, key=lambda s: not s.is_first_party)
    for src in ordered:
        headings = str(src.metadata.get("headings", ""))
        for part in headings.split(" | "):
            p = part.strip()
            if 4 <= len(p) <= 100 and p not in features:
                features.append(p)
        if len(features) >= 10:
            break
    return features[:10]


def _compute_confidence(
    sources: list[SourceRecord],
    *,
    first_party_count: int = 0,
    urls_requested: bool = False,
    domain: ResearchDomain = ResearchDomain.GENERAL,
    contradiction_count: int = 0,
) -> str:
    """Compute evidence-based confidence, capping when first-party evidence is absent."""
    return assess_confidence(
        sources,
        first_party_count=first_party_count,
        urls_requested=urls_requested,
        domain=domain.value,
        contradiction_count=contradiction_count,
    ).level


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
        depth: ResearchDepth = ResearchDepth.STANDARD,
    ) -> ResearchBrief:
        """Perform structured multi-source research on any product, market, or technology."""
        cleaned_subject = subject.strip()
        if not cleaned_subject and not urls:
            raise ToolError(
                ErrorCode.INVALID_INPUT,
                "Provide a non-empty research subject or at least one URL.",
            )

        # --- Depth-based parameter overrides ---
        if depth == ResearchDepth.QUICK:
            limit_per_source = min(limit_per_source, 2)
            include_github = False   # Quick mode: HN only, no GitHub
        # STANDARD: use caller-supplied values unchanged
        # DEEP: use caller-supplied values; sub-questions are handled below

        # Deep mode: decompose subject into research sub-questions
        research_questions: list[str] = []
        if depth == ResearchDepth.DEEP and cleaned_subject and not _is_url_like(cleaned_subject):
            research_questions = [
                f"{cleaned_subject} features and use cases",
                f"{cleaned_subject} pricing and business model",
                f"{cleaned_subject} competitors and alternatives",
            ]

        sources: list[SourceRecord] = []
        evidence: list[EvidenceItem] = []
        warnings: list[str] = []
        http_statuses: dict[str, int | str] = {}
        retrieval_failures: list[RetrievalFailure] = []
        discovery_methods: list[str] = []
        rejected_count = 0

        target_domains = {normalize_domain(u) for u in (urls or []) if normalize_domain(u)}
        if _is_url_like(cleaned_subject):
            dom = normalize_domain(cleaned_subject)
            if dom:
                target_domains.add(dom)

        if urls:
            discovery_methods.append("direct_url")
            url_res = await self._registry.fetch_urls(urls)
            http_statuses.update(url_res.http_statuses)
            for fail in url_res.failures:
                status_raw = fail.get("status_code")
                retrieval_failures.append(
                    RetrievalFailure(
                        url=str(fail.get("url", "")),
                        status_code=int(status_raw) if isinstance(status_raw, int) else None,
                        error_code=str(fail.get("error_code", "")),
                        reason=str(fail.get("reason", "")),
                    )
                )
            for src in url_res.sources:
                src.is_first_party = is_first_party_source(src, target_domains)
                if src.metadata.get("discovered_via") == "sitemap" and "sitemap" not in discovery_methods:
                    discovery_methods.append("sitemap")
                elif src.source_type == SourceType.RSS_FEED and "rss" not in discovery_methods:
                    discovery_methods.append("rss")
            sources.extend(url_res.sources)
            evidence.extend(url_res.evidence)
            warnings.extend(url_res.warnings)

        # Query public search connectors with clean subject, or domain keyword if subject is a URL.
        search_subject = (
            extract_domain_keyword(cleaned_subject)
            if _is_url_like(cleaned_subject)
            else cleaned_subject
        )

        # --- Deep mode: run one search pass per sub-question, then merge ---
        if depth == ResearchDepth.DEEP and research_questions and search_subject:
            discovery_methods.append("deep_sub_question_search")
            for question in research_questions:
                try:
                    q_res = await self._registry.search_public_sources(
                        question,
                        limit_per_source=limit_per_source,
                        include_github=include_github,
                        include_hacker_news=include_hacker_news,
                    )
                    keywords = extract_keywords(question)
                    for src in q_res.sources:
                        rel = score_source_relevance(src, keywords)
                        src.relevance_score = rel
                        src.is_first_party = is_first_party_source(src, target_domains)
                        if src.is_first_party or rel >= 0.4:
                            sources.append(src)
                        else:
                            rejected_count += 1
                    evidence.extend(q_res.evidence)
                    warnings.extend(q_res.warnings)
                except ToolError as exc:
                    warnings.append(f"Deep sub-question search failed for '{question}': {exc.message}")
            if include_github:
                discovery_methods.append("github_search")
            if include_hacker_news:
                discovery_methods.append("hacker_news_search")
        elif search_subject:
            # --- Standard and Quick mode: single search pass ---
            pub_res = await self._registry.search_public_sources(
                search_subject,
                limit_per_source=limit_per_source,
                include_github=include_github,
                include_hacker_news=include_hacker_news,
            )
            if include_github:
                discovery_methods.append("github_search")
            if include_hacker_news:
                discovery_methods.append("hacker_news_search")

            keywords = extract_keywords(search_subject)
            filtered_sources: list[SourceRecord] = []
            for src in pub_res.sources:
                rel = score_source_relevance(src, keywords)
                src.relevance_score = rel
                src.is_first_party = is_first_party_source(src, target_domains)
                if src.is_first_party or rel >= 0.4:
                    filtered_sources.append(src)
                else:
                    rejected_count += 1

            kept_urls = {s.final_url for s in filtered_sources}
            sources.extend(filtered_sources)
            for ev in pub_res.evidence:
                if ev.source_url in kept_urls:
                    ev.is_first_party = False
                    evidence.append(ev)
            warnings.extend(pub_res.warnings)

        before_dedup = len(sources)
        sources = deduplicate_sources(sources)
        rejected_count += max(0, before_dedup - len(sources))
        evidence = deduplicate_evidence(evidence)
        contradictions = detect_contradictions(evidence, sources)
        if contradictions:
            warnings.extend(contradictions)

        first_party_sources = [s for s in sources if s.is_first_party]
        third_party_sources = [s for s in sources if not s.is_first_party]
        historical_sources = [s for s in sources if s.is_historical]

        first_party_evidence = [ev for ev in evidence if ev.is_first_party]
        third_party_evidence = [ev for ev in evidence if not ev.is_first_party]

        if not sources:
            warnings.append(
                "No public sources were retrieved. Findings below reflect missing evidence "
                "rather than verified market facts."
            )
        elif not first_party_sources:
            warnings.append(
                "Zero first-party sources were retrieved; findings are based on third-party "
                "sources only and must not be treated as verified first-party research."
            )

        if historical_sources:
            warnings.append(
                f"{len(historical_sources)} retrieved source(s) are historical (>2 years old) "
                "and may not reflect current product or market state."
            )

        if rejected_count > 0:
            warnings.append(
                f"Filtered out {rejected_count} low-relevance or duplicate source(s) during quality control."
            )

        # Prefer first-party verified facts first, then third-party supported facts
        ordered_evidence = sorted(evidence, key=lambda ev: not ev.is_first_party)
        verified_facts = [
            (f"[Historical] {ev.claim}" if ev.is_historical else ev.claim)
            for ev in ordered_evidence
            if ev.verification_status
            in {VerificationStatus.VERIFIED, VerificationStatus.SUPPORTED}
        ][:12]

        features = _extract_features_from_sources(sources)
        pricing = _extract_pricing_mentions(sources)
        monetization = _extract_verified_monetization(sources, pricing)

        existing_solutions: list[str] = []
        demand_signals: list[str] = []
        customer_feedback: list[str] = []
        for src in sources:
            hist_tag = " [Historical]" if src.is_historical else ""
            if src.source_type == SourceType.GITHUB_REPO:
                stars = src.metadata.get("stars", 0)
                full_name = src.metadata.get("full_name", src.title)
                existing_solutions.append(f"{full_name} ({stars} GitHub stars){hist_tag}")
            elif src.source_type == SourceType.HACKER_NEWS:
                pts = src.metadata.get("points", 0)
                comments = src.metadata.get("num_comments", 0)
                demand_signals.append(f"HN: '{src.title}' ({pts} pts, {comments} comments){hist_tag}")
                if int(comments or 0) > 0:
                    customer_feedback.append(
                        f"Active discussion ({comments} comments) on '{src.title}'{hist_tag}"
                    )

        ctx = _DOMAIN_HINTS.get(domain, {})
        tech_reqs = [ctx["tech_hint"]] if "tech_hint" in ctx else []
        complexity = ctx.get(
            "complexity",
            "Medium (estimate pending concrete architecture and scope)",
        )

        reasonable_inferences: list[str] = []
        if first_party_sources:
            reasonable_inferences.append(
                f"Inference: First-party presence verified across {len(first_party_sources)} official source(s)."
            )
        elif third_party_sources:
            reasonable_inferences.append(
                f"Inference: Subject has third-party visibility ({len(third_party_sources)} source(s)), "
                "but direct first-party claims remain unverified."
            )
        if existing_solutions:
            reasonable_inferences.append(
                f"Inference: Active open-source/ecosystem activity exists ({len(existing_solutions)} repo(s) found)."
            )

        assumptions: list[str] = [
            f"Assumption: Complexity estimated as '{complexity}' for domain '{domain.value}'.",
        ]
        if monetization == ["Not verified from available sources."]:
            assumptions.append(
                "Assumption: Monetization model is unknown (not verified from available sources)."
            )
        if not customer_feedback:
            assumptions.append(
                "Assumption: Direct customer complaints/reviews were not found in retrieved "
                "public sources; user interviews or app-store review sampling recommended."
            )

        overview = (
            f"Retrieved {len(sources)} relevant public source(s) "
            f"({len(first_party_sources)} first-party, {len(third_party_sources)} third-party) "
            f"for '{cleaned_subject or urls}' in domain '{domain.value}'."
            if sources
            else f"No public sources retrieved for '{cleaned_subject or urls}'."
        )

        assessment: ConfidenceAssessment = assess_confidence(
            sources,
            first_party_count=len(first_party_sources),
            urls_requested=bool(urls),
            domain=domain.value,
            contradiction_count=len(contradictions),
        )
        confidence = assessment.level

        diagnostics = ResearchDiagnostics(
            http_statuses=http_statuses,
            retrieval_failures=retrieval_failures,
            successful_sources=len(sources),
            rejected_sources=rejected_count,
            first_party_sources=len(first_party_sources),
            third_party_sources=len(third_party_sources),
            historical_sources=len(historical_sources),
            discovery_methods_used=list(dict.fromkeys(discovery_methods)),
        )

        return ResearchBrief(
            subject=cleaned_subject or (urls[0] if urls else ""),
            domain=domain,
            depth=depth,
            research_questions=research_questions,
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
                "Derived from retrieved first-party and third-party public sources."
                if first_party_sources
                else (
                    "Derived from third-party commentary only (no first-party content retrieved)."
                    if sources
                    else "Unverified (no public sources retrieved)."
                )
            ),
            pricing=pricing,
            monetization=monetization,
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
            reasonable_inferences=reasonable_inferences,
            assumptions_and_estimates=assumptions,
            sources=sources,
            evidence=evidence,
            first_party_evidence=first_party_evidence,
            third_party_evidence=third_party_evidence,
            warnings=list(dict.fromkeys(warnings)),
            confidence_indicator=confidence,
            confidence_assessment=assessment,
            contradictions=contradictions,
            diagnostics=diagnostics,
        )

    async def comparative_research(
        self,
        subjects: list[str],
        *,
        domain: ResearchDomain = ResearchDomain.GENERAL,
        urls_per_subject: dict[str, list[str]] | None = None,
        limit_per_source: int = 5,
        criteria: list[str] | None = None,
    ) -> ComparativeResearchResult:
        """Compare multiple subjects side-by-side using uniform research criteria."""
        if len(subjects) < 2:  # noqa: PLR2004
            raise ToolError(
                ErrorCode.INVALID_INPUT,
                "comparative_research requires at least 2 subjects.",
            )
        if len(subjects) > 8:  # noqa: PLR2004
            raise ToolError(
                ErrorCode.INVALID_INPUT,
                "comparative_research supports at most 8 subjects per run.",
            )

        criteria_list = criteria or ["features", "pricing", "monetization", "strengths", "weaknesses"]
        entries: list[ComparativeSubjectEntry] = []
        result_warnings: list[str] = []
        missing_information_summary: list[str] = []

        for subj in subjects:
            subj_urls = (urls_per_subject or {}).get(subj)
            brief = await self.research(
                subj,
                domain=domain,
                urls=subj_urls,
                limit_per_source=limit_per_source,
                depth=ResearchDepth.STANDARD,
            )
            # Determine which information is missing for this subject
            missing: list[str] = []
            if not brief.pricing:
                missing.append("pricing")
            if brief.monetization == ["Not verified from available sources."]:
                missing.append("monetization")
            if not brief.features:
                missing.append("features")

            if brief.confidence_indicator in {"insufficient", "low"}:
                missing_information_summary.append(
                    f"'{subj}': confidence is '{brief.confidence_indicator}'; "
                    "data quality may be insufficient for reliable comparison."
                )

            entries.append(
                ComparativeSubjectEntry(
                    subject=subj,
                    domain=brief.domain,
                    confidence_indicator=brief.confidence_indicator,
                    sources_count=len(brief.sources),
                    first_party_sources=brief.diagnostics.first_party_sources,
                    third_party_sources=brief.diagnostics.third_party_sources,
                    features=brief.features[:10],
                    pricing=brief.pricing[:5],
                    monetization=brief.monetization[:5],
                    strengths=brief.strengths[:5],
                    weaknesses=brief.weaknesses[:5],
                    missing_information=missing,
                    source_urls=[s.final_url for s in brief.sources[:8]],
                )
            )
            result_warnings.extend(brief.warnings)

        # Identify meaningful differences across entries
        meaningful_differences: list[str] = []

        # Pricing differences
        pricing_sets = [(e.subject, set(e.pricing)) for e in entries]
        subjects_with_pricing = [s for s, p in pricing_sets if p]
        subjects_without_pricing = [s for s, p in pricing_sets if not p]
        if subjects_with_pricing and subjects_without_pricing:
            meaningful_differences.append(
                f"Pricing evidence found for {subjects_with_pricing}; "
                f"not found for {subjects_without_pricing}."
            )

        # Feature coverage differences (subjects with 2+ unique features vs others)
        for entry in entries:
            other_features = {
                f for e in entries if e.subject != entry.subject for f in e.features
            }
            unique_features = [f for f in entry.features if f not in other_features]
            if len(unique_features) >= 2:  # noqa: PLR2004
                meaningful_differences.append(
                    f"'{entry.subject}' has {len(unique_features)} unique feature(s) not present in other subjects."
                )

        # Confidence differences
        confidence_map = {e.subject: e.confidence_indicator for e in entries}
        high_conf = [s for s, c in confidence_map.items() if c == "high"]
        low_conf = [s for s, c in confidence_map.items() if c in {"low", "insufficient"}]
        if high_conf and low_conf:
            meaningful_differences.append(
                f"Confidence disparity: {high_conf} have high confidence vs {low_conf} with low/insufficient evidence."
            )

        return ComparativeResearchResult(
            subjects=subjects,
            domain=domain,
            criteria=criteria_list,
            entries=entries,
            meaningful_differences=list(dict.fromkeys(meaningful_differences)),
            missing_information_summary=list(dict.fromkeys(missing_information_summary)),
            warnings=list(dict.fromkeys(result_warnings)),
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

        comparison_matrix = [
            CompetitorComparisonRow(
                name=comp.name,
                url=comp.url,
                competitor_type=comp.competitor_type,
                relevance_score=comp.relevance_score,
                traction_summary=", ".join(comp.traction_signals) if comp.traction_signals else "No traction metrics",
                strengths=comp.strengths,
                weaknesses=comp.weaknesses,
            )
            for comp in (direct_competitors + market_discussions)[:10]
        ]

        feature_gaps: list[str] = []
        if not brief.pricing:
            feature_gaps.append("Public pricing transparency: no verified pricing tiers observed across competitors.")
        if any("Requires deeper pricing/UX inspection" in w for c in direct_competitors for w in c.weaknesses):
            feature_gaps.append(
                "UX & onboarding depth: third-party listings lack verified first-party UX walkthroughs."
            )
        if not brief.features:
            feature_gaps.append(
                "Feature differentiation: structured product feature headings were not exposed publicly."
            )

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
            comparison_matrix=comparison_matrix,
            feature_gaps=feature_gaps,
            positioning_gaps=gaps,
            verified_facts=brief.verified_facts,
            assumptions_and_estimates=brief.assumptions_and_estimates,
            source_quality_note=quality_note,
            evidence=brief.evidence,
            sources=brief.sources,
            warnings=brief.warnings,
        )

    async def analyze_business_model(
        self,
        subject: str,
        *,
        urls: list[str] | None = None,
        limit_per_source: int = 5,
    ) -> BusinessModelAnalysis:
        """Analyze business model signals, separating confirmed, possible, and unknown aspects."""
        brief = await self.research(
            subject,
            domain=ResearchDomain.BUSINESS_MODEL,
            urls=urls,
            limit_per_source=limit_per_source,
        )
        confirmed: list[str] = []
        possible: list[str] = []
        unknown: list[str] = []

        if brief.monetization and brief.monetization != ["Not verified from available sources."]:
            confirmed.extend(brief.monetization)
        else:
            unknown.append("Primary monetization model is not verified from first-party or pricing sources.")

        # Check third-party sources for unverified monetization mentions
        for src in brief.sources:
            if src.is_first_party or src.retrieval_status != "retrieved":
                continue
            blob = f"{src.excerpt} {src.metadata.get('body_preview', '')}"
            for label, pattern in _MONETIZATION_PATTERNS:
                if pattern.search(blob):
                    candidate = f"Possible (third-party mention only): {label} on {src.domain or src.title}"
                    if candidate not in possible and not any(label in c for c in confirmed):
                        possible.append(candidate)

        if not brief.pricing:
            unknown.append("Exact pricing tiers and unit pricing were not found in retrieved public sources.")
        unknown.append("Private unit economics (CAC, LTV, churn, gross margin) are not publicly verifiable.")

        return BusinessModelAnalysis(
            subject=brief.subject,
            confirmed_models=confirmed,
            possible_models=possible,
            unknown_aspects=unknown,
            pricing_evidence=brief.pricing,
            confidence_indicator=brief.confidence_indicator,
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
        methods = (
            ", ".join(brief.diagnostics.discovery_methods_used)
            if brief.diagnostics.discovery_methods_used
            else "public source discovery"
        )
        methodology = (
            f"Derived from {brief.diagnostics.successful_sources} retrieved public source(s) "
            f"({brief.diagnostics.first_party_sources} first-party, "
            f"{brief.diagnostics.third_party_sources} third-party) via {methods}. "
            "Demand signals reflect public discussion engagement; monetization reflects verified "
            "pricing or first-party evidence only."
        )
        limitations: list[str] = [
            "Public web, GitHub, and Hacker News signals may not represent offline or enterprise-only buyers.",
            "Private revenue, market share, and TAM/SAM figures are not fabricated when absent from public sources.",
        ]
        if brief.diagnostics.first_party_sources == 0:
            limitations.append(
                "No first-party sources were retrieved; player positioning relies on third-party sources."
            )
        if brief.diagnostics.historical_sources > 0:
            limitations.append(
                f"{brief.diagnostics.historical_sources} source(s) are historical (>2 years old)."
            )

        return MarketAnalysisResult(
            market_or_industry=market_or_industry,
            summary=brief.overview,
            demand_signals=brief.demand_signals,
            existing_players=brief.existing_solutions,
            monetization_models=brief.monetization,
            market_gaps=brief.improvement_opportunities,
            entry_barriers=brief.risks,
            estimate_methodology=methodology,
            limitations=limitations,
            confidence_indicator=brief.confidence_indicator,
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
