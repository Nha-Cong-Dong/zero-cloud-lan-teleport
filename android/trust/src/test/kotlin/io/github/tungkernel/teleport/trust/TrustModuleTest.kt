package io.github.tungkernel.teleport.trust

import org.junit.Assert.assertEquals
import org.junit.Test

class TrustModuleTest {
    @Test
    fun markerUsesCorePrefix() {
        assertEquals("teleport-", TrustModuleMarker.CERTIFICATE_CN_PREFIX)
    }
}
