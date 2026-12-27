package io.github.tungkernel.teleport.ui

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.WebGuestController
import io.github.tungkernel.teleport.app.WebGuestTimelineItem
import io.github.tungkernel.teleport.net.WebGuestDefaults
import io.github.tungkernel.teleport.net.WebGuestScope
import io.github.tungkernel.teleport.net.WebGuestSharedFile
import io.github.tungkernel.teleport.net.WebGuestTreeEntry
import kotlinx.coroutines.launch
import java.io.ByteArrayInputStream
import java.io.InputStream
import java.util.Locale
import java.util.UUID

/** Mở phiên Chia sẻ qua trình duyệt với đầy đủ tùy chọn quyền, 1 lượt, tự nhận và thời hạn. */
fun TeleportAppHost.startWebGuestSession(
    scope: WebGuestScope = WebGuestScope.BOTH,
    oneShot: Boolean = false,
    autoAccept: Boolean = true,
    inactivityTimeoutSec: Long = WebGuestDefaults.DEFAULT_TIMEOUT_SEC,
    preferredIp: String? = null,
) {
    val wgCopy = webGuestCopyFor(settings.value.language)
    this.scope.launch {
        try {
            webGuestController.start(
                scope = scope,
                oneShot = oneShot,
                autoAccept = autoAccept,
                inactivityTimeoutSec = inactivityTimeoutSec,
                preferredIp = preferredIp,
                requireLanNetwork = true,
            )
        } catch (err: IllegalStateException) {
            if (err.message == WebGuestController.ERROR_NO_LAN) {
                showNotice(wgCopy.noLanError)
            } else {
                showNotice(formatErrorForUser(err, copyForLanguage(settings.value.language)))
            }
        } catch (err: Exception) {
            showNotice(formatErrorForUser(err, copyForLanguage(settings.value.language)))
        }
    }
}

/** Khởi động lại phiên với cấu hình quyền/1 lượt mới (giữ các tệp đang chia sẻ nếu phù hợp). */
fun TeleportAppHost.restartWebGuestSession(
    scope: WebGuestScope,
    oneShot: Boolean,
    autoAccept: Boolean,
    inactivityTimeoutSec: Long,
    preferredIp: String? = null,
) {
    val wgCopy = webGuestCopyFor(settings.value.language)
    this.scope.launch {
        runCatching { webGuestController.stop() }
        try {
            webGuestController.start(
                scope = scope,
                oneShot = oneShot,
                autoAccept = autoAccept,
                inactivityTimeoutSec = inactivityTimeoutSec,
                preferredIp = preferredIp,
                requireLanNetwork = true,
            )
        } catch (err: IllegalStateException) {
            if (err.message == WebGuestController.ERROR_NO_LAN) {
                showNotice(wgCopy.noLanError)
            } else {
                showNotice(formatErrorForUser(err, copyForLanguage(settings.value.language)))
            }
        } catch (err: Exception) {
            showNotice(formatErrorForUser(err, copyForLanguage(settings.value.language)))
        }
    }
}

/** Chia sẻ danh sách [Uri] ảnh/tệp trực tiếp từ `ContentResolver` sang phiên Web Guest (không copy cache). */
fun TeleportAppHost.shareUrisToWebGuest(
    uris: List<Uri>,
    peerId: String? = null,
) {
    if (uris.isEmpty()) return
    val currentScope = webGuestSession.value?.scope ?: WebGuestScope.BOTH
    val wgCopy = webGuestCopyFor(settings.value.language)
    if (!currentScope.allowsDownload) {
        showNotice(wgCopy.receiveOnlyShareHint)
        return
    }
    scope.launch {
        runActionSafely {
            val items = uris.mapNotNull { uri -> buildSharedFileFromUri(appContext, uri, peerId) }
            if (items.isNotEmpty()) {
                webGuestController.addSharedFiles(items)
            }
        }
    }
}

/** Chia sẻ thư mục SAF (`ACTION_OPEN_DOCUMENT_TREE`) sang phiên Web Guest. */
fun TeleportAppHost.shareFolderTreeToWebGuest(
    treeUri: Uri,
    peerId: String? = null,
) {
    val currentScope = webGuestSession.value?.scope ?: WebGuestScope.BOTH
    val wgCopy = webGuestCopyFor(settings.value.language)
    if (!currentScope.allowsDownload) {
        showNotice(wgCopy.receiveOnlyShareHint)
        return
    }
    scope.launch {
        runActionSafely {
            val folderItem = buildSharedFolderFromTreeUri(appContext, treeUri, peerId)
            if (folderItem != null) {
                webGuestController.addSharedFiles(listOf(folderItem))
            }
        }
    }
}

fun TeleportAppHost.removeWebGuestSharedFile(fileId: String) {
    scope.launch {
        runCatching { webGuestController.removeSharedFile(fileId) }
    }
}

fun TeleportAppHost.sendWebGuestText(
    text: String,
    peerId: String? = null,
) {
    val clean = text.trim()
    if (clean.isEmpty()) return
    scope.launch {
        runActionSafely {
            webGuestController.sendText(clean, peerId)
        }
    }
}

fun TeleportAppHost.resolveWebGuestUploadRequest(
    uploadId: String,
    accept: Boolean,
) {
    scope.launch {
        runCatching { webGuestController.resolveUploadRequest(uploadId, accept) }
    }
}

fun TeleportAppHost.cancelWebGuestUpload(uploadId: String) {
    scope.launch {
        runCatching { webGuestController.cancelUpload(uploadId) }
    }
}

fun TeleportAppHost.updateWebGuestDisplayIp(ip: String) {
    scope.launch {
        runCatching { webGuestController.updateDisplayIp(ip) }
    }
}

fun TeleportAppHost.extendWebGuestSession() {
    scope.launch {
        runCatching { webGuestController.extendSession() }
    }
}

fun TeleportAppHost.updateWebGuestAutoAccept(enabled: Boolean) {
    scope.launch {
        runCatching { webGuestController.updateAutoAccept(enabled) }
    }
}

fun TeleportAppHost.updateWebGuestTimeout(seconds: Long) {
    scope.launch {
        runCatching { webGuestController.updateInactivityTimeout(seconds) }
    }
}

/** Chuyển nội dung từ Android Share Sheet (`PendingShare`) thẳng vào phiên Chia sẻ qua trình duyệt. */
fun TeleportAppHost.sharePendingToWebGuest() {
    val pending = consumePendingShare() ?: return
    val wgCopy = webGuestCopyFor(settings.value.language)
    scope.launch {
        if (!webGuestController.isRunning) {
            try {
                webGuestController.start(requireLanNetwork = true)
            } catch (err: IllegalStateException) {
                if (err.message == WebGuestController.ERROR_NO_LAN) {
                    showNotice(wgCopy.noLanError)
                } else {
                    showNotice(formatErrorForUser(err, copyForLanguage(settings.value.language)))
                }
                return@launch
            } catch (err: Exception) {
                showNotice(formatErrorForUser(err, copyForLanguage(settings.value.language)))
                return@launch
            }
        }
        when (pending) {
            is PendingShare.Text -> {
                val clean = pending.text.trim()
                if (clean.isNotEmpty()) {
                    runActionSafely { webGuestController.sendText(clean) }
                }
            }
            is PendingShare.Files -> {
                runActionSafely {
                    val items = pending.uris.mapNotNull { uri -> buildSharedFileFromUri(appContext, uri, null) }
                    if (items.isNotEmpty()) {
                        webGuestController.addSharedFiles(items)
                    }
                }
            }
        }
    }
}

fun TeleportAppHost.openWebGuestReceivedFile(
    item: WebGuestTimelineItem.ReceivedFile,
    copy: UiCopy,
) {
    val exported = ExportedFile(item.displayName, item.relPath, item.location)
    if (!launchOpenExportedFile(appContext, exported)) {
        showNotice(copy.cannotOpenFileError)
    }
}

fun TeleportAppHost.shareWebGuestReceivedFile(
    item: WebGuestTimelineItem.ReceivedFile,
    copy: UiCopy,
) {
    val exported = ExportedFile(item.displayName, item.relPath, item.location)
    if (!launchShareExportedFile(appContext, exported)) {
        showNotice(copy.cannotOpenFileError)
    }
}

/** Nạp font `BricolageGrotesque` sẵn có trong `res/font` để máy chủ Web dùng chung không trùng nhị phân. */
@SuppressLint("ResourceType")
internal fun loadBundledWebFontBytes(context: Context): ByteArray? =
    runCatching {
        context.resources.openRawResource(R.font.bricolage_grotesque).use { it.readBytes() }
    }.getOrNull()

internal fun formatWifiQrPayload(
    ssid: String,
    password: String,
    security: String,
    hidden: Boolean,
): String? {
    val cleanSsid = ssid.trim()
    if (cleanSsid.isEmpty()) return null
    val sec = security.uppercase(Locale.US)
    val wireSec = if (sec == "NOPASS") "nopass" else sec
    if (sec != "NOPASS" && password.isEmpty()) return null
    val escSsid = escapeWifiField(cleanSsid)
    val escPwd = if (sec == "NOPASS") "" else escapeWifiField(password)
    val hiddenPart = if (hidden) "H:true;" else ""
    return "WIFI:T:$wireSec;S:$escSsid;P:$escPwd;$hiddenPart;"
}

private fun escapeWifiField(value: String): String =
    buildString(value.length) {
        for (ch in value) {
            if (ch == '\\' || ch == ';' || ch == ',' || ch == ':' || ch == '"') {
                append('\\')
            }
            append(ch)
        }
    }

private fun buildSharedFileFromUri(
    context: Context,
    uri: Uri,
    peerId: String?,
): WebGuestSharedFile? {
    val resolver = context.applicationContext.contentResolver
    var displayName = uri.lastPathSegment?.substringAfterLast('/') ?: "file.bin"
    var sizeBytes = -1L
    runCatching {
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                val nameIdx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sizeIdx = c.getColumnIndex(OpenableColumns.SIZE)
                if (nameIdx >= 0 && !c.isNull(nameIdx)) displayName = c.getString(nameIdx)
                if (sizeIdx >= 0 && !c.isNull(sizeIdx)) sizeBytes = c.getLong(sizeIdx)
            }
        }
    }
    if (sizeBytes < 0L) {
        sizeBytes = runCatching { resolver.openFileDescriptor(uri, "r")?.use { it.statSize } ?: -1L }.getOrDefault(-1L)
    }
    if (sizeBytes < 0L) return null
    val mime = runCatching { resolver.getType(uri) }.getOrNull()
    val id = UUID.randomUUID().toString().replace("-", "").take(SHARED_ID_LEN)
    return WebGuestSharedFile(
        id = id,
        name = displayName,
        sizeBytes = sizeBytes,
        openStream = { openUriStreamOrEmpty(context, uri) },
        isDir = false,
        peerId = peerId,
        mimeType = mime,
        previewUri = uri.toString(),
    )
}

private fun buildSharedFolderFromTreeUri(
    context: Context,
    treeUri: Uri,
    peerId: String?,
): WebGuestSharedFile? {
    val resolver = context.applicationContext.contentResolver
    val rootDocId = runCatching { DocumentsContract.getTreeDocumentId(treeUri) }.getOrNull() ?: return null
    val rootUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, rootDocId)
    var folderName = rootDocId.substringAfterLast('/').substringAfterLast(':').ifBlank { "Folder" }
    runCatching {
        resolver.query(rootUri, arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst() && !c.isNull(0)) {
                folderName = c.getString(0)
            }
        }
    }
    val collected = mutableListOf<WebGuestTreeEntry>()
    collectSafTreeEntries(context, treeUri, rootDocId, "", collected)
    val totalSize = collected.sumOf { it.sizeBytes }
    val id = UUID.randomUUID().toString().replace("-", "").take(SHARED_ID_LEN)
    return WebGuestSharedFile(
        id = id,
        name = folderName,
        sizeBytes = totalSize,
        openStream = { ByteArrayInputStream(ByteArray(0)) },
        isDir = true,
        peerId = peerId,
        treeEntriesProvider = { collected },
    )
}

private fun collectSafTreeEntries(
    context: Context,
    treeUri: Uri,
    parentDocId: String,
    prefix: String,
    out: MutableList<WebGuestTreeEntry>,
) {
    if (out.size > WebGuestDefaults.MAX_TREE_ITEMS) return
    val resolver = context.applicationContext.contentResolver
    val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId)
    val projection =
        arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_SIZE,
        )
    runCatching {
        resolver.query(childrenUri, projection, null, null, null)?.use { cursor ->
            while (cursor.moveToNext() && out.size <= WebGuestDefaults.MAX_TREE_ITEMS) {
                val docId = cursor.getString(COL_DOC_ID)
                val name = cursor.getString(COL_DISPLAY_NAME)
                if (docId != null && name != null) {
                    val mime = cursor.getString(COL_MIME_TYPE) ?: "application/octet-stream"
                    val size = if (cursor.isNull(COL_SIZE)) 0L else cursor.getLong(COL_SIZE)
                    val rel = if (prefix.isEmpty()) name else "$prefix/$name"
                    if (mime == DocumentsContract.Document.MIME_TYPE_DIR) {
                        collectSafTreeEntries(context, treeUri, docId, rel, out)
                    } else {
                        val docUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)
                        val low = mime.lowercase(Locale.US)
                        out.add(
                            WebGuestTreeEntry(
                                relPath = rel,
                                name = name,
                                sizeBytes = size.coerceAtLeast(0L),
                                mimeType = mime,
                                isImage = low.startsWith("image/") && low != "image/svg+xml",
                                isMedia = low in WebGuestDefaults.INLINE_MEDIA_MIMES,
                                openStream = { openUriStreamOrEmpty(context, docUri) },
                            ),
                        )
                    }
                }
            }
        }
    }
}

private fun openUriStreamOrEmpty(
    context: Context,
    uri: Uri,
): InputStream = context.applicationContext.contentResolver.openInputStream(uri) ?: ByteArrayInputStream(ByteArray(0))

private const val SHARED_ID_LEN = 12
private const val COL_DOC_ID = 0
private const val COL_DISPLAY_NAME = 1
private const val COL_MIME_TYPE = 2
private const val COL_SIZE = 3
