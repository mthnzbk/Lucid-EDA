"""PCB panelization (V-Scoring, Mouse-Bites, breakaway rails, and multi-design panels)."""

from csv import writer
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from .connectivity import physical_parts
from .fabrication import fabrication_files
from .model import (
    Board, CopperPour, Keepout, MechanicalHole, Net, PadRef, SilkGraphic, SilkText, board_outline, validate_board,
)


def _shift_pts(pts, dx: float, dy: float):
    return tuple((round(x + dx, 3), round(y + dy, 3)) for x, y in pts)


def _append_board_copy(
    board: Board, dx: float, dy: float, prefix: str,
    parts, nets, tracks, vias, pours, holes, silk, graphics, keepouts,
):
    for p in board.parts:
        parts.append(replace(p, id=prefix + p.id, ref=f"{prefix}{p.ref}", x=round(p.x + dx, 3), y=round(p.y + dy, 3)))
    for n in board.nets:
        pads = tuple(PadRef(prefix + pad.part, pad.number) for pad in n.pads)
        nets.append(Net(f"{prefix}{n.name}", pads))
    for t in board.tracks:
        tracks.append(replace(t, net=f"{prefix}{t.net}", points=_shift_pts(t.points, dx, dy)))
    for v in board.vias:
        vias.append(replace(v, net=f"{prefix}{v.net}", x=round(v.x + dx, 3), y=round(v.y + dy, 3)))
    for pour in board.pours:
        pours.append(replace(pour, net=f"{prefix}{pour.net}", points=_shift_pts(pour.points, dx, dy)))
    for h in board.holes:
        holes.append(MechanicalHole(round(h.x + dx, 3), round(h.y + dy, 3), h.diameter, h.length, h.rotation))
    for s in board.silk:
        silk.append(replace(s, x=round(s.x + dx, 3), y=round(s.y + dy, 3)))
    for g in board.graphics:
        graphics.append(SilkGraphic(g.name, round(g.x + dx, 3), round(g.y + dy, 3), g.width, g.height, g.layer, g.rects))
    for k in board.keepouts:
        keepouts.append(Keepout(_shift_pts(k.points, dx, dy), k.layers, k.components))


def _add_mousebites_line(holes: list, pos: float, span: float, *, vertical: bool):
    """Add a 5-hole stamp-hole mouse-bite cluster (0.5mm holes at 0.8mm pitch) along the break line."""
    center = span * 0.5
    for offset in (-1.6, -0.8, 0.0, 0.8, 1.6):
        coord = round(max(1.0, min(span - 1.0, center + offset)), 3)
        hx, hy = (pos, coord) if vertical else (coord, pos)
        holes.append(MechanicalHole(hx, hy, 0.5))


def _add_rail_tooling(holes: list, pw: float, ph: float, rail_width: float):
    if rail_width < 2.0:
        return
    dia = round(min(3.2, rail_width - 1.0), 2)
    inset = round(min(4.0, pw * 0.1), 3)
    for hx in (inset, round(pw - inset, 3)):
        for hy in (round(rail_width / 2.0, 3), round(ph - rail_width / 2.0, 3)):
            holes.append(MechanicalHole(hx, hy, dia))


def _vscore_gerber(pw: float, ph: float, x_cuts: list[float], y_cuts: list[float]) -> str:
    def pt(x: float, y: float) -> str:
        return f"X{round(x * 1_000_000)}Y{round((ph - y) * 1_000_000)}"

    lines = [
        "G04 Lucid EDA V-Score Layer*",
        "%TF.FileFunction,Other,VScore*%",
        "%TF.FilePolarity,Positive*%",
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%ADD10C,0.200000*%",
        "D10*",
    ]
    for vx in x_cuts:
        lines.extend([f"{pt(vx, 0.0)}D02*", f"{pt(vx, ph)}D01*"])
    for hy in y_cuts:
        lines.extend([f"{pt(0.0, hy)}D02*", f"{pt(pw, hy)}D01*"])
    lines.append("M02*")
    return "\n".join(lines) + "\n"


def _compute_cut_axes(board: Board, cols: int, rows: int, spacing: float, rail_width: float):
    bw, bh = board.width, board.height
    x_cuts = [round(c * bw + (c - 0.5) * spacing, 3) for c in range(1, cols)]
    y_cuts = [round(rail_width + r * bh + (r - 0.5) * spacing, 3) for r in range(1, rows)]
    if rail_width > 0:
        y_cuts = [round(rail_width, 3), *y_cuts, round(rail_width + rows * bh + (rows - 1) * spacing, 3)]
    return x_cuts, y_cuts


def panelize_board(
    board: Board, cols: int = 2, rows: int = 2, spacing: float = 2.0, method: str = "vcut", rail_width: float = 0.0,
) -> Board:
    """Tile a 2-layer board into a cols x rows manufacturing panel (V-Cut or Mouse-Bites)."""
    if not (1 <= cols <= 6 and 1 <= rows <= 6):
        raise ValueError("Panel sütun ve satır sayısı 1 ile 6 arasında olmalıdır.")
    if spacing < 0 or spacing > 50 or rail_width < 0 or rail_width > 25:
        raise ValueError("Panel boşluğu 0–50 mm, kenar rayı 0–25 mm arasında olmalıdır.")
    if method not in {"vcut", "mousebites"}:
        raise ValueError("Panel ayırma yöntemi 'vcut' veya 'mousebites' olmalıdır.")

    validate_board(board)
    if cols == 1 and rows == 1 and rail_width == 0:
        return board

    bw, bh = board.width, board.height
    pw = round(cols * bw + (cols - 1) * spacing, 3)
    ph = round(rows * bh + (rows - 1) * spacing + 2.0 * rail_width, 3)
    parts, nets, tracks, vias, pours, holes, silk, graphics, keepouts = [], [], [], [], [], [], [], [], []
    sub_outlines = []
    base_outline = board_outline(board)

    for r in range(rows):
        for c in range(cols):
            idx = r * cols + c + 1
            dx = round(c * (bw + spacing), 3)
            dy = round(rail_width + r * (bh + spacing), 3)
            sub_outlines.append(_shift_pts(base_outline, dx, dy))
            _append_board_copy(
                board, dx, dy, f"P{idx}_",
                parts, nets, tracks, vias, pours, holes, silk, graphics, keepouts,
            )

    if rail_width > 0:
        sub_outlines.append(((0.0, 0.0), (pw, 0.0), (pw, round(rail_width, 3)), (0.0, round(rail_width, 3))))
        sub_outlines.append(((0.0, round(ph - rail_width, 3)), (pw, round(ph - rail_width, 3)), (pw, ph), (0.0, ph)))

    x_cuts, y_cuts = _compute_cut_axes(board, cols, rows, spacing, rail_width)
    _add_rail_tooling(holes, pw, ph, rail_width)
    cut_lines = []
    if method == "vcut":
        for vx in x_cuts:
            cut_lines.append(((vx, 0.0), (vx, ph)))
            silk.append(SilkText("V-CUT", vx, round(ph / 2.0, 3), 1.0, 90, "F.SilkS"))
        for hy in y_cuts:
            cut_lines.append(((0.0, hy), (pw, hy)))
            silk.append(SilkText("V-CUT", round(pw / 2.0, 3), hy, 1.0, 0, "F.SilkS"))
    else:
        for vx in x_cuts:
            _add_mousebites_line(holes, vx, ph, vertical=True)
        for hy in y_cuts:
            _add_mousebites_line(holes, hy, pw, vertical=False)

    panel = Board(
        width=pw, height=ph, layer_count=2,
        parts=tuple(parts), nets=tuple(nets), tracks=tuple(tracks), vias=tuple(vias),
        holes=tuple(holes), pours=tuple(pours), silk=tuple(silk[:1000]),
        keepouts=tuple(keepouts), manufacturing=board.manufacturing, graphics=tuple(graphics[:64]),
        sub_outlines=tuple(sub_outlines), cut_lines=tuple(cut_lines),
    )
    validate_board(panel)
    return panel


def panelize_multi_design(
    boards: list[Board] | tuple[Board, ...], spacing: float = 2.0, method: str = "vcut", rail_width: float = 0.0,
) -> Board:
    """Combine multiple distinct 2-layer boards side-by-side into one manufacturing panel."""
    if not boards:
        raise ValueError("En az bir PCB tasarımı gereklidir.")
    if spacing < 0 or spacing > 50 or rail_width < 0 or rail_width > 25:
        raise ValueError("Panel boşluğu 0–50 mm, kenar rayı 0–25 mm arasında olmalıdır.")
    if method not in {"vcut", "mousebites"}:
        raise ValueError("Panel ayırma yöntemi 'vcut' veya 'mousebites' olmalıdır.")
    if len(boards) == 1 and rail_width == 0:
        validate_board(boards[0])
        return boards[0]

    for b in boards:
        validate_board(b)

    pw = round(sum(b.width for b in boards) + (len(boards) - 1) * spacing, 3)
    ph = round(max(b.height for b in boards) + 2.0 * rail_width, 3)
    parts, nets, tracks, vias, pours, holes, silk, graphics, keepouts = [], [], [], [], [], [], [], [], []
    sub_outlines = []
    dx = 0.0
    dividers = []

    for idx, board in enumerate(boards, 1):
        sub_outlines.append(_shift_pts(board_outline(board), dx, rail_width))
        _append_board_copy(
            board, dx, rail_width, f"D{idx}_",
            parts, nets, tracks, vias, pours, holes, silk, graphics, keepouts,
        )
        dx = round(dx + board.width, 3)
        if idx < len(boards):
            dividers.append(round(dx + spacing / 2.0, 3))
            dx = round(dx + spacing, 3)

    if rail_width > 0:
        sub_outlines.append(((0.0, 0.0), (pw, 0.0), (pw, round(rail_width, 3)), (0.0, round(rail_width, 3))))
        sub_outlines.append(((0.0, round(ph - rail_width, 3)), (pw, round(ph - rail_width, 3)), (pw, ph), (0.0, ph)))

    _add_rail_tooling(holes, pw, ph, rail_width)
    y_cuts = [round(rail_width, 3), round(ph - rail_width, 3)] if rail_width > 0 else []
    cut_lines = []
    if method == "vcut":
        for vx in dividers:
            cut_lines.append(((vx, 0.0), (vx, ph)))
            silk.append(SilkText("V-CUT", vx, round(ph / 2.0, 3), 1.0, 90, "F.SilkS"))
        for hy in y_cuts:
            cut_lines.append(((0.0, hy), (pw, hy)))
            silk.append(SilkText("V-CUT", round(pw / 2.0, 3), hy, 1.0, 0, "F.SilkS"))
    else:
        for vx in dividers:
            _add_mousebites_line(holes, vx, ph, vertical=True)
        for hy in y_cuts:
            _add_mousebites_line(holes, hy, pw, vertical=False)

    panel = Board(
        width=pw, height=ph, layer_count=2,
        parts=tuple(parts), nets=tuple(nets), tracks=tuple(tracks), vias=tuple(vias),
        holes=tuple(holes), pours=tuple(pours), silk=tuple(silk[:1000]),
        keepouts=tuple(keepouts), manufacturing=boards[0].manufacturing, graphics=tuple(graphics[:64]),
        sub_outlines=tuple(sub_outlines), cut_lines=tuple(cut_lines),
    )
    validate_board(panel)
    return panel


def _part_mpn_map(network, variant: str = "") -> dict[str, str]:
    if network is None:
        return {}
    mpns = {}
    for part in physical_parts(network, variant):
        for path, ref in part.locations:
            sheet = network.pages.get(path)
            if sheet and ref in sheet.components and sheet.components[ref].part_number:
                mpns[part.key] = sheet.components[ref].part_number
    return mpns


def manufacturer_bom_csv(board: Board, network=None, variant: str = "", vendor: str = "jlcpcb") -> str:
    mpns = _part_mpn_map(network, variant)
    grouped: dict[tuple[str, str, str], list[str]] = {}
    for p in sorted(board.parts, key=lambda item: item.ref):
        base_id = p.id.split("_", 1)[1] if p.id.startswith(("P", "D")) and "_" in p.id else p.id
        mpn = mpns.get(p.id, mpns.get(base_id, ""))
        grouped.setdefault((p.value or p.footprint.name, p.footprint.name, mpn), []).append(p.ref)

    buf = StringIO()
    w = writer(buf)
    if vendor.lower() == "pcbway":
        w.writerow(["Item #", "Designator", "Qty", "Manufacturer", "Mfg Part #", "Description / Value", "Package/Footprint"])
        for idx, ((val, fp, mpn), refs) in enumerate(grouped.items(), 1):
            w.writerow([idx, ", ".join(refs), len(refs), "", mpn, val, fp])
    else:
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (val, fp, mpn), refs in grouped.items():
            w.writerow([val, ", ".join(refs), fp, mpn])
    return buf.getvalue()


def manufacturer_cpl_csv(board: Board, vendor: str = "jlcpcb") -> str:
    buf = StringIO()
    w = writer(buf)
    if vendor.lower() == "pcbway":
        w.writerow(["Designator", "Footprint", "Mid X(mm)", "Mid Y(mm)", "Ref X(mm)", "Ref Y(mm)", "Pad X(mm)", "Pad Y(mm)", "Layer", "Rotation", "Comment"])
        for p in sorted(board.parts, key=lambda item: item.ref):
            mx, my = round(p.x, 3), round(board.height - p.y, 3)
            layer = "Bottom" if all(pad.layers == ("B.Cu",) for pad in p.footprint.pads) else "Top"
            w.writerow([p.ref, p.footprint.name, mx, my, mx, my, mx, my, layer, p.rotation, p.value])
    else:
        w.writerow(["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"])
        for p in sorted(board.parts, key=lambda item: item.ref):
            mx, my = f"{p.x:.3f}mm", f"{board.height - p.y:.3f}mm"
            layer = "Bottom" if all(pad.layers == ("B.Cu",) for pad in p.footprint.pads) else "Top"
            w.writerow([p.ref, p.value or p.footprint.name, p.footprint.name, mx, my, p.rotation, layer])
    return buf.getvalue()


def _write_pack_zip(path: Path, files: dict[str, str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("wb", dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        with ZipFile(temp_path, "w", compression=ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content.encode("utf-8"))
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def write_manufacturer_pack(
    path: Path, board: Board, *, network=None, variant: str = "", vendor: str = "jlcpcb",
    cols: int = 1, rows: int = 1, spacing: float = 2.0, method: str = "vcut", rail_width: float = 0.0,
) -> dict[str, int]:
    is_panel = cols > 1 or rows > 1 or rail_width > 0
    target_board = panelize_board(board, cols=cols, rows=rows, spacing=spacing, method=method, rail_width=rail_width) if is_panel else board
    files = fabrication_files(target_board, network=None if is_panel else network, variant=variant)
    if is_panel and method == "vcut":
        x_cuts, y_cuts = _compute_cut_axes(board, cols, rows, spacing, rail_width)
        files["vscore-kesim.gko"] = _vscore_gerber(target_board.width, target_board.height, x_cuts, y_cuts)
    v_key = vendor.lower()
    files[f"{v_key}-bom.csv"] = manufacturer_bom_csv(target_board, network, variant, v_key)
    files[f"{v_key}-cpl.csv"] = manufacturer_cpl_csv(target_board, v_key)
    _write_pack_zip(path, files)
    return {"files": len(files), "parts": len(target_board.parts), "cols": cols, "rows": rows}


def write_multi_design_pack(
    path: Path, boards: list[Board] | tuple[Board, ...], *, vendor: str = "jlcpcb",
    spacing: float = 2.0, method: str = "vcut", rail_width: float = 0.0,
) -> dict[str, int]:
    target_board = panelize_multi_design(boards, spacing=spacing, method=method, rail_width=rail_width)
    files = fabrication_files(target_board)
    if len(boards) > 1 and method == "vcut":
        dx = 0.0
        x_cuts = []
        for idx, b in enumerate(boards[:-1]):
            dx += b.width
            x_cuts.append(round(dx + spacing / 2.0, 3))
            dx += spacing
        y_cuts = [round(rail_width, 3), round(target_board.height - rail_width, 3)] if rail_width > 0 else []
        files["vscore-kesim.gko"] = _vscore_gerber(target_board.width, target_board.height, x_cuts, y_cuts)
    v_key = vendor.lower()
    files[f"{v_key}-bom.csv"] = manufacturer_bom_csv(target_board, vendor=v_key)
    files[f"{v_key}-cpl.csv"] = manufacturer_cpl_csv(target_board, vendor=v_key)
    _write_pack_zip(path, files)
    return {"files": len(files), "parts": len(target_board.parts), "designs": len(boards)}
