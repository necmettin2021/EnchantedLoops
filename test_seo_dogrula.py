# -*- coding: utf-8 -*-
"""Birim testleri: python -m unittest test_seo_dogrula -v"""
import os
import tempfile
import unittest
from pathlib import Path

import seo_dogrula as s

GENEL = ["cozy animation", "relaxing loop", "ambient loop", "calming background"]
TAGS = [f"fireplace scene {i}" for i in range(20)]           # 20 benzersiz, ozel etiket
HASH = "\n\nA cozy cabin with rain.\n\n#cabin #fireplace"
SAAT = 3600


class Baslik(unittest.TestCase):
    def test_gecerli_baslik(self):
        self.assertEqual(s.baslik_hatalari("Cozy Cabin Ambience | 1 Hour Rain & Fireplace", SAAT), [])

    def test_70_karakter_siniri(self):
        t = "Cozy Cabin Ambience | 1 Hour " + "Rain " * 12
        self.assertTrue(any("at most 70" in h for h in s.baslik_hatalari(t, SAAT)))
        self.assertEqual(len("Cozy Cabin Ambience | 1 Hour " + "x" * 41), 70)
        self.assertEqual(s.baslik_hatalari("Cozy Cabin Ambience | 1 Hour " + "x" * 41, SAAT), [])

    def test_yasak_kaliplar(self):
        for t in ["Rain Sounds | 1 Hour for Sleep", "Rain Sounds | 1 Hour to Sleep", "Rain | 1 Hour to Relax", "Rain | 1 Hour for Relaxing",
                  "Cozy Cabin | 1 Hour Sleep & Relaxation", "Cozy Cabin | 1 Hour Sleep and Relaxation", "Relaxing Music | 1 Hour Rain",
                  "Rain | 1 Hour Meditation", "Rain | 1 Hour 4K", "Rain | 1 Hour HDR", "Rain | 1 Hour 4 K"]:
            self.assertTrue(s.baslik_hatalari(t, SAAT), t)

    def test_izinli_benzer_kelimeler(self):
        self.assertEqual(s.baslik_hatalari("Cozy Sleeping Cat by the Fire | 1 Hour Purring", SAAT), [])   # 'Sleeping' tek basina yasak degil
        self.assertEqual(s.baslik_hatalari("Rain on Window | 1 Hour Study Cafe Mood", SAAT), [])

    def test_emoji(self):
        self.assertTrue(any("emoji" in h for h in s.baslik_hatalari("Cozy Cabin ❄️ | 1 Hour Snow", SAAT)))
        self.assertTrue(any("emoji" in h for h in s.baslik_hatalari("Cozy Cabin 🔥 | 1 Hour Fire", SAAT)))

    def test_buyuk_harfli_kelime(self):
        self.assertTrue(any("ALL-CAPS" in h for h in s.baslik_hatalari("COZY Cabin | 1 Hour Rain", SAAT)))
        self.assertEqual(s.baslik_hatalari("Cozy Cabin ASMR | 1 Hour Rain", SAAT), [])   # kisaltma izinli

    def test_marka(self):
        self.assertTrue(any("brand" in h for h in s.baslik_hatalari("Hogwarts Library | 1 Hour Rain", SAAT)))

    def test_sure_uyumu(self):
        self.assertEqual(s.baslik_hatalari("Rain | 1 Hour Cabin", 3540), [])             # 59 dk ~ 1 saat
        self.assertEqual(s.baslik_hatalari("Rain | 1 Hour 30 Minutes Cabin", 5400), [])
        self.assertTrue(any("does not match" in h for h in s.baslik_hatalari("Rain | 2 Hours Cabin", SAAT)))
        self.assertTrue(any("does not match" in h for h in s.baslik_hatalari("Rain | 1 Hour Cabin", 4800)))   # 80 dk
        self.assertEqual(s.baslik_hatalari("Rain | 30 Minutes Cabin", 1800), [])

    def test_sure_gerekli_uzun_videoda(self):
        self.assertTrue(any("real duration" in h for h in s.baslik_hatalari("Cozy Cabin | Rain and Fire", SAAT)))

    def test_60sn_alti_saat_dakika_yok(self):
        self.assertTrue(any("must not contain Hour" in h for h in s.baslik_hatalari("Cozy Fire | 1 Hour Loop", 24)))
        self.assertTrue(any("must not contain Hour" in h for h in s.baslik_hatalari("Cozy Fire | 5 Min Loop", 24)))
        self.assertEqual(s.baslik_hatalari("Cozy Fire | 24 Second Loop", 24), [])
        self.assertEqual(s.baslik_hatalari("Cozy Fire Loop", 24), [])

    def test_80lerde_yil_sure_sayilmaz(self):
        self.assertEqual(s.sure_cikar("1980s Cozy Kitchen | 1 Hour Jazz"), [(3600.0, "saat")])

    def test_benzerlik_esigi(self):
        a = "Cozy Cabin Ambience | 1 Hour Rain & Fireplace"
        farkli = "Cozy Cabin Ambience | 30 Minute Autumn Rain & Fire"          # ~%57
        yakin = "Cozy Cabin Ambience | 1 Hour Rain & Snow"                       # >= %60
        self.assertLess(s.benzerlik(a, farkli), 0.6)
        self.assertGreaterEqual(s.benzerlik(a, yakin), 0.6)
        self.assertEqual(s.baslik_hatalari("Misty Forest Stream | 1 Hour Birdsong", SAAT, [a]), [])
        self.assertTrue(any("too similar" in h for h in s.baslik_hatalari("Cozy Cabin Ambience | 1 Hour Rain & Snow", SAAT, [a])))
        self.assertTrue(any("too similar" in h for h in s.baslik_hatalari(a, SAAT, [a])))   # birebir ayni

    def test_sure_kelimeleri_benzerlige_katilmaz(self):
        self.assertEqual(s.benzerlik("Misty Forest | 1 Hour", "Snowy Cabin | 1 Hour"), 0.0)


class SureEtiketi(unittest.TestCase):
    def test_etiketler_ve_dogrulayici_uyumlu(self):
        for sn, beklenen in [(24, "24 Seconds"), (1, "1 Second"), (1800, "30 Minutes"), (3600, "1 Hour"), (3540, "1 Hour"), (7200, "2 Hours"),
                             (4320, "1 Hour 12 Minutes"), (7500, "2 Hours 5 Minutes"), (5400, "1 Hour 30 Minutes")]:
            self.assertEqual(s.sure_etiketi(sn), beklenen)
            if sn >= 60:
                self.assertEqual(s.sure_hatalari(f"Rain | {beklenen} Cabin", sn), [], (sn, beklenen))


class Etiket(unittest.TestCase):
    def test_gecerli(self):
        self.assertEqual(s.etiket_hatalari(TAGS, GENEL), [])

    def test_toplam_490(self):
        uzun = ["x" * 28 + str(i) for i in range(18)]                  # 18 * 30 + 17 = 557
        self.assertTrue(any("limit is 490" in h for h in s.etiket_hatalari(uzun, GENEL)))

    def _liste_490(self):
        # 18 etiket: 17 x 26 karakter + 1 x 31 karakter = 473 harf + 17 virgul = 490 (bosluksuz)
        return [chr(97 + i) + "q" * 25 for i in range(17)] + ["z" + "q" * 30]

    def test_tam_490_gecer_491_kalir(self):
        t = self._liste_490()
        self.assertEqual(s.etiket_uzunluk(t), 490)
        self.assertEqual(s.etiket_hatalari(t, GENEL), [])
        t2 = t[:-1] + ["z" + "q" * 31]
        self.assertEqual(s.etiket_uzunluk(t2), 491)
        self.assertTrue(any("limit is 490" in h for h in s.etiket_hatalari(t2, GENEL)))

    def test_tirnak_iki_karakter_sayilir(self):
        self.assertEqual(s.etiket_uzunluk(["rain", "cozy cabin"]), 4 + 10 + 2 + 1)
        t = self._liste_490()
        t[0] = "a" + " " + "q" * 24            # ayni 26 karakter, ama bosluklu -> +2 tirnak = 492
        self.assertEqual(s.etiket_uzunluk(t), 492)
        self.assertTrue(any("limit is 490" in h for h in s.etiket_hatalari(t, GENEL)))

    def test_tekrar(self):
        t = TAGS[:19] + ["FIREPLACE SCENE 0"]
        self.assertTrue(any("Duplicate" in h for h in s.etiket_hatalari(t, GENEL)))

    def test_adet(self):
        self.assertTrue(any("18-25" in h for h in s.etiket_hatalari(TAGS[:10], GENEL)))
        self.assertTrue(any("18-25" in h for h in s.etiket_hatalari([f"tag number {i}" for i in range(26)], GENEL)))

    def test_ilk_alti_ozel(self):
        t = ["cozy animation"] + TAGS[:19]
        self.assertTrue(any("first 6" in h for h in s.etiket_hatalari(t, GENEL)))
        t2 = TAGS[:6] + ["cozy animation"] + TAGS[6:18]
        self.assertEqual(s.etiket_hatalari(t2, GENEL), [])


class Hashtag(unittest.TestCase):
    def test_gecerli(self):
        self.assertEqual(s.hashtag_hatalari("Text.\n\n#cabin #fireplace #rain", SAAT), [])
        self.assertEqual(s.hashtag_hatalari("Text.\n\n#cabin", SAAT), [])

    def test_sifir_ve_dort(self):
        self.assertTrue(s.hashtag_hatalari("Text only.", SAAT))
        self.assertTrue(any("found 4" in h for h in s.hashtag_hatalari("T\n#a1 #b2 #c3 #d4", SAAT)))

    def test_yazim_varyanti(self):
        self.assertTrue(any("same topic" in h for h in s.hashtag_hatalari("T\n#cozy #cosy", SAAT)))
        self.assertTrue(any("same topic" in h for h in s.hashtag_hatalari("T\n#ambience #ambiance", SAAT)))
        self.assertTrue(any("same topic" in h for h in s.hashtag_hatalari("T\n#cozy #cabin #cabinambience", SAAT)))

    def test_link_satiri_sayilmaz(self):
        self.assertEqual(s.hashtag_hatalari("T\nhttps://x.com/a#frag\n\n#cabin", SAAT), [])

    def test_shorts(self):
        self.assertTrue(any("#Shorts" in h for h in s.hashtag_hatalari("T\n#cabin", 30)))
        self.assertEqual(s.hashtag_hatalari("T\n#cabin #Shorts", 30), [])


class Butun(unittest.TestCase):
    def test_hepsi_gecer(self):
        r = s.dogrula("Cozy Cabin Ambience | 1 Hour Rain & Fireplace", "Text" + HASH, TAGS, SAAT, ["Misty Forest | 1 Hour Birdsong"], GENEL)
        self.assertTrue(r["gecti"], r["hatalar"])

    def test_birden_cok_hata(self):
        r = s.dogrula("COZY Cabin for Sleep ❄️", "Text", TAGS[:5], SAAT, [], GENEL)
        self.assertFalse(r["gecti"])
        self.assertGreaterEqual(len(r["hatalar"]), 4)


class Kilit(unittest.TestCase):
    def setUp(self):
        import kilit
        self.k = kilit
        self.d = tempfile.mkdtemp()
        self.k.DOSYA = Path(self.d) / "islenmis_videolar.json"

    def test_ilk_kurulum_bir_kez(self):
        self.assertEqual(self.k.ilk_kurulum(["a", "b", "c"]), 3)
        self.assertEqual(self.k.ilk_kurulum(["a", "b", "c", "yeni"]), 0)
        self.assertEqual(self.k.kilitli_idler(), {"a", "b", "c"})
        self.assertFalse(self.k.kilitli_mi("yeni"))

    def test_bos_liste_dosya_olusturmaz(self):
        self.assertEqual(self.k.ilk_kurulum([]), 0)
        self.assertFalse(self.k.DOSYA.exists())

    def test_sablon_kilitlenmez(self):
        self.k.ilk_kurulum(["a"])
        self.k.isle_kaydet("x", "ai")
        self.k.isle_kaydet("y", "sablon")
        self.assertTrue(self.k.kilitli_mi("x"))
        self.assertFalse(self.k.kilitli_mi("y"))
        self.assertEqual(self.k.durum("y"), "inceleme_bekliyor")
        self.assertEqual(self.k.bekleyenler(), ["y"])

    def test_ac_ve_yeniden_kilit(self):
        self.k.ilk_kurulum(["a"])
        self.k.ac("a")
        self.assertFalse(self.k.kilitli_mi("a"))
        self.k.isle_kaydet("a", "ai")
        self.assertTrue(self.k.kilitli_mi("a"))


if __name__ == "__main__":
    unittest.main()
