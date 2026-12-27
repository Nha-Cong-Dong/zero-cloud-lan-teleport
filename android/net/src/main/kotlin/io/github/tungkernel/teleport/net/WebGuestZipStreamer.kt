package io.github.tungkernel.teleport.net

import java.io.InputStream
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.charset.StandardCharsets
import java.util.zip.CRC32

/** Truyền phát gói ZIP STORE với RAM O(1) (tính sẵn danh sách mục, bỏ qua tệp >= 4 GiB). */
internal object WebGuestZipStreamer {
    private const val LOCAL_HEADER_SIG = 0x04034B50
    private const val CENTRAL_HEADER_SIG = 0x02014B50
    private const val EOCD_SIG = 0x06054B50
    private const val VERSION_NEEDED = 20
    private const val FLAG_UTF8 = 0x0800
    private const val METHOD_STORE = 0
    private const val LOCAL_HEADER_FIXED_SIZE = 30
    private const val CENTRAL_HEADER_FIXED_SIZE = 46
    private const val EOCD_FIXED_SIZE = 22
    private const val DEFAULT_DOS_TIME = 0
    private const val DEFAULT_DOS_DATE = 0x5821 // 2024-01-01
    private const val MAX_ARCHIVE_BYTES = WebGuestDefaults.ZIP_MAX_UINT32

    data class ZipEntrySource(
        val arcName: String,
        val sizeBytes: Long,
        val openStream: () -> InputStream,
    )

    data class PlannedEntry(
        val source: ZipEntrySource,
        val crc32: Long,
        val actualSize: Long,
    )

    data class ZipPlan(
        val entries: List<PlannedEntry>,
        val skippedLargeCount: Int,
        val totalZipBytes: Long,
    )

    private data class WrittenRecord(
        val nameBytes: ByteArray,
        val crc32: Long,
        val sizeBytes: Long,
        val localHeaderOffset: Long,
    )

    /** Tính trước CRC32, danh sách tệp hợp lệ và tổng kích thước luồng ZIP để gắn `Content-Length` chuẩn. */
    fun plan(rawEntries: List<ZipEntrySource>): ZipPlan {
        val valid = mutableListOf<PlannedEntry>()
        var skipped = 0
        var offset = 0L
        var cdBytes = 0L
        val usedNames = HashSet<String>()
        val crcBuf = ByteArray(WebGuestDefaults.STREAM_BUFFER_BYTES)

        for (raw in rawEntries) {
            val fitsSingle = raw.sizeBytes in 0L until MAX_ARCHIVE_BYTES
            if (!fitsSingle) {
                skipped++
            } else {
                val unique = uniqueArcName(raw.arcName, usedNames)
                val (crcVal, actualSize) = computeCrcAndSize(raw, crcBuf)
                val nameLen = unique.toByteArray(StandardCharsets.UTF_8).size.toLong()
                val entryLocalTotal = LOCAL_HEADER_FIXED_SIZE + nameLen + actualSize
                val entryCdTotal = CENTRAL_HEADER_FIXED_SIZE + nameLen
                val projected = offset + entryLocalTotal + cdBytes + entryCdTotal + EOCD_FIXED_SIZE
                if (projected >= MAX_ARCHIVE_BYTES) {
                    skipped++
                } else {
                    valid.add(PlannedEntry(raw.copy(arcName = unique), crcVal, actualSize))
                    offset += entryLocalTotal
                    cdBytes += entryCdTotal
                }
            }
        }
        return ZipPlan(
            entries = valid,
            skippedLargeCount = skipped,
            totalZipBytes = offset + cdBytes + EOCD_FIXED_SIZE,
        )
    }

    private fun computeCrcAndSize(
        entry: ZipEntrySource,
        buf: ByteArray,
    ): Pair<Long, Long> {
        val crc = CRC32()
        var readTotal = 0L
        entry.openStream().use { input ->
            while (readTotal < entry.sizeBytes) {
                val toRead = minOf(buf.size.toLong(), entry.sizeBytes - readTotal).toInt()
                val n = input.read(buf, 0, toRead)
                if (n <= 0) break
                crc.update(buf, 0, n)
                readTotal += n
            }
        }
        return crc.value to readTotal
    }

    /** Ghi luồng ZIP STORE thẳng ra [output] mà không giữ dữ liệu tệp trong RAM. */
    fun streamTo(
        plan: ZipPlan,
        output: OutputStream,
        onActivity: () -> Unit = {},
    ) {
        val records = ArrayList<WrittenRecord>(plan.entries.size)
        val buf = ByteArray(WebGuestDefaults.STREAM_BUFFER_BYTES)
        var offset = 0L

        for (planned in plan.entries) {
            val (rec, nextOffset) = writeEntry(planned, offset, buf, output, onActivity)
            records.add(rec)
            offset = nextOffset
        }

        val cdStart = offset
        val cdSize = writeCentralDirectory(records, output)
        writeEndOfCentralDirectory(records.size, cdSize, cdStart, output)
        output.flush()
    }

    private fun writeEntry(
        planned: PlannedEntry,
        localHeaderOffset: Long,
        buf: ByteArray,
        output: OutputStream,
        onActivity: () -> Unit,
    ): Pair<WrittenRecord, Long> {
        val nameBytes = planned.source.arcName.toByteArray(StandardCharsets.UTF_8)
        output.write(buildLocalHeader(nameBytes.size, planned.crc32, planned.actualSize))
        output.write(nameBytes)
        var offset = localHeaderOffset + LOCAL_HEADER_FIXED_SIZE + nameBytes.size

        val written = copyEntryBytes(planned, buf, output, onActivity)
        offset += written
        return WrittenRecord(nameBytes, planned.crc32, written, localHeaderOffset) to offset
    }

    private fun buildLocalHeader(
        nameLen: Int,
        crc32: Long,
        sizeBytes: Long,
    ): ByteArray =
        ByteBuffer.allocate(LOCAL_HEADER_FIXED_SIZE)
            .order(ByteOrder.LITTLE_ENDIAN)
            .putInt(LOCAL_HEADER_SIG)
            .putShort(VERSION_NEEDED.toShort())
            .putShort(FLAG_UTF8.toShort())
            .putShort(METHOD_STORE.toShort())
            .putShort(DEFAULT_DOS_TIME.toShort())
            .putShort(DEFAULT_DOS_DATE.toShort())
            .putInt(crc32.toInt())
            .putInt(sizeBytes.toInt())
            .putInt(sizeBytes.toInt())
            .putShort(nameLen.toShort())
            .putShort(0)
            .array()

    private fun copyEntryBytes(
        planned: PlannedEntry,
        buf: ByteArray,
        output: OutputStream,
        onActivity: () -> Unit,
    ): Long {
        var written = 0L
        planned.source.openStream().use { input ->
            while (written < planned.actualSize) {
                val toRead = minOf(buf.size.toLong(), planned.actualSize - written).toInt()
                val n = input.read(buf, 0, toRead)
                if (n <= 0) break
                output.write(buf, 0, n)
                written += n
                onActivity()
            }
        }
        while (written < planned.actualSize) {
            val pad = minOf(buf.size.toLong(), planned.actualSize - written).toInt()
            buf.fill(0, 0, pad)
            output.write(buf, 0, pad)
            written += pad
        }
        return written
    }

    private fun writeCentralDirectory(
        records: List<WrittenRecord>,
        output: OutputStream,
    ): Long {
        var cdSize = 0L
        for (rec in records) {
            val cd =
                ByteBuffer.allocate(CENTRAL_HEADER_FIXED_SIZE)
                    .order(ByteOrder.LITTLE_ENDIAN)
                    .putInt(CENTRAL_HEADER_SIG)
                    .putShort(VERSION_NEEDED.toShort())
                    .putShort(VERSION_NEEDED.toShort())
                    .putShort(FLAG_UTF8.toShort())
                    .putShort(METHOD_STORE.toShort())
                    .putShort(DEFAULT_DOS_TIME.toShort())
                    .putShort(DEFAULT_DOS_DATE.toShort())
                    .putInt(rec.crc32.toInt())
                    .putInt(rec.sizeBytes.toInt())
                    .putInt(rec.sizeBytes.toInt())
                    .putShort(rec.nameBytes.size.toShort())
                    .putShort(0)
                    .putShort(0)
                    .putShort(0)
                    .putShort(0)
                    .putInt(0)
                    .putInt(rec.localHeaderOffset.toInt())
                    .array()
            output.write(cd)
            output.write(rec.nameBytes)
            cdSize += CENTRAL_HEADER_FIXED_SIZE + rec.nameBytes.size
        }
        return cdSize
    }

    private fun writeEndOfCentralDirectory(
        count: Int,
        cdSize: Long,
        cdStart: Long,
        output: OutputStream,
    ) {
        val eocd =
            ByteBuffer.allocate(EOCD_FIXED_SIZE)
                .order(ByteOrder.LITTLE_ENDIAN)
                .putInt(EOCD_SIG)
                .putShort(0)
                .putShort(0)
                .putShort(count.toShort())
                .putShort(count.toShort())
                .putInt(cdSize.toInt())
                .putInt(cdStart.toInt())
                .putShort(0)
                .array()
        output.write(eocd)
    }

    private fun uniqueArcName(
        candidate: String,
        used: MutableSet<String>,
    ): String {
        val norm = candidate.replace('\\', '/').trim('/').ifEmpty { "file.bin" }
        if (used.add(norm)) return norm
        val slash = norm.lastIndexOf('/')
        val prefix = if (slash >= 0) norm.substring(0, slash + 1) else ""
        val leaf = if (slash >= 0) norm.substring(slash + 1) else norm
        val dot = leaf.lastIndexOf('.')
        val stem = if (dot > 0) leaf.substring(0, dot) else leaf
        val ext = if (dot > 0) leaf.substring(dot) else ""
        var counter = 1
        while (true) {
            val alt = "$prefix$stem ($counter)$ext"
            if (used.add(alt)) return alt
            counter++
        }
    }
}
