"""Dosya / klasör / bağlantı açma: işletim sistemine göre (ince kabuk)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

# macOS: Ayarlar > Gizlilik ve Güvenlik > Ses Kaydı (sistem sesi)
MACOS_AUDIO_PERMISSION_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_AudioCapture"
MACOS_MIC_PERMISSION_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
WINDOWS_MIC_PERMISSION_URL = "ms-settings:privacy-microphone"


def _run(cmd: list[str]) -> None:
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        log.exception("Açılamadı: %s", cmd)


def open_path(path: Path) -> None:
    """Dosyayı varsayılan uygulamasıyla ya da klasörü dosya yöneticisinde açar."""
    if sys.platform == "win32":
        try:
            os.startfile(str(path))  # noqa: S606 - kullanıcının kendi dosyası
        except OSError:
            log.exception("Açılamadı: %s", path)
    elif sys.platform == "darwin":
        _run(["open", str(path)])
    else:
        _run(["xdg-open", str(path)])


def reveal(path: Path) -> None:
    """Dosyayı, bulunduğu klasörde seçili olarak gösterir."""
    if sys.platform == "win32":
        _run(["explorer", f"/select,{path}"])
    elif sys.platform == "darwin":
        _run(["open", "-R", str(path)])
    else:
        _run(["xdg-open", str(path.parent)])


def open_url(url: str) -> None:
    if sys.platform == "win32":
        try:
            os.startfile(url)  # noqa: S606
        except OSError:
            log.exception("Açılamadı: %s", url)
    else:
        _run(["open" if sys.platform == "darwin" else "xdg-open", url])


def mic_permission_url() -> str | None:
    if sys.platform == "darwin":
        return MACOS_MIC_PERMISSION_URL
    if sys.platform == "win32":
        return WINDOWS_MIC_PERMISSION_URL
    return None


def short_path(path: Path) -> str:
    """Ana klasörü '~' ile kısaltır (arayüzde göstermek için)."""
    try:
        rel = path.relative_to(Path.home())
    except ValueError:
        return str(path)
    if rel.parts[:1] == ("Documents",):  # Finder ve Gezgin bu klasörü "Belgeler" diye gösterir
        return str(Path("Belgeler", *rel.parts[1:]))
    return str(Path("~") / rel)


class background_priority:
    """Ağır iş (transkript) sürerken süreci düşük önceliğe alır; bitince geri verir.

    Windows'ta "normalin altı" öncelik: aynı anda çalışan uygulamalar takılmaz.
    macOS'ta gerek yok (ctranslate2 zaten çekirdeklerin bir kısmını kullanır ve
    ayrıcalıksız bir süreç önceliğini sonradan geri yükseltemez).
    """

    _BELOW_NORMAL = 0x00004000
    _NORMAL = 0x00000020

    def __enter__(self):
        self._set(self._BELOW_NORMAL)
        return self

    def __exit__(self, *_exc):
        self._set(self._NORMAL)
        return False

    @staticmethod
    def _set(priority: int) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), priority)
        except Exception:
            log.warning("Süreç önceliği değiştirilemedi", exc_info=True)
