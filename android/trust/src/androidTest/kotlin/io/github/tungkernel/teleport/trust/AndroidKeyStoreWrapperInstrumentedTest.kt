package io.github.tungkernel.teleport.trust

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith
import java.security.GeneralSecurityException
import java.security.KeyStore

@RunWith(AndroidJUnit4::class)
class AndroidKeyStoreWrapperInstrumentedTest {
    @Test
    fun wrapUnwrapRoundtripAndTamperRejectionOnRealKeystore() {
        val alias = TEST_ALIAS
        val wrapper = AndroidKeyStoreWrapper(alias)
        val secret = "zcl-teleport-p256-private-key-sample".encodeToByteArray()
        try {
            val wrapped = wrapper.wrap(secret)
            assertFalse(wrapped.contentEquals(secret))
            val unwrapped = wrapper.unwrap(wrapped)
            assertArrayEquals(secret, unwrapped)

            val tampered = wrapped.copyOf()
            tampered[tampered.lastIndex] = (tampered.last().toInt() xor BYTE_MASK).toByte()
            assertThrows(GeneralSecurityException::class.java) {
                wrapper.unwrap(tampered)
            }
        } finally {
            runCatching {
                val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
                if (ks.containsAlias(alias)) {
                    ks.deleteEntry(alias)
                }
            }
        }
    }

    companion object {
        private const val TEST_ALIAS = "teleport_test_wrap_key"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val BYTE_MASK = 0xFF
    }
}
