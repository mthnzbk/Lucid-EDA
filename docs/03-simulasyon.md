# 03 — Devre Simülasyonu

**Devre Tasarımı** sekmesindeki canlı simülasyon çubuğundan (**▶ Oynat / ⏸ Duraklat / ⏭ Adım / ⏹ Durdur**) devreyi doğrudan şema üzerinde çalıştırabilir veya **Şema → Temel devre simülasyonu…** penceresinden osiloskop ve AC analizine geçebilirsiniz.

## 0. Canlı Şema Simülasyonu (Proteus Tarzı)

- **▶ Oynat / ⏸ Duraklat / ⏭ Adım / ⏹ Durdur:** Şema araç çubuğundan simülasyonu başlattığınızda kablolar canlı gerilim seviyesine göre renklendirilir (**kırmızı** ≥ 2,2 V, **mavi** ≤ 0,4 V, **turuncu** ara gerilim, **mor** negatif gerilim), LED'ler akım geçtiğinde parlar ve düğümlerde anlık gerilim etiketleri gösterilir.
- **Bileşen Üzeri Anlık Ölçüm Etiketleri ve İpuçları:** Canlı simülasyonda direnç, kondansatör, bobin, LED, diyot, transistör (BJT/MOSFET), kaynak, potansiyometre, regülatör, op-amp ve röle gibi tüm bağlı elemanların gerilim düşümü ve akım değerleri doğrudan elemanın yanında yeşil rozet olarak gösterilir (`V · mA/µA/A`). Fareyle elemanın üzerine gelindiğinde gerilim, akım ve güç (`mW`/`W`) ayrıntıları ipucu (tooltip) olarak görünür.
- **Canlı Anahtar ve Buton Kontrolü:** Simülasyon çalışırken şemadaki anahtarlara veya butonlara tıklayarak (`ON`/`OFF`) devrenin tepkisini anlık izleyebilirsiniz.
- **Canlı Potansiyometre Sürgüsü:** Çalışma sırasında potansiyometre/trimpot sembolüne **sol tıklayarak** sürgü yüzdesini `+10%`, **sağ tık** veya **Shift + sol tık** ile `-10%` değiştirebilirsiniz.
- **Sanal Ölçüm Aletleri (`Ölçüm ve problar`):** Şemaya doğrudan **Voltmetre (`VM`)**, **Ampermetre (`AM`)** ve **Mantık Probu (`LP`: `1`/`0`/`?`)** bağlayabilirsiniz; bu öğeler PCB aktarımında otomatik olarak atlanır.
- **Canlı Mini Osiloskop (`📈 Prob`):** Araç çubuğundan **📈 Prob** penceresini açıp canlı simülasyon sırasında herhangi bir kabloya tıklayarak o telin dalga şeklini anlık izleyebilirsiniz.
- **Aşırı Yük / Yanma Uyarısı ve Güç Hesabı:** Canlı simülasyon sırasında dirençlerin güç harcaması (`mW`, varsayılan `250 mW` veya değer içindeki `1/4W`, `0.5W`, `1W`), LED akımı (`>25 mA`), diyot ve transistör yükleri denetlenir; sınırı aşan bileşenlerin üstünde tam metinli kırmızı `🔥` uyarı rozeti gösterilir.

## 1. Analog Bileşen Değer Biçimleri

- **Besleme hattı (`vcc`) ile doğrudan voltaj verme:** Pil (`battery`) bağlamadan da simülasyon çalıştırabilirsiniz. Şemaya bir **Besleme hattı (`vcc`)** ve **GND** koyup değer alanına `5V`, `3.3V`, `3V3`, `+12V`, `-12V`, `500mV` veya `VCC=5V` yazdığınızda simülatör bu hattı otomatik olarak GND referanslı ideal DC gerilim kaynağı kabul eder. Aynı hatta zaten bir pil, darbe/sinüs kaynağı veya regülatör çıkışı bağlıysa çakışma yaratmaz.
- **Darbe kaynağı (`pulse_source`):** `düşük V / yüksek V / gecikme ms [/ süre ms]` (ör. `0 V / 5 V / 1 ms / 2 ms`).
- **Sinüs kaynağı (`sine_source`):** `ofset V / tepe V / frekans Hz` (ör. `0 V / 5 V / 50 Hz`).
- **Anahtar / Buton:** `ON` veya `OFF`, isteğe bağlı zamanlama `OFF / 2 / 4` (2. ms'de kapat, 4 ms sonra aç).
- **MOSFET / Röle:** MOSFET için `2 V / 0.1 Ω` (eşik gerilimi / iletim direnci); röle için `5 V / 70 Ω` (çekme gerilimi / bobin direnci).
- **Potansiyometre / Trimpot:** Değer alanına toplam direnç ve isteğe bağlı yüzde sürgü konumu yazın (ör. `10 kΩ 30%`; yüzde verilmezse `%50` kullanılır).
- **Op-amp (`opamp`, `opamp_a`, `opamp_b`):** Besleme rayları (`V+`, `V-`) arasında yumuşak doyumlu diferansiyel yükselteç olarak çözülür; geri besleme dirençleriyle eviren/evirmeyen yükselteç ve tampon kurulabilir.
- **Doğrusal Regülatörler:** `LM7805` (5 V), `LM7809` (9 V), `LM7812` (12 V), `AMS1117-3.3` (3,3 V), `AMS1117-5.0` (5 V) ve ayarlı `LM317` (1,25 V referans) giriş gerilimi düşümü (dropout) dikkate alınarak simüle edilir.
- **NE555 / NE556 Zamanlayıcılar:** `NE555` tekli ve `NE556` çiftli zamanlayıcı (`1..7, 14` ve `8..13, 7, 14`) astable ve monostable osilatör devrelerini çalıştırır.
- **PC817 Optokuplör, TRIAC ve LM2596 Modülü:** `PC817` IR LED + fototransistör izolasyon katı, `TRIAC` (`MT1/MT2/G`) kapı tetiklemeli anahtarlama ve `LM2596 modül` (değerden hedef voltaj okunur) simüle edilir.
- **74HC04 / 74HC08 / 74HC32 / 74HC86 Mantık Kapıları:** NOT, AND, OR ve XOR kapıları `74HC00`/`74HC14`/`74HC595` ile birlikte sayısal mantık motorunda çalışır.

## 2. DC Çalışma Noktası ve AC / Bode Analizi

- **DC Çalışma Noktası Etiketleri:** **Şema → DC çalışma noktası etiketleri** seçeneğini açtığınızda her bağlı ağın DC gerilimi (`V`) ile birlikte bileşenlerin DC gerilim düşümü ve akım değerleri de doğrudan şema üzerinde etiket olarak gösterilir.
- **AC / Bode Analizi:** Simülasyon penceresindeki **AC / Bode** sekmesinden başlangıç/bitiş frekansı (`Hz`) belirleyip **AC Çalıştır** düğmesine basarak logaritmik frekans ekseninde genlik (`dB`) ve faz (`°`) eğrilerini çizebilirsiniz.

## 3. Çoklu İzli Osiloskop, İmleç Ölçümü ve CSV Dışa Aktarma

- **Çoklu İz Seçimi:** Grafik sekmesinin altındaki işaret kutularından aynı anda birden fazla gerilim veya akım izini üst üste çizebilirsiniz.
- **İmleç A / B Ölçümü:** Grafik üzerinde **sol tık** ile **İmleç A**, **sağ tık** (veya **Shift + sol tık**) ile **İmleç B** yerleştirip sürükleyin. Grafik altında `t1`, `t2`, `Δt`, frekans (`f`) ve `ΔV` değerleri canlı gösterilir.
- **CSV Dışa Aktarma:** **CSV dışa aktar…** düğmesiyle tüm zaman adımlarını ve izleri `.csv` dosyasına kaydedebilirsiniz.

## 3. Ekran ve Dijital Desen Testleri

- **Ekranlar** sekmesi ham 7-segment, LED dot matris, HD44780 LCD (paralel/PCF8574 I²C), OLED SSD1306, TM1637 ve Nokia 5110 modellerinin çıkışını zaman sürgüsüyle gösterir.
- Dijital darbe desenleri için `BIT / adım ms / yüksek V / 0101` veya `I2C CLK`, `I2C DATA`, `TM1637 CLK`, `TM1637 DATA` biçimlerini kullanın.

## 4. Mikrodenetleyici Yazılımı (`FW`), Sanal Seri Monitör (UART), Parametre Tarama ve SPICE

- **Çoklu MCU `FW` Desteği ve Seri Monitör:** Şema notuna `FW <REF>` (ör. `FW U1` — Uno, Nano, ATtiny, STM32, RP2040, ESP32 kartları için) yazarak `pinMode`, `digitalRead`, `digitalWrite`, `analogWrite`, `delay` ve `Serial.begin(115200)` / `Serial.println("...")` komutlarını çalıştırabilir; çıktıları simülasyon penceresindeki **Seri Monitör (UART)** sekmesinden izleyebilirsiniz.
- **Parametre Tarama (Parametric Sweep):** Simülasyon penceresindeki **Parametre Tarama** sekmesinden bir bileşene virgülle ayrılmış değerler (ör. `1k, 4.7k, 10k`) verip tüm eğrileri tek grafikte kıyaslayın.
- **SPICE (`.cir`) Dışa Aktarma:** Simülasyon penceresindeki **SPICE (.cir)…** düğmesiyle veya **Dosya → SPICE netlist (.cir) olarak kaydet…** menüsünden devreyi ngspice/LTspice uyumlu `.cir` dosyasına aktarın.
- **Fonksiyon Üreteci (`func_gen`):** Şemaya **Fonksiyon üreteci** ekleyip `PWM / 0 V / 5 V / 1 kHz / 50%`, `UCGEN / 0 V / 5 V / 1 kHz` veya `TESTERE / 0 V / 5 V / 1 kHz` biçiminde kare/PWM, üçgen ve testere dalga sinyalleri üretebilirsiniz.
- **Mantık Analizörü (I²C / SPI / UART):** Simülasyon penceresindeki **Mantık Analizörü** sekmesinden kanalları seçip zaman ekseninde dijital dalgaları ve çözümlenen I²C (`START`, `0xXX`, `ACK/NACK`, `STOP`), SPI ve UART paketlerini inceleyin.
- **Monte Carlo / Tolerans Analizi:** **Monte Carlo** sekmesinden pasif bileşen toleranslarına (`%1`, `%5`, `%10`) göre çoklu deneme çalıştırıp Nominal + En Düşük + En Yüksek zarf eğrilerini görün.
- **AVR HEX (`FWHEX`):** **Uno HEX yükle** ile derlenmiş ATmega328P `.hex` dosyasını bağlayıp 16 MHz zamanlamayla donanımsal GPIO ve Timer0 PWM çıkışlarını izleyebilirsiniz.

> **Sonraki adım:** [04 — 2 Katmanlı PCB ve 3B Görünüm](04-pcb-ve-3b.md)
