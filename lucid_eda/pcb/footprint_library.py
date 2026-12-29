from dataclasses import asdict, replace
from math import hypot, isfinite
from pathlib import Path
import plistlib
import re

from ..schematic.kicad_import import TOKENS, arc_points, children, parse
from .model import Footprint, LAYERS, MechanicalHole, PadSpec, validate_footprint


LIBRARY_VERSION = 1
KEY = re.compile(r"custom_[0-9a-f]{32}")
MAX_PAYLOAD = 20_000_000
MAX_LIBRARY = 256
MAX_IMPORT = 2_000_000


def footprints_bytes(footprints: dict[str, Footprint]) -> bytes:
    if len(footprints) > MAX_LIBRARY:
        raise ValueError("Projeye en fazla 256 özel kılıf eklenebilir.")
    for key, footprint in footprints.items():
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ValueError("Özel kılıf kimliği geçersiz.")
        validate_footprint(footprint)
    payload = plistlib.dumps({"version": LIBRARY_VERSION, "footprints": {key: asdict(value) for key, value in footprints.items()}},
                             fmt=plistlib.FMT_BINARY)
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("Özel kılıf kitaplığı boyut sınırını aşıyor.")
    return payload


def load_footprints(payload: bytes) -> dict[str, Footprint]:
    if not payload:
        return {}
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("Özel kılıf kitaplığı boyut sınırını aşıyor.")
    try:
        data = plistlib.loads(payload, fmt=plistlib.FMT_BINARY)
        encoded = data["footprints"]
        if data["version"] != LIBRARY_VERSION or not isinstance(encoded, dict) or len(encoded) > MAX_LIBRARY:
            raise ValueError("Geçersiz özel kılıf kitaplığı.")
        footprints = {}
        for key, entry in encoded.items():
            if not KEY.fullmatch(key):
                raise ValueError("Özel kılıf kimliği geçersiz.")
            pads = tuple(PadSpec(**{**pad, "layers": tuple(pad["layers"])}) for pad in entry["pads"])
            holes = tuple(MechanicalHole(**hole) for hole in entry["holes"])
            footprint = Footprint(**{**entry, "pads": pads, "holes": holes})
            validate_footprint(footprint)
            footprints[key] = footprint
        return footprints
    except (KeyError, OverflowError, TypeError, plistlib.InvalidFileException) as error:
        raise ValueError("Özel kılıf kitaplığı okunamadı.") from error


def read_kicad_footprint(path: Path) -> Footprint:
    with path.open("rb") as handle:
        source = handle.read(MAX_IMPORT + 1)
    if len(source) > MAX_IMPORT:
        raise ValueError("KiCad kılıf dosyası boyut sınırını aşıyor.")
    try:
        return import_kicad_footprint(source.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ValueError("KiCad kılıf dosyası UTF-8 olarak okunamadı.") from error


def _entry(node, key, *, required=True):
    matches = children(node, key)
    if len(matches) > 1 or (required and not matches):
        raise ValueError(f"{key} alanı eksik veya birden fazla kez verilmiş.")
    return matches[0][1:] if matches else None


def _values(entry, sizes):
    if len(entry) not in sizes or not all(isinstance(value, str) for value in entry):
        raise ValueError("Geçersiz koordinat, açı veya ölçü.")
    values = tuple(float(value) for value in entry)
    if not all(isfinite(value) and abs(value) <= 9999 for value in values):
        raise ValueError("Koordinat veya ölçü izin verilen sınırı aşıyor.")
    return values


def _angle(value):
    quarters = round(value / 90)
    if abs(value - quarters * 90) > 1e-6:
        raise ValueError("Pad ve yuva dönüşleri 90° katı olmalı.")
    return (-quarters * 90) % 360  # KiCad açıları saat yönünün tersine artar.


def _drill(pad, *, required):
    record = _entry(pad, "drill", required=required)
    if record is None:
        return 0., 0., 0
    if not required:
        raise ValueError("SMD pad delik içeremez.")
    offsets = children(["drill", *record], "offset")
    if len(offsets) > 1 or (offsets and _values(offsets[0][1:], {2}) != (0, 0)):
        raise ValueError("Pad merkezinden kaydırılmış delik desteklenmiyor.")
    if offsets:
        record.remove(offsets[0])
    if record and record[0] == "oval":
        x, y = _values(record[1:], {2})
        if min(x, y) <= 0:
            raise ValueError("Oval delik ölçüsü pozitif olmalı.")
        return min(x, y), max(x, y) if x != y else 0., 90 if y > x else 0
    diameter, = _values(record, {1})
    if diameter <= 0:
        raise ValueError("Delik çapı pozitif olmalı.")
    return diameter, 0., 0


def _pad(entry):
    if len(entry) < 4 or not all(isinstance(value, str) for value in entry[1:4]):
        raise ValueError("Pad numarası, türü veya biçimi geçersiz.")
    number, kind, shape = entry[1:4]
    if kind not in {"smd", "thru_hole", "np_thru_hole"}:
        raise ValueError(f"Pad türü desteklenmiyor · {kind}")
    if shape not in {"circle", "rect", "oval", "roundrect", "square", "hexagon"}:
        raise ValueError(f"Pad biçimi desteklenmiyor · {shape}")
    if children(entry, "chamfer") or children(entry, "padstack"):
        raise ValueError("Pahlı ve katmana özel pad geometrisi desteklenmiyor.")
    x, y, *rotation = _values(_entry(entry, "at"), {2, 3})
    angle = _angle(rotation[0] if rotation else 0)
    width, height = _values(_entry(entry, "size"), {2})
    drill, slot, slot_angle = _drill(entry, required=kind != "smd")
    if kind == "np_thru_hole":
        return MechanicalHole(x, y, drill, slot, (angle + slot_angle) % 360 if slot else 0)
    if not number.strip():
        raise ValueError("Bakır pad numarası boş olamaz.")
    layers = _entry(entry, "layers")
    if not all(isinstance(layer, str) for layer in layers):
        raise ValueError("Geçersiz pad katmanları.")
    copper = tuple(layer for layer in LAYERS if "*.Cu" in layers or layer in layers)
    if (kind == "thru_hole" and copper != LAYERS) or (kind == "smd" and len(copper) != 1):
        raise ValueError("Padın bakır katmanı türüyle uyuşmuyor.")
    if slot and slot_angle != (0 if width >= height else 90):
        if width != height:
            raise ValueError("Oval delik padın uzun ekseniyle aynı yönde olmalı.")
        angle = (angle + slot_angle) % 360
    radius = 0.
    if shape == "roundrect":
        ratio, = _values(_entry(entry, "roundrect_rratio"), {1})
        radius = min(width, height) * ratio
        if not radius:
            shape = "rect"
    return PadSpec(number, x, y, min(width, height), drill, copper, shape, width, height, slot, angle, radius)


def _extent_points(root):
    for graphic in root:
        if not isinstance(graphic, list) or not graphic or graphic[0] not in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly"):
            continue
        if _entry(graphic, "layer", required=False) not in (["F.Fab"], ["B.Fab"]):
            continue
        if graphic[0] == "fp_poly":
            yield from (_values(point[1:], {2}) for point in children(["pts", *_entry(graphic, "pts")], "xy"))
        elif graphic[0] == "fp_circle":
            x, y = _values(_entry(graphic, "center"), {2})
            ex, ey = _values(_entry(graphic, "end"), {2})
            radius = hypot(ex - x, ey - y)
            yield (x - radius, y - radius)
            yield (x + radius, y + radius)
        else:
            start = _values(_entry(graphic, "start"), {2})
            end = _values(_entry(graphic, "end"), {2})
            mid = _entry(graphic, "mid", required=False)
            if graphic[0] == "fp_arc" and mid is not None:
                yield from arc_points(start, _values(mid, {2}), end)
            else:
                yield start
                yield end


def _corners(x, y, width, height, angle):
    if angle in (90, 270):
        width, height = height, width
    return (x - width / 2, y - height / 2), (x + width / 2, y + height / 2)


def import_kicad_footprint(source: str) -> Footprint:
    if len(source) > MAX_IMPORT:
        raise ValueError("KiCad kılıf dosyası boyut sınırını aşıyor.")
    for token in TOKENS.finditer(source):
        if token[1] is None and not token[0].startswith(";") and '"' in token[0]:
            raise ValueError("KiCad kılıfında kapatılmamış metin alanı var.")
    root = parse(source)
    if len(root) < 2 or root[0] not in ("footprint", "module") or not isinstance(root[1], str):
        raise ValueError("Dosya tek bir KiCad kılıfı içermeli.")
    if children(root, "net_tie_pad_groups"):
        raise ValueError("Net birleştirme grupları içeren kılıflar desteklenmiyor.")
    entries = children(root, "pad")
    if not 1 <= len(entries) <= 256:
        raise ValueError("KiCad kılıfı 1 ile 256 arasında pad veya delik içermeli.")
    pads, holes, points = [], [], list(_extent_points(root))
    used = set()
    for entry in entries:
        try:
            item = _pad(entry)
        except ValueError as error:
            raise ValueError(f"Pad {entry[1] if len(entry) > 1 else '?'} · {error}") from error
        if isinstance(item, MechanicalHole):
            holes.append(item)
            points.extend(_corners(item.x, item.y, item.length or item.diameter, item.diameter, item.angle))
        else:
            if item.number in used:
                raise ValueError(f"Birden fazla bakır pad aynı numarayı kullanıyor · {item.number}")
            used.add(item.number)
            pads.append(item)
            points.extend(_corners(item.x, item.y, item.width, item.height, item.angle))
    left, top = (min(axis) for axis in zip(*points))
    right, bottom = (max(axis) for axis in zip(*points))
    cx, cy = (left + right) / 2, (top + bottom) / 2
    footprint = Footprint(root[1], tuple(replace(pad, x=pad.x - cx, y=pad.y - cy) for pad in pads),
                          right - left, bottom - top, holes=tuple(replace(hole, x=hole.x - cx, y=hole.y - cy) for hole in holes))
    validate_footprint(footprint)
    return footprint
