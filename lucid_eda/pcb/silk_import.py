from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout,
)

from .model import SilkGraphic, SilkText


def _load_raster_image(path: Path, cols: int) -> QImage:
    if path.suffix.lower() == ".svg":
        renderer = QSvgRenderer(str(path))
        if not renderer.isValid():
            raise ValueError(f"SVG dosyası okunamadı: {path.name}")
        box = renderer.defaultSize()
        w = max(1, box.width() if box.width() > 0 else 100)
        h = max(1, box.height() if box.height() > 0 else 100)
        rows = max(1, round(cols * h / w))
        img = QImage(cols, rows, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        renderer.render(painter)
        painter.end()
        return img
    img = QImage(str(path))
    if img.isNull():
        raise ValueError(f"Görsel dosyası okunamadı: {path.name}")
    rows = max(1, round(cols * img.height() / max(1, img.width())))
    return img.scaled(cols, rows, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def import_silk_graphic(
    path: str | Path,
    *,
    width_mm: float = 15.0,
    x: float = 10.0,
    y: float = 10.0,
    layer: str = "F.SilkS",
    threshold: int = 140,
    invert: bool = False,
    cols: int = 80,
) -> SilkGraphic:
    src = Path(path)
    img = _load_raster_image(src, max(8, min(160, cols)))
    w_px, h_px = img.width(), img.height()
    height_mm = round(width_mm * h_px / max(1, w_px), 3)
    cell_w = width_mm / w_px
    cell_h = height_mm / h_px
    rects: list[tuple[float, float, float, float]] = []
    for row in range(h_px):
        run_start = None
        for col in range(w_px):
            c = QColor(img.pixel(col, row))
            luma = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
            fg = (c.alpha() > 64) and ((luma > threshold) if invert else (luma < threshold))
            if fg and run_start is None:
                run_start = col
            elif not fg and run_start is not None:
                rects.append((
                    round(run_start * cell_w, 3), round(row * cell_h, 3),
                    round((col - run_start) * cell_w, 3), round(cell_h, 3),
                ))
                run_start = None
        if run_start is not None:
            rects.append((
                round(run_start * cell_w, 3), round(row * cell_h, 3),
                round((w_px - run_start) * cell_w, 3), round(cell_h, 3),
            ))
    if not rects:
        raise ValueError("Görselden baskı pikseli çıkarılamadı (eşik değerini veya ters çevirmeyi kontrol edin).")
    return SilkGraphic(src.stem[:40] or "Grafik", round(x, 2), round(y, 2), round(width_mm, 2), height_mm, layer, tuple(rects))


class SilkTextDialog(QDialog):
    def __init__(self, parent, default_layer: str = "F.SilkS", x: float = 10.0, y: float = 10.0):
        super().__init__(parent)
        self.setWindowTitle("Silkscreen Yazı Ekle")
        form = QFormLayout(self)
        self.text_edit = QLineEdit("DEVRE v1.0")
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(0.4, 20.0)
        self.size_spin.setValue(1.5)
        self.size_spin.setSuffix(" mm")
        self.layer_combo = QComboBox()
        self.layer_combo.addItem("Üst baskı (F.SilkS)", "F.SilkS")
        self.layer_combo.addItem("Alt baskı (B.SilkS)", "B.SilkS")
        self.layer_combo.setCurrentIndex(1 if default_layer == "B.SilkS" else 0)
        self.x_spin, self.y_spin = QDoubleSpinBox(), QDoubleSpinBox()
        for sp, val in ((self.x_spin, x), (self.y_spin, y)):
            sp.setRange(0.0, 9999.0)
            sp.setValue(val)
            sp.setSuffix(" mm")
        for title, w in (("Yazı", self.text_edit), ("Boyut", self.size_spin), ("Katman", self.layer_combo),
                         ("X", self.x_spin), ("Y", self.y_spin)):
            form.addRow(title, w)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def build_text(self) -> SilkText:
        return SilkText(
            self.text_edit.text().strip() or "YAZI",
            round(self.x_spin.value(), 2), round(self.y_spin.value(), 2),
            round(self.size_spin.value(), 2), 0, self.layer_combo.currentData(),
        )


class SilkImportDialog(QDialog):
    def __init__(self, parent, default_layer: str = "F.SilkS"):
        super().__init__(parent)
        self.setWindowTitle("SVG / PNG Desen İçe Aktar")
        form = QFormLayout(self)
        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        browse = QPushButton("Seç…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 200.0)
        self.width_spin.setValue(15.0)
        self.width_spin.setSuffix(" mm")
        self.threshold = QSpinBox()
        self.threshold.setRange(10, 245)
        self.threshold.setValue(140)
        self.invert = QCheckBox("Renkleri ters çevir (beyaz desen)")
        self.layer_combo = QComboBox()
        self.layer_combo.addItem("Üst baskı (F.SilkS)", "F.SilkS")
        self.layer_combo.addItem("Alt baskı (B.SilkS)", "B.SilkS")
        self.layer_combo.setCurrentIndex(1 if default_layer == "B.SilkS" else 0)
        for title, w in (("Dosya", row), ("Genişlik", self.width_spin), ("Eşik (0–255)", self.threshold),
                         ("Katman", self.layer_combo)):
            form.addRow(title, w)
        form.addRow(self.invert)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self):
        fn, _ = QFileDialog.getOpenFileName(self, "SVG veya PNG seç", "", "Görseller (*.svg *.png *.bmp *.jpg)")
        if fn:
            self.path_edit.setText(fn)


def run_add_silk_text(editor):
    side = editor.layer.currentData().replace("Cu", "SilkS")
    dlg = SilkTextDialog(editor, side, round(editor.board.width / 2, 1), round(editor.board.height / 2, 1))
    if dlg.exec():
        text = dlg.build_text()
        editor.commit(replace(editor.board, silk=(*editor.board.silk, text)), "Silkscreen yazısı ekle")


def run_import_silk_image(editor):
    side = editor.layer.currentData().replace("Cu", "SilkS")
    dlg = SilkImportDialog(editor, side)
    if not dlg.exec() or not dlg.path_edit.text().strip():
        return
    try:
        graphic = import_silk_graphic(
            dlg.path_edit.text().strip(),
            width_mm=dlg.width_spin.value(),
            x=round(editor.board.width / 3, 1),
            y=round(editor.board.height / 3, 1),
            layer=dlg.layer_combo.currentData(),
            threshold=dlg.threshold.value(),
            invert=dlg.invert.isChecked(),
        )
    except ValueError as err:
        QMessageBox.warning(editor, "Desen içe aktarılamadı", str(err))
        return
    editor.commit(replace(editor.board, graphics=(*editor.board.graphics, graphic)), "SVG/PNG deseni ekle")
