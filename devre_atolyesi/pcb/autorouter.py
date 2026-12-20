from collections import defaultdict
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from math import floor, hypot, sqrt
from re import fullmatch
from time import monotonic

from .model import (
    Board, PadRef, Track, Via, board_holes, board_outline, check_board, copper_layers, hole_span,
    net_rule, pad_dimensions, pad_drill_span, pad_islands, pad_position, point_in_polygon, polygon_edges, ratsnest,
)


@dataclass(frozen=True)
class AutoRouteResult:
    board: Board
    completed: int
    remaining: int
    limited: bool = False
    automatic_length_mm: float = 0.0
    automatic_via_count: int = 0


def _result(board, completed, remaining, limited=False):
    length = sum(hypot(b[0] - a[0], b[1] - a[1])
                 for track in board.tracks if track.automatic
                 for a, b in zip(track.points, track.points[1:]))
    vias = sum(via.automatic for via in board.vias)
    return AutoRouteResult(board, completed, remaining, limited, length, vias)


def project_point(point, start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if not length_squared:
        return start
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    t = min(1., max(0., t))
    return start[0] + t * dx, start[1] + t * dy


def segment_distance(a, b, c, d):
    ax, ay = b[0] - a[0], b[1] - a[1]
    bx, by = d[0] - c[0], d[1] - c[1]
    determinant = ax * by - ay * bx
    if determinant:
        dx, dy = c[0] - a[0], c[1] - a[1]
        t, u = (dx * by - dy * bx) / determinant, (dx * ay - dy * ax) / determinant
        if 0 <= t <= 1 and 0 <= u <= 1:
            return 0.
    return min(hypot(point[0] - projection[0], point[1] - projection[1])
               for point, projection in ((a, project_point(a, c, d)), (b, project_point(b, c, d)),
                                         (c, project_point(c, a, b)), (d, project_point(d, a, b))))


def compact(points):
    result = []
    for point in points:
        if result and hypot(point[0] - result[-1][0], point[1] - result[-1][1]) < 1e-8:
            continue
        if len(result) >= 2:
            a, b = result[-2:]
            ab = b[0] - a[0], b[1] - a[1]
            bc = point[0] - b[0], point[1] - b[1]
            cross = ab[0] * bc[1] - ab[1] * bc[0]
            if abs(cross) < 1e-8 and ab[0] * bc[0] + ab[1] * bc[1] > 0:
                result[-1] = point
                continue
        result.append(point)
    return tuple(result)


def point_in_outline(point, outline):
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(outline, (*outline[1:], outline[0])):
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            inside = not inside
    return inside


def copper_rules(board, net, default_width=.3):
    manufacturing = board.manufacturing
    rule = net_rule(board, net)
    return max(default_width, rule.width, manufacturing.track_width), max(rule.clearance, manufacturing.clearance)


def default_priorities(net_names):
    def power_rank(net):
        name = net.upper()
        if name in {"GND", "AGND", "DGND", "PGND", "VSS", "0V"}:
            return 0
        if name in {"VCC", "VDD", "VBUS", "VBAT", "VIN", "VSYS", "AVCC", "VDDA"} or fullmatch(
            r"[+-]?(?:\d+V(?:\d+)?|\d+(?:\.\d+)?V)", name
        ):
            return 1
        return 2

    return tuple(sorted((net for net in net_names if power_rank(net) < 2), key=lambda net: (power_rank(net), net)))


def pad_size(pad):
    return pad_dimensions(pad)


def pad_span(part, pad, *, drill=False):
    if drill:
        first, last, diameter = pad_drill_span(part, pad)
        return first, last, diameter / 2
    center = pad_position(part, pad)
    width, height = pad_size(pad)
    if pad.shape == "oval":
        radius = min(width, height) / 2
        reach = abs(width - height) / 2
    elif pad.shape in {"rect", "roundrect"}:
        # A capsule enclosing the corners stays narrow enough for adjacent leads.
        radius = min(width, height) / sqrt(2)
        reach = abs(width - height) / 2
    else:
        radius = max(width, height) / 2
        reach = 0.
    if not reach:
        return center, center, radius
    turn = part.rotation + pad.angle + (90 if height > width else 0)
    dx, dy = (reach, 0.) if turn % 180 == 0 else (0., reach)
    return (center[0] - dx, center[1] - dy), (center[0] + dx, center[1] + dy), radius


class ObstacleMap:
    def __init__(self, board, net, clearance):
        self.board, self.clearance = board, clearance
        self.layers = copper_layers(board)
        pair_spacing = {other: pair.spacing for pair in board.differential_pairs
                        for current, other in ((pair.positive, pair.negative), (pair.negative, pair.positive)) if current == net}
        self.outline = board_outline(board) if board.outline else ()
        self.edges = tuple(zip(self.outline, (*self.outline[1:], *self.outline[:1])))
        self.shapes = defaultdict(list)
        self.existing_vias = {(via.x, via.y) for via in board.vias if via.net == net}
        self.drills = []
        self.keepouts = defaultdict(list)
        self.cell_size = 4.
        self.edge_gap = board.manufacturing.edge
        self.via_drill = max(.35, board.manufacturing.drill)
        self.via_diameter = max(.9, self.via_drill + 2 * board.manufacturing.annular)
        for region in board.keepouts:
            xs, ys = zip(*region.points)
            bounds = min(xs), min(ys), max(xs), max(ys)
            data = bounds, region.points, tuple(polygon_edges(region.points))
            for layer in region.layers:
                self.keepouts[layer].append(data)
        pad_nets = {ref: item.name for item in board.nets for ref in item.pads}
        for part in board.parts:
            for pad in part.footprint.pads:
                assignment = pad_nets.get(PadRef(part.id, pad.number))
                if assignment != net:
                    self.add(self.layers if pad.drill else pad.layers, pad_span(part, pad), assignment, f"{part.ref}.{pad.number} padinin açıklığı")
                if pad.drill:
                    self.drills.append(pad_span(part, pad, drill=True))
        for track in board.tracks:
            if track.net != net:
                for a, b in zip(track.points, track.points[1:]):
                    self.add((track.layer,), (a, b, track.width / 2), track.net, f"{track.net} yolunun açıklığı", pair_spacing.get(track.net, 0.))
        for via in board.vias:
            location = via.x, via.y
            if via.net != net:
                self.add(self.layers, (location, location, via.diameter / 2), via.net, f"{via.net} viasının açıklığı")
            self.drills.append((location, location, via.drill / 2))
        for hole in board_holes(board):
            a, b, diameter = hole_span(hole)
            span = a, b, diameter / 2
            self.add(self.layers, span, None, "Montaj deliğinin çevresindeki açıklık")
            self.drills.append(span)

    def cells(self, a, b, margin):
        scale = self.cell_size
        x1, x2 = floor((min(a[0], b[0]) - margin) / scale), floor((max(a[0], b[0]) + margin) / scale)
        y1, y2 = floor((min(a[1], b[1]) - margin) / scale), floor((max(a[1], b[1]) + margin) / scale)
        for row in range(y1, y2 + 1):
            for col in range(x1, x2 + 1):
                yield col, row

    def add(self, layers, span, net, description, extra_clearance=0.):
        a, b, radius = span
        gap = max(self.clearance, copper_rules(self.board, net)[1], extra_clearance)
        for cell in self.cells(a, b, radius + gap):
            for layer in layers:
                self.shapes[(layer, *cell)].append((a, b, radius + gap, description))

    def clear(self, layer, a, b, radius):
        return self.blocker(layer, a, b, radius) is None

    def blocker(self, layer, a, b, radius):
        margin = radius + self.edge_gap
        if (min(a[0], b[0], a[1], b[1]) < margin
                or max(a[0], b[0]) + margin > self.board.width
                or max(a[1], b[1]) + margin > self.board.height):
            return "Kart kenarına bakır açıklığı"
        if self.outline and (not point_in_outline(a, self.outline) or not point_in_outline(b, self.outline)
                             or any(segment_distance(a, b, c, d) < margin for c, d in self.edges)):
            return "Kart kenarına bakır açıklığı"
        for (left, top, right, bottom), points, edges in self.keepouts.get(layer, ()):
            if (left > max(a[0], b[0]) + radius or top > max(a[1], b[1]) + radius
                    or right < min(a[0], b[0]) - radius or bottom < min(a[1], b[1]) - radius):
                continue
            if (point_in_polygon(a, points) or point_in_polygon(b, points)
                    or any(segment_distance(a, b, c, d) <= radius for c, d in edges)):
                return "Bakır yasak bölgesi"
        for cell in self.cells(a, b, radius):
            for c, d, reach, description in self.shapes.get((layer, *cell), ()):
                if (min(c[0], d[0]) - reach - radius > max(a[0], b[0])
                        or max(c[0], d[0]) + reach + radius < min(a[0], b[0])
                        or min(c[1], d[1]) - reach - radius > max(a[1], b[1])
                        or max(c[1], d[1]) + reach + radius < min(a[1], b[1])):
                    continue
                if segment_distance(a, b, c, d) < reach + radius + 1e-7:
                    return description
        return None

    def can_switch(self, point):
        if point in self.existing_vias:
            return True
        return (all(self.clear(side, point, point, self.via_diameter / 2) for side in self.layers)
                and all(segment_distance(point, point, a, b) >= self.via_drill / 2 + radius + self.clearance
                        for a, b, radius in self.drills))


def _short_routes(start, end):
    dx, dy = abs(end[0] - start[0]), abs(end[1] - start[1])
    if not dx or not dy or abs(dx - dy) < 1e-7:
        yield start, end
    diagonal = min(dx, dy)
    sx, sy = (1 if end[0] > start[0] else -1), (1 if end[1] > start[1] else -1)
    for corner in ((start[0] + sx * diagonal, start[1] + sy * diagonal),
                   (end[0] - sx * diagonal, end[1] - sy * diagonal),
                   (start[0], end[1]), (end[0], start[1])):
        points = compact((start, corner, end))
        if len(points) > 1:
            yield points


_MOVES = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))


def _grid_route(space, start, end, start_layers, end_layers, width, step, deadline, max_cells, *, allow_vias=True):
    alternative = {side: tuple(other for other in space.layers if other != side) for side in space.layers}
    def position(node):
        return round(node[0] * step, 6), round(node[1] * step, 6)

    def access(point, layers):
        x, y = round(point[0] / step), round(point[1] / step)
        result = {}
        for layer in layers:
            for row in range(y - 1, y + 2):
                for col in range(x - 1, x + 2):
                    node = col, row, layer
                    at = position(node)
                    if space.clear(layer, point, at, width / 2):
                        result[node] = hypot(point[0] - at[0], point[1] - at[1])
        return result

    def heuristic(node):
        x, y = position(node)
        dx, dy = abs(x - end[0]), abs(y - end[1])
        return max(dx, dy) + (sqrt(2) - 1) * min(dx, dy)

    initial, targets = access(start, start_layers), access(end, end_layers)
    if not initial or not targets:
        return None
    queue, best, parent = [], dict(initial), {node: None for node in initial}
    for node, cost in initial.items():
        heappush(queue, (cost + heuristic(node), cost, node))
    explored = 0
    while queue and explored < max_cells:
        if explored % 32 == 0 and monotonic() >= deadline:
            break
        _, cost, node = heappop(queue)
        if cost != best[node]:
            continue
        explored += 1
        if node in targets:
            ordered = [node]
            while (previous := parent[ordered[-1]]) is not None:
                ordered.append(previous)
            return tuple((position(key), key[2]) for key in reversed(ordered))

        x, y, side = node
        pos = position(node)
        for dx, dy in _MOVES:
            neighbor = x + dx, y + dy, side
            new_cost = cost + (sqrt(2) if dx and dy else 1) * step
            if new_cost >= best.get(neighbor, float("inf")):
                continue
            if not space.clear(side, pos, position(neighbor), width / 2):
                continue
            best[neighbor], parent[neighbor] = new_cost, node
            heappush(queue, (new_cost + heuristic(neighbor), new_cost, neighbor))
        if allow_vias:
            new_cost = cost + (1. if pos in space.existing_vias else 22.)
            can_switch = None
            for other in alternative[side]:
                neighbor = x, y, other
                if new_cost < best.get(neighbor, float("inf")):
                    if can_switch is None:
                        can_switch = space.can_switch(pos)
                    if not can_switch:
                        break
                    best[neighbor], parent[neighbor] = new_cost, node
                    heappush(queue, (new_cost + heuristic(neighbor), new_cost, neighbor))
    return None


def _grid_tracks(net, width, start, end, route, space):
    segment = [start]
    layer = route[0][1]
    tracks, vias = [], []
    for position, next_layer in route:
        if next_layer == layer:
            segment.append(position)
            continue
        points = compact((*segment, position))
        if len(points) > 1:
            tracks.append(Track(net, layer, width, points, automatic=True))
        if position not in space.existing_vias and not any((via.x, via.y) == position for via in vias):
            vias.append(Via(net, *position, diameter=space.via_diameter, drill=space.via_drill, automatic=True))
        segment, layer = [position], next_layer
    points = compact((*segment, end))
    if len(points) > 1:
        tracks.append(Track(net, layer, width, points, automatic=True))
    return tuple(tracks), tuple(vias)


def manual_route(space, layer, start, end, width, grid, *, x_first=True, angle=90):
    if start == end:
        return (start,), True
    bends = ((end[0], start[1]), (start[0], end[1]))
    if not x_first:
        bends = bends[::-1]
    orthogonal = [compact((start, bend, end)) for bend in bends]
    diagonal = [points for points in dict.fromkeys(_short_routes(start, end))
                if len(points) == 2 or any(a[0] != b[0] and a[1] != b[1] for a, b in zip(points, points[1:]))]
    if not x_first:
        diagonal.reverse()
    candidates = (diagonal + orthogonal) if angle == 45 else (orthogonal + diagonal)
    preferred = candidates[0]
    for points in candidates:
        if all(space.clear(layer, a, b, width / 2) for a, b in zip(points, points[1:])):
            return points, True
    if not space.clear(layer, end, end, width / 2):
        return preferred, False
    route = _grid_route(space, start, end, (layer,), (layer,), width, min(grid, .5), monotonic() + .022, 700,
                        allow_vias=False)
    if route:
        return compact((start, *(position for position, _ in route), end)), True
    return preferred, False


def _connection_layers(board):
    parts = {part.id: part for part in board.parts}
    result = defaultdict(set)
    for net in board.nets:
        for ref in net.pads:
            part = parts[ref.part]
            pad = next(pad for pad in part.footprint.pads if pad.number == ref.number)
            result[(net.name, pad_position(part, pad))].update(copper_layers(board) if pad.drill else pad.layers)
    return result


def hard_violations(board):
    return {(item.rule, item.message, tuple(round(value, 6) for value in item.point) if item.point else None)
            for item in check_board(board) if item.rule not in {"unrouted", "pair_length"}}


def keeps_connections(before, after):
    return all(len(group) == 1 or any(group <= connected for connected in after.get(net, ()))
               for net, groups in before.items() for group in groups)


def autoroute(board: Board, *, width=.3, grid=.5, seconds=2., max_wires=32, priorities=None,
              only_nets=None, _allow_ripup=True) -> AutoRouteResult:
    """Preserve existing copper while trying priority nets and then nearby connections."""
    deadline = monotonic() + seconds
    grid = max(.25, grid)
    def open_connections(candidate):
        return tuple(wire for wire in ratsnest(candidate) if only_nets is None or wire[0] in only_nets)

    missing = open_connections(board)
    start_count = len(missing)
    if (start_count == 0 or len(board.tracks) > 500 or sum(len(p.footprint.pads) for p in board.parts) > 512
            or sum(len(t.points) for t in board.tracks) > 3500):
        return _result(board, 0, start_count, start_count > 0)
    accepted, failed, attempts = board, set(), 0
    order = default_priorities(net.name for net in board.nets) if priorities is None else priorities
    ranks = {net: index for index, net in enumerate(dict.fromkeys(order))}
    existing_issues = hard_violations(board)
    islands = pad_islands(board)
    layers = _connection_layers(board)
    last_retry = start_count
    while missing and attempts < max_wires and monotonic() < deadline:
        wire = min((wire for wire in missing if wire not in failed), default=None,
                   key=lambda wire: (ranks.get(wire[0], len(ranks)),
                                     hypot(wire[1][0] - wire[2][0], wire[1][1] - wire[2][1]), wire))
        if wire is None:
            if len(missing) == last_retry:
                break
            last_retry = len(missing)
            failed.clear()
            continue
        net, start, end = wire
        attempts += 1
        track_width, clearance = copper_rules(accepted, net, width)
        space = ObstacleMap(accepted, net, clearance)
        start_layers = tuple(side for side in copper_layers(accepted) if side in layers[(net, start)])
        end_layers = tuple(side for side in copper_layers(accepted) if side in layers[(net, end)])
        joined = False

        def try_candidate(tracks, vias=()):
            candidate = replace(accepted, tracks=(*accepted.tracks, *tracks), vias=(*accepted.vias, *vias))
            if hard_violations(candidate) - existing_issues:
                return None
            remaining = open_connections(candidate)
            if len(remaining) >= len(missing):
                return None
            next_islands = pad_islands(candidate)
            return (candidate, remaining, next_islands) if keeps_connections(islands, next_islands) else None

        shared = tuple(side for side in start_layers if side in end_layers)
        for side in shared:
            for points in _short_routes(start, end):
                if not all(space.clear(side, a, b, track_width / 2) for a, b in zip(points, points[1:])):
                    continue
                if result := try_candidate((Track(net, side, track_width, points, automatic=True),)):
                    accepted, missing, islands = result
                    joined = True
                    break
            if joined:
                break
        if joined:
            continue
        wire_deadline = min(deadline, monotonic() + (1.05 if len(missing) <= 3 else .55))
        if shared:
            local_deadline = min(wire_deadline, monotonic() + .08)
            route = _grid_route(space, start, end, shared, shared, track_width, grid, local_deadline, 1100,
                                allow_vias=False)
            if route and (result := try_candidate(*_grid_tracks(net, track_width, start, end, route, space))):
                accepted, missing, islands = result
                continue
        alternate_grid = max(.125, grid / 2)
        for step, search_deadline in ((grid, min(wire_deadline, monotonic() + .30)), (alternate_grid, wire_deadline)):
            if monotonic() >= search_deadline:
                continue
            route = _grid_route(space, start, end, start_layers, end_layers, track_width, step, search_deadline, 6500)
            if route:
                tracks, vias = _grid_tracks(net, track_width, start, end, route, space)
                if len(vias) <= 4 and (result := try_candidate(tracks, vias)):
                    accepted, missing, islands = result
                    break
        else:
            failed.add(wire)
    if _allow_ripup and missing and monotonic() < deadline and attempts < max_wires:
        failed_nets = tuple(dict.fromkeys(w[0] for w in missing))
        for bnet in tuple(dict.fromkeys(t.net for t in accepted.tracks if t.automatic and not t.locked and t.net not in failed_nets))[:3]:
            if monotonic() >= deadline:
                break
            stripped = rip_up_automatic(accepted, (bnet,))
            retry = autoroute(stripped, width=width, grid=grid, seconds=min(.9, deadline - monotonic()), max_wires=max_wires,
                              priorities=(*failed_nets, bnet), only_nets=only_nets, _allow_ripup=False)
            if retry.remaining < len(missing) and not (hard_violations(retry.board) - existing_issues) and keeps_connections(islands, pad_islands(retry.board)):
                accepted, missing, islands = retry.board, open_connections(retry.board), pad_islands(retry.board)
                break
    limited = bool(missing) and (monotonic() >= deadline or attempts >= max_wires)
    return _result(accepted, start_count - len(missing), len(missing), limited)


def rip_up_automatic(board, nets):
    manual = [track for track in board.tracks if (not track.automatic or track.locked) and track.net in nets]

    def attached_to_manual(via):
        point = via.x, via.y
        return any(track.net == via.net
                   and any(segment_distance(point, point, a, b) <= (track.width + via.diameter) / 2
                           for a, b in zip(track.points, track.points[1:])) for track in manual)

    tracks = tuple(track for track in board.tracks if track.net not in nets or not track.automatic or track.locked)
    vias = tuple(via for via in board.vias if via.net not in nets or not via.automatic or via.locked or attached_to_manual(via))
    return replace(board, tracks=tracks, vias=vias)


def reroute(board, nets, **options):
    candidate = rip_up_automatic(board, nets)
    result = autoroute(candidate, only_nets=nets, **options)
    if hard_violations(result.board) - hard_violations(board) or not keeps_connections(
            pad_islands(board), pad_islands(result.board)):
        raise ValueError("Seçilen netlerin mevcut bağlantılarını koruyan bir güzergâh bulunamadı.")
    return result
