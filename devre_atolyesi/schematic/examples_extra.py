from .model import Endpoint, Note, Schematic, Wire


def _p(sheet, kind, pos, value=None, rotation=0):
    part = sheet.place(kind, pos)
    part.rotation = rotation
    if value is not None:
        part.value = value
    return part


def _w(sheet, s, sp, t, tp, corners=()):
    sheet.connect(Wire(Endpoint(s.ref, sp), Endpoint(t.ref, tp), corners))


def live_pot_meter_example() -> Schematic:
    sheet = Schematic()
    bat = _p(sheet, "battery", (-240, 0), "9 V", 90)
    sw = _p(sheet, "switch", (-128, -48), "ON")
    pot = _p(sheet, "potentiometer", (0, -48), "10 kΩ 50%")
    am = _p(sheet, "ammeter", (128, -16))
    r1 = _p(sheet, "resistor", (256, -16), "220 Ω")
    led = _p(sheet, "led", (368, 48), "Kırmızı LED", 90)
    vm = _p(sheet, "voltmeter", (208, 112), rotation=90)
    lp = _p(sheet, "logic_probe", (320, -96))
    gnd = _p(sheet, "ground", (-240, 144))

    _w(sheet, bat, "1", sw, "1")
    _w(sheet, sw, "2", pot, "1")
    _w(sheet, pot, "2", gnd, "1", ((48, 96), (-240, 96)))
    _w(sheet, pot, "3", am, "1")
    _w(sheet, am, "2", r1, "1")
    _w(sheet, r1, "2", led, "1")
    _w(sheet, sw, "2", lp, "1", ((304, -96),))
    _w(sheet, pot, "3", vm, "1", ((208, -16),))
    _w(sheet, vm, "2", gnd, "1", ((208, 160), (-240, 160)))
    _w(sheet, led, "2", gnd, "1", ((368, 160), (-240, 160)))
    _w(sheet, bat, "2", gnd, "1")
    sheet.notes["#N1"] = Note((-240, -136), "▶ Oynat'a basın: Anahtara ve potansiyometreye tıklayın, tele tıklayıp Prob'u açın.")
    return sheet


def ne555_example() -> Schematic:
    sheet = Schematic()
    vcc = _p(sheet, "battery", (-256, 0), "5 V", 90)
    ic = _p(sheet, "ne555", (0, 0))
    ra = _p(sheet, "resistor", (-144, -112), "1 kΩ", 90)
    rb = _p(sheet, "resistor", (-144, 0), "1 kΩ", 90)
    cap = _p(sheet, "capacitor", (-144, 112), "1 uF", 90)
    rl = _p(sheet, "resistor", (160, -16), "220 Ω")
    led = _p(sheet, "led", (272, 48), "Yeşil LED", 90)
    lp = _p(sheet, "logic_probe", (240, -96))
    vm = _p(sheet, "voltmeter", (176, 112), rotation=90)
    gnd = _p(sheet, "ground", (-256, 176))

    _w(sheet, vcc, "1", ic, "8")
    _w(sheet, vcc, "1", ic, "4")
    _w(sheet, vcc, "1", ra, "1")
    _w(sheet, ra, "2", ic, "7")
    _w(sheet, ic, "7", rb, "1")
    _w(sheet, rb, "2", ic, "6")
    _w(sheet, ic, "6", ic, "2")
    _w(sheet, ic, "2", cap, "1")
    _w(sheet, cap, "2", gnd, "1")
    _w(sheet, ic, "1", gnd, "1")
    _w(sheet, vcc, "2", gnd, "1")
    _w(sheet, ic, "3", rl, "1")
    _w(sheet, rl, "2", led, "1")
    _w(sheet, ic, "3", lp, "1", ((144, -96),))
    _w(sheet, ic, "3", vm, "1", ((176, -16),))
    _w(sheet, vm, "2", gnd, "1")
    _w(sheet, led, "2", gnd, "1")
    sheet.notes["#N1"] = Note((-256, -168), "NE555 Astable Osilatör · Canlı simülasyon ve Prob için hazır.")
    return sheet


def opamp_example() -> Schematic:
    sheet = Schematic()
    vin = _p(sheet, "sine_source", (-224, 16), "0 / 1 / 1000", 90)
    vp = _p(sheet, "battery", (-224, -128), "12 V", 90)
    op = _p(sheet, "opamp", (0, 0))
    rf = _p(sheet, "resistor", (0, 128), "10 kΩ")
    rg = _p(sheet, "resistor", (-112, 128), "10 kΩ")
    rl = _p(sheet, "resistor", (160, 48), "10 kΩ", 90)
    vm = _p(sheet, "voltmeter", (256, 48), rotation=90)
    gnd = _p(sheet, "ground", (-224, 192))

    _w(sheet, vin, "1", op, "IN+")
    _w(sheet, vp, "1", op, "V+")
    _w(sheet, op, "V-", gnd, "1")
    _w(sheet, vin, "2", gnd, "1")
    _w(sheet, vp, "2", gnd, "1")
    _w(sheet, op, "OUT", rf, "1")
    _w(sheet, rf, "2", op, "IN-")
    _w(sheet, op, "IN-", rg, "1")
    _w(sheet, rg, "2", gnd, "1")
    _w(sheet, op, "OUT", rl, "1")
    _w(sheet, rl, "2", gnd, "1")
    _w(sheet, op, "OUT", vm, "1")
    _w(sheet, vm, "2", gnd, "1")
    sheet.notes["#N1"] = Note((-224, -192), "Evirmeyen Op-Amp Yükselteç (Kazanç = 2x · +6 dB). AC / Bode veya Canlı simülasyon ile deneyin.")
    return sheet


def power_supply_example() -> Schematic:
    sheet = Schematic()
    vin = _p(sheet, "battery", (-256, 0), "12 V", 90)
    u1 = _p(sheet, "lm7805", (-64, -64))
    u2 = _p(sheet, "lm317", (-64, 96))
    ra = _p(sheet, "resistor", (96, 128), "240 Ω", 90)
    rb = _p(sheet, "resistor", (96, 224), "480 Ω", 90)
    r5 = _p(sheet, "resistor", (160, -64), "1 kΩ", 90)
    r3 = _p(sheet, "resistor", (208, 96), "1 kΩ", 90)
    vm5 = _p(sheet, "voltmeter", (256, -64), rotation=90)
    am = _p(sheet, "ammeter", (48, -112))
    gnd = _p(sheet, "ground", (-256, 240))

    _w(sheet, vin, "1", u1, "1")
    _w(sheet, vin, "1", u2, "3")
    _w(sheet, vin, "2", gnd, "1")
    _w(sheet, u1, "2", gnd, "1")
    _w(sheet, u1, "3", am, "1")
    _w(sheet, am, "2", r5, "1")
    _w(sheet, r5, "2", gnd, "1")
    _w(sheet, am, "2", vm5, "1")
    _w(sheet, vm5, "2", gnd, "1")
    _w(sheet, u2, "2", ra, "1")
    _w(sheet, ra, "2", u2, "1")
    _w(sheet, u2, "1", rb, "1")
    _w(sheet, rb, "2", gnd, "1")
    _w(sheet, u2, "2", r3, "1")
    _w(sheet, r3, "2", gnd, "1")
    sheet.notes["#N1"] = Note((-256, -144), "Çift Çıkışlı Güç Kaynağı: LM7805 (5,0 V) + LM317 (3,75 V)")
    return sheet
