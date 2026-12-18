import { z } from "zod";

export const PROTOCOL_VERSION = "1.0.0" as const;

export const ResolutionSchema = z.object({
  width: z.number().int().min(64).max(16384),
  height: z.number().int().min(64).max(16384),
});

export const LensFacingSchema = z.enum(["back", "front", "external"]);

export const CameraLensCapabilitySchema = z.object({
  camera_id: z.string().min(1).max(64),
  lens_facing: LensFacingSchema,
  exposure_compensation_min: z.number().int().min(-64).max(0),
  exposure_compensation_max: z.number().int().min(0).max(64),
  exposure_compensation_step: z.number().positive().max(4.0),
  zoom_ratio_min: z.number().positive(),
  zoom_ratio_max: z.number().positive(),
  supports_autofocus: z.boolean(),
  supports_torch: z.boolean(),
  supported_resolutions: z.array(ResolutionSchema).min(1),
});

export const DeviceCapabilitiesSchema = z.object({
  active_camera_id: z.string().min(1).max(64),
  cameras: z.array(CameraLensCapabilitySchema).min(1),
});

export const CameraSettingsSchema = z.object({
  camera_id: z.string().min(1).max(64),
  exposure_compensation: z.number().int(),
  zoom_ratio: z.number().positive(),
  torch_enabled: z.boolean(),
  focus_point_x: z.number().min(0).max(1),
  focus_point_y: z.number().min(0).max(1),
  focus_locked: z.boolean(),
});

export const DevicePlatformSchema = z.enum(["android", "simulator"]);

export const CommandTypeSchema = z.enum([
  "capture_image",
  "set_exposure",
  "trigger_autofocus",
  "set_zoom",
  "set_torch",
  "select_camera",
  "get_capabilities",
]);

export const CommandStatusSchema = z.enum([
  "succeeded",
  "failed",
  "unsupported",
  "rejected",
  "timeout",
]);

export type Resolution = z.infer<typeof ResolutionSchema>;
export type CameraLensCapability = z.infer<typeof CameraLensCapabilitySchema>;
export type DeviceCapabilities = z.infer<typeof DeviceCapabilitiesSchema>;
export type CameraSettings = z.infer<typeof CameraSettingsSchema>;
export type DevicePlatform = z.infer<typeof DevicePlatformSchema>;
export type CommandType = z.infer<typeof CommandTypeSchema>;
export type CommandStatus = z.infer<typeof CommandStatusSchema>;
