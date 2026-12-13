package io.github.tungkernel.teleport.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.SegmentedControl
import io.github.tungkernel.teleport.ui.components.SettingRow
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens

private val ONBOARDING_LOGO_BG = Color(0xFF141416)

/**
 * Màn hình chào một bước ở lần mở đầu tiên: đặt tên máy thân thiện (thay mã phần cứng khó nhận biết),
 * chọn ngôn ngữ/thư mục nhận nếu muốn, rồi bắt đầu sử dụng.
 */
@Composable
fun OnboardingScreen(
    settings: AppSettings,
    copy: UiCopy,
    onSelectLanguage: (String) -> Unit,
    onSelectFolderUri: (Uri?) -> Unit,
    onComplete: (String) -> Unit,
) {
    val t = Teleport.tokens
    var nameDraft by rememberSaveable { mutableStateOf(settings.deviceName) }
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onSelectFolderUri(uri)
        }
    val submit: () -> Unit = {
        val clean = nameDraft.trim()
        if (clean.isNotEmpty()) {
            onComplete(clean)
        }
    }
    Column(
        modifier =
            Modifier
                .fillMaxSize()
                .background(t.surface)
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            modifier = Modifier.widthIn(max = 460.dp).fillMaxWidth(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            OnboardingBrandHeader(copy)
            SegmentedControl(
                options = listOf(AppSettings.LANG_VI to copy.languageVi, AppSettings.LANG_EN to copy.languageEn),
                selected = settings.language,
                onSelect = onSelectLanguage,
                modifier = Modifier.fillMaxWidth(),
            )
            OnboardingNameField(nameDraft, copy, { nameDraft = it }, submit)
            OnboardingFolderCard(settings.receiveTreeUri, copy, { folderLauncher.launch(null) }) {
                onSelectFolderUri(null)
            }
            NoticeBanner(copy.onboardingNotificationHint, Tone.ACCENT, icon = R.drawable.ic_info)
            Spacer(Modifier.height(4.dp))
            PrimaryButton(copy.onboardingStartLabel, submit, Modifier.fillMaxWidth(), nameDraft.isNotBlank())
        }
    }
}

@Composable
private fun OnboardingBrandHeader(copy: UiCopy) {
    val t = Teleport.tokens
    Spacer(Modifier.height(8.dp))
    Box(
        modifier =
            Modifier
                .size(64.dp)
                .clip(RoundedCornerShape(TeleportDimens.RadiusBlock))
                .background(ONBOARDING_LOGO_BG),
        contentAlignment = Alignment.Center,
    ) {
        Image(
            painter = painterResource(R.drawable.ic_launcher_foreground),
            contentDescription = null,
            modifier = Modifier.size(60.dp),
        )
    }
    Text(
        text = copy.onboardingTitle,
        style = MaterialTheme.typography.headlineSmall,
        color = t.text,
        textAlign = TextAlign.Center,
    )
    ToneText(text = copy.onboardingSubtitle, tone = Tone.MUTED, textAlign = TextAlign.Center)
}

@Composable
private fun OnboardingNameField(
    nameDraft: String,
    copy: UiCopy,
    onNameChange: (String) -> Unit,
    onSubmit: () -> Unit,
) {
    val t = Teleport.tokens
    SettingRow(
        title = copy.deviceNameLabel,
        description = copy.deviceNameHint,
        below = {
            val shape = RoundedCornerShape(TeleportDimens.RadiusControl)
            BasicTextField(
                value = nameDraft,
                onValueChange = onNameChange,
                singleLine = true,
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
                cursorBrush = SolidColor(t.accentStrong),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { onSubmit() }),
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .heightIn(min = 44.dp)
                        .clip(shape)
                        .background(t.surface)
                        .border(TeleportDimens.Hairline, t.borderStrong, shape)
                        .padding(horizontal = 12.dp, vertical = 11.dp),
            )
        },
    )
}

@Composable
private fun OnboardingFolderCard(
    receiveTreeUri: String?,
    copy: UiCopy,
    onPickFolder: () -> Unit,
    onResetFolder: () -> Unit,
) {
    SettingRow(
        title = copy.receiveFolderLabel,
        description = formatSafTreeLabel(receiveTreeUri) ?: copy.defaultFolderValue,
        below = {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SecondaryButton(
                    text = copy.chooseFolderLabel,
                    icon = R.drawable.ic_folder,
                    onClick = onPickFolder,
                )
                if (receiveTreeUri != null) {
                    QuietButton(text = copy.resetDefaultLabel, onClick = onResetFolder)
                }
            }
        },
    )
}
