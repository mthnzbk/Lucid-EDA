# 06 — Mikrodenetleyici ve PCB Kılıf Kütüphanesi

Bu rehber, **Devre Atölyesi**'ne eklenen 69 yeni mikrodenetleyici (AVR, PIC, ARM, RP2xxx), ESP32 çipi ve ESP32 kablosuz modülünün şema ve 2 katmanlı PCB akışında nasıl kullanılacağını anlatır.

## 1. Kategori Yapısı

Sol bileşen paletinde ve **Hızlı bileşen ekle (`A`)** penceresinde parçalar şu kategoriler altında yer alır:

| Kategori | Parça Sayısı | Öne Çıkan Aileler ve Kılıflar |
| :--- | :---: | :--- |
| **Mikrodenetleyiciler · AVR (UPDI / Modern)** | 25 | ATtiny202/402/412 (SOIC-8), ATtiny1614/1624/3224 (SOIC-14), ATtiny1616/3216/1626/3226 (SOIC-20), ATtiny3217/1627/3227 (VQFN-24), ATmega4809 (TQFP-48), AVR-DA / DB / DD / DU / EA / EB (SOIC-14/20/28, TQFP-48) |
| **Mikrodenetleyiciler · PIC** | 7 | PIC16F18015 (SOIC-8), PIC16F18446 / PIC16F13145 / PIC18F16Q41 (SOIC-20), PIC18F27Q43 / PIC18F26Q24 / PIC18-Q71 (SOIC-28) |
| **Mikrodenetleyiciler · ARM (SAM / PIC32CM)** | 4 | ATSAMD51 (TQFP-64), PIC32CM MC / JH00 (TQFP-48), PIC32CM PL10 (TQFP-32) |
| **Mikrodenetleyiciler · Raspberry Pi (RP2xxx)** | 3 | RP2040 (QFN-56), RP2350 (QFN-60), RP2354 (Dahili Flash, QFN-60) |
| **Mikrodenetleyiciler · ESP32 (Çipler)** | 18 | ESP32-D0WD-V3, ESP32-S2/S3/S31, ESP32-C2/ESP8684, ESP32-C3/ESP8685, ESP32-C5/C6/C61, ESP32-H2/H4/H21, ESP32-P4, ESP32-E22, ESP32-PICO-D4, ESP32-PICO-V3-02 (QFN/LGA) |
| **Kablosuz modüller · ESP32** | 12 | ESP32-WROOM-32E/32UE, ESP32-S3-WROOM-1/1U/MINI-1, ESP8684-MINI-1, ESP32-C3-WROOM-02/MINI-1, ESP32-C5-WROOM-1, ESP32-C6-WROOM-1/MINI-1, ESP32-H2-MINI-1 |

## 2. Şemaya Ekleme ve 2 Katmanlı PCB'ye Aktarma

1. Tuvalde **`A`** tuşuna basıp parça adını yazın (ör. `ESP32-WROOM-32E`, `RP2354` veya `ATmega4809`) ve **`Enter`** ile yerleştirin.
2. Tüm yeni parçalar varsayılan bir **SMD/QFN/TQFP/WROOM/MINI** PCB kılıfıyla gelir; ayrıca kılıf atamanız gerekmez (isterseniz sağ paneldeki **PCB kılıfı ve pad eşlemesi…** ile özelleştirebilirsiniz).
3. Şema bağlantılarını kurduktan sonra **Baskı Devre → Şemadan güncelle** komutuyla parçayı doğrudan `F.Cu` (Üst bakır) üzerine aktarın. QFN ve modüllerde merkez termal/GND pad (`EP/GND`) son pad numarası olarak tanımlıdır.
4. **Baskı Devre → Üretim ZIP'i dışa aktar…** ile 2 katmanlı Gerber (`ust-bakir.gtl`, `alt-bakir.gbl`, `ust-pasta.gtp`, `ust-maske.gts`) çıktısını alabilirsiniz.
5. Şemadaki tüm pasif, yarı iletken, sensör, ekran ve geliştirme kartı sembolleri artık doğrudan varsayılan bir PCB kılıfına sahiptir; PCB sağ panelindeki **Kılıf ara…** kutusundan aynı elemanın farklı THT/SMD kılıfları arasında (ör. `r_axial_762` ↔ `smd_r_0805`) anında geçiş yapabilirsiniz.

## 5. STM32 Çip ve Geliştirme Kartı Kütüphanesi (40 Çip + 21 Kart)

Katalogda **Mikrodenetleyiciler · STM32 (C/G/F/H/L/U/N/V)**, **Mikrodenetleyiciler · STM32 (Kablosuz & MPU)** ve **Geliştirme kartları · STM32** kategorileri altında 40 STM32 çipi ve 21 geliştirme/kontrolcü kartı yer alır:

- **STM32 Çipler (40):** `STM32C011`, `STM32C031`, `STM32C5`, `STM32G030`, `STM32G071`, `STM32G0B1`, `STM32G431`, `STM32G474`, `STM32G544`, `STM32G564`, `STM32F401CCU6`, `STM32F411CEU6`, `STM32F405`, `STM32F407`, `STM32F446`, `STM32H503`, `STM32H563`, `STM32H573`, `STM32H723`, `STM32H743`, `STM32H750`, `STM32H747`, `STM32H7R`, `STM32H7S`, `STM32N657`, `STM32V8`, `STM32L432`, `STM32L476`, `STM32U083`, `STM32U3`, `STM32U575`, `STM32U585`, `STM32WB0`, `STM32WB55`, `STM32WBA52`, `STM32WL55`, `STM32WLE5`, `STM32WL3`, `STM32MP1`, `STM32MP2` (`TSSOP-20`, `QFN-32/48`, `TQFP-48/64`, `LQFP-100/144`, `TFBGA-144` kılıflarıyla).
- **STM32 Kartlar (21):** `WeAct Black Pill (STM32F401CCU6 / STM32F411CEU6)`, `WeAct MiniSTM32H7 (STM32H743VIT6 / STM32H750VBT6)`, `WeAct STM32G431CBU6`, `WeAct STM32G0B1`, `NUCLEO-C031C6`, `NUCLEO-G071RB`, `NUCLEO-G474RE`, `NUCLEO-F446RE`, `NUCLEO-H563ZI`, `NUCLEO-H743ZI`, `NUCLEO-L476RG`, `NUCLEO-U575ZI-Q`, `NUCLEO-WB55RG`, `STM32F407G-DISC1`, `STM32F746G-DISCO`, `STM32H747I-DISCO`, `Arduino Portenta H7`, `BTT Octopus`, `BTT SKR`.

## 6. Bileşen Türüne Göre Öncelikli Kılıf Filtresi

Hem şemadaki **PCB kılıfı ve pad eşlemesi…** penceresinde hem de PCB sağ panelindeki **Kılıf değiştir** seçicisinde **Bileşene uygun kılıfları öncelikle göster** seçeneği varsayılan olarak etkindir:

1. Örneğin bir **direnç (`R`)** seçtiğinizde yalnızca direnç THT/SMD kılıfları (`Direnç aksiyel 7,62/10,16/15,24 mm`, `Dikey 2,54 mm`, `SMD Direnç 0402–2512`) **★** işaretiyle listelenir; kondansatör veya diyot kılıfları listeyi kalabalıklaştırmaz.
2. Aynı mantık **kondansatör**, **elektrolitik**, **bobin**, **diyot/zener**, **LED**, **BJT/MOSFET/triyak**, **regülatör**, **kristal**, **sigorta**, **potansiyometre/trimpot**, **buton/anahtar**, **entegre** ve **STM32** bileşenleri için de geçerlidir.
3. Kılıf ailesi dışındaki başka bir kılıfı seçmek isterseniz onay kutusunun işaretini kaldırabilir veya **Kılıf ara…** kutusuna doğrudan kılıf adını yazabilirsiniz.
