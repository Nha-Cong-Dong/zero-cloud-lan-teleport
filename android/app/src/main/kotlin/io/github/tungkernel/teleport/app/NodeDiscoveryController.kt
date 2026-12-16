package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.net.DiscoveryService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** Điều phối quét mDNS (tiền cảnh + màn Radar) và quảng bá mDNS cho [TeleportNode]. */
internal class NodeDiscoveryController(
    private val selfDeviceId: String,
    private val discoveryFactory: (() -> DiscoveryService)?,
    private val onDevicesFound: (List<DiscoveredDevice>) -> Unit,
) {
    private val lock = Any()

    @Volatile
    private var service: DiscoveryService? = null

    @Volatile
    var foregroundActive: Boolean = false
        private set

    @Volatile
    private var radarActive: Boolean = false

    private val _discoveredPeers = MutableStateFlow<List<DiscoveredDevice>>(emptyList())
    val discoveredPeers: StateFlow<List<DiscoveredDevice>> = _discoveredPeers.asStateFlow()

    fun startRadar() {
        synchronized(lock) { radarActive = true }
        syncScanning()
    }

    fun stopRadar() {
        synchronized(lock) { radarActive = false }
        syncScanning()
    }

    fun setForeground(active: Boolean) {
        synchronized(lock) { foregroundActive = active }
        syncScanning()
    }

    fun syncScanning() {
        val shouldScan = synchronized(lock) { foregroundActive || radarActive }
        if (!shouldScan) {
            service?.stopScanning()
            _discoveredPeers.value = emptyList()
            return
        }
        val svc = getOrCreate() ?: return
        svc.startScanning(selfDeviceId = selfDeviceId) { found ->
            _discoveredPeers.value = found
            onDevicesFound(found)
        }
    }

    fun syncAdvertising(
        listening: Boolean,
        settings: AppSettings,
        waitingForPairing: Boolean,
        boundPort: Int,
        canAdvertise: Boolean = true,
    ) {
        if (!listening) {
            return
        }
        val shouldAdvertise = canAdvertise && ((!settings.stealth && settings.visible) || waitingForPairing)
        if (!shouldAdvertise) {
            service?.stopAdvertising()
        } else {
            getOrCreate()?.startAdvertising(
                deviceId = selfDeviceId,
                deviceName = settings.deviceName,
                port = boundPort,
                stealth = false,
            )
        }
    }

    fun stopAdvertising() {
        service?.stopAdvertising()
    }

    fun stop() {
        val svc = synchronized(lock) { service?.also { service = null } }
        svc?.stop()
        _discoveredPeers.value = emptyList()
    }

    private fun getOrCreate(): DiscoveryService? {
        val factory = discoveryFactory ?: return null
        synchronized(lock) {
            return service ?: factory().also { service = it }
        }
    }
}

/** Nhóm callback trạng thái cho [BackgroundPresenceController]. */
internal class BackgroundPresenceCallbacks(
    val isListening: () -> Boolean,
    val isForeground: () -> Boolean,
    val isBackgroundListenEnabled: () -> Boolean,
    val hasActiveTransfers: () -> Boolean,
    val onSyncAdvertising: () -> Unit,
    val onSuspendPresence: () -> Unit,
    val onStopAdvertising: () -> Unit,
    val onLanReconnected: () -> Unit,
)

/** Điều phối trạng thái trực tuyến nền, độ trễ thu nhỏ, vuốt tắt ứng dụng và đồng bộ mạng LAN. */
internal class BackgroundPresenceController(
    private val scope: CoroutineScope,
    private val graceMs: Long,
    private val callbacks: BackgroundPresenceCallbacks,
) {
    private val lock = Any()

    @Volatile
    var taskRemoved: Boolean = false
        private set

    @Volatile
    var lanAvailable: Boolean = true
        private set

    @Volatile
    var suspended: Boolean = false
        private set

    private var suspendJob: Job? = null

    val canAdvertise: Boolean
        get() = !suspended && lanAvailable

    fun shouldStayOnlineNow(): Boolean =
        if (taskRemoved) {
            callbacks.hasActiveTransfers()
        } else {
            callbacks.isForeground() || callbacks.isBackgroundListenEnabled() || callbacks.hasActiveTransfers()
        }

    fun onForegroundChanged(active: Boolean) {
        if (active) {
            cancelPendingSuspend()
            taskRemoved = false
            suspended = false
            if (callbacks.isListening()) {
                callbacks.onSyncAdvertising()
            }
            return
        }
        evaluate(immediate = false)
    }

    fun onTaskRemovedChanged(removed: Boolean) {
        taskRemoved = removed
        if (removed) {
            evaluate(immediate = true)
            return
        }
        cancelPendingSuspend()
        suspended = false
        if (callbacks.isListening()) {
            callbacks.onSyncAdvertising()
        }
    }

    fun onLanNetworkChanged(
        available: Boolean,
        endpointsChanged: Boolean,
    ) {
        val previous = lanAvailable
        lanAvailable = available
        if (!callbacks.isListening()) {
            return
        }
        if (!available) {
            callbacks.onStopAdvertising()
            return
        }
        if (!suspended && (!previous || endpointsChanged)) {
            callbacks.onSyncAdvertising()
            if (callbacks.isForeground() || callbacks.hasActiveTransfers()) {
                callbacks.onLanReconnected()
            }
        }
    }

    fun evaluate(immediate: Boolean) {
        if (!callbacks.isListening()) {
            return
        }
        if (shouldStayOnlineNow()) {
            cancelPendingSuspend()
            val wasSuspended = suspended
            suspended = false
            if (wasSuspended) {
                callbacks.onSyncAdvertising()
            }
            return
        }
        if (immediate || graceMs <= 0L) {
            cancelPendingSuspend()
            enterSuspended()
            return
        }
        synchronized(lock) {
            if (suspendJob?.isActive == true || suspended) {
                return
            }
            suspendJob =
                scope.launch {
                    delay(graceMs)
                    if (!shouldStayOnlineNow()) {
                        enterSuspended()
                    }
                }
        }
    }

    fun cancelPendingSuspend() {
        val job = synchronized(lock) { suspendJob.also { suspendJob = null } }
        job?.cancel()
    }

    private fun enterSuspended() {
        if (shouldStayOnlineNow()) {
            return
        }
        suspended = true
        callbacks.onSuspendPresence()
    }
}
