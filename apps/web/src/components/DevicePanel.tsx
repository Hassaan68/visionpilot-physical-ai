"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Cpu, Eye, EyeOff, Plus, Radio, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { DeviceRecord, SystemStatus } from "@/lib/schemas";

interface DevicePanelProps {
  devices: DeviceRecord[];
  systemStatus?: SystemStatus;
  selectedDeviceIds: string[];
  onToggleSelectDevice: (deviceId: string) => void;
}

function DevicePreviewBox({ deviceId }: { deviceId: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["preview", deviceId],
    queryFn: () => api.getDevicePreview(deviceId),
    refetchInterval: 2000,
    retry: false,
  });

  if (isLoading) {
    return <p className="text-xs text-slate-500">Fetching bandwidth-controlled preview…</p>;
  }
  if (error || !data) {
    return (
      <p className="text-xs text-slate-500">
        No live preview frame published yet for this device.
      </p>
    );
  }
  return (
    <div className="mt-2 overflow-hidden rounded-md border border-slate-700/40 bg-black">
      <img
        src={`data:${data.mime_type};base64,${data.image_base64}`}
        alt={`Preview from ${deviceId}`}
        className="h-36 w-full object-contain"
      />
      <div className="bg-slate-900/80 px-2 py-1 text-[11px] text-slate-300">
        Low-bandwidth preview ({data.width}×{data.height}) • ≤2 FPS throttled
      </div>
    </div>
  );
}

export function DevicePanel({
  devices,
  systemStatus,
  selectedDeviceIds,
  onToggleSelectDevice,
}: DevicePanelProps) {
  const queryClient = useQueryClient();
  const [scenario, setScenario] = useState("underexposed");
  const [previewEnabledIds, setPreviewEnabledIds] = useState<Record<string, boolean>>({});
  const [actionError, setActionError] = useState<string | null>(null);

  const spawnMutation = useMutation({
    mutationFn: () => api.spawnSimulatedDevice({ scenario, send_previews: true }),
    onSuccess: (created) => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["devices"] });
      void queryClient.invalidateQueries({ queryKey: ["systemStatus"] });
      if (!selectedDeviceIds.includes(created.device_id)) {
        onToggleSelectDevice(created.device_id);
      }
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const stopMutation = useMutation({
    mutationFn: (deviceId: string) => api.stopSimulatedDevice(deviceId),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["devices"] });
      void queryClient.invalidateQueries({ queryKey: ["systemStatus"] });
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const captureMutation = useMutation({
    mutationFn: (deviceId: string) => api.captureSingleDevice(deviceId),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["captures"] });
    },
    onError: (err: Error) => setActionError(err.message),
  });

  const scenarios = systemStatus?.available_scenarios ?? [
    { name: "underexposed", description: "Dark scene requiring +EV or torch" },
    { name: "overexposed", description: "Bright clipped scene requiring -EV" },
    { name: "blurry", description: "Defocused scene requiring autofocus" },
    { name: "color_variation_a", description: "Multi-device warm/underexposed unit A" },
    { name: "color_variation_b", description: "Multi-device cool/overexposed unit B" },
    { name: "unsupported_operation", description: "Hardware without torch/AF and narrow EV" },
    { name: "device_disconnect", description: "Simulates sudden disconnect" },
    { name: "command_timeout", description: "Simulates hung exposure command" },
  ];

  return (
    <section className="vp-card p-4" aria-label="Connected Camera Devices">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <Radio className="h-4 w-4 text-sky-500" />
            Connected Devices &amp; Hardware Capabilities
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Select one or more connected Android or simulated cameras to include in an experiment.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Simulation scenario"
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            className="rounded-md border border-slate-300 bg-transparent px-2.5 py-1.5 text-xs dark:border-slate-700"
          >
            {scenarios.map((s) => (
              <option key={s.name} value={s.name} className="text-slate-900">
                Sim: {s.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => spawnMutation.mutate()}
            disabled={spawnMutation.isPending}
            className="inline-flex items-center gap-1.5 rounded-md bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-500 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            {spawnMutation.isPending ? "Spawning…" : "Spawn Simulated Camera"}
          </button>
        </div>
      </div>

      {actionError && (
        <div
          role="alert"
          className="mb-3 rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-400"
        >
          {actionError}
        </div>
      )}

      {devices.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
          No camera devices connected yet. Connect an Android device via WebSocket pairing or spawn
          a reproducible simulated camera above.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {devices.map((device) => {
            const activeCam =
              device.capabilities.cameras.find(
                (c) => c.camera_id === device.capabilities.active_camera_id
              ) ?? device.capabilities.cameras[0];
            const isConnected = device.connection_state === "connected";
            const isSelected = selectedDeviceIds.includes(device.device_id);
            const showPreview = Boolean(previewEnabledIds[device.device_id]);

            return (
              <div
                key={device.device_id}
                className={`rounded-lg border p-3 transition ${
                  isSelected
                    ? "border-sky-500 bg-sky-500/5"
                    : "border-slate-200 dark:border-slate-800"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <label className="flex cursor-pointer items-start gap-2">
                    <input
                      type="checkbox"
                      checked={isSelected}
                      disabled={!isConnected}
                      onChange={() => onToggleSelectDevice(device.device_id)}
                      className="mt-1 h-4 w-4 accent-sky-500"
                    />
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-semibold">{device.device_name}</span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            device.is_simulated
                              ? "bg-amber-500/20 text-amber-500"
                              : "bg-emerald-500/20 text-emerald-500"
                          }`}
                        >
                          {device.is_simulated ? "Simulated" : "Physical Android"}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            isConnected
                              ? "bg-emerald-500/15 text-emerald-500"
                              : "bg-slate-500/20 text-slate-400"
                          }`}
                        >
                          {device.connection_state}
                        </span>
                      </div>
                      <p className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
                        {device.device_id}
                        {device.simulation_scenario ? ` • scenario=${device.simulation_scenario}` : ""}
                      </p>
                    </div>
                  </label>

                  <div className="flex items-center gap-1">
                    {isConnected && (
                      <>
                        <button
                          type="button"
                          title="Toggle low-bandwidth preview"
                          onClick={() =>
                            setPreviewEnabledIds((prev) => ({
                              ...prev,
                              [device.device_id]: !prev[device.device_id],
                            }))
                          }
                          className="rounded border border-slate-300 p-1.5 text-xs hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                        >
                          {showPreview ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        </button>
                        <button
                          type="button"
                          title="Single verified capture"
                          onClick={() => captureMutation.mutate(device.device_id)}
                          disabled={captureMutation.isPending}
                          className="rounded border border-slate-300 p-1.5 text-xs hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                        >
                          <Camera className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                    {device.is_simulated && isConnected && (
                      <button
                        type="button"
                        title="Disconnect simulated camera"
                        onClick={() => stopMutation.mutate(device.device_id)}
                        className="rounded border border-red-500/30 p-1.5 text-xs text-red-400 hover:bg-red-500/10"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>

                {activeCam && (
                  <div className="mt-2.5 grid grid-cols-2 gap-1.5 rounded-md bg-slate-100 p-2 text-[11px] dark:bg-slate-900/70 sm:grid-cols-4">
                    <div>
                      <span className="text-slate-500">EV Range</span>
                      <div className="font-mono font-medium">
                        [{activeCam.exposure_compensation_min}, {activeCam.exposure_compensation_max}]
                        {" "}(now {device.current_settings.exposure_compensation})
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-500">Zoom</span>
                      <div className="font-mono font-medium">
                        {activeCam.zoom_ratio_min}x–{activeCam.zoom_ratio_max}x (now{" "}
                        {device.current_settings.zoom_ratio.toFixed(1)}x)
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-500">Autofocus</span>
                      <div className="font-medium">
                        {activeCam.supports_autofocus ? "Supported" : "Unsupported"}
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-500">Torch</span>
                      <div className="font-medium">
                        {activeCam.supports_torch
                          ? device.current_settings.torch_enabled
                            ? "ON"
                            : "Supported (OFF)"
                          : "Unsupported"}
                      </div>
                    </div>
                  </div>
                )}

                <div className="mt-2 flex items-center gap-3 text-[11px] text-slate-500 dark:text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <Cpu className="h-3 w-3" /> v{device.app_version}
                  </span>
                  {device.battery_pct != null && <span>Battery: {device.battery_pct}%</span>}
                  {device.thermal_status && <span>Thermal: {device.thermal_status}</span>}
                </div>

                {showPreview && isConnected && <DevicePreviewBox deviceId={device.device_id} />}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
