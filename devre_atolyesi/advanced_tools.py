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


class AdvancedTools:
    def setup_advanced_tools(self):
        self.hierarchy_location = None
        self.interface_refresh = QTimer(self)
        self.interface_refresh.setSingleShot(True)
        self.interface_refresh.timeout.connect(self.refresh_module_interfaces)

    def build_advanced_actions(self, file_menu, edit_menu, schematic_menu, pages):
        file_menu.addAction("Başka projeyle karşılaştır…", self.compare_project)
        file_menu.addAction("Netlist olarak kaydet…", self.export_netlist)
        file_menu.addAction("Montaj varyantları…", self.manage_variants)
        edit_menu.addAction("Seçili bileşenleri topluca düzenle…", self.bulk_edit)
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

    def add_dual_opamp(self):
        scene = self.scene
        sheet = scene.schematic
        reserved = scene.reserved_refs()
        names = {ref.casefold() for ref in sheet.components.keys() | reserved}
        base = sheet.next_ref("U", reserved)
        while {f"{base}a".casefold(), f"{base}b".casefold()} & names:
            reserved.add(base)
            base = sheet.next_ref("U", reserved)
        package = uuid4().hex
        x, y = self.position_on_canvas()
        scene.set_tool("select")
        scene.clearSelection()
        for suffix, offset in (("a", -80), ("b", 80)):
            part = sheet.place(f"opamp_{suffix}", (x + offset, y), reserved)
            sheet.rename_component(part.ref, f"{base}{suffix.upper()}")
            part.options = PartOptions(package=package, package_ref=base, unit=suffix.upper())
            scene.add_part(part).setSelected(True)
        scene.commit_edit("Çift op-amp ekleme")

    def hc00_packages(self):
        groups = {}
        for name, scene in self.sheet_scenes.items():
            for part in scene.schematic.components.values():
                if part.kind in HC00_UNIT_KINDS and part.options.package:
                    groups.setdefault(part.options.package, []).append((name, part))
        return groups

    def open_hc00_example(self):
        if self.confirm_discard():
            self.install_project(hc00_example(), "74HC00 · İki sayfalı mantık devresi")

    def new_hc00_package_options(self):
        occupied = {ref for scene in self.sheet_scenes.values() for ref in scene.retained_refs()}
        folded = {name.casefold() for name in occupied}
        ref = self.scene.schematic.next_ref("U", occupied)
        while any(f"{ref}{letter}".casefold() in folded for letter in HC00_UNITS):
            occupied.add(ref)
            ref = self.scene.schematic.next_ref("U", occupied)
        return PartOptions(package=uuid4().hex, package_ref=ref)

    def hc00_part(self, letter, options, position, previous=None):
        part = Component(f"{options.package_ref}{letter}", HC00_UNITS[letter], "74HC00", position,
                         options=replace(options, unit=letter))
        if previous is not None:
            part.value, part.part_number, part.tolerance = previous.value, previous.part_number, previous.tolerance
        return part

    def add_hc00_package(self):
        self.apply_value()
        scene = self.scene
        scene.set_tool("select")
        scene.clearSelection()
        options = self.new_hc00_package_options()
        x, y = self.position_on_canvas()
        positions = ((-80, -56), (80, -56), (-80, 56), (80, 56), (0, 168))
        for letter, (dx, dy) in zip(HC00_UNITS, positions):
            part = self.hc00_part(letter, options, snap(x + dx, y + dy))
            scene.schematic.components[part.ref] = part
            scene.add_part(part).setSelected(True)
        scene.commit_edit("74HC00 paketi ekleme")

    def choose_new_hc00_unit(self):
        options = {f"{letter} · {'VCC ve GND' if letter == 'E' else 'NAND'}": letter for letter in HC00_UNITS}
        choice, ok = QInputDialog.getItem(self, "Yeni 74HC00 paketi", "İlk birim", list(options), editable=False)
        if ok:
            self.start_hc00_unit(options[choice])

    def available_hc00_units(self):
        occupied = {ref.casefold() for scene in self.sheet_scenes.values() for ref in scene.retained_refs()}
        module_pages = set(self.project.module_pages.values())
        available = {}
        for package, members in self.hc00_packages().items():
            if any(page != self.sheet_name and (page in module_pages or self.sheet_name in module_pages) for page, _ in members):
                continue
            used = {part.options.unit for _, part in members}
            ref = members[0][1].options.package_ref
            for letter in HC00_UNITS:
                if letter not in used and f"{ref}{letter}".casefold() not in occupied:
                    available[package, letter] = members[0][1]
        return available

    def choose_existing_hc00_unit(self):
        choices = {
            f"{part.options.package_ref}{letter} · {'VCC ve GND' if letter == 'E' else 'NAND'}": (package, letter)
            for (package, letter), part in self.available_hc00_units().items()
        }
        if not choices:
            self.statusBar().showMessage("Bu sayfaya yerleştirilebilecek boş 74HC00 birimi bulunamadı.", 4500)
            return
        choice, ok = QInputDialog.getItem(self, "74HC00 birimi yerleştir", "Paket ve birim", sorted(choices), editable=False)
        if ok:
            package, letter = choices[choice]
            self.start_hc00_unit(letter, package)

    def start_hc00_unit(self, letter, package=None):
        self.apply_value()
        if package is None:
            options, previous = self.new_hc00_package_options(), None
        else:
            previous = self.available_hc00_units().get((package, letter))
            if previous is None:
                self.statusBar().showMessage("Seçili 74HC00 birimi bu sayfaya yerleştirilemiyor.", 4500)
                return
            options = previous.options
        part = self.hc00_part(letter, options, (0, 0), previous)
        self.scene.set_tool("place", part.kind, package_part=part)
        self.view.setFocus()

    def group_units(self):
        scene = self.scene
        sheet = scene.schematic
        parts = sorted(
            (item.component for item in scene.selectedItems() if isinstance(item, ComponentItem)),
            key=lambda part: part.ref,
        )
        if not 2 <= len(parts) <= 26 or any(part.options.package or part.options.source or part.ref.startswith("#") for part in parts):
            self.statusBar().showMessage("Henüz pakete bağlı olmayan 2 ile 26 bileşen seç.", 4500)
            return
        reserved = scene.reserved_refs()
        all_refs = {ref.casefold() for ref in sheet.components.keys() | reserved}
        prefix = sheet.symbol(parts[0].kind).prefix
        base = sheet.next_ref(prefix, reserved)
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[:len(parts)]
        while {(base + letter).casefold() for letter in letters} & all_refs:
            reserved.add(base)
            base = sheet.next_ref(prefix, reserved)
        package = uuid4().hex
        current = parts[0]
        for part, letter in zip(parts, letters):
            sheet.rename_component(part.ref, base + letter)
            part.options = replace(
                part.options, package=package, package_ref=base, unit=letter,
                alternatives=current.options.alternatives, exclusions=current.options.exclusions,
            )
            part.value, part.tolerance, part.part_number = current.value, current.tolerance, current.part_number
        scene.draw_schematic(sheet)
        for part in parts:
            scene.parts[part.ref].setSelected(True)
        scene.commit_edit("Bileşen birimlerini paketleme")

    def add_bus_tap(self):
        item = self.selected_component()
        if not item or item.component.kind != "bus":
            self.statusBar().showMessage("Önce bir sinyal demeti seç.", 3500)
            return
        bus = item.component
        match = BUS_NAME.fullmatch(bus.value.strip())
        if not match:
            QMessageBox.warning(self, "Geçersiz demet", "D[0..7] biçiminde bir demet adı gir.")
            return
        name, start, stop = match.groups()
        first, last = int(start), int(stop)
        if abs(last - first) > 511:
            QMessageBox.warning(self, "Geçersiz demet", "Bir demette en fazla 512 hat kullan.")
            return
        step = 1 if last >= first else -1
        lanes = [f"{name}{number}" for number in range(first, last + step, step)]
        lane, ok = QInputDialog.getItem(self, "Demetten hat çıkar", "Hat", lanes, editable=False)
        if ok:
            x, y = bus.position
            if len(lanes) <= 8:
                offset = -48 + lanes.index(lane) * 16
            else:
                offset = snap((lanes.index(lane) + 1) * 112 / (len(lanes) + 1) - 48, 0)[0]
            scene = self.scene
            tap = scene.schematic.place("bus_tap", (x + offset, y), scene.reserved_refs())
            tap.value = lane
            tap.options = replace(tap.options, scope=bus.options.scope)
            scene.clearSelection()
            scene.add_part(tap).setSelected(True)
            scene.commit_edit("Demetten hat çıkarma")

    def define_module(self):
        name = self.sheet_name
        if name == PRIMARY_SHEET:
            self.statusBar().showMessage("Alt devre için ayrı bir sayfa seç.", 4000)
            return
        if name in self.project.module_pages.values():
            self.statusBar().showMessage("Bu sayfa zaten alt devre olarak tanımlı.", 4000)
            return
        if any(name in {page for page, _ in members} and any(page != name for page, _ in members)
               for members in self.hc00_packages().values()):
            self.statusBar().showMessage("Alt devre için 74HC00 paketinin tüm birimleri aynı sayfada olmalı.", 5000)
            return
        if QMessageBox.question(
            self, "Alt devre tanımla", "Bu sayfa, yerleştirdiğin alt devre örnekleri üzerinden projeye katılacak. Etiketleri ve portları yerel kapsama alınacak. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.project.module_pages[uuid4().hex] = name
        for part in self.scene.schematic.components.values():
            if part.kind in {"net_label", "sheet_port", "bus", "bus_tap"}:
                part.options = replace(part.options, scope="local")
                self.scene.parts[part.ref].update()
        self.scene.commit_edit("Alt devre etiketlerini yerel yapma")
        self.structure_dirty = True
        self.refresh()

    def insert_module(self):
        sources = {name: source for source, name in self.project.module_pages.items()}
        if not sources:
            self.statusBar().showMessage("Önce bir sayfayı alt devre olarak tanımla.", 4000)
            return
        name, ok = QInputDialog.getItem(self, "Alt devre ekle", "Kaynak sayfa", list(sources), editable=False)
        if not ok:
            return
        source = sources[name]
        pending = [name]
        visited = set()
        pages = self.live_pages()
        while pending:
            page = pending.pop()
            if page == self.sheet_name:
                QMessageBox.warning(self, "Alt devre eklenemedi", "Bu bağlantı döngü oluşturur.")
                return
            if page not in visited:
                visited.add(page)
                pending.extend(
                    self.project.module_pages[part.options.source] for part in pages[page].components.values()
                    if part.options.source in self.project.module_pages
                )
        symbol = module_symbol(name, pages[name])
        if not symbol.pins:
            QMessageBox.warning(self, "Alt devre eklenemedi", "Kaynak sayfaya en az bir Sayfa portu ekle.")
            return
        scene = self.scene
        kind = module_kind(source)
        scene.schematic.symbols[kind] = module_symbol(name, pages[name], scene.schematic.symbols.get(kind))
        part = scene.schematic.place(kind, self.position_on_canvas(), scene.reserved_refs())
        part.options = replace(part.options, source=source)
        scene.clearSelection()
        scene.add_part(part).setSelected(True)
        scene.commit_edit("Alt devre örneği ekleme")
        self.refresh_palette()

    def refresh_module_interfaces(self):
        pages = self.live_pages()
        for scene in self.sheet_scenes.values():
            changed = False
            for part in scene.schematic.components.values():
                name = self.project.module_pages.get(part.options.source)
                if name is None:
                    continue
                old = scene.schematic.symbols[part.kind]
                current = module_symbol(name, pages[name], old)
                if current != old:
                    scene.schematic.symbols[part.kind] = current
                    if part.kind in scene.committed.symbols:
                        scene.committed.symbols[part.kind] = current
                    changed = True
                if part.value != name:
                    part.value = name
                    if part.ref in scene.committed.components:
                        scene.committed.components[part.ref].value = name
                    changed = True
            if changed:
                selected = {item.component.ref for item in scene.selectedItems() if isinstance(item, ComponentItem)}
                scene.draw_schematic(scene.schematic)
                for ref in selected:
                    scene.parts[ref].setSelected(True)
                if self.scene is scene:
                    self.refresh_palette()

    def open_component_location(self, ref):
        part = self.scene.schematic.components[ref]
        if part.kind == "bus":
            self.add_bus_tap()
        elif part.kind == "sheet_port":
            self.jump_port(part)
        elif part.options.source in self.project.module_pages:
            _, location = self.active_network()
            self.switch_sheet(self.project.module_pages[part.options.source])
            self.hierarchy_location = f"{location}{PATH_SEPARATOR}{part.ref}"

    def jump_selected_port(self):
        item = self.selected_component()
        if item and item.component.kind == "sheet_port":
            self.jump_port(item.component)

    def jump_port(self, part):
        network, location = self.active_network()
        ports = {
            f"{readable_path(path)} · {pin.ref}": (network.origins[path], pin, path)
            for path, pin in network.at(location, Endpoint(part.ref, "1"))
            if path != location and pin.pin and (
                network.pages[path].components[pin.ref].kind == "sheet_port"
                or network.pages[path].components[pin.ref].options.source
            )
        }
        if not ports:
            self.statusBar().showMessage("Bu port için başka sayfada bağlı bir uç bulunamadı.", 4000)
        elif len(ports) == 1:
            self.navigate_to(*next(iter(ports.values())))
        else:
            label, ok = QInputDialog.getItem(self, "Bağlı portlar", "Hedef", list(ports), editable=False)
            if ok:
                self.navigate_to(*ports[label])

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
        name, _ = QFileDialog.getOpenFileName(self, "Karşılaştırılacak proje", "", "Devre Atölyesi Projesi (*.devre)")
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
