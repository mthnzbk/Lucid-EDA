from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut, QUndoGroup
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QSplitter, QTabWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import project as project_file
from .component_fields import ComponentFields
from .properties_panel import PropertiesPanel
from .reports import named_net
from .schematic.annotate import AnnotateDialog, annotate_pages
from .schematic.quick_add import PaletteTree, QuickAddDialog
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
from .schematic.demo import EXAMPLES
from .schematic.editor import SchematicScene, SchematicView
from .schematic.live_sim import LiveSimBar, LiveSimController
from .schematic.graphics import ComponentItem
from .schematic.library import POWERED_GATE_KINDS, SYMBOLS
from .schematic.model import SCHEMATIC_MARKERS
from .schematic.network import build_network
from .schematic.packages import HC00_UNIT_KINDS
from .workspace_tools import WorkspaceTools
from .window_pcb import WindowPcbMixin
from .window_project import WindowProjectMixin
from .workspace_tools import WorkspaceTools


class MainWindow(QMainWindow, WindowPcbMixin, WindowProjectMixin, WorkspaceTools):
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
        self.recent_symbols: list[str] = []
        self.grid_style = "dots"
        self.show_wire_bridges = True
        self.show_wire_labels = False
        self.show_title_block = False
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
        self.pcb.footprint_changed.connect(self.on_pcb_footprint_changed)
        self.preview3d.preview_changed.connect(self.preview_changed)
        self.pcb.sync_requested.connect(self.sync_pcb)
        self.pcb.export_requested.connect(self.export_pcb)
        self.pcb.history.indexChanged.connect(self.refresh)
        self.tabs.currentChanged.connect(self.switch_design_tab)
        self.install_project(Project(), "Adsız proje")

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
        self.live_sim = LiveSimController(self)
        self.live_sim.set_source(lambda: (self.live_pages(), self.project.module_pages, self.sheet_name, self.project.active_variant))
        self.live_sim.frame_ready.connect(lambda frame: self.scene.apply_live_frame(frame))
        self.live_sim.stopped.connect(lambda: self.scene.clear_live_sim())
        self.live_sim_bar = LiveSimBar(self.live_sim, self)
        row.addWidget(self.live_sim_bar)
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
        self.palette = PaletteTree()
        self.palette.setDragEnabled(True)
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
        symbols = self.palette_symbols()
        recent = [key for key in self.recent_symbols if key in symbols]
        if recent:
            recent_group = QTreeWidgetItem(self.palette, ["Son kullanılanlar"])
            recent_group.setFlags(recent_group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for key in recent:
                item = QTreeWidgetItem(recent_group, [symbols[key].name])
                item.setData(0, Qt.ItemDataRole.UserRole, key)
        groups = {}
        for key, symbol in symbols.items():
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
        self.properties_panel_widget = PropertiesPanel(self)
        self.selection = self.properties_panel_widget.selection
        self.value = self.properties_panel_widget.value
        self.component_details = self.properties_panel_widget.component_details
        self.footprint_details = self.properties_panel_widget.footprint_details
        return self.properties_panel_widget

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
        self.recent_menu = menu.addMenu("Son açılan projeler")
        self.refresh_recent_menu()
        examples = menu.addMenu("Örnek devreler")
        for title, build in EXAMPLES.items():
            examples.addAction(title, lambda checked=False, name=title, create=build: self.open_example(name, create))
        examples.addAction("Uno R3 · hazır PCB yerleşimi", lambda: self.open_pcb_example())
        examples.addAction("NTC · SMD sensör kartı", lambda: self.open_pcb_example("NTC · SMD sensör kartı", sensor_pcb_example))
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
            ("A", self.open_quick_add),
            ("Space", lambda: self.scene.toggle_wire_elbow()),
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
        help_menu = self.menuBar().addMenu("Yardım")
        help_act = help_menu.addAction("Kılavuz ve Eğitimler", lambda: self.open_help())
        help_act.setShortcut(QKeySequence.StandardKey.HelpContents)
        help_menu.addAction("Klavye Kısayolları", lambda: self.open_help("Klavye Kısayolları"))
        help_menu.addAction("Hakkında", lambda: QMessageBox.about(
            self, "Devre Atölyesi", "PySide6 tabanlı Şema, Simülasyon, 2 Katmanlı PCB ve 3B Görünüm aracı.",
        ))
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
        self.properties_panel_widget.refresh()

    def apply_value(self):
        self.properties_panel_widget.apply_fields()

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
            self.sync_scene_view_options(scene, name)
        self.refresh_counts()
        if self.project.module_pages and not self.interface_refresh.isActive():
            self.interface_refresh.start(0)
        self.refresh_inspector()
        self.properties_panel_widget.refresh()
        self.queue_recovery()

    def open_quick_add(self):
        dialog = QuickAddDialog(self, self.palette_symbols())
        if dialog.exec() and dialog.selected_kind:
            self.activate_tool("place", dialog.selected_kind)

    def run_annotate(self):
        dialog = AnnotateDialog(self, self.sheet_name)
        if not dialog.exec():
            return
        scope, order = dialog.options()
        pages = self.live_pages()
        changes = annotate_pages(pages, active_only=self.sheet_name if scope == "active" else None, order=order)
        total = sum(changes.values())
        if not total:
            self.statusBar().showMessage("Tüm bileşen referansları zaten sıralı.", 4000)
            return
        for page_name, count in changes.items():
            if count and page_name in self.sheet_scenes:
                scene = self.sheet_scenes[page_name]
                scene.draw_schematic(pages[page_name])
                scene.commit_edit("Otomatik referans numaralandırma")
        self.refresh()
        self.statusBar().showMessage(f"{total} bileşen referansı güncellendi.", 5000)

    def record_recent_symbol(self, kind: str):
        if kind in self.recent_symbols:
            self.recent_symbols.remove(kind)
        self.recent_symbols.insert(0, kind)
        del self.recent_symbols[8:]
        self.refresh_palette()

    def resolved_net_name(self, scene, endpoint):
        if endpoint is None:
            return ""
        net = scene.schematic.net_at(endpoint)
        for ep in sorted(net):
            if label := scene.schematic.network_name(ep):
                return label
        return ""

    def sync_scene_view_options(self, scene, sheet_name=None):
        sheet = sheet_name or self.sheet_name
        paper, orient = self.project.layouts.get(sheet, ("A4", "landscape"))
        scene.grid_style = self.grid_style
        scene.show_wire_bridges = self.show_wire_bridges
        scene.show_wire_labels = self.show_wire_labels
        scene.show_title_block = self.show_title_block
        scene.title_block_info = {
            "title": self.title, "sheet": sheet, "revision": self.project.revision,
            "paper": paper, "orientation": orient,
        }

    def _update_all_scene_views(self):
        for name, scene in self.sheet_scenes.items():
            self.sync_scene_view_options(scene, name)
            scene.refresh_wire_paths()
            scene.update()

    def set_grid_style(self, style: str):
        self.grid_style = style
        self._update_all_scene_views()

    def toggle_wire_bridges(self, checked: bool):
        self.show_wire_bridges = checked
        self._update_all_scene_views()

    def toggle_wire_labels(self, checked: bool):
        self.show_wire_labels = checked
        self._update_all_scene_views()

    def toggle_title_block(self, checked: bool):
        self.show_title_block = checked
        self._update_all_scene_views()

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


    def add_sheet_scene(self, name, schematic):
        scene = SchematicScene(self)
        scene.available_symbols = self.custom_symbols
        scene.net_resolver = lambda endpoint: self.highlighted_members(scene, endpoint)
        scene.net_name_resolver = lambda endpoint: self.resolved_net_name(scene, endpoint)
        scene.symbol_placed.connect(self.record_recent_symbol)
        scene.live_switch_toggled.connect(self.live_sim.toggle_switch)
        scene.live_pot_adjusted.connect(self.live_sim.adjust_potentiometer)
        scene.live_wire_probed.connect(lambda w: (self.live_sim.probe_wire(w), self.live_sim_bar.open_scope()))
        self.sync_scene_view_options(scene)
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

