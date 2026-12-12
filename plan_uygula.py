"""Claude planini (claude_plani_*.json) YouTube kanalina GUVENLI uygular.

  py plan_uygula.py                  -> KURU CALISTIRMA (varsayilan): hicbir sey yazmaz, eski/yeni farki gosterir
  py plan_uygula.py --uygula         -> gercek uygulama (once yedek, sonra yaz, sonra tekrar okuyup dogrula)
  py plan_uygula.py --geri-al        -> yedekten eski haline dondurur (--kuru-calistir ile once onizleme)

Sadece baslik, aciklama ve etiket yazilir. Ceviriler (localizations), durum, gizlilik, kategori, dil: DEGISMEZ.
Silme, yukleme, gizlilik/durum degistirme YOKTUR. Tum ciktilar cikti/ klasorune yazilir.
"""
import sys

sys.dont_write_bytecode = True   # __pycache__ / .pyc birakma

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CIKTI = ROOT / "cikti"
KANAL_ID = "UCVPS3dFhPENr0Y42V977T2A"
VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YAZILABILIR = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
KOTA_NEDEN = ("quotaExceeded", "dailyLimitExceeded")
GECICI_403 = ("rateLimitExceeded", "userRateLimitExceeded")
uyku = time.sleep   # testlerde degistirilir


class KotaDoldu(Exception):
    pass


class GirisHatasi(Exception):
    pass


class VideoHata(Exception):
    pass


class BaslikKilitli(VideoHata):
    """YouTube 'Test ve Karsilastir' denemesi suruyor: baslik degistirilemez (aciklama/etiket degistirilebilir)."""


# ---------------------------------------------------------------- yardimcilar
def temizle_metin(s, n=300):
    """Hata metninden olasi gizli bilgileri siler (token, anahtar)."""
    s = str(s)
    s = re.sub(r"ya29\.[\w.\-]+", "[gizli]", s)
    s = re.sub(r"1//[\w.\-]+", "[gizli]", s)
    s = re.sub(r"(?i)(bearer|access_token|refresh_token|client_secret|api_key|key)[\"'=: ]+[\w.\-/]{12,}", r"\1=[gizli]", s)
    return " ".join(s.split())[:n]


def yaz_json(yol, obj):
    """Atomik yazim: yarim dosya kalmaz."""
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_name(yol.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, yol)


def oku_json(yol, varsayilan):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except Exception:
        return varsayilan


def simdi():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def temiz_artik():
    """Ana klasorde __pycache__, .pyc ve gecici dosya birakma."""
    for d in [ROOT, ROOT / "testler"]:
        if not d.exists():
            continue
        for p in list(d.glob("__pycache__")):
            shutil.rmtree(p, ignore_errors=True)
        for p in list(d.glob("*.pyc")) + list(d.glob("*.tmp")):
            try:
                p.unlink()
            except OSError:
                pass
    if CIKTI.exists():
        for p in CIKTI.rglob("*.tmp"):
            try:
                p.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------- dogrulama
def etiket_boyutu(tags):
    """YouTube sayimina yakin ve TEMKINLI: virgul dahil, bosluklu etiketlerde tirnaklar (2 karakter) dahil."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def plan_dogrula(v):
    """Ihlal listesi dondurur (bos = temiz)."""
    h = []
    if not isinstance(v, dict):
        return ["kayit sozluk degil"]
    vid, t, d, tg = v.get("id"), v.get("title"), v.get("description"), v.get("tags")
    if not isinstance(vid, str) or not VID_RE.match(vid):
        h.append("video kimligi gecersiz")
    if not isinstance(t, str) or not t.strip():
        h.append("baslik bos/gecersiz")
    elif len(t) > 70:
        h.append(f"baslik {len(t)} karakter (>70)")
    elif "\n" in t or "\r" in t:
        h.append("baslikta satir sonu var")
    if not isinstance(d, str):
        h.append("aciklama gecersiz")
    elif len(d.encode("utf-8")) > 5000:
        h.append(f"aciklama {len(d.encode('utf-8'))} bayt (>5000)")
    if not isinstance(tg, list) or not all(isinstance(x, str) and x.strip() for x in tg):
        h.append("etiketler gecersiz")
    elif etiket_boyutu(tg) > 490:
        h.append(f"etiketler {etiket_boyutu(tg)} karakter (>490)")
    if "zorla" in v and not isinstance(v["zorla"], bool):
        h.append("'zorla' true/false degil")
    for ad, deger in (("baslik", t), ("aciklama", d), ("etiket", " ".join(tg) if isinstance(tg, list) and all(isinstance(x, str) for x in tg) else "")):
        if isinstance(deger, str) and re.search(r"[<>]", deger):
            h.append(f"{ad}da '<' veya '>' var")
    return h


def _n(s):
    return (s or "").replace("\r\n", "\n").rstrip()


def _et(t):
    return " ".join(str(t).split()).casefold()


def etiket_esit(a, b):
    """YouTube etiketleri normalize eder (buyuk/kucuk harf, tekrar, siralama): bu farklar HATA sayilmaz."""
    return {_et(x) for x in (a or [])} == {_et(x) for x in (b or [])}


def etiket_fark(a, b):
    ea, eb = {_et(x) for x in (a or [])}, {_et(x) for x in (b or [])}
    return sorted(eb - ea), sorted(ea - eb)   # (eksik, fazla)


def beklenen(mev, plan):
    """Uygulandiktan sonra videonun sahip olmasi gereken (baslik, aciklama, etiketler). 'zorla' yoksa/false ise baslik DEGISMEZ."""
    baslik = plan["title"] if plan.get("zorla") is True else mev.get("title", "")
    return baslik, plan["description"], list(plan["tags"])


def yeni_snippet(mev, plan):
    """Mevcut snippet'in TUM yazilabilir alanlari korunur; sadece baslik/aciklama/etiket degisir."""
    if not mev.get("categoryId"):
        raise VideoHata("mevcut kategori (categoryId) okunamadi; guvenlik icin atlandi")
    sn = {k: mev[k] for k in YAZILABILIR if k in mev and mev[k] not in (None, "")}
    sn["title"], sn["description"], sn["tags"] = beklenen(mev, plan)
    return sn


def farklar(mev, bek):
    """Videonun mevcut hali ile beklenen arasindaki farkli alanlar."""
    f = []
    if mev.get("title", "") != bek[0]:
        f.append("baslik")
    if _n(mev.get("description", "")) != _n(bek[1]):
        f.append("aciklama")
    if not etiket_esit(mev.get("tags"), bek[2]):
        f.append("etiket")
    return f


# ---------------------------------------------------------------- API cagrisi (kota + yeniden deneme)
def _hata_ayrinti(e):
    st = None
    try:
        st = int(e.resp.status)
    except Exception:
        pass
    icerik = ""
    try:
        c = e.content
        icerik = c.decode("utf-8", "replace") if isinstance(c, bytes) else str(c)
    except Exception:
        icerik = str(e)
    neden = ""
    try:
        neden = json.loads(icerik)["error"]["errors"][0]["reason"]
    except Exception:
        for k in KOTA_NEDEN + GECICI_403 + ("forbidden", "authError"):
            if k in icerik:
                neden = k
                break
    return st, neden, icerik


def cagri(fn, deneme=3):
    """fn() calistirir. Kota dolu -> KotaDoldu (TEKRAR DENEMEZ). 5xx/429/ag hatasi/gecici 403 -> en fazla 3 deneme, ustel bekleme."""
    son = None
    for i in range(deneme):
        try:
            return fn()
        except Exception as e:
            st, neden, icerik = _hata_ayrinti(e)
            if neden in KOTA_NEDEN:
                raise KotaDoldu(neden)
            if st == 401:
                raise GirisHatasi("Google girisi gecersiz/suresi dolmus (401)")
            gecici = (st is not None and (st >= 500 or st == 429)) or (st == 403 and neden in GECICI_403) \
                or (st is None and isinstance(e, (OSError, TimeoutError, ConnectionError)))
            son = e
            if not gecici and "UPDATE_TITLE_NOT_ALLOWED" in (icerik or ""):
                raise BaslikKilitli("baslik Test ve Karsilastir denemesi nedeniyle degistirilemez")
            if not gecici:
                raise VideoHata(f"YouTube hatasi {st or ''} {neden}: {temizle_metin(icerik or e)}".strip())
            if i < deneme - 1:
                uyku(2 ** (i + 1))
    st, neden, icerik = _hata_ayrinti(son)
    raise VideoHata(f"gecici hata {deneme} denemede de surdu ({st or ''} {neden}): {temizle_metin(icerik or son)}")


# ---------------------------------------------------------------- yedek / ilerleme
def yedek_dosyasi():
    return CIKTI / "yedek" / (dt.date.today().isoformat() + ".json")


def yedek_yaz(vid, sn):
    """DEGISIKLIKTEN ONCE videonun mevcut halini yazar. Ayni gun ayni video icin ILK (orijinal) kayit korunur."""
    f = yedek_dosyasi()
    d = oku_json(f, {})
    if vid in d:
        return
    d[vid] = {**{k: sn.get(k) for k in YAZILABILIR if k in sn}, "kaydedildi": simdi()}
    d[vid].setdefault("tags", [])
    yaz_json(f, d)


def yedekleri_oku(dosya=None):
    """Her video icin EN ESKI yedek kaydi (plan oncesi orijinal)."""
    fs = [Path(dosya)] if dosya else sorted((CIKTI / "yedek").glob("*.json"))
    out = {}
    for f in fs:
        for vid, o in oku_json(f, {}).items():
            out.setdefault(vid, o)
    return out


def ilerleme_yukle(sha):
    p = oku_json(CIKTI / "ilerleme.json", {})
    if p.get("plan_sha") != sha:
        p = {"plan_sha": sha, "videolar": {}, "kota_doldu": None}
    return p


# ---------------------------------------------------------------- video okuma
def videolari_oku(yt, idler):
    """{id: snippet}. 50'serli gruplar, 1 birim."""
    out = {}
    for i in range(0, len(idler), 50):
        parca = idler[i:i + 50]
        r = cagri(lambda: yt.videos().list(part="snippet", id=",".join(parca)).execute())
        for it in r.get("items", []):
            out[it["id"]] = it["snippet"]
    return out


def tek_oku(yt, vid):
    r = cagri(lambda: yt.videos().list(part="snippet", id=vid).execute())
    it = r.get("items") or []
    if not it:
        raise VideoHata("video tekrar okunamadi")
    return it[0]["snippet"]


def oku_bekle(yt, vid, bek):
    """Tekrar okur; fark varsa YouTube'un guncellemesi icin kisa bekleyip (4 sn, 8 sn) tekrar okur (okuma 1 birim, yazma 50)."""
    f = []
    for bekle in (0, 4, 8):
        if bekle:
            uyku(bekle)
        f = farklar(tek_oku(yt, vid), bek)
        if not f:
            return []
    return f


def yaz_ve_dogrula(yt, vid, govde_sn, bek, mev_baslik):
    """update -> tekrar oku -> karsilastir. Farkliysa bir kez daha YAZAR. Test&Karsilastir kilidi varsa baslik DEGISMEDEN aciklama+etiket yazilir.
    Doner: (tamam_mi, farkli_alanlar, baslik_kilitli_mi)."""
    kilitli = False
    f = []
    for _ in range(2):
        try:
            cagri(lambda: yt.videos().update(part="snippet", body={"id": vid, "snippet": govde_sn}).execute())
        except BaslikKilitli:
            if kilitli:
                raise
            kilitli = True
            govde_sn = dict(govde_sn, title=mev_baslik)
            bek = (mev_baslik, bek[1], bek[2])
            cagri(lambda: yt.videos().update(part="snippet", body={"id": vid, "snippet": govde_sn}).execute())
        f = oku_bekle(yt, vid, bek)
        if not f:
            return True, [], kilitli
    return False, f, kilitli


def fark_ayrinti(mev, bek):
    """Hata raporu icin: hangi etiketler eksik/fazla, baslik nasil."""
    s = []
    e, fz = etiket_fark(mev.get("tags"), bek[2])
    if e or fz:
        s.append(f"etiket eksik: {', '.join(e)[:120] or '-'} | fazla: {', '.join(fz)[:120] or '-'}")
    if mev.get("title", "") != bek[0]:
        s.append(f"baslik simdi: '{kisa(mev.get('title', ''), 60)}'")
    if _n(mev.get("description", "")) != _n(bek[1]):
        s.append(f"aciklama {len((mev.get('description') or '').encode())} bayt (plan {len(bek[1].encode())})")
    return "; ".join(s)


# ---------------------------------------------------------------- ana is
def kisa(s, n=60):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def fark_metni(mev, bek, uzun=False):
    p = []
    if mev.get("title", "") != bek[0]:
        p.append(f"baslik: '{mev.get('title', '')}' -> '{bek[0]}'" if uzun else f"baslik: '{kisa(mev.get('title', ''), 40)}' -> '{kisa(bek[0], 40)}'")
    if _n(mev.get("description", "")) != _n(bek[1]):
        a, b = len((mev.get("description") or "").encode()), len(bek[1].encode())
        p.append(f"aciklama: {a}->{b} bayt")
    if not etiket_esit(mev.get("tags"), bek[2]):
        eski, yeni = set(mev.get("tags") or []), set(bek[2])
        ek = f"+{len(yeni - eski)} -{len(eski - yeni)}"
        if uzun:
            ek += f" (eklenen: {', '.join(sorted(yeni - eski))[:200]} | cikan: {', '.join(sorted(eski - yeni))[:200]})"
        p.append("etiket: " + ek)
    return "; ".join(p)


def yeni_rapor(mod):
    return {"mod": mod, "zaman": simdi(), "tamam": [], "kismi": [], "ayni": [], "atlanan": [], "hata": [], "degisecek": [], "kota": False, "notlar": []}


def rapor_yaz(r, plan_adi, toplam):
    L = ["ENCHANTED LOOPS - PLAN UYGULAMA RAPORU", f"Zaman: {r['zaman']}   Mod: {r['mod']}", f"Plan: {plan_adi} ({toplam} video)", ""]
    if r["mod"].startswith("KURU"):
        L.append(f"OZET: degisecek {len(r['degisecek'])} | zaten ayni {len(r['ayni'])} | atlanan {len(r['atlanan'])}. HICBIR SEY YAZILMADI.")
    else:
        L.append(f"OZET: guncellenen {len(r['tamam'])} | kismi {len(r['kismi'])} | zaten ayni {len(r['ayni'])} | atlanan {len(r['atlanan'])} | hatali {len(r['hata'])}")
    if r["kota"]:
        L.append("KOTA DOLDU: islem durduruldu, ilerleme kaydedildi. Turkiye saatiyle yaklasik 10:00'dan sonra ayni komutu tekrar calistir (kalan videolardan devam eder).")
    for ad, anahtar in (("DEGISECEK", "degisecek"), ("GUNCELLENEN (dogrulandi)", "tamam"), ("KISMI (baslik kilitli: Test ve Karsilastir)", "kismi"), ("ZATEN AYNI", "ayni"), ("ATLANAN", "atlanan"), ("HATALI", "hata")):
        if r[anahtar]:
            L.append("")
            L.append(f"{ad}:")
            L += [f"  {x}" for x in r[anahtar]]
    if r["notlar"]:
        L.append("")
        L.append("NOTLAR:")
        L += [f"  {x}" for x in r["notlar"]]
    (CIKTI).mkdir(parents=True, exist_ok=True)
    tmp = CIKTI / "rapor.txt.tmp"
    tmp.write_text("\n".join(L) + "\n", encoding="utf-8")
    os.replace(tmp, CIKTI / "rapor.txt")
    return L


def bitir(r, plan_adi, toplam, kod):
    r["satirlar"] = rapor_yaz(r, plan_adi, toplam)
    return r, kod


def kanal_dogrula(yt):
    r = cagri(lambda: yt.channels().list(part="id", mine=True).execute())
    idler = [x.get("id") for x in r.get("items", [])]
    if KANAL_ID not in idler:
        raise VideoHata(f"Baglanilan Google hesabinin kanali ({', '.join(map(str, idler)) or 'bulunamadi'}) hedef kanal {KANAL_ID} DEGIL. Hicbir sey yazilmadi.")


def calistir(yt, plan_yolu, mod, yedek_dosya=None, kanal_raporu=None):
    """mod: 'kuru' | 'uygula' | 'geri'. Doner (rapor_sozlugu, cikis_kodu)."""
    CIKTI.mkdir(parents=True, exist_ok=True)
    geri = mod == "geri"
    dry = mod in ("kuru", "geri_kuru")
    ad = {"kuru": "KURU CALISTIRMA", "uygula": "UYGULA", "geri": "GERI AL", "geri_kuru": "KURU CALISTIRMA (geri al onizleme)"}[mod]
    r = yeni_rapor(ad)
    # ---- plan / yedek kaynagi
    if geri or mod == "geri_kuru":
        hedefler = {}
        for vid, o in yedekleri_oku(yedek_dosya).items():
            if not o.get("title") or not o.get("categoryId"):
                r["atlanan"].append(f"{vid} | yedek kaydi eksik")
                continue
            hedefler[vid] = {"id": vid, "title": o["title"], "description": o.get("description", ""), "tags": o.get("tags") or [], "zorla": True}
        sha = "geri"
        plan_adi = "yedek"
        if not hedefler:
            r["notlar"].append("Yedek bulunamadi: once --uygula calistirilmis olmali (cikti/yedek/).")
            return bitir(r, plan_adi, 0, 1)
        liste = list(hedefler.values())
    else:
        ham = Path(plan_yolu).read_bytes()
        sha = hashlib.sha256(ham).hexdigest()[:16]
        try:
            veri = json.loads(ham.decode("utf-8-sig"))
            liste = veri["videolar"]
            assert isinstance(liste, list)
        except Exception:
            r["notlar"].append("Plan dosyasi okunamadi veya biçimi yanlis ({\"videolar\": [...]} bekleniyor). Hicbir sey yazilmadi.")
            return bitir(r, Path(plan_yolu).name, 0, 5)
        plan_adi = Path(plan_yolu).name
    # ---- plan dogrulama (ihlalli video atlanir)
    gecerli, gorulen = [], set()
    for v in liste:
        h = plan_dogrula(v)
        vid = v.get("id") if isinstance(v, dict) else None
        if not h and vid in gorulen:
            h = ["planda tekrar eden video"]
        if h:
            r["atlanan"].append(f"{vid} | plan ihlali: {'; '.join(h)}")
            continue
        gorulen.add(vid)
        gecerli.append(v)
    toplam = len(liste)
    # ---- kanal ve video okuma
    try:
        kanal_dogrula(yt)
        mevcut = videolari_oku(yt, [v["id"] for v in gecerli])
    except KotaDoldu:
        r["kota"] = True
        return bitir(r, plan_adi, toplam, 4)
    except GirisHatasi as e:
        r["notlar"].append(f"{e}. Panel > Kurulum'dan Google'a yeniden baglan.")
        return bitir(r, plan_adi, toplam, 2)
    except VideoHata as e:
        r["notlar"].append(str(e))
        return bitir(r, plan_adi, toplam, 3)
    prog = ilerleme_yukle(sha) if not dry else {"videolar": {}}
    if geri:
        sha = "geri"
        prog = {"plan_sha": "geri", "videolar": {}, "kota_doldu": None}
        try:   # geri almadan once mevcut hali ayrica sakla
            yaz_json(CIKTI / "yedek_geri_al_oncesi" / (dt.date.today().isoformat() + ".json"),
                     {vid: {k: sn.get(k) for k in YAZILABILIR if k in sn} for vid, sn in mevcut.items()})
        except Exception as e:
            r["notlar"].append("Geri alma oncesi anlik yedek yazilamadi, islem YAPILMADI: " + temizle_metin(e))
            return bitir(r, plan_adi, toplam, 1)
    kaydet = (not dry) and (not geri)
    cikis = 0
    for v in gecerli:
        vid = v["id"]
        sn = mevcut.get(vid)
        if sn is None:
            r["atlanan"].append(f"{vid} | video bulunamadi (silinmis veya bu hesaba ait degil)")
            continue
        if sn.get("channelId") != KANAL_ID:
            r["atlanan"].append(f"{vid} | video bu kanala ait degil, dokunulmadi")
            continue
        baslik = kisa(sn.get("title", ""), 50)
        try:
            bek = beklenen(sn, v)
            if not farklar(sn, bek):
                r["ayni"].append(f"{vid} | {baslik}")
                prog["videolar"][vid] = {"durum": "ayni", "zaman": simdi()}
                continue
            if dry:
                r["degisecek"].append(f"{vid} | {fark_metni(sn, bek, uzun=True)}")
                continue
            govde = yeni_snippet(sn, v)
            if not geri:
                yedek_yaz(vid, sn)   # YAZMADAN ONCE
            tamam, fa, kilit = yaz_ve_dogrula(yt, vid, govde, bek, sn.get("title", ""))
            if kilit:
                bek = (sn.get("title", ""), bek[1], bek[2])
            if tamam and kilit:
                r["kismi"].append(f"{vid} | {baslik} | baslik Test&Karsilastir denemesi nedeniyle DEGISMEDI (aciklama+etiket yazildi); deneme bitince tekrar calistir")
                prog["videolar"][vid] = {"durum": "kismi", "zaman": simdi()}
            elif tamam:
                r["tamam"].append(f"{vid} | {baslik} | {fark_metni(sn, bek)}")
                prog["videolar"][vid] = {"durum": "tamam", "zaman": simdi()}
            else:
                son = tek_oku(yt, vid)
                r["hata"].append(f"{vid} | yazildi ama okununca plana esit degil ({', '.join(fa)}) | {fark_ayrinti(son, bek)}")
                prog["videolar"][vid] = {"durum": "hata", "neden": "dogrulama farki: " + ",".join(fa), "zaman": simdi()}
                cikis = 1
        except KotaDoldu:
            r["kota"] = True
            prog["kota_doldu"] = simdi()
            r["notlar"].append(f"Kota {vid} videosunda doldu; bu video ve sonrakilerine dokunulmadi.")
            if kaydet:
                yaz_json(CIKTI / "ilerleme.json", prog)
            return bitir(r, plan_adi, toplam, 4)
        except GirisHatasi as e:
            r["notlar"].append(f"{e}. Panel > Kurulum'dan Google'a yeniden baglan.")
            if kaydet:
                yaz_json(CIKTI / "ilerleme.json", prog)
            return bitir(r, plan_adi, toplam, 2)
        except VideoHata as e:
            r["hata"].append(f"{vid} | {temizle_metin(e)}")
            prog["videolar"][vid] = {"durum": "hata", "neden": temizle_metin(e, 160), "zaman": simdi()}
            cikis = 1
        if kaydet:
            yaz_json(CIKTI / "ilerleme.json", prog)   # her videodan sonra: kaldigi yerden devam
    if kaydet:
        prog["kota_doldu"] = None
        yaz_json(CIKTI / "ilerleme.json", prog)
    # ---- kanal raporunu yenile ve 'eksikler' kontrolu (sadece gercek uygulamada)
    if mod == "uygula" and kanal_raporu is not None and (r["tamam"] or r["ayni"] or r["kismi"]):
        try:
            for satir in kanal_raporu([v["id"] for v in gecerli]):
                r["notlar"].append(satir)
        except KotaDoldu:
            r["notlar"].append("Kanal raporu yenilenemedi: kota doldu. Sonra tekrar calistir.")
        except Exception as e:
            r["notlar"].append("Kanal raporu yenilenemedi: " + temizle_metin(e))
    return bitir(r, plan_adi, toplam, cikis)


def kanal_raporu_kontrol(yt):
    """kanal_raporu.json'u yeniler; plandaki videolarin 'eksikler' alaninin bos olup olmadigini dondurur (satir listesi)."""
    import makine as mk
    def ic(idler):
        _, rap = mk.kanal_raporu_yaz(yt, mk.load_state(), resim=False)
        satirlar = {x["id"]: x for x in rap.get("videolar", [])}
        bos = [i for i in idler if i in satirlar and not satirlar[i].get("eksikler")]
        dolu = {i: satirlar[i]["eksikler"] for i in idler if i in satirlar and satirlar[i].get("eksikler")}
        yok = [i for i in idler if i not in satirlar]
        out = [f"kanal_raporu.json guncellendi. 'eksikler' bos olan video: {len(bos)}/{len(idler)}."]
        if dolu:
            sayim = {}
            for liste in dolu.values():
                for e in liste:
                    sayim[str(e)] = sayim.get(str(e), 0) + 1
            out.append("Kalan eksik turleri (video sayisi): " + "; ".join(f"{k} x{n}" for k, n in sorted(sayim.items(), key=lambda x: -x[1])))
            out.append("(Bu plan sadece baslik/aciklama/etiket yazar; 'ses dili' gibi alanlara dokunmaz.)")
            out += [f"{i}: {', '.join(map(str, e))}" for i, e in dolu.items()]
        if yok:
            out.append("Raporda bulunamayan: " + ", ".join(yok))
        return out
    return ic


def kisa_ozet(r, n=8):
    """Konsola kisa ozet; tam ayrinti cikti/rapor.txt icinde."""
    L = r["satirlar"][:2]
    L.append(next((s for s in r["satirlar"] if s.startswith("OZET")), ""))
    if r["kota"]:
        L.append(next((s for s in r["satirlar"] if s.startswith("KOTA")), "KOTA DOLDU."))
    for ad, k in (("Degisecek (ilk 3)", "degisecek"), ("Kismi (baslik kilitli)", "kismi"), ("Atlanan", "atlanan"), ("Hatali", "hata")):
        if r[k]:
            lim = 3 if k == "degisecek" else n
            L.append(f"{ad}:")
            L += ["  " + kisa(x, 160) for x in r[k][:lim]]
            if len(r[k]) > lim:
                L.append(f"  ... ve {len(r[k]) - lim} tane daha (rapor.txt)")
    for x in r["notlar"][:3]:
        L.append("Not: " + kisa(x, 220))
    return L


def bul_plan(arg):
    if arg:
        return Path(arg)
    adaylar = sorted(ROOT.glob("claude_plani*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return adaylar[0] if adaylar else ROOT / "claude_plani.json"


def main(argv=None, yt=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Claude planini kanala guvenli uygular.")
    ap.add_argument("--plan", help="plan dosyasi (varsayilan: en yeni claude_plani*.json)")
    ap.add_argument("--uygula", action="store_true", help="gercekten YouTube'a yaz (yoksa kuru calistirma)")
    ap.add_argument("--kuru-calistir", action="store_true", help="hicbir sey yazma, farki goster (varsayilan)")
    ap.add_argument("--geri-al", action="store_true", help="cikti/yedek/ icindeki orijinallere dondur")
    ap.add_argument("--yedek", help="geri alma icin belirli bir yedek dosyasi")
    a = ap.parse_args(argv)
    try:
        if a.geri_al:
            mod = "geri_kuru" if a.kuru_calistir else "geri"
        else:
            mod = "uygula" if (a.uygula and not a.kuru_calistir) else "kuru"
        plan = bul_plan(a.plan)
        if mod in ("kuru", "uygula") and not plan.exists():
            print(f"Plan dosyasi bulunamadi: {plan}")
            return 5
        if yt is None:
            import makine as mk
            yt = mk.youtube(False)
            if yt is None:
                print("Google'a bagli degilsin (token yok/gecersiz). Paneli ac: Kurulum > Google'a baglan. Hicbir sey yazilmadi.")
                return 2
        kr = kanal_raporu_kontrol(yt) if mod == "uygula" else None
        r, kod = calistir(yt, plan, mod, a.yedek, kr)
        satirlar = r.get("satirlar", [])
        for s in kisa_ozet(r):
            print(s)
        print(f"\nTam rapor: {CIKTI / 'rapor.txt'}")
        if mod == "kuru":
            print("Kuru calistirma: HICBIR SEY YAZILMADI. Gercek uygulama icin: py plan_uygula.py --uygula")
        return kod
    except Exception as e:
        print("Beklenmeyen hata:", temizle_metin(e))
        return 1
    finally:
        temiz_artik()


if __name__ == "__main__":
    sys.exit(main())
