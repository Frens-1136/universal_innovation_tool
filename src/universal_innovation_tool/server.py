"""MCP Server assembly and CLI entry point for universal_innovation_tool."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from mcp.server.mcpserver import MCPServer

from universal_innovation_tool import __version__
from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.logging_config import configure_logging
from universal_innovation_tool.tools import register_all


def create_server(config: AppConfig | None = None) -> MCPServer:
    """Create and configure the Universal Innovation Tool MCPServer instance."""
    cfg = config or AppConfig.load()
    extra_secrets = (cfg.optional_search_api_key,) if cfg.optional_search_api_key else ()
    logger = configure_logging(cfg.log_level, extra_secrets=extra_secrets)

    server = MCPServer(
        name="universal_innovation_tool",
        title="Universal Innovation Tool",
        description=(
            "Universal Research & Innovation Intelligence MCP Server for evidence-backed "
            "product, market, competitor, and opportunity analysis."
        ),
        instructions=(
            "Use the research tools to gather verifiable public evidence before generating, "
            "critiquing, scoring, or selecting product and business ideas. Separate verified "
            "facts from assumptions and estimates."
        ),
        version=__version__,
        log_level=cfg.log_level,
    )

    @server.resource(
        "config://current",
        name="project_configuration",
        description="Current redacted runtime configuration for universal_innovation_tool.",
        mime_type="application/json",
    )
    def get_configuration() -> str:
        import json

        return json.dumps(cfg.redacted_summary(), indent=2, default=str)

    register_all(server, cfg)
    logger.info("Initialized universal_innovation_tool MCP server v%s", __version__)
    return server


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point supporting STDIO (default) and Streamable HTTP transports."""
    parser = argparse.ArgumentParser(
        prog="universal-innovation-tool",
        description="Universal Research & Innovation Intelligence MCP Server",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport to run (default: stdio)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    cfg = AppConfig.load()
    server = create_server(cfg)
    server.run(transport=args.transport)
    return 0
