# 05 — Paketleme ve Windows Kurulumu

Bu bölüm, uygulamayı Nuitka ile tek klasöre derlemeyi ve Inno Setup ile `.devre` dosya uzantısı ilişkilendirmeli Windows kurulum paketi (`.exe`) hazırlamayı anlatır.

## 1. Ön Koşullar

- `.venv` içinde `nuitka` kurulu olmalıdır (gerekirse `pip install nuitka ordered-set zstandard`).
- Windows kurulumu için sistemde **Inno Setup 6** kurulu olmalıdır.

## 2. Nuitka ile Derleme (`build_nuitka.py`)

Önce komutun ve ikon/varlık yollarının doğru olduğunu test edin:

```powershell
.venv\Scripts\python.exe build_nuitka.py --dry-run
```

Ardından `--standalone` çıktısını (`dist\main.dist\DevreAtolyesi.exe`) oluşturun:

```powershell
.venv\Scripts\python.exe build_nuitka.py
```

Betik otomatik olarak:
- [`devre_atolyesi/assets/app.ico`](../devre_atolyesi/assets/app.ico) simgesini EXE ikonu olarak atar,
- `devre_atolyesi/assets` klasörünü (`app.ico`, `project.ico` dahil) çıktıya kopyalar,
- kullanılmayan ağır PySide6 modüllerini (`QtWebEngine*`, `QtQuick`, `QtQml`, `Qt3DCore`, `QtPdf` vb.) hariç tutar.

*(Tek çalıştırılabilir dosya için isteğe bağlı `--onefile` bayrağı kullanılabilir; ancak Inno Setup ile kurulum için `--standalone` daha hızlı açılış sağlar.)*

## 3. Inno Setup ile Kurulum Paketi (`installer.iss`)

1. Nuitka derlemesi bittikten sonra kök dizindeki `installer.iss` dosyasını **Inno Setup Compiler** ile açın (veya komut satırından `iscc installer.iss` çalıştırın).
2. Kurulum paketi `dist\installer\DevreAtolyesi-Setup-0.1.0.exe` olarak üretilir.
3. Bu kurulum:
   - Programı kurar, Başlat Menüsü / Masaüstü kısayollarını oluşturur,
   - `.devre` uzantısını `DevreAtolyesi.exe` ile ilişkilendirir ve `.devre` dosyalarına [`devre_atolyesi/assets/project.ico`](../devre_atolyesi/assets/project.ico) dosya simgesini atar.
