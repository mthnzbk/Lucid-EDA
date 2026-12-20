import math
from dataclasses import dataclass, replace
from itertools import pairwise

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QPainterPath, QPen, QUndoCommand
from PySide6.QtWidgets import QInputDialog, QMenu, QMessageBox

from .graphics import PAPER, SELECTION, ComponentItem, JunctionItem, NoteItem, PinItem, WireItem
from .model import (
    Endpoint, GRID, Point, Schematic, Wire, WireTap, WireTarget, on_segment,
    remove_route_corner, reshape_route, simplify_route, snap, wire_points,
)
from .routing import suggest_route
from .wire_assist import elbow_corners, split_wire_to_labels as split_wire_helper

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



class SceneRoutingMixin:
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
        split_label = menu.addAction("Net etiketine böl…")
        suggest = menu.addAction("Güzergâh öner…")

        def apply_route(action):
            if action in routes and self.connections.get(wire) is item:
                self.set_wire_route(item, *routes[action])
            if action == split_label:
                QTimer.singleShot(0, lambda: self.split_wire_to_labels(wire) if self.connections.get(wire) is item else None)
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

    def split_wire_to_labels(self, wire: Wire):
        owner = self.views()[0] if self.views() else None
        suggested = self.net_name_resolver(wire.start) or "NET1"
        name, ok = QInputDialog.getText(owner, "Kabloyu net etiketine böl", "Net etiketi adı:", text=suggested)
        if not ok:
            return
        name = name.strip()
        if not name or len(name) > 80:
            self.hint.emit("Geçerli bir net etiketi adı girin.")
            return
        split_wire_helper(self.schematic, wire, name, self.reserved_refs(), self.default_net_scope())
        self.draw_schematic(self.schematic)
        self.commit_edit("Kabloyu net etiketine böl")

    def toggle_wire_elbow(self):
        if self.tool != "wire" or self.route_start is None:
            return
        self.wire_vertical_first = not self.wire_vertical_first
        mode = "Dikey → Yatay" if self.wire_vertical_first else "Yatay → Dikey"
        self.hint.emit(f"Kablo dirsek yönü: {mode} (Space ile değiştir)")
        if self.last_pointer_pos is not None:
            self.preview_route(self.last_pointer_pos, self.wire_target_at(self.last_pointer_pos))

    def preview_route(self, position: QPointF, target: WireTarget | None):
        self.last_pointer_pos = position
        markers = QPainterPath()
        if self.route_start is not None:
            start = self.schematic.target_position(self.route_start)
            end = self.schematic.target_position(target) if target is not None else snap(position.x(), position.y())
            corners = self.schematic.branch_corners(self.route_start, target if target is not None else end, tuple(self.corners))
            corners = elbow_corners(start, end, corners, self.wire_vertical_first)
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
                start = self.schematic.target_position(self.route_start)
                end = self.schematic.target_position(target)
                corners = elbow_corners(start, end, tuple(self.corners), self.wire_vertical_first)
                self.schematic.connect_route(self.route_start, target, corners)
            except (KeyError, ValueError) as error:
                self.hint.emit(str(error))
            else:
                self.wire_vertical_first = False
                self.sync_wiring()
                self.set_tool("select")
                self.commit_edit("Kablo ekleme")
                self.hint.emit("Kablo eklendi. Yolunu düzenlemek için kabloya tıkla.")
                return
        self.preview_route(position, target)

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
