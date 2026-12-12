"""Surpriz olaylar: uzun loop videosunun icine arada kisa olay klipleri (karaca gecer, kedi gelir...) serpistirir.
Olay klibini sen 'olaylar' klasorune koyarsin (4-10 sn, ayni sahneden). Klip yoksa hicbir sey degismez.
Her klip, dongunun basi -> olay -> dongunun sonu seklinde 1 sn'lik yumusak gecisle bir 'kopru'ye cevrilir;
kopru onceki ve sonraki dongu parcasiyla kesintisiz baglanir (dongu zamani atlamaz).
"""
import random
import subprocess
from pathlib import Path

VID_EXT = (".mp4", ".mov", ".mkv", ".webm")
W, H, FPS = 1920, 1080, 30
G = 1.0          # gecis suresi (sn)
MIN_KLIP = 3.0   # bundan kisa klip kullanilmaz
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

ISTEMLER = {
    "cabin": ["A small deer walks quietly past the cabin window and disappears into the mist",
              "A fluffy cat jumps onto the windowsill, looks outside for a moment, then curls up",
              "A rabbit hops through the snow near the cabin, sniffs the air, then hops away"],
    "sleep": ["A shooting star slowly crosses the night sky",
              "An owl lands on a branch, looks around, then flies away silently",
              "A rabbit hops out of the tall grass, sniffs, and hops back in"],
    "study": ["A cat walks across the desk, stops to look at the camera, then walks out of frame",
              "A small bird lands on the window ledge, tilts its head, then flies away",
              "A butterfly drifts through the sunbeam and out of the frame"],
}
KURAL = ("Static camera, same scene and same lighting as the reference image, no cuts. The subject enters and leaves "
         "the frame. The first and last frames should look almost exactly like the original image. 6 seconds, calm, slow.")


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN)
    if r.returncode:
        raise RuntimeError((r.stderr or "")[-400:])
    return r.stdout


def _sure(fp, p):
    return float(_run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip().split("\n")[0])


def klipler(klasor):
    k = Path(klasor)
    return sorted(p for p in k.iterdir() if p.is_file() and p.suffix.lower() in VID_EXT) if k.exists() else []


def kopru(ff, master, mlen, olay, olay_len, out, g=G):
    """dongu basi -> olay -> dongu sonu. Cikis suresi = olay suresi."""
    fc = (f"[0:v]split=2[m1][m2];"
          f"[m1]trim=start=0:end={g},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p[a];"
          f"[m2]trim=start={mlen - g:.3f}:end={mlen:.3f},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p[c];"
          f"[1:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},"
          f"format=yuv420p,setpts=PTS-STARTPTS[e];"
          f"[a][e]xfade=transition=fade:duration={g}:offset=0[ae];"
          f"[ae][c]xfade=transition=fade:duration={g}:offset={olay_len - g:.3f}[v]")
    _run([ff, "-y", "-i", str(master), "-i", str(olay), "-filter_complex", fc, "-map", "[v]", "-an",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)])


def zamanlar(hedef, rng, min_ara=300, max_ara=720, bas=120, son=90):
    """Olaylarin video icindeki yaklasik saniyeleri (5-12 dk arayla, bas ve sonda bosluk birakir)."""
    t, out = bas + rng.uniform(0, min_ara / 2), []
    while t < hedef - son:
        out.append(t)
        t += rng.uniform(min_ara, max_ara)
    return out


def ekle(master, mlen, hedef, klasor, tmp, ff, fp, rng=None, log=print):
    """Donus: (concat listesi icin dosya adlari, eklenen olay sayisi). Klip yoksa/hata varsa olaysiz liste doner."""
    rng = rng or random.Random()
    master, tmp = Path(master), Path(tmp)
    liste, t = [], 0.0
    kl = klipler(klasor)
    koprular = []
    for i, c in enumerate(kl):
        try:
            cl = _sure(fp, c)
            if cl < MIN_KLIP:
                log(f"! Olay klibi cok kisa, atlandi ({cl:.1f} sn, en az {MIN_KLIP:g}): {c.name}")
                continue
            out = tmp / f"olay_kopru{i}.mp4"
            kopru(ff, master, mlen, c, cl, out)
            koprular.append((out.name, _sure(fp, out)))
        except Exception as e:
            log(f"! Olay klibi islenemedi, atlandi: {c.name}: {str(e)[:150]}")
    zs = zamanlar(hedef, rng) if koprular else []
    son, n = None, 0
    while t < hedef + 1:
        liste.append(master.name)
        t += mlen
        if zs and t >= zs[0]:
            zs.pop(0)
            sec = [k for k in koprular if k[0] != son] or koprular
            ad, uz = rng.choice(sec)
            liste.append(ad)
            t += uz
            son = ad
            n += 1
    return liste, n


def istemler(tema, kind, sahne="", key=None, gemini_json=None):
    """Image-to-video araclarina (Flow/Veo, yerel model) yapistirilacak 3 olay istemi. Gemini yoksa hazir liste."""
    olaylar = None
    if key and gemini_json:
        try:
            g = gemini_json(
                f"Cozy ambient loop video: '{tema}' ({kind}). Scene: {sahne or 'n/a'}. Suggest 3 tiny calm surprise events "
                "(an animal or small element that enters, does something gentle, and leaves) that fit this exact scene. "
                'No brands or characters. Return ONLY JSON: {"events": ["...", "...", "..."]}', key)
            olaylar = [str(x).strip() for x in g.get("events", []) if str(x).strip()][:3]
        except Exception:
            olaylar = None
    if not olaylar:
        olaylar = ISTEMLER.get(kind, ISTEMLER["cabin"])
    satir = [f"OLAY ISTEMLERI: {tema}", "",
             "Her biri icin: videonun ana gorselini referans ver (image-to-video), istemi yapistir, 4-8 sn klip uret,",
             "'olaylar' klasorune koy. Program onlari videonun icine 5-12 dk arayla kendisi serpistirir.", ""]
    for i, o in enumerate(olaylar, 1):
        satir.append(f"{i}) {o}. {KURAL}")
    return "\n".join(satir) + "\n"
