"""Deterministic optical & fault simulation scenarios for VisionPilot."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SimulationScenarioName(StrEnum):
    BALANCED = "balanced"
    UNDEREXPOSED = "underexposed"
    OVEREXPOSED = "overexposed"
    BLURRY = "blurry"
    COLOR_VARIATION_A = "color_variation_a"
    COLOR_VARIATION_B = "color_variation_b"
    DEVICE_DISCONNECT = "device_disconnect"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    COMMAND_TIMEOUT = "command_timeout"


@dataclass(frozen=True)
class SimulationScenarioConfig:
    name: SimulationScenarioName
    description: str
    base_ambient_gain: float = 1.0
    initial_blur_sigma: float = 0.0
    color_gain_bgr: tuple[float, float, float] = (1.0, 1.0, 1.0)
    base_noise_sigma: float = 2.5
    ev_min: int = -6
    ev_max: int = 6
    ev_step: float = 0.33
    zoom_min: float = 1.0
    zoom_max: float = 4.0
    supports_autofocus: bool = True
    supports_torch: bool = True
    disconnect_after_commands: int | None = None
    timeout_command_type: str | None = None
    seed: int = 42


SCENARIO_CONFIGS: dict[SimulationScenarioName, SimulationScenarioConfig] = {
    SimulationScenarioName.BALANCED: SimulationScenarioConfig(
        name=SimulationScenarioName.BALANCED,
        description="Well-exposed, sharp reference target.",
        base_ambient_gain=1.0,
        initial_blur_sigma=0.0,
        seed=101,
    ),
    SimulationScenarioName.UNDEREXPOSED: SimulationScenarioConfig(
        name=SimulationScenarioName.UNDEREXPOSED,
        description="Dark underexposed scene requiring positive EV compensation or torch.",
        base_ambient_gain=0.35,
        initial_blur_sigma=0.0,
        base_noise_sigma=4.0,
        seed=102,
    ),
    SimulationScenarioName.OVEREXPOSED: SimulationScenarioConfig(
        name=SimulationScenarioName.OVEREXPOSED,
        description="Bright overexposed scene with highlight clipping requiring negative EV.",
        base_ambient_gain=2.15,
        initial_blur_sigma=0.0,
        base_noise_sigma=2.0,
        seed=103,
    ),
    SimulationScenarioName.BLURRY: SimulationScenarioConfig(
        name=SimulationScenarioName.BLURRY,
        description="Defocused scene requiring trigger_autofocus to restore sharpness.",
        base_ambient_gain=1.0,
        initial_blur_sigma=4.2,
        seed=104,
    ),
    SimulationScenarioName.COLOR_VARIATION_A: SimulationScenarioConfig(
        name=SimulationScenarioName.COLOR_VARIATION_A,
        description="Multi-camera unit A with slightly warm tint and slight underexposure.",
        base_ambient_gain=0.72,
        initial_blur_sigma=1.8,
        color_gain_bgr=(0.98, 1.0, 1.02),
        seed=105,
    ),
    SimulationScenarioName.COLOR_VARIATION_B: SimulationScenarioConfig(
        name=SimulationScenarioName.COLOR_VARIATION_B,
        description="Multi-camera unit B with cool tint and slight overexposure.",
        base_ambient_gain=1.35,
        initial_blur_sigma=0.0,
        color_gain_bgr=(1.02, 1.0, 0.98),
        seed=106,
    ),
    SimulationScenarioName.DEVICE_DISCONNECT: SimulationScenarioConfig(
        name=SimulationScenarioName.DEVICE_DISCONNECT,
        description="Simulates sudden connection loss after 2 commands.",
        base_ambient_gain=0.45,
        disconnect_after_commands=2,
        seed=107,
    ),
    SimulationScenarioName.UNSUPPORTED_OPERATION: SimulationScenarioConfig(
        name=SimulationScenarioName.UNSUPPORTED_OPERATION,
        description="Hardware without torch or autofocus and narrow EV [-2, 2].",
        base_ambient_gain=0.32,
        ev_min=-2,
        ev_max=2,
        supports_autofocus=False,
        supports_torch=False,
        seed=108,
    ),
    SimulationScenarioName.COMMAND_TIMEOUT: SimulationScenarioConfig(
        name=SimulationScenarioName.COMMAND_TIMEOUT,
        description="Simulates hung hardware command on set_exposure to test timeout handling.",
        base_ambient_gain=0.42,
        timeout_command_type="set_exposure",
        seed=109,
    ),
}


def get_scenario_config(name: str | SimulationScenarioName) -> SimulationScenarioConfig:
    key = SimulationScenarioName(name) if isinstance(name, str) else name
    return SCENARIO_CONFIGS[key]
