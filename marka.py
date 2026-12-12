# -*- coding: utf-8 -*-
"""Marka yoneticisi: her videoya marka etiketleri + aciklamanin SONUNA kanal baglantili marka blogu ekler
(YouTube + Google aramasinda 'Enchanted Loops' / '@EnchantedLoopsTV' eslesmesi icin).
SADECE EKLER: baslik degismez, hicbir etiket/aciklama metni silinmez (etiket butcesi dolarsa kilitli videoda marka etiketi azaltilir,
kilitsiz videoda en sondaki etiket atilir). Blok isaretlidir: tekrar calisinca COGALMAZ. Incele yazmaz; Uygula yedek alir; Geri al eskisine doner."""
import datetime as dt
import json
import time

import vitrin as V

MARKA = "Enchanted Loops"
KULLANICI = "@EnchantedLoopsTV"
ETIKETLER = ["Enchanted Loops", "EnchantedLoopsTV", "Enchanted Loops TV"]
KISA = "cozy ambience for TV: snowy cabins, crackling fireplaces and warm winter scenes."
BAS = "┄┄ Enchanted Loops ┄┄"
BIT = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄"
LIMIT_ETIKET = 490
YEDEK = V.YEDEK


def blok(ad=MARKA, kul=KULLANICI, kisa=KISA):
    return "\n".join([BAS, f"{ad} ({kul}) — {kisa}", f"Subscribe: https://www.youtube.com/{kul}?sub_confirmation=1", BIT])


def blok_sil(d):
    d = d or ""
    a = d.find(BAS)
    if a == -1:
        return d
    b = d.find(BIT, a)
    if b == -1:
        return d
    b += len(BIT)
    if d[b:b + 2] == "\n\n":
        return d[:a] + d[b + 2:]
    if d[max(0, a - 2):a] == "\n\n":
        return d[:a - 2] + d[b:]
    return d[:a] + d[b:]


def blok_ekle(d, b=None):
    """Blogu aciklamanin SONUNA ekler (ilk 150 karakter ve krediler olduklari gibi kalir); eski blogu once tam siler -> cogalmaz."""
    d = blok_sil(d)
    b = b or blok()
    return (d + "\n\n" + b) if d else b


def etiket_uzunluk(tags):
    """YouTube sayimi: bosluklu etiket 2 tirnak + virgul sayilir."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def etiket_birlestir(tags, marka=ETIKETLER, kilitli=False):
    """Donus: (yeni_etiketler, eklenen, atilan)."""
    tags = list(tags or [])
    low = {t.lower() for t in tags}
    ek = [t for t in marka if t.lower() not in low]
    if not ek:
        return tags, [], []
    if kilitli:   # kilitli videoda hicbir mevcut etiket atilmaz
        while ek and etiket_uzunluk(tags + ek) > LIMIT_ETIKET:
            ek.pop()
        return tags + ek, ek, []
    yeni, atilan = tags + ek, []
    mset = {t.lower() for t in ek}
    while etiket_uzunluk(yeni) > LIMIT_ETIKET:
        i = next((j for j in range(len(yeni) - 1, -1, -1) if yeni[j].lower() not in mset), None)
        if i is None:
            break
        atilan.append(yeni.pop(i))
    return yeni, ek, atilan


def video_degisimi(v):
    """v: {'aciklama','etiketler','kilitli'}. Donus: {'etiket':(yeni, eklenen, atilan), 'aciklama': yeni_metin|None}"""
    yeni_t, ek, at = etiket_birlestir(v.get("etiketler"), kilitli=bool(v.get("kilitli")))
    eski = v.get("aciklama") or ""
    yeni_a = blok_ekle(eski)
    if len(yeni_a) > 4900:
        yeni_a = eski
    return {"etiket": (yeni_t, ek, at), "aciklama": yeni_a if yeni_a != eski else None}


def plan_kur(videolar):
    out = []
    for v in videolar:
        d = video_degisimi(v)
        if d["etiket"][1] or d["aciklama"] is not None:
            out.append({"id": v["id"], "baslik": v["baslik"], "kilitli": bool(v.get("kilitli")), "eklenen_etiket": d["etiket"][1],
                        "atilan_etiket": d["etiket"][2], "blok": d["aciklama"] is not None})
    yaz = len(out)
    return {"videolar": out, "toplam": len(videolar), "zaten_tamam": len(videolar) - len(out),
            "kota": {"yazma": yaz, "okuma": yaz // 50 + 2, "birim": yaz * V.YAZ + yaz // 50 + 2}, "zaman": time.time()}


def uygula(yt, plan, state, kaydet, kilitli_atla=False, log=print, ilerle=None, ilerle_sira=None, kota_anahtar=None):
    kota = V.Kota(state, kota_anahtar or str(int(time.time() // 86400)))
    isler = [e for e in plan["videolar"] if not (kilitli_atla and e["kilitli"])]
    rapor = {"yapilan": 0, "kalan": 0, "kuyruk": False, "atlanan": len(plan["videolar"]) - len(isler), "dogrulama": {"ok": 0, "fark": 0}, "yedek": "-"}
    if not isler:
        log("ℹ️ Marka için değişecek video yok.")
        return rapor
    YEDEK.mkdir(exist_ok=True)
    f = YEDEK / f"marka_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    y = {"zaman": time.time(), "videolar": {}}
    f.write_text(json.dumps(y), encoding="utf-8")
    rapor["yedek"] = f.name
    if ilerle:
        ilerle("Marka ekleniyor", len(isler), 5)
    yazilan = []
    try:
        for e in isler:
            r = V.cagri(lambda: yt.videos().list(part="snippet", id=e["id"]).execute(), V.OKU, kota, log)
            if not r.get("items"):
                continue
            sn = r["items"][0]["snippet"]
            d = video_degisimi({"aciklama": sn.get("description", ""), "etiketler": sn.get("tags", []), "kilitli": e["kilitli"]})
            if not d["etiket"][1] and d["aciklama"] is None:
                continue
            y["videolar"][e["id"]] = {k: sn.get(k) for k in ("title", "description", "tags", "categoryId", "defaultLanguage")}
            f.write_text(json.dumps(y, ensure_ascii=False), encoding="utf-8")
            body = {"id": e["id"], "snippet": {"title": sn["title"], "description": d["aciklama"] if d["aciklama"] is not None else sn.get("description", ""),
                                               "categoryId": sn.get("categoryId", "24")}}
            tags = d["etiket"][0]
            if tags:
                body["snippet"]["tags"] = tags
            if sn.get("defaultLanguage"):
                body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
            V.cagri(lambda: yt.videos().update(part="snippet", body=body).execute(), V.YAZ, kota, log)
            yazilan.append((e["id"], tags, d["aciklama"]))
            rapor["yapilan"] += 1
            if ilerle_sira:
                ilerle_sira(rapor["yapilan"])
            log(f"  🏷️ Marka eklendi: {e['baslik'][:55]}" + (" 🔒" if e["kilitli"] else ""))
    except V.KotaDoldu as k:
        rapor["kuyruk"] = True
        log(f"⏸ YouTube günlük limiti/bütçe doldu ({str(k)[:60]}). Kalanlar kuyrukta: yarın aynı '② Uygula'ya bas.")
    rapor["kalan"] = max(0, len(isler) - rapor["yapilan"])
    state["marka_kuyruk"] = {"t": time.time(), "kalan": rapor["kalan"]} if rapor["kuyruk"] else None
    kaydet(state)
    for i in range(0, len(yazilan), 50):   # dogrulama: gercekten yazilmis mi (50'li gruplar = 1 kota birimi)
        grup = yazilan[i:i + 50]
        try:
            r = V.cagri(lambda: yt.videos().list(part="snippet", id=",".join(g[0] for g in grup)).execute(), V.OKU, kota, log)
        except V.KotaDoldu:
            break
        gor = {it["id"]: it["snippet"] for it in r.get("items", [])}
        for vid, tags, acik in grup:
            sn = gor.get(vid, {})
            ok = (acik is None or BAS in sn.get("description", "")) and all(t.lower() in {x.lower() for x in sn.get("tags", [])} for t in tags if t in ETIKETLER)
            rapor["dogrulama"]["ok" if ok else "fark"] += 1
    return rapor


def geri_al(yt, log=print, bekle=(2, 4, 8, 16)):
    fs = sorted(YEDEK.glob("marka_*.json")) if YEDEK.exists() else []
    if not fs:
        raise RuntimeError("Geri alınacak marka yedeği yok.")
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
        if o.get("tags"):
            body["snippet"]["tags"] = o["tags"]
        if sn.get("defaultLanguage"):
            body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
        V.cagri(lambda: yt.videos().update(part="snippet", body=body).execute(), V.YAZ, kota, log, bekle)
        n += 1
    f.rename(f.with_suffix(".geri_alindi"))
    return n
