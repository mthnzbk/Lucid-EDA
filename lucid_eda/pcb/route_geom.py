from math import hypot, sqrt

from .model import pad_dimensions, pad_drill_span, pad_position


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
    elif pad.shape in {"rect", "roundrect", "square"}:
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
