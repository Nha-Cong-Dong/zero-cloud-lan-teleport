import CoreFoundation
import Foundation

public enum MessageError: Error, Equatable, Sendable {
    case missingType
    case unknownType(String)
    case invalidField(String)
    case wrongConnectionKind(String)
}

public enum TeleportCapabilities {
    public static let swarmV1 = "swarm-v1"
    public static let pauseV1 = "pause-v1"
    public static let streamV1 = "stream-v1"
    public static let multiStreamV1 = "multi-stream-v1"
    public static let selectiveV1 = "selective-v1"
    public static let zstdV1 = "zstd-v1"
    public static let quickRecvV1 = "quick-recv-v1"
}

public enum ConnectionKind: String, Equatable, Sendable {
    case opening = "opening"
    case pairing = "pairing"
    case control = "control"
    case data = "data"
    case quickControl = "quick_control"
    case quickData = "quick_data"
}

/// Một tệp hoặc thư mục rỗng trong `offer` / `offer_chunk` (khớp `protocol.md` mục 3.3).
public struct OfferFileEntry: Equatable, Sendable {
    public let name: String
    public let size: Int64
    public let mtime: Int64
    public let relPath: String
    public let isDir: Bool

    /// Đường dẫn hiển thị/lưu đích: ưu tiên `relPath` nếu có, ngược lại dùng `name`.
    public var displayPath: String {
        relPath.isEmpty ? name : relPath
    }

    public init(
        name: String,
        size: Int64,
        mtime: Int64 = 0,
        relPath: String = "",
        isDir: Bool = false
    ) {
        self.name = name
        self.size = size
        self.mtime = mtime
        self.relPath = relPath
        self.isDir = isDir
    }

    public func toDictionary() -> [String: Any] {
        var dict: [String: Any] = [
            "name": name,
            "size": size,
            "mtime": mtime,
        ]
        if !relPath.isEmpty {
            dict["rel_path"] = relPath
        }
        if isDir {
            dict["is_dir"] = true
        }
        return dict
    }

    public static func fromDictionary(_ dict: [String: Any]) throws -> OfferFileEntry {
        let name = try TeleportMessage.validateOfferFileName(dict["name"])
        let size = try TeleportMessage.strictInt64(dict, "size")
        guard size >= 0, size <= Blocks.maxFileSize else {
            throw MessageError.invalidField("size")
        }
        let mtime = try TeleportMessage.strictInt64(dict, "mtime")
        guard mtime >= 0, mtime <= TeleportMessage.maxSafeInteger else {
            throw MessageError.invalidField("mtime")
        }
        let relPath: String
        if let rawRel = dict["rel_path"] {
            relPath = try TeleportMessage.validateOfferRelPath(rawRel)
        } else {
            relPath = ""
        }
        let isDir: Bool
        if dict["is_dir"] != nil {
            isDir = try TeleportMessage.strictBool(dict, "is_dir")
        } else {
            isDir = false
        }
        return OfferFileEntry(name: name, size: size, mtime: mtime, relPath: relPath, isDir: isDir)
    }
}

/// Thông tin nhóm Chuyền tay nội bộ (`swarm`) gắn tùy chọn trong `offer`.
public struct SwarmOffer: Equatable, Sendable {
    public let groupId: String
    public let peers: [String]

    public init(groupId: String, peers: [String]) {
        self.groupId = groupId
        self.peers = peers
    }

    public func toDictionary() -> [String: Any] {
        ["group_id": groupId, "peers": peers]
    }

    public static func fromDictionary(_ raw: Any?) throws -> SwarmOffer {
        guard let dict = raw as? [String: Any] else {
            throw MessageError.invalidField("swarm")
        }
        let groupId = try TeleportMessage.strictString(dict, "group_id")
        guard TeleportCrypto.isLowercaseHex(groupId, exactLength: 32) else {
            throw MessageError.invalidField("swarm.group_id")
        }
        guard let rawPeers = dict["peers"] as? [Any],
              rawPeers.count >= 2,
              rawPeers.count <= TeleportMessage.maxSwarmPeers else {
            throw MessageError.invalidField("swarm.peers")
        }
        var peers: [String] = []
        var seen = Set<String>()
        peers.reserveCapacity(rawPeers.count)
        for item in rawPeers {
            guard let peerId = item as? String,
                  TeleportCrypto.isLowercaseHex(peerId, exactLength: 32),
                  seen.insert(peerId).inserted else {
                throw MessageError.invalidField("swarm.peers")
            }
            peers.append(peerId)
        }
        return SwarmOffer(groupId: groupId, peers: peers)
    }
}

/// Một cặp `(blockIndex, sha256)` trong `delta_probe`.
public struct DeltaProbeHash: Equatable, Sendable {
    public let blockIndex: Int
    public let sha256: String

    public init(blockIndex: Int, sha256: String) {
        self.blockIndex = blockIndex
        self.sha256 = sha256
    }
}

/// Tập message đầy đủ của giao thức `protocol = 1` (khớp `docs/technical/protocol.md` và `messages.json`).
public enum TeleportMessage: Equatable, Sendable {
    public static let maxSafeInteger: Int64 = 9_007_199_254_740_991 // 2^53 - 1
    public static let maxOfferFiles: Int = 1_000_000
    public static let maxOfferChunks: Int = 200_000
    public static let maxFileNameBytes: Int = 255
    public static let maxRelPathBytes: Int = 4096
    public static let maxCertPemLength: Int = 8192
    public static let maxNameLength: Int = 64
    public static let maxAppVersionLength: Int = 32
    public static let maxCapabilities: Int = 16
    public static let maxDataStreams: Int = 4
    public static let maxDeltaProbe: Int = 256
    public static let maxSwarmPeers: Int = 32
    public static let maxSwarmHashBatch: Int = 128
    public static let maxSwarmBlockList: Int = 64
    public static let maxBitfieldBytes: Int = 524_288
    public static let maxBitfieldBase64Length: Int = 699_052
    public static let maxChatTextBytes: Int = 16_384
    public static let certPemHeader: String = "-----BEGIN CERTIFICATE-----"

    case hello(
        protocolVersion: Int,
        deviceId: String,
        name: String,
        appVersion: String,
        os: String,
        capabilities: [String]
    )
    case controlOpen
    case dataOpen(transferId: String, fileIndex: Int, resumeSeq: Int64)
    case dataStreamOpen(transferId: String, streamId: Int, seq: Int64)
    case swarmDataOpen(originId: String, groupId: String, pullerId: String, seq: Int64)
    case pairRequest(cert: String)
    case pairCommit(commitment: String)
    case pairNonce(nonce: String, signature: String)
    case pairReveal(nonce: String)
    case pairConfirm
    case pairAbort(reason: String)
    case chatText(msgId: String, text: String)
    case clipboard(
        clipId: String,
        kind: String,
        sha256: String,
        total: Int64,
        index: Int64,
        count: Int64,
        data: String
    )
    case offer(
        transferId: String,
        blockSize: Int,
        files: [OfferFileEntry],
        delta: Bool = false,
        swarm: SwarmOffer? = nil,
        totalFiles: Int? = nil,
        manifestChunks: Int? = nil
    )
    case offerChunk(transferId: String, chunkIndex: Int, files: [OfferFileEntry])
    case accept(transferId: String, fileIndices: [Int]? = nil, excludedIndices: [Int]? = nil)
    case reject(
        transferId: String,
        reason: String,
        needed: Int64? = nil,
        available: Int64? = nil,
        fileIndex: Int? = nil,
        maxSize: Int64? = nil
    )
    case resume(
        transferId: String,
        fileIndex: Int,
        seq: Int64,
        bitfieldB64: String,
        streams: Int = 1
    )
    case cancel(transferId: String, reason: String)
    case complete(transferId: String, fileIndex: Int, merkleRoot: String)
    case verified(transferId: String, fileIndex: Int)
    case deltaProbe(transferId: String, fileIndex: Int, seq: Int64, hashes: [DeltaProbeHash])
    case deltaMatch(transferId: String, fileIndex: Int, seq: Int64, matched: [Int])
    case swarmJoin(originId: String, groupId: String, transferId: String)
    case swarmLeave(originId: String, groupId: String, reason: String)
    case swarmHashes(groupId: String, transferId: String, fileIndex: Int, startBlock: Int, hashesB64: String)
    case swarmState(originId: String, groupId: String, fileIndex: Int, contiguousEnd: Int, extraBlocks: [Int])
    case swarmHave(originId: String, groupId: String, fileIndex: Int, blocks: [Int])
    case swarmPull(originId: String, groupId: String, fileIndex: Int, seq: Int64, blocks: [Int], urgent: Bool)
    case swarmPullReject(originId: String, groupId: String, fileIndex: Int, seq: Int64, blocks: [Int], reason: String)
    case transferPause(transferId: String)
    case transferResume(transferId: String)
    case ping(t: Int64)
    case pong(t: Int64)

    public var typeName: String {
        switch self {
        case .hello: return "hello"
        case .controlOpen: return "control_open"
        case .dataOpen: return "data_open"
        case .dataStreamOpen: return "data_stream_open"
        case .swarmDataOpen: return "swarm_data_open"
        case .pairRequest: return "pair_request"
        case .pairCommit: return "pair_commit"
        case .pairNonce: return "pair_nonce"
        case .pairReveal: return "pair_reveal"
        case .pairConfirm: return "pair_confirm"
        case .pairAbort: return "pair_abort"
        case .chatText: return "chat_text"
        case .clipboard: return "clipboard"
        case .offer: return "offer"
        case .offerChunk: return "offer_chunk"
        case .accept: return "accept"
        case .reject: return "reject"
        case .resume: return "resume"
        case .cancel: return "cancel"
        case .complete: return "complete"
        case .verified: return "verified"
        case .deltaProbe: return "delta_probe"
        case .deltaMatch: return "delta_match"
        case .swarmJoin: return "swarm_join"
        case .swarmLeave: return "swarm_leave"
        case .swarmHashes: return "swarm_hashes"
        case .swarmState: return "swarm_state"
        case .swarmHave: return "swarm_have"
        case .swarmPull: return "swarm_pull"
        case .swarmPullReject: return "swarm_pull_reject"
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

        case let .dataOpen(transferId, fileIndex, resumeSeq):
            return [
                "type": "data_open",
                "transfer_id": transferId,
                "file_index": fileIndex,
                "resume_seq": resumeSeq,
            ]

        case let .dataStreamOpen(transferId, streamId, seq):
            return [
                "type": "data_stream_open",
                "transfer_id": transferId,
                "stream_id": streamId,
                "seq": seq,
            ]

        case let .swarmDataOpen(originId, groupId, pullerId, seq):
            return [
                "type": "swarm_data_open",
                "origin_id": originId,
                "group_id": groupId,
                "puller_id": pullerId,
                "seq": seq,
            ]

        case let .pairRequest(cert):
            return ["type": "pair_request", "cert": cert]

        case let .pairCommit(commitment):
            return ["type": "pair_commit", "commitment": commitment]

        case let .pairNonce(nonce, signature):
            return ["type": "pair_nonce", "nonce": nonce, "signature": signature]

        case let .pairReveal(nonce):
            return ["type": "pair_reveal", "nonce": nonce]

        case .pairConfirm:
            return ["type": "pair_confirm"]

        case let .pairAbort(reason):
            return ["type": "pair_abort", "reason": reason]

        case let .chatText(msgId, text):
            return ["type": "chat_text", "msg_id": msgId, "text": text]

        case let .clipboard(clipId, kind, sha256, total, index, count, data):
            return [
                "type": "clipboard",
                "clip_id": clipId,
                "kind": kind,
                "sha256": sha256,
                "total": total,
                "index": index,
                "count": count,
                "data": data,
            ]

        case let .offer(transferId, blockSize, files, delta, swarm, totalFiles, manifestChunks):
            var dict: [String: Any] = [
                "type": "offer",
                "transfer_id": transferId,
                "block_size": blockSize,
                "files": files.map { $0.toDictionary() },
            ]
            if delta {
                dict["delta"] = true
            }
            if let swarm {
                dict["swarm"] = swarm.toDictionary()
            }
            if let totalFiles {
                dict["total_files"] = totalFiles
            }
            if let manifestChunks {
                dict["manifest_chunks"] = manifestChunks
            }
            return dict

        case let .offerChunk(transferId, chunkIndex, files):
            return [
                "type": "offer_chunk",
                "transfer_id": transferId,
                "chunk_index": chunkIndex,
                "files": files.map { $0.toDictionary() },
            ]

        case let .accept(transferId, fileIndices, excludedIndices):
            var dict: [String: Any] = ["type": "accept", "transfer_id": transferId]
            if let fileIndices { dict["file_indices"] = fileIndices }
            if let excludedIndices { dict["excluded_indices"] = excludedIndices }
            return dict

        case let .reject(transferId, reason, needed, available, fileIndex, maxSize):
            var dict: [String: Any] = [
                "type": "reject",
                "transfer_id": transferId,
                "reason": reason,
            ]
            if let needed { dict["needed"] = needed }
            if let available { dict["available"] = available }
            if let fileIndex { dict["file_index"] = fileIndex }
            if let maxSize { dict["max_size"] = maxSize }
            return dict

        case let .resume(transferId, fileIndex, seq, bitfieldB64, streams):
            var dict: [String: Any] = [
                "type": "resume",
                "transfer_id": transferId,
                "file_index": fileIndex,
                "seq": seq,
                "bitfield": bitfieldB64,
            ]
            if streams > 1 {
                dict["streams"] = streams
            }
            return dict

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

        case let .deltaProbe(transferId, fileIndex, seq, hashes):
            let pairs: [[Any]] = hashes.map { [$0.blockIndex, $0.sha256] }
            return [
                "type": "delta_probe",
                "transfer_id": transferId,
                "file_index": fileIndex,
                "seq": seq,
                "hashes": pairs,
            ]

        case let .deltaMatch(transferId, fileIndex, seq, matched):
            return [
                "type": "delta_match",
                "transfer_id": transferId,
                "file_index": fileIndex,
                "seq": seq,
                "matched": matched,
            ]

        case let .swarmJoin(originId, groupId, transferId):
            return [
                "type": "swarm_join",
                "origin_id": originId,
                "group_id": groupId,
                "transfer_id": transferId,
            ]

        case let .swarmLeave(originId, groupId, reason):
            return [
                "type": "swarm_leave",
                "origin_id": originId,
                "group_id": groupId,
                "reason": reason,
            ]

        case let .swarmHashes(groupId, transferId, fileIndex, startBlock, hashesB64):
            return [
                "type": "swarm_hashes",
                "group_id": groupId,
                "transfer_id": transferId,
                "file_index": fileIndex,
                "start_block": startBlock,
                "hashes": hashesB64,
            ]

        case let .swarmState(originId, groupId, fileIndex, contiguousEnd, extraBlocks):
            var dict: [String: Any] = [
                "type": "swarm_state",
                "origin_id": originId,
                "group_id": groupId,
                "file_index": fileIndex,
                "contiguous_end": contiguousEnd,
            ]
            if !extraBlocks.isEmpty {
                dict["extra_blocks"] = extraBlocks
            }
            return dict

        case let .swarmHave(originId, groupId, fileIndex, blocks):
            return [
                "type": "swarm_have",
                "origin_id": originId,
                "group_id": groupId,
                "file_index": fileIndex,
                "blocks": blocks,
            ]

        case let .swarmPull(originId, groupId, fileIndex, seq, blocks, urgent):
            var dict: [String: Any] = [
                "type": "swarm_pull",
                "origin_id": originId,
                "group_id": groupId,
                "file_index": fileIndex,
                "seq": seq,
                "blocks": blocks,
            ]
            if urgent {
                dict["urgent"] = true
            }
            return dict

        case let .swarmPullReject(originId, groupId, fileIndex, seq, blocks, reason):
            return [
                "type": "swarm_pull_reject",
                "origin_id": originId,
                "group_id": groupId,
                "file_index": fileIndex,
                "seq": seq,
                "blocks": blocks,
                "reason": reason,
            ]

        case let .transferPause(transferId):
            return ["type": "transfer_pause", "transfer_id": transferId]

        case let .transferResume(transferId):
            return ["type": "transfer_resume", "transfer_id": transferId]

        case let .ping(t):
            return ["type": "ping", "t": t]

        case let .pong(t):
            return ["type": "pong", "t": t]
        }
    }

    public static func fromDictionary(_ dict: [String: Any]) throws -> TeleportMessage {
        guard let rawType = dict["type"] else {
            throw MessageError.missingType
        }
        guard let type = rawType as? String, !type.isEmpty else {
            throw MessageError.invalidField("type")
        }

        switch type {
        case "hello":
            let proto = try strictInt(dict, "protocol")
            guard proto >= 1 else {
                throw MessageError.invalidField("protocol")
            }
            let deviceId = try validateHex32CharId(dict, "device_id")
            let name = try validateDisplayText(dict["name"], field: "name", maxLength: maxNameLength)
            let appVersion = try validateDisplayText(dict["app_version"], field: "app_version", maxLength: maxAppVersionLength)
            let os = try validateOS(dict, "os")
            let caps: [String]
            if let rawCaps = dict["capabilities"] {
                caps = try validateCapabilities(rawCaps)
            } else {
                caps = []
            }
            return .hello(
                protocolVersion: proto,
                deviceId: deviceId,
                name: name,
                appVersion: appVersion,
                os: os,
                capabilities: caps
            )

        case "control_open":
            return .controlOpen

        case "data_open":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let resumeSeq = try strictInt64Range(dict, "resume_seq", min: 1, max: maxSafeInteger)
            return .dataOpen(transferId: transferId, fileIndex: fileIndex, resumeSeq: resumeSeq)

        case "data_stream_open":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let streamId = try strictIntRange(dict, "stream_id", min: 0, max: maxDataStreams - 1)
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            return .dataStreamOpen(transferId: transferId, streamId: streamId, seq: seq)

        case "swarm_data_open":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let pullerId = try validateHex32CharId(dict, "puller_id")
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            return .swarmDataOpen(originId: originId, groupId: groupId, pullerId: pullerId, seq: seq)

        case "pair_request":
            let cert = try strictString(dict, "cert")
            guard cert.count <= maxCertPemLength, cert.hasPrefix(certPemHeader) else {
                throw MessageError.invalidField("cert")
            }
            return .pairRequest(cert: cert)

        case "pair_commit":
            let commit = try validateHex64Char(dict, "commitment")
            return .pairCommit(commitment: commit)

        case "pair_nonce":
            let nonce = try validateHex64Char(dict, "nonce")
            let signature = try strictString(dict, "signature")
            guard TeleportCrypto.isLowercaseHex(signature, exactLength: PairingCode.proofSignatureSize * 2) else {
                throw MessageError.invalidField("signature")
            }
            return .pairNonce(nonce: nonce, signature: signature)

        case "pair_reveal":
            let nonce = try validateHex64Char(dict, "nonce")
            return .pairReveal(nonce: nonce)

        case "pair_confirm":
            return .pairConfirm

        case "pair_abort":
            let reason = try validateReason(dict, "reason")
            return .pairAbort(reason: reason)

        case "chat_text":
            let msgId = try validateHex32CharId(dict, "msg_id")
            let text = try strictString(dict, "text")
            guard !text.isEmpty, text.utf8.count <= maxChatTextBytes else {
                throw MessageError.invalidField("text")
            }
            return .chatText(msgId: msgId, text: text)

        case "clipboard":
            let clipId = try validateHex32CharId(dict, "clip_id")
            let kind = try validateClipKind(dict, "kind")
            let sha256 = try validateHex64Char(dict, "sha256")
            let total = try strictInt64Range(dict, "total", min: 1, max: maxSafeInteger)
            let index = try strictInt64Range(dict, "index", min: 0, max: maxSafeInteger)
            let count = try strictInt64Range(dict, "count", min: 1, max: maxSafeInteger)
            guard index < count else {
                throw MessageError.invalidField("index")
            }
            let data = try strictString(dict, "data")
            guard !data.isEmpty else {
                throw MessageError.invalidField("data")
            }
            if kind == "image/png" {
                guard let decoded = TeleportCrypto.strictBase64Decode(data), !decoded.isEmpty else {
                    throw MessageError.invalidField("data")
                }
            }
            return .clipboard(
                clipId: clipId,
                kind: kind,
                sha256: sha256,
                total: total,
                index: index,
                count: count,
                data: data
            )

        case "offer":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let blockSize = try strictInt(dict, "block_size")
            guard blockSize == Blocks.blockSize else {
                throw MessageError.invalidField("block_size")
            }
            guard let rawFiles = dict["files"] as? [Any] else {
                throw MessageError.invalidField("files")
            }
            let delta: Bool
            if dict["delta"] != nil {
                delta = try strictBool(dict, "delta")
            } else {
                delta = false
            }
            let swarm: SwarmOffer?
            if let rawSwarm = dict["swarm"] {
                if rawSwarm is NSNull {
                    throw MessageError.invalidField("swarm")
                }
                swarm = try SwarmOffer.fromDictionary(rawSwarm)
            } else {
                swarm = nil
            }
            let totalFiles: Int?
            if dict["total_files"] != nil {
                totalFiles = try strictIntRange(dict, "total_files", min: 1, max: maxOfferFiles)
            } else {
                totalFiles = nil
            }
            let manifestChunks: Int?
            if dict["manifest_chunks"] != nil {
                manifestChunks = try strictIntRange(dict, "manifest_chunks", min: 1, max: maxOfferChunks)
            } else {
                manifestChunks = nil
            }

            if totalFiles == nil && manifestChunks == nil {
                guard !rawFiles.isEmpty, rawFiles.count <= maxOfferFiles else {
                    throw MessageError.invalidField("files")
                }
            } else {
                guard let tf = totalFiles, let mc = manifestChunks, mc <= tf else {
                    throw MessageError.invalidField("manifest_chunks")
                }
                guard rawFiles.isEmpty else {
                    throw MessageError.invalidField("files")
                }
            }

            var entries: [OfferFileEntry] = []
            entries.reserveCapacity(rawFiles.count)
            for rawItem in rawFiles {
                guard let item = rawItem as? [String: Any] else {
                    throw MessageError.invalidField("files")
                }
                entries.append(try OfferFileEntry.fromDictionary(item))
            }
            return .offer(
                transferId: transferId,
                blockSize: blockSize,
                files: entries,
                delta: delta,
                swarm: swarm,
                totalFiles: totalFiles,
                manifestChunks: manifestChunks
            )

        case "offer_chunk":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let chunkIndex = try strictIntRange(dict, "chunk_index", min: 0, max: maxOfferChunks - 1)
            guard let rawFiles = dict["files"] as? [Any],
                  !rawFiles.isEmpty,
                  rawFiles.count <= maxOfferFiles else {
                throw MessageError.invalidField("files")
            }
            var entries: [OfferFileEntry] = []
            entries.reserveCapacity(rawFiles.count)
            for rawItem in rawFiles {
                guard let item = rawItem as? [String: Any] else {
                    throw MessageError.invalidField("files")
                }
                entries.append(try OfferFileEntry.fromDictionary(item))
            }
            return .offerChunk(transferId: transferId, chunkIndex: chunkIndex, files: entries)

        case "accept":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndices: [Int]?
            if let raw = dict["file_indices"] {
                fileIndices = try validateStrictlyIncreasingIndices(raw, field: "file_indices", minCount: 1, maxCount: maxOfferFiles, maxValue: maxOfferFiles - 1)
            } else {
                fileIndices = nil
            }
            let excludedIndices: [Int]?
            if let raw = dict["excluded_indices"] {
                excludedIndices = try validateStrictlyIncreasingIndices(raw, field: "excluded_indices", minCount: 1, maxCount: maxOfferFiles, maxValue: maxOfferFiles - 1)
            } else {
                excludedIndices = nil
            }
            if fileIndices != nil && excludedIndices != nil {
                throw MessageError.invalidField("file_indices")
            }
            return .accept(transferId: transferId, fileIndices: fileIndices, excludedIndices: excludedIndices)

        case "reject":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let reason = try validateReason(dict, "reason")
            let needed: Int64? = dict["needed"] != nil
                ? try strictInt64Range(dict, "needed", min: 0, max: maxSafeInteger)
                : nil
            let available: Int64? = dict["available"] != nil
                ? try strictInt64Range(dict, "available", min: 0, max: maxSafeInteger)
                : nil
            let fileIndex: Int? = dict["file_index"] != nil
                ? try validateFileIndex(dict, "file_index")
                : nil
            let maxSize: Int64? = dict["max_size"] != nil
                ? try strictInt64Range(dict, "max_size", min: 0, max: maxSafeInteger)
                : nil
            if reason == "no_space" && (needed == nil || available == nil) {
                throw MessageError.invalidField("needed")
            }
            if reason == "file_too_large" && (fileIndex == nil || maxSize == nil) {
                throw MessageError.invalidField("file_index")
            }
            return .reject(
                transferId: transferId,
                reason: reason,
                needed: needed,
                available: available,
                fileIndex: fileIndex,
                maxSize: maxSize
            )

        case "resume":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            let bf = try strictString(dict, "bitfield")
            guard bf.utf8.count <= maxBitfieldBase64Length,
                  let decoded = TeleportCrypto.strictBase64Decode(bf),
                  decoded.count <= maxBitfieldBytes else {
                throw MessageError.invalidField("bitfield")
            }
            let streams: Int
            if dict["streams"] != nil {
                streams = try strictIntRange(dict, "streams", min: 1, max: maxDataStreams)
            } else {
                streams = 1
            }
            return .resume(transferId: transferId, fileIndex: fileIndex, seq: seq, bitfieldB64: bf, streams: streams)

        case "cancel":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let reason = try validateReason(dict, "reason")
            return .cancel(transferId: transferId, reason: reason)

        case "complete":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let root = try validateHex64Char(dict, "merkle_root")
            return .complete(transferId: transferId, fileIndex: fileIndex, merkleRoot: root)

        case "verified":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            return .verified(transferId: transferId, fileIndex: fileIndex)

        case "delta_probe":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            guard let rawHashes = dict["hashes"] as? [Any],
                  !rawHashes.isEmpty,
                  rawHashes.count <= maxDeltaProbe else {
                throw MessageError.invalidField("hashes")
            }
            var parsed: [DeltaProbeHash] = []
            parsed.reserveCapacity(rawHashes.count)
            var prev = -1
            for item in rawHashes {
                guard let pair = item as? [Any], pair.count == 2 else {
                    throw MessageError.invalidField("hashes")
                }
                let idx64 = try strictInt64Value(pair[0], field: "hashes.index")
                guard idx64 >= 0, idx64 < Int64(Blocks.maxBlocks) else {
                    throw MessageError.invalidField("hashes.index")
                }
                let idx = Int(idx64)
                guard idx > prev else {
                    throw MessageError.invalidField("hashes")
                }
                prev = idx
                guard let digest = pair[1] as? String,
                      TeleportCrypto.isLowercaseHex(digest, exactLength: 64) else {
                    throw MessageError.invalidField("hashes.sha256")
                }
                parsed.append(DeltaProbeHash(blockIndex: idx, sha256: digest))
            }
            return .deltaProbe(transferId: transferId, fileIndex: fileIndex, seq: seq, hashes: parsed)

        case "delta_match":
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            guard let rawMatched = dict["matched"] else {
                throw MessageError.invalidField("matched")
            }
            let matched = try validateStrictlyIncreasingIndices(
                rawMatched,
                field: "matched",
                minCount: 0,
                maxCount: maxDeltaProbe,
                maxValue: Blocks.maxBlocks - 1
            )
            return .deltaMatch(transferId: transferId, fileIndex: fileIndex, seq: seq, matched: matched)

        case "swarm_join":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let transferId = try validateHex32CharId(dict, "transfer_id")
            return .swarmJoin(originId: originId, groupId: groupId, transferId: transferId)

        case "swarm_leave":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let reason = try validateReason(dict, "reason")
            return .swarmLeave(originId: originId, groupId: groupId, reason: reason)

        case "swarm_hashes":
            let groupId = try validateHex32CharId(dict, "group_id")
            let transferId = try validateHex32CharId(dict, "transfer_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let startBlock = try strictIntRange(dict, "start_block", min: 0, max: Blocks.maxBlocks - 1)
            let hashesB64 = try strictString(dict, "hashes")
            guard !hashesB64.isEmpty,
                  let decoded = TeleportCrypto.strictBase64Decode(hashesB64),
                  !decoded.isEmpty,
                  decoded.count % Blocks.hashSize == 0 else {
                throw MessageError.invalidField("hashes")
            }
            let hashCount = decoded.count / Blocks.hashSize
            guard hashCount <= maxSwarmHashBatch, startBlock + hashCount <= Blocks.maxBlocks else {
                throw MessageError.invalidField("hashes")
            }
            return .swarmHashes(
                groupId: groupId,
                transferId: transferId,
                fileIndex: fileIndex,
                startBlock: startBlock,
                hashesB64: hashesB64
            )

        case "swarm_state":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let contiguousEnd = try strictIntRange(dict, "contiguous_end", min: 0, max: Blocks.maxBlocks)
            let extraBlocks: [Int]
            if let rawExtra = dict["extra_blocks"] {
                extraBlocks = try validateStrictlyIncreasingIndices(
                    rawExtra,
                    field: "extra_blocks",
                    minCount: 0,
                    maxCount: maxSwarmBlockList,
                    minValue: contiguousEnd,
                    maxValue: Blocks.maxBlocks - 1
                )
            } else {
                extraBlocks = []
            }
            return .swarmState(
                originId: originId,
                groupId: groupId,
                fileIndex: fileIndex,
                contiguousEnd: contiguousEnd,
                extraBlocks: extraBlocks
            )

        case "swarm_have":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            guard let rawBlocks = dict["blocks"] else {
                throw MessageError.invalidField("blocks")
            }
            let blocks = try validateStrictlyIncreasingIndices(
                rawBlocks,
                field: "blocks",
                minCount: 1,
                maxCount: maxSwarmBlockList,
                maxValue: Blocks.maxBlocks - 1
            )
            return .swarmHave(originId: originId, groupId: groupId, fileIndex: fileIndex, blocks: blocks)

        case "swarm_pull":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            guard let rawBlocks = dict["blocks"] else {
                throw MessageError.invalidField("blocks")
            }
            let blocks = try validateStrictlyIncreasingIndices(
                rawBlocks,
                field: "blocks",
                minCount: 1,
                maxCount: maxSwarmBlockList,
                maxValue: Blocks.maxBlocks - 1
            )
            let urgent: Bool
            if dict["urgent"] != nil {
                urgent = try strictBool(dict, "urgent")
            } else {
                urgent = false
            }
            return .swarmPull(
                originId: originId,
                groupId: groupId,
                fileIndex: fileIndex,
                seq: seq,
                blocks: blocks,
                urgent: urgent
            )

        case "swarm_pull_reject":
            let originId = try validateHex32CharId(dict, "origin_id")
            let groupId = try validateHex32CharId(dict, "group_id")
            let fileIndex = try validateFileIndex(dict, "file_index")
            let seq = try strictInt64Range(dict, "seq", min: 1, max: maxSafeInteger)
            guard let rawBlocks = dict["blocks"] else {
                throw MessageError.invalidField("blocks")
            }
            let blocks = try validateStrictlyIncreasingIndices(
                rawBlocks,
                field: "blocks",
                minCount: 1,
                maxCount: maxSwarmBlockList,
                maxValue: Blocks.maxBlocks - 1
            )
            let reason = try validateReason(dict, "reason")
            return .swarmPullReject(
                originId: originId,
                groupId: groupId,
                fileIndex: fileIndex,
                seq: seq,
                blocks: blocks,
                reason: reason
            )

        case "transfer_pause":
            return .transferPause(transferId: try validateHex32CharId(dict, "transfer_id"))

        case "transfer_resume":
            return .transferResume(transferId: try validateHex32CharId(dict, "transfer_id"))

        case "ping":
            let t = try strictInt64Range(dict, "t", min: 0, max: maxSafeInteger)
            return .ping(t: t)

        case "pong":
            let t = try strictInt64Range(dict, "t", min: 0, max: maxSafeInteger)
            return .pong(t: t)

        default:
            throw MessageError.unknownType(type)
        }
    }

    // MARK: - Kiểm tra loại kết nối (khớp `protocol.md` mục 2.1, 3.3 và `messages.json`)

    public static func openingKind(for message: TeleportMessage, hasClientCert: Bool) throws -> ConnectionKind {
        switch message {
        case .pairRequest where !hasClientCert:
            return .pairing
        case .controlOpen where hasClientCert:
            return .control
        case .dataOpen where hasClientCert,
             .dataStreamOpen where hasClientCert,
             .swarmDataOpen where hasClientCert:
            return .data
        default:
            throw MessageError.wrongConnectionKind("\(message.typeName) không hợp lệ khi mở đầu (hasClientCert=\(hasClientCert))")
        }
    }

    public static func checkConnectionKind(
        _ message: TeleportMessage,
        kind: ConnectionKind,
        hasClientCert: Bool? = nil
    ) throws {
        if kind == .opening {
            guard let certFlag = hasClientCert else {
                throw MessageError.wrongConnectionKind("Thiếu trạng thái chứng chỉ client cho kết nối mở đầu")
            }
            _ = try openingKind(for: message, hasClientCert: certFlag)
            return
        }
        let allowed = allowedTypes(for: kind)
        guard allowed.contains(message.typeName) else {
            throw MessageError.wrongConnectionKind("\(message.typeName) không được phép trên kết nối \(kind.rawValue)")
        }
    }

    public static func allowedTypes(for kind: ConnectionKind) -> Set<String> {
        switch kind {
        case .opening:
            return ["pair_request", "control_open", "data_open", "data_stream_open", "swarm_data_open"]
        case .pairing:
            return ["pair_request", "pair_commit", "pair_nonce", "pair_reveal", "pair_confirm", "pair_abort"]
        case .control:
            return [
                "ping", "pong",
                "offer", "offer_chunk", "accept", "reject", "resume", "complete", "verified", "cancel",
                "delta_probe", "delta_match",
                "swarm_join", "swarm_leave", "swarm_hashes", "swarm_state", "swarm_have", "swarm_pull", "swarm_pull_reject",
                "clipboard", "chat_text",
                "transfer_pause", "transfer_resume",
            ]
        case .quickControl:
            return [
                "ping", "pong",
                "offer", "offer_chunk", "accept", "reject", "resume", "complete", "verified", "cancel",
                "transfer_pause", "transfer_resume",
            ]
        case .data, .quickData:
            return []
        }
    }

    // MARK: - Bộ kiểm chặt kiểu JSON (không chuyển qua Double, từ chối Bool và số thực kể cả 1.0)

    internal static func strictString(_ dict: [String: Any], _ key: String) throws -> String {
        guard let value = dict[key] as? String else {
            throw MessageError.invalidField(key)
        }
        return value
    }

    internal static func strictBool(_ dict: [String: Any], _ key: String) throws -> Bool {
        guard let number = dict[key] as? NSNumber,
              CFGetTypeID(number) == CFBooleanGetTypeID() else {
            throw MessageError.invalidField(key)
        }
        return number.boolValue
    }

    internal static func strictInt(_ dict: [String: Any], _ key: String) throws -> Int {
        let val = try strictInt64(dict, key)
        guard val >= Int64(Int.min), val <= Int64(Int.max) else {
            throw MessageError.invalidField(key)
        }
        return Int(val)
    }

    internal static func strictIntRange(_ dict: [String: Any], _ key: String, min lo: Int, max hi: Int) throws -> Int {
        let val = try strictInt(dict, key)
        guard val >= lo, val <= hi else {
            throw MessageError.invalidField(key)
        }
        return val
    }

    internal static func strictInt64(_ dict: [String: Any], _ key: String) throws -> Int64 {
        guard let raw = dict[key] else {
            throw MessageError.invalidField(key)
        }
        return try strictInt64Value(raw, field: key)
    }

    internal static func strictInt64Range(_ dict: [String: Any], _ key: String, min lo: Int64, max hi: Int64) throws -> Int64 {
        let val = try strictInt64(dict, key)
        guard val >= lo, val <= hi else {
            throw MessageError.invalidField(key)
        }
        return val
    }

    /// Kiểm tra chặt kiểu nguyên 64 bit mà không ép qua `Double` (tránh lọt `1.0` và mất độ chính xác > 2^53).
    internal static func strictInt64Value(_ raw: Any, field: String) throws -> Int64 {
        guard let number = raw as? NSNumber else {
            throw MessageError.invalidField(field)
        }
        if CFGetTypeID(number) == CFBooleanGetTypeID() {
            throw MessageError.invalidField(field)
        }
        let cfNum = number as CFNumber
        if CFNumberIsFloatType(cfNum) {
            throw MessageError.invalidField(field)
        }
        var result: Int64 = 0
        guard CFNumberGetValue(cfNum, .sInt64Type, &result) else {
            throw MessageError.invalidField(field)
        }
        return result
    }

    // MARK: - Kiểm tra định dạng trường

    private static let forbiddenDisplayScalars: Set<UInt32> = [
        0x2028, 0x2029,
        0x200B, 0xFEFF, 0x2060,
        0x200E, 0x200F,
        0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
        0x2066, 0x2067, 0x2068, 0x2069,
    ]

    private static func isControlScalar(_ v: UInt32) -> Bool {
        v <= 0x1F || (v >= 0x7F && v <= 0x9F)
    }

    private static func validateHex32CharId(_ dict: [String: Any], _ key: String) throws -> String {
        let s = try strictString(dict, key)
        guard TeleportCrypto.isLowercaseHex(s, exactLength: 32) else {
            throw MessageError.invalidField(key)
        }
        return s
    }

    private static func validateHex64Char(_ dict: [String: Any], _ key: String) throws -> String {
        let s = try strictString(dict, key)
        guard TeleportCrypto.isLowercaseHex(s, exactLength: 64) else {
            throw MessageError.invalidField(key)
        }
        return s
    }

    private static func validateFileIndex(_ dict: [String: Any], _ key: String) throws -> Int {
        try strictIntRange(dict, key, min: 0, max: maxOfferFiles - 1)
    }

    private static func validateDisplayText(_ raw: Any?, field: String, maxLength: Int) throws -> String {
        guard let value = raw as? String else {
            throw MessageError.invalidField(field)
        }
        let scalarCount = value.unicodeScalars.count
        guard scalarCount >= 1, scalarCount <= maxLength else {
            throw MessageError.invalidField(field)
        }
        if value != value.trimmingCharacters(in: .whitespacesAndNewlines) {
            throw MessageError.invalidField(field)
        }
        for scalar in value.unicodeScalars {
            let v = scalar.value
            if isControlScalar(v) || forbiddenDisplayScalars.contains(v) {
                throw MessageError.invalidField(field)
            }
        }
        return value
    }

    private static func validateOS(_ dict: [String: Any], _ key: String) throws -> String {
        let s = try strictString(dict, key)
        guard !s.isEmpty, s.utf8.count <= 16 else {
            throw MessageError.invalidField(key)
        }
        for b in s.utf8 {
            let valid = (b >= 97 && b <= 122) || (b >= 48 && b <= 57) || b == 95
            if !valid { throw MessageError.invalidField(key) }
        }
        return s
    }

    private static func validateReason(_ dict: [String: Any], _ key: String) throws -> String {
        let s = try strictString(dict, key)
        guard !s.isEmpty, s.utf8.count <= 32 else {
            throw MessageError.invalidField(key)
        }
        for b in s.utf8 {
            let valid = (b >= 97 && b <= 122) || b == 95
            if !valid { throw MessageError.invalidField(key) }
        }
        return s
    }

    private static func validateCapabilities(_ raw: Any) throws -> [String] {
        guard let arr = raw as? [Any], arr.count <= maxCapabilities else {
            throw MessageError.invalidField("capabilities")
        }
        var result: [String] = []
        var seen = Set<String>()
        result.reserveCapacity(arr.count)
        for item in arr {
            guard let cap = item as? String, !cap.isEmpty, cap.utf8.count <= 32 else {
                throw MessageError.invalidField("capabilities")
            }
            let bytes = Array(cap.utf8)
            let first = bytes[0]
            let firstOk = (first >= 97 && first <= 122) || (first >= 48 && first <= 57)
            guard firstOk else {
                throw MessageError.invalidField("capabilities")
            }
            for b in bytes.dropFirst() {
                let ok = (b >= 97 && b <= 122) || (b >= 48 && b <= 57) || b == 46 || b == 95 || b == 45
                if !ok { throw MessageError.invalidField("capabilities") }
            }
            guard seen.insert(cap).inserted else {
                throw MessageError.invalidField("capabilities")
            }
            result.append(cap)
        }
        return result
    }

    private static func validateClipKind(_ dict: [String: Any], _ key: String) throws -> String {
        let s = try strictString(dict, key)
        guard !s.isEmpty, s.utf8.count <= 64 else {
            throw MessageError.invalidField(key)
        }
        let parts = s.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count == 1 || parts.count == 2 else {
            throw MessageError.invalidField(key)
        }
        for part in parts {
            let bytes = Array(part.utf8)
            guard let first = bytes.first,
                  (first >= 97 && first <= 122) || (first >= 48 && first <= 57) else {
                throw MessageError.invalidField(key)
            }
            for b in bytes.dropFirst() {
                let ok = (b >= 97 && b <= 122) || (b >= 48 && b <= 57) || b == 46 || b == 43 || b == 45
                if !ok { throw MessageError.invalidField(key) }
            }
        }
        return s
    }

    internal static func validateOfferFileName(_ raw: Any?) throws -> String {
        guard let value = raw as? String else {
            throw MessageError.invalidField("name")
        }
        guard value.utf8.count <= maxFileNameBytes else {
            throw MessageError.invalidField("name")
        }
        for scalar in value.unicodeScalars {
            if isControlScalar(scalar.value) {
                throw MessageError.invalidField("name")
            }
        }
        return value
    }

    internal static func validateOfferRelPath(_ raw: Any?) throws -> String {
        guard let value = raw as? String else {
            throw MessageError.invalidField("rel_path")
        }
        if value.isEmpty { return "" }
        guard value.utf8.count <= maxRelPathBytes else {
            throw MessageError.invalidField("rel_path")
        }
        for scalar in value.unicodeScalars {
            if isControlScalar(scalar.value) {
                throw MessageError.invalidField("rel_path")
            }
        }
        if value.hasPrefix("/") || value.hasPrefix("\\") {
            throw MessageError.invalidField("rel_path")
        }
        let bytes = Array(value.utf8)
        if bytes.count >= 2,
           ((bytes[0] >= 65 && bytes[0] <= 90) || (bytes[0] >= 97 && bytes[0] <= 122)),
           bytes[1] == 58 { // ':'
            throw MessageError.invalidField("rel_path")
        }
        let normalized = value.replacingOccurrences(of: "\\", with: "/")
        for seg in normalized.split(separator: "/", omittingEmptySubsequences: false) {
            if seg == ".." {
                throw MessageError.invalidField("rel_path")
            }
        }
        return value
    }

    private static func validateStrictlyIncreasingIndices(
        _ raw: Any,
        field: String,
        minCount: Int,
        maxCount: Int,
        minValue: Int = 0,
        maxValue: Int
    ) throws -> [Int] {
        guard let arr = raw as? [Any],
              arr.count >= minCount,
              arr.count <= maxCount else {
            throw MessageError.invalidField(field)
        }
        var out: [Int] = []
        out.reserveCapacity(arr.count)
        var prev = minValue - 1
        for item in arr {
            let v64 = try strictInt64Value(item, field: field)
            guard v64 >= Int64(minValue), v64 <= Int64(maxValue) else {
                throw MessageError.invalidField(field)
            }
            let v = Int(v64)
            guard v > prev else {
                throw MessageError.invalidField(field)
            }
            prev = v
            out.append(v)
        }
        return out
    }
}

/// Bộ lắp ráp `offer` chia mảnh (`offer` + `offer_chunk`) trên một kết nối điều khiển (sans-IO).
public struct OfferAssembler: Sendable {
    public static let defaultMaxPending = 8

    private struct PendingOffer: Sendable {
        let transferId: String
        let blockSize: Int
        let delta: Bool
        let swarm: SwarmOffer?
        let expectedFiles: Int
        let expectedChunks: Int
        var nextChunk: Int = 0
        var files: [OfferFileEntry] = []
    }

    private let maxPending: Int
    private var pending: [String: PendingOffer] = [:]

    public init(maxPending: Int = defaultMaxPending) {
        self.maxPending = max(1, maxPending)
    }

    public mutating func clear() {
        pending.removeAll()
    }

    /// Nạp `offer` hoặc `offer_chunk`; trả về `.offer(...)` đầy đủ khi đã gom đủ mảnh, ngược lại `nil`.
    public mutating func feed(_ message: TeleportMessage) throws -> TeleportMessage? {
        switch message {
        case let .offer(transferId, blockSize, files, delta, swarm, totalFiles, manifestChunks):
            guard let expectedChunks = manifestChunks else {
                return message
            }
            guard let expectedFiles = totalFiles else {
                throw MessageError.invalidField("total_files")
            }
            if pending[transferId] != nil {
                pending.removeValue(forKey: transferId)
                throw MessageError.invalidField("transfer_id")
            }
            guard pending.count < maxPending else {
                throw MessageError.invalidField("manifest_chunks")
            }
            pending[transferId] = PendingOffer(
                transferId: transferId,
                blockSize: blockSize,
                delta: delta,
                swarm: swarm,
                expectedFiles: expectedFiles,
                expectedChunks: expectedChunks
            )
            return nil

        case let .offerChunk(transferId, chunkIndex, files):
            guard var state = pending[transferId] else {
                throw MessageError.invalidField("transfer_id")
            }
            guard chunkIndex == state.nextChunk else {
                pending.removeValue(forKey: transferId)
                throw MessageError.invalidField("chunk_index")
            }
            guard state.files.count + files.count <= state.expectedFiles else {
                pending.removeValue(forKey: transferId)
                throw MessageError.invalidField("files")
            }
            state.files.append(contentsOf: files)
            state.nextChunk += 1
            if state.nextChunk < state.expectedChunks {
                pending[transferId] = state
                return nil
            }
            pending.removeValue(forKey: transferId)
            guard state.files.count == state.expectedFiles else {
                throw MessageError.invalidField("total_files")
            }
            return .offer(
                transferId: state.transferId,
                blockSize: state.blockSize,
                files: state.files,
                delta: state.delta,
                swarm: state.swarm,
                totalFiles: nil,
                manifestChunks: nil
            )

        default:
            throw MessageError.invalidField("type")
        }
    }
}
