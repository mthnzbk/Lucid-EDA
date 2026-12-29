# AGENTS.md — Lucid EDA

PySide6 masaüstü EDA uygulaması: Şema editörü, analog/mantık/AVR simülasyonu, 2 katmanlı PCB editörü (Gerber/Excellon üretimi) ve 3B kart görünümü.

## Ortam ve Giriş Noktaları
- **Sanal ortam:** `.venv` (`--system-site-packages --without-pip` ile hafif kurulum, global Python 3.15 PySide6 6.12.1'i kullanır; `uv` ile paket kopyalama yapma).
- **Paket tanımı:** `pyproject.toml` (`PySide6>=6.8,<7` + `[tool.uv] managed = false`; `pyside6-mcp` kesinlikle eklenmez).
- **Giriş:** Kökte `main.py` (uygulama), `launch.pyw` (Windows GUI başlatıcı), `build_nuitka.py` (Nuitka derleme betiği) ve `installer.iss` (Inno Setup kurulum betiği).
- **Testler:** `.venv\Scripts\python.exe -m unittest discover -s tests -v`

## Mimari Harita
- `main.py`, `launch.pyw`, `build_nuitka.py`, `installer.iss` — Kök giriş noktaları ve paketleme/kurulum betikleri.
- `docs/` — Tutorial mantığıyla hazırlanmış kullanım belgeleri (`README.md`, `01-baslangic.md`..`06-mikrodenetleyici-ve-kilif-kutuphanesi.md`).
- `lucid_eda/window.py` — `MainWindow` (+ `window_pcb.py`, `window_project.py`, `properties_panel.py`, `ui_preferences.py`, `workspace_tools.py`, `inspector_tools.py`, `symbol_tools.py`, `advanced_tools.py`, `hierarchy_tools.py`).
- `lucid_eda/project.py`, `outputs.py`, `reports.py`, `recovery.py` — `.lcde` SQLite/plist formatı, ERC, BOM/PDF/PNG/CSV, kurtarma.
- `lucid_eda/simulation_dialog.py`, `sim_tabs.py`, `sim_pro_tabs.py`, `sim_plot.py`, `help_dialog.py`, `symbol_editor.py`, `component_fields.py` — Simülasyon arayüzü, parametre tarama/UART seri monitör, mantık analizörü/Monte Carlo, çoklu izli osiloskop/Bode, uygulama içi yardım, sembol editörü, bileşen alanları.
- `lucid_eda/schematic/` — Şema modeli (`model.py`, `document.py`, `network.py`, `operations.py`), kütüphane (`library.py`, `catalog.py`, `catalog_mcu_avr_pic.py`, `catalog_esp32.py`, `catalog_stm32.py`, `catalog_stm32_boards.py`, `packages.py`, `favorites.py`, `templates.py`), örnekler (`demo.py`, `examples_extra.py`), çizim/editör (`symbol_art.py`, `graphics.py`, `scene_routing.py`, `wire_assist.py`, `annotate.py`, `quick_add.py`, `view.py`, `editor.py`), simülasyon (`sim_models.py`, `sim_extra.py`, `sim_power.py`, `sim_sweep.py`, `sim_montecarlo.py`, `sim_analysis.py`, `spice_export.py`, `logic_analyzer.py`, `live_sim.py`, `simulation.py`, `logic_simulation.py`, `digital_display.py`, `display_simulation.py`, `firmware.py`, `avr_hex.py`).
- `lucid_eda/pcb/` — Model/DRC (`schema.py`, `geometry.py`, `drc.py`, `model.py` facade), editör (`editor_helpers.py`, `pcb_tools.py`, `pcb_pro_ops.py`, `pcb_router_pro.py`, `outline_import.py`, `pcb_layers.py`, `pad_dialog.py`, `silk_import.py`, `view_render.py`, `view_interaction.py`, `view.py`, `editor.py`), otomatik yönlendirme (`route_geom.py`, `autorouter.py`), kılıflar (`footprints.py`, `smd_footprints.py`, `extra_footprints.py`, `stm32_footprints.py`, `footprint_families.py`, `footprint_library.py`, `footprint_editor.py`, `footprint_wizard.py`, `assignment_dialog.py`), örnekler (`example.py`, `examples_extra.py`), üretim/CAM (`fabrication.py`, `panelize.py`, `panel_dialog.py`, `cam_reader.py`, `cam_viewer.py`), ayarlar (`settings_dialog.py`, `length_tuning.py`, `connectivity.py`).
- `lucid_eda/preview3d/` — `QPainter` 3B projeksiyon (`geometry.py`, `parts3d.py`, `parts3d_tht.py`, `canvas.py`, `view.py`) ve OBJ/STL/glTF/GLB/STEP yükleyici (`gltf.py`, `mesh.py`).
- `tests/` — `test_regressions.py`, `test_pcb_and_ui.py`, `test_schematic_enhancements.py`, `test_mcu_library.py`, `test_pcb_sim_3d_enhancements.py`, `test_advanced_features.py`, `test_live_sim_and_pcb_pro.py`, `test_examples_and_live_meters.py`, `test_footprints_and_3d.py`.

## Zorunlu Kurallar
1. **500 satır sınırı:** Her `.py` dosyası en fazla **500 satır** olmalıdır.
2. **Yalnızca 2 bakır katmanı:** PCB sadece `F.Cu` ve `B.Cu` katmanlarını destekler (`In1.Cu`/`In2.Cu` ve 4 katman desteği yok).
3. **UI stilini koru:** Mevcut renk paleti, fontlar, yerleşim ve widget stili bozulmaz.
4. **PySide6 MCP kullanımı:** `launch_app(cwd=".")` ile başlat; `screenshot()` + `get_widget_tree()` ile incele; iş bitince `stop_app()` ile kapat.
5. **Tutorial belgelendirme (`docs/`):** Her yeni özellik ve kullanım akışı, `docs/` dizini altında tutorial mantığıyla (adım adım, kısayol ve örnek akışlarla, `docs/README.md` dizinine bağlı) nizami şekilde belgelendirilir.
6. **PowerShell betiği (`.ps1`) yasağı:** Hiçbir koşulda `.ps1` dosyası (PowerShell betiği) oluşturulmayacak ve kullanılmayacaktır.

## Token Tasarrufu Protokolü
- Önce bu dosyayı oku; dosya ağacını yeniden taramak yerine haritadan doğrudan ilgili modüle git.
- Büyük dosyaları baştan sona okuma: önce `Select-String` / `rg -n` ile hedef sembolü bul, sonra `read_file` ile dar `StartLine`–`EndLine` aralığı oku.
- Bağımsız okuma, arama ve düzenlemeleri tek turda paralel çağır.
- Doğrulamada önce ilgili tekil test sınıfını/dosyasını çalıştır; yalnızca finalde tam `unittest discover` çalıştır.

## Doğrulama Komutları (PowerShell 5.1)
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
Get-ChildItem -Path "O:\Lucid EDA" -Filter "*.py" -Recurse | Where-Object { $_.FullName -notmatch '\\(\.venv|__pycache__)\\' } | ForEach-Object { $c = (Get-Content $_.FullName).Count; if ($c -gt 500) { "$($_.FullName): $c" } }
```
