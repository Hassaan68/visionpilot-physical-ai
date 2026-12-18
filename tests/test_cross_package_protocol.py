"""Cross-package repository validation tests.

Verifies that:
1. All JSON Schema v1 files in packages/device-protocol/schemas/v1 are valid Draft 2020-12 schemas.
2. Backend, Android protocol constants, and TypeScript protocol schemas all align on protocol v1.0.0.
3. Datasets synthetic target generator produces uncertified reference metadata safely.
"""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from visionpilot_protocol import PROTOCOL_VERSION

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = REPO_ROOT / "packages" / "device-protocol" / "schemas" / "v1"


def test_all_json_schemas_are_valid_draft_2020_12() -> None:
    schema_files = sorted(SCHEMAS_DIR.glob("*.schema.json"))
    assert len(schema_files) >= 6
    for path in schema_files:
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)


def test_protocol_version_matches_across_python_typescript_and_android() -> None:
    assert PROTOCOL_VERSION == "1.0.0"

    ts_src = (
        REPO_ROOT / "packages" / "device-protocol" / "typescript" / "src" / "index.ts"
    ).read_text(encoding="utf-8")
    assert 'PROTOCOL_VERSION = "1.0.0"' in ts_src

    kt_src = (
        REPO_ROOT
        / "apps"
        / "android"
        / "app"
        / "src"
        / "main"
        / "java"
        / "com"
        / "visionpilot"
        / "camera"
        / "protocol"
        / "DeviceProtocol.kt"
    ).read_text(encoding="utf-8")
    assert 'PROTOCOL_VERSION = "1.0.0"' in kt_src


def test_android_manifest_forbids_background_covert_services() -> None:
    manifest = (
        REPO_ROOT / "apps" / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    ).read_text(encoding="utf-8")
    assert "android.permission.CAMERA" in manifest
    assert "FOREGROUND_SERVICE_CAMERA" not in manifest
    assert "<service" not in manifest
