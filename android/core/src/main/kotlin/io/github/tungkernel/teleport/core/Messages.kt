package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Toàn bộ 30 loại message điều khiển của ZCL Teleport `protocol = 1`. */
sealed interface WireMessage {
    val type: String
}

data class Hello(
    val protocol: Int,
    val deviceId: String,
    val name: String,
    val appVersion: String,
    val os: String,
    val capabilities: List<String> = emptyList(),
) : WireMessage {
    override val type: String = TYPE

    init {
        if (protocol < 1) {
            throw MessageError("protocol phải là số nguyên >= 1")
        }
        MessageRules.validateDeviceId(deviceId)
        MessageRules.validateDeviceName(name)
        MessageRules.validateAppVersion(appVersion)
        MessageRules.validateOs(os)
        MessageRules.validateCapabilities(capabilities)
    }

    companion object {
        const val TYPE: String = "hello"
    }
}

data class PairRequest(val cert: String) : WireMessage {
    override val type: String = TYPE

    init {
        if (cert.length > MessageRules.MAX_CERT_PEM_LEN) {
            throw MessageError("cert dài quá ${MessageRules.MAX_CERT_PEM_LEN} ký tự")
        }
        if (!cert.startsWith(MessageRules.CERT_PEM_HEADER)) {
            throw MessageError("cert phải bắt đầu bằng ${MessageRules.CERT_PEM_HEADER}")
        }
    }

    companion object {
        const val TYPE: String = "pair_request"
    }
}

data class PairCommit(val commitment: String) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateHex32(commitment, "commitment")
    }

    companion object {
        const val TYPE: String = "pair_commit"
    }
}

data class PairNonce(val nonce: String, val signature: String) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateHex32(nonce, "nonce")
        if (!MessageRules.SIGNATURE_REGEX.matches(signature)) {
            throw MessageError("signature phải là đúng ${MessageRules.SIGNATURE_HEX_LEN} ký tự hex thường")
        }
    }

    companion object {
        const val TYPE: String = "pair_nonce"
    }
}

data class PairReveal(val nonce: String) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateHex32(nonce, "nonce")
    }

    companion object {
        const val TYPE: String = "pair_reveal"
    }
}

data object PairConfirm : WireMessage {
    const val TYPE: String = "pair_confirm"
    override val type: String = TYPE
}

data class PairAbort(val reason: String) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateReason(reason)
    }

    companion object {
        const val TYPE: String = "pair_abort"
    }
}

data object ControlOpen : WireMessage {
    const val TYPE: String = "control_open"
    override val type: String = TYPE
}

data class Ping(val t: Long) : WireMessage {
    override val type: String = TYPE

    init {
        if (t !in 0L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("t phải trong 0..${MessageRules.MAX_SAFE_INTEGER}")
        }
    }

    companion object {
        const val TYPE: String = "ping"
    }
}

data class Pong(val t: Long) : WireMessage {
    override val type: String = TYPE

    init {
        if (t !in 0L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("t phải trong 0..${MessageRules.MAX_SAFE_INTEGER}")
        }
    }

    companion object {
        const val TYPE: String = "pong"
    }
}

data class DataOpen(
    val transferId: String,
    val fileIndex: Int,
    val resumeSeq: Long,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (resumeSeq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("resume_seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
    }

    companion object {
        const val TYPE: String = "data_open"
    }
}

data class DataStreamOpen(
    val transferId: String,
    val streamId: Int,
    val seq: Long,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (streamId !in 0 until MessageRules.MAX_DATA_STREAMS) {
            throw MessageError("stream_id phải trong 0..${MessageRules.MAX_DATA_STREAMS - 1}")
        }
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
    }

    companion object {
        const val TYPE: String = "data_stream_open"
    }
}

data class SwarmDataOpen(
    val originId: String,
    val groupId: String,
    val pullerId: String,
    val seq: Long,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        MessageRules.validateDeviceId(pullerId)
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
    }

    companion object {
        const val TYPE: String = "swarm_data_open"
    }
}

data class FileEntry(
    val name: String,
    val size: Long,
    val mtime: Long,
    val relPath: String = "",
    val isDir: Boolean = false,
) {
    init {
        MessageRules.validateFileName(name)
        if (size !in 0L..Blocks.MAX_FILE_SIZE) {
            throw MessageError("size phải trong 0..${Blocks.MAX_FILE_SIZE}")
        }
        if (mtime !in 0L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("mtime phải trong 0..${MessageRules.MAX_SAFE_INTEGER}")
        }
        MessageRules.validateRelPath(relPath)
    }

    fun toJsonObject(): JsonObject =
        buildJsonObject {
            put("name", name)
            put("size", size)
            put("mtime", mtime)
            if (relPath.isNotEmpty()) {
                put("rel_path", relPath)
            }
            if (isDir) {
                put("is_dir", true)
            }
        }
}

data class SwarmOffer(
    val groupId: String,
    val peers: List<String>,
) {
    init {
        MessageRules.validateTransferId(groupId)
        if (peers.size !in 2..MessageRules.MAX_SWARM_PEERS) {
            throw MessageError("swarm.peers phải có 2..${MessageRules.MAX_SWARM_PEERS} thiết bị")
        }
        val seen = HashSet<String>()
        for (peer in peers) {
            MessageRules.validateDeviceId(peer)
            if (!seen.add(peer)) {
                throw MessageError("swarm.peers không được chứa device_id trùng nhau")
            }
        }
    }

    fun toJsonObject(): JsonObject =
        buildJsonObject {
            put("group_id", groupId)
            put("peers", buildJsonArray { peers.forEach { add(JsonPrimitive(it)) } })
        }
}

data class Offer(
    val transferId: String,
    val blockSize: Int,
    val files: List<FileEntry>,
    val delta: Boolean = false,
    val swarm: SwarmOffer? = null,
    val totalFiles: Int? = null,
    val manifestChunks: Int? = null,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (blockSize != Blocks.BLOCK_SIZE) {
            throw MessageError("block_size phải là ${Blocks.BLOCK_SIZE}")
        }
        if (manifestChunks == null && totalFiles == null) {
            if (files.size !in 1..MessageRules.MAX_OFFER_FILES) {
                throw MessageError("files phải có 1..${MessageRules.MAX_OFFER_FILES} phần tử")
            }
        } else {
            if (manifestChunks == null || totalFiles == null) {
                throw MessageError("total_files và manifest_chunks phải đi cùng nhau")
            }
            if (totalFiles !in 1..MessageRules.MAX_OFFER_FILES) {
                throw MessageError("total_files phải trong 1..${MessageRules.MAX_OFFER_FILES}")
            }
            if (manifestChunks !in 1..MessageRules.MAX_OFFER_CHUNKS || manifestChunks > totalFiles) {
                throw MessageError("manifest_chunks không hợp lệ")
            }
            if (files.isNotEmpty()) {
                throw MessageError("offer chia mảnh phải có files rỗng")
            }
        }
    }

    companion object {
        const val TYPE: String = "offer"
    }
}

data class OfferChunk(
    val transferId: String,
    val chunkIndex: Int,
    val files: List<FileEntry>,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (chunkIndex !in 0 until MessageRules.MAX_OFFER_CHUNKS) {
            throw MessageError("chunk_index phải trong 0..${MessageRules.MAX_OFFER_CHUNKS - 1}")
        }
        if (files.size !in 1..MessageRules.MAX_OFFER_FILES) {
            throw MessageError("files phải có 1..${MessageRules.MAX_OFFER_FILES} phần tử")
        }
    }

    companion object {
        const val TYPE: String = "offer_chunk"
    }
}

data class Accept(
    val transferId: String,
    val fileIndices: List<Int>? = null,
    val excludedIndices: List<Int>? = null,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndices != null && excludedIndices != null) {
            throw MessageError("không được gửi đồng thời file_indices và excluded_indices")
        }
        if (fileIndices != null) {
            validateIndexList(fileIndices, "file_indices")
        }
        if (excludedIndices != null) {
            validateIndexList(excludedIndices, "excluded_indices")
        }
    }

    companion object {
        const val TYPE: String = "accept"

        private fun validateIndexList(
            indices: List<Int>,
            field: String,
        ) {
            if (indices.isEmpty()) {
                throw MessageError("$field không được rỗng")
            }
            if (indices.size > MessageRules.MAX_OFFER_FILES) {
                throw MessageError("$field vượt quá ${MessageRules.MAX_OFFER_FILES} phần tử")
            }
            var prev = -1
            for (idx in indices) {
                if (idx < 0 || idx >= MessageRules.MAX_OFFER_FILES || idx <= prev) {
                    throw MessageError("$field phải tăng nghiêm ngặt và hợp lệ")
                }
                prev = idx
            }
        }
    }
}

data class Reject(
    val transferId: String,
    val reason: String,
    val needed: Long? = null,
    val available: Long? = null,
    val fileIndex: Int? = null,
    val maxSize: Long? = null,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        MessageRules.validateReason(reason)
        checkOptionalLong(needed, "needed")
        checkOptionalLong(available, "available")
        checkOptionalLong(maxSize, "max_size")
        if (fileIndex != null && fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        when (reason) {
            RejectReason.NO_SPACE.wire -> {
                if (needed == null) throw MessageError("reject{no_space} thiếu trường needed")
                if (available == null) throw MessageError("reject{no_space} thiếu trường available")
            }
            RejectReason.FILE_TOO_LARGE.wire -> {
                if (fileIndex == null) throw MessageError("reject{file_too_large} thiếu trường file_index")
                if (maxSize == null) throw MessageError("reject{file_too_large} thiếu trường max_size")
            }
        }
    }

    private fun checkOptionalLong(
        value: Long?,
        field: String,
    ) {
        if (value != null && value !in 0L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("$field phải trong 0..${MessageRules.MAX_SAFE_INTEGER}")
        }
    }

    companion object {
        const val TYPE: String = "reject"
    }
}

data class Resume(
    val transferId: String,
    val fileIndex: Int,
    val seq: Long,
    val bitfield: String,
    val streams: Int = 1,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
        if (bitfield.length > Bitfield.MAX_BITFIELD_BASE64_LEN) {
            throw MessageError("bitfield dài quá bitfield của file lớn nhất")
        }
        val raw =
            try {
                decodeBase64Strict(bitfield)
            } catch (e: IllegalArgumentException) {
                throw MessageError("bitfield không hợp lệ", e)
            }
        if (raw.size > Bitfield.MAX_BITFIELD_BYTES) {
            throw MessageError("bitfield dài quá bitfield của file lớn nhất")
        }
        if (streams !in 1..MessageRules.MAX_DATA_STREAMS) {
            throw MessageError("streams phải trong 1..${MessageRules.MAX_DATA_STREAMS}")
        }
    }

    companion object {
        const val TYPE: String = "resume"
    }
}

data class Complete(
    val transferId: String,
    val fileIndex: Int,
    val merkleRoot: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        MessageRules.validateHex32(merkleRoot, "merkle_root")
    }

    companion object {
        const val TYPE: String = "complete"
    }
}

data class Verified(
    val transferId: String,
    val fileIndex: Int,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
    }

    companion object {
        const val TYPE: String = "verified"
    }
}

data class Cancel(
    val transferId: String,
    val reason: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        MessageRules.validateReason(reason)
    }

    companion object {
        const val TYPE: String = "cancel"
    }
}

data class DeltaProbe(
    val transferId: String,
    val fileIndex: Int,
    val seq: Long,
    val hashes: List<Pair<Int, String>>,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
        if (hashes.size !in 1..MessageRules.MAX_DELTA_PROBE) {
            throw MessageError("hashes phải có 1..${MessageRules.MAX_DELTA_PROBE} phần tử")
        }
        var previous = -1
        for ((idx, digest) in hashes) {
            if (idx !in 0 until Blocks.MAX_BLOCKS) {
                throw MessageError("index ngoài phạm vi")
            }
            if (idx <= previous) {
                throw MessageError("chỉ số khối trong hashes phải tăng ngặt")
            }
            previous = idx
            MessageRules.validateHex32(digest, "sha256")
        }
    }

    companion object {
        const val TYPE: String = "delta_probe"
    }
}

data class DeltaMatch(
    val transferId: String,
    val fileIndex: Int,
    val seq: Long,
    val matched: List<Int>,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
        MessageRules.validateBlockIndices(matched, "matched", minLen = 0, maxLen = MessageRules.MAX_DELTA_PROBE)
    }

    companion object {
        const val TYPE: String = "delta_match"
    }
}

data class SwarmJoin(
    val originId: String,
    val groupId: String,
    val transferId: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        MessageRules.validateTransferId(transferId)
    }

    companion object {
        const val TYPE: String = "swarm_join"
    }
}

data class SwarmLeave(
    val originId: String,
    val groupId: String,
    val reason: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        MessageRules.validateReason(reason)
    }

    companion object {
        const val TYPE: String = "swarm_leave"
    }
}

data class SwarmHashes(
    val groupId: String,
    val transferId: String,
    val fileIndex: Int,
    val startBlock: Int,
    val hashes: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateTransferId(groupId)
        MessageRules.validateTransferId(transferId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (startBlock !in 0 until Blocks.MAX_BLOCKS) {
            throw MessageError("start_block ngoài phạm vi")
        }
        if (hashes.isEmpty() || hashes.length > MessageRules.MAX_SWARM_HASHES_BASE64_LEN) {
            throw MessageError("hashes có độ dài base64 không hợp lệ")
        }
        val raw =
            try {
                decodeBase64Strict(hashes)
            } catch (e: IllegalArgumentException) {
                throw MessageError("hashes: base64 không hợp lệ", e)
            }
        if (raw.isEmpty() || raw.size % Blocks.DIGEST_SIZE != 0) {
            throw MessageError("hashes phải có độ dài là bội số dương của 32 byte")
        }
        val count = raw.size / Blocks.DIGEST_SIZE
        if (count > MessageRules.MAX_SWARM_HASH_BATCH) {
            throw MessageError("hashes chứa quá ${MessageRules.MAX_SWARM_HASH_BATCH} digest")
        }
        if (startBlock + count > Blocks.MAX_BLOCKS) {
            throw MessageError("start_block + số hash vượt quá MAX_BLOCKS")
        }
    }

    companion object {
        const val TYPE: String = "swarm_hashes"
    }
}

data class SwarmState(
    val originId: String,
    val groupId: String,
    val fileIndex: Int,
    val contiguousEnd: Int,
    val extraBlocks: List<Int> = emptyList(),
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (contiguousEnd !in 0..Blocks.MAX_BLOCKS) {
            throw MessageError("contiguous_end ngoài phạm vi")
        }
        MessageRules.validateBlockIndices(
            extraBlocks,
            "extra_blocks",
            minLen = 0,
            maxLen = MessageRules.MAX_SWARM_BLOCK_LIST,
            minVal = contiguousEnd,
        )
    }

    companion object {
        const val TYPE: String = "swarm_state"
    }
}

data class SwarmHave(
    val originId: String,
    val groupId: String,
    val fileIndex: Int,
    val blocks: List<Int>,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        MessageRules.validateBlockIndices(
            blocks,
            "blocks",
            minLen = 1,
            maxLen = MessageRules.MAX_SWARM_BLOCK_LIST,
        )
    }

    companion object {
        const val TYPE: String = "swarm_have"
    }
}

data class SwarmPull(
    val originId: String,
    val groupId: String,
    val fileIndex: Int,
    val seq: Long,
    val blocks: List<Int>,
    val urgent: Boolean = false,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
        MessageRules.validateBlockIndices(
            blocks,
            "blocks",
            minLen = 1,
            maxLen = MessageRules.MAX_SWARM_BLOCK_LIST,
        )
    }

    companion object {
        const val TYPE: String = "swarm_pull"
    }
}

data class SwarmPullReject(
    val originId: String,
    val groupId: String,
    val fileIndex: Int,
    val seq: Long,
    val blocks: List<Int>,
    val reason: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(originId)
        MessageRules.validateTransferId(groupId)
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw MessageError("file_index phải trong 0..${MessageRules.MAX_OFFER_FILES - 1}")
        }
        if (seq !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("seq phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
        MessageRules.validateBlockIndices(
            blocks,
            "blocks",
            minLen = 1,
            maxLen = MessageRules.MAX_SWARM_BLOCK_LIST,
        )
        MessageRules.validateReason(reason)
    }

    companion object {
        const val TYPE: String = "swarm_pull_reject"
    }
}

data class Clipboard(
    val clipId: String,
    val kind: String,
    val sha256: String,
    val total: Long,
    val index: Long,
    val count: Long,
    val data: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(clipId)
        MessageRules.validateClipKind(kind)
        MessageRules.validateHex32(sha256, "sha256")
        if (total !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("total ngoài phạm vi")
        }
        if (index !in 0L..MessageRules.MAX_SAFE_INTEGER) {
            throw MessageError("index ngoài phạm vi")
        }
        if (count !in 1L..MessageRules.MAX_SAFE_INTEGER || index >= count) {
            throw MessageError("index phải nhỏ hơn count")
        }
        if (data.isEmpty() || MessageRules.hasLoneSurrogate(data)) {
            throw MessageError("data phải khác rỗng và không chứa surrogate lẻ")
        }
        if (kind == ClipKind.PNG.wire) {
            val raw =
                try {
                    decodeBase64Strict(data)
                } catch (e: IllegalArgumentException) {
                    throw MessageError("data không phải base64 chuẩn", e)
                }
            if (raw.isEmpty()) {
                throw MessageError("data phải giải ra ít nhất 1 byte")
            }
        }
    }

    override fun toString(): String =
        "Clipboard(clipId=$clipId, kind=$kind, sha256=$sha256, total=$total, index=$index, count=$count)"

    companion object {
        const val TYPE: String = "clipboard"
    }
}

data class ChatText(
    val msgId: String,
    val text: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(msgId)
        if (text.isEmpty() || MessageRules.hasLoneSurrogate(text)) {
            throw MessageError("text phải khác rỗng và không chứa surrogate lẻ")
        }
        if (text.toByteArray(Charsets.UTF_8).size > MessageRules.MAX_CHAT_TEXT_BYTES) {
            throw MessageError("text vượt quá giới hạn ${MessageRules.MAX_CHAT_TEXT_BYTES} byte UTF-8")
        }
    }

    override fun toString(): String = "ChatText(msgId=$msgId)"

    companion object {
        const val TYPE: String = "chat_text"
    }
}

data class TransferPause(
    val transferId: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(transferId)
    }

    companion object {
        const val TYPE: String = "transfer_pause"
    }
}

data class TransferResume(
    val transferId: String,
) : WireMessage {
    override val type: String = TYPE

    init {
        MessageRules.validateDeviceId(transferId)
    }

    companion object {
        const val TYPE: String = "transfer_resume"
    }
}

/** Bộ phân tích, mã hóa và kiểm tra phân luồng message điều khiển. */
object Messages {
    private val ALLOWED_PAIRING: Set<String> =
        setOf(
            PairRequest.TYPE,
            PairCommit.TYPE,
            PairNonce.TYPE,
            PairReveal.TYPE,
            PairConfirm.TYPE,
            PairAbort.TYPE,
        )

    private val ALLOWED_CONTROL: Set<String> =
        setOf(
            Ping.TYPE,
            Pong.TYPE,
            Offer.TYPE,
            OfferChunk.TYPE,
            Accept.TYPE,
            Reject.TYPE,
            Resume.TYPE,
            Complete.TYPE,
            Verified.TYPE,
            Cancel.TYPE,
            DeltaProbe.TYPE,
            DeltaMatch.TYPE,
            SwarmJoin.TYPE,
            SwarmLeave.TYPE,
            SwarmHashes.TYPE,
            SwarmState.TYPE,
            SwarmHave.TYPE,
            SwarmPull.TYPE,
            SwarmPullReject.TYPE,
            Clipboard.TYPE,
            ChatText.TYPE,
            TransferPause.TYPE,
            TransferResume.TYPE,
        )

    fun parseMessage(obj: JsonObject): WireMessage {
        val typeEl = obj["type"] ?: throw MessageError("message thiếu trường type")
        val msgType = MessageRules.requireString(typeEl, "type")
        val parser = PARSERS[msgType] ?: throw UnknownMessageType("loại message chưa biết: '$msgType'")
        return parser(obj)
    }

    fun toJsonObject(msg: WireMessage): JsonObject =
        buildJsonObject {
            put("type", msg.type)
            appendMessageFields(msg)
        }

    fun encodeWire(msg: WireMessage): ByteArray = Framing.encodeMessage(toJsonObject(msg))

    fun allowedTypes(kind: ConnectionKind): Set<String> =
        when (kind) {
            ConnectionKind.PAIRING -> ALLOWED_PAIRING
            ConnectionKind.CONTROL -> ALLOWED_CONTROL
            ConnectionKind.DATA -> emptySet()
        }

    fun openingKind(
        msg: WireMessage,
        hasClientCert: Boolean,
    ): ConnectionKind {
        return when {
            msg is PairRequest && !hasClientCert -> ConnectionKind.PAIRING
            msg is ControlOpen && hasClientCert -> ConnectionKind.CONTROL
            (msg is DataOpen || msg is DataStreamOpen || msg is SwarmDataOpen) && hasClientCert -> ConnectionKind.DATA
            else -> {
                val certNote = if (hasClientCert) "có" else "không có"
                val kindMsg = "${msg.type} không mở được kết nối khi client $certNote chứng chỉ"
                throw WrongConnectionKind(kindMsg)
            }
        }
    }

    fun checkMessageKind(
        kind: ConnectionKind,
        msg: WireMessage,
    ) {
        if (msg.type !in allowedTypes(kind)) {
            throw WrongConnectionKind("${msg.type} không hợp lệ trên kết nối ${kind.wire}")
        }
    }

    private val PARSERS: Map<String, (JsonObject) -> WireMessage> =
        mapOf(
            Hello.TYPE to ::parseHello,
            PairRequest.TYPE to { obj ->
                PairRequest(reqString(obj, "cert", PairRequest.TYPE))
            },
            PairCommit.TYPE to { obj ->
                PairCommit(reqString(obj, "commitment", PairCommit.TYPE))
            },
            PairNonce.TYPE to { obj ->
                PairNonce(
                    nonce = reqString(obj, "nonce", PairNonce.TYPE),
                    signature = reqString(obj, "signature", PairNonce.TYPE),
                )
            },
            PairReveal.TYPE to { obj ->
                PairReveal(reqString(obj, "nonce", PairReveal.TYPE))
            },
            PairConfirm.TYPE to { _ -> PairConfirm },
            PairAbort.TYPE to { obj ->
                PairAbort(reqString(obj, "reason", PairAbort.TYPE))
            },
            ControlOpen.TYPE to { _ -> ControlOpen },
            Ping.TYPE to { obj ->
                Ping(reqLong(obj, "t", Ping.TYPE, 0L, MessageRules.MAX_SAFE_INTEGER))
            },
            Pong.TYPE to { obj ->
                Pong(reqLong(obj, "t", Pong.TYPE, 0L, MessageRules.MAX_SAFE_INTEGER))
            },
            DataOpen.TYPE to { obj ->
                DataOpen(
                    transferId = reqString(obj, "transfer_id", DataOpen.TYPE),
                    fileIndex = reqInt(obj, "file_index", DataOpen.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                    resumeSeq = reqLong(obj, "resume_seq", DataOpen.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                )
            },
            DataStreamOpen.TYPE to { obj ->
                DataStreamOpen(
                    transferId = reqString(obj, "transfer_id", DataStreamOpen.TYPE),
                    streamId = reqInt(obj, "stream_id", DataStreamOpen.TYPE, 0, MessageRules.MAX_DATA_STREAMS - 1),
                    seq = reqLong(obj, "seq", DataStreamOpen.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                )
            },
            SwarmDataOpen.TYPE to { obj ->
                SwarmDataOpen(
                    originId = reqString(obj, "origin_id", SwarmDataOpen.TYPE),
                    groupId = reqString(obj, "group_id", SwarmDataOpen.TYPE),
                    pullerId = reqString(obj, "puller_id", SwarmDataOpen.TYPE),
                    seq = reqLong(obj, "seq", SwarmDataOpen.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                )
            },
            Offer.TYPE to ::parseOffer,
            OfferChunk.TYPE to ::parseOfferChunk,
            Accept.TYPE to { obj ->
                val parseIndices: (String) -> List<Int>? = { field ->
                    val el = MessageRules.optionalField(obj, field, Accept.TYPE)
                    if (el == null) {
                        null
                    } else {
                        val arr = el as? JsonArray ?: throw MessageError("$field phải là mảng số nguyên")
                        arr.map { item ->
                            MessageRules.requireIntInRange(
                                item,
                                field,
                                0L,
                                (MessageRules.MAX_OFFER_FILES - 1).toLong(),
                            ).toInt()
                        }
                    }
                }
                Accept(
                    reqString(obj, "transfer_id", Accept.TYPE),
                    parseIndices("file_indices"),
                    parseIndices("excluded_indices"),
                )
            },
            Reject.TYPE to ::parseReject,
            Resume.TYPE to { obj ->
                val streamsEl = MessageRules.optionalField(obj, "streams", Resume.TYPE)
                val streams =
                    if (streamsEl == null) {
                        1
                    } else {
                        MessageRules.requireIntInRange(
                            streamsEl,
                            "streams",
                            1L,
                            MessageRules.MAX_DATA_STREAMS.toLong(),
                        ).toInt()
                    }
                Resume(
                    transferId = reqString(obj, "transfer_id", Resume.TYPE),
                    fileIndex = reqInt(obj, "file_index", Resume.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                    seq = reqLong(obj, "seq", Resume.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                    bitfield = reqString(obj, "bitfield", Resume.TYPE),
                    streams = streams,
                )
            },
            Complete.TYPE to { obj ->
                Complete(
                    transferId = reqString(obj, "transfer_id", Complete.TYPE),
                    fileIndex = reqInt(obj, "file_index", Complete.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                    merkleRoot = reqString(obj, "merkle_root", Complete.TYPE),
                )
            },
            Verified.TYPE to { obj ->
                Verified(
                    transferId = reqString(obj, "transfer_id", Verified.TYPE),
                    fileIndex = reqInt(obj, "file_index", Verified.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                )
            },
            Cancel.TYPE to { obj ->
                Cancel(
                    transferId = reqString(obj, "transfer_id", Cancel.TYPE),
                    reason = reqString(obj, "reason", Cancel.TYPE),
                )
            },
            DeltaProbe.TYPE to ::parseDeltaProbe,
            DeltaMatch.TYPE to ::parseDeltaMatch,
            SwarmJoin.TYPE to { obj ->
                SwarmJoin(
                    originId = reqString(obj, "origin_id", SwarmJoin.TYPE),
                    groupId = reqString(obj, "group_id", SwarmJoin.TYPE),
                    transferId = reqString(obj, "transfer_id", SwarmJoin.TYPE),
                )
            },
            SwarmLeave.TYPE to { obj ->
                SwarmLeave(
                    originId = reqString(obj, "origin_id", SwarmLeave.TYPE),
                    groupId = reqString(obj, "group_id", SwarmLeave.TYPE),
                    reason = reqString(obj, "reason", SwarmLeave.TYPE),
                )
            },
            SwarmHashes.TYPE to { obj ->
                SwarmHashes(
                    groupId = reqString(obj, "group_id", SwarmHashes.TYPE),
                    transferId = reqString(obj, "transfer_id", SwarmHashes.TYPE),
                    fileIndex = reqInt(obj, "file_index", SwarmHashes.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                    startBlock = reqInt(obj, "start_block", SwarmHashes.TYPE, 0, Blocks.MAX_BLOCKS - 1),
                    hashes = reqString(obj, "hashes", SwarmHashes.TYPE),
                )
            },
            SwarmState.TYPE to ::parseSwarmState,
            SwarmHave.TYPE to { obj ->
                SwarmHave(
                    originId = reqString(obj, "origin_id", SwarmHave.TYPE),
                    groupId = reqString(obj, "group_id", SwarmHave.TYPE),
                    fileIndex = reqInt(obj, "file_index", SwarmHave.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                    blocks = reqIntList(obj, "blocks", SwarmHave.TYPE),
                )
            },
            SwarmPull.TYPE to ::parseSwarmPull,
            SwarmPullReject.TYPE to { obj ->
                SwarmPullReject(
                    originId = reqString(obj, "origin_id", SwarmPullReject.TYPE),
                    groupId = reqString(obj, "group_id", SwarmPullReject.TYPE),
                    fileIndex = reqInt(obj, "file_index", SwarmPullReject.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
                    seq = reqLong(obj, "seq", SwarmPullReject.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                    blocks = reqIntList(obj, "blocks", SwarmPullReject.TYPE),
                    reason = reqString(obj, "reason", SwarmPullReject.TYPE),
                )
            },
            Clipboard.TYPE to { obj ->
                Clipboard(
                    clipId = reqString(obj, "clip_id", Clipboard.TYPE),
                    kind = reqString(obj, "kind", Clipboard.TYPE),
                    sha256 = reqString(obj, "sha256", Clipboard.TYPE),
                    total = reqLong(obj, "total", Clipboard.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                    index = reqLong(obj, "index", Clipboard.TYPE, 0L, MessageRules.MAX_SAFE_INTEGER),
                    count = reqLong(obj, "count", Clipboard.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
                    data = reqString(obj, "data", Clipboard.TYPE),
                )
            },
            ChatText.TYPE to { obj ->
                ChatText(
                    msgId = reqString(obj, "msg_id", ChatText.TYPE),
                    text = reqString(obj, "text", ChatText.TYPE),
                )
            },
            TransferPause.TYPE to { obj ->
                TransferPause(transferId = reqString(obj, "transfer_id", TransferPause.TYPE))
            },
            TransferResume.TYPE to { obj ->
                TransferResume(transferId = reqString(obj, "transfer_id", TransferResume.TYPE))
            },
        )

    private fun parseHello(obj: JsonObject): Hello {
        val capsEl = MessageRules.optionalField(obj, "capabilities", Hello.TYPE)
        val caps =
            if (capsEl == null) {
                emptyList()
            } else {
                MessageRules.requireArray(capsEl, "capabilities").map { item ->
                    MessageRules.requireString(item, "capabilities[]")
                }
            }
        return Hello(
            protocol = reqInt(obj, "protocol", Hello.TYPE, 1, Int.MAX_VALUE),
            deviceId = reqString(obj, "device_id", Hello.TYPE),
            name = reqString(obj, "name", Hello.TYPE),
            appVersion = reqString(obj, "app_version", Hello.TYPE),
            os = reqString(obj, "os", Hello.TYPE),
            capabilities = caps,
        )
    }

    private fun parseOffer(obj: JsonObject): Offer {
        val filesArr =
            MessageRules.requireArray(
                MessageRules.requireNonNullField(obj, "files", Offer.TYPE),
                "files",
            )
        val entries = filesArr.map { parseFileEntry(it) }
        val deltaEl = MessageRules.optionalField(obj, "delta", Offer.TYPE)
        val delta = if (deltaEl == null) false else MessageRules.requireBoolean(deltaEl, "delta")
        val swarmEl = MessageRules.optionalField(obj, "swarm", Offer.TYPE)
        val swarm = if (swarmEl == null) null else parseSwarmOffer(swarmEl)
        val totalFilesEl = MessageRules.optionalField(obj, "total_files", Offer.TYPE)
        val totalFiles =
            totalFilesEl?.let {
                MessageRules.requireIntInRange(it, "total_files", 1L, MessageRules.MAX_OFFER_FILES.toLong()).toInt()
            }
        val manifestChunksEl = MessageRules.optionalField(obj, "manifest_chunks", Offer.TYPE)
        val manifestChunks =
            manifestChunksEl?.let {
                MessageRules.requireIntInRange(
                    it,
                    "manifest_chunks",
                    1L,
                    MessageRules.MAX_OFFER_CHUNKS.toLong(),
                ).toInt()
            }
        return Offer(
            transferId = reqString(obj, "transfer_id", Offer.TYPE),
            blockSize = reqInt(obj, "block_size", Offer.TYPE, 1, Int.MAX_VALUE),
            files = entries,
            delta = delta,
            swarm = swarm,
            totalFiles = totalFiles,
            manifestChunks = manifestChunks,
        )
    }

    private fun parseOfferChunk(obj: JsonObject): OfferChunk {
        val filesArr =
            MessageRules.requireArray(
                MessageRules.requireNonNullField(obj, "files", OfferChunk.TYPE),
                "files",
            )
        return OfferChunk(
            transferId = reqString(obj, "transfer_id", OfferChunk.TYPE),
            chunkIndex = reqInt(obj, "chunk_index", OfferChunk.TYPE, 0, MessageRules.MAX_OFFER_CHUNKS - 1),
            files = filesArr.map { parseFileEntry(it) },
        )
    }

    private fun parseFileEntry(el: JsonElement): FileEntry {
        val obj = MessageRules.requireObject(el, "files[]")
        val nameEl = MessageRules.requireNonNullField(obj, "name", "files[]")
        val sizeEl = MessageRules.requireNonNullField(obj, "size", "files[]")
        val mtimeEl = MessageRules.requireNonNullField(obj, "mtime", "files[]")
        val relPathEl = obj["rel_path"]
        if (relPathEl is JsonNull) throw MessageError("rel_path phải là chuỗi")
        val isDirEl = obj["is_dir"]
        if (isDirEl is JsonNull) throw MessageError("is_dir phải là bool")
        return FileEntry(
            name = MessageRules.requireString(nameEl, "name"),
            size = MessageRules.requireIntInRange(sizeEl, "size", 0L, Blocks.MAX_FILE_SIZE),
            mtime = MessageRules.requireIntInRange(mtimeEl, "mtime", 0L, MessageRules.MAX_SAFE_INTEGER),
            relPath = if (relPathEl == null) "" else MessageRules.requireString(relPathEl, "rel_path"),
            isDir = if (isDirEl == null) false else MessageRules.requireBoolean(isDirEl, "is_dir"),
        )
    }

    private fun parseSwarmOffer(el: JsonElement): SwarmOffer {
        val obj = MessageRules.requireObject(el, "swarm")
        val groupId = reqString(obj, "group_id", "swarm")
        val peersArr = MessageRules.requireArray(MessageRules.requireNonNullField(obj, "peers", "swarm"), "peers")
        val peers = peersArr.map { MessageRules.requireString(it, "swarm.peers[]") }
        return SwarmOffer(groupId = groupId, peers = peers)
    }

    private fun parseReject(obj: JsonObject): Reject {
        val neededEl = MessageRules.optionalField(obj, "needed", Reject.TYPE)
        val availableEl = MessageRules.optionalField(obj, "available", Reject.TYPE)
        val fileIndexEl = MessageRules.optionalField(obj, "file_index", Reject.TYPE)
        val maxSizeEl = MessageRules.optionalField(obj, "max_size", Reject.TYPE)
        return Reject(
            transferId = reqString(obj, "transfer_id", Reject.TYPE),
            reason = reqString(obj, "reason", Reject.TYPE),
            needed =
                neededEl?.let { MessageRules.requireIntInRange(it, "needed", 0L, MessageRules.MAX_SAFE_INTEGER) },
            available =
                availableEl?.let { MessageRules.requireIntInRange(it, "available", 0L, MessageRules.MAX_SAFE_INTEGER) },
            fileIndex =
                fileIndexEl?.let {
                    MessageRules.requireIntInRange(it, "file_index", 0L, (MessageRules.MAX_OFFER_FILES - 1).toLong())
                        .toInt()
                },
            maxSize =
                maxSizeEl?.let { MessageRules.requireIntInRange(it, "max_size", 0L, MessageRules.MAX_SAFE_INTEGER) },
        )
    }

    private fun parseDeltaProbe(obj: JsonObject): DeltaProbe {
        val hashesArr =
            MessageRules.requireArray(
                MessageRules.requireNonNullField(obj, "hashes", DeltaProbe.TYPE),
                "hashes",
            )
        val parsed =
            hashesArr.map { pairEl ->
                val pairArr = MessageRules.requireArray(pairEl, "hashes[]")
                if (pairArr.size != 2) {
                    throw MessageError("mỗi phần tử của hashes phải là cặp [index, sha256]")
                }
                val idx =
                    MessageRules.requireIntInRange(pairArr[0], "index", 0L, (Blocks.MAX_BLOCKS - 1).toLong()).toInt()
                val digest = MessageRules.requireString(pairArr[1], "sha256")
                idx to digest
            }
        return DeltaProbe(
            transferId = reqString(obj, "transfer_id", DeltaProbe.TYPE),
            fileIndex = reqInt(obj, "file_index", DeltaProbe.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
            seq = reqLong(obj, "seq", DeltaProbe.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
            hashes = parsed,
        )
    }

    private fun parseDeltaMatch(obj: JsonObject): DeltaMatch =
        DeltaMatch(
            transferId = reqString(obj, "transfer_id", DeltaMatch.TYPE),
            fileIndex = reqInt(obj, "file_index", DeltaMatch.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
            seq = reqLong(obj, "seq", DeltaMatch.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
            matched = reqIntList(obj, "matched", DeltaMatch.TYPE),
        )

    private fun parseSwarmState(obj: JsonObject): SwarmState {
        val extraEl = MessageRules.optionalField(obj, "extra_blocks", SwarmState.TYPE)
        val extra =
            if (extraEl == null) {
                emptyList()
            } else {
                MessageRules.requireArray(extraEl, "extra_blocks").map {
                    MessageRules.requireIntInRange(it, "extra_blocks[]", 0L, Blocks.MAX_BLOCKS.toLong()).toInt()
                }
            }
        return SwarmState(
            originId = reqString(obj, "origin_id", SwarmState.TYPE),
            groupId = reqString(obj, "group_id", SwarmState.TYPE),
            fileIndex = reqInt(obj, "file_index", SwarmState.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
            contiguousEnd = reqInt(obj, "contiguous_end", SwarmState.TYPE, 0, Blocks.MAX_BLOCKS),
            extraBlocks = extra,
        )
    }

    private fun parseSwarmPull(obj: JsonObject): SwarmPull {
        val urgentEl = MessageRules.optionalField(obj, "urgent", SwarmPull.TYPE)
        val urgent = if (urgentEl == null) false else MessageRules.requireBoolean(urgentEl, "urgent")
        return SwarmPull(
            originId = reqString(obj, "origin_id", SwarmPull.TYPE),
            groupId = reqString(obj, "group_id", SwarmPull.TYPE),
            fileIndex = reqInt(obj, "file_index", SwarmPull.TYPE, 0, MessageRules.MAX_OFFER_FILES - 1),
            seq = reqLong(obj, "seq", SwarmPull.TYPE, 1L, MessageRules.MAX_SAFE_INTEGER),
            blocks = reqIntList(obj, "blocks", SwarmPull.TYPE),
            urgent = urgent,
        )
    }

    private fun reqString(
        obj: JsonObject,
        key: String,
        msgType: String,
    ): String {
        return MessageRules.requireString(MessageRules.requireNonNullField(obj, key, msgType), key)
    }

    private fun reqLong(
        obj: JsonObject,
        key: String,
        msgType: String,
        lo: Long,
        hi: Long,
    ): Long {
        return MessageRules.requireIntInRange(MessageRules.requireNonNullField(obj, key, msgType), key, lo, hi)
    }

    private fun reqInt(
        obj: JsonObject,
        key: String,
        msgType: String,
        lo: Int,
        hi: Int,
    ): Int {
        return reqLong(obj, key, msgType, lo.toLong(), hi.toLong()).toInt()
    }

    private fun reqIntList(
        obj: JsonObject,
        key: String,
        msgType: String,
    ): List<Int> {
        val arr = MessageRules.requireArray(MessageRules.requireNonNullField(obj, key, msgType), key)
        return arr.map {
            MessageRules.requireIntInRange(it, key, 0L, (Blocks.MAX_BLOCKS - 1).toLong()).toInt()
        }
    }

    private fun JsonObjectBuilder.appendMessageFields(msg: WireMessage) {
        when (msg) {
            is Hello, is PairRequest, is PairCommit, is PairNonce, is PairReveal, PairConfirm, is PairAbort,
            ControlOpen, is Ping, is Pong, is Clipboard, is ChatText,
            -> appendSessionOrChatFields(msg)
            is DataOpen, is DataStreamOpen, is DeltaProbe, is DeltaMatch,
            -> appendDataOrDeltaFields(msg)
            is Offer, is OfferChunk, is Accept, is Reject, is Resume, is Complete,
            is Verified, is Cancel, is TransferPause, is TransferResume,
            -> appendTransferFields(msg)
            is SwarmDataOpen, is SwarmJoin, is SwarmLeave, is SwarmHashes, is SwarmState, is SwarmHave,
            is SwarmPull, is SwarmPullReject,
            -> appendSwarmFields(msg)
        }
    }
}

private fun JsonObjectBuilder.appendSessionOrChatFields(msg: WireMessage) {
    when (msg) {
        is Hello -> appendHello(msg)
        is PairRequest -> put("cert", msg.cert)
        is PairCommit -> put("commitment", msg.commitment)
        is PairNonce -> {
            put("nonce", msg.nonce)
            put("signature", msg.signature)
        }
        is PairReveal -> put("nonce", msg.nonce)
        is PairAbort -> put("reason", msg.reason)
        is Ping -> put("t", msg.t)
        is Pong -> put("t", msg.t)
        is Clipboard -> appendClipboard(msg)
        is ChatText -> {
            put("msg_id", msg.msgId)
            put("text", msg.text)
        }
        else -> Unit
    }
}

private fun JsonObjectBuilder.appendDataOrDeltaFields(msg: WireMessage) {
    when (msg) {
        is DataOpen -> {
            put("transfer_id", msg.transferId)
            put("file_index", msg.fileIndex)
            put("resume_seq", msg.resumeSeq)
        }
        is DataStreamOpen -> {
            put("transfer_id", msg.transferId)
            put("stream_id", msg.streamId)
            put("seq", msg.seq)
        }
        is DeltaProbe -> appendDeltaProbe(msg)
        is DeltaMatch -> appendDeltaMatch(msg)
        else -> Unit
    }
}

private fun JsonObjectBuilder.appendTransferFields(msg: WireMessage) {
    when (msg) {
        is Offer -> appendOffer(msg)
        is OfferChunk -> appendOfferChunk(msg)
        is Accept -> appendAccept(msg)
        is Reject -> appendReject(msg)
        is Resume -> appendResume(msg)
        is Complete -> {
            put("transfer_id", msg.transferId)
            put("file_index", msg.fileIndex)
            put("merkle_root", msg.merkleRoot)
        }
        is Verified -> {
            put("transfer_id", msg.transferId)
            put("file_index", msg.fileIndex)
        }
        is Cancel -> {
            put("transfer_id", msg.transferId)
            put("reason", msg.reason)
        }
        is TransferPause -> put("transfer_id", msg.transferId)
        is TransferResume -> put("transfer_id", msg.transferId)
        else -> Unit
    }
}

private fun JsonObjectBuilder.appendOfferChunk(msg: OfferChunk) {
    put("transfer_id", msg.transferId)
    put("chunk_index", msg.chunkIndex)
    put("files", buildJsonArray { msg.files.forEach { add(it.toJsonObject()) } })
}

private fun JsonObjectBuilder.appendAccept(msg: Accept) {
    put("transfer_id", msg.transferId)
    msg.fileIndices?.let { indices ->
        put("file_indices", JsonArray(indices.map { JsonPrimitive(it) }))
    }
    msg.excludedIndices?.let { indices ->
        put("excluded_indices", JsonArray(indices.map { JsonPrimitive(it) }))
    }
}

private fun JsonObjectBuilder.appendResume(msg: Resume) {
    put("transfer_id", msg.transferId)
    put("file_index", msg.fileIndex)
    put("seq", msg.seq)
    put("bitfield", msg.bitfield)
    if (msg.streams > 1) {
        put("streams", msg.streams)
    }
}

private fun JsonObjectBuilder.appendSwarmFields(msg: WireMessage) {
    when (msg) {
        is SwarmDataOpen -> {
            put("origin_id", msg.originId)
            put("group_id", msg.groupId)
            put("puller_id", msg.pullerId)
            put("seq", msg.seq)
        }
        is SwarmJoin -> {
            put("origin_id", msg.originId)
            put("group_id", msg.groupId)
            put("transfer_id", msg.transferId)
        }
        is SwarmLeave -> {
            put("origin_id", msg.originId)
            put("group_id", msg.groupId)
            put("reason", msg.reason)
        }
        is SwarmHashes -> {
            put("group_id", msg.groupId)
            put("transfer_id", msg.transferId)
            put("file_index", msg.fileIndex)
            put("start_block", msg.startBlock)
            put("hashes", msg.hashes)
        }
        is SwarmState -> appendSwarmState(msg)
        is SwarmHave -> appendSwarmHave(msg)
        is SwarmPull -> appendSwarmPull(msg)
        is SwarmPullReject -> appendSwarmPullReject(msg)
        else -> Unit
    }
}

private fun JsonObjectBuilder.appendHello(msg: Hello) {
    put("protocol", msg.protocol)
    put("device_id", msg.deviceId)
    put("name", msg.name)
    put("app_version", msg.appVersion)
    put("os", msg.os)
    if (msg.capabilities.isNotEmpty()) {
        put("capabilities", buildJsonArray { msg.capabilities.forEach { add(JsonPrimitive(it)) } })
    }
}

private fun JsonObjectBuilder.appendOffer(msg: Offer) {
    put("transfer_id", msg.transferId)
    put("block_size", msg.blockSize)
    put("files", buildJsonArray { msg.files.forEach { add(it.toJsonObject()) } })
    if (msg.delta) {
        put("delta", true)
    }
    msg.swarm?.let { put("swarm", it.toJsonObject()) }
    msg.totalFiles?.let { put("total_files", it) }
    msg.manifestChunks?.let { put("manifest_chunks", it) }
}

private fun JsonObjectBuilder.appendReject(msg: Reject) {
    put("transfer_id", msg.transferId)
    put("reason", msg.reason)
    msg.needed?.let { put("needed", it) }
    msg.available?.let { put("available", it) }
    msg.fileIndex?.let { put("file_index", it) }
    msg.maxSize?.let { put("max_size", it) }
}

private fun JsonObjectBuilder.appendDeltaProbe(msg: DeltaProbe) {
    put("transfer_id", msg.transferId)
    put("file_index", msg.fileIndex)
    put("seq", msg.seq)
    val arr: JsonArray =
        buildJsonArray {
            msg.hashes.forEach { (idx, digest) ->
                add(
                    buildJsonArray {
                        add(JsonPrimitive(idx))
                        add(JsonPrimitive(digest))
                    },
                )
            }
        }
    put("hashes", arr)
}

private fun JsonObjectBuilder.appendDeltaMatch(msg: DeltaMatch) {
    put("transfer_id", msg.transferId)
    put("file_index", msg.fileIndex)
    put("seq", msg.seq)
    put("matched", buildJsonArray { msg.matched.forEach { add(JsonPrimitive(it)) } })
}

private fun JsonObjectBuilder.appendSwarmState(msg: SwarmState) {
    put("origin_id", msg.originId)
    put("group_id", msg.groupId)
    put("file_index", msg.fileIndex)
    put("contiguous_end", msg.contiguousEnd)
    if (msg.extraBlocks.isNotEmpty()) {
        put("extra_blocks", buildJsonArray { msg.extraBlocks.forEach { add(JsonPrimitive(it)) } })
    }
}

private fun JsonObjectBuilder.appendSwarmHave(msg: SwarmHave) {
    put("origin_id", msg.originId)
    put("group_id", msg.groupId)
    put("file_index", msg.fileIndex)
    put("blocks", buildJsonArray { msg.blocks.forEach { add(JsonPrimitive(it)) } })
}

private fun JsonObjectBuilder.appendSwarmPull(msg: SwarmPull) {
    put("origin_id", msg.originId)
    put("group_id", msg.groupId)
    put("file_index", msg.fileIndex)
    put("seq", msg.seq)
    put("blocks", buildJsonArray { msg.blocks.forEach { add(JsonPrimitive(it)) } })
    if (msg.urgent) {
        put("urgent", true)
    }
}

private fun JsonObjectBuilder.appendSwarmPullReject(msg: SwarmPullReject) {
    put("origin_id", msg.originId)
    put("group_id", msg.groupId)
    put("file_index", msg.fileIndex)
    put("seq", msg.seq)
    put("blocks", buildJsonArray { msg.blocks.forEach { add(JsonPrimitive(it)) } })
    put("reason", msg.reason)
}

private fun JsonObjectBuilder.appendClipboard(msg: Clipboard) {
    put("clip_id", msg.clipId)
    put("kind", msg.kind)
    put("sha256", msg.sha256)
    put("total", msg.total)
    put("index", msg.index)
    put("count", msg.count)
    put("data", msg.data)
}
