import Foundation

public enum AppThemeMode: String, Codable, CaseIterable, Sendable {
    case system
    case light
    case dark
}

public enum AppAccent: String, Codable, CaseIterable, Sendable {
    case mint
    case ocean
    case violet
    case rose
    case amber
    case graphite

    /// Màu nhấn mặc định đồng bộ với Desktop (`DEFAULT_ACCENT = "graphite"`) và Android.
    public static let defaultAccent: AppAccent = .graphite

    public init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = (try? container.decode(String.self))?.lowercased() ?? AppAccent.defaultAccent.rawValue
        switch raw {
        case "mint": self = .mint
        case "ocean", "sky": self = .ocean
        case "violet", "indigo": self = .violet
        case "rose": self = .rose
        case "amber": self = .amber
        case "graphite", "slate": self = .graphite
        default: self = AppAccent.defaultAccent
        }
    }
}

public enum AppLanguage: String, Codable, CaseIterable, Sendable {
    case system
    case vi
    case en
}

/// Chế độ hiển thị 3 nấc đồng bộ với Android (`SettingsScreen`) và Desktop (`visible` + `stealth`).
public enum VisibilityMode: String, Codable, CaseIterable, Sendable {
    case everyone
    case trustedOnly
    case stealth
}

public struct AppSettings: Codable, Equatable, Sendable {
    public var deviceName: String
    public var language: AppLanguage
    public var themeMode: AppThemeMode
    public var accent: AppAccent
    public var visible: Bool
    public var stealth: Bool
    public var preferredPort: UInt16
    public var createSubfolderPerTransfer: Bool

    // Trường mở rộng đồng bộ Desktop/Android (giải mã tương thích ngược với JSON cũ)
    public var onboardingCompleted: Bool
    public var autoSaveMediaToPhotos: Bool
    public var autoAcceptAll: Bool
    public var acceptTimeoutSec: Int
    public var speedLimitBps: Int64
    public var tempRetentionDays: Int

    public var visibilityMode: VisibilityMode {
        get {
            if stealth { return .stealth }
            return visible ? .everyone : .trustedOnly
        }
        set {
            switch newValue {
            case .everyone:
                visible = true
                stealth = false
            case .trustedOnly:
                visible = false
                stealth = false
            case .stealth:
                visible = false
                stealth = true
            }
        }
    }

    public init(
        deviceName: String = "iPhone",
        language: AppLanguage = .system,
        themeMode: AppThemeMode = .system,
        accent: AppAccent = AppAccent.defaultAccent,
        visible: Bool = true,
        stealth: Bool = false,
        preferredPort: UInt16 = 47474,
        createSubfolderPerTransfer: Bool = false,
        onboardingCompleted: Bool = false,
        autoSaveMediaToPhotos: Bool = false,
        autoAcceptAll: Bool = false,
        acceptTimeoutSec: Int = 60,
        speedLimitBps: Int64 = 0,
        tempRetentionDays: Int = 7
    ) {
        self.deviceName = deviceName
        self.language = language
        self.themeMode = themeMode
        self.accent = accent
        self.visible = visible
        self.stealth = stealth
        self.preferredPort = preferredPort
        self.createSubfolderPerTransfer = createSubfolderPerTransfer
        self.onboardingCompleted = onboardingCompleted
        self.autoSaveMediaToPhotos = autoSaveMediaToPhotos
        self.autoAcceptAll = autoAcceptAll
        self.acceptTimeoutSec = min(600, max(10, acceptTimeoutSec))
        self.speedLimitBps = max(0, speedLimitBps)
        self.tempRetentionDays = min(90, max(1, tempRetentionDays))
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        deviceName = try c.decodeIfPresent(String.self, forKey: .deviceName) ?? "iPhone"
        language = try c.decodeIfPresent(AppLanguage.self, forKey: .language) ?? .system
        themeMode = try c.decodeIfPresent(AppThemeMode.self, forKey: .themeMode) ?? .system
        accent = try c.decodeIfPresent(AppAccent.self, forKey: .accent) ?? AppAccent.defaultAccent
        visible = try c.decodeIfPresent(Bool.self, forKey: .visible) ?? true
        stealth = try c.decodeIfPresent(Bool.self, forKey: .stealth) ?? false
        preferredPort = try c.decodeIfPresent(UInt16.self, forKey: .preferredPort) ?? 47474
        createSubfolderPerTransfer = try c.decodeIfPresent(Bool.self, forKey: .createSubfolderPerTransfer) ?? false
        onboardingCompleted = try c.decodeIfPresent(Bool.self, forKey: .onboardingCompleted) ?? false
        autoSaveMediaToPhotos = try c.decodeIfPresent(Bool.self, forKey: .autoSaveMediaToPhotos) ?? false
        autoAcceptAll = try c.decodeIfPresent(Bool.self, forKey: .autoAcceptAll) ?? false
        let rawTimeout = try c.decodeIfPresent(Int.self, forKey: .acceptTimeoutSec) ?? 60
        acceptTimeoutSec = min(600, max(10, rawTimeout))
        speedLimitBps = max(0, try c.decodeIfPresent(Int64.self, forKey: .speedLimitBps) ?? 0)
        let rawDays = try c.decodeIfPresent(Int.self, forKey: .tempRetentionDays) ?? 7
        tempRetentionDays = min(90, max(1, rawDays))
    }
}

public final class SettingsStore: @unchecked Sendable {
    /// Phiên bản ứng dụng đồng bộ trực tiếp từ `Bundle.main` (fallback `"1.2.0"`).
    public static var appVersion: String {
        if let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String,
           !version.isEmpty {
            return version
        }
        return "1.2.0"
    }

    private let fileURL: URL
    private let lock = NSLock()
    private var cached: AppSettings

    public init(fileURL: URL, defaultDeviceName: String = "iPhone") {
        self.fileURL = fileURL
        if let data = try? Data(contentsOf: fileURL),
           let decoded = try? JSONDecoder().decode(AppSettings.self, from: data) {
            self.cached = decoded
        } else {
            self.cached = AppSettings(deviceName: defaultDeviceName)
        }
    }

    public func load() -> AppSettings {
        lock.lock()
        defer { lock.unlock() }
        return cached
    }

    public func save(_ settings: AppSettings) throws {
        lock.lock()
        cached = settings
        lock.unlock()

        try FileManager.default.createDirectory(
            at: fileURL.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        let data = try encoder.encode(settings)
        try data.write(to: fileURL, options: .atomic)
    }
}
