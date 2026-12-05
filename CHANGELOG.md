# Changelog

All notable changes to `universal_innovation_tool` will be documented in this file.

## [0.2.0] - 2026-12-04

### Added
- **Phase 1 — Foundation**: `ResearchDepth` (`quick`, `standard`, `deep`), `DEFAULT_RESEARCH_DEPTH` config, and bounded HTTP retry/exponential backoff (`HTTP_MAX_RETRIES`, `HTTP_RETRY_BACKOFF_SECONDS`, `HTTP_MAX_RETRY_AFTER_SECONDS`) for transient errors (`429`, `5xx`, timeouts) while never retrying permanent client errors (`403`, `404`).
- **Phase 2 — Universal Research Engine**: Depth-aware research execution (`quick` caps sources and skips GitHub; `deep` decomposes subjects into sub-questions), 5-tier `SourceQualityTier` classification (`official_first_party`, `authoritative_independent`, `reputable_publication`, `community_discussion`, `unverified_or_low_quality`), and `comparative_research` MCP tool (Tool #25) for side-by-side comparison of 2–8 subjects.
- **Phase 3 — Evidence & Quality Engine**: `VerificationStatus.UNKNOWN`, automated contradiction detection (`detect_contradictions`) for conflicting pricing/licensing and lifecycle signals with `contradicting_urls` and `notes` annotations, and explainable `ConfidenceAssessment` (`assess_confidence`) with factor breakdowns and contradiction penalties.
- **Phase 4 — Intelligence Engine**: Structured `CompetitorComparisonRow` matrix and feature-gap identification in `analyze_competitors`, dedicated `BusinessModelAnalysis` (`analyze_business_model`) distinguishing confirmed vs. possible vs. unknown monetization signals, and explicit `estimate_methodology`, `limitations`, and `confidence_indicator` on `MarketAnalysisResult`.
- **Phase 5 — Innovation Engine**: `research_gaps_addressed` and `validation_experiments` wired from discovered market/problem gaps into generated `IdeaConcept` items, plus transparent `scoring_methodology` on `WeightedEvaluationResult`.
- **Phase 6 — MCP Integration**: 3 new MCP tools (`business_model_analyzer`, `claim_verifier`, `source_discovery` — 28 total tools), 3 new MCP resources (`methodology://research`, `domains://supported`, `methodology://confidence` — 7 total resources), and 1 new MCP prompt (`business_model_review` — 8 total prompts).
- **Phase 7 — Testing & CLI/Transport Hardening**: Added `--host` and `--port` CLI options for `--transport streamable-http`, verified STDIO MCP `initialize` handshake and live Streamable HTTP startup, and expanded automated tests across edge cases (102 tests total).

## [0.1.0] - 2026-11-29

### Added
- Official MCP Python SDK (`mcp>=2.0.0`, `MCPServer`) STDIO and optional Streamable HTTP server.
- Safe HTTP client with SSRF protection, redirect validation, `robots.txt` respect, per-host rate limiting, response size limits, and TTL caching.
- Public research connectors: Web URLs (`WebConnector`), GitHub public repositories (`GitHubConnector`), Hacker News Algolia API (`HackerNewsConnector`), and RSS/Atom feeds (`RssConnector`).
- 24 MCP tools covering multi-domain research, market/competitor/trend analysis, problem discovery, idea generation & expansion, 9-dimension weighted scoring, adversarial self-criticism, feasibility/cost/risk analysis, idea comparison & selection, roadmap generation, and 14-section report generation.
- 4 MCP resources (`config://current`, `reports://saved`, `sessions://recent`, `evaluations://recent`) and 7 reusable MCP prompts.
- Optional local SQLite persistence with schema versioning and retention pruning.
- Automated test suite (`pytest`), linting (`ruff`), strict typing (`mypy`), and GitHub Actions CI workflow.
