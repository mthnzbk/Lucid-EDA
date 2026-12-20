from dataclasses import replace

from ..project import PRIMARY_SHEET, Project
from ..schematic.examples_extra import ne555_example, power_supply_example
from ..schematic.model import Endpoint, Schematic, Wire
from ..schematic.network import build_network
from .autorouter import autoroute
from .connectivity import board_from_schematic
from .model import Board, board_bytes


def _p(sheet, kind, pos, value=None):
    comp = sheet.place(kind, pos)
    if value is not None:
        comp.value = value
    return comp


def _w(sheet, s, sp, t, tp):
    sheet.connect(Wire(Endpoint(s.ref, sp), Endpoint(t.ref, tp)))


def _pack_pcb_project(sheet: Schematic, width: float = 82.0, height: float = 56.0) -> Project:
    net = build_network({PRIMARY_SHEET: sheet}, {})
    board, _ = board_from_schematic(net, Board(width=width, height=height))
    placed = []
    cols = max(2, int((width - 16) // 20))
    for idx, part in enumerate(board.parts):
        col, row = idx % cols, idx // cols
        px = round(14.0 + col * 19.0, 2)
        py = round(14.0 + row * 17.0, 2)
        placed.append(replace(part, x=min(width - 10.0, px), y=min(height - 10.0, py)))
    board = replace(board, parts=tuple(placed))
    routed = autoroute(board, seconds=1.0).board
    return Project(sheet, sections={"pcb": board_bytes(routed)})


def esp32_s3_pcb_example() -> Project:
    sheet = Schematic()
    usb = _p(sheet, "usb_c", (-256, -48))
    reg = _p(sheet, "ams1117_33", (-96, -48))
    esp = _p(sheet, "esp32_s3_wroom_1", (144, 0))
    r1 = _p(sheet, "resistor", (320, 48), "330 Ω")
    led = _p(sheet, "led", (416, 48), "Mavi LED")
    gnd = _p(sheet, "ground", (-256, 144))

    _w(sheet, usb, "VBUS1", reg, "3")
    _w(sheet, usb, "GND1", gnd, "1")
    _w(sheet, reg, "1", gnd, "1")
    _w(sheet, reg, "2", esp, "2")
    _w(sheet, esp, "1", gnd, "1")
    _w(sheet, esp, "40", gnd, "1")
    _w(sheet, esp, "41", gnd, "1")
    _w(sheet, esp, "3", reg, "2")
    _w(sheet, esp, "37", r1, "1")
    _w(sheet, r1, "2", led, "1")
    _w(sheet, led, "2", gnd, "1")
    return _pack_pcb_project(sheet, 88.0, 62.0)


def rp2040_pcb_example() -> Project:
    sheet = Schematic()
    usb = _p(sheet, "usb_c", (-256, -48))
    reg = _p(sheet, "ams1117_33", (-96, -48))
    mcu = _p(sheet, "rp2040", (128, 0))
    xtal = _p(sheet, "crystal", (-64, 96), "12 MHz")
    r1 = _p(sheet, "resistor", (304, 48), "330 Ω")
    led = _p(sheet, "led", (400, 48), "Yeşil LED")
    gnd = _p(sheet, "ground", (-256, 160))

    _w(sheet, usb, "VBUS1", reg, "3")
    _w(sheet, usb, "GND1", gnd, "1")
    _w(sheet, reg, "1", gnd, "1")
    _w(sheet, reg, "2", mcu, "1")
    _w(sheet, mcu, "57", gnd, "1")
    _w(sheet, mcu, "23", xtal, "1")
    _w(sheet, mcu, "24", xtal, "2")
    _w(sheet, mcu, "4", r1, "1")
    _w(sheet, r1, "2", led, "1")
    _w(sheet, led, "2", gnd, "1")
    return _pack_pcb_project(sheet, 84.0, 60.0)


def ne555_pcb_example() -> Project:
    return _pack_pcb_project(ne555_example(), 76.0, 54.0)


def power_pcb_example() -> Project:
    return _pack_pcb_project(power_supply_example(), 82.0, 56.0)


EXTRA_PCB_EXAMPLES = {
    "ESP32-S3 · USB-C ve AMS1117 kartı (PCB)": esp32_s3_pcb_example,
    "RP2040 · QFN-56 geliştirme kartı (PCB)": rp2040_pcb_example,
    "NE555 · Astable osilatör kartı (PCB)": ne555_pcb_example,
    "Güç Kaynağı · LM7805 + LM317 (PCB)": power_pcb_example,
}
