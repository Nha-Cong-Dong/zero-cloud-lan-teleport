import Foundation
import TeleportCore
import TeleportNet
import TeleportTrust

public struct PairingPrompt: Equatable, Identifiable, Sendable {
    public let id: String
    public let peerDeviceId: String
    public let peerName: String
    public let peerOS: String
    public let formattedCode: String
    public let peerShortPin: String
    public let expiresAt: Date

    public init(
        id: String = UUID().uuidString,
        peerDeviceId: String,
        peerName: String,
        peerOS: String,
        formattedCode: String,
        peerShortPin: String,
        expiresAt: Date
    ) {
        self.id = id
        self.peerDeviceId = peerDeviceId
        self.peerName = peerName
        self.peerOS = peerOS
        self.formattedCode = formattedCode
        self.peerShortPin = peerShortPin
        self.expiresAt = expiresAt
    }
}

public enum PairingError: Error, Sendable {
    case busy
    case rejected
    case timeout
    case invalidPeerCertificate
    case commitmentMismatch
    case proofInvalid
    case protocolError(String)
}

private enum UserPairingDecision: Sendable {
    case accepted
    case rejected
    case timedOut
}

/// Điều phối phiên ghép đôi 6 số có nonce cam kết hai chiều (1 phiên đồng thời),
/// khớp tuyệt đối định dạng dây `protocol = 1` (`protocol.md` mục 5 & `messages.json`).
public actor PairingService {
    private let identity: DeviceIdentity
    private let trustStore: TrustStore
    private var activeSessionId: String?
    private var decisionContinuation: CheckedContinuation<UserPairingDecision, Never>?
    private var pendingDecision: (sessionId: String, decision: UserPairingDecision)?

    public init(identity: DeviceIdentity, trustStore: TrustStore) {
        self.identity = identity
        self.trustStore = trustStore
    }

    /// Nhận quyết định xác nhận/từ chối từ người dùng (an toàn cả khi người dùng bấm rất nhanh).
    public func submitUserDecision(sessionId: String, accepted: Bool) {
        guard activeSessionId == sessionId else { return }
        let decision: UserPairingDecision = accepted ? .accepted : .rejected
        if let cont = decisionContinuation {
            decisionContinuation = nil
            pendingDecision = nil
            cont.resume(returning: decision)
        } else {
            pendingDecision = (sessionId, decision)
        }
    }

    /// Chủ động khởi xướng ghép đôi tới một thiết bị đích (`host:port`).
    public func initiate(
        host: String,
        port: UInt16,
        localName: String,
        appVersion: String,
        onPrompt: @escaping @Sendable (PairingPrompt) -> Void
    ) async throws -> TrustedDevice {
        guard activeSessionId == nil else { throw PairingError.busy }
        let sessionId = UUID().uuidString
        activeSessionId = sessionId
        pendingDecision = nil
        defer {
            clearSession(sessionId: sessionId)
        }

        let conn = try await TeleportConnection.openPairing(host: host, port: port)
        defer { Task { await conn.close() } }

        guard let serverCert = await conn.peerCertificate else {
            throw PairingError.invalidPeerCertificate
        }
        // Không tự ghép với chính mình hoặc ghi đè danh tính đã tin cậy mang fingerprint khác.
        guard serverCert.fingerprint != identity.fingerprint else {
            throw PairingError.invalidPeerCertificate
        }
        if let existing = trustStore.device(forId: serverCert.deviceId),
           existing.fingerprint != serverCert.fingerprint {
            throw PairingError.invalidPeerCertificate
        }

        // 1. Đọc hello của server và gửi hello của client.
        let serverHello = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
        guard case let .hello(proto, peerId, peerName, _, peerOS, _) = serverHello,
              proto == DiscoveryCore.protocolVersion,
              peerId == serverCert.deviceId else {
            throw PairingError.protocolError("hello của máy kia không hợp lệ")
        }

        try await conn.sendMessage(
            .hello(
                protocolVersion: DiscoveryCore.protocolVersion,
                deviceId: identity.deviceId,
                name: localName,
                appVersion: appVersion,
                os: "ios",
                capabilities: []
            ),
            maxSize: Framing.maxPairingMessageSize
        )

        // 2. Gửi pair_request chỉ mang trường `cert` (PEM) theo đặc tả protocol = 1.
        try await conn.sendMessage(
            .pairRequest(cert: identity.certificatePEM),
            maxSize: Framing.maxPairingMessageSize
        )

        // 3. Nhận pair_commit (cam kết nonce của responder).
        let commitMsg = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
        guard case let .pairCommit(commitment) = commitMsg else {
            if case let .pairAbort(reason) = commitMsg {
                throw reason == "busy" ? PairingError.busy : PairingError.protocolError(reason)
            }
            throw PairingError.protocolError("Mong đợi pair_commit")
        }

        // 4. Sinh nonce_A (32 byte), ký proof_payload bằng khóa riêng và gửi pair_nonce (hex thường).
        let nonceA = randomNonce32()
        let payload = try PairingCode.proofPayload(
            fpInitiator: identity.fingerprint,
            fpResponder: serverCert.fingerprint,
            nonceInitiator: nonceA,
            commitment: commitment
        )
        let sig = try identity.signP1363(payload)
        try await conn.sendMessage(
            .pairNonce(
                nonce: TeleportCrypto.hexEncode(nonceA),
                signature: TeleportCrypto.hexEncode(sig)
            ),
            maxSize: Framing.maxPairingMessageSize
        )

        // 5. Nhận pair_reveal (nonce_B dạng 64 hex thường) và kiểm tra cam kết.
        let revealMsg = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
        guard case let .pairReveal(nonceBHex) = revealMsg,
              let nonceB = TeleportCrypto.hexDecode(nonceBHex),
              nonceB.count == PairingCode.nonceSize else {
            if case let .pairAbort(reason) = revealMsg {
                throw reason == "busy" ? PairingError.busy : PairingError.protocolError(reason)
            }
            try? await conn.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.protocolError("Mong đợi pair_reveal")
        }
        guard try PairingCode.checkCommitment(fpResponder: serverCert.fingerprint, nonce: nonceB, commitment: commitment) else {
            try? await conn.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.commitmentMismatch
        }

        // 6. Tính mã 6 số và yêu cầu người dùng xác nhận trong 60 giây.
        let rawCode = try PairingCode.computeCode(
            fpInitiator: identity.fingerprint,
            fpResponder: serverCert.fingerprint,
            nonceInitiator: nonceA,
            nonceResponder: nonceB
        )
        let formatted = try PairingCode.formatCode(rawCode)
        let prompt = PairingPrompt(
            id: sessionId,
            peerDeviceId: serverCert.deviceId,
            peerName: peerName,
            peerOS: peerOS,
            formattedCode: formatted,
            peerShortPin: shortPin(for: serverCert.fingerprint),
            expiresAt: Date().addingTimeInterval(KeepalivePolicy.pairingConfirmTimeoutSeconds)
        )
        onPrompt(prompt)

        let decision = await waitForDecision(
            sessionId: sessionId,
            timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds
        )
        switch decision {
        case .accepted:
            try await conn.sendMessage(.pairConfirm, maxSize: Framing.maxPairingMessageSize)
        case .rejected:
            try? await conn.sendMessage(.pairAbort(reason: "user"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.rejected
        case .timedOut:
            try? await conn.sendMessage(.pairAbort(reason: "timeout"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.timeout
        }

        // 7. Chờ `pair_confirm` rỗng từ máy kia (thêm 10 s ân hạn theo protocol.md mục 2.3).
        let peerConfirm = try await conn.receiveMessage(
            maxSize: Framing.maxPairingMessageSize,
            timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds + 10
        )
        switch peerConfirm {
        case .pairConfirm:
            break
        case let .pairAbort(reason):
            throw reason == "timeout" ? PairingError.timeout : PairingError.rejected
        default:
            try? await conn.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.protocolError("Mong đợi pair_confirm")
        }

        // Lưu kèm `lastAddress` để gửi tệp được ngay cả khi ghép đôi qua IP/QR mà không có Bonjour.
        let existing = trustStore.device(forId: serverCert.deviceId)
        let trusted = TrustedDevice(
            deviceId: serverCert.deviceId,
            name: peerName,
            fingerprint: serverCert.fingerprint,
            certPem: serverCert.certificatePEM,
            os: peerOS,
            autoAccept: existing?.autoAccept ?? false,
            nickname: existing?.nickname,
            pinned: existing?.pinned ?? false,
            clipboardSync: existing?.clipboardSync ?? false,
            lastAddress: "\(host):\(port)"
        )
        try trustStore.add(trusted)
        return trusted
    }

    /// Xử lý yêu cầu ghép đôi đến từ máy khác (vai trò Responder).
    public func handleIncoming(
        connection: TeleportConnection,
        peerHelloId: String,
        peerHelloName: String,
        peerHelloOS: String,
        certPem: String,
        onPrompt: @escaping @Sendable (PairingPrompt) -> Void
    ) async throws -> TrustedDevice {
        guard activeSessionId == nil else {
            try? await connection.sendMessage(.pairAbort(reason: "busy"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.busy
        }
        let sessionId = UUID().uuidString
        activeSessionId = sessionId
        pendingDecision = nil
        defer {
            clearSession(sessionId: sessionId)
        }

        let peerCert: VerifiedPeerCertificate
        do {
            peerCert = try PeerCertificateVerifier.verify(pem: certPem)
            guard peerCert.deviceId == peerHelloId,
                  peerCert.fingerprint != identity.fingerprint else {
                throw PairingError.invalidPeerCertificate
            }
            if let existing = trustStore.device(forId: peerCert.deviceId),
               existing.fingerprint != peerCert.fingerprint {
                throw PairingError.invalidPeerCertificate
            }
        } catch {
            try? await connection.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.invalidPeerCertificate
        }

        // 1. Sinh nonce_B và gửi cam kết pair_commit.
        let nonceB = randomNonce32()
        let commitment = try PairingCode.makeCommitment(fpResponder: identity.fingerprint, nonce: nonceB)
        try await connection.sendMessage(.pairCommit(commitment: commitment), maxSize: Framing.maxPairingMessageSize)

        // 2. Nhận pair_nonce (hạn 5 giây, dạng hex thường) và xác thực chữ ký proof.
        let nonceMsg = try await connection.receiveMessage(maxSize: Framing.maxPairingMessageSize, timeout: 5)
        guard case let .pairNonce(nonceAHex, signatureHex) = nonceMsg,
              let nonceA = TeleportCrypto.hexDecode(nonceAHex),
              nonceA.count == PairingCode.nonceSize,
              let proofSig = TeleportCrypto.hexDecode(signatureHex),
              proofSig.count == PairingCode.proofSignatureSize else {
            if case .pairAbort = nonceMsg {
                throw PairingError.rejected
            }
            try? await connection.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.proofInvalid
        }

        let expectedPayload = try PairingCode.proofPayload(
            fpInitiator: peerCert.fingerprint,
            fpResponder: identity.fingerprint,
            nonceInitiator: nonceA,
            commitment: commitment
        )
        guard PeerCertificateVerifier.verifyP1363Signature(
            payload: expectedPayload,
            signature: proofSig,
            publicKeyUncompressed: peerCert.publicKeyUncompressed
        ) else {
            try? await connection.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.proofInvalid
        }

        // 3. Tính và HIỆN MÃ trước khi gửi `pair_reveal` (bất biến 2 trong protocol.md mục 5.1).
        let rawCode = try PairingCode.computeCode(
            fpInitiator: peerCert.fingerprint,
            fpResponder: identity.fingerprint,
            nonceInitiator: nonceA,
            nonceResponder: nonceB
        )
        let formatted = try PairingCode.formatCode(rawCode)
        let prompt = PairingPrompt(
            id: sessionId,
            peerDeviceId: peerCert.deviceId,
            peerName: peerHelloName,
            peerOS: peerHelloOS,
            formattedCode: formatted,
            peerShortPin: shortPin(for: peerCert.fingerprint),
            expiresAt: Date().addingTimeInterval(KeepalivePolicy.pairingConfirmTimeoutSeconds)
        )
        onPrompt(prompt)

        try await connection.sendMessage(
            .pairReveal(nonce: TeleportCrypto.hexEncode(nonceB)),
            maxSize: Framing.maxPairingMessageSize
        )

        // 4. Chờ người dùng xác nhận trong 60 giây (không deadlock khi hết giờ hay bị hủy).
        let decision = await waitForDecision(
            sessionId: sessionId,
            timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds
        )
        switch decision {
        case .accepted:
            try await connection.sendMessage(.pairConfirm, maxSize: Framing.maxPairingMessageSize)
        case .rejected:
            try? await connection.sendMessage(.pairAbort(reason: "user"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.rejected
        case .timedOut:
            try? await connection.sendMessage(.pairAbort(reason: "timeout"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.timeout
        }

        // 5. Chờ `pair_confirm` rỗng từ bên khởi xướng.
        let peerConfirm = try await connection.receiveMessage(
            maxSize: Framing.maxPairingMessageSize,
            timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds + 10
        )
        switch peerConfirm {
        case .pairConfirm:
            break
        case let .pairAbort(reason):
            throw reason == "timeout" ? PairingError.timeout : PairingError.rejected
        default:
            try? await connection.sendMessage(.pairAbort(reason: "invalid"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.protocolError("Mong đợi pair_confirm")
        }

        let existing = trustStore.device(forId: peerCert.deviceId)
        let trusted = TrustedDevice(
            deviceId: peerCert.deviceId,
            name: peerHelloName,
            fingerprint: peerCert.fingerprint,
            certPem: peerCert.certificatePEM,
            os: peerHelloOS,
            autoAccept: existing?.autoAccept ?? false,
            nickname: existing?.nickname,
            pinned: existing?.pinned ?? false,
            clipboardSync: existing?.clipboardSync ?? false,
            lastAddress: existing?.lastAddress
        )
        try trustStore.add(trusted)
        return trusted
    }

    // MARK: - Chờ quyết định đồng bộ trong actor, chống deadlock timeout & mất thao tác bấm nhanh

    private func waitForDecision(sessionId: String, timeout: TimeInterval) async -> UserPairingDecision {
        if let pending = pendingDecision, pending.sessionId == sessionId {
            pendingDecision = nil
            return pending.decision
        }

        let timeoutTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(max(0.1, timeout) * 1_000_000_000))
            guard !Task.isCancelled else { return }
            await self?.resolveDecisionIfPending(sessionId: sessionId, decision: .timedOut)
        }
        defer { timeoutTask.cancel() }

        return await withTaskCancellationHandler {
            await withCheckedContinuation { (cont: CheckedContinuation<UserPairingDecision, Never>) in
                // Gán đồng bộ ngay trong ngữ cảnh actor (không spawn Task rời).
                if let pending = self.pendingDecision, pending.sessionId == sessionId {
                    self.pendingDecision = nil
                    cont.resume(returning: pending.decision)
                } else {
                    self.decisionContinuation = cont
                }
            }
        } onCancel: {
            Task { [weak self] in
                await self?.resolveDecisionIfPending(sessionId: sessionId, decision: .timedOut)
            }
        }
    }

    private func resolveDecisionIfPending(sessionId: String, decision: UserPairingDecision) {
        guard activeSessionId == sessionId else { return }
        if let cont = decisionContinuation {
            decisionContinuation = nil
            pendingDecision = nil
            cont.resume(returning: decision)
        } else if pendingDecision == nil {
            pendingDecision = (sessionId, decision)
        }
    }

    private func clearSession(sessionId: String) {
        guard activeSessionId == sessionId else { return }
        if let cont = decisionContinuation {
            decisionContinuation = nil
            cont.resume(returning: .timedOut)
        }
        pendingDecision = nil
        activeSessionId = nil
    }

    private func randomNonce32() -> Data {
        var bytes = [UInt8](repeating: 0, count: PairingCode.nonceSize)
        for i in 0..<bytes.count { bytes[i] = UInt8.random(in: 0...255) }
        return Data(bytes)
    }

    private func shortPin(for fingerprint: String) -> String {
        let prefix = fingerprint.prefix(16).uppercased()
        var parts: [String] = []
        var idx = prefix.startIndex
        while idx < prefix.endIndex {
            let next = prefix.index(idx, offsetBy: 2, limitedBy: prefix.endIndex) ?? prefix.endIndex
            parts.append(String(prefix[idx..<next]))
            idx = next
        }
        return parts.joined(separator: ":")
    }
}
