# -*- coding: utf-8 -*-
"""vitrin.py testleri: python -m unittest test_vitrin   (YouTube'a baglanmaz, sahte API kullanir)"""
import time
import unittest

import vitrin as V

SIMDI = 1_800_000_000.0
KRED = "Music: Cozy Fire by Someone\nProvided by Free Library\nLicense: CC BY 4.0 https://example.com/lic\n#CozyAmbience #WinterCabin"


def vid(i, baslik, skor=10.0, yas_gun=100, acik="Cozy snowy cabin with crackling fireplace for sleep and study. " * 3 + "\n\n" + KRED, kilitli=False, tags=("cozy",)):
    return {"id": f"vid{i:08d}"[:11], "baslik": baslik, "aciklama": acik, "etiketler": list(tags), "skor": skor, "izlenme": 100, "supheli": False,
            "yayin_ts": SIMDI - yas_gun * 86400, "kilitli": kilitli, "dk": skor, "ort_yuzde": 40.0, "ilk5": None}


def kanal():
    return [vid(1, "Santa's Sleigh Ride Over a Snowy Village", 50), vid(2, "Christmas Fireplace Cabin Ambience", 30), vid(3, "Cozy Christmas Eve Carols", 20),
            vid(4, "Snowy Forest Deer Walk", 15), vid(5, "Winter Forest Snowfall", 12), vid(6, "Deer in Snowy Woods", 11),
            vid(7, "Cabin Fireplace Crackling", 25, kilitli=True), vid(8, "Autumn Rain Window", 5)]


class SahteYT:
    """Kucuk bellek ici YouTube: playlists, playlistItems, videos."""
    def __init__(self, videolar, kota_sonra=None):
        self.pl, self.items, self.v, self.n, self.yazma = {}, {}, {}, 0, 0
        self.kota_sonra, self.ops = kota_sonra, []
        for x in videolar:
            self.v[x["id"]] = {"title": x["baslik"], "description": x["aciklama"], "tags": x["etiketler"], "categoryId": "24"}

    def _yaz(self):
        self.yazma += 1
        if self.kota_sonra is not None and self.yazma > self.kota_sonra:
            raise RuntimeError("quotaExceeded: the request cannot be completed")

    def _r(self, fn):
        class R:
            def execute(s):
                return fn()
        return R()

    def playlists(self):
        y = self

        class P:
            def list(s, part=None, mine=None, maxResults=50, pageToken=None, id=None):
                return y._r(lambda: {"items": [{"id": k, "snippet": dict(p), "contentDetails": {"itemCount": len(y.items.get(k, []))}} for k, p in y.pl.items() if not id or k == id]})

            def insert(s, part, body):
                def f():
                    y._yaz(); y.n += 1; pid = f"PL{y.n}"; y.pl[pid] = dict(body["snippet"]); y.items[pid] = []; return {"id": pid}
                return y._r(f)

            def update(s, part, body):
                def f():
                    y._yaz(); y.pl[body["id"]].update(body["snippet"]); return {}
                return y._r(f)

            def delete(s, id):
                def f():
                    y._yaz(); y.pl.pop(id, None); y.items.pop(id, None); return {}
                return y._r(f)
        return P()

    def playlistItems(self):
        y = self

        class I:
            def list(s, part=None, playlistId=None, maxResults=50, pageToken=None):
                return y._r(lambda: {"items": [{"id": i, "snippet": {"resourceId": {"videoId": v}}} for v, i in y.items[playlistId]]})

            def insert(s, part, body):
                def f():
                    y._yaz(); y.n += 1; sn = body["snippet"]; iid = f"IT{y.n}"
                    L = y.items[sn["playlistId"]]; L.insert(sn.get("position", len(L)), (sn["resourceId"]["videoId"], iid)); return {"id": iid}
                return y._r(f)

            def update(s, part, body):
                def f():
                    y._yaz(); sn = body["snippet"]; L = y.items[sn["playlistId"]]
                    k = next(j for j, x in enumerate(L) if x[1] == body["id"]); L.insert(sn["position"], L.pop(k)); return {}
                return y._r(f)

            def delete(s, id):
                def f():
                    y._yaz()
                    for L in y.items.values():
                        L[:] = [x for x in L if x[1] != id]
                    return {}
                return y._r(f)
        return I()

    def videos(self):
        y = self

        class Vd:
            def list(s, part=None, id=None):
                return y._r(lambda: {"items": [{"id": i, "snippet": dict(y.v[i])} for i in id.split(",") if i in y.v]})

            def update(s, part, body):
                def f():
                    y._yaz(); y.ops.append(body); y.v[body["id"]].update(body["snippet"]); return {}
                return y._r(f)
        return Vd()


def calistir(yt, videolar, state, **kw):
    mevcut = [{"id": k, "baslik": p["title"], "aciklama": p.get("description", ""), "sayi": len(yt.items[k]), "ogeler": list(yt.items[k])} for k, p in yt.pl.items()]
    plan = V.plan_kur(videolar, mevcut, state.get("vitrin_listeler"), SIMDI)
    plan["mevcut_listeler"] = [{"id": m["id"], "baslik": m["baslik"], "sayi": m["sayi"]} for m in mevcut]
    return plan, V.uygula(yt, plan, state, lambda s: None, kota_anahtar="gun1", **kw)


class Birim(unittest.TestCase):
    def test_wn_blok_cogalmaz(self):
        b = V.wn_blok([{"id": "a" * 11, "baslik": "X"}], "PL1")
        d1 = V.wn_ekle(kanal()[0]["aciklama"], b)
        self.assertEqual(V.wn_ekle(d1, b), d1)
        self.assertEqual(d1.count(V.WN_BAS), 1)
        self.assertEqual(V.wn_sil(d1), kanal()[0]["aciklama"])   # tam geri donus

    def test_wn_ilk150_ve_krediler_korunur(self):
        d = kanal()[0]["aciklama"]
        b = V.wn_blok([{"id": "a" * 11, "baslik": "X"}], "PL1")
        y = V.wn_ekle(d, b)
        self.assertEqual(y[:150], d[:150])
        self.assertGreater(y.index(V.WN_BAS), 149)
        for satir in KRED.splitlines():
            self.assertIn(satir, y)

    def test_wn_kisa_ve_bos_aciklama(self):
        b = V.wn_blok([{"id": "a" * 11, "baslik": "X"}], None)
        for d in ("", "kisa metin", "a\nb\nc"):
            y = V.wn_ekle(d, b)
            self.assertEqual(V.wn_ekle(y, b), y)
            self.assertEqual(V.wn_sil(y), d)

    def test_santa_hep_ilk_yeni_video_ilk3(self):
        vs = kanal()
        vs[3]["yayin_ts"] = SIMDI - 3600   # yeni yuklenen, dusuk skorlu
        s = V.siralama(vs, SIMDI)
        self.assertTrue(V.SABIT.search(s[0]["baslik"]))
        self.assertIn(vs[3], s[:3])
        self.assertEqual([v["skor"] for v in s[1:2]], [30])

    def test_en_az_3_video_yoksa_liste_yok(self):
        p = V.plan_kur(kanal(), [], {}, SIMDI)
        adlar = {l["baslik"] for l in p["listeler"]}
        self.assertNotIn("Halloween Cozy Ambience", adlar)
        self.assertNotIn("Autumn Cozy Ambience", adlar)   # yalniz 1 video
        for l in p["listeler"]:
            self.assertGreaterEqual(len(l["hedef"]), 3)

    def test_video_en_fazla_2_tema_listesinde(self):
        p = V.plan_kur(kanal(), [], {}, SIMDI)
        sayac = {}
        for l in p["listeler"]:
            if l["anahtar"] != "best":
                for i in l["hedef"]:
                    sayac[i] = sayac.get(i, 0) + 1
        self.assertTrue(all(n <= 2 for n in sayac.values()))

    def test_best_of_ilk_santa(self):
        p = V.plan_kur(kanal(), [], {}, SIMDI)
        b = next(l for l in p["listeler"] if l["anahtar"] == "best")
        self.assertEqual(b["hedef_baslik"][0], "Santa's Sleigh Ride Over a Snowy Village")
        self.assertLessEqual(len(b["hedef"]), 10)

    def test_supheli_isaretlenir(self):
        v = [vid(1, "A", 10)]
        v[0].update(izlenme=3, dk=50.0)
        V.skorla(v, True)
        self.assertTrue(v[0]["supheli"])

    def test_basligi_70_ve_elle_liste_sor(self):
        for t in V.TEMALAR:
            self.assertLessEqual(len(t[1]), 70)
        mevcut = [{"id": "PLX", "baslik": "Christmas Cozy Ambience", "aciklama": "", "ogeler": []}]
        p = V.plan_kur(kanal(), mevcut, {}, SIMDI)
        x = next(l for l in p["listeler"] if l["anahtar"] == "christmas")
        self.assertTrue(x["sor"])


class Uygulama(unittest.TestCase):
    def test_iki_kez_calisinca_blok_ve_liste_cogalmaz(self):
        vs = kanal()
        yt, st = SahteYT(vs), {}
        p1, r1 = calistir(yt, vs, st)
        self.assertFalse(r1["kuyruk"])
        self.assertTrue(all(d["ok"] for d in r1["dogrulama"]), r1["dogrulama"])
        for x in yt.v.values():
            self.assertLessEqual(x["description"].count(V.WN_BAS), 1)
        yazma, n_liste = yt.yazma, len(yt.pl)
        # ikinci tur: videolar guncel aciklamayla
        for x in vs:
            x["aciklama"] = yt.v[x["id"]]["description"]
        p2, r2 = calistir(yt, vs, st)
        self.assertEqual(len(yt.pl), n_liste)
        self.assertEqual(yt.yazma, yazma, "ikinci calismada hicbir sey yazilmamali")
        for x in yt.v.values():
            self.assertEqual(x["description"].count(V.WN_BAS), 1)

    def test_kilitli_baslik_degismez_krediler_durur(self):
        vs = kanal()
        yt = SahteYT(vs)
        calistir(yt, vs, {})
        for x in vs:
            self.assertEqual(yt.v[x["id"]]["title"], x["baslik"])
            self.assertEqual(yt.v[x["id"]]["tags"], x["etiketler"])
            for satir in KRED.splitlines():
                self.assertIn(satir, yt.v[x["id"]]["description"])
        kilitli = vs[6]
        self.assertIn(V.WN_BAS, yt.v[kilitli["id"]]["description"])

    def test_siralama_API_den_dogrulanir(self):
        vs = kanal()
        yt = SahteYT(vs)
        p, r = calistir(yt, vs, {})
        xmas = next(l for l in p["listeler"] if l["anahtar"] == "christmas")
        pid = xmas["id"] or next(k for k, v in yt.pl.items() if v["title"] == "Christmas Cozy Ambience")
        self.assertEqual(yt.items[pid][0][0], vs[0]["id"])

    def test_kota_yetmezse_kuyruga_alinir(self):
        vs = kanal()
        yt = SahteYT(vs, kota_sonra=6)
        st = {}
        p, r = calistir(yt, vs, st)
        self.assertTrue(r["kuyruk"])
        self.assertGreater(r["kalan"], 0)
        self.assertTrue(st.get("vitrin_kuyruk"))
        # ertesi gun: kota acilir, ayni islem kaldigi yerden tamamlanir
        yt.kota_sonra = None
        for x in vs:
            x["aciklama"] = yt.v[x["id"]]["description"]
        p2, r2 = calistir(yt, vs, st)
        self.assertFalse(r2["kuyruk"])
        self.assertTrue(all(d["ok"] for d in r2["dogrulama"]), r2["dogrulama"])

    def test_butce_yoksa_yazmadan_kuyruk(self):
        vs = kanal()
        yt = SahteYT(vs)
        st = {"vitrin_kota": {"gun": "gun1", "kullanilan": 9800}}
        p, r = calistir(yt, vs, st)
        self.assertTrue(r["kuyruk"])
        self.assertEqual(yt.yazma, 0)

    def test_geri_al(self):
        vs = kanal()
        yt = SahteYT(vs)
        calistir(yt, vs, {})
        V.time.sleep = lambda s: None
        V.geri_al(yt)
        for x in vs:
            self.assertNotIn(V.WN_BAS, yt.v[x["id"]]["description"])
            self.assertEqual(yt.v[x["id"]]["description"], x["aciklama"])
        self.assertEqual(len(yt.pl), 0)

    def tearDown(self):
        import glob, os
        for f in glob.glob(str(V.YEDEK / "vitrin_*.json")) + glob.glob(str(V.YEDEK / "vitrin_*.geri_alindi")):
            os.remove(f)


class GeciciHata(unittest.TestCase):
    def test_429_ustel_bekleme(self):
        V.time.sleep = lambda s: bekle.append(s)
        bekle = []
        sayac = {"n": 0}

        class E(Exception):
            resp = type("R", (), {"status": 429})()

        def fn():
            sayac["n"] += 1
            if sayac["n"] < 3:
                raise E("slow down")
            return "ok"
        self.assertEqual(V.cagri(fn, 50, V.Kota({}, "g"), lambda m: None), "ok")
        self.assertEqual(bekle, [2, 4])


class Oneri(unittest.TestCase):
    """Watch next / yorum / kart onerileri: Shorts ve ILK yuklenen eski videolar onerilmez; yeni ve iyi olanlar once."""

    def kanalim(self):
        vs = []
        for i in range(12):   # i=0 en eski yuklenen
            v = vid(i + 1, f"Christmas Cabin Fireplace {i}", skor=10 + i, yas_gun=400 - i * 30)
            v["sure_dk"] = 60.0
            vs.append(v)
        vs[0]["skor"] = 999      # en eski ama en yuksek skorlu: yine de onerilmemeli
        shorts = vid(50, "Christmas Cabin Short", skor=500, yas_gun=5)
        shorts["sure_dk"] = 0.5
        return vs + [shorts]

    def test_shorts_ve_eski_onerilmez(self):
        vs = self.kanalim()
        s = V.oneri_sirasi(vs, SIMDI)
        idler = [v["id"] for v in s]
        self.assertNotIn(vs[-1]["id"], idler, "Shorts onerilmemeli")
        for eski in vs[:3]:
            self.assertNotIn(eski["id"], idler, "ilk yuklenen eski videolar onerilmemeli")

    def test_yeni_ve_iyi_once(self):
        vs = self.kanalim()
        s = V.oneri_sirasi(vs, SIMDI)
        self.assertEqual(s[0]["id"], vs[11]["id"])   # en yeni ve skoru en yuksek

    def test_watch_next_ve_yorum_ayni_kural(self):
        vs = self.kanalim()
        p = V.plan_kur(vs, [], {}, SIMDI)
        yasak = {vs[-1]["id"]} | {v["id"] for v in vs[:3]}
        for e in p["aciklamalar"]:
            for o in e["oneri"]:
                self.assertNotIn(o["id"], yasak)
        import yorum as Y
        yp = Y.plan_kur(vs, {}, secili=[v["id"] for v in vs[3:8]], simdi=SIMDI)
        for y in yp["yorumlar"]:
            self.assertNotIn(y["oneri"]["id"], yasak)
        for e in p["elle"]:
            for k in e["kart"]:
                self.assertNotIn(k["id"], yasak)

    def test_kucuk_kanalda_bos_kalmaz(self):
        vs = [vid(i, f"Christmas {i}", skor=5 + i) for i in range(1, 4)]
        self.assertGreaterEqual(len(V.oneri_sirasi(vs, SIMDI)), 1)


if __name__ == "__main__":
    unittest.main()
