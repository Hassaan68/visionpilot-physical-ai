"""Protocol-compliant simulated camera adapter speaking VisionPilot protocol v1.0.0."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import cv2
import numpy as np
import websockets
from numpy.typing import NDArray
from visionpilot_protocol import (
    CameraLensCapability,
    CameraSettings,
    CaptureResultPayload,
    CommandAckPayload,
    CommandRequestPayload,
    CommandStatus,
    CommandType,
    DeviceCapabilities,
    DeviceHeartbeatPayload,
    DevicePlatform,
    DeviceRegisterPayload,
    LensFacing,
    MessageType,
    PreviewFramePayload,
    ProtocolEnvelope,
    Resolution,
)

from visionpilot_backend.devices.service import DeviceService
from visionpilot_backend.simulator.scenarios import (
    SimulationScenarioConfig,
    SimulationScenarioName,
    get_scenario_config,
)

logger = logging.getLogger(__name__)


def render_base_calibration_chart(width: int = 640, height: int = 480) -> NDArray[np.uint8]:
    """Generate a deterministic optical target (resolution bars, checkerboard, color & gray patches)."""
    canvas = np.full((height, width, 3), 132, dtype=np.uint8)

    # Outer border frame
    cv2.rectangle(canvas, (16, 16), (width - 17, height - 17), (45, 45, 45), 3)

    # Top-left: high-contrast resolution bars (horizontal & vertical)
    for idx in range(10):
        x = 36 + idx * 14
        color = (25, 25, 25) if idx % 2 == 0 else (225, 225, 225)
        cv2.rectangle(canvas, (x, 36), (x + 12, 160), color, -1)

    for idx in range(8):
        y = 180 + idx * 12
        color = (25, 25, 25) if idx % 2 == 0 else (225, 225, 225)
        cv2.rectangle(canvas, (36, y), (176, y + 10), color, -1)

    # Center: checkerboard calibration grid
    tile = 24
    start_x, start_y = 210, 42
    for row in range(8):
        for col in range(8):
            val = 230 if (row + col) % 2 == 0 else 28
            x0 = start_x + col * tile
            y0 = start_y + row * tile
            cv2.rectangle(canvas, (x0, y0), (x0 + tile, y0 + tile), (val, val, val), -1)

    # Right: concentric circles & radial lines (focus star approximation)
    cx, cy = 520, 140
    for r in (85, 65, 45, 25, 10):
        cv2.circle(canvas, (cx, cy), r, (30, 30, 30), 2)
    for deg in range(0, 180, 15):
        rad = np.deg2rad(deg)
        dx, dy = int(85 * np.cos(rad)), int(85 * np.sin(rad))
        cv2.line(canvas, (cx - dx, cy - dy), (cx + dx, cy + dy), (35, 35, 35), 2)

    # Bottom: 6 synthetic color patches (BGR) — explicitly NOT a certified ColorChecker
    patches_bgr = [
        (68, 82, 115),   # dark skin approx
        (147, 150, 194), # light skin approx
        (157, 122, 98),  # blue sky approx
        (67, 108, 87),   # foliage approx
        (177, 128, 133), # blue flower approx
        (170, 189, 103), # bluish green approx
    ]
    patch_w, patch_h = 84, 70
    for i, bgr in enumerate(patches_bgr):
        x0 = 36 + i * (patch_w + 12)
        y0 = 300
        cv2.rectangle(canvas, (x0, y0), (x0 + patch_w, y0 + patch_h), bgr, -1)
        cv2.rectangle(canvas, (x0, y0), (x0 + patch_w, y0 + patch_h), (40, 40, 40), 1)

    # Bottom row: 6-step grayscale wedge
    grays = [24, 65, 108, 152, 195, 232]
    for i, g in enumerate(grays):
        x0 = 36 + i * (patch_w + 12)
        y0 = 385
        cv2.rectangle(canvas, (x0, y0), (x0 + patch_w, y0 + 60), (g, g, g), -1)
        cv2.rectangle(canvas, (x0, y0), (x0 + patch_w, y0 + 60), (40, 40, 40), 1)

    cv2.putText(
        canvas,
        "VISIONPILOT SIMULATED TARGET",
        (210, 272),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (30, 30, 30),
        2,
        cv2.LINE_AA,
    )
    return canvas


class SimulatedCameraEngine:
    """Stateful optical simulator that responds deterministically to camera commands."""

    def __init__(
        self,
        *,
        device_id: str,
        device_name: str,
        scenario: SimulationScenarioConfig,
        width: int = 640,
        height: int = 480,
    ) -> None:
        self.device_id = device_id
        self.device_name = device_name
        self.scenario = scenario
        self.width = width
        self.height = height
        self._base_chart = render_base_calibration_chart(width, height).astype(np.float32)
        self._rng = np.random.default_rng(scenario.seed)
        self._commands_executed = 0
        self._capture_seq = 0
        self._seen_idempotency: dict[str, CommandAckPayload] = {}
        self.capabilities = DeviceCapabilities(
            active_camera_id="sim-back-0",
            cameras=[
                CameraLensCapability(
                    camera_id="sim-back-0",
                    lens_facing=LensFacing.BACK,
                    exposure_compensation_min=scenario.ev_min,
                    exposure_compensation_max=scenario.ev_max,
                    exposure_compensation_step=scenario.ev_step,
                    zoom_ratio_min=scenario.zoom_min,
                    zoom_ratio_max=scenario.zoom_max,
                    supports_autofocus=scenario.supports_autofocus,
                    supports_torch=scenario.supports_torch,
                    supported_resolutions=[
                        Resolution(width=width, height=height),
                        Resolution(width=1280, height=720),
                    ],
                ),
                CameraLensCapability(
                    camera_id="sim-front-1",
                    lens_facing=LensFacing.FRONT,
                    exposure_compensation_min=max(scenario.ev_min, -4),
                    exposure_compensation_max=min(scenario.ev_max, 4),
                    exposure_compensation_step=scenario.ev_step,
                    zoom_ratio_min=1.0,
                    zoom_ratio_max=2.0,
                    supports_autofocus=False,
                    supports_torch=False,
                    supported_resolutions=[Resolution(width=width, height=height)],
                ),
            ],
        )
        self.settings = CameraSettings(
            camera_id="sim-back-0",
            exposure_compensation=0,
            zoom_ratio=1.0,
            torch_enabled=False,
            focus_point_x=0.5,
            focus_point_y=0.5,
            focus_locked=scenario.initial_blur_sigma <= 0.1,
        )

    def build_register_payload(self, pairing_token: str) -> DeviceRegisterPayload:
        return DeviceRegisterPayload(
            device_id=self.device_id,
            device_name=self.device_name,
            platform=DevicePlatform.SIMULATOR,
            is_simulated=True,
            app_version="1.0.0-sim",
            pairing_token=pairing_token,
            capabilities=self.capabilities,
            current_settings=self.settings,
            simulation_scenario=self.scenario.name.value,
        )

    def render_frame_jpeg(self, *, preview: bool = False) -> tuple[bytes, int, int]:
        img = self._base_chart.copy()

        # Apply zoom crop + resize
        zoom = max(1.0, self.settings.zoom_ratio)
        if zoom > 1.01:
            crop_w = max(64, int(self.width / zoom))
            crop_h = max(64, int(self.height / zoom))
            x0 = (self.width - crop_w) // 2
            y0 = (self.height - crop_h) // 2
            cropped = img[y0 : y0 + crop_h, x0 : x0 + crop_w]
            img = np.asarray(
                cv2.resize(cropped, (self.width, self.height), interpolation=cv2.INTER_CUBIC),
                dtype=np.float32,
            )

        # Apply exposure & torch illumination
        ev_gain = float(2.0 ** (self.settings.exposure_compensation * self.scenario.ev_step))
        torch_boost = 1.9 if self.settings.torch_enabled else 1.0
        total_gain = self.scenario.base_ambient_gain * ev_gain * torch_boost

        # Per-channel BGR color gain
        gain_vec = np.array(self.scenario.color_gain_bgr, dtype=np.float32).reshape(1, 1, 3)
        img = img * total_gain * gain_vec

        # Apply defocus blur if focus has not been locked
        blur_sigma = 0.0 if self.settings.focus_locked else self.scenario.initial_blur_sigma
        if blur_sigma > 0.2:
            ksize = int(round(blur_sigma * 6)) | 1
            img = np.asarray(
                cv2.GaussianBlur(img, (ksize, ksize), sigmaX=blur_sigma),
                dtype=np.float32,
            )

        # Deterministic additive read/shot noise proportional to exposure boost
        self._capture_seq += 1
        local_rng = np.random.default_rng(self.scenario.seed + self._capture_seq)
        effective_noise = self.scenario.base_noise_sigma * (1.0 + max(0, self.settings.exposure_compensation) * 0.06)
        if effective_noise > 0:
            noise = local_rng.normal(0.0, effective_noise, size=img.shape).astype(np.float32)
            img = img + noise

        img_u8 = np.clip(img, 0, 255).astype(np.uint8)
        out_w, out_h = self.width, self.height
        quality = 92
        if preview:
            out_w, out_h = 320, 240
            img_u8 = np.asarray(
                cv2.resize(img_u8, (out_w, out_h), interpolation=cv2.INTER_AREA),
                dtype=np.uint8,
            )
            quality = 72
        ok, buf = cv2.imencode(".jpg", img_u8, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            raise RuntimeError("Failed to encode simulated JPEG frame")
        return buf.tobytes(), out_w, out_h

    async def handle_command(
        self, req: CommandRequestPayload
    ) -> tuple[CommandAckPayload | None, CaptureResultPayload | None, bool]:
        """Execute a protocol command.

        Returns (ack_or_none_on_timeout, optional_capture_payload, should_disconnect).
        """
        t0 = time.monotonic()
        if req.idempotency_key in self._seen_idempotency:
            return self._seen_idempotency[req.idempotency_key], None, False

        self._commands_executed += 1

        # Fault scenario: command timeout (intentionally withhold ack)
        if (
            self.scenario.timeout_command_type is not None
            and req.command_type.value == self.scenario.timeout_command_type
        ):
            return None, None, False

        # Fault scenario: sudden disconnect
        if (
            self.scenario.disconnect_after_commands is not None
            and self._commands_executed >= self.scenario.disconnect_after_commands
        ):
            return None, None, True

        cam = self.capabilities.get_active_camera()
        capture_payload: CaptureResultPayload | None = None

        if req.command_type == CommandType.GET_CAPABILITIES:
            ack = CommandAckPayload(
                command_id=req.command_id,
                status=CommandStatus.SUCCEEDED,
                applied_settings=self.settings.model_copy(deep=True),
                capabilities=self.capabilities.model_copy(deep=True),
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )

        elif req.command_type == CommandType.SET_EXPOSURE:
            ev = req.params.get("exposure_compensation")
            if not isinstance(ev, int) or isinstance(ev, bool) or not (
                cam.exposure_compensation_min <= ev <= cam.exposure_compensation_max
            ):
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.UNSUPPORTED,
                    error_code="EV_OUT_OF_RANGE",
                    error_message=(
                        f"Requested EV {ev} outside supported range "
                        f"[{cam.exposure_compensation_min}, {cam.exposure_compensation_max}]"
                    ),
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )
            else:
                self.settings.exposure_compensation = ev
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.SUCCEEDED,
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )

        elif req.command_type == CommandType.TRIGGER_AUTOFOCUS:
            if not cam.supports_autofocus:
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.UNSUPPORTED,
                    error_code="AUTOFOCUS_UNSUPPORTED",
                    error_message=f"Camera '{cam.camera_id}' does not support autofocus",
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )
            else:
                self.settings.focus_point_x = float(req.params.get("x", 0.5))
                self.settings.focus_point_y = float(req.params.get("y", 0.5))
                self.settings.focus_locked = True
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.SUCCEEDED,
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )

        elif req.command_type == CommandType.SET_ZOOM:
            zoom = req.params.get("zoom_ratio")
            if not isinstance(zoom, (int, float)) or isinstance(zoom, bool) or not (
                cam.zoom_ratio_min <= float(zoom) <= cam.zoom_ratio_max
            ):
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.UNSUPPORTED,
                    error_code="ZOOM_OUT_OF_RANGE",
                    error_message=(
                        f"Requested zoom {zoom} outside [{cam.zoom_ratio_min}, {cam.zoom_ratio_max}]"
                    ),
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )
            else:
                self.settings.zoom_ratio = round(float(zoom), 3)
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.SUCCEEDED,
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )

        elif req.command_type == CommandType.SET_TORCH:
            enabled = req.params.get("enabled")
            if not isinstance(enabled, bool):
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.REJECTED,
                    error_code="INVALID_PARAM",
                    error_message="set_torch requires boolean 'enabled'",
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )
            elif enabled and not cam.supports_torch:
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.UNSUPPORTED,
                    error_code="TORCH_UNSUPPORTED",
                    error_message=f"Camera '{cam.camera_id}' does not support torch",
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )
            else:
                self.settings.torch_enabled = enabled
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.SUCCEEDED,
                    applied_settings=self.settings.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )

        elif req.command_type == CommandType.SELECT_CAMERA:
            cam_id = req.params.get("camera_id")
            if not isinstance(cam_id, str) or self.capabilities.get_camera(cam_id) is None:
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.UNSUPPORTED,
                    error_code="CAMERA_NOT_FOUND",
                    error_message=f"Unsupported camera_id '{cam_id}'",
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )
            else:
                self.capabilities.active_camera_id = cam_id
                self.settings.camera_id = cam_id
                self.settings.torch_enabled = False
                self.settings.exposure_compensation = 0
                self.settings.zoom_ratio = 1.0
                ack = CommandAckPayload(
                    command_id=req.command_id,
                    status=CommandStatus.SUCCEEDED,
                    applied_settings=self.settings.model_copy(deep=True),
                    capabilities=self.capabilities.model_copy(deep=True),
                    duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
                )

        elif req.command_type == CommandType.CAPTURE_IMAGE:
            jpeg_bytes, w, h = self.render_frame_jpeg(preview=False)
            sha = hashlib.sha256(jpeg_bytes).hexdigest()
            capture_payload = CaptureResultPayload(
                command_id=req.command_id,
                capture_id=str(uuid4()),
                device_id=self.device_id,
                is_simulated=True,
                mime_type="image/jpeg",
                width=w,
                height=h,
                image_base64=base64.b64encode(jpeg_bytes).decode("ascii"),
                sha256=sha,
                camera_settings=self.settings.model_copy(deep=True),
                metadata={"simulation_scenario": self.scenario.name.value},
                captured_at_device_utc=datetime.now(UTC),
            )
            ack = CommandAckPayload(
                command_id=req.command_id,
                status=CommandStatus.SUCCEEDED,
                applied_settings=self.settings.model_copy(deep=True),
                metadata={"capture_id": capture_payload.capture_id},
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )
        else:
            ack = CommandAckPayload(
                command_id=req.command_id,
                status=CommandStatus.UNSUPPORTED,
                error_code="UNKNOWN_COMMAND",
                error_message=f"Unsupported command {req.command_type}",
                duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            )

        self._seen_idempotency[req.idempotency_key] = ack
        return ack, capture_payload, False


class InProcessSimulatedDevice:
    """Connects a SimulatedCameraEngine directly into DeviceService using protocol v1.0.0 envelopes."""

    def __init__(
        self,
        *,
        device_service: DeviceService,
        pairing_token: str,
        device_id: str,
        device_name: str,
        scenario: str | SimulationScenarioName,
        send_previews: bool = False,
    ) -> None:
        self._device_service = device_service
        self._pairing_token = pairing_token
        self.engine = SimulatedCameraEngine(
            device_id=device_id,
            device_name=device_name,
            scenario=get_scenario_config(scenario),
        )
        self._send_previews = send_previews
        self._inbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._stopped = asyncio.Event()

    async def send_json(self, data: dict[str, Any]) -> None:
        await self._inbox.put(data)

    async def start(self) -> None:
        reg_env = ProtocolEnvelope.wrap(
            MessageType.DEVICE_REGISTER,
            self.engine.build_register_payload(self._pairing_token),
        ).model_dump(mode="json")
        await self._device_service.handle_incoming_message(
            reg_env, self, header_token=self._pairing_token
        )
        # Emit an initial low-bandwidth preview frame so dashboard preview works immediately
        if self._send_previews:
            await self._publish_preview()
        self._task = asyncio.create_task(self._run_loop(), name=f"sim-{self.engine.device_id}")

    async def _publish_preview(self) -> None:
        jpg, w, h = self.engine.render_frame_jpeg(preview=True)
        preview_payload = PreviewFramePayload(
            device_id=self.engine.device_id,
            width=w,
            height=h,
            image_base64=base64.b64encode(jpg).decode("ascii"),
        )
        env = ProtocolEnvelope.wrap(MessageType.PREVIEW_FRAME, preview_payload).model_dump(
            mode="json"
        )
        await self._device_service.handle_incoming_message(
            env, self, registered_device_id=self.engine.device_id
        )

    async def _run_loop(self) -> None:
        try:
            while not self._stopped.is_set():
                try:
                    raw = await asyncio.wait_for(self._inbox.get(), timeout=5.0)
                except TimeoutError:
                    hb = DeviceHeartbeatPayload(
                        device_id=self.engine.device_id,
                        battery_pct=96,
                        thermal_status="nominal",
                        active_camera_id=self.engine.capabilities.active_camera_id,
                        current_settings=self.engine.settings,
                    )
                    hb_env = ProtocolEnvelope.wrap(MessageType.DEVICE_HEARTBEAT, hb).model_dump(
                        mode="json"
                    )
                    await self._device_service.handle_incoming_message(
                        hb_env, self, registered_device_id=self.engine.device_id
                    )
                    if self._send_previews:
                        await self._publish_preview()
                    continue

                if raw.get("message_type") != MessageType.COMMAND_REQUEST.value:
                    continue

                req = CommandRequestPayload.model_validate(raw["payload"])
                ack, capture, should_disconnect = await self.engine.handle_command(req)
                if should_disconnect:
                    await self._device_service.disconnect_device(
                        self.engine.device_id, reason="simulated_disconnect_scenario"
                    )
                    self._stopped.set()
                    return

                if ack is None:
                    # Timeout fault scenario: intentionally send nothing
                    continue

                ack_env = ProtocolEnvelope.wrap(MessageType.COMMAND_ACK, ack).model_dump(
                    mode="json"
                )
                await self._device_service.handle_incoming_message(
                    ack_env, self, registered_device_id=self.engine.device_id
                )

                if capture is not None:
                    cap_env = ProtocolEnvelope.wrap(
                        MessageType.CAPTURE_RESULT, capture
                    ).model_dump(mode="json")
                    await self._device_service.handle_incoming_message(
                        cap_env, self, registered_device_id=self.engine.device_id
                    )
                if self._send_previews:
                    await self._publish_preview()
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.exception("Simulated device %s loop failed: %s", self.engine.device_id, exc)

    async def stop(self) -> None:
        self._stopped.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        await self._device_service.disconnect_device(self.engine.device_id, reason="stopped")


async def run_websocket_simulated_device(
    *,
    ws_url: str,
    pairing_token: str,
    device_id: str,
    device_name: str,
    scenario: str | SimulationScenarioName,
    stop_event: asyncio.Event,
) -> None:
    """Run a simulated camera over a real TCP WebSocket connection (exact Android wire path)."""
    engine = SimulatedCameraEngine(
        device_id=device_id,
        device_name=device_name,
        scenario=get_scenario_config(scenario),
    )
    headers = {"X-VisionPilot-Pairing-Token": pairing_token}
    async with websockets.connect(ws_url, additional_headers=headers, max_size=20 * 1024 * 1024) as ws:
        reg_env = ProtocolEnvelope.wrap(
            MessageType.DEVICE_REGISTER, engine.build_register_payload(pairing_token)
        ).model_dump(mode="json")
        await ws.send(json.dumps(reg_env))

        while not stop_event.is_set():
            try:
                raw_text = await asyncio.wait_for(ws.recv(), timeout=5.0)
            except TimeoutError:
                hb = DeviceHeartbeatPayload(
                    device_id=engine.device_id,
                    battery_pct=95,
                    thermal_status="nominal",
                    active_camera_id=engine.capabilities.active_camera_id,
                    current_settings=engine.settings,
                )
                await ws.send(
                    json.dumps(
                        ProtocolEnvelope.wrap(MessageType.DEVICE_HEARTBEAT, hb).model_dump(
                            mode="json"
                        )
                    )
                )
                continue
            except websockets.ConnectionClosed:
                return

            msg = json.loads(raw_text)
            if msg.get("message_type") != MessageType.COMMAND_REQUEST.value:
                continue
            req = CommandRequestPayload.model_validate(msg["payload"])
            ack, capture, should_disconnect = await engine.handle_command(req)
            if should_disconnect:
                await ws.close(code=1011, reason="simulated_disconnect")
                return
            if ack is None:
                continue
            await ws.send(
                json.dumps(
                    ProtocolEnvelope.wrap(MessageType.COMMAND_ACK, ack).model_dump(mode="json")
                )
            )
            if capture is not None:
                await ws.send(
                    json.dumps(
                        ProtocolEnvelope.wrap(MessageType.CAPTURE_RESULT, capture).model_dump(
                            mode="json"
                        )
                    )
                )
