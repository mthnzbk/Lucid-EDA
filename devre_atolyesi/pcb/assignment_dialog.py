from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from .footprints import FOOTPRINTS


class FootprintDialog(QDialog):
    def __init__(self, parent, part, assigned, custom_footprints=None):
        super().__init__(parent)
        self.part = part
        self.library = FOOTPRINTS | (custom_footprints or {})
        self.assignment = None
        self.mapping_drafts = {assigned[0]: assigned[1]} if assigned else {}
        self.active_key = ""
        self.setWindowTitle(f"PCB kılıfı · {part.ref} · {part.value}")
        self.resize(450, 490)
        layout = QVBoxLayout(self)
        self.footprint = QComboBox()
        self.footprint.addItem("Otomatik kılıf eşlemesi", "")
        for key, footprint in self.library.items():
            if len(footprint.pads) >= len(part.pins):
                self.footprint.addItem(footprint.name, key)
        layout.addWidget(self.footprint)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        rows = QWidget()
        scroll.setWidget(rows)
        form = QFormLayout(rows)
        self.pins = {}
        for key, label in part.pins.items():
            combo = QComboBox()
            self.pins[key] = combo
            form.addRow(key if label in (key, "") else f"{key} · {label}", combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if assigned:
            index = self.footprint.findData(assigned[0])
            if index >= 0:
                self.footprint.setCurrentIndex(index)
        self.footprint.currentIndexChanged.connect(self.populate_pads)
        self.populate_pads()

    def populate_pads(self):
        if self.active_key:
            self.mapping_drafts[self.active_key] = {pin: combo.currentData() for pin, combo in self.pins.items()}
        key = self.footprint.currentData()
        self.active_key = key
        default = self.part.default
        effective = key or (default[0] if default else "")
        if key in self.mapping_drafts:
            mapping = self.mapping_drafts[key]
        elif default and default[0] == effective:
            mapping = default[1]
        else:
            mapping = {pin: pin for pin in self.pins}
        available = [pad.number for pad in self.library[effective].pads] if effective else []
        for pin, combo in self.pins.items():
            combo.clear()
            combo.addItem("Pad seçin", "")
            for pad in available:
                combo.addItem(pad, pad)
            combo.setCurrentIndex(max(0, combo.findData(mapping.get(pin, ""))))
            combo.setEnabled(bool(key))
        self.status.setText(self.library[effective].name if effective else "Bu bileşenin varsayılan PCB kılıfı yok.")

    def accept(self):
        footprint = self.footprint.currentData()
        if footprint:
            mapping = {key: combo.currentData() for key, combo in self.pins.items()}
            if "" in mapping.values() or len(set(mapping.values())) != len(mapping):
                QMessageBox.warning(self, "Eşleştirme eksik", "Her pin için farklı bir pad seçin.")
                return
            self.assignment = footprint, mapping
        super().accept()
