"""Tests for device orchestration, capability enforcement, fault handling, and LangGraph agent."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from visionpilot_protocol import CommandStatus, CommandType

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
    DeviceService,
)
from visionpilot_backend.domain.models import (
    ControllerType,
    ExperimentConfig,
    ExperimentDetail,
    ExperimentStatus,
    StopReason,
)
from visionpilot_backend.domain.objectives import get_objective_preset
from visionpilot_backend.persistence.database import VisionPilotDatabase
from visionpilot_backend.services.experiments import ExperimentService, SimulatorFleetManager
from visionpilot_backend.simulator.scenarios import SimulationScenarioName


async def _build_stack(tmp_path: Path, *, timeout_ms: int = 2000):
    settings = Settings(
        data_dir=tmp_path / "data",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'test.db').resolve()}",
        default_command_timeout_ms=timeout_ms,
        llm_mode="mock",
    )
    db = VisionPilotDatabase(settings)
    await db.initialize()
    auth = AuthorizationPolicy(settings)
    events = EventBus()
    analyzer = ImageQualityAnalyzer()
    devices = DeviceService(settings, db, auth, events)
    simulators = SimulatorFleetManager(settings, devices)
    experiments = ExperimentService(
        settings=settings,
        device_service=devices,
        analyzer=analyzer,
        db=db,
        event_bus=events,
    )
    return settings, db, auth, devices, simulators, experiments


async def test_capability_validation_and_idempotency(tmp_path: Path) -> None:
    _, db, _, devices, simulators, _ = await _build_stack(tmp_path)
    try:
        dev_id = await simulators.spawn(
            scenario=SimulationScenarioName.UNSUPPORTED_OPERATION,
            device_id="sim-constrained",
            send_previews=False,
        )
        # Out-of-range EV must be blocked by capability policy before dispatch
        with pytest.raises(CapabilityViolationError):
            await devices.send_command(
                dev_id, CommandType.SET_EXPOSURE, {"exposure_compensation": 6}
            )
        # Unsupported torch must be blocked
        with pytest.raises(CapabilityViolationError):
            await devices.send_command(dev_id, CommandType.SET_TORCH, {"enabled": True})
        # Unsupported autofocus must be blocked
        with pytest.raises(CapabilityViolationError):
            await devices.send_command(dev_id, CommandType.TRIGGER_AUTOFOCUS, {"x": 0.5, "y": 0.5})

        # Valid command + duplicate idempotency key returns identical cached execution record
        rec1 = await devices.send_command(
            dev_id,
            CommandType.SET_EXPOSURE,
            {"exposure_compensation": 2},
            idempotency_key="idem-ev-2",
        )
        rec2 = await devices.send_command(
            dev_id,
            CommandType.SET_EXPOSURE,
            {"exposure_compensation": 2},
            idempotency_key="idem-ev-2",
        )
        assert rec1.status == CommandStatus.SUCCEEDED
        assert rec1.command_id == rec2.command_id
    finally:
        await simulators.stop_all()
        await db.close()


async def test_timeout_and_disconnect_scenarios(tmp_path: Path) -> None:
    _, db, _, devices, simulators, _ = await _build_stack(tmp_path, timeout_ms=500)
    try:
        # Command timeout scenario
        timeout_dev = await simulators.spawn(
            scenario=SimulationScenarioName.COMMAND_TIMEOUT,
            device_id="sim-timeout",
            send_previews=False,
        )
        with pytest.raises(CommandExecutionError) as exc_info:
            await devices.send_command(
                timeout_dev,
                CommandType.SET_EXPOSURE,
                {"exposure_compensation": 1},
                timeout_ms=500,
                max_retries=0,
            )
        assert exc_info.value.status == CommandStatus.TIMEOUT

        # Disconnect scenario drops on 2nd command
        disc_dev = await simulators.spawn(
            scenario=SimulationScenarioName.DEVICE_DISCONNECT,
            device_id="sim-disconnect",
            send_previews=False,
        )
        rec = await devices.send_command(disc_dev, CommandType.GET_CAPABILITIES, {})
        assert rec.status == CommandStatus.SUCCEEDED
        with pytest.raises(DeviceDisconnectedError):
            await devices.send_command(
                disc_dev,
                CommandType.SET_EXPOSURE,
                {"exposure_compensation": 2},
                max_retries=0,
            )
    finally:
        await simulators.stop_all()
        await db.close()


async def test_pairing_token_rejection(tmp_path: Path) -> None:
    _, db, auth, _, _, _ = await _build_stack(tmp_path)
    try:
        assert auth.verify_pairing_token("vp-local-dev-pairing-token") is True
        assert auth.verify_pairing_token("wrong-token") is False
        tok, _ = auth.issue_pairing_token(ttl_minutes=10)
        assert auth.verify_pairing_token(tok) is True
        auth._settings.api_key = None
        assert auth.verify_api_key(None) is True
        from pydantic import SecretStr

        auth._settings.api_key = SecretStr("secret-api-key")
        assert auth.verify_api_key("secret-api-key") is True
        with pytest.raises(AuthorizationError):
            auth.require_api_key("bad-key")
    finally:
        await db.close()


@pytest.mark.parametrize(
    "scenario",
    [
        SimulationScenarioName.UNDEREXPOSED,
        SimulationScenarioName.OVEREXPOSED,
        SimulationScenarioName.BLURRY,
    ],
)
async def test_langgraph_agent_recovers_optical_scenarios(
    tmp_path: Path, scenario: SimulationScenarioName
) -> None:
    _, db, _, _, simulators, experiments = await _build_stack(tmp_path)
    try:
        dev_id = await simulators.spawn(
            scenario=scenario, device_id=f"sim-{scenario.value}", send_previews=False
        )
        cfg = ExperimentConfig(
            name=f"Recover {scenario.value}",
            device_ids=[dev_id],
            controller_type=ControllerType.LANGGRAPH_AGENT,
            objective=get_objective_preset("general_calibration"),
            max_iterations=6,
        )
        detail = await experiments.start_experiment(cfg, wait=True)
        assert isinstance(detail, ExperimentDetail)
        assert detail.is_simulated is True
        assert detail.status == ExperimentStatus.COMPLETED
        assert detail.objective_achieved is True
        assert detail.stop_reason == StopReason.OBJECTIVE_MET
        assert detail.total_actions >= 1
        assert detail.total_captures >= 2
        assert detail.report_markdown is not None
        assert "SIMULATION MODE" in detail.report_markdown
    finally:
        await simulators.stop_all()
        await db.close()


async def test_multi_device_coordinated_capture_and_consistency(tmp_path: Path) -> None:
    _, db, _, devices, simulators, experiments = await _build_stack(tmp_path)
    try:
        dev_a = await simulators.spawn(
            scenario=SimulationScenarioName.COLOR_VARIATION_A,
            device_id="sim-multi-a",
            send_previews=False,
        )
        dev_b = await simulators.spawn(
            scenario=SimulationScenarioName.COLOR_VARIATION_B,
            device_id="sim-multi-b",
            send_previews=False,
        )
        coord = await devices.capture_multiple_devices([dev_a, dev_b])
        assert len(coord.captures) == 2
        assert coord.sync_uncertainty_ms is not None
        assert "hardware genlock" in coord.sync_method_note.lower()

        cfg = ExperimentConfig(
            name="Multi-Camera Consistency",
            device_ids=[dev_a, dev_b],
            controller_type=ControllerType.DETERMINISTIC_CONTROLLER,
            objective=get_objective_preset("multi_camera_consistency"),
            max_iterations=6,
        )
        detail = await experiments.start_experiment(cfg, wait=True)
        assert isinstance(detail, ExperimentDetail)
        assert detail.objective_achieved is True
        assert len(detail.comparisons) >= 2
        assert detail.comparisons[-1].max_delta_e_ciede2000 < detail.comparisons[0].max_delta_e_ciede2000
    finally:
        await simulators.stop_all()
        await db.close()


async def test_standard_baseline_and_cancellation_stopping_conditions(tmp_path: Path) -> None:
    _, db, _, _, simulators, experiments = await _build_stack(tmp_path)
    try:
        dev_id = await simulators.spawn(
            scenario=SimulationScenarioName.UNDEREXPOSED,
            device_id="sim-stop-test",
            send_previews=False,
        )
        baseline_cfg = ExperimentConfig(
            name="Baseline Single Capture",
            device_ids=[dev_id],
            controller_type=ControllerType.STANDARD_CAPTURE,
            objective=get_objective_preset("general_calibration"),
            max_iterations=5,
        )
        base_detail = await experiments.start_experiment(baseline_cfg, wait=True)
        assert isinstance(base_detail, ExperimentDetail)
        assert base_detail.stop_reason == StopReason.BASELINE_SINGLE_CAPTURE
        assert base_detail.total_captures == 1
        assert base_detail.total_actions == 0
        assert base_detail.objective_achieved is False

        # Test explicit cancellation path via runner
        cancel_ev = asyncio.Event()
        cancel_ev.set()
        cancelled_detail = await experiments._runner.run(
            experiment_id="exp-cancelled-1",
            config=ExperimentConfig(
                name="Pre-cancelled",
                device_ids=[dev_id],
                controller_type=ControllerType.LANGGRAPH_AGENT,
            ),
            cancel_event=cancel_ev,
        )
        assert cancelled_detail.status == ExperimentStatus.CANCELLED
        assert cancelled_detail.stop_reason == StopReason.CANCELLED
    finally:
        await simulators.stop_all()
        await db.close()
