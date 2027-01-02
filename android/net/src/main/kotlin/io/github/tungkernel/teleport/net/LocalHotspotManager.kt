package io.github.tungkernel.teleport.net

import android.annotation.SuppressLint
import android.content.Context
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import io.github.tungkernel.teleport.core.DirectEndpoint
import io.github.tungkernel.teleport.core.DirectLinkConstants
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import java.net.Inet4Address
import java.net.NetworkInterface
import java.util.Collections
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

class LocalHotspotException(message: String, cause: Throwable? = null) : IllegalStateException(message, cause)

/**
 * Quản lý điểm phát Wi-Fi cục bộ tạm thời (`LocalOnlyHotspot`, API 26+).
 *
 * Không cần root, không động chạm kết nối 4G/5G và mọi hệ điều hành Desktop/Android
 * đều kết nối vào được như một mạng Wi-Fi WPA2 thông thường.
 */
class LocalHotspotManager(context: Context) {
    private val appContext = context.applicationContext
    private val wifiManager = appContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
    private val lock = Any()
    private var activeReservation: WifiManager.LocalOnlyHotspotReservation? = null
    private var sessionGeneration: Long = 0L

    @SuppressLint("MissingPermission")
    suspend fun startHost(
        port: Int = DirectLinkConstants.DEFAULT_PORT,
        deviceIdPrefix: String = "",
        certFingerprintPrefix: String = "",
    ): DirectEndpoint {
        val preExistingIps = listLocalLanIpv4Addresses().toSet()
        val myGeneration = beginNewSessionGeneration()
        val creds = awaitHotspotCredentials(myGeneration)
        return try {
            val ipv4 = waitForHotspotIpv4(myGeneration, preExistingIps)
            if (!isGenerationActive(myGeneration)) {
                throw CancellationException("Điểm phát cục bộ đã bị dừng trước khi hoàn tất")
            }
            DirectEndpoint(
                ssid = creds.first,
                passphrase = creds.second,
                ipv4 = ipv4,
                port = port,
                deviceIdPrefix = deviceIdPrefix,
                certFingerprintPrefix = certFingerprintPrefix,
            )
        } catch (exc: Throwable) {
            stopHostIfGeneration(myGeneration)
            throw exc
        }
    }

    @SuppressLint("MissingPermission")
    private suspend fun awaitHotspotCredentials(myGeneration: Long): Pair<String, String> =
        suspendCancellableCoroutine { cont ->
            var ownedReservation: WifiManager.LocalOnlyHotspotReservation? = null
            val callback =
                object : WifiManager.LocalOnlyHotspotCallback() {
                    override fun onStarted(reservation: WifiManager.LocalOnlyHotspotReservation) {
                        val creds = extractCredentials(reservation)
                        if (creds == null) {
                            reservation.close()
                            if (cont.isActive) {
                                cont.resumeWithException(
                                    LocalHotspotException("Không đọc được SSID/mật khẩu từ LocalOnlyHotspot"),
                                )
                            }
                            return
                        }
                        val accepted =
                            synchronized(lock) {
                                if (sessionGeneration == myGeneration && cont.isActive) {
                                    activeReservation = reservation
                                    ownedReservation = reservation
                                    true
                                } else {
                                    false
                                }
                            }
                        if (!accepted) {
                            reservation.close()
                            return
                        }
                        cont.resume(creds)
                    }

                    override fun onStopped() {
                        synchronized(lock) {
                            if (ownedReservation != null && activeReservation === ownedReservation) {
                                activeReservation = null
                            }
                        }
                    }

                    override fun onFailed(reason: Int) {
                        if (cont.isActive) {
                            cont.resumeWithException(
                                LocalHotspotException("Không thể bật điểm phát cục bộ (mã lỗi $reason)"),
                            )
                        }
                    }
                }

            cont.invokeOnCancellation {
                stopHostIfGeneration(myGeneration)
            }

            try {
                wifiManager.startLocalOnlyHotspot(callback, Handler(Looper.getMainLooper()))
            } catch (exc: SecurityException) {
                stopHostIfGeneration(myGeneration)
                if (cont.isActive) {
                    cont.resumeWithException(
                        LocalHotspotException("Thiếu quyền bật điểm phát Wi-Fi cục bộ", exc),
                    )
                }
            } catch (exc: IllegalStateException) {
                stopHostIfGeneration(myGeneration)
                if (cont.isActive) {
                    cont.resumeWithException(
                        LocalHotspotException("Điểm phát cục bộ đang bận hoặc chưa bật Wi-Fi", exc),
                    )
                }
            }
        }

    fun stopHost() {
        val toClose =
            synchronized(lock) {
                sessionGeneration += 1L
                val current = activeReservation
                activeReservation = null
                current
            }
        toClose?.close()
    }

    private fun beginNewSessionGeneration(): Long {
        val toClose: WifiManager.LocalOnlyHotspotReservation?
        val gen: Long
        synchronized(lock) {
            sessionGeneration += 1L
            gen = sessionGeneration
            toClose = activeReservation
            activeReservation = null
        }
        toClose?.close()
        return gen
    }

    private fun stopHostIfGeneration(expectedGeneration: Long) {
        val toClose =
            synchronized(lock) {
                if (sessionGeneration == expectedGeneration) {
                    sessionGeneration += 1L
                    val current = activeReservation
                    activeReservation = null
                    current
                } else {
                    null
                }
            }
        toClose?.close()
    }

    private fun isGenerationActive(expectedGeneration: Long): Boolean =
        synchronized(lock) {
            sessionGeneration == expectedGeneration && activeReservation != null
        }

    @Suppress("DEPRECATION")
    private fun extractCredentials(reservation: WifiManager.LocalOnlyHotspotReservation): Pair<String, String>? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val config = reservation.softApConfiguration
            val ssid = config.ssid?.removeSurrounding("\"")
            val pass = config.passphrase
            if (!ssid.isNullOrEmpty() && !pass.isNullOrEmpty()) {
                return ssid to pass
            }
        }
        val legacy = reservation.wifiConfiguration ?: return null
        val ssid = legacy.SSID?.removeSurrounding("\"")
        val pass = legacy.preSharedKey?.removeSurrounding("\"")
        return if (!ssid.isNullOrEmpty() && !pass.isNullOrEmpty()) ssid to pass else null
    }

    private suspend fun waitForHotspotIpv4(
        expectedGeneration: Long,
        preExistingIps: Set<String>,
    ): String {
        repeat(HOTSPOT_IP_WAIT_ATTEMPTS) { attempt ->
            if (!isGenerationActive(expectedGeneration)) {
                throw CancellationException("Điểm phát cục bộ đã bị dừng")
            }
            val found = selectHotspotIpv4(snapshotActiveLanInterfaces(), preExistingIps)
            if (found != null) {
                return found
            }
            if (attempt + 1 < HOTSPOT_IP_WAIT_ATTEMPTS) {
                delay(HOTSPOT_IP_POLL_MS)
            }
        }
        return DEFAULT_HOTSPOT_IPV4
    }

    companion object {
        private const val DEFAULT_HOTSPOT_IPV4 = "192.168.43.1"
        private const val HOTSPOT_IP_WAIT_ATTEMPTS = 15
        private const val HOTSPOT_IP_POLL_MS = 100L
        private val SOFTAP_IFACE_PREFIXES =
            listOf("ap", "swlan", "softap", "p2p-", "wlan1", "wlan2", "wlan_ap", "sap")

        internal fun isSoftApOrP2pInterface(name: String): Boolean {
            val lower = name.lowercase()
            if (isExcludedNonLanInterface(lower) || isUsbTetheringInterface(lower)) {
                return false
            }
            return SOFTAP_IFACE_PREFIXES.any { lower.startsWith(it) }
        }

        internal fun isKnownHotspotSubnet(ip: String): Boolean =
            ip.startsWith("192.168.43.") || ip.startsWith("192.168.49.")

        /**
         * Chọn đúng IPv4 của giao diện SoftAP/P2P vừa bật, không trả nhầm IP router Wi-Fi cũ.
         * Trả `null` khi giao diện hotspot chưa được gán IP để vòng chờ tiếp tục dò.
         */
        internal fun selectHotspotIpv4(
            interfaces: List<Pair<String, List<String>>>,
            preExistingIps: Set<String> = emptySet(),
        ): String? {
            val softApIps = mutableListOf<String>()
            val newWifiIps = mutableListOf<String>()
            val knownSubnetIps = mutableListOf<String>()
            for ((ifName, addrs) in interfaces) {
                val lower = ifName.lowercase()
                if (isExcludedNonLanInterface(lower) || isUsbTetheringInterface(lower)) {
                    continue
                }
                if (isSoftApOrP2pInterface(lower)) {
                    softApIps.addAll(addrs)
                }
                for (ip in addrs) {
                    if (ip !in preExistingIps) {
                        newWifiIps.add(ip)
                    }
                    if (isKnownHotspotSubnet(ip)) {
                        knownSubnetIps.add(ip)
                    }
                }
            }
            return softApIps.firstOrNull { isKnownHotspotSubnet(it) }
                ?: softApIps.firstOrNull()
                ?: newWifiIps.firstOrNull { isKnownHotspotSubnet(it) }
                ?: newWifiIps.firstOrNull()
                ?: knownSubnetIps.firstOrNull()
        }

        private fun snapshotActiveLanInterfaces(): List<Pair<String, List<String>>> {
            val ifaces = runCatching { NetworkInterface.getNetworkInterfaces() }.getOrNull() ?: return emptyList()
            val out = mutableListOf<Pair<String, List<String>>>()
            for (nif in Collections.list(ifaces)) {
                val active = runCatching { nif.isUp && !nif.isLoopback }.getOrDefault(false)
                if (!active) continue
                val addrs =
                    Collections.list(nif.inetAddresses)
                        .filterIsInstance<Inet4Address>()
                        .filter { !it.isLoopbackAddress && !it.isLinkLocalAddress }
                        .mapNotNull { it.hostAddress }
                if (addrs.isNotEmpty()) {
                    out.add(nif.name to addrs)
                }
            }
            return out
        }
    }
}
