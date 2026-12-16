# PyInstaller spec: Windows Transkript.exe (onedir; Inno Setup ile kuruluma paketlenir)
# Kullanım: packaging/build_windows.ps1 (doğrudan çağırma)
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=collect_dynamic_libs("ctranslate2"),
    # soundcard Windows COM tanımlarını .h dosyalarından okur
    datas=collect_data_files("faster_whisper") + collect_data_files("soundcard")
    + [(str(ROOT / "packaging" / "icon.png"), "packaging")],
    hiddenimports=["src.audio.capture_windows", "soundcard.mediafoundation"],
    excludes=["sounddevice", "rumps"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Transkript",
    console=False,
    disable_windowed_traceback=True,  # hata kutusu açıp beklemesin (self-test CI'da takılırdı); hata log'a yazılır
    icon=str(ROOT / "build" / "Transkript.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Transkript")
