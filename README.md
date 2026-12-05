# Universal Innovation Tool (`universal_innovation_tool`)

A local-first, modular **Universal Research & Innovation Intelligence MCP Server** built with Python 3.11+ and the official Model Context Protocol Python SDK (`mcp`).

> **Note:** This MCP server does **not** include an independent AI model or require a separate AI API key for core operation. Your connected MCP client's model performs natural-language reasoning and synthesis over the structured public evidence retrieved by these tools.

## Core Principle

**Research first. Evidence second. Analysis third. Recommendations last.**  
Every finding separates verified facts from assumptions, estimates, and conflicting signals—never fabricating citations, market figures, or private business data.

## Features

- **28 MCP Tools**, **7 MCP Resources**, and **8 MCP Prompts** across multi-domain deep research, website/app/game/software/product/electronics analysis, comparative research, market & competitor intelligence, business model analysis, claim verification, source discovery, problem discovery, idea generation & expansion, 9-dimension weighted scoring, adversarial self-criticism, feasibility/cost/risk estimation, idea comparison & selection, roadmap generation, and 14-section report generation.
- **Configurable Research Depth Modes** (`quick`, `standard`, `deep`): Tune speed vs. thoroughness, from fast focused scans (`quick`) to sub-question-decomposed multi-source synthesis (`deep`).
- **Evidence & Quality Engine**: Tracks `source_title`, `source_url`, `source_type`, `quality_tier` (5-tier source quality classification), `published_at`, `retrieved_at`, `evidence_excerpt`, `confidence`, and `verification_status` (`Verified`, `Supported`, `Unverified`, `Conflicting`, `Estimated`, `Assumption`, `Unknown`), with automated contradiction detection and explainable `ConfidenceAssessment` scoring.
- **Public Research Connectors**: User-provided URLs (with safe HTML parsing), GitHub public repositories, Hacker News public discussions, and RSS/Atom feeds—no mandatory paid API keys.
- **Security Controls & Resilient HTTP**: SSRF protection (blocks localhost, private/link-local IPs, and unsafe redirects), `robots.txt` respect, per-host rate limiting, bounded retries with exponential backoff and `Retry-After` clamping for transient errors (`429`, `5xx`, timeouts), response size limits, path traversal protection, and secret redaction in `stderr` logs.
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

Run the STDIO MCP server (default):

```powershell
python -m universal_innovation_tool
```

Or run the optional Streamable HTTP transport:

```powershell
python -m universal_innovation_tool --transport streamable-http --host 127.0.0.1 --port 8000
```

## Google Antigravity Setup

Add `universal_innovation_tool` to your Antigravity MCP server configuration (`mcp_config.json`):

```json
{
  "mcpServers": {
    "universal-innovation-tool": {
      "command": "C:\\path\\to\\universal_innovation_tool\\.venv\\Scripts\\python.exe",
      "args": ["-m", "universal_innovation_tool"],
      "env": {
        "LOG_LEVEL": "INFO",
        "DEFAULT_RESEARCH_DEPTH": "standard"
      }
    }
  }
}
```

> Replace `C:\\path\\to\\universal_innovation_tool` with your actual project path (or `.venv/bin/python` on macOS/Linux). See [MCP Client Integration](docs/MCP_CLIENTS.md) for Claude Desktop, Cursor, and VS Code examples.

## Documentation

- [Installation Guide](docs/INSTALLATION.md)
- [Configuration Reference](docs/CONFIGURATION.md)
- [MCP Client Integration (Antigravity, Claude Desktop, Cursor, VS Code)](docs/MCP_CLIENTS.md)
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
