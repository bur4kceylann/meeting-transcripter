"""Mikrofon yakalama (macOS / Linux): PortAudio, `sounddevice` kütüphanesi.

Windows'ta mikrofon `capture_windows.WindowsMicCapture` ile alınır.
macOS ilk kullanımda mikrofon izni ister; izin reddedilirse ses sıfır gelir
(kayıt yine yalnızca sistem sesiyle anlamlıdır).
"""

from __future__ import annotations

import logging
import threading

import numpy as np

log = logging.getLogger(__name__)


class PortAudioMicCapture:
    def __init__(self) -> None:
        import sounddevice as sd

        self._sd = sd
        device = sd.query_devices(kind="input")  # varsayılan giriş; yoksa hata verir
        self._device_name = device["name"]
        self.samplerate = int(device["default_samplerate"]) or 48_000
        self.channels = 1
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream = None

    def device_hint(self) -> str:
        return f"{self._device_name} (mikrofon) @ {self.samplerate} Hz"

    def _callback(self, indata, _frames, _time, status) -> None:
        if status:
            log.debug("Mikrofon akışı: %s", status)
        with self._lock:
            self._chunks.append(indata[:, 0].copy())

    def start(self) -> None:
        self._chunks = []
        self._stream = self._sd.InputStream(
            samplerate=self.samplerate, channels=1, dtype="float32", callback=self._callback
        )
        self._stream.start()

    def stop(self) -> np.ndarray:
        if self._stream is None:
            raise RuntimeError("start() çağrılmadan stop() çağrıldı")
        try:
            self._stream.stop()
            self._stream.close()
        finally:
            self._stream = None
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks).astype(np.float32, copy=False)
