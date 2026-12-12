# -*- coding: utf-8 -*-
"""Yorum yoneticisi: secili/en iyi videolara kanal adina yorum yazar (siradaki video + oynatma listesi baglantisi).
YouTube API yorumu SABITLEYEMEZ: sabitlemek icin yorumun dogrudan baglantisi verilir (tek tikla Studio'da sabitle).
Ayri izin dosyasi: token_yorum.json (mevcut Google girisine DOKUNMAZ). Yazma 50 kota birimi; spam filtresi icin tek seferde en fazla 10 yorum."""
import datetime as dt
import json
import time
import zlib
from pathlib import Path

import vitrin as V

ROOT = Path(__file__).parent
SC_YORUM = "https://www.googleapis.com/auth/youtube.force-ssl"
TOKEN = ROOT / "token_yorum.json"
YEDEK = V.YEDEK
EN_FAZLA = 10
SABLONLAR = [
    "Thanks for watching! 🌲 Next cozy scene for you: {baslik} → {vurl}{liste}",
    "If this one made your evening calmer, you might also love {baslik}: {vurl}{liste}",
    "Glad you're here. Keep the cozy going with {baslik} → {vurl}{liste}",
    "Cozy vibes continue here: {baslik} {vurl}{liste}",
]


def servis():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        if not TOKEN.exists():
            return None
        cr = Credentials.from_authorized_user_file(str(TOKEN), [SC_YORUM])
        if not cr.valid:
            if not cr.refresh_token:
                return None
            cr.refresh(Request())
            TOKEN.write_text(cr.to_json(), encoding="utf-8")
        return build("youtube", "v3", credentials=cr, cache_discovery=False)
    except Exception:
        return None


def baglan(log=print):
    from google_auth_oauthlib.flow import InstalledAppFlow
    cs = ROOT / "client_secret.json"
    if not cs.exists():
        raise RuntimeError("client_secret.json yok: önce Google'a bağlan.")
    log("Tarayıcıda izin sayfası açıldı: hesabını seç ve 'izin ver' (en çok 5 dk beklerim)…")
    flow = InstalledAppFlow.from_client_secrets_file(str(cs), [SC_YORUM])
    try:
        cr = flow.run_local_server(port=0, timeout_seconds=300)
    except TypeError:
        cr = flow.run_local_server(port=0)
    TOKEN.write_text(cr.to_json(), encoding="utf-8")


def metin_yap(vid_id, oneri, pid):
    """Deterministik ama videolar arasinda degisen sablon (ayni metni her yere yapistirma = spam gorunur)."""
    sab = SABLONLAR[zlib.crc32(vid_id.encode()) % len(SABLONLAR)]
    liste = f"\n🎞️ Full playlist: {V.liste_url(pid)}" if pid else ""
    return sab.format(baslik=(oneri["baslik"] or "")[:70].replace("<", "").replace(">", ""), vurl=V.video_url(oneri["id"]), liste=liste)[:1000]


def plan_kur(Vs, pidmap, secili=None, yazilmis=None, simdi=None, en_fazla=EN_FAZLA):
    """secili: bos ise en iyi 5 + son 7 gunde yuklenenler. yazilmis: {video_id: ...} daha once yazilanlar (tekrar yazilmaz)."""
    simdi = simdi or time.time()
    yazilmis = yazilmis or {}
    sirali = sorted(Vs, key=lambda v: (-v["skor"], v["id"]))
    oneri = V.oneri_sirasi(Vs, simdi)
    if secili:
        hedef = [v for v in sirali if v["id"] in set(secili)]
    else:
        yeni = [v for v in sirali if v.get("yayin_ts") and 0 <= simdi - v["yayin_ts"] <= 7 * 86400]
        hedef = (sirali[:5] + [v for v in yeni if v not in sirali[:5]])
    out, atlanan = [], []
    for v in hedef:
        if v["id"] in yazilmis:
            atlanan.append({"id": v["id"], "baslik": v["baslik"], "neden": "bu videoya daha önce yorum yazdım"})
            continue
        ks = [k for k in V.tema_bul(v) if pidmap.get(k)]
        ana = ks[0] if ks else ("best" if pidmap.get("best") else None)
        pid = pidmap.get(ana) if ana else None
        pool = [u for u in oneri if u["id"] != v["id"]]   # Shorts + ilk yuklenen eski videolar onerilmez; yeni/iyi once
        tema = [u for u in pool if not ks or ks[0] in V.tema_bul(u)] or pool
        if not tema:
            continue
        out.append({"id": v["id"], "baslik": v["baslik"], "oneri": {"id": tema[0]["id"], "baslik": tema[0]["baslik"]}, "liste": pid, "metin": metin_yap(v["id"], tema[0], pid)})
    if len(out) > en_fazla:
        atlanan += [{"id": x["id"], "baslik": x["baslik"], "neden": f"tek seferde en fazla {en_fazla} yorum (spam filtresi); sonra tekrar çalıştır"} for x in out[en_fazla:]]
        out = out[:en_fazla]
    return {"yorumlar": out, "atlanan": atlanan, "kota": {"yazma": len(out), "okuma": len(out), "birim": len(out) * V.YAZ + len(out)}, "zaman": simdi}


def kanal_id(yt):
    return yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]


def zaten_var(yt, vid, benim):
    """Kanalin bu videoda bizim bicimde (video/liste baglantili) bir ust yorumu var mi?"""
    try:
        r = yt.commentThreads().list(part="snippet", videoId=vid, maxResults=50, order="relevance", textFormat="plainText").execute()
    except Exception:
        return None
    for t in r.get("items", []):
        sn = t["snippet"]["topLevelComment"]["snippet"]
        yaz = ((sn.get("authorChannelId") or {}).get("value"))
        if yaz == benim and ("youtu.be/" in sn.get("textDisplay", "") or "playlist?list=" in sn.get("textDisplay", "")):
            return t["id"]
    return None


def incele(yt, Vs, pidmap, state, secili=None, log=print):
    p = plan_kur(Vs, pidmap, secili, state.get("yorumlar"))
    try:
        benim = kanal_id(yt)
        kalan = []
        for y in p["yorumlar"]:
            if zaten_var(yt, y["id"], benim):
                p["atlanan"].append({"id": y["id"], "baslik": y["baslik"], "neden": "kanalın bu videoda zaten bağlantılı yorumu var"})
            else:
                kalan.append(y)
        p["yorumlar"] = kalan
        p["kota"] = {"yazma": len(kalan), "okuma": len(kalan), "birim": len(kalan) * V.YAZ + len(kalan)}
    except Exception as e:
        p.setdefault("uyarilar", []).append("Mevcut yorumlar kontrol edilemedi: " + str(e)[:80])
    for y in p["yorumlar"]:
        log(f"   • {y['baslik'][:50]} ← {y['metin'][:70].replace(chr(10), ' ')}…")
    for a in p["atlanan"]:
        log(f"   • (atlandı) {a['baslik'][:45]}: {a['neden']}")
    return p


def _izin_hatasi(e):
    s = str(e)
    return "insufficientPermissions" in s or "forbidden" in s.lower() and "scope" in s.lower() or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in s


def uygula(ytk, plan, state, kaydet, log=print, ilerle=None, ilerle_sira=None, kota_anahtar=None):
    """ytk: yorum izinli servis. Donus: rapor {yazilan, atlanan, kuyruk, baglantilar}."""
    kota = V.Kota(state, kota_anahtar or str(int(time.time() // 86400)))
    YEDEK.mkdir(exist_ok=True)
    f = YEDEK / f"yorum_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    y = {"zaman": time.time(), "yorumlar": []}
    f.write_text(json.dumps(y), encoding="utf-8")
    rapor = {"yazilan": 0, "atlanan": [], "kuyruk": False, "baglantilar": [], "yedek": f.name}
    if ilerle:
        ilerle("Yorumlar yazılıyor", max(1, len(plan["yorumlar"])), 5)
    try:
        for e in plan["yorumlar"]:
            try:
                r = V.cagri(lambda: ytk.commentThreads().insert(part="snippet", body={"snippet": {"videoId": e["id"], "topLevelComment": {"snippet": {"textOriginal": e["metin"]}}}}).execute(),
                            V.YAZ, kota, log)
            except V.KotaDoldu:
                raise
            except Exception as ex:
                s = str(ex)
                if "commentsDisabled" in s or "disabled comments" in s.lower():
                    rapor["atlanan"].append({"baslik": e["baslik"], "neden": "bu videoda yorumlar kapalı"})
                    log(f"  ⏭ Yorumlar kapalı: {e['baslik'][:45]}")
                    continue
                if _izin_hatasi(ex):
                    raise RuntimeError("Yorum izni yok. '🔑 Yorum izni ver' düğmesine bas (tek seferlik), sonra tekrar dene.")
                rapor["atlanan"].append({"baslik": e["baslik"], "neden": s[:80]})
                log(f"  ⚠️ Yazılamadı ({e['baslik'][:40]}): {s[:80]}")
                continue
            cid = r["snippet"]["topLevelComment"]["id"]
            y["yorumlar"].append({"video": e["id"], "thread": r["id"], "comment": cid})
            f.write_text(json.dumps(y, ensure_ascii=False), encoding="utf-8")
            state.setdefault("yorumlar", {})[e["id"]] = {"thread": r["id"], "comment": cid, "t": time.time()}
            kaydet(state)
            rapor["yazilan"] += 1
            rapor["baglantilar"].append({"baslik": e["baslik"], "sabitle": f"https://www.youtube.com/watch?v={e['id']}&lc={cid}"})
            if ilerle_sira:
                ilerle_sira(rapor["yazilan"])
            log(f"  💬 Yorum yazıldı: {e['baslik'][:50]}")
    except V.KotaDoldu as k:
        rapor["kuyruk"] = True
        log(f"⏸ Günlük limit/bütçe doldu ({str(k)[:60]}). Kalan yorumlar için yarın aynı '② Uygula'ya bas.")
    return rapor


def geri_al(ytk, state, kaydet, log=print, bekle=(2, 4, 8, 16)):
    fs = sorted(YEDEK.glob("yorum_*.json")) if YEDEK.exists() else []
    if not fs:
        raise RuntimeError("Geri alınacak yorum yedeği yok.")
    f = fs[-1]
    d = json.loads(f.read_text(encoding="utf-8"))
    kota = V.Kota({}, "geri", limit=10 ** 9, pay=0)
    n = 0
    for c in d.get("yorumlar", []):
        try:
            V.cagri(lambda: ytk.comments().delete(id=c["comment"]).execute(), V.YAZ, kota, log, bekle)
            state.get("yorumlar", {}).pop(c["video"], None)
            n += 1
        except Exception as ex:
            log("  ! silinemedi (zaten silinmiş olabilir): " + str(ex)[:60])
    kaydet(state)
    f.rename(f.with_suffix(".geri_alindi"))
    return n
