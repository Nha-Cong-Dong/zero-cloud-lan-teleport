package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.trust.AtomicFile
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.io.File

/** Lưu danh sách bền các `transfer_id` đã kết thúc (`tombstones.json`) để phản hồi `unknown_transfer` theo §6.3. */
class TombstoneStore(
    private val configDir: File,
) {
    private val lock = Any()
    private val entries = LinkedHashMap<String, Long>()
    private val jsonFormatter = Json { prettyPrint = true }

    init {
        loadLocked()
    }

    fun record(
        transferId: String,
        nowMs: Long = System.currentTimeMillis(),
    ) {
        synchronized(lock) {
            pruneLocked(nowMs)
            entries[transferId] = nowMs
            trimOverflowLocked()
            saveLocked()
        }
    }

    fun contains(
        transferId: String,
        nowMs: Long = System.currentTimeMillis(),
    ): Boolean =
        synchronized(lock) {
            val ts = entries[transferId] ?: return@synchronized false
            if (nowMs - ts > TOMBSTONE_TTL_MS) {
                entries.remove(transferId)
                false
            } else {
                true
            }
        }

    fun prune(nowMs: Long = System.currentTimeMillis()) {
        synchronized(lock) {
            val changed = pruneLocked(nowMs)
            if (changed) {
                saveLocked()
            }
        }
    }

    private fun pruneLocked(nowMs: Long): Boolean {
        val before = entries.size
        val iter = entries.entries.iterator()
        while (iter.hasNext()) {
            val entry = iter.next()
            if (nowMs - entry.value > TOMBSTONE_TTL_MS || entry.value > nowMs + FUTURE_SKEW_MS) {
                iter.remove()
            }
        }
        return entries.size != before
    }

    private fun trimOverflowLocked() {
        while (entries.size > MAX_TOMBSTONES) {
            val oldest = entries.keys.firstOrNull() ?: break
            entries.remove(oldest)
        }
    }

    private fun loadLocked() {
        val file = File(configDir, TOMBSTONE_FILE)
        if (!file.isFile) {
            return
        }
        val obj =
            runCatching {
                val text = file.readText(Charsets.UTF_8).removePrefix("\uFEFF")
                Json.parseToJsonElement(text) as? JsonObject
            }.getOrNull() ?: return
        val nowMs = System.currentTimeMillis()
        for ((k, v) in obj) {
            val ts = (v as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull ?: continue
            if (k.isNotBlank() && nowMs - ts <= TOMBSTONE_TTL_MS) {
                entries[k] = ts
            }
        }
        trimOverflowLocked()
    }

    private fun saveLocked() {
        runCatching {
            if (!configDir.exists()) {
                configDir.mkdirs()
            }
            val obj =
                buildJsonObject {
                    for ((k, v) in entries) {
                        put(k, v)
                    }
                }
            val payload = jsonFormatter.encodeToString(JsonObject.serializer(), obj) + "\n"
            AtomicFile.writeAtomic(File(configDir, TOMBSTONE_FILE), payload.toByteArray(Charsets.UTF_8))
        }
    }

    companion object {
        const val TOMBSTONE_FILE: String = "tombstones.json"
        const val TOMBSTONE_TTL_MS: Long = 24L * 60L * 60L * 1000L
        const val MAX_TOMBSTONES: Int = 512
        private const val FUTURE_SKEW_MS: Long = 5L * 60L * 1000L
    }
}
