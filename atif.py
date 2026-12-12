# -*- coding: utf-8 -*-
"""Muzik ATIF denetimi.
YAPAR: kullanicinin kayitli muzik parcalari (ayar 'muzik_parcalar') -> lisans/atif bilgisi resmi kaynaktan arastirilmis (muzik_cache)
       -> her videoda 'atif GEREKLI' parcalarin resmi kredi satiri aciklamada yoksa ekler. Mevcut satirlari/metni SILMEZ, tekrar eklemez.
YAPAMAZ: YouTube'un Content ID telif iddialarini API ile okumak MUMKUN DEGIL (yalniz Studio gosterir); sesten muzik tanima da yok.
Dogrulanamayan parcaya atif UYDURMAZ: listeler, elle yapistirman icin uyarir."""
import datetime as dt
import json
import re
import time

import vitrin as V

BASLIK = "🎵 Music"
YEDEK = V.YEDEK
_BASLIKLAR = ("🎵 music", "music", "🎵 music:", "music:")


def _n(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def parca_satirlari(ayar_metin, cache, baslik, norm=_n):
    """Bu video icin gecerli parcalar. Satir bicimi: [baslikta gecen kelime |] Parca - Sanatci   (kelime bos = her videoda)."""
    out = []
    for ln in (ayar_metin or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        on, _, parca = ln.rpartition("|")
        parca, on = parca.strip(), on.strip()
        if not parca or (on and norm(on) not in norm(baslik)):
            continue
        c = (cache or {}).get(norm(parca)) or {"durum": "arastirilmadi"}
        out.append({"parca": parca, **c})
    return out


def plan_kur(videolar, ayar_metin, cache, norm=_n):
    out, riskli, dogrulanamadi, arastirilmadi = [], [], set(), set()
    for v in videolar:
        ps = parca_satirlari(ayar_metin, cache, v["baslik"], norm)
        for p in ps:
            if p["durum"] == "dogrulanamadi":
                dogrulanamadi.add(p["parca"])
            elif p["durum"] == "arastirilmadi":
                arastirilmadi.add(p["parca"])
        if not ps:
            riskli.append({"id": v["id"], "baslik": v["baslik"]})
        gerekli = [p for p in ps if p["durum"] == "gerekli" and p.get("satir")]
        eksik = [p for p in gerekli if norm(p["satir"]) not in norm(v.get("aciklama", ""))]
        if eksik:
            out.append({"id": v["id"], "baslik": v["baslik"], "kilitli": bool(v.get("kilitli")), "eksik": [p["satir"] for p in eksik],
                        "parcalar": [p["parca"] for p in eksik], "kaynaklar": [p.get("kaynak", "") for p in eksik]})
    yaz = len(out)
    return {"videolar": out, "toplam": len(videolar), "riskli": riskli[:300], "dogrulanamadi": sorted(dogrulanamadi), "arastirilmadi": sorted(arastirilmadi),
            "kota": {"yazma": yaz, "okuma": yaz, "birim": yaz * V.YAZ + yaz}, "zaman": time.time()}


def aciklama_ekle(d, satirlar, norm=_n):
    """Eksik kredi satirlarini ekler: varsa '🎵 Music' blogunun SONUNA, yoksa hashtag satirindan ONCE yeni blok. Baska hicbir sey degismez; tekrar calisinca ayni."""
    d = d or ""
    eksik = [s for s in satirlar if norm(s) not in norm(d)]
    if not eksik:
        return d
    lines = d.split("\n")
    for i, l in enumerate(lines):
        if l.strip().lower() in _BASLIKLAR:
            j = i + 1
            while j < len(lines) and lines[j].strip() and not lines[j].lstrip().startswith("#"):
                j += 1
            lines[j:j] = eksik
            return "\n".join(lines)
    blok = "\n".join([BASLIK] + eksik)
    m = re.search(r"\n+((?:#\w+[ \t]*)+[ \t\n]*)$", d)
    if m:
        return d[:m.start()].rstrip("\n") + "\n\n" + blok + "\n\n" + m.group(1).strip() + ("\n" if d.endswith("\n") else "")
    return (d.rstrip("\n") + "\n\n" + blok) if d.strip() else blok


def uygula(yt, plan, state, kaydet, ayar_metin, cache, norm=_n, log=print, ilerle=None, ilerle_sira=None, kota_anahtar=None):
    kota = V.Kota(state, kota_anahtar or str(int(time.time() // 86400)))
    rapor = {"yapilan": 0, "kalan": 0, "kuyruk": False, "dogrulama": {"ok": 0, "fark": 0}, "yedek": "-"}
    if not plan["videolar"]:
        log("ℹ️ Atıf eksiği olan video yok.")
        return rapor
    YEDEK.mkdir(exist_ok=True)
    f = YEDEK / f"atif_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    y = {"zaman": time.time(), "videolar": {}}
    f.write_text(json.dumps(y), encoding="utf-8")
    rapor["yedek"] = f.name
    if ilerle:
        ilerle("Atıflar ekleniyor", len(plan["videolar"]), 5)
    yazilan = []
    try:
        for e in plan["videolar"]:
            r = V.cagri(lambda: yt.videos().list(part="snippet", id=e["id"]).execute(), V.OKU, kota, log)
            if not r.get("items"):
                continue
            sn = r["items"][0]["snippet"]
            eski = sn.get("description", "")
            # taze aciklamaya gore tekrar hesapla (aradan degismis olabilir)
            ps = parca_satirlari(ayar_metin, cache, sn.get("title", ""), norm)
            sat = [p["satir"] for p in ps if p["durum"] == "gerekli" and p.get("satir")]
            yeni = aciklama_ekle(eski, sat, norm)
            if yeni == eski:
                continue
            if len(yeni) > 4900:
                log(f"  ⚠️ Açıklama çok uzun olurdu, atlandı: {e['baslik'][:50]}")
                continue
            y["videolar"][e["id"]] = {k: sn.get(k) for k in ("title", "description", "tags", "categoryId", "defaultLanguage")}
            f.write_text(json.dumps(y, ensure_ascii=False), encoding="utf-8")
            body = {"id": e["id"], "snippet": {"title": sn["title"], "description": yeni, "categoryId": sn.get("categoryId", "24")}}
            if sn.get("tags"):
                body["snippet"]["tags"] = sn["tags"]
            if sn.get("defaultLanguage"):
                body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
            V.cagri(lambda: yt.videos().update(part="snippet", body=body).execute(), V.YAZ, kota, log)
            yazilan.append((e["id"], sat))
            rapor["yapilan"] += 1
            if ilerle_sira:
                ilerle_sira(rapor["yapilan"])
            log(f"  🎵 Atıf eklendi: {e['baslik'][:55]}" + (" 🔒" if e.get("kilitli") else ""))
    except V.KotaDoldu as k:
        rapor["kuyruk"] = True
        log(f"⏸ YouTube günlük limiti/bütçe doldu ({str(k)[:60]}). Kalanlar kuyrukta: yarın aynı '② Uygula'ya bas.")
    rapor["kalan"] = max(0, len(plan["videolar"]) - rapor["yapilan"])
    state["atif_kuyruk"] = {"t": time.time(), "kalan": rapor["kalan"]} if rapor["kuyruk"] else None
    kaydet(state)
    for i in range(0, len(yazilan), 50):   # dogrulama: satirlar gercekten aciklamada mi
        grup = yazilan[i:i + 50]
        try:
            r = V.cagri(lambda: yt.videos().list(part="snippet", id=",".join(g[0] for g in grup)).execute(), V.OKU, kota, log)
        except V.KotaDoldu:
            break
        gor = {it["id"]: it["snippet"].get("description", "") for it in r.get("items", [])}
        for vid, sat in grup:
            ok = all(norm(s) in norm(gor.get(vid, "")) for s in sat)
            rapor["dogrulama"]["ok" if ok else "fark"] += 1
    return rapor


def geri_al(yt, log=print, bekle=(2, 4, 8, 16)):
    fs = sorted(YEDEK.glob("atif_*.json")) if YEDEK.exists() else []
    if not fs:
        raise RuntimeError("Geri alınacak atıf yedeği yok.")
    f = fs[-1]
    d = json.loads(f.read_text(encoding="utf-8"))
    kota = V.Kota({}, "geri", limit=10 ** 9, pay=0)
    n = 0
    for vid, o in d.get("videolar", {}).items():
        r = V.cagri(lambda: yt.videos().list(part="snippet", id=vid).execute(), V.OKU, kota, log, bekle)
        if not r.get("items"):
            continue
        sn = r["items"][0]["snippet"]
        body = {"id": vid, "snippet": {"title": sn["title"], "description": o.get("description") or "", "categoryId": sn.get("categoryId", "24")}}
        if sn.get("tags"):
            body["snippet"]["tags"] = sn["tags"]
        if sn.get("defaultLanguage"):
            body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
        V.cagri(lambda: yt.videos().update(part="snippet", body=body).execute(), V.YAZ, kota, log, bekle)
        n += 1
    f.rename(f.with_suffix(".geri_alindi"))
    return n
