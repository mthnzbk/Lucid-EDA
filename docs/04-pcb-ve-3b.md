# 04 — 2 Katmanlı Baskı Devre (PCB) ve 3B Görünüm

Devre Atölyesi PCB editörü yalnızca **2 bakır katmanını** destekler: **Üst bakır (`F.Cu`)** ve **Alt bakır (`B.Cu`)**.

## 1. Kılıf Eşleme ve Şemadan Güncelleme

1. Şemada bileşeni seçip sağ paneldeki **PCB kılıfı ve pad eşlemesi…** düğmesine basın (veya **Baskı Devre → Kılıf kütüphanesi ve KiCad içe aktarma…** ile `.kicad_mod` kılıfı ekleyin).
2. **Baskı Devre → Şemadan güncelle** ile bileşen ve netleri karta aktarın. Aktarım öncesi eklenecek/kaldırılacak parça, pad ve yolların özeti gösterilir.
3. Şema araç çubuğundaki **PCB'de bul** aracıyla bir şema pinine tıklayıp PCB'deki karşılık gelen pad'e doğrudan odaklanabilirsiniz.

## 2. Yerleşim, Yönlendirme ve DRC

- **Seç** modunda parçaları, yolları, viaları ve montaj deliklerini sürükleyin; `R` ile döndürün.
- **Yol (`Y`):** Etkin katmanda (`F.Cu` / `B.Cu`) 45° veya 90° köşeli bakır yol çizin. Çizim sırasında **`V`** tuşuyla via koyup diğer bakır katmana geçin.
- **Otomatik yol:** Açık bağlantıları öncelik sırasına (**Yol öncelikleri…**) göre otomatik yönlendirir. **Seçili netleri yeniden döşe…** ile yalnızca istediğiniz netleri yenileyebilirsiniz.
- **Kart sınırı, bakır ve üretim ayarları…:** Özel kart çokgeni, kaplamasız montaj delikleri, termal bağlantılı bakır dolgular (`F.Cu`/`B.Cu`), baskı yazıları, net kuralları (`SPI_*`), diferansiyel çiftler, yasak bölgeler ve üretici sınırlarını düzenleyin.
- **Kart kontrolü (DRC):** Kısa devre, açıklık ihlali, kopuk net, kart dışı taşma ve üretim sınırlarını listeler.

## 3. Üretim Çıktısı (Gerber / Excellon) ve 3B Görünüm

- **Baskı Devre → Üretim ZIP’i dışa aktar…** ile 2 katmanlı Gerber (`ust-bakir.gtl`, `alt-bakir.gbl`, maske, pasta, baskı, kart sınırı), Excellon delik (`.drl`), BOM ve dizgi CSV dosyalarını üretin; **Gerber ve delik önizlemesi…** ile kontrol edin.
- **3B Görünüm** sekmesinde **Üst / Alt / Perspektif** açılarından kartı inceleyin, parçalara **STL / OBJ / glTF / GLB** (veya opsiyonel STEP) 3B modeller atayıp hizalayın ve **Montaj kontrolü** ile vida/standoff çakışmalarını denetleyin.

> **Sonraki adım:** [05 — Paketleme ve Windows Kurulumu](05-paketleme-ve-kurulum.md)
