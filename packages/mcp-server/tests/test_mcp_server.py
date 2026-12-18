"""Tests for VisionPilot MCP Server tool validation, capability checks, and authorization."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import SecretStr
from visionpilot_backend.config import Settings
from visionpilot_backend.simulator.scenarios import SimulationScenarioName

from visionpilot_mcp.server import VisionPilotMCPContext, build_mcp_server


async def test_mcp_server_exposes_only_safe_validated_tools(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "mcp_data",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'mcp.db').resolve()}",
    )
    ctx = await VisionPilotMCPContext.create(settings=settings, spawn_default_sim=False)
    try:
        mcp = build_mcp_server(ctx)
        tools = await mcp.list_tools()
        tool_names = {t.name for t in tools}
        expected = {
            "discover_devices",
            "get_device_capabilities",
            "capture_image",
            "capture_multiple_devices",
            "set_exposure",
            "trigger_autofocus",
            "set_zoom",
            "set_torch",
            "evaluate_image_quality",
            "compare_device_images",
        }
        assert expected.issubset(tool_names)
        # Ensure zero shell/exec tools exist
        assert not any("shell" in n or "exec" in n or "bash" in n for n in tool_names)
    finally:
        await ctx.close()


async def test_mcp_tool_execution_and_capability_enforcement(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "mcp_data",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'mcp2.db').resolve()}",
    )
    ctx = await VisionPilotMCPContext.create(settings=settings, spawn_default_sim=False)
    try:
        dev_id = await ctx.simulators.spawn(
            scenario=SimulationScenarioName.UNSUPPORTED_OPERATION,
            device_id="mcp-constrained",
            send_previews=False,
        )
        mcp = build_mcp_server(ctx)

        res_discover = await mcp.call_tool("discover_devices", {"connected_only": True})
        raw_text = res_discover[0][0].text if isinstance(res_discover, tuple) else res_discover[0].text
        payload = json.loads(raw_text)
        assert any(d["device_id"] == dev_id for d in payload["devices"])

        # Valid capture + quality evaluation through MCP
        res_cap = await mcp.call_tool("capture_image", {"device_id": dev_id})
        cap_text = res_cap[0][0].text if isinstance(res_cap, tuple) else res_cap[0].text
        cap_data = json.loads(cap_text)
        assert cap_data["is_simulated"] is True
        assert cap_data["quality_metrics"]["brightness_mean"] > 0

        # Unsupported torch command MUST fail via shared AuthorizationPolicy
        with pytest.raises(Exception, match="does not support torch"):
            await mcp.call_tool("set_torch", {"device_id": dev_id, "enabled": True})
    finally:
        await ctx.close()


async def test_mcp_enforces_backend_api_key_policy(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "mcp_auth",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'mcp_auth.db').resolve()}",
        api_key=SecretStr("strict-mcp-key"),
    )
    ctx = await VisionPilotMCPContext.create(
        settings=settings, api_key="wrong-key", spawn_default_sim=False
    )
    try:
        mcp = build_mcp_server(ctx)
        with pytest.raises(Exception, match="Invalid or missing"):
            await mcp.call_tool("discover_devices", {"connected_only": True})
    finally:
        await ctx.close()
