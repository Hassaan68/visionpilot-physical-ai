"""ASGI entrypoint for VisionPilot backend."""

from __future__ import annotations

import uvicorn

from visionpilot_backend.api.app import create_app
from visionpilot_backend.config import Settings

app = create_app()


def run() -> None:
    settings = Settings()
    uvicorn.run(
        "visionpilot_backend.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    run()
