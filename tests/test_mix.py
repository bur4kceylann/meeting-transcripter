import numpy as np
import pytest

from src.audio.mix import MixedCapture, mix, normalize, resample


def tone(rate, seconds=1.0, freq=440, amp=0.3):
    t = np.arange(int(rate * seconds)) / rate
    return (np.sin(2 * np.pi * freq * t) * amp).astype(np.float32)


def test_resample_48k_to_16k_keeps_duration_and_pitch():
    out = resample(tone(48000), 48000)
    assert abs(out.size - 16000) < 50
    spectrum = np.abs(np.fft.rfft(out[:16000] if out.size >= 16000 else np.pad(out, (0, 16000 - out.size))))
    assert abs(np.argmax(spectrum) - 440) <= 2


def test_resample_noop_and_empty():
    a = tone(16000)
    assert resample(a, 16000) is a or np.array_equal(resample(a, 16000), a)
    assert resample(np.zeros(0, np.float32), 48000).size == 0


def test_normalize_boosts_quiet_mic_but_caps_gain():
    quiet = tone(16000, amp=0.01)
    assert np.max(np.abs(normalize(quiet))) == pytest.approx(0.08, rel=0.05)  # 8x tavan
    assert np.max(np.abs(normalize(tone(16000, amp=0.1)))) == pytest.approx(0.5, rel=0.05)
    silence = np.zeros(100, np.float32)
    assert np.array_equal(normalize(silence), silence)


def test_mix_pads_shorter_track_and_never_clips():
    out = mix(tone(16000, 2.0, amp=0.9), tone(16000, 1.0, freq=300, amp=0.9))
    assert out.size == 32000
    assert np.max(np.abs(out)) <= 0.99 + 1e-6


class Fake:
    def __init__(self, rate, audio=None, start_error=None):
        self.samplerate = rate
        self.audio = tone(rate) if audio is None else audio
        self.start_error = start_error
        self.on_interrupted = None

    def start(self):
        if self.start_error:
            raise self.start_error

    def stop(self):
        return self.audio


def test_mixed_capture_combines_at_16k():
    cap = MixedCapture(Fake(48000), lambda: Fake(44100, tone(44100, freq=300)))
    cap.start()
    out = cap.stop()
    assert cap.samplerate == 16000
    assert abs(out.size - 16000) < 50
    assert cap.mic_error is None


def test_mic_failure_falls_back_to_system_only():
    cap = MixedCapture(Fake(48000), lambda: Fake(48000, start_error=RuntimeError("izin yok")))
    cap.start()
    assert cap.mic_error == "izin yok"
    assert abs(cap.stop().size - 16000) < 50


def test_system_failure_propagates():
    cap = MixedCapture(Fake(48000, start_error=PermissionError("x")), None)
    with pytest.raises(PermissionError):
        cap.start()


def test_interruption_is_forwarded():
    system = Fake(48000)
    cap = MixedCapture(system, None)
    calls = []
    cap.on_interrupted = lambda: calls.append(1)
    cap.start()
    system.on_interrupted()
    assert calls == [1]
