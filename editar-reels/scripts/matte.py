"""Pasada 2 · Recorte del sujeto fotograma a fotograma con RobustVideoMatting (NVIDIA TensorCores FP16 + NVDEC/NVENC → Mac MPS → CPU).

  python matte.py --src trabajo/cut.mp4 --out trabajo/matte.mp4

Solo hace falta para poner texto DETRÁS de la cabeza. Necesita PyTorch y el modelo RVM (licencia GPL-3.0), que NO van dentro de
la skill: los instala «instalar.py --instalar --con-recorte» en la carpeta del kit (~/.editar-reels/modelos).
Salida: vídeo en escala de grises (blanco = sujeto). Se reutiliza en las pasadas 3-5.
Optimización 4K60 (23-10-2026): decodificación por hardware (-hwaccel cuda), inferencia FP16 en TensorCores y codificación NVENC (h264_nvenc -preset p4 -cq 14) con respaldo automático a libx264.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, hashlib, json, os, shutil, subprocess, sys, time
try:
    import torch
except ImportError:
    raise SystemExit("Falta PyTorch para el recorte. Instálalo (con permiso): python instalar.py --instalar --con-recorte")
import comun
from comun import torch_device

FFMPEG = "C:/ViegasClaude/bin/ffmpeg/ffmpeg.exe" if shutil.which("ffmpeg") is None and __import__("os").path.exists("C:/ViegasClaude/bin/ffmpeg/ffmpeg.exe") else "ffmpeg"
FFPROBE = "C:/ViegasClaude/bin/ffmpeg/ffprobe.exe" if shutil.which("ffprobe") is None and __import__("os").path.exists("C:/ViegasClaude/bin/ffmpeg/ffprobe.exe") else "ffprobe"

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--model", default=None, help="por defecto, el del kit (instalar.py --con-recorte)")
ap.add_argument("--down", type=float, default=0, help="downsample_ratio (0 = automático: 0,25 en 4K, 0,4 en 1080p)")
ap.add_argument("--fps", default="0", help="fps del mate (0 = los mismos que el vídeo; NUNCA otros, o el mate se desincroniza)")
ap.add_argument("--device", default="auto", choices=["auto", "cuda", "mps", "cpu"])
ap.add_argument("--fp32", action="store_true", help="sin media precisión en la GPU (por defecto FP16 en CUDA)")
ap.add_argument("--partes", type=int, default=0, help="trozos a la vez en la GPU (0 = 3 en CUDA con más de 20 s; 1 = de corrido)")
ap.add_argument("--desde", type=int, default=0, help=argparse.SUPPRESS)   # interno: primer fotograma del trozo
ap.add_argument("--cuantos", type=int, default=0, help=argparse.SUPPRESS)  # interno: fotogramas del trozo
ap.add_argument("--calentar", type=int, default=0, help=argparse.SUPPRESS) # interno: fotogramas previos que se procesan y no se escriben
a = ap.parse_args()
a.model = a.model or comun.modelo_rvm()
if not a.model or not os.path.isfile(a.model):
    raise SystemExit("Falta el modelo de recorte RVM. Instálalo (con permiso): python instalar.py --instalar --con-recorte")

st = json.loads(subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", a.src],
                               capture_output=True, text=True, check=True).stdout)["streams"][0]
W, H = st["width"], st["height"]
if a.fps in ("0", "", None):   # 22-10-2026: con 30 fijos, un vídeo a 60 fps daba un mate a media velocidad (oreja «fantasma»)
    a.fps = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", a.src],
                           capture_output=True, text=True, check=True).stdout.strip()
    num, _, den = a.fps.split(",")[0].partition("/")
    a.fps = str(float(num) / float(den or 1))
DOWN = a.down or (0.5 if max(W, H) >= 3000 else 0.4)   # 28-10: 0,5 en 4K (con 0,25 el borde del pelo y del micro baila; memoria mate-rotoscopia-fps)
FRAME = W * H * 3
FPS = float(a.fps)

sha_path = a.out + ".sha256"
src_stat = os.stat(a.src)
huella_matte = hashlib.sha256(f"{src_stat.st_size}:{int(src_stat.st_mtime)}:{W}x{H}:{FPS}:{DOWN}:{os.path.basename(a.model)}".encode()).hexdigest()
# 30-10 entrada: la huella vieja (FP32) sigue valiendo: FP16 da el mismo mate (diferencia media < 0,1/255, medido en la 5080)
if os.path.isfile(a.out) and os.path.getsize(a.out) > 10240 and os.path.isfile(sha_path):
    try:
        if open(sha_path, encoding="utf-8").read().strip() == huella_matte:
            from comun import info_video
            if abs(info_video(a.out)["fotogramas"] - info_video(a.src)["fotogramas"]) <= 1:
                print(f"⚡ [Caché RVM SHA-256] cut.mp4 no cambió → reutilizando {a.out} (fotogramas comprobados)")
                sys.exit(0)
            print("la caché del mate no tiene los fotogramas del vídeo: lo rehago")
    except Exception:
        pass

T_INICIO = time.time()
TOTAL = int(float(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.src],
                                 capture_output=True, text=True, check=True).stdout) * FPS)


MEDIA = False


def en_trozos():
    """30-10 entrada: en la 5080 un solo mate no pasa de ~46 fps (la lectura/escritura por tubería y la CPU mandan; el modelo solo
    da 140). Tres trozos a la vez suman ~93 fps. Cada trozo arranca 1 s antes (calentamiento que no se escribe) y además se solapa
    0,5 s con el anterior: en ese solape se funden los dos mates (xfade), porque RVM arrancado en frío da un borde algo distinto
    (medido: sin fundido, un salto de 2,5/255 de media en la unión frente a 0,3 entre fotogramas normales)."""
    import tempfile, concurrent.futures as cf
    n = a.partes or 3
    cal = int(round(FPS * float(os.environ.get("VIEGAS_MATE_CALENTAR_SEG") or 1)))
    X = int(round(FPS * 0.5))
    paso = -(-TOTAL // n)
    tmp = tempfile.mkdtemp(prefix="mate-", dir=os.path.dirname(os.path.abspath(a.out)))
    t0 = time.time()
    try:
        def uno(i):
            ini = i * paso
            cuantos = min(paso, TOTAL - ini)
            if cuantos <= 0:
                return None
            sol = min(X, ini)
            c = min(cal, ini - sol)
            f = os.path.join(tmp, f"p{i}.mp4")
            r = subprocess.run([sys.executable, os.path.abspath(__file__), "--src", a.src, "--out", f, "--model", a.model, "--fps", a.fps,
                                "--device", dev, "--partes", "1", "--desde", str(ini - sol - c), "--cuantos", str(cuantos + sol), "--calentar", str(c)]
                               + (["--down", str(a.down)] if a.down else []) + (["--fp32"] if a.fp32 else []),
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode:
                raise RuntimeError(f"trozo {i}: {(r.stdout + r.stderr)[-400:]}")
            return f, cuantos + sol
        with cf.ThreadPoolExecutor(n) as ex:
            partes = [x for x in ex.map(uno, range(n)) if x]
        ent, fil, largo, prev = [], [], 0, "0:v"
        for k, (f, nf) in enumerate(partes):
            ent += ["-i", f]
            if k == 0:
                largo = nf
                continue
            fil.append(f"[{prev}][{k}:v]xfade=transition=fade:duration={X / FPS:.6f}:offset={(largo - X) / FPS:.6f}[x{k}]")
            prev, largo = f"x{k}", largo + nf - X
        nv = "h264_nvenc" in (subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout or "")
        enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "14", "-pix_fmt", "yuv420p"] if nv else ["-c:v", "libx264", "-preset", "fast", "-crf", "10", "-pix_fmt", "yuv420p"]
        subprocess.run([FFMPEG, "-v", "error", "-y", *ent, "-filter_complex", ";".join(fil) if fil else "[0:v]null[x0]",
                        "-map", f"[{prev if fil else 'x0'}]", "-r", a.fps, *enc, a.out], check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return time.time() - t0


def load(dev):
    global MEDIA
    m = torch.jit.load(a.model, map_location="cpu").to(dev).eval()
    MEDIA = dev == "cuda" and not a.fp32   # 30-10 entrada: FP16 en los TensorCores (117 → 141 fps solo el modelo en la 5080)
    if MEDIA:
        m = m.half()
    m = torch.jit.freeze(m)
    with torch.no_grad():   # prueba con un fotograma: si MPS falla con este modelo, se pasa a la CPU
        m(torch.zeros(1, 3, H, W, device=dev, dtype=torch.float16 if MEDIA else torch.float32), *([None] * 4), DOWN)
    return m


dev = torch_device() if a.device == "auto" else a.device
TROZOS = not a.cuantos and dev == "cuda" and a.partes != 1 and TOTAL > 20 * FPS and os.environ.get("VIEGAS_MATE_TROZOS") != "0"
if TROZOS:
    try:
        seg_tr = en_trozos()
        n = TOTAL
        print(f"{a.partes or 3} trozos a la vez en {seg_tr:.0f} s", flush=True)
    except Exception as e:   # cualquier fallo: de corrido, como siempre
        print(f"(el mate en trozos no pudo: {e}; lo hago de corrido)", flush=True)
        TROZOS = False
try:
    model = None if TROZOS else load(dev)
except Exception as e:
    if dev == "cpu":
        raise
    print(f"{dev} no funciona con este modelo ({type(e).__name__}); uso la CPU.")
    dev = "cpu"
    model = load(dev)

usar_nvenc = False
if dev == "cuda":
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True)
        usar_nvenc = "h264_nvenc" in (r.stdout or "")
    except Exception:
        usar_nvenc = False

# 30-10 entrada: sin -hwaccel cuda (en la 5080 iba más lento: 34 frente a 38 fps, la descarga de la GPU a la tubería cuesta más
# que descodificar 1080p en la CPU). En un trozo, búsqueda exacta y número fijo de fotogramas.
dec_args = [FFMPEG, "-v", "error"] + (["-ss", f"{max(0.0, (a.desde - 0.25) / FPS):.6f}"] if a.desde else []) + ["-i", a.src] \
    + (["-frames:v", str(a.calentar + a.cuantos)] if a.cuantos else []) + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
enc_v = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "14", "-pix_fmt", "yuv420p"] if usar_nvenc else ["-c:v", "libx264", "-preset", "fast", "-crf", "10", "-pix_fmt", "yuv420p"]

# 30-10 entrada: la tubería se lee con readinto y sin búfer de Python. Con rd.stdout.read(FRAME) y bufsize grande, Windows daba
# ~40 MB/s (3-10 fps en 1080p: el mate tardaba 7 min por la LECTURA, no por la GPU); así, ~1 GB/s. Lectura, GPU y escritura van
# en hilos distintos para que ninguna espere a la otra.
def de_corrido():
    global n
    import queue, threading
    rd = subprocess.Popen(dec_args, stdout=subprocess.PIPE, bufsize=0)
    wr = subprocess.Popen([FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", a.fps, "-i", "-",
                           *enc_v, a.out], stdin=subprocess.PIPE, bufsize=0)
    POOL = 12
    libres, llenos, salida = queue.Queue(), queue.Queue(maxsize=POOL), queue.Queue(maxsize=POOL)
    for _ in range(POOL):
        libres.put(bytearray(FRAME))


    def lector():
        while True:
            b = libres.get()
            mv, got = memoryview(b), 0
            while got < FRAME:
                k = rd.stdout.readinto(mv[got:])
                if not k:
                    break
                got += k
            if got < FRAME:
                llenos.put(None)
                return
            llenos.put(b)


    def escritor():
        while True:
            x = salida.get()
            if x is None:
                return
            wr.stdin.write(x)


    hl, he = threading.Thread(target=lector, daemon=True), threading.Thread(target=escritor, daemon=True)
    hl.start(); he.start()
    rec, n, t0 = [None] * 4, 0, time.time()
    DT = torch.float16 if MEDIA else torch.float32
    with torch.no_grad():
        while True:
            buf = llenos.get()
            if buf is None:
                break
            src = torch.frombuffer(buf, dtype=torch.uint8).to(dev).view(H, W, 3).permute(2, 0, 1)[None].to(DT).div_(255)
            libres.put(buf)   # .to(dev) ya copió el fotograma: el búfer vuelve al lector
            fgr, pha, *rec = model(src, *rec, DOWN)   # los estados recurrentes dan estabilidad entre fotogramas
            n += 1
            if n <= a.calentar:   # trozo: fotogramas de calentamiento, solo para asentar los estados recurrentes
                continue
            salida.put(pha[0, 0].float().mul(255).round().clamp(0, 255).to(torch.uint8).cpu().numpy().tobytes())
            if not a.cuantos and (n == 30 or n % 600 == 0):
                v = n / max(0.001, time.time() - t0)
                print(f"{n}/{TOTAL} fotogramas · {v:.1f} fps · quedan ~{(TOTAL - n) / v / 60:.1f} min", flush=True)
    salida.put(None); he.join()
    wr.stdin.close(); wr.wait(); rd.wait()
    n -= a.calentar


if not TROZOS:
    de_corrido()
if a.cuantos:   # trozo interno: lo comprueba y une el proceso principal
    sys.exit(0 if 0 < n <= a.cuantos else 3)
try:
    open(sha_path, "w", encoding="utf-8").write(huella_matte)
except Exception:
    pass
# blindaje 28-10-2026: el mate tiene que tener EXACTAMENTE los fotogramas y fps del vídeo (si no, el recorte se desincroniza)
from comun import info_video, Bloqueo
_iv, _im = info_video(a.src), info_video(a.out)
if abs(_im["fps"] - _iv["fps"]) > 0.01 or abs(_im["fotogramas"] - _iv["fotogramas"]) > 1:
    try:
        os.remove(sha_path)
    except Exception:
        pass
    raise Bloqueo(f"El mate no cuadra con el vídeo: {_im['fotogramas']} fotogramas a {_im['fps']:.2f} fps frente a {_iv['fotogramas']} a {_iv['fps']:.2f}",
                  ["No lo uses: el texto detrás de la cabeza saldría desincronizado. Vuelve a lanzar matte.py."])
json.dump({"fps": _im["fps"], "fotogramas": _im["fotogramas"], "de": os.path.basename(a.src), "downsample": DOWN},
          open(a.out + ".json", "w", encoding="utf-8"), indent=1)
print(f"listo: {_im['fotogramas']} fotogramas en {time.time() - T_INICIO:.0f} s ({dev}{' · ' + str(a.partes or 3) + ' trozos' if TROZOS else ''}{'+fp16' if MEDIA else ''}{'+nvenc' if usar_nvenc else ''}, downsample {DOWN}) → {a.out}")
