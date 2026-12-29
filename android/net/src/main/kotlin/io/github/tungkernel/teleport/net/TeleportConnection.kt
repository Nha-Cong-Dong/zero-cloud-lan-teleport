package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.BlockError
import io.github.tungkernel.teleport.core.BlockHeader
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.Framing
import io.github.tungkernel.teleport.core.FramingError
import io.github.tungkernel.teleport.core.Keepalive
import io.github.tungkernel.teleport.core.KeepaliveAction
import io.github.tungkernel.teleport.core.MessageError
import io.github.tungkernel.teleport.core.Messages
import io.github.tungkernel.teleport.core.Ping
import io.github.tungkernel.teleport.core.Pong
import io.github.tungkernel.teleport.core.StreamBlockHeader
import io.github.tungkernel.teleport.core.UnknownMessageType
import io.github.tungkernel.teleport.core.WireMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.selects.select
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.net.SocketTimeoutException
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.SSLSocket

/**
 * Kết nối TCP/TLS 1.3 đã hoàn tất mở đầu và trao `hello`.
 *
 * Hỗ trợ đọc/ghi message điều khiển có khung 4 byte và đọc/ghi khối dữ liệu 1 MiB.
 */
class TeleportConnection internal constructor(
    private val socket: SSLSocket,
    val kind: ConnectionKind,
    val peer: PeerInfo,
    val isServer: Boolean,
    val opening: WireMessage? = null,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val ioTimeoutMs: Int = DEFAULT_IO_TIMEOUT_MS,
) {
    private val input = BufferedInputStream(socket.inputStream, IO_BUFFER_SIZE)
    private val output = BufferedOutputStream(socket.outputStream, IO_BUFFER_SIZE)
    private val writeMutex = Mutex()
    private val closedFlag = AtomicBoolean(false)

    init {
        // Kết nối CONTROL dùng Keepalive (DEAD_AFTER = 45s) để phát hiện đứt, không cắt sớm ở 30s soTimeout.
        val effectiveTimeout = if (kind == ConnectionKind.CONTROL) 0 else ioTimeoutMs
        runCatching { socket.soTimeout = effectiveTimeout }
    }

    @Volatile
    internal var closeCalled: Boolean = false

    @Volatile
    internal var onSent: (() -> Unit)? = null

    @Volatile
    internal var onReceived: (() -> Unit)? = null

    val isClosed: Boolean
        get() = closedFlag.get()

    /** Đọc một message điều khiển tiếp theo; trả `null` nếu đầu kia đóng gọn ở ranh giới khung. */
    suspend fun readMessage(maxSize: Int = Framing.MAX_MESSAGE_SIZE): WireMessage? =
        withContext(ioDispatcher) {
            try {
                val msg =
                    readFramedMessage(
                        input = input,
                        maxSize = maxSize,
                        onProgress = { onReceived?.invoke() },
                    )
                        ?: return@withContext null
                Messages.checkMessageKind(kind, msg)
                msg
            } catch (e: CancellationException) {
                throw e
            } catch (e: FramingError) {
                throw e
            } catch (e: MessageError) {
                throw e
            } catch (e: IOException) {
                throw ConnectionLostError("đọc message thất bại: ${e.message}", e)
            }
        }

    /** Gửi một message điều khiển ra luồng TLS, tuần tự hóa qua mutex ghi. */
    suspend fun writeMessage(message: WireMessage) {
        val frame = Messages.encodeWire(message)
        writeFrameBytes(frame, chunkPayloadOffset = frame.size, beforeChunk = null)
    }

    /** Đọc khung khối nhị phân `[41B header][payload]`; trả `null` khi EOF sạch ở ranh giới khung. */
    suspend fun readBlock(): Pair<BlockHeader, ByteArray>? =
        withContext(ioDispatcher) {
            try {
                val first = input.read()
                if (first < 0) {
                    return@withContext null
                }
                onReceived?.invoke()
                val headerBytes = ByteArray(Blocks.BLOCK_HEADER_SIZE)
                headerBytes[0] = first.toByte()
                readExactInto(
                    input = input,
                    target = headerBytes,
                    offset = 1,
                    length = Blocks.BLOCK_HEADER_SIZE - 1,
                    onProgress = { onReceived?.invoke() },
                )
                val header = Blocks.parseHeader(headerBytes)
                val payload = ByteArray(header.length)
                readExactInto(
                    input = input,
                    target = payload,
                    offset = 0,
                    length = header.length,
                    onProgress = { onReceived?.invoke() },
                )
                header to payload
            } catch (e: CancellationException) {
                throw e
            } catch (e: BlockError) {
                throw ConnectionLostError("header khối không hợp lệ: ${e.message}", e)
            } catch (e: EOFException) {
                throw ConnectionLostError("kết nối đứt giữa khung khối", e)
            } catch (e: IOException) {
                throw ConnectionLostError("đọc khối thất bại: ${e.message}", e)
            }
        }

    /** Ghi một khối dữ liệu: không copy ghép 1 MiB, dùng 1 watchdog duy nhất và giảm flush trên Wi-Fi. */
    suspend fun writeBlock(
        header: BlockHeader,
        payload: ByteArray,
        beforeChunk: (suspend (Int) -> Unit)? = null,
    ) {
        require(payload.size == header.length) {
            "độ dài payload (${payload.size}) khác header (${header.length})"
        }
        val headerBytes = Blocks.packHeader(header.index, header.length, header.sha256)
        writeSplitFrame(headerBytes, payload, beforeChunk)
    }

    /** Đọc khung khối `stream-v1` `[45B header][payload]`; trả `null` khi EOF sạch ở ranh giới khung. */
    suspend fun readStreamBlock(): Pair<StreamBlockHeader, ByteArray>? =
        withContext(ioDispatcher) {
            try {
                val first = input.read()
                if (first < 0) {
                    return@withContext null
                }
                onReceived?.invoke()
                val headerBytes = ByteArray(Blocks.STREAM_BLOCK_HEADER_SIZE)
                headerBytes[0] = first.toByte()
                readExactInto(
                    input = input,
                    target = headerBytes,
                    offset = 1,
                    length = Blocks.STREAM_BLOCK_HEADER_SIZE - 1,
                    onProgress = { onReceived?.invoke() },
                )
                val header = Blocks.parseStreamHeader(headerBytes)
                val payload = ByteArray(header.length)
                readExactInto(
                    input = input,
                    target = payload,
                    offset = 0,
                    length = header.length,
                    onProgress = { onReceived?.invoke() },
                )
                header to payload
            } catch (e: CancellationException) {
                throw e
            } catch (e: BlockError) {
                throw ConnectionLostError("header khối stream không hợp lệ: ${e.message}", e)
            } catch (e: EOFException) {
                throw ConnectionLostError("kết nối đứt giữa khung khối stream", e)
            } catch (e: IOException) {
                throw ConnectionLostError("đọc khối stream thất bại: ${e.message}", e)
            }
        }

    /** Ghi khung khối `stream-v1` (`0x04`) không copy payload 1 MiB. */
    suspend fun writeStreamBlock(
        header: StreamBlockHeader,
        payload: ByteArray,
        beforeChunk: (suspend (Int) -> Unit)? = null,
    ) {
        require(payload.size == header.length) {
            "độ dài payload (${payload.size}) khác header (${header.length})"
        }
        val headerBytes = Blocks.packStreamHeader(header.fileIndex, header.index, header.length, header.sha256)
        writeSplitFrame(headerBytes, payload, beforeChunk)
    }

    /** Đóng kết nối có thứ tự (`close_notify` nếu còn ghi được). An toàn khi gọi lặp. */
    suspend fun close() {
        closeCalled = true
        if (!closedFlag.compareAndSet(false, true)) {
            return
        }
        withContext(ioDispatcher) {
            try {
                runCatching { output.flush() }
                // Trên Android Conscrypt, SSLSocket.shutdownOutput() ném UnsupportedOperationException:
                // không chờ drainPeerCloseQuietly() 15 giây nếu không gửi được half-close.
                val halfCloseSupported = runCatching { socket.shutdownOutput() }.isSuccess
                val shouldDrain = kind == ConnectionKind.DATA && halfCloseSupported
                socket.soTimeout = if (shouldDrain) DRAIN_TIMEOUT_MS else CLOSE_TIMEOUT_MS
                if (shouldDrain) {
                    drainPeerCloseQuietly()
                }
                socket.close()
            } catch (_: IOException) {
                // Bỏ qua lỗi khi đóng socket đã hỏng.
            }
        }
    }

    private fun drainPeerCloseQuietly() {
        runCatching {
            val sink = ByteArray(DRAIN_BUF_SIZE)
            while (input.read(sink) >= 0) {
                // Đợi máy nhận đọc hết dữ liệu đệm và đóng gọn đầu nối.
            }
        }
    }

    /** Cắt kết nối ngay không chờ đóng gọn; dùng khi thu hồi quyền hoặc hủy lượt truyền. */
    fun abort() {
        closedFlag.set(true)
        try {
            socket.setSoLinger(true, 0)
        } catch (_: IOException) {
            // Không bắt buộc khi socket đã đóng.
        }
        try {
            socket.close()
        } catch (_: IOException) {
            // An toàn khi gọi lặp.
        }
    }

    private suspend fun writeSplitFrame(
        headerBytes: ByteArray,
        payload: ByteArray,
        beforeChunk: (suspend (Int) -> Unit)?,
    ) {
        if (isClosed) {
            throw ConnectionLostError("kết nối đã đóng")
        }
        writeMutex.withLock {
            if (isClosed) {
                throw ConnectionLostError("kết nối đã đóng")
            }
            if (beforeChunk == null) {
                writeWithTimeout {
                    writeBytesNoFlush(headerBytes, 0, headerBytes.size)
                    var pos = 0
                    while (pos < payload.size) {
                        val len = minOf(SEND_CHUNK_FAST, payload.size - pos)
                        writeBytesNoFlush(payload, pos, len)
                        pos += len
                    }
                    flushDirect()
                }
            } else {
                writeWithTimeout {
                    writeBytesNoFlush(headerBytes, 0, headerBytes.size)
                }
                var pos = 0
                while (pos < payload.size) {
                    val len = minOf(SEND_CHUNK_SIZE, payload.size - pos)
                    beforeChunk(len)
                    writeWithTimeout {
                        writeBytesDirect(payload, pos, len)
                    }
                    pos += len
                }
            }
        }
    }

    private fun writeBytesNoFlush(
        data: ByteArray,
        offset: Int,
        len: Int,
    ) {
        try {
            output.write(data, offset, len)
            onSent?.invoke()
        } catch (e: IOException) {
            throw ConnectionLostError("ghi dữ liệu thất bại: ${e.message}", e)
        }
    }

    private fun flushDirect() {
        try {
            output.flush()
            onSent?.invoke()
        } catch (e: IOException) {
            throw ConnectionLostError("ghi dữ liệu thất bại: ${e.message}", e)
        }
    }

    private suspend fun writeFrameBytes(
        frame: ByteArray,
        chunkPayloadOffset: Int,
        beforeChunk: (suspend (Int) -> Unit)?,
    ) {
        if (isClosed) {
            throw ConnectionLostError("kết nối đã đóng")
        }
        writeMutex.withLock {
            if (isClosed) {
                throw ConnectionLostError("kết nối đã đóng")
            }
            if (chunkPayloadOffset > 0 && chunkPayloadOffset < frame.size && beforeChunk != null) {
                writeWithTimeout {
                    writeBytesDirect(frame, 0, chunkPayloadOffset)
                }
                writeChunkedPayload(frame, chunkPayloadOffset, beforeChunk)
            } else {
                writeChunkedDirect(frame)
            }
        }
    }

    private suspend fun writeChunkedPayload(
        frame: ByteArray,
        startOffset: Int,
        beforeChunk: suspend (Int) -> Unit,
    ) {
        var pos = startOffset
        while (pos < frame.size) {
            val len = minOf(SEND_CHUNK_SIZE, frame.size - pos)
            beforeChunk(len)
            writeWithTimeout {
                writeBytesDirect(frame, pos, len)
            }
            pos += len
        }
    }

    private suspend fun writeChunkedDirect(frame: ByteArray) {
        var pos = 0
        while (pos < frame.size) {
            val len = minOf(SEND_CHUNK_SIZE, frame.size - pos)
            writeWithTimeout {
                writeBytesDirect(frame, pos, len)
            }
            pos += len
        }
    }

    private suspend fun writeWithTimeout(block: () -> Unit) {
        if (ioTimeoutMs <= 0) {
            withContext(ioDispatcher) {
                block()
            }
            return
        }
        val timedOut = AtomicBoolean(false)
        try {
            coroutineScope {
                val watchdog =
                    launch {
                        delay(ioTimeoutMs.toLong())
                        timedOut.set(true)
                        abort()
                    }
                try {
                    withContext(ioDispatcher) {
                        block()
                    }
                } finally {
                    watchdog.cancel()
                }
            }
        } catch (e: ConnectionLostError) {
            if (timedOut.get()) {
                throw ConnectionLostError("hết giờ ghi dữ liệu", e)
            }
            throw e
        }
    }

    private fun writeBytesDirect(
        data: ByteArray,
        offset: Int,
        len: Int,
    ) {
        try {
            output.write(data, offset, len)
            output.flush()
            onSent?.invoke()
        } catch (e: IOException) {
            throw ConnectionLostError("ghi dữ liệu thất bại: ${e.message}", e)
        }
    }

    companion object {
        const val SEND_CHUNK_SIZE: Int = 64 * 1024

        // Nhỏ hơn `IO_BUFFER_SIZE` (256 KiB) để `BufferedOutputStream` gom header 41–45 B chung với
        // mảnh payload đầu tiên thay vì xả riêng 1 gói TCP/TLS tí hon ở mỗi khối 1 MiB.
        const val SEND_CHUNK_FAST: Int = 128 * 1024
        const val DEFAULT_IO_TIMEOUT_MS: Int = 30_000
        private const val IO_BUFFER_SIZE: Int = 256 * 1024
        private const val CLOSE_TIMEOUT_MS: Int = 3_000
        private const val DRAIN_TIMEOUT_MS: Int = 15_000
        private const val DRAIN_BUF_SIZE: Int = 4096
    }
}

private const val NANOS_PER_MILLI_CONN = 1_000_000L

internal fun applyRemainingSocketTimeout(
    socket: SSLSocket,
    deadlineNanos: Long,
): Int {
    val remainingMs = (deadlineNanos - System.nanoTime()) / NANOS_PER_MILLI_CONN
    if (remainingMs <= 0L) {
        throw SocketTimeoutException("hết thời hạn mở đầu kết nối")
    }
    val boundedMs = remainingMs.coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
    socket.soTimeout = boundedMs
    return boundedMs
}

/** Đọc một khung JSON thô từ luồng byte; trả `null` nếu EOF xảy ra ngay trước byte đầu tiên. */
internal fun readFramedJsonObject(
    input: InputStream,
    maxSize: Int,
    onProgress: (() -> Unit)? = null,
    deadlineNanos: Long? = null,
    socket: SSLSocket? = null,
): JsonObject? {
    val applyTimeout: (() -> Unit)? =
        if (deadlineNanos != null && socket != null) {
            { applyRemainingSocketTimeout(socket, deadlineNanos) }
        } else {
            null
        }
    applyTimeout?.invoke()
    val first = input.read()
    if (first < 0) {
        return null
    }
    onProgress?.invoke()
    val header = ByteArray(Framing.HEADER_SIZE)
    header[0] = first.toByte()
    try {
        readExactInto(
            input = input,
            target = header,
            offset = 1,
            length = Framing.HEADER_SIZE - 1,
            onProgress = onProgress,
            applyTimeout = applyTimeout,
        )
    } catch (e: EOFException) {
        throw FramingError("mất kết nối giữa header khung", e)
    }
    val bodyLen = Framing.decodeHeader(header, maxSize)
    val body = ByteArray(bodyLen)
    try {
        readExactInto(
            input = input,
            target = body,
            offset = 0,
            length = bodyLen,
            onProgress = onProgress,
            applyTimeout = applyTimeout,
        )
    } catch (e: EOFException) {
        throw FramingError("mất kết nối giữa thân khung", e)
    }
    return Framing.decodeBody(body)
}

/** Đọc và phân tích một message điều khiển từ luồng byte; trả `null` nếu EOF ở ranh giới khung. */
internal fun readFramedMessage(
    input: InputStream,
    maxSize: Int,
    onProgress: (() -> Unit)? = null,
): WireMessage? {
    val obj = readFramedJsonObject(input, maxSize, onProgress = onProgress) ?: return null
    return Messages.parseMessage(obj)
}

internal fun readExactInto(
    input: InputStream,
    target: ByteArray,
    offset: Int,
    length: Int,
    onProgress: (() -> Unit)? = null,
    applyTimeout: (() -> Unit)? = null,
) {
    var read = 0
    while (read < length) {
        applyTimeout?.invoke()
        val n = input.read(target, offset + read, length - read)
        if (n < 0) {
            throw EOFException("thiếu dữ liệu trên luồng ($read/$length byte)")
        }
        read += n
        if (n > 0) {
            onProgress?.invoke()
        }
    }
}

/** Vòng keepalive (`ping`/`pong`) và phân phối message trên kết nối điều khiển. */
class ControlChannel(
    private val connection: TeleportConnection,
    private val pingIntervalSec: Double = Keepalive.PING_INTERVAL,
    private val deadAfterSec: Double = Keepalive.DEAD_AFTER,
) {
    init {
        require(connection.kind == ConnectionKind.CONTROL) {
            "ControlChannel chỉ dùng cho kết nối điều khiển"
        }
        Keepalive(0.0, pingInterval = pingIntervalSec, deadAfter = deadAfterSec)
    }

    /** Chạy tới khi kết nối kết thúc; luôn đóng kết nối trước khi trả lý do. */
    suspend fun run(onMessage: (WireMessage) -> Unit): CloseReason {
        if (connection.isClosed) {
            return CloseReason.LOCAL
        }
        val keepaliveLock = Any()
        val keepalive =
            Keepalive(
                monotonicSec(),
                pingInterval = pingIntervalSec,
                deadAfter = deadAfterSec,
            )
        val pongChannel = Channel<Long>(Channel.CONFLATED)
        connection.onSent = { synchronized(keepaliveLock) { keepalive.sent(monotonicSec()) } }
        connection.onReceived = { synchronized(keepaliveLock) { keepalive.received(monotonicSec()) } }

        return try {
            runControlLoops(keepalive, keepaliveLock, pongChannel, onMessage)
        } finally {
            connection.onSent = null
            connection.onReceived = null
            pongChannel.close()
            connection.close()
        }
    }

    private suspend fun runControlLoops(
        keepalive: Keepalive,
        keepaliveLock: Any,
        pongChannel: Channel<Long>,
        onMessage: (WireMessage) -> Unit,
    ): CloseReason =
        coroutineScope {
            val readerChannel = Channel<CloseReason>(1)
            val timerChannel = Channel<CloseReason>(1)
            val pongReasonChannel = Channel<CloseReason>(1)

            val readerTask = launch { readerChannel.send(readUntilDone(pongChannel, onMessage)) }
            val timerTask = launch { timerChannel.send(keepaliveLoop(keepalive, keepaliveLock)) }
            val pongTask = launch { pongReasonChannel.send(pongLoop(pongChannel)) }

            var winner: CloseReason? = null
            try {
                val res =
                    select {
                        readerChannel.onReceive { it }
                        timerChannel.onReceive { it }
                        pongReasonChannel.onReceive { it }
                    }
                winner = res
                res
            } finally {
                readerTask.cancel()
                timerTask.cancel()
                pongTask.cancel()
                pongChannel.close()
                if (winner == null || winner == CloseReason.KEEPALIVE || winner == CloseReason.PROTOCOL_ERROR) {
                    connection.abort()
                } else {
                    withContext(NonCancellable) {
                        connection.close()
                    }
                }
            }
        }

    private suspend fun readUntilDone(
        pongChannel: Channel<Long>,
        onMessage: (WireMessage) -> Unit,
    ): CloseReason {
        var exitReason: CloseReason? = null
        while (exitReason == null) {
            exitReason = processNextControlMessage(pongChannel, onMessage)
        }
        return exitReason
    }

    private suspend fun processNextControlMessage(
        pongChannel: Channel<Long>,
        onMessage: (WireMessage) -> Unit,
    ): CloseReason? =
        try {
            val msg = connection.readMessage(Framing.MAX_MESSAGE_SIZE)
            if (msg == null) {
                if (connection.closeCalled) CloseReason.LOCAL else CloseReason.PEER_CLOSED
            } else {
                if (msg is Ping) {
                    pongChannel.trySend(msg.t)
                }
                onMessage(msg)
                null
            }
        } catch (_: UnknownMessageType) {
            null
        } catch (_: FramingError) {
            CloseReason.PROTOCOL_ERROR
        } catch (_: MessageError) {
            CloseReason.PROTOCOL_ERROR
        } catch (_: ConnectionLostError) {
            lostReason()
        }

    private suspend fun keepaliveLoop(
        keepalive: Keepalive,
        keepaliveLock: Any,
    ): CloseReason {
        while (true) {
            val (action, sleepMs) =
                synchronized(keepaliveLock) {
                    val now = monotonicSec()
                    val act = keepalive.poll(now)
                    val waitSec = maxOf(0.0, keepalive.nextWakeup() - now)
                    act to (waitSec * MILLIS_PER_SECOND).toLong().coerceAtLeast(MIN_POLL_SLEEP_MS)
                }
            when (action) {
                KeepaliveAction.DEAD -> return CloseReason.KEEPALIVE
                KeepaliveAction.SEND_PING -> {
                    val t = System.nanoTime() / NANOS_PER_MILLI and SAFE_INT_MASK
                    try {
                        connection.writeMessage(Ping(t))
                    } catch (_: ConnectionLostError) {
                        return lostReason()
                    }
                }
                KeepaliveAction.NONE -> delay(sleepMs)
            }
        }
    }

    private suspend fun pongLoop(pongChannel: Channel<Long>): CloseReason {
        for (pingTimestamp in pongChannel) {
            try {
                connection.writeMessage(Pong(pingTimestamp))
            } catch (_: ConnectionLostError) {
                return lostReason()
            }
        }
        return lostReason()
    }

    private fun lostReason(): CloseReason =
        if (connection.closeCalled) CloseReason.LOCAL else CloseReason.CONNECTION_LOST

    private fun monotonicSec(): Double = System.nanoTime().toDouble() / NANOS_PER_SECOND

    companion object {
        private const val NANOS_PER_SECOND = 1_000_000_000.0
        private const val NANOS_PER_MILLI = 1_000_000L
        private const val MILLIS_PER_SECOND = 1_000.0
        private const val MIN_POLL_SLEEP_MS = 10L
        private const val SAFE_INT_MASK = 0x1F_FFFF_FFFF_FFFFL
    }
}
