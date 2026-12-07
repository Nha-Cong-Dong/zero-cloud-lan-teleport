package io.github.tungkernel.teleport.trust

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** Ghi tệp nguyên tử: ghi ra tệp tạm cùng thư mục -> `fsync` -> đổi tên thay thế. */
object AtomicFile {
    fun writeAtomic(
        target: File,
        content: ByteArray,
    ) {
        val parent = target.parentFile ?: throw IOException("tệp không có thư mục cha: $target")
        if (!parent.exists() && !parent.mkdirs() && !parent.exists()) {
            throw IOException("không tạo được thư mục: $parent")
        }
        val tmp = File.createTempFile("zcl-${target.name}-", ".tmp", parent)
        try {
            FileOutputStream(tmp).use { out ->
                out.write(content)
                out.flush()
                out.fd.sync()
            }
            try {
                Files.move(
                    tmp.toPath(),
                    target.toPath(),
                    StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING,
                )
            } catch (_: AtomicMoveNotSupportedException) {
                Files.move(tmp.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING)
            }
        } catch (e: Throwable) {
            tmp.delete()
            throw e
        }
    }
}
