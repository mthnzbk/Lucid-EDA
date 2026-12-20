from dataclasses import asdict
from uuid import uuid4

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .schematic.document import read_symbol
from .schematic.graphics import ACCENT, PAPER, STROKE, dot, line
from .schematic.library import PIN_ROLES, Pin, Symbol


class SymbolSketch(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.editor = parent
        self.setMinimumSize(500, 380)
        self.setMouseTracking(True)
        self.strokes = []
        self.start = None
        self.pointer = None

    def point_at(self, event):
        point = event.position() - QPointF(self.rect().center())
        return tuple(max(-256, min(256, round(value / 8) * 8)) for value in (point.x(), point.y()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.start = None
        elif event.button() == Qt.MouseButton.LeftButton:
            point = self.point_at(event)
            if self.editor.pin_mode.isChecked():
                self.editor.add_pin(*point)
            elif self.editor.erase_mode.isChecked():
                position = event.position() - QPointF(self.rect().center())
                self.erase_stroke(position)
            elif self.start is None:
                self.start = point
            else:
                if self.start != point:
                    self.strokes.append((*self.start, *point))
                self.start = None
        self.update()

    def erase_stroke(self, position: QPointF):
        closest = None
        distance = 7 ** 2
        for index, (x1, y1, x2, y2) in enumerate(self.strokes):
            dx, dy = x2 - x1, y2 - y1
            length = dx * dx + dy * dy
            px, py = position.x() - x1, position.y() - y1
            projected = max(0, min(1, (px * dx + py * dy) / length)) if length else 0
            squared = (px - projected * dx) ** 2 + (py - projected * dy) ** 2
            if squared < distance:
                closest, distance = index, squared
        if closest is not None:
            self.strokes.pop(closest)

    def mouseMoveEvent(self, event):
        self.pointer = self.point_at(event)
        self.update()

    def undo(self):
        if self.start is not None:
            self.start = None
        elif self.strokes:
            self.strokes.pop()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), PAPER)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.rect().center())
        painter.setPen(QPen(QColor("#d6c9a5"), 1.3))
        for x in range(-256, 257, 16):
            for y in range(-256, 257, 16):
                painter.drawPoint(QPointF(x, y))
        painter.setPen(QPen(STROKE, 2))
        for stroke in self.strokes:
            line(painter, *stroke)
        painter.setPen(QPen(ACCENT, 1.4))
        if self.start is not None and self.pointer is not None:
            line(painter, *self.start, *self.pointer)
        for row in range(self.editor.pins.rowCount()):
            try:
                x, y = (int(self.editor.cell(row, column)) for column in (2, 3))
            except ValueError:
                continue
            dot(painter, x, y, 4)
            painter.drawText(QPointF(x + 6, y - 5), self.editor.cell(row, 0))
        painter.end()


class SymbolEditor(QDialog):
    def __init__(self, parent=None, key: str | None = None, symbol: Symbol | None = None):
        super().__init__(parent)
        self.key = key
        self.original = symbol
        self.setWindowTitle("Özel sembolü düzenle" if symbol else "Özel sembol çiz")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(120)
        self.prefix = QLineEdit("U")
        self.prefix.setMaxLength(12)
        form.addRow("Sembol adı", self.name)
        form.addRow("Referans öneki", self.prefix)
        layout.addLayout(form)
        layout.addWidget(QLabel("Çizmek için iki noktaya tıkla. Pin eklemek veya çizgi silmek için araç seç."))
        row = QHBoxLayout()
        self.pin_mode = QPushButton("Pin ekleme")
        self.pin_mode.setCheckable(True)
        row.addWidget(self.pin_mode)
        self.erase_mode = QPushButton("Çizgi silme")
        self.erase_mode.setCheckable(True)
        row.addWidget(self.erase_mode)
        undo = QPushButton("Son çizgiyi geri al")
        row.addWidget(undo)
        delete_pin = QPushButton("Seçili pini sil")
        row.addWidget(delete_pin)
        row.addStretch()
        layout.addLayout(row)
        body = QHBoxLayout()
        self.sketch = SymbolSketch(self)
        self.pin_mode.toggled.connect(lambda on: self.switch_sketch_mode(self.erase_mode, on))
        self.erase_mode.toggled.connect(lambda on: self.switch_sketch_mode(self.pin_mode, on))
        undo.clicked.connect(self.sketch.undo)
        body.addWidget(self.sketch, 1)
        self.pins = QTableWidget(0, 5)
        self.pins.setHorizontalHeaderLabels(["Pin", "Ad", "X", "Y", "Tür"])
        self.pins.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.pins.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.pins.setMinimumWidth(400)
        self.pins.itemChanged.connect(lambda item: self.sketch.update())
        delete_pin.clicked.connect(self.remove_pin)
        body.addWidget(self.pins)
        layout.addLayout(body)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if symbol is not None:
            self.name.setText(symbol.name)
            self.prefix.setText(symbol.prefix)
            self.sketch.strokes.extend(symbol.strokes)
            for pin in symbol.pins:
                self.add_pin(pin.x, pin.y, pin)

    def switch_sketch_mode(self, other: QPushButton, active: bool):
        if active:
            other.setChecked(False)
            self.sketch.start = None
            self.sketch.update()

    def cell(self, row, column):
        item = self.pins.item(row, column)
        return item.text().strip() if item else ""

    def add_pin(self, x, y, pin: Pin | None = None):
        row = self.pins.rowCount()
        used = {self.cell(index, 0) for index in range(row)}
        if pin is None:
            key = next(str(index) for index in range(1, row + 2) if str(index) not in used)
            pin = Pin(key, key, x, y)
        self.pins.insertRow(row)
        for column, value in enumerate((pin.key, pin.label, str(x), str(y))):
            self.pins.setItem(row, column, QTableWidgetItem(value))
        self.pins.item(row, 0).setData(Qt.ItemDataRole.UserRole, pin.electrical)
        role_picker = QComboBox()
        for role, label in PIN_ROLES.items():
            role_picker.addItem(label, role)
        role_picker.setCurrentIndex(role_picker.findData(pin.role))
        self.pins.setCellWidget(row, 4, role_picker)

    def remove_pin(self):
        row = self.pins.currentRow()
        if row >= 0:
            self.pins.removeRow(row)
            self.sketch.update()

    def accept(self):
        name = self.name.text().strip()
        try:
            if not name:
                raise ValueError("Sembole bir ad ver.")
            pins = tuple(Pin(
                self.cell(row, 0), self.cell(row, 1), int(self.cell(row, 2)), int(self.cell(row, 3)),
                electrical=self.pins.item(row, 0).data(Qt.ItemDataRole.UserRole) or "",
                role=self.pins.cellWidget(row, 4).currentData(),
            ) for row in range(self.pins.rowCount()))
            previous = self.original
            value = previous.value if previous is not None and previous.value != previous.name else name
            body = Symbol(
                name, previous.group if previous else "Özel semboller", self.prefix.text().strip(),
                value, pins, tuple(self.sketch.strokes),
            )
            symbol = read_symbol(asdict(body))
        except ValueError as error:
            QMessageBox.warning(self, "Sembol oluşturulamadı", str(error))
            return
        self.result_symbol = self.key or f"user_{uuid4().hex[:24]}", symbol
        super().accept()
