"""Hoja de fotogramas: varios fotogramas de un vídeo en una sola imagen, con su segundo escrito encima. Sirve para MIRAR el
reel de un vistazo (con la herramienta Read) antes de darlo por bueno.

  python hoja.py --video "FINAL - tema.mp4" --salida trabajo/hojas/final.jpg              (16 fotogramas repartidos)
  python hoja.py --video trabajo/reel-video.mp4 --salida trabajo/hojas/zoom.jpg --en 3.2,3.4,3.6,8.1   (en esos segundos)
  python hoja.py --video trabajo/reel-video.mp4 --salida trabajo/hojas/tramo.jpg --desde 10 --hasta 12 --cada 0.1

Cada fotograma se saca con su segundo exacto (búsqueda precisa de ffmpeg), nunca con el filtro «fps» (da otro fotograma).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse
import io
import os
import subprocess

import comun  # noqa: F401  (consola UTF-8)


def fotograma(video, t, ancho=270):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", video, "-frames:v", "1", "-vf", f"scale={ancho}:-2",
                        "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        return None
    from PIL import Image
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def hoja(video, tiempos, salida, cols=8, ancho=270):
    from PIL import Image, ImageDraw, ImageFont
    fot = [(t, fotograma(video, t, ancho)) for t in tiempos]
    fot = [(t, im) for t, im in fot if im is not None]
    if not fot:
        raise SystemExit(f"No pude sacar fotogramas de {video}")
    w, h = fot[0][1].size
    cols = max(1, min(cols, len(fot)))
    filas = (len(fot) + cols - 1) // cols
    lienzo = Image.new("RGB", (cols * w + (cols + 1) * 6, filas * h + (filas + 1) * 6), (20, 20, 24))
    d = ImageDraw.Draw(lienzo)
    try:
        letra = ImageFont.truetype("arial.ttf", 22)
    except Exception:
        try:
            letra = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 22)
        except Exception:
            letra = ImageFont.load_default()
    for i, (t, im) in enumerate(fot):
        x, y = 6 + (i % cols) * (w + 6), 6 + (i // cols) * (h + 6)
        lienzo.paste(im, (x, y))
        d.rectangle([x, y, x + 92, y + 30], fill=(0, 0, 0))
        d.text((x + 6, y + 3), f"{t:6.2f} s", fill=(255, 220, 120), font=letra)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    lienzo.save(salida, quality=88)
    return salida


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--en", default="", help="segundos separados por comas")
    ap.add_argument("--desde", type=float, default=None)
    ap.add_argument("--hasta", type=float, default=None)
    ap.add_argument("--cada", type=float, default=0.1)
    ap.add_argument("--n", type=int, default=16, help="fotogramas repartidos por todo el vídeo (si no das --en ni --desde)")
    ap.add_argument("--cols", type=int, default=8)
    ap.add_argument("--ancho", type=int, default=270, help="ancho de cada fotograma en la hoja")
    a = ap.parse_args()
    dur = comun.info_video(a.video, contar=False)["duracion"]
    if a.en:
        ts = [float(x) for x in a.en.replace(";", ",").split(",") if x.strip()]
    elif a.desde is not None:
        fin = a.hasta if a.hasta is not None else min(dur, a.desde + 2)
        ts, t = [], a.desde
        while t <= fin + 1e-6 and len(ts) < 48:
            ts.append(round(t, 3)); t += a.cada
    else:
        ts = [dur * (i + 0.5) / a.n for i in range(a.n)]
    print("hoja →", os.path.abspath(hoja(a.video, ts, a.salida, a.cols, a.ancho)))
    print("Mírala con tu herramienta de imágenes (Read) antes de seguir.")
