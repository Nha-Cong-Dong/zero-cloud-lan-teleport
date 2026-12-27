package io.github.tungkernel.teleport.ui

import androidx.annotation.DrawableRes
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.TransferSnapshot
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/** Cách bong bóng trước ≥ mức này (ms) thì có dòng mốc; như `SEPARATOR_GAP` = 3600 giây của bản máy tính. */
const val SEPARATOR_GAP_MS: Long = 3_600_000L

/**
 * Có dòng mốc trước bong bóng ở [atMs] không: không có bong bóng trước, khác ngày (giờ địa phương [zone]),
 * hay cách bong bóng trước ≥ [SEPARATOR_GAP_MS]. Cùng luật với `needs_separator` của `chat_bubbles_base.py`.
 */
fun needsSeparator(
    prevMs: Long?,
    atMs: Long,
    zone: TimeZone = TimeZone.getDefault(),
): Boolean {
    if (prevMs == null) {
        return true
    }
    if (dayKey(prevMs, zone) != dayKey(atMs, zone)) {
        return true
    }
    return atMs - prevMs >= SEPARATOR_GAP_MS
}

/** Giờ địa phương “HH:mm”. */
fun clockText(
    atMs: Long,
    zone: TimeZone = TimeZone.getDefault(),
): String = SimpleDateFormat("HH:mm", Locale.US).apply { timeZone = zone }.format(Date(atMs))

/**
 * Chữ dòng mốc: “Hôm nay 10:40”, “Hôm qua 21:03”, “28/10 21:03” (cùng năm), “28/10/2025 21:03”;
 * như `separator_text` của bản máy tính.
 */
fun separatorText(
    atMs: Long,
    nowMs: Long,
    copy: UiCopy,
    zone: TimeZone = TimeZone.getDefault(),
): String {
    val clock = clockText(atMs, zone)
    val day = dayKey(atMs, zone)
    val today = dayKey(nowMs, zone)
    if (day == today) {
        return String.format(Locale.US, copy.todayTemplate, clock)
    }
    val yesterday = dayKey(nowMs - DAY_MS, zone)
    if (day == yesterday) {
        return String.format(Locale.US, copy.yesterdayTemplate, clock)
    }
    val sameYear = yearOf(atMs, zone) == yearOf(nowMs, zone)
    val pattern = if (sameYear) copy.dateShortPattern else copy.dateLongPattern
    val locale = if (copy.dateShortPattern.startsWith("d ")) Locale.ENGLISH else Locale.US
    val date = SimpleDateFormat(pattern, locale).apply { timeZone = zone }.format(Date(atMs))
    return "$date $clock"
}

private const val DAY_MS: Long = 86_400_000L

private fun dayKey(
    atMs: Long,
    zone: TimeZone,
): Int {
    val cal = Calendar.getInstance(zone).apply { timeInMillis = atMs }
    return cal.get(Calendar.YEAR) * DAYS_PER_YEAR_KEY + cal.get(Calendar.DAY_OF_YEAR)
}

private const val DAYS_PER_YEAR_KEY = 1000

private fun yearOf(
    atMs: Long,
    zone: TimeZone,
): Int = Calendar.getInstance(zone).apply { timeInMillis = atMs }.get(Calendar.YEAR)

/** Loại file để chọn biểu tượng, cùng bảng đuôi file với `file_icon` của bản máy tính. */
enum class FileKind(
    @DrawableRes val icon: Int,
) {
    VIDEO(R.drawable.ic_video),
    IMAGE(R.drawable.ic_image),
    AUDIO(R.drawable.ic_music_note_2),
    PDF(R.drawable.ic_document_pdf),
    ARCHIVE(R.drawable.ic_folder_zip),
    DOCUMENT(R.drawable.ic_document),
}

private val VIDEO_EXT = setOf("mp4", "mkv", "mov", "avi", "webm", "wmv", "m4v", "flv", "mpg", "mpeg", "3gp", "ts")
private val IMAGE_EXT =
    setOf("jpg", "jpeg", "png", "gif", "bmp", "webp", "heic", "heif", "tif", "tiff", "svg", "ico", "raw", "avif")
private val AUDIO_EXT = setOf("mp3", "m4a", "wav", "flac", "aac", "ogg", "opus", "wma", "aiff")
private val ARCHIVE_EXT = setOf("zip", "rar", "7z", "tar", "gz", "bz2", "xz", "tgz", "zst", "cab")
private val WORD_EXT = setOf("doc", "docx", "rtf", "odt")
private val EXCEL_EXT = setOf("xls", "xlsx", "xlsm", "csv", "ods")
private val PPT_EXT = setOf("ppt", "pptx", "odp")
private val TEXT_EXT = setOf("txt", "md", "markdown", "log", "ini", "cfg", "conf", "toml", "yaml", "yml")
private val CODE_EXT =
    setOf(
        "py", "kt", "kts", "js", "ts", "tsx", "jsx", "json", "xml",
        "html", "htm", "css", "java", "c", "cpp", "h", "rs", "go", "sh", "ps1", "sql",
    )

/** Nhãn rút gọn biểu tượng loại tài liệu/mã nguồn (W, X, P, PDF, TXT, </>) đồng bộ với Desktop và Web. */
fun fileTypeBadgeCode(name: String): String? {
    val dot = name.lastIndexOf('.')
    if (dot < 0) return null
    val ext = name.substring(dot + 1).lowercase(Locale.ROOT)
    return when {
        ext in WORD_EXT -> "W"
        ext in EXCEL_EXT -> "X"
        ext in PPT_EXT -> "P"
        ext == "pdf" -> "PDF"
        ext in TEXT_EXT -> "TXT"
        ext in CODE_EXT -> "</>"
        else -> null
    }
}

/** Nhiều file hay không biết tên → [FileKind.DOCUMENT]. */
fun fileKindFor(
    name: String,
    fileCount: Int = 1,
): FileKind {
    if (fileCount > 1 || name.isBlank()) {
        return FileKind.DOCUMENT
    }
    val dot = name.lastIndexOf('.')
    val ext = if (dot >= 0) name.substring(dot + 1).lowercase(Locale.ROOT) else ""
    return when {
        ext in VIDEO_EXT -> FileKind.VIDEO
        ext in IMAGE_EXT -> FileKind.IMAGE
        ext in AUDIO_EXT -> FileKind.AUDIO
        ext == "pdf" -> FileKind.PDF
        ext in ARCHIVE_EXT -> FileKind.ARCHIVE
        else -> FileKind.DOCUMENT
    }
}

/** Thời gian còn lại gọn: “45 giây”, “3 phút”, “2 giờ”. */
fun formatDuration(
    seconds: Long,
    copy: UiCopy,
): String {
    val s = seconds.coerceAtLeast(1L)
    return when {
        s < SECONDS_PER_MINUTE -> String.format(Locale.US, copy.secondsTemplate, s)
        s < SECONDS_PER_HOUR ->
            String.format(
                Locale.US,
                copy.minutesTemplate,
                (s + SECONDS_PER_MINUTE - 1) / SECONDS_PER_MINUTE,
            )
        else -> String.format(Locale.US, copy.hoursTemplate, (s + SECONDS_PER_HOUR - 1) / SECONDS_PER_HOUR)
    }
}

private const val SECONDS_PER_MINUTE = 60L
private const val SECONDS_PER_HOUR = 3600L

/** Phần trăm một chữ số thập phân làm tròn xuống, không hiện 100,0% trước khi xong. */
fun formatPercent(
    done: Long,
    total: Long,
    language: String,
): String {
    val pct =
        if (total <= 0L || done >= total) {
            PERCENT
        } else {
            val raw = (done.toDouble() / total.toDouble()).coerceIn(0.0, 1.0)
            val floored = kotlin.math.floor(raw * PERCENT_TENTHS) / TENTHS_DIVISOR
            floored.coerceAtMost(MAX_INCOMPLETE_PERCENT)
        }
    val text = String.format(Locale.US, "%.1f%%", pct)
    return if (AppSettings.resolvedLanguage(language) == AppSettings.LANG_EN) text else text.replace('.', ',')
}

private const val PERCENT = 100.0
private const val PERCENT_TENTHS = 1000.0
private const val TENTHS_DIVISOR = 10.0
private const val MAX_INCOMPLETE_PERCENT = 99.9

/**
 * Ước lượng tốc độ của từng lượt truyền từ chuỗi [TransferSnapshot] theo thời gian (trung bình trượt hàm mũ),
 * chỉ trong `:ui`. Không đổi dữ liệu của `:app`.
 */
class TransferRateEstimator(
    private val smoothing: Double = DEFAULT_SMOOTHING,
) {
    private data class Sample(
        val atMs: Long,
        val bytes: Long,
        val rate: Double,
    )

    private val samples = HashMap<String, Sample>()

    /** Ghi nhận mẫu mới lúc [nowMs]; trả tốc độ byte/giây hiện ước lượng (0 nếu chưa đủ dữ liệu). */
    fun update(
        transferId: String,
        completedBytes: Long,
        nowMs: Long,
    ): Double {
        val prev = samples[transferId]
        if (prev == null || completedBytes < prev.bytes) {
            samples[transferId] = Sample(nowMs, completedBytes, 0.0)
            return 0.0
        }
        val dt = nowMs - prev.atMs
        if (dt < MIN_INTERVAL_MS) {
            return prev.rate
        }
        val instant = (completedBytes - prev.bytes) * MS_PER_SEC / dt
        val rate = if (prev.rate <= 0.0) instant else prev.rate + smoothing * (instant - prev.rate)
        samples[transferId] = Sample(nowMs, completedBytes, rate)
        return rate
    }

    /** Thời gian còn lại (giây) theo tốc độ ước lượng; null nếu chưa ước lượng được. */
    fun etaSeconds(
        transferId: String,
        remainingBytes: Long,
    ): Long? {
        val rate = samples[transferId]?.rate ?: return null
        if (rate <= 0.0 || remainingBytes <= 0L) {
            return null
        }
        return (remainingBytes / rate).toLong().coerceAtLeast(1L)
    }

    /** Bỏ mẫu của lượt không còn hoạt động. */
    fun retain(activeIds: Set<String>) {
        samples.keys.retainAll(activeIds)
    }

    companion object {
        const val DEFAULT_SMOOTHING: Double = 0.3
        private const val MIN_INTERVAL_MS = 250L
        private const val MS_PER_SEC = 1000.0
    }
}

/** Dòng chi tiết lượt đang chạy: “61,9% · 94,0 MiB/s · còn 1 phút” (bỏ phần chưa biết). */
fun activeTransferDetail(
    snapshot: TransferSnapshot,
    rateBytesPerSec: Double,
    etaSeconds: Long?,
    copy: UiCopy,
    language: String,
): String {
    val parts = mutableListOf(formatPercent(snapshot.completedBytes, snapshot.totalBytes, language))
    if (rateBytesPerSec > 0.0) {
        parts += formatByteSize(rateBytesPerSec.toLong(), language) + "/s"
    }
    if (etaSeconds != null) {
        parts += String.format(Locale.US, copy.etaTemplate, formatDuration(etaSeconds, copy))
    }
    return parts.joinToString(" · ")
}

/** Bố cục theo bề rộng cửa sổ (dp). */
enum class LayoutMode {
    /** Điện thoại dọc: một trang một lúc. */
    COMPACT,

    /** ≥ 840 dp: danh sách | chat. */
    TWO_PANE,

    /** ≥ 1200 dp: danh sách | chat | thông tin máy. */
    THREE_PANE,
}

const val TWO_PANE_MIN_DP = 840
const val THREE_PANE_MIN_DP = 1200

fun layoutModeFor(widthDp: Int): LayoutMode =
    when {
        widthDp >= THREE_PANE_MIN_DP -> LayoutMode.THREE_PANE
        widthDp >= TWO_PANE_MIN_DP -> LayoutMode.TWO_PANE
        else -> LayoutMode.COMPACT
    }

/** Tên hệ điều hành để hiện (`windows` → “Windows”); mã lạ hay rỗng → null; như `os_label` của bản máy tính. */
fun osLabel(code: String?): String? =
    when (code?.lowercase(Locale.ROOT)) {
        "windows" -> "Windows"
        "macos" -> "macOS"
        "linux" -> "Linux"
        "android" -> "Android"
        else -> null
    }

/** Dòng phụ của một máy: “Trực tuyến · Windows · 192.168.1.20” (bỏ phần chưa biết). */
fun presenceLine(
    online: Boolean,
    os: String?,
    address: String?,
    copy: UiCopy,
): String =
    listOfNotNull(
        if (online) copy.onlineLabel else copy.offlineLabel,
        osLabel(os),
        address?.takeIf { it.isNotBlank() },
    ).joinToString(" · ")
