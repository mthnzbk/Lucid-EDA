from dataclasses import replace
from math import hypot

from .autorouter import ObstacleMap, copper_rules, manual_route
from .model import Track, check_board, copper_layers, pad_dimensions, pad_position


def apply_teardrops(board, ratio: float = 0.45) -> tuple:
    """Add tapered teardrop reinforcement stubs where tracks meet pads."""
    pad_lookup = {}
    for part in board.parts:
        for pad in part.footprint.pads:
            pos = pad_position(part, pad)
            w, h = pad_dimensions(pad)
            pad_lookup[(part.id, pad.number)] = (pos, min(w, h), pad.layers)

    existing_stubs = {
        (t.net, t.layer, round(t.points[0][0], 2), round(t.points[0][1], 2), round(t.width, 2))
        for t in board.tracks if t.locked and len(t.points) == 2
    }

    candidate_tracks = list(board.tracks)
    added = 0
    for net in board.nets:
        net_pads = [pad_lookup[(p.part, p.number)] for p in net.pads if (p.part, p.number) in pad_lookup]
        for track in board.tracks:
            if track.net != net.name or len(track.points) < 2:
                continue
            if track.locked and len(track.points) == 2 and (net.name, track.layer, round(track.points[0][0], 2), round(track.points[0][1], 2), round(track.width, 2)) in existing_stubs:
                continue
            for end_pt, next_pt in ((track.points[0], track.points[1]), (track.points[-1], track.points[-2])):
                for pos, min_dim, layers in net_pads:
                    if track.layer not in layers:
                        continue
                    if hypot(end_pt[0] - pos[0], end_pt[1] - pos[1]) > 0.15:
                        continue
                    seg_len = hypot(next_pt[0] - pos[0], next_pt[1] - pos[1])
                    if seg_len < 0.25:
                        continue
                    td_width = round(min(min_dim * 0.78, max(track.width * 1.45, track.width + 0.18)), 3)
                    if td_width <= track.width + 0.04:
                        continue
                    stub_len = min(seg_len * 0.45, max(0.35, min_dim * ratio))
                    ux, uy = (next_pt[0] - pos[0]) / seg_len, (next_pt[1] - pos[1]) / seg_len
                    tip = (round(pos[0] + ux * stub_len, 3), round(pos[1] + uy * stub_len, 3))
                    sig = (net.name, track.layer, round(pos[0], 2), round(pos[1], 2), round(td_width, 2))
                    if sig in existing_stubs:
                        continue
                    stub = Track(net.name, track.layer, td_width, (pos, tip), automatic=False, locked=True)
                    trial = replace(board, tracks=(*candidate_tracks, stub))
                    hard = [v for v in check_board(trial) if v.rule in {"short", "clearance"}]
                    if len(hard) <= len([v for v in check_board(board) if v.rule in {"short", "clearance"}]):
                        candidate_tracks.append(stub)
                        existing_stubs.add(sig)
                        added += 1
    return replace(board, tracks=tuple(candidate_tracks)), added


def live_drag_issues(board, limit: int = 12) -> list[tuple[float, float]]:
    """Return coordinates of DRC short/clearance/edge violations for live visual feedback."""
    points = []
    for issue in check_board(board):
        if issue.rule in {"short", "clearance", "edge", "hole"} and issue.point is not None:
            points.append(issue.point)
            if len(points) >= limit:
                break
    return points


def route_diff_pair_parallel(board, pair, layer: str = "F.Cu"):
    """Route a differential pair's unrouted endpoints on the chosen 2-layer copper side."""
    if layer not in copper_layers(board):
        raise ValueError(f"Geçersiz bakır katmanı: {layer}")
    net_map = {n.name: n for n in board.nets}
    if pair.positive not in net_map or pair.negative not in net_map:
        raise ValueError("Diferansiyel çift netleri kartta bulunamadı.")
    pad_pos = {
        (part.id, pad.number): pad_position(part, pad)
        for part in board.parts for pad in part.footprint.pads
    }
    current = board
    for name in (pair.positive, pair.negative):
        net = net_map[name]
        if len(net.pads) < 2:
            continue
        p0 = pad_pos.get((net.pads[0].part, net.pads[0].number))
        p1 = pad_pos.get((net.pads[1].part, net.pads[1].number))
        if not p0 or not p1:
            continue
        width, clearance = copper_rules(current, name)
        space = ObstacleMap(current, name, max(clearance, pair.spacing * 0.5))
        pts, ok = manual_route(space, layer, p0, p1, width, 0.25)
        if not ok or len(pts) < 2:
            raise ValueError(f"{name} için paralel yol bulunamadı.")
        current = replace(current, tracks=(*current.tracks, Track(name, layer, width, pts)))
    return current
