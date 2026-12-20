from dataclasses import replace

from ..project import Project
from ..schematic.demo import connect, place, pwm_example
from ..schematic.model import Endpoint, Note, Schematic, Wire
from ..schematic.network import build_network
from ..schematic.package_demo import hc00_example
from .connectivity import board_from_schematic
from .footprint_library import footprints_bytes
from .model import (
    CopperPour, Footprint, Keepout, ManufacturingRules, MechanicalHole, NetRule, PadRef, PadSpec, SilkText,
    Track, Via, board_bytes, pad_position,
)


def _smd_0603(name="0603 (1608)"):
    pads = tuple(PadSpec(str(i), x, 0., .65, 0., ("F.Cu",), "rect", .65, .9) for i, x in ((1, -.725), (2, .725)))
    return Footprint(name, pads, 1.6, .8, .55)


def uno_pcb_example():
    project = Project(pwm_example())
    network = build_network(project.pages(), {})
    board, missing = board_from_schematic(network)
    if missing:
        raise ValueError("Uno örneğinin kılıf eşlemesi eksik.")
    layout = {"A1": (37., 32.5), "R1": (37., 62.), "D1": (46., 62.), "SW1": (60., 62.)}
    parts = {part.ref: replace(part, x=layout[part.ref][0], y=layout[part.ref][1]) for part in board.parts}
    net_of = {pad: net.name for net in board.nets for pad in net.pads}

    def connection(ref, number):
        part = parts[ref]
        pad = next(item for item in part.footprint.pads if item.number == number)
        return pad_position(part, pad)

    def route(layer, contacts, corners=()):
        first, last = contacts
        name = net_of[PadRef(parts[first[0]].id, first[1])]
        return Track(name, layer, .35, (connection(*first), *corners, connection(*last)))

    routes = (
        route("F.Cu", (("A1", "24"), ("R1", "1")), ((35.48, 59.),)),
        route("F.Cu", (("R1", "2"), ("D1", "1"))),
        route("F.Cu", (("A1", "17"), ("SW1", "1")), ((54.78, 59.3),)),
        route("B.Cu", (("D1", "2"), ("SW1", "2")), ((47.27, 60.), (62.54, 60.))),
        route("B.Cu", (("SW1", "2"), ("A1", "6")), ((66., 62.), (66., 10.), (37., 10.))),
    )
    project.sections["pcb"] = board_bytes(replace(board, width=100., height=65., parts=tuple(parts.values()), tracks=routes))
    return project


def hc00_pcb_example(*, routed=True):
    project = hc00_example()
    network = build_network(project.pages(), {})
    board, missing = board_from_schematic(network)
    if missing:
        raise ValueError("74HC00 örneğinin kılıf eşlemesi eksik.")
    layout = {
        "U1": (26., 22.), "R1": (13., 14.), "R2": (34., 34.), "SW1": (12., 21.),
        "D1": (44., 34.), "C1": (39., 14.38), "J1": (52., 12.),
    }
    parts = {part.ref: replace(part, x=layout[part.ref][0], y=layout[part.ref][1]) for part in board.parts}
    net_of = {pad: net.name for net in board.nets for pad in net.pads}

    def position(contact):
        ref, number = contact
        part = parts[ref]
        pad = next(pad for pad in part.footprint.pads if pad.number == number)
        return pad_position(part, pad)

    def route(first, last, *corners, layer="F.Cu"):
        name = net_of[PadRef(parts[first[0]].id, first[1])]
        return Track(name, layer, .4, (position(first), *corners, position(last)))

    routes = (
        route(("R1", "2"), ("U1", "1")),
        route(("R1", "2"), ("SW1", "2"), (16.81, 18.), (14.54, 18.)),
        route(("U1", "1"), ("U1", "2")),
        route(("U1", "3"), ("U1", "4")),
        route(("R1", "1"), ("U1", "14"), (9.19, 8.), (29.81, 8.)),
        route(("U1", "14"), ("C1", "1")),
        route(("C1", "1"), ("J1", "1"), (36.5, 10.), (50.73, 10.)),
        route(("U1", "5"), ("U1", "14"), (26., 24.54), (26., 14.38), layer="B.Cu"),
        route(("U1", "6"), ("R2", "1"), (20., 27.08), (20., 34.)),
        route(("R2", "2"), ("D1", "1")),
    )
    outline = ((0., 0.), (60., 0.), (64., 4.), (64., 44.), (0., 44.))
    board = replace(board, width=64., height=44., parts=tuple(parts.values()), tracks=routes if routed else (),
                    outline=outline, holes=(MechanicalHole(4.5, 4.5, 3.2), MechanicalHole(59., 39.5, 3.2)),
                    pours=(CopperPour("GND", "B.Cu", outline),), silk=(SilkText("74HC00", 46., 22., 1.6),),
                    net_rules=(NetRule("5V", .35, .25),))
    project.sections["pcb"] = board_bytes(board)
    return project


def sensor_pcb_example(*, four_layers=False):
    sheet = Schematic()
    header = place(sheet, "header_1x3", (-288, 0), "3V3 / OUT / GND")
    header.mirror_x = True
    resistor = place(sheet, "resistor", (0, -96), "10 kΩ", 90)
    sensor = place(sheet, "resistor", (0, 64), "NTC 10 kΩ", 90)
    capacitor = place(sheet, "capacitor", (160, 64), "100 nF", 90)
    ground = place(sheet, "ground", (0, 224))
    power = place(sheet, "vcc", (0, -224), "3V3")
    output = place(sheet, "net_label", (288, 0), "TEMP_OUT")

    def pin_of(part, number="1"):
        return Endpoint(part.ref, number)

    def junction(ref, point):
        sheet.junctions[ref] = point
        return Endpoint(ref, "")

    def link(start, end, *corners):
        sheet.connect(Wire(start, end, corners))

    high = junction("#J1", (0, -160))
    signal = junction("#J2", (0, 0))
    filter_input = junction("#J3", (160, 0))
    common = junction("#J4", (0, 160))
    link(pin_of(header), high, (-144, -16), (-144, -160))
    link(pin_of(power), high)
    link(high, pin_of(resistor))
    link(pin_of(resistor, "2"), signal)
    link(pin_of(header, "2"), signal)
    link(signal, pin_of(sensor))
    link(signal, filter_input)
    link(filter_input, pin_of(capacitor))
    link(filter_input, pin_of(output))
    link(pin_of(header, "3"), common, (-144, 16), (-144, 160))
    link(pin_of(sensor, "2"), common)
    link(pin_of(capacitor, "2"), common, (160, 160))
    link(common, pin_of(ground))
    project = Project(sheet)
    key = "custom_06030000000000000000000000000000"
    library = {key: _smd_0603()}
    project.sections["pcb_footprints"] = footprints_bytes(library)
    for part in (resistor, sensor, capacitor):
        project.footprints[part.uid] = key, {"1": "1", "2": "2"}
    board, missing = board_from_schematic(build_network(project.pages(), {}), assignments=project.footprints,
                                          custom_footprints=library)
    if missing:
        raise ValueError("Sensör kartının kılıf eşlemesi eksik.")
    placements = {"J1": (5., 8.), "R1": (10., 7.), "R2": (10., 12.), "C1": (15., 12.)}
    parts = {part.ref: replace(part, x=placements[part.ref][0], y=placements[part.ref][1]) for part in board.parts}

    def pin(ref, number):
        part = parts[ref]
        return pad_position(part, next(pad for pad in part.footprint.pads if pad.number == number))

    tracks = (
        Track("3V3", "F.Cu", .25, (pin("J1", "1"), (2.46, 4.), (9.275, 4.), pin("R1", "1"))),
        Track("TEMP_OUT", "F.Cu", .25, (pin("J1", "2"), (5., 9.5), (10.725, 9.5), pin("R1", "2"))),
        Track("TEMP_OUT", "F.Cu", .25, (pin("R2", "1"), (9.275, 9.5), (14.275, 9.5), pin("C1", "1"))),
        Track("GND", "F.Cu", .25, (pin("R2", "2"), (10.725, 14.))),
        Track("GND", "F.Cu", .25, (pin("C1", "2"), (15.725, 14.))),
    )
    outline = ((0., 0.), (23., 0.), (23., 19.), (0., 19.))
    ground_pour = CopperPour("GND", "B.Cu", outline, thermal_gap=.25, spoke_width=.3)
    board = replace(board, width=23., height=19., parts=tuple(parts.values()), tracks=tracks,
                    vias=(Via("GND", 10.725, 14.), Via("GND", 15.725, 14.)), pours=(ground_pour,),
                    silk=(SilkText("NTC", 18., 7., 1.2),))
    if four_layers:
        power_via = Via("3V3", 9.275, 5.5)
        board = replace(board, layer_count=4, outline=outline,
                        tracks=(Track("3V3", "F.Cu", .25, (pin("R1", "1"), (power_via.x, power_via.y))), *tracks[1:]),
                        vias=(*board.vias, power_via),
                        pours=(replace(ground_pour, layer="In1.Cu"), CopperPour("3V3", "In2.Cu", outline)),
                        holes=(MechanicalHole(19., 14.5, 2.4, 3.5),))
    project.sections["pcb"] = board_bytes(board)
    return project


def dense_pcb_example():
    sheet = Schematic()
    register = place(sheet, "74hc595", (0, -112))
    register.part_number = "SN74HC595DWR"
    header = place(sheet, "header_1x5", (560, -96), "5V / SER / RCLK / SRCLK / GND")
    capacitor = place(sheet, "capacitor", (352, 96), "100 nF", 90)

    def label(part, pin, name):
        x, y = sheet.position_of(Endpoint(part.ref, pin))
        side = -1 if x < part.position[0] else 1
        marker = place(sheet, "net_label", (x + 96 * side, y), name, 0 if side > 0 else 180)
        connect(sheet, part, pin, marker, "1")

    supply = place(sheet, "power_flag", (160, 96))
    ground = place(sheet, "ground", (704, 96))
    label(supply, "1", "5V")
    label(ground, "1", "GND")
    for pin, name in (("1", "5V"), ("2", "SER"), ("3", "RCLK"), ("4", "SRCLK"), ("5", "GND")):
        label(header, pin, name)
    for pin, name in (("8", "GND"), ("10", "5V"), ("11", "SRCLK"), ("12", "RCLK"),
                      ("13", "GND"), ("14", "SER"), ("16", "5V")):
        label(register, pin, name)
    sheet.no_connect.add(Endpoint(register.ref, "9"))
    connect(sheet, capacitor, "1", supply, "1", ((352, 48), (160, 48)))
    connect(sheet, capacitor, "2", ground, "1", ((352, 176), (704, 176)))

    resistors, leds = [], []
    for index, (pin, output) in enumerate(zip(("1", "2", "3", "4", "5", "6", "7", "15"), "BCDEFGHA")):
        x, y = -224 + (index // 4) * 640, 288 + (index % 4) * 96
        resistor = place(sheet, "resistor", (x, y), "1 kΩ")
        led = place(sheet, "led", (x + 160, y), "Kırmızı")
        label(register, pin, f"Q{output}")
        label(resistor, "1", f"Q{output}")
        label(led, "2", "GND")
        connect(sheet, resistor, "2", led, "1")
        resistors.append(resistor)
        leds.append(led)
    sheet.notes["#N1"] = Note((-256, 208), "74HC595 ile sekiz LED çıkışı. J1 üzerinden besleme ve üç seri kontrol sinyali.")

    project = Project(sheet, variants=["LED'siz montaj"])
    for resistor, led in zip(resistors, leds):
        for part in (resistor, led):
            part.options = replace(part.options, exclusions=("LED'siz montaj",))
    chip_key = "custom_74c59500000000000000000000000000"
    passive_key = "custom_06030000000000000000000000000000"
    led_key = "custom_06030000000000000000000000000001"
    # TI DW0016A land pattern, 1.27 mm pitch, with 9.30 mm between pad row centers.
    pads = tuple(
        PadSpec(str(number), x, (index - 3.5) * 1.27, .6, 0., ("F.Cu",), "rect", 2., .6)
        for x, row in ((-4.65, range(1, 9)), (4.65, range(16, 8, -1)))
        for index, number in enumerate(row)
    )
    library = {chip_key: Footprint("SOIC-16W (DW0016A)", pads, 7.5, 10.3, 2.65),
               passive_key: _smd_0603(), led_key: _smd_0603("LED 0603 (1608)")}
    project.sections["pcb_footprints"] = footprints_bytes(library)
    project.footprints[register.uid] = chip_key, {pad.number: pad.number for pad in pads}
    for parts, key in (((capacitor, *resistors), passive_key), (leds, led_key)):
        for part in parts:
            project.footprints[part.uid] = key, {"1": "1", "2": "2"}
    board, missing = board_from_schematic(build_network(project.pages(), {}), assignments=project.footprints,
                                          custom_footprints=library)
    if missing:
        raise ValueError("74HC595 SMD örneğinin kılıf eşlemesi eksik.")

    placements = {register.ref: (17., 14., 0), header.ref: (27., 17.5, 90), capacitor.ref: (26., 6., 0)}
    for index, (resistor, led) in enumerate(zip(resistors, leds)):
        if index < 7:
            y = 6. + 2.6 * index
            placements[resistor.ref] = 8.5, y, 180
            placements[led.ref] = 5., y, 180
        else:
            placements[resistor.ref] = 28., 9., 0
            placements[led.ref] = 32., 9., 0
    parts = tuple(replace(part, x=placements[part.ref][0], y=placements[part.ref][1], rotation=placements[part.ref][2])
                  for part in board.parts)
    by_ref = {part.ref: part for part in parts}
    ground_contacts = tuple((led.ref, "2", 3. if index < 7 else 34., placements[led.ref][1])
                            for index, led in enumerate(leds))
    ground_contacts += ((capacitor.ref, "2", 26.725, 4.5),
                        (register.ref, "8", 14.4, 18.445), (register.ref, "13", 19.6, 13.365))
    tracks, vias = [], []
    for ref, number, x, y in ground_contacts:
        part = by_ref[ref]
        pad = next(pad for pad in part.footprint.pads if pad.number == number)
        tracks.append(Track("GND", "F.Cu", .3, (pad_position(part, pad), (x, y))))
        vias.append(Via("GND", x, y))
    outline = ((0., 0.), (32., 0.), (36., 4.), (36., 28.), (0., 28.))
    board = replace(
        board, width=36., height=28., parts=parts, outline=outline, tracks=tuple(tracks), vias=tuple(vias),
        holes=(MechanicalHole(3., 3., 3.2), MechanicalHole(33., 25., 3.2)),
        pours=(CopperPour("GND", "B.Cu", outline, thermal_gap=.25, spoke_width=.3),),
        keepouts=(Keepout(((23., 24.), (29., 24.), (29., 27.), (23., 27.))),),
        net_rules=(NetRule("5V", .35, .23), NetRule("GND", .25, .2)),
        route_priorities=("SRCLK", "SER", "RCLK", "5V", "GND"),
        manufacturing=ManufacturingRules(.2, .2, .3, .15, .25),
        silk=(SilkText("74HC595", 12., 3., 1.3),),
    )
    project.sections["pcb"] = board_bytes(board)
    return project
