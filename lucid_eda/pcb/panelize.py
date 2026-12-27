from csv import writer
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from .connectivity import physical_parts
from .fabrication import fabrication_files
from .model import (
    Board, CopperPour, MechanicalHole, Net, PadRef, PlacedPart, SilkGraphic, SilkText, Track, Via, validate_board,
)


def panelize_board(board: Board, cols: int = 2, rows: int = 2, spacing: float = 2.0, method: str = "vcut") -> Board:
    """Tile a 2-layer board into a cols x rows manufacturing panel (V-Cut or Mouse-Bites)."""
    if not (1 <= cols <= 6 and 1 <= rows <= 6):
        raise ValueError("Panel sütun ve satır sayısı 1 ile 6 arasında olmalıdır.")
    if spacing < 0 or spacing > 50:
        raise ValueError("Panel boşluğu 0 ile 50 mm arasında olmalıdır.")
    if method not in {"vcut", "mousebites"}:
        raise ValueError("Panel ayırma yöntemi 'vcut' veya 'mousebites' olmalıdır.")

    validate_board(board)
    if cols == 1 and rows == 1:
        return board

    bw, bh = board.width, board.height
    pw = round(cols * bw + (cols - 1) * spacing, 3)
    ph = round(rows * bh + (rows - 1) * spacing, 3)

    parts, nets, tracks, vias, pours, holes, silk, graphics = [], [], [], [], [], [], [], []

    for r in range(rows):
        for c in range(cols):
            idx = r * cols + c + 1
            dx = round(c * (bw + spacing), 3)
            dy = round(r * (bh + spacing), 3)
            prefix = f"P{idx}_"
            for p in board.parts:
                parts.append(replace(p, id=prefix + p.id, ref=f"{prefix}{p.ref}", x=round(p.x + dx, 3), y=round(p.y + dy, 3)))
            for n in board.nets:
                pads = tuple(PadRef(prefix + pad.part, pad.number) for pad in n.pads)
                nets.append(Net(f"{prefix}{n.name}", pads))
            for t in board.tracks:
                pts = tuple((round(x + dx, 3), round(y + dy, 3)) for x, y in t.points)
                tracks.append(replace(t, net=f"{prefix}{t.net}", points=pts))
            for v in board.vias:
                vias.append(replace(v, net=f"{prefix}{v.net}", x=round(v.x + dx, 3), y=round(v.y + dy, 3)))
            for pour in board.pours:
                pts = tuple((round(x + dx, 3), round(y + dy, 3)) for x, y in pour.points)
                pours.append(replace(pour, net=f"{prefix}{pour.net}", points=pts))
            for h in board.holes:
                holes.append(MechanicalHole(round(h.x + dx, 3), round(h.y + dy, 3), h.diameter, h.length, h.rotation))
            for s in board.silk:
                silk.append(replace(s, x=round(s.x + dx, 3), y=round(s.y + dy, 3)))
            for g in board.graphics:
                graphics.append(SilkGraphic(g.name, round(g.x + dx, 3), round(g.y + dy, 3), g.width, g.height, g.layer, g.rects))

    if method == "vcut":
        for c in range(1, cols):
            vx = round(c * bw + (c - 0.5) * spacing, 3)
            silk.append(SilkText("V-CUT", vx, round(ph / 2, 3), 1.0, 90, "F.SilkS"))
        for r in range(1, rows):
            vy = round(r * bh + (r - 0.5) * spacing, 3)
            silk.append(SilkText("V-CUT", round(pw / 2, 3), vy, 1.0, 0, "F.SilkS"))
    else:
        for c in range(1, cols):
            hx = round(c * bw + (c - 0.5) * spacing, 3)
            for k in range(5):
                hy = round(ph * (0.2 + k * 0.15), 3)
                holes.append(MechanicalHole(hx, hy, 0.55))
        for r in range(1, rows):
            hy = round(r * bh + (r - 0.5) * spacing, 3)
            for k in range(5):
                hx = round(pw * (0.2 + k * 0.15), 3)
                holes.append(MechanicalHole(hx, hy, 0.55))

    panel = Board(
        width=pw, height=ph, layer_count=2,
        parts=tuple(parts), nets=tuple(nets), tracks=tuple(tracks), vias=tuple(vias),
        holes=tuple(holes), pours=tuple(pours), silk=tuple(silk[:1000]),
        manufacturing=board.manufacturing, graphics=tuple(graphics[:64]),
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
        base_id = p.id.split("_", 1)[1] if p.id.startswith("P") and "_" in p.id else p.id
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


def write_manufacturer_pack(
    path: Path, board: Board, *, network=None, variant: str = "", vendor: str = "jlcpcb",
    cols: int = 1, rows: int = 1, spacing: float = 2.0, method: str = "vcut",
) -> dict[str, int]:
    target_board = panelize_board(board, cols=cols, rows=rows, spacing=spacing, method=method) if (cols > 1 or rows > 1) else board
    files = fabrication_files(target_board, network=None if (cols > 1 or rows > 1) else network, variant=variant)
    v_key = vendor.lower()
    files[f"{v_key}-bom.csv"] = manufacturer_bom_csv(target_board, network, variant, v_key)
    files[f"{v_key}-cpl.csv"] = manufacturer_cpl_csv(target_board, v_key)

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
    return {"files": len(files), "parts": len(target_board.parts), "cols": cols, "rows": rows}
