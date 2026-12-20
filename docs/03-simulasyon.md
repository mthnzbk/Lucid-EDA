# 03 — Devre Simülasyonu

**Şema → Temel devre simülasyonu…** penceresinden analog, sayısal mantık, ekran ve Arduino Uno yazılımlarını simüle edebilirsiniz.

## 1. Analog Bileşen Değer Biçimleri

- **Darbe kaynağı (`pulse_source`):** `düşük V / yüksek V / gecikme ms [/ süre ms]` (ör. `0 V / 5 V / 1 ms / 2 ms`).
- **Sinüs kaynağı (`sine_source`):** `ofset V / tepe V / frekans Hz` (ör. `0 V / 5 V / 50 Hz`).
- **Anahtar / Buton:** `ON` veya `OFF`, isteğe bağlı zamanlama `OFF / 2 / 4` (2. ms'de kapat, 4 ms sonra aç).
- **MOSFET / Röle:** MOSFET için `2 V / 0.1 Ω` (eşik gerilimi / iletim direnci); röle için `5 V / 70 Ω` (çekme gerilimi / bobin direnci).

## 2. Ekran ve Dijital Desen Testleri

- **Ekranlar** sekmesi ham 7-segment, LED dot matris, HD44780 LCD (paralel/PCF8574 I²C), OLED SSD1306, TM1637 ve Nokia 5110 modellerinin çıkışını zaman sürgüsüyle gösterir.
- Dijital darbe desenleri için `BIT / adım ms / yüksek V / 0101` veya `I2C CLK`, `I2C DATA`, `TM1637 CLK`, `TM1637 DATA` biçimlerini kullanın.

## 3. Arduino Uno Yazılım ve AVR HEX Simülasyonu

- **Yazılım Notu (`FW`):** Şema notunun ilk satırına `FW A1` yazarak `pinMode`, `digitalRead`, `digitalWrite`, `analogWrite` komutlarını doğrudan çalıştırabilirsiniz.
- **AVR HEX (`FWHEX`):** **Uno HEX yükle** ile derlenmiş ATmega328P `.hex` dosyasını bağlayıp 16 MHz zamanlamayla donanımsal GPIO ve Timer0 PWM çıkışlarını izleyebilirsiniz.

> **Sonraki adım:** [04 — 2 Katmanlı PCB ve 3B Görünüm](04-pcb-ve-3b.md)
