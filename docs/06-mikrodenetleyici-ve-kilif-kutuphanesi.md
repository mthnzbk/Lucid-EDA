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
