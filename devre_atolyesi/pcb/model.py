from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from itertools import pairwise
from math import hypot, isfinite, sqrt
import plistlib

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF, QTransform

LAYERS = ("F.Cu", "B.Cu")
FOUR_LAYERS = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
SILK_LAYERS = ("F.SilkS", "B.SilkS")
Point = tuple[float, float]
FORMAT_VERSION = 5
EPSILON = 1e-7


@dataclass(frozen=True)
class PadSpec:
    number: str
    x: float
    y: float
    diameter: float
    drill: float
    layers: tuple[str, ...] = LAYERS
    shape: str = "circle"
    width: float = 0.
    height: float = 0.
    slot: float = 0.
    angle: int = 0
    radius: float = 0.


@dataclass(frozen=True)
class MechanicalHole:
    x: float
    y: float
    diameter: float
    length: float = 0.
    angle: int = 0


@dataclass(frozen=True)
class Footprint:
    name: str
    pads: tuple[PadSpec, ...]
    width: float
    height: float
    body_height: float = 2.5
    holes: tuple[MechanicalHole, ...] = ()


@dataclass(frozen=True)
class PlacedPart:
    id: str
    ref: str
    value: str
    footprint: Footprint
    x: float
    y: float
    rotation: int = 0
    pin_mapping: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, order=True)
class PadRef:
    part: str
    number: str


@dataclass(frozen=True)
class Net:
    name: str
    pads: tuple[PadRef, ...]


@dataclass(frozen=True)
class Track:
    net: str
    layer: str
    width: float
    points: tuple[Point, ...]
    automatic: bool = False
    locked: bool = False


@dataclass(frozen=True)
class Via:
    net: str
    x: float
    y: float
    diameter: float = .75
    drill: float = .35
    automatic: bool = False
    locked: bool = False


@dataclass(frozen=True)
class CopperPour:
    net: str
    layer: str
    points: tuple[Point, ...]
    thermal_gap: float = 0.
    spoke_width: float = .3


@dataclass(frozen=True)
class Keepout:
    points: tuple[Point, ...]
    layers: tuple[str, ...] = LAYERS
    components: bool = False


@dataclass(frozen=True)
class ManufacturingRules:
    track_width: float = 0.
    clearance: float = .2
    drill: float = 0.
    annular: float = .15
    edge: float = 0.


@dataclass(frozen=True)
class SilkText:
    text: str
    x: float
    y: float
    size: float = 1.
    rotation: int = 0
    layer: str = "F.SilkS"


@dataclass(frozen=True)
class NetRule:
    net: str
    width: float = .3
    clearance: float = .2


@dataclass(frozen=True)
class DifferentialPair:
    positive: str
    negative: str
    spacing: float = .2
    skew: float = .5
    target: float = 0.


@dataclass(frozen=True)
class Board:
    width: float = 100
    height: float = 65
    parts: tuple[PlacedPart, ...] = ()
    nets: tuple[Net, ...] = ()
    tracks: tuple[Track, ...] = ()
    vias: tuple[Via, ...] = ()
    outline: tuple[Point, ...] = ()
    holes: tuple[MechanicalHole, ...] = ()
    pours: tuple[CopperPour, ...] = ()
    silk: tuple[SilkText, ...] = ()
    net_rules: tuple[NetRule, ...] = ()
    keepouts: tuple[Keepout, ...] = ()
    manufacturing: ManufacturingRules = ManufacturingRules()
    route_priorities: tuple[str, ...] | None = None
    layer_count: int = 2
    differential_pairs: tuple[DifferentialPair, ...] = ()


def copper_layers(board):
    return FOUR_LAYERS if board.layer_count == 4 else LAYERS


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str
    point: Point | None = None


def rotate_point(x: float, y: float, degrees: int) -> Point:
    return ((x, y), (-y, x), (-x, -y), (y, -x))[(degrees % 360) // 90]


def pad_position(part: PlacedPart, pad: PadSpec) -> Point:
    x, y = rotate_point(pad.x, pad.y, part.rotation)
    return part.x + x, part.y + y


def pad_dimensions(pad: PadSpec) -> Point:
    return pad.width or pad.diameter, pad.height or pad.diameter


def _span(center: Point, width: float, length: float, angle: int) -> tuple[Point, Point, float]:
    extent = max(0., length - width) / 2
    dx, dy = rotate_point(extent, 0., angle)
    x, y = center
    return (x - dx, y - dy), (x + dx, y + dy), width


def hole_span(hole: MechanicalHole) -> tuple[Point, Point, float]:
    return _span((hole.x, hole.y), hole.diameter, hole.length, hole.angle)


def pad_drill_span(part: PlacedPart, pad: PadSpec) -> tuple[Point, Point, float]:
    width, height = pad_dimensions(pad)
    major_axis = 0 if width >= height else 90
    return _span(pad_position(part, pad), pad.drill, pad.slot, pad.angle + part.rotation + major_axis)


def board_holes(board: Board) -> tuple[MechanicalHole, ...]:
    result = list(board.holes)
    for part in board.parts:
        for hole in part.footprint.holes:
            dx, dy = rotate_point(hole.x, hole.y, part.rotation)
            result.append(MechanicalHole(part.x + dx, part.y + dy, hole.diameter, hole.length,
                                         (hole.angle + part.rotation) % 360))
    return tuple(result)


def board_outline(board: Board) -> tuple[Point, ...]:
    if board.outline:
        return board.outline[:-1] if board.outline[0] == board.outline[-1] else board.outline
    return ((0., 0.), (board.width, 0.), (board.width, board.height), (0., board.height))


def net_rule(board: Board, net: str) -> NetRule:
    matching = [rule for rule in board.net_rules
                if rule.net == net or rule.net == "*" or (rule.net.endswith("*") and net.startswith(rule.net[:-1]))]
    rule = max(matching, key=lambda item: (item.net == net, len(item.net.rstrip("*"))),
               default=NetRule(net, board.manufacturing.track_width, board.manufacturing.clearance))
    return NetRule(net, max(rule.width, board.manufacturing.track_width),
                   max(rule.clearance, board.manufacturing.clearance))


def _dimensions(*values: float, minimum: float) -> bool:
    return all(type(value) in (int, float) and isfinite(value) and minimum <= value <= 9999 for value in values)


def _coordinates(*values: float) -> bool:
    return all(type(value) in (int, float) and isfinite(value) and abs(value) <= 9999 for value in values)


def _label(value: str, *, optional: bool = False) -> bool:
    return isinstance(value, str) and len(value) <= 512 and (optional or bool(value.strip()))


def _angle(value: int) -> bool:
    return type(value) is int and value in (0, 90, 180, 270)


def _valid_hole(hole: MechanicalHole) -> bool:
    return (_coordinates(hole.x, hole.y) and _dimensions(hole.diameter, minimum=.01)
            and _dimensions(hole.length, minimum=0) and (not hole.length or hole.length >= hole.diameter)
            and _angle(hole.angle))


def validate_footprint(footprint: Footprint) -> None:
    if (not _label(footprint.name) or not 1 <= len(footprint.pads) <= 256
            or not _dimensions(footprint.width, footprint.height, minimum=.01)
            or not _dimensions(footprint.body_height, minimum=0)
            or len(footprint.holes) > 128 or any(not _valid_hole(hole) for hole in footprint.holes)):
        raise ValueError(f"Geçersiz PCB kılıfı · {footprint.name}")
    names = set()
    for pad in footprint.pads:
        if (not _label(pad.number) or pad.number in names or not _coordinates(pad.x, pad.y)
                or not _dimensions(pad.diameter, minimum=.01)
                or not _dimensions(pad.drill, pad.width, pad.height, pad.slot, pad.radius, minimum=0)
                or pad.shape not in {"circle", "rect", "oval", "roundrect"} or not _angle(pad.angle)
                or len(set(pad.layers)) != (len(LAYERS) if pad.drill else 1)
                or len(pad.layers) != len(set(pad.layers)) or any(layer not in LAYERS for layer in pad.layers)):
            raise ValueError(f"Geçersiz PCB pad’i · {footprint.name}.{pad.number}")
        width, height = pad_dimensions(pad)
        if (pad.drill >= min(width, height) or (pad.slot and not 0 < pad.drill <= pad.slot < max(width, height))
                or (pad.shape == "circle" and abs(width - height) > EPSILON)
                or (pad.shape == "roundrect" and not 0 < pad.radius <= min(width, height) / 2)
                or (pad.shape != "roundrect" and pad.radius)):
            raise ValueError(f"Geçersiz PCB pad ölçüleri · {footprint.name}.{pad.number}")
        names.add(pad.number)


def polygon_edges(points):
    return pairwise((*points, points[0]))


def _orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(point: Point, a: Point, b: Point) -> bool:
    return (abs(_orientation(a, b, point)) <= EPSILON
            and min(a[0], b[0]) - EPSILON <= point[0] <= max(a[0], b[0]) + EPSILON
            and min(a[1], b[1]) - EPSILON <= point[1] <= max(a[1], b[1]) + EPSILON)


def _proper_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    first, second, third, fourth = _orientation(a, b, c), _orientation(a, b, d), _orientation(c, d, a), _orientation(c, d, b)
    return first * second < 0 and third * fourth < 0 and min(map(abs, (first, second, third, fourth))) > EPSILON


def _closed_points(points):
    return points[:-1] if points and points[0] == points[-1] else points


def _valid_polygon(points):
    points = _closed_points(points)
    if not 3 <= len(points) <= 256 or any(len(point) != 2 or not _coordinates(*point) for point in points):
        return False
    edges = list(polygon_edges(points))
    if len(set(points)) != len(points) or abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in edges)) <= EPSILON:
        return False
    for i, (a, b) in enumerate(edges):
        for j, (c, d) in enumerate(edges[i + 1:], i + 1):
            if j in {(i + 1) % len(edges), (i - 1) % len(edges)}:
                if abs(_orientation(a, b, c if c not in (a, b) else d)) <= EPSILON:
                    # Adjacent collinear edges may share their common endpoint but must not fold over each other.
                    ends = [point for point in (a, b, c, d) if (a, b, c, d).count(point) == 1]
                    if any((_on_segment(point, a, b) and point not in (a, b)) or
                           (_on_segment(point, c, d) and point not in (c, d)) for point in ends):
                        return False
                continue
            if (_proper_cross(a, b, c, d) or _on_segment(c, a, b) or _on_segment(d, a, b)
                    or _on_segment(a, c, d) or _on_segment(b, c, d)):
                return False
    return True


def validate_board(board: Board) -> None:
    if type(board.layer_count) is not int or board.layer_count not in (2, 4):
        raise ValueError("Kart 2 veya 4 bakır katmanlı olmalı.")
    layers = copper_layers(board)
    if not _dimensions(board.width, board.height, minimum=1):
        raise ValueError("Kart ölçüleri 1 ile 9999 mm arasında olmalı.")
    if (len(board.parts) > 2000 or len(board.vias) > 10000 or len(board.nets) > 10000 or len(board.holes) > 10000
            or len(board.pours) > 64 or len(board.silk) > 1000 or len(board.keepouts) > 64):
        raise ValueError("Baskı devre öğe sayısı izin verilen sınırı aşıyor.")
    if board.outline and (not _valid_polygon(board.outline)
                          or any(not (0 <= x <= board.width and 0 <= y <= board.height) for x, y in board.outline)):
        raise ValueError("Kart sınırı ölçüler içinde kalan, kesişmeyen bir çokgen olmalı.")
    if any(not _valid_hole(hole) for hole in board.holes):
        raise ValueError("Geçersiz kaplamasız montaj deliği.")
    rules = board.manufacturing
    if not _dimensions(rules.track_width, rules.clearance, rules.drill, rules.annular, rules.edge, minimum=0):
        raise ValueError("Geçersiz üretim sınırları.")
    for keepout in board.keepouts:
        if (type(keepout.components) is not bool or not (keepout.layers or keepout.components)
                or len(keepout.layers) != len(set(keepout.layers)) or any(layer not in layers for layer in keepout.layers)
                or not _valid_polygon(keepout.points)):
            raise ValueError("Yasak bölge için geçerli bir çokgen ve en az bir kısıtlama seçin.")
    parts, available_pads = set(), set()
    for part in board.parts:
        footprint = part.footprint
        if (not _label(part.id) or part.id in parts or not _label(part.ref) or not _label(part.value, optional=True)
                or not _coordinates(part.x, part.y) or not _angle(part.rotation)):
            raise ValueError(f"Geçersiz PCB bileşeni · {part.ref}")
        validate_footprint(footprint)
        parts.add(part.id)
        numbers = {pad.number for pad in footprint.pads}
        mapped_pins = {pin for pin, _ in part.pin_mapping}
        mapped_pads = {number for _, number in part.pin_mapping}
        if (len(mapped_pins) != len(part.pin_mapping) or len(mapped_pads) != len(part.pin_mapping)
                or not mapped_pads <= numbers or any(not _label(pin) for pin in mapped_pins)):
            raise ValueError(f"Geçersiz PCB pin/pad eşlemesi · {part.ref}")
        available_pads.update(PadRef(part.id, number) for number in numbers)
    if len(available_pads) > 20000:
        raise ValueError("PCB pad sayısı izin verilen sınırı aşıyor.")
    names, assigned_pads = set(), set()
    for net in board.nets:
        if not _label(net.name) or net.name in names or not net.pads:
            raise ValueError(f"Geçersiz PCB ağı · {net.name}")
        names.add(net.name)
        for pad in net.pads:
            if pad not in available_pads or pad in assigned_pads:
                raise ValueError(f"Geçersiz veya yinelenen pad bağlantısı · {net.name}")
            assigned_pads.add(pad)
    if len(board.tracks) > 20000 or sum(len(track.points) for track in board.tracks) > 50000:
        raise ValueError("PCB yol noktası sayısı izin verilen sınırı aşıyor.")
    if board.route_priorities is not None and (
            len(board.route_priorities) > 10000 or any(not _label(name) for name in board.route_priorities)
            or len(set(board.route_priorities)) != len(board.route_priorities)):
        raise ValueError("Geçersiz otomatik yol önceliği.")
    for track in board.tracks:
        if (track.net not in names or track.layer not in layers or not _dimensions(track.width, minimum=.01)
                or type(track.automatic) is not bool or type(track.locked) is not bool
                or len(track.points) < 2 or any(len(point) != 2 or not _coordinates(*point) for point in track.points)
                or any(start == end for start, end in zip(track.points, track.points[1:]))):
            raise ValueError(f"Geçersiz PCB yolu · {track.net}")
    for via in board.vias:
        if (via.net not in names or not _coordinates(via.x, via.y)
                or type(via.automatic) is not bool or type(via.locked) is not bool
                or not _dimensions(via.diameter, via.drill, minimum=.01) or via.drill >= via.diameter):
            raise ValueError(f"Geçersiz PCB via · {via.net}")
    for pour in board.pours:
        if (pour.net not in names or pour.layer not in layers or not _valid_polygon(pour.points)
                or not _dimensions(pour.thermal_gap, minimum=0) or not _dimensions(pour.spoke_width, minimum=.01)):
            raise ValueError(f"Geçersiz bakır dolgu sınırı · {pour.net}")
    for label in board.silk:
        if (not _label(label.text) or len(label.text) > 120 or any(ord(char) < 32 for char in label.text)
                or not _coordinates(label.x, label.y) or not _dimensions(label.size, minimum=.2)
                or not _angle(label.rotation) or label.layer not in SILK_LAYERS):
            raise ValueError("Geçersiz baskı yazısı.")
    matching_rules = set()
    for rule in board.net_rules:
        pattern = rule.net == "*" or (rule.net.endswith("*") and "*" not in rule.net[:-1]
                                        and _label(rule.net[:-1]))
        if ((rule.net not in names and not pattern) or rule.net in matching_rules or not _dimensions(rule.width, minimum=.01)
                or not _dimensions(rule.clearance, minimum=0)):
            raise ValueError(f"Geçersiz net kuralı · {rule.net}")
        matching_rules.add(rule.net)
    paired = set()
    for pair in board.differential_pairs:
        members = {pair.positive, pair.negative}
        if len(members) != 2 or not members <= names or members & paired or not _dimensions(pair.spacing, pair.skew, pair.target, minimum=0):
            raise ValueError("Diferansiyel çift için iki ayrı net ve geçerli mesafe değerleri girin.")
        paired.update(members)


def board_bytes(board: Board) -> bytes:
    validate_board(board)
    data = asdict(board)
    if board.route_priorities is None:
        del data["route_priorities"]
    return plistlib.dumps({"version": FORMAT_VERSION, **data}, fmt=plistlib.FMT_BINARY)


def _read_part(data: dict) -> PlacedPart:
    footprint = data["footprint"]
    pads = tuple(PadSpec(**{**pad, "layers": tuple(pad["layers"])}) for pad in footprint["pads"])
    holes = tuple(MechanicalHole(**hole) for hole in footprint.get("holes", ()))
    return PlacedPart(**{**data, "footprint": Footprint(**{**footprint, "pads": pads, "holes": holes}),
                         "pin_mapping": tuple(tuple(pair) for pair in data.get("pin_mapping", ()))})


def load_board(payload: bytes) -> Board:
    if not payload:
        return Board()
    if len(payload) > 20_000_000:
        raise ValueError("PCB verisi boyut sınırını aşıyor.")
    try:
        data = plistlib.loads(payload, fmt=plistlib.FMT_BINARY)
        if data.pop("version") not in (1, 2, 3, 4, FORMAT_VERSION):
            raise ValueError("PCB veri sürümü desteklenmiyor.")
        board = Board(**{
            **data,
            "parts": tuple(_read_part(part) for part in data["parts"]),
            "nets": tuple(Net(**{**net, "pads": tuple(PadRef(**pad) for pad in net["pads"])}) for net in data["nets"]),
            "tracks": tuple(Track(**{**track, "points": tuple(tuple(point) for point in track["points"])})
                            for track in data["tracks"]),
            "vias": tuple(Via(**via) for via in data["vias"]),
            "outline": tuple(tuple(point) for point in data.get("outline", ())),
            "holes": tuple(MechanicalHole(**hole) for hole in data.get("holes", ())),
            "pours": tuple(CopperPour(**{**pour, "points": tuple(tuple(point) for point in pour["points"])})
                           for pour in data.get("pours", ())),
            "silk": tuple(SilkText(**item) for item in data.get("silk", ())),
            "net_rules": tuple(NetRule(**rule) for rule in data.get("net_rules", ())),
            "keepouts": tuple(Keepout(tuple(tuple(point) for point in item["points"]),
                                      tuple(item["layers"]), item["components"]) for item in data.get("keepouts", ())),
            "manufacturing": ManufacturingRules(**data.get("manufacturing", {})),
            "route_priorities": tuple(data["route_priorities"]) if "route_priorities" in data else None,
            "differential_pairs": tuple(DifferentialPair(**pair) for pair in data.get("differential_pairs", ())),
        })
        validate_board(board)
        return board
    except (AttributeError, KeyError, OverflowError, TypeError, plistlib.InvalidFileException) as error:
        raise ValueError("PCB bölümündeki veriler okunamadı.") from error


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
            if pad.shape in {"rect", "roundrect"}:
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


def _possible_contacts(copper: list[_Copper], margin: float, layers):
    for layer in layers:
        sorted_layer = sorted((shape.bounds(), index) for index, shape in enumerate(copper) if shape.layer == layer)
        active = []
        for (left, top, right, bottom), index in sorted_layer:
            active = [(bound, other) for bound, other in active if bound[2] + margin >= left]
            for (_, vertical_start, _, vertical_end), other in active:
                if vertical_start <= bottom + margin and vertical_end + margin >= top:
                    yield index, other
            active.append(((left, top, right, bottom), index))


def _topology(board: Board, margin: float):
    copper, pads = _pcb_copper(board)
    parent = list(range(len(copper)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    owners = {}
    for index, shape in enumerate(copper):
        parent[index] = owners.setdefault(shape.owner, index)
    contacts = []
    clearances = {net.name: max(net_rule(board, net.name).clearance, margin) for net in board.nets}
    pair_spacing = {frozenset((pair.positive, pair.negative)): pair.spacing for pair in board.differential_pairs}
    maximum = max((margin, *clearances.values(), *pair_spacing.values()))
    for a, b in _possible_contacts(copper, maximum + EPSILON, copper_layers(board)):
        first, second = copper[a], copper[b]
        if first.owner == second.owner:
            continue
        gap, point = _copper_gap(first, second)
        if first.net is not None and first.net == second.net:
            if gap <= EPSILON:
                parent[root(a)] = root(b)
        else:
            spacing = (pair_spacing.get(frozenset((first.net, second.net)), 0.)
                       if first.owner[0] == second.owner[0] == "track" else 0.)
            if gap + EPSILON < max(clearances.get(first.net, margin), clearances.get(second.net, margin), spacing) or gap <= EPSILON:
                contacts.append((first, second, gap, point))
    filled = _poured_islands(board, board.manufacturing.clearance)
    for _, _, _, connected in filled:
        first = connected[0]
        for other in connected[1:]:
            parent[root(first)] = root(other)
    for i, (net, layer, island, connected) in enumerate(filled):
        for other_net, other_layer, other, other_connected in filled[i + 1:]:
            if net == other_net and layer == other_layer and island.intersects(other):
                parent[root(connected[0])] = root(other_connected[0])
    return copper, pads, root, contacts


def _airwires(board: Board, pads, root) -> tuple[tuple[str, Point, Point], ...]:
    result = []
    for net in board.nets:
        islands: dict[int, list[Point]] = defaultdict(list)
        for ref in net.pads:
            point, index = pads[ref]
            islands[root(index)].append(point)
        if len(islands) < 2:
            continue
        first = next(iter(islands))
        connected = islands.pop(first)
        # Grow a minimum-length spanning tree across the existing copper islands.
        shortest = {}
        while islands:
            for key, points in islands.items():
                candidate = min((_squared_distance(a, b), a, b) for a in connected for b in points)
                if key not in shortest or candidate < shortest[key]:
                    shortest[key] = candidate
            closest = min(shortest, key=shortest.__getitem__)
            _, start, end = shortest.pop(closest)
            result.append((net.name, start, end))
            connected = islands.pop(closest)
    return tuple(result)


def ratsnest(board: Board) -> tuple[tuple[str, Point, Point], ...]:
    validate_board(board)
    _, pads, root, _ = _topology(board, 0.)
    return _airwires(board, pads, root)


def pad_islands(board: Board) -> dict[str, tuple[frozenset[PadRef], ...]]:
    validate_board(board)
    _, pads, root, _ = _topology(board, 0.)
    result = {}
    for net in board.nets:
        groups = defaultdict(set)
        for pad in net.pads:
            groups[root(pads[pad][1])].add(pad)
        result[net.name] = tuple(map(frozenset, groups.values()))
    return result


def _hole_violations(board, copper, outline, clearance):
    holes = tuple(_hole_copper(hole) for hole in board_holes(board))
    for index, hole in enumerate(holes):
        if not _shape_inside_polygon(hole, outline):
            yield Violation("outside", "Kart sınırı dışında kaplamasız delik", hole.start)
        if 2 * hole.radius + EPSILON < board.manufacturing.drill:
            yield Violation("drill", f"Montaj deliği {board.manufacturing.drill:g} mm’nin altında", hole.start)
        for other in holes[index + 1:]:
            gap, point = _copper_gap(hole, other)
            if gap <= EPSILON:
                yield Violation("hole", "Kesişen kaplamasız delikler", point)
        left, top, right, bottom = hole.bounds()
        checked = set()
        for shape in copper:
            margin = max(clearance, net_rule(board, shape.net).clearance) if shape.net else clearance
            a, b, c, d = shape.bounds()
            if shape.owner in checked or c + margin < left or d + margin < top or a - margin > right or b - margin > bottom:
                continue
            checked.add(shape.owner)
            gap, point = _copper_gap(hole, shape)
            if gap + EPSILON < margin or gap <= EPSILON:
                yield Violation("hole", f"Kaplamasız delik ve bakır açıklığı yetersiz · {shape.name}", point)


def clear_automatic_copper_at_part(board: Board, part_id: str) -> Board:
    """Release automatic segments that obstruct a moved footprint's pads or mounting holes."""
    copper, _ = _pcb_copper(board)
    pads = [shape for shape in copper if shape.owner[0] == "pad" and shape.owner[1].part == part_id]
    part = next(part for part in board.parts if part.id == part_id)
    holes = tuple(map(_hole_copper, board_holes(Board(parts=(part,)))))
    limits = {net.name: net_rule(board, net.name).clearance for net in board.nets}
    clearance = board.manufacturing.clearance
    tracks, vias = set(), set()
    automatic = {"track": (board.tracks, tracks), "via": (board.vias, vias)}
    for shape in copper:
        kind, index, *_ = shape.owner
        if kind not in automatic:
            continue
        items, conflicts = automatic[kind]
        if index in conflicts or not items[index].automatic or items[index].locked:
            continue
        margin = limits[shape.net]
        if any(
            pad.layer == shape.layer and pad.net != shape.net
            and _copper_gap(pad, shape)[0] < max(EPSILON, margin, limits.get(pad.net, clearance))
            for pad in pads
        ) or any(_copper_gap(hole, shape)[0] < max(EPSILON, margin) for hole in holes):
            conflicts.add(index)
    return replace(board, tracks=tuple(track for index, track in enumerate(board.tracks) if index not in tracks),
                   vias=tuple(via for index, via in enumerate(board.vias) if index not in vias))


def _keepout_violations(board, copper):
    for keepout in board.keepouts:
        boundary = _polygon_path(keepout.points)
        bounds = boundary.boundingRect()
        seen = set()
        for shape in copper:
            if shape.layer not in keepout.layers or shape.owner in seen:
                continue
            left, top, right, bottom = (value * _GEOMETRY_SCALE for value in shape.bounds())
            if bounds.intersects(QRectF(left, top, right - left, bottom - top)):
                overlap = boundary.intersected(_shape_path(shape))
                if not overlap.isEmpty():
                    seen.add(shape.owner)
                    center = overlap.boundingRect().center() / _GEOMETRY_SCALE
                    yield Violation("copper_keepout", f"Yasak bölgede bakır · {shape.name} · {shape.layer}",
                                    (center.x(), center.y()))
        if keepout.components:
            for part in board.parts:
                width, height = part.footprint.width / 2, part.footprint.height / 2
                corners = ((-width, -height), (width, -height), (width, height), (-width, height))
                rotated = (rotate_point(x, y, part.rotation) for x, y in corners)
                body = _polygon_path(tuple((part.x + x, part.y + y) for x, y in rotated))
                if boundary.intersects(body):
                    yield Violation("component_keepout", f"Yasak bölgede bileşen · {part.ref}", (part.x, part.y))


def check_board(board: Board, clearance: float | None = None) -> list[Violation]:
    try:
        validate_board(board)
    except ValueError as error:
        return [Violation("invalid", str(error))]
    if clearance is not None and not _dimensions(clearance, minimum=0.):
        raise ValueError("Bakır açıklığı geçersiz.")
    limits = board.manufacturing
    clearance = max(clearance or 0., limits.clearance)
    copper, pads, root, contacts = _topology(board, clearance)
    issues = []
    seen = set()
    for first, second, gap, point in sorted(contacts, key=lambda item: item[2]):
        rule = "short" if gap <= EPSILON else "clearance"
        key = frozenset((first.owner, second.owner)), first.layer
        if key in seen:
            continue
        seen.add(key)
        reason = "Kısa devre" if rule == "short" else f"Yetersiz bakır açıklığı ({gap:.3f} mm)"
        issues.append(Violation(rule, f"{reason} · {first.name} / {second.name} · {first.layer}", point))
    outside = set()
    outline = board_outline(board)
    for shape in copper:
        if shape.owner in outside:
            continue
        if not _shape_inside_polygon(shape, outline):
            outside.add(shape.owner)
            issues.append(Violation("outside", f"Kart sınırı dışında bakır · {shape.name}", shape.start))
        elif limits.edge and not _shape_inside_polygon(replace(shape, radius=shape.radius + limits.edge), outline):
            outside.add(shape.owner)
            issues.append(Violation("edge_clearance", f"Kart kenarına bakır açıklığı {limits.edge:g} mm’nin altında · {shape.name}",
                                    shape.start))
    issues.extend(_hole_violations(board, copper, outline, clearance))
    issues.extend(_keepout_violations(board, copper))
    for part in board.parts:
        for pad in part.footprint.pads:
            width, height = pad_dimensions(pad)
            ring = min(min(width, height) - pad.drill, max(width, height) - max(pad.drill, pad.slot)) / 2
            if pad.drill:
                position = pad_position(part, pad)
                if ring + EPSILON < limits.annular:
                    issues.append(Violation("annular", f"Pad halkası {limits.annular:g} mm’nin altında · {part.ref}.{pad.number}",
                                            position))
                if pad.drill + EPSILON < limits.drill:
                    issues.append(Violation("drill", f"Pad deliği {limits.drill:g} mm’nin altında · {part.ref}.{pad.number}", position))
    for via in board.vias:
        if (via.diameter - via.drill) / 2 + EPSILON < limits.annular:
            issues.append(Violation("annular", f"Via halkası {limits.annular:g} mm’nin altında · {via.net}", (via.x, via.y)))
        if via.drill + EPSILON < limits.drill:
            issues.append(Violation("drill", f"Via deliği {limits.drill:g} mm’nin altında · {via.net}", (via.x, via.y)))
    for track in board.tracks:
        minimum = max(limits.track_width, net_rule(board, track.net).width)
        if track.width + EPSILON < minimum:
            issues.append(Violation("track_width", f"Yol genişliği {minimum:g} mm’nin altında · {track.net}", track.points[0]))
    for index, pour in enumerate(board.pours):
        shape = _polygon_path(_closed_points(pour.points))
        if pour.thermal_gap and pour.spoke_width + EPSILON < limits.track_width:
            issues.append(Violation("track_width", f"Termal köprü genişliği {limits.track_width:g} mm’nin altında · {pour.net}",
                                    pour.points[0]))
        for other in board.pours[index + 1:]:
            if other.layer == pour.layer and other.net != pour.net:
                overlap = shape.intersected(_polygon_path(_closed_points(other.points)))
                if not overlap.isEmpty():
                    center = overlap.boundingRect().center() / _GEOMETRY_SCALE
                    issues.append(Violation("pour_overlap", f"Farklı netlerin dolgu sınırları çakışıyor · {pour.net} / {other.net}",
                                            (center.x(), center.y())))
    for text in board.silk:
        if not point_in_polygon((text.x, text.y), outline):
            issues.append(Violation("outside", f"Kart sınırı dışında baskı yazısı · {text.text}", (text.x, text.y)))
    open_nets = set()
    for name, start, _ in _airwires(board, pads, root):
        issues.append(Violation("unrouted", f"Tamamlanmamış bağlantı · {name}", start))
        open_nets.add(name)
    lengths = net_track_lengths(board)
    for pair in board.differential_pairs:
        names = pair.positive, pair.negative
        if open_nets.intersection(names):
            continue
        positive, negative = (lengths.get(name, 0.) for name in names)
        if abs(positive - negative) > pair.skew + EPSILON:
            issues.append(Violation("pair_length", f"{pair.positive} / {pair.negative} · Uzunluk farkı {abs(positive - negative):.3f} mm, sınır {pair.skew:g} mm"))
        if pair.target:
            for name, length in zip(names, (positive, negative)):
                if abs(length - pair.target) > pair.skew + EPSILON:
                    issues.append(Violation("pair_length", f"{name} · {length:.3f} mm, hedef {pair.target:g} ± {pair.skew:g} mm"))
    return issues


def net_track_lengths(board):
    lengths = defaultdict(float)
    for track in board.tracks:
        lengths[track.net] += sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(track.points))
    return lengths
