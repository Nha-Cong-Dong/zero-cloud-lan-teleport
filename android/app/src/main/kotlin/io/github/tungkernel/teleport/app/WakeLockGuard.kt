package io.github.tungkernel.teleport.app

import android.content.Context
import android.net.wifi.WifiManager
import android.os.PowerManager

/** Bộ giữ khóa Wi-Fi hiệu năng thấp độ trễ & khóa CPU khi có phiên truyền đang chạy. */
interface TransferWakeGuard {
    fun acquire()

    fun release()
}

/** Bản không giữ khóa hệ thống (dùng trong kiểm thử JVM). */
object NoOpWakeGuard : TransferWakeGuard {
    override fun acquire() = Unit

    override fun release() = Unit
}

/**
 * Quản lý đếm tham chiếu cho `WifiLock(WIFI_MODE_FULL_LOW_LATENCY)` và `PARTIAL_WAKE_LOCK`.
 *
 * Chỉ giữ khóa khi số lượt truyền đang chạy > 0 và luôn nhả hết trong khối `finally`.
 */
class AndroidTransferWakeGuard(
    context: Context,
) : TransferWakeGuard {
    private val appContext = context.applicationContext
    private val wifiManager = appContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
    private val powerManager = appContext.getSystemService(Context.POWER_SERVICE) as PowerManager
    private val lock = Any()

    private var activeCount: Int = 0
    private var wifiLock: WifiManager.WifiLock? = null
    private var wakeLock: PowerManager.WakeLock? = null

    override fun acquire() {
        synchronized(lock) {
            if (activeCount == 0) {
                val wl =
                    wifiManager.createWifiLock(
                        WifiManager.WIFI_MODE_FULL_LOW_LATENCY,
                        WIFI_LOCK_TAG,
                    ).apply {
                        setReferenceCounted(false)
                        acquire()
                    }
                val pl =
                    try {
                        powerManager.newWakeLock(
                            PowerManager.PARTIAL_WAKE_LOCK,
                            WAKE_LOCK_TAG,
                        ).apply {
                            setReferenceCounted(false)
                            acquire(MAX_HOLD_MS)
                        }
                    } catch (e: Throwable) {
                        runCatching {
                            if (wl.isHeld) {
                                wl.release()
                            }
                        }
                        throw e
                    }
                wifiLock = wl
                wakeLock = pl
            }
            activeCount += 1
        }
    }

    override fun release() {
        synchronized(lock) {
            if (activeCount <= 0) {
                return
            }
            activeCount -= 1
            if (activeCount == 0) {
                runCatching {
                    val wl = wifiLock
                    wifiLock = null
                    if (wl != null && wl.isHeld) {
                        wl.release()
                    }
                }
                runCatching {
                    val pl = wakeLock
                    wakeLock = null
                    if (pl != null && pl.isHeld) {
                        pl.release()
                    }
                }
            }
        }
    }

    companion object {
        private const val WIFI_LOCK_TAG = "zcl-teleport:wifi"
        private const val WAKE_LOCK_TAG = "zcl-teleport:cpu"
        private const val MAX_HOLD_MS = 6L * 60L * 60L * 1000L
    }
}
