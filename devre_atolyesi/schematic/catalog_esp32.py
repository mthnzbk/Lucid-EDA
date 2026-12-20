ESP32_CHIPS = "Mikrodenetleyiciler · ESP32 (Çipler)"
ESP32_MODULES = "Kablosuz modüller · ESP32"


def _qfn_pins(total: int, prefix_pins: list[str], gpio_start: int = 0) -> str:
    pins = list(prefix_pins)
    idx = gpio_start
    while len(pins) < total - 2:
        pins.append(f"GPIO{idx}")
        idx += 1
    while len(pins) < total:
        pins.append("GND")
    pins.append("EP/GND")
    return " ".join(pins)


ESP32_D0WD_PINS = _qfn_pins(48, [
    "VDDA1", "LNA_IN", "VDD3P3_1", "VDD3P3_2", "SENSOR_VP", "SENSOR_CAPP", "SENSOR_CAPN", "SENSOR_VN",
    "CHIP_PU", "VDET_1", "VDET_2", "32K_XP", "32K_XN", "GPIO25", "GPIO26", "GPIO27",
    "MTMS", "MTDI", "VDD3P3_RTC", "MTCK", "MTDO", "GPIO2", "GPIO0", "GPIO4",
    "GPIO16", "VDD_SDIO", "GPIO17", "SD_DATA_2", "SD_DATA_3", "SD_CMD", "SD_CLK", "SD_DATA_0",
    "SD_DATA_1", "GPIO5", "GPIO18", "GPIO23", "VDD3P3_CPU", "GPIO19", "GPIO22", "U0RXD",
    "U0TXD", "GPIO21", "VDDA2", "XTAL_N", "XTAL_P", "VDDA3",
])
ESP32_S3_PINS = _qfn_pins(56, [
    "LNA_IN", "VDD3P3_1", "VDD3P3_2", "CHIP_PU", "GPIO0", "GPIO1", "GPIO2", "GPIO3",
    "GPIO4", "GPIO5", "GPIO6", "GPIO7", "GPIO8", "GPIO9", "GPIO10", "GPIO11",
    "GPIO12", "GPIO13", "GPIO14", "VDD3P3_RTC", "XTAL_32K_P", "XTAL_32K_N", "GPIO17", "GPIO18",
    "GPIO19/USB_D-", "GPIO20/USB_D+", "GPIO21", "SPICS1", "VDD_SPI", "SPIHD", "SPIWP", "SPICS0",
    "SPICLK", "SPIQ", "SPID", "GPIO33", "GPIO34", "GPIO35", "GPIO36", "GPIO37",
    "GPIO38", "GPIO39", "GPIO40", "GPIO41", "GPIO42", "GPIO43/U0TXD", "GPIO44/U0RXD", "GPIO45",
    "GPIO46", "VDD3P3_CPU", "XTAL_N", "XTAL_P", "VDDA1", "VDDA2",
])
ESP32_C3_PINS = _qfn_pins(32, [
    "LNA_IN", "VDD3P3_1", "VDD3P3_2", "GPIO0", "GPIO1", "GPIO2", "GPIO3", "CHIP_PU",
    "GPIO4", "GPIO5", "GPIO6", "GPIO7", "VDD3P3_RTC", "GPIO8", "GPIO9", "GPIO10",
    "VDD3P3_CPU", "GPIO18/USB_D-", "GPIO19/USB_D+", "GPIO20/U0RXD", "GPIO21/U0TXD",
    "SPICS1", "VDD_SPI", "SPIHD", "SPIWP", "SPICS0", "SPICLK", "SPIQ", "SPID", "XTAL_N", "XTAL_P",
])
ESP32_C6_PINS = _qfn_pins(40, [
    "LNA_IN", "VDD3P3_1", "VDD3P3_2", "CHIP_PU", "GPIO0", "GPIO1", "GPIO2", "GPIO3",
    "GPIO4", "GPIO5", "GPIO6", "GPIO7", "VDDPST1", "GPIO8", "GPIO9", "GPIO10",
    "GPIO11", "GPIO12/USB_D-", "GPIO13/USB_D+", "GPIO14", "GPIO15", "GPIO16/U0TXD", "GPIO17/U0RXD",
    "GPIO18", "GPIO19", "GPIO20", "GPIO21", "GPIO22", "GPIO23", "SPICS0", "SPICLK", "SPIQ", "SPID",
    "VDD_SPI", "VDDPST2", "XTAL_N", "XTAL_P", "VDDA",
])

WROOM_32E_PINS = (
    "GND1 3V3 EN SENSOR_VP SENSOR_VN IO34 IO35 IO32 IO33 IO25 IO26 IO27 IO14 IO12 "
    "GND2 IO13 SD2 SD3 CMD CLK SD0 SD1 IO15 IO2 "
    "IO0 IO4 IO16 IO17 IO5 IO18 IO19 NC1 IO21 RXD0 TXD0 IO22 IO23 GND3 EP/GND"
)
WROOM_S3_PINS = (
    "GND1 3V3 EN IO4 IO5 IO6 IO7 IO15 IO16 IO17 IO18 IO8 IO19/USB- IO20/USB+ "
    "IO3 IO46 IO9 IO10 IO11 IO12 IO13 IO14 IO47 IO21 IO48 "
    "IO45 IO0 IO35 IO36 IO37 IO38 IO39 IO40 IO41 IO42 RXD0 TXD0 IO2 IO1 GND2 EP/GND"
)
WROOM_C3_02_PINS = (
    "3V3 EN IO4 IO5 IO6 IO7 IO8 IO9 GND1 "
    "IO10 IO20/RX IO21/TX IO18/USB- IO19/USB+ IO3 IO2 IO1 IO0 EP/GND"
)
WROOM_C6_PINS = (
    "GND1 3V3 EN IO0 IO1 IO2 IO3 IO4 IO5 IO6 IO7 IO8 "
    "IO9 IO12/USB- IO13/USB+ IO14 IO15 IO18 IO19 IO20 IO21 IO22 "
    "IO23 TXD0 RXD0 IO11 IO10 NC1 NC2 NC3 NC4 NC5 NC6 GND2 EP/GND"
)
MINI_36_PINS = _qfn_pins(36, [
    "GND1", "GND2", "3V3", "EN", "IO0", "IO1", "IO2", "IO3", "IO4", "IO5", "IO6", "IO7",
    "IO8", "IO9", "IO10", "IO11", "IO12", "IO13", "IO14", "IO15", "IO18", "IO19", "IO20", "IO21",
], gpio_start=22)
MINI_35_PINS = _qfn_pins(35, [
    "GND1", "3V3", "EN", "IO0", "IO1", "IO2", "IO3", "IO4", "IO5", "IO6", "IO7",
    "IO8", "IO9", "IO10", "IO18", "IO19", "IO20/RX", "IO21/TX",
], gpio_start=11)
MINI_S3_PINS = _qfn_pins(41, [
    "GND1", "GND2", "3V3", "EN", "IO0", "IO1", "IO2", "IO3", "IO4", "IO5", "IO6", "IO7",
    "IO8", "IO9", "IO10", "IO11", "IO12", "IO13", "IO14", "IO15", "IO16", "IO17", "IO18",
    "IO19/USB-", "IO20/USB+", "IO21", "IO35", "IO36", "IO37", "IO38", "IO39", "IO40",
    "IO41", "IO42", "IO43/TX", "IO44/RX", "IO45", "IO46", "IO47", "IO48",
])


ESP32_FOOTPRINT_DEFAULTS: dict[str, str] = {
    "esp32_d0wd_v3": "qfn48_5x5",
    "esp32_s2": "qfn56_7x7",
    "esp32_s3": "qfn56_7x7",
    "esp32_s31": "qfn56_7x7",
    "esp32_c2": "qfn24_4x4",
    "esp8684": "qfn24_4x4",
    "esp32_c3": "qfn32_5x5",
    "esp8685": "qfn28_4x4",
    "esp32_c5": "qfn48_6x6",
    "esp32_c6": "qfn40_5x5",
    "esp32_c61": "qfn32_4x4",
    "esp32_h2": "qfn32_4x4",
    "esp32_h4": "qfn40_5x5",
    "esp32_h21": "qfn32_4x4",
    "esp32_p4": "qfn64_8x8",
    "esp32_e22": "qfn56_7x7",
    "esp32_pico_d4": "qfn48_7x7",
    "esp32_pico_v3_02": "qfn48_7x7",
    "esp32_wroom_32e": "esp32_wroom_32e",
    "esp32_wroom_32ue": "esp32_wroom_32ue",
    "esp32_s3_wroom_1": "esp32_s3_wroom_1",
    "esp32_s3_wroom_1u": "esp32_s3_wroom_1u",
    "esp32_s3_mini_1": "esp32_s3_mini_1",
    "esp8684_mini_1": "esp8684_mini_1",
    "esp32_c3_wroom_02": "esp32_c3_wroom_02",
    "esp32_c3_mini_1": "esp32_c3_mini_1",
    "esp32_c5_wroom_1": "esp32_c5_wroom_1",
    "esp32_c6_wroom_1": "esp32_c6_wroom_1",
    "esp32_c6_mini_1": "esp32_c6_mini_1",
    "esp32_h2_mini_1": "esp32_h2_mini_1",
}


def register_esp32(chip):
    chip_defs = (
        ("esp32_d0wd_v3", "ESP32-D0WD-V3", "QFN-48", ESP32_D0WD_PINS),
        ("esp32_s2", "ESP32-S2", "QFN-56", ESP32_S3_PINS),
        ("esp32_s3", "ESP32-S3", "QFN-56", ESP32_S3_PINS),
        ("esp32_s31", "ESP32-S31", "QFN-56", ESP32_S3_PINS),
        ("esp32_c2", "ESP32-C2", "QFN-24", _qfn_pins(24, ["LNA_IN", "VDD3P3", "CHIP_PU", "XTAL_N", "XTAL_P"])),
        ("esp8684", "ESP8684", "QFN-24", _qfn_pins(24, ["LNA_IN", "VDD3P3", "CHIP_PU", "XTAL_N", "XTAL_P"])),
        ("esp32_c3", "ESP32-C3", "QFN-32", ESP32_C3_PINS),
        ("esp8685", "ESP8685", "QFN-28", _qfn_pins(28, ["LNA_IN", "VDD3P3", "CHIP_PU", "XTAL_N", "XTAL_P"])),
        ("esp32_c5", "ESP32-C5", "QFN-48", _qfn_pins(48, ["LNA_IN", "VDD3P3", "CHIP_PU", "XTAL_N", "XTAL_P"])),
        ("esp32_c6", "ESP32-C6", "QFN-40", ESP32_C6_PINS),
        ("esp32_c61", "ESP32-C61", "QFN-32", ESP32_C3_PINS),
        ("esp32_h2", "ESP32-H2", "QFN-32", ESP32_C3_PINS),
        ("esp32_h4", "ESP32-H4", "QFN-40", ESP32_C6_PINS),
        ("esp32_h21", "ESP32-H21", "QFN-32", ESP32_C3_PINS),
        ("esp32_p4", "ESP32-P4", "QFN-64", _qfn_pins(64, ["VDD3P3", "CHIP_PU", "XTAL_N", "XTAL_P", "USB_DM", "USB_DP"])),
        ("esp32_e22", "ESP32-E22", "QFN-56", ESP32_S3_PINS),
        ("esp32_pico_d4", "ESP32-PICO-D4", "QFN-48", ESP32_D0WD_PINS),
        ("esp32_pico_v3_02", "ESP32-PICO-V3-02", "LGA-48", ESP32_D0WD_PINS),
    )
    for kind, name, pkg, pins in chip_defs:
        chip(kind, name, ESP32_CHIPS, pins, package=pkg, side=144, inputs=("CHIP_PU",))

    mod_defs = (
        ("esp32_wroom_32e", "ESP32-WROOM-32E", "38+EP", WROOM_32E_PINS),
        ("esp32_wroom_32ue", "ESP32-WROOM-32UE", "38+EP, U.FL", WROOM_32E_PINS),
        ("esp32_s3_wroom_1", "ESP32-S3-WROOM-1", "40+EP", WROOM_S3_PINS),
        ("esp32_s3_wroom_1u", "ESP32-S3-WROOM-1U", "40+EP, U.FL", WROOM_S3_PINS),
        ("esp32_s3_mini_1", "ESP32-S3-MINI-1", "LGA-41+EP", MINI_S3_PINS),
        ("esp8684_mini_1", "ESP8684-MINI-1", "LGA-35+EP", MINI_35_PINS),
        ("esp32_c3_wroom_02", "ESP32-C3-WROOM-02", "18+EP", WROOM_C3_02_PINS),
        ("esp32_c3_mini_1", "ESP32-C3-MINI-1", "LGA-36+EP", MINI_36_PINS),
        ("esp32_c5_wroom_1", "ESP32-C5-WROOM-1", "34+EP", WROOM_C6_PINS),
        ("esp32_c6_wroom_1", "ESP32-C6-WROOM-1", "34+EP", WROOM_C6_PINS),
        ("esp32_c6_mini_1", "ESP32-C6-MINI-1", "LGA-36+EP", MINI_36_PINS),
        ("esp32_h2_mini_1", "ESP32-H2-MINI-1", "LGA-36+EP", MINI_36_PINS),
    )
    for kind, name, pkg, pins in mod_defs:
        chip(kind, name, ESP32_MODULES, pins, package=pkg, side=144, inputs=("EN",))
