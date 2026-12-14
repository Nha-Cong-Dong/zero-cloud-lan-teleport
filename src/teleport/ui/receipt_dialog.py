"""Hộp thoại xem chi tiết và đối chiếu biên lai truyền tệp có chữ ký số (`teleport-receipt-v1`)."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.app import receipts
from teleport.core.transfer import Direction
from teleport.ui import texts, theme
from teleport.ui.widgets import BadgeTone, StatusBadge


def _plain(text: str, parent: QWidget | None = None, *, muted: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setWordWrap(True)
    if muted:
        lbl.setProperty(theme.TONE_PROPERTY, "muted")
    return lbl


class ReceiptViewerDialog(QDialog):
    """Hiển thị thông tin người ký, danh sách file, Merkle root và đối chiếu thư mục (không chặn)."""

    _folder_verified = Signal(object)  # ReceiptVerification

    def __init__(
        self,
        *,
        config_dir: Path,
        receipt_path: Path,
        verification: receipts.ReceiptVerification,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config_dir = Path(config_dir)
        self._receipt_path = Path(receipt_path)
        self._verification = verification
        self._dir_dialog: QFileDialog | None = None
        self.setObjectName("receiptViewerDialog")
        self.setModal(False)
        self.resize(620, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING[4], theme.SPACING[3], theme.SPACING[4], theme.SPACING[3])
        root.setSpacing(theme.SPACING[2])

        picker_row = QHBoxLayout()
        picker_row.setSpacing(theme.SPACING[2])
        self.saved_label = _plain("", self, muted=True)
        self.saved_combo = QComboBox(self)
        self.saved_combo.setObjectName("receiptSavedCombo")
        self.saved_combo.currentIndexChanged.connect(self._on_saved_selected)
        picker_row.addWidget(self.saved_label, 0)
        picker_row.addWidget(self.saved_combo, 1)
        root.addLayout(picker_row)

        self.status_badge = StatusBadge(self)
        self.status_badge.setObjectName("receiptStatusBadge")
        root.addWidget(self.status_badge, 0, Qt.AlignmentFlag.AlignLeft)

        self.summary_frame = QFrame(self)
        self.summary_frame.setProperty(theme.SURFACE_PROPERTY, "raised")
        sum_lay = QVBoxLayout(self.summary_frame)
        sum_lay.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2])
        sum_lay.setSpacing(4)
        self.signer_label = _plain("", self.summary_frame)
        self.peer_label = _plain("", self.summary_frame, muted=True)
        self.meta_label = _plain("", self.summary_frame, muted=True)
        self.errors_label = _plain("", self.summary_frame)
        self.errors_label.setProperty(theme.TONE_PROPERTY, "danger")
        self.errors_label.setVisible(False)
        sum_lay.addWidget(self.signer_label)
        sum_lay.addWidget(self.peer_label)
        sum_lay.addWidget(self.meta_label)
        sum_lay.addWidget(self.errors_label)
        root.addWidget(self.summary_frame)

        self.files_tree = QTreeWidget(self)
        self.files_tree.setObjectName("receiptFilesTree")
        self.files_tree.setRootIsDecorated(False)
        self.files_tree.setAlternatingRowColors(True)
        self.files_tree.setColumnCount(3)
        hdr = self.files_tree.header()
        if hdr is not None:
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.files_tree, 1)

        self.folder_result_label = _plain("", self, muted=True)
        self.folder_result_label.setObjectName("receiptFolderVerifyLabel")
        self.folder_result_label.setVisible(False)
        root.addWidget(self.folder_result_label)

        actions = QHBoxLayout()
        actions.setSpacing(theme.SPACING[2])
        self.verify_folder_btn = QPushButton(self)
        self.verify_folder_btn.setObjectName("receiptVerifyFolderButton")
        self.verify_folder_btn.clicked.connect(self._choose_verify_folder)
        actions.addWidget(self.verify_folder_btn)
        actions.addStretch(1)
        self.close_btn = QPushButton(self)
        self.close_btn.setObjectName("receiptCloseButton")
        self.close_btn.clicked.connect(self.close)
        actions.addWidget(self.close_btn)
        root.addLayout(actions)

        self._folder_verified.connect(self._on_folder_verified)
        self._populate_saved_combo()
        self._retranslate()
        self._render_verification(verification)

    def load_receipt(self, path: Path, verification: receipts.ReceiptVerification) -> None:
        self._receipt_path = Path(path)
        self._verification = verification
        self.folder_result_label.setVisible(False)
        self._populate_saved_combo()
        self._render_verification(verification)

    def _populate_saved_combo(self) -> None:
        saved = receipts.list_receipts(self._config_dir)
        items: list[Path] = []
        if self._receipt_path not in saved:
            items.append(self._receipt_path)
        items.extend(saved[:50])
        self.saved_combo.blockSignals(True)
        try:
            self.saved_combo.clear()
            selected = 0
            for idx, p in enumerate(items):
                self.saved_combo.addItem(p.name, str(p))
                if p == self._receipt_path:
                    selected = idx
            if self.saved_combo.count() > 0:
                self.saved_combo.setCurrentIndex(selected)
        finally:
            self.saved_combo.blockSignals(False)

    def _on_saved_selected(self, _index: int) -> None:
        raw = self.saved_combo.currentData()
        if not isinstance(raw, str) or not raw:
            return
        p = Path(raw)
        if p == self._receipt_path:
            return
        self._receipt_path = p
        self.folder_result_label.setVisible(False)
        trusted_fps = receipts.known_trusted_fingerprints(self._config_dir)
        res = receipts.verify_receipt(p, trusted_fingerprints=trusted_fps)
        self._verification = res
        self._render_verification(res)

    def _retranslate(self) -> None:
        t = QCoreApplication.translate
        self.setWindowTitle(t("ReceiptDialog", "Chi tiết biên lai truyền file"))
        self.saved_label.setText(t("ReceiptDialog", "Biên lai:"))
        self.files_tree.setHeaderLabels(
            [
                t("ReceiptDialog", "Tên file"),
                t("ReceiptDialog", "Kích thước"),
                t("ReceiptDialog", "Mã băm (Merkle / SHA-256)"),
            ]
        )
        self.verify_folder_btn.setText(t("ReceiptDialog", "Đối chiếu với thư mục…"))
        self.close_btn.setText(t("ReceiptDialog", "Đóng"))

    def _render_verification(self, res: receipts.ReceiptVerification) -> None:
        t = QCoreApplication.translate
        self.files_tree.clear()
        self.errors_label.setVisible(False)
        self.verify_folder_btn.setEnabled(res.receipt is not None and res.signature_ok)

        if res.valid and res.trusted_signer is not False:
            self.status_badge.set_status(
                BadgeTone.SUCCESS,
                t("ReceiptDialog", "Chữ ký số hợp lệ · Máy ký đáng tin cậy"),
            )
        elif res.valid and res.trusted_signer is False:
            self.status_badge.set_status(
                BadgeTone.WARNING,
                t("ReceiptDialog", "Chữ ký số hợp lệ · Máy ký chưa ghép đôi"),
            )
        else:
            self.status_badge.set_status(
                BadgeTone.WARNING,
                t("ReceiptDialog", "Biên lai không hợp lệ hoặc đã bị sửa"),
            )

        if res.receipt is None:
            self.signer_label.setText(self._receipt_path.name)
            self.peer_label.setText("")
            self.meta_label.setText("")
            if res.errors:
                self.errors_label.setText("\n".join(res.errors))
                self.errors_label.setVisible(True)
            return

        payload = res.receipt.payload
        signer = payload.signer_device_id[:16]
        peer = texts.peer_label(payload.peer_name, payload.peer_device_id)
        dir_text = (
            t("ReceiptDialog", "Gửi tới")
            if payload.direction is Direction.SEND
            else t("ReceiptDialog", "Nhận từ")
        )
        ts = payload.completed_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        fp_short = payload.signer_fingerprint[:24] + "…"
        self.signer_label.setText(
            texts.fill(
                t("ReceiptDialog", "Người ký: {signer} · Vân tay: {fp}"),
                signer=signer,
                fp=fp_short,
            )
        )
        self.peer_label.setText(
            texts.fill(
                t(
                    "ReceiptDialog",
                    "{direction} {peer} · Tổng dung lượng: {size} (%n file)",
                    None,
                    len(payload.files),
                ),
                direction=dir_text,
                peer=peer,
                size=texts.format_size(payload.total_bytes),
            )
        )
        self.meta_label.setText(
            texts.fill(
                t("ReceiptDialog", "Mã lượt: {tid} · Hoàn tất lúc: {ts}"),
                tid=payload.transfer_id[:16],
                ts=ts,
            )
        )
        for rf in payload.files:
            short_hash = rf.merkle_root[:16] + "…" + rf.merkle_root[-8:]
            item = QTreeWidgetItem([rf.name, texts.format_size(rf.size), short_hash])
            item.setToolTip(2, rf.merkle_root)
            self.files_tree.addTopLevelItem(item)
        if res.errors:
            self.errors_label.setText("\n".join(res.errors))
            self.errors_label.setVisible(True)

    def _choose_verify_folder(self) -> None:
        if self._dir_dialog is not None and isValid(self._dir_dialog):
            self._dir_dialog.raise_()
            return
        dlg = QFileDialog(self)
        dlg.setObjectName("receiptVerifyDirDialog")
        dlg.setFileMode(QFileDialog.FileMode.Directory)
        dlg.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.fileSelected.connect(self._start_folder_verify)
        dlg.finished.connect(self._on_dir_dialog_finished)
        self._dir_dialog = dlg
        dlg.open()

    def _on_dir_dialog_finished(self, _res: int) -> None:
        self._dir_dialog = None

    def _start_folder_verify(self, folder_str: str) -> None:
        if not folder_str:
            return
        t = QCoreApplication.translate
        self.verify_folder_btn.setEnabled(False)
        self.folder_result_label.setText(t("ReceiptDialog", "Đang tính mã băm đối chiếu file…"))
        self.folder_result_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.folder_result_label.setVisible(True)
        receipt_path = self._receipt_path
        config_dir = self._config_dir
        target_dir = Path(folder_str)

        def _worker() -> None:
            trusted_fps = receipts.known_trusted_fingerprints(config_dir)
            res = receipts.verify_receipt(
                receipt_path,
                files_dir=target_dir,
                trusted_fingerprints=trusted_fps,
            )
            if isValid(self):
                self._folder_verified.emit(res)

        threading.Thread(target=_worker, name="receipt-verify-folder", daemon=True).start()

    def _on_folder_verified(self, res_obj: object) -> None:
        if not isinstance(res_obj, receipts.ReceiptVerification):
            return
        t = QCoreApplication.translate
        self.verify_folder_btn.setEnabled(True)
        if res_obj.files_checked > 0 and res_obj.files_ok == res_obj.files_checked and not res_obj.errors:
            self.folder_result_label.setProperty(theme.TONE_PROPERTY, "success")
            self.folder_result_label.setText(
                texts.fill(
                    t("ReceiptDialog", "Khớp toàn vẹn {ok}/{total} file trong thư mục đã chọn."),
                    ok=str(res_obj.files_ok),
                    total=str(res_obj.files_checked),
                )
            )
        else:
            self.folder_result_label.setProperty(theme.TONE_PROPERTY, "danger")
            detail = "; ".join(res_obj.errors[:3]) if res_obj.errors else ""
            self.folder_result_label.setText(
                texts.fill(
                    t("ReceiptDialog", "Đối chiếu: {ok}/{total} file khớp. {detail}"),
                    ok=str(res_obj.files_ok),
                    total=str(res_obj.files_checked),
                    detail=detail,
                )
            )
        self.folder_result_label.style().unpolish(self.folder_result_label)
        self.folder_result_label.style().polish(self.folder_result_label)
        self.folder_result_label.setVisible(True)

    def closeEvent(self, event: object) -> None:
        dlg = self._dir_dialog
        self._dir_dialog = None
        if dlg is not None and isValid(dlg):
            dlg.close()
        super().closeEvent(event)  # type: ignore[arg-type]
