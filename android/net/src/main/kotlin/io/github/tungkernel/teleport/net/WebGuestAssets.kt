package io.github.tungkernel.teleport.net

import java.io.ByteArrayOutputStream
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.zip.GZIPOutputStream

/** Quản lý tài nguyên giao diện Web dùng chung (đồng bộ từ Desktop) trong classpath `web_guest/`. */
internal class WebGuestAssets {
    private val rawCache = ConcurrentHashMap<String, ByteArray>()
    private val gzipCache = ConcurrentHashMap<String, ByteArray>()
    private val etagCache = ConcurrentHashMap<String, String>()

    data class StaticResource(
        val path: String,
        val contentType: String,
        val resourceName: String,
        val isPublic: Boolean,
        val compressible: Boolean,
    )

    fun loadBytes(resourceName: String): ByteArray? =
        rawCache.computeIfAbsent(resourceName) { name ->
            val stream =
                javaClass.classLoader?.getResourceAsStream("$RESOURCE_PREFIX/$name")
                    ?: WebGuestAssets::class.java.classLoader?.getResourceAsStream("$RESOURCE_PREFIX/$name")
                    ?: return@computeIfAbsent ByteArray(0)
            stream.use { it.readBytes() }
        }.takeIf { it.isNotEmpty() }

    fun loadText(resourceName: String): String = loadBytes(resourceName)?.toString(StandardCharsets.UTF_8) ?: ""

    fun etagFor(
        key: String,
        bytes: ByteArray,
    ): String =
        etagCache.computeIfAbsent(key) {
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            val hex = digest.take(ETAG_BYTES).joinToString("") { "%02x".format(it) }
            "\"$hex\""
        }

    fun gzipFor(
        key: String,
        bytes: ByteArray,
    ): ByteArray =
        gzipCache.computeIfAbsent(key) {
            compressGzip(bytes)
        }

    fun injectAppearance(
        html: String,
        theme: String,
        accent: String,
    ): ByteArray {
        val safeTheme = if (theme in WebGuestDefaults.ALLOWED_THEMES) theme else "system"
        val safeAccent = if (accent in WebGuestDefaults.ALLOWED_ACCENTS) accent else WebGuestDefaults.DEFAULT_ACCENT
        val attrs =
            buildString {
                append(" data-accent=\"").append(safeAccent).append('"')
                if (safeTheme == "light" || safeTheme == "dark") {
                    append(" data-theme=\"").append(safeTheme).append('"')
                }
            }
        var out = html.replaceFirst("<html lang=\"vi\">", "<html lang=\"vi\"$attrs>")
        if (safeTheme == "light") {
            out =
                out.replaceFirst(
                    "<meta name=\"theme-color\" id=\"themeColorMeta\" content=\"$DARK_BG\">",
                    "<meta name=\"theme-color\" id=\"themeColorMeta\" content=\"$LIGHT_BG\">",
                )
        }
        return out.toByteArray(StandardCharsets.UTF_8)
    }

    companion object {
        private const val RESOURCE_PREFIX = "web_guest"
        private const val ETAG_BYTES = 8
        private const val LIGHT_BG = "#FAF7F2"
        private const val DARK_BG = "#1B1A14"

        val STATIC_ROUTES: Map<String, StaticResource> =
            listOf(
                StaticResource("/logo.svg", "image/svg+xml; charset=utf-8", "logo.svg", true, true),
                StaticResource("/theme.css", "text/css; charset=utf-8", "theme.css", true, true),
                StaticResource(
                    "/manifest.webmanifest",
                    "application/manifest+json; charset=utf-8",
                    "manifest.webmanifest",
                    true,
                    true,
                ),
                StaticResource("/icon-192.png", "image/png", "icon-192.png", true, false),
                StaticResource("/icon-512.png", "image/png", "icon-512.png", true, false),
                StaticResource("/hub.css", "text/css; charset=utf-8", "hub.css", false, true),
                StaticResource("/hub.js", "application/javascript; charset=utf-8", "hub.js", false, true),
            ).associateBy { it.path }

        fun compressGzip(bytes: ByteArray): ByteArray {
            val baos = ByteArrayOutputStream()
            GZIPOutputStream(baos).use { it.write(bytes) }
            return baos.toByteArray()
        }
    }
}
