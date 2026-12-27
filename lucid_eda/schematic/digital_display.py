from dataclasses import dataclass
import re

from .catalog import DISPLAY_ART
from .display_simulation import oled_transfers, tm1637_transfers


CHARACTER_LCDS = frozenset(kind for kind, art in DISPLAY_ART.items() if art[0] == "lcd")
DIGITAL_DISPLAYS = frozenset({"oled_ssd1306", "tm1637", "nokia_5110"}) | CHARACTER_LCDS
SSD_ADDRESS = 0x3C
LCD_ADDRESS = 0x27


@dataclass(frozen=True)
class Pattern:
    period: float
    high: float
    levels: tuple[int, ...]

    def at(self, time: float) -> float:
        last = len(self.levels) - 1
        index = last if time >= last * self.period else min(last, int(time / self.period + 1e-9))
        return self.levels[index] * self.high


def write_waveform(transfers, *, lsb_first=False):
    states = [(1, 1)]
    for transfer in transfers:
        states.append((1, 0))
        for byte in transfer:
            shifts = range(8) if lsb_first else range(7, -1, -1)
            for shift in shifts:
                bit = (byte >> shift) & 1
                states.extend(((0, bit), (1, bit)))
            # Ideal test source supplies a ninth clock and a low ACK sample.
            states.extend(((0, 0), (1, 0)))
        states.extend(((0, 0), (1, 0), (1, 1)))
    return states


class SerialWrites:
    def __init__(self, lsb_first=False):
        self.previous = (1, 1)
        self.message = None
        self.bits = self.byte = 0
        self.lsb_first = lsb_first

    def feed(self, clock, data):
        before_clock, before_data = self.previous
        self.previous = (clock, data)
        if clock == before_clock == 1 and data != before_data:
            finished = self.message if self.message and self.bits <= 1 else None
            self.message = [] if data == 0 else None
            self.bits = self.byte = 0
            return bytes(finished) if finished else None
        if self.message is not None and not before_clock and clock:
            if self.bits == 8:
                if data:
                    finished = bytes(self.message)
                    self.message = None
                    return finished or None
                self.message.append(self.byte)
                self.bits = self.byte = 0
            else:
                self.byte = self.byte | (data << self.bits) if self.lsb_first else (self.byte << 1) | data
                self.bits += 1
        return None


class CharacterLCD:
    def __init__(self, width, rows):
        self.width = width
        self.starts = (0, 0x40, width, 0x40 + width)[:rows]
        self.ram = [" "] * 128
        self.address = self.shift = 0
        self.increment, self.enabled = True, False
        self.shift_on_write = self.cgram = False
        self.four_bit = False
        self.high_nibble = None

    def write_nibble(self, value, data):
        if not self.four_bit:
            self.write(value << 4, data)
        elif self.high_nibble is None:
            self.high_nibble = value, data
        else:
            first, was_data = self.high_nibble
            self.high_nibble = None
            if was_data == data:
                self.write((first << 4) | value, data)

    def advance(self, delta):
        address = self.address + delta
        if self.address == 0x27 and delta == 1:
            address = 0x40
        elif self.address == 0x67 and delta == 1:
            address = 0
        elif self.address == 0x40 and delta == -1:
            address = 0x27
        elif self.address == 0 and delta == -1:
            address = 0x67
        self.address = address & 0x7F

    def write(self, value, data):
        if data:
            delta = 1 if self.increment else -1
            if self.cgram:
                self.address = (self.address + delta) & 0x3F
            else:
                self.ram[self.address] = chr(value) if 0x20 <= value <= 0x7E else "·"
                self.advance(delta)
                if self.shift_on_write:
                    self.shift += delta
        elif value == 1:
            self.ram[:] = [" "] * 128
            self.address = self.shift = 0
            self.cgram = False
            self.increment = True
        elif value & 0xFE == 2:
            self.address = self.shift = 0
            self.cgram = False
        elif value & 0xFC == 4:
            self.increment, self.shift_on_write = bool(value & 2), bool(value & 1)
        elif value & 0xF8 == 8:
            self.enabled = bool(value & 4)
        elif value & 0xF0 == 0x10:
            delta = 1 if value & 4 else -1
            if value & 8:
                self.shift -= delta
            else:
                self.advance(delta)
        elif value & 0xE0 == 0x20:
            self.four_bit = not bool(value & 0x10)
        elif value & 0xC0 == 0x40:
            self.cgram = True
            self.address = value & 0x3F
        elif value & 0x80:
            self.cgram = False
            self.address = value & 0x7F

    def frame(self):
        return tuple(
            "".join(self.ram[(start & 0x40) + ((start & 0x3F) + i + self.shift) % 40]
                    for i in range(self.width)) if self.enabled else " " * self.width
            for start in self.starts
        )


class NokiaLCD:
    def __init__(self):
        self.ram = [bytearray(84) for _ in range(6)]
        self.column = self.bank = self.control = 0
        self.vertical = self.extended = False
        self.asleep = True

    def write(self, value, data):
        if data:
            self.ram[self.bank][self.column] = value
            if self.vertical:
                self.bank = (self.bank + 1) % 6
                if not self.bank:
                    self.column = (self.column + 1) % 84
            else:
                self.column = (self.column + 1) % 84
                if not self.column:
                    self.bank = (self.bank + 1) % 6
        elif value & 0xF8 == 0x20:
            self.asleep = bool(value & 4)
            self.vertical = bool(value & 2)
            self.extended = bool(value & 1)
        elif not self.extended:
            if value & 0x80 and (value & 0x7F) < 84:
                self.column = value & 0x7F
            elif value & 0xF8 == 0x40 and (value & 7) < 6:
                self.bank = value & 7
            elif value & 0xFA == 0x08:
                self.control = value & 5

    def frame(self):
        if self.asleep or not self.control:
            return frozenset()
        return frozenset(
            (y, x) for y in range(48) for x in range(84)
            if self.control == 1 or bool(self.ram[y // 8][x] & (1 << (y % 8))) != (self.control == 5)
        )


def hex_transfers(source, title):
    if len(source) > 24_000:
        raise ValueError(f"{title} test verisi çok uzun.")
    try:
        transfers = [bytes.fromhex(line) for line in source.splitlines() if line.strip()]
    except ValueError as error:
        raise ValueError("Her satıra boşlukla ayrılmış iki basamaklı onaltılık baytlar girin.") from error
    if not transfers:
        raise ValueError(f"Gösterilecek {title} verisi bulunamadı.")
    return transfers


def lcd_test_frame(kind, source):
    _, width, height = DISPLAY_ART[kind]
    receiver = NokiaLCD() if kind == "nokia_5110" else CharacterLCD(width, height)
    for control, *payload in hex_transfers(source, "LCD"):
        if control not in (0, 0x40):
            raise ValueError("LCD test satırı 00 (komut) veya 40 (veri) ile başlamalı.")
        for byte in payload:
            receiver.write(byte, bool(control))
    return receiver.frame()


def connection_pins(kind):
    if kind == "tm1637":
        return "VCC", "GND", ("CLK", "DIO")
    if kind == "nokia_5110":
        return "VCC", "GND", ("CLK", "DIN", "DC", "SCE", "RST")
    if kind in CHARACTER_LCDS and not kind.endswith("_i2c"):
        return "2", "1", ("4", "5", "6", "11", "12", "13", "14")
    return "VCC", "GND", ("SCL", "SDA")


def device_address(kind, value):
    suffix = re.search(r"@(?:0x)?([\da-f]{2})\s*$", value, re.IGNORECASE)
    if suffix:
        return int(suffix[1], 16)
    return SSD_ADDRESS if kind == "oled_ssd1306" else LCD_ADDRESS


def oled_transaction(payload):
    groups = []
    cursor = 0
    while cursor < len(payload):
        control = payload[cursor]
        if control & 0x3F or cursor + 1 >= len(payload):
            raise ValueError("SSD1306 kontrol baytı geçersiz.")
        stop = cursor + 2 if control & 0x80 else len(payload)
        kind = control & 0x40
        if groups and groups[-1][0] == kind:
            groups[-1].extend(payload[cursor + 1:stop])
        else:
            groups.append(bytearray((kind,)) + payload[cursor + 1:stop])
        cursor = stop
    return groups


def display_frames(kind, value, states, is_wide=False):
    """Read thresholded circuit samples in connection_pins order."""
    _, width, height = DISPLAY_ART[kind]
    serial = SerialWrites(lsb_first=kind == "tm1637")
    lcd = CharacterLCD(width, height) if kind in CHARACTER_LCDS else None
    nokia = NokiaLCD() if kind == "nokia_5110" else None
    address = device_address(kind, value)
    transactions = []
    output = blank = lcd.frame() if lcd else frozenset()
    prior, expander = None, 0
    bits = byte = 0
    frames = []
    for pins in states:
        if pins is None:
            if prior is not None:
                serial = SerialWrites(lsb_first=kind == "tm1637")
                if lcd:
                    lcd = CharacterLCD(width, height)
                if nokia:
                    nokia = NokiaLCD()
                transactions.clear()
                expander = bits = byte = 0
                prior = None
                output = blank
            frames.append(blank)
            continue
        if nokia:
            clock, data, dc, select, reset = pins
            if not reset:
                if prior is None or prior[4]:
                    nokia = NokiaLCD()
                    output = blank
                bits = byte = 0
            elif select:
                bits = byte = 0
            elif prior is not None and not prior[0] and clock:
                byte = (byte << 1) | data
                bits += 1
                if bits == 8:
                    nokia.write(byte, dc)
                    output = nokia.frame()
                    bits = byte = 0
        elif lcd and not kind.endswith("_i2c"):
            if prior is not None and prior[2] and not pins[2] and not pins[1]:
                data = pins[3:]
                byte = sum(bit << i for i, bit in enumerate(data))
                if is_wide and not lcd.four_bit:
                    lcd.write(byte, pins[0])
                else:
                    lcd.write_nibble(byte >> 4 if is_wide else byte, pins[0])
                output = lcd.frame()
        elif (message := serial.feed(*pins)) is not None:
            initial_count = len(transactions)
            try:
                if kind == "tm1637":
                    transactions.append(message)
                    output = tm1637_transfers(transactions)
                elif message[0] == (address << 1) and len(message) > 1:
                    if lcd:
                        for port in message[1:]:
                            if expander & 4 and not port & 4 and not port & 2:
                                lcd.write_nibble(port >> 4, bool(port & 1))
                            expander = port
                        output = lcd.frame()
                    else:
                        transactions.extend(oled_transaction(message[1:]))
                        output = oled_transfers(transactions)
            except ValueError:
                # Signal traces may contain incomplete or malformed writes.
                del transactions[initial_count:]
        prior = pins
        frames.append(output)
    return tuple(frames)
