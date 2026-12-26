# 04 — 2 Katmanlı Baskı Devre (PCB) ve 3B Görünüm

Devre Atölyesi PCB editörü yalnızca **2 bakır katmanını** destekler: **Üst bakır (`F.Cu`)** ve **Alt bakır (`B.Cu`)**.

## 1. Kılıf Eşleme ve Şemadan Güncelleme

1. Şemada bileşeni seçip sağ paneldeki **PCB kılıfı ve pad eşlemesi…** düğmesine basın (veya **Baskı Devre → Kılıf kütüphanesi ve KiCad içe aktarma…** içindeki **Kılıf sihirbazı…** ile `SMD Chip`, `SOIC`, `QFN`, `TQFP`, `Pin Header` üretin).
2. Kütüphanede tüm pasifler, yarı iletkenler, elektromekanik parçalar, ekranlar, **STM32 çip/kartları** (`LQFP-100/144`, `TFBGA-144`, `WeAct`, `Nucleo`, `Discovery`, `Portenta H7`, `BTT Octopus/SKR`) dahil **174 hazır THT ve SMD kılıf** yerleşiktir. Kılıf seçerken **Bileşene uygun kılıfları öncelikle göster** filtresi varsayılan olarak etkindir ve seçili elemanın kendi THT/SMD ailesini (`★`) en üstte sunar.
3. PCB alanında seçili bir bileşenin kılıfını doğrudan sağ paneldeki **Kılıf değiştir** açılır listesinden (**Uygula**) değiştirebilirsiniz; değişiklik proje kılıf eşlemesine de kaydedilir. Tüm kütüphaneyi görmek için filtre kutusunun işaretini kaldırabilir veya **Kılıf ara…** alanına yazabilirsiniz.
4. **Baskı Devre → Şemadan güncelle** ile bileşen ve netleri karta aktarın. Aktarım öncesi eklenecek/kaldırılacak parça, pad ve yolların özeti gösterilir. Hazır 2 katmanlı kart örnekleri (**ESP32-S3**, **RP2040**, **NE555**, **Güç Kaynağı**) **Dosya → Örnek devreler** altındadır.
5. Şema araç çubuğundaki **PCB'de bul** aracıyla bir şema pinine tıklayıp PCB'deki karşılık gelen pad'e doğrudan odaklanabilirsiniz.

## 2. Yerleşim, Yönlendirme ve DRC

- **Seç** modunda parçaları, yolları, viaları, montaj deliklerini ve etkin katmandaki **silkscreen yazılarını** sürükleyin; `R` ile döndürün, `Delete` ile kaldırın.
- **Çoklu Seçim ve Hizalama:** `Shift + Tık` ile birden fazla bileşen seçip sağ paneldeki **Sol / Sağ / Üst / Alt / Yatay / Dikey** düğmeleriyle hizalayın veya eşit aralıklı dağıtın.
- **Aranabilir Kılıf Değiştirici ve Tekli Pad Düzenleme:** Sağ paneldeki **Kılıf ara…** kutusuyla kılıfları süzüp bileşen kılıfını değiştirebilir; **Pad şekli / kalınlığı düzenle…** düğmesiyle (veya bir pade çift tıklayarak) her padin biçimini (`rect`/`circle`/`oval`/`roundrect`), genişlik/yüksekliğini, delik çapını ve katmanını tek tek veya tüm padlere birden düzenleyebilirsiniz.
- **Katman Görünürlüğü:** Sağ paneldeki **Katman** sekmesinden `F.Cu`, `B.Cu`, `F.SilkS`, `B.SilkS`, bakır dolgular, yasak bölgeler, pad numaraları ve bağlantı hatlarını ayrı ayrı açıp kapatabilirsiniz.
- **Yazı (`T`) ve SVG/PNG Desen İçe Aktarma:** **Yazı [T]** ile karta silkscreen metni ekleyin; **SVG/PNG…** ile logo/desen içe aktarıp hem 2B/3B görünümde hem de Gerber baskı katmanında (`.gto`/`.gbo`) kullanın.
- **Hızlı GND Bakır Dökümü:** Sağ paneldeki **Hızlı GND bakır dökümü (F.Cu/B.Cu)** düğmesi etkin bakır katmanına tam kart `GND` bakır dolgusu ekler veya kaldırır.
- **Yol (`Y`):** Etkin katmanda (`F.Cu` / `B.Cu`) 45° veya 90° köşeli bakır yol çizin. Yol çizerken engelle karşılaşıldığında **akıllı engelden dolaşma (Walkaround)** ve kilitsiz yolları kaydırma (**Shove**) otomatik devreye girer; **`V`** tuşuyla via koyup diğer bakır katmana geçin.
- **Etkileşimli Diferansiyel Çift & Uzunluk Farkı (`ΔL`):** **Baskı Devre → Diferansiyel çift paralel yönlendir…** ile çifti paralel çekebilir, yol seçili/çizilirken canlı `ΔL` farkını izleyebilirsiniz.
- **DXF / SVG Kart Sınırı (`Edge.Cuts`) İçe Aktarma:** **Baskı Devre → Kart sınırını DXF / SVG'den içe aktar…** ile özel mekanik kutu veya yuvarlatılmış köşeli kart dış hatlarını doğrudan `.dxf` / `.svg` dosyasından alabilirsiniz.
- **Ölçü Cetveli (`M`):** Kart üzerinde iki noktaya tıklayarak uzaklığı (`mm`) ve `ΔX / ΔY` bileşenlerini ölçün; sağ tık ölçümü temizler.
- **Otomatik yol:** Açık bağlantıları öncelik sırasına (**Yol öncelikleri…**) göre 2 katmanda otomatik yönlendirir; otomatik viaları padlerin ve sıkışık bileşen gövdelerinin dışına yerleştirir ve engellenen netler için otomatik yolları geçici söküp yeniden dener (rip-up/retry). **Seçili netleri yeniden döşe…** ile yalnızca istediğiniz netleri yenileyebilirsiniz.
- **Canlı DRC Uyarısı ve Pad-Yol Gözyaşı (Teardrop):** Bileşen sürüklerken oluşan çakışma ve açıklık ihlalleri kırmızı kesikli halkalarla anlık gösterilir. Sağ paneldeki veya **Baskı Devre → Pad-yol gözyaşı (Teardrop) ekle** düğmesiyle pad-yol birleşimlerine mekanik/bakır takviyesi ekleyin.
- **Çok Dalgalı Uzunluk Eşitleme (Meander):** **Baskı Devre → Diferansiyel çift uzunluğunu eşle…** aracı dar segmentlerde otomatik olarak 1, 2 veya 3 dalgalı yılan (serpentine) kıvrımlar üreterek uzunluk toleransını dengeler.
- **Kart sınırı, bakır ve üretim ayarları…:** Özel kart çokgeni, kaplamasız montaj delikleri, termal bağlantılı bakır dolgular (`F.Cu`/`B.Cu`), baskı yazıları, net kuralları (`SPI_*`), diferansiyel çiftler, yasak bölgeler ve üretici sınırlarını düzenleyin.
- **Kart kontrolü (DRC) ve Filtre:** Kısa devre, açıklık ihlali, kopuk net, kart dışı taşma ve delik/halka ihlallerini listeler; açılır listeden kural türüne göre süzebilirsiniz.

## 3. Üretim Çıktısı (Gerber / Excellon) ve 3B Görünüm

- **Baskı Devre → Üretim ZIP’i dışa aktar…** ile 2 katmanlı Gerber (`ust-bakir.gtl`, `alt-bakir.gbl`, maske, pasta, baskı, kart sınırı), Excellon delik (`.drl`), BOM ve dizgi CSV dosyalarını üretin; **Gerber ve delik önizlemesi…** ile kontrol edin.
- **Panelize ve Üretici Paketi (JLCPCB / PCBWay):** **Baskı Devre → Panelize ve Üretici Paketi (JLCPCB / PCBWay)…** penceresinden kartınızı `NxM` panelleyip (**V-Cut** veya **Mouse-Bites**), tek tıkla 2 katmanlı Gerber + `{üretici}-bom.csv` + `{üretici}-cpl.csv` (Pick & Place) ZIP arşivi oluşturun.
- **3B Görünüm** sekmesinde **Üst / Alt / Perspektif** açılarından kartı inceleyin; **Maske** seçicisinden kartın lehim maskesi rengini (**Yeşil / Siyah / Mavi / Kırmızı / Beyaz**) değiştirin. Eksenel direnç renk şeritleri, diyot katot halkaları, radyal/seramik kondansatörler, bobinler, TO-220/247 soğutucu kanatları, röle, potansiyometre mili, trimpot vidası, metal kristal, buzzer, CR2032 pil, cam sigorta, vidalı klemens, 7-segment/OLED/LCD ekranlar ve geliştirme kartları 3B olarak modellenir. İsterseniz **PNG kaydet…** ile 3B görüntüyü dışa aktarın, parçalara **STL / OBJ / glTF / GLB** (veya opsiyonel STEP) 3B modeller atayıp **Montaj kontrolü** ile vida/standoff çakışmalarını denetleyin.

> **Sonraki adım:** [05 — Paketleme ve Windows Kurulumu](05-paketleme-ve-kurulum.md)
