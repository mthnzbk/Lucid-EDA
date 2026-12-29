from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .footprint_library import MAX_LIBRARY, footprints_bytes, read_kicad_footprint
from .footprints import FOOTPRINTS
from .model import Footprint, LAYERS, MechanicalHole, PadSpec, hole_span, pad_dimensions, validate_footprint


PAD_TYPES = {"THT": LAYERS, "SMD üst": ("F.Cu",), "SMD alt": ("B.Cu",)}
PAD_SHAPES = {
    "Daire": "circle",
    "Kare": "square",
    "Altıgen": "hexagon",
    "Dikdörtgen": "rect",
    "Oval": "oval",
    "Yuvarlak köşe": "roundrect",
}
ANGLES = {str(angle): angle for angle in (0, 90, 180, 270)}


class FootprintPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(170)
        self.footprint = None

    def set_footprint(self, footprint):
        self.footprint = footprint
        self.update()

    @staticmethod
    def extent(footprint):
        left, top = -footprint.width / 2, -footprint.height / 2
        bounds = QRectF(left, top, footprint.width, footprint.height)
        for pad in footprint.pads:
            width, height = pad_dimensions(pad)
            if pad.angle in (90, 270):
                width, height = height, width
            bounds |= QRectF(pad.x - width / 2, pad.y - height / 2, width, height)
        for hole in footprint.holes:
            a, b, radius = hole_span(hole)
            left, top = min(a[0], b[0]) - radius, min(a[1], b[1]) - radius
            bounds |= QRectF(left, top, abs(a[0] - b[0]) + 2 * radius, abs(a[1] - b[1]) + 2 * radius)
        return bounds

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#193a34"))
        footprint = self.footprint
        if footprint is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = self.extent(footprint)
        scale = min((self.width() - 42) / bounds.width(), (self.height() - 34) / bounds.height(), 60.)
        painter.translate(self.width() / 2 - bounds.center().x() * scale, self.height() / 2 - bounds.center().y() * scale)
        painter.setPen(QPen(QColor("#7ab79a"), 1.0, Qt.PenStyle.DashLine))
        width, height = footprint.width * scale, footprint.height * scale
        painter.drawRect(QRectF(-width / 2, -height / 2, width, height))
        for pad in footprint.pads:
            painter.save()
            painter.translate(pad.x * scale, pad.y * scale)
            painter.rotate(pad.angle)
            width, height = (pad.width or pad.diameter) * scale, (pad.height or pad.diameter) * scale
            pad_rect = QRectF(-width / 2, -height / 2, width, height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#e6a555" if "F.Cu" in pad.layers else "#70b1dc"))
            if pad.shape == "circle":
                painter.drawEllipse(pad_rect)
            elif pad.shape in {"rect", "square"}:
                painter.drawRect(pad_rect)
            elif pad.shape == "hexagon":
                from math import cos, pi, sin
                from PySide6.QtCore import QPointF
                from PySide6.QtGui import QPolygonF
                rx, ry = width / 2, height / 2
                painter.drawPolygon(QPolygonF([
                    QPointF(rx * cos(i * pi / 3), ry * sin(i * pi / 3)) for i in range(6)
                ]))
            else:
                radius = pad.radius * scale if pad.shape == "roundrect" else min(width, height) / 2
                painter.drawRoundedRect(pad_rect, radius, radius)
            if pad.drill:
                self.draw_drill(painter, scale, pad.drill, pad.slot, height > width)
            painter.restore()
            painter.setPen(QColor("#f6f4e9"))
            painter.drawText(QRectF(pad.x * scale - 20, pad.y * scale + 2, 40, 18), Qt.AlignmentFlag.AlignCenter, pad.number)
        for hole in footprint.holes:
            painter.save()
            painter.translate(hole.x * scale, hole.y * scale)
            painter.rotate(hole.angle)
            self.draw_drill(painter, scale, hole.diameter, hole.length, False)
            painter.restore()

    @staticmethod
    def draw_drill(painter, scale, diameter, length, vertical):
        narrow, long = diameter * scale, (length or diameter) * scale
        width, height = (narrow, long) if vertical else (long, narrow)
        painter.setPen(QPen(QColor("#a2c3aa"), .7))
        painter.setBrush(QColor("#0d1c1a"))
        painter.drawRoundedRect(QRectF(-width / 2, -height / 2, width, height), narrow / 2, narrow / 2)


class FootprintLibraryDialog(QDialog):
    def __init__(self, parent, custom_footprints, used_ids=()):
        super().__init__(parent)
        self.custom_footprints = dict(custom_footprints)
        self.working = dict(custom_footprints)
        self.used_ids = set(used_ids)
        self.current_key = None
        self.loading = False
        self.setWindowTitle("PCB kılıf kitaplığı")
        self.resize(1050, 700)

        layout = QVBoxLayout(self)
        split = QHBoxLayout()
        layout.addLayout(split, 1)
        library = QVBoxLayout()
        library.addWidget(QLabel("Proje kılıfları"))
        self.choices = QListWidget()
        self.choices.setAccessibleName("Proje PCB kılıfları")
        self.choices.setMaximumWidth(225)
        library.addWidget(self.choices, 1)
        for label, action in (("Yeni kılıf", self.add_footprint), ("Kılıf sihirbazı…", self.open_wizard),
                              ("Hazır kılıftan kopyala…", self.copy_builtin),
                              ("KiCad kılıfı içe aktar…", self.import_footprint), ("Kılıfı kaldır", self.remove_footprint)):
            button = QPushButton(label)
            button.clicked.connect(action)
            if action == self.import_footprint:
                button.setToolTip("Bakır padleri, delikleri ve kılıf ölçülerini içe aktarır.")
            library.addWidget(button)
        split.addLayout(library)

        self.editing = QWidget()
        editor = QVBoxLayout(self.editing)
        editor.setContentsMargins(3, 0, 0, 0)
        details = QFormLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(120)
        self.width = self.measure()
        self.height = self.measure()
        self.body_height = self.measure(0.)
        for label, field in (("Kılıf adı", self.name), ("Genişlik", self.width), ("Derinlik", self.height),
                             ("Gövde yüksekliği", self.body_height)):
            details.addRow(label, field)
        editor.addLayout(details)
        self.preview = FootprintPreview()
        self.preview.setAccessibleName("Kılıf geometrisi önizlemesi")
        editor.addWidget(self.preview)

        tabs = QTabWidget()
        self.pad_grid = self.add_table(tabs, "Bakır padler", ("Numara", "Tür", "Biçim", "X", "Y", "En", "Boy", "Delik Ø", "Yuva boyu", "Açı", "Köşe yarıçapı"), self.add_pad)
        self.hole_grid = self.add_table(tabs, "Kaplamasız delikler", ("X", "Y", "Delik Ø", "Yuva boyu", "Açı"), self.add_hole)
        editor.addWidget(tabs, 1)
        notes = QLabel("Ölçüler mm. Y aşağı artar. Açı saat yönünde. Yuvasız delikte yuva boyu 0 olmalı.")
        notes.setWordWrap(True)
        editor.addWidget(notes)
        split.addWidget(self.editing, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.keys = list(self.working)
        self.choices.currentRowChanged.connect(self.select)
        self.name.textChanged.connect(self.changed)
        for field in (self.width, self.height, self.body_height):
            field.valueChanged.connect(self.changed)
        self.pad_grid.cellChanged.connect(self.changed)
        self.hole_grid.cellChanged.connect(self.changed)
        self.refresh_list(self.keys[0] if self.keys else None)

    @staticmethod
    def measure(minimum=.01):
        field = QDoubleSpinBox()
        field.setDecimals(6)
        field.setRange(minimum, 9999.)
        field.setSuffix(" mm")
        return field

    def add_table(self, tabs, name, columns, add):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        table = QTableWidget(0, len(columns))
        table.setAccessibleName(name)
        table.setHorizontalHeaderLabels(columns)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(table, 1)
        actions = QHBoxLayout()
        more, fewer = QPushButton("Satır ekle"), QPushButton("Satırı kaldır")
        more.clicked.connect(add)
        fewer.clicked.connect(lambda: self.remove_row(table))
        actions.addWidget(more)
        actions.addWidget(fewer)
        actions.addStretch()
        layout.addLayout(actions)
        tabs.addTab(panel, name)
        return table

    def remove_row(self, table):
        row = table.currentRow()
        if row >= 0:
            table.removeRow(row)
            self.changed()

    def choices_cell(self, table, row, column, options, value):
        combo = QComboBox()
        for label, key in options.items():
            combo.addItem(label, key)
        combo.setCurrentIndex(combo.findData(value))
        combo.currentIndexChanged.connect(self.changed)
        table.setCellWidget(row, column, combo)

    @staticmethod
    def text_cell(table, row, column, value):
        table.setItem(row, column, QTableWidgetItem(str(value) if isinstance(value, str) else f"{value:.8f}".rstrip("0").rstrip(".")))

    def put_pad(self, pad):
        table = self.pad_grid
        row = table.rowCount()
        table.insertRow(row)
        self.text_cell(table, row, 0, pad.number)
        pad_type = next(label for label, layers in PAD_TYPES.items() if set(layers) == set(pad.layers))
        self.choices_cell(table, row, 1, {label: label for label in PAD_TYPES}, pad_type)
        self.choices_cell(table, row, 2, PAD_SHAPES, pad.shape)
        for column, value in enumerate((pad.x, pad.y, pad.width or pad.diameter, pad.height or pad.diameter, pad.drill, pad.slot), 3):
            self.text_cell(table, row, column, value)
        self.choices_cell(table, row, 9, ANGLES, pad.angle)
        self.text_cell(table, row, 10, pad.radius)

    def put_hole(self, hole):
        table = self.hole_grid
        row = table.rowCount()
        table.insertRow(row)
        for column, value in enumerate((hole.x, hole.y, hole.diameter, hole.length)):
            self.text_cell(table, row, column, value)
        self.choices_cell(table, row, 4, ANGLES, hole.angle)

    def add_pad(self):
        used = {self.pad_grid.item(row, 0).text().strip() for row in range(self.pad_grid.rowCount())}
        if self.pad_grid.rowCount() >= 256:
            self.status.setText("Pad sayısı izin verilen sınırı aşıyor.")
            return
        number = next(str(i) for i in range(1, 257) if str(i) not in used)
        center = self.width.value() / 2
        x = min(center - .9, -center + 1. + self.pad_grid.rowCount() * 2.54)
        with QSignalBlocker(self.pad_grid):
            self.put_pad(PadSpec(number, x, 0., 1.7, .85, width=1.7, height=1.7))
        self.changed()

    def add_hole(self):
        if self.hole_grid.rowCount() >= 128:
            self.status.setText("Delik sayısı izin verilen sınırı aşıyor.")
            return
        with QSignalBlocker(self.hole_grid):
            self.put_hole(MechanicalHole(0., self.height.value() / 2 + 3., 3.2))
        self.changed()

    @staticmethod
    def number(table, row, column):
        item = table.item(row, column)
        try:
            return float(item.text().strip().replace(",", "."))
        except (AttributeError, ValueError) as error:
            raise ValueError(f"{row + 1}. satırdaki {table.horizontalHeaderItem(column).text()} ölçüsü geçersiz.") from error

    def draft(self):
        table = self.pad_grid
        pads = []
        for row in range(table.rowCount()):
            number = table.item(row, 0).text().strip()
            layers = PAD_TYPES[table.cellWidget(row, 1).currentData()]
            shape = table.cellWidget(row, 2).currentData()
            x, y, width, height, drill, slot = (self.number(table, row, column) for column in range(3, 9))
            angle = table.cellWidget(row, 9).currentData()
            radius = self.number(table, row, 10)
            pads.append(PadSpec(number, x, y, min(width, height), drill, layers, shape, width, height, slot, angle, radius))
        holes = []
        table = self.hole_grid
        for row in range(table.rowCount()):
            values = (self.number(table, row, column) for column in range(4))
            holes.append(MechanicalHole(*values, table.cellWidget(row, 4).currentData()))
        footprint = Footprint(self.name.text().strip(), tuple(pads), self.width.value(), self.height.value(),
                              self.body_height.value(), tuple(holes))
        validate_footprint(footprint)
        return footprint

    def changed(self, *_):
        if not self.loading and self.current_key is not None:
            self.store_current()

    def store_current(self):
        if self.current_key is None:
            return True
        try:
            footprint = self.draft()
        except ValueError as error:
            self.status.setText(str(error))
            return False
        self.working[self.current_key] = footprint
        item = self.choices.item(self.keys.index(self.current_key))
        if item is not None:
            item.setText(footprint.name)
        self.preview.set_footprint(footprint)
        self.status.setText(f"{len(footprint.pads)} bakır pad · {len(footprint.holes)} kaplamasız delik")
        return True

    def refresh_list(self, selected):
        with QSignalBlocker(self.choices):
            self.keys = list(self.working)
            self.choices.clear()
            self.choices.addItems([self.working[key].name for key in self.keys])
            self.choices.setCurrentRow(self.keys.index(selected) if selected is not None else -1)
        self.load_current(selected)

    def select(self, row):
        if not self.store_current():
            with QSignalBlocker(self.choices):
                self.choices.setCurrentRow(self.keys.index(self.current_key))
            return
        self.load_current(self.keys[row] if row >= 0 else None)

    def load_current(self, key):
        self.loading = True
        try:
            self.current_key = key
            footprint = self.working.get(key)
            self.editing.setEnabled(footprint is not None)
            self.pad_grid.setRowCount(0)
            self.hole_grid.setRowCount(0)
            self.preview.set_footprint(footprint)
            if footprint is None:
                self.name.clear()
                self.status.setText("Bir kılıf oluşturun veya KiCad dosyasından içe aktarın.")
                return
            self.name.setText(footprint.name)
            self.width.setValue(footprint.width)
            self.height.setValue(footprint.height)
            self.body_height.setValue(footprint.body_height)
            for pad in footprint.pads:
                self.put_pad(pad)
            for hole in footprint.holes:
                self.put_hole(hole)
            self.status.setText(f"{len(footprint.pads)} bakır pad · {len(footprint.holes)} kaplamasız delik")
        finally:
            self.loading = False

    def append(self, footprint):
        if len(self.working) >= MAX_LIBRARY:
            self.status.setText("Projeye en fazla 256 özel kılıf eklenebilir.")
            return
        key = f"custom_{uuid4().hex}"
        self.working[key] = footprint
        self.refresh_list(key)

    def add_footprint(self):
        if self.store_current():
            pads = (PadSpec("1", -1.27, 0., 1.7, .85, width=1.7, height=1.7),
                    PadSpec("2", 1.27, 0., 1.7, .85, width=1.7, height=1.7))
            self.append(Footprint("Yeni kılıf", pads, 5.08, 3.2))
            self.name.setFocus()
            self.name.selectAll()

    def open_wizard(self):
        if not self.store_current():
            return
        from .footprint_wizard import FootprintWizardDialog
        dialog = FootprintWizardDialog(self)
        if dialog.exec() and dialog.result_footprint is not None:
            self.append(dialog.result_footprint)

    def copy_builtin(self):
        if not self.store_current():
            return
        options = {f"{footprint.name} · {key}": footprint for key, footprint in FOOTPRINTS.items()}
        choice, okay = QInputDialog.getItem(self, "Kılıf kopyala", "Hazır kılıf", list(options), editable=False)
        if okay:
            footprint = options[choice]
            self.append(replace(footprint, name=f"{footprint.name} (kopya)"))

    def import_footprint(self):
        if not self.store_current():
            return
        path, _ = QFileDialog.getOpenFileName(self, "KiCad kılıfı aç", "", "KiCad kılıfı (*.kicad_mod)")
        if not path:
            return
        try:
            footprint = read_kicad_footprint(Path(path))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Kılıf içe aktarılamadı", str(error))
            return
        self.append(footprint)

    def remove_footprint(self):
        key = self.current_key
        if key is None:
            return
        if key in self.used_ids:
            self.status.setText("Kılıf şemada bir bileşene atanmış. Önce bileşenin kılıf atamasını değiştirin.")
            return
        del self.working[key]
        self.refresh_list(next(iter(self.working), None))

    def accept(self):
        if not self.store_current():
            return
        try:
            footprints_bytes(self.working)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.custom_footprints = self.working.copy()
        super().accept()
