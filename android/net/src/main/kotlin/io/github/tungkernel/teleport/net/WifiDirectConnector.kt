package io.github.tungkernel.teleport.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.wifi.WifiNetworkSpecifier
import io.github.tungkernel.teleport.core.DirectEndpoint
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Tự động nối máy khách Android (API 29+) vào Wi-Fi tạm của máy Host bằng `WifiNetworkSpecifier`.
 *
 * Giữ tham chiếu `Network` đã cấp để tầng vận chuyển ràng buộc socket TCP trực tiếp,
 * tránh hệ thống định tuyến nhầm sang 4G/5G; khi `disconnect()` Android tự khôi phục Wi-Fi cũ.
 */
class WifiDirectConnector(context: Context) {
    private val connectivityManager =
        context.applicationContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val lock = Any()
    private var activeCallback: ConnectivityManager.NetworkCallback? = null

    @Volatile
    var boundNetwork: Network? = null
        private set

    suspend fun connect(
        endpoint: DirectEndpoint,
        timeoutMs: Int = DEFAULT_TIMEOUT_MS,
    ): Boolean {
        val specifier =
            WifiNetworkSpecifier.Builder()
                .setSsid(endpoint.ssid)
                .setWpa2Passphrase(endpoint.passphrase)
                .build()
        val request =
            NetworkRequest.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .setNetworkSpecifier(specifier)
                .build()

        return suspendCancellableCoroutine { cont ->
            val callback =
                object : ConnectivityManager.NetworkCallback() {
                    override fun onAvailable(network: Network) {
                        val accepted =
                            synchronized(lock) {
                                if (activeCallback === this && cont.isActive) {
                                    boundNetwork = network
                                    true
                                } else {
                                    false
                                }
                            }
                        if (!accepted) {
                            unregisterCallback(this)
                            return
                        }
                        if (cont.isActive) {
                            cont.resume(true)
                        } else {
                            unregisterCallback(this)
                        }
                    }

                    override fun onUnavailable() {
                        unregisterCallback(this)
                        if (cont.isActive) cont.resume(false)
                    }

                    override fun onLost(network: Network) {
                        unregisterCallback(this)
                    }
                }

            val previous =
                synchronized(lock) {
                    val prev = activeCallback
                    activeCallback = callback
                    boundNetwork = null
                    prev
                }
            if (previous != null) {
                runCatching { connectivityManager.unregisterNetworkCallback(previous) }
            }

            cont.invokeOnCancellation {
                unregisterCallback(callback)
            }

            try {
                connectivityManager.requestNetwork(request, callback, timeoutMs)
            } catch (exc: Throwable) {
                unregisterCallback(callback)
                if (cont.isActive) cont.resumeWithException(exc)
            }
        }
    }

    fun disconnect() {
        val callback =
            synchronized(lock) {
                val current = activeCallback
                activeCallback = null
                boundNetwork = null
                current
            }
        if (callback != null) {
            runCatching { connectivityManager.unregisterNetworkCallback(callback) }
        }
    }

    private fun unregisterCallback(callback: ConnectivityManager.NetworkCallback) {
        val shouldUnregister =
            synchronized(lock) {
                if (activeCallback === callback) {
                    activeCallback = null
                    boundNetwork = null
                    true
                } else {
                    false
                }
            }
        if (shouldUnregister) {
            runCatching { connectivityManager.unregisterNetworkCallback(callback) }
        }
    }

    companion object {
        private const val DEFAULT_TIMEOUT_MS = 30_000
    }
}
