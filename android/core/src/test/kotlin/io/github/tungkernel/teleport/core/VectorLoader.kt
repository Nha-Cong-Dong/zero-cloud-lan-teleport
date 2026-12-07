package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import java.io.File

internal object VectorLoader {
    fun loadObject(fileName: String): JsonObject {
        val dir =
            requireNotNull(System.getProperty("teleport.vectorsDir")) {
                "Thiếu system property teleport.vectorsDir"
            }
        val file = File(dir, fileName)
        return Json.parseToJsonElement(file.readText(Charsets.UTF_8)).jsonObject
    }

    fun JsonObject.array(key: String): JsonArray =
        this[key] as? JsonArray ?: error("Thiếu mảng '$key'")
}
