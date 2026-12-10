package io.github.tungkernel.teleport.core

import org.junit.jupiter.api.Assertions.assertArrayEquals
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import java.io.ByteArrayInputStream
import java.nio.charset.StandardCharsets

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
        assertEquals(600.0, PairingGate.BACKOFF_FORGET_AFTER, 0.0)
        val blockedUntil = gate.blockedUntil(ip)!!
        val admForget = gate.admit(ip, idB, blockedUntil + PairingGate.BACKOFF_FORGET_AFTER)
        assertEquals(PairingDecision.ACCEPT, admForget.decision)
        gate.finish(admForget.slot!!, PairingOutcome.CANCELLED, blockedUntil + PairingGate.BACKOFF_FORGET_AFTER)
        assertEquals(0, gate.failures(ip))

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
        assertEquals(600.0, PairingGate.BACKOFF_FORGET_AFTER, 0.0)
        val blockedUntil = gate.blockedUntil(ip)!!
        val admForget = gate.admit(ip, idB, blockedUntil + PairingGate.BACKOFF_FORGET_AFTER)
        assertEquals(PairingDecision.ACCEPT, admForget.decision)
        gate.finish(admForget.slot!!, PairingOutcome.CANCELLED, blockedUntil + PairingGate.BACKOFF_FORGET_AFTER)
        assertEquals(0, gate.failures(ip))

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

    @Test
    fun framingRejectsOverlongIntegersAndMessagesRejectNbsp() {
        val hugeDigits = "9".repeat(Framing.MAX_INT_DIGITS + 1)
        val jsonBody = "{\"type\":\"ping\",\"t\":$hugeDigits}".toByteArray(StandardCharsets.UTF_8)
        assertThrows(FramingError::class.java) { Framing.decodeBody(jsonBody) }

        val okDigits = "9".repeat(Framing.MAX_INT_DIGITS)
        val okObj = Framing.decodeBody("{\"type\":\"ping\",\"t\":$okDigits}".toByteArray(StandardCharsets.UTF_8))
        assertEquals("ping", okObj["type"]?.toString()?.trim('"'))

        assertThrows(MessageError::class.java) { MessageRules.validateDeviceName("\u00A0Pixel") }
        assertThrows(MessageError::class.java) { MessageRules.validateDeviceName("Pixel\u00A0") }
    }

    @Test
    fun pairingGateEnforcesWindowLimitBackoffAndExpiredCancelBecomesTimeout() {
        val gate = PairingGate(ownDeviceId = idA, accepting = true)
        val ip = "192.168.1.50"
        for (i in 0 until PairingGate.MAX_CODES_PER_WINDOW) {
            val adm = gate.admit(ip, idB, i.toDouble())
            assertEquals(PairingDecision.ACCEPT, adm.decision)
            val slot = adm.slot!!
            gate.codeShown(slot, i.toDouble())
            gate.finish(slot, PairingOutcome.CANCELLED, i.toDouble())
        }
        assertEquals(PairingGate.MAX_CODES_PER_WINDOW, gate.recentCodes(10.0))
        assertEquals(PairingDecision.BUSY, gate.admit(ip, idB, 10.0).decision)

        val afterWindow = PairingGate.CODE_WINDOW + 1.0
        val adm2 = gate.admit(ip, idB, afterWindow)
        assertEquals(PairingDecision.ACCEPT, adm2.decision)
        gate.finish(adm2.slot!!, PairingOutcome.USER_REJECTED, afterWindow)
        assertEquals(1, gate.failures(ip))
        assertEquals(PairingDecision.BUSY, gate.admit(ip, idB, afterWindow + 5.0).decision)
        assertEquals(
            PairingDecision.ACCEPT,
            gate.admit(ip, idB, afterWindow + PairingGate.BACKOFF_BASE + 0.1).decision,
        )

        assertEquals(600.0, PairingGate.BACKOFF_FORGET_AFTER, 0.0)
        val blockedUntil = gate.blockedUntil(ip)!!
        val admForget = gate.admit(ip, idB, blockedUntil + PairingGate.BACKOFF_FORGET_AFTER)
        assertEquals(PairingDecision.ACCEPT, admForget.decision)
        gate.finish(admForget.slot!!, PairingOutcome.CANCELLED, blockedUntil + PairingGate.BACKOFF_FORGET_AFTER)
        assertEquals(0, gate.failures(ip))

        val certA = DeviceCert(idA, fpA, "${MessageRules.CERT_PEM_HEADER}\nCERTA")
        val certB = DeviceCert(idB, fpB, "${MessageRules.CERT_PEM_HEADER}\nCERTB")
        val init =
            PairingInitiator(
                selfFingerprint = fpA,
                selfCertPem = certA.pem,
                peerCert = certB,
                peerHello = Hello(1, idB, "PeerB", "2.0.0", "linux"),
                nonceInitiator = ByteArray(PairingCode.NONCE_SIZE) { 1 },
                signer = { ByteArray(PairingCode.PROOF_SIGNATURE_SIZE) { 2 } },
            )
        init.handle(PairingEvent.Start, 0.0)
        val expiredReject =
            init.handle(PairingEvent.UserRejected, PairingTimings.MESSAGE_TIMEOUT + 1.0)
                .filterIsInstance<PairingAction.Close>()
                .single()
        assertEquals(PairingOutcome.TIMEOUT, expiredReject.outcome)
    }

    @Test
    fun admissionGateEvictsLruAt4096AndEnforcesRelayStrikesAnd24hTtl() {
        val gate = AdmissionGate()
        for (i in 0 until AdmissionGate.MAX_TRACKED_IPS) {
            val t = i.toDouble() * 0.25
            val ip = "10.${(i ushr 16) and 0xFF}.${(i ushr 8) and 0xFF}.${i and 0xFF}"
            val res = gate.admit(ip, t) as AdmitResult.Accepted
            gate.finish(res.ticket, t)
        }
        // Tất cả 4096 IP mới đều phải nhường chỗ LRU cho IP thứ 4097 thay vì cạn slot.
        val tAfter = AdmissionGate.MAX_TRACKED_IPS * 0.25 + 1.0
        val afterScan = gate.admit("192.168.99.9", tAfter)
        assertTrue(afterScan is AdmitResult.Accepted)

        val peerIp = "192.168.1.88"
        val tOpen = tAfter + 10.0
        val handle = gate.controlOpened(peerIp, fpB, tOpen)
        assertTrue(handle > 0L)
        assertTrue(gate.isPriority(peerIp, tOpen))
        val tClose = tOpen + 10.0
        gate.controlClosed(handle, tClose)
        assertTrue(gate.isPriority(peerIp, tClose + AdmissionGate.PRIORITY_TTL - 1.0))
        assertFalse(gate.isPriority(peerIp, tClose + AdmissionGate.PRIORITY_TTL + 1.0))

        val tReopen = tClose + AdmissionGate.PRIORITY_TTL + 30.0
        val handle2 = gate.controlOpened(peerIp, fpB, tReopen)
        assertTrue(handle2 > 0L)
        var tStrike = tReopen + 1.0
        repeat(AdmissionGate.PRIORITY_STRIKES + 1) {
            val res = gate.admit(peerIp, tStrike) as AdmitResult.Accepted
            gate.finish(res.ticket, tStrike)
            tStrike += 1.0
        }
        assertFalse(gate.isPriority(peerIp, tStrike))
        assertTrue(gate.demotedIpsCount >= 1)
    }

    @Test
    fun resumeStateStreamingReplayAndCompactionMatchOriginalState() {
        val nBlocks = 4
        val header = ResumeState.encodeHeader(transferId, 0, Blocks.BLOCK_SIZE * 4L)
        val d0 = ByteArray(Blocks.DIGEST_SIZE) { 0x11 }
        val d2 = ByteArray(Blocks.DIGEST_SIZE) { 0x22 }
        val d3 = ByteArray(Blocks.DIGEST_SIZE) { 0x33 }
        val log =
            header +
                ResumeState.encodeTarget("movie.mkv") +
                ResumeState.encodeMark(listOf(0 to d0, 2 to d2)) +
                ResumeState.encodeClear(listOf(2)) +
                ResumeState.encodeMark(listOf(3 to d3)) +
                ResumeState.encodeReserved("movie.mkv")
        val streamed = ResumeState.replay(ByteArrayInputStream(log), nBlocks)
        assertTrue(0 in streamed.bitfield)
        assertFalse(2 in streamed.bitfield)
        assertTrue(3 in streamed.bitfield)
        assertEquals("movie.mkv", streamed.target)
        assertEquals("movie.mkv", streamed.reserved)

        val compactRecords =
            ResumeState.compactRecords(
                bits = streamed.bitfield,
                leaves = streamed.leaves,
                target = streamed.target,
                reserved = streamed.reserved == streamed.target,
            ).toList()
        val compacted = compactRecords.fold(header) { acc, rec -> acc + rec }
        assertEquals(
            ResumeState.compactLengthFor(2, streamed.target, streamed.reserved),
            compacted.size.toLong(),
        )
        val replayedCompact = ResumeState.replay(ByteArrayInputStream(compacted), nBlocks)
        assertEquals(streamed.bitfield, replayedCompact.bitfield)
        assertArrayEquals(streamed.leaves, replayedCompact.leaves)
        assertEquals(streamed.target, replayedCompact.target)
        assertEquals(streamed.reserved, replayedCompact.reserved)
    }
}
