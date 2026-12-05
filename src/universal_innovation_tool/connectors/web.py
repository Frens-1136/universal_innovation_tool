"""Public website & user-provided URL connector with safe HTML extraction."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import TypedDict
from urllib.parse import urljoin, urlparse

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
    is_historical_date,
    make_evidence_from_source,
)
from universal_innovation_tool.http_client import SafeHttpClient

_WHITESPACE_RE = re.compile(r"\s+")
_CHALLENGE_MARKERS = (
    "verify you are human",
    "cf-chl-bypass",
    "cf-turnstile",
    "just a moment...",
    "enable javascript and cookies to continue",
    "attention required! | cloudflare",
    "g-recaptcha",
    "hcaptcha.com/1/api.js",
)


def _is_challenge_page(html_or_text: str, status_code: int) -> bool:
    """Detect common anti-bot or CAPTCHA challenge pages without bypassing them."""
    sample = html_or_text[:4000].lower()
    if status_code in {403, 429, 503} and any(m in sample for m in _CHALLENGE_MARKERS):
        return True
    # Even on 200, a tiny page dominated by a challenge marker is a gate
    return len(html_or_text) < 15000 and any(
        m in sample
        for m in (
            "verify you are human",
            "just a moment...",
            "attention required! | cloudflare",
            "enable javascript and cookies to continue",
        )
    )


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
    if not published_at:
        time_tag = soup.find("time", attrs={"datetime": True})
        if time_tag and time_tag.get("datetime"):
            published_at = str(time_tag["datetime"]).strip()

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
        if _is_challenge_page(resp.text, resp.status_code):
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"Access blocked by anti-bot or CAPTCHA challenge (HTTP {resp.status_code}) at '{resp.final_url}'.",
                details={
                    "url": resp.final_url,
                    "status_code": resp.status_code,
                    "blocked_reason": "captcha_or_challenge",
                },
            )
        if resp.status_code in {401, 403, 451}:
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"HTTP {resp.status_code} access denied for '{resp.final_url}'.",
                details={"url": resp.final_url, "status_code": resp.status_code},
            )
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

        pub_str = str(published_at) if published_at else None
        is_first_party = source_type in {
            SourceType.USER_URL,
            SourceType.WEBSITE,
            SourceType.OFFICIAL_DOCS,
        }
        source = SourceRecord(
            source_id=make_source_id(resp.final_url),
            url=resp.url,
            final_url=resp.final_url,
            title=title,
            source_type=source_type,
            status_code=resp.status_code,
            content_type=resp.content_type,
            published_at=pub_str,
            excerpt=excerpt,
            text_length=text_length,
            domain=domain,
            retrieval_status="retrieved",
            is_first_party=is_first_party,
            relevance_score=1.0,
            is_historical=is_historical_date(pub_str),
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

    async def discover_public_metadata(
        self,
        target_url: str,
        *,
        limit: int = 5,
    ) -> ConnectorResult:
        """Attempt permitted public metadata discovery via robots.txt sitemaps and RSS feeds.

        Used when direct page retrieval is blocked (e.g. HTTP 403). Never bypasses
        authentication, CAPTCHAs, or robots.txt restrictions.
        """
        result = ConnectorResult(connector_name=f"{self.name}_discovery", query_or_target=target_url)
        parsed = urlparse(target_url)
        if not parsed.scheme or not parsed.netloc:
            return result
        origin = f"{parsed.scheme}://{parsed.netloc}"
        domain = (parsed.hostname or "").lower()

        sitemap_candidates: list[str] = []
        try:
            sitemap_candidates.extend(await self._http.get_robots_sitemaps(target_url))
        except ToolError as exc:
            result.warnings.append(f"robots.txt check failed for '{origin}': {exc.message}")

        default_sitemap = urljoin(origin, "/sitemap.xml")
        if default_sitemap not in sitemap_candidates:
            sitemap_candidates.append(default_sitemap)

        for sm_url in sitemap_candidates[:2]:
            if len(result.sources) >= limit:
                break
            try:
                sm_resp = await self._http.fetch_text(sm_url)
            except ToolError:
                continue
            if sm_resp.status_code >= 400 or _is_challenge_page(sm_resp.text, sm_resp.status_code):
                continue
            if "<urlset" not in sm_resp.text[:1000].lower() and "<sitemapindex" not in sm_resp.text[:1000].lower():
                continue
            try:
                root = ET.fromstring(sm_resp.text)
            except ET.ParseError:
                continue

            for elem in root.iter():
                if len(result.sources) >= limit:
                    break
                tag = elem.tag.rsplit("}", 1)[-1].lower()
                if tag not in {"url", "sitemap"}:
                    continue
                loc = ""
                lastmod: str | None = None
                for child in elem:
                    cname = child.tag.rsplit("}", 1)[-1].lower()
                    ctext = (child.text or "").strip()
                    if cname == "loc" and ctext:
                        loc = ctext
                    elif cname == "lastmod" and ctext:
                        lastmod = ctext
                if not loc:
                    continue
                loc_domain = (urlparse(loc).hostname or domain).lower()
                src = SourceRecord(
                    source_id=make_source_id(loc),
                    url=loc,
                    final_url=loc,
                    title=f"Sitemap entry: {loc}",
                    source_type=SourceType.WEBSITE,
                    status_code=sm_resp.status_code,
                    content_type=sm_resp.content_type,
                    published_at=lastmod,
                    excerpt=f"Public URL listed in sitemap ({sm_resp.final_url}); page body not retrieved.",
                    text_length=0,
                    domain=loc_domain,
                    retrieval_status="metadata_only",
                    is_first_party=True,
                    relevance_score=0.9,
                    is_historical=is_historical_date(lastmod),
                    metadata={"discovered_via": "sitemap", "sitemap_url": sm_resp.final_url},
                )
                result.sources.append(src)
                result.evidence.append(
                    make_evidence_from_source(
                        claim=f"Public URL '{loc}' listed in official sitemap ({sm_resp.final_url}).",
                        source=src,
                        confidence=0.7,
                        status=VerificationStatus.SUPPORTED,
                    )
                )

        if len(result.sources) < limit:
            from universal_innovation_tool.connectors.rss import RssConnector

            rss_conn = RssConnector(self._http)
            for feed_path in ("/feed", "/feed.xml", "/rss.xml", "/atom.xml"):
                if len(result.sources) >= limit:
                    break
                feed_url = urljoin(origin, feed_path)
                try:
                    rss_res = await rss_conn.fetch(feed_url, limit=limit - len(result.sources))
                except ToolError:
                    continue
                for src in rss_res.sources:
                    src.is_first_party = True
                    src.is_historical = is_historical_date(src.published_at)
                    result.sources.append(src)
                for ev in rss_res.evidence:
                    ev.is_first_party = True
                    ev.is_historical = is_historical_date(ev.published_at)
                    result.evidence.append(ev)
                if rss_res.sources:
                    break

        return result
