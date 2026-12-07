package io.github.tungkernel.teleport.trust

import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.PairingCode
import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.core.toHexLower
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import org.bouncycastle.asn1.ASN1Encoding
import org.bouncycastle.asn1.ASN1ObjectIdentifier
import org.bouncycastle.asn1.nist.NISTObjectIdentifiers
import org.bouncycastle.asn1.sec.SECObjectIdentifiers
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x500.X500NameBuilder
import org.bouncycastle.asn1.x500.style.BCStyle
import org.bouncycastle.asn1.x500.style.IETFUtils
import org.bouncycastle.asn1.x509.AlgorithmIdentifier
import org.bouncycastle.asn1.x509.BasicConstraints
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.asn1.x509.SubjectPublicKeyInfo
import org.bouncycastle.asn1.x9.ECNamedCurveTable
import org.bouncycastle.asn1.x9.X962Parameters
import org.bouncycastle.asn1.x9.X9ObjectIdentifiers
import org.bouncycastle.cert.X509CertificateHolder
import org.bouncycastle.cert.X509v3CertificateBuilder
import org.bouncycastle.crypto.digests.SHA256Digest
import org.bouncycastle.crypto.generators.ECKeyPairGenerator
import org.bouncycastle.crypto.params.ECKeyGenerationParameters
import org.bouncycastle.crypto.params.ECNamedDomainParameters
import org.bouncycastle.crypto.params.ECPrivateKeyParameters
import org.bouncycastle.crypto.params.ECPublicKeyParameters
import org.bouncycastle.crypto.signers.ECDSASigner
import org.bouncycastle.crypto.signers.HMacDSAKCalculator
import org.bouncycastle.crypto.util.PrivateKeyFactory
import org.bouncycastle.crypto.util.PrivateKeyInfoFactory
import org.bouncycastle.crypto.util.PublicKeyFactory
import org.bouncycastle.crypto.util.SubjectPublicKeyInfoFactory
import org.bouncycastle.operator.DefaultDigestAlgorithmIdentifierFinder
import org.bouncycastle.operator.bc.BcECContentSignerBuilder
import org.bouncycastle.operator.bc.BcECContentVerifierProviderBuilder
import org.bouncycastle.util.io.pem.PemObject
import org.bouncycastle.util.io.pem.PemReader
import org.bouncycastle.util.io.pem.PemWriter
import java.io.File
import java.io.StringReader
import java.io.StringWriter
import java.math.BigInteger
import java.security.MessageDigest
import java.security.SecureRandom
import java.time.Instant
import java.util.Date
import java.util.Locale
import java.util.UUID

class InvalidCertificate(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)

class IdentityError(message: String, cause: Throwable? = null) : Exception(message, cause)

data class Identity(
    val deviceId: String,
    val certFile: File,
    val keyFile: File,
    val fingerprint: String,
    val certDer: ByteArray,
    val certPem: String,
) {
    val shortFingerprint: String
        get() = DeviceIdentity.formatFingerprint(fingerprint.substring(0, SHORT_FP_HEX_LEN))

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is Identity) return false
        return deviceId == other.deviceId &&
            certFile == other.certFile &&
            keyFile == other.keyFile &&
            fingerprint == other.fingerprint &&
            certDer.contentEquals(other.certDer) &&
            certPem == other.certPem
    }

    override fun hashCode(): Int {
        var result = deviceId.hashCode()
        result = 31 * result + certFile.hashCode()
        result = 31 * result + keyFile.hashCode()
        result = 31 * result + fingerprint.hashCode()
        result = 31 * result + certDer.contentHashCode()
        result = 31 * result + certPem.hashCode()
        return result
    }

    companion object {
        private const val SHORT_FP_HEX_LEN = 16
    }
}

data class PeerCert(
    val deviceId: String,
    val fingerprint: String,
    val der: ByteArray,
    val pem: String,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is PeerCert) return false
        return deviceId == other.deviceId &&
            fingerprint == other.fingerprint &&
            der.contentEquals(other.der) &&
            pem == other.pem
    }

    override fun hashCode(): Int {
        var result = deviceId.hashCode()
        result = 31 * result + fingerprint.hashCode()
        result = 31 * result + der.contentHashCode()
        result = 31 * result + pem.hashCode()
        return result
    }
}

class PairingSigner internal constructor(
    private val privateKey: ECPrivateKeyParameters,
    val deviceId: String,
) {
    fun sign(payload: ByteArray): ByteArray {
        val digest = MessageDigest.getInstance("SHA-256").digest(payload)
        val signer = ECDSASigner(HMacDSAKCalculator(SHA256Digest()))
        signer.init(true, privateKey)
        val components = signer.generateSignature(digest)
        val r = toFixedScalar(components[0])
        val s = toFixedScalar(components[1])
        return r + s
    }

    override fun toString(): String = "PairingSigner(deviceId=$deviceId)"

    private fun toFixedScalar(value: BigInteger): ByteArray {
        val raw = value.toByteArray()
        val out = ByteArray(SCALAR_SIZE)
        if (raw.size == SCALAR_SIZE) {
            raw.copyInto(out)
        } else if (raw.size > SCALAR_SIZE) {
            raw.copyInto(out, destinationOffset = 0, startIndex = raw.size - SCALAR_SIZE, endIndex = raw.size)
        } else {
            raw.copyInto(out, destinationOffset = SCALAR_SIZE - raw.size)
        }
        return out
    }
}

private const val SCALAR_SIZE = PairingCode.PROOF_SIGNATURE_SIZE / 2

/** Quản lý danh tính thiết bị ECDSA P-256 + chứng chỉ X.509 v3 tự ký dùng BouncyCastle. */
object DeviceIdentity {
    const val CERT_FILE: String = "device.crt"
    const val KEY_FILE: String = "device.key.enc"
    const val CN_PREFIX: String = ProtocolConstants.CN_PREFIX
    const val MAX_PEM_LEN: Int = MessageRules.MAX_CERT_PEM_LEN

    private const val PEM_BEGIN = "-----BEGIN CERTIFICATE-----"
    private const val PEM_END = "-----END CERTIFICATE-----"
    private const val ASCII_LIMIT = 128
    private const val SERIAL_BITS = 159
    private const val HEX_RADIX = 16
    private const val X509_VERSION_V3 = 3
    private const val BYTE_MASK = 0xFF
    private val CN_REGEX = Regex("${Regex.escape(CN_PREFIX)}[0-9a-f]{32}")
    private val NETSCAPE_CERT_TYPE = ASN1ObjectIdentifier("2.16.840.1.113730.1.1")
    private val P256_ORDER = BigInteger("FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551", HEX_RADIX)
    private val NOT_BEFORE: Date = Date.from(Instant.parse("2000-01-01T00:00:00Z"))
    private val NOT_AFTER: Date = Date.from(Instant.parse("9999-12-31T23:59:59Z"))

    private val P256_CURVE = ECNamedCurveTable.getByName("secp256r1")
    private val P256_DOMAIN =
        ECNamedDomainParameters(
            SECObjectIdentifiers.secp256r1,
            P256_CURVE.curve,
            P256_CURVE.g,
            P256_CURVE.n,
            P256_CURVE.h,
            P256_CURVE.seed,
        )
    private val RANDOM = SecureRandom()

    fun fingerprintOfDer(der: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(der).toHexLower()

    fun formatFingerprint(hexFp: String): String = hexFp.uppercase(Locale.ROOT).chunked(2).joinToString(":")

    fun peerCertFromPem(pem: String): PeerCert {
        if (pem.length > MAX_PEM_LEN) {
            throw InvalidCertificate("chứng chỉ PEM dài quá $MAX_PEM_LEN ký tự")
        }
        if (!pem.all { it.code < ASCII_LIMIT }) {
            throw InvalidCertificate("chứng chỉ PEM chỉ được chứa ký tự ASCII")
        }
        val body = pem.trim()
        val hasSingleBlock =
            body.startsWith(PEM_BEGIN) &&
                body.endsWith(PEM_END) &&
                countOccurrences(body, "-----BEGIN") == 1 &&
                countOccurrences(body, "-----END") == 1
        if (!hasSingleBlock) {
            throw InvalidCertificate("cần đúng một khối CERTIFICATE")
        }
        val holder = parsePemHolder(body)
        return validateHolder(holder)
    }

    fun peerCertFromDer(der: ByteArray): PeerCert {
        if (der.size > MAX_PEM_LEN) {
            throw InvalidCertificate("chứng chỉ DER dài quá $MAX_PEM_LEN byte")
        }
        val holder =
            try {
                X509CertificateHolder(der)
            } catch (e: Exception) {
                throw InvalidCertificate("không phân tích được chứng chỉ DER", e)
            }
        return validateHolder(holder)
    }

    fun loadOrCreateIdentity(
        configDir: File,
        keyWrapper: PrivateKeyWrapper,
    ): Identity {
        if (!configDir.exists() && !configDir.mkdirs() && !configDir.exists()) {
            throw IdentityError("không tạo được thư mục danh tính: $configDir")
        }
        val certFile = File(configDir, CERT_FILE)
        val keyFile = File(configDir, KEY_FILE)
        val hasCert = certFile.exists()
        val hasKey = keyFile.exists()
        if (!hasCert && !hasKey) {
            if (mayHavePairings(File(configDir, TrustStore.TRUSTED_FILE))) {
                throw identityError(
                    configDir,
                    "không có danh tính nhưng ${TrustStore.TRUSTED_FILE} vẫn còn thiết bị",
                )
            }
            createIdentity(certFile, keyFile, keyWrapper)
        }
        return loadIdentity(configDir, certFile, keyFile, keyWrapper)
    }

    fun loadPairingSigner(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
    ): PairingSigner {
        val privateKey = loadValidatedPrivateKey(identity, keyWrapper)
        return PairingSigner(privateKey, identity.deviceId)
    }

    fun unwrapPrivateKeyPkcs8(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
    ): ByteArray {
        val privateKey = loadValidatedPrivateKey(identity, keyWrapper)
        return PrivateKeyInfoFactory.createPrivateKeyInfo(privateKey).getEncoded(ASN1Encoding.DER)
    }

    private fun loadValidatedPrivateKey(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
    ): ECPrivateKeyParameters {
        val configDir = identity.keyFile.parentFile ?: File(".")
        val certText = readCertText(configDir, identity.certFile)
        val keyWrapped = readKeyBytes(configDir, identity.keyFile)
        val peer =
            try {
                peerCertFromPem(certText)
            } catch (e: InvalidCertificate) {
                throw identityError(configDir, "$CERT_FILE: ${e.message}", e)
            }
        if (peer.fingerprint != identity.fingerprint) {
            throw identityError(configDir, "$CERT_FILE đã đổi từ lúc nạp danh tính")
        }
        val holder = parsePemHolder(certText.trim())
        return unwrapAndCheckKey(configDir, keyWrapped, keyWrapper, holder)
    }

    fun signPayload(
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
        payload: ByteArray,
    ): ByteArray {
        return loadPairingSigner(identity, keyWrapper).sign(payload)
    }

    fun verifyPairingProof(
        peer: PeerCert,
        payload: ByteArray,
        signature: ByteArray,
    ): Boolean {
        if (signature.size != PairingCode.PROOF_SIGNATURE_SIZE) {
            return false
        }
        return try {
            val r = BigInteger(1, signature.copyOfRange(0, SCALAR_SIZE))
            val s = BigInteger(1, signature.copyOfRange(SCALAR_SIZE, PairingCode.PROOF_SIGNATURE_SIZE))
            if (r <= BigInteger.ZERO || r >= P256_ORDER || s <= BigInteger.ZERO || s >= P256_ORDER) {
                return false
            }
            val holder = parsePemHolder(peer.pem.trim())
            if (fingerprintOfDer(holder.encoded) != peer.fingerprint) {
                return false
            }
            val pubKey =
                PublicKeyFactory.createKey(holder.subjectPublicKeyInfo) as? ECPublicKeyParameters
                    ?: return false
            if (!isP256Spki(holder.subjectPublicKeyInfo)) {
                return false
            }
            val hash = MessageDigest.getInstance("SHA-256").digest(payload)
            val verifier = ECDSASigner()
            verifier.init(false, pubKey)
            verifier.verifySignature(hash, r, s)
        } catch (_: Exception) {
            false
        }
    }

    fun verifySignature(
        peer: PeerCert,
        payload: ByteArray,
        signature: ByteArray,
    ): Boolean {
        return verifyPairingProof(peer, payload, signature)
    }

    private fun createIdentity(
        certFile: File,
        keyFile: File,
        keyWrapper: PrivateKeyWrapper,
    ) {
        val generator = ECKeyPairGenerator()
        generator.init(ECKeyGenerationParameters(P256_DOMAIN, RANDOM))
        val pair = generator.generateKeyPair()
        val priv = pair.private as ECPrivateKeyParameters
        val pub = pair.public as ECPublicKeyParameters

        val deviceId = UUID.randomUUID().toString().replace("-", "")
        val subject: X500Name =
            X500NameBuilder(BCStyle.INSTANCE)
                .addRDN(BCStyle.CN, CN_PREFIX + deviceId)
                .build()
        val serial = BigInteger(SERIAL_BITS, RANDOM).max(BigInteger.ONE)
        val spki = SubjectPublicKeyInfoFactory.createSubjectPublicKeyInfo(pub)
        val sigAlgId = AlgorithmIdentifier(X9ObjectIdentifiers.ecdsa_with_SHA256)
        val digAlgId = AlgorithmIdentifier(NISTObjectIdentifiers.id_sha256)
        val signer = BcECContentSignerBuilder(sigAlgId, digAlgId).build(priv)
        val holder =
            X509v3CertificateBuilder(subject, serial, NOT_BEFORE, NOT_AFTER, subject, spki)
                .build(signer)

        val certPem = encodePem(holder.encoded)
        val privPkcs8 = PrivateKeyInfoFactory.createPrivateKeyInfo(priv).getEncoded(ASN1Encoding.DER)
        val wrappedKey =
            try {
                keyWrapper.wrap(privPkcs8)
            } catch (e: Exception) {
                throw IdentityError("không mã hóa bọc được khóa riêng", e)
            }
        AtomicFile.writeAtomic(keyFile, wrappedKey)
        AtomicFile.writeAtomic(certFile, certPem.toByteArray(Charsets.US_ASCII))
    }

    private fun loadIdentity(
        configDir: File,
        certFile: File,
        keyFile: File,
        keyWrapper: PrivateKeyWrapper,
    ): Identity {
        if (!certFile.exists()) throw identityError(configDir, "không có $CERT_FILE")
        if (!keyFile.exists()) throw identityError(configDir, "không có $KEY_FILE")
        val certText = readCertText(configDir, certFile)
        val wrappedKey = readKeyBytes(configDir, keyFile)
        val peer =
            try {
                peerCertFromPem(certText)
            } catch (e: InvalidCertificate) {
                throw identityError(configDir, "$CERT_FILE: ${e.message}", e)
            }
        val holder = parsePemHolder(certText.trim())
        unwrapAndCheckKey(configDir, wrappedKey, keyWrapper, holder)
        return Identity(
            deviceId = peer.deviceId,
            certFile = certFile,
            keyFile = keyFile,
            fingerprint = peer.fingerprint,
            certDer = peer.der,
            certPem = peer.pem,
        )
    }

    private fun readCertText(
        configDir: File,
        certFile: File,
    ): String {
        return try {
            val raw = certFile.readBytes()
            if (raw.any { (it.toInt() and BYTE_MASK) >= ASCII_LIMIT }) {
                throw identityError(configDir, "$CERT_FILE chứa ký tự không phải ASCII")
            }
            String(raw, Charsets.US_ASCII)
        } catch (e: IdentityError) {
            throw e
        } catch (e: Exception) {
            throw identityError(configDir, "không đọc được $CERT_FILE: ${e.message}", e)
        }
    }

    private fun readKeyBytes(
        configDir: File,
        keyFile: File,
    ): ByteArray {
        return try {
            keyFile.readBytes()
        } catch (e: Exception) {
            throw identityError(configDir, "không đọc được $KEY_FILE: ${e.message}", e)
        }
    }

    private fun unwrapAndCheckKey(
        configDir: File,
        wrappedKey: ByteArray,
        keyWrapper: PrivateKeyWrapper,
        holder: X509CertificateHolder,
    ): ECPrivateKeyParameters {
        val pkcs8 =
            try {
                keyWrapper.unwrap(wrappedKey)
            } catch (e: Exception) {
                throw identityError(configDir, "không giải bọc được $KEY_FILE", e)
            }
        val priv =
            try {
                PrivateKeyFactory.createKey(pkcs8) as? ECPrivateKeyParameters
                    ?: throw identityError(configDir, "$KEY_FILE không phải khóa EC")
            } catch (e: IdentityError) {
                throw e
            } catch (e: Exception) {
                throw identityError(configDir, "$KEY_FILE không phải khóa PKCS8 hợp lệ", e)
            }
        val expectedPub =
            try {
                PublicKeyFactory.createKey(holder.subjectPublicKeyInfo) as? ECPublicKeyParameters
                    ?: throw identityError(configDir, "$CERT_FILE không phải khóa công khai EC")
            } catch (e: IdentityError) {
                throw e
            } catch (e: Exception) {
                throw identityError(configDir, "$CERT_FILE có khóa công khai lỗi", e)
            }
        if (priv.parameters.curve != expectedPub.parameters.curve ||
            priv.parameters.n != P256_DOMAIN.n
        ) {
            throw identityError(configDir, "$KEY_FILE không phải khóa ECDSA P-256")
        }
        val derivedQ = P256_DOMAIN.g.multiply(priv.d).normalize()
        val expectedQ = expectedPub.q.normalize()
        val samePoint =
            derivedQ.affineXCoord.toBigInteger() == expectedQ.affineXCoord.toBigInteger() &&
                derivedQ.affineYCoord.toBigInteger() == expectedQ.affineYCoord.toBigInteger()
        if (!samePoint) {
            throw identityError(configDir, "$KEY_FILE không khớp $CERT_FILE")
        }
        return priv
    }

    private fun parsePemHolder(body: String): X509CertificateHolder =
        try {
            val obj =
                PemReader(StringReader(body)).use { it.readPemObject() }
                    ?: throw InvalidCertificate("không đọc được khối PEM")
            if (obj.type != "CERTIFICATE") {
                throw InvalidCertificate("PEM phải có nhãn CERTIFICATE")
            }
            X509CertificateHolder(obj.content)
        } catch (e: InvalidCertificate) {
            throw e
        } catch (e: Exception) {
            throw InvalidCertificate("không phân tích được chứng chỉ PEM", e)
        }

    private fun validateHolder(holder: X509CertificateHolder): PeerCert {
        try {
            if (holder.versionNumber != X509_VERSION_V3) {
                throw InvalidCertificate("chứng chỉ phải là X.509 v3")
            }
            val cnRdns = holder.subject.getRDNs(BCStyle.CN)
            if (cnRdns.size != 1 || cnRdns[0].isMultiValued || cnRdns[0].first.type != BCStyle.CN) {
                throw InvalidCertificate("subject phải có đúng một CN")
            }
            val cn = IETFUtils.valueToString(cnRdns[0].first.value)
            if (!CN_REGEX.matches(cn)) {
                throw InvalidCertificate("CN phải có dạng teleport-<32 ký tự hex thường>")
            }
            if (holder.issuer != holder.subject) {
                throw InvalidCertificate("chứng chỉ phải tự ký (issuer trùng subject)")
            }
            if (holder.signatureAlgorithm.algorithm != X9ObjectIdentifiers.ecdsa_with_SHA256) {
                throw InvalidCertificate("chữ ký phải là ECDSA-SHA256")
            }
            if (!isP256Spki(holder.subjectPublicKeyInfo)) {
                throw InvalidCertificate("khóa phải là ECDSA P-256")
            }
            rejectCaMarkers(holder)
            val pubParam = PublicKeyFactory.createKey(holder.subjectPublicKeyInfo)
            val verifierProvider =
                BcECContentVerifierProviderBuilder(DefaultDigestAlgorithmIdentifierFinder()).build(pubParam)
            if (!holder.isSignatureValid(verifierProvider)) {
                throw InvalidCertificate("chữ ký tự ký của chứng chỉ không hợp lệ")
            }
            val der = holder.encoded
            val pem = encodePem(der)
            if (pem.length > MAX_PEM_LEN) {
                throw InvalidCertificate("chứng chỉ PEM dài quá $MAX_PEM_LEN ký tự")
            }
            return PeerCert(
                deviceId = cn.removePrefix(CN_PREFIX),
                fingerprint = fingerprintOfDer(der),
                der = der,
                pem = pem,
            )
        } catch (e: InvalidCertificate) {
            throw e
        } catch (e: Exception) {
            throw InvalidCertificate("chứng chỉ không hợp lệ hoặc chữ ký tự ký sai", e)
        }
    }

    private fun isP256Spki(spki: SubjectPublicKeyInfo): Boolean {
        if (spki.algorithm.algorithm != X9ObjectIdentifiers.id_ecPublicKey) {
            return false
        }
        val params = X962Parameters.getInstance(spki.algorithm.parameters)
        return params.isNamedCurve && params.parameters == SECObjectIdentifiers.secp256r1
    }

    private fun rejectCaMarkers(holder: X509CertificateHolder) {
        val ext = holder.extensions ?: return
        val bc = BasicConstraints.fromExtensions(ext)
        if (bc != null && bc.isCA) {
            throw InvalidCertificate("không nhận chứng chỉ CA (BasicConstraints CA=true)")
        }
        val ku = KeyUsage.fromExtensions(ext)
        if (ku != null && (ku.hasUsages(KeyUsage.keyCertSign) || ku.hasUsages(KeyUsage.cRLSign))) {
            throw InvalidCertificate("không nhận chứng chỉ CA (KeyUsage keyCertSign/cRLSign)")
        }
        if (ext.getExtension(NETSCAPE_CERT_TYPE) != null) {
            throw InvalidCertificate("không nhận chứng chỉ có extension Netscape Cert Type")
        }
    }

    private fun encodePem(der: ByteArray): String {
        val writer = StringWriter()
        PemWriter(writer).use { it.writeObject(PemObject("CERTIFICATE", der)) }
        return writer.toString().replace("\r\n", "\n")
    }

    private fun mayHavePairings(trustedFile: File): Boolean {
        if (!trustedFile.exists()) {
            return false
        }
        return try {
            val text = trustedFile.readText(Charsets.UTF_8).removePrefix("\uFEFF")
            val obj = Json.parseToJsonElement(text) as? JsonObject ?: return true
            val devices = obj["devices"] as? JsonArray ?: return true
            devices.isNotEmpty()
        } catch (_: Exception) {
            true
        }
    }

    private fun identityError(
        configDir: File,
        detail: String,
        cause: Throwable? = null,
    ): IdentityError {
        return IdentityError(
            "Danh tính thiết bị trong $configDir bị hỏng hoặc thiếu ($detail). " +
                "Nếu muốn tạo danh tính mới, hãy xóa $CERT_FILE, $KEY_FILE và ${TrustStore.TRUSTED_FILE}.",
            cause,
        )
    }

    private fun countOccurrences(
        haystack: String,
        needle: String,
    ): Int {
        var count = 0
        var idx = 0
        while (true) {
            val found = haystack.indexOf(needle, idx)
            if (found < 0) return count
            count += 1
            idx = found + needle.length
        }
    }
}
