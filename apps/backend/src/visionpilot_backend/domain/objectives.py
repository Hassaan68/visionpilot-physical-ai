"""Task-specific quality objective presets with documented rationales."""

from __future__ import annotations

from visionpilot_backend.domain.models import QualityObjective, QualityThresholds

OBJECTIVE_PRESETS: dict[str, QualityObjective] = {
    "general_calibration": QualityObjective(
        preset_name="general_calibration",
        description=(
            "Balanced sharpness, mid-tone luminance, low clipping, and controlled noise "
            "for general optical calibration targets."
        ),
        thresholds=QualityThresholds(
            min_sharpness_laplacian=120.0,
            target_brightness_min=95.0,
            target_brightness_max=165.0,
            max_highlight_clipping_pct=4.5,
            max_shadow_clipping_pct=7.0,
            min_contrast_rms=35.0,
            max_noise_estimate=12.0,
            max_cross_device_delta_e=8.0,
        ),
    ),
    "document_scan": QualityObjective(
        preset_name="document_scan",
        description=(
            "High sharpness and clean contrast for text/chart legibility with minimal "
            "highlight blowout."
        ),
        thresholds=QualityThresholds(
            min_sharpness_laplacian=180.0,
            target_brightness_min=115.0,
            target_brightness_max=185.0,
            max_highlight_clipping_pct=6.0,
            max_shadow_clipping_pct=5.0,
            min_contrast_rms=40.0,
            max_noise_estimate=10.0,
            max_cross_device_delta_e=10.0,
        ),
    ),
    "low_light_inspection": QualityObjective(
        preset_name="low_light_inspection",
        description=(
            "Allows moderately higher noise and lower luminance floor while avoiding "
            "severe shadow crush or motion/defocus blur."
        ),
        thresholds=QualityThresholds(
            min_sharpness_laplacian=95.0,
            target_brightness_min=85.0,
            target_brightness_max=160.0,
            max_highlight_clipping_pct=5.0,
            max_shadow_clipping_pct=10.0,
            min_contrast_rms=28.0,
            max_noise_estimate=18.0,
            max_cross_device_delta_e=10.0,
        ),
    ),
    "multi_camera_consistency": QualityObjective(
        preset_name="multi_camera_consistency",
        description=(
            "Tight relative exposure and CIE Lab colour consistency across synchronized "
            "multi-camera captures."
        ),
        thresholds=QualityThresholds(
            min_sharpness_laplacian=120.0,
            target_brightness_min=100.0,
            target_brightness_max=160.0,
            max_highlight_clipping_pct=4.0,
            max_shadow_clipping_pct=6.0,
            min_contrast_rms=35.0,
            max_noise_estimate=12.0,
            max_cross_device_delta_e=6.5,
        ),
    ),
}


def get_objective_preset(name: str) -> QualityObjective:
    if name not in OBJECTIVE_PRESETS:
        raise KeyError(
            f"Unknown objective preset '{name}'. Available: {sorted(OBJECTIVE_PRESETS)}"
        )
    return OBJECTIVE_PRESETS[name].model_copy(deep=True)
