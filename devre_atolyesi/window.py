from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut, QUndoGroup
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QSplitter, QTabWidget, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import project as project_file
from .component_fields import ComponentFields
from .pcb.assignment_dialog import FootprintDialog
from .pcb.connectivity import board_from_schematic, physical_parts, resolve_footprint, schematic_changes
from .pcb.editor import PcbEditor
from .pcb.example import dense_pcb_example, hc00_pcb_example, sensor_pcb_example, uno_pcb_example
from .pcb.fabrication import write_fabrication
from .pcb.footprint_editor import FootprintLibraryDialog
from .pcb.footprint_library import footprints_bytes, load_footprints
from .pcb.model import Board, board_bytes, load_board
from .preview3d.view import BoardPreview
from .project import PRIMARY_SHEET, Project
from .schematic.demo import EXAMPLES, pwm_example
from .schematic.editor import SchematicScene, SchematicView
from .schematic.graphics import ComponentItem
from .schematic.library import POWERED_GATE_KINDS, SYMBOLS
from .schematic.model import SCHEMATIC_MARKERS
from .schematic.network import build_network
from .schematic.packages import HC00_UNIT_KINDS
from .workspace_tools import WorkspaceTools


class MainWindow(QMainWindow, WorkspaceTools):
    def __init__(self):
        super().__init__()
        self.resize(1920, 1080)
        self.setMinimumSize(1270, 768)
        self.path: Path | None = None
        self.title = ""
        self.sheet_name = PRIMARY_SHEET
        self.sheet_scenes: dict[str, SchematicScene] = {}
        self.structure_dirty = False
        self.undo_group = QUndoGroup(self)
        self.scene = SchematicScene(self)
        self.view = SchematicView(self.scene)
        self.pcb = PcbEditor(self)
        self.preview3d = BoardPreview()
        self.pcb_error = ""
        self.footprints_error = ""
        self.custom_footprints = {}
        self.undo_group.addStack(self.pcb.history)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.tabs.addTab(self.schematic_tab(), "Devre Tasarımı")
        self.tabs.addTab(self.pcb, "Baskı Devre")
        self.tabs.addTab(self.preview3d, "3B Görünüm")
        self.counts = QLabel()
        self.statusBar().addPermanentWidget(self.counts)
        self.setup_workspace_tools()
        self.build_actions()
        self.pcb.board_changed.connect(self.pcb_changed)
        self.pcb.part_selected.connect(lambda part: self.preview3d.select_part(part.id if part else None))
        self.preview3d.preview_changed.connect(self.preview_changed)
        self.pcb.sync_requested.connect(self.sync_pcb)
        self.pcb.export_requested.connect(self.export_pcb)
        self.pcb.history.indexChanged.connect(self.refresh)
        self.tabs.currentChanged.connect(self.switch_design_tab)
        self.install_project(Project(pwm_example()), "Uno R3 · PWM LED örneği")

    def schematic_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)

        controls = QFrame()
        row = QHBoxLayout(controls)
        row.setContentsMargins(11, 8, 11, 8)
        self.buttons = {}
        for key, caption, callback, checkable in (
            ("select", "Seç", lambda: self.activate_tool("select"), True),
            ("wire", "Kablo [W]", lambda: self.activate_tool("wire"), True),
            ("net", "Net [N]", lambda: self.activate_tool("net"), True),
            ("pcb_probe", "PCB'de bul", lambda: self.activate_tool("pcb_probe"), True),
            ("rotate", "Döndür [R]", lambda: self.scene.rotate_selection(), False),
            ("fit", "Sığdır [F]", self.view.show_all, False),
        ):
            button = QPushButton(caption)
            button.setCheckable(checkable)
            button.clicked.connect(callback)
            self.buttons[key] = button
            row.addWidget(button)
        self.sheet_picker = QComboBox()
        self.sheet_picker.setAccessibleName("Şema sayfası")
        self.sheet_picker.textActivated.connect(self.switch_sheet)
        row.addWidget(self.sheet_picker)
        row.addStretch()
        row.addWidget(QLabel("Tekerlekle yakınlaştır · Orta tuşla kaydır"))
        layout.addWidget(controls)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.palette_panel())
        splitter.addWidget(self.view)
        splitter.addWidget(self.properties_panel())
        splitter.setSizes([230, 780, 210])
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)
        return tab

    def palette_panel(self):
        panel = QFrame()
        panel.setMinimumWidth(190)
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("Bileşenler"))
        search = QLineEdit()
        search.setPlaceholderText("Bileşen ara")
        search.setAccessibleName("Bileşen ara")
        layout.addWidget(search)
        self.palette = QTreeWidget()
        self.palette.setHeaderHidden(True)
        self.palette.setAccessibleName("Bileşen kütüphanesi")
        self.palette.setUniformRowHeights(True)
        self.palette_search = search
        self.palette.itemClicked.connect(self.choose_symbol)
        self.palette.itemActivated.connect(self.choose_symbol)
        search.textChanged.connect(self.filter_symbols)
        layout.addWidget(self.palette, 1)
        return panel

    def refresh_palette(self):
        self.palette.clear()
        groups = {}
        for key, symbol in self.palette_symbols().items():
            group = groups.get(symbol.group)
            if group is None:
                group = QTreeWidgetItem(self.palette, [symbol.group])
                group.setFlags(group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                groups[symbol.group] = group
            item = QTreeWidgetItem(group, [symbol.name])
            item.setData(0, Qt.ItemDataRole.UserRole, key)
        self.palette.expandAll()
        self.filter_symbols(self.palette_search.text())

    def palette_symbols(self):
        return {
            key: symbol for key, symbol in (SYMBOLS | self.custom_symbols | self.scene.schematic.symbols).items()
            if key not in POWERED_GATE_KINDS and key not in HC00_UNIT_KINDS
            and key not in {"opamp_a", "opamp_b"} and not key.startswith("mod_")
        }

    def properties_panel(self):
        panel = QFrame()
        panel.setMinimumWidth(168)
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("Özellikler"))
        self.selection = QLabel("Bileşen seç")
        self.selection.setWordWrap(True)
        layout.addWidget(self.selection)
        self.value_label = QLabel("Değer")
        layout.addWidget(self.value_label)
        self.value = QLineEdit()
        self.value.setMaxLength(120)
        self.value.setAccessibleName("Bileşen değeri")
        self.value.editingFinished.connect(self.apply_value)
        self.value.returnPressed.connect(self.view.setFocus)
        layout.addWidget(self.value)
        self.component_details = QPushButton("Bileşen özelliklerini düzenle…")
        self.component_details.clicked.connect(self.edit_component_fields)
        layout.addWidget(self.component_details)
        self.footprint_details = QPushButton("PCB kılıfı ve pad eşlemesi…")
        self.footprint_details.clicked.connect(self.assign_footprint)
        layout.addWidget(self.footprint_details)
        layout.addStretch()
        return panel

    def build_actions(self):
        menu = self.menuBar().addMenu("Dosya")
        for caption, shortcut, callback in (
            ("Yeni proje", QKeySequence.StandardKey.New, self.new),
            ("Aç…", QKeySequence.StandardKey.Open, self.open_dialog),
            ("Kaydet", QKeySequence.StandardKey.Save, self.save),
            ("Farklı kaydet…", QKeySequence.StandardKey.SaveAs, self.save_as),
        ):
            action = QAction(caption, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            menu.addAction(action)
        menu.addSeparator()
        examples = menu.addMenu("Örnek devreler")
        for title, build in EXAMPLES.items():
            examples.addAction(title, lambda checked=False, name=title, create=build: self.open_example(name, create))
        examples.addAction("Uno R3 · hazır PCB yerleşimi", lambda: self.open_pcb_example())
        examples.addAction("NTC · SMD sensör kartı", lambda: self.open_pcb_example("NTC · SMD sensör kartı", sensor_pcb_example))
        examples.addAction("NTC · dört katman ve iç besleme", lambda: self.open_pcb_example(
            "NTC · dört katman ve iç besleme", lambda: sensor_pcb_example(four_layers=True),
        ))
        examples.addAction("74HC00 · hazır PCB yerleşimi", lambda: self.open_pcb_example("74HC00 · hazır PCB yerleşimi", hc00_pcb_example))
        examples.addAction("74HC00 · otomatik yol denemesi", lambda: self.open_pcb_example(
            "74HC00 · otomatik yol denemesi", lambda: hc00_pcb_example(routed=False),
        ))
        examples.addAction("SMD · yoğun PCB yönlendirme", lambda: self.open_pcb_example(
            "SMD · yoğun PCB yönlendirme", dense_pcb_example,
        ))

        edit_menu = self.menuBar().addMenu("Düzenle")
        undo = self.undo_group.createUndoAction(edit_menu, "Geri al")
        undo.setShortcuts(QKeySequence.StandardKey.Undo)
        edit_menu.addAction(undo)
        redo = self.undo_group.createRedoAction(edit_menu, "Yinele")
        redo.setShortcuts(QKeySequence.StandardKey.Redo)
        edit_menu.addAction(redo)

        self.editor_shortcuts = []
        bindings = [
            ("W", lambda: self.activate_tool("wire")),
            ("N", lambda: self.activate_tool("net")),
            ("R", lambda: self.scene.rotate_selection()),
            ("F", self.view.show_all),
            ("Delete", lambda: self.scene.delete_selection()),
            ("Esc", lambda: self.activate_tool("select")),
        ]
        bindings.extend(self.build_workspace_actions(menu, edit_menu))
        pcb_menu = self.menuBar().addMenu("Baskı Devre")
        pcb_menu.addAction("PCB kılıfı ve pad eşlemesi…", self.assign_footprint)
        pcb_menu.addAction("Kılıf kütüphanesi ve KiCad içe aktarma…", self.edit_footprint_library)
        pcb_menu.addAction("Şemadan güncelle", self.sync_pcb)
        pcb_menu.addAction("Seçili parçayı 3B görünümde aç", self.focus_selected_3d)
        pcb_menu.addAction("Kart sınırı, bakır ve üretim ayarları…", self.edit_board_settings)
        pcb_menu.addAction("Diferansiyel çift uzunluğunu eşle…", self.tune_differential_pair)
        pcb_menu.addAction("Üretim ZIP’i dışa aktar…", self.export_pcb)
        pcb_menu.addAction("Gerber ve delik önizlemesi…", self.open_cam_viewer)
        for key, callback in bindings:
            shortcut = QShortcut(QKeySequence(key), self.view)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
            self.editor_shortcuts.append(shortcut)

    def filter_symbols(self, text):
        query = text.casefold().replace("\u0307", "").strip()
        for i in range(self.palette.topLevelItemCount()):
            group = self.palette.topLevelItem(i)
            visible = False
            for j in range(group.childCount()):
                item = group.child(j)
                key = item.data(0, Qt.ItemDataRole.UserRole)
                symbol = self.palette_symbols()[key]
                haystack = f"{symbol.name} {symbol.value} {key} {symbol.group}".casefold().replace("\u0307", "")
                matches = query in haystack
                item.setHidden(not matches)
                visible |= matches
            group.setHidden(not visible)
            if query and visible:
                group.setExpanded(True)

    def choose_symbol(self, item, column):
        kind = item.data(0, Qt.ItemDataRole.UserRole)
        if kind:
            self.activate_tool("place", kind)

    def activate_tool(self, tool, kind=""):
        self.scene.set_tool(tool, kind)
        self.view.setFocus()

    def update_tools(self, tool):
        self.view.update_cursor(tool)
        for key in ("select", "wire", "net", "pcb_probe"):
            self.buttons[key].setChecked(key == tool)
        if tool != "place":
            self.palette.clearSelection()

    def selected_component(self):
        items = self.scene.selectedItems()
        if len(items) == 1 and isinstance(items[0], ComponentItem):
            return items[0]
        return None

    def update_properties(self):
        item = self.selected_component()
        self.value_label.setVisible(item is not None)
        self.value.setVisible(item is not None)
        self.component_details.setVisible(item is not None)
        self.footprint_details.setVisible(item is not None and item.component.kind not in SCHEMATIC_MARKERS
                                          and not item.component.options.source)
        if item is None:
            self.selection.setText("Bileşen seç")
            self.value.clear()
        else:
            component = item.component
            self.selection.setText(f"{component.ref} · {item.symbol.name}")
            self.value.setText(component.value)
            self.value.setReadOnly(component.kind == "ground" or bool(component.options.source))

    def apply_value(self):
        item = self.selected_component()
        if item is not None and item.component.value != self.value.text() and not self.value.isReadOnly():
            self.scene.change_value(item, self.value.text())

    def edit_component_fields(self):
        self.apply_value()
        item = self.selected_component()
        if item is None:
            return
        scene, part = self.scene, item.component
        occupied = (
            (scene.schematic.components.keys() | scene.schematic.junctions.keys() | scene.schematic.notes.keys())
            - {part.ref}
        ) | scene.reserved_refs()
        dialog = ComponentFields(self, part, occupied, self.project.variants)
        if dialog.exec():
            try:
                scene.edit_component(part.ref, *dialog.result_fields)
            except ValueError as error:
                QMessageBox.warning(self, "Referans değiştirilemedi", str(error))

    def refresh(self):
        dirty_marker = " *" if self.is_dirty() else ""
        self.setWindowTitle(f"{self.title}{dirty_marker} — Devre Atölyesi")
        for name, scene in self.sheet_scenes.items():
            if name == PRIMARY_SHEET:
                self.project.schematic = scene.schematic
            else:
                self.project.sheets[name] = scene.schematic
        self.refresh_counts()
        if self.project.module_pages and not self.interface_refresh.isActive():
            self.interface_refresh.start(0)
        self.refresh_inspector()
        self.queue_recovery()

    def is_dirty(self):
        return (self.structure_dirty or not self.pcb.history.isClean()
                or any(not scene.history.isClean() for scene in self.sheet_scenes.values()))

    def refresh_counts(self):
        if self.tabs.currentIndex() == 0:
            sheet = self.scene.schematic
            self.counts.setText(f"{len(sheet.components)} bileşen  ·  {len(sheet.wires)} kablo  ·  {len(sheet.nets())} net")
        else:
            board = self.pcb.board
            self.counts.setText(f"{len(board.parts)} kılıf  ·  {len(board.tracks)} yol  ·  {len(board.vias)} via")

    def switch_design_tab(self, index):
        self.undo_group.setActiveStack(self.scene.history if index == 0 else self.pcb.history if index == 1 else None)
        self.refresh_counts()

    def assign_footprint(self):
        item = self.selected_component()
        if item is None:
            self.statusBar().showMessage("Şemada PCB kılıfı atanacak bir bileşen seçin.", 5000)
            return
        component = item.component
        pages = self.live_pages()
        network = build_network(pages, self.project.module_pages)
        match = self.find_physical_part(network, component.ref)
        if match is None:
            network = build_network(pages, self.project.module_pages, self.sheet_name)
            match = self.find_physical_part(network, component.ref)
        if match is None:
            self.statusBar().showMessage("Seçilen öğeye PCB kılıfı atanamaz.", 4000)
            return
        assignments = self.project.footprints
        assigned = assignments.get(match.assignment_key)
        dialog = FootprintDialog(self, match, assigned, self.custom_footprints)
        if not dialog.exec() or dialog.assignment == assigned:
            return
        if dialog.assignment is None:
            assignments.pop(match.assignment_key, None)
        else:
            assignments[match.assignment_key] = dialog.assignment
        self.structure_dirty = True
        self.refresh()
        self.statusBar().showMessage("Kılıf eşlemesi kaydedildi. PCB’yi şemadan güncelleyin.", 5000)

    def edit_footprint_library(self):
        if self.footprints_error:
            QMessageBox.warning(self, "Kılıf kütüphanesi açılamadı", self.footprints_error)
            return
        used = {assignment[0] for assignment in self.project.footprints.values()}
        dialog = FootprintLibraryDialog(self, self.custom_footprints, used_ids=used)
        if dialog.exec() and dialog.custom_footprints != self.custom_footprints:
            self.custom_footprints = dialog.custom_footprints
            self.project.sections["pcb_footprints"] = footprints_bytes(self.custom_footprints)
            self.structure_dirty = True
            self.refresh()

    def edit_board_settings(self):
        from .pcb.settings_dialog import BoardSettingsDialog

        if self.pcb_error:
            QMessageBox.warning(self, "PCB bölümü açılamadı", self.pcb_error)
            return
        self.tabs.setCurrentWidget(self.pcb)
        dialog = BoardSettingsDialog(self, self.pcb.board)
        if dialog.exec():
            self.pcb.commit(dialog.result_board, "Kart ve üretim ayarlarını değiştir")

    def tune_differential_pair(self):
        from .pcb.length_tuning import tune_pair

        board = self.pcb.board
        pairs = {f"{pair.positive} / {pair.negative}": pair for pair in board.differential_pairs}
        if not pairs:
            self.statusBar().showMessage("Önce kart ayarlarında bir diferansiyel çift tanımlayın.", 5000)
            return
        name, ok = QInputDialog.getItem(self, "Yol uzunluğu eşleme", "Diferansiyel çift", list(pairs), 0, False)
        if not ok:
            return
        try:
            tuned = tune_pair(board, pairs[name])
        except ValueError as error:
            QMessageBox.warning(self, "Uzunluk eşlenemedi", str(error))
            return
        self.tabs.setCurrentWidget(self.pcb)
        if self.pcb.commit(tuned, "Diferansiyel yol uzunluğunu eşle"):
            self.pcb.hint("Diferansiyel yol uzunlukları eşlendi.")
        else:
            self.pcb.hint("Yol uzunlukları zaten tolerans içinde.")

    def find_physical_part(self, network, ref):
        return next((part for part in physical_parts(network)
                     if any(network.origins[path] == self.sheet_name and unit == ref for path, unit in part.locations)), None)

    def pcb_network(self):
        self.apply_value()
        self.refresh_module_interfaces()
        return build_network(self.live_pages(), self.project.module_pages)

    def updated_board(self, network=None, *, upgrade_pin_mapping=False):
        if self.pcb_error:
            raise ValueError(self.pcb_error)
        if network is None:
            network = self.pcb_network()
        board, missing = board_from_schematic(network, self.pcb.board, variant=self.project.active_variant,
                                              assignments=self.project.footprints, custom_footprints=self.custom_footprints,
                                              upgrade_pin_mapping=upgrade_pin_mapping)
        if missing:
            details = "\n".join(missing[:10])
            if len(missing) > 10:
                details += f"\n… {len(missing) - 10} bileşen daha"
            raise ValueError(details)
        return board

    def sync_pcb(self):
        try:
            board = self.updated_board(upgrade_pin_mapping=True)
        except ValueError as error:
            QMessageBox.warning(self, "PCB güncellenemedi", str(error))
            return
        previous = self.pcb.board
        changes = schematic_changes(previous, board)
        if any(changes) and not self.confirm_pcb_sync(changes):
            return
        self.pcb.set_board(board, reset_history=False)
        self.tabs.setCurrentWidget(self.pcb)
        removed = len(previous.tracks) + len(previous.vias) - len(board.tracks) - len(board.vias)
        message = f"{len(board.parts)} kılıf ve {len(board.nets)} bağlantı ağı güncel."
        if removed:
            message += f" Değişen netlerdeki {removed} yol/via kaldırıldı."
        self.pcb.hint(message)

    def confirm_pcb_sync(self, changes):
        dialog = QDialog(self)
        dialog.setWindowTitle("Şemadan PCB'ye aktarılacak değişiklikler")
        dialog.resize(700, 440)
        layout = QVBoxLayout(dialog)
        details = QTreeWidget()
        details.setHeaderHidden(True)
        for label, rows in zip(("Bileşenler ve kılıflar", "Pad bağlantıları", "Kaldırılacak yollar ve vialar"), changes):
            group = QTreeWidgetItem(details, [f"{label} ({len(rows)})"])
            for row in rows:
                QTreeWidgetItem(group, [row])
        details.expandAll()
        layout.addWidget(details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.button(QDialogButtonBox.StandardButton.Apply)
        apply.setText("PCB'ye uygula")
        apply.clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return dialog.exec() == QDialog.DialogCode.Accepted

    def probe_pcb_pin(self, endpoint):
        network = self.pcb_network()
        placed = {part.id: part for part in self.pcb.board.parts}
        targets = []
        for part in physical_parts(network, self.project.active_variant):
            if part.key not in placed or not any(network.origins[path] == self.sheet_name and ref == endpoint.ref
                                                 for path, ref in part.locations):
                continue
            on_board = placed[part.key]
            mapping = dict(on_board.pin_mapping)
            if mapping:
                if endpoint.pin in mapping:
                    targets.append((part.ref, part.key, mapping[endpoint.pin]))
                continue
            try:
                footprint, mapping = resolve_footprint(part, self.project.footprints, self.custom_footprints)
            except ValueError:
                continue
            if footprint == on_board.footprint and endpoint.pin in mapping:
                targets.append((part.ref, part.key, mapping[endpoint.pin]))
        if not targets:
            self.statusBar().showMessage("Bu pin için kartta eşleşen pad bulunamadı. Şemadan güncellemeyi deneyin.", 5000)
            return
        index = 0
        if len(targets) > 1:
            labels = [f"{ref} / Pad {pad}" for ref, _, pad in targets]
            chosen, ok = QInputDialog.getItem(self, "PCB'de örnek seç", "Bu şema pininin karttaki karşılığı", labels, 0, False)
            if not ok:
                return
            index = labels.index(chosen)
        _, part_id, pad = targets[index]
        self.tabs.setCurrentWidget(self.pcb)
        self.pcb.focus_pad(part_id, pad)

    def focus_selected_3d(self):
        part = self.pcb.selected_part
        if part is None:
            self.statusBar().showMessage("3B görünümde odaklanmak için PCB'de bir parça seçin.", 5000)
            return
        self.tabs.setCurrentWidget(self.preview3d)
        self.preview3d.focus_part(part.id)

    def open_cam_viewer(self):
        from .pcb.cam_viewer import show_cam_viewer

        show_cam_viewer(self)

    def pcb_changed(self, board):
        self.project.sections["pcb"] = board_bytes(board)
        self.preview3d.set_board(board)
        self.refresh_counts()

    def preview_changed(self, payload):
        self.project.sections["preview3d"] = payload
        self.structure_dirty = True
        self.refresh()

    def export_pcb(self):
        try:
            network = self.pcb_network()
            if self.updated_board(network) != self.pcb.board:
                raise ValueError("Şema veya kılıf eşlemesi değişmiş. Önce PCB’yi şemadan güncelleyin.")
        except ValueError as error:
            QMessageBox.warning(self, "Üretim çıktısı alınamadı", str(error))
            return
        suggested = str(self.path.with_suffix(".zip")) if self.path else "baski-devre.zip"
        name, _ = QFileDialog.getSaveFileName(self, "Üretim dosyalarını kaydet", suggested, "Üretim arşivi (*.zip)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".zip":
            path = path.with_suffix(".zip")
            if path.exists() and QMessageBox.question(self, "Arşivi değiştir", f"{path.name} üzerine yazılsın mı?") != QMessageBox.StandardButton.Yes:
                return
        try:
            write_fabrication(path, self.pcb.board, network=network, variant=self.project.active_variant)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Üretim çıktısı alınamadı", str(error))
            return
        self.statusBar().showMessage(f"Üretim arşivi kaydedildi · {path.name}", 5000)

    def add_sheet_scene(self, name, schematic):
        scene = SchematicScene(self)
        scene.available_symbols = self.custom_symbols
        scene.net_resolver = lambda endpoint: self.highlighted_members(scene, endpoint)
        scene.default_net_scope = lambda: (
            "local" if any(
                name in self.project.module_pages.values() for name, item in self.sheet_scenes.items() if item is scene
            ) else "global"
        )
        scene.reserved_refs = lambda: {
            ref for other in self.sheet_scenes.values() if other is not scene
            for ref in other.retained_refs()
        }
        scene.set_schematic(schematic)
        self.sheet_scenes[name] = scene
        self.undo_group.addStack(scene.history)
        scene.history.indexChanged.connect(self.refresh)
        scene.selectionChanged.connect(self.scene_selection_changed)
        scene.tool_changed.connect(self.scene_tool_changed)
        scene.hint.connect(self.show_scene_hint)
        scene.net_changed.connect(self.scene_net_changed)
        scene.note_requested.connect(self.new_note)
        scene.note_edit_requested.connect(self.edit_note)
        scene.component_open_requested.connect(self.open_component_location)
        scene.pcb_probe_requested.connect(self.probe_pcb_pin)

    def scene_selection_changed(self):
        if self.sender() is self.scene:
            self.update_properties()

    def scene_tool_changed(self, tool):
        if self.sender() is self.scene:
            self.update_tools(tool)

    def show_scene_hint(self, hint):
        if self.sender() is self.scene:
            self.statusBar().showMessage(hint)

    def scene_net_changed(self):
        if self.sender() is self.scene:
            self.update_net_list()

    def refresh_sheet_picker(self):
        with QSignalBlocker(self.sheet_picker):
            self.sheet_picker.clear()
            self.sheet_picker.addItems(list(self.project.pages()) + [name for name in self.sheet_scenes if name not in self.project.pages()])
            self.sheet_picker.setCurrentText(self.sheet_name)

    def show_sheet(self, name):
        self.hierarchy_location = None
        self.sheet_name, self.scene = name, self.sheet_scenes[name]
        self.tabs.setCurrentIndex(0)
        self.view.setScene(self.scene)
        self.undo_group.setActiveStack(self.scene.history)
        self.sheet_picker.setCurrentText(name)
        self.scene.set_tool("select")
        self.update_properties()
        self.refresh_palette()
        self.refresh()
        self.view.setFocus()
        self.view.show_all()

    def switch_sheet(self, name):
        if name == self.sheet_name:
            return
        self.apply_value()
        self.scene.set_tool("select")
        self.scene.commit_edit("Taşıma")
        self.show_sheet(name)

    def install_project(self, project: Project, title: str, path: Path | None = None):
        self.clear_recovery()
        old_scenes = list(self.sheet_scenes.values()) or [self.scene]
        for scene in old_scenes:
            self.undo_group.removeStack(scene.history)
            if scene in self.sheet_scenes.values():
                scene.history.indexChanged.disconnect(self.refresh)
        self.sheet_scenes.clear()
        self.path, self.title = path, title
        self.project = project
        self.pcb_error = ""
        self.footprints_error = ""
        try:
            self.custom_footprints = load_footprints(project.sections.get("pcb_footprints", b""))
        except ValueError as error:
            self.custom_footprints = {}
            self.footprints_error = str(error)
        try:
            board = load_board(project.sections.get("pcb", b""))
        except ValueError as error:
            board = Board()
            self.pcb_error = str(error)
        with QSignalBlocker(self.pcb.history):
            self.pcb.set_board(board)
        self.preview3d.set_board(board)
        preview_error = ""
        try:
            self.preview3d.load_preview_state(project.sections.get("preview3d", b""))
        except ValueError as error:
            self.preview3d.load_preview_state(b"")
            preview_error = str(error)
        self.tabs.setTabEnabled(1, not self.pcb_error)
        self.tabs.setTabEnabled(2, not self.pcb_error)
        renumbered = project_file.normalize_references(project.pages())
        self.structure_dirty = bool(renumbered)
        for name, schematic in project.pages().items():
            self.add_sheet_scene(name, schematic)
        self.sheet_name = PRIMARY_SHEET
        self.refresh_sheet_picker()
        self.show_sheet(PRIMARY_SHEET)
        if renumbered:
            self.statusBar().showMessage(f"{renumbered} yinelenen bileşen referansı yeniden numaralandırıldı.", 7000)
        if self.pcb_error:
            self.statusBar().showMessage(f"PCB bölümü açılamadı · {self.pcb_error}", 8000)
        elif self.footprints_error:
            self.statusBar().showMessage(f"Kılıf kütüphanesi açılamadı · {self.footprints_error}", 8000)
        elif preview_error:
            self.statusBar().showMessage(f"3B model verileri açılamadı · {preview_error}", 8000)
        if not self.isVisible():
            QTimer.singleShot(0, self.view.show_all)
        for scene in old_scenes:
            scene.deleteLater()

    def confirm_discard(self):
        self.apply_value()
        self.scene.commit_edit("Taşıma")
        if not self.is_dirty():
            return True
        options = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, "Kaydedilmemiş değişiklikler", "Projedeki değişiklikler kaydedilsin mi?",
            options.Save | options.Discard | options.Cancel, options.Save,
        )
        return answer == options.Discard or (answer == options.Save and self.save())

    def new(self):
        if self.confirm_discard():
            self.install_project(Project(), "Adsız proje")

    def open_example(self, title, build):
        if self.confirm_discard():
            self.install_project(Project(build()), title)

    def open_pcb_example(self, title="Uno R3 · hazır PCB yerleşimi", build=uno_pcb_example):
        if self.confirm_discard():
            self.install_project(build(), title)
            self.tabs.setCurrentWidget(self.pcb)

    def open_dialog(self):
        if self.confirm_discard():
            name, _ = QFileDialog.getOpenFileName(
                self, "Proje aç", "", "Devre Atölyesi Projesi (*.devre);;Tüm dosyalar (*)",
            )
            if name:
                self.open_path(Path(name))

    def open_path(self, path: Path):
        try:
            project = project_file.load(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Proje açılamadı", str(error))
            return False
        self.install_project(project, project_file.native_path(path).stem, path)
        return True

    def save(self):
        if self.path is None or self.path.suffix.lower() != project_file.EXTENSION:
            return self.save_as()
        return self.write_project(self.path)

    def save_as(self):
        suggested = str(project_file.native_path(self.path)) if self.path else ""
        name, _ = QFileDialog.getSaveFileName(self, "Projeyi kaydet", suggested, "Devre Atölyesi Projesi (*.devre)")
        if not name:
            return False
        path = project_file.native_path(Path(name))
        if path != Path(name) and path.exists() and QMessageBox.question(
            self, "Dosyayı değiştir", f"{path.name} zaten var. Üzerine yazılsın mı?",
        ) != QMessageBox.StandardButton.Yes:
            return False
        return self.write_project(path)

    def write_project(self, path: Path):
        self.apply_value()
        self.scene.commit_edit("Taşıma")
        self.refresh_module_interfaces()
        try:
            project_file.save(path, self.project)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Proje kaydedilemedi", str(error))
            return False
        self.path, self.title = path, path.stem
        self.structure_dirty = False
        self.pcb.history.setClean()
        for scene in self.sheet_scenes.values():
            scene.history.setClean()
        self.clear_recovery()
        self.refresh()
        self.statusBar().showMessage("Proje kaydedildi.", 3500)
        return True

    def closeEvent(self, event):
        accepted = self.confirm_discard()
        if accepted:
            self.clear_recovery()
            self.release_clipboard()
        event.setAccepted(accepted)
