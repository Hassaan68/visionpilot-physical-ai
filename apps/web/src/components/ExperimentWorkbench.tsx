"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  CheckCircle2,
  Download,
  Play,
  RotateCcw,
  Square,
  XCircle,
} from "lucide-react";
import { api, reportDownloadUrl, resolveImageUrl } from "@/lib/api";
import type {
  ExperimentDetail,
  ExperimentSummary,
  QualityObjective,
} from "@/lib/schemas";
import { QualityCharts } from "./QualityCharts";

interface ExperimentWorkbenchProps {
  selectedDeviceIds: string[];
  presets: QualityObjective[];
  experiments: ExperimentSummary[];
  activeExperimentId: string | null;
  onSelectExperiment: (experimentId: string) => void;
}

export function ExperimentWorkbench({
  selectedDeviceIds,
  presets,
  experiments,
  activeExperimentId,
  onSelectExperiment,
}: ExperimentWorkbenchProps) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("Closed-Loop Calibration Run");
  const [controllerType, setControllerType] = useState<
    "langgraph_agent" | "deterministic_controller" | "standard_capture"
  >("langgraph_agent");
  const [presetName, setPresetName] = useState("general_calibration");
  const [maxIterations, setMaxIterations] = useState(6);
  const [formError, setFormError] = useState<string | null>(null);

  const selectedObjective =
    presets.find((p) => p.preset_name === presetName) ??
    presets[0] ?? {
      preset_name: "general_calibration",
      description: "Balanced sharpness, mid-tone luminance, low clipping, and controlled noise.",
      thresholds: {
        min_sharpness_laplacian: 120,
        target_brightness_min: 95,
        target_brightness_max: 165,
        max_highlight_clipping_pct: 4.5,
        max_shadow_clipping_pct: 7.0,
        min_contrast_rms: 35,
        max_noise_estimate: 12,
        max_cross_device_delta_e: 8.0,
      },
    };

  const detailQuery = useQuery<ExperimentDetail>({
    queryKey: ["experiment", activeExperimentId],
    queryFn: () => api.getExperiment(activeExperimentId!),
    enabled: Boolean(activeExperimentId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      return status === "running" || status === "pending" ? 1000 : false;
    },
  });

  const startMutation = useMutation({
    mutationFn: () =>
      api.startExperiment({
        name: name.trim() || "VisionPilot Experiment",
        device_ids: selectedDeviceIds,
        controller_type: controllerType,
        objective: selectedObjective,
        max_iterations: maxIterations,
      }),
    onSuccess: (created) => {
      setFormError(null);
      onSelectExperiment(created.experiment_id);
      void queryClient.invalidateQueries({ queryKey: ["experiments"] });
    },
    onError: (err: Error) => setFormError(err.message),
  });

  const cancelMutation = useMutation({
    mutationFn: (id: string) => api.cancelExperiment(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["experiment", activeExperimentId] });
      void queryClient.invalidateQueries({ queryKey: ["experiments"] });
    },
  });

  const restartMutation = useMutation({
    mutationFn: (id: string) => api.restartExperiment(id),
    onSuccess: (restarted) => {
      onSelectExperiment(restarted.experiment_id);
      void queryClient.invalidateQueries({ queryKey: ["experiments"] });
    },
  });

  const detail = detailQuery.data;

  return (
    <div className="space-y-6">
      {/* Experiment Configuration */}
      <section className="vp-card p-4" aria-label="Experiment Configuration">
        <h2 className="mb-3 text-base font-semibold">Experiment Configuration</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <div>
            <label htmlFor="exp-name" className="mb-1 block text-xs font-medium text-slate-500">
              Experiment Name
            </label>
            <input
              id="exp-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-transparent px-3 py-1.5 text-sm dark:border-slate-700"
            />
          </div>
          <div>
            <label htmlFor="exp-controller" className="mb-1 block text-xs font-medium text-slate-500">
              Controller
            </label>
            <select
              id="exp-controller"
              value={controllerType}
              onChange={(e) =>
                setControllerType(
                  e.target.value as
                    | "langgraph_agent"
                    | "deterministic_controller"
                    | "standard_capture"
                )
              }
              className="w-full rounded-md border border-slate-300 bg-transparent px-3 py-1.5 text-sm dark:border-slate-700"
            >
              <option value="langgraph_agent" className="text-slate-900">
                LangGraph AI Agent
              </option>
              <option value="deterministic_controller" className="text-slate-900">
                Deterministic Rule Controller
              </option>
              <option value="standard_capture" className="text-slate-900">
                Standard Capture (No Agent Baseline)
              </option>
            </select>
          </div>
          <div>
            <label htmlFor="exp-preset" className="mb-1 block text-xs font-medium text-slate-500">
              Quality Objective Preset
            </label>
            <select
              id="exp-preset"
              value={presetName}
              onChange={(e) => setPresetName(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-transparent px-3 py-1.5 text-sm dark:border-slate-700"
            >
              {(presets.length > 0 ? presets : [selectedObjective]).map((p) => (
                <option key={p.preset_name} value={p.preset_name} className="text-slate-900">
                  {p.preset_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="exp-iters" className="mb-1 block text-xs font-medium text-slate-500">
              Max Iterations
            </label>
            <input
              id="exp-iters"
              type="number"
              min={1}
              max={20}
              value={maxIterations}
              onChange={(e) => setMaxIterations(Number(e.target.value) || 1)}
              className="w-full rounded-md border border-slate-300 bg-transparent px-3 py-1.5 text-sm dark:border-slate-700"
            />
          </div>
        </div>

        <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
          <strong>Objective:</strong> {selectedObjective.description} (Laplacian ≥{" "}
          {selectedObjective.thresholds.min_sharpness_laplacian}, Brightness{" "}
          {selectedObjective.thresholds.target_brightness_min}–
          {selectedObjective.thresholds.target_brightness_max}, Clipping ≤{" "}
          {selectedObjective.thresholds.max_highlight_clipping_pct}%)
        </p>

        {formError && (
          <div
            role="alert"
            className="mt-2 rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-400"
          >
            {formError}
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={selectedDeviceIds.length === 0 || startMutation.isPending}
            onClick={() => startMutation.mutate()}
            className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {startMutation.isPending ? "Starting…" : "Start Experiment"}
          </button>

          {detail && (detail.status === "running" || detail.status === "pending") && (
            <button
              type="button"
              onClick={() => cancelMutation.mutate(detail.experiment_id)}
              className="inline-flex items-center gap-1.5 rounded-md bg-red-600 px-3 py-2 text-sm font-medium text-white hover:bg-red-500"
            >
              <Square className="h-4 w-4" /> Cancel
            </button>
          )}

          {detail && (
            <button
              type="button"
              onClick={() => restartMutation.mutate(detail.experiment_id)}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              <RotateCcw className="h-4 w-4" /> Restart
            </button>
          )}

          <span className="text-xs text-slate-500 dark:text-slate-400">
            Selected devices: {selectedDeviceIds.length > 0 ? selectedDeviceIds.join(", ") : "None"}
          </span>
        </div>
      </section>

      {/* Active Experiment Detail */}
      {detail && (
        <section className="space-y-4" aria-label="Active Experiment Results">
          <div className="vp-card p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold">{detail.name}</h2>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase ${
                      detail.is_simulated
                        ? "bg-amber-500/20 text-amber-500"
                        : "bg-emerald-500/20 text-emerald-500"
                    }`}
                  >
                    {detail.execution_mode} mode
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      detail.objective_achieved
                        ? "bg-emerald-500/20 text-emerald-500"
                        : "bg-slate-500/20 text-slate-400"
                    }`}
                  >
                    {detail.objective_achieved ? (
                      <CheckCircle2 className="h-3.5 w-3.5" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5" />
                    )}
                    {detail.objective_achieved ? "Objective Met" : detail.status}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Controller: <code>{detail.controller_type}</code> • Stop reason:{" "}
                  <code>{detail.stop_reason ?? "running"}</code> • Iterations:{" "}
                  {detail.iterations_completed}/{detail.max_iterations} • Captures:{" "}
                  {detail.total_captures} • Actions: {detail.total_actions} • Failures:{" "}
                  {detail.tool_failures} • Duration: {detail.total_duration_ms.toFixed(1)} ms
                  {detail.total_prompt_tokens > 0
                    ? ` • Tokens: ${detail.total_prompt_tokens + detail.total_completion_tokens} ($${detail.estimated_cost_usd.toFixed(5)})`
                    : ""}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {(["markdown", "json", "csv"] as const).map((fmt) => (
                  <a
                    key={fmt}
                    href={reportDownloadUrl(detail.experiment_id, fmt)}
                    download
                    className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                  >
                    <Download className="h-3.5 w-3.5" /> {fmt.toUpperCase()}
                  </a>
                ))}
              </div>
            </div>

            {/* Camera Settings Before vs After Optimization */}
            {Object.keys(detail.initial_settings_by_device).length > 0 && (
              <div className="mt-4 overflow-x-auto">
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Camera Settings Before vs. After Optimization
                </h3>
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 dark:border-slate-800">
                    <tr>
                      <th className="py-1.5 pr-4">Device</th>
                      <th className="py-1.5 pr-4">EV (Before → After)</th>
                      <th className="py-1.5 pr-4">Zoom</th>
                      <th className="py-1.5 pr-4">Torch</th>
                      <th className="py-1.5 pr-4">Focus Locked</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.device_ids.map((devId) => {
                      const before = detail.initial_settings_by_device[devId];
                      const after = detail.final_settings_by_device[devId];
                      return (
                        <tr
                          key={devId}
                          className="border-b border-slate-100 dark:border-slate-800/60"
                        >
                          <td className="py-1.5 pr-4 font-mono">{devId}</td>
                          <td className="py-1.5 pr-4 font-mono">
                            {before?.exposure_compensation ?? "—"} →{" "}
                            <strong>{after?.exposure_compensation ?? "—"}</strong>
                          </td>
                          <td className="py-1.5 pr-4 font-mono">
                            {before ? `${before.zoom_ratio.toFixed(1)}x` : "—"} →{" "}
                            {after ? `${after.zoom_ratio.toFixed(1)}x` : "—"}
                          </td>
                          <td className="py-1.5 pr-4">
                            {before?.torch_enabled ? "ON" : "OFF"} →{" "}
                            {after?.torch_enabled ? "ON" : "OFF"}
                          </td>
                          <td className="py-1.5 pr-4">
                            {before?.focus_locked ? "Yes" : "No"} →{" "}
                            {after?.focus_locked ? "Yes" : "No"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Quality Metric Charts */}
          <QualityCharts captures={detail.captures} comparisons={detail.comparisons} />

          {/* Cross-Device Comparison */}
          {detail.comparisons.length > 0 && (
            <div className="vp-card p-4">
              <h3 className="mb-1 text-sm font-semibold">Cross-Device Image Comparison</h3>
              <p className="mb-3 text-xs text-amber-500">
                {detail.comparisons[detail.comparisons.length - 1]?.calibration_disclaimer}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 dark:border-slate-800">
                    <tr>
                      <th className="py-1.5 pr-4">Pair</th>
                      <th className="py-1.5 pr-4">Relative ΔE00</th>
                      <th className="py-1.5 pr-4">Brightness Diff</th>
                      <th className="py-1.5 pr-4">Contrast Diff</th>
                      <th className="py-1.5 pr-4">Sharpness Ratio</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.comparisons[detail.comparisons.length - 1]?.pairs.map((p) => (
                      <tr
                        key={`${p.capture_a}-${p.capture_b}`}
                        className="border-b border-slate-100 dark:border-slate-800/60"
                      >
                        <td className="py-1.5 pr-4 font-mono">
                          {p.device_a} ↔ {p.device_b}
                        </td>
                        <td className="py-1.5 pr-4 font-mono font-semibold">
                          {p.mean_delta_e_ciede2000.toFixed(2)}
                        </td>
                        <td className="py-1.5 pr-4 font-mono">{p.brightness_diff.toFixed(2)}</td>
                        <td className="py-1.5 pr-4 font-mono">{p.contrast_diff.toFixed(2)}</td>
                        <td className="py-1.5 pr-4 font-mono">{p.sharpness_ratio.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Captured Images Gallery */}
          {detail.captures.length > 0 && (
            <div className="vp-card p-4">
              <h3 className="mb-3 text-sm font-semibold">
                Captured Frames ({detail.captures.length})
              </h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {detail.captures.map((cap) => (
                  <div
                    key={cap.capture_id}
                    className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800"
                  >
                    <img
                      src={resolveImageUrl(cap.image_url)}
                      alt={`Capture iteration ${cap.iteration} from ${cap.device_id}`}
                      className="h-40 w-full bg-black object-contain"
                    />
                    <div className="space-y-1 p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold">
                          Iter {cap.iteration} • {cap.device_id}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            cap.quality_metrics?.meets_objective
                              ? "bg-emerald-500/20 text-emerald-500"
                              : "bg-red-500/20 text-red-400"
                          }`}
                        >
                          {cap.quality_metrics?.meets_objective ? "PASS" : "FAIL"}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400">
                        EV {cap.camera_settings.exposure_compensation} •{" "}
                        {cap.camera_settings.zoom_ratio.toFixed(1)}x • Torch{" "}
                        {cap.camera_settings.torch_enabled ? "ON" : "OFF"}
                      </div>
                      {cap.quality_metrics && (
                        <div className="font-mono text-[11px]">
                          Sharp: {cap.quality_metrics.sharpness_laplacian_var.toFixed(0)} | Bright:{" "}
                          {cap.quality_metrics.brightness_mean.toFixed(1)} | HiClip:{" "}
                          {cap.quality_metrics.highlight_clipping_pct.toFixed(1)}% | Noise:{" "}
                          {cap.quality_metrics.noise_estimate_immerkaer.toFixed(1)}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Real-Time Agent Execution Timeline */}
          <div className="vp-card p-4">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <Activity className="h-4 w-4 text-sky-500" />
              Agent Execution Timeline &amp; Verified Tool Results ({detail.trace_events.length})
            </h3>
            <ol className="space-y-2">
              {detail.trace_events.map((ev) => (
                <li
                  key={ev.event_id}
                  className="rounded-md border border-slate-200 px-3 py-2 text-xs dark:border-slate-800"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] dark:bg-slate-800">
                        Iter {ev.iteration}
                      </span>
                      {ev.tool_name && (
                        <span className="rounded bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sky-500">
                          {ev.tool_name}
                        </span>
                      )}
                      <span className="font-medium">{ev.summary}</span>
                    </div>
                    {ev.latency_ms != null && (
                      <span className="font-mono text-[11px] text-slate-500">
                        {ev.latency_ms.toFixed(1)} ms
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </div>

          {/* Inline Markdown Report Preview */}
          {detail.report_markdown && (
            <div className="vp-card p-4">
              <h3 className="mb-2 text-sm font-semibold">Generated Experiment Report</h3>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-slate-100 p-3 font-mono text-xs dark:bg-slate-900">
                {detail.report_markdown}
              </pre>
            </div>
          )}
        </section>
      )}

      {/* Experiment History */}
      <section className="vp-card p-4" aria-label="Experiment History">
        <h2 className="mb-3 text-base font-semibold">Experiment History</h2>
        {experiments.length === 0 ? (
          <p className="text-sm text-slate-500 dark:text-slate-400">
            No experiments recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="py-2 pr-4">Name</th>
                  <th className="py-2 pr-4">Mode</th>
                  <th className="py-2 pr-4">Controller</th>
                  <th className="py-2 pr-4">Result</th>
                  <th className="py-2 pr-4">Captures</th>
                  <th className="py-2 pr-4">Actions</th>
                  <th className="py-2 pr-4">Duration</th>
                </tr>
              </thead>
              <tbody>
                {experiments.map((exp) => (
                  <tr
                    key={exp.experiment_id}
                    onClick={() => onSelectExperiment(exp.experiment_id)}
                    className={`cursor-pointer border-b border-slate-100 hover:bg-slate-50 dark:border-slate-800/60 dark:hover:bg-slate-800/40 ${
                      exp.experiment_id === activeExperimentId
                        ? "bg-sky-500/10"
                        : ""
                    }`}
                  >
                    <td className="py-2 pr-4 font-medium">{exp.name}</td>
                    <td className="py-2 pr-4">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          exp.is_simulated
                            ? "bg-amber-500/20 text-amber-500"
                            : "bg-emerald-500/20 text-emerald-500"
                        }`}
                      >
                        {exp.execution_mode}
                      </span>
                    </td>
                    <td className="py-2 pr-4 font-mono">{exp.controller_type}</td>
                    <td className="py-2 pr-4">
                      {exp.objective_achieved ? "Objective Met" : exp.status}
                    </td>
                    <td className="py-2 pr-4 font-mono">{exp.total_captures}</td>
                    <td className="py-2 pr-4 font-mono">{exp.total_actions}</td>
                    <td className="py-2 pr-4 font-mono">
                      {exp.total_duration_ms.toFixed(0)} ms
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
