package io.github.tungkernel.teleport.core

import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Test

class ConnectivityDiagnosticsTest {
    @Test
    fun `classifyInterfaceName phan loai dung USB, P2P, Wi-Fi va day LAN`() {
        assertEquals(TransportKind.USB, ConnectivityDiagnostics.classifyInterfaceName("rndis0"))
        assertEquals(TransportKind.USB, ConnectivityDiagnostics.classifyInterfaceName("ncm0"))
        assertEquals(TransportKind.USB, ConnectivityDiagnostics.classifyInterfaceName("usb0"))
        assertEquals(TransportKind.P2P_WIFI, ConnectivityDiagnostics.classifyInterfaceName("p2p-wlan0-0"))
        assertEquals(TransportKind.P2P_WIFI, ConnectivityDiagnostics.classifyInterfaceName("ap0"))
        assertEquals(TransportKind.WIFI, ConnectivityDiagnostics.classifyInterfaceName("wlan0"))
        assertEquals(TransportKind.WIRED, ConnectivityDiagnostics.classifyInterfaceName("eth0"))
        assertEquals(TransportKind.OTHER, ConnectivityDiagnostics.classifyInterfaceName("dummy0"))
    }

    @Test
    fun `usbSubnetProbeTargets tra ve gateway truoc va loai tru chinh minh`() {
        val targets = ConnectivityDiagnostics.usbSubnetProbeTargets(listOf("192.168.42.129"))
        assertEquals("192.168.42.1", targets.first())
        assertFalse(targets.contains("192.168.42.129"))

        val hostTargets = ConnectivityDiagnostics.usbSubnetProbeTargets(listOf("192.168.42.1"))
        assertEquals("192.168.42.129", hostTargets.first())
        assertEquals(emptyList<String>(), ConnectivityDiagnostics.usbSubnetProbeTargets(listOf("127.0.0.1")))
    }

    @Test
    fun `diagnoseConnectFailure nhan dien dung AP Isolation va khong chung mang`() {
        val apIsolation =
            ConnectivityDiagnostics.diagnoseConnectFailure(
                seenViaMdns = true,
                result = ConnectResult.UNREACHABLE,
                localAddresses = listOf("192.168.1.10"),
                peerAddresses = listOf("192.168.1.25"),
            )
        assertEquals(NetworkDiagnosis.AP_ISOLATION_SUSPECTED, apIsolation)

        val wiredSameSubnet =
            ConnectivityDiagnostics.diagnoseConnectFailure(
                seenViaMdns = true,
                result = ConnectResult.UNREACHABLE,
                localAddresses = listOf("10.0.0.10"),
                peerAddresses = listOf("10.0.0.25"),
                localWiredIps = listOf("10.0.0.10"),
            )
        assertEquals(NetworkDiagnosis.NONE, wiredSameSubnet)

        val noCommonNetwork =
            ConnectivityDiagnostics.diagnoseConnectFailure(
                seenViaMdns = false,
                result = ConnectResult.UNREACHABLE,
                localAddresses = listOf("192.168.1.10"),
                peerAddresses = listOf("10.0.0.25"),
            )
        assertEquals(NetworkDiagnosis.NO_COMMON_NETWORK, noCommonNetwork)

        val firewall =
            ConnectivityDiagnostics.diagnoseConnectFailure(
                seenViaMdns = true,
                result = ConnectResult.UNREACHABLE,
                localAddresses = listOf("192.168.1.10"),
                peerAddresses = listOf("192.168.1.25"),
                firewallBlocked = true,
            )
        assertEquals(NetworkDiagnosis.FIREWALL_SUSPECTED, firewall)
    }
}
