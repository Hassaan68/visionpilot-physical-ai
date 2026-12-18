"""JSON Schema + Pydantic validation helpers for VisionPilot protocol v1.0.0."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, ValidationError as JsonSchemaValidationError
from pydantic import ValidationError as PydanticValidationError

from visionpilot_protocol.models import (
    CaptureResultPayload,
    CommandAckPayload,
    CommandRequestPayload,
    DeviceHeartbeatPayload,
    DeviceRegisterPayload,
    MessageType,
    ProtocolEnvelope,
)

SCHEMAS_DIR = Path(__file__).resolve().parents[3] / "schemas" / "v1"

SCHEMA_FILE_BY_MESSAGE_TYPE: dict[MessageType, str] = {
    MessageType.DEVICE_REGISTER: "device-register.schema.json",
    MessageType.DEVICE_HEARTBEAT: "device-heartbeat.schema.json",
    MessageType.COMMAND_REQUEST: "command-request.schema.json",
    MessageType.COMMAND_ACK: "command-ack.schema.json",
    MessageType.CAPTURE_RESULT: "capture-result.schema.json",
}

PYDANTIC_MODEL_BY_MESSAGE_TYPE = {
    MessageType.DEVICE_REGISTER: DeviceRegisterPayload,
    MessageType.DEVICE_HEARTBEAT: DeviceHeartbeatPayload,
    MessageType.COMMAND_REQUEST: CommandRequestPayload,
    MessageType.COMMAND_ACK: CommandAckPayload,
    MessageType.CAPTURE_RESULT: CaptureResultPayload,
}


class ProtocolValidationError(ValueError):
    """Raised when a protocol message fails JSON Schema or Pydantic validation."""


@lru_cache(maxsize=16)
def load_json_schema(filename: str) -> dict[str, Any]:
    schema_path = SCHEMAS_DIR / filename
    if not schema_path.exists():
        raise FileNotFoundError(f"Protocol schema not found: {schema_path}")
    return json.loads(schema_path.read_text(encoding="utf-8"))


def validate_payload_schema(message_type: MessageType, payload: dict[str, Any]) -> None:
    schema_file = SCHEMA_FILE_BY_MESSAGE_TYPE.get(message_type)
    if schema_file is None:
        return
    validator = Draft202012Validator(load_json_schema(schema_file))
    try:
        validator.validate(payload)
    except JsonSchemaValidationError as exc:
        raise ProtocolValidationError(
            f"JSON Schema validation failed for {message_type.value}: {exc.message}"
        ) from exc


def validate_envelope_dict(raw_data: dict[str, Any]) -> ProtocolEnvelope:
    """Validate an envelope dict against both JSON Schema and Pydantic models."""
    envelope_validator = Draft202012Validator(load_json_schema("envelope.schema.json"))
    try:
        envelope_validator.validate(raw_data)
        envelope = ProtocolEnvelope.model_validate(raw_data)
    except (JsonSchemaValidationError, PydanticValidationError) as exc:
        raise ProtocolValidationError(f"Invalid protocol envelope: {exc}") from exc

    validate_payload_schema(envelope.message_type, envelope.payload)

    model_cls = PYDANTIC_MODEL_BY_MESSAGE_TYPE.get(envelope.message_type)
    if model_cls is not None:
        try:
            model_cls.model_validate(envelope.payload)
        except PydanticValidationError as exc:
            raise ProtocolValidationError(
                f"Invalid payload for {envelope.message_type.value}: {exc}"
            ) from exc

    return envelope
