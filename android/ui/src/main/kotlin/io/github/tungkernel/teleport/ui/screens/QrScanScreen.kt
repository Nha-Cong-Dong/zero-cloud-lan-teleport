package io.github.tungkernel.teleport.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.components.EmptyState
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import java.util.concurrent.Executor
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** Màn hình quét mã QR bằng AndroidX CameraX + ZXing Core (Apache-2.0, không dùng dịch vụ đám mây). */
@Composable
fun QrScanScreen(
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onBack: () -> Unit,
    onDetected: (QrScanPayload) -> Unit,
) {
    val context = LocalContext.current
    var hasPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED,
        )
    }
    val permissionLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            hasPermission = granted
        }
    LaunchedEffect(Unit) {
        if (!hasPermission) {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }
    Column(modifier = modifier.fillMaxSize().background(Teleport.tokens.surface).navigationBarsPadding()) {
        PageTopBar(title = copy.qrScanTitle, onBack = onBack, backLabel = copy.backLabel)
        if (!hasPermission) {
            Box(modifier = Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                EmptyState(
                    title = copy.qrCameraPermissionTitle,
                    body = copy.qrCameraPermissionHint,
                    action = {
                        PrimaryButton(
                            text = copy.qrGrantPermissionLabel,
                            onClick = { permissionLauncher.launch(Manifest.permission.CAMERA) },
                        )
                    },
                )
            }
        } else {
            QrCameraViewport(
                hint = copy.qrScanHint,
                modifier = Modifier.weight(1f).fillMaxWidth(),
                onDetected = onDetected,
            )
        }
    }
}

@Composable
private fun QrCameraViewport(
    hint: String,
    modifier: Modifier,
    onDetected: (QrScanPayload) -> Unit,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val handled = remember { AtomicBoolean(false) }
    val disposed = remember { AtomicBoolean(false) }
    val cameraProviderRef = remember { java.util.concurrent.atomic.AtomicReference<ProcessCameraProvider?>(null) }
    val executor = remember { Executors.newSingleThreadExecutor() }
    val mainExecutor = remember(context) { ContextCompat.getMainExecutor(context) }

    DisposableEffect(Unit) {
        onDispose {
            disposed.set(true)
            runCatching { cameraProviderRef.getAndSet(null)?.unbindAll() }
            executor.shutdown()
        }
    }

    Box(modifier = modifier.background(Color.Black)) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                PreviewView(ctx).also { view ->
                    bindQrCamera(view, lifecycleOwner, executor, mainExecutor, disposed, cameraProviderRef) { raw ->
                        val parsed = parseTeleportQrPayload(raw)
                        if (parsed != null && handled.compareAndSet(false, true)) {
                            mainExecutor.execute { onDetected(parsed) }
                        }
                    }
                }
            },
        )
        QrViewfinderOverlay(hint = hint, modifier = Modifier.align(Alignment.Center))
    }
}

private fun bindQrCamera(
    previewView: PreviewView,
    lifecycleOwner: androidx.lifecycle.LifecycleOwner,
    analysisExecutor: Executor,
    mainExecutor: Executor,
    disposed: AtomicBoolean,
    cameraProviderRef: java.util.concurrent.atomic.AtomicReference<ProcessCameraProvider?>,
    onRawText: (String) -> Unit,
) {
    val future = ProcessCameraProvider.getInstance(previewView.context)
    future.addListener(
        {
            val provider = runCatching { future.get() }.getOrNull() ?: return@addListener
            if (disposed.get()) {
                runCatching { provider.unbindAll() }
                return@addListener
            }
            cameraProviderRef.set(provider)
            val preview = Preview.Builder().build().also { it.surfaceProvider = previewView.surfaceProvider }
            val resolution =
                ResolutionSelector.Builder()
                    .setResolutionStrategy(
                        ResolutionStrategy(
                            Size(ANALYZE_WIDTH, ANALYZE_HEIGHT),
                            ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER,
                        ),
                    ).build()
            val analysis =
                ImageAnalysis.Builder()
                    .setResolutionSelector(resolution)
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
            analysis.setAnalyzer(analysisExecutor, ZxingQrAnalyzer(onRawText))
            runCatching {
                provider.unbindAll()
                provider.bindToLifecycle(lifecycleOwner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
            }
        },
        mainExecutor,
    )
}

@Composable
private fun QrViewfinderOverlay(
    hint: String,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier.padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Box(
            modifier =
                Modifier
                    .size(VIEWFINDER_DP.dp)
                    .border(2.dp, Teleport.tokens.accentStrong, RoundedCornerShape(TeleportDimens.MobileRadiusBlock)),
        )
        Spacer(Modifier.height(16.dp))
        Text(
            text = hint,
            style = MaterialTheme.typography.bodyMedium,
            color = Color.White,
            textAlign = TextAlign.Center,
        )
    }
}

private class ZxingQrAnalyzer(
    private val onRawText: (String) -> Unit,
) : ImageAnalysis.Analyzer {
    private val reader =
        MultiFormatReader().apply {
            setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE)))
        }

    private var yuvBuffer = ByteArray(0)

    override fun analyze(image: ImageProxy) {
        try {
            val plane = image.planes.firstOrNull() ?: return
            val buf = plane.buffer
            val needed = buf.remaining()
            if (yuvBuffer.size < needed) {
                yuvBuffer = ByteArray(needed)
            }
            buf.get(yuvBuffer, 0, needed)
            val source =
                PlanarYUVLuminanceSource(
                    yuvBuffer,
                    plane.rowStride,
                    image.height,
                    0,
                    0,
                    image.width,
                    image.height,
                    false,
                )
            val bitmap = BinaryBitmap(HybridBinarizer(source))
            val result = runCatching { reader.decodeWithState(bitmap) }.getOrNull()
            result?.text?.takeIf { it.isNotBlank() }?.let(onRawText)
        } finally {
            reader.reset()
            image.close()
        }
    }
}

private const val ANALYZE_WIDTH = 1280
private const val ANALYZE_HEIGHT = 720
private const val VIEWFINDER_DP = 236
