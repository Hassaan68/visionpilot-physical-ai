"""Action decision policies: deterministic rule-based, offline mock LLM, and LiteLLM."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

from visionpilot_protocol import CameraSettings, DeviceCapabilities

from visionpilot_backend.agent.tools import build_llm_action_tool_schemas
from visionpilot_backend.config import Settings
from visionpilot_backend.domain.models import (
    CrossDeviceComparison,
    ImageQualityMetrics,
    QualityObjective,
)

logger = logging.getLogger(__name__)


@dataclass
class PlannedAction:
    tool_name: str
    arguments: dict[str, Any]
    rationale: str


@dataclass
class PlannerDecision:
    actions: list[PlannedAction] = field(default_factory=list)
    should_stop: bool = False
    stop_reason_note: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    planner_source: str = "deterministic"


def compute_deterministic_actions(
    *,
    objective: QualityObjective,
    capabilities_by_device: dict[str, DeviceCapabilities],
    settings_by_device: dict[str, CameraSettings],
    latest_metrics_by_device: dict[str, ImageQualityMetrics],
    latest_comparison: CrossDeviceComparison | None,
    tried_actions: set[str],
) -> list[PlannedAction]:
    """Pure, deterministic closed-loop camera control policy.

    Proposes capability-respecting actions strictly grounded in CV measurements.
    """
    thresholds = objective.thresholds
    target_mid = 0.5 * (thresholds.target_brightness_min + thresholds.target_brightness_max)
    actions: list[PlannedAction] = []

    for dev_id, metrics in latest_metrics_by_device.items():
        caps = capabilities_by_device.get(dev_id)
        curr = settings_by_device.get(dev_id)
        if caps is None or curr is None:
            continue
        cam = caps.get_active_camera()

        # 1. Resolve blur first if autofocus is supported and not yet locked
        if metrics.is_blurry and cam.supports_autofocus:
            af_key = f"{dev_id}:af:{curr.focus_locked}"
            if not curr.focus_locked and af_key not in tried_actions:
                actions.append(
                    PlannedAction(
                        tool_name="trigger_autofocus",
                        arguments={"device_id": dev_id, "x": 0.5, "y": 0.5},
                        rationale=(
                            f"Sharpness {metrics.sharpness_laplacian_var:.1f} < "
                            f"{thresholds.min_sharpness_laplacian:.1f}; triggering center autofocus."
                        ),
                    )
                )

        # 2. Exposure compensation adjustment for under/overexposure or clipping
        ev_delta = 0
        if metrics.brightness_mean < thresholds.target_brightness_min:
            deficit = target_mid - metrics.brightness_mean
            step = max(1, min(4, round(deficit / 22.0)))
            ev_delta = step
        elif (
            metrics.brightness_mean > thresholds.target_brightness_max
            or metrics.highlight_clipping_pct > thresholds.max_highlight_clipping_pct
        ):
            excess = max(
                metrics.brightness_mean - target_mid,
                (metrics.highlight_clipping_pct - thresholds.max_highlight_clipping_pct) * 4.0,
            )
            step = max(1, min(4, round(excess / 22.0)))
            ev_delta = -step
        elif metrics.shadow_clipping_pct > thresholds.max_shadow_clipping_pct:
            ev_delta = 1

        if ev_delta != 0:
            new_ev = max(
                cam.exposure_compensation_min,
                min(cam.exposure_compensation_max, curr.exposure_compensation + ev_delta),
            )
            ev_key = f"{dev_id}:ev:{new_ev}"
            if new_ev != curr.exposure_compensation and ev_key not in tried_actions:
                actions.append(
                    PlannedAction(
                        tool_name="set_exposure",
                        arguments={"device_id": dev_id, "exposure_compensation": new_ev},
                        rationale=(
                            f"Brightness={metrics.brightness_mean:.1f} (target "
                            f"[{thresholds.target_brightness_min:.0f}, {thresholds.target_brightness_max:.0f}]), "
                            f"adjusting EV {curr.exposure_compensation} -> {new_ev}."
                        ),
                    )
                )
            elif (
                ev_delta > 0
                and new_ev == cam.exposure_compensation_max
                and not curr.torch_enabled
                and cam.supports_torch
                and f"{dev_id}:torch:True" not in tried_actions
            ):
                actions.append(
                    PlannedAction(
                        tool_name="set_torch",
                        arguments={"device_id": dev_id, "enabled": True},
                        rationale=(
                            f"Device {dev_id} reached max EV ({cam.exposure_compensation_max}) "
                            "while still underexposed; enabling torch illumination."
                        ),
                    )
                )

    # 3. Multi-device exposure alignment if all individual devices pass but cross-device spread fails
    if (
        not actions
        and latest_comparison is not None
        and latest_comparison.within_threshold is False
        and len(latest_metrics_by_device) >= 2
    ):
        mean_all = sum(m.brightness_mean for m in latest_metrics_by_device.values()) / len(
            latest_metrics_by_device
        )
        # Pick the device furthest from group mean brightness
        outlier_id = max(
            latest_metrics_by_device.keys(),
            key=lambda d: abs(latest_metrics_by_device[d].brightness_mean - mean_all),
        )
        m_out = latest_metrics_by_device[outlier_id]
        caps = capabilities_by_device.get(outlier_id)
        curr = settings_by_device.get(outlier_id)
        if caps and curr:
            cam = caps.get_active_camera()
            delta = 1 if m_out.brightness_mean < mean_all else -1
            new_ev = max(
                cam.exposure_compensation_min,
                min(cam.exposure_compensation_max, curr.exposure_compensation + delta),
            )
            if new_ev != curr.exposure_compensation and f"{outlier_id}:ev:{new_ev}" not in tried_actions:
                actions.append(
                    PlannedAction(
                        tool_name="set_exposure",
                        arguments={"device_id": outlier_id, "exposure_compensation": new_ev},
                        rationale=(
                            f"Aligning multi-device exposure: {outlier_id} brightness "
                            f"{m_out.brightness_mean:.1f} vs group mean {mean_all:.1f}."
                        ),
                    )
                )

    return actions


class DeterministicControllerPolicy:
    async def plan(
        self,
        *,
        objective: QualityObjective,
        capabilities_by_device: dict[str, DeviceCapabilities],
        settings_by_device: dict[str, CameraSettings],
        latest_metrics_by_device: dict[str, ImageQualityMetrics],
        latest_comparison: CrossDeviceComparison | None,
        tried_actions: set[str],
    ) -> PlannerDecision:
        actions = compute_deterministic_actions(
            objective=objective,
            capabilities_by_device=capabilities_by_device,
            settings_by_device=settings_by_device,
            latest_metrics_by_device=latest_metrics_by_device,
            latest_comparison=latest_comparison,
            tried_actions=tried_actions,
        )
        if not actions:
            return PlannerDecision(
                should_stop=True,
                stop_reason_note="No remaining untried hardware actions within device capabilities.",
                planner_source="deterministic_controller",
            )
        return PlannerDecision(actions=actions, planner_source="deterministic_controller")


class MockLLMPlanner:
    """Offline deterministic LLM simulator for CI and local simulation without API keys."""

    async def plan(
        self,
        *,
        objective: QualityObjective,
        capabilities_by_device: dict[str, DeviceCapabilities],
        settings_by_device: dict[str, CameraSettings],
        latest_metrics_by_device: dict[str, ImageQualityMetrics],
        latest_comparison: CrossDeviceComparison | None,
        tried_actions: set[str],
    ) -> PlannerDecision:
        actions = compute_deterministic_actions(
            objective=objective,
            capabilities_by_device=capabilities_by_device,
            settings_by_device=settings_by_device,
            latest_metrics_by_device=latest_metrics_by_device,
            latest_comparison=latest_comparison,
            tried_actions=tried_actions,
        )
        # Estimate realistic prompt/completion token counts with zero cost for mock mode
        prompt_tokens = 240 + 85 * len(latest_metrics_by_device)
        completion_tokens = 45 * max(1, len(actions))
        if not actions:
            return PlannerDecision(
                should_stop=True,
                stop_reason_note="Mock LLM planner determined no feasible camera adjustments remain.",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated_cost_usd=0.0,
                planner_source="mock_llm",
            )
        return PlannerDecision(
            actions=actions,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=0.0,
            planner_source="mock_llm",
        )


class LiteLLMPlanner:
    """Configurable LiteLLM tool-calling planner grounded strictly in CV telemetry."""

    SYSTEM_PROMPT = (
        "You are VisionPilot, a Physical AI camera calibration agent. "
        "You receive verified computer vision quality metrics and exact device hardware capabilities. "
        "Select one or more valid tool calls to move each failing camera toward the target quality thresholds. "
        "Rules: "
        "1. NEVER invent measurements or request values outside reported device capability bounds. "
        "2. Do not call set_torch if supports_torch is false. "
        "3. Do not call trigger_autofocus if supports_autofocus is false. "
        "4. If no valid action can improve image quality, call stop_optimization."
    )

    def __init__(self, settings: Settings, model_override: str | None = None) -> None:
        self._settings = settings
        self._model = model_override or settings.llm_model

    async def plan(
        self,
        *,
        objective: QualityObjective,
        capabilities_by_device: dict[str, DeviceCapabilities],
        settings_by_device: dict[str, CameraSettings],
        latest_metrics_by_device: dict[str, ImageQualityMetrics],
        latest_comparison: CrossDeviceComparison | None,
        tried_actions: set[str],
    ) -> PlannerDecision:
        state_payload = {
            "objective": objective.model_dump(mode="json"),
            "devices": {
                dev_id: {
                    "active_capabilities": capabilities_by_device[dev_id]
                    .get_active_camera()
                    .model_dump(mode="json"),
                    "current_settings": settings_by_device[dev_id].model_dump(mode="json"),
                    "latest_metrics": latest_metrics_by_device[dev_id].model_dump(mode="json"),
                }
                for dev_id in latest_metrics_by_device
                if dev_id in capabilities_by_device and dev_id in settings_by_device
            },
            "cross_device_comparison": (
                latest_comparison.model_dump(mode="json") if latest_comparison else None
            ),
            "previously_tried_actions": sorted(tried_actions),
        }

        os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
        import litellm

        response = await litellm.acompletion(
            model=self._model,
            temperature=self._settings.llm_temperature,
            messages=[
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(state_payload)},
            ],
            tools=build_llm_action_tool_schemas(),
            tool_choice="auto",
        )

        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        try:
            cost = float(litellm.completion_cost(completion_response=response))
        except Exception:
            cost = 0.0

        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        actions: list[PlannedAction] = []
        for tc in tool_calls:
            fn = tc.function
            name = fn.name
            try:
                args = json.loads(fn.arguments) if isinstance(fn.arguments, str) else dict(fn.arguments)
            except Exception:
                continue
            if name == "stop_optimization":
                return PlannerDecision(
                    should_stop=True,
                    stop_reason_note=str(args.get("reason", "LLM requested stop")),
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=cost,
                    planner_source=f"litellm:{self._model}",
                )
            if name in {"set_exposure", "trigger_autofocus", "set_zoom", "set_torch"}:
                actions.append(
                    PlannedAction(
                        tool_name=name,
                        arguments=args,
                        rationale=f"LiteLLM ({self._model}) selected {name}",
                    )
                )

        if not actions:
            return PlannerDecision(
                should_stop=True,
                stop_reason_note="LLM returned no valid corrective tool calls.",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated_cost_usd=cost,
                planner_source=f"litellm:{self._model}",
            )

        return PlannerDecision(
            actions=actions,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=cost,
            planner_source=f"litellm:{self._model}",
        )
