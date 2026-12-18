import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Providers } from "@/components/Providers";
import { DashboardApp } from "@/components/DashboardApp";
import { api } from "@/lib/api";
import type { DeviceRecord, ExperimentDetail, ExperimentSummary, SystemStatus } from "@/lib/schemas";

const mockStatus: SystemStatus = {
  status: "ok",
  host: "127.0.0.1",
  port: 8000,
  llm_mode: "mock",
  llm_model: "openai/gpt-4o-mini",
  api_key_required: false,
  connected_devices: 1,
  connected_simulated_devices: 1,
  connected_physical_devices: 0,
  active_mode: "simulation",
  available_scenarios: [
    { name: "underexposed", description: "Dark scene" },
    { name: "blurry", description: "Defocused scene" },
  ],
};

const mockDevice: DeviceRecord = {
  device_id: "sim-ui-1",
  device_name: "Simulated Camera (underexposed)",
  platform: "simulator",
  is_simulated: true,
  app_version: "1.0.0-sim",
  session_id: "sess-1",
  connection_state: "connected",
  capabilities: {
    active_camera_id: "sim-back-0",
    cameras: [
      {
        camera_id: "sim-back-0",
        lens_facing: "back",
        exposure_compensation_min: -6,
        exposure_compensation_max: 6,
        exposure_compensation_step: 0.33,
        zoom_ratio_min: 1.0,
        zoom_ratio_max: 4.0,
        supports_autofocus: true,
        supports_torch: true,
        supported_resolutions: [{ width: 640, height: 480 }],
      },
    ],
  },
  current_settings: {
    camera_id: "sim-back-0",
    exposure_compensation: 0,
    zoom_ratio: 1.0,
    torch_enabled: false,
    focus_point_x: 0.5,
    focus_point_y: 0.5,
    focus_locked: true,
  },
  battery_pct: 96,
  thermal_status: "nominal",
  simulation_scenario: "underexposed",
  connected_at_utc: "2026-01-01T00:00:00Z",
  last_heartbeat_utc: "2026-01-01T00:00:05Z",
};

const mockExpSummary: ExperimentSummary = {
  experiment_id: "exp-1",
  name: "UI Verification Run",
  status: "completed",
  execution_mode: "simulation",
  is_simulated: true,
  controller_type: "langgraph_agent",
  device_ids: ["sim-ui-1"],
  objective: {
    preset_name: "general_calibration",
    description: "Balanced target",
    thresholds: {
      min_sharpness_laplacian: 120,
      target_brightness_min: 95,
      target_brightness_max: 165,
      max_highlight_clipping_pct: 4.5,
      max_shadow_clipping_pct: 7,
      min_contrast_rms: 35,
      max_noise_estimate: 12,
      max_cross_device_delta_e: 8,
    },
  },
  max_iterations: 6,
  iterations_completed: 2,
  objective_achieved: true,
  stop_reason: "objective_met",
  total_captures: 2,
  total_actions: 1,
  tool_failures: 0,
  total_prompt_tokens: 325,
  total_completion_tokens: 45,
  estimated_cost_usd: 0,
  total_duration_ms: 140.5,
  initial_settings_by_device: { "sim-ui-1": mockDevice.current_settings },
  final_settings_by_device: {
    "sim-ui-1": { ...mockDevice.current_settings, exposure_compensation: 4 },
  },
  created_at_utc: "2026-01-01T00:00:00Z",
};

const mockExpDetail: ExperimentDetail = {
  ...mockExpSummary,
  captures: [],
  comparisons: [],
  trace_events: [
    {
      event_id: "ev-1",
      experiment_id: "exp-1",
      iteration: 1,
      event_type: "tool_result",
      tool_name: "set_exposure",
      device_id: "sim-ui-1",
      summary: "Set exposure compensation to 4 on sim-ui-1",
      details: {},
      latency_ms: 12.4,
      timestamp_utc: "2026-01-01T00:00:01Z",
    },
  ],
  report_markdown: "# VisionPilot Experiment Report: UI Verification Run\n\nSIMULATION MODE",
};

describe("DashboardApp", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, "getSystemStatus").mockResolvedValue(mockStatus);
    vi.spyOn(api, "getObjectivePresets").mockResolvedValue([mockExpSummary.objective]);
    vi.spyOn(api, "listDevices").mockResolvedValue([mockDevice]);
    vi.spyOn(api, "listCaptures").mockResolvedValue([]);
    vi.spyOn(api, "listExperiments").mockResolvedValue([mockExpSummary]);
    vi.spyOn(api, "getExperiment").mockResolvedValue(mockExpDetail);
  });

  it("renders simulation mode banner, connected device capabilities, and experiment report", async () => {
    const view = render(
      <Providers>
        <DashboardApp />
      </Providers>
    );

    expect(await view.findByTestId("execution-mode-banner")).toHaveTextContent(/Simulation Mode/i);
    expect(await view.findByText("Simulated Camera (underexposed)")).toBeInTheDocument();
    expect(await view.findByText(/EV Range/i)).toBeInTheDocument();
    expect(
      await view.findByText(/Set exposure compensation to 4 on sim-ui-1/i)
    ).toBeInTheDocument();
    expect(await view.findByText(/# VisionPilot Experiment Report/i)).toBeInTheDocument();
  });

  it("starts a new experiment when a device is selected and Start Experiment is clicked", async () => {
    const startSpy = vi.spyOn(api, "startExperiment").mockResolvedValue(mockExpSummary);
    const user = userEvent.setup();

    const view = render(
      <Providers>
        <DashboardApp />
      </Providers>
    );

    const checkbox = await view.findByRole("checkbox");
    await user.click(checkbox);

    const startButton = view.getByRole("button", { name: /Start Experiment/i });
    expect(startButton).toBeEnabled();
    await user.click(startButton);

    await vi.waitFor(() => {
      expect(startSpy).toHaveBeenCalledTimes(1);
    });
  });
});
