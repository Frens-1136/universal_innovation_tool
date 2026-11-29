# Architecture Overview

`universal_innovation_tool` is structured as a modular, local-first Python package under `src/universal_innovation_tool/`:

- `server.py` / `__main__.py`: `MCPServer` initialization, STDIO (default) and Streamable HTTP transports.
- `config.py`: Validated Pydantic configuration (`AppConfig`) loaded from env vars, `.env`, or JSON.
- `logging_config.py`: `stderr`-only logger with automatic secret redaction.
- `errors.py`: Standardized `ErrorCode` enum and `ToolError` serialization.
- `security.py`: SSRF protection (`validate_public_url`) and path traversal protection (`ensure_safe_path`).
- `http_client.py`: Async `SafeHttpClient` with redirect validation, `robots.txt` checks, rate limiting, response size limits, and TTL caching.
- `evidence.py`: `SourceRecord`, `EvidenceItem`, `SourceType`, and `VerificationStatus`.
- `connectors/`: `WebConnector`, `GitHubConnector`, `HackerNewsConnector`, `RssConnector`, and `ConnectorRegistry`.
- `research/`: `UniversalResearchEngine` and typed research/market/competitor/trend models.
- `innovation/`: `InnovationEngine` (problem discovery, idea generation/expansion, innovation finder) and `EvaluationEngine` (weighted scoring, self-critic, feasibility, cost, risk, selection, roadmap).
- `reports.py`: 14-section Markdown/JSON report rendering and safe disk persistence.
- `storage.py`: Optional SQLite persistence (`LocalStorage`) with schema versioning and retention pruning.
- `tools.py`: Registers all 24 MCP tools, 4 resources, and 7 prompts.
