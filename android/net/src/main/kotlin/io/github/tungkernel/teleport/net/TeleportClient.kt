package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.ControlOpen
import io.github.tungkernel.teleport.core.Discovery
import io.github.tungkernel.teleport.core.Framing
import io.github.tungkernel.teleport.core.FramingError
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.MessageError
import io.github.tungkernel.teleport.core.Messages
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.job
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.intOrNull
import java.io.IOException
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket

/** Bộ mở kết nối chủ động (ghép đôi ẩn danh, điều khiển mTLS và dữ liệu mTLS). */
object TeleportClient {
    const val DEFAULT_PORT: Int = 47474
    const val DEFAULT_OPENING_TIMEOUT_MS: Int = 5_000
    private const val MAX_PORT = 65535
    private const val IPV4_OCTETS = 4
    private const val OCTET_MAX = 255

    /** Mở kết nối ghép đôi ẩn danh; thử song song mọi địa chỉ và giữ kết nối thắng đầu tiên. */
    suspend fun openPairing(
        addresses: List<String>,
        port: Int,
        hello: Hello,
        socketBinder: SocketBinder = NoOpSocketBinder,
        openingTimeoutMs: Int = DEFAULT_OPENING_TIMEOUT_MS,
        ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    ): TeleportConnection {
        val checked = validateAddresses(addresses)
        validatePort(port, 1)
        return openAny(
            addresses = checked,
            port = port,
            sslContext = TlsConfig.anonymousClientContext(),
            hello = hello,
            kind = ConnectionKind.PAIRING,
            expectedFingerprint = null,
            socketBinder = socketBinder,
            openingTimeoutMs = openingTimeoutMs,
            ioDispatcher = ioDispatcher,
        )
    }

    /** Thăm dò chứng chỉ TLS server trên kết nối ẩn danh mà không gửi byte ứng dụng nào. */
    suspend fun probeServerCert(
        address: String,
        port: Int,
        socketBinder: SocketBinder = NoOpSocketBinder,
        openingTimeoutMs: Int = DEFAULT_OPENING_TIMEOUT_MS,
        ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    ): PeerCert? =
        withContext(ioDispatcher) {
            val ip =
                try {
                    parseStrictIpv4(address, "địa chỉ")
                } catch (_: IllegalArgumentException) {
                    return@withContext null
                }
            if (!isAddressDialable(ip) || port !in 1..MAX_PORT) {
                return@withContext null
            }
            val rawSocket = Socket()
            try {
                socketBinder.bind(rawSocket)
                rawSocket.soTimeout = openingTimeoutMs
                rawSocket.connect(InetSocketAddress(ip, port), openingTimeoutMs)
                val ctx = TlsConfig.anonymousClientContext()
                val ssl = ctx.socketFactory.createSocket(rawSocket, address, port, true) as SSLSocket
                TlsConfig.configureSocket(ssl, isClient = true)
                ssl.soTimeout = openingTimeoutMs
                ssl.startHandshake()
                TlsConfig.extractPeerCertOrNull(ssl)
            } catch (_: Exception) {
                null
            } finally {
                closeQuietly(rawSocket)
            }
        }

    /** Mở kết nối điều khiển mTLS tới thiết bị tin cậy; gửi sẵn `control_open` trước khi trả về. */
    suspend fun openControl(
        addresses: List<String>,
        port: Int,
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
        hello: Hello,
        expectedServerCert: PeerCert,
        socketBinder: SocketBinder = NoOpSocketBinder,
        openingTimeoutMs: Int = DEFAULT_OPENING_TIMEOUT_MS,
        ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    ): TeleportConnection {
        val checked = validateAddresses(addresses)
        validatePort(port, 1)
        require(hello.deviceId == identity.deviceId) {
            "hello.device_id phải trùng với identity.deviceId"
        }
        val ctx = TlsConfig.trustedClientContext(identity, keyWrapper, expectedServerCert)
        return openAny(
            addresses = checked,
            port = port,
            sslContext = ctx,
            hello = hello,
            kind = ConnectionKind.CONTROL,
            expectedFingerprint = expectedServerCert.fingerprint,
            socketBinder = socketBinder,
            openingTimeoutMs = openingTimeoutMs,
            ioDispatcher = ioDispatcher,
        )
    }

    /** Mở kết nối dữ liệu mTLS tới đúng một địa chỉ đã chọn của kết nối điều khiển hiện tại. */
    suspend fun openData(
        address: String,
        port: Int,
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
        hello: Hello,
        expectedServerCert: PeerCert,
        opening: WireMessage,
        socketBinder: SocketBinder = NoOpSocketBinder,
        openingTimeoutMs: Int = DEFAULT_OPENING_TIMEOUT_MS,
        ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    ): TeleportConnection {
        val ip = parseStrictIpv4(address, "address")
        require(isAddressDialable(ip)) { "address không phải địa chỉ đơn hướng hợp lệ: $address" }
        validatePort(port, 1)
        require(hello.deviceId == identity.deviceId) {
            "hello.device_id phải trùng với identity.deviceId"
        }
        val ctx = TlsConfig.trustedClientContext(identity, keyWrapper, expectedServerCert)
        val conn =
            withTimeout(openingTimeoutMs.toLong()) {
                attemptAddress(
                    address = address,
                    port = port,
                    sslContext = ctx,
                    helloFrame = Messages.encodeWire(hello),
                    kind = ConnectionKind.DATA,
                    expectedFingerprint = expectedServerCert.fingerprint,
                    socketBinder = socketBinder,
                    openingTimeoutMs = openingTimeoutMs,
                    ioDispatcher = ioDispatcher,
                )
            }
        try {
            withTimeout(openingTimeoutMs.toLong()) {
                conn.writeMessage(opening)
            }
            return conn
        } catch (e: CancellationException) {
            conn.abort()
            throw e
        } catch (e: Exception) {
            conn.abort()
            throw Unreachable("gửi message mở đầu dữ liệu thất bại: ${e.message}", address, e)
        }
    }

    private suspend fun openAny(
        addresses: List<String>,
        port: Int,
        sslContext: SSLContext,
        hello: Hello,
        kind: ConnectionKind,
        expectedFingerprint: String?,
        socketBinder: SocketBinder,
        openingTimeoutMs: Int,
        ioDispatcher: CoroutineDispatcher,
    ): TeleportConnection {
        val helloFrame = Messages.encodeWire(hello)
        val winner =
            raceAddresses(
                addresses = addresses,
                port = port,
                sslContext = sslContext,
                helloFrame = helloFrame,
                kind = kind,
                expectedFingerprint = expectedFingerprint,
                socketBinder = socketBinder,
                openingTimeoutMs = openingTimeoutMs,
                ioDispatcher = ioDispatcher,
            )
        if (kind == ConnectionKind.CONTROL) {
            try {
                withTimeout(openingTimeoutMs.toLong()) {
                    winner.writeMessage(ControlOpen)
                }
            } catch (e: CancellationException) {
                winner.abort()
                throw e
            } catch (e: Exception) {
                winner.abort()
                throw Unreachable("gửi control_open thất bại: ${e.message}", winner.peer.address, e)
            }
        }
        return winner
    }

    private suspend fun raceAddresses(
        addresses: List<String>,
        port: Int,
        sslContext: SSLContext,
        helloFrame: ByteArray,
        kind: ConnectionKind,
        expectedFingerprint: String?,
        socketBinder: SocketBinder,
        openingTimeoutMs: Int,
        ioDispatcher: CoroutineDispatcher,
    ): TeleportConnection =
        coroutineScope {
            val signals = Channel<Pair<Int, Result<TeleportConnection>>>(addresses.size)
            val jobs: List<Deferred<Result<TeleportConnection>>> =
                addresses.mapIndexed { index, addr ->
                    async {
                        val res =
                            try {
                                Result.success(
                                    attemptAddress(
                                        address = addr,
                                        port = port,
                                        sslContext = sslContext,
                                        helloFrame = helloFrame,
                                        kind = kind,
                                        expectedFingerprint = expectedFingerprint,
                                        socketBinder = socketBinder,
                                        openingTimeoutMs = openingTimeoutMs,
                                        ioDispatcher = ioDispatcher,
                                    ),
                                )
                            } catch (e: CancellationException) {
                                throw e
                            } catch (e: ConnectError) {
                                Result.failure(e)
                            }
                        signals.trySend(index to res)
                        res
                    }
                }
            collectRaceWinner(addresses.size, jobs, signals)
        }

    private suspend fun collectRaceWinner(
        total: Int,
        jobs: List<Deferred<Result<TeleportConnection>>>,
        signals: Channel<Pair<Int, Result<TeleportConnection>>>,
    ): TeleportConnection {
        var winner: TeleportConnection? = null
        val errors = arrayOfNulls<ConnectError>(total)
        var completed = 0
        try {
            while (completed < total && winner == null) {
                val (idx, res) = signals.receive()
                completed += 1
                if (res.isSuccess) {
                    winner = res.getOrThrow()
                } else {
                    errors[idx] = res.exceptionOrNull() as ConnectError
                }
            }
        } finally {
            jobs.forEach { it.cancel() }
            cleanupLosers(jobs, winner)
            signals.close()
        }
        return winner ?: throw mostRelevantError(errors.filterNotNull())
    }

    private suspend fun cleanupLosers(
        jobs: List<Deferred<Result<TeleportConnection>>>,
        winner: TeleportConnection?,
    ) {
        for (job in jobs) {
            try {
                val res = job.await()
                val conn = res.getOrNull()
                if (conn != null && conn !== winner) {
                    conn.abort()
                }
            } catch (_: Exception) {
                // Tác vụ bị hủy hoặc đã lỗi.
            }
        }
    }

    private suspend fun attemptAddress(
        address: String,
        port: Int,
        sslContext: SSLContext,
        helloFrame: ByteArray,
        kind: ConnectionKind,
        expectedFingerprint: String?,
        socketBinder: SocketBinder,
        openingTimeoutMs: Int,
        ioDispatcher: CoroutineDispatcher,
    ): TeleportConnection =
        withContext(ioDispatcher) {
            val rawSocket = Socket()
            val handle = coroutineContext.job.invokeOnCompletion { cause -> if (cause != null) closeQuietly(rawSocket) }
            try {
                val sslSocket =
                    connectAndHandshake(
                        rawSocket,
                        address,
                        port,
                        sslContext,
                        socketBinder,
                        openingTimeoutMs,
                    )
                val peerCert = verifyServerIdentity(sslSocket, address, expectedFingerprint)
                val serverHello = exchangeOpeningHello(sslSocket, helloFrame, address, peerCert)
                sslSocket.soTimeout = 0
                TeleportConnection(
                    socket = sslSocket,
                    kind = kind,
                    peer = PeerInfo(address = address, port = port, hello = serverHello, cert = peerCert),
                    isServer = false,
                    opening = null,
                    ioDispatcher = ioDispatcher,
                )
            } catch (e: CancellationException) {
                closeQuietly(rawSocket)
                throw e
            } catch (e: ConnectError) {
                closeQuietly(rawSocket)
                throw e
            } finally {
                handle.dispose()
            }
        }

    private fun connectAndHandshake(
        rawSocket: Socket,
        address: String,
        port: Int,
        sslContext: SSLContext,
        socketBinder: SocketBinder,
        openingTimeoutMs: Int,
    ): SSLSocket {
        val ip = parseStrictIpv4(address, "địa chỉ")
        try {
            socketBinder.bind(rawSocket)
            rawSocket.soTimeout = openingTimeoutMs
            rawSocket.connect(InetSocketAddress(ip, port), openingTimeoutMs)
            val sslSocket = sslContext.socketFactory.createSocket(rawSocket, address, port, true) as SSLSocket
            TlsConfig.configureSocket(sslSocket, isClient = true)
            sslSocket.soTimeout = openingTimeoutMs
            sslSocket.startHandshake()
            sslSocket.session.invalidate()
            return sslSocket
        } catch (e: SocketTimeoutException) {
            throw Unreachable("hết giờ kết nối TCP/TLS", address, e)
        } catch (e: IOException) {
            if (hasCause<PinnedCertException>(e)) {
                throw IdentityMismatch("chứng chỉ của máy kia khác chứng chỉ đã lưu", address, cause = e)
            }
            throw Unreachable("không mở được TCP/TLS: ${e.javaClass.simpleName}", address, e)
        }
    }

    private fun verifyServerIdentity(
        sslSocket: SSLSocket,
        address: String,
        expectedFingerprint: String?,
    ): PeerCert {
        val peerCert =
            try {
                TlsConfig.extractPeerCertOrNull(sslSocket)
            } catch (e: Exception) {
                throw IdentityMismatch("chứng chỉ của máy kia không hợp lệ", address, cause = e)
            }
                ?: throw IdentityMismatch("máy kia không gửi chứng chỉ", address)
        if (expectedFingerprint != null) {
            try {
                TlsConfig.verifyFingerprint(peerCert.fingerprint, expectedFingerprint)
            } catch (e: FingerprintMismatch) {
                throw IdentityMismatch("fingerprint khác giá trị đã lưu", address, peerCert.fingerprint, e)
            }
        }
        return peerCert
    }

    private fun exchangeOpeningHello(
        sslSocket: SSLSocket,
        helloFrame: ByteArray,
        address: String,
        peerCert: PeerCert,
    ): Hello {
        val obj =
            try {
                sslSocket.outputStream.write(helloFrame)
                sslSocket.outputStream.flush()
                readFramedJsonObject(sslSocket.inputStream, Framing.MAX_PAIRING_MESSAGE_SIZE)
                    ?: throw Rejected("máy kia đóng kết nối trước hello", address)
            } catch (e: Rejected) {
                throw e
            } catch (e: FramingError) {
                throw Unreachable("máy kia không nói giao thức ZCL Teleport", address, e)
            } catch (e: SocketTimeoutException) {
                throw Unreachable("hết giờ chờ hello", address, e)
            } catch (e: IOException) {
                throw Rejected("máy kia đóng kết nối trước hello: ${e.javaClass.simpleName}", address, e)
            }
        val otherProto = detectOtherProtocol(obj)
        if (otherProto != null) {
            throw VersionMismatch("máy kia dùng phiên bản giao thức khác", address, otherProto)
        }
        val parsed =
            try {
                Messages.parseMessage(obj)
            } catch (e: MessageError) {
                throw Unreachable("hello của máy kia không hợp lệ", address, e)
            }
        if (parsed !is Hello) {
            throw Unreachable("máy kia không gửi hello", address)
        }
        if (parsed.deviceId != peerCert.deviceId) {
            throw IdentityMismatch("CN của chứng chỉ khác hello.device_id", address, peerCert.fingerprint)
        }
        return parsed
    }
}

internal fun detectOtherProtocol(obj: JsonObject): Int? {
    val msgType = (obj["type"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null
    if (msgType != Hello.TYPE) {
        return null
    }
    val protoEl = obj["protocol"] as? JsonPrimitive ?: return null
    if (protoEl.isString) {
        return null
    }
    val proto = protoEl.intOrNull ?: return null
    return if (proto != io.github.tungkernel.teleport.core.ProtocolConstants.PROTOCOL_VERSION) proto else null
}

internal fun parseStrictIpv4(
    value: String,
    fieldName: String,
): Inet4Address {
    val parts = value.split('.')
    require(parts.size == IPV4_OCTETS) { "$fieldName phải là IPv4 dạng chấm: $value" }
    val bytes = ByteArray(IPV4_OCTETS)
    for (i in 0 until IPV4_OCTETS) {
        val part = parts[i]
        require(part.isNotEmpty() && part.all { it in '0'..'9' }) {
            "$fieldName phải là IPv4 dạng chấm: $value"
        }
        require(part.length == 1 || part[0] != '0') {
            "$fieldName không được có số 0 đứng đầu: $value"
        }
        val num = part.toInt()
        require(num in 0..OCTET_MAX) { "$fieldName vượt ngưỡng byte: $value" }
        bytes[i] = num.toByte()
    }
    return InetAddress.getByAddress(bytes) as Inet4Address
}

private fun validateAddresses(addresses: List<String>): List<String> {
    require(addresses.size in 1..Discovery.MAX_ADDRESSES) {
        "addresses phải có 1–${Discovery.MAX_ADDRESSES} địa chỉ"
    }
    val result = ArrayList<String>(addresses.size)
    for (addr in addresses) {
        val ip = parseStrictIpv4(addr, "địa chỉ")
        if (isAddressDialable(ip) && addr !in result) {
            result.add(addr)
        }
    }
    require(result.isNotEmpty()) { "không có địa chỉ nào kết nối tới được" }
    return result
}

private fun isAddressDialable(ip: Inet4Address): Boolean {
    if (ip.isAnyLocalAddress || ip.isMulticastAddress) {
        return false
    }
    return ip.hostAddress != BROADCAST_IPV4
}

private fun validatePort(
    port: Int,
    minPort: Int,
) {
    require(port in minPort..MAX_PORT_VALUE) { "port phải trong $minPort..$MAX_PORT_VALUE" }
}

private fun closeQuietly(socket: Socket) {
    try {
        socket.close()
    } catch (_: IOException) {
        // Bỏ qua lỗi khi dọn socket.
    }
}

private inline fun <reified T : Throwable> hasCause(err: Throwable): Boolean {
    var cur: Throwable? = err
    while (cur != null) {
        if (cur is T) {
            return true
        }
        cur = cur.cause
    }
    return false
}

private const val IPV4_OCTETS = 4
private const val OCTET_MAX = 255
private const val MAX_PORT_VALUE = 65535
private const val BROADCAST_IPV4 = "255.255.255.255"
