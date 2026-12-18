# VisionPilot Development Log

This file records architectural decisions, completed implementation phases, verification results, and honest limitations for **VisionPilot — Agentic Multi-Camera Calibration and Imaging Framework**.

## Architecture Decisions

1. **Monorepo Organization**:
   - `packages/device-protocol`: Single source of truth for the versioned v1.0.0 WebSocket/JSON communication protocol (Draft 2020-12 JSON Schemas, Python Pydantic package `visionpilot-protocol`, and TypeScript Zod schemas).
   - `apps/backend`: Python 3.12 FastAPI server organized by clean layers (`domain`, `cv`, `devices`, `simulator`, `agent`, `persistence`, `services`, `api`).
   - `packages/mcp-server`: Official `FastMCP` server reusing `apps/backend`'s `DeviceService`, `ImageQualityAnalyzer`, and `AuthorizationPolicy` directly—never duplicating device-control logic or exposing shell execution.
   - `apps/android`: Native Kotlin + Jetpack Compose + CameraX application speaking protocol v1.0.0 over OkHttp WebSockets with explicit user consent, visible preview, truthful hardware capability reporting, and bounded exponential backoff reconnect.
   - `apps/web`: Next.js 15 + React 19 + strict TypeScript + Tailwind CSS + TanStack Query + Recharts + Zod research dashboard with explicit simulation vs. physical mode labelling.
   - `experiments` & `datasets`: Reproducible benchmarking harness comparing `standard_capture`, `deterministic_controller`, and `langgraph_agent`, plus synthetic optical target generation with explicit uncertified caveats.

2. **Physical AI Correctness & Grounding**:
   - All image quality measurements are computed deterministically using OpenCV, NumPy, SciPy, and scikit-image.
   - LiteLLM is imported lazily with `LITELLM_LOCAL_MODEL_COST_MAP=True` so offline tests and `mock` LLM mode never perform network requests or stall at import time.
   - The LLM/LangGraph agent cannot fabricate metric values, bypass device capability checks, or mark unacknowledged commands as succeeded.
   - Multi-device capture explicitly reports `device_timestamp_spread_ms`, `server_receipt_spread_ms`, and `sync_uncertainty_ms` without claiming hardware shutter genlock.
   - Relative cross-device colour consistency is separated from absolute colour calibration; full-reference metrics and reference CIEDE2000 are never computed without explicit `ReferenceColorPatch` data, and uncertified charts emit an explicit warning.

3. **Security & Local-First Defaults**:
   - Services bind to `127.0.0.1` by default; explicit LAN binding (`0.0.0.0`) is opt-in via `make run-hardware`.
   - Device WebSocket connections require a valid pairing token; protected control and MCP endpoints enforce configured `VISIONPILOT_API_KEY`.
   - Secrets, pairing tokens, and API keys are automatically redacted in structured JSON logs.
   - Image payloads are bounded (`VISIONPILOT_MAX_IMAGE_BYTES`, default 10 MB), verified by SHA-256, and stored under sanitized UUID filenames.

## Phase Tracking

- [x] **Phase 1: Architecture & Technical Design** — Monorepo scaffold, architecture doc, security baseline, `.env.example`.
- [x] **Phase 2: Shared Device Protocol & Backend Core** — JSON Schema v1.0.0, Pydantic/Zod models, FastAPI server, device registry, command dispatcher, SQLite persistence, pairing & API key auth.
- [x] **Phase 3: Computer Vision & Image Quality** — Sharpness (Laplacian + Tenengrad), FFT blur, brightness/exposure distribution, highlight/shadow clipping, RMS contrast, Immerkaer noise, relative cross-device CIE Lab consistency, reference-gated CIEDE2000.
- [x] **Phase 4: Agentic AI & Controllers** — LangGraph `StateGraph`, 11 typed tools, LiteLLM adapter, deterministic baseline controller, standard capture baseline, offline mock LLM mode.
- [x] **Phase 5: Simulated Hardware & Benchmarking** — Protocol-compliant simulated camera adapter (in-process + real TCP WebSocket) covering all 7 scenarios, reproducible benchmark suite outputting JSON, CSV, Markdown, and PNG charts.
- [x] **Phase 6: MCP Server** — `FastMCP` server reusing backend `DeviceService`, `ImageQualityAnalyzer`, and `AuthorizationPolicy`.
- [x] **Phase 7: Native Android Application** — Kotlin + Compose + CameraX 1.4.1 + OkHttp WS client + JUnit tests + Gradle 8.11.1 wrapper + debug APK build.
- [x] **Phase 8: Web Dashboard** — Next.js 15 strict TS dashboard with live WS stream, device capability inspector, optional throttled previews, experiment controls, Recharts graphs, cross-device comparison, history, and Markdown/JSON/CSV report downloads.
- [x] **Phase 9: Automated & E2E Testing** — Backend pytest (18), MCP pytest (3), cross-package pytest (3), web Vitest/RTL (2), Android JUnit (4), Playwright E2E (1).
- [x] **Phase 10: Developer Experience, Docker & CI** — Makefile with all 12 required targets, Dockerfiles, `docker-compose.yml`, GitHub Actions CI.
- [x] **Phase 11: Final Verification & Documentation** — Complete README, docs, LICENSE, CONTRIBUTING, SECURITY, and verified green runs.

## Verification Log

| Check | Command | Result |
| :--- | :--- | :--- |
| Environment Doctor | `bash scripts/doctor.sh` | Passed (Python 3.12.10, uv, Node 26, npm, Docker, adb, JDK 21 JBR, Android SDK API 35) |
| Backend Lint & Typecheck | `uv run --directory apps/backend ruff check src tests && mypy src` | Passed (0 Ruff issues, 0 mypy issues across 27 files) |
| Backend Unit & Integration Tests | `uv run --directory apps/backend pytest -v` | **18 passed, 0 failed** |
| MCP Server Lint & Tests | `uv run --directory packages/mcp-server ruff check src tests && pytest -v` | **3 passed, 0 failed** |
| Cross-Package Protocol Tests | `uv run --directory apps/backend pytest ../../tests -v` | **3 passed, 0 failed** |
| Frontend Typecheck, Lint & Unit Tests | `npm --prefix apps/web run typecheck && lint && test` | **2 passed, 0 failed** (0 TS errors, 0 ESLint warnings) |
| Frontend Production Build | `npm --prefix apps/web run build` | **Passed** (Next.js 15 static + client build) |
| Android JUnit Tests & Debug APK | `./apps/android/gradlew -p apps/android testDebugUnitTest assembleDebug --no-daemon` | **4 passed, 0 failed** (`BUILD SUCCESSFUL`, `app-debug.apk` built) |
| Full Monorepo Verify | `make verify` | **Passed (exit code 0)** |
| Simulated TCP WebSocket Verification | `make verify-sim` | **Passed** (single-camera EV recovery + multi-camera ΔE00 27.74 → 4.19 + MD/JSON/CSV reports) |
| Simulated Benchmark Suite | `uv run --directory apps/backend python ../../experiments/run_benchmark.py` | **Passed** (`standard_capture`: 0%, `deterministic_controller`: 80%, `langgraph_agent` mock: 80%, 5 scenarios) |
| Playwright End-to-End Test | `bash scripts/run_e2e.sh` | **1 passed, 0 failed** (device spawn → LangGraph experiment → report & download verification) |

## Known Limitations

1. **Physical Smartphone Validation Pending Real Hardware**: The native Android app compiles (`app-debug.apk`) and passes JVM unit tests (`CommandDispatcherTest`), and the entire protocol + closed-loop pipeline is verified over real TCP WebSockets via the optical simulator. No physical Android phone was connected during automated validation; follow `docs/android-setup.md` to validate on physical hardware.
2. **Live Paid LLM Validation**: Automated test suites and `make verify-sim` use `VISIONPILOT_LLM_MODE=mock` so no external paid LLM API key or internet access is required. Live LiteLLM execution (`VISIONPILOT_LLM_MODE=litellm`) requires configuring a server-side provider API key in `.env`.
3. **No Hardware Shutter Genlock**: Multi-device capture over Wi-Fi WebSockets reports measured software synchronization uncertainty (`sync_uncertainty_ms`) and does not claim sub-millisecond hardware synchronization.
4. **Relative Colour Consistency vs. Certified Calibration**: CameraX does not expose manual per-channel white-balance gains, and synthetic/home-printed targets are explicitly tagged `is_certified_reference=false`. Absolute colorimetric validation requires a certified target under controlled illumination.
5. **Docker Image Build Not Executed**: Dockerfiles and `docker-compose.yml` are provided and validated syntactically, though `docker compose build` was not run against the local Docker daemon in this verification pass.
