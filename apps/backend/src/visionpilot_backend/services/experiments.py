"""Experiment lifecycle orchestration, simulator fleet manager, and report exports."""

from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import json
import logging
from uuid import uuid4

from visionpilot_backend.agent.graph import VisionPilotAgentRunner
from visionpilot_backend.config import Settings
from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer
from visionpilot_backend.devices.events import EventBus
from visionpilot_backend.devices.service import DeviceService
from visionpilot_backend.domain.models import (
    ExecutionMode,
    ExperimentConfig,
    ExperimentDetail,
    ExperimentStatus,
    ExperimentSummary,
    TraceEvent,
)
from visionpilot_backend.persistence.database import VisionPilotDatabase
from visionpilot_backend.simulator.camera import InProcessSimulatedDevice
from visionpilot_backend.simulator.scenarios import SimulationScenarioName

logger = logging.getLogger(__name__)


class SimulatorFleetManager:
    """Manages in-process protocol-compliant simulated cameras for local testing & UI."""

    def __init__(self, settings: Settings, device_service: DeviceService) -> None:
        self._settings = settings
        self._devices = device_service
        self._active: dict[str, InProcessSimulatedDevice] = {}

    async def spawn(
        self,
        *,
        scenario: SimulationScenarioName,
        device_id: str | None = None,
        device_name: str | None = None,
        send_previews: bool = True,
    ) -> str:
        dev_id = device_id or f"sim-{scenario.value}-{uuid4().hex[:6]}"
        if dev_id in self._active:
            await self.stop(dev_id)
        name = device_name or f"Simulated Camera ({scenario.value})"
        sim = InProcessSimulatedDevice(
            device_service=self._devices,
            pairing_token=self._settings.pairing_token.get_secret_value(),
            device_id=dev_id,
            device_name=name,
            scenario=scenario,
            send_previews=send_previews,
        )
        await sim.start()
        self._active[dev_id] = sim
        return dev_id

    async def stop(self, device_id: str) -> bool:
        sim = self._active.pop(device_id, None)
        if sim is None:
            return False
        await sim.stop()
        return True

    async def stop_all(self) -> None:
        for dev_id in list(self._active.keys()):
            await self.stop(dev_id)

    def list_active_ids(self) -> list[str]:
        return sorted(self._active.keys())


class ExperimentService:
    """Coordinates running, cancelling, restarting, and exporting experiments."""

    def __init__(
        self,
        *,
        settings: Settings,
        device_service: DeviceService,
        analyzer: ImageQualityAnalyzer,
        db: VisionPilotDatabase,
        event_bus: EventBus,
    ) -> None:
        self._settings = settings
        self._devices = device_service
        self._analyzer = analyzer
        self._db = db
        self._events = event_bus
        self._runner = VisionPilotAgentRunner(
            settings=settings,
            device_service=device_service,
            analyzer=analyzer,
            db=db,
        )
        self._tasks: dict[str, asyncio.Task[ExperimentDetail]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._configs: dict[str, ExperimentConfig] = {}

    async def _publish_trace(self, event: TraceEvent) -> None:
        await self._events.publish("experiment.trace", event.model_dump(mode="json"))

    async def start_experiment(
        self, config: ExperimentConfig, *, wait: bool = False
    ) -> ExperimentDetail | ExperimentSummary:
        experiment_id = str(uuid4())
        cancel_event = asyncio.Event()
        self._cancel_events[experiment_id] = cancel_event
        self._configs[experiment_id] = config

        sim_flags = []
        for dev_id in config.device_ids:
            with contextlib.suppress(Exception):
                sim_flags.append(self._devices.get_device(dev_id).is_simulated)
        is_sim = all(sim_flags) if sim_flags else True
        mode = (
            ExecutionMode.SIMULATION
            if is_sim
            else (ExecutionMode.MIXED if any(sim_flags) else ExecutionMode.PHYSICAL)
        )
        initial = ExperimentSummary(
            experiment_id=experiment_id,
            name=config.name,
            status=ExperimentStatus.PENDING,
            execution_mode=mode,
            is_simulated=is_sim,
            controller_type=config.controller_type,
            device_ids=list(config.device_ids),
            objective=config.objective,
            max_iterations=config.max_iterations,
            iterations_completed=0,
            objective_achieved=False,
        )
        await self._db.upsert_experiment(initial)
        await self._events.publish(
            "experiment.started",
            {"experiment_id": experiment_id, "name": config.name, "is_simulated": is_sim},
        )

        async def _execute() -> ExperimentDetail:
            try:
                detail = await self._runner.run(
                    experiment_id=experiment_id,
                    config=config,
                    cancel_event=cancel_event,
                    on_trace=self._publish_trace,
                )
                await self._events.publish(
                    "experiment.completed",
                    {
                        "experiment_id": experiment_id,
                        "status": detail.status.value,
                        "objective_achieved": detail.objective_achieved,
                        "stop_reason": detail.stop_reason.value if detail.stop_reason else None,
                    },
                )
                return detail
            except Exception as exc:
                logger.exception("Experiment %s crashed: %s", experiment_id, exc)
                failed = initial.model_copy(
                    update={"status": ExperimentStatus.FAILED, "error_message": str(exc)}
                )
                await self._db.upsert_experiment(failed)
                await self._events.publish(
                    "experiment.failed", {"experiment_id": experiment_id, "error": str(exc)}
                )
                raise
            finally:
                self._tasks.pop(experiment_id, None)
                self._cancel_events.pop(experiment_id, None)

        task = asyncio.create_task(_execute(), name=f"exp-{experiment_id[:8]}")
        self._tasks[experiment_id] = task
        if wait:
            return await task
        return initial

    async def cancel_experiment(self, experiment_id: str) -> bool:
        ev = self._cancel_events.get(experiment_id)
        if ev is None:
            return False
        ev.set()
        await self._events.publish("experiment.cancelling", {"experiment_id": experiment_id})
        return True

    async def restart_experiment(self, experiment_id: str) -> ExperimentSummary:
        existing = await self._db.get_experiment_detail(experiment_id)
        if existing is None:
            raise LookupError(f"Experiment '{experiment_id}' not found")
        cfg = self._configs.get(experiment_id) or ExperimentConfig(
            name=f"{existing.name} (Restart)",
            device_ids=existing.device_ids,
            controller_type=existing.controller_type,
            objective=existing.objective,
            max_iterations=existing.max_iterations,
        )
        res = await self.start_experiment(cfg, wait=False)
        assert isinstance(res, ExperimentSummary)
        return res

    async def list_experiments(self, limit: int = 50) -> list[ExperimentSummary]:
        return await self._db.list_experiments(limit=limit)

    async def get_experiment(self, experiment_id: str) -> ExperimentDetail | None:
        return await self._db.get_experiment_detail(experiment_id)

    @staticmethod
    def export_experiment_json(detail: ExperimentDetail) -> str:
        return json.dumps(detail.model_dump(mode="json"), indent=2)

    @staticmethod
    def export_experiment_csv(detail: ExperimentDetail) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "experiment_id",
                "execution_mode",
                "is_simulated",
                "controller_type",
                "iteration",
                "capture_id",
                "device_id",
                "exposure_compensation",
                "zoom_ratio",
                "torch_enabled",
                "focus_locked",
                "sharpness_laplacian_var",
                "brightness_mean",
                "highlight_clipping_pct",
                "shadow_clipping_pct",
                "contrast_rms",
                "noise_estimate_immerkaer",
                "meets_objective",
                "failing_criteria",
            ]
        )
        for cap in detail.captures:
            m = cap.quality_metrics
            writer.writerow(
                [
                    detail.experiment_id,
                    detail.execution_mode.value,
                    detail.is_simulated,
                    detail.controller_type.value,
                    cap.iteration,
                    cap.capture_id,
                    cap.device_id,
                    cap.camera_settings.exposure_compensation,
                    cap.camera_settings.zoom_ratio,
                    cap.camera_settings.torch_enabled,
                    cap.camera_settings.focus_locked,
                    m.sharpness_laplacian_var if m else "",
                    m.brightness_mean if m else "",
                    m.highlight_clipping_pct if m else "",
                    m.shadow_clipping_pct if m else "",
                    m.contrast_rms if m else "",
                    m.noise_estimate_immerkaer if m else "",
                    m.meets_objective if m else "",
                    "; ".join(m.failing_criteria) if m else "",
                ]
            )
        return buf.getvalue()
