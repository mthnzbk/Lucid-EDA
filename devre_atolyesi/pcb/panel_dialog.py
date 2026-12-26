from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QSpinBox, QVBoxLayout,
)


class ManufacturerPackDialog(QDialog):
    def __init__(self, parent, board):
        super().__init__(parent)
        self.board = board
        self.setWindowTitle("Panelize ve Üretici Paketi (JLCPCB / PCBWay)")
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.vendor = QComboBox()
        self.vendor.addItem("JLCPCB (Gerber + BOM + CPL)", "jlcpcb")
        self.vendor.addItem("PCBWay (Gerber + BOM + CPL)", "pcbway")

        self.cols = QSpinBox()
        self.cols.setRange(1, 6)
        self.cols.setValue(1)
        self.rows = QSpinBox()
        self.rows.setRange(1, 6)
        self.rows.setValue(1)
        self.spacing = QDoubleSpinBox()
        self.spacing.setRange(0.0, 20.0)
        self.spacing.setValue(2.0)
        self.spacing.setSuffix(" mm")

        self.method = QComboBox()
        self.method.addItem("V-Cut (Çizgi kesim)", "vcut")
        self.method.addItem("Mouse-Bites (Delikli koparma)", "mousebites")

        self.preview = QLabel()
        for w in (self.cols, self.rows, self.spacing):
            w.valueChanged.connect(self._update_preview)
        self._update_preview()

        form.addRow("Üretici formatı", self.vendor)
        form.addRow("Panel sütun (X)", self.cols)
        form.addRow("Panel satır (Y)", self.rows)
        form.addRow("Kart arası boşluk", self.spacing)
        form.addRow("Ayırma yöntemi", self.method)
        form.addRow("Panel boyutu", self.preview)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("ZIP Oluştur…")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_preview(self):
        c, r, s = self.cols.value(), self.rows.value(), self.spacing.value()
        pw = c * self.board.width + (c - 1) * s
        ph = r * self.board.height + (r - 1) * s
        self.preview.setText(f"{pw:.1f} × {ph:.1f} mm ({c * r} kart)")
