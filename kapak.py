"""Kanca kucuk resim ureticisi: videonun KENDI karesinden, ucretsiz ve yerel (API/kredi yok). 3 stil (YouTube 'Test ve Karsilastir' icin)."""
import re
import subprocess
import tempfile
from pathlib import Path

FONTLAR = ["C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/arialbd.ttf",
           "/System/Library/Fonts/Supplemental/Impact.ttf", "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
DOLGU = {"for", "and", "the", "to", "of", "a", "an", "with", "in", "on", "no", "ads", "hd", "4k", "hour", "hours", "hr", "min", "minutes",
         "sounds", "sound", "music", "video", "ambience", "ambiance", "relaxing"}
STIL = {"A": ((240, 200, 120), "alt_sol", ["georgiab.ttf", "constanb.ttf", "palab.ttf"]),
        "B": ((255, 226, 170), "alt_sol", ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf"]),
        "C": ((240, 200, 120), "alt_sol", ["georgiab.ttf", "constanb.ttf", "palab.ttf"])}


def _font(sz, adaylar=None):
    from PIL import ImageFont
    for p in [f"C:/Windows/Fonts/{x}" for x in (adaylar or [])] + FONTLAR:
        if Path(p).exists():
            return ImageFont.truetype(p, sz)
    try:
        return ImageFont.load_default(size=sz)
    except TypeError:
        return ImageFont.load_default()


_DOLGU2 = {"minute", "minutes", "min", "mins", "second", "seconds", "sec", "secs", "hour", "hours", "hr", "hrs", "by", "with", "at", "in", "of", "the", "a", "an",
           "and", "&", "for", "to", "on", "from", "ambience", "ambiance", "sounds", "sound", "relaxing", "music", "loop", "video", "sleep", "sleeping", "study"}


def hook_uret(metin, en_cok=3):
    """Basliktan 2-3 kelimelik kanca (BUYUK HARF). Sure/birim ('30 Minute'), baglac ve '&' atilir; once '|' oncesindeki ana baslik denenir."""
    def temiz(t):
        return [w for w in re.sub(r"[^\w\s&'-]|_", " ", t).split()
                if w.lower() not in DOLGU and w.lower() not in _DOLGU2 and w != "&" and not re.fullmatch(r"\d+\w*", w)]
    ilk = temiz(re.split(r"[|•—–]", metin)[0])
    k = ilk if len(ilk) >= 2 else temiz(metin)
    return " ".join(k[:en_cok]).upper() or "COZY LOOP"


def _renk_canli(im):
    from PIL import ImageStat
    r = im.resize((64, 36))
    st = ImageStat.Stat(r)
    lum = r.convert("L")
    return ImageStat.Stat(lum).stddev[0] * 1.0 + (max(st.mean) - min(st.mean)) * 0.6


def kare_sec(video, ff, n=9, sure=None):
    """Videodan n kare ornekler; en kontrastli/renkli (en 'canli') kareyi dondurur (PIL Image 1280x720)."""
    from PIL import Image, ImageOps
    sure = float(sure or 60)
    en, puan = None, -1
    with tempfile.TemporaryDirectory() as td:
        for i in range(n):
            t = sure * (0.08 + 0.84 * i / max(1, n - 1))
            f = Path(td) / f"k{i}.jpg"
            subprocess.run([ff, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(f)],
                           capture_output=True)
            if not f.exists():
                continue
            im = ImageOps.fit(Image.open(f).convert("RGB"), (1280, 720))
            p = _renk_canli(im)
            if p > puan:
                en, puan = im.copy(), p
    if en is None:
        raise RuntimeError("videodan kare alinamadi")
    return en


def _gw(d, s, f, tr):
    return sum(d.textlength(c, font=f) for c in s) + tr * max(0, len(s) - 1)


def _satirla(d, metin, f, tr, genis):
    satir, out = "", []
    for w in metin.split():
        t = (satir + " " + w).strip()
        if _gw(d, t, f, tr) <= genis or not satir:
            satir = t
        else:
            out.append(satir)
            satir = w
    out.append(satir)
    return out


def _yaz(d, xy, s, f, tr, **kw):
    x, y = xy
    for c in s:
        d.text((x, y), c, font=f, **kw)
        x += d.textlength(c, font=f) + tr


def kanca(kaynak, hook, rozet, cikti, stil="A", isle=True):
    """kaynak: resim yolu ya da PIL Image. hook: kisa yazi (kucuk, zarif; resmi kapatmaz). rozet: kucuk etiket (orn. '1 HOUR')."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps
    W, H = 1280, 720
    im = kaynak if hasattr(kaynak, "convert") else Image.open(kaynak)
    im = ImageOps.fit(im.convert("RGB"), (W, H))
    if isle:   # yapay zeka resmi zaten islenmis: ustune tekrar renk/isik bindirilmez
        im = ImageEnhance.Contrast(im).enhance(1.12)
        im = ImageEnhance.Color(im).enhance(1.22)
        bloom = im.filter(ImageFilter.GaussianBlur(26))
        im = Image.blend(im, Image.eval(bloom, lambda v: min(255, int(v * 1.15))), 0.20)
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse([-260, -180, 1540, 900], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(120))
    im = Image.composite(im, Image.eval(im, lambda v: int(v * (0.55 if isle else 0.78))), m)   # hafif vinyet
    renk, yer, fk = STIL.get(stil, STIL["A"])
    hook = hook.upper().strip()
    if not hook:
        sat, f, tr, sz = [], None, 0, 44
    d0 = ImageDraw.Draw(im)
    genis = 540   # ana tipografi: baslik en fazla ~%40-42 genislik
    sz = 88
    while hook and sz > 40:
        f = _font(sz, fk)
        tr = int(sz * (0.14 if stil == "B" else 0.06))
        sat = _satirla(d0, hook, f, tr, genis)
        if len(sat) <= 2 and all(_gw(d0, s, f, tr) <= genis for s in sat) and len(sat) * sz * 1.15 <= 190:
            break
        sz -= 4
    lh = int(sz * 1.15)
    toplam_y = len(sat) * lh
    alt = yer.startswith("alt")
    y0 = (H - 70 - toplam_y) if alt else 64
    # sadece kenarda yumusak koyu gecis (resmin ortasi temiz kalir)
    g = Image.new("L", (1, H), 0)
    for yy in range(H if hook else 0):
        t = (yy - (H - 300)) / 300 if alt else 1 - yy / 260
        g.putpixel((0, yy), int(max(0, min(1, t)) * 70))
    im = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), im, g.resize((W, H)))
    gol = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gol)
    kat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(kat)
    ince = max(2, sz // 28)
    xs = []
    for i, s in enumerate(sat):
        w = _gw(d0, s, f, tr)
        x = 64 if yer.endswith("sol") else (W - w) / 2
        y = y0 + i * lh
        xs.append(x)
        _yaz(gd, (x + 3, y + 5), s, f, tr, fill=(0, 0, 0, 230))
        _yaz(td, (x, y), s, f, tr, fill=((renk if (i == len(sat) - 1 and len(sat) > 1 and stil != "B") else (255, 241, 214)) + (255,)),
             stroke_width=ince, stroke_fill=(12, 10, 14, 255))
    cizgi_x = xs[0] if xs else 64
    if hook:
        td.rectangle([cizgi_x, y0 - 16, cizgi_x + 84, y0 - 11], fill=renk + (255,))   # kucuk vurgu cizgisi
    gol = gol.filter(ImageFilter.GaussianBlur(10))
    im = Image.alpha_composite(im.convert("RGBA"), gol)
    im = Image.alpha_composite(im, kat)
    d = ImageDraw.Draw(im)
    if rozet:   # kucuk sure rozeti
        fr = _font(38, fk)
        r = rozet.upper()
        w = _gw(d, r, fr, 2)
        bx = W - w - 40 - 44
        by = 36 if alt else H - 36 - 62
        d.rounded_rectangle([bx, by, bx + w + 40, by + 62], radius=14, fill=renk + (235,), outline=(12, 10, 14, 255), width=3)
        _yaz(d, (bx + 20, by + 9), r, fr, 2, fill=(20, 16, 24, 255))
    Path(cikti).parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(cikti, "JPEG", quality=93, optimize=True)
    return cikti


_YZ = {"kapali": False, "model": None, "neden": ""}


_ISTEM0 = ("Turn this frame from a cozy ambient loop video into a stunning, high-click-through YouTube thumbnail background. "
           "KEEP the exact same scene, composition, characters and objects. Improve: dramatic warm lighting and glow, rich but natural colors, "
           "depth and subtle atmosphere, crisp detail, strong focal point, 16:9. Leave the lower-left area a bit calmer for text. "
           "ABSOLUTELY NO text, letters, logos or watermarks.")

ANA_SAHNE = """CHANNEL: Enchanted Loops - cozy, enchanting AI ambience loop videos (rain, fireplace, cabins, forests, libraries, sleep). One glance at the thumbnail must promise comfort, warmth and escape.
YOU ARE a world-class YouTube thumbnail art director. OBEY EVERY RULE BELOW:
1. FAITHFUL: keep the real subject, setting, season and mood of this video's frame. Never invent unrelated subjects. No people unless the frame has them. No distorted close-up faces.
2. ONE FOCAL POINT: a single hero (lit window, fireplace, lantern, cabin, character) on a rule-of-thirds power point (right or center-right). Clear foreground / midground / background layers for depth.
3. SAFE ZONE FOR THE TITLE: keep the lower-left area (about 40% of the width x 30% of the height) calm, darker and uncluttered - soft foreground, shadow or blur. Never put the hero or any key detail there.
4. LEGIBLE AT 168x94 PX: strong silhouette, high value contrast, the hero is the brightest area, corners and edges slightly darker (natural vignette). Never make tiny details the main attraction.
5. LIGHT: one motivated main light (fire, lamp, moon, window): warm key vs cool fill, soft rim light, gentle volumetric rays or bloom. Controlled - never blown out, never foggy gray.
6. COLOR: a limited palette of 3-4 named colors, warm/cool complementary contrast, rich but natural saturation. No neon, no oversaturated orange wash, deep luminous shadows (not pure black).
7. ATMOSPHERE: one or two tasteful elements that fit (steam, rain streaks, snow, embers, dust motes, fireflies, mist) - subtle, never covering the hero.
8. MEDIUM: keep the same look as the source frame (painterly cozy illustration OR cinematic photoreal). Do not switch styles. Crisp focal detail, shallow depth of field, premium 4K finish, 16:9.
9. CLEAN: no AI artifacts - no extra limbs, melted or duplicated objects, warped windows, perspective errors, garbled signs or fake letters.
10. NEVER draw text, letters, numbers, logos, UI, borders or watermarks inside the artwork."""

ANA_TIPO = """TYPOGRAPHY - render the title INSIDE the artwork, exactly as specified:
- Title text, uppercase, spelled EXACTLY: "{HOOK}". Maximum 2 lines. No other words anywhere.
- Typeface: an elegant high-contrast display serif (Playfair Display / Cormorant / Cinzel feeling), medium-bold weight, generous letter-spacing (about +6%), crisp clean edges. NEVER Impact, comic, rounded bubble, handwriting, 3D, bevel, chrome or neon.
- Color: warm cream (#FFF1D6); the last word may be soft gold (#F0C878).
- Size: cap-height about 10% of the image height; the whole title block at most 40% of the image width and 22% of the image height; still readable at 168 px wide.
- Placement: lower-left safe zone, left-aligned, about 5% margin from the edges; completely clear of the hero subject, faces and the brightest light.
- Legibility without hurting the picture: a very thin dark contour (about 1.5% of the cap-height) plus a soft shadow (blur ~10 px, 60% opacity); at most a faint dark gradient behind the text (25% opacity max). NEVER a box, banner, plaque, ribbon or bar.
- Integration: match the scene lighting (subtle warm light wrap or faint glow from the scene's own light source). No decorations, icons, underlines, logos or watermarks."""

ANA_DOSYA = Path(__file__).parent / "ana_prompt.json"


def ana_oku():
    """(sahne, tipografi): kullanici dosyayi (Kapak Atolyesi > Ana prompt) duzenlediyse onu, yoksa varsayilani verir."""
    try:
        import json
        d = json.loads(ANA_DOSYA.read_text(encoding="utf-8"))
        return (d.get("sahne") or ANA_SAHNE).strip(), (d.get("tipo") or ANA_TIPO).strip()
    except Exception:
        return ANA_SAHNE, ANA_TIPO


def ana_yaz(sahne=None, tipo=None):
    import json
    if sahne is None and tipo is None:
        if ANA_DOSYA.exists():
            ANA_DOSYA.unlink()
        return
    s0, t0 = ana_oku()
    ANA_DOSYA.write_text(json.dumps({"sahne": (sahne or s0)[:9000], "tipo": (tipo or t0)[:9000]}, ensure_ascii=False, indent=1), encoding="utf-8")


def tipo_blogu(hook):
    return ana_oku()[1].replace("{HOOK}", (hook or "").upper().strip())


def yazili_prompt(prompt, hook):
    """Resim promptu + ana tipografi kurali (Flow/Gemini basligi da yazsin diye)."""
    import re
    temel = re.sub(r"\s*No text, no letters.*$", "", prompt, flags=re.S).strip()
    return temel + "\n\n" + tipo_blogu(hook)


SON_HATA = [""]
_SON = " No text, no letters, no watermark, no logo, no UI, no frame border."


def link_basligi(vid, baslik=""):
    """Promptun basina: hangi videonun kapagi oldugunu yapay zeka anlasin diye video baglantisi (+ baslik)."""
    return (f'VIDEO THIS THUMBNAIL IS FOR (open the link for context): https://youtu.be/{vid} - "{(baslik or "")[:90]}"\n\n')


def linkli(prompt, vid, baslik=""):
    return prompt if f"youtu.be/{vid}" in (prompt or "") else link_basligi(vid, baslik) + (prompt or "")


def kavram_uret(im, baslik, adet=1):
    """Sanat yonetmeni: ANA PROMPT kurallarina gore kareyi + basligi inceler. adet=1 (varsayilan): TEK, en iyi kapak promptu. Olmazsa []."""
    import io
    import sys
    mk = sys.modules.get("makine")
    try:
        bio = io.BytesIO()
        im.convert("RGB").resize((768, 432)).save(bio, "JPEG", quality=88)
        gorev = (ana_oku()[0] + "\n\n"
                 f'TASK: Study the attached frame and the video title: "{baslik}". ' +
                 ("Create exactly ONE thumbnail concept: the single BEST one for this video, obeying every rule above. " if adet == 1 else
                  "Create 3 DISTINCT thumbnail concepts that obey every rule above. ") +
                 ("Write ONE" if adet == 1 else "For each concept write ONE") + " image-generation prompt of 110-150 words in this order: SUBJECT (exactly what, with specific charming details) -> "
                 "COMPOSITION (hero on a rule-of-thirds point, depth layers, calm darker safe zone in the lower-left) -> LIGHTING (specific, motivated) -> COLOR (3-4 named colors) -> "
                 "ATMOSPHERE -> CAMERA/MEDIUM (match the source frame's look) -> FINISH (cinematic grading, crisp focal detail, premium 16:9 4K). " +
                 ("" if adet == 1 else "Concept 1 = hero close-up on the focal subject; concept 2 = wide cinematic establishing shot; concept 3 = intimate moody variation at a different time of day. ") +
                 "Give it a short name and a 2-3 word English title hook (comfort or curiosity, true to the video, no false promises, no emojis). "
                 'Return ONLY JSON {"concepts":[{"name":"..","prompt":"..","hook":".."}]}')
        g = mk.gemini_json(gorev, mk.gemini_key(), image=bio.getvalue(), sicaklik=0.8, agir=True)
        out = []
        for c in g.get("concepts", [])[:max(1, adet)]:
            p = str(c.get("prompt", "")).strip()
            if len(p) > 80:
                out.append({"name": str(c.get("name", ""))[:40], "prompt": p + _SON, "hook": str(c.get("hook", ""))[:30]})
        return out
    except Exception as e:
        if type(e).__name__ == "Durdu":
            raise
        SON_HATA[0] = str(e)
        if "429" in str(e) or "quota" in str(e).lower():
            _YZ.update(kapali=True, neden="Gemini kotası doldu (429)")
        return []


def istem_hazirla(im, baslik=""):
    """Sahneye ozel EN IYI istem (1. kavram). Olmazsa genel istem."""
    k = kavram_uret(im, baslik or "cozy ambient loop video")
    return k[0]["prompt"] if k else _ISTEM0


def _gem_resim(im, istem):
    """Gemini gorsel modeli ('Nano Banana'): im + istem -> yeni PIL resim. Olmazsa None."""
    import base64
    import io
    import sys
    from PIL import Image, ImageOps
    mk = sys.modules.get("makine")
    if _YZ["kapali"] or not mk or not mk.gemini_key():
        return None
    key = mk.gemini_key()
    try:
        im = ImageOps.fit(im.convert("RGB"), (1280, 720))
        bio = io.BytesIO()
        im.save(bio, "JPEG", quality=92)
        if not _YZ["model"]:
            d = mk._http(f"{mk.GEM}/models?key={key}&pageSize=200")
            adlar = [m["name"].replace("models/", "") for m in d.get("models", [])
                     if "generateContent" in m.get("supportedGenerationMethods", []) and ("image" in m["name"] or "banana" in m["name"]) and "imagen" not in m["name"]]
            adlar.sort(key=lambda n: (0 if "flash" in n else 1, 1 if "preview" in n else 0, n))
            if not adlar:
                _YZ.update(kapali=True, neden="bu anahtarda gorsel modeli yok")
                return None
            _YZ["model"] = adlar
        body = {"contents": [{"parts": [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(bio.getvalue()).decode()}},
                                        {"text": istem}]}],
                "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}}
        son = ""
        for n in list(_YZ["model"]):
            try:
                r = mk._http(f"{mk.GEM}/models/{n}:generateContent?key={key}", body, timeout=120)
                for p in r["candidates"][0]["content"]["parts"]:
                    inl = p.get("inlineData") or p.get("inline_data")
                    if inl and inl.get("data"):
                        return ImageOps.fit(Image.open(io.BytesIO(base64.b64decode(inl["data"]))).convert("RGB"), (1280, 720))
                son = "gorsel donmedi"
            except Exception as e:
                son = str(e)[:120]
                if "HTTP 429" in son or "HTTP 403" in son or "HTTP 404" in son:
                    _YZ["model"].remove(n)
        if not _YZ["model"]:
            _YZ.update(kapali=True, neden=son)
        else:
            _YZ["neden"] = son
        return None
    except Exception as e:
        if type(e).__name__ == "Durdu":
            raise
        _YZ["neden"] = str(e)[:120]
        return None


def yz_gorsel(kaynak, istem=None, baslik=""):
    """1) Gemini kareyi inceleyip sahneye ozel istem yazar, 2) gorsel model sahneyi o istemle kapak kalitesine yukseltir (YAZI YOK)."""
    from PIL import Image, ImageOps
    if _YZ["kapali"]:   # kota doldu: bosuna deneme yok
        return None
    im = kaynak if hasattr(kaynak, "convert") else Image.open(kaynak)
    im = ImageOps.fit(im.convert("RGB"), (1280, 720))
    if istem:
        istem = "Use the attached frame as the scene reference and re-create it as a premium YouTube thumbnail background: " + istem
    return _gem_resim(im, istem or istem_hazirla(im, baslik))


def _metin_dogru(im, hook):
    """Resimdeki yaziyi Gemini'ye OKUTUR: harfler tam dogru mu? (yapay zeka bazen harf sasirir)"""
    import io
    import re
    import sys
    mk = sys.modules.get("makine")
    try:
        bio = io.BytesIO()
        im.resize((960, 540)).save(bio, "JPEG", quality=90)
        g = mk.gemini_json('Read ALL visible text in this image exactly as written. Return ONLY JSON {"text":"..."} (empty string if none).',
                           mk.gemini_key(), image=bio.getvalue(), sicaklik=0.0, agir=False)
        n = lambda t: re.sub(r"[^A-Z0-9]", "", str(t).upper())
        return n(g.get("text", "")) == n(hook)
    except Exception as e:
        if type(e).__name__ == "Durdu":
            raise
        return False


def yz_tipografi(taban, hook):
    """Yapay zeka basligi ANA TIPOGRAFI kuralina gore sahneye yazar; harfler okutularak DOGRULANIR. 2 deneme, olmazsa None."""
    hook = hook.upper().strip()
    for _ in range(2):
        r = _gem_resim(taban, "Keep this scene, its subjects, composition and lighting EXACTLY as they are. Add a title to this thumbnail artwork following these typography rules.\n\n" + tipo_blogu(hook))
        if r is not None and _metin_dogru(r, hook):
            return r
    return None


def uc_stil(kaynak, hook, rozet, klasor, ad="kucuk_resim", istem=None, baslik=""):
    """3 varyasyon (Studio 'Test ve Karsilastir' icin): A = yapay zeka tipografisi (dogrulanmis; olmazsa zarif yerel yazi),
    B = zarif yerel yazi, C = yazisiz saf resim (sadece sure rozeti). <ad>.jpg otomatik yuklenen A'dir."""
    k = Path(klasor)
    k.mkdir(parents=True, exist_ok=True)
    yz = yz_gorsel(kaynak, istem, baslik)
    ai = yz is not None
    if not ai and not _YZ.get("bildirildi"):
        _YZ["bildirildi"] = True
        try:
            import sys
            sys.modules["makine"].log("  ! Yapay zeka (Nano Banana) kullanılamadı, yerel kapak yapılıyor. Neden: " + (_YZ["neden"] or "bilinmiyor"))
        except Exception:
            pass
    taban = yz if ai else kaynak
    ta = yz_tipografi(taban, hook.upper().strip()) if ai else None
    if ta is not None:
        ta.save(k / f"{ad}.jpg", "JPEG", quality=93, optimize=True)
        out = [k / f"{ad}.jpg"]
    else:
        out = [kanca(taban, hook, rozet, k / f"{ad}.jpg", "A", isle=not ai)]
    out.append(kanca(taban, hook, rozet, k / f"{ad}_B.jpg", "B", isle=not ai))
    out.append(kanca(taban, "", rozet, k / f"{ad}_C.jpg", "C", isle=not ai))
    return out


def hook_bozuk_mu(baslik):
    """Eski surumun urettigi baslik yazisi saçma miydi? (sure/baglac/& iceriyorsa) -> o kapak bir kez yenilenir."""
    eski = [w for w in re.sub(r"[^\w\s&'-]|_", " ", baslik).split() if w.lower() not in DOLGU and not re.fullmatch(r"\d+\w*", w)][:3]
    return any(w.lower() in _DOLGU2 or w == "&" for w in eski)
