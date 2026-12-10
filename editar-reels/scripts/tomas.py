"""Pasada 0 · TOMAS: une una o varias tomas en orden en UN solo vídeo vertical normalizado (los originales nunca se tocan).

  python tomas.py unir --tomas "tomas/a.mp4" "tomas/b.mov" --salida trabajo/toma.mp4 [--res 1080|4k] [--fps 60] [--recorte auto]
  python tomas.py donde 12.3 --work trabajo [--cortado]     → de qué toma y de qué segundo viene ese instante

Qué hace «unir» con cada toma:
  · la pone en vertical 9:16 (1080×1920 o 2160×3840): si es horizontal, recorta a la persona (busca la cara: --recorte auto;
    o «0.5» = centro, 0 = izquierda, 1 = derecha; uno por toma separado por comas: «auto,0.4»). Si sale tumbada: --girar 90;
  · la pasa a 60 fps (o los que pidas) y el audio a 48 kHz estéreo;
  · iguala el VOLUMEN entre tomas (todas a −20 LUFS antes de editar) para que el corte de una a otra no se note;
  · vídeos HDR del iPhone: los pasa a SDR (colores normales).
Deja trabajo/toma.mp4 y trabajo/tomas-mapa.json (qué segundo viene de qué toma). Después: prepare.py --src trabajo/toma.mp4.
Con varias tomas, en los cortes vale la misma norma: de cada frase se queda SIEMPRE el ÚLTIMO intento, aunque esté en otra toma
(escucha_literal.py con --ventana 600 para que compare frases de tomas distintas).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, json, os, re, subprocess, sys
import comun
from comun import Bloqueo, aviso, info_video, lee_json

ap = argparse.ArgumentParser()
sub = ap.add_subparsers(dest="orden", required=True)
u = sub.add_parser("unir")
u.add_argument("--tomas", nargs="+", required=True)
u.add_argument("--salida", default="trabajo/toma.mp4")
u.add_argument("--res", default="1080", choices=["1080", "4k"])
u.add_argument("--fps", type=int, default=60)
u.add_argument("--recorte", default="auto", help="auto | 0-1 | uno por toma separados por comas")
u.add_argument("--girar", default="0", help="0 | 90 | 180 | 270 (uno por toma separados por comas)")
u.add_argument("--lufs", type=float, default=-20.0, help="volumen común de las tomas antes de editar")
comun.add_enc_args(u)
d = sub.add_parser("donde")
d.add_argument("t", type=float)
d.add_argument("--work", default="trabajo")
d.add_argument("--cortado", action="store_true", help="el segundo es del vídeo cortado (cut.mp4 / FINAL), no de toma.mp4")
a = ap.parse_args()


def sonda(ruta):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,width,height,r_frame_rate,color_transfer,pix_fmt:stream_side_data=rotation:format=duration",
                                   "-of", "json", ruta], capture_output=True, text=True).stdout or "{}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        raise Bloqueo(f"{ruta} no tiene vídeo (¿es una foto o un audio?)")
    w, h = v["width"], v["height"]
    rot = next((abs(int(sd.get("rotation", 0))) for sd in v.get("side_data_list", []) if "rotation" in sd), 0)
    if rot in (90, 270):
        w, h = h, w
    n, _, de = v.get("r_frame_rate", "30/1").partition("/")
    return {"w": w, "h": h, "fps": float(n) / float(de or 1), "dur": float(j.get("format", {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in j.get("streams", [])), "hdr": v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
            "transfer": v.get("color_transfer")}


def centro_cara(ruta, info):
    """Posición horizontal (0-1) del recorte 9:16 que deja la cara en el centro. Mira 10 fotogramas."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return 0.5
    cas = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    xs = []
    for k in range(10):
        t = info["dur"] * (k + 0.5) / 10
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", ruta, "-frames:v", "1", "-vf", "scale=640:-2,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True).stdout
        hh = len(raw) // 640
        if hh < 50:
            continue
        img = np.frombuffer(raw[:640 * hh], np.uint8).reshape(hh, 640)
        caras = cas.detectMultiScale(img, 1.1, 5, minSize=(40, 40))
        if len(caras):
            x, y, cw, ch = max(caras, key=lambda c: c[2] * c[3])
            xs.append((x + cw / 2) / 640)
    if not xs:
        aviso(f"no encuentro la cara en {os.path.basename(ruta)}: recorto el centro (revisa el fotograma)")
        return 0.5
    cx = sorted(xs)[len(xs) // 2]
    ancho = (info["h"] * 9 / 16) / info["w"]                 # ancho del recorte en fracción de la imagen
    return max(0.0, min(1.0, (cx - ancho / 2) / max(1e-6, 1 - ancho)))


def lufs(ruta):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", ruta, "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace").stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
    return float(m[-1]) if m else None


if a.orden == "donde":
    mapa = lee_json(os.path.join(a.work, "tomas-mapa.json"), None)
    t = a.t
    if a.cortado:
        wj = lee_json(os.path.join(a.work, "words.json"), {}) or {}
        acc = 0.0
        for s, e in wj.get("segments", []):
            if t <= acc + (e - s) + 1e-6:
                t = s + (t - acc)
                break
            acc += e - s
        print(f"{a.t:.2f} s del vídeo cortado = {t:.2f} s de toma.mp4")
    if not mapa:
        print("(solo hay una toma: toma.mp4)")
        sys.exit(0)
    for p in mapa["tomas"]:
        if p["ini"] - 1e-6 <= t <= p["fin"] + 1e-6:
            print(f"{t:.2f} s de toma.mp4 = toma {p['n']} «{os.path.basename(p['origen'])}», segundo {t - p['ini']:.2f}")
            break
    sys.exit(0)

# ------------------------------------------------------------------------------------------------ unir
W, H = (2160, 3840) if a.res == "4k" else (1080, 1920)
tomas = [os.path.abspath(t) for t in a.tomas]
for t in tomas:
    if not os.path.isfile(t):
        raise Bloqueo(f"No existe la toma {t}")
    if os.path.splitext(t)[1].lower() in (".heic", ".heif", ".jpg", ".png"):
        raise Bloqueo(f"{os.path.basename(t)} es una foto, no un vídeo")
recs = [x.strip() for x in a.recorte.split(",")]
gir = [x.strip() for x in a.girar.split(",")]
INF = [sonda(t) for t in tomas]
filtros, entradas, mapa = [], [], []
acc = 0.0
_f = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
tiene_zscale = " zscale " in _f and " tonemap " in _f
for k, (t, inf) in enumerate(zip(tomas, INF)):
    entradas += ["-i", t]
    g = gir[k] if k < len(gir) else gir[-1]
    rec = recs[k] if k < len(recs) else recs[-1]
    vf = []
    if inf["hdr"]:
        if tiene_zscale:
            vf += [f"zscale=tin={inf['transfer']}:pin=bt2020:min=bt2020nc:t=linear:npl=100", "format=gbrpf32le", "zscale=p=bt709",
                   "tonemap=hable:desat=0", "zscale=t=bt709:m=bt709:r=tv", "format=yuv420p"]
        else:
            aviso(f"{os.path.basename(t)} es HDR y este ffmpeg no tiene zscale: los colores pueden salir lavados")
    vf += {"0": [], "90": ["transpose=1"], "180": ["transpose=1,transpose=1"], "270": ["transpose=2"]}.get(g, [])
    w, h = (inf["h"], inf["w"]) if g in ("90", "270") else (inf["w"], inf["h"])
    x = None
    if w * 16 > h * 9 + 2:      # más ancha que 9:16 → recorte a 9:16
        x = centro_cara(t, {**inf, "w": w, "h": h}) if rec == "auto" else float(rec)
        vf.append(f"crop=ih*9/16:ih:(iw-ih*9/16)*{x:.3f}:0")
    vf += [f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={W}:{H}", f"fps={a.fps}", "setsar=1", "format=yuv420p"]
    filtros.append(f"[{k}:v]{','.join(vf)},trim=duration={inf['dur']:.3f},setpts=PTS-STARTPTS[v{k}]")
    gan = 0.0
    if inf["audio"]:
        L = lufs(t)
        gan = max(-12.0, min(12.0, a.lufs - L)) if L is not None and L > -70 else 0.0
        filtros.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gan:.2f}dB,atrim=duration={inf['dur']:.3f},asetpts=PTS-STARTPTS[a{k}]")
    else:
        aviso(f"{os.path.basename(t)} no tiene sonido: va en silencio")
        filtros.append(f"aevalsrc=0:c=stereo:s=48000:d={inf['dur']:.3f}[a{k}]")
    mapa.append({"n": k + 1, "origen": t, "ini": round(acc, 3), "fin": round(acc + inf["dur"], 3), "ancho": inf["w"], "alto": inf["h"],
                 "fps": round(inf["fps"], 3), "recorte": None if x is None else round(x, 3), "giro": g, "ganancia_db": round(gan, 2), "hdr": inf["hdr"]})
    acc += inf["dur"]
    print(f"toma {k + 1}: {os.path.basename(t)} · {inf['w']}×{inf['h']} · {inf['fps']:.2f} fps · {inf['dur']:.1f} s"
          + (f" · recorte {x:.2f}" if x is not None else "") + (f" · volumen {gan:+.1f} dB" if gan else ""), flush=True)
filtros.append("".join(f"[v{k}][a{k}]" for k in range(len(tomas))) + f"concat=n={len(tomas)}:v=1:a=1[v][a]")
os.makedirs(os.path.dirname(os.path.abspath(a.salida)), exist_ok=True)
mode = comun.enc_mode(a)
cmd = ["ffmpeg", "-v", "error", "-y", *entradas, "-filter_complex", ";".join(filtros), "-map", "[v]", "-map", "[a]",
       *comun.venc("hq", mode, W, H, a.fps), "-pix_fmt", "yuv420p", "-r", str(a.fps), "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", a.salida]
r = subprocess.run(cmd)
if r.returncode:
    raise Bloqueo("ffmpeg no pudo unir las tomas", ["Mira el error de arriba."])
io_ = info_video(a.salida)
esp = round(acc * a.fps)
if abs(io_["fotogramas"] - esp) > a.fps * 0.2 * len(tomas):
    raise Bloqueo(f"toma.mp4 ha salido con {io_['fotogramas']} fotogramas (esperaba ~{esp})")
mp = os.path.join(os.path.dirname(os.path.abspath(a.salida)), "tomas-mapa.json")
json.dump({"salida": os.path.abspath(a.salida), "res": a.res, "fps": a.fps, "duracion": round(acc, 3), "tomas": mapa}, open(mp, "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(f"✓ {a.salida} · {W}×{H} · {a.fps} fps · {acc:.1f} s · {len(tomas)} toma(s) · mapa → {mp}")
if len(tomas) > 1:
    print("Varias tomas: en la escucha literal usa --ventana 600 (compara frases entre tomas) y quédate SIEMPRE con el último intento.")
print(f"Siguiente: python prepare.py --src \"{a.salida}\" --work \"{os.path.dirname(os.path.abspath(a.salida))}\" --res {a.res}")
