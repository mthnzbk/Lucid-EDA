import re
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QVBoxLayout,
)

from .hierarchy_tools import BUS_NAME, HierarchyTools
from . import project, reports
from .project import PRIMARY_SHEET
from .schematic.editor import SchematicScene, SchematicView
from .schematic.graphics import ComponentItem, PinItem
from .schematic.kicad_import import import_library
from .schematic.model import Component, Endpoint, PartOptions, snap
from .schematic.network import PATH_SEPARATOR, build_network, module_kind, module_symbol, readable_path
from .schematic.package_demo import hc00_example
from .schematic.packages import HC00_UNITS, HC00_UNIT_KINDS
from .simulation_dialog import SimulationDialog

BUS_NAME = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)\[(\d{1,4})\.\.(\d{1,4})\]")




class AdvancedTools(HierarchyTools):
    def setup_advanced_tools(self):
        self.hierarchy_location = None
        self.interface_refresh = QTimer(self)
        self.interface_refresh.setSingleShot(True)
        self.interface_refresh.timeout.connect(self.refresh_module_interfaces)
        if hasattr(self, "scene") and hasattr(self.scene, "hex_load_requested"):
            self.scene.hex_load_requested.connect(self.load_component_hex)

    def build_advanced_actions(self, file_menu, edit_menu, schematic_menu, pages):
        file_menu.addAction("Başka projeyle karşılaştır…", self.compare_project)
        file_menu.addAction("Şablondan yeni proje…", self.open_template_dialog)
        file_menu.addAction("Netlist olarak kaydet…", self.export_netlist)
        file_menu.addAction("SPICE netlist (.cir) olarak kaydet…", self.export_spice_netlist)
        file_menu.addAction("Sipariş BOM dışa aktar (LCSC / DigiKey / Mouser)…", self.export_supplier_bom)
        file_menu.addAction("Montaj varyantları…", self.manage_variants)
        edit_menu.addAction("Seçili bileşenleri topluca düzenle…", self.bulk_edit)
        edit_menu.addAction("Görünüm ve Kısayollar…", self.open_preferences_dialog)
        schematic_menu.addAction("Sayfa portunun karşı uçları…", self.jump_selected_port)
        schematic_menu.addAction("Seçili demetten hat çıkar…", self.add_bus_tap)
        schematic_menu.addAction("Çift op-amp ekle", self.add_dual_opamp)
        packages = schematic_menu.addMenu("74HC00 (çok birimli)")
        packages.addAction("Tüm birimleri ekle", self.add_hc00_package)
        packages.addAction("Yeni paketin birimini yerleştir…", self.choose_new_hc00_unit)
        packages.addAction("Mevcut paketin boş birimini yerleştir…", self.choose_existing_hc00_unit)
        packages.addSeparator()
        packages.addAction("Çok sayfalı örneği aç", self.open_hc00_example)
        schematic_menu.addAction("Seçili birimleri tek pakete bağla", self.group_units)
        schematic_menu.addAction("Test noktaları…", self.show_test_points)
        schematic_menu.addAction("Temel devre simülasyonu…", self.open_simulation)
        schematic_menu.addAction("KiCad kütüphanesi içe aktar…", self.import_kicad)
        pages.addSeparator()
        pages.addAction("Sayfaları sürükleyerek sırala…", self.reorder_pages)
        pages.addAction("Sayfa bul…", lambda: self.pick_page(False))
        pages.addAction("Bu sayfanın yer imini aç / kapat", self.toggle_bookmark)
        pages.addAction("Yer imine git…", lambda: self.pick_page(True))
        pages.addAction("Pafta ve revizyon ayarları…", self.page_layout)
        pages.addSeparator()
        pages.addAction("Bu sayfayı alt devre olarak tanımla", self.define_module)
        pages.addAction("Bağlı alt devre örneği ekle…", self.insert_module)

    def position_on_canvas(self):
        return snap(*self.view.mapToScene(self.view.viewport().rect().center()).toTuple())

    def use_x_tool(self):
        view = self.view
        pos = view.viewport().mapFromGlobal(QCursor.pos())
        if self.scene.tool in ("select", "no_connect") and view.viewport().rect().contains(pos):
            pin = next((item for item in self.scene.items(view.mapToScene(pos)) if isinstance(item, PinItem)), None)
            if pin is not None:
                self.scene.toggle_unused(pin.endpoint)
                return
        self.activate_tool("no_connect")

    def active_network(self, page=None):
        pages = self.live_pages()
        network = build_network(pages, self.project.module_pages)
        page = page or self.sheet_name
        if page in network.pages:
            return network, page
        location = self.hierarchy_location
        if network.origins.get(location) == page:
            return network, location
        return build_network(pages, self.project.module_pages, page), page

    def bulk_edit(self):
        self.apply_value()
        parts = [item.component for item in self.scene.selectedItems() if isinstance(item, ComponentItem)]
        if not parts:
            self.statusBar().showMessage("Toplu düzenleme için bileşenleri seç.", 3500)
            return
        choices = {"Değer": ("value", 120), "Tolerans": ("tolerance", 32), "Üretici parça kodu": ("part_number", 80)}
        label, ok = QInputDialog.getItem(self, "Toplu düzenleme", "Değiştirilecek alan", list(choices), editable=False)
        if not ok:
            return
        name, limit = choices[label]
        value, ok = QInputDialog.getText(self, "Toplu düzenleme", f"{label} ({len(parts)} seçili bileşen)")
        if not ok:
            return
        if len(value) > limit:
            QMessageBox.warning(self, "Alan çok uzun", f"Bu alanda en fazla {limit} karakter kullanılabilir.")
            return
        self.apply_bulk_value(parts, name, value.strip())

    def apply_bulk_value(self, parts, name, value):
        self.apply_value()
        scene = self.scene
        selected = {part.ref for part in parts}
        packages = {part.options.package for part in parts if part.options.package}
        for part in scene.schematic.components.values():
            if part.kind not in {"ground", "vcc", "power_flag", "bus", "bus_tap", "net_label", "sheet_port"} and not part.options.source:
                if part.ref in selected or part.options.package in packages:
                    setattr(part, name, value)
                    scene.parts[part.ref].update()
        self.update_properties()
        scene.commit_edit("Toplu bileşen düzenleme")


    def toggle_bookmark(self):
        self.project.bookmarks.symmetric_difference_update({self.sheet_name})
        self.structure_dirty = True
        self.refresh()
        self.statusBar().showMessage("Sayfa yer imi güncellendi.", 3500)

    def reorder_pages(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Sayfaları sırala")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Sayfaları listede sürükleyerek yeniden sırala."))
        listing = QListWidget()
        listing.addItems(list(self.project.pages()))
        listing.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        layout.addWidget(listing)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            self.project.page_order = [listing.item(row).text() for row in range(listing.count())]
            self.structure_dirty = True
            self.refresh_sheet_picker()
            self.refresh()

    def pick_page(self, bookmarked):
        pages = [name for name in self.project.pages() if not bookmarked or name in self.project.bookmarks]
        if not pages:
            self.statusBar().showMessage("Yer imi bulunamadı.", 3500)
            return
        name, ok = QInputDialog.getItem(self, "Sayfa bul", "Sayfa adı", pages, editable=True)
        if ok:
            exact = next((page for page in pages if page.casefold() == name.strip().casefold()), None)
            matches = [page for page in pages if name.casefold() in page.casefold()]
            if exact:
                self.switch_sheet(exact)
            elif len(matches) == 1:
                self.switch_sheet(matches[0])
            elif matches:
                match, confirmed = QInputDialog.getItem(self, "Eşleşen sayfalar", "Sayfa", matches, editable=False)
                if confirmed:
                    self.switch_sheet(match)
            else:
                self.statusBar().showMessage("Eşleşen sayfa bulunamadı.", 3500)

    def page_layout(self):
        sheet = self.sheet_name
        format_, orientation = self.project.layouts.get(sheet, ("A4", "landscape"))
        papers = ["A4", "A3", "A2", "Letter"]
        directions = {"Dikey": "portrait", "Yatay": "landscape"}
        titles = list(directions)
        dialog = QDialog(self)
        dialog.setWindowTitle("Pafta ve revizyon ayarları")
        form = QFormLayout(dialog)
        sizes, orientations = QComboBox(), QComboBox()
        sizes.addItems(papers)
        sizes.setCurrentText(format_)
        orientations.addItems(titles)
        orientations.setCurrentIndex(list(directions.values()).index(orientation))
        revision = QLineEdit(self.project.revision)
        revision.setMaxLength(80)
        form.addRow("Pafta", sizes)
        form.addRow("Yön", orientations)
        form.addRow("Proje revizyonu", revision)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            self.project.layouts[sheet] = sizes.currentText(), directions[orientations.currentText()]
            self.project.revision = revision.text().strip()
            self.structure_dirty = True
            self.refresh()

    def manage_variants(self):
        choices = ["Varsayılan montaj", *self.project.variants, "Yeni varyant…"]
        current = choices.index(self.project.active_variant) if self.project.active_variant else 0
        choice, ok = QInputDialog.getItem(self, "Montaj varyantı", "Malzeme listesi için etkin varyant", choices, current=current, editable=False)
        if not ok:
            return
        if choice == choices[-1]:
            name, ok = QInputDialog.getText(self, "Yeni montaj varyantı", "Varyant adı")
            name = name.strip()
            if not ok or not name:
                return
            if len(name) > 80 or name in choices:
                QMessageBox.warning(self, "Varyant eklenemedi", "Benzersiz ve en fazla 80 karakterli bir ad gir.")
                return
            self.project.variants.append(name)
            choice = name
        self.project.active_variant = "" if choice == choices[0] else choice
        self.structure_dirty = True
        self.refresh()

    def export_netlist(self):
        self.apply_value()
        path = self.choose_save("Netlist kaydet", Path(self.title + " netlist.csv"), ".csv", "CSV (*.csv)")
        if path is None:
            return
        try:
            network = build_network(self.live_pages(), self.project.module_pages)
            reports.export_netlist(path, network)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Netlist kaydedilemedi", str(error))

    def export_spice_netlist(self):
        from .schematic.spice_export import export_spice_netlist

        self.apply_value()
        path = self.choose_save("SPICE netlist kaydet", Path(self.title + ".cir"), ".cir", "SPICE Netlist (*.cir *.sp)")
        if path is None:
            return
        try:
            network = build_network(self.live_pages(), self.project.module_pages)
            path.write_text(export_spice_netlist(network, title=self.title, variant=self.project.active_variant), encoding="utf-8")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "SPICE netlist kaydedilemedi", str(error))

    def export_supplier_bom(self):
        from .outputs import write_supplier_bom_csv

        self.apply_value()
        path = self.choose_save("Sipariş BOM kaydet", Path(self.title + "-siparis-bom.csv"), ".csv", "CSV (*.csv)")
        if path is None:
            return
        try:
            pages = build_network(self.live_pages(), self.project.module_pages).pages
            fp_map = {p.ref: p.footprint.name for p in self.pcb.board.parts}
            write_supplier_bom_csv(path, pages, variant=self.project.active_variant, footprints=fp_map)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Sipariş BOM kaydedilemedi", str(error))

    def show_test_points(self):
        self.apply_value()
        dialog = QDialog(self)
        dialog.setWindowTitle("Test noktaları")
        dialog.resize(720, 350)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        layout.addWidget(listing)
        network = build_network(self.live_pages(), self.project.module_pages)
        for path, pin, net, expected, condition in reports.test_point_rows(network):
            row = QListWidgetItem(f"{readable_path(path)} · {pin.ref} · {net} · {expected or '—'} · {condition or '—'}", listing)
            row.setData(Qt.ItemDataRole.UserRole, (network.origins[path], pin.ref, pin.pin, path))
        if not listing.count():
            listing.addItem("Projede test noktası bulunamadı.")

        def open_point(item):
            if item.data(Qt.ItemDataRole.UserRole):
                self.follow_location(item)
                dialog.accept()

        listing.itemActivated.connect(open_point)
        listing.itemClicked.connect(open_point)
        dialog.exec()

    def open_simulation(self):
        self.apply_value()
        pages = self.live_pages()
        local = build_network(pages, self.project.module_pages, self.sheet_name)
        whole = build_network(pages, self.project.module_pages)
        SimulationDialog(self, local, self.project.active_variant, whole).exec()

    def compare_project(self):
        self.apply_value()
        name, _ = QFileDialog.getOpenFileName(self, "Karşılaştırılacak proje", "", "Lucid EDA Projesi (*.lcde)")
        if not name:
            return
        try:
            old = project.load(Path(name))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Proje karşılaştırılamadı", str(error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Proje karşılaştırması")
        dialog.resize(690, 380)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        layout.addWidget(listing)
        for diff in reports.compare(old.pages(), self.live_pages(), old.module_pages, self.project.module_pages):
            row = QListWidgetItem(f"{diff.status} · {diff.page} · {diff.ref}", listing)
            row.setData(Qt.ItemDataRole.UserRole, (diff.status, diff.page, diff.ref))
        if not listing.count():
            listing.addItem("Bileşen veya kablo farkı bulunamadı.")

        def locate(item):
            data = item.data(Qt.ItemDataRole.UserRole)
            if not data:
                return
            status, page, ref = data
            if status != "Silindi":
                self.navigate_to(page, Endpoint(ref, ""))
                dialog.accept()
                return
            preview = QDialog(dialog)
            preview.setWindowTitle(f"Önceki proje · {page} · {ref}")
            preview.resize(790, 520)
            canvas = SchematicScene(preview)
            canvas.set_schematic(old.pages()[page].copy())
            view = SchematicView(canvas)
            view.setInteractive(False)
            box = QVBoxLayout(preview)
            box.addWidget(view)
            canvas.parts[ref].setSelected(True)
            QTimer.singleShot(0, lambda: (view.show_all(), view.centerOn(canvas.parts[ref])))
            preview.exec()

        listing.itemActivated.connect(locate)
        listing.itemClicked.connect(locate)
        dialog.exec()

    def import_kicad(self):
        filename, _ = QFileDialog.getOpenFileName(self, "KiCad sembol kütüphanesi", "", "KiCad sembolleri (*.kicad_sym)")
        if not filename:
            return
        try:
            found, skipped = import_library(Path(filename).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, ValueError) as error:
            QMessageBox.warning(self, "Kütüphane açılamadı", str(error))
            return
        if not found:
            QMessageBox.warning(self, "Aktarılacak sembol bulunamadı", "\n".join(skipped[:8]))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("KiCad sembolü seç")
        dialog.resize(630, 520)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        layout.addWidget(listing)
        for name_, symbol in sorted(found.items()):
            item = QListWidgetItem(f"{name_} · {len(symbol.pins)} pin", listing)
            item.setData(Qt.ItemDataRole.UserRole, name_)
        listing.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        if skipped:
            label = QLabel(f"{len(skipped)} sembol okunamadı. Ayrıntılar için üzerine gel.")
            label.setToolTip("\n".join(skipped[:20]))
            layout.addWidget(label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if not dialog.exec():
            return
        selected = [found[item.data(Qt.ItemDataRole.UserRole)] for item in listing.selectedItems()]
        self.install_kicad_symbols(selected)

    def install_kicad_symbols(self, selected):
        existing = {symbol.name.casefold(): symbol for symbol in self.palette_symbols().values()}
        additions = {}
        for symbol in selected:
            previous = existing.get(symbol.name.casefold())
            if previous:
                old_pins = {pin.key for pin in previous.pins}
                new_pins = {pin.key for pin in symbol.pins}
                message = (
                    f"{symbol.name}\n"
                    f"Mevcut: {len(previous.pins)} pin, {len(previous.strokes)} çizgi\n"
                    f"KiCad: {len(symbol.pins)} pin, {len(symbol.strokes)} çizgi\n"
                    f"Yalnız KiCad: {', '.join(sorted(new_pins-old_pins)) or '—'}\n"
                    f"Yalnız mevcut: {', '.join(sorted(old_pins-new_pins)) or '—'}\n"
                    "KiCad tanımı ayrı bir kopya olarak eklensin mi?"
                )
                if QMessageBox.question(self, "Aynı isimli sembolleri karşılaştır", message) != QMessageBox.StandardButton.Yes:
                    continue
                base = symbol.name[:108]
                name, index = f"{base} (KiCad)", 2
                while name.casefold() in existing:
                    name = f"{base} (KiCad {index})"
                    index += 1
                symbol = replace(symbol, name=name)
            existing[symbol.name.casefold()] = symbol
            additions[f"user_{uuid4().hex[:24]}"] = symbol
        if additions and self.store_symbols(additions):
            self.statusBar().showMessage(f"{len(additions)} KiCad sembolü eklendi.", 4500)

    def load_component_hex(self, ref: str):
        from pathlib import Path
        from .schematic.context_menu import choose_and_read_hex
        part = self.scene.schematic.components.get(ref)
        if part is None:
            return
        picked = choose_and_read_hex(self, part.kind, part.options.firmware_path)
        if picked is None:
            return
        path_str, hex_text = picked
        self.scene.update_component_options(ref, replace(part.options, firmware_path=path_str, firmware_hex=hex_text), "HEX yazılımı yükle")
        self.refresh()
        self.statusBar().showMessage(f"{ref} için HEX yüklendi: {Path(path_str).name}", 5000)

    def clear_component_hex(self, ref: str):
        part = self.scene.schematic.components.get(ref)
        if part is None:
            return
        self.scene.update_component_options(ref, replace(part.options, firmware_path="", firmware_hex=""), "HEX yazılımını temizle")
        self.refresh()
        self.statusBar().showMessage(f"{ref} HEX yazılımı temizlendi.", 4000)

    def edit_component_fw_script(self, ref: str):
        part = self.scene.schematic.components.get(ref)
        if part is None:
            return
        existing = next(((k, n) for k, n in self.scene.schematic.notes.items() if n.text.strip().upper().startswith(f"FW {ref.upper()}")), None)
        default_text = existing[1].text if existing else f"FW {ref}\npinMode(2, INPUT_PULLUP);\nanalogWrite(5, 128);"
        text, ok = QInputDialog.getMultiLineText(self, f"FW Betiği — {ref}", "Simülasyon yazılımı:", default_text)
        if not ok or not text.strip():
            return
        if existing:
            self.scene.edit_note(existing[0], text)
        else:
            self.scene.add_note_at((part.position[0] + 120, part.position[1] - 40), text)
        self.refresh()
