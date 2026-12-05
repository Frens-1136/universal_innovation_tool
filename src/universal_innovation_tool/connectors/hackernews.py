"""Public Hacker News Algolia search connector for community signals & problem discovery."""

from __future__ import annotations

import json
from urllib.parse import quote_plus

from universal_innovation_tool.connectors.base import (
    ConnectorResult,
    ResearchConnector,
    make_source_id,
)
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.evidence import (
    SourceRecord,
    SourceType,
    VerificationStatus,
    is_historical_date,
    make_evidence_from_source,
)
from universal_innovation_tool.http_client import SafeHttpClient


class HackerNewsConnector(ResearchConnector):
    """Searches public Hacker News stories and discussions via Algolia HN Search API."""

    name = "hacker_news"

    def __init__(self, http_client: SafeHttpClient) -> None:
        self._http = http_client

    async def fetch(self, query_or_target: str, *, limit: int = 5) -> ConnectorResult:
        query = query_or_target.strip()
        if not query:
            raise ToolError(ErrorCode.INVALID_INPUT, "Hacker News query must not be empty.")

        hits_per_page = max(1, min(limit, 15))
        url = (
            "https://hn.algolia.com/api/v1/search"
            f"?query={quote_plus(query)}&tags=story&hitsPerPage={hits_per_page}"
        )
        resp = await self._http.fetch_text(url, skip_robots=True)
        if resp.status_code >= 400:
            raise ToolError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                f"Hacker News API returned HTTP {resp.status_code}.",
                details={"status_code": resp.status_code},
            )

        try:
            payload = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise ToolError(
                ErrorCode.PARSING_FAILURE,
                "Failed to parse Hacker News API JSON response.",
            ) from exc

        hits = payload.get("hits", [])
        sources: list[SourceRecord] = []
        evidence = []

        for hit in hits[:hits_per_page]:
            object_id = str(hit.get("objectID", ""))
            hn_url = f"https://news.ycombinator.com/item?id={object_id}"
            story_url = str(hit.get("url") or hn_url)
            title = str(hit.get("title") or "Hacker News discussion")
            points = int(hit.get("points") or 0)
            num_comments = int(hit.get("num_comments") or 0)
            created_at = hit.get("created_at")

            pub_str = str(created_at) if created_at else None
            excerpt = f"{title} — {points} points, {num_comments} comments on Hacker News."
            source = SourceRecord(
                source_id=make_source_id(hn_url),
                url=hn_url,
                final_url=hn_url,
                title=title,
                source_type=SourceType.HACKER_NEWS,
                status_code=resp.status_code,
                content_type="application/json",
                published_at=pub_str,
                excerpt=excerpt,
                text_length=len(title),
                domain="news.ycombinator.com",
                retrieval_status="retrieved",
                is_first_party=False,
                is_historical=is_historical_date(pub_str),
                metadata={
                    "story_url": story_url,
                    "points": points,
                    "num_comments": num_comments,
                },
            )
            sources.append(source)
            evidence.append(
                make_evidence_from_source(
                    claim=(
                        f"Hacker News discussion '{title}' received {points} points "
                        f"and {num_comments} comments."
                    ),
                    source=source,
                    excerpt=excerpt,
                    confidence=0.85,
                    status=VerificationStatus.VERIFIED,
                )
            )

        return ConnectorResult(
            connector_name=self.name,
            query_or_target=query,
            sources=sources,
            evidence=evidence,
        )
