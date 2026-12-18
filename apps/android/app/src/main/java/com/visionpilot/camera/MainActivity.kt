package com.visionpilot.camera

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.view.PreviewView
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.visionpilot.camera.camera.CameraXController
import com.visionpilot.camera.network.VisionPilotWebSocketClient
import com.visionpilot.camera.protocol.CameraSettings
import com.visionpilot.camera.service.CommandDispatcher
import com.visionpilot.camera.ui.VisionPilotScreen
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {

    private lateinit var previewView: PreviewView
    private lateinit var cameraController: CameraXController
    private lateinit var wsClient: VisionPilotWebSocketClient

    private var hasCameraPermission by mutableStateOf(false)
    private var serverUrl by mutableStateOf("ws://192.168.1.10:8000/ws/devices")
    private var pairingToken by mutableStateOf("")
    private var remoteConsentGranted by mutableStateOf(false)
    private var currentSettings by mutableStateOf(CameraSettings(cameraId = "back"))

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        hasCameraPermission = granted
        if (granted) {
            bindCameraSafe()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
        }
        cameraController = CameraXController(
            context = this,
            lifecycleOwner = this,
            previewView = previewView
        )

        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID)
            ?.take(8) ?: "device"
        val deviceId = "android-${Build.MODEL.lowercase().replace(Regex("[^a-z0-9]+"), "-")}-$androidId"
        val deviceName = "${Build.MANUFACTURER} ${Build.MODEL}"

        val dispatcher = CommandDispatcher(
            deviceId = deviceId,
            camera = cameraController,
            isRemoteControlConsented = { remoteConsentGranted && hasCameraPermission }
        )

        wsClient = VisionPilotWebSocketClient(
            deviceId = deviceId,
            deviceName = deviceName,
            appVersion = BuildConfig.VERSION_NAME,
            camera = cameraController,
            dispatcher = dispatcher,
            scope = lifecycleScope,
            onSettingsUpdated = {
                currentSettings = cameraController.getCurrentSettings()
            }
        )

        hasCameraPermission = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.CAMERA
        ) == PackageManager.PERMISSION_GRANTED

        if (hasCameraPermission) {
            bindCameraSafe()
        } else {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }

        setContent {
            MaterialTheme(colorScheme = darkColorScheme()) {
                val clientStatus by wsClient.status.collectAsState()
                VisionPilotScreen(
                    hasCameraPermission = hasCameraPermission,
                    onRequestPermission = { permissionLauncher.launch(Manifest.permission.CAMERA) },
                    previewView = previewView,
                    serverUrl = serverUrl,
                    onServerUrlChange = { serverUrl = it },
                    pairingToken = pairingToken,
                    onPairingTokenChange = { pairingToken = it },
                    remoteConsentGranted = remoteConsentGranted,
                    onRemoteConsentChange = { consented ->
                        remoteConsentGranted = consented
                        if (!consented) {
                            wsClient.disconnect("User revoked remote camera consent")
                        }
                    },
                    clientStatus = clientStatus,
                    currentSettings = currentSettings,
                    onConnectClick = {
                        if (hasCameraPermission && remoteConsentGranted) {
                            wsClient.connect(serverUrl, pairingToken)
                        }
                    },
                    onDisconnectClick = {
                        wsClient.disconnect("Manual stop by user")
                    }
                )
            }
        }
    }

    private fun bindCameraSafe() {
        lifecycleScope.launch {
            runCatching {
                cameraController.bindCamera("back")
                currentSettings = cameraController.getCurrentSettings()
            }
        }
    }

    override fun onStop() {
        super.onStop()
        // Prevent covert background camera access: disconnect when app leaves foreground
        wsClient.disconnect("App moved to background; camera session closed")
    }

    override fun onDestroy() {
        super.onDestroy()
        wsClient.disconnect("Activity destroyed")
        cameraController.shutdown()
    }
}
