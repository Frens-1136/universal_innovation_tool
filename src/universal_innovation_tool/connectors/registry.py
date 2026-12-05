"""Query normalization, relevance scoring, and connector registry."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.github import GitHubConnector
from universal_innovation_tool.connectors.hackernews import HackerNewsConnector
from universal_innovation_tool.connectors.rss import RssConnector
from universal_innovation_tool.connectors.web import WebConnector
from universal_innovation_tool.errors import ToolError
from universal_innovation_tool.evidence import EvidenceItem, SourceQualityTier, SourceRecord, SourceType
from universal_innovation_tool.http_client import SafeHttpClient

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "for", "from",
    "how", "in", "into", "is", "it", "latest", "market", "of", "on", "or",
    "opportunity", "that", "the", "this", "to", "trends", "with", "what",
}


def extract_keywords(topic: str, *, max_keywords: int = 6) -> list[str]:
    """Extract meaningful lowercase keywords from a natural-language topic."""
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*", topic.lower())
    seen: list[str] = []
    for tok in tokens:
        if tok in _STOPWORDS or len(tok) <= 1:
            continue
        if tok not in seen:
            seen.append(tok)
        if len(seen) >= max_keywords:
            break
    return seen


def build_search_queries(topic: str) -> list[str]:
    """Build primary and fallback broader queries without appending noisy suffixes."""
    cleaned = " ".join(topic.strip().split())
    if not cleaned:
        return []
    keywords = extract_keywords(cleaned, max_keywords=6)
    queries: list[str] = []
    if len(cleaned.split()) <= 4:
        queries.append(cleaned)
    elif keywords:
        queries.append(" ".join(keywords[:4]))
    else:
        queries.append(cleaned)

    if len(keywords) >= 3:
        broad = " ".join(keywords[:3])
        if broad not in queries:
            queries.append(broad)
    if len(keywords) >= 2:
        narrow_pair = " ".join(keywords[:2])
        if narrow_pair not in queries:
            queries.append(narrow_pair)
    return queries


_TRACKING_PARAMS = frozenset(
    {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "fbclid", "gclid"}
)


def normalize_domain(url_or_domain: str) -> str:
    """Extract lowercase hostname without leading 'www.'."""
    raw = url_or_domain.strip().lower()
    host = (urlparse(raw).hostname or "").lower() if "://" in raw else raw.split("/", 1)[0].split(":", 1)[0].lower()
    return host[4:] if host.startswith("www.") else host


def extract_domain_keyword(url: str) -> str:
    """Extract a clean brand/domain keyword from a URL when no subject is given."""
    dom = normalize_domain(url)
    if not dom:
        return ""
    parts = [p for p in dom.split(".") if p and p not in {"com", "org", "net", "io", "ai", "co", "dev", "app"}]
    return parts[0] if parts else dom


def is_first_party_source(source: SourceRecord, target_domains: set[str]) -> bool:
    """Return True if source is a user-provided first-party URL or matches a target domain."""
    if source.is_first_party or source.source_type == SourceType.USER_URL:
        return True
    if not target_domains:
        return False
    src_dom = normalize_domain(source.final_url or source.domain or source.url)
    if not src_dom:
        return False
    if source.source_type in {SourceType.GITHUB_REPO, SourceType.HACKER_NEWS}:
        return False
    return any(src_dom == td or src_dom.endswith(f".{td}") for td in target_domains)


def normalize_url_for_dedup(url: str) -> str:
    """Normalize a URL for deduplication (strip fragment, tracking params, trailing slash)."""
    raw = url.strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw.rstrip("/").lower()
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = f":{parsed.port}" if parsed.port else ""
    path = parsed.path.rstrip("/") or "/"
    filtered_qs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(filtered_qs))
    return urlunparse((parsed.scheme.lower(), f"{host}{port}", path, "", query, ""))


def _tokenize(text: str) -> set[str]:
    """Tokenize text into lowercase word/subword tokens for boundary-safe matching."""
    raw_tokens = re.findall(r"[a-z0-9][a-z0-9._+-]*", text.lower())
    tokens: set[str] = set()
    for tok in raw_tokens:
        tokens.add(tok)
        for part in re.split(r"[._/+-]+", tok):
            if len(part) >= 2:
                tokens.add(part)
    return tokens


def _stem(word: str) -> str:
    for suffix in ("ing", "ies", "ied", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            root = word[: -len(suffix)]
            return root[:-1] if suffix == "ing" and len(root) >= 5 and root.endswith("e") else root
    return word


def _keyword_in_tokens(kw: str, tokens: set[str]) -> bool:
    if kw in tokens:
        return True
    if len(kw) >= 4:
        kw_stem = _stem(kw)
        for tok in tokens:
            if tok == kw_stem or _stem(tok) == kw_stem:
                return True
            if len(kw_stem) >= 5 and len(tok) >= 5 and tok.startswith(kw_stem[:5]):
                return True
    return False


def score_source_relevance(source: SourceRecord, keywords: list[str]) -> float:
    """Compute boundary-aware keyword relevance score in [0.0, 1.0]."""
    if source.source_type == SourceType.USER_URL or source.is_first_party:
        return 1.0
    if not keywords:
        return 0.5

    title_blob = f"{source.title} {source.metadata.get('full_name', '')}".lower()
    body_blob = f"{source.excerpt} {source.domain}".lower()
    title_tokens = _tokenize(title_blob)
    body_tokens = _tokenize(body_blob)
    all_tokens = title_tokens | body_tokens

    hits = sum(1 for kw in keywords if _keyword_in_tokens(kw, all_tokens))
    if hits == 0:
        return 0.0

    title_hits = sum(1 for kw in keywords if _keyword_in_tokens(kw, title_tokens))
    phrase = " ".join(keywords)
    has_exact_phrase = len(keywords) >= 2 and (phrase in title_blob or phrase in body_blob)

    # Single-keyword coincidence on a multi-word query (e.g. 'product' for 'product hunt')
    if len(keywords) >= 2 and hits == 1 and not has_exact_phrase:
        return round(0.3 if title_hits == 1 else 0.2, 3)

    base = hits / len(keywords)
    title_bonus = 0.15 * (title_hits / len(keywords))
    phrase_bonus = 0.2 if has_exact_phrase else 0.0
    return round(min(1.0, base + title_bonus + phrase_bonus), 3)


def deduplicate_sources(sources: list[SourceRecord]) -> list[SourceRecord]:
    """Deduplicate sources by normalized URL and source_id, preserving order."""
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()
    unique: list[SourceRecord] = []
    for src in sources:
        norm_url = normalize_url_for_dedup(src.final_url or src.url)
        if norm_url in seen_urls or src.source_id in seen_ids:
            continue
        seen_urls.add(norm_url)
        seen_ids.add(src.source_id)
        unique.append(src)
    return unique


def deduplicate_evidence(evidence: list[EvidenceItem]) -> list[EvidenceItem]:
    """Deduplicate evidence items by (claim, source_url)."""
    seen: set[tuple[str, str | None]] = set()
    unique: list[EvidenceItem] = []
    for ev in evidence:
        key = (ev.claim, ev.source_url)
        if key in seen:
            continue
        seen.add(key)
        unique.append(ev)
    return unique


def classify_quality_tier(source: SourceRecord) -> SourceQualityTier:
    """Assign a five-tier source quality classification based on provenance and retrieval status."""
    if source.is_first_party and source.retrieval_status == "retrieved":
        return SourceQualityTier.OFFICIAL_FIRST_PARTY
    if source.source_type == SourceType.GITHUB_REPO and int(source.metadata.get("stars", 0)) >= 100:
        return SourceQualityTier.AUTHORITATIVE_INDEPENDENT
    if source.source_type == SourceType.RSS_FEED:
        return SourceQualityTier.REPUTABLE_PUBLICATION
    if source.source_type == SourceType.HACKER_NEWS:
        return SourceQualityTier.COMMUNITY_DISCUSSION
    if source.retrieval_status == "metadata_only":
        return SourceQualityTier.UNVERIFIED_OR_LOW_QUALITY
    return SourceQualityTier.UNVERIFIED_OR_LOW_QUALITY


class ConnectorRegistry:
    """Holds initialized connectors and runs multi-source research safely."""

    def __init__(self, config: AppConfig, http_client: SafeHttpClient | None = None) -> None:
        self.config = config
        self.http_client = http_client or SafeHttpClient(config)
        self.web = WebConnector(self.http_client)
        self.github = GitHubConnector(self.http_client)
        self.hacker_news = HackerNewsConnector(self.http_client)
        self.rss = RssConnector(self.http_client)

    async def fetch_urls(
        self,
        urls: list[str],
        *,
        source_type: SourceType = SourceType.USER_URL,
    ) -> ConnectorResult:
        """Fetch a bounded list of user-provided URLs, collecting partial results and diagnostics."""
        combined = ConnectorResult(connector_name="urls", query_or_target=", ".join(urls))
        for url in urls[: self.config.max_research_sources]:
            try:
                res = await self.web.fetch(url, source_type=source_type)
                for src in res.sources:
                    if src.status_code is not None:
                        combined.http_statuses[url] = src.status_code
                combined.sources.extend(res.sources)
                combined.evidence.extend(res.evidence)
            except ToolError as exc:
                status_val = exc.details.get("status_code")
                status_int = int(status_val) if isinstance(status_val, int) else None
                combined.http_statuses[url] = status_int if status_int is not None else exc.code.value
                combined.failures.append(
                    {
                        "url": url,
                        "status_code": status_int,
                        "error_code": exc.code.value,
                        "reason": exc.message,
                    }
                )
                combined.warnings.append(f"URL '{url}' retrieval failed: {exc.message}")

                # Attempt permitted public discovery (robots.txt sitemaps / public RSS)
                # when direct page access is blocked or rate-limited.
                if exc.code.value in {"permission_denied", "rate_limit_exceeded", "connection_failure"}:
                    disc = await self.web.discover_public_metadata(url, limit=3)
                    combined.warnings.extend(disc.warnings)
                    if disc.sources:
                        combined.sources.extend(disc.sources)
                        combined.evidence.extend(disc.evidence)
                        combined.warnings.append(
                            f"Direct page '{url}' was not retrieved; collected {len(disc.sources)} "
                            "permitted public sitemap/RSS metadata entry(ies) only."
                        )

        combined.sources = deduplicate_sources(combined.sources)
        combined.evidence = deduplicate_evidence(combined.evidence)
        for src in combined.sources:
            src.quality_tier = classify_quality_tier(src)
        return combined

    async def _query_with_fallback(
        self,
        connector: GitHubConnector | HackerNewsConnector,
        queries: list[str],
        limit: int,
    ) -> ConnectorResult:
        """Try primary query, falling back to broader keyword queries if 0 results returned."""
        last_res = ConnectorResult(connector_name=connector.name, query_or_target=queries[0])
        for q in queries:
            res = await connector.fetch(q, limit=limit)
            last_res = res
            if res.sources:
                return res
        return last_res

    async def search_public_sources(
        self,
        query: str,
        *,
        limit_per_source: int = 5,
        include_github: bool = True,
        include_hacker_news: bool = True,
    ) -> ConnectorResult:
        """Query enabled public connectors with keyword fallback and deduplication."""
        combined = ConnectorResult(connector_name="multi_source", query_or_target=query)
        queries = build_search_queries(query)
        if not queries:
            return combined

        if include_github:
            try:
                gh = await self._query_with_fallback(self.github, queries, limit_per_source)
                combined.sources.extend(gh.sources)
                combined.evidence.extend(gh.evidence)
            except ToolError as exc:
                combined.warnings.append(f"GitHub connector unavailable: {exc.message}")

        if include_hacker_news:
            try:
                hn = await self._query_with_fallback(self.hacker_news, queries, limit_per_source)
                combined.sources.extend(hn.sources)
                combined.evidence.extend(hn.evidence)
            except ToolError as exc:
                combined.warnings.append(f"Hacker News connector unavailable: {exc.message}")

        if self.config.optional_search_provider and not self.config.optional_search_api_key:
            combined.warnings.append(
                f"Optional search provider '{self.config.optional_search_provider}' is configured "
                "without an API key; external search provider skipped."
            )
        elif not self.config.optional_search_provider:
            combined.warnings.append(
                "No optional web search provider configured; discovery used public GitHub, "
                "Hacker News, and any explicitly provided URLs."
            )

        combined.sources = deduplicate_sources(combined.sources)
        combined.evidence = deduplicate_evidence(combined.evidence)
        for src in combined.sources:
            src.quality_tier = classify_quality_tier(src)
        return combined
