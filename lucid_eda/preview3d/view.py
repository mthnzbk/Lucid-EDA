from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from ..pcb import model as pcb_model
from .canvas import SOLDER_MASKS, AlignmentDialog, _BoardCanvas
from .geometry import DEFAULT_ORIENTATION, mounting_geometry
from .mesh import MAX_ASSET_BYTES, ModelInstance, decode_preview, encode_preview, load_model

class BoardPreview(QWidget):
    preview_changed = Signal(bytes)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.board = None
        self.canvas = _BoardCanvas(self)
        self.canvas.part_picked.connect(self.select_part)
        self.summary = QLabel("Kart bekleniyor")
        self.summary.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.models = {}
        self.part_picker = QComboBox()
        self.part_picker.setAccessibleName("3B model atanacak PCB bileşeni")
        self.part_picker.setMinimumContentsLength(8)
        self.part_picker.currentIndexChanged.connect(self.update_model_controls)
        self.model_import = QPushButton("3B model seç…")
        self.model_import.clicked.connect(self.import_model)
        self.model_align = QPushButton("Hizala…")
        self.model_align.clicked.connect(self.align_model)
        self.model_remove = QPushButton("Modeli kaldır")
        self.model_remove.clicked.connect(self.remove_model)
        self.model_status = QLabel()
        self.focus_button = QPushButton("Parçaya odaklan")
        self.focus_button.clicked.connect(lambda: self.focus_part(self.part_picker.currentData()))
        models = QHBoxLayout()
        models.addWidget(QLabel("Parça modeli"))
        for item in (self.part_picker, self.focus_button, self.model_import, self.model_align, self.model_remove):
            models.addWidget(item)
        models.addWidget(self.model_status, 1)
        controls = QHBoxLayout()
        for caption, callback in (
            ("Üst", lambda: self.canvas.orientation(0, 0)),
            ("Alt", lambda: self.canvas.orientation(180, 180)),
            ("Perspektif", lambda: self.canvas.orientation(*DEFAULT_ORIENTATION)),
            ("Sığdır", self.canvas.fit),
        ):
            button = QPushButton(caption)
            button.clicked.connect(callback)
            controls.addWidget(button)
        self.export_button = QPushButton("PNG kaydet…")
        self.export_button.clicked.connect(lambda: self.export_png())
        controls.addWidget(self.export_button)
        for caption, attribute in (("Bileşen gövdeleri", "show_parts"), ("Bakır ve padler", "show_copper")):
            check = QCheckBox(caption)
            check.setChecked(True)
            check.toggled.connect(lambda enabled, key=attribute: self.set_visibility(key, enabled))
            controls.addWidget(check)
        self.mask_picker = QComboBox()
        self.mask_picker.addItems(list(SOLDER_MASKS))
        self.mask_picker.currentTextChanged.connect(self.set_mask_color)
        controls.addWidget(QLabel("Maske:"))
        controls.addWidget(self.mask_picker)
        controls.addStretch()
        controls.addWidget(self.summary)
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addLayout(models)
        mounting_row = QHBoxLayout()
        mounting_check = QCheckBox("Montaj kontrolü")
        mounting_check.toggled.connect(self.set_mounting_visible)
        self.mounting_status = QLabel()
        self.mounting_status.setWordWrap(True)
        self.mounting_status.hide()
        mounting_row.addWidget(mounting_check, 0, Qt.AlignmentFlag.AlignLeft)
        mounting_row.addWidget(self.mounting_status, 1)
        layout.addLayout(mounting_row)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(QLabel("Sürükle: döndür · Orta tuşla sürükle: kaydır · Tekerlek: yakınlaştır"))
        self.update_model_controls()

    def set_visibility(self, attribute, enabled):
        setattr(self.canvas, attribute, enabled)
        self.canvas.update()

    def set_mask_color(self, color_name):
        self.canvas.mask_color = color_name
        self.canvas.update()

    def set_mounting_visible(self, enabled):
        self.canvas.show_mounting = enabled
        self.mounting_status.setVisible(enabled)
        self.update_mounting()

    def update_mounting(self):
        if not self.canvas.show_mounting or self.board is None:
            self.canvas.update()
            return
        self.canvas.mounting = mounting_geometry(self.board, self.models)
        warnings = self.canvas.mounting[3]
        self.mounting_status.setText((" · ".join(warnings[:3]) + (f" · +{len(warnings)-3}" if len(warnings)>3 else ""))
                                    if warnings else "Montaj çakışması bulunmadı.")
        self.mounting_status.setToolTip("\n".join(warnings) or "Vida başı payı +2,4 mm, standoff yüksekliği 6 mm")
        self.canvas.update()

    def set_board(self, board):
        self.board = board
        self.canvas.set_board(board)
        selected = self.part_picker.currentData()
        with QSignalBlocker(self.part_picker):
            self.part_picker.clear()
            for part in board.parts if board is not None else ():
                self.part_picker.addItem(f"{part.ref} · {part.value}", part.id)
            self.part_picker.setCurrentIndex(self.part_picker.findData(selected) if selected is not None else -1)
        self.update_model_controls()
        self.update_mounting()
        self.summary.setText(
            f"{board.width:g} × {board.height:g} mm · {len(board.parts)} bileşen" if board is not None else "Kart bekleniyor"
        )

    def select_part(self, part_id):
        self.part_picker.setCurrentIndex(self.part_picker.findData(part_id) if part_id is not None else -1)

    def focus_part(self, part_id):
        if self.board is not None and (part := next((item for item in self.board.parts if item.id == part_id), None)):
            self.select_part(part_id)
            self.canvas.focus_part(part)

    def preview_state(self):
        return encode_preview(self.models)

    def load_preview_state(self, payload):
        self.models = decode_preview(payload)
        self.canvas.models = self.models
        self.canvas.update()
        self.update_model_controls()
        self.update_mounting()

    def update_model_controls(self):
        part = self.part_picker.currentData()
        model = self.models.get(part)
        self.canvas.selected_part_id = part
        self.canvas.update()
        self.part_picker.setEnabled(self.part_picker.count() > 0)
        self.focus_button.setEnabled(part is not None)
        self.model_import.setEnabled(part is not None)
        self.model_align.setEnabled(model is not None)
        self.model_remove.setEnabled(model is not None)
        status = model.asset.name if model else "Kılıf gövdesi gösteriliyor" if part else ""
        self.model_status.setText(status)
        self.model_status.setToolTip(status)

    def set_part_model(self, part, model):
        models = self.models.copy()
        if model is None:
            models.pop(part, None)
        else:
            models[part] = model
        payload = encode_preview(models)
        self.models = models
        self.canvas.models = models
        self.canvas.update()
        self.update_model_controls()
        self.update_mounting()
        self.preview_changed.emit(payload)

    def import_model(self):
        part = self.part_picker.currentData()
        if part is None:
            return
        name, _ = QFileDialog.getOpenFileName(
            self, "3B parça modeli seç", "", "3B modeller (*.stl *.obj *.gltf *.glb *.step *.stp)",
        )
        if not name:
            return
        try:
            path = Path(name)
            with path.open("rb") as stream:
                source = stream.read(MAX_ASSET_BYTES + 1)
            self.set_part_model(part, ModelInstance(load_model(path.name, source, source_dir=path.parent)))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "3B model açılamadı", str(error))

    def align_model(self):
        part = self.part_picker.currentData()
        model = self.models.get(part)
        if model is not None:
            dialog = AlignmentDialog(self, model.alignment)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.set_part_model(part, replace(model, alignment=dialog.value()))

    def remove_model(self):
        part = self.part_picker.currentData()
        if part in self.models:
            self.set_part_model(part, None)

    def export_png(self, filename=None):
        if filename is None:
            filename, _ = QFileDialog.getSaveFileName(self, "3B görünümü kaydet", "kart_3b.png", "PNG (*.png)")
        if not filename:
            return False
        return self.canvas.grab().save(filename, "PNG")
