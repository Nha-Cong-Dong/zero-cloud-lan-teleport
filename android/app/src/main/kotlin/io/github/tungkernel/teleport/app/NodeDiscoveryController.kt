package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.net.DiscoveryService
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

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
    ) {
        if (!listening) {
            return
        }
        val shouldAdvertise = (!settings.stealth && settings.visible) || waitingForPairing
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
