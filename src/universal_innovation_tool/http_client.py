"""Asynchronous HTTP client with SSRF checks, robots.txt respect, rate limiting, and caching."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.security import validate_public_url

_TRANSIENT_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


def parse_retry_after(value: str | None, *, max_seconds: float) -> float | None:
    """Parse an HTTP Retry-After header (seconds or HTTP-date), clamped to max_seconds."""
    if not value or not value.strip():
        return None
    raw = value.strip()
    try:
        seconds = float(raw)
        return max(0.0, min(seconds, max_seconds))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta = (dt.astimezone(UTC) - datetime.now(UTC)).total_seconds()
        return max(0.0, min(delta, max_seconds))
    except (TypeError, ValueError):
        return None


@dataclass(slots=True)
class HttpResponseData:
    """Bounded HTTP response payload."""

    url: str
    final_url: str
    status_code: int
    content_type: str
    text: str
    headers: dict[str, str]


@dataclass(slots=True)
class _CacheEntry:
    expires_at: float
    value: HttpResponseData


class SafeHttpClient:
    """Async HTTP client enforcing timeouts, response size limits, rate limits, and SSRF rules."""

    def __init__(
        self,
        config: AppConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolve_dns: bool = True,
        max_cache_entries: int = 256,
    ) -> None:
        self._config = config
        self._transport = transport
        self._resolve_dns = resolve_dns
        self._max_cache_entries = max_cache_entries
        self._semaphore = asyncio.Semaphore(config.max_concurrent_requests)
        self._host_last_request: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._cache: dict[str, _CacheEntry] = {}
        self._robots_cache: dict[str, RobotFileParser | None] = {}
        self._robots_sitemaps: dict[str, list[str]] = {}

    def _get_host_lock(self, host: str) -> asyncio.Lock:
        lock = self._host_locks.get(host)
        if lock is None:
            lock = asyncio.Lock()
            self._host_locks[host] = lock
        return lock

    async def _apply_rate_limit(self, host: str) -> None:
        min_interval = 1.0 / max(self._config.rate_limit_per_second, 0.1)
        lock = self._get_host_lock(host)
        async with lock:
            now = time.monotonic()
            last = self._host_last_request.get(host, 0.0)
            wait_for = min_interval - (now - last)
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            self._host_last_request[host] = time.monotonic()

    async def _fetch_robots_for_origin(self, client: httpx.AsyncClient, origin: str) -> None:
        if origin in self._robots_cache:
            return
        robots_url = f"{origin}/robots.txt"
        parser: RobotFileParser | None = None
        sitemaps: list[str] = []
        try:
            resp = await client.get(robots_url, timeout=min(5.0, self._config.request_timeout))
            if resp.status_code == 200 and resp.text:
                lines = resp.text.splitlines()
                rp = RobotFileParser()
                rp.parse(lines)
                parser = rp
                for line in lines:
                    stripped = line.strip()
                    if stripped.lower().startswith("sitemap:"):
                        sm_url = stripped.split(":", 1)[1].strip()
                        if sm_url and sm_url not in sitemaps:
                            sitemaps.append(sm_url)
        except httpx.HTTPError:
            parser = None
        self._robots_cache[origin] = parser
        self._robots_sitemaps[origin] = sitemaps

    async def get_robots_sitemaps(self, url: str) -> list[str]:
        """Return any Sitemap URLs advertised in the origin's public robots.txt."""
        validated = validate_public_url(
            url,
            allow_private_network=self._config.allow_private_network,
            resolve_dns=self._resolve_dns,
        )
        parsed = urlparse(validated)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_sitemaps:
            async with (
                self._semaphore,
                httpx.AsyncClient(
                    timeout=min(5.0, self._config.request_timeout),
                    follow_redirects=False,
                    headers={"User-Agent": self._config.user_agent},
                    transport=self._transport,
                ) as client,
            ):
                await self._fetch_robots_for_origin(client, origin)
        return list(self._robots_sitemaps.get(origin, []))

    async def _check_robots(self, client: httpx.AsyncClient, url: str) -> None:
        if not self._config.respect_robots_txt:
            return
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        await self._fetch_robots_for_origin(client, origin)
        parser = self._robots_cache.get(origin)
        if parser is not None and not parser.can_fetch(self._config.user_agent, url):
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"Blocked by robots.txt for '{url}'.",
                details={"url": url},
            )

    def _compute_retry_delay(self, attempt: int, retry_after_header: str | None) -> float:
        backoff = float(self._config.http_retry_backoff_seconds * (2**attempt))
        retry_after = parse_retry_after(
            retry_after_header,
            max_seconds=self._config.http_max_retry_after_seconds,
        )
        delay = max(backoff, retry_after) if retry_after is not None else backoff
        return float(min(delay, self._config.http_max_retry_after_seconds))

    def _store_cache(self, key: str, data: HttpResponseData) -> None:
        if self._config.cache_ttl <= 0 or data.status_code >= 400:
            return
        if len(self._cache) >= self._max_cache_entries:
            now_m = time.monotonic()
            expired = [k for k, v in self._cache.items() if v.expires_at <= now_m]
            for k in expired:
                del self._cache[k]
            if len(self._cache) >= self._max_cache_entries:
                oldest_key = next(iter(self._cache))
                del self._cache[oldest_key]
        self._cache[key] = _CacheEntry(
            expires_at=time.monotonic() + self._config.cache_ttl,
            value=data,
        )

    async def _fetch_once(
        self,
        client: httpx.AsyncClient,
        validated_url: str,
        *,
        skip_robots: bool,
    ) -> HttpResponseData:
        current_url = validated_url
        for _ in range(5):
            host = (urlparse(current_url).hostname or "").lower()
            await self._apply_rate_limit(host)
            if not skip_robots:
                await self._check_robots(client, current_url)

            async with client.stream("GET", current_url) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location")
                    if not location:
                        break
                    next_url = urljoin(current_url, location.strip())
                    current_url = validate_public_url(
                        next_url,
                        allow_private_network=self._config.allow_private_network,
                        resolve_dns=self._resolve_dns,
                    )
                    continue

                content_type = resp.headers.get("content-type", "")
                ct_lower = content_type.split(";", 1)[0].strip().lower()
                if ct_lower.startswith(("image/", "audio/", "video/")) or ct_lower in {
                    "application/pdf",
                    "application/zip",
                    "application/octet-stream",
                }:
                    raise ToolError(
                        ErrorCode.UNSUPPORTED_SOURCE,
                        f"Unsupported binary content-type '{ct_lower}' at '{current_url}'.",
                        details={
                            "url": current_url,
                            "status_code": resp.status_code,
                            "content_type": ct_lower,
                        },
                    )

                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > self._config.max_response_bytes:
                        raise ToolError(
                            ErrorCode.PARSING_FAILURE,
                            "Response exceeded configured maximum size limit.",
                            details={
                                "url": current_url,
                                "max_bytes": self._config.max_response_bytes,
                            },
                        )
                    chunks.append(chunk)

                raw_bytes = b"".join(chunks)
                encoding = resp.encoding or "utf-8"
                text = raw_bytes.decode(encoding, errors="replace")
                return HttpResponseData(
                    url=validated_url,
                    final_url=current_url,
                    status_code=resp.status_code,
                    content_type=content_type,
                    text=text,
                    headers={k.lower(): v for k, v in resp.headers.items()},
                )

        raise ToolError(
            ErrorCode.CONNECTION_FAILURE,
            f"Too many redirects when fetching '{validated_url}'.",
            details={"url": validated_url},
        )

    async def fetch_text(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        skip_robots: bool = False,
    ) -> HttpResponseData:
        """Fetch a public URL safely with redirect validation, bounded retries, size bounds, and TTL caching."""
        validated_url = validate_public_url(
            url,
            allow_private_network=self._config.allow_private_network,
            resolve_dns=self._resolve_dns,
        )

        if self._config.cache_ttl > 0:
            cached = self._cache.get(validated_url)
            if cached is not None and cached.expires_at > time.monotonic():
                return cached.value

        req_headers = {
            "User-Agent": self._config.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if headers:
            req_headers.update(headers)

        max_retries = self._config.http_max_retries
        async with (
            self._semaphore,
            httpx.AsyncClient(
                timeout=self._config.request_timeout,
                follow_redirects=False,
                headers=req_headers,
                transport=self._transport,
            ) as client,
        ):
            for attempt in range(max_retries + 1):
                try:
                    data = await self._fetch_once(client, validated_url, skip_robots=skip_robots)
                except httpx.TimeoutException as exc:
                    if attempt < max_retries:
                        await asyncio.sleep(self._compute_retry_delay(attempt, None))
                        continue
                    raise ToolError(
                        ErrorCode.TIMEOUT,
                        f"Request timed out for '{validated_url}'.",
                        details={"url": validated_url, "attempts": attempt + 1},
                    ) from exc
                except httpx.HTTPError as exc:
                    if attempt < max_retries:
                        await asyncio.sleep(self._compute_retry_delay(attempt, None))
                        continue
                    raise ToolError(
                        ErrorCode.CONNECTION_FAILURE,
                        f"HTTP request failed for '{validated_url}': {exc}",
                        details={"url": validated_url, "attempts": attempt + 1},
                    ) from exc

                if data.status_code in _TRANSIENT_RETRY_STATUSES and attempt < max_retries:
                    delay = self._compute_retry_delay(attempt, data.headers.get("retry-after"))
                    await asyncio.sleep(delay)
                    continue

                if data.status_code == 429:
                    raise ToolError(
                        ErrorCode.RATE_LIMIT_EXCEEDED,
                        f"Rate limited (HTTP 429) by '{data.final_url}'.",
                        details={
                            "url": data.final_url,
                            "status_code": 429,
                            "attempts": attempt + 1,
                        },
                    )

                self._store_cache(validated_url, data)
                return data

        raise ToolError(
            ErrorCode.CONNECTION_FAILURE,
            f"HTTP request failed after retries for '{validated_url}'.",
            details={"url": validated_url},
        )
