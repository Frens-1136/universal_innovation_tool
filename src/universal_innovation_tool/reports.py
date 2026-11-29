"""Structured Research Report generation in JSON and Markdown formats."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from universal_innovation_tool.evidence import EvidenceItem, SourceRecord
from universal_innovation_tool.security import ensure_safe_path


class ResearchReport(BaseModel):
    """Complete 14-section structured research and innovation report."""

    report_id: str
    title: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    confidence_indicator: str = "unverified"
    executive_summary: str
    research_objective: str
    methodology: str
    key_findings: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    evidence_and_sources: list[EvidenceItem] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(default_factory=list)
    competitor_analysis: list[str] = Field(default_factory=list)
    market_analysis: list[str] = Field(default_factory=list)
    opportunities: list[str] = Field(default_factory=list)
    technical_feasibility: list[str] = Field(default_factory=list)
    cost_estimates: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


def render_report_markdown(report: ResearchReport) -> str:
    """Render a ResearchReport as clean GitHub-flavored Markdown (14 sections)."""

    def bullets(items: list[str], fallback: str = "_None recorded._") -> str:
        if not items:
            return fallback
        return "\n".join(f"- {item}" for item in items)

    evidence_lines: list[str] = []
    for ev in report.evidence_and_sources:
        url_part = f" ({ev.source_url})" if ev.source_url else ""
        evidence_lines.append(
            f"- **[{ev.verification_status.value}]** {ev.claim} — *{ev.source_title}*{url_part}"
        )
    for src in report.sources:
        evidence_lines.append(f"- **[Source]** [{src.title}]({src.final_url}) ({src.source_type.value})")

    findings_block = bullets(report.key_findings)
    if report.verified_facts:
        findings_block += "\n\n**Verified Facts:**\n" + bullets(report.verified_facts)
    if report.assumptions:
        findings_block += "\n\n**Assumptions & Estimates:**\n" + bullets(report.assumptions)

    limitations_items = list(report.limitations)
    for missing in report.missing_evidence:
        limitations_items.append(f"Missing evidence: {missing}")

    sections = [
        f"# {report.title}",
        (
            f"*Report ID:* `{report.report_id}` | *Generated:* {report.created_at} | "
            f"*Confidence:* `{report.confidence_indicator}`"
        ),
        f"## 1. Executive Summary\n{report.executive_summary}",
        f"## 2. Research Objective\n{report.research_objective}",
        f"## 3. Methodology\n{report.methodology}",
        f"## 4. Key Findings\n{findings_block}",
        f"## 5. Evidence and Sources\n{bullets(evidence_lines, '_No external evidence recorded._')}",
        f"## 6. Competitor Analysis\n{bullets(report.competitor_analysis)}",
        f"## 7. Market Analysis\n{bullets(report.market_analysis)}",
        f"## 8. Opportunities\n{bullets(report.opportunities)}",
        f"## 9. Technical Feasibility\n{bullets(report.technical_feasibility)}",
        f"## 10. Cost Estimates\n{bullets(report.cost_estimates)}",
        f"## 11. Risks\n{bullets(report.risks)}",
        f"## 12. Recommendations\n{bullets(report.recommendations)}",
        f"## 13. Limitations\n{bullets(limitations_items)}",
        f"## 14. Next Steps\n{bullets(report.next_steps)}",
    ]
    return "\n\n".join(sections) + "\n"


def save_report_to_disk(
    report: ResearchReport,
    reports_dir: Path,
    *,
    output_format: Literal["markdown", "json"] = "markdown",
) -> Path:
    """Persist a report safely inside reports_dir."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    ext = "md" if output_format == "markdown" else "json"
    safe_name = f"{report.report_id}.{ext}"
    target = ensure_safe_path(reports_dir, Path(safe_name))
    content = (
        render_report_markdown(report)
        if output_format == "markdown"
        else json.dumps(report.model_dump(mode="json"), indent=2)
    )
    target.write_text(content, encoding="utf-8")
    return target
