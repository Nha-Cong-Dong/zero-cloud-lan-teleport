package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows

class MessagesVectorTest {
    @Test
    fun validMessagesParseEncodeAndCheckKindByteForByte() {
        val root = VectorLoader.loadObject("messages.json")
        assertEquals(root["protocol_version"]!!.jsonPrimitive.int, MessageRules.PROTOCOL_VERSION)
        for (item in root.array("valid")) {
            val case = item.jsonObject
            val dict = case["dict"]!!.jsonObject
            val msg = Messages.parseMessage(dict)
            assertEquals(case["type"]!!.jsonPrimitive.content, msg.type)
            assertEquals(case["wire_hex"]!!.jsonPrimitive.content, Messages.encodeWire(msg).toHexLower())
            val roundTrip = Messages.parseMessage(Messages.toJsonObject(msg))
            assertEquals(msg, roundTrip)
            verifyConnectionKind(case, msg)
        }
    }

    @Test
    fun invalidMessagesThrowExpectedException() {
        val root = VectorLoader.loadObject("messages.json")
        for (item in root.array("invalid")) {
            val bad = item.jsonObject
            val dict = bad["dict"]!!.jsonObject
            val errType = bad["error"]!!.jsonPrimitive.content
            if (errType == "UnknownMessageType") {
                assertThrows<UnknownMessageType> { Messages.parseMessage(dict) }
            } else {
                assertThrows<MessageError> { Messages.parseMessage(dict) }
            }
        }
    }

    @Test
    fun wrongConnectionKindThrows() {
        val root = VectorLoader.loadObject("messages.json")
        for (item in root.array("wrong_connection_kind")) {
            val wk = item.jsonObject
            val msg = Messages.parseMessage(wk["dict"]!!.jsonObject)
            assertThrows<WrongConnectionKind> {
                if (wk.containsKey("has_client_cert")) {
                    Messages.openingKind(msg, hasClientCert = wk["has_client_cert"]!!.jsonPrimitive.boolean)
                } else {
                    val kind = wireConnectionKind(wk["connection_kind"]!!.jsonPrimitive.content)
                    Messages.checkMessageKind(kind, msg)
                }
            }
        }
    }

    private fun verifyConnectionKind(
        case: kotlinx.serialization.json.JsonObject,
        msg: WireMessage,
    ) {
        val kindStr = case["connection_kind"]?.jsonPrimitive?.content ?: return
        if (kindStr == "opening") {
            Messages.openingKind(msg, hasClientCert = case["has_client_cert"]!!.jsonPrimitive.boolean)
        } else {
            Messages.checkMessageKind(wireConnectionKind(kindStr), msg)
        }
    }

    private fun wireConnectionKind(wire: String): ConnectionKind =
        ConnectionKind.entries.first { it.wire == wire }
}
