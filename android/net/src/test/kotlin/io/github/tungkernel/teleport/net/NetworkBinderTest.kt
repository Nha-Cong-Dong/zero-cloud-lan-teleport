package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.ProtocolConstants
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.Inet4Address
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket

class NetworkBinderTest {
    @Test
    fun ipv4SubnetMatchingRespectsPrefixLength() {
        val targetSame24 = InetAddress.getByName("192.168.43.10")
        val localHotspot = InetAddress.getByName("192.168.43.1")
        val targetOther24 = InetAddress.getByName("192.168.1.50")

        assertTrue(isSameIpv4Subnet(targetSame24, localHotspot, PREFIX_24))
        assertFalse(isSameIpv4Subnet(targetOther24, localHotspot, PREFIX_24))

        val targetSame16 = InetAddress.getByName("10.20.99.5")
        val local16 = InetAddress.getByName("10.20.0.1")
        assertTrue(isSameIpv4Subnet(targetSame16, local16, PREFIX_16))
        assertFalse(isSameIpv4Subnet(targetSame16, local16, PREFIX_24))
    }

    @Test
    fun ipv4SubnetRejectsInvalidPrefixAndIpv6() {
        val v4 = InetAddress.getByName("192.168.1.2")
        val v6 = InetAddress.getByName("::1")
        assertFalse(isSameIpv4Subnet(v4, v4, 0))
        assertFalse(isSameIpv4Subnet(v4, v4, INVALID_PREFIX))
        assertFalse(isSameIpv4Subnet(v4, v6, PREFIX_24))
        assertFalse(isSameIpv4Subnet(v6, v4, PREFIX_24))
    }

    @Test
    fun socketBinderDefaultOverloadDelegatesToBindSocket() {
        var boundSocket: Socket? = null
        var callCount = 0
        val binder =
            SocketBinder { socket ->
                boundSocket = socket
                callCount += 1
            }
        val socket = Socket()
        binder.bind(socket, InetAddress.getByName("192.168.1.20"))
        assertEquals(1, callCount)
        assertSame(socket, boundSocket)
    }

    @Test
    fun clientHandshakePassesTargetIpToSocketBinder() =
        runBlocking {
            val recordedTargets = mutableListOf<InetAddress?>()
            val binder =
                object : SocketBinder {
                    override fun bind(socket: Socket) {
                        recordedTargets.add(null)
                    }

                    override fun bind(
                        socket: Socket,
                        targetAddress: InetAddress?,
                    ) {
                        recordedTargets.add(targetAddress)
                    }
                }
            ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { ss ->
                val hello =
                    Hello(
                        protocol = ProtocolConstants.PROTOCOL_VERSION,
                        deviceId = "a".repeat(HEX32_LEN),
                        name = "MayA",
                        appVersion = "2.0.0",
                        os = "android",
                    )
                runCatching {
                    TeleportClient.openPairing(
                        addresses = listOf("127.0.0.1"),
                        port = ss.localPort,
                        hello = hello,
                        socketBinder = binder,
                        openingTimeoutMs = SHORT_TIMEOUT_MS,
                    )
                }
            }
            assertEquals(listOf(InetAddress.getByName("127.0.0.1")), recordedTargets)
        }

    @Test
    fun localLanIpv4AddressesExcludeLoopback() {
        val addrs = listLocalLanIpv4Addresses()
        assertTrue(
            addrs.all { ip ->
                val addr = InetAddress.getByName(ip)
                addr is Inet4Address && !addr.isLoopbackAddress
            },
        )
    }

    @Test
    fun interfaceFiltersExcludeVpnCellularAndIdentifyHotspots() {
        assertTrue(isExcludedNonLanInterface("tun0"))
        assertTrue(isExcludedNonLanInterface("rmnet_data0"))
        assertTrue(isExcludedNonLanInterface("ccmni1"))
        assertTrue(isExcludedNonLanInterface("wg0"))
        assertFalse(isExcludedNonLanInterface("wlan0"))
        assertFalse(isExcludedNonLanInterface("ap0"))

        assertTrue(isHotspotInterface("ap0"))
        assertTrue(isHotspotInterface("swlan0"))
        assertTrue(isHotspotInterface("wlan1"))
        assertFalse(isHotspotInterface("wlan0"))
    }

    companion object {
        private const val PREFIX_16 = 16
        private const val PREFIX_24 = 24
        private const val INVALID_PREFIX = 33
        private const val HEX32_LEN = 32
        private const val SHORT_TIMEOUT_MS = 300
    }
}
