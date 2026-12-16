from src.app.settings import Settings, load, save
from src.audio.meeting_detect import title_from_windows


def test_settings_roundtrip_and_defaults(tmp_path):
    path = tmp_path / "s.json"
    assert load(path) == Settings()
    save(path, Settings(output_dir="C:\\Drive\\Toplantılar", include_mic=False))
    assert load(path) == Settings(output_dir="C:\\Drive\\Toplantılar", include_mic=False)


def test_broken_settings_fall_back_to_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{bozuk")
    assert load(path) == Settings()
    path.write_text('{"include_mic": "evet", "output_dir": 5, "eski": 1}')
    assert load(path) == Settings()
    path.write_text("[]")
    assert load(path) == Settings()


def test_meeting_titles_from_window_titles():
    assert title_from_windows(["Belgeler", "Haftalık Satış | Microsoft Teams"]) == "Teams - Haftalık Satış"
    assert title_from_windows(["Toplantı | Microsoft Teams"]) == "Teams toplantısı"
    assert title_from_windows(["Meet - Yatırımcı - ön görüşme - Google Chrome"]) == "Meet - Yatırımcı - ön görüşme"
    assert title_from_windows(["Meet - abc-defg-hij ve 2 sayfa daha - Google Chrome"]) == "Google Meet toplantısı"
    assert title_from_windows(["Meet - Plan - Microsoft\u200b Edge"]) == "Meet - Plan"
    assert title_from_windows(["Zoom Meeting"]) == "Zoom toplantısı"
    assert title_from_windows(["Not Defteri", "Microsoft Teams"]) == ""
