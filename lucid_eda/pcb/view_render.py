from math import floor, hypot

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF

from . import model
from .autorouter import pad_size
from .editor_helpers import AIRWIRE, BLOCKED, BOARD, COPPER, DRILL, ISSUE, SELECTED, SILK, SURROUND, path_through, qpoint
from .model import Track, board_holes, board_outline, copper_layers, hole_span, pad_dimensions, pad_drill_span, pad_position, pour_contours
from .pcb_pro_ops import live_drag_issues
from .pcb_router_pro import diff_pair_length_delta

class PcbRenderMixin:
    def drawBackground(self, painter, rect):
        painter.fillRect(rect, SURROUND)
        board = self.drag_board or self.board
        outline = QPolygonF([qpoint(point) for point in board_outline(board)])
        edge = QPainterPath()
        if board.sub_outlines:
            for sub in board.sub_outlines:
                sub_poly = QPolygonF([qpoint(p) for p in sub])
                edge.addPolygon(sub_poly)
                edge.closeSubpath()
            painter.setPen(QPen(QColor("#5d7569"), 0.16, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(outline)
        else:
            edge.addPolygon(outline)
            edge.closeSubpath()
        painter.fillPath(edge, BOARD)
        painter.save()
        painter.setClipPath(edge, Qt.ClipOperation.IntersectClip)
        self.draw_grid(painter, rect.intersected(outline.boundingRect()))
        vis = getattr(self.editor, "layer_vis", {})
        if vis.get("pours", True):
            self.draw_pours(painter, self.board)
        if vis.get("keepouts", True):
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
        if board.cut_lines:
            painter.setPen(QPen(QColor("#e8c547"), 0.2, Qt.PenStyle.DashLine))
            for p1, p2 in board.cut_lines:
                painter.drawLine(qpoint(p1), qpoint(p2))
        if getattr(self, "outline_draft", None):
            painter.setPen(QPen(SELECTED, 0.22, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pts = [qpoint(p) for p in self.outline_draft]
            if self.pointer is not None:
                pts.append(qpoint(self.snap(self.pointer)))
            if len(pts) >= 2:
                painter.drawPolyline(QPolygonF(pts))
            painter.setBrush(SELECTED)
            for pt in pts:
                painter.drawEllipse(pt, 0.35, 0.35)

        parts = board.parts
        for part in parts:
            self.draw_footprint(painter, part)
        selected_track = self.selection[1] if self.selection and self.selection[0] == "track" else None
        if self.drag and self.drag.kind in {"vertex", "segment"}:
            selected_track = board.tracks[self.board.tracks.index(self.drag.item)]
        layer_order = [side for side in copper_layers(board) if side != self.layer] + [self.layer]
        for side in layer_order:
            if not vis.get(side, True):
                continue
            for track in board.tracks:
                if track.layer == side:
                    self.draw_track(painter, track, track == selected_track)
        if vis.get("airwires", True) and self.editor.show_airwires.isChecked():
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
        if self.drag_board is not None:
            painter.setPen(QPen(BLOCKED, .22, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for x, y in live_drag_issues(self.drag_board):
                painter.drawEllipse(QPointF(x, y), 1.4, 1.4)
        if self.marked_point is not None:
            center = qpoint(self.marked_point)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ISSUE, 0.25))
            painter.drawEllipse(center, 2.1, 2.1)
            painter.drawLine(center + QPointF(-2.7, 0), center + QPointF(2.7, 0))
            painter.drawLine(center + QPointF(0, -2.7), center + QPointF(0, 2.7))
        self.draw_measure(painter)
        active_net = self.route.net if self.route is not None else (selected_track.net if selected_track is not None else "")
        if active_net:
            pair = next((dp for dp in board.differential_pairs if active_net in (dp.positive, dp.negative)), None)
            if pair is not None:
                _, _, delta_mm = diff_pair_length_delta(board, pair)
                anchor = self.route.points[-1] if self.route is not None else selected_track.points[-1]
                font = QFont("Segoe UI")
                font.setPointSizeF(1.3)
                painter.setFont(font)
                painter.setPen(SELECTED)
                painter.drawText(qpoint(anchor) + QPointF(0.8, -0.8), f"ΔL: {delta_mm:.2f} mm")

    def draw_measure(self, painter):
        if self.measure_start is None:
            return
        end = self.measure_end or (self.snap(self.pointer) if self.pointer is not None else self.measure_start)
        painter.setPen(QPen(SELECTED, 0.22, Qt.PenStyle.DashLine))
        painter.drawLine(qpoint(self.measure_start), qpoint(end))
        painter.setBrush(SELECTED)
        for pt in (self.measure_start, end):
            painter.drawEllipse(qpoint(pt), 0.35, 0.35)
        dist = hypot(end[0] - self.measure_start[0], end[1] - self.measure_start[1])
        mid = QPointF((self.measure_start[0] + end[0]) / 2, (self.measure_start[1] + end[1]) / 2)
        font = QFont("Segoe UI")
        font.setPointSizeF(1.35)
        painter.setFont(font)
        painter.setPen(SELECTED)
        painter.drawText(mid + QPointF(0.6, -0.6), f"{dist:.2f} mm")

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
        if not getattr(self.editor, "layer_vis", {}).get(side, True):
            return
        for text in board.silk:
            if text.layer != side:
                continue
            painter.save()
            painter.translate(text.x, text.y)
            painter.rotate(text.rotation)
            font = QFont("Segoe UI")
            font.setPointSizeF(max(.3, text.size))
            painter.setFont(font)
            painter.setPen(SELECTED if self.selection == ("silk", text) else SILK)
            painter.drawText(QPointF(0., 0.), text.text)
            painter.restore()
        for g in board.graphics:
            if g.layer != side:
                continue
            sel = self.selection == ("graphic", g)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(SELECTED if sel else SILK)
            for rx, ry, rw, rh in g.rects:
                painter.drawRect(QRectF(g.x + rx, g.y + ry, rw, rh))
            if sel:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(SELECTED, 0.18, Qt.PenStyle.DashLine))
                painter.drawRect(QRectF(g.x, g.y, g.width, g.height))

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
        selected = self.selection == ("part", part.id) or part.id in getattr(self, "multi_parts", ())
        silk_layer = "B.SilkS" if footprint.pads and all(p.layers == ("B.Cu",) for p in footprint.pads) else "F.SilkS"
        vis = getattr(self.editor, "layer_vis", {})
        if not vis.get(silk_layer, True) and not selected:
            return
        silk_pen_color = QColor(SELECTED if selected else SILK)
        if not selected and silk_layer != self.layer.replace("Cu", "SilkS"):
            silk_pen_color.setAlpha(105)
        painter.save()
        painter.translate(part.x, part.y)
        painter.rotate(part.rotation)
        if not vis.get(silk_layer, True) and selected:
            painter.setPen(QPen(SELECTED, 0.2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setPen(QPen(silk_pen_color, 0.24 if selected else 0.16))
            painter.setBrush(QColor(19, 32, 29, 95))
        w, h = footprint.width, footprint.height
        name = footprint.name.casefold()
        if name.startswith("smd elektrolitik"):
            chamfer = min(w, h) * 0.18
            poly = QPolygonF([
                QPointF(-w / 2 + chamfer, -h / 2), QPointF(w / 2, -h / 2), QPointF(w / 2, h / 2),
                QPointF(-w / 2 + chamfer, h / 2), QPointF(-w / 2, h / 2 - chamfer), QPointF(-w / 2, -h / 2 + chamfer),
            ])
            painter.drawPolygon(poly)
        else:
            painter.drawRect(QRectF(-w / 2, -h / 2, w, h))
        if vis.get(silk_layer, True) and name.startswith(("sod-", "sma ", "smb ", "smc ", "diyot", "do-", "smd led", "smd elektrolitik", "smd tantal", "radyal")):
            bar_x = w / 2 - 0.18 if not name.startswith("smd tantal") else -w / 2 + 0.18
            painter.setPen(QPen(silk_pen_color, 0.28))
            painter.drawLine(QPointF(bar_x, -h / 2 + 0.1), QPointF(bar_x, h / 2 - 0.1))
        painter.restore()
        if not vis.get(silk_layer, True):
            return
        font = QFont("Segoe UI")
        font.setPointSizeF(1.35)
        painter.setFont(font)
        painter.setPen(silk_pen_color)
        if part.rotation % 180:
            text_y = part.y - footprint.width / 2
        else:
            text_y = part.y - footprint.height / 2
        painter.drawText(QRectF(part.x - 12, text_y - 2.3, 24, 2.1), Qt.AlignmentFlag.AlignCenter, part.ref)

    def draw_pads(self, painter, part):
        vis = getattr(self.editor, "layer_vis", {})
        for pad in part.footprint.pads:
            layers = self.pad_layers(pad)
            if not any(vis.get(side, True) for side in layers):
                continue
            point = qpoint(pad_position(part, pad))
            width, height = pad_size(pad)
            radius = max(width, height) / 2
            color = COPPER[self.layer] if self.layer in self.pad_layers(pad) else QColor(COPPER[pad.layers[0]])
            if self.layer not in self.pad_layers(pad):
                color.setAlpha(110)
            pad_selected = self.selection == ("pad", (part.id, pad.number))
            painter.setPen(QPen(SELECTED if pad_selected else DRILL, 0.22 if pad_selected else 0.13))
            painter.setBrush(color)
            painter.save()
            painter.translate(point)
            painter.rotate(part.rotation + pad.angle)
            rect = QRectF(-width / 2, -height / 2, width, height)
            if pad.shape in {"rect", "square"}:
                painter.drawRect(rect)
            elif pad.shape == "hexagon":
                from math import cos, pi, sin
                from PySide6.QtGui import QPolygonF
                rx, ry = width / 2, height / 2
                painter.drawPolygon(QPolygonF([
                    QPointF(rx * cos(i * pi / 3), ry * sin(i * pi / 3)) for i in range(6)
                ]))
            elif pad.shape in {"oval", "roundrect"}:
                corner = min(width, height) / 2 if pad.shape == "oval" else pad.radius
                painter.drawRoundedRect(rect, corner, corner, Qt.SizeMode.AbsoluteSize)
            else:
                painter.drawEllipse(rect)
            painter.restore()
            if pad.drill > 0:
                self.draw_drill(painter, *pad_drill_span(part, pad))
            if vis.get("pad_numbers", True) and self.transform().m11() > 12:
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

