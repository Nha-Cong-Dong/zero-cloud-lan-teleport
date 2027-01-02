package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.JsonObject

private const val OFFER_CHUNK_OVERHEAD_BYTES = 160
private const val MIN_FRAME_BUDGET_BYTES = 1024
private const val ENTRY_FIXED_OVERHEAD_BYTES = 64
private const val REL_PATH_OVERHEAD_BYTES = 16
private const val IS_DIR_OVERHEAD_BYTES = 14

private fun estimateEntryJsonBytes(entry: FileEntry): Int {
    val nameBytes = entry.name.toByteArray(Charsets.UTF_8).size
    var extra = 0
    for (ch in entry.name) {
        if (ch == '"' || ch == '\\') extra += 1
    }
    var total = ENTRY_FIXED_OVERHEAD_BYTES + nameBytes + extra
    if (entry.relPath.isNotEmpty()) {
        val relBytes = entry.relPath.toByteArray(Charsets.UTF_8).size
        var relExtra = 0
        for (ch in entry.relPath) {
            if (ch == '"' || ch == '\\') relExtra += 1
        }
        total += REL_PATH_OVERHEAD_BYTES + relBytes + relExtra
    }
    if (entry.isDir) {
        total += IS_DIR_OVERHEAD_BYTES
    }
    return total
}

/**
 * Chia [Offer] lớn thành đầu mục `offer` (`files = []`, `total_files`, `manifest_chunks`)
 * cùng chuỗi `offer_chunk` sao cho mỗi khung JSON không vượt [maxFrameBytes].
 * Lượt nhỏ vừa khung trả nguyên danh sách 1 phần tử `[offer]`.
 */
fun splitOfferForWire(
    offer: Offer,
    maxFrameBytes: Int = MessageRules.OFFER_CHUNK_TARGET_BYTES,
): List<WireMessage> {
    if (offer.manifestChunks != null) {
        return listOf(offer)
    }
    require(maxFrameBytes >= MIN_FRAME_BUDGET_BYTES) { "maxFrameBytes quá nhỏ" }
    val entrySizes = IntArray(offer.files.size) { i -> estimateEntryJsonBytes(offer.files[i]) }
    var estimated = OFFER_CHUNK_OVERHEAD_BYTES + (entrySizes.size - 1).coerceAtLeast(0)
    for (s in entrySizes) estimated += s
    if (estimated <= maxFrameBytes) {
        if (offer.swarm == null) {
            return listOf(offer)
        }
        val fullBytes =
            Framing.compactJson
                .encodeToString(JsonObject.serializer(), Messages.toJsonObject(offer))
                .toByteArray(Charsets.UTF_8)
                .size
        if (fullBytes <= maxFrameBytes) {
            return listOf(offer)
        }
    }

    val chunks = mutableListOf<OfferChunk>()
    val batch = mutableListOf<FileEntry>()
    var batchBytes = OFFER_CHUNK_OVERHEAD_BYTES
    for (idx in offer.files.indices) {
        val entry = offer.files[idx]
        val size = entrySizes[idx]
        val added = size + if (batch.isNotEmpty()) 1 else 0
        if (batch.isNotEmpty() && batchBytes + added > maxFrameBytes) {
            chunks.add(OfferChunk(offer.transferId, chunks.size, batch.toList()))
            batch.clear()
            batch.add(entry)
            batchBytes = OFFER_CHUNK_OVERHEAD_BYTES + size
        } else {
            batch.add(entry)
            batchBytes += added
        }
    }
    if (batch.isNotEmpty()) {
        chunks.add(OfferChunk(offer.transferId, chunks.size, batch.toList()))
    }
    val header =
        Offer(
            transferId = offer.transferId,
            blockSize = offer.blockSize,
            files = emptyList(),
            delta = offer.delta,
            swarm = offer.swarm,
            totalFiles = offer.files.size,
            manifestChunks = chunks.size,
        )
    return buildList(chunks.size + 1) {
        add(header)
        addAll(chunks)
    }
}

/** Lắp ráp [Offer] chia mảnh trên một kết nối điều khiển (sans-IO). */
class OfferAssembler(
    maxPending: Int = MessageRules.MAX_PENDING_CHUNKED_OFFERS,
    maxTotalFiles: Int = MessageRules.MAX_OFFER_FILES,
    ttlSeconds: Double = MessageRules.OFFER_ASSEMBLER_TTL_SECONDS,
) {
    private val maxPending = maxPending.coerceAtLeast(1)
    private val maxTotalFiles = maxTotalFiles.coerceAtLeast(1)
    private val ttlSeconds = ttlSeconds.coerceAtLeast(1.0)

    private data class Pending(
        val header: Offer,
        val expectedFiles: Int,
        val expectedChunks: Int,
        val startedAtSeconds: Double = 0.0,
        var lastChunkAtSeconds: Double = 0.0,
        var nextChunk: Int = 0,
        val files: MutableList<FileEntry> = mutableListOf(),
    )

    private val pending = mutableMapOf<String, Pending>()
    private var bufferedFiles: Int = 0

    fun clear() {
        pending.clear()
        bufferedFiles = 0
    }

    /** Gỡ bỏ phiên lắp ráp dở cho [transferId] (ví dụ khi nhận `Cancel`). */
    fun discard(transferId: String) {
        val removed = pending.remove(transferId)
        if (removed != null) {
            bufferedFiles = (bufferedFiles - removed.files.size).coerceAtLeast(0)
        }
    }

    /** Xóa mọi offer chia mảnh treo quá [ttlSeconds] giây; trả số phiên đã dọn. */
    fun prune(nowSeconds: Double): Int {
        val expired =
            pending.entries
                .filter { (_, state) -> nowSeconds - state.lastChunkAtSeconds >= ttlSeconds }
                .map { it.key }
        for (tid in expired) {
            discard(tid)
        }
        return expired.size
    }

    fun feed(
        msg: WireMessage,
        nowSeconds: Double? = null,
    ): Offer? {
        if (nowSeconds != null) {
            prune(nowSeconds)
        }
        val ts = nowSeconds ?: 0.0
        return when (msg) {
            is Offer -> feedHeader(msg, ts)
            is OfferChunk -> feedChunk(msg, ts)
            else -> throw MessageError("OfferAssembler chỉ nhận Offer hoặc OfferChunk")
        }
    }

    private fun feedHeader(
        msg: Offer,
        nowSeconds: Double,
    ): Offer? {
        val chunks = msg.manifestChunks ?: return msg
        val total = msg.totalFiles ?: throw MessageError("thiếu total_files")
        if (pending.containsKey(msg.transferId)) {
            discard(msg.transferId)
            throw MessageError("trùng offer chia mảnh cho ${msg.transferId}")
        }
        if (pending.size >= maxPending) {
            throw MessageError("quá nhiều offer chia mảnh đang chờ lắp ráp")
        }
        val reserved = pending.values.sumOf { it.expectedFiles.toLong() }
        if (reserved + total.toLong() > maxTotalFiles.toLong()) {
            throw MessageError("tổng số file chờ lắp ráp offer vượt quá giới hạn bộ nhớ")
        }
        pending[msg.transferId] =
            Pending(
                header = msg,
                expectedFiles = total,
                expectedChunks = chunks,
                startedAtSeconds = nowSeconds,
                lastChunkAtSeconds = nowSeconds,
            )
        return null
    }

    private fun feedChunk(
        msg: OfferChunk,
        nowSeconds: Double,
    ): Offer? {
        val state =
            pending[msg.transferId]
                ?: throw MessageError("nhận offer_chunk cho lượt không tồn tại: ${msg.transferId}")
        if (msg.chunkIndex != state.nextChunk) {
            discard(msg.transferId)
            throw MessageError("thứ tự offer_chunk sai: mong đợi ${state.nextChunk}, nhận ${msg.chunkIndex}")
        }
        if (state.files.size + msg.files.size > state.expectedFiles) {
            discard(msg.transferId)
            throw MessageError("tổng số file trong offer_chunk vượt quá total_files")
        }
        if (bufferedFiles + msg.files.size > maxTotalFiles) {
            discard(msg.transferId)
            throw MessageError("bộ đệm lắp ráp offer vượt quá giới hạn")
        }
        state.files.addAll(msg.files)
        bufferedFiles += msg.files.size
        state.lastChunkAtSeconds = nowSeconds
        state.nextChunk += 1
        if (state.nextChunk < state.expectedChunks) {
            return null
        }
        discard(msg.transferId)
        if (state.files.size != state.expectedFiles) {
            throw MessageError("số file lắp ráp (${state.files.size}) không khớp total_files (${state.expectedFiles})")
        }
        return Offer(
            transferId = state.header.transferId,
            blockSize = state.header.blockSize,
            files = state.files.toList(),
            delta = state.header.delta,
            swarm = state.header.swarm,
        )
    }
}
