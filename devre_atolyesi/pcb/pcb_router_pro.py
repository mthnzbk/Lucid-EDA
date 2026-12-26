from dataclasses import replace
from math import hypot
from time import monotonic

from .autorouter import _grid_route, compact, hard_violations, keeps_connections, manual_route
from .model import Track, net_track_lengths, pad_islands


def smart_walkaround_route(space, layer, start, end, width, grid, *, x_first=True, angle=45):
    """Try direct/45-deg route, then perpendicular 45-deg detours, then deeper grid walkaround."""
    points, allowed = manual_route(space, layer, start, end, width, grid, x_first=x_first, angle=angle)
    if allowed:
        return points, True
    if not space.clear(layer, end, end, width / 2):
        return points, False

    dx, dy = end[0] - start[0], end[1] - start[1]
    length = hypot(dx, dy)
    if length >= 1.0:
        ux, uy = dx / length, dy / length
        mx, my = (start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0
        for dist in (1.0, 2.0, 3.5, 5.0):
            for side in (1.0, -1.0):
                wp = (round(mx - side * dist * uy, 2), round(my + side * dist * ux, 2))
                if not space.clear(layer, wp, wp, width / 2):
                    continue
                p1, ok1 = manual_route(space, layer, start, wp, width, grid, x_first=x_first, angle=angle)
                if not ok1:
                    continue
                p2, ok2 = manual_route(space, layer, wp, end, width, grid, x_first=x_first, angle=angle)
                if ok2:
                    return compact((*p1[:-1], *p2)), True

    route = _grid_route(
        space, start, end, (layer,), (layer,), width, min(grid, 0.4), monotonic() + 0.045, 1400, allow_vias=False,
    )
    if route:
        return compact((start, *(pos for pos, _ in route), end)), True
    return points, False


def shove_blocking_tracks(board, new_track: Track, clearance: float) -> tuple:
    """Attempt to nudge unlocked blocking tracks perpendicularly so `new_track` fits cleanly."""
    if len(new_track.points) < 2:
        return board, 0
    before_issues = hard_violations(board)
    connected = pad_islands(board)

    candidate = board
    shoved = 0
    for idx, other in enumerate(board.tracks):
        if other.layer != new_track.layer or other.net == new_track.net or other.locked or len(other.points) < 2:
            continue
        odx = other.points[-1][0] - other.points[0][0]
        ody = other.points[-1][1] - other.points[0][1]
        olen = hypot(odx, ody) or 1.0
        nx, ny = -ody / olen, odx / olen
        step = new_track.width / 2 + other.width / 2 + clearance + 0.25
        nudged = None
        for scale in (1.0, 1.6, -1.0, -1.6):
            shift_x, shift_y = round(nx * step * scale, 3), round(ny * step * scale, 3)
            if len(other.points) == 2:
                pts = (
                    other.points[0],
                    (round(other.points[0][0] + shift_x, 3), round(other.points[0][1] + shift_y, 3)),
                    (round(other.points[1][0] + shift_x, 3), round(other.points[1][1] + shift_y, 3)),
                    other.points[1],
                )
            else:
                pts = (
                    other.points[0],
                    *((round(px + shift_x, 3), round(py + shift_y, 3)) for px, py in other.points[1:-1]),
                    other.points[-1],
                )
            moved = replace(other, points=compact(pts), automatic=False)
            tracks = (*candidate.tracks[:idx], moved, *candidate.tracks[idx + 1:])
            trial = replace(candidate, tracks=(*tracks, new_track))
            if hard_violations(trial) <= before_issues and keeps_connections(connected, pad_islands(trial)):
                nudged = replace(candidate, tracks=tracks)
                break
        if nudged is not None:
            candidate = nudged
            shoved += 1
            if hard_violations(replace(candidate, tracks=(*candidate.tracks, new_track))) <= before_issues:
                return candidate, shoved
    return board, 0


def interactive_diff_pair_paths(start_p, start_n, end_mid, spacing: float, *, angle: int = 45):
    """Build parallel P/N paths offset by ±spacing/2 and return `(pts_p, pts_n, delta_mm)`."""
    mx0, my0 = (start_p[0] + start_n[0]) / 2.0, (start_p[1] + start_n[1]) / 2.0
    dx, dy = end_mid[0] - mx0, end_mid[1] - my0
    length = hypot(dx, dy) or 1.0
    ux, uy = -dy / length, dx / length
    half = max(0.1, spacing / 2.0)

    def offset_path(sign: float):
        ep = (round(end_mid[0] + sign * half * ux, 3), round(end_mid[1] + sign * half * uy, 3))
        if angle == 45 and abs(dx) > 0.2 and abs(dy) > 0.2:
            d = min(abs(dx), abs(dy))
            bx = round(mx0 + (d if dx > 0 else -d) + sign * half * ux, 3)
            by = round(my0 + (d if dy > 0 else -d) + sign * half * uy, 3)
            return compact(((round(mx0 + sign * half * ux, 3), round(my0 + sign * half * uy, 3)), (bx, by), ep))
        return compact(((round(mx0 + sign * half * ux, 3), round(my0 + sign * half * uy, 3)), ep))

    pts_p, pts_n = offset_path(1.0), offset_path(-1.0)
    lp = sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts_p, pts_p[1:]))
    ln = sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts_n, pts_n[1:]))
    return pts_p, pts_n, round(abs(lp - ln), 3)


def diff_pair_length_delta(board, pair) -> tuple[float, float, float]:
    lengths = net_track_lengths(board)
    lp, ln = lengths.get(pair.positive, 0.0), lengths.get(pair.negative, 0.0)
    return lp, ln, abs(lp - ln)
