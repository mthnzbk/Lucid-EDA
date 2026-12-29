from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from itertools import pairwise
from math import hypot, isfinite, sqrt
import plistlib

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF, QTransform

LAYERS = ("F.Cu", "B.Cu")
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
    kind: str = ""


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
class SilkGraphic:
    name: str
    x: float
    y: float
    width: float
    height: float
    layer: str = "F.SilkS"
    rects: tuple[tuple[float, float, float, float], ...] = ()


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
    graphics: tuple[SilkGraphic, ...] = ()
    sub_outlines: tuple[tuple[Point, ...], ...] = ()
    cut_lines: tuple[tuple[Point, Point], ...] = ()


def copper_layers(board=None):
    return LAYERS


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
                or pad.shape not in {"circle", "rect", "oval", "roundrect", "square", "hexagon"} or not _angle(pad.angle)
                or len(set(pad.layers)) != (len(LAYERS) if pad.drill else 1)
                or len(pad.layers) != len(set(pad.layers)) or any(layer not in LAYERS for layer in pad.layers)):
            raise ValueError(f"Geçersiz PCB pad’i · {footprint.name}.{pad.number}")
        width, height = pad_dimensions(pad)
        if (pad.drill >= min(width, height) or (pad.slot and not 0 < pad.drill <= pad.slot < max(width, height))
                or (pad.shape in {"circle", "square", "hexagon"} and abs(width - height) > EPSILON)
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
    if type(board.layer_count) is not int or board.layer_count != 2:
        raise ValueError("Kart yalnızca 2 bakır katmanlı (F.Cu, B.Cu) olabilir.")
    layers = copper_layers(board)
    if not _dimensions(board.width, board.height, minimum=1):
        raise ValueError("Kart ölçüleri 1 ile 9999 mm arasında olmalı.")
    if (len(board.parts) > 2000 or len(board.vias) > 10000 or len(board.nets) > 10000 or len(board.holes) > 10000
            or len(board.pours) > 64 or len(board.silk) > 1000 or len(board.keepouts) > 64 or len(board.graphics) > 64):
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
    for graphic in board.graphics:
        if (not _label(graphic.name) or not _coordinates(graphic.x, graphic.y)
                or not _dimensions(graphic.width, graphic.height, minimum=.1) or graphic.layer not in SILK_LAYERS):
            raise ValueError("Geçersiz baskı grafiği.")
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
    if not board.sub_outlines:
        data.pop("sub_outlines", None)
    if not board.cut_lines:
        data.pop("cut_lines", None)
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
            "graphics": tuple(SilkGraphic(**{**g, "rects": tuple(tuple(r) for r in g.get("rects", ()))})
                              for g in data.get("graphics", ())),
            "sub_outlines": tuple(tuple(tuple(pt) for pt in poly) for poly in data.get("sub_outlines", ())),
            "cut_lines": tuple((tuple(seg[0]), tuple(seg[1])) for seg in data.get("cut_lines", ())),
        })
        validate_board(board)
        return board
    except (AttributeError, KeyError, OverflowError, TypeError, plistlib.InvalidFileException) as error:
        raise ValueError("PCB bölümündeki veriler okunamadı.") from error

