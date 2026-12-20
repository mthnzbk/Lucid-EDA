from dataclasses import dataclass
import re


UNO_PINS = {str(i): f"D{i}" for i in range(14)} | {f"A{i}": f"A{i}" for i in range(6)}
PWM_FREQUENCIES = {"3": 490, "5": 980, "6": 980, "9": 490, "10": 490, "11": 490}
COMMAND = re.compile(r"(pinMode|digitalWrite|analogWrite|delay|delayMicroseconds|shiftOut)\s*\(([^()]*)\)\s*;?")
CONDITION = re.compile(r"if\s*\(\s*digitalRead\s*\(\s*(\w+)\s*\)\s*(==|!=)\s*(HIGH|LOW|1|0)\s*\)\s*(.+)")
HIGH_LEVELS = {"HIGH", "1"}


@dataclass(frozen=True)
class GpioDrive:
    mode: str
    level: int = 0
    frequency: int = 0

    def at(self, time, started):
        if self.mode == "INPUT_PULLUP":
            return 5., 1 / 30_000.
        if self.mode == "INPUT":
            return 0., 1e-9
        if self.frequency and 0 < self.level < 255:
            phase = (max(0., time - started) * self.frequency) % 1.
            high = phase < self.level / 255.
        else:
            high = self.level > 0
        return 5. if high else 0., 1 / 50.


@dataclass(frozen=True)
class FirmwareAction:
    time: float
    pin: str
    drive: GpioDrive
    when: tuple[str, bool] | None = None


@dataclass(frozen=True)
class FirmwareProgram:
    pins: tuple[str, ...]
    actions: tuple[FirmwareAction, ...]


def firmware_notes(sheet):
    programs = {}
    for note in sheet.notes.values():
        header, _, body = note.text.strip().partition("\n")
        match = re.fullmatch(r"FW\s+([A-Za-z][A-Za-z0-9_]*)", header.strip(), re.IGNORECASE)
        if not match:
            continue
        ref = match[1].upper()
        part = sheet.components.get(ref)
        if part is None or part.kind != "uno":
            raise ValueError(f"FW {ref} için bu sayfada bir Uno R3 bulunamadı.")
        if ref in programs:
            raise ValueError(f"{ref} için birden fazla FW notu var.")
        programs[ref] = body
    return programs


def compile_firmware(ref, body):
    if len(body) > 16_000 or len(body.splitlines()) > 240:
        raise ValueError(f"FW {ref} en fazla 240 satır ve 16.000 karakter içerebilir.")
    modes = {}
    actions = []
    now = 0

    def error(message):
        return ValueError(f"FW {ref}, satır {line_number} · {message}")

    def emit(pin, drive, when=None):
        actions.append(FirmwareAction(now / 1_000_000, UNO_PINS[pin], drive, when))

    def write(pin, value, frequency=0, when=None):
        if modes.get(pin) != "OUTPUT":
            raise error(f"Önce pinMode({pin}, OUTPUT) girin.")
        emit(pin, GpioDrive("OUTPUT", value, frequency), when)

    for line_number, line in enumerate(body.splitlines(), 2):
        line = line.partition("//")[0].strip()
        if not line:
            continue
        when = None
        if condition := CONDITION.fullmatch(line):
            pin, operator, level, line = condition.groups()
            if modes.get(pin) not in {"INPUT", "INPUT_PULLUP"}:
                raise error(f"digitalRead({pin}) için pini INPUT veya INPUT_PULLUP olarak tanımlayın.")
            when = UNO_PINS[pin], (level in HIGH_LEVELS) == (operator == "==")
        match = COMMAND.fullmatch(line)
        if not match:
            raise error("Komut desteklenmiyor.")
        command, arguments = match[1], tuple(item.strip() for item in match[2].split(","))
        if when and command not in {"digitalWrite", "analogWrite"}:
            raise error("digitalRead koşulundan sonra digitalWrite veya analogWrite kullanın.")
        match command, arguments:
            case "pinMode", (pin, ("OUTPUT" | "INPUT" | "INPUT_PULLUP") as mode) if pin in UNO_PINS:
                if modes.get(pin) != mode:
                    modes[pin] = mode
                    emit(pin, GpioDrive(mode))
            case "digitalWrite", (pin, ("HIGH" | "LOW" | "1" | "0") as level):
                write(pin, int(level in HIGH_LEVELS), when=when)
            case "analogWrite", (pin, amount) if re.fullmatch(r"[0-9]{1,3}", amount):
                if pin not in PWM_FREQUENCIES or int(amount) > 255:
                    raise error("analogWrite için 3, 5, 6, 9, 10 veya 11 pinini ve 0–255 arası değer kullanın.")
                write(pin, int(amount), PWM_FREQUENCIES[pin], when=when)
            case ("delay" | "delayMicroseconds"), (amount,) if re.fullmatch(r"[0-9]{1,8}", amount):
                now += int(amount) * (1000 if command == "delay" else 1)
            case "shiftOut", (data, clock, ("MSBFIRST" | "LSBFIRST") as order, byte) if re.fullmatch(r"(?:0x[0-9a-fA-F]{1,2}|[0-9]{1,3})", byte):
                value = int(byte, 16 if byte.startswith("0x") else 10)
                if value > 255 or data == clock:
                    raise error("shiftOut için ayrı veri ve saat pinleri ile 0–255 arası bayt kullanın.")
                write(clock, 0)
                for bit in (range(7, -1, -1) if order == "MSBFIRST" else range(8)):
                    write(data, (value >> bit) & 1)
                    now += 150
                    write(clock, 1)
                    now += 150
                    write(clock, 0)
            case _:
                raise error("Komutun parametrelerini kontrol edin.")
    if not modes:
        raise ValueError(f"FW {ref} en az bir pin tanımlamalı.")
    return FirmwareProgram(tuple(UNO_PINS[pin] for pin in modes), tuple(actions))
