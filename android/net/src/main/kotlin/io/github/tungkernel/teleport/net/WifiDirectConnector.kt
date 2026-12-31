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
        disconnect()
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
                        boundNetwork = network
                        if (cont.isActive) cont.resume(true)
                    }

                    override fun onUnavailable() {
                        boundNetwork = null
                        if (cont.isActive) cont.resume(false)
                    }

                    override fun onLost(network: Network) {
                        if (boundNetwork == network) {
                            boundNetwork = null
                        }
                    }
                }

            synchronized(lock) {
                activeCallback = callback
            }

            cont.invokeOnCancellation {
                disconnect()
            }

            connectivityManager.requestNetwork(request, callback, timeoutMs)
        }
    }

    fun disconnect() {
        val callback =
            synchronized(lock) {
                val current = activeCallback
                activeCallback = null
                current
            }
        boundNetwork = null
        if (callback != null) {
            runCatching { connectivityManager.unregisterNetworkCallback(callback) }
        }
    }

    companion object {
        private const val DEFAULT_TIMEOUT_MS = 30_000
    }
}
