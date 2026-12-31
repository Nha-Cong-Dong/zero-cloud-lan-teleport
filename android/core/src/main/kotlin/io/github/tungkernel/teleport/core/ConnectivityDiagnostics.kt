package io.github.tungkernel.teleport.core

/** Phân loại đường truyền theo tên card mạng nội bộ, ưu tiên USB > dây LAN > Wi-Fi P2P > Wi-Fi. */
enum class TransportKind {
    USB,
    WIRED,
    P2P_WIFI,
    WIFI,
    OTHER,
}

/** Kết quả chẩn đoán nguyên nhân không kết nối được trong mạng nội bộ. */
enum class NetworkDiagnosis {
    NONE,
    AP_ISOLATION_SUSPECTED,
    NO_COMMON_NETWORK,
    FIREWALL_SUSPECTED,
}

/** Logic thuần (sans-IO) phân loại card mạng, dò đích USB và chẩn đoán AP Isolation. */
object ConnectivityDiagnostics {
    private val usbPrefixes = listOf("rndis", "usb", "ncm", "ecm")
    private val p2pPrefixes = listOf("p2p-", "direct-", "ap", "swlan", "softap", "wlan1", "wlan2")
    private val wifiPrefixes = listOf("wlan", "wl", "wifi", "wi-fi")
    private val wiredPrefixes = listOf("eth", "en")

    private const val IPV4_OCTET_COUNT = 4
    private const val LAST_OCTET_INDEX = 3
    private const val IPV4_MAX_OCTET = 255
    private const val DEFAULT_USB_PROBE_LIMIT = 8
    private const val LOOPBACK_FIRST_OCTET = 127
    private const val LINK_LOCAL_FIRST_OCTET = 169
    private const val LINK_LOCAL_SECOND_OCTET = 254
    private const val MULTICAST_MIN_FIRST_OCTET = 224
    private const val HOST_OCTET_GATEWAY = 1
    private const val HOST_OCTET_ALT_ONE = 2
    private const val HOST_OCTET_ALT_TWO = 100
    private const val HOST_OCTET_ANDROID_USB = 129

    /** Phân loại tên interface Android/Linux thành [TransportKind]. */
    fun classifyInterfaceName(name: String): TransportKind {
        val lower = name.lowercase().trim()
        return when {
            usbPrefixes.any { lower.startsWith(it) } -> TransportKind.USB
            p2pPrefixes.any { lower.startsWith(it) } -> TransportKind.P2P_WIFI
            wifiPrefixes.any { lower.startsWith(it) } -> TransportKind.WIFI
            wiredPrefixes.any { lower.startsWith(it) } -> TransportKind.WIRED
            else -> TransportKind.OTHER
        }
    }

    /** Suy ra các địa chỉ IPv4 đích khả dĩ trên cùng `/24` của card USB (loại trừ chính máy này). */
    fun usbSubnetProbeTargets(
        localUsbIps: List<String>,
        limit: Int = DEFAULT_USB_PROBE_LIMIT,
    ): List<String> {
        if (limit <= 0) {
            return emptyList()
        }
        val own = linkedSetOf<String>()
        val parsed = mutableListOf<IntArray>()
        for (raw in localUsbIps) {
            val octets = parseUsableIpv4(raw) ?: continue
            val normalized = octets.joinToString(".")
            if (own.add(normalized)) {
                parsed.add(octets)
            }
        }
        val targets = mutableListOf<String>()
        val seen = hashSetOf<String>()
        for (octets in parsed) {
            appendProbeCandidates(octets, own, seen, targets, limit)
            if (targets.size >= limit) {
                break
            }
        }
        return targets
    }

    private fun appendProbeCandidates(
        octets: IntArray,
        own: Set<String>,
        seen: MutableSet<String>,
        targets: MutableList<String>,
        limit: Int,
    ) {
        val last = octets[LAST_OCTET_INDEX]
        val candidates =
            if (last != HOST_OCTET_GATEWAY) {
                intArrayOf(HOST_OCTET_GATEWAY, HOST_OCTET_ANDROID_USB, HOST_OCTET_ALT_ONE)
            } else {
                intArrayOf(HOST_OCTET_ANDROID_USB, HOST_OCTET_ALT_ONE, HOST_OCTET_ALT_TWO)
            }
        for (candLast in candidates) {
            if (candLast == last) {
                continue
            }
            val ip = "${octets[0]}.${octets[1]}.${octets[2]}.$candLast"
            if (ip !in own && seen.add(ip)) {
                targets.add(ip)
                if (targets.size >= limit) {
                    return
                }
            }
        }
    }

    /** Phân loại nguyên nhân thất bại khi kết nối điều khiển trả về [result]. */
    fun diagnoseConnectFailure(
        seenViaMdns: Boolean,
        result: ConnectResult,
        localAddresses: List<String>,
        peerAddresses: List<String>,
        localUsbIps: List<String> = emptyList(),
        localWiredIps: List<String> = emptyList(),
        firewallBlocked: Boolean = false,
    ): NetworkDiagnosis {
        if (result != ConnectResult.UNREACHABLE) {
            return NetworkDiagnosis.NONE
        }
        val localPrefixes = localAddresses.mapNotNull(::ipv4Prefix24).toSet()
        if (localPrefixes.isEmpty()) {
            return NetworkDiagnosis.NO_COMMON_NETWORK
        }
        if (firewallBlocked) {
            return NetworkDiagnosis.FIREWALL_SUSPECTED
        }
        val peerPrefixes = peerAddresses.mapNotNull(::ipv4Prefix24).toSet()
        if (peerPrefixes.isEmpty()) {
            return NetworkDiagnosis.NONE
        }
        val shared = localPrefixes intersect peerPrefixes
        if (shared.isEmpty()) {
            return NetworkDiagnosis.NO_COMMON_NETWORK
        }
        if (seenViaMdns) {
            val wiredOrUsb = (localUsbIps + localWiredIps).mapNotNull(::ipv4Prefix24).toSet()
            if (shared.any { it !in wiredOrUsb }) {
                return NetworkDiagnosis.AP_ISOLATION_SUSPECTED
            }
        }
        return NetworkDiagnosis.NONE
    }

    private fun ipv4Prefix24(raw: String): String? {
        val octets = parseUsableIpv4(raw) ?: return null
        return "${octets[0]}.${octets[1]}.${octets[2]}"
    }

    private fun parseUsableIpv4(raw: String): IntArray? {
        val parts = raw.trim().split(".")
        if (parts.size != IPV4_OCTET_COUNT) {
            return null
        }
        val octets = IntArray(IPV4_OCTET_COUNT)
        for (i in 0 until IPV4_OCTET_COUNT) {
            val value = parts[i].toIntOrNull() ?: return null
            if (value !in 0..IPV4_MAX_OCTET) {
                return null
            }
            octets[i] = value
        }
        val isLoopback = octets[0] == LOOPBACK_FIRST_OCTET
        val isLinkLocal = octets[0] == LINK_LOCAL_FIRST_OCTET && octets[1] == LINK_LOCAL_SECOND_OCTET
        val isMulticastOrReserved = octets[0] >= MULTICAST_MIN_FIRST_OCTET || octets[0] == 0
        return if (isLoopback || isLinkLocal || isMulticastOrReserved) null else octets
    }
}
