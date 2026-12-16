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
    """Her adımı `<çıktı>.log`'a yazar: takılırsa ya da düşerse derleme betiği nerede olduğunu gösterir."""
    import traceback

    log = open(out_path + ".log", "w", encoding="utf-8", buffering=1)
    try:
        _self_test_steps(model_dir, audio_path, out_path, lambda step: log.write(step + "\n"))
    except BaseException:
        log.write(traceback.format_exc())
        raise SystemExit(1)
    finally:
        log.close()


def _self_test_steps(model_dir: str, audio_path: str, out_path: str, step) -> None:
    step("tkinter")
    import tkinter  # noqa: F401 - pencere kütüphanesi pakette mi

    from src.audio.mix import resample  # noqa: F401
    from src.audio.platform_detect import get_capture_class, get_mic_class
    from src.transcribe.whisper_engine import WhisperEngine

    step("ses modülleri")
    get_capture_class()
    get_mic_class()
    if sys.platform == "win32":
        import soundcard  # noqa: F401 - COM/cffi tanımları pakette mi
    else:
        import sounddevice  # noqa: F401 - PortAudio pakette mi
    step("model yükleniyor")
    engine = WhisperEngine(model_size=model_dir)
    step("transkript")
    result = engine.transcribe(audio_path)
    step("bitti")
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
