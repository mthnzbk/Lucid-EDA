from math import atan2, cos, hypot, pi, radians, sin
import re

from .library import Pin, Symbol

TOKENS = re.compile(r'\s+|;[^\r\n]*|"((?:\\.|[^"\\])*)"|[()]|[^()\s;]+')
UNIT = re.compile(r"_(\d+)_(\d+)$")
ROLES = {"input": "input", "output": "output", "bidirectional": "bidirectional", "tri_state": "bidirectional",
         "open_collector": "open_drain", "open_emitter": "open_drain", "power_in": "power_in", "power_out": "power_out"}


def parse(source):
    stack = [[]]
    for token in TOKENS.finditer(source):
        raw = token[0]
        if raw.isspace() or raw.startswith(";"):
            continue
        if raw == "(":
            group = []
            stack[-1].append(group)
            stack.append(group)
        elif raw == ")":
            if len(stack) < 2:
                raise ValueError("KiCad dosyasındaki parantezler eşleşmiyor.")
            stack.pop()
        elif token[1] is not None:
            stack[-1].append(re.sub(r"\\(.)", lambda value: {"n": "\n", "t": "\t"}.get(value[1], value[1]), token[1]))
        else:
            stack[-1].append(raw)
    if len(stack) != 1 or len(stack[0]) != 1 or not isinstance(stack[0][0], list):
        raise ValueError("Geçersiz KiCad kütüphanesi.")
    return stack[0][0]


def children(node, name):
    return [child for child in node if isinstance(child, list) and child and child[0] == name]


def child(node, name):
    return next(iter(children(node, name)), [name])


def xy(node, name):
    pair = child(node, name)
    return float(pair[1]), -float(pair[2])


def arc_points(start, middle, end):
    x1, y1 = start
    x2, y2 = middle
    x3, y3 = end
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-10:
        return [start, middle, end]
    a, b, c = (x * x + y * y for x, y in (start, middle, end))
    cx = (a * (y2 - y3) + b * (y3 - y1) + c * (y1 - y2)) / d
    cy = (a * (x3 - x2) + b * (x1 - x3) + c * (x2 - x1)) / d
    first, mid, last = (atan2(y - cy, x - cx) for x, y in (start, middle, end))
    sweep = (last - first) % (2 * pi)
    if (mid - first) % (2 * pi) > sweep:
        sweep -= 2 * pi
    radius = hypot(x1 - cx, y1 - cy)
    return [(cx + radius * cos(first + sweep * i / 20), cy + radius * sin(first + sweep * i / 20)) for i in range(21)]


def strokes_for(unit):
    for entry in unit:
        if not isinstance(entry, list) or not entry:
            continue
        shape = entry[0]
        if shape in {"polyline", "bezier"}:
            points = [(float(x), -float(y)) for _, x, y in children(child(entry, "pts"), "xy")]
            if shape == "bezier" and len(points) == 4:
                controls = points
                points = []
                for step in range(21):
                    t = step / 20
                    weights = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                    points.append(tuple(sum(w * p[i] for w, p in zip(weights, controls)) for i in (0, 1)))
        elif shape == "rectangle":
            x, y = xy(entry, "start")
            right, bottom = xy(entry, "end")
            points = [(x, y), (right, y), (right, bottom), (x, bottom), (x, y)]
        elif shape == "circle":
            x, y = xy(entry, "center")
            radius = float(child(entry, "radius")[1])
            points = [(x + radius * cos(i * pi / 12), y + radius * sin(i * pi / 12)) for i in range(25)]
        elif shape == "arc":
            points = arc_points(*(xy(entry, key) for key in ("start", "mid", "end")))
        else:
            continue
        yield from zip(points, points[1:])


def import_library(source: str):
    tree = parse(source)
    if not tree or tree[0] != "kicad_symbol_lib":
        raise ValueError("Dosya bir KiCad sembol kütüphanesi değil.")
    definitions = {symbol[1]: symbol for symbol in children(tree, "symbol") if len(symbol) > 1 and isinstance(symbol[1], str)}
    available, skipped = {}, []
    for name, definition in definitions.items():
        try:
            base = definition
            visited = {name}
            while inherited := children(base, "extends"):
                parent = inherited[0][1].rsplit(":", 1)[-1]
                if parent in visited:
                    raise ValueError("Döngüsel sembol türetme.")
                visited.add(parent)
                base = definitions[parent]
            groups = {}
            for item in (base, *children(base, "symbol")):
                unit = UNIT.search(str(item[1])) if item is not base else None
                if unit is not None and unit[2] != "1":
                    continue
                index = int(unit[1]) if unit else 0
                groups.setdefault(index, []).append(item)
            parts = sorted(set(groups) - {0}) or [0]
            properties = {item[1]: item[2] for container in (base, definition) for item in children(container, "property")}
            prefix = re.sub(r"[^A-Za-z0-9_#-]", "", properties.get("Reference", "U"))[:12] or "U"
            for unit in parts:
                points, pins = [], {}
                for item in (groups.get(0, []) + (groups[unit] if unit else [])):
                    points.extend(strokes_for(item))
                    for pin in children(item, "pin"):
                        number = child(pin, "number")[1]
                        key = re.sub(r"[^A-Za-z0-9_#-]", "_", number)[:32]
                        if not key:
                            raise ValueError("Pin numarası eksik.")
                        x, y = xy(pin, "at")
                        angle = radians(float(child(pin, "at")[3]))
                        length = float(child(pin, "length")[1])
                        points.append(((x, y), (x + length * cos(angle), y - length * sin(angle))))
                        pins.setdefault(key, (str(child(pin, "name")[1])[:60], x, y, ROLES.get(pin[1], "passive")))
                if not pins:
                    raise ValueError("Pin tanımı bulunamadı.")
                extent = max([1, *(abs(v) for line in points for point in line for v in point),
                              *(abs(v) for _, x, y, _ in pins.values() for v in (x, y))])
                scale = min(16 / 2.54, 245 / extent)
                title = (f"{name} [{unit}]" if len(parts) > 1 else name)[:120]
                available[title] = Symbol(
                    title, "KiCad sembolleri", prefix, str(properties.get("Value", name))[:120],
                    tuple(Pin(key, label, round(x * scale), round(y * scale), role=role)
                          for key, (label, x, y, role) in pins.items()),
                    tuple(tuple(round(v * scale) for point in line for v in point) for line in points),
                )
        except (KeyError, IndexError, TypeError, ValueError, OverflowError) as error:
            skipped.append(f"{name} · {error}")
    return available, skipped
