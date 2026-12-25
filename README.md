# Lucid EDA

Lucid EDA — Simple, fast, and easy-to-use electronic design software for schematic capture, circuit simulation, and PCB layout.

Lucid EDA — Şema çizimi, devre simülasyonu ve PCB yerleşimi için sade, hızlı ve kullanımı kolay elektronik tasarım yazılımı.

## Başlatma

Proje klasöründe bir Python ortamı oluşturup şu komutları çalıştırın.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

Kurulu bir PySide6 ortamınız varsa doğrudan `python main.py` çalıştırabilirsiniz.

## Şema düzenleme

- **Dosya → Yeni proje** ile boş bir çalışma açın. Soldaki paletten bir bileşene, ardından ızgaraya tıklayarak yerleştirin.
- **W** ile kablo aracını açın veya doğrudan bir pine tıklayın. Boş alana tıklamak köşe ekler. Kabloyu bir pine, bağlantı noktasına veya mevcut kablonun üzerine tıklayarak tamamlayın.
- Mevcut bir kablonun üzerinden dal başlatmak için **W** tuşuna basıp kablonun üzerine tıklayın. Bağlanan dalın ucu dolu bir noktayla işaretlenir. Kabloların yalnızca kesişmesi elektriksel bağlantı oluşturmaz. Kesişime yakın bir dal için kablo üzerinde kesişimin yanına tıklayın.
- Kabloyu tamamladıktan sonra üzerine tıklayın. Kare tutamaç köşeyi, yuvarlak tutamaç kablo parçasını taşır. Bir dallanma noktasını doğrudan sürükleyerek bağlı kabloları birlikte taşıyabilirsiniz. Her sürükleme tek adımda geri alınır.
- Bir kablo parçasına sağ tıklayıp **Yol noktası ekle** ile yeni tutamaç yerleştirin. Köşeye sağ tıklayarak kaldırabilir veya **Kablo yolunu sıfırla** ile otomatik güzergâha dönebilirsiniz.
- **N** ile net aracını açıp bir pine, kabloya veya bağlantı noktasına tıklayın. Aynı netin kabloları ve pinleri mavi görünür. Besleme sembollerinde aynı etikete sahip uçlar aynı nete bağlanır. Boş alana tıklamak veya **Esc** vurguyu temizler.
- Paletten **Net etiketi** yerleştirip sağ panelden adını girin. Projedeki diğer sayfalarda da aynı adı taşıyan etiketler elektriksel olarak bağlanır.
- **Ctrl+F** ile bileşen, değer, pin veya net adı bulun. Net sonuçları uç sayısıyla listelenir; seçince ilk bağlantı ucuna gidilir ve net vurgulanır. **Şema → Net listesi** ve **Şema → Şema kontrolü** bağlantıları, açık uçları, birleştirilmiş beslemeleri, aynı hatta bağlanan push-pull çıkışlarını ve kaynağı tanımsız besleme girişlerini gösterir. Kullanılmayan pine gelip **X** tuşuna basın veya **Şema → Kullanılmayan pin** aracını açıp pine tıklayın. X konan uç için bağlanmamış pin uyarısı gösterilmez. Aynı işlem işareti kaldırır. Bir pine kablo bağlarsanız X temizlenir.
- Kontrol sekmesinde uyarıları türüne göre süzebilirsiniz. Uyarıyı seçip **Gerekçeyle kabul et** ile kararınızı proje dosyasına kaydedin. **Kabul edilenleri göster** ile gerekçeyi görüntüleyebilir, düzenleyebilir veya kabulü kaldırabilirsiniz.
- Paletten seçilen sembol imleçte bir önizleme olarak görünür. **R** yerleştirmeden önce önizlemeyi, seçim aracındayken seçili bileşenleri döndürür. Referans ve değer yazıları yatay kalır. Kablo çizerken en yakın pin bir halkayla gösterilir.
- **Delete** seçili bileşenleri, kabloları veya bağlantı noktalarını siler. Bir bağlantı noktasını silmek, ona bağlı kabloları da siler. **Esc** etkin aracı iptal eder. **F** şemayı ekrana sığdırır.
- **Ctrl+Z** son şema düzenlemesini geri alır. **Ctrl+Y** düzenlemeyi yineler. Kısayollar **Düzenle** menüsünde de görünür.
- **Ctrl+C**, **Ctrl+V** ve **Ctrl+D** bileşen gruplarını iç bağlantılarıyla kopyalar, yapıştırır veya çoğaltır. **Düzenle** menüsünden parçaları aynalayabilir, hizalayabilir ve eşit aralıklarla dağıtabilirsiniz.
- **T** ile şemaya not ekleyin. Bir notu düzenlemek için çift tıklayın.
- **Şema** menüsünden özel sembol çizebilir veya seçili bileşeni değiştirebilirsiniz. Sembol editöründe iki noktaya tıklayarak çizgi çizin. **Pin ekleme** açıkken konumları çizimden seçip pin numaralarını, adlarını ve türlerini tabloda düzenleyin. Bileşen değiştirirken aynı pin numarası veya anahtarına sahip bağlantılar korunur.
- **Şema → Özel sembolü düzenle** ile kayıtlı çizimi yeniden açın. Bağlı pinlere yapılan değişikliklerin önizlemesi, korunacak ve kaldırılacak bağlantıları gösterir.
- **Şema → Devre blokları** ile seçili parçaları aralarındaki kablolarla birlikte bir blok dosyasına kaydedip başka bir sayfaya veya projeye ekleyebilirsiniz. Menüde Arduino Uno buton girişi örneği de bulunur. Devre, girişin dahili pull-up özelliği etkin olacak şekilde kullanılmak üzere çizilmiştir.
- Yeni bileşenler tüm sayfalardan benzersiz bir referans alır. Eski projelerdeki yinelenen referanslar açılışta düzeltilir. Sağ paneldeki **Bileşen özelliklerini düzenle** ile referansı, değeri, toleransı ve üretici parça kodunu değiştirebilirsiniz. Referans değiştiğinde bağlı kablolar korunur.
- Aynı pencerede etiketi **yerel** veya **proje genelinde** kullanabilirsiniz. **Sayfa portu** için yön seçin ve diğer uca gitmek için port gövdesine çift tıklayın. **Sinyal demeti** için `D[0..7]` gibi ad girip demete çift tıklayarak bir hat çıkarın.
- Ayrı bir sayfayı **Şema → Sayfalar → Bu sayfayı alt devre olarak tanımla** komutuyla kaynak yapın. Sayfaya port ekleyin ve diğer sayfadan **Bağlı alt devre örneği ekle** komutunu kullanın. Örneğin gövdesine çift tıklayarak kaynağı açın. Kaynak port değişiklikleri örneklere yansır. Kaldırılan bağlı portlar şema kontrolünde gösterilir.
- Palette tekli **Op-amp**, **Zener diyot** ve **AND, NAND, OR, NOR, XOR, XNOR, NOT** kapıları bulunur. Mantık kapısı sembollerinde girişler solda, çıkış sağdadır. **Çift op-amp ekle** iki çizim birimini tek fiziksel parça olarak ekler. Diğer çok birimli bileşenler için **Seçili birimleri tek pakete bağla** seçeneği vardır. **Düzenle → Seçili bileşenleri topluca düzenle** ile değer, tolerans veya üretici kodunu gruba uygulayın.
- Kabloya sağ tıklayıp **Güzergâh öner** ile aradaki sembolleri dolaşan bir yol önizleyin. **Şema → KiCad kütüphanesi içe aktar** ile `.kicad_sym` dosyasından sembol seçin.
- **Test noktası** sembolünün özelliklerinde beklenen gerilim ve ölçüm koşulunu yazın. **Şema → Test noktaları** bütün uçları netleriyle listeler.
- Tekerlekle yakınlaşın, orta tuşla görünümü kaydırın. Sağ panelden seçili bileşenin değerini düzenleyin.

**Arduino kartları** grubunda Uno R3, Nano (ATmega328P), Mega 2560 Rev3, Leonardo, Uno R4 Minima, Arduino Pro Mini (ATmega328P) ve SparkFun Pro Micro (ATmega32U4) bulunur. Pro Mini sembolü FTDI programlama başlığını da içerir. **ESP32 kartları** grubunda ESP32 DevKitC V4 (WROOM-32E), ESP32-S3 DevKitC-1 v1.1 (WROOM-1) ve ESP32-C3 DevKitM-1 bulunur. Bunlar şema sembolleridir.

**Raspberry Pi kartları** grubu, B+ ve sonraki standart 40 pinli Pi bilgisayarları ile Zero modelleri için ortak GPIO sembolü içerir. Pico (RP2040) ve Pico 2 (RP2350) aynı 40 pinli kart yerleşimiyle ayrı parça adları altında bulunur. Pin etiketlerinin başındaki sayı fiziksel pin numarasıdır.

**Motorlar ve ses** grubunda servo, iki tip step motor, DC motor, titreşim motoru ve buzzer bulunur. **Ekranlar ve göstergeler** grubunda ham 7 segmentler, dot matrisler, paralel ve I²C karakter LCD'leri, TM1637, Nokia 5110 ve SSD1306 bulunur. Genel 7 segment ve matris sembollerinde uçlar işlevlerine göre adlandırılır. Dot matriste `ROW` anot, `COL` katottur. Saat tipi 7 segmentte çift noktanın ayrı `COL_A` ve `COL_K` uçları vardır.

**Kablosuz modüller** grubunda modül veya adaptör kartı varyantı sembol adında belirtilir. **Entegreler** zamanlama, sayısal mantık, analog ve ses, sürücüler, arabirim ve bellek gruplarına ayrılır. **Mikrodenetleyiciler** grupları seçilen PDIP kasadaki fiziksel pin numaralarını gösterir.

**Kontrol** sekmesi üst üste gelen pinleri, elektriksel bağlantı kurulmamış T uçlarını ve beslemeye bağlanan push-pull çıkışlarını şemada halkayla işaretler. Belirli 3,3 V kartların GPIO uçlarına yüksek seviyeli hatlar bağlandığında ve sinyal girişine bağlı bir açık drenaj/kolektör çıkışının pull-up direnci bulunamadığında da uyarı verir. Seviye denetimi yerleşik kart profilleri ve adından gerilimi okunabilen hatlarla çalışır.

**Şema → 74HC00 (çok birimli)** ile NAND birimlerini `U1A`–`U1D` ve ortak VCC/GND birimini `U1E` olarak ayrı yerleştirin. Aynı paketin birimleri normal proje sayfalarına dağıtılabilir. Malzeme listesi paketi bir kez sayar. Netlist ve PCB aktarımı fiziksel pin numaralarını kullanır.

## Örnekler ve simülasyon

**Dosya → Örnek devreler** menüsünden Uno R3 PWM LED ve buton, RC zamanlama, transistörlü röle sürücüsü ve yarım dalga doğrultucu açılabilir. Uno örneğinde buton D2 ile GND arasındadır ve D9, 220 Ω direnç üzerinden LED'i sürer.

**Şema → Temel devre simülasyonu** direnç, kondansatör, bobin, pil, gerilim kaynakları, diyot, LED, Zener, NPN, PNP, N/P kanal MOSFET, anahtar, buton ve SPDT röle içeren devrelerde gerilim ve akım grafikleri çizer. Yarı iletkenler için yaklaşık modeller kullanılır. Transistör akımları, pine doğru aktığında pozitif görünür. **Buton · MOSFET ve röle kontağı** örneğinde buton, MOSFET üzerinden röleyi sürer ve kontak LED'i yakar.

**Ekranlar** sekmesi, ham 7 segment ve LED matris için hesaplanan LED akımlarından o anda yanan parçaları gösterir. SSD1306 ve TM1637 simüle edilen saat ve veri hatlarını, HD44780 LCD paralel veya PCF8574 üzerinden yazma işlemlerini, Nokia 5110 ise seri ekran komutlarını okuyabilir. **Dosya → Örnek devreler** menüsündeki bağlı OLED, TM1637 ve karakter LCD devrelerinden başlayın. Onaltılık test verisiyle ekranı doğrudan deneme seçeneği de vardır. Bu modeller ekran sürücüsünün yazma davranışını gösterir.

**74HC00**, **74HC14** ve **74HC595** örneklenmiş mantık seviyeleri ve yaklaşık çıkış dirençleriyle çalışır. **Dosya → Örnek devreler → 74HC595 · 7 segment sürücü** örneğinde, **Ekranlar** sekmesindeki zaman sürgüsüyle göstergenin 1'den 2'ye geçişini izleyin.

**Uno yazılımı · Buton, PWM ve 7 segment** örneği, butonu okuyup LED'i PWM ile sürer ve 74HC595 ile göstergedeki rakamı değiştirir. Şema notunun ilk satırına `FW A1` gibi Uno referansını yazın. `pinMode(2, INPUT_PULLUP)` girişi dahili dirençle yukarı çeker. `if (digitalRead(2) == LOW) analogWrite(5, 128);` komutu buton basılıysa D5'te yaklaşık %50 görev oranı üretir. D3, D5, D6, D9, D10 ve D11 PWM destekler. Simülatör notu bir kez sırayla işler. Örneği izlemek için 10 ms süre ve 120 adım seçin.

**Uno HEX · Donanımsal PWM ve 7 segment** örneği ATmega328P makine kodunu 16 MHz zamanlamayla yürütür. **Temel devre simülasyonu → Uno HEX yükle** ile kendi Intel HEX dosyanızı oturumda bağlayın. Bu model AVR komutlarının bir alt kümesini, GPIO'yu ve kesmesiz Timer0 Fast PWM'i kapsar. Dijital devre pinleri simülasyon adımlarında örneklenir, bu yüzden daha hızlı sinyaller için adım sayısını artırın. Örnek için 12 ms ve 240 adım kullanabilirsiniz.

- Dijital test kaynağı için darbe kaynağına `BIT / adım ms / yüksek V / 0101` girilebilir. OLED ve LCD I²C denemeleri için `I2C CLK` ve `I2C DATA`, TM1637 için `TM1637 CLK` ve `TM1637 DATA` aynı dört alanlı biçimi kullanır. Son alanda aktarım baytlarını onaltılık yazıp işlemleri `|` ile ayırın. Örnek devrelerde eşlenmiş saat ve veri kaynakları hazırdır.
- SSD1306 için varsayılan I²C adresi `0x3C`, PCF8574 için `0x27`'dir. Gerekirse bileşen değerinin sonuna `@0x3D` veya `@0x3F` ekleyin.

- Darbe kaynağı `düşük V / yüksek V / gecikme ms` biçiminde girilir. Düşük gerilime dönmesi için dördüncü alan olarak darbe süresini ms cinsinden ekleyin.
- Sinüs kaynağı `ofset V / tepe V / frekans Hz` biçiminde girilir. Zener için değer, nominal kırılma gerilimidir.
- Anahtar ve butonda `ON` veya `OFF` ilk durumu belirler. Örneğin `OFF / 2 / 4`, kontağı 2. ms'de kapatır ve 4 ms sonra yeniden açar. Rölede `5 V / 70 Ω` bobinin çekme gerilimini ve direncini, MOSFET'te `2 V / 0.1 Ω` eşik gerilimini ve iletim direncini belirler.

## Proje dosyaları

**Ctrl+S**, tüm şema sayfalarını, bağlantıları, notları, kullanılan özel sembolleri, kılıf eşlemelerini, özel kılıfları, PCB yerleşimini ve eklenen 3B dosyaları tek `.devre` dosyasına kaydeder.

Windows'ta `.devre` dosyalarının simgesini ve **Birlikte aç** seçeneğini kaydetmek için proje klasöründe `python -m devre_atolyesi.register_project_type` komutunu çalıştırın. Dosya Gezgini'nde **Birlikte aç** menüsünden **Devre Projesi** seçilebilir.

**Şema → Sayfalar** menüsünden sayfa ekleyin, yeniden adlandırın veya silin. Üstteki seçiciden sayfalar arasında geçin. Her sayfanın geri alma geçmişi ayrıdır.

**Sayfaları sürükleyerek sırala**, **Sayfa bul** ve yer imi komutları projedeki sayfalara ulaşmayı kolaylaştırır. **Pafta ve revizyon ayarları** PDF’de projenin adını, revizyonunu, sayfa numarasını ve seçili kâğıt biçimini kullanır.

**Dosya → Malzeme listesi** proje genelindeki parçaları değer, tolerans, üretici parça kodu, adet ve referanslarıyla gösterir. **Dosya → Dışa aktar** ile tüm sayfaları PDF, etkin sayfayı PNG veya malzeme listesini CSV olarak alın. Sık kullanılan devreleri **Şablon olarak kaydet** ile saklayın, **Şablondan yeni proje** ile düzenlenebilir bir kopya açın. Uygulama beklenmedik şekilde kapandıysa açılışta kurtarma kopyası sunulur.

**Dosya → Montaj varyantları** ile bir varyant seçin veya oluşturun. Bileşen özelliklerinden varyanta göre takılmayan parçaları ve muadil üretici kodlarını belirtin. **Netlist olarak kaydet** bağlı bileşen pinlerini CSV’ye yazar. **Başka projeyle karşılaştır** eklenen, silinen ve değişen bileşenleri şemadaki konumlarıyla gösterir.

Eski bir şemayı açmak için dosya penceresinde **Tüm dosyalar** seçeneğini kullanın. **Ctrl+S** açılan şemayı yeni bir `.devre` projesi olarak kaydeder.

## Baskı devre

- Şemada parçayı seçip **PCB kılıfı ve pad eşlemesi** düğmesine basarak kılıfı ve pinlerin pad numaralarını düzenleyin. **Baskı Devre → Kılıf kütüphanesi ve KiCad içe aktarma** ile özel kılıf çizin veya `.kicad_mod` dosyası açın. Düzenleyici SMD, kaplamalı delik ve oval slot ile kaplamasız montaj deliği tanımlarını destekler.
- **Baskı Devre → Şemadan güncelle** fiziksel parçaları ve netleri karta aktarır. Uygulamadan önce parça, pad, yol ve via değişiklikleri listelenir. Şema araç çubuğunda **PCB'de bul** düğmesini seçip pine tıklayarak PCB'deki pedi vurgulayabilirsiniz.
- **Seç** modunda yolları, viaları, montaj deliklerini ve parçaları sürükleyin. Parça taşındığında ilgili otomatik netler yeni konumdan yeniden döşenir. Taşıma ve yol değişikliği tek adımda geri alınır. Çözüm bulunamayan bağlantılar açık olarak görünür. **Seçili yol / via kilidini değiştir** ile otomatik düzenlemeden ve elle taşımadan koruyun. **Y** yol modunu, **V** via ekleyip sonraki bakır katmana geçmeyi açar.
- **Montaj deliği [H]** ile kaplamasız vida deliği yerleştirin. Çapı ve gerekiyorsa oval deliğin uzunluğunu ve açısını ayarlayıp kartı tıklayın. Deliği **Seç** modunda sürükleyebilir veya seçip **Delete** ile kaldırabilirsiniz.
- **Otomatik yol** açık bağlantılar için etkin bakır katmanlarında yol arar. Açık bağlantı kalmadığında otomatik yolu ya da bileşeni seçip düğmeye tekrar basarak bağlı otomatik yolları yenileyin. **Yol öncelikleri** penceresinde güç veya kritik sinyal netlerini sıralayın. Sıra `.devre` dosyasına kaydedilir. **Seçili netleri yeniden döşe** seçili netlerin otomatik yollarını yeniler. **SMD · yoğun PCB yönlendirme** kalabalık bir kartta bu akışı denemenizi sağlar.
- Elle çizerken **Yol köşeleri** seçicisinden 45° veya 90° tercih edin. **Yol genişliği** çizilmekte olan katmandaki önizlemeye uygulanır. **Kart sınırı, bakır ve üretim ayarları** içinden `F.Cu` ve `B.Cu` katmanlarına besleme dolguları ekleyebilirsiniz.
- **Diferansiyel çiftler** sekmesinde netleri, en küçük aralığı, uzunluk toleransını ve isteğe bağlı hedefi belirleyin. **Baskı Devre → Diferansiyel çift uzunluğunu eşle** uygun bakır yol parçasına 45° sapma ekler. Uzunluk hesabı kart düzlemindeki yol merkez çizgilerinin toplamını kullanır.
- Elle yol çizerken önizleme, padleri, başka netlerin bakırını ve yasak bölgeleri dolaşabilen geçerli bir yol arar. Kırmızı önizleme o konumda yolun eklenemediğini gösterir. **Kart kontrolü** açıklık, kopuk net, kısa devre, kart kenarı ve delik ihlallerini kart üzerinde işaretler.
- **Baskı Devre → Kart sınırı, bakır ve üretim ayarları** kart çokgenini, dolguları, baskı yazılarını, montaj deliklerini ve net kurallarını düzenler. Dolguda **Termal açıklık** ve **Köprü** değerlerini girerek padlere dört kollu bağlantı verin. **Yasak bölgeler** sekmesinde bakır katmanlarını ve bileşen kısıtını seçin. **Üretim sınırları** sekmesinde üreticinin yol, açıklık, delik, pad halkası ve kart kenarı sınırlarını mm cinsinden girin.
- Net kurallarında tam net adlarına ek olarak `SPI_*` veya `*` gibi kalıplar kullanılabilir. En uzun önek eşleşmesi uygulanır; tam net adı kalıptan önceliklidir.
- **Üretim ZIP'i dışa aktar** Gerber, delik, malzeme listesi ve dizgi konumu dosyalarını üretir. SMD bulunan yüzlerde lehim pastası katmanı eklenir. Malzeme listesi üretici parça kodlarını ve varsa seçili montaj varyantının muadillerini içerir. Dizgi CSV'si tek yüzlü SMD parçalarının konumunu mm cinsinden ve dönüşünü üstten bakış koordinatlarında verir. **Gerber ve delik önizlemesi** ile bu ZIP'i veya desteklenen Gerber ve ondalıklı Excellon dosyalarını açıp katmanları ayrı ayrı inceleyin.
- **Dosya → Örnek devreler → NTC · SMD sensör kartı** ile 23×19 mm kartın şemasını, 0603 padlerini, termal bağlantılı GND dolgusunu ve üretim arşivini deneyin.
- **3B Görünüm** bölümünde sol tuşla kartı döndürün, bir parçaya tıklayarak model seçicisini eşleyin, orta tuşla kaydırın ve tekerlekle yakınlaşın. **Üst** ve **Alt** doğrudan ilgili yüze bakar. **Perspektif** açılı görünüme döner. PCB'de bileşeni seçip **Baskı Devre → Seçili parçayı 3B görünümde aç** ile parçaya yakınlaşın. Ek model yüklemek için **3B model seç** düğmesini, konum, ölçek ve dönüş için **Hizala** düğmesini kullanın. STL, OBJ, gömülü tamponlu glTF 2.0 ve GLB modelleri içe aktarılabilir. STEP/STP içe aktarmak için Python 3.13 veya 3.14 kullanın ve `py -3.13 -m pip install -r requirements-step.txt` komutuyla isteğe bağlı CAD çekirdeğini kurun. STEP üçgen ağı proje dosyasına kaydedildiğinden, sonraki açılışlarda aynı bağımlılık gerekmez.
- **Montaj kontrolü** tahmini vida başlarını ve 6 mm standoff'ları gösterir. Gövde sınırları kesişirse, vida başı payı çakışırsa veya bir parça kart dışına taşarsa önizleme işaretler. Hesap, kılıf veya ekli 3B modelin x/y sınırlarını kullanır.

## Proje yapısı

| Yol | İçerik |
| --- | --- |
| `main.py` | Masaüstü uygulamasının giriş noktası |
| `launch.pyw` | Windows penceresiz başlatıcı |
| `devre_atolyesi/window.py` | Ana pencere, palet ve dosya işlemleri |
| `devre_atolyesi/project.py` | `.devre` proje dosyasını okuma, yazma ve eski şemaları içe aktarma |
| `devre_atolyesi/schematic/` | Bileşen kütüphanesi, bağlantılar ve şema editörü |
| `devre_atolyesi/pcb/` | Baskı devre editörü, kılıflar, denetimler ve üretim dosyaları |
| `devre_atolyesi/preview3d/` | Etkileşimli 3B kart görünümü |

## Geliştirme kontrolleri

Kritik şema bağlantısı, ERC, geri alma/yineleme, çok sayfalı proje, analog/dijital simülasyon, PCB üretim çıktısı, otomatik yönlendirme ve 3B model içe aktarma kontrollerini çalıştırmak için proje kökünde `py -m unittest discover -s tests -v` komutunu kullanın. STEP testi CAD çekirdeği yoksa atlanır. Gerber/Excellon dışa aktarımı proje içindeki CAM okuyucusuyla da geri açılıp kontrol edilir.
