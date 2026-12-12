"""Dogal ortam sesi: yagmur, ates citirtisi, ruzgar, circir bocegi. Sadece numpy ister, internet ister.
Kusursuz dongulu bir WAV uretir; ffmpeg ile -stream_loop -1 ile sonsuza uzatilir.
Muzik DEGILDIR: muzigi YouTube Studio'dan (Ses Kitapligi) sen eklersin.
"""
import math
import wave

import numpy as np

SR = 44100
XF = 3.0  # dongu birlestirme suresi (sn)


def _bp(x, lo, hi):
    """FFT ile bant geciren filtre (lo/hi Hz; None = sinirsiz)."""
    F = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = np.ones_like(f)
    if lo:
        g *= 1 / (1 + (lo / np.maximum(f, 1e-3)) ** 4)
    if hi:
        g *= 1 / (1 + (f / hi) ** 4)
    return np.fft.irfft(F * g, n=len(x)).astype(np.float32)


def _yavas(n, rng, hz, derin=1.0):
    """Cok yavas degisen 0..1 egri (ruzgar/alev dalgalanmasi)."""
    k = max(4, int(n / SR * hz * 4))
    pts = rng.random(k + 3).astype(np.float32)
    x = np.interp(np.linspace(0, k, n), np.arange(k + 3), pts)
    return (1 - derin) + derin * x


def _olaylar(n, rng, oran_sn, genlik, kernel_listesi, mod=None):
    """Poisson benzeri olaylari kernel'larla toplar. oran_sn: ortalama olay/sn. mod: 0..1 hiz egrisi."""
    adet = int(oran_sn * n / SR * 1.6)
    pos = rng.integers(0, n - 1, adet)
    if mod is not None:
        pos = pos[rng.random(adet) < mod[pos]]
    amp = genlik(len(pos)).astype(np.float32)
    tren = [np.zeros(n, np.float32) for _ in kernel_listesi]
    which = rng.integers(0, len(kernel_listesi), len(pos))
    for w in range(len(kernel_listesi)):
        m = which == w
        np.add.at(tren[w], pos[m], amp[m])
    out = np.zeros(n, np.float32)
    L = n + max(len(k) for k in kernel_listesi)
    nf = 1 << (L - 1).bit_length()
    for t, k in zip(tren, kernel_listesi):
        out += np.fft.irfft(np.fft.rfft(t, nf) * np.fft.rfft(k, nf), nf)[:n].astype(np.float32)
    return out


def _tik(rng, ms, lo, hi):
    n = int(SR * ms / 1000 * 6)
    t = np.arange(n) / SR
    k = rng.standard_normal(n).astype(np.float32) * np.exp(-t / (ms / 1000)).astype(np.float32)
    return _bp(np.pad(k, (0, 64)), lo, hi)[:n]


def _pop(rng, hz, ms):
    n = int(SR * ms / 1000 * 5)
    t = np.arange(n) / SR
    return (np.sin(2 * math.pi * hz * t) * np.exp(-t / (ms / 1000))).astype(np.float32) \
        + 0.4 * rng.standard_normal(n).astype(np.float32) * np.exp(-t / (ms / 2000)).astype(np.float32)


def yagmur(n, rng):
    hiss = _bp(rng.standard_normal(n).astype(np.float32), 400, 7500) * 0.16
    gust = 0.8 + 0.4 * _yavas(n, rng, 0.12)
    ks = [_tik(rng, ms, lo, hi) for ms, lo, hi in ((2.5, 1800, 6500), (3.5, 1200, 5000), (5.0, 800, 3500), (2.0, 2500, 8000))]
    damla = _olaylar(n, rng, 170, lambda m: rng.exponential(1.0, m) ** 1.4 * 0.5, ks, mod=_yavas(n, rng, 0.2, 0.5))
    plink = _olaylar(n, rng, 2.2, lambda m: rng.uniform(0.25, 0.8, m), [_pop(rng, h, 14) for h in (900, 1400, 2100, 2800)])
    return (hiss * gust + damla * 0.5 + plink * 0.18).astype(np.float32)


def ates(n, rng):
    gurultu = rng.standard_normal(n).astype(np.float32)
    mum = _yavas(n, rng, 0.5)
    kok = _bp(gurultu, 30, 140) * (0.5 + 0.5 * mum) * 0.9
    ruzgar = _bp(rng.standard_normal(n).astype(np.float32), 200, 900) * (0.25 + 0.5 * _yavas(n, rng, 0.8)) * 0.06
    tik = _olaylar(n, rng, 26, lambda m: rng.exponential(1.0, m) ** 1.6 * 0.5,
                   [_tik(rng, ms, lo, hi) for ms, lo, hi in ((1.2, 2500, 8000), (1.8, 1800, 6000), (2.6, 1200, 4500))],
                   mod=_yavas(n, rng, 0.35, 0.9))
    citir = _olaylar(n, rng, 7, lambda m: rng.exponential(1.0, m) ** 1.5 * 0.6,
                     [_tik(rng, ms, lo, hi) for ms, lo, hi in ((6, 600, 3500), (9, 500, 2500), (4, 900, 5000))],
                     mod=_yavas(n, rng, 0.3, 0.9))
    pat = _olaylar(n, rng, 0.45, lambda m: rng.uniform(0.5, 1.0, m), [_pop(rng, h, ms) for h, ms in ((260, 40), (420, 30), (640, 24), (180, 55))])
    return (kok * 0.5 + ruzgar + tik * 0.45 + citir * 0.5 + pat * 0.55).astype(np.float32)


def ruzgar(n, rng):
    a = _bp(rng.standard_normal(n).astype(np.float32), 80, 700)
    b = _bp(rng.standard_normal(n).astype(np.float32), 300, 1800)
    return (a * (0.3 + 0.7 * _yavas(n, rng, 0.07)) * 0.5 + b * (0.1 + 0.9 * _yavas(n, rng, 0.11)) * 0.1).astype(np.float32)


def circir(n, rng):
    out = np.zeros(n, np.float32)
    t = np.arange(n) / SR
    for _ in range(4):
        f = rng.uniform(3900, 4700)
        rate = rng.uniform(1.6, 2.6)          # sn'de kac cirlama
        puls = rng.uniform(28, 38)            # cirlama icindeki darbe hizi
        ph = rng.uniform(0, 1)
        grup = ((t * rate + ph) % 1.0 < 0.38).astype(np.float32)
        darbe = (np.sin(2 * math.pi * puls * t) > 0.2).astype(np.float32)
        out += (np.sin(2 * math.pi * f * t) * grup * darbe).astype(np.float32) * rng.uniform(0.3, 0.6) * (0.3 + 0.7 * _yavas(n, rng, 0.1))
    return _bp(out, 2500, 7000) * 0.14


YAPICI = {"rain": ("yagmur", 1.0), "fire": ("ates", 0.85), "snow": ("ruzgar", 0.8), "mist": ("ruzgar", 0.5),
          "fireflies": ("circir", 0.6), "stars": ("circir", 0.5)}
FONKS = {"yagmur": yagmur, "ates": ates, "ruzgar": ruzgar, "circir": circir}


def katmanlar(efektler, kind=""):
    """Efekt listesinden hangi sesler calinacak: [(ad, agirlik)]. Hicbiri yoksa turune gore ruzgar/oda sesi."""
    sec = {}
    for e in efektler:
        if e in YAPICI:
            ad, w = YAPICI[e]
            sec[ad] = max(sec.get(ad, 0), w)
    if not sec:
        sec = {"ruzgar": 0.6}
    return sorted(sec.items(), key=lambda x: -x[1])


def uret(efektler, kind, out_wav, saniye=120, seed=0):
    """Dongulu stereo WAV yazar. Donus: kullanilan katman adlari."""
    rng0 = np.random.default_rng(seed)
    L = int(saniye * SR)
    n = L + int(XF * SR)
    kat = katmanlar(efektler, kind)
    kanal = []
    for c in range(2):   # sol/sag bagimsiz uretilir: gercek stereo genislik
        rng = np.random.default_rng(int(rng0.integers(0, 1 << 30)) + c)
        x = np.zeros(n, np.float32)
        for ad, w in kat:
            x += FONKS[ad](n, rng) * w
        kanal.append(x)
    ort = (kanal[0] + kanal[1]) * 0.5   # %25 ortak bilesen: sag-sol birbirine baglansin
    kanal = [0.8 * k + 0.2 * ort for k in kanal]
    xf = int(XF * SR)
    fade = np.sin(np.linspace(0, math.pi / 2, xf)).astype(np.float32)
    out = []
    for k in kanal:
        y = k[:L].copy()
        y[:xf] = y[:xf] * fade + k[L:L + xf] * fade[::-1]   # sonu basa esit-guc birlestir: dikis duyulmaz
        out.append(y)
    st = np.stack(out, 1)
    st -= st.mean(0, keepdims=True)
    rms = float(np.sqrt((st ** 2).mean()))
    st *= (10 ** (-19 / 20)) / max(rms, 1e-9)     # hedef ~ -19 dBFS RMS
    st = 0.5 * np.tanh(st / 0.5)                  # yumusak sinirlayici: tepeler 0.5i gecmez (AAC tasmasi icin pay), citirtilar sesi bastirmaz
    pcm = (st * 32767).astype("<i2")
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return [a for a, _ in kat]
