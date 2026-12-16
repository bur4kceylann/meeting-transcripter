"""Açık toplantı uygulamasından toplantı adını tahmin eder (isteğe bağlı ipucu).

Kayıt başlarken toplantı adı alanı boşsa kullanıcıya önerilir; kullanıcı
değiştirebilir. Hiçbir izin istemez: Windows'ta pencere başlıkları okunur,
macOS'ta (pencere başlıkları ekran kaydı izni gerektirdiği için) yalnızca
çalışan toplantı uygulaması algılanır. Bulamazsa boş döner.
"""

from __future__ import annotations

import logging
import re
import subprocess
import sys

log = logging.getLogger(__name__)

# "… - Google Chrome", "… - Microsoft\u200b Edge" ve "ve 2 sayfa daha" gibi ekleri at
_BROWSER_SUFFIX = re.compile(
    r"(\s+(and \d+ more pages?|ve \d+ sayfa daha))?"
    r"\s*[-–—]\s*(Google Chrome|Microsoft\u200b?\s?Edge|Mozilla Firefox|Brave|Opera|Arc|Safari)\s*$",
    re.I,
)
_GENERIC = {"zoom", "zoom meeting", "zoom toplantısı", "zoom workplace", "meeting", "toplantı",
            "microsoft teams", "teams", "meet", "google meet", "sohbet", "chat"}


def title_from_windows(titles: list[str]) -> str:
    """Pencere başlıklarından toplantı adı. Saf fonksiyon (test edilebilir)."""
    for raw in titles:
        title = _BROWSER_SUFFIX.sub("", raw.strip())
        # Teams: "Haftalık sync | Microsoft Teams"  /  "Toplantı - Ahmet | Microsoft Teams"
        m = re.match(r"^(.*?)\s*\|\s*Microsoft Teams", title)
        if m:
            name = re.sub(r"^(Toplantı|Meeting|Arama|Call)\s*(ile|with)?\s*[-:|]?\s*", "", m.group(1), flags=re.I)
            name = name.strip(" -|")
            if name and name.lower() not in _GENERIC:
                return f"Teams - {name}"
            return "Teams toplantısı"
    for raw in titles:
        title = _BROWSER_SUFFIX.sub("", raw.strip())
        # Google Meet sekmesi: "Meet - Haftalık sync" ya da "Meet - abc-defg-hij"
        m = re.match(r"^Meet\s*[-–—]\s*(.+)$", title)
        if m:
            name = m.group(1).strip()
            if re.fullmatch(r"[a-z]{3}-[a-z]{4}-[a-z]{3}", name):
                return "Google Meet toplantısı"
            return f"Meet - {name}"
    for raw in titles:
        if re.match(r"^Zoom( Meeting| Toplantısı| Workplace)?$", raw.strip(), re.I) or "Zoom Meeting" in raw:
            return "Zoom toplantısı"
    return ""


def _windows_titles() -> list[str]:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    titles: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                titles.append(buf.value)
        return True

    user32.EnumWindows(callback, 0)
    return titles


def _macos_running() -> str:
    out = subprocess.run(["ps", "-axco", "comm"], capture_output=True, text=True, timeout=3).stdout
    names = set(out.split("\n"))
    if "CptHost" in names:  # Zoom yalnızca toplantı sırasında bu süreci çalıştırır
        return "Zoom toplantısı"
    if names & {"MSTeams", "Microsoft Teams", "Microsoft Teams (work or school)"}:
        return "Teams toplantısı"
    return ""


def suggest_title() -> str:
    try:
        if sys.platform == "win32":
            return title_from_windows(_windows_titles())
        if sys.platform == "darwin":
            return _macos_running()
    except Exception:
        log.warning("Toplantı adı algılanamadı", exc_info=True)
    return ""
