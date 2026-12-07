package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.trust.TrustModuleMarker

/** Điểm đánh dấu khung module `:net` cho giai đoạn G0. */
object NetModuleMarker {
    const val DEFAULT_PORT: Int = ProtocolConstants.DEFAULT_PORT
    const val TRUST_PREFIX: String = TrustModuleMarker.CERTIFICATE_CN_PREFIX
}
