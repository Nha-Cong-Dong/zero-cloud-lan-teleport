package io.github.tungkernel.teleport.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat

/**
 * Foreground Service loại `dataSync` chạy khi đang truyền nhận tệp hoặc chờ nhận.
 *
 * Tự dừng gọn ngay khi không còn lượt truyền hoạt động để tuân thủ hạn mức Android 14–15.
 */
class TeleportService : Service() {
    override fun onCreate() {
        super.onCreate()
        ensureChannel()
    }

    override fun onStartCommand(
        intent: Intent?,
        flags: Int,
        startId: Int,
    ): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopForegroundCompat()
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_CANCEL_TRANSFER -> {
                val transferId = intent.getStringExtra(EXTRA_TRANSFER_ID)
                if (!transferId.isNullOrBlank()) {
                    cancelHandler?.invoke(transferId)
                }
            }
        }
        val title = intent?.getStringExtra(EXTRA_TITLE) ?: DEFAULT_TITLE
        val detail = intent?.getStringExtra(EXTRA_DETAIL) ?: DEFAULT_DETAIL
        val progress = intent?.getIntExtra(EXTRA_PROGRESS, INDETERMINATE_PROGRESS) ?: INDETERMINATE_PROGRESS
        val transferId = intent?.getStringExtra(EXTRA_TRANSFER_ID)
        val notification = buildNotification(title, detail, progress, transferId)
        startForegroundCompat(notification)
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun startForegroundCompat(notification: Notification) {
        val serviceType =
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
            } else {
                0
            }
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, serviceType)
    }

    private fun stopForegroundCompat() {
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
    }

    private fun ensureChannel() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (nm.getNotificationChannel(CHANNEL_ID) != null) {
            return
        }
        val channel =
            NotificationChannel(
                CHANNEL_ID,
                CHANNEL_NAME,
                NotificationManager.IMPORTANCE_LOW,
            )
        nm.createNotificationChannel(channel)
    }

    private fun buildNotification(
        title: String,
        detail: String,
        progress: Int,
        transferId: String?,
    ): Notification {
        val builder =
            NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.stat_sys_download)
                .setContentTitle(title)
                .setContentText(detail)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
        if (progress in 0..MAX_PROGRESS) {
            builder.setProgress(MAX_PROGRESS, progress, false)
        } else {
            builder.setProgress(MAX_PROGRESS, 0, true)
        }
        if (!transferId.isNullOrBlank()) {
            val cancelIntent =
                Intent(this, TeleportService::class.java).apply {
                    action = ACTION_CANCEL_TRANSFER
                    putExtra(EXTRA_TRANSFER_ID, transferId)
                }
            val pending =
                PendingIntent.getService(
                    this,
                    REQUEST_CODE_CANCEL,
                    cancelIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
            builder.addAction(0, ACTION_LABEL_CANCEL, pending)
        }
        return builder.build()
    }

    companion object {
        const val CHANNEL_ID: String = "zcl_teleport_transfer"
        const val ACTION_UPDATE: String = "io.github.tungkernel.teleport.action.UPDATE"
        const val ACTION_CANCEL_TRANSFER: String = "io.github.tungkernel.teleport.action.CANCEL"
        const val ACTION_STOP: String = "io.github.tungkernel.teleport.action.STOP"
        const val EXTRA_TITLE: String = "extra_title"
        const val EXTRA_DETAIL: String = "extra_detail"
        const val EXTRA_PROGRESS: String = "extra_progress"
        const val EXTRA_TRANSFER_ID: String = "extra_transfer_id"

        private const val NOTIFICATION_ID = 47474
        private const val REQUEST_CODE_CANCEL = 47475
        private const val MAX_PROGRESS = 100
        private const val INDETERMINATE_PROGRESS = -1
        private const val CHANNEL_NAME = "Truyền tệp ZCL Teleport"
        private const val DEFAULT_TITLE = "ZCL Teleport"
        private const val DEFAULT_DETAIL = "Đang truyền tệp trong mạng LAN"
        private const val ACTION_LABEL_CANCEL = "Hủy"

        @Volatile
        var cancelHandler: ((String) -> Unit)? = null

        fun startOrUpdate(
            context: Context,
            title: String,
            detail: String,
            progressPercent: Int,
            transferId: String? = null,
        ) {
            val intent =
                Intent(context, TeleportService::class.java).apply {
                    action = ACTION_UPDATE
                    putExtra(EXTRA_TITLE, title)
                    putExtra(EXTRA_DETAIL, detail)
                    putExtra(EXTRA_PROGRESS, progressPercent)
                    if (transferId != null) {
                        putExtra(EXTRA_TRANSFER_ID, transferId)
                    }
                }
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            val intent =
                Intent(context, TeleportService::class.java).apply {
                    action = ACTION_STOP
                }
            context.startService(intent)
        }
    }
}
