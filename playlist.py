# -*- coding: utf-8 -*-
"""Oynatma listesi otomasyonu: videolari konularina gore listelere koyar (izleme suresi/oturum suresi icin), eksik listeleri acar.
Sadece yeni uyelik ekler; var olan listeleri ve sirayi bozmaz, hicbir seyi silmez."""
import re
import time

# (anahtar, liste basligi, aciklama, regex)  -- oncelik sirasi: bir videoya en fazla 2 konu
TEMALAR = [
    ("christmas", "🎄 Cozy Christmas Ambience | Fireplace, Snow & Carols",
     "Cozy Christmas ambience videos: crackling fireplaces, snowy cabins, carols and holiday warmth for sleep, study and relaxation.",
     r"christmas|santa|reindeer|carol|holiday|xmas|noel"),
    ("autumn", "🍂 Cozy Autumn Ambience | Falling Leaves, Rain & Fire",
     "Autumn ambience loops: falling leaves, rain, warm cabins and cozy fireplaces for relaxing, reading and sleeping.",
     r"autumn|\bfall\b|falling leaves|pumpkin|halloween"),
    ("winter", "❄️ Winter Cabin & Snowfall Ambience",
     "Snowy winter cabin ambience: falling snow, warm lanterns and quiet nights to relax, study and sleep.",
     r"winter|snow|blizzard|frozen|moonlit"),
    ("medieval", "🏰 Medieval & Fairytale Cozy Ambience",
     "Medieval taverns, castles, watermills and fairytale cottages: cozy ambience for sleep, focus and daydreaming.",
     r"medieval|castle|dungeon|tavern|fairytale|fairy tale|watermill|enchanted"),
    ("fireplace", "🔥 Fireplace Crackling Sounds | Cozy Ambience",
     "Crackling fireplace ambience loops for sleep, studying, reading and relaxing evenings.",
     r"fireplace|crackling|burning logs|hearth|campfire|fire\b"),
    ("rain", "🌧️ Rain Sounds & Rainy Day Ambience for Sleep",
     "Gentle rain and rainy day ambience for deep sleep, focus and stress relief.",
     r"\brain|rainy|thunder|storm|drizzle"),
    ("forest", "🌲 Enchanted Forest & Nature Ambience",
     "Forest, river, waterfall and wildlife ambience: calm nature loops for relaxation, meditation and sleep.",
     r"forest|river|stream|waterfall|nature|deer|woods|lake|meadow"),
    ("library", "📚 Cozy Library, Jazz & Study Ambience",
     "Cozy library, jazz and study ambience: soft music and warm spaces for focus, reading and work.",
     r"library|jazz|piano|study|coffee|cafe|café|dinner|reading"),
]


def _tema(video):
    metin = ((video.get("baslik") or "") + " " + (video.get("aciklama") or "")[:200]).lower()
    return [t for t in TEMALAR if re.search(t[3], metin)][:2]


def _kota_mi(e):
    s = str(e)
    return "quotaExceeded" in s or "dailyLimitExceeded" in s or "rateLimitExceeded" in s


def duzenle(yt, videolar, state, log, ilerle=None, azami=60):
    """videolar: [{id, baslik, aciklama}]. Donus: (eklenen, acilan, atlanan, kota_doldu)."""
    mevcut = {}   # tema anahtari -> {"id": liste, "uye": set(video id)}
    sayfa = None
    liste = []
    while True:
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=sayfa).execute()
        liste += r.get("items", [])
        sayfa = r.get("nextPageToken")
        if not sayfa:
            break
    baslik_map = {p["snippet"]["title"].strip().lower(): p["id"] for p in liste}

    def uyeler(pid):
        s, out = None, set()
        while True:
            r = yt.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50, pageToken=s).execute()
            out |= {i["contentDetails"]["videoId"] for i in r.get("items", [])}
            s = r.get("nextPageToken")
            if not s:
                return out
    eklenen = acilan = atlanan = 0
    kota = False
    ledger = state.setdefault("defter", {})
    isler = []
    for v in videolar:
        for t in _tema(v):
            if ledger.get(f"pl:{v['id']}:{t[0]}"):   # DEFTER: bu video bu listeye daha once konmus
                atlanan += 1
                continue
            isler.append((v, t))
    if not isler:
        log("📒 Bu videolar zaten konularına göre oynatma listelerinde.")
        return 0, 0, atlanan, False
    log(f"▶️ {len(isler)} yeni liste üyeliği eklenecek (bir çalıştırmada en fazla {azami}).")
    for i, (v, t) in enumerate(isler[:azami]):
        if ilerle:
            ilerle(i)
        anahtar = t[1].strip().lower()
        pid = baslik_map.get(anahtar)
        try:
            if not pid:
                r = yt.playlists().insert(part="snippet,status", body={"snippet": {"title": t[1][:150], "description": t[2][:4900], "defaultLanguage": "en"},
                                                                      "status": {"privacyStatus": "public"}}).execute()
                pid = baslik_map[anahtar] = r["id"]
                acilan += 1
                log(f"  🆕 Liste açıldı: {t[1]}")
            if t[0] not in mevcut or mevcut[t[0]]["id"] != pid:
                mevcut[t[0]] = {"id": pid, "uye": uyeler(pid)}
            if v["id"] not in mevcut[t[0]]["uye"]:
                yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": v["id"]}}}).execute()
                mevcut[t[0]]["uye"].add(v["id"])
                eklenen += 1
                log(f"  ➕ {v['baslik'][:45]} → {t[1][:30]}")
            ledger[f"pl:{v['id']}:{t[0]}"] = {"h": "ok", "t": int(time.time())}
        except Exception as e:
            if _kota_mi(e):
                kota = True
                log("  ⛔ YouTube günlük kotası doldu: kalanı yarın aynı düğmeyle devam eder.")
                break
            log(f"  ! {v['baslik'][:40]}: eklenemedi ({str(e)[:90]})")
    return eklenen, acilan, atlanan, kota
