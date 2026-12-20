import math
from dataclasses import dataclass, replace
from itertools import chain, pairwise

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QUndoCommand, QUndoStack
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsScene, QGraphicsView, QMenu, QMessageBox

from .graphics import ACCENT, PAPER, SELECTION, ComponentItem, JunctionItem, NoteItem, PinItem, WireItem
from .library import Symbol
from .routing import suggest_route
from .model import (
    GRID, Component, Endpoint, Note, Point, Schematic, Wire, WireTap, WireTarget, on_segment,
    remove_route_corner, reshape_route, simplify_route, snap, wire_points,
)

WIRE_HINT = "Kabloyu başlatmak için pine, bağlantı noktasına veya kabloya tıkla."
NET_HINT = "Bağlı hattı vurgulamak için bir pine, kabloya veya bağlantı noktasına tıkla."


def path_through(points: list[Point]) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(*point)
    return path


def clamp(value, first, last):
    return max(min(first, last), min(max(first, last), value))


def closest_segment(position: QPointF, points: list[Point]):
    nearest = None
    distance = math.inf
    for index, (start, end) in enumerate(pairwise(points)):
        x = clamp(position.x(), start[0], end[0])
        y = clamp(position.y(), start[1], end[1])
        squared = (position.x() - x) ** 2 + (position.y() - y) ** 2
        if squared < distance:
            distance = squared
            grid_x, grid_y = snap(x, y)
            point = clamp(grid_x, start[0], end[0]), clamp(grid_y, start[1], end[1])
            nearest = index, point
    return nearest, distance


class SchematicEdit(QUndoCommand):
    def __init__(self, scene, before: Schematic, after: Schematic, description: str):
        super().__init__(description)
        self.scene = scene
        self.before = before
        self.after = after
        self.first_redo = True

    def redo(self):
        # The editor has already applied the initial change.
        if self.first_redo:
            self.first_redo = False
        else:
            self.scene.restore_edit(self.after)

    def undo(self):
        self.scene.restore_edit(self.before)


@dataclass
class RouteDrag:
    item: WireItem
    index: int
    segment: bool
    origin: QPointF
    points: list[Point]
    result: list[Point] | None = None


class SchematicScene(QGraphicsScene):
    tool_changed = Signal(str)
    hint = Signal(str)
    net_changed = Signal(object)
    note_requested = Signal(object)
    note_edit_requested = Signal(str)
    component_open_requested = Signal(str)
    pcb_probe_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSceneRect(-32000, -32000, 64000, 64000)
        self.schematic = Schematic()
        self.committed = self.schematic.copy()
        self.history = QUndoStack(self)
        self.history.setUndoLimit(100)
        self.parts: dict[str, ComponentItem] = {}
        self.connections: dict[Wire, WireItem] = {}
        self.junction_items: dict[str, JunctionItem] = {}
        self.notes: dict[str, NoteItem] = {}
        self.available_symbols: dict[str, Symbol] = {}
        self.handles = {}
        self.route_drag: RouteDrag | None = None
        self.placement_preview: ComponentItem | None = None
        self.net_resolver = lambda endpoint: self.schematic.net_at(endpoint)
        self.reserved_refs = set
        self.default_net_scope = lambda: "global"
        self.tool = "select"
        self.placing = ""
        self.route_start: WireTarget | None = None
        self.highlight_seed: Endpoint | None = None
        self.corners: list[Point] = []
        self.create_preview()
        self.selectionChanged.connect(self.refresh_handles)

    def create_preview(self):
        self.preview = QGraphicsPathItem()
        self.preview.setPen(QPen(ACCENT, 1.8, Qt.PenStyle.DashLine))
        self.preview.setZValue(3)
        self.preview.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.addItem(self.preview)
        self.markers = self.addPath(QPainterPath(), QPen(ACCENT, 1.6), QBrush(PAPER))
        self.markers.setZValue(4)
        self.markers.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.issue_markers = self.addPath(QPainterPath(), QPen(QColor("#bc3a20"), 1.6))
        self.issue_markers.setZValue(7)
        self.issue_markers.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def set_issue_points(self, points):
        path = QPainterPath()
        for x, y in set(points):
            path.addEllipse(QPointF(x, y), 9, 9)
        self.issue_markers.setPath(path)

    def set_schematic(self, schematic: Schematic):
        self.draw_schematic(schematic)
        self.committed = schematic.copy()
        self.history.clear()

    def retained_refs(self) -> set[str]:
        refs = set(self.schematic.components)
        refs.update(part.options.package_ref for part in self.schematic.components.values() if part.options.package_ref)
        for index in range(self.history.count()):
            edit = self.history.command(index)
            refs.update(edit.before.components)
            refs.update(edit.after.components)
            for snapshot in (edit.before, edit.after):
                refs.update(part.options.package_ref for part in snapshot.components.values() if part.options.package_ref)
        return refs

    def draw_schematic(self, schematic: Schematic):
        self.set_tool("select")
        self.clearSelection()
        self.parts.clear()
        self.connections.clear()
        self.junction_items.clear()
        self.notes.clear()
        self.clear()
        self.schematic = schematic
        self.create_preview()
        for component in schematic.components.values():
            self.add_part(component)
        for key, note in schematic.notes.items():
            self.add_note_item(key, note)
        self.sync_wiring()

    def commit_edit(self, description: str):
        if self.schematic != self.committed:
            before = self.committed
            self.committed = self.schematic.copy()
            self.history.push(SchematicEdit(self, before, self.committed, description))
            self.highlight_net(self.highlight_seed)

    def restore_edit(self, snapshot: Schematic):
        highlight = self.highlight_seed
        parts = {item.component.uid for item in self.parts.values() if item.isSelected()}
        wires = {wire.endpoints for wire, item in self.connections.items() if item.isSelected()}
        junctions = {ref for ref, item in self.junction_items.items() if item.isSelected()}
        notes = {key for key, item in self.notes.items() if item.isSelected()}
        self.draw_schematic(snapshot.copy())
        self.committed = snapshot
        for item in self.parts.values():
            if item.component.uid in parts:
                item.setSelected(True)
        for wire, item in self.connections.items():
            if wire.endpoints in wires:
                item.setSelected(True)
        for ref in junctions & self.junction_items.keys():
            self.junction_items[ref].setSelected(True)
        for key in notes & self.notes.keys():
            self.notes[key].setSelected(True)
        self.highlight_net(highlight)

    def set_tool(self, tool: str, kind: str = "", *, package_part: Component | None = None):
        self.cancel_route_drag()
        self.clear_route()
        if self.placement_preview is not None:
            self.removeItem(self.placement_preview)
            self.placement_preview = None
        if self.highlight_seed is not None:
            self.highlight_net(None)
        self.tool, self.placing = tool, kind
        if tool != "select":
            self.clearSelection()
        self.tool_changed.emit(tool)
        if tool == "place":
            symbol = self.schematic.symbols.get(kind) or self.available_symbols.get(kind) or self.schematic.symbol(kind)
            ref = self.schematic.next_ref(symbol.prefix, self.reserved_refs())
            value = ref.removeprefix("#") if kind in {"net_label", "sheet_port"} else symbol.value
            part = package_part or Component(ref, kind, value, (0, 0))
            if kind in {"net_label", "sheet_port", "bus", "bus_tap"}:
                part.options = replace(part.options, scope=self.default_net_scope())
            preview = ComponentItem(part, symbol)
            preview.setFlags(QGraphicsItem.GraphicsItemFlag(0))
            preview.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            preview.setOpacity(0.45)
            preview.setZValue(6)
            for pin in preview.pins.values():
                pin.setAcceptHoverEvents(False)
            preview.hide()
            self.addItem(preview)
            self.placement_preview = preview
            message = f"{symbol.name} yerleştirmek için tıkla. R döndürür, Esc iptal eder."
        elif tool == "wire":
            message = WIRE_HINT
        elif tool == "net":
            message = NET_HINT
        elif tool == "pcb_probe":
            message = "PCB'de karşılığını görmek için bir pine tıkla. Esc aracı kapatır."
        elif tool == "no_connect":
            message = "X işaretini eklemek veya kaldırmak için kullanılmayan pine tıkla."
        elif tool == "note":
            message = "Notu yerleştirmek için şemaya tıkla."
        else:
            message = "Kabloyu seçip tutamaçlarını sürükle. Kabloya sağ tıklayarak yolunu düzenle."
        self.refresh_handles()
        self.hint.emit(message)

    def clear_route(self):
        self.route_start = None
        self.corners.clear()
        self.preview.setPath(QPainterPath())
        self.markers.setPath(QPainterPath())

    def highlight_net(self, endpoint: Endpoint | None) -> set[Endpoint]:
        self.highlight_seed = endpoint
        net = self.net_resolver(endpoint) if endpoint is not None else set()
        pins = chain.from_iterable(part.pins.values() for part in self.parts.values())
        for item in chain(pins, self.junction_items.values()):
            highlighted = item.endpoint in net
            if item.highlighted != highlighted:
                item.highlighted = highlighted
                item.update()
            if isinstance(item, PinItem):
                no_connect = item.endpoint in self.schematic.no_connect
                if item.no_connect != no_connect:
                    item.no_connect = no_connect
                    item.update()
        for wire, item in self.connections.items():
            highlighted = wire.start in net
            if item.highlighted != highlighted:
                item.highlighted = highlighted
                item.update()
        self.net_changed.emit(endpoint)
        return net

    def inspect_net(self, target: WireTarget | None):
        endpoint = target.wire.start if isinstance(target, WireTap) else target
        net = self.highlight_net(endpoint)
        if net:
            self.hint.emit(f"Vurgulanan net · {sum(bool(member.pin) for member in net)} pin")
        elif self.tool == "net":
            self.hint.emit(NET_HINT)

    def add_part(self, component):
        item = ComponentItem(component, self.schematic.symbol(component.kind))
        self.parts[component.ref] = item
        self.addItem(item)
        for pin in item.pins.values():
            pin.no_connect = pin.endpoint in self.schematic.no_connect
        return item

    def add_note_item(self, key: str, note: Note):
        item = NoteItem(key, note)
        self.notes[key] = item
        self.addItem(item)
        return item

    def write_note(self, position: Point, text: str, key: str | None = None):
        if key is None:
            key = self.schematic.next_ref("#NOTE")
        note = Note(position, text)
        self.schematic.notes[key] = note
        if key in self.notes:
            self.notes[key].setText(text)
        else:
            self.add_note_item(key, note)
        self.commit_edit("Şema notu")

    def refresh_handles(self):
        for handle in self.handles:
            self.removeItem(handle)
        self.handles.clear()
        if self.tool != "select" or self.route_drag is not None:
            return
        selected = self.selectedItems()
        if len(selected) != 1 or not isinstance(selected[0], WireItem):
            return
        item = selected[0]
        points = self.editable_route(item.wire)
        pen, brush = QPen(SELECTION, 1.2), QBrush(PAPER)
        for index, (first, last) in enumerate(pairwise(points)):
            if index:
                handle = self.addRect(-4, -4, 8, 8, pen, brush)
                self.add_handle(handle, first, item, index, False)
            if abs(first[0] - last[0]) + abs(first[1] - last[1]) >= GRID:
                center = ((first[0] + last[0]) / 2, (first[1] + last[1]) / 2)
                handle = self.addEllipse(-4, -4, 8, 8, pen, brush)
                self.add_handle(handle, center, item, index, True)

    def add_handle(self, handle, position, item, index, segment):
        handle.setPos(*position)
        handle.setZValue(5)
        handle.setToolTip("Kablo parçasını taşı" if segment else "Yol noktasını taşı veya sağ tıklayarak kaldır")
        self.handles[handle] = (item, index, segment)

    def editable_route(self, wire: Wire) -> list[Point]:
        return simplify_route(self.schematic.route_points(wire), set(wire.corners))

    def cancel_route_drag(self):
        if self.route_drag is not None:
            self.update_wire(self.route_drag.item)
            self.route_drag = None

    def finish_route_drag(self):
        drag = self.route_drag
        self.route_drag = None
        if drag.result is not None and drag.result != drag.points:
            self.set_wire_route(drag.item, tuple(drag.result[1:-1]), "Kablo yolunu düzenleme")
        else:
            self.update_wire(drag.item)
            self.refresh_handles()

    def set_wire_route(self, item: WireItem, corners: tuple[Point, ...], description: str):
        old = item.wire
        updated = replace(old, corners=corners)
        index = self.schematic.wires.index(old)
        self.schematic.wires[index] = updated
        self.connections.pop(old)
        self.connections[updated] = item
        item.wire = updated
        self.update_wire(item)
        self.refresh_handles()
        self.commit_edit(description)

    def show_wire_menu(self, position: QPointF, screen_pos: QPoint) -> bool:
        hits = self.items(position)
        handle = next((item for item in hits if item in self.handles), None)
        if handle is not None:
            item, index, segment = self.handles[handle]
            corner = None if segment else index
        else:
            item = next((hit for hit in hits if isinstance(hit, (WireItem, ComponentItem, NoteItem, PinItem, JunctionItem))), None)
            if not isinstance(item, WireItem):
                return False
            corner = None

        points = self.editable_route(item.wire)
        if corner is None:
            corner = next((
                index for index, (x, y) in enumerate(points[1:-1], 1)
                if (x - position.x()) ** 2 + (y - position.y()) ** 2 <= 5 ** 2
            ), None)
        target, _ = closest_segment(position, points)
        can_add = target is not None and target[1] not in points
        self.clearSelection()
        item.setSelected(True)
        self.inspect_net(item.wire.start)
        wire = item.wire
        menu = QMenu(self.views()[0] if self.views() else None)
        routes = {}
        if can_add:
            segment, point = target
            updated = points[:segment + 1] + [point] + points[segment + 1:]
            routes[menu.addAction("Yol noktası ekle")] = tuple(updated[1:-1]), "Yol noktası ekleme"
        if corner is not None:
            updated = remove_route_corner(points, corner, set(wire.corners) - {points[corner]})
            routes[menu.addAction("Köşeyi kaldır")] = tuple(updated[1:-1]), "Kablo köşesini kaldırma"
        if wire.corners:
            routes[menu.addAction("Kablo yolunu sıfırla")] = (), "Kablo yolunu sıfırlama"
        suggest = menu.addAction("Güzergâh öner…")

        def apply_route(action):
            if action in routes and self.connections.get(wire) is item:
                self.set_wire_route(item, *routes[action])
            if action == suggest:
                QTimer.singleShot(0, lambda: self.offer_route(wire, item) if self.connections.get(wire) is item else None)

        menu.triggered.connect(apply_route)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(screen_pos)
        return True

    def offer_route(self, wire: Wire, item: WireItem):
        start, end = self.schematic.position_of(wire.start), self.schematic.position_of(wire.end)
        obstacles = []
        for part in self.parts.values():
            rect = part.mapRectToScene(part.shape().boundingRect()).adjusted(-4, -4, 4, 4)
            if any(rect.contains(QPointF(*point)) for point in (start, end)):
                continue
            obstacles.append((math.floor(rect.left()), math.floor(rect.top()), math.ceil(rect.right()), math.ceil(rect.bottom())))
        result = suggest_route(start, end, obstacles)
        if not result:
            self.hint.emit("Bu uçlar arasında boş bir güzergâh bulunamadı.")
            return
        corners = tuple(result[1:-1])
        if result == self.editable_route(wire):
            self.hint.emit("Kablo zaten önerilen güzergâhta.")
            return
        item.setPath(path_through(result))
        owner = self.views()[0] if self.views() else None
        if QMessageBox.question(owner, "Kablo güzergâhı", "Gösterilen güzergâh uygulansın mı?") == QMessageBox.StandardButton.Yes:
            self.set_wire_route(item, corners, "Önerilen kablo güzergâhı")
        else:
            self.update_wire(item)

    def add_connection(self, wire: Wire):
        item = WireItem(wire)
        self.connections[wire] = item
        self.addItem(item)
        self.update_wire(item)

    def sync_wiring(self):
        for wire in self.connections.keys() - set(self.schematic.wires):
            self.removeItem(self.connections.pop(wire))
        for ref in self.junction_items.keys() - self.schematic.junctions.keys():
            self.removeItem(self.junction_items.pop(ref))
        for wire in self.schematic.wires:
            if wire not in self.connections:
                self.add_connection(wire)
        for ref, position in self.schematic.junctions.items():
            if ref not in self.junction_items:
                item = JunctionItem(ref, position)
                self.junction_items[ref] = item
                self.addItem(item)

    def update_wire(self, item: WireItem):
        item.setPath(path_through(self.schematic.route_points(item.wire)))

    def update_component_wires(self, ref: str):
        for wire, item in self.connections.items():
            if ref in (wire.start.ref, wire.end.ref):
                self.update_wire(item)

    def rotate_selection(self):
        if self.placement_preview is not None:
            preview = self.placement_preview
            preview.component.rotation = (preview.component.rotation + 90) % 360
            preview.orient()
            return
        parts = [item for item in self.selectedItems() if isinstance(item, ComponentItem)]
        for item in parts:
            item.component.rotation = (item.component.rotation + 90) % 360
            item.orient()
            self.update_component_wires(item.component.ref)
        self.commit_edit("Döndürme")

    def mirror_selection(self, axis: str):
        for item in self.selectedItems():
            if isinstance(item, ComponentItem):
                if axis == "x":
                    item.component.mirror_x = not item.component.mirror_x
                else:
                    item.component.mirror_y = not item.component.mirror_y
                item.orient()
                self.update_component_wires(item.component.ref)
        self.commit_edit("Aynalama")

    def align_selection(self, axis: int, distribute: bool = False):
        parts = sorted(
            (item for item in self.selectedItems() if isinstance(item, ComponentItem)),
            key=lambda item: item.component.position[axis],
        )
        if len(parts) < (3 if distribute else 2):
            self.hint.emit("Bu işlem için daha fazla bileşen seç.")
            return
        first, last = parts[0].component.position[axis], parts[-1].component.position[axis]
        step = max(GRID, round((last - first) / ((len(parts) - 1) * GRID)) * GRID) if distribute else 0
        for index, item in enumerate(parts):
            position = list(item.component.position)
            position[axis] = first + index * step
            item.setPos(*snap(*position))
        self.commit_edit("Bileşenleri dağıtma" if distribute else "Bileşenleri hizalama")

    def delete_selection(self):
        items = self.selectedItems()
        if not items:
            return
        refs = {item.component.ref for item in items if isinstance(item, ComponentItem)}
        junctions = {item.endpoint.ref for item in items if isinstance(item, JunctionItem)}
        wires = {item.wire for item in items if isinstance(item, WireItem)}
        notes = {item.key for item in items if isinstance(item, NoteItem)}
        self.clear_route()
        self.cancel_route_drag()
        self.schematic.remove(refs | junctions, wires)
        self.sync_wiring()
        for ref in refs:
            self.removeItem(self.parts.pop(ref))
        for key in notes:
            del self.schematic.notes[key]
            self.removeItem(self.notes.pop(key))
        self.refresh_handles()
        self.commit_edit("Silme")

    def change_value(self, item: ComponentItem, value: str):
        item.component.value = value
        if item.component.kind == "net_label":
            item.setToolTip(value)
        item.update()
        self.commit_edit("Değer düzenleme")

    def toggle_unused(self, endpoint: Endpoint):
        if any(endpoint in wire.endpoints for wire in self.schematic.wires):
            self.hint.emit("Kablo bağlı olan bir pin kullanılmıyor olarak işaretlenemez.")
            return
        self.schematic.no_connect.symmetric_difference_update({endpoint})
        self.commit_edit("Kullanılmayan pin işareti")

    def edit_component(self, ref: str, new_ref: str, value: str, tolerance: str, part_number: str, options=None):
        part = self.schematic.components[ref]
        options = options if options is not None else part.options
        if (ref, part.value, part.tolerance, part.part_number, part.options) == (new_ref, value, tolerance, part_number, options):
            return
        other_refs = {item.casefold() for item in self.reserved_refs()}
        if ref != new_ref and new_ref.casefold() in other_refs:
            raise ValueError(f"Bu referans başka bir sayfada kullanılıyor · {new_ref}")
        self.schematic.rename_component(ref, new_ref)
        part.value, part.tolerance, part.part_number = value, tolerance, part_number
        part.options = options
        if options.package:
            for unit in self.schematic.components.values():
                if unit.options.package == options.package:
                    unit.value, unit.tolerance, unit.part_number = value, tolerance, part_number
                    unit.options = replace(unit.options, alternatives=options.alternatives, exclusions=options.exclusions)
        highlighted = self.highlight_seed
        self.draw_schematic(self.schematic)
        self.parts[new_ref].setSelected(True)
        if highlighted is not None:
            if highlighted.ref == ref:
                highlighted = Endpoint(new_ref, highlighted.pin)
            self.highlight_net(highlighted)
        self.commit_edit("Bileşen özelliklerini düzenleme")

    def wire_target_at(self, position: QPointF) -> WireTarget | None:
        view = next(iter(self.views()), None)
        scale = abs(view.transform().m11()) if view else 1.0
        radius = min(25, max(8, 12 / (scale or 1.0)))
        area = QRectF(position.x() - radius, position.y() - radius, 2 * radius, 2 * radius)
        candidates = []
        for item in self.items(area, Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            if isinstance(item, (PinItem, JunctionItem)):
                delta = item.scenePos() - position
                distance = delta.x() ** 2 + delta.y() ** 2
                if distance <= radius ** 2:
                    candidates.append((distance, item.endpoint))
        if candidates:
            return min(candidates)[1]

        hits = self.items(position)
        nearest = None
        closest_distance = math.inf
        for item in hits:
            if not isinstance(item, WireItem):
                continue
            target, distance = closest_segment(position, self.schematic.route_points(item.wire))
            if target is not None and distance < closest_distance:
                closest_distance = distance
                nearest = WireTap(item.wire, *target)

        if nearest is not None:
            for endpoint in (nearest.wire.start, nearest.wire.end):
                if self.schematic.position_of(endpoint) == nearest.position:
                    return endpoint
            # A dot at a crossing would visually imply a connection to every wire there.
            for item in self.items(QPointF(*nearest.position)):
                if isinstance(item, WireItem) and item.wire != nearest.wire:
                    points = self.schematic.route_points(item.wire)
                    if any(on_segment(nearest.position, a, b) for a, b in pairwise(points)):
                        return None
        return nearest

    def preview_route(self, position: QPointF, target: WireTarget | None):
        markers = QPainterPath()
        if self.route_start is not None:
            start = self.schematic.target_position(self.route_start)
            end = self.schematic.target_position(target) if target is not None else snap(position.x(), position.y())
            corners = self.schematic.branch_corners(self.route_start, target if target is not None else end, tuple(self.corners))
            self.preview.setPath(path_through(wire_points(start, end, corners)))
            radius = 2.6 if (
                isinstance(self.route_start, Endpoint) and self.route_start.pin
                and self.schematic.components[self.route_start.ref].kind == "net_label"
            ) else 4.8
            markers.addEllipse(QPointF(*start), radius, radius)
        if isinstance(target, WireTap) and target != self.route_start:
            markers.addEllipse(QPointF(*target.position), 4.8, 4.8)
        elif isinstance(target, Endpoint) and target != self.route_start:
            markers.addEllipse(QPointF(*self.schematic.position_of(target)), 5.8, 5.8)
        self.markers.setPath(markers)

    def route_click(self, position: QPointF, target: WireTarget | None):
        if self.route_start is None:
            if target is not None:
                self.route_start = target
                self.inspect_net(target)
                self.hint.emit("Pine, bağlantı noktasına veya kabloya tıklayarak bitir. Boş alan köşe ekler.")
        elif target is None:
            corner = snap(position.x(), position.y())
            if not self.corners or self.corners[-1] != corner:
                self.corners.append(corner)
        elif target != self.route_start:
            try:
                self.schematic.connect_route(self.route_start, target, tuple(self.corners))
            except (KeyError, ValueError) as error:
                self.hint.emit(str(error))
            else:
                self.sync_wiring()
                self.set_tool("select")
                self.commit_edit("Kablo ekleme")
                self.hint.emit("Kablo eklendi. Yolunu düzenlemek için kabloya tıkla.")
                return
        self.preview_route(position, target)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            if self.tool != "select" or self.route_drag is not None:
                self.set_tool("select")
                event.accept()
                return
            if self.show_wire_menu(event.scenePos(), event.screenPos()):
                event.accept()
                return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        position = event.scenePos()
        if self.tool == "place":
            point = snap(position.x(), position.y())
            draft = self.placement_preview.component if self.placement_preview is not None else None
            if self.placing not in self.schematic.symbols and self.placing in self.available_symbols:
                self.schematic.symbols[self.placing] = self.available_symbols[self.placing]
            if draft is not None and draft.options.package:
                names = self.schematic.components.keys() | self.schematic.junctions.keys() | self.schematic.notes.keys() | self.reserved_refs()
                if any(name.casefold() == draft.ref.casefold() for name in names):
                    self.set_tool("select")
                    self.hint.emit(f"Birim yerleştirilemedi · {draft.ref} zaten kullanılıyor.")
                    event.accept()
                    return
                part = replace(draft, position=point)
                self.schematic.components[part.ref] = part
            else:
                part = self.schematic.place(self.placing, point, self.reserved_refs())
                if draft is not None:
                    part.rotation = draft.rotation
            if part.kind in {"net_label", "sheet_port", "bus", "bus_tap"}:
                part.options = replace(part.options, scope=self.default_net_scope())
            item = self.add_part(part)
            self.set_tool("select")
            item.setSelected(True)
            self.commit_edit("Bileşen yerleştirme")
        elif self.tool == "select":
            hits = self.items(position)
            handle = next((item for item in hits if item in self.handles), None)
            if handle is not None:
                item, index, segment = self.handles[handle]
                self.route_drag = RouteDrag(item, index, segment, position, self.editable_route(item.wire))
                self.refresh_handles()
                event.accept()
                return
            pin = next((item for item in hits if isinstance(item, PinItem)), None)
            if pin is None or any(isinstance(item, (JunctionItem, NoteItem)) for item in hits):
                item = next((hit for hit in hits if isinstance(hit, (WireItem, ComponentItem, JunctionItem, NoteItem))), None)
                super().mousePressEvent(event)
                if isinstance(item, WireItem):
                    self.inspect_net(item.wire.start)
                else:
                    self.inspect_net(item.endpoint if isinstance(item, JunctionItem) else None)
                return
            self.set_tool("wire")
            self.route_click(position, pin.endpoint)
        elif self.tool == "net":
            self.inspect_net(self.wire_target_at(position))
        elif self.tool == "pcb_probe":
            pin = next((item for item in self.items(position) if isinstance(item, PinItem)), None)
            if pin is not None:
                self.pcb_probe_requested.emit(pin.endpoint)
        elif self.tool == "no_connect":
            pin = next((item for item in self.items(position) if isinstance(item, PinItem)), None)
            if pin is not None:
                self.toggle_unused(pin.endpoint)
        elif self.tool == "note":
            self.note_requested.emit(snap(position.x(), position.y()))
        else:
            self.route_click(position, self.wire_target_at(position))
        event.accept()

    def mouseReleaseEvent(self, event):
        if self.route_drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self.finish_route_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.commit_edit("Taşıma")
            self.refresh_handles()

    def mouseMoveEvent(self, event):
        if self.route_drag is not None:
            drag = self.route_drag
            delta = event.scenePos() - drag.origin
            first = drag.points[drag.index]
            shift = snap(delta.x(), delta.y())
            target = first[0] + shift[0], first[1] + shift[1]
            keep = set(drag.item.wire.corners) - {first}
            drag.result = reshape_route(drag.points, drag.index, target, drag.segment, keep) if shift != (0, 0) else drag.points
            drag.item.setPath(path_through(drag.result))
            event.accept()
            return
        if self.placement_preview is not None:
            position = event.scenePos()
            self.placement_preview.setPos(*snap(position.x(), position.y()))
            self.placement_preview.show()
        elif self.tool == "wire":
            position = event.scenePos()
            self.preview_route(position, self.wire_target_at(position))
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.tool == "select" and event.button() == Qt.MouseButton.LeftButton:
            note = next((item for item in self.items(event.scenePos()) if isinstance(item, NoteItem)), None)
            if note is not None:
                self.note_edit_requested.emit(note.key)
                event.accept()
                return
            item = next((item for item in self.items(event.scenePos()) if isinstance(item, ComponentItem)), None)
            if item is not None and (item.component.kind in {"sheet_port", "bus"} or item.component.options.source):
                self.component_open_requested.emit(item.component.ref)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, PAPER)
        step = GRID if painter.worldTransform().m11() >= 0.64 else GRID * 4
        left = math.floor(rect.left() / step) * step
        top = math.floor(rect.top() / step) * step
        painter.setPen(QPen(QColor("#d6c9a5"), 1.4))
        for x in range(left, math.ceil(rect.right()), step):
            for y in range(top, math.ceil(rect.bottom()), step):
                painter.drawPoint(QPointF(x, y))


class SchematicView(QGraphicsView):
    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.pan_position: QPoint | None = None

    def update_cursor(self, tool):
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.CrossCursor)

    def show_all(self):
        self.resetTransform()
        scene = self.scene()
        if scene.parts or scene.notes or scene.junction_items:
            bounds = QRectF()
            for item in (*scene.parts.values(), *scene.notes.values(), *scene.junction_items.values(), *scene.connections.values()):
                bounds = bounds.united(item.sceneBoundingRect())
            bounds = bounds.adjusted(-48, -56, 48, 56)
            viewport = self.viewport().size()
            scale = min(1.45, viewport.width() / bounds.width(), viewport.height() / bounds.height())
            self.scale(scale, scale)
            self.centerOn(bounds.center())
        else:
            self.centerOn(0, 0)

    def zoom(self, factor: float):
        current = self.transform().m11()
        factor = max(.25, min(4.0, current * factor)) / current
        self.scale(factor, factor)

    def wheelEvent(self, event):
        self.zoom(1.16 ** (event.angleDelta().y() / 120))
        event.accept()

    def leaveEvent(self, event):
        scene = self.scene()
        if scene is not None and scene.placement_preview is not None:
            scene.placement_preview.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.pan_position is not None:
            point = event.position().toPoint()
            delta = point - self.pan_position
            self.pan_position = point
            horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
            horizontal.setValue(horizontal.value() - delta.x())
            vertical.setValue(vertical.value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = None
            self.update_cursor(self.scene().tool)
            event.accept()
            return
        super().mouseReleaseEvent(event)
