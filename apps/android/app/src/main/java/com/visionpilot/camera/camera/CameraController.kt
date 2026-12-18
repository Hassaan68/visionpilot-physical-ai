package com.visionpilot.camera.camera

import android.content.Context
import android.graphics.BitmapFactory
import android.util.Base64
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.FocusMeteringAction
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.SurfaceOrientedMeteringPointFactory
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import com.visionpilot.camera.protocol.CameraLensCapability
import com.visionpilot.camera.protocol.CameraSettings
import com.visionpilot.camera.protocol.DeviceCapabilities
import com.visionpilot.camera.protocol.Resolution
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.guava.await
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

data class CapturedImageData(
    val bytes: ByteArray,
    val width: Int,
    val height: Int,
    val sha256: String,
    val base64: String,
    val settings: CameraSettings
)

/**
 * Hardware abstraction over CameraX enabling truthful capability enforcement
 * and pure-JVM unit testing of command dispatch logic.
 */
interface CameraControlAdapter {
    fun getCapabilities(): DeviceCapabilities
    fun getCurrentSettings(): CameraSettings
    suspend fun setExposureCompensation(index: Int): CameraSettings
    suspend fun triggerAutofocus(x: Float, y: Float): CameraSettings
    suspend fun setZoomRatio(ratio: Float): CameraSettings
    suspend fun setTorch(enabled: Boolean): CameraSettings
    suspend fun selectCamera(cameraId: String): Pair<DeviceCapabilities, CameraSettings>
    suspend fun captureJpeg(maxBytes: Int = 8 * 1024 * 1024): CapturedImageData
}

class CameraXController(
    private val context: Context,
    private val lifecycleOwner: LifecycleOwner,
    private val previewView: PreviewView
) : CameraControlAdapter {

    private val captureExecutor = Executors.newSingleThreadExecutor()
    private var cameraProvider: ProcessCameraProvider? = null
    private var activeCamera: Camera? = null
    private var imageCapture: ImageCapture? = null

    @Volatile
    private var activeCameraId: String = "back"

    @Volatile
    private var currentSettings = CameraSettings(cameraId = "back")

    @Volatile
    private var cachedCapabilities = DeviceCapabilities(
        activeCameraId = "back",
        cameras = listOf(
            CameraLensCapability(
                cameraId = "back",
                lensFacing = "back",
                exposureCompensationMin = 0,
                exposureCompensationMax = 0,
                exposureCompensationStep = 0.33,
                zoomRatioMin = 1.0,
                zoomRatioMax = 1.0,
                supportsAutofocus = true,
                supportsTorch = false,
                supportedResolutions = listOf(Resolution(1280, 720))
            )
        )
    )

    suspend fun bindCamera(cameraId: String = activeCameraId): DeviceCapabilities =
        withContext(Dispatchers.Main) {
            val provider = cameraProvider ?: ProcessCameraProvider.getInstance(context).await().also {
                cameraProvider = it
            }

            val selector = when (cameraId) {
                "front" -> CameraSelector.DEFAULT_FRONT_CAMERA
                else -> CameraSelector.DEFAULT_BACK_CAMERA
            }
            require(provider.hasCamera(selector)) {
                "Requested camera '$cameraId' is not available on this device"
            }

            val preview = Preview.Builder().build().also {
                it.surfaceProvider = previewView.surfaceProvider
            }
            val capture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                .setJpegQuality(90)
                .build()

            provider.unbindAll()
            val boundCamera = provider.bindToLifecycle(lifecycleOwner, selector, preview, capture)
            activeCamera = boundCamera
            imageCapture = capture
            activeCameraId = cameraId

            val cameras = mutableListOf<CameraLensCapability>()
            if (provider.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA)) {
                cameras.add(
                    inspectCamera(
                        id = "back",
                        facing = "back",
                        camera = if (cameraId == "back") boundCamera else null
                    )
                )
            }
            if (provider.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA)) {
                cameras.add(
                    inspectCamera(
                        id = "front",
                        facing = "front",
                        camera = if (cameraId == "front") boundCamera else null
                    )
                )
            }

            cachedCapabilities = DeviceCapabilities(
                activeCameraId = activeCameraId,
                cameras = cameras
            )
            val expState = boundCamera.cameraInfo.exposureState
            val zoomState = boundCamera.cameraInfo.zoomState.value
            currentSettings = CameraSettings(
                cameraId = activeCameraId,
                exposureCompensation = if (expState.isExposureCompensationSupported) {
                    expState.exposureCompensationIndex
                } else {
                    0
                },
                zoomRatio = zoomState?.zoomRatio?.toDouble() ?: 1.0,
                torchEnabled = false,
                focusPointX = 0.5,
                focusPointY = 0.5,
                focusLocked = false
            )
            cachedCapabilities
        }

    fun unbind() {
        cameraProvider?.unbindAll()
        activeCamera = null
        imageCapture = null
    }

    private fun inspectCamera(
        id: String,
        facing: String,
        camera: Camera?
    ): CameraLensCapability {
        if (camera == null) {
            return CameraLensCapability(
                cameraId = id,
                lensFacing = facing,
                exposureCompensationMin = -4,
                exposureCompensationMax = 4,
                exposureCompensationStep = 0.33,
                zoomRatioMin = 1.0,
                zoomRatioMax = 2.0,
                supportsAutofocus = facing == "back",
                supportsTorch = false,
                supportedResolutions = listOf(Resolution(1280, 720))
            )
        }
        val info = camera.cameraInfo
        val exp = info.exposureState
        val range = exp.exposureCompensationRange
        val step = exp.exposureCompensationStep.toDouble().let { if (it > 0.0) it else 0.33 }
        val zoom = info.zoomState.value
        val minZoom = (zoom?.minZoomRatio?.toDouble() ?: 1.0).coerceAtLeast(0.5)
        val maxZoom = (zoom?.maxZoomRatio?.toDouble() ?: 1.0).coerceAtLeast(minZoom)
        return CameraLensCapability(
            cameraId = id,
            lensFacing = facing,
            exposureCompensationMin = if (exp.isExposureCompensationSupported) range.lower else 0,
            exposureCompensationMax = if (exp.isExposureCompensationSupported) range.upper else 0,
            exposureCompensationStep = step,
            zoomRatioMin = minZoom,
            zoomRatioMax = maxZoom,
            supportsAutofocus = true,
            supportsTorch = info.hasFlashUnit(),
            supportedResolutions = listOf(Resolution(1280, 720), Resolution(1920, 1080))
        )
    }

    override fun getCapabilities(): DeviceCapabilities = cachedCapabilities

    override fun getCurrentSettings(): CameraSettings = currentSettings

    override suspend fun setExposureCompensation(index: Int): CameraSettings =
        withContext(Dispatchers.Main) {
            val cam = activeCamera ?: error("Camera is not bound")
            val exp = cam.cameraInfo.exposureState
            if (!exp.isExposureCompensationSupported || !exp.exposureCompensationRange.contains(index)) {
                throw UnsupportedOperationException(
                    "Exposure compensation $index not supported (range=${exp.exposureCompensationRange})"
                )
            }
            val appliedIndex = cam.cameraControl.setExposureCompensationIndex(index).await()
            currentSettings = currentSettings.copy(exposureCompensation = appliedIndex)
            currentSettings
        }

    override suspend fun triggerAutofocus(x: Float, y: Float): CameraSettings =
        withContext(Dispatchers.Main) {
            val cam = activeCamera ?: error("Camera is not bound")
            val width = previewView.width.coerceAtLeast(1).toFloat()
            val height = previewView.height.coerceAtLeast(1).toFloat()
            val factory = SurfaceOrientedMeteringPointFactory(width, height)
            val point = factory.createPoint(x.coerceIn(0f, 1f) * width, y.coerceIn(0f, 1f) * height)
            val action = FocusMeteringAction.Builder(
                point,
                FocusMeteringAction.FLAG_AF or FocusMeteringAction.FLAG_AE
            )
                .setAutoCancelDuration(5, TimeUnit.SECONDS)
                .build()
            val result = cam.cameraControl.startFocusAndMetering(action).await()
            currentSettings = currentSettings.copy(
                focusPointX = x.toDouble(),
                focusPointY = y.toDouble(),
                focusLocked = result.isFocusSuccessful
            )
            currentSettings
        }

    override suspend fun setZoomRatio(ratio: Float): CameraSettings =
        withContext(Dispatchers.Main) {
            val cam = activeCamera ?: error("Camera is not bound")
            val zoom = cam.cameraInfo.zoomState.value
            val minZ = zoom?.minZoomRatio ?: 1f
            val maxZ = zoom?.maxZoomRatio ?: 1f
            if (ratio < minZ || ratio > maxZ) {
                throw UnsupportedOperationException("Zoom $ratio outside [$minZ, $maxZ]")
            }
            cam.cameraControl.setZoomRatio(ratio).await()
            val actual = cam.cameraInfo.zoomState.value?.zoomRatio?.toDouble() ?: ratio.toDouble()
            currentSettings = currentSettings.copy(zoomRatio = actual)
            currentSettings
        }

    override suspend fun setTorch(enabled: Boolean): CameraSettings =
        withContext(Dispatchers.Main) {
            val cam = activeCamera ?: error("Camera is not bound")
            if (enabled && !cam.cameraInfo.hasFlashUnit()) {
                throw UnsupportedOperationException("Active camera has no flash/torch unit")
            }
            cam.cameraControl.enableTorch(enabled).await()
            currentSettings = currentSettings.copy(torchEnabled = enabled)
            currentSettings
        }

    override suspend fun selectCamera(cameraId: String): Pair<DeviceCapabilities, CameraSettings> {
        val caps = bindCamera(cameraId)
        return caps to currentSettings
    }

    override suspend fun captureJpeg(maxBytes: Int): CapturedImageData {
        val capture = imageCapture ?: error("ImageCapture use case not initialized")
        val bytes = suspendCancellableCoroutine<ByteArray> { cont ->
            capture.takePicture(
                captureExecutor,
                object : ImageCapture.OnImageCapturedCallback() {
                    override fun onCaptureSuccess(image: ImageProxy) {
                        try {
                            val buffer = image.planes[0].buffer
                            val data = ByteArray(buffer.remaining())
                            buffer.get(data)
                            cont.resume(data)
                        } catch (t: Throwable) {
                            cont.resumeWithException(t)
                        } finally {
                            image.close()
                        }
                    }

                    override fun onError(exception: ImageCaptureException) {
                        cont.resumeWithException(exception)
                    }
                }
            )
        }

        if (bytes.size > maxBytes) {
            throw IllegalStateException("Captured JPEG (${bytes.size} bytes) exceeds limit $maxBytes")
        }
        val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
        val width = opts.outWidth.coerceAtLeast(64)
        val height = opts.outHeight.coerceAtLeast(64)
        val sha256 = sha256Hex(bytes)
        val b64 = Base64.encodeToString(bytes, Base64.NO_WRAP)
        return CapturedImageData(
            bytes = bytes,
            width = width,
            height = height,
            sha256 = sha256,
            base64 = b64,
            settings = currentSettings
        )
    }

    fun shutdown() {
        unbind()
        captureExecutor.shutdown()
    }

    companion object {
        fun sha256Hex(bytes: ByteArray): String {
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            return digest.joinToString("") { "%02x".format(it) }
        }
    }
}
