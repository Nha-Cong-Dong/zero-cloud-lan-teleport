import Foundation
import TeleportCore

public enum DiskError: Error, Sendable {
    case fileNotFound
    case blockHashMismatch(Int)
    case merkleRootMismatch
    case insufficientSpace
}

/// Bộ thực thi I/O đĩa tuần tự cho lượt truyền (vai trò tương đương `DiskExecutor` ở bản Desktop).
/// Ghi tệp tạm `.part` + `.part.state` ở `Caches/.teleport/`, xác minh Merkle root rồi `moveItem`
/// nguyên tử sang `Documents/ZCL Teleport/` để hiện trực tiếp trong ứng dụng Tệp (Files) của iOS.
public actor DiskActor {
    public let stagingRootURL: URL
    public let receiveRootURL: URL

    public init(stagingRootURL: URL, receiveRootURL: URL) {
        self.stagingRootURL = stagingRootURL
        self.receiveRootURL = receiveRootURL
    }

    public func prepareReceiveSession(
        transferId: String,
        fileIndex: Int,
        relPath: String,
        fileSize: Int64
    ) throws -> (partURL: URL, stateURL: URL, bitfield: Bitfield) {
        let dir = stagingRootURL.appendingPathComponent(transferId, isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)

        let partURL = dir.appendingPathComponent("file_\(fileIndex).part")
        let stateURL = dir.appendingPathComponent("file_\(fileIndex).part.state")
        let blockCount = try Blocks.blockCount(fileSize: fileSize)

        if FileManager.default.fileExists(atPath: partURL.path),
           let stateData = try? Data(contentsOf: stateURL),
           let record = try? JSONDecoder().decode(ResumeStateRecord.self, from: stateData),
           record.fileSize == fileSize,
           let bfBytes = TeleportCrypto.strictBase64Decode(record.bitfieldB64),
           let restored = try? Bitfield(blockCount: blockCount, bytes: bfBytes) {
            return (partURL, stateURL, restored)
        }

        FileManager.default.createFile(atPath: partURL.path, contents: nil)
        let handle = try FileHandle(forWritingTo: partURL)
        defer { try? handle.close() }
        try handle.truncate(atOffset: UInt64(max(0, fileSize)))

        let fresh = try Bitfield(blockCount: blockCount)
        try saveResumeState(
            stateURL: stateURL,
            transferId: transferId,
            fileIndex: fileIndex,
            relPath: relPath,
            fileSize: fileSize,
            bitfield: fresh,
            blockHashes: Array(repeating: "", count: blockCount)
        )
        return (partURL, stateURL, fresh)
    }

    /// Đọc đúng 1 khối (tối đa 1 MiB) từ tệp nguồn mà không nạp toàn bộ tệp vào RAM.
    public func readBlock(from sourceURL: URL, blockIndex: Int, fileSize: Int64) throws -> (Data, Data) {
        let length = try Blocks.blockLength(fileSize: fileSize, index: blockIndex)
        let offset = UInt64(blockIndex) * UInt64(Blocks.blockSize)
        let handle = try FileHandle(forReadingFrom: sourceURL)
        defer { try? handle.close() }
        try handle.seek(toOffset: offset)
        let chunk = try handle.read(upToCount: length) ?? Data()
        guard chunk.count == length else {
            throw DiskError.fileNotFound
        }
        let hash = TeleportCrypto.sha256(chunk)
        return (chunk, hash)
    }

    /// Kiểm tra SHA-256 khối dữ liệu, ghi tại offset chính xác vào `.part` và cập nhật `.part.state`.
    public func writeBlock(
        partURL: URL,
        stateURL: URL,
        transferId: String,
        fileIndex: Int,
        relPath: String,
        fileSize: Int64,
        header: BlockHeader,
        payload: Data,
        bitfield: inout Bitfield
    ) throws {
        let actualHash = TeleportCrypto.sha256(payload)
        guard actualHash == header.sha256 else {
            throw DiskError.blockHashMismatch(Int(header.index))
        }
        let offset = UInt64(header.index) * UInt64(Blocks.blockSize)
        let handle = try FileHandle(forWritingTo: partURL)
        defer { try? handle.close() }
        try handle.seek(toOffset: offset)
        try handle.write(contentsOf: payload)
        try bitfield.set(Int(header.index))

        try saveResumeState(
            stateURL: stateURL,
            transferId: transferId,
            fileIndex: fileIndex,
            relPath: relPath,
            fileSize: fileSize,
            bitfield: bitfield,
            blockHashes: []
        )
    }

    /// Tính lại Merkle root trực tiếp từ `.part` trên đĩa và di chuyển nguyên tử sang `Documents/ZCL Teleport/`.
    public func verifyAndFinalize(
        partURL: URL,
        stateURL: URL,
        relPath: String,
        fileSize: Int64,
        expectedMerkleRootHex: String,
        subfolderName: String? = nil
    ) throws -> URL {
        let cleanRel = try Filenames.sanitizeRelativePath(relPath)
        let blockCount = try Blocks.blockCount(fileSize: fileSize)
        var merkle = MerkleStream()

        if blockCount > 0 {
            let handle = try FileHandle(forReadingFrom: partURL)
            defer { try? handle.close() }
            for idx in 0..<blockCount {
                let len = try Blocks.blockLength(fileSize: fileSize, index: idx)
                let chunk = try handle.read(upToCount: len) ?? Data()
                guard chunk.count == len else { throw DiskError.merkleRootMismatch }
                try merkle.feed(TeleportCrypto.sha256(chunk))
            }
        }

        guard TeleportCrypto.constantTimeEqual(merkle.rootHex(), expectedMerkleRootHex) else {
            throw DiskError.merkleRootMismatch
        }

        let baseRoot: URL
        if let rawSub = subfolderName?.trimmingCharacters(in: .whitespacesAndNewlines), !rawSub.isEmpty {
            let cleanSub = Filenames.sanitizeComponent(rawSub)
            baseRoot = receiveRootURL.appendingPathComponent(cleanSub, isDirectory: true)
        } else {
            baseRoot = receiveRootURL
        }
        try FileManager.default.createDirectory(at: baseRoot, withIntermediateDirectories: true)
        let targetRawURL = baseRoot.appendingPathComponent(cleanRel)
        let parentDir = targetRawURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: parentDir, withIntermediateDirectories: true)

        let existing = Set((try? FileManager.default.contentsOfDirectory(atPath: parentDir.path)) ?? [])
        let finalName = Filenames.deduplicateName(targetRawURL.lastPathComponent, existing: existing)
        let finalURL = parentDir.appendingPathComponent(finalName)

        try FileManager.default.moveItem(at: partURL, to: finalURL)
        try? FileManager.default.removeItem(at: stateURL)
        return finalURL
    }

    public static func makeTransferSubfolderName(deviceName: String, at date: Date = Date()) -> String {
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.dateFormat = "yyyy-MM-dd HH-mm"
        let trimmed = deviceName.trimmingCharacters(in: .whitespacesAndNewlines)
        let label = trimmed.isEmpty ? "Device" : String(trimmed.prefix(40))
        return Filenames.sanitizeComponent("\(label) (\(fmt.string(from: date)))")
    }

    /// Tính Merkle root cho tệp nguồn trước khi gửi `complete`.
    public func computeMerkleRoot(for sourceURL: URL, fileSize: Int64) throws -> String {
        let blockCount = try Blocks.blockCount(fileSize: fileSize)
        var merkle = MerkleStream()
        if blockCount > 0 {
            let handle = try FileHandle(forReadingFrom: sourceURL)
            defer { try? handle.close() }
            for idx in 0..<blockCount {
                let len = try Blocks.blockLength(fileSize: fileSize, index: idx)
                let chunk = try handle.read(upToCount: len) ?? Data()
                guard chunk.count == len else { throw DiskError.fileNotFound }
                try merkle.feed(TeleportCrypto.sha256(chunk))
            }
        }
        return merkle.rootHex()
    }

    /// Dọn toàn bộ các thư mục nhận dở (`.part`/`.part.state`) trong bộ nhớ đệm.
    @discardableResult
    public func cleanOrphanPartials() -> Int {
        guard let entries = try? FileManager.default.contentsOfDirectory(
            at: stagingRootURL,
            includingPropertiesForKeys: nil
        ) else {
            return 0
        }
        var removed = 0
        for item in entries {
            if (try? FileManager.default.removeItem(at: item)) != nil {
                removed += 1
            }
        }
        return removed
    }

    private func saveResumeState(
        stateURL: URL,
        transferId: String,
        fileIndex: Int,
        relPath: String,
        fileSize: Int64,
        bitfield: Bitfield,
        blockHashes: [String]
    ) throws {
        let record = ResumeStateRecord(
            transferId: transferId,
            fileIndex: fileIndex,
            relPath: relPath,
            fileSize: fileSize,
            bitfieldB64: TeleportCrypto.strictBase64Encode(bitfield.bytes),
            blockHashesHex: blockHashes
        )
        let data = try JSONEncoder().encode(record)
        try data.write(to: stateURL, options: .atomic)
    }
}
