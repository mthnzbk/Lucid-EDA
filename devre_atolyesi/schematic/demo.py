from .examples_extra import live_pot_meter_example, ne555_example, opamp_example, power_supply_example
from .model import Endpoint, Note, Schematic, Wire


def connect(sheet, source, start, target, end, corners=()):
    sheet.connect(Wire(Endpoint(source.ref, start), Endpoint(target.ref, end), corners))


def place(sheet, kind, position, value=None, rotation=0):
    part = sheet.place(kind, position)
    part.rotation = rotation
    if value is not None:
        part.value = value
    return part


def pwm_example() -> Schematic:
    schematic = Schematic()
    uno = schematic.place("uno", (-144, 0))
    resistor = schematic.place("resistor", (96, -16))
    led = schematic.place("led", (256, -16))
    button = schematic.place("button", (96, 96))
    led_ground = schematic.place("ground", (352, 48))
    button_ground = schematic.place("ground", (192, 160))
    uno_ground = schematic.place("ground", (-304, -16))
    connections = [
        (uno, "D9", resistor, "1"),
        (resistor, "2", led, "1"),
        (led, "2", led_ground, "1"),
        (uno, "D2", button, "1"),
        (button, "2", button_ground, "1"),
        (uno, "GND_POWER_1", uno_ground, "1"),
    ]
    for source, start, target, end in connections:
        connect(schematic, source, start, target, end)
    used = {"D9", "D2", "GND_POWER_1"}
    schematic.no_connect.update(Endpoint(uno.ref, pin.key) for pin in schematic.symbol("uno").pins if pin.key not in used)
    return schematic


def rc_example():
    sheet = Schematic()
    pulse = place(sheet, "pulse_source", (-192, 0), "0 / 5 / 1", 90)
    resistor = place(sheet, "resistor", (-48, -48), "1 kΩ")
    capacitor = place(sheet, "capacitor", (80, 0), "1 µF", 90)
    out = place(sheet, "net_label", (192, -96), "RC_OUT")
    ground = place(sheet, "ground", (-192, 96))
    connect(sheet, pulse, "1", resistor, "1")
    connect(sheet, resistor, "2", capacitor, "1")
    connect(sheet, capacitor, "1", out, "1", ((80, -80),))
    connect(sheet, capacitor, "2", pulse, "2", ((80, 64), (-192, 64)))
    connect(sheet, pulse, "2", ground, "1")
    sheet.notes["#N1"] = Note((-104, -123), "RC zaman sabiti 1 ms. Kaynak 1 ms sonra 5 V’a geçer.")
    return sheet


def relay_example():
    sheet = Schematic()
    pulse = place(sheet, "pulse_source", (-240, 144), "0 / 5 / 2 / 4", 90)
    base = place(sheet, "resistor", (-128, 128), "2.2 kΩ")
    transistor = place(sheet, "npn", (32, 128), "2N2222")
    coil = place(sheet, "inductor", (64, -48), "100 mH", 90)
    resistance = place(sheet, "resistor", (176, -96), "400 Ω")
    flyback = place(sheet, "diode", (208, 16), "1N4148", 270)
    supply = place(sheet, "battery", (352, -16), "12 V", 90)
    ground = place(sheet, "ground", (64, 240))
    sheet.junctions["#J1"] = (272, -96)
    rail = Endpoint("#J1", "")
    sheet.connect(Wire(Endpoint(resistance.ref, "2"), rail))
    sheet.connect(Wire(rail, Endpoint(supply.ref, "1"), ((352, -96),)))
    sheet.connect(Wire(Endpoint(flyback.ref, "2"), rail, ((272, -32),)))
    connect(sheet, pulse, "1", base, "1", ((-240, 128),))
    connect(sheet, base, "2", transistor, "B")
    connect(sheet, coil, "1", resistance, "1")
    connect(sheet, coil, "2", transistor, "C")
    connect(sheet, transistor, "C", flyback, "1", ((208, 96),))
    connect(sheet, transistor, "E", ground, "1")
    connect(sheet, pulse, "2", transistor, "E", ((64, 192),))
    connect(sheet, supply, "2", transistor, "E", ((352, 160),))
    sheet.notes["#N1"] = Note((58, -148), "Röle bobininin eşdeğeri 100 mH ve 400 Ω. D1 koruma diyodu.")
    return sheet


def rectifier_example():
    sheet = Schematic()
    source = place(sheet, "sine_source", (-192, 0), "0 / 5 / 100", 90)
    diode = place(sheet, "diode", (-36, -48))
    resistor = place(sheet, "resistor", (96, 0), "1 kΩ", 90)
    ground = place(sheet, "ground", (-192, 96))
    connect(sheet, source, "1", diode, "1")
    connect(sheet, diode, "2", resistor, "1")
    connect(sheet, resistor, "2", source, "2")
    connect(sheet, source, "2", ground, "1")
    sheet.notes["#N1"] = Note((-109, -122), "Yarım dalga doğrultucu. R1.1 ve D1 akımını karşılaştırın.")
    return sheet


def segment_example():
    sheet = Schematic()
    source = place(sheet, "pulse_source", (-240, 96), "0 / 5 / 2", 90)
    first = place(sheet, "resistor", (-104, -64), "1 kΩ")
    second = place(sheet, "resistor", (-104, -16), "1 kΩ")
    display = place(sheet, "sevenseg_1_cathode", (128, 0))
    ground = place(sheet, "ground", (304, 112))
    connect(sheet, source, "1", first, "1", ((-240, -64),))
    connect(sheet, source, "1", second, "1", ((-192, 48), (-192, -16)))
    connect(sheet, first, "2", display, "B")
    connect(sheet, second, "2", display, "C")
    connect(sheet, display, "DIG1", ground, "1", ((304, -64),))
    connect(sheet, source, "2", ground, "1", ((-240, 128), (304, 128)))
    sheet.no_connect.update(Endpoint(display.ref, pin) for pin in ("A", "D", "E", "F", "G", "DP"))
    sheet.notes["#N1"] = Note((-206, -125), "B ve C segmentleri 2 ms sonra yanar. Simülasyonda Ekranlar sekmesine bakın.")
    return sheet


def serial_screen(kind, protocol, transfers, clock, data, high):
    sheet = Schematic()
    screen = place(sheet, kind, (240, 0))
    for channel, pin in (("CLK", clock), ("DATA", data)):
        x, y = sheet.position_of(Endpoint(screen.ref, pin))
        # Keep the labelled source boxes apart when the screen inputs are adjacent.
        source_y = 48 if channel == "CLK" else 144
        source = place(sheet, "pulse_source", (-144, source_y), f"{protocol} {channel} / 0.03 / {high} / {transfers}", 180)
        ground = place(sheet, "ground", (-240, source_y + 48))
        connect(sheet, source, "2", ground, "1")
        bend_x = 0 if channel == "CLK" else 48
        connect(sheet, source, "1", screen, pin, ((bend_x, source_y), (bend_x, y)))
    supply = place(sheet, "battery", (-144, -112), f"{high} V", 180)
    ground = place(sheet, "ground", (-240, -64))
    connect(sheet, supply, "2", ground, "1")
    connect(sheet, supply, "1", screen, "VCC", ((32, -112),))
    return_ground = place(sheet, "ground", (-32, 16))
    connect(sheet, return_ground, "1", screen, "GND")
    sheet.notes["#N1"] = Note((-160, -184), "Şema → Temel devre simülasyonu → Çalıştır → Ekranlar")
    return sheet


def wired_oled_example():
    transfers = "78 00 AF | 78 40 3E 41 41 3E 00 7F 08 14 22 41"
    return serial_screen("oled_ssd1306", "I2C", transfers, "SCL", "SDA", 3.3)


def wired_clock_example():
    return serial_screen("tm1637", "TM1637", "40 | C0 06 DB 4F 66 | 8F", "CLK", "DIO", 5)


def wired_character_example():
    transfers = "4E 34 30 24 20 04 00 C4 C0 45 41 C5 C1 45 41 35 31 45 41 45 41"
    return serial_screen("lcd_20x4_i2c", "I2C", transfers, "SCL", "SDA", 5)


def register_display_example(firmware=False, button_pwm=False):
    sheet = Schematic()
    register = place(sheet, "74hc595", (-128, 0))
    display = place(sheet, "sevenseg_1_cathode", (640, 0))

    def label(part, pin, name, side):
        x, y = sheet.position_of(Endpoint(part.ref, pin))
        marker = place(sheet, "net_label", (x + side * 96, y), name, 0 if side > 0 else 180)
        connect(sheet, part, pin, marker, "1")

    def grounded(part, pin, distance):
        x, y = sheet.position_of(Endpoint(part.ref, pin))
        ground = place(sheet, "ground", (x + distance, y + 32))
        connect(sheet, part, pin, ground, "1")

    for index, (segment, pin) in enumerate(zip("ABCDEFG", ("15", "1", "2", "3", "4", "5", "6"))):
        label(register, pin, f"SEG_{segment}", 1 if pin == "15" else -1)
        x, y = sheet.position_of(Endpoint(display.ref, segment))
        resistor_y = (index - 3) * 80 - 16
        resistor = place(sheet, "resistor", (352, resistor_y), "1 kΩ")
        label(resistor, "1", f"SEG_{segment}", -1)
        bend = x - 80 + abs(index - 3) * 16
        connect(sheet, resistor, "2", display, segment, ((bend, resistor_y), (bend, y)))

    grounded(register, "8", -96)
    grounded(register, "13", 160)
    grounded(display, "DIG1", 96)
    sheet.no_connect.update((Endpoint(register.ref, "7"), Endpoint(register.ref, "9"), Endpoint(display.ref, "DP")))

    data, shift, latch = ["0"], ["0"], ["0"]
    for digit in (0x06, 0x5B):
        for bit in f"{digit:08b}":
            data.extend((bit, bit))
            shift.extend(("0", "1"))
            latch.extend(("0", "0"))
        data.extend("0" * 12)
        shift.extend("0" * 12)
        latch.extend("1" * 12)
    for index, (pin, name, bits) in enumerate(zip(("14", "11", "12"), ("SER", "SRCLK", "RCLK"), (data, shift, latch))):
        label(register, pin, name, 1)
        if not firmware:
            source = place(sheet, "pulse_source", (-336, 128 + index * 96), f"BIT / 0.15 / 5 / {''.join(bits)}", 180)
            grounded(source, "2", -80)
            label(source, "1", name, 1)
    if firmware:
        uno = place(sheet, "uno", (-704, 16))
        wiring = (("D9", "SER"), ("D10", "SRCLK"), ("D8", "RCLK"))
        if button_pwm:
            wiring += (("D2", "BUTTON_IN"), ("D5", "PWM_OUT"))
            button = place(sheet, "button", (-1184, -32), "OFF / 3 / 5")
            resistor = place(sheet, "resistor", (-1184, 128), "1 kΩ")
            led = place(sheet, "led", (-976, 128))
            label(button, "1", "BUTTON_IN", -1)
            grounded(button, "2", 64)
            label(resistor, "1", "PWM_OUT", -1)
            connect(sheet, resistor, "2", led, "1")
            grounded(led, "2", 64)
        for pin, name in wiring:
            label(uno, pin, name, 1)
        grounded(uno, "GND_POWER_1", -64)
        used = {pin for pin, _ in wiring} | {"GND_POWER_1"}
        sheet.no_connect.update(Endpoint(uno.ref, pin.key) for pin in sheet.symbol(uno.kind).pins if pin.key not in used)
        program = [f"FW {uno.ref}", "pinMode(9, OUTPUT);", "pinMode(10, OUTPUT);", "pinMode(8, OUTPUT);"]
        if button_pwm:
            program.extend(("pinMode(2, INPUT_PULLUP);", "pinMode(5, OUTPUT);"))
        program.extend(("shiftOut(9, 10, MSBFIRST, 0x06);", "digitalWrite(8, HIGH);", "delay(2);"))
        if button_pwm:
            program.append("if (digitalRead(2) == LOW) analogWrite(5, 128);")
        program.extend(("digitalWrite(8, LOW);", "shiftOut(9, 10, MSBFIRST, 0x5B);"))
        if button_pwm:
            program.extend(("if (digitalRead(2) == LOW) digitalWrite(8, HIGH);", "delayMicroseconds(2200);",
                            "if (digitalRead(2) == HIGH) analogWrite(5, 0);"))
        else:
            program.append("digitalWrite(8, HIGH);")
        sheet.notes["#N3"] = Note((-816, 208), "\n".join(program))
    power = place(sheet, "battery", (-336, -144), "5 V", 180)
    grounded(power, "2", -80)
    label(power, "1", "VCC_5V", 1)
    label(register, "16", "VCC_5V", 1)
    label(register, "10", "VCC_5V", 1)
    sheet.notes["#N1"] = Note((-496, -208), "SER veri, SRCLK kaydırma saati, RCLK çıkış yazma saati.")
    note = ("Buton 3–8 ms arasında kapanır, PWM LED yanar ve gösterge 2 olur."
            if button_pwm else "Simülasyonda önce 1, sonra 2 yanar.")
    sheet.notes["#N2"] = Note((480, 112), note)
    return sheet


def firmware_display_example():
    return register_display_example(firmware=True)


def firmware_button_pwm_example():
    return register_display_example(firmware=True, button_pwm=True)


def uno_hex_example():
    from .avr_hex import demo_hex

    sheet = firmware_button_pwm_example()
    uno = next(part for part in sheet.components.values() if part.kind == "uno")
    sheet.notes["#N3"] = Note((-816, 208), f"FWHEX {uno.ref}\n{demo_hex()}")
    return sheet


def mosfet_relay_example():
    sheet = Schematic()

    def label(part, pin, name, side):
        x, y = sheet.position_of(Endpoint(part.ref, pin))
        marker = place(sheet, "net_label", (x + side * 80, y), name, 0 if side > 0 else 180)
        connect(sheet, part, pin, marker, "1")

    def grounded(part, pin):
        x, y = sheet.position_of(Endpoint(part.ref, pin))
        connect(sheet, part, pin, place(sheet, "ground", (x, y + 48)), "1")

    supply = place(sheet, "battery", (-384, -176), "5 V")
    button = place(sheet, "button", (-384, -48), "OFF / 2 / 4")
    pulldown = place(sheet, "resistor", (-384, 80), "10 kΩ")
    transistor = place(sheet, "nmos", (-80, 112))
    relay = place(sheet, "relay_spdt", (0, -64))
    resistor = place(sheet, "resistor", (288, -48), "1 kΩ")
    led = place(sheet, "led", (448, -48))
    label(supply, "1", "VCC_5V", -1)
    label(button, "1", "VCC_5V", -1)
    label(button, "2", "GATE", 1)
    label(pulldown, "1", "GATE", -1)
    label(transistor, "G", "GATE", -1)
    label(relay, "A1", "VCC_5V", -1)
    label(relay, "COM", "VCC_5V", 1)
    connect(sheet, relay, "A2", transistor, "D")
    connect(sheet, relay, "NO", resistor, "1")
    connect(sheet, resistor, "2", led, "1")
    for part, pin in ((supply, "2"), (pulldown, "2"), (transistor, "S"), (led, "2")):
        grounded(part, pin)
    sheet.no_connect.add(Endpoint(relay.ref, "NC"))
    sheet.notes["#N1"] = Note((-448, 240), "Buton 2–6 ms arasında kapanır. MOSFET bobini sürer, röle LED’i yakar.")
    return sheet


EXAMPLES = {
    "Uno R3 · PWM LED ve buton": pwm_example,
    "RC zamanlama": rc_example,
    "Transistörlü röle sürücüsü": relay_example,
    "Yarım dalga doğrultucu": rectifier_example,
    "7 segment gösterge": segment_example,
    "OLED · I²C hatlarından görüntü": wired_oled_example,
    "TM1637 · CLK ve DIO hatları": wired_clock_example,
    "Karakter LCD · PCF8574 üzerinden": wired_character_example,
    "74HC595 · 7 segment sürücü": register_display_example,
    "Uno yazılımı · 74HC595 ve 7 segment": firmware_display_example,
    "Uno yazılımı · Buton, PWM ve 7 segment": firmware_button_pwm_example,
    "Uno HEX · Donanımsal PWM ve 7 segment": uno_hex_example,
    "Buton · MOSFET ve röle kontağı": mosfet_relay_example,
    "Canlı simülasyon · Potansiyometre, Voltmetre ve Ampermetre": live_pot_meter_example,
    "NE555 · Astable LED flaşör": ne555_example,
    "Op-Amp · Evirmeyen yükselteç (2x)": opamp_example,
    "Güç Kaynağı · LM7805 (5V) + LM317 (3.75V)": power_supply_example,
}
