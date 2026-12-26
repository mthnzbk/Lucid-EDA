from dataclasses import replace
from math import cos, hypot, pi, sin
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .model import Board, validate_board
from .schema import _valid_polygon


def _clean_polygon(pts: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    if len(pts) < 3:
        raise ValueError("Kart sınırı için en az 3 köşe noktası gerekli.")
    min_x = min(x for x, _ in pts)
    min_y = min(y for _, y in pts)
    shifted = [(round(x - min_x, 3), round(y - min_y, 3)) for x, y in pts]
    dedup = [p for i, p in enumerate(shifted) if i == 0 or hypot(p[0] - shifted[i - 1][0], p[1] - shifted[i - 1][1]) > 1e-4]
    if len(dedup) > 2 and hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= 1e-4:
        dedup.pop()
    poly = tuple(dedup)
    if not _valid_polygon(poly):
        raise ValueError("İçe aktarılan sınır kendini kesen veya geçersiz bir çokgen.")
    return poly


def _chain_segments(segments: list[tuple[tuple[float, float], tuple[float, float]]]) -> list[tuple[float, float]]:
    if not segments:
        return []
    loop = [segments[0][0], segments[0][1]]
    used = {0}
    while len(used) < len(segments):
        cur = loop[-1]
        best = None
        for idx, (a, b) in enumerate(segments):
            if idx in used:
                continue
            if hypot(a[0] - cur[0], a[1] - cur[1]) < 0.05:
                best = (idx, b)
                break
            if hypot(b[0] - cur[0], b[1] - cur[1]) < 0.05:
                best = (idx, a)
                break
        if best is None:
            break
        used.add(best[0])
        loop.append(best[1])
    return loop


def import_outline_dxf(path: Path) -> tuple[tuple[float, float], ...]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    pairs = [(lines[i], lines[i + 1]) for i in range(0, len(lines) - 1, 2)]

    polys: list[list[tuple[float, float]]] = []
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    i = 0
    while i < len(pairs):
        code, val = pairs[i]
        if code == "0" and val in {"LWPOLYLINE", "POLYLINE"}:
            pts: list[tuple[float, float]] = []
            x = y = None
            i += 1
            while i < len(pairs) and pairs[i][0] != "0":
                c, v = pairs[i]
                if c == "10":
                    x = float(v)
                elif c == "20":
                    y = -float(v)
                    if x is not None:
                        pts.append((x, y))
                        x = y = None
                i += 1
            if len(pts) >= 3:
                polys.append(pts)
            continue
        if code == "0" and val == "VERTEX":
            x = y = None
            i += 1
            while i < len(pairs) and pairs[i][0] != "0":
                c, v = pairs[i]
                if c == "10":
                    x = float(v)
                elif c == "20":
                    y = -float(v)
                i += 1
            if x is not None and y is not None:
                (polys[-1] if polys else polys.setdefault if False else []).append((x, y)) if polys else polys.append([(x, y)])
            continue
        if code == "0" and val == "LINE":
            x1 = y1 = x2 = y2 = None
            i += 1
            while i < len(pairs) and pairs[i][0] != "0":
                c, v = pairs[i]
                if c == "10":
                    x1 = float(v)
                elif c == "20":
                    y1 = -float(v)
                elif c == "11":
                    x2 = float(v)
                elif c == "21":
                    y2 = -float(v)
                i += 1
            if None not in (x1, y1, x2, y2):
                segments.append(((x1, y1), (x2, y2)))
            continue
        i += 1

    if polys:
        return _clean_polygon(max(polys, key=len))
    return _clean_polygon(_chain_segments(segments))


def _parse_svg_path(d: str) -> list[tuple[float, float]]:
    tokens = re.findall(r"[MLHVZmlhvz]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    pts: list[tuple[float, float]] = []
    cmd = "M"
    cx = cy = 0.0
    i = 0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in {"Z", "z"}:
                continue
        elif cmd in {"M", "L"} and i + 1 < len(tokens):
            cx, cy = float(tokens[i]), float(tokens[i + 1])
            pts.append((cx, cy))
            i += 2
        elif cmd in {"m", "l"} and i + 1 < len(tokens):
            cx += float(tokens[i])
            cy += float(tokens[i + 1])
            pts.append((cx, cy))
            i += 2
        elif cmd == "H":
            cx = float(tokens[i])
            pts.append((cx, cy))
            i += 1
        elif cmd == "h":
            cx += float(tokens[i])
            pts.append((cx, cy))
            i += 1
        elif cmd == "V":
            cy = float(tokens[i])
            pts.append((cx, cy))
            i += 1
        elif cmd == "v":
            cy += float(tokens[i])
            pts.append((cx, cy))
            i += 1
        else:
            i += 1
    return pts


def import_outline_svg(path: Path) -> tuple[tuple[float, float], ...]:
    root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1].lower()
        if tag in {"polygon", "polyline"} and elem.get("points"):
            nums = [float(v) for v in re.findall(r"[-+]?\d*\.?\d+", elem.get("points", ""))]
            return _clean_polygon([(nums[j], nums[j + 1]) for j in range(0, len(nums) - 1, 2)])
        if tag == "rect":
            x, y = float(elem.get("x", 0)), float(elem.get("y", 0))
            w, h = float(elem.get("width", 0)), float(elem.get("height", 0))
            r = min(float(elem.get("rx", elem.get("ry", 0))), w / 2, h / 2)
            if r <= 0:
                return _clean_polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
            pts = []
            for cx, cy, start_a in (
                (x + w - r, y + r, -pi / 2), (x + w - r, y + h - r, 0.0),
                (x + r, y + h - r, pi / 2), (x + r, y + r, pi),
            ):
                for k in range(5):
                    a = start_a + (pi / 2) * k / 4
                    pts.append((cx + r * cos(a), cy + r * sin(a)))
            return _clean_polygon(pts)
        if tag == "path" and elem.get("d"):
            return _clean_polygon(_parse_svg_path(elem.get("d", "")))
    raise ValueError("SVG içinde geçerli bir polygon, rect veya path kart sınırı bulunamadı.")


def apply_imported_outline(board: Board, polygon: tuple[tuple[float, float], ...]) -> Board:
    max_x = max(x for x, _ in polygon)
    max_y = max(y for _, y in polygon)
    updated = replace(
        board,
        width=max(board.width, round(max_x + 0.5, 3)),
        height=max(board.height, round(max_y + 0.5, 3)),
        outline=polygon,
    )
    validate_board(updated)
    return updated
