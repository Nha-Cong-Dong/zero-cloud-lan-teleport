package io.github.tungkernel.teleport.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.core.content.FileProvider
import io.github.tungkernel.teleport.app.AndroidMediaStoreExporter
import io.github.tungkernel.teleport.app.AndroidSafTreeExporter
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.LocalFileSource
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.ReceiptVerification
import io.github.tungkernel.teleport.app.ReceiveExporter
import io.github.tungkernel.teleport.app.SavedReceiptInfo
import io.github.tungkernel.teleport.app.TeleportNode
import io.github.tungkernel.teleport.core.PairingOutcome
import kotlinx.coroutines.launch
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

fun TeleportAppHost.sendPendingShareToPeers(peerIds: List<String>) {
    val share = consumePendingShare() ?: return
    val targets = peerIds.distinct()
    if (targets.isEmpty()) return
    launchNodeAction { currentNode ->
        when (share) {
            is PendingShare.Text -> {
                val trimmed = share.text.trim()
                if (trimmed.isNotEmpty()) {
                    targets.forEach { currentNode.sendChatText(it, trimmed) }
                }
            }
            is PendingShare.Files -> {
                val ids =
                    currentNode.sendFilesToPeers(targets) {
                        ShareIntentParser.buildSendSources(appContext, share.uris)
                    }
                ids.forEach { recordOutgoingUris(it, share.uris) }
            }
        }
    }
}

fun TeleportAppHost.pauseTransfer(transferId: String) = launchNodeAction { it.pauseTransfer(transferId) }

fun TeleportAppHost.resumeTransfer(transferId: String) = launchNodeAction { it.resumeTransfer(transferId) }

fun TeleportAppHost.pushClipboardTo(
    peerDeviceId: String,
    copy: UiCopy,
) = launchNodeAction { currentNode ->
    postNotice(pushCurrentClipboardToPeer(appContext, currentNode, peerDeviceId, copy))
}

fun TeleportAppHost.createCameraPhotoTarget(): Pair<File, Uri>? = createCameraPhotoTarget(appContext)

fun TeleportAppHost.sendCameraPhoto(
    peerDeviceId: String,
    photoFile: File,
    photoUri: Uri,
) = launchNodeAction { currentNode ->
    val txId = sendCapturedPhotoFile(currentNode, peerDeviceId, photoFile)
    if (txId != null) {
        recordOutgoingUris(txId, listOf(photoUri))
    }
}

fun TeleportAppHost.togglePinPeer(
    deviceId: String,
    pinned: Boolean,
) = updateSettings { cur ->
    cur.copy(pinnedPeerIds = if (pinned) cur.pinnedPeerIds + deviceId else cur.pinnedPeerIds - deviceId)
}

fun TeleportAppHost.setPeerNickname(
    deviceId: String,
    nickname: String,
    copy: UiCopy,
) = updateSettings(copy) { cur ->
    val clean = nickname.trim()
    val next = if (clean.isEmpty()) cur.peerNicknames - deviceId else cur.peerNicknames + (deviceId to clean)
    cur.copy(peerNicknames = next)
}

fun TeleportAppHost.setPeerClipboardSync(
    deviceId: String,
    enabled: Boolean,
) = updateSettings { cur ->
    val next = if (enabled) cur.clipboardPeerIds + deviceId else cur.clipboardPeerIds - deviceId
    cur.copy(clipboardPeerIds = next)
}

fun TeleportAppHost.setPeerReceiveTreeUri(
    deviceId: String,
    uri: Uri?,
    copy: UiCopy,
) {
    if (uri != null && !grantPersistableTreePermission(appContext, uri)) {
        postNotice(copy.folderPermissionError)
        return
    }
    updateSettings(copy) { cur ->
        val next =
            if (uri == null) {
                cur.peerReceiveTreeUris - deviceId
            } else {
                cur.peerReceiveTreeUris + (deviceId to uri.toString())
            }
        cur.copy(peerReceiveTreeUris = next)
    }
}

fun TeleportAppHost.setReceiveTreeUri(
    uri: Uri?,
    copy: UiCopy,
) {
    if (uri != null && !grantPersistableTreePermission(appContext, uri)) {
        postNotice(copy.folderPermissionError)
        return
    }
    updateSettings(copy) { cur -> cur.copy(receiveTreeUri = uri?.toString()) }
}

fun TeleportAppHost.setPeerAutoAccept(
    deviceId: String,
    enabled: Boolean,
) = updateSettings { cur ->
    val next = if (enabled) cur.autoAcceptPeerIds + deviceId else cur.autoAcceptPeerIds - deviceId
    cur.copy(autoAcceptPeerIds = next)
}

fun TeleportAppHost.listSavedReceipts(): List<SavedReceiptInfo> = nodeOrNull?.listSavedReceipts().orEmpty()

fun TeleportAppHost.verifySavedReceipt(file: File): ReceiptVerification? = nodeOrNull?.verifyReceiptFile(file)

fun TeleportAppHost.verifyExternalReceipt(uri: Uri): ReceiptVerification? =
    nodeOrNull?.let { verifyExternalReceiptUri(appContext, it, uri) }

fun TeleportAppHost.exportDiagnosticLog(
    uri: Uri,
    copy: UiCopy,
) {
    val report =
        DiagnosticLogExporter.buildReport(
            settings = settings.value,
            shortFingerprint = shortFingerprint(),
            localEndpoints = localEndpointsFlow.value,
            peers = peers.value,
            transfers = transfers.value,
        )
    scope.launch {
        val ok = DiagnosticLogExporter.writeToUri(appContext, uri, report)
        postNotice(if (ok) copy.exportLogsSuccessNotice else copy.exportLogsErrorNotice)
    }
}

fun TeleportAppHost.openWebGuestUrl(
    url: String,
    copy: UiCopy,
) {
    postNotice(copy.qrOpeningWebHint)
    if (!openExternalWebUrl(appContext, url)) {
        postNotice(copy.cannotOpenFileError)
    }
}

fun TeleportAppHost.clearHistoryForPeer(
    deviceId: String,
    copy: UiCopy,
) {
    val currentNode = nodeOrNull ?: return
    currentNode.clearHistoryForPeer(deviceId)
    postNotice(copy.historyClearedNotice)
}

fun TeleportAppHost.clearAllHistory(copy: UiCopy) {
    val currentNode = nodeOrNull ?: return
    currentNode.clearAllHistory()
    postNotice(copy.historyClearedNotice)
}

fun TeleportAppHost.stagingBytes(): Long = nodeOrNull?.stagingBytes() ?: 0L

fun TeleportAppHost.discardAllPendingReceives() {
    val currentNode = nodeOrNull ?: return
    scope.launch { updateStagingBytes(discardAllStagingImpl(currentNode)) }
}

fun TeleportAppHost.openBatteryOptimizationSettings() {
    val intent =
        Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    runCatching { appContext.startActivity(intent) }
}

fun TeleportAppHost.openIssuesPage(copy: UiCopy) {
    if (!openExternalWebUrl(appContext, GITHUB_ISSUES_URL)) {
        postNotice(String.format(Locale.US, copy.issuesLaunchErrorTemplate, GITHUB_ISSUES_URL))
    }
}

fun TeleportAppHost.connectPeer(
    deviceId: String,
    addresses: List<String>,
    port: Int,
) = launchNodeAction { it.connectPeer(deviceId, addresses, port) }

fun TeleportAppHost.reconnectPeer(
    peer: PeerStatus,
    copy: UiCopy,
) {
    val currentNode = nodeOrNull ?: return
    val addr = peer.address
    val port = peer.port
    if (addr == null || port == null) {
        postNotice(copy.peerOfflineError)
        return
    }
    postNotice(copy.connectingToPeerMsg)
    scope.launch {
        val ok = runCatching { currentNode.connectPeer(peer.deviceId, listOf(addr), port) }.isSuccess
        if (!ok) {
            postNotice(copy.peerOfflineError)
        }
    }
}

fun TeleportAppHost.openExportedFile(
    exported: ExportedFile,
    copy: UiCopy,
) {
    if (!launchOpenExportedFile(appContext, exported)) {
        postNotice(copy.cannotOpenFileError)
    }
}

fun TeleportAppHost.shareExportedFile(
    exported: ExportedFile,
    copy: UiCopy,
) {
    if (!launchShareExportedFile(appContext, exported)) {
        postNotice(copy.cannotOpenFileError)
    }
}

fun TeleportAppHost.pairWith(
    addresses: List<String>,
    port: Int,
    copy: UiCopy,
) = launchNodeAction { currentNode ->
    val outcome = currentNode.pairWith(addresses, port)
    postNotice(if (outcome == PairingOutcome.PAIRED) copy.pairingSuccessMsg else copy.pairingFailedMsg)
}

fun TeleportAppHost.confirmPairing() {
    nodeOrNull?.confirmPairing()
}

fun TeleportAppHost.rejectPairing() {
    nodeOrNull?.rejectPairing()
}

fun TeleportAppHost.unpair(deviceId: String) =
    launchNodeAction { currentNode ->
        currentNode.unpair(deviceId)
        clearSelectedPeerIf(deviceId)
    }

fun TeleportAppHost.startRadar() {
    nodeOrNull?.startDiscovery()
}

fun TeleportAppHost.stopRadar() {
    nodeOrNull?.stopDiscovery()
}

private fun grantPersistableTreePermission(
    context: Context,
    uri: Uri,
): Boolean {
    val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
    return runCatching { context.contentResolver.takePersistableUriPermission(uri, flags) }.isSuccess
}

internal fun resolvePeerExporter(
    appContext: Context,
    settings: AppSettings,
    peerDeviceId: String?,
): ReceiveExporter {
    val rawTree =
        peerDeviceId?.let { settings.peerReceiveTreeUris[it] }?.takeIf { it.isNotBlank() }
            ?: settings.receiveTreeUri
    if (!rawTree.isNullOrBlank()) {
        val parsed = runCatching { Uri.parse(rawTree) }.getOrNull()
        if (parsed != null) {
            return AndroidSafTreeExporter(appContext, parsed)
        }
    }
    return AndroidMediaStoreExporter(appContext)
}

internal fun createCameraPhotoTarget(context: Context): Pair<File, Uri>? =
    runCatching {
        val dir = File(context.cacheDir, CAMERA_PHOTO_DIR).apply { mkdirs() }
        pruneOldCameraPhotos(dir)
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss_SSS", Locale.US).format(Date())
        val file = File(dir, "IMG_$stamp.jpg")
        val authority = context.packageName + FILE_PROVIDER_SUFFIX
        val uri = FileProvider.getUriForFile(context, authority, file)
        file to uri
    }.getOrNull()

internal suspend fun sendCapturedPhotoFile(
    node: TeleportNode,
    peerDeviceId: String,
    photoFile: File,
): String? {
    if (!photoFile.isFile || photoFile.length() <= 0L) {
        return null
    }
    return node.sendFiles(peerDeviceId, listOf(LocalFileSource(photoFile, photoFile.name)))
}

internal suspend fun pushCurrentClipboardToPeer(
    context: Context,
    node: TeleportNode,
    peerDeviceId: String,
    copy: UiCopy,
): String {
    val payload = AndroidClipboardBridge.readCurrentClip(context) ?: return copy.clipboardEmptyNotice
    val sent =
        when (payload) {
            is AndroidClipPayload.Text -> node.pushClipboardText(peerDeviceId, payload.text)
            is AndroidClipPayload.Png -> node.pushClipboardPng(peerDeviceId, payload.bytes)
        }
    return if (sent) copy.clipboardSentNotice else copy.clipboardEmptyNotice
}

private const val MAX_EXTERNAL_RECEIPT_BYTES = 1_048_576
private const val RECEIPT_READ_BUFFER_BYTES = 8192

internal fun verifyExternalReceiptUri(
    context: Context,
    node: TeleportNode,
    uri: Uri,
): ReceiptVerification {
    val readResult =
        runCatching {
            context.contentResolver.openInputStream(uri)?.use { input ->
                val out = java.io.ByteArrayOutputStream()
                val buf = ByteArray(RECEIPT_READ_BUFFER_BYTES)
                var total = 0
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    total += n
                    if (total > MAX_EXTERNAL_RECEIPT_BYTES) {
                        return@use null to true
                    }
                    out.write(buf, 0, n)
                }
                out.toByteArray() to false
            }
        }.getOrNull()
    if (readResult == null) {
        return ReceiptVerification(
            valid = false,
            receipt = null,
            signatureOk = false,
            trustedSigner = null,
            errors = listOf("Không đọc được file biên lai"),
        )
    }
    val (bytes, tooLarge) = readResult
    if (tooLarge || bytes == null) {
        return ReceiptVerification(
            valid = false,
            receipt = null,
            signatureOk = false,
            trustedSigner = null,
            errors = listOf("File biên lai vượt quá giới hạn 1 MiB"),
        )
    }
    return node.verifyReceiptBytes(bytes)
}

internal fun openExternalWebUrl(
    context: Context,
    url: String,
): Boolean =
    runCatching {
        val intent =
            Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
        context.startActivity(intent)
        true
    }.getOrDefault(false)

private fun pruneOldCameraPhotos(dir: File) {
    val files = dir.listFiles()?.sortedByDescending { it.lastModified() }.orEmpty()
    for (old in files.drop(MAX_CAMERA_PHOTOS)) {
        runCatching { old.delete() }
    }
}

internal const val GITHUB_ISSUES_URL = "https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/issues"
private const val CAMERA_PHOTO_DIR = "camera_photos"
private const val FILE_PROVIDER_SUFFIX = ".fileprovider"
private const val MAX_CAMERA_PHOTOS = 10
