# Security Policy

## Threat Model & Local-First Defaults

VisionPilot controls physical smartphone cameras over a local network. To minimize exposure:

- **Loopback Binding by Default**: `VISIONPILOT_HOST` defaults to `127.0.0.1`. Physical device LAN connections require explicit opt-in (`make run-hardware` / `VISIONPILOT_HOST=0.0.0.0`).
- **Never Expose Publicly**: Do not expose VisionPilot directly to the public internet without a mutually authenticated TLS reverse proxy (e.g., WireGuard/Tailscale + `wss://`).
- **Device Pairing Tokens**: Every WebSocket device connection requires a valid pairing token (`X-VisionPilot-Pairing-Token` and `device.register.pairing_token`). Short-lived pairing tokens can be minted via `POST /api/v1/pairing/tokens`.
- **Optional Control API Key**: Set `VISIONPILOT_API_KEY` to enforce `X-VisionPilot-API-Key` authentication on protected control, pairing, experiment, and MCP endpoints.
- **No Covert Capture**: The native Android app requires foreground visibility, explicit `CAMERA` permission, and an explicit user consent toggle before accepting remote commands. Moving the app to the background immediately disconnects the session.
- **Bounded Resources & Safe Storage**: Image uploads are capped at `VISIONPILOT_MAX_IMAGE_BYTES` (default 10 MB), verified by SHA-256 checksum, and stored under sanitized UUID filenames inside the configured data directory.
- **Secret Redaction**: Structured logs automatically redact pairing tokens, API keys, and bearer tokens. Never commit `.env` files containing real credentials.

## Reporting a Vulnerability

Please report security issues privately to the project maintainers before opening a public issue. Include reproduction steps, affected component (`backend`, `web`, `android`, `mcp-server`, or `device-protocol`), and impact assessment.
