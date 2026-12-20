"""Inspect fabrication artwork from a local ZIP or separate Gerber and drill files."""

from pathlib import Path
from zipfile import BadZipFile

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QGraphicsPathItem, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from .cam_reader import EXTENSIONS, SCALE, read_layers


_LAYERS = {
    "Copper,Top": ("Üst bakır", "#fa796a", 20, 0.86, True),
    "Copper,Bot": ("Alt bakır", "#689df5", 10, 0.70, True),
    "Copper,L2,Inr": ("İç bakır 1", "#9ec78e", 14, 0.7, False),
    "Copper,L3,Inr": ("İç bakır 2", "#c786c6", 13, 0.7, False),
    "Soldermask,Top": ("Üst lehim maskesi", "#61e6a4", 30, 0.72, False),
    "Soldermask,Bot": ("Alt lehim maskesi", "#4bba9b", 31, 0.72, False),
    "Paste,Top": ("Üst lehim pastası", "#ffb65d", 40, 0.81, False),
    "Paste,Bot": ("Alt lehim pastası", "#bd8af0", 41, 0.81, False),
    "Legend,Top": ("Üst baskı", "#f4f0df", 50, 1, True),
    "Legend,Bot": ("Alt baskı", "#babcf0", 49, 1, False),
    "Profile": ("Kart sınırı", "#ffd571", 60, 1, True),
    "Plated": ("Kaplamalı delikler", "#111820", 80, 1, True),
    "NonPlated": ("Kaplamasız delikler", "#111820", 80, 1, True),
    "Drill": ("Delikler", "#111820", 80, 1, True),
}

_EXTENSION_FUNCTIONS = {
    ".gtl": "Copper,Top", ".gbl": "Copper,Bot", ".gts": "Soldermask,Top",
    ".gbs": "Soldermask,Bot", ".gtp": "Paste,Top", ".gbp": "Paste,Bot",
    ".gto": "Legend,Top", ".gbo": "Legend,Bot", ".gko": "Profile", ".gm1": "Profile",
    ".g2": "Copper,L2,Inr", ".g3": "Copper,L3,Inr", ".gt1": "Copper,L2,Inr", ".gt2": "Copper,L3,Inr",
}


def _style_for(layer):
    function = layer.function or _EXTENSION_FUNCTIONS.get(Path(layer.name).suffix.lower(), "")
    # X2 copper attributes include the stack index between the function and the side.
    if function.startswith("Copper,"):
        parts = function.split(",")
        if len(parts) >= 3 and parts[2] != "Inr":
            function = f"Copper,{parts[2]}"
    for prefix, style in _LAYERS.items():
        if function == prefix or function.startswith(f"{prefix},"):
            return style
    return ("Gerber", "#80d4cf", 15, 0.82, True)


class _ArtworkView(QGraphicsView):
    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setBackgroundBrush(QColor("#18232e"))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.fit_scale = 1.0

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if not self.scene().sceneRect().isEmpty() and steps:
            factor = 1.2 ** steps
            relative = self.transform().m11() * factor / self.fit_scale
            if 0.2 <= relative <= 100:
                self.scale(factor, factor)
        event.accept()

    def fit_artwork(self):
        bounds = self.scene().sceneRect()
        if not bounds.isEmpty():
            self.resetTransform()
            self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)
            self.fit_scale = self.transform().m11()


class CamViewer(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("CAM önizleme")
        self.resize(1030, 680)
        self._items = []

        self._scene = QGraphicsScene(self)
        self._view = _ArtworkView(self._scene)
        self._layers = QListWidget()
        self._layers.itemChanged.connect(self._set_layer_visibility)
        self._layers.setAlternatingRowColors(True)
        self._layers.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._layers.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        open_button = QPushButton("Üretim ZIP’i / katmanları aç…")
        open_button.clicked.connect(self._choose_files)
        self._fit = QPushButton("Sığdır")
        self._fit.setEnabled(False)
        self._fit.clicked.connect(self._view.fit_artwork)

        top = QHBoxLayout()
        top.addWidget(open_button)
        top.addWidget(self._fit)
        top.addStretch()

        sidebar = QWidget()
        layer_layout = QVBoxLayout(sidebar)
        layer_layout.setContentsMargins(0, 0, 0, 0)
        layer_layout.addWidget(QLabel("Katmanlar"))
        layer_layout.addWidget(self._layers)
        split = QSplitter()
        split.addWidget(sidebar)
        split.addWidget(self._view)
        split.setSizes([340, 690])
        split.setStretchFactor(1, 1)
        split.setCollapsible(0, False)
        split.setCollapsible(1, False)

        self._status = QLabel("Önizlemek için yerel bir üretim ZIP’i veya Gerber ve delik dosyalarını açın.")
        self._status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(split, 1)
        layout.addWidget(self._status)

    def _choose_files(self):
        layer_patterns = " ".join(f"*{extension}" for extension in sorted(EXTENSIONS))
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Üretim dosyalarını aç", "",
            f"Üretim dosyaları (*.zip {layer_patterns});;Üretim ZIP’i (*.zip);;CAM katmanları ({layer_patterns})",
        )
        if paths:
            try:
                self.open_files(paths)
            except (BadZipFile, OSError, RuntimeError, ValueError) as error:
                QMessageBox.warning(self, "Üretim dosyaları açılamadı", str(error))

    def open_files(self, paths):
        layers = read_layers(paths)
        self._layers.clear()
        self._scene.clear()
        self._items.clear()
        has_visible_geometry = False
        for layer in layers:
            label, color, order, opacity, visible = _style_for(layer)
            if layer.mask_openings:
                label += " açıklıkları"
            graphics = QGraphicsPathItem(layer.graphics)
            if order == 80:
                graphics.setPen(QPen(QColor("#a6b5c5"), 45))
                swatch = "#7d8896"
            else:
                graphics.setPen(QPen(Qt.PenStyle.NoPen))
                swatch = color
            graphics.setBrush(QBrush(QColor(color)))
            graphics.setZValue(order)
            graphics.setOpacity(opacity)
            self._scene.addItem(graphics)
            graphics.setVisible(visible)
            has_visible_geometry |= visible and not layer.graphics.isEmpty()
            self._items.append(graphics)

            row = QListWidgetItem(f"{label} · {layer.name}")
            row.setToolTip(layer.name)
            text_color = QColor(swatch)
            if self.palette().base().color().lightness() > 150:
                text_color = text_color.darker(180)
            row.setForeground(QBrush(text_color))
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
            self._layers.addItem(row)

        if not has_visible_geometry:
            for index, graphics in enumerate(self._items):
                if not graphics.path().isEmpty():
                    self._layers.item(index).setCheckState(Qt.CheckState.Checked)
        # Bounds are based on the complete job so switching layers keeps registration.
        bounds = self._scene.itemsBoundingRect()
        if bounds.isEmpty():
            self._scene.setSceneRect(bounds)
            self._fit.setEnabled(False)
            self._status.setText(f"{len(layers)} katman · Çizim içeren katman bulunamadı.")
            return
        margin = max(bounds.width(), bounds.height()) * 0.045
        self._scene.setSceneRect(bounds.adjusted(-margin, -margin, margin, margin))
        self._fit.setEnabled(True)
        self._view.fit_artwork()
        self._status.setText(
            f"{len(layers)} katman · Çizim alanı {bounds.width() / SCALE:.2f} × {bounds.height() / SCALE:.2f} mm · "
            "Yakınlaştırmak için tekerleği kullanın. Kaydırmak için çizimi sürükleyin."
        )

    def _set_layer_visibility(self, row):
        self._items[self._layers.row(row)].setVisible(row.checkState() == Qt.CheckState.Checked)


def show_cam_viewer(parent):
    CamViewer(parent).exec()
