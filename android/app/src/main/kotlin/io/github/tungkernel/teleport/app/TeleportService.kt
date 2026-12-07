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
        ensureChannel(CHANNEL_NAME_VI)
    }

    override fun onStartCommand(
        intent: Intent?,
        flags: Int,
        startId: Int,
    ): Int {
        val strings = resolveServiceStrings(intent?.getStringExtra(EXTRA_LANGUAGE))
        ensureChannel(strings.channelName)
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
        val detail = intent?.getStringExtra(EXTRA_DETAIL) ?: strings.defaultDetail
        val progress = intent?.getIntExtra(EXTRA_PROGRESS, INDETERMINATE_PROGRESS) ?: INDETERMINATE_PROGRESS
        val transferId = intent?.getStringExtra(EXTRA_TRANSFER_ID)
        val notification = buildNotification(title, detail, progress, transferId, strings.cancelLabel)
        try {
            startForegroundCompat(notification)
        } catch (_: SecurityException) {
            stopSelf()
        } catch (_: IllegalStateException) {
            stopSelf()
        }
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onTimeout(
        startId: Int,
        fgsType: Int,
    ) {
        timeoutHandler?.invoke()
        if (baseContext != null) {
            stopForegroundCompat()
            stopSelf(startId)
        }
    }

    override fun onDestroy() {
        stopForegroundCompat()
        super.onDestroy()
    }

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

    private fun ensureChannel(channelName: String) {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel =
            NotificationChannel(
                CHANNEL_ID,
                channelName,
                NotificationManager.IMPORTANCE_LOW,
            )
        nm.createNotificationChannel(channel)
    }

    private fun buildNotification(
        title: String,
        detail: String,
        progress: Int,
        transferId: String?,
        cancelLabel: String,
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
        } else if (progress == INDETERMINATE_PROGRESS) {
            builder.setProgress(MAX_PROGRESS, 0, true)
        }
        val launchIntent = packageManager.getLaunchIntentForPackage(packageName)
        if (launchIntent != null) {
            val launchPending =
                PendingIntent.getActivity(
                    this,
                    REQUEST_CODE_OPEN,
                    launchIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
            builder.setContentIntent(launchPending)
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
            builder.addAction(0, cancelLabel, pending)
        }
        return builder.build()
    }

    private data class ServiceStrings(
        val channelName: String,
        val defaultDetail: String,
        val listeningDetail: String,
        val cancelLabel: String,
    )

    companion object {
        const val CHANNEL_ID: String = "zcl_teleport_transfer"
        const val ACTION_UPDATE: String = "io.github.tungkernel.teleport.action.UPDATE"
        const val ACTION_CANCEL_TRANSFER: String = "io.github.tungkernel.teleport.action.CANCEL"
        const val ACTION_STOP: String = "io.github.tungkernel.teleport.action.STOP"
        const val EXTRA_TITLE: String = "extra_title"
        const val EXTRA_DETAIL: String = "extra_detail"
        const val EXTRA_PROGRESS: String = "extra_progress"
        const val EXTRA_TRANSFER_ID: String = "extra_transfer_id"
        const val EXTRA_LANGUAGE: String = "extra_language"
        const val NO_PROGRESS: Int = -2

        private const val NOTIFICATION_ID = 47474
        private const val REQUEST_CODE_CANCEL = 47475
        private const val REQUEST_CODE_OPEN = 47476
        private const val MAX_PROGRESS = 100
        private const val INDETERMINATE_PROGRESS = -1
        private const val DEFAULT_TITLE = "ZCL Teleport"
        private const val CHANNEL_NAME_VI = "Truyền tệp ZCL Teleport"
        private const val DEFAULT_DETAIL_VI = "Đang truyền tệp trong mạng LAN"
        private const val LISTENING_DETAIL_VI = "Đang lắng nghe trong mạng LAN"
        private const val ACTION_LABEL_CANCEL_VI = "Hủy"
        private const val CHANNEL_NAME_EN = "ZCL Teleport File Transfer"
        private const val DEFAULT_DETAIL_EN = "Transferring files over LAN"
        private const val LISTENING_DETAIL_EN = "Listening on LAN"
        private const val ACTION_LABEL_CANCEL_EN = "Cancel"

        private fun resolveServiceStrings(language: String?): ServiceStrings =
            if (language == AppSettings.LANG_EN) {
                ServiceStrings(
                    channelName = CHANNEL_NAME_EN,
                    defaultDetail = DEFAULT_DETAIL_EN,
                    listeningDetail = LISTENING_DETAIL_EN,
                    cancelLabel = ACTION_LABEL_CANCEL_EN,
                )
            } else {
                ServiceStrings(
                    channelName = CHANNEL_NAME_VI,
                    defaultDetail = DEFAULT_DETAIL_VI,
                    listeningDetail = LISTENING_DETAIL_VI,
                    cancelLabel = ACTION_LABEL_CANCEL_VI,
                )
            }

        @Volatile
        var cancelHandler: ((String) -> Unit)? = null

        @Volatile
        var timeoutHandler: (() -> Unit)? = null

        fun startOrUpdate(
            context: Context,
            title: String,
            detail: String,
            progressPercent: Int,
            transferId: String? = null,
            language: String = AppSettings.LANG_VI,
        ) {
            val intent =
                Intent(context, TeleportService::class.java).apply {
                    action = ACTION_UPDATE
                    putExtra(EXTRA_TITLE, title)
                    putExtra(EXTRA_DETAIL, detail)
                    putExtra(EXTRA_PROGRESS, progressPercent)
                    putExtra(EXTRA_LANGUAGE, language)
                    if (transferId != null) {
                        putExtra(EXTRA_TRANSFER_ID, transferId)
                    }
                }
            context.startForegroundService(intent)
        }

        fun startListening(
            context: Context,
            language: String = AppSettings.LANG_VI,
        ) {
            val strings = resolveServiceStrings(language)
            startOrUpdate(
                context = context,
                title = DEFAULT_TITLE,
                detail = strings.listeningDetail,
                progressPercent = NO_PROGRESS,
                transferId = null,
                language = language,
            )
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, TeleportService::class.java))
        }
    }
}
