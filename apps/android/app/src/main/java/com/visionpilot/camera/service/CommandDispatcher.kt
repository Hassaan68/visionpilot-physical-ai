package com.visionpilot.camera.service

import com.visionpilot.camera.camera.CameraControlAdapter
import com.visionpilot.camera.protocol.CaptureResultPayload
import com.visionpilot.camera.protocol.CommandAckPayload
import com.visionpilot.camera.protocol.CommandRequestPayload
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

data class CommandExecutionOutcome(
    val ack: CommandAckPayload,
    val capture: CaptureResultPayload? = null
)

/**
 * Validates and executes remote commands with strict capability verification,
 * explicit user consent gating, duplicate-command protection, and timeouts.
 * Never reports unsupported settings as successfully applied.
 */
class CommandDispatcher(
    private val deviceId: String,
    private val camera: CameraControlAdapter,
    private val isRemoteControlConsented: () -> Boolean
) {
    private val seenIdempotencyKeys = ConcurrentHashMap<String, CommandExecutionOutcome>()

    suspend fun handle(request: CommandRequestPayload): CommandExecutionOutcome {
        seenIdempotencyKeys[request.idempotencyKey]?.let { return it }

        val startedNanos = System.nanoTime()
        if (!isRemoteControlConsented()) {
            return CommandExecutionOutcome(
                ack = CommandAckPayload(
                    commandId = request.commandId,
                    status = "rejected",
                    errorCode = "USER_CONSENT_REVOKED",
                    errorMessage = "Remote camera control is paused or not consented by user",
                    appliedSettings = camera.getCurrentSettings(),
                    durationMs = elapsedMs(startedNanos)
                )
            )
        }

        val outcome = try {
            withTimeout(request.timeoutMs.toLong().coerceIn(500L, 60_000L)) {
                executeValidated(request, startedNanos)
            }
        } catch (_: TimeoutCancellationException) {
            CommandExecutionOutcome(
                ack = CommandAckPayload(
                    commandId = request.commandId,
                    status = "timeout",
                    errorCode = "COMMAND_TIMEOUT",
                    errorMessage = "Command '${request.commandType}' exceeded ${request.timeoutMs}ms",
                    appliedSettings = camera.getCurrentSettings(),
                    durationMs = elapsedMs(startedNanos)
                )
            )
        } catch (unsupported: UnsupportedOperationException) {
            CommandExecutionOutcome(
                ack = CommandAckPayload(
                    commandId = request.commandId,
                    status = "unsupported",
                    errorCode = "CAPABILITY_UNSUPPORTED",
                    errorMessage = unsupported.message ?: "Hardware capability unsupported",
                    appliedSettings = camera.getCurrentSettings(),
                    durationMs = elapsedMs(startedNanos)
                )
            )
        } catch (t: Throwable) {
            CommandExecutionOutcome(
                ack = CommandAckPayload(
                    commandId = request.commandId,
                    status = "failed",
                    errorCode = "COMMAND_EXECUTION_FAILED",
                    errorMessage = t.message ?: t.javaClass.simpleName,
                    appliedSettings = camera.getCurrentSettings(),
                    durationMs = elapsedMs(startedNanos)
                )
            )
        }

        seenIdempotencyKeys[request.idempotencyKey] = outcome
        return outcome
    }

    private suspend fun executeValidated(
        request: CommandRequestPayload,
        startedNanos: Long
    ): CommandExecutionOutcome {
        val caps = camera.getCapabilities()
        val active = caps.activeCamera()
            ?: throw IllegalStateException("Active camera capability missing")

        return when (request.commandType) {
            "get_capabilities" -> CommandExecutionOutcome(
                ack = CommandAckPayload(
                    commandId = request.commandId,
                    status = "succeeded",
                    appliedSettings = camera.getCurrentSettings(),
                    capabilities = caps,
                    durationMs = elapsedMs(startedNanos)
                )
            )

            "set_exposure" -> {
                val ev = request.params["exposure_compensation"]?.jsonPrimitive?.intOrNull
                    ?: return rejected(request.commandId, "INVALID_PARAM", "exposure_compensation int required", startedNanos)
                if (ev < active.exposureCompensationMin || ev > active.exposureCompensationMax) {
                    return unsupported(
                        request.commandId,
                        "EV_OUT_OF_RANGE",
                        "EV $ev outside [${active.exposureCompensationMin}, ${active.exposureCompensationMax}]",
                        startedNanos
                    )
                }
                val applied = camera.setExposureCompensation(ev)
                CommandExecutionOutcome(
                    ack = CommandAckPayload(
                        commandId = request.commandId,
                        status = "succeeded",
                        appliedSettings = applied,
                        durationMs = elapsedMs(startedNanos)
                    )
                )
            }

            "trigger_autofocus" -> {
                if (!active.supportsAutofocus) {
                    return unsupported(
                        request.commandId,
                        "AUTOFOCUS_UNSUPPORTED",
                        "Camera '${active.cameraId}' does not support autofocus",
                        startedNanos
                    )
                }
                val x = request.params["x"]?.jsonPrimitive?.doubleOrNull ?: 0.5
                val y = request.params["y"]?.jsonPrimitive?.doubleOrNull ?: 0.5
                if (x !in 0.0..1.0 || y !in 0.0..1.0) {
                    return rejected(request.commandId, "INVALID_PARAM", "x and y must be in [0, 1]", startedNanos)
                }
                val applied = camera.triggerAutofocus(x.toFloat(), y.toFloat())
                CommandExecutionOutcome(
                    ack = CommandAckPayload(
                        commandId = request.commandId,
                        status = "succeeded",
                        appliedSettings = applied,
                        durationMs = elapsedMs(startedNanos)
                    )
                )
            }

            "set_zoom" -> {
                val ratio = request.params["zoom_ratio"]?.jsonPrimitive?.doubleOrNull
                    ?: return rejected(request.commandId, "INVALID_PARAM", "zoom_ratio required", startedNanos)
                if (ratio < active.zoomRatioMin || ratio > active.zoomRatioMax) {
                    return unsupported(
                        request.commandId,
                        "ZOOM_OUT_OF_RANGE",
                        "Zoom $ratio outside [${active.zoomRatioMin}, ${active.zoomRatioMax}]",
                        startedNanos
                    )
                }
                val applied = camera.setZoomRatio(ratio.toFloat())
                CommandExecutionOutcome(
                    ack = CommandAckPayload(
                        commandId = request.commandId,
                        status = "succeeded",
                        appliedSettings = applied,
                        durationMs = elapsedMs(startedNanos)
                    )
                )
            }

            "set_torch" -> {
                val enabled = request.params["enabled"]?.jsonPrimitive?.booleanOrNull
                    ?: return rejected(request.commandId, "INVALID_PARAM", "boolean enabled required", startedNanos)
                if (enabled && !active.supportsTorch) {
                    return unsupported(
                        request.commandId,
                        "TORCH_UNSUPPORTED",
                        "Camera '${active.cameraId}' does not have a torch/flash unit",
                        startedNanos
                    )
                }
                val applied = camera.setTorch(enabled)
                CommandExecutionOutcome(
                    ack = CommandAckPayload(
                        commandId = request.commandId,
                        status = "succeeded",
                        appliedSettings = applied,
                        durationMs = elapsedMs(startedNanos)
                    )
                )
            }

            "select_camera" -> {
                val targetId = request.params["camera_id"]?.jsonPrimitive?.content
                    ?: return rejected(request.commandId, "INVALID_PARAM", "camera_id required", startedNanos)
                if (caps.cameras.none { it.cameraId == targetId }) {
                    return unsupported(
                        request.commandId,
                        "CAMERA_NOT_FOUND",
                        "Camera '$targetId' not available on device",
                        startedNanos
                    )
                }
                val (newCaps, newSettings) = camera.selectCamera(targetId)
                CommandExecutionOutcome(
                    ack = CommandAckPayload(
                        commandId = request.commandId,
                        status = "succeeded",
                        appliedSettings = newSettings,
                        capabilities = newCaps,
                        durationMs = elapsedMs(startedNanos)
                    )
                )
            }

            "capture_image" -> {
                val captured = camera.captureJpeg()
                val captureId = UUID.randomUUID().toString()
                val payload = CaptureResultPayload(
                    commandId = request.commandId,
                    captureId = captureId,
                    deviceId = deviceId,
                    isSimulated = false,
                    mimeType = "image/jpeg",
                    width = captured.width,
                    height = captured.height,
                    imageBase64 = captured.base64,
                    sha256 = captured.sha256,
                    cameraSettings = captured.settings
                )
                CommandExecutionOutcome(
                    ack = CommandAckPayload(
                        commandId = request.commandId,
                        status = "succeeded",
                        appliedSettings = captured.settings,
                        metadata = mapOf("capture_id" to captureId),
                        durationMs = elapsedMs(startedNanos)
                    ),
                    capture = payload
                )
            }

            else -> unsupported(
                request.commandId,
                "UNKNOWN_COMMAND",
                "Unsupported command '${request.commandType}'",
                startedNanos
            )
        }
    }

    private fun unsupported(
        commandId: String,
        code: String,
        message: String,
        startedNanos: Long
    ): CommandExecutionOutcome = CommandExecutionOutcome(
        ack = CommandAckPayload(
            commandId = commandId,
            status = "unsupported",
            errorCode = code,
            errorMessage = message,
            appliedSettings = camera.getCurrentSettings(),
            durationMs = elapsedMs(startedNanos)
        )
    )

    private fun rejected(
        commandId: String,
        code: String,
        message: String,
        startedNanos: Long
    ): CommandExecutionOutcome = CommandExecutionOutcome(
        ack = CommandAckPayload(
            commandId = commandId,
            status = "rejected",
            errorCode = code,
            errorMessage = message,
            appliedSettings = camera.getCurrentSettings(),
            durationMs = elapsedMs(startedNanos)
        )
    )

    private fun elapsedMs(startedNanos: Long): Double =
        ((System.nanoTime() - startedNanos) / 1_000_000.0).coerceAtLeast(0.0)
}
