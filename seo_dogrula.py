# -*- coding: utf-8 -*-
"""Kod seviyesinde SEO dogrulayici: Gemini'den BAGIMSIZ, agsiz, saf fonksiyonlar (birim testli).
Gecmeyen metin YouTube'a yazilmaz; hata metinleri Gemini'ye geri bildirim olarak verilir (Ingilizce)."""
import re
from difflib import SequenceMatcher

TITLE_MAX = 70
ETIKET_MAX_TOPLAM = 490
ETIKET_ADET = (18, 25)
BENZERLIK_ESIK = 0.60          # baska bir baslikla kelime benzerligi bunun ALTINDA olmali
ALLOWED_ACRONYMS = {"ASMR", "POV", "DIY", "TV", "UK", "US", "USA", "DJ", "AI"}

YASAK_KALIPLAR = [
    (r"\bfor\s+sleep\w*", "for Sleep"), (r"\bto\s+sleep\b", "to Sleep"), (r"\bto\s+relax\w*", "to Relax"),
    (r"\bfor\s+relax\w*", "for Relaxing"), (r"\bsleep\s*(?:&|and)\s*relax\w*", "Sleep & Relaxation"),
    (r"\brelaxing\s+music\b", "Relaxing Music"), (r"\bmeditat\w*", "Meditation"),
    (r"(?<!\w)4\s*k\b", "4K"), (r"\bhdr\b", "HDR"),
]
MARKALAR = ["disney", "pixar", "ghibli", "totoro", "harry potter", "hogwarts", "pokemon", "pokémon", "nintendo", "zelda", "minecraft",
            "marvel", "netflix", "starbucks", "lego", "hello kitty", "sanrio", "mario", "spotify"]
_EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2190-\u21FF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200d]")
_DURAK = {"the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from", "your", "is", "no"}
_SURE_KELIME = {"hour", "hours", "hr", "hrs", "minute", "minutes", "min", "mins", "second", "seconds", "sec", "secs"}
_BIRLESIK = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\s*(?:and\s+|&\s*)?(\d+)\s*(?:minutes?|mins?)\b", re.I)
_TEK = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*-?\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)\b", re.I)


def _norm_boslukla(t):
    return re.sub(r"\s+", " ", str(t)).strip()


def sure_cikar(title):
    """Basliktaki sure ifadeleri -> [(saniye, tur)] ; tur: 'saat' | 'dakika' | 'saniye'. '1 Hour 30 Minutes' tek ifade sayilir."""
    out, kaplanan = [], []
    for m in _BIRLESIK.finditer(title):
        out.append((float(m.group(1)) * 3600 + float(m.group(2)) * 60, "saat"))
        kaplanan.append(m.span())
    for m in _TEK.finditer(title):
        if any(a <= m.start() < b for a, b in kaplanan):
            continue
        n, b = float(m.group(1)), m.group(2).lower()
        if b.startswith("h"):
            out.append((n * 3600, "saat"))
        elif b.startswith("m"):
            out.append((n * 60, "dakika"))
        else:
            out.append((n, "saniye"))
    return out


def sure_etiketi(sure_sn):
    """Gercek sureden baslik etiketi: 24 -> '24 Seconds', 1800 -> '30 Minutes', 3600 -> '1 Hour', 4320 -> '1 Hour 12 Minutes'."""
    sure_sn = int(round(sure_sn))
    if sure_sn < 60:
        return f"{max(1, sure_sn)} Second" + ("" if sure_sn == 1 else "s")
    m = int(round(sure_sn / 60))
    if m < 55:
        return f"{m} Minute" + ("" if m == 1 else "s")
    h, r = divmod(m, 60)
    if r >= 57:
        h, r = h + 1, 0
    if r <= 3:
        return "1 Hour" if h == 1 else f"{h} Hours"
    return f"{h} Hour{'' if h == 1 else 's'} {r} Minutes"


def sure_hatalari(title, sure_sn):
    """Basliktaki sure gercek sureyle uyumlu mu? 60 sn altinda 'Hour/Min' yok; 60 sn ve ustunde sure yazilmis olmali."""
    hata, tokenlar = [], sure_cikar(title)
    if sure_sn < 60:
        if any(t in ("saat", "dakika") for _, t in tokenlar):
            hata.append(f"The video is only {int(sure_sn)} seconds long: the title must not contain Hour/Minute (use seconds or no duration).")
    elif not tokenlar:
        hata.append("The title must contain the real duration of the video (for example '1 Hour' or '45 Minutes').")
    for s, _t in tokenlar:
        tol = max(0.10 * sure_sn, 90 if sure_sn >= 1800 else 15)
        if abs(s - sure_sn) > tol:
            hata.append(f"The duration written in the title ({int(s // 60)} min) does not match the real length ({int(sure_sn // 60)} min {int(sure_sn % 60)} s).")
            break
    return hata


def kelimeler(t):
    """Benzerlik icin icerik kelimeleri: kucuk harf, baglac/sayi/sure kelimeleri atilir."""
    ws = re.findall(r"[^\W_]+(?:'[^\W_]+)?", str(t).lower())
    return {w for w in ws if w not in _DURAK and w not in _SURE_KELIME and not re.fullmatch(r"\d+(?:\.\d+)?", w)}


def benzerlik(a, b):
    """Kelime kumeleri Jaccard benzerligi (0-1)."""
    A, B = kelimeler(a), kelimeler(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def baslik_hatalari(title, sure_sn, mevcut_basliklar=()):
    t = _norm_boslukla(title)
    hata = []
    if len(t) > TITLE_MAX:
        hata.append(f"The title is {len(t)} characters; it must be at most {TITLE_MAX}.")
    if not t:
        return ["The title is empty."]
    low = t.lower()
    for rx, ad in YASAK_KALIPLAR:
        if re.search(rx, low):
            hata.append(f"The title contains the banned phrase '{ad}'. Remove it.")
    for m in MARKALAR:
        if re.search(r"\b" + re.escape(m) + r"\b", low):
            hata.append(f"The title contains a brand/character name ('{m}'). Remove it.")
    if _EMOJI.search(t):
        hata.append("The title contains an emoji. Remove it.")
    caps = [w for w in re.findall(r"\b[A-Z]{2,}\b", t) if w not in ALLOWED_ACRONYMS]
    if caps:
        hata.append("The title contains ALL-CAPS words (" + ", ".join(caps[:3]) + "). Use normal Title Case.")
    hata += sure_hatalari(t, sure_sn)
    if sure_sn >= 60 and "|" not in t:
        hata.append("Use the title format '<Scene and main keyword> | <real duration> <1-2 concrete details or theme>'.")
    for diger in mevcut_basliklar:
        s = benzerlik(t, diger)
        if s >= BENZERLIK_ESIK:
            hata.append(f"The title is too similar ({int(s * 100)}% shared words) to another title on the channel: '{str(diger)[:60]}'. "
                        f"Make it clearly different (under {int(BENZERLIK_ESIK * 100)}%) by using different scene details.")
            break
    return hata


def etiket_uzunluk(tags):
    """YouTube etiket uzunlugu: her etiket + (bosluklu etiketlerde tirnak icin 2) + aralardaki virgul."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def etiket_hatalari(tags, genel_etiketler=()):
    hata = []
    tl = [_norm_boslukla(t).lower() for t in tags]
    gorulen, tekrar = set(), []
    for t in tl:
        if t in gorulen:
            tekrar.append(t)
        gorulen.add(t)
    if tekrar:
        hata.append("Duplicate tags: " + ", ".join(sorted(set(tekrar))[:4]) + ". Every tag must be unique.")
    top = etiket_uzunluk([_norm_boslukla(t) for t in tags])
    if top > ETIKET_MAX_TOPLAM:
        hata.append(f"The tags total {top} characters (multi-word tags count +2 for quotes, +1 per comma); the limit is {ETIKET_MAX_TOPLAM}.")
    if not (ETIKET_ADET[0] <= len(tags) <= ETIKET_ADET[1]):
        hata.append(f"Use {ETIKET_ADET[0]}-{ETIKET_ADET[1]} tags (you gave {len(tags)}).")
    genel = {str(g).lower() for g in genel_etiketler}
    if any(t in genel for t in tl[:6]):
        hata.append("The first 6 tags must be specific to this video (scene, theme, subjects), not generic tags like 'cozy animation' or 'relaxing loop'.")
    return hata


def hashtagler(aciklama):
    """Aciklamadaki hashtagler (link iceren satirlar haric), sirayla, '#' olmadan."""
    out = []
    for ln in str(aciklama).splitlines():
        if "http" in ln:
            continue
        out += re.findall(r"(?<!\w)#(\w+)", ln)
    return out


def _tag_norm(h):
    s = re.sub(r"[^a-z0-9]", "", h.lower())
    return s.replace("cosy", "cozy").replace("ambiance", "ambience")


def ayni_konu(a, b):
    """Iki hashtag ayni konu / yazim varyanti mi? (cozy~cosy, ambience~ambiance, cabin~cabinambience)"""
    x, y = _tag_norm(a), _tag_norm(b)
    if not x or not y:
        return False
    if x == y:
        return True
    kisa, uzun = sorted((x, y), key=len)
    if len(kisa) >= 4 and kisa in uzun:
        return True
    return SequenceMatcher(None, x, y).ratio() >= 0.85


def hashtag_hatalari(aciklama, sure_sn):
    h = hashtagler(aciklama)
    hata = []
    if not (1 <= len(h) <= 3):
        hata.append(f"Use 1-3 hashtags at the end of the description (found {len(h)}).")
    for i in range(len(h)):
        for j in range(i + 1, len(h)):
            if ayni_konu(h[i], h[j]):
                hata.append(f"Hashtags #{h[i]} and #{h[j]} are the same topic / spelling variants; use hashtags about different topics.")
                return hata + _shorts(h, sure_sn)
    return hata + _shorts(h, sure_sn)


def _shorts(h, sure_sn):
    if sure_sn < 60 and "shorts" not in [x.lower() for x in h]:
        return ["The video is under 60 seconds: include the hashtag #Shorts."]
    return []


def dogrula(title, description, tags, sure_sn, mevcut_basliklar=(), genel_etiketler=()):
    """Donus: {'gecti': bool, 'hatalar': [Ingilizce mesajlar]}."""
    hatalar = baslik_hatalari(title, sure_sn, mevcut_basliklar) + etiket_hatalari(tags, genel_etiketler) + hashtag_hatalari(description, sure_sn)
    return {"gecti": not hatalar, "hatalar": hatalar}
