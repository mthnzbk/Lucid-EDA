from ..project import Project
from .model import Endpoint, Schematic


def _usb_c_power_template() -> Project:
    sheet = Schematic()
    v5 = sheet.place("vcc", (-192, -96))
    v5.value = "5V"
    reg = sheet.place("ams1117_33", (0, 0))
    c_in = sheet.place("capacitor", (-96, 64))
    c_in.value = "100 nF"
    c_out = sheet.place("capacitor", (128, 64))
    c_out.value = "10 uF"
    r_led = sheet.place("resistor", (224, 0))
    r_led.value = "330 Ω"
    led = sheet.place("led", (320, 0))
    gnd = sheet.place("ground", (0, 144))

    sheet.connect_route(Endpoint(v5.ref, "1"), Endpoint(reg.ref, "3"), ())
    sheet.connect_route(Endpoint(v5.ref, "1"), Endpoint(c_in.ref, "1"), ())
    sheet.connect_route(Endpoint(reg.ref, "1"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(c_in.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(reg.ref, "2"), Endpoint(c_out.ref, "1"), ())
    sheet.connect_route(Endpoint(reg.ref, "2"), Endpoint(r_led.ref, "1"), ())
    sheet.connect_route(Endpoint(r_led.ref, "2"), Endpoint(led.ref, "1"), ())
    sheet.connect_route(Endpoint(c_out.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(led.ref, "2"), Endpoint(gnd.ref, "1"), ())
    return Project(sheet)


def _stm32_minimal_template() -> Project:
    sheet = Schematic()
    mcu = sheet.place("stm32f401ccu6", (0, 0))
    v33 = sheet.place("vcc", (-240, -144))
    v33.value = "3.3V"
    gnd = sheet.place("ground", (-240, 160))
    cap = sheet.place("capacitor", (-240, 0))
    cap.value = "100 nF"
    xtal = sheet.place("crystal", (240, -96))
    xtal.value = "25 MHz"
    swd = sheet.place("header_1x4", (240, 96))
    r_led = sheet.place("resistor", (-240, 224))
    r_led.value = "470 Ω"
    led = sheet.place("led", (-128, 224))

    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(mcu.ref, "1"), ())
    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(cap.ref, "1"), ())
    sheet.connect_route(Endpoint(cap.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(mcu.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(mcu.ref, "49"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(mcu.ref, "5"), Endpoint(xtal.ref, "1"), ())
    sheet.connect_route(Endpoint(mcu.ref, "6"), Endpoint(xtal.ref, "2"), ())
    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(swd.ref, "1"), ())
    sheet.connect_route(Endpoint(mcu.ref, "22"), Endpoint(swd.ref, "2"), ())
    sheet.connect_route(Endpoint(mcu.ref, "23"), Endpoint(swd.ref, "3"), ())
    sheet.connect_route(Endpoint(swd.ref, "4"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(mcu.ref, "14"), Endpoint(r_led.ref, "1"), ())
    sheet.connect_route(Endpoint(r_led.ref, "2"), Endpoint(led.ref, "1"), ())
    sheet.connect_route(Endpoint(led.ref, "2"), Endpoint(gnd.ref, "1"), ())
    return Project(sheet)


def _esp32_sensor_template() -> Project:
    sheet = Schematic()
    esp = sheet.place("esp32_s3_wroom_1", (-80, 0))
    oled = sheet.place("oled_ssd1306", (224, 0))
    v33 = sheet.place("vcc", (-240, -144))
    v33.value = "3.3V"
    gnd = sheet.place("ground", (-240, 144))
    r_scl = sheet.place("resistor", (80, -112))
    r_scl.value = "4.7 kΩ"
    r_sda = sheet.place("resistor", (80, -48))
    r_sda.value = "4.7 kΩ"

    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(esp.ref, "2"), ())
    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(oled.ref, "VCC"), ())
    sheet.connect_route(Endpoint(esp.ref, "1"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(oled.ref, "GND"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(r_scl.ref, "1"), ())
    sheet.connect_route(Endpoint(v33.ref, "1"), Endpoint(r_sda.ref, "1"), ())
    sheet.connect_route(Endpoint(esp.ref, "12"), Endpoint(oled.ref, "SCL"), ())
    sheet.connect_route(Endpoint(r_scl.ref, "2"), Endpoint(oled.ref, "SCL"), ())
    sheet.connect_route(Endpoint(esp.ref, "13"), Endpoint(oled.ref, "SDA"), ())
    sheet.connect_route(Endpoint(r_sda.ref, "2"), Endpoint(oled.ref, "SDA"), ())
    return Project(sheet)


def _uno_shield_template() -> Project:
    sheet = Schematic()
    uno = sheet.place("uno", (0, 0))
    btn = sheet.place("button", (-224, 0))
    pot = sheet.place("potentiometer", (-224, 128))
    r_led = sheet.place("resistor", (224, 0))
    r_led.value = "330 Ω"
    led = sheet.place("led", (320, 0))
    gnd = sheet.place("ground", (0, 224))

    sheet.connect_route(Endpoint(uno.ref, "3V3"), Endpoint(pot.ref, "1"), ())
    sheet.connect_route(Endpoint(pot.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(pot.ref, "3"), Endpoint(uno.ref, "A0"), ())
    sheet.connect_route(Endpoint(uno.ref, "D2"), Endpoint(btn.ref, "1"), ())
    sheet.connect_route(Endpoint(btn.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(uno.ref, "D13"), Endpoint(r_led.ref, "1"), ())
    sheet.connect_route(Endpoint(r_led.ref, "2"), Endpoint(led.ref, "1"), ())
    sheet.connect_route(Endpoint(led.ref, "2"), Endpoint(gnd.ref, "1"), ())
    sheet.connect_route(Endpoint(uno.ref, "GND_POWER_1"), Endpoint(gnd.ref, "1"), ())
    return Project(sheet)


PROJECT_TEMPLATES = {
    "USB-C 5V → 3.3V Güç Katı (AMS1117 + LED)": _usb_c_power_template,
    "STM32F401 Minimum Sistem (SWD + Kristal + LED)": _stm32_minimal_template,
    "ESP32-S3 Sensör Kartı (OLED + I²C Pull-up)": _esp32_sensor_template,
    "Arduino Uno Shield Tabanı (Buton + Pot + LED)": _uno_shield_template,
}
