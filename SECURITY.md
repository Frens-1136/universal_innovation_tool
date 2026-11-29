# Security Policy

## Threat Model & Controls

`universal_innovation_tool` fetches and parses untrusted public web content. The following controls are enforced by default:

- **SSRF Protection**: Only `http` and `https` schemes are allowed. Loopback, private, link-local, multicast, reserved IPs, `.local`/`.internal` hostnames, and embedded URL credentials are blocked before connecting and across HTTP redirects.
- **Untrusted Content Handling**: HTML `<script>`, `<style>`, `<noscript>`, `<template>`, `<iframe>`, and `<svg>` tags are stripped during parsing. Retrieved text is treated strictly as data, never executed.
- **No Arbitrary Execution**: No arbitrary shell commands, dynamic code evaluation, or binary execution (`EXE`/`APK`) are performed.
- **STDIO Isolation**: Diagnostic logs are written exclusively to `stderr` with automatic secret redaction; `stdout` is reserved for MCP protocol frames.
- **Resource Bounds**: Configurable request timeouts, maximum response size limits, concurrency semaphores, and per-host rate limiting prevent unbounded resource usage.
- **Path Traversal Protection**: Report exports are constrained to the configured reports directory via `ensure_safe_path`.

## Reporting a Vulnerability

Please do not open public issues with exploit details for security vulnerabilities. Report concerns privately to the repository maintainers with reproduction steps and affected versions.
