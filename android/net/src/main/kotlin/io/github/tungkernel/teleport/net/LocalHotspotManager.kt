package io.github.tungkernel.teleport.net

import android.annotation.SuppressLint
import android.content.Context
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import io.github.tungkernel.teleport.core.DirectEndpoint
import io.github.tungkernel.teleport.core.DirectLinkConstants
import kotlinx.coroutines.suspendCancellableCoroutine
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

    @SuppressLint("MissingPermission")
    suspend fun startHost(
        port: Int = DirectLinkConstants.DEFAULT_PORT,
        deviceIdPrefix: String = "",
        certFingerprintPrefix: String = "",
    ): DirectEndpoint {
        stopHost()
        return suspendCancellableCoroutine { cont ->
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
                        synchronized(lock) {
                            activeReservation?.close()
                            activeReservation = reservation
                        }
                        val ipv4 = detectHotspotIpv4()
                        val endpoint =
                            DirectEndpoint(
                                ssid = creds.first,
                                passphrase = creds.second,
                                ipv4 = ipv4,
                                port = port,
                                deviceIdPrefix = deviceIdPrefix,
                                certFingerprintPrefix = certFingerprintPrefix,
                            )
                        if (cont.isActive) {
                            cont.resume(endpoint)
                        }
                    }

                    override fun onStopped() {
                        synchronized(lock) {
                            activeReservation = null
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
                stopHost()
            }

            try {
                wifiManager.startLocalOnlyHotspot(callback, Handler(Looper.getMainLooper()))
            } catch (exc: SecurityException) {
                if (cont.isActive) {
                    cont.resumeWithException(
                        LocalHotspotException("Thiếu quyền bật điểm phát Wi-Fi cục bộ", exc),
                    )
                }
            } catch (exc: IllegalStateException) {
                if (cont.isActive) {
                    cont.resumeWithException(
                        LocalHotspotException("Điểm phát cục bộ đang bận hoặc chưa bật Wi-Fi", exc),
                    )
                }
            }
        }
    }

    fun stopHost() {
        val toClose =
            synchronized(lock) {
                val current = activeReservation
                activeReservation = null
                current
            }
        toClose?.close()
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

    private fun detectHotspotIpv4(): String {
        val candidates = listLocalLanIpv4Addresses()
        return candidates.firstOrNull { ip ->
            ip.startsWith("192.168.43.") || ip.startsWith("192.168.49.")
        } ?: candidates.firstOrNull() ?: DEFAULT_HOTSPOT_IPV4
    }

    companion object {
        private const val DEFAULT_HOTSPOT_IPV4 = "192.168.43.1"
    }
}
