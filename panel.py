"""Enchanted Patron Paneli. Tarayicidan (bilgisayar ve telefon) kullanilir.
Departmanlar: Arastirma, Yaratici, Produksiyon, Yayin & SEO, Kanal Yoneticisi. Sen patronsun."""
import base64
import copy
import datetime as dt
import json
import os
import queue
import re
import secrets
import socket
import sys
sys.dont_write_bytecode = True   # __pycache__ birakma
import threading
import time
import traceback
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import makine as mk

ROOT = mk.ROOT
DEPT = {
    "arastirma": ("Araştırma Şefi", "🔎", "İstatistikleri okur; en iyi tür, süre ve yayın saatini bulur."),
    "yaratici": ("Yaratıcı Yönetmen", "💡", "Yeni video fikri, görsel istemi ve efektleri belirler."),
    "uretim": ("Prodüksiyon Şefi", "🎬", "Görseli hareketlendirir, müziği koyar, videoyu hazırlar."),
    "yayin": ("Yayın & SEO Şefi", "📤", "Başlık, açıklama, etiket, çeviri ve yayın saatini ayarlar."),
    "kanal": ("Kanal Yöneticisi", "🛠️", "Eski videoları ve kanal ayarlarını düzeltir; banner ve logo hazırlar."),
}
STOP = mk.STOP_EV
QUEUE = queue.Queue()
CUR = {"ad": None, "bas": 0.0}
LOG = deque(maxlen=400)
DURUM = {k: {"durum": "bekliyor", "mesaj": "", "zaman": 0.0} for k in DEPT}
CACHE = {"gpu": None, "plan": None, "kanal_plan": None, "paket": None, "deneme": None, "mod": None}
SON_HAZIR = {}  # son biten videonun bilgisi (panel buyuk "VIDEO HAZIR" kartini bundan gosterir)
try:
    SON_HAZIR.update(json.loads((ROOT / "son_hazir.json").read_text(encoding="utf-8")))
except Exception:
    pass
PORT = 8765


ASAMA = {}   # aile -> {"asama": yok|analiz|uygulandi|geri|kuyruk, "t": zaman, "ozet": metin}
_ASAMA_F = ROOT / "asamalar.json"
try:
    ASAMA.update(json.loads(_ASAMA_F.read_text(encoding="utf-8")))
except Exception:
    pass
_AN = ("analiz",)
ASAMA_HARITA = {**{k: ("seo", "analiz") for k in ("opt_analiz", "opt_yeni", "opt_hizli", "opt_deneme", "plan_ice_aktar")},
                "opt_seo": ("seo", "analiz"), "opt_dil": ("diller", "analiz"),
                "kanal_incele": ("kanal", "analiz"), "kanal_uygula": ("kanal", "uygulandi"), "kanal_tek": ("kanal", "uygulandi"), "kanal_geri": ("kanal", "geri"),
                "vitrin_incele": ("vitrin", "analiz"), "vitrin_uygula": ("vitrin", "uygulandi"), "vitrin_geri": ("vitrin", "geri"),
                "liste_incele": ("liste", "analiz"), "liste_uygula": ("liste", "uygulandi"), "liste_geri": ("liste", "geri"),
                "marka_incele": ("marka", "analiz"), "marka_uygula": ("marka", "uygulandi"), "marka_geri": ("marka", "geri"),
                "yorum_incele": ("yorum", "analiz"), "yorum_uygula": ("yorum", "uygulandi"), "yorum_geri": ("yorum", "geri"),
                "atif_incele": ("atif", "analiz"), "atif_uygula": ("atif", "uygulandi"), "atif_geri": ("atif", "geri"),
                "kapak_prompt": ("kapak", "uygulandi"), "kapak_prompt_yeniden": ("kapak", "uygulandi"), "vitrin_elle": ("elle", "uygulandi")}
OPT_ORTAK = {"opt_uygula": "uygulandi", "opt_geri": "geri", "opt_iptal": "yok", "opt_sifirla": "yok"}   # hangi sayfaya (SEO / Diller) ait oldugu son analizden bilinir
AILE_EK = {"yorum_baglan": "yorum"}


def _aile_bul(kod):
    if kod in OPT_ORTAK:
        return CACHE.get("opt_aile") or "seo"
    m = ASAMA_HARITA.get(kod)
    return m[0] if m else AILE_EK.get(kod)


def _asama_yaz(kod, rec):
    aile = _aile_bul(kod)
    rec["aile"] = aile
    a = OPT_ORTAK.get(kod) or (ASAMA_HARITA.get(kod) or (None, None))[1]
    if aile in ("seo", "diller") and a == "analiz" and rec["durum"] == "tamam":
        CACHE["opt_aile"] = aile
    if not aile or not a or rec["durum"] != "tamam":
        return
    ASAMA[aile] = {"asama": "kuyruk" if rec.get("kuyruk") else a, "t": time.time(), "ozet": rec.get("sonuc", "")}
    try:
        _ASAMA_F.write_text(json.dumps(ASAMA, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


BEKLEYEN = []   # YouTube gunluk limiti yuzunden yapilamayan isler: limit yenilenince OTOMATIK tekrar denenir
_BEK_F = ROOT / "bekleyen_isler.json"
try:
    BEKLEYEN.extend(json.loads(_BEK_F.read_text(encoding="utf-8")))
except Exception:
    pass


def _bekleyen_yaz():
    try:
        _BEK_F.write_text(json.dumps(BEKLEYEN, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _kota_metni(m):
    m = str(m)
    return ("limiti doldu" in m and "YouTube" in m) or "GÜNLÜK KOTASI doldu" in m or "quotaExceeded" in m


def _bekleyene_ekle(rec, kap):
    t = mk.kota_sifirlanma(time.time()) + 180
    if not any(b["kod"] == rec["kod"] and b.get("kap") == kap for b in BEKLEYEN):
        BEKLEYEN.append({"kod": rec["kod"], "kap": kap, "ad": rec["ad"], "n": rec["n"], "t_dene": t})
        _bekleyen_yaz()
    rec["durum"] = "bekliyor"
    mk.KOTA["dolu"] = time.time()


def _bekleyen_baslat(hepsi=False):
    simdi, n = time.time(), 0
    for b in list(BEKLEYEN):
        if hepsi or simdi >= b["t_dene"]:
            try:
                sirala(b["kod"], b.get("kap"), bool((b.get("kap") or {}).get("zorla")))
                BEKLEYEN.remove(b)
                n += 1
            except mk.Hata:
                break
    if n:
        _bekleyen_yaz()
        logla(f"⏰ Bekleyen {n} iş otomatik başlatıldı.")
    return n


def bekleyen_izci():
    while True:
        time.sleep(45)
        try:
            if BEKLEYEN and not CUR["ad"] and QUEUE.empty():
                _bekleyen_baslat()
        except Exception:
            pass


def _kota_durum():
    simdi = time.time()
    ileri = mk.kota_sifirlanma(simdi)
    return {"dolu": bool(mk.KOTA["dolu"] > ileri - 86400), "sifirlanma": ileri + 180,
            "bekleyen": [{"n": b["n"], "ad": b["ad"], "t": b["t_dene"]} for b in BEKLEYEN]}


def _kuyruk_isaretle():
    if _REC["r"] is not None:
        _REC["r"]["kuyruk"] = True


ISKAYIT = deque(maxlen=40)   # her isin kutusu: baslama, bitis, tum adimlari
_REC = {"r": None, "n": 0}


def _isci_mi():
    return threading.get_ident() == mk.ISCI_TID[0]


def logla(m):
    LOG.append({"t": time.time(), "m": str(m)})
    r = _REC["r"]
    if r is not None and _isci_mi() and len(r["satirlar"]) < 300:
        r["satirlar"].append({"t": time.time(), "m": str(m)[:400]})


mk._cb = logla


def dept(k, durum, mesaj=""):
    DURUM[k] = {"durum": durum, "mesaj": str(mesaj)[:200], "zaman": time.time()}
    r = _REC["r"]
    if r is not None and _isci_mi() and mesaj and durum in ("tamam", "hata", "bekliyor"):
        r["sonuc"] = str(mesaj)[:200]


def pin():
    f = ROOT / "panel_pin.txt"
    if not f.exists():
        f.write_text(f"{secrets.randbelow(900000) + 100000}", encoding="utf-8")
    return f.read_text(encoding="utf-8").strip()


PIN = pin()


# ------------------------------------------------------------- isler
def _yt(zorunlu=True, interaktif=False):
    yt = mk.youtube(interaktif=interaktif)
    if not yt:
        if zorunlu:
            raise mk.Hata("Google hesabına bağlı değilsin. Panelde 1. adım olan \"Google'a bağlan\" düğmesine bas (tek seferlik). Eski videoların SEO düzeltmesi ve istatistik bunsuz çalışmaz.")
        return None
    mk.kontrol(yt)
    return yt


def j_istatistik():
    dept("arastirma", "calisiyor", "Videoların istatistikleri okunuyor")
    yt = _yt()
    a = mk.kanal_istatistik(yt, mk.load_state())
    logla("📊 " + mk.analiz_ozeti(a))
    dept("arastirma", "tamam", mk.analiz_ozeti(a))


def j_fikir():
    dept("yaratici", "calisiyor", "Fikir aranıyor")
    idea = mk.make_idea(mk.load_state(), mk.gemini_key())
    logla(f"💡 Fikir: {idea['theme']} ({idea['kind']}) | efektler: {', '.join(idea['effects'])}")
    logla(idea.get("music_status", ""))
    try:   # fikirle birlikte SEO paketi ve muzik onerisi de hazir olsun
        st = mk.load_state()
        pk = mk.paket_olustur(idea["theme"], idea["kind"], mk.varsayilan_sure(st), idea.get("scene", ""), mk.gemini_key(), st, ceviri=False)
        idea["seo"] = {k: pk[k] for k in ("titles", "description", "tags", "baslik_puan", "aciklama_puan", "kaynak")}
        idea["muzik"] = mk.muzik_onerisi(idea["kind"], idea["theme"])
        mk.IDEA.write_text(json.dumps(idea, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        logla("⚠️ SEO önizlemesi hazırlanamadı: " + str(e)[:100])
    mk.bildir(f"💡 Yeni fikir: {idea['theme']}\n\nGörsel istemi:\n{idea['image_prompt']}")
    dept("yaratici", "tamam", f"{idea['theme']}")
    return idea


def j_gorsel_gpu():
    dept("yaratici", "calisiyor", "Görsel üretiliyor (ekran kartı)")
    idea = mk.load_idea() or j_fikir()
    mk.GOR.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", idea["theme"].lower()).strip("_") or "gorsel"
    mk.gorsel_uret_gpu(idea["image_prompt"], mk.GOR / f"{slug}.png")
    logla("🖼️ Görsel hazır: " + slug + ".png")
    dept("yaratici", "tamam", "Görsel hazır")


def j_uret(kind="auto", tema="", klip_limit=None):
    _hazir_temizle()
    dept("uretim", "calisiyor", "Video hazırlanıyor")
    yt = _yt(False)
    st = mk.load_state()
    if yt:
        mk.kanal_ayarla(yt, st)
        mk.kanal_bolumleri(yt, st)
    girdiler = mk.clips()[:klip_limit] if klip_limit else mk.gorseller() + mk.clips()
    dest, meta = mk.yeni_video(kind, tema, mk.varsayilan_sure(st), klip_limit=klip_limit)
    mk.arsivle_klipler(girdiler, meta["slug"])
    mk.bildir(f"🎬 Video hazır: {meta['title']}\nBilgisayarda YouTube Studio'ya sürükle-bırak yap, gerisini program yapar.")
    SON_HAZIR.clear()
    SON_HAZIR.update({"baslik": meta["title"], "klasor": str(dest), "t": time.time()})
    try:
        (ROOT / "son_hazir.json").write_text(json.dumps(SON_HAZIR, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    mk.klasor_ac(dest)
    webbrowser.open(mk.studio_url(yt) if yt else "https://studio.youtube.com")
    dept("uretim", "tamam", meta["title"])
    logla("✅ VİDEO HAZIR. Klasör ve YouTube Studio açıldı: videoyu Studio sayfasına sürükle-bırak yap.")
    if not yt:
        logla("ℹ️ Google bağlı değil: başlık, açıklama ve etiketi panelde 'Başlık/açıklamayı kopyala' düğmesiyle alıp Studio'ya yapıştır.")
    return meta


def j_yayin_bekle():
    yt = _yt(False)
    if not yt:
        dept("yayin", "bekliyor", "Google bağlı değil: ayarları elle yapıştır")
        logla("ℹ️ Yükleme sonrası ayarlar (başlık, açıklama, zamanlama) otomatik girilemiyor, çünkü Google bağlı değil. "
              "Bu bir hata değil: videon hazır, bilgileri 'Başlık/açıklamayı kopyala' ile alabilirsin.")
        return
    dept("yayin", "calisiyor", "Yüklemeni bekliyor")
    logla("⏳ Videoyu YouTube Studio'ya yükle. Yüklediğinde başlık, açıklama ve ayarları ben girerim (4 saate kadar beklerim; beklerken başka şey yapabilirsin).")
    ok = mk.bekle_ve_uygula(yt, STOP, 6 * 3600)
    dept("yayin", "tamam" if ok else "bekliyor", "Ayarlar girildi, yayın zamanlandı" if ok else "Yükleme bulunamadı veya durduruldu")


def j_uret_yayin():
    j_uret()
    j_yayin_bekle()


def _hazir_temizle():
    SON_HAZIR.clear()
    try:
        (ROOT / "son_hazir.json").unlink()
    except OSError:
        pass


def j_oto_gun():
    """TAM OTOMATIK: klip havuzundan klipleri alir, klibe bakip konuyu bulur, videoyu yapar, SEO'yu hazirlar, yuklemeyi bekler."""
    _hazir_temizle()
    kl = mk.clips()
    if not kl:
        j_fikir()
        logla("🎞️ Klip havuzu boş. Yukarıdaki istemlerle yapay zekâ klipleri üret, havuza yükle; sonra tekrar bas. (Her gün için 2-3 klip yeter.)")
        mk.bildir("🎞️ Klip havuzu boş. Fikir hazır: istemleri kullanıp klip üret, panele yükle; gerisini program yapar.")
        dept("uretim", "bekliyor", "Klip havuzu boş")
        return
    n = min(len(kl), 3)
    dept("yaratici", "calisiyor", "Klibe bakılıyor")
    logla(f"🧠 Klibe bakıyorum: {kl[0].name}")
    tani = mk.klip_analiz(kl[0], mk.gemini_key())
    logla(f"💡 Konu: {tani['theme']} ({tani['kind']}), {n} klip kullanılacak.")
    dept("yaratici", "tamam", tani["theme"])
    j_uret(tani["kind"], tani["theme"], n)
    j_yayin_bekle()


def j_tum_gun():
    try:
        j_istatistik()
    except mk.Hata as e:
        logla("📊 İstatistik atlandı: " + str(e)[:120])
        dept("arastirma", "bekliyor", "Google bağlantısı yok")
    j_oto_gun()


PAKET_GIRDI = {}


def j_paket_hazirla():
    """Kullanicinin hazir videosu: karelere bak, konuyu bul, tum SEO paketini hazirla (video kopyalanmaz)."""
    g = dict(PAKET_GIRDI)
    if not g.get("ad"):
        raise mk.Hata("Önce videoyu seç.")
    dept("yayin", "calisiyor", "Video analiz ediliyor")
    key = mk.gemini_key()
    logla("🧠 Videoya bakıyorum…" if key else "ℹ️ Yapay zekâ anahtarı yok: akıllı şablonla hazırlıyorum (daha iyisi için Kurulum'dan anahtar ekle).")
    jpegler = [base64.b64decode(x.split(",", 1)[-1]) for x in g.get("kareler", [])][:6]
    dest, meta, pk = mk.hazir_video_paketi(mk.load_state(), key, g["ad"], g.get("sure", 60), jpegler, g.get("tema", ""))
    CACHE["paket"] = {"slug": meta["slug"], "theme": meta["theme"], "kind": meta["kind"], "video": meta["video"], "titles": pk["titles"],
                      "title": meta["title"], "description": pk["description"], "tags": pk["tags"], "kaynak": pk["kaynak"],
                      "baslik_puan": pk["baslik_puan"], "aciklama_puan": pk["aciklama_puan"], "dil": len(pk["localizations"]),
                      "muzik": mk.muzik_onerisi(meta["kind"], meta["theme"]), "t": time.time()}
    logla(f"✅ Paket hazır: {meta['title']} (başlık {pk['baslik_puan']}/100, açıklama {pk['aciklama_puan']}/100, {len(pk['tags'])} etiket, {pk['kaynak']})")
    dept("yayin", "tamam", "Paket hazır")


def j_opt_analiz(sadece_dil=False, yeni=False, dil_yok=False):
    dept("kanal", "calisiyor", "Videolara diller ekleniyor (metne dokunulmaz)" if sadece_dil else ("Yeni videolar inceleniyor" if yeni else "Eski videolar inceleniyor"))
    yt = _yt()
    st = mk.load_state()
    if sadece_dil and not mk.gemini_key():
        raise mk.Hata("Çeviri için yapay zekâ anahtarı gerekir. Kurulum'dan ücretsiz Gemini anahtarını ekle.")
    plan, bp = mk.optimize_plan(yt, st, mk.gemini_key(), int(st.get("ayar", {}).get("esik", 300)), sadece_dil=sadece_dil, yeni=yeni, dil_yok=dil_yok)
    CACHE["plan"], CACHE["mod"], CACHE["deneme"] = plan, ("dil" if sadece_dil else ("seo" if dil_yok else "tam")), None
    kanal = None
    if sadece_dil:
        try:
            kanal = mk.kanal_ceviri_plani(yt, mk.gemini_key(), st)
        except Exception as e:
            logla("ℹ️ Kanal açıklaması çevrilemedi: " + str(e)[:80])
    elif mk.gemini_key() and not yeni:
        try:
            kanal = mk.kanal_ai_plani([q["old"]["title"] for q in sorted(plan, key=lambda q: -q["views"])[:15]], mk.gemini_key(), None if dil_yok else st)
        except Exception as e:
            logla("ℹ️ Kanal açıklaması yapay zekâyla yazılamadı, mevcut hazır metin kullanılacak: " + str(e)[:80])
    else:
        logla(f"ℹ️ Yapay zekâ anahtarı yok: videolara ÇEVİRİ eklenemez (en az {mk.MIN_DIL} dil için Kurulum'dan anahtar ekle).")
    enyi = None if (sadece_dil or yeni) else max((q for q in plan if q["views"] > 0), key=lambda q: q["views"], default=None)
    if enyi:   # abone olmayanlara gosterilen tanitim videosu: en cok izlenen
        kanal = dict(kanal or {})
        kanal["unsubscribedTrailer"] = enyi["id"]
    CACHE["kanal_plan"] = kanal
    CACHE["ozet"] = mk.plan_ozeti(plan, kanal)
    CACHE["ist"] = st.get("istihbarat")
    mk.onizleme_yaz(plan, kanal, CACHE["ist"])
    o = CACHE["ozet"]
    logla(f"🛠️ {o['toplam']} video: {o['degisen']} yeniden yazılacak, {o['sadece_dil']} videoya sadece dil eklenecek, "
          f"{o['toplam'] - o['degisen'] - o['sadece_dil']} dokunulmayacak (izlenme yüksek {o['atla_izlenme']}, zaten iyi {o['atla_ayni']}, konu anlaşılamadı {o['atla_konu']}). "
          f"SEO ort. {o['puan_eski']} → {o['puan_yeni']}, video başına en az {o['dil_min']} dil"
          + (" + kanal ayarları" if kanal else "") + f". Yedek: {bp.name}. Önizleme açıldı.")
    mk.klasor_ac(mk.PREVIEW)
    dept("kanal", "tamam", f"{o['degisen']} video için öneri hazır, onay bekliyor")


GC_KIMLIK = "https://console.cloud.google.com/apis/credentials"



def j_muzik_ara():
    dept("kanal", "calisiyor", "Müzik atıfları araştırılıyor")
    if not mk.gemini_key():
        raise mk.Hata("Araştırma için Gemini anahtarı gerekir (Kurulum).")
    st = mk.load_state()
    if not (mk.ayar(st, "muzik_parcalar") or "").strip():
        raise mk.Hata("Önce 'Müzik parçaları' kutusuna parça adlarını yaz ve kaydet.")
    r = mk.muzik_arastir(mk.gemini_key(), st)
    logla(f"🎵 {sum(1 for x in r if x['durum']=='gerekli')} parçada atıf gerekli (eklenecek), {sum(1 for x in r if x['durum']=='gerekmez')} parçada gerekmiyor, "
          f"{sum(1 for x in r if x['durum']=='dogrulanamadi')} parça DOĞRULANAMADI (uydurulmadı, elle yapıştır).")
    dept("kanal", "tamam", "Müzik araştırması bitti")


def _kapak_yerel_eslestir(basliklar, gi):
    import difflib
    adaylar = [f for f in gi.iterdir() if f.suffix.lower() in mk.VID_EXT + (".jpg", ".jpeg", ".png", ".webp")] if gi.exists() else []
    out = {}
    for vid, t in basliklar.items():
        nt, en = mk.norm(t), (None, 0.0)
        for f in adaylar:
            ns = mk.norm(f.stem)
            sk = 1.0 if (ns and (ns in nt or nt in ns)) else difflib.SequenceMatcher(None, ns, nt).ratio()
            if sk > en[1]:
                en = (f, sk)
        if en[0] is not None and en[1] >= 0.6:
            out[vid] = en[0]
    return out


def j_kapak_kanal(kimler="yeni"):
    """Kanaldaki videolar icin kanca kapak HAZIRLAR (YouTube'a YUKLEMEZ). Kaynak: kapak_girdi'deki video/resim, dosya adi video basligiyla eslesir."""
    import kapak, datetime
    dept("yaratici", "calisiyor", "Kanal kapakları hazırlanıyor")
    yt = _yt()
    st = mk.load_state()
    plan, _bp = mk._plan_iskeleti(yt, st)
    kapakli = set(st.get("kapakli") or [])
    sec = []
    for q in plan:
        if kimler == "yeni":
            tazeydi = False
            try:
                tazeydi = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat((q.get("yayin") or "")[:19] + "+00:00")).days <= 30
            except Exception:
                pass
            if q["id"] in kapakli or not (tazeydi or q.get("gizlilik", "public") != "public"):
                continue
        sec.append(q)
    if not sec and kimler == "yeni":   # yeni video yoksa: en son 6 video (deneme/ilk kapaklar)
        sec = sorted([q for q in plan if q["id"] not in kapakli], key=lambda q: q.get("yayin") or "", reverse=True)[:6]
        if sec:
            logla("ℹ️ Ayarı yapılmamış yeni video yok: en son 6 videonun kapağını hazırlıyorum.")
    if not sec:
        raise mk.Hata("Kapak hazırlanacak video bulunamadı.")
    gi, ci = ROOT / "kapak_girdi", ROOT / "kapaklar"
    gi.mkdir(exist_ok=True)
    kapak._YZ.update(kapali=False)   # yeni is: kota yenilenmis olabilir, bir kez dene

    def _kfp(q):
        istem0 = ""
        try:
            pj0 = json.loads((ci / q["id"] / "prompts.json").read_text(encoding="utf-8"))
            istem0 = pj0["kavramlar"][min(int(pj0.get("secim", 0)), len(pj0["kavramlar"]) - 1)]["prompt"]
        except Exception:
            pass
        return mk.parmak(q["old"]["title"], istem0)
    hz0 = st.get("kapak_hazir") or {}
    if not mk.KAPSAM.get("zorla"):   # DEFTER: hazir ve degismemis kapaklar tekrar yapilmaz
        gec = []
        for q in sec:
            h0, e0 = hz0.get(q["id"]), mk.defter_e(st, "kapak", q["id"])
            if h0 and Path(h0["A"]).exists() and ((e0 and e0["h"] == _kfp(q)) or (not e0 and not kapak.hook_bozuk_mu(q["old"]["title"]))):
                gec.append(q)
        if gec:
            logla(f"📒 {len(gec)} videonun kapağı zaten hazır ve değişmemiş: tekrar yapılmadı (güç ve kota tasarrufu). Yeniden yapmak için 'Zorla yeniden yap'ı işaretle.")
            sec = [q for q in sec if q not in gec]
        if not sec:
            logla("✅ Yapılacak yeni kapak yok: seçili videoların kapakları zaten hazır.")
            dept("yaratici", "tamam", "Yapılacak yeni kapak yok")
            return
    esles = _kapak_yerel_eslestir({q["id"]: q["old"]["title"] for q in sec}, gi)
    eksik = [q for q in sec if q["id"] not in esles]
    if eksik:   # dosya koymana gerek yok: videonun YouTube'daki kendi karesi kaynak olur
        import urllib.request
        logla(f"ℹ️ {len(eksik)} videonun dosyası kapak_girdi'de yok: YouTube'daki kendi karesi kaynak alınıyor.")
        for q in eksik:
            for ad in ("maxresdefault", "sddefault", "hqdefault"):
                try:
                    hedef = gi / f"_yt_{q['id']}.jpg"
                    with urllib.request.urlopen(f"https://i.ytimg.com/vi/{q['id']}/{ad}.jpg", timeout=30) as r:
                        hedef.write_bytes(r.read())
                    esles[q["id"]] = hedef
                    break
                except Exception:
                    continue
    sec = [q for q in sec if q["id"] in esles]
    if not sec:
        mk.klasor_ac(gi)
        raise mk.Hata("Hiçbir video kaynakla eşleşmedi. Videolarını kapak_girdi klasörüne koy (klasörü açtım).")
    kanca = {}
    if mk.gemini_key():
        try:
            g = mk.gemini_json("For each cozy ambient YouTube video title give a short curiosity-driven thumbnail hook of 2-4 words in English, ALL CAPS-friendly, "
                               "true to the title (no false promises, no brand names, no emojis). Return ONLY JSON {\"items\":[{\"id\":\"..\",\"hook\":\"..\"}]}. Titles: "
                               + json.dumps([{"id": q["id"], "title": q["old"]["title"]} for q in sec], ensure_ascii=False), mk.gemini_key(), sicaklik=0.6)
            kanca = {x.get("id"): str(x.get("hook", ""))[:30] for x in g.get("items", []) if isinstance(x, dict)}
        except Exception as e:
            logla("ℹ️ Kanca metni yazılamadı, başlıktan türetildi: " + str(e)[:80])
    hazir = st.setdefault("kapak_hazir", {})
    ilerle_ad = "Kapaklar hazırlanıyor"
    mk.ilerle(ilerle_ad, len(sec))
    n = 0
    for i, q in enumerate(sec):
        mk.ilerle_sira(i)
        f = esles[q["id"]]
        try:
            sure_dk = 0
            if f.suffix.lower() in mk.VID_EXT:
                sn = mk.sure(f, True)
                sure_dk = sn / 60
                im = kapak.kare_sec(f, mk.FF, sure=sn)
            else:
                im = str(f)
            hook = kanca.get(q["id"]) or kapak.hook_uret(q["old"]["title"])
            rozet = mk.dur_label(sure_dk).upper() if sure_dk >= 5 else ""
            istem = None
            try:
                pj = json.loads((ci / q["id"] / "prompts.json").read_text(encoding="utf-8"))
                kv = pj["kavramlar"][min(int(pj.get("secim", 0)), len(pj["kavramlar"]) - 1)]
                istem, hook = kv["prompt"], (kv.get("hook") or hook)
            except Exception:
                pass
            kapak.uc_stil(im, hook, rozet, ci / q["id"], istem=istem, baslik=q["old"]["title"])
            hazir[q["id"]] = {"A": str(ci / q["id"] / "kucuk_resim.jpg"), "views": q["views"], "baslik": q["old"]["title"][:80]}
            mk.defter_yaz(st, "kapak", q["id"], _kfp(q))
            n += 1
            logla(f"🖼️ {q['old']['title'][:50]} → {hook}")
        except Exception as e:
            logla(f"  ! {q['old']['title'][:40]} atlandı: {str(e)[:100]}")
    mk.save_state(st)
    try:   # onizleme sayfasi
        from PIL import Image, ImageDraw
        kut = [Image.open(v["A"]).convert("RGB").resize((480, 270)) for v in hazir.values() if Path(v["A"]).exists()][:60]
        if kut:
            sat = (len(kut) + 2) // 3
            sh = Image.new("RGB", (1440, 270 * sat), (0, 0, 0))
            for i, k in enumerate(kut):
                sh.paste(k, ((i % 3) * 480, (i // 3) * 270))
            ci.mkdir(exist_ok=True)
            sh.save(ci / "ONIZLEME.jpg", quality=85)
    except Exception:
        pass
    logla(f"✅ {n} video için kapak hazır (YouTube'a yüklenmedi). Kapaklar klasöründe ONIZLEME.jpg'ye bak, beğendiysen “Hazır kapakları YouTube'a yükle”ye bas.")
    mk.klasor_ac(ci)
    dept("yaratici", "tamam", f"{n} kapak hazır")


def j_kapak_yukle():
    """Hazir kapaklari YouTube'a yukler. Eski kucuk resim ONCE kaydedilir (geri alinabilir). Izlenmesi yuksek videolara dokunulmaz."""
    from googleapiclient.http import MediaFileUpload
    import urllib.request
    dept("yaratici", "calisiyor", "Kapaklar YouTube'a yükleniyor")
    yt = _yt()
    st = mk.load_state()
    hazir, kapakli = st.get("kapak_hazir") or {}, st.setdefault("kapakli", [])
    esik = int(st.get("ayar", {}).get("esik", 300))
    import hashlib

    def _fh(yol):
        return hashlib.sha1(Path(yol).read_bytes()).hexdigest()[:12]
    zorla = bool(mk.KAPSAM.get("zorla"))
    kapsam = set(mk.KAPSAM.get("ids") or []) if mk.KAPSAM.get("mod") == "ids" else None
    adaylar = [(vid, v) for vid, v in hazir.items() if Path(v["A"]).exists() and (kapsam is None or vid in kapsam)]

    def _bekler(vid, v):   # DEFTER: yuklenmis ve kapagi degismemis olan tekrar yuklenmez; yenilenmisse tekrar yuklenir
        if zorla or vid not in kapakli:
            return True
        e = mk.defter_e(st, "yukle", vid)
        return bool(e and e.get("h") != _fh(v["A"]))
    bekl = [x for x in adaylar if _bekler(*x)]
    zaten = len(adaylar) - len(bekl)
    if zaten:
        logla(f"📒 {zaten} kapak zaten YouTube'da ve değişmemiş: tekrar yüklenmedi.")
    if not bekl:
        if zaten:
            logla("✅ Yüklenecek yeni ya da yenilenmiş kapak yok.")
            dept("yaratici", "tamam", "Yüklenecek yeni kapak yok")
            return
        raise mk.Hata("Yüklenecek hazır kapak yok. Önce “Kapakları hazırla”.")
    esik = mk.etkin_esik([v.get("views", 0) for v in hazir.values()], esik)
    atla = [x for x in bekl if x[1].get("views", 0) >= esik]
    bekl = [x for x in bekl if x[1].get("views", 0) < esik]
    if atla:
        logla(f"🛡️ {len(atla)} videonun izlenmesi yüksek ({esik}+): kapağı DEĞİŞTİRİLMEDİ (tıklanma oranını bozmamak için). İstersen Studio'dan elle dene.")
    ok, atlanan = 0, []
    mk.ilerle("Kapaklar yükleniyor", len(bekl))
    for i, (vid, v) in enumerate(bekl):
        mk.ilerle_sira(i)
        try:
            eski = Path(v["A"]).parent / "eski.jpg"
            if not eski.exists():
                for ad in ("maxresdefault", "hqdefault"):
                    try:
                        urllib.request.urlretrieve(f"https://i.ytimg.com/vi/{vid}/{ad}.jpg", str(eski))
                        break
                    except Exception:
                        continue
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(v["A"], mimetype="image/jpeg")).execute()
            if vid not in kapakli:
                kapakli.append(vid)
            mk.defter_yaz(st, "yukle", vid, _fh(v["A"]))
            ok += 1
            logla(f"⬆️ Yüklendi: {v.get('baslik', vid)[:55]}")
            mk.uyu(1.5)
        except Exception as e:
            m = str(e)
            logla(f"  ! {v.get('baslik', vid)[:40]} yüklenemedi: {m[:120]}")
            if ("forbidden" in m.lower() or "403" in m) and ok == 0 and not atlanan:
                logla("   → YouTube özel küçük resim için kanalın telefonla doğrulanmasını ister (Studio → Ayarlar → Kanal → Özellik uygunluğu).")
                break
            if "forbidden" in m.lower() or "403" in m:   # baska videolar yuklendiyse sorun kanal degil, bu video: atla, devam et
                atlanan.append(v.get("baslik", vid)[:40])
                logla("   → Bu videoya YouTube izin vermedi (kanal doğrulanmış; bu video özel/kısıtlı olabilir). Atlandı, devam ediliyor.")
    mk.save_state(st)
    if atlanan:
        logla(f"⚠️ {len(atlanan)} video atlandı: " + "; ".join(atlanan[:5]))
    logla(f"✅ {ok} kapak yüklendi.")
    dept("yaratici", "tamam", f"{ok} kapak yüklendi")


def j_kapak_geri():
    from googleapiclient.http import MediaFileUpload
    dept("yaratici", "calisiyor", "Kapaklar geri alınıyor")
    yt = _yt()
    st = mk.load_state()
    n = 0
    for vid in list(st.get("kapakli") or []):
        if mk.KAPSAM.get("mod") == "ids" and vid not in set(mk.KAPSAM.get("ids") or []):
            continue
        e = ROOT / "kapaklar" / vid / "eski.jpg"
        if e.exists():
            try:
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(e), mimetype="image/jpeg")).execute()
                st["kapakli"].remove(vid)
                (st.get("defter") or {}).pop("yukle:" + vid, None)
                n += 1
            except Exception as ex:
                logla(f"  ! {vid} geri alınamadı: {str(ex)[:100]}")
    mk.save_state(st)
    logla(f"↩️ {n} kapak eski hâline döndü.")
    dept("yaratici", "tamam", f"{n} kapak geri alındı")


def j_kapak_rapor():
    """Kanaldaki MEVCUT kucuk resimlere Gemini bakar (Claude'a gerek yok): puan, sorun, oneri. Hicbir sey degismez."""
    dept("yaratici", "calisiyor", "Küçük resimler inceleniyor")
    if not mk.gemini_key():
        raise mk.Hata("Bunun için ücretsiz Gemini anahtarı lazım (Kurulum bölümü).")
    st = mk.load_state()
    plan, _bp = mk._plan_iskeleti(_yt(), st)
    plan = plan[:120]
    rap = st.setdefault("kapak_rapor", {})
    mk.ilerle("Küçük resimler inceleniyor", len(plan))
    for i in range(0, len(plan), 6):
        mk.ilerle_sira(i)
        grup = plan[i:i + 6]
        jpg = mk._kucuk_resim_sayfasi(grup)
        if not jpg:
            logla(f"  ! {i + 1}-{i + len(grup)}. videoların küçük resmi indirilemedi, atlandı.")
            continue
        try:
            g = mk.gemini_json("You are a YouTube thumbnail expert for cozy ambient loop videos. The image is a numbered grid (number in the black corner box). "
                               "For EACH numbered thumbnail give: puan (1-10 click appeal), sorun (Turkish, max 12 words, the main weakness, or 'yok'), "
                               "oneri (Turkish, max 14 words, how to fix), yenile (true if puan<=6). Be honest and strict. "
                               'Return ONLY JSON {"items":[{"n":1,"puan":7,"sorun":"..","oneri":"..","yenile":false}]}.',
                               mk.gemini_key(), image=jpg, sicaklik=0.3)
            for x in g.get("items", []):
                n = int(x.get("n", 0))
                if 1 <= n <= len(grup):
                    q = grup[n - 1]
                    rap[q["id"]] = {"puan": x.get("puan"), "sorun": str(x.get("sorun", ""))[:120], "oneri": str(x.get("oneri", ""))[:140]}
                    logla(f"🖼️ {x.get('puan')}/10 · {q['old']['title'][:45]} · {str(x.get('sorun', ''))[:70]} → {str(x.get('oneri', ''))[:80]}")
        except Exception as e:
            logla(f"  ! Gemini bu grubu inceleyemedi: {str(e)[:100]}")
        mk.uyu(mk.GEMINI_ARA)
    mk.save_state(st)
    dusuk = sum(1 for v in rap.values() if (v.get("puan") or 10) <= 6)
    logla(f"✅ {len(rap)} küçük resim incelendi. {dusuk} tanesi zayıf (6 ve altı). Zayıflar için “Kapakları hazırla” düğmesini kullan.")
    dept("yaratici", "tamam", f"{len(rap)} kapak incelendi")


def j_kapak_uret():
    """kapak_girdi/ icindeki video veya resimlerden kanca kucuk resimleri uretir (kapaklar/ icine, 3 stil). Ucretsiz, yerel."""
    import kapak
    dept("yaratici", "calisiyor", "Kapaklar üretiliyor")
    gi, ci = ROOT / "kapak_girdi", ROOT / "kapaklar"
    gi.mkdir(exist_ok=True)
    dosyalar = sorted(f for f in gi.iterdir() if f.suffix.lower() in mk.VID_EXT + (".jpg", ".jpeg", ".png", ".webp"))
    if not dosyalar:
        mk.klasor_ac(gi)
        raise mk.Hata("kapak_girdi klasörü boş. Video veya resimlerini içine koy, tekrar bas (klasörü açtım).")
    kanca = {}
    if mk.gemini_key():
        try:
            g = mk.gemini_json("For each cozy ambient YouTube video file name give a short, curiosity-driven thumbnail hook of 2-4 words in English "
                               "(e.g. 'RAIN ON WINDOW'), no emojis, no brand names. Return ONLY JSON {\"items\":[{\"name\":\"<file name>\",\"hook\":\"...\"}]}. Files: "
                               + json.dumps([f.stem for f in dosyalar], ensure_ascii=False), mk.gemini_key(), sicaklik=0.6)
            kanca = {x.get("name"): str(x.get("hook", ""))[:30] for x in g.get("items", []) if isinstance(x, dict)}
        except Exception as e:
            logla("ℹ️ Kanca metni yapay zekâyla yazılamadı, dosya adından türetildi: " + str(e)[:80])
    n = 0
    for f in dosyalar:
        try:
            sure_dk = 0
            if f.suffix.lower() in mk.VID_EXT:
                sn = mk.sure(f, True)
                sure_dk = sn / 60
                im = kapak.kare_sec(f, mk.FF, sure=sn)
            else:
                im = str(f)
            hook = kanca.get(f.stem) or kapak.hook_uret(f.stem)
            rozet = mk.dur_label(sure_dk).upper() if sure_dk >= 5 else ""
            kapak.uc_stil(im, hook, rozet, ci / f.stem)
            n += 1
            logla(f"🖼️ {f.name} → {hook}")
        except Exception as e:
            logla(f"  ! {f.name} atlandı: {str(e)[:100]}")
    logla(f"✅ {n} video için 3'er kapak hazır: kapaklar klasörü. A = ana, B ve C = YouTube Studio'da “Test ve Karşılaştır” için.")
    mk.klasor_ac(ci)
    dept("yaratici", "tamam", f"{n} kapak hazır")


def j_google_yeni():
    """Baska Google HESABI/PROJESI: eski girisleri 'eski_girisler' klasorune alir (silmez) ve yeniden baglanir.
    Not: YouTube gunluk limiti Google Cloud PROJESINE (client_secret) bagli; sadece hesap degistirmek limiti degistirmez."""
    dept("kanal", "calisiyor", "Yeni Google girişi")
    eski = ROOT / "eski_girisler"
    eski.mkdir(exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    for f in ("token.json", "token_analitik.json", "token_yorum.json"):
        p = ROOT / f
        if p.exists():
            p.rename(eski / f"{ts}_{f}")
    logla("🔁 Eski girişler 'eski_girisler' klasörüne alındı (silinmedi). Yeni projenin client_secret*.json dosyası bu klasörde ya da İndirilenler'deyse en yenisi seçilir.")
    mk.KOTA["dolu"] = 0.0
    j_google_baglan()


def j_google_baglan():
    """Tek tusla: dosyayi bekler/bulur, turunu kontrol eder, giris penceresini acar, sonra kanali otomatik inceler."""
    dept("kanal", "calisiyor", "Google'a bağlanılıyor")
    if (ROOT / "token.json").exists():
        yt = _yt(False)
        if yt:
            logla("✅ Zaten Google'a bağlısın.")
            dept("kanal", "tamam", "Google bağlı")
            return
    if not mk.secret_var():
        webbrowser.open(GC_KIMLIK)
        logla("🔗 Google Cloud sayfası açıldı. 'OAuth 2.0 İstemci Kimlikleri' tablosunda 'enchanted' (Masaüstü) satırının sonundaki ⬇ simgesine bas, sonra 'JSON'u indir'e bas.")
        logla("⏳ Dosyayı ben bulurum, 10 dakika beklerim. Başka bir şey yapma.")
        for _ in range(300):
            if mk.secret_var():
                break
            mk.uyu(2)
        else:
            raise mk.Hata("JSON dosyası inmedi. İndirdikten sonra tekrar 'Google'a bağlan'a bas.")
        mk.uyu(2)
    tur = mk.secret_tur()
    if tur == "web":
        raise mk.Hata("İndirdiğin dosya 'Web uygulaması' türünde, program 'Masaüstü uygulaması' ister. Google Cloud'da Kimlik bilgileri > Oluştur > OAuth istemci kimliği > Uygulama türü: Masaüstü uygulaması seç, onun JSON'unu indir. Eski dosyayı İndirilenler'den sil.")
    if tur == "bilinmiyor":
        raise mk.Hata("İndirilen JSON dosyası okunamadı. Google Cloud'dan tekrar indir.")
    logla("🔑 Dosya tamam. Tarayıcıda Google girişi açılacak: hesabını seç.")
    logla("ℹ️ 'Google bu uygulamayı doğrulamadı' çıkarsa: Gelişmiş > devam et > İzin ver. 'Erişim engellendi' çıkarsa: Google Cloud > Kitle > Test kullanıcıları'na kendi e-postanı ekle.")
    _yt(interaktif=True)
    logla("✅ Google bağlandı. Ana menüden devam edebilirsin.")
    dept("kanal", "tamam", "Google bağlı")


def j_kanal_rapor():
    dept("kanal", "calisiyor", "Kanal raporu hazırlanıyor")
    yt = _yt()
    f, rap = mk.kanal_raporu_yaz(yt, mk.load_state())
    sag = rap["kanal_saglik"]
    eksik = [x["ad"] for x in sag if not x["tamam"]]
    logla(f"📤 Rapor hazır: {f.name} ({len(rap['videolar'])} video). Eksik kanal ayarı: {len(eksik)}.")
    logla(f"🖼️ Küçük resim sayfası: {rap.get('resim_sayfasi', 0)} (claude_kucuk_resimler klasörü).")
    logla("➡️ kanal_raporu.json + claude_kucuk_resimler içindeki TÜM resimleri Claude sohbetine yükle. Claude sana plan dosyası/dosyaları verecek; onları panelden yükle.")
    pass
    dept("kanal", "bekliyor", "Raporu Claude'a yükle, sonra planı geri yükle")


def rapor_metni():
    """'Kaydi kopyala' icin: surum, ayarlar, Gemini kullanimi (istek/token/hata), plan ozeti, son kayit satirlari."""
    st = mk.load_state()
    L = [f"SURUM {mk.SURUM}", f"is: {mk.ILERLEME.get('ad') or '-'} {mk.ILERLEME.get('biten')}/{mk.ILERLEME.get('toplam')}",
         f"ayar: {json.dumps(st.get('ayar', {}), ensure_ascii=False)[:400]}",
         f"aktif dil sayisi: {len(mk.aktif_diller(st))} | gemini anahtari: {'var' if mk.gemini_key() else 'YOK'}"]
    o = CACHE.get("ozet")
    if o:
        L.append("plan ozeti: " + json.dumps(o, ensure_ascii=False)[:700])
    L.append("GEMINI KULLANIMI (bu oturum):")
    top = 0
    for n, m in mk.GEM_STAT["model"].items():
        top += m["giris"] + m["cikis"]
        L.append(f"  {n}: {m['istek']} istek, {m['giris']} giris + {m['cikis']} cikis token, {m['hata']} hata ({m['k429']} limit/429)")
    L.append(f"  TOPLAM token: {top}")
    for e in mk.GEM_STAT["hatalar"]:
        L.append("  ! " + e)
    try:
        sat = (mk.ROOT / "gunluk.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-150:]
    except Exception:
        sat = []
    L.append("--- SON KAYIT SATIRLARI ---")
    return "\n".join(L + sat)


def j_plan_ice_aktar():
    dept("kanal", "calisiyor", "Claude planı okunuyor")
    yt = _yt()
    plan, bp, kanal = mk.plan_ice_aktar(yt, mk.load_state(), esik=int(mk.load_state().get("ayar", {}).get("esik", 300)))
    CACHE["plan"], CACHE["kanal_plan"] = plan, kanal
    if mk.gemini_key():   # SEO'yu Claude yazdi; ceviriyi Gemini yapar
        dept("kanal", "calisiyor", "Gemini dilleri ekliyor (SEO Claude'dan)")
        mk.ceviri_tamamla(plan, mk.gemini_key(), mk.load_state())
    else:
        logla("ℹ️ Gemini anahtarı yok: videolara dil çevirisi EKLENMEDİ (Kurulum'dan ücretsiz anahtar ekle, sonra 'Sadece dilleri ekle').")
    CACHE["ozet"] = mk.plan_ozeti(plan, kanal)
    mk.onizleme_yaz(plan, kanal)
    n = sum(1 for p in plan if p["new"])
    logla(f"🛠️ Claude planı hazır: {n} video" + (" + kanal ayarları" if kanal else "") + f". Yedek: {bp.name}. Önizleme açıldı, beğenirsen 'Onayla ve uygula'.")
    mk.klasor_ac(mk.PREVIEW)
    dept("kanal", "tamam", f"{n} video + kanal ayarı için plan hazır, onay bekliyor")


def _plan_calistir(mod):
    """Hazir plan dosyasini (claude_plani_*.json) plan_uygula.py ile guvenli uygular."""
    import plan_uygula as pu
    yt = _yt()
    plan = pu.bul_plan(None)
    if mod != "geri" and not plan.exists():
        raise mk.Hata("Plan dosyası yok: claude_plani_7.json dosyasını program klasörüne koy.")
    dept("kanal", "calisiyor", {"kuru": "Plan farkı hesaplanıyor", "uygula": "Plan kanala yazılıyor", "geri": "Plan geri alınıyor"}[mod])
    kr = pu.kanal_raporu_kontrol(yt) if mod == "uygula" else None
    r, kod = pu.calistir(yt, plan, mod, None, kr)
    for s in pu.kisa_ozet(r):
        logla(s)
    if r.get("kota"):
        raise mk.Hata("Google'in gunluk ucretsiz limiti doldu (YouTube). Türkiye saatiyle yarın sabah ~10-11'den sonra aynı düğmeye bas; kaldığı yerden devam eder.")
    if kod:
        raise mk.Hata("Planda sorunlu video var. Panelde 'Son rapor'a bak veya cikti/rapor.txt dosyasını aç.")
    dept("kanal", "tamam", {"kuru": "Fark gösterildi, hiçbir şey yazılmadı", "uygula": "Plan uygulandı", "geri": "Geri alındı"}[mod])


def j_plan_kuru():
    _plan_calistir("kuru")


def j_plan_uygula():
    _plan_calistir("uygula")


def j_plan_geri():
    _plan_calistir("geri")


def _plan_durumu():
    try:
        import plan_uygula as pu
        f = pu.bul_plan(None)
        n = 0
        if f.exists():
            try:
                n = len(json.loads(f.read_text(encoding="utf-8-sig")).get("videolar", []))
            except Exception:
                n = 0
        rp_ = pu.CIKTI / "rapor.txt"
        rapor = rp_.read_text(encoding="utf-8", errors="replace")[:3500] if rp_.exists() else ""
        return {"var": f.exists(), "ad": f.name, "sayi": n, "rapor": rapor}
    except Exception:
        return {"var": False, "ad": "", "sayi": 0, "rapor": ""}


def j_opt_seo():
    """SEO (baslik, aciklama, etiket) duzelt; DILLERE hic dokunma."""
    j_opt_analiz(False, False, True)


def j_kota_sifirla():
    mk.kota_temizle(mk.load_state())
    dept("kanal", "tamam", "Limit işareti kaldırıldı, tekrar deneyebilirsin")


def j_opt_dil():
    j_opt_analiz(True)


def j_opt_hizli():
    """Tek tikla: dilleri incele + EN AZ IZLENEN 1 videoyu dene. (Kalani sen onaylayinca uygulanir.)"""
    j_opt_analiz(True)
    if STOP.is_set() or not CACHE.get("plan"):
        return
    j_opt_deneme()


def j_opt_deneme():
    """Riske atmamak icin ONCE TEK BIR video: kontrol edip begenirsen kalanini uygularsin."""
    if not CACHE.get("plan"):
        raise mk.Hata("Önce incele düğmesine bas.")
    adaylar = [q for q in CACHE["plan"] if q["new"] or q.get("loc_only") or q.get("dil_ayar")]
    if not adaylar:
        raise mk.Hata("Uygulanacak video yok.")
    q = min(adaylar, key=lambda x: (x["views"], x["id"]))   # en az izlenen: en az riskli
    dept("kanal", "calisiyor", "Deneme videosu uygulanıyor")
    yt = _yt()
    n = mk.optimize_uygula(yt, CACHE["plan"], mk.load_state(), sadece={q["id"]})
    if n == 0:
        dept("kanal", "hata", "Deneme videosu güncellenemedi")
        if time.time() - mk.KOTA["dolu"] < 600:
            raise mk.Hata("Google/YouTube GÜNLÜK KOTASI doldu (video yazma). Hiçbir şey bozulmadı. Türkiye saatiyle yarın sabah ~10-11'den sonra aynı düğmeye tekrar bas; plan duruyor.")
        raise mk.Hata("YouTube deneme videosunu kabul etmedi. Kayıt'taki 'ayrıntı' satırlarını '📋 Kaydı kopyala' ile bana gönder.")
    baslik = (q["new"] or q["old"])["title"]
    CACHE["deneme"] = {"id": q["id"], "baslik": baslik}
    webbrowser.open(f"https://studio.youtube.com/video/{q['id']}/edit")
    logla(f"🧪 Deneme videosu güncellendi: {baslik}. YouTube Studio'da açıldı; başlığa, açıklamaya, etiketlere ve dillere bak. Beğendiysen '✅ Kalanını uygula'.")
    dept("kanal", "bekliyor", "Deneme videosunu kontrol et, sonra kalanını uygula")


def j_opt_uygula():
    if not CACHE.get("plan"):
        raise mk.Hata("Önce 'Eski videoları incele' düğmesine bas.")
    dept("kanal", "calisiyor", "Değişiklikler uygulanıyor")
    yt = _yt()
    st = mk.load_state()
    dn = (CACHE.get("deneme") or {}).get("id")
    zam = bool((st.get("ayar") or {}).get("zamanla"))
    n = mk.optimize_uygula(yt, CACHE["plan"], st, haric={dn} if dn else None, zamanla=zam)
    n_top = n + (1 if dn else 0)
    alan = mk.kanal_guncelle(yt, CACHE.get("kanal_plan"), mk.load_state())
    planli = sum(1 for q in CACHE["plan"] if q["new"] or q.get("loc_only"))
    if planli and n_top == 0:   # hicbir video yazilmadiysa "tamam" DEME, plan kalsin, tekrar denenebilsin
        dept("kanal", "hata", "Hiçbir video güncellenemedi")
        if time.time() - mk.KOTA["dolu"] < 600:
            raise mk.Hata("Google/YouTube GÜNLÜK KOTASI doldu. Hiçbir şey bozulmadı. Türkiye saatiyle yarın sabah ~10-11'den sonra 'Beğendim, kalanını uygula'ya tekrar bas; plan duruyor.")
        raise mk.Hata("YouTube hiçbir videoyu kabul etmedi. Kayıt'taki 'ayrıntı' satırlarını '📋 Kaydı kopyala' ile bana gönder. "
                      "Plan duruyor, 'Beğendim, uygula'ya tekrar basabilirsin.")
    CACHE["plan"], CACHE["kanal_plan"], CACHE["ozet"], CACHE["deneme"] = None, None, None, None
    try:
        (ROOT / "claude_plani.json").unlink()   # eski plan bir daha karismasin
    except OSError:
        pass
    st2 = mk.load_state()
    st2["opt_yapildi"] = True
    mk.save_state(st2)
    dept("kanal", "tamam", f"{n_top} video güncellendi" + (f", kanal ayarları: {len(alan)} alan" if alan else ""))
    mk.bildir(f"🛠️ {n_top} eski video güncellendi.")


def j_opt_geri():
    dept("kanal", "calisiyor", "Yedek geri yükleniyor")
    mk.geri_yukle(_yt())
    dept("kanal", "tamam", "Yedek geri yüklendi")


def j_opt_iptal():
    """Plani ve denemeyi atar; hicbir sey YouTube'a yazilmaz. Ekran 1. adima doner."""
    CACHE["plan"], CACHE["kanal_plan"], CACHE["ozet"], CACHE["deneme"] = None, None, None, None
    dept("kanal", "tamam", "Plan iptal edildi, baştan başlayabilirsin")


def j_opt_sifirla():
    """Bitti ekranindan yeni islem baslatmak icin (YouTube'a dokunmaz; Geri al icin yedek dosyasi durur)."""
    CACHE["plan"], CACHE["kanal_plan"], CACHE["ozet"], CACHE["deneme"] = None, None, None, None
    st = mk.load_state()
    st["opt_yapildi"] = False
    mk.save_state(st)
    dept("kanal", "tamam", "Yeni işlem için hazır")


def j_banner():
    dept("kanal", "calisiyor", "Banner ve logo hazırlanıyor")
    mk.gorsel_hazirla(_yt(False))
    mk.klasor_ac(mk.ROOT / "kanal_gorselleri")
    dept("kanal", "tamam", "Banner ve logo hazır")




def _yt_kare(vid, klasor):
    import urllib.request
    klasor.mkdir(parents=True, exist_ok=True)
    for ad in ("maxresdefault", "sddefault", "hqdefault"):
        try:
            hedef = klasor / "kare.jpg"
            with urllib.request.urlopen(f"https://i.ytimg.com/vi/{vid}/{ad}.jpg", timeout=30) as r:
                hedef.write_bytes(r.read())
            return hedef
        except Exception:
            continue
    return None


def j_kapak_prompt(zorla=False):
    """Secili videolar icin her biri icin TEK en iyi kapak promptu yazar; promptun basinda video baglantisi olur (resim cizmez). Flow/Gemini'ye yapistirilabilir."""
    from PIL import Image
    import kapak
    dept("yaratici", "calisiyor", "Kapak promptları yazılıyor")
    kapak._YZ.update(kapali=False)
    if not mk.gemini_key():
        raise mk.Hata("Önce Ayarlar'dan Gemini anahtarını ekle.")
    st = mk.load_state()
    plan, _bp = mk._plan_iskeleti(_yt(), st)
    if not plan:
        raise mk.Hata("Seçili video yok.")
    ci = ROOT / "kapaklar"
    mk.ilerle("Promptlar yazılıyor", len(plan))
    n, ust_uste = 0, 0
    for i, q in enumerate(plan):
        mk.ilerle_sira(i)
        if len(plan) > 1 and not zorla and (ci / q["id"] / "prompts.json").exists():   # kota harcama: zaten promptu olanı atla
            logla(f"↪ {q['old']['title'][:45]}: promptu zaten var, atlandı")
            continue
        kare = _yt_kare(q["id"], ci / q["id"])
        if not kare:
            logla(f"  ! {q['old']['title'][:40]}: kare alınamadı")
            continue
        kapak.SON_HATA[0] = ""
        k = kapak.kavram_uret(Image.open(kare), q["old"]["title"])
        for c in k:   # video baglantisi promptun basinda: yapay zeka hangi videonun kapagi oldugunu anlasin
            c["prompt"] = kapak.linkli(c["prompt"], q["id"], q["old"]["title"])
        if not k:
            logla(f"  ! {q['old']['title'][:40]}: prompt yazılamadı")
            if "429" in kapak.SON_HATA[0] or "quota" in kapak.SON_HATA[0].lower():
                raise mk.Hata("Gemini ücretsiz günlük kotan doldu (429). Yarın tekrar dene ya da Google AI Studio'da ücretli plana geç. Kalan videolar bekliyor, tekrar basınca kaldığı yerden devam eder.")
            ust_uste += 1
            if ust_uste >= 2:
                raise mk.Hata("Gemini üst üste yanıt vermedi. Biraz sonra tekrar dene (hazır olanlar korunur).")
            continue
        ust_uste = 0
        (ci / q["id"] / "prompts.json").write_text(json.dumps({"baslik": q["old"]["title"], "kavramlar": k, "secim": 0}, ensure_ascii=False, indent=1), encoding="utf-8")
        n += 1
        logla(f"✍️ {q['old']['title'][:50]}: kapak promptu hazır (video bağlantısıyla)")
    dept("yaratici", "tamam", f"{n} video için prompt hazır")
    logla(f"✅ {n} video için promptlar hazır. Kapak Atölyesi'nden kopyalayıp Flow'a yapıştırabilir ya da 'Gemini çizsin' diyebilirsin.")


def j_kapak_bitir():
    """Flow/baska yerde yaptigin resmi (kapaklar/<id>/flow.jpg) alir, zarif basligi ekler: A/B/C hazir olur. Yapay zeka kullanmaz (bedava, aninda)."""
    import kapak
    dept("yaratici", "calisiyor", "Kapaklar bitiriliyor")
    st = mk.load_state()
    plan, _bp = mk._plan_iskeleti(_yt(), st)
    ci = ROOT / "kapaklar"
    hazir = st.setdefault("kapak_hazir", {})
    n = 0
    for q in plan:
        f = ci / q["id"] / "flow.jpg"
        if not f.exists():
            continue
        hook = kapak.hook_uret(q["old"]["title"])
        try:
            pj = json.loads((ci / q["id"] / "prompts.json").read_text(encoding="utf-8"))
            hook = pj["kavramlar"][min(int(pj.get("secim", 0)), len(pj["kavramlar"]) - 1)].get("hook") or hook
        except Exception:
            pass
        kapak.kanca(str(f), hook, "", ci / q["id"] / "kucuk_resim.jpg", "A", isle=False)
        kapak.kanca(str(f), hook, "", ci / q["id"] / "kucuk_resim_B.jpg", "B", isle=False)
        kapak.kanca(str(f), "", "", ci / q["id"] / "kucuk_resim_C.jpg", "C", isle=False)
        hazir[q["id"]] = {"A": str(ci / q["id"] / "kucuk_resim.jpg"), "views": q["views"], "baslik": q["old"]["title"][:80]}
        n += 1
        logla(f"🖼️ {q['old']['title'][:50]} → {hook}")
    mk.save_state(st)
    if not n:
        raise mk.Hata("Seçili videolarda yüklenmiş resim yok. Önce Atölye'den kendi resmini ekle.")
    dept("yaratici", "tamam", f"{n} kapak bitti")
    logla(f"✅ {n} kapak hazır (YouTube'a yüklenmedi).")


def j_dil_arastir():
    """Dil secimi: kanalin gercek izleyici ulkeleri (izin varsa) + 2026 RPM arastirmasi -> para skoruna gore ceviri dilleri."""
    import dil_motor
    dept("kanal", "calisiyor", "Dil araştırması")
    st = mk.load_state()
    d, neden = dil_motor.ulke_dagilimi()
    if d:
        st["ulke_dagilimi"] = {"t": time.time(), "d": d}
        mk.save_state(st)
        logla("📈 Kanalının GERÇEK izleyici ülkeleri (son 90 gün): " + ", ".join(f"{c} %{round(100 * pv)}" for c, pv in list(d.items())[:6]))
    else:
        logla(f"ℹ️ {neden}. Araştırma önceliği kullanılıyor.")
    r = dil_motor.rapor(mk.load_state(), mk.ALL_LANGS)
    logla("🌍 Çeviri dilleri (para skoruna göre): " + ", ".join(x["ad"] for x in r["diller"] if x["secili"]))
    dept("kanal", "tamam", "Dil araştırması bitti")


def j_analitik_baglan():
    import dil_motor
    try:
        dil_motor.analitik_baglan(logla)
    except Exception as e:
        raise mk.Hata("Analitik izni alınamadı: " + str(e)[:160])
    logla("✅ Analitik izni alındı (sadece okuma). Şimdi '🌍 Dilleri araştır' düğmesine bas.")


def j_playlist_duzenle():
    """Videolari konularina gore oynatma listelerine koyar (Christmas, Rain, Fireplace...). Var olani silmez/bozmaz."""
    import playlist
    dept("kanal", "calisiyor", "Oynatma listeleri")
    yt = _yt()
    st = mk.load_state()
    plan, _bp = mk._plan_iskeleti(yt, st)
    vids = [{"id": q["id"], "baslik": q["old"]["title"], "aciklama": q["old"].get("description", "")} for q in plan]
    if not vids:
        raise mk.Hata("Seçili video yok.")
    mk.ilerle("Listeler düzenleniyor", max(1, len(vids) * 2), 2)
    e, a, at, kota = playlist.duzenle(yt, vids, st, logla, mk.ilerle_sira)
    mk.save_state(st)
    if kota:
        mk.KOTA["dolu"] = time.time()
    dept("kanal", "tamam", f"{e} video listelere eklendi")
    logla(f"✅ {e} video listelere eklendi, {a} yeni liste açıldı, {at} zaten listedeydi.")


def j_tam_opt():
    """TAM OPTIMIZASYON: SEO + akilli dil cevirileri + kanal ayarlari (incele -> uygula; yedekli) + oynatma listeleri."""
    j_opt_analiz()
    if CACHE.get("plan"):
        j_opt_uygula()
    j_playlist_duzenle()

def j_kanal_tek():
    """TEK DUGME: sadece KANAL ayarlari (videolara dokunmaz). Yedekli; 'Kanalı geri al' ile donulur."""
    dept("kanal", "calisiyor", "Kanal ayarı (tek düğme)")
    r = mk.kanal_tek(_yt(), mk.load_state(), mk.gemini_key())
    dept("kanal", "tamam", f"Kanal ayarı bitti: {r['dil']} dilde")
    mk.bildir(f"🛠️ Kanal ayarı yapıldı ({r['dil']} dil).")


def j_kanal_geri():
    dept("kanal", "calisiyor", "Kanal ayarı geri alınıyor")
    mk.kanal_geri_al(_yt())
    dept("kanal", "tamam", "Kanal ayarı geri alındı")


def _video_yaz(sadece_dil=False):
    """Tek/secili video(lar) icin SEO (+diller) incele+uygula TEK adimda. Kanal ayarina DOKUNMAZ. Yedek alinir (video basina Geri al)."""
    ids = [str(i) for i in (mk.KAPSAM.get("ids") or [])]
    if not ids:
        raise mk.Hata("Önce video seç (satırdaki düğmeyi kullan).")
    if not mk.gemini_key():
        raise mk.Hata("Yapay zekâ anahtarı gerekir (Ayarlar).")
    dept("kanal", "calisiyor", "Seçili video güncelleniyor")
    yt = _yt()
    st = mk.load_state()
    if not sadece_dil:
        for i in ids:
            mk.kilit.ac(i)   # satırdaki düğmeye bilerek basıldı = kilit bu video için açılır
    try:
        plan, _bp = mk.optimize_plan(yt, st, mk.gemini_key(), 10 ** 9, sadece_dil=sadece_dil)
        n = mk.optimize_uygula(yt, plan, mk.load_state(), sadece=set(ids))
    finally:
        for i in ids:   # yazılamadıysa eski kilit geri gelsin
            if mk.kilit.durum(i) == "acik":
                mk.kilit.isle_kaydet(i, "eski_kilit")
    dept("kanal", "tamam", f"{n} video güncellendi")
    logla(f"✅ {n} video güncellendi. İstersen satırdaki '↩️ Geri al' ile eskisine dönebilirsin.")


def j_video_seo():
    _video_yaz(False)


def j_video_dil():
    _video_yaz(True)


def j_video_geri():
    """Satirdaki video(lar)in SON yazma yedegini geri yukler (baslik/aciklama/etiket/diller)."""
    ids = [str(i) for i in (mk.KAPSAM.get("ids") or [])]
    if not ids:
        raise mk.Hata("Önce video seç.")
    dept("kanal", "calisiyor", "Video geri alınıyor")
    yt = _yt()
    n = 0
    for vid in ids:
        fs = [f for f in sorted(mk.BACKUP.glob("yazma_*.json")) if f.stem.endswith("_" + vid)] if mk.BACKUP.exists() else []
        try:
            k = mk.geri_al_cli(yt, vid)
        except mk.Hata as e:
            logla(f"ℹ️ {vid}: {e}")
            continue
        if k and fs:
            fs[-1].rename(fs[-1].with_suffix(".geri_alindi"))
            n += 1
    dept("kanal", "tamam", f"{n} video geri alındı")


def _vitrin_ozet(plan):
    return {"yeni": sum(1 for l in plan["listeler"] if l["yeni"]), "mevcut": sum(1 for l in plan["listeler"] if not l["yeni"] and not l["sor"]),
            "sor": [{"id": l["id"], "baslik": l["baslik"]} for l in plan["listeler"] if l["sor"]],
            "tasi": sum(l["tasi"] + l["ekle"] for l in plan["listeler"]), "aciklama": len(plan["aciklamalar"]),
            "kota": plan["kota"]["birim"], "analitik": plan.get("analitik", False), "uyari": plan["uyarilar"][:3]}


def j_vitrin_incele():
    """HICBIR SEY YAZMAZ: liste/sira/aciklama planini cikarir, onizleme sayfasini acar."""
    import vitrin
    import dil_motor
    dept("kanal", "calisiyor", "Vitrin inceleniyor (yazmaz)")
    yt, st = _yt(), mk.load_state()
    ya = dil_motor.analitik_servis()
    if ya is None:
        logla("⚠️ Analytics bağlı değil: skor sadece izlenme sayısına göre (düşük kalite). 'Kanalı Düzelt → izleyici ülkelerimi kullan (izin ver)' ile bağla.")
    logla("📥 Videolar okunuyor…")
    plan = vitrin.incele(yt, ya, st, mk.kanal_videolari(yt), logla, lambda i: mk.kilit.kilitli_mi(i))
    CACHE["vitrin_plan"], CACHE["vitrin_izin"] = plan, []
    CACHE["vitrin_ozet"] = _vitrin_ozet(plan)
    f = ROOT / "vitrin_onizleme.html"
    f.write_text(vitrin.onizleme_html(plan), encoding="utf-8")
    o = CACHE["vitrin_ozet"]
    logla(f"🔎 Plan: {o['yeni']} yeni liste, {o['mevcut']} güncellenecek liste, {o['tasi']} ekleme/taşıma, {o['aciklama']} açıklamaya 'Watch next', tahmini kota {o['kota']} birim.")
    for l in plan["listeler"]:
        logla(f"   • {l['baslik']}: " + ("ELLE YAPILMIŞ, izin bekliyor" if l["sor"] else ("yeni" if l["yeni"] else "güncelle")) + f" ({len(l['hedef'])} video)")
    for a in plan["atlanan"]:
        logla(f"   • {a['baslik']}: yalnız {a['video']} video, açılmayacak (en az 3)")
    for u in plan["uyarilar"]:
        logla("⚠️ " + u)
    mk.klasor_ac(f)
    dept("kanal", "tamam", "Vitrin planı hazır — YouTube'a henüz YAZILMADI")


def j_vitrin_uygula():
    import vitrin
    plan = CACHE.get("vitrin_plan")
    if not plan:
        raise mk.Hata("Önce '🔎 Vitrini incele' çalıştır (YouTube'a yazmadan planı gösterir).")
    dept("kanal", "calisiyor", "Vitrin YouTube'a yazılıyor")
    yt, st = _yt(), mk.load_state()
    r = vitrin.uygula(yt, plan, st, mk.save_state, CACHE.get("vitrin_izin") or [], logla, mk.ilerle, mk.ilerle_sira, str(int(mk.kota_sifirlanma(time.time()))))
    mk.ilerle_temizle()
    for d in r["dogrulama"]:
        logla(("✅ " if d["ok"] else "❌ ") + f"Sıralama kontrolü: {d['liste']} {d['not']}")
    if r["kuyruk"]:
        _kuyruk_isaretle()
        mk.KOTA["dolu"] = time.time()
        dept("kanal", "tamam", f"Kota doldu: {r['yapilan']} iş yapıldı, {r['kalan']} iş kuyrukta (yarın devam)")
    else:
        CACHE["vitrin_plan"] = None
        dept("kanal", "tamam", f"Vitrin yazıldı ({r['yapilan']} işlem). Yedek: {r['yedek']}")
    CACHE["vitrin_ozet"] = None if not r["kuyruk"] else CACHE.get("vitrin_ozet")


def j_vitrin_geri():
    import vitrin
    dept("kanal", "calisiyor", "Vitrin geri alınıyor")
    try:
        n, _ = vitrin.geri_al(_yt(), logla)
    except RuntimeError as e:
        raise mk.Hata(str(e))
    CACHE["vitrin_plan"] = CACHE["vitrin_ozet"] = None
    dept("kanal", "tamam", f"Vitrin geri alındı ({n} parça)")


def j_vitrin_elle():
    import vitrin
    plan = CACHE.get("vitrin_plan")
    if not plan:
        raise mk.Hata("Önce '🔎 Vitrini incele' çalıştır; rapor o plana göre hazırlanır.")
    f = ROOT / "elle_yapilacaklar.html"
    f.write_text(vitrin.elle_html(plan), encoding="utf-8")
    mk.klasor_ac(f)
    dept("kanal", "tamam", "Elle yapılacaklar sayfası açıldı (kutuları işaretleyebilirsin)")


def _vitrin_veri(yt):
    import dil_motor
    import vitrin
    V_, uyar, _an = vitrin.veri_hazirla(dil_motor.analitik_servis(), mk.kanal_videolari(yt), lambda i: mk.kilit.kilitli_mi(i))
    for u in uyar:
        logla("⚠️ " + u)
    return V_


def _kota_gunu():
    return str(int(mk.kota_sifirlanma(time.time())))


# ---- Kanal ayari: analiz / uygula
def j_kanal_incele():
    dept("kanal", "calisiyor", "Kanal ayarı inceleniyor (yazmaz)")
    h = mk.kanal_incele(_yt(), mk.load_state(), mk.gemini_key())
    CACHE["kanal_hazir"] = h
    p = h["plan"]
    logla(f"🔎 Plan: açıklama {len(p['description'])} karakter, {len(h['diller'])} dilde çeviri.")
    logla("📝 Açıklama başı: " + p["description"][:150])
    logla("🌍 Diller: " + ", ".join(h["diller"]))
    dept("kanal", "tamam", f"Kanal planı hazır ({len(h['diller'])} dil) — YouTube'a henüz YAZILMADI")


def j_kanal_uygula():
    h = CACHE.get("kanal_hazir")
    if not h:
        raise mk.Hata("Önce '① Analiz et' çalıştır (YouTube'a yazmadan planı hazırlar).")
    dept("kanal", "calisiyor", "Kanal ayarı YouTube'a yazılıyor")
    r = mk.kanal_uygula(_yt(), mk.load_state(), h)
    CACHE["kanal_hazir"] = None
    dept("kanal", "tamam", f"Kanal ayarı yazıldı: {r['dil']} dilde çeviri. Yedek: {r['yedek']}")


# ---- Oynatma listesi optimizasyonu: analiz / uygula / geri al
def j_liste_incele():
    import liste_opt
    dept("kanal", "calisiyor", "Liste optimizasyonu inceleniyor (yazmaz)")
    yt, st = _yt(), mk.load_state()
    p = liste_opt.incele(yt, st, _vitrin_veri(yt), logla)
    CACHE["liste_plan"], CACHE["liste_izin"] = p, []
    if not p["listeler"]:
        logla("ℹ️ Programın kendi oynatma listesi yok. Önce 🏆 Vitrin ile listeleri aç.")
    sil = sum(len(l["sil"]) for l in p["listeler"])
    ekle = sum(len(l["ekle"]) for l in p["listeler"])
    dept("kanal", "tamam", f"Liste planı hazır: {sil} video çıkarılacak, {ekle} eklenecek (kota ~{p['kota']['birim']}) — henüz YAZILMADI")


def j_liste_uygula():
    import liste_opt
    p = CACHE.get("liste_plan")
    if not p:
        raise mk.Hata("Önce '① Analiz et' çalıştır.")
    dept("kanal", "calisiyor", "Listeler optimize ediliyor")
    r = liste_opt.uygula(_yt(), p, mk.load_state(), mk.save_state, CACHE.get("liste_izin") or [], logla, mk.ilerle, mk.ilerle_sira, _kota_gunu())
    mk.ilerle_temizle()
    for d in r["dogrulama"]:
        logla(("✅ " if d["ok"] else "❌ ") + f"Kontrol: {d['liste']} → {d['not']}")
    if r["kuyruk"]:
        _kuyruk_isaretle()
        mk.KOTA["dolu"] = time.time()
        dept("kanal", "tamam", f"Kota doldu: {r['yapilan']} iş yapıldı, {r['kalan']} kuyrukta (yarın devam)")
    else:
        CACHE["liste_plan"] = None
        dept("kanal", "tamam", f"Listeler optimize edildi ({r['yapilan']} işlem). Yedek: {r['yedek']}")


def j_liste_geri():
    import liste_opt
    dept("kanal", "calisiyor", "Liste değişiklikleri geri alınıyor")
    try:
        n = liste_opt.geri_al(_yt(), mk.load_state(), mk.save_state, logla)
    except RuntimeError as e:
        raise mk.Hata(str(e))
    CACHE["liste_plan"] = None
    dept("kanal", "tamam", f"Geri alındı ({n} işlem)")


# ---- Yorumlar: analiz / uygula / geri al
def _yorum_servis():
    import yorum
    s = yorum.servis()
    if not s:
        raise mk.Hata("Yorum izni yok. '🔑 Yorum izni ver' düğmesine bas (tek seferlik), sonra tekrar dene.")
    return s


def j_yorum_baglan():
    import yorum
    dept("kanal", "calisiyor", "Yorum izni isteniyor")
    try:
        yorum.baglan(logla)
    except RuntimeError as e:
        raise mk.Hata(str(e))
    dept("kanal", "tamam", "Yorum izni verildi")


def j_yorum_incele():
    import yorum
    dept("kanal", "calisiyor", "Yorumlar inceleniyor (yazmaz)")
    yt, st = _yt(), mk.load_state()
    secili = list(mk.KAPSAM.get("ids") or []) if mk.KAPSAM.get("mod") == "ids" else None
    pidmap = st.get("vitrin_listeler") or {}
    if not pidmap:
        logla("ℹ️ Oynatma listesi yok: yorumlarda sadece video bağlantısı olur. Liste bağlantısı için önce 🏆 Vitrin'i uygula.")
    if not yorum.servis():
        logla("ℹ️ Yorum izni henüz yok: yazarken '🔑 Yorum izni ver' gerekecek.")
    p = yorum.incele(yorum.servis() or yt, _vitrin_veri(yt), pidmap, st, secili, logla)
    CACHE["yorum_plan"] = p
    dept("kanal", "tamam", f"{len(p['yorumlar'])} yorum hazır, {len(p['atlanan'])} atlandı (kota ~{p['kota']['birim']}) — henüz YAZILMADI")


def j_yorum_uygula():
    import yorum
    p = CACHE.get("yorum_plan")
    if not p:
        raise mk.Hata("Önce '① Analiz et' çalıştır.")
    ytk = _yorum_servis()
    dept("kanal", "calisiyor", "Yorumlar yazılıyor")
    try:
        r = yorum.uygula(ytk, p, mk.load_state(), mk.save_state, logla, mk.ilerle, mk.ilerle_sira, _kota_gunu())
    except RuntimeError as e:
        raise mk.Hata(str(e))
    mk.ilerle_temizle()
    for b in r["baglantilar"]:
        logla(f"📌 Sabitlemek için tıkla ({b['baslik'][:40]}): {b['sabitle']}")
    if r["kuyruk"]:
        _kuyruk_isaretle()
        dept("kanal", "tamam", f"{r['yazilan']} yorum yazıldı, kalanlar kuyrukta (yarın devam)")
    else:
        CACHE["yorum_plan"] = None
        dept("kanal", "tamam", f"{r['yazilan']} yorum yazıldı. Sabitlemek için kayıttaki bağlantılara tıkla (API sabitleyemez).")


def j_yorum_geri():
    import yorum
    dept("kanal", "calisiyor", "Yorumlar siliniyor")
    try:
        n = yorum.geri_al(_yorum_servis(), mk.load_state(), mk.save_state, logla)
    except RuntimeError as e:
        raise mk.Hata(str(e))
    CACHE["yorum_plan"] = None
    dept("kanal", "tamam", f"{n} yorum silindi")


# ---- Marka: her videoya Enchanted Loops etiketi + kanal baglantili satir (analiz / uygula / geri al)
def j_marka_incele():
    import marka
    import vitrin
    dept("kanal", "calisiyor", "Marka inceleniyor (yazmaz)")
    yt = _yt()
    vs = [vitrin.video_ozetle(x, lambda i: mk.kilit.kilitli_mi(i)) for x in mk.kanal_videolari(yt)]
    plan = marka.plan_kur([v for v in vs if v["herkese_acik"]])
    CACHE["marka_plan"], CACHE["marka_izin"] = plan, []
    kil = sum(1 for e in plan["videolar"] if e["kilitli"])
    for e in plan["videolar"][:8]:
        logla(f"   • {e['baslik'][:50]}: +{len(e['eklenen_etiket'])} etiket" + (", açıklama sonuna marka satırı" if e["blok"] else "") + (f", {len(e['atilan_etiket'])} sondaki etiket atılacak" if e["atilan_etiket"] else "") + (" 🔒" if e["kilitli"] else ""))
    if len(plan["videolar"]) > 8:
        logla(f"   … ve {len(plan['videolar']) - 8} video daha")
    dept("kanal", "tamam", f"{len(plan['videolar'])} videoya marka eklenecek ({kil} kilitli), {plan['zaten_tamam']} zaten tamam, kota ~{plan['kota']['birim']} — henüz YAZILMADI")


def j_marka_uygula():
    import marka
    plan = CACHE.get("marka_plan")
    if not plan:
        raise mk.Hata("Önce '① Analiz et' çalıştır.")
    dept("kanal", "calisiyor", "Marka YouTube'a yazılıyor")
    r = marka.uygula(_yt(), plan, mk.load_state(), mk.save_state, "kilitli_atla" in (CACHE.get("marka_izin") or []), logla, mk.ilerle, mk.ilerle_sira, _kota_gunu())
    mk.ilerle_temizle()
    logla(f"{'✅' if not r['dogrulama']['fark'] else '❌'} Kontrol: {r['dogrulama']['ok']} video doğru yazılmış, {r['dogrulama']['fark']} farklı.")
    if r["kuyruk"]:
        _kuyruk_isaretle()
        mk.KOTA["dolu"] = time.time()
        dept("kanal", "tamam", f"Kota doldu: {r['yapilan']} video yapıldı, {r['kalan']} kuyrukta (yarın devam)")
    else:
        CACHE["marka_plan"] = None
        dept("kanal", "tamam", f"Marka {r['yapilan']} videoya eklendi. Yedek: {r['yedek']}")


def j_marka_geri():
    import marka
    dept("kanal", "calisiyor", "Marka geri alınıyor")
    try:
        n = marka.geri_al(_yt(), logla)
    except RuntimeError as e:
        raise mk.Hata(str(e))
    CACHE["marka_plan"] = None
    dept("kanal", "tamam", f"Marka {n} videodan geri alındı")


# ---- Muzik atif denetimi: analiz / uygula / geri al
def j_atif_incele():
    import atif
    import vitrin
    dept("kanal", "calisiyor", "Müzik atıfları inceleniyor (yazmaz)")
    st = mk.load_state()
    metin = mk.ayar(st, "muzik_parcalar") or ""
    if not metin.strip():
        raise mk.Hata("Önce 'Videolarda kullandığın müzikler' kutusuna parçaları yaz ve Kaydet.")
    if mk.gemini_key():
        logla("🔎 Parçaların lisansı resmi kaynaklardan araştırılıyor (araştırılanlar tekrar sorulmaz)…")
        mk.muzik_arastir(mk.gemini_key(), st)
        st = mk.load_state()
    else:
        logla("ℹ️ Gemini anahtarı yok: sadece daha önce araştırılmış parçalar kullanılır.")
    yt = _yt()
    vs = [vitrin.video_ozetle(x, lambda i: mk.kilit.kilitli_mi(i)) for x in mk.kanal_videolari(yt)]
    plan = atif.plan_kur([v for v in vs if v["herkese_acik"]], metin, st.get("muzik_cache") or {}, mk.norm)
    CACHE["atif_plan"] = plan
    for e in plan["videolar"][:8]:
        logla(f"   • {e['baslik'][:50]}: +{len(e['eksik'])} atıf satırı ({'; '.join(e['parcalar'])[:60]})" + (" 🔒" if e["kilitli"] else ""))
    if len(plan["videolar"]) > 8:
        logla(f"   … ve {len(plan['videolar']) - 8} video daha")
    for p_ in plan["dogrulanamadi"]:
        logla(f"⚠️ DOĞRULANAMADI: {p_} → otomatik atıf EKLENMEZ (resmi kaynak bulunamadı). Atıf metnini Studio'dan/kütüphane sayfasından kendin yapıştır.")
    for p_ in plan["arastirilmadi"]:
        logla(f"ℹ️ Araştırılmadı: {p_} (Gemini anahtarı gerekir).")
    if plan["riskli"]:
        logla(f"ℹ️ {len(plan['riskli'])} videoda hangi müziğin kullanıldığı kayıtlı DEĞİL (kutuya satır eklersen kontrol edilir).")
    logla("ℹ️ Not: YouTube'un telif (Content ID) iddialarını program OKUYAMAZ; onları Studio → Telif hakkı sayfasından sen kontrol et.")
    dept("kanal", "tamam", f"{len(plan['videolar'])} videoda atıf eksik ({len(plan['dogrulanamadi'])} parça doğrulanamadı) — henüz YAZILMADI")


def j_atif_uygula():
    import atif
    plan = CACHE.get("atif_plan")
    if not plan:
        raise mk.Hata("Önce '① Analiz et' çalıştır.")
    dept("kanal", "calisiyor", "Atıflar YouTube'a yazılıyor")
    st = mk.load_state()
    r = atif.uygula(_yt(), plan, st, mk.save_state, mk.ayar(st, "muzik_parcalar") or "", st.get("muzik_cache") or {}, mk.norm, logla, mk.ilerle, mk.ilerle_sira, _kota_gunu())
    mk.ilerle_temizle()
    logla(f"{'✅' if not r['dogrulama']['fark'] else '❌'} Kontrol: {r['dogrulama']['ok']} video doğru, {r['dogrulama']['fark']} farklı.")
    if r["kuyruk"]:
        _kuyruk_isaretle()
        mk.KOTA["dolu"] = time.time()
        dept("kanal", "tamam", f"Kota doldu: {r['yapilan']} video yapıldı, {r['kalan']} kuyrukta (yarın devam)")
    else:
        CACHE["atif_plan"] = None
        dept("kanal", "tamam", f"Atıf {r['yapilan']} videoya eklendi. Yedek: {r['yedek']}")


def j_atif_geri():
    import atif
    dept("kanal", "calisiyor", "Atıflar geri alınıyor")
    try:
        n = atif.geri_al(_yt(), logla)
    except RuntimeError as e:
        raise mk.Hata(str(e))
    CACHE["atif_plan"] = None
    dept("kanal", "tamam", f"Atıf {n} videodan geri alındı")


BEKLENEN_KANAL = "UCVPS3dFhPENr0Y42V977T2A"   # Enchanted Loops (state.json'da 'beklenen_kanal' ile degistirilebilir)


def j_tani():
    """🩺 Sorun bul: 'videolari gormuyorum' icin adim adim denetim + sade Turkce cozum."""
    dept("kanal", "calisiyor", "Bağlantı denetimi")
    st = mk.load_state()
    logla(f"📂 Program klasörü: {ROOT}")
    cs = list(ROOT.glob("client_secret*.json*"))
    logla(("✅ Google anahtar dosyası var: " + cs[0].name) if cs else "❌ client_secret.json YOK (Google anahtar dosyası). Eski program klasöründen kopyala ya da Google Cloud'dan yeniden indir.")
    tok = (ROOT / "token.json").exists()
    logla("✅ token.json var (giriş yapılmış)" if tok else "❌ token.json YOK: bu klasörde Google girişi yapılmamış. Programı yeni klasöre taşıdıysan eski klasörden token.json'u kopyala; ya da Başlangıç'ta 'Bağlan'a bas.")
    try:
        yt = mk.youtube(interaktif=False)
    except Exception as e:
        yt = None
        logla("❌ Giriş dosyası okunamadı/süresi dolmuş: " + mk.anlasilir(e)[:120])
    if not yt:
        raise mk.Hata("Google'a bağlı değilsin. Çözüm: Başlangıç → 'Bağlan' düğmesine bas (ya da bu kutudaki 🔄 düğmesiyle bağlan), sonra tekrar 🩺 Sorun bul.")
    try:
        ch = yt.channels().list(part="id,snippet,statistics", mine=True).execute().get("items") or []
    except Exception as e:
        m = mk.anlasilir(e)
        logla("❌ YouTube cevap vermedi: " + m[:200])
        raise mk.Hata(m)
    if not ch:
        raise mk.Hata("Bu Google hesabında YouTube KANALI yok: yanlış hesaba bağlısın. Çözüm: 'Başka Google hesabıyla bağlan' → Enchanted Loops kanalını yöneten hesabı seç (kanal sahibi hesap).")
    c = ch[0]
    sayi = (c.get("statistics") or {}).get("videoCount", "?")
    logla(f"📺 Bağlı kanal: {c['snippet'].get('title')} ({c['id']}) · YouTube'a göre {sayi} video")
    beklenen = st.get("beklenen_kanal") or BEKLENEN_KANAL
    if c["id"] != beklenen:
        raise mk.Hata(f"YANLIŞ KANALA bağlısın: '{c['snippet'].get('title')}' kanalı görünüyor, Enchanted Loops değil. Çözüm: 'Başka Google hesabıyla bağlan' → Enchanted Loops'u yöneten hesabı seç. (Birden çok kanalın varsa giriş sırasında doğru kanalı seç.)")
    try:
        vids = mk.kanal_videolari(yt)
    except Exception as e:
        m = mk.anlasilir(e)
        logla("❌ Videolar okunamadı: " + m[:200])
        raise mk.Hata(m)
    logla(f"🎞️ Programın okuduğu video sayısı: {len(vids)}")
    if not vids:
        raise mk.Hata("Kanal doğru ama program 0 video okudu. Videolar 'özel/taslak' olabilir ya da YouTube geçici sorun yaşıyor; 5 dk sonra tekrar dene, olmazsa Kayıt'taki satırları bana yapıştır.")
    CACHE["vlist"] = (time.time(), vids)
    dept("kanal", "tamam", f"Her şey yolunda: {c['snippet'].get('title')} kanalında {len(vids)} video görünüyor. Video listesini yenile (🔄 Güncelle).")


ISLER = {
    "tani": ("kanal", "🩺 Sorun bul (videolar görünmüyor)", j_tani),
    "atif_incele": ("kanal", "Müzik atıfı: Analiz (yazmaz)", j_atif_incele),
    "atif_uygula": ("kanal", "Müzik atıfı: Uygula (YouTube'a yazar)", j_atif_uygula),
    "atif_geri": ("kanal", "Müzik atıfı: Geri al", j_atif_geri),
    "marka_incele": ("kanal", "Marka: Analiz (yazmaz)", j_marka_incele),
    "marka_uygula": ("kanal", "Marka: Uygula (YouTube'a yazar)", j_marka_uygula),
    "marka_geri": ("kanal", "Marka: Geri al", j_marka_geri),
    "google_yeni": ("kanal", "Başka Google hesabı/projesi ile bağlan", j_google_yeni),
    "kanal_incele": ("kanal", "Kanal ayarı: Analiz (yazmaz)", j_kanal_incele),
    "kanal_uygula": ("kanal", "Kanal ayarı: Uygula (YouTube'a yazar)", j_kanal_uygula),
    "liste_incele": ("kanal", "Liste optimizasyonu: Analiz (yazmaz)", j_liste_incele),
    "liste_uygula": ("kanal", "Liste optimizasyonu: Uygula (YouTube'a yazar)", j_liste_uygula),
    "liste_geri": ("kanal", "Liste optimizasyonu: Geri al", j_liste_geri),
    "yorum_baglan": ("kanal", "Yorum izni", j_yorum_baglan),
    "yorum_incele": ("kanal", "Yorumlar: Analiz (yazmaz)", j_yorum_incele),
    "yorum_uygula": ("kanal", "Yorumlar: Uygula (YouTube'a yazar)", j_yorum_uygula),
    "yorum_geri": ("kanal", "Yorumlar: Geri al (siler)", j_yorum_geri),
    "vitrin_incele": ("kanal", "Vitrin: İncele (yazmaz)", j_vitrin_incele),
    "vitrin_uygula": ("kanal", "Vitrin: Uygula (YouTube'a yazar)", j_vitrin_uygula),
    "vitrin_geri": ("kanal", "Vitrin: Geri al", j_vitrin_geri),
    "vitrin_elle": ("kanal", "Elle yapılacaklar raporu", j_vitrin_elle),
    "kanal_tek": ("kanal", "Kanal ayarı (tek düğme)", j_kanal_tek),
    "kanal_geri": ("kanal", "Kanal ayarı geri alınıyor", j_kanal_geri),
    "video_seo": ("kanal", "Video: SEO + diller", j_video_seo),
    "video_dil": ("kanal", "Video: sadece diller", j_video_dil),
    "video_geri": ("kanal", "Video geri alınıyor", j_video_geri),
    "istatistik": ("arastirma", "Videolar inceleniyor", j_istatistik),
    "fikir": ("yaratici", "Yeni fikir", j_fikir),
    "gorsel_gpu": ("yaratici", "Görsel üretimi", j_gorsel_gpu),
    "uret": ("uretim", "Video hazırlanıyor", j_uret),
    "uret_yayin": ("uretim", "Video + yayın", j_uret_yayin),
    "yayin_bekle": ("yayin", "Yükleme bekleniyor", j_yayin_bekle),
    "paket_hazirla": ("yayin", "Video analiz ediliyor", j_paket_hazirla),
    "oto_gun": ("yaratici", "Tam otomatik gün", j_oto_gun),
    "tum_gun": ("yaratici", "Bugünün tüm işi", j_tum_gun),
    "opt_analiz": ("kanal", "Eski videolar", j_opt_analiz),
    "opt_yeni": ("kanal", "Yeni videolar", lambda: j_opt_analiz(yeni=True)),
    "kapak_uret": ("yaratici", "Kapaklar", j_kapak_uret),
    "kapak_rapor": ("yaratici", "Kapak raporu (Gemini)", j_kapak_rapor),
    "kapak_yeni": ("yaratici", "Yeni videoların kapakları", lambda: j_kapak_kanal("yeni")),
    "kapak_hepsi": ("yaratici", "Tüm videoların kapakları", lambda: j_kapak_kanal("hepsi")),
    "dil_arastir": ("kanal", "Dil araştırması", j_dil_arastir),
    "analitik_baglan": ("kanal", "Analitik izni", j_analitik_baglan),
    "playlist_duzenle": ("kanal", "Oynatma listeleri", j_playlist_duzenle),
    "tam_opt": ("kanal", "Tam optimizasyon", j_tam_opt),
    "kapak_prompt": ("yaratici", "Kapak promptları", j_kapak_prompt),
    "kapak_prompt_yeniden": ("yaratici", "Kapak promptları (yeniden)", lambda: j_kapak_prompt(True)),
    "kapak_bitir": ("yaratici", "Kapaklar bitiriliyor", j_kapak_bitir),
    "kapak_yukle": ("yaratici", "Kapakları yükle", j_kapak_yukle),
    "kapak_geri": ("yaratici", "Kapakları geri al", j_kapak_geri),
    "muzik_ara": ("kanal", "Müzik atıfı araştırması", j_muzik_ara),
    "google_baglan": ("kanal", "Google bağlantısı", j_google_baglan),
    "kanal_rapor": ("kanal", "Claude için rapor hazırla", j_kanal_rapor),
    "plan_ice_aktar": ("kanal", "Claude planı okunuyor", j_plan_ice_aktar),
    "opt_dil": ("kanal", "Diller ekleniyor", j_opt_dil),
    "opt_seo": ("kanal", "SEO düzeltiliyor (diller hariç)", j_opt_seo),
    "plan_kuru": ("kanal", "Plan farkı", j_plan_kuru),
    "plan_uygula": ("kanal", "Plan uygulanıyor", j_plan_uygula),
    "plan_geri": ("kanal", "Plan geri alınıyor", j_plan_geri),
    "kota_sifirla": ("kanal", "Limit işareti kaldırılıyor", j_kota_sifirla),
    "opt_hizli": ("kanal", "Diller + 1 video denemesi", j_opt_hizli),
    "opt_deneme": ("kanal", "Deneme videosu", j_opt_deneme),
    "opt_uygula": ("kanal", "Değişiklikler uygulanıyor", j_opt_uygula),
    "opt_geri": ("kanal", "Geri yükleme", j_opt_geri),
    "opt_iptal": ("kanal", "Plan iptal", j_opt_iptal),
    "opt_sifirla": ("kanal", "Yeni işlem", j_opt_sifirla),
    "banner": ("kanal", "Banner ve logo", j_banner),
}



_AKINTI = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2018": "'", "\u2019": "'"})


def _json_ayikla(metin):
    """Claude'dan kopyalanan/yuklenen metinden JSON cikarir: BOM, ``` isaretleri, onunde/arkasinda aciklama, sondaki virgul,
    akilli tirnak, art arda yapistirilmis parcalar. Hicbiri olmazsa satir/sutun ile NET hata verir."""
    t = str(metin or "").replace("\ufeff", "").replace("\x00", "").strip()
    t = re.sub(r"```[A-Za-z]*", "", t)
    if not t:
        raise mk.Hata("Boş metin geldi. Dosyayı seç ya da JSON'u yapıştır.")
    a = min([k for k in (t.find("{"), t.find("[")) if k != -1], default=-1)
    b = max(t.rfind("}"), t.rfind("]"))
    if a == -1 or b <= a:
        raise mk.Hata("Metinde JSON bulunamadı ({ } işaretleri yok). Claude'un verdiği dosyanın TAMAMINI yükle.")
    s = t[a:b + 1]
    hata = None
    y = re.sub(r",\s*([}\]])", r"\1", s)
    for v in (s, y, y.translate(_AKINTI)):
        try:
            return [json.loads(v)], ""
        except json.JSONDecodeError as ex:
            hata = hata or ex
    out, i, dec = [], a, json.JSONDecoder()
    while i <= b:
        ac = [k for k in (t.find("{", i), t.find("[", i)) if k != -1]
        if not ac:
            break
        try:
            o, e = dec.raw_decode(t, min(ac))
            out.append(o)
            i = e
        except json.JSONDecodeError:
            i = min(ac) + 1
    out = [o for o in out if isinstance(o, (dict, list)) and o]
    if out and hata.msg.startswith("Extra data"):
        return out, ""   # art arda yapistirilmis parcalar: sorun yok
    if out:
        return out, f"Dosya bozuk (satır {hata.lineno}, sütun {hata.colno}); kurtarılabilen parçalar alındı, eksik video olabilir. Claude'dan tamamını tekrar iste."
    ipucu = s[max(0, hata.pos - 30):hata.pos + 30].replace("\n", " ")
    raise mk.Hata(f"JSON bozuk: satır {hata.lineno}, sütun {hata.colno} ({hata.msg}). Yakını: «{ipucu}». Dosya yarım kalmış olabilir; Claude'dan tekrar iste.")


_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")


def _plan_birlestir(objs):
    """Her bicimi {videolar:[...], kanal:{...}} bilesenlerine cevirir. Alan adlari esnek: baslik/aciklama/etiketler de olur."""
    videolar, kanal = [], None

    def vid_al(d):
        if not isinstance(d, dict):
            return None
        g = dict(d)
        for hedef, adlar in (("id", ("id", "video_id", "videoId")), ("title", ("title", "baslik", "başlık")),
                             ("description", ("description", "aciklama", "açıklama")), ("tags", ("tags", "etiketler", "etiket"))):
            if g.get(hedef) in (None, "", []):
                for a_ in adlar:
                    if d.get(a_) not in (None, "", []):
                        g[hedef] = d[a_]
                        break
        g["id"] = str(g.get("id") or "").strip()
        m = _ID_RE.search(g["id"])
        if m:
            g["id"] = m.group(1)
        if isinstance(g.get("tags"), str):
            g["tags"] = [x.strip().strip('"') for x in re.split(r"[,\n]", g["tags"]) if x.strip()]
        return g

    def isle(o):
        nonlocal kanal
        if isinstance(o, list):
            for x in o:
                isle(x)
        elif isinstance(o, dict):
            liste = next((o[k] for k in ("videolar", "videos", "plan") if isinstance(o.get(k), list)), None)
            if liste is not None:
                for x in liste:
                    g = vid_al(x)
                    if g:
                        videolar.append(g)
                if isinstance(o.get("kanal"), dict):
                    kanal = {**(kanal or {}), **o["kanal"]}
            elif any(k in o for k in ("id", "video_id", "videoId")):
                videolar.append(vid_al(o))
            elif isinstance(o.get("kanal"), dict):
                kanal = {**(kanal or {}), **o["kanal"]}
            elif o.get("description") and "keywords" in o:
                kanal = {**(kanal or {}), **o}
    for o in objs:
        isle(o)
    return videolar, kanal


def _plan_kontrol(videolar):
    """Her video icin: gecerli mi, degilse NEDEN. Donus: (gecerliler, [{id, baslik, neden}])."""
    bilinen = None
    try:
        bilinen = {v["id"] for v in videolar_listesi()}
    except Exception:
        pass
    gec, red, gor = [], [], set()
    for g in videolar:
        vid, bs = g.get("id", ""), str(g.get("title") or "")[:60]
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            red.append({"id": vid[:20], "baslik": bs, "neden": "video kimliği (id) 11 karakterli olmalı"})
        elif vid in gor:
            red.append({"id": vid, "baslik": bs, "neden": "aynı video iki kez var (son hâli alınır)"})
            gec = [x for x in gec if x["id"] != vid] + [g]
        elif bilinen is not None and vid not in bilinen:
            red.append({"id": vid, "baslik": bs, "neden": "bu video kanalında yok"})
        else:
            v, neden = mk._dogrula_video(g)
            if v:
                gec.append(g)
            else:
                if neden.startswith("bicim hatasi"):
                    neden = "alan eksik: " + neden.split(":", 1)[-1].strip(" '") + " (title, description, tags gerekir)"
                red.append({"id": vid, "baslik": bs, "neden": neden})
        gor.add(vid)
    return gec, red


def isci():
    while True:
        ad = QUEUE.get()
        ad, kap = ad if isinstance(ad, tuple) else (ad, None)
        d, etiket, fn = ISLER[ad]
        mk.ISCI_TID[0] = threading.get_ident()
        _REC["n"] += 1
        rec = {"n": _REC["n"], "kod": ad, "ad": etiket, "bas": time.time(), "bit": None, "durum": "calisiyor", "sonuc": "",
               "ids": [str(x) for x in ((kap or {}).get("ids") or [])][:50], "satirlar": [], "kap": kap, "aile": _aile_bul(ad)}
        ISKAYIT.append(rec)
        _REC["r"] = rec
        mk.KAPSAM.update({"mod": "hepsi", "n": 0, "ids": [], "zorla": False})
        mk.KAPSAM.update(kap or {})
        if kap and kap.get("zorla"):
            logla("🔁 Zorla yeniden yap: defter yok sayılıyor.")
        if kap and kap.get("mod") != "hepsi":
            logla("🎯 Kapsam: " + ("son %d video" % kap.get("n", 0) if kap.get("mod") == "son" else "%d seçili video" % len(kap.get("ids", []))))
        STOP.clear()
        CUR.update({"ad": etiket, "bas": time.time()})
        mk.ilerle_temizle()
        try:
            fn()
        except mk.Durdu:
            rec["durum"] = "durduruldu"
            logla("⏹ Durduruldu. Yarım kalan işlem bırakıldı; istersen tekrar başlatabilirsin.")
            dept(d, "bekliyor", "Durduruldu")
        except mk.Hata as e:
            rec["durum"], rec["sonuc"] = "hata", str(e)[:300]
            if "limiti doldu" in str(e) and "Google" in str(e):
                mk.KOTA["dolu"] = time.time()
            if _kota_metni(e):
                _bekleyene_ekle(rec, kap)
                logla("⏰ YouTube günlük limiti dolu. Bu iş limit yenilenince OTOMATİK tekrar denenecek (programı açık bırak).")
            logla("HATA: " + str(e))
            dept(d, "hata", str(e))
            mk.bildir("⚠️ " + str(e)[:300])
        except Exception as e:
            rec["durum"], rec["sonuc"] = "hata", mk.anlasilir(e)[:300]
            if _kota_metni(mk.anlasilir(e)) or _kota_metni(e):
                _bekleyene_ekle(rec, kap)
                logla("⏰ YouTube günlük limiti dolu. Bu iş limit yenilenince OTOMATİK tekrar denenecek (programı açık bırak). Başka Google HESABI işe yaramaz; limit PROJE başınadır.")
            logla("BEKLENMEYEN HATA: " + mk.anlasilir(e)[:300])
            (ROOT / "hata.txt").write_text(traceback.format_exc(), encoding="utf-8")
            dept(d, "bekliyor" if rec["durum"] == "bekliyor" else "hata", mk.anlasilir(e)[:150])
            mk.bildir("⚠️ Beklenmeyen hata: " + mk.anlasilir(e)[:200])
        finally:
            rec["bit"] = time.time()
            if rec["durum"] == "calisiyor":
                rec["durum"] = "tamam"
            _asama_yaz(ad, rec)
            _REC["r"] = None
            CUR.update({"ad": None, "bas": 0.0})


def sirala(ad, kapsam=None, zorla=False):
    if ad not in ISLER:
        raise mk.Hata("Bilinmeyen iş.")
    if QUEUE.qsize() >= 4:
        raise mk.Hata("Çok fazla iş sırada, biraz bekle.")
    k = None
    if isinstance(kapsam, dict) and kapsam.get("mod") in ("son", "ids"):
        k = {"mod": kapsam["mod"], "n": max(1, min(int(kapsam.get("n") or 1), 500)),
             "ids": [str(x)[:20] for x in (kapsam.get("ids") or [])][:500]}
    if zorla:
        k = dict(k or {"mod": "hepsi", "n": 0, "ids": []})
        k["zorla"] = True
    QUEUE.put((ad, k))


def otomatik_kontrol(now=None):
    """Otomatik mod: ayarli saatte her gun bir kez 'Bugunun tum isi'ni baslatir. Baslattiysa True."""
    st = mk.load_state()
    if not mk.ayar(st, "otomatik") or CUR["ad"] or not QUEUE.empty():
        return False
    now = now or dt.datetime.now()
    hh, mm = (int(x) for x in mk.ayar(st, "otomatik_saat").split(":"))
    gun = now.strftime("%Y-%m-%d")
    if st.get("son_otomatik") != gun and now >= now.replace(hour=hh, minute=mm, second=0, microsecond=0):
        st["son_otomatik"] = gun
        mk.save_state(st)
        logla("⏰ Otomatik mod: günlük iş başlıyor.")
        QUEUE.put("tum_gun")
        return True
    return False


def otomatik():
    while True:
        time.sleep(30)
        try:
            otomatik_kontrol()
        except Exception:
            pass


# ------------------------------------------------------------- durum
def yerel_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def plan_onizleme(n=7):
    """Tahmini takvim. Panel her yenilendiginde ayni cikmasi icin rastgelelik sabitlenir."""
    import random
    import zlib
    st = copy.deepcopy(mk.load_state())
    rs = random.getstate()
    random.seed(zlib.crc32(str(st.get("last_slot", "")).encode()))
    out = []
    try:
        for _ in range(n):
            s = mk.sonraki_slot(st)
            st["last_slot"] = s.isoformat()
            out.append({"yerel": s.astimezone().strftime("%a %d.%m %H:%M"), "utc": s.strftime("%H:%M")})
    finally:
        random.setstate(rs)
    return out


def son_videolar(n=8):
    out = []
    for m in sorted(mk.CIKTI.glob("*/meta.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:n] if mk.CIKTI.exists() else []:
        try:
            d = json.loads(m.read_text(encoding="utf-8"))
            out.append({"baslik": d.get("title", ""), "tamam": bool(d.get("done")), "dil": len(d.get("localizations") or {})})
        except Exception:
            pass
    return out


def videolar_listesi():
    """Kanaldaki videolar (secici icin). 5 dk onbellek."""
    if CACHE.get("vlist") and time.time() - CACHE["vlist"][0] < 300:
        vids = CACHE["vlist"][1]
    else:
        vids = mk.kanal_videolari(_yt())
        CACHE["vlist"] = (time.time(), vids)
    st = mk.load_state()
    hazir, kapakli = st.get("kapak_hazir") or {}, set(st.get("kapakli") or [])
    ci = ROOT / "kapaklar"
    yz = {}
    if mk.BACKUP.exists():
        for f in sorted(mk.BACKUP.glob("yazma_*.json")):
            m = re.match(r"yazma_(\d{8})_(\d{6})_(.+)$", f.stem)
            if m:
                s = m.group(1) + m.group(2)
                yz[m.group(3)] = f"{s[6:8]}.{s[4:6]} {s[8:10]}:{s[10:12]}"

    def _kt(vid):
        e = ci / vid / "eski.jpg"
        return dt.datetime.fromtimestamp(e.stat().st_mtime).strftime("%d.%m %H:%M") if vid in kapakli and e.exists() else None
    out = []
    for v in vids:
        sn, vid = v.get("snippet", {}), v.get("id")
        if isinstance(vid, dict):
            vid = vid.get("videoId")
        if not vid:
            continue
        out.append({"id": vid, "baslik": sn.get("title", ""), "yayin": (sn.get("publishedAt") or "")[:10],
                    "izlenme": int((v.get("statistics") or {}).get("viewCount") or 0),
                    "prompt": (ci / vid / "prompts.json").exists(), "resim": (ci / vid / "flow.jpg").exists(),
                    "hazir": vid in hazir and Path(hazir[vid]["A"]).exists(), "yuklendi": vid in kapakli,
                    "son_seo": yz.get(vid), "son_kapak": _kt(vid)})
    out.sort(key=lambda x: x["yayin"], reverse=True)
    return out


def _guvenli(fn, varsayilan, ad=""):
    """Bir parca bozulsa bile tum panel cokmesin: hatayi kayda yaz, yerine bos deger koy."""
    try:
        return fn()
    except Exception as e:
        if ad and ad not in _GUVENLI_UYARILDI:
            _GUVENLI_UYARILDI.add(ad)
            logla(f"⚠️ Panelin '{ad}' bölümü okunamadı ({type(e).__name__}: {str(e)[:80]}). Diğer her şey çalışıyor.")
        return varsayilan


_GUVENLI_UYARILDI = set()


def durum(yerel):
    st = mk.load_state()
    nk, ng = _guvenli(mk.muzik_ozet, ({"cabin": 0, "sleep": 0, "study": 0}, 0), "müzik")
    idea = None
    try:
        idea = json.loads(mk.IDEA.read_text(encoding="utf-8")) if mk.IDEA.exists() else None
    except Exception:
        pass
    d = {
        "kontrol": {
            "google": (ROOT / "token.json").exists(), "google_dosya": bool(list(ROOT.glob("client_secret*"))),
            "gemini": bool(mk.gemini_key()), "freesound": bool(mk.freesound_key()),
            "ffmpeg": bool(mk.FF and mk.FP), "telegram": bool(mk.telegram_ayar().get("chat_id")),
            "gpu": CACHE["gpu"], "muzik": {"cabin": nk["cabin"], "sleep": nk["sleep"], "study": nk["study"], "genel": ng},
        },
        "bolumler": [{"id": k, "ad": v[0], "emoji": v[1], "gorev": v[2], **DURUM[k]} for k, v in DEPT.items()],
        "ilerleme": dict(mk.ILERLEME),
        "is": {"ad": CUR["ad"], "sn": int(time.time() - CUR["bas"]) if CUR["ad"] else 0, "sira": QUEUE.qsize(),
               "adim": (list(LOG)[-1]["m"] if LOG else "")},
        "hazir": dict(SON_HAZIR) if SON_HAZIR.get("klasor") and time.time() - SON_HAZIR.get("t", 0) < 86400 else None,
        "surum": mk.SURUM,
        "paket": CACHE.get("paket"),
        "ozet": CACHE.get("ozet"),
        "asamalar": ASAMA,
        "github_token": (ROOT / "github_token.txt").exists(),
        "kota_limit": _kota_durum(),
        "liste_sil": [{"id": l["id"], "baslik": l["baslik"]} for l in ((CACHE.get("liste_plan") or {}).get("listeler") or []) if l["liste_sil"]],
        "vitrin": {"ozet": CACHE.get("vitrin_ozet"), "kuyruk": (mk.load_state().get("vitrin_kuyruk") or None)},
        "deneme": CACHE.get("deneme"),
        "mod": CACHE.get("mod"),
        "kota": mk.kota_durumu(st),
        "plan": _plan_durumu(),
        "anahtarlar": {"trend": ((CACHE.get("ist") or st.get("istihbarat") or {}).get("trendler") or [])[:10],
                       "arama": ((CACHE.get("ist") or st.get("istihbarat") or {}).get("oneriler") or [])[:12]},
        "son_uygulama": st.get("son_uygulama"),
        "dil_sayisi": len(mk.aktif_diller(st)),
        "diller": list(mk.aktif_diller(st)),
        "bekleyenler": _guvenli(lambda: [{"slug": m["slug"], "title": m["title"], "video": m.get("video", "")} for f, m in mk.bekleyenler()][:6], [], "bekleyenler"),
        "sihirbaz": {"google": (ROOT / "token.json").exists(), "dosya": mk.secret_var(), "plan_hazir": CACHE["plan"] is not None,
                     "opt_yapildi": bool(st.get("opt_yapildi")), "gorsel": len(mk.gorseller()), "klip": len(mk.clips()),
                     "fikir": bool(mk.load_idea())},
        "fikir": idea if idea and not idea.get("used") else None,
        "gorseller": [p.name for p in mk.gorseller()],
        "klipler": [p.name for p in mk.clips()],
        "videolar": _guvenli(son_videolar, [], "son videolar"),
        "takvim": _guvenli(plan_onizleme, [], "takvim"),
        "istatistik": _guvenli(lambda: mk.analiz_ozeti(st.get("analiz")), "", "istatistik"),
        "ayar": {k: mk.ayar(st, k) for k in mk.AYAR_VARSAYILAN},
        "surum": __import__("guncelle").surum(),
        "log": [{"t": x["t"], "m": x["m"]} for x in list(LOG)[-70:]],
    }
    if yerel:
        d["telefon"] = {"adres": f"http://{yerel_ip()}:{PORT}", "pin": PIN}
    return d


# ------------------------------------------------------------- sunucu
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _yerel(self):
        return self.client_address[0] in ("127.0.0.1", "::1")

    def _izin(self):
        q = parse_qs(urlparse(self.path).query)
        return (self.headers.get("X-Pin") or (q.get("pin") or [""])[0]) == PIN

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _govde(self, limit=20_000_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise mk.Hata("Dosya çok büyük (en fazla 20 MB).")
        return self.rfile.read(n)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/":
            html = SAYFA.replace("__PIN__", PIN if self._yerel() else "").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif p in ("/api/claude_json", "/api/claude_mesaj", "/api/claude_yol"):
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            f = ROOT / "kanal_raporu.json"
            if p.endswith("yol"):
                return self._json({"metin": str(f), "var": f.exists()})
            try:
                txt = mk.CLAUDE_MESAJ if p.endswith("mesaj") else f.read_text(encoding="utf-8")
            except Exception:
                txt = ""
            if "indir=1" in self.path and txt:
                b = txt.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="kanal_raporu.json"')
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            self._json({"metin": txt})
        elif p == "/api/kapak_resim":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            st = mk.load_state()
            hz, rp = st.get("kapak_hazir") or {}, st.get("kapak_rapor") or {}
            vid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
            if not vid:
                return self._json({"liste": [{"id": k, "baslik": v.get("baslik", ""), "puan": (rp.get(k) or {}).get("puan")}
                                              for k, v in hz.items() if Path(v.get("A", "")).exists()]})
            tur = (parse_qs(urlparse(self.path).query).get("tur") or ["A"])[0]
            kv = ROOT / "kapaklar" / re.sub(r"[^A-Za-z0-9_-]", "", vid)[:20]
            f = {"kare": kv / "kare.jpg", "flow": kv / "flow.jpg", "B": kv / "kucuk_resim_B.jpg", "C": kv / "kucuk_resim_C.jpg"}.get(tur) \
                or Path((hz.get(vid) or {}).get("A", ""))
            if not f.exists():
                return self._json({"hata": "yok"}, 404)
            veri = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(veri)))
            self.end_headers()
            self.wfile.write(veri)
        elif p.startswith("/api/claude_resim"):
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            kl = ROOT / "claude_kucuk_resimler"
            ad = (self.path.split("ad=", 1)[1] if "ad=" in self.path else "")
            if not ad:
                return self._json({"resimler": sorted(x.name for x in kl.glob("sayfa_*.jpg"))})
            f = kl / Path(ad).name
            if not f.exists():
                return self._json({"hata": "yok"}, 404)
            veri = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(veri)))
            self.end_headers()
            self.wfile.write(veri)
        elif p == "/eski":
            if not (self._yerel() or self._izin()):
                return self._json({"hata": "yok"}, 404)
            html = (ROOT / "panel_eski.html").read_text(encoding="utf-8").replace("__PIN__", PIN if self._yerel() else "").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif p == "/api/videolar":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            try:
                self._json({"videolar": videolar_listesi()})
            except mk.Hata as e:
                self._json({"hata": str(e)}, 400)
            except Exception as e:
                self._json({"hata": "Video listesi alınamadı: " + mk.anlasilir(e)[:150]}, 500)
        elif p == "/api/kapak_promptlar":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            vid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
            f = ROOT / "kapaklar" / re.sub(r"[^A-Za-z0-9_-]", "", vid)[:20] / "prompts.json"
            pj = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            import kapak
            kv = pj.get("kavramlar", [])
            if kv:   # TEK prompt: secili olan; basinda video baglantisi (eski 3'lu dosyalarda da)
                c = dict(kv[min(int(pj.get("secim", 0)), len(kv) - 1)])
                c["prompt"] = kapak.linkli(c["prompt"], re.sub(r"[^A-Za-z0-9_-]", "", vid)[:20], pj.get("baslik", ""))
                c["yazili"] = kapak.yazili_prompt(c["prompt"], c.get("hook", ""))   # ana tipografi kuraliyla (guncel)
                pj["kavramlar"], pj["secim"] = [c], 0
            self._json(pj)
        elif p == "/api/guncelle_kontrol":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            import guncelle
            try:
                st0 = mk.load_state()
                self._json(guncelle.kontrol(mk.ayar(st0, "github_repo"), mk.ayar(st0, "github_dal")))
            except guncelle.GuncelleHata as e:
                self._json({"hata": str(e)}, 400)
        elif p == "/api/dil_arastirma":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            import dil_motor
            self._json(dil_motor.rapor(mk.load_state(), mk.ALL_LANGS))
        elif p == "/api/isler":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            self._json({"isler": [dict(r, satirlar=list(r["satirlar"])[-150:]) for r in reversed(list(ISKAYIT))]})
        elif p == "/api/plan_ozet":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            try:
                d_ = json.loads((ROOT / "claude_plani.json").read_text(encoding="utf-8-sig"))
                self._json({"var": True, "sayi": len(d_.get("videolar", [])), "kanal": bool(d_.get("kanal"))})
            except Exception:
                self._json({"var": False, "sayi": 0, "kanal": False})
        elif p == "/api/kanal_son":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            fs = sorted(mk.BACKUP.glob("kanal_*.json")) if mk.BACKUP.exists() else []
            m = re.match(r"kanal_(\d{8})_(\d{6})", fs[-1].name) if fs else None
            s = (m.group(1) + m.group(2)) if m else ""
            self._json({"var": bool(fs), "t": f"{s[6:8]}.{s[4:6]} {s[8:10]}:{s[10:12]}" if s else ""})
        elif p == "/api/defter":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            st0 = mk.load_state()
            df = st0.get("defter") or {}
            self._json({"kapak_hazir": len(st0.get("kapak_hazir") or {}), "yuklenen": len(st0.get("kapakli") or []),
                        "seo": max(len(set(st0.get("islenen") or [])), sum(1 for x in df if x.startswith("seo:"))),
                        "prompt": len(list((ROOT / "kapaklar").glob("*/prompts.json"))) if (ROOT / "kapaklar").exists() else 0})
        elif p == "/api/ana_prompt":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            import kapak
            s, t = kapak.ana_oku()
            self._json({"sahne": s, "tipo": t, "ozel": kapak.ANA_DOSYA.exists()})
        elif p == "/api/durum":
            if not self._izin():
                return self._json({"hata": "pin"}, 401)
            self._json(durum(self._yerel()))
        else:
            self._json({"hata": "yok"}, 404)

    def do_POST(self):
        if not self._izin():
            return self._json({"hata": "pin"}, 401)
        p = urlparse(self.path)
        try:
            if p.path == "/api/klip_yukle":
                ad = re.sub(r"[^A-Za-z0-9_.-]", "_", (parse_qs(p.query).get("ad") or ["klip.mp4"])[0])[:80]
                ext = Path(ad).suffix.lower()
                if ext not in mk.VID_EXT:
                    raise mk.Hata("Sadece video yükleyebilirsin (mp4, mov, webm, mkv).")
                raw = self._govde(limit=600_000_000)
                mk.KLIP.mkdir(exist_ok=True)
                hedef = mk.KLIP / (Path(ad).stem + ext)
                hedef.write_bytes(raw)
                try:
                    mk.sure(hedef, True)
                except Exception:
                    hedef.unlink(missing_ok=True)
                    raise mk.Hata("Bu dosya açılabilen bir video gibi görünmüyor.")
                logla(f"🎞️ Klip alındı: {hedef.name}. Klip varsa video sadece kliplerden yapılır.")
                return self._json({"ok": True})
            if p.path == "/api/gorsel":
                ad = re.sub(r"[^A-Za-z0-9_.-]", "_", (parse_qs(p.query).get("ad") or ["gorsel.png"])[0])[:60]
                raw = self._govde()
                import io
                from PIL import Image
                try:
                    im = Image.open(io.BytesIO(raw))
                    im.verify()
                except Exception:
                    raise mk.Hata("Bu dosya bir görsel değil. PNG, JPG veya WEBP yükle.")
                ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(im.format)
                if not ext:
                    raise mk.Hata("Sadece PNG, JPG veya WEBP görsel yükleyebilirsin.")
                mk.GOR.mkdir(exist_ok=True)
                hedef = mk.GOR / (Path(ad).stem + ext)
                hedef.write_bytes(raw)
                logla(f"🖼️ Görsel alındı: {hedef.name}")
                st = mk.load_state()
                if mk.ayar(st, "otomatik") and mk.load_idea():
                    sirala("uret_yayin")
                    logla("Otomatik mod: video üretimi başlıyor.")
                return self._json({"ok": True, "dosya": hedef.name})
            body = json.loads(self._govde() or b"{}")
            if p.path == "/api/is":
                sirala(body.get("ad", ""), body.get("kapsam"), bool(body.get("zorla")))
                return self._json({"ok": True})
            if p.path == "/api/guncelle":
                import guncelle
                if CUR.get("ad") or not QUEUE.empty():
                    raise mk.Hata("Bir işlem çalışıyor. Bitince (ya da Durdur'a basınca) tekrar dene.")
                st0 = mk.load_state()
                try:
                    r = guncelle.uygula(mk.ayar(st0, "github_repo"), mk.ayar(st0, "github_dal"))
                except guncelle.GuncelleHata as e:
                    raise mk.Hata(str(e))
                if r.get("yeniden"):
                    logla(r["mesaj"])
                    threading.Timer(1.5, guncelle.yeniden_baslat).start()
                return self._json(r)
            if p.path == "/api/ana_prompt":
                import kapak
                if body.get("sifirla"):
                    kapak.ana_yaz()
                else:
                    s, t = str(body.get("sahne", "")).strip(), str(body.get("tipo", "")).strip()
                    if len(s) < 200 or len(t) < 100:
                        raise mk.Hata("Ana prompt çok kısa. Varsayılana dönmek için 'Varsayılana dön'e bas.")
                    kapak.ana_yaz(s, t)
                s, t = kapak.ana_oku()
                return self._json({"sahne": s, "tipo": t, "ozel": kapak.ANA_DOSYA.exists()})
            if p.path == "/api/kapak_secim":
                vid = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("id", "")))[:20]
                f = ROOT / "kapaklar" / vid / "prompts.json"
                if not vid or not f.exists():
                    raise mk.Hata("Önce bu video için prompt yaz.")
                pj = json.loads(f.read_text(encoding="utf-8"))
                pj["secim"] = max(0, min(int(body.get("secim", 0)), len(pj["kavramlar"]) - 1))
                f.write_text(json.dumps(pj, ensure_ascii=False, indent=1), encoding="utf-8")
                return self._json({"ok": True})
            if p.path == "/api/kapak_resim_yukle":
                import base64, io
                from PIL import Image
                vid = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("id", "")))[:20]
                if not vid:
                    raise mk.Hata("Video seçilmedi.")
                try:
                    im = Image.open(io.BytesIO(base64.b64decode(str(body.get("b64", "")).split(",")[-1]))).convert("RGB")
                except Exception:
                    raise mk.Hata("Bu dosya resim olarak açılamadı.")
                (ROOT / "kapaklar" / vid).mkdir(parents=True, exist_ok=True)
                if body.get("hazir"):   # yazisi da hazir kapak: dogrudan A olur
                    from PIL import ImageOps
                    f = ROOT / "kapaklar" / vid / "kucuk_resim.jpg"
                    ImageOps.fit(im, (1280, 720)).save(f, "JPEG", quality=93, optimize=True)
                    st = mk.load_state()
                    st.setdefault("kapak_hazir", {})[vid] = {"A": str(f), "views": int(body.get("views") or 0), "baslik": str(body.get("baslik", ""))[:80]}
                    mk.save_state(st)
                else:
                    im.save(ROOT / "kapaklar" / vid / "flow.jpg", "JPEG", quality=95)
                return self._json({"ok": True})
            if p.path == "/api/paket":
                PAKET_GIRDI.clear()
                PAKET_GIRDI.update({"ad": str(body.get("ad", ""))[:200], "sure": max(1.0, min(float(body.get("sure") or 60), 1500.0)),
                                    "kareler": list(body.get("kareler", []))[:6], "tema": str(body.get("tema", ""))[:100]})
                CACHE["paket"] = None
                sirala("paket_hazirla")
                return self._json({"ok": True})
            if p.path == "/api/gemini_test":
                k = str(body.get("anahtar", "")).strip() or mk.gemini_key()
                if not k:
                    raise mk.Hata("Anahtarı yapıştır.")
                mk.gemini_models(k)
                if str(body.get("anahtar", "")).strip():
                    mk.save_gemini_key(k)
                return self._json({"ok": True})
            if p.path == "/api/tekrar":
                r = next((x for x in ISKAYIT if x["n"] == int(body.get("n") or 0)), None)
                if not r:
                    raise mk.Hata("Bu işin kaydı artık yok.")
                for b in list(BEKLEYEN):
                    if b["n"] == r["n"]:
                        BEKLEYEN.remove(b)
                _bekleyen_yaz()
                sirala(r["kod"], r.get("kap"), bool((r.get("kap") or {}).get("zorla")))
                return self._json({"ok": True})
            if p.path == "/api/bekleyen_simdi":
                return self._json({"ok": True, "n": _bekleyen_baslat(hepsi=True)})
            if p.path == "/api/bekleyen_sil":
                BEKLEYEN[:] = [b for b in BEKLEYEN if b["n"] != int(body.get("n") or -1)] if body.get("n") else []
                _bekleyen_yaz()
                return self._json({"ok": True})
            if p.path == "/api/github_token":
                tf = ROOT / "github_token.txt"
                t = (body.get("token") or "").strip()
                if t:
                    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,255}", t):
                        raise mk.Hata("Anahtar geçersiz görünüyor: sadece harf, rakam ve _ - olmalı (boşluk/satır yok). Tekrar kopyala.")
                    tf.write_text(t, encoding="utf-8")
                else:
                    try:
                        tf.unlink()
                    except OSError:
                        pass
                return self._json({"ok": True, "var": tf.exists()})
            if p.path == "/api/izin":
                if body.get("aile") in ("vitrin", "liste", "marka"):
                    CACHE[body["aile"] + "_izin"] = [str(x) for x in (body.get("ids") or [])][:20]
                return self._json({"ok": True})
            if p.path == "/api/vitrin_izin":
                CACHE["vitrin_izin"] = [str(x) for x in (body.get("ids") or [])][:20]
                return self._json({"ok": True})
            if p.path == "/api/plan_temizle":
                try:
                    (ROOT / "claude_plani.json").unlink()
                except OSError:
                    pass
                CACHE["plan"], CACHE["kanal_plan"], CACHE["ozet"] = None, None, None
                logla("🗑️ Yüklü Claude planı silindi.")
                return self._json({"ok": True})
            if p.path == "/api/plan_yukle":
                objs, uyari = _json_ayikla(body.get("metin", ""))
                videolar, kanal = _plan_birlestir(objs)
                if not videolar and not kanal:
                    raise mk.Hata("JSON okundu ama içinde video planı yok ('videolar' listesi ya da 'kanal' bölümü bulunamadı). Doğru dosyayı yüklediğinden emin ol.")
                gec, red = _plan_kontrol(videolar)
                if not gec and not kanal:
                    nedenler = "; ".join(sorted({x["neden"] for x in red}))[:300]
                    raise mk.Hata(f"{len(videolar)} video okundu ama HİÇBİRİ geçerli değil: {nedenler}")
                kil = [g["id"] for g in gec if mk.kilit.kilitli_mi(g["id"])]
                if body.get("kilit_ac"):
                    for i_ in kil:
                        mk.kilit.ac(i_)
                mevcut = {}
                if not body.get("yeni"):
                    try:   # parca parca gelen planlar birlesir (ayni id'nin yenisi eskisinin yerine gecer)
                        mevcut = json.loads((ROOT / "claude_plani.json").read_text(encoding="utf-8-sig"))
                    except Exception:
                        mevcut = {}
                vd = {x.get("id"): x for x in mevcut.get("videolar", []) if isinstance(x, dict)}
                vd.update({g["id"]: g for g in gec})
                veri = {"kanal": kanal or mevcut.get("kanal"), "videolar": list(vd.values())}
                (ROOT / "claude_plani.json").write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
                logla(f"📥 Plan alındı: {len(gec)} geçerli, {len(red)} reddedilen video; toplam yüklü {len(vd)}. İnceleme başlıyor…")
                sirala("plan_ice_aktar")
                return self._json({"ok": True, "alinan": len(videolar), "gecerli": len(gec), "red": red[:40], "toplam": len(vd),
                                   "kanal": bool(veri["kanal"]), "uyari": uyari, "kilitli": ([] if body.get("kilit_ac") else kil),
                                   "kilit_acildi": (kil if body.get("kilit_ac") else [])})
            if p.path == "/api/ac":
                if not self._yerel():
                    raise mk.Hata("Bu düğme sadece bilgisayardaki panelde çalışır.")
                GC = {"gc_ana": "https://console.cloud.google.com/",
                      "gc_api": "https://console.cloud.google.com/apis/library/youtube.googleapis.com",
                      "gc_kimlik": "https://console.cloud.google.com/apis/credentials"}
                if body.get("ne") == "claude_klasor":
                    mk.klasor_ac(ROOT)
                    return self._json({"ok": True})
                if body.get("ne") == "kapaklar":
                    (ROOT / "kapaklar").mkdir(exist_ok=True)
                    mk.klasor_ac(ROOT / "kapaklar")
                    return self._json({"ok": True})
                if body.get("ne") == "kapak_girdi":
                    (ROOT / "kapak_girdi").mkdir(exist_ok=True)
                    mk.klasor_ac(ROOT / "kapak_girdi")
                    return self._json({"ok": True})
                if body.get("ne") == "deneme_studio":
                    dn = CACHE.get("deneme")
                    if not dn:
                        raise mk.Hata("Deneme videosu yok.")
                    webbrowser.open(f"https://studio.youtube.com/video/{dn['id']}/edit")
                    return self._json({"ok": True})
                if body.get("ne") == "paket_temizle":
                    CACHE["paket"] = None
                    return self._json({"ok": True})
                if body.get("ne") == "baslik_sec":
                    mf = mk.CIKTI / re.sub(r"[^a-z0-9_]", "", str(body.get("slug", ""))) / "meta.json"
                    if not mf.exists():
                        raise mk.Hata("Paket bulunamadı.")
                    mt = json.loads(mf.read_text(encoding="utf-8"))
                    i = int(body.get("i", 0))
                    if not 0 <= i < len(mt.get("titles", [])):
                        raise mk.Hata("Geçersiz seçim.")
                    mt["title"] = mt["titles"][i]
                    mf.write_text(json.dumps(mt, indent=1), encoding="utf-8")
                    if CACHE.get("paket") and CACHE["paket"]["slug"] == mt["slug"]:
                        CACHE["paket"]["title"] = mt["title"]
                    return self._json({"ok": True})
                if body.get("ne") == "bekleyen_iptal":
                    mf = mk.CIKTI / re.sub(r"[^a-z0-9_]", "", str(body.get("slug", ""))) / "meta.json"
                    if mf.exists():
                        mt = json.loads(mf.read_text(encoding="utf-8"))
                        mt["done"] = "iptal"
                        mf.write_text(json.dumps(mt, indent=1), encoding="utf-8")
                    return self._json({"ok": True})
                if body.get("ne") == "hazir_kapat":
                    _hazir_temizle()
                    return self._json({"ok": True})
                LINK = {"gemini_anahtar": "https://aistudio.google.com/apikey",
                        "flow_ara": "https://www.google.com/search?q=Google+Flow+AI+video+generator",
                        "pinokio": "https://pinokio.co"}
                if body.get("ne") in LINK:
                    webbrowser.open(LINK[body["ne"]])
                    return self._json({"ok": True})
                if body.get("ne") in GC:
                    webbrowser.open(GC[body["ne"]])
                    return self._json({"ok": True})
                if body.get("ne") == "onizleme":
                    if not mk.PREVIEW.exists():
                        raise mk.Hata("Henüz önizleme yok. Önce 'Kanalımı düzelt'e bas.")
                    webbrowser.open(mk.PREVIEW.as_uri())
                    return self._json({"ok": True})
                if body.get("ne") == "klipler":
                    mk.KLIP.mkdir(exist_ok=True)
                    mk.klasor_ac(mk.KLIP)
                    return self._json({"ok": True})
                if body.get("ne") == "istem":
                    idea = mk.load_idea() or {}
                    return self._json({"ok": True, "metin": mk.hareket_istemi(idea.get("kind", "cabin"), idea.get("scene", ""), idea.get("effects"))})
                kl = Path(SON_HAZIR["klasor"]) if SON_HAZIR.get("klasor") else None
                ne_ = body.get("ne")
                if ne_ != "studio" and not (kl and kl.is_dir()):
                    raise mk.Hata("Henüz hazır bir video yok.")
                if ne_ == "klasor":
                    mk.klasor_ac(kl)
                elif ne_ == "studio":
                    try:
                        yt = _yt(False)
                    except Exception:
                        yt = None
                    webbrowser.open(mk.studio_url(yt) if yt else "https://studio.youtube.com")
                elif ne_ == "rapor":
                    return self._json({"ok": True, "metin": rapor_metni()})
                elif ne_ == "bilgi":
                    f = kl / "yukle_bilgileri.txt"
                    return self._json({"ok": True, "metin": f.read_text(encoding="utf-8")[:20000] if f.exists() else ""})
                else:
                    raise mk.Hata("Bilinmeyen istek.")
                return self._json({"ok": True})
            if p.path == "/api/durdur":
                STOP.set()
                try:
                    while True:
                        QUEUE.get_nowait()   # sıradaki işler de iptal
                except queue.Empty:
                    pass
                logla("⏹ Durdurma istendi: işlem birkaç saniyede durur.")
                return self._json({"ok": True})
            if p.path == "/api/ayar":
                mk.ayar_yaz(**{k: body[k] for k in body if k in mk.AYAR_VARSAYILAN})
                return self._json({"ok": True})
            if p.path == "/api/anahtar":
                if body.get("gemini", "").strip():
                    mk.save_gemini_key(body["gemini"])
                if body.get("freesound", "").strip():
                    mk.save_freesound_key(body["freesound"])
                return self._json({"ok": True})
            if p.path == "/api/telegram":
                tok = body.get("token", "").strip() or mk.telegram_ayar().get("token", "")
                if not tok:
                    raise mk.Hata("Önce bot anahtarını (token) yaz.")
                if body.get("islem") == "test":
                    ok = mk.bildir("✅ Enchanted Panel bağlantı testi başarılı.")
                    return self._json({"ok": ok, "mesaj": "Mesaj gönderildi." if ok else "Gönderilemedi."})
                mk.telegram_bagla(tok)
                mk.bildir("✅ Telegram bağlandı. Bundan sonra fikirleri ve video durumunu buraya yazarım.")
                return self._json({"ok": True, "mesaj": "Bağlandı."})
            self._json({"hata": "yok"}, 404)
        except mk.Hata as e:
            self._json({"hata": str(e)}, 400)
        except Exception as e:
            self._json({"hata": "Beklenmeyen hata: " + str(e)[:150]}, 500)


SAYFA = (ROOT / "panel.html").read_text(encoding="utf-8") if (ROOT / "panel.html").exists() else "<h1>panel.html bulunamadi</h1>"


def main():
    global PORT
    mk.GOR.mkdir(exist_ok=True)
    mk.KLIP.mkdir(exist_ok=True)
    mk.CIKTI.mkdir(exist_ok=True)
    mk.MUZIK.mkdir(exist_ok=True)
    srv = None
    for port in range(8765, 8775):
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", port), H)
            PORT = port
            break
        except OSError:
            continue
    if not srv:
        print("Port bulunamadi. Baska bir Enchanted paneli acik olabilir.")
        return
    threading.Thread(target=isci, daemon=True).start()
    threading.Thread(target=otomatik, daemon=True).start()
    threading.Thread(target=bekleyen_izci, daemon=True).start()
    threading.Thread(target=lambda: CACHE.update(gpu=mk.gpu_durumu()), daemon=True).start()
    url = f"http://127.0.0.1:{PORT}"
    print("=" * 56)
    print(" Enchanted Patron Paneli calisiyor.  BU PENCEREYI KAPATMA.")
    print(f" Bilgisayar: {url}")
    print(f" Telefon (ayni Wi-Fi): http://{yerel_ip()}:{PORT}   PIN: {PIN}")
    print("=" * 56)
    logla("Panel açıldı.")
    try:
        if not os.environ.get("ENCHANTED_YENIDEN"):
            webbrowser.open(url)
    except Exception:
        pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if any(a.startswith("--yeniden-optimize") or a.startswith("--geri-al") for a in sys.argv[1:]):
        sys.exit(mk.cli(sys.argv[1:]))   # komut satiri: kilidi acma / geri alma (panel acilmaz)
    try:
        main()
    except Exception:
        (ROOT / "hata.txt").write_text(traceback.format_exc(), encoding="utf-8")
        print(traceback.format_exc())
        input("Hata oluştu, hata.txt dosyasına yazıldı. Kapatmak için Enter'a bas...")
