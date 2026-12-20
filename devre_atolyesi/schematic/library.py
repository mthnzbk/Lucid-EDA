from .catalog import CATALOG_PANELS, CATALOG_SYMBOLS, DISPLAY_ART
from .packages import HC00_SYMBOLS
from .symbol_types import PIN_ROLES, Pin, Symbol, terminal_pair


def uno_pins() -> tuple[Pin, ...]:
    # Duplicate header contacts share their electrical node.
    power = (
        ("IOREF", "IOREF", ""),
        ("RESET", "RESET", ""),
        ("3V3", "3V3", ""),
        ("5V", "5V", ""),
        ("GND_POWER_1", "GND", "GND"),
        ("GND_POWER_2", "GND", "GND"),
        ("VIN", "VIN", ""),
    )
    power_roles = {"3V3": "power_out", "5V": "power_out", "VIN": "power_in"}
    left = [
        Pin(key, label, -112, -128 + i * 16, net, power_roles.get(key, "passive"))
        for i, (key, label, net) in enumerate(power)
    ]
    left += [Pin(f"A{i}", f"A{i}", -112, i * 16, role="bidirectional") for i in range(6)]
    right = [
        Pin("SCL", "SCL", 112, -144, "A5", "bidirectional"),
        Pin("SDA", "SDA", 112, -128, "A4", "bidirectional"),
        Pin("AREF", "AREF", 112, -112),
        Pin("GND_DIGITAL", "GND", 112, -96, "GND"),
    ]
    pwm = {3, 5, 6, 9, 10, 11}
    for i in reversed(range(14)):
        label = {0: "D0 / RX", 1: "D1 / TX"}.get(i, f"D{i}" + (" ~" if i in pwm else ""))
        right.append(Pin(f"D{i}", label, 112, -80 + (13 - i) * 16, role="bidirectional"))
    return tuple(left + right)


BOARD_TITLES = {
    "uno": ("UNO", "R3"),
    "nano": ("ARDUINO", "Nano"),
    "mega_2560": ("ARDUINO", "Mega 2560"),
    "leonardo": ("ARDUINO", "Leonardo"),
    "uno_r4_minima": ("UNO", "R4 Minima"),
    "pro_mini": ("ARDUINO", "Pro Mini"),
    "pro_micro": ("SPARKFUN", "Pro Micro"),
    "esp32_devkitc_v4": ("ESP32", "DevKitC V4"),
    "esp32s3_devkitc": ("ESP32-S3", "DevKitC-1 v1.1"),
    "esp32c3_devkitm": ("ESP32-C3", "DevKitM-1"),
    "raspberry_pi_40": ("Raspberry Pi", "GPIO · 40 pin"),
    "raspberry_pico": ("Pico", "RP2040"),
    "raspberry_pico_2": ("Pico 2", "RP2350"),
}


def header(names, x, pin_count, inputs=(), power_inputs=(), power_outputs=(), passive=()):
    pins = []
    for index, record in enumerate(names):
        key, *extras = record.split(":")
        label = extras[0] if extras else key
        alias = extras[1] if len(extras) > 1 else ""
        role = "bidirectional"
        if key in inputs:
            role = "input"
        elif key in power_inputs:
            role = "power_in"
        elif key in power_outputs:
            role = "power_out"
        elif key in passive or key.startswith(("GND", "NC", "FLASH_")):
            role = "passive"
        pins.append(Pin(key, label, x, (index - pin_count // 2) * 16, alias, role))
    return tuple(pins)


def board(group, name, left, right, *, pin_x=128, **roles):
    columns = (left.split("|"), right.split("|"))
    count = max(map(len, columns))
    pins = tuple(
        pin for names, x in zip(columns, (-pin_x, pin_x))
        for pin in header(names, x, count, **roles)
    )
    return Symbol(name, group, "A", name, pins)


GATE_NAMES = {
    "and": "AND", "nand": "NAND", "or": "OR", "nor": "NOR", "xor": "XOR", "xnor": "XNOR", "not": "NOT",
}
POWERED_GATE_KINDS = frozenset(f"gate_{key}" for key in GATE_NAMES)


def gate(name, powered=False):
    inputs = (Pin("A", "A", -48, 0, role="input"),) if name == "NOT" else (
        Pin("A", "A", -48, -16, role="input"), Pin("B", "B", -48, 16, role="input"),
    )
    pins = (*inputs, Pin("Y", "Y", 48, 0, role="output"))
    if powered:
        pins += (Pin("VCC", "VCC", 0, -32, role="power_in"), Pin("GND", "GND", 0, 32, role="power_in"))
    return Symbol(f"{name} kapısı", "Mantıksal kapılar", "U", name, pins)


SYMBOLS = {
    "resistor": Symbol("Direnç", "Pasifler", "R", "220 Ω", terminal_pair("1", "2")),
    "capacitor": Symbol("Kondansatör", "Pasifler", "C", "100 nF", terminal_pair("1", "2")),
    "electrolytic": Symbol("Elektrolitik kondansatör", "Pasifler", "C", "10 µF", terminal_pair("+", "−")),
    "inductor": Symbol("Bobin", "Pasifler", "L", "10 µH", terminal_pair("1", "2")),
    "diode": Symbol("Diyot", "Yarı iletkenler", "D", "1N4148", terminal_pair("A", "K")),
    "zener": Symbol("Zener diyot", "Yarı iletkenler", "D", "5.1 V", terminal_pair("A", "K")),
    "led": Symbol("LED", "Yarı iletkenler", "D", "Kırmızı LED", terminal_pair("A", "K")),
    "npn": Symbol("NPN transistör", "Yarı iletkenler", "Q", "NPN", (
        Pin("B", "Baz (B)", -48, 0), Pin("C", "Kolektör (C)", 32, -32), Pin("E", "Emiter (E)", 32, 32),
    )),
    "pnp": Symbol("PNP transistör", "Yarı iletkenler", "Q", "PNP", (
        Pin("B", "Baz (B)", -48, 0), Pin("C", "Kolektör (C)", 32, -32), Pin("E", "Emiter (E)", 32, 32),
    )),
    "nmos": Symbol("N-kanal MOSFET", "Yarı iletkenler", "Q", "NMOS", (
        Pin("G", "G", -48, 0), Pin("D", "D", 32, -32), Pin("S", "S", 32, 32),
    )),
    "switch": Symbol("Anahtar", "Anahtarlama ve bağlantı", "SW", "SPST", terminal_pair("1", "2")),
    "button": Symbol("Buton", "Anahtarlama ve bağlantı", "SW", "Anlık (NO)", terminal_pair("1", "2")),
    "connector": Symbol("2 pin konnektör", "Anahtarlama ve bağlantı", "J", "2 pin", (
        Pin("1", "1", -48, -16), Pin("2", "2", -48, 16),
    )),
    "battery": Symbol("Pil", "Besleme", "BT", "5 V", terminal_pair("+", "−", "power_out")),
    "vcc": Symbol("Besleme hattı", "Besleme", "#PWR", "VCC", (Pin("1", "", 0, 32),)),
    "ground": Symbol("Toprak", "Besleme", "#PWR", "GND", (Pin("1", "", 0, -32),)),
    "power_flag": Symbol("Besleme kaynağı işareti", "Besleme", "#FLG", "PWR", (
        Pin("1", "Besleme kaynağı", 0, 16, role="power_out"),
    )),
    "net_label": Symbol("Net etiketi", "Etiketler", "#NET", "NET", (Pin("1", "Net", -32, 0),)),
    "sheet_port": Symbol("Sayfa portu", "Etiketler", "#PORT", "PORT", (Pin("1", "Port", -32, 0),)),
    "bus": Symbol("Sinyal demeti", "Etiketler", "#BUS", "D[0..7]", ()),
    "bus_tap": Symbol("Demetten hat", "Etiketler", "#BIT", "D0", (Pin("1", "Hat", 0, 32),)),
    "test_point": Symbol("Test noktası", "Anahtarlama ve bağlantı", "TP", "Test noktası", (
        Pin("1", "Ölçüm ucu", 0, 16),
    )),
    "pulse_source": Symbol("Darbe gerilim kaynağı", "Besleme", "V", "0 / 5 / 0", terminal_pair("+", "−", "power_out")),
    "sine_source": Symbol("Sinüs gerilim kaynağı", "Besleme", "V", "0 / 5 / 100", terminal_pair("+", "−", "power_out")),
    "opamp_a": Symbol("Çift op-amp", "Yarı iletkenler", "U", "Çift op-amp", (
        Pin("2", "−", -48, -16, role="input"), Pin("3", "+", -48, 16, role="input"),
        Pin("1", "OUT", 48, 0, role="output"), Pin("8", "V+", 0, -32, role="power_in"),
        Pin("4", "V−", 0, 32, role="power_in"),
    )),
    "opamp_b": Symbol("Çift op-amp", "Yarı iletkenler", "U", "Çift op-amp", (
        Pin("6", "−", -48, -16, role="input"), Pin("5", "+", -48, 16, role="input"),
        Pin("7", "OUT", 48, 0, role="output"), Pin("8", "V+", 0, -32, role="power_in"),
        Pin("4", "V−", 0, 32, role="power_in"),
    )),
    "opamp": Symbol("Op-amp (tekli)", "Yarı iletkenler", "U", "Op-amp", (
        Pin("IN-", "−", -48, -16, role="input"), Pin("IN+", "+", -48, 16, role="input"),
        Pin("OUT", "OUT", 48, 0, role="output"), Pin("V+", "V+", 0, -32, role="power_in"),
        Pin("V-", "V−", 0, 32, role="power_in"),
    )),
    # Earlier project files use these kinds for gates with explicit supply pins.
    **{f"gate_{key}": gate(name, powered=True) for key, name in GATE_NAMES.items()},
    **{f"logic_{key}": gate(name) for key, name in GATE_NAMES.items()},
    "uno": Symbol("Arduino Uno R3", "Arduino kartları", "A", "Arduino Uno R3", uno_pins()),
}

ARDUINO_POWER = "IOREF|RESET|3V3|5V|GND_1:GND:GND|GND_2:GND:GND|VIN"
MEGA_ALIASES = {
    0: "RX0", 1: "TX0", 14: "TX3", 15: "RX3", 16: "TX2", 17: "RX2", 18: "TX1", 19: "RX1",
    20: "SDA", 21: "SCL", 50: "MISO", 51: "MOSI", 52: "SCK", 53: "SS",
}
RASPBERRY_PI_HEADER = (
    "3V3", "5V", "GPIO2 SDA", "5V", "GPIO3 SCL", "GND", "GPIO4", "GPIO14 TX", "GND", "GPIO15 RX",
    "GPIO17", "GPIO18", "GPIO27", "GND", "GPIO22", "GPIO23", "3V3", "GPIO24", "GPIO10 MOSI", "GND",
    "GPIO9 MISO", "GPIO25", "GPIO11 SCLK", "GPIO8 CE0", "GND", "GPIO7 CE1", "ID_SD", "ID_SC", "GPIO5", "GND",
    "GPIO6", "GPIO12", "GPIO13", "GND", "GPIO19", "GPIO16", "GPIO26", "GPIO20", "GND", "GPIO21",
)
PICO_HEADER = (
    "GP0", "GP1", "GND", "GP2", "GP3", "GP4", "GP5", "GND", "GP6", "GP7",
    "GP8", "GP9", "GND", "GP10", "GP11", "GP12", "GP13", "GND", "GP14", "GP15",
    "GP16", "GP17", "GND", "GP18", "GP19", "GP20", "GP21", "GND", "GP22", "RUN",
    "GP26 ADC0", "GP27 ADC1", "AGND", "GP28 ADC2", "ADC_VREF", "3V3 OUT", "3V3_EN", "GND", "VSYS", "VBUS",
)
RASPBERRY_GROUP = "Raspberry Pi kartları"


def numbered_header(signals, numbers):
    records = []
    for number in numbers:
        signal = signals[number - 1]
        alias = signal if signal in {"GND", "3V3", "5V"} else ""
        records.append(f"{number}:{number} {signal}:{alias}")
    return "|".join(records)


SYMBOLS.update({
    "nano": board(
        "Arduino kartları", "Arduino Nano (ATmega328P)",
        "D1:TX / D1|D0:RX / D0|RESET|GND_1:GND:GND|" + "|".join(f"D{i}" for i in range(2, 13)),
        "VIN|GND_2:GND:GND|RESET_2:RST:RESET|5V|A7|A6|A5:A5 / SCL|A4:A4 / SDA|A3|A2|A1|A0|AREF|3V3|D13",
        inputs=("RESET", "RESET_2", "A6", "A7"), power_inputs=("VIN",), power_outputs=("3V3", "5V"),
    ),
    "mega_2560": board(
        "Arduino kartları", "Arduino Mega 2560 Rev3",
        ARDUINO_POWER + "|GND_D:GND:GND|5V_AUX1:5V:5V|5V_AUX2:5V:5V|GND_AUX1:GND:GND|GND_AUX2:GND:GND|"
        + "|".join(f"A{i}:A{i} / D{i + 54}" for i in range(16))
        + "|AREF|SDA:SDA / D20:D20|SCL:SCL / D21:D21|" + "|".join(f"D{i}" for i in range(44, 50)),
        "|".join(f"D{i}:D{i} / {MEGA_ALIASES[i]}" if i in MEGA_ALIASES else f"D{i}"
                 for i in (*range(44), *range(50, 54))),
        inputs=("RESET",), power_inputs=("VIN",), power_outputs=("3V3", "5V", "5V_AUX1", "5V_AUX2"),
    ),
    "leonardo": board(
        "Arduino kartları", "Arduino Leonardo", ARDUINO_POWER + "|A0|A1|A2|A3|A4|A5|ICSP_CIPO:MISO|ICSP_COPI:MOSI|ICSP_SCK:SCK",
        "SCL:SCL / D3:D3|SDA:SDA / D2:D2|AREF|GND_D:GND:GND|D13|D12:D12 / A11|D11|D10:D10 / A10|D9:D9 / A9|"
        "D8:D8 / A8|D7|D6:D6 / A7|D5|D4:D4 / A6|D3|D2|D1:D1 / TX|D0:D0 / RX",
        inputs=("RESET",), power_inputs=("VIN",), power_outputs=("3V3", "5V"),
    ),
    "uno_r4_minima": board(
        "Arduino kartları", "Arduino Uno R4 Minima", "BOOT|" + ARDUINO_POWER + "|A0:A0 / DAC|A1|A2|A3|A4|A5",
        "SCL:SCL / A5:A5|SDA:SDA / A4:A4|AREF|GND_D:GND:GND|D13|D12|D11|D10|D9|D8|D7|D6|D5|D4|D3|D2|D1:D1 / TX|D0:D0 / RX",
        inputs=("BOOT", "RESET"), power_inputs=("VIN",), power_outputs=("3V3", "5V"),
    ),
    "pro_mini": board(
        "Arduino kartları", "Arduino Pro Mini (ATmega328P)",
        "D1:TXO / D1|D0:RXI / D0|RESET:RST|GND_1:GND:GND|D2|D3|D4|D5|D6|D7|D8|D9|A4:A4 / SDA|A5:A5 / SCL|A6|A7",
        "RAW|GND_2:GND:GND|RESET_2:RST:RESET|VCC|A3|A2|A1|A0|D13:D13 / SCK|D12:D12 / MISO|D11:D11 / MOSI|D10:D10 / SS|"
        "GND_FTDI:FTDI GND:GND|GND_FTDI_CTS:FTDI CTS:GND|VCC_FTDI:FTDI VCC:VCC|RXI_FTDI:FTDI RXI:D0|"
        "TXO_FTDI:FTDI TXO:D1|DTR:FTDI DTR",
        inputs=("RESET", "RESET_2", "A6", "A7", "DTR"), power_inputs=("RAW",), passive=("VCC", "VCC_FTDI"),
    ),
    "pro_micro": board(
        "Arduino kartları", "SparkFun Pro Micro (ATmega32U4)",
        "D1:TXO / D1|D0:RXI / D0|GND_1:GND:GND|GND_2:GND:GND|D2:D2 / SDA|D3:D3 / SCL|D4:D4 / A6|D5|"
        "D6:D6 / A7|D7|D8:D8 / A8|D9:D9 / A9",
        "RAW|GND_3:GND:GND|RESET:RST|VCC|A3|A2|A1|A0|D15:D15 / SCK|D14:D14 / MISO|D16:D16 / MOSI|D10:D10 / A10",
        inputs=("RESET",), power_inputs=("RAW",), passive=("VCC",),
    ),
    "esp32_devkitc_v4": board(
        "ESP32 kartları", "ESP32 DevKitC V4 (WROOM-32E)",
        "3V3|EN|GPIO36:VP / GPIO36|GPIO39:VN / GPIO39|GPIO34|GPIO35|GPIO32|GPIO33|GPIO25|GPIO26|GPIO27|GPIO14|GPIO12|"
        "GND_1:GND:GND|GPIO13|FLASH_D2:D2 / Flash|FLASH_D3:D3 / Flash|FLASH_CMD:CMD / Flash|5V",
        "GND_2:GND:GND|GPIO23|GPIO22|GPIO1:TX / GPIO1|GPIO3:RX / GPIO3|GPIO21|GND_3:GND:GND|GPIO19|GPIO18|"
        "GPIO5|GPIO17|GPIO16|GPIO4|GPIO0|GPIO2|GPIO15|FLASH_D1:D1 / Flash|FLASH_D0:D0 / Flash|FLASH_CLK:CLK / Flash",
        inputs=("EN", "GPIO36", "GPIO39", "GPIO34", "GPIO35"), passive=("3V3", "5V"),
    ),
    "esp32s3_devkitc": board(
        "ESP32 kartları", "ESP32-S3 DevKitC-1 v1.1 (WROOM-1)",
        "3V3_1:3V3:3V3|3V3_2:3V3:3V3|EN:RST|" + "|".join(f"GPIO{i}" for i in (4,5,6,7,15,16,17,18,8,3,46,9,10,11,12,13,14)) + "|5V|GND_1:GND:GND",
        "GND_2:GND:GND|GPIO43:TX / GPIO43|GPIO44:RX / GPIO44|"
        + "|".join(f"GPIO{i}" for i in (1,2,42,41,40,39,38,37,36,35,0,45,48,47,21,20,19)) + "|GND_3:GND:GND|GND_4:GND:GND",
        inputs=("EN",), passive=("3V3_1", "3V3_2", "5V"),
    ),
    "esp32c3_devkitm": board(
        "ESP32 kartları", "ESP32-C3 DevKitM-1",
        "GND_1:GND:GND|3V3_1:3V3:3V3|3V3_2:3V3:3V3|GPIO2|GPIO3|GND_2:GND:GND|EN:RST|GND_3:GND:GND|GPIO0|GPIO1|"
        "GPIO10|GND_4:GND:GND|5V_1:5V:5V|5V_2:5V:5V|GND_5:GND:GND",
        "GND_6:GND:GND|GPIO21:TX / GPIO21|GPIO20:RX / GPIO20|GND_7:GND:GND|GPIO9|GPIO8|GND_8:GND:GND|"
        "GPIO7|GPIO6|GPIO5|GPIO4|GND_9:GND:GND|GPIO18:GPIO18 / USB−|GPIO19:GPIO19 / USB+|GND_10:GND:GND",
        inputs=("EN",), passive=("3V3_1", "3V3_2", "5V_1", "5V_2"),
    ),
    "raspberry_pi_40": board(
        RASPBERRY_GROUP, "Raspberry Pi GPIO (40 pin)",
        numbered_header(RASPBERRY_PI_HEADER, range(1, 41, 2)),
        numbered_header(RASPBERRY_PI_HEADER, range(2, 41, 2)),
        pin_x=144, power_outputs=("1", "2", "4", "17"),
        passive=("6", "9", "14", "20", "25", "30", "34", "39"),
    ),
    **{
        kind: board(
            RASPBERRY_GROUP, name,
            numbered_header(PICO_HEADER, range(1, 21)), numbered_header(PICO_HEADER, range(40, 20, -1)),
            inputs=("30", "37"), power_inputs=("39",), power_outputs=("36",),
            passive=("3", "8", "13", "18", "23", "28", "33", "35", "38", "40"),
        )
        for kind, name in (("raspberry_pico", "Raspberry Pi Pico (RP2040)"), ("raspberry_pico_2", "Raspberry Pi Pico 2 (RP2350)"))
    },
})
SYMBOLS.update(CATALOG_PANELS)
SYMBOLS.update(CATALOG_SYMBOLS)
SYMBOLS.update(HC00_SYMBOLS)
