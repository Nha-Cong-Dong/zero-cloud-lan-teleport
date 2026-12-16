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
 * Foreground Service loại `specialUse` giữ ứng dụng sẵn sàng nhận/ghép đôi khi thu nhỏ
 * trong Ứng dụng gần đây và hoàn tất lượt truyền đang dở khi người dùng vuốt tắt.
 */
class TeleportService : Service() {
    @Volatile
    private var lastLanguage: String = AppSettings.LANG_VI

    override fun onCreate() {
        super.onCreate()
        ensureTransferChannel(CHANNEL_NAME_VI)
        ensureListeningChannel(LISTENING_CHANNEL_NAME_VI)
    }

    override fun onStartCommand(
        intent: Intent?,
        flags: Int,
        startId: Int,
    ): Int {
        val lang = intent?.getStringExtra(EXTRA_LANGUAGE) ?: lastLanguage
        lastLanguage = lang
        val strings = resolveServiceStrings(lang)
        ensureTransferChannel(strings.channelName)
        ensureListeningChannel(strings.listeningChannelName)
        if (handleActionIntent(intent)) {
            return START_NOT_STICKY
        }
        dismissTimeoutNotification()
        val title = intent?.getStringExtra(EXTRA_TITLE) ?: DEFAULT_TITLE
        val detail = intent?.getStringExtra(EXTRA_DETAIL) ?: strings.defaultDetail
        val progress = intent?.getIntExtra(EXTRA_PROGRESS, INDETERMINATE_PROGRESS) ?: INDETERMINATE_PROGRESS
        val transferId = intent?.getStringExtra(EXTRA_TRANSFER_ID)
        val isSilentListening = progress == NO_PROGRESS && transferId.isNullOrBlank()
        val notification =
            buildNotification(title, detail, progress, transferId, strings.cancelLabel, isSilentListening)
        try {
            startForegroundCompat(notification)
            isRunningForeground = true
            if (stopRequested) {
                stopForegroundCompat()
                stopSelf()
            }
        } catch (_: SecurityException) {
            isRunningForeground = false
            stopSelf()
        } catch (_: IllegalStateException) {
            isRunningForeground = false
            stopSelf()
        }
        return START_NOT_STICKY
    }

    private fun handleActionIntent(intent: Intent?): Boolean {
        when (intent?.action) {
            ACTION_STOP -> {
                stopForegroundCompat()
                stopSelf()
            }
            ACTION_CANCEL_TRANSFER -> {
                intent.getStringExtra(EXTRA_TRANSFER_ID)?.takeIf { it.isNotBlank() }?.let { cancelHandler?.invoke(it) }
            }
            ACTION_ACCEPT_TRANSFER -> {
                intent.getStringExtra(EXTRA_TRANSFER_ID)?.takeIf { it.isNotBlank() }?.let {
                    cancelOfferNotification(this, it)
                    acceptHandler?.invoke(it)
                }
            }
            ACTION_REJECT_TRANSFER -> {
                intent.getStringExtra(EXTRA_TRANSFER_ID)?.takeIf { it.isNotBlank() }?.let {
                    cancelOfferNotification(this, it)
                    rejectHandler?.invoke(it)
                }
            }
            else -> return false
        }
        return true
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onTaskRemoved(rootIntent: Intent?) {
        val handler = taskRemovedHandler
        if (handler != null) {
            handler.invoke()
            return
        }
        val hasContext = runCatching { baseContext != null }.getOrDefault(false)
        if (hasContext) {
            stopForegroundCompat()
            stopSelf()
        }
    }

    override fun onTimeout(
        startId: Int,
        fgsType: Int,
    ) {
        timeoutHandler?.invoke()
        val hasContext = runCatching { baseContext != null }.getOrDefault(false)
        if (hasContext) {
            stopForegroundCompat()
            postTimeoutNotification(resolveServiceStrings(lastLanguage))
            stopSelf(startId)
        }
    }

    override fun onDestroy() {
        stopForegroundCompat()
        super.onDestroy()
    }

    private fun startForegroundCompat(notification: Notification) {
        val serviceType =
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            } else {
                0
            }
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, serviceType)
    }

    private fun stopForegroundCompat() {
        isRunningForeground = false
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
    }

    private fun ensureTransferChannel(channelName: String) {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel =
            NotificationChannel(
                CHANNEL_ID,
                channelName,
                NotificationManager.IMPORTANCE_LOW,
            )
        nm.createNotificationChannel(channel)
    }

    private fun ensureListeningChannel(channelName: String) {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel =
            NotificationChannel(
                LISTENING_CHANNEL_ID,
                channelName,
                NotificationManager.IMPORTANCE_MIN,
            ).apply {
                setShowBadge(false)
                enableLights(false)
                enableVibration(false)
            }
        nm.createNotificationChannel(channel)
    }

    private fun buildNotification(
        title: String,
        detail: String,
        progress: Int,
        transferId: String?,
        cancelLabel: String,
        silentListening: Boolean,
    ): Notification {
        val channelId = if (silentListening) LISTENING_CHANNEL_ID else CHANNEL_ID
        val builder =
            NotificationCompat.Builder(this, channelId)
                .setSmallIcon(R.drawable.ic_stat_teleport)
                .setContentTitle(title)
                .setContentText(detail)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setSilent(true)
        if (silentListening) {
            builder
                .setPriority(NotificationCompat.PRIORITY_MIN)
                .setShowWhen(false)
                .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_DEFERRED)
        }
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

    private fun postTimeoutNotification(strings: ServiceStrings) {
        runCatching {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val builder =
                NotificationCompat.Builder(this, CHANNEL_ID)
                    .setSmallIcon(R.drawable.ic_stat_teleport)
                    .setContentTitle(strings.timeoutTitle)
                    .setContentText(strings.timeoutDetail)
                    .setStyle(NotificationCompat.BigTextStyle().bigText(strings.timeoutDetail))
                    .setOngoing(false)
                    .setAutoCancel(true)
            val launchIntent = packageManager?.getLaunchIntentForPackage(packageName)
            if (launchIntent != null) {
                val launchPending =
                    PendingIntent.getActivity(
                        this,
                        REQUEST_CODE_TIMEOUT_OPEN,
                        launchIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                    )
                builder.setContentIntent(launchPending)
            }
            nm.notify(TIMEOUT_NOTIFICATION_ID, builder.build())
        }
    }

    private fun dismissTimeoutNotification() {
        runCatching {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.cancel(TIMEOUT_NOTIFICATION_ID)
        }
    }

    private data class ServiceStrings(
        val channelName: String,
        val listeningChannelName: String,
        val defaultDetail: String,
        val listeningDetail: String,
        val cancelLabel: String,
        val timeoutTitle: String,
        val timeoutDetail: String,
    )

    companion object {
        const val CHANNEL_ID: String = "zcl_teleport_transfer"
        const val LISTENING_CHANNEL_ID: String = "zcl_teleport_listening"
        const val ALERT_CHANNEL_ID: String = "zcl_teleport_alerts"
        const val ACTION_UPDATE: String = "io.github.tungkernel.teleport.action.UPDATE"
        const val ACTION_CANCEL_TRANSFER: String = "io.github.tungkernel.teleport.action.CANCEL"
        const val ACTION_ACCEPT_TRANSFER: String = "io.github.tungkernel.teleport.action.ACCEPT"
        const val ACTION_REJECT_TRANSFER: String = "io.github.tungkernel.teleport.action.REJECT"
        const val ACTION_STOP: String = "io.github.tungkernel.teleport.action.STOP"
        const val EXTRA_TITLE: String = "extra_title"
        const val EXTRA_DETAIL: String = "extra_detail"
        const val EXTRA_PROGRESS: String = "extra_progress"
        const val EXTRA_TRANSFER_ID: String = "extra_transfer_id"
        const val EXTRA_OPEN_PEER_ID: String = "extra_open_peer_id"
        const val EXTRA_LANGUAGE: String = "extra_language"
        const val NO_PROGRESS: Int = -2

        private const val NOTIFICATION_ID = 47474
        private const val REQUEST_CODE_CANCEL = 47475
        private const val REQUEST_CODE_OPEN = 47476
        private const val TIMEOUT_NOTIFICATION_ID = 47477
        private const val REQUEST_CODE_TIMEOUT_OPEN = 47478
        private const val OFFER_NOTIFY_BASE = 48000
        private const val CHAT_NOTIFY_BASE = 49000
        private const val PAIRING_NOTIFY_ID = 47480
        private const val DONE_NOTIFY_BASE = 50000
        private const val NOTIFY_BUCKET_MOD = 500
        private const val MAX_PROGRESS = 100
        private const val INDETERMINATE_PROGRESS = -1
        private const val DEFAULT_TITLE = "ZCL Teleport"
        private const val CHANNEL_NAME_VI = "Truyền file ZCL Teleport"
        private const val LISTENING_CHANNEL_NAME_VI = "Trực tuyến trong mạng LAN"
        private const val ALERT_CHANNEL_NAME_VI = "Tin nhắn và lời mời nhận file"
        private const val DEFAULT_DETAIL_VI = "Đang truyền file trong mạng LAN"
        private const val LISTENING_DETAIL_VI = "Đang sẵn sàng trong mạng LAN"
        private const val ACTION_LABEL_CANCEL_VI = "Hủy"
        private const val TIMEOUT_TITLE_VI = "Đã tạm dừng lắng nghe nền"
        private const val TIMEOUT_DETAIL_VI =
            "Hệ thống tạm dừng do hết hạn mức chạy nền. Mở ứng dụng để bật lại khi cần."
        private const val CHANNEL_NAME_EN = "ZCL Teleport File Transfer"
        private const val LISTENING_CHANNEL_NAME_EN = "LAN background presence"
        private const val ALERT_CHANNEL_NAME_EN = "Messages and file offers"
        private const val DEFAULT_DETAIL_EN = "Transferring files over LAN"
        private const val LISTENING_DETAIL_EN = "Ready on local network"
        private const val ACTION_LABEL_CANCEL_EN = "Cancel"
        private const val TIMEOUT_TITLE_EN = "Background listening paused"
        private const val TIMEOUT_DETAIL_EN =
            "Paused due to Android background limits. Open the app to turn it back on."

        private fun resolveServiceStrings(language: String?): ServiceStrings =
            if (AppSettings.resolvedLanguage(language) == AppSettings.LANG_EN) {
                ServiceStrings(
                    channelName = CHANNEL_NAME_EN,
                    listeningChannelName = LISTENING_CHANNEL_NAME_EN,
                    defaultDetail = DEFAULT_DETAIL_EN,
                    listeningDetail = LISTENING_DETAIL_EN,
                    cancelLabel = ACTION_LABEL_CANCEL_EN,
                    timeoutTitle = TIMEOUT_TITLE_EN,
                    timeoutDetail = TIMEOUT_DETAIL_EN,
                )
            } else {
                ServiceStrings(
                    channelName = CHANNEL_NAME_VI,
                    listeningChannelName = LISTENING_CHANNEL_NAME_VI,
                    defaultDetail = DEFAULT_DETAIL_VI,
                    listeningDetail = LISTENING_DETAIL_VI,
                    cancelLabel = ACTION_LABEL_CANCEL_VI,
                    timeoutTitle = TIMEOUT_TITLE_VI,
                    timeoutDetail = TIMEOUT_DETAIL_VI,
                )
            }

        @Volatile
        var cancelHandler: ((String) -> Unit)? = null

        @Volatile
        var acceptHandler: ((String) -> Unit)? = null

        @Volatile
        var rejectHandler: ((String) -> Unit)? = null

        @Volatile
        var timeoutHandler: (() -> Unit)? = null

        @Volatile
        var taskRemovedHandler: (() -> Unit)? = null

        @Volatile
        private var isRunningForeground: Boolean = false

        @Volatile
        private var stopRequested: Boolean = false

        private fun ensureAlertChannel(
            context: Context,
            language: String,
        ): NotificationManager {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val name =
                if (AppSettings.resolvedLanguage(language) == AppSettings.LANG_EN) {
                    ALERT_CHANNEL_NAME_EN
                } else {
                    ALERT_CHANNEL_NAME_VI
                }
            val channel = NotificationChannel(ALERT_CHANNEL_ID, name, NotificationManager.IMPORTANCE_HIGH)
            nm.createNotificationChannel(channel)
            return nm
        }

        private fun openPeerPendingIntent(
            context: Context,
            peerDeviceId: String?,
            requestCode: Int,
        ): PendingIntent? {
            val launch = context.packageManager?.getLaunchIntentForPackage(context.packageName) ?: return null
            if (!peerDeviceId.isNullOrBlank()) {
                launch.putExtra(EXTRA_OPEN_PEER_ID, peerDeviceId)
            }
            launch.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            return PendingIntent.getActivity(
                context,
                requestCode,
                launch,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        }

        private fun offerNotificationId(transferId: String): Int =
            OFFER_NOTIFY_BASE + (transferId.hashCode() and Int.MAX_VALUE) % NOTIFY_BUCKET_MOD

        private fun chatNotificationId(peerDeviceId: String): Int =
            CHAT_NOTIFY_BASE + (peerDeviceId.hashCode() and Int.MAX_VALUE) % NOTIFY_BUCKET_MOD

        private fun doneNotificationId(transferId: String): Int =
            DONE_NOTIFY_BASE + (transferId.hashCode() and Int.MAX_VALUE) % NOTIFY_BUCKET_MOD

        fun notifyIncomingOffer(
            context: Context,
            transferId: String,
            peerDeviceId: String,
            title: String,
            summary: String,
            acceptLabel: String,
            rejectLabel: String,
            language: String = AppSettings.LANG_VI,
        ) {
            runCatching {
                val nm = ensureAlertChannel(context, language)
                val id = offerNotificationId(transferId)
                val acceptIntent =
                    Intent(context, TeleportService::class.java).apply {
                        action = ACTION_ACCEPT_TRANSFER
                        putExtra(EXTRA_TRANSFER_ID, transferId)
                        putExtra(EXTRA_LANGUAGE, language)
                    }
                val rejectIntent =
                    Intent(context, TeleportService::class.java).apply {
                        action = ACTION_REJECT_TRANSFER
                        putExtra(EXTRA_TRANSFER_ID, transferId)
                        putExtra(EXTRA_LANGUAGE, language)
                    }
                val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                val acceptPi = PendingIntent.getService(context, id * 2, acceptIntent, flags)
                val rejectPi = PendingIntent.getService(context, id * 2 + 1, rejectIntent, flags)
                val builder =
                    NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
                        .setSmallIcon(R.drawable.ic_stat_teleport)
                        .setContentTitle(title)
                        .setContentText(summary)
                        .setStyle(NotificationCompat.BigTextStyle().bigText(summary))
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                        .addAction(0, rejectLabel, rejectPi)
                        .addAction(0, acceptLabel, acceptPi)
                openPeerPendingIntent(context, peerDeviceId, id)?.let(builder::setContentIntent)
                nm.notify(id, builder.build())
            }
        }

        fun cancelOfferNotification(
            context: Context,
            transferId: String,
        ) {
            runCatching {
                val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                nm.cancel(offerNotificationId(transferId))
            }
        }

        fun notifyIncomingMessage(
            context: Context,
            peerDeviceId: String,
            peerName: String,
            preview: String,
            language: String = AppSettings.LANG_VI,
        ) {
            runCatching {
                val nm = ensureAlertChannel(context, language)
                val id = chatNotificationId(peerDeviceId)
                val builder =
                    NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
                        .setSmallIcon(R.drawable.ic_stat_teleport)
                        .setContentTitle(peerName)
                        .setContentText(preview)
                        .setStyle(NotificationCompat.BigTextStyle().bigText(preview))
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                openPeerPendingIntent(context, peerDeviceId, id)?.let(builder::setContentIntent)
                nm.notify(id, builder.build())
            }
        }

        fun notifyPairingRequest(
            context: Context,
            title: String,
            detail: String,
            language: String = AppSettings.LANG_VI,
        ) {
            runCatching {
                val nm = ensureAlertChannel(context, language)
                val builder =
                    NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
                        .setSmallIcon(R.drawable.ic_stat_teleport)
                        .setContentTitle(title)
                        .setContentText(detail)
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                openPeerPendingIntent(context, null, PAIRING_NOTIFY_ID)?.let(builder::setContentIntent)
                nm.notify(PAIRING_NOTIFY_ID, builder.build())
            }
        }

        fun cancelPairingNotification(context: Context) {
            runCatching {
                val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                nm.cancel(PAIRING_NOTIFY_ID)
            }
        }

        fun notifyTransferCompleted(
            context: Context,
            transferId: String,
            peerDeviceId: String,
            title: String,
            summary: String,
            language: String = AppSettings.LANG_VI,
        ) {
            runCatching {
                val nm = ensureAlertChannel(context, language)
                val id = doneNotificationId(transferId)
                val builder =
                    NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
                        .setSmallIcon(R.drawable.ic_stat_teleport)
                        .setContentTitle(title)
                        .setContentText(summary)
                        .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                        .setAutoCancel(true)
                openPeerPendingIntent(context, peerDeviceId, id)?.let(builder::setContentIntent)
                nm.notify(id, builder.build())
            }
        }

        fun cancelPeerChatNotification(
            context: Context,
            peerDeviceId: String,
        ) {
            runCatching {
                val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                nm.cancel(chatNotificationId(peerDeviceId))
            }
        }

        fun startOrUpdate(
            context: Context,
            title: String,
            detail: String,
            progressPercent: Int,
            transferId: String? = null,
            language: String = AppSettings.LANG_VI,
        ) {
            stopRequested = false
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
            stopRequested = true
            if (isRunningForeground) {
                context.stopService(Intent(context, TeleportService::class.java))
            }
        }
    }
}
