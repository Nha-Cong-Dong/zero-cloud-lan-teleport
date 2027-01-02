import Foundation

public struct DiscoveredServiceRecord: Equatable, Sendable {
    public let deviceId: String
    public let name: String
    public let os: String
    public let protocolVersion: Int
    public let port: UInt16
    public let addresses: [String]

    public init(
        deviceId: String,
        name: String,
        os: String,
        protocolVersion: Int,
        port: UInt16,
        addresses: [String]
    ) {
        self.deviceId = deviceId
        self.name = name
        self.os = os
        self.protocolVersion = protocolVersion
        self.port = port
        self.addresses = addresses
    }
}

/// Bản ghi mDNS TXT (`_teleport._tcp.`) và bộ lọc địa chỉ IPv4 LAN.
public enum DiscoveryCore {
    public static let serviceType = "_teleport._tcp"
    public static let protocolVersion = 1
    public static let maxAddresses = 16
    public static let txtNameMaxBytes = 200

    public static func buildTxt(
        deviceId: String,
        name: String,
        os: String,
        stealth: Bool
    ) -> [String: String] {
        let publishedName: String
        if stealth {
            publishedName = "Teleport-\(deviceId.prefix(6))"
        } else {
            publishedName = truncateUTF8(name, maxBytes: txtNameMaxBytes)
        }
        return [
            "id": deviceId,
            "name": publishedName,
            "os": os,
            "proto": "\(protocolVersion)",
        ]
    }

    /// Phân tích bản ghi dịch vụ mDNS nhận được; trả về `nil` nếu bản ghi giả mạo hoặc hỏng.
    public static func parseService(
        serviceName: String,
        port: Int,
        addresses: [String],
        txt: [String: String?],
        lanOnly: Bool = true
    ) -> DiscoveredServiceRecord? {
        guard port > 0, port <= 65535 else { return nil }
        guard let idVal = txt["id"] ?? nil,
              let nameVal = txt["name"] ?? nil,
              let osVal = txt["os"] ?? nil,
              let protoVal = txt["proto"] ?? nil else {
            return nil
        }
        guard TeleportCrypto.isLowercaseHex(idVal, exactLength: 32) else { return nil }
        guard !nameVal.isEmpty, nameVal.utf8.count <= txtNameMaxBytes else { return nil }
        guard !osVal.isEmpty, osVal.utf8.count <= 32 else { return nil }
        guard !protoVal.isEmpty,
              protoVal.utf8.allSatisfy({ $0 >= 48 && $0 <= 57 }),
              !(protoVal.count > 1 && protoVal.hasPrefix("0")),
              let protoInt = Int(protoVal),
              protoInt >= 1 else {
            return nil
        }

        // Instance name của mDNS phải khớp chính xác `device_id`.
        let instancePrefix = serviceName.split(separator: ".", maxSplits: 1).first.map(String.init) ?? ""
        guard instancePrefix == idVal else { return nil }

        let filtered = filterAddresses(addresses, lanOnly: lanOnly)
        guard !filtered.isEmpty else { return nil }

        return DiscoveredServiceRecord(
            deviceId: idVal,
            name: nameVal,
            os: osVal,
            protocolVersion: protoInt,
            port: UInt16(port),
            addresses: filtered
        )
    }

    public static func filterAddresses(_ addresses: [String], lanOnly: Bool = true) -> [String] {
        var unique = Set<String>()
        for raw in addresses {
            guard let octets = parseIPv4(raw) else { continue }
            if !isUsableIPv4(octets, lanOnly: lanOnly) { continue }
            unique.insert("\(octets.0).\(octets.1).\(octets.2).\(octets.3)")
        }
        let sorted = unique.sorted { lhs, rhs in
            guard let a = parseIPv4(lhs), let b = parseIPv4(rhs) else { return lhs < rhs }
            return ipv4ToUInt32(a) < ipv4ToUInt32(b)
        }
        if sorted.count > maxAddresses {
            return Array(sorted.prefix(maxAddresses))
        }
        return sorted
    }

    public static func isVirtualInterfaceName(_ name: String) -> Bool {
        let lower = name.lowercased()
        let prefixes = ["lo", "utun", "tun", "tap", "wg", "docker", "veth", "br-", "virbr", "pdp_ip", "ipsec", "llw", "awdl"]
        if prefixes.contains(where: { lower.hasPrefix($0) }) { return true }
        let substrings = ["virtual", "hyper-v", "wsl", "vpn", "vmware", "vbox"]
        return substrings.contains(where: { lower.contains($0) })
    }

    public static func truncateUTF8(_ input: String, maxBytes: Int) -> String {
        if input.utf8.count <= maxBytes { return input }
        var result = ""
        var count = 0
        for scalar in input.unicodeScalars {
            let len = scalar.utf8.count
            if count + len > maxBytes { break }
            result.unicodeScalars.append(scalar)
            count += len
        }
        return result
    }

    private static func parseIPv4(_ s: String) -> (UInt8, UInt8, UInt8, UInt8)? {
        let parts = s.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return nil }
        var vals: [UInt8] = []
        vals.reserveCapacity(4)
        for p in parts {
            guard !p.isEmpty, p.allSatisfy({ $0.isASCII && $0.isNumber }) else { return nil }
            if p.count > 1 && p.first == "0" { return nil }
            guard let n = UInt8(p) else { return nil }
            vals.append(n)
        }
        return (vals[0], vals[1], vals[2], vals[3])
    }

    private static func ipv4ToUInt32(_ o: (UInt8, UInt8, UInt8, UInt8)) -> UInt32 {
        (UInt32(o.0) << 24) | (UInt32(o.1) << 16) | (UInt32(o.2) << 8) | UInt32(o.3)
    }

    private static func isUsableIPv4(_ o: (UInt8, UInt8, UInt8, UInt8), lanOnly: Bool) -> Bool {
        // Bỏ 0.0.0.0/8, loopback 127.0.0.0/8, link-local 169.254.0.0/16, multicast/reserved >= 224.0.0.0
        if o.0 == 0 || o.0 == 127 || o.0 >= 224 { return false }
        if o.0 == 169 && o.1 == 254 { return false }
        if !lanOnly { return true }
        // RFC 1918 + CGNAT 100.64.0.0/10
        if o.0 == 10 { return true }
        if o.0 == 172 && (16...31).contains(o.1) { return true }
        if o.0 == 192 && o.1 == 168 { return true }
        if o.0 == 100 && (64...127).contains(o.1) { return true }
        return false
    }
}
