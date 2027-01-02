package io.github.tungkernel.teleport.app

import android.content.Context
import io.github.tungkernel.teleport.core.DirectEndpoint
import io.github.tungkernel.teleport.core.DirectLinkAction
import io.github.tungkernel.teleport.core.DirectLinkConstants
import io.github.tungkernel.teleport.core.DirectLinkPhase
import io.github.tungkernel.teleport.core.DirectLinkRole
import io.github.tungkernel.teleport.core.DirectLinkSession
import io.github.tungkernel.teleport.core.DirectLinkUri
import io.github.tungkernel.teleport.net.LocalHotspotManager
import io.github.tungkernel.teleport.net.WifiDirectConnector
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

interface DirectWifiDriver {
    suspend fun startHost(
        port: Int = DirectLinkConstants.DEFAULT_PORT,
        deviceIdPrefix: String = "",
        certFingerprintPrefix: String = "",
    ): DirectEndpoint

    suspend fun stopHost()

    suspend fun connectClient(endpoint: DirectEndpoint): Boolean

    suspend fun disconnectClient()
}

class AndroidDirectWifiDriver(context: Context) : DirectWifiDriver {
    private val hotspot = LocalHotspotManager(context)
    private val connector = WifiDirectConnector(context)

    val boundNetwork get() = connector.boundNetwork

    override suspend fun startHost(
        port: Int,
        deviceIdPrefix: String,
        certFingerprintPrefix: String,
    ): DirectEndpoint = hotspot.startHost(port, deviceIdPrefix, certFingerprintPrefix)

    override suspend fun stopHost() = hotspot.stopHost()

    override suspend fun connectClient(endpoint: DirectEndpoint): Boolean = connector.connect(endpoint)

    override suspend fun disconnectClient() = connector.disconnect()
}

data class DirectModeState(
    val role: DirectLinkRole = DirectLinkRole.NONE,
    val phase: DirectLinkPhase = DirectLinkPhase.IDLE,
    val endpoint: DirectEndpoint? = null,
    val uri: String? = null,
    val lastError: String? = null,
)

/**
 * Điều phối chế độ kết nối trực tiếp không cần router trên Android.
 *
 * Nối máy trạng thái `DirectLinkSession` (`:core`) với `DirectWifiDriver` (`:net`),
 * tự động hẹn giờ tắt SoftAP sau thời gian chờ không có peer kết nối (mặc định 120s).
 */
class DirectModeController(
    private val driver: DirectWifiDriver,
    private val scope: CoroutineScope,
    private val clockSeconds: () -> Double = { System.nanoTime() / NANOS_PER_SECOND },
    private val onPeerTarget: (suspend (DirectEndpoint) -> Unit)? = null,
) {
    private val session = DirectLinkSession()
    private val _state = MutableStateFlow(DirectModeState())
    val state: StateFlow<DirectModeState> = _state.asStateFlow()

    private var timerJob: Job? = null

    suspend fun startHost(
        port: Int = DirectLinkConstants.DEFAULT_PORT,
        deviceIdPrefix: String = "",
        certFingerprintPrefix: String = "",
        idleTimeoutSeconds: Double = DirectLinkConstants.DEFAULT_IDLE_TIMEOUT_SECONDS,
    ): DirectEndpoint {
        val actions = session.startHost(clockSeconds(), idleTimeoutSeconds)
        publishState(lastError = null)
        scheduleTimer()

        var startedEndpoint: DirectEndpoint? = null
        for (action in actions) {
            if (action is DirectLinkAction.StartHost) {
                startedEndpoint = invokeDriverStartHost(port, deviceIdPrefix, certFingerprintPrefix)
            }
        }
        if (session.phase != DirectLinkPhase.STARTING_HOST) {
            withContext(NonCancellable) {
                runCatching { driver.stopHost() }
            }
            throw CancellationException("Phiên phát trực tiếp đã bị dừng trong lúc khởi tạo")
        }
        val endpoint = requireNotNull(startedEndpoint) { "Không khởi tạo được điểm phát cục bộ" }
        session.hostStarted(endpoint, clockSeconds())
        publishState(lastError = null)
        scheduleTimer()
        return endpoint
    }

    private suspend fun invokeDriverStartHost(
        port: Int,
        deviceIdPrefix: String,
        certFingerprintPrefix: String,
    ): DirectEndpoint =
        try {
            driver.startHost(port, deviceIdPrefix, certFingerprintPrefix)
        } catch (exc: CancellationException) {
            withContext(NonCancellable) {
                runCatching { driver.stopHost() }
                if (session.phase == DirectLinkPhase.STARTING_HOST) {
                    session.hostFailed()
                }
                cancelTimer()
                publishState(lastError = null)
            }
            throw exc
        } catch (exc: Exception) {
            if (session.phase == DirectLinkPhase.STARTING_HOST) {
                session.hostFailed()
            }
            cancelTimer()
            publishState(lastError = exc.message ?: "Không thể bật điểm phát cục bộ")
            throw exc
        }

    suspend fun connectViaUri(
        uri: String,
        connectTimeoutSeconds: Double = DirectLinkConstants.DEFAULT_CONNECT_TIMEOUT_SECONDS,
    ): DirectEndpoint {
        val endpoint = DirectLinkUri.decode(uri)
        return connectEndpoint(endpoint, connectTimeoutSeconds)
    }

    suspend fun connectEndpoint(
        endpoint: DirectEndpoint,
        connectTimeoutSeconds: Double = DirectLinkConstants.DEFAULT_CONNECT_TIMEOUT_SECONDS,
    ): DirectEndpoint {
        val actions = session.startClient(endpoint, clockSeconds(), connectTimeoutSeconds)
        publishState(lastError = null)
        scheduleTimer()

        var connected = false
        for (action in actions) {
            if (action is DirectLinkAction.ConnectClient) {
                connected =
                    try {
                        driver.connectClient(action.endpoint)
                    } catch (exc: CancellationException) {
                        withContext(NonCancellable) {
                            val stopActions = session.stop("connect_cancelled")
                            if (stopActions.isNotEmpty()) {
                                teardown(stopActions, error = null)
                            } else {
                                runCatching { driver.disconnectClient() }
                                cancelTimer()
                                publishState(lastError = null)
                            }
                        }
                        throw exc
                    } catch (exc: Exception) {
                        teardown(session.stop("connect_error"), error = exc.message)
                        throw exc
                    }
            }
        }
        if (session.phase != DirectLinkPhase.CONNECTING_CLIENT) {
            withContext(NonCancellable) {
                runCatching { driver.disconnectClient() }
            }
            throw CancellationException("Kết nối Wi-Fi trực tiếp đã bị hủy")
        }
        if (!connected) {
            teardown(session.stop("connect_failed"), error = "Không thể nối vào Wi-Fi tạm của máy kia")
            error("Không thể nối vào Wi-Fi tạm của máy kia")
        }
        onPeerTarget?.invoke(endpoint)
        return endpoint
    }

    fun onPeerConnected() {
        session.peerConnected()
        publishState(lastError = null)
        scheduleTimer()
    }

    fun onPeerDisconnected() {
        session.peerDisconnected(clockSeconds())
        publishState(lastError = null)
        scheduleTimer()
    }

    suspend fun stop(reason: String = "user") {
        cancelTimer()
        val actions = session.stop(reason)
        if (actions.isEmpty()) return
        teardown(actions, error = null)
    }

    private suspend fun teardown(
        actions: List<DirectLinkAction>,
        error: String?,
    ) {
        try {
            for (action in actions) {
                when (action) {
                    is DirectLinkAction.StopHost -> driver.stopHost()
                    is DirectLinkAction.DisconnectClient -> driver.disconnectClient()
                    else -> Unit
                }
            }
        } finally {
            session.stopped()
            cancelTimer()
            publishState(lastError = error)
        }
    }

    private fun scheduleTimer() {
        cancelTimer()
        val deadline = session.nextDeadline() ?: return
        val delayMs = ((deadline - clockSeconds()).coerceAtLeast(0.0) * MILLIS_PER_SECOND).toLong()
        timerJob =
            scope.launch {
                delay(delayMs)
                val actions = session.tick(clockSeconds())
                if (actions.isNotEmpty()) {
                    teardown(actions, error = null)
                }
            }
    }

    private fun cancelTimer() {
        timerJob?.cancel()
        timerJob = null
    }

    private fun publishState(lastError: String?) {
        val ep = session.endpoint
        _state.value =
            DirectModeState(
                role = session.role,
                phase = session.phase,
                endpoint = ep,
                uri = ep?.let { DirectLinkUri.encode(it) },
                lastError = lastError,
            )
    }

    companion object {
        private const val NANOS_PER_SECOND = 1_000_000_000.0
        private const val MILLIS_PER_SECOND = 1_000.0
    }
}
