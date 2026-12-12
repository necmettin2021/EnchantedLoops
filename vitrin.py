# -*- coding: utf-8 -*-
"""Vitrin ve Oynatma Listesi Yoneticisi.
Asama 1 incele(): hicbir sey yazmaz, plan cikarir.  Asama 2 uygula(): yedek alir, yazar, siralamayi API'den tekrar okuyup dogrular.
Asama 3 geri_al(): son yedege doner.  Basligi/etiketi ASLA degistirmez; videoda yalniz 'Watch next:' blogu eklenir/guncellenir.
search.list KULLANILMAZ.  Yazma islemleri 50 kota birimi; gunluk butce asilirsa kalan isler 'kuyruk'a alinir (ertesi gun ayni dugme devam eder)."""
import datetime as dt
import html
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).parent
YEDEK = ROOT / "yedek"
YAZ, OKU = 50, 1
GUNLUK, PAY = 10000, 500          # gunluk kota, baska islere birakilan pay
WN_BAS = "┄┄ Watch next: ┄┄"
WN_BIT = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄"
SABIT = re.compile(r"santa.*sleigh|sleigh.*santa", re.I)
YENI_GUN, YENI_ILK = 3, 3         # yeni video bonusu: yukleme sonrasi 3 gun, ilk 3 sira
BEST = ("best", "Best of Enchanted Loops", "The best cozy ambience videos from Enchanted Loops: our most-watched snowy cabins, crackling fireplaces and winter scenes.", "")

# (anahtar, baslik <=70, aciklama, regex)
TEMALAR = [
    ("christmas", "Christmas Cozy Ambience", "Cozy Christmas ambience: Santa's sleigh over snowy villages, glowing windows, fireplaces and holiday warmth for relaxing evenings.",
     r"christmas|santa|sleigh|reindeer|carol|holiday|xmas|noel"),
    ("cabin", "Cozy Cabin & Fireplace", "Cozy cabin ambience with crackling fireplace sounds, warm light and quiet nights for studying, reading and falling asleep.",
     r"cabin|fireplace|crackling|hearth|campfire|cottage|log fire"),
    ("forest", "Snowy Forest & Deer", "Snowy forest ambience with gentle deer, falling snow and calm woods: peaceful winter scenes to leave on the TV.",
     r"forest|deer|snow|woods|winter|blizzard"),
    ("autumn", "Autumn Cozy Ambience", "Autumn cozy ambience: falling leaves, rain on the window, warm lights and harvest evenings.",
     r"autumn|\bfall\b|falling leaves|harvest|thanksgiving"),
    ("halloween", "Halloween Cozy Ambience", "Cozy Halloween ambience: glowing pumpkins, candlelit rooms and gentle spooky nights.",
     r"halloween|spooky|witch|pumpkin|haunted"),
    ("study", "Study & Relax Ambience", "Calm ambience for studying, reading and relaxing: soft sounds and warm scenes that help you focus.",
     r"study|relax|focus|reading|library|jazz|coffee"),
    ("rain", "Rainy Day Cozy Ambience", "Rainy day cozy ambience: steady rain, soft thunder and warm interiors for rest and focus.",
     r"\brain|rainy|thunder|storm|drizzle"),
    ("medieval", "Medieval & Fairytale Cozy Ambience", "Medieval taverns, castles and fairytale cottages: cozy ambience for daydreaming and sleep.",
     r"medieval|castle|tavern|fairytale|fairy tale|watermill"),
]
MIN_LISTE = 3


class KotaDoldu(Exception):
    pass


# ------------------------------------------------------------------ yardimcilar (saf fonksiyonlar)
def iso_dk(s):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return 0.0
    d, h, mi, se = (int(x) if x else 0 for x in m.groups())
    return d * 1440 + h * 60 + mi + se / 60


def tema_bul(v):
    """Videonun temalari (en fazla 2, en uygun once). Puan: baslik x3, etiket x2, aciklama basi x1."""
    b, t, a = (v.get("baslik") or "").lower(), " ".join(v.get("etiketler") or []).lower(), wn_sil(v.get("aciklama") or "")[:400].lower()   # kendi blogumuz tema bulmayi bozmasin
    puan = []
    for sira, (k, _, _, rx) in enumerate(TEMALAR):
        n = 3 * len({m.group(0) for m in re.finditer(rx, b)}) + 2 * len({m.group(0) for m in re.finditer(rx, t)}) + len({m.group(0) for m in re.finditer(rx, a)})
        if n:
            puan.append((-n, sira, k))
    return [k for _, _, k in sorted(puan)[:2]]


def skorla(V, analitik_var):
    """Skor = izlenme suresi (dk) x (1 + ort. izlenme yuzdesi/200) x ilk %5 tutma carpani. Analytics yoksa izlenme sayisi (yaklasik).
    Supheli (sahibin kendi izlemesi olabilir): cok az izlenme + cok yuksek izlenme yuzdesi -> isaretlenir, skor yarilanir."""
    for v in V:
        iz, dk, yz, i5 = v.get("izlenme") or 0, v.get("dk"), v.get("ort_yuzde"), v.get("ilk5")
        v["supheli"] = bool(iz <= 5 or (iz <= 15 and (yz or 0) >= 85))
        if analitik_var and dk is not None:
            s = dk * (1 + (yz or 0) / 200.0)
            if i5 is not None:
                s *= 0.9 + 0.2 * max(0.0, min(1.0, i5))
        else:
            s = float(iz)
        v["skor"] = round(s * (0.5 if v["supheli"] else 1.0), 3)
    return V


def siralama(uyeler, simdi, sabit_basta=True):
    """Liste ici hedef sira: en yuksek skor basta; sabit video (Santa) hep ilk; yeni yuklenen video ilk 3 siraya girebilir."""
    s = sorted(uyeler, key=lambda v: (-v["skor"], v["id"]))
    sabit = [v for v in s if sabit_basta and SABIT.search(v["baslik"] or "")][:1]
    out = sabit + [v for v in s if v not in sabit]
    yeni = sorted([v for v in out if v.get("yayin_ts") and 0 <= simdi - v["yayin_ts"] <= YENI_GUN * 86400 and v not in sabit], key=lambda v: v["yayin_ts"])
    hedef = max(len(sabit), YENI_ILK - 1)
    for v in yeni:   # yeni video zaten ilk 3'teyse dokunma; degilse ilk 3 siraya al (en yenisi en uste)
        i = out.index(v)
        if i > hedef:
            out.pop(i)
            out.insert(hedef, v)
    return out


def hareketler(mevcut, hedef):
    """mevcut: [(video_id, item_id)] sirali; hedef: [video_id]. Donus: [{'op':'ekle'|'tasi','vid','poz','item'}] (en az hareket)."""
    cur = list(mevcut)
    ops = []
    for i, v in enumerate(hedef):
        idx = next((j for j, x in enumerate(cur) if x[0] == v), -1)
        if idx == -1:
            ops.append({"op": "ekle", "vid": v, "poz": i, "item": None})
            cur.insert(i, (v, None))
        elif idx != i:
            ops.append({"op": "tasi", "vid": v, "poz": i, "item": cur[idx][1]})
            cur.insert(i, cur.pop(idx))
    return ops


KISA_DK = 3.0   # 3 dakika ve altindaki videolar Shorts sayilir: ASLA onerilmez


def shorts_mu(v):
    d = v.get("sure_dk") or 0
    return 0 < d <= KISA_DK


def oneri_sirasi(V_, simdi=None):
    """Onerilecek videolar (Watch next / yorum / kart): Shorts ve kanalin ILK yuklenen (en eski) videolari HARIC;
    yeni (son 60 gun) ve skoru yuksek olanlar once. Kucuk kanalda en az 3 video kalir."""
    simdi = simdi or time.time()
    uzun = [v for v in V_ if not shorts_mu(v) and not v.get("supheli")] or [v for v in V_ if not shorts_mu(v)] or list(V_)
    yasli = sorted([v for v in uzun if v.get("yayin_ts")], key=lambda v: v["yayin_ts"])
    n = min(max(3, len(yasli) // 5), max(0, len(yasli) - 3))
    eski = {v["id"] for v in yasli[:n]}
    havuz = [v for v in uzun if v["id"] not in eski]

    def puan(v):
        yeni = v.get("yayin_ts") and 0 <= simdi - v["yayin_ts"] <= 60 * 86400
        return (-(v["skor"] * (1.3 if yeni else 1.0)), v["id"])
    return sorted(havuz, key=puan)


def liste_url(pid):
    return f"https://www.youtube.com/playlist?list={pid}"


def video_url(vid):
    return f"https://youtu.be/{vid}"


def wn_blok(oneriler, pid=None, liste_adi="More cozy ambience"):
    s = [WN_BAS]
    for o in oneriler:
        s.append(f"▶ {(o['baslik'] or '').replace('<', '').replace('>', '')[:70]}: {video_url(o['id'])}")
    if pid:
        s.append(f"▶ {liste_adi}: {liste_url(pid)}")
    s.append(WN_BIT)
    return "\n".join(s)


def wn_sil(d):
    m = re.search(re.escape(WN_BAS) + r".*?" + re.escape(WN_BIT), d or "", re.S)
    if not m:
        return d or ""
    a, b = m.span()
    if d[b:b + 2] == "\n\n":
        return d[:a] + d[b + 2:]
    if d[max(0, a - 2):a] == "\n\n":
        return d[:a - 2] + d[b:]
    return d[:a] + d[b:]


def wn_ekle(d, blok):
    """Blogu ilk 150 karakterden SONRA, bir satir basina ekler; eski blogu once tam olarak siler -> tekrar calisinca CIKMAZ (ayni sonuc).
    Aciklamanin geri kalani (muzik/telif kredileri, hashtag, baglantilar) bayti bayta korunur."""
    d = wn_sil(d)
    i = d.find("\n", 149)
    if i != -1:
        return d[:i + 1] + blok + "\n\n" + d[i + 1:]
    return (d + "\n\n" + blok) if d else blok


def liste_aciklamasi(taban, uyeler):
    ek = " Featuring: " + "; ".join((v["baslik"] or "")[:60] for v in uyeler[:3]) + "." if uyeler else ""
    return (taban + ek).replace("<", "").replace(">", "")[:480]


# ------------------------------------------------------------------ plan
def plan_kur(V, mevcut, sahip, simdi=None):
    """V: video sozlukleri (skorlu). mevcut: [{'id','baslik','aciklama','ogeler':[(vid,item)] | None}].
    sahip: {anahtar: liste_id} (programin kendi listeleri). Donus: plan (JSON'a uygun)."""
    simdi = simdi or time.time()
    V = sorted(V, key=lambda v: (-v["skor"], v["id"]))
    uyar, atlanan = [], []
    uyeler = {t[0]: [] for t in TEMALAR}
    for v in V:
        for k in tema_bul(v):
            uyeler[k].append(v)
    ilk10 = V[:10]
    sabit = next((v for v in V if SABIT.search(v["baslik"] or "")), None)
    if sabit and sabit not in ilk10:
        ilk10 = [sabit] + ilk10[:9]
    uyeler["best"] = ilk10
    by_id = {m["id"]: m for m in mevcut}
    by_title = {m["baslik"].strip().lower(): m for m in mevcut}
    sahip_idler = set((sahip or {}).values())
    listeler = []
    for k, baslik, taban, _ in TEMALAR + [BEST]:
        mem = uyeler.get(k, [])
        pid = (sahip or {}).get(k)
        m = by_id.get(pid) if pid else None
        sor = False
        if not m:
            m2 = by_title.get(baslik.lower())
            if m2 and m2["id"] not in sahip_idler:
                m, sor = m2, True
        if len(mem) < MIN_LISTE and not (m and not sor):
            atlanan.append({"baslik": baslik, "video": len(mem)})
            continue
        hedef = siralama(mem, simdi)
        cur = [tuple(x) for x in (m.get("ogeler") or [])] if m else []
        ops = hareketler(cur, [v["id"] for v in hedef])
        acik = liste_aciklamasi(taban, hedef)
        listeler.append({"anahtar": k, "baslik": baslik, "aciklama": acik, "id": m["id"] if m else None, "yeni": m is None, "sor": sor,
                         "hedef": [v["id"] for v in hedef], "hedef_baslik": [v["baslik"] for v in hedef],
                         "ekle": sum(1 for o in ops if o["op"] == "ekle"), "tasi": sum(1 for o in ops if o["op"] == "tasi"),
                         "aciklama_degisir": bool(m and (m.get("aciklama") or "").strip() != acik)})
    var = {l["anahtar"] for l in listeler}
    top5 = V[:5]
    top5_idler = {v["id"] for v in top5}
    pidmap = {l["anahtar"]: l["id"] for l in listeler if l["id"]}
    aciklamalar = []
    oneri_s = oneri_sirasi(V, simdi)   # Shorts + ilk yuklenen eski videolar onerilmez

    def adaylar(v, ana):
        pool = [u for u in oneri_s if u["id"] != v["id"]] or [u for u in V if u["id"] != v["id"] and not shorts_mu(u)]
        return ([u for u in pool if ana in tema_bul(u)] if ana else pool) or pool
    for v in V:
        ad = [k for k in tema_bul(v) if k in var]
        ana = ad[0] if ad else None
        aday = adaylar(v, ana)
        oneri = aday[:2] if v["id"] in top5_idler else aday[:1]
        if not oneri:
            continue
        lk = ana if ana else ("best" if "best" in var else None)
        e = {"id": v["id"], "baslik": v["baslik"], "tema": lk, "oneri": [{"id": o["id"], "baslik": o["baslik"]} for o in oneri],
             "ilk5": v["id"] in top5_idler, "kilitli": bool(v.get("kilitli"))}
        yeni = wn_ekle(v.get("aciklama") or "", wn_blok(e["oneri"], pidmap.get(lk) or ("YENI-LISTE" if lk else None)))
        e["degisir"] = bool(yeni != (v.get("aciklama") or "") or (lk and lk not in pidmap))
        if e["degisir"]:
            aciklamalar.append(e)
    aciklamalar.sort(key=lambda e: (not e["ilk5"], -next(v["skor"] for v in V if v["id"] == e["id"])))
    elle = []
    for v in top5:
        ana = next((k for k in tema_bul(v) if k in var), None)
        aday = adaylar(v, ana)[:2]
        liste = next((l for l in listeler if l["anahtar"] == (ana or "best")), None)
        lurl = liste_url(liste["id"]) if liste and liste["id"] else ""
        yorum = ("Thanks for watching! Next cozy scene: " + (aday[0]["baslik"][:70] + " " + video_url(aday[0]["id"]) if aday else "") + (f"\nFull collection: {lurl}" if lurl else "")).strip()
        elle.append({"id": v["id"], "baslik": v["baslik"], "kart": [{"id": u["id"], "baslik": u["baslik"]} for u in aday], "yorum": yorum})
    yaz = sum(1 for l in listeler if l["yeni"]) + sum(l["ekle"] + l["tasi"] for l in listeler) + sum(1 for l in listeler if l["aciklama_degisir"] and not l["sor"]) + len(aciklamalar)
    oku = 4 + sum(1 for l in listeler if not l["yeni"]) + len(aciklamalar)
    return {"listeler": listeler, "atlanan": atlanan, "aciklamalar": aciklamalar, "elle": elle, "uyarilar": uyar,
            "skorlar": [{k: v.get(k) for k in ("id", "baslik", "skor", "dk", "ort_yuzde", "ilk5", "izlenme", "supheli", "kilitli")} for v in V[:20]],
            "kota": {"yazma": yaz, "okuma": oku, "birim": yaz * YAZ + oku},
            "zaman": simdi}


# ------------------------------------------------------------------ API: okuma
def video_ozetle(it, kilitli_mi=lambda i: False):
    sn, st, cd = it.get("snippet", {}), it.get("statistics", {}), it.get("contentDetails", {})
    try:
        ts = dt.datetime.fromisoformat((sn.get("publishedAt") or "").replace("Z", "+00:00")).timestamp()
    except Exception:
        ts = None
    return {"id": it["id"], "baslik": sn.get("title", ""), "aciklama": sn.get("description", ""), "etiketler": sn.get("tags", []) or [],
            "yayin": (sn.get("publishedAt") or "")[:10], "yayin_ts": ts, "sure_dk": iso_dk(cd.get("duration")),
            "izlenme": int(st.get("viewCount") or 0), "kilitli": bool(kilitli_mi(it["id"])),
            "herkese_acik": (it.get("status") or {}).get("privacyStatus", "public") == "public"}


def analitik_oku(ya, bit=None):
    bit = bit or dt.date.today().isoformat()
    r = ya.reports().query(ids="channel==MINE", startDate="2015-01-01", endDate=bit, dimensions="video", maxResults=200, sort="-estimatedMinutesWatched",
                           metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage").execute()
    return {row[0]: {"izlenme_an": row[1], "dk": float(row[2]), "ort_sn": row[3], "ort_yuzde": float(row[4])} for row in r.get("rows", [])}


def ilk5_oku(ya, vid, bit=None):
    bit = bit or dt.date.today().isoformat()
    r = ya.reports().query(ids="channel==MINE", startDate="2015-01-01", endDate=bit, dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio",
                           filters=f"video=={vid}").execute()
    rows = r.get("rows") or []
    return min(rows, key=lambda x: abs(float(x[0]) - 0.05))[1] if rows else None


def listeleri_oku(yt, log=print):
    out, tok = [], None
    while True:
        r = yt.playlists().list(part="snippet,contentDetails", mine=True, maxResults=50, pageToken=tok).execute()
        for p in r.get("items", []):
            out.append({"id": p["id"], "baslik": p["snippet"].get("title", ""), "aciklama": p["snippet"].get("description", ""),
                        "sayi": (p.get("contentDetails") or {}).get("itemCount", 0), "ogeler": None})
        tok = r.get("nextPageToken")
        if not tok:
            return out


def ogeleri_oku(yt, pid):
    out, tok = [], None
    while True:
        r = yt.playlistItems().list(part="snippet", playlistId=pid, maxResults=50, pageToken=tok).execute()
        out += [(i["snippet"]["resourceId"]["videoId"], i["id"]) for i in r.get("items", [])]
        tok = r.get("nextPageToken")
        if not tok:
            return out


def veri_hazirla(ya, vids, kilitli_mi=lambda i: False):
    """Videolari + (varsa) Analytics verisini okuyup skorlar. Donus: (V, uyarilar, analytics_var_mi). HICBIR SEY YAZMAZ."""
    V = [video_ozetle(x, kilitli_mi) for x in vids]
    V = [v for v in V if v["herkese_acik"]]
    uyar = []
    an = None
    if ya is None:
        uyar.append("Analytics BAĞLI DEĞİL: skor sadece izlenme sayısına göre (düşük kalite). 'Kanalı Düzelt → Kendi izleyici ülkelerimi kullan (izin ver)' ile bağla.")
    else:
        try:
            an = analitik_oku(ya)
        except Exception as e:
            uyar.append("Analytics verisi okunamadı (" + str(e)[:80] + "): skor izlenme sayısına göre.")
    for v in V:
        a = (an or {}).get(v["id"])
        if a:
            v.update(dk=a["dk"], ort_yuzde=a["ort_yuzde"])
        elif an is not None:
            v.update(dk=0.0, ort_yuzde=0.0)
    skorla(V, an is not None)
    if an is not None:   # ilk %5 tutma: yalniz en iyi 8 video icin (kota/sure)
        for v in sorted(V, key=lambda x: -x["skor"])[:8]:
            try:
                v["ilk5"] = ilk5_oku(ya, v["id"])
            except Exception:
                v["ilk5"] = None
        skorla(V, True)
    return V, uyar, an is not None


def incele(yt, ya, state, vids, log=print, kilitli_mi=lambda i: False, simdi=None):
    """HICBIR SEY YAZMAZ. Donus: plan."""
    V, uyar, an_var = veri_hazirla(ya, vids, kilitli_mi)
    mevcut = listeleri_oku(yt)
    log(f"📋 Kanalda {len(mevcut)} oynatma listesi var: " + ", ".join(f"{m['baslik'][:30]} ({m['sayi']})" for m in mevcut[:12]) + ("…" if len(mevcut) > 12 else ""))
    sahip = {**(state.get("vitrin_listeler") or {})}
    ilgili = {t[1].lower() for t in TEMALAR + [BEST]}
    for m in mevcut:
        if m["id"] in sahip.values() or m["baslik"].strip().lower() in ilgili:
            m["ogeler"] = ogeleri_oku(yt, m["id"])
    plan = plan_kur(V, mevcut, sahip, simdi)
    plan["uyarilar"] += uyar
    plan["mevcut_listeler"] = [{"id": m["id"], "baslik": m["baslik"], "sayi": m["sayi"]} for m in mevcut]
    plan["analitik"] = an_var
    return plan


# ------------------------------------------------------------------ API: yazma (kota, yedek, geri deneme)
class Kota:
    def __init__(self, state, anahtar, limit=GUNLUK, pay=PAY):
        k = state.setdefault("vitrin_kota", {})
        if k.get("gun") != anahtar:
            k.clear()
            k.update({"gun": anahtar, "kullanilan": 0})
        self.k, self.limit, self.pay = k, limit, pay

    @property
    def kalan(self):
        return self.limit - self.pay - self.k["kullanilan"]

    def harca(self, n):
        self.k["kullanilan"] += n


def _kota_mi(e):
    s = str(e)
    return "quotaExceeded" in s or "dailyLimitExceeded" in s


def _gecici_mi(e):
    s = str(e)
    st = getattr(getattr(e, "resp", None), "status", 0)
    return st in (429, 500, 502, 503, 504) or "rateLimitExceeded" in s or "backendError" in s


def cagri(fn, birim, kota, log, bekle=(2, 4, 8, 16)):
    """Bir API cagrisi: butce yoksa KotaDoldu; 429/503'te ustel bekleme ile tekrar."""
    if birim >= YAZ and kota.kalan < birim:
        raise KotaDoldu("günlük bütçe doldu")
    for i in range(len(bekle) + 1):
        try:
            r = fn()
            kota.harca(birim)
            return r
        except Exception as e:
            if _kota_mi(e):
                raise KotaDoldu(str(e)[:120])
            if _gecici_mi(e) and i < len(bekle):
                log(f"  ⏳ YouTube geçici hata verdi, {bekle[i]} sn bekleyip tekrar deniyorum")
                time.sleep(bekle[i])
                continue
            raise


class Yedek:
    def __init__(self):
        YEDEK.mkdir(exist_ok=True)
        self.f = YEDEK / f"vitrin_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
        self.d = {"zaman": time.time(), "listeler": {}, "videolar": {}, "olusan": {"listeler": [], "ogeler": []}}
        self.kaydet()

    def kaydet(self):
        self.f.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), encoding="utf-8")


def uygula(yt, plan, state, kaydet, izin=(), log=print, ilerle=None, ilerle_sira=None, kota_anahtar=None):
    """Plani YouTube'a yazar. Donus: rapor {yapilan, kalan, kuyruk, dogrulama:[...]}.  izin: 'sor' isaretli (elle yapilmis) listelerden degistirilmesine izin verilenlerin id'leri."""
    if plan["kota"]["yazma"] == 0:
        log("ℹ️ Vitrinde değişecek bir şey yok (boş yedek açılmadı).")
        return {"yapilan": 0, "kalan": 0, "kuyruk": False, "dogrulama": [], "yedek": "-"}
    kota = Kota(state, kota_anahtar or str(int(time.time() // 86400)))
    yedek = Yedek()
    toplam = plan["kota"]["yazma"]
    yapilan = 0
    rapor = {"yapilan": 0, "kalan": 0, "kuyruk": False, "dogrulama": [], "yedek": yedek.f.name}
    if ilerle:
        ilerle("Vitrin YouTube'a yazılıyor", max(1, toplam), 5)
    pidmap = dict(state.get("vitrin_listeler") or {})
    state.setdefault("vitrin_listeler", pidmap)

    def say():
        nonlocal yapilan
        yapilan += 1
        if ilerle_sira:
            ilerle_sira(yapilan)

    try:
        for L in plan["listeler"]:
            if L["sor"] and L["id"] not in set(izin or ()):
                log(f"  ❓ '{L['baslik']}' senin elle yaptığın bir liste: dokunulmadı (izin vermedin).")
                continue
            pid = L["id"]
            if L["yeni"]:
                r = cagri(lambda: yt.playlists().insert(part="snippet,status", body={"snippet": {"title": L["baslik"], "description": L["aciklama"], "defaultLanguage": "en"},
                                                                                  "status": {"privacyStatus": "public"}}).execute(), YAZ, kota, log)
                pid = r["id"]
                pidmap[L["anahtar"]] = pid
                yedek.d["olusan"]["listeler"].append(pid)
                yedek.kaydet()
                kaydet(state)
                say()
                log(f"  🆕 Liste açıldı: {L['baslik']}")
                cur = []
            else:
                cur = ogeleri_oku(yt, pid)
                kota.harca(OKU)
                yedek.d["listeler"][pid] = {"baslik": L["baslik"], "aciklama_eski": None,
                                            "ogeler": [{"video": v, "item": i, "poz": n} for n, (v, i) in enumerate(cur)]}
                yedek.kaydet()
                if L["aciklama_degisir"]:
                    mevcut = cagri(lambda: yt.playlists().list(part="snippet", id=pid).execute(), OKU, kota, log)["items"][0]["snippet"]
                    yedek.d["listeler"][pid]["aciklama_eski"] = mevcut.get("description", "")
                    yedek.d["listeler"][pid]["baslik_eski"] = mevcut.get("title", "")
                    yedek.kaydet()
                    cagri(lambda: yt.playlists().update(part="snippet", body={"id": pid, "snippet": {"title": mevcut.get("title") or L["baslik"], "description": L["aciklama"],
                                                                                                  "defaultLanguage": mevcut.get("defaultLanguage") or "en"}}).execute(), YAZ, kota, log)
                    say()
            pidmap[L["anahtar"]] = pid
            for op in hareketler(cur, L["hedef"]):
                if op["op"] == "ekle":
                    r = cagri(lambda: yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pid, "position": op["poz"],
                              "resourceId": {"kind": "youtube#video", "videoId": op["vid"]}}}).execute(), YAZ, kota, log)
                    yedek.d["olusan"]["ogeler"].append(r["id"])
                    yedek.kaydet()
                else:
                    cagri(lambda: yt.playlistItems().update(part="snippet", body={"id": op["item"], "snippet": {"playlistId": pid, "position": op["poz"],
                          "resourceId": {"kind": "youtube#video", "videoId": op["vid"]}}}).execute(), YAZ, kota, log)
                say()
        for e in plan["aciklamalar"]:
            pid = pidmap.get(e["tema"]) if e["tema"] else None
            r = cagri(lambda: yt.videos().list(part="snippet", id=e["id"]).execute(), OKU, kota, log)
            if not r.get("items"):
                continue
            sn = r["items"][0]["snippet"]
            eski = sn.get("description", "")
            yeni = wn_ekle(eski, wn_blok(e["oneri"], pid))
            if yeni == eski:
                continue
            if len(yeni) > 4900:
                log(f"  ⚠️ Açıklama çok uzun olurdu, atlandı: {e['baslik'][:50]}")
                continue
            yedek.d["videolar"][e["id"]] = {k: sn.get(k) for k in ("title", "description", "tags", "categoryId", "defaultLanguage")}
            yedek.kaydet()
            body = {"id": e["id"], "snippet": {"title": sn["title"], "description": yeni, "categoryId": sn.get("categoryId", "24")}}
            if sn.get("tags"):
                body["snippet"]["tags"] = sn["tags"]
            if sn.get("defaultLanguage"):
                body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
            cagri(lambda: yt.videos().update(part="snippet", body=body).execute(), YAZ, kota, log)
            say()
            log(f"  ✏️ Watch next eklendi: {e['baslik'][:55]}" + (" 🔒" if e.get("kilitli") else ""))
    except KotaDoldu as k:
        rapor["kuyruk"] = True
        log(f"⏸ YouTube günlük limiti/bütçe doldu ({str(k)[:80]}). Kalan işler KUYRUĞA alındı: yarın (~10:00 TR) aynı '✅ Uygula' düğmesine bas, kaldığı yerden devam eder.")
    rapor["yapilan"], rapor["kalan"] = yapilan, max(0, toplam - yapilan)
    state["vitrin_kuyruk"] = {"t": time.time(), "kalan": rapor["kalan"]} if rapor["kuyruk"] else None
    kaydet(state)
    # dogrulama: her listenin siralamasini API'den tekrar oku
    for L in plan["listeler"]:
        pid = pidmap.get(L["anahtar"]) or L["id"]
        if not pid or (L["sor"] and L["id"] not in set(izin or ())):
            continue
        try:
            sira = [v for v, _ in ogeleri_oku(yt, pid)]
        except Exception as e:
            rapor["dogrulama"].append({"liste": L["baslik"], "ok": False, "not": str(e)[:80]})
            continue
        n = min(len(L["hedef"]), len(sira))
        tam = rapor["kuyruk"] is False
        ok = sira[:n] == L["hedef"][:n] if tam else True
        rapor["dogrulama"].append({"liste": L["baslik"], "ok": ok, "not": "" if ok else f"beklenen ilk {n} sıra tutmuyor"})
    return rapor


def geri_al(yt, log=print, bekle=(2, 4, 8, 16)):
    fs = sorted(f for f in YEDEK.glob("vitrin_*.json")) if YEDEK.exists() else []
    if not fs:
        raise RuntimeError("Geri alınacak vitrin yedeği yok.")
    f = fs[-1]
    d = json.loads(f.read_text(encoding="utf-8"))
    kota = Kota({}, "geri", limit=10 ** 9, pay=0)
    n = 0
    for vid, o in d.get("videolar", {}).items():   # 1) aciklamalar
        r = cagri(lambda: yt.videos().list(part="snippet", id=vid).execute(), OKU, kota, log, bekle)
        if not r.get("items"):
            continue
        sn = r["items"][0]["snippet"]
        body = {"id": vid, "snippet": {"title": sn["title"], "description": o.get("description") or "", "categoryId": sn.get("categoryId", "24")}}
        if sn.get("tags"):
            body["snippet"]["tags"] = sn["tags"]
        if sn.get("defaultLanguage"):
            body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
        cagri(lambda: yt.videos().update(part="snippet", body=body).execute(), YAZ, kota, log, bekle)
        n += 1
    for pid, o in d.get("listeler", {}).items():   # 2) eski listelerin sirasi/aciklamasi
        cur = ogeleri_oku(yt, pid)
        hedef = [x["video"] for x in sorted(o["ogeler"], key=lambda x: x["poz"])]
        eklenen = set(d["olusan"]["ogeler"])
        for item in [i for v, i in cur if i in eklenen]:   # programin ekledigi ogeler silinir
            cagri(lambda: yt.playlistItems().delete(id=item).execute(), YAZ, kota, log, bekle)
        cur = [(v, i) for v, i in cur if i not in eklenen]
        for op in hareketler(cur, [v for v in hedef if v in {x[0] for x in cur}]):
            if op["op"] == "tasi":
                cagri(lambda: yt.playlistItems().update(part="snippet", body={"id": op["item"], "snippet": {"playlistId": pid, "position": op["poz"],
                      "resourceId": {"kind": "youtube#video", "videoId": op["vid"]}}}).execute(), YAZ, kota, log, bekle)
        if o.get("aciklama_eski") is not None:
            cagri(lambda: yt.playlists().update(part="snippet", body={"id": pid, "snippet": {"title": o.get("baslik_eski") or o["baslik"], "description": o["aciklama_eski"]}}).execute(), YAZ, kota, log, bekle)
        n += 1
    for pid in d.get("olusan", {}).get("listeler", []):   # 3) programin actigi listeler silinir
        cagri(lambda: yt.playlists().delete(id=pid).execute(), YAZ, kota, log, bekle)
        n += 1
    f.rename(f.with_suffix(".geri_alindi"))
    return n, d


# ------------------------------------------------------------------ raporlar (HTML)
_CSS = ("body{font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:20px auto;padding:0 12px;color:#222;background:#fff}"
        "@media(prefers-color-scheme:dark){body{color:#eee;background:#1b1b1b}}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #8886;padding:4px 8px;text-align:left;vertical-align:top}"
        "pre{white-space:pre-wrap;background:#8882;padding:8px;border-radius:6px}.u{color:#b9770e}")


def onizleme_html(plan):
    e = html.escape
    s = [f"<!doctype html><meta charset=utf-8><title>Vitrin önizleme</title><style>{_CSS}</style><h1>🏆 Vitrin planı (henüz YouTube'a YAZILMADI)</h1>"]
    k = plan["kota"]
    s.append(f"<p>Tahmini kota: <b>{k['birim']}</b> birim (yazma {k['yazma']} × 50 + okuma {k['okuma']}). Günlük sınır 10.000.</p>")
    for u in plan["uyarilar"]:
        s.append(f"<p class=u>⚠️ {e(u)}</p>")
    s.append("<h2>Oynatma listeleri</h2>")
    for L in plan["listeler"]:
        durum = "ELLE YAPILMIŞ LİSTEYLE AYNI ADLI: değiştirilsin mi? (panelden izin ver)" if L["sor"] else ("YENİ açılacak" if L["yeni"] else "güncellenecek")
        s.append(f"<h3>{e(L['baslik'])} — {durum}</h3><p>{L['ekle']} eklenecek, {L['tasi']} taşınacak.</p><ol>" + "".join(f"<li>{e(b)}</li>" for b in L["hedef_baslik"][:15]) + "</ol>")
    if plan["atlanan"]:
        s.append("<p>Yeterli video yok (en az 3), açılmayacak: " + ", ".join(f"{e(a['baslik'])} ({a['video']})" for a in plan["atlanan"]) + "</p>")
    s.append(f"<h2>Açıklamalar: {len(plan['aciklamalar'])} videoya 'Watch next:' bloğu eklenecek/güncellenecek</h2><table><tr><th>Video</th><th>Önerilen</th><th></th></tr>")
    for a in plan["aciklamalar"][:60]:
        s.append(f"<tr><td>{e(a['baslik'][:60])}{' 🔒' if a['kilitli'] else ''}</td><td>" + "<br>".join(e(o['baslik'][:50]) for o in a["oneri"]) + f"</td><td>{'⭐ ilk 5' if a['ilk5'] else ''}</td></tr>")
    s.append("</table><h2>Skorlar (ilk 20)</h2><table><tr><th>Video</th><th>Skor</th><th>İzl. dk</th><th>Ort. %</th><th>İlk %5</th></tr>")
    for v in plan["skorlar"]:
        s.append(f"<tr><td>{e((v['baslik'] or '')[:60])}{' ⚠️ şüpheli' if v['supheli'] else ''}</td><td>{v['skor']}</td><td>{'' if v['dk'] is None else round(v['dk'])}</td><td>{'' if v['ort_yuzde'] is None else round(v['ort_yuzde'])}</td><td>{'' if v['ilk5'] is None else round(v['ilk5'], 2)}</td></tr>")
    s.append("</table>")
    return "".join(s)


def elle_html(plan):
    e = html.escape
    s = [f"<!doctype html><meta charset=utf-8><title>Elle yapılacaklar</title><style>{_CSS}</style><h1>📋 Elle yapılacaklar (API yapamıyor)</h1>"
         "<p>Bitiş ekranı, kartlar ve sabit yorum YouTube API'siyle yapılamaz. Her videoda Studio'dan elle yap, bitince kutuyu işaretle.</p>"]
    for n, v in enumerate(plan["elle"]):
        s.append(f"<h2>{n + 1}. {e(v['baslik'])}</h2><p><a href='https://studio.youtube.com/video/{e(v['id'])}/editor'>Studio'da aç</a></p>")
        for u in v["kart"]:
            s.append(f"<p><label><input type=checkbox data-k='{e(v['id'])}-k-{e(u['id'])}'> Bitiş ekranı + kart ekle: <b>{e(u['baslik'])}</b> — {e(video_url(u['id']))}</label></p>")
        s.append(f"<p><label><input type=checkbox data-k='{e(v['id'])}-y'> Sabit yorum yaz ve sabitle:</label></p><pre id='y{n}'>{e(v['yorum'])}</pre>"
                 f"<button onclick=\"navigator.clipboard.writeText(document.getElementById('y{n}').innerText)\">📋 Yorumu kopyala</button>")
    s.append("<script>document.querySelectorAll('input[data-k]').forEach(c=>{const k='el:'+c.dataset.k;try{c.checked=localStorage.getItem(k)==='1'}catch(e){}"
             "c.onchange=()=>{try{localStorage.setItem(k,c.checked?'1':'0')}catch(e){}}})</script>")
    return "".join(s)
