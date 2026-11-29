# Universal Innovation Tool (`universal_innovation_tool`)

A local-first, modular **Universal Research & Innovation Intelligence MCP Server** built with Python 3.11+ and the official Model Context Protocol Python SDK (`mcp`).

> **Note:** This MCP server does **not** include an independent AI model or require a separate AI API key for core operation. Your connected MCP client's model performs natural-language reasoning and synthesis over the structured public evidence retrieved by these tools.

## Features

- **24 MCP Tools** across deep research, website/app/game/software/product/electronics analysis, market & competitor intelligence, trend & problem discovery, idea generation & expansion, 9-dimension weighted scoring, adversarial self-criticism, feasibility/cost/risk estimation, idea comparison & selection, roadmap generation, and 14-section report generation.
- **Public Research Connectors**: User-provided URLs (with safe HTML parsing), GitHub public repositories, Hacker News public discussions, and RSS/Atom feeds.
- **Evidence Provenance**: Every retrieved claim tracks `source_title`, `source_url`, `source_type`, `published_at`, `retrieved_at`, `evidence_excerpt`, `confidence`, and `verification_status`.
- **Security Controls**: SSRF protection (blocks localhost, private/link-local IPs, and unsafe redirects), `robots.txt` respect, rate limiting, response size limits, path traversal protection, and secret redaction in `stderr` logs.
- **Local-First Persistence**: Optional SQLite storage for research sessions, saved report metadata, idea evaluations, and user preferences.

## Quick Start

```powershell
# Windows PowerShell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Run the STDIO MCP server:

```powershell
python -m universal_innovation_tool
```

## Documentation

- [Installation Guide](docs/INSTALLATION.md)
- [Configuration Reference](docs/CONFIGURATION.md)
- [MCP Client Integration (Claude Desktop, Cursor, VS Code)](docs/MCP_CLIENTS.md)
- [Tools, Resources, and Prompts Reference](docs/TOOLS_REFERENCE.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Security Policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)

## Running Tests & Quality Checks

```powershell
pytest
ruff check src tests
mypy src
```

## License

MIT License — see [LICENSE](LICENSE).
