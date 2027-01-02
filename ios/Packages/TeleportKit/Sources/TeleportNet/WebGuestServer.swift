import Foundation
import Network
import TeleportCore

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
/// Hỗ trợ xác thực cookie `HttpOnly; SameSite=Strict` qua `POST /api/auth`, so sánh PIN hằng thời gian,
/// khóa IP `429` sau 5 lần sai, luồng truyền đĩa 64 KiB cho upload/download, `Range` (206) và chống tiêm header.
public actor WebGuestServer {
    public static let maxHeaderBytes = 32 * 1024
    public static let maxAuthBodyBytes = 4 * 1024
    public static let streamChunkSize = 64 * 1024
    public static let maxUploadBytes: Int64 = 16 * 1024 * 1024 * 1024 // 16 GiB
    public static let maxFailedAuthAttempts = 5
    public static let authLockoutSeconds: TimeInterval = 60
    private static let maxTrackedAuthIPs = 1024
    private static let sessionCookieName = "zcl_guest_session"

    private enum AuthOutcome: Sendable {
        case authorized
        case unauthorized
        case rateLimited(retryAfter: Int)
    }

    private struct AuthFailureRecord: Sendable {
        var count: Int
        var lockedUntil: Date
    }

    public private(set) var isRunning: Bool = false
    public private(set) var port: UInt16 = 0
    public private(set) var pin: String = ""
    public private(set) var mode: WebGuestMode = .both
    public private(set) var oneShot: Bool = false
    public private(set) var sharedFiles: [WebGuestSharedFile] = []
    public private(set) var receivedFileNames: [String] = []

    private var listener: NWListener?
    private var sessionToken: String = ""
    private var failedAuthByIP: [String: AuthFailureRecord] = [:]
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
        let newSessionToken = Self.generateSessionToken()

        // Không ép `.wifi` để chạy được cả trên Điểm truy cập cá nhân (Hotspot), Ethernet/USB và Wi-Fi.
        let params = NWParameters.tcp
        params.allowLocalEndpointReuse = true
        params.prohibitedInterfaceTypes = [.cellular]
        let nwListener = try NWListener(using: params, on: .any)

        let listenerQueue = self.queue
        let boundPort: UInt16 = try await withCheckedThrowingContinuation { continuation in
            let once = OnceThrowingContinuation<UInt16>(continuation)
            nwListener.stateUpdateHandler = { state in
                switch state {
                case .ready:
                    let actualPort = nwListener.port?.rawValue ?? 0
                    if once.resume(returning: actualPort) {
                        nwListener.stateUpdateHandler = { postState in
                            if case .failed = postState {
                                nwListener.cancel()
                            }
                        }
                    }
                case let .failed(error):
                    nwListener.stateUpdateHandler = nil
                    nwListener.cancel()
                    _ = once.resume(throwing: error)
                case .cancelled:
                    nwListener.stateUpdateHandler = nil
                    _ = once.resume(throwing: TeleportNetError.eof)
                default:
                    break
                }
            }
            nwListener.newConnectionHandler = { [weak self] conn in
                guard let self else {
                    conn.cancel()
                    return
                }
                Task { await self.handleConnection(conn) }
            }
            nwListener.start(queue: listenerQueue)
        }

        self.listener = nwListener
        self.port = boundPort
        self.pin = newPin
        self.sessionToken = newSessionToken
        self.failedAuthByIP.removeAll()
        self.isRunning = true
        return (boundPort, newPin)
    }

    public func stop() {
        listener?.cancel()
        listener = nil
        isRunning = false
        port = 0
        sessionToken = ""
        failedAuthByIP.removeAll()
    }

    // MARK: - Xử lý kết nối HTTP dạng luồng (streaming)

    private func handleConnection(_ conn: NWConnection) async {
        let connQueue = DispatchQueue(label: "io.github.tungkernel.teleport.webguest.conn.\(UUID().uuidString)")
        conn.start(queue: connQueue)
        defer { conn.cancel() }

        let clientIP = Self.extractIP(from: conn.endpoint)

        // 1. Đọc đúng phần tiêu đề HTTP cho tới `\r\n\r\n` (giới hạn 32 KiB).
        guard let (headerText, initialBody) = await readHeaders(on: conn, queue: connQueue) else {
            return
        }

        let lines = headerText.components(separatedBy: "\r\n")
        guard let requestLine = lines.first else {
            await sendSimpleResponse(
                conn: conn,
                queue: connQueue,
                status: "400 Bad Request",
                contentType: "text/plain; charset=utf-8",
                body: Data("Yêu cầu không hợp lệ".utf8)
            )
            return
        }
        let parts = requestLine.split(separator: " ")
        guard parts.count >= 2 else {
            await sendSimpleResponse(
                conn: conn,
                queue: connQueue,
                status: "400 Bad Request",
                contentType: "text/plain; charset=utf-8",
                body: Data("Yêu cầu không hợp lệ".utf8)
            )
            return
        }

        let method = String(parts[0]).uppercased()
        let rawTarget = String(parts[1])
        let headers = Self.parseHeaders(lines.dropFirst())
        let comps = URLComponents(string: "http://localhost\(rawTarget)")
        let path = comps?.path ?? "/"
        let queryPin = comps?.queryItems?.first(where: { $0.name == "pin" })?.value
        let cookieToken = Self.extractCookie(named: Self.sessionCookieName, from: headers["cookie"])

        // 2. Trang chủ HTML (không cần PIN trước, xác thực bằng POST /api/auth).
        if path == "/" && method == "GET" {
            let html = renderLandingHTML()
            await sendSimpleResponse(
                conn: conn,
                queue: connQueue,
                status: "200 OK",
                contentType: "text/html; charset=utf-8",
                body: Data(html.utf8)
            )
            return
        }

        // 3. Xác thực PIN qua POST /api/auth -> cấp cookie HttpOnly; SameSite=Strict.
        if path == "/api/auth" && method == "POST" {
            await handleAuthRequest(
                conn: conn,
                queue: connQueue,
                clientIP: clientIP,
                headers: headers,
                initialBody: initialBody
            )
            return
        }

        // 4. Các endpoint thao tác đều kiểm tra cookie phiên (ưu tiên) hoặc fallback `?pin=` hằng thời gian + khóa IP 429.
        switch checkRequestAuth(clientIP: clientIP, cookieToken: cookieToken, queryPin: queryPin) {
        case .authorized:
            break
        case let .rateLimited(retryAfter):
            await sendSimpleResponse(
                conn: conn,
                queue: connQueue,
                status: "429 Too Many Requests",
                contentType: "text/plain; charset=utf-8",
                extraHeaders: ["Retry-After": "\(retryAfter)"],
                body: Data("Nhập sai mã PIN quá nhiều lần. Vui lòng thử lại sau \(retryAfter) giây.".utf8)
            )
            return
        case .unauthorized:
            await sendSimpleResponse(
                conn: conn,
                queue: connQueue,
                status: "401 Unauthorized",
                contentType: "text/plain; charset=utf-8",
                body: Data("Mã PIN không hợp lệ hoặc phiên đã hết hạn.".utf8)
            )
            return
        }

        // 5. Tải xuống luồng từ đĩa (`GET /download/<id>`, hỗ trợ `Range` 206).
        if path.hasPrefix("/download/") && method == "GET" {
            let fileId = String(path.dropFirst("/download/".count))
            await handleDownload(
                conn: conn,
                queue: connQueue,
                fileId: fileId,
                rangeHeader: headers["range"]
            )
            return
        }

        // 6. Tải lên luồng thẳng ra đĩa (`POST /upload`, làm sạch & khử trùng tên).
        if path == "/upload" && method == "POST" {
            let rawName = comps?.queryItems?.first(where: { $0.name == "name" })?.value
                ?? headers["x-filename"]
                ?? "guest_\(Int(Date().timeIntervalSince1970)).bin"
            await handleUpload(
                conn: conn,
                queue: connQueue,
                rawName: rawName,
                headers: headers,
                initialBody: initialBody
            )
            return
        }

        await sendSimpleResponse(
            conn: conn,
            queue: connQueue,
            status: "404 Not Found",
            contentType: "text/plain; charset=utf-8",
            body: Data("Không tìm thấy đường dẫn yêu cầu.".utf8)
        )
    }

    private func handleAuthRequest(
        conn: NWConnection,
        queue: DispatchQueue,
        clientIP: String,
        headers: [String: String],
        initialBody: Data
    ) async {
        let contentLength = Int(headers["content-length"] ?? "0") ?? 0
        guard contentLength >= 0, contentLength <= Self.maxAuthBodyBytes else {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "413 Payload Too Large",
                contentType: "text/plain; charset=utf-8",
                body: Data("Nội dung xác thực quá lớn.".utf8)
            )
            return
        }
        var body = Data(initialBody.prefix(contentLength))
        while body.count < contentLength {
            guard let (chunk, isComplete) = try? await Self.receiveChunk(
                on: conn,
                queue: queue,
                maxLength: contentLength - body.count,
                timeout: 10
            ) else {
                return
            }
            if !chunk.isEmpty {
                body.append(chunk)
            }
            if isComplete { break }
        }

        let candidatePin = Self.extractPinFromAuthBody(body) ?? ""
        switch verifyPinWithRateLimit(clientIP: clientIP, candidatePin: candidatePin) {
        case .authorized:
            let cookie = "\(Self.sessionCookieName)=\(sessionToken); HttpOnly; SameSite=Strict; Path=/"
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "200 OK",
                contentType: "application/json; charset=utf-8",
                extraHeaders: ["Set-Cookie": cookie],
                body: Data("{\"ok\":true}".utf8)
            )
        case let .rateLimited(retryAfter):
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "429 Too Many Requests",
                contentType: "text/plain; charset=utf-8",
                extraHeaders: ["Retry-After": "\(retryAfter)"],
                body: Data("Nhập sai mã PIN quá nhiều lần. Vui lòng thử lại sau \(retryAfter) giây.".utf8)
            )
        case .unauthorized:
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "401 Unauthorized",
                contentType: "text/plain; charset=utf-8",
                body: Data("Mã PIN không đúng.".utf8)
            )
        }
    }

    private func handleDownload(
        conn: NWConnection,
        queue: DispatchQueue,
        fileId: String,
        rangeHeader: String?
    ) async {
        guard mode == .both || mode == .sendOnly else {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "403 Forbidden",
                contentType: "text/plain; charset=utf-8",
                body: Data("Chế độ hiện tại không cho phép tải xuống.".utf8)
            )
            return
        }
        guard let entry = sharedFiles.first(where: { $0.id == fileId }),
              FileManager.default.fileExists(atPath: entry.url.path),
              let attrs = try? FileManager.default.attributesOfItem(atPath: entry.url.path),
              let fileSize = (attrs[.size] as? NSNumber)?.int64Value,
              let handle = try? FileHandle(forReadingFrom: entry.url) else {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "404 Not Found",
                contentType: "text/plain; charset=utf-8",
                body: Data("Không tìm thấy tệp.".utf8)
            )
            return
        }
        defer { try? handle.close() }

        var startOffset: Int64 = 0
        var endOffset: Int64 = max(0, fileSize - 1)
        var isPartial = false

        if let rangeHeader, fileSize > 0 {
            guard let parsed = Self.parseByteRange(rangeHeader, fileSize: fileSize) else {
                await sendSimpleResponse(
                    conn: conn,
                    queue: queue,
                    status: "416 Range Not Satisfiable",
                    contentType: "text/plain; charset=utf-8",
                    extraHeaders: ["Content-Range": "bytes */\(fileSize)"],
                    body: Data()
                )
                return
            }
            startOffset = parsed.start
            endOffset = parsed.end
            isPartial = true
        }

        let totalToSend: Int64 = fileSize == 0 ? 0 : (endOffset - startOffset + 1)
        let disposition = Self.safeContentDisposition(for: entry.name)
        var extraHeaders: [String: String] = [
            "Content-Disposition": disposition,
            "Accept-Ranges": "bytes",
        ]
        let status: String
        if isPartial {
            status = "206 Partial Content"
            extraHeaders["Content-Range"] = "bytes \(startOffset)-\(endOffset)/\(fileSize)"
        } else {
            status = "200 OK"
        }

        let headerData = buildResponseHeader(
            status: status,
            contentType: "application/octet-stream",
            contentLength: totalToSend,
            extraHeaders: extraHeaders
        )
        guard (try? await Self.sendData(on: conn, queue: queue, data: headerData, timeout: 30)) != nil else {
            return
        }

        if totalToSend > 0 {
            do {
                try handle.seek(toOffset: UInt64(startOffset))
                var remaining = totalToSend
                while remaining > 0 {
                    let step = Int(min(Int64(Self.streamChunkSize), remaining))
                    guard let chunk = try handle.read(upToCount: step), !chunk.isEmpty else {
                        break
                    }
                    try await Self.sendData(on: conn, queue: queue, data: chunk, timeout: 30)
                    remaining -= Int64(chunk.count)
                }
            } catch {
                return
            }
        }

        if oneShot {
            stop()
        }
    }

    private func handleUpload(
        conn: NWConnection,
        queue: DispatchQueue,
        rawName: String,
        headers: [String: String],
        initialBody: Data
    ) async {
        guard mode == .both || mode == .receiveOnly || mode == .dropOnly else {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "403 Forbidden",
                contentType: "text/plain; charset=utf-8",
                body: Data("Chế độ hiện tại không cho phép gửi tệp lên.".utf8)
            )
            return
        }

        guard let lengthStr = headers["content-length"],
              let contentLength = Int64(lengthStr),
              contentLength >= 0,
              contentLength <= Self.maxUploadBytes else {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "411 Length Required",
                contentType: "text/plain; charset=utf-8",
                body: Data("Thiếu hoặc sai Content-Length.".utf8)
            )
            return
        }

        // Trả 100 Continue nếu trình duyệt yêu cầu trước khi gửi thân tệp.
        if headers["expect"]?.lowercased() == "100-continue" {
            _ = try? await Self.sendData(on: conn, queue: queue, data: Data("HTTP/1.1 100 Continue\r\n\r\n".utf8), timeout: 10)
        }

        let cleanName = Filenames.sanitizeComponent(rawName)
        do {
            try FileManager.default.createDirectory(at: receiveDirectory, withIntermediateDirectories: true)
        } catch {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "500 Internal Server Error",
                contentType: "text/plain; charset=utf-8",
                body: Data("Không tạo được thư mục lưu tệp.".utf8)
            )
            return
        }

        let tempURL = receiveDirectory.appendingPathComponent(".webguest_\(UUID().uuidString).part")
        FileManager.default.createFile(atPath: tempURL.path, contents: nil)
        var committed = false
        defer {
            if !committed {
                try? FileManager.default.removeItem(at: tempURL)
            }
        }

        do {
            let handle = try FileHandle(forWritingTo: tempURL)
            defer { try? handle.close() }

            var written: Int64 = 0
            if !initialBody.isEmpty && contentLength > 0 {
                let take = Int(min(Int64(initialBody.count), contentLength))
                try handle.write(contentsOf: initialBody.prefix(take))
                written += Int64(take)
            }

            while written < contentLength {
                let needed = Int(min(Int64(Self.streamChunkSize), contentLength - written))
                let (chunk, isComplete) = try await Self.receiveChunk(
                    on: conn,
                    queue: queue,
                    maxLength: needed,
                    timeout: 30
                )
                if !chunk.isEmpty {
                    try handle.write(contentsOf: chunk)
                    written += Int64(chunk.count)
                }
                if isComplete && written < contentLength {
                    throw TeleportNetError.eof
                }
            }
            try handle.synchronize()
        } catch {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "400 Bad Request",
                contentType: "text/plain; charset=utf-8",
                body: Data("Tải lên bị gián đoạn trước khi đủ dữ liệu.".utf8)
            )
            return
        }

        // Khử trùng tên tệp an toàn — không bao giờ ghi đè tệp đã tồn tại.
        let existing = Set((try? FileManager.default.contentsOfDirectory(atPath: receiveDirectory.path)) ?? [])
        let uniqueName = Filenames.deduplicateName(cleanName, existing: existing)
        let destURL = receiveDirectory.appendingPathComponent(uniqueName)
        do {
            try FileManager.default.moveItem(at: tempURL, to: destURL)
            committed = true
            receivedFileNames.append(uniqueName)
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "200 OK",
                contentType: "text/plain; charset=utf-8",
                body: Data("OK".utf8)
            )
            if oneShot {
                stop()
            }
        } catch {
            await sendSimpleResponse(
                conn: conn,
                queue: queue,
                status: "500 Internal Server Error",
                contentType: "text/plain; charset=utf-8",
                body: Data("Không lưu được tệp đích.".utf8)
            )
        }
    }

    // MARK: - Xác thực hằng thời gian & giới hạn tốc độ theo IP

    private func checkRequestAuth(clientIP: String, cookieToken: String?, queryPin: String?) -> AuthOutcome {
        if let cookieToken,
           !sessionToken.isEmpty,
           TeleportCrypto.constantTimeEqual(cookieToken, sessionToken) {
            return .authorized
        }
        if let lockedSeconds = remainingLockoutSeconds(for: clientIP) {
            return .rateLimited(retryAfter: lockedSeconds)
        }
        guard let queryPin else {
            return .unauthorized
        }
        return verifyPinWithRateLimit(clientIP: clientIP, candidatePin: queryPin)
    }

    private func verifyPinWithRateLimit(clientIP: String, candidatePin: String) -> AuthOutcome {
        if let lockedSeconds = remainingLockoutSeconds(for: clientIP) {
            return .rateLimited(retryAfter: lockedSeconds)
        }
        let trimmed = candidatePin.trimmingCharacters(in: .whitespacesAndNewlines)
        if !pin.isEmpty && TeleportCrypto.constantTimeEqual(trimmed, pin) {
            failedAuthByIP.removeValue(forKey: clientIP)
            return .authorized
        }

        let now = Date()
        var record = failedAuthByIP[clientIP] ?? AuthFailureRecord(count: 0, lockedUntil: .distantPast)
        if record.lockedUntil <= now && record.count >= Self.maxFailedAuthAttempts {
            record.count = 0
        }
        record.count += 1
        if record.count >= Self.maxFailedAuthAttempts {
            record.lockedUntil = now.addingTimeInterval(Self.authLockoutSeconds)
            storeFailureRecord(record, for: clientIP)
            return .rateLimited(retryAfter: Int(Self.authLockoutSeconds))
        }
        storeFailureRecord(record, for: clientIP)
        return .unauthorized
    }

    private func remainingLockoutSeconds(for clientIP: String) -> Int? {
        guard let record = failedAuthByIP[clientIP] else { return nil }
        let rem = record.lockedUntil.timeIntervalSinceNow
        if rem > 0 {
            return max(1, Int(ceil(rem)))
        }
        return nil
    }

    private func storeFailureRecord(_ record: AuthFailureRecord, for clientIP: String) {
        if failedAuthByIP[clientIP] == nil && failedAuthByIP.count >= Self.maxTrackedAuthIPs {
            if let oldestKey = failedAuthByIP.min(by: { $0.value.lockedUntil < $1.value.lockedUntil })?.key {
                failedAuthByIP.removeValue(forKey: oldestKey)
            }
        }
        failedAuthByIP[clientIP] = record
    }

    // MARK: - Đọc/ghi HTTP cấp thấp trên NWConnection

    private func readHeaders(on conn: NWConnection, queue: DispatchQueue) async -> (String, Data)? {
        let delimiter = Data("\r\n\r\n".utf8)
        var buffer = Data()
        while true {
            guard let (chunk, isComplete) = try? await Self.receiveChunk(
                on: conn,
                queue: queue,
                maxLength: 8192,
                timeout: 15
            ) else {
                return nil
            }
            if !chunk.isEmpty {
                buffer.append(chunk)
            }
            if let range = buffer.range(of: delimiter) {
                let headerBytes = Data(buffer[..<range.lowerBound])
                let leftover = Data(buffer[range.upperBound...])
                guard let headerText = String(data: headerBytes, encoding: .utf8) else {
                    return nil
                }
                return (headerText, leftover)
            }
            if buffer.count > Self.maxHeaderBytes {
                await sendSimpleResponse(
                    conn: conn,
                    queue: queue,
                    status: "431 Request Header Fields Too Large",
                    contentType: "text/plain; charset=utf-8",
                    body: Data("Tiêu đề HTTP quá dài.".utf8)
                )
                return nil
            }
            if isComplete {
                return nil
            }
        }
    }

    private static func receiveChunk(
        on conn: NWConnection,
        queue: DispatchQueue,
        maxLength: Int,
        timeout: TimeInterval
    ) async throws -> (Data, Bool) {
        let box = CancellableContinuationBox<(Data, Bool)>()
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { cont in
                guard box.install(cont) else {
                    conn.cancel()
                    return
                }
                let timer = DispatchWorkItem {
                    if box.resume(throwing: TeleportNetError.timeout) {
                        conn.cancel()
                    }
                }
                box.setTimer(timer)
                queue.asyncAfter(deadline: .now() + max(0.1, timeout), execute: timer)

                conn.receive(minimumIncompleteLength: 1, maximumLength: maxLength) { data, _, isComplete, error in
                    if let error {
                        _ = box.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                        return
                    }
                    let payload = data ?? Data()
                    if isComplete && payload.isEmpty {
                        _ = box.resume(returning: (Data(), true))
                        return
                    }
                    _ = box.resume(returning: (payload, isComplete))
                }
            }
        } onCancel: {
            if box.cancelAndResume(throwing: CancellationError()) {
                conn.cancel()
            }
        }
    }

    private static func sendData(
        on conn: NWConnection,
        queue: DispatchQueue,
        data: Data,
        timeout: TimeInterval
    ) async throws {
        let box = CancellableContinuationBox<Void>()
        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { cont in
                guard box.install(cont) else {
                    conn.cancel()
                    return
                }
                let timer = DispatchWorkItem {
                    if box.resume(throwing: TeleportNetError.timeout) {
                        conn.cancel()
                    }
                }
                box.setTimer(timer)
                queue.asyncAfter(deadline: .now() + max(0.1, timeout), execute: timer)

                conn.send(content: data, completion: .contentProcessed { error in
                    if let error {
                        _ = box.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                    } else {
                        _ = box.resume(returning: ())
                    }
                })
            }
        } onCancel: {
            if box.cancelAndResume(throwing: CancellationError()) {
                conn.cancel()
            }
        }
    }

    private func sendSimpleResponse(
        conn: NWConnection,
        queue: DispatchQueue,
        status: String,
        contentType: String,
        extraHeaders: [String: String] = [:],
        body: Data
    ) async {
        var packet = buildResponseHeader(
            status: status,
            contentType: contentType,
            contentLength: Int64(body.count),
            extraHeaders: extraHeaders
        )
        packet.append(body)
        _ = try? await Self.sendData(on: conn, queue: queue, data: packet, timeout: 15)
    }

    private func buildResponseHeader(
        status: String,
        contentType: String,
        contentLength: Int64,
        extraHeaders: [String: String] = [:]
    ) -> Data {
        var header = "HTTP/1.1 \(status)\r\n"
        header += "Content-Type: \(contentType)\r\n"
        header += "Content-Length: \(contentLength)\r\n"
        header += "Cache-Control: no-store\r\n"
        header += "X-Content-Type-Options: nosniff\r\n"
        header += "Connection: close\r\n"
        for (k, v) in extraHeaders {
            let safeK = k.replacingOccurrences(of: "\r", with: "").replacingOccurrences(of: "\n", with: "")
            let safeV = v.replacingOccurrences(of: "\r", with: "").replacingOccurrences(of: "\n", with: "")
            header += "\(safeK): \(safeV)\r\n"
        }
        header += "\r\n"
        return Data(header.utf8)
    }

    // MARK: - Tiện ích phân tích HTTP & chống tiêm header

    /// Tạo giá trị `Content-Disposition` an toàn tuyệt đối (loại bỏ `\r`, `\n`, `"`, `\`, ký tự điều khiển
    /// và đính kèm `filename*=UTF-8''...` theo RFC 5987).
    public static func safeContentDisposition(for rawFilename: String) -> String {
        let sanitized = Filenames.sanitizeComponent(rawFilename)
            .replacingOccurrences(of: "\r", with: "")
            .replacingOccurrences(of: "\n", with: "")
            .replacingOccurrences(of: "\"", with: "_")
            .replacingOccurrences(of: "\\", with: "_")

        var asciiScalars: [UnicodeScalar] = []
        for scalar in sanitized.unicodeScalars {
            let v = scalar.value
            if v >= 0x20 && v < 0x7F && v != 0x22 && v != 0x5C && v != 0x3B {
                asciiScalars.append(scalar)
            } else {
                asciiScalars.append(UnicodeScalar(0x5F)!)
            }
        }
        let asciiFallback = asciiScalars.isEmpty ? "file" : String(String.UnicodeScalarView(asciiScalars))

        // Mã hóa phần trăm UTF-8 theo RFC 5987 attr-char.
        var encoded = ""
        for byte in sanitized.utf8 {
            let isAttrChar = (byte >= 0x41 && byte <= 0x5A)
                || (byte >= 0x61 && byte <= 0x7A)
                || (byte >= 0x30 && byte <= 0x39)
                || byte == 0x2D || byte == 0x2E || byte == 0x5F || byte == 0x7E
            if isAttrChar {
                encoded.append(Character(UnicodeScalar(byte)))
            } else {
                encoded.append(String(format: "%%%02X", byte))
            }
        }
        return "attachment; filename=\"\(asciiFallback)\"; filename*=UTF-8''\(encoded)"
    }

    private static func parseHeaders<S: Sequence>(_ lines: S) -> [String: String] where S.Element == String {
        var map: [String: String] = [:]
        for line in lines {
            guard let colon = line.firstIndex(of: ":") else { continue }
            let key = line[..<colon].trimmingCharacters(in: .whitespaces).lowercased()
            let val = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
            if !key.isEmpty {
                map[key] = val
            }
        }
        return map
    }

    private static func extractCookie(named name: String, from header: String?) -> String? {
        guard let header else { return nil }
        for pair in header.split(separator: ";") {
            let trimmed = pair.trimmingCharacters(in: .whitespaces)
            let parts = trimmed.split(separator: "=", maxSplits: 1)
            if parts.count == 2 && String(parts[0]) == name {
                return String(parts[1])
            }
        }
        return nil
    }

    private static func extractPinFromAuthBody(_ body: Data) -> String? {
        if let json = try? JSONSerialization.jsonObject(with: body) as? [String: Any],
           let pin = json["pin"] as? String {
            return pin
        }
        if let text = String(data: body, encoding: .utf8) {
            let comps = URLComponents(string: "http://localhost/?\(text)")
            if let pin = comps?.queryItems?.first(where: { $0.name == "pin" })?.value {
                return pin
            }
        }
        return nil
    }

    private static func parseByteRange(_ header: String, fileSize: Int64) -> (start: Int64, end: Int64)? {
        let lower = header.trimmingCharacters(in: .whitespaces).lowercased()
        guard lower.hasPrefix("bytes=") else { return nil }
        let spec = String(lower.dropFirst("bytes=".count))
        guard !spec.contains(",") else { return nil }
        let parts = spec.split(separator: "-", maxSplits: 1, omittingEmptySubsequences: false)
        guard parts.count == 2 else { return nil }
        let startStr = String(parts[0])
        let endStr = String(parts[1])

        if startStr.isEmpty {
            guard let suffix = Int64(endStr), suffix > 0 else { return nil }
            let start = max(0, fileSize - suffix)
            return (start, fileSize - 1)
        }
        guard let start = Int64(startStr), start >= 0, start < fileSize else {
            return nil
        }
        let end: Int64
        if endStr.isEmpty {
            end = fileSize - 1
        } else {
            guard let parsedEnd = Int64(endStr), parsedEnd >= start else { return nil }
            end = min(parsedEnd, fileSize - 1)
        }
        return (start, end)
    }

    private static func generateSessionToken() -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        for i in 0..<bytes.count {
            bytes[i] = UInt8.random(in: 0...255)
        }
        return TeleportCrypto.hexEncode(Data(bytes))
    }

    private static func extractIP(from endpoint: NWEndpoint) -> String {
        switch endpoint {
        case let .hostPort(host, _):
            let raw = "\(host)"
            return raw.split(separator: "%", maxSplits: 1).first.map(String.init) ?? raw
        default:
            return "unknown"
        }
    }

    private func renderLandingHTML() -> String {
        let canDownload = (mode == .both || mode == .sendOnly)
        let canUpload = (mode == .both || mode == .receiveOnly || mode == .dropOnly)
        let filesList = sharedFiles.map { f in
            let safeId = escapeHTML(f.id)
            return "<li><span>\(escapeHTML(f.name))</span> <a class=\"btn\" href=\"#\" onclick=\"dl('\(safeId)');return false;\">Tải xuống</a></li>"
        }.joined(separator: "\n")

        return """
        <!doctype html>
        <html lang="vi">
        <head>
        <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>ZCL Teleport — Chia sẻ qua trình duyệt</title>
        <style>
        body{font-family:system-ui,-apple-system,sans-serif;background:#FAF7F2;color:#241E1A;margin:0;padding:24px;}
        .card{max-width:560px;margin:0 auto;background:#FFF;border:1px solid #E6DFD5;border-radius:16px;padding:20px;}
        h1{font-size:22px;margin:0 0 12px;}input,button{font-size:15px;padding:10px 14px;border-radius:10px;}
        input{border:1px solid #786958;width:100%;box-sizing:border-box;margin-bottom:12px;}
        .row{display:flex;gap:8px;align-items:center;margin-bottom:12px;}.row input{margin-bottom:0;flex:1;}
        .btn{background:#DED8CE;color:#3A342C;border:2px solid #5E564B;font-weight:600;cursor:pointer;text-decoration:none;display:inline-block;padding:8px 14px;border-radius:10px;}
        ul{list-style:none;padding:0;}li{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid #E6DFD5;}
        </style>
        </head>
        <body>
        <div class="card">
          <h1>ZCL Teleport</h1>
          <label for="pin">Mã PIN 6 số</label>
          <div class="row">
            <input id="pin" inputmode="numeric" maxlength="6" placeholder="000000" autocomplete="one-time-code">
            <button class="btn" type="button" onclick="auth()">Xác nhận</button>
          </div>
          <p id="authSt"></p>
          \(canDownload ? "<h3>Tệp đang chia sẻ</h3><ul>\(filesList.isEmpty ? "<li>Chưa có tệp nào</li>" : filesList)</ul>" : "")
          \(canUpload ? "<h3>Gửi tệp lên máy chủ</h3><input type=\"file\" id=\"f\"><button class=\"btn\" type=\"button\" onclick=\"up()\">Gửi tệp</button><p id=\"st\"></p>" : "")
        </div>
        <script>
        let authed=false;
        async function auth(){
          const p=document.getElementById('pin').value.trim();
          const st=document.getElementById('authSt');
          const r=await fetch('/api/auth',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:p})});
          if(r.ok){authed=true;st.textContent='Đã mở khóa phiên.';return true;}
          authed=false;st.textContent=r.status===429?'Sai PIN quá nhiều lần, vui lòng chờ.':'Mã PIN không đúng.';return false;
        }
        async function ensureAuth(){return authed?true:await auth();}
        async function dl(id){if(!(await ensureAuth()))return;window.location='/download/'+encodeURIComponent(id);}
        async function up(){
          const f=document.getElementById('f').files[0];if(!f)return;
          if(!(await ensureAuth()))return;
          const st=document.getElementById('st');st.textContent='Đang gửi...';
          const r=await fetch('/upload?name='+encodeURIComponent(f.name),{method:'POST',credentials:'same-origin',body:f});
          st.textContent=r.ok?'Đã gửi xong.':('Lỗi: '+r.status);
        }
        </script>
        </body></html>
        """
    }

    private func escapeHTML(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
            .replacingOccurrences(of: "'", with: "&#39;")
    }
}
