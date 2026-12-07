package io.github.tungkernel.teleport.trust

import io.github.tungkernel.teleport.core.Links
import io.github.tungkernel.teleport.core.MessageError
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Receipts
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.text.Normalizer
import java.time.Instant
import java.util.Locale

class TrustStoreError(message: String, cause: Throwable? = null) : Exception(message, cause)

data class TrustedDevice(
    val deviceId: String,
    val name: String,
    val fingerprint: String,
    val certPem: String,
    val pairedAt: Instant,
    val lastAddress: Pair<String, Int>? = null,
)

/** Kho thiết bị đã ghép đôi lưu nguyên tử tại `<configDir>/trusted.json`. */
class TrustStore private constructor(
    val file: File,
    devicesMap: Map<String, TrustedDevice>,
) {
    private val lock = Any()
    private var store: Map<String, TrustedDevice> = LinkedHashMap(devicesMap)

    fun devices(): List<TrustedDevice> =
        synchronized(lock) {
            store.values.sortedWith(compareBy({ it.name.lowercase(Locale.ROOT) }, { it.deviceId }))
        }

    fun get(deviceId: String): TrustedDevice? = synchronized(lock) { store[deviceId] }

    fun byFingerprint(fingerprint: String): TrustedDevice? =
        synchronized(lock) { store.values.firstOrNull { it.fingerprint == fingerprint } }

    fun findByName(name: String): List<TrustedDevice> {
        val key = name.lowercase(Locale.ROOT)
        return devices().filter { it.name.lowercase(Locale.ROOT) == key }
    }

    fun sameNamePeers(
        name: String,
        excludeId: String,
    ): List<TrustedDevice> {
        if (name.trim().isEmpty()) return emptyList()
        val key = nameKey(name)
        return devices().filter { it.deviceId != excludeId && nameKey(it.name) == key }
    }

    fun isTrusted(fingerprint: String): Boolean = byFingerprint(fingerprint) != null

    fun certPems(): List<String> = devices().map { it.certPem }

    fun add(
        peer: PeerCert,
        name: String,
        now: Instant = Instant.now(),
    ): TrustedDevice {
        MessageRules.validateDeviceName(name)
        require(DeviceIdentity.peerCertFromPem(peer.pem) == peer) {
            "device_id/fingerprint không khớp với chứng chỉ"
        }
        return synchronized(lock) {
            val old = store[peer.deviceId]
            val keepAddress = old != null && old.fingerprint == peer.fingerprint
            val device =
                TrustedDevice(
                    deviceId = peer.deviceId,
                    name = name,
                    fingerprint = peer.fingerprint,
                    certPem = peer.pem,
                    pairedAt = Instant.ofEpochSecond(now.epochSecond),
                    lastAddress = if (keepAddress) old?.lastAddress else null,
                )
            val updated = LinkedHashMap<String, TrustedDevice>()
            for ((k, d) in store) {
                if (d.deviceId != device.deviceId && d.fingerprint != device.fingerprint) {
                    updated[k] = d
                }
            }
            updated[device.deviceId] = device
            saveLocked(updated)
            device
        }
    }

    fun rename(
        deviceId: String,
        name: String,
    ): TrustedDevice {
        MessageRules.validateDeviceName(name)
        return synchronized(lock) {
            val device = store[deviceId] ?: throw NoSuchElementException(deviceId)
            if (device.name == name) return@synchronized device
            val updatedDevice = device.copy(name = name)
            val updated = LinkedHashMap(store)
            updated[deviceId] = updatedDevice
            saveLocked(updated)
            updatedDevice
        }
    }

    fun setLastAddress(
        deviceId: String,
        ip: String,
        port: Int,
    ): TrustedDevice {
        val endpoint = Links.checkEndpoint(ip, port)
        return synchronized(lock) {
            val device = store[deviceId] ?: throw NoSuchElementException(deviceId)
            if (device.lastAddress == endpoint) return@synchronized device
            val updatedDevice = device.copy(lastAddress = endpoint)
            val updated = LinkedHashMap(store)
            updated[deviceId] = updatedDevice
            saveLocked(updated)
            updatedDevice
        }
    }

    fun remove(deviceId: String): TrustedDevice =
        synchronized(lock) {
            val device = store[deviceId] ?: throw NoSuchElementException(deviceId)
            val updated = LinkedHashMap<String, TrustedDevice>()
            for ((k, d) in store) {
                if (k != deviceId) {
                    updated[k] = d
                }
            }
            saveLocked(updated)
            device
        }

    private fun saveLocked(next: Map<String, TrustedDevice>) {
        val ordered = next.values.sortedWith(compareBy({ it.name.lowercase(Locale.ROOT) }, { it.deviceId }))
        val doc =
            buildJsonObject {
                put("version", STORE_VERSION)
                put("devices", buildJsonArray { ordered.forEach { add(encodeDeviceEntry(it)) } })
            }
        val content = (prettyJson.encodeToString(JsonObject.serializer(), doc) + "\n").toByteArray(Charsets.UTF_8)
        try {
            AtomicFile.writeAtomic(file, content)
        } catch (e: IOException) {
            throw TrustStoreError("không ghi được $file: ${e.message}", e)
        }
        store = LinkedHashMap(next)
    }

    private fun encodeDeviceEntry(d: TrustedDevice): JsonObject =
        buildJsonObject {
            put("device_id", d.deviceId)
            put("name", d.name)
            put("fingerprint", d.fingerprint)
            put("cert", d.certPem)
            put("paired_at", Receipts.formatUtcSeconds(d.pairedAt))
            d.lastAddress?.let { (ip, port) ->
                put(
                    "last_address",
                    buildJsonObject {
                        put("ip", ip)
                        put("port", port)
                    },
                )
            }
        }

    companion object {
        const val STORE_VERSION: Int = 1
        const val TRUSTED_FILE: String = "trusted.json"
        private const val BOM_LEN = 3
        private const val BOM_0 = 0xEF.toByte()
        private const val BOM_1 = 0xBB.toByte()
        private const val BOM_2 = 0xBF.toByte()

        @OptIn(ExperimentalSerializationApi::class)
        private val prettyJson: Json =
            Json {
                prettyPrint = true
                prettyPrintIndent = "  "
            }

        fun load(configDir: File): TrustStore {
            val file = File(configDir, TRUSTED_FILE)
            if (!file.exists()) {
                return TrustStore(file, emptyMap())
            }
            val raw =
                try {
                    file.readBytes()
                } catch (e: IOException) {
                    throw TrustStoreError("không đọc được $file: ${e.message}", e)
                }
            val text = decodeUtf8AllowBom(file, raw)
            val data =
                try {
                    prettyJson.parseToJsonElement(text)
                } catch (e: SerializationException) {
                    throw TrustStoreError("$file không phải JSON hợp lệ", e)
                } catch (e: IllegalArgumentException) {
                    throw TrustStoreError("$file không phải JSON hợp lệ", e)
                }
            return TrustStore(file, parseStore(file, data))
        }

        private fun parseStore(
            file: File,
            rootEl: JsonElement,
        ): Map<String, TrustedDevice> {
            val data =
                rootEl as? JsonObject
                    ?: throw TrustStoreError("$file: nội dung phải là một JSON object")
            val version =
                try {
                    MessageRules.requireIntInRange(
                        data["version"] ?: throw TrustStoreError("$file: thiếu trường version"),
                        "version",
                        1L,
                        Int.MAX_VALUE.toLong(),
                    )
                } catch (e: MessageError) {
                    throw TrustStoreError("$file: sai trường version", e)
                }
            if (version > STORE_VERSION) {
                throw TrustStoreError("$file: phiên bản $version mới hơn bản hỗ trợ ($STORE_VERSION)")
            }
            val entries =
                data["devices"] as? JsonArray
                    ?: throw TrustStoreError("$file: trường devices phải là danh sách")
            val devices = LinkedHashMap<String, TrustedDevice>()
            val fingerprints = HashSet<String>()
            entries.forEachIndexed { index, entry ->
                val device = parseDevice(file, index, entry)
                if (device.deviceId in devices) {
                    throw TrustStoreError("$file: mục $index trùng device_id ${device.deviceId}")
                }
                if (!fingerprints.add(device.fingerprint)) {
                    throw TrustStoreError("$file: mục $index trùng fingerprint")
                }
                devices[device.deviceId] = device
            }
            return devices
        }

        private fun parseDevice(
            file: File,
            index: Int,
            el: kotlinx.serialization.json.JsonElement,
        ): TrustedDevice {
            val obj = el as? JsonObject ?: throw TrustStoreError("$file: mục $index phải là JSON object")
            return try {
                val deviceId =
                    MessageRules.validateDeviceId(MessageRules.requireString(obj["device_id"]!!, "device_id"))
                val name = MessageRules.validateDeviceName(MessageRules.requireString(obj["name"]!!, "name"))
                val fp =
                    MessageRules.validateHex32(
                        MessageRules.requireString(obj["fingerprint"]!!, "fingerprint"),
                        "fingerprint",
                    )
                val certRaw = MessageRules.requireString(obj["cert"]!!, "cert")
                val peer = DeviceIdentity.peerCertFromPem(certRaw)
                if (peer.deviceId != deviceId || peer.fingerprint != fp) {
                    throw TrustStoreError("$file: mục $index có device_id/fingerprint không khớp chứng chỉ")
                }
                val pairedAt = Receipts.parseUtcSeconds(MessageRules.requireString(obj["paired_at"]!!, "paired_at"))
                val lastAddr = parseLastAddressOrNull(obj["last_address"])
                TrustedDevice(deviceId, name, fp, peer.pem, pairedAt, lastAddr)
            } catch (e: TrustStoreError) {
                throw e
            } catch (e: Exception) {
                throw TrustStoreError("$file: mục $index không hợp lệ (${e.message})", e)
            }
        }

        private fun parseLastAddressOrNull(el: kotlinx.serialization.json.JsonElement?): Pair<String, Int>? {
            val obj = el as? JsonObject ?: return null
            return try {
                val ip = MessageRules.requireString(obj["ip"] ?: return null, "ip")
                val port =
                    MessageRules.requireIntInRange(
                        obj["port"] ?: return null,
                        "port",
                        Links.MIN_PORT.toLong(),
                        Links.MAX_PORT.toLong(),
                    ).toInt()
                Links.checkEndpoint(ip, port)
            } catch (_: Exception) {
                null
            }
        }

        private fun decodeUtf8AllowBom(
            file: File,
            raw: ByteArray,
        ): String {
            val hasBom = raw.size >= BOM_LEN && raw[0] == BOM_0 && raw[1] == BOM_1 && raw[2] == BOM_2
            val offset = if (hasBom) BOM_LEN else 0
            return try {
                Charsets.UTF_8
                    .newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(raw, offset, raw.size - offset))
                    .toString()
            } catch (e: CharacterCodingException) {
                throw TrustStoreError("$file không phải JSON UTF-8 hợp lệ", e)
            }
        }

        private fun nameKey(name: String): String {
            val nfc = Normalizer.normalize(name.trim(), Normalizer.Form.NFC)
            return Normalizer.normalize(nfc.lowercase(Locale.ROOT), Normalizer.Form.NFC)
        }
    }
}
