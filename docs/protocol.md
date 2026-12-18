# VisionPilot Device Communication Protocol (v1.0.0)

All communication between the VisionPilot backend (`apps/backend`) and camera nodes (`apps/android` and the built-in optical simulator) uses JSON envelopes over WebSockets (`/ws/devices`), validated against Draft 2020-12 JSON Schemas in `packages/device-protocol/schemas/v1/`.

## Envelope Structure

```json
{
  "protocol_version": "1.0.0",
  "message_id": "uuid-v4",
  "message_type": "command.request",
  "timestamp_utc": "2026-12-18T00:00:00Z",
  "payload": {}
}
```

## Message Types

| Message Type | Direction | Description |
| :--- | :--- | :--- |
| `device.register` | Device → Backend | Registers device identity, pairing token, real capabilities, and current settings |
| `device.registered` | Backend → Device | Confirms session ID and heartbeat interval |
| `device.heartbeat` | Device → Backend | Reports battery, thermal state, active camera, and current settings |
| `device.heartbeat_ack` | Backend → Device | Server UTC acknowledgement |
| `command.request` | Backend → Device | Dispatches a capability-validated command with unique `command_id`, `idempotency_key`, and `timeout_ms` |
| `command.ack` | Device → Backend | Truthful outcome (`succeeded`, `failed`, `unsupported`, `rejected`, `timeout`) + actual applied settings |
| `capture.result` | Device → Backend | Verified JPEG/PNG payload (`image_base64` + `sha256`), dimensions, settings, and device capture timestamp |
| `preview.frame` | Device → Backend | Optional throttled (≤2 FPS) low-resolution JPEG preview frame |
| `error` | Backend → Device | Protocol validation or authorization error (`UNAUTHORIZED`, `PROTOCOL_ERROR`) |

## Supported Commands

- `capture_image`
- `set_exposure` (`exposure_compensation: int`)
- `trigger_autofocus` (`x: float`, `y: float` in `[0, 1]`)
- `set_zoom` (`zoom_ratio: float`)
- `set_torch` (`enabled: bool`)
- `select_camera` (`camera_id: str`)
- `get_capabilities`

## Synchronization Uncertainty

Multi-device captures (`capture_multiple_devices`) dispatch asynchronous WebSocket commands concurrently and report:
- `device_timestamp_spread_ms`
- `server_receipt_spread_ms`
- `sync_uncertainty_ms`

VisionPilot explicitly does **not** claim hardware-level genlock or sub-millisecond shutter synchronization across smartphones.
