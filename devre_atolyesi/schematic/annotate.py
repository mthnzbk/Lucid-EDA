from collections import defaultdict

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout,
)

from .model import SCHEMATIC_MARKERS, Schematic


def _sort_key(part, order: str):
    x, y = part.position
    return (y, x, part.ref) if order == "lr_tb" else (x, y, part.ref)


def annotate_pages(
    pages: dict[str, Schematic], *, active_only: str | None = None, order: str = "lr_tb",
) -> dict[str, int]:
    """Renumber component references deterministically while preserving UIDs and multi-unit packages."""
    target_pages = {active_only: pages[active_only]} if active_only and active_only in pages else pages
    occupied: set[str] = set()
    for page_name, sheet in pages.items():
        if page_name not in target_pages:
            occupied.update(ref.casefold() for ref in sheet.components)
        occupied.update(ref.casefold() for ref in sheet.junctions)
        occupied.update(ref.casefold() for ref in sheet.notes)

    counters: dict[str, int] = defaultdict(int)
    package_refs: dict[str, str] = {}
    planned: dict[str, list[tuple[str, str]]] = {}

    def next_free(prefix: str) -> str:
        while True:
            counters[prefix] += 1
            candidate = f"{prefix}{counters[prefix]}"
            if candidate.casefold() not in occupied:
                occupied.add(candidate.casefold())
                return candidate

    for page_name, sheet in target_pages.items():
        items = [
            part for part in sheet.components.values()
            if part.kind not in SCHEMATIC_MARKERS and not part.options.source
        ]
        items.sort(key=lambda part: _sort_key(part, order))
        renames: list[tuple[str, str]] = []
        for part in items:
            symbol = sheet.symbol(part.kind)
            prefix = symbol.prefix or "U"
            if part.options.package:
                pkg = part.options.package
                if pkg not in package_refs:
                    package_refs[pkg] = next_free(prefix)
                base_ref = package_refs[pkg]
                new_ref = f"{base_ref}{part.options.unit}"
                occupied.add(new_ref.casefold())
            else:
                new_ref = next_free(prefix)
            if part.ref != new_ref:
                renames.append((part.ref, new_ref))
        planned[page_name] = renames

    changes: dict[str, int] = {}
    for page_name, renames in planned.items():
        if not renames:
            continue
        sheet = target_pages[page_name]
        temps = [(old, f"__ANN_{idx}_{old}") for idx, (old, _) in enumerate(renames)]
        for old, temp in temps:
            sheet.rename_component(old, temp)
        for (_, temp), (_, new_ref) in zip(temps, renames):
            sheet.rename_component(temp, new_ref)
        for part in sheet.components.values():
            if part.options.package and part.options.package in package_refs:
                from dataclasses import replace
                part.options = replace(part.options, package_ref=package_refs[part.options.package])
        changes[page_name] = len(renames)
    return changes


class AnnotateDialog(QDialog):
    def __init__(self, parent, current_page: str):
        super().__init__(parent)
        self.setWindowTitle("Referansları otomatik numaralandır")
        self.resize(410, 190)
        layout = QVBoxLayout(self)
        note = QLabel("Bileşen referansları konum sırasına göre yeniden numaralandırılır. Kablo ve PCB bağlantıları korunur.")
        note.setWordWrap(True)
        layout.addWidget(note)

        form = QFormLayout()
        self.scope = QComboBox()
        self.scope.addItem(f"Yalnızca etkin sayfa ({current_page})", "active")
        self.scope.addItem("Tüm proje sayfaları", "all")
        form.addRow("Kapsam", self.scope)

        self.order = QComboBox()
        self.order.addItem("Soldan sağa, yukarıdan aşağı", "lr_tb")
        self.order.addItem("Yukarıdan aşağı, soldan sağa", "tb_lr")
        form.addRow("Sıralama", self.order)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Numaralandır")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def options(self) -> tuple[str, str]:
        return self.scope.currentData(), self.order.currentData()
