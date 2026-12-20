import Foundation

public enum BitfieldError: Error, Equatable, Sendable {
    case invalidBlockCount
    case invalidByteLength(expected: Int, actual: Int)
    case nonZeroTrailingBits
    case indexOutOfRange
}

/// Bitfield theo dõi các khối đã nhận (MSB-first trong mỗi byte, bit thừa cuối phải bằng 0).
public struct Bitfield: Equatable, Sendable {
    public let blockCount: Int
    public private(set) var bytes: Data

    public static func byteLength(for blockCount: Int) -> Int {
        guard blockCount > 0 else { return 0 }
        return (blockCount + 7) / 8
    }

    public init(blockCount: Int) throws {
        guard blockCount >= 0, blockCount <= Blocks.maxBlocks else {
            throw BitfieldError.invalidBlockCount
        }
        self.blockCount = blockCount
        self.bytes = Data(repeating: 0, count: Self.byteLength(for: blockCount))
    }

    public init(blockCount: Int, bytes: Data) throws {
        guard blockCount >= 0, blockCount <= Blocks.maxBlocks else {
            throw BitfieldError.invalidBlockCount
        }
        let expectedLen = Self.byteLength(for: blockCount)
        guard bytes.count == expectedLen else {
            throw BitfieldError.invalidByteLength(expected: expectedLen, actual: bytes.count)
        }
        let remainder = blockCount % 8
        if remainder != 0, let lastByte = bytes.last {
            let unusedMask: UInt8 = (1 << (8 - remainder)) - 1
            if (lastByte & unusedMask) != 0 {
                throw BitfieldError.nonZeroTrailingBits
            }
        }
        self.blockCount = blockCount
        self.bytes = bytes
    }

    public func has(_ index: Int) -> Bool {
        guard index >= 0, index < blockCount else { return false }
        let byteIdx = index / 8
        let mask: UInt8 = 1 << (7 - (index % 8))
        return (bytes[bytes.startIndex + byteIdx] & mask) != 0
    }

    public mutating func set(_ index: Int) throws {
        guard index >= 0, index < blockCount else {
            throw BitfieldError.indexOutOfRange
        }
        let byteIdx = index / 8
        let mask: UInt8 = 1 << (7 - (index % 8))
        bytes[bytes.startIndex + byteIdx] |= mask
    }

    public var completedCount: Int {
        var total = 0
        for byte in bytes {
            total += byte.nonzeroBitCount
        }
        return total
    }

    public var isComplete: Bool {
        completedCount == blockCount
    }

    public func missingIndices() -> [Int] {
        var result: [Int] = []
        result.reserveCapacity(max(0, blockCount - completedCount))
        for i in 0..<blockCount where !has(i) {
            result.append(i)
        }
        return result
    }
}
