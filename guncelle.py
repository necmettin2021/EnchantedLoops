# -*- coding: utf-8 -*-
"""Kendini GitHub'dan guncelleme: kodu indirir, denetler, yedekler, yerine koyar, yeniden baslatir. Kullanici verisine (state, token, PIN...) DOKUNMAZ."""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

KOK = Path(__file__).resolve().parent
KOD_UZANTI = {".py", ".html", ".bat", ".txt"}
ATLA_DIZIN = {".git", ".github", "android", "__pycache__", "yedek_kod"}
KORUNAN = {"state.json", "token.json", "telegram.json", "panel_pin.txt", "gunluk.txt", "ana_prompt.json", "kanal_raporu.json", "fikir.json", "hata.txt",
            "islenmis_videolar.json", "token_analitik.json", "client_secret.json", "github_token.txt", "token_yorum.json", "bekleyen_isler.json", "asamalar.json", "muzik_kutuphanesi.json"}


class GuncelleHata(Exception):
    pass


def surum():
    try:
        return (KOK / "VERSION").read_text(encoding="utf-8").strip() or "0"
    except Exception:
        return "0"


def _anahtar(s):
    return tuple(int(x) for x in re.findall(r"\d+", s or "")) or (0,)


def _denetle(repo, dal):
    repo, dal = (repo or "").strip().strip("/"), (dal or "main").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise GuncelleHata("Önce Ayarlar'a GitHub deposunu şöyle yaz: kullanici/depo-adi")
    if not re.fullmatch(r"[\w./-]+", dal):
        raise GuncelleHata("Dal adı geçersiz (genelde main).")
    return repo, dal


def _token():
    """Ozel (private) depo icin okuma anahtari (yalniz bu bilgisayarda: github_token.txt)."""
    try:
        return (KOK / "github_token.txt").read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _al(url, sn=60, token="", raw=False):
    bas = {"User-Agent": "EnchantedStudio-Updater"}
    if token:
        bas["Authorization"] = "Bearer " + token
        bas["Accept"] = "application/vnd.github.raw" if raw else "application/vnd.github+json"
    istek = urllib.request.Request(url, headers=bas)
    with urllib.request.urlopen(istek, timeout=sn) as r:
        return r.read()


def _surum_url(repo, dal, token):
    return f"https://api.github.com/repos/{repo}/contents/VERSION?ref={dal}" if token else f"https://raw.githubusercontent.com/{repo}/{dal}/VERSION"


def _zip_url(repo, dal, token):
    return f"https://api.github.com/repos/{repo}/zipball/{dal}" if token else f"https://github.com/{repo}/archive/refs/heads/{dal}.zip"


def _zip_surum(repo, dal, token=""):
    """Depoyu zip olarak indirip VERSION'u okur (dosyalar alt klasordeyse de calisir). Donus: (surum, kok_yolu)."""
    veri = _al(_zip_url(repo, dal, token), 90, token)
    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        pan = sorted([n for n in z.namelist() if n.endswith("panel.py")], key=lambda n: n.count("/"))
        if not pan:
            raise GuncelleHata(f"'{repo}' deposu bulundu ama içinde panel.py yok: programın dosyaları depoya YÜKLENMEMİŞ. GitHub → Add file → Upload files ile programın dosyalarını yükle.")
        kok = pan[0][:-len("panel.py")]
        try:
            return z.read(kok + "VERSION").decode("utf-8").strip() or "0", kok
        except KeyError:
            return "0", kok


def kontrol(repo, dal="main"):
    repo, dal = _denetle(repo, dal)
    token = _token()
    try:
        uzak = _al(_surum_url(repo, dal, token), 15, token, raw=True).decode("utf-8").strip()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) and token:
            raise GuncelleHata("GitHub erişim anahtarı kabul edilmedi (süresi dolmuş ya da yetkisiz). Yenisini oluştur: Contents = Read-only, Repository access = sadece bu depo; sonra Ayarlar'a yapıştır.")
        if e.code not in (404,):
            raise GuncelleHata(f"GitHub cevap vermedi (HTTP {e.code}). Biraz sonra tekrar dene.")
        # VERSION dogrudan bulunamadi: depo zip'ini deneyip sebebi bul (alt klasor / yanlis dal / ozel depo)
        for d in dict.fromkeys([dal, "main", "master"]):
            try:
                uzak, kok = _zip_surum(repo, d, token)
            except urllib.error.HTTPError as e2:
                if e2.code in (401, 403) and token:
                    raise GuncelleHata("GitHub erişim anahtarı bu depoya yetkili değil: anahtarı oluştururken 'Only select repositories' altında bu depoyu seçip Contents = Read-only ver.")
                if e2.code == 404:
                    continue
                raise GuncelleHata(f"GitHub cevap vermedi (HTTP {e2.code}). Biraz sonra tekrar dene.")
            except GuncelleHata:
                raise
            except Exception as e2:
                raise GuncelleHata("GitHub'a ulaşılamadı (internet?): " + str(e2)[:100])
            if d != dal:
                raise GuncelleHata(f"Depo bulundu ama ana dalın adı '{d}' (sen '{dal}' yazmışsın). Ayarlar → Güncelleme → Dal kısmına '{d}' yaz, kaydet.")
            return {"yerel": surum(), "uzak": uzak, "yeni": _anahtar(uzak) > _anahtar(surum()), "eski": _anahtar(uzak) < _anahtar(surum()), "not": ("dosyalar depoda '" + kok.rstrip("/") + "' klasörünün içinde") if kok else ""}
        if token:
            raise GuncelleHata(f"'{repo}' deposu bu anahtarla bulunamadı (404). Kontrol et: depo adı doğru mu (büyük-küçük harf dahil)? Anahtarın 'Only select repositories' kısmında bu depo seçili mi?")
        raise GuncelleHata(f"'{repo}' deposu açık erişimle bulunamadı (404). Depo ÖZEL (private) ise sorun yok: Ayarlar → Güncelleme → 'GitHub erişim anahtarı' kutusuna okuma anahtarı yapıştır (nasıl alınır orada yazıyor). "
                           "Depo adı yanlış olabilir (büyük-küçük harf dahil) ya da depo boş olabilir.")
    except Exception as e:
        raise GuncelleHata("GitHub'a ulaşılamadı (internet?): " + str(e)[:100])
    return {"yerel": surum(), "uzak": uzak, "yeni": _anahtar(uzak) > _anahtar(surum()), "eski": _anahtar(uzak) < _anahtar(surum())}


def _soyle_derle(klasor):
    for f in klasor.rglob("*.py"):
        if any(p in ATLA_DIZIN for p in f.relative_to(klasor).parts):
            continue
        try:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")
        except SyntaxError as e:
            raise GuncelleHata(f"İndirilen sürümde hata var ({f.name}, satır {e.lineno}). Güncelleme YAPILMADI, bir şey bozulmadı.")


def uygula(repo, dal="main", zip_yolu=None, zorla=False):
    """Son kodu indirir ve yerine koyar. Donus: {'mesaj', 'yeniden'}. Hata olursa eski kod aynen kalir.
    KORUMA: GitHub'daki surum yerel surumden ESKIYSE indirmez (yeni dosyalarin uzerine eskisini yazmasin); zorla=True ile asilir."""
    if zip_yolu:
        veri = Path(zip_yolu).read_bytes()
    else:
        repo, dal = _denetle(repo, dal)
        try:
            tk = _token()
            veri = _al(_zip_url(repo, dal, tk), 90, tk)
        except Exception as e:
            raise GuncelleHata("İndirilemedi (internet ya da depo adı?): " + str(e)[:100])
    gecici = Path(tempfile.mkdtemp(prefix="enchanted_guncelle_"))
    try:
        try:
            with zipfile.ZipFile(io.BytesIO(veri)) as z:
                z.extractall(gecici)
        except zipfile.BadZipFile:
            raise GuncelleHata("İndirilen dosya zip değil (depo özel olabilir: herkese açık yap).")
        adaylar = [p.parent for p in gecici.rglob("panel.py")]
        if not adaylar:
            raise GuncelleHata("İndirilen pakette panel.py yok: yanlış depo olabilir.")
        yeni = min(adaylar, key=lambda p: len(p.parts))
        for gerek in ("makine.py", "kapak.py", "panel.html"):
            if not (yeni / gerek).exists():
                raise GuncelleHata(f"İndirilen pakette {gerek} yok: eksik yükleme olabilir. Güncelleme YAPILMADI.")
        _soyle_derle(yeni)
        eski_s = surum()
        yeni_s = (yeni / "VERSION").read_text(encoding="utf-8").strip() if (yeni / "VERSION").exists() else "?"
        if not zorla and yeni_s != "?" and _anahtar(yeni_s) < _anahtar(eski_s):
            raise GuncelleHata(f"GitHub'daki sürüm ({yeni_s}) senin sürümünden ({eski_s}) daha ESKİ: indirmedim, hiçbir dosyan değişmedi. "
                               "Çözüm: yeni dosyalarını önce GitHub'a yükle (depoda Add file → Upload files).")
        # yedek
        yedek = KOK / "yedek_kod" / f"{eski_s}_{time.strftime('%Y%m%d_%H%M%S')}"
        yedek.mkdir(parents=True, exist_ok=True)
        kopyalanan = []
        for f in yeni.rglob("*"):
            if not f.is_file():
                continue
            rel = f.relative_to(yeni)
            if any(p in ATLA_DIZIN for p in rel.parts) or rel.name in KORUNAN:
                continue
            if f.suffix.lower() not in KOD_UZANTI and rel.name != "VERSION":
                continue
            hedef = KOK / rel
            if hedef.exists():
                (yedek / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(hedef, yedek / rel)
            kopyalanan.append((f, hedef, rel))
        try:
            for f, hedef, rel in kopyalanan:
                hedef.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, hedef)
            _soyle_derle(KOK)
        except Exception as e:   # geri al
            for f, hedef, rel in kopyalanan:
                if (yedek / rel).exists():
                    shutil.copy2(yedek / rel, hedef)
            raise GuncelleHata("Güncelleme sırasında hata, eski sürüme DÖNÜLDÜ: " + str(e)[:100])
        eskiler = sorted((KOK / "yedek_kod").glob("*"))
        for e in eskiler[:-3]:
            shutil.rmtree(e, ignore_errors=True)   # son 3 yedek kalir
        return {"mesaj": f"✅ Güncellendi: {eski_s} → {yeni_s}. Program birkaç saniyede yeniden açılıyor.", "yeniden": True, "eski": eski_s, "yeni": yeni_s}
    finally:
        shutil.rmtree(gecici, ignore_errors=True)


def yeniden_baslat():
    """Ayni komutla programi yeniden acar (3 sn sonra: port bosalsin diye)."""
    argv = [sys.executable] + sys.argv
    kod = "import time,subprocess,os;time.sleep(3);subprocess.Popen(%r, cwd=%r)" % (argv, str(KOK))
    env = dict(os.environ, ENCHANTED_YENIDEN="1")
    bayrak = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0
    subprocess.Popen([sys.executable, "-c", kod], cwd=str(KOK), env=env, creationflags=bayrak, close_fds=True)
    os._exit(0)
