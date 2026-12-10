"""Prueba final del equipo (la lanza instalar.py): hace de verdad, en pequeño, lo mismo que un reel.
  1. ffmpeg crea un vídeo vertical de 2 s a 60 fps;
  2. el motor de motion dibuja un subtítulo con palabra clave y una píldora (Chrome sin ventana, capa transparente);
  3. OpenCV aplica un zoom suave del 8 % y ffmpeg monta la capa encima (120 fotogramas exactos);
  4. Whisper transcribe una frase (voz del sistema si la hay);
  5. el audio se deja a −14 LUFS con pico real < −1 dBTP y se mide.
  python prueba_equipo.py [--json]
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, json, os, platform, shutil, subprocess, sys, tempfile, time
import comun

ap = argparse.ArgumentParser()
ap.add_argument("--json", action="store_true")
a = ap.parse_args()
pasos, fallos = [], []


def anota(nombre, ok, detalle):
    pasos.append({"nombre": nombre, "ok": bool(ok), "detalle": detalle})
    if not ok:
        fallos.append(f"{nombre}: {detalle}")
    if not a.json:
        print(f"  {'✓' if ok else '✗'} {nombre}: {detalle}", flush=True)


def carpeta():
    for base in (os.path.join(comun.kit_dir(), "prueba"), os.path.join(tempfile.gettempdir(), "editar-reels-prueba"), os.path.abspath("prueba-equipo")):
        try:
            shutil.rmtree(base, ignore_errors=True)
            os.makedirs(base, exist_ok=True)
            open(os.path.join(base, ".escribe"), "w").write("ok")
            return base
        except Exception:
            continue
    raise SystemExit("No encuentro una carpeta donde escribir la prueba")


D = carpeta()
J = lambda *x: os.path.join(D, *x)
t0 = time.time()

# 1 · vídeo base
r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=60:d=2", "-f", "lavfi", "-i", "sine=f=220:d=2:sample_rate=48000",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", J("base.mp4")], capture_output=True, text=True)
iv = comun.info_video(J("base.mp4")) if r.returncode == 0 else {}
anota("ffmpeg", r.returncode == 0 and iv.get("fotogramas") == 120, f"vídeo de prueba 1080×1920 · {iv.get('fotogramas')} fotogramas a 60 fps" if r.returncode == 0 else r.stderr[-200:])

# 2 · motor de motion: subtítulo + píldora en capa transparente
try:
    GR = J("graficos")
    shutil.copytree(os.path.join(comun.SKILL, "motion", "motor"), os.path.join(GR, "motor"))
    os.makedirs(os.path.join(GR, "escenas")); os.makedirs(os.path.join(GR, "scripts")); os.makedirs(os.path.join(GR, "recursos"))
    shutil.copy2(os.path.join(comun.SKILL, "motion", "scripts", "render.mjs"), os.path.join(GR, "scripts"))
    shutil.copy2(os.path.join(comun.SKILL, "motion", "ejemplos", "escenas", "reel-montaje.html"), os.path.join(GR, "escenas"))
    mj = {"dur": 2.0, "estilo": {"acento": "#E78F72"}, "subtitulos": {"y": 1260}, "cara": {"x": 340, "y": 420, "w": 400, "h": 480},
          "frases": [{"text": "Equipo", "key": False, "phrase": 0, "start": 0.1, "end": 0.9, "words": []},
                     {"text": "listo", "key": True, "phrase": 0, "start": 0.9, "end": 1.95, "words": []}],
          "graficos": [{"id": "g1", "tipo": "palabra-clave", "t0": 0.25, "t1": 1.6, "texto": "Prueba *OK*", "icono": "check"}], "ocultar_subs": []}
    json.dump(mj, open(os.path.join(GR, "recursos", "montaje.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump([{"nombre": "capa", "archivo": "escenas/reel-montaje.html", "hash": "#delante"}], open(os.path.join(GR, "escenas.json"), "w"))
    tr = time.time()
    r = subprocess.run([comun.node(), os.path.join("scripts", "render.mjs"), "video", "capa", "--calidad", "hd", "--transparente", "--sin-comprobar", "--hilos", "2"],
                       cwd=GR, env=comun.entorno_node(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    capa = os.path.join(GR, "resultados", "capa-1080p.mov")
    ic = comun.info_video(capa) if os.path.isfile(capa) else {}
    ok = r.returncode == 0 and ic.get("fotogramas") == 120 and "yuva" in ic.get("pix_fmt", "")
    if r.returncode == 4:
        anota("motor de motion (Chrome sin ventana)", False, "CHROME BLOQUEADO POR EL SANDBOX: el equipo está bien, pero las órdenes que "
              "dibujan (montar.py, la música y esta prueba) tienen que ejecutarse fuera del sandbox de Bash (dangerouslyDisableSandbox) con permiso de la persona")
    else:
        anota("motor de motion (Chrome sin ventana)", ok, f"capa transparente de 120 fotogramas en {time.time() - tr:.0f} s" if ok else (r.stdout + r.stderr)[-300:])
except Exception as e:
    capa = None
    anota("motor de motion (Chrome sin ventana)", False, f"{type(e).__name__}: {e}")

# 3 · zoom suave (OpenCV) + capa encima (ffmpeg)
try:
    import cv2, numpy as np
    W_, H_, N_ = 1080, 1920, 120
    lector = subprocess.Popen(["ffmpeg", "-v", "error", "-i", J("base.mp4"), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    ins = ["-i", capa] if capa and os.path.isfile(capa) else []
    fc = "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p[v]" if ins else "[0:v]format=yuv420p[v]"
    esc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W_}x{H_}", "-framerate", "60", "-i", "-", *ins,
                            "-filter_complex", fc, "-map", "[v]", *comun.venc("hq", "auto", W_, H_, 60), "-pix_fmt", "yuv420p", J("prueba.mp4")], stdin=subprocess.PIPE)
    k = 0
    while True:
        b = lector.stdout.read(W_ * H_ * 3)
        if len(b) < W_ * H_ * 3:
            break
        x = min(1.0, k / (N_ - 1)); s = 1 + 0.08 * x * x * x * (x * (6 * x - 15) + 10)
        M = np.float32([[s, 0, (1 - s) * 540], [0, s, (1 - s) * 700]])
        esc.stdin.write(cv2.warpAffine(np.frombuffer(b, np.uint8).reshape(H_, W_, 3), M, (W_, H_), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).tobytes())
        k += 1
    esc.stdin.close(); esc.wait(); lector.wait()
    ip = comun.info_video(J("prueba.mp4"))
    anota("zoom suave y montaje", esc.returncode == 0 and ip["fotogramas"] == 120,
          f"prueba.mp4 · {ip['fotogramas']} fotogramas · codificador {comun.pick_encoder()}")
    if ip["fotogramas"] == 120:
        import hoja
        hoja.hoja(J("prueba.mp4"), [0.3, 1.0, 1.7], J("prueba-hoja.jpg"), cols=3)
except Exception as e:
    anota("zoom suave y montaje", False, f"{type(e).__name__}: {e}")

# 4 · Whisper
try:
    voz = J("voz.wav")
    frase = "Hola, esto es una prueba de la skill para editar reels."
    hecho = False
    if platform.system() == "Windows":
        ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'es*' } | Select-Object -First 1; "
              "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
              f"$s.SetOutputToWaveFile('{voz}'); $s.Speak('{frase}'); $s.Dispose()")
        hecho = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60).returncode == 0 and os.path.isfile(voz)
    elif platform.system() == "Darwin":
        aiff = J("voz.aiff")
        hecho = subprocess.run(["say", "-v", "Monica", "-o", aiff, frase], capture_output=True, timeout=60).returncode == 0 or \
            subprocess.run(["say", "-o", aiff, frase], capture_output=True, timeout=60).returncode == 0
        if hecho:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", aiff, voz])
    if not (hecho and os.path.isfile(voz)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=1.5", voz])
    tw = time.time()
    M = comun.whisper("turbo")
    res = M.transcribe(voz, language="es", word_timestamps=True)
    txt = res["text"].strip()
    pal = sum(len(s.get("words", [])) for s in res["segments"])
    anota("Whisper (transcripción)", (pal > 0) if hecho else True,
          f"«{txt[:70]}» · {pal} palabras · {M.motor} en {M.dispositivo} · {time.time() - tw:.0f} s" if hecho else
          f"el modelo carga y funciona ({M.motor} en {M.dispositivo}); no había voz del sistema para probar con una frase")
except Exception as e:
    anota("Whisper (transcripción)", False, f"{type(e).__name__}: {str(e)[:200]}")

# 5 · volumen −14 LUFS / pico < −1 dBTP
try:
    import re
    src = voz if os.path.isfile(J("voz.wav")) else J("base.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", comun.VOZ_CADENA, "-ar", "48000", J("voz-cadena.wav")], check=True)
    I, TP = comun.masterizar(J("voz-cadena.wav"), J("master.wav"), -14.0, -1.5)
    anota("volumen (máster)", abs(I + 14) <= 1.0 and TP <= -1.0, f"{I:.1f} LUFS · pico real {TP:.1f} dBTP")
except Exception as e:
    anota("volumen (máster)", False, f"{type(e).__name__}: {e}")

res = {"ok": not fallos, "pasos": pasos, "fallos": fallos, "carpeta": D, "video": J("prueba.mp4"), "hoja": J("prueba-hoja.jpg"),
       "segundos": round(time.time() - t0, 1)}
if a.json:
    print(json.dumps(res, ensure_ascii=False))
else:
    print("\n✓ Equipo listo" if res["ok"] else "\n✗ Falla: " + "; ".join(fallos))
sys.exit(0 if res["ok"] else 1)
