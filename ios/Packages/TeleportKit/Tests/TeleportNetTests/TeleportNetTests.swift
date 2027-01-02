import Foundation
import TeleportCore
import TeleportNet
import TeleportTrust
import XCTest

final class TeleportNetTests: XCTestCase {
    func testLocalInterfacesReturnsValidIPv4() {
        let addresses = LANInterfaces.localIPv4Addresses()
        // Mọi địa chỉ trả về đều phải là IPv4 LAN hợp lệ (không loopback, không link-local).
        for ip in addresses {
            XCTAssertFalse(ip.hasPrefix("127."))
            XCTAssertFalse(ip.hasPrefix("169.254."))
        }
    }

    func testAdmissionGateLimits() {
        var gate = AdmissionGate(maxInFlightPerIP: 2, maxInFlightTotal: 3)
        XCTAssertTrue(gate.tryAcquireInFlight(ip: "192.168.1.10"))
        XCTAssertTrue(gate.tryAcquireInFlight(ip: "192.168.1.10"))
        XCTAssertFalse(gate.tryAcquireInFlight(ip: "192.168.1.10"))
        XCTAssertTrue(gate.tryAcquireInFlight(ip: "192.168.1.11"))
        XCTAssertFalse(gate.tryAcquireInFlight(ip: "192.168.1.12"))
        gate.releaseInFlight(ip: "192.168.1.10")
        XCTAssertTrue(gate.tryAcquireInFlight(ip: "192.168.1.12"))
    }

    func testWebGuestSafeContentDispositionBlocksHeaderInjection() {
        let malicious = "report\"\r\nSet-Cookie: evil=1\r\n.pdf"
        let header = WebGuestServer.safeContentDisposition(for: malicious)
        XCTAssertFalse(header.contains("\r"))
        XCTAssertFalse(header.contains("\n"))
        XCTAssertTrue(header.hasPrefix("attachment; filename=\""))
        XCTAssertTrue(header.contains("filename*=UTF-8''"))
    }
}
