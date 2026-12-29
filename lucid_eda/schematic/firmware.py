from dataclasses import dataclass
import re


UNO_PINS = {str(i): f"D{i}" for i in range(14)} | {f"A{i}": f"A{i}" for i in range(6)}
PWM_FREQUENCIES = {"3": 490, "5": 980, "6": 980, "9": 490, "10": 490, "11": 490}
COMMAND = re.compile(r"(pinMode|digitalWrite|analogWrite|delay|delayMicroseconds|shiftOut)\s*\(([^()]*)\)\s*;?")
SERIAL_CMD = re.compile(r"Serial\.(begin|print|println)\s*\((.*)\)\s*;?")
CONDITION = re.compile(r"if\s*\(\s*digitalRead\s*\(\s*(\w+)\s*\)\s*(==|!=)\s*(HIGH|LOW|1|0)\s*\)\s*(.+)")
HIGH_LEVELS = {"HIGH", "1"}


@dataclass(frozen=True)
class GpioDrive:
    mode: str
    level: int = 0
    frequency: int = 0
    vhigh: float = 5.0

    def at(self, time, started):
        if self.mode == "INPUT_PULLUP":
            return self.vhigh, 1 / 30_000.
        if self.mode == "INPUT":
            return 0., 1e-9
        if self.frequency and 0 < self.level < 255:
            phase = (max(0., time - started) * self.frequency) % 1.
            high = phase < self.level / 255.
        else:
            high = self.level > 0
        return self.vhigh if high else 0., 1 / 50.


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
    serial_events: tuple[tuple[float, str], ...] = ()
    baud_rate: int = 9600


def resolve_mcu_pin(symbol, token: str) -> str | None:
    if symbol is None:
        return UNO_PINS.get(token)
    keys = {p.key for p in symbol.pins}
    if token in keys:
        return token
    if token in UNO_PINS and UNO_PINS[token] in keys:
        return UNO_PINS[token]
    upper = token.upper()
    for p in symbol.pins:
        lbl = p.label.upper()
        parts = {lbl, lbl.split("/")[0], *(tok.split("/")[0] for tok in lbl.split())}
        if p.key.upper() == upper or upper in parts:
            return p.key
    return None


def firmware_notes(sheet):
    programs = {}
    for note in sheet.notes.values():
        header, _, body = note.text.strip().partition("\n")
        match = re.fullmatch(r"FW\s+([A-Za-z][A-Za-z0-9_]*)", header.strip(), re.IGNORECASE)
        if not match:
            continue
        ref = match[1].upper()
        part = sheet.components.get(ref)
        if part is None or len(sheet.symbol(part.kind).pins) < 4:
            raise ValueError(f"FW {ref} için bu sayfada uygun bir mikrodenetleyici/kart bulunamadı.")
        if ref in programs:
            raise ValueError(f"{ref} için birden fazla FW notu var.")
        programs[ref] = body
    return programs


def compile_firmware(ref, body, symbol=None):
    if len(body) > 16_000 or len(body.splitlines()) > 240:
        raise ValueError(f"FW {ref} en fazla 240 satır ve 16.000 karakter içerebilir.")
    modes = {}
    resolved = {}
    actions = []
    serial_events = []
    baud_rate = 9600
    now = 0

    def error(message):
        return ValueError(f"FW {ref}, satır {line_number} · {message}")

    def pin_key(token):
        if token not in resolved:
            key = resolve_mcu_pin(symbol, token)
            if key is None:
                raise error(f"Bilinmeyen pin: {token}")
            resolved[token] = key
        return resolved[token]

    def emit(pin, drive, when=None):
        actions.append(FirmwareAction(now / 1_000_000, pin_key(pin), drive, when))

    def write(pin, value, frequency=0, when=None):
        if modes.get(pin) != "OUTPUT":
            raise error(f"Önce pinMode({pin}, OUTPUT) girin.")
        emit(pin, GpioDrive("OUTPUT", value, frequency), when)

    for line_number, line in enumerate(body.splitlines(), 2):
        line = line.partition("//")[0].strip()
        if not line:
            continue
        if ser := SERIAL_CMD.fullmatch(line):
            scmd, sarg = ser[1], ser[2].strip()
            if scmd == "begin" and re.fullmatch(r"[0-9]{3,7}", sarg):
                baud_rate = int(sarg)
            elif scmd in {"print", "println"}:
                text = sarg[1:-1] if len(sarg) >= 2 and sarg[0] in ('"', "'") and sarg[-1] == sarg[0] else sarg
                serial_events.append((now / 1_000_000, text + ("\n" if scmd == "println" else "")))
            else:
                raise error("Serial komutu geçersiz.")
            continue
        when = None
        if condition := CONDITION.fullmatch(line):
            pin, operator, level, line = condition.groups()
            if modes.get(pin) not in {"INPUT", "INPUT_PULLUP"}:
                raise error(f"digitalRead({pin}) için pini INPUT veya INPUT_PULLUP olarak tanımlayın.")
            when = pin_key(pin), (level in HIGH_LEVELS) == (operator == "==")
        match = COMMAND.fullmatch(line)
        if not match:
            raise error("Komut desteklenmiyor.")
        command, arguments = match[1], tuple(item.strip() for item in match[2].split(","))
        if when and command not in {"digitalWrite", "analogWrite"}:
            raise error("digitalRead koşulundan sonra digitalWrite veya analogWrite kullanın.")
        match command, arguments:
            case "pinMode", (pin, ("OUTPUT" | "INPUT" | "INPUT_PULLUP") as mode) if resolve_mcu_pin(symbol, pin) is not None:
                if modes.get(pin) != mode:
                    modes[pin] = mode
                    emit(pin, GpioDrive(mode))
            case "digitalWrite", (pin, ("HIGH" | "LOW" | "1" | "0") as level):
                write(pin, int(level in HIGH_LEVELS), when=when)
            case "analogWrite", (pin, amount) if re.fullmatch(r"[0-9]{1,3}", amount):
                if int(amount) > 255 or (symbol is None and pin not in PWM_FREQUENCIES):
                    raise error("analogWrite için geçerli PWM pini ve 0–255 arası değer kullanın.")
                write(pin, int(amount), PWM_FREQUENCIES.get(pin, 490), when=when)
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
    if not modes and not serial_events:
        raise ValueError(f"FW {ref} en az bir pin veya Serial komutu tanımlamalı.")
    return FirmwareProgram(tuple(resolved[p] for p in modes), tuple(actions), tuple(serial_events), baud_rate)


def collect_serial_logs(network, variant="") -> list[tuple[float, str, str]]:
    logs: list[tuple[float, str, str]] = []
    for _, sheet in network.pages.items():
        scripts = firmware_notes(sheet)
        for ref, body in scripts.items():
            part = sheet.components.get(ref)
            if part is None or variant in part.options.exclusions:
                continue
            prog = compile_firmware(ref, body, symbol=sheet.symbol(part.kind))
            for t_s, text in prog.serial_events:
                logs.append((t_s, ref, text))
    return sorted(logs, key=lambda item: item[0])
