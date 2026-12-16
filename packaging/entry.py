"""PyInstaller giriş noktası (macOS Transkript.app ve Windows Transkript.exe).

`--self-test <model_dir> <ses_dosyası> <çıktı.txt>`: paketin tüm ağır bağımlılıklarının
(ctranslate2, onnxruntime VAD, PyAV, ses kütüphaneleri, Tk) paket içinde
yüklenebildiğini doğrulamak için transkripti dosyaya yazar ve çıkar. Pencereli
uygulamanın (Windows) konsolu olmadığından çıktı stdout'a değil dosyaya yazılır.
Derleme betikleri kullanır.
"""

import multiprocessing
import sys


def _self_test(model_dir: str, audio_path: str, out_path: str) -> None:
    import tkinter  # noqa: F401 - pencere kütüphanesi pakette mi

    from src.audio.mix import resample  # noqa: F401
    from src.audio.platform_detect import get_capture_class, get_mic_class
    from src.transcribe.whisper_engine import WhisperEngine

    get_capture_class()
    get_mic_class()
    if sys.platform == "win32":
        import soundcard  # noqa: F401 - COM/cffi tanımları pakette mi
    else:
        import sounddevice  # noqa: F401 - PortAudio pakette mi
    result = WhisperEngine(model_size=model_dir).transcribe(audio_path)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(result.text)


if __name__ == "__main__":
    # Paketli uygulamada multiprocessing (ör. resource_tracker) kendi ikilisini alt süreç
    # olarak çalıştırır; freeze_support o çağrıları yakalayıp görevini yapar ve çıkar.
    multiprocessing.freeze_support()
    if len(sys.argv) == 5 and sys.argv[1] == "--self-test":
        _self_test(*sys.argv[2:5])
        sys.exit(0)
    from src.ui.window import main

    main()
