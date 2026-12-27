from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLineEdit, QSpinBox, QVBoxLayout,
)

from .footprint_editor import FootprintPreview
from .footprints import header
from .model import validate_footprint
from .smd_footprints import qfn, smd_chip, soic, tqfp


class FootprintWizardDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SMD / Kılıf Sihirbazı")
        self.resize(620, 440)
        self.result_footprint = None

        layout = QVBoxLayout(self)
        split = QHBoxLayout()
        form = QFormLayout()

        self.kind = QComboBox()
        for label, key in (
            ("SMD Chip (2 pad)", "chip"),
            ("SOIC", "soic"),
            ("QFN / VQFN", "qfn"),
            ("TQFP", "tqfp"),
            ("Pin Header (1×N)", "header"),
        ):
            self.kind.addItem(label, key)

        self.name_edit = QLineEdit("Özel Kılıf")
        self.pin_count = QSpinBox()
        self.pin_count.setRange(2, 128)
        self.pin_count.setValue(8)
        self.pitch = self._spin(0.3, 10.0, 1.27, 0.05)
        self.span = self._spin(0.5, 40.0, 5.4, 0.1)
        self.body_w = self._spin(0.4, 40.0, 3.9, 0.1)
        self.body_h = self._spin(0.4, 40.0, 4.9, 0.1)
        self.pad_w = self._spin(0.15, 10.0, 1.5, 0.05)
        self.pad_h = self._spin(0.15, 10.0, 0.6, 0.05)
        self.ep = self._spin(0.0, 20.0, 0.0, 0.1)

        for label, w in (
            ("Kılıf türü", self.kind),
            ("Kılıf adı", self.name_edit),
            ("Pin sayısı", self.pin_count),
            ("Adım (pitch)", self.pitch),
            ("Pad aralığı (span)", self.span),
            ("Gövde eni", self.body_w),
            ("Gövde boyu", self.body_h),
            ("Pad eni / uzunluğu", self.pad_w),
            ("Pad yüksekliği / genişliği", self.pad_h),
            ("Termal pad (EP)", self.ep),
        ):
            form.addRow(label, w)
        split.addLayout(form, 1)

        self.preview = FootprintPreview()
        self.preview.setMinimumSize(260, 260)
        split.addWidget(self.preview, 1)
        layout.addLayout(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.kind.currentIndexChanged.connect(self._apply_defaults)
        for w in (self.name_edit, self.pin_count, self.pitch, self.span, self.body_w, self.body_h, self.pad_w, self.pad_h, self.ep):
            if hasattr(w, "valueChanged"):
                w.valueChanged.connect(self.refresh)
            elif hasattr(w, "textChanged"):
                w.textChanged.connect(self.refresh)
        self._apply_defaults()

    @staticmethod
    def _spin(low, high, val, step):
        box = QDoubleSpinBox()
        box.setDecimals(2)
        box.setRange(low, high)
        box.setSingleStep(step)
        box.setValue(val)
        box.setSuffix(" mm")
        return box

    def _apply_defaults(self):
        k = self.kind.currentData()
        if k == "chip":
            self.pin_count.setValue(2)
            self.pitch.setValue(2.0)
            self.body_w.setValue(2.0)
            self.body_h.setValue(1.25)
            self.pad_w.setValue(1.0)
            self.pad_h.setValue(1.3)
            self.name_edit.setText("SMD 0805 Özel")
        elif k == "soic":
            self.pin_count.setValue(8)
            self.pitch.setValue(1.27)
            self.span.setValue(5.4)
            self.body_w.setValue(3.9)
            self.body_h.setValue(4.9)
            self.pad_w.setValue(1.5)
            self.pad_h.setValue(0.6)
            self.name_edit.setText("SOIC-8 Özel")
        elif k == "qfn":
            self.pin_count.setValue(32)
            self.pitch.setValue(0.5)
            self.body_w.setValue(5.0)
            self.pad_w.setValue(0.65)
            self.pad_h.setValue(0.25)
            self.ep.setValue(3.0)
            self.name_edit.setText("QFN-32 Özel")
        elif k == "tqfp":
            self.pin_count.setValue(32)
            self.pitch.setValue(0.8)
            self.body_w.setValue(7.0)
            self.pad_w.setValue(1.2)
            self.pad_h.setValue(0.45)
            self.name_edit.setText("TQFP-32 Özel")
        else:
            self.pin_count.setValue(6)
            self.pitch.setValue(2.54)
            self.name_edit.setText("Pin Başlığı 1×6")
        self.refresh()

    def build_footprint(self):
        k = self.kind.currentData()
        name = self.name_edit.text().strip() or "Özel Kılıf"
        n = self.pin_count.value()
        if k == "chip":
            return smd_chip(name, self.pitch.value(), self.pad_w.value(), self.pad_h.value(),
                            self.body_w.value(), self.body_h.value())
        if k == "soic":
            n = max(4, n - (n % 2))
            fp = soic(n, self.span.value(), self.body_w.value(), self.body_h.value(), self.pad_w.value(), self.pad_h.value())
            return type(fp)(name, fp.pads, fp.width, fp.height, fp.body_height)
        if k == "qfn":
            n = max(8, n - (n % 4))
            return qfn(name, n, self.pitch.value(), self.body_w.value(), self.ep.value(), self.pad_w.value(), self.pad_h.value())
        if k == "tqfp":
            n = max(8, n - (n % 4))
            fp = tqfp(n, self.pitch.value(), self.body_w.value(), self.pad_w.value(), self.pad_h.value())
            return type(fp)(name, fp.pads, fp.width, fp.height, fp.body_height)
        fp = header(1, max(1, n), self.pitch.value())
        return type(fp)(name, fp.pads, fp.width, fp.height, fp.body_height)

    def refresh(self):
        fp = self.build_footprint()
        self.result_footprint = fp
        self.preview.set_footprint(fp)

    def accept(self):
        fp = self.build_footprint()
        validate_footprint(fp)
        self.result_footprint = fp
        super().accept()
