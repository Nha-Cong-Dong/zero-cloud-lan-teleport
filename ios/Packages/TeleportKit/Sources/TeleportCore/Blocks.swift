import Foundation

public enum BlockError: Error, Equatable, Sendable {
    case invalidFileSize
    case invalidBlockIndex
    case invalidHeaderLength
    case wrongBlockType(UInt8)
    case invalidBlockLength(Int)
    case invalidHashLength
    case indexOutOfRange
    case fileIndexOutOfRange
    case lengthMismatch(expected: Int, actual: Int)
}

public struct BlockHeader: Equatable, Sendable {
    public let index: UInt32
    public let length: UInt32
    public let sha256: Data

    public init(index: UInt32, length: UInt32, sha256: Data) {
        self.index = index
        self.length = length
        self.sha256 = sha256
    }
}

public struct StreamBlockHeader: Equatable, Sendable {
    public let fileIndex: UInt32
    public let blockIndex: UInt32
    public let length: UInt32
    public let sha256: Data

    public init(fileIndex: UInt32, blockIndex: UInt32, length: UInt32, sha256: Data) {
        self.fileIndex = fileIndex
        self.blockIndex = blockIndex
        self.length = length
        self.sha256 = sha256
    }
}

/// Định dạng khối dữ liệu 1 MiB và tiêu đề 41 byte (`0x02`) / 45 byte (`0x03`, `0x04`).
public enum Blocks {
    public static let blockSize = 1_048_576
    public static let maxBlocks = 4_194_304
    public static let maxFileSize: Int64 = 4_398_046_511_104
    public static let blockType: UInt8 = 0x02
    public static let swarmBlockType: UInt8 = 0x03
    public static let streamBlockType: UInt8 = 0x04
    public static let blockHeaderSize = 41
    public static let swarmBlockHeaderSize = 45
    public static let streamBlockHeaderSize = 45
    public static let hashSize = 32

    public static func blockCount(fileSize: Int64) throws -> Int {
        guard fileSize >= 0, fileSize <= maxFileSize else {
            throw BlockError.invalidFileSize
        }
        if fileSize == 0 { return 0 }
        return Int((fileSize + Int64(blockSize) - 1) / Int64(blockSize))
    }

    public static func blockLength(fileSize: Int64, index: Int) throws -> Int {
        let count = try blockCount(fileSize: fileSize)
        guard index >= 0, index < count else {
            throw BlockError.invalidBlockIndex
        }
        if index < count - 1 {
            return blockSize
        }
        let remainder = Int(fileSize % Int64(blockSize))
        return remainder == 0 ? blockSize : remainder
    }

    public static func encodeHeader(_ header: BlockHeader) throws -> Data {
        guard header.length > 0, Int(header.length) <= blockSize else {
            throw BlockError.invalidBlockLength(Int(header.length))
        }
        guard header.sha256.count == hashSize else {
            throw BlockError.invalidHashLength
        }
        var data = Data(capacity: blockHeaderSize)
        data.append(blockType)
        appendUInt32BE(&data, header.index)
        appendUInt32BE(&data, header.length)
        data.append(header.sha256)
        return data
    }

    public static func decodeHeader(_ data: Data) throws -> BlockHeader {
        guard data.count == blockHeaderSize else {
            throw BlockError.invalidHeaderLength
        }
        let base = data.startIndex
        let kind = data[base]
        guard kind == blockType else {
            throw BlockError.wrongBlockType(kind)
        }
        let index = readUInt32BE(data, offset: 1)
        let length = readUInt32BE(data, offset: 5)
        guard length > 0, Int(length) <= blockSize else {
            throw BlockError.invalidBlockLength(Int(length))
        }
        let hash = Data(data[(base + 9)..<(base + 41)])
        return BlockHeader(index: index, length: length, sha256: hash)
    }

    public static func checkBlock(_ header: BlockHeader, fileSize: Int64) throws {
        let count = try blockCount(fileSize: fileSize)
        guard Int(header.index) < count else {
            throw BlockError.indexOutOfRange
        }
        let expected = try blockLength(fileSize: fileSize, index: Int(header.index))
        guard Int(header.length) == expected else {
            throw BlockError.lengthMismatch(expected: expected, actual: Int(header.length))
        }
    }

    public static func encodeStreamHeader(_ header: StreamBlockHeader, type: UInt8 = streamBlockType) throws -> Data {
        guard header.length > 0, Int(header.length) <= blockSize else {
            throw BlockError.invalidBlockLength(Int(header.length))
        }
        guard header.sha256.count == hashSize else {
            throw BlockError.invalidHashLength
        }
        var data = Data(capacity: streamBlockHeaderSize)
        data.append(type)
        appendUInt32BE(&data, header.fileIndex)
        appendUInt32BE(&data, header.blockIndex)
        appendUInt32BE(&data, header.length)
        data.append(header.sha256)
        return data
    }

    public static func decodeStreamHeader(_ data: Data, expectedType: UInt8 = streamBlockType) throws -> StreamBlockHeader {
        guard data.count == streamBlockHeaderSize else {
            throw BlockError.invalidHeaderLength
        }
        let base = data.startIndex
        let kind = data[base]
        guard kind == expectedType else {
            throw BlockError.wrongBlockType(kind)
        }
        let fileIndex = readUInt32BE(data, offset: 1)
        let blockIndex = readUInt32BE(data, offset: 5)
        let length = readUInt32BE(data, offset: 9)
        guard length > 0, Int(length) <= blockSize else {
            throw BlockError.invalidBlockLength(Int(length))
        }
        let hash = Data(data[(base + 13)..<(base + 45)])
        return StreamBlockHeader(fileIndex: fileIndex, blockIndex: blockIndex, length: length, sha256: hash)
    }

    public static func checkStreamBlock(_ header: StreamBlockHeader, fileSizes: [Int64]) throws {
        let fIdx = Int(header.fileIndex)
        guard fIdx >= 0, fIdx < fileSizes.count else {
            throw BlockError.fileIndexOutOfRange
        }
        let single = BlockHeader(index: header.blockIndex, length: header.length, sha256: header.sha256)
        try checkBlock(single, fileSize: fileSizes[fIdx])
    }

    private static func appendUInt32BE(_ data: inout Data, _ value: UInt32) {
        var be = value.bigEndian
        withUnsafeBytes(of: &be) { data.append(contentsOf: $0) }
    }

    private static func readUInt32BE(_ data: Data, offset: Int) -> UInt32 {
        let b = data.startIndex + offset
        return (UInt32(data[b]) << 24)
            | (UInt32(data[b + 1]) << 16)
            | (UInt32(data[b + 2]) << 8)
            | UInt32(data[b + 3])
    }
}
