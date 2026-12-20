import math
from dataclasses import replace
from itertools import pairwise

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPen

from .graphics import PAPER, STROKE, TEXT
from .model import (
    GRID, SCHEMATIC_MARKERS, Component, Endpoint, Point, Schematic, Wire, on_segment, simplify_route, snap,
    wire_points,
)


def elbow_corners(start: Point, end: Point, corners: tuple[Point, ...], vertical_first: bool) -> tuple[Point, ...]:
    if not vertical_first:
        return corners
    anchor = corners[-1] if corners else start
    if anchor[0] != end[0] and anchor[1] != end[1]:
        return (*corners, (anchor[0], end[1]))
    return corners


def _segment_contains(a: Point, b: Point, p: Point) -> bool:
    if a == b:
        return False
    return (a[0] == b[0] == p[0] and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])) or (
        a[1] == b[1] == p[1] and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
    )


def _dist_sq(a: Point, b: Point) -> int:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def insert_component_on_wire(schematic: Schematic, part: Component) -> bool:
    if part.kind in SCHEMATIC_MARKERS or part.options.source:
        return False
    pins = schematic.symbol(part.kind).pins
    if len(pins) != 2:
        return False
    ep1, ep2 = Endpoint(part.ref, pins[0].key), Endpoint(part.ref, pins[1].key)
    p1, p2 = schematic.position_of(ep1), schematic.position_of(ep2)
    if p1 == p2:
        return False
    for index, wire in enumerate(list(schematic.wires)):
        pts = schematic.route_points(wire)
        for seg_idx, (a, b) in enumerate(pairwise(pts)):
            if _segment_contains(a, b, p1) and _segment_contains(a, b, p2):
                if _dist_sq(a, p1) > _dist_sq(a, p2):
                    ep1, ep2, p1, p2 = ep2, ep1, p2, p1
                before_corners = tuple(pts[1:seg_idx + 1])
                after_corners = tuple(pts[seg_idx + 1:-1])
                if before_corners and before_corners[-1] == p1:
                    before_corners = before_corners[:-1]
                if after_corners and after_corners[0] == p2:
                    after_corners = after_corners[1:]
                schematic.wires.pop(index)
                schematic.connect(Wire(wire.start, ep1, before_corners))
                schematic.connect(Wire(ep2, wire.end, after_corners))
                schematic.no_connect.discard(ep1)
                schematic.no_connect.discard(ep2)
                return True
    return False


def auto_connect_touching_pins(schematic: Schematic, ref: str) -> int:
    part = schematic.components.get(ref)
    if part is None:
        return 0
    existing = {wire.endpoints for wire in schematic.wires}
    targets: dict[Point, list[Endpoint]] = {}
    for other_ref, other in schematic.components.items():
        if other_ref == ref:
            continue
        for pin in schematic.symbol(other.kind).pins:
            ep = Endpoint(other_ref, pin.key)
            targets.setdefault(schematic.position_of(ep), []).append(ep)
    for j_ref, pos in schematic.junctions.items():
        targets.setdefault(pos, []).append(Endpoint(j_ref, ""))

    added = 0
    for pin in schematic.symbol(part.kind).pins:
        ep = Endpoint(ref, pin.key)
        pos = schematic.position_of(ep)
        for target in targets.get(pos, ()):
            if frozenset((ep, target)) not in existing:
                schematic.connect(Wire(ep, target))
                schematic.no_connect.discard(ep)
                schematic.no_connect.discard(target)
                existing.add(frozenset((ep, target)))
                added += 1
                break
    return added


def adjust_attached_wires(schematic: Schematic, ref: str, old_pin_positions: dict[str, Point]):
    if not old_pin_positions:
        return
    for index, wire in enumerate(list(schematic.wires)):
        if not wire.corners:
            continue
        corners = list(wire.corners)
        changed = False
        if wire.start.ref == ref and wire.start.pin in old_pin_positions:
            old_p = old_pin_positions[wire.start.pin]
            new_p = schematic.position_of(wire.start)
            if old_p != new_p:
                if corners[0][0] == old_p[0]:
                    corners[0] = (new_p[0], corners[0][1])
                elif corners[0][1] == old_p[1]:
                    corners[0] = (corners[0][0], new_p[1])
                changed = True
        if wire.end.ref == ref and wire.end.pin in old_pin_positions:
            old_p = old_pin_positions[wire.end.pin]
            new_p = schematic.position_of(wire.end)
            if old_p != new_p:
                if corners[-1][0] == old_p[0]:
                    corners[-1] = (new_p[0], corners[-1][1])
                elif corners[-1][1] == old_p[1]:
                    corners[-1] = (corners[-1][0], new_p[1])
                changed = True
        if changed:
            pts = wire_points(schematic.position_of(wire.start), schematic.position_of(wire.end), tuple(corners))
            schematic.wires[index] = replace(wire, corners=tuple(simplify_route(pts)[1:-1]))


def wire_crossings(schematic: Schematic, wire: Wire) -> list[Point]:
    pts = schematic.route_points(wire)
    net = schematic.net_at(wire.start)
    crossings: list[Point] = []
    for a, b in pairwise(pts):
        if a[1] != b[1]:
            continue
        y = a[1]
        x_min, x_max = min(a[0], b[0]), max(a[0], b[0])
        for other in schematic.wires:
            if other == wire or other.start in net:
                continue
            for c, d in pairwise(schematic.route_points(other)):
                if c[0] != d[0]:
                    continue
                x = c[0]
                y_min, y_max = min(c[1], d[1]), max(c[1], d[1])
                if x_min < x < x_max and y_min < y < y_max:
                    point = (x, y)
                    if point not in crossings:
                        crossings.append(point)
    return crossings


def build_wire_path_with_bridges(points: list[Point], crossings: list[Point], radius: float = 4.5) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    cross_set = set(crossings)
    for a, b in pairwise(points):
        if a[1] == b[1] and cross_set:
            y = a[1]
            step = 1 if b[0] > a[0] else -1
            hits = sorted(
                [p[0] for p in cross_set if p[1] == y and min(a[0], b[0]) < p[0] < max(a[0], b[0])],
                reverse=(step < 0),
            )
            cursor = float(a[0])
            for hx in hits:
                if abs(hx - cursor) <= radius + 1 or abs(b[0] - hx) <= radius + 1:
                    continue
                before_x = hx - step * radius
                after_x = hx + step * radius
                path.lineTo(before_x, y)
                rect = QRectF(hx - radius, y - radius, 2 * radius, 2 * radius)
                start_angle = 180.0 if step > 0 else 0.0
                sweep = -180.0 if step > 0 else 180.0
                path.arcTo(rect, start_angle, sweep)
                cursor = after_x
        path.lineTo(QPointF(*b))
    return path


def split_wire_to_labels(
    schematic: Schematic, wire: Wire, label_name: str, reserved=(), scope: str = "global",
) -> tuple[Component, Component]:
    pts = schematic.route_points(wire)
    p_start, p_end = pts[0], pts[-1]
    next_p = pts[1] if len(pts) > 1 else p_end
    prev_p = pts[-2] if len(pts) > 1 else p_start

    def _offset_pos(origin: Point, neighbor: Point) -> Point:
        dx = 0 if neighbor[0] == origin[0] else (GRID * 2 if neighbor[0] > origin[0] else -GRID * 2)
        dy = 0 if neighbor[1] == origin[1] else (GRID * 2 if neighbor[1] > origin[1] else -GRID * 2)
        if dx == 0 and dy == 0:
            dx = GRID * 2
        return snap(origin[0] + dx, origin[1] + dy)

    if wire in schematic.wires:
        schematic.wires.remove(wire)
    created = []
    for ep, pos, nbr in ((wire.start, p_start, next_p), (wire.end, p_end, prev_p)):
        lbl_pos = _offset_pos(pos, nbr)
        comp = schematic.place("net_label", lbl_pos, reserved)
        comp.value = label_name
        comp.options = replace(comp.options, scope=scope)
        if lbl_pos[0] < pos[0]:
            comp.rotation = 180
        schematic.connect(Wire(ep, Endpoint(comp.ref, "1")))
        created.append(comp)
    return created[0], created[1]


def draw_schematic_background(painter, rect: QRectF, *, grid_style: str = "dots", title_block: dict | None = None):
    painter.fillRect(rect, PAPER)
    if grid_style != "none":
        step = GRID if painter.worldTransform().m11() >= 0.64 else GRID * 4
        left = math.floor(rect.left() / step) * step
        top = math.floor(rect.top() / step) * step
        if grid_style == "lines":
            painter.setPen(QPen(QColor("#e5d9b8"), 0.8))
            for x in range(left, math.ceil(rect.right()), step):
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            for y in range(top, math.ceil(rect.bottom()), step):
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        else:
            painter.setPen(QPen(QColor("#d6c9a5"), 1.4))
            for x in range(left, math.ceil(rect.right()), step):
                for y in range(top, math.ceil(rect.bottom()), step):
                    painter.drawPoint(QPointF(x, y))
    if title_block:
        frame = QRectF(-640, -448, 1280, 896)
        painter.setPen(QPen(STROKE, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame)
        box = QRectF(frame.right() - 320, frame.bottom() - 68, 320, 68)
        painter.fillRect(box, QColor("#fbf0cc"))
        painter.drawRect(box)
        painter.drawLine(QPointF(box.left(), box.top() + 24), QPointF(box.right(), box.top() + 24))
        painter.drawLine(QPointF(box.left(), box.top() + 46), QPointF(box.right(), box.top() + 46))
        font = QFont("Segoe UI")
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(STROKE)
        painter.drawText(QRectF(box.left() + 8, box.top() + 2, 304, 20), Qt.AlignmentFlag.AlignVCenter,
                         f"Proje: {title_block.get('title', 'Adsız')}")
        painter.setPen(TEXT)
        painter.drawText(QRectF(box.left() + 8, box.top() + 25, 304, 20), Qt.AlignmentFlag.AlignVCenter,
                         f"Sayfa: {title_block.get('sheet', '')}")
        rev = title_block.get("revision") or "—"
        paper = f"{title_block.get('paper', 'A4')} ({title_block.get('orientation', 'landscape')})"
        painter.drawText(QRectF(box.left() + 8, box.top() + 47, 304, 20), Qt.AlignmentFlag.AlignVCenter,
                         f"Rev: {rev} · {paper}")
