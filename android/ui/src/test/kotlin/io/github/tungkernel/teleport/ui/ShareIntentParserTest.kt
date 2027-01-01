package io.github.tungkernel.teleport.ui

import android.content.Intent
import android.net.Uri
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ShareIntentParserTest {
    @Test
    fun returnsNullForNullOrUnsupportedAction() {
        assertNull(ShareIntentParser.parse(null))
        assertNull(ShareIntentParser.parse(Intent(Intent.ACTION_VIEW)))
    }

    @Test
    fun parsesSingleSendTextIntent() {
        val intent =
            Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_TEXT, "  Xin chào Teleport  ")
            }
        val parsed = ShareIntentParser.parse(intent)
        assertTrue(parsed is PendingShare.Text)
        assertEquals("Xin chào Teleport", (parsed as PendingShare.Text).text)
    }

    @Test
    fun ignoresBlankSingleSendTextWithoutStream() {
        val intent =
            Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_TEXT, "   ")
            }
        assertNull(ShareIntentParser.parse(intent))
    }

    @Test
    fun parsesSingleSendUriIntent() {
        val uri = Uri.parse("content://com.example.provider/document/42")
        val intent =
            Intent(Intent.ACTION_SEND).apply {
                type = "image/png"
                putExtra(Intent.EXTRA_STREAM, uri)
            }
        val parsed = ShareIntentParser.parse(intent)
        assertTrue(parsed is PendingShare.Files)
        assertEquals(listOf(uri), (parsed as PendingShare.Files).uris)
    }

    @Test
    fun parsesMultipleSendUrisIntent() {
        val u1 = Uri.parse("content://com.example.provider/document/1")
        val u2 = Uri.parse("content://com.example.provider/document/2")
        val intent =
            Intent(Intent.ACTION_SEND_MULTIPLE).apply {
                type = "*/*"
                putParcelableArrayListExtra(Intent.EXTRA_STREAM, arrayListOf(u1, u2))
            }
        val parsed = ShareIntentParser.parse(intent)
        assertTrue(parsed is PendingShare.Files)
        assertEquals(listOf(u1, u2), (parsed as PendingShare.Files).uris)
    }

    @Test
    fun returnsNullForEmptyMultipleSendIntent() {
        val intent =
            Intent(Intent.ACTION_SEND_MULTIPLE).apply {
                type = "*/*"
                putParcelableArrayListExtra(Intent.EXTRA_STREAM, arrayListOf<Uri>())
            }
        assertNull(ShareIntentParser.parse(intent))
    }
}
