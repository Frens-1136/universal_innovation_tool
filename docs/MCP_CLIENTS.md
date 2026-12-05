# MCP Client Integration

`universal_innovation_tool` uses the **STDIO** transport by default (`python -m universal_innovation_tool`), keeping `stdout` strictly for MCP JSON-RPC messages and `stderr` for diagnostic logs. Streamable HTTP is also supported via `--transport streamable-http --host 127.0.0.1 --port 8000` (serving `/mcp`).

## Google Antigravity

Add to your Antigravity MCP configuration (`mcp_config.json`):

**Windows:**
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

**macOS / Linux:**
```json
{
  "mcpServers": {
    "universal-innovation-tool": {
      "command": "/path/to/universal_innovation_tool/.venv/bin/python",
      "args": ["-m", "universal_innovation_tool"],
      "env": {
        "LOG_LEVEL": "INFO",
        "DEFAULT_RESEARCH_DEPTH": "standard"
      }
    }
  }
}
```

## Claude Desktop

Add to your `claude_desktop_config.json` (on Windows: `%APPDATA%\Claude\claude_desktop_config.json`; on macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`):

**Windows (PowerShell — run from your project directory):**
```json
{
  "mcpServers": {
    "universal_innovation_tool": {
      "command": "C:\\path\\to\\universal_innovation_tool\\.venv\\Scripts\\python.exe",
      "args": ["-m", "universal_innovation_tool"],
      "env": {
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

**macOS / Linux:**
```json
{
  "mcpServers": {
    "universal_innovation_tool": {
      "command": "/path/to/universal_innovation_tool/.venv/bin/python",
      "args": ["-m", "universal_innovation_tool"],
      "env": {
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

> Replace `C:\\path\\to\\` / `/path/to/` with the **absolute path** to your project directory.

## Cursor

Add to `.cursor/mcp.json` in your workspace or `~/.cursor/mcp.json`:

**Windows:**
```json
{
  "mcpServers": {
    "universal_innovation_tool": {
      "command": "C:\\path\\to\\universal_innovation_tool\\.venv\\Scripts\\python.exe",
      "args": ["-m", "universal_innovation_tool"]
    }
  }
}
```

**macOS / Linux:**
```json
{
  "mcpServers": {
    "universal_innovation_tool": {
      "command": "/path/to/universal_innovation_tool/.venv/bin/python",
      "args": ["-m", "universal_innovation_tool"]
    }
  }
}
```

## VS Code

Add to `.vscode/mcp.json` (for VS Code MCP-enabled extensions/Copilot):

**Windows:**
```json
{
  "servers": {
    "universal_innovation_tool": {
      "type": "stdio",
      "command": "C:\\path\\to\\universal_innovation_tool\\.venv\\Scripts\\python.exe",
      "args": ["-m", "universal_innovation_tool"]
    }
  }
}
```

**macOS / Linux:**
```json
{
  "servers": {
    "universal_innovation_tool": {
      "type": "stdio",
      "command": "/path/to/universal_innovation_tool/.venv/bin/python",
      "args": ["-m", "universal_innovation_tool"]
    }
  }
}
```

## Verification & Troubleshooting

1. **Restart** your MCP client after editing the configuration file.
2. Verify the server lists **28 tools**, **7 resources**, and **8 prompts**.
3. If startup fails, test the command directly in a terminal:

   **Windows (PowerShell — run from project directory):**
   ```powershell
   .\.venv\Scripts\python.exe -m universal_innovation_tool --help
   ```

   **macOS / Linux:**
   ```bash
   .venv/bin/python -m universal_innovation_tool --help
   ```
4. Check client MCP logs for `stderr` output from `universal_innovation_tool`.
