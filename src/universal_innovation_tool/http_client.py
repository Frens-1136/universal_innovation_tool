"""Asynchronous HTTP client with SSRF checks, robots.txt respect, rate limiting, and caching."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from universal_innovation_tool.config import AppConfig
from universal_innovation_tool.errors import ErrorCode, ToolError
from universal_innovation_tool.security import validate_public_url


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

    async def _check_robots(self, client: httpx.AsyncClient, url: str) -> None:
        if not self._config.respect_robots_txt:
            return
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        parser = self._robots_cache.get(origin)
        if origin not in self._robots_cache:
            robots_url = f"{origin}/robots.txt"
            try:
                resp = await client.get(robots_url, timeout=min(5.0, self._config.request_timeout))
                if resp.status_code == 200 and resp.text:
                    rp = RobotFileParser()
                    rp.parse(resp.text.splitlines())
                    parser = rp
                else:
                    parser = None
            except httpx.HTTPError:
                parser = None
            self._robots_cache[origin] = parser

        if parser is not None and not parser.can_fetch(self._config.user_agent, url):
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"Blocked by robots.txt for '{url}'.",
                details={"url": url},
            )

    async def fetch_text(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        skip_robots: bool = False,
    ) -> HttpResponseData:
        """Fetch a public URL safely with redirect validation, size bounds, and TTL caching."""
        validated_url = validate_public_url(
            url,
            allow_private_network=self._config.allow_private_network,
            resolve_dns=self._resolve_dns,
        )

        if self._config.cache_ttl > 0:
            cached = self._cache.get(validated_url)
            if cached is not None and cached.expires_at > time.monotonic():
                return cached.value

        req_headers = {"User-Agent": self._config.user_agent}
        if headers:
            req_headers.update(headers)

        async with (
            self._semaphore,
            httpx.AsyncClient(
                timeout=self._config.request_timeout,
                follow_redirects=False,
                headers=req_headers,
                transport=self._transport,
            ) as client,
        ):
            current_url = validated_url
            for _ in range(5):
                host = (urlparse(current_url).hostname or "").lower()
                await self._apply_rate_limit(host)
                if not skip_robots:
                    await self._check_robots(client, current_url)

                try:
                    async with client.stream("GET", current_url) as resp:
                        if resp.status_code in {301, 302, 303, 307, 308}:
                            location = resp.headers.get("location")
                            if not location:
                                break
                            next_url = urljoin(current_url, location)
                            current_url = validate_public_url(
                                next_url,
                                allow_private_network=self._config.allow_private_network,
                                resolve_dns=self._resolve_dns,
                            )
                            continue

                        if resp.status_code == 429:
                            raise ToolError(
                                ErrorCode.RATE_LIMIT_EXCEEDED,
                                f"Rate limited (HTTP 429) by '{current_url}'.",
                                details={"url": current_url, "status_code": 429},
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
                        data = HttpResponseData(
                            url=validated_url,
                            final_url=current_url,
                            status_code=resp.status_code,
                            content_type=resp.headers.get("content-type", ""),
                            text=text,
                            headers={k.lower(): v for k, v in resp.headers.items()},
                        )
                        if self._config.cache_ttl > 0 and resp.status_code < 400:
                            if len(self._cache) >= self._max_cache_entries:
                                # Evict expired entries first, then oldest inserted key
                                now_m = time.monotonic()
                                expired = [k for k, v in self._cache.items() if v.expires_at <= now_m]
                                for k in expired:
                                    del self._cache[k]
                                if len(self._cache) >= self._max_cache_entries:
                                    oldest_key = next(iter(self._cache))
                                    del self._cache[oldest_key]
                            self._cache[validated_url] = _CacheEntry(
                                expires_at=time.monotonic() + self._config.cache_ttl,
                                value=data,
                            )
                        return data
                except httpx.TimeoutException as exc:
                    raise ToolError(
                        ErrorCode.TIMEOUT,
                        f"Request timed out for '{current_url}'.",
                        details={"url": current_url},
                    ) from exc
                except httpx.HTTPError as exc:
                    raise ToolError(
                        ErrorCode.CONNECTION_FAILURE,
                        f"HTTP request failed for '{current_url}': {exc}",
                        details={"url": current_url},
                    ) from exc

            raise ToolError(
                ErrorCode.CONNECTION_FAILURE,
                f"Too many redirects when fetching '{validated_url}'.",
                details={"url": validated_url},
            )
