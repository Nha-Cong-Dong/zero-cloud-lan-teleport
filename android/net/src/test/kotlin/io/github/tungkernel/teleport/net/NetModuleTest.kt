package io.github.tungkernel.teleport.net

import org.junit.Assert.assertEquals
import org.junit.Test

class NetModuleTest {
    @Test
    fun markerUsesDefaultPortAndPrefix() {
        assertEquals(47474, NetModuleMarker.DEFAULT_PORT)
        assertEquals("teleport-", NetModuleMarker.TRUST_PREFIX)
    }
}
