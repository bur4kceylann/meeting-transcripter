"""Windows ses yakalama: WASAPI (ek sürücü gerekmez), `soundcard` kütüphanesi.

- `WindowsCapture`: varsayılan hoparlörü loopback modunda açar (sistemden çıkan ses).
- `WindowsMicCapture`: varsayılan mikrofon (kullanıcının kendi sesi).

Kayıt ayrı bir thread'de okunur. `soundcard` COM'u import edildiği thread'de
başlatır; arayüz thread'inin COM modunu (dosya seçme penceresi vb.) bozmamak için
kütüphane yalnızca kayıt thread'inde import edilir.

Kayıt sırasında varsayılan cihaz değişirse (kulaklık takıldı/çıkarıldı) ya da
cihaz hata verirse kayıt yeni varsayılan cihazla sürer; aradaki süre sessizlikle
doldurulur, böylece zaman çizelgesi (ve mikrofonla hizalama) kaymaz.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

import numpy as np

log = logging.getLogger(__name__)

_SAMPLERATE = 48_000
_BLOCK = 4_800  # 100 ms
_RETRY_DELAY = 0.5  # sn
_START_TIMEOUT = 10.0  # sn


class _WasapiCapture:
    """Ortak kayıt döngüsü; alt sınıf `_open_device(sc)` ile cihazı seçer."""

    kind = "ses"

    def __init__(self) -> None:
        self.samplerate = _SAMPLERATE
        self.channels = 1
        self.on_interrupted: Callable[[], None] | None = None
        self._chunks: list[np.ndarray] = []
        self._frames = 0
        self._stop = threading.Event()
        self._started = threading.Event()
        self._start_error: BaseException | None = None
        self._thread: threading.Thread | None = None
        self._device_name = "?"

    def _open_device(self, sc):
        raise NotImplementedError

    def _default_key(self, sc) -> str:
        """Şu anki varsayılan cihazın kimliği (değişimi algılamak için)."""
        raise NotImplementedError

    def device_hint(self) -> str:
        return f"{self._device_name} (WASAPI {self.kind}) @ {self.samplerate} Hz"

    def _append(self, block: np.ndarray) -> None:
        mono = block.mean(axis=1, dtype=np.float32) if block.ndim == 2 else block.astype(np.float32)
        self._chunks.append(mono)
        self._frames += mono.size

    def _pad_to_now(self, t0: float) -> None:
        """Cihaz kesildiği sürece sessizlik ekler (zaman çizelgesi kaymasın)."""
        expected = int((time.monotonic() - t0) * self.samplerate)
        if expected > self._frames:
            self._append(np.zeros(expected - self._frames, dtype=np.float32))

    def _record_loop(self) -> None:
        try:
            import soundcard as sc
        except BaseException as exc:
            self._start_error = exc
            self._started.set()
            return
        t0 = time.monotonic()
        first = True
        while not self._stop.is_set():
            try:
                key = self._default_key(sc)
                device = self._open_device(sc)
                self._device_name = getattr(device, "name", "?")
                with device.recorder(samplerate=self.samplerate, channels=1) as rec:
                    if first:
                        first = False
                        self._started.set()
                    else:
                        self._pad_to_now(t0)
                        log.info("WASAPI %s kaydı yeniden başladı: %s", self.kind, self._device_name)
                    while not self._stop.is_set():
                        self._append(rec.record(numframes=_BLOCK))
                        if self._default_changed(sc, key):
                            log.info("Varsayılan %s cihazı değişti; yeni cihaza geçiliyor", self.kind)
                            break
            except Exception as exc:
                if first:
                    self._start_error = exc
                    self._started.set()
                    return
                log.warning("WASAPI %s kaydı kesildi; yeniden deneniyor", self.kind, exc_info=True)
                self._stop.wait(_RETRY_DELAY)

    def _default_changed(self, sc, key: str) -> bool:
        # Her blokta değil, yaklaşık iki saniyede bir kontrol et
        if self._frames % (self.samplerate * 2) >= _BLOCK:
            return False
        try:
            return self._default_key(sc) != key
        except Exception:
            return False

    def start(self) -> None:
        self._chunks, self._frames = [], 0
        self._stop.clear()
        self._started.clear()
        self._start_error = None
        self._thread = threading.Thread(target=self._record_loop, daemon=True, name=f"wasapi-{self.kind}")
        self._thread.start()
        if not self._started.wait(_START_TIMEOUT):
            self._stop.set()
            raise RuntimeError(f"WASAPI {self.kind} cihazı {_START_TIMEOUT:g} sn içinde açılamadı")
        if self._start_error is not None:
            self._thread = None
            raise RuntimeError(f"WASAPI {self.kind} cihazı açılamadı: {self._start_error}") from self._start_error

    def stop(self) -> np.ndarray:
        if self._thread is None:
            raise RuntimeError("start() çağrılmadan stop() çağrıldı")
        self._stop.set()
        self._thread.join(timeout=5)
        self._thread = None
        chunks, self._chunks = self._chunks, []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks).astype(np.float32, copy=False)


class WindowsCapture(_WasapiCapture):
    """Sistemden çıkan ses (varsayılan hoparlörün loopback'i)."""

    kind = "loopback"

    def _open_device(self, sc):
        return sc.get_microphone(id=str(sc.default_speaker().id), include_loopback=True)

    def _default_key(self, sc) -> str:
        return str(sc.default_speaker().id)


class WindowsMicCapture(_WasapiCapture):
    """Varsayılan mikrofon."""

    kind = "mikrofon"

    def _open_device(self, sc):
        return sc.default_microphone()

    def _default_key(self, sc) -> str:
        return str(sc.default_microphone().id)
