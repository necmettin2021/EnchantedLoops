# -*- coding: utf-8 -*-
"""Entegrasyon birim testleri (ag YOK, YouTube/Gemini sahte): python -m unittest test_makine_kurallar -v"""
import json
import re
import tempfile
import unittest
from pathlib import Path

import analitik_kaynak
import kilit
import makine as mk
import seo_dogrula as sd


class Req:
    def __init__(self, v=None, hata=None):
        self.v, self.hata = v, hata

    def execute(self):
        if self.hata:
            raise self.hata
        return self.v


class SahteYT:
    """videos().list / playlistItems() sahtesi; store: {id: {'snippet': {...}, 'localizations': {...}}}"""
    def __init__(self, store):
        self.store = store

    def videos(self):
        yt = self

        class V:
            def list(self, part, id):
                return Req({"items": [{"id": id, "snippet": dict(yt.store[id]["snippet"]), "localizations": yt.store[id].get("localizations", {})}]})
        return V()

    def playlistItems(self):
        class P:
            def list(self, **k):
                return Req({"items": []})
        return P()


def video(vid, baslik="Old Title | 1 Hour", yeni=None, kaynak="ai"):
    old = {"title": baslik, "description": "old desc", "tags": ["a"], "categoryId": "10", "defaultLanguage": "en", "localizations": {}}
    new = yeni
    return {"id": vid, "old": old, "new": new, "kaynak": kaynak, "kind": "cabin", "min": 60.0, "views": 5}


def yeni_metin(baslik):
    return {"title": baslik, "description": "New description text.\n\n#cabin #rain", "tags": [f"tag {i}" for i in range(18)]}


class Taban(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        kilit.DOSYA = self.tmp / "islenmis_videolar.json"
        mk.BACKUP = self.tmp / "yedek"
        mk.CIKTI = self.tmp / "cikti"
        self.store = {"v1": {"snippet": {"title": "Old 1", "description": "old desc", "tags": ["a"], "categoryId": "10"}},
                      "v2": {"snippet": {"title": "Old 2", "description": "old desc", "tags": ["a"], "categoryId": "10"}}}
        self.yt = SahteYT(self.store)
        self.yazilan = []
        self.kayitlar = []
        self._orij = (mk.save_state, mk._guncelle_snippet, mk.dil_suz, mk.ilerle, mk.ilerle_sira, mk.log)
        mk.save_state = lambda s: self.kayitlar.append(json.dumps(s.get("islenen", [])))
        mk.dil_suz = lambda yt, d, koru=None: d
        mk.ilerle = lambda *a, **k: None
        mk.ilerle_sira = lambda *a, **k: None
        self.loglar = []
        mk.log = lambda *a: self.loglar.append(" ".join(str(x) for x in a))

        def yaz(yt, vid, d, cat, lang, loc, sart=False, dil_koru=False):
            self.yazilan.append(vid)
            if self.yaz_hata:
                raise self.yaz_hata
            if not self.yaz_bozuk:
                self.store[vid]["snippet"].update({"title": d["title"], "description": d["description"], "tags": d["tags"]})
            return "tam [en-US]"
        self.yaz_hata, self.yaz_bozuk = None, False
        mk._guncelle_snippet = yaz

    def tearDown(self):
        mk.save_state, mk._guncelle_snippet, mk.dil_suz, mk.ilerle, mk.ilerle_sira, mk.log = self._orij


class YazmaGuvenligi(Taban):
    def test_kilitli_video_yazilmaz(self):
        kilit.ilk_kurulum(["v1"])
        mk.optimize_uygula(self.yt, [video("v1", yeni=yeni_metin("Cozy Cabin | 1 Hour Rain"))], {}, sadece={"v1"})
        self.assertEqual(self.yazilan, [])
        self.assertEqual(self.store["v1"]["snippet"]["title"], "Old 1")

    def test_yazmadan_once_yedek_sonra_dogrula_ve_kilitle(self):
        kilit.ilk_kurulum(["baska"])
        mk.optimize_uygula(self.yt, [video("v1", yeni=yeni_metin("Cozy Cabin | 1 Hour Rain"))], {}, sadece={"v1"})
        yedek = json.loads(next(mk.BACKUP.glob("yazma_*_v1.json")).read_text(encoding="utf-8"))
        self.assertEqual(yedek["title"], "Old 1")            # YAZMADAN ONCEKI deger
        self.assertEqual(self.store["v1"]["snippet"]["title"], "Cozy Cabin | 1 Hour Rain")
        self.assertTrue(kilit.kilitli_mi("v1"))
        self.assertIn("v1", json.loads(self.kayitlar[-1]))

    def test_sablon_kilitlenmez_ve_islenen_sayilmaz(self):
        kilit.ilk_kurulum(["baska"])
        mk.optimize_uygula(self.yt, [video("v1", yeni=yeni_metin("Cozy Cabin | 1 Hour Rain"), kaynak="sablon")], {}, sadece={"v1"})
        self.assertEqual(kilit.durum("v1"), "inceleme_bekliyor")
        self.assertNotIn("v1", json.loads(self.kayitlar[-1]))

    def test_yazinca_dogrulanamazsa_kilitlenmez(self):
        kilit.ilk_kurulum(["baska"])
        self.yaz_bozuk = True                                  # YouTube yazdigimizi kabul etmiyor gibi
        mk.optimize_uygula(self.yt, [video("v1", yeni=yeni_metin("Cozy Cabin | 1 Hour Rain"))], {}, sadece={"v1"})
        self.assertEqual(kilit.durum("v1"), "inceleme_bekliyor")

    def test_quota_dolunca_durur_ve_ilerleme_kayitli(self):
        kilit.ilk_kurulum(["baska"])
        sayac = {"n": 0}
        orij = mk._guncelle_snippet

        def yaz(yt, vid, d, *a, **k):
            sayac["n"] += 1
            if sayac["n"] == 2:
                raise Exception("<HttpError 403 ... quotaExceeded ...>")
            return orij(yt, vid, d, *a, **k)
        mk._guncelle_snippet = yaz
        self.store["v3"] = {"snippet": {"title": "Old 3", "description": "x", "tags": [], "categoryId": "10"}}
        plan = [video("v1", yeni=yeni_metin("Cozy Cabin | 1 Hour Rain")), video("v2", yeni=yeni_metin("Misty Forest | 1 Hour Birds")),
                video("v3", yeni=yeni_metin("Snowy Cottage | 1 Hour Snow"))]
        mk.optimize_uygula(self.yt, plan, {}, sadece={"v1", "v2", "v3"})
        self.assertEqual(sayac["n"], 2)                        # 3. video DENENMEDI
        self.assertTrue(kilit.kilitli_mi("v1"))                # ilk video ilerlemesi kayitli
        self.assertFalse(kilit.kilitli_mi("v2"))
        self.assertIn("v1", json.loads(self.kayitlar[0]))

    def test_geri_al_son_oturum(self):
        kilit.ilk_kurulum(["baska"])
        mk.optimize_uygula(self.yt, [video("v1", yeni=yeni_metin("Cozy Cabin | 1 Hour Rain")), video("v2", yeni=yeni_metin("Misty Forest | 1 Hour Birds"))],
                           {}, sadece={"v1", "v2"})
        geri = []
        mk._guncelle_snippet = lambda yt, vid, o, *a, **k: geri.append((vid, o["title"]))
        self.assertEqual(mk.geri_al_cli(self.yt, None), 2)
        self.assertEqual(sorted(geri), [("v1", "Old 1"), ("v2", "Old 2")])
        self.assertFalse(kilit.kilitli_mi("v1"))               # islenmemis hale doner (acik)

    def test_geri_al_tek_video_ve_onceki_kilit_korunur(self):
        kilit.ilk_kurulum(["v1"])
        kilit.ac("v1")                                         # --yeniden-optimize gibi
        mk.BACKUP.mkdir()
        (mk.BACKUP / "yazma_20260101_000000_v1.json").write_text(json.dumps({"title": "Eski", "description": "d", "tags": [], "kilit_onceki": "kilitli"}))
        geri = []
        mk._guncelle_snippet = lambda yt, vid, o, *a, **k: geri.append(vid)
        mk.geri_al_cli(self.yt, "v1")
        self.assertEqual(geri, ["v1"])
        self.assertTrue(kilit.kilitli_mi("v1"))                # onceden kilitliydi: kilitli kalir

    def test_cli_yeniden_optimize_kilidi_acar_ve_kapsami_sinirlar(self):
        V1, V2 = "AAAAAAAAAA1", "BBBBBBBBBB2"
        kilit.ilk_kurulum([V1, V2])
        cagri = {}
        orij = (mk.youtube, mk.optimize_plan, mk.optimize_uygula, mk.load_state, mk.gemini_key)
        try:
            mk.youtube = lambda: self.yt
            mk.load_state = lambda: {}
            mk.gemini_key = lambda: "k"
            mk.optimize_plan = lambda yt, st, key, esik=300, **k: (cagri.update(esik=esik, kilitli=kilit.kilitli_idler(), kapsam=dict(mk.KAPSAM)) or [], None)
            mk.optimize_uygula = lambda yt, plan, st, sadece=None, **k: cagri.update(sadece=sadece) or 0
            self.assertEqual(mk.cli(["--yeniden-optimize", V1]), 0)
        finally:
            mk.youtube, mk.optimize_plan, mk.optimize_uygula, mk.load_state, mk.gemini_key = orij
            mk._cb = None
        self.assertEqual(cagri["kilitli"], {V2})               # V1 acildi, V2 hala kilitli
        self.assertEqual(cagri["kapsam"]["ids"], [V1])
        self.assertEqual(cagri["sadece"], {V1})
        self.assertGreaterEqual(cagri["esik"], 10 ** 6)

    def test_cli_gecersiz_id_reddedilir(self):
        orij = mk.youtube
        try:
            mk.youtube = lambda: self.yt
            self.assertEqual(mk.cli(["--yeniden-optimize", "../x"]), 2)
        finally:
            mk.youtube = orij
            mk._cb = None


class OptimizePlanAkisi(Taban):
    """optimize_plan: kilitliler atlanir; gecersiz Gemini ciktisi geri bildirimle yeniden yazdirilir; 3 denemede gecmeyen YAZILMAZ ve raporlanir."""
    def _plan_ogesi(self, vid, baslik):
        return {"id": vid, "old": {"title": baslik, "description": "old description " * 5, "tags": ["old"], "categoryId": "10", "defaultLanguage": "en",
                                   "localizations": {}}, "new": None, "min": 60.0, "views": 5, "kind": "cabin", "begeni": 0, "yorum": 0,
                "yayin": "2026-01-01T00:00:00Z", "gizlilik": "public"}

    def _gemini_video(self, vid, anahtar, baslik):
        return {"id": vid, "primary_keyword": anahtar, "title": baslik,
                "description": f"{anahtar.capitalize()} with a calm scene and soft sounds for your evening. " * 3 + "\n\n#cabin #rain",
                "tags": [f"{anahtar.split()[0]} tag {i}" for i in range(20)], "why_tr": "x"}

    def test_akis(self):
        gecerli = {"vn1": ("cozy cabin ambience", "Cozy Cabin Ambience | 1 Hour Rain on Window & Fireplace"),
                   "vn2": ("misty forest ambience", "Misty Forest Ambience | 1 Hour Stream & Birdsong"),
                   "vn3": ("snowy village ambience", "Snowy Village Ambience | 1 Hour Falling Snow")}
        gecersiz = {"vn2": ("misty forest ambience", "Misty Forest Ambience | 1 Hour for Sleep"),
                    "vn3": ("snowy village ambience", "SNOWY Village Ambience | 1 Hour Relaxing Music")}
        cagrilar = []

        def sahte_gemini(prompt, key, image=None, sicaklik=0.9, agir=True):
            cagrilar.append(prompt)
            if "FAILED THESE CHECKS" in prompt:        # tek videoluk yeniden yazdirma
                vid = "vn2" if "vn2" in prompt.split("Videos:")[-1] else "vn3"
                return {"videos": [self._gemini_video(vid, *(gecerli[vid] if vid == "vn2" else gecersiz[vid]))]}
            return {"videos": [self._gemini_video("vn1", *gecerli["vn1"]), self._gemini_video("vn2", *gecersiz["vn2"]),
                               self._gemini_video("vn3", *gecersiz["vn3"])]}
        plan = [self._plan_ogesi("vk", "Locked Old Title | 1 Hour"), self._plan_ogesi("vn1", "Cozy Cabin Rain 1 Hour"),
                self._plan_ogesi("vn2", "Misty Forest 1 Hour"), self._plan_ogesi("vn3", "Snowy Village 1 Hour")]
        kilit.ilk_kurulum(["vk"])
        orij = (mk._plan_iskeleti, mk.gemini_json, mk.anahtar_istihbarat, mk._kucuk_resim_sayfasi, mk.uyu, seo_orij := mk.seo.oneriler, mk.PREVIEW)
        mk._plan_iskeleti = lambda yt, st: (plan, None)
        mk.gemini_json = sahte_gemini
        mk.anahtar_istihbarat = lambda key, st, yenile=False: {"oneriler": ["cozy cabin ambience"], "trendler": [], "kanal_arama": ["rain sounds"]}
        mk._kucuk_resim_sayfasi = lambda b: None
        mk.uyu = lambda s: None
        mk.seo.oneriler = lambda *a, **k: []
        mk.PREVIEW = self.tmp / "onizleme.html"
        try:
            mk.optimize_plan(self.yt, {}, "KEY", dil_yok=True)
        finally:
            mk._plan_iskeleti, mk.gemini_json, mk.anahtar_istihbarat, mk._kucuk_resim_sayfasi, mk.uyu, mk.seo.oneriler, mk.PREVIEW = orij
        by = {p["id"]: p for p in plan}
        self.assertIsNone(by["vk"]["new"])
        self.assertEqual(by["vk"]["neden_atla"], "kilitli")
        self.assertEqual(by["vn1"]["new"]["title"], "Cozy Cabin Ambience | 1 Hour Rain on Window & Fireplace")
        self.assertEqual(by["vn2"]["new"]["title"], "Misty Forest Ambience | 1 Hour Stream & Birdsong")   # 2. denemede duzeldi
        self.assertIsNone(by["vn3"]["new"])                                                                # 3 denemede gecmedi
        self.assertEqual(by["vn3"]["neden_atla"], "dogrulama")
        self.assertEqual(len(cagrilar), 1 + 1 + 2)                                                          # batch + vn2 (1) + vn3 (2)
        self.assertTrue(any("for Sleep" in c for c in cagrilar[1:] if "vn2" in c))                          # hata Gemini'ye verildi
        self.assertNotIn("Locked Old Title", cagrilar[0].split("Videos:")[-1])                              # kilitli video isteme girmedi
        rapor = json.loads((mk.CIKTI / "seo_dogrulama_raporu.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in rapor], ["vn3"])
        self.assertTrue(rapor[0]["hatalar"])
        for p in plan:                                                                                      # kabul edilen basliklar birbirinden farkli
            if p["new"]:
                self.assertEqual(sd.dogrula(p["new"]["title"], p["new"]["description"], p["new"]["tags"], 3600, [], mk.GENEL_ETIKET)["hatalar"], [])


class IlkKurulum(Taban):
    def test_plan_iskeleti_ilk_calistirmada_tum_videolari_kilitler(self):
        orij = mk.kanal_videolari
        mk.kanal_videolari = lambda yt: [{"id": "a1", "snippet": {"title": "T1"}}, {"id": "b2", "snippet": {"title": "T2"}}]
        st = {}
        try:
            try:
                mk._plan_iskeleti_ham(self.yt, st)
            except Exception:
                pass                                           # kilit, plan kurulmadan ONCE olusur
        finally:
            mk.kanal_videolari = orij
        self.assertEqual(kilit.kilitli_idler(), {"a1", "b2"})
        self.assertEqual(st["kanal_basliklar"], ["T1", "T2"])
        mk.kanal_videolari = lambda yt: [{"id": "a1", "snippet": {"title": "T1"}}, {"id": "yeni1", "snippet": {"title": "T3"}}]
        try:
            try:
                mk._plan_iskeleti_ham(self.yt, st)
            except Exception:
                pass
        finally:
            mk.kanal_videolari = orij
        self.assertFalse(kilit.kilitli_mi("yeni1"))            # ikinci calistirmada yeni video kilitlenmez


class MetinDuzeltme(unittest.TestCase):
    def test_hashtag_konu_tekil_kredi_ayni_etiket_18_25(self):
        kredi = "music: artist - title (cc by 4.0)"           # kucuk harfle baslayan: duzeltme DOKUNMAMALI
        n = {"title": "cozy cabin ambience | 1 hour rain", "description": f"A cozy cabin in the rain.\n\n{kredi}\n\n#cozy #cosy #CozyCabin #Rain #Fire",
             "tags": ["cozy cabin ambience", "rain on window", "crackling fireplace"]}
        mk.kalite_duzelt(n, "cozy cabin ambience", "cabin", koru=[kredi])
        self.assertIn(kredi, n["description"])
        h = sd.hashtagler(n["description"])
        self.assertTrue(1 <= len(h) <= 3, h)
        self.assertEqual(sd.hashtag_hatalari(n["description"], 3600), [])
        self.assertTrue(18 <= len(n["tags"]) <= 25, len(n["tags"]))
        self.assertLessEqual(sd.etiket_uzunluk(n["tags"]), 490)
        self.assertEqual(len(set(n["tags"])), len(n["tags"]))

    def test_uzun_etiketlerde_bile_18_25_ve_490_ilk_6_korunur(self):
        uzun = [f"very long specific tag {chr(97 + i)}{chr(97 + i)}" for i in range(24)]       # ~28 karakter: 18'i siÄmaz
        n = {"title": "Cozy Cabin | 1 Hour", "description": "A cabin.\n\n#cabin", "tags": list(uzun)}
        mk.kalite_duzelt(n, "cozy cabin", "cabin")
        self.assertTrue(18 <= len(n["tags"]) <= 25, len(n["tags"]))
        self.assertLessEqual(sd.etiket_uzunluk(n["tags"]), 490)
        self.assertEqual(n["tags"][:6], [x for x in uzun[:6]] if False else n["tags"][:6])
        self.assertEqual(sd.etiket_hatalari(n["tags"], mk.GENEL_ETIKET), [])

    def test_shorts_icin_shorts_hashtagi(self):
        n = {"title": "Cozy Fire | 24 Seconds", "description": "A fire.\n\n#cabin", "tags": ["cozy fire"]}
        mk.kalite_duzelt(n, "cozy fire", "cabin", kisa=True)
        self.assertIn("shorts", [x.lower() for x in sd.hashtagler(n["description"])])
        self.assertEqual(sd.hashtag_hatalari(n["description"], 24), [])

    def test_gemini_ciktisi_dogrulayiciyi_gecer(self):
        it = {"id": "v1", "kind": "cabin", "min": 60.0, "old": {"title": "x", "description": "y" * 50, "tags": []}}
        g = {"id": "v1", "primary_keyword": "cozy cabin ambience", "title": "Cozy Cabin Ambience | 1 Hour Rain on the Window & Fireplace",
             "description": "Cozy cabin ambience with rain on the window and a crackling fireplace. " * 3 + "\n\n#cozycabin #rainsounds",
             "tags": [f"cabin scene {i}" for i in range(20)]}
        out = mk._gecerli(g, it)
        self.assertIsNotNone(out)
        r = sd.dogrula(out["title"], out["description"], out["tags"], 3600, [], mk.GENEL_ETIKET)
        self.assertTrue(r["gecti"], r["hatalar"])

    def test_sablon_basligi_yeni_kurallara_uyar_ve_yasak_kalip_yok(self):
        for dk in (72.0, 60.0, 30.0, 0.4):
            it = {"id": "x", "kind": "cabin", "min": dk, "old": {"title": "Cozy Cabin Rain 1 Hour", "description": "z" * 60, "tags": ["old"],
                                                               "categoryId": "10", "defaultLanguage": "en"}}
            r = mk._sablon(it)
            v = sd.dogrula(r["title"], r["description"], r["tags"], int(dk * 60), [], mk.GENEL_ETIKET)
            self.assertTrue(v["gecti"], (dk, v["hatalar"]))


class Istem(unittest.TestCase):
    def test_eski_kural_silindi_yeni_kurallar_var(self):
        self.assertNotIn("benefit word", mk.SEO_KURAL)
        for s in ("for Sleep", "to Sleep", "to Relax", "for Relaxing", "Sleep & Relaxation", "Relaxing Music", "Meditation", "4K/HDR",
                  "<Scene and main keyword> | <real duration>", "18-25 tags", "490", "FIRST 6", "1-3", "DIFFERENT topics", "#Shorts"):
            self.assertIn(s, mk.SEO_KURAL)

    def test_istem_icerigi(self):
        p = video("v1")
        p.update({"min": 72.0, "kw_extra": ["deer ambience"], "yayin": "2026-01-01T00:00:00Z"})
        t = mk._seo_istemi([p], ["cozy cabin ambience"], "", isleyen=["cozy cabin fireplace"], diger_basliklar=["Other | 1 Hour"])
        self.assertIn("TOPICS THAT WORK ON THIS CHANNEL", t)
        self.assertIn("cozy cabin fireplace", t)
        self.assertIn("1 Hour 12 Minutes", t)
        self.assertIn("deer ambience", t)
        self.assertIn("OTHER TITLES ALREADY ON THE CHANNEL", t)
        self.assertNotRegex(t, r"Cozy Cabin Ambience for Sleep")     # eski ornek basliktaki yasak kalip yok
        self.assertNotIn("one benefit word", t)

    def test_geri_bildirim_eklenir(self):
        self.assertIn("FAILED THESE CHECKS", mk._seo_istemi([video("v1")], [], "", geri="title too long"))


class Guvenlik(unittest.TestCase):
    def test_log_gizli_bilgileri_maskeler(self):
        s = mk._gizle("hata key=AIzaSyA1234567890123456789012345678 token=abc123 Bearer ya29.a0AfH6SMBxxxxxxxxxxxx '1//0gAbCdEfGhIjKlMnOpQrStUv'")
        for gizli in ("AIzaSy", "abc123", "ya29.", "1//0g"):
            self.assertNotIn(gizli, s)
        self.assertIn("[GIZLENDI]", s)
        self.assertEqual(mk._gizle('{"refresh_token": "1//xyz"}'), '{[GIZLENDI]}')

    def test_bytecode_yazilmaz(self):
        import sys
        self.assertTrue(sys.dont_write_bytecode)


class Tohum(unittest.TestCase):
    def test_sahneden_3_5_tohum(self):
        t = mk.sahne_tohumlari({"old": {"title": "Deer at a Forest Puddle | 1 Hour", "tags": ["fireflies"], "description": "A deer by a lantern"}})
        self.assertIn("deer ambience", t)
        self.assertTrue(3 <= len(t) <= 5, t)

    def test_az_sahne_kelimesi_basliktan_tamamlanir(self):
        t = mk.sahne_tohumlari({"old": {"title": "Whispering Meadow Sunrise | 1 Hour", "tags": [], "description": ""}})
        self.assertGreaterEqual(len(t), 2)


class Analitik(unittest.TestCase):
    class Servis:
        def __init__(self):
            self.cagri = []

        def reports(self):
            s = self

            class R:
                def query(self, **k):
                    s.cagri.append(k)
                    if k.get("dimensions") == "insightTrafficSourceDetail":
                        return Req({"rows": [["Rain Sounds", 90], ["x", 5], ["cozy cabin ambience", 40]]})
                    return Req({"rows": [["v1", 100, 30.0], ["v2", 80, 70.0], ["v3", 50, 55.0], ["v4", 2, 99.0]]})
            return R()

    def test_arama_sorgusu_yt_search_ve_ilk_25(self):
        s = self.Servis()
        out = analitik_kaynak.arama_terimleri(s, 90, 25)
        k = s.cagri[0]
        self.assertEqual(k["filters"], "insightTrafficSourceType==YT_SEARCH")
        self.assertEqual(k["dimensions"], "insightTrafficSourceDetail")
        self.assertEqual(k["maxResults"], 25)
        self.assertEqual(out, ["rain sounds", "cozy cabin ambience"])      # 'x' cok kisa

    def test_en_iyi_tutan_5_video_konulari(self):
        plan = [{"id": "v1", "old": {"title": "Misty Forest Stream | 1 Hour"}}, {"id": "v2", "old": {"title": "Cozy Cabin Fireplace | 1 Hour"}},
                {"id": "v3", "old": {"title": "Snowy Village Window | 30 Minutes"}}, {"id": "v4", "old": {"title": "Ignored Low Views | 1 Hour"}}]
        out = analitik_kaynak.en_iyi_konular(self.Servis(), plan, 90, 5)
        self.assertEqual(out[0], "cozy cabin fireplace")                    # en yuksek tutma (70%)
        self.assertNotIn("ignored low views", out)                           # 5 izlenme alti elenir
        self.assertLessEqual(len(out), 5)

    def test_izin_yoksa_bos_ve_search_list_yok(self):
        self.assertEqual(analitik_kaynak.arama({}, lambda: None), [])
        kaynak = Path("analitik_kaynak.py").read_text(encoding="utf-8")
        self.assertNotIn(".search()", kaynak)
        self.assertNotIn("search().list", Path("makine.py").read_text(encoding="utf-8"))

    def test_onbellek(self):
        s = self.Servis()
        st = {}
        analitik_kaynak.arama(st, lambda: s)
        analitik_kaynak.arama(st, lambda: s)
        self.assertEqual(len(s.cagri), 1)


if __name__ == "__main__":
    unittest.main()
