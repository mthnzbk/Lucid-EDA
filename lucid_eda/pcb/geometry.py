from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from math import hypot

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF, QTransform

from .schema import (
    EPSILON, Board, MechanicalHole, PadRef, PlacedPart, Point, _closed_points, _on_segment, _proper_cross,
    _span, board_holes, board_outline, copper_layers, hole_span, net_rule, pad_dimensions, pad_position,
    polygon_edges,
)


@dataclass(frozen=True)
class _Copper:
    owner: tuple
    name: str
    net: str | None
    layer: str
    start: Point
    end: Point
    radius: float
    rect: tuple[float, float, float, float] | None = None

    def bounds(self) -> tuple[float, float, float, float]:
        r = self.radius
        if self.rect:
            x1, y1, x2, y2 = self.rect
            return x1 - r, y1 - r, x2 + r, y2 + r
        x1, y1 = self.start
        x2, y2 = self.end
        return min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r


def _pcb_copper(board: Board) -> tuple[list[_Copper], dict[PadRef, tuple[Point, int]]]:
    assigned = {ref: net.name for net in board.nets for ref in net.pads}
    copper, pads = [], {}
    for part in board.parts:
        for pad in part.footprint.pads:
            position = pad_position(part, pad)
            angle = part.rotation + pad.angle
            width, height = pad_dimensions(pad)
            rect = None
            if pad.shape in {"rect", "roundrect", "square"}:
                if angle % 180:
                    width, height = height, width
                radius = pad.radius
                x, y = position
                rect = x - width / 2 + radius, y - height / 2 + radius, x + width / 2 - radius, y + height / 2 - radius
                start = end = position
            else:
                start, end, minor = _span(position, min(width, height), max(width, height), angle + (90 if height > width else 0))
                radius = minor / 2
            ref = PadRef(part.id, pad.number)
            pads[ref] = position, len(copper)
            for layer in copper_layers(board) if pad.drill else pad.layers:
                copper.append(_Copper(("pad", ref, None if pad.drill else layer),
                                      f"{part.ref}.{pad.number}", assigned.get(ref), layer,
                                      start, end, radius, rect))
    for index, track in enumerate(board.tracks):
        for start, end in zip(track.points, track.points[1:]):
            copper.append(_Copper(("track", index), track.net, track.net, track.layer, start, end, track.width / 2))
    for index, via in enumerate(board.vias):
        position = via.x, via.y
        for layer in copper_layers(board):
            copper.append(_Copper(("via", index), f"{via.net} via", via.net, layer, position, position, via.diameter / 2))
    return copper, pads


def _squared_distance(a: Point, b: Point) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _project(point: Point, start: Point, end: Point) -> Point:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = dx ** 2 + dy ** 2
    if length == 0:
        return start
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length
    t = max(0., min(1., t))
    return start[0] + t * dx, start[1] + t * dy


def _segment_distance(p1: Point, p2: Point, q1: Point, q2: Point) -> tuple[float, Point]:
    ax, ay = p2[0] - p1[0], p2[1] - p1[1]
    bx, by = q2[0] - q1[0], q2[1] - q1[1]
    det = ax * by - ay * bx
    if det:
        dx, dy = q1[0] - p1[0], q1[1] - p1[1]
        t, u = (dx * by - dy * bx) / det, (dx * ay - dy * ax) / det
        if 0 <= t <= 1 and 0 <= u <= 1:
            return 0., (p1[0] + t * ax, p1[1] + t * ay)
    probes = [(point, _project(point, q1, q2)) for point in (p1, p2)]
    probes.extend((point, _project(point, p1, p2)) for point in (q1, q2))
    p, q = min(probes, key=lambda pair: _squared_distance(*pair))
    return hypot(p[0] - q[0], p[1] - q[1]), ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)


def _rect_points(rect):
    a, b, c, d = rect
    return ((a, b), (c, b), (c, d), (a, d))


def _in_rect(point, rect, margin=0.):
    x, y = point
    a, b, c, d = rect
    return a + margin <= x <= c - margin and b + margin <= y <= d - margin


def _distance_to_rect(first, last, rect):
    for endpoint in (first, last):
        if _in_rect(endpoint, rect):
            return 0., endpoint
    return min(_segment_distance(first, last, start, end) for start, end in polygon_edges(_rect_points(rect)))


def _copper_gap(a: _Copper, b: _Copper) -> tuple[float, Point]:
    if a.rect and b.rect:
        a_left, a_top, a_right, a_bottom = a.rect
        b_left, b_top, b_right, b_bottom = b.rect
        distance = hypot(max(0., a_left - b_right, b_left - a_right), max(0., a_top - b_bottom, b_top - a_bottom))
        point = ((max(a_left, b_left) + min(a_right, b_right)) / 2, (max(a_top, b_top) + min(a_bottom, b_bottom)) / 2)
    elif a.rect:
        distance, point = _distance_to_rect(b.start, b.end, a.rect)
    elif b.rect:
        distance, point = _distance_to_rect(a.start, a.end, b.rect)
    else:
        distance, point = _segment_distance(a.start, a.end, b.start, b.end)
    return distance - a.radius - b.radius, point


def point_in_polygon(point: Point, polygon: tuple[Point, ...]) -> bool:
    x, y = point
    inside = False
    for start, end in polygon_edges(polygon):
        if _on_segment(point, start, end):
            return True
        x1, y1 = start
        x2, y2 = end
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _shape_inside_polygon(shape, outline):
    if shape.rect:
        corners = _rect_points(shape.rect)
        if not all(point_in_polygon(point, outline) for point in corners):
            return False
        for start, end in polygon_edges(outline):
            if _in_rect(start, shape.rect, EPSILON) or any(_proper_cross(start, end, a, b) for a, b in polygon_edges(corners)):
                return False
            if _distance_to_rect(start, end, shape.rect)[0] + EPSILON < shape.radius:
                return False
    else:
        if not point_in_polygon(shape.start, outline) or not point_in_polygon(shape.end, outline):
            return False
        if any(_segment_distance(shape.start, shape.end, a, b)[0] + EPSILON < shape.radius
               for a, b in polygon_edges(outline)):
            return False
    return True


# Work at a larger scale for Qt's Boolean path operations to preserve sub-millimetre clearances.
_GEOMETRY_SCALE = 128.
_TO_PATH = QTransform.fromScale(_GEOMETRY_SCALE, _GEOMETRY_SCALE)


def _polygon_path(points):
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x * _GEOMETRY_SCALE, y * _GEOMETRY_SCALE) for x, y in points]))
    path.closeSubpath()
    return path


def _stroke(path, width):
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCurveThreshold(.05)
    return stroker.createStroke(path)


def _outside_margin(path, margin):
    return path.united(_stroke(path, 2 * margin * _GEOMETRY_SCALE)) if margin > 0 else path


def _shape_path(shape, margin=0.):
    path = QPainterPath()
    radius = shape.radius + margin
    if shape.rect:
        left, top, right, bottom = shape.rect
        rect = QRectF(left - radius, top - radius, right - left + 2 * radius, bottom - top + 2 * radius)
        path.addRoundedRect(rect, radius, radius)
        return _TO_PATH.map(path)
    start = QPointF(*shape.start) * _GEOMETRY_SCALE
    if shape.start == shape.end:
        path.addEllipse(start, radius * _GEOMETRY_SCALE, radius * _GEOMETRY_SCALE)
        return path
    path.moveTo(start)
    path.lineTo(QPointF(*shape.end) * _GEOMETRY_SCALE)
    return _stroke(path, 2 * radius * _GEOMETRY_SCALE)


def _path_contours(path):
    polygons = [polygon for polygon in path.simplified().toSubpathPolygons() if len(polygon) > 3]

    def area(polygon):
        return abs(sum(a.x() * b.y() - a.y() * b.x() for a, b in pairwise(polygon)))

    contours = []
    for polygon in sorted(polygons, key=area, reverse=True):
        depth = sum(container.containsPoint(polygon[0], Qt.FillRule.OddEvenFill) for container, *_ in contours)
        contours.append((polygon, depth))
    return contours


def _path_islands(path):
    contours = _path_contours(path)
    islands = []
    for polygon, depth in contours:
        if depth % 2 == 0:
            piece = QPainterPath()
            piece.addPolygon(polygon)
            piece.closeSubpath()
            islands.append(piece)
        else:
            hole = QPainterPath()
            hole.addPolygon(polygon)
            hole.closeSubpath()
            # An enclosing island is already in the list. Subtraction of an unrelated hole is a no-op.
            islands = [island.subtracted(hole) if island.intersects(hole) else island for island in islands]
    return islands


def _hole_copper(hole: MechanicalHole):
    start, end, diameter = hole_span(hole)
    return _Copper(("hole", hole), "Montaj deliği", None, "", start, end, diameter / 2)


def _thermal_clearance(shape, position, gap, width):
    clearance = _shape_path(shape, gap)
    bounds = clearance.boundingRect()
    x, y = (coordinate * _GEOMETRY_SCALE for coordinate in position)
    width *= _GEOMETRY_SCALE
    spokes = QPainterPath()
    spokes.setFillRule(Qt.FillRule.WindingFill)
    spokes.addRect(bounds.left(), y - width / 2, bounds.width(), width)
    spokes.addRect(x - width / 2, bounds.top(), width, bounds.height())
    return clearance.subtracted(spokes)


@lru_cache(maxsize=8)
def _poured_islands(board, clearance):
    if not board.pours:
        return ()
    copper, pads = _pcb_copper(board)
    rules = {net.name: max(net_rule(board, net.name).clearance, clearance) for net in board.nets}
    edge = _polygon_path(board_outline(board))
    inset_outline = edge.subtracted(_stroke(edge, 2 * max(.25, board.manufacturing.edge) * _GEOMETRY_SCALE))
    requested = [(pour, _polygon_path(_closed_points(pour.points))) for pour in board.pours]
    keepouts = [(keepout.layers, _polygon_path(keepout.points)) for keepout in board.keepouts if keepout.layers]
    holes = [_hole_copper(hole) for hole in board_holes(board)]
    filled = []
    for pour, region in requested:
        area = region.intersected(inset_outline)
        same_net = []
        min_clearance = rules.get(pour.net, clearance)
        for index, shape in enumerate(copper):
            if shape.layer != pour.layer:
                continue
            if shape.net == pour.net:
                same_net.append((index, _shape_path(shape)))
                if pour.thermal_gap and shape.owner[0] == "pad":
                    obstacle = _thermal_clearance(shape, pads[shape.owner[1]][0], pour.thermal_gap, pour.spoke_width)
                    if area.boundingRect().intersects(obstacle.boundingRect()):
                        area = area.subtracted(obstacle)
            else:
                # An additional five micrometres keep polygon approximation outside the clearance limit.
                obstacle = _shape_path(shape, max(min_clearance, rules.get(shape.net, clearance)) + .005)
                if area.boundingRect().intersects(obstacle.boundingRect()):
                    area = area.subtracted(obstacle)
        for hole in holes:
            area = area.subtracted(_shape_path(hole, min_clearance + .005))
        for other, other_region in requested:
            if other.layer == pour.layer and other.net != pour.net:
                area = area.subtracted(_outside_margin(other_region, max(min_clearance, rules.get(other.net, clearance)) + .005))
        for layers, keepout in keepouts:
            if pour.layer in layers:
                area = area.subtracted(keepout)
        for island in _path_islands(area):
            connected = tuple(index for index, path in same_net if island.intersects(path))
            if connected:
                filled.append((pour.net, pour.layer, island, connected))
    return tuple(filled)


def pour_contours(board: Board, layer: str) -> tuple[tuple[tuple[Point, ...], bool], ...]:
    area = QPainterPath()
    for _, side, island, _ in _poured_islands(board, board.manufacturing.clearance):
        if side == layer:
            area = area.united(island)
    contours = []
    for polygon, depth in _path_contours(area):
        points = tuple((point.x() / _GEOMETRY_SCALE, point.y() / _GEOMETRY_SCALE) for point in polygon)
        contours.append((_closed_points(points), depth % 2 == 0))
    return tuple(contours)

