STM32_BOARDS = "Geliştirme kartları · STM32"


def _board_signals(total: int, fixed: tuple[str, ...]) -> str:
    pins = list(fixed)
    idx = 0
    ports = "ABCDEFGH"
    while len(pins) < total:
        name = f"P{ports[(idx // 16) % len(ports)]}{idx % 16}"
        if name not in pins:
            pins.append(name)
        idx += 1
    return " ".join(pins[:total])


_WEACT_40 = (
    "VBAT", "PC13", "PC14", "PC15", "NRST", "PA0", "PA1", "PA2", "PA3", "PA4",
    "PA5", "PA6", "PA7", "PB0", "PB1", "PB2", "PB10", "3V3_1", "GND1", "5V",
    "GND2", "3V3_2", "PA15", "PB3", "PB4", "PB5", "PB6", "PB7", "PB8", "PB9",
    "PB12", "PB13", "PB14", "PB15", "PA8", "PA9", "PA10", "PA11", "PA12", "BOOT0",
)

_WEACT_44 = (*_WEACT_40[:38], "PA13/SWDIO", "PA14/SWCLK", "PD0", "PD1", "PE0", "BOOT0")

_NUCLEO_64 = (
    "IOREF", "NRST", "3V3", "5V", "GND1", "GND2", "VIN",
    "A0/PA0", "A1/PA1", "A2/PA4", "A3/PB0", "A4/PC1", "A5/PC0",
    "D0/RX", "D1/TX", "D2/PA10", "D3/PB3", "D4/PB5", "D5/PB4", "D6/PB10", "D7/PA8",
    "D8/PA9", "D9/PC7", "D10/PB6", "D11/PA7", "D12/PA6", "D13/PA5", "GND3", "AVDD", "D14/SDA", "D15/SCL",
    "PC13/BTN", "PC14", "PC15", "PB12", "PB13", "PB14", "PB15",
)

_NUCLEO_144 = (
    "IOREF", "NRST", "3V3", "5V", "GND1", "GND2", "VIN", "E5V",
    "A0", "A1", "A2", "A3", "A4", "A5", "D0/RX", "D1/TX", "D2", "D3", "D4", "D5",
    "D6", "D7", "D8", "D9", "D10", "D11", "D12", "D13", "D14/SDA", "D15/SCL",
    "ETH_TXD0", "ETH_TXD1", "ETH_RXD0", "ETH_RXD1", "ETH_CRS", "USB_DM", "USB_DP", "SWDIO", "SWCLK",
)

_PORTENTA_28 = (
    "5V", "3V3", "VIN", "GND1", "GND2", "RESET", "AREF",
    "A0", "A1", "A2", "A3", "A4", "A5", "A6",
    "D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7",
    "D8/MOSI", "D9/SCK", "D10/MISO", "D11/SDA", "D12/SCL", "D13/RX",
)

_BTT_OCTOPUS_48 = (
    "VIN_24V", "GND_PWR", "5V", "3V3", "MOTOR_0_EN", "MOTOR_0_STEP", "MOTOR_0_DIR", "MOTOR_0_UART",
    "MOTOR_1_EN", "MOTOR_1_STEP", "MOTOR_1_DIR", "MOTOR_1_UART",
    "HE0", "HE1", "BED_OUT", "FAN0", "FAN1", "FAN2", "TH0", "TH1", "TB",
    "STOP_X", "STOP_Y", "STOP_Z", "PROBE", "BLTOUCH_PWM", "CAN_H", "CAN_L",
    "SPI_SCK", "SPI_MOSI", "SPI_MISO", "EXP1_1", "EXP1_2", "EXP2_1", "EXP2_2", "USB_C",
)

_BTT_SKR_36 = (
    "VIN_24V", "GND_PWR", "5V", "3V3", "X_EN", "X_STEP", "X_DIR", "Y_EN", "Y_STEP", "Y_DIR",
    "Z_EN", "Z_STEP", "Z_DIR", "E0_EN", "E0_STEP", "E0_DIR",
    "HE0", "HBED", "FAN0", "FAN1", "TH0", "TB", "X_STOP", "Y_STOP", "Z_STOP", "PROBE",
)

STM32_BOARD_SPECS: tuple[tuple[str, str, str, int, tuple[str, ...]], ...] = (
    ("weact_blackpill_f401", "WeAct Black Pill (STM32F401CCU6)", "weact_40", 40, _WEACT_40),
    ("weact_blackpill_f411", "WeAct Black Pill (STM32F411CEU6)", "weact_40", 40, _WEACT_40),
    ("weact_minih7_743", "WeAct MiniSTM32H7 (STM32H743VIT6)", "weact_44", 44, _WEACT_44),
    ("weact_minih7_750", "WeAct MiniSTM32H7 (STM32H750VBT6)", "weact_44", 44, _WEACT_44),
    ("weact_g431", "WeAct STM32G431CBU6", "weact_40", 40, _WEACT_40),
    ("weact_g0b1", "WeAct STM32G0B1", "weact_40", 40, _WEACT_40),
    ("nucleo_c031c6", "NUCLEO-C031C6", "nucleo_64", 38, _NUCLEO_64),
    ("nucleo_g071rb", "NUCLEO-G071RB", "nucleo_64", 38, _NUCLEO_64),
    ("nucleo_g474re", "NUCLEO-G474RE", "nucleo_64", 38, _NUCLEO_64),
    ("nucleo_f446re", "NUCLEO-F446RE", "nucleo_64", 38, _NUCLEO_64),
    ("nucleo_h563zi", "NUCLEO-H563ZI", "nucleo_144", 72, _NUCLEO_144),
    ("nucleo_h743zi", "NUCLEO-H743ZI", "nucleo_144", 72, _NUCLEO_144),
    ("nucleo_l476rg", "NUCLEO-L476RG", "nucleo_64", 38, _NUCLEO_64),
    ("nucleo_u575zi_q", "NUCLEO-U575ZI-Q", "nucleo_144", 72, _NUCLEO_144),
    ("nucleo_wb55rg", "NUCLEO-WB55RG", "nucleo_64", 38, _NUCLEO_64),
    ("stm32f407g_disc1", "STM32F407G-DISC1", "stm32_disc_50", 50, _NUCLEO_144),
    ("stm32f746g_disco", "STM32F746G-DISCO", "stm32_disco_32", 32, _NUCLEO_64[:32]),
    ("stm32h747i_disco", "STM32H747I-DISCO", "stm32_disco_32", 32, _NUCLEO_64[:32]),
    ("arduino_portenta_h7", "Arduino Portenta H7", "portenta_h7_28", 28, _PORTENTA_28),
    ("btt_octopus", "BTT Octopus", "btt_octopus_48", 48, _BTT_OCTOPUS_48),
    ("btt_skr", "BTT SKR", "btt_skr_36", 36, _BTT_SKR_36),
)

STM32_BOARD_DEFAULTS = {kind: fp for kind, _, fp, _, _ in STM32_BOARD_SPECS}


def register_stm32_boards(chip) -> None:
    for kind, name, _, total, fixed in STM32_BOARD_SPECS:
        chip(
            kind, name, STM32_BOARDS, _board_signals(total, fixed), side=140,
            power_in=("5V", "VIN", "VIN_24V", "E5V"),
            power_out=("3V3", "3V3_1", "3V3_2"),
        )
