# Configuration Reference

`universal_innovation_tool` reads configuration from environment variables and an optional `.env` file (see `.env.example`). Never commit `.env` to version control.

| Variable | Default | Description |
|---|---|---|
| `RESEARCH_STORAGE_PATH` | `~/.universal_innovation_tool/research.db` | Local SQLite database path |
| `RESEARCH_STORAGE_ENABLED` | `true` | Enable/disable local SQLite persistence |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` (logged to `stderr`) |
| `DEFAULT_RESEARCH_DEPTH` | `standard` | Default research depth mode: `quick`, `standard`, or `deep` |
| `REQUEST_TIMEOUT` | `15.0` | HTTP request timeout in seconds (`1.0`–`120.0`) |
| `HTTP_MAX_RETRIES` | `2` | Max retry attempts for transient HTTP errors (`429`, `5xx`, timeouts) (`0`–`5`) |
| `HTTP_RETRY_BACKOFF_SECONDS` | `0.5` | Base exponential backoff delay in seconds (`0.0`–`10.0`) |
| `HTTP_MAX_RETRY_AFTER_SECONDS` | `10.0` | Upper bound in seconds for honored `Retry-After` headers (`0.0`–`60.0`) |
| `MAX_RESEARCH_SOURCES` | `10` | Max user URLs fetched per call (`1`–`50`) |
| `MAX_CONCURRENT_REQUESTS` | `4` | Max concurrent HTTP requests (`1`–`20`) |
| `CACHE_TTL` | `300` | In-memory HTTP response cache TTL in seconds (`0` disables) |
| `MAX_RESPONSE_BYTES` | `2097152` | Max response body size in bytes (default 2 MB) |
| `RATE_LIMIT_PER_SECOND` | `2.0` | Max requests per second per host (`0.1`–`20.0`) |
| `RESPECT_ROBOTS_TXT` | `true` | Honor `robots.txt` for public web fetches |
| `OPTIONAL_SEARCH_PROVIDER` | _(empty)_ | Optional external search provider name |
| `OPTIONAL_SEARCH_API_KEY` | _(empty)_ | Optional external search API key (never required for core MCP) |
