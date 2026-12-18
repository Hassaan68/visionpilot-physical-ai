"""Tests for shared protocol validation and deterministic CV image quality engine."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from visionpilot_protocol import (
    CameraLensCapability,
    CameraSettings,
    DeviceCapabilities,
    DevicePlatform,
    DeviceRegisterPayload,
    LensFacing,
    MessageType,
    ProtocolEnvelope,
    ProtocolValidationError,
    Resolution,
    validate_envelope_dict,
)

from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer
from visionpilot_backend.domain.models import (
    CaptureRecord,
    QualityObjective,
    ReferenceColorPatch,
)
from visionpilot_backend.domain.objectives import get_objective_preset
from visionpilot_backend.simulator.camera import (
    SimulatedCameraEngine,
    render_base_calibration_chart,
)
from visionpilot_backend.simulator.scenarios import (
    SimulationScenarioName,
    get_scenario_config,
)


def _sample_capabilities() -> DeviceCapabilities:
    return DeviceCapabilities(
        active_camera_id="back-0",
        cameras=[
            CameraLensCapability(
                camera_id="back-0",
                lens_facing=LensFacing.BACK,
                exposure_compensation_min=-6,
                exposure_compensation_max=6,
                exposure_compensation_step=0.33,
                zoom_ratio_min=1.0,
                zoom_ratio_max=4.0,
                supports_autofocus=True,
                supports_torch=True,
                supported_resolutions=[Resolution(width=640, height=480)],
            )
        ],
    )


def test_protocol_envelope_validates_register_payload() -> None:
    payload = DeviceRegisterPayload(
        device_id="sim-1",
        device_name="Sim One",
        platform=DevicePlatform.SIMULATOR,
        is_simulated=True,
        app_version="1.0.0",
        pairing_token="vp-local-dev-pairing-token",
        capabilities=_sample_capabilities(),
        current_settings=CameraSettings(camera_id="back-0"),
    )
    raw = ProtocolEnvelope.wrap(MessageType.DEVICE_REGISTER, payload).model_dump(mode="json")
    validated = validate_envelope_dict(raw)
    assert validated.protocol_version == "1.0.0"
    assert validated.message_type == MessageType.DEVICE_REGISTER


def test_protocol_rejects_mismatched_simulation_flag() -> None:
    with pytest.raises(ValueError, match="is_simulated=True"):
        DeviceRegisterPayload(
            device_id="sim-bad",
            device_name="Bad Sim",
            platform=DevicePlatform.SIMULATOR,
            is_simulated=False,
            app_version="1.0.0",
            pairing_token="vp-local-dev-pairing-token",
            capabilities=_sample_capabilities(),
            current_settings=CameraSettings(camera_id="back-0"),
        )


def test_protocol_rejects_unknown_schema_field() -> None:
    raw = {
        "protocol_version": "1.0.0",
        "message_id": "m-1",
        "message_type": "device.heartbeat",
        "timestamp_utc": "2026-01-01T00:00:00Z",
        "payload": {"device_id": "d-1", "unexpected": True},
    }
    with pytest.raises(ProtocolValidationError):
        validate_envelope_dict(raw)


def test_cv_sharp_vs_blurry_and_exposure_detection() -> None:
    analyzer = ImageQualityAnalyzer()
    objective = get_objective_preset("general_calibration")

    sharp = render_base_calibration_chart(640, 480)
    blurry = cv2.GaussianBlur(sharp, (25, 25), sigmaX=5.0)
    dark = np.clip(sharp.astype(np.float32) * 0.25, 0, 255).astype(np.uint8)
    bright = np.clip(sharp.astype(np.float32) * 2.3, 0, 255).astype(np.uint8)

    m_sharp = analyzer.evaluate_bgr(
        sharp, capture_id="c1", device_id="d1", is_simulated=True, objective=objective
    )
    m_blur = analyzer.evaluate_bgr(
        blurry, capture_id="c2", device_id="d1", is_simulated=True, objective=objective
    )
    m_dark = analyzer.evaluate_bgr(
        dark, capture_id="c3", device_id="d1", is_simulated=True, objective=objective
    )
    m_bright = analyzer.evaluate_bgr(
        bright, capture_id="c4", device_id="d1", is_simulated=True, objective=objective
    )

    assert m_sharp.meets_objective is True
    assert m_sharp.is_blurry is False
    assert m_sharp.reference_ciede2000_mean is None  # No full-reference metric without reference data

    assert m_blur.is_blurry is True
    assert m_blur.sharpness_laplacian_var < m_sharp.sharpness_laplacian_var * 0.2
    assert any("blurry" in f for f in m_blur.failing_criteria)

    assert m_dark.brightness_mean < objective.thresholds.target_brightness_min
    assert any("underexposed" in f for f in m_dark.failing_criteria)

    assert m_bright.brightness_mean > objective.thresholds.target_brightness_max
    assert m_bright.highlight_clipping_pct > 10.0
    assert any("overexposed" in f for f in m_bright.failing_criteria)


def test_cv_noise_estimator_responds_to_noise() -> None:
    analyzer = ImageQualityAnalyzer()
    objective = get_objective_preset("general_calibration")
    base = render_base_calibration_chart(640, 480)
    rng = np.random.default_rng(7)
    noisy = np.clip(base.astype(np.float32) + rng.normal(0, 24.0, base.shape), 0, 255).astype(
        np.uint8
    )

    m_clean = analyzer.evaluate_bgr(
        base, capture_id="clean", device_id="d1", is_simulated=True, objective=objective
    )
    m_noisy = analyzer.evaluate_bgr(
        noisy, capture_id="noisy", device_id="d1", is_simulated=True, objective=objective
    )
    assert m_noisy.noise_estimate_immerkaer > m_clean.noise_estimate_immerkaer + 12.0


def test_cv_reference_ciede2000_flags_uncertified_chart() -> None:
    analyzer = ImageQualityAnalyzer()
    chart = render_base_calibration_chart(640, 480)
    patch = ReferenceColorPatch(
        patch_name="gray_mid",
        roi_x_norm=0.06,
        roi_y_norm=0.81,
        roi_w_norm=0.1,
        roi_h_norm=0.1,
        reference_l=50.0,
        reference_a=0.0,
        reference_b=0.0,
        is_certified_reference=False,
        reference_source_note="Home-printed chart",
    )
    obj = QualityObjective(reference_patches=[patch])
    metrics = analyzer.evaluate_bgr(
        chart, capture_id="ref1", device_id="d1", is_simulated=True, objective=obj
    )
    assert metrics.reference_ciede2000_mean is not None
    assert metrics.reference_is_certified is False
    assert metrics.reference_warning is not None
    assert "uncertified" in metrics.reference_warning.lower()


def test_cv_cross_device_relative_consistency(tmp_path) -> None:
    analyzer = ImageQualityAnalyzer()
    obj = get_objective_preset("multi_camera_consistency")
    eng_a = SimulatedCameraEngine(
        device_id="sim-a",
        device_name="Sim A",
        scenario=get_scenario_config(SimulationScenarioName.COLOR_VARIATION_A),
    )
    eng_b = SimulatedCameraEngine(
        device_id="sim-b",
        device_name="Sim B",
        scenario=get_scenario_config(SimulationScenarioName.COLOR_VARIATION_B),
    )
    jpg_a, wa, ha = eng_a.render_frame_jpeg()
    jpg_b, wb, hb = eng_b.render_frame_jpeg()
    pa = tmp_path / "a.jpg"
    pb = tmp_path / "b.jpg"
    pa.write_bytes(jpg_a)
    pb.write_bytes(jpg_b)

    from datetime import UTC, datetime

    caps = [
        CaptureRecord(
            capture_id="ca",
            command_id="cmd-a",
            device_id="sim-a",
            is_simulated=True,
            mime_type="image/jpeg",
            width=wa,
            height=ha,
            file_path=str(pa),
            image_url="/api/v1/captures/ca/image",
            sha256="a" * 64,
            size_bytes=len(jpg_a),
            camera_settings=eng_a.settings,
            captured_at_device_utc=datetime.now(UTC),
        ),
        CaptureRecord(
            capture_id="cb",
            command_id="cmd-b",
            device_id="sim-b",
            is_simulated=True,
            mime_type="image/jpeg",
            width=wb,
            height=hb,
            file_path=str(pb),
            image_url="/api/v1/captures/cb/image",
            sha256="b" * 64,
            size_bytes=len(jpg_b),
            camera_settings=eng_b.settings,
            captured_at_device_utc=datetime.now(UTC),
        ),
    ]
    cmp = analyzer.compare_captures(caps, objective=obj)
    assert cmp.is_relative_consistency is True
    assert len(cmp.pairs) == 1
    assert cmp.max_delta_e_ciede2000 > 5.0
    assert "relative" in cmp.calibration_disclaimer.lower()
