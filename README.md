# Enchanted Loops — Android Müzik & YouTube Hazırlayıcı

YouTube'daki **Enchanted Loops** kanalı için tek dokunuşla sakin loop müziği (`muzik.mp3`, 256 kbps) ve YouTube meta verisi (`youtube.txt`) hazırlayan Android uygulaması.

## APK Nasıl Üretilir? (En Kolay 2 Yol)

### Yol 1: Bilgisayar Kurulumu Olmadan GitHub Actions ile (Önerilen)
1. Ücretsiz bir GitHub hesabı açıp yeni bir repo oluşturun (ör. `enchanted-loops-apk`).
2. Bu klasördeki tüm dosyaları (`.github` klasörü dahil) repoya yükleyin.
3. GitHub'da **Actions** sekmesine tıklayın → **"APK Üret (Enchanted Loops)"** → **"Run workflow"** düğmesine basın.
4. 2–3 dakika içinde işlem biter; sayfanın altındaki **Artifacts → EnchantedLoops-debug-apk** bağlantısından `app-debug.apk` dosyasını indirip telefonunuza kurun.

### Yol 2: Android Studio veya Komut Satırı ile
1. **Android Studio**'yu açın → **Open** ile bu klasörü seçin.
2. Gradle senkronizasyonu bitince menüden **Build → Build Bundle(s) / APK(s) → Build APK(s)** seçin.
3. Komut satırı (Gradle 8.9 + JDK 17 + Android SDK kuruluysa):
   ```bash
   gradle assembleDebug
   ```
4. Çıktı APK: `app/build/outputs/apk/debug/app-debug.apk`

## Çıktılar Nereye Kaydedilir?
Telefonun **İndirilenler / EnchantedLoops** (`Downloads/EnchantedLoops/`) klasörüne:
- `muzik.mp3` (256 kbps, parça başı -18 LUFS normalizasyonlu, 3 sn geçişli, son 6 sn fade-out)
- `youtube.txt` (Başlık, zaman damgalı parça listesi, CC BY 4.0 atıfları, hashtag ve etiketler)
