from dataclasses import dataclass

from .catalog import DISPLAY_ART


@dataclass(frozen=True)
class DisplayTrace:
    name: str
    art: tuple[str, int, int]
    frames: tuple[frozenset | tuple[str, ...], ...]


def led_connections(kind):
    art = DISPLAY_ART.get(kind)
    if art is None:
        return
    mode, width, height = art
    if kind.startswith("sevenseg_"):
        common_anode = kind.endswith("_anode")
        for index in range(width):
            common = f"DIG{index + 1}"
            for segment in (*"ABCDEFG", "DP"):
                anode, cathode = (common, segment) if common_anode else (segment, common)
                yield (index, segment), anode, cathode
        if height:
            yield "colon", "COL_A", "COL_K"
    elif mode == "matrix":
        for row in range(height):
            for col in range(width):
                yield (row, col), f"ROW{row + 1}", f"COL{col + 1}"


SSD1306_EXAMPLE = "00 AE 20 00 21 08 17 22 02 02 AF\n40 00 7E 11 11 7E 00 7F 49 49 36 00 7F 40 40 40 00"
TM1637_EXAMPLE = "40\nC0 06 DB 4F 66\n8F"


def oled_pixels(source):
    """Replay SSD1306 write transfers beginning with a command or data control byte."""
    if len(source) > 24_000:
        raise ValueError("OLED test verisi çok uzun.")
    try:
        transfers = [bytes.fromhex(line) for line in source.splitlines() if line.strip()]
    except ValueError as error:
        raise ValueError("Her satıra boşlukla ayrılmış iki basamaklı onaltılık baytlar girin.") from error
    if not transfers:
        raise ValueError("Gösterilecek OLED verisi bulunamadı.")
    return oled_transfers(transfers)


def oled_transfers(transfers):
    ram = [bytearray(128) for _ in range(8)]
    enabled, inverse, entire_on = False, False, False
    mirror_x, mirror_y = False, False
    mode, col, page, start_line, offset = 2, 0, 0, 0, 0
    first_col, last_col, first_page, last_page = 0, 127, 0, 7
    command_lengths = {
        0x20: 1, 0x21: 2, 0x22: 2, 0x23: 1, 0x26: 6, 0x27: 6, 0x29: 5, 0x2A: 5,
        0x81: 1, 0x8D: 1, 0xA3: 2, 0xA8: 1, 0xD3: 1, 0xD5: 1, 0xD6: 1,
        0xD9: 1, 0xDA: 1, 0xDB: 1,
    }
    for transfer in transfers:
        control, *payload = transfer
        if control == 0x40:
            for value in payload:
                ram[page][col] = value
                if mode == 1:
                    page += 1
                    if page > last_page:
                        page = first_page
                        col = first_col if col >= last_col else col + 1
                elif mode == 0:
                    col += 1
                    if col > last_col:
                        col = first_col
                        page = first_page if page >= last_page else page + 1
                else:
                    col = (col + 1) % 128
            continue
        if control != 0x00:
            raise ValueError("OLED test satırı 00 (komut) veya 40 (piksel verisi) ile başlamalı.")
        index = 0
        while index < len(payload):
            command = payload[index]
            length = command_lengths.get(command, 0)
            args = payload[index + 1:index + length + 1]
            if len(args) != length:
                raise ValueError(f"OLED komutunun parametreleri eksik · {command:02X}")
            index += length + 1
            if command == 0x20:
                mode = args[0] & 3
            elif command in (0x21, 0x22):
                first, last = args
                limit = 127 if command == 0x21 else 7
                if not 0 <= first <= last <= limit:
                    raise ValueError(f"OLED adres aralığı geçersiz · {command:02X}")
                if command == 0x21:
                    col = first_col = first
                    last_col = last
                else:
                    page = first_page = first
                    last_page = last
            elif 0xB0 <= command <= 0xB7:
                page = command & 7
            elif 0x00 <= command <= 0x0F:
                col = (col & 0x70) | command
            elif 0x10 <= command <= 0x17:
                col = ((command & 7) << 4) | (col & 0x0F)
            elif 0x40 <= command <= 0x7F:
                start_line = command & 0x3F
            elif command == 0xD3:
                offset = args[0] & 0x3F
            elif command in (0xAE, 0xAF):
                enabled = command == 0xAF
            elif command in (0xA6, 0xA7):
                inverse = command == 0xA7
            elif command in (0xA4, 0xA5):
                entire_on = command == 0xA5
            elif command in (0xA0, 0xA1):
                mirror_x = command == 0xA1
            elif command in (0xC0, 0xC8):
                mirror_y = command == 0xC8
    if not enabled:
        return frozenset()
    pixels = set()
    for y in range(64):
        source_y = (y + start_line - offset) % 64
        page, bit = divmod(source_y, 8)
        for x in range(128):
            on = (ram[page][x] >> bit) & 1
            if entire_on or bool(on) != inverse:
                pixels.add((63 - y if mirror_y else y, 127 - x if mirror_x else x))
    return frozenset(pixels)


def tm1637_segments(source):
    if len(source) > 2000:
        raise ValueError("TM1637 test verisi çok uzun.")
    try:
        transfers = [bytes.fromhex(line) for line in source.splitlines() if line.strip()]
    except ValueError as error:
        raise ValueError("Her satıra boşlukla ayrılmış iki basamaklı onaltılık baytlar girin.") from error
    return tm1637_transfers(transfers)


def tm1637_transfers(transfers):
    registers = bytearray(6)
    enabled, fixed = False, False
    for command, *payload in transfers:
        if command in (0x40, 0x44):
            fixed = command == 0x44
        elif 0x80 <= command <= 0x8F:
            enabled = bool(command & 8)
        elif 0xC0 <= command <= 0xC5:
            index = command - 0xC0
            for value in payload:
                if index >= len(registers):
                    raise ValueError("TM1637 ekran adresi aşıldı.")
                registers[index] = value
                index += not fixed
        else:
            raise ValueError(f"TM1637 test komutu desteklenmiyor · {command:02X}")
    if not enabled:
        return frozenset()
    segments = {(digit, key) for digit, value in enumerate(registers[:4]) for bit, key in enumerate("ABCDEFG")
                if value & (1 << bit)}
    if registers[1] & 0x80:
        segments.add("colon")
    return frozenset(segments)
