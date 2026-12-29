"""Context menu and Intel HEX firmware attachment helpers for schematic components."""

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from .avr_hex import read_hex
from .mcu_sim_registry import get_mcu_sim_profile, parse_intel_hex


def is_programmable_chip(component) -> bool:
    """Return True if the component represents a microcontroller or MCU dev board."""
    kind = str(getattr(component, "kind", "") or "")
    value = str(getattr(component, "value", "") or "")
    return get_mcu_sim_profile(kind, value) is not None


def choose_and_read_hex(parent, component_kind: str = "", current_path: str = "") -> tuple[str, str] | None:
    """Open a file dialog to choose and validate an Intel HEX firmware file."""
    start_dir = str(Path(current_path).parent) if current_path else ""
    path, _ = QFileDialog.getOpenFileName(
        parent,
        "Intel HEX Yazılımı Seç",
        start_dir,
        "Intel HEX (*.hex);;Tüm dosyalar (*)",
    )
    if not path:
        return None
    try:
        content = Path(path).read_text(encoding="utf-8", errors="replace")
        profile = get_mcu_sim_profile(component_kind)
        if profile is not None and profile.family == "avr":
            read_hex(content)
        else:
            parse_intel_hex(content)
    except (OSError, ValueError) as exc:
        QMessageBox.warning(parent, "HEX Yükleme Hatası", str(exc))
        return None
    return path, content


def choose_hex_file(parent, current_path: str = "") -> str | None:
    result = choose_and_read_hex(parent, "", current_path)
    return result[0] if result is not None else None


def show_component_context_menu(scene, screen_pos, component):
    """Display a right-click context menu for programmable MCU/board components."""
    if not is_programmable_chip(component):
        return
    view = scene.views()[0] if scene.views() else None
    window = scene.parent()
    menu = QMenu(view)
    has_fw = bool(getattr(component.options, "firmware_hex", "") or getattr(component.options, "firmware_path", ""))
    fw_name = Path(component.options.firmware_path).name if component.options.firmware_path else ""
    label = f"HEX Yazılımı Yükle… ({fw_name})" if fw_name else "HEX Yazılımı Yükle…"
    menu.addAction(label, lambda: scene.hex_load_requested.emit(component.ref))
    if has_fw and hasattr(window, "clear_component_hex"):
        menu.addAction("HEX Yazılımını Temizle", lambda: window.clear_component_hex(component.ref))
    if hasattr(window, "edit_component_fw_script"):
        menu.addAction("FW Betiği Düzenle…", lambda: window.edit_component_fw_script(component.ref))
    if hasattr(window, "open_simulation"):
        menu.addSeparator()
        menu.addAction("Simülasyonu Çalıştır", window.open_simulation)
    menu.exec(screen_pos)


def handle_component_double_click(scene, item) -> bool:
    if item is not None and is_programmable_chip(item.component):
        scene.hex_load_requested.emit(item.component.ref)
        return True
    return False


def handle_component_context_menu(scene, event, comp_cls) -> bool:
    pos = event.scenePos() if hasattr(event, "scenePos") else event.pos()
    item = next((i for i in scene.items(pos) if isinstance(i, comp_cls)), None)
    if item is None or not is_programmable_chip(item.component):
        return False
    if not item.isSelected():
        scene.clearSelection()
        item.setSelected(True)
    screen_pos = event.screenPos() if hasattr(event, "screenPos") else event.globalPos()
    show_component_context_menu(scene, screen_pos, item.component)
    return True
