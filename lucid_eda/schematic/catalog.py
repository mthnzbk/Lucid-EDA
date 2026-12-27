from .symbol_types import Pin, Symbol, terminal_pair

MOTORS = "Motorlar ve ses"
DISPLAYS = "Ekranlar ve göstergeler"
RADIOS = "Kablosuz modüller"
CONNECTIONS = "Anahtarlama ve bağlantı"
POWER = "Besleme ve regülatörler"
TIMERS = "Entegreler · Zamanlama"
LOGIC = "Entegreler · Sayısal mantık"
ANALOG = "Entegreler · Analog ve ses"
DRIVERS = "Entegreler · Sürücüler"
INTERFACES = "Entegreler · Arabirim ve bellek"
AVR = "Mikrodenetleyiciler · AVR"
PIC = "Mikrodenetleyiciler · PIC"

CATALOG_PANELS = {}
CATALOG_SYMBOLS = {}
DISPLAY_ART = {}


def pin_role(key, name, roles):
    explicit = roles.get(key, roles.get(name))
    if explicit:
        return explicit
    if name in {"VCC", "VDD", "AVCC", "VCC1", "VCC2", "V+", "V-"}:
        return "power_in"
    return "passive"


def port_roles(*, inputs=(), outputs=(), io=(), power_in=(), power_out=(), open_drain=()):
    return {
        name: role
        for role, names in (("input", inputs), ("output", outputs), ("bidirectional", io),
                            ("power_in", power_in), ("power_out", power_out), ("open_drain", open_drain))
        for name in names
    }


def panel(kind, name, group, left, right=(), *, prefix="U", value=None, side=112, art=None, **roles):
    layout = ((-side, left), (side, right))
    height = max(len(left), len(right))
    pins = []
    roles = port_roles(**roles)
    for x, bank in layout:
        for index, entry in enumerate(bank):
            key, label = entry if isinstance(entry, tuple) else (entry, entry)
            if label != "NC":
                caption = f"{key} {label}" if key != label else label
                pins.append(Pin(key, caption, x, (index - height // 2) * 16, role=pin_role(key, label, roles)))
    CATALOG_PANELS[kind] = Symbol(name, group, prefix, value or name, tuple(pins))
    if art is not None:
        DISPLAY_ART[kind] = art


def chip(kind, name, group, signals, *, package=None, side=112, **roles):
    pins = tuple((str(index), label) for index, label in enumerate(signals.split(), 1))
    midpoint = (len(pins) + 1) // 2
    caption = f"{name} ({package})" if package else name
    panel(kind, caption, group, pins[:midpoint], pins[midpoint:][::-1], value=name, side=side, **roles)


def two_terminal(kind, name, group, prefix, value, first="1", second="2"):
    CATALOG_SYMBOLS[kind] = Symbol(name, group, prefix, value, terminal_pair(first, second))


two_terminal("motor_dc", "DC motor", MOTORS, "M", "DC motor", "+", "−")
two_terminal("motor_vibration", "Titreşim motoru", MOTORS, "M", "Titreşim motoru", "+", "−")
two_terminal("buzzer_active", "Buzzer (aktif)", MOTORS, "BZ", "Aktif buzzer", "+", "−")
two_terminal("buzzer_passive", "Buzzer (pasif)", MOTORS, "BZ", "Pasif buzzer")
two_terminal("crystal", "Kuvars kristal (pasif)", "Pasifler", "Y", "16 MHz")
two_terminal("fuse", "Sigorta", CONNECTIONS, "F", "1 A")
two_terminal("func_gen", "Fonksiyon üreteci", "Besleme", "FG", "PWM / 0 V / 5 V / 1 kHz / 50%", "+", "−")
two_terminal("diac", "Diyak (DIAC)", "Yarı iletkenler", "D", "DB3", "A1", "A2")
for kind, name, label in (("potentiometer", "Potansiyometre", "10 kΩ"), ("trimpot", "Trimpot", "10 kΩ")):
    pins = (*terminal_pair("A", "B"), Pin("3", "Sürgü", 0, 32))
    CATALOG_SYMBOLS[kind] = Symbol(name, "Pasifler", "RV", label, pins)
CATALOG_SYMBOLS["triac"] = Symbol("Triyak (TRIAC)", "Yarı iletkenler", "Q", "TRIAC", (
    Pin("MT1", "MT1", -48, 0), Pin("MT2", "MT2", 48, 0), Pin("G", "G", 0, 32, role="input"),
))
INSTRUMENTS = "Ölçüm ve problar"
CATALOG_SYMBOLS["voltmeter"] = Symbol("Voltmetre (DC/Canlı)", INSTRUMENTS, "VM", "Voltmetre", terminal_pair("+", "−"))
CATALOG_SYMBOLS["ammeter"] = Symbol("Ampermetre (DC/Canlı)", INSTRUMENTS, "AM", "Ampermetre", terminal_pair("+", "−"))
CATALOG_SYMBOLS["logic_probe"] = Symbol("Mantık Probu (0/1)", INSTRUMENTS, "LP", "Prob", (Pin("1", "IN", -32, 0, role="input"),))
CATALOG_SYMBOLS["pmos"] = Symbol("P-kanal MOSFET", "Yarı iletkenler", "Q", "PMOS", (
    Pin("G", "G", -48, 0, role="input"), Pin("S", "S", 32, -32), Pin("D", "D", 32, 32),
))
CATALOG_SYMBOLS["relay_spdt"] = Symbol("Röle (SPDT)", CONNECTIONS, "K", "SPDT röle", (
    Pin("A1", "Bobin A1", -48, -16), Pin("A2", "Bobin A2", -48, 16),
    Pin("COM", "Ortak", 48, 0), Pin("NC", "Normalde kapalı", 48, -16), Pin("NO", "Normalde açık", 48, 16),
))

panel("motor_servo", "Servo motor (3 pin)", MOTORS, ("PWM", "VCC", "GND"), prefix="M", value="Servo", inputs=("PWM",))
panel("motor_stepper_4", "Step motor (bipolar, 4 uç)", MOTORS, ("A1", "A2"), ("B1", "B2"), prefix="M", value="Bipolar step")
panel("motor_stepper_5", "Step motor (unipolar, 5 uç)", MOTORS, ("COM", "A", "B", "C", "D"), prefix="M", value="Unipolar step")
for count in (2, 3, 4, 6):
    panel(f"terminal_{count}", f"Vidalı klemens ({count} pin)", CONNECTIONS,
          tuple(map(str, range(1, count + 1))), prefix="J", value=f"Klemens {count}")
for rows, count in ((1, 3), (1, 4), (1, 5), (1, 6), (1, 8), (2, 3), (2, 4), (2, 5)):
    left = tuple(map(str, range(1, rows * count + 1, rows)))
    right = tuple(map(str, range(2, rows * count + 1, 2))) if rows == 2 else ()
    panel(f"header_{rows}x{count}", f"Pin konnektör ({rows}×{count})", CONNECTIONS,
          left, right, prefix="J", value=f"{rows}×{count} konnektör")

for count in range(1, 6):
    clock = count == 5
    digits = 4 if clock else count
    label = "saat tipi, çift noktalı" if clock else f"{count} haneli"
    suffix = "clock" if clock else str(count)
    for common, polarity in (("anode", "anot"), ("cathode", "katot")):
        digit_pins = tuple(f"DIG{i}" for i in range(1, digits + 1))
        if clock:
            digit_pins += ("COL_A", "COL_K")
        panel(f"sevenseg_{suffix}_{common}", f"7 segment ({label}, ortak {polarity})", DISPLAYS,
              tuple("ABCDEFG") + ("DP",), digit_pins, prefix="DS", value=f"7 segment · {digits} hane",
              side=144, art=("sevenseg", digits, clock))

for cols, rows in ((8, 8), (5, 7)):
    panel(f"matrix_{cols}x{rows}", f"LED dot matris ({cols}×{rows})", DISPLAYS,
          tuple(f"ROW{i}" for i in range(1, rows + 1)), tuple(f"COL{i}" for i in range(1, cols + 1)),
          prefix="DS", value=f"Matris {cols}×{rows}", side=144, art=("matrix", cols, rows))

panel("tm1637", "TM1637 saat ekranı (4 hane)", DISPLAYS, ("VCC", "GND", "CLK", "DIO"),
      prefix="DS", value="TM1637", inputs=("CLK",), io=("DIO",), side=144, art=("sevenseg", 4, True))
for cols, rows in ((16, 2), (20, 4)):
    model = f"LCD {cols}×{rows}"
    wire = "VSS VDD VO RS RW E DB0 DB1 DB2 DB3 DB4 DB5 DB6 DB7 LED_A LED_K".split()
    numbered = tuple((str(i), label) for i, label in enumerate(wire, 1))
    panel(f"lcd_{cols}x{rows}", f"{model} (HD44780, paralel)", DISPLAYS,
          numbered[:8], numbered[8:], prefix="DS", value=model, side=144, art=("lcd", cols, rows),
          inputs=("RS", "RW", "E"), io=tuple(f"DB{i}" for i in range(8)))
    panel(f"lcd_{cols}x{rows}_i2c", f"{model} (PCF8574 I²C modüllü)", DISPLAYS,
          ("GND", "VCC", "SDA", "SCL"), prefix="DS", value=f"{model} I²C", side=144, art=("lcd", cols, rows),
          inputs=("SCL",), io=("SDA",))
panel("nokia_5110", "Nokia 5110 LCD modülü (84×48, PCD8544)", DISPLAYS,
      ("RST", "SCE", "DC", "DIN", "CLK"), ("VCC", "BL", "GND"), prefix="DS", value="Nokia 5110 84×48",
      side=144, art=("pixels", 84, 48), inputs=("RST", "SCE", "DC", "DIN", "CLK"))
panel("oled_ssd1306", "OLED 128×64 (SSD1306, I²C)", DISPLAYS, ("GND", "VCC", "SCL", "SDA"),
      prefix="DS", value="SSD1306 128×64", side=144, art=("pixels", 128, 64), inputs=("SCL",), io=("SDA",))

panel("hm10", "HM-10 BLE (ZS-040 modülü)", RADIOS, ("EN", "VCC", "GND"), ("TXD", "RXD", "STATE"),
      value="HM-10", inputs=("EN", "RXD"), outputs=("TXD", "STATE"))
panel("hc05", "HC-05 Bluetooth (ZS-040 modülü)", RADIOS, (("KEY", "EN/KEY"), "VCC", "GND"), ("TXD", "RXD", "STATE"),
      value="HC-05", inputs=("KEY", "RXD"), outputs=("TXD", "STATE"))
panel("hc06", "HC-06 Bluetooth (4 pinli modül)", RADIOS, ("VCC", "GND"), ("TXD", "RXD"),
      value="HC-06", inputs=("RXD",), outputs=("TXD",))
chip("jdy23", "JDY-23 BLE", RADIOS,
     "VCC NC NC OUT1 OUT2 STAT IN7/PWM4 OUT3 OUT4 OUT5 IN6/PWM3 IN5/PWM2 OUT6 OUT7 IN4 EINT2 ALED IN3/PWM1 TXD RXD EINT1 PWRC RST GND",
     package="24 pad", inputs=("IN4", "EINT2", "RXD", "EINT1", "PWRC", "RST"),
     outputs=("OUT1", "OUT2", "STAT", "OUT3", "OUT4", "OUT5", "OUT6", "OUT7", "ALED", "TXD"),
     io=("IN7/PWM4", "IN6/PWM3", "IN5/PWM2", "IN3/PWM1"))
panel("esp8266_esp01s", "ESP8266 ESP-01S (Ai-Thinker)", RADIOS, ("GND", "GPIO2", "GPIO0", "RXD"),
      ("TXD", "EN", "RST", "VCC"), value="ESP8266 ESP-01S", inputs=("RXD", "EN", "RST"), outputs=("TXD",), io=("GPIO0", "GPIO2"))
chip("esp8266_esp12f", "ESP8266 ESP-12F", RADIOS,
     "RST ADC EN GPIO16 GPIO14 GPIO12 GPIO13 VCC CS0 MISO GPIO9 GPIO10 MOSI SCLK GND GPIO15 GPIO2 GPIO0 GPIO4 GPIO5 RXD TXD",
     package="Ai-Thinker", inputs=("RST", "ADC", "EN", "RXD"), outputs=("TXD",),
     io=("GPIO16", "GPIO14", "GPIO12", "GPIO13", "GPIO15", "GPIO2", "GPIO0", "GPIO4", "GPIO5"))
panel("nrf24l01", "nRF24L01+ (8 pinli SPI modülü)", RADIOS,
      (("1", "GND"), ("3", "CE"), ("5", "SCK"), ("7", "MISO")),
      (("2", "VCC"), ("4", "CSN"), ("6", "MOSI"), ("8", "IRQ")),
      value="nRF24L01+", inputs=("CE", "SCK", "CSN", "MOSI"), outputs=("MISO", "IRQ"))

panel("oscillator_dip14", "Kristal osilatör (aktif, DIP-14, 4 bacak)", "Pasifler",
      (("1", "EN/NC"), ("7", "GND")), (("14", "VCC"), ("8", "OUT")),
      prefix="Y", value="16 MHz", inputs=("EN/NC",), outputs=("OUT",))
for voltage in (5, 9, 12):
    chip(f"lm78{voltage:02d}", f"LM78{voltage:02d}", POWER, "IN GND OUT",
         package="TO-220", power_in=("IN",), power_out=("OUT",))
chip("lm317", "LM317T", POWER, "ADJ OUT IN", package="TO-220", power_in=("IN",), power_out=("OUT",))
chip("ams1117_33", "AMS1117-3.3", POWER, "GND OUT IN", package="SOT-223", power_in=("IN",), power_out=("OUT",))
panel("lm2596_module", "LM2596 DC-DC düşürücü modül", POWER,
      (("VIN_P", "IN+"), ("VIN_N", "IN−")), (("VOUT_P", "OUT+"), ("VOUT_N", "OUT−")),
      value="LM2596 modül", power_in=("VIN_P",), power_out=("VOUT_P",))
chip("ams1117_50", "AMS1117-5.0", POWER, "GND OUT IN", package="SOT-223", power_in=("IN",), power_out=("OUT",))
panel("usb_c", "USB-C (güç ve USB 2.0)", CONNECTIONS,
      ("GND1", "VBUS1", "CC1", "D+", "D-", "SBU1"), ("GND2", "VBUS2", "CC2", "SBU2", "SHIELD"),
      prefix="J", value="USB-C", io=("D+", "D-", "CC1", "CC2"), power_out=("VBUS1", "VBUS2"))
panel("usb_micro", "Micro-USB B", CONNECTIONS,
      ("VBUS", "D-", "D+", "ID", "GND"), ("SHIELD",), prefix="J", value="Micro-USB", io=("D-", "D+"), power_out=("VBUS",))
panel("switch_spdt", "Sürgülü anahtar (SPDT)", CONNECTIONS, ("COM",), ("NO", "NC"), prefix="SW", value="SPDT")

chip("ne555", "NE555", TIMERS, "GND TRIG OUT RESET CTRL THRES DISCH VCC", package="DIP-8",
     inputs=("TRIG", "RESET", "CTRL", "THRES"), outputs=("OUT",), open_drain=("DISCH",))
chip("ne556", "NE556", TIMERS, "1DISCH 1THRES 1CTRL 1RESET 1OUT 1TRIG GND 2TRIG 2OUT 2RESET 2CTRL 2THRES 2DISCH VCC",
     package="DIP-14", inputs=("1THRES", "1CTRL", "1RESET", "1TRIG", "2THRES", "2CTRL", "2RESET", "2TRIG"),
     outputs=("1OUT", "2OUT"), open_drain=("1DISCH", "2DISCH"))

chip("74hc00", "74HC00", LOGIC, "1A 1B 1Y 2A 2B 2Y GND 3Y 3A 3B 4Y 4A 4B VCC", package="DIP-14",
     inputs=("1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"), outputs=("1Y", "2Y", "3Y", "4Y"))
for suffix in ("08", "32", "86"):
    chip(f"74hc{suffix}", f"74HC{suffix}", LOGIC, "1A 1B 1Y 2A 2B 2Y GND 3A 3B 3Y 4A 4B 4Y VCC", package="DIP-14",
         inputs=("1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"), outputs=("1Y", "2Y", "3Y", "4Y"))
for suffix in ("04", "14"):
    chip(f"74hc{suffix}", f"74HC{suffix}", LOGIC, "1A 1Y 2A 2Y 3A 3Y GND 4Y 4A 5Y 5A 6Y 6A VCC", package="DIP-14",
         inputs=tuple(f"{i}A" for i in range(1, 7)), outputs=tuple(f"{i}Y" for i in range(1, 7)))
chip("74hc595", "74HC595", LOGIC, "QB QC QD QE QF QG QH GND QH' /SRCLR SRCLK RCLK /OE SER QA VCC", package="DIP-16",
     inputs=("/SRCLR", "SRCLK", "RCLK", "/OE", "SER"), outputs=("QA", "QB", "QC", "QD", "QE", "QF", "QG", "QH", "QH'"))
chip("74hc165", "74HC165", LOGIC, "/SH_LD CLK E F G H /QH GND QH SER A B C D CLK_INH VCC", package="DIP-16",
     inputs=("/SH_LD", "CLK", "E", "F", "G", "H", "SER", "A", "B", "C", "D", "CLK_INH"), outputs=("QH", "/QH"))
chip("74hc138", "74HC138", LOGIC, "A B C /G2A /G2B G1 /Y7 GND /Y6 /Y5 /Y4 /Y3 /Y2 /Y1 /Y0 VCC", package="DIP-16",
     inputs=("A", "B", "C", "/G2A", "/G2B", "G1"), outputs=tuple(f"/Y{i}" for i in range(8)))
chip("cd4017", "CD4017B", LOGIC, "Q5 Q1 Q0 Q2 Q6 Q7 Q3 VSS Q8 Q4 Q9 CARRY CLK_INH CLK RESET VDD", package="DIP-16",
     inputs=("CLK_INH", "CLK", "RESET"), outputs=tuple(f"Q{i}" for i in range(10)) + ("CARRY",))
chip("cd4511", "CD4511B", LOGIC, "B C /LT /BL LE D A VSS e d c b a g f VDD", package="DIP-16",
     inputs=("A", "B", "C", "D", "/LT", "/BL", "LE"), outputs=tuple("abcdefg"))
chip("cd4066", "CD4066B", LOGIC, "1A 1B 2A 2B 2EN 3EN VSS 3A 3B 4A 4B 4EN 1EN VDD", package="DIP-14",
     inputs=("1EN", "2EN", "3EN", "4EN"), io=tuple(f"{i}{side}" for i in range(1, 5) for side in "AB"))

chip("lm358", "LM358", ANALOG, "1OUT 1IN− 1IN+ V- 2IN+ 2IN− 2OUT V+", package="DIP-8",
     inputs=("1IN+", "1IN−", "2IN+", "2IN−"), outputs=("1OUT", "2OUT"))
chip("lm324", "LM324", ANALOG, "1OUT 1IN− 1IN+ V+ 2IN+ 2IN− 2OUT 3OUT 3IN− 3IN+ V- 4IN+ 4IN− 4OUT", package="DIP-14",
     inputs=tuple(f"{i}IN{side}" for i in range(1, 5) for side in "+−"), outputs=tuple(f"{i}OUT" for i in range(1, 5)))
chip("lm393", "LM393", ANALOG, "1OUT 1IN− 1IN+ GND 2IN+ 2IN− 2OUT VCC", package="DIP-8",
     inputs=("1IN+", "1IN−", "2IN+", "2IN−"), open_drain=("1OUT", "2OUT"))
chip("lm386", "LM386", ANALOG, "GAIN1 IN− IN+ GND OUT VS BYPASS GAIN8", package="DIP-8",
     inputs=("IN−", "IN+"), outputs=("OUT",), power_in=("VS",))
chip("tl072", "TL072", ANALOG, "1OUT 1IN− 1IN+ V- 2IN+ 2IN− 2OUT V+", package="DIP-8",
     inputs=("1IN+", "1IN−", "2IN+", "2IN−"), outputs=("1OUT", "2OUT"))
chip("mcp3008", "MCP3008", ANALOG, "CH0 CH1 CH2 CH3 CH4 CH5 CH6 CH7 DGND /CS DIN DOUT CLK AGND VREF VDD", package="DIP-16",
     inputs=tuple(f"CH{i}" for i in range(8)) + ("/CS", "DIN", "CLK"), outputs=("DOUT",), power_in=("VREF",))
panel("ina219", "INA219 akım/gerilim sensörü (I²C)", ANALOG, ("VIN+", "VIN-", "VCC", "GND"), ("SCL", "SDA"),
      value="INA219", inputs=("SCL",), io=("SDA",))
panel("acs712", "ACS712 Hall akım sensörü", ANALOG, ("IP+", "IP-"), ("VCC", "VIOUT", "GND"),
      value="ACS712", outputs=("VIOUT",))
chip("ds18b20", "DS18B20", ANALOG, "GND DQ VDD", package="TO-92", io=("DQ",))
panel("bme280", "BME280 basınç/sıcaklık sensörü", INTERFACES, ("VCC", "GND", "SCL", "SDA"), ("CSB", "SDO"),
      value="BME280", inputs=("SCL", "CSB"), io=("SDA", "SDO"))
panel("ws2812b", "WS2812B RGB LED", DISPLAYS, ("VDD", "DIN"), ("DOUT", "VSS"),
      prefix="D", value="WS2812B", inputs=("DIN",), outputs=("DOUT",))

chip("uln2003a", "ULN2003A", DRIVERS, "IN1 IN2 IN3 IN4 IN5 IN6 IN7 GND COM OUT7 OUT6 OUT5 OUT4 OUT3 OUT2 OUT1",
     package="DIP-16", inputs=tuple(f"IN{i}" for i in range(1, 8)), open_drain=tuple(f"OUT{i}" for i in range(1, 8)))
chip("l293d", "L293D", DRIVERS, "1_2EN 1A 1Y GND GND 2Y 2A VCC2 3_4EN 3A 3Y GND GND 4Y 4A VCC1", package="DIP-16",
     inputs=("1_2EN", "3_4EN", "1A", "2A", "3A", "4A"), outputs=("1Y", "2Y", "3Y", "4Y"))
chip("tc4427", "TC4427", DRIVERS, "NC INA GND INB OUTB VDD OUTA NC", package="DIP-8",
     inputs=("INA", "INB"), outputs=("OUTA", "OUTB"))
chip("ir2110", "IR2110", DRIVERS, "LO COM VCC NC VS VB HO NC VDD HIN SD LIN VSS NC", package="DIP-14",
     inputs=("HIN", "SD", "LIN"), outputs=("LO", "HO"))
chip("pc817", "PC817", INTERFACES, "A K E C", package="DIP-4")
chip("max232", "MAX232", INTERFACES, "C1+ VS+ C1− C2+ C2− VS− T2OUT R2IN R2OUT T2IN T1IN R1OUT R1IN T1OUT GND VCC",
     package="DIP-16", inputs=("R2IN", "T2IN", "T1IN", "R1IN"), outputs=("T2OUT", "R2OUT", "R1OUT", "T1OUT"))
chip("max485", "MAX485", INTERFACES, "RO /RE DE DI GND A B VCC", package="DIP-8",
     inputs=("/RE", "DE", "DI"), outputs=("RO",), io=("A", "B"))
chip("pcf8574", "PCF8574", INTERFACES, "A0 A1 A2 P0 P1 P2 P3 VSS P4 P5 P6 P7 /INT SCL SDA VDD", package="DIP-16",
     inputs=("A0", "A1", "A2", "SCL"), io=tuple(f"P{i}" for i in range(8)) + ("SDA",), open_drain=("/INT",))
chip("mcp23017", "MCP23017", INTERFACES,
     "GPB0 GPB1 GPB2 GPB3 GPB4 GPB5 GPB6 GPB7 VDD VSS NC SCL SDA NC A0 A1 A2 /RESET INTB INTA GPA0 GPA1 GPA2 GPA3 GPA4 GPA5 GPA6 GPA7",
     package="DIP-28", inputs=("SCL", "A0", "A1", "A2", "/RESET"),
     io=tuple(f"GP{bank}{pin}" for bank in "AB" for pin in range(8)) + ("SDA",))
chip("24lc256", "24LC256", INTERFACES, "A0 A1 A2 VSS SDA SCL WP VCC", package="DIP-8",
     inputs=("A0", "A1", "A2", "SCL", "WP"), io=("SDA",))


def mcu(kind, name, family, signals):
    labels = signals.split()
    io = tuple(label for label in labels if label.startswith(("PA", "PB", "PC", "PD", "GP", "RA", "RB", "RC", "RD", "RE")))
    chip(kind, name, family, signals, package=f"PDIP-{len(labels)}", io=io,
         inputs=("MCLR", "RE3/MCLR", "RESET", "OSC1", "CLKIN"))


for size in (25, 45, 85):
    mcu(f"attiny{size}", f"ATtiny{size}", AVR, "PB5/RESET PB3/XTAL1 PB4/XTAL2 GND PB0/MOSI PB1/MISO PB2/SCK VCC")
for size in (24, 44, 84):
    mcu(f"attiny{size}a", f"ATtiny{size}A", AVR,
        "VCC PB0/XTAL1 PB1/XTAL2 PB3/RESET PB2/INT0 PA7 PA6/MOSI PA5/MISO PA4/SCK PA3 PA2 PA1 PA0 GND")
AVR_DIP28 = (
    "PC6/RESET PD0/RXD PD1/TXD PD2/INT0 PD3/INT1 PD4 VCC GND PB6/XTAL1 PB7/XTAL2 PD5 PD6 PD7 PB0 "
    "PB1 PB2/SS PB3/MOSI PB4/MISO PB5/SCK AVCC AREF GND PC0/ADC0 PC1/ADC1 PC2/ADC2 PC3/ADC3 PC4/SDA PC5/SCL"
)
for kind, name in (("atmega8a", "ATmega8A"), ("atmega168pa", "ATmega168PA"), ("atmega328p", "ATmega328P")):
    mcu(kind, name, AVR, AVR_DIP28)
AVR_DIP40 = (
    "PB0 PB1 PB2 PB3 PB4/SS PB5/MOSI PB6/MISO PB7/SCK RESET VCC GND XTAL2 XTAL1 PD0/RXD PD1/TXD PD2/INT0 PD3/INT1 PD4 PD5 PD6 "
    "PD7 PC0/SCL PC1/SDA PC2/TCK PC3/TMS PC4/TDO PC5/TDI PC6 PC7 AVCC GND AREF PA7/ADC7 PA6/ADC6 PA5/ADC5 PA4/ADC4 PA3/ADC3 PA2/ADC2 PA1/ADC1 PA0/ADC0"
)
for size in (16, 32):
    mcu(f"atmega{size}a", f"ATmega{size}A", AVR, AVR_DIP40)
mcu("pic12f675", "PIC12F675", PIC, "VDD GP5/OSC1 GP4/OSC2 GP3/MCLR GP2/AN2 GP1/ICSPCLK GP0/ICSPDAT VSS")
mcu("pic16f84a", "PIC16F84A", PIC, "RA2 RA3 RA4/T0CKI MCLR VSS RB0/INT RB1 RB2 RB3 RB4 RB5 RB6/ICSPCLK RB7/ICSPDAT VDD OSC2 OSC1 RA0 RA1")
mcu("pic16f628a", "PIC16F628A", PIC, "RA2 RA3 RA4/T0CKI RA5/MCLR VSS RB0/INT RB1/RX RB2/TX RB3/CCP1 RB4/PGM RB5 RB6/ICSPCLK RB7/ICSPDAT VDD RA6/OSC2 RA7/OSC1 RA0 RA1")
mcu("pic16f877a", "PIC16F877A", PIC,
    "MCLR RA0/AN0 RA1/AN1 RA2/AN2 RA3/AN3 RA4/T0CKI RA5/AN4 RE0/AN5 RE1/AN6 RE2/AN7 VDD VSS OSC1 OSC2 RC0 RC1/CCP2 RC2/CCP1 RC3/SCK RD0 RD1 "
    "RD2 RD3 RC4/SDI RC5/SDO RC6/TX RC7/RX RD4 RD5 RD6 RD7 VSS VDD RB0/INT RB1 RB2 RB3/PGM RB4 RB5 RB6/ICSPCLK RB7/ICSPDAT")
mcu("pic18f4550", "PIC18F4550", PIC,
    "RE3/MCLR RA0/AN0 RA1/AN1 RA2/AN2 RA3/AN3 RA4/T0CKI RA5/AN4 RE0/AN5 RE1/AN6 RE2/AN7 VDD VSS OSC1 RA6/OSC2 RC0 RC1/CCP2 RC2/CCP1 VUSB RD0 RD1 "
    "RD2 RD3 RC4/D− RC5/D+ RC6/TX RC7/RX RD4 RD5 RD6 RD7 VSS VDD RB0/INT0 RB1/INT1 RB2/INT2 RB3 RB4 RB5/PGM RB6/PGC RB7/PGD")

from .catalog_esp32 import ESP32_FOOTPRINT_DEFAULTS, register_esp32
from .catalog_mcu_avr_pic import MCU_AVR_PIC_DEFAULTS, register_mcu_avr_pic
from .catalog_stm32 import STM32_CHIP_DEFAULTS, register_stm32
from .catalog_stm32_boards import STM32_BOARD_DEFAULTS, register_stm32_boards

register_mcu_avr_pic(chip)
register_esp32(chip)
register_stm32(chip)
register_stm32_boards(chip)
MCU_FOOTPRINT_DEFAULTS = {
    **MCU_AVR_PIC_DEFAULTS,
    **ESP32_FOOTPRINT_DEFAULTS,
    **STM32_CHIP_DEFAULTS,
    **STM32_BOARD_DEFAULTS,
}
