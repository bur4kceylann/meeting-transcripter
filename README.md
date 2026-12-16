# Transkript

Toplantının sesini kaydeder ve **kendi bilgisayarında** metne çevirir.
İnternete ses gönderilmez, ücret yok. Zoom, Google Meet, Teams, YouTube: bilgisayardan
ses çıkan her şeyde çalışır. Türkçe ve İngilizce dahil dili kendisi tanır.

---

## 1. İndir

| Bilgisayarın | İndir |
|---|---|
| **Windows** 10 / 11 | [Transkript-Windows-Kurulum.exe](https://github.com/bur4kceylann/meeting-transcripter/releases/latest/download/Transkript-Windows-Kurulum.exe) |
| **Mac** (M1 ve sonrası, macOS 14.4+) | [Transkript-Mac.dmg](https://github.com/bur4kceylann/meeting-transcripter/releases/latest/download/Transkript-Mac.dmg) |

## 2. Kur

**Windows**
1. İndirdiğin `Transkript-Windows-Kurulum.exe` dosyasını çift tıkla.
2. Mavi "Windows bilgisayarınızı korudu" penceresi çıkarsa: **Ek bilgi** → **Yine de çalıştır**.
   (Uygulama imzalı bir şirket uygulaması olmadığı için Windows bunu sorar.)
3. **İleri** → **Kur**. Masaüstüne **Transkript** kısayolu gelir.

**Mac**
1. İndirdiğin `Transkript-Mac.dmg` dosyasını çift tıkla.
2. **Transkript** simgesini **Applications** klasörüne sürükle.
3. Uygulamalar'dan **Transkript**'i aç.

İlk açılışta konuşma modeli bir kereliğine indirilir (1,6 GB, birkaç dakika).
Sonrasında internet gerekmez.

## 3. Kullan

1. Toplantı başlayınca **Transkript**'i aç ve **kırmızı düğmeye** bas.
2. **Toplantının adı** kutusuna ne olduğunu yaz (ör. *Yatırımcı görüşmesi - Ahmet Bey*).
   Kayıt sırasında da yazabilirsin. Zoom / Teams / Meet açıksa ad kendiliğinden önerilir.
3. Toplantı bitince düğmeye tekrar bas. Metin birkaç dakikada hazır olur.
4. **Aç**, **Klasörde göster** ya da **Metni kopyala** ile kullan, istediğin kişiye gönder.

İlk kayıtta bilgisayar izin sorar:
- **Mac:** "Ses kaydı" ve "Mikrofon" için **İzin Ver**.
- **Windows:** genelde sormaz. Kendi sesin kayda girmiyorsa:
  Ayarlar → Gizlilik ve güvenlik → Mikrofon → masaüstü uygulamalarına izin ver.

### Dosyalar nerede, adı ne?

- Varsayılan klasör: **Belgeler → Transkriptler**.
- Dosya adı toplantıya göre: `2026-12-16 14.30 - Yatırımcı görüşmesi - Ahmet Bey.txt`
- İçinde başlık, tarih, süre ve zaman damgalı paragraflar var:
  ```
  Yatırımcı görüşmesi - Ahmet Bey
  Tarih: 16.12.2026 14:30   Süre: 47:12

  [0:00] Merhaba, hoş geldiniz. Bugün ...
  [2:41] Bütçe tarafında ...
  ```
- Ses kaydı aynı adla **Ses kayıtları** alt klasöründe durur (gerekirse tekrar dinlemek için).

**İpucu - transkriptler kendiliğinden gitsin:** pencerenin altındaki **Değiştir** ile kayıt
klasörünü Google Drive / OneDrive / Dropbox'ta paylaşılan bir klasör yap. Her transkript
oraya düşer, paylaştığın kişi hemen görür.

### İyi sonuç için

- **Kendi sesimi de kaydet (mikrofon)** açık kalsın: senin konuştukların da metne girer.
- Kulaklık kullanmak en temiz sonucu verir (karşı tarafın sesi mikrofona yankı yapmaz).
- Metne çevirme sırasında pencereyi kapatma; bilgisayarı kullanmaya devam edebilirsin.

### Sorun olursa

Pencerenin altındaki **Hata kaydı**'na tıkla, açılan klasördeki `transkript.log`
dosyasını Burak'a gönder.

---

## Geliştirici notları

```bash
git clone https://github.com/bur4kceylann/meeting-transcripter.git
cd meeting-transcripter
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python src/ui/window.py          # pencereli uygulama
python src/main.py               # komut satırı (Ctrl+C ile durdur)
python src/main.py kayit.wav     # var olan ses dosyasını çevir
pytest                           # testler
```

macOS'ta sistem sesi küçük bir Swift yardımcısıyla yakalanır (derlenmiş hali git'te yok):

```bash
swiftc -O -target arm64-apple-macos14.4 tools/audio_tap.swift -o tools/audio_tap
```

- Model: `large-v3-turbo` (CTranslate2, int8). Gerçek bir Türkçe toplantıda medium'a göre
  daha isabetli; 3 dakikalık kayıtta işlemci süresi 397 sn → 154 sn, bellek 2,4 → 1,9 GB.
- Sürüm çıkarma (Windows kurulumu + imzalı Mac DMG): [docs/release.md](docs/release.md).
