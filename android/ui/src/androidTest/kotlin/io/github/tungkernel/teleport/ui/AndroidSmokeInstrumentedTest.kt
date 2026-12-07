package io.github.tungkernel.teleport.ui

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import io.github.tungkernel.teleport.app.TeleportService
import io.github.tungkernel.teleport.net.AndroidWifiSocketBinder
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.net.InetAddress
import java.net.Socket

@RunWith(AndroidJUnit4::class)
class AndroidSmokeInstrumentedTest {
    @Test
    fun stagingDirResidesInFilesDirAndServiceStopIsSafe() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val cacheStaging = File(context.cacheDir, STAGING_SUBDIR)
        if (cacheStaging.exists()) {
            cacheStaging.deleteRecursively()
        }

        TeleportAppHost.getInstance(context)
        val filesStaging = File(context.filesDir, STAGING_SUBDIR)
        assertTrue("Thư mục tạm truyền phải nằm trong filesDir", filesStaging.isDirectory)
        assertFalse("Không được đặt thư mục tạm trong cacheDir", cacheStaging.exists())

        TeleportService.stop(context)

        val binder = AndroidWifiSocketBinder(context)
        Socket().use { socket ->
            binder.bind(socket, InetAddress.getByName("127.0.0.1"))
        }
        binder.unregister()
    }

    companion object {
        private const val STAGING_SUBDIR = "zcl_teleport_stg"
    }
}
