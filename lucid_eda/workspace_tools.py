import plistlib
from pathlib import Path

from PySide6.QtCore import QMimeData, QStandardPaths, Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDockWidget, QFileDialog, QHBoxLayout,
    QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import project
from .advanced_tools import AdvancedTools
from .inspector_tools import InspectorTools
from .symbol_tools import SymbolToolsMixin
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

CLIPBOARD_TYPE = "application/x-lucideda-schematic"
PROJECT_FILTER = "Lucid EDA Projesi (*.lcde)"
ISSUE_KEY_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class WorkspaceTools(InspectorTools, SymbolToolsMixin, AdvancedTools):
    def setup_workspace_tools(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        self.data_folder = Path(folder)
        self.schematic_clipboard = None
        self.symbol_library = self.data_folder / "KisiselSemboller.lcde"
        self.custom_symbols = {}
        if self.symbol_library.is_file():
            try:
                self.custom_symbols.update(project.load(self.symbol_library).schematic.symbols)
            except (OSError, ValueError):
                self.statusBar().showMessage("Kişisel sembol kütüphanesi açılamadı.", 5000)
        self.recovery = Recovery(self.data_folder / "Kurtarma", self)
        self.setup_inspector()
        self.setup_advanced_tools()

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
        schematic_menu.addAction("Hızlı bileşen ekle… [A]", self.open_quick_add)
        schematic_menu.addAction("Referansları otomatik numaralandır…", self.run_annotate)
        self.dc_op_action = schematic_menu.addAction("DC çalışma noktası etiketleri", self.toggle_dc_op_badges)
        self.dc_op_action.setCheckable(True)
        view_menu = schematic_menu.addMenu("Görünüm")
        grid_group = QActionGroup(view_menu)
        for style, title in (("dots", "Izgara: Nokta"), ("lines", "Izgara: Çizgi"), ("none", "Izgara: Gizli")):
            act = view_menu.addAction(title, lambda _checked=False, s=style: self.set_grid_style(s))
            act.setCheckable(True)
            act.setChecked(style == self.grid_style)
            grid_group.addAction(act)
        view_menu.addSeparator()
        bridges = view_menu.addAction("Kablo kesişim köprüleri", self.toggle_wire_bridges)
        bridges.setCheckable(True)
        bridges.setChecked(self.show_wire_bridges)
        labels = view_menu.addAction("Kablo üzerinde net adları", self.toggle_wire_labels)
        labels.setCheckable(True)
        labels.setChecked(self.show_wire_labels)
        frame = view_menu.addAction("Pafta çerçevesi ve başlık bloğu", self.toggle_title_block)
        frame.setCheckable(True)
        frame.setChecked(self.show_title_block)
        self.build_view_language_unit_menus(view_menu)
        schematic_menu.addSeparator()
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
        suggested = (self.path.parent if self.path else Path()) / "Devre bloğu.lcde"
        path = self.choose_save("Seçimi blok olarak kaydet", suggested, ".lcde", PROJECT_FILTER)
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
        path = self.choose_save("Şablon olarak kaydet", Path(f"{self.title} şablonu.lcde"), ".lcde", PROJECT_FILTER)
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

    def toggle_dc_op_badges(self, checked):
        if not checked:
            for scene in self.sheet_scenes.values():
                scene.op_badges = []
                scene.update()
            return
        from .schematic.sim_analysis import dc_operating_point
        try:
            network = build_network(self.live_pages(), self.project.module_pages, self.sheet_name)
            _, badges = dc_operating_point(network, self.project.active_variant)
        except (ArithmeticError, ValueError) as error:
            self.dc_op_action.setChecked(False)
            QMessageBox.warning(self, "DC çalışma noktası", str(error))
            return
        for path, scene in self.sheet_scenes.items():
            matched = next((items for p, items in badges.items() if p == (path,) or p == () and path == self.sheet_name), [])
            scene.op_badges = matched
            scene.update()
