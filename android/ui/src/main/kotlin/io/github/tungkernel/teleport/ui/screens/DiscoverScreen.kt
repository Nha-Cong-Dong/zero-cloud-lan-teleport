package io.github.tungkernel.teleport.ui.screens

import android.provider.Settings
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.EmptyState
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.LabeledSwitch
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.SettingRow
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.components.deviceIconForOs
import io.github.tungkernel.teleport.ui.osLabel
import io.github.tungkernel.teleport.ui.parseManualHostPort
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.TeleportSheetShape
import kotlinx.coroutines.delay
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * Trang “Tìm máy mới”: ô nhập IP + “Ghép đôi”, công tắc “Chờ ghép đôi tạm thời” khi đang bật Ẩn,
 * vòng tròn Radar đồng tâm thật (không méo hình bầu dục, thẻ nền đục không bị xuyên nét) và chế độ danh sách.
 */
@Composable
fun DiscoverScreen(
    discovered: List<DiscoveredDevice>,
    pairedIds: Set<String>,
    localEndpoints: List<String>,
    stealthEnabled: Boolean,
    waitingForPairing: Boolean,
    listMode: Boolean,
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onBack: () -> Unit,
    onStartRadar: () -> Unit,
    onStopRadar: () -> Unit,
    onRescan: () -> Unit,
    onSetListMode: (Boolean) -> Unit,
    onSetWaitingForPairing: (Boolean) -> Unit,
    onPairDiscovered: (DiscoveredDevice) -> Unit,
    onOpenPaired: (DiscoveredDevice) -> Unit,
    onPairManual: (String, Int) -> Unit,
    onInvalidManualAddress: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    onOpenQrScan: () -> Unit = {},
) {
    RadarLifecycleEffect(onStartRadar, onStopRadar) { onSetWaitingForPairing(false) }
    var manualInput by rememberSaveable { mutableStateOf("") }
    var showManualSheet by rememberSaveable { mutableStateOf(false) }
    var rescanTick by remember { mutableIntStateOf(0) }
    var scanningFeedback by remember { mutableStateOf(false) }
    LaunchedEffect(rescanTick) {
        if (rescanTick > 0) {
            scanningFeedback = true
            delay(SCAN_FEEDBACK_MS)
            scanningFeedback = false
        }
    }

    val forceList = discovered.size > MAX_CIRCLE_DEVICES
    val onDevice: (DiscoveredDevice) -> Unit = { d ->
        if (d.deviceId in pairedIds) onOpenPaired(d) else onPairDiscovered(d)
    }
    Column(modifier = modifier.background(Teleport.tokens.surface).navigationBarsPadding().imePadding()) {
        DiscoverTopBar(
            copy = copy,
            scanningFeedback = scanningFeedback,
            onBack = onBack,
        ) {
            rescanTick += 1
            onRescan()
        }
        DiscoverTopBanners(localEndpoints.isNotEmpty(), stealthEnabled, waitingForPairing, copy, onSetWaitingForPairing)
        DiscoverControlsRow(forceList, listMode, copy) { onSetListMode(!listMode) }
        DiscoverQuickActionsRow(
            copy = copy,
            onOpenQrScan = onOpenQrScan,
            onOpenManualIp = { showManualSheet = true },
        )
        DiscoverRadarViewport(
            discovered,
            pairedIds,
            listMode,
            forceList,
            copy,
            Modifier.weight(1f).fillMaxWidth(),
            onDevice,
        )
    }
    if (showManualSheet) {
        DiscoverManualPairModal(
            manualInput = manualInput,
            localEndpoints = localEndpoints,
            copy = copy,
            onValueChange = { manualInput = it },
            onPairManual = onPairManual,
            onInvalidManualAddress = onInvalidManualAddress,
            onCopiedAddress = onCopiedAddress,
            onDismiss = { showManualSheet = false },
        )
    }
}

@Composable
private fun DiscoverManualPairModal(
    manualInput: String,
    localEndpoints: List<String>,
    copy: UiCopy,
    onValueChange: (String) -> Unit,
    onPairManual: (String, Int) -> Unit,
    onInvalidManualAddress: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    ManualPairSheet(
        value = manualInput,
        localEndpoints = localEndpoints,
        copy = copy,
        onValueChange = onValueChange,
        onSubmit = {
            val ep = parseManualHostPort(manualInput)
            if (ep == null) {
                onInvalidManualAddress()
            } else {
                onDismiss()
                onPairManual(ep.ip, ep.port)
            }
        },
        onCopiedAddress = onCopiedAddress,
        onDismiss = onDismiss,
    )
}

@Composable
private fun DiscoverTopBar(
    copy: UiCopy,
    scanningFeedback: Boolean,
    onBack: () -> Unit,
    onRescanClick: () -> Unit,
) {
    PageTopBar(
        title = copy.discoverTitle,
        onBack = onBack,
        backLabel = copy.backLabel,
        actions = {
            QuietButton(
                text = if (scanningFeedback) copy.scanningLabel else copy.rescanLabel,
                icon = R.drawable.ic_arrow_clockwise,
                enabled = !scanningFeedback,
                onClick = onRescanClick,
            )
        },
    )
}

@Composable
private fun DiscoverQuickActionsRow(
    copy: UiCopy,
    onOpenQrScan: () -> Unit,
    onOpenManualIp: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        SecondaryButton(
            text = copy.qrScanButtonLabel,
            icon = R.drawable.ic_qr_code,
            onClick = onOpenQrScan,
            modifier = Modifier.weight(1f),
        )
        SecondaryButton(
            text = copy.manualAddressButtonLabel,
            icon = R.drawable.ic_globe,
            onClick = onOpenManualIp,
            modifier = Modifier.weight(1f),
        )
    }
}

@Composable
private fun DiscoverTopBanners(
    hasLocalEndpoint: Boolean,
    stealthEnabled: Boolean,
    waitingForPairing: Boolean,
    copy: UiCopy,
    onSetWaitingForPairing: (Boolean) -> Unit,
) {
    if (!hasLocalEndpoint) {
        NoticeBanner(
            text = copy.noWifiBanner,
            tone = Tone.WARNING,
            icon = R.drawable.ic_cloud_off,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
        )
    }
    if (stealthEnabled) {
        SettingRow(
            title = copy.waitPairingTitle,
            description = if (waitingForPairing) copy.waitPairingActiveHint else copy.waitPairingInactiveHint,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            trailing = {
                LabeledSwitch(
                    checked = waitingForPairing,
                    onCheckedChange = onSetWaitingForPairing,
                    onLabel = copy.switchOn,
                    offLabel = copy.switchOff,
                )
            },
        )
    }
}

@Composable
private fun DiscoverRadarViewport(
    discovered: List<DiscoveredDevice>,
    pairedIds: Set<String>,
    listMode: Boolean,
    forceList: Boolean,
    copy: UiCopy,
    modifier: Modifier,
    onDevice: (DiscoveredDevice) -> Unit,
) {
    BoxWithConstraints(modifier = modifier) {
        val showList = listMode || forceList || maxHeight < MIN_CIRCLE_HEIGHT
        if (showList) {
            DeviceList(discovered, pairedIds, copy, onDevice)
        } else {
            CircleView(discovered, pairedIds, copy, onDevice)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ManualPairSheet(
    value: String,
    localEndpoints: List<String>,
    copy: UiCopy,
    onValueChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val t = Teleport.tokens
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        shape = TeleportSheetShape,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .imePadding()
                    .padding(horizontal = 20.dp, vertical = 6.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(text = copy.manualAddressButtonLabel, style = MaterialTheme.typography.titleMedium, color = t.text)
            ToneText(text = copy.manualAddressHint, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
            ManualPairInputRow(value = value, copy = copy, onValueChange = onValueChange, onSubmit = onSubmit)
            HorizontalDivider(color = t.border)
            ManualPairLocalEndpointRow(localEndpoints = localEndpoints, copy = copy, onCopiedAddress = onCopiedAddress)
            Spacer(Modifier.height(10.dp))
        }
    }
}

@Composable
private fun ManualPairInputRow(
    value: String,
    copy: UiCopy,
    onValueChange: (String) -> Unit,
    onSubmit: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusControl)
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        BasicTextField(
            value = value,
            onValueChange = onValueChange,
            singleLine = true,
            textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
            cursorBrush = SolidColor(t.accentStrong),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
            keyboardActions = KeyboardActions(onGo = { onSubmit() }),
            modifier =
                Modifier
                    .weight(1f)
                    .heightIn(min = 44.dp)
                    .clip(shape)
                    .background(t.surface)
                    .border(TeleportDimens.Hairline, t.borderStrong, shape)
                    .padding(horizontal = 12.dp, vertical = 11.dp),
            decorationBox = { inner ->
                Box {
                    if (value.isEmpty()) {
                        Text(
                            text = copy.manualAddressPlaceholder,
                            style = MaterialTheme.typography.bodyLarge,
                            color = t.textMuted,
                        )
                    }
                    inner()
                }
            },
        )
        Spacer(Modifier.width(10.dp))
        PrimaryButton(text = copy.pairButtonLabel, onClick = onSubmit, enabled = value.isNotBlank())
    }
}

@Composable
private fun ManualPairLocalEndpointRow(
    localEndpoints: List<String>,
    copy: UiCopy,
    onCopiedAddress: (String) -> Unit,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    val defaultPortSuffix = ":${TeleportClient.DEFAULT_PORT}"
    val displayEndpoints = localEndpoints.map { it.removeSuffix(defaultPortSuffix) }
    val first = displayEndpoints.firstOrNull()
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = Modifier.weight(1f)) {
            ToneText(text = copy.localEndpointLabel, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
            Text(
                text = displayEndpoints.joinToString(", ").ifEmpty { copy.localEndpointEmpty },
                style = MaterialTheme.typography.bodyMedium,
                fontFamily = FontFamily.Monospace,
                color = t.accentText,
            )
        }
        if (first != null) {
            IconAction(
                icon = R.drawable.ic_copy,
                contentDescription = copy.copyAddressLabel,
                onClick = {
                    clipboard.setText(AnnotatedString(first))
                    onCopiedAddress(first)
                },
            )
        }
    }
}

@Composable
private fun DiscoverControlsRow(
    forceList: Boolean,
    listMode: Boolean,
    copy: UiCopy,
    onToggleMode: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        ToneText(
            text = copy.discoverHint,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.bodySmall,
            modifier = Modifier.weight(1f),
        )
        if (!forceList) {
            QuietButton(
                text = if (listMode) copy.circleViewLabel else copy.listViewLabel,
                onClick = onToggleMode,
            )
        }
    }
}

private const val MAX_CIRCLE_DEVICES = 6
private const val SCAN_FEEDBACK_MS = 1400L
private val MIN_CIRCLE_HEIGHT = 280.dp

@Composable
private fun RadarLifecycleEffect(
    onStartRadar: () -> Unit,
    onStopRadar: () -> Unit,
    onLeaveScreen: () -> Unit,
) {
    val currentStart by rememberUpdatedState(onStartRadar)
    val currentStop by rememberUpdatedState(onStopRadar)
    val currentLeave by rememberUpdatedState(onLeaveScreen)
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle) {
        val observer =
            LifecycleEventObserver { _, event ->
                when (event) {
                    Lifecycle.Event.ON_START -> currentStart()
                    Lifecycle.Event.ON_STOP -> currentStop()
                    else -> Unit
                }
            }
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
            currentStop()
            currentLeave()
        }
    }
}

@Composable
private fun CircleView(
    discovered: List<DiscoveredDevice>,
    pairedIds: Set<String>,
    copy: UiCopy,
    onDevice: (DiscoveredDevice) -> Unit,
) {
    val t = Teleport.tokens
    val density = LocalDensity.current
    val pulse = rememberRadarPulse()
    BoxWithConstraints(modifier = Modifier.fillMaxSize().padding(8.dp)) {
        val w = constraints.maxWidth.toFloat()
        val h = constraints.maxHeight.toFloat()
        val card = with(density) { Size(CARD_WIDTH.toPx(), CARD_HEIGHT.toPx()) }
        val minCenterClearance = with(density) { CENTER_CLEARANCE.toPx() }
        // Vòng tròn đồng tâm thực thụ theo cạnh ngắn nhất để không bị méo hình bầu dục trên điện thoại dọc.
        val maxCircleR = (minOf(w - card.width, h - card.height) / 2f).coerceAtLeast(minCenterClearance)
        val innerR = maxOf(minCenterClearance, maxCircleR * INNER_RATIO).coerceAtMost(maxCircleR)
        val visualOuterR = (minOf(w, h) / 2f - with(density) { 12.dp.toPx() }).coerceAtLeast(maxCircleR)
        RadarRingsCanvas(outerRadius = visualOuterR, innerRadius = innerR, pulse = pulse)
        Column(modifier = Modifier.align(Alignment.Center), horizontalAlignment = Alignment.CenterHorizontally) {
            DeviceAvatar(os = "android", size = TeleportDimens.AvatarLarge, highlighted = true)
            Spacer(Modifier.height(6.dp))
            Text(text = copy.youLabel, style = MaterialTheme.typography.titleMedium, color = t.text)
        }
        if (discovered.isEmpty()) {
            ToneText(
                text = copy.radarEmpty,
                tone = Tone.MUTED,
                textAlign = TextAlign.Center,
                modifier = Modifier.align(Alignment.BottomCenter).padding(horizontal = 24.dp, vertical = 16.dp),
            )
        }
        val unpaired = discovered.filter { it.deviceId !in pairedIds }
        val paired = discovered.filter { it.deviceId in pairedIds }
        val singleRing = (maxCircleR - innerR) < card.height * SINGLE_RING_HEIGHT_RATIO
        if (singleRing && unpaired.isNotEmpty() && paired.isNotEmpty()) {
            SingleRingRadarDevices(
                devices = unpaired + paired,
                pairedIds = pairedIds,
                radius = maxCircleR,
                width = w,
                height = h,
                card = card,
                copy = copy,
                onDevice = onDevice,
            )
        } else {
            val pairedRadius = if (unpaired.isEmpty()) maxCircleR else innerR
            val pairedPhase = if (unpaired.isEmpty()) -PI / 2 else PI / 2
            RadarDeviceRing(unpaired, false, maxCircleR, w, h, card, -PI / 2, copy, onDevice)
            RadarDeviceRing(paired, true, pairedRadius, w, h, card, pairedPhase, copy, onDevice)
        }
    }
}

@Composable
private fun SingleRingRadarDevices(
    devices: List<DiscoveredDevice>,
    pairedIds: Set<String>,
    radius: Float,
    width: Float,
    height: Float,
    card: Size,
    copy: UiCopy,
    onDevice: (DiscoveredDevice) -> Unit,
) {
    devices.forEachIndexed { i, d ->
        val angle = -PI / 2 + 2 * PI * i / devices.size
        val cx = width / 2f + radius * cos(angle).toFloat()
        val cy = height / 2f + radius * sin(angle).toFloat()
        val x = (cx - card.width / 2f).coerceIn(0f, (width - card.width).coerceAtLeast(0f))
        val y = (cy - card.height / 2f).coerceIn(0f, (height - card.height).coerceAtLeast(0f))
        DeviceCard(
            device = d,
            paired = d.deviceId in pairedIds,
            copy = copy,
            onClick = { onDevice(d) },
            modifier =
                Modifier
                    .offset { IntOffset(x.roundToInt(), y.roundToInt()) }
                    .size(CARD_WIDTH, CARD_HEIGHT),
        )
    }
}

@Composable
private fun rememberRadarPulse(): Float? {
    val context = LocalContext.current
    val reduceMotion =
        runCatching {
            Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
        }.getOrDefault(false)
    if (reduceMotion) return null
    val transition = rememberInfiniteTransition(label = "radar")
    val anim =
        transition.animateFloat(
            initialValue = 0f,
            targetValue = 1f,
            animationSpec = infiniteRepeatable(tween(RADAR_PULSE_MS, easing = LinearEasing), RepeatMode.Restart),
            label = "pulse",
        )
    return anim.value
}

@Composable
private fun RadarRingsCanvas(
    outerRadius: Float,
    innerRadius: Float,
    pulse: Float?,
) {
    val t = Teleport.tokens
    Canvas(modifier = Modifier.fillMaxSize()) {
        val center = Offset(size.width / 2f, size.height / 2f)
        drawCircle(
            color = t.border,
            radius = outerRadius,
            center = center,
            style = Stroke(width = 1.dp.toPx()),
        )
        drawCircle(
            color = t.border,
            radius = innerRadius,
            center = center,
            style = Stroke(width = 1.dp.toPx()),
        )
        if (pulse != null) {
            val r = outerRadius * pulse
            drawCircle(
                color = t.accentStrong.copy(alpha = (1f - pulse) * PULSE_MAX_ALPHA),
                radius = r,
                center = center,
                style = Stroke(width = 1.5.dp.toPx()),
            )
        }
    }
}

@Composable
private fun RadarDeviceRing(
    group: List<DiscoveredDevice>,
    paired: Boolean,
    radius: Float,
    width: Float,
    height: Float,
    card: Size,
    startAngle: Double,
    copy: UiCopy,
    onDevice: (DiscoveredDevice) -> Unit,
) {
    group.forEachIndexed { i, d ->
        val angle = startAngle + 2 * PI * i / group.size
        val cx = width / 2f + radius * cos(angle).toFloat()
        val cy = height / 2f + radius * sin(angle).toFloat()
        val x = (cx - card.width / 2f).coerceIn(0f, (width - card.width).coerceAtLeast(0f))
        val y = (cy - card.height / 2f).coerceIn(0f, (height - card.height).coerceAtLeast(0f))
        DeviceCard(
            device = d,
            paired = paired,
            copy = copy,
            onClick = { onDevice(d) },
            modifier = Modifier.offset { IntOffset(x.roundToInt(), y.roundToInt()) }.size(CARD_WIDTH, CARD_HEIGHT),
        )
    }
}

private val CARD_WIDTH = 126.dp
private val CARD_HEIGHT = 92.dp
private val CENTER_CLEARANCE = 104.dp
private const val INNER_RATIO = 0.62f
private const val SINGLE_RING_HEIGHT_RATIO = 0.65f
private const val RADAR_PULSE_MS = 2800
private const val PULSE_MAX_ALPHA = 0.35f
private const val PAIRED_CARD_CONTENT_ALPHA = 0.55f

@Composable
private fun DeviceCard(
    device: DiscoveredDevice,
    paired: Boolean,
    copy: UiCopy,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusBlock)
    val contentTint = if (paired) t.textMuted else t.text
    val contentAlpha = if (paired) PAIRED_CARD_CONTENT_ALPHA else 1f
    // Giữ nền thẻ đục để đường vòng tròn Radar không đâm xuyên qua chữ.
    Column(
        modifier =
            modifier
                .clip(shape)
                .background(if (paired) t.surface else t.surfaceRaised)
                .border(TeleportDimens.Hairline, if (paired) t.border else t.borderStrong, shape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Box(
            modifier =
                Modifier
                    .size(32.dp)
                    .alpha(contentAlpha)
                    .clip(CircleShape)
                    .background(if (paired) t.surface else t.accentSubtle)
                    .border(TeleportDimens.Hairline, t.border, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(deviceIconForOs(device.os)),
                contentDescription = null,
                tint = if (paired) t.textMuted else t.accentText,
                modifier = Modifier.size(16.dp),
            )
        }
        Spacer(Modifier.height(4.dp))
        Text(
            text = device.name,
            style = MaterialTheme.typography.bodyMedium,
            fontWeight = FontWeight.SemiBold,
            color = contentTint,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
            modifier = Modifier.alpha(contentAlpha),
        )
        ToneText(
            text = if (paired) copy.pairedLabel else copy.notPairedLabel,
            tone = if (paired) Tone.MUTED else Tone.ACCENT,
            style = MaterialTheme.typography.bodySmall,
            maxLines = 1,
            modifier = Modifier.alpha(contentAlpha),
        )
    }
}

@Composable
private fun DeviceList(
    discovered: List<DiscoveredDevice>,
    pairedIds: Set<String>,
    copy: UiCopy,
    onDevice: (DiscoveredDevice) -> Unit,
) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (discovered.isEmpty()) {
            item {
                EmptyState(title = copy.discoverTitle, body = copy.radarEmpty, icon = R.drawable.ic_phone)
            }
        }
        items(discovered, key = { it.deviceId }) { d ->
            DiscoveredListRow(device = d, paired = d.deviceId in pairedIds, copy = copy, onClick = { onDevice(d) })
        }
    }
}

@Composable
private fun DiscoveredListRow(
    device: DiscoveredDevice,
    paired: Boolean,
    copy: UiCopy,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusCard)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(shape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, if (paired) t.border else t.borderStrong, shape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        DeviceAvatar(os = device.os, dimmed = paired)
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = device.name,
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.SemiBold,
                color = if (paired) t.textMuted else t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            val addr = device.addresses.firstOrNull().orEmpty()
            val displayAddr =
                when {
                    addr.isBlank() -> null
                    device.port == TeleportClient.DEFAULT_PORT -> addr
                    else -> "$addr:${device.port}"
                }
            val subtitle = listOfNotNull(osLabel(device.os), displayAddr).joinToString(" · ")
            if (subtitle.isNotBlank()) {
                ToneText(text = subtitle, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall, maxLines = 1)
            }
        }
        ToneText(
            text = if (paired) copy.pairedLabel else copy.notPairedLabel,
            tone = if (paired) Tone.MUTED else Tone.ACCENT,
            style = MaterialTheme.typography.bodySmall,
        )
    }
}
