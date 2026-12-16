"""Sistem sesi + mikrofonu tek kayıtta birleştirir (OS bilmez).

Toplantıda kullanıcının kendi sesi hoparlörden çıkmaz; yalnızca sistem sesi
kaydedilirse transkriptte kendi söyledikleri olmaz. `MixedCapture` iki yakalamayı
aynı anda başlatır, ikisini de Whisper'ın çalıştığı 16 kHz'e indirir, seviyelerini
dengeler ve toplar. Mikrofon açılamazsa (izin yok, cihaz yok) kayıt yalnızca
sistem sesiyle sürer; bu durum `mic_error` ile bildirilir.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np

log = logging.getLogger(__name__)

TARGET_RATE = 16_000
_TARGET_PEAK = 0.5
_MAX_GAIN = 8.0  # sessiz mikrofonda gürültüyü aşırı yükseltme
_CHUNK_SECONDS = 10


def resample(audio: np.ndarray, src_rate: int, dst_rate: int = TARGET_RATE) -> np.ndarray:
    """Mono float32 sesi kaliteli (FFmpeg/swresample) dönüştürür."""
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    if src_rate == dst_rate or audio.size == 0:
        return audio
    import av

    resampler = av.AudioResampler(format="flt", layout="mono", rate=dst_rate)
    out: list[np.ndarray] = []
    step = src_rate * _CHUNK_SECONDS
    for start in range(0, audio.size, step):
        frame = av.AudioFrame.from_ndarray(audio[None, start : start + step], format="flt", layout="mono")
        frame.sample_rate = src_rate
        out.extend(f.to_ndarray().reshape(-1) for f in resampler.resample(frame))
    out.extend(f.to_ndarray().reshape(-1) for f in resampler.resample(None))
    return np.concatenate(out).astype(np.float32, copy=False) if out else audio[:0]


def _level(audio: np.ndarray) -> float:
    """Tek bir tıkırtıya takılmayan tepe seviyesi (99.9. yüzdelik)."""
    if audio.size == 0:
        return 0.0
    step = max(1, audio.size // 200_000)  # uzun kayıtta örnekleyerek hızlı hesapla
    return float(np.percentile(np.abs(audio[::step]), 99.9))


def normalize(audio: np.ndarray) -> np.ndarray:
    level = _level(audio)
    if level < 1e-4:
        return audio
    return audio * min(_TARGET_PEAK / level, _MAX_GAIN)


def mix(system: np.ndarray, mic: np.ndarray) -> np.ndarray:
    """İki 16 kHz kaydı seviyelerini dengeleyip toplar; kırpılmayı önler."""
    n = max(system.size, mic.size)
    out = np.zeros(n, dtype=np.float32)
    out[: system.size] += normalize(system)
    out[: mic.size] += normalize(mic)
    peak = float(np.max(np.abs(out))) if n else 0.0
    if peak > 0.99:
        out *= 0.99 / peak
    return out


class MixedCapture:
    """İki Capture'ı tek Capture gibi gösterir; çıktı 16 kHz mono."""

    samplerate = TARGET_RATE

    def __init__(self, system, mic_factory: Callable[[], object] | None) -> None:
        self._system = system
        self._mic_factory = mic_factory
        self._mic = None
        self.mic_error: str | None = None
        self.on_interrupted: Callable[[], None] | None = None

    def start(self) -> None:
        if hasattr(self._system, "on_interrupted"):
            self._system.on_interrupted = lambda: self.on_interrupted and self.on_interrupted()
        self._system.start()  # sistem sesi açılamazsa kayıt hiç başlamaz (hata yukarı çıkar)
        if self._mic_factory is None:
            return
        try:
            mic = self._mic_factory()
            mic.start()
            self._mic = mic
        except Exception as exc:  # mikrofon olmadan da kayıt değerlidir
            log.warning("Mikrofon açılamadı; yalnızca sistem sesi kaydediliyor", exc_info=True)
            self.mic_error = str(exc) or type(exc).__name__

    def stop(self) -> np.ndarray:
        system = resample(self._system.stop(), self._system.samplerate)
        if self._mic is None:
            return system
        try:
            mic = resample(self._mic.stop(), self._mic.samplerate)
        except Exception:
            log.exception("Mikrofon kaydı alınamadı; yalnızca sistem sesi kullanılıyor")
            return system
        finally:
            self._mic = None
        return mix(system, mic)
