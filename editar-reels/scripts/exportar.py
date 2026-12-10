"""Exporta el FINAL para varias redes y saca los subtítulos en .srt (para TikTok, YouTube o para subirlos aparte).

  python exportar.py --final "FINAL - tema.mp4" [--redes instagram,tiktok,shorts] [--work trabajo]

Deja en exportar/ un archivo por red con su nombre («Instagram - tema.mp4»…) y «subtitulos - tema.srt».
  · Instagram Reels, TikTok y YouTube Shorts aceptan el mismo 1080×1920 a 60 fps y −14 LUFS: se copia sin recomprimir.
  · Si el FINAL es 4K, la versión de Instagram y la de TikTok se bajan a 1080×1920 (lo recomiendan; suben más rápido).
  · Avisa si la duración pasa del límite de la red (Reels 3 min, Shorts 3 min, TikTok 10 min) y recuerda la zona segura.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, os, shutil, subprocess
import comun
from comun import aviso, info_video, lee_json

ap = argparse.ArgumentParser()
ap.add_argument("--final", required=True)
ap.add_argument("--redes", default="instagram,tiktok,shorts")
ap.add_argument("--work", default="trabajo")
a = ap.parse_args()
iv = info_video(a.final)
base = os.path.splitext(os.path.basename(a.final))[0].replace("FINAL - ", "")
out = os.path.join(os.path.dirname(os.path.abspath(a.final)), "exportar")
os.makedirs(out, exist_ok=True)
LIM = {"instagram": ("Instagram", 180), "tiktok": ("TikTok", 600), "shorts": ("YouTube Shorts", 180)}
for red in [r.strip().lower() for r in a.redes.split(",") if r.strip()]:
    if red not in LIM:
        aviso(f"red «{red}» desconocida (usa instagram, tiktok, shorts)")
        continue
    nombre, lim = LIM[red]
    dst = os.path.join(out, f"{nombre} - {base}.mp4")
    if iv["ancho"] > 1080 and red in ("instagram", "tiktok"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.final, "-vf", "scale=1080:1920:flags=lanczos", *comun.venc("hq", "auto", 1080, 1920, 60),
                        "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", dst], check=True)
    else:
        shutil.copy2(a.final, dst)
    print(f"✓ {nombre}: {dst}")
    if iv["duracion"] > lim:
        aviso(f"{nombre} admite hasta {lim // 60} min y el vídeo dura {iv['duracion']:.0f} s")
caps = lee_json(os.path.join(os.path.dirname(os.path.abspath(a.final)), a.work, "captions.json"), None) or lee_json(os.path.join(a.work, "captions.json"), None)
if caps:
    hms = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(round(t * 1000)) % 1000:03d}"
    srt = os.path.join(out, f"subtitulos - {base}.srt")
    with open(srt, "w", encoding="utf-8") as f:
        for k, c in enumerate(caps, 1):
            f.write(f"{k}\n{hms(c['start'])} --> {hms(c['end'])}\n{c['text']}\n\n")
    print(f"✓ subtítulos: {srt}")
print("Recuerda: lo importante entre y=260 y y=1480 (arriba y abajo lo tapan los botones de la red). Míralo en el móvil antes de publicar.")
