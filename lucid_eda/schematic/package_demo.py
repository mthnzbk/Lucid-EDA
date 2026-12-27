from uuid import uuid4

from ..project import Project
from .model import Component, Endpoint, Note, PartOptions, Schematic, Wire
from .packages import HC00_GATE_PINS, HC00_UNITS


def hc00_example() -> Project:
    package = uuid4().hex
    logic, output = Schematic(), Schematic()

    def unit(sheet, letter, position):
        ref = f"U1{letter}"
        sheet.components[ref] = Component(
            ref, HC00_UNITS[letter], "74HC00", position,
            options=PartOptions(package=package, package_ref="U1", unit=letter),
        )
        return ref

    def part(sheet, kind, position, value=None, rotation=0):
        component = sheet.place(kind, position, logic.components if sheet is output else ())
        if value is not None:
            component.value = value
        component.rotation = rotation
        return component.ref

    def join(sheet, start, end, *corners):
        sheet.connect(Wire(Endpoint(*start), Endpoint(*end), corners))

    def junction(sheet, key, point):
        sheet.junctions[key] = point
        return key, ""

    first = unit(logic, "A", (0, 0))
    pullup = part(logic, "resistor", (-144, -64), "10 kΩ")
    button = part(logic, "button", (-144, 64))
    supply = part(logic, "vcc", (-192, -128), "5V")
    ground = part(logic, "ground", (-192, 128))
    signal = part(logic, "net_label", (144, 0), "NAND_A_OUT")
    upper = junction(logic, "#J1", (-96, -16))
    lower = junction(logic, "#J2", (-96, 16))
    join(logic, (supply, "1"), (pullup, "1"))
    join(logic, (pullup, "2"), upper)
    join(logic, upper, (first, "1"))
    join(logic, upper, lower)
    join(logic, lower, (first, "2"))
    join(logic, lower, (button, "2"))
    join(logic, (button, "1"), (ground, "1"))
    join(logic, (first, "3"), (signal, "1"))
    logic.notes["#N1"] = Note((-208, -192), "U1A buton girişini tersler. NAND_A_OUT hattı ikinci sayfaya gider.")

    second = unit(output, "B", (0, -128))
    power = unit(output, "E", (16, 128))
    signal = part(output, "net_label", (-144, -144), "NAND_A_OUT", 180)
    logic_high = part(output, "vcc", (-112, -64), "5V", 180)
    resistor = part(output, "resistor", (144, -128), "1 kΩ")
    led = part(output, "led", (288, -128))
    led_ground = part(output, "ground", (384, -64))
    join(output, (signal, "1"), (second, "4"))
    join(output, (logic_high, "1"), (second, "5"), (-112, -112))
    join(output, (second, "6"), (resistor, "1"))
    join(output, (resistor, "2"), (led, "1"))
    join(output, (led, "2"), (led_ground, "1"))

    supply = part(output, "vcc", (-144, 48), "5V")
    power_in = part(output, "connector", (-352, 128), "5 V giriş")
    output.components[power_in].mirror_x = True
    flag = part(output, "power_flag", (-256, 72))
    decoupling = part(output, "capacitor", (-192, 176), "100 nF", 90)
    ground = part(output, "ground", (-80, 304))
    high_tap = junction(output, "#J3", (-192, 112))
    rail = junction(output, "#J4", (-144, 112))
    low_tap = junction(output, "#J5", (-192, 240))
    return_node = junction(output, "#J6", (-80, 240))
    input_tap = junction(output, "#J11", (-256, 112))
    join(output, (power_in, "1"), input_tap)
    join(output, (flag, "1"), input_tap)
    join(output, input_tap, high_tap)
    join(output, (decoupling, "1"), high_tap)
    join(output, high_tap, rail)
    join(output, rail, (supply, "1"))
    join(output, rail, (power, "14"))
    join(output, (power_in, "2"), low_tap, (-272, 144), (-272, 240))
    join(output, (decoupling, "2"), low_tap)
    join(output, low_tap, return_node)
    join(output, return_node, (ground, "1"))
    join(output, return_node, (power, "7"), (-80, 144))

    for i, letter in enumerate(("C", "D")):
        y = 64 + i * 160
        unused = unit(output, letter, (256, y))
        first, second, out = HC00_GATE_PINS[letter]
        upper = junction(output, f"#J{7 + 2 * i}", (160, y - 16))
        lower = junction(output, f"#J{8 + 2 * i}", (160, y + 16))
        ground = part(output, "ground", (160, y + 80))
        join(output, (unused, first), upper)
        join(output, upper, lower)
        join(output, lower, (unused, second))
        join(output, lower, (ground, "1"))
        output.no_connect.add(Endpoint(unused, out))

    output.notes["#N2"] = Note((-320, -224), "U1A–U1E tek 74HC00 paketi. C ve D girişleri GND'ye bağlıdır.")
    return Project(logic, sheets={"Besleme ve çıkış": output})
