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
import java.util.Collections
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
        return Collections.list(interfaces).any { nif ->
            isEligibleLanInterface(nif) &&
                nif.interfaceAddresses.any { ifAddr ->
                    val rawPrefix = ifAddr.networkPrefixLength.toInt()
                    val effectivePrefix =
                        if (rawPrefix in 1..IPV4_BITS) {
                            rawPrefix
                        } else if (ifAddr.address is Inet4Address && isHotspotInterface(nif.name)) {
                            DEFAULT_HOTSPOT_PREFIX_LEN
                        } else {
                            rawPrefix
                        }
                    isSameIpv4Subnet(targetAddress, ifAddr.address, effectivePrefix)
                }
        }
    }

    private fun isEligibleLanInterface(nif: NetworkInterface): Boolean {
        if (isExcludedNonLanInterface(nif.name)) {
            return false
        }
        return runCatching { nif.isUp && !nif.isLoopback }.getOrDefault(false)
    }
}

/** Kiểm tra interface không phải mạng LAN cục bộ (VPN/mạng di động/ảo) cần bỏ qua khi dò subnet. */
internal fun isExcludedNonLanInterface(name: String): Boolean {
    val lower = name.lowercase()
    return EXCLUDED_IFACE_PREFIXES.any { lower.startsWith(it) }
}

/** Kiểm tra interface phát Wi-Fi Hotspot / tethering để dự phòng prefix `/24` khi hệ thống không trả prefix. */
internal fun isHotspotInterface(name: String): Boolean {
    val lower = name.lowercase()
    return HOTSPOT_IFACE_PREFIXES.any { lower.startsWith(it) }
}

/** Kiểm tra interface thuộc đường truyền cáp USB (RNDIS/NCM/USB Ethernet). */
internal fun isUsbTetheringInterface(name: String): Boolean {
    val lower = name.lowercase()
    return USB_IFACE_PREFIXES.any { lower.startsWith(it) }
}

/** Liệt kê các địa chỉ IPv4 LAN đang hoạt động trên máy (ưu tiên Cáp USB > Dây LAN > Hotspot > Wi-Fi). */
fun listLocalLanIpv4Addresses(): List<String> {
    val interfaces = runCatching { NetworkInterface.getNetworkInterfaces() }.getOrNull() ?: return emptyList()
    val usb = mutableListOf<String>()
    val wired = mutableListOf<String>()
    val hotspot = mutableListOf<String>()
    val wifi = mutableListOf<String>()
    val others = mutableListOf<String>()
    for (nif in Collections.list(interfaces)) {
        val addrs = if (isExcludedNonLanInterface(nif.name)) emptyList() else collectLanIpv4Addresses(nif)
        if (addrs.isEmpty()) {
            continue
        }
        val lower = nif.name.lowercase()
        when {
            isUsbTetheringInterface(lower) -> usb.addAll(addrs)
            lower.startsWith("eth") -> wired.addAll(addrs)
            isHotspotInterface(lower) -> hotspot.addAll(addrs)
            lower.startsWith("wlan") -> wifi.addAll(addrs)
            else -> others.addAll(addrs)
        }
    }
    return (usb + wired + hotspot + wifi + others).distinct()
}

/** Liệt kê các địa chỉ IPv4 đang hoạt động trên giao diện cáp USB (RNDIS/NCM/USB). */
fun listLocalUsbIpv4Addresses(): List<String> {
    val interfaces = runCatching { NetworkInterface.getNetworkInterfaces() }.getOrNull() ?: return emptyList()
    val usb = mutableListOf<String>()
    for (nif in Collections.list(interfaces)) {
        if (isExcludedNonLanInterface(nif.name) || !isUsbTetheringInterface(nif.name)) {
            continue
        }
        usb.addAll(collectLanIpv4Addresses(nif))
    }
    return usb.distinct()
}

private fun collectLanIpv4Addresses(nif: NetworkInterface): List<String> {
    val isActive = runCatching { nif.isUp && !nif.isLoopback }.getOrDefault(false)
    if (!isActive) {
        return emptyList()
    }
    val result = mutableListOf<String>()
    for (addr in Collections.list(nif.inetAddresses)) {
        if (addr is Inet4Address && !addr.isLoopbackAddress && !addr.isLinkLocalAddress) {
            addr.hostAddress?.let(result::add)
        }
    }
    return result
}

private const val IPV4_BITS = 32
private const val DEFAULT_HOTSPOT_PREFIX_LEN = 24
private const val FULL_IPV4_MASK = -1
private const val BYTE_MASK = 0xFF
private const val BITS_PER_BYTE = 8
private val EXCLUDED_IFACE_PREFIXES =
    listOf("tun", "tap", "ppp", "rmnet", "ccmni", "pdp", "clat", "v4-", "lo", "dummy", "sit", "ip6tnl", "ip_vti", "wg")
private val HOTSPOT_IFACE_PREFIXES =
    listOf("ap", "swlan", "softap", "rndis", "ncm", "usb", "ecm", "p2p-", "wlan1", "wlan2")
private val USB_IFACE_PREFIXES = listOf("rndis", "ncm", "usb", "ecm")
