import plistlib
from pathlib import Path

from PySide6.QtCore import QMimeData, QStandardPaths, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDockWidget, QFileDialog, QHBoxLayout,
    QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import project
from .advanced_tools import AdvancedTools
from .outputs import BOM_COLUMNS, bom_rows, export
from .project import PRIMARY_SHEET, Project
from .recovery import Recovery
from .schematic import document, operations
from .schematic.demo import pwm_example
from .schematic.graphics import ComponentItem, JunctionItem, NoteItem
from .schematic.library import SYMBOLS
from .schematic.model import GRID, Endpoint, Schematic, snap
from .schematic.network import PATH_SEPARATOR, build_network, readable_path
from .schematic.packages import HC00_UNIT_KINDS
from .symbol_editor import SymbolEditor

CLIPBOARD_TYPE = "application/x-devreatolyesi-schematic"
PROJECT_FILTER = "Devre Atölyesi Projesi (*.devre)"
ISSUE_KEY_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class WorkspaceTools(AdvancedTools):
    def setup_workspace_tools(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        self.data_folder = Path(folder)
        self.schematic_clipboard = None
        self.symbol_library = self.data_folder / "KisiselSemboller.devre"
        self.custom_symbols = {}
        if self.symbol_library.is_file():
            try:
                self.custom_symbols.update(project.load(self.symbol_library).schematic.symbols)
            except (OSError, ValueError):
                self.statusBar().showMessage("Kişisel sembol kütüphanesi açılamadı.", 5000)
        self.recovery = Recovery(self.data_folder / "Kurtarma", self)
        self.inspector = QDockWidget("Şema inceleme", self)
        self.inspector.setObjectName("schematicInspector")
        self.inspector_tabs = QTabWidget()
        self.inspector.setWidget(self.inspector_tabs)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.inspector)
        self.inspector.hide()

        search_tab = QWidget()
        column = QVBoxLayout(search_tab)
        self.find_field = QLineEdit()
        self.find_field.setPlaceholderText("Bileşen, değer, pin veya net ara")
        self.find_field.textChanged.connect(self.update_find_list)
        column.addWidget(self.find_field)
        self.find_list = self.location_list()
        column.addWidget(self.find_list)
        self.find_field.returnPressed.connect(self.activate_first_result)
        self.inspector_tabs.addTab(search_tab, "Bul")
        self.net_list = self.location_list()
        self.inspector_tabs.addTab(self.net_list, "Net")
        issues_tab = QWidget()
        issues_layout = QVBoxLayout(issues_tab)
        self.issue_filter = QComboBox()
        self.issue_filter.setAccessibleName("Uyarı türü")
        self.issue_filter.addItem("Tüm uyarı türleri", "")
        for rule, name in project.ERC_RULES.items():
            self.issue_filter.addItem(name, rule)
        self.issue_filter.currentIndexChanged.connect(self.update_issues)
        issues_layout.addWidget(self.issue_filter)
        self.include_accepted_issues = QCheckBox("Kabul edilenleri göster")
        self.include_accepted_issues.toggled.connect(self.update_issues)
        issues_layout.addWidget(self.include_accepted_issues)
        self.issues_list = self.location_list()
        self.issues_list.currentItemChanged.connect(self.update_issue_buttons)
        issues_layout.addWidget(self.issues_list, 1)
        actions = QHBoxLayout()
        self.accept_issue_button = QPushButton("Gerekçeyle kabul et…")
        self.accept_issue_button.clicked.connect(self.accept_issue)
        actions.addWidget(self.accept_issue_button)
        self.restore_issue_button = QPushButton("Kabulü kaldır")
        self.restore_issue_button.clicked.connect(self.restore_issue)
        actions.addWidget(self.restore_issue_button)
        issues_layout.addLayout(actions)
        self.inspector_tabs.addTab(issues_tab, "Kontrol")
        self.inspector_tabs.currentChanged.connect(lambda _: self.refresh_issue_markers())
        self.inspector.visibilityChanged.connect(lambda _: self.refresh_issue_markers())
        self.update_issue_buttons()
        self.setup_advanced_tools()

    def location_list(self):
        listing = QListWidget()
        listing.itemClicked.connect(self.follow_location)
        listing.itemActivated.connect(self.follow_location)
        return listing

    def build_workspace_actions(self, file_menu, edit_menu):
        file_menu.addSeparator()
        file_menu.addAction("Şablon olarak kaydet…", self.save_template)
        file_menu.addAction("Şablondan yeni proje…", self.new_from_template)
        file_menu.addAction("Kurtarılan projeyi aç…", self.offer_recovery)
        file_menu.addAction("Malzeme listesi…", self.show_bom)
        outputs = file_menu.addMenu("Dışa aktar")
        for kind in ("PDF", "PNG", "CSV"):
            outputs.addAction(kind, lambda checked=False, fmt=kind: self.export_project(fmt))

        edit_menu.addSeparator()
        for label, callback in (
            ("Kopyala [Ctrl+C]", self.copy_selection), ("Yapıştır [Ctrl+V]", self.paste_selection),
            ("Çoğalt [Ctrl+D]", self.duplicate_selection),
            ("Yatay aynala", lambda: self.scene.mirror_selection("x")),
            ("Dikey aynala", lambda: self.scene.mirror_selection("y")),
        ):
            edit_menu.addAction(label, callback)
        arrange = edit_menu.addMenu("Hizala ve dağıt")
        arrange.addAction("Aynı sıraya hizala", lambda: self.scene.align_selection(1))
        arrange.addAction("Aynı sütuna hizala", lambda: self.scene.align_selection(0))
        arrange.addAction("Yatay eşit dağıt", lambda: self.scene.align_selection(0, True))
        arrange.addAction("Dikey eşit dağıt", lambda: self.scene.align_selection(1, True))

        schematic_menu = self.menuBar().addMenu("Şema")
        schematic_menu.addAction("Bileşen veya pin bul [Ctrl+F]", lambda: self.open_inspector(0))
        schematic_menu.addAction("Net listesi", lambda: self.open_inspector(1))
        schematic_menu.addAction("Şema kontrolü", lambda: self.open_inspector(2))
        schematic_menu.addSeparator()
        schematic_menu.addAction("Kullanılmayan pin [X]", lambda: self.activate_tool("no_connect"))
        schematic_menu.addAction("Şema notu [T]", lambda: self.activate_tool("note"))
        schematic_menu.addAction("Özel sembol çiz…", self.create_symbol)
        schematic_menu.addAction("Özel sembolü düzenle…", self.edit_symbol)
        schematic_menu.addAction("Projedeki sembolü kütüphaneye al…", self.collect_project_symbol)
        schematic_menu.addAction("Seçili bileşeni değiştir…", self.replace_component)
        blocks = schematic_menu.addMenu("Devre blokları")
        blocks.addAction("Seçimi blok olarak kaydet…", self.save_block)
        blocks.addAction("Dosyadan blok ekle…", self.insert_block)
        blocks.addAction("Arduino Uno buton girişi ekle", self.insert_button_block)
        pages = schematic_menu.addMenu("Sayfalar")
        pages.addAction("Yeni sayfa…", self.new_sheet)
        pages.addAction("Sayfayı yeniden adlandır…", self.rename_sheet)
        pages.addAction("Sayfayı sil…", self.remove_sheet)
        self.build_advanced_actions(file_menu, edit_menu, schematic_menu, pages)
        return [
            ("Ctrl+C", self.copy_selection), ("Ctrl+V", self.paste_selection), ("Ctrl+D", self.duplicate_selection),
            ("X", self.use_x_tool), ("U", lambda: self.activate_tool("no_connect")), ("T", lambda: self.activate_tool("note")),
            ("Ctrl+F", lambda: self.open_inspector(0)),
        ]

    def selected_fragment(self):
        items = self.scene.selectedItems()
        refs = {item.component.ref for item in items if isinstance(item, ComponentItem)}
        junctions = {item.endpoint.ref for item in items if isinstance(item, JunctionItem)}
        notes = {item.key for item in items if isinstance(item, NoteItem)}
        return operations.fragment(self.scene.schematic, refs, junctions, notes) if refs or notes or junctions else None

    def copy_selection(self):
        fragment = self.selected_fragment()
        if fragment is None:
            self.statusBar().showMessage("Kopyalamak için bileşen, not veya bağlantı noktası seç.", 3500)
            return
        mime = QMimeData()
        collection = self.make_block(fragment)
        payload = {
            "fragment": document.encode(fragment), "modules": collection.module_pages,
            "pages": {name: document.encode(page) for name, page in collection.sheets.items()},
        }
        mime.setData(CLIPBOARD_TYPE, plistlib.dumps(payload, fmt=plistlib.FMT_BINARY))
        QApplication.clipboard().setMimeData(mime)
        self.schematic_clipboard = mime
        self.statusBar().showMessage("Şema seçimi kopyalandı.", 3000)

    def release_clipboard(self):
        if self.schematic_clipboard is not None:
            clipboard = QApplication.clipboard()
            if clipboard.mimeData() is self.schematic_clipboard:
                clipboard.clear()
            self.schematic_clipboard = None

    def paste_selection(self):
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasFormat(CLIPBOARD_TYPE):
            return
        try:
            payload = plistlib.loads(bytes(mime.data(CLIPBOARD_TYPE)), fmt=plistlib.FMT_BINARY)
            if isinstance(payload, dict) and "fragment" in payload:
                block = Project(
                    document.decode(payload["fragment"]),
                    sheets={name: document.decode(sheet) for name, sheet in payload["pages"].items()},
                    module_pages=payload["modules"],
                )
            else:
                block = Project(document.decode(payload))
            self.insert_portable_block(block, PRIMARY_SHEET, "Yapıştırma")
        except (ValueError, AttributeError, KeyError, TypeError, plistlib.InvalidFileException) as error:
            QMessageBox.warning(self, "Şema yapıştırılamadı", str(error))

    def insert_centered_fragment(self, fragment, description):
        positions = [part.position for part in fragment.components.values()]
        positions.extend(fragment.junctions.values())
        positions.extend(note.position for note in fragment.notes.values())
        if not positions:
            return
        x, y = snap(*self.view.mapToScene(self.view.viewport().rect().center()).toTuple())
        anchor = min(position[0] for position in positions), min(position[1] for position in positions)
        self.insert_fragment(fragment, (x - anchor[0], y - anchor[1]), description)

    def duplicate_selection(self):
        fragment = self.selected_fragment()
        if fragment is not None:
            self.insert_fragment(fragment, (GRID * 2, GRID * 2), "Çoğaltma")

    def insert_fragment(self, fragment, offset, description):
        scene = self.scene
        refs, junctions, notes = operations.paste(scene.schematic, fragment, offset, scene.reserved_refs())
        scene.set_tool("select")
        scene.clearSelection()
        for ref in refs:
            scene.add_part(scene.schematic.components[ref]).setSelected(True)
        for key in notes:
            scene.add_note_item(key, scene.schematic.notes[key]).setSelected(True)
        scene.sync_wiring()
        for ref in junctions:
            scene.junction_items[ref].setSelected(True)
        scene.commit_edit(description)
        self.refresh_palette()

    def save_block(self):
        self.apply_value()
        fragment = self.selected_fragment()
        if fragment is None:
            self.statusBar().showMessage("Blok olarak kaydetmek için şemadan bir seçim yap.", 4000)
            return
        suggested = (self.path.parent if self.path else Path()) / "Devre bloğu.devre"
        path = self.choose_save("Seçimi blok olarak kaydet", suggested, ".devre", PROJECT_FILTER)
        if path:
            try:
                project.save(path, self.make_block(fragment))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Devre bloğu kaydedilemedi", str(error))

    def insert_block(self):
        directory = str(self.path.parent) if self.path else ""
        name, _ = QFileDialog.getOpenFileName(self, "Devre bloğu ekle", directory, PROJECT_FILTER)
        if not name:
            return
        try:
            block = project.load(Path(name))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Devre bloğu açılamadı", str(error))
            return
        page = PRIMARY_SHEET
        top_pages = [name for name in block.pages() if name not in block.module_pages.values()]
        if len(top_pages) > 1:
            page, ok = QInputDialog.getItem(self, "Devre bloğu ekle", "Eklenecek sayfa", top_pages, editable=False)
            if not ok:
                return
        try:
            self.insert_portable_block(block, page, "Devre bloğu ekleme")
        except ValueError as error:
            QMessageBox.warning(self, "Devre bloğu eklenemedi", str(error))

    def make_block(self, fragment):
        pages = self.live_pages()
        modules = {}
        included = {PRIMARY_SHEET: fragment}
        queue = [fragment]
        for sheet in queue:
            for component in sheet.components.values():
                source = component.options.source
                if source and source not in modules:
                    name = self.project.module_pages.get(source)
                    if name in pages:
                        modules[source] = name
                        included[name] = pages[name].copy()
                        queue.append(included[name])
        included.pop(PRIMARY_SHEET)
        return Project(fragment, sheets=included, module_pages=modules)

    def insert_portable_block(self, block, selected, description):
        fragment = block.pages()[selected]
        sources = block.pages()
        active = self.live_pages()
        additions = {}
        pending = set()
        finished = set()

        def visit(source):
            if not source or source in finished:
                return
            if source in pending:
                raise ValueError("Alt devre bağlantılarında döngü var.")
            pending.add(source)
            live_name = self.project.module_pages.get(source)
            if live_name == self.sheet_name:
                raise ValueError("Bir alt devre kendi içine eklenemez.")
            if live_name:
                sheet = active[live_name]
            else:
                name = block.module_pages.get(source)
                if name not in sources or not document.COMPONENT_UID.fullmatch(source):
                    raise ValueError("Bloktaki bir alt devrenin kaynak sayfası bulunamadı.")
                sheet = sources[name]
                additions[source] = name, sheet.copy()
            for component in sheet.components.values():
                visit(component.options.source)
            pending.remove(source)
            finished.add(source)

        for component in fragment.components.values():
            visit(component.options.source)
        imported = {}
        for source, (original, sheet) in additions.items():
            name = original[:70]
            index = 2
            while name in active or name in imported:
                name = f"{original[:70]} ({index})"
                index += 1
            imported[name] = sheet
            self.project.module_pages[source] = name
        if imported:
            reserved = {ref for scene in self.sheet_scenes.values() for ref in scene.retained_refs()}
            project.normalize_references(imported, reserved)
            for name, sheet in imported.items():
                self.add_sheet_scene(name, sheet)
            self.structure_dirty = True
            self.refresh_sheet_picker()
        self.insert_centered_fragment(fragment, description)

    def insert_button_block(self):
        example = pwm_example()
        refs = {ref for ref, part in example.components.items() if part.kind in {"uno", "button"}}
        ground_refs = {
            other for wire in example.wires for ref, other in ((wire.start.ref, wire.end.ref), (wire.end.ref, wire.start.ref))
            if ref in refs and example.components[other].kind == "ground"
        }
        self.insert_centered_fragment(operations.fragment(example, refs | ground_refs, set(), set()), "Arduino buton bloğu")

    def show_bom(self):
        self.apply_value()
        dialog = QDialog(self)
        dialog.setWindowTitle("Proje malzeme listesi")
        dialog.resize(870, 420)
        layout = QVBoxLayout(dialog)
        network = build_network(self.live_pages(), self.project.module_pages)
        rows = bom_rows(network.pages, self.project.active_variant)
        if self.project.active_variant:
            from PySide6.QtWidgets import QLabel
            layout.addWidget(QLabel(f"Montaj varyantı · {self.project.active_variant}"))
        table = QTableWidget(len(rows), len(BOM_COLUMNS))
        table.setHorizontalHeaderLabels(BOM_COLUMNS)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                table.setItem(row, column, QTableWidgetItem(str(value)))
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)
        csv_button = QPushButton("CSV olarak kaydet…")
        csv_button.clicked.connect(lambda: self.export_project("CSV"))
        layout.addWidget(csv_button)
        dialog.exec()

    def new_note(self, position):
        value, ok = QInputDialog.getMultiLineText(self, "Şema notu", "Not")
        self.scene.set_tool("select")
        if ok and value.strip():
            self.scene.write_note(position, value[:2000])

    def edit_note(self, key):
        note = self.scene.schematic.notes[key]
        value, ok = QInputDialog.getMultiLineText(self, "Şema notunu düzenle", "Not", note.text)
        if ok and value.strip():
            self.scene.write_note(note.position, value[:2000], key)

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

    def live_pages(self):
        return {name: scene.schematic for name, scene in self.sheet_scenes.items()}

    def net_members(self, name, endpoint):
        network, location = self.active_network(name)
        return network.at(location, endpoint)

    def highlighted_members(self, scene, endpoint):
        name = next((name for name, sheet in self.sheet_scenes.items() if scene is sheet), None)
        if name is None:
            return scene.schematic.net_at(endpoint)
        network, location = self.active_network(name)
        return {pin for path, pin in network.at(location, endpoint) if path == location}

    def open_inspector(self, tab):
        self.inspector_tabs.setCurrentIndex(tab)
        self.inspector.show()
        self.refresh_inspector()
        if tab == 0:
            self.find_field.setFocus()
            self.find_field.selectAll()

    def refresh_inspector(self):
        if self.inspector.isVisible():
            self.update_find_list()
            self.update_net_list()
            self.update_issues()

    def refresh_issue_markers(self):
        if self.inspector.isVisible() and self.inspector_tabs.currentIndex() == 2:
            self.update_issues()
        else:
            self.scene.set_issue_points(())

    def push_location(self, listing, label, page, endpoint, location=None):
        item = QListWidgetItem(label, listing)
        item.setData(Qt.ItemDataRole.UserRole, (page, endpoint.ref, endpoint.pin, location))
        return item

    def activate_first_result(self):
        if self.find_list.count():
            self.follow_location(self.find_list.currentItem() or self.find_list.item(0))

    def follow_location(self, item):
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        page, ref, pin, location = data
        self.navigate_to(page, Endpoint(ref, pin), location)

    def navigate_to(self, page, endpoint, location=None):
        if page not in self.sheet_scenes:
            return
        self.switch_sheet(page)
        self.hierarchy_location = location
        self.refresh_issue_markers()
        ref, pin = endpoint.ref, endpoint.pin
        scene = self.scene
        scene.set_tool("select")
        scene.clearSelection()
        if pin and ref in scene.parts and pin in scene.parts[ref].pins:
            endpoint = Endpoint(ref, pin)
            self.view.centerOn(*scene.schematic.position_of(endpoint))
            scene.inspect_net(endpoint)
        elif ref in scene.parts:
            part = scene.parts[ref]
            part.setSelected(True)
            self.view.centerOn(part)
        elif ref in scene.junction_items:
            self.view.centerOn(scene.junction_items[ref])
            scene.inspect_net(Endpoint(ref, ""))

    def update_find_list(self):
        query = self.find_field.text().strip().casefold()
        self.find_list.clear()
        if not query:
            return
        for page, sheet in self.live_pages().items():
            for component in sheet.components.values():
                symbol = sheet.symbol(component.kind)
                if query in f"{component.ref} {symbol.name} {component.value}".casefold():
                    self.push_location(self.find_list, f"{page} · {component.ref} · {component.value}", page, Endpoint(component.ref, ""))
                for pin in symbol.pins:
                    if query in f"{pin.key} {pin.label} {component.ref}.{pin.key}".casefold():
                        self.push_location(
                            self.find_list, f"{page} · {component.ref}.{pin.key} · {pin.label}", page, Endpoint(component.ref, pin.key),
                        )
        network = build_network(self.live_pages(), self.project.module_pages)
        for group in network.nets:
            direct = sorted((path, endpoint) for path, endpoint in group
                            if PATH_SEPARATOR not in path and endpoint.pin)
            if not direct:
                continue
            names = sorted({network.pages[path].network_name(endpoint) for path, endpoint in group
                            if endpoint.pin and network.pages[path].network_name(endpoint)})
            refs = sorted({f"{network.origins[path]} {endpoint.ref}.{endpoint.pin}"
                           for path, endpoint in group if endpoint.pin})
            haystack = " ".join((*names, *refs)).casefold()
            if query not in haystack:
                continue
            path, endpoint = direct[0]
            title = " / ".join(names) if names else "Adsız net"
            self.push_location(self.find_list, f"{title} · {len(group)} uç · {refs[0]}",
                               network.origins[path], endpoint, path)

    def update_net_list(self):
        self.net_list.clear()
        seed = self.scene.highlight_seed
        if seed is None:
            self.net_list.addItem("Net için şemadaki bir pine veya kabloya tıkla.")
            return
        network, location = self.active_network()
        for path, pin in sorted(network.at(location, seed)):
            if pin.pin:
                sheet = network.pages[path]
                label = sheet.pin(pin).label
                self.push_location(
                    self.net_list, f"{readable_path(path)} · {pin.ref}.{pin.pin} · {label or sheet.components[pin.ref].value}",
                    network.origins[path], pin, path,
                )

    def update_issues(self):
        selected = self.selected_issue_key()
        rule = self.issue_filter.currentData()
        accepted_count = 0
        self.issues_list.clear()
        pages = self.live_pages()
        network = build_network(pages, self.project.module_pages)
        points = []
        active_path = self.hierarchy_location or self.sheet_name
        show_points = self.inspector.isVisible() and self.inspector_tabs.currentIndex() == 2
        for issue in project.erc_issues(pages, network):
            if rule and issue.rule != rule:
                continue
            reason = self.project.erc_decisions.get(issue.key)
            if show_points and not reason and issue.rule in project.CANVAS_RULES and issue.page == active_path:
                points.append(network.pages[issue.page].position_of(issue.endpoint))
            if reason:
                accepted_count += 1
                if not self.include_accepted_issues.isChecked():
                    continue
            label = f"Kabul edildi · {issue.label}" if reason else issue.label
            item = self.push_location(self.issues_list, label, network.origins[issue.page], issue.endpoint, issue.page)
            item.setData(ISSUE_KEY_ROLE, issue.key)
            if reason:
                item.setToolTip(reason)
            if selected == issue.key:
                self.issues_list.setCurrentItem(item)
        if not self.issues_list.count():
            self.issues_list.addItem(
                f"{accepted_count} kabul edilen uyarı gizli." if accepted_count else "Bu filtrede uyarı bulunamadı."
            )
        self.update_issue_buttons()
        self.scene.set_issue_points(points)

    def selected_issue_key(self):
        item = self.issues_list.currentItem()
        return item.data(ISSUE_KEY_ROLE) if item is not None else None

    def update_issue_buttons(self):
        key = self.selected_issue_key()
        accepted = key is not None and key in self.project.erc_decisions
        self.accept_issue_button.setEnabled(key is not None)
        self.accept_issue_button.setText("Gerekçeyi düzenle…" if accepted else "Gerekçeyle kabul et…")
        self.restore_issue_button.setEnabled(accepted)

    def accept_issue(self):
        key = self.selected_issue_key()
        if key is None:
            return
        previous = self.project.erc_decisions.get(key, "")
        reason, ok = QInputDialog.getMultiLineText(self, "Şema uyarısını kabul et", "Gerekçe", previous)
        reason = reason.strip()
        if not ok or reason == previous:
            return
        if not 1 <= len(reason) <= 500:
            QMessageBox.warning(self, "Uyarı kabul edilmedi", "1 ile 500 karakter arasında bir gerekçe gir.")
            return
        self.project.erc_decisions[key] = reason
        self.structure_dirty = True
        self.refresh()

    def restore_issue(self):
        key = self.selected_issue_key()
        if key in self.project.erc_decisions:
            del self.project.erc_decisions[key]
            self.structure_dirty = True
            self.refresh()

    def sheet_title(self, title):
        name, ok = QInputDialog.getText(self, title, "Sayfa adı")
        name = name.strip()
        if not ok or not name:
            return None
        if name in self.sheet_scenes or len(name) > 80:
            QMessageBox.warning(self, title, "En fazla 80 karakterli ve benzersiz bir sayfa adı gir.")
            return None
        return name

    def new_sheet(self):
        name = self.sheet_title("Yeni sayfa")
        if name:
            self.add_sheet_scene(name, Schematic())
            self.structure_dirty = True
            self.refresh_sheet_picker()
            self.switch_sheet(name)

    def rename_sheet(self):
        if self.sheet_name == PRIMARY_SHEET:
            self.statusBar().showMessage("Ana şema adı sabit.", 3500)
            return
        name = self.sheet_title("Sayfayı yeniden adlandır")
        if name:
            old = self.sheet_name
            self.sheet_scenes = {name if key == old else key: scene for key, scene in self.sheet_scenes.items()}
            del self.project.sheets[old]
            self.project.page_order = [name if page == old else page for page in self.project.page_order]
            self.project.module_pages = {key: name if page == old else page for key, page in self.project.module_pages.items()}
            if old in self.project.bookmarks:
                self.project.bookmarks.remove(old)
                self.project.bookmarks.add(name)
            if old in self.project.layouts:
                self.project.layouts[name] = self.project.layouts.pop(old)
            self.sheet_name = name
            self.structure_dirty = True
            self.refresh_sheet_picker()
            self.refresh()

    def remove_sheet(self):
        old = self.sheet_name
        if old == PRIMARY_SHEET:
            self.statusBar().showMessage("Ana şema silinemez.", 3500)
            return
        module_id = next((key for key, name in self.project.module_pages.items() if name == old), None)
        if module_id and any(
            part.options.source == module_id for sheet in self.live_pages().values() for part in sheet.components.values()
        ):
            QMessageBox.warning(self, "Alt devre kullanılıyor", "Önce şemalardaki alt devre örneklerini kaldır.")
            return
        if QMessageBox.question(self, "Sayfayı sil", f"“{old}” sayfası silinsin mi?") != QMessageBox.StandardButton.Yes:
            return
        self.switch_sheet(PRIMARY_SHEET)
        scene = self.sheet_scenes.pop(old)
        scene.history.indexChanged.disconnect(self.refresh)
        self.undo_group.removeStack(scene.history)
        scene.deleteLater()
        del self.project.sheets[old]
        self.project.page_order = [page for page in self.project.page_order if page != old]
        self.project.bookmarks.discard(old)
        self.project.layouts.pop(old, None)
        if module_id:
            self.project.module_pages.pop(module_id)
        self.structure_dirty = True
        self.refresh_sheet_picker()
        self.refresh()

    def save_template(self):
        # A template is a normal project copy and can be shared as a single file.
        self.apply_value()
        self.scene.commit_edit("Taşıma")
        path = self.choose_save("Şablon olarak kaydet", Path(f"{self.title} şablonu.devre"), ".devre", PROJECT_FILTER)
        if path:
            try:
                project.save(path, self.project)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Şablon kaydedilemedi", str(error))

    def new_from_template(self):
        name, _ = QFileDialog.getOpenFileName(self, "Şablondan yeni proje", "", PROJECT_FILTER)
        if not name:
            return
        try:
            template = project.load(Path(name))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Şablon açılamadı", str(error))
            return
        if self.confirm_discard():
            self.install_project(template, "Adsız proje")

    def choose_save(self, caption, suggested, suffix, filter_text):
        name, _ = QFileDialog.getSaveFileName(self, caption, str(suggested), filter_text)
        if not name:
            return None
        path = Path(name)
        if path.suffix.lower() != suffix:
            path = path.with_name(path.name + suffix)
            if path.exists() and QMessageBox.question(
                self, "Dosyayı değiştir", f"“{path.name}” üzerine yazılsın mı?",
            ) != QMessageBox.StandardButton.Yes:
                return None
        return path

    def export_project(self, kind):
        self.apply_value()
        self.scene.set_tool("select")
        self.scene.commit_edit("Taşıma")
        suffix = "." + kind.lower()
        path = self.choose_save("Dışa aktar", Path(self.title + suffix), suffix, f"{kind} (*{suffix})")
        if path:
            try:
                ordered = {name: self.sheet_scenes[name] for name in self.project.pages()}
                export(kind, path, ordered, self.sheet_name, self.project, self.title)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Dışa aktarılamadı", str(error))

    def queue_recovery(self):
        if self.is_dirty():
            self.recovery.queue()
        else:
            self.recovery.clear()

    def clear_recovery(self):
        self.recovery.clear()

    def offer_recovery(self):
        self.recovery.offer()
