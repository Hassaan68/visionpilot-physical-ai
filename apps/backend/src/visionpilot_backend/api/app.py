"""FastAPI REST + WebSocket application for VisionPilot."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from visionpilot_protocol import (
    CommandType,
    ErrorPayload,
    MessageType,
    ProtocolEnvelope,
    ProtocolValidationError,
)

from visionpilot_backend.config import Settings
from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer
from visionpilot_backend.devices.events import EventBus
from visionpilot_backend.devices.security import (
    AuthorizationError,
    AuthorizationPolicy,
    CapabilityViolationError,
)
from visionpilot_backend.devices.service import (
    CommandExecutionError,
    DeviceDisconnectedError,
    DeviceNotFoundError,
    DeviceService,
)
from visionpilot_backend.domain.models import ExperimentConfig, QualityObjective
from visionpilot_backend.domain.objectives import OBJECTIVE_PRESETS, get_objective_preset
from visionpilot_backend.logging_config import configure_logging
from visionpilot_backend.persistence.database import VisionPilotDatabase
from visionpilot_backend.services.experiments import ExperimentService, SimulatorFleetManager
from visionpilot_backend.simulator.scenarios import SCENARIO_CONFIGS, SimulationScenarioName

logger = logging.getLogger(__name__)


@dataclass
class AppContainer:
    settings: Settings
    db: VisionPilotDatabase
    auth: AuthorizationPolicy
    event_bus: EventBus
    analyzer: ImageQualityAnalyzer
    devices: DeviceService
    experiments: ExperimentService
    simulators: SimulatorFleetManager


class SendCommandBody(BaseModel):
    command_type: CommandType
    params: dict[str, Any] = Field(default_factory=dict)
    timeout_ms: int | None = Field(default=None, ge=500, le=60000)


class MultiCaptureBody(BaseModel):
    device_ids: list[str] = Field(min_length=1)


class SpawnSimulatorBody(BaseModel):
    scenario: SimulationScenarioName = SimulationScenarioName.UNDEREXPOSED
    device_id: str | None = None
    device_name: str | None = None
    send_previews: bool = True


class EvaluateCaptureBody(BaseModel):
    objective_preset: str = "general_calibration"
    objective: QualityObjective | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    configure_logging(cfg.log_level)

    db = VisionPilotDatabase(cfg)
    auth = AuthorizationPolicy(cfg)
    event_bus = EventBus()
    analyzer = ImageQualityAnalyzer()
    devices = DeviceService(cfg, db, auth, event_bus)
    experiments = ExperimentService(
        settings=cfg,
        device_service=devices,
        analyzer=analyzer,
        db=db,
        event_bus=event_bus,
    )
    simulators = SimulatorFleetManager(cfg, devices)
    container = AppContainer(
        settings=cfg,
        db=db,
        auth=auth,
        event_bus=event_bus,
        analyzer=analyzer,
        devices=devices,
        experiments=experiments,
        simulators=simulators,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await container.db.initialize()
        yield
        await container.simulators.stop_all()
        await container.db.close()

    app = FastAPI(
        title="VisionPilot Backend API",
        version="0.1.0",
        description=(
            "Agentic Multi-Camera Calibration and Imaging Framework — "
            "device orchestration, deterministic CV quality evaluation, and LangGraph control."
        ),
        lifespan=lifespan,
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def require_auth(
        x_visionpilot_api_key: str | None = Header(default=None),
    ) -> None:
        try:
            container.auth.require_api_key(x_visionpilot_api_key)
        except AuthorizationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
            ) from exc

    # --- Health & System ---

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": "0.1.0"}

    @app.get("/api/v1/system/status")
    async def system_status() -> dict[str, Any]:
        all_devices = container.devices.list_devices(connected_only=False)
        connected = [d for d in all_devices if d.connection_state.value != "disconnected"]
        sim_count = sum(1 for d in connected if d.is_simulated)
        phys_count = sum(1 for d in connected if not d.is_simulated)
        mode = "physical" if phys_count > 0 and sim_count == 0 else (
            "mixed" if phys_count > 0 and sim_count > 0 else "simulation"
        )
        return {
            "status": "ok",
            "host": cfg.host,
            "port": cfg.port,
            "llm_mode": cfg.llm_mode,
            "llm_model": cfg.llm_model,
            "api_key_required": bool(cfg.api_key and cfg.api_key.get_secret_value()),
            "connected_devices": len(connected),
            "connected_simulated_devices": sim_count,
            "connected_physical_devices": phys_count,
            "active_mode": mode,
            "available_scenarios": [
                {"name": s.name.value, "description": s.description}
                for s in SCENARIO_CONFIGS.values()
            ],
        }

    @app.get("/api/v1/objectives/presets")
    async def list_objective_presets() -> list[dict[str, Any]]:
        return [preset.model_dump(mode="json") for preset in OBJECTIVE_PRESETS.values()]

    @app.post("/api/v1/pairing/tokens", dependencies=[Depends(require_auth)])
    async def create_pairing_token(ttl_minutes: int = Query(default=30, ge=5, le=240)) -> dict[str, Any]:
        token, expires_at = container.auth.issue_pairing_token(ttl_minutes=ttl_minutes)
        return {
            "pairing_token": token,
            "expires_at_utc": expires_at.isoformat(),
            "ws_path": "/ws/devices",
        }

    # --- Devices ---

    @app.get("/api/v1/devices")
    async def list_devices(connected_only: bool = False) -> list[dict[str, Any]]:
        return [
            d.model_dump(mode="json")
            for d in container.devices.list_devices(connected_only=connected_only)
        ]

    @app.get("/api/v1/devices/{device_id}")
    async def get_device(device_id: str) -> dict[str, Any]:
        try:
            return container.devices.get_device(device_id).model_dump(mode="json")
        except DeviceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/devices/{device_id}/preview")
    async def get_device_preview(device_id: str) -> dict[str, Any]:
        frame = container.devices.get_latest_preview(device_id)
        if frame is None:
            raise HTTPException(status_code=404, detail="No preview frame available for device")
        return frame.model_dump(mode="json")

    @app.post("/api/v1/devices/{device_id}/commands", dependencies=[Depends(require_auth)])
    async def send_device_command(device_id: str, body: SendCommandBody) -> dict[str, Any]:
        try:
            rec = await container.devices.send_command(
                device_id,
                body.command_type,
                body.params,
                timeout_ms=body.timeout_ms,
            )
            return rec.model_dump(mode="json")
        except DeviceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except DeviceDisconnectedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CapabilityViolationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except CommandExecutionError as exc:
            raise HTTPException(
                status_code=502,
                detail={
                    "message": str(exc),
                    "status": exc.status.value,
                    "error_code": exc.error_code,
                },
            ) from exc

    @app.post("/api/v1/devices/{device_id}/capture", dependencies=[Depends(require_auth)])
    async def capture_single_device(
        device_id: str, objective_preset: str = "general_calibration"
    ) -> dict[str, Any]:
        try:
            cap = await container.devices.capture_image(device_id)
            obj = get_objective_preset(objective_preset)
            cap.quality_metrics = container.analyzer.evaluate_capture(cap, obj)
            await container.db.save_capture(cap)
            return cap.model_dump(mode="json")
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except DeviceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except DeviceDisconnectedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CommandExecutionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/v1/devices/capture-multi", dependencies=[Depends(require_auth)])
    async def capture_multi_devices(body: MultiCaptureBody) -> dict[str, Any]:
        result = await container.devices.capture_multiple_devices(body.device_ids)
        return result.model_dump(mode="json")

    # --- Simulator Controls (Explicitly Labeled Simulation) ---

    @app.post("/api/v1/simulator/devices", dependencies=[Depends(require_auth)])
    async def spawn_simulated_device(body: SpawnSimulatorBody) -> dict[str, Any]:
        dev_id = await container.simulators.spawn(
            scenario=body.scenario,
            device_id=body.device_id,
            device_name=body.device_name,
            send_previews=body.send_previews,
        )
        return container.devices.get_device(dev_id).model_dump(mode="json")

    @app.delete("/api/v1/simulator/devices/{device_id}", dependencies=[Depends(require_auth)])
    async def stop_simulated_device(device_id: str) -> dict[str, Any]:
        stopped = await container.simulators.stop(device_id)
        if not stopped:
            raise HTTPException(status_code=404, detail=f"Simulated device '{device_id}' not active")
        return {"device_id": device_id, "stopped": True}

    # --- Captures & Quality ---

    @app.get("/api/v1/captures")
    async def list_captures(
        device_id: str | None = None,
        experiment_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        caps = await container.db.list_captures(
            device_id=device_id, experiment_id=experiment_id, limit=limit
        )
        return [c.model_dump(mode="json") for c in caps]

    @app.get("/api/v1/captures/{capture_id}")
    async def get_capture(capture_id: str) -> dict[str, Any]:
        cap = await container.db.get_capture(capture_id)
        if cap is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        return cap.model_dump(mode="json")

    @app.get("/api/v1/captures/{capture_id}/image")
    async def get_capture_image(capture_id: str) -> FileResponse:
        cap = await container.db.get_capture(capture_id)
        if cap is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        try:
            safe_path = container.db.image_store.resolve_safe_path(cap.file_path)
        except (FileNotFoundError, PermissionError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(path=safe_path, media_type=cap.mime_type)

    @app.post("/api/v1/captures/{capture_id}/evaluate", dependencies=[Depends(require_auth)])
    async def evaluate_capture(capture_id: str, body: EvaluateCaptureBody) -> dict[str, Any]:
        cap = await container.db.get_capture(capture_id)
        if cap is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        try:
            obj = body.objective or get_objective_preset(body.objective_preset)
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        metrics = container.analyzer.evaluate_capture(cap, obj)
        cap.quality_metrics = metrics
        await container.db.save_capture(cap)
        return metrics.model_dump(mode="json")

    # --- Experiments ---

    @app.post("/api/v1/experiments", dependencies=[Depends(require_auth)])
    async def start_experiment(
        config: ExperimentConfig, wait: bool = Query(default=False)
    ) -> dict[str, Any]:
        result = await container.experiments.start_experiment(config, wait=wait)
        return result.model_dump(mode="json")

    @app.get("/api/v1/experiments")
    async def list_experiments(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
        items = await container.experiments.list_experiments(limit=limit)
        return [item.model_dump(mode="json") for item in items]

    @app.get("/api/v1/experiments/{experiment_id}")
    async def get_experiment(experiment_id: str) -> dict[str, Any]:
        detail = await container.experiments.get_experiment(experiment_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        return detail.model_dump(mode="json")

    @app.post("/api/v1/experiments/{experiment_id}/cancel", dependencies=[Depends(require_auth)])
    async def cancel_experiment(experiment_id: str) -> dict[str, Any]:
        cancelled = await container.experiments.cancel_experiment(experiment_id)
        return {"experiment_id": experiment_id, "cancel_requested": cancelled}

    @app.post("/api/v1/experiments/{experiment_id}/restart", dependencies=[Depends(require_auth)])
    async def restart_experiment(experiment_id: str) -> dict[str, Any]:
        try:
            res = await container.experiments.restart_experiment(experiment_id)
            return res.model_dump(mode="json")
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/experiments/{experiment_id}/report")
    async def download_experiment_report(
        experiment_id: str,
        report_format: str = Query(default="markdown", alias="format", pattern="^(markdown|json|csv)$"),
    ) -> Response:
        detail = await container.experiments.get_experiment(experiment_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        if report_format == "json":
            return Response(
                content=container.experiments.export_experiment_json(detail),
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="visionpilot-{experiment_id[:8]}.json"'
                },
            )
        if report_format == "csv":
            return PlainTextResponse(
                content=container.experiments.export_experiment_csv(detail),
                media_type="text/csv",
                headers={
                    "Content-Disposition": f'attachment; filename="visionpilot-{experiment_id[:8]}.csv"'
                },
            )
        md = detail.report_markdown or f"# Experiment {detail.name}\n\nStatus: {detail.status.value}\n"
        return PlainTextResponse(
            content=md,
            media_type="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="visionpilot-{experiment_id[:8]}.md"'
            },
        )

    # --- WebSockets ---

    @app.websocket("/ws/devices")
    async def device_websocket(websocket: WebSocket) -> None:
        header_token = websocket.headers.get("x-visionpilot-pairing-token")
        await websocket.accept()
        registered_device_id: str | None = None
        try:
            while True:
                raw_msg = await websocket.receive_json()
                try:
                    registered_device_id = await container.devices.handle_incoming_message(
                        raw_msg,
                        websocket,
                        header_token=header_token,
                        registered_device_id=registered_device_id,
                    )
                except AuthorizationError as exc:
                    err_env = ProtocolEnvelope.wrap(
                        MessageType.ERROR,
                        ErrorPayload(code="UNAUTHORIZED", message=str(exc)),
                    ).model_dump(mode="json")
                    await websocket.send_json(err_env)
                    await websocket.close(code=4401, reason="Unauthorized")
                    return
                except (ProtocolValidationError, ValueError) as exc:
                    err_env = ProtocolEnvelope.wrap(
                        MessageType.ERROR,
                        ErrorPayload(code="PROTOCOL_ERROR", message=str(exc)),
                    ).model_dump(mode="json")
                    await websocket.send_json(err_env)
        except WebSocketDisconnect:
            pass
        finally:
            if registered_device_id is not None:
                await container.devices.disconnect_device(
                    registered_device_id, reason="websocket_closed"
                )

    @app.websocket("/ws/events")
    async def dashboard_events_websocket(websocket: WebSocket) -> None:
        await websocket.accept()
        queue = container.event_bus.subscribe()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20.0)
                    await websocket.send_json(event)
                except TimeoutError:
                    await websocket.send_json({"event_type": "ping"})
        except WebSocketDisconnect:
            pass
        finally:
            container.event_bus.unsubscribe(queue)

    return app
