from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .i18n import tr
from .pcb.connectivity import default_footprint
from .reports import named_net
from .schematic.graphics import ComponentItem, JunctionItem, WireItem
from .schematic.model import SCHEMATIC_MARKERS


class PropertiesPanel(QFrame):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setMinimumWidth(190)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Özellikler"))
        self.selection = QLabel("Bileşen seç")
        self.selection.setWordWrap(True)
        layout.addWidget(self.selection)

        self.component_box = QWidget()
        comp_layout = QVBoxLayout(self.component_box)
        comp_layout.setContentsMargins(0, 0, 0, 0)

        self.ref_field = QLineEdit()
        self.ref_field.setMaxLength(24)
        self.ref_field.setAccessibleName("Bileşen referansı")
        self.ref_field.editingFinished.connect(self.apply_fields)
        comp_layout.addWidget(QLabel("Referans"))
        comp_layout.addWidget(self.ref_field)

        self.value_label = QLabel("Değer")
        comp_layout.addWidget(self.value_label)
        self.value = QLineEdit()
        self.value.setMaxLength(120)
        self.value.setAccessibleName("Bileşen değeri")
        self.value.editingFinished.connect(self.apply_fields)
        self.value.returnPressed.connect(window.view.setFocus)
        comp_layout.addWidget(self.value)

        self.tolerance_field = QLineEdit()
        self.tolerance_field.setMaxLength(32)
        self.tolerance_field.setAccessibleName("Bileşen toleransı")
        self.tolerance_field.editingFinished.connect(self.apply_fields)
        comp_layout.addWidget(QLabel("Tolerans"))
        comp_layout.addWidget(self.tolerance_field)

        self.part_number_field = QLineEdit()
        self.part_number_field.setMaxLength(80)
        self.part_number_field.setAccessibleName("Üretici parça kodu")
        self.part_number_field.editingFinished.connect(self.apply_fields)
        comp_layout.addWidget(QLabel("Üretici kodu"))
        comp_layout.addWidget(self.part_number_field)

        actions = QHBoxLayout()
        for text, slot in (
            ("Döndür", lambda: window.scene.rotate_selection()),
            ("Yatay", lambda: window.scene.mirror_selection("x")),
            ("Dikey", lambda: window.scene.mirror_selection("y")),
        ):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
        comp_layout.addLayout(actions)

        self.footprint_summary = QLabel("")
        self.footprint_summary.setWordWrap(True)
        comp_layout.addWidget(self.footprint_summary)

        self.component_details = QPushButton("Bileşen özelliklerini düzenle…")
        self.component_details.clicked.connect(window.edit_component_fields)
        comp_layout.addWidget(self.component_details)
        self.footprint_details = QPushButton("PCB kılıfı ve pad eşlemesi…")
        self.footprint_details.clicked.connect(window.assign_footprint)
        comp_layout.addWidget(self.footprint_details)
        self.hex_btn = QPushButton("HEX Yazılımı Yükle…")
        self.hex_btn.clicked.connect(self._load_selected_hex)
        comp_layout.addWidget(self.hex_btn)
        self.hex_btn.hide()
        layout.addWidget(self.component_box)

        self.net_box = QWidget()
        net_layout = QVBoxLayout(self.net_box)
        net_layout.setContentsMargins(0, 0, 0, 0)
        self.net_details = QLabel("")
        self.net_details.setWordWrap(True)
        net_layout.addWidget(self.net_details)
        self.split_wire_btn = QPushButton("Net etiketine böl…")
        self.split_wire_btn.clicked.connect(self._split_selected_wire)
        net_layout.addWidget(self.split_wire_btn)
        layout.addWidget(self.net_box)
        self.net_box.hide()
        layout.addStretch()

    def _load_selected_hex(self):
        item = self.window.selected_component()
        if item is not None and hasattr(self.window, "load_component_hex"):
            self.window.load_component_hex(item.component.ref)

    def _split_selected_wire(self):
        wires = [item for item in self.window.scene.selectedItems() if isinstance(item, WireItem)]
        if len(wires) == 1:
            self.window.scene.split_wire_to_labels(wires[0].wire)

    def _footprint_text(self, component, symbol) -> str:
        key = component.options.package or component.uid
        assigned = self.window.project.footprints.get(key)
        if assigned:
            return tr(f"Kılıf: {assigned[0]}")
        default = default_footprint(component.kind, symbol)
        return tr(f"Kılıf (varsayılan): {default[0]}") if default else tr("Kılıf atanmadı")

    def refresh(self):
        scene = self.window.scene
        items = scene.selectedItems()
        comp_item = items[0] if len(items) == 1 and isinstance(items[0], ComponentItem) else None
        self.component_box.setVisible(comp_item is not None)
        if comp_item is not None:
            self.net_box.hide()
            c = comp_item.component
            self.selection.setText(f"{c.ref} · {comp_item.symbol.name}")
            self.ref_field.setText(c.ref)
            self.ref_field.setReadOnly(bool(c.options.package))
            self.value_label.setText("Değer / Voltaj (ör. 5V, 3.3V)" if c.kind == "vcc" else "Değer")
            self.value.setPlaceholderText("ör. 5V, 3.3V, 12V, -5V" if c.kind == "vcc" else "")
            self.value.setText(c.value)
            self.value.setReadOnly(c.kind == "ground" or bool(c.options.source))
            self.tolerance_field.setText(c.tolerance)
            self.part_number_field.setText(c.part_number)
            show_fp = c.kind not in SCHEMATIC_MARKERS and not c.options.source
            self.footprint_details.setVisible(show_fp)
            self.footprint_summary.setVisible(show_fp)
            if show_fp:
                self.footprint_summary.setText(self._footprint_text(c, comp_item.symbol))
            from .schematic.context_menu import is_programmable_chip
            from pathlib import Path
            prog = is_programmable_chip(c)
            self.hex_btn.setVisible(prog)
            if prog:
                fname = Path(c.options.firmware_path).name if c.options.firmware_path else ""
                self.hex_btn.setText(f"HEX Yazılımı Yükle… ({fname})" if fname else "HEX Yazılımı Yükle…")
            return

        endpoint = None
        wire_item = None
        if len(items) == 1 and isinstance(items[0], WireItem):
            wire_item = items[0]
            endpoint = wire_item.wire.start
        elif len(items) == 1 and isinstance(items[0], JunctionItem):
            endpoint = items[0].endpoint
        elif scene.highlight_seed is not None:
            endpoint = scene.highlight_seed

        if endpoint is not None:
            net = scene.schematic.net_at(endpoint)
            if net:
                pins = sorted(f"{ep.ref}.{ep.pin}" for ep in net if ep.pin)
                net_name = self.window.resolved_net_name(scene, endpoint)
                preview = ", ".join(pins[:10])
                if len(pins) > 10:
                    preview += f" … +{len(pins) - 10} pin"
                self.selection.setText(f"Net: {net_name}")
                self.net_details.setText(f"{len(pins)} bağlı pin\n{preview or 'Bağlı pin yok'}")
                self.split_wire_btn.setVisible(wire_item is not None)
                self.net_box.show()
                return

        self.net_box.hide()
        self.selection.setText(tr("Bileşen seç"))
        self.value.clear()

    def apply_fields(self):
        item = self.window.selected_component()
        if item is None:
            return
        c = item.component
        new_ref = self.ref_field.text().strip() or c.ref
        new_val = c.value if self.value.isReadOnly() else self.value.text()
        new_tol = self.tolerance_field.text().strip()
        new_pn = self.part_number_field.text().strip()
        if (new_ref, new_val, new_tol, new_pn) == (c.ref, c.value, c.tolerance, c.part_number):
            return
        try:
            self.window.scene.edit_component(c.ref, new_ref, new_val, new_tol, new_pn)
        except ValueError as error:
            QMessageBox.warning(self.window, "Referans değiştirilemedi", str(error))
            self.ref_field.setText(c.ref)
