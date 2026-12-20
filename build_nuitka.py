"""Nuitka build script for Devre Atölyesi (does not run automatically without invocation)."""

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "devre_atolyesi" / "assets"
APP_ICON = ASSETS_DIR / "app.ico"
ENTRY_SCRIPT = ROOT / "main.py"

EXCLUDED_QT_MODULES = (
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.QtMultimedia",
    "PySide6.QtSql",
    "PySide6.QtNetwork",
    "PySide6.QtPdf",
    "PySide6.QtCharts",
)


def build_command(*, onefile: bool, output_dir: Path, assume_yes: bool) -> list[str]:
    if not APP_ICON.is_file():
        raise FileNotFoundError(f"Program ikonu bulunamadı: {APP_ICON}")
    if not ASSETS_DIR.is_dir():
        raise FileNotFoundError(f"Varlık klasörü bulunamadı: {ASSETS_DIR}")
    if not ENTRY_SCRIPT.is_file():
        raise FileNotFoundError(f"Giriş dosyası bulunamadı: {ENTRY_SCRIPT}")

    mode_flag = "--onefile" if onefile else "--standalone"
    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        mode_flag,
        "--enable-plugin=pyside6",
        "--include-qt-plugins=platforms,styles,imageformats",
        "--windows-console-mode=disable",
        f"--windows-icon-from-ico={APP_ICON}",
        f"--include-data-dir={ASSETS_DIR}=devre_atolyesi/assets",
        f"--output-dir={output_dir}",
        "--output-filename=DevreAtolyesi.exe",
        "--company-name=Devre Atolyesi",
        "--product-name=Devre Atolyesi",
        "--file-version=0.1.0.0",
        "--product-version=0.1.0.0",
        "--file-description=Devre Atolyesi - Sema, Simulasyon ve 2 Katmanli PCB Editoru",
    ]
    for module in EXCLUDED_QT_MODULES:
        cmd.append(f"--nofollow-import-to={module}")
    if assume_yes:
        cmd.append("--assume-yes-for-downloads")
    cmd.append(str(ENTRY_SCRIPT))
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(description="Devre Atölyesi Nuitka derleme betiği")
    parser.add_argument("--onefile", action="store_true", help="Tek EXE (--onefile) üret (varsayılan: --standalone)")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist", help="Çıktı klasörü (varsayılan: dist)")
    parser.add_argument("--dry-run", action="store_true", help="Derleme yapmadan komutu ve yolları doğrular")
    parser.add_argument("--assume-yes-for-downloads", action="store_true", help="Nuitka indirmelerini otomatik onayla")
    args = parser.parse_args()

    cmd = build_command(onefile=args.onefile, output_dir=args.output_dir.resolve(), assume_yes=args.assume_yes_for_downloads)
    print("Doğrulanan ikon:", APP_ICON)
    print("Doğrulanan varlıklar:", ASSETS_DIR)
    print("Nuitka komutu:")
    print(subprocess.list2cmdline(cmd))

    if args.dry_run:
        return 0
    if importlib.util.find_spec("nuitka") is None:
        print("Hata: 'nuitka' kurulu değil. Kurmak için: pip install nuitka ordered-set zstandard", file=sys.stderr)
        return 1
    return subprocess.call(cmd, cwd=str(ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
