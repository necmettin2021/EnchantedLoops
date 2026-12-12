# -*- coding: utf-8 -*-
"""atif.py testleri (sahte YouTube): python -m unittest test_atif"""
import glob
import os
import unittest

import atif as A
import vitrin as V
from test_vitrin import KRED, SahteYT, kanal

N = A._n
SATIR_A = "Music: Cozy Fire by Kevin MacLeod (incompetech.com) Licensed under CC BY 4.0"
SATIR_B = "Track: Snow Walk by Someone - https://example.org/snow (CC BY)"
AYAR = "Cozy Fire - Kevin MacLeod\ncabin | Snow Walk - Someone\nDogrulanamaz Sarki - Biri\nHenuz Bakilmadi - X"
CACHE = {N("Cozy Fire - Kevin MacLeod"): {"durum": "gerekli", "lisans": "CC BY 4.0", "satir": SATIR_A, "kaynak": "https://incompetech.com"},
         N("Snow Walk - Someone"): {"durum": "gerekli", "lisans": "CC BY", "satir": SATIR_B, "kaynak": "https://example.org/snow"},
         N("Dogrulanamaz Sarki - Biri"): {"durum": "dogrulanamadi"}}


def temizle():
    for f in glob.glob(str(V.YEDEK / "atif_*")):
        os.remove(f)


class Birim(unittest.TestCase):
    def test_ekle_cogalmaz_ve_krediler_durur(self):
        d = kanal()[0]["aciklama"]
        y = A.aciklama_ekle(d, [SATIR_A])
        self.assertIn(SATIR_A, y)
        self.assertEqual(A.aciklama_ekle(y, [SATIR_A]), y)
        for satir in KRED.splitlines():
            self.assertIn(satir, y)

    def test_mevcut_music_blogunun_sonuna_ekler(self):
        d = "Cozy cabin.\n\n🎵 Music\nMusic: Eski Parca by X\n\n#CozyAmbience #Cabin"
        y = A.aciklama_ekle(d, [SATIR_A])
        self.assertEqual(y.count("🎵 Music"), 1)
        self.assertLess(y.index("Eski Parca"), y.index("Cozy Fire"))
        self.assertTrue(y.endswith("#CozyAmbience #Cabin"))
        self.assertLess(y.index("Cozy Fire"), y.index("#CozyAmbience"))

    def test_hashtag_oncesine_yeni_blok(self):
        y = A.aciklama_ekle("Metin.\n\n#Cozy #Cabin", [SATIR_A])
        self.assertLess(y.index("Cozy Fire"), y.index("#Cozy"))
        self.assertIn("🎵 Music", y)

    def test_bos_ve_kisa(self):
        for d in ("", "kisa"):
            y = A.aciklama_ekle(d, [SATIR_A])
            self.assertIn(SATIR_A, y)
            self.assertEqual(A.aciklama_ekle(y, [SATIR_A]), y)

    def test_plan_sadece_dogrulanmis_atif_ekler(self):
        vs = kanal()
        for v in vs:
            v["aciklama"] = "Plain text."
        p = A.plan_kur(vs, AYAR, CACHE)
        tum = {s for e in p["videolar"] for s in e["eksik"]}
        self.assertEqual(tum, {SATIR_A, SATIR_B})
        self.assertIn("Dogrulanamaz Sarki - Biri", p["dogrulanamadi"])
        self.assertIn("Henuz Bakilmadi - X", p["arastirilmadi"])
        # 'cabin' kosullu parca yalniz basliginda cabin gecen videolarda
        for e in p["videolar"]:
            if SATIR_B in e["eksik"]:
                self.assertIn("cabin", e["baslik"].lower())

    def test_zaten_olan_atif_atlanir_ve_bilinmeyen_riskli(self):
        vs = kanal()
        vs[0]["aciklama"] = "Text\n\n🎵 Music\n" + SATIR_A
        p = A.plan_kur(vs, AYAR, CACHE)
        self.assertNotIn(vs[0]["id"], [e["id"] for e in p["videolar"] if SATIR_A in e["eksik"]])
        p2 = A.plan_kur(vs, "", {})
        self.assertEqual(len(p2["riskli"]), len(vs))
        self.assertEqual(p2["videolar"], [])


class Uygulama(unittest.TestCase):
    def tearDown(self):
        temizle()

    def test_baslik_degismez_iki_tur_cogalmaz_geri_al(self):
        vs = kanal()
        yt = SahteYT(vs)
        p = A.plan_kur(vs, AYAR, CACHE)
        self.assertGreater(len(p["videolar"]), 0)
        r = A.uygula(yt, p, {}, lambda s: None, AYAR, CACHE, kota_anahtar="g")
        self.assertEqual(r["yapilan"], len(p["videolar"]))
        self.assertEqual(r["dogrulama"]["fark"], 0)
        for x in vs:
            s = yt.v[x["id"]]
            self.assertEqual(s["title"], x["baslik"])
            self.assertEqual(s["tags"], x["etiketler"])
            for satir in KRED.splitlines():
                self.assertIn(satir, s["description"])
        yazma = yt.yazma
        for x in vs:
            x["aciklama"] = yt.v[x["id"]]["description"]
        p2 = A.plan_kur(vs, AYAR, CACHE)
        self.assertEqual(p2["videolar"], [])
        A.uygula(yt, p2, {}, lambda s: None, AYAR, CACHE, kota_anahtar="g")
        self.assertEqual(yt.yazma, yazma)
        V.time.sleep = lambda s: None
        n = A.geri_al(yt)
        self.assertEqual(n, len(p["videolar"]))
        for x in kanal():
            self.assertEqual(yt.v[x["id"]]["description"], x["aciklama"])

    def test_kota_kuyruk(self):
        vs = kanal()
        yt = SahteYT(vs, kota_sonra=2)
        st = {}
        r = A.uygula(yt, A.plan_kur(vs, AYAR, CACHE), st, lambda s: None, AYAR, CACHE, kota_anahtar="g")
        self.assertTrue(r["kuyruk"])
        self.assertTrue(st["atif_kuyruk"])


if __name__ == "__main__":
    unittest.main()
