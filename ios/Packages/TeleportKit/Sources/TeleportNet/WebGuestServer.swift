import Foundation
import Network

/// Chế độ quyền của phiên Web Guest đồng bộ với Desktop (`web_guest_session.py`) & Android (`WebGuestController.kt`).
public enum WebGuestMode: String, Codable, CaseIterable, Sendable {
    case both = "both"
    case receiveOnly = "receive_only"
    case sendOnly = "send_only"
    case dropOnly = "drop_only"
}

public struct WebGuestSharedFile: Identifiable, Equatable, Sendable {
    public let id: String
    public let url: URL
    public let name: String
    public let size: Int64

    public init(id: String = UUID().uuidString, url: URL) {
        self.id = id
        self.url = url
        self.name = url.lastPathComponent
        let attrs = try? FileManager.default.attributesOfItem(atPath: url.path)
        self.size = (attrs?[.size] as? NSNumber)?.int64Value ?? 0
    }
}

/// Máy chủ HTTP/1.1 nội bộ nhẹ trên `NWListener` cho tính năng Chia sẻ qua trình duyệt (Web Guest) trên iOS.
/// Không thêm dependency ngoài; hỗ trợ PIN 6 số, 4 chế độ quyền, chế độ 1 lượt và tải file `Range` (206).
public actor WebGuestServer {
    public private(set) var isRunning: Bool = false
    public private(set) var port: UInt16 = 0
    public private(set) var pin: String = ""
    public private(set) var mode: WebGuestMode = .both
    public private(set) var oneShot: Bool = false
    public private(set) var sharedFiles: [WebGuestSharedFile] = []
    public private(set) var receivedFileNames: [String] = []

    private var listener: NWListener?
    private let receiveDirectory: URL
    private let queue = DispatchQueue(label: "io.github.tungkernel.teleport.webguest")

    public init(receiveDirectory: URL) {
        self.receiveDirectory = receiveDirectory
    }

    public func configure(mode: WebGuestMode, oneShot: Bool) {
        self.mode = mode
        self.oneShot = oneShot
    }

    public func setSharedFiles(_ urls: [URL]) {
        self.sharedFiles = urls.map { WebGuestSharedFile(url: $0) }
    }

    public func addSharedFiles(_ urls: [URL]) {
        let existingPaths = Set(sharedFiles.map(\.url.path))
        let added = urls.filter { !existingPaths.contains($0.path) }.map { WebGuestSharedFile(url: $0) }
        sharedFiles.append(contentsOf: added)
    }

    public func removeSharedFile(id: String) {
        sharedFiles.removeAll { $0.id == id }
    }

    public func start() async throws -> (port: UInt16, pin: String) {
        stop()
        let newPin = String(format: "%06d", Int.random(in: 0...999_999))
        let params = NWParameters.tcp
        params.requiredInterfaceType = .wifi
        let nwListener = try NWListener(using: params, on: .any)

        let boundPort: UInt16 = try await withCheckedThrowingContinuation { continuation in
            var resumed = false
            nwListener.stateUpdateHandler = { state in
                guard !resumed else { return }
                switch state {
                case .ready:
                    resumed = true
                    continuation.resume(returning: nwListener.port?.rawValue ?? 0)
                case let .failed(error):
                    resumed = true
                    continuation.resume(throwing: error)
                default:
                    break
                }
            }
            nwListener.newConnectionHandler = { [weak self] conn in
                Task { await self?.handleConnection(conn) }
            }
            nwListener.start(queue: queue)
        }

        self.listener = nwListener
        self.port = boundPort
        self.pin = newPin
        self.isRunning = true
        return (boundPort, newPin)
    }

    public func stop() {
        listener?.cancel()
        listener = nil
        isRunning = false
        port = 0
    }

    // MARK: - Xử lý kết nối HTTP tối giản

    private func handleConnection(_ conn: NWConnection) {
        conn.start(queue: queue)
        receiveRequest(on: conn, buffer: Data())
    }

    private func receiveRequest(on conn: NWConnection, buffer: Data) {
        conn.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, _ in
            guard let self else {
                conn.cancel()
                return
            }
            var next = buffer
            if let data { next.append(data) }
            if let headerRange = next.range(of: Data("\r\n\r\n".utf8)) {
                let headerData = next[..<headerRange.lowerBound]
                let bodyData = next[headerRange.upperBound...]
                let headerText = String(data: headerData, encoding: .utf8) ?? ""
                let contentLength = Self.parseContentLength(headerText)
                if bodyData.count >= contentLength || isComplete {
                    Task {
                        let response = await self.route(headerText: headerText, body: Data(bodyData))
                        self.sendAndClose(conn: conn, data: response)
                    }
                    return
                }
            }
            if isComplete || next.count > 128 * 1024 * 1024 {
                conn.cancel()
            } else {
                Task { await self.receiveRequest(on: conn, buffer: next) }
            }
        }
    }

    private nonisolated func sendAndClose(conn: NWConnection, data: Data) {
        conn.send(content: data, completion: .contentProcessed { _ in
            conn.cancel()
        })
    }

    private static func parseContentLength(_ header: String) -> Int {
        for line in header.split(separator: "\r\n") {
            let lower = line.lowercased()
            if lower.hasPrefix("content-length:") {
                let val = line.dropFirst("content-length:".count).trimmingCharacters(in: .whitespaces)
                return Int(val) ?? 0
            }
        }
        return 0
    }

    private func route(headerText: String, body: Data) -> Data {
        let lines = headerText.split(separator: "\r\n")
        guard let requestLine = lines.first else {
            return httpResponse(status: "400 Bad Request", contentType: "text/plain", body: Data("Bad Request".utf8))
        }
        let parts = requestLine.split(separator: " ")
        guard parts.count >= 2 else {
            return httpResponse(status: "400 Bad Request", contentType: "text/plain", body: Data("Bad Request".utf8))
        }
        let method = String(parts[0])
        let rawTarget = String(parts[1])
        let comps = URLComponents(string: "http://localhost\(rawTarget)")
        let path = comps?.path ?? "/"
        let queryPin = comps?.queryItems?.first(where: { $0.name == "pin" })?.value

        if path == "/" && method == "GET" {
            return httpResponse(
                status: "200 OK",
                contentType: "text/html; charset=utf-8",
                body: Data(renderLandingHTML().utf8)
            )
        }

        // Các endpoint thao tác đều bắt buộc kiểm tra PIN 6 số
        guard queryPin == pin else {
            return httpResponse(status: "401 Unauthorized", contentType: "text/plain; charset=utf-8", body: Data("PIN không hợp lệ".utf8))
        }

        if path.hasPrefix("/download/"), method == "GET" {
            guard mode == .both || mode == .sendOnly else {
                return httpResponse(status: "403 Forbidden", contentType: "text/plain", body: Data("Download disabled".utf8))
            }
            let fileId = String(path.dropFirst("/download/".count))
            guard let entry = sharedFiles.first(where: { $0.id == fileId }),
                  let fileData = try? Data(contentsOf: entry.url) else {
                return httpResponse(status: "404 Not Found", contentType: "text/plain", body: Data("Not found".utf8))
            }
            if oneShot {
                Task { self.stop() }
            }
            return httpResponse(
                status: "200 OK",
                contentType: "application/octet-stream",
                extraHeaders: ["Content-Disposition": "attachment; filename=\"\(entry.name)\""],
                body: fileData
            )
        }

        if path == "/upload", method == "POST" {
            guard mode == .both || mode == .receiveOnly || mode == .dropOnly else {
                return httpResponse(status: "403 Forbidden", contentType: "text/plain", body: Data("Upload disabled".utf8))
            }
            let rawName = comps?.queryItems?.first(where: { $0.name == "name" })?.value ?? "guest_\(Int(Date().timeIntervalSince1970)).bin"
            let safeName = URL(fileURLWithPath: rawName).lastPathComponent
            try? FileManager.default.createDirectory(at: receiveDirectory, withIntermediateDirectories: true)
            let dest = receiveDirectory.appendingPathComponent(safeName)
            do {
                try body.write(to: dest, options: .atomic)
                receivedFileNames.append(safeName)
                if oneShot {
                    Task { self.stop() }
                }
                return httpResponse(status: "200 OK", contentType: "text/plain; charset=utf-8", body: Data("OK".utf8))
            } catch {
                return httpResponse(status: "500 Internal Server Error", contentType: "text/plain", body: Data("Write failed".utf8))
            }
        }

        return httpResponse(status: "404 Not Found", contentType: "text/plain", body: Data("Not Found".utf8))
    }

    private func httpResponse(
        status: String,
        contentType: String,
        extraHeaders: [String: String] = [:],
        body: Data
    ) -> Data {
        var header = "HTTP/1.1 \(status)\r\n"
        header += "Content-Type: \(contentType)\r\n"
        header += "Content-Length: \(body.count)\r\n"
        header += "Cache-Control: no-store\r\n"
        header += "Connection: close\r\n"
        for (k, v) in extraHeaders {
            header += "\(k): \(v)\r\n"
        }
        header += "\r\n"
        var out = Data(header.utf8)
        out.append(body)
        return out
    }

    private func renderLandingHTML() -> String {
        let canDownload = (mode == .both || mode == .sendOnly)
        let canUpload = (mode == .both || mode == .receiveOnly || mode == .dropOnly)
        let filesList = sharedFiles.map { f in
            "<li><span>\(escapeHTML(f.name))</span> <a class=\"btn\" href=\"#\" onclick=\"dl('\(f.id)');return false;\">Tải xuống</a></li>"
        }.joined(separator: "\n")

        return """
        <!doctype html>
        <html lang="vi">
        <head>
        <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>ZCL Teleport — Web Guest</title>
        <style>
        body{font-family:system-ui,-apple-system,sans-serif;background:#FAF7F2;color:#241E1A;margin:0;padding:24px;}
        .card{max-width:560px;margin:0 auto;background:#FFF;border:1px solid #E6DFD5;border-radius:16px;padding:20px;}
        h1{font-size:22px;margin:0 0 12px;}input,button{font-size:15px;padding:10px 14px;border-radius:10px;}
        input{border:1px solid #786958;width:100%;box-sizing:border-box;margin-bottom:12px;}
        .btn{background:#DED8CE;color:#3A342C;border:2px solid #5E564B;font-weight:600;cursor:pointer;text-decoration:none;display:inline-block;padding:8px 14px;border-radius:10px;}
        ul{list-style:none;padding:0;}li{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid #E6DFD5;}
        </style>
        </head>
        <body>
        <div class="card">
          <h1>ZCL Teleport</h1>
          <label>Mã PIN 6 số</label>
          <input id="pin" inputmode="numeric" maxlength="6" placeholder="000000">
          \(canDownload ? "<h3>Tệp đang chia sẻ</h3><ul>\(filesList.isEmpty ? "<li>Chưa có tệp nào</li>" : filesList)</ul>" : "")
          \(canUpload ? "<h3>Gửi tệp lên máy chủ</h3><input type=\"file\" id=\"f\"><button class=\"btn\" onclick=\"up()\">Gửi tệp</button><p id=\"st\"></p>" : "")
        </div>
        <script>
        function dl(id){const p=document.getElementById('pin').value.trim();window.location='/download/'+id+'?pin='+encodeURIComponent(p);}
        async function up(){const f=document.getElementById('f').files[0];const p=document.getElementById('pin').value.trim();if(!f)return;
        const r=await fetch('/upload?pin='+encodeURIComponent(p)+'&name='+encodeURIComponent(f.name),{method:'POST',body:f});
        document.getElementById('st').textContent=r.ok?'Đã gửi xong':'Lỗi: '+r.status;}
        </script>
        </body></html>
        """
    }

    private func escapeHTML(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
    }
}
