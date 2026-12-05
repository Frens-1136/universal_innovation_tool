# Architecture Overview

`universal_innovation_tool` is structured as a modular, 7-layer, local-first Python package under `src/universal_innovation_tool/`:

1. **MCP Interface Layer** (`server.py`, `__main__.py`, `tools.py`):
   - `MCPServer` assembly supporting **STDIO** (default) and **Streamable HTTP** (`--host`, `--port`) transports.
   - Registers **28 MCP tools**, **7 MCP resources**, and **8 MCP prompts** with Pydantic validation and structured JSON responses.
2. **Orchestration & Research Engine** (`research/engine.py`, `research/models.py`):
   - `UniversalResearchEngine` coordinates multi-step research pipelines across `quick`, `standard`, and `deep` (`ResearchDepth`) modes, plus `comparative_research` across 2–8 subjects.
   - Tracks `ResearchDiagnostics` and `RetrievalFailure` records for graceful partial-failure handling.
3. **Provider & Connector Layer** (`connectors/`, `http_client.py`, `security.py`):
   - `WebConnector`, `GitHubConnector`, `HackerNewsConnector`, `RssConnector`, and `ConnectorRegistry` (with fallback query generation, URL deduplication, and relevance scoring).
   - `SafeHttpClient` enforces SSRF protection (`validate_public_url`), `robots.txt` respect, per-host rate limiting, bounded retries with exponential backoff / `Retry-After` clamping, response size limits, and TTL caching.
4. **Intelligence & Innovation Engine** (`research/engine.py`, `innovation/engine.py`, `innovation/evaluation.py`, `innovation/models.py`):
   - Market (`MarketAnalysisResult`), competitor matrix (`CompetitorAnalysisResult`, `CompetitorComparisonRow`), business model (`BusinessModelAnalysis`), and trend discovery (`TrendDiscoveryResult`).
   - `InnovationEngine` (problem discovery, research-gap-linked `IdeaConcept` generation with `validation_experiments`, idea expansion, and innovation finder) and `EvaluationEngine` (9-dimension weighted scoring with `scoring_methodology`, 10-question adversarial self-critic, feasibility, non-quotation cost ranges, risk analysis, comparison, selection, and milestone roadmaps).
5. **Evidence & Quality Engine** (`evidence.py`):
   - `SourceRecord` (with 5-tier `SourceQualityTier`), `EvidenceItem`, `VerificationStatus` (including `Conflicting` and `Unknown`), `detect_contradictions()`, and `assess_confidence()` returning transparent `ConfidenceAssessment` breakdowns.
6. **Reporting & Storage Layer** (`reports.py`, `storage.py`):
   - 14-section Markdown/JSON `ResearchReport` generation with `ensure_safe_path` path-traversal protection.
   - Optional SQLite persistence (`LocalStorage`) with schema versioning and retention pruning.
7. **Configuration, Logging & Error Handling** (`config.py`, `logging_config.py`, `errors.py`):
   - `AppConfig` loaded from env vars, `.env`, or JSON; `stderr`-only logger with secret redaction; standardized `ErrorCode` and `ToolError`.
