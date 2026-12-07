package io.github.tungkernel.teleport.core

import java.security.MessageDigest

/** Tính Merkle root SHA-256 dạng luồng với bộ nhớ O(log2 N). */
object Merkle {
    const val LEAF_SIZE: Int = 32

    val EMPTY_ROOT: ByteArray = sha256(ByteArray(0))

    /** Tính trực tiếp Merkle root từ mảng byte nối liền các lá 32 byte. */
    fun merkleRoot(leaves: ByteArray): ByteArray {
        require(leaves.size % LEAF_SIZE == 0) { "độ dài leaves phải là bội của $LEAF_SIZE" }
        if (leaves.isEmpty()) {
            return EMPTY_ROOT.copyOf()
        }
        val stream = MerkleStream()
        stream.update(leaves)
        return stream.root()
    }

    internal fun sha256(data: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(data)

    internal fun hashPair(
        left: ByteArray,
        right: ByteArray,
    ): ByteArray {
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update(left)
        digest.update(right)
        return digest.digest()
    }
}

/** Bộ tính Merkle root dạng luồng chỉ giữ tối đa O(log2 N) nút trung gian trong ngăn xếp. */
class MerkleStream {
    private val stack = ArrayList<Pair<Int, ByteArray>>()

    var count: Int = 0
        private set

    val stackDepth: Int
        get() = stack.size

    /** Nạp một lá 32 byte vào luồng. */
    fun feed(leaf: ByteArray) {
        require(leaf.size == Merkle.LEAF_SIZE) { "độ dài leaf phải đúng ${Merkle.LEAF_SIZE} byte" }
        var node = leaf.copyOf()
        var level = 0
        while (stack.isNotEmpty() && stack.last().first == level) {
            val left = stack.removeAt(stack.lastIndex).second
            node = Merkle.hashPair(left, node)
            level += 1
        }
        stack.add(level to node)
        count += 1
    }

    /** Nạp liên tiếp 0 hoặc nhiều lá (bội của 32 byte). */
    fun update(leaves: ByteArray) {
        require(leaves.size % Merkle.LEAF_SIZE == 0) {
            "độ dài leaves phải là bội của ${Merkle.LEAF_SIZE}"
        }
        var offset = 0
        while (offset < leaves.size) {
            feed(leaves.copyOfRange(offset, offset + Merkle.LEAF_SIZE))
            offset += Merkle.LEAF_SIZE
        }
    }

    /** Tính Merkle root hiện tại mà không làm thay đổi trạng thái ngăn xếp. */
    fun root(): ByteArray {
        if (stack.isEmpty()) {
            return Merkle.EMPTY_ROOT.copyOf()
        }
        var acc = stack.last().second.copyOf()
        for (i in stack.size - 2 downTo 0) {
            acc = Merkle.hashPair(stack[i].second, acc)
        }
        return acc
    }
}
