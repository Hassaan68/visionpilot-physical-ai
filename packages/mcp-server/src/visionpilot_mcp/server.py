"""FastMCP server exposing validated VisionPilot camera control and CV quality tools.

Reuses visionpilot_backend's DeviceService, ImageQualityAnalyzer, and AuthorizationPolicy
directly rather than duplicating device-control or authorization logic.
Never exposes unrestricted shell execution or arbitrary device commands.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any

from mcp.server.fastmcp import FastMCP
from visionpilot_backend.config import Settings
from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer
from visionpilot_backend.devices.events import EventBus
from visionpilot_backend.devices.security import AuthorizationPolicy
from visionpilot_backend.devices.service import DeviceService
from visionpilot_backend.domain.objectives import get_objective_preset
from visionpilot_backend.persistence.database import VisionPilotDatabase
from visionpilot_backend.services.experiments import SimulatorFleetManager
from visionpilot_backend.simulator.scenarios import SimulationScenarioName
from visionpilot_protocol import CommandType


@dataclass
class VisionPilotMCPContext:
    settings: Settings
    db: VisionPilotDatabase
    auth: AuthorizationPolicy
    devices: DeviceService
    analyzer: ImageQualityAnalyzer
    simulators: SimulatorFleetManager
    api_key: str | None = None

    def authorize(self) -> None:
        self.auth.require_api_key(self.api_key)

    @classmethod
    async def create(
        cls,
        settings: Settings | None = None,
        *,
        api_key: str | None = None,
        spawn_default_sim: bool = False,
    ) -> VisionPilotMCPContext:
        cfg = settings or Settings()
        db = VisionPilotDatabase(cfg)
        await db.initialize()
        auth = AuthorizationPolicy(cfg)
        events = EventBus()
        analyzer = ImageQualityAnalyzer()
        devices = DeviceService(cfg, db, auth, events)
        simulators = SimulatorFleetManager(cfg, devices)
        if spawn_default_sim:
            await simulators.spawn(
                scenario=SimulationScenarioName.UNDEREXPOSED,
                device_id="mcp-sim-cam-1",
                device_name="MCP Simulated Camera 1",
                send_previews=False,
            )
        return cls(
            settings=cfg,
            db=db,
            auth=auth,
            devices=devices,
            analyzer=analyzer,
            simulators=simulators,
            api_key=api_key if api_key is not None else os.environ.get("VISIONPILOT_MCP_API_KEY"),
        )

    async def close(self) -> None:
        await self.simulators.stop_all()
        await self.db.close()


def build_mcp_server(ctx: VisionPilotMCPContext) -> FastMCP:
    """Create a FastMCP server bound to a live VisionPilotMCPContext."""
    mcp = FastMCP(
        name="visionpilot-mcp",
        instructions=(
            "VisionPilot Physical AI camera calibration tools. All camera commands "
            "are capability-validated against connected Android or simulated devices, "
            "and all image quality metrics are computed deterministically."
        ),
    )

    @mcp.tool()
    async def discover_devices(connected_only: bool = True) -> dict[str, Any]:
        """List registered VisionPilot Android and simulated camera devices."""
        ctx.authorize()
        devices = [
            d.model_dump(mode="json")
            for d in ctx.devices.list_devices(connected_only=connected_only)
        ]
        return {"count": len(devices), "devices": devices}

    @mcp.tool()
    async def get_device_capabilities(device_id: str) -> dict[str, Any]:
        """Query verified camera capabilities (EV range, zoom, AF, torch) for a device."""
        ctx.authorize()
        caps = await ctx.devices.refresh_capabilities(device_id)
        return caps.model_dump(mode="json")

    @mcp.tool()
    async def capture_image(
        device_id: str, objective_preset: str = "general_calibration"
    ) -> dict[str, Any]:
        """Capture an image from a device and evaluate deterministic CV quality metrics."""
        ctx.authorize()
        cap = await ctx.devices.capture_image(device_id)
        obj = get_objective_preset(objective_preset)
        cap.quality_metrics = ctx.analyzer.evaluate_capture(cap, obj)
        await ctx.db.save_capture(cap)
        return cap.model_dump(mode="json")

    @mcp.tool()
    async def capture_multiple_devices(device_ids: list[str]) -> dict[str, Any]:
        """Dispatch coordinated captures across multiple devices and report sync uncertainty."""
        ctx.authorize()
        if not device_ids:
            raise ValueError("device_ids must contain at least one device ID")
        res = await ctx.devices.capture_multiple_devices(device_ids)
        return res.model_dump(mode="json")

    @mcp.tool()
    async def set_exposure(device_id: str, exposure_compensation: int) -> dict[str, Any]:
        """Adjust camera exposure compensation index within verified device bounds."""
        ctx.authorize()
        rec = await ctx.devices.send_command(
            device_id,
            CommandType.SET_EXPOSURE,
            {"exposure_compensation": exposure_compensation},
        )
        return rec.model_dump(mode="json")

    @mcp.tool()
    async def trigger_autofocus(
        device_id: str, x: float = 0.5, y: float = 0.5
    ) -> dict[str, Any]:
        """Trigger autofocus/metering at normalized coordinates (x, y) in [0.0, 1.0]."""
        ctx.authorize()
        rec = await ctx.devices.send_command(
            device_id,
            CommandType.TRIGGER_AUTOFOCUS,
            {"x": x, "y": y},
        )
        return rec.model_dump(mode="json")

    @mcp.tool()
    async def set_zoom(device_id: str, zoom_ratio: float) -> dict[str, Any]:
        """Set camera zoom ratio within verified [zoom_ratio_min, zoom_ratio_max] bounds."""
        ctx.authorize()
        rec = await ctx.devices.send_command(
            device_id,
            CommandType.SET_ZOOM,
            {"zoom_ratio": zoom_ratio},
        )
        return rec.model_dump(mode="json")

    @mcp.tool()
    async def set_torch(device_id: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable camera torch when supported by active lens hardware."""
        ctx.authorize()
        rec = await ctx.devices.send_command(
            device_id,
            CommandType.SET_TORCH,
            {"enabled": enabled},
        )
        return rec.model_dump(mode="json")

    @mcp.tool()
    async def evaluate_image_quality(
        capture_id: str, objective_preset: str = "general_calibration"
    ) -> dict[str, Any]:
        """Compute deterministic OpenCV/skimage quality metrics for a stored capture."""
        ctx.authorize()
        cap = await ctx.db.get_capture(capture_id)
        if cap is None:
            raise LookupError(f"Capture '{capture_id}' not found")
        obj = get_objective_preset(objective_preset)
        metrics = ctx.analyzer.evaluate_capture(cap, obj)
        cap.quality_metrics = metrics
        await ctx.db.save_capture(cap)
        return metrics.model_dump(mode="json")

    @mcp.tool()
    async def compare_device_images(
        capture_ids: list[str], objective_preset: str = "multi_camera_consistency"
    ) -> dict[str, Any]:
        """Compare relative colour & luminance consistency across >= 2 captures."""
        ctx.authorize()
        if len(capture_ids) < 2:
            raise ValueError("compare_device_images requires at least 2 capture IDs")
        caps = []
        for cid in capture_ids:
            cap = await ctx.db.get_capture(cid)
            if cap is None:
                raise LookupError(f"Capture '{cid}' not found")
            caps.append(cap)
        obj = get_objective_preset(objective_preset)
        cmp = ctx.analyzer.compare_captures(caps, objective=obj)
        return cmp.model_dump(mode="json")

    return mcp


def main() -> None:
    spawn_sim = os.environ.get("VISIONPILOT_MCP_SIMULATE", "true").lower() == "true"

    async def _boot() -> VisionPilotMCPContext:
        return await VisionPilotMCPContext.create(spawn_default_sim=spawn_sim)

    ctx = asyncio.run(_boot())
    server = build_mcp_server(ctx)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
