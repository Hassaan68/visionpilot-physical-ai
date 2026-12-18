# VisionPilot MCP Server Integration

`packages/mcp-server` provides a standards-compliant Model Context Protocol (MCP) server using the official Python `mcp` SDK (`FastMCP`).

## Design Principles

- **Zero Logic Duplication**: Directly imports and invokes `visionpilot_backend`'s `DeviceService`, `ImageQualityAnalyzer`, and `AuthorizationPolicy`.
- **Capability & Security Enforcement**: Every camera control tool passes through `AuthorizationPolicy.validate_command_against_capabilities()` and `AuthorizationPolicy.require_api_key()`.
- **No Unrestricted Execution**: Exposes only typed camera discovery, capture, camera setting, and deterministic quality assessment tools. No shell execution or arbitrary command dispatch exists.

## Exposed Tools

- `discover_devices`
- `get_device_capabilities`
- `capture_image`
- `capture_multiple_devices`
- `set_exposure`
- `trigger_autofocus`
- `set_zoom`
- `set_torch`
- `evaluate_image_quality`
- `compare_device_images`

## Client Configuration Example (Stdio)

Add the following entry to any MCP-compatible client configuration (e.g., Claude Desktop, Cursor, or Antigravity MCP config):

```json
{
  "mcpServers": {
    "visionpilot": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/ABSOLUTE/PATH/TO/visionpilot-physical-ai/packages/mcp-server",
        "python",
        "-m",
        "visionpilot_mcp.server"
      ],
      "env": {
        "VISIONPILOT_MCP_SIMULATE": "true",
        "VISIONPILOT_PAIRING_TOKEN": "vp-local-dev-pairing-token"
      }
    }
  }
}
```
