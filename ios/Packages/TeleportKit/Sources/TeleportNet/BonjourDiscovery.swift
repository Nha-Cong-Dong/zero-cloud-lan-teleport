import Darwin
import Foundation
import Network
import TeleportCore

/// Khám phá thiết bị trong mạng nội bộ qua Bonjour (`_teleport._tcp.`) và liệt kê IPv4 LAN cục bộ.
public actor BonjourDiscovery {
    private var browser: NWBrowser?
    private let queue = DispatchQueue(label: "io.github.tungkernel.teleport.bonjour")
    private var discovered: [String: DiscoveredServiceRecord] = [:]

    public init() {}

    public func startBrowsing(
        localDeviceId: String,
        onUpdate: @escaping @Sendable ([DiscoveredServiceRecord]) -> Void
    ) {
        stopBrowsing()

        let descriptor = NWBrowser.Descriptor.bonjourWithTXTRecord(
            type: DiscoveryCore.serviceType,
            domain: "local."
        )
        let params = NWParameters()
        params.includePeerToPeer = false
        params.prohibitedInterfaceTypes = [.cellular]

        let nwBrowser = NWBrowser(for: descriptor, using: params)
        nwBrowser.browseResultsChangedHandler = { [weak self] results, _ in
            guard let self else { return }
            Task {
                await self.processResults(results, localDeviceId: localDeviceId, onUpdate: onUpdate)
            }
        }
        nwBrowser.start(queue: queue)
        self.browser = nwBrowser
    }

    public func stopBrowsing() {
        browser?.cancel()
        browser = nil
        discovered.removeAll()
    }

    private func processResults(
        _ results: Set<NWBrowser.Result>,
        localDeviceId: String,
        onUpdate: @escaping @Sendable ([DiscoveredServiceRecord]) -> Void
    ) async {
        var next: [String: DiscoveredServiceRecord] = [:]
        for result in results {
            guard case let .service(name, type, domain, _) = result.endpoint else { continue }
            guard name != localDeviceId else { continue }

            var txtMap: [String: String?] = [:]
            if case let .bonjour(record) = result.metadata {
                for key in ["id", "name", "os", "proto"] {
                    txtMap[key] = record[key]
                }
            }

            // Phân giải endpoint để lấy danh sách IPv4 và cổng thật.
            if let resolved = await resolveEndpoint(name: name, type: type, domain: domain) {
                let serviceName = "\(name).\(type).\(domain)"
                if let parsed = DiscoveryCore.parseService(
                    serviceName: serviceName,
                    port: Int(resolved.port),
                    addresses: resolved.addresses,
                    txt: txtMap
                ) {
                    next[parsed.deviceId] = parsed
                }
            }
        }
        discovered = next
        let list = Array(next.values).sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        onUpdate(list)
    }

    private func resolveEndpoint(name: String, type: String, domain: String) async -> (port: UInt16, addresses: [String])? {
        let endpoint = NWEndpoint.service(name: name, type: type, domain: domain, interface: nil)
        let params = NWParameters.tcp
        params.prohibitedInterfaceTypes = [.cellular]
        let conn = NWConnection(to: endpoint, using: params)
        let resolveQueue = DispatchQueue(label: "io.github.tungkernel.teleport.resolve.\(UUID().uuidString)")

        return await withTaskGroup(of: (UInt16, [String])?.self) { group in
            group.addTask {
                await withCheckedContinuation { cont in
                    var resumed = false
                    conn.stateUpdateHandler = { state in
                        guard !resumed else { return }
                        switch state {
                        case .ready:
                            resumed = true
                            conn.stateUpdateHandler = nil
                            var addrs: [String] = []
                            var port: UInt16 = TeleportListener.defaultPort
                            if let remote = conn.currentPath?.remoteEndpoint,
                               case let .hostPort(host, p) = remote {
                                port = p.rawValue
                                let hostStr = "\(host)".split(separator: "%").first.map(String.init) ?? "\(host)"
                                addrs.append(hostStr)
                            }
                            conn.cancel()
                            cont.resume(returning: addrs.isEmpty ? nil : (port, addrs))
                        case .failed, .cancelled:
                            resumed = true
                            conn.stateUpdateHandler = nil
                            cont.resume(returning: nil)
                        default:
                            break
                        }
                    }
                    conn.start(queue: resolveQueue)
                }
            }
            group.addTask {
                try? await Task.sleep(nanoseconds: 2_000_000_000)
                conn.cancel()
                return nil
            }
            let res = await group.next() ?? nil
            group.cancelAll()
            return res
        }
    }
}

/// Lấy danh sách địa chỉ IPv4 LAN cục bộ của máy iOS qua `getifaddrs()`.
public enum LANInterfaces {
    public static func localIPv4Addresses() -> [String] {
        var ifaddr: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&ifaddr) == 0, let first = ifaddr else {
            return []
        }
        defer { freeifaddrs(ifaddr) }

        var raw: [String] = []
        var ptr: UnsafeMutablePointer<ifaddrs>? = first
        while let current = ptr {
            let flags = Int32(current.pointee.ifa_flags)
            let isUp = (flags & IFF_UP) != 0
            let isRunning = (flags & IFF_RUNNING) != 0
            let isLoopback = (flags & IFF_LOOPBACK) != 0

            if isUp, isRunning, !isLoopback,
               let addr = current.pointee.ifa_addr,
               addr.pointee.sa_family == UInt8(AF_INET) {
                let ifName = String(cString: current.pointee.ifa_name)
                if !DiscoveryCore.isVirtualInterfaceName(ifName) {
                    var hostname = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                    let result = getnameinfo(
                        addr,
                        socklen_t(addr.pointee.sa_len),
                        &hostname,
                        socklen_t(hostname.count),
                        nil,
                        0,
                        NI_NUMERICHOST
                    )
                    if result == 0 {
                        raw.append(String(cString: hostname))
                    }
                }
            }
            ptr = current.pointee.ifa_next
        }
        return DiscoveryCore.filterAddresses(raw, lanOnly: true)
    }
}
