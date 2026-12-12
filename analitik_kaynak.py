# -*- coding: utf-8 -*-
"""Kanalin KENDI YouTube Analytics sinyalleri (anahtar kelime bankasi icin): arama terimleri + en iyi tutan videolarin konulari.
Izin yoksa sessizce bos doner. search.list KULLANILMAZ (kota pahali)."""
import datetime as dt
import re
import time

_FILL = {"music", "sounds", "sound", "loop", "loops", "animation", "video", "videos", "hd", "ambience", "ambiance", "ambient", "hour", "hours",
         "minute", "minutes", "min", "mins", "second", "seconds", "for", "no", "ads", "the", "a", "an", "and", "of", "in", "with", "to", "relaxing",
         "sleep", "study", "relax", "meditation", "4k"}


def konu_kelimeleri(baslik, adet=4):
    """'Cozy Cabin Ambience | 1 Hour Rain' -> 'cozy cabin rain' (ana baslik + ayrintidan icerik kelimeleri)."""
    ws = re.findall(r"[^\W\d_]+", str(baslik).lower())
    out = [w for w in ws if w not in _FILL and len(w) > 2]
    return " ".join(dict.fromkeys(out))[:60].rsplit(" ", max(0, len(out) - adet))[0] if out else ""


def _tarih(gun):
    bit = dt.date.today() - dt.timedelta(days=1)
    return str(bit - dt.timedelta(days=gun)), str(bit)


def arama_terimleri(an, gun=90, adet=25):
    """YT_SEARCH trafik kaynagindaki gercek arama ifadeleri (en cok izlenenden)."""
    bas, bit = _tarih(gun)
    r = an.reports().query(ids="channel==MINE", startDate=bas, endDate=bit, metrics="views", dimensions="insightTrafficSourceDetail",
                           filters="insightTrafficSourceType==YT_SEARCH", sort="-views", maxResults=adet).execute()
    out = []
    for row in r.get("rows") or []:
        t = re.sub(r"\s+", " ", str(row[0]).lower()).strip()
        if 3 <= len(t) <= 60 and t not in out:
            out.append(t)
    return out


def en_iyi_konular(an, plan, gun=90, adet=5, min_izlenme=5):
    """En yuksek ortalama izlenme yuzdesi (tutma) olan videolarin konu kelimeleri."""
    bas, bit = _tarih(gun)
    r = an.reports().query(ids="channel==MINE", startDate=bas, endDate=bit, metrics="views,averageViewPercentage", dimensions="video",
                           sort="-views", maxResults=100).execute()
    baslik = {p["id"]: p["old"]["title"] for p in plan}
    adaylar = [(float(x[2]), x[0]) for x in (r.get("rows") or []) if float(x[1]) >= min_izlenme and x[0] in baslik]
    out = []
    for _avp, vid in sorted(adaylar, reverse=True)[:adet]:
        k = konu_kelimeleri(baslik[vid])
        if k and k not in out:
            out.append(k)
    return out


def arama(state, servis, gun=90):
    """Kanalin YT_SEARCH arama terimleri (3 gun onbellek). Izin yoksa []."""
    c = state.get("kanal_sinyal") or {}
    if c.get("arama") and time.time() - c.get("t_arama", 0) < 3 * 86400:
        return c["arama"]
    an = servis() if servis else None
    if not an:
        return []
    try:
        d = arama_terimleri(an, gun)
    except Exception:
        return []
    if d:
        c = state.setdefault("kanal_sinyal", {})
        c["arama"], c["t_arama"] = d, time.time()
    return d


def konular(state, plan, servis, top_titles=(), gun=90):
    """En iyi tutan 5 videonun konulari (analitik); izin yoksa izlenmesi en yuksek 5 videonun konulari (yedek). 3 gun onbellek."""
    c = state.get("kanal_sinyal") or {}
    if c.get("konular") and time.time() - c.get("t_konu", 0) < 3 * 86400:
        return c["konular"]
    an = servis() if servis else None
    out = []
    if an:
        try:
            out = en_iyi_konular(an, plan, gun)
        except Exception:
            out = []
        if out:
            c = state.setdefault("kanal_sinyal", {})
            c["konular"], c["t_konu"] = out, time.time()
            return out
    return [k for k in dict.fromkeys(konu_kelimeleri(t) for t in list(top_titles)[:5]) if k]


def sinyaller(state, plan, servis, top_titles=()):
    return {"arama": arama(state, servis), "konular": konular(state, plan, servis, top_titles)}
