# Yapılacaklar Listesi

- [x] **Qt Yerelleştirme (i18n) ile Dil Desteği**: `QTranslator`, `QLocale`, `.ts` dosyaları (`lucid_eda/translations/`), tam sözlük (`lucid_eda/i18n_catalog.py`) ve canlı widget-ağacı çevirisi (`lucid_eda/i18n.py`). Varsayılan **İngilizce**, alternatif **Türkçe**.
- [x] **PCB Panelleme (V-Scoring ve Mouse-Bites) & Multi-Design Panelization**: `lucid_eda/pcb/panelize.py`, `panel_dialog.py` (Tek Tasarım + Çoklu Tasarım sekmeleri, breakaway rayları, `vscore-kesim.gko` Gerber katmanı ve PCB önizleme).
- [x] **Parametrik PCB Şekilleri**: Dikdörtgen, daire, altıgen, sekizgen, üçgen ve çokgen (`lucid_eda/pcb/board_shapes.py` + `BoardShapeDialog` + `BoardSettingsDialog` hazır şekil menüsü).
- [x] **Şema ve PCB için mm / inç Birim Desteği**: Varsayılan `mm`, alternatif `in` (`i18n.py`, `pcb/unit_helpers.py`, şema durum çubuğu koordinatları, PCB ızgara/ölçüm/yol ölçüleri ve Görünüm menüsü seçicisi).
- [x] **PCB Kılıf Pad Tipi Desteği**: Kare (`square`), daire (`circle`), altıgen (`hexagon`) — Gerber (`%ADD..R`, `%ADD..P,..X6*`), `cam_reader`, DRC, autorouter, 3B önizleme, `PadEditDialog` ve `FootprintEditor`.
- [x] **MCU Çift Tık & Sağ Tık Context Menü ve HEX Yükleme**: `lucid_eda/schematic/context_menu.py`, `PartOptions.firmware_path` / `firmware_hex` kalıcı `.lcde` kaydı, sağ panel kısayolu ve tüm MCU'lar için `simulation_dialog.py` HEX yükleyici.
- [x] **Tüm Ekli Çipler için Simülasyon Desteği**: `lucid_eda/schematic/mcu_sim_registry.py` + `sim_chips.py` + `simulation.py` (tüm 308 kütüphane sembolü kapsamı, 3.3V/5V HEX yürütme).
- [x] **Tutorial Belgelendirme (`docs/`)**: [07-yerellestirme-panelleme-ve-gelismis-simulasyon.md](docs/07-yerellestirme-panelleme-ve-gelismis-simulasyon.md).
