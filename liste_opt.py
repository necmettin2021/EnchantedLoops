# -*- coding: utf-8 -*-
"""Oynatma listesi optimizasyonu (YALNIZ programin kendi listeleri: state['vitrin_listeler'] ve state['playlists']).
Fazlaysa siler, azsa ekler:
  - silinmis/gizli video ve tekrar eden ogeyi cikarir
  - MAX'i asan listeden en dusuk skorlu videolari (Santa sabit videosu hic) cikarir
  - MIN'in altindaki listeye temaya uyan en iyi videolari HEDEF'e kadar ekler
  - 3'ten az videosu olan ve doldurulamayan liste -> 'liste sil' ONERISI (yalniz senin izninle silinir)
Incele HICBIR SEY YAZMAZ. Uygula yedek alir; Geri al silinenleri geri koyar, eklenenleri kaldirir, silinen listeyi yeniden kurar."""
import datetime as dt
import json
import time

import vitrin as V

MIN, HEDEF, MAX = 5, 8, 25
YEDEK = V.YEDEK


def plan_kur(Vs, listeler, sahip, min_=MIN, hedef=HEDEF, max_=MAX):
    """Vs: skorlu video sozlukleri. listeler: [{'id','baslik','ogeler':[(vid,item)]}]. sahip: {anahtar|None: id}. Donus: plan."""
    by = {v["id"]: v for v in Vs}
    sirali = sorted(Vs, key=lambda v: (-v["skor"], v["id"]))
    anahtar_of = {pid: k for k, pid in (sahip or {}).items()}
    out = []
    for L in listeler:
        if L["id"] not in anahtar_of or L.get("ogeler") is None:
            continue
        k = anahtar_of[L["id"]]
        sil, ekle, gor = [], [], set()
        kal = []
        for vid, item in L["ogeler"]:
            if vid not in by:
                sil.append({"item": item, "video": vid, "baslik": "(silinmiş/gizli video)", "neden": "video artık herkese açık değil"})
            elif vid in gor:
                sil.append({"item": item, "video": vid, "baslik": by[vid]["baslik"], "neden": "listede iki kez var"})
            else:
                kal.append((vid, item))
                gor.add(vid)
        if len(kal) > max_:   # fazla: en dusuk skorlu cikar (sabit video kalir)
            aday = sorted([x for x in kal if not V.SABIT.search(by[x[0]]["baslik"] or "")], key=lambda x: by[x[0]]["skor"])
            for vid, item in aday[:len(kal) - max_]:
                sil.append({"item": item, "video": vid, "baslik": by[vid]["baslik"], "neden": f"liste {max_} videoyu aşıyor, en düşük skorlu"})
                kal.remove((vid, item))
        if len(kal) < min_ and k:   # az: temaya uyan en iyileri ekle
            uye = [v for v in sirali if (k == "best" or k in V.tema_bul(v)) and v["id"] not in gor and not v.get("supheli")]
            for v in uye[:max(0, hedef - len(kal))]:
                ekle.append({"video": v["id"], "baslik": v["baslik"]})
        sonra = len(kal) + len(ekle)
        out.append({"id": L["id"], "baslik": L["baslik"], "anahtar": k, "simdi": len(L["ogeler"]), "sonra": sonra, "sil": sil, "ekle": ekle,
                    "liste_sil": sonra < V.MIN_LISTE, "kalan": [{"video": v, "item": i} for v, i in kal]})
    yaz = sum(len(l["sil"]) + len(l["ekle"]) for l in out)
    return {"listeler": out, "kota": {"yazma": yaz, "okuma": 2 + len(out), "birim": yaz * V.YAZ + 2 + len(out)},
            "ayar": {"min": min_, "hedef": hedef, "max": max_}, "zaman": time.time()}


def incele(yt, state, Vs, log=print):
    sahip = {**{k: v for k, v in (state.get("playlists") or {}).items()}, **(state.get("vitrin_listeler") or {})}
    mevcut = V.listeleri_oku(yt)
    sahip_idler = set(sahip.values())
    for m in mevcut:
        if m["id"] in sahip_idler:
            m["ogeler"] = V.ogeleri_oku(yt, m["id"])
    p = plan_kur(Vs, mevcut, sahip)
    for l in p["listeler"]:
        log(f"   • {l['baslik']}: {l['simdi']} → {l['sonra']} video (−{len(l['sil'])} / +{len(l['ekle'])})" + ("  ⚠️ 3'ten az: silinmesi önerilir" if l["liste_sil"] else ""))
    return p


def uygula(yt, plan, state, kaydet, izin_liste_sil=(), log=print, ilerle=None, ilerle_sira=None, kota_anahtar=None):
    if plan["kota"]["yazma"] == 0 and not any(l["liste_sil"] and l["id"] in set(izin_liste_sil or ()) for l in plan["listeler"]):
        log("ℹ️ Listelerde değişecek bir şey yok (boş yedek açılmadı).")
        return {"yapilan": 0, "kalan": 0, "kuyruk": False, "yedek": "-", "dogrulama": []}
    kota = V.Kota(state, kota_anahtar or str(int(time.time() // 86400)))
    YEDEK.mkdir(exist_ok=True)
    f = YEDEK / f"liste_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    y = {"zaman": time.time(), "silinen": [], "eklenen": [], "silinen_listeler": []}
    f.write_text(json.dumps(y), encoding="utf-8")
    toplam = plan["kota"]["yazma"]
    n = 0
    rapor = {"yapilan": 0, "kalan": 0, "kuyruk": False, "yedek": f.name, "dogrulama": []}
    if ilerle:
        ilerle("Listeler optimize ediliyor", max(1, toplam), 5)
    kaydet_y = lambda: f.write_text(json.dumps(y, ensure_ascii=False), encoding="utf-8")
    try:
        for L in plan["listeler"]:
            pid = L["id"]
            for s in L["sil"]:
                y["silinen"].append({"pid": pid, "video": s["video"]})
                kaydet_y()
                V.cagri(lambda: yt.playlistItems().delete(id=s["item"]).execute(), V.YAZ, kota, log)
                n += 1
                if ilerle_sira:
                    ilerle_sira(n)
            for e in L["ekle"]:
                r = V.cagri(lambda: yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": e["video"]}}}).execute(),
                            V.YAZ, kota, log)
                y["eklenen"].append({"pid": pid, "item": r["id"], "video": e["video"]})
                kaydet_y()
                n += 1
                if ilerle_sira:
                    ilerle_sira(n)
            log(f"  ✅ {L['baslik']}: −{len(L['sil'])} / +{len(L['ekle'])}")
        for L in plan["listeler"]:   # 3'ten az kalan liste: yalniz izin verildiyse silinir
            if L["liste_sil"] and L["id"] in set(izin_liste_sil or ()):
                bilgi = V.cagri(lambda: yt.playlists().list(part="snippet", id=L["id"]).execute(), V.OKU, kota, log)["items"][0]["snippet"]
                kal = [x[0] for x in V.ogeleri_oku(yt, L["id"])]
                y["silinen_listeler"].append({"pid": L["id"], "anahtar": L["anahtar"], "baslik": bilgi.get("title"), "aciklama": bilgi.get("description", ""), "videolar": kal})
                kaydet_y()
                V.cagri(lambda: yt.playlists().delete(id=L["id"]).execute(), V.YAZ, kota, log)
                (state.get("vitrin_listeler") or {}).pop(L["anahtar"], None)
                kaydet(state)
                n += 1
                log(f"  🗑️ Liste silindi: {L['baslik']}")
    except V.KotaDoldu as k:
        rapor["kuyruk"] = True
        log(f"⏸ YouTube günlük limiti/bütçe doldu ({str(k)[:60]}). Kalan işler kuyrukta: yarın aynı '② Uygula'ya bas.")
    rapor["yapilan"], rapor["kalan"] = n, max(0, toplam - n)
    kaydet(state)
    for L in plan["listeler"]:   # dogrulama: gercek sayi
        if rapor["kuyruk"] or (L["liste_sil"] and L["id"] in set(izin_liste_sil or ())):
            continue
        try:
            say = len(V.ogeleri_oku(yt, L["id"]))
            rapor["dogrulama"].append({"liste": L["baslik"], "ok": say == L["sonra"], "not": f"{say} video (beklenen {L['sonra']})"})
        except Exception as e:
            rapor["dogrulama"].append({"liste": L["baslik"], "ok": False, "not": str(e)[:60]})
    return rapor


def geri_al(yt, state, kaydet, log=print, bekle=(2, 4, 8, 16)):
    fs = sorted(YEDEK.glob("liste_*.json")) if YEDEK.exists() else []
    if not fs:
        raise RuntimeError("Geri alınacak liste yedeği yok.")
    f = fs[-1]
    d = json.loads(f.read_text(encoding="utf-8"))
    kota = V.Kota({}, "geri", limit=10 ** 9, pay=0)
    n = 0
    for e in d.get("eklenen", []):   # eklenenleri kaldir
        try:
            V.cagri(lambda: yt.playlistItems().delete(id=e["item"]).execute(), V.YAZ, kota, log, bekle)
            n += 1
        except V.KotaDoldu:
            raise
        except Exception as ex:
            log("  ! ekleneni kaldıramadım: " + str(ex)[:60])
    sahip = state.setdefault("vitrin_listeler", {})
    for L in d.get("silinen_listeler", []):   # silinen listeyi yeniden kur
        r = V.cagri(lambda: yt.playlists().insert(part="snippet,status", body={"snippet": {"title": L["baslik"], "description": L["aciklama"], "defaultLanguage": "en"},
                                                                              "status": {"privacyStatus": "public"}}).execute(), V.YAZ, kota, log, bekle)
        for i, v in enumerate(L["videolar"]):
            V.cagri(lambda: yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": r["id"], "position": i, "resourceId": {"kind": "youtube#video", "videoId": v}}}).execute(),
                    V.YAZ, kota, log, bekle)
        if L.get("anahtar"):
            sahip[L["anahtar"]] = r["id"]
        n += 1
    ekli_listeler = {x["pid"] for x in d.get("silinen_listeler", [])}
    for s in d.get("silinen", []):   # silinen videolari ilgili listeye geri koy
        if s["pid"] in ekli_listeler:
            continue
        try:
            V.cagri(lambda: yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": s["pid"], "resourceId": {"kind": "youtube#video", "videoId": s["video"]}}}).execute(),
                    V.YAZ, kota, log, bekle)
            n += 1
        except V.KotaDoldu:
            raise
        except Exception as ex:   # video artik yoksa geri konamaz
            log("  ! geri konamadı (video yok/gizli?): " + str(ex)[:60])
    kaydet(state)
    f.rename(f.with_suffix(".geri_alindi"))
    return n
