"""Phase 1 foundation tests: config, logging, errors, and MCP server startup."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.logging_config import configure_logging, redact_secrets
from universal_innovation_tool.server import create_server


def test_app_config_defaults_and_redaction() -> None:
    cfg = AppConfig(optional_search_api_key="super-secret-key-123")
    summary = cfg.redacted_summary()
    assert summary["optional_search_api_key"] == "***REDACTED***"
    assert cfg.request_timeout == 15.0
    assert cfg.allow_private_network is False


def test_app_config_loads_from_env(monkeypatch: object, tmp_path: Path) -> None:
    import pytest

    mp = pytest.MonkeyPatch()
    mp.setenv("LOG_LEVEL", "debug")
    mp.setenv("MAX_RESEARCH_SOURCES", "7")
    mp.setenv("RESEARCH_STORAGE_PATH", str(tmp_path / "custom.db"))
    try:
        cfg = AppConfig.load()
        assert cfg.log_level == "DEBUG"
        assert cfg.max_research_sources == 7
        assert cfg.storage_path == tmp_path / "custom.db"
    finally:
        mp.undo()


def test_logging_writes_to_stderr_and_redacts_secrets(capsys: object) -> None:
    import pytest

    assert isinstance(capsys, pytest.CaptureFixture)
    logger = configure_logging("INFO", extra_secrets=("my-secret-token-99",))
    logger.info("Connecting with api_key=abc12345 and my-secret-token-99")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "abc12345" not in captured.err
    assert "my-secret-token-99" not in captured.err
    assert "***REDACTED***" in captured.err


def test_redact_secrets_patterns() -> None:
    text = "Authorization: Bearer xyz.123.token password=hunter2"
    cleaned = redact_secrets(text)
    assert "xyz.123.token" not in cleaned
    assert "hunter2" not in cleaned


def test_tool_error_serialization() -> None:
    err = ToolError(ErrorCode.INVALID_INPUT, "Bad URL", details={"field": "url"})
    payload = err.to_dict()
    assert payload["ok"] is False
    assert payload["error"]["code"] == "invalid_input"
    assert payload["error"]["details"] == {"field": "url"}


def test_create_server_registers_config_resource() -> None:
    import anyio

    server = create_server(AppConfig(log_level="WARNING"))
    assert server.name == "universal_innovation_tool"

    async def _check() -> None:
        resources = await server.list_resources()
        uris = {str(r.uri) for r in resources}
        assert "config://current" in uris
        contents = await server.read_resource("config://current")
        assert contents
        parsed = json.loads(contents[0].content)
        assert parsed["log_level"] == "WARNING"

    anyio.run(_check)


def test_cli_help_runs() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "universal_innovation_tool", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "Universal Research & Innovation Intelligence MCP Server" in result.stdout
    _ = io.StringIO()
