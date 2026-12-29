from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QMessageBox, QVBoxLayout,
)

from .model import PadSpec, pad_dimensions, validate_footprint


def update_part_pad(board, part_id: str, pad_number: str, new_pad: PadSpec, *, apply_all: bool = False):
    part = next((p for p in board.parts if p.id == part_id), None)
    if part is None:
        return None
    pads = []
    for pad in part.footprint.pads:
        if pad.number == pad_number:
            pads.append(new_pad)
        elif apply_all:
            pads.append(replace(
                pad,
                diameter=new_pad.diameter,
                drill=new_pad.drill,
                layers=new_pad.layers,
                shape=new_pad.shape,
                width=new_pad.width,
                height=new_pad.height,
                angle=new_pad.angle,
                radius=new_pad.radius,
            ))
        else:
            pads.append(pad)
    updated_fp = replace(part.footprint, pads=tuple(pads))
    validate_footprint(updated_fp)
    parts = tuple(replace(p, footprint=updated_fp) if p.id == part_id else p for p in board.parts)
    return replace(board, parts=parts)


class PadEditDialog(QDialog):
    def __init__(self, parent, part, pad_number: str | None = None):
        super().__init__(parent)
        self.part = part
        self.setWindowTitle(f"Pad Düzenle — {part.ref}")
        self.resize(360, 340)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.pad_picker = QComboBox()
        for pad in part.footprint.pads:
            self.pad_picker.addItem(f"Pad {pad.number}", pad.number)
        if pad_number is not None:
            idx = self.pad_picker.findData(pad_number)
            if idx >= 0:
                self.pad_picker.setCurrentIndex(idx)

        self.shape = QComboBox()
        for label, key in (
            ("Dikdörtgen", "rect"),
            ("Kare", "square"),
            ("Daire", "circle"),
            ("Altıgen", "hexagon"),
            ("Oval", "oval"),
            ("Yuvarlatılmış", "roundrect"),
        ):
            self.shape.addItem(label, key)

        self.layer_combo = QComboBox()
        self.layer_combo.addItem("Üst (F.Cu)", ("F.Cu",))
        self.layer_combo.addItem("Alt (B.Cu)", ("B.Cu",))
        self.layer_combo.addItem("Delikli (F.Cu + B.Cu)", ("F.Cu", "B.Cu"))

        self.width = self._spin(0.1, 20.0, 1.0, 0.05)
        self.height = self._spin(0.1, 20.0, 1.0, 0.05)
        self.drill = self._spin(0.0, 15.0, 0.0, 0.05)
        self.angle = self._spin(0.0, 270.0, 0.0, 90.0, suffix="°")
        self.radius = self._spin(0.0, 5.0, 0.0, 0.05)
        self.apply_all = QCheckBox("Bu parçanın tüm padlerine uygula")

        for title, w in (
            ("Pad seçimi", self.pad_picker),
            ("Biçim", self.shape),
            ("Katman", self.layer_combo),
            ("Genişlik", self.width),
            ("Yükseklik", self.height),
            ("Delik çapı (0 = SMD)", self.drill),
            ("Açı", self.angle),
            ("Köşe yarıçapı", self.radius),
        ):
            form.addRow(title, w)
        layout.addLayout(form)
        layout.addWidget(self.apply_all)
        layout.addWidget(QLabel("Not: Delik çapı > 0 ise katman otomatik olarak F.Cu + B.Cu olur."))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.pad_picker.currentIndexChanged.connect(self._load_pad)
        self._load_pad()

    @staticmethod
    def _spin(low, high, val, step, suffix=" mm"):
        box = QDoubleSpinBox()
        box.setDecimals(2)
        box.setRange(low, high)
        box.setSingleStep(step)
        box.setValue(val)
        box.setSuffix(suffix)
        return box

    def _load_pad(self):
        num = self.pad_picker.currentData()
        pad = next((p for p in self.part.footprint.pads if p.number == num), None)
        if pad is None:
            return
        w, h = pad_dimensions(pad)
        self.shape.setCurrentIndex(max(0, self.shape.findData(pad.shape)))
        self.width.setValue(w)
        self.height.setValue(h)
        self.drill.setValue(pad.drill)
        self.angle.setValue(pad.angle)
        self.radius.setValue(pad.radius)
        if pad.drill > 0:
            self.layer_combo.setCurrentIndex(2)
        elif pad.layers == ("B.Cu",):
            self.layer_combo.setCurrentIndex(1)
        else:
            self.layer_combo.setCurrentIndex(0)

    def build_pad(self) -> PadSpec:
        num = self.pad_picker.currentData()
        orig = next(p for p in self.part.footprint.pads if p.number == num)
        shape = self.shape.currentData()
        w = self.width.value()
        h = w if shape in {"circle", "square", "hexagon"} else self.height.value()
        drill = self.drill.value()
        layers = ("F.Cu", "B.Cu") if drill > 0 else self.layer_combo.currentData()
        if len(layers) == 2 and drill == 0:
            layers = ("F.Cu",)
        radius = min(w, h) / 4 if shape == "roundrect" and self.radius.value() <= 0 else (self.radius.value() if shape == "roundrect" else 0.0)
        return replace(
            orig,
            diameter=round(min(w, h), 3),
            drill=round(drill, 3),
            layers=layers,
            shape=shape,
            width=round(w, 3),
            height=round(h, 3),
            angle=int(round(self.angle.value())) % 360,
            radius=round(radius, 3),
        )

    def _accept(self):
        try:
            pad = self.build_pad()
            test_fp = replace(self.part.footprint, pads=tuple(pad if p.number == pad.number else p for p in self.part.footprint.pads))
            validate_footprint(test_fp)
        except ValueError as err:
            QMessageBox.warning(self, "Geçersiz pad", str(err))
            return
        self.accept()


def run_pad_edit_dialog(editor, part=None, pad=None):
    target = part or editor.selected_part
    if target is None or not target.footprint.pads:
        return
    dlg = PadEditDialog(editor, target, pad.number if pad else None)
    if dlg.exec():
        updated = update_part_pad(editor.board, target.id, dlg.pad_picker.currentData(),
                                  dlg.build_pad(), apply_all=dlg.apply_all.isChecked())
        if updated is not None:
            editor.commit(updated, f"{target.ref} padlerini düzenle")
