"""Device registry, WebSocket session orchestration, and verified command dispatch."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from visionpilot_protocol import (
    CaptureResultPayload,
    CommandAckPayload,
    CommandRequestPayload,
    CommandStatus,
    CommandType,
    DeviceCapabilities,
    DeviceHeartbeatAckPayload,
    DeviceHeartbeatPayload,
    DeviceRegisteredPayload,
    DeviceRegisterPayload,
    MessageType,
    PreviewFramePayload,
    ProtocolEnvelope,
    validate_envelope_dict,
)

from visionpilot_backend.config import Settings
from visionpilot_backend.devices.events import EventBus
from visionpilot_backend.devices.security import (
    AuthorizationError,
    AuthorizationPolicy,
    CapabilityViolationError,
)
from visionpilot_backend.domain.models import (
    CaptureRecord,
    CommandExecutionRecord,
    CoordinatedCaptureResult,
    DeviceConnectionState,
    DeviceRecord,
)
from visionpilot_backend.persistence.database import VisionPilotDatabase

logger = logging.getLogger(__name__)


class DeviceSocket(Protocol):
    """Minimal WebSocket interface satisfied by FastAPI WebSocket and test doubles."""

    async def send_json(self, data: dict[str, Any]) -> None: ...


@dataclass
class _PendingCommand:
    command_id: str
    device_id: str
    command_type: CommandType
    ack_future: asyncio.Future[CommandAckPayload]
    capture_future: asyncio.Future[CaptureRecord] | None = None


@dataclass
class _DeviceSession:
    record: DeviceRecord
    socket: DeviceSocket
    command_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    latest_preview: PreviewFramePayload | None = None
    last_preview_monotonic: float = 0.0


class DeviceNotFoundError(LookupError):
    """Raised when a device ID is not registered."""


class DeviceDisconnectedError(RuntimeError):
    """Raised when a target device is not currently connected."""


class CommandExecutionError(RuntimeError):
    """Raised when a hardware/simulated command fails, times out, or is unsupported."""

    def __init__(
        self,
        message: str,
        *,
        status: CommandStatus,
        error_code: str | None = None,
        command_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.command_id = command_id


class DeviceService:
    """Authoritative device orchestration layer reused by FastAPI, LangGraph, and MCP."""

    def __init__(
        self,
        settings: Settings,
        db: VisionPilotDatabase,
        auth_policy: AuthorizationPolicy,
        event_bus: EventBus,
    ) -> None:
        self._settings = settings
        self._db = db
        self._auth = auth_policy
        self._events = event_bus
        self._sessions: dict[str, _DeviceSession] = {}
        self._known_records: dict[str, DeviceRecord] = {}
        self._pending: dict[str, _PendingCommand] = {}
        self._processed_idempotency_keys: dict[str, CommandExecutionRecord] = {}
        self._global_semaphore = asyncio.Semaphore(settings.max_concurrent_commands)

    @property
    def auth_policy(self) -> AuthorizationPolicy:
        return self._auth

    async def register_device(
        self,
        payload: DeviceRegisterPayload,
        socket: DeviceSocket,
        header_token: str | None = None,
    ) -> DeviceRegisteredPayload:
        token = header_token or payload.pairing_token
        if not self._auth.verify_pairing_token(token):
            raise AuthorizationError("Invalid device pairing token")

        session_id = str(uuid4())
        now = datetime.now(UTC)
        record = DeviceRecord(
            device_id=payload.device_id,
            device_name=payload.device_name,
            platform=payload.platform,
            is_simulated=payload.is_simulated,
            app_version=payload.app_version,
            session_id=session_id,
            connection_state=DeviceConnectionState.CONNECTED,
            capabilities=payload.capabilities,
            current_settings=payload.current_settings,
            simulation_scenario=payload.simulation_scenario,
            connected_at_utc=now,
            last_heartbeat_utc=now,
        )
        self._sessions[payload.device_id] = _DeviceSession(record=record, socket=socket)
        self._known_records[payload.device_id] = record

        registered = DeviceRegisteredPayload(
            device_id=payload.device_id,
            session_id=session_id,
            heartbeat_interval_sec=10,
            accepted=True,
        )
        await socket.send_json(
            ProtocolEnvelope.wrap(MessageType.DEVICE_REGISTERED, registered).model_dump(mode="json")
        )
        await self._events.publish(
            "device.connected",
            {
                "device_id": record.device_id,
                "device_name": record.device_name,
                "is_simulated": record.is_simulated,
                "platform": record.platform.value,
            },
        )
        logger.info(
            "Registered device %s (platform=%s, simulated=%s)",
            record.device_id,
            record.platform.value,
            record.is_simulated,
        )
        return registered

    async def disconnect_device(self, device_id: str, reason: str = "disconnected") -> None:
        session = self._sessions.pop(device_id, None)
        if session is not None:
            session.record.connection_state = DeviceConnectionState.DISCONNECTED
            self._known_records[device_id] = session.record

        # Fail any in-flight commands for this device immediately
        for cmd_id, pending in list(self._pending.items()):
            if pending.device_id == device_id:
                self._pending.pop(cmd_id, None)
                err = DeviceDisconnectedError(f"Device '{device_id}' disconnected: {reason}")
                if not pending.ack_future.done():
                    pending.ack_future.set_exception(err)
                if pending.capture_future and not pending.capture_future.done():
                    pending.capture_future.set_exception(err)

        await self._events.publish(
            "device.disconnected", {"device_id": device_id, "reason": reason}
        )
        logger.info("Disconnected device %s (%s)", device_id, reason)

    async def handle_incoming_message(
        self,
        raw_message: dict[str, Any],
        socket: DeviceSocket,
        *,
        header_token: str | None = None,
        registered_device_id: str | None = None,
    ) -> str | None:
        """Validate and process an incoming device WebSocket envelope."""
        envelope = validate_envelope_dict(raw_message)

        if envelope.message_type == MessageType.DEVICE_REGISTER:
            reg_payload = DeviceRegisterPayload.model_validate(envelope.payload)
            await self.register_device(reg_payload, socket, header_token=header_token)
            return reg_payload.device_id

        if registered_device_id is None or registered_device_id not in self._sessions:
            raise AuthorizationError("Device must register before sending messages")

        if envelope.message_type == MessageType.DEVICE_HEARTBEAT:
            hb = DeviceHeartbeatPayload.model_validate(envelope.payload)
            if hb.device_id != registered_device_id:
                raise AuthorizationError("Heartbeat device_id does not match registered session")
            await self._handle_heartbeat(hb, socket)
            return registered_device_id

        if envelope.message_type == MessageType.COMMAND_ACK:
            ack = CommandAckPayload.model_validate(envelope.payload)
            await self._handle_command_ack(registered_device_id, ack)
            return registered_device_id

        if envelope.message_type == MessageType.CAPTURE_RESULT:
            cap = CaptureResultPayload.model_validate(envelope.payload)
            if cap.device_id != registered_device_id:
                raise AuthorizationError("Capture device_id does not match registered session")
            await self._handle_capture_result(cap)
            return registered_device_id

        if envelope.message_type == MessageType.PREVIEW_FRAME:
            frame = PreviewFramePayload.model_validate(envelope.payload)
            if frame.device_id != registered_device_id:
                raise AuthorizationError("Preview device_id does not match registered session")
            await self._handle_preview_frame(frame)
            return registered_device_id

        return registered_device_id

    async def _handle_heartbeat(
        self, payload: DeviceHeartbeatPayload, socket: DeviceSocket
    ) -> None:
        session = self._sessions.get(payload.device_id)
        if session is None:
            return
        session.record.last_heartbeat_utc = datetime.now(UTC)
        session.record.connection_state = DeviceConnectionState.CONNECTED
        session.record.battery_pct = payload.battery_pct
        session.record.thermal_status = payload.thermal_status
        session.record.current_settings = payload.current_settings
        session.record.capabilities.active_camera_id = payload.active_camera_id
        ack = DeviceHeartbeatAckPayload()
        await socket.send_json(
            ProtocolEnvelope.wrap(MessageType.DEVICE_HEARTBEAT_ACK, ack).model_dump(mode="json")
        )

    async def _handle_command_ack(self, device_id: str, ack: CommandAckPayload) -> None:
        session = self._sessions.get(device_id)
        if session is not None:
            if ack.applied_settings is not None:
                session.record.current_settings = ack.applied_settings
            if ack.capabilities is not None:
                session.record.capabilities = ack.capabilities
            session.record.last_heartbeat_utc = datetime.now(UTC)

        pending = self._pending.get(ack.command_id)
        if pending is None:
            return
        if not pending.ack_future.done():
            pending.ack_future.set_result(ack)
        if ack.status != CommandStatus.SUCCEEDED:
            self._pending.pop(ack.command_id, None)
            if pending.capture_future and not pending.capture_future.done():
                pending.capture_future.set_exception(
                    CommandExecutionError(
                        ack.error_message or f"Command {ack.command_id} {ack.status.value}",
                        status=ack.status,
                        error_code=ack.error_code,
                        command_id=ack.command_id,
                    )
                )
        elif pending.capture_future is None:
            self._pending.pop(ack.command_id, None)

    async def _handle_capture_result(self, payload: CaptureResultPayload) -> None:
        raw_bytes = self._auth.decode_and_verify_image(payload.image_base64, payload.sha256)
        saved_path = self._db.image_store.save_image(
            payload.capture_id, payload.mime_type, raw_bytes
        )
        session = self._sessions.get(payload.device_id)
        if session is not None:
            session.record.latest_capture_id = payload.capture_id
            session.record.current_settings = payload.camera_settings

        record = CaptureRecord(
            capture_id=payload.capture_id,
            command_id=payload.command_id,
            device_id=payload.device_id,
            is_simulated=payload.is_simulated,
            mime_type=payload.mime_type,
            width=payload.width,
            height=payload.height,
            file_path=str(saved_path),
            image_url=f"/api/v1/captures/{payload.capture_id}/image",
            sha256=payload.sha256,
            size_bytes=len(raw_bytes),
            camera_settings=payload.camera_settings,
            captured_at_device_utc=payload.captured_at_device_utc,
            received_at_server_utc=datetime.now(UTC),
        )
        await self._db.save_capture(record)

        pending = self._pending.pop(payload.command_id, None)
        if pending and pending.capture_future and not pending.capture_future.done():
            pending.capture_future.set_result(record)

        await self._events.publish(
            "capture.received",
            {
                "capture_id": record.capture_id,
                "device_id": record.device_id,
                "is_simulated": record.is_simulated,
                "width": record.width,
                "height": record.height,
                "image_url": record.image_url,
            },
        )

    async def _handle_preview_frame(self, payload: PreviewFramePayload) -> None:
        session = self._sessions.get(payload.device_id)
        if session is None:
            return
        # Throttle previews to at most 2 FPS to control bandwidth
        now_mono = time.monotonic()
        if now_mono - session.last_preview_monotonic < 0.5:
            return
        # Bound preview frame size to <= 512 KB base64
        if len(payload.image_base64) > 700_000:
            return
        session.last_preview_monotonic = now_mono
        session.latest_preview = payload
        session.record.latest_preview_at_utc = datetime.now(UTC)

    def list_devices(self, *, connected_only: bool = False) -> list[DeviceRecord]:
        now = datetime.now(UTC)
        results: list[DeviceRecord] = []
        for dev_id, record in self._known_records.items():
            if dev_id in self._sessions:
                age = (now - record.last_heartbeat_utc).total_seconds()
                if age > self._settings.heartbeat_timeout_sec:
                    record.connection_state = DeviceConnectionState.STALE
                else:
                    record.connection_state = DeviceConnectionState.CONNECTED
            else:
                record.connection_state = DeviceConnectionState.DISCONNECTED
            if connected_only and record.connection_state == DeviceConnectionState.DISCONNECTED:
                continue
            results.append(record.model_copy(deep=True))
        return results

    def get_device(self, device_id: str) -> DeviceRecord:
        record = self._known_records.get(device_id)
        if record is None:
            raise DeviceNotFoundError(f"Unknown device '{device_id}'")
        return record.model_copy(deep=True)

    def get_latest_preview(self, device_id: str) -> PreviewFramePayload | None:
        session = self._sessions.get(device_id)
        return session.latest_preview if session else None

    async def send_command(
        self,
        device_id: str,
        command_type: CommandType,
        params: dict[str, Any] | None = None,
        *,
        timeout_ms: int | None = None,
        max_retries: int = 1,
        idempotency_key: str | None = None,
    ) -> CommandExecutionRecord:
        """Send a capability-validated command and await device acknowledgement."""
        if idempotency_key and idempotency_key in self._processed_idempotency_keys:
            return self._processed_idempotency_keys[idempotency_key]

        session = self._sessions.get(device_id)
        if session is None:
            if device_id in self._known_records:
                raise DeviceDisconnectedError(f"Device '{device_id}' is disconnected")
            raise DeviceNotFoundError(f"Unknown device '{device_id}'")

        cmd_params = params or {}
        # Enforce hardware capabilities BEFORE sending across the wire
        self._auth.validate_command_against_capabilities(
            command_type, cmd_params, session.record.capabilities
        )

        effective_timeout_ms = timeout_ms or self._settings.default_command_timeout_ms
        attempt = 0
        last_error: Exception | None = None

        while attempt <= max_retries:
            attempt += 1
            command_id = str(uuid4())
            idem_key = idempotency_key or str(uuid4())
            req = CommandRequestPayload(
                command_id=command_id,
                idempotency_key=idem_key,
                command_type=command_type,
                params=cmd_params,
                timeout_ms=effective_timeout_ms,
            )
            loop = asyncio.get_running_loop()
            ack_future: asyncio.Future[CommandAckPayload] = loop.create_future()
            self._pending[command_id] = _PendingCommand(
                command_id=command_id,
                device_id=device_id,
                command_type=command_type,
                ack_future=ack_future,
            )
            started_mono = time.monotonic()

            async with self._global_semaphore, session.command_lock:
                try:
                    await session.socket.send_json(
                        ProtocolEnvelope.wrap(MessageType.COMMAND_REQUEST, req).model_dump(
                            mode="json"
                        )
                    )
                    ack = await asyncio.wait_for(ack_future, timeout=effective_timeout_ms / 1000.0)
                except TimeoutError as exc:
                    self._pending.pop(command_id, None)
                    last_error = CommandExecutionError(
                        f"Command {command_type.value} timed out after {effective_timeout_ms}ms "
                        f"on device '{device_id}'",
                        status=CommandStatus.TIMEOUT,
                        error_code="COMMAND_TIMEOUT",
                        command_id=command_id,
                    )
                    if attempt <= max_retries:
                        continue
                    raise last_error from exc
                except DeviceDisconnectedError:
                    self._pending.pop(command_id, None)
                    raise
                except Exception as exc:
                    self._pending.pop(command_id, None)
                    last_error = exc
                    if attempt <= max_retries:
                        continue
                    raise

            duration_ms = (time.monotonic() - started_mono) * 1000.0
            exec_record = CommandExecutionRecord(
                command_id=command_id,
                device_id=device_id,
                command_type=command_type,
                params=cmd_params,
                status=ack.status,
                error_code=ack.error_code,
                error_message=ack.error_message,
                applied_settings=ack.applied_settings,
                duration_ms=ack.duration_ms or duration_ms,
                issued_at_utc=req.issued_at_utc,
                completed_at_utc=ack.executed_at_utc,
            )
            if idempotency_key:
                self._processed_idempotency_keys[idempotency_key] = exec_record

            if ack.status != CommandStatus.SUCCEEDED:
                raise CommandExecutionError(
                    ack.error_message
                    or f"Device '{device_id}' reported {ack.status.value} for {command_type.value}",
                    status=ack.status,
                    error_code=ack.error_code,
                    command_id=command_id,
                )

            await self._events.publish(
                "device.command_succeeded",
                {
                    "device_id": device_id,
                    "command_type": command_type.value,
                    "command_id": command_id,
                    "applied_settings": (
                        ack.applied_settings.model_dump(mode="json")
                        if ack.applied_settings
                        else None
                    ),
                },
            )
            return exec_record

        assert last_error is not None
        raise last_error

    async def capture_image(
        self,
        device_id: str,
        *,
        experiment_id: str | None = None,
        iteration: int = 0,
        timeout_ms: int | None = None,
    ) -> CaptureRecord:
        """Issue capture_image command and wait for verified ack + image bytes."""
        session = self._sessions.get(device_id)
        if session is None:
            if device_id in self._known_records:
                raise DeviceDisconnectedError(f"Device '{device_id}' is disconnected")
            raise DeviceNotFoundError(f"Unknown device '{device_id}'")

        effective_timeout_ms = timeout_ms or self._settings.default_command_timeout_ms
        command_id = str(uuid4())
        req = CommandRequestPayload(
            command_id=command_id,
            idempotency_key=str(uuid4()),
            command_type=CommandType.CAPTURE_IMAGE,
            params={},
            timeout_ms=effective_timeout_ms,
        )
        loop = asyncio.get_running_loop()
        ack_future: asyncio.Future[CommandAckPayload] = loop.create_future()
        capture_future: asyncio.Future[CaptureRecord] = loop.create_future()
        self._pending[command_id] = _PendingCommand(
            command_id=command_id,
            device_id=device_id,
            command_type=CommandType.CAPTURE_IMAGE,
            ack_future=ack_future,
            capture_future=capture_future,
        )

        async with self._global_semaphore, session.command_lock:
            try:
                await session.socket.send_json(
                    ProtocolEnvelope.wrap(MessageType.COMMAND_REQUEST, req).model_dump(mode="json")
                )
                timeout_sec = effective_timeout_ms / 1000.0
                ack = await asyncio.wait_for(ack_future, timeout=timeout_sec)
                if ack.status != CommandStatus.SUCCEEDED:
                    raise CommandExecutionError(
                        ack.error_message or f"Capture failed with status {ack.status.value}",
                        status=ack.status,
                        error_code=ack.error_code,
                        command_id=command_id,
                    )
                capture = await asyncio.wait_for(capture_future, timeout=timeout_sec)
            except TimeoutError as exc:
                self._pending.pop(command_id, None)
                raise CommandExecutionError(
                    f"Capture timed out after {effective_timeout_ms}ms on device '{device_id}'",
                    status=CommandStatus.TIMEOUT,
                    error_code="CAPTURE_TIMEOUT",
                    command_id=command_id,
                ) from exc

        if experiment_id is not None or iteration != 0:
            capture.experiment_id = experiment_id
            capture.iteration = iteration
            await self._db.save_capture(capture)
        return capture

    async def capture_multiple_devices(
        self,
        device_ids: list[str],
        *,
        experiment_id: str | None = None,
        iteration: int = 0,
        timeout_ms: int | None = None,
    ) -> CoordinatedCaptureResult:
        """Dispatch asynchronous capture requests across multiple devices and record sync spread."""
        dispatch_started = datetime.now(UTC)

        async def _capture_one(dev_id: str) -> tuple[str, CaptureRecord | None, str | None]:
            try:
                rec = await self.capture_image(
                    dev_id,
                    experiment_id=experiment_id,
                    iteration=iteration,
                    timeout_ms=timeout_ms,
                )
                return dev_id, rec, None
            except Exception as exc:
                return dev_id, None, str(exc)

        results = await asyncio.gather(*(_capture_one(d) for d in device_ids))
        dispatch_completed = datetime.now(UTC)

        captures: list[CaptureRecord] = []
        failed: dict[str, str] = {}
        for dev_id, rec, err in results:
            if rec is not None:
                captures.append(rec)
            else:
                failed[dev_id] = err or "Unknown capture failure"

        device_spread_ms: float | None = None
        server_spread_ms: float | None = None
        sync_uncertainty_ms: float | None = None
        if len(captures) >= 2:
            dev_ts = [c.captured_at_device_utc.timestamp() * 1000.0 for c in captures]
            srv_ts = [c.received_at_server_utc.timestamp() * 1000.0 for c in captures]
            device_spread_ms = round(max(dev_ts) - min(dev_ts), 3)
            server_spread_ms = round(max(srv_ts) - min(srv_ts), 3)
            # Conservative software synchronization uncertainty bound
            sync_uncertainty_ms = round(max(device_spread_ms, server_spread_ms), 3)

        return CoordinatedCaptureResult(
            requested_device_ids=list(device_ids),
            captures=captures,
            failed_devices=failed,
            dispatch_started_utc=dispatch_started,
            dispatch_completed_utc=dispatch_completed,
            device_timestamp_spread_ms=device_spread_ms,
            server_receipt_spread_ms=server_spread_ms,
            sync_uncertainty_ms=sync_uncertainty_ms,
        )

    async def refresh_capabilities(self, device_id: str) -> DeviceCapabilities:
        await self.send_command(device_id, CommandType.GET_CAPABILITIES, {})
        return self.get_device(device_id).capabilities


__all__ = [
    "AuthorizationError",
    "AuthorizationPolicy",
    "CapabilityViolationError",
    "CommandExecutionError",
    "DeviceDisconnectedError",
    "DeviceNotFoundError",
    "DeviceService",
    "DeviceSocket",
]
