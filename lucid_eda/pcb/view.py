from dataclasses import replace
from math import floor, hypot

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

from .autorouter import copper_rules, pad_size, point_in_outline, segment_distance
from .editor_helpers import (
    Attachment, CopperHit, SELECTED, move_track_attachments, new_link, pad_distance, qpoint,
    rotated_local, segment_projection,
)
from .model import (
    MechanicalHole, PadRef, Track, board_holes, board_outline, copper_layers, hole_span, pad_drill_span,
    pad_position, ratsnest, rotate_point,
)
from .view_interaction import PcbInteractionMixin
from .view_render import PcbRenderMixin

class PcbView(PcbRenderMixin, PcbInteractionMixin, QGraphicsView):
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
        self.multi_parts = set()
        self.drag = None
        self.drag_board = None
        self.drag_point = None
        self.pan_position = None
        self.pointer = None
        self.route = None
        self.x_first = True
        self.marked_point = None
        self.measure_start = None
        self.measure_end = None
        self.outline_draft = []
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
        self.measure_start = self.measure_end = None
        self.pad_nets = {pad: net.name for net in self.board.nets for pad in net.pads}
        self.airwires = tuple(ratsnest(self.board))
        self.fill_cache.clear()
        if self.selection:
            kind, value = self.selection
            if kind == "pad":
                valid = any(p.id == value[0] and any(pd.number == value[1] for pd in p.footprint.pads) for p in self.board.parts)
            else:
                valid = (any(part.id == value for part in self.board.parts) if kind == "part" else
                         value in {"track": self.board.tracks, "via": self.board.vias, "hole": self.board.holes,
                                   "silk": self.board.silk, "graphic": self.board.graphics}[kind])
            if not valid:
                self.selection = None
        self.multi_parts = {pid for pid in self.multi_parts if any(p.id == pid for p in self.board.parts)}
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

    def pad_at(self, point):
        vis = getattr(self.editor, "layer_vis", {})
        best = None
        for part in reversed(self.board.parts):
            for pad in part.footprint.pads:
                if not any(vis.get(side, True) for side in self.pad_layers(pad)):
                    continue
                d = pad_distance(part, pad, point)
                if d <= 0.12 and (best is None or d < best[0]):
                    best = d, (part, pad)
        return best[1] if best is not None else None

    def part_at(self, point):
        for part in reversed(self.board.parts):
            x, y = rotated_local(part, point)
            if abs(x) <= part.footprint.width / 2 + 0.3 and abs(y) <= part.footprint.height / 2 + 0.3:
                return part
            for pad in part.footprint.pads:
                if pad_distance(part, pad, point) <= .3:
                    return part
        return None

    def graphic_at(self, point):
        side = self.layer.replace("Cu", "SilkS")
        for g in reversed(self.board.graphics):
            if g.layer == side and g.x - 0.5 <= point[0] <= g.x + g.width + 0.5 and g.y - 0.5 <= point[1] <= g.y + g.height + 0.5:
                return g
        return None

    def silk_at(self, point):
        side = self.layer.replace("Cu", "SilkS")
        for text in reversed(self.board.silk):
            if text.layer != side:
                continue
            w = max(2.0, len(text.text) * text.size * 0.72)
            h = max(1.4, text.size * 1.45)
            dx, dy = point[0] - text.x, point[1] - text.y
            if -0.6 <= dx <= w + 0.6 and -h - 0.3 <= dy <= 0.6:
                return text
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
        if self.selection and self.selection[0] == "silk":
            text = self.selection[1]
            updated = replace(text, rotation=(text.rotation + 90) % 360)
            silk = tuple(updated if item == text else item for item in self.board.silk)
            if self.editor.commit(replace(self.board, silk=silk), "Silkscreen metnini döndür"):
                self.selection = ("silk", updated)
            return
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
        elif kind == "silk":
            items = list(self.board.silk)
            items.remove(value)
            self.editor.commit(replace(self.board, silk=tuple(items)), "Silkscreen metnini kaldır")
        elif kind == "graphic":
            items = list(self.board.graphics)
            items.remove(value)
            self.editor.commit(replace(self.board, graphics=tuple(items)), "Silkscreen grafiğini kaldır")

