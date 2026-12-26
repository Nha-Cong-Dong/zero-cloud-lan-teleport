package io.github.tungkernel.teleport.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.core.PairingTimings
import io.github.tungkernel.teleport.core.WARN_RECENT_CODES
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.theme.CODE_FONT_SCALE
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import kotlinx.coroutines.delay
import java.util.Locale

/**
 * Hộp đối chiếu mã ghép đôi, đúng thứ tự chống giả mã của mvp mục 7.2 như `pairing.py` bản máy tính:
 * tiêu đề chỉ “Ghép đôi” → dòng đầu cố định theo vai → mã 6 số trong hai nhóm ba ô → cảnh báo nhiều mã →
 * tên máy kia → đếm ngược → “Không trùng” / “Trùng khớp”. Trước khi bấm “Trùng khớp”, đóng hộp là “Không trùng”.
 * [waitingForPeer] = true sau khi đã bấm “Trùng khớp”: chỉ còn dòng chờ và nút “Đóng”.
 */
@Composable
fun PairingDialog(
    prompt: PairingPrompt,
    waitingForPeer: Boolean,
    copy: UiCopy,
    onConfirm: () -> Unit,
    onReject: () -> Unit,
) {
    val t = Teleport.tokens
    Dialog(
        onDismissRequest = onReject,
        properties = DialogProperties(dismissOnClickOutside = false, usePlatformDefaultWidth = false),
    ) {
        Surface(
            shape = RoundedCornerShape(TeleportDimens.MobileRadiusDialog),
            color = t.surfaceRaised,
            contentColor = t.text,
            modifier = Modifier.padding(16.dp).widthIn(max = 460.dp).fillMaxWidth(),
        ) {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()).padding(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                PairingDialogBody(prompt = prompt, copy = copy)
                Spacer(Modifier.height(20.dp))
                PairingDialogFooter(
                    waitingForPeer = waitingForPeer,
                    copy = copy,
                    onConfirm = onConfirm,
                    onReject = onReject,
                )
            }
        }
    }
}

@Composable
private fun PairingDialogBody(
    prompt: PairingPrompt,
    copy: UiCopy,
) {
    Text(
        text = copy.pairingTitle,
        style = MaterialTheme.typography.titleLarge,
        modifier = Modifier.fillMaxWidth().semantics { heading() },
    )
    Spacer(Modifier.height(12.dp))
    Text(
        text = if (prompt.isResponder) copy.pairingRequestHint else copy.pairingCompareHint,
        style = MaterialTheme.typography.bodyMedium,
        modifier = Modifier.fillMaxWidth(),
    )
    Spacer(Modifier.height(20.dp))
    PairingCode(code = prompt.code, label = copy.pairingCodeLabel)
    if (prompt.isResponder && prompt.recentCodes >= WARN_RECENT_CODES) {
        Spacer(Modifier.height(16.dp))
        NoticeBanner(
            text = String.format(Locale.US, copy.pairingWarningTemplate, prompt.recentCodes),
            tone = Tone.WARNING,
            icon = R.drawable.ic_warning,
        )
    }
    Spacer(Modifier.height(16.dp))
    val safePeerName = sanitizePairingDisplayName(prompt.peerName)
    ToneText(
        text =
            String.format(
                Locale.US,
                copy.pairingPeerTemplate,
                safePeerName,
                prompt.peerDeviceId.take(PEER_ID_CHARS),
                prompt.peerAddress.ifBlank { prompt.peerOs },
            ),
        tone = Tone.MUTED,
        modifier = Modifier.fillMaxWidth(),
    )
    val known = prompt.knownName?.let(::sanitizePairingDisplayName)
    if (!known.isNullOrEmpty()) {
        Spacer(Modifier.height(6.dp))
        val rePairText =
            if (known == safePeerName) {
                String.format(Locale.US, copy.pairingKnownNameTemplate, known)
            } else {
                String.format(Locale.US, copy.pairingRenameTemplate, known, safePeerName)
            }
        ToneText(text = rePairText, tone = Tone.MUTED, modifier = Modifier.fillMaxWidth())
    }
    Spacer(Modifier.height(14.dp))
    Countdown(expiresAtMs = prompt.expiresAtMs, copy = copy)
}

internal fun sanitizePairingDisplayName(raw: String): String {
    val sb = StringBuilder(raw.length)
    var count = 0
    for (ch in raw.trim()) {
        val type = Character.getType(ch)
        val hidden =
            type == Character.CONTROL.toInt() ||
                type == Character.FORMAT.toInt() ||
                type == Character.LINE_SEPARATOR.toInt() ||
                type == Character.PARAGRAPH_SEPARATOR.toInt() ||
                ch == '\u200B' ||
                ch == '\uFEFF' ||
                ch == '\u2060'
        sb.append(if (hidden) '·' else ch)
        count++
        if (count >= MAX_PAIRING_NAME_CHARS) {
            if (raw.trim().length > MAX_PAIRING_NAME_CHARS) {
                sb.append('…')
            }
            break
        }
    }
    return sb.toString()
}

private const val MAX_PAIRING_NAME_CHARS = 32

@Composable
private fun PairingDialogFooter(
    waitingForPeer: Boolean,
    copy: UiCopy,
    onConfirm: () -> Unit,
    onReject: () -> Unit,
) {
    if (waitingForPeer) {
        ToneText(text = copy.pairingWaitingPeer, tone = Tone.ACCENT, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(16.dp))
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            SecondaryButton(text = copy.closeLabel, onClick = onReject)
        }
    } else {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End),
        ) {
            SecondaryButton(text = copy.pairNoMatchLabel, onClick = onReject)
            PrimaryButton(text = copy.pairMatchLabel, onClick = onConfirm)
        }
    }
}

private const val PEER_ID_CHARS = 8
private const val CODE_GROUP = 3

/** Mã vẽ thành hai nhóm ba ô bo `RADIUS_CONTROL` viền `border_strong`, tự co trên màn 360 dp tránh tràn. */
@Composable
private fun PairingCode(
    code: String,
    label: String,
) {
    val t = Teleport.tokens
    val digits = code.filter { it.isDigit() }
    val baseSp = MaterialTheme.typography.bodyLarge.fontSize.value * CODE_FONT_SCALE
    BoxWithConstraints(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        val groupGap = if (maxWidth < 300.dp) 10.dp else 14.dp
        val digitGap = if (maxWidth < 300.dp) 4.dp else 6.dp
        val cellW = ((maxWidth - groupGap - digitGap * 4) / 6).coerceIn(32.dp, 46.dp)
        val fontSize = if (cellW < 38.dp) (baseSp * 0.78f).sp else baseSp.sp
        Row(
            modifier =
                Modifier.semantics {
                    contentDescription = "$label ${digits.chunked(CODE_GROUP).joinToString(" ")}"
                },
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.Center,
        ) {
            digits.forEachIndexed { index, ch ->
                if (index == CODE_GROUP) {
                    Spacer(Modifier.width(groupGap))
                } else if (index > 0) {
                    Spacer(Modifier.width(digitGap))
                }
                val shape = RoundedCornerShape(TeleportDimens.MobileRadiusControl)
                Box(
                    modifier =
                        Modifier
                            .width(cellW)
                            .aspectRatio(0.75f)
                            .clip(shape)
                            .background(t.surface)
                            .border(TeleportDimens.Hairline, t.borderStrong, shape),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = ch.toString(),
                        fontSize = fontSize,
                        fontWeight = FontWeight.Bold,
                        fontFamily = FontFamily.Monospace,
                        color = t.text,
                        textAlign = TextAlign.Center,
                    )
                }
            }
        }
    }
}

/** Thanh và chữ đếm ngược “Còn n giây để xác nhận”; chuyển tông cảnh báo khi còn ≤ 10 giây (mvp 7.2). */
@Composable
private fun Countdown(
    expiresAtMs: Long,
    copy: UiCopy,
) {
    if (expiresAtMs <= 0L) return
    val t = Teleport.tokens
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(expiresAtMs) {
        while (now < expiresAtMs) {
            delay(COUNTDOWN_TICK_MS)
            now = System.currentTimeMillis()
        }
    }
    val leftMs = (expiresAtMs - now).coerceAtLeast(0L)
    val leftSec = (leftMs + MS_PER_SEC.toLong() - 1) / MS_PER_SEC.toLong()
    val urgent = isPairingCountdownUrgent(leftSec)
    val totalMs = (PairingTimings.CONFIRM_TIMEOUT * MS_PER_SEC).toLong()
    Column(modifier = Modifier.fillMaxWidth()) {
        LinearProgressIndicator(
            progress = { (leftMs.toFloat() / totalMs).coerceIn(0f, 1f) },
            modifier = Modifier.fillMaxWidth().height(TeleportDimens.ProgressHeight).clip(RoundedCornerShape(2.dp)),
            color = if (urgent) t.warning else t.accentStrong,
            trackColor = t.track,
            gapSize = 0.dp,
            drawStopIndicator = {},
        )
        Spacer(Modifier.height(6.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(
                painter = painterResource(R.drawable.ic_shield_checkmark),
                contentDescription = null,
                tint = if (urgent) t.warning else t.textMuted,
                modifier = Modifier.size(16.dp),
            )
            Spacer(Modifier.width(6.dp))
            ToneText(
                text = String.format(Locale.US, copy.pairingCountdownTemplate, leftSec),
                tone = if (urgent) Tone.WARNING else Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

internal fun isPairingCountdownUrgent(remainingSeconds: Long): Boolean = remainingSeconds in 1L..URGENT_COUNTDOWN_SEC

private const val URGENT_COUNTDOWN_SEC = 10L
private const val COUNTDOWN_TICK_MS = 250L
private const val MS_PER_SEC = 1000.0
