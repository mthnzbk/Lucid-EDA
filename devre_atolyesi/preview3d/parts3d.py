from dataclasses import replace

from PySide6.QtGui import QColor

from ..pcb import model as pcb_model
from .geometry import (
    Face, at_part, capsule, chip_leads, chip_outline, extruded_faces, rectangle, rounded_rectangle,
)


def component_color(part):
    footprint = part.footprint.name.casefold()
    if footprint.startswith(("arduino", "raspberry", "esp")):
        return QColor("#204e4a") if ("wroom" in footprint or "mini" in footprint) else QColor("#31627a")
    if footprint.startswith(("direnç", "resistor", "r_", "axial")):
        return QColor("#d5b783")
    if footprint.startswith(("led", "d_led")):
        return QColor("#be4f40")
    if footprint.startswith(("pin başlığı", "vidalı klemens", "connector", "header", "pinheader", "terminal", "j_")):
        return QColor("#47505a")
    if footprint.startswith(("soic", "tqfp", "qfn", "vqfn", "lga", "sot-", "sod-", "sma ", "smb ", "to-220", "to-92")):
        return QColor("#2e323a")
    if footprint.startswith("usb"):
        return QColor("#b4bcc4")
    if footprint.startswith(("ws2812b", "smd led")):
        return QColor("#e6e8ec")
    if footprint.startswith("smd direnç"):
        return QColor("#282c34")
    if footprint.startswith("smd tantal"):
        return QColor("#d49b38")
    if footprint.startswith("smd elektrolitik"):
        return QColor("#c6ccd2")
    if footprint.startswith("smd "):
        return QColor("#c69a6b")
    return QColor("#50535b")


def _smd_leads(view, part, width, height):
    lead = QColor("#c4bdb0")
    for pad in part.footprint.pads:
        cx, cy = pcb_model.pad_position(part, pad)
        pw = min(max(0.2, pad.width or pad.diameter), 0.7)
        ph = min(max(0.2, pad.height or pad.diameter), 0.7)
        foot = rectangle(cx, cy, pw, ph, part.rotation)
        yield from extruded_faces(view, foot, 0, 0.24, lead, lead, lead.darker(125))


def _pin1_dot(view, part, x_off, y_off, z):
    px, py = at_part(part, x_off, y_off)
    dot = capsule(px, py, 0.45, 0.45)
    yield Face(tuple((dx, dy, z + 0.02) for dx, dy in dot), QColor("#e8ecee"), True, edged=False)


def _esp32_module(view, part, width, height, high, name):
    pcb_col = QColor("#204e4a")
    shield = QColor("#b8c0c8")
    yield from extruded_faces(view, rectangle(part.x, part.y, width, height, part.rotation), 0, 0.8, pcb_col, pcb_col, pcb_col.darker(130))
    shield_h = height * 0.70
    sx, sy = at_part(part, 0, (height - shield_h) / 2 - 0.3)
    yield from extruded_faces(view, rectangle(sx, sy, width - 1.6, shield_h, part.rotation), 0.8, high, shield, shield, shield.darker(128))
    ax, ay = at_part(part, 0, -height / 2 + 2.2)
    if "32ue" in name or "wroom-1u" in name:
        ufl = QColor("#c8a24c")
        yield from extruded_faces(view, capsule(ax, ay, 2.2, 2.2), 0.8, 1.8, ufl, ufl, ufl.darker(125))
    else:
        ant = QColor("#d4a24a")
        yield from extruded_faces(view, rectangle(ax, ay, width * 0.55, 1.2, part.rotation), 0.8, 0.88, ant, ant, ant.darker(120))


def part_faces(view, part):
    fp = part.footprint
    if fp.body_height <= 0 or min(fp.width, fp.height) <= 0:
        return
    x, y, angle = part.x, part.y, part.rotation
    width, height, high = fp.width, fp.height, fp.body_height
    color = component_color(part)
    name = fp.name.casefold()
    if name.startswith("esp32") and ("wroom" in name or "mini" in name):
        yield from _esp32_module(view, part, width, height, high, name)
        return
    if name.startswith(("soic", "tqfp")):
        yield from _smd_leads(view, part, width, height)
        yield from extruded_faces(view, rectangle(x, y, width, height, angle), 0.12, high, color, color, color.darker(130))
        yield from _pin1_dot(view, part, -width / 2 + 0.7, -height / 2 + 0.7, high)
        return
    if name.startswith(("qfn", "vqfn", "lga")):
        yield from _smd_leads(view, part, width, height)
        yield from extruded_faces(view, rectangle(x, y, width, height, angle), 0.05, high, color, color, color.darker(130))
        yield from _pin1_dot(view, part, -width / 2 + 0.6, -height / 2 + 0.6, high)
        return
    if name.startswith("smd elektrolitik"):
        base = QColor("#22262c")
        yield from extruded_faces(view, rectangle(x, y, width, height, angle), 0, 0.65, base, base, base.darker(125))
        can = capsule(x, y, width * 0.86, height * 0.86)
        yield from extruded_faces(view, can, 0.65, high, color, color, color.darker(120))
        bx, by = at_part(part, width * 0.16, 0)
        mark = QColor("#20242a")
        yield from extruded_faces(view, rectangle(bx, by, width * 0.25, height * 0.5, angle), high - 0.02, high + 0.04, mark, mark, mark)
        return
    if name.startswith("smd led"):
        cap = QColor("#cfd4da")
        yield from extruded_faces(view, rectangle(x, y, width * 0.72, height, angle), 0, high * 0.55, color, color, color.darker(120))
        lens = QColor("#e8c84a")
        yield from extruded_faces(view, rectangle(x, y, width * 0.45, height * 0.7, angle), high * 0.55, high, lens, lens, lens.darker(115))
        for side in (-1, 1):
            cx, cy = at_part(part, side * width * 0.41, 0)
            yield from extruded_faces(view, rectangle(cx, cy, width * 0.18, height, angle), 0, high * 0.56, cap, cap, cap.darker(125))
        return
    if name.startswith("smd "):
        cap = QColor("#cfd4da")
        yield from extruded_faces(view, rectangle(x, y, width * 0.62, height, angle), 0, high, color, color, color.darker(125))
        for side in (-1, 1):
            cx, cy = at_part(part, side * width * 0.39, 0)
            yield from extruded_faces(view, rectangle(cx, cy, width * 0.22, height, angle), 0, high + 0.02, cap, cap, cap.darker(125))
        if name.startswith("smd tantal"):
            bx, by = at_part(part, -width * 0.2, 0)
            bar = QColor("#6e4c18")
            yield from extruded_faces(view, rectangle(bx, by, width * 0.16, height * 0.9, angle), high - 0.02, high + 0.04, bar, bar, bar)
        return
    if name.startswith(("sot-23", "sot-223", "sod-", "sma ", "smb ")):
        yield from _smd_leads(view, part, width, height)
        yield from extruded_faces(view, rectangle(x, y, width, height, angle), 0.08, high, color, color, color.darker(130))
        if name.startswith(("sod-", "sma ", "smb ")):
            bx, by = at_part(part, width * 0.28, 0)
            band = QColor("#cfd4da")
            yield from extruded_faces(view, rectangle(bx, by, width * 0.16, height * 0.96, angle), high - 0.02, high + 0.03, band, band, band)
        return
    if name.startswith("to-220"):
        tab = QColor("#bcc4cc")
        tx, ty = at_part(part, 0, -height * 0.32)
        yield from extruded_faces(view, rectangle(tx, ty, width, 1.2, angle), 0.5, high, tab, tab, tab.darker(125))
        bx, by = at_part(part, 0, height * 0.12)
        yield from extruded_faces(view, rectangle(bx, by, width, height * 0.65, angle), 0.5, high * 0.68, color, color, color.darker(130))
        return
    if name.startswith("to-92"):
        yield from extruded_faces(view, capsule(x, y, width, height, angle), 1.0, high, color, color, color.darker(130))
        return
    if name.startswith("usb "):
        yield from extruded_faces(view, rounded_rectangle(x, y, width, height, 0.4, angle), 0, high, color, color, color.darker(128))
        port = QColor("#1b2026")
        px, py = at_part(part, 0, -height * 0.38)
        yield from extruded_faces(view, rectangle(px, py, width * 0.72, 0.8, angle), 0.35, high - 0.35, port, port, port)
        return
    if name.startswith("ws2812b"):
        yield from extruded_faces(view, rectangle(x, y, width, height, angle), 0, high * 0.75, color, color, color.darker(122))
        lens = QColor("#a9d8ea")
        yield from extruded_faces(view, capsule(x, y, width * 0.62, height * 0.62), high * 0.75, high, lens, lens, lens.darker(115))
        return
    if name.startswith("led"):
        flange = capsule(x, y, width, height)
        yield from extruded_faces(view, flange, 0, high * .15, color, color, color.darker(135))
        shape = capsule(x, y, width * .84, height * .84)
        yield from extruded_faces(view, shape, high * .15, high * .67, color, color, color.darker(145))
        small_ring = capsule(x, y, width * .53, height * .53)
        lower = tuple((px, py, high * .67) for px, py in shape)
        upper = tuple((px, py, high) for px, py in small_ring)
        for index, (a, b) in enumerate(zip(lower, upper)):
            next_index = (index + 1) % len(lower)
            radial = a[0] - x, a[1] - y, high * .15
            if view.facing(radial):
                yield Face((a, lower[next_index], upper[next_index], b), color.lighter(107 + index % 7), edged=False)
        yield Face(upper, color.lighter(125), True, edged=False)
        return
    if name.startswith(("direnç", "resistor", "r_", "axial")):
        outline = capsule(x, y, width, height, angle)
    elif name.startswith(("pdip", "dip")):
        yield from chip_leads(view, part, high)
        yield from extruded_faces(view, chip_outline(part), .24, high, color, color, color.darker(132))
        return
    elif name.startswith(("pin başlığı", "vidalı klemens")):
        outline = rounded_rectangle(x, y, width, height, min(width, height) * .08, angle)
    else:
        outline = rectangle(x, y, width, height, angle)
    yield from extruded_faces(view, outline, 0, high, color, color, color.darker(132))
    if name.startswith("pin başlığı"):
        pin_color = QColor("#bc9860")
        for pad in fp.pads:
            lead = rectangle(*pcb_model.pad_position(part, pad), .60, .60, angle)
            for face in extruded_faces(view, lead, high, high + 1, pin_color, pin_color, pin_color.darker(126)):
                yield replace(face, top=False)
