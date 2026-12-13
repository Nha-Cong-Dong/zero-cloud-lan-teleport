package io.github.tungkernel.teleport.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.ui.BuildConfig
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.accentLabelFor
import io.github.tungkernel.teleport.ui.components.AccentSwatches
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.EmptyState
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.LabeledSwitch
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.SegmentedControl
import io.github.tungkernel.teleport.ui.components.SettingRow
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.accentSwatch
import java.util.Locale

/** Sáu mục cài đặt, cùng tên và thứ tự với thanh bên Cài đặt của bản máy tính. */
private enum class SettingsSection(
    val id: String,
    @DrawableRes val icon: Int,
) {
    GENERAL("general", R.drawable.ic_settings),
    APPEARANCE("appearance", R.drawable.ic_color),
    PRIVACY("privacy", R.drawable.ic_eye_off),
    TRUSTED("trusted", R.drawable.ic_shield_checkmark),
    TRANSFER("transfer", R.drawable.ic_arrow_swap),
    ADVANCED("advanced", R.drawable.ic_wrench),
    ;

    fun title(copy: UiCopy): String =
        when (this) {
            GENERAL -> copy.sectionGeneral
            APPEARANCE -> copy.sectionAppearance
            PRIVACY -> copy.sectionPrivacy
            TRUSTED -> copy.sectionTrusted
            TRANSFER -> copy.sectionTransfer
            ADVANCED -> copy.sectionAdvanced
        }

    fun summary(data: SettingsData): String {
        val c = data.copy
        val s = data.settings
        return when (this) {
            GENERAL -> s.deviceName
            APPEARANCE -> {
                val modeLabel =
                    when (s.themeMode) {
                        AppSettings.THEME_LIGHT -> c.themeLight
                        AppSettings.THEME_DARK -> c.themeDark
                        else -> c.themeSystem
                    }
                val langLabel = if (s.language == AppSettings.LANG_EN) c.languageEn else c.languageVi
                "$modeLabel · ${accentLabelFor(c, s.accentColor)} · $langLabel"
            }
            PRIVACY -> if (s.stealth) c.switchOn else c.switchOff
            TRUSTED -> String.format(Locale.US, c.trustedCountTemplate, data.peers.size)
            TRANSFER -> {
                val speedText =
                    if (s.speedLimitBytesPerSec == 0L) {
                        c.speedUnlimited
                    } else {
                        "${s.speedLimitBytesPerSec / MIB} MB/s"
                    }
                "${if (s.autoAccept) c.switchOn else c.switchOff} · $speedText"
            }
            ADVANCED -> BuildConfig.VERSION_NAME
        }
    }

    companion object {
        fun fromId(id: String?): SettingsSection? = entries.firstOrNull { it.id == id }
    }
}

private const val MIB = 1024L * 1024L
private val SpeedOptions = listOf(0L, 5L * MIB, 20L * MIB, 50L * MIB)
private val AcceptTimeoutOptions = listOf(30, 60, 120, 300)
private val RetentionDayOptions = listOf(3, 7, 14, 30)

private data class SettingsData(
    val settings: AppSettings,
    val peers: List<PeerStatus>,
    val pendingReceives: List<TransferSnapshot>,
    val stagingBytes: Long,
    val shortFingerprint: String,
    val localEndpoints: List<String>,
    val copy: UiCopy,
)

private data class SettingsActions(
    val onSaveName: (String) -> Unit,
    val onToggleStealth: (Boolean) -> Unit,
    val onToggleBackgroundListen: (Boolean) -> Unit,
    val onToggleSubfolderPerTransfer: (Boolean) -> Unit,
    val onToggleAutoAccept: (Boolean) -> Unit,
    val onSelectAcceptTimeout: (Int) -> Unit,
    val onSelectSpeedLimit: (Long) -> Unit,
    val onSelectRetentionDays: (Int) -> Unit,
    val onDiscardPendingReceives: () -> Unit,
    val onChooseFolder: () -> Unit,
    val onResetFolder: () -> Unit,
    val onSelectTheme: (String) -> Unit,
    val onSelectAccent: (String) -> Unit,
    val onSelectLanguage: (String) -> Unit,
    val onOpenPeerInfo: (PeerStatus) -> Unit,
    val onRequestUnpair: (PeerStatus) -> Unit,
    val onRequestClearAllHistory: () -> Unit,
    val onOpenBatterySettings: () -> Unit,
    val onCopiedValue: (String) -> Unit,
)

/**
 * Trang Cài đặt: danh sách 6 mục cuộn được kèm tóm tắt giá trị hiện tại, hỗ trợ 2 cột trên màn rộng.
 */
@Composable
fun SettingsScreen(
    section: String?,
    wide: Boolean,
    settings: AppSettings,
    peers: List<PeerStatus>,
    pendingReceives: List<TransferSnapshot>,
    stagingBytes: Long,
    shortFingerprint: String,
    localEndpoints: List<String>,
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onBack: () -> Unit,
    onOpenSection: (String) -> Unit,
    onSaveName: (String) -> Unit,
    onToggleStealth: (Boolean) -> Unit,
    onToggleBackgroundListen: (Boolean) -> Unit,
    onToggleSubfolderPerTransfer: (Boolean) -> Unit,
    onToggleAutoAccept: (Boolean) -> Unit,
    onSelectAcceptTimeout: (Int) -> Unit,
    onSelectSpeedLimit: (Long) -> Unit,
    onSelectRetentionDays: (Int) -> Unit,
    onDiscardPendingReceives: () -> Unit,
    onSelectFolderUri: (Uri?) -> Unit,
    onSelectTheme: (String) -> Unit,
    onSelectAccent: (String) -> Unit,
    onSelectLanguage: (String) -> Unit,
    onOpenPeerInfo: (PeerStatus) -> Unit,
    onUnpair: (String) -> Unit,
    onClearAllHistory: () -> Unit,
    onOpenBatterySettings: () -> Unit,
    onCopiedValue: (String) -> Unit,
) {
    val opened = SettingsSection.fromId(section)
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onSelectFolderUri(uri)
        }
    var unpairTarget by remember { mutableStateOf<PeerStatus?>(null) }
    var confirmClearHistory by remember { mutableStateOf(false) }
    val data = SettingsData(settings, peers, pendingReceives, stagingBytes, shortFingerprint, localEndpoints, copy)
    val actions =
        SettingsActions(
            onSaveName = onSaveName,
            onToggleStealth = onToggleStealth,
            onToggleBackgroundListen = onToggleBackgroundListen,
            onToggleSubfolderPerTransfer = onToggleSubfolderPerTransfer,
            onToggleAutoAccept = onToggleAutoAccept,
            onSelectAcceptTimeout = onSelectAcceptTimeout,
            onSelectSpeedLimit = onSelectSpeedLimit,
            onSelectRetentionDays = onSelectRetentionDays,
            onDiscardPendingReceives = onDiscardPendingReceives,
            onChooseFolder = { folderLauncher.launch(null) },
            onResetFolder = { onSelectFolderUri(null) },
            onSelectTheme = onSelectTheme,
            onSelectAccent = onSelectAccent,
            onSelectLanguage = onSelectLanguage,
            onOpenPeerInfo = onOpenPeerInfo,
            onRequestUnpair = { unpairTarget = it },
            onRequestClearAllHistory = { confirmClearHistory = true },
            onOpenBatterySettings = onOpenBatterySettings,
            onCopiedValue = onCopiedValue,
        )

    Column(modifier = modifier.background(Teleport.tokens.surface).imePadding()) {
        val title = if (opened != null && !wide) opened.title(copy) else copy.settingsTitle
        PageTopBar(title = title, onBack = onBack, backLabel = copy.backLabel)
        SettingsBody(wide = wide, opened = opened, data = data, actions = actions, onOpenSection = onOpenSection)
    }
    SettingsDialogs(
        unpairTarget = unpairTarget,
        confirmClearHistory = confirmClearHistory,
        copy = copy,
        onDismissUnpair = { unpairTarget = null },
        onConfirmUnpair = { target ->
            unpairTarget = null
            onUnpair(target.deviceId)
        },
        onDismissClearHistory = { confirmClearHistory = false },
        onConfirmClearHistory = {
            confirmClearHistory = false
            onClearAllHistory()
        },
    )
}

@Composable
private fun SettingsDialogs(
    unpairTarget: PeerStatus?,
    confirmClearHistory: Boolean,
    copy: UiCopy,
    onDismissUnpair: () -> Unit,
    onConfirmUnpair: (PeerStatus) -> Unit,
    onDismissClearHistory: () -> Unit,
    onConfirmClearHistory: () -> Unit,
) {
    unpairTarget?.let { target ->
        UnpairConfirmDialog(
            copy = copy,
            peerName = target.name,
            onDismiss = onDismissUnpair,
            onConfirm = { onConfirmUnpair(target) },
        )
    }
    if (confirmClearHistory) {
        ClearHistoryConfirmDialog(
            title = copy.clearAllHistoryConfirmTitle,
            body = copy.clearAllHistoryConfirmBody,
            confirmLabel = copy.confirmLabel,
            cancelLabel = copy.cancelLabel,
            onDismiss = onDismissClearHistory,
            onConfirm = onConfirmClearHistory,
        )
    }
}

@Composable
private fun SettingsBody(
    wide: Boolean,
    opened: SettingsSection?,
    data: SettingsData,
    actions: SettingsActions,
    onOpenSection: (String) -> Unit,
) {
    val t = Teleport.tokens
    var wideSelected by rememberSaveable { mutableStateOf(SettingsSection.GENERAL.id) }
    if (wide) {
        Row(modifier = Modifier.fillMaxSize()) {
            LazyColumn(
                modifier = Modifier.width(248.dp).fillMaxHeight().background(t.sidebar).navigationBarsPadding(),
                contentPadding = PaddingValues(12.dp),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                items(SettingsSection.entries) { s ->
                    SectionNavItem(
                        section = s,
                        data = data,
                        selected = s.id == wideSelected,
                        showSummary = false,
                        onClick = { wideSelected = s.id },
                    )
                }
            }
            VerticalDivider(color = t.border)
            val chosen = SettingsSection.fromId(wideSelected) ?: SettingsSection.GENERAL
            SectionList(Modifier.weight(1f)) { sectionContent(chosen, data, actions) }
        }
    } else if (opened == null) {
        LazyColumn(
            modifier = Modifier.fillMaxSize().navigationBarsPadding(),
            contentPadding = PaddingValues(12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            items(SettingsSection.entries) { s ->
                SectionNavItem(
                    section = s,
                    data = data,
                    selected = false,
                    showChevron = true,
                    showSummary = true,
                    onClick = { onOpenSection(s.id) },
                )
            }
        }
    } else {
        SectionList(Modifier.fillMaxSize()) { sectionContent(opened, data, actions) }
    }
}

@Composable
private fun SectionList(
    modifier: Modifier,
    content: LazyListScope.() -> Unit,
) {
    LazyColumn(
        modifier = modifier.fillMaxWidth().navigationBarsPadding(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
        content = content,
    )
}

/** Mục trên danh sách Cài đặt: biểu tượng + tên + tóm tắt giá trị hiện tại. */
@Composable
private fun SectionNavItem(
    section: SettingsSection,
    data: SettingsData,
    selected: Boolean,
    showChevron: Boolean = false,
    showSummary: Boolean = false,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.RadiusCard)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(shape)
                .background(if (selected) t.selected else Color.Transparent)
                .clickable(role = Role.Tab, onClick = onClick)
                .heightIn(min = 58.dp)
                .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier
                .width(3.dp)
                .height(22.dp)
                .clip(RoundedCornerShape(2.dp))
                .background(if (selected) t.accentStrong else Color.Transparent),
        )
        Spacer(Modifier.width(10.dp))
        Icon(
            painter = painterResource(section.icon),
            contentDescription = null,
            tint = t.text,
            modifier = Modifier.size(20.dp),
        )
        Spacer(Modifier.width(14.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = section.title(data.copy),
                style = MaterialTheme.typography.bodyLarge,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (showSummary) {
                ToneText(
                    text = section.summary(data),
                    tone = Tone.MUTED,
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 1,
                )
            }
        }
        if (showChevron) {
            Spacer(Modifier.width(8.dp))
            Icon(
                painter = painterResource(R.drawable.ic_chevron_left),
                contentDescription = null,
                tint = t.textMuted,
                modifier = Modifier.size(18.dp).rotate(ROTATE_HALF),
            )
        }
    }
}

private const val ROTATE_HALF = 180f

private fun LazyListScope.sectionContent(
    section: SettingsSection,
    data: SettingsData,
    actions: SettingsActions,
) {
    when (section) {
        SettingsSection.GENERAL -> generalSection(data, actions)
        SettingsSection.APPEARANCE -> appearanceSection(data, actions)
        SettingsSection.PRIVACY -> privacySection(data, actions)
        SettingsSection.TRUSTED -> trustedSection(data, actions)
        SettingsSection.TRANSFER -> transferSection(data, actions)
        SettingsSection.ADVANCED -> advancedSection(data, actions)
    }
}

private fun LazyListScope.generalSection(
    data: SettingsData,
    actions: SettingsActions,
) {
    val copy = data.copy
    val settings = data.settings
    item { DeviceNameRow(settings.deviceName, copy, actions.onSaveName) }
    item {
        SettingRow(
            title = copy.receiveFolderLabel,
            description = formatSafTreeLabel(settings.receiveTreeUri) ?: copy.defaultFolderValue,
            below = {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SecondaryButton(
                        text = copy.chooseFolderLabel,
                        icon = R.drawable.ic_folder,
                        onClick = actions.onChooseFolder,
                    )
                    if (settings.receiveTreeUri != null) {
                        QuietButton(text = copy.resetDefaultLabel, onClick = actions.onResetFolder)
                    }
                }
            },
        )
    }
    item {
        SwitchRow(
            copy.subfolderPerTransferLabel,
            copy.subfolderPerTransferHint,
            settings.subfolderPerTransfer,
            copy,
            actions.onToggleSubfolderPerTransfer,
        )
    }
    item {
        SwitchRow(
            copy.backgroundListenLabel,
            copy.backgroundListenHint,
            settings.backgroundListen,
            copy,
            actions.onToggleBackgroundListen,
        )
    }
}

private fun LazyListScope.appearanceSection(
    data: SettingsData,
    actions: SettingsActions,
) {
    val copy = data.copy
    val settings = data.settings
    item {
        SettingRow(title = copy.themeLabel, description = copy.themeHint, below = {
            SegmentedControl(
                options =
                    listOf(
                        AppSettings.THEME_SYSTEM to copy.themeSystem,
                        AppSettings.THEME_LIGHT to copy.themeLight,
                        AppSettings.THEME_DARK to copy.themeDark,
                    ),
                selected = settings.themeMode,
                onSelect = actions.onSelectTheme,
                modifier = Modifier.fillMaxWidth(),
            )
        })
    }
    item {
        val dark = Teleport.tokens.isDark
        SettingRow(
            title = copy.accentLabel,
            description = copy.accentHint,
            below = {
                AccentSwatches(
                    accents = AppSettings.ACCENTS.map { it to accentLabelFor(copy, it) },
                    selected = settings.accentColor,
                    swatchColor = { accentSwatch(it, dark) },
                    onSelect = actions.onSelectAccent,
                )
                Spacer(Modifier.height(6.dp))
                ToneText(
                    text = accentLabelFor(copy, settings.accentColor),
                    tone = Tone.MUTED,
                    style = MaterialTheme.typography.bodySmall,
                )
            },
        )
    }
    item {
        SettingRow(title = copy.languageLabel, below = {
            SegmentedControl(
                options = listOf(AppSettings.LANG_VI to copy.languageVi, AppSettings.LANG_EN to copy.languageEn),
                selected = settings.language,
                onSelect = actions.onSelectLanguage,
                modifier = Modifier.fillMaxWidth(),
            )
        })
    }
}

private fun LazyListScope.privacySection(
    data: SettingsData,
    actions: SettingsActions,
) {
    val copy = data.copy
    item {
        SwitchRow(
            copy.stealthLabel,
            copy.stealthHint,
            data.settings.stealth,
            copy,
            actions.onToggleStealth,
        )
    }
    item {
        SettingRow(
            title = copy.clearAllHistoryLabel.trimEnd('…'),
            description = copy.clearAllHistoryHint,
            below = {
                SecondaryButton(
                    text = copy.clearAllHistoryLabel,
                    icon = R.drawable.ic_delete,
                    onClick = actions.onRequestClearAllHistory,
                )
            },
        )
    }
}

private fun LazyListScope.trustedSection(
    data: SettingsData,
    actions: SettingsActions,
) {
    val copy = data.copy
    if (data.peers.isEmpty()) {
        item {
            EmptyState(
                title = copy.noDevicesTitle,
                body = copy.noDevicesHint,
                icon = R.drawable.ic_shield_checkmark,
            )
        }
        return
    }
    for (peer in data.peers) {
        item(key = peer.deviceId) {
            val t = Teleport.tokens
            val shape = RoundedCornerShape(TeleportDimens.RadiusCard)
            Row(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .clip(shape)
                        .background(t.surfaceRaised)
                        .border(TeleportDimens.Hairline, t.border, shape)
                        .clickable(role = Role.Button, onClick = { actions.onOpenPeerInfo(peer) })
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                DeviceAvatar(os = peer.os, online = peer.online)
                Spacer(Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = peer.name,
                        style = MaterialTheme.typography.titleSmall,
                        color = t.text,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    ToneText(
                        text = presenceLine(peer.online, peer.os, null, copy),
                        tone = Tone.MUTED,
                        style = MaterialTheme.typography.bodySmall,
                        maxLines = 1,
                    )
                    ToneText(
                        text = peer.shortFingerprint,
                        tone = Tone.MUTED,
                        style = MaterialTheme.typography.labelSmall,
                        maxLines = 1,
                    )
                }
                QuietButton(
                    text = copy.unpairLabel,
                    danger = true,
                    onClick = { actions.onRequestUnpair(peer) },
                )
            }
        }
    }
}

private fun LazyListScope.transferSection(
    data: SettingsData,
    actions: SettingsActions,
) {
    val copy = data.copy
    val settings = data.settings
    item { SwitchRow(copy.autoAcceptLabel, copy.autoAcceptHint, settings.autoAccept, copy, actions.onToggleAutoAccept) }
    item { AcceptTimeoutSettingRow(settings.acceptTimeoutSec, copy, actions.onSelectAcceptTimeout) }
    item { SpeedLimitSettingRow(settings.speedLimitBytesPerSec, copy, actions.onSelectSpeedLimit) }
    item { TempRetentionSettingRow(settings.tempRetentionDays, copy, actions.onSelectRetentionDays) }
    item { PendingReceivesSettingRow(data, actions.onDiscardPendingReceives) }
}

@Composable
private fun AcceptTimeoutSettingRow(
    selectedSec: Int,
    copy: UiCopy,
    onSelect: (Int) -> Unit,
) {
    SettingRow(title = copy.acceptTimeoutLabel, description = copy.acceptTimeoutHint, below = {
        val options = (AcceptTimeoutOptions + selectedSec).distinct().sorted()
        SegmentedControl(
            options = options.map { it to "${it}s" },
            selected = selectedSec,
            onSelect = onSelect,
            modifier = Modifier.fillMaxWidth(),
        )
    })
}

@Composable
private fun SpeedLimitSettingRow(
    selectedLimit: Long,
    copy: UiCopy,
    onSelect: (Long) -> Unit,
) {
    SettingRow(title = copy.speedLimitLabel, description = copy.speedLimitHint, below = {
        val options = (SpeedOptions + selectedLimit).distinct().sorted()
        SegmentedControl(
            options = options.map { it to if (it == 0L) copy.speedUnlimited else "${it / MIB} MB/s" },
            selected = selectedLimit,
            onSelect = onSelect,
            modifier = Modifier.fillMaxWidth(),
        )
    })
}

@Composable
private fun TempRetentionSettingRow(
    selectedDays: Int,
    copy: UiCopy,
    onSelect: (Int) -> Unit,
) {
    SettingRow(title = copy.tempRetentionLabel, description = copy.tempRetentionHint, below = {
        val options = (RetentionDayOptions + selectedDays).distinct().sorted()
        SegmentedControl(
            options = options.map { it to String.format(Locale.US, copy.daysTemplate, it) },
            selected = selectedDays,
            onSelect = onSelect,
            modifier = Modifier.fillMaxWidth(),
        )
    })
}

@Composable
private fun PendingReceivesSettingRow(
    data: SettingsData,
    onDiscardAll: () -> Unit,
) {
    val copy = data.copy
    val hasPending = data.pendingReceives.isNotEmpty() || data.stagingBytes > 0L
    val desc =
        if (!hasPending) {
            copy.pendingReceivesEmpty
        } else {
            String.format(
                Locale.US,
                copy.pendingReceivesSummaryTemplate,
                data.pendingReceives.size,
                formatByteSize(data.stagingBytes, data.settings.language),
            )
        }
    SettingRow(
        title = copy.pendingReceivesLabel,
        description = desc,
        trailing =
            if (data.pendingReceives.isNotEmpty()) {
                { QuietButton(text = copy.discardPendingLabel, danger = true, onClick = onDiscardAll) }
            } else {
                null
            },
    )
}

private fun LazyListScope.advancedSection(
    data: SettingsData,
    actions: SettingsActions,
) {
    val copy = data.copy
    item { IdentitySettingRow(data.shortFingerprint, copy, actions.onCopiedValue) }
    item { LocalEndpointsSettingRow(data.localEndpoints, copy, actions.onCopiedValue) }
    item {
        SettingRow(
            title = copy.batteryOptimizationLabel,
            description = copy.batteryOptimizationHint,
            below = {
                SecondaryButton(
                    text = copy.openBatterySettingsLabel,
                    icon = R.drawable.ic_wrench,
                    onClick = actions.onOpenBatterySettings,
                )
            },
        )
    }
    item {
        SettingRow(
            title = copy.appVersionLabel,
            trailing = { ToneText(text = BuildConfig.VERSION_NAME, tone = Tone.MUTED) },
        )
    }
    item {
        SettingRow(
            title = copy.licenseLabel,
            trailing = { ToneText(text = "GPL-3.0-or-later", tone = Tone.MUTED) },
        )
    }
}

@Composable
private fun IdentitySettingRow(
    shortFingerprint: String,
    copy: UiCopy,
    onCopiedValue: (String) -> Unit,
) {
    val clipboard = LocalClipboardManager.current
    SettingRow(
        title = copy.identityLabel,
        trailing = {
            IconAction(
                icon = R.drawable.ic_copy,
                contentDescription = copy.copyLabel,
                onClick = {
                    clipboard.setText(AnnotatedString(shortFingerprint))
                    onCopiedValue(shortFingerprint)
                },
            )
        },
        below = {
            Text(text = shortFingerprint, fontFamily = FontFamily.Monospace, color = Teleport.tokens.accentText)
        },
    )
}

@Composable
private fun LocalEndpointsSettingRow(
    localEndpoints: List<String>,
    copy: UiCopy,
    onCopiedValue: (String) -> Unit,
) {
    val clipboard = LocalClipboardManager.current
    val joined = localEndpoints.joinToString("\n")
    val first = localEndpoints.firstOrNull()
    SettingRow(
        title = copy.localEndpointLabel,
        trailing =
            if (first != null) {
                {
                    IconAction(
                        icon = R.drawable.ic_copy,
                        contentDescription = copy.copyAddressLabel,
                        onClick = {
                            clipboard.setText(AnnotatedString(first))
                            onCopiedValue(first)
                        },
                    )
                }
            } else {
                null
            },
        below = {
            Text(
                text = joined.ifEmpty { copy.localEndpointEmpty },
                fontFamily = FontFamily.Monospace,
                color = Teleport.tokens.text,
            )
        },
    )
}

@Composable
private fun SwitchRow(
    title: String,
    description: String,
    checked: Boolean,
    copy: UiCopy,
    onChange: (Boolean) -> Unit,
) {
    SettingRow(
        title = title,
        description = description,
        trailing = {
            LabeledSwitch(
                checked = checked,
                onCheckedChange = onChange,
                onLabel = copy.switchOn,
                offLabel = copy.switchOff,
            )
        },
    )
}

@Composable
private fun DeviceNameRow(
    currentName: String,
    copy: UiCopy,
    onSaveName: (String) -> Unit,
) {
    val t = Teleport.tokens
    var draft by remember(currentName) { mutableStateOf(currentName) }
    val canSave = draft.isNotBlank() && draft.trim() != currentName
    val submit = { if (canSave) onSaveName(draft.trim()) }
    SettingRow(title = copy.deviceNameLabel, description = copy.deviceNameHint, below = {
        Row(verticalAlignment = Alignment.CenterVertically) {
            val shape = RoundedCornerShape(TeleportDimens.RadiusControl)
            BasicTextField(
                value = draft,
                onValueChange = { draft = it },
                singleLine = true,
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
                cursorBrush = SolidColor(t.accentStrong),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { submit() }),
                modifier =
                    Modifier
                        .weight(1f)
                        .heightIn(min = 44.dp)
                        .clip(shape)
                        .background(t.surfaceRaised)
                        .border(TeleportDimens.Hairline, t.borderStrong, shape)
                        .padding(horizontal = 12.dp, vertical = 11.dp),
            )
            Spacer(Modifier.width(10.dp))
            PrimaryButton(text = copy.saveLabel, onClick = submit, enabled = canSave)
        }
    })
}
