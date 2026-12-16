"""faster-whisper sarmalayıcısı.

Bir ses dosyasını (WAV) alır, yerel Whisper modeliyle transkript eder ve
zaman damgalı segment listesi döndürür. Model dosyaları ilk kullanımda
`models/` klasörüne indirilir; sonraki çalıştırmalar tamamen offline'dır.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_MODELS_DIR = Path(__file__).resolve().parents[2] / "models"
_SAMPLE_RATE = 16000
# Whisper dili 30 sn'lik bir pencereden algılar. faster-whisper varsayılanı yalnızca
# ilk pencereye bakar; toplantı başındaki İngilizce video/selamlaşma tüm kaydı
# İngilizceye çevirtiyordu. Konuşmanın geneline yayılmış pencerelerle oylama yapıyoruz.
_WINDOW = 30 * _SAMPLE_RATE
_DETECTION_WINDOWS = 8

# 10 dk'lık gerçek Türkçe toplantı kaydında medium + varsayılanlara göre ölçüldü
# (M2 Pro): large-v3-turbo + bu ayarlar 167 sn yerine 87 sn sürdü ve özel adları,
# ekleri daha doğru yazdı ("jeotermal", "çalıştığına ikna").
TRANSCRIBE_OPTIONS = dict(
    beam_size=5,
    # Önceki metne koşullanma uzun kayıtlarda aynı cümlenin döngüye girip tekrar
    # etmesine (halüsinasyon) yol açabiliyor; kapalıyken hem daha hızlı hem daha sağlam.
    condition_on_previous_text=False,
    vad_filter=True,  # sessiz bölümleri atla (toplantılarda uzun boşluklar olur)
    vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=300),
)


@dataclass
class Segment:
    start: float  # saniye
    end: float
    text: str


@dataclass
class TranscriptResult:
    segments: list[Segment]
    language: str
    language_probability: float

    @property
    def text(self) -> str:
        return "\n".join(seg.text.strip() for seg in self.segments)


class WhisperEngine:
    def __init__(
        self,
        model_size: str = "large-v3-turbo",
        # "auto" Windows'ta NVIDIA kartı olan makinede CUDA'yı seçer ama cuBLAS/cuDNN
        # paketle gelmediği için model yüklenemez; her yerde CPU güvenilir ve yeterince hızlı.
        device: str = "cpu",
        compute_type: str = "int8_float32",
    ) -> None:
        from faster_whisper import WhisperModel

        # Not: Apple Silicon'da ctranslate2 CPU backend'i float16/int8_float16
        # desteklemiyor (sadece CUDA'da var). CPU'da desteklenenler:
        # int8, int8_float32, float32. int8_float32 (int8 ağırlık + float32
        # biriktirme) saf int8'e göre daha doğru, float32'ye göre daha hızlı.
        _MODELS_DIR.mkdir(exist_ok=True)
        self.model_size = model_size
        self._model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
            download_root=str(_MODELS_DIR),
        )

    def transcribe(
        self,
        audio_path: str | Path,
        language: str | None = None,
        on_progress: Callable[[float], None] | None = None,
    ) -> TranscriptResult:
        """Ses dosyasını transkript eder.

        language None ise dil, konuşmanın geneline yayılmış pencerelerden algılanır.
        on_progress verilirse 0.0-1.0 arası ilerleme bildirilir (segment sonu / ses süresi).
        """
        from faster_whisper import decode_audio

        audio = decode_audio(str(audio_path), sampling_rate=_SAMPLE_RATE)
        detected = None
        if language is None:
            detected = self._detect_language(self._speech_audio(audio))
            language = detected[0] if detected else None
        segments_iter, info = self._model.transcribe(audio, language=language, **TRANSCRIBE_OPTIONS)
        segments = []
        for s in segments_iter:
            segments.append(Segment(start=s.start, end=s.end, text=s.text))
            if on_progress and info.duration:
                on_progress(min(s.end / info.duration, 1.0))
        if on_progress:
            on_progress(1.0)
        return TranscriptResult(
            segments=segments,
            language=info.language,
            language_probability=detected[1] if detected else info.language_probability,
        )

    def _speech_audio(self, audio: np.ndarray) -> np.ndarray:
        """Sessiz bölümleri atılmış ses (dil algılama sessizliğe/gürültüye bakmasın)."""
        from faster_whisper.vad import collect_chunks, get_speech_timestamps

        chunks = get_speech_timestamps(audio, sampling_rate=_SAMPLE_RATE)
        if not chunks:
            return audio[:0]
        return np.concatenate(collect_chunks(audio, chunks, sampling_rate=_SAMPLE_RATE)[0])

    def _detect_language(self, speech: np.ndarray) -> tuple[str, float] | None:
        """Pencerelerin dil olasılıklarının ortalamasında en yüksek dili döndürür."""
        if len(speech) == 0:
            return None
        windows = [
            dict(self._model.detect_language(audio=speech[start : start + _WINDOW])[2])
            for start in window_starts(len(speech), _WINDOW, _DETECTION_WINDOWS)
        ]
        return vote(windows)


def window_starts(total: int, window: int, count: int) -> list[int]:
    """total uzunluğa eşit aralıklarla yayılmış en fazla count pencere başlangıcı."""
    if total <= window:
        return [0]
    n = min(count, -(-total // window))
    if n == 1:
        return [0]
    return [round(i * (total - window) / (n - 1)) for i in range(n)]


def vote(windows: list[dict[str, float]]) -> tuple[str, float]:
    """Pencere başına dil olasılıklarını ortalar; (dil, ortalama olasılık) döndürür."""
    totals: dict[str, float] = {}
    for probs in windows:
        for lang, prob in probs.items():
            totals[lang] = totals.get(lang, 0.0) + prob
    lang = max(totals, key=totals.__getitem__)
    return lang, totals[lang] / len(windows)
