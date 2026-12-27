"""ATmega328P machine code for Uno pin and Timer0 circuit experiments."""

from .firmware import GpioDrive, UNO_PINS


FLASH_SIZE = 32 * 1024
CLOCK_HZ = 16_000_000
MAX_CYCLES = 2_000_000
AVR_PINS = tuple(UNO_PINS.values())
PORTS = ((0x29, tuple(f"D{i}" for i in range(8))),
         (0x23, tuple(f"D{i}" for i in range(8, 14))),
         (0x26, tuple(f"A{i}" for i in range(6))))


def read_hex(text):
    if len(text) > 200_000:
        raise ValueError("Intel HEX dosyası çok büyük.")
    memory, upper, finished = {}, 0, False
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
                begin = upper + address
                if begin + len(payload) > FLASH_SIZE:
                    raise ValueError
                for index, value in enumerate(payload, begin):
                    if index in memory and memory[index] != value:
                        raise ValueError
                    memory[index] = value
            elif kind == 1 and not payload and not address:
                finished = True
            elif kind in (2, 4) and len(payload) == 2 and not address:
                upper = int.from_bytes(payload, "big") << (4 if kind == 2 else 16)
            elif kind not in (3, 5) or len(payload) != 4 or address:
                raise ValueError
        except (IndexError, ValueError) as error:
            raise ValueError(f"Geçersiz Intel HEX kaydı · satır {number}.") from error
    if not finished or 0 not in memory or 1 not in memory:
        raise ValueError("Intel HEX dosyasında sıfırlama vektörü veya dosya sonu eksik.")
    result = bytearray(b"\xff" * (max(memory) + 1))
    for address, value in memory.items():
        result[address] = value
    return bytes(result)


def signed(value, bits):
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


class UnoCpu:
    def __init__(self, flash):
        self.flash = flash
        self.data = bytearray(0x900)
        self.cycles = self.pc = self.timer_cycle = self.timer_count = 0
        self.inputs = {}
        self.calls = []

    def timer(self):
        div = (0, 1, 8, 64, 256, 1024, 0, 0)[self.data[0x45] & 7]
        return (self.timer_count + ((self.cycles - self.timer_cycle) // div if div else 0)) & 0xff

    def pwm(self, pin):
        if pin not in ("D5", "D6") or self.data[0x44] & 3 != 3 or self.data[0x45] & 8:
            return None
        com = (self.data[0x44] >> (4 if pin == "D5" else 6)) & 3
        if com not in (2, 3):
            return None
        compare = self.data[0x48 if pin == "D5" else 0x47]
        high = self.timer() <= compare
        return int(high if com == 2 else not high)

    def pin_drives(self):
        for io, pins in PORTS:
            ddr, port = self.data[io + 1], self.data[io + 2]
            for bit, pin in enumerate(pins):
                level = (port >> bit) & 1
                if ddr & (1 << bit):
                    pwm = self.pwm(pin)
                    yield pin, GpioDrive("OUTPUT", level if pwm is None else pwm)
                else:
                    yield pin, GpioDrive("INPUT_PULLUP" if level else "INPUT")

    def read(self, address):
        for io, pins in PORTS:
            if io == address:
                drives = dict(self.pin_drives())
                return sum((1 << bit) for bit, pin in enumerate(pins)
                           if (drives[pin].level if drives[pin].mode == "OUTPUT"
                               else self.inputs.get(pin, drives[pin].mode == "INPUT_PULLUP")))
        return self.timer() if address == 0x46 else self.data[address]

    def write(self, address, value):
        for io, _ in PORTS:
            if io == address:
                self.data[io + 2] ^= value
                return
        if address == 0x45:
            self.timer_count, self.timer_cycle = self.timer(), self.cycles
        elif address == 0x46:
            self.timer_count, self.timer_cycle = value, self.cycles
        elif address == 0x6e and value:
            raise ValueError("AVR modeli Timer0 kesmelerini desteklemiyor.")
        self.data[address] = value

    def opcode(self, pc):
        if not 0 <= 2 * pc < len(self.flash) - 1:
            raise ValueError(f"AVR programı geçersiz komut adresine ulaştı · 0x{2 * pc:04X}.")
        return self.flash[2 * pc] | self.flash[2 * pc + 1] << 8

    def skip(self):
        following = self.opcode(self.pc)
        length = 2 if following & 0xFE0E in (0x940C, 0x940E) or following & 0xFE0F in (0x9000, 0x9200) else 1
        self.pc += length
        return length + 1

    def flags(self, value, overflow=False):
        negative = bool(value & 0x80)
        self.data[0x5f] = ((self.data[0x5f] & 0xE1) | (value == 0) << 1 | negative << 2
                           | overflow << 3 | (negative ^ overflow) << 4)

    def step(self):
        address = self.pc
        op = self.opcode(address)
        self.pc += 1
        elapsed = 1
        d = (op >> 4) & 31
        r = (op & 15) | ((op >> 5) & 16)
        if op == 0:
            pass
        elif op & 0xF000 == 0xE000:
            self.data[16 + (d & 15)] = ((op >> 4) & 0xf0) | (op & 15)
        elif op & 0xF000 in (0xC000, 0xD000):
            if op & 0x1000:
                if len(self.calls) >= 64:
                    raise ValueError("AVR çağrı yığını sınırı aşıldı.")
                self.calls.append(self.pc)
            self.pc += signed(op & 0xfff, 12)
            elapsed = 3 if op & 0x1000 else 2
        elif op & 0xFE0E == 0x940C:
            self.pc = self.opcode(self.pc) | ((op & 0x1f0) << 13) | ((op & 1) << 16)
            elapsed = 3
        elif op == 0x9508 and self.calls:
            self.pc = self.calls.pop()
            elapsed = 4
        elif op & 0xFF00 in (0x9800, 0x9900, 0x9A00, 0x9B00):
            io, mask = 0x20 + ((op >> 3) & 31), 1 << (op & 7)
            value = self.read(io)
            if op & 0x100:
                if bool(value & mask) == bool(op & 0x200):
                    elapsed = self.skip()
            else:
                self.write(io, value | mask if op & 0x200 else value & ~mask)
                elapsed = 2
        elif op & 0xF800 in (0xB000, 0xB800):
            io = 0x20 + (op & 15) + ((op >> 5) & 0x30)
            if op & 0x0800:
                self.write(io, self.data[d])
            else:
                self.data[d] = self.read(io)
        elif op & 0xFE0F in (0x9000, 0x9200):
            location = self.opcode(self.pc)
            self.pc += 1
            if not 0 <= location < len(self.data):
                raise ValueError(f"AVR veri adresi kapsam dışında · 0x{location:04X}.")
            if op & 0x200:
                self.write(location, self.data[d])
            else:
                self.data[d] = self.read(location)
            elapsed = 2
        elif op & 0xFE0F in (0x9403, 0x940A):
            increment = op & 15 == 3
            value = (self.data[d] + (1 if increment else -1)) & 255
            self.data[d] = value
            self.flags(value, value == (128 if increment else 127))
        elif op & 0xFC00 in (0x2400, 0x2C00):
            if op & 0x0800:
                self.data[d] = self.data[r]
            else:
                self.data[d] ^= self.data[r]
                self.flags(self.data[d])
        elif op & 0xFC00 in (0xF000, 0xF400):
            present = bool(self.data[0x5f] & (1 << (op & 7)))
            if present != bool(op & 0x400):
                self.pc += signed((op >> 3) & 127, 7)
                elapsed = 2
        elif op in (0x9478, 0x94F8):
            self.data[0x5f] = (self.data[0x5f] | 128) if op == 0x9478 else self.data[0x5f] & 127
        else:
            raise ValueError(f"Desteklenmeyen AVR komutu · 0x{op:04X}, flash adresi 0x{2 * address:04X}.")
        self.cycles += elapsed

    def advance(self, time, inputs):
        target = round(time * CLOCK_HZ)
        if target > MAX_CYCLES:
            raise ValueError(f"Uno HEX simülasyonu en fazla {MAX_CYCLES / CLOCK_HZ * 1000:g} ms çalıştırılabilir.")
        self.inputs = inputs
        while self.cycles < target:
            self.step()
        return self.pin_drives()


def demo_hex():
    words, labels, jumps = [], {}, []

    def label(name):
        labels[name] = len(words)

    def branch(op, name, bits=12, shift=0):
        jumps.append((len(words), op, name, bits, shift))
        words.append(0)

    def ldi(register, value):
        words.append(0xE000 | (value & 0xF0) << 4 | (register - 16) << 4 | (value & 15))

    def out(io, register):
        words.append(0xB800 | (io & 0x30) << 5 | register << 4 | (io & 15))

    def bit(op, io, index):
        words.append(op | io << 3 | index)

    def show(value):
        bit(0x9800, 5, 0)  # PORTB, D8 latch
        for shift in range(7, -1, -1):
            bit(0x9A00 if value & (1 << shift) else 0x9800, 5, 1)
            branch(0xD000, "pause")
            bit(0x9A00, 5, 2)
            branch(0xD000, "pause")
            bit(0x9800, 5, 2)
        bit(0x9A00, 5, 0)

    ldi(16, 7)
    out(4, 16)  # DDRB outputs D8, D9, D10
    bit(0x9A00, 0x0a, 5)  # DDRD output D5
    bit(0x9A00, 0x0b, 2)  # PORTD pullup D2
    ldi(16, 3)
    out(0x24, 16)  # TCCR0A Fast PWM mode, compare pin detached
    out(0x25, 16)  # TCCR0B clock /64
    ldi(16, 127)
    out(0x28, 16)  # OCR0B 50% duty cycle
    show(0x06)
    label("press")
    bit(0x9900, 9, 2)  # PIND, skip if button held low
    branch(0xC000, "press")
    ldi(16, 0x23)
    out(0x24, 16)  # Connect non-inverting OC0B to D5
    show(0x5B)
    label("release")
    bit(0x9B00, 9, 2)
    branch(0xC000, "release")
    ldi(16, 3)
    out(0x24, 16)
    label("done")
    branch(0xC000, "done")

    label("pause")
    ldi(18, 3)
    label("outer")
    ldi(17, 250)
    label("inner")
    words.append(0x940A | 17 << 4)
    branch(0xF401, "inner", 7, 3)  # BRNE
    words.append(0x940A | 18 << 4)
    branch(0xF401, "outer", 7, 3)
    words.append(0x9508)

    for index, opcode, name, bits, shift in jumps:
        words[index] = opcode | (((labels[name] - index - 1) & ((1 << bits) - 1)) << shift)
    flash = b"".join(word.to_bytes(2, "little") for word in words)
    lines = []
    for address in range(0, len(flash), 16):
        chunk = flash[address:address + 16]
        row = bytes((len(chunk), address >> 8, address & 255, 0)) + chunk
        lines.append(":" + (row + bytes((-sum(row) & 255,))).hex().upper())
    return "\n".join((*lines, ":00000001FF"))
