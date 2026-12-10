"""Pasada 0 · Preparar la toma.
Copia la fuente a la carpeta de trabajo (nunca se edita el original), la pone en vertical y extrae el audio.

  python prepare.py --src "mi toma.mp4" --work trabajo --res 4k
  python prepare.py --src "mi toma.mp4" --work trabajo --res 1080 --crop 0.5     (horizontal normal → recorta el centro)
  python prepare.py --src "mi toma.mp4" --work trabajo --rotate 90               (cámara de lado → gira)

Vídeo horizontal: el script NO adivina. Guarda trabajo/fotograma.jpg y se detiene. Mira el fotograma:
  - la persona sale tumbada (la cámara estaba de lado) → --rotate 90 (o 270 si sale cabeza abajo con 90)
  - la persona sale derecha (plano horizontal normal)   → --crop 0.5 (0 = borde izquierdo, 1 = derecho; centra a la persona)
--res: 4k (2160×3840) | 1080 (1080×1920, mucho más rápido sin tarjeta gráfica)
--fps: 60 por defecto (blindaje 28-10-2026: todo el reel a 60 de punta a punta; antes 30). «auto» = los de la cámara (máx. 60).
  Si la cámara graba a 30, se repiten fotogramas (no se inventan). Escribe trabajo/video.json con los fps del proyecto:
  cut.py, matte.py, make_base.py, montar_gpu.py y verificar_final.py los comprueban y paran si algo va a otros fps.
Salida en --work: source.*, fotograma.jpg, vertical.mp4, audio16k.wav (para Whisper), audio48k.wav (para la mezcla).
08-11-2026 (iPhone / Mac): los vídeos HDR del iPhone (HLG o Dolby Vision, HEVC de 10 bits) se pasan a SDR BT.709 con «tone
  mapping» (zscale + tonemap=hable) si este ffmpeg tiene zscale; si no, se avisa (los colores saldrían lavados). Una foto HEIC no
  es una toma: el script para y lo dice.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, json, os, shutil, subprocess, sys
from comun import add_enc_args, enc_mode, pick_encoder, venc

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--work", default="trabajo")
ap.add_argument("--res", default="4k", choices=["4k", "1080"])
ap.add_argument("--rotate", default="auto", choices=["auto", "0", "90", "180", "270"])
ap.add_argument("--crop", type=float, default=None, help="recorta a 9:16 un vídeo horizontal; posición horizontal 0-1")
ap.add_argument("--fps", default="60", help="60 (por defecto) · auto (los de la cámara, máx. 60) · otro número")
ap.add_argument("--audio-hecho", action="store_true", help="audio16k.wav ya lo sacó expres.py (Whisper ya está escuchando): no tocarlo")
add_enc_args(ap)
a = ap.parse_args()

if os.path.splitext(a.src)[1].lower() in (".heic", ".heif"):
    raise SystemExit("Eso es una foto del iPhone (HEIC), no un vídeo. Pasa el vídeo de la toma (.mov o .mp4).")
os.makedirs(a.work, exist_ok=True)
src = os.path.join(a.work, "source" + os.path.splitext(a.src)[1].lower())
if not (os.path.exists(src) and os.path.getsize(src) == os.path.getsize(a.src)):
    shutil.copy2(a.src, src)

# ffprobe ya aplica la rotación de los metadatos del móvil, así que w×h es lo que se ve.
info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name,pix_fmt,r_frame_rate,color_transfer,color_primaries,color_space:stream_side_data=rotation:format=duration",
                                  "-of", "json", src], capture_output=True, text=True, check=True).stdout)
st = info["streams"][0]
w, h = st["width"], st["height"]
rot_meta = next((abs(int(sd.get("rotation", 0))) for sd in st.get("side_data_list", []) if "rotation" in sd), 0)
if rot_meta in (90, 270):
    w, h = h, w
dur = float(info["format"]["duration"])
_n, _, _d = st["r_frame_rate"].partition("/")
fps_fuente = float(_n) / float(_d or 1)
a.fps = min(60, max(1, round(fps_fuente))) if str(a.fps) == "auto" else int(a.fps)
print(f"fuente: {w}×{h} {st['codec_name']} {st['r_frame_rate']} fps · {dur:.2f} s → proyecto a {a.fps} fps")
if fps_fuente < a.fps - 1:
    print(f"aviso: la cámara grabó a {fps_fuente:.0f} fps; el reel irá a {a.fps} repitiendo fotogramas (no se inventan). Para 60 de verdad, graba a 60.")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(min(1.0, dur / 2)), "-i", src, "-frames:v", "1", "-vf", "scale=-2:720", os.path.join(a.work, "fotograma.jpg")], check=True)

rot = a.rotate
if rot == "auto":
    if w > h and a.crop is None:
        print("\nVÍDEO HORIZONTAL. Mira trabajo/fotograma.jpg y vuelve a lanzar con:\n"
              "  --rotate 90 (o 270)  si la persona sale tumbada (la cámara estaba de lado)\n"
              "  --crop 0.5           si sale derecha (recorta el centro a 9:16; ajusta 0-1 para centrar a la persona)")
        sys.exit(2)
    rot = "0"
vf = {"0": [], "90": ["transpose=1"], "180": ["transpose=1,transpose=1"], "270": ["transpose=2"]}[rot]
if a.crop is not None:
    x = max(0.0, min(1.0, a.crop))
    vf.append(f"crop=ih*9/16:ih:(iw-ih*9/16)*{x:.3f}:0")
# 08-11 · HDR del iPhone (HLG = arib-std-b67, HDR10/Dolby Vision = smpte2084): sin «tone mapping» sale lavado al pasar a 8 bits
HDR = st.get("color_transfer") in ("arib-std-b67", "smpte2084")
if HDR:
    _filtros = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    _tiene = lambda f: any(l.split()[1:2] == [f] for l in _filtros.splitlines() if len(l.split()) > 1)
    if _tiene("zscale") and _tiene("tonemap"):
        vf = [f"zscale=tin={st['color_transfer']}:pin=bt2020:min=bt2020nc:t=linear:npl=100", "format=gbrpf32le", "zscale=p=bt709",
              "tonemap=hable:desat=0", "zscale=t=bt709:m=bt709:r=tv", "format=yuv420p"] + vf
        print(f"vídeo HDR ({st['color_transfer']}, {st.get('pix_fmt')}): lo paso a SDR BT.709 con tone mapping (zscale + tonemap)")
    else:
        print(f"⚠ OJO: la toma es HDR ({st['color_transfer']}; típico del iPhone) y este ffmpeg no tiene el filtro «zscale»: los colores\n"
              "  pueden salir lavados. Arreglo: un ffmpeg con zscale (libzimg; el de Homebrew en Mac suele traerlo: `ffmpeg -filters | grep zscale`)\n"
              "  o grabar en SDR (iPhone: Ajustes › Cámara › Grabar vídeo › desactiva «Vídeo HDR»). Díselo a la persona.", flush=True)
W, H = (2160, 3840) if a.res == "4k" else (1080, 1920)
vf += [f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={W}:{H}", f"fps={a.fps}", "setsar=1"]
if a.res == "4k" and max(w, h) < 3000:
    print("aviso: la fuente no es 4K; se escala hacia arriba. Con --res 1080 irá más rápido y se verá igual.")

# cadencia real: «60 de nombre, 30 de movimiento» (cada fotograma repetido) — pasó con la toma 6 de Higgsfield
def cadencia(ruta, n=40):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(min(2.0, dur / 3)), "-i", ruta, "-frames:v", str(n), "-vf", "scale=96:-2,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    try:
        fr = np.frombuffer(raw, np.uint8).reshape(n, -1).astype(np.float32)
    except ValueError:
        return None
    d = np.abs(np.diff(fr, axis=0)).mean(1)
    par, impar = d[0::2].mean(), d[1::2].mean()
    return round(float(min(par, impar) / max(1e-6, max(par, impar))), 3)


cad = cadencia(src) if fps_fuente >= 50 else None
if cad is not None and cad < 0.3:
    print(f"\n⚠ OJO: la toma dice {fps_fuente:.0f} fps pero se mueve a la mitad (cada fotograma sale repetido, razón {cad}).\n"
          "  El reel saldrá a 60, pero el movimiento de la cámara será de 30. Díselo a la persona (revisar la app de grabación).\n")

mode = enc_mode(a)
# 30-10 entrada: si la toma YA es lo que hace falta (W×H, mismos fps, H.264 4:2:0, sin girar ni recortar: la app y el panel suben así),
# vertical.mp4 es la misma imagen copiada sin recodificar (0,3 s en vez de 16-23 s, y sin perder calidad). Si no, NVDEC + filtros.
igual = (not HDR and rot == "0" and a.crop is None and not rot_meta and (w, h) == (W, H) and abs(fps_fuente - a.fps) < 0.01
         and st.get("codec_name") == "h264" and st.get("pix_fmt") == "yuv420p" and os.environ.get("VIEGAS_PREPARAR_RECODIFICAR") != "1")
if igual:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v:0", "-c", "copy", "-an", "-movflags", "+faststart",
                    os.path.join(a.work, "vertical.mp4")], check=True)
    print("la toma ya está en vertical a su tamaño y fps: vertical.mp4 copiado sin recodificar")
else:
    # NVDEC si hay NVIDIA: 4K HEVC de 13 s → 7,9 s en CPU frente a 4,2 s (imagen idéntica bit a bit, PSNR ∞). Si falla, en la CPU.
    nvdec = ["-hwaccel", "cuda"] if pick_encoder(mode) == "nvenc" else []
    r_ = subprocess.run(["ffmpeg", "-v", "error", "-y", *nvdec, "-i", src, "-vf", ",".join(vf), *venc("hq", mode, W, H, a.fps), "-pix_fmt", "yuv420p", "-an",
                         os.path.join(a.work, "vertical.mp4")])
    if r_.returncode and nvdec:
        r_ = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", ",".join(vf), *venc("hq", mode, W, H, a.fps), "-pix_fmt", "yuv420p", "-an",
                             os.path.join(a.work, "vertical.mp4")])
    if r_.returncode:
        raise SystemExit(r_.returncode)
if not (a.audio_hecho and os.path.isfile(os.path.join(a.work, "audio16k.wav"))):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", os.path.join(a.work, "audio16k.wav")], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-c:a", "pcm_s24le", "-ar", "48000", os.path.join(a.work, "audio48k.wav")], check=True)
from comun import info_video, Bloqueo
iv = info_video(os.path.join(a.work, "vertical.mp4"))
esper = round(dur * a.fps)
if abs(iv["fps"] - a.fps) > 0.01 or abs(iv["fotogramas"] - esper) > a.fps:
    raise Bloqueo(f"vertical.mp4 ha salido con {iv['fotogramas']} fotogramas a {iv['fps']:.2f} fps (esperaba ~{esper} a {a.fps})")
json.dump({"fps": a.fps, "ancho": W, "alto": H, "fps_fuente": round(fps_fuente, 3), "cadencia": cad, "giro": rot, "recorte": a.crop,
           "duracion": round(dur, 3)}, open(os.path.join(a.work, "video.json"), "w", encoding="utf-8"), indent=1)
print(f"listo · {W}×{H} · giro {rot}°{' · recorte ' + str(a.crop) if a.crop is not None else ''} · {a.fps} fps · codificador {pick_encoder(mode)}"
      f" → {a.work}/vertical.mp4, audio16k.wav, audio48k.wav")
