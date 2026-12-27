from dataclasses import replace

from PySide6.QtGui import QColor

from ..pcb import model as pcb_model
from .geometry import at_part, capsule, extruded_faces, rectangle, rounded_rectangle


def _leads(view, part, z_top, r=0.35):
    col = QColor("#c4bdb0")
    for pad in part.footprint.pads:
        cx, cy = pcb_model.pad_position(part, pad)
        yield from extruded_faces(view, capsule(cx, cy, r * 2, r * 2), 0.0, z_top, col, col, col.darker(125))


def _box(view, part, x_off, y_off, w, h, z0, z1, col, round_r=0.0):
    cx, cy = at_part(part, x_off, y_off)
    shape = rounded_rectangle(cx, cy, w, h, round_r, part.rotation) if round_r > 0 else rectangle(cx, cy, w, h, part.rotation)
    yield from extruded_faces(view, shape, z0, z1, col, col, col.darker(128))


def _axial_body(view, part, width, height, high, body_col, bands):
    yield from _leads(view, part, 1.35, 0.32)
    lead = QColor("#c4bdb0")
    yield from _box(view, part, 0, 0, width * 1.15, 0.6, 1.1, 1.45, lead)
    z0, z1 = 0.5, max(1.8, high)
    yield from _box(view, part, 0, 0, width, height, z0, z1, body_col, min(width, height) * 0.35)
    for frac, bcol in bands:
        yield from _box(view, part, frac * width, 0, max(0.35, width * 0.075), height * 0.96, z0, z1 + 0.03, QColor(bcol))


def _vertical_radial(view, part, width, height, high):
    yield from _leads(view, part, 0.9, 0.32)
    body = QColor("#1e4369")
    yield from extruded_faces(view, capsule(part.x, part.y, width, height), 0.8, high, body, body, body.darker(130))
    top_col = QColor("#cfd6dc")
    yield from extruded_faces(view, capsule(part.x, part.y, width * 0.78, height * 0.78), high, high + 0.12, top_col, top_col, top_col)
    yield from _box(view, part, width * 0.34, 0, width * 0.16, height * 0.28, 0.85, high + 0.05, QColor("#dce2e8"))


def _to_power(view, part, width, height, high):
    yield from _leads(view, part, 1.2, 0.38)
    tab = QColor("#bcc4cc")
    yield from _box(view, part, 0, -height * 0.32, width, 1.2, 0.8, high, tab)
    yield from _box(view, part, 0, -height * 0.32, 2.8, 1.26, high * 0.76, high * 0.92, QColor("#182026"))
    body = QColor("#2a2e36")
    yield from _box(view, part, 0, height * 0.12, width, height * 0.65, 0.8, high * 0.68, body)


def _display_body(view, part, width, height, high, name):
    if "7 segment" in name or "matris" in name:
        yield from _leads(view, part, 0.6, 0.32)
        yield from _box(view, part, 0, 0, width, height, 0.4, high, QColor("#262a30"), 0.4)
        yield from _box(view, part, 0, 0, width * 0.88, height * 0.82, high, high + 0.08, QColor("#121417"))
        lit = QColor("#d94032")
        yield from _box(view, part, 0, 0, width * 0.45, height * 0.12, high + 0.08, high + 0.14, lit)
        return
    pcb_col = QColor("#1b4d6e") if "oled" in name else QColor("#246848")
    yield from _leads(view, part, 1.2, 0.34)
    yield from _box(view, part, 0, 0, width, height, 1.0, 2.6, pcb_col)
    bezel = QColor("#1a1e24")
    yield from _box(view, part, 0, 0, width * 0.86, height * 0.74, 2.6, high, bezel)
    scr = QColor("#142a44") if "oled" in name else QColor("#4d7a42")
    yield from _box(view, part, 0, 0, width * 0.76, height * 0.58, high, high + 0.08, scr)


def _dev_board(view, part, width, height, high, name):
    pcb_col = QColor("#1f5a4a") if "pico" in name else QColor("#1b486b") if "arduino" in name else QColor("#22262e")
    yield from _leads(view, part, 2.2, 0.35)
    yield from _box(view, part, 0, 0, width, height, 2.0, 3.6, pcb_col, 0.6)
    mcu = QColor("#262a32")
    yield from _box(view, part, 0, 0, min(width, height) * 0.42, min(width, height) * 0.42, 3.6, 4.6, mcu)
    usb = QColor("#bcc4cc")
    yield from _box(view, part, 0, -height / 2 + 2.8, 8.2, 6.2, 3.6, 6.6, usb)
    if "esp32" in name or "esp8266" in name:
        yield from _box(view, part, 0, height * 0.14, min(width - 4.0, 15.8), 16.0, 3.6, min(high, 6.8), QColor("#b8c0c8"))


def tht_part_faces(view, part, name, color):
    x, y, angle = part.x, part.y, part.rotation
    w, h, high = part.footprint.width, part.footprint.height, part.footprint.body_height

    if "dikey" in name and name.startswith("direnç"):
        yield from _leads(view, part, 1.0, 0.3)
        yield from extruded_faces(view, capsule(x, y, w, h), 0.8, high, QColor("#d5b783"), QColor("#d5b783"), QColor("#9e8458"))
        return True
    if name.startswith(("direnç", "resistor", "r_", "axial")):
        yield from _axial_body(view, part, w, h, high, QColor("#d5b783"),
                               ((-0.30, "#7c4b27"), (-0.10, "#23252a"), (0.10, "#b8352a"), (0.30, "#c89b3c")))
        return True
    if name.startswith(("diyot", "diode", "do-")):
        body = QColor("#c86b32") if "do-35" in name else QColor("#242830")
        band = "#181a1f" if "do-35" in name else "#cfd4da"
        yield from _axial_body(view, part, w, h, high, body, ((0.30, band),))
        return True
    if name.startswith("radyal"):
        yield from _vertical_radial(view, part, w, h, high)
        return True
    if name.startswith(("seramik", "kondansatör")):
        yield from _leads(view, part, 1.0, 0.3)
        yield from _box(view, part, 0, 0, w, h, 0.9, high, QColor("#d8863c"), min(w, h) * 0.42)
        return True
    if name.startswith("bobin"):
        col = QColor("#3c7a52") if "eksenel" in name else QColor("#343840")
        if "eksenel" in name:
            yield from _axial_body(view, part, w, h, high, col, ((0.0, "#b87a3d"),))
        else:
            yield from _leads(view, part, 0.8, 0.35)
            yield from extruded_faces(view, capsule(x, y, w, h), 0.7, high, col, col, col.darker(130))
        return True
    if name.startswith(("to-220", "to-247", "to-126")):
        yield from _to_power(view, part, w, h, high)
        return True
    if name.startswith("to-92"):
        yield from _leads(view, part, 1.5, 0.28)
        yield from extruded_faces(view, capsule(x, y, w, h, angle), 1.4, high, QColor("#2a2e36"), QColor("#2a2e36"), QColor("#1b1e24"))
        return True
    if name.startswith(("tact buton", "anahtar", "sürgülü anahtar")):
        yield from _leads(view, part, 0.5, 0.32)
        yield from _box(view, part, 0, 0, w, h, 0.2, high * 0.65, QColor("#3e444e"), 0.4)
        cap = QColor("#23272e") if "tact" in name else QColor("#1c2026")
        if "tact" in name:
            yield from extruded_faces(view, capsule(x, y, min(w, h) * 0.54, min(w, h) * 0.54), high * 0.65, high, cap, cap, cap.darker(125))
        else:
            yield from _box(view, part, -w * 0.15, 0, w * 0.32, h * 0.55, high * 0.65, high, cap)
        return True
    if name.startswith("röle"):
        yield from _leads(view, part, 0.5, 0.35)
        yield from _box(view, part, 0, 0, w, h, 0.3, high, QColor("#2a7db8"), 0.5)
        yield from _box(view, part, 0, -h * 0.28, w * 0.72, 1.2, high, high + 0.05, QColor("#e2e8ee"))
        return True
    if name.startswith(("potansiyometre", "trimpot")):
        yield from _leads(view, part, 0.6, 0.32)
        if "trimpot" in name:
            yield from _box(view, part, 0, 0, w, h, 0.4, high, QColor("#256ca3"))
            yield from extruded_faces(view, capsule(*at_part(part, -w * 0.25, 0), 2.1, 2.1), high, high + 0.4, QColor("#c8a850"), QColor("#c8a850"), QColor("#8e7430"))
        else:
            yield from _box(view, part, 0, 0, w, h, 0.4, 5.5, QColor("#366858"))
            yield from extruded_faces(view, capsule(x, y, 6.0, 6.0), 5.5, high, QColor("#bcc4cc"), QColor("#bcc4cc"), QColor("#889098"))
        return True
    if name.startswith(("kristal", "osilatör")):
        yield from _leads(view, part, 0.6, 0.3)
        yield from _box(view, part, 0, 0, w, h, 0.4, high, QColor("#bfc6ce"), min(w, h) * 0.45)
        return True
    if name.startswith("buzzer"):
        yield from _leads(view, part, 0.6, 0.32)
        yield from extruded_faces(view, capsule(x, y, w, h), 0.4, high, QColor("#242830"), QColor("#242830"), QColor("#14171c"))
        yield from extruded_faces(view, capsule(x, y, 2.6, 2.6), high, high + 0.05, QColor("#101216"), QColor("#101216"), QColor("#101216"))
        return True
    if name.startswith("pil yuvası"):
        yield from _box(view, part, 0, 0, w, h, 0.0, 2.5, QColor("#282c34"), 2.0)
        yield from extruded_faces(view, capsule(x, y, 19.5, 19.5), 2.5, 5.6, QColor("#cfd5dc"), QColor("#cfd5dc"), QColor("#9aa2aa"))
        yield from _box(view, part, 0, 0, w * 0.85, 4.5, 5.6, high, QColor("#b8c0c8"))
        return True
    if name.startswith("sigorta"):
        yield from _leads(view, part, 1.2, 0.4)
        for sx in (-w * 0.38, w * 0.38):
            yield from _box(view, part, sx, 0, 4.2, h * 0.85, 1.0, high, QColor("#c4cbd2"))
        yield from _box(view, part, 0, 0, w * 0.56, h * 0.72, 1.2, high * 0.92, QColor("#b9d6e2"), h * 0.3)
        return True
    if name.startswith("vidalı klemens"):
        yield from _box(view, part, 0, 0, w, h, 0.0, high, QColor("#2b7a52"), 0.4)
        for pad in part.footprint.pads:
            px, py = pcb_model.pad_position(part, pad)
            yield from extruded_faces(view, capsule(px, py, 2.6, 2.6), high, high + 0.15, QColor("#c8a850"), QColor("#c8a850"), QColor("#8e7430"))
        return True
    if any(k in name for k in ("7 segment", "matris", "oled", "tm1637", "nokia", "lcd")):
        yield from _display_body(view, part, w, h, high, name)
        return True
    if any(k in name for k in ("arduino", "pro micro", "pro mini", "esp32", "pico", "esp8266", "nrf24", "hc-0", "hm-10", "jdy-23", "lm2596")):
        yield from _dev_board(view, part, w, h, high, name)
        return True
    return False
