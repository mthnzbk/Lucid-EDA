from dataclasses import replace

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QMessageBox

from .schematic.document import PART_NUMBER_LIMIT, REF, TOLERANCE_LIMIT
from .schematic.model import Component, SCHEMATIC_MARKERS


class ComponentFields(QDialog):
    def __init__(self, parent, component: Component, occupied: set[str], variants=()):
        super().__init__(parent)
        self.setWindowTitle(f"Bileşen özellikleri · {component.ref}")
        self.occupied = {ref.casefold() for ref in occupied}
        self.component = component
        form = QFormLayout(self)
        self.reference = self.add_field(form, "Referans", component.ref, 32)
        self.reference.setReadOnly(bool(component.options.package))
        self.value = self.add_field(form, "Değer", component.value, 120)
        self.value.setReadOnly(component.kind == "ground" or bool(component.options.source))
        self.tolerance = self.part_number = None
        self.alternatives = self.expected = self.condition = self.scope = self.direction = None
        self.variant_boxes = {}
        if component.kind not in SCHEMATIC_MARKERS and not component.options.source:
            self.tolerance = self.add_field(form, "Tolerans", component.tolerance, TOLERANCE_LIMIT)
            self.part_number = self.add_field(form, "Üretici parça kodu", component.part_number, PART_NUMBER_LIMIT)
            self.alternatives = self.add_field(form, "Muadiller (virgülle)", ", ".join(component.options.alternatives), 600)
            for variant in variants:
                box = QCheckBox(f"{variant} varyantında takılmaz")
                box.setChecked(variant in component.options.exclusions)
                form.addRow(box)
                self.variant_boxes[variant] = box
        if component.kind == "test_point":
            self.expected = self.add_field(form, "Beklenen gerilim", component.options.expected, 120)
            self.condition = self.add_field(form, "Ölçüm koşulu", component.options.condition, 240)
        if component.kind in {"net_label", "sheet_port", "bus", "bus_tap"}:
            self.scope = QComboBox()
            self.scope.addItem("Proje genelinde", "global")
            self.scope.addItem("Bu sayfada / blok örneğinde", "local")
            self.scope.setCurrentIndex(self.scope.findData(component.options.scope))
            form.addRow("Net kapsamı", self.scope)
        if component.kind == "sheet_port":
            self.direction = QComboBox()
            for key, name in (("input", "Giriş"), ("output", "Çıkış"), ("bidirectional", "Çift yönlü")):
                self.direction.addItem(name, key)
            self.direction.setCurrentIndex(self.direction.findData(component.options.direction))
            form.addRow("Port yönü", self.direction)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def add_field(self, form, label: str, value: str, limit: int) -> QLineEdit:
        field = QLineEdit()
        field.setMaxLength(limit)
        field.setText(value)
        form.addRow(label, field)
        return field

    def accept(self):
        ref = self.reference.text().strip()
        if not REF.fullmatch(ref):
            QMessageBox.warning(self, self.windowTitle(), "Referansta harf, rakam, #, kısa çizgi veya alt çizgi kullan.")
            return
        if ref.casefold() in self.occupied and ref != self.component.ref:
            QMessageBox.warning(self, self.windowTitle(), f"Bu referans projede zaten kullanılıyor · {ref}")
            return
        options = self.component.options
        alternatives = options.alternatives
        if self.alternatives is not None:
            alternatives = tuple(dict.fromkeys(value.strip() for value in self.alternatives.text().split(",") if value.strip()))
            if any(len(value) > PART_NUMBER_LIMIT for value in alternatives):
                QMessageBox.warning(self, self.windowTitle(), "Her muadil kodu en fazla 80 karakter olabilir.")
                return
        exclusions = (set(options.exclusions) - self.variant_boxes.keys()) | {key for key, box in self.variant_boxes.items() if box.isChecked()}
        options = replace(
            options, alternatives=alternatives, exclusions=tuple(sorted(exclusions)),
            scope=self.scope.currentData() if self.scope is not None else options.scope,
            direction=self.direction.currentData() if self.direction is not None else options.direction,
            expected=self.expected.text().strip() if self.expected is not None else options.expected,
            condition=self.condition.text().strip() if self.condition is not None else options.condition,
        )
        self.result_fields = (
            ref,
            self.value.text(),
            self.tolerance.text().strip() if self.tolerance is not None else self.component.tolerance,
            self.part_number.text().strip() if self.part_number is not None else self.component.part_number,
            options,
        )
        super().accept()
