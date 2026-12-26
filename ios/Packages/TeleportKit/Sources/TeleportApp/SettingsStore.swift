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

    public init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = (try? container.decode(String.self))?.lowercased() ?? "mint"
        switch raw {
        case "mint": self = .mint
        case "ocean", "sky": self = .ocean
        case "violet", "indigo": self = .violet
        case "rose": self = .rose
        case "amber": self = .amber
        case "graphite", "slate": self = .graphite
        default: self = .mint
        }
    }
}

public enum AppLanguage: String, Codable, CaseIterable, Sendable {
    case system
    case vi
    case en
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

    public init(
        deviceName: String = "iPhone",
        language: AppLanguage = .system,
        themeMode: AppThemeMode = .system,
        accent: AppAccent = .mint,
        visible: Bool = true,
        stealth: Bool = false,
        preferredPort: UInt16 = 47474,
        createSubfolderPerTransfer: Bool = false
    ) {
        self.deviceName = deviceName
        self.language = language
        self.themeMode = themeMode
        self.accent = accent
        self.visible = visible
        self.stealth = stealth
        self.preferredPort = preferredPort
        self.createSubfolderPerTransfer = createSubfolderPerTransfer
    }
}

public final class SettingsStore: @unchecked Sendable {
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
