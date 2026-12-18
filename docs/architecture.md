# VisionPilot System Architecture

## Overview

VisionPilot is a Physical AI closed-loop imaging framework that orchestrates one or more Android smartphone cameras (or protocol-compliant simulated cameras) to iteratively measure and optimize image quality against explicit, configurable computer vision objectives.

```mermaid
flowchart TB
    subgraph Clients["Camera Devices (Protocol v1.0.0 over WebSocket)"]
        AND1["Android Device 1\n(Kotlin + CameraX)"]
        AND2["Android Device N\n(Kotlin + CameraX)"]
        SIM["Simulated Camera Adapter\n(Optical & Fault Scenarios)"]
    end

    subgraph Backend["VisionPilot Backend (Python 3.12 / FastAPI)"]
        WS["WebSocket Transport &\nPairing Auth"]
        DEV["Device Registry &\nCommand Dispatcher"]
        CV["Deterministic CV\nImage Quality Engine"]
        AGENT["LangGraph Agent &\nDeterministic Controllers"]
        SVC["Experiment & Report\nOrchestration Service"]
        DB["SQLite Persistence &\nSafe Image Store"]
    end

    subgraph Interfaces["Operator & Tool Interfaces"]
        WEB["Next.js Research\nDashboard"]
        MCP["FastMCP Server\n(Reuses Backend Services)"]
        BENCH["Benchmarking Runner\n(JSON / CSV / Charts)"]
    end

    AND1 <-->|"WS JSON + Captures"| WS
    AND2 <-->|"WS JSON + Captures"| WS
    SIM <-->|"WS JSON + Captures"| WS
    WS <--> DEV
    DEV --> DB
    SVC --> DEV
    SVC --> CV
    SVC --> AGENT
    AGENT --> DEV
    AGENT --> CV
    SVC --> DB
    WEB <-->|"REST + WS Events"| SVC
    MCP -->|"Shared Services & Auth"| DEV
    MCP -->|"Shared CV Analyzer"| CV
    BENCH --> SVC
```

## Layer Separation

| Layer | Location | Responsibilities |
| :--- | :--- | :--- |
| Protocol | `packages/device-protocol` | Versioned JSON Schema v1.0.0, Pydantic models, Zod schemas |
| Domain | `apps/backend/src/visionpilot_backend/domain` | Pure entities, enums, quality objectives, synchronization metrics |
| CV Engine | `apps/backend/src/visionpilot_backend/cv` | Deterministic image quality metrics, blur/noise, cross-device Lab delta-E, reference-gated CIEDE2000 |
| Device Orchestration | `apps/backend/src/visionpilot_backend/devices` | Pairing auth, capability validation, idempotent command dispatch, timeouts, retries, coordinated multi-device capture |
| Simulator | `apps/backend/src/visionpilot_backend/simulator` | Protocol-compliant WebSocket camera simulator with optical physics approximation and fault injection |
| Agentic AI | `apps/backend/src/visionpilot_backend/agent` | LangGraph `StateGraph`, 11 typed tools, LiteLLM adapter, deterministic rule-based controller, mock LLM mode |
| Persistence | `apps/backend/src/visionpilot_backend/persistence` | Async SQLAlchemy + SQLite repositories, safe bounded image file storage |
| Services | `apps/backend/src/visionpilot_backend/services` | Experiment lifecycle, cancellation, report export (JSON, CSV, Markdown) |
| Transport / API | `apps/backend/src/visionpilot_backend/api` | FastAPI REST endpoints, device WebSocket endpoint, dashboard live event WebSocket |
| MCP Server | `packages/mcp-server` | FastMCP server delegating directly to backend services & authorization policies |
| Android Client | `apps/android` | Jetpack Compose + CameraX preview/capture, OkHttp WS, capability discovery, consent controls |
| Web Dashboard | `apps/web` | Next.js App Router, strict TypeScript, TanStack Query, Recharts, Zod validation |

## Closed-Loop Acquisition Lifecycle

```mermaid
sequenceDiagram
    participant UI as Dashboard / CLI / MCP
    participant EXP as Experiment Service
    participant AG as LangGraph Agent
    participant DEV as Device Service
    participant CAM as Android / Sim Camera
    participant CV as CV Quality Analyzer

    UI->>EXP: Start Experiment(objective, devices, controller)
    EXP->>AG: Run Graph(state)
    AG->>DEV: discover_devices() & get_device_capabilities()
    loop Until Objective Met or Stopping Condition
        AG->>DEV: capture_image / capture_multiple_devices
        DEV->>CAM: command.request (UUID, timeout, capability-checked)
        CAM-->>DEV: command.ack + capture.result (JPEG + metadata)
        DEV-->>AG: Verified CaptureResult
        AG->>CV: evaluate_image_quality / compare_device_images
        CV-->>AG: Deterministic QualityReport
        alt Objective Not Met & Action Available
            AG->>DEV: set_exposure / trigger_autofocus / set_zoom / set_torch
            DEV->>CAM: command.request
            CAM-->>DEV: command.ack (actual applied settings or error)
            DEV-->>AG: Verified CommandAck
        end
    end
    AG->>EXP: generate_experiment_report()
    EXP-->>UI: Persisted Report (JSON / CSV / Markdown)
```
