package com.visionpilot.camera

import com.visionpilot.camera.camera.CameraControlAdapter
import com.visionpilot.camera.camera.CapturedImageData
import com.visionpilot.camera.protocol.CameraLensCapability
import com.visionpilot.camera.protocol.CameraSettings
import com.visionpilot.camera.protocol.CommandRequestPayload
import com.visionpilot.camera.protocol.DeviceCapabilities
import com.visionpilot.camera.protocol.ProtocolEnvelope
import com.visionpilot.camera.protocol.Resolution
import com.visionpilot.camera.protocol.VisionPilotJson
import com.visionpilot.camera.service.CommandDispatcher
import kotlinx.coroutines.delay
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private class FakeCameraAdapter(
    private val supportsTorch: Boolean = false,
    private val supportsAf: Boolean = true,
    private val stallCaptureMs: Long = 0L
) : CameraControlAdapter {

    var exposureCalls = 0
    private var settings = CameraSettings(cameraId = "back")
    private var capabilities = DeviceCapabilities(
        activeCameraId = "back",
        cameras = listOf(
            CameraLensCapability(
                cameraId = "back",
                lensFacing = "back",
                exposureCompensationMin = -4,
                exposureCompensationMax = 4,
                exposureCompensationStep = 0.33,
                zoomRatioMin = 1.0,
                zoomRatioMax = 3.0,
                supportsAutofocus = supportsAf,
                supportsTorch = supportsTorch,
                supportedResolutions = listOf(Resolution(1280, 720))
            )
        )
    )

    override fun getCapabilities(): DeviceCapabilities = capabilities
    override fun getCurrentSettings(): CameraSettings = settings

    override suspend fun setExposureCompensation(index: Int): CameraSettings {
        exposureCalls++
        settings = settings.copy(exposureCompensation = index)
        return settings
    }

    override suspend fun triggerAutofocus(x: Float, y: Float): CameraSettings {
        settings = settings.copy(focusPointX = x.toDouble(), focusPointY = y.toDouble(), focusLocked = true)
        return settings
    }

    override suspend fun setZoomRatio(ratio: Float): CameraSettings {
        settings = settings.copy(zoomRatio = ratio.toDouble())
        return settings
    }

    override suspend fun setTorch(enabled: Boolean): CameraSettings {
        settings = settings.copy(torchEnabled = enabled)
        return settings
    }

    override suspend fun selectCamera(cameraId: String): Pair<DeviceCapabilities, CameraSettings> {
        capabilities = capabilities.copy(activeCameraId = cameraId)
        settings = settings.copy(cameraId = cameraId)
        return capabilities to settings
    }

    override suspend fun captureJpeg(maxBytes: Int): CapturedImageData {
        if (stallCaptureMs > 0) delay(stallCaptureMs)
        val fakeBytes = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0xD9.toByte())
        return CapturedImageData(
            bytes = fakeBytes,
            width = 1280,
            height = 720,
            sha256 = "a".repeat(64),
            base64 = "AAAAAAAAAAAAAAAAAAAA",
            settings = settings
        )
    }
}

class CommandDispatcherTest {

    @Test
    fun rejectsCommandsWhenUserConsentRevoked() = runTest {
        val dispatcher = CommandDispatcher(
            deviceId = "android-test-1",
            camera = FakeCameraAdapter(),
            isRemoteControlConsented = { false }
        )
        val outcome = dispatcher.handle(
            CommandRequestPayload(
                commandId = "cmd-1",
                idempotencyKey = "idem-1",
                commandType = "capture_image"
            )
        )
        assertEquals("rejected", outcome.ack.status)
        assertEquals("USER_CONSENT_REVOKED", outcome.ack.errorCode)
        assertNull(outcome.capture)
    }

    @Test
    fun neverReportsUnsupportedTorchOrOutOfRangeExposureAsSucceeded() = runTest {
        val dispatcher = CommandDispatcher(
            deviceId = "android-test-2",
            camera = FakeCameraAdapter(supportsTorch = false),
            isRemoteControlConsented = { true }
        )

        val torchRes = dispatcher.handle(
            CommandRequestPayload(
                commandId = "cmd-torch",
                idempotencyKey = "idem-torch",
                commandType = "set_torch",
                params = mapOf("enabled" to JsonPrimitive(true))
            )
        )
        assertEquals("unsupported", torchRes.ack.status)
        assertEquals("TORCH_UNSUPPORTED", torchRes.ack.errorCode)

        val evRes = dispatcher.handle(
            CommandRequestPayload(
                commandId = "cmd-ev-high",
                idempotencyKey = "idem-ev-high",
                commandType = "set_exposure",
                params = mapOf("exposure_compensation" to JsonPrimitive(10))
            )
        )
        assertEquals("unsupported", evRes.ack.status)
        assertEquals("EV_OUT_OF_RANGE", evRes.ack.errorCode)
    }

    @Test
    fun protectsAgainstDuplicateCommandsViaIdempotencyKey() = runTest {
        val camera = FakeCameraAdapter()
        val dispatcher = CommandDispatcher(
            deviceId = "android-test-3",
            camera = camera,
            isRemoteControlConsented = { true }
        )
        val req = CommandRequestPayload(
            commandId = "cmd-ev",
            idempotencyKey = "same-idem-key",
            commandType = "set_exposure",
            params = mapOf("exposure_compensation" to JsonPrimitive(2))
        )
        val first = dispatcher.handle(req)
        val second = dispatcher.handle(req.copy(commandId = "cmd-ev-dup"))
        assertEquals("succeeded", first.ack.status)
        assertEquals(first.ack.commandId, second.ack.commandId)
        assertEquals(1, camera.exposureCalls)
    }

    @Test
    fun capturesImageAndSerializesProtocolEnvelope() = runTest {
        val dispatcher = CommandDispatcher(
            deviceId = "android-test-4",
            camera = FakeCameraAdapter(),
            isRemoteControlConsented = { true }
        )
        val outcome = dispatcher.handle(
            CommandRequestPayload(
                commandId = "cmd-cap",
                idempotencyKey = "idem-cap",
                commandType = "capture_image"
            )
        )
        assertEquals("succeeded", outcome.ack.status)
        assertNotNull(outcome.capture)
        assertEquals(false, outcome.capture!!.isSimulated)

        val jsonText = VisionPilotJson.encodeToString(
            ProtocolEnvelope.wrap("capture.result", outcome.capture!!)
        )
        assertTrue(jsonText.contains("\"protocol_version\":\"1.0.0\""))
        assertTrue(jsonText.contains("\"is_simulated\":false"))
    }
}
