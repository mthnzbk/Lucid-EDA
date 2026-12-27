from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QScrollArea, QVBoxLayout, QWidget,
)

from .footprint_families import recommended_footprints
from .footprints import FOOTPRINTS


class FootprintDialog(QDialog):
    def __init__(self, parent, part, assigned, custom_footprints=None):
        super().__init__(parent)
        self.part = part
        self.library = FOOTPRINTS | (custom_footprints or {})
        self.assigned = assigned
        self.assignment = None
        self.mapping_drafts = {assigned[0]: assigned[1]} if assigned else {}
        self.active_key = ""
        self.setWindowTitle(f"PCB kılıfı · {part.ref} · {part.value}")
        self.resize(450, 520)
        layout = QVBoxLayout(self)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Kılıf ara…")
        layout.addWidget(self.search)

        self.family_only = QCheckBox("Bileşene uygun kılıfları öncelikle göster")
        self.family_only.setChecked(True)
        layout.addWidget(self.family_only)

        self.footprint = QComboBox()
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

        self._populate_footprints(initial_key=assigned[0] if assigned else "")
        self.search.textChanged.connect(lambda: self._populate_footprints(initial_key=self.footprint.currentData() or ""))
        self.family_only.toggled.connect(lambda: self._populate_footprints(initial_key=self.footprint.currentData() or ""))
        self.footprint.currentIndexChanged.connect(self.populate_pads)
        self.populate_pads()

    def _populate_footprints(self, initial_key=""):
        query = self.search.text().casefold().strip()
        default_key = self.part.default[0] if self.part.default else ""
        rec, others = recommended_footprints(
            getattr(self.part, "kind", ""), len(self.part.pins), self.library,
            ref=self.part.ref, default_key=default_key,
        )
        show_others = (not self.family_only.isChecked()) or bool(query) or (not rec)
        self.footprint.blockSignals(True)
        self.footprint.clear()
        self.footprint.addItem("Otomatik kılıf eşlemesi", "")
        added = set()
        for key in rec:
            fp = self.library[key]
            if query and query not in fp.name.casefold() and query not in key.casefold():
                continue
            self.footprint.addItem(f"★ {fp.name}", key)
            added.add(key)
        if show_others:
            for key in others:
                fp = self.library[key]
                if query and query not in fp.name.casefold() and query not in key.casefold():
                    continue
                self.footprint.addItem(fp.name, key)
                added.add(key)
        elif self.assigned and self.assigned[0] in self.library and self.assigned[0] not in added:
            self.footprint.addItem(self.library[self.assigned[0]].name, self.assigned[0])
        if initial_key:
            index = self.footprint.findData(initial_key)
            if index >= 0:
                self.footprint.setCurrentIndex(index)
        self.footprint.blockSignals(False)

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
