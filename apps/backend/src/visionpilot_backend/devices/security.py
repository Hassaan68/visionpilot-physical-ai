"""Authorization, pairing token management, and capability enforcement policies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from visionpilot_protocol import CommandType, DeviceCapabilities

from visionpilot_backend.config import Settings


class AuthorizationError(PermissionError):
    """Raised when pairing or API authorization fails."""


class CapabilityViolationError(ValueError):
    """Raised when a requested camera command exceeds device capabilities."""


class AuthorizationPolicy:
    """Shared security & validation policy reused by REST API, WebSockets, and MCP."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._ephemeral_pairing_tokens: dict[str, datetime] = {}

    def issue_pairing_token(self, ttl_minutes: int = 30) -> tuple[str, datetime]:
        token = f"vp-pair-{secrets.token_urlsafe(24)}"
        expires_at = datetime.now(UTC) + timedelta(minutes=ttl_minutes)
        self._ephemeral_pairing_tokens[token] = expires_at
        self._prune_expired()
        return token, expires_at

    def _prune_expired(self) -> None:
        now = datetime.now(UTC)
        expired = [tok for tok, exp in self._ephemeral_pairing_tokens.items() if exp <= now]
        for tok in expired:
            self._ephemeral_pairing_tokens.pop(tok, None)

    def verify_pairing_token(self, candidate: str | None) -> bool:
        if not candidate:
            return False
        self._prune_expired()
        configured = self._settings.pairing_token.get_secret_value()
        if hmac.compare_digest(candidate, configured):
            return True
        for valid_token, exp in self._ephemeral_pairing_tokens.items():
            if exp > datetime.now(UTC) and hmac.compare_digest(candidate, valid_token):
                return True
        return False

    def verify_api_key(self, candidate: str | None) -> bool:
        configured_secret = self._settings.api_key
        if configured_secret is None:
            return True
        configured = configured_secret.get_secret_value()
        if not configured:
            return True
        if not candidate:
            return False
        return hmac.compare_digest(candidate, configured)

    def require_api_key(self, candidate: str | None) -> None:
        if not self.verify_api_key(candidate):
            raise AuthorizationError("Invalid or missing X-VisionPilot-API-Key")

    def decode_and_verify_image(
        self, image_base64: str, expected_sha256: str
    ) -> bytes:
        """Decode base64 image payload, enforce max byte limit, and verify SHA-256."""
        # Fast pre-check before allocating full decoded buffer
        max_b64_len = int(self._settings.max_image_bytes * 1.4) + 64
        if len(image_base64) > max_b64_len:
            raise ValueError(
                f"Encoded image payload exceeds maximum allowed size "
                f"({self._settings.max_image_bytes} bytes)"
            )
        try:
            raw = base64.b64decode(image_base64, validate=True)
        except Exception as exc:
            raise ValueError(f"Invalid base64 image payload: {exc}") from exc

        if len(raw) > self._settings.max_image_bytes:
            raise ValueError(
                f"Decoded image size {len(raw)} bytes exceeds limit "
                f"{self._settings.max_image_bytes} bytes"
            )
        if len(raw) == 0:
            raise ValueError("Decoded image payload is empty")

        actual_sha = hashlib.sha256(raw).hexdigest().lower()
        if not hmac.compare_digest(actual_sha, expected_sha256.lower()):
            raise ValueError("Image SHA-256 checksum mismatch")
        return raw

    @staticmethod
    def validate_command_against_capabilities(
        command_type: CommandType,
        params: dict[str, Any],
        capabilities: DeviceCapabilities,
    ) -> None:
        """Validate command parameters against reported hardware capabilities."""
        active_cam = capabilities.get_active_camera()

        if command_type == CommandType.SET_EXPOSURE:
            if "exposure_compensation" not in params:
                raise CapabilityViolationError("set_exposure requires 'exposure_compensation'")
            ev = params["exposure_compensation"]
            if not isinstance(ev, int) or isinstance(ev, bool):
                raise CapabilityViolationError("exposure_compensation must be an integer index")
            if ev < active_cam.exposure_compensation_min or ev > active_cam.exposure_compensation_max:
                raise CapabilityViolationError(
                    f"exposure_compensation={ev} out of supported range "
                    f"[{active_cam.exposure_compensation_min}, {active_cam.exposure_compensation_max}]"
                )

        elif command_type == CommandType.SET_ZOOM:
            if "zoom_ratio" not in params:
                raise CapabilityViolationError("set_zoom requires 'zoom_ratio'")
            zoom = params["zoom_ratio"]
            if not isinstance(zoom, (int, float)) or isinstance(zoom, bool):
                raise CapabilityViolationError("zoom_ratio must be numeric")
            if zoom < active_cam.zoom_ratio_min or zoom > active_cam.zoom_ratio_max:
                raise CapabilityViolationError(
                    f"zoom_ratio={zoom} out of supported range "
                    f"[{active_cam.zoom_ratio_min}, {active_cam.zoom_ratio_max}]"
                )

        elif command_type == CommandType.SET_TORCH:
            if "enabled" not in params or not isinstance(params["enabled"], bool):
                raise CapabilityViolationError("set_torch requires boolean 'enabled'")
            if params["enabled"] and not active_cam.supports_torch:
                raise CapabilityViolationError(
                    f"Camera '{active_cam.camera_id}' does not support torch"
                )

        elif command_type == CommandType.TRIGGER_AUTOFOCUS:
            if not active_cam.supports_autofocus:
                raise CapabilityViolationError(
                    f"Camera '{active_cam.camera_id}' does not support autofocus"
                )
            x = params.get("x", 0.5)
            y = params.get("y", 0.5)
            if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                raise CapabilityViolationError("Autofocus coordinates x and y must be numeric")
            if not (0.0 <= float(x) <= 1.0 and 0.0 <= float(y) <= 1.0):
                raise CapabilityViolationError("Autofocus coordinates x, y must be in [0.0, 1.0]")

        elif command_type == CommandType.SELECT_CAMERA:
            cam_id = params.get("camera_id")
            if not isinstance(cam_id, str) or capabilities.get_camera(cam_id) is None:
                supported = [c.camera_id for c in capabilities.cameras]
                raise CapabilityViolationError(
                    f"Camera '{cam_id}' is not supported by this device. Available: {supported}"
                )
