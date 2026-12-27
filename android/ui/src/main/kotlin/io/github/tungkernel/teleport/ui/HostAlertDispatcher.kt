package io.github.tungkernel.teleport.ui

import android.content.Context
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TeleportService
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

/** Theo dõi sự kiện đến khi ứng dụng ở nền và phát thông báo tương tác / đếm chưa đọc. */
internal class HostAlertDispatcher(
    private val appContext: Context,
    private val isForeground: () -> Boolean,
    private val selectedPeerId: () -> String?,
    private val currentSettings: () -> AppSettings,
    private val currentPeers: () -> List<PeerStatus>,
    private val onIncrementUnread: (String) -> Unit,
) {
    private val seenIncomingMsgIds = ConcurrentHashMap.newKeySet<String>()
    private val notifiedOfferIds = ConcurrentHashMap.newKeySet<String>()
    private val notifiedDoneIds = ConcurrentHashMap.newKeySet<String>()
    private val initialMessagesPrimed = AtomicBoolean(false)
    private val initialTransfersPrimed = AtomicBoolean(false)

    fun onChatMessages(list: List<ChatEntry>) {
        if (initialMessagesPrimed.compareAndSet(false, true)) {
            list.forEach { seenIncomingMsgIds.add(it.msgId) }
            return
        }
        val lang = currentSettings().language
        for (entry in list) {
            if (!entry.outgoing && seenIncomingMsgIds.add(entry.msgId)) {
                dispatchIncomingMessage(entry, lang)
            }
        }
    }

    private fun dispatchIncomingMessage(
        entry: ChatEntry,
        lang: String,
    ) {
        val viewingPeer = isForeground() && selectedPeerId() == entry.peerDeviceId
        if (!viewingPeer) {
            onIncrementUnread(entry.peerDeviceId)
        }
        if (!isForeground()) {
            val peerName = currentPeers().firstOrNull { it.deviceId == entry.peerDeviceId }?.name ?: entry.peerDeviceId
            TeleportService.notifyIncomingMessage(
                context = appContext,
                peerDeviceId = entry.peerDeviceId,
                peerName = peerName,
                preview = entry.text.take(CHAT_NOTIFY_PREVIEW_CHARS),
                language = lang,
            )
        }
    }

    fun onPairingPrompt(prompt: PairingPrompt?) {
        if (prompt == null) {
            TeleportService.cancelPairingNotification(appContext)
            return
        }
        if (!isForeground()) {
            val lang = currentSettings().language
            val copy = copyForLanguage(lang)
            val detail =
                String.format(Locale.US, copy.pairingNotifyBodyTemplate, prompt.peerName, prompt.formattedCode)
            TeleportService.notifyPairingRequest(
                context = appContext,
                title = copy.pairingNotifyTitle,
                detail = detail,
                language = lang,
            )
        }
    }

    fun onTransfers(list: List<TransferSnapshot>) {
        if (initialTransfersPrimed.compareAndSet(false, true)) {
            primeTransferSets(list)
            return
        }
        val lang = currentSettings().language
        val copy = copyForLanguage(lang)
        val activeOfferIds = HashSet<String>()
        for (tx in list) {
            handleSingleTransferAlert(tx, lang, copy, activeOfferIds)
        }
        clearStaleOfferNotifications(activeOfferIds)
    }

    private fun primeTransferSets(list: List<TransferSnapshot>) {
        for (tx in list) {
            if (tx.status == TransferStatus.WAITING) notifiedOfferIds.add(tx.transferId)
            if (tx.status == TransferStatus.COMPLETED) notifiedDoneIds.add(tx.transferId)
        }
    }

    private fun handleSingleTransferAlert(
        tx: TransferSnapshot,
        lang: String,
        copy: UiCopy,
        activeOfferIds: MutableSet<String>,
    ) {
        if (tx.direction != Direction.RECEIVE) {
            return
        }
        when (tx.status) {
            TransferStatus.WAITING -> {
                activeOfferIds.add(tx.transferId)
                if (notifiedOfferIds.add(tx.transferId) && !isForeground()) {
                    val title = String.format(Locale.US, copy.incomingOfferBannerTitle, tx.peerName)
                    val summary = "${formatFileCount(copy, tx.totalFiles)} · ${formatByteSize(tx.totalBytes, lang)}"
                    TeleportService.notifyIncomingOffer(
                        context = appContext,
                        transferId = tx.transferId,
                        peerDeviceId = tx.peerDeviceId,
                        title = title,
                        summary = summary,
                        acceptLabel = copy.acceptLabel,
                        rejectLabel = copy.rejectLabel,
                        language = lang,
                    )
                }
            }
            TransferStatus.COMPLETED -> {
                if (notifiedDoneIds.add(tx.transferId) && !isForeground()) {
                    val title = String.format(Locale.US, copy.transferDoneNotifyTitle, tx.peerName)
                    val label = if (tx.totalFiles > 1) formatFileCount(copy, tx.totalFiles) else tx.currentFileName
                    val summary = "$label · ${formatByteSize(tx.totalBytes, lang)}"
                    TeleportService.notifyTransferCompleted(
                        context = appContext,
                        transferId = tx.transferId,
                        peerDeviceId = tx.peerDeviceId,
                        title = title,
                        summary = summary,
                        language = lang,
                    )
                }
            }
            else -> Unit
        }
    }

    private fun clearStaleOfferNotifications(activeOfferIds: Set<String>) {
        val staleOffers = notifiedOfferIds.filter { it !in activeOfferIds }
        for (id in staleOffers) {
            notifiedOfferIds.remove(id)
            TeleportService.cancelOfferNotification(appContext, id)
        }
    }

    companion object {
        private const val CHAT_NOTIFY_PREVIEW_CHARS = 120
    }
}

/** Điều phối thông báo Foreground Service của `TeleportService` cho `TeleportAppHost`. */
internal class HostForegroundController(
    private val appContext: Context,
    private val isNodeStarted: () -> Boolean = { true },
    private val currentSettings: () -> AppSettings,
) {
    private enum class ServiceMode {
        STOPPED,
        LISTENING,
        TRANSFERRING,
    }

    @Volatile
    private var serviceMode = ServiceMode.STOPPED

    @Volatile
    private var taskRemoved = false

    @Volatile
    private var serviceLanguage = currentSettings().language

    @Volatile
    private var webGuestRunning = false
    private val notifyThrottle = NotificationUpdateThrottle()

    fun setTaskRemoved(removed: Boolean) {
        taskRemoved = removed
    }

    fun setWebGuestRunning(running: Boolean) {
        webGuestRunning = running
    }

    fun onTimeoutReset() {
        synchronized(notifyThrottle) { notifyThrottle.reset() }
        serviceMode = ServiceMode.STOPPED
    }

    fun stopNow() {
        stopForegroundNotification()
    }

    fun sync(list: List<TransferSnapshot>) {
        val active = list.firstOrNull { hasActiveTransfer(listOf(it)) }
        val lang = currentSettings().language
        when {
            active != null -> emitTransferNotification(active, lang)
            webGuestRunning -> ensureListeningNotification(lang)
            isNodeStarted() && !taskRemoved && currentSettings().backgroundListen -> ensureListeningNotification(lang)
            serviceMode != ServiceMode.STOPPED -> stopForegroundNotification()
        }
    }

    private fun emitTransferNotification(
        active: TransferSnapshot,
        lang: String,
    ) {
        if (serviceMode == ServiceMode.LISTENING) {
            synchronized(notifyThrottle) { notifyThrottle.reset() }
        }
        val pct =
            if (active.totalBytes > 0L) {
                ((active.completedBytes * PERCENT_SCALE) / active.totalBytes).toInt().coerceIn(0, PERCENT_SCALE)
            } else {
                -1
            }
        val key = NotificationKey(active.transferId, active.status, active.currentFileName, pct)
        val shouldEmit =
            synchronized(notifyThrottle) { notifyThrottle.shouldEmit(key, android.os.SystemClock.elapsedRealtime()) }
        if (!shouldEmit) {
            return
        }
        val detail =
            if (active.statusNoteKey != io.github.tungkernel.teleport.app.TransferNoteKey.NONE) {
                io.github.tungkernel.teleport.app.formatTransferNote(active.statusNoteKey, lang)
            } else {
                active.statusMessage.ifBlank {
                    transferStatusLabel(copyForLanguage(lang), active.direction, active.status)
                }
            }
        runCatching {
            TeleportService.startOrUpdate(
                context = appContext,
                title = "${active.peerName} - ${active.currentFileName}",
                detail = detail,
                progressPercent = pct,
                transferId = active.transferId,
                language = lang,
            )
            serviceMode = ServiceMode.TRANSFERRING
            serviceLanguage = lang
        }
    }

    private fun ensureListeningNotification(lang: String) {
        if (serviceMode == ServiceMode.LISTENING && serviceLanguage == lang) {
            return
        }
        synchronized(notifyThrottle) { notifyThrottle.reset() }
        runCatching {
            TeleportService.startListening(appContext, lang)
            serviceMode = ServiceMode.LISTENING
            serviceLanguage = lang
        }
    }

    private fun stopForegroundNotification() {
        synchronized(notifyThrottle) { notifyThrottle.reset() }
        serviceMode = ServiceMode.STOPPED
        runCatching { TeleportService.stop(appContext) }
    }

    companion object {
        private const val PERCENT_SCALE = 100
    }
}

internal fun resolveHostSendSource(
    appContext: Context,
    descriptor: io.github.tungkernel.teleport.app.SendSourceDescriptor,
    entry: io.github.tungkernel.teleport.core.FileEntry,
): io.github.tungkernel.teleport.app.SendFileSource? {
    if (descriptor.kind == io.github.tungkernel.teleport.app.SendSourceDescriptor.KIND_FILE) {
        return io.github.tungkernel.teleport.app.defaultSendSourceResolver(descriptor, entry)
    }
    if (descriptor.kind != io.github.tungkernel.teleport.app.SendSourceDescriptor.KIND_URI) {
        return null
    }
    val uri = runCatching { android.net.Uri.parse(descriptor.location) }.getOrNull() ?: return null
    if (entry.isDir) {
        return io.github.tungkernel.teleport.app.AndroidUriFileSource(
            context = appContext,
            uri = uri,
            rawName = entry.name,
            rawRelPath = entry.relPath,
            size = 0L,
            mtimeSec = entry.mtime,
            isDir = true,
        )
    }
    val openedOk =
        runCatching {
            appContext.contentResolver.openFileDescriptor(uri, "r")?.use { pfd ->
                pfd.statSize < 0L || pfd.statSize == entry.size
            } ?: false
        }.getOrDefault(false)
    if (!openedOk) {
        return null
    }
    return io.github.tungkernel.teleport.app.AndroidUriFileSource(
        context = appContext,
        uri = uri,
        rawName = entry.name,
        rawRelPath = entry.relPath,
        size = entry.size,
        mtimeSec = entry.mtime,
        isDir = false,
    )
}

private fun newLanNetworkCallback(onChanged: () -> Unit): android.net.ConnectivityManager.NetworkCallback =
    object : android.net.ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: android.net.Network) = onChanged()

        override fun onLost(network: android.net.Network) = onChanged()

        override fun onLinkPropertiesChanged(
            network: android.net.Network,
            linkProperties: android.net.LinkProperties,
        ) = onChanged()
    }

internal fun registerLanNetworkCallback(
    appContext: Context,
    onChanged: () -> Unit,
) {
    runCatching {
        val cm = appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager ?: return
        cm.registerDefaultNetworkCallback(newLanNetworkCallback(onChanged))
        for (
        transport in intArrayOf(
            android.net.NetworkCapabilities.TRANSPORT_WIFI,
            android.net.NetworkCapabilities.TRANSPORT_ETHERNET,
        )
        ) {
            val lanRequest =
                android.net.NetworkRequest.Builder()
                    .addTransportType(transport)
                    .removeCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build()
            runCatching { cm.registerNetworkCallback(lanRequest, newLanNetworkCallback(onChanged)) }
        }
    }
}

internal fun formatShareParseError(
    err: ShareParseException,
    language: String,
): String {
    val copy = copyForLanguage(language)
    return when (err.kind) {
        ShareErrorKind.PERMISSION_DENIED -> copy.sharePermissionError
        ShareErrorKind.UNKNOWN_FILE_SIZE -> String.format(copy.shareUnknownSizeError, err.detail)
        ShareErrorKind.TOO_MANY_FILES ->
            String.format(copy.shareTooManyFilesError, io.github.tungkernel.teleport.core.MessageRules.MAX_OFFER_FILES)
    }
}
