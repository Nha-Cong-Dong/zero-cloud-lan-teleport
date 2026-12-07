package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows

class DiscoveryVectorTest {
    @Test
    fun discoveryTxtAndAddressFilterMatchVector() {
        val root = VectorLoader.loadObject("discovery_txt.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["MAX_ADDRESSES"]!!.jsonPrimitive.int, Discovery.MAX_ADDRESSES)
        assertEquals(c["PROTOCOL_VERSION"]!!.jsonPrimitive.int, MessageRules.PROTOCOL_VERSION)
        assertEquals(c["TXT_NAME_MAX_BYTES"]!!.jsonPrimitive.int, Discovery.TXT_NAME_MAX_BYTES)

        for (item in root.array("truncate_txt_name")) {
            val t = item.jsonObject
            assertEquals(
                t["expected"]!!.jsonPrimitive.content,
                Discovery.truncateTxtName(t["input"]!!.jsonPrimitive.content),
            )
        }
        for (item in root.array("build_txt")) {
            val b = item.jsonObject
            val actual =
                Discovery.buildTxt(
                    deviceId = b["device_id"]!!.jsonPrimitive.content,
                    name = b["name"]!!.jsonPrimitive.content,
                    os = b["os"]!!.jsonPrimitive.content,
                    stealth = b["stealth"]!!.jsonPrimitive.boolean,
                )
            val expected = b["txt"]!!.jsonObject.mapValues { (_, v) -> v.jsonPrimitive.content }
            assertEquals(expected, actual)
        }
        for (item in root.array("filter_addresses")) {
            val f = item.jsonObject
            val input = f.array("input").map { it.jsonPrimitive.content }
            val expected = f.array("expected").map { it.jsonPrimitive.content }
            assertEquals(expected, Discovery.filterAddresses(input, lanOnly = f["lan_only"]!!.jsonPrimitive.boolean))
        }
    }

    @Test
    fun parseServiceValidAndInvalidMatchVector() {
        val root = VectorLoader.loadObject("discovery_txt.json")
        for (item in root.array("parse_service_valid")) {
            val svc = item.jsonObject
            val txtMap =
                svc["txt"]!!.jsonObject.mapValues { (_, v) ->
                    v.jsonPrimitive.content.toByteArray(Charsets.UTF_8)
                }
            val parsed =
                Discovery.parseService(
                    ResolvedService(
                        name = svc["service_name"]!!.jsonPrimitive.content,
                        txt = txtMap,
                        port = svc["port"]!!.jsonPrimitive.int,
                        addresses = svc.array("addresses").map { it.jsonPrimitive.content },
                    ),
                )
            val exp = svc["expected"]!!.jsonObject
            assertEquals(exp["device_id"]!!.jsonPrimitive.content, parsed.deviceId)
            assertEquals(exp["name"]!!.jsonPrimitive.content, parsed.name)
            assertEquals(exp["os"]!!.jsonPrimitive.content, parsed.os)
            assertEquals(exp["proto"]!!.jsonPrimitive.long, parsed.proto)
            assertEquals(exp["port"]!!.jsonPrimitive.int, parsed.port)
            assertEquals(exp.array("addresses").map { it.jsonPrimitive.content }, parsed.addresses)
        }
        for (item in root.array("parse_service_invalid")) {
            val bad = item.jsonObject
            val txtMap =
                bad["txt"]!!.jsonObject.mapValues { (_, v) ->
                    if (v is JsonNull) null else v.jsonPrimitive.content.toByteArray(Charsets.UTF_8)
                }
            assertThrows<DiscoveryRecordError> {
                Discovery.parseService(
                    ResolvedService(
                        name = bad["service_name"]!!.jsonPrimitive.content,
                        txt = txtMap,
                        port = bad["port"]!!.jsonPrimitive.int,
                        addresses = bad.array("addresses").map { it.jsonPrimitive.content },
                    ),
                )
            }
        }
    }
}
