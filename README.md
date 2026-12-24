<p align="center">
  <img src="docs/assets/hero-banner.svg" alt="VisionPilot — Agentic Multi-Camera Calibration and Imaging Framework" width="100%"/>
</p>

<h1 align="center">VisionPilot</h1>

<p align="center">
  <strong>Agentic Multi-Camera Calibration and Imaging Framework</strong><br/>
  A Physical AI system combining LangGraph orchestration, deterministic computer vision, native Android CameraX control, MCP tooling, and reproducible hardware simulation.
</p>

<p align="center">
  <a href="https://github.com/Hassaan68/visionpilot-physical-ai/actions/workflows/ci.yml">
    <img src="https://github.com/Hassaan68/visionpilot-physical-ai/actions/workflows/ci.yml/badge.svg" alt="CI Status"/>
  </a>
  <a href="https://m8ven.ai/mcp/hassaan68/30days-of-agentic-ai?s=docs" rel="noopener"><img src="https://m8ven.ai/badge/mcp/hassaan68/30days-of-agentic-ai" alt="M8ven Score" height="20"></a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-0284c7.svg" alt="License: MIT"/>
  </a>
  <a href="https://doi.org/10.5281/zenodo.25510787">
    <img src="https://zenodo.org/badge/github/1501425951.svg" alt="DOI"/>
  </a>
  
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12"/>
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/LangGraph-StateGraph-6366f1" alt="LangGraph"/>
  <img src="https://img.shields.io/badge/OpenCV-4.10+-5C3EE8?logo=opencv&logoColor=white" alt="OpenCV"/>
  <img src="https://img.shields.io/badge/Next.js-15-000000?logo=next.js&logoColor=white" alt="Next.js 15"/>
  <img src="https://img.shields.io/badge/Android-Kotlin%20%2B%20CameraX-3DDC84?logo=android&logoColor=white" alt="Android Kotlin CameraX"/>
  <img src="https://img.shields.io/badge/MCP-FastMCP-a855f7" alt="MCP Server"/>
</p>

<p align="center">
  <em>Simulated end-to-end acquisition experiment captured directly from the live VisionPilot dashboard and backend (SIMULATION MODE).</em>
</p>

<p align="center">
  <img src="docs/assets/dashboard-experiment-demo.gif" alt="VisionPilot Live Simulated Acquisition Experiment Demo" width="96%"/>
</p>

---

## Table of Contents

1. [Overview](#overview)
2. [Key Capabilities](#key-capabilities)
3. [How the Physical AI Loop Works](#how-the-physical-ai-loop-works)
4. [System Architecture](#system-architecture)
5. [Technology Stack](#technology-stack)
6. [Repository Structure](#repository-structure)
7. [Computer Vision and Research Methodology](#computer-vision-and-research-methodology)
8. [Agent Architecture](#agent-architecture)
9. [Physical Android Integration](#physical-android-integration)
10. [Dashboard](#dashboard)
11. [Quick Start](#quick-start)
12. [Simulation and Physical Hardware Modes](#simulation-and-physical-hardware-modes)
13. [Experimental Evaluation and Benchmarks](#experimental-evaluation-and-benchmarks)
14. [MCP Integration](#mcp-integration)
15. [API and Device Protocol](#api-and-device-protocol)
16. [Testing and Quality Assurance](#testing-and-quality-assurance)
17. [Security and Privacy](#security-and-privacy)
18. [Known Limitations and Roadmap](#known-limitations-and-roadmap)
19. [Contributing, License and Author](#contributing-license-and-author)

---

## Overview

**VisionPilot** is an open-source Physical AI framework for autonomous, closed-loop camera acquisition across single and multiple Android smartphones (and protocol-compliant simulated cameras). Rather than capturing images passively with default auto-exposure heuristics or relying on an LLM to hallucinate visual quality, VisionPilot closes the physical perception-action loop:

1. **Discover and inspect** actual camera hardware capabilities (exposure compensation bounds, zoom range, autofocus, torch availability, and lenses).
2. **Acquire** real JPEG frames over a versioned WebSocket protocol with SHA-256 integrity verification.
3. **Measure** image quality deterministically using OpenCV, NumPy, SciPy, and scikit-image against configurable, task-specific thresholds.
4. **Decide and act** through a bounded LangGraph agent (or deterministic baseline controller) that issues capability-validated hardware commands and verifies explicit device acknowledgements.
5. **Verify and report** until quality objectives are satisfied or a bounded stopping condition is reached, persisting captures, telemetry, execution traces, and downloadable reports.

### Engineering Problem and Use Cases

Standard smartphone camera capture is optimized for single-shot consumer aesthetics rather than repeatable quantitative imaging. Across heterogeneous phones or challenging lighting, default capture pipelines frequently suffer from highlight clipping, shadow crush, defocus blur, or luminance divergence across multi-camera rigs.

VisionPilot is designed for:

- **Physical AI & Embodied Agent Research**: Studying grounded tool-use agents interacting with noisy, capability-constrained hardware under explicit stopping bounds.
- **Multi-Camera Calibration Prototyping**: Evaluating relative exposure and CIE $L^*a^*b^*$ consistency across coordinated smartphone arrays.
- **Automated Document & Inspection Acquisition**: Enforcing measurable sharpness, luminance, clipping, and noise bounds prior to downstream OCR, metrology, or vision model inference.
- **Reproducible Offline Benchmarking**: Comparing unassisted capture, rule-based control, and LLM-driven control against deterministic optical and fault scenarios before deploying to physical hardware.

---

## Key Capabilities

### Implemented and Verified in This Repository

| Capability | Status | Implementation Highlights |
| :--- | :---: | :--- |
| **Autonomous Closed-Loop Acquisition** | Implemented | Iterative capture → CV evaluation → action → recapture loop with bounded retries and stopping rules |
| **Physical Android CameraX Node** | Implemented (APK built & unit tested; physical handset run pending) | Native Kotlin + Jetpack Compose + CameraX 1.4.1 app with visible preview, explicit consent, capability reporting, EV, AF/AE, zoom, torch, and lens selection |
| **Multi-Device Orchestration** | Implemented | Concurrent WebSocket device sessions, unique command IDs, idempotency keys, timeouts, heartbeats, and software-coordinated multi-camera capture with `sync_uncertainty_ms` |
| **LangGraph Agent Workflows** | Implemented | Explicit 5-node `StateGraph` (`AgentGraphState`), 11 typed tools, LiteLLM provider adapter, offline mock LLM mode, token/cost/latency accounting, and full trace persistence |
| **Deterministic Image Quality Evaluation** | Implemented | Laplacian variance, Tenengrad energy, FFT blur ratio, Rec.709 luminance stats, highlight/shadow clipping, RMS contrast, Immerkaer noise, cross-device ΔE00, and reference-gated CIEDE2000 |
| **Camera Capability Discovery & Gating** | Implemented | Backend `AuthorizationPolicy` and Android `CommandDispatcher` reject out-of-range EV/zoom and unsupported torch/AF prior to execution; unsupported settings are never reported as succeeded |
| **Cross-Device Colour Consistency** | Implemented | Pairwise CIE $L^*a^*b^*$ ΔE00, luminance spread, contrast delta, sharpness ratio, and RGB white-balance ratio differences explicitly marked as relative consistency |
| **Experimental Reporting & Exports** | Implemented | SQLite persistence of captures, settings before/after, traces, comparisons, and downloadable Markdown, JSON, and CSV reports |
| **MCP Server Integration** | Implemented | `FastMCP` server (`packages/mcp-server`) exposing 10 validated tools by reusing backend `DeviceService`, `ImageQualityAnalyzer`, and `AuthorizationPolicy` directly |
| **Hardware Simulation Suite** | Implemented | Protocol-compliant optical & fault simulator (`underexposed`, `overexposed`, `blurry`, `color_variation_a/b`, `device_disconnect`, `unsupported_operation`, `command_timeout`) |
| **Deterministic Baseline Controllers** | Implemented | `standard_capture` (no intervention) and `deterministic_controller` (rule-based closed-loop policy) using the identical tool and CV stack |
| **Real-Time Monitoring Dashboard** | Implemented | Next.js 15 strict TypeScript UI with live WebSocket event stream, optional ≤2 FPS preview, Recharts graphs, experiment lifecycle controls, and explicit Simulation vs. Physical banners |
| **Failure Handling & Safe Execution** | Implemented | Command timeouts, disconnect cleanup, cancellation events, consecutive error limits, secret-redacting JSON logs, SHA-256 verification, and 10 MB bounded UUID image storage |

### Planned / Not Yet Implemented

- **Camera2 Manual ISP Controls**: Direct manual ISO, shutter speed, and per-channel white-balance gains beyond CameraX high-level controls.
- **Physical Multi-Phone Benchmark Dataset**: Measured benchmarks across physical heterogeneous Android handsets (e.g., Pixel, Samsung, OnePlus) with certified ColorChecker targets.
- **Hardware-Assisted Triggering / Clock Offset Calibration**: External trigger accessories or NTP/PTP offset estimation to tighten cross-device timestamp bounds.
- **QR-Code Pairing & Built-In TLS Wizard**: Automated LAN pairing QR display in the dashboard and optional local certificate provisioning.

---

## How the Physical AI Loop Works

An ordinary software agent operates on deterministic digital APIs where state transitions are instantaneous and unconstrained by physical optics. A **Physical AI agent** must contend with hardware capability limits, non-linear optical coupling (e.g., increasing exposure compensation raises noise and risks highlight clipping), asynchronous transport latency, partial device failures, and strict safety/consent boundaries.

In VisionPilot, **deterministic computer vision measurements are the sole source of truth**. The LLM cannot invent quality scores, cannot invoke actions outside reported hardware capabilities, and cannot assume a command succeeded without a verified `command.ack` payload.

<p align="center">
  <img src="docs/assets/agentic-feedback-loop.gif" alt="VisionPilot Physical AI Closed-Loop Feedback Animation (Simulation)" width="90%"/>
</p>

```mermaid
flowchart LR
    A["Discover Devices &amp; Capabilities"] --> B["Capture Frame(s)"]
    B --> C["Deterministic CV Quality Eval"]
    C --> D{"Objective Met or<br/>Stop Condition?"}
    D -- "No" --> E["Select Valid Corrective Action<br/>(LangGraph or Deterministic)"]
    E --> F["Capability-Checked Command<br/>&amp; Verified Ack"]
    F --> B
    D -- "Yes" --> G["Persist &amp; Export Report<br/>(Markdown / JSON / CSV)"]
```

---

## System Architecture

<p align="center">
  <img src="docs/assets/system-architecture.svg" alt="VisionPilot System Architecture Diagram" width="100%"/>
</p>

### 1. Overall System Architecture

```mermaid
flowchart TB
    subgraph Devices["Camera Nodes (Protocol v1.0.0)"]
        AND["Android App<br/>Kotlin + Compose + CameraX"]
        SIM["Simulated Camera Adapter<br/>Optical &amp; Fault Scenarios"]
    end

    subgraph Backend["Backend (Python 3.12 / FastAPI)"]
        AUTH["AuthorizationPolicy<br/>Pairing, API Key, Capabilities"]
        ORCH["DeviceService<br/>Registry, Dispatch, Multi-Capture"]
        CV["ImageQualityAnalyzer<br/>OpenCV, NumPy, SciPy, skimage"]
        AGENT["VisionPilotAgentRunner<br/>LangGraph StateGraph + Policies"]
        DB["VisionPilotDatabase<br/>SQLite + Safe ImageStore"]
    end

    subgraph Surfaces["Operator &amp; Tool Interfaces"]
        WEB["Next.js 15 Dashboard<br/>REST + WS /ws/events"]
        MCP["FastMCP Server<br/>10 Validated Tools"]
        BENCH["Benchmarking Runner<br/>JSON / CSV / Charts"]
    end

    AND <-->|"WS /ws/devices"| AUTH
    SIM <-->|"WS /ws/devices"| AUTH
    AUTH <--> ORCH
    ORCH --> DB
    AGENT --> ORCH
    AGENT --> CV
    AGENT --> DB
    WEB <-->|"HTTP /api/v1 + WS"| ORCH
    WEB <-->|"Experiments &amp; Reports"| AGENT
    MCP --> ORCH
    MCP --> CV
    BENCH --> AGENT
```

### 2. LangGraph Execution Workflow

```mermaid
flowchart TD
    START(["START"]) --> DISC["discover_and_inspect<br/>discover_devices + get_device_capabilities"]
    DISC -->|"valid devices"| ACQ["acquire_and_evaluate<br/>capture_image / capture_multiple_devices<br/>evaluate_image_quality + compare_device_images"]
    DISC -->|"no devices / error / cancelled"| FIN["finalize_report<br/>generate_experiment_report"]
    ACQ --> DEC["decide_actions<br/>Check thresholds, stop bounds &amp; invoke planner"]
    DEC -->|"planned_actions non-empty"| ACT["execute_actions<br/>set_exposure / trigger_autofocus / set_zoom / set_torch"]
    DEC -->|"objective_met / max_iterations /<br/>no_feasible_action / baseline / cancelled"| FIN
    ACT -->|"continue"| ACQ
    ACT -->|"device_error_limit / cancelled"| FIN
    FIN --> DONE(["END"])
```

### 3. Device Communication Sequence

```mermaid
sequenceDiagram
    participant C as Camera Node (Android / Sim)
    participant B as Backend (DeviceService)
    participant A as Agent / API / MCP

    C->>B: WS Connect (X-VisionPilot-Pairing-Token)
    C->>B: device.register (capabilities, current_settings, is_simulated)
    B-->>C: device.registered (session_id, heartbeat_interval_sec=10)
    loop Every 10s
        C->>B: device.heartbeat (battery, thermal, active_camera, settings)
        B-->>C: device.heartbeat_ack (server_timestamp_utc)
    end
    A->>B: send_command / capture_image
    B->>B: AuthorizationPolicy.validate_command_against_capabilities()
    B->>C: command.request (command_id, idempotency_key, timeout_ms)
    C-->>B: command.ack (status, applied_settings, duration_ms)
    opt If capture_image succeeded
        C-->>B: capture.result (image_base64, sha256, metadata, device timestamp)
        B->>B: Verify byte limit &amp; SHA-256, save UUID file, insert SQLite row
    end
    B-->>A: Verified CommandExecutionRecord / CaptureRecord
```

### 4. Multi-Camera Acquisition Flow

```mermaid
flowchart LR
    REQ["capture_multiple_devices(device_ids)"] --> FAN["asyncio.gather Concurrent Dispatch"]
    FAN --> D1["Device 1<br/>capture_image"]
    FAN --> D2["Device 2<br/>capture_image"]
    FAN --> DN["Device N<br/>capture_image"]
    D1 --> AGG["CoordinatedCaptureResult"]
    D2 --> AGG
    DN --> AGG
    AGG --> SYNC["Compute Timestamp Spreads<br/>device_timestamp_spread_ms<br/>server_receipt_spread_ms<br/>sync_uncertainty_ms"]
    SYNC --> CMP["compare_device_images<br/>Pairwise Relative CIE Lab dE00"]
```

### 5. Image Quality Evaluation Pipeline

```mermaid
flowchart LR
    IMG["Verified JPEG / PNG"] --> DEC["Decode BGR -> sRGB &amp; Rec.709 Y"]
    DEC --> SHARP["Sharpness &amp; Blur<br/>Laplacian Var, Tenengrad, FFT HF Ratio"]
    DEC --> EXP["Exposure &amp; Clipping<br/>Mean, Median, P5/P95, Skew, Hi/Lo Clip %"]
    DEC --> CN["Contrast &amp; Noise<br/>RMS Std, P95-P5, Immerkaer 3x3 Sigma"]
    DEC --> COL["Colour Stats<br/>Mean RGB &amp; Mean CIE Lab"]
    COL --> REF{"Explicit Reference<br/>Patches Supplied?"}
    REF -- "Yes" --> DE["CIEDE2000 per ROI<br/>+ Certification Flag/Warning"]
    REF -- "No" --> NOREF["reference_ciede2000 = null"]
    SHARP --> GATE["Compare vs. QualityThresholds"]
    EXP --> GATE
    CN --> GATE
    DE --> GATE
    NOREF --> GATE
    GATE --> OUT["ImageQualityMetrics<br/>meets_objective + failing_criteria"]
```

### 6. Experiment Lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: POST /api/v1/experiments
    pending --> running: Background task starts VisionPilotAgentRunner
    running --> completed: objective_met / max_iterations / no_feasible_action / baseline
    running --> cancelled: POST /api/v1/experiments/{id}/cancel
    running --> failed: Unhandled error or no_devices_available with 0 captures
    completed --> pending: POST /api/v1/experiments/{id}/restart (new experiment_id)
    cancelled --> pending: POST /api/v1/experiments/{id}/restart (new experiment_id)
    failed --> pending: POST /api/v1/experiments/{id}/restart (new experiment_id)
```

---

## Technology Stack

| Layer | Technologies (Verified in Repository) |
| :--- | :--- |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, AsyncIO, WebSockets, SQLAlchemy 2 (async), aiosqlite (SQLite), httpx, `uv` lockfile management |
| **Agentic AI** | LangGraph (`StateGraph`), langchain-core, LiteLLM (lazy-loaded with server-side API keys), deterministic mock LLM planner, rule-based baseline controller |
| **Computer Vision & Plotting** | OpenCV (`opencv-python-headless`), NumPy, SciPy, scikit-image (`rgb2lab`, `deltaE_ciede2000`), Pillow, Matplotlib |
| **Protocol & MCP** | Draft 2020-12 JSON Schema (`jsonschema`), Pydantic v2 (`visionpilot-protocol`), Zod v3, official Python MCP SDK (`mcp` / `FastMCP`) |
| **Frontend Dashboard** | Next.js 15 (App Router), React 19, TypeScript 5 (strict mode + `noUncheckedIndexedAccess`), Tailwind CSS v4, Zod, TanStack Query v5, Recharts, Lucide React |
| **Native Android** | Kotlin 2.0.21, Jetpack Compose (BOM 2024.12.01, Material 3), CameraX 1.4.1 (`camera-core`, `camera-camera2`, `camera-lifecycle`, `camera-view`), OkHttp 4.12 WebSockets, Kotlin Coroutines, Kotlinx Serialization, Gradle 8.11.1 Kotlin DSL |
| **Testing & Quality** | pytest, pytest-asyncio, Ruff, mypy, Vitest, React Testing Library, Playwright (Chromium E2E), ESLint 9, JUnit 4, kotlinx-coroutines-test |
| **Infrastructure & CI** | Docker, Docker Compose, GitHub Actions (`.github/workflows/ci.yml`), Makefile |

---

## Repository Structure

```text
visionpilot-physical-ai/
├── .github/workflows/
│   └── ci.yml                          # CI: backend/MCP, web + Playwright E2E, Android build & JUnit
├── apps/
│   ├── android/                        # Native Kotlin + Jetpack Compose + CameraX application
│   │   ├── app/src/main/java/com/visionpilot/camera/
│   │   │   ├── MainActivity.kt         # Permission handling, consent gating, foreground lifecycle
│   │   │   ├── camera/                 # CameraControlAdapter interface & CameraXController
│   │   │   ├── network/                # OkHttp WS client, pairing auth, backoff reconnect
│   │   │   ├── protocol/               # Kotlinx Serialization v1.0.0 protocol models
│   │   │   ├── service/                # CommandDispatcher (capability checks, timeouts, idempotency)
│   │   │   └── ui/                     # Jetpack Compose visible preview, pairing & telemetry screen
│   │   └── app/src/test/               # JUnit tests for command dispatch, consent & protocol
│   ├── backend/                        # Python 3.12 FastAPI backend & optical simulator
│   │   ├── src/visionpilot_backend/
│   │   │   ├── agent/                  # LangGraph StateGraph, 11 typed tools, LiteLLM/Mock/Rule policies
│   │   │   ├── api/                    # FastAPI REST endpoints & /ws/devices, /ws/events
│   │   │   ├── cv/                     # Deterministic ImageQualityAnalyzer
│   │   │   ├── devices/                # DeviceService, AuthorizationPolicy, EventBus
│   │   │   ├── domain/                 # Domain models & task-specific objective presets
│   │   │   ├── persistence/            # Async SQLAlchemy SQLite ORM & UUID ImageStore
│   │   │   ├── services/               # ExperimentService, SimulatorFleetManager, report exporters
│   │   │   └── simulator/              # Optical chart renderer, 9 scenario configs, in-proc & WS sim
│   │   ├── tests/                      # Backend unit, CV, agent, orchestration, REST & WS tests
│   │   ├── Dockerfile
│   │   ├── pyproject.toml
│   │   └── uv.lock
│   └── web/                            # Next.js 15 research dashboard
│       ├── e2e/                        # Playwright end-to-end simulated workflow test
│       ├── src/
│       │   ├── __tests__/              # Vitest + React Testing Library integration tests
│       │   ├── app/                    # Next.js App Router layout, page, global styles
│       │   ├── components/             # DashboardApp, DevicePanel, ExperimentWorkbench, QualityCharts
│       │   └── lib/                    # Zod response schemas & typed API client
│       ├── Dockerfile
│       ├── package.json
│       └── package-lock.json
├── datasets/
│   ├── README.md                       # Calibration target scientific caveats
│   └── generate_reference_targets.py   # Synthetic optical chart & uncertified patch JSON generator
├── docs/
│   ├── assets/                         # Hero banner, architecture SVG, Playwright screenshots, GIFs, charts
│   ├── android-setup.md                # Physical Android device pairing & verification guide
│   ├── architecture.md                 # System design & layer boundaries
│   ├── cv-metrics.md                   # Metric formulas, use cases & limitations
│   ├── mcp-integration.md              # FastMCP server setup & client snippets
│   ├── protocol.md                     # Device protocol v1.0.0 specification
│   └── security.md                     # Threat model, LAN opt-in & privacy controls
├── experiments/
│   ├── results/                        # Generated simulated benchmark JSON, CSV, report & PNG chart
│   ├── run_benchmark.py                # 3-controller reproducible benchmark runner
│   └── scenarios.json                  # 5-scenario simulated benchmark specification
├── packages/
│   ├── device-protocol/
│   │   ├── schemas/v1/                 # Draft 2020-12 JSON Schemas (v1.0.0)
│   │   ├── python/                     # Editable Python package `visionpilot-protocol`
│   │   └── typescript/                 # Shared TypeScript Zod schemas
│   └── mcp-server/                     # Official FastMCP server reusing backend services
│       ├── src/visionpilot_mcp/
│       ├── tests/
│       ├── pyproject.toml
│       └── uv.lock
├── scripts/
│   ├── demo_sim.py                     # Starts backend with 2 pre-connected simulated cameras
│   ├── doctor.sh                       # Checks Python, uv, Node, Docker, JDK, Android SDK, adb
│   ├── run_e2e.sh                      # Runs Playwright E2E against live backend + Next.js server
│   ├── run_hardware.sh                 # Explicit 0.0.0.0 LAN startup for physical Android devices
│   └── verify_sim.py                   # Real TCP WebSocket single- and multi-device verification
├── tests/
│   └── test_cross_package_protocol.py  # Cross-language schema & manifest safety checks
├── .env.example
├── CONTRIBUTING.md
├── DEVELOPMENT.md
├── LICENSE
├── Makefile
├── SECURITY.md
└── docker-compose.yml
```

---

## Computer Vision and Research Methodology

All image quality assessments in [`ImageQualityAnalyzer`](apps/backend/src/visionpilot_backend/cv/analyzer.py) are computed deterministically on Rec.709 luminance $Y = 0.2126 R + 0.7152 G + 0.0722 B$ and sRGB-converted CIE $L^*a^*b^*$ arrays. Detailed equations and caveats are also maintained in [docs/cv-metrics.md](docs/cv-metrics.md).

### Implemented Quality Metrics

| Metric | Mathematical Definition | Primary Use Case | Documented Limitations |
| :--- | :--- | :--- | :--- |
| **Sharpness (Laplacian Variance)** | $\mathrm{Var}(\nabla^2 Y)$ via 3×3 OpenCV Laplacian | Detecting defocus blur and comparing focus sharpness on a fixed scene | Scene-texture dependent; flat surfaces yield low scores even in focus; strong noise inflates variance |
| **Tenengrad Energy** | $\frac{1}{N}\sum(G_x^2 + G_y^2)$ using 3×3 Sobel gradients | Secondary edge-gradient sharpness indicator | Sensitive to lighting contrast and image resolution |
| **FFT High-Frequency Ratio** | Fraction of centered 2D FFT spectral power outside inner 25% radius (capped at 512 px max side) | Frequency-domain blur indicator complementary to spatial derivatives | High-frequency noise increases the ratio; periodic textures bias power spectra |
| **Brightness & Exposure Distribution** | Mean, median, P5, P95 luminance and SciPy histogram skewness | Closed-loop exposure compensation control and tone balance inspection | Assumes mid-tone target reflectance; deliberately dark or bright scenes require custom thresholds |
| **Highlight & Shadow Clipping** | $\%$ pixels with $Y \ge 250$ (highlights) or $Y \le 5$ (shadows) | Detecting highlight blowout and crushed shadows | Operates on post-ISP JPEG/PNG pixels rather than raw linear sensor readout |
| **Contrast** | RMS contrast $\sigma_Y$ and inter-percentile range $(P_{95} - P_5)$ | Identifying washed-out glare, haze, or flat underexposure | Bimodal clipped images can still show high RMS contrast |
| **Noise Estimate (Immerkaer)** | Immerkaer (1996) 3×3 kernel $M$: $\sigma \approx \sqrt{\pi/2}\frac{\sum \|Y * M\|}{6(W-2)(H-2)}$ | Monitoring additive noise inflation under exposure gain | Very dense high-frequency textures can bias estimates slightly upward |
| **Cross-Device Colour Consistency** | Pairwise `deltaE_ciede2000` on mean CIE $L^*a^*b^*$, brightness/contrast diffs, sharpness ratio, and white-balance channel ratios ($R/G$, $B/G$, $R/B$) | Measuring **relative** exposure and colour alignment across multiple devices viewing the same scene | **Relative metric only**; assumes standard sRGB decoding without camera ICC profiles |
| **Reference CIEDE2000** | Per-ROI `skimage.color.deltaE_ciede2000` against explicitly supplied `ReferenceColorPatch` $L^*a^*b^*$ targets | Quantitative colour accuracy checks when valid reference target ROIs exist | **Never computed without explicit reference patches** (`null` otherwise). Uncertified or home-printed charts must set `is_certified_reference=false` and trigger an explicit warning |

### Task-Specific Quality Objective Presets

VisionPilot avoids arbitrary universal 0–100 scores and evaluates explicit pass/fail criteria per preset ([objectives.py](apps/backend/src/visionpilot_backend/domain/objectives.py)):

| Preset | Min Laplacian | Target Brightness | Max Hi / Sh Clip | Min RMS Contrast | Max Noise | Max Cross-Device ΔE00 |
| :--- | ---: | :---: | :---: | ---: | ---: | ---: |
| `general_calibration` | `120.0` | `95 – 165` | `4.5% / 7.0%` | `35.0` | `12.0` | `8.0` |
| `document_scan` | `180.0` | `115 – 185` | `6.0% / 5.0%` | `40.0` | `10.0` | `10.0` |
| `low_light_inspection` | `95.0` | `85 – 160` | `5.0% / 10.0%` | `28.0` | `18.0` | `10.0` |
| `multi_camera_consistency` | `120.0` | `100 – 160` | `4.0% / 6.0%` | `35.0` | `12.0` | `6.5` |

---

## Agent Architecture

[`VisionPilotAgentRunner`](apps/backend/src/visionpilot_backend/agent/graph.py) compiles a LangGraph `StateGraph` parameterized by explicit `AgentGraphState` containing `iteration`, `max_iterations`, `active_device_ids`, `capabilities_by_device`, `initial_settings_by_device`, `current_settings_by_device`, `captures`, `latest_metrics_by_device`, `comparisons`, `planned_actions`, `tried_actions`, `total_actions`, `tool_failures`, `consecutive_failures`, token/cost accumulators, `objective_achieved`, `stop_reason`, and `report_markdown`.

### Exposed Typed Tools (`VisionPilotToolkit`)

All 11 tools in [`tools.py`](apps/backend/src/visionpilot_backend/agent/tools.py) execute against verified backend services and emit persisted `TraceEvent` records with execution latency:

1. `discover_devices`
2. `get_device_capabilities`
3. `capture_image`
4. `set_exposure`
5. `trigger_autofocus`
6. `set_zoom`
7. `set_torch`
8. `evaluate_image_quality`
9. `compare_device_images`
10. `capture_multiple_devices`
11. `generate_experiment_report`

### Controller & LLM Execution Modes

| Mode | Configuration | Behavior |
| :--- | :--- | :--- |
| **Standard Baseline** | `controller_type="standard_capture"` | Performs one unadjusted capture and exits (`baseline_single_capture`). |
| **Deterministic Controller** | `controller_type="deterministic_controller"` | Uses [`compute_deterministic_actions`](apps/backend/src/visionpilot_backend/agent/policies.py) to propose autofocus, proportional EV steps, torch fallback at max EV, and multi-device exposure alignment strictly within hardware capabilities. Zero LLM tokens/cost. |
| **LangGraph Agent (Mock LLM)** | `controller_type="langgraph_agent"` + `VISIONPILOT_LLM_MODE=mock` | Executes the full LangGraph `StateGraph` offline with deterministic tool-call outputs and simulated token telemetry (`$0.00` cost) for CI and local testing without API keys. |
| **LangGraph Agent (Live LiteLLM)** | `controller_type="langgraph_agent"` + `VISIONPILOT_LLM_MODE=litellm` | Invokes `litellm.acompletion(..., tools=..., tool_choice="auto")` with server-side API keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, or local `OLLAMA_API_BASE`), tracking prompt/completion tokens and `litellm.completion_cost`. |

### Stopping Conditions & Safety Constraints

- Hard stopping reasons (`StopReason`): `objective_met`, `max_iterations_reached`, `cancelled`, `no_feasible_action`, `device_error_limit` (`MAX_CONSECUTIVE_FAILURES = 3`), `baseline_single_capture`, `no_devices_available`.
- Duplicate action prevention via `tried_actions` tracking prevents oscillation loops.
- Every hardware action is re-validated by `AuthorizationPolicy.validate_command_against_capabilities()` before dispatch and requires an explicit device `command.ack`.

---

## Physical Android Integration

The native Android client in [`apps/android`](apps/android) is built with **Kotlin 2.0.21**, **Jetpack Compose**, **CameraX 1.4.1**, **OkHttp 4.12 WebSockets**, **Kotlin Coroutines**, and **Kotlinx Serialization**, targeting `minSdk = 26` through `compileSdk = 35`.

### Supported Operations & Safeguards

- **Capability Discovery**: Queries live `CameraInfo.exposureState`, `zoomState`, `hasFlashUnit()`, and available back/front cameras (`ProcessCameraProvider.hasCamera`).
- **Remote Camera Control**: Exposure compensation (`setExposureCompensationIndex`), autofocus & AE metering (`SurfaceOrientedMeteringPointFactory` + `FocusMeteringAction` + `startFocusAndMetering`), zoom (`setZoomRatio`), torch (`enableTorch`, rejected with `TORCH_UNSUPPORTED` when `hasFlashUnit()` is false), lens switching (`select_camera`), and JPEG capture (`ImageCapture.takePicture`) with SHA-256 checksums.
- **Command Reliability**: [`CommandDispatcher`](apps/android/app/src/main/java/com/visionpilot/camera/service/CommandDispatcher.kt) enforces duplicate-command idempotency (`idempotency_key`), per-command timeouts (`withTimeout`), and truthful status reporting (`succeeded`, `unsupported`, `rejected`, `failed`, `timeout`).
- **Visible Usage & Explicit Consent**: The live `PreviewView` remains visible on screen, remote commands are rejected (`USER_CONSENT_REVOKED`) unless the user explicitly enables **Allow Remote Camera Control**, and `MainActivity.onStop()` immediately disconnects the WebSocket when the app leaves the foreground. No background camera service exists in `AndroidManifest.xml`.
- **Safe Reconnect**: [`VisionPilotWebSocketClient`](apps/android/app/src/main/java/com/visionpilot/camera/network/VisionPilotWebSocketClient.kt) sends 10-second heartbeats and retries dropped connections with bounded exponential backoff (up to 6 attempts), immediately halting on `4401 Unauthorized` or manual disconnect.

### Physical Hardware Validation Status (Honest Disclosure)

- **Verified**: Native APK compilation (`make android-build` → `apps/android/app/build/outputs/apk/debug/app-debug.apk`, 12 MB) and JVM unit tests (`CommandDispatcherTest`: 4/4 tests passing covering consent revocation, unsupported torch/out-of-range EV rejection, duplicate idempotency, and v1.0.0 envelope serialization).
- **Not Yet Verified on Physical Hardware**: No physical Android smartphone or configured Android emulator AVD was connected during automated verification, so live handset screenshots and real-sensor CameraX benchmarks are not included in this README. See [docs/android-setup.md](docs/android-setup.md) for step-by-step physical installation and LAN verification instructions.

---

## Dashboard

The Next.js 15 dashboard ([`apps/web`](apps/web)) connects directly to the FastAPI REST API and `/ws/events` WebSocket stream, validating every response with Zod schemas. All displayed captures, telemetry, charts, and reports originate from real backend data.

<p align="center">
  <img src="docs/assets/dashboard-overview.png" alt="VisionPilot Live Dashboard Overview (Simulation Mode)" width="100%"/>
</p>
<p align="center">
  <em>Genuine Playwright screenshot of the running dashboard in <strong>SIMULATION MODE</strong> after executing a multi-camera LangGraph consistency experiment (EV adjustments, before/after table, and 4 live Recharts progression plots).</em>
</p>

### Actual Simulated Captures: Before vs. After Closed-Loop Optimization

<p align="center">
  <img src="docs/assets/simulation-before-after.png" alt="Actual Simulation Captures Before and After Closed-Loop Optimization" width="96%"/>
</p>
<p align="center">
  <em>Actual JPEG frames produced by <code>SimulatedCameraEngine</code> and evaluated by <code>ImageQualityAnalyzer</code> during <code>langgraph_agent</code> runs (SIMULATION MODE ONLY): underexposure recovery (+4 EV), overexposure recovery (-4 EV, highlight clipping 68.3% → 0.0%), and defocus recovery (Laplacian sharpness 17.4 → 2687.9 via <code>trigger_autofocus</code>).</em>
</p>

### Dashboard Workflow

1. **Connect Devices**: Pair a physical Android device over LAN (`make run-hardware`) or click **Spawn Simulated Camera** to launch any of the built-in optical/fault scenarios. Inspect each device's reported EV range, zoom range, autofocus, torch support, and optional ≤2 FPS low-bandwidth preview.
2. **Configure & Launch Experiments**: Select one or more connected cameras, pick a controller (`LangGraph AI Agent`, `Deterministic Rule Controller`, or `Standard Capture`), choose a quality objective preset, set `Max Iterations`, and click **Start Experiment**. Use **Cancel** or **Restart** at any time.
3. **Inspect Live Execution & Metrics**: Watch tool calls stream into the execution timeline, review camera settings before vs. after optimization, inspect Recharts progression charts and captured JPEG frames, and examine pairwise cross-device ΔE00 tables.
4. **Export Reports**: Download persisted experiment artifacts directly as **Markdown**, **JSON**, or **CSV**.

---

## Quick Start

### Verified Prerequisites (macOS)

| Tool | Required Version / Purpose | macOS Install Command |
| :--- | :--- | :--- |
| **Python** | `3.12` (required for backend & MCP) | `brew install python@3.12` |
| **uv** | Latest (Python dependency & lockfile manager) | `brew install uv` |
| **Node.js & npm** | Node `20+` (verified on Node `26.13.1` / npm `11.20.0`; CI uses Node `22`) | `brew install node` |
| **JDK** | JDK `17` or `21` (Android Studio bundled JBR 21 auto-detected by Makefile) | Install Android Studio or `brew install openjdk@21` |
| **Android SDK & adb** | API 35 platform & `platform-tools` (required only for `android-build` / `android-install`) | Android Studio SDK Manager |
| **Docker** | Optional, for containerized execution | Docker Desktop |

### Setup & Verification Commands

```bash
# 1. Clone the repository
git clone https://github.com/Hassaan68/visionpilot-physical-ai.git
cd visionpilot-physical-ai

# 2. Verify local prerequisites and Android SDK detection
make doctor

# 3. Create local environment file (no paid LLM key required for simulation)
cp .env.example .env

# 4. Install locked Python (backend + MCP) and Node.js (web) dependencies
make setup

# 5. Run full linting, type checking, unit/integration tests, and production builds
make verify

# 6. Run real TCP WebSocket simulated closed-loop verification
make verify-sim
```

### Running Backend and Frontend in Separate Terminals

**Terminal 1 — Backend (with 2 pre-connected simulated cameras in Simulation Mode):**

```bash
make demo-sim
```

*(Or start the bare backend without auto-spawned simulators: `uv run --directory apps/backend python -m visionpilot_backend.main`)*

**Terminal 2 — Next.js Web Dashboard:**

```bash
npm --prefix apps/web run dev
```

Open `http://127.0.0.1:3000` in your browser (API docs available at `http://127.0.0.1:8000/docs`).

### All Makefile Targets

| Target | Purpose |
| :--- | :--- |
| `make doctor` | Check Python 3.12, `uv`, Node, `npm`, Docker, JDK, Android SDK API 35, and `adb` |
| `make setup` | Sync backend & MCP virtualenvs (`uv sync`) and install frontend packages (`npm install`) |
| `make lint` | Run `ruff`, `mypy`, `tsc --noEmit`, and `eslint --max-warnings=0` |
| `make test` | Run backend pytest, MCP pytest, cross-package pytest, web Vitest, and Android JUnit |
| `make build` | Build Next.js production bundle and Android debug APK |
| `make verify` | Run `lint`, `test`, and `build` |
| `make demo-sim` | Launch local backend on `127.0.0.1:8000` with 2 simulated cameras |
| `make verify-sim` | Run automated TCP WebSocket single- and multi-camera simulated verification |
| `make benchmark-sim` | Execute the 3-controller × 5-scenario simulated benchmark suite |
| `make run-hardware` | Start backend bound explicitly to `0.0.0.0:8000` for LAN Android devices |
| `make android-build` | Run Android JUnit tests and assemble `app-debug.apk` |
| `make android-install` | Build and install `app-debug.apk` onto a USB-connected phone via `adb` |
| `make test-e2e` | Run Playwright E2E test against live backend + simulated camera + Next.js server |

### Docker Compose (Local Loopback)

```bash
docker compose up --build
```

Binds strictly to `127.0.0.1:8000` (backend) and `127.0.0.1:3000` (web).

---

## Simulation and Physical Hardware Modes

VisionPilot strictly separates simulation from physical hardware via `is_simulated` flags on every device, capture, comparison, experiment, and report, plus prominent mode banners (`SIMULATION MODE` vs. `PHYSICAL DEVICE MODE` vs. `MIXED MODE`).

### Simulation Mode

- **Purpose**: Reproducible development, CI, fault injection, and offline benchmarking without an Android phone or paid LLM API key.
- **How to run**: `make verify-sim`, `make demo-sim`, `make benchmark-sim`, or spawn cameras from the dashboard UI.
- **Supported Scenarios**: `balanced`, `underexposed`, `overexposed`, `blurry`, `color_variation_a`, `color_variation_b`, `device_disconnect`, `unsupported_operation`, `command_timeout`.
- **Expected Output**: Simulated optical calibration charts responding deterministically to EV, autofocus, zoom, and torch, with every capture and report clearly tagged `is_simulated: true` and `SIMULATION MODE`.
- **Limitations**: Uses a synthetic 2D optical chart with Gaussian PSF and additive Gaussian noise approximations; does not model real camera ISP tone-mapping curves, lens distortion, auto-white-balance drift, or physical motion blur.

### Physical Hardware Mode

- **Purpose**: Real smartphone acquisition over a trusted local Wi-Fi network.
- **Setup**:
  1. Set a strong `VISIONPILOT_PAIRING_TOKEN` (and optionally `VISIONPILOT_API_KEY`) in `.env`.
  2. Run `make android-build && make android-install` with USB debugging enabled.
  3. Start the backend in explicit LAN mode: `make run-hardware`.
  4. On the phone, open **VisionPilot Camera**, grant Camera permission, enter `ws://<MAC_LAN_IP>:8000/ws/devices` and the pairing token, toggle **Allow Remote Camera Control** ON, and tap **Connect**.
- **Troubleshooting**:
  - Confirm Mac and smartphone are on the same Wi-Fi subnet without AP client isolation.
  - Ensure macOS Firewall permits incoming connections on port `8000`.
  - If connection closes with `4401 Unauthorized`, verify the pairing token matches `.env`.
- **Limitations**: CameraX hardware ranges vary by Android OEM; multi-device capture is software-coordinated without hardware genlock.

---

## Experimental Evaluation and Benchmarks

Run the reproducible simulated benchmark with:

```bash
make benchmark-sim
```

All results below were generated by running `experiments/run_benchmark.py` against `experiments/scenarios.json` in `llm_mode=mock` and are archived in [`experiments/results/benchmark_sim_results.json`](experiments/results/benchmark_sim_results.json), [`benchmark_sim_results.csv`](experiments/results/benchmark_sim_results.csv), and [`benchmark_sim_report.md`](experiments/results/benchmark_sim_report.md).

<p align="center">
  <img src="docs/assets/benchmark-comparison.png" alt="VisionPilot Simulated Benchmark Comparison Chart" width="96%"/>
</p>

### Aggregate Results (SIMULATION ONLY, `llm_mode=mock`)

| Controller | Objective Success Rate | Mean Captures | Mean Actions | Tool Failures | Mean Duration (ms) | Total Tokens | Est. Cost (USD) |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `standard_capture` | **0.0%** (0/5) | 1.2 | 0.0 | 0 | 71.02 | 0 | `$0.000000` |
| `deterministic_controller` | **80.0%** (4/5) | 3.2 | 1.8 | 0 | 159.23 | 0 | `$0.000000` |
| `langgraph_agent` (mock) | **80.0%** (4/5) | 3.2 | 1.8 | 0 | 166.11 | 3,305 | `$0.000000` |

### Per-Scenario Breakdown (SIMULATION ONLY)

| Scenario | Controller | Result | Stop Reason | Sharpness (Init → Final) | Brightness (Init → Final) | Relative ΔE00 (Init → Final) | Captures / Actions |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| `sim_underexposed` | `standard_capture` | FAIL | `baseline_single_capture` | 427.9 → 427.9 | 42.4 → 42.4 | n/a | 1 / 0 |
| `sim_underexposed` | `deterministic_controller` | PASS | `objective_met` | 427.9 → 2226.7 | 42.4 → 106.6 | n/a | 2 / 1 |
| `sim_underexposed` | `langgraph_agent` | PASS | `objective_met` | 427.9 → 2226.7 | 42.4 → 106.6 | n/a | 2 / 1 |
| `sim_overexposed` | `standard_capture` | FAIL | `baseline_single_capture` | 6541.5 → 6541.5 | 211.6 → 211.6 | n/a | 1 / 0 |
| `sim_overexposed` | `deterministic_controller` | PASS | `objective_met` | 6541.5 → 2000.1 | 211.6 → 105.1 | n/a | 2 / 1 |
| `sim_overexposed` | `langgraph_agent` | PASS | `objective_met` | 6541.5 → 2000.1 | 211.6 → 105.1 | n/a | 2 / 1 |
| `sim_blurry` | `standard_capture` | FAIL | `baseline_single_capture` | 17.4 → 17.4 | 122.1 → 122.1 | n/a | 1 / 0 |
| `sim_blurry` | `deterministic_controller` | PASS | `objective_met` | 17.4 → 2687.9 | 122.1 → 122.1 | n/a | 2 / 1 |
| `sim_blurry` | `langgraph_agent` | PASS | `objective_met` | 17.4 → 2687.9 | 122.1 → 122.1 | n/a | 2 / 1 |
| `sim_multi_device_consistency` | `standard_capture` | FAIL | `baseline_single_capture` | 2089.7 → 2089.7 | 123.0 → 123.0 | 27.74 → 27.74 | 2 / 0 |
| `sim_multi_device_consistency` | `deterministic_controller` | PASS | `objective_met` | 2089.7 → 2097.3 | 123.0 → 107.3 | 27.74 → 4.19 | 8 / 5 |
| `sim_multi_device_consistency` | `langgraph_agent` | PASS | `objective_met` | 2089.7 → 2097.3 | 123.0 → 107.3 | 27.74 → 4.19 | 8 / 5 |
| `sim_unsupported_hw` | `standard_capture` | FAIL | `baseline_single_capture` | 304.8 → 304.8 | 38.7 → 38.7 | n/a | 1 / 0 |
| `sim_unsupported_hw` | `deterministic_controller` | **FAIL** | `no_feasible_action` | 304.8 → 729.3 | 38.7 → 61.5 | n/a | 2 / 1 |
| `sim_unsupported_hw` | `langgraph_agent` | **FAIL** | `no_feasible_action` | 304.8 → 729.3 | 38.7 → 61.5 | n/a | 2 / 1 |

### Honest Interpretation and Negative Results

- **Why `sim_unsupported_hw` Failed (Negative Result)**: In `sim_unsupported_hw`, the simulated camera is severely underexposed (`base_ambient_gain=0.32`), caps exposure compensation at `+2`, and reports `supports_torch=false`. Both closed-loop controllers applied the maximum valid `+2 EV` adjustment (lifting luminance from `38.7` to `61.5`), respected the torch capability restriction (0 tool failures), and terminated honestly with `stop_reason=no_feasible_action` rather than faking success.
- **No Claim of LLM Superiority or Real-World Generalization**: A 5-scenario simulation benchmark executed with an offline mock LLM verifies pipeline determinism, capability safety, and loop mechanics—it does **not** establish superiority of LLM agents over deterministic control or demonstrate real-world physical hardware performance. Notice also that in `mock` mode, the LangGraph agent matches the deterministic controller's accuracy while adding graph orchestration overhead (`166.1 ms` vs `159.2 ms`).

---

## MCP Integration

[`packages/mcp-server`](packages/mcp-server) exposes VisionPilot over the Model Context Protocol (`stdio` transport) using the official `mcp` Python SDK (`FastMCP`). It directly imports and reuses `DeviceService`, `ImageQualityAnalyzer`, and `AuthorizationPolicy` from `apps/backend`—zero device-control logic is duplicated, and no shell execution or arbitrary command tools are exposed.

### Exposed MCP Tools

`discover_devices`, `get_device_capabilities`, `capture_image`, `capture_multiple_devices`, `set_exposure`, `trigger_autofocus`, `set_zoom`, `set_torch`, `evaluate_image_quality`, `compare_device_images`.

### Client Configuration (Claude Desktop, Cursor, Antigravity, MCP Inspector)

```json
{
  "mcpServers": {
    "visionpilot": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/ABSOLUTE/PATH/TO/visionpilot-physical-ai/packages/mcp-server",
        "python",
        "-m",
        "visionpilot_mcp.server"
      ],
      "env": {
        "VISIONPILOT_MCP_SIMULATE": "true",
        "VISIONPILOT_PAIRING_TOKEN": "vp-local-dev-pairing-token",
        "VISIONPILOT_MCP_API_KEY": ""
      }
    }
  }
}
```

When `VISIONPILOT_API_KEY` is set in the server environment, every MCP tool call validates `VISIONPILOT_MCP_API_KEY` via `AuthorizationPolicy.require_api_key()`. See [docs/mcp-integration.md](docs/mcp-integration.md).

---

## API and Device Protocol

Interactive OpenAPI documentation is served at `http://127.0.0.1:8000/docs`. Full protocol documentation is in [docs/protocol.md](docs/protocol.md).

### Key REST & WebSocket Endpoints

| Method / Proto | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `GET` | `/api/v1/system/status` | Active execution mode, LLM config, device counts, available simulator scenarios |
| `GET` | `/api/v1/objectives/presets` | Task-specific quality objective threshold presets |
| `POST` | `/api/v1/pairing/tokens` | Mint ephemeral TTL device pairing token (auth-protected when API key set) |
| `GET` | `/api/v1/devices` | List registered devices, connection health, settings, and hardware capabilities |
| `GET` | `/api/v1/devices/{id}/preview` | Fetch latest throttled (≤2 FPS) preview frame |
| `POST` | `/api/v1/devices/{id}/commands` | Dispatch capability-validated camera command |
| `POST` | `/api/v1/devices/{id}/capture` | Trigger single capture + deterministic CV evaluation |
| `POST` | `/api/v1/devices/capture-multi` | Software-coordinated multi-device capture with `sync_uncertainty_ms` |
| `POST` / `DELETE` | `/api/v1/simulator/devices` | Spawn or stop protocol-compliant simulated cameras |
| `GET` | `/api/v1/captures/{id}/image` | Stream verified JPEG/PNG capture from bounded `ImageStore` |
| `POST` / `GET` | `/api/v1/experiments` | Start or list closed-loop experiments |
| `POST` | `/api/v1/experiments/{id}/cancel` | Request immediate cooperative cancellation |
| `POST` | `/api/v1/experiments/{id}/restart` | Clone and re-run an experiment configuration |
| `GET` | `/api/v1/experiments/{id}/report?format=markdown\|json\|csv` | Download persisted experiment report |
| `WS` | `/ws/devices` | Versioned `1.0.0` camera node protocol endpoint |
| `WS` | `/ws/events` | Real-time dashboard event broadcast stream |

### Example Protocol v1.0.0 Command & Acknowledgement

```json
{
  "protocol_version": "1.0.0",
  "message_id": "2c8d3f22-7f65-4e92-a7d5-3f2b6f6a9910",
  "message_type": "command.request",
  "timestamp_utc": "2026-12-18T01:00:00Z",
  "payload": {
    "command_id": "a1b2c3d4-0000-4000-8000-111122223333",
    "idempotency_key": "ev-adjust-iter-1",
    "command_type": "set_exposure",
    "params": { "exposure_compensation": 4 },
    "timeout_ms": 10000,
    "issued_at_utc": "2026-12-18T01:00:00Z"
  }
}
```

```json
{
  "protocol_version": "1.0.0",
  "message_id": "9f10c0de-1111-4222-8333-abcdef123456",
  "message_type": "command.ack",
  "timestamp_utc": "2026-12-18T01:00:00.015Z",
  "payload": {
    "command_id": "a1b2c3d4-0000-4000-8000-111122223333",
    "status": "succeeded",
    "applied_settings": {
      "camera_id": "sim-back-0",
      "exposure_compensation": 4,
      "zoom_ratio": 1.0,
      "torch_enabled": false,
      "focus_point_x": 0.5,
      "focus_point_y": 0.5,
      "focus_locked": true
    },
    "duration_ms": 1.24,
    "executed_at_utc": "2026-12-18T01:00:00.015Z"
  }
}
```

---

## Testing and Quality Assurance

All checks below were executed directly against this codebase with zero skipped assertions and zero paid API calls:

| Suite / Check | Exact Executed Command | Verified Result |
| :--- | :--- | :--- |
| **Backend Lint** | `uv run --directory apps/backend ruff check src tests` | Passed (`0` errors) |
| **Backend Typecheck** | `uv run --directory apps/backend mypy src` | Passed (`0` issues across 27 files) |
| **MCP Lint** | `uv run --directory packages/mcp-server ruff check src tests` | Passed (`0` errors) |
| **Frontend Typecheck & Lint** | `npm --prefix apps/web run typecheck && npm --prefix apps/web run lint` | Passed (`0` TS errors, `0` ESLint warnings) |
| **Backend Unit & Integration** | `uv run --directory apps/backend pytest -v` | **18 passed, 0 failed** |
| **MCP Validation & Auth Tests** | `uv run --directory packages/mcp-server pytest -v` | **3 passed, 0 failed** |
| **Cross-Package Schema Tests** | `uv run --directory apps/backend pytest ../../tests -v` | **3 passed, 0 failed** |
| **Frontend Unit Tests** | `npm --prefix apps/web test` | **2 passed, 0 failed** (Vitest + RTL) |
| **Android Unit Tests & APK Build** | `./apps/android/gradlew -p apps/android testDebugUnitTest assembleDebug --no-daemon` | **4 passed, 0 failed**; `app-debug.apk` built |
| **Frontend Production Build** | `npm --prefix apps/web run build` | Passed (`4/4` static pages) |
| **Full Monorepo Verify** | `make verify` | Passed (exit code `0`) |
| **Simulated TCP WS Verify** | `make verify-sim` | Passed (single-cam & multi-cam ΔE00 `27.74 → 4.19`) |
| **Playwright E2E Test** | `bash scripts/run_e2e.sh` | **1 passed, 0 failed** (live backend + Next.js + Chromium) |

---

## Security and Privacy

Full security guidance is documented in [SECURITY.md](SECURITY.md) and [docs/security.md](docs/security.md).

- **Local-First Binding**: Services default to `127.0.0.1`. LAN access (`0.0.0.0`) requires explicit opt-in (`make run-hardware`) and should never be forwarded to the public internet.
- **Device Pairing & API Auth**: WebSocket devices authenticate using constant-time `hmac.compare_digest` pairing tokens (`X-VisionPilot-Pairing-Token` and `device.register.pairing_token`); protected control and MCP endpoints enforce `X-VisionPilot-API-Key` when `VISIONPILOT_API_KEY` is configured.
- **Explicit Camera Consent**: The Android app displays a persistent live camera preview, requires explicit consent before accepting remote commands, and closes the WebSocket session automatically on backgrounding (`onStop`).
- **Safe File & Tool Handling**: Captured images are capped at `10 MB` (`VISIONPILOT_MAX_IMAGE_BYTES`), SHA-256 verified, and written under sanitized UUID filenames inside `VISIONPILOT_DATA_DIR/images`. Structured logs redact pairing tokens, API keys, and bearer tokens. Neither LangGraph nor MCP exposes shell execution.
- **Current Security Limitation**: Local LAN development uses `ws://` (`android:usesCleartextTraffic="true"`). On untrusted networks, terminate TLS (`wss://` / `https://`) via a reverse proxy or private VPN (WireGuard/Tailscale).

---

## Known Limitations and Roadmap

### Honest Limitations

1. **Physical Smartphone Validation Pending**: Android APK compilation and JUnit tests pass, and the full wire protocol is verified via TCP WebSockets against the simulator, but no physical Android handset has been paired and benchmarked in this automated pass.
2. **Offline Mock LLM in Automated Checks**: Automated tests and benchmarks default to `VISIONPILOT_LLM_MODE=mock`. Live LiteLLM evaluation requires a server-side provider API key and will incur latency and token cost variability.
3. **Software Synchronization Bounds**: Smartphone multi-camera capture uses asynchronous WebSocket dispatch and reports measured `sync_uncertainty_ms`; hardware genlock is not available via CameraX.
4. **Relative vs. Absolute Colour Metrics**: CameraX does not expose manual per-channel white-balance gains, and synthetic/home-printed targets are explicitly tagged `is_certified_reference=false`.
5. **Docker Build Not Run Against Local Daemon**: `Dockerfile`s and `docker-compose.yml` are included and structured for local loopback deployment, though `docker compose build` was not executed in this verification pass.

### Roadmap

- [ ] Collect and publish physical multi-smartphone benchmark datasets (separate from simulated runs) using certified ColorChecker targets under controlled illumination.
- [ ] Extend Android `CameraXController` with Camera2 Interop for manual ISO, exposure time, and colour correction gains where devices report `INFO_SUPPORTED_HARDWARE_LEVEL_FULL`.
- [ ] Add live LiteLLM multi-provider evaluation scripts comparing cost, latency, and convergence across frontier and local Ollama models.
- [ ] Add QR-code ephemeral pairing token exchange in the dashboard and Android app.
- [ ] Investigate NTP/PTP clock-offset estimation to tighten multi-device timestamp uncertainty reporting.

---

## Contributing, License and Author

### Contributing

Contributions are welcome—please review [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Run `make verify` and `make verify-sim` locally before submitting changes, and never commit secrets, `.env` files, or fabricated benchmark data.

### License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for details.

### Author & Engineering Disclosure

**Muhammad Hassaan**  
Senior Full Stack & AI Engineer

- GitHub: [https://github.com/Hassaan68](https://github.com/Hassaan68)
- LinkedIn: [https://www.linkedin.com/in/muhammad-hassaan-a79527154/](https://www.linkedin.com/in/muhammad-hassaan-a79527154/)

*This project was independently developed with AI-assisted engineering, automated verification, and human architectural oversight.*
