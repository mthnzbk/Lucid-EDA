from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from math import cos, floor, hypot, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from . import model
from .autorouter import (
    ObstacleMap, autoroute, compact, copper_rules, default_priorities, hard_violations,
    keeps_connections, manual_route, pad_size, point_in_outline, reroute, rip_up_automatic, segment_distance,
)
from .model import (
    Board, MechanicalHole, PadRef, Track, Via, board_holes, board_outline, check_board, copper_layers, hole_span,
    pad_drill_span, pad_position, ratsnest, rotate_point, validate_board,
)


COPPER = {"F.Cu": QColor("#e39858"), "In1.Cu": QColor("#9ec78e"), "In2.Cu": QColor("#c786c6"), "B.Cu": QColor("#749bdc")}
ACTIVE_LAYER = {"F.Cu": "Üst bakır", "In1.Cu": "İç bakır 1", "In2.Cu": "İç bakır 2", "B.Cu": "Alt bakır"}
SURROUND = QColor("#232d35")
BOARD = QColor("#2a4844")
DRILL = QColor("#162b29")
SILK = QColor("#e1e5d3")
SELECTED = QColor("#fff09a")
AIRWIRE = QColor("#d3e2ae")
ISSUE = QColor("#ffad76")
BLOCKED = QColor("#ff8080")
ROUTER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pcb-route")


def qpoint(point):
    return QPointF(*point)


def segment_projection(point, start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return start, hypot(point[0] - start[0], point[1] - start[1])
    fraction = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    fraction = min(1.0, max(0.0, fraction))
    closest = start[0] + dx * fraction, start[1] + dy * fraction
    return closest, hypot(point[0] - closest[0], point[1] - closest[1])


def path_through(points):
    path = QPainterPath(qpoint(points[0]))
    for point in points[1:]:
        path.lineTo(qpoint(point))
    return path


def rotated_local(part, point):
    angle = radians(part.rotation)
    dx, dy = point[0] - part.x, point[1] - part.y
    return dx * cos(angle) + dy * sin(angle), -dx * sin(angle) + dy * cos(angle)


@dataclass(frozen=True)
class CopperHit:
    point: tuple[float, float]
    net: str | None


@dataclass
class Route:
    net: str
    width: float
    points: list[tuple[float, float]]
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)


@dataclass(frozen=True)
class Drag:
    kind: str
    item: object
    origin: tuple[float, float]
    index: int = -1


@dataclass(frozen=True)
class Attachment:
    net: str
    layers: tuple[str, ...]
    before: tuple[float, float]
    after: tuple[float, float]
    radius: float


def new_link(start, end, axis=None):
    if axis == 0:
        return compact((start, (start[0], end[1]), end))
    if axis == 1:
        return compact((start, (end[0], start[1]), end))
    return compact((start, end))


def track_length_axis(a, b):
    if abs(a[1] - b[1]) < 1e-8:
        return 0
    if abs(a[0] - b[0]) < 1e-8:
        return 1
    return None


def matches_attachment(track, point, attachment):
    return (track.net == attachment.net and track.layer in attachment.layers
            and hypot(point[0] - attachment.before[0], point[1] - attachment.before[1])
            <= attachment.radius + track.width / 2 + 1e-7)


def pad_distance(part, pad, point):
    center = pad_position(part, pad)
    x, y = rotate_point(point[0] - center[0], point[1] - center[1], -(pad.angle + part.rotation))
    width, height = pad_size(pad)
    if pad.shape == "circle":
        return max(0., hypot(x, y) - width / 2)
    if pad.shape == "oval":
        radius = min(width, height) / 2
        return max(0., hypot(max(0., abs(x) - max(0., width / 2 - radius)),
                            max(0., abs(y) - max(0., height / 2 - radius))) - radius)
    return hypot(max(0., abs(x) - width / 2), max(0., abs(y) - height / 2))


def move_track_attachments(tracks, anchors, orthogonal):
    changed, branches = [], []
    for track in tracks:
        relevant = [anchor for anchor in anchors if track.net == anchor.net and track.layer in anchor.layers]
        if not relevant or track.locked:
            changed.append(track)
            continue
        first, *middle, last = track.points
        start = min((anchor for anchor in relevant if matches_attachment(track, first, anchor)),
                    key=lambda anchor: hypot(first[0] - anchor.before[0], first[1] - anchor.before[1]), default=None)
        finish = min((anchor for anchor in relevant if matches_attachment(track, last, anchor)),
                     key=lambda anchor: hypot(last[0] - anchor.before[0], last[1] - anchor.before[1]), default=None)
        new_first, new_last = start.after if start else first, finish.after if finish else last
        if not (start or finish):
            points = track.points
        elif middle:
            left = new_link(new_first, middle[0], track_length_axis(first, middle[0]) if orthogonal and start else None)
            right = new_link(new_last, middle[-1], track_length_axis(last, middle[-1]) if orthogonal and finish else None)
            points = compact((*left, *middle[1:-1], *reversed(right)))
        else:
            axis = track_length_axis(first, last) if orthogonal and (start or finish) else None
            points = new_link(new_first, new_last, axis)
        if len(points) > 1:
            changed.append(replace(track, points=points))
        for anchor in relevant:
            if anchor in (start, finish):
                continue
            point, distance = min((segment_projection(anchor.before, a, b) for a, b in zip(track.points, track.points[1:])),
                                  key=lambda result: result[1])
            if distance <= anchor.radius + track.width / 2 + 1e-7 and point != anchor.after:
                branches.append(replace(track, points=(point, anchor.after)))
    return tuple((*changed, *dict.fromkeys(branches)))


class BoardEdit(QUndoCommand):
    def __init__(self, editor, before, after, label):
        super().__init__(label)
        self.editor, self.before, self.after = editor, before, after

    def redo(self):
        self.editor.show_board(self.after, notify=True)

    def undo(self):
        self.editor.show_board(self.before, notify=True)


class PcbView(QGraphicsView):
    def __init__(self, editor):
        super().__init__(QGraphicsScene(editor), editor)
        self.editor = editor
        self.setMinimumSize(640, 420)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.selection = None
        self.drag = None
        self.drag_board = None
        self.drag_point = None
        self.pan_position = None
        self.pointer = None
        self.route = None
        self.x_first = True
        self.marked_point = None
        self.pad_nets = {}
        self.airwires = ()
        self.issue_points = ()
        self.route_space = None
        self.preview_key = self.preview = None
        self.fill_cache = {}
        self.fitted = False

    @property
    def board(self):
        return self.editor.board

    @property
    def layer(self):
        return self.editor.layer.currentData()

    def pad_layers(self, pad):
        return copper_layers(self.board) if pad.drill else pad.layers

    def fit(self):
        board = QRectF(0, 0, self.board.width, self.board.height)
        self.setSceneRect(board.adjusted(-12, -12, 12, 12))
        self.fitInView(board.adjusted(-4, -4, 4, 4), Qt.AspectRatioMode.KeepAspectRatio)
        self.fitted = True

    def showEvent(self, event):
        super().showEvent(event)
        if not self.fitted:
            self.fit()

    def board_changed(self, previous):
        self.cancel_route()
        self.drag = self.drag_board = self.drag_point = None
        self.marked_point = None
        self.pad_nets = {pad: net.name for net in self.board.nets for pad in net.pads}
        self.airwires = tuple(ratsnest(self.board))
        self.fill_cache.clear()
        if self.selection:
            kind, value = self.selection
            valid = (any(part.id == value for part in self.board.parts) if kind == "part" else
                     value in {"track": self.board.tracks, "via": self.board.vias, "hole": self.board.holes}[kind])
            if not valid:
                self.selection = None
        if (previous.width, previous.height) != (self.board.width, self.board.height) or not previous.parts:
            if self.isVisible():
                self.fit()
            else:
                self.fitted = False
        self.viewport().update()

    def cursor_style(self):
        cursor = Qt.CursorShape.ArrowCursor if self.editor.mode == "select" else Qt.CursorShape.CrossCursor
        self.viewport().setCursor(cursor)

    def snap(self, point):
        grid = self.editor.grid.currentData()
        return tuple(round(value / grid) * grid for value in point)

    def snap_on_board(self, point):
        x, y = self.snap(point)
        grid = self.editor.grid.currentData()
        return min(x, floor(self.board.width / grid) * grid), min(y, floor(self.board.height / grid) * grid)

    def inside_board(self, point):
        return point_in_outline(point, board_outline(self.board))

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, SURROUND)
        board = self.drag_board or self.board
        outline = QPolygonF([qpoint(point) for point in board_outline(board)])
        edge = QPainterPath()
        edge.addPolygon(outline)
        edge.closeSubpath()
        painter.fillPath(edge, BOARD)
        painter.save()
        painter.setClipPath(edge, Qt.ClipOperation.IntersectClip)
        self.draw_grid(painter, rect.intersected(outline.boundingRect()))
        self.draw_pours(painter, self.board)
        for region in board.keepouts:
            if self.layer in region.layers or region.components:
                color = BLOCKED if self.layer in region.layers else ISSUE
                fill = QColor(color)
                fill.setAlpha(42)
                painter.setBrush(fill)
                painter.setPen(QPen(color, .16, Qt.PenStyle.DashLine))
                painter.drawPolygon(QPolygonF([qpoint(point) for point in region.points]))
        painter.restore()
        painter.strokePath(edge, QPen(QColor("#a6b6a2"), 0.2))

        parts = board.parts
        for part in parts:
            self.draw_footprint(painter, part)
        selected_track = self.selection[1] if self.selection and self.selection[0] == "track" else None
        if self.drag and self.drag.kind in {"vertex", "segment"}:
            selected_track = board.tracks[self.board.tracks.index(self.drag.item)]
        layer_order = [side for side in copper_layers(board) if side != self.layer] + [self.layer]
        for side in layer_order:
            for track in board.tracks:
                if track.layer == side:
                    self.draw_track(painter, track, track == selected_track)
        if self.editor.show_airwires.isChecked():
            priorities = set(self.editor.active_route_priorities())
            for net, start, end in self.airwires:
                priority = net in priorities
                painter.setPen(QPen(SELECTED if priority else AIRWIRE, .21 if priority else .14,
                                    Qt.PenStyle.DashLine))
                painter.drawLine(qpoint(start), qpoint(end))
        for part in parts:
            self.draw_pads(painter, part)
        for via in board.vias:
            self.draw_via(painter, via, self.selection == ("via", via))
        for hole in board_holes(board):
            self.draw_drill(painter, *hole_span(hole))
        if self.selection and self.selection[0] == "hole":
            selected = self.selection[1]
            if self.drag and self.drag.kind == "hole":
                selected = board.holes[self.board.holes.index(selected)]
            self.draw_hole_marker(painter, selected, SELECTED)
        if self.editor.mode == "hole" and self.pointer is not None:
            hole = self.hole_candidate(self.pointer)
            self.draw_hole_marker(painter, hole, SELECTED if self.inside_board((hole.x, hole.y)) else BLOCKED)
        self.draw_silk(painter, board)
        if selected_track is not None and self.editor.mode == "select" and self.drag_board is None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(SELECTED)
            size = self.pick_tolerance() * .72
            for x, y in selected_track.points[1:-1]:
                painter.drawRect(QRectF(x - size, y - size, size * 2, size * 2))
        self.draw_route(painter)
        if self.editor.show_rule_marks.isChecked():
            painter.setPen(QPen(BLOCKED, .14))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for x, y in self.issue_points:
                painter.drawEllipse(QPointF(x, y), .7, .7)
        if self.marked_point is not None:
            center = qpoint(self.marked_point)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ISSUE, 0.25))
            painter.drawEllipse(center, 2.1, 2.1)
            painter.drawLine(center + QPointF(-2.7, 0), center + QPointF(2.7, 0))
            painter.drawLine(center + QPointF(0, -2.7), center + QPointF(0, 2.7))

    def draw_pours(self, painter, board):
        fill = self.fill_cache.get(self.layer)
        if fill is None:
            fill = QPainterPath()
            for points, dark in model.pour_contours(board, self.layer):
                area = QPainterPath()
                area.addPolygon(QPolygonF([qpoint(point) for point in points]))
                area.closeSubpath()
                fill = fill.united(area) if dark else fill.subtracted(area)
            self.fill_cache[self.layer] = fill
        color = QColor(COPPER[self.layer])
        color.setAlpha(85)
        painter.fillPath(fill, color)

    def draw_silk(self, painter, board):
        side = self.layer.replace("Cu", "SilkS")
        for text in board.silk:
            if text.layer != side:
                continue
            painter.save()
            painter.translate(text.x, text.y)
            painter.rotate(text.rotation)
            font = QFont("Segoe UI")
            font.setPointSizeF(max(.3, text.size))
            painter.setFont(font)
            painter.setPen(SILK)
            painter.drawText(QPointF(0., 0.), text.text)
            painter.restore()

    def draw_grid(self, painter, bounds):
        if bounds.isEmpty():
            return
        step = self.editor.grid.currentData()
        while step * self.transform().m11() < 9:
            step *= 2
        pen = QPen(QColor("#729189"))
        pen.setCosmetic(True)
        painter.setPen(pen)
        left, right = floor(bounds.left() / step), floor(bounds.right() / step)
        top, bottom = floor(bounds.top() / step), floor(bounds.bottom() / step)
        for column in range(left + 1, right + 1):
            for row in range(top + 1, bottom + 1):
                painter.drawPoint(QPointF(column * step, row * step))

    def draw_footprint(self, painter, part):
        footprint = part.footprint
        selected = self.selection == ("part", part.id)
        painter.save()
        painter.translate(part.x, part.y)
        painter.rotate(part.rotation)
        painter.setPen(QPen(SELECTED if selected else SILK, 0.24 if selected else 0.16))
        painter.setBrush(QColor(19, 32, 29, 95))
        painter.drawRect(QRectF(-footprint.width / 2, -footprint.height / 2, footprint.width, footprint.height))
        painter.restore()
        font = QFont("Segoe UI")
        font.setPointSizeF(1.35)
        painter.setFont(font)
        painter.setPen(SELECTED if selected else SILK)
        if part.rotation % 180:
            text_y = part.y - footprint.width / 2
        else:
            text_y = part.y - footprint.height / 2
        painter.drawText(QRectF(part.x - 12, text_y - 2.3, 24, 2.1), Qt.AlignmentFlag.AlignCenter, part.ref)

    def draw_pads(self, painter, part):
        for pad in part.footprint.pads:
            point = qpoint(pad_position(part, pad))
            width, height = pad_size(pad)
            radius = max(width, height) / 2
            color = COPPER[self.layer] if self.layer in self.pad_layers(pad) else QColor(COPPER[pad.layers[0]])
            if self.layer not in self.pad_layers(pad):
                color.setAlpha(110)
            painter.setPen(QPen(DRILL, 0.13))
            painter.setBrush(color)
            painter.save()
            painter.translate(point)
            painter.rotate(part.rotation + pad.angle)
            rect = QRectF(-width / 2, -height / 2, width, height)
            if pad.shape == "rect":
                painter.drawRect(rect)
            elif pad.shape in {"oval", "roundrect"}:
                corner = min(width, height) / 2 if pad.shape == "oval" else pad.radius
                painter.drawRoundedRect(rect, corner, corner, Qt.SizeMode.AbsoluteSize)
            else:
                painter.drawEllipse(rect)
            painter.restore()
            if pad.drill > 0:
                self.draw_drill(painter, *pad_drill_span(part, pad))
            if self.transform().m11() > 12:
                font = QFont("Segoe UI")
                font.setPointSizeF(0.75)
                painter.setFont(font)
                painter.setPen(SILK)
                painter.drawText(QRectF(point.x() - 2, point.y() + radius, 4, 1.35), Qt.AlignmentFlag.AlignCenter, pad.number)

    def draw_drill(self, painter, start, end, diameter):
        if start == end:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(DRILL)
            painter.drawEllipse(qpoint(start), diameter / 2, diameter / 2)
        else:
            painter.setPen(QPen(DRILL, diameter, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(qpoint(start), qpoint(end))

    def draw_hole_marker(self, painter, hole, color):
        start, end, diameter = hole_span(hole)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, .15, Qt.PenStyle.DashLine))
        if start == end:
            painter.drawEllipse(qpoint(start), diameter / 2, diameter / 2)
        else:
            stroke = QPainterPathStroker()
            stroke.setCapStyle(Qt.PenCapStyle.RoundCap)
            stroke.setWidth(diameter)
            painter.drawPath(stroke.createStroke(path_through((start, end))))
        painter.drawLine(QPointF(hole.x - .3, hole.y), QPointF(hole.x + .3, hole.y))
        painter.drawLine(QPointF(hole.x, hole.y - .3), QPointF(hole.x, hole.y + .3))

    def draw_via(self, painter, via, selected=False):
        point = QPointF(via.x, via.y)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(SELECTED if selected else QColor("#e5bc83"))
        painter.drawEllipse(point, via.diameter / 2, via.diameter / 2)
        painter.setBrush(DRILL)
        painter.drawEllipse(point, via.drill / 2, via.drill / 2)

    def draw_track(self, painter, track, selected=False, preview=False, blocked=False):
        color = QColor(BLOCKED if blocked else SELECTED if selected else COPPER[track.layer])
        if not selected and track.layer != self.layer:
            color.setAlpha(135)
        style = Qt.PenStyle.DashLine if preview else Qt.PenStyle.SolidLine
        painter.setPen(QPen(color, track.width, style, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path_through(track.points))

    def draw_route(self, painter):
        if self.route is None:
            return
        for track in self.route.tracks:
            self.draw_track(painter, track)
        for via in self.route.vias:
            self.draw_via(painter, via)
        points = tuple(self.route.points)
        allowed = True
        if self.pointer and self.inside_board(self.pointer):
            target = self.copper_at(self.pointer)
            point = target.point if target else self.snap_on_board(self.pointer)
            points, allowed = self.route_plan(point)
        if len(points) > 1:
            self.draw_track(painter, Track(self.route.net, self.layer, self.route.width, points), preview=True,
                            blocked=not allowed)
        if not allowed:
            painter.setPen(QPen(BLOCKED, .18))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(qpoint(points[-1]), .65, .65)

    def pick_tolerance(self):
        return min(1.3, max(0.16, 4 / max(self.transform().m11(), 1)))

    def track_at(self, point):
        tolerance = self.pick_tolerance()
        for track in reversed(self.board.tracks):
            if track.layer != self.layer:
                continue
            best, distance = min(
                (segment_projection(point, start, end) for start, end in zip(track.points, track.points[1:])),
                key=lambda result: result[1],
            )
            if distance <= tolerance + track.width / 2:
                return track, best
        return None

    def via_at(self, point):
        tolerance = self.pick_tolerance()
        for via in reversed(self.board.vias):
            if hypot(via.x - point[0], via.y - point[1]) <= tolerance + via.diameter / 2:
                return via
        return None

    def hole_at(self, point):
        tolerance = self.pick_tolerance()
        for hole in reversed(self.board.holes):
            start, end, diameter = hole_span(hole)
            if segment_projection(point, start, end)[1] <= diameter / 2 + tolerance:
                return hole
        return None

    def copper_at(self, point):
        tolerance = self.pick_tolerance()
        best = None
        for part in self.board.parts:
            for pad in part.footprint.pads:
                center = pad_position(part, pad)
                distance = hypot(point[0] - center[0], point[1] - center[1])
                if pad_distance(part, pad, point) <= tolerance and (best is None or distance < best[0]):
                    pad_ref = PadRef(part.id, pad.number)
                    best = distance, CopperHit(center, self.pad_nets.get(pad_ref) if self.layer in self.pad_layers(pad) else None)
        if best is not None:
            return best[1]
        if via := self.via_at(point):
            return CopperHit((via.x, via.y), via.net)
        if hit := self.track_at(point):
            track, projected = hit
            return CopperHit(projected, track.net)
        return None

    def part_at(self, point):
        for part in reversed(self.board.parts):
            x, y = rotated_local(part, point)
            if abs(x) <= part.footprint.width / 2 + 0.3 and abs(y) <= part.footprint.height / 2 + 0.3:
                return part
            for pad in part.footprint.pads:
                if pad_distance(part, pad, point) <= .3:
                    return part
        return None

    def drill_at(self, position, diameter):
        for part in self.board.parts:
            for pad in part.footprint.pads:
                if pad.drill <= 0:
                    continue
                start, end, drill = pad_drill_span(part, pad)
                if segment_distance(position, position, start, end) < (drill + diameter) / 2:
                    return True
        return (any(hypot(via.x - position[0], via.y - position[1]) < (via.drill + diameter) / 2 for via in self.board.vias)
                or any(segment_distance(position, position, start, end) < (drill + diameter) / 2
                       for start, end, drill in map(hole_span, board_holes(self.board))))

    def hole_candidate(self, point):
        x, y = self.snap(point)
        diameter = self.editor.hole_diameter.value()
        length = max(diameter, self.editor.slot_length.value()) if self.editor.hole_shape.currentData() else 0.
        return MechanicalHole(x, y, diameter, length, self.editor.slot_angle.currentData() if length else 0)

    def put_hole(self, point):
        hole = self.hole_candidate(point)
        candidate = replace(self.board, holes=(*self.board.holes, hole))
        if self.editor.commit_route_edit((candidate,), "Montaj deliği ekle"):
            self.selection = ("hole", hole)
            self.editor.hint(f"Ø{hole.diameter:g} mm montaj deliği eklendi. Devam etmek için karta tıklayın, çıkmak için Esc.")

    @staticmethod
    def link_track(board, net, layer, start, end, *, automatic=False):
        return Track(net, layer, copper_rules(board, net)[0], (start, end), automatic=automatic)

    def moved_part(self, original, part, orthogonal=True):
        parts = tuple(part if previous.id == part.id else previous for previous in self.board.parts)
        anchors, links = [], []
        for pad in part.footprint.pads:
            before, after = pad_position(original, pad), pad_position(part, pad)
            net = self.pad_nets.get(PadRef(part.id, pad.number))
            if before == after or net is None:
                continue
            anchors.append(Attachment(net, self.pad_layers(pad), before, after, min(pad_size(pad)) / 2))
            for via in self.board.vias:
                position = via.x, via.y
                if via.net == net and pad_distance(original, pad, position) <= via.diameter / 2 and position != after:
                    links.append(self.link_track(self.board, net, pad.layers[0], after, position, automatic=via.automatic))
        tracks = move_track_attachments(self.board.tracks, anchors, orthogonal)
        return replace(self.board, parts=parts, tracks=(*tracks, *links))

    def replace_part(self, part, label):
        old = next(previous for previous in self.board.parts if previous.id == part.id)
        choices = (self.moved_part(old, part), self.moved_part(old, part, False))
        return self.editor.commit_part_move(choices, part, label)

    def moved_via(self, via, position, orthogonal=True):
        updated = replace(via, x=position[0], y=position[1], automatic=False)
        vias = tuple(updated if item == via else item for item in self.board.vias)
        anchor = Attachment(via.net, copper_layers(self.board), (via.x, via.y), position, via.diameter / 2)
        tracks = move_track_attachments(self.board.tracks, (anchor,), orthogonal)
        links = []
        for part in self.board.parts:
            for pad in part.footprint.pads:
                center = pad_position(part, pad)
                if (center != position and self.pad_nets.get(PadRef(part.id, pad.number)) == via.net
                        and pad_distance(part, pad, anchor.before) <= via.diameter / 2):
                    links.append(self.link_track(self.board, via.net, pad.layers[0], center, position))
        return replace(self.board, tracks=(*tracks, *links), vias=vias)

    def rotate_selected(self):
        if not self.selection or self.selection[0] != "part":
            self.editor.hint("Döndürmek için bir bileşen seçin.")
            return
        part = next(item for item in self.board.parts if item.id == self.selection[1])
        self.replace_part(replace(part, rotation=(part.rotation + 90) % 360), "PCB bileşenini döndür")

    def delete_selected(self):
        if not self.selection:
            return
        kind, value = self.selection
        if kind in ("track", "via") and value.locked:
            self.editor.hint("Silmek için önce bakır kilidini açın.")
            return
        if kind == "track":
            items = list(self.board.tracks)
            items.remove(value)
            board = replace(self.board, tracks=tuple(items))
            self.editor.commit(board, "PCB yolunu kaldır")
        elif kind == "via":
            items = list(self.board.vias)
            items.remove(value)
            board = replace(self.board, vias=tuple(items))
            self.editor.commit(board, "Via kaldır")
        elif kind == "hole":
            items = list(self.board.holes)
            items.remove(value)
            self.editor.commit(replace(self.board, holes=tuple(items)), "Montaj deliğini kaldır")

    def route_plan(self, end):
        start = self.route.points[-1]
        grid = self.editor.grid.currentData()
        angle = self.editor.route_angle.currentData()
        key = (self.layer, start, end, grid, self.x_first, self.route.width, angle)
        if key != self.preview_key:
            self.preview = manual_route(self.route_space, self.layer, start, end, self.route.width, grid,
                                        x_first=self.x_first, angle=angle)
            self.preview_key = key
        points, allowed = self.preview
        return compact((*self.route.points[:-1], *points)), allowed

    def route_blocker(self, points):
        return next((reason for a, b in zip(points, points[1:])
                     if (reason := self.route_space.blocker(self.layer, a, b, self.route.width / 2))), None)

    def route_click(self, point):
        target = self.copper_at(point)
        if self.route is None:
            if target is None or target.net is None:
                self.editor.hint("Başlamak için etkin katmanda bir nete bağlı pad, via veya bakır yol seçin.")
                return
            width, clearance = copper_rules(self.board, target.net, self.editor.track_width.value())
            self.route = Route(target.net, width, [target.point])
            self.route_space = ObstacleMap(self.board, target.net, clearance)
            self.editor.hint(f"{target.net} · Köşe eklemek için boş alana tıklayın. V katman değiştirir.")
        elif target and target.net != self.route.net:
            obstacle = target.net or "Bağlı olmayan veya başka katmandaki pad"
            self.editor.hint(f"{obstacle} hedefi {self.route.net} netine bağlanamaz.")
        else:
            points, allowed = self.route_plan(target.point if target else self.snap_on_board(point))
            if not allowed:
                reason = self.route_blocker(points)
                self.editor.hint(f"Yolu engelliyor · {reason}." if reason else
                                 "Bu noktaya etkin katmanda kurallara uygun yol bulunamadı.")
                self.viewport().update()
                return
            if target and (len(points) > 1 or self.route.tracks):
                current = (Track(self.route.net, self.layer, self.route.width, points),) if len(points) > 1 else ()
                tracks = (*self.board.tracks, *self.route.tracks, *current)
                vias = (*self.board.vias, *self.route.vias)
                if self.editor.commit_route_edit((replace(self.board, tracks=tracks, vias=vias),), "PCB yolu çiz"):
                    self.editor.hint("Yol eklendi. Bir sonraki yol için bağlı bir pad seçin.")
            else:
                self.route.points[:] = points
        self.viewport().update()

    def put_via(self, point):
        if self.route is not None:
            position = self.snap_on_board(point)
            via = Via(self.route.net, *position, diameter=self.route_space.via_diameter,
                      drill=self.route_space.via_drill)
            if self.via_at(position) or any((via.x, via.y) == position for via in self.route.vias):
                self.editor.hint("Bu konumda zaten via var.")
                return
            if self.drill_at(position, via.drill):
                self.editor.hint("Via konumu mevcut bir delikle çakışıyor.")
                return
            points, allowed = self.route_plan(position)
            hit = self.copper_at(position)
            if hit is not None and hit.net != self.route.net:
                self.editor.hint("Via için bu nete ait bir konum veya boş alan seçin.")
                return
            if not allowed or not self.route_space.can_switch(position):
                reason = self.route_blocker(points) if not allowed else next((reason for side in copper_layers(self.board)
                    if (reason := self.route_space.blocker(side, position, position, via.diameter / 2))), None)
                self.editor.hint(f"Via konumunu engelliyor · {reason}." if reason else
                                 "Via için yol veya mevcut deliklerle gereken açıklık sağlanamadı.")
                return
            if len(points) > 1:
                self.route.tracks.append(Track(self.route.net, self.layer, self.route.width, points))
            self.route.vias.append(via)
            self.route_space.drills.append((position, position, via.drill / 2))
            self.route.points[:] = [position]
            layers = copper_layers(self.board)
            self.editor.change_layer(layers[(layers.index(self.layer) + 1) % len(layers)], keep_route=True)
            self.editor.hint(f"{self.route.net} · Via eklendi. {ACTIVE_LAYER[self.layer]} katmanında devam edin.")
        else:
            hit = self.copper_at(point)
            if hit is None or hit.net is None or self.via_at(hit.point) is not None:
                self.editor.hint("Via eklemek için bir nete ait bakır yol veya pad seçin.")
                return
            _, clearance = copper_rules(self.board, hit.net)
            space = ObstacleMap(self.board, hit.net, clearance)
            via = Via(hit.net, *hit.point, diameter=space.via_diameter, drill=space.via_drill)
            if self.drill_at(hit.point, via.drill):
                self.editor.hint("Via konumu mevcut bir delikle çakışıyor.")
                return
            self.editor.commit_route_edit((replace(self.board, vias=(*self.board.vias, via)),), "Via ekle")
        self.viewport().update()

    def cancel_route(self):
        self.route = None
        self.route_space = None
        self.preview_key = self.preview = None
        self.viewport().setToolTip("")
        self.viewport().update()

    def select_at(self, point):
        self.marked_point = None
        hole = self.hole_at(point)
        part = self.part_at(point) if hole is None else None
        if hole is not None:
            self.selection = ("hole", hole)
            self.drag = Drag("hole", hole, point)
            self.editor.hint(f"Ø{hole.diameter:g} mm montaj deliği · Taşımak için sürükleyin, kaldırmak için Delete.")
        elif part is not None:
            self.selection = ("part", part.id)
            self.drag = Drag("part", part, point)
            self.editor.hint(f"{part.ref} · {part.value} · {part.footprint.name} · {part.x:.2f}, {part.y:.2f} mm")
        elif via := self.via_at(point):
            self.selection = ("via", via)
            self.drag = None if via.locked else Drag("via", via, point)
            self.editor.hint(f"{via.net} · Via · ⌀{via.diameter:.2f} mm · Taşımak için sürükleyin.")
        elif hit := self.track_at(point):
            track, _ = hit
            self.selection = ("track", track)
            tolerance = self.pick_tolerance() * 1.4
            corners = [(hypot(x - point[0], y - point[1]), i) for i, (x, y) in enumerate(track.points[1:-1], 1)]
            distance, index = min(corners, default=(float("inf"), -1))
            if distance <= tolerance:
                self.drag = Drag("vertex", track, point, index)
            else:
                segment = min(enumerate(zip(track.points, track.points[1:])),
                              key=lambda entry: segment_projection(point, *entry[1])[1])[0]
                self.drag = Drag("segment", track, point, segment)
            self.editor.hint(f"{track.net} · {ACTIVE_LAYER[track.layer]} · {track.width:.2f} mm · Köşe veya yol parçasını sürükleyin.")
            if track.locked:
                self.drag = None
        else:
            self.selection = None
            self.drag = None
            self.editor.hint("Bileşenleri sürükleyin. Yol çizmek için Y tuşuna basın.")
        self.editor.part_selected.emit(part)
        if self.selection and self.selection[0] in ("track", "via") and self.selection[1].locked:
            self.editor.hint("Seçili bakır kilitli. Düzenlemek için kilidi açın.")

    def moved_track(self, drag, delta):
        track, index = drag.item, drag.index
        points = track.points
        if drag.kind == "vertex":
            x, y = points[index]
            updated = compact((*points[:index], (x + delta[0], y + delta[1]), *points[index + 1:]))
        else:
            a, b = points[index:index + 2]
            axis = track_length_axis(a, b)
            if axis is not None:
                delta = (0., delta[1]) if axis == 0 else (delta[0], 0.)
            if not any(delta):
                return self.board
            start, end = a if index == 0 else None, b if index + 1 == len(points) - 1 else None
            shifted = tuple((p[0] + delta[0], p[1] + delta[1]) for p in (a, b))
            updated = compact((*points[:index], *((start,) if start else ()), *shifted,
                               *((end,) if end else ()), *points[index + 2:]))
        if len(updated) < 2:
            return self.board
        position = self.board.tracks.index(track)
        tracks = (*self.board.tracks[:position], replace(track, points=updated, automatic=False), *self.board.tracks[position + 1:])
        return replace(self.board, tracks=tracks)

    def drag_candidate(self, drag, delta, orthogonal=True):
        if not any(delta):
            return self.board
        item = drag.item
        if drag.kind == "part":
            updated = replace(item, x=item.x + delta[0], y=item.y + delta[1])
            return self.moved_part(item, updated, orthogonal)
        if drag.kind == "via":
            return self.moved_via(item, (item.x + delta[0], item.y + delta[1]), orthogonal)
        if drag.kind == "hole":
            moved = replace(item, x=item.x + delta[0], y=item.y + delta[1])
            return replace(self.board, holes=tuple(moved if hole == item else hole for hole in self.board.holes))
        return self.moved_track(drag, delta)

    def cancel_drag(self):
        self.drag = self.drag_board = self.drag_point = None
        self.viewport().update()

    def scene_point(self, event):
        point = self.mapToScene(event.position().toPoint())
        return point.x(), point.y()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.RightButton and self.route is not None:
            self.cancel_route()
            self.editor.hint("Yol çizimi iptal edildi.")
        elif event.button() == Qt.MouseButton.RightButton and self.drag is not None:
            self.cancel_drag()
        elif event.button() == Qt.MouseButton.RightButton and self.editor.mode == "hole":
            self.editor.set_mode("select")
        elif event.button() == Qt.MouseButton.LeftButton:
            point = self.scene_point(event)
            self.pointer = point
            if self.editor.mode == "select":
                self.select_at(point)
            elif self.editor.mode == "hole":
                self.put_hole(point)
            elif self.inside_board(point):
                if self.editor.mode == "route":
                    self.route_click(point)
                else:
                    self.put_via(point)
        else:
            super().mousePressEvent(event)
            return
        event.accept()
        self.viewport().update()

    def mouseMoveEvent(self, event):
        if self.pan_position is not None:
            position = event.position().toPoint()
            delta = position - self.pan_position
            self.pan_position = position
            horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
            horizontal.setValue(horizontal.value() - delta.x())
            vertical.setValue(vertical.value() - delta.y())
        else:
            self.pointer = self.scene_point(event)
            if self.drag is not None:
                delta = self.snap(tuple(a - b for a, b in zip(self.pointer, self.drag.origin)))
                if delta != self.drag_point:
                    self.drag_point = delta
                    self.drag_board = self.drag_candidate(self.drag, delta)
            elif self.route is not None and self.inside_board(self.pointer):
                target = self.copper_at(self.pointer)
                points, allowed = self.route_plan(target.point if target else self.snap_on_board(self.pointer))
                if target is not None and target.net != self.route.net:
                    reason = f"{target.net} farklı bir net." if target.net else "Hedef pad bu katmana bağlı değil."
                else:
                    reason = "" if allowed else (self.route_blocker(points) or "Kurallara uygun yol bulunamadı.")
                if self.viewport().toolTip() != reason:
                    self.viewport().setToolTip(reason)
            elif self.route is not None:
                self.viewport().setToolTip("İmleç kart sınırının dışında.")
            self.viewport().update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.pan_position = None
            self.cursor_style()
        elif event.button() == Qt.MouseButton.LeftButton and self.drag is not None:
            drag, board, delta = self.drag, self.drag_board, self.drag_point
            self.cancel_drag()
            if board is not None and board != self.board and delta is not None:
                label = {"part": "PCB bileşenini taşı", "via": "Via taşı", "vertex": "Yol köşesini taşı",
                         "segment": "Yol parçasını taşı", "hole": "Montaj deliğini taşı"}[drag.kind]
                choices = (board, self.drag_candidate(drag, delta, False)) if drag.kind in {"part", "via"} else (board,)
                if drag.kind == "part":
                    updated = next(part for part in board.parts if part.id == drag.item.id)
                    self.editor.commit_part_move(choices, updated, label)
                else:
                    category = drag.kind if drag.kind in {"via", "hole"} else "track"
                    collection = {"via": "vias", "hole": "holes", "track": "tracks"}[category]
                    index = getattr(self.board, collection).index(drag.item)
                    if self.editor.commit_route_edit(choices, label):
                        self.selection = (category, getattr(self.board, collection)[index])
        else:
            super().mouseReleaseEvent(event)
            return
        event.accept()
        self.viewport().update()

    def leaveEvent(self, event):
        self.pointer = None
        self.viewport().update()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        if not event.angleDelta().y():
            event.ignore()
            return
        scale = self.transform().m11()
        target = min(65, max(0.35, scale * 1.2 ** (event.angleDelta().y() / 120)))
        self.scale(target / scale, target / scale)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and self.route:
            self.x_first = not self.x_first
            self.viewport().update()
        elif event.key() == Qt.Key.Key_V and self.route:
            if self.pointer and self.inside_board(self.pointer):
                self.put_via(self.pointer)
            else:
                self.editor.hint("Via eklemek için imleci kart üzerinde bir konuma getirin.")
        else:
            action = {
                Qt.Key.Key_Escape: lambda: self.editor.set_mode("select"),
                Qt.Key.Key_Y: lambda: self.editor.set_mode("route"),
                Qt.Key.Key_V: lambda: self.editor.set_mode("via"),
                Qt.Key.Key_H: lambda: self.editor.set_mode("hole"),
                Qt.Key.Key_F: self.fit,
                Qt.Key.Key_R: self.rotate_selected,
                Qt.Key.Key_Delete: self.delete_selected,
            }.get(event.key())
            if action is None or event.modifiers() != Qt.KeyboardModifier.NoModifier:
                super().keyPressEvent(event)
                return
            action()
        event.accept()


class PcbEditor(QWidget):
    board_changed = Signal(object)
    part_selected = Signal(object)
    sync_requested = Signal()
    export_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.board = Board()
        self.history = QUndoStack(self)
        self.history.setUndoLimit(120)
        self.route_future = None
        self.route_base = None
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
        self.route_angle.addItem("45°", 45)
        self.route_angle.addItem("90°", 90)
        self.show_airwires = QPushButton("Hatları göster")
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
        self.hint("Baskı devreye bileşen aktarmak için Şemadan güncelle düğmesine basın.")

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
        self.hint(f"{part.ref}.{pad_number}" + (f" · {net}" if net else ""))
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
        sync = QPushButton("Şemadan güncelle")
        sync.clicked.connect(self.sync_requested.emit)
        row.addWidget(sync)
        self.mode_buttons = {}
        for mode, label in (("select", "Seç"), ("route", "Yol [Y]"), ("via", "Via [V]"), ("hole", "Montaj deliği [H]")):
            action = QPushButton(label)
            action.setCheckable(True)
            action.setChecked(mode == self.mode)
            action.clicked.connect(lambda _checked=False, key=mode: self.set_mode(key))
            row.addWidget(action)
            self.mode_buttons[mode] = action
        rotate = QPushButton("Döndür [R]")
        rotate.clicked.connect(self.view.rotate_selected)
        row.addWidget(rotate)
        fit = QPushButton("Sığdır [F]")
        fit.clicked.connect(self.view.fit)
        row.addWidget(fit)
        row.addWidget(self.layer)
        row.addWidget(self.show_airwires)
        self.auto_route_button = QPushButton("Otomatik yol")
        self.auto_route_button.clicked.connect(lambda: self.start_autoroute())
        row.addWidget(self.auto_route_button)
        priorities = QPushButton("Yol öncelikleri…")
        priorities.clicked.connect(self.choose_route_priorities)
        row.addWidget(priorities)
        row.addStretch()
        export = QPushButton("Gerber ve delik dosyaları…")
        export.clicked.connect(self.export_requested.emit)
        row.addWidget(export)
        return row

    def inspector(self):
        pane = QFrame()
        pane.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        pane.setMinimumWidth(250)
        pane.setMaximumWidth(325)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(6, 2, 0, 0)
        layout.addWidget(QLabel("Kart ve yol ölçüleri"))
        form = QFormLayout()
        self.width = self.spin(1, 9999, self.board.width, 1)
        self.height = self.spin(1, 9999, self.board.height, 1)
        form.addRow("Genişlik", self.width)
        form.addRow("Yükseklik", self.height)
        form.addRow("Izgara", self.grid)
        form.addRow("Yol genişliği", self.track_width)
        form.addRow("Yol köşeleri", self.route_angle)
        layout.addLayout(form)
        self.apply_outline = QPushButton("Kart sınırını uygula")
        self.apply_outline.clicked.connect(self.resize_outline)
        layout.addWidget(self.apply_outline)
        self.hole_settings = QWidget()
        hole_form = QFormLayout(self.hole_settings)
        hole_form.setContentsMargins(0, 0, 0, 0)
        self.hole_shape = QComboBox()
        self.hole_shape.addItem("Yuvarlak", False)
        self.hole_shape.addItem("Oval yuva", True)
        self.hole_diameter = self.spin(.1, 100, 3.2, .1)
        self.slot_length = self.spin(.1, 100, 5., .1)
        self.slot_angle = QComboBox()
        for degrees in (0, 90):
            self.slot_angle.addItem(f"{degrees}°", degrees)
        hole_form.addRow("Delik biçimi", self.hole_shape)
        hole_form.addRow("Çap", self.hole_diameter)
        hole_form.addRow("Yuva boyu", self.slot_length)
        hole_form.addRow("Yuva açısı", self.slot_angle)
        self.hole_shape.currentIndexChanged.connect(self.update_hole_settings)
        self.hole_diameter.valueChanged.connect(self.update_hole_settings)
        self.slot_length.valueChanged.connect(lambda _: self.view.viewport().update())
        self.slot_angle.currentIndexChanged.connect(lambda _: self.view.viewport().update())
        self.update_hole_settings()
        self.hole_settings.hide()
        layout.addWidget(self.hole_settings)
        self.reroute_button = QPushButton("Seçili netleri yeniden döşe…")
        self.reroute_button.clicked.connect(self.choose_reroute_nets)
        layout.addWidget(self.reroute_button)
        lock = QPushButton("Seçili yol / via kilidini değiştir")
        lock.clicked.connect(self.toggle_copper_lock)
        layout.addWidget(lock)
        self.drc_summary = QLabel()
        self.drc_summary.setWordWrap(True)
        layout.addWidget(self.drc_summary)
        layout.addWidget(QLabel("Kart kontrolü"))
        self.show_rule_marks = QPushButton("Kural işaretleri")
        self.show_rule_marks.setCheckable(True)
        self.show_rule_marks.setChecked(True)
        self.show_rule_marks.toggled.connect(lambda _: self.view.viewport().update())
        layout.addWidget(self.show_rule_marks)
        self.violations = QListWidget()
        self.violations.setWordWrap(True)
        self.violations.currentItemChanged.connect(self.locate_violation)
        layout.addWidget(self.violations, 1)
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
        self.hint({
            "select": "Bileşen, delik, via ve yol köşelerini sürükleyin. Seçili yolu, via'yı veya deliği Delete ile kaldırabilirsiniz.",
            "route": "Bağlı bir pad ile başlayın. Boş alana tıklamak köşe ekler. Boşluk tuşu köşe yönünü değiştirir.",
            "via": "Via eklemek için mevcut bakır yol veya pad üzerine tıklayın.",
            "hole": "Delik biçimini ve çapını ayarlayıp kartta yerini seçin. Esc seçme aracına döner.",
        }[mode])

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
        selected = self.view.selection
        if selected is None or selected[0] not in ("track", "via"):
            self.hint("Önce bir yol veya via seçin.")
            return
        kind, item = selected
        field = "tracks" if kind == "track" else "vias"
        items = list(getattr(self.board, field))
        index = items.index(item)
        items[index] = replace(item, locked=not item.locked)
        if self.commit(replace(self.board, **{field: tuple(items)}), "Bakır kilidini değiştir"):
            self.view.selection = kind, items[index]
            self.view.viewport().update()
            self.hint("Seçili bakır kilitlendi." if items[index].locked else "Seçili bakırın kilidi açıldı.")

    def layer_selected(self, _index):
        if self.view.route is not None:
            self.view.cancel_route()
            self.hint("Katman değişti. Çizim sırasında V ile via ekleyerek diğer katmana geçebilirsiniz.")
        self.view.viewport().update()

    def resize_outline(self):
        board = replace(self.board, width=self.width.value(), height=self.height.value())
        self.commit(board, "PCB kart sınırını düzenle")

    def active_route_priorities(self):
        names = {net.name for net in self.board.nets}
        if self.board.route_priorities is None:
            return default_priorities(names)
        return tuple(net for net in self.board.route_priorities if net in names)

    def choose_route_priorities(self):
        counts = {}
        for net, _, _ in self.view.airwires:
            counts[net] = counts.get(net, 0) + 1
        if not self.board.nets:
            self.hint("Yol önceliği belirlemek için önce şemadan bağlantı aktarın.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Otomatik yol öncelikleri")
        dialog.resize(390, 420)
        layout = QVBoxLayout(dialog)
        instruction = QLabel("Öncelikli netleri işaretleyin ve sıralamak için sürükleyin.")
        instruction.setWordWrap(True)
        layout.addWidget(instruction)
        nets = QListWidget()
        nets.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        nets.setDefaultDropAction(Qt.DropAction.MoveAction)
        layout.addWidget(nets)
        current = self.active_route_priorities()
        remaining = sorted(net.name for net in self.board.nets if net.name not in current)
        for net in (*current, *remaining):
            item = QListWidgetItem(f"{net}  ·  {counts.get(net, 0)} açık bağlantı", nets)
            item.setData(Qt.ItemDataRole.UserRole, net)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if net in current else Qt.CheckState.Unchecked)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Uygula")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            priorities = tuple(nets.item(row).data(Qt.ItemDataRole.UserRole) for row in range(nets.count())
                               if nets.item(row).checkState() == Qt.CheckState.Checked)
            self.commit(replace(self.board, route_priorities=priorities), "Otomatik yol önceliklerini değiştir")

    def choose_reroute_nets(self):
        if not self.board.nets or self.route_future is not None:
            self.hint("Yeniden döşemek için kartta net bulunmalı ve süren yol araması bitmeli.")
            return
        selected = self.view.selection
        suggested = {selected[1].net} if selected and selected[0] in {"track", "via"} else set()
        if part := self.selected_part:
            suggested.update(net.name for net in self.board.nets if any(pad.part == part.id for pad in net.pads))
        dialog = QDialog(self)
        dialog.setWindowTitle("Netleri yeniden döşe")
        dialog.resize(390, 420)
        layout = QVBoxLayout(dialog)
        description = QLabel("Seçtiğiniz netlerin otomatik yolları yeniden hesaplanır. Elle çizilen yollar korunur.")
        description.setWordWrap(True)
        layout.addWidget(description)
        checklist = QListWidget()
        for net in sorted(item.name for item in self.board.nets):
            row = QListWidgetItem(net, checklist)
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(Qt.CheckState.Checked if net in suggested else Qt.CheckState.Unchecked)
        layout.addWidget(checklist, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Yeniden döşe")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            nets = frozenset(checklist.item(row).text() for row in range(checklist.count())
                             if checklist.item(row).checkState() == Qt.CheckState.Checked)
            if nets:
                self.start_autoroute(nets)
            else:
                self.hint("Yeniden döşemek için en az bir net işaretleyin.")

    def start_autoroute(self, nets=None):
        if self.route_future is not None:
            return
        if nets is None and not self.view.airwires:
            selected = self.view.selection
            affected = {selected[1].net} if selected and selected[0] in {"track", "via"} else set()
            if part := self.selected_part:
                affected.update(net.name for net in self.board.nets if any(pad.part == part.id for pad in net.pads))
            nets = frozenset(item.net for item in (*self.board.tracks, *self.board.vias)
                             if item.net in affected and item.automatic and not item.locked)
            if not nets:
                self.hint("Açık bağlantı yok. Yeniden hesaplamak için otomatik bir yol veya bağlı bileşen seçin.")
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
            self.hint("Açık bağlantılar için yol aranıyor…")
            self.route_future = ROUTER.submit(autoroute, self.route_base, **options)
        else:
            self.hint("Seçilen netler için yeniden yol aranıyor…")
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
            self.hint("PCB değiştiği için hesaplanan otomatik yollar uygulanmadı.")
            return
        try:
            result = future.result()
        except (ValueError, RuntimeError) as error:
            self.hint(f"Otomatik yol tamamlanamadı · {error}")
            return
        if result.board != self.board:
            label = "Seçili netleri yeniden döşe" if nets is not None else "Otomatik PCB yollarını ekle"
            self.commit(result.board, label)
        message = (f"{result.completed} bağlantı döşendi · {result.remaining} açık bağlantı kaldı · "
                   f"otomatik yollar {result.automatic_length_mm:.1f} mm · {result.automatic_via_count} via.")
        if result.limited:
            message += " Bu turdaki arama sınırına ulaşıldı."
        if result.remaining:
            counts = {}
            for net, _, _ in self.view.airwires:
                if nets is None or net in nets:
                    counts[net] = counts.get(net, 0) + 1
            summary = ", ".join(f"{net} ({count})" for net, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:5])
            message += f" Açık netler · {summary}" + (" ve diğerleri." if len(counts) > 5 else ".")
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
        reason = "Başka bir konum seçin."
        for trial in (*candidates, moved):
            candidate = rip_up_automatic(model.clear_automatic_copper_at_part(trial, part.id), affected)
            issues = hard_violations(candidate) - old_issues
            if issues:
                reason = min(issues, key=lambda item: (item[0] != "short", item[1]))[1]
                continue
            if not keeps_connections(old_manual, manual_islands(candidate)):
                reason = "Bu konum elle döşenmiş bir bağlantıyı kesiyor."
                continue
            routed = autoroute(candidate, only_nets=affected, seconds=1.4, max_wires=24,
                               width=self.track_width.value(), grid=self.grid.currentData(),
                               priorities=self.active_route_priorities())
            if self.commit(routed.board, f"{label} ve otomatik yolları güncelle"):
                message = f"{label} · {routed.completed} bağlantı yeni konuma göre döşendi."
                if routed.remaining:
                    message += f" {routed.remaining} açık bağlantı kaldı. Otomatik yol ile devam edebilirsiniz."
                self.hint(message)
                return True
        self.hint(f"Düzenleme uygulanmadı · {reason}")
        return False

    def commit_route_edit(self, candidates, label):
        old_issues = hard_violations(self.board)
        old_islands = model.pad_islands(self.board)
        reason = "Başka bir konum seçin."
        for candidate in candidates:
            if candidate == self.board:
                continue
            issues = hard_violations(candidate) - old_issues
            if issues:
                reason = min(issues, key=lambda item: (item[0] != "short", item[1]))[1]
                continue
            new_islands = model.pad_islands(candidate)
            if not keeps_connections(old_islands, new_islands):
                reason = "Bu konum mevcut bir bağlantıyı kesiyor."
                continue
            if self.commit(candidate, label):
                self.hint(f"{label} · Bağlantılar korundu.")
                return True
        self.hint(f"Düzenleme uygulanmadı · {reason}")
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
            self.commit(board, "PCB'yi şemadan güncelle")

    def show_board(self, board, *, notify):
        previous, self.board = self.board, board
        if copper_layers(previous) != copper_layers(board):
            active = self.layer.currentData()
            blocked = self.layer.blockSignals(True)
            self.layer.clear()
            for layer in copper_layers(board):
                self.layer.addItem(ACTIVE_LAYER[layer], layer)
            self.layer.setCurrentIndex(max(0, self.layer.findData(active)))
            self.layer.blockSignals(blocked)
        self.width.setValue(board.width)
        self.height.setValue(board.height)
        for control in (self.width, self.height, self.apply_outline):
            control.setEnabled(not board.outline)
        self.view.board_changed(previous)
        issues = check_board(board)
        self.view.issue_points = tuple(dict.fromkeys(issue.point for issue in issues
                                                    if issue.point is not None and issue.rule != "unrouted"))
        self.drc_summary.setText(f"{len(board.parts)} parça · {len(self.view.airwires)} eksik bağlantı · {len(issues)} uyarı")
        self.violations.clear()
        for issue in issues:
            item = QListWidgetItem(issue.message, self.violations)
            item.setData(Qt.ItemDataRole.UserRole, issue.point)
        if not issues:
            status = "Kart kontrolünde uyarı yok." if board.parts else "Şemadan bileşen aktarılınca kart kontrolü burada görünür."
            self.violations.addItem(status)
        if notify:
            self.board_changed.emit(board)

    def locate_violation(self, current, _previous):
        point = current.data(Qt.ItemDataRole.UserRole) if current else None
        self.view.marked_point = point
        if point is not None:
            self.view.centerOn(qpoint(point))
        self.view.viewport().update()
