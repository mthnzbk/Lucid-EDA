"""Register .lcde project files for the current Windows user."""

import sys
from pathlib import Path


def main():
    if sys.platform != "win32":
        raise SystemExit("Bu komut Windows için kullanılabilir.")

    import ctypes
    import winreg

    package = Path(__file__).resolve().parent
    launch = package.parent / "launch.pyw"
    icon = package / "assets" / "project.ico"
    python = Path(sys.executable)
    python_windowed = python.with_name("pythonw.exe")
    if python_windowed.is_file():
        python = python_windowed
    if not icon.is_file() or not launch.is_file():
        raise SystemExit("Proje simgesi veya başlatıcı bulunamadı.")

    def write(path, value, name=""):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{path}") as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    prog_id = "LucidEDA.Project"
    mime = "application/x-lucideda-project"
    write(prog_id, "Lucid EDA Projesi")
    write(prog_id + r"\DefaultIcon", f'"{icon}",0')
    write(prog_id + r"\shell\open\command", f'"{python}" "{launch}" "%1"')
    write(".lcde", mime, "Content Type")
    write(r".lcde\OpenWithProgids", "", prog_id)
    write(r"MIME\Database\Content Type" + "\\" + mime, ".lcde", "Extension")
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    print(".lcde türü kaydedildi. Dosya Gezgini'nde Birlikte aç menüsünden Lucid EDA Projesi'ni seçebilirsiniz.")


if __name__ == "__main__":
    main()
