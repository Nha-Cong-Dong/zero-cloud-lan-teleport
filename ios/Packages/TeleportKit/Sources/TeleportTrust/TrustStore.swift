import Foundation
import TeleportCore

public struct TrustedDevice: Codable, Equatable, Identifiable, Sendable {
    public var id: String { deviceId }
    public let deviceId: String
    public var name: String
    public let fingerprint: String
    public let certPem: String
    public var os: String
    public let pairedAt: TimeInterval
    public var autoAccept: Bool
    public var nickname: String?
    public var pinned: Bool
    public var clipboardSync: Bool
    public var lastAddress: String?

    public var displayName: String {
        if let nick = nickname?.trimmingCharacters(in: .whitespacesAndNewlines), !nick.isEmpty {
            return nick
        }
        return name
    }

    public init(
        deviceId: String,
        name: String,
        fingerprint: String,
        certPem: String,
        os: String = "unknown",
        pairedAt: TimeInterval = Date().timeIntervalSince1970,
        autoAccept: Bool = false,
        nickname: String? = nil,
        pinned: Bool = false,
        clipboardSync: Bool = false,
        lastAddress: String? = nil
    ) {
        self.deviceId = deviceId
        self.name = name
        self.fingerprint = fingerprint
        self.certPem = certPem
        self.os = os
        self.pairedAt = pairedAt
        self.autoAccept = autoAccept
        self.nickname = nickname
        self.pinned = pinned
        self.clipboardSync = clipboardSync
        self.lastAddress = lastAddress
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        deviceId = try c.decode(String.self, forKey: .deviceId)
        name = try c.decode(String.self, forKey: .name)
        fingerprint = try c.decode(String.self, forKey: .fingerprint)
        certPem = try c.decode(String.self, forKey: .certPem)
        os = try c.decodeIfPresent(String.self, forKey: .os) ?? "unknown"
        pairedAt = try c.decodeIfPresent(TimeInterval.self, forKey: .pairedAt) ?? Date().timeIntervalSince1970
        autoAccept = try c.decodeIfPresent(Bool.self, forKey: .autoAccept) ?? false
        nickname = try c.decodeIfPresent(String.self, forKey: .nickname)
        pinned = try c.decodeIfPresent(Bool.self, forKey: .pinned) ?? false
        clipboardSync = try c.decodeIfPresent(Bool.self, forKey: .clipboardSync) ?? false
        lastAddress = try c.decodeIfPresent(String.self, forKey: .lastAddress)
    }
}

/// Quản lý danh sách thiết bị tin cậy (`trusted.json`) với ghi nguyên tử và khóa đồng bộ.
/// Cho phép `sec_protocol_options_set_verify_block` kiểm tra `isTrusted(fingerprint:)` đồng bộ.
public final class TrustStore: @unchecked Sendable {
    private let fileURL: URL
    private let lock = NSLock()
    private var devicesById: [String: TrustedDevice] = [:]
    private var devicesByFingerprint: [String: TrustedDevice] = [:]

    public init(fileURL: URL) {
        self.fileURL = fileURL
        _ = try? reload()
    }

    /// Khởi tạo nghiêm ngặt: ném lỗi rõ ràng nếu `trusted.json` tồn tại nhưng bị hỏng hoặc chứng chỉ không hợp lệ.
    public init(strictFileURL: URL) throws {
        self.fileURL = strictFileURL
        _ = try reload()
    }

    public func reload() throws -> [TrustedDevice] {
        lock.lock()
        defer { lock.unlock() }
        guard FileManager.default.fileExists(atPath: fileURL.path) else {
            devicesById = [:]
            devicesByFingerprint = [:]
            return []
        }
        let data = try Data(contentsOf: fileURL)
        let decoded = try JSONDecoder().decode([TrustedDevice].self, from: data)
        var byId: [String: TrustedDevice] = [:]
        var byFp: [String: TrustedDevice] = [:]
        for dev in decoded {
            let verified = try PeerCertificateVerifier.verify(pem: dev.certPem)
            guard verified.deviceId == dev.deviceId,
                  verified.fingerprint == dev.fingerprint else {
                throw IdentityError.invalidCertificate("trusted.json chứa chứng chỉ không khớp fingerprint/device_id")
            }
            byId[dev.deviceId] = dev
            byFp[dev.fingerprint] = dev
        }
        devicesById = byId
        devicesByFingerprint = byFp
        return decoded
    }

    public func allDevices() throws -> [TrustedDevice] {
        lock.lock()
        defer { lock.unlock() }
        return Array(devicesById.values).sorted { lhs, rhs in
            if lhs.pinned != rhs.pinned { return lhs.pinned }
            return lhs.name.localizedCaseInsensitiveCompare(rhs.name) == .orderedAscending
        }
    }

    public func isTrusted(fingerprint: String) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return devicesByFingerprint[fingerprint] != nil
    }

    public func device(forFingerprint fingerprint: String) -> TrustedDevice? {
        lock.lock()
        defer { lock.unlock() }
        return devicesByFingerprint[fingerprint]
    }

    public func device(forId deviceId: String) -> TrustedDevice? {
        lock.lock()
        defer { lock.unlock() }
        return devicesById[deviceId]
    }

    public func add(_ device: TrustedDevice) throws {
        let verified = try PeerCertificateVerifier.verify(pem: device.certPem)
        guard verified.deviceId == device.deviceId, verified.fingerprint == device.fingerprint else {
            throw IdentityError.invalidCertificate("Chứng chỉ không khớp thông tin thiết bị")
        }
        lock.lock()
        defer { lock.unlock() }
        if let old = devicesById[device.deviceId] {
            devicesByFingerprint.removeValue(forKey: old.fingerprint)
        }
        devicesById[device.deviceId] = device
        devicesByFingerprint[device.fingerprint] = device
        try persistLocked()
    }

    @discardableResult
    public func remove(deviceId: String) throws -> TrustedDevice? {
        lock.lock()
        defer { lock.unlock() }
        guard let removed = devicesById.removeValue(forKey: deviceId) else {
            return nil
        }
        devicesByFingerprint.removeValue(forKey: removed.fingerprint)
        try persistLocked()
        return removed
    }

    public func updateDevice(_ deviceId: String, mutate: (inout TrustedDevice) -> Void) throws {
        lock.lock()
        defer { lock.unlock() }
        guard var dev = devicesById[deviceId] else { return }
        mutate(&dev)
        devicesById[deviceId] = dev
        devicesByFingerprint[dev.fingerprint] = dev
        try persistLocked()
    }

    private func persistLocked() throws {
        try FileManager.default.createDirectory(
            at: fileURL.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        let list = Array(devicesById.values).sorted { $0.deviceId < $1.deviceId }
        let data = try encoder.encode(list)
        try data.write(to: fileURL, options: .atomic)
    }
}
