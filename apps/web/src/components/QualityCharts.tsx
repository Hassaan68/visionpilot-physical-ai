"use client";

import React from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { CaptureRecord, CrossDeviceComparison } from "@/lib/schemas";

interface QualityChartsProps {
  captures: CaptureRecord[];
  comparisons: CrossDeviceComparison[];
}

export function QualityCharts({ captures, comparisons }: QualityChartsProps) {
  const evaluated = captures.filter((c) => c.quality_metrics != null);

  if (evaluated.length === 0) {
    return (
      <div className="vp-card p-6 text-sm text-slate-500 dark:text-slate-400">
        No evaluated capture telemetry yet. Run an experiment or capture a frame to populate
        deterministic CV metric charts.
      </div>
    );
  }

  const series = evaluated.map((c, idx) => ({
    label: `I${c.iteration} (${c.device_id.slice(-6)})`,
    index: idx + 1,
    sharpness: c.quality_metrics?.sharpness_laplacian_var ?? 0,
    brightness: c.quality_metrics?.brightness_mean ?? 0,
    highlightClip: c.quality_metrics?.highlight_clipping_pct ?? 0,
    shadowClip: c.quality_metrics?.shadow_clipping_pct ?? 0,
    contrast: c.quality_metrics?.contrast_rms ?? 0,
    noise: c.quality_metrics?.noise_estimate_immerkaer ?? 0,
  }));

  const deltaESeries = comparisons.map((cmp, idx) => ({
    round: `Round ${idx + 1}`,
    maxDeltaE: cmp.max_delta_e_ciede2000,
    meanDeltaE: cmp.mean_delta_e_ciede2000,
    brightnessSpread: cmp.max_brightness_spread,
  }));

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div className="vp-card p-4">
        <h3 className="mb-1 text-sm font-semibold">Brightness &amp; Contrast Progression</h3>
        <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
          Rec.709 mean luminance (0–255) and RMS contrast across capture iterations.
        </p>
        <div className="h-56 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line
                type="monotone"
                dataKey="brightness"
                name="Mean Brightness"
                stroke="#0ea5e9"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
              <Line
                type="monotone"
                dataKey="contrast"
                name="RMS Contrast"
                stroke="#8b5cf6"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="vp-card p-4">
        <h3 className="mb-1 text-sm font-semibold">Sharpness (Laplacian Variance)</h3>
        <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
          Higher values indicate crisper edge focus on the same optical scene.
        </p>
        <div className="h-56 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line
                type="monotone"
                dataKey="sharpness"
                name="Laplacian Var"
                stroke="#10b981"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="vp-card p-4">
        <h3 className="mb-1 text-sm font-semibold">Clipping (%) &amp; Immerkaer Noise</h3>
        <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
          Highlight/shadow saturation percentages and additive noise estimate.
        </p>
        <div className="h-56 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line
                type="monotone"
                dataKey="highlightClip"
                name="Highlight Clip %"
                stroke="#f59e0b"
                strokeWidth={2}
              />
              <Line
                type="monotone"
                dataKey="shadowClip"
                name="Shadow Clip %"
                stroke="#64748b"
                strokeWidth={2}
              />
              <Line
                type="monotone"
                dataKey="noise"
                name="Noise Estimate"
                stroke="#ef4444"
                strokeWidth={2}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {deltaESeries.length > 0 && (
        <div className="vp-card p-4">
          <h3 className="mb-1 text-sm font-semibold">
            Cross-Device Relative Consistency (ΔE00)
          </h3>
          <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
            Relative CIE Lab ΔE00 between paired devices (not absolute colour calibration).
          </p>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={deltaESeries}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
                <XAxis dataKey="round" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line
                  type="monotone"
                  dataKey="maxDeltaE"
                  name="Max Pairwise ΔE00"
                  stroke="#ec4899"
                  strokeWidth={2}
                />
                <Line
                  type="monotone"
                  dataKey="brightnessSpread"
                  name="Brightness Spread"
                  stroke="#06b6d4"
                  strokeWidth={2}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}
