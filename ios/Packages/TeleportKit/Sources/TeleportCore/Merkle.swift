import Foundation

public enum MerkleError: Error, Equatable, Sendable {
    case invalidLeafSize
}

/// Bộ tính Merkle root SHA-256 dạng luồng với bộ nhớ O(log2 N).
/// Quy ước protocol = 1: tầng có số nút lẻ thì đẩy thẳng nút cuối lên tầng trên; 0 lá -> SHA-256("").
public struct MerkleStream: Sendable {
    public static let leafSize = 32
    public static let emptyRoot = TeleportCrypto.sha256(Data())
    public static let emptyRootHex = TeleportCrypto.hexEncode(emptyRoot)

    private var stack: [(level: Int, hash: Data)] = []
    public private(set) var count: Int = 0

    public init() {}

    public mutating func feed(_ leaf: Data) throws {
        guard leaf.count == Self.leafSize else {
            throw MerkleError.invalidLeafSize
        }
        var node = leaf
        var level = 0
        while let last = stack.last, last.level == level {
            stack.removeLast()
            var combined = Data(capacity: Self.leafSize * 2)
            combined.append(last.hash)
            combined.append(node)
            node = TeleportCrypto.sha256(combined)
            level += 1
        }
        stack.append((level, node))
        count += 1
    }

    public func root() -> Data {
        guard let last = stack.last else {
            return Self.emptyRoot
        }
        var acc = last.hash
        if stack.count >= 2 {
            for idx in stride(from: stack.count - 2, through: 0, by: -1) {
                var combined = Data(capacity: Self.leafSize * 2)
                combined.append(stack[idx].hash)
                combined.append(acc)
                acc = TeleportCrypto.sha256(combined)
            }
        }
        return acc
    }

    public func rootHex() -> String {
        TeleportCrypto.hexEncode(root())
    }

    public static func merkleRoot(leaves: [Data]) throws -> Data {
        var stream = MerkleStream()
        for leaf in leaves {
            try stream.feed(leaf)
        }
        return stream.root()
    }
}
