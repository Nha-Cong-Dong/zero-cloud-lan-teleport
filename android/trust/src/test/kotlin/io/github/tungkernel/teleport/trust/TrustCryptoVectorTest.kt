package io.github.tungkernel.teleport.trust

import io.github.tungkernel.teleport.core.Receipts
import io.github.tungkernel.teleport.core.hexToBytesStrict
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class TrustCryptoVectorTest {
    private fun loadVector(fileName: String) =
        Json.parseToJsonElement(
            File(
                requireNotNull(System.getProperty("teleport.vectorsDir")),
                fileName,
            ).readText(Charsets.UTF_8),
        ).jsonObject

    @Test
    fun pairingProofAndReceiptSignaturesMatchLockedVectors() {
        val pv = loadVector("pairing_code.json")["x509_pairing_proof"]!!.jsonObject
        val peerA = DeviceIdentity.peerCertFromPem(pv["initiator_cert_pem"]!!.jsonPrimitive.content)
        assertEquals(pv["initiator_device_id"]!!.jsonPrimitive.content, peerA.deviceId)
        assertEquals(pv["initiator_fingerprint"]!!.jsonPrimitive.content, peerA.fingerprint)

        val payload = pv["proof_payload_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
        val sig = pv["signature_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
        assertTrue(DeviceIdentity.verifyPairingProof(peerA, payload, sig))

        val tampered = sig.copyOf().apply { this[0] = (this[0].toInt() xor 0x01).toByte() }
        assertFalse(DeviceIdentity.verifyPairingProof(peerA, payload, tampered))

        val rv = loadVector("receipts.json")["receipt"]!!.jsonObject
        val rec = Receipts.decodeReceipt(rv["encoded_json_utf8"]!!.jsonPrimitive.content.toByteArray(Charsets.UTF_8))
        val peerB = DeviceIdentity.peerCertFromPem(rec.signerCertPem)
        assertTrue(
            DeviceIdentity.verifySignature(
                peerB,
                Receipts.canonicalPayloadBytes(rec.payload),
                rec.signatureHex.hexToBytesStrict(requireLowercase = true),
            ),
        )
    }
}
