package io.github.tungkernel.teleport.core

import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test

class StateMachinesTest {
    private val idA = "54bdced00f05599a41ddf4d5feea7beb"
    private val idB = "9e615753209e73a06d94e2aa60f96ede"
    private val fpA = "559abecb121970a1573228b6f94904df26764ece74e143c11bfc62ecf2fb1f07"
    private val fpB = "703f4e4d5da79dc3bb91dd1ddec813f746520681f251cc396dae08e1381560d2"
    private val transferId = "a1b2c3d4e5f60718293a4b5c6d7e8f90"

    @Test
    fun keepaliveAndLinksBehavior() {
        val ka = Keepalive(now = 0.0)
        assertEquals(KeepaliveAction.NONE, ka.poll(5.0))
        assertEquals(KeepaliveAction.SEND_PING, ka.poll(10.0))
        assertEquals(KeepaliveAction.NONE, ka.poll(10.0))
        assertEquals(KeepaliveAction.DEAD, ka.poll(30.0))
        assertTrue(ka.dead)

        assertEquals("192.168.1.10" to 47474, Links.checkEndpoint("192.168.1.10", 47474))
        val tracker = LinkTracker(idA)
        tracker.setTrusted(setOf(idB), 0.0)
        val actions = tracker.serviceSeen(idB, listOf("192.168.1.20"), 47474, 1.0)
        val connect = actions.filterIsInstance<LinkAction.Connect>().single()
        val connId = tracker.nextConnId()
        tracker.connectFinished(idB, connect.attemptId, ConnectResult.OK, connId, 2.0)
        assertTrue(tracker.isConnected(idB))
    }

    @Test
    fun admissionGateLimitsAnonymous() {
        val gate = AdmissionGate()
        val res = gate.admit("192.168.1.50", 1.0) as AdmitResult.Accepted
        assertTrue(gate.anonymous(res.ticket, 1.0))
        val second = gate.admit("192.168.1.50", 1.0) as AdmitResult.Accepted
        assertFalse(gate.anonymous(second.ticket, 1.0))
        gate.finish(res.ticket, 2.0)
    }

    @Test
    fun pairingInitiatorAndResponderReachMutualConfirmation() {
        val nonceA = ByteArray(PairingCode.NONCE_SIZE) { it.toByte() }
        val nonceB = ByteArray(PairingCode.NONCE_SIZE) { (it + 32).toByte() }
        val certA = DeviceCert(idA, fpA, "${MessageRules.CERT_PEM_HEADER}\nCERTA")
        val certB = DeviceCert(idB, fpB, "${MessageRules.CERT_PEM_HEADER}\nCERTB")
        val dummySig = ByteArray(PairingCode.PROOF_SIGNATURE_SIZE) { 1 }

        val init =
            PairingInitiator(
                selfFingerprint = fpA,
                selfCertPem = certA.pem,
                peerCert = certB,
                peerHello = Hello(1, idB, "PeerB", "2.0.0", "linux"),
                nonceInitiator = nonceA,
                signer = { dummySig },
            )
        val resp =
            PairingResponder(
                selfFingerprint = fpB,
                peerHello = Hello(1, idA, "PeerA", "2.0.0", "android"),
                nonceResponder = nonceB,
                parsePeerCertPem = { if (it == certA.pem) certA else null },
                verifyProof = { _, _, sig -> sig.contentEquals(dummySig) },
            )
        val req = init.handle(PairingEvent.Start, 0.0).filterIsInstance<PairingAction.SendMessage>().single().message
        val commit =
            resp.handle(PairingEvent.MessageReceived(req), 0.1)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        val nonceMsg =
            init.handle(PairingEvent.MessageReceived(commit), 0.2)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        val respRevealActions = resp.handle(PairingEvent.MessageReceived(nonceMsg), 0.3)
        val showResp = respRevealActions.filterIsInstance<PairingAction.ShowCode>().single()
        val revealMsg = respRevealActions.filterIsInstance<PairingAction.SendMessage>().single().message
        val showInit =
            init.handle(PairingEvent.MessageReceived(revealMsg), 0.4)
                .filterIsInstance<PairingAction.ShowCode>()
                .single()
        assertEquals(showResp.code, showInit.code)
        val confirmA =
            init.handle(PairingEvent.UserConfirmed, 0.5)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        val confirmB =
            resp.handle(PairingEvent.UserConfirmed, 0.6)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        assertTrue(init.handle(PairingEvent.MessageReceived(confirmB), 0.7).any { it is PairingAction.SavePeer })
        assertTrue(resp.handle(PairingEvent.MessageReceived(confirmA), 0.8).any { it is PairingAction.SavePeer })
    }

    @Test
    fun resumeStateReplayPreservesValidMarksAndStopsAtCorruptTail() {
        val header = ResumeState.encodeHeader(transferId, 0, Blocks.BLOCK_SIZE * 2L)
        val digest0 = ByteArray(Blocks.DIGEST_SIZE) { 0x11 }
        val mark = ResumeState.encodeMark(listOf(0 to digest0))
        val target = ResumeState.encodeTarget("report.pdf")
        val reserved = ResumeState.encodeReserved("report.pdf")
        val garbage = byteArrayOf(0x7F, 0x01, 0x02)
        val full = header + target + reserved + mark + garbage
        assertTrue(ResumeState.checkHeader(full, transferId, 0, Blocks.BLOCK_SIZE * 2L))
        val replay = ResumeState.replay(full, nBlocks = 2)
        assertTrue(0 in replay.bitfield)
        assertFalse(1 in replay.bitfield)
        assertEquals("report.pdf", replay.target)
        assertEquals("report.pdf", replay.reserved)
        assertEquals(full.size - garbage.size, replay.goodEnd)
    }

    @Test
    fun admissionGatePrunesIdleEntriesBeforeRejectingNewIps() {
        val gate = AdmissionGate()
        for (i in 0 until AdmissionGate.MAX_TRACKED_IPS) {
            val now = i.toDouble()
            val ip = "10.${(i ushr 16) and 0xFF}.${(i ushr 8) and 0xFF}.${i and 0xFF}"
            val res = gate.admit(ip, now) as AdmitResult.Accepted
            gate.finish(res.ticket, now)
        }
        val next = gate.admit("192.168.50.10", AdmissionGate.MAX_TRACKED_IPS.toDouble() + 5.0)
        assertTrue(next is AdmitResult.Accepted)
    }

    @Test
    fun resumeStateReplayValidatesHeaderAndResetsReservedOnTarget() {
        val header = ResumeState.encodeHeader(transferId, 0, Blocks.BLOCK_SIZE * 2L)
        val badMagic = header.copyOf().also { it[0] = 'X'.code.toByte() }
        assertThrows(StateError::class.java) { ResumeState.replay(badMagic, nBlocks = 2) }
        val badCrc = header.copyOf().also { it[header.lastIndex] = (it[header.lastIndex].toInt() xor 0x01).toByte() }
        assertThrows(StateError::class.java) { ResumeState.replay(badCrc, nBlocks = 2) }
        assertThrows(StateError::class.java) { ResumeState.replay(header, nBlocks = 3) }

        val reservedBeforeTarget =
            header + ResumeState.encodeReserved("report.pdf") + ResumeState.encodeTarget("report.pdf")
        val replayed = ResumeState.replay(reservedBeforeTarget, nBlocks = 2)
        assertEquals("report.pdf", replayed.target)
        assertNull(replayed.reserved)
    }

    @Test
    fun pairingRejectsExpiredEventsAndPreservesConfirmWindow() {
        val nonceA = ByteArray(PairingCode.NONCE_SIZE) { it.toByte() }
        val nonceB = ByteArray(PairingCode.NONCE_SIZE) { (it + 32).toByte() }
        val certA = DeviceCert(idA, fpA, "${MessageRules.CERT_PEM_HEADER}\nCERTA")
        val certB = DeviceCert(idB, fpB, "${MessageRules.CERT_PEM_HEADER}\nCERTB")
        val dummySig = ByteArray(PairingCode.PROOF_SIGNATURE_SIZE) { 1 }

        val init =
            PairingInitiator(
                selfFingerprint = fpA,
                selfCertPem = certA.pem,
                peerCert = certB,
                peerHello = Hello(1, idB, "PeerB", "2.0.0", "linux"),
                nonceInitiator = nonceA,
                signer = { dummySig },
            )
        val resp =
            PairingResponder(
                selfFingerprint = fpB,
                peerHello = Hello(1, idA, "PeerA", "2.0.0", "android"),
                nonceResponder = nonceB,
                parsePeerCertPem = { if (it == certA.pem) certA else null },
                verifyProof = { _, _, sig -> sig.contentEquals(dummySig) },
            )
        val req = init.handle(PairingEvent.Start, 0.0).filterIsInstance<PairingAction.SendMessage>().single().message
        val commit =
            resp.handle(PairingEvent.MessageReceived(req), 0.1)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        val nonceMsg =
            init.handle(PairingEvent.MessageReceived(commit), 0.2)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        val revealMsg =
            resp.handle(PairingEvent.MessageReceived(nonceMsg), 0.3)
                .filterIsInstance<PairingAction.SendMessage>()
                .single()
                .message
        init.handle(PairingEvent.MessageReceived(revealMsg), 1.0)
        val confirmActions = init.handle(PairingEvent.UserConfirmed, 2.0)
        val setDeadline = confirmActions.filterIsInstance<PairingAction.SetDeadline>().single()
        assertEquals(1.0 + PairingTimings.CONFIRM_TIMEOUT + PairingTimings.CONFIRM_GRACE, setDeadline.deadline)

        val lateConfirm = init.handle(PairingEvent.MessageReceived(PairConfirm), setDeadline.deadline + 0.1)
        val close = lateConfirm.filterIsInstance<PairingAction.Close>().single()
        assertEquals(PairingOutcome.TIMEOUT, close.outcome)
    }
}
