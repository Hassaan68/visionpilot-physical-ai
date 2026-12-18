"""Pure domain models for VisionPilot."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from visionpilot_protocol import (
    CameraSettings,
    CommandStatus,
    CommandType,
    DeviceCapabilities,
    DevicePlatform,
    utc_now,
)


class DeviceConnectionState(StrEnum):
    CONNECTED = "connected"
    STALE = "stale"
    DISCONNECTED = "disconnected"


class ExecutionMode(StrEnum):
    SIMULATION = "simulation"
    PHYSICAL = "physical"
    MIXED = "mixed"


class ControllerType(StrEnum):
    STANDARD_CAPTURE = "standard_capture"
    DETERMINISTIC_CONTROLLER = "deterministic_controller"
    LANGGRAPH_AGENT = "langgraph_agent"


class ExperimentStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StopReason(StrEnum):
    OBJECTIVE_MET = "objective_met"
    MAX_ITERATIONS_REACHED = "max_iterations_reached"
    CANCELLED = "cancelled"
    NO_FEASIBLE_ACTION = "no_feasible_action"
    DEVICE_ERROR_LIMIT = "device_error_limit"
    BASELINE_SINGLE_CAPTURE = "baseline_single_capture"
    NO_DEVICES_AVAILABLE = "no_devices_available"


class QualityThresholds(BaseModel):
    """Configurable, task-specific quality thresholds."""

    model_config = ConfigDict(extra="forbid")

    min_sharpness_laplacian: float = Field(default=120.0, ge=0.0)
    target_brightness_min: float = Field(default=95.0, ge=0.0, le=255.0)
    target_brightness_max: float = Field(default=165.0, ge=0.0, le=255.0)
    max_highlight_clipping_pct: float = Field(default=5.0, ge=0.0, le=100.0)
    max_shadow_clipping_pct: float = Field(default=8.0, ge=0.0, le=100.0)
    min_contrast_rms: float = Field(default=35.0, ge=0.0, le=128.0)
    max_noise_estimate: float = Field(default=12.0, ge=0.0, le=100.0)
    max_cross_device_delta_e: float | None = Field(default=8.0, ge=0.0, le=100.0)
    max_reference_ciede2000: float | None = Field(default=None, ge=0.0, le=100.0)

    @model_validator(mode="after")
    def check_brightness_range(self) -> QualityThresholds:
        if self.target_brightness_min >= self.target_brightness_max:
            raise ValueError("target_brightness_min must be < target_brightness_max")
        return self


class ReferenceColorPatch(BaseModel):
    """Explicit color reference patch in CIE L*a*b* space (D65/2deg).

    Only valid for CIEDE2000 computation when explicitly supplied along with
    ROI coordinates and certification status. Home-printed charts MUST set
    is_certified_reference=False.
    """

    model_config = ConfigDict(extra="forbid")

    patch_name: str = Field(min_length=1, max_length=64)
    roi_x_norm: float = Field(ge=0.0, le=1.0)
    roi_y_norm: float = Field(ge=0.0, le=1.0)
    roi_w_norm: float = Field(gt=0.0, le=1.0)
    roi_h_norm: float = Field(gt=0.0, le=1.0)
    reference_l: float = Field(ge=0.0, le=100.0)
    reference_a: float = Field(ge=-128.0, le=127.0)
    reference_b: float = Field(ge=-128.0, le=127.0)
    is_certified_reference: bool = False
    reference_source_note: str = "Uncertified reference target"


class QualityObjective(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset_name: str = "general_calibration"
    description: str = "Achieve sharp, balanced exposure with low clipping and controlled noise."
    thresholds: QualityThresholds = Field(default_factory=QualityThresholds)
    reference_patches: list[ReferenceColorPatch] | None = None


class DeviceRecord(BaseModel):
    device_id: str
    device_name: str
    platform: DevicePlatform
    is_simulated: bool
    app_version: str
    session_id: str
    connection_state: DeviceConnectionState = DeviceConnectionState.CONNECTED
    capabilities: DeviceCapabilities
    current_settings: CameraSettings
    battery_pct: int | None = None
    thermal_status: str | None = None
    simulation_scenario: str | None = None
    connected_at_utc: datetime = Field(default_factory=utc_now)
    last_heartbeat_utc: datetime = Field(default_factory=utc_now)
    latest_capture_id: str | None = None
    latest_preview_at_utc: datetime | None = None


class ImageQualityMetrics(BaseModel):
    """Deterministic computer vision metrics for a single captured frame."""

    capture_id: str
    device_id: str
    is_simulated: bool
    width: int
    height: int
    # Sharpness & blur
    sharpness_laplacian_var: float
    tenengrad_energy: float
    fft_high_freq_ratio: float
    is_blurry: bool
    # Exposure & brightness
    brightness_mean: float
    brightness_median: float
    brightness_p5: float
    brightness_p95: float
    histogram_skewness: float
    # Clipping
    highlight_clipping_pct: float
    shadow_clipping_pct: float
    # Contrast & noise
    contrast_rms: float
    dynamic_range_p95_p5: float
    noise_estimate_immerkaer: float
    # Colour statistics (relative, uncalibrated sRGB -> CIE Lab assumption)
    mean_rgb: tuple[float, float, float]
    mean_lab: tuple[float, float, float]
    # Reference CIEDE2000 (ONLY populated when explicit ReferenceColorPatch list is provided)
    reference_ciede2000_mean: float | None = None
    reference_ciede2000_max: float | None = None
    reference_patch_errors: dict[str, float] | None = None
    reference_is_certified: bool | None = None
    reference_warning: str | None = None
    # Objective pass/fail evaluation
    meets_objective: bool
    failing_criteria: list[str] = Field(default_factory=list)
    evaluated_at_utc: datetime = Field(default_factory=utc_now)


class CrossDevicePairComparison(BaseModel):
    device_a: str
    device_b: str
    capture_a: str
    capture_b: str
    mean_delta_e_ciede2000: float
    brightness_diff: float
    contrast_diff: float
    sharpness_ratio: float
    wb_rgb_ratio_diff: tuple[float, float, float]


class CrossDeviceComparison(BaseModel):
    """Relative colour and exposure consistency across multiple devices.

    Explicitly distinguishes relative consistency from absolute colour calibration.
    """

    comparison_id: str = Field(default_factory=lambda: str(uuid4()))
    is_relative_consistency: bool = True
    calibration_disclaimer: str = (
        "Relative cross-device consistency metric only; does not constitute "
        "absolute radiometric or certified colour calibration."
    )
    is_simulated: bool
    device_ids: list[str]
    capture_ids: list[str]
    pairs: list[CrossDevicePairComparison]
    max_delta_e_ciede2000: float
    mean_delta_e_ciede2000: float
    max_brightness_spread: float
    within_threshold: bool | None = None
    threshold_delta_e: float | None = None
    compared_at_utc: datetime = Field(default_factory=utc_now)


class CaptureRecord(BaseModel):
    capture_id: str
    experiment_id: str | None = None
    iteration: int = 0
    command_id: str
    device_id: str
    is_simulated: bool
    mime_type: str
    width: int
    height: int
    file_path: str
    image_url: str
    sha256: str
    size_bytes: int
    camera_settings: CameraSettings
    captured_at_device_utc: datetime
    received_at_server_utc: datetime = Field(default_factory=utc_now)
    quality_metrics: ImageQualityMetrics | None = None


class CoordinatedCaptureResult(BaseModel):
    batch_id: str = Field(default_factory=lambda: str(uuid4()))
    requested_device_ids: list[str]
    captures: list[CaptureRecord]
    failed_devices: dict[str, str] = Field(default_factory=dict)
    dispatch_started_utc: datetime
    dispatch_completed_utc: datetime
    device_timestamp_spread_ms: float | None = None
    server_receipt_spread_ms: float | None = None
    sync_uncertainty_ms: float | None = None
    sync_method_note: str = (
        "Software-coordinated asynchronous WebSocket dispatch. Timestamps reflect "
        "device clock and network receipt spread; hardware genlock synchronization "
        "is not claimed."
    )


class CommandExecutionRecord(BaseModel):
    command_id: str
    device_id: str
    command_type: CommandType
    params: dict[str, Any] = Field(default_factory=dict)
    status: CommandStatus
    error_code: str | None = None
    error_message: str | None = None
    applied_settings: CameraSettings | None = None
    duration_ms: float
    issued_at_utc: datetime
    completed_at_utc: datetime = Field(default_factory=utc_now)


class TraceEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    experiment_id: str
    iteration: int
    event_type: str
    tool_name: str | None = None
    device_id: str | None = None
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float | None = None
    timestamp_utc: datetime = Field(default_factory=utc_now)


class ExperimentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    device_ids: list[str] = Field(min_length=1)
    controller_type: ControllerType = ControllerType.LANGGRAPH_AGENT
    objective: QualityObjective = Field(default_factory=QualityObjective)
    max_iterations: int = Field(default=6, ge=1, le=20)
    llm_model_override: str | None = None
    notes: str | None = None


class ExperimentSummary(BaseModel):
    experiment_id: str
    name: str
    status: ExperimentStatus
    execution_mode: ExecutionMode
    is_simulated: bool
    controller_type: ControllerType
    device_ids: list[str]
    objective: QualityObjective
    max_iterations: int
    iterations_completed: int
    objective_achieved: bool
    stop_reason: StopReason | None = None
    total_captures: int = 0
    total_actions: int = 0
    tool_failures: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    total_duration_ms: float = 0.0
    initial_settings_by_device: dict[str, CameraSettings] = Field(default_factory=dict)
    final_settings_by_device: dict[str, CameraSettings] = Field(default_factory=dict)
    created_at_utc: datetime = Field(default_factory=utc_now)
    started_at_utc: datetime | None = None
    completed_at_utc: datetime | None = None
    error_message: str | None = None


class ExperimentDetail(ExperimentSummary):
    captures: list[CaptureRecord] = Field(default_factory=list)
    comparisons: list[CrossDeviceComparison] = Field(default_factory=list)
    trace_events: list[TraceEvent] = Field(default_factory=list)
    report_markdown: str | None = None
