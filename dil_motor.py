# -*- coding: utf-8 -*-
"""Akilli dil motoru: hangi dillere ceviri yapilacagini PARA ve IZLEYICI verisine gore secer.

Mantik:  dil_skoru = toplam( ulkenin izleyici payi  x  ulkenin reklam geliri agirligi (RPM)  x  o ulkede o dili konusanlarin payi )
- Izleyici payi: (1) kanalinin GERCEK son 90 gun izleyici ulkeleri (YouTube Analytics izni verirsen), yoksa (2) benzer rahatlama/uyku/ambiyans
  kanallarinin tahmini izleyici dagilimi (ABD ~%50-58, Ingiltere ~%15-19, Kanada ~%11-13, Avustralya ~%6-9, Almanya ~%5-8).
- RPM agirligi: 2026 yayinlanmis tahminlerin ORTAK SIRALAMASI (kaynaklar farkli rakam verir; mutlak dolar degil, sira onemli):
  Avustralya/ABD/Kanada/Yeni Zelanda/Isvicre/Norvec/Danimarka/Ingiltere en ustte; Almanya, Hollanda, Isvec, Finlandiya, Avusturya sonra;
  Fransa, Japonya, Guney Kore, Korfez, Italya, Ispanya orta; Brezilya, Meksika, Polonya, Turkiye dusuk; Hindistan, Endonezya, Filipinler cok dusuk.
Ingilizce zaten kaynak dil: hedef sadece ceviri dilleridir.
"""
import datetime as dt
import json
import time
from pathlib import Path

ROOT = Path(__file__).parent
SC_AN = "https://www.googleapis.com/auth/yt-analytics.readonly"

KAYNAKLAR = [
    "theloops.live/tools/earnings-by-country (2026)", "instantmonetize.com/blog/youtube-rpm-by-country-and-niche (2026)",
    "milx.app/en/cases/in-what-countries-cpm-are-the-highest (2026)", "ytmoneycalculator.com/blog/youtube-cpm-rates-by-country (2026)",
    "sozee.ai/resources/youtube-earnings-by-country (Dynamoi 2026)", "videodubbing.com/blog/post/youtube-rpm-earnings-per-1000-views-by-country-2026",
    "outlierkit.com kanal analizleri: benzer uyku/ambiyans kanallarinin tahmini izleyici dagilimi",
    "developers.google.com/youtube/data/reference/rest/v3/videos/update (API'nin degistirebildigi alanlar)",
]

# ulke: (RPM agirligi 0-1 [ortak siralama], {dil: o ulkede o dili kullananlarin tahmini payi})  -- Ingilizce haric
ULKE = {
    "US": (1.00, {"es": 0.13}), "AU": (1.00, {"zh-CN": 0.03}), "CA": (0.85, {"fr": 0.21}), "NZ": (0.80, {}), "GB": (0.75, {"pl": 0.02}),
    "IE": (0.65, {"pl": 0.03}), "CH": (0.80, {"de": 0.62, "fr": 0.23, "it": 0.08}), "NO": (0.80, {"no": 0.93}), "DK": (0.80, {"da": 0.93}),
    "IS": (0.60, {"is": 0.93}), "FI": (0.65, {"fi": 0.88, "sv": 0.05}), "SE": (0.60, {"sv": 0.92}), "DE": (0.60, {"de": 0.92, "tr": 0.03, "ru": 0.02}),
    "NL": (0.55, {"nl": 0.94}), "AT": (0.55, {"de": 0.92}), "LU": (0.60, {"fr": 0.40, "de": 0.30, "pt": 0.15}), "BE": (0.50, {"nl": 0.59, "fr": 0.40}),
    "SG": (0.50, {"zh-CN": 0.50, "ms": 0.13}), "FR": (0.40, {"fr": 0.94}), "JP": (0.40, {"ja": 0.98}), "IL": (0.40, {"he": 0.85, "ar": 0.10, "ru": 0.10}),
    "KR": (0.35, {"ko": 0.98}), "AE": (0.35, {"ar": 0.55, "hi": 0.10}), "QA": (0.35, {"ar": 0.60}), "KW": (0.30, {"ar": 0.75}), "SA": (0.30, {"ar": 0.90}),
    "IT": (0.35, {"it": 0.93}), "ES": (0.30, {"es": 0.90}), "HK": (0.35, {"zh-TW": 0.90}), "TW": (0.30, {"zh-TW": 0.98}), "PT": (0.25, {"pt": 0.95}),
    "PL": (0.20, {"pl": 0.95}), "CZ": (0.20, {"cs": 0.95}), "GR": (0.20, {"el": 0.95}), "HU": (0.18, {"hu": 0.95}), "RO": (0.15, {"ro": 0.92}),
    "BR": (0.20, {"pt": 0.97}), "MX": (0.12, {"es": 0.98}), "AR": (0.10, {"es": 0.97}), "CO": (0.10, {"es": 0.98}), "CL": (0.12, {"es": 0.98}),
    "TR": (0.10, {"tr": 0.97}), "RU": (0.06, {"ru": 0.90}), "UA": (0.08, {"uk": 0.80, "ru": 0.20}), "IN": (0.08, {"hi": 0.40, "bn": 0.08}),
    "ID": (0.08, {"id": 0.90}), "VN": (0.08, {"vi": 0.92}), "TH": (0.10, {"th": 0.92}), "PH": (0.10, {"fil": 0.50}), "MY": (0.12, {"ms": 0.60, "zh-CN": 0.22}),
    "BD": (0.05, {"bn": 0.95}), "IR": (0.05, {"fa": 0.90}), "EG": (0.07, {"ar": 0.95}),
}
# Benzer uyku/ambiyans/cozy kanallarin tahmini izleyici dagilimi (OutlierKit tahminleri; YouTube Analytics DEGIL). Kuyruk kismi tahmin.
ONCEL = {"US": .50, "GB": .15, "CA": .10, "AU": .07, "DE": .06, "IE": .008, "NZ": .006, "NL": .008, "SE": .006, "NO": .005, "DK": .005, "FI": .004,
         "CH": .005, "AT": .005, "BE": .004, "FR": .012, "ES": .008, "IT": .007, "MX": .012, "BR": .012, "PL": .008, "TR": .006, "JP": .008, "KR": .006,
         "IN": .010, "SG": .004, "AE": .003, "IL": .003, "PT": .004, "ID": .004, "PH": .006}


def _norm(d):
    t = sum(d.values()) or 1.0
    return {k: v / t for k, v in d.items()}


def analitik_servis():
    """Ayri izin dosyasi (token_analitik.json): mevcut Google girisine DOKUNMAZ. Yoksa None."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        tok = ROOT / "token_analitik.json"
        if not tok.exists():
            return None
        cr = Credentials.from_authorized_user_file(str(tok), [SC_AN])
        if not cr.valid:
            if cr.refresh_token:
                cr.refresh(Request())
                tok.write_text(cr.to_json(), encoding="utf-8")
            else:
                return None
        return build("youtubeAnalytics", "v2", credentials=cr, cache_discovery=False)
    except Exception:
        return None


def analitik_baglan(log=print):
    """Tarayicida ayri bir izin ister (sadece izleyici istatistigi OKUMA). Mevcut girisi bozmaz."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    cs = ROOT / "client_secret.json"
    if not cs.exists():
        raise RuntimeError("client_secret.json yok: once Google'a bagla.")
    log("Tarayicida izin sayfasi acildi: hesabini sec ve 'izin ver' (en cok 5 dk beklerim)...")
    flow = InstalledAppFlow.from_client_secrets_file(str(cs), [SC_AN])
    try:
        cr = flow.run_local_server(port=0, timeout_seconds=300)
    except TypeError:
        cr = flow.run_local_server(port=0)
    (ROOT / "token_analitik.json").write_text(cr.to_json(), encoding="utf-8")


def ulke_dagilimi(gun=90):
    """Kanalinin GERCEK izleyici ulkeleri (son N gun) -> {ulke: pay}. Izin/API yoksa (None, neden)."""
    an = analitik_servis()
    if not an:
        return None, "Analitik izni verilmemis"
    try:
        bit = dt.date.today() - dt.timedelta(days=1)
        r = an.reports().query(ids="channel==MINE", startDate=str(bit - dt.timedelta(days=gun)), endDate=str(bit),
                               metrics="views", dimensions="country", sort="-views", maxResults=40).execute()
        rows = r.get("rows") or []
        top = sum(x[1] for x in rows)
        if top < 200:
            return None, f"Veri az (son {gun} gunde sadece {int(top)} izlenme): arastirma onceligi kullaniliyor"
        return {x[0]: x[1] / top for x in rows}, ""
    except Exception as e:
        s = str(e)
        if "accessNotConfigured" in s or "has not been used" in s:
            return None, "YouTube Analytics API projede kapali: console.cloud.google.com > API'ler > 'YouTube Analytics API' > Etkinlestir"
        return None, "Analitik okunamadi: " + s[:120]


def pay_al(state):
    """(pay, kaynak_aciklama). Gercek veri en fazla 14 gun eski ise %70 gercek + %30 onsel."""
    k = (state or {}).get("ulke_dagilimi") or {}
    if k.get("d") and time.time() - k.get("t", 0) < 14 * 86400:
        g, o = _norm(k["d"]), _norm(ONCEL)
        tum = {c: 0.7 * g.get(c, 0) + 0.3 * o.get(c, 0) for c in set(g) | set(o)}
        return _norm(tum), "kanalinin GERCEK izleyici ulkeleri (son 90 gun) + arastirma onceligi"
    return _norm(ONCEL), "arastirma onceligi (benzer uyku/ambiyans kanallari); gercek veri icin 'Analitik izni ver'"


def skorlar(state=None):
    pay, kaynak = pay_al(state)
    sk = {}
    for c, p in pay.items():
        rpm, diller = ULKE.get(c, (0.1, {}))
        for dil, ls in diller.items():
            sk[dil] = sk.get(dil, 0.0) + p * rpm * ls
    return sorted(sk.items(), key=lambda x: -x[1]), pay, kaynak


def akilli_liste(state, all_langs, n=24, esik=0.006, en_az=12):
    """Ceviri dilleri (para skoruna gore SIRALI). en-GB ucretsiz kopya olarak basta."""
    sira, _, _ = skorlar(state)
    top = sum(s for d, s in sira if d in all_langs) or 1.0
    kodlar = ["en-GB"] if "en-GB" in all_langs else []
    sayi = 0
    for dil, s in sira:
        if dil not in all_langs or dil in kodlar:
            continue
        if sayi >= n or (sayi >= en_az and s / top < esik):   # en az 12 dil; sonra toplam skorun %0,6'sindan azini tasiyanlar elenir
            break
        kodlar.append(dil)
        sayi += 1
    return kodlar


def rapor(state, all_langs, n=24):
    sira, pay, kaynak = skorlar(state)
    top = sum(s for _d, s in sira) or 1.0
    secilen = set(akilli_liste(state, all_langs, n))
    return {"kaynak": kaynak, "analitik": bool((state or {}).get("ulke_dagilimi", {}).get("d")),
            "diller": [{"kod": d, "ad": all_langs.get(d, d), "yuzde": round(100 * s / top, 1), "secili": d in secilen} for d, s in sira if d in all_langs],
            "ulkeler": [{"kod": c, "pay": round(100 * p, 1), "rpm": ULKE.get(c, (0.1,))[0]} for c, p in sorted(pay.items(), key=lambda x: -x[1] * ULKE.get(x[0], (0.1,))[0])[:12]],
            "kaynaklar": KAYNAKLAR}
