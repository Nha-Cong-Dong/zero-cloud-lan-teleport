package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.net.WebGuestDefaults
import io.github.tungkernel.teleport.net.WebGuestPeerInfo
import io.github.tungkernel.teleport.net.WebGuestScope
import io.github.tungkernel.teleport.net.WebGuestServer
import io.github.tungkernel.teleport.net.WebGuestServerConfig
import io.github.tungkernel.teleport.net.WebGuestSharedFile
import io.github.tungkernel.teleport.net.WebGuestUploadOutcome
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

/** Tệp hoặc thư mục đang chia sẻ trong phiên Web Guest (hiển thị trên UI). */
data class WebGuestSharedSummary(
    val id: String,
    val name: String,
    val sizeBytes: Long,
    val isDir: Boolean,
    val peerId: String?,
    val downloadCount: Int = 0,
)

/** Tiến độ tải lên hoặc tải xuống đang chạy trong phiên Web Guest. */
data class WebGuestActiveTransfer(
    val id: String,
    val peerId: String,
    val fileName: String,
    val isUpload: Boolean,
    val transferredBytes: Long,
    val totalBytes: Long,
)

/** Mục hiển thị trong dòng thời gian 2 chiều của `WebGuestScreen`. */
sealed interface WebGuestTimelineItem {
    val id: String
    val peerId: String?
    val timestampMs: Long

    data class TextMessage(
        override val id: String,
        override val peerId: String?,
        val fromHost: Boolean,
        val senderName: String,
        val text: String,
        override val timestampMs: Long,
    ) : WebGuestTimelineItem

    data class SharedItem(
        override val id: String,
        override val peerId: String?,
        val fileId: String,
        val name: String,
        val sizeBytes: Long,
        val isDir: Boolean,
        val downloadCount: Int = 0,
        val previewUri: String? = null,
        val mimeType: String? = null,
        override val timestampMs: Long,
    ) : WebGuestTimelineItem

    data class ReceivedFile(
        override val id: String,
        override val peerId: String?,
        val senderName: String,
        val displayName: String,
        val relPath: String,
        val location: String,
        val sizeBytes: Long,
        override val timestampMs: Long,
    ) : WebGuestTimelineItem

    data class UploadApprovalRequest(
        override val id: String,
        override val peerId: String?,
        val uploadId: String,
        val senderName: String,
        val fileName: String,
        val sizeBytes: Long,
        val status: ApprovalStatus = ApprovalStatus.PENDING,
        override val timestampMs: Long,
    ) : WebGuestTimelineItem
}

enum class ApprovalStatus {
    PENDING,
    ACCEPTED,
    REJECTED,
}

/** Trạng thái đầy đủ của phiên Chia sẻ qua web đang hoạt động trên Android. */
data class WebGuestSessionState(
    val url: String,
    val shortUrl: String,
    val pin: String,
    val port: Int,
    val localIp: String,
    val availableIps: List<String>,
    val scope: WebGuestScope,
    val oneShot: Boolean,
    val autoAccept: Boolean,
    val inactivityTimeoutSec: Long,
    val sharedFileNames: List<String>,
    val sharedItems: List<WebGuestSharedSummary>,
    val peers: List<WebGuestPeerInfo>,
    val timeline: List<WebGuestTimelineItem>,
    val activeTransfers: List<WebGuestActiveTransfer>,
    val receivedCount: Int,
    val expiresAtMs: Long,
)

/**
 * Điều phối vòng đời [WebGuestServer] ở tầng `:app`: mở/đóng phiên, quản lý danh sách tệp chia sẻ,
 * xuất tệp tải lên chuẩn MediaStore/SAF qua [ReceiveExporter], giữ [TransferWakeGuard] và đẩy
 * toàn bộ trạng thái dòng thời gian sang giao diện Compose.
 */
class WebGuestController(
    private val receiveDir: File,
    private val deviceNameProvider: () -> String,
    private val lanHostProvider: () -> String,
    private val lanHostsProvider: () -> List<String> = { listOfNotNull(lanHostProvider().takeIf { it.isNotBlank() }) },
    private val stagingDir: File = File(receiveDir, ".web_guest_part"),
    private val exporterProvider: () -> ReceiveExporter = { DirectoryReceiveExporter(receiveDir) },
    private val wakeGuard: TransferWakeGuard = NoOpWakeGuard,
    private val themeProvider: () -> String = { "system" },
    private val accentProvider: () -> String = { WebGuestDefaults.DEFAULT_ACCENT },
    private val fontBytesProvider: () -> ByteArray? = { null },
    private val onRunningChanged: ((Boolean) -> Unit)? = null,
    private val sessionDurationMs: Long = DEFAULT_SESSION_DURATION_MS,
    private val clockMs: () -> Long = System::currentTimeMillis,
) {
    private val lock = Any()
    private val sharedFiles = CopyOnWriteArrayList<WebGuestSharedFile>()
    private val receivedCount = AtomicInteger(0)
    private val itemSeq = AtomicLong(0L)
    private val downloadCounts = LinkedHashMap<String, Int>()
    private val activeTransfersMap = LinkedHashMap<String, WebGuestActiveTransfer>()
    private val timelineItems = mutableListOf<WebGuestTimelineItem>()
    private var activeServer: WebGuestServer? = null
    private var wakeHeld = false

    private val _session = MutableStateFlow<WebGuestSessionState?>(null)
    val session: StateFlow<WebGuestSessionState?> = _session.asStateFlow()

    val isRunning: Boolean
        get() = synchronized(lock) { activeServer != null }

    /** Mở phiên Web Guest mới (hoặc trả về phiên đang mở). */
    fun start(
        hostAddress: String = "0.0.0.0",
        port: Int = WebGuestDefaults.PREFERRED_PORT,
        allowUpload: Boolean = true,
        scope: WebGuestScope = WebGuestScope.BOTH,
        oneShot: Boolean = false,
        autoAccept: Boolean = true,
        inactivityTimeoutSec: Long = (sessionDurationMs / MS_PER_SEC).coerceAtLeast(0L),
        preferredIp: String? = null,
        requireLanNetwork: Boolean = false,
    ): WebGuestSessionState =
        synchronized(lock) {
            _session.value?.let { return it }
            val available = lanHostsProvider().distinct().filter { it.isNotBlank() }
            if (requireLanNetwork && available.isEmpty()) {
                throw IllegalStateException(ERROR_NO_LAN)
            }
            val advertiseHost =
                preferredIp?.takeIf { it in available }
                    ?: available.firstOrNull()
                    ?: lanHostProvider().ifBlank { "127.0.0.1" }

            stagingDir.mkdirs()
            cleanupStalePartFiles()
            receivedCount.set(0)
            downloadCounts.clear()
            activeTransfersMap.clear()
            timelineItems.clear()

            val effectiveScope =
                if (!allowUpload && scope == WebGuestScope.BOTH) WebGuestScope.SEND_ONLY else scope
            val expiresAt =
                if (inactivityTimeoutSec > 0L) {
                    clockMs() + inactivityTimeoutSec * MS_PER_SEC
                } else {
                    Long.MAX_VALUE
                }
            val config =
                buildServerConfig(
                    hostAddress = hostAddress,
                    port = port,
                    effectiveScope = effectiveScope,
                    oneShot = oneShot,
                    autoAccept = autoAccept,
                    inactivityTimeoutSec = inactivityTimeoutSec,
                    expiresAt = expiresAt,
                )
            val server = WebGuestServer(config)
            val boundPort = server.start()
            activeServer = server
            acquireWakeIfNeeded()
            val state = buildInitialState(server, advertiseHost, available, boundPort, config)
            _session.value = state
            onRunningChanged?.invoke(true)
            state
        }

    private fun buildServerConfig(
        hostAddress: String,
        port: Int,
        effectiveScope: WebGuestScope,
        oneShot: Boolean,
        autoAccept: Boolean,
        inactivityTimeoutSec: Long,
        expiresAt: Long,
    ): WebGuestServerConfig =
        WebGuestServerConfig(
            hostAddress = hostAddress,
            port = port,
            fallbackRandomPort = port != 0,
            deviceName = deviceNameProvider(),
            scope = effectiveScope,
            oneShot = oneShot,
            autoAccept = autoAccept,
            allowUpload = effectiveScope.allowsUpload,
            theme = themeProvider(),
            accent = accentProvider(),
            inactivityTimeoutSec = inactivityTimeoutSec,
            stagingDir = stagingDir,
            expiresAtMs = expiresAt,
            clockMs = clockMs,
            fontBytesProvider = fontBytesProvider,
            sharedFilesProvider = { sharedFiles.toList() },
            hasEnoughSpace = ::checkAvailableSpace,
            onUploadPartReady = { peerId, peerName, relPath, partFile, sizeBytes ->
                exportUploadedPart(effectiveScope, peerId, peerName, relPath, partFile, sizeBytes)
            },
            onUploadRequest = ::handleUploadRequest,
            onUploadProgress = ::handleUploadProgress,
            onUploadAborted = ::handleUploadAborted,
            onDownloadProgress = ::handleDownloadProgress,
            onDownloadComplete = ::handleDownloadComplete,
            onTextReceived = ::handleTextReceived,
            onPeersChanged = ::handlePeersChanged,
            onSessionExtended = ::handleSessionExtended,
            onSessionExpired = { handleServerExpired() },
        )

    private fun buildInitialState(
        server: WebGuestServer,
        advertiseHost: String,
        available: List<String>,
        boundPort: Int,
        config: WebGuestServerConfig,
    ): WebGuestSessionState {
        val shortUrl = "http://$advertiseHost:$boundPort"
        val initialShared = buildSharedSummaries()
        val sharedById = sharedFiles.associateBy { it.id }
        for (item in initialShared) {
            val raw = sharedById[item.id]
            timelineItems.add(
                WebGuestTimelineItem.SharedItem(
                    id = nextItemId("sh"),
                    peerId = item.peerId,
                    fileId = item.id,
                    name = item.name,
                    sizeBytes = item.sizeBytes,
                    isDir = item.isDir,
                    previewUri = raw?.previewUri,
                    mimeType = raw?.mimeType,
                    timestampMs = raw?.createdAtMs ?: clockMs(),
                ),
            )
        }
        return WebGuestSessionState(
            url = "$shortUrl/?token=${server.token}",
            shortUrl = shortUrl,
            pin = server.pin,
            port = boundPort,
            localIp = advertiseHost,
            availableIps = if (available.isNotEmpty()) available else listOf(advertiseHost),
            scope = config.scope,
            oneShot = config.oneShot,
            autoAccept = config.autoAccept,
            inactivityTimeoutSec = config.inactivityTimeoutSec,
            sharedFileNames = sharedFiles.map { it.name },
            sharedItems = initialShared,
            peers = emptyList(),
            timeline = timelineItems.toList(),
            activeTransfers = emptyList(),
            receivedCount = 0,
            expiresAtMs = config.expiresAtMs,
        )
    }

    /** Thay thế toàn bộ danh sách tệp chia sẻ cho khách tải về. */
    fun setSharedFiles(files: List<WebGuestSharedFile>) {
        synchronized(lock) {
            sharedFiles.clear()
            sharedFiles.addAll(files)
            timelineItems.removeAll { it is WebGuestTimelineItem.SharedItem }
            for (f in files) {
                timelineItems.add(
                    WebGuestTimelineItem.SharedItem(
                        id = nextItemId("sh"),
                        peerId = f.peerId,
                        fileId = f.id,
                        name = f.name,
                        sizeBytes = f.sizeBytes,
                        isDir = f.isDir,
                        downloadCount = downloadCounts[f.id] ?: 0,
                        previewUri = f.previewUri,
                        mimeType = f.mimeType,
                        timestampMs = f.createdAtMs,
                    ),
                )
            }
            publishStateLocked()
            activeServer?.notifyFilesUpdated()
        }
    }

    /** Thêm một hoặc nhiều tệp/thư mục vào danh sách chia sẻ hiện tại. */
    fun addSharedFiles(files: List<WebGuestSharedFile>) {
        if (files.isEmpty()) return
        synchronized(lock) {
            for (f in files) {
                sharedFiles.add(f)
                timelineItems.add(
                    WebGuestTimelineItem.SharedItem(
                        id = nextItemId("sh"),
                        peerId = f.peerId,
                        fileId = f.id,
                        name = f.name,
                        sizeBytes = f.sizeBytes,
                        isDir = f.isDir,
                        previewUri = f.previewUri,
                        mimeType = f.mimeType,
                        timestampMs = f.createdAtMs,
                    ),
                )
            }
            publishStateLocked()
            activeServer?.notifyFilesUpdated()
        }
    }

    /** Bỏ một mục khỏi danh sách chia sẻ. */
    fun removeSharedFile(fileId: String) {
        synchronized(lock) {
            sharedFiles.removeAll { it.id == fileId }
            downloadCounts.remove(fileId)
            timelineItems.removeAll { it is WebGuestTimelineItem.SharedItem && it.fileId == fileId }
            publishStateLocked()
            activeServer?.notifyFilesUpdated()
        }
    }

    /** Chủ máy gửi tin nhắn văn bản sang trình duyệt (riêng một máy hoặc tất cả). */
    fun sendText(
        text: String,
        peerId: String? = null,
    ): Boolean =
        synchronized(lock) {
            val srv = activeServer ?: return false
            val item = srv.pushText(text, peerId)
            timelineItems.add(
                WebGuestTimelineItem.TextMessage(
                    id = nextItemId("tx"),
                    peerId = item.peerId,
                    fromHost = true,
                    senderName = deviceNameProvider(),
                    text = item.text,
                    timestampMs = item.timestampMs,
                ),
            )
            publishStateLocked()
            true
        }

    /** Chấp nhận hoặc từ chối yêu cầu gửi tệp từ trình duyệt khi tắt tự động nhận. */
    fun resolveUploadRequest(
        uploadId: String,
        accept: Boolean,
    ): Boolean =
        synchronized(lock) {
            val ok = activeServer?.resolveUploadRequest(uploadId, accept) ?: false
            val nextStatus = if (accept) ApprovalStatus.ACCEPTED else ApprovalStatus.REJECTED
            for (idx in timelineItems.indices) {
                val cur = timelineItems[idx]
                if (cur is WebGuestTimelineItem.UploadApprovalRequest && cur.uploadId == uploadId) {
                    timelineItems[idx] = cur.copy(status = nextStatus)
                }
            }
            publishStateLocked()
            ok
        }

    /** Chủ động hủy một lượt tải lên đang chạy từ trình duyệt. */
    fun cancelUpload(uploadId: String): Boolean =
        synchronized(lock) {
            val ok = activeServer?.cancelUpload(uploadId) ?: false
            activeTransfersMap.remove("up:$uploadId")
            publishStateLocked()
            ok
        }

    /** Đổi địa chỉ IP hiển thị trên URL và mã QR mà không cần tắt máy chủ. */
    fun updateDisplayIp(ip: String) {
        synchronized(lock) {
            val srv = activeServer ?: return
            val cur = _session.value ?: return
            val clean = ip.trim()
            if (clean.isEmpty()) return
            val shortUrl = "http://$clean:${cur.port}"
            val fullUrl = "$shortUrl/?token=${srv.token}"
            val available = (cur.availableIps + clean).distinct()
            _session.value = cur.copy(localIp = clean, availableIps = available, shortUrl = shortUrl, url = fullUrl)
        }
    }

    /** Gia hạn phiên thêm `+10 phút` (hoặc số giây tùy chọn). */
    fun extendSession(extraSec: Long = WebGuestDefaults.EXTEND_EXTRA_SEC) {
        synchronized(lock) {
            activeServer?.extendSessionByHost(extraSec)
        }
    }

    /** Cập nhật thời hạn tự tắt (`0` = không tự tắt). */
    fun updateInactivityTimeout(seconds: Long) {
        synchronized(lock) {
            activeServer?.setInactivityTimeoutSec(seconds)
            val cur = _session.value ?: return
            val expMs = activeServer?.expiresAtEpochMs() ?: Long.MAX_VALUE
            _session.value = cur.copy(inactivityTimeoutSec = seconds.coerceAtLeast(0L), expiresAtMs = expMs)
        }
    }

    /** Bật/tắt chế độ tự động nhận tệp khi phiên đang chạy. */
    fun updateAutoAccept(enabled: Boolean) {
        synchronized(lock) {
            activeServer?.setAutoAccept(enabled)
            val cur = _session.value ?: return
            _session.value = cur.copy(autoAccept = enabled)
        }
    }

    /** Cập nhật giao diện sáng/tối & màu nhấn tới các trình duyệt đang mở. */
    fun updateAppearance(
        theme: String,
        accent: String,
    ) {
        synchronized(lock) {
            activeServer?.setAppearance(theme, accent)
        }
    }

    /** Đóng phiên Web Guest đang mở và giải phóng cổng. */
    fun stop() {
        val wasRunning: Boolean
        synchronized(lock) {
            wasRunning = activeServer != null
            activeServer?.stop("closed")
            activeServer = null
            sharedFiles.clear()
            downloadCounts.clear()
            activeTransfersMap.clear()
            timelineItems.clear()
            _session.value = null
            releaseWakeIfHeld()
            cleanupStalePartFiles()
        }
        if (wasRunning) {
            onRunningChanged?.invoke(false)
        }
    }

    private fun checkAvailableSpace(sizeBytes: Long): Boolean {
        val exporter = runCatching { exporterProvider() }.getOrNull() ?: return true
        val stagingFree = runCatching { stagingDir.usableSpace }.getOrDefault(SpaceChecker.UNKNOWN_FREE_BYTES)
        val exportFree = runCatching { exporter.availableBytes() }.getOrDefault(SpaceChecker.UNKNOWN_FREE_BYTES)
        return SpaceChecker.hasEnoughSpace(
            promisedBytes = sizeBytes,
            stagingFreeBytes = stagingFree,
            exportFreeBytes = exportFree,
            largestFileBytes = sizeBytes,
            sameVolume = exporter.sharesStagingVolume,
        )
    }

    private fun exportUploadedPart(
        scope: WebGuestScope,
        peerId: String,
        peerName: String,
        relPath: String,
        partFile: File,
        sizeBytes: Long,
    ): WebGuestUploadOutcome {
        if (!checkAvailableSpace(sizeBytes)) {
            return WebGuestUploadOutcome(
                accepted = false,
                outOfSpace = true,
                errorMessage = "Thiết bị không đủ dung lượng trống.",
            )
        }
        val exportRelPath =
            if (scope == WebGuestScope.DROP_ONLY) {
                val safeFolder = sanitizeSubfolderName(peerName)
                "$safeFolder/$relPath"
            } else {
                relPath
            }
        return runCatching {
            val exporter = exporterProvider()
            val exported = exporter.exportFile(partFile, exportRelPath, isDir = false, mimeType = null)
            val count = receivedCount.incrementAndGet()
            synchronized(lock) {
                activeTransfersMap.entries.removeAll {
                    it.value.isUpload && it.value.peerId == peerId && it.value.fileName == relPath
                }
                timelineItems.add(
                    WebGuestTimelineItem.ReceivedFile(
                        id = nextItemId("rx"),
                        peerId = peerId,
                        senderName = peerName,
                        displayName = exported.displayName,
                        relPath = exported.relPath,
                        location = exported.location,
                        sizeBytes = sizeBytes,
                        timestampMs = clockMs(),
                    ),
                )
                val cur = _session.value
                if (cur != null) {
                    _session.value =
                        cur.copy(
                            receivedCount = count,
                            timeline = timelineItems.toList(),
                            activeTransfers = activeTransfersMap.values.toList(),
                        )
                }
            }
            WebGuestUploadOutcome(accepted = true, savedName = exported.displayName)
        }.getOrElse { err ->
            WebGuestUploadOutcome(
                accepted = false,
                errorMessage = err.message ?: "Không xuất được tệp đã nhận.",
            )
        }
    }

    private fun handleUploadRequest(
        uploadId: String,
        peerId: String,
        peerName: String,
        fileName: String,
        sizeBytes: Long,
    ) {
        synchronized(lock) {
            timelineItems.add(
                WebGuestTimelineItem.UploadApprovalRequest(
                    id = nextItemId("req"),
                    peerId = peerId,
                    uploadId = uploadId,
                    senderName = peerName,
                    fileName = fileName,
                    sizeBytes = sizeBytes,
                    timestampMs = clockMs(),
                ),
            )
            publishStateLocked()
        }
    }

    private fun handleUploadProgress(
        uploadId: String,
        peerId: String,
        fileName: String,
        received: Long,
        total: Long,
    ) {
        synchronized(lock) {
            activeTransfersMap["up:$uploadId"] =
                WebGuestActiveTransfer(
                    id = uploadId,
                    peerId = peerId,
                    fileName = fileName,
                    isUpload = true,
                    transferredBytes = received,
                    totalBytes = total,
                )
            publishStateLocked()
        }
    }

    private fun handleUploadAborted(
        uploadId: String,
        peerId: String,
        fileName: String,
    ) {
        synchronized(lock) {
            activeTransfersMap.remove("up:$uploadId")
            activeTransfersMap.entries.removeAll {
                it.value.isUpload && it.value.peerId == peerId && it.value.fileName == fileName
            }
            publishStateLocked()
        }
    }

    private fun handleDownloadProgress(
        fileId: String,
        peerId: String,
        fileName: String,
        sent: Long,
        total: Long,
    ) {
        synchronized(lock) {
            activeTransfersMap["dl:$peerId:$fileId"] =
                WebGuestActiveTransfer(
                    id = "$peerId:$fileId",
                    peerId = peerId,
                    fileName = fileName,
                    isUpload = false,
                    transferredBytes = sent,
                    totalBytes = total,
                )
            publishStateLocked()
        }
    }

    private fun handleDownloadComplete(
        fileId: String,
        peerId: String,
        @Suppress("UNUSED_PARAMETER") fileName: String,
        @Suppress("UNUSED_PARAMETER") total: Long,
    ) {
        synchronized(lock) {
            activeTransfersMap.remove("dl:$peerId:$fileId")
            val nextCount = (downloadCounts[fileId] ?: 0) + 1
            downloadCounts[fileId] = nextCount
            for (idx in timelineItems.indices) {
                val cur = timelineItems[idx]
                if (cur is WebGuestTimelineItem.SharedItem && cur.fileId == fileId) {
                    timelineItems[idx] = cur.copy(downloadCount = nextCount)
                }
            }
            publishStateLocked()
        }
    }

    private fun handleTextReceived(
        peerId: String,
        peerName: String,
        text: String,
    ) {
        synchronized(lock) {
            timelineItems.add(
                WebGuestTimelineItem.TextMessage(
                    id = nextItemId("tx"),
                    peerId = peerId,
                    fromHost = false,
                    senderName = peerName,
                    text = text,
                    timestampMs = clockMs(),
                ),
            )
            publishStateLocked()
        }
    }

    private fun handlePeersChanged(peers: List<WebGuestPeerInfo>) {
        synchronized(lock) {
            val cur = _session.value ?: return
            _session.value = cur.copy(peers = peers)
        }
    }

    private fun handleSessionExtended(
        expiresAtMs: Long,
        @Suppress("UNUSED_PARAMETER") remainingSec: Long?,
    ) {
        synchronized(lock) {
            val cur = _session.value ?: return
            _session.value = cur.copy(expiresAtMs = expiresAtMs)
        }
    }

    private fun handleServerExpired() {
        val wasRunning: Boolean
        synchronized(lock) {
            wasRunning = activeServer != null
            activeServer = null
            activeTransfersMap.clear()
            _session.value = null
            releaseWakeIfHeld()
        }
        if (wasRunning) {
            onRunningChanged?.invoke(false)
        }
    }

    private fun publishStateLocked() {
        val cur = _session.value ?: return
        _session.value =
            cur.copy(
                sharedFileNames = sharedFiles.map { it.name },
                sharedItems = buildSharedSummaries(),
                timeline = timelineItems.toList(),
                activeTransfers = activeTransfersMap.values.toList(),
            )
    }

    private fun buildSharedSummaries(): List<WebGuestSharedSummary> =
        sharedFiles.map { f ->
            WebGuestSharedSummary(
                id = f.id,
                name = f.name,
                sizeBytes = f.sizeBytes,
                isDir = f.isDir,
                peerId = f.peerId,
                downloadCount = downloadCounts[f.id] ?: 0,
            )
        }

    private fun nextItemId(prefix: String): String = "$prefix-${itemSeq.incrementAndGet()}"

    private fun acquireWakeIfNeeded() {
        if (!wakeHeld) {
            runCatching { wakeGuard.acquire() }
            wakeHeld = true
        }
    }

    private fun releaseWakeIfHeld() {
        if (wakeHeld) {
            wakeHeld = false
            runCatching { wakeGuard.release() }
        }
    }

    private fun cleanupStalePartFiles() {
        runCatching {
            stagingDir.listFiles()?.forEach { f ->
                if (f.isFile && f.name.endsWith(".part")) {
                    f.delete()
                }
            }
        }
    }

    private fun sanitizeSubfolderName(raw: String): String {
        val clean = raw.replace(Regex("[\\\\/:*?\"<>|\\x00-\\x1F]"), "_").trim().trim('.')
        return clean.ifEmpty { "Khach" }
    }

    companion object {
        const val DEFAULT_SESSION_DURATION_MS: Long = 10L * 60L * 1000L
        const val ERROR_NO_LAN: String = "NO_LAN_NETWORK"
        private const val MS_PER_SEC = 1000L
    }
}
