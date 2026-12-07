package io.github.tungkernel.teleport.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import java.net.Inet4Address
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.Socket
import java.util.concurrent.ConcurrentHashMap

/** Gắn socket TCP ra đúng card mạng LAN (Wi-Fi/Ethernet) trước khi kết nối. */
fun interface SocketBinder {
    fun bind(socket: Socket)

    /** Gắn socket kèm gợi ý địa chỉ đích để tránh ép bind sai card khi chạy Wi-Fi Hotspot. */
    fun bind(
        socket: Socket,
        targetAddress: InetAddress?,
    ) {
        bind(socket)
    }

    /** Giải phóng tài nguyên theo dõi mạng khi dừng node. */
    fun close() = Unit
}

/** Không ràng buộc giao diện mạng (dùng trong unit test JVM hoặc môi trường thuần loopback). */
object NoOpSocketBinder : SocketBinder {
    override fun bind(socket: Socket) {
        // Không can thiệp định tuyến loopback.
    }
}

/** Kiểm tra [target] và [local] có thuộc cùng dải mạng IPv4 theo [prefixLength]. */
internal fun isSameIpv4Subnet(
    target: InetAddress,
    local: InetAddress,
    prefixLength: Int,
): Boolean {
    if (target !is Inet4Address || local !is Inet4Address) {
        return false
    }
    if (prefixLength !in 1..IPV4_BITS) {
        return false
    }
    val mask =
        if (prefixLength == IPV4_BITS) {
            FULL_IPV4_MASK
        } else {
            (FULL_IPV4_MASK shl (IPV4_BITS - prefixLength))
        }
    return (ipv4ToInt(target) and mask) == (ipv4ToInt(local) and mask)
}

private fun ipv4ToInt(addr: Inet4Address): Int {
    var value = 0
    for (byte in addr.address) {
        value = (value shl BITS_PER_BYTE) or (byte.toInt() and BYTE_MASK)
    }
    return value
}

/**
 * Ràng buộc socket vào `Network` có `TRANSPORT_WIFI` hoặc `TRANSPORT_ETHERNET` đang hoạt động.
 *
 * Dùng `NetworkCallback` thay `allNetworks` (deprecated), chọn đúng card cùng subnet với máy đích,
 * và giữ định tuyến mặc định nếu đích nằm trên giao diện Wi-Fi Hotspot (tethering) cục bộ.
 */
class AndroidWifiSocketBinder(
    context: Context,
) : SocketBinder {
    private val connectivity =
        context.applicationContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val trackedNetworks = ConcurrentHashMap<Network, LinkProperties?>()
    private val callbacks = mutableListOf<ConnectivityManager.NetworkCallback>()

    init {
        seedActiveNetwork()
        registerLanCallbacks()
    }

    override fun bind(socket: Socket) {
        bind(socket, null)
    }

    override fun bind(
        socket: Socket,
        targetAddress: InetAddress?,
    ) {
        if (targetAddress != null && targetAddress.isLoopbackAddress) {
            return
        }
        val exactMatch = findMatchingTrackedNetwork(targetAddress)
        if (exactMatch != null) {
            exactMatch.bindSocket(socket)
            return
        }
        if (targetAddress != null && isLocalNonTrackedSubnet(targetAddress)) {
            return
        }
        val fallback = trackedNetworks.keys.firstOrNull() ?: activeLanNetwork()
        fallback?.bindSocket(socket)
    }

    override fun close() = unregister()

    /** Hủy đăng ký `NetworkCallback` khi giải phóng binder. */
    fun unregister() {
        for (cb in callbacks) {
            runCatching { connectivity.unregisterNetworkCallback(cb) }
        }
        callbacks.clear()
        trackedNetworks.clear()
    }

    private fun seedActiveNetwork() {
        val active = activeLanNetwork() ?: return
        val props = runCatching { connectivity.getLinkProperties(active) }.getOrNull()
        trackedNetworks[active] = props
    }

    private fun activeLanNetwork(): Network? {
        val active = connectivity.activeNetwork ?: return null
        val caps = connectivity.getNetworkCapabilities(active) ?: return null
        val isLan =
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ||
                caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
        return if (isLan) active else null
    }

    private fun registerLanCallbacks() {
        registerForTransport(NetworkCapabilities.TRANSPORT_WIFI)
        registerForTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
    }

    private fun registerForTransport(transport: Int) {
        val request = NetworkRequest.Builder().addTransportType(transport).build()
        val cb =
            object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    val props = runCatching { connectivity.getLinkProperties(network) }.getOrNull()
                    trackedNetworks[network] = props
                }

                override fun onLinkPropertiesChanged(
                    network: Network,
                    linkProperties: LinkProperties,
                ) {
                    trackedNetworks[network] = linkProperties
                }

                override fun onLost(network: Network) {
                    trackedNetworks.remove(network)
                }
            }
        runCatching {
            connectivity.registerNetworkCallback(request, cb)
            callbacks.add(cb)
        }
    }

    private fun findMatchingTrackedNetwork(targetAddress: InetAddress?): Network? {
        if (targetAddress == null) {
            return null
        }
        for ((network, props) in trackedNetworks) {
            val linkAddrs = props?.linkAddresses ?: continue
            val matched =
                linkAddrs.any { linkAddr ->
                    isSameIpv4Subnet(targetAddress, linkAddr.address, linkAddr.prefixLength)
                }
            if (matched) {
                return network
            }
        }
        return null
    }

    private fun isLocalNonTrackedSubnet(targetAddress: InetAddress): Boolean {
        val interfaces = runCatching { NetworkInterface.getNetworkInterfaces() }.getOrNull() ?: return false
        while (interfaces.hasMoreElements()) {
            val nif = interfaces.nextElement()
            val isActive = runCatching { nif.isUp && !nif.isLoopback }.getOrDefault(false)
            if (!isActive) {
                continue
            }
            val matched =
                nif.interfaceAddresses.any { ifAddr ->
                    isSameIpv4Subnet(targetAddress, ifAddr.address, ifAddr.networkPrefixLength.toInt())
                }
            if (matched) {
                return true
            }
        }
        return false
    }
}

/** Liệt kê các địa chỉ IPv4 LAN đang hoạt động trên máy (bỏ loopback và link-local). */
fun listLocalLanIpv4Addresses(): List<String> {
    val interfaces = runCatching { NetworkInterface.getNetworkInterfaces() }.getOrNull() ?: return emptyList()
    val preferred = mutableListOf<String>()
    val others = mutableListOf<String>()
    while (interfaces.hasMoreElements()) {
        val nif = interfaces.nextElement()
        val isActive = runCatching { nif.isUp && !nif.isLoopback }.getOrDefault(false)
        if (!isActive) {
            continue
        }
        val lowerName = nif.name.lowercase()
        val isWifiOrAp = lowerName.startsWith("wlan") || lowerName.startsWith("ap") || lowerName.startsWith("eth")
        val addrs = nif.inetAddresses
        while (addrs.hasMoreElements()) {
            val addr = addrs.nextElement()
            if (addr is Inet4Address && !addr.isLoopbackAddress && !addr.isLinkLocalAddress) {
                val host = addr.hostAddress ?: continue
                if (isWifiOrAp) preferred.add(host) else others.add(host)
            }
        }
    }
    return (preferred + others).distinct()
}

private const val IPV4_BITS = 32
private const val FULL_IPV4_MASK = -1
private const val BYTE_MASK = 0xFF
private const val BITS_PER_BYTE = 8
