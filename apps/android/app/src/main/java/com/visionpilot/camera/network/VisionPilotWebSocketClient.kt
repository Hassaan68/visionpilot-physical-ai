package com.visionpilot.camera.network

import com.visionpilot.camera.camera.CameraControlAdapter
import com.visionpilot.camera.protocol.CommandRequestPayload
import com.visionpilot.camera.protocol.DeviceHeartbeatPayload
import com.visionpilot.camera.protocol.DeviceRegisterPayload
import com.visionpilot.camera.protocol.ProtocolEnvelope
import com.visionpilot.camera.protocol.VisionPilotJson
import com.visionpilot.camera.service.CommandDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.decodeFromJsonElement
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    RECONNECTING,
    ERROR
}

data class ClientStatus(
    val state: ConnectionState = ConnectionState.DISCONNECTED,
    val lastEvent: String = "Ready — grant camera permission & consent to connect",
    val reconnectAttempt: Int = 0
)

/**
 * OkHttp WebSocket client implementing VisionPilot protocol v1.0.0 with
 * pairing-token auth, periodic heartbeats, and bounded exponential backoff reconnect.
 */
class VisionPilotWebSocketClient(
    private val deviceId: String,
    private val deviceName: String,
    private val appVersion: String,
    private val camera: CameraControlAdapter,
    private val dispatcher: CommandDispatcher,
    private val scope: CoroutineScope,
    private val onSettingsUpdated: () -> Unit
) {
    private val okHttp = OkHttpClient.Builder()
        .pingInterval(20, TimeUnit.SECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    private val _status = MutableStateFlow(ClientStatus())
    val status: StateFlow<ClientStatus> = _status.asStateFlow()

    private val manuallyStopped = AtomicBoolean(true)
    private var webSocket: WebSocket? = null
    private var heartbeatJob: Job? = null
    private var reconnectJob: Job? = null

    private var currentWsUrl: String = ""
    private var currentPairingToken: String = ""

    fun connect(wsUrl: String, pairingToken: String) {
        currentWsUrl = wsUrl.trim()
        currentPairingToken = pairingToken.trim()
        manuallyStopped.set(false)
        reconnectJob?.cancel()
        openSocket(attempt = 0)
    }

    fun disconnect(reason: String = "User disconnected") {
        manuallyStopped.set(true)
        reconnectJob?.cancel()
        heartbeatJob?.cancel()
        webSocket?.close(1000, reason)
        webSocket = null
        _status.value = ClientStatus(
            state = ConnectionState.DISCONNECTED,
            lastEvent = reason,
            reconnectAttempt = 0
        )
    }

    private fun openSocket(attempt: Int) {
        if (manuallyStopped.get()) return
        _status.value = ClientStatus(
            state = if (attempt == 0) ConnectionState.CONNECTING else ConnectionState.RECONNECTING,
            lastEvent = if (attempt == 0) "Connecting to backend..." else "Reconnecting (attempt $attempt)...",
            reconnectAttempt = attempt
        )

        val request = try {
            Request.Builder()
                .url(currentWsUrl)
                .header("X-VisionPilot-Pairing-Token", currentPairingToken)
                .build()
        } catch (t: Throwable) {
            _status.value = ClientStatus(
                state = ConnectionState.ERROR,
                lastEvent = "Invalid WebSocket URL: ${t.message}"
            )
            return
        }

        webSocket = okHttp.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                val register = DeviceRegisterPayload(
                    deviceId = deviceId,
                    deviceName = deviceName,
                    platform = "android",
                    isSimulated = false,
                    appVersion = appVersion,
                    pairingToken = currentPairingToken,
                    capabilities = camera.getCapabilities(),
                    currentSettings = camera.getCurrentSettings()
                )
                val envelope = ProtocolEnvelope.wrap("device.register", register)
                webSocket.send(VisionPilotJson.encodeToString(envelope))
                _status.value = ClientStatus(
                    state = ConnectionState.CONNECTED,
                    lastEvent = "Connected & registered as $deviceId",
                    reconnectAttempt = 0
                )
                startHeartbeat(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                scope.launch {
                    handleIncomingFrame(webSocket, text)
                }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                heartbeatJob?.cancel()
                if (code == 4401) {
                    manuallyStopped.set(true)
                    _status.value = ClientStatus(
                        state = ConnectionState.ERROR,
                        lastEvent = "Pairing rejected (4401 Unauthorized): check pairing token"
                    )
                    return
                }
                scheduleReconnect(attempt + 1, "Closed ($code): $reason")
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                heartbeatJob?.cancel()
                scheduleReconnect(attempt + 1, "Connection error: ${t.message ?: "network failure"}")
            }
        })
    }

    private fun startHeartbeat(socket: WebSocket) {
        heartbeatJob?.cancel()
        heartbeatJob = scope.launch {
            while (isActive && !manuallyStopped.get()) {
                delay(10_000L)
                val hb = DeviceHeartbeatPayload(
                    deviceId = deviceId,
                    activeCameraId = camera.getCapabilities().activeCameraId,
                    currentSettings = camera.getCurrentSettings()
                )
                val env = ProtocolEnvelope.wrap("device.heartbeat", hb)
                socket.send(VisionPilotJson.encodeToString(env))
            }
        }
    }

    private fun scheduleReconnect(nextAttempt: Int, cause: String) {
        if (manuallyStopped.get()) return
        if (nextAttempt > 6) {
            _status.value = ClientStatus(
                state = ConnectionState.ERROR,
                lastEvent = "Max reconnect attempts reached ($cause)",
                reconnectAttempt = nextAttempt
            )
            return
        }
        val backoffMs = (1000L * (1L shl (nextAttempt - 1).coerceAtMost(4))).coerceAtMost(15_000L)
        _status.value = ClientStatus(
            state = ConnectionState.RECONNECTING,
            lastEvent = "$cause — retrying in ${backoffMs / 1000}s",
            reconnectAttempt = nextAttempt
        )
        reconnectJob?.cancel()
        reconnectJob = scope.launch {
            delay(backoffMs)
            openSocket(nextAttempt)
        }
    }

    private suspend fun handleIncomingFrame(socket: WebSocket, rawText: String) {
        val envelope = try {
            VisionPilotJson.decodeFromString<ProtocolEnvelope>(rawText)
        } catch (t: Throwable) {
            _status.value = _status.value.copy(lastEvent = "Ignored malformed frame: ${t.message}")
            return
        }

        when (envelope.messageType) {
            "command.request" -> {
                val cmd = VisionPilotJson.decodeFromJsonElement<CommandRequestPayload>(envelope.payload)
                _status.value = _status.value.copy(lastEvent = "Executing ${cmd.commandType}...")
                val outcome = dispatcher.handle(cmd)
                val ackEnv = ProtocolEnvelope.wrap("command.ack", outcome.ack)
                socket.send(VisionPilotJson.encodeToString(ackEnv))
                outcome.capture?.let { cap ->
                    val capEnv = ProtocolEnvelope.wrap("capture.result", cap)
                    socket.send(VisionPilotJson.encodeToString(capEnv))
                }
                onSettingsUpdated()
                _status.value = _status.value.copy(
                    lastEvent = "${cmd.commandType} -> ${outcome.ack.status}"
                )
            }

            "error" -> {
                _status.value = _status.value.copy(lastEvent = "Server error: ${envelope.payload}")
            }
        }
    }
}
