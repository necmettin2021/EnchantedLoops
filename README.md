# ✨ Enchanted Studio

Enchanted Loops kanalı için tek yerden yönetim programı (Windows + Python) ve telefon uygulaması.

## Nasıl çalışır?
- **Bilgisayar:** `BASLAT.bat` programı açar. Videoyu, kapağı, SEO'yu bilgisayar yapar.
- **Telefon (APK):** Bilgisayardaki paneli uzaktan açar. Ağır iş telefonda değil, bilgisayarda çalışır.
- **Güncelleme:** Yeni sürümü bu depoya yüklersin → telefondaki (ya da panelin üstündeki) **🔄 Güncelle** düğmesi bilgisayardaki programa son sürümü indirtir.

## İlk kurulum (bir kez)
1. GitHub'da bu depoyu **herkese açık (Public)** yap. (Gizli bilgi içermez: anahtarlar, PIN ve kişisel dosyalar `.gitignore` ile dışarıda kalır.)
2. Panel → **Ayarlar → 🔄 Güncelleme** → GitHub deposu: `kullanici/depo-adi` → Kaydet.
3. GitHub → **Actions** sekmesi → "APK" işi bitince (5-10 dk) **Releases → apk-son → Enchanted-Studio.apk** dosyasını telefona indirip kur.
4. Uygulamayı aç → bilgisayardaki siyah pencerede yazan **Telefon adresi** ve **PIN**'i yaz.

## Her güncellemede
1. Yeni dosyaları depo klasörüne kopyala.
2. VS Code → Kaynak Denetimi → **Commit** → **Sync Changes**.
3. Telefonda uygulamayı aç → **🔄 Güncelle**.

`VERSION` dosyasındaki numara büyüdükçe program "yeni sürüm var" der.


## Kilit (islenmis videolar) ve komutlar

- `islenmis_videolar.json`: **islenmis tum videolar KILITLIDIR**. Ilk calistirmada kanaldaki mevcut tum videolar kilitlenir; program yalnizca yeni (islenmemis) videoyu optimize eder. Kilitli videonun baslik/aciklama/etiketi degistirilmez (dil ekleme ayri bir ozelliktir ve metne dokunmaz).
- Yedek sablonla (Gemini'siz) yazilan ya da yazdiktan sonra dogrulanamayan video kilitlenmez: `inceleme_bekliyor` olur ve sonraki calistirmada Gemini ile yeniden denenir.
- Kilidi acmak (yalnizca bu bayrak): `py -3 makine.py --yeniden-optimize <video_id> [<video_id> ...]`
- Her yazmadan once eski deger `yedek/yazma_<oturum>_<video_id>.json` dosyasina kaydedilir. Geri almak icin:
  `py -3 makine.py --geri-al` (son yazma oturumu) ya da `py -3 makine.py --geri-al <video_id>` (tek video)
- Dogrulamayi 3 denemede gecemeyen metin YAZILMAZ; rapor: `cikti/seo_dogrulama_raporu.json`
- Testler: `py -3 -B -m unittest test_seo_dogrula test_makine_kurallar -v`
