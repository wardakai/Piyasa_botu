# Piyasa Sinyal Botu — Ücretsiz Bulut Kurulum Kılavuzu

Bu paket **evdeki bilgisayarınız kapalıyken bile** ücretsiz **GitHub Actions** üzerinde her 30 dakikada bir çalışır, **Kripto (Binance)**, **ABD Borsası** ve **BIST** için kısa (`1h`) ve orta vade (`4h` / `1d`) sinyaller üretir, Android telefonunuza push bildirimi gönderir ve mobil arayüzü (**GitHub Pages PWA**) günceller.

## 5 Adımda Kurulum
1. **GitHub hesabı açın** (ücretsiz) ve yeni bir depo (*Repository*) oluşturun (ör. `piyasa-botu`).
2. ZIP içindeki tüm dosyaları (`.github/workflows/tara.yml` dahil!) bu depoya yükleyin.
3. **Telefon bildirimi için (isteğe bağlı ama önerilen):**
   - Android Play Store'dan ücretsiz **ntfy** uygulamasını kurun.
   - Uygulamada kendinize özel tahmin edilemez bir konu adı açın (ör. `deniz_piyasa_839201`).
   - GitHub deponuzda **Settings → Secrets and variables → Actions → New repository secret** yoluna gidip `NTFY_TOPIC` adıyla bu konu adını ekleyin.
   - *(Telegram kullanmak isterseniz `TELEGRAM_TOKEN` ve `TELEGRAM_CHAT_ID` secret'larını ekleyebilirsiniz.)*
4. **İlk taramayı çalıştırın:** GitHub'da **Actions → Piyasa Tarayici → Run workflow** butonuna basın.
5. **Android arayüzünü telefona ekleyin:**
   - GitHub deponuzda **Settings → Pages → Branch: main / Folder: /docs** seçip kaydedin.
   - Verilen URL'yi Android Chrome'da açın ve menüden **Ana ekrana ekle** seçerek uygulama simgesi oluşturun.

*Not:* Tüm sinyaller yalnızca teknik analiz tabanlı karar destek amaçlıdır, yatırım tavsiyesi değildir.
