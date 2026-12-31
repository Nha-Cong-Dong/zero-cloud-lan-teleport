package io.github.tungkernel.teleport.trust

import io.github.tungkernel.teleport.core.DirectEndpoint
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class HandoverCryptoTest {
    private fun sampleEndpoint(): DirectEndpoint =
        DirectEndpoint(
            ssid = "DIRECT-ZCL-01",
            passphrase = "secret-passphrase-99",
            ipv4 = "192.168.43.1",
            port = 47474,
            deviceIdPrefix = "deadbeef",
            certFingerprintPrefix = "0123456789abcdef",
        )

    @Test
    fun sealAndOpenRoundtripWithoutPlaintextLeak() {
        val key = HandoverCrypto.generateHandoverKey()
        val ep = sampleEndpoint()
        val aad = "peer-1".toByteArray(Charsets.UTF_8)
        val blob = HandoverCrypto.sealDirectEndpoint(ep, key, aad = aad)

        val blobText = blob.toString(Charsets.ISO_8859_1)
        assertFalse(blobText.contains("DIRECT-ZCL-01"))
        assertFalse(blobText.contains("secret-passphrase-99"))
        assertEquals(ep, HandoverCrypto.openDirectEndpoint(blob, key, aad = aad))
    }

    @Test
    fun openRejectsWrongKeyAndTamperedBlob() {
        val key =
            HandoverCrypto.deriveHandoverKey(
                sharedSecret = "shared-secret-bytes".toByteArray(Charsets.UTF_8),
                salt = "12345678".toByteArray(Charsets.UTF_8),
            )
        val otherKey =
            HandoverCrypto.deriveHandoverKey(
                sharedSecret = "other-secret-bytes".toByteArray(Charsets.UTF_8),
                salt = "12345678".toByteArray(Charsets.UTF_8),
            )
        val aad = "ctx".toByteArray(Charsets.UTF_8)
        val blob = HandoverCrypto.sealDirectEndpoint(sampleEndpoint(), key, aad = aad)

        assertThrows(HandoverException::class.java) {
            HandoverCrypto.openDirectEndpoint(blob, otherKey, aad = aad)
        }
        assertThrows(HandoverException::class.java) {
            HandoverCrypto.openDirectEndpoint(blob, key, aad = "wrong".toByteArray(Charsets.UTF_8))
        }
        val tampered = blob.copyOf()
        tampered[tampered.lastIndex] = (tampered[tampered.lastIndex].toInt() xor 0xFF).toByte()
        assertThrows(HandoverException::class.java) {
            HandoverCrypto.openDirectEndpoint(tampered, key, aad = aad)
        }
    }

    @Test
    fun fingerprintPrefixMatching() {
        val full = "01:23:45:67:89:AB:CD:EF:11:22:33:44:55:66:77:88:99:aa:bb:cc:dd:ee:ff:00:11:22:33:44:55:66:77:88"
        val prefix = HandoverCrypto.fingerprintPrefix(full)
        assertEquals("0123456789abcdef", prefix)
        assertTrue(HandoverCrypto.matchesFingerprintPrefix(full, prefix))
        assertFalse(HandoverCrypto.matchesFingerprintPrefix(full, "0123456789abcdee"))
        assertFalse(HandoverCrypto.matchesFingerprintPrefix(full, "012345"))
    }
}
