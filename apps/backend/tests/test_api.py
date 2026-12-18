"""FastAPI REST & WebSocket integration tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from visionpilot_backend.api.app import create_app
from visionpilot_backend.config import Settings
from visionpilot_backend.simulator.camera import SimulatedCameraEngine
from visionpilot_backend.simulator.scenarios import (
    SimulationScenarioName,
    get_scenario_config,
)


def _make_client(tmp_path: Path, *, api_key: str | None = None) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'api.db').resolve()}",
        api_key=SecretStr(api_key) if api_key else None,
        llm_mode="mock",
    )
    app = create_app(settings)
    return TestClient(app)


def test_full_rest_simulated_experiment_workflow(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        assert client.get("/health").status_code == 200
        status_resp = client.get("/api/v1/system/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["active_mode"] == "simulation"

        # Spawn simulated underexposed camera
        spawn = client.post(
            "/api/v1/simulator/devices",
            json={"scenario": "underexposed", "device_id": "sim-api-1", "send_previews": True},
        )
        assert spawn.status_code == 200
        assert spawn.json()["is_simulated"] is True

        # Verify preview frame endpoint works
        preview = client.get("/api/v1/devices/sim-api-1/preview")
        assert preview.status_code == 200
        assert preview.json()["device_id"] == "sim-api-1"

        # Run LangGraph experiment synchronously via wait=true
        exp_resp = client.post(
            "/api/v1/experiments?wait=true",
            json={
                "name": "API Underexposed Test",
                "device_ids": ["sim-api-1"],
                "controller_type": "langgraph_agent",
                "max_iterations": 6,
            },
        )
        assert exp_resp.status_code == 200
        exp_data = exp_resp.json()
        assert exp_data["objective_achieved"] is True
        assert exp_data["is_simulated"] is True
        exp_id = exp_data["experiment_id"]

        # Verify capture image serving & downloads
        first_cap_id = exp_data["captures"][0]["capture_id"]
        img_resp = client.get(f"/api/v1/captures/{first_cap_id}/image")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/jpeg"

        for fmt in ("markdown", "json", "csv"):
            rep = client.get(f"/api/v1/experiments/{exp_id}/report?format={fmt}")
            assert rep.status_code == 200
            assert len(rep.text) > 50


def test_api_key_auth_enforced_when_configured(tmp_path: Path) -> None:
    with _make_client(tmp_path, api_key="test-secret-key") as client:
        unauth = client.post("/api/v1/pairing/tokens")
        assert unauth.status_code == 401
        auth = client.post(
            "/api/v1/pairing/tokens",
            headers={"X-VisionPilot-API-Key": "test-secret-key"},
        )
        assert auth.status_code == 200
        assert auth.json()["pairing_token"].startswith("vp-pair-")


def test_device_websocket_registration_and_auth(tmp_path: Path) -> None:
    from visionpilot_protocol import MessageType, ProtocolEnvelope

    engine = SimulatedCameraEngine(
        device_id="ws-sim-1",
        device_name="WS Sim Device",
        scenario=get_scenario_config(SimulationScenarioName.BALANCED),
    )

    with _make_client(tmp_path) as client:
        # Bad pairing token rejected
        with client.websocket_connect("/ws/devices") as ws:
            bad_reg = ProtocolEnvelope.wrap(
                MessageType.DEVICE_REGISTER,
                engine.build_register_payload("invalid-token"),
            ).model_dump(mode="json")
            ws.send_json(bad_reg)
            err = ws.receive_json()
            assert err["message_type"] == "error"
            assert err["payload"]["code"] == "UNAUTHORIZED"

        # Valid pairing token accepted
        with client.websocket_connect(
            "/ws/devices",
            headers={"X-VisionPilot-Pairing-Token": "vp-local-dev-pairing-token"},
        ) as ws:
            good_reg = ProtocolEnvelope.wrap(
                MessageType.DEVICE_REGISTER,
                engine.build_register_payload("vp-local-dev-pairing-token"),
            ).model_dump(mode="json")
            ws.send_json(good_reg)
            reply = ws.receive_json()
            assert reply["message_type"] == "device.registered"
            assert reply["payload"]["accepted"] is True
            devices = client.get("/api/v1/devices?connected_only=true").json()
            assert any(d["device_id"] == "ws-sim-1" for d in devices)
