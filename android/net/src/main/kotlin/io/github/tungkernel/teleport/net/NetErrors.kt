package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.trust.PeerCert

/** Lỗi mở kết nối thất bại ở tầng mạng. */
sealed class ConnectError(
    message: String,
    val address: String? = null,
    cause: Throwable? = null,
) : Exception(message, cause)

/** Lỗi TCP/TLS, hết hạn chờ, hoặc máy kia không nói giao thức ZCL Teleport. */
class Unreachable(
    message: String,
    address: String? = null,
    cause: Throwable? = null,
) : ConnectError(message, address, cause)

/** Bắt tay TLS xong nhưng bị từ chối trước `hello` (EOF, SSL error hoặc reset). */
class Rejected(
    message: String,
    address: String? = null,
    cause: Throwable? = null,
) : ConnectError(message, address, cause)

/** Chứng chỉ server sai khác chứng chỉ đã lưu, không hợp lệ, hoặc CN lệch `hello.device_id`. */
class IdentityMismatch(
    message: String,
    address: String? = null,
    val actualFingerprint: String? = null,
    cause: Throwable? = null,
) : ConnectError(message, address, cause)

/** `hello.protocol` của máy kia khác phiên bản giao thức hỗ trợ. */
class VersionMismatch(
    message: String,
    address: String? = null,
    val peerProtocol: Int,
) : ConnectError(message, address)

/** Kết nối đã mở bị đứt hoặc đã đóng. */
open class ConnectionLostError(
    message: String,
    cause: Throwable? = null,
) : Exception(message, cause)

/** Kết nối dữ liệu quá hạn không nhận được byte nào. */
class IdleTimeout(
    message: String,
    cause: Throwable? = null,
) : ConnectionLostError(message, cause)

/** Lý do kênh điều khiển kết thúc. */
enum class CloseReason {
    PEER_CLOSED,
    KEEPALIVE,
    CONNECTION_LOST,
    PROTOCOL_ERROR,
    LOCAL,
}

/** Thông tin thiết bị đầu kia sau khi trao đổi `hello` thành công. */
data class PeerInfo(
    val address: String,
    val port: Int,
    val hello: Hello,
    val cert: PeerCert?,
) {
    val fingerprint: String?
        get() = cert?.fingerprint
}

/** Chọn lỗi đáng báo nhất khi mọi địa chỉ đều thất bại: IdentityMismatch > Rejected > VersionMismatch > Unreachable. */
fun mostRelevantError(errors: Iterable<ConnectError>): ConnectError {
    var best: ConnectError? = null
    var bestRank = Int.MAX_VALUE
    for (err in errors) {
        val rank =
            when (err) {
                is IdentityMismatch -> RANK_IDENTITY
                is Rejected -> RANK_REJECTED
                is VersionMismatch -> RANK_VERSION
                is Unreachable -> RANK_UNREACHABLE
            }
        if (best == null || rank < bestRank) {
            best = err
            bestRank = rank
        }
    }
    return requireNotNull(best) { "cần ít nhất một ConnectError" }
}

private const val RANK_IDENTITY = 0
private const val RANK_REJECTED = 1
private const val RANK_VERSION = 2
private const val RANK_UNREACHABLE = 3
