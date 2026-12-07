package io.github.tungkernel.teleport.trust

import io.github.tungkernel.teleport.core.PairingCode
import org.bouncycastle.asn1.ASN1Encoding
import org.bouncycastle.asn1.ASN1ObjectIdentifier
import org.bouncycastle.asn1.DEROctetString
import org.bouncycastle.asn1.nist.NISTObjectIdentifiers
import org.bouncycastle.asn1.sec.SECObjectIdentifiers
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x509.AlgorithmIdentifier
import org.bouncycastle.asn1.x509.BasicConstraints
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.asn1.x9.ECNamedCurveTable
import org.bouncycastle.asn1.x9.X9ObjectIdentifiers
import org.bouncycastle.cert.X509v3CertificateBuilder
import org.bouncycastle.crypto.generators.ECKeyPairGenerator
import org.bouncycastle.crypto.params.ECKeyGenerationParameters
import org.bouncycastle.crypto.params.ECNamedDomainParameters
import org.bouncycastle.crypto.params.ECPrivateKeyParameters
import org.bouncycastle.crypto.params.ECPublicKeyParameters
import org.bouncycastle.crypto.util.SubjectPublicKeyInfoFactory
import org.bouncycastle.operator.bc.BcECContentSignerBuilder
import org.bouncycastle.util.io.pem.PemObject
import org.bouncycastle.util.io.pem.PemWriter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.StringWriter
import java.math.BigInteger
import java.security.SecureRandom
import java.time.Instant
import java.util.Date

class DeviceIdentityTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @Test
    fun createLoadSignAndVerifyIdentity() {
        val dir = tempFolder.newFolder("id1")
        val wrapper = PassthroughKeyWrapper()
        val first = DeviceIdentity.loadOrCreateIdentity(dir, wrapper)
        val second = DeviceIdentity.loadOrCreateIdentity(dir, wrapper)
        assertEquals(first, second)
        assertTrue(first.shortFingerprint.length == 23)

        val payload = "teleport-test-payload".toByteArray(Charsets.UTF_8)
        val sig = DeviceIdentity.signPayload(first, wrapper, payload)
        assertEquals(PairingCode.PROOF_SIGNATURE_SIZE, sig.size)
        val peer = DeviceIdentity.peerCertFromPem(first.certPem)
        assertTrue(DeviceIdentity.verifyPairingProof(peer, payload, sig))
        assertFalse(DeviceIdentity.verifyPairingProof(peer, "other".toByteArray(), sig))
    }

    @Test(expected = IdentityError::class)
    fun missingKeyWithExistingCertThrowsIdentityError() {
        val dir = tempFolder.newFolder("half")
        val wrapper = PassthroughKeyWrapper()
        val id = DeviceIdentity.loadOrCreateIdentity(dir, wrapper)
        id.keyFile.delete()
        DeviceIdentity.loadOrCreateIdentity(dir, wrapper)
    }

    @Test(expected = IdentityError::class)
    fun missingIdentityWithNonEmptyTrustedStoreThrowsIdentityError() {
        val dirA = tempFolder.newFolder("peerA")
        val idA = DeviceIdentity.loadOrCreateIdentity(dirA, PassthroughKeyWrapper())
        val peerA = DeviceIdentity.peerCertFromPem(idA.certPem)

        val dirB = tempFolder.newFolder("lostId")
        val store = TrustStore.load(dirB)
        store.add(peerA, "MayA")
        DeviceIdentity.loadOrCreateIdentity(dirB, PassthroughKeyWrapper())
    }

    @Test(expected = InvalidCertificate::class)
    fun caCertificateIsRejected() {
        val curve = ECNamedCurveTable.getByName("secp256r1")
        val domain =
            ECNamedDomainParameters(
                SECObjectIdentifiers.secp256r1,
                curve.curve,
                curve.g,
                curve.n,
                curve.h,
                curve.seed,
            )
        val gen = ECKeyPairGenerator().apply { init(ECKeyGenerationParameters(domain, SecureRandom())) }
        val kp = gen.generateKeyPair()
        val priv = kp.private as ECPrivateKeyParameters
        val pub = kp.public as ECPublicKeyParameters
        val subject = X500Name("CN=teleport-54bdced00f05599a41ddf4d5feea7beb")
        val builder =
            X509v3CertificateBuilder(
                subject,
                BigInteger.ONE,
                Date.from(Instant.parse("2000-01-01T00:00:00Z")),
                Date.from(Instant.parse("9999-12-31T23:59:59Z")),
                subject,
                SubjectPublicKeyInfoFactory.createSubjectPublicKeyInfo(pub),
            )
        builder.addExtension(Extension.basicConstraints, true, BasicConstraints(true))
        val signer =
            BcECContentSignerBuilder(
                AlgorithmIdentifier(X9ObjectIdentifiers.ecdsa_with_SHA256),
                AlgorithmIdentifier(NISTObjectIdentifiers.id_sha256),
            ).build(priv)
        val holder = builder.build(signer)
        val sw = StringWriter()
        PemWriter(sw).use { it.writeObject(PemObject("CERTIFICATE", holder.encoded)) }
        DeviceIdentity.peerCertFromPem(sw.toString())
    }

    @Test(expected = InvalidCertificate::class)
    fun netscapeCertTypeAndKeyCertSignAreRejected() {
        val curve = ECNamedCurveTable.getByName("secp256r1")
        val domain =
            ECNamedDomainParameters(
                SECObjectIdentifiers.secp256r1,
                curve.curve,
                curve.g,
                curve.n,
                curve.h,
                curve.seed,
            )
        val gen = ECKeyPairGenerator().apply { init(ECKeyGenerationParameters(domain, SecureRandom())) }
        val kp = gen.generateKeyPair()
        val priv = kp.private as ECPrivateKeyParameters
        val pub = kp.public as ECPublicKeyParameters
        val subject = X500Name("CN=teleport-54bdced00f05599a41ddf4d5feea7beb")
        val builder =
            X509v3CertificateBuilder(
                subject,
                BigInteger.TEN,
                Date.from(Instant.parse("2000-01-01T00:00:00Z")),
                Date.from(Instant.parse("9999-12-31T23:59:59Z")),
                subject,
                SubjectPublicKeyInfoFactory.createSubjectPublicKeyInfo(pub),
            )
        builder.addExtension(Extension.keyUsage, true, KeyUsage(KeyUsage.keyCertSign))
        builder.addExtension(
            ASN1ObjectIdentifier("2.16.840.1.113730.1.1"),
            false,
            DEROctetString(byteArrayOf(0x01)).getEncoded(ASN1Encoding.DER),
        )
        val signer =
            BcECContentSignerBuilder(
                AlgorithmIdentifier(X9ObjectIdentifiers.ecdsa_with_SHA256),
                AlgorithmIdentifier(NISTObjectIdentifiers.id_sha256),
            ).build(priv)
        DeviceIdentity.peerCertFromDer(builder.build(signer).encoded)
    }

    @Test(expected = IdentityError::class)
    fun corruptedWrappedKeyThrowsIdentityError() {
        val dir = tempFolder.newFolder("corrupt")
        val wrapper = PassthroughKeyWrapper()
        val id = DeviceIdentity.loadOrCreateIdentity(dir, wrapper)
        File(dir, DeviceIdentity.KEY_FILE).writeBytes(byteArrayOf(0x01, 0x02, 0x03))
        DeviceIdentity.loadPairingSigner(id, wrapper)
    }
}
