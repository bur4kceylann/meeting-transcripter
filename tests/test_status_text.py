from src.app.controller import Phase, State
from src.ui.status_text import elapsed_text, quit_confirmation


def test_recording_elapsed():
    assert elapsed_text(State(Phase.RECORDING, started_at=100.0), 292.4) == "03:12"
    assert elapsed_text(State(Phase.RECORDING, started_at=0.0), 3725.0) == "1:02:05"
    assert elapsed_text(State(Phase.RECORDING, started_at=None), 50.0) == "00:00"


def test_quit_confirmation_only_while_working():
    assert quit_confirmation(State(Phase.IDLE)) is None
    assert quit_confirmation(State(Phase.DOWNLOADING, progress=0.2)) is None
    recording = quit_confirmation(State(Phase.RECORDING, started_at=0))
    assert recording.title == "Kayıt sürüyor"
    assert recording.stop_button == "Durdur ve Metne Çevir"
    transcribing = quit_confirmation(State(Phase.TRANSCRIBING, progress=0.4))
    assert transcribing.title == "Transkript sürüyor"
    assert transcribing.stop_button is None
