from dataclasses import replace

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)
from . import model
from .autorouter import autoroute, copper_rules, default_priorities, hard_violations, keeps_connections, reroute, rip_up_automatic
from .editor_helpers import (
    ACTIVE_LAYER, DRC_FILTERS, MODE_HINTS, ROUTER, BoardEdit, choose_reroute_nets_dialog,
    edit_route_priorities_dialog, filter_drc_issues, qpoint, suggested_nets_for_selection, toggled_copper_lock,
)
from .model import Board, PadRef, Track, Via, check_board, clear_automatic_copper_at_part, copper_layers, pad_position, validate_board
from .pad_dialog import run_pad_edit_dialog
from .pcb_layers import DEFAULT_LAYER_VIS, LayerVisibilityPanel
from .pcb_tools import PcbPartToolsPanel, align_pcb_parts, swap_part_footprint, toggle_gnd_pour
from .silk_import import run_add_silk_text, run_import_silk_image
from .unit_helpers import setup_board_shape_controls, sync_board_shape_combo
from .view import PcbView

class PcbEditor(QWidget):
    board_changed = Signal(object)
    part_selected = Signal(object)
    footprint_changed = Signal(str, str)
    sync_requested = Signal()
    export_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.board = Board()
        self.history = QUndoStack(self)
        self.history.setUndoLimit(120)
        self.route_future = None
        self.route_base = None
        self.all_issues = ()
        self.custom_footprints = {}
        self.layer_vis = dict(DEFAULT_LAYER_VIS)
        self.route_job_nets = None
        self.route_timer = QTimer(self)
        self.route_timer.setInterval(80)
        self.route_timer.timeout.connect(self.finish_autoroute)
        self.mode = "select"
        self.layer = QComboBox()
        for side in copper_layers(self.board):
            self.layer.addItem(ACTIVE_LAYER[side], side)
        self.layer.currentIndexChanged.connect(self.layer_selected)
        self.grid = QComboBox()
        for step, label in ((0.25, "0,25 mm"), (0.5, "0,5 mm"), (1.0, "1 mm")):
            self.grid.addItem(label, step)
        self.grid.setCurrentIndex(1)
        self.track_width = self.spin(0.1, 5, 0.3, 0.05)
        self.route_angle = QComboBox()
        self.route_angle.addItem("45Â°", 45)
        self.route_angle.addItem("90Â°", 90)
        self.show_airwires = QPushButton("HatlarÄ± gÃ¶ster")
        self.show_airwires.setCheckable(True)
        self.show_airwires.setChecked(True)
        self.editor_status = QLabel()
        self.editor_status.setWordWrap(True)
        self.view = PcbView(self)
        self.track_width.valueChanged.connect(self.update_active_width)
        self.route_angle.currentIndexChanged.connect(lambda _: self.view.viewport().update())
        self.grid.currentIndexChanged.connect(self.view.viewport().update)
        self.show_airwires.toggled.connect(lambda _: self.view.viewport().update())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 6)
        layout.addLayout(self.tools())
        center = QHBoxLayout()
        center.addWidget(self.view, 1)
        center.addWidget(self.inspector())
        layout.addLayout(center, 1)
        layout.addWidget(self.editor_status)
        self.show_board(self.board, notify=False)
        self.hint("BaskÄ± devreye bileÅŸen aktarmak iÃ§in Åemadan gÃ¼ncelle dÃ¼ÄŸmesine basÄ±n.")

    @property
    def selected_part(self):
        selection = self.view.selection
        if selection and selection[0] == "part":
            return next((part for part in self.board.parts if part.id == selection[1]), None)
        return None

    def focus_part(self, part_id):
        part = next((part for part in self.board.parts if part.id == part_id), None)
        if part is None:
            return False
        self.set_mode("select")
        self.view.selection = ("part", part_id)
        self.view.marked_point = None
        if not self.view.fitted:
            self.view.fit()
        self.view.centerOn(part.x, part.y)
        self.view.viewport().update()
        self.part_tools.refresh(part, self.view.multi_parts)
        return True

    def focus_pad(self, part_id, pad_number):
        part = next((part for part in self.board.parts if part.id == part_id), None)
        pad = next((pad for pad in part.footprint.pads if pad.number == pad_number), None) if part else None
        if pad is None or not self.focus_part(part_id):
            return False
        if self.view.layer not in self.view.pad_layers(pad):
            self.change_layer(pad.layers[0])
        self.view.marked_point = pad_position(part, pad)
        self.view.centerOn(qpoint(self.view.marked_point))
        net = self.view.pad_nets.get(PadRef(part_id, pad_number))
        self.hint(f"{part.ref}.{pad_number}" + (f" Â· {net}" if net else ""))
        return True

    @staticmethod
    def spin(low, high, value, step):
        field = QDoubleSpinBox()
        field.setDecimals(2)
        field.setRange(low, high)
        field.setSuffix(" mm")
        field.setSingleStep(step)
        field.setValue(value)
        field.setKeyboardTracking(False)
        return field

    def tools(self):
        row = QHBoxLayout()
        sync = QPushButton("Åemadan gÃ¼ncelle")
        sync.clicked.connect(self.sync_requested.emit)
        row.addWidget(sync)
        self.mode_buttons = {}
        for mode, label in (("select", "SeÃ§"), ("route", "Yol [Y]"), ("via", "Via [V]"), ("hole", "Montaj deliÄŸi [H]"), ("measure", "Ã–lÃ§Ã¼ [M]")):
            action = QPushButton(label)
            action.setCheckable(True)
            action.setChecked(mode == self.mode)
            action.clicked.connect(lambda _checked=False, key=mode: self.set_mode(key))
            row.addWidget(action)
            self.mode_buttons[mode] = action
        for text, cb in (("DÃ¶ndÃ¼r [R]", self.view.rotate_selected), ("SÄ±ÄŸdÄ±r [F]", self.view.fit)):
            btn = QPushButton(text)
            btn.clicked.connect(cb)
            row.addWidget(btn)
        row.addWidget(self.layer)
        row.addWidget(self.show_airwires)
        self.auto_route_button = QPushButton("Otomatik yol")
        self.auto_route_button.clicked.connect(lambda: self.start_autoroute())
        row.addWidget(self.auto_route_button)
        for text, cb, stretch in (("Yol Ã¶ncelikleriâ€¦", self.choose_route_priorities, True),
                                  ("Gerber ve delik dosyalarÄ±â€¦", self.export_requested.emit, False)):
            btn = QPushButton(text)
            btn.clicked.connect(cb)
            row.addWidget(btn)
            if stretch:
                row.addStretch()
        return row

    def inspector(self):
        pane = QFrame()
        pane.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        pane.setMinimumWidth(250)
        pane.setMaximumWidth(325)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(6, 2, 0, 0)
        layout.addWidget(QLabel("Kart ve yol Ã¶lÃ§Ã¼leri"))
        form = QFormLayout()
        self.width = self.spin(1, 9999, self.board.width, 1)
        self.height = self.spin(1, 9999, self.board.height, 1)
        for label, w in (("GeniÅŸlik", self.width), ("YÃ¼kseklik", self.height), ("Izgara", self.grid),
                         ("Yol geniÅŸliÄŸi", self.track_width), ("Yol kÃ¶ÅŸeleri", self.route_angle)):
            form.addRow(label, w)
        setup_board_shape_controls(self, form, layout)
        layout.addLayout(form)
        self.apply_outline = QPushButton("Kart sÄ±nÄ±rÄ±nÄ± uygula")
        self.apply_outline.clicked.connect(self.resize_outline)
        layout.addWidget(self.apply_outline)
        self.hole_settings = QWidget()
        hole_form = QFormLayout(self.hole_settings)
        hole_form.setContentsMargins(0, 0, 0, 0)
        self.hole_shape = QComboBox()
        self.hole_shape.addItem("Yuvarlak", False)
        self.hole_shape.addItem("Oval yuva", True)
        self.hole_diameter, self.slot_length = self.spin(.1, 100, 3.2, .1), self.spin(.1, 100, 5., .1)
        self.slot_angle = QComboBox()
        self.slot_angle.addItem("0Â°", 0)
        self.slot_angle.addItem("90Â°", 90)
        for label, w in (("Delik biÃ§imi", self.hole_shape), ("Ã‡ap", self.hole_diameter),
                         ("Yuva boyu", self.slot_length), ("Yuva aÃ§Ä±sÄ±", self.slot_angle)):
            hole_form.addRow(label, w)
        for sig in (self.hole_shape.currentIndexChanged, self.hole_diameter.valueChanged):
            sig.connect(self.update_hole_settings)
        for sig in (self.slot_length.valueChanged, self.slot_angle.currentIndexChanged):
            sig.connect(lambda _: self.view.viewport().update())
        self.update_hole_settings()
        self.hole_settings.hide()
        layout.addWidget(self.hole_settings)
        self.reroute_button = QPushButton("SeÃ§ili netleri yeniden dÃ¶ÅŸeâ€¦")
        self.reroute_button.clicked.connect(self.choose_reroute_nets)
        layout.addWidget(self.reroute_button)
        tabs = QTabWidget()
        self.part_tools = PcbPartToolsPanel(self)
        lock = QPushButton("SeÃ§ili yol / via kilidini deÄŸiÅŸtir")
        lock.clicked.connect(self.toggle_copper_lock)
        self.layer_panel = LayerVisibilityPanel(self.layer_vis, self)
        self.layer_panel.changed.connect(lambda: self.view.viewport().update())
        self.drc_summary = QLabel()
        self.drc_summary.setWordWrap(True)
        self.show_rule_marks = QPushButton("Kural iÅŸaretleri")
        self.show_rule_marks.setCheckable(True)
        self.show_rule_marks.setChecked(True)
        self.show_rule_marks.toggled.connect(lambda _: self.view.viewport().update())
        self.drc_filter = QComboBox()
        for label, key in DRC_FILTERS:
            self.drc_filter.addItem(label, key)
        self.drc_filter.currentIndexChanged.connect(self.refresh_violations)
        self.violations = QListWidget()
        self.violations.setWordWrap(True)
        self.violations.currentItemChanged.connect(self.locate_violation)
        for title, items, stretch in (
            ("ParÃ§a", (self.part_tools, lock), True),
            ("Katman", (self.layer_panel,), True),
            ("DRC", (self.drc_summary, self.show_rule_marks, self.drc_filter, self.violations), False),
        ):
            tab = QWidget()
            tl = QVBoxLayout(tab)
            for w in items:
                tl.addWidget(w, 1 if w is self.violations else 0)
            if stretch:
                tl.addStretch(1)
            tabs.addTab(tab, title)
        layout.addWidget(tabs, 1)
        return pane

    def hint(self, message):
        self.editor_status.setText(message)

    def update_hole_settings(self, *_):
        slot = self.hole_shape.currentData()
        self.slot_length.setEnabled(slot)
        self.slot_angle.setEnabled(slot)
        self.slot_length.setMinimum(self.hole_diameter.value())
        self.view.viewport().update()

    def set_mode(self, mode):
        self.mode = mode
        for key, button in self.mode_buttons.items():
            button.setChecked(key == mode)
        self.view.cancel_route()
        self.view.cancel_drag()
        self.view.cursor_style()
        self.view.setFocus()
        self.hole_settings.setVisible(mode == "hole")
        self.hint(MODE_HINTS[mode])

    def change_layer(self, layer, *, keep_route=False):
        if not keep_route:
            self.view.cancel_route()
        previous = self.layer.blockSignals(True)
        self.layer.setCurrentIndex(self.layer.findData(layer))
        self.layer.blockSignals(previous)
        self.view.viewport().update()

    def update_active_width(self, value):
        if route := self.view.route:
            route.width = copper_rules(self.board, route.net, value)[0]
            self.view.viewport().update()

    def toggle_copper_lock(self):
        if not (res := toggled_copper_lock(self.board, self.view.selection)):
            self.hint("Ã–nce bir yol veya via seÃ§in.")
            return
        updated, kind, item = res
        if self.commit(updated, "BakÄ±r kilidini deÄŸiÅŸtir"):
            self.view.selection = kind, item
            self.view.viewport().update()
            self.hint("SeÃ§ili bakÄ±r kilitlendi." if item.locked else "SeÃ§ili bakÄ±rÄ±n kilidi aÃ§Ä±ldÄ±.")

    def layer_selected(self, _index):
        if self.view.route is not None:
            self.view.cancel_route()
            self.hint("Katman deÄŸiÅŸti. Ã‡izim sÄ±rasÄ±nda V ile via ekleyerek diÄŸer katmana geÃ§ebilirsiniz.")
        self.view.viewport().update()

    def resize_outline(self):
        board = replace(self.board, width=self.width.value(), height=self.height.value())
        self.commit(board, "PCB kart sÄ±nÄ±rÄ±nÄ± dÃ¼zenle")

    def active_route_priorities(self):
        names = {net.name for net in self.board.nets}
        if self.board.route_priorities is None:
            return default_priorities(names)
        return tuple(net for net in self.board.route_priorities if net in names)

    def choose_route_priorities(self):
        if not self.board.nets:
            self.hint("Yol Ã¶nceliÄŸi belirlemek iÃ§in Ã¶nce ÅŸemadan baÄŸlantÄ± aktarÄ±n.")
            return
        counts = {}
        for net, _, _ in self.view.airwires:
            counts[net] = counts.get(net, 0) + 1
        if (priorities := edit_route_priorities_dialog(self, self.board, self.active_route_priorities(), counts)) is not None:
            self.commit(replace(self.board, route_priorities=priorities), "Otomatik yol Ã¶nceliklerini deÄŸiÅŸtir")

    def choose_reroute_nets(self):
        if not self.board.nets or self.route_future is not None:
            self.hint("Yeniden dÃ¶ÅŸemek iÃ§in kartta net bulunmalÄ± ve sÃ¼ren yol aramasÄ± bitmeli.")
            return
        suggested = suggested_nets_for_selection(self.board, self.view.selection, self.selected_part)
        if (nets := choose_reroute_nets_dialog(self, self.board, suggested)) is not None:
            self.start_autoroute(nets) if nets else self.hint("Yeniden dÃ¶ÅŸemek iÃ§in en az bir net iÅŸaretleyin.")

    def start_autoroute(self, nets=None):
        if self.route_future is not None:
            return
        if nets is None and not self.view.airwires:
            affected = suggested_nets_for_selection(self.board, self.view.selection, self.selected_part)
            nets = frozenset(item.net for item in (*self.board.tracks, *self.board.vias)
                             if item.net in affected and item.automatic and not item.locked)
            if not nets:
                self.hint("AÃ§Ä±k baÄŸlantÄ± yok. Yeniden hesaplamak iÃ§in otomatik bir yol veya baÄŸlÄ± bileÅŸen seÃ§in.")
                return
        self.view.cancel_route()
        self.view.cancel_drag()
        self.route_base = self.board
        self.route_job_nets = nets
        self.auto_route_button.setEnabled(False)
        self.reroute_button.setEnabled(False)
        options = dict(width=self.track_width.value(), grid=self.grid.currentData(), seconds=6.,
                       priorities=self.active_route_priorities())
        if nets is None:
            self.hint("AÃ§Ä±k baÄŸlantÄ±lar iÃ§in yol aranÄ±yorâ€¦")
            self.route_future = ROUTER.submit(autoroute, self.route_base, **options)
        else:
            self.hint("SeÃ§ilen netler iÃ§in yeniden yol aranÄ±yorâ€¦")
            self.route_future = ROUTER.submit(reroute, self.route_base, nets, **options)
        self.route_timer.start()

    def finish_autoroute(self):
        if self.route_future is None or not self.route_future.done():
            return
        future, base = self.route_future, self.route_base
        nets = self.route_job_nets
        self.route_future = self.route_base = self.route_job_nets = None
        self.route_timer.stop()
        self.auto_route_button.setEnabled(True)
        self.reroute_button.setEnabled(True)
        if base is not self.board:
            self.hint("PCB deÄŸiÅŸtiÄŸi iÃ§in hesaplanan otomatik yollar uygulanmadÄ±.")
            return
        try:
            result = future.result()
        except (ValueError, RuntimeError) as error:
            self.hint(f"Otomatik yol tamamlanamadÄ± Â· {error}")
            return
        if result.board != self.board:
            label = "SeÃ§ili netleri yeniden dÃ¶ÅŸe" if nets is not None else "Otomatik PCB yollarÄ±nÄ± ekle"
            self.commit(result.board, label)
        message = (f"{result.completed} baÄŸlantÄ± dÃ¶ÅŸendi Â· {result.remaining} aÃ§Ä±k baÄŸlantÄ± kaldÄ± Â· "
                   f"otomatik yollar {result.automatic_length_mm:.1f} mm Â· {result.automatic_via_count} via.")
        if result.limited:
            message += " Bu turdaki arama sÄ±nÄ±rÄ±na ulaÅŸÄ±ldÄ±."
        if result.remaining:
            counts = {}
            for net, _, _ in self.view.airwires:
                if nets is None or net in nets:
                    counts[net] = counts.get(net, 0) + 1
            summary = ", ".join(f"{net} ({count})" for net, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:5])
            message += f" AÃ§Ä±k netler Â· {summary}" + (" ve diÄŸerleri." if len(counts) > 5 else ".")
        self.hint(message)

    def commit_part_move(self, candidates, part, label):
        parts = tuple(part if item.id == part.id else item for item in self.board.parts)
        previous = self.board
        moved = replace(previous, parts=parts)
        if moved == previous:
            return False
        touched = {net.name for net in previous.nets if any(pad.part == part.id for pad in net.pads)}
        managed = frozenset(item.net for item in (*previous.tracks, *previous.vias)
                            if item.automatic and not item.locked)
        cleared = model.clear_automatic_copper_at_part(moved, part.id)
        affected = (touched & managed) | {item.net for item in set(moved.tracks) - set(cleared.tracks)} | {
            item.net for item in set(moved.vias) - set(cleared.vias)}
        if not affected:
            return self.commit_route_edit(candidates, label)

        def manual_islands(board):
            return model.pad_islands(rip_up_automatic(board, managed))

        old_manual = manual_islands(previous)
        old_issues = hard_violations(previous)
        reason = "BaÅŸka bir konum seÃ§in."
        for trial in (*candidates, moved):
            candidate = rip_up_automatic(model.clear_automatic_copper_at_part(trial, part.id), affected)
            issues = hard_violations(candidate) - old_issues
            if issues:
                reason = min(issues, key=lambda item: (item[0] != "short", item[1]))[1]
                continue
            if not keeps_connections(old_manual, manual_islands(candidate)):
                reason = "Bu konum elle dÃ¶ÅŸenmiÅŸ bir baÄŸlantÄ±yÄ± kesiyor."
                continue
            routed = autoroute(candidate, only_nets=affected, seconds=1.4, max_wires=24,
                               width=self.track_width.value(), grid=self.grid.currentData(),
                               priorities=self.active_route_priorities())
            if self.commit(routed.board, f"{label} ve otomatik yollarÄ± gÃ¼ncelle"):
                message = f"{label} Â· {routed.completed} baÄŸlantÄ± yeni konuma gÃ¶re dÃ¶ÅŸendi."
                if routed.remaining:
                    message += f" {routed.remaining} aÃ§Ä±k baÄŸlantÄ± kaldÄ±. Otomatik yol ile devam edebilirsiniz."
                self.hint(message)
                return True
        self.hint(f"DÃ¼zenleme uygulanmadÄ± Â· {reason}")
        return False

    def commit_route_edit(self, candidates, label):
        old_issues = hard_violations(self.board)
        old_islands = model.pad_islands(self.board)
        reason = "BaÅŸka bir konum seÃ§in."
        for candidate in candidates:
            if candidate == self.board:
                continue
            issues = hard_violations(candidate) - old_issues
            if issues:
                reason = min(issues, key=lambda item: (item[0] != "short", item[1]))[1]
                continue
            new_islands = model.pad_islands(candidate)
            if not keeps_connections(old_islands, new_islands):
                reason = "Bu konum mevcut bir baÄŸlantÄ±yÄ± kesiyor."
                continue
            if self.commit(candidate, label):
                self.hint(f"{label} Â· BaÄŸlantÄ±lar korundu.")
                return True
        self.hint(f"DÃ¼zenleme uygulanmadÄ± Â· {reason}")
        return False

    def commit(self, board, label):
        if board == self.board:
            return False
        try:
            validate_board(board)
        except ValueError as error:
            self.hint(str(error))
            return False
        self.history.push(BoardEdit(self, self.board, board, label))
        return True

    def set_board(self, board, *, reset_history=True):
        if reset_history:
            self.history.clear()
            self.view.selection = None
            self.show_board(board, notify=False)
        else:
            self.commit(board, "PCB'yi ÅŸemadan gÃ¼ncelle")

    def show_board(self, board, *, notify):
        previous, self.board = self.board, board
        self.width.setValue(board.width)
        self.height.setValue(board.height)
        for control in (self.width, self.height, self.apply_outline):
            control.setEnabled(not board.outline)
        sync_board_shape_combo(self)
        self.view.board_changed(previous)
        issues = check_board(board)
        self.all_issues = issues
        self.view.issue_points = tuple(dict.fromkeys(issue.point for issue in issues
                                                    if issue.point is not None and issue.rule != "unrouted"))
        self.drc_summary.setText(f"{len(board.parts)} parÃ§a Â· {len(self.view.airwires)} eksik baÄŸlantÄ± Â· {len(issues)} uyarÄ±")
        self.refresh_violations()
        self.part_tools.refresh(self.selected_part, self.view.multi_parts)
        if notify:
            self.board_changed.emit(board)

    def change_selected_footprint(self, fp_key):
        part = self.selected_part
        if part and fp_key and (updated := swap_part_footprint(self.board, part.id, fp_key, self.custom_footprints)):
            if self.commit(updated, f"{part.ref} kÄ±lÄ±fÄ±nÄ± deÄŸiÅŸtir"):
                self.footprint_changed.emit(part.id, fp_key)

    def align_selected_parts(self, mode):
        self.commit(align_pcb_parts(self.board, self.view.multi_parts, mode), "BileÅŸenleri hizala")

    def toggle_quick_gnd_pour(self):
        updated, added = toggle_gnd_pour(self.board, self.layer.currentData())
        self.commit(updated, "HÄ±zlÄ± GND bakÄ±r dÃ¶kÃ¼mÃ¼ ekle" if added else "HÄ±zlÄ± GND bakÄ±r dÃ¶kÃ¼mÃ¼nÃ¼ kaldÄ±r")

    def edit_selected_pad(self, part=None, pad=None): run_pad_edit_dialog(self, part, pad)
    def add_silk_text(self): run_add_silk_text(self)
    def import_silk_image(self): run_import_silk_image(self)

    def refresh_violations(self, *_):
        self.violations.clear()
        filtered = filter_drc_issues(self.all_issues, self.drc_filter.currentData())
        for issue in filtered:
            item = QListWidgetItem(issue.message, self.violations)
            item.setData(Qt.ItemDataRole.UserRole, issue.point)
        if not filtered:
            status = ("Bu filtrede uyarÄ± yok." if self.all_issues else
                      ("Kart kontrolÃ¼nde uyarÄ± yok." if self.board.parts else "Åemadan bileÅŸen aktarÄ±lÄ±nca kart kontrolÃ¼ burada gÃ¶rÃ¼nÃ¼r."))
            self.violations.addItem(status)

    def locate_violation(self, current, _previous):
        point = current.data(Qt.ItemDataRole.UserRole) if current else None
        self.view.marked_point = point
        if point is not None:
            self.view.centerOn(qpoint(point))
        self.view.viewport().update()
