import csv
import re
import tempfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QPdfWriter

from .reports import physical_id, physical_ref
from .schematic.model import SCHEMATIC_MARKERS
from .schematic.network import build_network
from .schematic.packages import HC00_UNIT_KINDS

BOM_COLUMNS = ("Bileşen", "Değer", "Tolerans", "Üretici parça kodu", "Adet", "Referanslar", "Muadiller")


@contextmanager
def print_scene(scene):
    selected, highlight = scene.selectedItems(), scene.highlight_seed
    scene.clearSelection()
    scene.highlight_net(None)
    overlays = [scene.preview, scene.markers, scene.issue_markers]
    if scene.placement_preview is not None:
        overlays.append(scene.placement_preview)
    visible = [item for item in overlays if item.isVisible()]
    for item in visible:
        item.hide()
    try:
        bounds = QRectF()
        items = [*scene.parts.values(), *scene.connections.values(), *scene.junction_items.values(), *scene.notes.values()]
        for item in items:
            bounds = bounds.united(item.sceneBoundingRect())
        if bounds.isEmpty():
            bounds = QRectF(-140, -90, 280, 180)
        yield bounds.adjusted(-24, -24, 24, 24)
    finally:
        for item in visible:
            item.show()
        for item in selected:
            item.setSelected(True)
        scene.highlight_net(highlight)


def render(scene, painter, region, bounds):
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scene.render(painter, region, bounds, Qt.AspectRatioMode.KeepAspectRatio)


def write_pdf(path, scenes, project=None, title=""):
    writer = QPdfWriter(str(path))
    writer.setResolution(96)
    def layout(name):
        paper, orientation = project.layouts.get(name, ("A4", "landscape")) if project else ("A4", "landscape")
        writer.setPageSize(QPageSize(getattr(QPageSize.PageSizeId, paper)))
        writer.setPageOrientation(QPageLayout.Orientation.Portrait if orientation == "portrait" else QPageLayout.Orientation.Landscape)

    layout(next(iter(scenes)))
    painter = QPainter(writer)
    if not painter.isActive():
        raise OSError("PDF oluşturulamadı.")
    try:
        for index, (name, scene) in enumerate(scenes.items()):
            if index:
                layout(name)
                if not writer.newPage():
                    raise OSError("PDF sayfası oluşturulamadı.")
            painter.drawText(12, 16, name)
            with print_scene(scene) as bounds:
                render(scene, painter, QRectF(12, 32, writer.width() - 24, writer.height() - 64), bounds)
            revision = project.revision if project else ""
            footer = " · ".join(item for item in (title, f"Rev. {revision}" if revision else "", f"{index + 1} / {len(scenes)}") if item)
            painter.drawText(12, writer.height() - 8, footer)
    finally:
        painter.end()


def write_png(path, scene):
    with print_scene(scene) as bounds:
        scale = min(2, 4096 / max(bounds.width(), bounds.height()))
        size = QSize(max(1, round(bounds.width() * scale)), max(1, round(bounds.height() * scale)))
        image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        if image.isNull():
            raise OSError("Görüntü oluşturulamadı.")
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        try:
            render(scene, painter, QRectF(image.rect()), bounds)
        finally:
            painter.end()
        if not image.save(str(path), "PNG"):
            raise OSError("PNG kaydedilemedi.")


def bom_rows(pages, variant=""):
    groups = defaultdict(list)
    packages = set()
    for page, sheet in pages.items():
        for part in sheet.components.values():
            if part.kind in SCHEMATIC_MARKERS or part.options.source or variant in part.options.exclusions:
                continue
            if part.options.package:
                package = physical_id(page, part)
                if package in packages:
                    continue
                packages.add(package)
            if part.kind in HC00_UNIT_KINDS:
                kind = "74hc00"
            elif part.options.package and part.kind in {"opamp_a", "opamp_b"}:
                kind = "dual_opamp"
            else:
                kind = part.kind
            name = "74HC00 (DIP-14)" if kind == "74hc00" else sheet.symbol(part.kind).name
            key = (
                name, part.value, part.tolerance, part.part_number, part.options.alternatives, kind,
            )
            groups[key].append(physical_ref(page, part))

    def reference_order(ref):
        return [int(chunk) if index % 2 else chunk.casefold() for index, chunk in enumerate(re.split(r"(\d+)", ref))]

    return [
        (*key[:4], len(refs), ", ".join(sorted(refs, key=reference_order)), ", ".join(key[4]))
        for key, refs in sorted(groups.items())
    ]


def write_csv(path, scenes, project=None):
    pages = {name: scene.schematic for name, scene in scenes.items()}
    if project is not None:
        pages = build_network(pages, project.module_pages).pages
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(BOM_COLUMNS)
        writer.writerows(bom_rows(pages, project.active_variant if project else ""))


def export(kind, path, scenes, current, project=None, title=""):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        if kind == "PDF":
            write_pdf(temporary, scenes, project, title)
        elif kind == "PNG":
            write_png(temporary, scenes[current])
        else:
            write_csv(temporary, scenes, project)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


SUPPLIER_BOM_COLUMNS = ("Comment", "Designator", "Package / Footprint", "Quantity", "Tolerance", "MPN / LCSC", "DigiKey / Mouser")


def write_supplier_bom_csv(path: Path, pages, *, variant: str = "", footprints=None):
    """Export grouped supplier-ready BOM CSV with MPN / LCSC / DigiKey / Mouser columns."""
    rows = bom_rows(pages, variant)
    fp_map = footprints or {}
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(SUPPLIER_BOM_COLUMNS)
        for name, value, tolerance, part_number, qty, refs, _alts in rows:
            first_ref = refs.split(",")[0].strip()
            fp_name = fp_map.get(first_ref, name)
            writer.writerow([value or name, refs, fp_name, qty, tolerance, part_number, part_number])
