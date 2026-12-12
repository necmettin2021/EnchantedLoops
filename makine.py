"""Enchanted Makine: arayuzlu tek program.
Video yapar (gecisli), kendi muzigini uretir, baslik/aciklama/etiket/kucuk resmi hazirlar,
Studio'ya yukledigin videoyu otomatik bulup tum YouTube ayarlarini uygular."""
import datetime as dt
import json
import os
import queue
import random
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True   # __pycache__ birakma
import tempfile
import threading
import time
import traceback
import wave
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fx  # noqa: E402
import seo  # noqa: E402
import seo_dogrula  # noqa: E402
import kilit  # noqa: E402
import analitik_kaynak  # noqa: E402
import olaylar  # noqa: E402
import dogal_ses  # noqa: E402

ROOT = Path(__file__).resolve().parent
KLIP, CIKTI, MUZIK, GOR = ROOT / "klipler", ROOT / "cikti", ROOT / "muzik", ROOT / "gorseller"
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
STATE = ROOT / "state.json"
FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SC = ["https://www.googleapis.com/auth/youtube"]
VID_EXT = (".mp4", ".mov", ".mkv", ".webm")

BAN = ["disney", "pixar", "ghibli", "marvel", "nintendo", "mickey", "elsa", "olaf", "totoro", "pokemon"]
BANRE = re.compile(r"\b(" + "|".join(BAN) + r")\b", re.I)
USES = {"sleep": ["Sleep & Relaxation", "Deep Sleep", "Calm Evenings"],
        "study": ["Study & Focus", "Studying & Work", "Deep Focus"],
        "cabin": ["Study, Sleep & Relaxation", "Cozy Evenings", "Relax & Unwind"]}
TT = ["{T} | {D} Cozy Loop for {U}", "{D} of {T} Ambience | {U}",
      "{T} Loop Animation | {D} for {U}", "Cozy {T} | {D} Relaxing Ambience for {U}"]
HOOK = {"sleep": "A soft, endlessly looping scene to help you wind down and rest.",
        "study": "A calm, looping scene to keep you focused while you study or work.",
        "cabin": "A warm, looping scene made for slow evenings, studying and sleep."}
THEMES = {
    "cabin": ["Rainy Cabin Fireplace", "Snowy Mountain Cabin", "Cozy Log Cabin Storm", "Lakeside Cabin Rain",
              "Misty Forest Cabin", "Cabin Window Thunderstorm"],
    "sleep": ["Starry Night Forest", "Moonlit Meadow", "Sleepy Fireflies Lake", "Dreamy Night Garden",
              "Northern Lights Cabin", "Quiet Moonlit River"],
    "study": ["Cozy Study Library", "Autumn Forest Walk", "Quiet Waterfall Grove", "Sunny Garden Window",
              "Enchanted Forest Path", "Peaceful Village Morning"]}
CH_DESC = ("Cozy, calming animated loops for studying, sleeping and relaxing.\n\nForests, waterfalls, rainy cabins "
           "and starry nights, in long 30-60 minute videos you can leave running in the background.\n\n"
           "New videos regularly.\n\nAll visuals are created with AI-assisted tools.")
CH_KEYS = ('"cozy animation" "relaxing loop" "study ambience" "sleep ambience" "forest ambience" '
           '"cozy cabin rain" "waterfall sounds" "ambient visuals" "calming background" "animated scenery"')
PLAYLISTS = {"sleep": "Sleep Loops | Calming Visuals for Bedtime",
             "study": "Study & Focus Loops | Cozy Ambience",
             "cabin": "Rainy Cabin & Forest Ambience"}

_cb = None
ILERLEME = {"ad": "", "toplam": 0, "biten": 0, "t0": 0.0, "tahmin": 0}


def ilerle(ad, toplam, tahmin=0):
    """tahmin: bir birimin tahmini suresi (sn); ilk birim bitmeden 'kalan sure' bununla gosterilir."""
    ILERLEME.update({"ad": ad, "toplam": int(toplam), "biten": 0, "t0": time.time(), "tahmin": tahmin})


def ilerle_sira(biten):
    durdu_kontrol()
    ILERLEME["biten"] = int(biten)


def ilerle_temizle():
    ILERLEME.update({"ad": "", "toplam": 0, "biten": 0, "t0": 0.0, "tahmin": 0})


_GIZLI = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|ya29\.[0-9A-Za-z_\-\.]+|1//[0-9A-Za-z_\-]{20,}|(?i:bearer)\s+[0-9A-Za-z_\-\.]{12,}"
                    r"|(?i:key|token|access_token|refresh_token|client_secret|api_key)=[^&\s\"']+"
                    r"|(?i:\"(?:client_secret|refresh_token|access_token|token|api_key)\"\s*:\s*\"[^\"]+\"))")


def _gizle(s):
    """Anahtar / token / gizli bilgileri loglara yazmadan once maskeler."""
    return _GIZLI.sub("[GIZLENDI]", s)


def log(*a):
    msg = _gizle(" ".join(str(x) for x in a))
    try:
        with open(ROOT / "gunluk.txt", "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now():%d.%m %H:%M:%S} {msg}\n")
    except Exception:
        pass
    if _cb:
        _cb(msg)


class Hata(Exception):
    pass


class Durdu(BaseException):
    """Kullanici 'Durdur'a basti: hicbir 'except Exception' bunu yutmaz."""


STOP_EV = threading.Event()
ISCI_TID = [None]


def durdu_kontrol():
    if STOP_EV.is_set() and threading.get_ident() == ISCI_TID[0]:
        raise Durdu()


def uyu(sn):
    """time.sleep yerine: beklerken Durdur'a basilirsa hemen birakir."""
    bit = time.time() + sn
    while True:
        durdu_kontrol()
        k = bit - time.time()
        if k <= 0:
            return
        time.sleep(min(0.4, k))


def run(cmd, cwd=None, err=False):
    durdu_kontrol()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                         cwd=cwd, creationflags=NOWIN)
    while True:
        try:
            o, e = p.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if STOP_EV.is_set() and threading.get_ident() == ISCI_TID[0]:
                p.kill()
                p.communicate()
                raise Durdu()
    if p.returncode:
        raise Hata("ffmpeg hatasi:\n" + e[-1200:])
    return e if err else o


def sure(p, video=False):
    sel = ["-select_streams", "v:0", "-show_entries", "stream=duration"] if video else ["-show_entries", "format=duration"]
    out = run([FP, "-v", "error", *sel, "-of", "csv=p=0", str(p)]).strip().split("\n")[0]
    try:
        return float(out)
    except ValueError:
        return float(run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())


_STATE_KILIT = threading.RLock()


def load_state():
    """Durum dosyasini okur. Baska bir is yazarken yarim dosya okunmasin diye kilit + kisa yeniden deneme kullanir."""
    for i in range(5):
        try:
            with _STATE_KILIT:
                return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        except (ValueError, OSError):
            uyu(0.15)
    bak = STATE.with_suffix(".json.bak")
    try:
        return json.loads(bak.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(s):
    """Atomik yazim: once gecici dosyaya yaz, sonra yerine koy (yazarken elektrik/cokme dosyayi bozmasin)."""
    with _STATE_KILIT:
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
        try:
            if STATE.exists():
                STATE.with_suffix(".json.bak").write_bytes(STATE.read_bytes())
        except OSError:
            pass
        os.replace(tmp, STATE)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def gorseller():
    return sorted(p for p in GOR.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXT) if GOR.exists() else []


def clips():
    return sorted(p for p in KLIP.iterdir() if p.suffix.lower() in VID_EXT) if KLIP.exists() else []


# ------------------------------------------------------------- metin
def dur_label(m):
    if m < 55:
        return f"{max(1, int(m))} Minutes"
    h = round(m / 60 * 2) / 2  # yarim saate yuvarla: 125 dk -> 2 Hours, 140 dk -> 2.5 Hours
    return "1 Hour" if h == 1 else f"{h:g} Hours"


def metadata(theme, kind, minutes, scene=""):
    T, D = theme.title(), dur_label(minutes)
    h = sum(map(ord, theme)) + int(minutes)
    titles = [TT[(h + i) % 4].format(T=T, D=D, U=USES[kind][(h + i) % 3]) for i in range(3)]
    words = [w for w in theme.lower().split() if len(w) > 3]
    tags = [theme.lower(), f"{theme.lower()} ambience", f"{theme.lower()} {D.lower()}"] + words + [
        "cozy animation", "relaxing loop", "study ambience", "sleep ambience", "ambient", "calming",
        "background video", "focus", "relax", "loop animation"]
    out, tot = [], 0
    for t in tags:
        if tot + len(t) + 1 > 450:
            break
        out.append(t)
        tot += len(t) + 1
    desc = (f"Welcome to {T}. {HOOK[kind]}\n\nThis is a seamless {D.lower()} loop with soothing natural ambient sounds, "
            "so you can leave it running in the background without interruptions."
            + (f"\n\n{scene}" if scene else "")
            + "\n\nPerfect for: studying, working, reading, meditation, sleep, or simply relaxing.\n\n"
            "New cozy loops regularly. Subscribe so you never miss one.\n\n"
            f"Visuals created with AI-assisted tools.\n\n#cozy #ambience #{kind}ambience")
    return titles, desc, out, D.upper()


def thumbnail(frame, big, small, out):
    try:   # yeni kanca tasarimi + 2 varyasyon (Studio "Test ve Karsilastir" icin _B, _C)
        import kapak
        o = Path(out)
        kapak.uc_stil(frame, kapak.hook_uret(small) if len(small) > 28 else small, big, o.parent, o.stem)
        return
    except Exception as e:
        log("  ! Yeni kucuk resim tasarimi kullanilamadi, eski tasarim:", str(e)[:80])
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        shutil.copy(frame, out)
        return
    img = Image.open(frame).convert("RGB").resize((1280, 720))
    sh = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    d = ImageDraw.Draw(sh)
    for y in range(720):
        d.line([(0, y), (1280, y)], fill=(0, 0, 0, int(max(0, (y - 340) / 380) * 190)))
    img = Image.alpha_composite(img.convert("RGBA"), sh)
    d = ImageDraw.Draw(img)

    def font(sz):
        for p in ["C:/Windows/Fonts/arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
            if Path(p).exists():
                return ImageFont.truetype(p, sz)
        return ImageFont.load_default()
    d.text((60, 470), big, font=font(150), fill="white", stroke_width=6, stroke_fill="black")
    sz = 52
    while d.textlength(small, font=font(sz)) > 1150 and sz > 24:
        sz -= 4
    d.text((66, 640), small, font=font(sz), fill=(255, 226, 150), stroke_width=3, stroke_fill="black")
    img.convert("RGB").save(out, "JPEG", quality=92)


# ------------------------------------------------------------- Gemini (ucretsiz metin katmani)
GEM = "https://generativelanguage.googleapis.com/v1beta"
IDEA = ROOT / "fikir.json"
ENV = {"cabin": "a warm wooden cabin interior at night, a crackling fireplace, a window showing heavy rain, a glowing lantern",
       "sleep": "a peaceful moonlit forest clearing with drifting fireflies, a calm pond reflecting the stars",
       "study": "a sunlit cozy reading nook by a large window over a lush garden, stacked books and a steaming cup of tea"}
MOTION = {"cabin": "rain streaks sliding down the window, fireplace glow flickering, soft steam rising from a mug",
          "sleep": "stars twinkling, fireflies drifting slowly, gentle moonlight shimmering on the water",
          "study": "dust motes floating in sunlight, curtains swaying slightly, leaves moving in a gentle breeze"}
MUSIC_TR = {"cabin": ("Ambient, Sakin (Calm), Rüya gibi (Dreamy)", "calm, ambient, cozy, rain"),
            "sleep": ("Ambient, Sakin (Calm), Rüya gibi (Dreamy)", "sleep, dreamy, soft, night"),
            "study": ("Ambient, Sakin (Calm), Sinematik", "focus, calm, soft piano, ambient")}


def gemini_key():
    import os
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    f = ROOT / "gemini_key.txt"
    if not k and f.exists():
        k = f.read_text(encoding="utf-8").strip()
    return k


def save_gemini_key(k):
    (ROOT / "gemini_key.txt").write_text(k.strip(), encoding="utf-8")


def _http_ham(url, data=None, timeout=60):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8") if data is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: " + e.read().decode("utf-8", "replace")[:300])


def _http(url, data=None, timeout=60):
    durdu_kontrol()
    kutu = {}

    def is_():
        try:
            kutu["r"] = _http_ham(url, data, timeout)
        except BaseException as ex:
            kutu["e"] = ex
    t = threading.Thread(target=is_, daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.4)
        durdu_kontrol()
    if "e" in kutu:
        raise kutu["e"]
    return kutu["r"]


def gemini_models(key):
    d = _http(f"{GEM}/models?key={key}&pageSize=200")
    out = []
    for m in d.get("models", []):
        n = m.get("name", "").replace("models/", "")
        if "generateContent" not in m.get("supportedGenerationMethods", []) or not ("flash" in n or "-pro" in n) or not n.startswith("gemini"):
            continue
        if any(x in n for x in ("banana", "lyria", "deep-research", "image", "tts", "live", "audio", "embed", "veo", "imagen", "omni", "robotics",
                                "computer", "thinking", "learnlm", "gemma")):
            continue
        out.append(n)

    def ver(n):
        m = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        return float(m.group(1)) if m else 0.0
    # EN GUCLU once: lite EN SONA, kararli surum onde, yuksek surum onde, ayni surumde pro > flash
    out.sort(key=lambda n: (1 if "lite" in n else 0, 1 if ("preview" in n or "exp" in n) else 0, -ver(n), 0 if "-pro" in n else 1))
    simdi = time.time()
    canli = [n for n in out if _OLU.get(n, 0) < simdi]   # yakin zamanda limit/404 veren model kisa sure atlanir
    return canli or out


_OLU = {}
KOTA = {"dolu": 0.0}   # YouTube gunluk kota doldu mu (panel mesaji icin)
def kota_sifirlanma(t=None):
    """YouTube gunluk kotasi Pasifik saatiyle gece yarisi sifirlanir. Doner: UTC epoch (saniye)."""
    t = t or time.time()
    now = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    y = now.year
    def pazar(yil, ay, kacinci):
        d = dt.datetime(yil, ay, 1, tzinfo=dt.timezone.utc)
        d += dt.timedelta(days=(6 - d.weekday()) % 7 + 7 * (kacinci - 1))
        return d
    bas = pazar(y, 3, 2).replace(hour=10)    # ABD yaz saati: Mart 2. pazar 02:00 PST
    son = pazar(y, 11, 1).replace(hour=9)    # Kasim 1. pazar 02:00 PDT
    off = -7 if bas <= now < son else -8
    yerel = now + dt.timedelta(hours=off)
    gece = dt.datetime(yerel.year, yerel.month, yerel.day, tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    return (gece - dt.timedelta(hours=off)).timestamp()


def kota_durumu(state=None):
    """{'aktif': bool, 'saat': 'HH:MM' (Turkiye), 'kalan_dk': int}. Kota doldugu ani state'e kaydeder."""
    t = KOTA.get("dolu", 0.0)
    if state is not None:
        if t > float(state.get("kota_dolu", 0) or 0):
            state["kota_dolu"] = t
            try:
                save_state(state)
            except Exception:
                pass
        t = max(t, float(state.get("kota_dolu", 0) or 0))
    if not t:
        return {"aktif": False}
    reset = kota_sifirlanma(t)
    kalan = reset - time.time()
    if kalan <= 0:
        return {"aktif": False}
    tr = dt.datetime.fromtimestamp(reset, dt.timezone.utc) + dt.timedelta(hours=3)
    return {"aktif": True, "saat": f"{tr:%H:%M}", "kalan_dk": int(kalan // 60)}


def kota_temizle(state=None):
    KOTA["dolu"] = 0.0
    if state is not None:
        state["kota_dolu"] = 0
        save_state(state)


GEM_STAT = {"model": {}, "hatalar": []}   # kayit raporu icin: hangi model kac istek/token/hata


def _stat(n, d=None, e=None):
    m = GEM_STAT["model"].setdefault(n, {"istek": 0, "giris": 0, "cikis": 0, "hata": 0, "k429": 0})
    if e is not None:
        m["hata"] += 1
        if "HTTP 429" in str(e):
            m["k429"] += 1
        GEM_STAT["hatalar"] = (GEM_STAT["hatalar"] + [f"{dt.datetime.now():%H:%M:%S} {n}: {str(e)[:160]}"])[-12:]
        return
    m["istek"] += 1
    u = (d or {}).get("usageMetadata") or {}
    m["giris"] += int(u.get("promptTokenCount") or 0)
    m["cikis"] += int(u.get("candidatesTokenCount") or 0) + int(u.get("thoughtsTokenCount") or 0)


def _model_olu(n, e):
    m = str(e)
    if "HTTP 429" in m or "HTTP 404" in m or "HTTP 403" in m:
        _OLU[n] = time.time() + (900 if "HTTP 429" in m else 3600)
    elif "HTTP 503" in m or "timed out" in m.lower() or "HTTP 500" in m:   # yogun/yanitsiz model: 3-8 dk dinlendir, siradaki modelle devam
        _OLU[n] = time.time() + (180 if "HTTP 503" in m or "HTTP 500" in m else 480)


def _json_ilk(txt):
    """Metindeki ILK tam JSON nesnesini okur; arkasindaki fazlalik (ikinci nesne, aciklama) yok sayilir."""
    s = txt.find("{")
    if s < 0:
        raise ValueError("yanitta JSON yok")
    return json.JSONDecoder().raw_decode(txt[s:])[0]


def gemini_json(prompt, key, image=None, sicaklik=0.9, agir=True):
    """image: JPEG bayt dizisi (istege bagli, bolge tespiti icin)."""
    last = None
    try:
        models = gemini_models(key)
    except Exception as e:
        m = str(e)
        if "API key" in m or "HTTP 400" in m or "HTTP 403" in m:
            raise Hata("Gemini anahtari gecersiz. aistudio.google.com/apikey adresinden yenisini al ve kaydet.")
        raise Hata("Gemini'ye ulasilamadi (internet?): " + m[:150])
    if not models:
        raise Hata("Bu anahtarla kullanilabilir Gemini modeli bulunamadi (lite olmayan) bir Gemini modeli su an kullanilamiyor. Limit dolmus olabilir: 15-30 dk sonra tekrar dene (program dusuk kaliteli modele GECMEZ).")
    if agir:   # SEO yazimi: LITE model kaliteyi dusurur, hic kullanilmaz
        models = [n for n in models if "lite" not in n]
        if not models:
            raise Hata("Guclu bir Gemini modeli su an kullanilamiyor (limit dolmus olabilir). 15-30 dk sonra tekrar dene; program dusuk kaliteli modele GECMEZ.")
    else:      # ceviri: guclu FLASH once, pro kotasi SEO'ya kalsin; lite sadece SON care (ayri, genis kotasi var)
        models = ([n for n in models if "flash" in n and "lite" not in n] + [n for n in models if "flash" not in n and "lite" not in n]
                  + [n for n in models if "lite" in n])
    t_basla = time.time()
    for n in models[:4]:
        if time.time() - t_basla > 330:   # toplam sure siniri: sonsuza kadar beklemesin
            log("  ⏱ Gemini 5,5 dakikadir yanit vermedi: bekleme birakildi.")
            break
        t_dene = time.time()
        log(f"  🤖 Gemini ({n}) yazıyor… (en fazla {100 if agir else 120} sn beklerim)")
        parts = [{"text": prompt}]
        if image:
            import base64
            parts.insert(0, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image).decode()}})
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"temperature": sicaklik, "responseMimeType": "application/json"}}
        try:
            d = _http(f"{GEM}/models/{n}:generateContent?key={key}", body, timeout=(90 if n == models[0] else (100 if agir else 120)))
            _stat(n, d)
            log(f"  ✓ Gemini yanıt verdi ({int(time.time() - t_dene)} sn)")
            txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
            return _json_ilk(txt)
        except Exception as e:
            last = e
            _stat(n, e=e)
            _model_olu(n, e)
            log(f"  ! Gemini ({n}) {int(time.time() - t_dene)} sn sonra olmadi: {str(e)[:110]}")
    es = str(last)
    if any(k in es for k in ("429", "RESOURCE_EXHAUSTED", "quota", "Quota")):
        raise Hata("[LIMIT] Gemini ucretsiz kotasi dolu (dakikalik/gunluk). " + es[:120])
    if any(k in es for k in ("API key", "API_KEY", "403", "401", "PERMISSION")):
        raise Hata("[ANAHTAR] Gemini anahtari gecersiz/izinsiz gorunuyor (Kurulum'dan kontrol et). " + es[:120])
    raise Hata("Gemini yanit vermedi (gecici: yogunluk/baglanti olabilir). " + es[:160])


NISH_SEED = ["rain sounds for sleeping", "cozy cabin ambience", "fireplace crackling sounds", "study with me ambience",
             "lofi study ambience", "cozy ambience", "relaxing sleep ambience", "rainy day ambience", "forest night ambience",
             "snowfall ambience", "cozy library ambience", "coffee shop ambience", "thunderstorm sounds for sleeping",
             "ambient background for work", "calming loop animation"]
NISH_KELIME = re.compile(r"(rain|cozy|cosy|ambien|sleep|study|fire|forest|cabin|lofi|lo-fi|snow|library|coffee|night|relax|"
                         r"focus|calm|sound|storm|thunder|work|read|asmr|white noise|nature)", re.I)


def gemini_arama(prompt, key):
    """Gemini + Google Arama (guncel bilgi). JSON modu bu aracla birlikte kullanilamaz, bu yuzden ham metin doner."""
    last = None
    for n in gemini_models(key)[:4]:
        body = {"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
                "generationConfig": {"temperature": 0.3}}
        try:
            d = _http(f"{GEM}/models/{n}:generateContent?key={key}", body, timeout=120)
            return "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
        except Exception as e:
            last = e
            _model_olu(n, e)
    raise Hata("Google aramali Gemini yanit vermedi: " + str(last)[:150])


def gemini_trendler(key):
    q = (f"Today is {dt.date.today():%B %d, %Y}. Use Google Search to find what people are CURRENTLY searching for and watching on "
         "YouTube in the niche of cozy ambience and ambient loop videos for studying, sleeping and relaxing (rain sounds, fireplace, "
         "cozy cabin, forest, snow, study with me, lofi, library, coffee shop). Return ONLY JSON: "
         '{"trending": ["up to 30 short search phrases that are popular or rising right now, lowercase, 2-6 words each"]}')
    txt = gemini_arama(q, key)
    g = _json_ilk(txt)
    return [re.sub(r"\s+", " ", str(x).lower()).strip() for x in g.get("trending", []) if isinstance(x, str) and 3 <= len(str(x)) <= 60][:30]


def _anahtar_istihbarat_ham(key, state, yenile=False):
    """Gercek arama talebi: YouTube otomatik tamamlama (insanlarin en cok yazdigi ifadeler) + anahtar varsa Gemini'nin
    Google aramasiyla guncel trendler. 3 gun onbellek. Donus: {'oneriler': [...], 'trendler': [...]}"""
    c = state.get("istihbarat") or {}
    if not yenile and c.get("t", 0) > time.time() - 3 * 86400 and c.get("oneriler"):
        return c
    oneri, goruldu = [], set()
    for sd in NISH_SEED:
        try:
            liste = seo.oneriler(sd)[:5]
        except Exception:
            liste = []
        for x in liste:
            k = re.sub(r"\s+", " ", x.lower()).strip()
            if k not in goruldu and NISH_KELIME.search(k) and 3 <= len(k) <= 60:
                goruldu.add(k)
                oneri.append(k)
    trend = []
    if key:
        try:
            trend = gemini_trendler(key)
        except Exception as e:
            log("  (guncel trend aramasi yapilamadi, otomatik tamamlama kullaniliyor:", str(e)[:70] + ")")
    out = {"t": time.time(), "oneriler": oneri[:70], "trendler": trend}
    state["istihbarat"] = out
    save_state(state)
    return out


def anahtar_istihbarat(key, state, yenile=False):
    """YouTube otomatik tamamlama + Gemini trendleri (3 gun onbellek) + kanalin KENDI YouTube Analytics arama terimleri (izin varsa)."""
    ist = dict(_anahtar_istihbarat_ham(key, state, yenile))
    try:
        import dil_motor
        ist["kanal_arama"] = analitik_kaynak.arama(state, dil_motor.analitik_servis)
    except Exception:
        ist["kanal_arama"] = []
    return ist


def kelime_bankasi(ist):
    """Isteme konacak anahtar kelime listesi: once guncel trendler, sonra en cok aranan ifadeler (tekrarsiz)."""
    out, g = [], set()
    for x in (ist.get("kanal_arama") or [])[:25] + (ist.get("isleyen_konular") or []) + (ist.get("trendler") or [])[:25] + (ist.get("oneriler") or [])[:45]:
        if x not in g:
            g.add(x)
            out.append(x)
    return out


def _hata_metni(e):
    """Hatanin tam metni (googleapiclient HttpError govdesi dahil): neden ve detay gorunsun."""
    s = str(e)
    c = getattr(e, "content", None)
    if c:
        try:
            s += " | " + (c.decode("utf-8", "ignore") if isinstance(c, bytes) else str(c))
        except Exception:
            pass
    return re.sub(r"\s+", " ", s)


YENIDEN_BEKLE = (0, 6, 25)   # gecici hatalarda (failedPrecondition, 5xx, limit) tekrar deneme araliklari (sn)


def _gecici_hata(s):
    return any(x in s for x in ("failedPrecondition", "Precondition check failed", "backendError", "rateLimit", "HTTP 5", " 500 ", " 503 "))


def _dil_adaylari(lang):
    """Varsayilan dil bos/en ise once ABD Ingilizcesi (en-US) denenir, YouTube kabul etmezse en."""
    return ["en-US", "en"] if (lang or "") in ("", "en", "en-US") else [lang]


def _guncelle_snippet(yt, vid, d, cat, lang, loc, sart=False, dil_koru=False):
    """Videoyu KADEMELI yazar. sart=True: dil/varsayilan dil eklemek asil isse, dilsiz surumlere ASLA dusmez (sessiz basarisizlik yok);
    basaramazsa hata verir. Donus: basarili surumun adi."""
    surumler = []
    for dl in ([lang] if dil_koru else _dil_adaylari(lang)):
        l2 = {k: v for k, v in (loc or {}).items() if k != dl}   # varsayilan dil ayni zamanda ceviri anahtari olamaz
        g = _snippet_body(vid, d, cat, dl, l2 if l2 else None, bos_dil=dil_koru)
        etl = json.loads(json.dumps(g))
        etl["snippet"].pop("tags", None)
        if l2:
            surumler.append((f"tam [{dl}]", "snippet,localizations", g))
            surumler.append((f"etiketsiz, diller duruyor [{dl}]", "snippet,localizations", etl))
        else:
            surumler.append((f"tam [{dl}]", "snippet", g))
            surumler.append((f"etiketsiz [{dl}]", "snippet", etl))
    if not sart:   # yeni/yeniden yazilan videolar: metin kaybolmasin diye son care surumler
        sade = _snippet_body(vid, d, cat, lang, bos_dil=dil_koru)
        et = json.loads(json.dumps(sade))
        et["snippet"].pop("tags", None)
        mini = json.loads(json.dumps(et))
        mini["snippet"].pop("defaultLanguage", None)
        surumler.append(("dilsiz (DILLER EKLENMEDI)", "snippet", sade))
        surumler.append(("yalniz baslik+aciklama (DILLER EKLENMEDI)", "snippet", mini))
        guvenli = json.loads(json.dumps(mini))
        guvenli["snippet"]["categoryId"] = "22"
        surumler.append(("baslik+aciklama (kategori 22)", "snippet", guvenli))
    son = None
    for ad, part, body in surumler:
        for bekle in YENIDEN_BEKLE:
            if bekle:
                uyu(bekle)
            try:
                yt.videos().update(part=part, body=body).execute()
                return ad
            except Exception as e:
                son = e
                if not _gecici_hata(_hata_metni(e)):
                    break
    raise son


GENEL_ETIKET = ["cozy animation", "relaxing loop", "ambient loop", "calming background", "study ambience", "sleep ambience",
                "background video", "cozy ambience"]


def _basligi_sigdir(t, sinir=70):
    """70 karakteri asan basligi anlamli yerden keser (once sondaki | / - bolumunu atar)."""
    if len(t) <= sinir:
        return t
    parca = re.split(r"(\s[|•–—]\s|\s-\s)", t)
    while len("".join(parca)) > sinir and len(parca) > 1:
        parca = parca[:-2]
    k = "".join(parca).strip()
    if 30 <= len(k) <= sinir:
        return k
    return t[:sinir].rsplit(" ", 1)[0].rstrip(" |-–—:,")


_HT_FILL = {"ambience", "ambiance", "music", "sounds", "sound", "relaxing", "sleep", "study", "loop", "video", "cozy", "cosy", "ambient"}


def _etiket_havuzu(a):
    """Ana anahtar kelimeden turetilen, videoya OZEL uzun kuyruklu etiket havuzu (<=30 karakter)."""
    a = re.sub(r"\s+", " ", (a or "").lower()).strip()
    if not a:
        return []
    ek = ["", " ambience", " music", " sounds", " loop", " animation", " background", " relaxing", " for studying", " for reading",
          " for sleeping", " 1 hour", " no ads", " night", " calm", " soft", " video", " cozy"]
    return [t for t in dict.fromkeys((a + e).strip() for e in ek) if len(t) <= 30]


def _hashtag_adaylari(a, kind):
    ws = [w for w in re.findall(r"[a-z]{4,}", (a or "").lower()) if w not in _HT_FILL]
    return list(dict.fromkeys(ws))[:3] + ["cozy"]


def _etiket_sec(liste, ek):
    """Sirayla 25 etikete / 490 karaktere kadar secer; 18'e ulasilamazsa ilk 6 (videoya ozel) korunur, en uzun etiketler atilip
    daha kisalari (once listedeki artanlar, sonra ana kelime varyantlari, sonra genel etiketler) eklenir."""
    lim = seo_dogrula.ETIKET_MAX_TOPLAM
    sonuc = []
    for t in liste:
        if len(sonuc) < 25 and seo_dogrula.etiket_uzunluk(sonuc + [t]) <= lim:
            sonuc.append(t)
    for t in sorted([x for x in dict.fromkeys(list(liste) + list(ek)) if x not in sonuc], key=len):
        if len(sonuc) >= seo_dogrula.ETIKET_ADET[0]:
            break
        while seo_dogrula.etiket_uzunluk(sonuc + [t]) > lim and len(sonuc) > 6:
            uzun = max(range(6, len(sonuc)), key=lambda i: len(sonuc[i]))
            if len(sonuc[uzun]) <= len(t):
                break
            sonuc.pop(uzun)
        if seo_dogrula.etiket_uzunluk(sonuc + [t]) <= lim:
            sonuc.append(t)
    return sonuc


def kalite_duzelt(n, anahtar="", kind="cabin", kisa=False, koru=()):
    """Metni YERINDE duzeltir: Baslik Bicimi, <=70 karakter, cumle buyuk harfleri, ana anahtar kelime ilk 150 karakterde,
    1-3 hashtag (hepsi FARKLI konuda, yazim varyanti yok; Shorts'ta #Shorts), 18-25 temiz etiket (toplam <=490, <=30 karakter).
    koru: muzik/kredi satirlari ayni KORUNUR (buyuk-kucuk harf dahil hicbir degisiklik yapilmaz)."""
    a = re.sub(r"\s+", " ", anahtar or "").strip()
    n["title"] = _basligi_sigdir(seo.baslik_duzelt(n["title"]))
    d, yer = n["description"], {}
    for i, ln in enumerate([x for x in koru if x]):
        tok = f"§K{i}§"
        if ln in d:
            d = d.replace(ln, tok, 1)
            yer[tok] = ln
    d = seo.aciklama_duzelt(d)
    bulunan, govde = [], []
    for ln in d.split("\n"):   # hashtagleri topla ve metinden cikar (link satirlarina dokunma)
        if "http" in ln:
            govde.append(ln)
            continue
        bulunan += re.findall(r"(?<!\w)#(\w+)", ln)
        govde.append(re.sub(r"(?<!\w)#\w+", "", ln).rstrip())
    d = re.sub(r"\n{3,}", "\n\n", "\n".join(govde)).strip()
    if a and a.lower() not in d[:150].lower():
        d = f"{seo.baslik_duzelt(a)}: a calm, looping cozy scene made for relaxing, studying and sleep.\n\n" + d
    zorunlu = ["Shorts"] if kisa else []
    secilen = []
    for h in bulunan + _hashtag_adaylari(a, kind):
        if len(secilen) >= 3 - len(zorunlu):
            break
        if any(seo_dogrula.ayni_konu(h, x) for x in secilen + zorunlu):
            continue
        secilen.append(h)
    secilen = (secilen or ["cozy"]) + zorunlu
    d = d + "\n\n" + " ".join("#" + h for h in secilen)
    for tok, ln in yer.items():
        d = d.replace(tok, ln)
    n["description"] = re.sub(r"[ \t]+\n", "\n", d).strip()[:4900]

    def _t(x):
        return re.sub(r"\s+", " ", seo._EMOJI.sub("", str(x))).strip().lower().replace("<", "").replace(">", "")
    liste, g = [], set()
    for t in ([_t(a)] if a and len(a) <= 30 else []) + [_t(x) for x in n.get("tags", [])]:
        if t and len(t) <= 30 and t not in g and not hasbad(t):
            g.add(t)
            liste.append(t)
    ek = [x for x in (_t(y) for y in list(_etiket_havuzu(a)) + list(GENEL_ETIKET)) if x]
    n["tags"] = _etiket_sec(liste, ek)
    return n


def kalite_olc(n, anahtar="", dil_sayisi=0):
    n["kalite"] = seo.kalite_kontrol(n["title"], n["description"], n["tags"], anahtar, dil_sayisi, MIN_DIL)
    return n["kalite"]



def hasbad(x):
    return bool(BANRE.search(str(x)))


def muzik_rehberi(kind, extra=""):
    filt, words = MUSIC_TR[kind]
    return ("MÜZİK İNDİRME REHBERİ (bir kez, 15 parça yeter):\n"
            "1) studio.youtube.com → sol menü 'Ses kitaplığı' → 'Ücretsiz müzik' sekmesi\n"
            "2) Filtre: Atıf → 'Atıf gerekmiyor' (Attribution not required)\n"
            f"3) Tür / ruh hali: {filt}\n"
            f"4) Arama kutusuna şunları dene: {words}{(', ' + extra) if extra else ''}\n"
            "5) 2 dakikadan uzun, vokalsiz parçaları seç, her birinin yanındaki indirme okuna bas\n"
            f"6) İndirdiklerini 'muzik/{kind}' klasörüne at (genel müzik için doğrudan 'muzik' klasörüne). Program fikre uygun klasörden seçip karıştırır.")


def offline_idea(kind, used):
    pool = [t for t in THEMES[kind] if t not in used] or THEMES[kind]
    theme = pool[0]
    scene = f"{theme}: {ENV[kind]}."
    return {"theme": theme, "kind": kind, "scene": scene, "effects": fx.pick_effects(kind, theme, scene),
            "why_tr": "Bu tür sakin, uzun süre izlenen döngü sahneleri arama ve öneri sisteminde sürekli talep görüyor.",
            "image_prompt": f"{scene} Cozy storybook illustration, warm soft lighting, rich detail, painterly style, "
                            "wide 16:9 composition, no text, no watermark, no close-up faces.",
            "video_prompts": [f"Animate this image with very subtle motion only: {MOTION[kind]}. Camera completely static, "
                              "calm seamless loop, no scene cuts, no text, no new objects appearing. 8 seconds.",
                              f"Same scene, slow gentle push-in camera, subtle motion only: {MOTION[kind]}. "
                              "No cuts, no text, calm and peaceful. 8 seconds."],
            "music_search": MUSIC_TR[kind][1]}


def make_idea(state, key=""):
    used = state.get("used", [])
    kinds = state.get("kinds", {})
    kind = min(("cabin", "sleep", "study"), key=lambda k: kinds.get(k, 0))
    idea = None
    if key:
        p = ("You are a YouTube strategist for the channel 'Enchanted Loops': cozy, calming animated loop videos "
             "(30-120 minutes) for studying, sleeping and relaxing, English-speaking audience. "
             f"Videos already made (do not repeat): {used[-15:]}. "
             + (f"Best performing existing videos on the channel (learn from them): {state.get('top_titles')}. " if state.get("top_titles") else "")
             + (f"Channel performance (average views per day): {state['analiz_ozet']}. Favor what performs best but keep variety. "
                if state.get("analiz_ozet") else "")
             + f"Preferred type this time: {kind} "
             "(cabin = rainy/snowy cabin, sleep = night scenes, study = daytime cozy scenes). "
             "Invent ONE new, highly searchable, visually appealing loop video idea with gentle looping motion "
             "(rain, fire, snow, fireflies, steam, curtains). Rules: no copyrighted characters or brands, no people "
             "close-ups, no text in the image. Return ONLY JSON with keys: "
             '"theme" (2-5 words, Title Case), "kind" (cabin|sleep|study), "scene" (one English sentence), '
             '"why_tr" (one Turkish sentence on why it should do well), '
             '"image_prompt" (detailed English prompt for one 16:9 illustration, cozy painterly style), '
             '"video_prompts" (list of exactly 2 English prompts to animate that image for 8 seconds each: '
             "clip 1 static camera subtle motion; clip 2 slow gentle push-in; seamless, no cuts, no text), "
             '"effects" (2-4 items from ["rain","snow","steam","fire","fireflies","dust","stars","mist"] that fit the scene), '
             '"music_search" (comma separated English search words for a free ambient music library).')
        try:
            g = gemini_json(p, key)
            vp = [str(x) for x in g.get("video_prompts", []) if str(x).strip()][:2]
            if g.get("theme") and g.get("image_prompt") and len(vp) == 2 and not hasbad(g):
                k2 = g.get("kind") if g.get("kind") in USES else kind
                eff = [e for e in g.get("effects", []) if e in fx.EFFECT_NAMES][:4]
                idea = {"theme": str(g["theme"]).strip().title()[:60], "kind": k2, "scene": str(g.get("scene", "")),
                        "effects": eff or fx.pick_effects(k2, str(g["theme"]), str(g.get("scene", ""))),
                        "why_tr": str(g.get("why_tr", "")), "image_prompt": str(g["image_prompt"]),
                        "video_prompts": vp, "music_search": str(g.get("music_search", MUSIC_TR[k2][1]))}
        except Hata as e:
            log("! Gemini kullanilamadi, hazir sablon kullaniliyor:", str(e)[:160])
    if not idea:
        idea = offline_idea(kind, used)
    idea["used"] = False
    idea["music_guide"] = muzik_rehberi(idea["kind"], idea.get("music_search", ""))
    idea["music_status"] = muzik_durumu(idea["kind"])
    IDEA.write_text(json.dumps(idea, indent=1, ensure_ascii=False), encoding="utf-8")
    (ROOT / "fikir.txt").write_text(
        f"FİKİR: {idea['theme']} ({idea['kind']})\n{idea['why_tr']}\nEfektler (program ekler): {', '.join(idea['effects'])}\n\n"
        f"GÖRSEL İSTEMİ (tek görsel yeterli, hareketi program ekler):\n{idea['image_prompt']}\n\n"
        f"(İsteğe bağlı, yapay zekâ videosu istersen)\nVİDEO İSTEMİ 1:\n{idea['video_prompts'][0]}\n\nVİDEO İSTEMİ 2:\n{idea['video_prompts'][1]}\n\n"
        f"{idea['music_guide']}\n", encoding="utf-8")
    return idea


def load_idea():
    try:
        d = json.loads(IDEA.read_text(encoding="utf-8"))
        return None if d.get("used") else d
    except Exception:
        return None


SEO_KURAL = ("SEO rules (follow strictly). TITLE: format '<Scene and main keyword> | <real duration> <1-2 concrete details or theme>', at most 70 "
             "characters, e.g. 'Cozy Cabin Ambience | 1 Hour Rain on the Window & Crackling Fireplace'. Use the REAL duration given for the video "
             "(a video under 60 seconds must NOT contain Hour or Min). Describe the scene from what is really visible; never invent anything that "
             "is not there. NEVER put these in a title: 'for Sleep', 'to Sleep', 'to Relax', 'for Relaxing', 'Sleep & Relaxation', 'Relaxing Music', "
             "'Meditation', emoji, ALL-CAPS words, 4K/HDR, brand or character names. Use 'POV' only if the video truly is a first-person journey. "
             "If the video has a seasonal or holiday theme (Christmas, Halloween, autumn, winter...) put that theme in the title AND in the first "
             "sentence of the description. DESCRIPTION: the first 150 characters carry the main keyword and the scene; then 3-4 short paragraphs "
             "specific to THIS video (for a video under 60 seconds: 60-120 words in total); no keyword stuffing, no false claims; end with 1-3 "
             "hashtags that cover DIFFERENT topics (never spelling variants of each other such as #cozy and #cosy; add #Shorts for videos under 60 "
             "seconds). TAGS: 18-25 tags; all tags together at most 490 characters (a multi-word tag counts +2 for its quotes, plus 1 per comma); "
             "each tag at most 30 characters (keep them short: about 15-22 characters on average, so that 18+ tags fit); no duplicates; the FIRST 6 tags must be specific to this video (scene, theme, subjects), not generic "
             "ones like 'cozy animation' or 'relaxing loop'.")


def gemini_meta(theme, kind, minutes, scene, key, banka=None, geri=None):
    D = seo_dogrula.sure_etiketi(minutes * 60)
    p = ("Write YouTube metadata for the channel 'Enchanted Loops' (cozy animated ambient loops for study, sleep and "
         "relaxation, English-speaking audience, natural ambient sounds, visuals made with AI). "
         f"Video: {theme}; type: {kind}; length: {D}; scene: {scene or 'n/a'}. "
         + (("KEYWORD BANK = real search demand (YouTube autocomplete + current trends): " + json.dumps(banka[:50], ensure_ascii=False)
             + ". Choose the phrase from the bank that truly matches this video as the primary keyword (first words of the title and "
             "first sentence of the description) and weave 2-4 other fitting phrases into description and tags. ") if banka else "")
         + SEO_KURAL + (f" YOUR PREVIOUS ANSWER FAILED THESE CHECKS, FIX THEM: {geri}. " if geri else "") + " Return ONLY JSON: "
         '{"titles": [3 distinct titles following the title format, max 70 chars, the real duration included, honest], '
         '"description": "3-4 short plain-text paragraphs; the FIRST sentence contains the main keyword and the scene; no timestamps; '
         'end with 1-3 hashtags on different topics", "tags": [18-25 search tags]}')
    g = gemini_json(p, key)
    titles = [str(t).strip()[:100] for t in g.get("titles", []) if str(t).strip() and not hasbad(t)][:3]
    desc = str(g.get("description", "")).strip()
    tags, tot = [], 0
    for t in g.get("tags", []):
        t = str(t).strip()
        if t and not hasbad(t) and len(t) <= 30 and t.lower() not in [x.lower() for x in tags] and len(tags) < 25 \
                and seo_dogrula.etiket_uzunluk(tags + [t]) <= 490:
            tags.append(t)
    if not titles or len(desc) < 40 or hasbad(desc):
        raise Hata("Gemini yaniti yetersiz")
    full = desc + "\n\nNew cozy loops regularly. Subscribe so you never miss one.\n\nVisuals created with AI-assisted tools."
    return titles, full[:4900], tags


# ------------------------------------------------------------- gorsel analizi, GPU, ayarlar, telegram
def bolgeler(img_path, ef, key):
    """Gemini ile pencere / fincan / gokyuzu konumlarini bulur (efektler dogru yere konsun diye). Anahtar yoksa {}."""
    if not key or not ({"rain", "snow", "steam", "stars"} & set(ef)):
        return {}
    import io
    try:
        from PIL import Image
        im = Image.open(img_path).convert("RGB")
        im.thumbnail((1024, 1024))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        g = gemini_json(
            "Look at this illustration. Return ONLY JSON with normalized coordinates (0..1, origin top-left): "
            '{"window": [x0,y0,x1,y1] or null (the main window glass area, if any), '
            '"outdoors": true or false (true if the whole picture is an outdoor scene), '
            '"steam_sources": [[x,y], ...] (up to 3 points at the rim of cups, mugs, kettles or pots where steam would rise), '
            '"sky": [x0,y0,x1,y1] or null (visible night or day sky area)}', key, image=buf.getvalue())
    except Exception:
        return {}

    def box(v):
        try:
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(t))) for t in v)
            return [x0, y0, x1, y1] if x1 - x0 > 0.05 and y1 - y0 > 0.05 else None
        except Exception:
            return None
    out, drop = {}, []
    win = box(g.get("window"))
    for e in ("rain", "snow"):
        if e in ef:
            if win:
                out[e] = win
            elif not g.get("outdoors"):
                drop.append(e)
    if "stars" in ef and box(g.get("sky")):
        out["stars"] = box(g.get("sky"))
    pts = []
    for p in (g.get("steam_sources") or [])[:3]:
        try:
            x, y = float(p[0]), float(p[1])
            if 0.05 < x < 0.95 and 0.25 < y < 0.98:
                pts.append([x, y])
        except Exception:
            pass
    if pts:
        out["steam"] = pts
    if drop:
        out["_drop"] = drop
    return out


_PIPE = {}
GPU_STIL = ", cozy storybook illustration, warm soft lighting, painterly, highly detailed, wide composition, no text"
GPU_NEG = "text, watermark, logo, people, faces, hands, blurry, low quality, deformed, oversaturated, cartoon character"


def gpu_durumu():
    import importlib.util

    def var(m):
        try:
            return importlib.util.find_spec(m) is not None
        except (ValueError, ImportError):
            return m in sys.modules
    d = {"torch": var("torch"), "diffusers": var("diffusers"), "cuda": False, "vram": 0.0, "ad": ""}
    if d["torch"]:
        try:
            import torch
            d["cuda"] = bool(torch.cuda.is_available())
            if d["cuda"]:
                p = torch.cuda.get_device_properties(0)
                d["vram"], d["ad"] = round(p.total_memory / 1e9, 1), p.name
        except Exception:
            pass
    d["hazir"] = d["torch"] and d["diffusers"] and d["cuda"]
    return d


def gorsel_uret_gpu(prompt, out_path, seed=None):
    """Kendi ekran kartinda ucretsiz gorsel uretir (Stable Diffusion XL). Kurulum: GPU_KUR.bat."""
    try:
        import torch
        from diffusers import StableDiffusionXLPipeline
    except ImportError:
        raise Hata("GPU gorsel uretimi kurulu degil. GPU_KUR.bat dosyasina cift tikla (bir kez).")
    if not torch.cuda.is_available():
        raise Hata("NVIDIA ekran karti (CUDA) bulunamadi.")
    if "pipe" not in _PIPE:
        log("Gorsel modeli yukleniyor (ilk seferde yaklasik 7 GB indirilir, sabret)...")
        pipe = StableDiffusionXLPipeline.from_pretrained("stabilityai/stable-diffusion-xl-base-1.0",
                                                         torch_dtype=torch.float16, variant="fp16", use_safetensors=True)
        if torch.cuda.get_device_properties(0).total_memory / 1e9 < 10:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
        pipe.enable_vae_tiling()
        _PIPE["pipe"] = pipe
    seed = random.randrange(1 << 30) if seed is None else seed
    log("Gorsel uretiliyor (yaklasik 30-60 sn)...")
    img = _PIPE["pipe"](prompt=prompt[:300] + GPU_STIL, negative_prompt=GPU_NEG, width=1344, height=768,
                        num_inference_steps=28, guidance_scale=6.5,
                        generator=torch.Generator("cuda").manual_seed(seed)).images[0]
    from PIL import Image
    img.resize((1920, 1080), Image.LANCZOS).save(out_path)
    return out_path


SURUM = "2026-11-01-z"   # paneldeki ve kayittaki surum: hangi kodun calistigini anlamak icin
AYAR_VARSAYILAN = {"muzik_notu": "", "muzik_atif": "", "muzik_parcalar": "", "zamanla": False, "gunler": "her_gun", "diller": "akilli", "otomatik": False, "otomatik_saat": "09:00", "oto_gorsel_gpu": False,
                   "sure": "otomatik", "github_repo": "", "github_dal": "main"}
SURE_SECENEKLERI = {"15": 15.0, "30": 30.0, "60": 60.0, "120": 120.0, "180": 180.0, "480": 480.0, "600": 600.0}
GUN_PLANLARI = {"her_gun": {0, 1, 2, 3, 4, 5, 6}, "hafta_ici": {0, 1, 2, 3, 4}, "sali_cuma": {1, 4}}
ALL_LANGS = {"de": "German", "no": "Norwegian", "da": "Danish", "sv": "Swedish", "nl": "Dutch", "fi": "Finnish",
             "fr": "French", "ja": "Japanese", "ko": "Korean", "ar": "Arabic", "es": "Spanish", "it": "Italian",
             "he": "Hebrew", "zh-CN": "Simplified Chinese", "zh-TW": "Traditional Chinese", "pt": "Portuguese",
             "ru": "Russian", "tr": "Turkish", "hi": "Hindi", "id": "Indonesian", "vi": "Vietnamese", "th": "Thai",
             "pl": "Polish", "cs": "Czech", "el": "Greek", "hu": "Hungarian", "ro": "Romanian", "uk": "Ukrainian",
             "ms": "Malay", "fil": "Filipino", "is": "Icelandic", "bn": "Bengali", "fa": "Persian", "en-GB": "British English"}
# Diller para kazandiran pazarlara gore SIRALI (2026 RPM kaynaklari: Avustralya/ABD/Kanada/Yeni Zelanda/Ingiltere/Irlanda zaten Ingilizce;
# sonra Isvicre, Norvec, Danimarka, Isvec, Finlandiya, Almanya, Hollanda, Avusturya, Belcika, Fransa, Japonya, Guney Kore, Singapur,
# BAE/Suudi, Ispanya, Italya...). Sonra erisim (cok konusulan) diller.
ENG_KOPYA = ("en-GB",)   # Ingilizce varyantlar: Gemini'ye GITMEZ, metin aynen kopyalanir (token harcamaz)
KAZANC_DILLERI = ["en-GB", "de", "no", "da", "sv", "nl", "fi", "fr", "ja", "ko", "ar", "es", "it", "he", "zh-CN", "zh-TW", "is"]
ERISIM_DILLERI = ["pt", "ru", "tr", "hi", "id", "vi", "th", "pl", "cs", "el", "hu", "ro", "uk", "ms", "fil", "bn", "fa"]
LANG_PRESETS = {"akilli": KAZANC_DILLERI + ERISIM_DILLERI,   # yedek liste; asil liste dil_motor.py'den (para x izleyici skoru)
                "gelir": KAZANC_DILLERI[:12],
                "dengeli": KAZANC_DILLERI + ERISIM_DILLERI,          # varsayilan: 31 dil, kazanc once
                "erisim": ERISIM_DILLERI + KAZANC_DILLERI[:8]}
DIL_TAKMA = {"he": ["iw"], "no": ["nb"], "fil": ["tl"], "zh-CN": ["zh-Hans"], "zh-TW": ["zh-Hant", "zh-HK"]}


def ayar(state, k):
    return (state.get("ayar") or {}).get(k, AYAR_VARSAYILAN[k])


def ayar_yaz(**kw):
    st = load_state()
    st.setdefault("ayar", {}).update({k: v for k, v in kw.items() if k in AYAR_VARSAYILAN})
    save_state(st)
    return st


def aktif_diller(state):
    ad = ayar(state, "diller")
    if ad == "akilli":
        try:
            import dil_motor
            kodlar = dil_motor.akilli_liste(state, ALL_LANGS, 24)
            if len(kodlar) >= 8:
                return {c: ALL_LANGS[c] for c in kodlar}
        except Exception:
            pass
    return {c: ALL_LANGS[c] for c in LANG_PRESETS.get(ad, LANG_PRESETS["dengeli"])}


def telegram_ayar():
    f = ROOT / "telegram.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:
        return {}


def telegram_kaydet(token, chat_id=""):
    (ROOT / "telegram.json").write_text(json.dumps({"token": token.strip(), "chat_id": str(chat_id)}), encoding="utf-8")


def telegram_bagla(token):
    """Botuna telefondan bir mesaj yazdiktan sonra sohbet numarasini bulur ve kaydeder."""
    d = _http(f"https://api.telegram.org/bot{token.strip()}/getUpdates")
    cid = None
    for u in d.get("result", []):
        m = u.get("message") or u.get("channel_post") or {}
        if m.get("chat", {}).get("id"):
            cid = m["chat"]["id"]
    if cid is None:
        raise Hata("Botuna Telegram'dan once bir mesaj yaz (ornek: merhaba), sonra tekrar dene.")
    telegram_kaydet(token, cid)
    return cid


def bildir(msg):
    """Patrona telefondan haber (Telegram). Ayarli degilse sessizce gecer."""
    t = telegram_ayar()
    if not t.get("token") or not t.get("chat_id"):
        return False
    try:
        _http(f"https://api.telegram.org/bot{t['token']}/sendMessage", {"chat_id": t["chat_id"], "text": msg[:3500]}, timeout=20)
        return True
    except Exception:
        return False


# ------------------------------------------------------------- muzik
def make_music(kind, seed, out_wav, T=150, sr=24000):
    """Kendi ambient muzigini uretir (pad akorlari + yumusak canlar + yagmur/catirti). Kusursuz dongu."""
    import numpy as np
    rng = np.random.default_rng(seed)
    N = T * sr
    t = np.arange(N, dtype=np.float64) / sr
    tau = 2 * np.pi

    def midi(m):
        return 440.0 * 2 ** ((m - 69) / 12)

    def per(f):  # tam dongu sayisina yuvarla -> sinyal T sn'de basa kusursuz doner
        return max(1, round(f * T)) / T

    minor = kind != "study" or rng.random() < 0.4
    root = int(rng.choice([45, 47, 48, 50, 52, 53]))
    ch = [[0, 3, 7], [8, 12, 15], [3, 7, 10], [10, 14, 17]] if minor else [[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]]
    k = int(rng.integers(4))
    ch = ch[k:] + ch[:k]
    up = 0 if kind in ("sleep", "cabin") else 12
    S = T / 4.0
    L = np.zeros(N)
    R = np.zeros(N)
    for i, chord in enumerate(ch):
        c = (i + 0.5) * S
        d = np.abs(((t - c + T / 2) % T) - T / 2)
        env = np.where(d < S, 0.5 * (1 + np.cos(np.pi * d / S)), 0.0)
        sl = np.zeros(N)
        sr_ = np.zeros(N)
        for n in chord:
            f = per(midi(root + n + up))
            for v, (df, pan) in enumerate([(0.0, 0.7), (2.0 / T, 0.3), (-2.0 / T, 0.5), (3.0 / T, 0.6)]):
                ph = rng.uniform(0, tau)
                s = (np.sin(tau * (f + df) * t + ph) + 0.3 * np.sin(tau * per(2 * f) * t + ph * 1.3)
                     + 0.1 * np.sin(tau * per(3 * f) * t + ph * 0.7))
                sl += s * pan
                sr_ += s * (1 - pan)
        bass = np.sin(tau * per(midi(root + chord[0] - 12)) * t) * 1.6
        L += env * (sl + bass)
        R += env * (sr_ + bass)
    pad_l, pad_r = L / 12.0, R / 12.0
    # canlar
    tail = 5 * sr
    bl, br = np.zeros(N + tail), np.zeros(N + tail)
    scale = [0, 3, 5, 7, 10] if minor else [0, 2, 4, 7, 9]
    gap = rng.uniform(10, 16) if kind == "sleep" else rng.uniform(5, 9)
    tt = np.arange(tail) / sr
    for _ in range(int(T / gap)):
        st = int(rng.integers(0, N))
        f = midi(root + 24 + int(rng.choice(scale)) + 12 * int(rng.integers(0, 2)))
        tone = (np.sin(tau * f * tt) + 0.3 * np.sin(tau * f * 2.76 * tt) * np.exp(-tt * 2)) \
            * np.exp(-tt * 1.1) * (1 - np.exp(-tt * 60)) * 0.09
        p = rng.uniform(0.2, 0.8)
        bl[st:st + tail] += tone * p
        br[st:st + tail] += tone * (1 - p)
    bl[:tail] += bl[N:]
    br[:tail] += br[N:]
    pad_l += bl[:N]
    pad_r += br[:N]

    # yumusak yanki (dairesel -> dongu bozulmaz)
    def reverb(x, seedoff):
        r2 = np.random.default_rng(seed + seedoff)
        irn = int(2.5 * sr)
        ir = r2.standard_normal(irn) * np.exp(-np.arange(irn) / (0.7 * sr))
        ir /= np.sqrt(np.sum(ir ** 2))
        Fx = np.fft.rfft(x)
        Fi = np.fft.rfft(ir, N)
        return 0.55 * x + 0.45 * np.fft.irfft(Fx * Fi, N)
    pad_l, pad_r = reverb(pad_l, 1), reverb(pad_r, 2)

    def cnoise(beta, lo, hi, s2):
        r3 = np.random.default_rng(seed + s2)
        F = np.fft.rfft(r3.standard_normal(N))
        fr = np.fft.rfftfreq(N, 1.0 / sr)
        fr[0] = 1.0
        F = F / fr ** (beta / 2)
        F[(fr < lo) | (fr > hi)] = 0
        y = np.fft.irfft(F, N)
        return y / np.std(y)
    rain_lvl = {"cabin": 0.55, "study": 0.12, "sleep": 0.10}[kind]
    mod = 1 + 0.12 * np.sin(tau * 3 * t / T + rng.uniform(0, tau))
    rl, rr = cnoise(0.8, 300, 9000, 11) * mod, cnoise(0.8, 300, 9000, 12) * mod
    pad_rms = np.sqrt(np.mean(pad_l ** 2))
    L2 = pad_l + rl * rain_lvl * pad_rms * 0.7
    R2 = pad_r + rr * rain_lvl * pad_rms * 0.7
    if kind == "cabin":  # sicak catirti
        sp = np.zeros(N)
        pos = rng.integers(0, N, int(T * 5))
        sp[pos] = rng.uniform(0.3, 1.0, len(pos)) * rng.choice([-1, 1], len(pos))
        F = np.fft.rfft(sp)
        fr = np.fft.rfftfreq(N, 1.0 / sr)
        F[(fr < 700) | (fr > 6000)] = 0
        cr = np.fft.irfft(F, N)
        cr = cr / (np.std(cr) + 1e-9) * pad_rms * 0.25
        L2 += cr
        R2 += np.roll(cr, 137)
    x = np.stack([L2, R2], axis=1)
    rms = np.sqrt(np.mean(x ** 2))
    x = np.tanh(x * (10 ** (-18 / 20) / rms) / 0.85) * 0.85  # yumusak sinirlayici
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())


AUD_EXT = (".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac")


FS_QUERIES = {"cabin": ["rain on window ambience", "fireplace crackling ambience", "soft rain thunder"],
              "sleep": ["night ambience crickets", "gentle stream night", "calm ambient drone"],
              "study": ["forest ambience birds", "light rain loop", "soft ambient pad"]}


def _tara(d):
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in AUD_EXT) if d.exists() else []


def muzikler(kind=None):
    """Oncelik: muzik/<tur>/ -> muzik/ (genel) -> Freesound'tan inen telifsiz sesler."""
    if kind:
        a = _tara(MUZIK / kind)
        if a:
            return a
    b = _tara(MUZIK)
    if b:
        return b
    return _tara(MUZIK / "_freesound" / kind) if kind else []


def muzik_ozet():
    n = {k: len(_tara(MUZIK / k)) for k in USES}
    return n, len(_tara(MUZIK))


def muzik_durumu(kind):
    n = len(_tara(MUZIK / kind))
    genel = len(_tara(MUZIK))
    if n >= 5:
        return f"✅ Bu fikir için müzik hazır: muzik/{kind} klasöründe {n} parça var, program karıştırıp kullanacak."
    if n or genel:
        return f"✅ Müzik var ({n or genel} parça). İstersen daha iyi uyum için muzik/{kind} klasörüne 5+ parça ekle."
    if _tara(MUZIK / "_freesound" / kind):
        return "🎧 Müzik klasörün boş: daha önce indirilen telifsiz (CC0) Freesound sesleri kullanılacak."
    if freesound_key():
        return "🎧 Müzik klasörü boş: program Freesound'dan telifsiz (CC0) doğa sesleri indirip kullanacak."
    return "🌧️ Müzik şart değil: video, yağmur/ateş gibi doğal sesle yapılır. Müziği YouTube Studio'dan sen ekleyebilirsin."


def freesound_key():
    import os
    k = os.environ.get("FREESOUND_API_KEY", "").strip()
    f = ROOT / "freesound_key.txt"
    if not k and f.exists():
        k = f.read_text(encoding="utf-8").strip()
    return k


def save_freesound_key(k):
    (ROOT / "freesound_key.txt").write_text(k.strip(), encoding="utf-8")


def freesound_indir(kind, key, adet=4):
    """Freesound'dan lisansi CC0 (atif gerektirmeyen, ticari kullanima acik) uzun doga seslerini indirir."""
    import urllib.parse
    import urllib.request
    hedef = MUZIK / "_freesound" / kind
    hedef.mkdir(parents=True, exist_ok=True)
    bulunan = []
    for qy in FS_QUERIES[kind]:
        params = urllib.parse.urlencode({
            "query": qy, "token": key, "page_size": 10, "fields": "id,name,duration,license,previews",
            "filter": 'license:"Creative Commons 0" duration:[60 TO 900]'})
        try:
            d = _http("https://freesound.org/apiv2/search/text/?" + params)
        except Exception as e:
            raise Hata("Freesound'a ulasilamadi veya anahtar gecersiz: " + str(e)[:150])
        for r in d.get("results", []):
            u = (r.get("previews") or {}).get("preview-hq-mp3")
            lic = str(r.get("license", "")).lower()
            if u and ("zero" in lic or "publicdomain" in lic or "creative commons 0" in lic):
                bulunan.append((r["id"], u))
    bulunan = list(dict(bulunan).items())  # ayni ses tekrar gelmesin
    random.shuffle(bulunan)
    n = 0
    for sid, u in bulunan:
        if n >= adet:
            break
        f = hedef / f"{sid}.mp3"
        if f.exists():
            n += 1
            continue
        try:
            with urllib.request.urlopen(u, timeout=120) as r:
                f.write_bytes(r.read())
            n += 1
        except Exception:
            continue
    if n == 0:
        raise Hata("Freesound'dan uygun ses bulunamadi.")
    log(f"Freesound'dan {n} telifsiz (CC0) ses indirildi.")
    return n


def build_audio(tracks, target, out):
    """muzik/ klasorundeki parcalari karistirip 4 sn'lik gecislerle hedef sureye kadar siralar, sesi dengeler."""
    d = 4.0
    durs = {}
    for t in tracks:
        try:
            durs[t] = sure(t)
        except Exception:
            pass
    tracks = [t for t in tracks if durs.get(t, 0) > 2 * d + 1]
    if not tracks:
        raise Hata("muzik klasorundeki dosyalar okunamadi.")
    seq, total = [], 0.0
    while total < target + 10:
        pool = tracks[:]
        random.shuffle(pool)
        if seq and len(pool) > 1 and pool[0] == seq[-1]:
            pool.append(pool.pop(0))
        for t in pool:
            seq.append(t)
            total += durs[t] - d
            if total >= target + 10:
                break
    cmd = [FF, "-y"]
    for t in seq:
        cmd += ["-i", str(t)]
    fg = [f"[{j}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[b{j}]" for j in range(len(seq))]
    prev = "[b0]"
    for j in range(1, len(seq)):
        fg.append(f"{prev}[b{j}]acrossfade=d={d}:c1=tri:c2=tri[a{j}]")
        prev = f"[a{j}]"
    fg.append(f"{prev}loudnorm=I=-18:TP=-2:LRA=11[aout]")
    cmd += ["-filter_complex", ";".join(fg), "-map", "[aout]", "-t", f"{target + 2:.1f}",
            "-c:a", "aac", "-b:a", "256k", str(out)]
    run(cmd)


# ------------------------------------------------------------- video
def arsivle_klipler(files, slug):
    """Kullanilan klipleri klipler/_kullanilan klasorune tasir ki sonraki video eski kliplerle karismasin."""
    for f in files:
        base = GOR if f.suffix.lower() in IMG_EXT else KLIP
        hedef = base / "_kullanilan" / slug
        hedef.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(f), str(hedef / f.name))
        except Exception:
            pass


def build_master(files, durs, target, tmp, out):
    """Klipleri 1 sn'lik gecislerle (crossfade) baglar; son kare ilk kareye gecer -> kusursuz dongu."""
    d = max(0.3, min(1.0, min(durs) / 3))
    order = list(range(len(files)))
    seq, total = [], 0.0
    while total < target:
        pool = order[:]
        random.shuffle(pool)
        if seq and len(pool) > 1 and pool[0] == seq[-1]:
            pool.append(pool.pop(0))
        for i in pool:
            seq.append(i)
            total += durs[i] - d
            if total >= target:
                break
    if len(seq) < 2:
        seq.append(seq[0])
    seq.append(seq[0])
    cmd = [FF, "-y"]
    for i in seq:
        cmd += ["-i", str(files[i])]
    fg, cum, prev = [], durs[seq[0]], "[v0]"
    for j, i in enumerate(seq):
        fg.append(f"[{j}:v]trim=duration={durs[i]:.3f},setpts=PTS-STARTPTS,"
                  "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,"
                  f"format=yuv420p,setsar=1[v{j}]")
    for j in range(1, len(seq)):
        off = cum - d
        fg.append(f"{prev}[v{j}]xfade=transition=fade:duration={d:.3f}:offset={off:.3f}[x{j}]")
        cum += durs[seq[j]] - d
        prev = f"[x{j}]"
    t1 = cum - durs[seq[-1]]
    fg.append(f"{prev}trim=start={d:.3f}:end={t1 + d:.3f},setpts=PTS-STARTPTS[vout]")
    cmd += ["-filter_complex", ";".join(fg), "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", str(out)]
    run(cmd)
    return t1


def analyze(files):
    """Klipleri renk/parlaklik olarak inceler: karanlik -> uyku, sicak tonlar -> kabin, diger -> ders."""
    vals = []
    for f in files[:8]:
        if f.suffix.lower() in IMG_EXT:
            try:
                from PIL import Image
                im = Image.open(f).convert("RGB").resize((1, 1), Image.BILINEAR)
                vals.append(tuple(im.getpixel((0, 0))))
            except Exception:
                pass
            continue
        try:
            r = subprocess.run([FF, "-v", "error", "-ss", f"{min(1.5, sure(f, True) / 2):.2f}", "-i", str(f),
                                "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                               capture_output=True, creationflags=NOWIN)
            if len(r.stdout) >= 3:
                vals.append(tuple(r.stdout[:3]))
        except Exception:
            pass
    if not vals:
        return None
    R, G, B = (sum(v[i] for v in vals) / len(vals) for i in range(3))
    if 0.2126 * R + 0.7152 * G + 0.0722 * B < 85:
        return "sleep"
    if R > G * 1.08 and R > B * 1.25:
        return "cabin"
    return "study"


def pick_plan(state, kind_choice, theme_choice, files=None):
    n = state.get("n", 0)
    a = state.get("analiz", {})
    best = _en_iyi(a.get("tur")) if a.get("n", 0) >= 6 else None
    if kind_choice in USES:
        kind = kind_choice
    elif best and random.random() < 0.6:
        kind = best  # kanalda en iyi giden tur
    else:
        kind = (analyze(files) if files else None) or ["cabin", "sleep", "study"][n % 3]
    used = state.setdefault("used", [])
    theme = theme_choice.strip()
    if not theme:
        pool = [x for x in THEMES[kind] if x not in used] or THEMES[kind]
        theme = pool[0]
    return kind, theme


HAREKET_PARCA = {
    "fire": "The fire in the fireplace flickers naturally: flames dance and sway, a few embers float upward",
    "rain": "Rain streams down the window glass, drops slide slowly",
    "steam": "Gentle steam rises from the mug and curls away",
    "fireflies": "Fireflies glow softly and drift slowly",
    "stars": "Stars twinkle very softly",
    "snow": "Snow falls gently and steadily",
    "mist": "Thin mist drifts slowly through the scene",
    "dust": "Tiny dust motes float slowly in the warm light",
}


def hareket_istemi(kind, scene="", efektler=None):
    """Yapay zeka image-to-video aracina yapistirilacak Ingilizce istem (gorsel referans olarak verilir)."""
    ef = [e for e in (efektler or fx.pick_effects(kind, "", scene)) if e in HAREKET_PARCA]
    parca = ". ".join(HAREKET_PARCA[e] for e in ef) or "Subtle natural ambient motion"
    return (f"Animate this exact image as a calm, seamless ambient loop. Static camera: no zoom, no pan, no cuts. {parca}. "
            "Lantern and candle light flicker softly. Everything else stays perfectly still and the illustration style stays "
            "exactly the same. No people, no text, no new objects. 8 seconds, slow and cozy.")


# ------------------------------------------------------------- hazir video / klip analizi, SEO paketi
def kontak_sayfa(jpegler, genislik=480):
    """Birkac kareyi tek bir JPEG'de birlestirir (Gemini'ye tek gorsel olarak verilir)."""
    from io import BytesIO
    from PIL import Image
    ims = []
    for j in jpegler[:6]:
        try:
            ims.append(Image.open(BytesIO(j)).convert("RGB"))
        except Exception:
            pass
    if not ims:
        return None
    h = int(genislik * 9 / 16)
    cols = 3 if len(ims) > 2 else len(ims)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * genislik, rows * h), (0, 0, 0))
    for i, im in enumerate(ims):
        sheet.paste(im.resize((genislik, h)), ((i % cols) * genislik, (i // cols) * h))
    out = BytesIO()
    sheet.save(out, "JPEG", quality=82)
    return out.getvalue()


def video_tani(jpeg, key, ipucu=""):
    """Karelere bakip videonun GERCEK konusunu bulur. Donus: {'theme','kind','scene'}. Hata olursa Hata firlatir."""
    p = ("These frames come from one cozy ambient loop video (contact sheet, frames in time order). Look at what is REALLY "
         "visible and moving. Return ONLY JSON: {\"theme\": \"short English Title Case theme of 2-4 words, e.g. Rainy Cabin "
         "Fireplace\", \"kind\": \"cabin or sleep or study (cabin = indoor cozy with rain/fireplace/snow, sleep = night, stars, "
         "forest, water, calm, study = desk, library, daylight, workspace)\", \"scene\": \"one sentence on what is visible and "
         "what moves\"}. No brand or character names." + (f" Hint from the creator: {ipucu}." if ipucu else ""))
    g = gemini_json(p, key, image=jpeg)
    theme = re.sub(r"\s+", " ", str(g.get("theme", ""))).strip()[:50]
    kind = str(g.get("kind", "")).strip().lower()
    if len(theme) < 3 or hasbad(theme):
        raise Hata("Yapay zeka videonun konusunu anlayamadi.")
    return {"theme": theme, "kind": kind if kind in USES else tur_tahmin(theme), "scene": str(g.get("scene", ""))[:300]}


def _paket_duzelt(titles, desc, tags, anahtar, kind, kisa=False):
    """Yeni/hazir video metnini kalite kapisindan gecirir: Baslik Bicimi, <=70, hashtag, anahtar kelime, temiz etiket."""
    n = {"title": titles[0], "description": desc, "tags": list(tags)}
    kalite_duzelt(n, anahtar, kind, kisa=kisa)
    diger = [_basligi_sigdir(seo.baslik_duzelt(t)) for t in titles[1:]]
    return [n["title"]] + diger, n["description"], n["tags"]


def paket_olustur(theme, kind, minutes, scene, key, state, ceviri=True):
    """Baslik secenekleri, aciklama, etiketler, cok dilli ceviri. Anahtar yoksa/hata olursa akilli sablon. Donus: dict.
    Gemini yolunda metin KOD SEVIYESINDE dogrulanir (seo_dogrula); 3 denemede gecmezse hata verir, hicbir sey yazilmaz."""
    titles, desc, tags, big = metadata(theme, kind, minutes, scene)
    kaynak = "sablon"
    sure_sn = int(round(minutes * 60))
    mevcut = list(state.get("kanal_basliklar") or [])
    if key:
        banka = kelime_bankasi(anahtar_istihbarat(key, state))
        geri, son_hata = None, []
        for deneme in (1, 2, 3):
            try:
                t2, d2, g2 = gemini_meta(theme, kind, minutes, scene, key, banka, geri=geri)
            except Exception as e:
                log("! Yapay zeka metni yazamadi, akilli sablon kullanildi:", str(e)[:120])
                break
            try:
                t3, d3, g3, _rap = seo.iyilestir(t2, d2, g2, theme, seo_dogrula.sure_etiketi(sure_sn), BANRE)
            except Exception:
                t3, d3, g3 = t2, d2, g2
            t3, d3, g3 = _paket_duzelt(t3, d3, g3, theme.lower(), kind, kisa=sure_sn < 60)
            gecen = [t for t in t3 if not seo_dogrula.dogrula(t, d3, g3, sure_sn, mevcut, GENEL_ETIKET)["hatalar"]]
            if gecen:
                titles, desc, tags, kaynak = gecen + [t for t in t3 if t not in gecen], d3, g3, "gemini"
                break
            son_hata = seo_dogrula.dogrula(t3[0], d3, g3, sure_sn, mevcut, GENEL_ETIKET)["hatalar"]
            geri = "; ".join(son_hata)
            log(f"  ! Doğrulama {deneme}/3 geçilemedi: {geri[:180]}")
        else:
            _dogrulama_raporu({"id": "yeni_paket", "old": {"title": theme}}, son_hata, t3[0] if t3 else "")
            raise Hata("Gemini 3 denemede kurallara uyan başlık/etiket/hashtag yazamadı; HİÇBİR ŞEY YAZILMADI: " + "; ".join(son_hata)[:300])
    if kaynak == "sablon":
        try:
            titles, desc, tags, rap = seo.iyilestir(titles, desc, tags, theme, dur_label(minutes), BANRE)
        except Exception:
            pass
        titles, desc, tags = _paket_duzelt(titles, desc, tags, theme.lower(), kind, kisa=sure_sn < 60)
    loc = {}
    if key and ceviri:
        try:
            loc = ceviri_toplu([{"id": "v", "title": titles[0], "description": desc}], key, aktif_diller(state)).get("v", {})
        except Exception as e:
            log("! Ceviri yapilamadi, sadece Ingilizce:", str(e)[:100])
    return {"titles": titles, "description": desc, "tags": tags, "localizations": loc, "kaynak": kaynak, "big": big,
            "baslik_puan": seo.baslik_puan(titles[0], theme, BANRE)[0], "aciklama_puan": seo.aciklama_puan(desc, theme)[0]}


def _slug(x):
    return re.sub(r"[^a-z0-9]+", "_", x.lower()).strip("_")[:60] or "video"


def hazir_video_paketi(state, key, ad, sure_dk, jpegler, tema_ipucu=""):
    """Kullanicinin KENDI hazir videosu icin: yapay zeka karelere bakip konuyu bulur, tum metin/SEO/kucuk resim hazirlanir.
    Video dosyasi kopyalanmaz; kullanici onu Studio'ya yukleyince program ayarlari uygular. Donus: (klasor, meta, paket)"""
    stem = Path(ad).stem
    kontak = kontak_sayfa(jpegler) if jpegler else None
    tani = None
    if key and kontak:
        try:
            tani = video_tani(kontak, key, tema_ipucu)
        except Exception as e:
            log("! Yapay zeka kareleri analiz edemedi:", str(e)[:120])
    if tani:
        theme, kind, scene = tani["theme"], tani["kind"], tani["scene"]
    else:
        ip = re.sub(r"\s+", " ", tema_ipucu or "").strip()
        theme = _bas_harf(_kelimeler(ip)[:5]) if ip else eski_tema(stem)
        if not theme or hasbad(theme):
            raise Hata("Videonun konusunu anlayamadim. 'Konu' kutusuna kisaca yaz (ornek: rainy cabin fireplace), "
                       "ya da Yapay Zeka anahtarini ekle ki karelere bakip kendisi bulsun.")
        kind, scene = tur_tahmin(theme + " " + stem), ""
    minutes = max(1.0, float(sure_dk or 60))
    pk = paket_olustur(theme, kind, minutes, scene, key, state)
    slug = _slug(stem)
    dest = CIKTI / slug
    dest.mkdir(parents=True, exist_ok=True)
    if jpegler:
        fr = dest / "kare.jpg"
        fr.write_bytes(jpegler[len(jpegler) // 2])
        try:
            thumbnail(fr, pk["big"], theme.upper(), dest / "kucuk_resim.jpg")
        except Exception as e:
            log("! Kucuk resim yapilamadi:", str(e)[:100])
    meta = {"slug": slug, "kind": kind, "title": pk["titles"][0], "titles": pk["titles"], "description": pk["description"],
            "tags": pk["tags"], "video": ad, "localizations": pk["localizations"], "done": False, "hazir_video": True,
            "theme": theme, "minutes": minutes}
    (dest / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    (dest / "yukle_bilgileri.txt").write_text(
        "BASLIK:\n" + "\n".join(pk["titles"]) + f"\n\nACIKLAMA:\n{pk['description']}\n\nETIKETLER:\n{', '.join(pk['tags'])}\n", encoding="utf-8")
    return dest, meta, pk


def klip_kareleri(path, adet=6):
    """Bir klipten esit aralikli kareler (JPEG bayt dizileri). ffmpeg gerekir."""
    d = sure(path, True)
    out = []
    for i in range(adet):
        t = d * (0.08 + 0.84 * i / max(1, adet - 1))
        tmpf = Path(tempfile.mkdtemp()) / "k.jpg"
        try:
            run([FF, "-y", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "4", str(tmpf)])
            out.append(tmpf.read_bytes())
        except Exception:
            pass
    return out


def klip_analiz(path, key):
    """Klibe bakip tema/tur/sahne bulur. Anahtar yoksa dosya adindan. Donus: dict + 'kareler'."""
    kareler = []
    try:
        kareler = klip_kareleri(path)
    except Exception:
        pass
    tani = None
    if key and kareler:
        try:
            tani = video_tani(kontak_sayfa(kareler), key)
        except Exception as e:
            log("! Klip yapay zekayla analiz edilemedi:", str(e)[:100])
    if not tani:
        theme = eski_tema(Path(path).stem) or "Cozy Ambience"
        tani = {"theme": theme, "kind": tur_tahmin(theme), "scene": ""}
    tani["kareler"] = kareler
    return tani


def muzik_onerisi(kind, theme=""):
    """Muzik secimi: YouTube Ses Kitapligi icin filtre ve arama kelimeleri (Turkce)."""
    filt, words = MUSIC_TR.get(kind, MUSIC_TR["cabin"])
    return {"tur": filt, "ara": words + (f", {theme.lower()}" if theme else ""), "tempo": "yavas (60-80 BPM), vokalsiz, 2 dakikadan uzun",
            "yer": "YouTube Studio > Ses kitaplığı > Ücretsiz müzik > Atıf gerekmiyor",
            "not": "Müziği Studio'da videoya sen eklersin; ya da muzik/ klasörüne indirirsen program doğal sesle karıştırır."}


def yeni_video(kind_choice="auto", theme_choice="", minutes=60.0, klip_limit=None):
    if not FF or not FP:
        raise Hata("ffmpeg bulunamadi. Kurulum rehberindeki ffmpeg adimini yap.")
    files, imgs = clips(), gorseller()
    if klip_limit:
        files = files[:klip_limit]
    if not files and not imgs:
        raise Hata("'gorseller' klasorune bir gorsel koy (veya 'klipler' klasorune kisa video).")
    state = load_state()
    idea = load_idea()
    if idea and not theme_choice.strip():
        theme_choice = idea["theme"]
        if kind_choice not in USES:
            kind_choice = idea["kind"]
    scene = idea["scene"] if idea else ""
    kind, theme = pick_plan(state, kind_choice, theme_choice, imgs + files)
    if hasbad(theme):
        raise Hata("Disney/Pixar gibi marka veya karakter adi kullanma.")
    slug = re.sub(r"[^a-z0-9]+", "_", theme.lower()).strip("_") + f"_{int(minutes)}dk"
    dest = CIKTI / slug
    dest.mkdir(parents=True, exist_ok=True)
    tmp, hedef = Path(tempfile.mkdtemp()), minutes * 60
    try:
        log(f"Video planlandi: {theme} ({kind}, {minutes:g} dk) | surum {SURUM}")
        loops = []
        if files and imgs:
            log(f"Klipler klasorunde {len(files)} video var: yapay zeka kliplerin kullaniliyor, gorselden efektli dongu YAPILMADI.")
            imgs = []
        if imgs:
            ef = (idea or {}).get("effects") or fx.pick_effects(kind, theme, scene)
            for n, im in enumerate(imgs):
                reg = bolgeler(im, ef, gemini_key())
                ef_im = [e for e in ef if e not in reg.pop("_drop", [])]
                log(f"Gorsel hareketlendiriliyor ({', '.join(ef_im)}): {im.name} (yaklasik 1 dk)...")
                out_loop = tmp / f"loop{n}.mp4"
                _son = [-1]

                def _ilerleme(p, _son=_son):
                    yuzde = int(p * 100) // 20 * 20
                    if yuzde != _son[0]:
                        _son[0] = yuzde
                        log(f"   hareket olusturuluyor: %{yuzde}")
                fx.render_loop(im, ef_im, out_loop, seconds=20, regions=reg, seed=n + len(state.get("used", [])), ffmpeg=FF, progress=_ilerleme)
                loops.append(out_loop)
        allf = loops + files
        durs = [sure(f, video=True) for f in allf]
        if len(allf) == 1 and loops:
            master, mlen = allf[0], durs[0]  # tek gorsel: zaten kusursuz dongu
        else:
            log("Sahneler gecislerle birlestiriliyor...")
            master = tmp / "master.mp4"
            mlen = build_master(allf, durs, min(150, max(60, hedef / 4)), tmp, master)
        ses = muzikler(kind)
        if not ses and freesound_key():
            try:
                freesound_indir(kind, freesound_key())
                ses = muzikler(kind)
            except Hata as e:
                log("! Freesound kullanilamadi:", str(e)[:150])
        audio, wav, dogal_ok = None, tmp / "dogal.wav", False
        try:
            ef_ses = (idea or {}).get("effects") or fx.pick_effects(kind, theme, scene)
            log("Dogal ses uretiliyor (yagmur, ates cirtirtisi vb.), yaklasik 30 sn...")
            kat = dogal_ses.uret(ef_ses, kind, wav, saniye=90, seed=random.randrange(1 << 30))
            log("Dogal ses hazir: " + ", ".join(kat))
            dogal_ok = True
        except Exception as e:
            log("! Dogal ses uretilemedi, yedek ses kullanilacak:", str(e)[:120])
        if ses:
            log(f"Muzik: {len(ses)} parcalik kutuphanenden karisik liste hazirlaniyor (1-3 dk)...")
            audio = tmp / "muzik.m4a"
            build_audio(ses, hedef, audio)
        elif dogal_ok:
            log("Muzik koymadin: videoda sadece dogal ses var. Muzigi YouTube Studio > Ses Kitapligi'ndan ekleyebilirsin.")
        if audio and dogal_ok:
            ses_in = ["-i", str(audio), "-stream_loop", "-1", "-i", str(wav)]
        elif audio:
            ses_in = ["-i", str(audio)]
        elif dogal_ok:
            ses_in = ["-stream_loop", "-1", "-i", str(wav)]
        else:
            wav = tmp / "muzik.wav"
            try:
                make_music(kind, random.randrange(1 << 30), wav)
                ses_in = ["-stream_loop", "-1", "-i", str(wav)]
            except ImportError:
                ses_in = ["-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.5:sample_rate=44100"]
                log("(numpy yok, basit ses kullanildi)")
        fade = f"afade=t=in:d=5,afade=t=out:st={max(hedef - 8, 0):.2f}:d=8"
        if audio and dogal_ok:
            ses_args = ["-filter_complex", f"[1:a]volume=0.55[m];[2:a]volume=1.0[n];[m][n]amix=inputs=2:duration=first:normalize=0,{fade}[a]",
                        "-map", "0:v", "-map", "[a]"]
        else:
            ses_args = ["-map", "0:v", "-map", "1:a", "-af", fade]
        n_rep = int(hedef // mlen) + 2
        liste = [master.name] * n_rep
        if olaylar.klipler(ROOT / "olaylar"):
            try:
                log("Surpriz olay klipleri donguye yerlestiriliyor...")
                liste, n_olay = olaylar.ekle(master, mlen, hedef, ROOT / "olaylar", tmp, FF, FP, log=log)
                log(f"{n_olay} surpriz olay eklendi.")
            except Exception as e:
                liste = [master.name] * n_rep
                log("! Olaylar eklenemedi, olaysiz devam:", str(e)[:150])
        (tmp / "l.txt").write_text("".join(f"file '{x}'\n" for x in liste), encoding="utf-8")
        log("Uzun video olusturuluyor...")
        video = dest / f"{slug}.mp4"
        run([FF, "-y", "-f", "concat", "-safe", "0", "-i", "l.txt", *ses_in, "-t", f"{hedef:.2f}",
             *ses_args, "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", str(video)], cwd=tmp)
        fr = tmp / "f.jpg"
        run([FF, "-y", "-ss", f"{min(2.0, mlen / 2):.2f}", "-i", str(master), "-frames:v", "1", "-q:v", "2", str(fr)])
        titles, desc, tags, big = metadata(theme, kind, minutes, scene)
        gk = gemini_key()
        if gk:
            try:
                titles, desc, tags = gemini_meta(theme, kind, minutes, scene, gk, kelime_bankasi(anahtar_istihbarat(gk, state)))
                log("Baslik, aciklama ve etiketler Gemini ile yazildi.")
            except Exception as e:
                log("! Gemini metni yazamadi, hazir sablon kullanildi:", str(e)[:120])
        try:
            titles, desc, tags, rap = seo.iyilestir(titles, desc, tags, theme, dur_label(minutes), BANRE)
            titles, desc, tags = _paket_duzelt(titles, desc, tags, theme.lower(), kind)
            log(f"SEO: baslik {rap['baslik_puan']}/100, aciklama {rap['aciklama_puan']}/100, "
                f"{len(tags)} etiket, {rap['oneri_sayisi']} YouTube onerisi")
        except Exception as e:
            log("! SEO adimi atlandi:", str(e)[:100])
        thumbnail(fr, big, theme.upper(), dest / "kucuk_resim.jpg")
        try:
            (dest / "olay_istemleri.txt").write_text(olaylar.istemler(theme, kind, scene, gk, gemini_json), encoding="utf-8")
            (dest / "ai_hareket_istemi.txt").write_text(hareket_istemi(kind, scene, (idea or {}).get("effects")), encoding="utf-8")
        except Exception:
            pass
        loc = {}
        if gk:
            try:
                loc = ceviri_toplu([{"id": "v", "title": titles[0], "description": desc}], gk, aktif_diller(state)).get("v", {})
                log(f"Baslik ve aciklama {len(loc)} dile cevrildi.")
            except Exception as e:
                log("! Ceviri yapilamadi, sadece Ingilizce:", str(e)[:100])
        # ses kontrolu
        try:
            e = run([FF, "-hide_banner", "-t", "40", "-ss", "10", "-i", str(video), "-vn", "-af", "volumedetect",
                     "-f", "null", "-"], err=True)
            mv = re.search(r"mean_volume: (-?[\d.]+) dB", e)
            log(f"Ses seviyesi: {mv.group(1)} dB (duyulur seviyede)" if mv and float(mv.group(1)) > -45
                else "UYARI: ses cok dusuk gorunuyor.")
        except Hata:
            pass
        meta = {"slug": slug, "kind": kind, "title": titles[0], "titles": titles, "description": desc,
                "tags": tags, "video": video.name, "localizations": loc, "done": False}
        (dest / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        (dest / "yukle_bilgileri.txt").write_text(
            "BASLIK:\n" + "\n".join(titles) + f"\n\nACIKLAMA:\n{desc}\n\nETIKETLER:\n{', '.join(tags)}\n",
            encoding="utf-8")
        state["n"] = state.get("n", 0) + 1
        state.setdefault("kinds", {})[kind] = state.get("kinds", {}).get(kind, 0) + 1
        if idea:
            idea["used"] = True
            IDEA.write_text(json.dumps(idea, indent=1, ensure_ascii=False), encoding="utf-8")
        state.setdefault("used", []).append(theme)
        save_state(state)
        log(f"Video hazir: {video}")
        return dest, meta
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------- YouTube
def secret_var():
    """Program klasorunde ya da Indirilenler'de client_secret dosyasi var mi (kopyalamadan)."""
    dl = Path.home() / "Downloads"
    return bool(list(ROOT.glob("client_secret*.json*")) or list(ROOT.glob("*.apps.googleusercontent.com.json*"))
                or (dl.exists() and list(dl.glob("client_secret*.json*"))))


def secret_tur():
    """'masaustu' | 'web' | 'bilinmiyor' | None (dosya yok). Programa 'Masaustu uygulamasi' turu gerekir."""
    cs = find_secret()
    if not cs:
        return None
    try:
        d = json.loads(cs.read_text(encoding="utf-8"))
    except Exception:
        return "bilinmiyor"
    return "masaustu" if "installed" in d else ("web" if "web" in d else "bilinmiyor")


def find_secret():
    cands = list(ROOT.glob("client_secret*.json*")) + list(ROOT.glob("*.apps.googleusercontent.com.json*"))
    dl = Path.home() / "Downloads"
    if not cands and dl.exists():
        cands = list(dl.glob("client_secret*.json*"))
    if not cands:
        return None
    best = max(cands, key=lambda p: p.stat().st_mtime)
    target = ROOT / "client_secret.json"
    if best != target:
        shutil.copy(best, target)
        log(f"Google dosyasi bulundu ve duzenlendi: {best.name}")
    return target


def youtube(interaktif=False):
    """YouTube API istemcisi. interaktif=False iken ASLA tarayicida giris penceresi acmaz (is sirasi kilitlenmesin);
    token yoksa/gecersizse None doner. Giris penceresi sadece 'Google'a bagla' islemi (interaktif=True) icin acilir."""
    cs = find_secret()
    if not cs:
        return None
    try:
        from googleapiclient.discovery import build
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "google-api-python-client",
                        "google-auth-oauthlib"], creationflags=NOWIN)
        from googleapiclient.discovery import build
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    tok = ROOT / "token.json"
    creds = Credentials.from_authorized_user_file(str(tok), SC) if tok.exists() else None
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None
    if not creds or not creds.valid:
        try:   # gecersiz/suresi dolmus token: panel "bagli" sanmasin
            tok.unlink()
        except OSError:
            pass
        if not interaktif:
            return None
        log("Tarayicida Google girisi acildi: hesabini sec ve izin ver (en cok 5 dakika beklerim)...")
        flow = InstalledAppFlow.from_client_secrets_file(str(cs), SC)
        try:
            creds = flow.run_local_server(port=0, timeout_seconds=300)
        except TypeError:   # eski surum zaman asimi parametresini bilmez
            creds = flow.run_local_server(port=0)
        if creds is None:
            raise Hata("Google girisi 5 dakikada tamamlanmadi. Tekrar 'Google'a bagla'ya bas ve acilan sayfada hesabini sec.")
    tok.write_text(creds.to_json(), encoding="utf-8")
    try:   # ag takilirsa sonsuza dek beklemesin
        import google_auth_httplib2
        import httplib2
        return build("youtube", "v3", http=google_auth_httplib2.AuthorizedHttp(creds, http=httplib2.Http(timeout=90)))
    except Exception:
        return build("youtube", "v3", credentials=creds)


def proje_no():
    try:
        d = json.loads((ROOT / "client_secret.json").read_text(encoding="utf-8"))
        return (d.get("installed") or d.get("web"))["client_id"].split("-")[0]
    except Exception:
        return ""


def anlasilir(e):
    s = str(e)
    if "accessNotConfigured" in s or "has not been used" in s or "SERVICE_DISABLED" in s or "is disabled" in s:
        no = proje_no()
        link = ("https://console.cloud.google.com/apis/library/youtube.googleapis.com" + (f"?project={no}" if no else ""))
        return ("YouTube Data API v3 bu Google projesinde KAPALI. Su adresi ac, ust kosede 'enchanted' projesinin "
                f"secili oldugunu kontrol et ve 'Etkinlestir'e bas, 2-3 dakika bekleyip programi tekrar baslat:\n{link}")
    if "quotaExceeded" in s:
        KOTA["dolu"] = time.time()
        return "Google'in gunluk ucretsiz limiti doldu (YouTube). Turkiye saatiyle yarin sabah ~10-11'den sonra tekrar dene; hicbir sey bozulmadi."
    if "insufficientPermissions" in s or "forbidden" in s.lower():
        return "Google izni yetersiz. token.json dosyasini sil, programi tekrar baslat ve girisi tekrar yap."
    return s[:300]


def kontrol(yt):
    """Video yapmadan once Google baglantisinin gercekten calistigini dogrular."""
    try:
        return yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    except IndexError:
        raise Hata("Bu Google hesabinda YouTube kanali bulunamadi. Kanalin bagli oldugu hesapla giris yap "
                   "(token.json'u sil, tekrar dene).")
    except Exception as e:
        raise Hata(anlasilir(e))


def kanal_ayarla(yt, state):
    if state.get("kanal_ok"):
        return
    log("Kanal ayarlari uygulaniyor (bir kez)...")
    state.setdefault("playlists", {})
    if not state.get("branding_ok"):
        try:
            ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
            b = ch["brandingSettings"]
            b.setdefault("channel", {}).update({"description": CH_DESC, "keywords": CH_KEYS, "defaultLanguage": "en"})
            yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": b}).execute()
            log("  Kanal aciklamasi ve anahtar kelimeler guncellendi (Disney/Pixar silindi).")
        except Exception as e:
            log("  ! Kanal aciklamasi elle yapilmali:", str(e)[:150])
        state["branding_ok"] = True
    for k, t in PLAYLISTS.items():
        if k in state["playlists"]:
            continue
        try:
            r = yt.playlists().insert(part="snippet,status", body={
                "snippet": {"title": t, "description": t, "defaultLanguage": "en"},
                "status": {"privacyStatus": "public"}}).execute()
            state["playlists"][k] = r["id"]
            log("  Oynatma listesi acildi:", t)
        except Exception as e:
            log("  ! Oynatma listesi acilamadi:", t, str(e)[:120])
        save_state(state)
    state["kanal_ok"] = True
    save_state(state)


HOUR_CAND = [22, 17, 0, 8, 14]  # UTC: ABD dogu aksami, Avrupa aksami, ABD bati aksami, Avustralya aksami, ABD sabahi (izleyici zirvesinden 1-3 saat once)
LANGS = {"es": "Spanish", "pt": "Portuguese", "de": "German", "fr": "French", "it": "Italian",
         "ja": "Japanese", "ko": "Korean", "ru": "Russian", "id": "Indonesian", "tr": "Turkish"}


def _saat_kova(h):
    return min(HOUR_CAND, key=lambda c: min((h - c) % 24, (c - h) % 24))


def sure_kovasi(m):
    return 30 if m < 45 else (60 if m < 90 else 120)


def _en_iyi(grup, min_n=2):
    ok = {k: v["vpd"] for k, v in (grup or {}).items() if v.get("n", 0) >= min_n}
    return max(ok, key=ok.get) if ok else None


def kanal_istatistik(yt, state, vids=None):
    """Mevcut videolarin gunluk izlenmesini tur / sure / yayin saatine gore gruplar ve kaydeder."""
    vids = vids if vids is not None else kanal_videolari(yt)
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    for v in vids:
        sn = v["snippet"]
        try:
            pub = dt.datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
        except Exception:
            continue
        age = (now - pub).total_seconds() / 86400
        if age < 3:
            continue
        views = int(v.get("statistics", {}).get("viewCount", 0))
        rows.append((tur_tahmin(sn.get("title", "") + " " + " ".join(sn.get("tags", []))),
                     sure_kovasi(iso_dakika(v.get("contentDetails", {}).get("duration"))),
                     _saat_kova(pub.hour), views / age))

    def grp(i):
        d = {}
        for r in rows:
            d.setdefault(r[i], []).append(r[3])
        return {k: {"vpd": round(sum(x) / len(x), 3), "n": len(x)} for k, x in d.items()}
    a = {"n": len(rows), "tur": grp(0), "sure": grp(1), "saat": grp(2),
         "vpd": round(sum(r[3] for r in rows) / len(rows), 3) if rows else 0}
    state["analiz"] = a
    state["analiz_ozet"] = analiz_ozeti(a, ingilizce=True)
    state["top_titles"] = [x["snippet"]["title"] for x in sorted(
        vids, key=lambda x: -int(x.get("statistics", {}).get("viewCount", 0)))[:5]
        if int(x.get("statistics", {}).get("viewCount", 0)) > 0]
    save_state(state)
    return a


def analiz_ozeti(a, ingilizce=False):
    if not a or not a.get("n"):
        return "Henüz yeterli istatistik yok (en az 3 günlük videolar gerekir)." if not ingilizce else ""
    f = lambda g: ", ".join(f"{k}: {v['vpd']}/gün (n={v['n']})" for k, v in sorted(g.items(), key=lambda x: -x[1]["vpd"]))
    if ingilizce:
        return f"by type {f(a['tur'])}; by length {f(a['sure'])}; by publish hour UTC {f(a['saat'])}"
    return (f"{a['n']} videoya bakıldı (ortalama {a['vpd']} izlenme/gün). Türler: {f(a['tur'])}. "
            f"Süreler (dk): {f(a['sure'])}. Yayın saati (UTC): {f(a['saat'])}.")


def saat_sec(state):
    """Yeterli veri varsa en iyi saat, yoksa (ve %25 ihtimalle) farkli saatleri deneyerek ogrenir."""
    a = state.get("analiz", {})
    best = _en_iyi(a.get("saat")) if a.get("n", 0) >= 6 else None
    try:   # dosyadan okununca anahtarlar yaziya doner ("14"): sayiya cevir, bozuksa yoksay
        best = int(best) if best is not None else None
        if best is not None and not 0 <= best <= 23:
            best = None
    except (TypeError, ValueError):
        best = None
    if best is not None and random.random() > 0.25:
        return best
    i = state.get("slot_i", 0)
    state["slot_i"] = i + 1
    return HOUR_CAND[i % len(HOUR_CAND)]


def varsayilan_sure(state):
    sec = str((state.get("ayar") or {}).get("sure", "otomatik"))
    if sec in SURE_SECENEKLERI:   # kullanici dakikayi kendisi sectiyse analize bakilmaz
        return SURE_SECENEKLERI[sec]
    a = state.get("analiz", {})
    best = _en_iyi(a.get("sure")) if a.get("n", 0) >= 6 else None
    return float(best) if best else 60.0


def sonraki_slot(state):
    utc = dt.timezone.utc
    now = dt.datetime.now(utc) + dt.timedelta(hours=2)
    last = state.get("last_slot")
    if last:  # ayni gune iki video koyma
        nxt = (dt.datetime.fromisoformat(last).astimezone(utc) + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        now = max(now, nxt)
    d = now.replace(hour=int(saat_sec(state)), minute=0, second=0, microsecond=0)
    gunler = GUN_PLANLARI.get(ayar(state, "gunler"), GUN_PLANLARI["her_gun"])
    while not (d.weekday() in gunler and d >= now):
        d += dt.timedelta(days=1)
    return d


def gemini_ceviri(items, key, langs=None):
    """items: [{id,title,description}] -> {id: {dil: {title, description}}} (Gemini ucretsiz katmani)."""
    q = ("Translate the YouTube title and description of each video into these languages: "
         + json.dumps(langs or LANGS) + ". Natural, not literal. Keep hashtags unchanged. Never add brand or character names. "
         'Return ONLY JSON: {"videos":[{"id":...,"translations":{"es":{"title":...,"description":...},...}}]}. Videos: '
         + json.dumps(items, ensure_ascii=False))
    g = gemini_json(q, key, agir=False)
    out = {}
    for v in g.get("videos", []):
        tr = {}
        for lang, x in (v.get("translations") or {}).items():
            if lang in (langs or LANGS) and isinstance(x, dict):
                t = str(x.get("title", "")).replace("<", "").replace(">", "").strip()[:100]
                d = str(x.get("description", "")).replace("<", "").replace(">", "").strip()[:4900]
                if t and d and not hasbad(t) and not hasbad(d):
                    tr[lang] = {"title": t, "description": d}
        if tr:
            out[v.get("id")] = tr
    return out


_GECERLI_DIL = {}
EKSIK_TOLERANS = 1   # hedef dillerden en fazla bu kadari eksikse video "dili tam" sayilir ve atlanir
CEVIRI_BEKLE = 1.5      # ucretsiz dakikalik limit icin gruplar arasi bekleme (sn)
CEVIRI_YENIDEN = 15     # hata sonrasi tekrar denemeden once bekleme (sn)
MIN_DIL = 10


def gecerli_diller(yt):
    """YouTube'un kabul ettigi dil kodlari. Bir kod yuzunden butun guncelleme reddedilmesin diye onceden suzulur."""
    k = id(yt)
    if k not in _GECERLI_DIL:
        try:
            r = yt.i18nLanguages().list(part="snippet", hl="en").execute()
            _GECERLI_DIL[k] = {x["snippet"]["hl"] for x in r.get("items", []) if x.get("snippet", {}).get("hl")}
        except Exception:
            _GECERLI_DIL[k] = set()
    return _GECERLI_DIL[k]


def _dil_var(l, loc):
    return l in loc or any(a in loc for a in DIL_TAKMA.get(l, []))


def dil_suz(yt, loc, koru=()):
    """YouTube'un kabul etmedigi dil kodlarini eler; kodun YouTube'daki takma adi gecerliyse onu kullanir (he->iw gibi)."""
    gec = gecerli_diller(yt)
    if not loc or not gec:
        return loc
    out, atilan = {}, []
    for k, v in loc.items():
        if k in gec or k in koru:   # videoda ZATEN olan ceviri (ornegin en-US) asla silinmez
            out[k] = v
            continue
        ta = next((a for a in DIL_TAKMA.get(k, []) if a in gec), None)
        if ta:
            out[ta] = v
        else:
            atilan.append(k)
    if atilan:
        log("  (YouTube su dilleri kabul etmiyor, atlandi: " + ", ".join(atilan) + ")")
    return out


def ceviri_toplu(items, key, langs, grup_video=2, grup_dil=10):
    """Ingilizce varyantlar (en-GB) kopyalanir; digerleri Gemini ile cevrilir."""
    kopya = [c for c in langs if c in ENG_KOPYA]
    out = _ceviri_toplu_ic(items, key, {c: v for c, v in langs.items() if c not in ENG_KOPYA}, grup_video, grup_dil) if len(kopya) < len(langs) else {}
    for it in items:
        for c in kopya:
            out.setdefault(it["id"], {})[c] = {"title": it["title"][:100], "description": it["description"][:4900]}
    return out


CEVIRI_PARALEL = 4


def _ceviri_toplu_ic(items, key, langs, grup_video=2, grup_dil=10):
    """Cok dilli ceviriyi kucuk gruplara boler ve gruplari AYNI ANDA (en fazla 4) cevirir: sonuc ayni, sure ~4 kat kisa.
    Donus: {id: {dil: {title, description}}}"""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    out, kodlar = {}, list(langs)
    if time.time() - GEM_STAT.get("limit_t", 0) < 900:
        log("  ⛔ Gemini limiti dolu: bu çeviri atlandı (limit yenilenince tekrar dene)")
        return out
    gruplar = [kodlar[i:i + grup_dil] for i in range(0, len(kodlar), grup_dil)]
    isler = [(items[i:i + grup_video], g) for i in range(0, len(items), grup_video) for g in gruplar]
    toplam = len(isler)
    ilerle("Diller çevriliyor", toplam, 40)
    dur = threading.Event()

    def is_(parca, g):
        if dur.is_set():
            return "iptal", {}
        limit_bekledi = False
        for deneme in (1, 2, 3):
            if dur.is_set():
                return "iptal", {}
            try:
                tr = gemini_ceviri(parca, key, {c: langs[c] for c in g})
                part = {}
                for vid, d in (tr or {}).items():
                    for lg, v in d.items():
                        if isinstance(v, dict) and v.get("title") and v.get("description"):
                            part.setdefault(vid, {})[lg] = {"title": seo.ilk_buyuk(v["title"])[:100],
                                                            "description": seo.aciklama_duzelt(v["description"])[:4900]}
                return "ok", part
            except Exception as e:
                if "[LIMIT]" in str(e):
                    if not limit_bekledi:   # dakikalik limit olabilir: bir kez 65 sn bekle
                        limit_bekledi = True
                        log("  ⏳ Gemini limiti: 65 sn bekleyip bir kez daha denenecek")
                        time.sleep(65)
                        continue
                    return "limit", {}
                if deneme >= 2:
                    log(f"  ! Ceviri grubu atlandi: {str(e)[:100]} | SON GEMINI HATASI: {(GEM_STAT['hatalar'] or ['?'])[-1][:200]}")
                    return "hata", {}
                time.sleep(CEVIRI_YENIDEN)
        return "hata", {}
    n, ust_uste = 0, 0
    ex = ThreadPoolExecutor(max_workers=min(CEVIRI_PARALEL, max(1, toplam)))
    try:
        bekleyen = set()
        for i, (parca, g) in enumerate(isler):
            bekleyen.add(ex.submit(is_, parca, g))
            time.sleep(1.5)   # hafif aralik: ayni anda patlama olmasin
        while bekleyen:
            biten, bekleyen = wait(bekleyen, timeout=0.5, return_when=FIRST_COMPLETED)
            durdu_kontrol()
            for f in biten:
                durum, part = f.result()
                for vid, d in part.items():
                    out.setdefault(vid, {}).update(d)
                if durum == "iptal":
                    continue
                n += 1
                ilerle_sira(n)
                if durum == "ok":
                    ust_uste = 0
                elif durum == "limit":
                    GEM_STAT["limit_t"] = time.time()
                    log(f"  ⛔ Gemini günlük limiti dolmuş görünüyor. Çeviri DURDURULDU ({n - 1}/{toplam} grup tamamlandı). "
                        "Yapılanlar korunur; limit yenilenince (genelde ertesi gün) aynı işi tekrar çalıştır, kalanını tamamlar.")
                    dur.set()
                else:
                    ust_uste += 1
                    if ust_uste >= 2:
                        log("  ⛔ Gemini art arda 2 grupta yanıt vermedi: çeviri DURDURULDU (boşuna beklememek için). Yapılanlar korunur. "
                            "Bir süre sonra aynı işi tekrar çalıştır; kalanını tamamlar.")
                        dur.set()
                if toplam > 1 and durum != "iptal":
                    log(f"  ceviri {n}/{toplam}")
    finally:
        dur.set()
        ex.shutdown(wait=False)
    return out


def bul(yt, meta):
    up = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids = [i["contentDetails"]["videoId"] for i in
           yt.playlistItems().list(part="contentDetails", playlistId=up, maxResults=50).execute()["items"]]
    if not ids:
        return None
    for v in yt.videos().list(part="snippet,status", id=",".join(ids)).execute()["items"]:
        if norm(v["snippet"]["title"]) in (norm(meta["slug"]), norm(Path(meta["video"]).stem)):
            return v
    return None


def uygula(yt, folder, meta, state, v=None):
    v = v or bul(yt, meta)
    if not v:
        return False
    slot = sonraki_slot(state)
    st = {k: v["status"][k] for k in ("embeddable", "publicStatsViewable", "license") if k in v["status"]}
    st.update({"privacyStatus": "private", "publishAt": slot.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
               "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True})
    loc = dil_suz(yt, meta.get("localizations") or {})
    body = {"id": v["id"],
            "snippet": {"title": meta["title"][:100], "description": meta["description"][:4900], "tags": meta["tags"],
                        "categoryId": "1", "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": st}
    if loc:
        body["localizations"] = loc
    part = "snippet,status" + (",localizations" if loc else "")
    for _ in range(3):
        try:
            yt.videos().update(part=part, body=body).execute()
            break
        except Exception as e:
            es = str(e)
            if "ynthetic" in es and "containsSyntheticMedia" in st:
                st.pop("containsSyntheticMedia", None)
                log("  ! 'Degistirilmis icerik' isaretini Studio'dan elle isaretle.")
            elif "ocalization" in es and loc:
                loc, part = {}, "snippet,status"
                body.pop("localizations", None)
                log("  ! Cok dilli basliklar yuklenemedi, sadece Ingilizce ayarlandi.")
            else:
                raise
    else:
        raise Hata("Video ayarlari guncellenemedi.")
    from googleapiclient.http import MediaFileUpload
    try:
        yt.thumbnails().set(videoId=v["id"], media_body=MediaFileUpload(str(folder / "kucuk_resim.jpg"))).execute()
    except Exception:
        log(f"  ! Kucuk resim yuklenemedi (kanal telefonla dogrulanmali). Elle yukle: {folder / 'kucuk_resim.jpg'}")
    pl = state.get("playlists", {}).get(meta["kind"])
    if pl:
        try:
            yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pl, "resourceId": {
                "kind": "youtube#video", "videoId": v["id"]}}}).execute()
        except Exception:
            log("  ! Oynatma listesine eklenemedi, Studio'dan elle ekle.")
    state["last_slot"] = slot.isoformat()
    save_state(state)
    meta["done"] = True
    (folder / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log(f"TAMAM: '{meta['title']}' ayarlandi ({len(loc)} dil), yayin: {slot.astimezone():%d.%m.%Y %H:%M} (yerel saat, {slot:%H:%M} UTC)")
    return True


def bekleyenler():
    out = []
    for m in sorted(CIKTI.glob("*/meta.json")) if CIKTI.exists() else []:
        meta = json.loads(m.read_text(encoding="utf-8"))
        if not meta.get("done"):
            out.append((m.parent, meta))
    return out


def studio_url(yt):
    try:
        cid = yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
        return f"https://studio.youtube.com/channel/{cid}/videos/upload?d=ud"
    except Exception:
        return "https://studio.youtube.com"


def klasor_ac(p):
    try:
        if sys.platform.startswith("win"):
            import os
            os.startfile(str(p))
        elif sys.platform == "darwin":
            subprocess.run(["open", str(p)])
        else:
            subprocess.run(["xdg-open", str(p)])
    except Exception:
        pass


def bekle_ve_uygula(yt, stop, timeout_s=4 * 3600, klasorler=None):
    """Studio'ya yuklenen videolari 20 sn'de bir arar, bulunca ayarlari uygular."""
    state = load_state()
    t0 = time.time()
    def kalan():
        return [(f, m) for f, m in bekleyenler() if klasorler is None or f in klasorler]
    while not stop.is_set() and time.time() - t0 < timeout_s:
        bek = kalan()
        if not bek:
            return True
        for folder, meta in bek:
            try:
                v = bul(yt, meta)
                if v and v["status"].get("uploadStatus") in ("uploaded", "processed"):
                    uygula(yt, folder, meta, state, v)
            except Exception as e:
                msg = anlasilir(e)
                if "KAPALI" in msg or "izni yetersiz" in msg or "limiti" in msg:
                    log("HATA:", msg)
                    return False
                log("  ! Gecici hata, tekrar denenecek:", msg[:150])
        if kalan():
            stop.wait(20)
    return not kalan()


# ------------------------------------------------------------- kanal gorselleri / bolumler / API yukleme
def _font(sz):
    from PIL import ImageFont
    for p in ["C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def gorsel_hazirla(yt=None, state=None):
    """Kanal bannerini (2560x1440) ve logosunu (800x800) hazirlar; banner'i YouTube'a yuklemeyi dener."""
    from PIL import Image, ImageDraw
    out = ROOT / "kanal_gorselleri"
    out.mkdir(exist_ok=True)
    W, H = 2560, 1440
    thumbs = sorted(CIKTI.glob("*/kucuk_resim.jpg"), key=lambda p: p.stat().st_mtime) if CIKTI.exists() else []
    if thumbs:
        im = Image.open(thumbs[-1]).convert("RGB")
        r = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * r), int(im.height * r)))
        im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
        veil = Image.new("RGB", (W, H), (10, 25, 20))
        im = Image.blend(im, veil, 0.45)
    else:
        im = Image.new("RGB", (W, H))
        d0 = ImageDraw.Draw(im)
        for y in range(H):
            d0.line([(0, y), (W, y)], fill=(20 + y // 30, 60 + y // 22, 50 + y // 28))
    d = ImageDraw.Draw(im)
    f1, f2 = _font(170), _font(70)
    t1, t2 = "Enchanted Loops", "Cozy loops for study, sleep & relaxation"
    for txt, f, y, col in ((t1, f1, 560, "white"), (t2, f2, 790, (255, 226, 150))):
        w = d.textlength(txt, font=f)
        d.text(((W - w) / 2, y), txt, font=f, fill=col, stroke_width=5, stroke_fill="black")  # guvenli alan: orta 1546x423
    banner = out / "kanal_banner.jpg"
    im.save(banner, "JPEG", quality=90)
    lg = Image.new("RGB", (800, 800))
    dl = ImageDraw.Draw(lg)
    for y in range(800):
        dl.line([(0, y), (800, y)], fill=(25 + y // 12, 90 + y // 14, 70 + y // 12))
    fm = _font(330)
    w = dl.textlength("EL", font=fm)
    dl.text(((800 - w) / 2, 215), "EL", font=fm, fill="white", stroke_width=6, stroke_fill=(10, 40, 30))
    logo = out / "kanal_logo.png"
    lg.save(logo)
    log(f"Banner ve logo hazir: {out}")
    if yt:
        try:
            from googleapiclient.http import MediaFileUpload
            url = yt.channelBanners().insert(media_body=MediaFileUpload(str(banner), mimetype="image/jpeg")).execute()["url"]
            ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
            b = ch["brandingSettings"]
            b.setdefault("image", {})["bannerExternalUrl"] = url
            yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": b}).execute()
            log("Banner kanala yuklendi.")
        except Exception as e:
            log("! Banner otomatik yuklenemedi, Studio > Ozellestirme > Markalasma'dan kendin yukle:", banner)
    log(f"Logo (profil resmi) icin Studio > Ozellestirme > Markalasma > Resim'e su dosyayi yukle: {logo}")
    return banner, logo


def kanal_bolumleri(yt, state):
    """Kanal ana sayfasinda her oynatma listesi icin bir bolum acar."""
    if state.get("sections_ok") or not state.get("playlists"):
        return
    for i, (k, pid) in enumerate(state["playlists"].items()):
        try:
            yt.channelSections().insert(part="snippet,contentDetails", body={
                "snippet": {"type": "singlePlaylist", "style": "horizontalRow", "position": i},
                "contentDetails": {"playlists": [pid]}}).execute()
        except Exception as e:
            log("  ! Ana sayfa bolumu acilamadi (Studio > Ozellestirme > Ana sayfa'dan ekleyebilirsin):", str(e)[:100])
            break
    state["sections_ok"] = True
    save_state(state)


def yukle_api(yt, folder, meta, state):
    """SADECE Google API denetimi onaylandiysa kullan. Onaylanmamis projede video kalici 'ozel' kilitlenir."""
    from googleapiclient.http import MediaFileUpload
    body = {"snippet": {"title": meta["title"][:100], "description": meta["description"][:4900], "tags": meta["tags"],
                        "categoryId": "1"}, "status": {"privacyStatus": "private"}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(
        str(folder / meta["video"]), chunksize=8 * 1024 * 1024, resumable=True))
    resp, son = None, -1
    while resp is None:
        st, resp = req.next_chunk()
        if st and int(st.progress() * 10) != son:
            son = int(st.progress() * 10)
            log(f"  Yukleniyor %{son * 10}")
    return uygula(yt, folder, meta, state, {"id": resp["id"], "status": {}})


# ------------------------------------------------------------- eski videolari optimize et
BACKUP = ROOT / "yedek"
PREVIEW = ROOT / "optimizasyon_onizleme.html"


def iso_dakika(x):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", x or "")
    if not m:
        return 60.0
    d, h, mi, se = (int(v) if v else 0 for v in m.groups())
    return d * 1440 + h * 60 + mi + se / 60


def tur_tahmin(text):
    t = text.lower()
    if any(w in t for w in ("sleep", "night", "star", "moon", "firefl", "dream")):
        return "sleep"
    if any(w in t for w in ("cabin", "rain", "fire", "snow", "storm")):
        return "cabin"
    return "study"


def temiz(text):
    return re.sub(r"\s{2,}", " ", BANRE.sub("", text)).strip(" |-,")


KAPSAM = {"mod": "hepsi", "n": 0, "ids": [], "zorla": False}


def parmak(*parca):
    import hashlib
    return hashlib.sha1("|".join(str(x) for x in parca).encode("utf-8")).hexdigest()[:12]


def seo_parmak(d):
    return parmak(d.get("title", ""), (d.get("description", "") or "")[:300], ",".join(d.get("tags") or []))


def defter_yaz(state, ad, vid, h, **ek):
    """Yapilanlar defteri: bu is bu video icin su girdiyle yapildi (tekrar yapilmasin)."""
    state.setdefault("defter", {})[f"{ad}:{vid}"] = {"h": h, "t": int(time.time()), **ek}


def defter_e(state, ad, vid):
    return (state.get("defter") or {}).get(f"{ad}:{vid}")


def kapsam_uygula(plan):
    """Panelde secilen kapsam: hepsi / son N video / secilen videolar. Sadece is parcaciginda gecerli."""
    if threading.get_ident() != ISCI_TID[0]:
        return plan
    k = KAPSAM
    if k.get("mod") == "ids":
        s = set(k.get("ids") or [])
        return [q for q in plan if q["id"] in s]
    if k.get("mod") == "son":
        return sorted(plan, key=lambda q: q.get("yayin") or "", reverse=True)[:max(1, int(k.get("n") or 1))]
    return plan


def _plan_iskeleti(yt, state):
    plan, bp = _plan_iskeleti_ham(yt, state)
    son = kapsam_uygula(plan)
    if threading.get_ident() == ISCI_TID[0]:
        log(f"🎯 Bu işlem {len(son)} videoya uygulanıyor (kanalda toplam {len(plan)} video).")
    return son, bp


def kanal_videolari(yt):
    up = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, tok = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=up, maxResults=50, pageToken=tok).execute()
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        tok = r.get("nextPageToken")
        if not tok:
            break
    out = []
    for i in range(0, len(ids), 50):
        try:
            out += yt.videos().list(part="snippet,statistics,contentDetails,localizations,status", id=",".join(ids[i:i + 50])).execute()["items"]
        except Exception:   # status okunamazsa eski yontem
            out += yt.videos().list(part="snippet,statistics,contentDetails,localizations", id=",".join(ids[i:i + 50])).execute()["items"]
    return out


def _footer(kind):
    return "\n\nNew cozy loops regularly. Subscribe so you never miss one.\n\nVisuals created with AI-assisted tools."


def _gecerli(g, it):
    """Gemini'nin bir video icin yazdigini dogrular; sorun varsa None."""
    try:
        title = str(g["title"]).replace("<", "").replace(">", "").strip()[:100]
        desc = str(g["description"]).replace("<", "").replace(">", "").strip()
        tags = []
        for t in g.get("tags", []):
            t = re.sub(r"\s+", " ", str(t).strip().replace("<", "").replace(">", ""))
            if t and not hasbad(t) and len(t) <= 30 and t.lower() not in [x.lower() for x in tags] and len(tags) < 25 \
                    and seo_dogrula.etiket_uzunluk(tags + [t]) <= seo_dogrula.ETIKET_MAX_TOPLAM:
                tags.append(t)
        if not title or len(desc) < 40 or hasbad(title) or hasbad(desc) or len(tags) < 3:
            return None
        try:   # eski aciklamadaki muzik kredisi satirlari KORUNUR
            mus = [m for m in _muzik_kredisi(it["old"]["description"]) if m.lower() not in desc.lower()]
        except Exception:
            mus = []
        if mus:
            desc += "\n\n" + "\n".join(mus)
        out = {"title": title, "description": (desc + _footer(it["kind"]))[:4900], "tags": tags}
        out["anahtar"] = (re.sub(r"\s+", " ", str(g.get("primary_keyword") or "")).strip()[:60].lower()
                          or " ".join(title.split()[:3]).lower())
        if g.get("why_tr"):
            out["neden"] = re.sub(r"\s+", " ", str(g["why_tr"]))[:220]
        kalite_duzelt(out, out.get("anahtar", ""), it["kind"], kisa=(it.get("min") or 60) < 1, koru=mus)
        return out
    except Exception:
        return None


_FILL = {"music", "sounds", "sound", "loop", "loops", "animation", "video", "videos", "hd", "4k", "8k", "1080p", "ambience",
         "ambiance", "ambient", "hour", "hours", "hrs", "hr", "minutes", "minute", "mins", "min", "vibes", "vibe", "for", "no", "ads"}
_GENEL = re.compile(r"^(video|untitled|clip|new|test|part|episode|vid|film|yeni)\b", re.I)
_KULLANIM = {"sleep": "Sleep & Relaxation", "study": "Study & Focus", "cabin": "Sleep & Relaxation"}
_KULLANIM_ETIKET = {"sleep": ("sleep", "relaxation"), "study": ("study", "focus"), "cabin": ("sleep", "relaxation")}


def _kelimeler(p):
    p = re.sub(r"[^\w\s&'’-]|_", " ", p)
    return [x for x in p.split() if x.lower() not in _FILL and not re.fullmatch(r"\d+([.,]\d+)?[a-z]*", x.lower())]


def _bas_harf(w):
    return " ".join(x[:1].upper() + x[1:].lower() for x in w)


def eski_tema(title):
    """Eski basliktan konuyu cikarir (emoji, sure, doldurma kelimeler atilir). Anlasilmazsa None."""
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", BANRE.sub("", title))
    for p in re.split(r"\s*[|•–—~:]\s*|\s+-\s+", t):
        w = _kelimeler(p)
        if len(w) >= 2 or (w and len(w[0]) >= 6):
            w = w[:5]
            if len(w) >= 3 and w[-1].lower() in ("sleep", "study", "relax", "relaxing"):
                w = w[:-1]   # "... Sleep" + "for Sleep" tekrari olmasin
            tema = _bas_harf(w)
            return None if _GENEL.match(tema) else tema
    return None


def _sablon(it):
    """Anahtarsiz (Gemini/Claude olmadan) duzenleme. Konu anlasilmazsa None doner: uydurma yok, video oldugu gibi kalir."""
    old = it["old"]
    T = eski_tema(old.get("title", ""))
    if not T:
        return None
    kind = it["kind"] if it["kind"] in _KULLANIM else "cabin"
    D = seo_dogrula.sure_etiketi(it["min"] * 60) if it.get("min") else ""
    title = seo.baslik_duzelt(f"{T} | {D}" if D else T)[:70].strip()
    d = D.lower()
    desc = (f"{T}: a calm, looping cozy scene for {_KULLANIM[kind].lower()}. {HOOK[kind]}\n\n"
            + (f"This is a seamless {d} loop, so you can leave it running in the background without interruptions.\n\n" if d else "")
            + "Perfect for: studying, working, reading, meditation, sleep, or simply relaxing.\n\n"
            "New cozy loops regularly. Subscribe so you never miss one.\n\nVisuals created with AI-assisted tools.")
    eski = BANRE.sub("", old.get("description", "")).strip()
    if len(eski) >= 40:   # eski aciklamadaki bilgi (kaynak, link, tesekkur) silinmesin
        desc += "\n\n" + eski[:1500]
    try:
        oneri = seo.anahtar_kelimeler(T.lower(), adet=8)
    except Exception:
        oneri = []
    havuz = _etiket_havuzu(T.lower())
    tags = list(dict.fromkeys(havuz[:8] + [str(x) for x in old.get("tags", [])] + list(oneri) + havuz[8:]))
    return kalite_duzelt({"title": title, "description": desc[:4900], "tags": tags, "anahtar": T.lower()}, T.lower(), kind,
                         kisa=(it.get("min") or 60) < 1, koru=_muzik_kredisi(old.get("description", "")))


def _plan_iskeleti_ham(yt, state):
    """Kanaldaki tum videolari okur, yedegini yazar. Donus: (plan listesi, yedek dosyasi)."""
    vids = kanal_videolari(yt)
    try:
        _idler = [(v.get("id") or {}).get("videoId") if isinstance(v.get("id"), dict) else v.get("id") for v in vids]
        n_kilit = kilit.ilk_kurulum(_idler)
        if n_kilit:
            log(f"🔒 İlk çalıştırma: kanaldaki {n_kilit} mevcut video KİLİTLENDİ (islenmis_videolar.json). Program yalnızca yeni videoları optimize eder. "
                "Kilidi açmak için: python makine.py --yeniden-optimize <video_id>")
        state["kanal_basliklar"] = [(v.get("snippet") or {}).get("title", "") for v in vids][:300]
    except Exception:
        pass
    try:
        kanal_istatistik(yt, state, vids)
    except Exception:
        pass
    BACKUP.mkdir(exist_ok=True)
    yedek = {}
    plan = []
    for v in vids:
        sn = v["snippet"]
        old = {"title": sn.get("title", ""), "description": sn.get("description", ""), "tags": sn.get("tags", []),
               "categoryId": sn.get("categoryId", "24"), "defaultLanguage": sn.get("defaultLanguage", ""),
               "localizations": v.get("localizations", {})}
        yedek[v["id"]] = old
        views = int(v.get("statistics", {}).get("viewCount", 0))
        dr = v.get("status", {}) or {}
        gizlilik = dr.get("privacyStatus", "public")
        if gizlilik == "private" and dr.get("publishAt"):
            gizlilik = "zamanli"
        plan.append({"id": v["id"], "views": views, "old": old,
                     "min": iso_dakika(v.get("contentDetails", {}).get("duration")),
                     "kind": tur_tahmin(old["title"] + " " + " ".join(old["tags"])), "new": None,
                     "gizlilik": gizlilik, "durum": dr, "begeni": int(v.get("statistics", {}).get("likeCount", 0) or 0),
                     "yorum": int(v.get("statistics", {}).get("commentCount", 0) or 0), "yayin": sn.get("publishedAt", "")})
    bp = BACKUP / f"yedek_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    bp.write_text(json.dumps(yedek, indent=1, ensure_ascii=False), encoding="utf-8")
    try:   # kanal ayarlarinin da yedegi (hicbir sey yazilmadan ONCE): "Geri al" bunu da dondurur
        ch = yt.channels().list(part="brandingSettings,localizations", mine=True).execute()["items"][0]
        c = (ch.get("brandingSettings") or {}).get("channel", {})
        yd = {k: c.get(k) for k in ("description", "keywords", "country", "defaultLanguage", "unsubscribedTrailer")}
        yd["_localizations"] = ch.get("localizations") or {}
        (BACKUP / bp.name.replace("yedek_", "kanal_")).write_text(json.dumps(yd, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    state["top_titles"] = [p["old"]["title"] for p in sorted(plan, key=lambda p: -p["views"])[:5] if p["views"] > 0]
    save_state(state)
    return plan, bp


GEMINI_ARA = 4   # istekler arasi bekleme (ucretsiz dakikalik limit)


def _ayni_mi(n, o):
    """Yapay zekanin yazdigi, mevcut metinle ayni mi (degisiklik yoksa uygulamaya gerek yok)."""
    nz = lambda x: re.sub(r"\s+", " ", x or "").strip().lower()
    return (nz(n["title"]) == nz(o["title"]) and nz(n["description"]) == nz(o["description"])
            and {t.lower() for t in n["tags"]} == {t.lower() for t in o.get("tags", [])})


def _muzik_kredisi(desc):
    """Aciklamadaki muzik kredisi satirlari (Music: ..., Song: ...): YouTube API hangi ses kitapligi parcasinin kullanildigini vermez."""
    out = []
    for ln in desc.splitlines():
        t = ln.strip()
        if re.match(r"(?i)^(music|song|track|soundtrack|audio|\u266a|\U0001F3B5|m[uü]zik)\b", t) and len(t) < 300:
            out.append(t[:250])
        if len(out) >= 6:
            break
    return out


def _kucuk_resim_sayfasi(batch):
    """Videolarin YouTube kucuk resimlerini indirip numarali tek sayfada birlestirir: yapay zeka videolarin GERCEKTE ne gosterdigini gorsun."""
    from io import BytesIO
    import urllib.request
    from PIL import Image, ImageDraw, ImageFont
    ims = []
    for i, p in enumerate(batch, 1):
        im = None
        for ad in ("hqdefault", "mqdefault"):
            try:
                with urllib.request.urlopen(f"https://i.ytimg.com/vi/{p['id']}/{ad}.jpg", timeout=10) as r:
                    im = Image.open(BytesIO(r.read())).convert("RGB")
                break
            except Exception:
                continue
        if im is None:
            return None   # biri eksikse numaralandirma karisir: hic gonderme
        im = im.resize((480, 270))
        d = ImageDraw.Draw(im)
        try:
            f = ImageFont.load_default(size=44)
        except TypeError:
            f = ImageFont.load_default()
        d.rectangle([0, 0, 70, 60], fill=(0, 0, 0))
        d.text((12, 6), str(i), fill=(255, 255, 0), font=f)
        ims.append(im)
    if not ims:
        return None
    rows = (len(ims) + 1) // 2
    sheet = Image.new("RGB", (960, 270 * rows), (0, 0, 0))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % 2) * 480, (i // 2) * 270))
    out = BytesIO()
    sheet.save(out, "JPEG", quality=80)
    return out.getvalue()


def _seo_istemi(batch, banka, muzik_notu, geri=None, resimli=False, isleyen=None, diger_basliklar=None):
    data = [{"id": p["id"], "title": p["old"]["title"], "description": p["old"]["description"][:1200],
             "tags": p["old"]["tags"][:12], "length_seconds": int(round((p.get("min") or 0) * 60)),
             "real_duration_for_title": seo_dogrula.sure_etiketi((p.get("min") or 0) * 60),
             "is_short_under_60_seconds": (p.get("min") or 0) < 1, "views": p["views"], "likes": p.get("begeni", 0),
             "comments": p.get("yorum", 0), "published": (p.get("yayin") or "")[:10], "visibility": p.get("gizlilik", "public"),
             "music_credits": _muzik_kredisi(p["old"]["description"]), "video_specific_keywords": (p.get("kw_extra") or [])[:12]} for p in batch]
    return ("You are a world-class YouTube SEO strategist for the channel 'Enchanted Loops' (cozy animated ambient loops; worldwide "
            "audience, English titles). KEYWORD BANK = real search demand (YouTube autocomplete = what people actually type, plus "
            "current trends and this channel's own search terms): " + json.dumps(banka, ensure_ascii=False)
            + (". TOPICS THAT WORK ON THIS CHANNEL (from the channel's own YouTube search terms and best-retention videos; lean toward "
               "these when they truly fit the video): " + json.dumps(isleyen, ensure_ascii=False) if isleyen else "")
            + ". For EACH video below: choose the ONE phrase from the bank (or from that video's video_specific_keywords, or a very "
              "close variant) that TRULY matches what the video is and make it the primary keyword: it must start the title AND appear "
              "in the first sentence of the description; weave 2-4 other fitting phrases naturally into the description and tags. "
            + (f"OTHER TITLES ALREADY ON THE CHANNEL (your title must share fewer than 60% of its words with each of them): "
               + json.dumps(diger_basliklar, ensure_ascii=False) + ". " if diger_basliklar else "")
            + ("The attached image shows the CURRENT thumbnails of the videos in list order (numbered 1..N, top-left = 1): describe "
               "the scene from it and only what is really visible. " if resimli else "")
            + (f"The creator says the background music in the videos is: {muzik_notu}. Reflect that music style truthfully in "
               "keywords. " if muzik_notu else "")
            + "If music_credits are present use their genre/mood. Write the TITLE IN PROPER TITLE CASE (every important word "
              "capitalised, e.g. 'Rain on Window Sounds | 1 Hour Cozy Cabin Fireplace'). " + SEO_KURAL
            + " Use each video's real_duration_for_title exactly. Stay truthful: only describe what the title/description/tags (and "
              "thumbnail) indicate; never invent scenes. Never mention Disney, Pixar or any brand or character. "
            + (f"YOUR PREVIOUS ANSWER FAILED THESE CHECKS, FIX THEM: {geri}. " if geri else "")
            + 'Return ONLY JSON: {"videos":[{"id":..., "primary_keyword":"...", "title":"...", "description":"3-4 paragraphs of plain '
              'text specific to this video (what the scene is, who it is for, how to use it, mood, keywords woven in; 60-120 words in total '
              'if the video is under 60 seconds), each sentence starting with a capital letter, no timestamps, no music credit lines '
              '(they are re-attached by the program), ending with a line of 1-3 hashtags on different topics\", "tags":[18-25 tags, each max '
              '30 characters, first 6 specific to this video], "why_tr":"Turkce, en fazla 20 kelime: neden bu ana anahtar kelime"}]}. Videos: '
            + json.dumps(data, ensure_ascii=False))


SAHNE_KELIME = {"deer", "rabbit", "owl", "fox", "cat", "dog", "bird", "squirrel", "horse", "reindeer", "bear", "wolf", "fireplace", "campfire", "window",
                "rain", "snow", "lantern", "candle", "tea", "coffee", "library", "cabin", "cottage", "castle", "tavern", "dungeon", "waterfall",
                "river", "stream", "lake", "forest", "train", "village", "bridge", "lighthouse", "garden", "christmas", "halloween", "autumn",
                "winter", "spring", "summer", "jazz", "piano", "bookstore", "cafe", "treehouse", "mountain", "ocean", "beach", "storm", "thunder",
                "fireflies", "stars", "moon", "night", "dinner", "greenhouse", "witch", "wizard", "fairy", "dragon", "kitchen", "bakery", "farm"}


def sahne_tohumlari(p, n=5):
    """Videonun KENDI sahnesinden (baslik/etiket/aciklama) 3-5 dinamik tohum sorgu: sahnede geyik varsa 'deer ambience'."""
    o = p["old"]
    t = (o.get("title") or "").lower()
    metin = " ".join([t, " ".join(o.get("tags") or []).lower(), (o.get("description") or "")[:300].lower()])
    onc = [w for w in re.findall(r"[a-z]+", t) if w in SAHNE_KELIME]
    sayac = {}
    for w in re.findall(r"[a-z]+", metin):
        if w in SAHNE_KELIME:
            sayac[w] = sayac.get(w, 0) + 1
    sira = list(dict.fromkeys(onc + sorted(sayac, key=lambda w: -sayac[w])))
    tohum = [f"{w} ambience" for w in sira[:n]]
    if len(tohum) < 3:   # sahne kelimesi bulunamadiysa baslik konusundan tamamla
        for w in _kelimeler(re.split(r"[|•]", t)[0]):
            s = f"{w.lower()} ambience"
            if len(w) > 3 and s not in tohum:
                tohum.append(s)
            if len(tohum) >= 3:
                break
    return tohum[:n]


def _dinamik_tohum_ekle(todo):
    """Her video icin dinamik tohumlari otomatik tamamlamaya sorar (ucretsiz, onbellekli): p['kw_extra']."""
    from concurrent.futures import ThreadPoolExecutor
    for p in todo:
        p["kw_tohum"] = sahne_tohumlari(p)
    tum = sorted({s for p in todo for s in p["kw_tohum"]})

    def al(s):
        try:
            return s, seo.oneriler(s)[:6]
        except Exception:
            return s, []
    with ThreadPoolExecutor(max_workers=6) as ex:
        sonuc = dict(ex.map(al, tum))
    for p in todo:
        ek = [x for sd in p["kw_tohum"] for x in sonuc.get(sd, []) if NISH_KELIME.search(x)]
        p["kw_extra"] = list(dict.fromkeys(p["kw_tohum"] + ek))[:12]


def _diger_basliklar(plan, batch, adet=60):
    ids = {p["id"] for p in batch}
    return [(p["new"]["title"] if p.get("new") else p["old"]["title"])[:80] for p in plan if p["id"] not in ids][:adet]


def _dogrulama_raporu(p, hatalar, baslik=""):
    """Dogrulamayi gecemeyen (ve YAZILMAYAN) metinlerin raporu: cikti/seo_dogrulama_raporu.json (son 200)."""
    try:
        f = CIKTI / "seo_dogrulama_raporu.json"
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        d.append({"zaman": dt.datetime.now().isoformat(timespec="seconds"), "id": p["id"], "eski_baslik": p["old"].get("title", ""),
                  "son_denenen_baslik": baslik, "hatalar": list(hatalar)})
        CIKTI.mkdir(exist_ok=True)
        f.write_text(json.dumps(d[-200:], ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def etkin_esik(izlenmeler, esik):
    """KANAL KORUMASI: kanalin en cok izlenen %25 videosu, sabit esik dusuk kalsa bile korunur (metni degismez)."""
    v = sorted(int(x or 0) for x in izlenmeler)
    if len(v) >= 5:
        p75 = v[int(len(v) * 0.75)]
        if p75 >= 50:
            return max(esik, p75)
    return esik


def _limit_sifirla():
    GEM_STAT["limit_t"] = 0


YENI_GUN = 14   # "yeni" = son 14 gunde yuklenen/yayinlanan (yuklenmekte olan ve zamanli olanlar her zaman)


def video_ayarsiz(p):
    """Ayarlari YAPILMAMIS video: etiket yok / aciklama kisa / dil yok / ceviri (3'ten az) yok / baslik dosya adi gibi."""
    o = p["old"]
    t = (o.get("title") or "").strip()
    return (not o.get("tags")) or len((o.get("description") or "").strip()) < 150 or not (o.get("defaultLanguage") or "") \
        or len(o.get("localizations") or {}) < 3 or " " not in t or bool(re.search(r"\.(mp4|mov|mkv|avi)\b|^\w+_\w+", t))


def yeni_video_mu(p, isl):
    """Yeni yuklenen VE ayarlari yapilmamis video: yuklenmekte olan, zamanli veya son 14 gunde yuklenen/yayinlanan (gizli, liste disi, acik)."""
    if p["id"] in isl or not video_ayarsiz(p):
        return False
    if (p.get("durum") or {}).get("uploadStatus") == "uploaded" or p.get("gizlilik") == "zamanli":
        return True
    try:
        y = dt.datetime.fromisoformat(str(p.get("yayin", "")).replace("Z", "+00:00"))
        return (dt.datetime.now(dt.timezone.utc) - y).days <= YENI_GUN
    except Exception:
        return False


def optimize_plan(yt, state, key, esik=300, sadece_dil=False, yeni=False, dil_yok=False):
    """Tum videolari inceler (gizli/liste disi/zamanli dahil). Anahtar varsa her videoyu gercek arama talebine gore, kucuk resmine
    bakarak yeniden yazdirir; her metin KALITE KAPISINDAN gecer (gecemeyen uygulanmaz). HER videoya eksik dilleri tamamlar.
    sadece_dil=True: metne hic dokunmaz, yalniz dilleri ekler. Donus: (plan, yedek dosyasi)."""
    _limit_sifirla()
    plan, bp = _plan_iskeleti(yt, state)
    if yeni:   # SADECE YENI/PAYLASILMAMIS: gizli, liste disi, zamanli, yukleniyor/isleniyor veya yeni yayinlanip henuz ayarlanmamis videolar
        isl = (set(state.get("islenen") or []) - set(kilit.bekleyenler())) | kilit.kilitli_idler()
        plan = [p for p in plan if yeni_video_mu(p, isl)]
        if not plan:
            raise Hata("Ayarı eksik YENİ video yok: son 14 günde yüklenen, yüklenmekte olan veya zamanlanan videoların hepsi zaten ayarlı. Eski videolar için 'Tüm kanalı düzelt'i kullan.")
        sayim = {}
        for p in plan:
            ad = {"private": "gizli", "unlisted": "liste dışı", "zamanli": "zamanlı"}.get(p.get("gizlilik"), "yeni yayınlanmış")
            if (p.get("durum") or {}).get("uploadStatus") == "uploaded":
                ad = "yükleniyor/işleniyor"
            sayim[ad] = sayim.get(ad, 0) + 1
        log(f"🆕 {len(plan)} yeni/paylaşılmamış video bulundu: " + ", ".join(f"{n} {k}" for k, n in sayim.items()) + " (diğerlerine dokunulmaz).")
    hedef = aktif_diller(state)
    isleyen = []
    muzik_notu = (ayar(state, "muzik_notu") or "").strip()
    if key and (ayar(state, "muzik_parcalar") or "").strip():
        try:
            muzik_arastir(key, state)
        except Exception as e:
            log("  ! Muzik atif arastirmasi atlandi:", str(e)[:100])
    todo = []
    # (kanalin en cok izlenen %25 koruma kurali KALDIRILDI: islenmis videolar kilit ile korunur)
    if not sadece_dil:
        kilitli = kilit.kilitli_idler()
        todo = [p for p in plan if p["views"] < esik and p["id"] not in kilitli]
        n_kilitli = 0
        for p in plan:
            if p["id"] in kilitli:
                p["neden_atla"] = "kilitli"
                n_kilitli += 1
        if n_kilitli:
            log(f"🔒 {n_kilitli} video KİLİTLİ (daha önce işlenmiş): metinlerine dokunulmaz. Kilidi açmak için: python makine.py --yeniden-optimize <video_id>")
        bekleyen = [p for p in todo if kilit.durum(p["id"]) == "inceleme_bekliyor"]
        if bekleyen:
            log(f"🔁 {len(bekleyen)} video 'inceleme bekliyor' (daha önce yedek şablonla yazılmıştı): Gemini ile yeniden denenecek.")
        if todo:
            ist = anahtar_istihbarat(key, state)
            try:
                import dil_motor
                konu = analitik_kaynak.konular(state, plan, dil_motor.analitik_servis, state.get("top_titles") or [])
                if not ist.get("kanal_arama") and dil_motor.analitik_servis() is None:
                    log("ℹ️ Kanalın YouTube Analytics verisi bağlı değil: arama terimleri ve en iyi tutan videolar kullanılamadı (yalnızca otomatik tamamlama + trend). "
                        "Bağlamak için panelde Kanalı Düzelt → 'Kendi izleyici ülkelerimi kullan (izin ver)'.")
            except Exception:
                konu = []
            ist["isleyen_konular"] = konu
            isleyen = list(dict.fromkeys((ist.get("kanal_arama") or [])[:15] + konu))
            banka = kelime_bankasi(ist)
            log(f"Anahtar kelime arastirmasi: {len(ist.get('oneriler', []))} arama onerisi, {len(ist.get('trendler', []))} guncel trend, "
                f"{len(ist.get('kanal_arama') or [])} kanal arama terimi, {len(konu)} isleyen konu")
            try:
                _dinamik_tohum_ekle(todo)
            except Exception as e:
                log("! Dinamik tohumlar alinamadi:", str(e)[:100])
        else:
            ist = banka = None
        for p in plan:
            if p["views"] >= esik and p.get("neden_atla") != "kilitli":
                p["neden_atla"] = "izlenme"
    ilerle("Videolar inceleniyor", len(todo), 16)
    for i in range(0, len(todo), 4):
        ilerle_sira(i)
        batch, res = todo[i:i + 4], {}
        if key:
            resim = None
            try:
                resim = _kucuk_resim_sayfasi(batch)
            except Exception:
                resim = None
            try:
                g = gemini_json(_seo_istemi(batch, banka, muzik_notu, resimli=bool(resim), isleyen=isleyen, diger_basliklar=_diger_basliklar(plan, batch)), key, image=resim, sicaklik=0.5)
                res = {x.get("id"): x for x in g.get("videos", []) if isinstance(x, dict)}
            except Exception as e:   # bozuk/beklenmedik yanit dahil: sablona don, analiz cokmesin
                if "[LIMIT]" in str(e) or "kullanilamiyor" in str(e):
                    raise Hata("Gemini ücretsiz limiti dolu: SEO yazılamadı, HİÇBİR ŞEY DEĞİŞMEDİ. Bir süre sonra (genelde ertesi gün) tekrar dene. "
                               "Yalnızca dil eklemek için '🌍 Sadece dilleri incele' de aynı Gemini'yi kullanır; limit yenilenince ikisi de çalışır.")
                res = {}
                log("! Gemini kullanilamadi, bu grup icin hazir sablon:", str(e)[:120])
            uyu(GEMINI_ARA)
        for p in batch:
            ai = _gecerli(res.get(p["id"]), p)
            p["new"] = ai or _sablon(p)
            p["kaynak"] = "ai" if ai else "sablon"
            if p["new"] is None:
                p["neden_atla"] = "konu"
                log(f"  - Konu anlasilamadi, dokunulmadi: {p['old']['title'][:50]}")
                continue
            if ai:
                if _ayni_mi(p["new"], p["old"]):
                    p["new"], p["neden_atla"] = None, "ayni"   # yapay zeka da mevcut hali en iyi buldu
                    continue
            else:   # sablon: zaten ayni/daha iyi olani bozma
                a, b = seo_puan_cifti(p)
                if a is not None and b is not None and b <= a:
                    p["new"], p["neden_atla"] = None, "ayni"
                    continue
            # --- KALITE KAPISI (Gemini'den bagimsiz): seo_dogrula + kritik kalite kontrolleri; 3 denemede gecmezse YAZILMAZ, raporlanir
            sure_sn = int(round((p.get("min") or 0) * 60))

            def _hatalar(n, p=p, sure_sn=sure_sn):
                diger = [q["old"]["title"] for q in plan if q is not p] + [q["new"]["title"] for q in plan if q is not p and q.get("new")]
                v = seo_dogrula.dogrula(n["title"], n["description"], n["tags"], sure_sn, diger, GENEL_ETIKET)["hatalar"]
                return v + kalite_olc(n, n.get("anahtar", ""), 0)["kritik"]
            kisalma_korumasi(p)   # tek duzen (govde, muzik atfi, hashtag) DOGRULAMADAN ONCE: dogrulanan metin = yazilacak metin
            if not p["new"]:
                continue
            hatalar, deneme = _hatalar(p["new"]), 1
            while hatalar and ai and key and deneme < 3:
                deneme += 1
                log(f"  ↻ Doğrulama {deneme - 1}/3 geçilemedi, Gemini'ye hata verilip yeniden yazdırılıyor: {'; '.join(hatalar)[:150]}")
                try:
                    g2 = gemini_json(_seo_istemi([p], banka, muzik_notu, geri="; ".join(hatalar), isleyen=isleyen,
                                                 diger_basliklar=_diger_basliklar(plan, [p])), key, sicaklik=0.4)
                    yeni_n = _gecerli({x.get("id"): x for x in g2.get("videos", []) if isinstance(x, dict)}.get(p["id"]), p)
                    if yeni_n:
                        p["new"] = yeni_n
                        kisalma_korumasi(p)
                        hatalar = _hatalar(p["new"]) if p["new"] else ["The description became much shorter than the old one (information loss); keep it at least as informative."]
                    else:
                        hatalar = ["Your last answer was not valid: title, description or tags missing or malformed."]
                    uyu(GEMINI_ARA)
                except Exception as e:
                    if "[LIMIT]" in str(e) or "kullanilamiyor" in str(e):
                        break
            if hatalar:
                p["kalite_hata"], p["neden_atla"] = hatalar, "dogrulama"
                log(f"  ! Doğrulamayı geçemedi, YAZILMAYACAK (raporlandı): {p['old']['title'][:45]} -> {'; '.join(hatalar)[:200]}")
                _dogrulama_raporu(p, hatalar, (p["new"] or {}).get("title", ""))
                p["new"] = None
    # (kisalma_korumasi / tek duzen artik her videoda dogrulamadan ONCE calisir)
    gorulen = {}
    for p in todo:   # ayni baslik iki videoda olmasin
        if p["new"]:
            n = gorulen.get(p["new"]["title"].lower(), 0) + 1
            gorulen[p["new"]["title"].lower()] = n
            if n > 1:
                p["new"]["title"] = f"{p['new']['title'][:90]} (Part {n})"
    if key and not dil_yok:   # dil_yok: DILLER HARIC mod, hicbir ceviri/dil islemi yapilmaz
        degisen = [p for p in todo if p["new"]]
        try:   # 1) yeniden yazilanlar: hedef dillerin hepsi
            tr = ceviri_toplu([{"id": p["id"], "title": p["new"]["title"], "description": p["new"]["description"][:1200]}
                               for p in degisen], key, hedef)
            for p in degisen:
                if tr.get(p["id"]):
                    p["new"]["localizations"] = tr[p["id"]]
        except Exception as e:
            log("! Ceviri yapilamadi:", str(e)[:100])
        try:   # 2) digerleri (izlenmesi yuksek olanlar dahil): metne dokunmadan SADECE eksik dilleri tamamla
            gruplar = {}
            for p in plan:
                if p["new"]:
                    continue
                eksik = tuple(l for l in hedef if not _dil_var(l, p["old"].get("localizations", {})))
                if len(eksik) > EKSIK_TOLERANS:   # 'zaten yeterli dili var' videolar HIC islenmez
                    gruplar.setdefault(eksik, []).append(p)
            for eksik, ps in sorted(gruplar.items(), key=lambda kv: -len(kv[0])):   # dili en az olanlar once
                tr = ceviri_toplu([{"id": p["id"], "title": p["old"]["title"], "description": p["old"]["description"][:1200]}
                                   for p in ps], key, {l: hedef[l] for l in eksik})
                for p in ps:
                    if tr.get(p["id"]):
                        p["loc_only"] = tr[p["id"]]
        except Exception as e:
            log("! Eksik diller tamamlanamadi:", str(e)[:100])
    for p in plan:   # her videoda varsayilan dil ABD Ingilizcesi (en-US) olsun
        if dil_yok:
            p["dil_yok"] = True
        elif (p["old"].get("defaultLanguage") or "") in ("", "en") and p["id"] not in state.get("en_us_denendi", []):
            p["dil_ayar"] = True
    plan.sort(key=lambda p: len(p["old"].get("localizations") or {}))   # dili EN AZ olan video once
    if sadece_dil:
        ekle = sum(1 for p in plan if p.get("loc_only"))
        eksik_video = sum(1 for p in plan if not p.get("loc_only") and sum(1 for l in hedef if not _dil_var(l, p["old"].get("localizations", {}))) > EKSIK_TOLERANS)
        yeterli = sum(1 for p in plan if sum(1 for l in hedef if not _dil_var(l, p["old"].get("localizations", {}))) <= EKSIK_TOLERANS)
        if yeterli:
            log(f"✅ {yeterli} videoda diller zaten yeterli: hiç dokunulmadı (zaman kazanıldı).")
        log(f"🌍 Dil planı: {ekle} videoya dil eklenecek, {eksik_video} videoda çeviri ALINAMADI (Gemini limiti/hatası; sonra tekrar dene), "
            f"{sum(1 for p in plan if p.get('dil_ayar'))} videoda varsayılan dil en-US yapılacak.")
    for p in plan:   # son olcum: dil sayisi dahil kalite puani
        if p["new"]:
            kalite_olc(p["new"], p["new"].get("anahtar", ""), len({**p["old"].get("localizations", {}), **p["new"].get("localizations", {})}))
    return plan, bp


def kanal_ceviri_plani(yt, key, state):
    """'Sadece dilleri ekle' kipi icin: kanalin MEVCUT aciklamasini hedef dillere cevirir (aciklamaya dokunmaz)."""
    ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
    desc = ((ch.get("brandingSettings") or {}).get("channel") or {}).get("description", "")
    if len(desc) < 50 or not key:
        return None
    tr = ceviri_toplu([{"id": "kanal", "title": "Enchanted Loops", "description": desc[:1000]}], key, aktif_diller(state)).get("kanal", {})
    return _dogrula_kanal({"localizations": {l: {"title": "Enchanted Loops", "description": v["description"]} for l, v in tr.items()}}, set())


_ATIF_BAS = re.compile(r"(?i)^(music|song|track|soundtrack|audio|\u266a|\U0001F3B5\s*music|m[uü]zik)\b")
_ATIF_DEV = re.compile(r"(?i)^(provided by|license|licen[cs]e|creative commons|source|listen|free download|music promoted|used under|\u00a9|https?://)")


def _atif_blogu(desc):
    """Eski aciklamadaki muzik atif satirlari (Music: ... ve hemen altindaki Provided by/License/link satirlari), AYNEN."""
    out, lines, i = [], (desc or "").splitlines(), 0
    while i < len(lines):
        t = lines[i].strip()
        if _ATIF_BAS.match(t) and len(t) < 300 and not t.lower().startswith("\U0001F3B5 music") and t.lower() != "music":
            if t not in out:
                out.append(t)
            j = i + 1
            while j < len(lines) and j <= i + 3 and lines[j].strip() and _ATIF_DEV.match(lines[j].strip()) and len(lines[j].strip()) < 300:
                if lines[j].strip() not in out:
                    out.append(lines[j].strip())
                j += 1
            i = j
        else:
            i += 1
    return out[:8]


def _hash_adi(f):
    w = re.findall(r"[0-9A-Za-z\u00c0-\u024f]+", f)
    h = "".join(x[:1].upper() + x[1:] for x in w)
    return "#" + h if h and not h.isdigit() and 3 <= len(h) <= 24 else ""


def muzik_arastir(key, state):
    """'muzik_parcalar' ayarindaki her parcayi (satir: [video basligi icerigi |] Parca - Sanatci) internetten arastirir: lisans, atif gerekli mi,
    resmi atif metni. YALNIZ resmi kaynakli (adres bulunan) sonuc kullanilir; dogrulanamazsa UYDURMAZ, uyarir. Sonuc state['muzik_cache']'te saklanir."""
    ham = [x.strip() for x in (ayar(state, "muzik_parcalar") or "").splitlines() if x.strip()]
    cache = state.setdefault("muzik_cache", {})
    sonuc = []
    for ln in ham:
        on, _, parca = ln.rpartition("|")
        parca = parca.strip()
        if not parca:
            continue
        k = norm(parca)
        c = cache.get(k)
        if c is None and key:
            try:
                txt = gemini_arama(
                    "Find the licence and the REQUIRED attribution text for this music track, which is probably from the YouTube Audio Library, "
                    "a Creative Commons library or another royalty-free library: " + json.dumps(parca, ensure_ascii=False) + ". "
                    "Use ONLY official sources (the artist's or library's own page). Reply ONLY JSON: "
                    '{"found": true/false, "license": "...", "attribution_required": true/false, "credit_line": "exact credit text the rights holder asks for", '
                    '"source_url": "official page"}. If you cannot find an official source, found=false. Never guess.', key)
                m = re.search(r"\{.*\}", txt, re.S)
                g = json.loads(m.group(0)) if m else {}
                if g.get("found") and str(g.get("source_url", "")).startswith("http"):
                    c = {"durum": "gerekli" if g.get("attribution_required") else "gerekmez", "lisans": str(g.get("license", ""))[:80],
                         "satir": str(g.get("credit_line", "")).replace("<", "").replace(">", "").strip()[:240], "kaynak": str(g["source_url"])[:200]}
                    if c["durum"] == "gerekli" and not c["satir"]:
                        c = {"durum": "dogrulanamadi"}
                else:
                    c = {"durum": "dogrulanamadi"}
                uyu(GEMINI_ARA)
            except Exception as e:
                log("  ! Muzik arastirilamadi:", parca[:40], str(e)[:80])
                c = None
            if c is not None:
                cache[k] = c
                save_state(state)
        if c is None:
            continue
        sonuc.append({"on": on.strip(), "parca": parca, **c})
        if c["durum"] == "gerekli":
            log(f"  🎵 Atif GEREKLI ({c.get('lisans', '')}): {parca} -> eklenecek")
        elif c["durum"] == "gerekmez":
            log(f"  🎵 Atif gerekmiyor: {parca} ({c.get('lisans', '')})")
        else:
            log(f"  ⚠️ Müzik DOĞRULANAMADI: {parca} -> otomatik atıf EKLENMEDİ. Studio'daki atıf metnini 'Müzik atıf metni' kutusuna kendin yapıştır.")
    return sonuc


def _atif_satirlari(baslik):
    """Bu video icin dogrulanmis atif satirlari (arastirilmis parcalar; 'on' varsa baslikta gecmeli)."""
    try:
        st = load_state()
        out = []
        for ln in (ayar(st, "muzik_parcalar") or "").splitlines():
            on, _, parca = ln.strip().rpartition("|")
            c = (st.get("muzik_cache") or {}).get(norm(parca.strip()))
            if c and c.get("durum") == "gerekli" and c.get("satir") and (not on.strip() or norm(on) in norm(baslik)):
                out.append(c["satir"])
        return out
    except Exception:
        return []


def duzen_aciklama(n, eski, atif_ayar="", kisa=False):
    """TEK DUZEN: govde -> 🎵 Music (atif AYNEN) -> en sonda 1-3 hashtag (hepsi FARKLI konuda, yazim varyanti yok; Shorts'ta #Shorts)."""
    d = n["description"]
    atif = _atif_blogu(eski) or [x.strip() for x in (atif_ayar or "").splitlines() if x.strip()][:6]
    onceki = [h.lstrip("#") for h in re.findall(r"(?<!\w)#\w+", d)]
    d = re.sub(r"(?<!\w)#\w+", "", d)
    kal = {a.lower() for a in atif}
    govde = [ln.rstrip() for ln in d.splitlines()
             if ln.strip().lower() not in kal and ln.strip().lower() not in ("music", "\U0001F3B5 music", "\U0001F3B5 music:")]
    d = re.sub(r"\n{3,}", "\n\n", "\n".join(govde)).strip()
    anahtar = (n.get("anahtar") or "").strip()
    zorunlu = ["Shorts"] if kisa else []
    secili = []
    for h in onceki + _hashtag_adaylari(anahtar, ""):
        if len(secili) >= 3 - len(zorunlu):
            break
        if any(seo_dogrula.ayni_konu(h, x) for x in secili + zorunlu):
            continue
        secili.append(h)
    secili = [("#" + h) for h in (secili or ["cozy"]) + zorunlu]
    kuyruk = ("\n\n\U0001F3B5 Music\n" + "\n".join(atif) if atif else "") + "\n\n" + " ".join(secili)
    n["description"] = (d[:max(200, 4900 - len(kuyruk))].rstrip() + kuyruk).strip()
    tl = [t.lower() for t in n.get("tags", [])]
    for h in secili:   # hashtag konulari etiketlerde de bulunsun (sinirlar: <=25 etiket, <=490 karakter)
        f = h[1:].lower()
        if f not in tl and len(f) <= 30 and len(tl) < 25 and seo_dogrula.etiket_uzunluk(tl + [f]) <= seo_dogrula.ETIKET_MAX_TOPLAM:
            n["tags"].append(f)
            tl.append(f)
    return n


def kisalma_korumasi(p):
    """KANAL KORUMA: yeni aciklama eskisinden belirgin kisaysa UYGULANMAZ; sonra tek duzen (govde, muzik atfi, hashtagler)."""
    n = p.get("new")
    if not n:
        return
    eski = p["old"].get("description", "")
    if len(eski.strip()) >= 400 and len(n["description"].strip()) < 0.7 * len(eski.strip()):
        p["kalite_hata"], p["neden_atla"], p["new"] = ["aciklama eskisinden cok kisa (bilgi kaybi)"], "kalite", None
        log(f"  ! Koruma: aciklama kisaliyordu, DOKUNULMADI: {p['old']['title'][:45]}")
        return
    try:
        atif_ayar = ayar(load_state(), "muzik_atif") or ""
    except Exception:
        atif_ayar = ""
    ek = [x for x in _atif_satirlari(p["old"].get("title", "")) if x.lower() not in atif_ayar.lower()]
    duzen_aciklama(n, eski, (atif_ayar + "\n" + "\n".join(ek)).strip(), kisa=(p.get("min") or 60) < 1)
    try:
        kalite_olc(n, n.get("anahtar", ""), 0)
    except Exception:
        pass


CLAUDE_MESAJ = ("Ekteki kanal_raporu.json dosyasındaki 'talimat' alanına uy. Ekteki küçük resim sayfalarına (sayfa_01.jpg …) bakarak "
                "her videoyu yaz; her videonun 'kucuk_resim' alanı hangi sayfada kaçıncı kare olduğunu söyler. En az 12 dil ekle. "
                "Plan çok büyükse parça parça ver: claude_plani_1.json, claude_plani_2.json … Cevabın sadece JSON dosyaları olsun.")

CLAUDE_TALIMAT = (
    "Bu dosya bir YouTube kanalinin raporudur. Gorev: kanal ayarlarini ve HER videonun basligini, aciklamasini ve "
    "etiketlerini arama (SEO) icin en iyi hale getir. Cikti SADECE su JSON olsun ve 'claude_plani.json' adiyla kaydedilsin: "
    '{"kanal": {"description": "<=1000 karakter", "keywords": "\\"ifade bir\\" \\"ifade iki\\" ... (<=500 karakter)", '
    '"country": "US", "defaultLanguage": "en", "unsubscribedTrailer": "<tanitim video id (opsiyonel)>"}, '
    '"videolar": [{"id": "...", "title": "<=70 karakter, ana anahtar kelime basta, sure yazili", "description": "ilk 150 karakterde '
    'ana anahtar kelime, 2-3 paragraf, sonunda abone ol cagrisi, 1-3 hashtag", "tags": ["8-14 etiket"], "zorla": false}]}. '
    "CEVIRI YAZMA: localizations ekleme, diller programda Gemini tarafindan otomatik eklenecek; sen sadece Ingilizce SEO yaz. Cok video varsa plani parcalara bol (her parca ayri JSON, her birinde en fazla 8 video; kanal bolumu sadece ilkinde). "
    "Her videonun 'kucuk_resim' alani, yuklenen kucuk resim sayfalarindan hangisine ve kacinci kareye baktigini soyler (ornek: sayfa_01.jpg #3): "
    "o resme BAK ve yalniz gercekten gorunen seyi anlat. Aciklama eskisinden KISA olmasin (150-250 kelime), 'music_credits' satirlarini aynen koru. "
    "Kurallar: dogru ol (yalniz mevcut baslik/aciklama/etiketlerin gosterdigi seyi anlat, sahne uydurma), clickbait yok, "
    "marka/karakter adi yok (Disney, Pixar vb.), izlenmesi yuksek videolarin basligina dokunma (zorla:false birak). "
    "Her video icin mevcut seo_puani ve eksikler verilmistir: eksikleri gider."
)


def kanal_saglik(ch, n_video, n_liste, ort_puan):
    """Kanal ayarlarinin kontrol listesi. Donus: [{'ad','tamam','not'}]"""
    b = (ch.get("brandingSettings") or {}).get("channel", {})
    sn = ch.get("snippet", {})
    img = (ch.get("brandingSettings") or {}).get("image", {})
    def it(ad, ok, nt=""):
        return {"ad": ad, "tamam": bool(ok), "not": nt}
    return [
        it("Kanal aciklamasi", len(b.get("description", "")) >= 150, f"{len(b.get('description', ''))} karakter (en az 150)"),
        it("Anahtar kelimeler", len(re.findall(r'"[^"]+"|\S+', b.get("keywords", ""))) >= 5, "en az 5 ifade"),
        it("Ulke", b.get("country") or sn.get("country"), "ayarlanmamis"),
        it("Varsayilan dil", b.get("defaultLanguage") or sn.get("defaultLanguage"), "ayarlanmamis"),
        it("Abone olmayanlara tanitim videosu", b.get("unsubscribedTrailer"), "secilmemis"),
        it("Banner", img.get("bannerExternalUrl"), "yuklenmemis"),
        it("Oynatma listeleri (en az 3)", n_liste >= 3, f"{n_liste} liste"),
        it("Videolarin ortalama SEO puani 80+", ort_puan >= 80, f"ortalama {ort_puan}"),
        it("Yukleme varsayilanlari (kategori, dil, etiket)", False,
           "API ile ayarlanamaz: YouTube Studio > Ayarlar > Yukleme varsayilanlari bolumunu elle doldur"),
    ]


def kanal_raporu_yaz(yt, state, dosya=None, resim=True):
    """Kanalin tum durumunu 'kanal_raporu.json'a yazar; bu dosyayi yapay zekaya (Claude) verirsin, o plani yazar."""
    ch = yt.channels().list(part="snippet,brandingSettings,statistics,contentDetails", mine=True).execute()["items"][0]
    vids = kanal_videolari(yt)
    pls = []
    try:
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        pls = [{"id": x["id"], "title": x.get("snippet", {}).get("title", "")} for x in r.get("items", [])]
    except Exception:
        pass
    rows, puanlar = [], []
    for v in vids:
        sn = v["snippet"]
        pn = seo.video_seo_puani(sn)
        puanlar.append(pn["puan"])
        rows.append({"id": v["id"], "title": sn.get("title", ""), "description": sn.get("description", "")[:2500],
                     "music_credits": _muzik_kredisi(sn.get("description", "")),
                     "tags": sn.get("tags", []), "categoryId": sn.get("categoryId", ""), "defaultLanguage": sn.get("defaultLanguage", ""),
                     "publishedAt": sn.get("publishedAt", ""), "views": int(v.get("statistics", {}).get("viewCount", 0)),
                     "length_minutes": round(iso_dakika(v.get("contentDetails", {}).get("duration")), 1),
                     "seo_puani": pn["puan"], "eksikler": pn["eksik"]})
    ort = round(sum(puanlar) / len(puanlar)) if puanlar else 0
    resim_sayisi = 0
    try:   # kucuk resim sayfalari: Claude videolari GORSUN (6'li numarali sayfalar)
        if not resim:
            raise RuntimeError("atlandi")
        kl = ROOT / "claude_kucuk_resimler"
        kl.mkdir(exist_ok=True)
        for eski in kl.glob("sayfa_*.jpg"):
            eski.unlink()
        for i in range(0, len(rows), 8):
            grup = rows[i:i + 8]
            jpg = _kucuk_resim_sayfasi([{"id": r["id"]} for r in grup])
            if not jpg:
                continue
            ad = f"sayfa_{i // 8 + 1:02d}.jpg"
            (kl / ad).write_bytes(jpg)
            resim_sayisi += 1
            for j, r in enumerate(grup, 1):
                r["kucuk_resim"] = f"{ad} #{j}"
    except Exception as e:
        if resim:
            log("  ! Kucuk resim sayfalari yapilamadi (rapor yine de hazir):", str(e)[:100])
    b = (ch.get("brandingSettings") or {}).get("channel", {})
    rapor = {"talimat": CLAUDE_TALIMAT,
             "kanal": {"id": ch.get("id"), "title": ch.get("snippet", {}).get("title", ""), "description": b.get("description", ""),
                       "keywords": b.get("keywords", ""), "country": b.get("country") or ch.get("snippet", {}).get("country", ""),
                       "defaultLanguage": b.get("defaultLanguage", ""), "unsubscribedTrailer": b.get("unsubscribedTrailer", ""),
                       "abone": ch.get("statistics", {}).get("subscriberCount"), "video_sayisi": len(rows),
                       "toplam_izlenme": ch.get("statistics", {}).get("viewCount")},
             "kanal_tanitimi": "Enchanted Loops: sakin/rahat animasyonlu dongu videolari (ders calisma, uyku, dinlenme), Ingilizce izleyici.",
             "muzik_notu": (ayar(state, "muzik_notu") or ""), "resim_sayfasi": resim_sayisi, "oynatma_listeleri": pls, "kanal_saglik": kanal_saglik(ch, len(rows), len(pls), ort), "videolar": rows}
    f = Path(dosya) if dosya else ROOT / "kanal_raporu.json"
    f.write_text(json.dumps(rapor, ensure_ascii=False, indent=1), encoding="utf-8")
    return f, rapor


def _temiz(x):
    return str(x).replace("<", "").replace(">", "").strip()


def _dogrula_video(g):
    """Yapay zekanin bir video icin yazdigini dogrular. Donus: (sonuc ya da None, neden)."""
    try:
        title, desc = _temiz(g["title"])[:100], _temiz(g["description"])[:4900]
        if not title:
            return None, "baslik bos"
        if len(desc) < 60:
            return None, "aciklama cok kisa"
        if hasbad(title) or hasbad(desc):
            return None, "yasakli marka/karakter adi"
        tags, tot = [], 0
        for t in g.get("tags", []):
            t = _temiz(t)
            if t and not hasbad(t) and len(t) <= 60 and t.lower() not in [x.lower() for x in tags] and tot + len(t) + 1 <= 450:
                tags.append(t)
                tot += len(t) + 1
        if len(tags) < 3:
            return None, "en az 3 etiket gerekir"
        out = {"title": title, "description": desc, "tags": tags}
        kalite_duzelt(out, g.get("primary_keyword") or g.get("anahtar") or "", g.get("kind", "cabin"))
        loc = {}
        for lang, d in (g.get("localizations") or {}).items():
            if isinstance(d, dict) and d.get("title") and d.get("description") and not (hasbad(d["title"]) or hasbad(d["description"])):
                loc[str(lang)[:10]] = {"title": seo.ilk_buyuk(_temiz(d["title"]))[:100], "description": seo.aciklama_duzelt(_temiz(d["description"]))[:4900]}
        if loc:
            out["localizations"] = loc
        return out, ""
    except Exception as e:
        return None, f"bicim hatasi: {e}"


def _dogrula_kanal(k, video_idleri):
    if not isinstance(k, dict):
        return None
    out = {}
    d = _temiz(k.get("description", ""))[:1000]
    if len(d) >= 50 and not hasbad(d):
        out["description"] = d
    kw = _temiz(k.get("keywords", ""))[:500]
    if kw and not hasbad(kw):
        out["keywords"] = kw
    c = str(k.get("country", "")).strip().upper()
    if re.fullmatch(r"[A-Z]{2}", c):
        out["country"] = c
    dl = str(k.get("defaultLanguage", "")).strip()
    if re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]{2,4})?", dl):
        out["defaultLanguage"] = dl
    tr = str(k.get("unsubscribedTrailer", "")).strip()
    if tr and tr in video_idleri:
        out["unsubscribedTrailer"] = tr
    loc = k.get("localizations")
    if isinstance(loc, dict):
        o = {}
        for lang, v in loc.items():
            if isinstance(v, dict) and str(v.get("description", "")).strip() and not hasbad(str(v["description"])):
                o[str(lang)[:10]] = {"title": _temiz(v.get("title") or "Enchanted Loops")[:100],
                                     "description": _temiz(v["description"])[:1000]}
        if o:
            out["localizations"] = o
    return out or None


def plan_ice_aktar(yt, state, dosya=None, esik=300):
    """claude_plani.json'u okuyup onizlemeye hazir plan kurar. Donus: (plan, yedek, kanal_plani)."""
    f = Path(dosya) if dosya else ROOT / "claude_plani.json"
    if not f.exists():
        raise Hata("claude_plani.json bulunamadi. Once planı panelden yükle.")
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        raise Hata("claude_plani.json okunamadi: dosya bozuk. Claude'dan planı tekrar iste.")
    gelen = {x["id"]: x for x in data.get("videolar", []) if isinstance(x, dict) and x.get("id")}
    plan, bp = _plan_iskeleti(yt, state)
    # (kanalin en cok izlenen %25 koruma kurali KALDIRILDI: islenmis videolar kilit ile korunur)
    n_ok = 0
    for p in plan:
        g = gelen.get(p["id"])
        if not g:
            continue
        if p["views"] >= esik and not g.get("zorla"):
            log(f"  - Yuksek izlenme ({p['views']}), dokunulmadi: {p['old']['title'][:50]}")
            continue
        v, neden = _dogrula_video(g)
        if v:
            p["new"] = v
            kisalma_korumasi(p)
            if not p["new"]:
                continue
            n_ok += 1
        else:
            log(f"  ! Plandaki video atlandi ({neden}): {p['old']['title'][:50]}")
    kanal = _dogrula_kanal(data.get("kanal"), {p["id"] for p in plan})
    log(f"Plan okundu: {n_ok} video, kanal ayari: {'var' if kanal else 'yok'}.")
    return plan, bp, kanal


def ceviri_tamamla(plan, key, state):
    """CLAUDE yolu icin: SEO'yu Claude yazdi (Ingilizce), CEVIRILERI Gemini yapar. Yeniden yazilan videolar: tum hedef diller;
    digerleri: yalniz eksik diller (metne dokunulmaz). Donus: eklenen video sayisi."""
    hedef = aktif_diller(state)
    if not key or not hedef:
        return 0
    n = 0
    try:
        yeni = [p for p in plan if p.get("new") and len(p["new"].get("localizations", {})) < min(MIN_DIL, len(hedef))]
        tr = ceviri_toplu([{"id": p["id"], "title": p["new"]["title"], "description": p["new"]["description"][:1200]}
                           for p in yeni], key, hedef) if yeni else {}
        for p in yeni:
            if tr.get(p["id"]):
                p["new"]["localizations"] = {**p["new"].get("localizations", {}), **tr[p["id"]]}
                n += 1
    except Exception as e:
        log("! Ceviri (yeni yazilanlar) yapilamadi:", str(e)[:100])
    try:
        gruplar = {}
        for p in plan:
            if p.get("new"):
                continue
            eksik = tuple(l for l in hedef if not _dil_var(l, p["old"].get("localizations", {})))
            if len(eksik) > EKSIK_TOLERANS:
                gruplar.setdefault(eksik, []).append(p)
        for eksik, ps in gruplar.items():
            tr = ceviri_toplu([{"id": p["id"], "title": p["old"]["title"], "description": p["old"]["description"][:1200]}
                               for p in ps], key, {l: hedef[l] for l in eksik})
            for p in ps:
                if tr.get(p["id"]):
                    p["loc_only"] = tr[p["id"]]
                    n += 1
    except Exception as e:
        log("! Eksik diller tamamlanamadi:", str(e)[:100])
    for p in plan:
        if p.get("new"):
            kalite_olc(p["new"], p["new"].get("anahtar", ""), len({**p["old"].get("localizations", {}), **p["new"].get("localizations", {})}))
    return n


def kanal_ai_plani(basliklar, key, state=None, diller=None):
    """Kanal aciklamasi ve anahtar kelimeleri yapay zekayla yazar (gercek video basliklarina bakarak). Donus: kanal plani dict."""
    banka = kelime_bankasi(anahtar_istihbarat(key, state)) if state is not None else []
    p = ("Write the YouTube channel settings for 'Enchanted Loops': cozy animated ambient loop videos for studying, sleeping and "
         "relaxing, English-speaking audience. These are real titles of videos on the channel (write only about what the channel "
         "really publishes): " + json.dumps(basliklar[:15], ensure_ascii=False)
         + (". KEYWORD BANK = real search demand (YouTube autocomplete + current trends); use the 8-12 phrases that fit this channel "
            "best in the keywords and weave the top ones into the description: " + json.dumps(banka[:50], ensure_ascii=False) if banka else "")
         + ". Return ONLY JSON: "
         '{"description": "max 900 chars; the FIRST 150 characters hold the main search keywords and who it is for; short '
         'paragraphs; say visuals are made with AI-assisted tools; no subscriber counts, no upload-day promises, no hashtags", '
         '"keywords": "8-12 search phrases, each wrapped in double quotes and separated by spaces, max 480 chars"}. '
         "No brand or character names.")
    g = gemini_json(p, key)
    out = _dogrula_kanal({"description": g.get("description", ""), "keywords": g.get("keywords", ""), "defaultLanguage": "en"}, set())
    if not out or "description" not in out:
        raise Hata("Yapay zeka kanal aciklamasini yazamadi")
    if state is not None:   # kanal aciklamasi tum dillerde
        try:
            tr = ceviri_toplu([{"id": "kanal", "title": "Enchanted Loops", "description": out["description"]}], key,
                              diller or aktif_diller(state)).get("kanal", {})
            loc = _dogrula_kanal({"description": out["description"], "localizations": {
                l: {"title": "Enchanted Loops", "description": v["description"]} for l, v in tr.items()}}, set())
            if loc and loc.get("localizations"):
                out["localizations"] = loc["localizations"]
        except Exception as e:
            log("  ! Kanal aciklamasi cevrilemedi:", str(e)[:100])
    return out


def kanal_guncelle(yt, kanal, state):
    """Kanal aciklamasi, anahtar kelimeler, ulke, dil ve tanitim videosunu gunceller. Donus: guncellenen alan listesi."""
    if not kanal:
        return []
    ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
    b = ch["brandingSettings"]
    c = b.setdefault("channel", {})
    alanlar = [k for k in ("description", "keywords", "country", "defaultLanguage", "unsubscribedTrailer") if kanal.get(k)]
    for k in alanlar:
        c[k] = kanal[k]
    if kanal.get("localizations") and not c.get("defaultLanguage"):
        c["defaultLanguage"] = "en"   # cevirilerin calismasi icin varsayilan dil sart
    try:
        yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": b}).execute()
    except Exception as e:
        # bazi alanlar reddedilirse ana ikisiyle tekrar dene
        for k in ("unsubscribedTrailer", "country"):
            c.pop(k, None)
        try:
            yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": b}).execute()
            alanlar = [k for k in alanlar if k not in ("unsubscribedTrailer", "country")]
            log("  ! Ulke/tanitim videosu API tarafindan reddedildi, onlari Studio'dan elle ayarla:", anlasilir(e)[:100])
        except Exception as e2:
            log("  ! Kanal ayarlari yazilamadi:", anlasilir(e2)[:150])
            return []
    if kanal.get("localizations"):
        try:
            loc = dil_suz(yt, kanal["localizations"])
            yt.channels().update(part="localizations", body={"id": ch["id"], "localizations": loc}).execute()
            alanlar.append(f"kanal aciklamasi {len(loc)} dilde")
        except Exception as e:
            log("  ! Kanal cevirileri yazilamadi (Studio > Ozellestirme'den eklenebilir):", anlasilir(e)[:100])
    state["branding_ok"] = True
    save_state(state)
    log("  ✓ Kanal ayarlari guncellendi: " + ", ".join(alanlar))
    return alanlar


def _kanal_yedek_yaz(yt):
    BACKUP.mkdir(exist_ok=True)
    ch = yt.channels().list(part="brandingSettings,localizations", mine=True).execute()["items"][0]
    c = (ch.get("brandingSettings") or {}).get("channel") or {}
    d = {k: c.get(k) for k in ("description", "keywords", "defaultLanguage", "country", "unsubscribedTrailer")}
    d["localizations"] = ch.get("localizations", {})
    f = BACKUP / f"kanal_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return f


def kanal_incele(yt, state, key):
    """KANAL AYARI - ANALIZ (YouTube'a HICBIR SEY yazmaz): para kazandiran ulkelerin dilleri secilir, aciklama + anahtar kelime + cok dilli plan hazirlanir."""
    import dil_motor
    if not key:
        raise Hata("Kanal ayarı için Gemini anahtarı gerekir (Ayarlar).")
    try:
        d, _ = dil_motor.ulke_dagilimi()
        if d:
            state["ulke_dagilimi"] = {"t": time.time(), "d": d}
            save_state(state)
    except Exception:
        pass
    kodlar = dil_motor.akilli_liste(state, ALL_LANGS, 45, esik=0.002, en_az=16)
    diller = {c: ALL_LANGS[c] for c in kodlar}
    log(f"🌍 Kanal için {len(diller)} dil seçildi (para skoruna göre): " + ", ".join(diller.values()))
    top = sorted([v for v in kanal_videolari(yt) if v.get("snippet")], key=lambda v: -int((v.get("statistics") or {}).get("viewCount") or 0))
    plan = kanal_ai_plani([v["snippet"].get("title", "") for v in top], key, state, diller=diller)
    marka = "Enchanted Loops"   # marka aramasi ("enchanted loops") icin: ad aciklamanin ilk 150 karakterinde ve ilk anahtar kelime olsun
    if marka.lower() not in (plan.get("description") or "")[:150].lower():
        plan["description"] = (f"{marka} (@EnchantedLoopsTV) — " + (plan.get("description") or ""))[:1000]
    kw = plan.get("keywords") or ""
    for m_ in ('"Enchanted Loops"', "EnchantedLoopsTV", '"Enchanted Loops TV"'):
        if m_.strip('"').lower() not in kw.lower():
            kw = (m_ + " " + kw)
    plan["keywords"] = kw[:490]
    return {"plan": plan, "diller": list(diller.values()), "kodlar": list(diller)}


def kanal_uygula(yt, state, hazir):
    """KANAL AYARI - UYGULA: yedek alir, yazar, tekrar okuyup dogrular. Geri alma: kanal_geri_al()."""
    plan = hazir["plan"]
    yedek = _kanal_yedek_yaz(yt)
    log(f"💾 Yedek alındı: {yedek.name}")
    alan = kanal_guncelle(yt, plan, state)
    if not alan:
        raise Hata("Kanal ayarları yazılamadı; hiçbir şey değişmedi. Kaydı kopyalayıp bana gönder.")
    ch = yt.channels().list(part="brandingSettings,localizations", mine=True).execute()["items"][0]
    dogru = ((ch.get("brandingSettings") or {}).get("channel") or {}).get("description", "")[:200] == plan["description"][:200]
    n = len(ch.get("localizations", {}))
    log(f"✅ Kanal ayarı bitti: açıklama + anahtar kelimeler, {n} dilde çeviri. Doğrulama: {'tamam' if dogru else 'FARKLI (YouTube biraz değiştirmiş olabilir)'}")
    return {"alan": alan, "dil": n, "yedek": yedek.name}


def kanal_tek(yt, state, key):
    """Tek dugme (analiz + uygula birlikte). Panelde artik ayri ayri: kanal_incele -> kanal_uygula -> kanal_geri_al."""
    return kanal_uygula(yt, state, kanal_incele(yt, state, key))


def kanal_geri_al(yt):
    """Son kanal ayari yedegini geri yukler (kanal_*.json). Geri alinan yedek .geri_alindi olur: tekrar basarsan bir oncekine doner."""
    fs = sorted(BACKUP.glob("kanal_*.json")) if BACKUP.exists() else []
    if not fs:
        raise Hata("Geri alınacak kanal yedeği yok.")
    f = fs[-1]
    o = json.loads(f.read_text(encoding="utf-8"))
    ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
    b = ch["brandingSettings"]
    c = b.setdefault("channel", {})
    for k in ("description", "keywords", "defaultLanguage"):
        if o.get(k) is not None:
            c[k] = o[k]
    yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": b}).execute()
    try:
        yt.channels().update(part="localizations", body={"id": ch["id"], "localizations": o.get("localizations") or {}}).execute()
    except Exception as e:
        log("  ! Kanal çevirileri geri yazılamadı:", anlasilir(e)[:100])
    f.rename(f.with_suffix(".geri_alindi"))
    log(f"↩️ Kanal ayarı geri alındı ({f.name}).")
    return f.name


def seo_puan_cifti(p):
    """Bir plan satiri icin (eski_puan, yeni_puan); hata olursa (None, None)."""
    try:
        o = p["old"]
        a = seo.video_seo_puani(o)["puan"]
        n = p.get("new")
        b = None
        if n:
            b = seo.video_seo_puani({"title": n["title"], "description": n["description"], "tags": n["tags"],
                                     "categoryId": o.get("categoryId"), "defaultLanguage": o.get("defaultLanguage") or "en",
                                     "defaultAudioLanguage": o.get("defaultAudioLanguage") or "en"})["puan"]
        return a, b
    except Exception:
        return None, None


def _kanal_onizleme(kanal):
    import html
    if not kanal:
        return ""
    ad = {"description": "Kanal açıklaması", "keywords": "Anahtar kelimeler", "country": "Ülke",
          "defaultLanguage": "Varsayılan dil", "unsubscribedTrailer": "Tanıtım videosu (id)"}
    r = "".join(f"<tr><td><b>{ad[k]}</b></td><td>{html.escape(str(v))}</td></tr>" for k, v in kanal.items() if k in ad)
    if kanal.get("localizations"):
        r += f"<tr><td><b>Kanal açıklaması çevirileri</b></td><td>{len(kanal['localizations'])} dil: {', '.join(sorted(kanal['localizations']))}</td></tr>"
    return "<h3>Kanal ayarları (onaylarsan uygulanır)</h3><table>" + r + "</table><br>"


GIZLILIK_AD = {"public": "🌐 Herkese açık", "unlisted": "🔗 Liste dışı", "private": "🔒 Gizli", "zamanli": "⏰ Zamanlı"}


def plan_ozeti(plan, kanal=None):
    """Planin olculebilir ozeti: kac video yeniden yazilacak/dil alacak/dokunulmayacak (nedeniyle), SEO puani, kalite, dil, durum, kanal."""
    yaz = [p for p in plan if p["new"]]
    sadece = [p for p in plan if not p["new"] and p.get("loc_only")]
    eski, yeni, dil, kal = [], [], [], []
    for p in yaz:
        a, b = seo_puan_cifti(p)
        if a is not None:
            eski.append(a)
        if b is not None:
            yeni.append(b)
        if p["new"].get("kalite"):
            kal.append(p["new"]["kalite"]["puan"])
    for p in plan:   # HER videonun etkin dil sayisi (eski + yeni + eklenecek)
        ek = (p["new"] or {}).get("localizations") or p.get("loc_only") or {}
        dil.append(len({**p["old"].get("localizations", {}), **ek}))
    ort = lambda l: round(sum(l) / len(l)) if l else 0
    kanal = kanal or {}
    say = lambda n: sum(1 for p in plan if p.get("neden_atla") == n)
    durum = lambda g: sum(1 for p in plan if p.get("gizlilik") == g)
    return {"toplam": len(plan), "degisen": len(yaz), "sadece_dil": len(sadece), "puan_eski": ort(eski), "puan_yeni": ort(yeni),
            "kalite_ort": ort(kal), "dil_ort": round(sum(dil) / len(dil), 1) if dil else 0, "dil_min": min(dil) if dil else 0,
            "dil_az": sum(1 for x in dil if x < MIN_DIL), "dil_tam": sum(1 for x in dil if x >= 33), "kanal_dil": len(kanal.get("localizations", {})),
            "kanal_alan": sorted(k for k in kanal if k != "localizations"),
            "atla_izlenme": say("izlenme"), "atla_ayni": say("ayni"), "atla_konu": say("konu"), "atla_kalite": say("kalite"),
            "gizli": durum("private"), "listedisi": durum("unlisted"), "zamanli": durum("zamanli")}


def onizleme_yaz(plan, kanal=None, ist=None):
    import html
    H = html.escape
    rows = []
    for p in plan:
        n, eski_dil = p["new"], len(p["old"].get("localizations", {}))
        a, b = seo_puan_cifti(p)
        sp = "-" if a is None else (f"{a}" if b is None else f"{a} → {b}")
        gz = GIZLILIK_AD.get(p.get("gizlilik"), "")
        if n:
            nd = len({**p["old"].get("localizations", {}), **n.get("localizations", {})})
            k = n.get("kalite") or {}
            kl = f"{k.get('puan', '-')}/100" + "".join(f"<br><small>✗ {H(x['ad'])}</small>" for x in k.get("kontroller", []) if not x["tamam"])
            rows.append(f"<tr><td>{p['views']}<br><small>{gz}</small></td><td>✍️ Yeniden yazılacak<br><small>{'yapay zekâ' if p.get('kaynak') == 'ai' else 'akıllı şablon'}</small></td>"
                        f"<td>{sp}</td><td>{kl}</td><td>{eski_dil} → {nd}</td><td><b>Eski:</b> {H(p['old']['title'])}<br><b>Yeni:</b> {H(n['title'])}</td>"
                        f"<td><b>{H(n.get('anahtar', '-'))}</b><br><small>{H(n.get('neden', ''))}</small></td>"
                        f"<td><small>{H(n['description'][:260])}…</small></td><td><small>{H(', '.join(n['tags'][:8]))}</small></td></tr>")
        elif p.get("loc_only"):
            nd = len({**p["old"].get("localizations", {}), **p["loc_only"]})
            rows.append(f"<tr><td>{p['views']}<br><small>{gz}</small></td><td>🌍 Sadece dil eklenecek<br><small>metne dokunulmaz</small></td><td>{sp}</td><td>-</td>"
                        f"<td>{eski_dil} → {nd}</td><td>{H(p['old']['title'])}</td><td>-</td><td colspan=2>Başlık ve açıklama aynen kalır."
                        + (("<br><b>⚠️ KALİTE KAPISINI GEÇEMEDİ, yeniden yazım riske atılmadı:</b> " + H("; ".join(p.get("kalite_hata", []))))
                           if p.get("neden_atla") == "kalite" else "") + "</td></tr>")
        else:
            neden = {"izlenme": "izlenmesi yüksek, korunuyor", "ayni": "yapay zekâ da mevcut hali en iyi buldu", "konu": "konusu anlaşılamadı",
                     "kalite": "⚠️ KALİTE KAPISINI GEÇEMEDİ, riske atılmadı: " + "; ".join(p.get("kalite_hata", []))}.get(p.get("neden_atla"), "değişiklik gerekmedi")
            rows.append(f"<tr style='opacity:.65'><td>{p['views']}<br><small>{gz}</small></td><td>⏸ Dokunulmayacak</td><td>{sp}</td><td>-</td><td>{eski_dil}</td>"
                        f"<td>{H(p['old']['title'])}</td><td colspan=3>{H(neden)}</td></tr>")
    o = plan_ozeti(plan, kanal)
    uyari = (f"<p style='background:#ffe9b5;padding:8px'>⚠️ {o['dil_az']} videoda {MIN_DIL} dilden az çeviri olacak. "
             "Yapay zekâ anahtarı eklersen (Kurulum) tüm videolara tüm diller eklenir.</p>") if o["dil_az"] else ""
    kalite_u = (f"<p style='background:#ffe9b5;padding:8px'>⚠️ {o['atla_kalite']} video kalite kapısını geçemedi; riske atılmadı, hiçbir şey değişmeyecek.</p>"
                if o["atla_kalite"] else "")
    ozet = (f"<table><tr><td><b>Toplam video</b></td><td>{o['toplam']} (herkese açık {o['toplam'] - o['gizli'] - o['listedisi'] - o['zamanli']}, "
            f"liste dışı {o['listedisi']}, gizli {o['gizli']}, zamanlı {o['zamanli']})</td></tr>"
            f"<tr><td><b>✍️ Başlık/açıklama/etiket yeniden yazılacak</b></td><td>{o['degisen']}</td></tr>"
            f"<tr><td><b>🌍 Sadece dil eklenecek</b></td><td>{o['sadece_dil']}</td></tr>"
            f"<tr><td><b>⏸ Dokunulmayacak</b></td><td>izlenme yüksek: {o['atla_izlenme']} · zaten iyi: {o['atla_ayni']} · konu anlaşılamadı: {o['atla_konu']} · kalite kapısı: {o['atla_kalite']}</td></tr>"
            f"<tr><td><b>SEO puanı / kalite kontrolü (yazılanlar)</b></td><td>{o['puan_eski']} → {o['puan_yeni']} · kalite kontrolü ortalama {o['kalite_ort']}/100</td></tr>"
            f"<tr><td><b>Video başına dil (tüm videolar)</b></td><td>ortalama {o['dil_ort']}, en az {o['dil_min']}</td></tr>"
            f"<tr><td><b>Kanal</b></td><td>{', '.join(o['kanal_alan']) or '-'}"
            f"{' + ' + str(o['kanal_dil']) + ' dilde kanal açıklaması' if o['kanal_dil'] else ''}</td></tr></table>")
    ist_html = ""
    if ist and (ist.get("trendler") or ist.get("oneriler")):
        ist_html = ("<h3>Anahtar kelime araştırması (gerçek arama talebi)</h3><p><b>Güncel trendler:</b> "
                    + H(", ".join((ist.get("trendler") or [])[:20]) or "-") + "</p><p><b>En çok aranan ifadeler:</b> "
                    + H(", ".join((ist.get("oneriler") or [])[:30])) + "</p>")
    PREVIEW.write_text(
        "<meta charset='utf-8'><title>Önizleme</title><style>body{font:14px system-ui;margin:20px}"
        "td,th{border:1px solid #ccc;padding:6px;vertical-align:top}table{border-collapse:collapse;margin:8px 0}</style>"
        "<h2>Optimizasyon önizlemesi (hiçbir şey henüz değişmedi)</h2>" + ozet + uyari + kalite_u + ist_html + _kanal_onizleme(kanal)
        + "<table><tr><th>İzlenme / durum</th><th>Ne yapılacak</th><th>SEO</th><th>Kalite</th><th>Dil</th><th>Başlık</th>"
        "<th>Ana anahtar kelime / neden</th><th>Açıklama</th><th>Etiketler</th></tr>" + "".join(rows) + "</table>", encoding="utf-8")


def _snippet_body(vid, d, cat, lang, loc=None, bos_dil=False):
    b = {"id": vid, "snippet": {"title": d["title"], "description": d["description"], "tags": d["tags"],
                                "categoryId": cat, "defaultLanguage": lang or "en"}}
    if bos_dil and not lang:   # 'diller haric' modu: dile dokunma
        b["snippet"].pop("defaultLanguage")
    if loc is not None:
        b["localizations"] = loc
    return b


def _zamanla(yt, p, state):
    """Gizli ve hic zamanlanmamis videoyu bir sonraki en iyi yayin saatine zamanlar (gunde en fazla 1)."""
    slot = sonraki_slot(state)
    st = {k: p.get("durum", {})[k] for k in ("embeddable", "publicStatsViewable", "license") if k in p.get("durum", {})}
    st.update({"privacyStatus": "private", "publishAt": slot.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
               "selfDeclaredMadeForKids": False})
    yt.videos().update(part="status", body={"id": p["id"], "status": st}).execute()
    state["last_slot"] = slot.isoformat()
    save_state(state)
    return slot


def optimize_uygula(yt, plan, state, sadece=None, haric=None, zamanla=False):
    """sadece/haric: video id kumeleri ('once 1 video dene' ve 'kalanini uygula' icin). zamanla: gizli+zamanlanmamis videolari zamanla."""
    if sadece is None:
        kanal_ayarla(yt, state)
    pls = state.get("playlists", {})
    var = {}
    for k, pid in pls.items():
        ids, tok = set(), None
        try:
            while True:
                r = yt.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50, pageToken=tok).execute()
                ids |= {i["contentDetails"]["videoId"] for i in r.get("items", [])}
                tok = r.get("nextPageToken")
                if not tok:
                    break
        except Exception:
            pass
        var[k] = ids
    ok, surumler, basarisiz, zamanlandi = 0, {}, 0, 0
    OTURUM[0] = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    _tp = [p for p in plan if not ((sadece is not None and p["id"] not in sadece) or (haric and p["id"] in haric))
           and (p["new"] or p.get("loc_only") or p.get("dil_ayar"))]
    ilerle("Videolar YouTube'a yazılıyor", len(_tp), 5)
    _sira = 0
    for p in plan:
        if (sadece is not None and p["id"] not in sadece) or (haric and p["id"] in haric):
            continue
        if p["new"] and kilit.kilitli_mi(p["id"]):   # KILIT: islenmis videonun metni degismez (yalniz --yeniden-optimize acar)
            log(f"  🔒 Kilitli, metne dokunulmadı: {p['old']['title'][:50]}")
            p["new"] = None
        if not p["new"] and not p.get("loc_only") and not p.get("dil_ayar"):
            continue
        ilerle_sira(_sira)
        _sira += 1
        try:
            o = p["old"]
            if p["new"]:
                d, yeni_loc = p["new"], p["new"].get("localizations", {})
            else:   # sadece dil tamamlama: metin AYNEN kalir
                d, yeni_loc = {"title": o["title"], "description": o["description"], "tags": o.get("tags", [])}, (p.get("loc_only") or {})
            dk = bool(p.get("dil_yok"))   # diller haric: ceviri ve dil alanlarina hic dokunulmaz
            loc = None if dk else dil_suz(yt, {**o.get("localizations", {}), **yeni_loc}, koru=set(o.get("localizations", {})))
            _yazma_yedegi(yt, p["id"], o)   # her yazmadan ONCE eski deger yedek/ altina
            surum = _guncelle_snippet(yt, p["id"], d, o["categoryId"], o["defaultLanguage"], loc or None, sart=not p["new"], dil_koru=dk)
            dogru = True
            if p["new"]:   # yazinca videoyu tekrar oku ve dogrula
                dogru = _dogrula_yazim(yt, p["id"], d)
                if not dogru:
                    log(f"  ⚠️ Yazıldı ama tekrar okununca doğrulanamadı (kilitlenmedi, 'inceleme bekliyor'): {d['title'][:50]}")
            pl = pls.get(p["kind"])
            if pl and p["id"] not in var.get(p["kind"], set()):
                try:
                    yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pl, "resourceId": {
                        "kind": "youtube#video", "videoId": p["id"]}}}).execute()
                except Exception:
                    pass
            ok += 1
            if p["new"]:
                defter_yaz(state, "seo", p["id"], seo_parmak(d), deneme=p.get("revize_deneme", 0) + 1)
                kilit.isle_kaydet(p["id"], "sablon" if p.get("kaynak") == "sablon" else ("yeniden" if kilit.durum(p["id"]) == "acik" else "ai"), dogru)
            if "en-US" in surum:
                state.setdefault("en_us_denendi", [])
                if p["id"] not in state["en_us_denendi"]:
                    state["en_us_denendi"].append(p["id"])
            state.setdefault("islenen", [])
            if p["id"] not in state["islenen"] and (not p["new"] or (p.get("kaynak") != "sablon" and dogru)):
                state["islenen"].append(p["id"])
            save_state(state)   # ilerleme her basarida kaydedilir (kota dolarsa kaldigi yerden devam)
            surumler[surum] = surumler.get(surum, 0) + 1
            etiket = "" if surum.startswith("tam") else f" [kismen: {surum}]"
            log(f"  ✓ {d['title'][:70]}{etiket}")
        except Exception as e:
            basarisiz += 1
            m = anlasilir(e)
            log("  ! Atlandi:", m[:150])
            log("    ayrinti:", _hata_metni(e)[:500])
            if "limiti" in m:
                KOTA["dolu"] = time.time()
            if "KAPALI" in m or "limiti" in m or "izni yetersiz" in m:
                break
    if zamanla:   # SEO'dan bagimsiz: gizli ve zamanlanmamis videolar
        for p in plan:
            if (sadece is not None and p["id"] not in sadece) or p.get("gizlilik") != "private":   # haric'e BAKMA: deneme videosu da zamanlansin
                continue
            try:
                slot = _zamanla(yt, p, state)
                zamanlandi += 1
                log(f"  ⏰ Zamanlandi: {p['old']['title'][:50]} -> {slot:%d.%m.%Y %H:%M} UTC")
            except Exception as e:
                log("  ! Zamanlanamadi:", anlasilir(e)[:120])
    state["son_uygulama"] = {"ok": ok, "hata": basarisiz, "surumler": surumler, "zamanlandi": zamanlandi}
    save_state(state)
    ozet = ", ".join(f"{n} {ad}" for ad, n in surumler.items())
    log(f"{ok} video guncellendi" + (f" ({ozet})" if ozet else "") + (f", {zamanlandi} video zamanlandi" if zamanlandi else "")
        + (f", {basarisiz} video YouTube'dan hata aldi (ayrintilar yukarida)" if basarisiz else "") + ". Geri almak istersen 'Geri al'a bas.")
    return ok


OTURUM = [dt.datetime.now().strftime("%Y%m%d_%H%M%S")]
_YEDEK_ALAN = ("title", "description", "tags", "categoryId", "defaultLanguage", "localizations")


def _yazma_yedegi(yt, vid, o):
    """Her yazmadan ONCE videonun o anki degerini yedek/yazma_<oturum>_<id>.json olarak kaydeder (geri alma: --geri-al).
    Yedek yazilamazsa istisna firlar: o video YAZILMAZ."""
    BACKUP.mkdir(exist_ok=True)
    try:
        r = yt.videos().list(part="snippet,localizations", id=vid).execute()["items"][0]
        sn = r["snippet"]
        guncel = {"title": sn.get("title", ""), "description": sn.get("description", ""), "tags": sn.get("tags", []),
                  "categoryId": sn.get("categoryId", o.get("categoryId", "24")), "defaultLanguage": sn.get("defaultLanguage"),
                  "localizations": r.get("localizations", {})}
    except Exception:
        guncel = {k: o.get(k) for k in _YEDEK_ALAN}   # okunamazsa plan anindaki deger
    guncel["kilit_onceki"] = kilit.durum(vid)
    (BACKUP / f"yazma_{OTURUM[0]}_{vid}.json").write_text(json.dumps(guncel, ensure_ascii=False, indent=1), encoding="utf-8")


def _dogrula_yazim(yt, vid, d):
    """Yazdiktan sonra videoyu tekrar okur: baslik, aciklamanin basi ve etiketler yazdigimizla ayni mi?"""
    try:
        sn = yt.videos().list(part="snippet", id=vid).execute()["items"][0]["snippet"]
    except Exception:
        return False

    def n(x):
        return re.sub(r"\s+", " ", str(x)).strip()
    if n(sn.get("title", "")) != n(d["title"]) or n(sn.get("description", ""))[:400] != n(d["description"])[:400]:
        return False
    return sorted(t.lower() for t in sn.get("tags", [])) == sorted(t.lower() for t in d.get("tags", []))


def geri_al_cli(yt, hedef=None):
    """--geri-al [VIDEO_ID]: hedef yoksa SON yazma oturumunun tum videolari, video id verilirse o videonun en son yedegi geri yuklenir."""
    fs = sorted(BACKUP.glob("yazma_*.json")) if BACKUP.exists() else []
    if hedef and hedef != "son":
        fs = [f for f in fs if f.stem.endswith("_" + hedef)][-1:]
    elif fs:
        son = re.match(r"yazma_(\d{8}_\d{6})_", fs[-1].name).group(1)
        fs = [f for f in fs if f.name.startswith(f"yazma_{son}_")]
    if not fs:
        raise Hata("Geri alınacak yazma yedeği bulunamadı (yedek/yazma_*.json).")
    n = 0
    for f in fs:
        vid = f.stem.split("_", 3)[-1]
        o = json.loads(f.read_text(encoding="utf-8"))
        try:
            _guncelle_snippet(yt, vid, o, o.get("categoryId", "24"), o.get("defaultLanguage"), o.get("localizations", {}))
            (kilit.isle_kaydet(vid, "geri_alindi") if o.get("kilit_onceki") == "kilitli" else kilit.ac(vid))
            n += 1
            log(f"  ↩️ Geri alındı: {vid} ({f.name})")
        except Exception as e:
            log("  ! Geri alınamadı:", vid, anlasilir(e)[:120])
            if "limiti" in anlasilir(e):
                break
    log(f"{n}/{len(fs)} video geri alındı.")
    return n


def cli(argv=None):
    """Komut satiri: python makine.py --yeniden-optimize ID [ID...]   |   python makine.py --geri-al [VIDEO_ID]"""
    import argparse
    ap = argparse.ArgumentParser(prog="makine.py", description="Enchanted Loops makine komutlari")
    ap.add_argument("--yeniden-optimize", nargs="+", metavar="VIDEO_ID", help="KILITLI videonun kilidini acar ve yeniden optimize eder")
    ap.add_argument("--geri-al", nargs="?", const="son", metavar="VIDEO_ID", help="son yazma oturumunu (ya da tek videoyu) yedekten geri yukler")
    a, _ = ap.parse_known_args(argv)
    if not (a.geri_al or a.yeniden_optimize):
        ap.print_help()
        return 0
    global _cb
    _cb = print
    ISCI_TID[0] = threading.get_ident()
    yt = youtube()
    if not yt:
        print("Google hesabına bağlı değilsin: önce panelde 'Google'a bağlan'.")
        return 2
    if a.geri_al:
        geri_al_cli(yt, a.geri_al)
        return 0
    if a.yeniden_optimize:
        ids = [i for i in a.yeniden_optimize if re.fullmatch(r"[A-Za-z0-9_-]{6,20}", i)]
        if not ids:
            print("Geçerli video kimliği yok.")
            return 2
        for i in ids:
            kilit.ac(i)
        KAPSAM.update({"mod": "ids", "ids": ids, "zorla": False})
        st = load_state()
        plan, _bp = optimize_plan(yt, st, gemini_key(), esik=10 ** 9)
        optimize_uygula(yt, plan, st, sadece=set(ids))
        for i in ids:
            print(f"{i}: {kilit.durum(i)}")
        return 0
    ap.print_help()
    return 0


def geri_yukle(yt):
    fs = sorted(BACKUP.glob("yedek_*.json")) if BACKUP.exists() else []
    if not fs:
        raise Hata("Yedek bulunamadi.")
    data = json.loads(fs[-1].read_text(encoding="utf-8"))
    n = 0
    for vid, o in data.items():
        try:
            _guncelle_snippet(yt, vid, o, o.get("categoryId", "24"), o.get("defaultLanguage"), o.get("localizations", {}))
            n += 1
        except Exception as e:
            log("  ! Geri yuklenemedi:", vid, anlasilir(e)[:100])
    log(f"{n} video eski haline dondu ({fs[-1].name}).")
    kf = BACKUP / fs[-1].name.replace("yedek_", "kanal_")
    ks = [kf] if kf.exists() else []
    if ks:   # kanal ayarlarini da geri al
        try:
            eski = json.loads(ks[-1].read_text(encoding="utf-8"))
            ch = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0]
            b = ch["brandingSettings"]
            c = b.setdefault("channel", {})
            eski_loc = eski.pop("_localizations", None)
            for k, v in eski.items():
                if v is None:
                    c.pop(k, None)
                else:
                    c[k] = v
            yt.channels().update(part="brandingSettings", body={"id": ch["id"], "brandingSettings": b}).execute()
            if eski_loc is not None:
                try:
                    yt.channels().update(part="localizations", body={"id": ch["id"], "localizations": eski_loc}).execute()
                except Exception as e2:
                    log("  ! Kanal cevirileri geri alinamadi:", anlasilir(e2)[:100])
            ks[-1].rename(ks[-1].with_suffix(".geri_alindi"))
            log("Kanal ayarlari da eski haline dondu.")
        except Exception as e:
            log("  ! Kanal ayarlari geri alinamadi:", anlasilir(e)[:120])


if __name__ == "__main__":
    sys.modules.setdefault("makine", sys.modules["__main__"])
    sys.exit(cli())
