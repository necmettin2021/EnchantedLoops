"""SEO Sefi: anahtar kelime onerisi, baslik/aciklama puani, etiket kurma, video SEO kontrol listesi.
Hicbir sey YouTube'a yazmaz. Sadece metin uretir/puanlar. Hata olursa program durmaz.
Elle deneme:  py seo.py "Rainy Cabin Fireplace"
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent / "seo_cache.json"
URL = "https://suggestqueries.google.com/complete/search"  # resmi DEGIL: Google degistirebilir/kapatabilir
GUN = 7 * 86400
FAYDA = re.compile(r"\b(sleep|study|focus|relax\w*|calm\w*|cozy|rest|unwind|work|read\w*|meditat\w*)\b", re.I)
CTA = re.compile(r"\bsubscribe\b", re.I)
VARYANT = {"cozy": "cosy", "ambience": "ambiance", "fireplace": "fire place", "study": "studying",
           "sleep": "sleeping", "relaxing": "relaxation"}


def _cache_oku():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cache_yaz(c):
    try:
        CACHE.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _ayikla(metin):
    """Cevaptan oneri listesini cikarir. JSON ya da JSONP olabilir; bozuksa []."""
    try:
        a, b = metin.find("["), metin.rfind("]")
        if a < 0 or b <= a:
            return []
        veri = json.loads(metin[a:b + 1])
        if not isinstance(veri, list) or len(veri) < 2 or not isinstance(veri[1], list):
            return []
        out = []
        for x in veri[1]:
            s = x[0] if isinstance(x, list) and x else x
            if isinstance(s, str) and s.strip():
                out.append(s.strip())
        return out
    except Exception:
        return []


def oneriler(kelime, hl="en", sure=6, getir=None):
    """YouTube arama onerileri. Ag yoksa/bozuksa onbellekten ya da [] doner. 'getir' sadece test icin."""
    kelime = kelime.strip().lower()
    if not kelime:
        return []
    c = _cache_oku()
    anahtar = f"{hl}|{kelime}"
    k = c.get(anahtar)
    if k and time.time() - k.get("t", 0) < GUN:
        return k["v"]
    try:
        if getir:
            metin = getir(kelime)
        else:
            q = urllib.parse.urlencode({"client": "firefox", "ds": "yt", "hl": hl, "q": kelime})
            rq = urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(rq, timeout=sure) as r:
                metin = r.read().decode("utf-8", "ignore")
        v = _ayikla(metin)
    except Exception:
        return k["v"] if k else []
    if v:
        c[anahtar] = {"t": time.time(), "v": v}
        _cache_yaz(c)
    return v


def anahtar_kelimeler(tema, ek=(), getir=None, adet=15):
    """Tema + ek tohumlar icin onerileri toplar, tekrarsiz, temayla ilgili olanlar once."""
    toplam, gorulen = [], set()
    for tohum in [tema, *ek]:
        for s in oneriler(tohum, getir=getir):
            if s.lower() not in gorulen:
                gorulen.add(s.lower())
                toplam.append(s)
    kok = {w for w in tema.lower().split() if len(w) > 3}
    toplam.sort(key=lambda s: -sum(w in s.lower() for w in kok))
    return toplam[:adet]


def baslik_puan(baslik, anahtar, ban=None):
    """0-100. Donus: (puan, [notlar])."""
    p, n = 0, []
    L = len(baslik)
    if 50 <= L <= 70:
        p += 25
    elif 40 <= L < 50 or 70 < L <= 80:
        p += 12
        n.append(f"uzunluk {L}: ideal 50-70")
    else:
        n.append(f"uzunluk {L}: ideal 50-70")
    a, b = baslik.lower(), anahtar.lower().strip()
    if b and a.startswith(b):
        p += 25
    elif b and b in a:
        p += 10
        n.append("ana anahtar kelime basta degil")
    else:
        n.append("ana anahtar kelime yok")
    if re.search(r"\b\d+(\.\d+)?\s*(hours?|hrs?|minutes?|mins?)\b", a):
        p += 15
    else:
        n.append("sure yok")
    if FAYDA.search(baslik):
        p += 15
    else:
        n.append("fayda/duygu kelimesi yok")
    buyuk = [w for w in re.findall(r"[A-Za-z]{4,}", baslik) if w.isupper()]
    if len(buyuk) < 2 and "!!" not in baslik:
        p += 10
    else:
        n.append("fazla BUYUK HARF/unlem")
    if not (ban and ban.search(baslik)):
        p += 10
    else:
        n.append("yasakli marka/karakter adi")
    return p, n


def aciklama_puan(aciklama, anahtar):
    """0-100. Donus: (puan, [notlar])."""
    p, n = 0, []
    b = anahtar.lower().strip()
    if b and b in aciklama[:150].lower():
        p += 30
    else:
        n.append("ilk 150 karakterde ana anahtar kelime yok")
    L = len(aciklama)
    if L >= 300:
        p += 20
    elif L >= 150:
        p += 10
        n.append("aciklama kisa")
    else:
        n.append("aciklama cok kisa")
    h = len(re.findall(r"(?<!\w)#\w+", aciklama))
    if 1 <= h <= 3:
        p += 20
    else:
        p += 5 if h else 0
        n.append(f"{h} hashtag: ideal 1-3")
    say = aciklama.lower().count(b) if b else 0
    if 1 <= say <= 4:
        p += 15
    elif say > 6:
        n.append("anahtar kelime fazla tekrar (spam gorunur)")
    if CTA.search(aciklama):
        p += 15
    else:
        n.append("abone ol cagrisi yok")
    return p, n


def _etiket_temizle(t):
    """Emoji/sembolleri at, bosluklari tek yap."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s&'-]|_", " ", str(t))).strip().lower()


def etiket_kur(anahtar, oneri=(), mevcut=(), sinir=450, kullanim=("sleep", "study")):
    """Birincil tam ifade + uzun kuyruk (oneriler) + yazim varyantlari + eldeki etiketler. Toplam <= sinir."""
    a = _etiket_temizle(anahtar)
    adaylar = [a] + ([f"{a} ambience"] if "ambience" not in a else []) + [f"{a} for {w}" for w in kullanim if w not in a]
    adaylar += [_etiket_temizle(s) for s in oneri]
    for k, v in VARYANT.items():
        if k in a:
            adaylar.append(a.replace(k, v))
    adaylar += [_etiket_temizle(t) for t in mevcut]
    out, gorulen, top = [], set(), 0
    for t in adaylar:
        if not t or t in gorulen or len(t) > 30:
            continue
        if top + len(t) + 1 > sinir:
            continue
        gorulen.add(t)
        out.append(t)
        top += len(t) + 1
    return out


def baslik_adaylari(tema, sure, kullanim, ban=None, sinir=70):
    """Eski videolar icin 70 karakteri asmayan, en yuksek puanli baslik. sure: '1 Hour' gibi ya da ''."""
    d = (sure + " ") if sure else ""
    aday = [f"{tema} | {d}Cozy Ambience for {kullanim}", f"{tema} | {d}for {kullanim}".replace("| for", "| Cozy Ambience for"),
            f"{d}of {tema} | Cozy Ambience" if d else f"{tema} | Cozy Ambience", f"{tema} | {d}Cozy Loop".strip(), tema]
    aday = [a.replace("  ", " ").strip() for a in aday]
    uygun = [a for a in aday if len(a) <= sinir] or [tema[:sinir]]
    return max(uygun, key=lambda a: baslik_puan(a, tema, ban)[0])


def video_seo_puani(snippet):
    """Mevcut bir videonun snippet'i icin kontrol listesi. Donus: {'puan', 'eksik'}."""
    ba = snippet.get("title", "")
    de = snippet.get("description", "")
    ke = " ".join(ba.split()[:3])
    bp, bn = baslik_puan(ba, ke)
    ap, an = aciklama_puan(de, ke)
    eksik = [f"baslik: {x}" for x in bn] + [f"aciklama: {x}" for x in an]
    puan = (bp + ap) * 0.7
    tags = snippet.get("tags") or []
    if len(tags) >= 8:
        puan += 10
    else:
        eksik.append(f"etiket az ({len(tags)})")
    for alan, ad in (("categoryId", "kategori"), ("defaultLanguage", "dil"), ("defaultAudioLanguage", "ses dili")):
        if snippet.get(alan):
            puan += 20 / 3
        else:
            eksik.append(f"{ad} bos")
    return {"puan": round(min(puan, 100)), "eksik": eksik}


def iyilestir(titles, desc, tags, tema, sure_etiketi, ban=None, getir=None):
    """Hazir baslik/aciklama/etiketi SEO'ya gore duzenler. Donus: (titles, desc, tags, rapor)."""
    oneri = anahtar_kelimeler(tema, getir=getir)
    puanli = sorted(titles, key=lambda t: -baslik_puan(t, tema, ban)[0])  # esitlikte sira korunur
    if desc[:150].lower().find(tema.lower()) < 0:
        desc = f"{tema}: {sure_etiketi.lower()} of seamless cozy ambience for study, sleep and relaxing.\n\n{desc}"
    yeni_tags = etiket_kur(tema, oneri, tags)
    bp, bn = baslik_puan(puanli[0], tema, ban)
    ap, an = aciklama_puan(desc, tema)
    return puanli, desc[:4900], yeni_tags, {"baslik_puan": bp, "baslik_not": bn, "aciklama_puan": ap,
                                           "aciklama_not": an, "oneri_sayisi": len(oneri)}


# ------------------------------------------------------------- yazim duzeni ve kalite kapisi
_KUCUK = {"a", "an", "the", "and", "or", "but", "nor", "for", "so", "yet", "of", "in", "on", "at", "to", "by", "with",
          "from", "as", "vs", "per", "via", "into", "over", "off", "up"}
_KISA = {"asmr": "ASMR", "bpm": "BPM", "dj": "DJ", "tv": "TV", "uk": "UK", "us": "US", "usa": "USA", "hd": "HD", "4k": "4K",
         "8k": "8K", "ai": "AI", "pc": "PC", "ii": "II", "iii": "III", "lofi": "Lofi", "lo-fi": "Lo-Fi", "fps": "FPS"}
_EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2190-\u21FF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200d]")


def _kelime_buyut(w, vurgu):
    m = re.match(r"^([^\w]*)(.*?)([^\w]*)$", w, re.U)
    pre, core, post = m.groups()
    if not core:
        return w
    low = core.lower()
    if low in _KISA:
        core = _KISA[low]
    elif "-" in core:
        core = "-".join(_kelime_buyut(x, True) for x in core.split("-"))
    elif core.isdigit() or re.fullmatch(r"\d+([.,]\d+)?[a-z]*", low):
        pass                                      # 10, 1hour, 4k: aynen
    elif re.search(r"[a-z][A-Z]", core):
        pass                                      # YouTube gibi ozel yazim: aynen
    elif low in _KUCUK and not vurgu:
        core = low
    else:
        core = core[0].upper() + core[1:].lower()
    return pre + core + post


def baslik_duzelt(t):
    """Ingilizce baslik yazim duzeni (Title Case): her kelime buyuk harfle baslar, kucuk baglaclar (of, for, and...) hari;
    ilk ve son kelime, ayirac (|, -, :) sonrasi kelime her zaman buyuk. Emoji temizlenir."""
    t = re.sub(r"\s+", " ", _EMOJI.sub("", t)).strip()
    parcalar = re.split(r"(\s[|•–—]\s|\s-\s|:\s)", t)
    out = []
    for i, p in enumerate(parcalar):
        if i % 2:                                  # ayirac
            out.append(p)
            continue
        ws = p.split(" ")
        son_parca = i >= len(parcalar) - 1
        out.append(" ".join(_kelime_buyut(w, j == 0 or (son_parca and j == len(ws) - 1)) for j, w in enumerate(ws)))
    return "".join(out).strip()


def aciklama_duzelt(d):
    """Her paragraf ve cumle buyuk harfle baslasin; tek basina 'i' -> 'I'. Hashtag ve link satirlarina dokunmaz."""
    satirlar = []
    for ln in d.replace("\r", "").split("\n"):
        s = ln.rstrip()
        if not s.strip() or s.lstrip().startswith("#") or "http" in s:
            satirlar.append(s)
            continue
        m = re.search(r"[^\W\d_]", s, re.U)
        if m:
            s = s[:m.start()] + s[m.start()].upper() + s[m.start() + 1:]
        s = re.sub(r"([.!?]\s+)([a-z])", lambda x: x.group(1) + x.group(2).upper(), s)
        s = re.sub(r"\bi\b(?!['\u2019])", "I", s)
        satirlar.append(s)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(satirlar)).strip()


def ilk_buyuk(t):
    """Cevrilmis basliklar icin: dilin kendi yazim kuralina dokunmadan sadece ilk harf buyuk."""
    t = re.sub(r"\s+", " ", _EMOJI.sub("", t)).strip()
    return t[:1].upper() + t[1:] if t and t[0].isalpha() else t


def kalite_kontrol(title, desc, tags, anahtar, dil_sayisi=0, min_dil=10):
    """SEO kalite kapisi: katı kontrol listesi. Donus: {'puan': 0-100, 'kontroller': [{'ad','tamam','kritik','not'}], 'kritik': [adlar]}"""
    a = (anahtar or "").lower().strip()
    tl = title.lower()
    hashtag = len(re.findall(r"(?<!\w)#\w+", desc))
    buyuk_kelime = [w for w in re.findall(r"[A-Za-z]{4,}", title) if w.isupper() and w.lower() not in _KISA]
    kontrol = [
        ("Başlık 30-70 karakter", 30 <= len(title) <= 70, True, f"{len(title)} karakter"),
        ("Başlık yazım düzeni (Başlık Biçimi)", title == baslik_duzelt(title), False, "her kelime büyük harfle başlamalı"),
        ("Ana anahtar kelime başlığın başında", bool(a) and (tl.startswith(a) or a in tl[:30]), True, f"'{a}'" if a else "anahtar kelime yok"),
        ("Başlıkta emoji / bağıran harf / çoklu ünlem yok", not _EMOJI.search(title) and not buyuk_kelime and "!!" not in title, True, ""),
        ("Açıklamanın ilk 150 karakterinde ana anahtar kelime", bool(a) and a in desc[:150].lower(), True, ""),
        ("Açıklama en az 300 karakter", len(desc) >= 300, False, f"{len(desc)} karakter"),
        ("Açıklama yazım düzeni (cümleler büyük harfle)", desc == aciklama_duzelt(desc), False, ""),
        ("1-3 hashtag", 1 <= hashtag <= 3, False, f"{hashtag} hashtag"),
        ("18-25 etiket, toplam ≤490 karakter, her biri ≤30", 18 <= len(tags) <= 25 and all(len(t) <= 30 for t in tags)
         and sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1) <= 490, False, f"{len(tags)} etiket"),
        (f"En az {min_dil} dilde çeviri", dil_sayisi >= min_dil, False, f"{dil_sayisi} dil"),
    ]
    liste = [{"ad": ad, "tamam": bool(ok), "kritik": kr, "not": nt} for ad, ok, kr, nt in kontrol]
    gecen = sum(1 for k in liste if k["tamam"])
    return {"puan": round(100 * gecen / len(liste)), "kontroller": liste, "kritik": [k["ad"] for k in liste if k["kritik"] and not k["tamam"]]}


if __name__ == "__main__":
    tema = " ".join(sys.argv[1:]) or "rainy cabin fireplace"
    o = anahtar_kelimeler(tema)
    print(f"'{tema}' icin YouTube onerileri ({len(o)}):")
    for s in o:
        print("  -", s)
    if not o:
        print("  (oneri gelmedi: internet yok olabilir ya da Google uc noktayi kapatmis olabilir)")
