from PySide6.QtCore import QEvent, QMimeData, Qt
from PySide6.QtGui import QDrag, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QTreeWidget, QVBoxLayout,
)

from .favorites import load_favorites, toggle_favorite
from .graphics import PAPER, ComponentItem
from .model import Component

SYMBOL_MIME = "application/x-devreatolyesi-symbol"


class PaletteTree(QTreeWidget):
    def startDrag(self, supportedActions):
        item = self.currentItem()
        kind = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if not kind:
            return
        mime = QMimeData()
        mime.setData(SYMBOL_MIME, str(kind).encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class QuickAddDialog(QDialog):
    def __init__(self, parent, symbols: dict):
        super().__init__(parent)
        self.symbols = symbols
        self.selected_kind = ""
        self.data_folder = getattr(parent, "data_folder", None)
        self.favorites = load_favorites(self.data_folder)
        self.setWindowTitle("Hızlı bileşen ekle")
        self.resize(620, 420)

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Bileşen adı, değer veya anahtar kelime yazın…")
        self.search.setAccessibleName("Hızlı bileşen ara")
        self.search.textChanged.connect(lambda _t: self._populate())
        self.search.installEventFilter(self)
        self.fav_only = QCheckBox("Yalnızca favoriler")
        self.fav_only.toggled.connect(lambda _c: self._populate())
        self.fav_btn = QPushButton("★ Favori")
        self.fav_btn.clicked.connect(self._toggle_current_favorite)
        top.addWidget(self.search, 1)
        top.addWidget(self.fav_only)
        top.addWidget(self.fav_btn)
        root.addLayout(top)

        body = QHBoxLayout()
        self.listing = QListWidget()
        self.listing.currentItemChanged.connect(self._update_preview)
        self.listing.itemDoubleClicked.connect(lambda _item: self.accept())
        body.addWidget(self.listing, 2)

        right = QVBoxLayout()
        self.preview_scene = QGraphicsScene(self)
        self.preview_view = QGraphicsView(self.preview_scene)
        self.preview_view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.preview_view.setBackgroundBrush(PAPER)
        self.preview_view.setMinimumSize(210, 220)
        right.addWidget(self.preview_view, 1)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        right.addWidget(self.info)
        body.addLayout(right, 1)
        root.addLayout(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Yerleştir")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._populate()
        self.search.setFocus()

    def _toggle_current_favorite(self):
        current = self.listing.currentItem()
        if current is None:
            return
        kind = current.data(Qt.ItemDataRole.UserRole)
        self.favorites = toggle_favorite(self.data_folder, kind)
        self._populate()
        for idx in range(self.listing.count()):
            if self.listing.item(idx).data(Qt.ItemDataRole.UserRole) == kind:
                self.listing.setCurrentRow(idx)
                break

    def eventFilter(self, watched, event):
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.listing.count():
                row = self.listing.currentRow()
                delta = 1 if event.key() == Qt.Key.Key_Down else -1
                self.listing.setCurrentRow(max(0, min(self.listing.count() - 1, row + delta)))
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.accept()
                return True
        return super().eventFilter(watched, event)

    def _populate(self, text: str | None = None):
        if text is None:
            text = self.search.text()
        query = text.casefold().replace("\u0307", "").strip()
        only_favs = self.fav_only.isChecked()
        fav_set = set(self.favorites)
        self.listing.clear()
        ordered = sorted(self.symbols.items(), key=lambda kv: (kv[0] not in fav_set, kv[1].name))
        for key, symbol in ordered:
            if only_favs and key not in fav_set:
                continue
            haystack = f"{symbol.name} {symbol.value} {key} {symbol.group}".casefold().replace("\u0307", "")
            if query in haystack:
                prefix = "★ " if key in fav_set else ""
                item = QListWidgetItem(f"{prefix}{symbol.name}  ({symbol.group})")
                item.setData(Qt.ItemDataRole.UserRole, key)
                self.listing.addItem(item)
        if self.listing.count():
            self.listing.setCurrentRow(0)
        else:
            self.preview_scene.clear()
            self.info.setText("Eşleşen bileşen yok.")

    def _update_preview(self, current, _previous):
        self.preview_scene.clear()
        if current is None:
            return
        key = current.data(Qt.ItemDataRole.UserRole)
        symbol = self.symbols[key]
        part = Component(f"{symbol.prefix}1", key, symbol.value, (0, 0))
        item = ComponentItem(part, symbol)
        self.preview_scene.addItem(item)
        bounds = item.boundingRect().adjusted(-20, -20, 20, 20)
        self.preview_scene.setSceneRect(bounds)
        self.preview_view.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)
        self.info.setText(f"{symbol.name}\nGrup: {symbol.group}\nPin sayısı: {len(symbol.pins)}")

    def accept(self):
        current = self.listing.currentItem()
        if current is None:
            return
        self.selected_kind = current.data(Qt.ItemDataRole.UserRole)
        super().accept()
