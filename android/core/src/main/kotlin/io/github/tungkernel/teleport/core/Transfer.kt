package io.github.tungkernel.teleport.core

/** Hằng số và trạng thái cốt lõi cho máy trạng thái truyền tệp (sans-IO). */
enum class TransferStatus {
    QUEUED,
    WAITING,
    TRANSFERRING,
    PAUSED,
    VERIFYING,
    SAVING,
    RECONNECTING,
    COMPLETED,
    REJECTED,
    CANCELLED,
    FAILED,
}

enum class TransferFailureDetail {
    DISK,
    TEMP_EXISTS,
    RECEIVE_DIR_MISSING,
    CORRUPT_BLOCKS,
    VERIFY_FAILED,
    PROTOCOL,
    SOURCE_READ,
    SOURCE_CHANGED,
}

data class TransferFileState(
    val index: Int,
    val entry: FileEntry,
    val sanitizedRelPath: String,
    val blockCount: Int,
    val bitfield: Bitfield,
    var verified: Boolean = false,
) {
    fun receivedBlocks(): Int = bitfield.count()

    fun isComplete(): Boolean = bitfield.allSet()
}

data class TransferSessionState(
    val transferId: String,
    val peerDeviceId: String,
    val direction: Direction,
    val files: List<TransferFileState>,
    var status: TransferStatus,
    var currentFileIndex: Int = 0,
    var resumeSeq: Long = 1L,
    var consecutiveBadBlocks: Int = 0,
    var failureDetail: TransferFailureDetail? = null,
) {
    val totalBytes: Long
        get() = files.sumOf { it.entry.size }

    fun completedBytes(): Long =
        files.sumOf { f ->
            if (f.entry.size == 0L || f.verified) {
                f.entry.size
            } else {
                val count = f.blockCount
                if (count == 0) {
                    0L
                } else {
                    val setBlocks = f.bitfield.count()
                    if (setBlocks == 0) {
                        0L
                    } else {
                        val lastIdx = count - 1
                        val blockSize = Blocks.BLOCK_SIZE.toLong()
                        if (lastIdx in f.bitfield) {
                            (setBlocks - 1).toLong() * blockSize + Blocks.blockLength(f.entry.size, lastIdx).toLong()
                        } else {
                            setBlocks.toLong() * blockSize
                        }
                    }
                }
            }
        }

    fun transitionTo(next: TransferStatus) {
        val allowed = ALLOWED_TRANSITIONS[status].orEmpty()
        require(next in allowed) { "chuyển trạng thái không hợp lệ: $status -> $next" }
        status = next
    }
}

private val ALLOWED_TRANSITIONS: Map<TransferStatus, Set<TransferStatus>> =
    mapOf(
        TransferStatus.QUEUED to
            setOf(
                TransferStatus.WAITING,
                TransferStatus.TRANSFERRING,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
            ),
        TransferStatus.WAITING to
            setOf(
                TransferStatus.TRANSFERRING,
                TransferStatus.REJECTED,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
            ),
        TransferStatus.TRANSFERRING to
            setOf(
                TransferStatus.PAUSED,
                TransferStatus.VERIFYING,
                TransferStatus.RECONNECTING,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
                TransferStatus.COMPLETED,
            ),
        TransferStatus.PAUSED to
            setOf(
                TransferStatus.TRANSFERRING,
                TransferStatus.RECONNECTING,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
            ),
        TransferStatus.VERIFYING to
            setOf(
                TransferStatus.SAVING,
                TransferStatus.COMPLETED,
                TransferStatus.TRANSFERRING,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
            ),
        TransferStatus.SAVING to
            setOf(
                TransferStatus.TRANSFERRING,
                TransferStatus.RECONNECTING,
                TransferStatus.COMPLETED,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
            ),
        TransferStatus.RECONNECTING to
            setOf(
                TransferStatus.TRANSFERRING,
                TransferStatus.PAUSED,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
            ),
    )

object TransferConstants {
    const val SYNC_EVERY: Int = 24
    const val MAX_BAD_BLOCKS: Int = 3
    const val MAX_VERIFY_FAILURES: Int = 3
    const val MAX_QUEUED_OFFERS: Int = 8
    const val MAX_PENDING_DATA: Int = 2
    const val DATA_OPEN_WAIT: Double = 10.0
    const val DATA_RETRY_BASE: Double = 1.0
    const val DATA_RETRY_MAX: Double = 30.0
    const val DATA_FAIL_REPORT_AFTER: Int = 3
    const val RECONNECT_GRACE: Double = 86400.0
}
