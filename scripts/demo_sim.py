"""Launch local VisionPilot backend with pre-connected simulated cameras for live demo."""

from __future__ import annotations

import asyncio
import os
import signal

import uvicorn
from visionpilot_backend.api.app import create_app
from visionpilot_backend.config import Settings
from visionpilot_backend.simulator.scenarios import SimulationScenarioName


async def main() -> None:
    settings = Settings(
        host=os.environ.get("VISIONPILOT_HOST", "127.0.0.1"),
        port=int(os.environ.get("VISIONPILOT_PORT", "8000")),
        llm_mode="mock" if os.environ.get("VISIONPILOT_LLM_MODE", "mock") == "mock" else "litellm",
    )
    app = create_app(settings)
    config = uvicorn.Config(app, host=settings.host, port=settings.port, log_level="info")
    server = uvicorn.Server(config)

    async def _spawn_defaults() -> None:
        await asyncio.sleep(0.8)
        container = app.state.container
        await container.simulators.spawn(
            scenario=SimulationScenarioName.UNDEREXPOSED,
            device_id="sim-demo-underexposed",
            device_name="Simulated Camera A (Underexposed)",
            send_previews=True,
        )
        await container.simulators.spawn(
            scenario=SimulationScenarioName.BLURRY,
            device_id="sim-demo-blurry",
            device_name="Simulated Camera B (Blurry)",
            send_previews=True,
        )
        print(
            f"\n[VisionPilot Demo] Backend ready at http://{settings.host}:{settings.port}\n"
            f"[VisionPilot Demo] Spawned 2 simulated cameras (SIMULATION MODE).\n"
            f"[VisionPilot Demo] Start dashboard: npm --prefix apps/web run dev\n"
        )

    spawn_task = asyncio.create_task(_spawn_defaults())
    try:
        await server.serve()
    finally:
        spawn_task.cancel()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    asyncio.run(main())
