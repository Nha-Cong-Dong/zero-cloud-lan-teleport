package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.trust.AtomicFile
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.io.File
import java.util.Locale

/** Cấu hình cục bộ của ZCL Teleport lưu nguyên tử trong `settings.json`. */
data class AppSettings(
    val deviceName: String = DEFAULT_DEVICE_NAME,
    val stealth: Boolean = false,
    val acceptTimeoutSec: Int = DEFAULT_ACCEPT_TIMEOUT_SEC,
    val autoAccept: Boolean = false,
    val speedLimitBytesPerSec: Long = 0L,
    val themeMode: String = THEME_SYSTEM,
    val accentColor: String = DEFAULT_ACCENT,
    val language: String = LANG_SYSTEM,
    val receiveTreeUri: String? = null,
    val backgroundListen: Boolean = false,
    val autoAcceptPeerIds: Set<String> = emptySet(),
    val knownPeerOs: Map<String, String> = emptyMap(),
    val subfolderPerTransfer: Boolean = false,
    val tempRetentionDays: Int = DEFAULT_TEMP_RETENTION_DAYS,
    val onboardingCompleted: Boolean = false,
    val discoverListMode: Boolean = false,
) {
    init {
        MessageRules.validateDeviceName(deviceName)
        require(acceptTimeoutSec in MIN_ACCEPT_TIMEOUT_SEC..MAX_ACCEPT_TIMEOUT_SEC) {
            "thời hạn chờ chấp nhận phải trong $MIN_ACCEPT_TIMEOUT_SEC..$MAX_ACCEPT_TIMEOUT_SEC giây"
        }
        require(speedLimitBytesPerSec in 0L..MAX_SPEED_LIMIT_BPS) {
            "giới hạn tốc độ không hợp lệ"
        }
        require(themeMode in VALID_THEMES) { "themeMode không hợp lệ: $themeMode" }
        require(accentColor in VALID_ACCENTS) { "accentColor không hợp lệ: $accentColor" }
        require(language in VALID_LANGUAGES) { "language không hợp lệ: $language" }
        require(tempRetentionDays in MIN_TEMP_RETENTION_DAYS..MAX_TEMP_RETENTION_DAYS) {
            "số ngày giữ phần nhận dở phải trong $MIN_TEMP_RETENTION_DAYS..$MAX_TEMP_RETENTION_DAYS"
        }
    }

    companion object {
        const val DEFAULT_DEVICE_NAME: String = "Android"
        const val DEFAULT_ACCEPT_TIMEOUT_SEC: Int = 60
        const val MIN_ACCEPT_TIMEOUT_SEC: Int = 10
        const val MAX_ACCEPT_TIMEOUT_SEC: Int = 600
        const val DEFAULT_TEMP_RETENTION_DAYS: Int = 7
        const val MIN_TEMP_RETENTION_DAYS: Int = 1
        const val MAX_TEMP_RETENTION_DAYS: Int = 90
        const val MAX_SPEED_LIMIT_BPS: Long = 10L * 1024L * 1024L * 1024L
        const val THEME_SYSTEM: String = "system"
        const val THEME_LIGHT: String = "light"
        const val THEME_DARK: String = "dark"

        // Cùng mã và thứ tự với `ACCENTS` của bản máy tính (`src/teleport/ui/theme.py`).
        const val ACCENT_MINT: String = "mint"
        const val ACCENT_OCEAN: String = "ocean"
        const val ACCENT_VIOLET: String = "violet"
        const val ACCENT_ROSE: String = "rose"
        const val ACCENT_AMBER: String = "amber"
        const val ACCENT_GRAPHITE: String = "graphite"
        const val DEFAULT_ACCENT: String = ACCENT_MINT
        const val LANG_SYSTEM: String = "system"
        const val LANG_VI: String = "vi"
        const val LANG_EN: String = "en"

        val VALID_THEMES: Set<String> = setOf(THEME_SYSTEM, THEME_LIGHT, THEME_DARK)

        /** Thứ tự hiển thị trong Cài đặt. */
        val ACCENTS: List<String> =
            listOf(ACCENT_MINT, ACCENT_OCEAN, ACCENT_VIOLET, ACCENT_ROSE, ACCENT_AMBER, ACCENT_GRAPHITE)
        val VALID_ACCENTS: Set<String> = ACCENTS.toSet()

        /** Mã màu nhấn của bản Android `2.0.x`, đổi sang bộ cùng tông của bản máy tính khi đọc `settings.json`. */
        val LEGACY_ACCENTS: Map<String, String> =
            mapOf(
                "forest" to ACCENT_MINT,
                "coral" to ACCENT_ROSE,
                "indigo" to ACCENT_VIOLET,
                "slate" to ACCENT_GRAPHITE,
            )

        /** Mã màu nhấn từ giá trị đã lưu: mã cũ đổi theo [LEGACY_ACCENTS], mã lạ về [DEFAULT_ACCENT]. */
        fun accentFromSetting(value: String?): String =
            when {
                value == null -> DEFAULT_ACCENT
                value in VALID_ACCENTS -> value
                else -> LEGACY_ACCENTS[value] ?: DEFAULT_ACCENT
            }

        val VALID_LANGUAGES: Set<String> = setOf(LANG_SYSTEM, LANG_VI, LANG_EN)

        /** Trả về [LANG_VI] hoặc [LANG_EN] tương ứng với cài đặt [language] (giải quyết [LANG_SYSTEM] theo máy). */
        fun resolvedLanguage(
            language: String?,
            systemLang: String = Locale.getDefault().language,
        ): String =
            when (language) {
                LANG_VI -> LANG_VI
                LANG_EN -> LANG_EN
                else -> if (systemLang.lowercase(Locale.ROOT).startsWith("vi")) LANG_VI else LANG_EN
            }
    }
}

/** Đọc/ghi `settings.json` nguyên tử qua [AtomicFile]. */
object AppSettingsStore {
    const val SETTINGS_FILE: String = "settings.json"
    private val jsonFormatter = Json { prettyPrint = true }

    fun load(configDir: File): AppSettings {
        val file = File(configDir, SETTINGS_FILE)
        if (!file.exists()) {
            return AppSettings()
        }
        val text =
            try {
                file.readText(Charsets.UTF_8).removePrefix("\uFEFF")
            } catch (_: Exception) {
                return AppSettings()
            }
        val obj =
            try {
                Json.parseToJsonElement(text) as? JsonObject ?: return AppSettings()
            } catch (_: Exception) {
                return AppSettings()
            }
        return parseSettings(obj)
    }

    @Synchronized
    fun save(
        configDir: File,
        settings: AppSettings,
    ) {
        if (!configDir.exists() && !configDir.mkdirs() && !configDir.exists()) {
            error("Không tạo được thư mục cấu hình: $configDir")
        }
        val obj =
            buildJsonObject {
                put("device_name", settings.deviceName)
                put("stealth", settings.stealth)
                put("accept_timeout_sec", settings.acceptTimeoutSec)
                put("auto_accept", settings.autoAccept)
                put("speed_limit_bps", settings.speedLimitBytesPerSec)
                put("theme_mode", settings.themeMode)
                put("accent_color", settings.accentColor)
                put("language", settings.language)
                if (settings.receiveTreeUri != null) {
                    put("receive_tree_uri", settings.receiveTreeUri)
                }
                put("background_listen", settings.backgroundListen)
                if (settings.autoAcceptPeerIds.isNotEmpty()) {
                    put(
                        "auto_accept_peers",
                        buildJsonArray {
                            for (id in settings.autoAcceptPeerIds.sorted()) {
                                add(JsonPrimitive(id))
                            }
                        },
                    )
                }
                if (settings.knownPeerOs.isNotEmpty()) {
                    put(
                        "known_peer_os",
                        buildJsonObject {
                            for ((id, os) in settings.knownPeerOs.toSortedMap()) {
                                put(id, os)
                            }
                        },
                    )
                }
                put("subfolder_per_transfer", settings.subfolderPerTransfer)
                put("temp_retention_days", settings.tempRetentionDays)
                put("onboarding_completed", settings.onboardingCompleted)
                put("discover_list_mode", settings.discoverListMode)
            }
        val payload = jsonFormatter.encodeToString(JsonObject.serializer(), obj) + "\n"
        AtomicFile.writeAtomic(File(configDir, SETTINGS_FILE), payload.toByteArray(Charsets.UTF_8))
    }

    private fun parseSettings(obj: JsonObject): AppSettings {
        val rawName = stringOrNull(obj, "device_name") ?: AppSettings.DEFAULT_DEVICE_NAME
        val safeName =
            runCatching { MessageRules.validateDeviceName(rawName) }
                .getOrDefault(AppSettings.DEFAULT_DEVICE_NAME)
        val stealth = boolOrNull(obj, "stealth") ?: false
        val timeout =
            intOrNull(obj, "accept_timeout_sec")
                ?.coerceIn(AppSettings.MIN_ACCEPT_TIMEOUT_SEC, AppSettings.MAX_ACCEPT_TIMEOUT_SEC)
                ?: AppSettings.DEFAULT_ACCEPT_TIMEOUT_SEC
        val autoAccept = boolOrNull(obj, "auto_accept") ?: false
        val speed =
            longOrNull(obj, "speed_limit_bps")
                ?.coerceIn(0L, AppSettings.MAX_SPEED_LIMIT_BPS)
                ?: 0L
        val theme =
            stringOrNull(obj, "theme_mode")?.takeIf { it in AppSettings.VALID_THEMES }
                ?: AppSettings.THEME_SYSTEM
        val accent = AppSettings.accentFromSetting(stringOrNull(obj, "accent_color"))
        val lang =
            stringOrNull(obj, "language")?.takeIf { it in AppSettings.VALID_LANGUAGES }
                ?: AppSettings.LANG_SYSTEM
        val treeUri = stringOrNull(obj, "receive_tree_uri")?.takeIf { it.isNotBlank() }
        val backgroundListen = boolOrNull(obj, "background_listen") ?: false
        val autoAcceptPeers = parseStringSet(obj, "auto_accept_peers")
        val knownPeerOs = parseStringMap(obj, "known_peer_os")
        val subfolderPerTransfer = boolOrNull(obj, "subfolder_per_transfer") ?: false
        val tempRetentionDays =
            intOrNull(obj, "temp_retention_days")
                ?.coerceIn(AppSettings.MIN_TEMP_RETENTION_DAYS, AppSettings.MAX_TEMP_RETENTION_DAYS)
                ?: AppSettings.DEFAULT_TEMP_RETENTION_DAYS
        // Người dùng cũ đã có `settings.json` từ trước (không có khóa này) không bị ép xem lại màn hình chào.
        val onboardingCompleted = boolOrNull(obj, "onboarding_completed") ?: true
        val discoverListMode = boolOrNull(obj, "discover_list_mode") ?: false
        return AppSettings(
            deviceName = safeName,
            stealth = stealth,
            acceptTimeoutSec = timeout,
            autoAccept = autoAccept,
            speedLimitBytesPerSec = speed,
            themeMode = theme,
            accentColor = accent,
            language = lang,
            receiveTreeUri = treeUri,
            backgroundListen = backgroundListen,
            autoAcceptPeerIds = autoAcceptPeers,
            knownPeerOs = knownPeerOs,
            subfolderPerTransfer = subfolderPerTransfer,
            tempRetentionDays = tempRetentionDays,
            onboardingCompleted = onboardingCompleted,
            discoverListMode = discoverListMode,
        )
    }

    private fun parseStringSet(
        obj: JsonObject,
        key: String,
    ): Set<String> =
        (obj[key] as? JsonArray)
            ?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content?.takeIf(String::isNotBlank) }
            ?.toSet()
            .orEmpty()

    private fun parseStringMap(
        obj: JsonObject,
        key: String,
    ): Map<String, String> {
        val mapObj = obj[key] as? JsonObject ?: return emptyMap()
        val out = LinkedHashMap<String, String>()
        for ((k, v) in mapObj) {
            val str = (v as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf(String::isNotBlank)
            if (k.isNotBlank() && str != null) {
                out[k] = str
            }
        }
        return out
    }

    private fun stringOrNull(
        obj: JsonObject,
        key: String,
    ): String? = (obj[key] as? JsonPrimitive)?.takeIf { it.isString }?.content

    private fun boolOrNull(
        obj: JsonObject,
        key: String,
    ): Boolean? = (obj[key] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull

    private fun intOrNull(
        obj: JsonObject,
        key: String,
    ): Int? = (obj[key] as? JsonPrimitive)?.takeIf { !it.isString }?.intOrNull

    private fun longOrNull(
        obj: JsonObject,
        key: String,
    ): Long? = (obj[key] as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull
}
