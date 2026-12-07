package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.net.NetModuleMarker

/** Điểm đánh dấu khung module `:app` cho giai đoạn G0. */
object AppModuleMarker {
    const val PROTOCOL_VERSION: Int = ProtocolConstants.PROTOCOL_VERSION
    const val DEFAULT_PORT: Int = NetModuleMarker.DEFAULT_PORT
    const val OS_NAME: String = ProtocolConstants.OS_NAME
}
