import Foundation

public enum MessageError: Error, Equatable, Sendable {
    case missingType
    case unknownType(String)
    case invalidField(String)
}

public enum TeleportCapabilities {
    public static let streamV1 = "stream-v1"
    public static let pauseV1 = "pause-v1"
}

public enum ConnectionKind: String, Equatable, Sendable {
    case pairing = "pair_request"
    case control = "control_open"
    case data = "data_open"
    case dataStream = "data_stream_open"
}

public struct OfferFileEntry: Equatable, Sendable {
    public let fileIndex: Int
    public let relPath: String
    public let size: Int64
    public let sha256: String?

    public init(fileIndex: Int, relPath: String, size: Int64, sha256: String? = nil) {
        self.fileIndex = fileIndex
        self.relPath = relPath
        self.size = size
        self.sha256 = sha256
    }
}

/// Tập message chính của giao thức `protocol = 1`.
public enum TeleportMessage: Equatable, Sendable {
    case hello(protocolVersion: Int, deviceId: String, name: String, appVersion: String, os: String, capabilities: [String])
    case controlOpen
    case dataOpen(transferId: String, fileIndex: Int, role: String)
    case dataStreamOpen(transferId: String, streamId: Int, seq: Int)
    case pairRequest(deviceId: String, name: String, certPem: String)
    case pairCommit(commitment: String)
    case pairNonce(nonceB64: String, proofB64: String)
    case pairReveal(nonceB64: String)
    case pairConfirm(accepted: Bool)
    case pairAbort(reason: String)
    case chatText(msgId: String, text: String)
    case offer(transferId: String, files: [OfferFileEntry], totalBytes: Int64)
    case accept(transferId: String)
    case reject(transferId: String, reason: String)
    case resume(transferId: String, fileIndex: Int, seq: Int, bitfieldB64: String)
    case cancel(transferId: String, reason: String)
    case complete(transferId: String, fileIndex: Int, merkleRoot: String)
    case verified(transferId: String, fileIndex: Int)
    case transferPause(transferId: String)
    case transferResume(transferId: String)
    case ping(seq: Int)
    case pong(seq: Int)

    public var typeName: String {
        switch self {
        case .hello: return "hello"
        case .controlOpen: return "control_open"
        case .dataOpen: return "data_open"
        case .dataStreamOpen: return "data_stream_open"
        case .pairRequest: return "pair_request"
        case .pairCommit: return "pair_commit"
        case .pairNonce: return "pair_nonce"
        case .pairReveal: return "pair_reveal"
        case .pairConfirm: return "pair_confirm"
        case .pairAbort: return "pair_abort"
        case .chatText: return "chat_text"
        case .offer: return "offer"
        case .accept: return "accept"
        case .reject: return "reject"
        case .resume: return "resume"
        case .cancel: return "cancel"
        case .complete: return "complete"
        case .verified: return "verified"
        case .transferPause: return "transfer_pause"
        case .transferResume: return "transfer_resume"
        case .ping: return "ping"
        case .pong: return "pong"
        }
    }

    public func toDictionary() -> [String: Any] {
        switch self {
        case let .hello(proto, deviceId, name, appVersion, os, capabilities):
            var dict: [String: Any] = [
                "type": "hello",
                "protocol": proto,
                "device_id": deviceId,
                "name": name,
                "app_version": appVersion,
                "os": os,
            ]
            if !capabilities.isEmpty {
                dict["capabilities"] = capabilities
            }
            return dict
        case .controlOpen:
            return ["type": "control_open"]
        case let .dataOpen(transferId, fileIndex, role):
            return ["type": "data_open", "transfer_id": transferId, "file_index": fileIndex, "role": role]
        case let .dataStreamOpen(transferId, streamId, seq):
            return ["type": "data_stream_open", "transfer_id": transferId, "stream_id": streamId, "seq": seq]
        case let .pairRequest(deviceId, name, certPem):
            return ["type": "pair_request", "device_id": deviceId, "name": name, "cert_pem": certPem]
        case let .pairCommit(commitment):
            return ["type": "pair_commit", "commitment": commitment]
        case let .pairNonce(nonceB64, proofB64):
            return ["type": "pair_nonce", "nonce": nonceB64, "proof": proofB64]
        case let .pairReveal(nonceB64):
            return ["type": "pair_reveal", "nonce": nonceB64]
        case let .pairConfirm(accepted):
            return ["type": "pair_confirm", "accepted": accepted]
        case let .pairAbort(reason):
            return ["type": "pair_abort", "reason": reason]
        case let .chatText(msgId, text):
            return ["type": "chat_text", "msg_id": msgId, "text": text]
        case let .offer(transferId, files, totalBytes):
            let entries: [[String: Any]] = files.map { f in
                var item: [String: Any] = [
                    "file_index": f.fileIndex,
                    "rel_path": f.relPath,
                    "size": f.size,
                ]
                if let hash = f.sha256 { item["sha256"] = hash }
                return item
            }
            return ["type": "offer", "transfer_id": transferId, "files": entries, "total_bytes": totalBytes]
        case let .accept(transferId):
            return ["type": "accept", "transfer_id": transferId]
        case let .reject(transferId, reason):
            return ["type": "reject", "transfer_id": transferId, "reason": reason]
        case let .resume(transferId, fileIndex, seq, bitfieldB64):
            return [
                "type": "resume",
                "transfer_id": transferId,
                "file_index": fileIndex,
                "seq": seq,
                "bitfield": bitfieldB64,
            ]
        case let .cancel(transferId, reason):
            return ["type": "cancel", "transfer_id": transferId, "reason": reason]
        case let .complete(transferId, fileIndex, merkleRoot):
            return [
                "type": "complete",
                "transfer_id": transferId,
                "file_index": fileIndex,
                "merkle_root": merkleRoot,
            ]
        case let .verified(transferId, fileIndex):
            return [
                "type": "verified",
                "transfer_id": transferId,
                "file_index": fileIndex,
            ]
        case let .transferPause(transferId):
            return ["type": "transfer_pause", "transfer_id": transferId]
        case let .transferResume(transferId):
            return ["type": "transfer_resume", "transfer_id": transferId]
        case let .ping(seq):
            return ["type": "ping", "seq": seq]
        case let .pong(seq):
            return ["type": "pong", "seq": seq]
        }
    }

    public static func fromDictionary(_ dict: [String: Any]) throws -> TeleportMessage {
        guard let type = dict["type"] as? String, !type.isEmpty else {
            throw MessageError.missingType
        }
        switch type {
        case "hello":
            let proto = try strictInt(dict, "protocol")
            let deviceId = try strictString(dict, "device_id")
            guard TeleportCrypto.isLowercaseHex(deviceId, exactLength: 32) else {
                throw MessageError.invalidField("device_id")
            }
            let name = try strictString(dict, "name")
            let appVersion = try strictString(dict, "app_version")
            let os = try strictString(dict, "os")
            let caps: [String]
            if let rawCaps = dict["capabilities"] {
                guard let arr = rawCaps as? [String] else {
                    throw MessageError.invalidField("capabilities")
                }
                caps = arr
            } else {
                caps = []
            }
            return .hello(protocolVersion: proto, deviceId: deviceId, name: name, appVersion: appVersion, os: os, capabilities: caps)

        case "control_open":
            return .controlOpen

        case "data_open":
            return .dataOpen(
                transferId: try strictString(dict, "transfer_id"),
                fileIndex: try strictInt(dict, "file_index"),
                role: (dict["role"] as? String) ?? "sender"
            )

        case "data_stream_open":
            let streamId: Int
            if let explicitId = try? strictInt(dict, "stream_id") {
                streamId = explicitId
            } else {
                streamId = try strictInt(dict, "stream_index")
            }
            let seq = (try? strictInt(dict, "seq")) ?? 0
            return .dataStreamOpen(
                transferId: try strictString(dict, "transfer_id"),
                streamId: streamId,
                seq: seq
            )

        case "pair_request":
            let deviceId = try strictString(dict, "device_id")
            guard TeleportCrypto.isLowercaseHex(deviceId, exactLength: 32) else {
                throw MessageError.invalidField("device_id")
            }
            return .pairRequest(
                deviceId: deviceId,
                name: try strictString(dict, "name"),
                certPem: try strictString(dict, "cert_pem")
            )

        case "pair_commit":
            let commit = try strictString(dict, "commitment")
            guard TeleportCrypto.isLowercaseHex(commit, exactLength: 64) else {
                throw MessageError.invalidField("commitment")
            }
            return .pairCommit(commitment: commit)

        case "pair_nonce":
            let nonceB64 = try strictString(dict, "nonce")
            let proofB64 = try strictString(dict, "proof")
            guard let nData = TeleportCrypto.strictBase64Decode(nonceB64), nData.count == PairingCode.nonceSize else {
                throw MessageError.invalidField("nonce")
            }
            guard let pData = TeleportCrypto.strictBase64Decode(proofB64), pData.count == PairingCode.proofSignatureSize else {
                throw MessageError.invalidField("proof")
            }
            return .pairNonce(nonceB64: nonceB64, proofB64: proofB64)

        case "pair_reveal":
            let nonceB64 = try strictString(dict, "nonce")
            guard let nData = TeleportCrypto.strictBase64Decode(nonceB64), nData.count == PairingCode.nonceSize else {
                throw MessageError.invalidField("nonce")
            }
            return .pairReveal(nonceB64: nonceB64)

        case "pair_confirm":
            return .pairConfirm(accepted: try strictBool(dict, "accepted"))

        case "pair_abort":
            return .pairAbort(reason: try strictString(dict, "reason"))

        case "chat_text":
            return .chatText(
                msgId: try strictString(dict, "msg_id"),
                text: try strictString(dict, "text")
            )

        case "offer":
            let transferId = try strictString(dict, "transfer_id")
            let totalBytes = try strictInt64(dict, "total_bytes")
            guard let rawFiles = dict["files"] as? [[String: Any]], !rawFiles.isEmpty else {
                throw MessageError.invalidField("files")
            }
            var entries: [OfferFileEntry] = []
            for item in rawFiles {
                let idx = try strictInt(item, "file_index")
                let rel = try strictString(item, "rel_path")
                _ = try Filenames.sanitizeRelativePath(rel)
                let size = try strictInt64(item, "size")
                guard size >= 0, size <= Blocks.maxFileSize else {
                    throw MessageError.invalidField("size")
                }
                let sha = item["sha256"] as? String
                entries.append(OfferFileEntry(fileIndex: idx, relPath: rel, size: size, sha256: sha))
            }
            return .offer(transferId: transferId, files: entries, totalBytes: totalBytes)

        case "accept":
            return .accept(transferId: try strictString(dict, "transfer_id"))

        case "reject":
            return .reject(
                transferId: try strictString(dict, "transfer_id"),
                reason: try strictString(dict, "reason")
            )

        case "resume":
            let bf = try strictString(dict, "bitfield")
            guard TeleportCrypto.strictBase64Decode(bf) != nil else {
                throw MessageError.invalidField("bitfield")
            }
            return .resume(
                transferId: try strictString(dict, "transfer_id"),
                fileIndex: try strictInt(dict, "file_index"),
                seq: try strictInt(dict, "seq"),
                bitfieldB64: bf
            )

        case "cancel":
            return .cancel(
                transferId: try strictString(dict, "transfer_id"),
                reason: (dict["reason"] as? String) ?? "cancelled"
            )

        case "complete":
            let root = try strictString(dict, "merkle_root")
            guard TeleportCrypto.isLowercaseHex(root, exactLength: 64) else {
                throw MessageError.invalidField("merkle_root")
            }
            return .complete(
                transferId: try strictString(dict, "transfer_id"),
                fileIndex: try strictInt(dict, "file_index"),
                merkleRoot: root
            )

        case "verified":
            return .verified(
                transferId: try strictString(dict, "transfer_id"),
                fileIndex: try strictInt(dict, "file_index")
            )

        case "transfer_pause":
            return .transferPause(transferId: try strictString(dict, "transfer_id"))

        case "transfer_resume":
            return .transferResume(transferId: try strictString(dict, "transfer_id"))

        case "ping":
            return .ping(seq: try strictInt(dict, "seq"))

        case "pong":
            return .pong(seq: try strictInt(dict, "seq"))

        default:
            throw MessageError.unknownType(type)
        }
    }

    // MARK: - Bộ kiểm chặt kiểu JSON (từ chối Bool và Double cho trường Int)

    private static func strictString(_ dict: [String: Any], _ key: String) throws -> String {
        guard let value = dict[key] as? String else {
            throw MessageError.invalidField(key)
        }
        return value
    }

    private static func strictBool(_ dict: [String: Any], _ key: String) throws -> Bool {
        guard let number = dict[key] as? NSNumber,
              CFGetTypeID(number) == CFBooleanGetTypeID() else {
            throw MessageError.invalidField(key)
        }
        return number.boolValue
    }

    private static func strictInt(_ dict: [String: Any], _ key: String) throws -> Int {
        let val = try strictInt64(dict, key)
        guard val >= Int64(Int.min), val <= Int64(Int.max) else {
            throw MessageError.invalidField(key)
        }
        return Int(val)
    }

    private static func strictInt64(_ dict: [String: Any], _ key: String) throws -> Int64 {
        guard let number = dict[key] as? NSNumber,
              CFGetTypeID(number) != CFBooleanGetTypeID() else {
            throw MessageError.invalidField(key)
        }
        let d = number.doubleValue
        if d.isNaN || d.isInfinite || floor(d) != d {
            throw MessageError.invalidField(key)
        }
        return number.int64Value
    }
}
