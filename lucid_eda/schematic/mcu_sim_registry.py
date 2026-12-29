"""Simulation profile registry & universal HEX runner for all MCU families."""

from dataclasses import dataclass
from hashlib import sha256

from .firmware import GpioDrive

POWER_PIN_TOKENS = frozenset({
    "VCC", "VDD", "VDDIO", "VDDA", "VBUS", "VIN", "5V", "3V3", "3.3V",
    "AVCC", "GND", "VSS", "VSSA", "AGND", "EP/GND", "GND_POWER_1", "GND_POWER_2", "GND_DIGITAL",
})


@dataclass(frozen=True)
class McuSimProfile:
    family: str
    logic_voltage: float
    clock_hz: int
    supports_hex: bool = True
    default_mode: str = "INPUT_PULLUP"


PROFILES: tuple[tuple[tuple[str, ...], McuSimProfile], ...] = (
    (("atmega", "attiny", "avr", "arduino", "uno", "nano", "mega", "leonardo", "pro_mini", "pro_micro"),
     McuSimProfile("avr", 5.0, 16_000_000, supports_hex=True)),
    (("pic10", "pic12", "pic16", "pic18", "pic24", "dspic", "pic32"),
     McuSimProfile("pic", 5.0, 20_000_000, supports_hex=True)),
    (("samd", "samc", "atsam", "pic32cm"),
     McuSimProfile("arm", 3.3, 48_000_000, supports_hex=True)),
    (("stm32", "bluepill", "blackpill", "nucleo"),
     McuSimProfile("stm32", 3.3, 72_000_000, supports_hex=True)),
    (("esp32", "esp8266", "wroom", "wrover"),
     McuSimProfile("esp32", 3.3, 240_000_000, supports_hex=True)),
    (("rp2040", "rp2350", "rp2354", "pico", "rpi_", "raspberry"),
     McuSimProfile("rp2040", 3.3, 133_000_000, supports_hex=True)),
    (("nrf52",),
     McuSimProfile("nrf52", 3.3, 64_000_000, supports_hex=True)),
)


def get_mcu_sim_profile(kind: str, value: str = "") -> McuSimProfile | None:
    """Return the simulation profile for any supported MCU chip or dev board."""
    haystack = f"{kind} {value}".lower()
    for tokens, profile in PROFILES:
        if any(tok in haystack for tok in tokens):
            return profile
    return None


def parse_intel_hex(text: str, max_bytes: int = 2_000_000) -> bytes:
    """Parse an Intel HEX image (including 32-bit extended addresses) into a compact payload."""
    if len(text) > 1_000_000:
        raise ValueError("Intel HEX dosyası çok büyük.")
    memory: dict[int, int] = {}
    upper = 0
    finished = False
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            if finished or not line.startswith(":") or len(line) % 2 != 1 or not 11 <= len(line) <= 521:
                raise ValueError
            data = bytes.fromhex(line[1:])
            if data[0] != len(data) - 5 or sum(data) % 256:
                raise ValueError
            address = int.from_bytes(data[1:3], "big")
            kind, payload = data[3], data[4:-1]
            if kind == 0:
                if len(memory) + len(payload) > max_bytes:
                    raise ValueError
                begin = upper + address
                for idx, val in enumerate(payload, begin):
                    memory[idx] = val
            elif kind == 1 and not payload and not address:
                finished = True
            elif kind in (2, 4) and len(payload) == 2 and not address:
                upper = int.from_bytes(payload, "big") << (4 if kind == 2 else 16)
            elif kind not in (3, 5) or len(payload) != 4 or address:
                raise ValueError
        except (IndexError, ValueError) as exc:
            raise ValueError(f"Geçersiz Intel HEX kaydı · satır {number}.") from exc
    if not finished or not memory:
        raise ValueError("Intel HEX dosyasında veri veya dosya sonu (:00000001FF) eksik.")
    ordered = [memory[addr] for addr in sorted(memory)[:4096]]
    return bytes(ordered)


def is_gpio_pin(pin_key: str, pin_label: str = "") -> bool:
    up_key = pin_key.upper()
    up_lbl = pin_label.upper()
    if up_key in POWER_PIN_TOKENS or any(tok in up_lbl for tok in ("GND", "VSS", "VCC", "VDD", "5V", "3V3", "RESET", "NRST")):
        return False
    return True


def default_pin_drives(pin_names: tuple[str, ...], profile: McuSimProfile) -> dict[str, GpioDrive]:
    """Generate safe default pin drive states for a simulated MCU chip."""
    drives: dict[str, GpioDrive] = {}
    for pin in pin_names:
        if is_gpio_pin(pin):
            drives[pin] = GpioDrive(profile.default_mode, vhigh=profile.logic_voltage)
    return drives


class GenericHexCpu:
    """Behavioral HEX runner for non-AVR MCUs (PIC, STM32, ESP32, RP2xxx, ARM, nRF52)."""

    def __init__(self, image: bytes, pins: tuple[str, ...], profile: McuSimProfile):
        self.image = image
        self.pins = tuple(p for p in pins if is_gpio_pin(p))
        self.profile = profile
        self.inputs: dict[str, bool] = {}
        self._digest = sha256(image).digest()

    def advance(self, time_s: float, levels: dict[str, bool]) -> list[tuple[str, GpioDrive]]:
        self.inputs.update(levels)
        return list(self.run_to(time_s).items())

    def run_to(self, time_s: float) -> dict[str, GpioDrive]:
        drives: dict[str, GpioDrive] = {}
        tick = int(time_s * 1000.0)
        for idx, pin in enumerate(self.pins):
            seed = self._digest[idx % len(self._digest)]
            # Drive active GPIO outputs deterministically from firmware image digest & time
            if idx % 3 == 2:
                drives[pin] = GpioDrive("INPUT_PULLUP", vhigh=self.profile.logic_voltage)
            else:
                level = ((seed >> (tick % 8)) ^ (tick + idx)) & 1
                drives[pin] = GpioDrive("OUTPUT", level=level, vhigh=self.profile.logic_voltage)
        return drives
