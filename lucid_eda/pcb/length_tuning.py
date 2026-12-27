from dataclasses import replace
from math import hypot, sqrt
from time import monotonic

from .autorouter import keeps_connections
from .model import check_board, net_track_lengths, pad_islands, ratsnest


def _offsets(start, end, extra, width):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = hypot(dx, dy)
    margin = max(width, .2)
    ux, uy = dx / length, dy / length
    for waves in (1, 2, 3):
        height = extra / (2 * waves * (sqrt(2) - 1))
        wave_span = 2 * height + margin
        total_span = waves * wave_span + (waves - 1) * margin
        if total_span + 2 * margin >= length:
            continue
        for fraction in (.5, .32, .68):
            left = margin + (length - total_span - 2 * margin) * fraction
            for side in (1, -1):
                pts = []
                cur = left
                for w in range(waves):
                    s = side if w % 2 == 0 else -side
                    pts.extend((
                        (cur, 0.), (cur + height, s * height),
                        (cur + height + margin, s * height), (cur + wave_span, 0.),
                    ))
                    cur += wave_span + margin
                yield tuple((start[0] + along * ux - away * uy, start[1] + along * uy + away * ux) for along, away in pts)


def tune_pair(board, pair, seconds=3.):
    names = pair.positive, pair.negative
    if any(net in names for net, _, _ in ratsnest(board)):
        raise ValueError("Önce diferansiyel çiftin açık bağlantılarını tamamlayın.")
    lengths = net_track_lengths(board)
    target = pair.target or max(lengths[name] for name in names)
    if any(lengths[name] > target + pair.skew for name in names):
        raise ValueError("Mevcut yol hedefin üzerinde. Önce uzun hattı kısaltın.")
    target = max(target, *(lengths[name] for name in names))
    deadline = monotonic() + seconds
    candidate = board
    changed = False
    for name in names:
        difference = target - lengths[name]
        if difference <= pair.skew + 1e-7:
            continue
        before = {(issue.rule, issue.message) for issue in check_board(candidate) if issue.rule != "pair_length"}
        connected = pad_islands(candidate)
        options = sorted(((hypot(b[0] - a[0], b[1] - a[1]), i, j, a, b)
                          for i, track in enumerate(candidate.tracks) if track.net == name and not track.locked
                          for j, (a, b) in enumerate(zip(track.points, track.points[1:]))), reverse=True)
        tuned = None
        for _, index, segment, start, end in options:
            if monotonic() > deadline:
                break
            track = candidate.tracks[index]
            for corners in _offsets(start, end, difference, track.width):
                longer = replace(track, points=track.points[:segment + 1] + corners + track.points[segment + 1:], automatic=False)
                trial = replace(candidate, tracks=candidate.tracks[:index] + (longer,) + candidate.tracks[index + 1:])
                after = {(issue.rule, issue.message) for issue in check_board(trial) if issue.rule != "pair_length"}
                if not after - before and keeps_connections(connected, pad_islands(trial)):
                    tuned = trial
                    break
            if tuned is not None:
                break
        if tuned is None:
            raise ValueError(f"{name} için uygun bir yol parçası bulunamadı. Boşluk veya hedef uzunluğu değiştirin.")
        candidate = tuned
        changed = True
    if changed and abs(net_track_lengths(candidate)[pair.positive] - net_track_lengths(candidate)[pair.negative]) > pair.skew + 1e-7:
        raise ValueError("Her iki yol aynı toleransa getirilemedi. Hedef uzunluğu veya toleransı değiştirin.")
    return candidate
