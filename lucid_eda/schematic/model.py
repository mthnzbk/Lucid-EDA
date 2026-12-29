from collections.abc import Collection
from dataclasses import dataclass, field, replace
from itertools import count, pairwise
from uuid import uuid4

from .library import SYMBOLS, Pin, Symbol

GRID = 16
Point = tuple[int, int]
SCHEMATIC_MARKERS = frozenset({"ground", "vcc", "net_label", "sheet_port", "power_flag", "bus", "bus_tap"})
VIRTUAL_INSTRUMENTS = frozenset({"voltmeter", "ammeter", "logic_probe"})


def snap(x: float, y: float) -> Point:
    return round(x / GRID) * GRID, round(y / GRID) * GRID


@dataclass(frozen=True)
class PartOptions:
    scope: str = "global"
    direction: str = "bidirectional"
    source: str = ""
    exclusions: tuple[str, ...] = ()
    alternatives: tuple[str, ...] = ()
    expected: str = ""
    condition: str = ""
    package: str = ""
    package_ref: str = ""
    unit: str = ""
    firmware_path: str = ""
    firmware_hex: str = ""


@dataclass
class Component:
    ref: str
    kind: str
    value: str
    position: Point
    rotation: int = 0
    mirror_x: bool = False
    mirror_y: bool = False
    tolerance: str = ""
    part_number: str = ""
    uid: str = field(default_factory=lambda: uuid4().hex)
    options: PartOptions = field(default_factory=PartOptions)


@dataclass(frozen=True)
class Note:
    position: Point
    text: str


@dataclass(frozen=True, order=True)
class Endpoint:
    ref: str
    pin: str


@dataclass(frozen=True)
class Wire:
    start: Endpoint
    end: Endpoint
    corners: tuple[Point, ...] = ()

    @property
    def endpoints(self) -> frozenset[Endpoint]:
        return frozenset((self.start, self.end))


@dataclass(frozen=True)
class WireTap:
    wire: Wire
    segment: int
    position: Point


WireTarget = Endpoint | WireTap


def wire_points(start: Point, end: Point, corners: tuple[Point, ...] = ()) -> list[Point]:
    points = [start]
    for x, y in (*corners, end):
        previous_x, previous_y = points[-1]
        if x != previous_x and y != previous_y:
            points.append((x, previous_y))
        if (x, y) != points[-1]:
            points.append((x, y))
    return points


def on_segment(point: Point, start: Point, end: Point) -> bool:
    x, y = point
    return (
        min(start[0], end[0]) <= x <= max(start[0], end[0])
        and min(start[1], end[1]) <= y <= max(start[1], end[1])
    )


def simplify_route(points: list[Point], keep: Collection[Point] = ()) -> list[Point]:
    result: list[Point] = []
    for point in points:
        if result and point == result[-1]:
            continue
        if len(result) >= 2:
            first, middle = result[-2:]
            aligned = first[0] == middle[0] == point[0] or first[1] == middle[1] == point[1]
            if aligned and middle not in keep and on_segment(middle, first, point):
                result.pop()
        result.append(point)
    return result


def reshape_route(
    points: list[Point], index: int, target: Point, segment: bool, keep: Collection[Point] = (),
) -> list[Point]:
    previous, following = points[index:index + 2]
    x, y = target
    if segment:
        if previous[1] == following[1]:
            first, last = (previous[0], y), (following[0], y)
        else:
            first, last = (x, previous[1]), (x, following[1])
        prefix = points[:index] if index else [previous]
        suffix = points[index + 2:] if index + 2 < len(points) else [following]
        route = prefix + [first, last] + suffix
    else:
        first = points[index - 1]
        incoming = (first[0], y) if first[1] == previous[1] else (x, first[1])
        outgoing = (following[0], y) if previous[1] == following[1] else (x, following[1])
        if first[1] == previous[1] == following[1]:
            incoming = x, first[1]
            keep = (*keep, target)
        elif first[0] == previous[0] == following[0]:
            incoming = first[0], y
            keep = (*keep, target)
        route = points[:index] + [incoming, target, outgoing] + points[index + 1:]
    return simplify_route(route, keep)


def remove_route_corner(points: list[Point], index: int, keep: Collection[Point] = ()) -> list[Point]:
    previous, corner, following = points[index - 1:index + 2]
    replacement = []
    if previous[0] != following[0] and previous[1] != following[1]:
        options = ((previous[0], following[1]), (following[0], previous[1]))
        replacement.append(next(point for point in options if point != corner))
    return simplify_route(points[:index] + replacement + points[index + 1:], keep)


@dataclass
class Schematic:
    components: dict[str, Component] = field(default_factory=dict)
    wires: list[Wire] = field(default_factory=list)
    junctions: dict[str, Point] = field(default_factory=dict)
    symbols: dict[str, Symbol] = field(default_factory=dict)
    no_connect: set[Endpoint] = field(default_factory=set)
    notes: dict[str, Note] = field(default_factory=dict)

    def copy(self) -> "Schematic":
        return Schematic(
            {ref: replace(component) for ref, component in self.components.items()},
            self.wires.copy(),
            self.junctions.copy(),
            self.symbols.copy(),
            self.no_connect.copy(),
            self.notes.copy(),
        )

    def symbol(self, kind: str) -> Symbol:
        return self.symbols[kind] if kind in self.symbols else SYMBOLS[kind]

    def place(self, kind: str, position: Point, reserved: Collection[str] = ()) -> Component:
        symbol = self.symbol(kind)
        ref = self.next_ref(symbol.prefix, reserved)
        value = ref.removeprefix("#") if kind in {"net_label", "sheet_port"} else symbol.value
        component = Component(ref, kind, value, position)
        self.components[ref] = component
        return component

    def next_ref(self, prefix: str, reserved: Collection[str] = ()) -> str:
        occupied = {
            ref.casefold() for refs in (self.components, self.junctions, self.notes, reserved) for ref in refs
        }
        occupied.update(part.options.package_ref.casefold() for part in self.components.values() if part.options.package_ref)
        for index in count(1):
            ref = f"{prefix}{index}"
            if ref.casefold() not in occupied:
                return ref

    def rename_component(self, old: str, new: str):
        if old == new:
            return
        occupied = (self.components.keys() | self.junctions.keys() | self.notes.keys()) - {old}
        if any(ref.casefold() == new.casefold() for ref in occupied):
            raise ValueError(f"Bu referans zaten kullanılıyor · {new}")
        self.components[old].ref = new
        self.components = {new if key == old else key: part for key, part in self.components.items()}

        def renamed(pin: Endpoint) -> Endpoint:
            return Endpoint(new, pin.pin) if pin.ref == old else pin

        self.wires = [
            replace(wire, start=renamed(wire.start), end=renamed(wire.end)) if old in (wire.start.ref, wire.end.ref)
            else wire for wire in self.wires
        ]
        self.no_connect = {renamed(pin) for pin in self.no_connect}

    def pin(self, endpoint: Endpoint) -> Pin:
        component = self.components[endpoint.ref]
        for pin in self.symbol(component.kind).pins:
            if pin.key == endpoint.pin:
                return pin
        raise ValueError(f"Bilinmeyen bileşen ucu: {endpoint.ref}.{endpoint.pin}")

    def position_of(self, endpoint: Endpoint) -> Point:
        if not endpoint.pin:
            return self.junctions[endpoint.ref]
        pin = self.pin(endpoint)
        component = self.components[endpoint.ref]
        x, y = ((pin.x, pin.y), (-pin.y, pin.x), (-pin.x, -pin.y), (pin.y, -pin.x))[component.rotation // 90]
        x = -x if component.mirror_x else x
        y = -y if component.mirror_y else y
        return component.position[0] + x, component.position[1] + y

    def route_points(self, wire: Wire) -> list[Point]:
        return wire_points(self.position_of(wire.start), self.position_of(wire.end), wire.corners)

    def target_position(self, target: WireTarget) -> Point:
        return target.position if isinstance(target, WireTap) else self.position_of(target)

    def tap_is_horizontal(self, tap: WireTap) -> bool:
        points = self.route_points(tap.wire)
        return points[tap.segment][1] == points[tap.segment + 1][1]

    def branch_corners(
        self, start: WireTarget, end: WireTarget | Point, corners: tuple[Point, ...],
    ) -> tuple[Point, ...]:
        start_horizontal = self.tap_is_horizontal(start) if isinstance(start, WireTap) else None
        end_horizontal = self.tap_is_horizontal(end) if isinstance(end, WireTap) else None
        if start_horizontal is None and end_horizontal is None:
            return corners

        x1, y1 = self.target_position(start)
        x2, y2 = end if isinstance(end, tuple) else self.target_position(end)
        if not corners and start_horizontal == end_horizontal:
            # Parallel runs need a middle leg to approach both wires at right angles.
            if start_horizontal and x1 != x2:
                y = (y1 + y2) // 2
                y = y if y not in (y1, y2) else y + GRID
                return (x1, y), (x2, y)
            if not start_horizontal and y1 != y2:
                x = (x1 + x2) // 2
                x = x if x not in (x1, x2) else x + GRID
                return (x, y1), (x, y2)

        points = [(x1, y1), *corners, (x2, y2)]
        if start_horizontal:
            points.insert(1, (x1, points[1][1]))
        if end_horizontal is False:
            points.insert(-1, (points[-2][0], y2))
        distinct = [points[0], *(point for previous, point in pairwise(points) if point != previous)]
        return tuple(distinct[1:-1])

    def connect(self, wire: Wire) -> None:
        for endpoint in wire.endpoints:
            if endpoint.pin:
                self.pin(endpoint)
            elif endpoint.ref not in self.junctions:
                raise ValueError(f"Bilinmeyen bağlantı noktası: {endpoint.ref}")
        if wire.start == wire.end or any(item.endpoints == wire.endpoints for item in self.wires):
            raise ValueError("Bu iki uç için geçerli ve benzersiz bir bağlantı seçin.")
        self.wires.append(wire)
        self.no_connect.difference_update(wire.endpoints)

    def connect_route(self, start: WireTarget, end: WireTarget, corners: tuple[Point, ...]) -> None:
        if isinstance(start, Endpoint) and isinstance(end, Endpoint):
            self.connect(Wire(start, end, corners))
            return
        if isinstance(start, WireTap) and isinstance(end, WireTap) and start.wire == end.wire:
            raise ValueError("Dal için farklı bir kablo veya uç seçin.")
        # A failed branch must leave both the original wire and its endpoints intact.
        draft = Schematic(self.components, self.wires.copy(), self.junctions.copy(), self.symbols, self.no_connect.copy())
        first = draft._split_wire(start) if isinstance(start, WireTap) else start
        last = draft._split_wire(end) if isinstance(end, WireTap) else end
        draft.connect(Wire(first, last, self.branch_corners(start, end, corners)))
        self.wires[:] = draft.wires
        self.junctions.update(draft.junctions)
        self.no_connect = draft.no_connect

    def _split_wire(self, tap: WireTap) -> Endpoint:
        wire, segment, position = tap.wire, tap.segment, tap.position
        if wire not in self.wires:
            raise ValueError("Dallanılacak kablo artık şemada yok.")
        points = self.route_points(wire)
        if (
            not 0 <= segment < len(points) - 1
            or position in (points[0], points[-1])
            or not on_segment(position, points[segment], points[segment + 1])
        ):
            raise ValueError("Kablo üzerinde geçerli bir dallanma noktası seçin.")

        before, after = points[1:segment + 1], points[segment + 1:-1]
        if before and before[-1] == position:
            before.pop()
        if after and after[0] == position:
            after.pop(0)
        endpoint = Endpoint(self.next_ref("#J"), "")
        self.junctions[endpoint.ref] = position
        index = self.wires.index(wire)
        self.wires[index:index + 1] = [Wire(wire.start, endpoint, tuple(before)), Wire(endpoint, wire.end, tuple(after))]
        return endpoint

    def remove(self, refs: set[str], wires: set[Wire]) -> None:
        for ref in refs:
            if ref in self.components:
                del self.components[ref]
            else:
                del self.junctions[ref]
        self.wires[:] = [
            wire for wire in self.wires
            if wire not in wires and wire.start.ref not in refs and wire.end.ref not in refs
        ]
        attached = {endpoint.ref for wire in self.wires for endpoint in wire.endpoints if not endpoint.pin}
        for ref in self.junctions.keys() - attached:
            del self.junctions[ref]
        self.no_connect = {endpoint for endpoint in self.no_connect if endpoint.ref not in refs}

    def named_net(self, endpoint: Endpoint) -> str:
        if not endpoint.pin:
            return ""
        component = self.components[endpoint.ref]
        if component.kind == "ground":
            return "GND"
        if component.kind == "vcc":
            return component.value.strip() or "VCC"
        return component.value.strip() if component.kind in {"net_label", "bus_tap", "sheet_port"} else ""

    def network_name(self, endpoint: Endpoint, *, module: bool = False) -> str:
        if not endpoint.pin:
            return ""
        part = self.components[endpoint.ref]
        if part.kind == "sheet_port" and module:
            return ""
        return self.named_net(endpoint) if part.options.scope == "global" else ""

    def _connected_groups(self) -> list[set[Endpoint]]:
        parent: dict[Endpoint, Endpoint] = {}
        aliases: dict[tuple[str, str], Endpoint] = {}

        def root(endpoint: Endpoint) -> Endpoint:
            parent.setdefault(endpoint, endpoint)
            while parent[endpoint] != endpoint:
                parent[endpoint] = parent[parent[endpoint]]
                endpoint = parent[endpoint]
            return endpoint

        def merge(first: Endpoint, second: Endpoint) -> None:
            parent[root(first)] = root(second)

        for component in self.components.values():
            for pin in self.symbol(component.kind).pins:
                endpoint = Endpoint(component.ref, pin.key)
                name = self.named_net(endpoint)
                scope = component.options.scope if component.kind in {"net_label", "bus_tap", "sheet_port"} else "global"
                key = (f"@{scope}", name) if name else (component.options.package or component.ref, pin.electrical or pin.key)
                merge(aliases.setdefault(key, endpoint), endpoint)
        for wire in self.wires:
            merge(wire.start, wire.end)
        for ref in self.junctions:
            root(Endpoint(ref, ""))

        groups: dict[Endpoint, set[Endpoint]] = {}
        for endpoint in parent:
            groups.setdefault(root(endpoint), set()).add(endpoint)
        return list(groups.values())

    def net_at(self, endpoint: Endpoint) -> set[Endpoint]:
        return next((group for group in self._connected_groups() if endpoint in group), set())

    def nets(self) -> list[list[Endpoint]]:
        attached_pins = {endpoint for wire in self.wires for endpoint in wire.endpoints if endpoint.pin}
        return sorted(
            sorted(endpoint for endpoint in group if endpoint.pin)
            for group in self._connected_groups() if attached_pins.intersection(group)
        )

    def issues(self) -> list[tuple[str, Endpoint]]:
        counts: dict[Endpoint, int] = {}
        for wire in self.wires:
            for endpoint in wire.endpoints:
                counts[endpoint] = counts.get(endpoint, 0) + 1
        issues = []
        for ref in self.junctions:
            endpoint = Endpoint(ref, "")
            if counts.get(endpoint, 0) < 2:
                issues.append(("Açıkta kablo ucu", endpoint))
        attached = {
            (part.options.package, pin.electrical or endpoint.pin)
            for endpoint in counts if endpoint.pin
            for part, pin in [(self.components[endpoint.ref], self.pin(endpoint))]
            if part.options.package
        }
        for component in self.components.values():
            for pin in self.symbol(component.kind).pins:
                endpoint = Endpoint(component.ref, pin.key)
                shared = (component.options.package, pin.electrical or pin.key) in attached
                if endpoint not in counts and endpoint not in self.no_connect and not shared:
                    issues.append((f"Bağlanmamış pin · {endpoint.ref}.{endpoint.pin}", endpoint))
        return issues
