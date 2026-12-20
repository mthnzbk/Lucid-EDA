from collections import defaultdict
from dataclasses import replace
from itertools import pairwise
from math import hypot

from PySide6.QtCore import QRectF

from .geometry import (
    _Copper, _GEOMETRY_SCALE, _closed_points, _copper_gap, _hole_copper, _pcb_copper, _polygon_path,
    _poured_islands, _shape_inside_polygon, _shape_path, _squared_distance, point_in_polygon,
)
from .schema import (
    EPSILON, Board, PadRef, Point, Violation, _dimensions, board_holes, board_outline, copper_layers,
    net_rule, pad_dimensions, pad_position, rotate_point, validate_board,
)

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
