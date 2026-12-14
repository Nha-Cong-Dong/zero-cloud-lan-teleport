package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferSessionState
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.net.SocketBinder
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import java.io.File
import java.util.UUID

/** Khóa trạng thái song ngữ cho lượt truyền, dùng bởi tầng UI và thông báo Foreground Service. */
enum class TransferNoteKey {
    NONE,
    QUEUED,
    PREPARING,
    WAITING_ACCEPT,
    SENDING,
    RECEIVING,
    PAUSED,
    VERIFYING,
    SAVING_FILES,
    RETRYING_BAD_BLOCKS,
    WAITING_RESUME,
    RECONNECTING,
    COMPLETED,
    REJECTED,
    DISK_FULL,
    PEER_DISK_FULL,
    CANCELLED,
    PEER_CANCELLED,
    SEND_FAILED,
    SOURCE_READ_FAILED,
    SOURCE_CHANGED,
    VERIFY_FAILED,
    TRANSFER_FAILED,
}

private val NOTE_TRANSLATIONS: Map<TransferNoteKey, Pair<String, String>> =
    mapOf(
        TransferNoteKey.NONE to ("" to ""),
        TransferNoteKey.QUEUED to ("Đang xếp hàng..." to "Queued..."),
        TransferNoteKey.PREPARING to ("Đang chuẩn bị nhận..." to "Preparing to receive..."),
        TransferNoteKey.WAITING_ACCEPT to ("Đang chờ chấp nhận..." to "Waiting for acceptance..."),
        TransferNoteKey.SENDING to ("Đang gửi file..." to "Sending files..."),
        TransferNoteKey.RECEIVING to ("Đang nhận file..." to "Receiving files..."),
        TransferNoteKey.PAUSED to ("Đã tạm dừng" to "Paused"),
        TransferNoteKey.VERIFYING to ("Đang kiểm tra toàn vẹn..." to "Verifying integrity..."),
        TransferNoteKey.SAVING_FILES to ("Đang lưu file..." to "Saving files..."),
        TransferNoteKey.RETRYING_BAD_BLOCKS to ("Đang tải lại khối lỗi..." to "Retrying damaged blocks..."),
        TransferNoteKey.WAITING_RESUME to ("Đang chờ bên nhận nối lại..." to "Waiting for receiver to resume..."),
        TransferNoteKey.RECONNECTING to ("Đang nối lại..." to "Reconnecting..."),
        TransferNoteKey.COMPLETED to ("Hoàn tất" to "Completed"),
        TransferNoteKey.REJECTED to ("Đã từ chối" to "Declined"),
        TransferNoteKey.DISK_FULL to (
            "Không đủ chỗ trống để lưu file an toàn" to "Not enough free space to save files safely"
        ),
        TransferNoteKey.PEER_DISK_FULL to (
            "Máy nhận không đủ chỗ trống" to "Receiver does not have enough free space"
        ),
        TransferNoteKey.CANCELLED to ("Đã hủy" to "Cancelled"),
        TransferNoteKey.PEER_CANCELLED to ("Máy kia đã hủy" to "Cancelled by peer"),
        TransferNoteKey.SEND_FAILED to ("Không gửi được lời mời truyền file" to "Failed to send transfer offer"),
        TransferNoteKey.SOURCE_READ_FAILED to ("Không đọc được file nguồn để gửi" to "Failed to read source file"),
        TransferNoteKey.SOURCE_CHANGED to (
            "File nguồn đã thay đổi khi đang gửi" to "Source file changed while sending"
        ),
        TransferNoteKey.VERIFY_FAILED to ("Kiểm tra toàn vẹn thất bại" to "Integrity verification failed"),
        TransferNoteKey.TRANSFER_FAILED to ("Truyền file thất bại" to "Transfer failed"),
    )

/** Chuyển [TransferNoteKey] sang chuỗi hiển thị theo ngôn ngữ [language]. */
fun formatTransferNote(
    key: TransferNoteKey,
    language: String,
): String {
    val pair = NOTE_TRANSLATIONS[key] ?: return ""
    return if (AppSettings.resolvedLanguage(language) == AppSettings.LANG_EN) pair.second else pair.first
}

/** Tóm tắt một tệp trong lượt truyền để hiển thị danh sách nhiều tệp trên giao diện. */
data class TransferFileSummary(
    val name: String,
    val relPath: String,
    val size: Long,
    val isDir: Boolean = false,
)

/** Ảnh chụp trạng thái một lượt truyền phục vụ tầng UI và dịch vụ nền. */
data class TransferSnapshot(
    val transferId: String,
    val peerDeviceId: String,
    val peerName: String,
    val direction: Direction,
    val status: TransferStatus,
    val statusMessage: String,
    val completedBytes: Long,
    val totalBytes: Long,
    val currentFileIndex: Int,
    val totalFiles: Int,
    val currentFileName: String,
    val exportedFiles: List<ExportedFile> = emptyList(),
    val failureDetail: TransferFailureDetail? = null,
    val statusNoteKey: TransferNoteKey = TransferNoteKey.NONE,
    val timestampMs: Long = 0L,
    val files: List<TransferFileSummary> = emptyList(),
)

/** Cầu nối gửi message điều khiển và truy vấn thông tin peer đang kết nối cho [TransferEngine]. */
interface ControlLinkProvider {
    suspend fun sendControl(
        peerDeviceId: String,
        message: WireMessage,
    )

    fun currentPeerEndpoint(peerDeviceId: String): ConnectedPeerEndpoint?
}

/** Đầu nối peer hiện tại của kết nối điều khiển (IP, cổng, chứng chỉ và chiều kết nối). */
data class ConnectedPeerEndpoint(
    val peerDeviceId: String,
    val peerName: String,
    val address: String,
    val port: Int,
    val peerCert: PeerCert,
    val controlIsServer: Boolean,
    val peerCapabilities: Set<String> = emptySet(),
)

/** Tập cấu hình phụ thuộc để khởi tạo [TransferEngine]. */
data class TransferEngineConfig(
    val identity: Identity,
    val keyWrapper: PrivateKeyWrapper,
    val localHelloProvider: () -> Hello,
    val stagingRoot: File,
    val exporterProvider: () -> ReceiveExporter,
    val exporterForPeerProvider: ((String) -> ReceiveExporter)? = null,
    val diskExecutor: DiskExecutor,
    val controlLink: ControlLinkProvider,
    val settingsProvider: () -> AppSettings,
    val socketBinder: SocketBinder,
    val wakeGuard: TransferWakeGuard = NoOpWakeGuard,
    val onTerminalTransfer: ((TransferSnapshot) -> Unit)? = null,
    val onTransferCompleted: ((TransferSnapshot, Map<Int, String>) -> Unit)? = null,
    val tombstoneStore: TombstoneStore? = null,
    val deltaIndexStore: DeltaIndexStore? = null,
    val sendSourceResolver: (SendSourceDescriptor, FileEntry) -> SendFileSource? = ::defaultSendSourceResolver,
)

internal fun isTerminalTransferStatus(status: TransferStatus): Boolean =
    status == TransferStatus.COMPLETED ||
        status == TransferStatus.CANCELLED ||
        status == TransferStatus.FAILED ||
        status == TransferStatus.REJECTED

internal fun buildTransferFileStates(
    entries: List<FileEntry>,
    cleanedPaths: List<String>,
): List<io.github.tungkernel.teleport.core.TransferFileState> =
    entries.mapIndexed { idx, entry ->
        val count = io.github.tungkernel.teleport.core.Blocks.blockCount(entry.size)
        io.github.tungkernel.teleport.core.TransferFileState(
            index = idx,
            entry = entry,
            sanitizedRelPath = cleanedPaths[idx],
            blockCount = count,
            bitfield = io.github.tungkernel.teleport.core.Bitfield(count),
        )
    }

internal fun createOutgoingTransfer(
    peerDeviceId: String,
    peerName: String,
    sources: List<SendFileSource>,
): Pair<ActiveTransfer, List<FileEntry>> {
    require(sources.isNotEmpty()) { "Cần ít nhất một tệp để gửi" }
    require(sources.size <= MessageRules.MAX_OFFER_FILES) {
        "Vượt quá giới hạn ${MessageRules.MAX_OFFER_FILES} tệp mỗi lượt"
    }
    val cleanedPaths = Filenames.dedupeOfferPaths(sources.map { it.relPath })
    val entries =
        sources.mapIndexed { idx, src ->
            FileEntry(
                name = src.name,
                size = src.size,
                mtime = src.mtimeSec,
                relPath = cleanedPaths[idx],
                isDir = src.isDir,
            )
        }
    val transferId = UUID.randomUUID().toString().replace("-", "")
    val state =
        TransferSessionState(
            transferId = transferId,
            peerDeviceId = peerDeviceId,
            direction = Direction.SEND,
            files = buildTransferFileStates(entries, cleanedPaths),
            status = TransferStatus.WAITING,
        )
    return ActiveTransfer(state = state, peerName = peerName, sendSources = sources, exporter = null) to entries
}

internal fun createIncomingTransfer(
    peerDeviceId: String,
    peerName: String,
    offer: Offer,
    exporter: ReceiveExporter,
    language: String,
): ActiveTransfer {
    val entries = offer.files
    val paths = Filenames.dedupeOfferPaths(entries.map { it.relPath.ifBlank { it.name } })
    val state =
        TransferSessionState(
            transferId = offer.transferId,
            peerDeviceId = peerDeviceId,
            direction = Direction.RECEIVE,
            files = buildTransferFileStates(entries, paths),
            status = TransferStatus.WAITING,
        )
    return ActiveTransfer(
        state = state,
        peerName = peerName,
        sendSources = emptyList(),
        exporter = exporter,
        statusNoteKey = TransferNoteKey.WAITING_ACCEPT,
        statusNote = formatTransferNote(TransferNoteKey.WAITING_ACCEPT, language),
    )
}

internal fun buildTransferSnapshot(
    t: ActiveTransfer,
    language: String,
    exportedCopy: List<ExportedFile>,
): TransferSnapshot {
    val st = t.state
    val idx = st.currentFileIndex.coerceIn(0, (st.files.size - 1).coerceAtLeast(0))
    val curName = st.files.getOrNull(idx)?.sanitizedRelPath ?: ""
    val noteKey = t.statusNoteKey
    val formatted =
        if (noteKey != TransferNoteKey.NONE) {
            formatTransferNote(noteKey, language)
        } else {
            t.statusNote
        }
    return TransferSnapshot(
        transferId = st.transferId,
        peerDeviceId = st.peerDeviceId,
        peerName = t.peerName,
        direction = st.direction,
        status = st.status,
        statusMessage = formatted,
        completedBytes = st.completedBytes(),
        totalBytes = st.totalBytes,
        currentFileIndex = st.currentFileIndex,
        totalFiles = st.files.size,
        currentFileName = curName,
        exportedFiles = exportedCopy,
        failureDetail = st.failureDetail,
        statusNoteKey = noteKey,
        timestampMs = t.createdAtMs,
        files =
            st.files.map { f ->
                TransferFileSummary(
                    name = f.entry.name,
                    relPath = f.sanitizedRelPath,
                    size = f.entry.size,
                    isDir = f.entry.isDir,
                )
            },
    )
}
