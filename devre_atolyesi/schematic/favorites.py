import json
from pathlib import Path


def _favorites_file(folder: Path | None) -> Path | None:
    return (folder / "favori_bilesenler.json") if folder is not None else None


def load_favorites(folder: Path | None) -> list[str]:
    path = _favorites_file(folder)
    if path is None or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [str(item) for item in data if isinstance(item, str)]
    except (OSError, ValueError, TypeError):
        return []


def save_favorites(folder: Path | None, items: list[str]) -> None:
    path = _favorites_file(folder)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(list(dict.fromkeys(items)), ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def toggle_favorite(folder: Path | None, kind: str) -> list[str]:
    items = load_favorites(folder)
    if kind in items:
        items = [x for x in items if x != kind]
    else:
        items.append(kind)
    save_favorites(folder, items)
    return items
