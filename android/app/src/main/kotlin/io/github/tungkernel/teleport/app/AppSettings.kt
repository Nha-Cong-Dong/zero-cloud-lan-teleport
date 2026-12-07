package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.trust.AtomicFile
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.io.File

/** Cấu hình cục bộ của ZCL Teleport lưu nguyên tử trong `settings.json`. */
data class AppSettings(
    val deviceName: String = DEFAULT_DEVICE_NAME,
    val stealth: Boolean = false,
    val acceptTimeoutSec: Int = DEFAULT_ACCEPT_TIMEOUT_SEC,
    val autoAccept: Boolean = false,
    val speedLimitBytesPerSec: Long = 0L,
    val themeMode: String = THEME_SYSTEM,
    val accentColor: String = ACCENT_OCEAN,
    val language: String = LANG_VI,
    val receiveTreeUri: String? = null,
    val backgroundListen: Boolean = false,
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
    }

    companion object {
        const val DEFAULT_DEVICE_NAME: String = "Android"
        const val DEFAULT_ACCEPT_TIMEOUT_SEC: Int = 60
        const val MIN_ACCEPT_TIMEOUT_SEC: Int = 10
        const val MAX_ACCEPT_TIMEOUT_SEC: Int = 600
        const val MAX_SPEED_LIMIT_BPS: Long = 10L * 1024L * 1024L * 1024L
        const val THEME_SYSTEM: String = "system"
        const val THEME_LIGHT: String = "light"
        const val THEME_DARK: String = "dark"
        const val ACCENT_OCEAN: String = "ocean"
        const val ACCENT_FOREST: String = "forest"
        const val ACCENT_AMBER: String = "amber"
        const val ACCENT_CORAL: String = "coral"
        const val ACCENT_INDIGO: String = "indigo"
        const val ACCENT_SLATE: String = "slate"
        const val LANG_VI: String = "vi"
        const val LANG_EN: String = "en"

        val VALID_THEMES: Set<String> = setOf(THEME_SYSTEM, THEME_LIGHT, THEME_DARK)
        val VALID_ACCENTS: Set<String> =
            setOf(ACCENT_OCEAN, ACCENT_FOREST, ACCENT_AMBER, ACCENT_CORAL, ACCENT_INDIGO, ACCENT_SLATE)
        val VALID_LANGUAGES: Set<String> = setOf(LANG_VI, LANG_EN)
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
        val accent =
            stringOrNull(obj, "accent_color")?.takeIf { it in AppSettings.VALID_ACCENTS }
                ?: AppSettings.ACCENT_OCEAN
        val lang =
            stringOrNull(obj, "language")?.takeIf { it in AppSettings.VALID_LANGUAGES }
                ?: AppSettings.LANG_VI
        val treeUri = stringOrNull(obj, "receive_tree_uri")?.takeIf { it.isNotBlank() }
        val backgroundListen = boolOrNull(obj, "background_listen") ?: false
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
        )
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
