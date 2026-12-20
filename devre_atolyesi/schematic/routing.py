from heapq import heappop, heappush

from .model import Point, simplify_route

Obstacle = tuple[int, int, int, int]


def suggest_route(start: Point, end: Point, obstacles: list[Obstacle]) -> list[Point]:
    if start == end:
        return [start, end]
    xs = sorted({start[0], end[0], *(x for a, _, b, _ in obstacles for x in (a, b))})
    ys = sorted({start[1], end[1], *(y for _, a, _, b in obstacles for y in (a, b))})
    first = xs.index(start[0]), ys.index(start[1]), 2
    target = xs.index(end[0]), ys.index(end[1])
    queue = [(0, 0, first)]
    distance = {first: 0}
    parents = {}

    def clear(x, y, nx, ny):
        if x == nx:
            low, high = sorted((y, ny))
            return not any(a < x < b and low < d and high > c for a, c, b, d in obstacles)
        low, high = sorted((x, nx))
        return not any(c < y < d and low < b and high > a for a, c, b, d in obstacles)

    while queue:
        _, cost, node = heappop(queue)
        i, j, axis = node
        if cost != distance[node]:
            continue
        if (i, j) == target:
            points = []
            while node != first:
                points.append((xs[node[0]], ys[node[1]]))
                node = parents[node]
            return simplify_route([start, *reversed(points)])
        x, y = xs[i], ys[j]
        for ni, nj, direction in ((i - 1, j, 0), (i + 1, j, 0), (i, j - 1, 1), (i, j + 1, 1)):
            if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                continue
            nx, ny = xs[ni], ys[nj]
            if not clear(x, y, nx, ny):
                continue
            following = ni, nj, direction
            new_cost = cost + abs(nx - x) + abs(ny - y) + (8 if axis not in (2, direction) else 0)
            if new_cost >= distance.get(following, float("inf")):
                continue
            distance[following] = new_cost
            parents[following] = node
            heappush(queue, (new_cost + abs(end[0] - nx) + abs(end[1] - ny), new_cost, following))
    return []
