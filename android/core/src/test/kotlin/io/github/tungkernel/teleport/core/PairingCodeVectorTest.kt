package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test

class PairingCodeVectorTest {
    @Test
    fun pairingCodeCommitmentsAndPayloadsMatchVector() {
        val root = VectorLoader.loadObject("pairing_code.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["CODE_DIGITS"]!!.jsonPrimitive.int, PairingCode.CODE_DIGITS)
        assertEquals(c["NONCE_SIZE"]!!.jsonPrimitive.int, PairingCode.NONCE_SIZE)
        assertEquals(c["PROOF_SIGNATURE_SIZE"]!!.jsonPrimitive.int, PairingCode.PROOF_SIGNATURE_SIZE)

        val vec = root["protocol_doc_vector"]!!.jsonObject
        val fpA = vec["fp_initiator"]!!.jsonPrimitive.content
        val fpB = vec["fp_responder"]!!.jsonPrimitive.content
        val nonceA = vec["nonce_initiator_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
        val nonceB = vec["nonce_responder_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
        val commit = vec["commitment_hex"]!!.jsonPrimitive.content

        assertEquals(commit, PairingCode.makeCommitment(fpB, nonceB))
        assertTrue(PairingCode.checkCommitment(fpB, nonceB, commit))
        val code = PairingCode.pairingCode(fpA, fpB, nonceA, nonceB)
        assertEquals(vec["code"]!!.jsonPrimitive.content, code)
        assertEquals(vec["formatted_code"]!!.jsonPrimitive.content, PairingCode.formatCode(code))
        assertEquals(
            vec["swapped_nonces_code"]!!.jsonPrimitive.content,
            PairingCode.pairingCode(fpA, fpB, nonceB, nonceA),
        )
        assertEquals(
            vec["swapped_roles_code"]!!.jsonPrimitive.content,
            PairingCode.pairingCode(fpB, fpA, nonceA, nonceB),
        )
        assertEquals(
            vec["proof_payload_hex"]!!.jsonPrimitive.content,
            PairingCode.proofPayload(fpA, fpB, nonceA, commit).toHexLower(),
        )

        val pv = root["x509_pairing_proof"]!!.jsonObject
        val pNonceA = pv["nonce_initiator_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
        val pNonceB = pv["nonce_responder_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
        val pFpA = pv["initiator_fingerprint"]!!.jsonPrimitive.content
        val pFpB = pv["responder_fingerprint"]!!.jsonPrimitive.content
        val pCommit = pv["commitment_hex"]!!.jsonPrimitive.content
        assertTrue(PairingCode.checkCommitment(pFpB, pNonceB, pCommit))
        assertEquals(pv["code"]!!.jsonPrimitive.content, PairingCode.pairingCode(pFpA, pFpB, pNonceA, pNonceB))
        assertEquals(
            pv["proof_payload_hex"]!!.jsonPrimitive.content,
            PairingCode.proofPayload(pFpA, pFpB, pNonceA, pCommit).toHexLower(),
        )
    }
}
