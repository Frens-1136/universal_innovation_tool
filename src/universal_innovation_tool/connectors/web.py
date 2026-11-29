"""Public website & user-provided URL connector with safe HTML extraction."""

from __future__ import annotations

import re
from typing import TypedDict
from urllib.parse import urlparse

from bs4 import BeautifulSoup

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

_WHITESPACE_RE = re.compile(r"\s+")


class HtmlSummary(TypedDict):
    """Structured summary extracted from untrusted HTML."""

    title: str
    description: str
    published_at: str | None
    headings: list[str]
    text: str
    text_length: int
    links_count: int


def parse_html_summary(html: str, url: str) -> HtmlSummary:
    """Safely parse untrusted HTML into title, description, headings, and bounded text."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "iframe", "svg"]):
        tag.decompose()

    title = ""
    if soup.title and soup.title.string:
        title = _WHITESPACE_RE.sub(" ", soup.title.string).strip()

    description = ""
    meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if meta_desc is None:
        meta_desc = soup.find("meta", attrs={"property": re.compile(r"^og:description$", re.I)})
    if meta_desc and meta_desc.get("content"):
        description = _WHITESPACE_RE.sub(" ", str(meta_desc["content"])).strip()

    published_at: str | None = None
    for attr_name in ("article:published_time", "datePublished", "pubdate", "date"):
        meta_date = soup.find("meta", attrs={"property": attr_name}) or soup.find(
            "meta", attrs={"name": attr_name}
        )
        if meta_date and meta_date.get("content"):
            published_at = str(meta_date["content"]).strip()
            break

    headings: list[str] = []
    for h in soup.find_all(["h1", "h2", "h3"], limit=20):
        text = _WHITESPACE_RE.sub(" ", h.get_text(" ", strip=True)).strip()
        if text and text not in headings:
            headings.append(text[:160])

    body_text = _WHITESPACE_RE.sub(" ", soup.get_text(" ", strip=True)).strip()
    links_count = len(soup.find_all("a", href=True))

    return {
        "title": title or urlparse(url).netloc,
        "description": description,
        "published_at": published_at,
        "headings": headings,
        "text": body_text[:8000],
        "text_length": len(body_text),
        "links_count": links_count,
    }


class WebConnector(ResearchConnector):
    """Fetches and safely parses public web pages and documentation URLs."""

    name = "web"

    def __init__(self, http_client: SafeHttpClient) -> None:
        self._http = http_client

    async def fetch(
        self,
        query_or_target: str,
        *,
        limit: int = 1,
        source_type: SourceType = SourceType.USER_URL,
    ) -> ConnectorResult:
        resp = await self._http.fetch_text(query_or_target)
        if resp.status_code >= 400:
            raise ToolError(
                ErrorCode.CONNECTION_FAILURE,
                f"HTTP {resp.status_code} returned for '{resp.final_url}'.",
                details={"url": resp.final_url, "status_code": resp.status_code},
            )

        content_type = resp.content_type.lower()
        domain = (urlparse(resp.final_url).hostname or "").lower()

        if "html" in content_type or "<html" in resp.text[:500].lower():
            parsed = parse_html_summary(resp.text, resp.final_url)
            title = parsed["title"]
            description = parsed["description"]
            excerpt = description or parsed["text"][:400]
            published_at = parsed["published_at"]
            headings = parsed["headings"]
            text_length = parsed["text_length"]
            links_count = parsed["links_count"]
            metadata: dict[str, str | int | float | bool] = {
                "headings": " | ".join(headings),
                "links_count": links_count,
                "body_preview": parsed["text"][:1500],
            }
        else:
            title = domain or resp.final_url
            excerpt = _WHITESPACE_RE.sub(" ", resp.text).strip()[:400]
            published_at = None
            text_length = len(resp.text)
            metadata = {"body_preview": resp.text[:1500]}

        source = SourceRecord(
            source_id=make_source_id(resp.final_url),
            url=resp.url,
            final_url=resp.final_url,
            title=title,
            source_type=source_type,
            status_code=resp.status_code,
            content_type=resp.content_type,
            published_at=str(published_at) if published_at else None,
            excerpt=excerpt,
            text_length=text_length,
            domain=domain,
            metadata=metadata,
        )

        evidence = [
            make_evidence_from_source(
                claim=f"Retrieved public page '{title}' ({domain}).",
                source=source,
                excerpt=excerpt,
                confidence=0.9,
                status=VerificationStatus.VERIFIED,
            )
        ]
        return ConnectorResult(
            connector_name=self.name,
            query_or_target=query_or_target,
            sources=[source],
            evidence=evidence,
        )
