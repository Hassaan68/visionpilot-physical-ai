import { z } from "zod";

export const ResolutionSchema = z.object({
  width: z.number(),
  height: z.number(),
});

export const CameraLensCapabilitySchema = z.object({
  camera_id: z.string(),
  lens_facing: z.enum(["back", "front", "external"]),
  exposure_compensation_min: z.number(),
  exposure_compensation_max: z.number(),
  exposure_compensation_step: z.number(),
  zoom_ratio_min: z.number(),
  zoom_ratio_max: z.number(),
  supports_autofocus: z.boolean(),
  supports_torch: z.boolean(),
  supported_resolutions: z.array(ResolutionSchema),
});

export const DeviceCapabilitiesSchema = z.object({
  active_camera_id: z.string(),
  cameras: z.array(CameraLensCapabilitySchema),
});

export const CameraSettingsSchema = z.object({
  camera_id: z.string(),
  exposure_compensation: z.number(),
  zoom_ratio: z.number(),
  torch_enabled: z.boolean(),
  focus_point_x: z.number(),
  focus_point_y: z.number(),
  focus_locked: z.boolean(),
});

export const DeviceRecordSchema = z.object({
  device_id: z.string(),
  device_name: z.string(),
  platform: z.enum(["android", "simulator"]),
  is_simulated: z.boolean(),
  app_version: z.string(),
  session_id: z.string(),
  connection_state: z.enum(["connected", "stale", "disconnected"]),
  capabilities: DeviceCapabilitiesSchema,
  current_settings: CameraSettingsSchema,
  battery_pct: z.number().nullable().optional(),
  thermal_status: z.string().nullable().optional(),
  simulation_scenario: z.string().nullable().optional(),
  connected_at_utc: z.string(),
  last_heartbeat_utc: z.string(),
  latest_capture_id: z.string().nullable().optional(),
});

export const ImageQualityMetricsSchema = z.object({
  capture_id: z.string(),
  device_id: z.string(),
  is_simulated: z.boolean(),
  width: z.number(),
  height: z.number(),
  sharpness_laplacian_var: z.number(),
  tenengrad_energy: z.number(),
  fft_high_freq_ratio: z.number(),
  is_blurry: z.boolean(),
  brightness_mean: z.number(),
  brightness_median: z.number(),
  brightness_p5: z.number(),
  brightness_p95: z.number(),
  histogram_skewness: z.number(),
  highlight_clipping_pct: z.number(),
  shadow_clipping_pct: z.number(),
  contrast_rms: z.number(),
  dynamic_range_p95_p5: z.number(),
  noise_estimate_immerkaer: z.number(),
  mean_rgb: z.tuple([z.number(), z.number(), z.number()]),
  mean_lab: z.tuple([z.number(), z.number(), z.number()]),
  reference_ciede2000_mean: z.number().nullable().optional(),
  reference_ciede2000_max: z.number().nullable().optional(),
  reference_is_certified: z.boolean().nullable().optional(),
  reference_warning: z.string().nullable().optional(),
  meets_objective: z.boolean(),
  failing_criteria: z.array(z.string()),
  evaluated_at_utc: z.string(),
});

export const CaptureRecordSchema = z.object({
  capture_id: z.string(),
  experiment_id: z.string().nullable().optional(),
  iteration: z.number(),
  command_id: z.string(),
  device_id: z.string(),
  is_simulated: z.boolean(),
  mime_type: z.string(),
  width: z.number(),
  height: z.number(),
  image_url: z.string(),
  sha256: z.string(),
  size_bytes: z.number(),
  camera_settings: CameraSettingsSchema,
  captured_at_device_utc: z.string(),
  received_at_server_utc: z.string(),
  quality_metrics: ImageQualityMetricsSchema.nullable().optional(),
});

export const CrossDevicePairSchema = z.object({
  device_a: z.string(),
  device_b: z.string(),
  capture_a: z.string(),
  capture_b: z.string(),
  mean_delta_e_ciede2000: z.number(),
  brightness_diff: z.number(),
  contrast_diff: z.number(),
  sharpness_ratio: z.number(),
  wb_rgb_ratio_diff: z.tuple([z.number(), z.number(), z.number()]),
});

export const CrossDeviceComparisonSchema = z.object({
  comparison_id: z.string(),
  is_relative_consistency: z.boolean(),
  calibration_disclaimer: z.string(),
  is_simulated: z.boolean(),
  device_ids: z.array(z.string()),
  capture_ids: z.array(z.string()),
  pairs: z.array(CrossDevicePairSchema),
  max_delta_e_ciede2000: z.number(),
  mean_delta_e_ciede2000: z.number(),
  max_brightness_spread: z.number(),
  within_threshold: z.boolean().nullable().optional(),
  threshold_delta_e: z.number().nullable().optional(),
  compared_at_utc: z.string(),
});

export const TraceEventSchema = z.object({
  event_id: z.string(),
  experiment_id: z.string(),
  iteration: z.number(),
  event_type: z.string(),
  tool_name: z.string().nullable().optional(),
  device_id: z.string().nullable().optional(),
  summary: z.string(),
  details: z.record(z.unknown()),
  latency_ms: z.number().nullable().optional(),
  timestamp_utc: z.string(),
});

export const QualityThresholdsSchema = z.object({
  min_sharpness_laplacian: z.number(),
  target_brightness_min: z.number(),
  target_brightness_max: z.number(),
  max_highlight_clipping_pct: z.number(),
  max_shadow_clipping_pct: z.number(),
  min_contrast_rms: z.number(),
  max_noise_estimate: z.number(),
  max_cross_device_delta_e: z.number().nullable().optional(),
  max_reference_ciede2000: z.number().nullable().optional(),
});

export const QualityObjectiveSchema = z.object({
  preset_name: z.string(),
  description: z.string(),
  thresholds: QualityThresholdsSchema,
});

export const ExperimentSummarySchema = z.object({
  experiment_id: z.string(),
  name: z.string(),
  status: z.enum(["pending", "running", "completed", "failed", "cancelled"]),
  execution_mode: z.enum(["simulation", "physical", "mixed"]),
  is_simulated: z.boolean(),
  controller_type: z.enum([
    "standard_capture",
    "deterministic_controller",
    "langgraph_agent",
  ]),
  device_ids: z.array(z.string()),
  objective: QualityObjectiveSchema,
  max_iterations: z.number(),
  iterations_completed: z.number(),
  objective_achieved: z.boolean(),
  stop_reason: z.string().nullable().optional(),
  total_captures: z.number(),
  total_actions: z.number(),
  tool_failures: z.number(),
  total_prompt_tokens: z.number(),
  total_completion_tokens: z.number(),
  estimated_cost_usd: z.number(),
  total_duration_ms: z.number(),
  initial_settings_by_device: z.record(CameraSettingsSchema),
  final_settings_by_device: z.record(CameraSettingsSchema),
  created_at_utc: z.string(),
  started_at_utc: z.string().nullable().optional(),
  completed_at_utc: z.string().nullable().optional(),
  error_message: z.string().nullable().optional(),
});

export const ExperimentDetailSchema = ExperimentSummarySchema.extend({
  captures: z.array(CaptureRecordSchema),
  comparisons: z.array(CrossDeviceComparisonSchema),
  trace_events: z.array(TraceEventSchema),
  report_markdown: z.string().nullable().optional(),
});

export const SystemStatusSchema = z.object({
  status: z.string(),
  host: z.string(),
  port: z.number(),
  llm_mode: z.string(),
  llm_model: z.string(),
  api_key_required: z.boolean(),
  connected_devices: z.number(),
  connected_simulated_devices: z.number(),
  connected_physical_devices: z.number(),
  active_mode: z.enum(["simulation", "physical", "mixed"]),
  available_scenarios: z.array(
    z.object({ name: z.string(), description: z.string() })
  ),
});

export const PreviewFrameSchema = z.object({
  device_id: z.string(),
  width: z.number(),
  height: z.number(),
  mime_type: z.string(),
  image_base64: z.string(),
  captured_at_device_utc: z.string(),
});

export type DeviceRecord = z.infer<typeof DeviceRecordSchema>;
export type CaptureRecord = z.infer<typeof CaptureRecordSchema>;
export type ImageQualityMetrics = z.infer<typeof ImageQualityMetricsSchema>;
export type CrossDeviceComparison = z.infer<typeof CrossDeviceComparisonSchema>;
export type TraceEvent = z.infer<typeof TraceEventSchema>;
export type QualityObjective = z.infer<typeof QualityObjectiveSchema>;
export type ExperimentSummary = z.infer<typeof ExperimentSummarySchema>;
export type ExperimentDetail = z.infer<typeof ExperimentDetailSchema>;
export type SystemStatus = z.infer<typeof SystemStatusSchema>;
export type PreviewFrame = z.infer<typeof PreviewFrameSchema>;
