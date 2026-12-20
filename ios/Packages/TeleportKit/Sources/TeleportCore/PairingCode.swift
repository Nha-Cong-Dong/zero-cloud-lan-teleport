import Foundation

public enum PairingCodeError: Error, Equatable, Sendable {
    case invalidFingerprint(String)
    case identicalFingerprints
    case invalidNonceLength
    case invalidCommitment
    case invalidCode
}

/// Mã ghép đôi 6 số có nonce cam kết hai chiều (protocol = 1, mục 5).
public enum PairingCode {
    public static let nonceSize = 32
    public static let codeDigits = 6
    public static let proofSignatureSize = 64

    private static let commitLabel = Data("teleport-commit-v1".utf8)
    private static let pairLabel = Data("teleport-pair-v1".utf8)
    private static let proofLabel = Data("teleport-initiator-proof-v1".utf8)

    public static func makeCommitment(fpResponder: String, nonce: Data) throws -> String {
        let fp = try parseFingerprint(fpResponder, field: "fp_responder")
        guard nonce.count == nonceSize else { throw PairingCodeError.invalidNonceLength }
        var payload = Data(capacity: commitLabel.count + fp.count + nonce.count)
        payload.append(commitLabel)
        payload.append(fp)
        payload.append(nonce)
        return TeleportCrypto.sha256Hex(payload)
    }

    public static func checkCommitment(fpResponder: String, nonce: Data, commitment: String) throws -> Bool {
        let expected = try makeCommitment(fpResponder: fpResponder, nonce: nonce)
        guard TeleportCrypto.isLowercaseHex(commitment, exactLength: 64) else {
            return false
        }
        return TeleportCrypto.constantTimeEqual(expected, commitment)
    }

    public static func computeCode(
        fpInitiator: String,
        fpResponder: String,
        nonceInitiator: Data,
        nonceResponder: Data
    ) throws -> String {
        let fpA = try parseFingerprint(fpInitiator, field: "fp_initiator")
        let fpB = try parseFingerprint(fpResponder, field: "fp_responder")
        if fpA == fpB { throw PairingCodeError.identicalFingerprints }
        guard nonceInitiator.count == nonceSize, nonceResponder.count == nonceSize else {
            throw PairingCodeError.invalidNonceLength
        }
        var payload = Data(capacity: pairLabel.count + 32 + 32 + nonceSize + nonceSize)
        payload.append(pairLabel)
        payload.append(fpA)
        payload.append(fpB)
        payload.append(nonceInitiator)
        payload.append(nonceResponder)
        let digest = TeleportCrypto.sha256(payload)
        let first4 = (UInt32(digest[0]) << 24)
            | (UInt32(digest[1]) << 16)
            | (UInt32(digest[2]) << 8)
            | UInt32(digest[3])
        let value = first4 % 1_000_000
        return String(format: "%06u", value)
    }

    public static func proofPayload(
        fpInitiator: String,
        fpResponder: String,
        nonceInitiator: Data,
        commitment: String
    ) throws -> Data {
        let fpA = try parseFingerprint(fpInitiator, field: "fp_initiator")
        let fpB = try parseFingerprint(fpResponder, field: "fp_responder")
        if fpA == fpB { throw PairingCodeError.identicalFingerprints }
        guard nonceInitiator.count == nonceSize else {
            throw PairingCodeError.invalidNonceLength
        }
        let cb = try parseFingerprint(commitment, field: "commitment")
        var payload = Data(capacity: proofLabel.count + 32 + 32 + nonceSize + 32)
        payload.append(proofLabel)
        payload.append(fpA)
        payload.append(fpB)
        payload.append(nonceInitiator)
        payload.append(cb)
        return payload
    }

    public static func formatCode(_ code: String) throws -> String {
        guard code.utf8.count == codeDigits,
              code.utf8.allSatisfy({ $0 >= 48 && $0 <= 57 }) else {
            throw PairingCodeError.invalidCode
        }
        let splitIndex = code.index(code.startIndex, offsetBy: 3)
        return "\(code[..<splitIndex]) \(code[splitIndex...])"
    }

    private static func parseFingerprint(_ fp: String, field: String) throws -> Data {
        guard TeleportCrypto.isLowercaseHex(fp, exactLength: 64),
              let data = TeleportCrypto.hexDecode(fp) else {
            throw PairingCodeError.invalidFingerprint(field)
        }
        return data
    }
}
