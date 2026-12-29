# 07 — Yerelleştirme, mm/inç Birimleri, Gelişmiş PCB ve Tüm Çip Simülasyonu

Bu kılavuz, Lucid EDA'ya eklenen çoklu dil, ölçü birimi, parametrik ve serbest çokgen kart şekilleri, tekil pad düzenleme, panelleme ve mikrodenetleyici simülasyon akışlarını adım adım açıklar.

## 1. Dil Desteği (Otomatik Türkçe / İngilizce) ve mm–inç Birimleri

- İlk açılışta sistem yerel ayarınız Türkçe (`tr_*`) ise uygulama **otomatik Türkçe** başlar; aksi halde varsayılan dil **İngilizce** (`en`) olur.
- Üst menüdeki **Görünüm → Dil / Language** ve **Ölçü birimi / Unit** alt menülerinden veya alt durum çubuğunun sağındaki **`TR` / `EN`** ve **`mm` / `in`** düğmelerinden tek tıkla anlık geçiş yapabilirsiniz.
- **Milimetre (mm)** ile **İnç (in)** arasında geçiş yaptığınızda:
  - Şema editöründe alt durum çubuğundaki imleç koordinatları (`16 px = 2.54 mm = 0.100 in`) anlık güncellenir.
  - PCB editöründe ızgara adımları, yol genişliği, kart ölçüleri ve ölçüm aracı (`M`) otomatik olarak `mm` veya `in` gösterir.

## 2. Parametrik Kart Şekilleri (L / T / U / Özel Çokgen) ve Tekil Pad Düzenleme

- PCB sağ yan panelindeki **Kart şekli** açılır menüsünden **Dikdörtgen**, **Daire**, **Altıgen**, **Sekizgen**, **Üçgen**, **L Şekli**, **T Şekli**, **U Şekli** veya **Çokgen (Özel)** seçebilirsiniz; **Baskı Devre → Kart şekli seç…** penceresi de mevcut şekli hatırlayarak açılır.
- Kendi serbest çokgeninizi çizmek için yan paneldeki **Sınır Çiz [O]** düğmesine basın, köşelere tıklayın ve başlangıç noktasına veya sağ tuşa tıklayarak şekli kapatın.
- Bileşen gövde beyaz çizgileri ve referans yazıları otomatik olarak üst/delikli parçalar için `F.SilkS`, alt SMD parçalar için `B.SilkS` baskı katmanına atanır (Katman panelinden gizlenip açılabilir).
- Tek bir pedi değiştirmek için bileşen seçiliyken pede tıklayın (veya **`Ctrl + Tık`**, **çift tık**, **sağ tık**): diğer padlere dokunmadan yalnızca o pedi **Kare (`square`)**, **Daire (`circle`)**, **Altıgen (`hexagon`)**, **Dikdörtgen (`rect`)** veya **Oval (`oval`)** yapabilirsiniz.

## 3. V-Scoring, Mouse-Bites ve Çoklu Tasarım Panelleme (Multi-Design)

- **Baskı Devre → Panelize ve Üretici Paketi (JLCPCB / PCBWay)…** penceresinde **Tek Tasarım Paneli** veya **Çoklu Tasarım Paneli** sekmelerini kullanın.
- **Paneli PCB'de Önizle** seçildiğinde farklı şekillerdeki alt kartlar (ör. daire + L-şekli) tek bir dolu blok gibi değil, kendi ayrı dış hatları ve sarı V-Cut kesim çizgileriyle görüntülenir; Gerber (`kart-siniri.gko` ve `vscore-kesim.gko`) çıktıları da bu alt sınırları korur.

## 4. Çiplere Çift Tık / Sağ Tık ile HEX Yükleme ve Tüm Çip Simülasyonu

- Şema editöründe herhangi bir mikrodenetleyiciye veya geliştirme kartına **çift tıklayarak** ya da **sağ tıklayıp → HEX Yazılımı Yükle…** seçerek Intel HEX dosyası bağlayabilirsiniz.
- Yüklenen HEX `.lcde` proje dosyasına kaydedilir; 3.3 V çipler (STM32, ESP32, RP2040/RP2350, ARM, nRF52) simülasyonda **3.3 V**, AVR/PIC çipleri **5.0 V** çıkış üretir.
