"""Public RSS and Atom feed connector."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import urlparse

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
    make_evidence_from_source,
)
from universal_innovation_tool.http_client import SafeHttpClient


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


class RssConnector(ResearchConnector):
    """Parses public RSS 2.0 and Atom feeds into structured SourceRecord entries."""

    name = "rss"

    def __init__(self, http_client: SafeHttpClient) -> None:
        self._http = http_client

    async def fetch(self, query_or_target: str, *, limit: int = 10) -> ConnectorResult:
        resp = await self._http.fetch_text(query_or_target)
        if resp.status_code >= 400:
            raise ToolError(
                ErrorCode.CONNECTION_FAILURE,
                f"Feed URL returned HTTP {resp.status_code}.",
                details={"url": resp.final_url, "status_code": resp.status_code},
            )

        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError as exc:
            raise ToolError(
                ErrorCode.PARSING_FAILURE,
                f"Failed to parse XML feed from '{resp.final_url}'.",
                details={"url": resp.final_url},
            ) from exc

        max_items = max(1, min(limit, 25))
        sources: list[SourceRecord] = []
        evidence = []
        domain = (urlparse(resp.final_url).hostname or "").lower()

        entries = [
            elem
            for elem in root.iter()
            if _local_name(elem.tag) in {"item", "entry"}
        ][:max_items]

        for entry in entries:
            title = ""
            link = resp.final_url
            published = None
            summary = ""

            for child in entry:
                name = _local_name(child.tag)
                text = (child.text or "").strip()
                if name == "title" and text:
                    title = text
                elif name == "link":
                    href = child.attrib.get("href")
                    if href:
                        link = href.strip()
                    elif text:
                        link = text
                elif name in {"pubdate", "published", "updated"} and text:
                    published = text
                elif name in {"description", "summary", "content"} and text and not summary:
                    summary = text[:400]

            title = title or link
            source = SourceRecord(
                source_id=make_source_id(link),
                url=link,
                final_url=link,
                title=title,
                source_type=SourceType.RSS_FEED,
                status_code=resp.status_code,
                content_type=resp.content_type,
                published_at=published,
                excerpt=summary or title,
                text_length=len(summary),
                domain=domain,
            )
            sources.append(source)
            evidence.append(
                make_evidence_from_source(
                    claim=f"Feed item: '{title}'.",
                    source=source,
                    excerpt=summary or title,
                    confidence=0.85,
                    status=VerificationStatus.VERIFIED,
                )
            )

        return ConnectorResult(
            connector_name=self.name,
            query_or_target=query_or_target,
            sources=sources,
            evidence=evidence,
        )
