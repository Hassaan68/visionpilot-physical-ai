"""Typed Pydantic v2 models for VisionPilot device protocol v1.0.0."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

PROTOCOL_VERSION = "1.0.0"


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class MessageType(StrEnum):
    DEVICE_REGISTER = "device.register"
    DEVICE_REGISTERED = "device.registered"
    DEVICE_HEARTBEAT = "device.heartbeat"
    DEVICE_HEARTBEAT_ACK = "device.heartbeat_ack"
    COMMAND_REQUEST = "command.request"
    COMMAND_ACK = "command.ack"
    CAPTURE_RESULT = "capture.result"
    PREVIEW_FRAME = "preview.frame"
    ERROR = "error"


class DevicePlatform(StrEnum):
    ANDROID = "android"
    SIMULATOR = "simulator"


class LensFacing(StrEnum):
    BACK = "back"
    FRONT = "front"
    EXTERNAL = "external"


class CommandType(StrEnum):
    CAPTURE_IMAGE = "capture_image"
    SET_EXPOSURE = "set_exposure"
    TRIGGER_AUTOFOCUS = "trigger_autofocus"
    SET_ZOOM = "set_zoom"
    SET_TORCH = "set_torch"
    SELECT_CAMERA = "select_camera"
    GET_CAPABILITIES = "get_capabilities"


class CommandStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"
    REJECTED = "rejected"
    TIMEOUT = "timeout"


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(ge=64, le=16384)
    height: int = Field(ge=64, le=16384)


class CameraLensCapability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_id: str = Field(min_length=1, max_length=64)
    lens_facing: LensFacing
    exposure_compensation_min: int = Field(ge=-64, le=0)
    exposure_compensation_max: int = Field(ge=0, le=64)
    exposure_compensation_step: float = Field(gt=0.0, le=4.0)
    zoom_ratio_min: float = Field(gt=0.0)
    zoom_ratio_max: float = Field(gt=0.0)
    supports_autofocus: bool
    supports_torch: bool
    supported_resolutions: list[Resolution] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ranges(self) -> CameraLensCapability:
        if self.exposure_compensation_min > self.exposure_compensation_max:
            raise ValueError("exposure_compensation_min must be <= exposure_compensation_max")
        if self.zoom_ratio_min > self.zoom_ratio_max:
            raise ValueError("zoom_ratio_min must be <= zoom_ratio_max")
        return self


class DeviceCapabilities(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_camera_id: str = Field(min_length=1, max_length=64)
    cameras: list[CameraLensCapability] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_active_camera(self) -> DeviceCapabilities:
        camera_ids = {cam.camera_id for cam in self.cameras}
        if self.active_camera_id not in camera_ids:
            raise ValueError(
                f"active_camera_id '{self.active_camera_id}' must exist in cameras list"
            )
        return self

    def get_active_camera(self) -> CameraLensCapability:
        for cam in self.cameras:
            if cam.camera_id == self.active_camera_id:
                return cam
        raise ValueError(f"Active camera '{self.active_camera_id}' not found")

    def get_camera(self, camera_id: str) -> CameraLensCapability | None:
        for cam in self.cameras:
            if cam.camera_id == camera_id:
                return cam
        return None


class CameraSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_id: str = Field(min_length=1, max_length=64)
    exposure_compensation: int = 0
    zoom_ratio: float = Field(default=1.0, gt=0.0)
    torch_enabled: bool = False
    focus_point_x: float = Field(default=0.5, ge=0.0, le=1.0)
    focus_point_y: float = Field(default=0.5, ge=0.0, le=1.0)
    focus_locked: bool = False


class DeviceRegisterPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=128)
    device_name: str = Field(min_length=1, max_length=128)
    platform: DevicePlatform
    is_simulated: bool
    app_version: str = Field(min_length=1, max_length=64)
    pairing_token: str = Field(min_length=4, max_length=256)
    capabilities: DeviceCapabilities
    current_settings: CameraSettings
    simulation_scenario: str | None = None

    @model_validator(mode="after")
    def validate_platform_simulation_flag(self) -> DeviceRegisterPayload:
        if self.platform == DevicePlatform.SIMULATOR and not self.is_simulated:
            raise ValueError("Simulator platform devices must set is_simulated=True")
        if self.platform == DevicePlatform.ANDROID and self.is_simulated:
            raise ValueError("Android physical devices cannot set is_simulated=True")
        return self


class DeviceRegisteredPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str
    session_id: str
    heartbeat_interval_sec: int = Field(default=10, ge=2, le=120)
    accepted: bool
    reason: str | None = None


class DeviceHeartbeatPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=128)
    battery_pct: int | None = Field(default=None, ge=0, le=100)
    thermal_status: str | None = Field(default=None, max_length=64)
    active_camera_id: str = Field(min_length=1, max_length=64)
    current_settings: CameraSettings


class DeviceHeartbeatAckPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_timestamp_utc: datetime = Field(default_factory=utc_now)


class CommandRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    idempotency_key: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    command_type: CommandType
    params: dict[str, Any] = Field(default_factory=dict)
    timeout_ms: int = Field(default=10000, ge=500, le=60000)
    issued_at_utc: datetime = Field(default_factory=utc_now)


class CommandAckPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(min_length=1, max_length=128)
    status: CommandStatus
    error_code: str | None = None
    error_message: str | None = None
    applied_settings: CameraSettings | None = None
    capabilities: DeviceCapabilities | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    executed_at_utc: datetime = Field(default_factory=utc_now)
    duration_ms: float = Field(ge=0.0)


class CaptureResultPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(min_length=1, max_length=128)
    capture_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    device_id: str = Field(min_length=1, max_length=128)
    is_simulated: bool
    mime_type: str = Field(pattern=r"^image/(jpeg|png)$")
    width: int = Field(ge=64, le=16384)
    height: int = Field(ge=64, le=16384)
    image_base64: str = Field(min_length=16)
    sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    camera_settings: CameraSettings
    metadata: dict[str, Any] = Field(default_factory=dict)
    captured_at_device_utc: datetime = Field(default_factory=utc_now)


class PreviewFramePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=128)
    width: int = Field(ge=64, le=1920)
    height: int = Field(ge=64, le=1920)
    mime_type: str = Field(default="image/jpeg", pattern=r"^image/jpeg$")
    image_base64: str = Field(min_length=16)
    captured_at_device_utc: datetime = Field(default_factory=utc_now)


class ErrorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=1024)
    related_message_id: str | None = None


class ProtocolEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol_version: str = Field(default=PROTOCOL_VERSION, pattern=r"^1\.0\.0$")
    message_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    message_type: MessageType
    timestamp_utc: datetime = Field(default_factory=utc_now)
    payload: dict[str, Any]

    @classmethod
    def wrap(cls, message_type: MessageType, payload_model: BaseModel) -> ProtocolEnvelope:
        return cls(
            protocol_version=PROTOCOL_VERSION,
            message_type=message_type,
            payload=payload_model.model_dump(mode="json"),
        )
