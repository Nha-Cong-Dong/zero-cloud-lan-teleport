package io.github.tungkernel.teleport.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.ui.PendingShare
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.formatShareItemsCount

/** Màn hình danh sách thiết bị đã ghép đôi và tiếp nhận Share Sheet chờ gửi. */
@Composable
fun DeviceListScreen(
    peers: List<PeerStatus>,
    pendingShare: PendingShare?,
    copy: UiCopy,
    onSelectPeer: (PeerStatus) -> Unit,
    onConnectPeer: (PeerStatus) -> Unit,
    onCancelShare: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        if (pendingShare != null) {
            SharePendingBanner(
                pendingShare = pendingShare,
                copy = copy,
                onCancel = onCancelShare,
            )
        }
        if (peers.isEmpty()) {
            EmptyPeersState(copy = copy)
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(peers, key = { it.deviceId }) { peer ->
                    PeerRowCard(
                        peer = peer,
                        copy = copy,
                        onOpen = { onSelectPeer(peer) },
                        onConnect = { onConnectPeer(peer) },
                    )
                }
            }
        }
    }
}

@Composable
private fun SharePendingBanner(
    pendingShare: PendingShare,
    copy: UiCopy,
    onCancel: () -> Unit,
) {
    val summary =
        when (pendingShare) {
            is PendingShare.Text -> pendingShare.text.take(64)
            is PendingShare.Files -> formatShareItemsCount(copy, pendingShare.uris.size)
        }
    Surface(
        color = MaterialTheme.colorScheme.primaryContainer,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
        shape = MaterialTheme.shapes.medium,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "${copy.shareBannerTitle} ($summary)",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = copy.shareBannerHint,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            TextButton(onClick = onCancel) {
                Text(text = copy.cancelLabel)
            }
        }
    }
}

@Composable
private fun EmptyPeersState(copy: UiCopy) {
    Box(
        modifier = Modifier.fillMaxSize().padding(32.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(
                painter = painterResource(id = R.drawable.ic_devices),
                contentDescription = null,
                modifier = Modifier.size(48.dp),
                tint = MaterialTheme.colorScheme.primary,
            )
            Spacer(modifier = Modifier.height(16.dp))
            Text(
                text = copy.noDevicesTitle,
                style = MaterialTheme.typography.titleMedium,
                textAlign = TextAlign.Center,
            )
            Spacer(modifier = Modifier.height(8.dp))
            Text(
                text = copy.noDevicesHint,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
        }
    }
}

@Composable
private fun PeerRowCard(
    peer: PeerStatus,
    copy: UiCopy,
    onOpen: () -> Unit,
    onConnect: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onOpen),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val dotColor =
                if (peer.online) {
                    MaterialTheme.colorScheme.primary
                } else {
                    MaterialTheme.colorScheme.outline
                }
            Box(modifier = Modifier.size(10.dp).clip(CircleShape).background(dotColor))
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = peer.name,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                val statusText = if (peer.online) copy.onlineLabel else copy.offlineLabel
                val addrSuffix = peer.address?.let { " - $it" }.orEmpty()
                Text(
                    text = "$statusText$addrSuffix",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    text = peer.shortFingerprint,
                    style = MaterialTheme.typography.labelSmall,
                    fontFamily = FontFamily.Monospace,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (!peer.online && peer.address != null && peer.port != null) {
                OutlinedButton(onClick = onConnect) {
                    Text(text = copy.connectLabel)
                }
            }
        }
    }
}
