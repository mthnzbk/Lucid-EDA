# 01 — Başlangıç ve Temel Arayüz

## 1. Uygulamayı Çalıştırma

Proje kök klasöründe sanal ortamı etkinleştirip uygulamayı başlatın:

```powershell
.venv\Scripts\python.exe main.py
```

Windows'ta konsol penceresi açmadan başlatmak için kök dizindeki `launch.pyw` dosyasını kullanabilirsiniz.

## 2. Ana Sekmeler

Uygulama açıldığında boş bir **"Adsız proje"** şema sahnesi ile başlar (hazır devreler için **Dosya → Örnek devreler** menüsünde *Canlı simülasyon*, *NE555*, *Op-Amp*, *Güç Kaynağı*, *ESP32-S3* ve *RP2040* örnekleri bulunur). Üstte üç ana sekme görünür:

- **Devre Tasarımı:** Şematik çizim, bileşen kütüphanesi ve elektriksel kural denetimi (ERC).
- **Baskı Devre:** Yalnızca 2 bakır katmanlı (`F.Cu` üst, `B.Cu` alt) PCB yerleşimi, yol çizimi ve DRC.
- **3B Görünüm:** Kartın, bakır yolların ve ekli 3B modellerin etkileşimli 3B önizlemesi.

## 3. Temel Gezinme ve Proje Kısayolları

| İşlem | Kısayol |
| :--- | :--- |
| Yeni proje / Aç / Kaydet | `Ctrl+N` / `Ctrl+O` / `Ctrl+S` |
| Son açılan projeler | **Dosya → Son açılan projeler** |
| Kılavuz ve Eğitimler | `F1` (**Yardım → Kılavuz ve Eğitimler**) |
| Farklı kaydet | `Ctrl+Shift+S` |
| Geri al / Yinele | `Ctrl+Z` / `Ctrl+Y` |
| Kopyala / Yapıştır / Çoğalt | `Ctrl+C` / `Ctrl+V` / `Ctrl+D` |
| Arama / Net / Kontrol paneli | `Ctrl+F` |
| Görünümü sığdır | `F` |
| Yakınlaştır / Kaydır | Fare tekerleği / Orta tuş sürükle |

## 4. Proje Şablonları, Tema ve Kısayol Tercihleri

- **Şablondan Yeni Proje:** **Dosya → Şablondan yeni proje…** üzerinden tek tıkla başlangıç projeleri (*USB-C 5V → 3.3V Güç Katı*, *STM32F401 Minimum Sistem*, *ESP32-S3 Sensör Kartı*, *Arduino Uno Shield Tabanı*) açabilirsiniz.
- **Görünüm ve Kısayollar:** **Düzenle → Görünüm ve Kısayollar…** penceresinden varsayılan sistem stilini koruyabilir veya isteğe bağlı **Koyu / Açık çalışma modu** ile editör kısayollarını (`W`, `N`, `A`, `R`, `F` vb.) özelleştirebilirsiniz.

> **Sonraki adım:** [02 — Devre Tasarımı](02-devre-tasarimi.md)
