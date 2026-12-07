package io.github.tungkernel.teleport.ui

import io.github.tungkernel.teleport.app.AppModuleMarker
import org.junit.Assert.assertEquals
import org.junit.Test

class UiModuleTest {
    @Test
    fun uiCanAccessAppLayerConstants() {
        assertEquals(1, AppModuleMarker.PROTOCOL_VERSION)
        assertEquals("android", AppModuleMarker.OS_NAME)
    }
}
