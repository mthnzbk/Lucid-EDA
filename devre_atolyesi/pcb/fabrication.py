from collections import defaultdict
from csv import writer
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import normalize
from zipfile import ZIP_DEFLATED, ZipFile

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath

from ..schematic.network import Network
from .connectivity import physical_parts
from .model import (
    Board, Point, _Copper, _GEOMETRY_SCALE, _closed_points, _hole_copper, _path_contours, _pcb_copper,
    _polygon_path, _shape_path, _stroke, board_holes, board_outline, check_board, copper_layers, hole_span, pad_dimensions,
    pad_drill_span, pad_position, pour_contours, rotate_point,
)

COPPER_FILES = {
    "F.Cu": ("ust-bakir.gtl", "Copper,L1,Top", "ust-maske.gts", "Soldermask,Top"),
    "B.Cu": ("alt-bakir.gbl", "Copper,L2,Bot", "alt-maske.gbs", "Soldermask,Bot"),
}
PASTE_FILES = {
    "F.Cu": ("ust-pasta.gtp", "Paste,Top"),
    "B.Cu": ("alt-pasta.gbp", "Paste,Bot"),
}
MASK_EXPANSION = .05
SILK_CLEARANCE = .1

# Five columns per glyph. Bits 0 through 6 run down the printed character.
GLYPHS = {
    " ": (0, 0, 0, 0, 0), "?": (2, 1, 81, 9, 6), "-": (8, 8, 8, 8, 8), ".": (0, 96, 96, 0, 0),
    "+": (8, 8, 62, 8, 8), "/": (32, 16, 8, 4, 2), ":": (0, 54, 54, 0, 0), "_": (64, 64, 64, 64, 64),
    "0": (62, 81, 73, 69, 62), "1": (0, 66, 127, 64, 0), "2": (66, 97, 81, 73, 70),
    "3": (34, 65, 73, 73, 54), "4": (24, 20, 18, 127, 16), "5": (39, 69, 69, 69, 57),
    "6": (62, 73, 73, 73, 50), "7": (1, 97, 17, 9, 7), "8": (54, 73, 73, 73, 54),
    "9": (38, 73, 73, 73, 62), "A": (126, 9, 9, 9, 126), "B": (127, 73, 73, 73, 54),
    "C": (62, 65, 65, 65, 34), "D": (127, 65, 65, 34, 28), "E": (127, 73, 73, 73, 65),
    "F": (127, 9, 9, 9, 1), "G": (62, 65, 73, 73, 122), "H": (127, 8, 8, 8, 127),
    "I": (0, 65, 127, 65, 0), "J": (32, 64, 65, 63, 1), "K": (127, 8, 20, 34, 65),
    "L": (127, 64, 64, 64, 64), "M": (127, 2, 12, 2, 127), "N": (127, 4, 8, 16, 127),
    "O": (62, 65, 65, 65, 62), "P": (127, 9, 9, 9, 6), "Q": (62, 65, 81, 33, 94),
    "R": (127, 9, 25, 41, 70), "S": (38, 73, 73, 73, 50), "T": (1, 1, 127, 1, 1),
    "U": (63, 64, 64, 64, 63), "V": (31, 32, 64, 32, 31), "W": (63, 64, 60, 64, 63),
    "X": (99, 20, 8, 20, 99), "Y": (7, 8, 112, 8, 7), "Z": (97, 81, 73, 69, 67),
}


def _aperture(shape, width, height=None, radius=0.):
    width = round(width, 6)
    height = width if height is None else round(height, 6)
    radius = round(radius, 6)
    if shape == "roundrect" and min(width, height) - 2 * radius <= .000001:
        shape = "oval" if width != height else "circle"
    return shape, width, height, radius if shape == "roundrect" else 0.


def _aperture_definition(code, aperture):
    shape, width, height, radius = aperture
    if shape == "circle":
        return [f"%ADD{code}C,{width:.6f}*%"]
    if shape in {"rect", "oval"}:
        template = "R" if shape == "rect" else "O"
        return [f"%ADD{code}{template},{width:.6f}X{height:.6f}*%"]
    core_w, core_h = width - radius * 2, height - radius * 2
    macro = f"RoundPad{code}"
    lines = [f"%AM{macro}*", f"21,1,{width:.6f},{core_h:.6f},0,0,0*", f"21,1,{core_w:.6f},{height:.6f},0,0,0*"]
    for x in (-core_w / 2, core_w / 2):
        for y in (-core_h / 2, core_h / 2):
            lines.append(f"1,1,{radius * 2:.6f},{x:.6f},{y:.6f},0*")
    return [*lines, "%", f"%ADD{code}{macro}*%"]


def _gerber_layer(
    height: float, function: str, flashes, strokes, *, negative: bool = False, contours=(),
) -> str:
    # The PCB scene's Y axis points down. Fabrication layers share the lower-left datum.
    def coordinates(point: Point) -> str:
        return f"X{round(point[0] * 1_000_000)}Y{round((height - point[1]) * 1_000_000)}"

    shapes = {aperture for aperture, _ in flashes} | {_aperture("circle", width) for width, _ in strokes}
    apertures = {key: number for number, key in enumerate(sorted(shapes or {_aperture("circle", .1)}), 10)}
    polarity = "Negative" if negative else "Positive"
    lines = ["G04 Devre Atolyesi*", f"%TF.FileFunction,{function}*%", f"%TF.FilePolarity,{polarity}*%",
             "%TF.Part,Single*%", "%FSLAX46Y46*%", "%MOMM*%"]
    if function.startswith("Profile,"):
        lines.append("%TA.AperFunction,Profile*%")
    for key, code in apertures.items():
        lines.extend(_aperture_definition(code, key))
    if function.startswith("Profile,"):
        lines.append("%TD*%")
    lines += ["%LPD*%", "G01*"]
    current_polarity = True
    for polygon, dark in contours:
        points = [coordinates(point) for point in polygon]
        points = [point for i, point in enumerate(points) if i == 0 or point != points[i - 1]]
        if len(set(points)) < 3:
            continue
        if points[0] != points[-1]:
            points.append(points[0])
        if current_polarity != dark:
            lines.append("%LPD*%" if dark else "%LPC*%")
            current_polarity = dark
        lines.extend(("G36*", f"{points[0]}D02*"))
        lines.extend(f"{point}D01*" for point in points[1:])
        lines.append("G37*")
    if not current_polarity:
        lines.append("%LPD*%")
    current = None
    for key, position in sorted(flashes):
        aperture = apertures[key]
        if current != aperture:
            lines.append(f"D{aperture}*")
            current = aperture
        lines.append(f"{coordinates(position)}D03*")
    for width, points in sorted(strokes):
        aperture = apertures[_aperture("circle", width)]
        if current != aperture:
            lines.append(f"D{aperture}*")
            current = aperture
        lines.append(f"{coordinates(points[0])}D02*")
        lines.extend(f"{coordinates(point)}D01*" for point in points[1:])
    return "\n".join([*lines, "M02*", ""])


def _drills(height, holes, plated, layer_count=2):
    numbers = dict(enumerate(sorted(holes), 1))
    mode = f"Plated,1,{layer_count},PTH" if plated else f"NonPlated,1,{layer_count},NPTH"
    has_slots = any(start != end for spans in holes.values() for start, end in spans)
    lines = ["M48", ";FORMAT={-:-/ absolute / metric / decimal}",
             f"; #@! TF.FileFunction,{mode},{'Mixed' if has_slots else 'Drill'}", "METRIC"]
    lines.extend(f"T{tool:02d}C{size:.6f}" for tool, size in numbers.items())
    lines.extend(("%", "G90", "G05"))
    for tool, size in numbers.items():
        lines.append(f"T{tool:02d}")
        for start, end in sorted(holes[size]):
            sx, sy = start
            ex, ey = end
            point = f"X{sx:.6f}Y{height - sy:.6f}"
            if start != end:
                point += f"G85X{ex:.6f}Y{height - ey:.6f}"
            lines.append(point)
    return "\n".join([*lines, "M30", ""])


def _silk_pixels(label):
    step = label.size / 7
    cleaned = "".join(char for char in normalize("NFKD", label.text.upper()) if not 0x300 <= ord(char) <= 0x36F)
    backwards = label.layer == "B.SilkS"
    for index, letter in enumerate(cleaned):
        glyph = GLYPHS.get(letter, GLYPHS["?"])
        for column, bits in enumerate(glyph):
            for row in range(7):
                if bits & (1 << row):
                    x = (6 * index + column) * step * (-1 if backwards else 1)
                    dx, dy = rotate_point(x, row * step, label.rotation)
                    yield (label.x + dx, label.y + dy), step * 1.13


def _silk_contours(board, layer, holes):
    area = QPainterPath()
    area.setFillRule(Qt.FillRule.WindingFill)
    for label in board.silk:
        if label.layer != layer:
            continue
        for (x, y), size in _silk_pixels(label):
            px, py, side = x * _GEOMETRY_SCALE, y * _GEOMETRY_SCALE, size * _GEOMETRY_SCALE
            area.addRect(px - side / 2, py - side / 2, side, side)
    if area.isEmpty():
        return ()
    edge = _polygon_path(board_outline(board))
    area = area.intersected(edge.subtracted(_stroke(edge, .3 * _GEOMETRY_SCALE)))
    copper, _ = _pcb_copper(board)
    copper_layer = "F.Cu" if layer == "F.SilkS" else "B.Cu"
    for shape in copper:
        if shape.layer == copper_layer and shape.owner[0] in {"pad", "via"}:
            area = area.subtracted(_shape_path(shape, MASK_EXPANSION + SILK_CLEARANCE))
    for hole in holes:
        area = area.subtracted(_shape_path(_hole_copper(hole), SILK_CLEARANCE))
    return tuple((_closed_points(tuple((p.x() / _GEOMETRY_SCALE, p.y() / _GEOMETRY_SCALE) for p in polygon)), depth % 2 == 0)
                 for polygon, depth in _path_contours(area))


def _csv(headers, rows):
    output = StringIO(newline="")
    table = writer(output)
    table.writerow(headers)
    table.writerows(rows)
    return output.getvalue()


def _csv_label(value):
    # Prevent an imported project label from becoming an Excel formula.
    return "'" + value if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")) else value


def _assembly_files(board, network, variant):
    schematic_parts = {}
    excluded = set()
    if network is not None:
        for part in physical_parts(network, variant):
            page, ref = part.locations[0]
            schematic_parts[part.key] = network.pages[page].components[ref]
        if variant:
            excluded = {part.key for part in physical_parts(network)} - schematic_parts.keys()
    variant_name = _csv_label(variant or "Varsayılan montaj")
    bom = defaultdict(list)
    placements = []
    for part in sorted(board.parts, key=lambda item: (item.ref, item.id)):
        if part.id in excluded:
            continue
        component = schematic_parts.get(part.id)
        part_number = component.part_number if component else ""
        alternatives = component.options.alternatives if component else ()
        bom[part.value, part.footprint.name, part_number, alternatives].append(part.ref)
        layers = {layer for pad in part.footprint.pads for layer in pad.layers}
        if len(layers) != 1 or any(pad.drill for pad in part.footprint.pads):
            continue
        side = "Top" if "F.Cu" in layers else "Bottom"
        # Match the Gerber datum and express both sides in the top-view Cartesian coordinate system.
        placements.append((_csv_label(part.ref), _csv_label(part.value), _csv_label(part.footprint.name),
                           f"{part.x:.6f}", f"{board.height - part.y:.6f}", (-part.rotation) % 360, side, variant_name))
    rows = ((_csv_label(", ".join(refs)), len(refs), _csv_label(value), _csv_label(footprint),
             _csv_label(part_number), _csv_label(", ".join(alternatives)), variant_name)
            for (value, footprint, part_number, alternatives), refs in sorted(bom.items()))
    return {
        "malzeme-listesi.csv": _csv(("Designators", "Quantity", "Value", "Footprint", "MPN", "Alternative_MPNs", "Variant"), rows),
        "dizgi-konumlari.csv": _csv(
            ("Designator", "Value", "Footprint", "X_mm", "Y_mm", "Rotation_CCW_deg", "Side", "Variant"), placements,
        ),
    }


def fabrication_files(board: Board, *, network: Network | None = None, variant: str = "") -> dict[str, str]:
    if not board.parts and not board.tracks and not board.vias:
        raise ValueError("Üretim çıktısı için karta en az bir bileşen yerleştirin.")
    issues = check_board(board)
    if issues:
        raise ValueError(f"Üretim çıktısı alınamadı. {len(issues)} PCB uyarısı var. {issues[0].message}")

    geometry = defaultdict(list)
    openings = defaultdict(list)
    paste = defaultdict(list)
    plated_holes, nonplated_holes = defaultdict(set), defaultdict(set)
    for part in board.parts:
        for pad in part.footprint.pads:
            location = pad_position(part, pad)
            width, height = pad_dimensions(pad)
            if (pad.angle + part.rotation) % 180:
                width, height = height, width
            aperture = _aperture(pad.shape, width, height, pad.radius)
            expansion = 2 * MASK_EXPANSION
            mask = _aperture(pad.shape, width + expansion, height + expansion, pad.radius + MASK_EXPANSION)
            for layer in copper_layers(board) if pad.drill else pad.layers:
                geometry[layer].append((aperture, location))
            for layer in pad.layers:
                openings[layer].append((mask, location))
                if not pad.drill:
                    paste[layer].append((aperture, location))
            if pad.drill:
                start, end, drill = pad_drill_span(part, pad)
                plated_holes[round(drill, 6)].add((start, end))
    for via in board.vias:
        location = via.x, via.y
        for layer in copper_layers(board):
            geometry[layer].append((_aperture("circle", via.diameter), location))
        for layer in COPPER_FILES:
            openings[layer].append((_aperture("circle", via.diameter + 2 * MASK_EXPANSION), location))
        plated_holes[round(via.drill, 6)].add((location, location))
    holes = board_holes(board)
    for hole in holes:
        start, end, drill = hole_span(hole)
        nonplated_holes[round(drill, 6)].add((start, end))
        length = max(drill, hole.length) + 2 * MASK_EXPANSION
        diameter = drill + 2 * MASK_EXPANSION
        width, height = (diameter, length) if hole.angle % 180 else (length, diameter)
        aperture = _aperture("circle" if width == height else "oval", width, height)
        for layer in COPPER_FILES:
            openings[layer].append((aperture, (hole.x, hole.y)))

    files = {}
    for layer, (copper_name, copper_function, mask_name, mask_function) in COPPER_FILES.items():
        if layer == "B.Cu":
            copper_function = f"Copper,L{board.layer_count},Bot"
        strokes = [(track.width, track.points) for track in board.tracks if track.layer == layer]
        files[copper_name] = _gerber_layer(board.height, copper_function, geometry[layer], strokes, contours=pour_contours(board, layer))
        files[mask_name] = _gerber_layer(board.height, mask_function, openings[layer], [], negative=True)
        if paste[layer]:
            paste_name, paste_function = PASTE_FILES[layer]
            files[paste_name] = _gerber_layer(board.height, paste_function, paste[layer], [])
    if board.layer_count == 4:
        for index, layer in enumerate(("In1.Cu", "In2.Cu"), 1):
            paths = [(track.width, track.points) for track in board.tracks if track.layer == layer]
            fills = pour_contours(board, layer)
            kind = "Mixed" if fills and paths else "Plane" if fills else "Signal"
            files[f"ic-{index}-bakir.g{index + 1}"] = _gerber_layer(board.height, f"Copper,L{index + 1},Inr,{kind}",
                                                                  geometry[layer], paths, contours=fills)
    outline = board_outline(board)
    outline = (*outline, outline[0])
    files["kart-siniri.gko"] = _gerber_layer(board.height, "Profile,NP", [], [(.05, outline)])
    if plated_holes:
        files["kaplamali-delik.drl"] = _drills(board.height, plated_holes, True, board.layer_count)
    if nonplated_holes:
        files["kaplamasiz-delik.drl"] = _drills(board.height, nonplated_holes, False, board.layer_count)
    for layer, name, function in (("F.SilkS", "ust-baski.gto", "Legend,Top"), ("B.SilkS", "alt-baski.gbo", "Legend,Bot")):
        silk = _silk_contours(board, layer, holes)
        if silk:
            files[name] = _gerber_layer(board.height, function, [], [], contours=silk)
    if board.parts:
        files.update(_assembly_files(board, network, variant))
    return files


def write_fabrication(path: Path, board: Board, *, network: Network | None = None, variant: str = "") -> None:
    path = Path(path)
    files = fabrication_files(board, network=network, variant=variant)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, suffix=".zip", delete=False) as handle:
            temp = Path(handle.name)
        with ZipFile(temp, "w", compression=ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content.encode("utf-8" if name.endswith(".csv") else "ascii"))
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
