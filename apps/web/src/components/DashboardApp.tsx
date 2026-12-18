"use client";

import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Camera, Moon, ShieldCheck, Sun } from "lucide-react";
import { api, resolveImageUrl, WS_BASE_URL } from "@/lib/api";
import { DevicePanel } from "./DevicePanel";
import { ExperimentWorkbench } from "./ExperimentWorkbench";
import { useTheme } from "./Providers";

export function DashboardApp() {
  const queryClient = useQueryClient();
  const { theme, toggleTheme } = useTheme();
  const [selectedDeviceIds, setSelectedDeviceIds] = useState<string[]>([]);
  const [activeExperimentId, setActiveExperimentId] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  const statusQuery = useQuery({
    queryKey: ["systemStatus"],
    queryFn: api.getSystemStatus,
    refetchInterval: 5000,
  });

  const presetsQuery = useQuery({
    queryKey: ["objectivePresets"],
    queryFn: api.getObjectivePresets,
  });

  const devicesQuery = useQuery({
    queryKey: ["devices"],
    queryFn: api.listDevices,
    refetchInterval: 4000,
  });

  const capturesQuery = useQuery({
    queryKey: ["captures"],
    queryFn: () => api.listCaptures(12),
    refetchInterval: 5000,
  });

  const experimentsQuery = useQuery({
    queryKey: ["experiments"],
    queryFn: api.listExperiments,
    refetchInterval: 4000,
  });

  // Live backend WebSocket event listener
  useEffect(() => {
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(`${WS_BASE_URL}/ws/events`);
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => setWsConnected(false);
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(String(evt.data)) as { event_type?: string };
          if (!msg.event_type || msg.event_type === "ping") return;
          if (msg.event_type.startsWith("device.")) {
            void queryClient.invalidateQueries({ queryKey: ["devices"] });
            void queryClient.invalidateQueries({ queryKey: ["systemStatus"] });
          } else if (msg.event_type.startsWith("capture.")) {
            void queryClient.invalidateQueries({ queryKey: ["captures"] });
          } else if (msg.event_type.startsWith("experiment.")) {
            void queryClient.invalidateQueries({ queryKey: ["experiments"] });
            void queryClient.invalidateQueries({ queryKey: ["experiment"] });
          }
        } catch {
          // ignore unparseable event
        }
      };
    } catch {
      setWsConnected(false);
    }
    return () => {
      ws?.close();
    };
  }, [queryClient]);

  const devices = devicesQuery.data ?? [];
  const experiments = experimentsQuery.data ?? [];
  const captures = capturesQuery.data ?? [];
  const presets = presetsQuery.data ?? [];

  const effectiveActiveExpId =
    activeExperimentId ?? (experiments[0]?.experiment_id ?? null);

  const toggleSelectDevice = (deviceId: string) => {
    setSelectedDeviceIds((prev) =>
      prev.includes(deviceId) ? prev.filter((id) => id !== deviceId) : [...prev, deviceId]
    );
  };

  const activeMode = statusQuery.data?.active_mode ?? "simulation";

  return (
    <div className="min-h-screen">
      {/* Top Header */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur dark:border-slate-800 dark:bg-slate-950/90">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-600 text-white">
              <Camera className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight">VisionPilot</h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Agentic Multi-Camera Calibration &amp; Imaging Framework
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              data-testid="execution-mode-banner"
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold uppercase ${
                activeMode === "physical"
                  ? "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400"
                  : "bg-amber-500/20 text-amber-700 dark:text-amber-400"
              }`}
            >
              {activeMode === "physical" ? (
                <ShieldCheck className="h-3.5 w-3.5" />
              ) : (
                <AlertTriangle className="h-3.5 w-3.5" />
              )}
              {activeMode === "physical"
                ? "Physical Device Mode"
                : activeMode === "mixed"
                  ? "Mixed Mode (Physical + Simulated)"
                  : "Simulation Mode"}
            </span>

            <span className="rounded-full border border-slate-300 px-2.5 py-1 text-xs text-slate-600 dark:border-slate-700 dark:text-slate-300">
              LLM: {statusQuery.data?.llm_mode ?? "…"}
            </span>

            <span
              className={`rounded-full px-2.5 py-1 text-xs ${
                wsConnected
                  ? "bg-emerald-500/15 text-emerald-500"
                  : "bg-slate-500/15 text-slate-400"
              }`}
            >
              {wsConnected ? "Live Stream" : "Polling"}
            </span>

            <button
              type="button"
              aria-label="Toggle dark or light theme"
              onClick={toggleTheme}
              className="rounded-md border border-slate-300 p-2 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        {statusQuery.isError && (
          <div
            role="alert"
            className="rounded-lg border border-red-500/40 bg-red-500/10 p-4 text-sm text-red-400"
          >
            Unable to reach VisionPilot backend at <code>{process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"}</code>.
            Start the backend server and reload.
          </div>
        )}

        <DevicePanel
          devices={devices}
          systemStatus={statusQuery.data}
          selectedDeviceIds={selectedDeviceIds}
          onToggleSelectDevice={toggleSelectDevice}
        />

        <ExperimentWorkbench
          selectedDeviceIds={selectedDeviceIds}
          presets={presets}
          experiments={experiments}
          activeExperimentId={effectiveActiveExpId}
          onSelectExperiment={setActiveExperimentId}
        />

        {/* Latest Captured Images across Devices */}
        {captures.length > 0 && (
          <section className="vp-card p-4" aria-label="Latest Captures">
            <h2 className="mb-3 text-base font-semibold">Latest Captured Images</h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {captures.slice(0, 8).map((cap) => (
                <div
                  key={cap.capture_id}
                  className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800"
                >
                  <img
                    src={resolveImageUrl(cap.image_url)}
                    alt={`Latest frame from ${cap.device_id}`}
                    className="h-28 w-full bg-black object-contain"
                  />
                  <div className="p-2 text-[11px]">
                    <div className="truncate font-mono font-medium">{cap.device_id}</div>
                    <div className="text-slate-500">
                      {cap.is_simulated ? "SIM" : "HW"} • {cap.width}×{cap.height}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
