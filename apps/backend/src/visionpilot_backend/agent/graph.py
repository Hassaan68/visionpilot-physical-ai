"""LangGraph StateGraph closed-loop camera optimization runner."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from visionpilot_protocol import CameraSettings, DeviceCapabilities

from visionpilot_backend.agent.policies import (
    DeterministicControllerPolicy,
    LiteLLMPlanner,
    MockLLMPlanner,
    PlannedAction,
)
from visionpilot_backend.agent.tools import TraceCallback, VisionPilotToolkit
from visionpilot_backend.config import Settings
from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer
from visionpilot_backend.devices.service import (
    CapabilityViolationError,
    CommandExecutionError,
    DeviceDisconnectedError,
    DeviceNotFoundError,
    DeviceService,
)
from visionpilot_backend.domain.models import (
    CaptureRecord,
    ControllerType,
    CrossDeviceComparison,
    ExecutionMode,
    ExperimentConfig,
    ExperimentDetail,
    ExperimentStatus,
    ExperimentSummary,
    ImageQualityMetrics,
    StopReason,
    TraceEvent,
)
from visionpilot_backend.persistence.database import VisionPilotDatabase

logger = logging.getLogger(__name__)


class AgentGraphState(TypedDict, total=False):
    experiment_id: str
    iteration: int
    max_iterations: int
    active_device_ids: list[str]
    capabilities_by_device: dict[str, DeviceCapabilities]
    initial_settings_by_device: dict[str, CameraSettings]
    current_settings_by_device: dict[str, CameraSettings]
    captures: list[CaptureRecord]
    latest_metrics_by_device: dict[str, ImageQualityMetrics]
    comparisons: list[CrossDeviceComparison]
    planned_actions: list[PlannedAction]
    tried_actions: set[str]
    total_actions: int
    tool_failures: int
    consecutive_failures: int
    total_prompt_tokens: int
    total_completion_tokens: int
    estimated_cost_usd: float
    objective_achieved: bool
    stop_reason: StopReason | None
    report_markdown: str | None


class VisionPilotAgentRunner:
    """Executes single- or multi-device closed-loop acquisition via LangGraph StateGraph."""

    MAX_CONSECUTIVE_FAILURES = 3

    def __init__(
        self,
        *,
        settings: Settings,
        device_service: DeviceService,
        analyzer: ImageQualityAnalyzer,
        db: VisionPilotDatabase,
    ) -> None:
        self._settings = settings
        self._devices = device_service
        self._analyzer = analyzer
        self._db = db

    async def run(
        self,
        *,
        experiment_id: str,
        config: ExperimentConfig,
        cancel_event: asyncio.Event,
        on_trace: TraceCallback | None = None,
    ) -> ExperimentDetail:
        started_utc = datetime.now(UTC)
        started_mono = time.monotonic()

        toolkit = VisionPilotToolkit(
            device_service=self._devices,
            analyzer=self._analyzer,
            db=self._db,
            experiment_id=experiment_id,
            objective=config.objective,
            on_trace=on_trace,
        )

        # Determine execution mode honestly from target devices
        sim_flags: list[bool] = []
        for dev_id in config.device_ids:
            with contextlib.suppress(DeviceNotFoundError):
                sim_flags.append(self._devices.get_device(dev_id).is_simulated)
        if sim_flags and all(sim_flags):
            execution_mode = ExecutionMode.SIMULATION
            is_simulated = True
        elif sim_flags and not any(sim_flags):
            execution_mode = ExecutionMode.PHYSICAL
            is_simulated = False
        elif sim_flags:
            execution_mode = ExecutionMode.MIXED
            is_simulated = True
        else:
            execution_mode = ExecutionMode.SIMULATION
            is_simulated = True

        # Persist initial running summary
        running_summary = ExperimentSummary(
            experiment_id=experiment_id,
            name=config.name,
            status=ExperimentStatus.RUNNING,
            execution_mode=execution_mode,
            is_simulated=is_simulated,
            controller_type=config.controller_type,
            device_ids=list(config.device_ids),
            objective=config.objective,
            max_iterations=config.max_iterations,
            iterations_completed=0,
            objective_achieved=False,
            started_at_utc=started_utc,
        )
        await self._db.upsert_experiment(running_summary)

        # Select planner according to controller type and LLM configuration
        planner: DeterministicControllerPolicy | MockLLMPlanner | LiteLLMPlanner
        if config.controller_type == ControllerType.DETERMINISTIC_CONTROLLER:
            planner = DeterministicControllerPolicy()
        elif self._settings.llm_mode == "litellm":
            planner = LiteLLMPlanner(
                self._settings, model_override=config.llm_model_override
            )
        else:
            planner = MockLLMPlanner()

        async def _emit_node_trace(
            iteration: int, event_type: str, summary_text: str, details: dict[str, Any] | None = None
        ) -> None:
            ev = TraceEvent(
                experiment_id=experiment_id,
                iteration=iteration,
                event_type=event_type,
                summary=summary_text,
                details=details or {},
            )
            await self._db.append_trace_event(ev)
            if on_trace is not None:
                await on_trace(ev)

        async def discover_and_inspect(state: AgentGraphState) -> AgentGraphState:
            if cancel_event.is_set():
                return {"stop_reason": StopReason.CANCELLED}

            connected = await toolkit.discover_devices(iteration=0, connected_only=True)
            connected_ids = {d.device_id for d in connected}
            target_ids = [d for d in config.device_ids if d in connected_ids]
            if not target_ids:
                await _emit_node_trace(
                    0,
                    "stop",
                    "No requested devices are currently connected.",
                    {"requested": config.device_ids},
                )
                return {
                    "active_device_ids": [],
                    "stop_reason": StopReason.NO_DEVICES_AVAILABLE,
                }

            caps_map: dict[str, DeviceCapabilities] = {}
            init_settings: dict[str, CameraSettings] = {}
            curr_settings: dict[str, CameraSettings] = {}
            tool_failures = state.get("tool_failures", 0)

            for dev_id in target_ids:
                try:
                    dev = await toolkit.get_device_capabilities(dev_id, iteration=0)
                    caps_map[dev_id] = dev.capabilities
                    init_settings[dev_id] = dev.current_settings.model_copy(deep=True)
                    curr_settings[dev_id] = dev.current_settings.model_copy(deep=True)
                except Exception as exc:
                    tool_failures += 1
                    await _emit_node_trace(
                        0,
                        "tool_error",
                        f"Capability query failed for {dev_id}: {exc}",
                        {"device_id": dev_id, "error": str(exc)},
                    )

            valid_ids = list(caps_map.keys())
            if not valid_ids:
                return {
                    "active_device_ids": [],
                    "tool_failures": tool_failures,
                    "stop_reason": StopReason.DEVICE_ERROR_LIMIT,
                }

            return {
                "active_device_ids": valid_ids,
                "capabilities_by_device": caps_map,
                "initial_settings_by_device": init_settings,
                "current_settings_by_device": curr_settings,
                "tool_failures": tool_failures,
            }

        async def acquire_and_evaluate(state: AgentGraphState) -> AgentGraphState:
            if state.get("stop_reason") is not None:
                return {}
            if cancel_event.is_set():
                return {"stop_reason": StopReason.CANCELLED}

            iteration = state.get("iteration", 0) + 1
            active_ids = list(state.get("active_device_ids", []))
            captures = list(state.get("captures", []))
            comparisons = list(state.get("comparisons", []))
            latest_metrics: dict[str, ImageQualityMetrics] = {}
            curr_settings = dict(state.get("current_settings_by_device", {}))
            tool_failures = state.get("tool_failures", 0)
            consecutive_failures = state.get("consecutive_failures", 0)

            round_captures: list[CaptureRecord] = []
            if len(active_ids) > 1:
                coord = await toolkit.capture_multiple_devices(active_ids, iteration=iteration)
                round_captures.extend(coord.captures)
                if coord.failed_devices:
                    tool_failures += len(coord.failed_devices)
                    consecutive_failures += 1
                    for fdev, ferr in coord.failed_devices.items():
                        await _emit_node_trace(
                            iteration,
                            "tool_error",
                            f"Capture failed for {fdev}: {ferr}",
                            {"device_id": fdev, "error": ferr},
                        )
            elif len(active_ids) == 1:
                dev_id = active_ids[0]
                try:
                    cap = await toolkit.capture_image(dev_id, iteration=iteration)
                    round_captures.append(cap)
                except Exception as exc:
                    tool_failures += 1
                    consecutive_failures += 1
                    await _emit_node_trace(
                        iteration,
                        "tool_error",
                        f"Capture failed for {dev_id}: {exc}",
                        {"device_id": dev_id, "error": str(exc)},
                    )

            if not round_captures:
                stop_r = (
                    StopReason.DEVICE_ERROR_LIMIT
                    if consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES
                    else None
                )
                return {
                    "iteration": iteration,
                    "tool_failures": tool_failures,
                    "consecutive_failures": consecutive_failures,
                    "stop_reason": stop_r,
                }

            consecutive_failures = 0
            for cap in round_captures:
                metrics = await toolkit.evaluate_image_quality(cap, iteration=iteration)
                latest_metrics[cap.device_id] = metrics
                curr_settings[cap.device_id] = cap.camera_settings.model_copy(deep=True)
                captures.append(cap)

            if len(round_captures) >= 2:
                cmp = await toolkit.compare_device_images(round_captures, iteration=iteration)
                comparisons.append(cmp)

            all_devices_pass = len(latest_metrics) == len(active_ids) and all(
                m.meets_objective for m in latest_metrics.values()
            )
            cross_ok = True
            if len(round_captures) >= 2 and comparisons:
                latest_cmp = comparisons[-1]
                if latest_cmp.within_threshold is False:
                    cross_ok = False

            achieved = all_devices_pass and cross_ok

            return {
                "iteration": iteration,
                "captures": captures,
                "latest_metrics_by_device": latest_metrics,
                "comparisons": comparisons,
                "current_settings_by_device": curr_settings,
                "tool_failures": tool_failures,
                "consecutive_failures": consecutive_failures,
                "objective_achieved": achieved,
            }

        async def decide_actions(state: AgentGraphState) -> AgentGraphState:
            iteration = state.get("iteration", 0)
            if state.get("stop_reason") is not None:
                return {"planned_actions": []}
            if cancel_event.is_set():
                return {"planned_actions": [], "stop_reason": StopReason.CANCELLED}
            if state.get("objective_achieved", False):
                await _emit_node_trace(
                    iteration,
                    "decision",
                    "All quality objectives satisfied; stopping closed-loop optimization.",
                )
                return {"planned_actions": [], "stop_reason": StopReason.OBJECTIVE_MET}
            if config.controller_type == ControllerType.STANDARD_CAPTURE:
                await _emit_node_trace(
                    iteration,
                    "decision",
                    "Standard baseline mode completes after single unadjusted capture.",
                )
                return {"planned_actions": [], "stop_reason": StopReason.BASELINE_SINGLE_CAPTURE}
            if iteration >= config.max_iterations:
                await _emit_node_trace(
                    iteration,
                    "decision",
                    f"Reached max iteration limit ({config.max_iterations}).",
                )
                return {"planned_actions": [], "stop_reason": StopReason.MAX_ITERATIONS_REACHED}
            if state.get("consecutive_failures", 0) >= self.MAX_CONSECUTIVE_FAILURES:
                return {"planned_actions": [], "stop_reason": StopReason.DEVICE_ERROR_LIMIT}

            latest_metrics = state.get("latest_metrics_by_device", {})
            if not latest_metrics:
                return {"planned_actions": [], "stop_reason": StopReason.DEVICE_ERROR_LIMIT}

            comparisons = state.get("comparisons", [])
            latest_cmp = comparisons[-1] if comparisons else None
            tried = set(state.get("tried_actions", set()))

            try:
                decision = await planner.plan(
                    objective=config.objective,
                    capabilities_by_device=state.get("capabilities_by_device", {}),
                    settings_by_device=state.get("current_settings_by_device", {}),
                    latest_metrics_by_device=latest_metrics,
                    latest_comparison=latest_cmp,
                    tried_actions=tried,
                )
            except Exception as exc:
                logger.warning("Planner failed (%s); stopping gracefully", exc)
                await _emit_node_trace(
                    iteration,
                    "planner_error",
                    f"Planner invocation failed: {exc}",
                )
                return {
                    "planned_actions": [],
                    "tool_failures": state.get("tool_failures", 0) + 1,
                    "stop_reason": StopReason.NO_FEASIBLE_ACTION,
                }

            prompt_tokens = state.get("total_prompt_tokens", 0) + decision.prompt_tokens
            completion_tokens = state.get("total_completion_tokens", 0) + decision.completion_tokens
            est_cost = state.get("estimated_cost_usd", 0.0) + decision.estimated_cost_usd

            if decision.should_stop or not decision.actions:
                await _emit_node_trace(
                    iteration,
                    "decision",
                    decision.stop_reason_note or "No feasible corrective action remaining.",
                    {"planner": decision.planner_source},
                )
                return {
                    "planned_actions": [],
                    "total_prompt_tokens": prompt_tokens,
                    "total_completion_tokens": completion_tokens,
                    "estimated_cost_usd": est_cost,
                    "stop_reason": StopReason.NO_FEASIBLE_ACTION,
                }

            await _emit_node_trace(
                iteration,
                "decision",
                f"Planned {len(decision.actions)} corrective action(s) via {decision.planner_source}",
                {
                    "planner": decision.planner_source,
                    "actions": [
                        {
                            "tool": a.tool_name,
                            "arguments": a.arguments,
                            "rationale": a.rationale,
                        }
                        for a in decision.actions
                    ],
                },
            )
            return {
                "planned_actions": decision.actions,
                "total_prompt_tokens": prompt_tokens,
                "total_completion_tokens": completion_tokens,
                "estimated_cost_usd": est_cost,
            }

        async def execute_actions(state: AgentGraphState) -> AgentGraphState:
            iteration = state.get("iteration", 0)
            planned = state.get("planned_actions", [])
            tried = set(state.get("tried_actions", set()))
            curr_settings = dict(state.get("current_settings_by_device", {}))
            total_actions = state.get("total_actions", 0)
            tool_failures = state.get("tool_failures", 0)
            consecutive_failures = state.get("consecutive_failures", 0)

            any_succeeded = False
            for action in planned:
                if cancel_event.is_set():
                    return {"stop_reason": StopReason.CANCELLED}
                args = action.arguments
                dev_id = str(args.get("device_id", ""))
                try:
                    if action.tool_name == "set_exposure":
                        ev = int(args["exposure_compensation"])
                        tried.add(f"{dev_id}:ev:{ev}")
                        rec = await toolkit.set_exposure(dev_id, ev, iteration=iteration)
                    elif action.tool_name == "trigger_autofocus":
                        x = float(args.get("x", 0.5))
                        y = float(args.get("y", 0.5))
                        curr_fl = curr_settings[dev_id].focus_locked if dev_id in curr_settings else False
                        tried.add(f"{dev_id}:af:{curr_fl}")
                        rec = await toolkit.trigger_autofocus(dev_id, x, y, iteration=iteration)
                    elif action.tool_name == "set_zoom":
                        z = float(args["zoom_ratio"])
                        tried.add(f"{dev_id}:zoom:{z}")
                        rec = await toolkit.set_zoom(dev_id, z, iteration=iteration)
                    elif action.tool_name == "set_torch":
                        enabled = bool(args["enabled"])
                        tried.add(f"{dev_id}:torch:{enabled}")
                        rec = await toolkit.set_torch(dev_id, enabled, iteration=iteration)
                    else:
                        tool_failures += 1
                        continue

                    total_actions += 1
                    any_succeeded = True
                    if rec.applied_settings is not None:
                        curr_settings[dev_id] = rec.applied_settings.model_copy(deep=True)
                except (
                    CapabilityViolationError,
                    CommandExecutionError,
                    DeviceDisconnectedError,
                    DeviceNotFoundError,
                    KeyError,
                    ValueError,
                ) as exc:
                    tool_failures += 1
                    await _emit_node_trace(
                        iteration,
                        "tool_error",
                        f"Action {action.tool_name} failed on {dev_id}: {exc}",
                        {"tool": action.tool_name, "device_id": dev_id, "error": str(exc)},
                    )

            if any_succeeded:
                consecutive_failures = 0
            else:
                consecutive_failures += 1

            stop_r: StopReason | None = None
            if consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES:
                stop_r = StopReason.DEVICE_ERROR_LIMIT

            return {
                "tried_actions": tried,
                "current_settings_by_device": curr_settings,
                "total_actions": total_actions,
                "tool_failures": tool_failures,
                "consecutive_failures": consecutive_failures,
                "planned_actions": [],
                "stop_reason": stop_r,
            }

        async def finalize_report(state: AgentGraphState) -> AgentGraphState:
            stop_reason = state.get("stop_reason") or StopReason.MAX_ITERATIONS_REACHED
            status = (
                ExperimentStatus.CANCELLED
                if stop_reason == StopReason.CANCELLED
                else (
                    ExperimentStatus.FAILED
                    if stop_reason
                    in (StopReason.NO_DEVICES_AVAILABLE, StopReason.DEVICE_ERROR_LIMIT)
                    and not state.get("captures")
                    else ExperimentStatus.COMPLETED
                )
            )
            total_ms = (time.monotonic() - started_mono) * 1000.0
            captures = state.get("captures", [])
            comparisons = state.get("comparisons", [])
            summary = ExperimentSummary(
                experiment_id=experiment_id,
                name=config.name,
                status=status,
                execution_mode=execution_mode,
                is_simulated=is_simulated,
                controller_type=config.controller_type,
                device_ids=list(config.device_ids),
                objective=config.objective,
                max_iterations=config.max_iterations,
                iterations_completed=state.get("iteration", 0),
                objective_achieved=bool(state.get("objective_achieved", False)),
                stop_reason=stop_reason,
                total_captures=len(captures),
                total_actions=state.get("total_actions", 0),
                tool_failures=state.get("tool_failures", 0),
                total_prompt_tokens=state.get("total_prompt_tokens", 0),
                total_completion_tokens=state.get("total_completion_tokens", 0),
                estimated_cost_usd=round(state.get("estimated_cost_usd", 0.0), 6),
                total_duration_ms=round(total_ms, 2),
                initial_settings_by_device=state.get("initial_settings_by_device", {}),
                final_settings_by_device=state.get("current_settings_by_device", {}),
                created_at_utc=running_summary.created_at_utc,
                started_at_utc=started_utc,
                completed_at_utc=datetime.now(UTC),
            )
            report_md = await toolkit.generate_experiment_report(
                summary, captures, comparisons, iteration=state.get("iteration", 0)
            )
            await self._db.upsert_experiment(
                summary, comparisons=comparisons, report_markdown=report_md
            )
            return {"report_markdown": report_md}

        def route_after_discover(state: AgentGraphState) -> str:
            if state.get("stop_reason") is not None:
                return "finalize_report"
            return "acquire_and_evaluate"

        def route_after_decide(state: AgentGraphState) -> str:
            if state.get("stop_reason") is not None or not state.get("planned_actions"):
                return "finalize_report"
            return "execute_actions"

        def route_after_execute(state: AgentGraphState) -> str:
            if state.get("stop_reason") is not None:
                return "finalize_report"
            return "acquire_and_evaluate"

        graph = StateGraph(AgentGraphState)
        graph.add_node("discover_and_inspect", discover_and_inspect)
        graph.add_node("acquire_and_evaluate", acquire_and_evaluate)
        graph.add_node("decide_actions", decide_actions)
        graph.add_node("execute_actions", execute_actions)
        graph.add_node("finalize_report", finalize_report)

        graph.add_edge(START, "discover_and_inspect")
        graph.add_conditional_edges(
            "discover_and_inspect",
            route_after_discover,
            {
                "acquire_and_evaluate": "acquire_and_evaluate",
                "finalize_report": "finalize_report",
            },
        )
        graph.add_edge("acquire_and_evaluate", "decide_actions")
        graph.add_conditional_edges(
            "decide_actions",
            route_after_decide,
            {
                "execute_actions": "execute_actions",
                "finalize_report": "finalize_report",
            },
        )
        graph.add_conditional_edges(
            "execute_actions",
            route_after_execute,
            {
                "acquire_and_evaluate": "acquire_and_evaluate",
                "finalize_report": "finalize_report",
            },
        )
        graph.add_edge("finalize_report", END)

        compiled = graph.compile()
        initial_state: AgentGraphState = {
            "experiment_id": experiment_id,
            "iteration": 0,
            "max_iterations": config.max_iterations,
            "captures": [],
            "comparisons": [],
            "tried_actions": set(),
            "total_actions": 0,
            "tool_failures": 0,
            "consecutive_failures": 0,
            "total_prompt_tokens": 0,
            "total_completion_tokens": 0,
            "estimated_cost_usd": 0.0,
            "objective_achieved": False,
            "stop_reason": None,
        }

        await compiled.ainvoke(initial_state, config={"recursion_limit": 60})
        detail = await self._db.get_experiment_detail(experiment_id)
        assert detail is not None
        return detail
