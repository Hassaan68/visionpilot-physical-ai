# Security Architecture & Deployment Guidance

## Network Exposure Model

1. **Default Loopback Mode**: `VISIONPILOT_HOST=127.0.0.1` restricts both REST and WebSocket endpoints to the local machine.
2. **LAN Hardware Mode**: `make run-hardware` explicitly binds `0.0.0.0` so smartphones on the same Wi-Fi LAN can connect. Always rotate `VISIONPILOT_PAIRING_TOKEN` and optionally set `VISIONPILOT_API_KEY` before binding to `0.0.0.0`.
3. **TLS Termination**: For untrusted networks, terminate TLS (`https://` / `wss://`) via a local reverse proxy (Caddy/nginx) or private VPN (Tailscale/WireGuard). Never port-forward VisionPilot to the public internet.

## Control & Privacy Safeguards

- **Pairing Authentication**: Verified via constant-time `hmac.compare_digest` against configured or ephemeral TTL pairing tokens.
- **Capability Validation**: `AuthorizationPolicy.validate_command_against_capabilities()` rejects out-of-range EV, zoom, unsupported torch, and unsupported autofocus before dispatch—reused identically by FastAPI, LangGraph, and the MCP server.
- **No Arbitrary Execution**: Neither the LangGraph agent nor the MCP server exposes shell, filesystem, or unvalidated raw camera commands.
- **Safe Image Storage**: Images are verified via SHA-256, bounded by `VISIONPILOT_MAX_IMAGE_BYTES`, and written strictly under sanitized UUID filenames inside `VISIONPILOT_DATA_DIR/images` with configurable retention (`VISIONPILOT_RETENTION_DAYS`).
- **Log Redaction**: `StructuredJsonFormatter` redacts pairing tokens, API keys, bearer headers, and OpenAI-style `sk-` tokens from all log output.
