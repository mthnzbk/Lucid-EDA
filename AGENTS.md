# AGENTS.md — Devre Atölyesi

PySide6 masaüstü EDA uygulaması: Şema editörü, analog/mantık/AVR simülasyonu, 2 katmanlı PCB editörü (Gerber/Excellon üretimi) ve 3B kart görünümü.

## Ortam ve Giriş Noktaları
- **Sanal ortam:** `.venv` (`python -m venv .venv` + `.venv\Scripts\python.exe -m pip install -r requirements.txt`; `uv` kullanma).
- **Paket tanımı:** `pyproject.toml` (yalnızca `PySide6>=6.8,<7`; `pyside6-mcp` kesinlikle eklenmez).
- **Giriş:** Kökte `main.py` (uygulama) ve `launch.pyw` (Windows GUI başlatıcı).
- **Testler:** `.venv\Scripts\python.exe -m unittest discover -s tests -v`

## Mimari Harita
- `main.py`, `launch.pyw` — Kök giriş noktaları.
- `devre_atolyesi/window.py` — `MainWindow` ve ana sekme/menü/dosya akışı (+ `workspace_tools.py`, `advanced_tools.py` mixinleri).
- `devre_atolyesi/project.py`, `outputs.py`, `reports.py`, `recovery.py` — `.devre` SQLite/plist formatı, ERC, BOM/PDF/PNG/CSV, kurtarma.
- `devre_atolyesi/simulation_dialog.py`, `symbol_editor.py`, `component_fields.py` — Simülasyon arayüzü, sembol editörü, bileşen alanları.
- `devre_atolyesi/schematic/` — Şema modeli (`model.py`, `document.py`, `network.py`, `operations.py`), kütüphane (`library.py`, `catalog.py`, `packages.py`), çizim ve editör (`graphics.py`, `editor.py`), simülasyon (`simulation.py`, `logic_simulation.py`, `digital_display.py`, `display_simulation.py`, `firmware.py`, `avr_hex.py`).
- `devre_atolyesi/pcb/` — PCB modeli/DRC (`model.py`), editör (`editor.py`), otomatik yönlendirme (`autorouter.py`), kılıflar (`footprints.py`, `footprint_library.py`, `footprint_editor.py`, `assignment_dialog.py`), üretim ve CAM (`fabrication.py`, `cam_reader.py`, `cam_viewer.py`), ayarlar (`settings_dialog.py`, `length_tuning.py`, `connectivity.py`).
- `devre_atolyesi/preview3d/` — Saf `QPainter` 3B projeksiyon (`view.py`) ve OBJ/STL/glTF/GLB/STEP yükleyici (`mesh.py`).
- `tests/` — Regresyon, PCB/DRC ve offscreen Qt testleri.

## Zorunlu Kurallar
1. **500 satır sınırı:** Her `.py` dosyası en fazla **500 satır** olmalıdır.
2. **Yalnızca 2 bakır katmanı:** PCB sadece `F.Cu` ve `B.Cu` katmanlarını destekler (`In1.Cu`/`In2.Cu` ve 4 katman desteği yok).
3. **UI stilini koru:** Mevcut renk paleti, fontlar, yerleşim ve widget stili bozulmaz.
4. **PySide6 MCP kullanımı:** `launch_app(cwd="O:/DevreAtolyesi")` ile başlat; `screenshot()` + `get_widget_tree()` ile incele; iş bitince `stop_app()` ile kapat.

## Token Tasarrufu Protokolü
- Önce bu dosyayı oku; dosya ağacını yeniden taramak yerine haritadan doğrudan ilgili modüle git.
- Büyük dosyaları baştan sona okuma: önce `Select-String` / `rg -n` ile hedef sembolü bul, sonra `read_file` ile dar `StartLine`–`EndLine` aralığı oku.
- Bağımsız okuma, arama ve düzenlemeleri tek turda paralel çağır.
- Doğrulamada önce ilgili tekil test sınıfını/dosyasını çalıştır; yalnızca finalde tam `unittest discover` çalıştır.

## Doğrulama Komutları (PowerShell 5.1)
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
Get-ChildItem -Path "O:\DevreAtolyesi" -Filter "*.py" -Recurse | Where-Object { $_.FullName -notmatch '\\(\.venv|__pycache__)\\' } | ForEach-Object { $c = (Get-Content $_.FullName).Count; if ($c -gt 500) { "$($_.FullName): $c" } }
```
