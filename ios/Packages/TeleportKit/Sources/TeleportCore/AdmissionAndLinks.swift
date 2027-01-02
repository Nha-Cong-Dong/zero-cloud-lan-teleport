import Foundation

/// Luật phân giải xung đột kết nối điều khiển (§6.1):
/// Khi hai thiết bị đồng thời mở kết nối điều khiển tới nhau, thiết bị có `device_id` nhỏ hơn
/// giữ kết nối đi ra (outbound); thiết bị lớn hơn giữ kết nối đi vào (inbound).
public enum LinkConflictResolver {
    public static func preferOutbound(localDeviceId: String, peerDeviceId: String) -> Bool {
        localDeviceId < peerDeviceId
    }
}

/// Kiểm soát nhận kết nối mới theo giới hạn đồng thời mỗi IP và tổng toàn cục (sans-IO).
public struct AdmissionGate: Sendable {
    public let maxInFlightPerIP: Int
    public let maxInFlightTotal: Int
    public let maxAnonymousPerIP: Int
    public let maxAnonymousTotal: Int

    private var inFlightByIP: [String: Int] = [:]
    private var inFlightTotal: Int = 0
    private var anonymousByIP: [String: Int] = [:]
    private var anonymousTotal: Int = 0

    public init(
        maxInFlightPerIP: Int = 4,
        maxInFlightTotal: Int = 64,
        maxAnonymousPerIP: Int = 1,
        maxAnonymousTotal: Int = 8
    ) {
        self.maxInFlightPerIP = maxInFlightPerIP
        self.maxInFlightTotal = maxInFlightTotal
        self.maxAnonymousPerIP = maxAnonymousPerIP
        self.maxAnonymousTotal = maxAnonymousTotal
    }

    public mutating func tryAcquireInFlight(ip: String) -> Bool {
        let currentIP = inFlightByIP[ip, default: 0]
        guard currentIP < maxInFlightPerIP, inFlightTotal < maxInFlightTotal else {
            return false
        }
        inFlightByIP[ip] = currentIP + 1
        inFlightTotal += 1
        return true
    }

    public mutating func releaseInFlight(ip: String) {
        guard let count = inFlightByIP[ip], count > 0 else { return }
        if count == 1 {
            inFlightByIP.removeValue(forKey: ip)
        } else {
            inFlightByIP[ip] = count - 1
        }
        inFlightTotal = max(0, inFlightTotal - 1)
    }

    public mutating func tryAcquireAnonymous(ip: String) -> Bool {
        let currentIP = anonymousByIP[ip, default: 0]
        guard currentIP < maxAnonymousPerIP, anonymousTotal < maxAnonymousTotal else {
            return false
        }
        anonymousByIP[ip] = currentIP + 1
        anonymousTotal += 1
        return true
    }

    public mutating func releaseAnonymous(ip: String) {
        guard let count = anonymousByIP[ip], count > 0 else { return }
        if count == 1 {
            anonymousByIP.removeValue(forKey: ip)
        } else {
            anonymousByIP[ip] = count - 1
        }
        anonymousTotal = max(0, anonymousTotal - 1)
    }
}

/// Cấu hình Keepalive trên kết nối điều khiển (protocol = 1, mục 2.3).
public enum KeepalivePolicy {
    public static let handshakeTimeoutSeconds: TimeInterval = 10
    public static let pingIntervalSeconds: TimeInterval = 10
    public static let pongTimeoutSeconds: TimeInterval = 20
    public static let controlDeadTimeoutSeconds: TimeInterval = 30
    public static let dataIdleTimeoutSeconds: TimeInterval = 30
    public static let pairingConfirmTimeoutSeconds: TimeInterval = 60
}

/// Trạng thái nối lại lưu trong tệp `.part.state` cho từng file đang nhận dở.
public struct ResumeStateRecord: Codable, Equatable, Sendable {
    public let transferId: String
    public let fileIndex: Int
    public let relPath: String
    public let fileSize: Int64
    public let bitfieldB64: String
    public let blockHashesHex: [String]

    public init(
        transferId: String,
        fileIndex: Int,
        relPath: String,
        fileSize: Int64,
        bitfieldB64: String,
        blockHashesHex: [String]
    ) {
        self.transferId = transferId
        self.fileIndex = fileIndex
        self.relPath = relPath
        self.fileSize = fileSize
        self.bitfieldB64 = bitfieldB64
        self.blockHashesHex = blockHashesHex
    }
}
