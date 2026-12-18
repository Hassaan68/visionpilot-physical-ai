package com.visionpilot.camera.protocol

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import java.time.Instant
import java.util.UUID

const val PROTOCOL_VERSION = "1.0.0"

val VisionPilotJson = Json {
    ignoreUnknownKeys = true
    encodeDefaults = true
    explicitNulls = false
}

fun utcNowIso(): String = Instant.now().toString()

@Serializable
data class ProtocolEnvelope(
    @SerialName("protocol_version") val protocolVersion: String = PROTOCOL_VERSION,
    @SerialName("message_id") val messageId: String = UUID.randomUUID().toString(),
    @SerialName("message_type") val messageType: String,
    @SerialName("timestamp_utc") val timestampUtc: String = utcNowIso(),
    val payload: JsonObject
) {
    companion object {
        inline fun <reified T> wrap(messageType: String, payload: T): ProtocolEnvelope {
            val obj = VisionPilotJson.encodeToJsonElement(payload).jsonObject
            return ProtocolEnvelope(
                protocolVersion = PROTOCOL_VERSION,
                messageType = messageType,
                payload = obj
            )
        }
    }
}

@Serializable
data class Resolution(
    val width: Int,
    val height: Int
)

@Serializable
data class CameraLensCapability(
    @SerialName("camera_id") val cameraId: String,
    @SerialName("lens_facing") val lensFacing: String,
    @SerialName("exposure_compensation_min") val exposureCompensationMin: Int,
    @SerialName("exposure_compensation_max") val exposureCompensationMax: Int,
    @SerialName("exposure_compensation_step") val exposureCompensationStep: Double,
    @SerialName("zoom_ratio_min") val zoomRatioMin: Double,
    @SerialName("zoom_ratio_max") val zoomRatioMax: Double,
    @SerialName("supports_autofocus") val supportsAutofocus: Boolean,
    @SerialName("supports_torch") val supportsTorch: Boolean,
    @SerialName("supported_resolutions") val supportedResolutions: List<Resolution>
)

@Serializable
data class DeviceCapabilities(
    @SerialName("active_camera_id") val activeCameraId: String,
    val cameras: List<CameraLensCapability>
) {
    fun activeCamera(): CameraLensCapability? =
        cameras.firstOrNull { it.cameraId == activeCameraId }
}

@Serializable
data class CameraSettings(
    @SerialName("camera_id") val cameraId: String,
    @SerialName("exposure_compensation") val exposureCompensation: Int = 0,
    @SerialName("zoom_ratio") val zoomRatio: Double = 1.0,
    @SerialName("torch_enabled") val torchEnabled: Boolean = false,
    @SerialName("focus_point_x") val focusPointX: Double = 0.5,
    @SerialName("focus_point_y") val focusPointY: Double = 0.5,
    @SerialName("focus_locked") val focusLocked: Boolean = false
)

@Serializable
data class DeviceRegisterPayload(
    @SerialName("device_id") val deviceId: String,
    @SerialName("device_name") val deviceName: String,
    val platform: String = "android",
    @SerialName("is_simulated") val isSimulated: Boolean = false,
    @SerialName("app_version") val appVersion: String,
    @SerialName("pairing_token") val pairingToken: String,
    val capabilities: DeviceCapabilities,
    @SerialName("current_settings") val currentSettings: CameraSettings
)

@Serializable
data class DeviceHeartbeatPayload(
    @SerialName("device_id") val deviceId: String,
    @SerialName("battery_pct") val batteryPct: Int? = null,
    @SerialName("thermal_status") val thermalStatus: String? = null,
    @SerialName("active_camera_id") val activeCameraId: String,
    @SerialName("current_settings") val currentSettings: CameraSettings
)

@Serializable
data class CommandRequestPayload(
    @SerialName("command_id") val commandId: String,
    @SerialName("idempotency_key") val idempotencyKey: String,
    @SerialName("command_type") val commandType: String,
    val params: Map<String, JsonElement> = emptyMap(),
    @SerialName("timeout_ms") val timeoutMs: Int = 10000,
    @SerialName("issued_at_utc") val issuedAtUtc: String = utcNowIso()
)

@Serializable
data class CommandAckPayload(
    @SerialName("command_id") val commandId: String,
    val status: String,
    @SerialName("error_code") val errorCode: String? = null,
    @SerialName("error_message") val errorMessage: String? = null,
    @SerialName("applied_settings") val appliedSettings: CameraSettings? = null,
    val capabilities: DeviceCapabilities? = null,
    val metadata: Map<String, String> = emptyMap(),
    @SerialName("executed_at_utc") val executedAtUtc: String = utcNowIso(),
    @SerialName("duration_ms") val durationMs: Double
)

@Serializable
data class CaptureResultPayload(
    @SerialName("command_id") val commandId: String,
    @SerialName("capture_id") val captureId: String,
    @SerialName("device_id") val deviceId: String,
    @SerialName("is_simulated") val isSimulated: Boolean = false,
    @SerialName("mime_type") val mimeType: String = "image/jpeg",
    val width: Int,
    val height: Int,
    @SerialName("image_base64") val imageBase64: String,
    val sha256: String,
    @SerialName("camera_settings") val cameraSettings: CameraSettings,
    val metadata: Map<String, String> = emptyMap(),
    @SerialName("captured_at_device_utc") val capturedAtDeviceUtc: String = utcNowIso()
)
