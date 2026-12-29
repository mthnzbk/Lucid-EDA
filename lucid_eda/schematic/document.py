import json
import re
import tempfile
from dataclasses import asdict
from pathlib import Path

from .library import PIN_ROLES, SYMBOLS, Pin, Symbol
from .model import Component, Endpoint, Note, PartOptions, Point, Schematic, Wire

FORMAT_VERSION = 3
REF = re.compile(r"[#A-Za-z0-9_-]{1,32}")
COMPONENT_UID = re.compile(r"[0-9a-f]{32}")
TOLERANCE_LIMIT = 32
PART_NUMBER_LIMIT = 80


def encode(schematic: Schematic) -> dict:
    return {
        "version": FORMAT_VERSION,
        "components": [asdict(component) for component in schematic.components.values()],
        "wires": [
            {"start": [w.start.ref, w.start.pin], "end": [w.end.ref, w.end.pin], "corners": w.corners}
            for w in schematic.wires
        ],
        "junctions": schematic.junctions,
        "symbols": {key: asdict(symbol) for key, symbol in schematic.symbols.items()},
        "no_connect": [[pin.ref, pin.pin] for pin in sorted(schematic.no_connect)],
        "notes": {key: asdict(note) for key, note in schematic.notes.items()},
    }


def save(path: Path, schematic: Schematic) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            json.dump(encode(schematic), output, ensure_ascii=False, indent=2)
            output.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def point(data) -> Point:
    if not isinstance(data, list) or len(data) != 2 or any(
        type(value) is not int or abs(value) > 1_000_000 for value in data
    ):
        raise ValueError("Geçersiz şema koordinatı.")
    return data[0], data[1]


def endpoint(data) -> Endpoint:
    if not isinstance(data, list) or len(data) != 2 or any(not isinstance(value, str) for value in data):
        raise ValueError("Geçersiz kablo ucu.")
    return Endpoint(*data)


def load(path: Path) -> Schematic:
    return decode(json.loads(path.read_text(encoding="utf-8-sig")))


def read_symbol(data: dict) -> Symbol:
    fields = [data[key] for key in ("name", "group", "prefix", "value")]
    if not all(isinstance(value, str) and len(value) <= 120 for value in fields) or not REF.fullmatch(fields[2]):
        raise ValueError("Geçersiz özel sembol.")
    pins = tuple(Pin(**pin) for pin in data["pins"])
    if not pins or len({pin.key for pin in pins}) != len(pins):
        raise ValueError("Sembol pinleri benzersiz olmalı.")
    for pin in pins:
        if (
            not isinstance(pin.key, str) or not REF.fullmatch(pin.key)
            or not isinstance(pin.label, str) or len(pin.label) > 60 or not isinstance(pin.electrical, str)
            or not isinstance(pin.role, str) or pin.role not in PIN_ROLES
            or any(type(n) is not int or abs(n) > 256 for n in (pin.x, pin.y))
        ):
            raise ValueError("Geçersiz sembol pini.")
    strokes = tuple(tuple(stroke) for stroke in data["strokes"])
    if any(len(stroke) != 4 or any(type(n) is not int or abs(n) > 256 for n in stroke) for stroke in strokes):
        raise ValueError("Geçersiz sembol çizgisi.")
    return Symbol(*fields, pins, strokes)


def read_part_options(fields) -> PartOptions:
    if not isinstance(fields, dict):
        raise ValueError("Geçersiz bileşen seçenekleri.")
    strings = {
        key: fields[key] for key in ("scope", "direction", "source", "expected", "condition", "package", "package_ref", "unit", "firmware_path")
        if key in fields
    }
    max_len = {"firmware_path": 1024}
    if any(not isinstance(value, str) or len(value) > max_len.get(key, 240) for key, value in strings.items()):
        raise ValueError("Geçersiz bileşen seçeneği.")
    firmware_hex = fields.get("firmware_hex", "")
    if not isinstance(firmware_hex, str) or len(firmware_hex) > 200_000:
        raise ValueError("Geçersiz bileşen firmware verisi.")
    if "firmware_hex" in fields:
        strings["firmware_hex"] = firmware_hex
    if strings.get("scope", "global") not in ("global", "local") or strings.get("direction", "bidirectional") not in (
        "input", "output", "bidirectional",
    ):
        raise ValueError("Geçersiz etiket kapsamı veya port yönü.")
    lists = {}
    for key in ("exclusions", "alternatives"):
        values = fields.get(key, ())
        if not isinstance(values, (list, tuple)) or any(not isinstance(value, str) or len(value) > 80 for value in values):
            raise ValueError("Geçersiz bileşen seçenekleri listesi.")
        lists[key] = tuple(values)
    return PartOptions(**strings, **lists)


def decode(data) -> Schematic:
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] not in (1, 2, FORMAT_VERSION):
        raise ValueError("Bu dosyanın şema biçimi desteklenmiyor.")
    schematic = Schematic()
    try:
        if data["version"] == FORMAT_VERSION:
            for key, symbol in data["symbols"].items():
                if not REF.fullmatch(key) or key in SYMBOLS:
                    raise ValueError("Geçersiz sembol kimliği.")
                schematic.symbols[key] = read_symbol(symbol)
            for key, note in data["notes"].items():
                if not REF.fullmatch(key) or not isinstance(note["text"], str) or len(note["text"]) > 2000:
                    raise ValueError("Geçersiz şema notu.")
                schematic.notes[key] = Note(point(note["position"]), note["text"])
        if not isinstance(data["components"], list) or not isinstance(data["wires"], list):
            raise ValueError("Şema bileşen ve kablo listeleri eksik.")
        for item in data["components"]:
            ref, kind, value, rotation = (item[key] for key in ("ref", "kind", "value", "rotation"))
            if (
                not isinstance(ref, str) or not REF.fullmatch(ref)
                or ref in schematic.components or kind not in (SYMBOLS | schematic.symbols)
                or not isinstance(value, str) or len(value) > 120
                or type(rotation) is not int or rotation not in (0, 90, 180, 270)
            ):
                raise ValueError("Geçersiz bileşen kaydı.")
            mirror_x, mirror_y = item.get("mirror_x", False), item.get("mirror_y", False)
            if type(mirror_x) is not bool or type(mirror_y) is not bool:
                raise ValueError("Geçersiz bileşen yönü.")
            tolerance = item.get("tolerance", "")
            part_number = item.get("part_number", "")
            if (
                not isinstance(tolerance, str) or len(tolerance) > TOLERANCE_LIMIT
                or not isinstance(part_number, str) or len(part_number) > PART_NUMBER_LIMIT
            ):
                raise ValueError("Geçersiz bileşen özelliği.")
            part = Component(ref, kind, value, point(item["position"]), rotation, mirror_x, mirror_y, tolerance, part_number)
            part.options = read_part_options(item.get("options", {}))
            if "uid" in item:
                uid = item["uid"]
                if not isinstance(uid, str) or not COMPONENT_UID.fullmatch(uid):
                    raise ValueError("Geçersiz bileşen kimliği.")
                part.uid = uid
            schematic.components[ref] = part
        if data["version"] >= 2:
            junctions = data["junctions"]
            if not isinstance(junctions, dict):
                raise ValueError("Geçersiz bağlantı noktası listesi.")
            for ref, position in junctions.items():
                if not REF.fullmatch(ref) or ref in schematic.components:
                    raise ValueError("Geçersiz bağlantı noktası kaydı.")
                schematic.junctions[ref] = point(position)
        for item in data["wires"]:
            if not isinstance(item["corners"], list):
                raise ValueError("Geçersiz kablo köşeleri.")
            schematic.connect(Wire(
                endpoint(item["start"]), endpoint(item["end"]), tuple(map(point, item["corners"])),
            ))
        if data["version"] == FORMAT_VERSION:
            schematic.no_connect = {endpoint(pin) for pin in data["no_connect"]}
            for pin in schematic.no_connect:
                schematic.pin(pin)
            if any(wire.endpoints & schematic.no_connect for wire in schematic.wires):
                raise ValueError("Kullanılmayan olarak işaretlenen bir pine kablo bağlı.")
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("Şemada eksik alan veya bilinmeyen bileşen ucu var.") from error
    return schematic
