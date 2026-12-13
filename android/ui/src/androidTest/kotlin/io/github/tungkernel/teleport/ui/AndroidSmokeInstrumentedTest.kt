package io.github.tungkernel.teleport.ui

import android.content.ClipData
import android.content.ComponentName
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import io.github.tungkernel.teleport.app.AndroidMediaStoreExporter
import io.github.tungkernel.teleport.app.TeleportService
import io.github.tungkernel.teleport.net.AndroidWifiSocketBinder
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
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

        val host = TeleportAppHost.getInstance(context)
        assertNotNull(host.nodeOrNull)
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

    @Test
    fun shareIntentParserSupportsClipDataFallbackAndMediaStoreCleanupIsSafe() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val sampleUri = Uri.parse("content://example.provider/item/42")
        val clip = ClipData.newRawUri("shared", sampleUri)
        val singleIntent =
            Intent(Intent.ACTION_SEND).apply {
                clipData = clip
            }
        val parsedSingle = ShareIntentParser.parse(singleIntent)
        assertTrue(parsedSingle is PendingShare.Files)
        assertEquals(listOf(sampleUri), (parsedSingle as PendingShare.Files).uris)

        val textIntent =
            Intent(Intent.ACTION_SEND).apply {
                clipData = ClipData.newPlainText("note", "Xin chao LAN")
            }
        val parsedText = ShareIntentParser.parse(textIntent)
        assertTrue(parsedText is PendingShare.Text)
        assertEquals("Xin chao LAN", (parsedText as PendingShare.Text).text)

        AndroidMediaStoreExporter(context).cleanupOrphaned()
    }

    @Test
    fun teleportServiceOnTimeoutInvokesHandlerSafely() {
        var timedOut = false
        TeleportService.timeoutHandler = { timedOut = true }
        val service = TeleportService()
        service.onTimeout(1, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        assertTrue(timedOut)
        TeleportService.timeoutHandler = null
    }

    @Test
    fun mainActivityThemeHasNoSystemActionBar() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val info = context.packageManager.getActivityInfo(ComponentName(context, MainActivity::class.java), 0)
        val themeRes = info.themeResource.takeIf { it != 0 } ?: context.applicationInfo.theme
        assertTrue("Activity phải khai báo theme riêng", themeRes != 0)
        val attrs = context.obtainStyledAttributes(themeRes, intArrayOf(android.R.attr.windowActionBar))
        try {
            assertFalse("Theme không được có ActionBar hệ thống", attrs.getBoolean(0, true))
        } finally {
            attrs.recycle()
        }
    }

    companion object {
        private const val STAGING_SUBDIR = "zcl_teleport_stg"
    }
}
