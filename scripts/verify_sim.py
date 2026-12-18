"""End-to-end simulated verification script (used by `make verify-sim`).

Starts the real FastAPI ASGI server on an ephemeral localhost port, connects two
protocol-compliant simulated cameras over real TCP WebSockets (`/ws/devices`),
runs a single-camera and multi-camera closed-loop LangGraph experiment, verifies
deterministic CV recovery and report generation, and exits non-zero on failure.
"""

from __future__ import annotations

import asyncio
import json
import socket
import tempfile
from pathlib import Path

import httpx
import uvicorn
from visionpilot_backend.api.app import create_app
from visionpilot_backend.config import Settings
from visionpilot_backend.simulator.camera import run_websocket_simulated_device
from visionpilot_backend.simulator.scenarios import SimulationScenarioName


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def run_verification() -> None:
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    ws_url = f"ws://127.0.0.1:{port}/ws/devices"
    pairing_token = "vp-verify-sim-token"

    with tempfile.TemporaryDirectory(prefix="visionpilot-verify-sim-") as tmp:
        tmp_path = Path(tmp)
        settings = Settings(
            host="127.0.0.1",
            port=port,
            data_dir=tmp_path / "data",
            database_url=f"sqlite+aiosqlite:///{(tmp_path / 'verify.db').resolve()}",
            pairing_token=pairing_token,
            llm_mode="mock",
            log_level="WARNING",
        )
        app = create_app(settings)
        server_cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(server_cfg)
        server_task = asyncio.create_task(server.serve())

        # Wait for health endpoint
        async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
            for _ in range(40):
                try:
                    r = await client.get("/health")
                    if r.status_code == 200:
                        break
                except Exception:
                    await asyncio.sleep(0.1)
            else:
                raise RuntimeError("Backend failed to start for verify-sim")

            stop_sims = asyncio.Event()
            sim_tasks = [
                asyncio.create_task(
                    run_websocket_simulated_device(
                        ws_url=ws_url,
                        pairing_token=pairing_token,
                        device_id="verify-sim-underexp",
                        device_name="Verify Sim Underexposed",
                        scenario=SimulationScenarioName.UNDEREXPOSED,
                        stop_event=stop_sims,
                    )
                ),
                asyncio.create_task(
                    run_websocket_simulated_device(
                        ws_url=ws_url,
                        pairing_token=pairing_token,
                        device_id="verify-sim-cam-a",
                        device_name="Verify Sim Multi A",
                        scenario=SimulationScenarioName.COLOR_VARIATION_A,
                        stop_event=stop_sims,
                    )
                ),
                asyncio.create_task(
                    run_websocket_simulated_device(
                        ws_url=ws_url,
                        pairing_token=pairing_token,
                        device_id="verify-sim-cam-b",
                        device_name="Verify Sim Multi B",
                        scenario=SimulationScenarioName.COLOR_VARIATION_B,
                        stop_event=stop_sims,
                    )
                ),
            ]

            try:
                # Wait until all 3 WebSocket devices register
                for _ in range(40):
                    devs = (await client.get("/api/v1/devices?connected_only=true")).json()
                    if len(devs) >= 3:
                        break
                    await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Simulated WebSocket devices failed to register")

                # 1. Single-camera closed-loop experiment
                single_resp = await client.post(
                    "/api/v1/experiments?wait=true",
                    json={
                        "name": "verify-sim Single Camera Underexposed",
                        "device_ids": ["verify-sim-underexp"],
                        "controller_type": "langgraph_agent",
                        "max_iterations": 6,
                    },
                )
                single_resp.raise_for_status()
                single = single_resp.json()
                assert single["is_simulated"] is True
                assert single["objective_achieved"] is True, f"Single camera failed: {single}"
                assert single["total_actions"] >= 1

                # 2. Multi-device coordinated experiment
                presets = (await client.get("/api/v1/objectives/presets")).json()
                multi_preset = next(
                    p for p in presets if p["preset_name"] == "multi_camera_consistency"
                )
                multi_resp = await client.post(
                    "/api/v1/experiments?wait=true",
                    json={
                        "name": "verify-sim Multi Camera Consistency",
                        "device_ids": ["verify-sim-cam-a", "verify-sim-cam-b"],
                        "controller_type": "langgraph_agent",
                        "objective": multi_preset,
                        "max_iterations": 6,
                    },
                )
                multi_resp.raise_for_status()
                multi = multi_resp.json()
                assert multi["is_simulated"] is True
                assert multi["objective_achieved"] is True, f"Multi camera failed: {multi}"
                assert len(multi["comparisons"]) >= 2

                # 3. Verify downloadable reports (Markdown, JSON, CSV)
                for fmt in ("markdown", "json", "csv"):
                    rep = await client.get(
                        f"/api/v1/experiments/{multi['experiment_id']}/report?format={fmt}"
                    )
                    assert rep.status_code == 200 and len(rep.text) > 50

                print(
                    json.dumps(
                        {
                            "verify_sim": "PASSED",
                            "execution_mode": "simulation",
                            "single_camera": {
                                "objective_achieved": single["objective_achieved"],
                                "captures": single["total_captures"],
                                "actions": single["total_actions"],
                                "duration_ms": single["total_duration_ms"],
                            },
                            "multi_camera": {
                                "objective_achieved": multi["objective_achieved"],
                                "captures": multi["total_captures"],
                                "actions": multi["total_actions"],
                                "initial_delta_e": multi["comparisons"][0]["max_delta_e_ciede2000"],
                                "final_delta_e": multi["comparisons"][-1]["max_delta_e_ciede2000"],
                                "duration_ms": multi["total_duration_ms"],
                            },
                        },
                        indent=2,
                    )
                )
            finally:
                stop_sims.set()
                for t in sim_tasks:
                    t.cancel()
                await asyncio.gather(*sim_tasks, return_exceptions=True)
                server.should_exit = True
                await server_task


if __name__ == "__main__":
    asyncio.run(run_verification())
