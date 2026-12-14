package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.ReceiptFile
import io.github.tungkernel.teleport.core.ReceiptPayload
import io.github.tungkernel.teleport.core.Receipts
import io.github.tungkernel.teleport.core.TransferReceipt
import io.github.tungkernel.teleport.core.hexToBytesStrict
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.trust.AtomicFile
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import java.io.File
import java.time.Instant

/** Kết quả xác minh chữ ký và nguồn tin cậy của một biên lai `teleport-receipt-v1`. */
data class ReceiptVerification(
    val valid: Boolean,
    val receipt: TransferReceipt?,
    val signatureOk: Boolean,
    val trustedSigner: Boolean?,
    val errors: List<String>,
)

/** Một biên lai đã lưu trong `<configDir>/receipts/`. */
data class SavedReceiptInfo(
    val file: File,
    val receipt: TransferReceipt,
)

/** Tham số đầu vào để ký và lưu một biên lai lượt truyền hoàn tất. */
data class ReceiptSaveRequest(
    val transferId: String,
    val direction: Direction,
    val peerDeviceId: String,
    val peerName: String,
    val files: List<ReceiptFile>,
    val completedAt: Instant = Instant.now(),
)

/** Tạo, lưu nguyên tử và xác minh biên lai ký số ECDSA P-256 tương thích bản máy tính. */
object ReceiptStore {
    const val RECEIPTS_DIR: String = "receipts"
    const val RECEIPT_EXT: String = ".teleport-receipt.json"
    const val MAX_RECEIPT_FILES: Int = 500
    private const val SIGNATURE_BYTES = 64

    fun receiptsDir(configDir: File): File = File(configDir, RECEIPTS_DIR)

    fun receiptFileFor(
        configDir: File,
        transferId: String,
        direction: Direction,
    ): File = File(receiptsDir(configDir), "${transferId}_${direction.wire}$RECEIPT_EXT")

    fun createAndSave(
        configDir: File,
        identity: Identity,
        keyWrapper: PrivateKeyWrapper,
        request: ReceiptSaveRequest,
    ): File? {
        if (request.files.isEmpty()) {
            return null
        }
        return runCatching {
            val safePeerName = request.peerName.trim().ifEmpty { request.peerDeviceId.take(SHORT_ID_LEN) }
            val payload =
                ReceiptPayload(
                    schema = Receipts.RECEIPT_SCHEMA,
                    transferId = request.transferId,
                    direction = request.direction,
                    completedAt = Instant.ofEpochSecond(request.completedAt.epochSecond),
                    signerDeviceId = identity.deviceId,
                    signerFingerprint = identity.fingerprint,
                    peerDeviceId = request.peerDeviceId,
                    peerName = safePeerName,
                    totalBytes = request.files.sumOf { it.size },
                    files = request.files,
                )
            val canonical = Receipts.canonicalPayloadBytes(payload)
            val sigHex = DeviceIdentity.signPayload(identity, keyWrapper, canonical).toHexLower()
            val receipt =
                TransferReceipt(
                    payload = payload,
                    signerCertPem = identity.certPem,
                    signatureHex = sigHex,
                )
            val encoded = Receipts.encodeReceipt(receipt)
            val dir = receiptsDir(configDir)
            if (!dir.exists()) {
                dir.mkdirs()
            }
            val dest = receiptFileFor(configDir, request.transferId, request.direction)
            AtomicFile.writeAtomic(dest, encoded)
            pruneOldReceipts(dir)
            dest
        }.getOrNull()
    }

    fun listSaved(configDir: File): List<SavedReceiptInfo> {
        val dir = receiptsDir(configDir)
        if (!dir.isDirectory) {
            return emptyList()
        }
        val files =
            dir.listFiles()
                ?.filter { it.isFile && it.name.endsWith(RECEIPT_EXT) }
                ?.sortedByDescending { it.lastModified() }
                .orEmpty()
        val out = ArrayList<SavedReceiptInfo>(files.size)
        for (file in files) {
            val decoded = runCatching { Receipts.decodeReceipt(file.readBytes()) }.getOrNull()
            if (decoded != null) {
                out.add(SavedReceiptInfo(file = file, receipt = decoded))
            }
        }
        return out
    }

    fun verifyFile(
        file: File,
        selfFingerprint: String,
        trustedFingerprints: Set<String>,
    ): ReceiptVerification {
        val raw =
            runCatching { file.readBytes() }.getOrElse { err ->
                return ReceiptVerification(
                    valid = false,
                    receipt = null,
                    signatureOk = false,
                    trustedSigner = null,
                    errors = listOf(err.message ?: "Không đọc được file biên lai"),
                )
            }
        return verifyBytes(raw, selfFingerprint, trustedFingerprints)
    }

    fun verifyBytes(
        raw: ByteArray,
        selfFingerprint: String,
        trustedFingerprints: Set<String>,
    ): ReceiptVerification {
        val receipt =
            runCatching { Receipts.decodeReceipt(raw) }.getOrElse { err ->
                return ReceiptVerification(
                    valid = false,
                    receipt = null,
                    signatureOk = false,
                    trustedSigner = null,
                    errors = listOf(err.message ?: "Biên lai không hợp lệ"),
                )
            }
        val errors = ArrayList<String>()
        val peerCert =
            runCatching { DeviceIdentity.peerCertFromPem(receipt.signerCertPem) }.getOrElse { err ->
                errors.add(err.message ?: "Chứng chỉ người ký không hợp lệ")
                null
            }
        var sigOk = false
        if (peerCert != null) {
            if (peerCert.deviceId != receipt.payload.signerDeviceId) {
                errors.add("device_id trong chứng chỉ không khớp signer_device_id")
            }
            if (peerCert.fingerprint != receipt.payload.signerFingerprint) {
                errors.add("fingerprint chứng chỉ không khớp signer_fingerprint")
            }
            val canonical = Receipts.canonicalPayloadBytes(receipt.payload)
            val sigBytes =
                runCatching { receipt.signatureHex.hexToBytesStrict(requireLowercase = true) }
                    .getOrNull()
                    ?.takeIf { it.size == SIGNATURE_BYTES }
            sigOk = sigBytes != null && DeviceIdentity.verifyPairingProof(peerCert, canonical, sigBytes)
            if (!sigOk) {
                errors.add("Chữ ký ECDSA P-256 không khớp nội dung biên lai")
            }
        }
        val fp = receipt.payload.signerFingerprint
        val trusted = fp == selfFingerprint || fp in trustedFingerprints
        return ReceiptVerification(
            valid = sigOk && errors.isEmpty(),
            receipt = receipt,
            signatureOk = sigOk,
            trustedSigner = trusted,
            errors = errors,
        )
    }

    private fun pruneOldReceipts(dir: File) {
        val files =
            dir.listFiles()
                ?.filter { it.isFile && it.name.endsWith(RECEIPT_EXT) }
                ?.sortedByDescending { it.lastModified() }
                .orEmpty()
        if (files.size <= MAX_RECEIPT_FILES) {
            return
        }
        for (old in files.drop(MAX_RECEIPT_FILES)) {
            runCatching { old.delete() }
        }
    }

    private const val SHORT_ID_LEN = 12
}
