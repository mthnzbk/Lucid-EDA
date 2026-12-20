import re
from dataclasses import replace
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QMessageBox

from . import reports
from .project import PRIMARY_SHEET
from .schematic.graphics import ComponentItem
from .schematic.model import Component, Endpoint, PartOptions, snap
from .schematic.network import PATH_SEPARATOR, build_network, module_kind, module_symbol, readable_path
from .schematic.package_demo import hc00_example
from .schematic.packages import HC00_UNITS, HC00_UNIT_KINDS

BUS_NAME = re.compile(r'([A-Za-z_][A-Za-z_0-9]*)\[(\d{1,4})\.\.(\d{1,4})\]')


class HierarchyTools:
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

