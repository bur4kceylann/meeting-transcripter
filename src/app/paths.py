"""Uygulamanın kullandığı klasörler.

Paketli uygulamada (PyInstaller, sys.frozen) kullanıcı klasörleri, kaynaktan
çalışırken proje içi klasörler kullanılır; böylece geliştiricinin indirdiği
model ve çıktılar yerinde kalır.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Transkript"
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AppPaths:
    models: Path
    output: Path
    logs: Path
    state: Path  # küçük ayar / işaret dosyaları

    @property
    def recovery(self) -> Path:
        """Çıktı klasörüne yazılamazsa kayıtların düştüğü yedek klasör."""
        return self.state / "Kayıtlar"

    def ensure(self) -> "AppPaths":
        # Çıktı klasörü (Belgeler) burada oluşturulmaz: macOS Belgeler erişimini izne bağlar,
        # reddedilirse açılış çökmesin. Onu ilk kayıtta Controller oluşturur.
        for directory in (self.models, self.logs, self.state):
            directory.mkdir(parents=True, exist_ok=True)
        return self


def _windows_documents() -> Path | None:
    """Windows'un gerçek Belgeler klasörü (OneDrive'a taşınmış olabilir)."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                        ("d4", ctypes.c_ubyte * 8)]

        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        folder = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder), 0, None, ctypes.byref(out)) != 0:
            return None
        try:
            return Path(out.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(out)
    except Exception:
        return None


def documents_dir(platform: str, home: Path, use_known_folders: bool = True) -> Path:
    if use_known_folders and platform == "win32" and sys.platform == "win32":
        found = _windows_documents()
        if found:
            return found
    return home / "Documents"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resolve(
    frozen: bool | None = None,
    platform: str | None = None,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> AppPaths:
    frozen = is_frozen() if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    use_known_folders = home is None  # testler sahte ev klasörü verince gerçek klasöre bakma
    home = Path.home() if home is None else home
    env = os.environ if env is None else env

    if not frozen:
        return AppPaths(
            models=_PROJECT_ROOT / "models",
            output=_PROJECT_ROOT / "output",
            logs=_PROJECT_ROOT / "logs",
            state=_PROJECT_ROOT / ".state",
        )
    output = documents_dir(platform, home, use_known_folders) / "Transkriptler"
    if platform == "darwin":
        support = home / "Library" / "Application Support" / APP_NAME
        return AppPaths(models=support / "models", output=output,
                        logs=home / "Library" / "Logs" / APP_NAME, state=support)
    if platform == "win32":
        local = Path(env.get("LOCALAPPDATA", str(home / "AppData" / "Local"))) / APP_NAME
        return AppPaths(models=local / "models", output=output, logs=local / "logs", state=local)
    data = Path(env.get("XDG_DATA_HOME", str(home / ".local" / "share"))) / APP_NAME
    return AppPaths(models=data / "models", output=output, logs=data / "logs", state=data)
