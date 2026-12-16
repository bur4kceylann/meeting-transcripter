"""Transkript sonucunu dosyaya yazar.

- `write_meeting_txt`: başlıklı, paragraflara bölünmüş ve zaman damgalı okunur
  toplantı metni (uygulamanın ana çıktısı).
- `write_txt` / `write_srt`: düz metin ve altyazı (CLI).
- `meeting_basename`: toplantıya uygun, her işletim sisteminde geçerli dosya adı.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from src.transcribe.whisper_engine import TranscriptResult

DEFAULT_TITLE = "Toplantı"
_MAX_TITLE = 80
# Windows'ta dosya adında yasak karakterler ve kontrol karakterleri
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                     *(f"LPT{i}" for i in range(1, 10))}
# Bu kadar sessizlik ya da bu uzunluk aşılınca yeni paragraf başlar
_PARAGRAPH_GAP = 2.5  # sn
_PARAGRAPH_MAX = 60.0  # sn


def format_srt_timestamp(seconds: float) -> str:
    """Saniyeyi SRT zaman biçimine çevirir: HH:MM:SS,mmm"""
    if seconds < 0:
        seconds = 0.0
    total_ms = round(seconds * 1000)
    ms = total_ms % 1000
    total_s = total_ms // 1000
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_clock(seconds: float) -> str:
    """Saniyeyi okunur süreye çevirir: 4:05 ya da 1:02:05"""
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def clean_title(title: str) -> str:
    """Kullanıcının yazdığı toplantı adını dosya adında kullanılabilir hale getirir."""
    title = _FORBIDDEN.sub(" ", title or "")
    title = re.sub(r"\s+", " ", title).strip(" .")
    if len(title) > _MAX_TITLE:
        title = title[:_MAX_TITLE].rstrip(" .")
    if title.upper() in _WINDOWS_RESERVED:
        title = f"{title} toplantısı"
    return title or DEFAULT_TITLE


def meeting_basename(started: datetime, title: str) -> str:
    """'2026-12-16 14.30 - Haftalık satış toplantısı' biçiminde dosya adı (uzantısız)."""
    return f"{started:%Y-%m-%d %H.%M} - {clean_title(title)}"


def unique_path(directory: Path, basename: str, suffix: str) -> Path:
    """Aynı adlı dosya varsa üzerine yazmamak için '(2)', '(3)' ekler."""
    candidate = directory / f"{basename}{suffix}"
    n = 2
    while candidate.exists():
        candidate = directory / f"{basename} ({n}){suffix}"
        n += 1
    return candidate


def paragraphs(result: TranscriptResult) -> list[tuple[float, str]]:
    """Segmentleri (başlangıç sn, metin) paragraflarına toplar."""
    out: list[tuple[float, str]] = []
    start = prev_end = 0.0
    parts: list[str] = []
    for seg in result.segments:
        text = seg.text.strip()
        if not text:
            continue
        if parts and (seg.start - prev_end > _PARAGRAPH_GAP or seg.end - start > _PARAGRAPH_MAX):
            out.append((start, " ".join(parts)))
            parts = []
        if not parts:
            start = seg.start
        parts.append(text)
        prev_end = seg.end
    if parts:
        out.append((start, " ".join(parts)))
    return out


def write_meeting_txt(
    result: TranscriptResult,
    path: str | Path,
    *,
    title: str,
    started: datetime,
    duration: float,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        clean_title(title),
        f"Tarih: {started:%d.%m.%Y %H:%M}   Süre: {format_clock(duration)}",
        "",
    ]
    body = [f"[{format_clock(start)}] {text}\n" for start, text in paragraphs(result)]
    # utf-8-sig: Windows Not Defteri'nin eski sürümleri de Türkçe karakterleri doğru gösterir
    path.write_text("\n".join(header) + "\n" + "\n".join(body), encoding="utf-8-sig")
    return path


def write_txt(result: TranscriptResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.text + "\n", encoding="utf-8")
    return path


def write_srt(result: TranscriptResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for i, seg in enumerate(result.segments, start=1):
        blocks.append(
            f"{i}\n"
            f"{format_srt_timestamp(seg.start)} --> {format_srt_timestamp(seg.end)}\n"
            f"{seg.text.strip()}\n"
        )
    path.write_text("\n".join(blocks), encoding="utf-8")
    return path
