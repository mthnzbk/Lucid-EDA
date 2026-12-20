from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QListWidget, QListWidgetItem, QTextBrowser, QVBoxLayout,
)

SHORTCUTS_MD = """# Klavye Kısayolları

## Şema Editörü
- **W**: Kablo çizme aracı
- **N**: Net etiketi aracı
- **A**: Hızlı bileşen ekleme penceresi
- **T**: Şema notu ekle
- **X / U**: Kullanılmayan pin işareti
- **R**: Seçili bileşeni döndür
- **Space**: Kablo köşe yönünü değiştir
- **Delete**: Seçimi sil
- **F**: Tüm şemayı sığdır
- **Ctrl+F**: Bileşen veya pin bul
- **Ctrl+C / Ctrl+V / Ctrl+D**: Kopyala / Yapıştır / Çoğalt

## Baskı Devre (PCB) Editörü
- **Y**: Bakır yol çizme
- **V**: Via ekle (yol çizerken katman değiştirir)
- **H**: Montaj deliği ekle
- **M**: Mesafe ölçüm cetveli
- **R**: Seçili bileşeni veya silkscreen metnini döndür
- **Shift + Tık**: Çoklu bileşen seçimi (hizalama için)
- **Delete**: Seçili yolu, viayı, deliği veya silkscreen metnini sil
- **F**: Kartı görünüme sığdır
- **Esc**: Seçme aracına dön
"""


def docs_root() -> Path:
    return Path(__file__).resolve().parent.parent / "docs"


def load_help_topics() -> list[tuple[str, str]]:
    topics: list[tuple[str, str]] = []
    root = docs_root()
    if root.is_dir():
        for md in sorted(root.glob("*.md")):
            text = md.read_text(encoding="utf-8")
            first_line = next((line.lstrip("# ").strip() for line in text.splitlines() if line.strip()), md.stem)
            topics.append((first_line, text))
    topics.append(("Klavye Kısayolları", SHORTCUTS_MD))
    return topics


class HelpDialog(QDialog):
    def __init__(self, parent=None, *, initial_topic: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Devre Atölyesi — Kılavuz ve Eğitimler")
        self.resize(880, 580)

        layout = QVBoxLayout(self)
        split = QHBoxLayout()
        self.topics_list = QListWidget()
        self.topics_list.setMaximumWidth(260)
        self.viewer = QTextBrowser()
        self.viewer.setOpenExternalLinks(True)
        split.addWidget(self.topics_list)
        split.addWidget(self.viewer, 1)
        layout.addLayout(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.topics = load_help_topics()
        self.topics_list.currentRowChanged.connect(self._show_topic)
        target_row = 0
        for idx, (title, _) in enumerate(self.topics):
            QListWidgetItem(title, self.topics_list)
            if initial_topic and initial_topic.casefold() in title.casefold():
                target_row = idx
        if self.topics:
            self.topics_list.setCurrentRow(target_row)

    def _show_topic(self, row: int):
        if 0 <= row < len(self.topics):
            self.viewer.setMarkdown(self.topics[row][1])
