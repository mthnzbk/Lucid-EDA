from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QListWidget, QMessageBox, QVBoxLayout

from . import project
from .project import Project
from .schematic import operations
from .schematic.graphics import ComponentItem
from .schematic.library import SYMBOLS
from .schematic.model import Endpoint, Schematic
from .schematic.packages import HC00_UNIT_KINDS
from .symbol_editor import SymbolEditor

class SymbolToolsMixin:
    def create_symbol(self):
        dialog = SymbolEditor(self)
        if dialog.exec():
            key, symbol = dialog.result_symbol
            if self.store_symbol(key, symbol):
                self.activate_tool("place", key)

    def edit_symbol(self):
        self.apply_value()
        symbols = self.custom_symbols.copy()
        for sheet in self.live_pages().values():
            symbols.update(sheet.symbols)
        symbols.update(self.scene.schematic.symbols)
        if not symbols:
            self.statusBar().showMessage("Düzenlenebilecek özel sembol bulunamadı.", 3500)
            return
        options = {f"{symbol.name} · {key}": key for key, symbol in symbols.items()}
        item = self.selected_component()
        initial = list(options.values()).index(item.component.kind) if item and item.component.kind in symbols else 0
        name, ok = QInputDialog.getItem(
            self, "Özel sembolü düzenle", "Sembol", list(options), current=initial, editable=False,
        )
        if not ok:
            return
        key = options[name]
        dialog = SymbolEditor(self, key, symbols[key])
        if dialog.exec():
            self.apply_symbol_update(*dialog.result_symbol)

    def apply_symbol_update(self, key, symbol):
        affected = [
            (page, scene) for page, scene in self.sheet_scenes.items()
            if key in scene.schematic.symbols and scene.schematic.symbols[key] != symbol
        ]
        if not affected and self.custom_symbols.get(key) == symbol:
            return True
        changes = [
            (page, pin, removed)
            for page, scene in affected
            for pin, removed in operations.connected_symbol_changes(scene.schematic, key, symbol)
        ]
        if changes:
            box = QMessageBox(self)
            box.setWindowTitle("Sembol değişikliklerini incele")
            box.setText(f"{len(changes)} bağlı pin etkilenecek. Sembol güncellensin mi?")
            rows = [
                f"{page} · {pin.ref}.{pin.pin} · {'Bağlantı kaldırılır' if removed else 'Bağlantı korunur'}"
                for page, pin, removed in changes
            ]
            box.setInformativeText("\n".join(rows[:6]))
            if len(rows) > 6:
                box.setDetailedText("\n".join(rows))
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(QMessageBox.StandardButton.Cancel)
            if box.exec() != QMessageBox.StandardButton.Yes:
                return False
        if not self.store_symbol(key, symbol):
            return False
        for _, scene in affected:
            selected = {item.component.ref for item in scene.selectedItems() if isinstance(item, ComponentItem)}
            operations.update_symbol(scene.schematic, key, symbol)
            scene.draw_schematic(scene.schematic)
            for ref in selected:
                scene.parts[ref].setSelected(True)
            scene.commit_edit("Özel sembolü güncelleme")
        self.refresh_palette()
        return True

    def collect_project_symbol(self):
        symbols = self.scene.schematic.symbols
        if not symbols:
            self.statusBar().showMessage("Bu sayfada özel sembol bulunamadı.", 4000)
            return
        options = {f"{symbol.name} · {key}": key for key, symbol in symbols.items()}
        name, ok = QInputDialog.getItem(self, "Sembolü kütüphaneye al", "Sembol", list(options), editable=False)
        if ok:
            key = options[name]
            self.store_symbol(key, symbols[key])

    def store_symbol(self, key, symbol):
        return self.store_symbols({key: symbol})

    def store_symbols(self, additions):
        symbols = self.custom_symbols | additions
        try:
            self.data_folder.mkdir(parents=True, exist_ok=True)
            project.save(self.symbol_library, Project(Schematic(symbols=symbols)))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Sembol kaydedilemedi", str(error))
            return False
        self.custom_symbols.update(symbols)
        self.refresh_palette()
        return True

    def replace_component(self):
        item = self.selected_component()
        if item is None:
            self.statusBar().showMessage("Değiştirmek için tek bir bileşen seç.", 4000)
            return
        component = item.component
        if component.kind in HC00_UNIT_KINDS:
            self.statusBar().showMessage("Bu sembol 74HC00 paketinin fiziksel pinlerine bağlı.", 4500)
            return
        library = self.palette_symbols()
        choices = {f"{symbol.name} · {key}": key for key, symbol in library.items() if key != component.kind}
        name, ok = QInputDialog.getItem(self, "Bileşeni değiştir", "Yeni sembol", list(choices), editable=False)
        if not ok:
            return
        kind = choices[name]
        pin_keys = {pin.key for pin in library[kind].pins}
        scene = self.scene
        schematic = scene.schematic
        unmatched = operations.unmatched_pins(schematic, component.ref, pin_keys)
        if unmatched and QMessageBox.question(
            self, "Pinler eşleşmiyor", f"Şu pinlerin kabloları kaldırılacak. Devam edilsin mi?\n{', '.join(sorted(unmatched))}",
        ) != QMessageBox.StandardButton.Yes:
            return
        bad = {Endpoint(component.ref, pin) for pin in unmatched}
        schematic.remove(set(), {wire for wire in schematic.wires if wire.endpoints & bad})
        schematic.no_connect = {
            pin for pin in schematic.no_connect if pin.ref != component.ref or pin.pin in pin_keys
        }
        if kind not in SYMBOLS:
            schematic.symbols[kind] = library[kind]
        component.kind, component.value = kind, library[kind].value
        scene.draw_schematic(schematic)
        scene.parts[component.ref].setSelected(True)
        scene.commit_edit("Bileşen değiştirme")


