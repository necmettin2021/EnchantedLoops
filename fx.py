"""Tek bir gorselden kusursuz dongulu hareketli video uretir (yagmur, kar, buhar, ates titremesi, atesbocegi...).
Yapay zeka video modeli gerekmez; GPU gerekmez. Tum hareketler tam sayi devirli oldugundan son kare ilk kareye baglanir."""
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H, FPS = 1920, 1080, 30
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EFFECT_NAMES = ("rain", "snow", "steam", "fire", "fireflies", "dust", "stars", "mist")
DEFAULT_EFFECTS = {"cabin": ["rain", "fire", "steam"], "sleep": ["fireflies", "stars", "mist"],
                   "study": ["dust", "steam", "fire"]}


def pick_effects(kind, theme="", scene=""):
    t = f"{theme} {scene}".lower()
    ef = list(DEFAULT_EFFECTS.get(kind, ["dust"]))
    if any(w in t for w in ("snow", "winter", "blizzard", "frost")):
        ef = ["snow"] + [e for e in ef if e not in ("rain", "dust")]
    if any(w in t for w in ("tea", "coffee", "cocoa", "mug", "cup", "kettle")) and "steam" not in ef:
        ef.append("steam")
    if not any(w in t for w in ("fire", "fireplace", "stove", "hearth", "candle", "lantern")) and kind == "study":
        ef = [e for e in ef if e != "fire"]
    return ef


def _noise(h, w, sigma, rng):
    """Her iki eksende dairesel (periyodik) yumusak gurultu, 0..1."""
    n = rng.standard_normal((h, w)).astype(np.float32)
    F = np.fft.rfft2(n)
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.rfftfreq(w)[None, :]
    out = np.fft.irfft2(F * np.exp(-2 * math.pi ** 2 * sigma ** 2 * (fx ** 2 + fy ** 2)), s=(h, w)).astype(np.float32)
    out -= out.min()
    return out / (out.max() + 1e-9)


def _px(box, default):
    b = box or default
    return int(b[0] * W), int(b[1] * H), int(b[2] * W), int(b[3] * H)


def _blur_L(img, r):
    return img.filter(ImageFilter.GaussianBlur(r))


class Rain:
    def __init__(s, rng, N, box=None, strength=1.0, mask=None):
        s.x0, s.y0, s.x1, s.y1 = _px(box, (0, 0, 1, 1))
        full = box is None
        s.mask = None if mask is None else mask[s.y0:s.y1, s.x0:s.x1, None].copy()
        if not full:
            strength *= 1.7   # cam uzerinde cizgiler daha belirgin olmali
        s.layers = []
        # Hafif yagmur: az cizgi, dusuk saydamlik. Tum resim kaplaniyorsa asagiya dogru silikles (on plan/ic mekan bozulmasin).
        sema = np.linspace(1.0, 0.25, H, dtype=np.float32)[:, None] if full else 1.0
        for count, length, k, alpha, thick in [(210, 70, 6, 0.21, 1), (130, 120, 9, 0.31, 1), (50, 190, 12, 0.42, 1)]:
            im = Image.new("L", (W, H), 0)
            d = ImageDraw.Draw(im)
            n_cizgi = count if full else int(count * min(6.0, W * H / max(1, (s.x1 - s.x0) * (s.y1 - s.y0))))
            for _ in range(n_cizgi):
                if full:
                    x, y = int(rng.integers(0, W)), int(rng.integers(0, H))
                else:   # cizgileri dogrudan kutunun icine koy (yoksa pencereye cok az dusuyor)
                    x = int(rng.integers(s.x0, max(s.x0 + 1, s.x1)))
                    y = int(rng.integers(max(0, s.y0 - length), max(1, s.y1)))
                d.line([(x, y), (x + length * 0.1, y + length)], fill=int(255 * rng.uniform(0.5, 1.0)), width=thick)
            a = np.asarray(_blur_L(im, 0.7), np.float32) / 255.0 * alpha * strength * sema
            s.layers.append((a[s.y0:s.y1, s.x0:s.x1].copy(), k))
        s.N = N

    def apply(s, fr, f):
        h = s.y1 - s.y0
        A = np.zeros((h, s.x1 - s.x0), np.float32)
        for a, k in s.layers:
            A += np.roll(a, int(round(f * h * k / s.N)) % h, axis=0)
        A = np.clip(A, 0, 0.55)[..., None]
        if s.mask is not None:
            A = A * s.mask
        sl = fr[s.y0:s.y1, s.x0:s.x1]
        sl[:] = sl * (1 - A) + np.array([205, 220, 240], np.float32) * A


class Snow:
    def __init__(s, rng, N, box=None, count=420):
        s.x0, s.y0, s.x1, s.y1 = _px(box, (0, 0, 1, 1))
        s.N = N
        s.p = []
        for _ in range(count):
            d = rng.random()
            s.p.append((rng.uniform(s.x0, s.x1), rng.uniform(0, s.y1 - s.y0), 1.2 + 3.4 * d, 1 + int(d * 2.99),
                        rng.uniform(5, 28), int(rng.integers(2, 6)), rng.uniform(0, 6.28), 0.55 + 0.45 * d))

    def apply(s, fr, f):
        t = f / s.N
        hh = s.y1 - s.y0
        im = Image.new("L", (s.x1 - s.x0, hh), 0)
        d = ImageDraw.Draw(im)
        for x0, y0, r, k, A, m, ph, al in s.p:
            y = (y0 + hh * k * t) % hh
            x = x0 - s.x0 + A * math.sin(2 * math.pi * m * t + ph)
            d.ellipse([x - r, y - r, x + r, y + r], fill=int(255 * al))
        a = (np.asarray(_blur_L(im, 1.0), np.float32) / 255.0)[..., None]
        sl = fr[s.y0:s.y1, s.x0:s.x1]
        sl[:] = sl * (1 - a) + 255.0 * a


class Fire:
    """Sicak ve parlak bolgeleri (ates, lamba, mum) otomatik bulur; isigi dongude titretir."""
    def __init__(s, base, rng, N, T, strength=1.0):
        R, G, B = base[..., 0], base[..., 1], base[..., 2]
        warm = np.clip((R - B) / 255.0 * 2.2, 0, 1) * np.clip((R + G) / 510.0 * 1.7 - 0.38, 0, 1)
        sm = Image.fromarray((warm * 255).astype(np.uint8)).resize((W // 8, H // 8), Image.BILINEAR)
        g = np.asarray(_blur_L(sm, 5).resize((W, H), Image.BICUBIC), np.float32) / 255.0
        s.mask = g > 0.02
        ys, xs = np.where(s.mask)
        s.box = (ys.min(), ys.max() + 1, xs.min(), xs.max() + 1) if len(ys) else None
        if s.box:
            y0, y1, x0, x1 = s.box
            s.glow = g[y0:y1, x0:x1, None] * strength
        s.N, s.T = N, T
        s.ph = rng.uniform(0, 6.28, 4)
        s.valid = s.box is not None and float(g.max()) > 0.1

    def apply(s, fr, f):
        if not s.valid:
            return
        t = f / s.N
        c = lambda hz: round(hz * s.T) * 2 * math.pi * t  # tam sayi devir
        i = (0.10 * math.sin(c(4.8) + s.ph[0]) + 0.07 * math.sin(c(7.4) + s.ph[1])
             + 0.05 * math.sin(c(11.9) + s.ph[2]) + 0.05 * math.sin(c(0.8) + s.ph[3]))
        y0, y1, x0, x1 = s.box
        sl = fr[y0:y1, x0:x1]
        sl[:] = sl * (1 + i * 1.7 * s.glow)


class Steam:
    def __init__(s, rng, N, sources):
        s.N = N
        s.src = sources or []
        s.h, s.w = 230, 90
        s.Ht = 600
        s.tex = _noise(s.Ht, 160, 9, rng) * 0.6 + _noise(s.Ht, 160, 4, rng) * 0.4
        yy = np.arange(s.h)[:, None] / s.h
        xx = (np.arange(s.w)[None, :] - s.w / 2) / (s.w / 2)
        s.mask = (np.sin(np.pi * np.clip(1 - yy, 0, 1)) ** 0.8 * np.exp(-(xx ** 2) * 1.8) * np.clip(yy * 6, 0, 1) ** 0.2).astype(np.float32)
        s.ph = [rng.uniform(0, 6.28) for _ in s.src]

    def apply(s, fr, f):
        t = f / s.N
        for i, (nx, ny) in enumerate(s.src):
            cx, cy = int(nx * W), int(ny * H)
            x0, y0 = cx - s.w // 2, cy - s.h
            if x0 < 0 or y0 < 0 or x0 + s.w > W or cy > H:
                continue
            shift = int(round(f * s.Ht / s.N)) % s.Ht
            rows = (np.arange(s.h) + shift) % s.Ht
            c0 = 40 + int(14 * math.sin(2 * math.pi * 2 * t + s.ph[i])) + i * 7
            tex = s.tex[rows][:, c0:c0 + s.w]
            a = (np.clip((tex - 0.42) * 2.4, 0, 1) * s.mask * 0.55)[..., None]
            sl = fr[y0:y0 + s.h, x0:x0 + s.w]
            sl[:] = sl * (1 - a) + 255.0 * a


class Particles:
    """atesbocegi / toz / yildiz: parlayan noktalar."""
    def __init__(s, rng, N, kind, box=None):
        s.N, s.kind = N, kind
        defaults = {"fireflies": (0, 0.35, 1, 1), "dust": (0.45, 0.05, 1, 0.75), "stars": (0, 0, 1, 0.38)}
        s.x0, s.y0, s.x1, s.y1 = _px(box, defaults[kind])
        n = {"fireflies": 55, "dust": 70, "stars": 90}[kind]
        s.col = {"fireflies": (255, 236, 140), "dust": (255, 246, 225), "stars": (235, 240, 255)}[kind]
        s.p = []
        for _ in range(n):
            s.p.append((rng.uniform(s.x0, s.x1), rng.uniform(s.y0, s.y1), rng.uniform(0, 6.28), rng.uniform(0, 6.28),
                        int(rng.integers(1, 4)), int(rng.integers(1, 4)), int(rng.integers(3, 10)), rng.uniform(0, 6.28),
                        rng.uniform(25, 110) if kind == "fireflies" else (rng.uniform(15, 60) if kind == "dust" else 0.0),
                        rng.uniform(0.5, 1.0)))
        r = {"fireflies": 7, "dust": 3, "stars": 2}[kind]
        yy, xx = np.mgrid[-r * 2:r * 2 + 1, -r * 2:r * 2 + 1]
        s.sprite = np.exp(-(xx ** 2 + yy ** 2) / (2 * (r * 0.55) ** 2)).astype(np.float32)
        s.r2 = r * 2

    def apply(s, fr, f):
        t = f / s.N
        for x0, y0, p1, p2, a, b, c, ph, amp, br in s.p:
            x = x0 + amp * math.sin(2 * math.pi * a * t + p1)
            y = y0 + amp * 0.7 * math.cos(2 * math.pi * b * t + p2)
            pulse = 0.5 + 0.5 * math.sin(2 * math.pi * c * t + ph)
            lvl = br * (pulse if s.kind != "dust" else 0.35 + 0.35 * pulse)
            xi, yi, r = int(x), int(y), s.r2
            if xi - r < 0 or yi - r < 0 or xi + r + 1 > W or yi + r + 1 > H:
                continue
            sl = fr[yi - r:yi + r + 1, xi - r:xi + r + 1]
            sl += s.sprite[..., None] * lvl * (np.array(s.col, np.float32) - sl) * 0.9


class Mist:
    def __init__(s, rng, N, T):
        s.N = N
        s.w2, s.h2 = W // 2, H // 4
        s.tex = _noise(s.h2, s.w2, 14, rng)

    def apply(s, fr, f):
        shift = int(round(f * s.w2 / s.N)) % s.w2
        t = np.roll(s.tex, -shift, axis=1)
        a = np.clip((t - 0.35) * 1.5, 0, 1) * 0.25
        a = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((W, H // 2), Image.BILINEAR), np.float32) / 255.0
        a = a[..., None] * (np.linspace(0, 1, a.shape[0])[:, None, None] ** 1.5)
        sl = fr[H - a.shape[0]:H]
        sl[:] = sl * (1 - a) + np.array([220, 228, 235], np.float32) * a


def _etiketle(mask):
    """4-komsulu bagli bilesenler (kucuk 2B izgarada). Donus: hucre listeleri, buyukten kucuge."""
    seen = np.zeros(mask.shape, bool)
    out = []
    for y0, x0 in zip(*np.where(mask)):
        if seen[y0, x0]:
            continue
        st, cells = [(y0, x0)], []
        seen[y0, x0] = True
        while st:
            cy, cx = st.pop()
            cells.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < mask.shape[0] and 0 <= nx < mask.shape[1] and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    st.append((ny, nx))
        out.append(cells)
    return sorted(out, key=len, reverse=True)


def auto_bolgeler(base):
    """Anahtar/yapay zeka olmadan renkten bulur: ana alev kutusu ve pencere cami.
    Donus: {'alev': (x0,y0,x1,y1) px ya da None, 'cam': HxW float maske ya da None, 'cam_kutu': oran kutusu ya da None}"""
    gw, gh = 240, 135
    sm = np.asarray(Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).resize((gw, gh), Image.BOX), np.float32)
    R, G, B = sm[..., 0], sm[..., 1], sm[..., 2]
    sx, sy = W / gw, H / gh
    out = {"alev": None, "cam": None, "cam_kutu": None}
    cs = _etiketle((R > 215) & (G > 120) & (B < 150) & (R - B > 90))
    if cs and len(cs[0]) >= 25:
        ys = [p[0] for p in cs[0]]
        xs = [p[1] for p in cs[0]]
        x0, x1, y0, y1 = min(xs) * sx, (max(xs) + 1) * sx, min(ys) * sy, (max(ys) + 1) * sy
        bw, bh = x1 - x0, y1 - y0
        out["alev"] = (int(max(0, x0 - 0.15 * bw)), int(max(0, y0 - 0.55 * bh)), int(min(W, x1 + 0.15 * bw)), int(min(H, y1 + 0.1 * bh)))
    win = (B > R + 8) & (B > 70) & (R < 190)
    cs = [c for c in _etiketle(win) if len(c) >= 60]
    if cs:
        cells = [p for c in cs for p in c]
        ys = [p[0] for p in cells]
        xs = [p[1] for p in cells]
        if len(cells) / (gw * gh) > 0.02:
            m = np.zeros((gh, gw), np.float32)
            for c in cs:
                for y, x in c:
                    m[y, x] = 1.0
            big = Image.fromarray((m * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
            out["cam"] = np.asarray(_blur_L(big, 3), np.float32) / 255.0
            out["cam_kutu"] = (min(xs) / gw, min(ys) / gh, (max(xs) + 1) / gw, (max(ys) + 1) / gh)
    return out


def _bilinear(src, sx, sy):
    """src (h,w,3); sx, sy (h,w) float koordinat. Kenarlar sinira kilitlenir."""
    h, w = src.shape[:2]
    sx = np.clip(sx, 0, w - 1.001)
    sy = np.clip(sy, 0, h - 1.001)
    x0, y0 = sx.astype(np.int32), sy.astype(np.int32)
    fx, fy = (sx - x0)[..., None], (sy - y0)[..., None]
    a = src[y0, x0] * (1 - fx) + src[y0, x0 + 1] * fx
    b = src[y0 + 1, x0] * (1 - fx) + src[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


class FlameWarp:
    """Alevi yukari dogru dalgalandirir (parlak sicak pikseller oynar, tuglalar/duvar yerinde kalir). Tam sayi devirli."""
    def __init__(s, base, box, rng, N, T):
        x0, y0, x1, y1 = box
        s.box, s.N, s.T = box, N, T
        s.src = base[y0:y1, x0:x1].copy()
        R, G, B = s.src[..., 0], s.src[..., 1], s.src[..., 2]
        m = np.clip((R - 200) / 55, 0, 1) * np.clip((G - 125) / 85, 0, 1) * np.clip((R - B - 70) / 70, 0, 1)
        m = np.asarray(_blur_L(Image.fromarray((m * 255).astype(np.uint8)), 2.5), np.float32) / 255.0
        s.m = np.clip(m * 1.6, 0, 1)
        h, w = m.shape
        s.yy, s.xx = np.mgrid[0:h, 0:w].astype(np.float32)
        s.wgt = s.m * (1.25 - s.yy / max(h, 1))  # ucu (ust) daha cok oynar
        s.ph = rng.uniform(0, 6.28, 6)
        s.valid = float(s.m.max()) > 0.3

    def apply(s, fr, f):
        if not s.valid:
            return
        t = f / s.N
        c = lambda hz: round(hz * s.T) * 2 * math.pi * t
        yy, xx = s.yy, s.xx
        dx = (6.5 * np.sin(c(3.1) + 0.045 * yy + 0.020 * xx + s.ph[0])
              + 3.5 * np.sin(c(5.4) + 0.090 * yy - 0.030 * xx + s.ph[1])
              + 2.0 * np.sin(c(8.2) + 0.140 * yy + 0.050 * xx + s.ph[2]))
        dy = (5.0 * np.sin(c(2.3) + 0.060 * yy + 0.050 * xx + s.ph[3])
              + 2.5 * np.sin(c(4.7) + 0.110 * yy - 0.040 * xx + s.ph[4]))
        x0, y0, x1, y1 = s.box
        fr[y0:y1, x0:x1] = _bilinear(s.src, xx + dx * s.wgt, yy + dy * s.wgt * 1.2)


class Embers:
    """Atesten yukari ucan kivilcimlar. Her kivilcim tam sayi devirle doner (dongu kusursuz)."""
    def __init__(s, rng, N, T, box, count=28):
        x0, y0, x1, y1 = box
        s.N, s.T = N, T
        cx0, cx1 = x0 + 0.25 * (x1 - x0), x1 - 0.25 * (x1 - x0)
        s.p = []
        for _ in range(count):
            per = rng.uniform(2.4, 5.0)                    # bir kivilcimin omru (sn)
            k = max(1, round(T / per))
            s.p.append((rng.uniform(cx0, cx1), y1 - 0.30 * (y1 - y0), rng.uniform(140, 330), rng.uniform(8, 26), k,
                        rng.random(), rng.uniform(0, 6.28), rng.uniform(1.3, 2.6), int(rng.integers(1, 3))))
        r = 6
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        s.stamp = np.exp(-(xx ** 2 + yy ** 2) / 3.0).astype(np.float32)
        s.r = r

    def apply(s, fr, f):
        t = f / s.N
        r = s.r
        for x, y, rise, sway, k, p0, ph, size, wav in s.p:
            u = (k * t + p0) % 1.0
            px = int(x + sway * math.sin(2 * math.pi * wav * u + ph))
            py = int(y - rise * u)
            if r <= px < W - r and r <= py < H - r:
                a = math.sin(math.pi * u) ** 0.8 * (1.0 - 0.6 * u) * size / 2.6
                col = np.array([255, 170 + 50 * (1 - u), 70 + 60 * (1 - u)], np.float32)
                sl = fr[py - r:py + r + 1, px - r:px + r + 1]
                sl += s.stamp[..., None] * a * col
                np.minimum(sl, 255, out=sl)



def load_base(path):
    im = Image.open(path).convert("RGB")
    r = max(W / im.width, H / im.height)
    im = im.resize((max(W, int(im.width * r + 0.5)), max(H, int(im.height * r + 0.5))), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    return np.asarray(im.crop((l, t, l + W, t + H)), np.float32)


def render_loop(image_path, effects, out_mp4, seconds=20, regions=None, seed=0, progress=None, frames_dir=None, ffmpeg=None):
    """regions: {"rain": [x0,y0,x1,y1], "snow": [...], "steam": [[x,y],...], "stars": [...], "dust": [...], "fireflies": [...]}  (0..1)"""
    regions = regions or {}
    ff = ffmpeg or shutil.which("ffmpeg")
    rng = np.random.default_rng(seed)
    N = int(seconds * FPS)
    base = load_base(image_path)
    fx = []
    auto = auto_bolgeler(base) if ({"rain", "fire"} & set(effects)) else {"alev": None, "cam": None, "cam_kutu": None}
    for e in effects:
        if e == "rain":
            box = regions.get("rain") or auto["cam_kutu"]
            if box:
                cam = auto["cam"]
                if cam is not None:
                    x0, y0, x1, y1 = _px(box, (0, 0, 1, 1))
                    if cam[y0:y1, x0:x1].mean() < 0.25:   # maske bu kutuya uymuyorsa kullanma
                        cam = None
                fx.append(Rain(rng, N, box, mask=cam))
            elif base[..., 2].mean() + 5 >= base[..., 0].mean():   # pencere yok ama sahne soguk tonlu: dis mekan olabilir
                fx.append(Rain(rng, N, None))
            # sicak tonlu ic mekanda pencere bulunamadiysa yagmur eklenmez (tum resme yagmamasi icin)
        elif e == "snow":
            fx.append(Snow(rng, N, regions.get("snow")))
        elif e == "fire":
            if auto["alev"]:
                fx.append(FlameWarp(base, auto["alev"], rng, N, seconds))   # once alev dalgasi, uzerine isik titremesi
            fx.append(Fire(base, rng, N, seconds))
            if auto["alev"]:
                fx.append(Embers(rng, N, seconds, auto["alev"]))
        elif e == "steam" and regions.get("steam"):
            fx.append(Steam(rng, N, regions["steam"]))
        elif e in ("fireflies", "dust", "stars"):
            fx.append(Particles(rng, N, e, regions.get(e)))
        elif e == "mist":
            fx.append(Mist(rng, N, seconds))
    proc = None
    if out_mp4:
        proc = subprocess.Popen([ff, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                                 "-movflags", "+faststart", str(out_mp4)],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NOWIN)
    keep = set()
    if frames_dir:
        keep = {0, 1, N // 4, N // 2, 3 * N // 4, N - 1}
        Path(frames_dir).mkdir(parents=True, exist_ok=True)
    first = last = None
    try:
        for f in range(N):
            fr = base.copy()
            for e in fx:
                e.apply(fr, f)
            u8 = np.clip(fr, 0, 255).astype(np.uint8)
            if f == 0:
                first = u8.copy()
            last = u8 if f == N - 1 else last
            if f in keep:
                Image.fromarray(u8).save(Path(frames_dir) / f"f{f:04d}.png")
            if proc:
                proc.stdin.write(u8.tobytes())
            if progress and f % 30 == 0:
                progress(f / N)
        if proc:
            proc.stdin.close()
            err = proc.stderr.read().decode("utf-8", "replace")
            if proc.wait() != 0:
                raise RuntimeError("ffmpeg hatasi: " + err[-600:])
    finally:
        if proc and proc.poll() is None:
            proc.kill()
    return first, last
