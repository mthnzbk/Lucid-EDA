# 02 — Devre Tasarımı (Şema Editörü)

Bu bölümde sıfırdan bir şema çizmeyi, akıllı kablolama araçlarını ve doğrulama adımlarını adım adım öğreneceksiniz.

## 1. Bileşen Ekleme (3 Farklı Yol)

1. **Hızlı Bileşen Ekle (`A`):** Tuvaldeyken `A` tuşuna basın veya **Şema → Hızlı bileşen ekle…** menüsünü açın. Arama kutusuna parça adını yazın, `↑`/`↓` ile listede gezinin (sağda canlı önizleme görünür), `Enter` ile yerleştirme moduna geçip tuvale tıklayın.
2. **Soldaki Paletten Sürükle-Bırak veya Tıklama:** Soldaki paletten bir bileşeni doğrudan şema tuvaline sürükleyip bırakın ya da tıklayıp tuvale yerleştirin. Son kullandığınız parçalar paletin en üstündeki **Son kullanılanlar** grubunda toplanır.
3. **Döndürme & Aynalama:** Yerleştirme önizlemesindeyken veya seçim modunda `R` ile 90° döndürün; **Düzenle → Yatay/Dikey aynala** veya sağ paneldeki butonlarla aynalayın.

## 2. Akıllı Kablolama (`W` ve `Space`)

1. **Kablo Başlatma:** `W` tuşuna basın veya doğrudan bir pinin üzerine tıklayın.
2. **Dirsek Yönü Değiştirme (`Space`):** Kablo çizerken `Space` tuşuna basarak *Yatay → Dikey* ve *Dikey → Yatay* dirsek yönleri arasında anlık geçiş yapın.
3. **Köşe ve Dal Ekleme:** Boş alana tıklayarak köşe ekleyin; mevcut bir kablonun üzerine tıklayarak T-dallanma oluşturun.
4. **Kablo Üzerine Bileşen Bırakma (*Insert on Wire*):** Mevcut yatay veya dikey bir kablonun üzerine 2 pinli bir bileşeni (örn. direnç, kondansatör, LED) doğrudan yerleştirin; kablo otomatik ikiye bölünür ve uçlar bileşene bağlanır.
5. **Pin-Pine Otomatik Bağlama:** Bir bileşeni taşırken veya yerleştirirken pini başka bir pine ya da bağlantı noktasına tam değdirdiğinizde bağlantı otomatik kurulur.
6. **Kabloyu Net Etiketine Bölme:** Uzun bir kabloya sağ tıklayıp **Net etiketine böl…** seçin (veya sağ paneldeki butona basın); kablo, iki ucunda aynı adı taşıyan `net_label` çiftine dönüştürülür.

## 3. Sağ Özellikler Paneli ve Canlı İpuçları

- **Bileşen seçiliyken:** Modal pencere açmadan doğrudan sağ panelden **Referans**, **Değer**, **Tolerans**, **Üretici kodu** alanlarını düzenleyin; **Döndür / Yatay / Dikey** butonlarını ve atanmış **PCB kılıfı** özetini görün.
- **Kablo veya bağlantı noktası seçiliyken:** Sağ panelde net adı, bağlı pin sayısı ve pin listesi görüntülenir.
- **Canlı Pin İpuçları:** Fareyle bir pinin üzerine geldiğinizde pin numarası, elektriksel rolü ve bağlı olduğu net adı hem ipucunda hem alt durum çubuğunda gösterilir.

## 4. Görünüm Seçenekleri ve Pafta Çerçevesi

**Şema → Görünüm** alt menüsünden çalışma alanını özelleştirebilirsiniz:
- **Izgara:** `Nokta`, `Çizgi` veya `Gizli`.
- **Kablo kesişim köprüleri:** Bağlı olmayan kesişen yatay/dikey kablolarda atlama yayı gösterir.
- **Kablo üzerinde net adları:** Kablo segmentlerinin üzerinde ince net adı etiketi gösterir.
- **Pafta çerçevesi ve başlık bloğu:** Proje adı, sayfa adı, revizyon ve kâğıt bilgisini tuval çerçevesinde gösterir.

## 5. Otomatik Referans Numaralandırma ve ERC

- **Şema → Referansları otomatik numaralandır…** ile yalnızca etkin sayfadaki veya tüm projedeki bileşenleri konum sırasına göre (`R1, R2...`) yeniden numaralandırın. Kablo bağlantıları ve PCB kılıf eşlemeleri korunur.
- **Şema inceleme (`Ctrl+F`) → Kontrol** sekmesinden ERC uyarılarını (açık uçlar, birleşen beslemeler, çoklu çıkışlar, seviye uyumsuzluğu, bağlantısız T kesişimleri) inceleyip gerekçeyle kabul edebilirsiniz.
- Kullanılmayan bir pini işaretlemek için pin üzerine gelip `X` tuşuna basın.

## 6. Favori Bileşenler, KiCad Sembol İçe Aktarma ve Sipariş BOM

- **Hızlı Bileşen Ekle (`A`) — Favoriler:** Arama penceresinde sık kullandığınız bileşeni seçip **★ Favori** düğmesiyle sabitleyebilirsiniz; favoriler listenin en üstünde `★` işaretiyle tutulur ve **Yalnızca favoriler** kutusuyla süzülebilir.
- **KiCad Sembol İçe Aktarma:** **Şema → KiCad kütüphanesi içe aktar…** ile `.kicad_sym` dosyalarındaki sembolleri doğrudan projenize alabilirsiniz.
- **Sipariş BOM (LCSC / DigiKey / Mouser):** **Dosya → Sipariş BOM dışa aktar (LCSC / DigiKey / Mouser)…** ile aynı değer ve üretici koduna (`MPN`) sahip parçaları gruplayarak tedarikçi uyumlu CSV çıkarabilirsiniz.

> **Sonraki adım:** [03 — Devre Simülasyonu](03-simulasyon.md)
