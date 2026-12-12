# -*- coding: utf-8 -*-
"""marka.py testleri (sahte YouTube): python -m unittest test_marka"""
import glob
import os
import unittest

import marka as M
import vitrin as V
from test_vitrin import KRED, SahteYT, kanal, vid


def temizle():
    for f in glob.glob(str(V.YEDEK / "marka_*")):
        os.remove(f)


class Birim(unittest.TestCase):
    def test_blok_cogalmaz_ve_tam_geri_doner(self):
        for d in ("", "kisa", kanal()[0]["aciklama"], "x\n", "a\n\nb\n\n"):
            y = M.blok_ekle(d)
            self.assertEqual(M.blok_ekle(y), y)
            self.assertEqual(y.count(M.BAS), 1)
            self.assertEqual(M.blok_sil(y), d)

    def test_krediler_ve_ilk150_korunur(self):
        d = kanal()[0]["aciklama"]
        y = M.blok_ekle(d)
        self.assertTrue(y.startswith(d))
        self.assertIn("@EnchantedLoopsTV", y)
        self.assertIn("sub_confirmation=1", y)

    def test_etiket_ekler_tekrar_etmez_butce(self):
        t, ek, at = M.etiket_birlestir(["cozy", "cabin"])
        self.assertEqual(set(ek), set(M.ETIKETLER))
        t2, ek2, _ = M.etiket_birlestir(t)
        self.assertEqual(ek2, [])
        self.assertLessEqual(M.etiket_uzunluk(t), 490)
        dolu = [f"cozy tag number {i:02d}" for i in range(22)]
        self.assertGreater(M.etiket_uzunluk(dolu), 440)
        # kilitli: mevcut hicbiri atilmaz
        tk, ekk, atk = M.etiket_birlestir(dolu, kilitli=True)
        self.assertEqual(atk, [])
        self.assertTrue(set(dolu) <= set(tk))
        self.assertLessEqual(M.etiket_uzunluk(tk), 490)
        # kilitsiz: en sondaki etiket atilir, marka girer
        tu, eku, atu = M.etiket_birlestir(dolu + [f"extra tag {i}" for i in range(5)])
        self.assertLessEqual(M.etiket_uzunluk(tu), 490)
        self.assertTrue(all(m in tu for m in eku))


class Uygulama(unittest.TestCase):
    def tearDown(self):
        temizle()

    def test_baslik_krediler_degismez_iki_tur_cogalmaz(self):
        vs = kanal()
        yt = SahteYT(vs)
        plan = M.plan_kur(vs)
        self.assertEqual(len(plan["videolar"]), len(vs))
        r = M.uygula(yt, plan, {}, lambda s: None, kota_anahtar="g")
        self.assertEqual(r["yapilan"], len(vs))
        self.assertEqual(r["dogrulama"]["fark"], 0)
        for x in vs:
            s = yt.v[x["id"]]
            self.assertEqual(s["title"], x["baslik"])
            for satir in KRED.splitlines():
                self.assertIn(satir, s["description"])
            self.assertEqual(s["description"].count(M.BAS), 1)
            self.assertTrue(set(M.ETIKETLER) <= set(s["tags"]))
            self.assertTrue(set(x["etiketler"]) <= set(s["tags"]))
        yazma = yt.yazma
        for x in vs:
            x["aciklama"], x["etiketler"] = yt.v[x["id"]]["description"], yt.v[x["id"]]["tags"]
        plan2 = M.plan_kur(vs)
        self.assertEqual(plan2["videolar"], [])
        M.uygula(yt, plan2, {}, lambda s: None, kota_anahtar="g")
        self.assertEqual(yt.yazma, yazma)

    def test_kilitli_atla(self):
        vs = kanal()
        yt = SahteYT(vs)
        plan = M.plan_kur(vs)
        r = M.uygula(yt, plan, {}, lambda s: None, kilitli_atla=True, kota_anahtar="g")
        kilitli = [x for x in vs if x["kilitli"]][0]
        self.assertNotIn(M.BAS, yt.v[kilitli["id"]]["description"])
        self.assertEqual(r["atlanan"], 1)

    def test_kota_kuyruk_ve_devam(self):
        vs = kanal()
        yt = SahteYT(vs, kota_sonra=3)
        st = {}
        r = M.uygula(yt, M.plan_kur(vs), st, lambda s: None, kota_anahtar="g")
        self.assertTrue(r["kuyruk"])
        self.assertTrue(st["marka_kuyruk"])
        yt.kota_sonra = None
        for x in vs:
            x["aciklama"], x["etiketler"] = yt.v[x["id"]]["description"], yt.v[x["id"]]["tags"]
        r2 = M.uygula(yt, M.plan_kur(vs), st, lambda s: None, kota_anahtar="g2")
        self.assertFalse(r2["kuyruk"])
        self.assertEqual(M.plan_kur([{**x, "aciklama": yt.v[x["id"]]["description"], "etiketler": yt.v[x["id"]]["tags"]} for x in vs])["videolar"], [])

    def test_geri_al(self):
        vs = kanal()
        yt = SahteYT(vs)
        M.uygula(yt, M.plan_kur(vs), {}, lambda s: None, kota_anahtar="g")
        V.time.sleep = lambda s: None
        n = M.geri_al(yt)
        self.assertEqual(n, len(vs))
        for x in vs:
            self.assertEqual(yt.v[x["id"]]["description"], x["aciklama"])
            self.assertEqual(yt.v[x["id"]]["tags"], x["etiketler"])


if __name__ == "__main__":
    unittest.main()
