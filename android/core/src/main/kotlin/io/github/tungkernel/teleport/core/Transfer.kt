package io.github.tungkernel.teleport.core

/** Hằng số và trạng thái cốt lõi cho máy trạng thái truyền tệp (sans-IO). */
enum class TransferStatus {
    QUEUED,
    WAITING,
    TRANSFERRING,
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
                var sum = 0L
                val count = f.blockCount
                for (i in 0 until count) {
                    if (i in f.bitfield) {
                        sum += Blocks.blockLength(f.entry.size, i).toLong()
                    }
                }
                sum
            }
        }

    fun transitionTo(next: TransferStatus) {
        val allowed =
            when (status) {
                TransferStatus.QUEUED ->
                    setOf(
                        TransferStatus.WAITING,
                        TransferStatus.TRANSFERRING,
                        TransferStatus.CANCELLED,
                        TransferStatus.FAILED,
                    )
                TransferStatus.WAITING ->
                    setOf(
                        TransferStatus.TRANSFERRING,
                        TransferStatus.REJECTED,
                        TransferStatus.CANCELLED,
                        TransferStatus.FAILED,
                    )
                TransferStatus.TRANSFERRING ->
                    setOf(
                        TransferStatus.VERIFYING,
                        TransferStatus.RECONNECTING,
                        TransferStatus.CANCELLED,
                        TransferStatus.FAILED,
                        TransferStatus.COMPLETED,
                    )
                TransferStatus.VERIFYING ->
                    setOf(
                        TransferStatus.SAVING,
                        TransferStatus.COMPLETED,
                        TransferStatus.TRANSFERRING,
                        TransferStatus.CANCELLED,
                        TransferStatus.FAILED,
                    )
                TransferStatus.SAVING ->
                    setOf(
                        TransferStatus.TRANSFERRING,
                        TransferStatus.RECONNECTING,
                        TransferStatus.COMPLETED,
                        TransferStatus.CANCELLED,
                        TransferStatus.FAILED,
                    )
                TransferStatus.RECONNECTING ->
                    setOf(TransferStatus.TRANSFERRING, TransferStatus.CANCELLED, TransferStatus.FAILED)
                TransferStatus.COMPLETED,
                TransferStatus.REJECTED,
                TransferStatus.CANCELLED,
                TransferStatus.FAILED,
                -> emptySet()
            }
        require(next in allowed) { "chuyển trạng thái không hợp lệ: $status -> $next" }
        status = next
    }
}

object TransferConstants {
    const val SYNC_EVERY: Int = 16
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
