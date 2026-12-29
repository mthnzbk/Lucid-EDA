"""Read the linear Gerber and decimal Excellon used by PCB production exports."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPainterPathStroker, QTransform


SCALE = 1000
MAX_FILE = 12_000_000
MAX_FILES = 32
MAX_JOB = 32_000_000
EXTENSIONS = {".gbr", ".ger", ".gko", ".gm1", ".gtl", ".gbl", ".gts", ".gbs", ".gto", ".gbo", ".gtp", ".gbp", ".drl", ".xln"}


@dataclass
class Layer:
    name: str
    function: str
    graphics: QPainterPath
    mask_openings: bool = False


def _number(raw):
    number = float(raw)
    if not isfinite(number) or abs(number) > 100_000:
        raise ValueError("CAM ölçüsü izin verilen aralığın dışında.")
    return number


def _path():
    result = QPainterPath()
    result.setFillRule(Qt.FillRule.WindingFill)
    return result


def _stroke(start, end, diameter):
    if diameter <= 0:
        raise ValueError("Bakır çizgisi veya delik çapı pozitif olmalı.")
    if start == end:
        result = _path()
        result.addEllipse(start, diameter / 2, diameter / 2)
        return result
    line = QPainterPath(start)
    line.lineTo(end)
    stroker = QPainterPathStroker()
    stroker.setWidth(diameter)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    return stroker.createStroke(line)


def _aperture(name, size):
    width = size[0]
    if name == "P":
        from math import cos, pi, sin
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPolygonF
        sides = max(3, int(round(size[1])))
        rot = (size[2] * pi / 180.0) if len(size) > 2 else 0.0
        r = width / 2.0
        shape = _path()
        shape.addPolygon(QPolygonF([QPointF(r * cos(rot + 2 * pi * i / sides), r * sin(rot + 2 * pi * i / sides)) for i in range(sides)]))
        shape.closeSubpath()
        return shape
    height = width if name == "C" else size[1]
    if min(width, height) <= 0:
        raise ValueError("Apertür boyutu pozitif olmalı.")
    rect = QRectF(-width / 2, -height / 2, width, height)
    shape = _path()
    if name == "C":
        shape.addEllipse(rect)
    elif name == "R":
        shape.addRect(rect)
    else:
        radius = min(width, height) / 2
        shape.addRoundedRect(rect, radius, radius)
    return shape


def _commands(text):
    extended = False
    for index, block in enumerate(text.strip("\ufeff").split("%")):
        if index % 2:
            extended = True
            text = "".join(block.split())
            if text.startswith("AM"):
                yield text.rstrip("*"), True
                continue
        else:
            extended = False
        for item in block.split("*"):
            if item.strip():
                # Preserve comments and attributes, whose values may contain spaces.
                command = item.strip()
                yield command if command.startswith(("G04", "TF", "TA", "TO", "TD")) else "".join(command.split()), extended


def _macro(template, unit):
    shape = _path()
    for primitive in template:
        code, exposure, *values = primitive.split(",")
        if exposure != "1":
            raise ValueError("Bu apertür makrosu desteklenmiyor.")
        parameters = [_number(value) for value in values]
        if code == "21" and len(parameters) == 5:
            width, height, x, y, angle = parameters
            figure = _aperture("R", (width * unit, height * unit))
        elif code == "1" and len(parameters) in (3, 4):
            diameter, x, y, *angles = parameters
            angle = angles[0] if angles else 0
            figure = _aperture("C", (diameter * unit,))
        else:
            raise ValueError("Bu apertür makrosu desteklenmiyor.")
        transform = QTransform().rotate(-angle).translate(x * unit, -y * unit)
        shape = shape.united(transform.map(figure))
    return shape


def _region(contours):
    result = QPainterPath()
    result.setFillRule(Qt.FillRule.OddEvenFill)
    for contour in contours:
        if len(contour) < 4 or contour[0] != contour[-1]:
            raise ValueError("Gerber bölgesinin konturu kapalı olmalı.")
        result.moveTo(contour[0])
        for point in contour[1:]:
            result.lineTo(point)
        result.closeSubpath()
    return result


def read_gerber(source, name="Gerber"):
    image, batch = _path(), _path()
    macros, apertures = {}, {}
    dark, negative = True, False
    function, unit, format_spec = "", SCALE, None
    position = QPointF()
    selected, modal, contours = None, None, None
    finished = False

    def flush():
        nonlocal image, batch
        if not batch.isEmpty():
            image = image.united(batch) if dark else image.subtracted(batch)
            batch = _path()

    def coordinate(raw, index):
        if format_spec is None:
            raise ValueError("Gerber koordinat biçimi eksik.")
        mode, axes = format_spec
        whole, fraction = axes[index]
        if len(raw.lstrip("+-")) > whole + fraction:
            raise ValueError("Gerber koordinatı belirtilen biçimi aşıyor.")
        signed = -1 if raw.startswith("-") else 1
        value = raw.lstrip("+-")
        if mode == "T":
            value = value.ljust(whole + fraction, "0")
        return signed * int(value) / 10 ** fraction * unit

    for index, (command, extended) in enumerate(_commands(source)):
        if index > 400_000:
            raise ValueError("Gerber katmanında çok fazla çizim işlemi var.")
        if command == "M02" and not extended:
            finished = True
            break
        if extended:
            if spec := re.fullmatch(r"FS([LT])AX(\d)(\d)Y(\d)(\d)", command):
                mode, *digits = spec.groups()
                a, b, c, d = map(int, digits)
                format_spec = mode, ((a, b), (c, d))
            elif command in ("MOMM", "MOIN"):
                unit = SCALE if command == "MOMM" else SCALE * 25.4
            elif command.startswith("TF.FileFunction,"):
                function = command.partition(",")[2]
            elif command == "TF.FilePolarity,Negative":
                negative = True
            elif command.startswith(("TF", "TA", "TO", "TD")):
                continue
            elif command in ("LPD", "LPC"):
                flush()
                dark = command == "LPD"
            elif command.startswith("AM"):
                macro_name, *template = command[2:].split("*")
                macros[macro_name] = template
            elif definition := re.fullmatch(r"ADD(\d+)([A-Za-z][\w.-]*)(?:,(.+))?", command):
                number, aperture, raw = definition.groups()
                size = tuple(_number(value) * unit for value in raw.split("X")) if raw else ()
                if aperture == "P" and len(size) in (2, 3):
                    sides = max(3, int(round(size[1] / unit)))
                    rot = (size[2] / unit) if len(size) == 3 else 0.0
                    apertures[number] = _aperture("P", (size[0], sides, rot)), None
                elif aperture in {"C", "R", "O"} and len(size) == (1 if aperture == "C" else 2):
                    width = size[0] if aperture == "C" else None
                    apertures[number] = _aperture(aperture, size), width
                elif aperture in macros and not size:
                    apertures[number] = _macro(macros[aperture], unit), None
                else:
                    raise ValueError(f"Apertür önizleme kapsamı dışında · {aperture}")
            else:
                raise ValueError(f"Gerber komutu desteklenmiyor · {command[:60]}")
            continue
        if command.startswith("G04") or command in ("G01", "G1", "G74", "G75"):
            continue
        if command == "G36" and contours is None:
            contours = []
            continue
        if command == "G37" and contours is not None:
            flush()
            region = _region(contours)
            image = image.united(region) if dark else image.subtracted(region)
            contours = None
            continue
        if aperture := re.fullmatch(r"(?:G54)?D([1-9]\d+)", command):
            if aperture[1] not in apertures:
                raise ValueError(f"Gerber apertürü tanımsız · {aperture[1]}")
            selected = apertures[aperture[1]]
            continue
        if operation := re.fullmatch(r"(?:G0?1)?(?:X([+-]?\d+))?(?:Y([+-]?\d+))?(?:D0?([123]))?", command):
            x, y, action = operation.groups()
            modal = action or modal
            if not modal or not any((x, y, action)):
                raise ValueError("Gerber çizim işlemi eksik.")
            target = QPointF(coordinate(x, 0) if x else position.x(), -coordinate(y, 1) if y else position.y())
            if contours is not None:
                if modal == "2":
                    contours.append([target])
                elif modal == "1" and contours:
                    contours[-1].append(target)
                else:
                    raise ValueError("Gerber bölge işlemi geçersiz.")
            elif modal == "3" and selected:
                batch.addPath(selected[0].translated(target))
            elif modal == "1" and selected and selected[1]:
                batch.addPath(_stroke(position, target, selected[1]))
            elif modal != "2":
                raise ValueError("Doğrusal Gerber çizimi için dairesel apertür gerekli.")
            position = target
            continue
        raise ValueError(f"Gerber komutu desteklenmiyor · {command[:60]}")
    if not finished or contours is not None:
        raise ValueError("Gerber katmanı eksik veya kesik.")
    flush()
    return Layer(name, function, image, negative and function.startswith("Soldermask"))


def read_drill(source, name="Excellon"):
    path = _path()
    unit, tool, tools = None, None, {}
    function, finished = "Drill", False
    coordinate = r"X([+-]?(?:\d+\.\d*|\.\d+))Y([+-]?(?:\d+\.\d*|\.\d+))"
    for row in source.splitlines():
        row = row.strip()
        if row.startswith("; #@! TF.FileFunction,"):
            function = row.partition(",")[2]
        if not row or row.startswith(";") or row in ("M48", "%", "G90", "G05", "M95"):
            continue
        if row == "M30":
            finished = True
            break
        if row in ("METRIC", "INCH"):
            unit = SCALE if row == "METRIC" else 25.4 * SCALE
        elif record := re.fullmatch(r"T(\d+)C(\d+(?:\.\d+)?)", row):
            if not unit:
                raise ValueError("Delik dosyasında ölçü birimi eksik.")
            tools[int(record[1])] = _number(record[2]) * unit
        elif selection := re.fullmatch(r"T(\d+)", row):
            tool = tools.get(int(selection[1]))
            if not tool:
                raise ValueError("Delik takımı tanımlanmamış veya çapı geçersiz.")
        elif hole := re.fullmatch(coordinate + "(?:G85" + coordinate + ")?", row):
            if not unit or not tool:
                raise ValueError("Delik takımı veya ölçü birimi eksik.")
            x, y, sx, sy = hole.groups()
            start = QPointF(_number(x) * unit, -_number(y) * unit)
            end = QPointF(_number(sx) * unit, -_number(sy) * unit) if sx is not None else start
            path.addPath(_stroke(start, end, tool))
        else:
            raise ValueError(f"Ondalıklı Excellon önizleme kapsamı dışında · {row[:60]}")
    if not finished:
        raise ValueError("Delik dosyası eksik veya kesik.")
    return Layer(name, function, path)


def read_layers(paths):
    layers, total = [], 0

    def append(name, source):
        nonlocal total
        total += len(source)
        if len(layers) >= MAX_FILES or total > MAX_JOB:
            raise ValueError("CAM işi katman veya boyut sınırını aşıyor.")
        if len(source) > MAX_FILE:
            raise ValueError(f"CAM katmanı çok büyük · {name}")
        try:
            text = source.decode("utf-8-sig")
            reader = read_drill if Path(name).suffix.lower() in {".drl", ".xln"} else read_gerber
            layers.append(reader(text, name))
        except ValueError as error:
            raise ValueError(f"{name} · {error}") from error

    for path in map(Path, paths):
        if path.suffix.lower() == ".zip":
            with ZipFile(path) as archive:
                for member in archive.infolist():
                    name = PurePosixPath(member.filename).name
                    if not member.is_dir() and Path(name).suffix.lower() in EXTENSIONS:
                        if member.file_size > MAX_FILE:
                            raise ValueError(f"CAM katmanı çok büyük · {name}")
                        with archive.open(member) as stream:
                            append(name, stream.read(MAX_FILE + 1))
        elif path.suffix.lower() in EXTENSIONS:
            with path.open("rb") as stream:
                append(path.name, stream.read(MAX_FILE + 1))
        else:
            raise ValueError(f"CAM dosya uzantısı desteklenmiyor · {path.name}")
    if not layers:
        raise ValueError("Gösterilecek Gerber veya delik katmanı bulunamadı.")
    return layers
