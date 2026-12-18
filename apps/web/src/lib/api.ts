import { z } from "zod";
import {
  CaptureRecord,
  CaptureRecordSchema,
  DeviceRecord,
  DeviceRecordSchema,
  ExperimentDetail,
  ExperimentDetailSchema,
  ExperimentSummary,
  ExperimentSummarySchema,
  PreviewFrame,
  PreviewFrameSchema,
  QualityObjective,
  QualityObjectiveSchema,
  SystemStatus,
  SystemStatusSchema,
} from "./schemas";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

export const WS_BASE_URL =
  process.env.NEXT_PUBLIC_WS_BASE_URL ?? API_BASE_URL.replace(/^http/, "ws");

async function requestJson<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as { detail?: unknown };
      if (typeof errBody.detail === "string") {
        detail = errBody.detail;
      } else if (errBody.detail && typeof errBody.detail === "object") {
        detail = JSON.stringify(errBody.detail);
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  const data: unknown = await res.json();
  return schema.parse(data);
}

export function resolveImageUrl(imageUrl: string): string {
  if (imageUrl.startsWith("http://") || imageUrl.startsWith("https://")) {
    return imageUrl;
  }
  return `${API_BASE_URL}${imageUrl}`;
}

export function reportDownloadUrl(
  experimentId: string,
  format: "markdown" | "json" | "csv"
): string {
  return `${API_BASE_URL}/api/v1/experiments/${experimentId}/report?format=${format}`;
}

export const api = {
  getSystemStatus: (): Promise<SystemStatus> =>
    requestJson("/api/v1/system/status", SystemStatusSchema),

  getObjectivePresets: (): Promise<QualityObjective[]> =>
    requestJson("/api/v1/objectives/presets", z.array(QualityObjectiveSchema)),

  listDevices: (): Promise<DeviceRecord[]> =>
    requestJson("/api/v1/devices", z.array(DeviceRecordSchema)),

  getDevicePreview: (deviceId: string): Promise<PreviewFrame> =>
    requestJson(`/api/v1/devices/${deviceId}/preview`, PreviewFrameSchema),

  spawnSimulatedDevice: (body: {
    scenario: string;
    device_id?: string;
    device_name?: string;
    send_previews?: boolean;
  }): Promise<DeviceRecord> =>
    requestJson("/api/v1/simulator/devices", DeviceRecordSchema, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  stopSimulatedDevice: async (deviceId: string): Promise<void> => {
    const res = await fetch(`${API_BASE_URL}/api/v1/simulator/devices/${deviceId}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      throw new Error(`Failed to stop simulated device ${deviceId} (HTTP ${res.status})`);
    }
  },

  captureSingleDevice: (deviceId: string): Promise<CaptureRecord> =>
    requestJson(`/api/v1/devices/${deviceId}/capture`, CaptureRecordSchema, {
      method: "POST",
    }),

  sendDeviceCommand: async (
    deviceId: string,
    commandType: string,
    params: Record<string, unknown>
  ): Promise<unknown> => {
    const res = await fetch(`${API_BASE_URL}/api/v1/devices/${deviceId}/commands`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command_type: commandType, params }),
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(errText || `Command failed (HTTP ${res.status})`);
    }
    return res.json();
  },

  listCaptures: (limit = 20): Promise<CaptureRecord[]> =>
    requestJson(`/api/v1/captures?limit=${limit}`, z.array(CaptureRecordSchema)),

  listExperiments: (): Promise<ExperimentSummary[]> =>
    requestJson("/api/v1/experiments", z.array(ExperimentSummarySchema)),

  getExperiment: (experimentId: string): Promise<ExperimentDetail> =>
    requestJson(`/api/v1/experiments/${experimentId}`, ExperimentDetailSchema),

  startExperiment: (body: {
    name: string;
    device_ids: string[];
    controller_type: "standard_capture" | "deterministic_controller" | "langgraph_agent";
    objective: QualityObjective;
    max_iterations: number;
  }): Promise<ExperimentSummary> =>
    requestJson("/api/v1/experiments", ExperimentSummarySchema, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  cancelExperiment: async (experimentId: string): Promise<void> => {
    await fetch(`${API_BASE_URL}/api/v1/experiments/${experimentId}/cancel`, {
      method: "POST",
    });
  },

  restartExperiment: (experimentId: string): Promise<ExperimentSummary> =>
    requestJson(`/api/v1/experiments/${experimentId}/restart`, ExperimentSummarySchema, {
      method: "POST",
    }),
};
