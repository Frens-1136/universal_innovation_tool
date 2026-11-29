# Changelog

All notable changes to `universal_innovation_tool` will be documented in this file.

## [0.1.0] - 2026-11-29

### Added
- Official MCP Python SDK (`mcp>=2.0.0`, `MCPServer`) STDIO and optional Streamable HTTP server.
- Safe HTTP client with SSRF protection, redirect validation, `robots.txt` respect, per-host rate limiting, response size limits, and TTL caching.
- Public research connectors: Web URLs (`WebConnector`), GitHub public repositories (`GitHubConnector`), Hacker News Algolia API (`HackerNewsConnector`), and RSS/Atom feeds (`RssConnector`).
- 24 MCP tools covering multi-domain research, market/competitor/trend analysis, problem discovery, idea generation & expansion, 9-dimension weighted scoring, adversarial self-criticism, feasibility/cost/risk analysis, idea comparison & selection, roadmap generation, and 14-section report generation.
- 4 MCP resources (`config://current`, `reports://saved`, `sessions://recent`, `evaluations://recent`) and 7 reusable MCP prompts.
- Optional local SQLite persistence with schema versioning and retention pruning.
- Automated test suite (`pytest`), linting (`ruff`), strict typing (`mypy`), and GitHub Actions CI workflow.
