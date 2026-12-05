"""GitHub public repository search & metadata connector (no API key required for public read)."""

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


class GitHubConnector(ResearchConnector):
    """Searches public GitHub repositories via the unauthenticated GitHub REST API."""

    name = "github"

    def __init__(self, http_client: SafeHttpClient) -> None:
        self._http = http_client

    async def fetch(self, query_or_target: str, *, limit: int = 5) -> ConnectorResult:
        query = query_or_target.strip()
        if not query:
            raise ToolError(ErrorCode.INVALID_INPUT, "GitHub search query must not be empty.")

        per_page = max(1, min(limit, 10))
        url = (
            "https://api.github.com/search/repositories"
            f"?q={quote_plus(query)}&sort=stars&order=desc&per_page={per_page}"
        )
        resp = await self._http.fetch_text(
            url,
            headers={"Accept": "application/vnd.github+json"},
            skip_robots=True,
        )
        if resp.status_code >= 400:
            raise ToolError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                f"GitHub API returned HTTP {resp.status_code}.",
                details={"status_code": resp.status_code},
            )

        try:
            payload = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise ToolError(
                ErrorCode.PARSING_FAILURE,
                "Failed to parse GitHub API JSON response.",
            ) from exc

        items = payload.get("items", [])
        sources: list[SourceRecord] = []
        evidence = []

        for repo in items[:per_page]:
            html_url = str(repo.get("html_url", ""))
            full_name = str(repo.get("full_name", ""))
            description = str(repo.get("description") or "")
            stars = int(repo.get("stargazers_count") or 0)
            forks = int(repo.get("forks_count") or 0)
            open_issues = int(repo.get("open_issues_count") or 0)
            language = str(repo.get("language") or "Unknown")
            updated_at = repo.get("updated_at")
            license_info = repo.get("license") or {}
            license_name = (
                str(license_info.get("spdx_id") or license_info.get("name") or "Unspecified")
                if isinstance(license_info, dict)
                else "Unspecified"
            )

            excerpt = (
                f"{description} (Stars: {stars}, Forks: {forks}, "
                f"Language: {language}, License: {license_name})"
            ).strip()

            pub_str = str(updated_at) if updated_at else None
            source = SourceRecord(
                source_id=make_source_id(html_url),
                url=html_url,
                final_url=html_url,
                title=f"GitHub: {full_name}",
                source_type=SourceType.GITHUB_REPO,
                status_code=resp.status_code,
                content_type="application/json",
                published_at=pub_str,
                excerpt=excerpt[:400],
                text_length=len(description),
                domain="github.com",
                retrieval_status="retrieved",
                is_first_party=False,
                is_historical=is_historical_date(pub_str),
                metadata={
                    "full_name": full_name,
                    "stars": stars,
                    "forks": forks,
                    "open_issues": open_issues,
                    "language": language,
                    "license": license_name,
                },
            )
            sources.append(source)
            evidence.append(
                make_evidence_from_source(
                    claim=(
                        f"Open-source project '{full_name}' has {stars} stars "
                        f"and {open_issues} open issues ({language})."
                    ),
                    source=source,
                    excerpt=excerpt,
                    confidence=0.9,
                    status=VerificationStatus.VERIFIED,
                )
            )

        return ConnectorResult(
            connector_name=self.name,
            query_or_target=query,
            sources=sources,
            evidence=evidence,
        )
