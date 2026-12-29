package io.github.tungkernel.teleport.net

import android.annotation.SuppressLint
import android.annotation.TargetApi
import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.Discovery
import io.github.tungkernel.teleport.core.DiscoveryRecordError
import io.github.tungkernel.teleport.core.ResolvedService
import java.net.InetAddress
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

private const val MAX_RESOLVE_QUEUE = 64

/** Tầng khám phá thiết bị LAN qua mDNS/DNS-SD. */
interface DiscoveryService {
    fun startAdvertising(
        deviceId: String,
        deviceName: String,
        port: Int,
        stealth: Boolean = false,
    )

    fun stopAdvertising()

    fun startScanning(
        selfDeviceId: String,
        onPeersChanged: (List<DiscoveredDevice>) -> Unit,
    )

    fun stopScanning()

    fun stop() {
        stopScanning()
        stopAdvertising()
    }
}

/** Hàm thuần giúp chuẩn hóa dữ liệu phân giải của Android `NsdManager` để `:core` kiểm tra. */
object NsdRecordAdapter {
    /** Tạo tên dịch vụ đăng ký mDNS (32 ký tự hex của [deviceId]); `NsdManager` tự gắn hậu tố kiểu dịch vụ. */
    fun instanceName(deviceId: String): String {
        val fullName = Discovery.serviceName(deviceId)
        return fullName.removeSuffix(".${Discovery.SERVICE_TYPE}")
    }

    /** Chuyển cặp tên/TXT/cổng/địa chỉ từ `NsdServiceInfo` thành [DiscoveredDevice], trả `null` nếu bản ghi sai. */
    fun parseResolved(
        serviceName: String,
        attributes: Map<String, ByteArray?>,
        port: Int,
        hostAddresses: List<InetAddress>,
    ): DiscoveredDevice? {
        val normalizedName =
            if (serviceName.endsWith(".${Discovery.SERVICE_TYPE}", ignoreCase = true)) {
                serviceName
            } else {
                "$serviceName.${Discovery.SERVICE_TYPE}"
            }
        val ipStrings = hostAddresses.mapNotNull { it.hostAddress }
        val resolved =
            ResolvedService(
                name = normalizedName,
                txt = attributes,
                port = port,
                addresses = ipStrings,
            )
        return try {
            Discovery.parseService(resolved)
        } catch (_: DiscoveryRecordError) {
            null
        }
    }
}

/**
 * Triển khai khám phá mDNS trên Android bằng `NsdManager` + `WifiManager.MulticastLock`.
 *
 * - API 33+: dùng `registerServiceInfoCallback` để cập nhật địa chỉ theo thời gian thực.
 * - API 29–32: dùng hàng đợi `resolveService` tuần tự từng mục để tránh rớt `FAILURE_ALREADY_ACTIVE`.
 */
class AndroidNsdDiscovery(
    context: Context,
) : DiscoveryService {
    private val appContext = context.applicationContext
    private val nsdManager = appContext.getSystemService(Context.NSD_SERVICE) as NsdManager
    private val wifiManager = appContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
    private val lock = Any()
    private val peers = LinkedHashMap<String, DiscoveredDevice>()
    private val resolveQueue = ArrayDeque<NsdServiceInfo>()
    private var callbackExecutor: ExecutorService? = null

    private var multicastLock: WifiManager.MulticastLock? = null
    private var registrationListener: NsdManager.RegistrationListener? = null
    private var unregisteringListener: NsdManager.RegistrationListener? = null
    private var pendingAdvertiseInfo: NsdServiceInfo? = null
    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private var serviceInfoCallbacks = LinkedHashMap<String, Any>()
    private var peersCallback: ((List<DiscoveredDevice>) -> Unit)? = null
    private var selfDeviceId: String = ""
    private var isResolving = false
    private var advertising = false
    private var scanning = false

    override fun startAdvertising(
        deviceId: String,
        deviceName: String,
        port: Int,
        stealth: Boolean,
    ) {
        val txt = Discovery.buildTxt(deviceId = deviceId, name = deviceName, os = ANDROID_OS, stealth = stealth)
        val info =
            NsdServiceInfo().apply {
                serviceName = NsdRecordAdapter.instanceName(deviceId)
                serviceType = Discovery.SERVICE_TYPE_NO_DOT
                this.port = port
                for ((key, value) in txt) {
                    setAttribute(key, value)
                }
            }
        val oldReg: NsdManager.RegistrationListener?
        synchronized(lock) {
            selfDeviceId = deviceId
            oldReg = registrationListener
            if (oldReg != null) {
                registrationListener = null
                advertising = false
                unregisteringListener = oldReg
                pendingAdvertiseInfo = info
            } else if (unregisteringListener != null) {
                pendingAdvertiseInfo = info
                return
            } else {
                pendingAdvertiseInfo = null
            }
        }
        if (oldReg != null) {
            runCatching { nsdManager.unregisterService(oldReg) }.onFailure {
                val pending =
                    synchronized(lock) {
                        if (unregisteringListener === oldReg) {
                            unregisteringListener = null
                        }
                        val next = pendingAdvertiseInfo
                        pendingAdvertiseInfo = null
                        next
                    }
                if (pending != null) {
                    registerServiceNow(pending)
                }
            }
            return
        }
        registerServiceNow(info)
    }

    private fun registerServiceNow(info: NsdServiceInfo) {
        val regListener =
            object : NsdManager.RegistrationListener {
                override fun onServiceRegistered(serviceInfo: NsdServiceInfo) = Unit

                override fun onRegistrationFailed(
                    serviceInfo: NsdServiceInfo,
                    errorCode: Int,
                ) {
                    synchronized(lock) {
                        if (registrationListener === this) {
                            registrationListener = null
                            advertising = false
                        }
                    }
                }

                override fun onServiceUnregistered(serviceInfo: NsdServiceInfo) {
                    flushPendingAdvertise(this)
                }

                override fun onUnregistrationFailed(
                    serviceInfo: NsdServiceInfo,
                    errorCode: Int,
                ) {
                    flushPendingAdvertise(this)
                }
            }
        synchronized(lock) {
            registrationListener = regListener
            advertising = true
        }
        runCatching {
            nsdManager.registerService(info, NsdManager.PROTOCOL_DNS_SD, regListener)
        }.onFailure {
            synchronized(lock) {
                if (registrationListener === regListener) {
                    registrationListener = null
                    advertising = false
                }
            }
        }
    }

    private fun flushPendingAdvertise(listener: NsdManager.RegistrationListener) {
        val next =
            synchronized(lock) {
                if (unregisteringListener === listener) {
                    unregisteringListener = null
                }
                val pending = pendingAdvertiseInfo
                pendingAdvertiseInfo = null
                pending
            }
        if (next != null) {
            registerServiceNow(next)
        }
    }

    override fun stopAdvertising() {
        val reg: NsdManager.RegistrationListener?
        synchronized(lock) {
            pendingAdvertiseInfo = null
            if (!advertising && registrationListener == null) {
                return
            }
            advertising = false
            reg = registrationListener
            registrationListener = null
            if (reg != null) {
                unregisteringListener = reg
            }
        }
        if (reg != null) {
            runCatching { nsdManager.unregisterService(reg) }.onFailure {
                synchronized(lock) {
                    if (unregisteringListener === reg) {
                        unregisteringListener = null
                    }
                }
            }
        }
    }

    override fun startScanning(
        selfDeviceId: String,
        onPeersChanged: (List<DiscoveredDevice>) -> Unit,
    ) {
        synchronized(lock) {
            if (scanning) {
                return
            }
            scanning = true
            this.selfDeviceId = selfDeviceId
            peersCallback = onPeersChanged
            acquireMulticastLock()
            try {
                startDiscovery()
            } catch (e: Exception) {
                val mLock = multicastLock
                multicastLock = null
                scanning = false
                peersCallback = null
                discoveryListener = null
                if (mLock != null && mLock.isHeld) {
                    runCatching { mLock.release() }
                }
                throw e
            }
        }
    }

    override fun stopScanning() {
        val mLock: WifiManager.MulticastLock?
        val disc: NsdManager.DiscoveryListener?
        val infoCallbacks: List<Any>
        synchronized(lock) {
            if (!scanning) {
                return
            }
            scanning = false
            peersCallback = null
            mLock = multicastLock
            multicastLock = null
            disc = discoveryListener
            discoveryListener = null
            infoCallbacks = serviceInfoCallbacks.values.toList()
            serviceInfoCallbacks.clear()
            resolveQueue.clear()
            peers.clear()
            isResolving = false
        }
        unregisterDiscoverySafely(disc, infoCallbacks, mLock)
    }

    override fun stop() {
        stopScanning()
        stopAdvertising()
        val exec = synchronized(lock) { callbackExecutor.also { callbackExecutor = null } }
        exec?.shutdownNow()
    }

    private fun acquireMulticastLock() {
        val ml = wifiManager.createMulticastLock(MULTICAST_LOCK_TAG)
        ml.setReferenceCounted(false)
        ml.acquire()
        multicastLock = ml
    }

    private fun startDiscovery() {
        val listener =
            object : NsdManager.DiscoveryListener {
                override fun onDiscoveryStarted(regType: String) = Unit

                override fun onServiceFound(serviceInfo: NsdServiceInfo) {
                    handleServiceFound(serviceInfo)
                }

                override fun onServiceLost(serviceInfo: NsdServiceInfo) {
                    handleServiceLost(serviceInfo.serviceName)
                }

                override fun onDiscoveryStopped(serviceType: String) = Unit

                override fun onStartDiscoveryFailed(
                    serviceType: String,
                    errorCode: Int,
                ) {
                    val mLock: WifiManager.MulticastLock?
                    synchronized(lock) {
                        scanning = false
                        peersCallback = null
                        discoveryListener = null
                        mLock = multicastLock
                        multicastLock = null
                    }
                    if (mLock != null && mLock.isHeld) {
                        runCatching { mLock.release() }
                    }
                }

                override fun onStopDiscoveryFailed(
                    serviceType: String,
                    errorCode: Int,
                ) = Unit
            }
        discoveryListener = listener
        nsdManager.discoverServices(Discovery.SERVICE_TYPE_NO_DOT, NsdManager.PROTOCOL_DNS_SD, listener)
    }

    private fun handleServiceFound(serviceInfo: NsdServiceInfo) {
        val name = serviceInfo.serviceName ?: return
        if (name.equals(selfDeviceId, ignoreCase = true)) {
            return
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            subscribeServiceInfoApi33(name, serviceInfo)
        } else {
            enqueueLegacyResolve(serviceInfo)
        }
    }

    @TargetApi(Build.VERSION_CODES.TIRAMISU)
    @SuppressLint("NewApi")
    private fun subscribeServiceInfoApi33(
        name: String,
        serviceInfo: NsdServiceInfo,
    ) {
        val key = name.lowercase(Locale.ROOT)
        synchronized(lock) {
            if (!scanning || key in serviceInfoCallbacks) {
                return
            }
            val cb =
                object : NsdManager.ServiceInfoCallback {
                    override fun onServiceInfoCallbackRegistrationFailed(errorCode: Int) {
                        synchronized(lock) { serviceInfoCallbacks.remove(key) }
                    }

                    override fun onServiceUpdated(updatedInfo: NsdServiceInfo) {
                        val addresses = updatedInfo.hostAddresses
                        val parsed =
                            NsdRecordAdapter.parseResolved(
                                serviceName = updatedInfo.serviceName,
                                attributes = updatedInfo.attributes,
                                port = updatedInfo.port,
                                hostAddresses = addresses,
                            )
                        if (parsed != null) {
                            publishPeer(parsed)
                        }
                    }

                    override fun onServiceLost() {
                        handleServiceLost(name)
                    }

                    override fun onServiceInfoCallbackUnregistered() {
                        synchronized(lock) { serviceInfoCallbacks.remove(key) }
                    }
                }
            serviceInfoCallbacks[key] = cb
            val executor = ensureCallbackExecutorLocked()
            runCatching {
                nsdManager.registerServiceInfoCallback(serviceInfo, executor, cb)
            }.onFailure {
                serviceInfoCallbacks.remove(key)
            }
        }
    }

    private fun ensureCallbackExecutorLocked(): ExecutorService {
        val existing = callbackExecutor
        if (existing != null && !existing.isShutdown) {
            return existing
        }
        return Executors.newSingleThreadExecutor().also { callbackExecutor = it }
    }

    private fun enqueueLegacyResolve(serviceInfo: NsdServiceInfo) {
        synchronized(lock) {
            if (!scanning) {
                return
            }
            if (resolveQueue.size >= MAX_RESOLVE_QUEUE) {
                resolveQueue.removeFirstOrNull()
            }
            resolveQueue.addLast(serviceInfo)
            if (!isResolving) {
                isResolving = true
                drainNextLegacyResolveLocked()
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun drainNextLegacyResolveLocked() {
        while (true) {
            val next = resolveQueue.removeFirstOrNull()
            if (next == null || !scanning) {
                isResolving = false
                return
            }
            val started =
                runCatching {
                    nsdManager.resolveService(
                        next,
                        object : NsdManager.ResolveListener {
                            override fun onResolveFailed(
                                serviceInfo: NsdServiceInfo,
                                errorCode: Int,
                            ) {
                                synchronized(lock) { drainNextLegacyResolveLocked() }
                            }

                            override fun onServiceResolved(resolved: NsdServiceInfo) {
                                try {
                                    val hostList = listOfNotNull(resolved.host)
                                    val parsed =
                                        NsdRecordAdapter.parseResolved(
                                            serviceName = resolved.serviceName,
                                            attributes = resolved.attributes,
                                            port = resolved.port,
                                            hostAddresses = hostList,
                                        )
                                    if (parsed != null) {
                                        publishPeer(parsed)
                                    }
                                } finally {
                                    synchronized(lock) { drainNextLegacyResolveLocked() }
                                }
                            }
                        },
                    )
                }.isSuccess
            if (started) {
                return
            }
        }
    }

    private fun publishPeer(device: DiscoveredDevice) {
        if (device.deviceId == selfDeviceId) {
            return
        }
        val snapshot: List<DiscoveredDevice>
        val cb: ((List<DiscoveredDevice>) -> Unit)?
        synchronized(lock) {
            if (!scanning) {
                return
            }
            peers[device.deviceId] = device
            snapshot = peers.values.toList()
            cb = peersCallback
        }
        cb?.invoke(snapshot)
    }

    private fun handleServiceLost(serviceName: String?) {
        val key = serviceName?.lowercase(Locale.ROOT) ?: return
        val snapshot: List<DiscoveredDevice>
        val cb: ((List<DiscoveredDevice>) -> Unit)?
        val removed: DiscoveredDevice?
        synchronized(lock) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                unregisterSingleCallbackApi33Locked(key)
            }
            removed = peers.remove(key)
            snapshot = peers.values.toList()
            cb = peersCallback
        }
        if (removed != null) {
            cb?.invoke(snapshot)
        }
    }

    @TargetApi(Build.VERSION_CODES.TIRAMISU)
    @SuppressLint("NewApi")
    private fun unregisterSingleCallbackApi33Locked(name: String) {
        val cb = serviceInfoCallbacks.remove(name) as? NsdManager.ServiceInfoCallback ?: return
        try {
            nsdManager.unregisterServiceInfoCallback(cb)
        } catch (_: Exception) {
            // Bỏ qua khi callback đã tự hủy trước đó.
        }
    }

    private fun unregisterDiscoverySafely(
        disc: NsdManager.DiscoveryListener?,
        infoCallbacks: List<Any>,
        mLock: WifiManager.MulticastLock?,
    ) {
        try {
            if (disc != null) runCatching { nsdManager.stopServiceDiscovery(disc) }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                infoCallbacks.forEach { cb ->
                    runCatching {
                        nsdManager.unregisterServiceInfoCallback(cb as NsdManager.ServiceInfoCallback)
                    }
                }
            }
        } finally {
            if (mLock != null && mLock.isHeld) {
                runCatching { mLock.release() }
            }
        }
    }

    companion object {
        private const val MULTICAST_LOCK_TAG = "zcl-teleport-mdns"
        private const val ANDROID_OS = "android"
    }
}
