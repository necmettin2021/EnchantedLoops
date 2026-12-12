# -*- coding: utf-8 -*-
"""Kapak promptu testleri: TEK prompt + video baglantisi.  python -m unittest test_kapak_prompt"""
import json
import shutil
import threading
import unittest
import urllib.request

from PIL import Image

import kapak
import makine as mk

VID = "abcdefghijk"
BASLIK = "Santa's Sleigh Ride Over a Snowy Village"


def uc_kavram():
    return {"concepts": [{"name": f"K{i}", "prompt": "A cozy snowy village at dusk, " + "warm light " * 30, "hook": "Warm Night"} for i in range(3)]}


class Tek(unittest.TestCase):
    def setUp(self):
        self.gorev = []
        self.eski = (mk.gemini_json, mk.gemini_key)
        mk.gemini_json = lambda gorev, key, **k: (self.gorev.append(gorev), uc_kavram())[1]
        mk.gemini_key = lambda: "x"

    def tearDown(self):
        mk.gemini_json, mk.gemini_key = self.eski

    def test_varsayilan_tek_prompt(self):
        k = kapak.kavram_uret(Image.new("RGB", (64, 36)), BASLIK)
        self.assertEqual(len(k), 1)
        self.assertIn("exactly ONE thumbnail concept", self.gorev[0])

    def test_adet_3_hala_calisir(self):
        k = kapak.kavram_uret(Image.new("RGB", (64, 36)), BASLIK, adet=3)
        self.assertEqual(len(k), 3)

    def test_link_basta_ve_tekrar_etmez(self):
        p = kapak.linkli("A cozy scene.", VID, BASLIK)
        self.assertTrue(p.startswith("VIDEO THIS THUMBNAIL IS FOR"))
        self.assertIn(f"https://youtu.be/{VID}", p)
        self.assertIn(BASLIK, p)
        self.assertEqual(kapak.linkli(p, VID, BASLIK), p)
        self.assertIn(f"https://youtu.be/{VID}", kapak.yazili_prompt(p, "Warm Night"))


class Api(unittest.TestCase):
    def test_eski_3lu_dosya_tek_ve_linkli_gorunur(self):
        import panel as P
        from http.server import ThreadingHTTPServer
        d = P.ROOT / "kapaklar" / VID
        d.mkdir(parents=True, exist_ok=True)
        try:
            (d / "prompts.json").write_text(json.dumps({"baslik": BASLIK, "secim": 1, "kavramlar": [
                {"name": "A", "prompt": "first", "hook": "x"}, {"name": "B", "prompt": "second", "hook": "y"}, {"name": "C", "prompt": "third", "hook": "z"}]}), encoding="utf-8")
            srv = ThreadingHTTPServer(("127.0.0.1", 0), P.H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            rq = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/kapak_promptlar?id={VID}", headers={"X-Pin": P.PIN})
            r = json.loads(urllib.request.urlopen(rq).read())
            self.assertEqual(len(r["kavramlar"]), 1)
            self.assertEqual(r["kavramlar"][0]["name"], "B")
            self.assertIn(f"https://youtu.be/{VID}", r["kavramlar"][0]["prompt"])
            self.assertIn(f"https://youtu.be/{VID}", r["kavramlar"][0]["yazili"])
            self.assertEqual(r["secim"], 0)
        finally:
            shutil.rmtree(P.ROOT / "kapaklar" / VID, ignore_errors=True)
            try:
                (P.ROOT / "kapaklar").rmdir()
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main()
