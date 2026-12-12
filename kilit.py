# -*- coding: utf-8 -*-
"""Islenmis videolar kilidi: islenmis_videolar.json. Kilitli videonun metni (baslik/aciklama/etiket) program tarafindan DEGISTIRILMEZ.
Kilidi sadece  --yeniden-optimize <id>  bayragi acar. Gemini yerine yedek sablonla yazilan video kilitlenmez: 'inceleme_bekliyor'."""
import datetime as dt
import json
import os
from pathlib import Path

DOSYA = Path(__file__).parent / "islenmis_videolar.json"


def _simdi():
    return dt.datetime.now().isoformat(timespec="seconds")


def _oku():
    try:
        d = json.loads(DOSYA.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("videolar"), dict) else None
    except Exception:
        return None


def _yaz(d):
    tmp = DOSYA.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DOSYA)


def ilk_kurulum(idler):
    """Dosya YOKSA: kanaldaki mevcut tum videolari kilitli ekler. Donus: eklenen sayi (dosya vardiysa 0)."""
    idler = [i for i in idler if i]
    if DOSYA.exists() or not idler:
        return 0
    t = _simdi()
    _yaz({"surum": 1, "olusturuldu": t, "videolar": {i: {"durum": "kilitli", "t": t, "kaynak": "ilk_calistirma"} for i in idler}})
    return len(idler)


def durum(vid):
    d = _oku()
    return ((d or {}).get("videolar", {}).get(vid) or {}).get("durum")


def kilitli_idler():
    d = _oku() or {"videolar": {}}
    return {i for i, v in d["videolar"].items() if v.get("durum") == "kilitli"}


def kilitli_mi(vid):
    return durum(vid) == "kilitli"


def bekleyenler():
    d = _oku() or {"videolar": {}}
    return [i for i, v in d["videolar"].items() if v.get("durum") == "inceleme_bekliyor"]


def isle_kaydet(vid, kaynak, dogrulandi=True):
    """Basarili yazimdan sonra: Gemini ile yazildi VE tekrar okunup dogrulandiysa KILITLI; sablonla yazildiysa ya da dogrulanamadiysa 'inceleme_bekliyor'."""
    d = _oku() or {"surum": 1, "olusturuldu": _simdi(), "videolar": {}}
    bekle = kaynak == "sablon" or not dogrulandi
    d["videolar"][vid] = {"durum": "inceleme_bekliyor" if bekle else "kilitli", "t": _simdi(), "kaynak": kaynak}
    _yaz(d)


def ac(vid):
    """--yeniden-optimize: kilidi acar ('acik'); basarili yazimdan sonra tekrar kilitlenir."""
    d = _oku() or {"surum": 1, "olusturuldu": _simdi(), "videolar": {}}
    e = d["videolar"].get(vid) or {}
    d["videolar"][vid] = {**e, "durum": "acik", "t": _simdi(), "yeniden_optimize": _simdi()}
    _yaz(d)
