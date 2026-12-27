import re


FIVE_VOLT_BOARDS = {"uno", "uno_r4_minima", "mega_2560", "leonardo", "nano"}
THREE_VOLT_BOARDS = {"esp32_devkitc_v4", "esp32s3_devkitc", "esp32c3_devkitm"}
FIXED_RAILS = {"3V3": 3.3, "3V3_1": 3.3, "3V3_2": 3.3, "5V": 5., "5V_1": 5., "5V_2": 5.}
VOLTAGE_LABEL = re.compile(r"\+?(\d+(?:[.,]\d+)?)\s*V(?:([0-9]+))?", re.IGNORECASE)


def voltage_label(value):
    match = VOLTAGE_LABEL.fullmatch(value.strip())
    if not match:
        return None
    number, suffix = match.groups()
    if suffix and any(mark in number for mark in ".,"):
        return None
    return float(f"{number}.{suffix}" if suffix else number.replace(",", "."))


def supply_voltage(part, pin):
    if part.kind == "ground":
        return 0.
    if part.kind == "vcc" or part.kind == "battery" and pin.key == "1":
        return voltage_label(part.value)
    if pin.role == "power_out" and part.kind in FIVE_VOLT_BOARDS:
        if pin.key.startswith("5V"):
            return 5.
        return FIXED_RAILS.get(pin.key)
    if part.kind == "raspberry_pi_40":
        return {"1": 3.3, "17": 3.3, "2": 5., "4": 5.}.get(pin.key)
    if part.kind in {"raspberry_pico", "raspberry_pico_2"} and pin.key == "36":
        return 3.3
    if part.kind in {"lm7805", "lm7809", "lm7812"} and pin.role == "power_out":
        return float(part.kind[-2:])
    if part.kind == "ams1117_33" and pin.role == "power_out":
        return 3.3
    return None


def logic_voltage(part, pin):
    """Nominal I/O domain for the documented fixed-voltage symbols."""
    if pin.role not in {"input", "output", "bidirectional", "open_drain"}:
        return None
    if part.kind in FIVE_VOLT_BOARDS and re.fullmatch(r"[DA]\d+|SDA|SCL", pin.key):
        return 5.
    if part.kind in THREE_VOLT_BOARDS and pin.key.startswith("GPIO"):
        return 3.3
    if part.kind == "esp8266_esp01s" and pin.key in {"GPIO0", "GPIO2", "RXD", "TXD"}:
        return 3.3
    if part.kind == "esp8266_esp12f" and int(pin.key) in {4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22}:
        return 3.3
    if part.kind == "raspberry_pi_40" and " GPIO" in pin.label:
        return 3.3
    if part.kind in {"raspberry_pico", "raspberry_pico_2"} and re.search(r" GP\d+", pin.label):
        return 3.3
    return None


def has_internal_pullup(part, pin):
    return part.kind == "raspberry_pi_40" and pin.key in {"3", "5"}
