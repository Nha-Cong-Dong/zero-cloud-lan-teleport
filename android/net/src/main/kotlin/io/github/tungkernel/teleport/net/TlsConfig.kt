package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import java.io.ByteArrayInputStream
import java.net.Socket
import java.security.KeyFactory
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.security.spec.PKCS8EncodedKeySpec
import javax.net.ssl.KeyManager
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLEngine
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManager
import javax.net.ssl.X509ExtendedTrustManager

/** Lỗi ghim chứng chỉ máy kia không khớp hoặc không hợp lệ. */
internal class PinnedCertException(message: String) : CertificateException(message)

/** Lỗi lệch fingerprint chứng chỉ. */
class FingerprintMismatch(message: String) : Exception(message)

/**
 * TrustManager ghim đúng chứng chỉ tự ký theo SHA-256 DER (`NO_CHECK_TIME`).
 *
 * Tuyệt đối không gọi `checkValidity()` và không bao giờ rơi về kho CA hệ thống.
 */
internal class PinnedDerTrustManager(
    allowedFingerprints: Set<String>,
) : X509ExtendedTrustManager() {
    private val allowed = allowedFingerprints.toHashSet()

    override fun checkClientTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
    ) {
        verifyChain(chain)
    }

    override fun checkServerTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
    ) {
        verifyChain(chain)
    }

    override fun checkClientTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        socket: Socket?,
    ) {
        verifyChain(chain)
    }

    override fun checkServerTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        socket: Socket?,
    ) {
        verifyChain(chain)
    }

    override fun checkClientTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        engine: SSLEngine?,
    ) {
        verifyChain(chain)
    }

    override fun checkServerTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        engine: SSLEngine?,
    ) {
        verifyChain(chain)
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()

    private fun verifyChain(chain: Array<out X509Certificate>?) {
        if (chain == null || chain.size != 1) {
            throw PinnedCertException("cần đúng một chứng chỉ tự ký")
        }
        val der = chain[0].encoded
        val peer =
            try {
                DeviceIdentity.peerCertFromDer(der)
            } catch (e: Exception) {
                throw PinnedCertException("chứng chỉ thiết bị không hợp lệ").initCause(e)
            }
        if (peer.fingerprint !in allowed) {
            throw PinnedCertException("chứng chỉ không nằm trong danh sách tin cậy")
        }
    }
}

/** TrustManager dùng riêng cho kết nối ghép đôi ẩn danh (xác thực qua mã 6 số ở tầng trên). */
internal object AcceptAnyTrustManager : X509ExtendedTrustManager() {
    override fun checkClientTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
    ) {
        throw CertificateException("AcceptAnyTrustManager chỉ dùng phía client ẩn danh")
    }

    override fun checkServerTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
    ) {
        if (chain.isNullOrEmpty()) {
            throw CertificateException("server không gửi chứng chỉ")
        }
    }

    override fun checkClientTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        socket: Socket?,
    ) = checkClientTrusted(chain, authType)

    override fun checkServerTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        socket: Socket?,
    ) = checkServerTrusted(chain, authType)

    override fun checkClientTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        engine: SSLEngine?,
    ) = checkClientTrusted(chain, authType)

    override fun checkServerTrusted(
        chain: Array<out X509Certificate>?,
        authType: String?,
        engine: SSLEngine?,
    ) = checkServerTrusted(chain, authType)

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

/** Xây dựng `SSLContext` TLS 1.3 riêng cho từng phiên/trạng thái tin cậy (không tái sử dụng session). */
object TlsConfig {
    private const val TLS_VERSION = "TLSv1.3"
    private const val CERT_TYPE = "X.509"
    private const val EC_ALGORITHM = "EC"
    private const val KEY_ALIAS = "teleport"
    private const val FINGERPRINT_HEX_LEN = 64
    private const val NO_SESSION_CACHE_TIMEOUT_SEC = 1
    private val HEX64_REGEX = Regex("[0-9a-f]{$FINGERPRINT_HEX_LEN}")
    private val EMPTY_PASSWORD = CharArray(0)

    /** So sánh hai fingerprint 64 ký tự hex thường trong thời gian không đổi. */
    fun verifyFingerprint(
        actualFp: String,
        expectedFp: String,
    ) {
        if (!HEX64_REGEX.matches(actualFp) || !HEX64_REGEX.matches(expectedFp)) {
            throw FingerprintMismatch("fingerprint phải là đúng $FINGERPRINT_HEX_LEN ký tự hex thường")
        }
        val a = actualFp.toByteArray(Charsets.US_ASCII)
        val b = expectedFp.toByteArray(Charsets.US_ASCII)
        if (!MessageDigest.isEqual(a, b)) {
            throw FingerprintMismatch("fingerprint máy bên kia không khớp giá trị đã lưu")
        }
    }

    /** Context phía server cho cổng lắng nghe dùng danh sách chứng chỉ tin cậy hiện tại. */
    fun serverContext(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
        trustedCerts: Collection<PeerCert>,
    ): SSLContext {
        val km = buildKeyManagers(identity, keyWrapper)
        val fps = trustedCerts.mapTo(HashSet(trustedCerts.size)) { it.fingerprint }
        val tm: Array<TrustManager> = arrayOf(PinnedDerTrustManager(fps))
        return SSLContext.getInstance(TLS_VERSION).apply {
            init(km, tm, SecureRandom())
            // JSSE coi sessionCacheSize = 0 là không giới hạn; đặt 1 + timeout 1s và invalidate ngay sau handshake.
            serverSessionContext.sessionCacheSize = 1
            serverSessionContext.sessionTimeout = NO_SESSION_CACHE_TIMEOUT_SEC
        }
    }

    /** Context phía client tới thiết bị tin cậy: chỉ nhận đúng chứng chỉ [serverCert]. */
    fun trustedClientContext(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
        serverCert: PeerCert,
    ): SSLContext {
        val km = buildKeyManagers(identity, keyWrapper)
        val tm: Array<TrustManager> = arrayOf(PinnedDerTrustManager(setOf(serverCert.fingerprint)))
        return SSLContext.getInstance(TLS_VERSION).apply {
            init(km, tm, SecureRandom())
            clientSessionContext.sessionCacheSize = 1
            clientSessionContext.sessionTimeout = NO_SESSION_CACHE_TIMEOUT_SEC
        }
    }

    /** Context phía client ẩn danh để ghép đôi (không gửi chứng chỉ local). */
    fun anonymousClientContext(): SSLContext {
        val tm: Array<TrustManager> = arrayOf(AcceptAnyTrustManager)
        return SSLContext.getInstance(TLS_VERSION).apply {
            init(null, tm, SecureRandom())
            clientSessionContext.sessionCacheSize = 1
            clientSessionContext.sessionTimeout = NO_SESSION_CACHE_TIMEOUT_SEC
        }
    }

    /** Cấu hình socket TLS 1.3 bắt buộc trước khi bắt tay. */
    fun configureSocket(
        socket: SSLSocket,
        isClient: Boolean,
        wantClientAuth: Boolean = false,
        needClientAuth: Boolean = false,
    ) {
        socket.enabledProtocols = arrayOf(TLS_VERSION)
        socket.useClientMode = isClient
        if (!isClient) {
            if (needClientAuth) {
                socket.needClientAuth = true
            } else if (wantClientAuth) {
                socket.wantClientAuth = true
            }
        }
    }

    internal fun extractPeerCertOrNull(socket: SSLSocket): PeerCert? {
        val certs =
            try {
                socket.session.peerCertificates
            } catch (_: Exception) {
                return null
            }
        if (certs.isEmpty()) {
            return null
        }
        return DeviceIdentity.peerCertFromDer(certs[0].encoded)
    }

    private fun buildKeyManagers(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
    ): Array<KeyManager> {
        val cf = CertificateFactory.getInstance(CERT_TYPE)
        val cert = cf.generateCertificate(ByteArrayInputStream(identity.certDer))
        val pkcs8 = DeviceIdentity.unwrapPrivateKeyPkcs8(identity, keyWrapper)
        val privateKey = KeyFactory.getInstance(EC_ALGORITHM).generatePrivate(PKCS8EncodedKeySpec(pkcs8))
        val ksType =
            try {
                KeyStore.getDefaultType()
            } catch (_: Exception) {
                "PKCS12"
            }
        val keyStore = KeyStore.getInstance(ksType)
        keyStore.load(null, null)
        keyStore.setKeyEntry(KEY_ALIAS, privateKey, EMPTY_PASSWORD, arrayOf(cert))
        val kmf = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        kmf.init(keyStore, EMPTY_PASSWORD)
        return kmf.keyManagers
    }
}
