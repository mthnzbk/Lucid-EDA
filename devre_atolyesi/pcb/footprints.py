from .extra_footprints import EXTRA_DEFAULTS, EXTRA_FOOTPRINTS
from .model import Footprint, PadSpec
from .smd_footprints import SMD_FOOTPRINTS
from .stm32_footprints import STM32_FOOTPRINTS
from ..schematic.catalog import MCU_FOOTPRINT_DEFAULTS
from ..schematic.packages import HC00_UNIT_KINDS


def two_pads(name, pitch, width, height, body_height, diameter=1.7, drill=.8):
    return Footprint(name, (PadSpec("1", -pitch / 2, 0., diameter, drill), PadSpec("2", pitch / 2, 0., diameter, drill)),
                     width, height, body_height)


def header(rows, columns, pitch=2.54):
    pads = tuple(PadSpec(str(column * rows + row + 1), (column - (columns - 1) / 2) * pitch,
                         (row - (rows - 1) / 2) * pitch, 1.7, 1.)
                 for column in range(columns) for row in range(rows))
    return Footprint(f"Pin başlığı {rows}×{columns} · {pitch:g} mm", pads, columns * pitch, rows * pitch, 4.)


def dip(count, pitch):
    half = count // 2
    pads = tuple(PadSpec(str(number), side * pitch / 2, (offset - (half - 1) / 2) * 2.54, 1.7, .85)
                 for side, numbers in ((-1, range(1, half + 1)), (1, range(count, half, -1)))
                 for offset, number in enumerate(numbers))
    return Footprint(f"PDIP-{count} · {pitch:g} mm", pads, pitch - 1.2, half * 2.54 + 1, 3.4)


def screw_terminal(count):
    pads = tuple(PadSpec(str(index + 1), (index - (count - 1) / 2) * 5.08, 0., 2.6, 1.3)
                 for index in range(count))
    return Footprint(f"Vidalı klemens · {count} uç, 5,08 mm", pads, count * 5.08, 8., 9.)


def uno_header():
    # Uno R3 header offsets in KiCad's Arduino_UNO_R3 module coordinate system.
    rows = ((1, 14, 0., 2.54, 0.), (15, 22, 35.56, -2.54, 48.26), (23, 32, 13.72, -2.54, 48.26))
    pads = tuple(PadSpec(str(number), round(first_x + (number - first) * step - 12.7, 3), y - 24.13, 1.6, 1.)
                 for first, last, first_x, step, y in rows for number in range(first, last + 1))
    return Footprint("Arduino Uno R3 · başlıklar", pads, 66., 53.4, 10.)


UNO_PINS = (
    "", "IOREF", "RESET", "3V3", "5V", "GND_POWER_1", "GND_POWER_2", "VIN",
    *(f"A{i}" for i in range(6)), *(f"D{i}" for i in range(14)), "GND_DIGITAL", "AREF", "SDA", "SCL",
)

FOOTPRINTS = {
    "r_axial_762": two_pads("Direnç aksiyel · 7,62 mm", 7.62, 6.3, 2.8, 2.8),
    "r_axial_1016": two_pads("Direnç aksiyel · 10,16 mm", 10.16, 8.4, 3.6, 3.6),
    "diode_do35_762": two_pads("DO-35 · 7,62 mm", 7.62, 4.4, 2.2, 2.2),
    "led_5mm": two_pads("LED Ø5 mm · 2,54 mm", 2.54, 5., 5., 7.5),
    "capacitor_5mm": two_pads("Kondansatör · 5 mm adım", 5., 6., 3., 5.),
    "capacitor_radial_25": two_pads("Radyal kondansatör Ø5 mm · 2,5 mm", 2.5, 5., 5., 8.),
    "switch_2pin_508": two_pads("Anahtar · iki uç, 5,08 mm", 5.08, 6., 3., 4., 1.9, 1.),
    "arduino_uno_r3": uno_header(),
    **{f"hdr_{rows}x{count}": header(rows, count)
       for rows, count in ((1, 2), (1, 3), (1, 4), (1, 5), (1, 6), (1, 8), (1, 16), (2, 3), (2, 4), (2, 5), (2, 20))},
    **{f"terminal_{count}": screw_terminal(count) for count in (2, 3, 4, 6)},
    **{f"dip{count}": dip(count, 15.24 if count == 40 else 7.62) for count in (4, 8, 14, 16, 18, 20, 28, 40)},
    **SMD_FOOTPRINTS,
    **EXTRA_FOOTPRINTS,
    **STM32_FOOTPRINTS,
}

DEFAULTS = {
    "uno": "arduino_uno_r3", "resistor": "r_axial_762", "capacitor": "capacitor_5mm", "electrolytic": "capacitor_radial_25",
    "diode": "diode_do35_762", "zener": "diode_do35_762", "led": "led_5mm", "switch": "switch_2pin_508",
    "button": "switch_2pin_508", "connector": "hdr_1x2", "raspberry_pi_40": "hdr_2x20",
    "opamp_a": "dip8", "opamp_b": "dip8", "test_point": "hdr_1x2",
    "lm7805": "to220_3", "lm7809": "to220_3", "lm7812": "to220_3", "lm317": "to220_3",
    "ams1117_33": "sot223", "ams1117_50": "sot223", "ds18b20": "to92_3",
    "ws2812b": "ws2812b_5050", "usb_c": "usb_c_11", "usb_micro": "usb_micro_6",
    "switch_spdt": "switch_spdt_254", "ina219": "hdr_1x6", "bme280": "hdr_1x6", "acs712": "hdr_1x5",
    **{kind: "dip14" for kind in HC00_UNIT_KINDS},
    **MCU_FOOTPRINT_DEFAULTS,
    **EXTRA_DEFAULTS,
}


def default_footprint(kind, symbol):
    name = DEFAULTS.get(kind)
    if kind.startswith("header_"):
        name = "hdr_" + kind.removeprefix("header_")
    elif kind.startswith("terminal_"):
        name = kind
    elif name is None:
        marker = symbol.name.partition("DIP-")[2].rstrip(")")
        if marker.isdecimal():
            name = "dip" + marker
    if name not in FOOTPRINTS:
        return None
    if name == "arduino_uno_r3":
        return name, {pin: str(i) for i, pin in enumerate(UNO_PINS, 1) if pin}
    fp = FOOTPRINTS[name]
    pad_numbers = {pad.number for pad in fp.pads}
    if all(pin.key in pad_numbers for pin in symbol.pins):
        return name, {pin.key: pin.key for pin in symbol.pins}
    if len(symbol.pins) == len(fp.pads):
        return name, {pin.key: pad.number for pin, pad in zip(symbol.pins, fp.pads)}
    return name, {pin.key: pin.key for pin in symbol.pins}
