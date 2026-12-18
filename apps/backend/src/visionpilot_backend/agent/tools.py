"""Typed, verified tool definitions for VisionPilot LangGraph agent and controllers."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field
from visionpilot_protocol import CommandType

from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer
from visionpilot_backend.devices.service import DeviceService
from visionpilot_backend.domain.models import (
    CaptureRecord,
    CommandExecutionRecord,
    CoordinatedCaptureResult,
    CrossDeviceComparison,
    DeviceRecord,
    ExperimentSummary,
    ImageQualityMetrics,
    QualityObjective,
    TraceEvent,
)
from visionpilot_backend.persistence.database import VisionPilotDatabase

TraceCallback = Callable[[TraceEvent], Awaitable[None]]


# --- Pydantic input schemas for all 11 typed tools ---


class DiscoverDevicesInput(BaseModel):
    connected_only: bool = True


class GetDeviceCapabilitiesInput(BaseModel):
    device_id: str


class CaptureImageInput(BaseModel):
    device_id: str


class SetExposureInput(BaseModel):
    device_id: str
    exposure_compensation: int = Field(ge=-64, le=64)


class TriggerAutofocusInput(BaseModel):
    device_id: str
    x: float = Field(default=0.5, ge=0.0, le=1.0)
    y: float = Field(default=0.5, ge=0.0, le=1.0)


class SetZoomInput(BaseModel):
    device_id: str
    zoom_ratio: float = Field(gt=0.0)


class SetTorchInput(BaseModel):
    device_id: str
    enabled: bool


class EvaluateImageQualityInput(BaseModel):
    capture_id: str


class CompareDeviceImagesInput(BaseModel):
    capture_ids: list[str] = Field(min_length=2)


class CaptureMultipleDevicesInput(BaseModel):
    device_ids: list[str] = Field(min_length=1)


class GenerateExperimentReportInput(BaseModel):
    experiment_id: str


def build_llm_action_tool_schemas() -> list[dict[str, Any]]:
    """OpenAI/LiteLLM function-calling tool schemas for camera corrective actions."""
    return [
        {
            "type": "function",
            "function": {
                "name": "set_exposure",
                "description": (
                    "Adjust a device's exposure compensation index within its reported "
                    "[exposure_compensation_min, exposure_compensation_max] capability range."
                ),
                "parameters": SetExposureInput.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "trigger_autofocus",
                "description": (
                    "Trigger autofocus and metering at normalized coordinates (x, y) in [0, 1] "
                    "when the device supports autofocus."
                ),
                "parameters": TriggerAutofocusInput.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "set_zoom",
                "description": (
                    "Adjust a device's zoom ratio within its reported "
                    "[zoom_ratio_min, zoom_ratio_max] capability range."
                ),
                "parameters": SetZoomInput.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "set_torch",
                "description": "Enable or disable camera torch/flash when supports_torch is true.",
                "parameters": SetTorchInput.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "stop_optimization",
                "description": "Stop optimization when no further beneficial hardware action exists.",
                "parameters": {
                    "type": "object",
                    "properties": {"reason": {"type": "string"}},
                    "required": ["reason"],
                },
            },
        },
    ]


class VisionPilotToolkit:
    """Executes all 11 VisionPilot tools against verified backend services."""

    TOOL_NAMES: tuple[str, ...] = (
        "discover_devices",
        "get_device_capabilities",
        "capture_image",
        "set_exposure",
        "trigger_autofocus",
        "set_zoom",
        "set_torch",
        "evaluate_image_quality",
        "compare_device_images",
        "capture_multiple_devices",
        "generate_experiment_report",
    )

    def __init__(
        self,
        *,
        device_service: DeviceService,
        analyzer: ImageQualityAnalyzer,
        db: VisionPilotDatabase,
        experiment_id: str,
        objective: QualityObjective,
        on_trace: TraceCallback | None = None,
    ) -> None:
        self._devices = device_service
        self._analyzer = analyzer
        self._db = db
        self._experiment_id = experiment_id
        self._objective = objective
        self._on_trace = on_trace

    async def _record_trace(
        self,
        *,
        iteration: int,
        event_type: str,
        tool_name: str,
        summary: str,
        device_id: str | None = None,
        details: dict[str, Any] | None = None,
        latency_ms: float | None = None,
    ) -> TraceEvent:
        ev = TraceEvent(
            experiment_id=self._experiment_id,
            iteration=iteration,
            event_type=event_type,
            tool_name=tool_name,
            device_id=device_id,
            summary=summary,
            details=details or {},
            latency_ms=round(latency_ms, 2) if latency_ms is not None else None,
        )
        await self._db.append_trace_event(ev)
        if self._on_trace is not None:
            await self._on_trace(ev)
        return ev

    async def discover_devices(
        self, *, iteration: int = 0, connected_only: bool = True
    ) -> list[DeviceRecord]:
        t0 = time.monotonic()
        devices = self._devices.list_devices(connected_only=connected_only)
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="discover_devices",
            summary=f"Discovered {len(devices)} device(s)",
            details={"device_ids": [d.device_id for d in devices]},
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return devices

    async def get_device_capabilities(
        self, device_id: str, *, iteration: int = 0
    ) -> DeviceRecord:
        t0 = time.monotonic()
        await self._devices.refresh_capabilities(device_id)
        device = self._devices.get_device(device_id)
        active = device.capabilities.get_active_camera()
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="get_device_capabilities",
            device_id=device_id,
            summary=(
                f"Capabilities for {device_id}: EV [{active.exposure_compensation_min}, "
                f"{active.exposure_compensation_max}], zoom [{active.zoom_ratio_min}, "
                f"{active.zoom_ratio_max}], AF={active.supports_autofocus}, "
                f"torch={active.supports_torch}"
            ),
            details={"active_camera": active.model_dump(mode="json")},
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return device

    async def capture_image(
        self, device_id: str, *, iteration: int = 0
    ) -> CaptureRecord:
        t0 = time.monotonic()
        capture = await self._devices.capture_image(
            device_id, experiment_id=self._experiment_id, iteration=iteration
        )
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="capture_image",
            device_id=device_id,
            summary=f"Captured {capture.width}x{capture.height} frame ({capture.capture_id[:8]})",
            details={
                "capture_id": capture.capture_id,
                "is_simulated": capture.is_simulated,
                "settings": capture.camera_settings.model_dump(mode="json"),
            },
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return capture

    async def capture_multiple_devices(
        self, device_ids: list[str], *, iteration: int = 0
    ) -> CoordinatedCaptureResult:
        t0 = time.monotonic()
        result = await self._devices.capture_multiple_devices(
            device_ids, experiment_id=self._experiment_id, iteration=iteration
        )
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="capture_multiple_devices",
            summary=(
                f"Coordinated capture: {len(result.captures)}/{len(device_ids)} succeeded "
                f"(sync uncertainty={result.sync_uncertainty_ms}ms)"
            ),
            details={
                "capture_ids": [c.capture_id for c in result.captures],
                "failed_devices": result.failed_devices,
                "sync_uncertainty_ms": result.sync_uncertainty_ms,
                "sync_method_note": result.sync_method_note,
            },
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return result

    async def set_exposure(
        self, device_id: str, exposure_compensation: int, *, iteration: int = 0
    ) -> CommandExecutionRecord:
        t0 = time.monotonic()
        rec = await self._devices.send_command(
            device_id,
            CommandType.SET_EXPOSURE,
            {"exposure_compensation": exposure_compensation},
        )
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="set_exposure",
            device_id=device_id,
            summary=f"Set exposure compensation to {exposure_compensation} on {device_id}",
            details={
                "command_id": rec.command_id,
                "status": rec.status.value,
                "applied_settings": (
                    rec.applied_settings.model_dump(mode="json") if rec.applied_settings else None
                ),
            },
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return rec

    async def trigger_autofocus(
        self, device_id: str, x: float = 0.5, y: float = 0.5, *, iteration: int = 0
    ) -> CommandExecutionRecord:
        t0 = time.monotonic()
        rec = await self._devices.send_command(
            device_id,
            CommandType.TRIGGER_AUTOFOCUS,
            {"x": x, "y": y},
        )
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="trigger_autofocus",
            device_id=device_id,
            summary=f"Triggered autofocus at ({x:.2f}, {y:.2f}) on {device_id}",
            details={"command_id": rec.command_id, "status": rec.status.value},
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return rec

    async def set_zoom(
        self, device_id: str, zoom_ratio: float, *, iteration: int = 0
    ) -> CommandExecutionRecord:
        t0 = time.monotonic()
        rec = await self._devices.send_command(
            device_id,
            CommandType.SET_ZOOM,
            {"zoom_ratio": zoom_ratio},
        )
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="set_zoom",
            device_id=device_id,
            summary=f"Set zoom ratio to {zoom_ratio:.2f}x on {device_id}",
            details={"command_id": rec.command_id, "status": rec.status.value},
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return rec

    async def set_torch(
        self, device_id: str, enabled: bool, *, iteration: int = 0
    ) -> CommandExecutionRecord:
        t0 = time.monotonic()
        rec = await self._devices.send_command(
            device_id,
            CommandType.SET_TORCH,
            {"enabled": enabled},
        )
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="set_torch",
            device_id=device_id,
            summary=f"Set torch={'ON' if enabled else 'OFF'} on {device_id}",
            details={"command_id": rec.command_id, "status": rec.status.value},
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return rec

    async def evaluate_image_quality(
        self, capture: CaptureRecord, *, iteration: int = 0
    ) -> ImageQualityMetrics:
        t0 = time.monotonic()
        metrics = self._analyzer.evaluate_capture(capture, self._objective)
        capture.quality_metrics = metrics
        await self._db.save_capture(capture)
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="evaluate_image_quality",
            device_id=capture.device_id,
            summary=(
                f"Quality ({capture.device_id}): sharpness={metrics.sharpness_laplacian_var:.1f}, "
                f"brightness={metrics.brightness_mean:.1f}, clip_hi={metrics.highlight_clipping_pct:.1f}%, "
                f"noise={metrics.noise_estimate_immerkaer:.2f}, pass={metrics.meets_objective}"
            ),
            details=metrics.model_dump(mode="json"),
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return metrics

    async def compare_device_images(
        self, captures: list[CaptureRecord], *, iteration: int = 0
    ) -> CrossDeviceComparison:
        t0 = time.monotonic()
        comparison = self._analyzer.compare_captures(captures, objective=self._objective)
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="compare_device_images",
            summary=(
                f"Relative cross-device consistency: max ΔE00={comparison.max_delta_e_ciede2000:.2f}, "
                f"brightness spread={comparison.max_brightness_spread:.1f}, "
                f"within_threshold={comparison.within_threshold}"
            ),
            details=comparison.model_dump(mode="json"),
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return comparison

    async def generate_experiment_report(
        self,
        summary: ExperimentSummary,
        captures: list[CaptureRecord],
        comparisons: list[CrossDeviceComparison],
        *,
        iteration: int = 0,
    ) -> str:
        t0 = time.monotonic()
        mode_banner = (
            "SIMULATION MODE (Simulated Camera Adapter — NOT Physical Hardware Validation)"
            if summary.is_simulated
            else "PHYSICAL DEVICE MODE (Android CameraX Hardware)"
        )
        lines: list[str] = [
            f"# VisionPilot Experiment Report: {summary.name}",
            "",
            f"> **Execution Mode**: {mode_banner}",
            f"> **Experiment ID**: `{summary.experiment_id}`",
            f"> **Controller**: `{summary.controller_type.value}`",
            f"> **Status**: `{summary.status.value}` | **Objective Achieved**: `{summary.objective_achieved}`",
            f"> **Stop Reason**: `{summary.stop_reason.value if summary.stop_reason else 'n/a'}`",
            "",
            "## Summary Telemetry",
            "",
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| Devices | {', '.join(summary.device_ids)} |",
            f"| Iterations Completed | {summary.iterations_completed} / {summary.max_iterations} |",
            f"| Total Captures | {summary.total_captures} |",
            f"| Corrective Actions | {summary.total_actions} |",
            f"| Tool Failures | {summary.tool_failures} |",
            f"| Total Duration | {summary.total_duration_ms:.1f} ms |",
            f"| LLM Tokens (prompt / completion) | {summary.total_prompt_tokens} / {summary.total_completion_tokens} |",
            f"| Estimated LLM Cost (USD) | ${summary.estimated_cost_usd:.6f} |",
            "",
            "## Camera Settings Before vs. After Optimization",
            "",
            "| Device | Initial EV | Final EV | Initial Zoom | Final Zoom | Initial Torch | Final Torch | Focus Locked |",
            "| :--- | ---: | ---: | ---: | ---: | :---: | :---: | :---: |",
        ]
        for dev_id in summary.device_ids:
            init_s = summary.initial_settings_by_device.get(dev_id)
            fin_s = summary.final_settings_by_device.get(dev_id)
            lines.append(
                f"| `{dev_id}` | "
                f"{init_s.exposure_compensation if init_s else 'n/a'} | "
                f"{fin_s.exposure_compensation if fin_s else 'n/a'} | "
                f"{f'{init_s.zoom_ratio:.2f}x' if init_s else 'n/a'} | "
                f"{f'{fin_s.zoom_ratio:.2f}x' if fin_s else 'n/a'} | "
                f"{'ON' if (init_s and init_s.torch_enabled) else 'OFF'} | "
                f"{'ON' if (fin_s and fin_s.torch_enabled) else 'OFF'} | "
                f"{'Yes' if (fin_s and fin_s.focus_locked) else 'No'} |"
            )

        lines.extend(
            [
                "",
                "## Capture Quality Progression",
                "",
                "| Iter | Device | Sharpness (Lap) | Brightness | Hi Clip % | Sh Clip % | Contrast | Noise | Pass | Failing Criteria |",
                "| ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :--- |",
            ]
        )
        for cap in captures:
            m = cap.quality_metrics
            if m is None:
                continue
            lines.append(
                f"| {cap.iteration} | `{cap.device_id}` | {m.sharpness_laplacian_var:.1f} | "
                f"{m.brightness_mean:.1f} | {m.highlight_clipping_pct:.2f}% | "
                f"{m.shadow_clipping_pct:.2f}% | {m.contrast_rms:.1f} | "
                f"{m.noise_estimate_immerkaer:.2f} | {'PASS' if m.meets_objective else 'FAIL'} | "
                f"{'; '.join(m.failing_criteria) if m.failing_criteria else 'None'} |"
            )

        if comparisons:
            latest_cmp = comparisons[-1]
            lines.extend(
                [
                    "",
                    "## Cross-Device Relative Consistency",
                    "",
                    f"> {latest_cmp.calibration_disclaimer}",
                    "",
                    f"- **Max Pairwise ΔE00 (Relative)**: {latest_cmp.max_delta_e_ciede2000:.3f}",
                    f"- **Mean Pairwise ΔE00 (Relative)**: {latest_cmp.mean_delta_e_ciede2000:.3f}",
                    f"- **Max Brightness Spread**: {latest_cmp.max_brightness_spread:.2f}",
                    f"- **Within Objective Threshold**: {latest_cmp.within_threshold}",
                ]
            )

        report_md = "\n".join(lines) + "\n"
        await self._record_trace(
            iteration=iteration,
            event_type="tool_result",
            tool_name="generate_experiment_report",
            summary=f"Generated Markdown experiment report ({len(report_md)} bytes)",
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
        return report_md
