# -*- coding: utf-8 -*-
"""liste_opt.py ve yorum.py testleri (sahte YouTube): python -m unittest test_liste_yorum"""
import glob
import os
import unittest

import liste_opt as LO
import vitrin as V
import yorum as Y
from test_vitrin import SIMDI, SahteYT, kanal, vid


class YT2(SahteYT):
    def __init__(self, vs, **k):
        super().__init__(vs, **k)
        self.yorum, self.kapali = {}, set()

    def channels(self):
        y = self

        class C:
            def list(s, part=None, mine=None):
                return y._r(lambda: {"items": [{"id": "CH1"}]})
        return C()

    def commentThreads(self):
        y = self

        class T:
            def insert(s, part, body):
                def f():
                    y._yaz()
                    v = body["snippet"]["videoId"]
                    if v in y.kapali:
                        raise RuntimeError("commentsDisabled")
                    y.n += 1
                    cid = f"C{y.n}"
                    y.yorum[cid] = {"video": v, "text": body["snippet"]["topLevelComment"]["snippet"]["textOriginal"]}
                    return {"id": f"T{y.n}", "snippet": {"topLevelComment": {"id": cid}}}
                return y._r(f)

            def list(s, part=None, videoId=None, **k):
                return y._r(lambda: {"items": [{"id": "T" + c[1:], "snippet": {"topLevelComment": {"snippet": {"authorChannelId": {"value": "CH1"}, "textDisplay": d["text"]}}}}
                                               for c, d in y.yorum.items() if d["video"] == videoId]})
        return T()

    def comments(self):
        y = self

        class Cm:
            def delete(s, id):
                def f():
                    y._yaz()
                    y.yorum.pop(id, None)
                    return {}
                return y._r(f)
        return Cm()


def temizle():
    for f in glob.glob(str(V.YEDEK / "*")):
        os.remove(f)


def listeli_kanal(n_xmas=30):
    vs = kanal() + [vid(20 + i, f"Christmas Extra {i}", skor=1.0 + i / 100) for i in range(n_xmas - 3)]
    yt = YT2(vs)
    return vs, yt


class ListeOpt(unittest.TestCase):
    def tearDown(self):
        temizle()

    def kur(self, vs, yt):
        st = {}
        mevcut = [{"id": k, "baslik": p["title"], "ogeler": list(yt.items[k])} for k, p in yt.pl.items()]
        plan = V.plan_kur(vs, [{"id": m["id"], "baslik": m["baslik"], "aciklama": "", "ogeler": m["ogeler"]} for m in mevcut], {}, SIMDI)
        V.uygula(yt, plan, st, lambda s: None, kota_anahtar="g")
        return st

    def test_fazla_silinir_az_eklenir(self):
        vs, yt = listeli_kanal(40)
        st = {}
        for x in vs:
            x["aciklama"] = "Christmas cozy"
        p = V.plan_kur(vs, [], {}, SIMDI)
        V.uygula(yt, p, st, lambda s: None, kota_anahtar="g")
        pid = st["vitrin_listeler"]["christmas"]
        self.assertGreater(len(yt.items[pid]), LO.MAX)
        mevcut = [{"id": k, "baslik": p_["title"], "ogeler": list(yt.items[k])} for k, p_ in yt.pl.items()]
        plan = LO.plan_kur(vs, mevcut, st["vitrin_listeler"])
        L = next(l for l in plan["listeler"] if l["id"] == pid)
        self.assertEqual(L["sonra"], LO.MAX)
        santa = vs[0]["id"]
        self.assertNotIn(santa, [s["video"] for s in L["sil"]], "sabit video silinmemeli")
        r = LO.uygula(yt, plan, st, lambda s: None, kota_anahtar="g2")
        self.assertEqual(len(yt.items[pid]), LO.MAX)
        self.assertTrue(all(d["ok"] for d in r["dogrulama"]), r["dogrulama"])
        # az olan: listeyi 2 videoya indir, optimizer doldursun
        yt.items[pid][:] = yt.items[pid][:2]
        mevcut = [{"id": k, "baslik": p_["title"], "ogeler": list(yt.items[k])} for k, p_ in yt.pl.items()]
        plan = LO.plan_kur(vs, mevcut, st["vitrin_listeler"])
        L = next(l for l in plan["listeler"] if l["id"] == pid)
        self.assertEqual(L["sonra"], LO.HEDEF)
        LO.uygula(yt, plan, st, lambda s: None, kota_anahtar="g3")
        self.assertEqual(len(yt.items[pid]), LO.HEDEF)

    def test_gizli_video_ve_tekrar_cikar(self):
        vs = kanal()
        yt = YT2(vs)
        yt.pl["PLX"] = {"title": "Cozy Cabin & Fireplace"}
        yt.items["PLX"] = [(vs[0]["id"], "I1"), (vs[0]["id"], "I2"), ("yokvideo123", "I3"), (vs[1]["id"], "I4"), (vs[2]["id"], "I5"), (vs[3]["id"], "I6"), (vs[4]["id"], "I7")]
        mevcut = [{"id": "PLX", "baslik": "x", "ogeler": list(yt.items["PLX"])}]
        plan = LO.plan_kur(vs, mevcut, {"cabin": "PLX"})
        nedenler = {s["item"]: s["neden"] for s in plan["listeler"][0]["sil"]}
        self.assertIn("I2", nedenler)
        self.assertIn("I3", nedenler)

    def test_kullanicinin_listesine_dokunmaz(self):
        vs = kanal()
        yt = YT2(vs)
        yt.pl["PLU"] = {"title": "Benim listem"}
        yt.items["PLU"] = [(vs[0]["id"], "I1")]
        plan = LO.plan_kur(vs, [{"id": "PLU", "baslik": "Benim listem", "ogeler": list(yt.items["PLU"])}], {"cabin": "PLX"})
        self.assertEqual(plan["listeler"], [])

    def test_geri_al_ve_liste_silme_izinli(self):
        vs = kanal()
        yt = YT2(vs)
        yt.pl["PLK"] = {"title": "Study & Relax Ambience", "description": "d"}
        yt.items["PLK"] = [(vs[1]["id"], "I1")]
        st = {"vitrin_listeler": {"study": "PLK"}}
        mevcut = [{"id": "PLK", "baslik": "Study", "ogeler": list(yt.items["PLK"])}]
        plan = LO.plan_kur(vs, mevcut, st["vitrin_listeler"])
        L = plan["listeler"][0]
        self.assertTrue(L["liste_sil"] or L["sonra"] >= 3)
        if L["liste_sil"]:
            LO.uygula(yt, plan, st, lambda s: None, izin_liste_sil=[], kota_anahtar="g")
            self.assertIn("PLK", yt.pl, "izin yoksa liste silinmemeli")
            LO.uygula(yt, plan, st, lambda s: None, izin_liste_sil=["PLK"], kota_anahtar="g")
            self.assertNotIn("PLK", yt.pl)
            V.time.sleep = lambda s: None
            LO.geri_al(yt, st, lambda s: None)
            self.assertTrue(any(p["title"] == "Study & Relax Ambience" for p in yt.pl.values()), "silinen liste geri kurulmalı")


class Yorum(unittest.TestCase):
    def tearDown(self):
        temizle()

    def test_yorum_baglantili_ve_cogalmaz(self):
        vs = kanal()
        yt = YT2(vs)
        st = {}
        p = V.plan_kur(vs, [], {}, SIMDI)
        V.uygula(yt, p, st, lambda s: None, kota_anahtar="g")
        pidmap = st["vitrin_listeler"]
        pl = Y.incele(yt, vs, pidmap, st)
        self.assertLessEqual(len(pl["yorumlar"]), 5)
        for y in pl["yorumlar"]:
            self.assertIn("youtu.be/", y["metin"])
        r = Y.uygula(yt, pl, st, lambda s: None, kota_anahtar="g")
        self.assertEqual(r["yazilan"], len(pl["yorumlar"]))
        self.assertTrue(all("&lc=" in b["sabitle"] for b in r["baglantilar"]))
        self.assertTrue(any("playlist?list=" in d["text"] for d in yt.yorum.values()))
        pl2 = Y.incele(yt, vs, pidmap, st)
        self.assertEqual(pl2["yorumlar"], [], "ikinci tur: yeni yorum yazılmamalı")

    def test_farkli_videolara_farkli_metin_ve_azami_10(self):
        vs = [vid(i, f"Christmas Cabin {i}", skor=50 - i) for i in range(1, 16)]
        p = Y.plan_kur(vs, {}, secili=[v["id"] for v in vs], en_fazla=10)
        self.assertEqual(len(p["yorumlar"]), 10)
        self.assertGreater(len({y["metin"][:12] for y in p["yorumlar"]}), 1)
        self.assertEqual(len(p["atlanan"]), 5)

    def test_kapali_yorum_atlanir_ve_geri_al(self):
        vs = kanal()
        yt = YT2(vs)
        yt.kapali.add(vs[0]["id"])
        st = {}
        pl = Y.plan_kur(vs, {}, secili=[vs[0]["id"], vs[1]["id"]])
        r = Y.uygula(yt, pl, st, lambda s: None, kota_anahtar="g")
        self.assertEqual(r["yazilan"], 1)
        self.assertEqual(len(r["atlanan"]), 1)
        V.time.sleep = lambda s: None
        self.assertEqual(Y.geri_al(yt, st, lambda s: None), 1)
        self.assertEqual(yt.yorum, {})


if __name__ == "__main__":
    unittest.main()
