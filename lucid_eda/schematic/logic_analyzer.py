def digitize_trace(samples, threshold: float = 2.0) -> list[int]:
    return [1 if float(v) >= threshold else 0 for v in samples]


def decode_i2c(times, scl, sda, threshold: float = 2.0) -> list[tuple[float, str]]:
    """Decode I2C START, 8-bit bytes, ACK/NACK, and STOP events from sampled SCL/SDA traces."""
    c = digitize_trace(scl, threshold)
    d = digitize_trace(sda, threshold)
    events: list[tuple[float, str]] = []
    in_frame = False
    bits: list[int] = []
    for i in range(1, min(len(times), len(c), len(d))):
        if c[i - 1] == 1 and c[i] == 1:
            if d[i - 1] == 1 and d[i] == 0:
                in_frame = True
                bits.clear()
                events.append((times[i], "START"))
                continue
            if d[i - 1] == 0 and d[i] == 1:
                in_frame = False
                bits.clear()
                events.append((times[i], "STOP"))
                continue
        if in_frame and c[i - 1] == 0 and c[i] == 1:
            bits.append(d[i])
            if len(bits) == 9:
                byte_val = 0
                for b in bits[:8]:
                    byte_val = (byte_val << 1) | b
                ack = "ACK" if bits[8] == 0 else "NACK"
                events.append((times[i], f"0x{byte_val:02X} ({ack})"))
                bits.clear()
    return events


def decode_spi(times, sclk, mosi, cs=None, threshold: float = 2.0) -> list[tuple[float, str]]:
    """Decode 8-bit MSB-first SPI frames sampled on rising SCLK edges."""
    c = digitize_trace(sclk, threshold)
    m = digitize_trace(mosi, threshold)
    sel = digitize_trace(cs, threshold) if cs is not None else [0] * len(c)
    events: list[tuple[float, str]] = []
    bits: list[int] = []
    for i in range(1, min(len(times), len(c), len(m), len(sel))):
        if sel[i] == 1:
            bits.clear()
            continue
        if c[i - 1] == 0 and c[i] == 1:
            bits.append(m[i])
            if len(bits) == 8:
                val = 0
                for b in bits:
                    val = (val << 1) | b
                events.append((times[i], f"0x{val:02X}"))
                bits.clear()
    return events


def decode_uart(times, tx, baud: int = 9600, threshold: float = 2.0) -> list[tuple[float, str]]:
    """Decode 8N1 UART bytes from a sampled TX waveform."""
    d = digitize_trace(tx, threshold)
    if len(times) < 2 or baud <= 0:
        return []
    bit_period = 1.0 / baud
    events: list[tuple[float, str]] = []
    i = 1
    n = min(len(times), len(d))

    def sample_at(target_t: float) -> int:
        best = min(range(n), key=lambda idx: abs(times[idx] - target_t))
        return d[best]

    while i < n:
        if d[i - 1] == 1 and d[i] == 0:
            t0 = times[i]
            val = 0
            for bit_idx in range(8):
                bit = sample_at(t0 + (bit_idx + 1.5) * bit_period)
                val |= bit << bit_idx
            stop_bit = sample_at(t0 + 9.5 * bit_period)
            if stop_bit == 1:
                ch = chr(val) if 32 <= val <= 126 else "."
                events.append((t0, f"0x{val:02X} ('{ch}')"))
            end_t = t0 + 9.8 * bit_period
            while i < n and times[i] < end_t:
                i += 1
        i += 1
    return events
