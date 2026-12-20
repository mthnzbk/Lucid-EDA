# 04 — 2 Katmanlı Baskı Devre (PCB) ve 3B Görünüm

Devre Atölyesi PCB editörü yalnızca **2 bakır katmanını** destekler: **Üst bakır (`F.Cu`)** ve **Alt bakır (`B.Cu`)**.

## 1. Kılıf Eşleme ve Şemadan Güncelleme

1. Şemada bileşeni seçip sağ paneldeki **PCB kılıfı ve pad eşlemesi…** düğmesine basın (veya **Baskı Devre → Kılıf kütüphanesi ve KiCad içe aktarma…** içindeki **Kılıf sihirbazı…** ile `SMD Chip`, `SOIC`, `QFN`, `TQFP`, `Pin Header` üretin).
2. Kütüphanede standart SMD/THT kılıflar (`SMD Direnç 0402–1206`, `SMD Kondansatör 0402–1206`, `SMD Elektrolitik`, `SMD Tantal`, `SOD-323 / SOD-123 / SMA / SMB` diyotlar, `SMD LED 0603–1206`, `SOT-23`, `SOT-223`, `TO-220-3`, `TO-92-3`, `WS2812B 5050`, `USB Type-C`, `USB Micro-B`) yerleşiktir ve regülatör/sensör/USB bileşenlerine otomatik eşlenir.
3. PCB alanında seçili bir bileşenin kılıfını doğrudan sağ paneldeki **Kılıf değiştir** açılır listesinden (**Uygula**) değiştirebilirsiniz; değişiklik proje kılıf eşlemesine de kaydedilir.
4. **Baskı Devre → Şemadan güncelle** ile bileşen ve netleri karta aktarın. Aktarım öncesi eklenecek/kaldırılacak parça, pad ve yolların özeti gösterilir. Hazır 2 katmanlı kart örnekleri (**ESP32-S3**, **RP2040**, **NE555**, **Güç Kaynağı**) **Dosya → Örnek devreler** altındadır.
5. Şema araç çubuğundaki **PCB'de bul** aracıyla bir şema pinine tıklayıp PCB'deki karşılık gelen pad'e doğrudan odaklanabilirsiniz.

## 2. Yerleşim, Yönlendirme ve DRC

- **Seç** modunda parçaları, yolları, viaları, montaj deliklerini ve etkin katmandaki **silkscreen yazılarını** sürükleyin; `R` ile döndürün, `Delete` ile kaldırın.
- **Çoklu Seçim ve Hizalama:** `Shift + Tık` ile birden fazla bileşen seçip sağ paneldeki **Sol / Sağ / Üst / Alt / Yatay / Dikey** düğmeleriyle hizalayın veya eşit aralıklı dağıtın.
- **Aranabilir Kılıf Değiştirici ve Tekli Pad Düzenleme:** Sağ paneldeki **Kılıf ara…** kutusuyla kılıfları süzüp bileşen kılıfını değiştirebilir; **Pad şekli / kalınlığı düzenle…** düğmesiyle (veya bir pade çift tıklayarak) her padin biçimini (`rect`/`circle`/`oval`/`roundrect`), genişlik/yüksekliğini, delik çapını ve katmanını tek tek veya tüm padlere birden düzenleyebilirsiniz.
- **Katman Görünürlüğü:** Sağ paneldeki **Katman** sekmesinden `F.Cu`, `B.Cu`, `F.SilkS`, `B.SilkS`, bakır dolgular, yasak bölgeler, pad numaraları ve bağlantı hatlarını ayrı ayrı açıp kapatabilirsiniz.
- **Yazı (`T`) ve SVG/PNG Desen İçe Aktarma:** **Yazı [T]** ile karta silkscreen metni ekleyin; **SVG/PNG…** ile logo/desen içe aktarıp hem 2B/3B görünümde hem de Gerber baskı katmanında (`.gto`/`.gbo`) kullanın.
- **Hızlı GND Bakır Dökümü:** Sağ paneldeki **Hızlı GND bakır dökümü (F.Cu/B.Cu)** düğmesi etkin bakır katmanına tam kart `GND` bakır dolgusu ekler veya kaldırır.
- **Yol (`Y`):** Etkin katmanda (`F.Cu` / `B.Cu`) 45° veya 90° köşeli bakır yol çizin. Çizim sırasında **`V`** tuşuyla via koyup diğer bakır katmana geçin.
- **Ölçü Cetveli (`M`):** Kart üzerinde iki noktaya tıklayarak uzaklığı (`mm`) ve `ΔX / ΔY` bileşenlerini ölçün; sağ tık ölçümü temizler.
- **Otomatik yol:** Açık bağlantıları öncelik sırasına (**Yol öncelikleri…**) göre 2 katmanda otomatik yönlendirir; otomatik viaları padlerin ve sıkışık bileşen gövdelerinin dışına yerleştirir ve engellenen netler için otomatik yolları geçici söküp yeniden dener (rip-up/retry). **Seçili netleri yeniden döşe…** ile yalnızca istediğiniz netleri yenileyebilirsiniz.
- **Kart sınırı, bakır ve üretim ayarları…:** Özel kart çokgeni, kaplamasız montaj delikleri, termal bağlantılı bakır dolgular (`F.Cu`/`B.Cu`), baskı yazıları, net kuralları (`SPI_*`), diferansiyel çiftler, yasak bölgeler ve üretici sınırlarını düzenleyin.
- **Kart kontrolü (DRC) ve Filtre:** Kısa devre, açıklık ihlali, kopuk net, kart dışı taşma ve delik/halka ihlallerini listeler; açılır listeden kural türüne göre süzebilirsiniz.

## 3. Üretim Çıktısı (Gerber / Excellon) ve 3B Görünüm

- **Baskı Devre → Üretim ZIP’i dışa aktar…** ile 2 katmanlı Gerber (`ust-bakir.gtl`, `alt-bakir.gbl`, maske, pasta, baskı, kart sınırı), Excellon delik (`.drl`), BOM ve dizgi CSV dosyalarını üretin; **Gerber ve delik önizlemesi…** ile kontrol edin.
- **3B Görünüm** sekmesinde **Üst / Alt / Perspektif** açılarından kartı inceleyin; **Maske** seçicisinden kartın lehim maskesi rengini (**Yeşil / Siyah / Mavi / Kırmızı / Beyaz**) değiştirin. ESP32 RF kalkanı/anten, SOIC/TQFP/QFN bacakları ve Pin-1 işareti, SMD pasifler, TO-220 soğutucu, USB konnektörler ve WS2812B mercekleri otomatik modellenir. İsterseniz **PNG kaydet…** ile 3B görüntüyü dışa aktarın, parçalara **STL / OBJ / glTF / GLB** (veya opsiyonel STEP) 3B modeller atayıp **Montaj kontrolü** ile vida/standoff çakışmalarını denetleyin.

> **Sonraki adım:** [05 — Paketleme ve Windows Kurulumu](05-paketleme-ve-kurulum.md)
