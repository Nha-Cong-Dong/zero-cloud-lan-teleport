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
    case invalidPeerCertificate
    case commitmentMismatch
    case proofInvalid
    case protocolError(String)
}

/// Điều phối phiên ghép đôi 6 số có nonce cam kết hai chiều (1 phiên đồng thời).
public actor PairingService {
    private let identity: DeviceIdentity
    private let trustStore: TrustStore
    private var activeSessionId: String?
    private var decisionContinuation: CheckedContinuation<Bool, Never>?

    public init(identity: DeviceIdentity, trustStore: TrustStore) {
        self.identity = identity
        self.trustStore = trustStore
    }

    public func submitUserDecision(sessionId: String, accepted: Bool) {
        guard activeSessionId == sessionId, let cont = decisionContinuation else { return }
        decisionContinuation = nil
        cont.resume(returning: accepted)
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
        defer {
            activeSessionId = nil
            decisionContinuation = nil
        }

        let conn = try await TeleportConnection.openPairing(host: host, port: port)
        defer { Task { await conn.close() } }

        guard let serverCert = await conn.peerCertificate else {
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

        // 2. Gửi pair_request kèm chứng chỉ PEM của máy này.
        try await conn.sendMessage(
            .pairRequest(deviceId: identity.deviceId, name: localName, certPem: identity.certificatePEM),
            maxSize: Framing.maxPairingMessageSize
        )

        // 3. Nhận pair_commit (cam kết nonce của responder).
        let commitMsg = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
        guard case let .pairCommit(commitment) = commitMsg else {
            if case let .pairAbort(reason) = commitMsg {
                throw PairingError.protocolError(reason)
            }
            throw PairingError.protocolError("Mong đợi pair_commit")
        }

        // 4. Sinh nonce_A (32 byte), ký proof_payload bằng khóa riêng và gửi pair_nonce.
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
                nonceB64: TeleportCrypto.strictBase64Encode(nonceA),
                proofB64: TeleportCrypto.strictBase64Encode(sig)
            ),
            maxSize: Framing.maxPairingMessageSize
        )

        // 5. Nhận pair_reveal (nonce_B) và kiểm tra cam kết.
        let revealMsg = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
        guard case let .pairReveal(nonceBB64) = revealMsg,
              let nonceB = TeleportCrypto.strictBase64Decode(nonceBB64) else {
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

        let accepted = await waitForDecision(timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds)
        try await conn.sendMessage(.pairConfirm(accepted: accepted), maxSize: Framing.maxPairingMessageSize)
        guard accepted else {
            throw PairingError.rejected
        }

        // 7. Chờ xác nhận từ máy kia.
        let peerConfirm = try await conn.receiveMessage(
            maxSize: Framing.maxPairingMessageSize,
            timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds + 10
        )
        guard case let .pairConfirm(peerAccepted) = peerConfirm, peerAccepted else {
            throw PairingError.rejected
        }

        let trusted = TrustedDevice(
            deviceId: serverCert.deviceId,
            name: peerName,
            fingerprint: serverCert.fingerprint,
            certPem: serverCert.certificatePEM,
            os: peerOS
        )
        try trustStore.add(trusted)
        return trusted
    }

    /// Xử lý yêu cầu ghép đôi đến từ máy khác (vai trò Responder).
    public func handleIncoming(
        connection: TeleportConnection,
        peerHelloOS: String,
        pairRequest: (deviceId: String, name: String, certPem: String),
        onPrompt: @escaping @Sendable (PairingPrompt) -> Void
    ) async throws -> TrustedDevice {
        guard activeSessionId == nil else {
            try? await connection.sendMessage(.pairAbort(reason: "busy"), maxSize: Framing.maxPairingMessageSize)
            throw PairingError.busy
        }
        let sessionId = UUID().uuidString
        activeSessionId = sessionId
        defer {
            activeSessionId = nil
            decisionContinuation = nil
        }

        let peerCert: VerifiedPeerCertificate
        do {
            peerCert = try PeerCertificateVerifier.verify(pem: pairRequest.certPem)
            guard peerCert.deviceId == pairRequest.deviceId else {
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

        // 2. Nhận pair_nonce (hạn 5 giây) và xác thực chữ ký proof.
        let nonceMsg = try await connection.receiveMessage(maxSize: Framing.maxPairingMessageSize, timeout: 5)
        guard case let .pairNonce(nonceAB64, proofB64) = nonceMsg,
              let nonceA = TeleportCrypto.strictBase64Decode(nonceAB64),
              let proofSig = TeleportCrypto.strictBase64Decode(proofB64) else {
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

        // 3. Mở khóa nonce_B qua pair_reveal và hiển thị mã 6 số.
        try await connection.sendMessage(
            .pairReveal(nonceB64: TeleportCrypto.strictBase64Encode(nonceB)),
            maxSize: Framing.maxPairingMessageSize
        )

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
            peerName: pairRequest.name,
            peerOS: peerHelloOS,
            formattedCode: formatted,
            peerShortPin: shortPin(for: peerCert.fingerprint),
            expiresAt: Date().addingTimeInterval(KeepalivePolicy.pairingConfirmTimeoutSeconds)
        )
        onPrompt(prompt)

        let accepted = await waitForDecision(timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds)
        try await connection.sendMessage(.pairConfirm(accepted: accepted), maxSize: Framing.maxPairingMessageSize)
        guard accepted else { throw PairingError.rejected }

        let peerConfirm = try await connection.receiveMessage(
            maxSize: Framing.maxPairingMessageSize,
            timeout: KeepalivePolicy.pairingConfirmTimeoutSeconds + 10
        )
        guard case let .pairConfirm(peerAccepted) = peerConfirm, peerAccepted else {
            throw PairingError.rejected
        }

        let trusted = TrustedDevice(
            deviceId: peerCert.deviceId,
            name: pairRequest.name,
            fingerprint: peerCert.fingerprint,
            certPem: peerCert.certificatePEM,
            os: peerHelloOS
        )
        try trustStore.add(trusted)
        return trusted
    }

    private func waitForDecision(timeout: TimeInterval) async -> Bool {
        await withTaskGroup(of: Bool.self) { group in
            group.addTask {
                await withCheckedContinuation { cont in
                    Task { await self.setContinuation(cont) }
                }
            }
            group.addTask {
                try? await Task.sleep(nanoseconds: UInt64(timeout * 1_000_000_000))
                return false
            }
            let decision = await group.next() ?? false
            group.cancelAll()
            return decision
        }
    }

    private func setContinuation(_ cont: CheckedContinuation<Bool, Never>) {
        decisionContinuation = cont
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
