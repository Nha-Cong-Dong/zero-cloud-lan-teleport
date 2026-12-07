package io.github.tungkernel.teleport.ui.components

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy

/** Hộp thoại đối chiếu mã ghép đôi 6 số (`XXX XXX`). */
@Composable
fun PairingDialog(
    prompt: PairingPrompt,
    copy: UiCopy,
    onConfirm: () -> Unit,
    onReject: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onReject,
        icon = {
            Icon(
                painter = painterResource(id = R.drawable.ic_shield),
                contentDescription = null,
            )
        },
        title = { Text(text = copy.pairingTitle) },
        text = { PairingDialogBody(prompt = prompt, copy = copy) },
        confirmButton = {
            Button(onClick = onConfirm) {
                Text(text = copy.confirmLabel)
            }
        },
        dismissButton = {
            TextButton(onClick = onReject) {
                Text(text = copy.rejectLabel)
            }
        },
    )
}

@Composable
private fun PairingDialogBody(
    prompt: PairingPrompt,
    copy: UiCopy,
) {
    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            text = "${prompt.peerName} (${prompt.peerOs})",
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(modifier = Modifier.height(8.dp))
        Text(
            text = copy.pairingSubtitle,
            style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(modifier = Modifier.height(16.dp))
        Text(
            text = prompt.formattedCode,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Bold,
            fontSize = 32.sp,
            letterSpacing = 3.sp,
            color = MaterialTheme.colorScheme.primary,
        )
    }
}
