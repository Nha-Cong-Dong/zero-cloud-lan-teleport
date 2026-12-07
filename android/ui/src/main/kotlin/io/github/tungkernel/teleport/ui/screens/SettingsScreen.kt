package io.github.tungkernel.teleport.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.accentLabelFor
import io.github.tungkernel.teleport.ui.formatSafTreeLabel

private const val MB_PER_SEC = 1024L * 1024L

private val SpeedOptions =
    listOf(
        0L to null,
        (5L * MB_PER_SEC) to "5 MB/s",
        (20L * MB_PER_SEC) to "20 MB/s",
        (50L * MB_PER_SEC) to "50 MB/s",
    )

private val AcceptTimeoutOptions =
    listOf(
        30 to "30s",
        60 to "60s",
        120 to "120s",
        300 to "300s",
    )

/** Màn hình cài đặt thiết bị, thư mục lưu SAF, giới hạn tốc độ, giao diện và ngôn ngữ. */
@Composable
fun SettingsScreen(
    settings: AppSettings,
    shortFingerprint: String,
    localEndpoints: List<String>,
    copy: UiCopy,
    onSaveName: (String) -> Unit,
    onToggleStealth: (Boolean) -> Unit,
    onToggleBackgroundListen: (Boolean) -> Unit,
    onToggleAutoAccept: (Boolean) -> Unit,
    onSelectAcceptTimeout: (Int) -> Unit,
    onSelectSpeedLimit: (Long) -> Unit,
    onSelectFolderUri: (Uri?) -> Unit,
    onSelectTheme: (String) -> Unit,
    onSelectAccent: (String) -> Unit,
    onSelectLanguage: (String) -> Unit,
) {
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) {
                onSelectFolderUri(uri)
            }
        }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            IdentityCard(shortFingerprint = shortFingerprint, localEndpoints = localEndpoints, copy = copy)
        }
        item {
            DeviceNameEditorCard(
                currentName = settings.deviceName,
                copy = copy,
                onSaveName = onSaveName,
            )
        }
        item {
            PrivacyAndTransferCard(
                settings = settings,
                copy = copy,
                onToggleStealth = onToggleStealth,
                onToggleBackgroundListen = onToggleBackgroundListen,
                onToggleAutoAccept = onToggleAutoAccept,
                onSelectAcceptTimeout = onSelectAcceptTimeout,
                onSelectSpeedLimit = onSelectSpeedLimit,
                onChooseFolder = { folderLauncher.launch(null) },
                onResetFolder = { onSelectFolderUri(null) },
            )
        }
        item {
            AppearanceSettingsCard(
                settings = settings,
                copy = copy,
                onSelectTheme = onSelectTheme,
                onSelectAccent = onSelectAccent,
                onSelectLanguage = onSelectLanguage,
            )
        }
    }
}

@Composable
private fun IdentityCard(
    shortFingerprint: String,
    localEndpoints: List<String>,
    copy: UiCopy,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp)) {
            Text(text = copy.identityLabel, style = MaterialTheme.typography.titleSmall)
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = shortFingerprint,
                style = MaterialTheme.typography.titleMedium,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.primary,
            )
            if (localEndpoints.isNotEmpty()) {
                Spacer(modifier = Modifier.height(10.dp))
                Text(text = copy.localEndpointLabel, style = MaterialTheme.typography.labelMedium)
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = localEndpoints.joinToString(", "),
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun DeviceNameEditorCard(
    currentName: String,
    copy: UiCopy,
    onSaveName: (String) -> Unit,
) {
    var draftName by remember(currentName) { mutableStateOf(currentName) }
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = draftName,
                onValueChange = { draftName = it },
                label = { Text(text = copy.deviceNameLabel) },
                modifier = Modifier.weight(1f),
                singleLine = true,
            )
            Spacer(modifier = Modifier.width(8.dp))
            Button(onClick = { onSaveName(draftName) }) {
                Text(text = copy.saveLabel)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PrivacyAndTransferCard(
    settings: AppSettings,
    copy: UiCopy,
    onToggleStealth: (Boolean) -> Unit,
    onToggleBackgroundListen: (Boolean) -> Unit,
    onToggleAutoAccept: (Boolean) -> Unit,
    onSelectAcceptTimeout: (Int) -> Unit,
    onSelectSpeedLimit: (Long) -> Unit,
    onChooseFolder: () -> Unit,
    onResetFolder: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp)) {
            SettingsToggleRow(
                title = copy.stealthLabel,
                subtitle = copy.stealthHint,
                checked = settings.stealth,
                onCheckedChange = onToggleStealth,
            )
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            SettingsToggleRow(
                title = copy.backgroundListenLabel,
                subtitle = copy.backgroundListenHint,
                checked = settings.backgroundListen,
                onCheckedChange = onToggleBackgroundListen,
            )
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            SettingsToggleRow(
                title = copy.autoAcceptLabel,
                subtitle = copy.autoAcceptHint,
                checked = settings.autoAccept,
                onCheckedChange = onToggleAutoAccept,
            )
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            AcceptTimeoutSection(
                selectedSec = settings.acceptTimeoutSec,
                copy = copy,
                onSelectAcceptTimeout = onSelectAcceptTimeout,
            )
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            SpeedLimitSection(
                selectedLimit = settings.speedLimitBytesPerSec,
                copy = copy,
                onSelectSpeedLimit = onSelectSpeedLimit,
            )
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            ReceiveFolderRow(
                receiveTreeUri = settings.receiveTreeUri,
                copy = copy,
                onChooseFolder = onChooseFolder,
                onResetFolder = onResetFolder,
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AcceptTimeoutSection(
    selectedSec: Int,
    copy: UiCopy,
    onSelectAcceptTimeout: (Int) -> Unit,
) {
    Text(text = copy.acceptTimeoutLabel, style = MaterialTheme.typography.titleSmall)
    Spacer(modifier = Modifier.height(6.dp))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((seconds, label) in AcceptTimeoutOptions) {
            FilterChip(
                selected = selectedSec == seconds,
                onClick = { onSelectAcceptTimeout(seconds) },
                label = { Text(text = label) },
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SpeedLimitSection(
    selectedLimit: Long,
    copy: UiCopy,
    onSelectSpeedLimit: (Long) -> Unit,
) {
    Text(text = copy.speedLimitLabel, style = MaterialTheme.typography.titleSmall)
    Spacer(modifier = Modifier.height(6.dp))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((limitBytes, label) in SpeedOptions) {
            FilterChip(
                selected = selectedLimit == limitBytes,
                onClick = { onSelectSpeedLimit(limitBytes) },
                label = { Text(text = label ?: copy.speedUnlimited) },
            )
        }
    }
}

@Composable
private fun SettingsToggleRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = Modifier.weight(1f).padding(end = 12.dp)) {
            Text(text = title, style = MaterialTheme.typography.titleSmall)
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

@Composable
private fun ReceiveFolderRow(
    receiveTreeUri: String?,
    copy: UiCopy,
    onChooseFolder: () -> Unit,
    onResetFolder: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Text(text = copy.receiveFolderLabel, style = MaterialTheme.typography.titleSmall)
        Text(
            text = formatSafTreeLabel(receiveTreeUri) ?: copy.defaultFolderValue,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(modifier = Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = onChooseFolder) {
                Text(text = copy.chooseFolderLabel)
            }
            if (receiveTreeUri != null) {
                TextButton(onClick = onResetFolder) {
                    Text(text = copy.resetDefaultLabel)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AppearanceSettingsCard(
    settings: AppSettings,
    copy: UiCopy,
    onSelectTheme: (String) -> Unit,
    onSelectAccent: (String) -> Unit,
    onSelectLanguage: (String) -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp)) {
            Text(text = copy.themeLabel, style = MaterialTheme.typography.titleSmall)
            Spacer(modifier = Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(
                    selected = settings.themeMode == AppSettings.THEME_SYSTEM,
                    onClick = { onSelectTheme(AppSettings.THEME_SYSTEM) },
                    label = { Text(text = copy.themeSystem) },
                )
                FilterChip(
                    selected = settings.themeMode == AppSettings.THEME_LIGHT,
                    onClick = { onSelectTheme(AppSettings.THEME_LIGHT) },
                    label = { Text(text = copy.themeLight) },
                )
                FilterChip(
                    selected = settings.themeMode == AppSettings.THEME_DARK,
                    onClick = { onSelectTheme(AppSettings.THEME_DARK) },
                    label = { Text(text = copy.themeDark) },
                )
            }
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            Text(text = copy.accentLabel, style = MaterialTheme.typography.titleSmall)
            Spacer(modifier = Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (accent in AppSettings.VALID_ACCENTS) {
                    FilterChip(
                        selected = settings.accentColor == accent,
                        onClick = { onSelectAccent(accent) },
                        label = { Text(text = accentLabelFor(copy, accent)) },
                    )
                }
            }
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            Text(text = copy.languageLabel, style = MaterialTheme.typography.titleSmall)
            Spacer(modifier = Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(
                    selected = settings.language == AppSettings.LANG_VI,
                    onClick = { onSelectLanguage(AppSettings.LANG_VI) },
                    label = { Text(text = copy.languageVi) },
                )
                FilterChip(
                    selected = settings.language == AppSettings.LANG_EN,
                    onClick = { onSelectLanguage(AppSettings.LANG_EN) },
                    label = { Text(text = copy.languageEn) },
                )
            }
        }
    }
}
