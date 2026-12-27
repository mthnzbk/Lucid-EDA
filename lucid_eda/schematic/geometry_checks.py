from collections import defaultdict

from .model import Endpoint, simplify_route


def overlaps(sheet, net_index):
    by_point = defaultdict(list)
    for part in sheet.components.values():
        for pin in sheet.symbol(part.kind).pins:
            endpoint = Endpoint(part.ref, pin.key)
            by_point[sheet.position_of(endpoint)].append(endpoint)
    for point, pins in by_point.items():
        if len({net_index(pin) for pin in pins}) > 1:
            yield point, pins


def unjoined_branches(sheet, net_index):
    horizontal, vertical = defaultdict(list), defaultdict(list)
    ends = []
    for wire in sheet.wires:
        points = simplify_route(sheet.route_points(wire))
        if len(points) < 2:
            continue
        net = net_index(wire.start)
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            if y1 == y2:
                horizontal[y1].append((min(x1, x2), max(x1, x2), net, wire))
            else:
                vertical[x1].append((min(y1, y2), max(y1, y2), net, wire))
        ends.extend(((wire.start, points[0], points[1], net), (wire.end, points[-1], points[-2], net)))

    seen = set()
    for endpoint, (x, y), (adjacent_x, _), net in ends:
        runs, coordinate = (vertical[x], y) if adjacent_x != x else (horizontal[y], x)
        for start, end, other, wire in runs:
            key = (endpoint, wire)
            if other != net and start < coordinate < end and key not in seen:
                seen.add(key)
                yield endpoint, wire, (x, y)
