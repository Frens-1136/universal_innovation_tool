"""Query normalization, relevance scoring, and connector registry."""

from __future__ import annotations

import re

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.connectors.base import ConnectorResult
from universal_innovation_tool.connectors.github import GitHubConnector
from universal_innovation_tool.connectors.hackernews import HackerNewsConnector
from universal_innovation_tool.connectors.rss import RssConnector
from universal_innovation_tool.connectors.web import WebConnector
from universal_innovation_tool.errors import ToolError
from universal_innovation_tool.evidence import EvidenceItem, SourceRecord, SourceType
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


def score_source_relevance(source: SourceRecord, keywords: list[str]) -> float:
    """Compute keyword-overlap relevance score in [0.0, 1.0]."""
    if source.source_type == SourceType.USER_URL:
        return 1.0
    if not keywords:
        return 0.5
    haystack = f"{source.title} {source.excerpt} {source.metadata.get('full_name', '')}".lower()
    hits = sum(1 for kw in keywords if kw in haystack)
    return round(hits / len(keywords), 3)


def deduplicate_sources(sources: list[SourceRecord]) -> list[SourceRecord]:
    """Deduplicate sources by normalized final_url and source_id, preserving order."""
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()
    unique: list[SourceRecord] = []
    for src in sources:
        norm_url = src.final_url.rstrip("/").lower()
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
        """Fetch a bounded list of user-provided URLs, collecting partial results on errors."""
        combined = ConnectorResult(connector_name="urls", query_or_target=", ".join(urls))
        for url in urls[: self.config.max_research_sources]:
            try:
                res = await self.web.fetch(url, source_type=source_type)
                combined.sources.extend(res.sources)
                combined.evidence.extend(res.evidence)
            except ToolError as exc:
                combined.warnings.append(f"URL '{url}' skipped: {exc.message}")
        combined.sources = deduplicate_sources(combined.sources)
        combined.evidence = deduplicate_evidence(combined.evidence)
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
        return combined
