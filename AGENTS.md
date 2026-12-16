# CLAUDE.md - Proje Bağlamı

Bu dosya Claude Code tarafından otomatik okunur. Projenin amacını, mimarisini ve
kurallarını burada tanımlıyoruz.

## Proje Amacı

Windows ve macOS'ta teknik bilmeyen birinin de kullanabildiği, tek pencereli bir
toplantı transkript uygulaması (Linux ve CLI de çalışır). Bilgisayarın **çıkış sesini**
(loopback: karşı tarafın sesi) ve isteğe bağlı olarak **mikrofonu** (kullanıcının
kendi sesi) yakalar, birleştirir ve **yerel olarak** (offline, API kullanmadan)
faster-whisper ile metne çevirir. Transkript toplantının adıyla kaydedilir.

Sadece transkript çıktısı isteniyor. **Özet / LLM / bulut API YOK.** Maliyet $0.

## Kesin Kurallar (bunlara uy)

- Hiçbir bulut STT veya LLM API'si kullanma. Her şey yerel çalışacak.
- Sistem sesi (loopback) her zaman yakalanır; mikrofon varsayılan açık, arayüzden kapatılabilir.
  İkisi `src/audio/mix.py` ile 16 kHz'de birleştirilir. Kayıt süresi duvar saatiyle aynı
  kalmalı (sessizlik düşerse mikrofonla hizalama bozulur): capture modülleri boşlukları doldurur.
- Testlerde hoparlörden ses çalma (`say`, `afplay` yok). Kaliteyi `output/` içindeki gerçek
  kayıtları yeniden çevirip mevcut transkriptlerle karşılaştırarak ölç.
- Platforma özgü kod `src/audio/` altında izole edilecek; ortak kod OS bilmemeli.
- Model dosyaları (`models/`) ve ses kayıtları git'e commit edilmeyecek.
- Türkçe dahil çok dilli transkript desteklenecek (Whisper dili otomatik algılar).

## Hedef Platformlar ve Ses Yakalama Yöntemi

- **Windows** → WASAPI loopback + mikrofon (ek sürücü gerekmez). `soundcard` kütüphanesi;
  COM'u bozmamak için yalnızca kayıt thread'inde import edilir.
- **macOS** → Core Audio Process Tap (macOS 14.4+, sürücü gerekmez). `tools/audio_tap` (Swift)
  yardımcısı stdout'a PCM yazar, `capture_macos.py` okur.
- **Linux** → PulseAudio / PipeWire "monitor" kaynağı. `sounddevice`.

`src/audio/platform_detect.py` çalışma zamanında OS'u algılayıp doğru modülü seçer.

## Teknoloji Yığını

- Dil: **Python 3.10+**
- STT: **faster-whisper**, model `large-v3-turbo` (sabit commit, `model_manager.py`), CPU int8.
  Ayarlar `whisper_engine.TRANSCRIBE_OPTIONS`; gerekçesi ve ölçümü yorumda.
- Ses: **soundcard** (Windows) + **sounddevice** (Linux, macOS mikrofon) + **tools/audio_tap** (macOS sistem sesi)
- Arayüz: **tkinter** (`src/ui/window.py`), her iki OS'ta aynı; açık tema sabit.
- Çıktı: `Belgeler/Transkriptler/<YYYY-MM-DD HH.MM> - <toplantı adı>.txt` (başlık + zaman damgalı
  paragraflar, UTF-8 BOM) ve `Ses kayıtları/` altında aynı adla 16 kHz FLAC. CLI ayrıca `.srt` yazar.

## Klasör Yapısı

```
transcript-tool/
├── CLAUDE.md
├── README.md
├── requirements.txt / requirements-dev.txt
├── src/
│   ├── main.py                  # CLI giriş noktası
│   ├── app/                     # OS bilmeyen uygulama çekirdeği
│   │   ├── controller.py        # durum makinesi: kayıt → transkript → dosya
│   │   ├── model_manager.py     # model hazır mı / ilerlemeli indirme
│   │   ├── paths.py             # paketli / kaynak klasörleri
│   │   ├── settings.py          # kayıt klasörü, mikrofon ayarı (JSON)
│   │   └── logging_setup.py
│   ├── ui/                      # ince platform kabukları
│   │   ├── window.py            # tek pencereli arayüz (Windows + macOS)
│   │   ├── system.py            # dosya/klasör açma, izin bağlantıları, düşük öncelik
│   │   └── status_text.py       # durum → arayüz metinleri
│   ├── audio/
│   │   ├── platform_detect.py   # OS algıla, doğru capture modülünü döndür
│   │   ├── capture_windows.py   # WASAPI loopback + mikrofon
│   │   ├── capture_mic.py       # macOS/Linux mikrofon (PortAudio)
│   │   ├── mix.py               # yeniden örnekleme + sistem/mikrofon karışımı
│   │   ├── meeting_detect.py    # açık Zoom/Teams/Meet'ten toplantı adı önerisi
│   │   ├── capture_macos.py     # tools/audio_tap'ten PCM okur
│   │   └── capture_linux.py     # PulseAudio monitor
│   ├── transcribe/
│   │   └── whisper_engine.py    # faster-whisper sarmalayıcı
│   └── output/
│       └── writer.py            # .txt / .srt yazma
├── tools/
│   └── audio_tap.swift          # Core Audio Process Tap yardımcısı
├── packaging/                   # PyInstaller spec'leri, Mac DMG (imzalı) + Windows Inno Setup
├── models/                      # (gitignore) indirilen Whisper modelleri
└── tests/
```

## Test / Doğrulama

Değişikliği gerçek uygulamada uçtan uca doğrula (`python src/ui/window.py`). Transkript
kalitesini `output/` içindeki gerçek toplantı kayıtlarıyla ölç; hoparlörden ses çalma.

Birim testleri: `pytest`. Gerçek ses/model gerektirenler: `pytest -m e2e`. Dağıtım: `docs/release.md`.
