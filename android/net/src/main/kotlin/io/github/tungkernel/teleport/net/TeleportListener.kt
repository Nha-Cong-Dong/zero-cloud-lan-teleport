package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.AdmissionGate
import io.github.tungkernel.teleport.core.AdmitResult
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.Framing
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.Messages
import io.github.tungkernel.teleport.core.Ticket
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import java.io.IOException
import java.net.BindException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.ConcurrentHashMap
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket

/**
 * Cổng lắng nghe một cổng (mặc định 47474): tiếp nhận ghép đôi, điều khiển và dữ liệu.
 *
 * Khi danh sách tin cậy thay đổi (`updateTrusted` hoặc `revokeDevice`), `SSLContext`
 * được dựng lại đồng bộ ngay lập tức và kết nối đang chạy của thiết bị bị thu hồi
 * bị cắt tức thì (`abort`).
 */
class TeleportListener(
    private val identity: Identity,
    private val keyWrapper: PrivateKeyWrapper,
    hello: Hello,
    initialTrusted: Collection<PeerCert>,
    private val isTrusted: (String) -> Boolean,
    private val allowAnonymous: ((String) -> Boolean)? = null,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val openingTimeoutMs: Int = DEFAULT_OPENING_TIMEOUT_MS,
    private val onConnection: suspend (TeleportConnection) -> Unit,
) {
    init {
        require(hello.deviceId == identity.deviceId) {
            "hello.device_id phải trùng identity.deviceId"
        }
    }

    @Volatile
    private var helloFrame: ByteArray = Messages.encodeWire(hello)
    private val stateLock = Any()
    private val gateLock = Any()
    private val admissionGate = AdmissionGate()
    private val activeConnections = LinkedHashSet<TeleportConnection>()
    private val controlHandles = ConcurrentHashMap<TeleportConnection, Long>()

    private var trustedByFp: Map<String, PeerCert> = initialTrusted.associateBy { it.fingerprint }
    private var currentContext: SSLContext = TlsConfig.serverContext(identity, keyWrapper, initialTrusted)
    private var serverSocket: ServerSocket? = null
    private var acceptScope: CoroutineScope? = null
    private var started = false

    @Volatile
    private var closed = false

    /** Mở cổng lắng nghe TCP/TLS và trả về cổng thật đã bind. */
    fun start(
        host: String = DEFAULT_HOST,
        port: Int = DEFAULT_PORT,
    ): Int {
        val bindAddr = parseStrictIpv4(host, "host")
        require(port in 0..MAX_PORT) { "port phải trong 0..$MAX_PORT" }
        synchronized(stateLock) {
            check(!started && !closed) { "TeleportListener chỉ start được một lần" }
            started = true
        }
        val socket = openServerSocket(bindAddr, port)
        val scope = CoroutineScope(ioDispatcher + SupervisorJob())
        synchronized(stateLock) {
            if (closed) {
                socket.close()
                scope.cancel()
                error("TeleportListener đã đóng")
            }
            serverSocket = socket
            acceptScope = scope
        }
        scope.launch { acceptLoop(socket, scope) }
        return socket.localPort
    }

    private fun openServerSocket(
        bindAddr: InetAddress,
        port: Int,
    ): ServerSocket =
        try {
            ServerSocket(port, LISTEN_BACKLOG, bindAddr)
        } catch (e: BindException) {
            if (port == 0) {
                throw e
            }
            ServerSocket(0, LISTEN_BACKLOG, bindAddr)
        }

    /** Cập nhật đồng bộ danh sách thiết bị tin cậy, dựng lại `SSLContext` và cắt các kết nối bị thu hồi. */
    fun updateTrusted(trustedCerts: Collection<PeerCert>) {
        val newMap = trustedCerts.associateBy { it.fingerprint }
        val revokedConns: List<TeleportConnection>
        synchronized(stateLock) {
            val newContext = TlsConfig.serverContext(identity, keyWrapper, trustedCerts)
            trustedByFp = newMap
            currentContext = newContext
            revokedConns =
                activeConnections.filter { conn ->
                    val fp = conn.peer.fingerprint
                    fp != null && fp !in newMap
                }
        }
        synchronized(gateLock) {
            admissionGate.retainTrusted(newMap.keys)
        }
        abortConnections(revokedConns)
    }

    /** Thu hồi ngay quyền của [deviceId]: dựng lại `SSLContext` và cắt mọi kết nối đang mở. */
    fun revokeDevice(deviceId: String) {
        val remaining: List<PeerCert>
        val revokedConns: List<TeleportConnection>
        synchronized(stateLock) {
            remaining = trustedByFp.values.filter { it.deviceId != deviceId }
            val newMap = remaining.associateBy { it.fingerprint }
            trustedByFp = newMap
            currentContext = TlsConfig.serverContext(identity, keyWrapper, remaining)
            revokedConns =
                activeConnections.filter { conn ->
                    conn.peer.cert?.deviceId == deviceId
                }
        }
        synchronized(gateLock) {
            admissionGate.retainTrusted(remaining.map { it.fingerprint })
        }
        abortConnections(revokedConns)
    }

    /** Ghi nhận kết nối điều khiển ra đã xác thực mTLS để cấp ưu tiên 24 giờ và hoàn ngân sách lỗi. */
    fun noteControlOpened(
        ip: String,
        fingerprint: String,
    ): Long =
        synchronized(gateLock) {
            admissionGate.controlOpened(ip, fingerprint, monotonicSec())
        }

    /** Đóng mốc theo dõi kết nối điều khiển ra để tính thời hạn TTL 24 giờ từ lúc đóng. */
    fun noteControlClosed(handle: Long) {
        if (handle <= 0L) {
            return
        }
        synchronized(gateLock) {
            admissionGate.controlClosed(handle, monotonicSec())
        }
    }

    /** Cập nhật đồng bộ bản tin `hello` gửi cho các kết nối mới. */
    fun updateHello(hello: Hello) {
        require(hello.deviceId == identity.deviceId) {
            "hello.device_id phải trùng identity.deviceId"
        }
        helloFrame = Messages.encodeWire(hello)
    }

    /** Dừng nhận kết nối mới và đóng mọi kết nối hiện có. An toàn khi gọi lặp. */
    suspend fun close() {
        val socket: ServerSocket?
        val scope: CoroutineScope?
        val existing: List<TeleportConnection>
        synchronized(stateLock) {
            if (closed) {
                return
            }
            closed = true
            socket = serverSocket
            scope = acceptScope
            existing = activeConnections.toList()
        }
        try {
            socket?.close()
        } catch (_: IOException) {
            // Bỏ qua lỗi khi đóng server socket.
        }
        for (conn in existing) {
            if (conn.kind == ConnectionKind.DATA) {
                conn.abort()
            } else {
                conn.closeCalled = true
                conn.abort()
            }
        }
        scope?.let {
            val job = it.coroutineContext[kotlinx.coroutines.Job]
            job?.cancelAndJoin()
        }
    }

    private suspend fun acceptLoop(
        server: ServerSocket,
        scope: CoroutineScope,
    ) {
        while (scope.isActive && !closed) {
            val client = acceptNextSocketOrNull(server) ?: break
            val remoteIp = client.inetAddress.hostAddress ?: ""
            val decision = synchronized(gateLock) { admitSafely(remoteIp) }
            if (decision is AdmitResult.Accepted) {
                scope.launch { serveAccepted(client, decision.ticket) }
            } else {
                closeSocketQuietly(client)
            }
        }
    }

    private fun acceptNextSocketOrNull(server: ServerSocket): Socket? =
        try {
            server.accept()
        } catch (_: IOException) {
            null
        }

    private fun admitSafely(ip: String): AdmitResult? =
        try {
            admissionGate.admit(ip, monotonicSec())
        } catch (_: IllegalArgumentException) {
            null
        }

    private suspend fun serveAccepted(
        rawSocket: Socket,
        ticket: Ticket,
    ) {
        var deliveredConn: TeleportConnection? = null
        try {
            val conn =
                try {
                    withTimeout(openingTimeoutMs.toLong()) {
                        withContext(ioDispatcher) {
                            performServerHandshake(rawSocket, ticket)
                        }
                    }
                } catch (_: TimeoutCancellationException) {
                    closeSocketQuietly(rawSocket)
                    throw RefusedConnection("hết giờ mở đầu")
                }
            deliveredConn = conn
            synchronized(gateLock) {
                admissionGate.finish(ticket, monotonicSec())
            }
            handleDeliveredConnection(conn)
        } catch (_: RefusedConnection) {
            // Đã kiểm soát từ chối gọn ở phần mở đầu.
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Lỗi khung, chứng chỉ hoặc mất kết nối trong lúc mở đầu.
        } finally {
            synchronized(gateLock) {
                admissionGate.finish(ticket, monotonicSec())
            }
            val conn = deliveredConn
            if (conn == null) {
                closeSocketQuietly(rawSocket)
            } else {
                val handle = controlHandles.remove(conn)
                if (handle != null && handle > 0L) {
                    synchronized(gateLock) {
                        admissionGate.controlClosed(handle, monotonicSec())
                    }
                }
                synchronized(stateLock) {
                    activeConnections.remove(conn)
                }
                if (conn.kind == ConnectionKind.DATA && !conn.isClosed) {
                    conn.abort()
                } else {
                    conn.close()
                }
            }
        }
    }

    private suspend fun handleDeliveredConnection(conn: TeleportConnection) {
        try {
            onConnection(conn)
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Lỗi trong handler được dọn kết nối trong khối finally.
        }
    }

    private fun performServerHandshake(
        rawSocket: Socket,
        ticket: Ticket,
    ): TeleportConnection {
        val ctx = synchronized(stateLock) { currentContext }
        val remotePort = rawSocket.port
        runCatching {
            rawSocket.tcpNoDelay = true
            rawSocket.keepAlive = true
        }
        val deadlineNanos = System.nanoTime() + openingTimeoutMs.toLong() * NANOS_PER_MILLI
        val sslSocket = ctx.socketFactory.createSocket(rawSocket, ticket.ip, remotePort, true) as SSLSocket
        runCatching { sslSocket.tcpNoDelay = true }
        TlsConfig.configureSocket(sslSocket, isClient = false, wantClientAuth = true)
        applyRemainingSocketTimeout(sslSocket, deadlineNanos)
        sslSocket.startHandshake()
        sslSocket.session.invalidate()

        val peerCert = validateTlsClientState(sslSocket, ticket)
        applyRemainingSocketTimeout(sslSocket, deadlineNanos)
        sslSocket.outputStream.write(helloFrame)
        sslSocket.outputStream.flush()

        val clientHello = readClientHello(sslSocket, peerCert, deadlineNanos)
        val opening = readOpeningMessage(sslSocket, deadlineNanos)
        val kind = Messages.openingKind(opening, hasClientCert = peerCert != null)
        return registerVerifiedConnection(
            sslSocket = sslSocket,
            kind = kind,
            peerInfo = PeerInfo(address = ticket.ip, port = remotePort, hello = clientHello, cert = peerCert),
            opening = opening,
        )
    }

    private fun validateTlsClientState(
        sslSocket: SSLSocket,
        ticket: Ticket,
    ): PeerCert? {
        val peerCert = TlsConfig.extractPeerCertOrNull(sslSocket)
        synchronized(gateLock) {
            if (peerCert != null) {
                val trusted = isStillTrusted(peerCert.fingerprint)
                if (trusted) {
                    admissionGate.trusted(ticket, monotonicSec())
                } else if (!isAnonymousAllowed(ticket.ip)) {
                    throw RefusedConnection("máy đang ẩn")
                }
            } else {
                if (!isAnonymousAllowed(ticket.ip)) {
                    throw RefusedConnection("máy đang ẩn")
                }
                if (!admissionGate.anonymous(ticket, monotonicSec())) {
                    throw RefusedConnection("vượt giới hạn kết nối ẩn danh")
                }
            }
        }
        return peerCert
    }

    private fun readClientHello(
        sslSocket: SSLSocket,
        peerCert: PeerCert?,
        deadlineNanos: Long,
    ): Hello {
        val obj =
            readFramedJsonObject(
                input = sslSocket.inputStream,
                maxSize = Framing.MAX_PAIRING_MESSAGE_SIZE,
                deadlineNanos = deadlineNanos,
                socket = sslSocket,
            )
                ?: throw RefusedConnection("EOF trước hello")
        if (detectOtherProtocol(obj) != null) {
            throw RefusedConnection("khác phiên bản giao thức")
        }
        val msg = Messages.parseMessage(obj)
        if (msg !is Hello) {
            throw RefusedConnection("message đầu không phải hello")
        }
        if (peerCert != null && peerCert.deviceId != msg.deviceId) {
            throw RefusedConnection("CN chứng chỉ khác hello.device_id")
        }
        return msg
    }

    private fun readOpeningMessage(
        sslSocket: SSLSocket,
        deadlineNanos: Long,
    ): WireMessage {
        val obj =
            readFramedJsonObject(
                input = sslSocket.inputStream,
                maxSize = Framing.MAX_PAIRING_MESSAGE_SIZE,
                deadlineNanos = deadlineNanos,
                socket = sslSocket,
            )
                ?: throw RefusedConnection("EOF trước message mở đầu")
        return Messages.parseMessage(obj)
    }

    private fun registerVerifiedConnection(
        sslSocket: SSLSocket,
        kind: ConnectionKind,
        peerInfo: PeerInfo,
        opening: WireMessage,
    ): TeleportConnection {
        sslSocket.soTimeout = TeleportConnection.DEFAULT_IO_TIMEOUT_MS
        val conn =
            TeleportConnection(
                socket = sslSocket,
                kind = kind,
                peer = peerInfo,
                isServer = true,
                opening = opening,
                ioDispatcher = ioDispatcher,
            )
        // Kiểm tra tin cậy lần cuối và đăng ký vào bảng hoạt động trong cùng khối đồng bộ.
        synchronized(stateLock) {
            if (closed) {
                throw RefusedConnection("listener đã đóng")
            }
            if (kind != ConnectionKind.PAIRING) {
                val fp = peerInfo.cert?.fingerprint ?: throw RefusedConnection("thiếu chứng chỉ client")
                if (fp !in trustedByFp || !isStillTrusted(fp)) {
                    throw RefusedConnection("thiết bị không còn tin cậy")
                }
            }
            activeConnections.add(conn)
        }
        if (kind == ConnectionKind.CONTROL) {
            val fp = peerInfo.cert?.fingerprint
            if (fp != null) {
                val handle =
                    synchronized(gateLock) {
                        admissionGate.controlOpened(peerInfo.address, fp, monotonicSec())
                    }
                if (handle > 0L) {
                    controlHandles[conn] = handle
                }
            }
        }
        return conn
    }

    private fun abortConnections(conns: List<TeleportConnection>) {
        for (conn in conns) {
            conn.abort()
        }
    }

    private fun isStillTrusted(fingerprint: String): Boolean =
        try {
            isTrusted(fingerprint)
        } catch (_: Exception) {
            false
        }

    private fun isAnonymousAllowed(ip: String): Boolean {
        val fn = allowAnonymous ?: return true
        return try {
            fn(ip)
        } catch (_: Exception) {
            false
        }
    }

    private fun closeSocketQuietly(socket: Socket) {
        try {
            socket.close()
        } catch (_: IOException) {
            // Bỏ qua lỗi khi đóng socket.
        }
    }

    private fun monotonicSec(): Double = System.nanoTime().toDouble() / NANOS_PER_SECOND

    private class RefusedConnection(message: String) : Exception(message)

    companion object {
        const val DEFAULT_HOST: String = "0.0.0.0"
        const val DEFAULT_PORT: Int = 47474
        const val DEFAULT_OPENING_TIMEOUT_MS: Int = 10_000
        private const val LISTEN_BACKLOG = 64
        private const val MAX_PORT = 65535
        private const val NANOS_PER_SECOND = 1_000_000_000.0
        private const val NANOS_PER_MILLI = 1_000_000L
    }
}
