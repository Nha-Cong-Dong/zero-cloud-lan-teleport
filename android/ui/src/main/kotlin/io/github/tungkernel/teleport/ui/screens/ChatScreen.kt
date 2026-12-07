package io.github.tungkernel.teleport.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferNoteKey
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.app.formatTransferNote
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.hasActiveTransfer

/** Luồng trao đổi tin nhắn `chat_text` và truyền tệp trực tiếp với một máy tin cậy. */
@Composable
fun ChatScreen(
    peer: PeerStatus,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    language: String,
    copy: UiCopy,
    snackbarHostState: SnackbarHostState,
    onBack: () -> Unit,
    onSendChat: (String) -> Unit,
    onSendUris: (List<Uri>) -> Unit,
    onSendTreeUri: (Uri) -> Unit,
    onAcceptTransfer: (String) -> Unit,
    onRejectTransfer: (String) -> Unit,
    onCancelTransfer: (String) -> Unit,
    onUnpair: () -> Unit,
) {
    var inputText by rememberSaveable { mutableStateOf("") }
    var showUnpairConfirm by remember { mutableStateOf(false) }
    val picker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
            if (uris.isNotEmpty()) onSendUris(uris)
        }
    val folderPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onSendTreeUri(uri)
        }

    Scaffold(
        topBar = {
            ChatTopBar(peer = peer, copy = copy, onBack = onBack, onRequestUnpair = { showUnpairConfirm = true })
        },
        snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
        bottomBar = {
            ChatComposerBar(
                text = inputText,
                copy = copy,
                enabled = peer.online,
                onTextChange = { inputText = it },
                onAttach = { picker.launch(arrayOf("*/*")) },
                onAttachFolder = { folderPicker.launch(null) },
                onSend = {
                    if (inputText.isNotBlank()) {
                        onSendChat(inputText)
                        inputText = ""
                    }
                },
            )
        },
    ) { innerPadding ->
        ChatTimelineBody(
            messages = messages,
            transfers = transfers,
            language = language,
            copy = copy,
            modifier = Modifier.padding(innerPadding),
            onAcceptTransfer = onAcceptTransfer,
            onRejectTransfer = onRejectTransfer,
            onCancelTransfer = onCancelTransfer,
        )
    }

    if (showUnpairConfirm) {
        UnpairConfirmDialog(
            copy = copy,
            onDismiss = { showUnpairConfirm = false },
            onConfirm = {
                showUnpairConfirm = false
                onUnpair()
            },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChatTopBar(
    peer: PeerStatus,
    copy: UiCopy,
    onBack: () -> Unit,
    onRequestUnpair: () -> Unit,
) {
    TopAppBar(
        navigationIcon = {
            IconButton(onClick = onBack) {
                Icon(painter = painterResource(id = R.drawable.ic_back), contentDescription = null)
            }
        },
        title = {
            Column {
                Text(text = peer.name, style = MaterialTheme.typography.titleMedium)
                Text(
                    text = if (peer.online) copy.onlineLabel else copy.offlineLabel,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        actions = {
            TextButton(onClick = onRequestUnpair) {
                Text(text = copy.unpairLabel)
            }
        },
    )
}

@Composable
private fun ChatTimelineBody(
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    language: String,
    copy: UiCopy,
    modifier: Modifier,
    onAcceptTransfer: (String) -> Unit,
    onRejectTransfer: (String) -> Unit,
    onCancelTransfer: (String) -> Unit,
) {
    if (messages.isEmpty() && transfers.isEmpty()) {
        Box(modifier = modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
            Text(
                text = copy.chatEmptyHint,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        return
    }
    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        items(messages, key = { "msg_${it.msgId}" }) { msg ->
            ChatBubble(entry = msg)
        }
        items(transfers, key = { "tx_${it.transferId}" }) { transfer ->
            TransferProgressCard(
                transfer = transfer,
                language = language,
                copy = copy,
                onAccept = { onAcceptTransfer(transfer.transferId) },
                onReject = { onRejectTransfer(transfer.transferId) },
                onCancel = { onCancelTransfer(transfer.transferId) },
            )
        }
    }
}

@Composable
private fun ChatBubble(entry: ChatEntry) {
    val align = if (entry.outgoing) Alignment.CenterEnd else Alignment.CenterStart
    val container =
        if (entry.outgoing) {
            MaterialTheme.colorScheme.primaryContainer
        } else {
            MaterialTheme.colorScheme.surfaceVariant
        }
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = align) {
        Surface(
            color = container,
            shape = MaterialTheme.shapes.medium,
            modifier = Modifier.widthIn(max = 280.dp),
        ) {
            Text(
                text = entry.text,
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
            )
        }
    }
}

@Composable
private fun TransferProgressCard(
    transfer: TransferSnapshot,
    language: String,
    copy: UiCopy,
    onAccept: () -> Unit,
    onReject: () -> Unit,
    onCancel: () -> Unit,
) {
    val title =
        if (transfer.direction == Direction.RECEIVE) copy.incomingTransferTitle else copy.outgoingTransferTitle
    val ratio =
        if (transfer.totalBytes > 0L) {
            (transfer.completedBytes.toFloat() / transfer.totalBytes.toFloat()).coerceIn(0f, 1f)
        } else {
            1f
        }
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(14.dp)) {
            Text(
                text = "$title (${transfer.totalFiles}) - ${transfer.currentFileName}",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(modifier = Modifier.height(6.dp))
            LinearProgressIndicator(progress = { ratio }, modifier = Modifier.fillMaxWidth())
            Spacer(modifier = Modifier.height(6.dp))
            val sizeLine = "${formatByteSize(transfer.completedBytes)} / ${formatByteSize(transfer.totalBytes)}"
            val resolvedNote =
                if (transfer.statusNoteKey != TransferNoteKey.NONE) {
                    formatTransferNote(transfer.statusNoteKey, language)
                } else {
                    transfer.statusMessage
                }
            val statusLine = resolvedNote.ifBlank { transfer.status.name }
            Text(
                text = "$sizeLine - $statusLine",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            TransferCardActions(
                transfer = transfer,
                copy = copy,
                onAccept = onAccept,
                onReject = onReject,
                onCancel = onCancel,
            )
        }
    }
}

@Composable
private fun TransferCardActions(
    transfer: TransferSnapshot,
    copy: UiCopy,
    onAccept: () -> Unit,
    onReject: () -> Unit,
    onCancel: () -> Unit,
) {
    if (transfer.direction == Direction.RECEIVE && transfer.status == TransferStatus.WAITING) {
        Spacer(modifier = Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = onAccept) { Text(text = copy.acceptLabel) }
            OutlinedButton(onClick = onReject) { Text(text = copy.rejectLabel) }
        }
    } else if (hasActiveTransfer(listOf(transfer))) {
        Spacer(modifier = Modifier.height(8.dp))
        OutlinedButton(onClick = onCancel) { Text(text = copy.cancelLabel) }
    }
}

@Composable
private fun ChatComposerBar(
    text: String,
    copy: UiCopy,
    enabled: Boolean,
    onTextChange: (String) -> Unit,
    onAttach: () -> Unit,
    onAttachFolder: () -> Unit,
    onSend: () -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 2.dp,
        modifier = Modifier.navigationBarsPadding().imePadding(),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onAttach, enabled = enabled) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_attach),
                    contentDescription = copy.attachLabel,
                )
            }
            IconButton(onClick = onAttachFolder, enabled = enabled) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_folder),
                    contentDescription = copy.attachFolderLabel,
                )
            }
            OutlinedTextField(
                value = text,
                onValueChange = onTextChange,
                placeholder = { Text(text = copy.messageHint) },
                modifier = Modifier.weight(1f),
                singleLine = false,
                maxLines = 3,
                enabled = enabled,
            )
            Spacer(modifier = Modifier.width(6.dp))
            IconButton(onClick = onSend, enabled = enabled && text.isNotBlank()) {
                Icon(
                    painter = painterResource(id = R.drawable.ic_send),
                    contentDescription = copy.sendLabel,
                )
            }
        }
    }
}

@Composable
private fun UnpairConfirmDialog(
    copy: UiCopy,
    onDismiss: () -> Unit,
    onConfirm: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(text = copy.unpairConfirmTitle) },
        text = { Text(text = copy.unpairConfirmBody) },
        confirmButton = {
            Button(onClick = onConfirm) { Text(text = copy.confirmLabel) }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text(text = copy.cancelLabel) }
        },
    )
}
