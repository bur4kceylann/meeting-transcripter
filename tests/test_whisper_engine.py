from types import SimpleNamespace

import numpy as np
import pytest

from src.transcribe.whisper_engine import WhisperEngine, vote, window_starts


class FakeModel:
    def __init__(self, window_langs=()):
        self.window_langs = list(window_langs)  # detect_language çağrısı başına {dil: olasılık}
        self.detect_calls = 0
        self.language = "unset"

    def detect_language(self, audio):
        probs = self.window_langs[self.detect_calls]
        self.detect_calls += 1
        return None, None, list(probs.items())

    def transcribe(self, audio, language=None, **options):
        self.options = options
        self.language = language
        segments = [
            SimpleNamespace(start=0.0, end=2.5, text=" Merhaba."),
            SimpleNamespace(start=2.5, end=7.5, text=" Bütçe."),
        ]
        info = SimpleNamespace(language=language or "tr", language_probability=0.99, duration=10.0)
        return iter(segments), info


def _engine(model=None, speech_seconds=0):
    engine = object.__new__(WhisperEngine)  # ağır model yüklemesini atla
    engine.model_size = "fake"
    engine._model = model or FakeModel()
    engine._speech_audio = lambda audio: np.zeros(speech_seconds * 16000, dtype=np.float32)
    return engine


@pytest.fixture(autouse=True)
def _no_decode(monkeypatch):
    import faster_whisper

    monkeypatch.setattr(faster_whisper, "decode_audio", lambda path, sampling_rate: np.zeros(10))


def test_progress_reports_segment_end_over_duration():
    progress = []
    result = _engine().transcribe("x.wav", language="tr", on_progress=progress.append)
    assert progress == [0.25, 0.75, 1.0]
    assert [s.text for s in result.segments] == [" Merhaba.", " Bütçe."]
    assert result.language == "tr"


def test_progress_is_optional():
    assert len(_engine().transcribe("x.wav", language="tr").segments) == 2


def test_english_intro_does_not_override_turkish_meeting():
    # 23.10 toplantısı: ilk pencere 'en' 0.66 çıktı ve tüm transkript İngilizceye çevrildi.
    windows = [{"en": 0.66, "tr": 0.30}] + [{"tr": 0.95, "en": 0.03}] * 7
    model = FakeModel(windows)
    result = _engine(model, speech_seconds=15 * 60).transcribe("x.wav")
    assert model.detect_calls == 8
    assert model.language == "tr"
    assert result.language == "tr"
    assert result.language_probability == pytest.approx((0.30 + 0.95 * 7) / 8)


def test_explicit_language_skips_detection():
    model = FakeModel()
    _engine(model, speech_seconds=60).transcribe("x.wav", language="en")
    assert model.detect_calls == 0
    assert model.language == "en"


def test_no_speech_leaves_detection_to_whisper():
    model = FakeModel()
    _engine(model, speech_seconds=0).transcribe("x.wav")
    assert model.detect_calls == 0
    assert model.language is None


def test_window_starts_spread_over_whole_speech():
    assert window_starts(10, 30, 8) == [0]
    assert window_starts(30, 30, 8) == [0]
    assert window_starts(50, 30, 8) == [0, 20]
    starts = window_starts(1000, 30, 8)
    assert len(starts) == 8
    assert starts[0] == 0 and starts[-1] == 970


def test_vote_averages_probabilities():
    assert vote([{"en": 0.6, "tr": 0.4}, {"tr": 0.9}]) == ("tr", pytest.approx(0.65))
