import Darwin
import Foundation
import Network
import TeleportCore

/// Phân giải dịch vụ mDNS thuần DNS-SD (`NetService`) để lấy cổng và danh sách IPv4
/// mà KHÔNG mở kết nối TCP thăm dò tới cổng Teleport (tránh bị Desktop hạ ưu tiên IP 24 giờ).
private final class BonjourServiceResolver: NSObject, NetServiceDelegate, @unchecked Sendable {
    private let name: String
    private let type: String
    private let domain: String
    private let once: OnceContinuation<(port: UInt16, addresses: [String])?>
    private let lock = NSLock()
    private var service: NetService?
    private var timeoutWork: DispatchWorkItem?
    private var finished: Bool = false

    init(
        name: String,
        type: String,
        domain: String,
        continuation: CheckedContinuation<(port: UInt16, addresses: [String])?, Never>
    ) {
        self.name = name
        self.type = type.hasSuffix(".") ? type : "\(type)."
        self.domain = domain.isEmpty ? "local." : domain
        self.once = OnceContinuation(continuation)
        super.init()
    }

    func start(timeout: TimeInterval) {
        let clampedTimeout = max(0.5, timeout)
        DispatchQueue.main.async {
            self.lock.lock()
            if self.finished {
                self.lock.unlock()
                return
            }
            let svc = NetService(domain: self.domain, type: self.type, name: self.name)
            svc.delegate = self
            svc.schedule(in: .main, forMode: .common)
            self.service = svc

            let timer = DispatchWorkItem { [weak self] in
                self?.finish(with: nil)
            }
            self.timeoutWork = timer
            self.lock.unlock()

            DispatchQueue.main.asyncAfter(deadline: .now() + clampedTimeout + 0.3, execute: timer)
            svc.resolve(withTimeout: clampedTimeout)
        }
    }

    func cancel() {
        finish(with: nil)
    }

    func netServiceDidResolveAddress(_ sender: NetService) {
        let port = sender.port
        guard port > 0, port <= 65535 else {
            finish(with: nil)
            return
        }
        let rawAddresses = Self.extractIPv4Addresses(from: sender.addresses ?? [])
        let filtered = DiscoveryCore.filterAddresses(rawAddresses, lanOnly: true)
        if filtered.isEmpty {
            finish(with: nil)
        } else {
            finish(with: (UInt16(port), filtered))
        }
    }

    func netService(_ sender: NetService, didNotResolve errorDict: [String: NSNumber]) {
        finish(with: nil)
    }

    private func finish(with result: (port: UInt16, addresses: [String])?) {
        lock.lock()
        if finished {
            lock.unlock()
            return
        }
        finished = true
        let timer = timeoutWork
        timeoutWork = nil
        let svc = service
        service = nil
        lock.unlock()

        timer?.cancel()
        if let svc {
            DispatchQueue.main.async {
                svc.delegate = nil
                svc.stop()
                svc.remove(from: .main, forMode: .common)
            }
        }
        _ = once.resume(returning: result)
    }

    private static func extractIPv4Addresses(from addressDataList: [Data]) -> [String] {
        var out: [String] = []
        for data in addressDataList {
            data.withUnsafeBytes { rawBuf in
                guard let baseAddr = rawBuf.baseAddress,
                      rawBuf.count >= MemoryLayout<sockaddr>.size else {
                    return
                }
                let sa = baseAddr.assumingMemoryBound(to: sockaddr.self)
                guard sa.pointee.sa_family == UInt8(AF_INET),
                      rawBuf.count >= MemoryLayout<sockaddr_in>.size else {
                    return
                }
                var hostname = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                let res = getnameinfo(
                    sa,
                    socklen_t(sa.pointee.sa_len),
                    &hostname,
                    socklen_t(hostname.count),
                    nil,
                    0,
                    NI_NUMERICHOST
                )
                if res == 0 {
                    out.append(String(cString: hostname))
                }
            }
        }
        return out
    }
}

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

            // Phân giải thuần DNS-SD (không mở TCP tới cổng Teleport).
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
        let resolverBox = LockedBox<BonjourServiceResolver?>(nil)
        return await withTaskCancellationHandler {
            await withCheckedContinuation { cont in
                let resolver = BonjourServiceResolver(
                    name: name,
                    type: type,
                    domain: domain,
                    continuation: cont
                )
                resolverBox.set(resolver)
                resolver.start(timeout: 2.0)
            }
        } onCancel: {
            resolverBox.get()?.cancel()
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
