package io.github.tungkernel.teleport.ui

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class HostAlertDispatcherTest {
    private val context: Context
        get() = ApplicationProvider.getApplicationContext()

    private fun samplePeer(id: String = "peer-1"): PeerStatus =
        PeerStatus(
            deviceId = id,
            name = "Máy bàn",
            shortFingerprint = "ABCD-1234",
            online = true,
            address = "192.168.1.10",
            port = 47474,
            os = "windows",
        )

    @Test
    fun primesInitialMessagesWithoutCountingUnread() {
        val unread = mutableListOf<String>()
        val dispatcher =
            HostAlertDispatcher(
                appContext = context,
                isForeground = { true },
                selectedPeerId = { null },
                currentSettings = { AppSettings() },
                currentPeers = { listOf(samplePeer()) },
                onIncrementUnread = { unread += it },
            )
        val initial =
            listOf(
                ChatEntry(
                    msgId = "m1",
                    peerDeviceId = "peer-1",
                    outgoing = false,
                    text = "Cũ",
                    timestampMs = 1_000L,
                ),
            )
        dispatcher.onChatMessages(initial)
        assertEquals(emptyList<String>(), unread)
    }

    @Test
    fun incrementsUnreadOnlyForIncomingMessagesFromUnselectedPeer() {
        val unread = mutableListOf<String>()
        var activePeer: String? = "peer-1"
        val dispatcher =
            HostAlertDispatcher(
                appContext = context,
                isForeground = { true },
                selectedPeerId = { activePeer },
                currentSettings = { AppSettings() },
                currentPeers = { listOf(samplePeer("peer-1"), samplePeer("peer-2")) },
                onIncrementUnread = { unread += it },
            )
        // Prime rỗng ban đầu
        dispatcher.onChatMessages(emptyList())

        val msgViewing = ChatEntry("m1", "peer-1", outgoing = false, text = "Đang xem", timestampMs = 2_000L)
        val msgOutgoing = ChatEntry("m2", "peer-2", outgoing = true, text = "Tự gửi", timestampMs = 2_100L)
        val msgOther = ChatEntry("m3", "peer-2", outgoing = false, text = "Chưa đọc", timestampMs = 2_200L)
        dispatcher.onChatMessages(listOf(msgViewing, msgOutgoing, msgOther))
        assertEquals(listOf("peer-2"), unread)

        // Gửi lại cùng danh sách không đếm trùng
        dispatcher.onChatMessages(listOf(msgViewing, msgOutgoing, msgOther))
        assertEquals(listOf("peer-2"), unread)

        // Khi không còn xem peer-1, tin mới từ peer-1 phải được đếm
        activePeer = null
        val msgLater = ChatEntry("m4", "peer-1", outgoing = false, text = "Mới", timestampMs = 3_000L)
        dispatcher.onChatMessages(listOf(msgViewing, msgOutgoing, msgOther, msgLater))
        assertEquals(listOf("peer-2", "peer-1"), unread)
    }

    @Test
    fun transfersAlertHandlesPrimeAndLifecycleTransitions() {
        val dispatcher =
            HostAlertDispatcher(
                appContext = context,
                isForeground = { true },
                selectedPeerId = { null },
                currentSettings = { AppSettings() },
                currentPeers = { listOf(samplePeer()) },
                onIncrementUnread = {},
            )
        val waiting =
            TransferSnapshot(
                transferId = "tx-wait",
                peerDeviceId = "peer-1",
                peerName = "Máy bàn",
                direction = Direction.RECEIVE,
                status = TransferStatus.WAITING,
                statusMessage = "",
                completedBytes = 0L,
                totalBytes = 1024L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "doc.pdf",
            )
        // Lần đầu prime không báo
        dispatcher.onTransfers(listOf(waiting))
        // Chuyển sang hoàn tất và dọn danh sách không ném lỗi
        dispatcher.onTransfers(listOf(waiting.copy(status = TransferStatus.COMPLETED, completedBytes = 1024L)))
        dispatcher.onTransfers(emptyList())
    }
}
