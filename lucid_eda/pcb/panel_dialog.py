"""Single-design & multi-design PCB panelization and manufacturer pack dialog."""

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from .. import project as project_file
from ..i18n import current_unit, format_length, mm_to_unit, unit_suffix, unit_to_mm
from .model import Board, load_board
from .panelize import panelize_board, panelize_multi_design


class ManufacturerPackDialog(QDialog):
    def __init__(self, parent, board: Board, *, initial_tab: int = 0):
        super().__init__(parent)
        self.board = board
        self.unit = current_unit()
        self.preview_requested = False
        self.designs: list[tuple[str, Board]] = [("Mevcut Kart", board)]
        self.setWindowTitle("Panelize ve Üretici Paketi (JLCPCB / PCBWay)")
        self.resize(470, 420)
        layout = QVBoxLayout(self)

        self.vendor = QComboBox()
        self.vendor.addItem("JLCPCB (Gerber + BOM + CPL)", "jlcpcb")
        self.vendor.addItem("PCBWay (Gerber + BOM + CPL)", "pcbway")
        top_form = QFormLayout()
        top_form.addRow("Üretici formatı", self.vendor)
        layout.addLayout(top_form)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._single_tab(), "Tek Tasarım Paneli")
        self.tabs.addTab(self._multi_tab(), "Çoklu Tasarım Paneli")
        self.tabs.setCurrentIndex(initial_tab)
        layout.addWidget(self.tabs, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        preview_btn = buttons.addButton("Paneli PCB'de Önizle", QDialogButtonBox.ButtonRole.ActionRole)
        preview_btn.clicked.connect(self._preview_in_pcb)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("ZIP Oluştur…")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_preview()
        self._update_multi_preview()

    def _unit_spin(self, low_mm: float, high_mm: float, val_mm: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setDecimals(4 if self.unit == "in" else 2)
        box.setRange(mm_to_unit(low_mm, self.unit), mm_to_unit(high_mm, self.unit))
        box.setValue(mm_to_unit(val_mm, self.unit))
        box.setSuffix(unit_suffix(self.unit))
        return box

    def _single_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        self.cols = QSpinBox()
        self.cols.setRange(1, 6)
        self.cols.setValue(1)
        self.rows = QSpinBox()
        self.rows.setRange(1, 6)
        self.rows.setValue(1)
        self.spacing = self._unit_spin(0.0, 20.0, 2.0)
        self.rail = self._unit_spin(0.0, 20.0, 0.0)
        self.method = QComboBox()
        self.method.addItem("V-Cut (Çizgi kesim)", "vcut")
        self.method.addItem("Mouse-Bites (Delikli koparma)", "mousebites")
        self.preview = QLabel()
        for w in (self.cols, self.rows, self.spacing, self.rail):
            w.valueChanged.connect(self._update_preview)
        form.addRow("Panel sütun (X)", self.cols)
        form.addRow("Panel satır (Y)", self.rows)
        form.addRow("Kart arası boşluk", self.spacing)
        form.addRow("Kenar rayı genişliği", self.rail)
        form.addRow("Ayırma yöntemi", self.method)
        form.addRow("Panel boyutu", self.preview)
        return tab

    def _multi_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        self.design_list = QListWidget()
        vbox.addWidget(self.design_list, 1)
        btns = QHBoxLayout()
        add_file = QPushButton("Proje Ekle (.lcde)…")
        add_file.clicked.connect(self._add_lcde_design)
        dup_cur = QPushButton("Mevcut Kartı Kopyala")
        dup_cur.clicked.connect(self._duplicate_current)
        rem = QPushButton("Kaldır")
        rem.clicked.connect(self._remove_design)
        for b in (add_file, dup_cur, rem):
            btns.addWidget(b)
        vbox.addLayout(btns)

        form = QFormLayout()
        self.multi_spacing = self._unit_spin(0.0, 20.0, 2.0)
        self.multi_rail = self._unit_spin(0.0, 20.0, 0.0)
        self.multi_method = QComboBox()
        self.multi_method.addItem("V-Cut (Çizgi kesim)", "vcut")
        self.multi_method.addItem("Mouse-Bites (Delikli koparma)", "mousebites")
        self.multi_preview = QLabel()
        self.multi_spacing.valueChanged.connect(self._update_multi_preview)
        self.multi_rail.valueChanged.connect(self._update_multi_preview)
        form.addRow("Kart arası boşluk", self.multi_spacing)
        form.addRow("Kenar rayı genişliği", self.multi_rail)
        form.addRow("Ayırma yöntemi", self.multi_method)
        form.addRow("Panel boyutu", self.multi_preview)
        vbox.addLayout(form)
        self._refresh_design_list()
        return tab

    def _refresh_design_list(self):
        self.design_list.clear()
        for label, b in self.designs:
            self.design_list.addItem(f"{label} ({format_length(b.width, self.unit)} × {format_length(b.height, self.unit)})")
        self._update_multi_preview()

    def _add_lcde_design(self):
        name, _ = QFileDialog.getOpenFileName(self, "Proje Seç", "", "Lucid EDA Projesi (*.lcde)")
        if not name:
            return
        try:
            proj = project_file.load(Path(name))
            if "pcb" not in proj.sections:
                raise ValueError("Seçilen projede kayıtlı bir PCB yok.")
            b = load_board(proj.sections["pcb"])
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "PCB Yüklenemedi", str(exc))
            return
        self.designs.append((Path(name).stem, b))
        self._refresh_design_list()

    def _duplicate_current(self):
        self.designs.append(("Mevcut Kart", self.board))
        self._refresh_design_list()

    def _remove_design(self):
        row = self.design_list.currentRow()
        if row >= 0 and len(self.designs) > 1:
            self.designs.pop(row)
            self._refresh_design_list()

    def _update_preview(self):
        c, r = self.cols.value(), self.rows.value()
        s = unit_to_mm(self.spacing.value(), self.unit)
        rail = unit_to_mm(self.rail.value(), self.unit)
        pw = c * self.board.width + (c - 1) * s
        ph = r * self.board.height + (r - 1) * s + 2.0 * rail
        self.preview.setText(f"{format_length(pw, self.unit)} × {format_length(ph, self.unit)} ({c * r} kart)")

    def _update_multi_preview(self):
        s = unit_to_mm(self.multi_spacing.value(), self.unit)
        rail = unit_to_mm(self.multi_rail.value(), self.unit)
        pw = sum(b.width for _, b in self.designs) + max(0, len(self.designs) - 1) * s
        ph = max((b.height for _, b in self.designs), default=0.0) + 2.0 * rail
        self.multi_preview.setText(f"{format_length(pw, self.unit)} × {format_length(ph, self.unit)} ({len(self.designs)} tasarım)")

    def _preview_in_pcb(self):
        self.preview_requested = True
        self.accept()

    def is_multi_design(self) -> bool:
        return self.tabs.currentIndex() == 1

    def spacing_mm(self) -> float:
        w = self.multi_spacing if self.is_multi_design() else self.spacing
        return round(unit_to_mm(w.value(), self.unit), 3)

    def rail_mm(self) -> float:
        w = self.multi_rail if self.is_multi_design() else self.rail
        return round(unit_to_mm(w.value(), self.unit), 3)

    def build_preview_board(self) -> Board:
        if self.is_multi_design():
            return panelize_multi_design(
                [b for _, b in self.designs],
                spacing=self.spacing_mm(),
                method=self.multi_method.currentData(),
                rail_width=self.rail_mm(),
            )
        return panelize_board(
            self.board, cols=self.cols.value(), rows=self.rows.value(),
            spacing=self.spacing_mm(), method=self.method.currentData(), rail_width=self.rail_mm(),
        )
