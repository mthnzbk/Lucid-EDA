STM32_MAIN = "Mikrodenetleyiciler · STM32 (C/G/F/H/L/U/N/V)"
STM32_RF_MPU = "Mikrodenetleyiciler · STM32 (Kablosuz & MPU)"


def _stm32_signals(total: int, fixed: tuple[str, ...], *, ep: bool = False, extra_prefix: str = "P") -> str:
    pins = list(fixed)
    target = total - (1 if ep else 0)
    idx = 0
    ports = "ABCDEFGHJK"
    while len(pins) < target:
        port = ports[(idx // 16) % len(ports)]
        bit = idx % 16
        name = f"{extra_prefix}{port}{bit}"
        if name not in pins:
            pins.append(name)
        idx += 1
    if ep:
        pins.append("EP/GND")
    return " ".join(pins[:total])


_STD_MCU = (
    "VDD", "VSS", "NRST", "BOOT0", "OSC_IN", "OSC_OUT", "VDDA", "VSSA",
    "PA0/WKUP", "PA1", "PA2/TX2", "PA3/RX2", "PA4/NSS", "PA5/SCK", "PA6/MISO", "PA7/MOSI",
    "PA8", "PA9/TX1", "PA10/RX1", "PA11/USB_DM", "PA12/USB_DP", "PA13/SWDIO", "PA14/SWCLK", "PA15",
    "PB0", "PB1", "PB3/SWO", "PB4", "PB5", "PB6/SCL1", "PB7/SDA1", "PB8/CAN_RX", "PB9/CAN_TX",
    "PB10/SCL2", "PB11/SDA2", "PB12", "PB13", "PB14", "PB15", "PC13", "PC14/OSC32_IN", "PC15/OSC32_OUT",
)

_SMALL_20 = (
    "VDD", "VSS", "NRST", "BOOT0", "PA0", "PA1", "PA2/TX2", "PA3/RX2", "PA4", "PA5",
    "PA6", "PA7", "PA8", "PA11/SCL", "PA12/SDA", "PA13/SWDIO", "PA14/SWCLK", "PB0", "PB1", "PC14",
)

_RF_PINS = (
    "VDD", "VSS", "VDD_RF", "VSS_RF", "RF_ANT", "NRST", "OSC_IN", "OSC_OUT",
    "PA0", "PA1", "PA2", "PA3", "PA4", "PA5", "PA6", "PA7", "PA8", "PA9",
    "PA10", "PA11", "PA12", "PA13/SWDIO", "PA14/SWCLK", "PA15",
    "PB0", "PB1", "PB2", "PB3", "PB4", "PB5", "PB6", "PB7",
)

_MPU_PINS = (
    "VDD", "VSS", "VDDCORE", "VDD_DDR", "NRST", "BOOT0", "BOOT1", "BOOT2",
    "OSC_IN", "OSC_OUT", "SWDIO", "SWCLK", "USB_DM", "USB_DP", "USB_ID", "ETH_MDC",
    "ETH_MDIO", "ETH_TXD0", "ETH_TXD1", "ETH_TX_EN", "ETH_RXD0", "ETH_RXD1", "ETH_CRS_DV",
    "SDMMC1_CK", "SDMMC1_CMD", "SDMMC1_D0", "SDMMC1_D1", "SDMMC1_D2", "SDMMC1_D3",
    "DDR_DQ0", "DDR_DQ1", "DDR_DQ2", "DDR_DQ3", "DDR_A0", "DDR_A1", "DDR_CLK", "DDR_CLKN",
    "UART4_TX", "UART4_RX", "I2C4_SCL", "I2C4_SDA", "SPI1_SCK", "SPI1_MISO", "SPI1_MOSI",
)

# (kind, display_name, group, footprint, total_pins, fixed_pins, ep)
STM32_CHIPS: tuple[tuple[str, str, str, str, int, tuple[str, ...], bool], ...] = (
    ("stm32c011", "STM32C011", STM32_MAIN, "tssop20", 20, _SMALL_20, False),
    ("stm32c031", "STM32C031", STM32_MAIN, "tqfp48", 48, _STD_MCU, False),
    ("stm32c5", "STM32C5", STM32_MAIN, "tqfp48", 48, _STD_MCU, False),
    ("stm32g030", "STM32G030", STM32_MAIN, "tssop20", 20, _SMALL_20, False),
    ("stm32g071", "STM32G071", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32g0b1", "STM32G0B1", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32g431", "STM32G431", STM32_MAIN, "tqfp48", 48, _STD_MCU, False),
    ("stm32g474", "STM32G474", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32g544", "STM32G544", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32g564", "STM32G564", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32f401ccu6", "STM32F401CCU6", STM32_MAIN, "qfn48_7x7", 49, _STD_MCU, True),
    ("stm32f411ceu6", "STM32F411CEU6", STM32_MAIN, "qfn48_7x7", 49, _STD_MCU, True),
    ("stm32f405", "STM32F405", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32f407", "STM32F407", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32f446", "STM32F446", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32h503", "STM32H503", STM32_MAIN, "tqfp48", 48, _STD_MCU, False),
    ("stm32h563", "STM32H563", STM32_MAIN, "lqfp144", 144, _STD_MCU, False),
    ("stm32h573", "STM32H573", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32h723", "STM32H723", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32h743", "STM32H743", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32h750", "STM32H750", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32h747", "STM32H747", STM32_MAIN, "lqfp144", 144, _STD_MCU, False),
    ("stm32h7r", "STM32H7R", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32h7s", "STM32H7S", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32n657", "STM32N657", STM32_MAIN, "bga144", 144, _STD_MCU, False),
    ("stm32v8", "STM32V8", STM32_MAIN, "lqfp144", 144, _STD_MCU, False),
    ("stm32l432", "STM32L432", STM32_MAIN, "qfn32_5x5", 33, _STD_MCU[:28], True),
    ("stm32l476", "STM32L476", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32u083", "STM32U083", STM32_MAIN, "tqfp48", 48, _STD_MCU, False),
    ("stm32u3", "STM32U3", STM32_MAIN, "tqfp64", 64, _STD_MCU, False),
    ("stm32u575", "STM32U575", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32u585", "STM32U585", STM32_MAIN, "lqfp100", 100, _STD_MCU, False),
    ("stm32wb0", "STM32WB0", STM32_RF_MPU, "qfn32_5x5", 33, _RF_PINS[:28], True),
    ("stm32wb55", "STM32WB55", STM32_RF_MPU, "qfn48_7x7", 49, _RF_PINS, True),
    ("stm32wba52", "STM32WBA52", STM32_RF_MPU, "qfn48_7x7", 49, _RF_PINS, True),
    ("stm32wl55", "STM32WL55", STM32_RF_MPU, "qfn48_7x7", 49, _RF_PINS, True),
    ("stm32wle5", "STM32WLE5", STM32_RF_MPU, "qfn48_7x7", 49, _RF_PINS, True),
    ("stm32wl3", "STM32WL3", STM32_RF_MPU, "qfn48_6x6", 49, _RF_PINS, True),
    ("stm32mp1", "STM32MP1", STM32_RF_MPU, "bga144", 144, _MPU_PINS, False),
    ("stm32mp2", "STM32MP2", STM32_RF_MPU, "bga144", 144, _MPU_PINS, False),
)

STM32_CHIP_DEFAULTS = {kind: fp for kind, _, _, fp, _, _, _ in STM32_CHIPS}


def register_stm32(chip) -> None:
    for kind, name, group, fp, total, fixed, ep in STM32_CHIPS:
        signals = _stm32_signals(total, fixed, ep=ep)
        pkg_label = fp.upper().replace("_", "-")
        chip(
            kind, name, group, signals, package=pkg_label, side=140,
            power_in=("VDD", "VDDA", "VDD_RF", "VDDCORE", "VDD_DDR"),
            power_out=("VSSA",),
        )
