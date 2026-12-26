package io.github.tungkernel.teleport.ui.screens

import android.graphics.Bitmap
import android.graphics.Color
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter

private const val QR_BITMAP_SIZE_PX = 512
private const val QR_MARGIN_MODULES = 2
private const val QR_DISPLAY_DP = 196
private const val QR_CORNER_DP = 14
private const val QR_PADDING_DP = 10

/** Dựng chuỗi URI ghép đôi chuẩn `teleport://<endpoint>` để máy khác quét QR kết nối trực tiếp. */
fun buildPairingQrUri(endpoint: String): String {
    val clean = endpoint.trim()
    return if (clean.startsWith("teleport://", ignoreCase = true)) clean else "teleport://$clean"
}

/** Mã hóa chuỗi thành ma trận điểm ảnh ARGB (đen/trắng) dùng ZXing Core, dễ kiểm thử thuần JVM. */
fun encodeQrPixels(
    payload: String,
    sizePx: Int = QR_BITMAP_SIZE_PX,
): IntArray? {
    if (payload.isBlank() || sizePx <= 0) return null
    return runCatching {
        val hints = mapOf(EncodeHintType.MARGIN to QR_MARGIN_MODULES)
        val matrix = QRCodeWriter().encode(payload, BarcodeFormat.QR_CODE, sizePx, sizePx, hints)
        val pixels = IntArray(sizePx * sizePx)
        for (y in 0 until sizePx) {
            val rowOffset = y * sizePx
            for (x in 0 until sizePx) {
                pixels[rowOffset + x] = if (matrix.get(x, y)) Color.BLACK else Color.WHITE
            }
        }
        pixels
    }.getOrNull()
}

/** Tạo `Bitmap` mã QR từ chuỗi nội dung; trả null nếu chuỗi rỗng hoặc mã hóa thất bại. */
fun encodeQrBitmap(
    payload: String,
    sizePx: Int = QR_BITMAP_SIZE_PX,
): Bitmap? {
    val pixels = encodeQrPixels(payload, sizePx) ?: return null
    return Bitmap.createBitmap(pixels, sizePx, sizePx, Bitmap.Config.ARGB_8888)
}

/** Khung hiển thị mã QR tổng quát trên nền trắng bo góc (luôn giữ độ tương phản cao ở cả chế độ tối). */
@Composable
fun QrCodeBox(
    payload: String,
    contentDescription: String,
    modifier: Modifier = Modifier,
) {
    val bitmap = remember(payload) { encodeQrBitmap(payload) } ?: return
    Box(
        modifier =
            modifier
                .clip(RoundedCornerShape(QR_CORNER_DP.dp))
                .background(androidx.compose.ui.graphics.Color.White)
                .padding(QR_PADDING_DP.dp),
        contentAlignment = Alignment.Center,
    ) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = contentDescription,
            modifier = Modifier.size(QR_DISPLAY_DP.dp),
        )
    }
}

/** Khung hiển thị mã QR ghép đôi trên nền trắng bo góc (luôn giữ độ tương phản cao ở cả chế độ tối). */
@Composable
fun PairingQrBox(
    endpoint: String,
    contentDescription: String,
    modifier: Modifier = Modifier,
) {
    val uri = remember(endpoint) { buildPairingQrUri(endpoint) }
    QrCodeBox(payload = uri, contentDescription = contentDescription, modifier = modifier)
}
