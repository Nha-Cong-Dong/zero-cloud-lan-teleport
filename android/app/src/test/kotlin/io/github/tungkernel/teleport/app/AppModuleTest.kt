package io.github.tungkernel.teleport.app

import org.junit.Assert.assertEquals
import org.junit.Test

class AppModuleTest {
    @Test
    fun markerMatchesProtocolAndNetDefaults() {
        assertEquals(1, AppModuleMarker.PROTOCOL_VERSION)
        assertEquals(47474, AppModuleMarker.DEFAULT_PORT)
        assertEquals("android", AppModuleMarker.OS_NAME)
    }
}
