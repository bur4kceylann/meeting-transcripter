from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from src.app.controller import Controller, ErrorKind, Phase
from src.app.model_manager import DiskFullError, ModelDownloadError
from src.audio.platform_detect import CapturePermissionError
from src.transcribe.whisper_engine import Segment, TranscriptResult

SPEECH = (np.sin(np.linspace(0, 200, 16000)) * 0.3).astype(np.float32)


class FakeCapture:
    def __init__(self, audio=SPEECH, start_error=None):
        self.samplerate = 16000
        self.audio = audio
        self.start_error = start_error
        self.started = False
        self.on_interrupted = None

    def start(self):
        if self.start_error:
            raise self.start_error
        self.started = True

    def stop(self):
        return self.audio


class FakeEngine:
    def __init__(self, segments=None, error=None, progress=(0.5,)):
        self.segments = [Segment(0.0, 1.0, " Bütçeyi konuştuk.")] if segments is None else segments
        self.error = error
        self.progress = progress
        self.calls = []

    def transcribe(self, path, language=None, on_progress=None):
        self.calls.append(Path(path))
        if self.error:
            raise self.error
        for p in self.progress:
            on_progress(p)
        on_progress(1.0)
        return TranscriptResult(segments=self.segments, language="tr", language_probability=0.9)


class FakeModelManager:
    def __init__(self, tmp_path, ready=True, errors=()):
        self.model_dir = tmp_path / "model"
        self.ready = ready
        self.errors = list(errors)

    def is_ready(self):
        return self.ready

    def download(self, on_progress):
        on_progress(0.0)
        on_progress(0.4)
        if self.errors:
            raise self.errors.pop(0)
        on_progress(1.0)
        self.ready = True


class Listener:
    def __init__(self):
        self.states, self.messages, self.ready = [], [], []

    def on_state(self, s):
        self.states.append(s)

    def on_message(self, title, body):
        self.messages.append((title, body))

    def on_transcript_ready(self, p):
        self.ready.append(p)


class ManualRunner:
    def __init__(self):
        self.jobs = []

    def __call__(self, fn):
        self.jobs.append(fn)

    def run_all(self):
        while self.jobs:
            self.jobs.pop(0)()


@pytest.fixture
def env(tmp_path):
    class Env:
        pass

    e = Env()
    e.tmp = tmp_path
    e.capture = FakeCapture()
    e.engine = FakeEngine()
    e.models = FakeModelManager(tmp_path)
    e.listener = Listener()
    e.runner = ManualRunner()
    e.engine_dirs = []

    def engine_factory(model_dir):
        e.engine_dirs.append(model_dir)
        return e.engine

    def make(**overrides):
        kwargs = dict(
            capture_factory=lambda: e.capture,
            engine_factory=engine_factory,
            model_manager=e.models,
            output_dir=tmp_path / "out",
            fallback_dir=tmp_path / "fallback",
            listener=e.listener,
            silence_hint="İpucu.",
            run_in_background=e.runner,
            clock=lambda: 100.0,
            now=lambda: datetime(2026, 10, 6, 14, 30, 0),
        )
        kwargs.update(overrides)
        return Controller(**kwargs)

    e.make = make
    return e


def test_start_with_ready_model_goes_idle(env):
    c = env.make()
    c.start()
    assert c.state.phase is Phase.IDLE


def test_start_without_model_downloads_then_idle(env):
    env.models.ready = False
    c = env.make()
    c.start()
    assert c.state.phase is Phase.DOWNLOADING
    env.runner.run_all()
    assert c.state.phase is Phase.IDLE
    progresses = [s.progress for s in env.listener.states if s.phase is Phase.DOWNLOADING]
    assert progresses == [0.0, 0.4, 1.0]
    assert env.listener.messages[-1][0] == "Hazır"


def test_network_error_then_retry(env):
    env.models.ready = False
    env.models.errors = [ModelDownloadError("koptu")]
    c = env.make()
    c.start()
    env.runner.run_all()
    assert c.state.phase is Phase.ERROR
    assert c.state.error is ErrorKind.NETWORK
    assert env.listener.messages[-1][0] == "Model indirilemedi"
    c.retry_download()
    env.runner.run_all()
    assert c.state.phase is Phase.IDLE


def test_disk_full_error(env):
    env.models.ready = False
    env.models.errors = [DiskFullError("dolu")]
    c = env.make()
    c.start()
    env.runner.run_all()
    assert c.state.error is ErrorKind.DISK
    assert env.listener.messages[-1][0] == "Diskte yeterli yer yok"


def test_toggle_starts_recording(env):
    c = env.make()
    c.start()
    c.toggle()
    assert c.state.phase is Phase.RECORDING
    assert c.state.started_at == 100.0
    assert env.capture.started


def test_full_flow_writes_outputs_and_notifies(env):
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    assert c.state.phase is Phase.TRANSCRIBING
    assert c.state.progress == 0.0
    env.runner.run_all()
    assert c.state.phase is Phase.IDLE
    out = env.tmp / "out"
    txt = out / "2026-10-06 14.30 - Toplantı.txt"
    assert txt.read_text(encoding="utf-8-sig").splitlines() == [
        "Toplantı",
        "Tarih: 06.10.2026 14:30   Süre: 0:01",
        "",
        "[0:00] Bütçeyi konuştuk.",
    ]
    assert (out / "Ses kayıtları" / "2026-10-06 14.30 - Toplantı.flac").is_file()
    assert env.listener.ready == [txt]
    assert c.latest_transcript() == txt
    assert env.engine_dirs == [env.models.model_dir]
    progresses = [s.progress for s in env.listener.states if s.phase is Phase.TRANSCRIBING]
    assert progresses == [0.0, 0.5, 1.0]


def test_engine_released_after_each_transcription(env):
    # ~1.5 GB'lık model oturum açılışında başlayan uygulamada bütün gün bellekte kalmasın
    c = env.make()
    c.start()
    for _ in range(2):
        c.toggle()
        c.toggle()
        env.runner.run_all()
    assert len(env.engine_dirs) == 2


def test_capture_interruption_saves_and_transcribes(env):
    c = env.make()
    c.start()
    c.toggle()
    assert env.capture.on_interrupted is not None
    env.capture.on_interrupted()  # okuma thread'inden gelir
    env.runner.run_all()
    assert c.state.phase is Phase.IDLE
    assert list((env.tmp / "out").glob("*.txt"))
    assert any(t == "Kayıt kesildi" for t, _ in env.listener.messages)


def test_interruption_after_user_stopped_is_ignored(env):
    c = env.make()
    c.start()
    c.toggle()
    env.capture.on_interrupted()
    c.toggle()  # kullanıcı aynı anda durdurdu
    env.runner.run_all()
    assert len(env.engine.calls) == 1
    assert len(list((env.tmp / "out" / "Ses kayıtları").glob("*.flac"))) == 1


def test_wav_write_failure_falls_back_to_app_folder(env):
    # Review #1: Belgeler'e yazılamazsa (izin yok / disk) kayıt kaybolmamalı
    (env.tmp / "out").write_text("klasör değil, dosya", encoding="utf-8")  # mkdir başarısız olur
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    env.runner.run_all()
    audio = list((env.tmp / "fallback" / "Ses kayıtları").glob("*.flac"))
    assert len(audio) == 1
    assert (env.tmp / "fallback" / f"{audio[0].stem}.txt").is_file()
    assert any(t == "Kayıt farklı klasöre kaydedildi" for t, _ in env.listener.messages)


def test_wav_write_failure_everywhere_reports_error(env):
    (env.tmp / "out").write_text("x")
    (env.tmp / "fallback").write_text("x")
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    assert c.state.phase is Phase.IDLE
    assert env.listener.messages[-1][0] == "Bir sorun oluştu"


def test_progress_throttled_to_whole_percent(env):
    env.engine.progress = (0.001, 0.002, 0.003, 0.5)
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    env.runner.run_all()
    progresses = [s.progress for s in env.listener.states if s.phase is Phase.TRANSCRIBING]
    assert progresses == [0.0, 0.5, 1.0]


def test_silent_recording_skips_transcription(env):
    env.capture.audio = np.zeros(16000, dtype=np.float32)
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    assert c.state.phase is Phase.IDLE
    title, body = env.listener.messages[-1]
    assert title == "Kayıtta ses algılanmadı"
    assert body.endswith("İpucu.")
    assert not env.runner.jobs
    assert not (env.tmp / "out").exists()


def test_permission_error_stays_idle(env):
    env.capture.start_error = CapturePermissionError("yok")
    c = env.make()
    c.start()
    c.toggle()
    assert c.state.phase is Phase.IDLE
    assert env.listener.messages[-1][0] == "Sistem sesine izin verilmedi"


def test_unexpected_start_error_stays_idle(env):
    env.capture.start_error = RuntimeError("boom")
    c = env.make()
    c.start()
    c.toggle()
    assert c.state.phase is Phase.IDLE
    assert env.listener.messages[-1][0] == "Kayıt başlatılamadı"


def test_toggle_while_downloading_reports_percent(env):
    env.models.ready = False
    c = env.make()
    c.start()
    c._set_download_progress(0.42)
    c.toggle()
    title, body = env.listener.messages[-1]
    assert title == "Model hazırlanıyor"
    assert "%42" in body


def test_toggle_while_transcribing_is_ignored(env):
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    c.toggle()
    assert c.state.phase is Phase.TRANSCRIBING
    assert env.listener.messages[-1][0] == "Transkript sürüyor"


def test_empty_transcript(env):
    env.engine.segments = []
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    env.runner.run_all()
    assert c.state.phase is Phase.IDLE
    assert env.listener.messages[-1][0] == "Konuşma algılanamadı"
    assert not list((env.tmp / "out").glob("*.txt"))


def test_engine_failure_keeps_wav(env):
    env.engine.error = RuntimeError("model bozuk")
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    env.runner.run_all()
    assert c.state.phase is Phase.IDLE
    assert env.listener.messages[-1][0] == "Bir sorun oluştu"
    assert list((env.tmp / "out" / "Ses kayıtları").glob("*.flac"))


def test_shutdown_while_recording_saves_audio_without_transcribing(env):
    c = env.make()
    c.start()
    c.toggle()
    c.shutdown()
    assert list((env.tmp / "out" / "Ses kayıtları").glob("*.flac"))
    assert not env.runner.jobs


def test_latest_transcript_falls_back_to_newest_file(env):
    out = env.tmp / "out"
    out.mkdir()
    old, new = out / "a.txt", out / "b.txt"
    old.write_text("eski")
    new.write_text("yeni")
    os.utime(old, (1, 1))
    c = env.make()
    assert c.latest_transcript() == new


def test_latest_transcript_none_when_empty(env):
    assert env.make().latest_transcript() is None


def test_meeting_title_names_the_files(env):
    c = env.make()
    c.start()
    c.toggle()
    c.set_title("Yatırımcı görüşmesi: Ayşe / Q1")  # Windows'ta yasak karakterler temizlenir
    c.toggle()
    env.runner.run_all()
    out = env.tmp / "out"
    txt = out / "2026-10-06 14.30 - Yatırımcı görüşmesi Ayşe Q1.txt"
    assert env.listener.ready == [txt]
    assert txt.read_text(encoding="utf-8-sig").startswith("Yatırımcı görüşmesi Ayşe Q1\n")
    assert (out / "Ses kayıtları" / f"{txt.stem}.flac").is_file()


def test_title_typed_while_transcribing_is_used(env):
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    c.set_title("Haftalık sync")  # kullanıcı metne çevrilirken yazdı
    env.runner.run_all()
    assert env.listener.ready[0].name == "2026-10-06 14.30 - Haftalık sync.txt"


def test_same_name_twice_does_not_overwrite(env):
    c = env.make()
    c.start()
    for _ in range(2):
        c.set_title("Sync")
        c.toggle()
        c.toggle()
        env.runner.run_all()
    names = sorted(p.name for p in env.listener.ready)
    assert names == ["2026-10-06 14.30 - Sync (2).txt", "2026-10-06 14.30 - Sync.txt"]


def test_output_dir_can_change(env):
    c = env.make()
    c.start()
    c.set_output_dir(env.tmp / "Drive")
    c.toggle()
    c.toggle()
    env.runner.run_all()
    assert env.listener.ready[0].parent == env.tmp / "Drive"


def test_audio_is_stored_as_16khz_flac(env):
    import soundfile as sf

    env.capture.samplerate = 48000
    env.capture.audio = (np.sin(np.linspace(0, 600, 48000)) * 0.3).astype(np.float32)
    c = env.make()
    c.start()
    c.toggle()
    c.toggle()
    env.runner.run_all()
    flac = next((env.tmp / "out" / "Ses kayıtları").glob("*.flac"))
    info = sf.info(str(flac))
    assert (info.samplerate, info.format, info.subtype) == (16000, "FLAC", "PCM_16")
    assert abs(info.duration - 1.0) < 0.01


def test_mic_failure_is_reported_but_recording_continues(env):
    env.capture.mic_error = "izin yok"
    c = env.make()
    c.start()
    c.toggle()
    assert c.state.phase is Phase.RECORDING
    assert env.listener.messages[-1][0] == "Mikrofon açılamadı"
